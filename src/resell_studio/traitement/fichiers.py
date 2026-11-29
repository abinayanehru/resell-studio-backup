"""Chargement, redimensionnement et export des photos."""

import math
from io import BytesIO
from pathlib import Path
from typing import BinaryIO

import numpy as np
from PIL import Image, ImageCms, ImageFile, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

from ..textes import Texte

register_heif_opener()

EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff"}

_SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
SRGB_ICC = _SRGB.tobytes()


def lister_photos(dossier: Path) -> list[Path]:
    if not Path(dossier).is_dir():
        return []
    return sorted(
        p
        for p in Path(dossier).iterdir()
        if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in EXTENSIONS
    )


class PhotoIllisible(ValueError):
    """Photo refusée ; le message, en français, peut être montré tel quel."""


# Les téléphones à 200 Mpx sont acceptés ; au-delà, refus clair plutôt que saturer la mémoire.
Image.MAX_IMAGE_PIXELS = 250_000_000


def charger(source: Path | BinaryIO, taille_max: int | None = None, taille_min: int = 0) -> Image.Image:
    """Ouvre une photo dans le bon sens (EXIF) et en sRGB ; PhotoIllisible si impossible.

    Les iPhone enregistrent en Display P3 : sans conversion, les couleurs
    paraîtraient ternes une fois le profil perdu. Avec taille_max, un grand JPEG est
    décodé directement à taille réduite (bien plus rapide, et peu de mémoire).
    """
    vide = source.getbuffer().nbytes == 0 if isinstance(source, BytesIO) else Path(source).stat().st_size == 0
    if vide:
        raise PhotoIllisible(Texte("fichier_vide"))
    try:
        return _charger(source, taille_max, taille_min)
    except PhotoIllisible:
        raise
    except Image.DecompressionBombError as erreur:
        mpx = Image.MAX_IMAGE_PIXELS // 1_000_000
        raise PhotoIllisible(Texte("trop_grande", mpx=mpx)) from erreur
    except UnidentifiedImageError as erreur:
        raise PhotoIllisible(Texte("pas_une_image")) from erreur
    except MemoryError as erreur:
        raise PhotoIllisible(Texte("memoire")) from erreur
    except Exception as erreur:  # décodeur JPEG, PNG ou HEIC : chacun a ses propres erreurs
        if "truncated" in str(erreur).lower():
            raise PhotoIllisible(Texte("incomplete")) from erreur
        raise PhotoIllisible(Texte("abimee", detail=str(erreur))) from erreur


def _charger(source: Path | BinaryIO, taille_max: int | None, taille_min: int) -> Image.Image:
    with Image.open(source) as img:
        if max(img.size) < taille_min:
            raise PhotoIllisible(Texte("trop_petite", largeur=img.width, hauteur=img.height, minimum=taille_min))
        if taille_max and img.format == "JPEG" and max(img.size) > taille_max:
            k = taille_max / max(img.size)
            img.draft(img.mode, (math.ceil(img.width * k), math.ceil(img.height * k)))
        img.load()
        icc = img.info.get("icc_profile")
        img = ImageOps.exif_transpose(img)

    if img.mode.startswith("I;16") or img.mode == "I":
        # Niveaux de gris 16 bits (scanners, PNG techniques) : ramenés sur 8 bits sans écrêter.
        img = Image.fromarray((np.asarray(img, dtype=np.uint32) >> 8).astype(np.uint8), "L")
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        img = img.convert("RGBA")
        fond = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(fond, img)
    if img.mode not in ("RGB", "CMYK"):
        img = img.convert("RGB")

    if icc:
        try:
            profil = ImageCms.ImageCmsProfile(BytesIO(icc))
            img = ImageCms.profileToProfile(
                img,
                profil,
                _SRGB,
                renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
                outputMode="RGB",
            )
        except (ImageCms.PyCMSError, OSError):
            pass  # profil illisible : on garde les valeurs telles quelles

    return img.convert("RGB")


def redimensionner(img: Image.Image, taille_max: int) -> Image.Image:
    """Réduit pour que le plus grand côté fasse au plus taille_max (jamais d'agrandissement)."""
    if max(img.size) <= taille_max:
        return img
    ratio = taille_max / max(img.size)
    taille = (round(img.width * ratio), round(img.height * ratio))
    return img.resize(taille, Image.Resampling.LANCZOS, reducing_gap=3.0)


def _jpeg(img: Image.Image, qualite: int, sous_echantillonnage: int) -> bytes:
    # En mémoire, Pillow encode dans un tampon d'un octet par pixel avec optimize : trop
    # petit pour une photo très détaillée en 4:4:4 (« Suspension not allowed here »).
    ImageFile.MAXBLOCK = max(ImageFile.MAXBLOCK, 3 * img.width * img.height + 65536)
    tampon = BytesIO()
    img.save(
        tampon,
        "JPEG",
        quality=qualite,
        subsampling=sous_echantillonnage,
        optimize=True,
        icc_profile=SRGB_ICC,
    )
    return tampon.getvalue()


def encoder(
    img: Image.Image, qualite: int, poids_max: int | None = None, qualite_min: int = 70
) -> tuple[bytes, int]:
    """JPEG 4:4:4 sans EXIF ; renvoie les octets et la qualité utilisée.

    Avec poids_max (octets), la qualité baisse par paliers jusqu'à qualite_min tant que le
    fichier est trop lourd, puis les couleurs passent en 4:2:0 ; en tout dernier recours
    (texture extrême), la qualité descend sous qualite_min pour tenir la limite.
    """
    donnees = _jpeg(img, qualite, 0)
    if poids_max is not None:
        essais = [(q, 0) for q in range(qualite - 2, qualite_min - 1, -2)]
        essais += [(q, 2) for q in range(qualite, 29, -2)]
        for q, sous_echantillonnage in essais:
            if len(donnees) <= poids_max:
                break
            donnees, qualite = _jpeg(img, q, sous_echantillonnage), q
    return donnees, qualite


def exporter(
    img: Image.Image, chemin: Path, qualite: int, poids_max: int | None = None, qualite_min: int = 70
) -> int:
    """Écrit le JPEG (voir encoder) et renvoie la qualité utilisée.

    Les métadonnées d'origine ne sont pas recopiées : l'orientation est déjà
    appliquée, et cela retire la position GPS des photos de téléphone.
    """
    donnees, qualite = encoder(img, qualite, poids_max, qualite_min)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(donnees)
    return qualite
