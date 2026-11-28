"""Session de l'interface : photos déposées, analyse en arrière-plan, aperçus et zip.

Le détourage (≈ 13 s par photo) n'est calculé qu'une fois par photo, en arrière-plan ;
ensuite chaque réglage ne relance que la lumière de goût, la composition et le cadrage
(1 à 2 s). Les photos déposées restent en mémoire : les fichiers d'origine ne sont
jamais touchés.
"""

import io
import queue
import threading
import uuid
import zipfile
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from ..traitement.cadrage import Boite, cadrer, cadrer_serie, echelles_items
from ..config import lire_config, prereglage_par_defaut, reglages_depuis, suffixe_de, valeurs_completes
from ..traitement.controle import Defaut, controler
from ..traitement.detourage import Detoureur, detourer
from ..traitement.fichiers import charger, encoder, redimensionner
from ..traitement.lot import alerte_taille, alertes_lumiere, preparer
from ..traitement.lumiere import (
    Diagnostic,
    Mesure,
    Reference,
    ajuster_rendu,
    corriger_lumiere,
    mesurer,
    references_seance,
)
from ..traitement.pipeline import nom_sortie
from ..reglages import Reglages
from ..textes import Texte, message_de, traduire


class MasqueFixe:
    """Détoureur qui rend un masque déjà calculé (même interface que Detoureur)."""

    def __init__(self, masque: np.ndarray):
        self._masque = masque

    def masque(self, img: Image.Image) -> np.ndarray:
        return self._masque.astype(np.float32) / 255.0


@dataclass
class PhotoAtelier:
    id: str
    nom: str
    originale: Image.Image
    mesure: Mesure | None
    reference: str | None = None  # nom de la photo dont on reprend la balance des blancs
    reference_utilisee: str | None = "?"
    reference_fond: np.ndarray | None = None
    corrigee: Image.Image | None = None
    diag_lumiere: Diagnostic | None = None
    masque: np.ndarray | None = None  # uint8, pour la mémoire
    etat: str = "attente"  # attente, analyse, prete, erreur
    erreur: str | None = None
    ne_pas_detourer: bool = False
    version: int = 0  # change à chaque modification : clé du cache d'aperçus
    # Issu du dernier rendu : sert à l'échelle commune de la série.
    boite: Boite | None = None
    a_l_echelle: bool = False
    methode: str | None = None
    alertes: list[str] = field(default_factory=list)
    defauts: list[Defaut] = field(default_factory=list)  # photo à refaire, et pourquoi


def _vignette_jpeg(img: Image.Image, cote: int) -> bytes:
    copie = img.copy()
    copie.thumbnail((cote, cote), Image.Resampling.LANCZOS)
    return encoder(copie, 85)[0]


class Atelier:
    def __init__(self, config_chemin: Path, detoureur=None):
        self.config_chemin = config_chemin
        self.config = lire_config(config_chemin)
        self.detoureur = detoureur
        self.photos: dict[str, PhotoAtelier] = {}
        self.verrou = threading.RLock()
        self._file: queue.Queue[str] = queue.Queue()
        self._en_file: set[str] = set()
        self._cache: OrderedDict = OrderedDict()
        self._derniers_reglages = reglages_depuis(self.config)[1]
        # Appelé quand des photos sont ajoutées ou retirées (la fenêtre de l'application s'en
        # sert pour ne demander confirmation à la fermeture que s'il y a des photos).
        self.au_changement = None
        threading.Thread(target=self._travailler, daemon=True, name="analyse").start()

    # --- réglages ---------------------------------------------------------------

    def prereglages(self) -> dict[str, dict]:
        self.config = lire_config(self.config_chemin)  # relu : une modification du fichier est prise en compte
        return {nom: valeurs_completes(self.config, nom) for nom in self.config["prereglages"]}

    def prereglage_defaut(self) -> str:
        return prereglage_par_defaut(self.config)

    def reglages(self, prereglage: str | None, surcharges: dict) -> Reglages:
        return reglages_depuis(self.config, prereglage, surcharges)[1]

    # --- photos -----------------------------------------------------------------

    def ajouter(self, nom: str, octets: bytes) -> PhotoAtelier:
        """Charge une photo déposée (exception si ce n'est pas une image lisible)."""
        e = Reglages().export
        originale = redimensionner(charger(io.BytesIO(octets), e.taille_max, e.taille_min), e.taille_max)
        mesure = mesurer(originale, Reglages().lumiere)
        photo = PhotoAtelier(uuid.uuid4().hex[:12], Path(nom).name, originale, mesure)
        with self.verrou:
            self.photos[photo.id] = photo
            self.photos = dict(sorted(self.photos.items(), key=lambda kv: (kv[1].nom.lower(), kv[0])))
            self._recalculer_references()
        self._signaler()
        return photo

    def retirer(self, id: str) -> None:
        with self.verrou:
            self.photos.pop(id, None)
            self._recalculer_references()
        self._signaler()

    def _signaler(self) -> None:
        if self.au_changement is not None:
            self.au_changement(len(self.photos))

    def ne_pas_detourer(self, id: str, valeur: bool) -> None:
        with self.verrou:
            photo = self.photos[id]
            photo.ne_pas_detourer = valeur
            photo.version += 1

    def _recalculer_references(self) -> None:
        """Référence de séance (gros plans → balance d'une photo sur cintre), dans l'ordre des noms."""
        photos = list(self.photos.values())
        references = references_seance([p.nom for p in photos], [p.mesure for p in photos], Reglages().lumiere)
        for photo, reference in zip(photos, references):
            photo.reference = reference.nom if reference else None
            photo.reference_fond = reference.fond if reference else None
            if photo.reference != photo.reference_utilisee and photo.id not in self._en_file:
                if photo.etat == "prete":
                    photo.etat = "attente"
                self._en_file.add(photo.id)
                self._file.put(photo.id)

    def _travailler(self) -> None:
        while True:
            id = self._file.get()
            try:
                self._analyser(id)
            except Exception as erreur:  # une photo ratée ne doit pas bloquer les autres
                with self.verrou:
                    if id in self.photos:
                        self.photos[id].etat, self.photos[id].erreur = "erreur", message_de(erreur)

    def _analyser(self, id: str) -> None:
        with self.verrou:
            self._en_file.discard(id)
            photo = self.photos.get(id)
            if photo is None:
                return
            photo.etat = "analyse"
            reference = Reference(photo.reference, photo.reference_fond) if photo.reference else None
            nom_reference = photo.reference
        r = Reglages()
        if photo.corrigee is None or photo.reference_utilisee != nom_reference:
            corrigee, diag = corriger_lumiere(photo.originale, r.lumiere, reference)
            with self.verrou:
                photo.corrigee, photo.diag_lumiere, photo.reference_utilisee = corrigee, diag, nom_reference
                photo.version += 1
        if photo.diag_lumiere.fond_visible and photo.masque is None:
            detoureur = self.detoureur or Detoureur(self._derniers_reglages.detourage.modele)
            self.detoureur = detoureur
            masque = detoureur.masque(photo.corrigee)
            with self.verrou:
                photo.masque = np.rint(masque * 255).astype(np.uint8)
                photo.version += 1
        # Défauts à la prise de vue (flou, sombre, coupé, couleur) : jugés sur le détourage
        # réel, même si la photo est marquée « ne pas détourer ».
        reglages = self._derniers_reglages
        masque = MasqueFixe(photo.masque) if photo.masque is not None else None
        _, diag = detourer(photo.corrigee, masque, reglages.detourage, photo.diag_lumiere.fond_visible)
        defauts = controler(
            photo.originale, photo.corrigee, photo.diag_lumiere, diag, reglages.controle, reglages.lumiere, reglages.detourage
        )
        with self.verrou:
            photo.defauts = defauts
        # Premier rendu : situe l'article pour l'échelle commune de la série.
        self._preparer(photo, reglages)
        with self.verrou:
            if photo.reference_utilisee == photo.reference:
                photo.etat = "prete"

    def etat(self, langue: str = "fr") -> list[dict]:
        with self.verrou:
            return [
                {
                    "id": p.id,
                    "nom": p.nom,
                    "etat": p.etat,
                    "erreur": p.erreur and traduire(p.erreur, langue),
                    "methode": p.methode,
                    "alertes": [traduire(a, langue) for a in p.alertes],
                    "ne_pas_detourer": p.ne_pas_detourer,
                    "defauts": [
                        {"code": d.code, "titre": traduire(d.titre, langue), "message": traduire(d.message, langue)}
                        for d in p.defauts
                    ],
                }
                for p in self.photos.values()
            ]

    # --- rendu --------------------------------------------------------------------

    def _preparer(self, photo: PhotoAtelier, r: Reglages):
        """Lumière de goût + détourage (masque en cache) ; met à jour les infos de cadrage."""
        ajustee = ajuster_rendu(photo.corrigee, r.lumiere)
        detoureur = MasqueFixe(photo.masque) if photo.masque is not None else None
        diag, item = preparer(ajustee, photo.diag_lumiere.fond_visible, detoureur, r, photo.ne_pas_detourer)
        with self.verrou:
            photo.boite, photo.a_l_echelle = item.boite, item.a_l_echelle(r.cadrage)
            photo.methode = diag.methode
            # Gros plan : le badge suffit, « pas de fond visible » n'est pas un problème.
            propres = [] if diag.methode == "gros plan" else diag.alertes
            photo.alertes = alerte_taille(photo.originale, r) + propres + alertes_lumiere(photo.diag_lumiere, diag)
        return diag, item

    def avant(self, id: str) -> bytes:
        return _vignette_jpeg(self.photos[id].originale, 1600)

    def vignette(self, id: str) -> bytes:
        return _vignette_jpeg(self.photos[id].originale, 320)

    def apres(self, id: str, r: Reglages) -> tuple[bytes, dict]:
        """Image finale de cette photo, telle qu'elle sera dans le zip (sauf si la série change)."""
        with self.verrou:
            photo = self.photos[id]
            if photo.etat != "prete":
                raise PasPrete(photo.etat)
            # L'échelle commune dépend des autres photos prêtes : elles font partie de la clé.
            serie = tuple((p.id, p.version) for p in self.photos.values() if p.etat == "prete" and p is not photo)
            cle = (id, photo.version, r, serie)
            if cle in self._cache:
                self._cache.move_to_end(cle)
                return self._cache[cle]
        self._derniers_reglages = r
        _, item = self._preparer(photo, r)
        with self.verrou:
            if self.photos.get(id) is not photo:
                raise PasPrete("retirée")
            # La photo compte même si une nouvelle venue l'a remise en analyse entre-temps.
            series = [p for p in self.photos.values() if p.etat == "prete" or p is photo]
            echelles = echelles_items([(p.boite, p.a_l_echelle) for p in series], r.cadrage)
            echelle = echelles[series.index(photo)]
        commune = max((e for e in echelles if e is not None), default=0.0)
        cadree = cadrer(item, echelle, commune, r.cadrage)
        e = r.export
        donnees, qualite = encoder(cadree.image, e.qualite_jpeg, e.poids_max, e.qualite_min)
        alertes = photo.alertes + cadree.alertes
        if qualite < e.qualite_jpeg:
            alertes.append(Texte("qualite_abaissee", qualite=qualite, ko=e.poids_max // 1000))
        resultat = donnees, {"methode": photo.methode, "alertes": alertes, "poids": len(donnees)}
        with self.verrou:
            self._cache[cle] = resultat
            while len(self._cache) > 48:
                self._cache.popitem(last=False)
        return resultat

    def en_cours(self) -> int:
        with self.verrou:
            return sum(p.etat in ("attente", "analyse") for p in self.photos.values())

    def zip(self, r: Reglages) -> bytes:
        """Toutes les photos prêtes, cadrées ensemble (échelle commune), dans un zip."""
        with self.verrou:
            series = [p for p in self.photos.values() if p.etat == "prete"]
        items = [self._preparer(p, r)[1] for p in series]
        cadrees = cadrer_serie(items, r.cadrage)
        tampon, pris = io.BytesIO(), set()
        e = r.export
        with zipfile.ZipFile(tampon, "w", zipfile.ZIP_STORED) as archive:  # JPEG : déjà compressé
            for photo, cadree in zip(series, cadrees):
                donnees, _ = encoder(cadree.image, e.qualite_jpeg, e.poids_max, e.qualite_min)
                archive.writestr(nom_sortie(Path(photo.nom), pris, suffixe_de(self.config)), donnees)
        return tampon.getvalue()


class PasPrete(Exception):
    pass
