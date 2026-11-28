"""Étape 7 : avertir avant de publier une mauvaise photo.

Quatre défauts qu'aucune retouche ne rattrape vraiment : photo floue, trop sombre,
vêtement coupé au bord, dominante de couleur qui persiste après correction. Chacun vient
avec une phrase qui explique le problème et comment refaire la photo.

Les mesures se font sur la photo d'origine (réduite à la taille de travail) et sur la
photo corrigée, avant la pose sur le fond uni : c'est là que se voient les vrais défauts.
"""

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from .detourage import DiagDetourage, _bords
from .lumiere import Diagnostic, _saturation, image_vers_lineaire
from ..reglages import ReglagesControle, ReglagesDetourage, ReglagesLumiere
from ..textes import Mot, Texte, traduire

_LUMA = np.array([0.299, 0.587, 0.114], dtype=np.float32)


@dataclass(frozen=True)
class Defaut:
    code: str  # flou, sombre, coupe, dominante, melange
    titre: Texte  # court, pour un badge
    message: Texte  # le problème, puis comment refaire la photo

    def texte(self, langue: str = "fr") -> str:
        return traduire(Texte("defaut_texte", titre=self.titre, message=self.message), langue)


# --- mesures ---------------------------------------------------------------------


def largeur_flou(img: Image.Image, zone: np.ndarray | None = None) -> float | None:
    """Largeur (≈ σ en pixels) des contours les plus nets de la zone ; None si aucun contour.

    Pour un bord flouté par une gaussienne de largeur σ, le rapport entre la pente maximale
    et la courbure maximale vaut ≈ σ : la mesure ne dépend pas du contraste du bord. On
    retient les contours les plus nets : une seule zone nette suffit à montrer que la mise
    au point est bonne, même si le reste est un tissu uni. Le calcul est fait par
    orientation de contour et on garde la pire : un bougé ne floute que les contours
    perpendiculaires au mouvement.
    """
    lum = np.asarray(img, dtype=np.float32) @ _LUMA
    lum = cv2.GaussianBlur(lum, (0, 0), 0.7)  # le grain du capteur ne compte pas comme un contour
    gx = cv2.Sobel(lum, cv2.CV_32F, 1, 0, ksize=3) / 8
    gy = cv2.Sobel(lum, cv2.CV_32F, 0, 1, ksize=3) / 8
    pente = np.hypot(gx, gy)
    courbure = cv2.dilate(np.abs(cv2.Laplacian(lum, cv2.CV_32F, ksize=3)) / 4, np.ones((5, 5), np.uint8))
    if zone is None:
        zone = np.ones(lum.shape, bool)
    # Orientation du contour, repliée sur 0-180° puis rangée en 4 familles (—, /, |, \).
    famille = np.rint(np.mod(np.degrees(np.arctan2(gy, gx)), 180.0) / 45.0).astype(np.int8) % 4
    largeurs = []
    for f in range(4):
        dans = zone & (famille == f) & (pente > 4)
        if dans.sum() < 200:
            continue
        forts = dans & (pente >= np.percentile(pente[dans], 98))
        if forts.sum() >= 30:
            largeurs.append(float(np.median(pente[forts] / np.maximum(courbure[forts], 1e-3))))
    return max(largeurs) if largeurs else None  # None : tissu uni sans contour, impossible de juger


def bords_touches(masque: np.ndarray, part_min: float) -> list[Mot]:
    """Côtés de la photo que le vêtement touche sur plus de part_min de leur longueur."""
    plein = masque > 0.5
    cotes = {
        "haut": plein[:2].any(axis=0).mean(),
        "bas": plein[-2:].any(axis=0).mean(),
        "gauche": plein[:, :2].any(axis=1).mean(),
        "droite": plein[:, -2:].any(axis=1).mean(),
    }
    return [Mot(cote) for cote, part in cotes.items() if part > part_min]


def gros_plan_probable(img: Image.Image, r: ReglagesControle) -> bool:
    """Une seule famille de couleurs (texture comprise) : étiquette ou matière, pas de fond.

    Plus sûr que la teinte seule : une maille a une teinte qui varie d'un point à l'autre.
    """
    reduction = max(1, round(max(img.size) / 250))
    petite = img.reduce(reduction) if reduction > 1 else img
    lab = cv2.cvtColor(np.asarray(petite, dtype=np.float32) / 255.0, cv2.COLOR_RGB2LAB).reshape(-1, 3)
    ecart = np.linalg.norm(lab - np.median(lab, axis=0), axis=1)
    return float(np.mean(ecart < r.gros_plan_ecart)) >= r.gros_plan_part


def _nom_teinte(a: float, b: float) -> Mot:
    if abs(b) >= abs(a):
        return Mot("jaune" if b > 0 else "bleu")
    return Mot("rose" if a > 0 else "vert")


def teinte_du_fond(corrigee: Image.Image, dehors: np.ndarray) -> tuple[np.ndarray, list[tuple[np.ndarray, np.ndarray]]] | None:
    """Teinte du fond corrigé : moyenne (a*, b*) et, par bande verticale de gauche à droite,
    (a*, b*) et chromaticité (part de rouge, vert, bleu en lumière linéaire).

    La chromaticité ne dépend pas de la luminosité : un fond plus sombre d'un côté (fenêtre)
    ne passe pas pour un éclairage mélangé.
    """
    if dehors.sum() < 1000:
        return None
    rgb = np.asarray(corrigee, dtype=np.float32) / 255.0
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)[..., 1:][dehors]
    lin = image_vers_lineaire(corrigee)[dehors]
    chroma = lin / np.maximum(lin.sum(axis=1, keepdims=True), 1e-4)
    # Un canal brûlé ne dit plus rien de la teinte de la lumière.
    fiable = lin.max(axis=1) < 0.95
    colonnes = np.nonzero(dehors)[1]
    largeur = dehors.shape[1]
    bandes = []
    for i in range(5):
        dans = (colonnes >= i * largeur / 5) & (colonnes < (i + 1) * largeur / 5)
        if (dans & fiable).sum() > 500:
            bandes.append((lab[dans].mean(axis=0), chroma[dans & fiable].mean(axis=0)))
    return lab.mean(axis=0), bandes


# --- défauts -------------------------------------------------------------------------


def _defaut(code: str, **params) -> Defaut:
    return Defaut(code, Texte(f"{code}_titre"), Texte(code, **params))


def controler(
    originale: Image.Image,
    corrigee: Image.Image,
    diag_lumiere: Diagnostic,
    diag_detourage: DiagDetourage,
    r: ReglagesControle,
    rl: ReglagesLumiere = ReglagesLumiere(),
    rd: ReglagesDetourage = ReglagesDetourage(),
) -> list[Defaut]:
    """Défauts de la photo, du plus grave au moins grave (liste vide si rien à signaler)."""
    defauts = []
    m = diag_lumiere.mesure
    # Un vrai gros plan n'a qu'une famille de couleurs ; une photo ratée dont le fond n'est
    # plus reconnaissable (trop sombre, trop colorée) en a deux : le fond et le vêtement.
    gros_plan = m is None or gros_plan_probable(originale, r)

    masque = diag_detourage.masque
    if masque is not None and not rd.masque_min <= diag_detourage.part_masque <= rd.masque_max:
        masque = None  # masque qui ne situe pas l'article : on ne s'y fie pas
    if masque is not None:
        plein = (masque > 0.5).astype(np.uint8)
        marge = max(3, round(0.01 * max(plein.shape)))
        zone = cv2.dilate(plein, np.ones((2 * marge + 1,) * 2, np.uint8)).astype(bool)
        dehors = ~cv2.dilate(plein, np.ones((3 * marge + 1,) * 2, np.uint8)).astype(bool)
    else:
        zone = None
        bande = max(4, round(0.05 * min(originale.size)))
        dehors = np.zeros((originale.height, originale.width), bool)
        dehors[:bande], dehors[-bande:], dehors[:, :bande], dehors[:, -bande:] = True, True, True, True

    # 1. Flou (vaut aussi pour les gros plans, s'ils ont au moins un contour net).
    largeur = largeur_flou(originale, zone)
    if largeur is not None and largeur > r.flou_max:
        defauts.append(_defaut("flou"))

    # 2. Trop sombre : forte correction d'exposition, ou fond neutre trop sombre pour être reconnu.
    fond_neutre_sombre = (
        not diag_lumiere.fond_visible
        and not gros_plan
        and float(_saturation(m.fond)) < rl.saturation_fond_ok
        and float(m.fond @ np.array([0.2126, 0.7152, 0.0722])) < rl.luminance_min_fond
    )
    if (diag_lumiere.fond_visible and diag_lumiere.ev >= r.ev_sombre) or fond_neutre_sombre:
        defauts.append(_defaut("sombre"))

    # 3. Vêtement coupé au bord (seulement si le détourage a situé l'article).
    if masque is not None:
        cotes = bords_touches(masque, r.bord_coupe)
        if cotes:
            defauts.append(_defaut("coupe", cotes=cotes))

    # 4. Couleurs : seulement là où un fond permet d'en juger (un tissu n'a pas à être gris).
    # Une photo dont le fond n'a pas été reconnu (trop coloré) est jugée aussi : son fond,
    # sur le pourtour, garde alors la dominante.
    if not gros_plan:
        teinte = teinte_du_fond(corrigee, dehors)
        if teinte is not None:
            moyenne, bandes = teinte
            if len(bandes) > 1 and np.linalg.norm(bandes[0][1] - bandes[-1][1]) > r.melange_max:
                defauts.append(_defaut("melange", gauche=_nom_teinte(*bandes[0][0]), droite=_nom_teinte(*bandes[-1][0])))
            elif np.linalg.norm(moyenne) > r.dominante_max:
                defauts.append(_defaut("dominante", teinte=_nom_teinte(*moyenne)))
    return defauts
