"""Correction de la lumière : balance des blancs et exposition.

Les calculs se font en lumière linéaire (sRGB décodé) : un gain y correspond
physiquement à un changement d'éclairage, ce qui préserve les couleurs du vêtement.

Référence : le fond clair de la prise de vue. On suppose qu'il est neutre ; ses
pixels servent à mesurer la dominante de couleur et le niveau d'exposition.
Dans le doute (pas de fond visible, « fond » trop coloré), on corrige moins,
voire pas du tout : une photo un peu chaude vaut mieux qu'un vêtement à la
mauvaise couleur.
"""

from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from ..reglages import ReglagesLumiere
from ..textes import Texte

_LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


def srgb_vers_lineaire(v: np.ndarray) -> np.ndarray:
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def lineaire_vers_srgb(v: np.ndarray) -> np.ndarray:
    v = np.clip(v, 0.0, 1.0)
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - 0.055)


# Tables de conversion : une image 8 bits n'a que 256 valeurs par canal, et 65 536 niveaux
# linéaires suffisent à retrouver le bon octet (écart d'un niveau au plus dans les noirs
# profonds). Dix fois plus rapide qu'une puissance par pixel.
_VERS_LINEAIRE = srgb_vers_lineaire(np.arange(256, dtype=np.float64) / 255.0).astype(np.float32)
_VERS_OCTETS = np.rint(lineaire_vers_srgb(np.linspace(0.0, 1.0, 65536)) * 255.0).astype(np.uint8)


def image_vers_lineaire(img: Image.Image | np.ndarray) -> np.ndarray:
    """Image 8 bits sRGB → lumière linéaire (float32, 0 à 1)."""
    return _VERS_LINEAIRE[np.asarray(img, dtype=np.uint8)]


def lineaire_vers_octets(lin: np.ndarray) -> np.ndarray:
    """Lumière linéaire (0 à 1, hors bornes écrêté) → valeurs sRGB 8 bits."""
    return _VERS_OCTETS[np.rint(np.clip(lin, 0.0, 1.0) * 65535.0).astype(np.uint16)]


def maxi_canaux(rgb: np.ndarray) -> np.ndarray:
    """Canal le plus fort de chaque pixel (dernier axe gardé, de taille 1).

    Deux comparaisons directes : bien plus rapide qu'une réduction sur un axe de 3 valeurs.
    """
    return np.maximum(np.maximum(rgb[..., 0], rgb[..., 1]), rgb[..., 2])[..., None]


def mini_canaux(rgb: np.ndarray) -> np.ndarray:
    return np.minimum(np.minimum(rgb[..., 0], rgb[..., 1]), rgb[..., 2])[..., None]


def _saturation(rgb: np.ndarray) -> np.ndarray:
    maxi = maxi_canaux(rgb)[..., 0]
    return (maxi - mini_canaux(rgb)[..., 0]) / np.maximum(maxi, 1e-6)


def epaule(x: np.ndarray, genou: float, blanc: float) -> np.ndarray:
    """Ramène [genou, blanc] sur [genou, 1] en douceur (pente 1 au genou), identité en dessous."""
    if blanc <= 1.0:
        return x
    c = (blanc - genou) * (1.0 - genou) / (blanc - 1.0)
    d = np.maximum(x - genou, 0.0)
    return np.where(x <= genou, x, genou + d / (1.0 + d / c))


@dataclass
class Diagnostic:
    gains: tuple[float, float, float] = (1.0, 1.0, 1.0)
    ev: float = 0.0
    confiance: float = 1.0
    # Un fond de prise de vue a été trouvé sur la photo elle-même (faux pour un gros plan).
    fond_visible: bool = False
    alertes: list[str] = field(default_factory=list)
    # Mesure de la photo elle-même (sert aussi aux contrôles de qualité de l'étape 7).
    mesure: "Mesure | None" = field(default=None, repr=False)

    def resume(self) -> str:
        r, v, b = self.gains
        texte = f"R×{r:.2f} V×{v:.2f} B×{b:.2f}  expo {self.ev:+.2f} IL"
        if self.confiance < 1.0:
            texte += f"  confiance {self.confiance:.0%}"
        if self.alertes:
            texte += "  | " + " ; ".join(self.alertes)
        return texte


@dataclass
class Mesure:
    fond: np.ndarray  # couleur médiane du fond, en linéaire
    part_meme_teinte: float  # part de l'image ayant la même teinte que le fond
    part_ecretee: float  # part de l'image déjà brûlée à la prise de vue
    # Luminance du fond pour l'exposition, mesurée sur le pourtour de l'image quand il a la
    # teinte du fond : un vêtement blanc, plus clair que le fond, ne sert alors pas de repère.
    luminance_expo: float = 0.0


@dataclass
class Reference:
    """Fond d'une autre photo de la séance, prise sous la même lumière."""

    nom: str
    fond: np.ndarray


def _teinte(rgb: np.ndarray) -> np.ndarray:
    return rgb / np.maximum(rgb.sum(axis=-1, keepdims=True), 1e-6)


def _mesurer(lin: np.ndarray, r: ReglagesLumiere) -> Mesure | None:
    pas = max(1, max(lin.shape[:2]) // 600)
    ech = lin[::pas, ::pas].reshape(-1, 3)
    maxi = ech.max(axis=1)
    lum = ech @ _LUMA
    sat = _saturation(ech)

    non_ecretes = maxi < r.seuil_ecretage
    if non_ecretes.sum() < 100:
        return None
    clairs = non_ecretes & (lum >= np.percentile(lum[non_ecretes], r.percentile_clair))
    neutres = clairs & (sat <= np.percentile(sat[clairs], r.percentile_neutre))
    if neutres.sum() < 50:
        return None
    fond = np.median(ech[neutres], axis=0)

    meme_teinte = np.abs(_teinte(ech) - _teinte(fond)).max(axis=1) < r.ecart_meme_teinte

    reduite = lin[::pas, ::pas]
    bande = max(2, round(r.bande_pourtour * min(reduite.shape[:2])))
    pourtour = np.concatenate(
        [reduite[:bande].reshape(-1, 3), reduite[-bande:].reshape(-1, 3), reduite[:, :bande].reshape(-1, 3), reduite[:, -bande:].reshape(-1, 3)]
    )
    fond_au_bord = (pourtour.max(axis=1) < r.seuil_ecretage) & (
        np.abs(_teinte(pourtour) - _teinte(fond)).max(axis=1) < r.ecart_meme_teinte
    )
    if fond_au_bord.mean() >= 0.5:
        luminance_expo = float(np.median(pourtour[fond_au_bord] @ _LUMA))
    else:
        luminance_expo = float(fond @ _LUMA)
    return Mesure(fond, float(meme_teinte.mean()), float((~non_ecretes).mean()), luminance_expo)


def mesurer(img: Image.Image, r: ReglagesLumiere) -> Mesure | None:
    return _mesurer(image_vers_lineaire(img), r)


def _gros_plan(m: Mesure, r: ReglagesLumiere) -> bool:
    """Toute l'image a la teinte du « fond » et cette teinte est colorée : pas de fond distinct."""
    return m.part_meme_teinte > r.part_gros_plan and float(_saturation(m.fond)) > r.saturation_gros_plan


def fond_fiable(m: Mesure | None, r: ReglagesLumiere) -> bool:
    """Fond clair, peu coloré et distinct du vêtement : utilisable comme référence de séance."""
    return (
        m is not None
        and float(_saturation(m.fond)) <= r.saturation_fond_ok
        and float(m.fond @ _LUMA) >= r.luminance_min_fond
        and not _gros_plan(m, r)
    )


def _confiance_seule(m: Mesure, r: ReglagesLumiere, diag: Diagnostic) -> float:
    """Photo sans référence de séance : 1 = fond neutre bien identifié, 0 = aucune référence."""
    sat = float(_saturation(m.fond))
    confiance = float(np.clip((r.saturation_fond_max - sat) / (r.saturation_fond_max - r.saturation_fond_ok), 0, 1))
    if confiance < 1.0:
        diag.alertes.append(Texte("fond_colore"))
    if _gros_plan(m, r):
        diag.alertes.append(Texte("gros_plan_lumiere"))
        confiance = 0.0
    if float(m.fond @ _LUMA) < r.luminance_min_fond:
        diag.alertes.append(Texte("pas_de_fond_clair"))
    return confiance


def corriger_lumiere(
    img: Image.Image, r: ReglagesLumiere, reference: Reference | None = None
) -> tuple[Image.Image, Diagnostic]:
    """Corrige d'après le fond de la photo, ou à défaut d'après la référence de séance."""
    lin = image_vers_lineaire(img)
    diag = Diagnostic()
    m = _mesurer(lin, r)
    diag.mesure = m

    meme_fond_que_reference = (
        m is not None
        and reference is not None
        and np.abs(_teinte(m.fond) - _teinte(reference.fond)).max() < r.ecart_seance
    )
    if fond_fiable(m, r) or meme_fond_que_reference:
        # Le fond est visible (y compris blanc sur blanc reconnu grâce à la séance).
        diag.fond_visible = True
        return _appliquer(lin, m.fond, 1.0, True, m.part_ecretee, r, diag, m.luminance_expo)

    if reference is not None:
        # Gros plan ou fond douteux : même lumière que la photo de référence, mais
        # l'exposition n'est pas transposable (le téléphone l'a réglée pour ce cadrage).
        diag.alertes.append(Texte("balance_reprise", nom=reference.nom))
        return _appliquer(lin, reference.fond, 1.0, False, 0.0, r, diag)

    if m is None:
        diag.alertes.append(Texte("aucun_fond"))
        diag.confiance = 0.0
        return img, diag
    confiance = _confiance_seule(m, r, diag)
    if confiance == 0.0:
        diag.confiance = 0.0
        return img, diag
    return _appliquer(lin, m.fond, confiance, True, m.part_ecretee, r, diag, m.luminance_expo)


def _appliquer(
    lin: np.ndarray,
    fond: np.ndarray,
    confiance: float,
    exposer: bool,
    part_ecretee: float,
    r: ReglagesLumiere,
    diag: Diagnostic,
    luminance_expo: float | None = None,
) -> tuple[Image.Image, Diagnostic]:
    diag.confiance = confiance
    lum_fond = float(fond @ _LUMA)

    # Balance des blancs : gains qui rendent le fond gris neutre à luminance égale.
    gains = lum_fond / np.maximum(fond, 1e-6)
    gains = 1.0 + r.force_balance_blancs * confiance * (gains - 1.0)
    bornes = (1.0 / r.gain_balance_max, r.gain_balance_max)
    if np.any(gains < bornes[0]) or np.any(gains > bornes[1]):
        diag.alertes.append(Texte("dominante_plafonnee"))
        gains = np.clip(gains, *bornes)

    # Exposition : amener le fond au niveau visé.
    ev = 0.0
    if exposer:
        cible = float(srgb_vers_lineaire(np.float32(r.cible_fond / 255.0)))
        # Luminance du fond après balance des blancs (les gains la modifient un peu).
        lum_apres_balance = float((fond * gains) @ _LUMA) / lum_fond
        ev = confiance * float(np.log2(cible / ((luminance_expo or lum_fond) * lum_apres_balance)))
        if not r.ev_min <= ev <= r.ev_max:
            diag.alertes.append(Texte("exposition_plafonnee"))
            ev = float(np.clip(ev, r.ev_min, r.ev_max))
        if ev < 0 and part_ecretee > r.part_ecretee_max:
            # Assombrir une photo déjà brûlée transformerait ses blancs purs en gris terne.
            diag.alertes.append(Texte("blancs_brules"))
            ev = 0.0

    facteurs = (gains * 2.0**ev).astype(np.float32)
    # Pixels brûlés sur les trois canaux : leur couleur d'origine est perdue, ils étaient
    # blancs et doivent le rester au lieu de prendre la teinte des gains. Un jaune vif dont
    # un seul canal sature n'est pas concerné (on regarde le canal le plus faible).
    brule = np.clip((mini_canaux(lin) - r.debut_blanc_brule) / (1.0 - r.debut_blanc_brule), 0, 1)
    lin = lin * facteurs
    blanc = maxi_canaux(lin)
    lin += brule * (blanc - lin)

    # Hautes lumières : ce qui dépasse le blanc est ramené en douceur sous 1, en agissant
    # sur le canal le plus fort et en appliquant le même rapport aux trois (teinte conservée).
    genou = float(srgb_vers_lineaire(np.float32(r.genou_hautes_lumieres / 255.0)))
    maxi = maxi_canaux(lin)
    lin *= epaule(maxi, genou, float(facteurs.max())) / np.maximum(maxi, 1e-6)

    sortie = lineaire_vers_octets(lin)
    diag.gains = tuple(float(g) for g in gains)
    diag.ev = ev
    return Image.fromarray(sortie, "RGB"), diag


def ajuster_rendu(img: Image.Image, r: ReglagesLumiere) -> Image.Image:
    """Réglages de goût après la correction automatique : luminosité (IL) puis contraste.

    Les teintes ne changent pas (les trois canaux sont multipliés par le même facteur),
    le blanc reste blanc et le noir reste noir.
    """
    if r.luminosite == 0 and r.contraste == 0:
        return img
    lin = image_vers_lineaire(img)
    if r.luminosite != 0:
        lin *= np.float32(2.0**r.luminosite)
        if r.luminosite > 0:
            genou = float(srgb_vers_lineaire(np.float32(r.genou_hautes_lumieres / 255.0)))
            maxi = maxi_canaux(lin)
            lin *= epaule(maxi, genou, 2.0**r.luminosite) / np.maximum(maxi, 1e-6)
    if r.contraste == 0:
        return Image.fromarray(lineaire_vers_octets(lin), "RGB")
    rgb = lineaire_vers_srgb(np.clip(lin, 0.0, 1.0))
    if r.contraste != 0:
        # Courbe en S sur la luminance perçue, fixe en 0, ½ et 1 ; 0.9 la garde croissante.
        y = rgb @ _LUMA
        a = 0.9 * r.contraste
        y_nouveau = y + a * y * (1.0 - y) * (2.0 * y - 1.0)
        rgb = rgb * (y_nouveau / np.maximum(y, 1e-6))[..., None]
        rgb /= np.maximum(maxi_canaux(rgb), 1.0)  # couleur vive : ramenée sans virer
    return Image.fromarray(np.rint(np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8), "RGB")


def references_seance(noms: list[str], mesures: list[Mesure | None], r: ReglagesLumiere) -> list[Reference | None]:
    """Pour chaque photo, le fond fiable le plus proche dans la séance.

    Les photos sont dans l'ordre de prise de vue : la photo fiable précédente est
    préférée (le gros plan suit en général la photo sur cintre), sinon la suivante.
    """
    fiables = [i for i, m in enumerate(mesures) if fond_fiable(m, r)]
    references: list[Reference | None] = []
    for i in range(len(mesures)):
        avant = [j for j in fiables if j <= i]
        apres = [j for j in fiables if j > i]
        j = avant[-1] if avant else (apres[0] if apres else None)
        references.append(None if j is None else Reference(noms[j], mesures[j].fond))
    return references
