"""Étape 4 : traitement par lot d'un dossier et de ses sous-dossiers, avec rapport final.

Chaque dossier qui contient des photos est une série (même échelle pour ses articles) ;
la sortie reproduit l'arborescence. Les photos d'origine ne sont jamais modifiées : on ne
fait que les lire, et aucun fichier de sortie ne peut porter le chemin d'un original.
"""

from collections import deque
from collections.abc import Iterable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path

import numpy as np
from PIL import Image
from tqdm import tqdm

from .cadrage import ACadrer, boite_masque, cadrer_serie
from .controle import Defaut, controler
from .detourage import DiagDetourage, detourer
from .fichiers import exporter, lister_photos
from .pipeline import Echec, nom_sortie, photos_corrigees
from .planche import Ligne
from ..reglages import FONDS, SUFFIXE, Reglages
from ..textes import SEPARATEURS, Texte, message_de, traduire

DEMANDE = "sans détourage (demandé)"
ABANDONS = ("éclaircissement", "aucun")
_HAUTEUR_VIGNETTE = 520
_AVANCE_MODELE = 2  # photos dont le masque est lancé avant que la précédente soit finie
# Planche de contrôle (--planche) : écrite dans le dossier de sortie, jamais prise pour une photo.
PLANCHE = "_planche_controle.jpg"


class _MasqueAttendu:
    """Détoureur qui rend le masque calculé en parallèle (attend s'il n'est pas prêt)."""

    def __init__(self, futur: Future | None):
        self.futur = futur

    def masque(self, img: Image.Image) -> np.ndarray:
        return self.futur.result()


def message_erreur(erreur: Exception) -> str:
    return message_de(erreur)


@dataclass
class ResultatPhoto:
    source: Path  # relatif au dossier d'entrée
    destination: Path
    methode: str  # détourage, éclaircissement, aucun, gros plan, ou DEMANDE
    alertes_detourage: list[str]
    alertes: list[str]  # lumière, cadrage, poids du fichier
    vignettes: tuple[Image.Image, Image.Image] | None = None  # avant / après, pour une planche
    defauts: list[Defaut] = field(default_factory=list)  # photo à refaire, et pourquoi


@dataclass
class Rapport:
    resultats: list[ResultatPhoto] = field(default_factory=list)
    echecs: list[tuple[Path, str]] = field(default_factory=list)

    def avec(self, *methodes: str) -> list[ResultatPhoto]:
        return [r for r in self.resultats if r.methode in methodes]


def _vignette(img: Image.Image) -> Image.Image:
    """Copie réduite : le lot entier ne reste pas en mémoire en pleine taille."""
    largeur = round(img.width * _HAUTEUR_VIGNETTE / img.height)
    return img.resize((largeur, _HAUTEUR_VIGNETTE), Image.Resampling.LANCZOS)


def series(entree: Path, sortie: Path, suffixe: str = SUFFIXE) -> list[tuple[Path, list[Path]]]:
    """(chemin relatif, photos) pour chaque dossier contenant des photos.

    Le dossier de sortie (s'il est rangé dans l'entrée) et les fichiers déjà traités
    (nom finissant par le suffixe) sont ignorés : relancer la commande ne les retraite pas.
    """
    racine, cible = entree.resolve(), sortie.resolve()
    dossiers = [racine, *sorted(d for d in racine.rglob("*") if d.is_dir())]
    resultat = []
    for dossier in dossiers:
        relatif = dossier.relative_to(racine)
        if any(partie.startswith(".") for partie in relatif.parts):
            continue
        if cible != racine and (dossier == cible or cible in dossier.parents):
            continue
        photos = [
            p for p in lister_photos(dossier) if not (suffixe and p.stem.endswith(suffixe)) and p.name != PLANCHE
        ]
        if photos:
            resultat.append((relatif, photos))
    return resultat


def preparer(
    corrigee: Image.Image, fond_visible: bool, detoureur, reglages: Reglages, sans_detourage: bool = False
) -> tuple[DiagDetourage, ACadrer]:
    """Détoure une photo corrigée (sauf demande contraire) et la prépare pour le cadrage."""
    rd = reglages.detourage
    if sans_detourage:
        image, diag = corrigee, DiagDetourage(methode=DEMANDE)
    else:
        image, diag = detourer(corrigee, detoureur, rd, fond_visible)
    boite = boite_masque(diag.masque)
    if diag.methode == "éclaircissement" and not rd.masque_min <= diag.part_masque <= rd.masque_max:
        boite = None  # masque qui ne situe pas l'article : le cadrage cherchera lui-même
    fond = FONDS[rd.fond] if diag.methode in ("détourage", "éclaircissement") else None
    return diag, ACadrer(image, boite, detoure=diag.methode == "détourage", fond=fond)


def alertes_lumiere(diag_lumiere, diag: DiagDetourage) -> list[str]:
    # Gros plan : sans fond, les remarques de lumière (balance reprise d'une autre photo) sont attendues.
    return [] if diag.methode == "gros plan" else list(diag_lumiere.alertes)


def alerte_taille(originale: Image.Image, reglages: Reglages) -> list[str]:
    if max(originale.size) >= reglages.export.taille_conseillee:
        return []
    return [Texte("petite_photo", largeur=originale.width, hauteur=originale.height)]


def _traiter_serie(
    entree: Path,
    photos: list[Path],
    sortie: Path,
    reglages: Reglages,
    detoureur,
    motifs: list[str],
    suffixe: str,
    originaux: set[Path],
    vignettes: bool,
    progression: tqdm,
    rapport: Rapport,
) -> None:
    preparees = []

    def finir(photo, sans: bool, masque: Future | None) -> None:
        try:
            if isinstance(photo, Echec):
                raise photo.erreur
            diag, item = preparer(photo.corrigee, photo.diag.fond_visible, _MasqueAttendu(masque), reglages, sans)
            avant = _vignette(photo.originale) if vignettes else None
            alertes = alerte_taille(photo.originale, reglages) + alertes_lumiere(photo.diag, diag)
            defauts = controler(
                photo.originale, photo.corrigee, photo.diag, diag, reglages.controle, reglages.lumiere, reglages.detourage
            )
        except Exception as erreur:  # une photo ratée ne doit pas arrêter le lot
            rapport.echecs.append((photo.chemin.relative_to(entree), message_erreur(erreur)))
        else:
            preparees.append((photo.chemin, avant, alertes, diag, item, defauts))
        progression.update()

    # Le modèle de détourage (≈ 90 % du temps) travaille sur les photos suivantes pendant que
    # la précédente est composée : il ne s'arrête jamais. File courte : mémoire bornée.
    en_vol: deque = deque()
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="modele") as modele:
        for photo in photos_corrigees(photos, reglages):
            progression.set_postfix_str(photo.chemin.name, refresh=False)
            sans = not isinstance(photo, Echec) and any(fnmatch(photo.chemin.name.lower(), m.lower()) for m in motifs)
            besoin = not isinstance(photo, Echec) and photo.diag.fond_visible and not sans
            en_vol.append((photo, sans, modele.submit(detoureur.masque, photo.corrigee) if besoin else None))
            if len(en_vol) > _AVANCE_MODELE:
                finir(*en_vol.popleft())
        while en_vol:
            finir(*en_vol.popleft())

    # Le cadrage attend toute la série : l'échelle commune dépend du plus grand article.
    cadrees = cadrer_serie([p[4] for p in preparees], reglages.cadrage)

    e = reglages.export
    pris: set[str] = set()
    for (chemin, avant, lumiere, diag, _, defauts), cadree in zip(preparees, cadrees):
        destination = sortie / nom_sortie(chemin, pris, suffixe)
        source = chemin.relative_to(entree)
        try:
            if destination.resolve() in originaux:
                raise RuntimeError(Texte("ecraserait_original", nom=destination.name))
            qualite = exporter(cadree.image, destination, e.qualite_jpeg, e.poids_max, e.qualite_min)
        except Exception as erreur:
            rapport.echecs.append((source, message_erreur(erreur)))
            continue
        alertes = lumiere + cadree.alertes
        if qualite < e.qualite_jpeg:
            alertes.append(Texte("qualite_abaissee", qualite=qualite, ko=e.poids_max // 1000))
        rapport.resultats.append(
            ResultatPhoto(
                source,
                destination,
                diag.methode,
                diag.alertes,
                alertes,
                (avant, _vignette(cadree.image)) if vignettes else None,
                defauts,
            )
        )


def traiter_lot(
    entree: Path,
    sortie: Path,
    reglages: Reglages,
    detoureur,
    ne_pas_detourer: Iterable[str] = (),
    suffixe: str = SUFFIXE,
    vignettes: bool = False,
    barre: bool = False,
) -> Rapport:
    """Traite toutes les séries de entree vers sortie (arborescence reproduite)."""
    entree = Path(entree)
    lots = series(entree, sortie, suffixe)
    racine = entree.resolve()
    # Tout ce qui ressemble à une photo dans l'entrée est protégé, y compris ce qui n'est pas traité.
    originaux = {p.resolve() for dossier in [racine, *racine.rglob("*")] if dossier.is_dir() for p in lister_photos(dossier)}
    originaux -= {p for p in originaux if suffixe and p.stem.endswith(suffixe)}  # nos propres sorties

    rapport = Rapport()
    total = sum(len(photos) for _, photos in lots)
    with tqdm(total=total, desc="Photos", unit="photo", disable=not barre, dynamic_ncols=True) as progression:
        for relatif, photos in lots:
            _traiter_serie(
                racine, photos, sortie / relatif, reglages, detoureur, list(ne_pas_detourer),
                suffixe, originaux, vignettes, progression, rapport,
            )
    return rapport


METHODES_TEXTES = {
    "détourage": "methode_detourage",
    "éclaircissement": "methode_eclaircissement",
    "aucun": "methode_aucun",
    "gros plan": "methode_gros_plan",
    DEMANDE: "methode_demande",
}


def _t(cle: str, langue: str, **params) -> str:
    return traduire(Texte(cle, **params), langue)


def _liste(textes, langue: str) -> str:
    return SEPARATEURS[langue].join(traduire(t, langue) for t in textes)


def nom_methode(methode: str, langue: str = "fr") -> str:
    return _t(METHODES_TEXTES[methode], langue) if methode in METHODES_TEXTES else methode


def lignes_planche(rapport: Rapport, langue: str = "fr") -> list[Ligne]:
    """Lignes avant / après d'une planche de contrôle (lot traité avec vignettes=True)."""
    lignes = []
    for r in rapport.resultats:
        alertes = r.alertes_detourage + r.alertes
        legende = f"{nom_methode(r.methode, langue)}  {_t('poids_ko', langue, n=r.destination.stat().st_size // 1000)}"
        if r.defauts:
            titres = ", ".join(traduire(d.titre, langue).lower() for d in r.defauts)
            legende += "  | " + _t("planche_a_refaire", langue, titres=titres)
        lignes.append(Ligne(str(r.source), list(r.vignettes), legende + (f"  | {_liste(alertes, langue)}" if alertes else "")))
    return lignes


def _duree(secondes: float) -> str:
    minutes, secondes = divmod(round(secondes), 60)
    return f"{minutes} min {secondes:02d} s" if minutes else f"{secondes} s"


def resume(rapport: Rapport, sortie: Path, secondes: float, langue: str = "fr") -> str:
    """Résumé de fin de lot pour le terminal (français par défaut, ou anglais)."""
    noms = lambda resultats: ", ".join(str(r.source) for r in resultats)  # noqa: E731
    lignes = [_t("resume_termine", langue, duree=_duree(secondes), n=len(rapport.resultats), sortie=sortie)]
    if a_refaire := [r for r in rapport.resultats if r.defauts]:
        lignes.append(_t("resume_a_refaire", langue, n=len(a_refaire)))
        for r in a_refaire:
            lignes += [_t("resume_defaut", langue, source=r.source, titre=d.titre, message=d.message) for d in r.defauts]
    if detourees := rapport.avec("détourage"):
        lignes.append(_t("resume_detourees", langue, n=len(detourees)))
    if abandons := rapport.avec(*ABANDONS):
        lignes.append(_t("resume_abandons", langue, n=len(abandons)))
        lignes += [_t("resume_ligne", langue, source=r.source, texte=_liste(r.alertes_detourage, langue)) for r in abandons]
    if gros_plans := rapport.avec("gros plan"):
        lignes.append(_t("resume_gros_plans", langue, n=len(gros_plans), noms=noms(gros_plans)))
    if demandees := rapport.avec(DEMANDE):
        lignes.append(_t("resume_demandees", langue, n=len(demandees), noms=noms(demandees)))
    if a_verifier := [r for r in rapport.resultats if r.alertes]:
        lignes.append(_t("resume_a_verifier", langue, n=len(a_verifier)))
        lignes += [_t("resume_ligne", langue, source=r.source, texte=_liste(r.alertes, langue)) for r in a_verifier]
    if rapport.echecs:
        lignes.append(_t("resume_echecs", langue, n=len(rapport.echecs)))
        lignes += [_t("resume_ligne", langue, source=source, texte=traduire(erreur, langue)) for source, erreur in rapport.echecs]
    return "\n".join(lignes)
