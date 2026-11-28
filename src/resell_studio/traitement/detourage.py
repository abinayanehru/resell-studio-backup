"""Étape 2 : détourage du vêtement et pose sur un fond uni.

Le masque vient d'un modèle rembg exécuté en local. Il est nettoyé et contrôlé,
puis le vêtement est recomposé sur le nouveau fond en retirant, dans les pixels
de bord, la part de couleur qui venait de l'ancien fond : pas de halo ni de liseré.
Si le masque est douteux, on se contente d'éclaircir le fond d'origine.
"""

from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image

from .lumiere import epaule, image_vers_lineaire, lineaire_vers_octets, maxi_canaux, srgb_vers_lineaire
from ..reglages import FONDS, ReglagesDetourage
from ..textes import Texte


@dataclass
class DiagDetourage:
    methode: str = "détourage"
    part_masque: float = 0.0
    part_trous: float = 0.0
    part_incertaine: float = 0.0
    contraste: float = 0.0
    alertes: list[str] = field(default_factory=list)
    # Masque nettoyé (0 à 1) quand il situe l'article, même douteux ; sert au cadrage.
    masque: np.ndarray | None = field(default=None, repr=False)

    def resume(self) -> str:
        texte = (
            f"{self.methode}  silhouette {self.part_masque:.0%}  trous {self.part_trous:.1%}"
            f"  bords flous {self.part_incertaine:.0%}  contraste {self.contraste:.0f}"
        )
        if self.alertes:
            texte += "  | " + " ; ".join(self.alertes)
        return texte


class Detoureur:
    """Charge le modèle à la première utilisation (quelques secondes), puis le réutilise."""

    def __init__(self, modele: str):
        self.modele = modele
        self._session = None

    def masque(self, img: Image.Image) -> np.ndarray:
        """Opacité du vêtement par pixel, entre 0 (fond) et 1 (vêtement)."""
        from rembg import new_session, remove  # import tardif : rembg est long à charger

        if self._session is None:
            # Processeur local imposé : onnxruntime propose aussi un moteur « Azure » (calcul
            # à distance) qui ne doit jamais être choisi.
            self._session = new_session(self.modele, providers=["CPUExecutionProvider"])
        return np.asarray(remove(img, session=self._session, only_mask=True), dtype=np.float32) / 255.0


def nettoyer_masque(
    alpha: np.ndarray, r: ReglagesDetourage, rgb: np.ndarray | None = None
) -> tuple[np.ndarray, float]:
    """Retire les morceaux isolés, bouche les petits trous ; renvoie la part de trous suspects.

    Un grand trou dont le contenu a la couleur du fond est normal (fond vu entre le cintre
    et les épaules, entre deux bretelles) ; sinon c'est un morceau de vêtement oublié.
    """
    alpha = alpha.copy()
    binaire = (alpha > 0.5).astype(np.uint8)
    n, etiquettes, stats, _ = cv2.connectedComponentsWithStats(binaire, connectivity=8)
    if n <= 1:
        return np.zeros_like(alpha), 0.0
    aires = stats[1:, cv2.CC_STAT_AREA]
    garder = np.zeros(n, dtype=bool)
    garder[1:] = aires >= r.petits_morceaux * aires.max()
    binaire = garder[etiquettes].astype(np.uint8)
    # Le flou résiduel autour des morceaux supprimés part avec eux.
    alpha *= cv2.dilate(binaire, np.ones((7, 7), np.uint8))

    # Trous = zones hors masque qui ne touchent pas le bord de l'image.
    h, w = binaire.shape
    n, etiquettes, stats, _ = cv2.connectedComponentsWithStats(1 - binaire, connectivity=4)
    x, y, bw, bh, aires = stats.T
    trou = ~((x == 0) | (y == 0) | (x + bw == w) | (y + bh == h))
    trou[0] = False  # étiquette 0 = le masque lui-même
    petit = trou & (aires < r.petits_trous * h * w)
    alpha[petit[etiquettes]] = 1.0
    grands = np.flatnonzero(trou & ~petit)
    silhouette = int(binaire.sum() + aires[petit].sum() + aires[grands].sum())
    if rgb is not None and grands.size:
        couleur_fond = np.median(rgb[~binaire.astype(bool)][::7], axis=0)
        grands = [
            i for i in grands if np.linalg.norm(np.median(rgb[etiquettes == i], axis=0) - couleur_fond) >= r.contraste_min
        ]
    return alpha, int(sum(aires[i] for i in grands)) / max(silhouette, 1)


def _contraste(rgb: np.ndarray, binaire: np.ndarray) -> float:
    """Écart (0-255) entre la couleur médiane du vêtement et celle du fond, loin des bords."""
    noyau = np.ones((15, 15), np.uint8)
    dedans = cv2.erode(binaire.astype(np.uint8), noyau).astype(bool)
    dehors = cv2.erode((~binaire).astype(np.uint8), noyau).astype(bool)
    if not dedans.any() or not dehors.any():
        return 0.0
    return float(np.linalg.norm(np.median(rgb[dedans], axis=0) - np.median(rgb[dehors], axis=0)))


def _ombre(alpha: np.ndarray, r: ReglagesDetourage) -> np.ndarray:
    h = alpha.shape[0]
    decalage = max(1, round(r.ombre_decalage * h))
    decale = np.zeros_like(alpha)
    decale[decalage:] = alpha[:-decalage]
    return cv2.GaussianBlur(decale, (0, 0), r.ombre_flou * h) * r.ombre_opacite


def composer(
    img: Image.Image, alpha: np.ndarray, r: ReglagesDetourage, couleur: tuple[int, int, int] | None = None
) -> Image.Image:
    """Pose le vêtement sur le fond uni (FONDS[r.fond] ou couleur), en lumière linéaire."""
    lin = image_vers_lineaire(img)

    # Couleur locale de l'ancien fond près de chaque bord (moyenne pondérée par 1 - alpha).
    sigma = 0.01 * max(alpha.shape)
    poids = 1.0 - alpha
    ancien_fond = cv2.GaussianBlur(lin * poids[..., None], (0, 0), sigma) / np.maximum(
        cv2.GaussianBlur(poids, (0, 0), sigma)[..., None], 1e-4
    )
    # Couleur propre du vêtement : on retire la part d'ancien fond mélangée au bord. Calculée
    # avec le masque d'origine : avec le masque resserré, un pixel de bord en réalité opaque
    # serait « dé-mélangé » à tort et assombri (liseré sombre).
    a = alpha[..., None]
    vetement = np.clip((lin - (1.0 - a) * ancien_fond) / np.maximum(a, 1e-3), 0.0, 1.0)

    # Le masque resserré ne sert qu'au mélange final : pas de liseré de l'ancien fond.
    if r.retrait_bord_px > 0:
        alpha = cv2.erode(alpha, np.ones((3, 3), np.uint8), iterations=r.retrait_bord_px)
        a = alpha[..., None]

    fond = srgb_vers_lineaire(np.array(couleur or FONDS[r.fond], dtype=np.float32) / 255.0)
    nouveau_fond = np.broadcast_to(fond, lin.shape)
    if r.ombre:
        nouveau_fond = nouveau_fond * (1.0 - _ombre(alpha, r))[..., None]

    sortie = a * vetement + (1.0 - a) * nouveau_fond
    return Image.fromarray(lineaire_vers_octets(sortie), "RGB")


def _bords(tableau: np.ndarray, bande: int) -> np.ndarray:
    """Pixels de la bande qui longe le bord de l'image, à plat."""
    canaux = tableau.shape[2:]
    return np.concatenate(
        [
            tableau[:bande].reshape(-1, *canaux),
            tableau[-bande:].reshape(-1, *canaux),
            tableau[:, :bande].reshape(-1, *canaux),
            tableau[:, -bande:].reshape(-1, *canaux),
        ]
    )


def eclaircir_fond(
    img: Image.Image, r: ReglagesDetourage, alpha: np.ndarray | None = None
) -> tuple[Image.Image, bool]:
    """Solution de secours : ramène les pixels proches de la couleur du fond vers le fond uni.

    Le vêtement, plus éloigné en couleur, n'est pas touché ; les ombres et le grain du fond
    d'origine restent, mais décalés vers la nouvelle teinte. Le fond est mesuré sur le
    pourtour de l'image (hors masque s'il est fourni). S'il n'est ni clair ni neutre, ce
    n'est pas un fond de prise de vue : la photo est rendue telle quelle (False).
    """
    rgb = np.asarray(img, dtype=np.float32)
    bande = max(4, round(0.04 * min(rgb.shape[:2])))
    bord = _bords(rgb, bande)
    if alpha is not None:
        hors_masque = _bords(alpha, bande) < 0.5
        if hors_masque.mean() > 0.2:
            bord = bord[hors_masque]
    ancien = np.median(bord, axis=0)
    if ancien.mean() < r.fond_clair_min or ancien.max() - ancien.min() > r.fond_ecart_teinte_max:
        return img, False
    if alpha is not None:
        # Fond local (un fond éclairé par une fenêtre varie d'un côté à l'autre) : moyenne des
        # pixels alentour hors masque ET proches du fond global (un masque raté ne doit pas
        # faire passer le vêtement pour du fond) ; loin de tout fond, couleur globale.
        sigma = 0.03 * max(rgb.shape[:2])
        proche = np.linalg.norm(rgb - ancien, axis=-1) < r.ecart_fond_nul
        poids = ((alpha < 0.5) & proche).astype(np.float32)
        somme = cv2.GaussianBlur(poids, (0, 0), sigma)[..., None]
        local = cv2.GaussianBlur(rgb * poids[..., None], (0, 0), sigma) / np.maximum(somme, 1e-3)
        confiance = np.clip(somme / 0.2, 0.0, 1.0)
        ancien = confiance * local + (1.0 - confiance) * ancien
    ecart = np.linalg.norm(rgb - ancien, axis=-1)
    poids = np.clip((r.ecart_fond_nul - ecart) / (r.ecart_fond_nul - r.ecart_fond_plein), 0.0, 1.0)
    if alpha is not None:
        # Même douteux, le masque situe en général le vêtement : on ne le teinte pas (sinon une
        # chemise blanche virerait au beige par endroits). S'il a raté le vêtement, le critère
        # de couleur ci-dessus protège encore les vêtements colorés.
        poids *= 1.0 - cv2.GaussianBlur(alpha, (0, 0), 3.0)
    poids = cv2.GaussianBlur(poids, (0, 0), 2.0)[..., None]

    # Gain en lumière linéaire (et non décalage) : un vêtement blanc plus clair que le fond
    # garde son relief, compressé en douceur sous le blanc au lieu d'être brûlé.
    lin = image_vers_lineaire(img)
    nouveau = srgb_vers_lineaire(np.array(FONDS[r.fond], dtype=np.float32) / 255.0)
    gain = 1.0 + poids * (nouveau / np.maximum(srgb_vers_lineaire(ancien / 255.0), 1e-3) - 1.0)
    lin = lin * gain
    maxi = maxi_canaux(lin)
    # Seul le vêtement (zones peu ou pas éclaircies) a besoin d'être protégé : la compression
    # est dosée par 1 - poids, et un pixel de fond qui dépasse le blanc devient simplement blanc.
    vetement = poids[..., 0] < 0.5
    blanc = float(maxi[vetement].max()) if vetement.any() else 1.0
    genou = float(srgb_vers_lineaire(np.float32(r.genou_secours / 255.0)))
    compression = epaule(maxi, genou, blanc) / np.maximum(maxi, 1e-6)
    lin *= poids + (1.0 - poids) * compression
    return Image.fromarray(lineaire_vers_octets(lin), "RGB"), True


def detourer(
    img: Image.Image, detoureur: Detoureur, r: ReglagesDetourage, fond_visible: bool = True
) -> tuple[Image.Image, DiagDetourage]:
    """fond_visible : l'étape 1 a trouvé un fond de prise de vue (faux pour un gros plan)."""
    diag = DiagDetourage()
    if not fond_visible:
        diag.methode = "gros plan"
        diag.alertes.append(Texte("pas_de_fond_visible"))
        return img, diag

    rgb = np.asarray(img, dtype=np.float32)
    alpha, diag.part_trous = nettoyer_masque(detoureur.masque(img), r, rgb)
    binaire = alpha > 0.5
    if (_bords(alpha, 2) > 0.5).mean() > r.bord_couvert_max:
        diag.methode = "gros plan"
        diag.alertes.append(Texte("remplit_le_cadre"))
        return img, diag
    diag.masque = alpha
    diag.part_masque = float(binaire.mean())
    diag.part_incertaine = float(((alpha > 0.1) & (alpha < 0.9)).sum() / max(binaire.sum(), 1))
    diag.contraste = _contraste(rgb, binaire)

    if diag.part_masque < r.masque_min:
        diag.alertes.append(Texte("masque_petit"))
    if diag.part_masque > r.masque_max:
        diag.alertes.append(Texte("masque_grand"))
    if diag.part_trous > r.trous_max:
        diag.alertes.append(Texte("masque_troue"))
    if diag.part_incertaine > r.incertitude_max:
        diag.alertes.append(Texte("contours_incertains"))
    if diag.contraste < r.contraste_min:
        diag.alertes.append(Texte("clair_sur_clair"))

    if diag.alertes:
        resultat, eclairci = eclaircir_fond(img, r, alpha)
        if eclairci:
            diag.methode = "éclaircissement"
            diag.alertes.append(Texte("fond_eclairci"))
        else:
            diag.methode = "aucun"
            diag.alertes.append(Texte("fond_pas_neutre"))
        return resultat, diag
    return composer(img, alpha, r), diag
