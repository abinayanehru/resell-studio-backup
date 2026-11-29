"""Règle « 100 % local » : traitement complet sans réseau, et aucune bibliothèque réseau dans le code.

Le réseau est coupé pour toute la suite (conftest.py) ; ces tests passent exprès par tout le
traitement, en ligne de commande et dans l'interface. Seule exception permise par AGENTS.md : le
téléchargement initial du modèle de détourage par rembg (ici remplacé par un détoureur sans modèle).
"""

import ast
import io
import socket
import time
import zipfile
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from conftest import AccesReseau
from resell_studio.commande import main
from resell_studio.config import CONFIG_PAR_DEFAUT, ErreurConfig, lire_config
from resell_studio.interface.atelier import Atelier
from resell_studio.interface.serveur import creer_app

SOURCES = Path(__file__).resolve().parents[1] / "src" / "resell_studio"
# Bibliothèques capables de parler au réseau, et les seuls fichiers qui ont le droit de les importer.
RESEAU = {"socket", "ssl", "requests", "httpx", "urllib3", "aiohttp", "http.client", "urllib.request",
          "ftplib", "smtplib", "webbrowser"}
PERMIS = {
    "interface/serveur.py": {"socket", "webbrowser"},  # chercher un port libre sur 127.0.0.1, ouvrir la page
}


class SeuilDetoureur:
    def masque(self, img):
        a = np.asarray(img, np.float32)
        return (np.linalg.norm(a - a[5, 5], axis=-1) > 40).astype(np.float32)


def jpeg(vetement=(40, 60, 130), fond=236) -> bytes:
    a = np.full((800, 600, 3), fond, np.uint8)
    a[200:600, 180:420] = vetement
    tampon = io.BytesIO()
    Image.fromarray(a).save(tampon, "JPEG", quality=95)
    return tampon.getvalue()


def test_le_reseau_est_bien_coupe():
    """Le garde-fou lui-même : sans lui, les autres tests ne prouveraient rien."""
    with pytest.raises(AccesReseau):
        socket.create_connection(("192.0.2.1", 443), timeout=1)
    with pytest.raises(AccesReseau):
        socket.getaddrinfo("example.com", 443)
    with socket.socket() as s:  # l'interface sur 127.0.0.1 reste possible
        s.bind(("127.0.0.1", 0))


def test_commande_complete_sans_reseau(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "photos_brutes").mkdir()
    (tmp_path / "photos_brutes" / "a.jpg").write_bytes(jpeg())
    (tmp_path / "photos_brutes" / "b.jpg").write_bytes(jpeg(vetement=(150, 30, 30)))

    assert main(["photos_brutes/", "--sortie", "pretes/", "--planche"], SeuilDetoureur()) == 0
    assert {p.name for p in (tmp_path / "pretes").iterdir()} == {"a-vinted.jpg", "b-vinted.jpg", "_planche_controle.jpg"}


def test_interface_complete_sans_reseau():
    client = TestClient(creer_app(Atelier(CONFIG_PAR_DEFAUT, SeuilDetoureur())), base_url="http://127.0.0.1")
    assert client.get("/").status_code == 200
    fichiers = [("fichiers", (nom, jpeg(), "image/jpeg")) for nom in ("a.jpg", "b.jpg")]
    ids = client.post("/api/photos", files=fichiers).json()["ajoutees"]
    fin = time.monotonic() + 30
    while client.get("/api/etat").json()["en_cours"] and time.monotonic() < fin:
        time.sleep(0.1)

    for id in ids:
        for image in ("vignette", "avant", "apres"):
            assert client.get(f"/api/photos/{id}/{image}.jpg").status_code == 200
    assert len(zipfile.ZipFile(io.BytesIO(client.get("/api/zip").content)).namelist()) == 2


def test_aucune_bibliotheque_reseau_dans_le_code():
    interdits = []
    for fichier in sorted(SOURCES.rglob("*.py")):
        relatif = fichier.relative_to(SOURCES).as_posix()
        for noeud in ast.walk(ast.parse(fichier.read_text(encoding="utf-8"))):
            if isinstance(noeud, ast.Import):
                modules = [alias.name for alias in noeud.names]
            elif isinstance(noeud, ast.ImportFrom) and noeud.level == 0 and noeud.module:
                modules = [noeud.module]
            else:
                continue
            for module in modules:
                reseau = next((r for r in RESEAU if module == r or module.startswith(f"{r}.")), None)
                if reseau and reseau not in PERMIS.get(relatif, set()):
                    interdits.append(f"{relatif}:{noeud.lineno} importe {module}")
    assert not interdits, "\n".join(interdits)


def test_service_de_detourage_en_ligne_impossible(tmp_path):
    # rembg propose aussi des « sessions » qui envoient la photo à un service en ligne : config.yaml
    # n'accepte que les deux modèles locaux.
    for valeur in ("atlascloud", "birefnet-general", "u2net"):
        chemin = tmp_path / "config.yaml"
        chemin.write_text(f"detourage: {valeur}\nprereglages: {{p: {{}}}}\n", encoding="utf-8")
        with pytest.raises(ErreurConfig):
            lire_config(chemin)
