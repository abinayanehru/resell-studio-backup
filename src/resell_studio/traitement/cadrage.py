"""Étape 3 : cadrage au format final et accentuation de la netteté.

Articles détourés : centrés avec une marge constante, à la même échelle pour toute une
série (un dossier), de sorte que deux vues du même article ont la même taille. Photos
sans détourage (gros plans, étiquettes, défauts) : simple recadrage au format, placé pour
ne pas couper ce qui compte. Rien n'est inventé, sauf le prolongement d'un fond déjà uni.
"""

import math
from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image, ImageOps

from .detourage import _bords
from ..reglages import FORMATS, ReglagesCadrage
from ..textes import Texte

Boite = tuple[float, float, float, float]  # x0, y0, x1, y1 en pixels (x1, y1 exclus)

_LUMA = np.array([0.299, 0.587, 0.114], dtype=np.float32)


@dataclass
class ACadrer:
    image: Image.Image
    boite: Boite | None = None  # article situé par le masque, même douteux
    detoure: bool = False  # image composée sur fond uni
    fond: tuple[int, int, int] | None = None  # couleur du fond uni (détouré ou fond éclairci)

    def a_l_echelle(self, r: ReglagesCadrage) -> bool:
        """Cadrable comme un article détouré : situé, et sur un fond uni qu'on peut prolonger.

        C'est le cas d'un fond éclairci réussi : la série garde alors une échelle homogène.
        """
        if self.boite is None or self.fond is None:
            return False
        return self.detoure or _fond_prolongeable(self.image, self.fond, r)


@dataclass
class Cadree:
    image: Image.Image
    alertes: list[str] = field(default_factory=list)


def boite_masque(masque: np.ndarray | None, seuil: float = 0.5) -> Boite | None:
    if masque is None:
        return None
    plein = masque > seuil
    lignes = np.flatnonzero(plein.any(axis=1))
    colonnes = np.flatnonzero(plein.any(axis=0))
    if not lignes.size:
        return None
    return (float(colonnes[0]), float(lignes[0]), float(colonnes[-1] + 1), float(lignes[-1] + 1))


def zone_importante(img: Image.Image, r: ReglagesCadrage) -> Boite | None:
    """Ce qui se distingue du pourtour : une étiquette sur un tissu, un vêtement sur le fond."""
    reduction = max(1, round(max(img.size) / 400))
    petite = img.reduce(reduction) if reduction > 1 else img
    rgb = np.asarray(petite, dtype=np.float32)
    bande = max(2, round(0.04 * min(rgb.shape[:2])))
    fond = np.median(_bords(rgb, bande), axis=0)
    ecart = cv2.GaussianBlur(np.linalg.norm(rgb - fond, axis=-1), (0, 0), 2.0)
    important = ecart > r.seuil_important
    if not 0.002 < important.mean() < 0.9:
        return None  # rien de distinct, ou tout l'est (gros plan de matière) : recadrage centré
    ys, xs = np.nonzero(important)
    x0, x1 = np.percentile(xs, [0.5, 99.5])
    y0, y1 = np.percentile(ys, [0.5, 99.5])
    return (x0 * reduction, y0 * reduction, (x1 + 1) * reduction, (y1 + 1) * reduction)


def _marge_px(taille: tuple[int, int], r: ReglagesCadrage) -> float:
    return r.marge * min(taille)


def echelle_propre(boite: Boite, taille: tuple[int, int], r: ReglagesCadrage) -> float:
    """Échelle (pixels finaux par pixel d'origine) qui fait tenir l'article dans les marges."""
    m = _marge_px(taille, r)
    return min((taille[0] - 2 * m) / (boite[2] - boite[0]), (taille[1] - 2 * m) / (boite[3] - boite[1]))


def echelles_serie(propres: list[float], r: ReglagesCadrage) -> list[float]:
    """Échelle de chaque article : la même pour toute la série, fixée par le plus grand.

    Un article bien plus grand que les autres (photo prise de plus près) garde sa propre
    échelle : sinon il rapetisserait toute la série.
    """
    if not propres:
        return []
    if r.echelle == "photo":
        return [min(s, r.agrandissement_max) for s in propres]
    mediane = float(np.median(propres))
    # À deux photos, impossible de dire laquelle est l'exception : pas d'écartement.
    normales = [s for s in propres if len(propres) < 3 or s >= r.ecart_echelle * mediane]
    commune = min(min(normales), r.agrandissement_max)
    return [min(s, commune) for s in propres]


def _extraire(img: Image.Image, fenetre: Boite, taille: tuple[int, int], fond) -> Image.Image:
    """Fenêtre de l'image d'origine mise au format ; ce qui dépasse est rempli par le fond."""
    x0, y0, x1, y1 = fenetre
    gauche, haut = max(0, math.ceil(-x0)), max(0, math.ceil(-y0))
    droite, bas = max(0, math.ceil(x1 - img.width)), max(0, math.ceil(y1 - img.height))
    if gauche or haut or droite or bas:
        img = ImageOps.expand(img, (gauche, haut, droite, bas), fill=fond)
        x0, x1, y0, y1 = x0 + gauche, x1 + gauche, y0 + haut, y1 + haut
    return img.resize(taille, Image.Resampling.LANCZOS, box=(x0, y0, x1, y1), reducing_gap=3.0)


def _placer(centre: float, longueur: float, limite: float) -> float:
    """Début d'une fenêtre centrée sur centre, ramenée dans l'image si elle y tient."""
    if longueur >= limite:
        return (limite - longueur) / 2
    return min(max(centre - longueur / 2, 0.0), limite - longueur)


def cadrer_detoure(item: ACadrer, echelle: float, taille: tuple[int, int]) -> Cadree:
    x0, y0, x1, y1 = item.boite
    largeur, hauteur = taille[0] / echelle, taille[1] / echelle
    fx0 = (x0 + x1 - largeur) / 2
    fy0 = (y0 + y1 - hauteur) / 2
    # Article coupé par un bord de la photo (long manteau) : la fenêtre s'arrête à ce même
    # bord, sinon une bande de fond uni apparaîtrait sous un vêtement tranché net.
    W, H = item.image.size
    if y1 >= H - 1 and y0 > 1:
        fy0 = H - hauteur
    elif y0 <= 1 and y1 < H - 1:
        fy0 = 0.0
    if x1 >= W - 1 and x0 > 1:
        fx0 = W - largeur
    elif x0 <= 1 and x1 < W - 1:
        fx0 = 0.0
    return Cadree(_extraire(item.image, (fx0, fy0, fx0 + largeur, fy0 + hauteur), taille, item.fond))


def _fond_prolongeable(img: Image.Image, fond, r: ReglagesCadrage) -> bool:
    rgb = np.asarray(img, dtype=np.float32)
    ecart = np.linalg.norm(_bords(rgb, max(2, round(0.02 * min(rgb.shape[:2])))) - np.asarray(fond), axis=-1)
    return float(np.median(ecart)) <= r.ecart_prolongement and float(np.percentile(ecart, 90)) <= 2 * r.ecart_prolongement


def cadrer_sans_detourage(item: ACadrer, taille: tuple[int, int], r: ReglagesCadrage) -> Cadree:
    """Plus grande fenêtre au format, sans zoom, placée sur ce qui compte.

    Si l'article ne tient pas dans le format, un fond éclairci (déjà uni) est prolongé ;
    un vrai fond d'origine ne l'est pas : la photo est alors coupée, et on le signale.
    """
    img = item.image
    W, H = img.size
    ratio = taille[0] / taille[1]
    largeur, hauteur = (H * ratio, float(H)) if W / H > ratio else (float(W), W / ratio)
    trouvee = item.boite or zone_importante(img, r)
    zx0, zy0, zx1, zy1 = trouvee or (0.0, 0.0, float(W), float(H))
    cx, cy = (zx0 + zx1) / 2, (zy0 + zy1) / 2
    alertes = []

    if zx1 - zx0 > largeur + 1 or zy1 - zy0 > hauteur + 1:
        if item.fond is not None and _fond_prolongeable(img, item.fond, r):
            m = r.marge * min(zx1 - zx0, zy1 - zy0)
            largeur, hauteur = max(zx1 - zx0 + 2 * m, largeur), max(zy1 - zy0 + 2 * m, hauteur)
            if largeur / hauteur > ratio:
                hauteur = largeur / ratio
            else:
                largeur = hauteur * ratio
        elif trouvee is not None:
            alertes.append(Texte("format_coupe"))

    fx0, fy0 = _placer(cx, largeur, W), _placer(cy, hauteur, H)
    return Cadree(_extraire(img, (fx0, fy0, fx0 + largeur, fy0 + hauteur), taille, item.fond), alertes)


def accentuer(img: Image.Image, r: ReglagesCadrage) -> Image.Image:
    """Masque flou sur la luminance seule : la netteté monte sans franges colorées."""
    if r.nettete <= 0:
        return img
    rgb = np.asarray(img, dtype=np.float32)
    luma = rgb @ _LUMA
    detail = luma - cv2.GaussianBlur(luma, (0, 0), r.rayon_nettete)
    if r.seuil_nettete > 0:
        # Seuil progressif : sous le seuil rien n'est renforcé, pleinement à deux fois le seuil.
        detail *= np.clip((np.abs(detail) - r.seuil_nettete) / r.seuil_nettete, 0.0, 1.0)
    detail = np.clip(detail, -r.limite_nettete, r.limite_nettete)
    sortie = rgb + r.nettete * detail[..., None]
    return Image.fromarray(np.clip(np.rint(sortie), 0, 255).astype(np.uint8), "RGB")


def echelles_items(infos: list[tuple[Boite | None, bool]], r: ReglagesCadrage) -> list[float | None]:
    """Échelle de chaque photo d'une série d'après (boîte, cadrable à l'échelle) ; None = recadrage simple."""
    taille = FORMATS[r.format]
    indices = [i for i, (boite, ok) in enumerate(infos) if ok and boite is not None]
    echelles: list[float | None] = [None] * len(infos)
    propres = [echelle_propre(infos[i][0], taille, r) for i in indices]
    for i, s in zip(indices, echelles_serie(propres, r)):
        echelles[i] = s
    return echelles


def cadrer(item: ACadrer, echelle: float | None, commune: float, r: ReglagesCadrage) -> Cadree:
    """Cadre une photo de la série (échelle venant de echelles_items) et accentue sa netteté."""
    taille = FORMATS[r.format]
    if echelle is not None:
        cadree = cadrer_detoure(item, echelle, taille)
        if r.echelle == "serie" and echelle < 0.999 * commune:
            cadree.alertes.append(Texte("echelle_propre"))
    else:
        cadree = cadrer_sans_detourage(item, taille, r)
    cadree.image = accentuer(cadree.image, r)
    return cadree


def cadrer_serie(items: list[ACadrer], r: ReglagesCadrage) -> list[Cadree]:
    echelles = echelles_items([(item.boite, item.a_l_echelle(r)) for item in items], r)
    commune = max((e for e in echelles if e is not None), default=0.0)
    return [cadrer(item, e, commune, r) for item, e in zip(items, echelles)]
