"""Parcours d'un dossier : chargement, correction de lumière avec référence de séance."""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from .fichiers import charger, lister_photos, redimensionner
from .lumiere import Diagnostic, ajuster_rendu, corriger_lumiere, mesurer, references_seance
from ..reglages import Reglages


@dataclass
class PhotoCorrigee:
    chemin: Path
    originale: Image.Image  # redimensionnée, sans autre retouche
    corrigee: Image.Image
    diag: Diagnostic


@dataclass
class Echec:
    chemin: Path
    erreur: Exception


def photos_corrigees(source: Path | list[Path], reglages: Reglages) -> Iterator[PhotoCorrigee | Echec]:
    """source : un dossier, ou la liste de ses photos (une même séance, dans l'ordre de prise)."""
    photos = lister_photos(source) if isinstance(source, Path) else list(source)

    def preparer(chemin: Path) -> Image.Image:
        e = reglages.export
        return redimensionner(charger(chemin, e.taille_max, e.taille_min), e.taille_max)

    # 1er passage : mesurer le fond de chaque photo, pour que les gros plans puissent
    # reprendre la balance des blancs d'une photo de la même séance.
    mesures = []
    for chemin in photos:
        try:
            mesures.append(mesurer(preparer(chemin), reglages.lumiere))
        except Exception:
            mesures.append(None)  # l'erreur sera signalée au 2e passage
    references = references_seance([p.name for p in photos], mesures, reglages.lumiere)

    for chemin, reference in zip(photos, references):
        try:
            originale = preparer(chemin)
            corrigee, diag = corriger_lumiere(originale, reglages.lumiere, reference)
            corrigee = ajuster_rendu(corrigee, reglages.lumiere)
        except Exception as erreur:  # une photo illisible ne doit pas arrêter le lot
            yield Echec(chemin, erreur)
            continue
        yield PhotoCorrigee(chemin, originale, corrigee, diag)


def nom_sortie(chemin: Path, deja_pris: set[str], suffixe: str = "") -> str:
    """photo.heic → photo{suffixe}.jpg ; si photo.jpg existe aussi en entrée → photo_heic{suffixe}.jpg
    (puis photo_heic_2{suffixe}.jpg…). Comparaison sans la casse : le disque du Mac et le
    Finder qui décompresse un zip confondent Robe.jpg et robe.jpg."""
    nom = f"{chemin.stem}{suffixe}.jpg"
    if nom.lower() in deja_pris:
        base = f"{chemin.stem}_{chemin.suffix.lstrip('.').lower()}"
        nom, n = f"{base}{suffixe}.jpg", 2
        while nom.lower() in deja_pris:
            nom, n = f"{base}_{n}{suffixe}.jpg", n + 1
    deja_pris.add(nom.lower())
    return nom
