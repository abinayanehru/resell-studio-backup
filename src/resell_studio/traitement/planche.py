"""Planches de comparaison (avant / après, ou plusieurs variantes côte à côte)."""

from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

_FOND = (225, 225, 225)
_TEXTE = (30, 30, 30)
_MARGE = 20


@dataclass
class Ligne:
    titre: str
    images: list[Image.Image]
    legende: str = ""


_POLICES = [
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/Library/Fonts/Arial.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def _police(taille: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Police système avec accents ; la police intégrée de Pillow n'en a pas."""
    for chemin in _POLICES:
        try:
            return ImageFont.truetype(chemin, taille)
        except OSError:
            continue
    return ImageFont.load_default(size=taille)


def _vignette(img: Image.Image, hauteur: int) -> Image.Image:
    largeur = round(img.width * hauteur / img.height)
    return img.resize((largeur, hauteur), Image.Resampling.LANCZOS)


def _couper(texte: str, police, largeur: float) -> list[str]:
    """Découpe une légende en lignes qui tiennent dans la largeur de la planche."""
    lignes, courante = [], ""
    for mot in texte.split(" "):
        essai = f"{courante} {mot}" if courante else mot
        if courante and police.getlength(essai) > largeur:
            lignes.append(courante)
            courante = mot
        else:
            courante = essai
    return lignes + [courante] if courante else lignes


def planche(entetes: list[str], lignes: list[Ligne], hauteur: int = 520) -> Image.Image:
    police = _police(22)
    police_legende = _police(18)
    interligne = 22

    vignettes = [[_vignette(img, hauteur) for img in l.images] for l in lignes]
    largeur_colonne = max(v.width for rang in vignettes for v in rang)
    nb_colonnes = max(len(rang) for rang in vignettes)
    largeur = nb_colonnes * (largeur_colonne + _MARGE) + _MARGE
    legendes = [_couper(l.legende, police_legende, largeur - 2 * _MARGE) for l in lignes]
    hauts_texte = [34 + interligne * max(len(texte), 1) for texte in legendes]
    hauteur_totale = 50 + sum(hauts_texte) + len(lignes) * (hauteur + _MARGE) + _MARGE

    resultat = Image.new("RGB", (largeur, hauteur_totale), _FOND)
    dessin = ImageDraw.Draw(resultat)
    for i, entete in enumerate(entetes):
        dessin.text((_MARGE + i * (largeur_colonne + _MARGE), 14), entete, fill=_TEXTE, font=police)

    y = 50
    for ligne, rang, texte, haut_texte in zip(lignes, vignettes, legendes, hauts_texte):
        dessin.text((_MARGE, y), ligne.titre, fill=_TEXTE, font=police)
        for k, morceau in enumerate(texte):
            dessin.text((_MARGE, y + 28 + k * interligne), morceau, fill=_TEXTE, font=police_legende)
        y += haut_texte
        for i, vignette in enumerate(rang):
            resultat.paste(vignette, (_MARGE + i * (largeur_colonne + _MARGE), y))
        y += hauteur + _MARGE
    return resultat
