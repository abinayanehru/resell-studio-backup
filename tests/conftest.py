"""Photos de synthèse : un vêtement sur fond clair, avec défauts d'éclairage contrôlés."""

import numpy as np
import pytest
from PIL import Image

from resell_studio.traitement.lumiere import lineaire_vers_srgb, srgb_vers_lineaire


def fabriquer_photo(
    couleur_vetement=(40, 55, 110),
    fond=(232, 232, 232),
    dominante=(1.0, 1.0, 1.0),
    exposition=1.0,
    taille=(600, 800),
) -> Image.Image:
    """Fond neutre + rectangle « vêtement » au centre, puis éclairage appliqué en linéaire."""
    largeur, hauteur = taille
    img = np.empty((hauteur, largeur, 3), dtype=np.float32)
    img[:] = np.array(fond, dtype=np.float32) / 255
    img[hauteur // 4 : 3 * hauteur // 4, largeur // 4 : 3 * largeur // 4] = (
        np.array(couleur_vetement, dtype=np.float32) / 255
    )
    lin = srgb_vers_lineaire(img) * np.array(dominante, dtype=np.float32) * exposition
    return Image.fromarray(np.rint(lineaire_vers_srgb(lin) * 255).astype(np.uint8), "RGB")


def zone_fond(img: Image.Image) -> np.ndarray:
    return np.asarray(img, dtype=np.float32)[10:60, 10:60].reshape(-1, 3).mean(axis=0)


def zone_vetement(img: Image.Image) -> np.ndarray:
    a = np.asarray(img, dtype=np.float32)
    h, w = a.shape[:2]
    return a[h // 2 - 25 : h // 2 + 25, w // 2 - 25 : w // 2 + 25].reshape(-1, 3).mean(axis=0)


@pytest.fixture
def photo():
    return fabriquer_photo
