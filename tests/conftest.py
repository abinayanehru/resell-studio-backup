"""Photos de synthèse : un vêtement sur fond clair, avec défauts d'éclairage contrôlés.

Et la règle « 100 % local » (AGENTS.md) : pendant chaque test, toute connexion vers une autre
machine échoue. Un appel réseau ajouté un jour dans le code fait donc échouer les tests qui y passent.

Les réglages personnels (config.yaml hors du projet) sont lus dans un dossier temporaire : les
tests ne touchent jamais ceux de la machine.
"""

import socket

import numpy as np
import pytest
from PIL import Image

from resell_studio import config
from resell_studio.traitement.lumiere import lineaire_vers_srgb, srgb_vers_lineaire

LOCALES = {"127.0.0.1", "::1", "localhost"}
UNIX = getattr(socket, "AF_UNIX", None)  # absent sous Windows


class AccesReseau(AssertionError):
    """Pas une OSError : le code testé ne peut pas l'attraper en croyant à une coupure réseau."""


@pytest.fixture(autouse=True)
def sans_reseau(monkeypatch):
    connecter, connecter_ex, resoudre = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo

    def verifier(sock, adresse):
        if sock.family != UNIX and adresse[0] not in LOCALES:
            raise AccesReseau(f"connexion réseau interdite vers {adresse}")

    def connect(self, adresse):
        verifier(self, adresse)
        return connecter(self, adresse)

    def connect_ex(self, adresse):
        verifier(self, adresse)
        return connecter_ex(self, adresse)

    def getaddrinfo(hote, *args, **kwargs):
        if hote is not None and hote not in LOCALES:
            raise AccesReseau(f"résolution DNS interdite : {hote}")
        return resoudre(hote, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


@pytest.fixture(autouse=True)
def config_perso(tmp_path_factory, monkeypatch):
    """Chemin du config.yaml personnel pendant le test (pas encore créé)."""
    dossier = tmp_path_factory.mktemp("reglages")
    monkeypatch.setattr(config, "dossier_reglages", lambda: dossier)
    monkeypatch.setattr(config, "ANCIENNE_CONFIG", dossier / "ancien" / "config.yaml")
    return dossier / "config.yaml"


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
