import io
import json
import time
import zipfile

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from resell_studio.config import CONFIG_PAR_DEFAUT
from resell_studio.interface.atelier import Atelier
from resell_studio.interface.serveur import creer_app

# Adresse de la page dans la fenêtre : le serveur refuse les autres noms (voir serveur.py).
LOCAL = "http://127.0.0.1:7860"


class SeuilDetoureur:
    def masque(self, img):
        a = np.asarray(img, np.float32)
        return (np.linalg.norm(a - a[5, 5], axis=-1) > 40).astype(np.float32)


def jpeg(vetement=(40, 60, 130), fond=236):
    a = np.full((800, 600, 3), fond, np.uint8)
    a[200:600, 180:420] = vetement
    tampon = io.BytesIO()
    Image.fromarray(a).save(tampon, "JPEG", quality=95)
    return tampon.getvalue()


@pytest.fixture
def client():
    return TestClient(creer_app(Atelier(CONFIG_PAR_DEFAUT, SeuilDetoureur())), base_url=LOCAL)


def test_chemin_des_reglages_et_erreur_expliquee(tmp_path):
    chemin = tmp_path / "config.yaml"
    chemin.write_text("prereglages: {p: {}}", encoding="utf-8")
    client = TestClient(creer_app(Atelier(chemin, SeuilDetoureur())), base_url=LOCAL)
    assert client.get("/api/reglages").json() == {"chemin": str(chemin)}

    # Fichier modifié pendant que l'interface tourne : l'erreur dit quel fichier corriger.
    chemin.write_text("prereglages: {p: {fond: violet}}", encoding="utf-8")
    reponse = client.get("/api/etat?langue=en")
    assert reponse.status_code == 500
    assert reponse.json()["detail"].startswith(f"Settings ({chemin}): ") and "violet" in reponse.json()["detail"]
    assert client.get("/api/reglages").status_code == 200  # le lien reste utilisable


def attendre(client, limite=30):
    fin = time.monotonic() + limite
    while time.monotonic() < fin:
        etat = client.get("/api/etat").json()
        if not etat["en_cours"]:
            return etat
        time.sleep(0.1)
    raise AssertionError("analyse trop longue")


def deposer(client, *fichiers):
    reponse = client.post("/api/photos", files=[("fichiers", (nom, octets, "image/jpeg")) for nom, octets in fichiers])
    assert reponse.status_code == 200
    return reponse.json()


def test_page_sans_ressource_en_ligne(client):
    page = client.get("/").text
    assert "<title>Resell Studio</title>" in page
    assert "http://" not in page and "https://" not in page  # 100 % local
    assert client.get("/docs").status_code == 404


def test_etat_donne_les_prereglages_complets(client):
    etat = client.get("/api/etat").json()
    assert etat["prereglage"] == "vetement_cintre"
    for valeurs in etat["prereglages"].values():
        assert set(valeurs) == {"fond", "ombre", "format", "marge", "echelle", "nettete", "luminosite", "contraste"}
    assert etat["prereglages"]["a_plat"]["ombre"] is False
    assert etat["formats"]["3:4"] == [1200, 1600]


def test_depot_apercu_et_reglages(client):
    resultat = deposer(client, ("b.jpg", jpeg()), ("a.jpg", jpeg((150, 30, 40))), ("notes.jpg", b"pas une image"))
    assert len(resultat["ajoutees"]) == 2 and resultat["refusees"][0]["nom"] == "notes.jpg"
    etat = attendre(client)
    assert [p["nom"] for p in etat["photos"]] == ["a.jpg", "b.jpg"]  # ordre de prise de vue
    id = etat["photos"][0]["id"]

    reponse = client.get(f"/api/photos/{id}/apres.jpg?prereglage=vetement_cintre&format=1:1&fond=gris_clair")
    assert reponse.status_code == 200
    img = Image.open(io.BytesIO(reponse.content))
    assert img.size == (1600, 1600)
    assert np.abs(np.asarray(img)[10, 10].astype(int) - (236, 236, 234)).max() <= 2
    assert json.loads(reponse.headers["X-Infos"])["methode"] == "détourage"

    plus_clair = client.get(f"/api/photos/{id}/apres.jpg?format=1:1&fond=gris_clair&luminosite=0.6")
    centre = lambda r: np.asarray(Image.open(io.BytesIO(r.content)))[800, 800].astype(int).sum()
    assert centre(plus_clair) > centre(reponse) + 30

    assert client.get(f"/api/photos/{id}/avant.jpg").status_code == 200
    assert client.get(f"/api/photos/{id}/apres.jpg?marge=3").status_code == 400  # hors limites


def test_ne_pas_detourer_par_photo(client):
    deposer(client, ("a.jpg", jpeg()))
    id = attendre(client)["photos"][0]["id"]
    client.patch(f"/api/photos/{id}", json={"ne_pas_detourer": True})
    reponse = client.get(f"/api/photos/{id}/apres.jpg")
    assert json.loads(reponse.headers["X-Infos"])["methode"] == "sans détourage (demandé)"
    coin = np.asarray(Image.open(io.BytesIO(reponse.content)))[10, 10]
    assert coin.max() < 250  # fond d'origine gardé


def test_zip_noms_vinted_et_retrait(client):
    deposer(client, ("face.jpg", jpeg()), ("dos.HEIC.jpg", jpeg()), ("trop.jpg", jpeg()))
    etat = attendre(client)
    client.delete(f"/api/photos/{etat['photos'][-1]['id']}")

    reponse = client.get("/api/zip?format=4:5")
    assert reponse.headers["content-type"] == "application/zip"
    archive = zipfile.ZipFile(io.BytesIO(reponse.content))
    assert sorted(archive.namelist()) == ["dos.HEIC-vinted.jpg", "face-vinted.jpg"]
    for nom in archive.namelist():
        donnees = archive.read(nom)
        assert len(donnees) <= 1_000_000
        assert Image.open(io.BytesIO(donnees)).size == (1280, 1600)


def test_photo_pas_prete(client):
    class Lent(SeuilDetoureur):
        def masque(self, img):
            time.sleep(1.0)
            return super().masque(img)

    lent = TestClient(creer_app(Atelier(CONFIG_PAR_DEFAUT, Lent())), base_url=LOCAL)
    id = deposer(lent, ("a.jpg", jpeg()))["ajoutees"][0]
    assert lent.get(f"/api/photos/{id}/apres.jpg").status_code == 409
    assert lent.get("/api/zip").status_code == 409
    attendre(lent)
    assert lent.get(f"/api/photos/{id}/apres.jpg").status_code == 200


def test_photo_modifiee_pendant_le_calcul_de_son_apercu():
    atelier = Atelier(CONFIG_PAR_DEFAUT, SeuilDetoureur())
    client = TestClient(creer_app(atelier), base_url=LOCAL)
    id = deposer(client, ("a.jpg", jpeg()))["ajoutees"][0]
    attendre(client)
    original = atelier._preparer

    def remise_en_analyse(photo, r):  # une photo déposée entre-temps change la référence de séance
        resultat = original(photo, r)
        photo.etat = "attente"
        return resultat

    atelier._preparer = remise_en_analyse
    assert client.get(f"/api/photos/{id}/apres.jpg?nettete=0.1").status_code == 200

    def retrait(photo, r):
        resultat = original(photo, r)
        atelier.retirer(photo.id)
        return resultat

    atelier._preparer = retrait
    atelier.photos[id].etat = "prete"
    assert client.get(f"/api/photos/{id}/apres.jpg?nettete=0.2").status_code == 409


def test_telemetrie_coupee():
    app = creer_app(Atelier(CONFIG_PAR_DEFAUT, SeuilDetoureur()))
    config = app._telemetry  # FastAPI ≥ 0.160 : OpenTelemetry intégré, coupé ici
    assert not any(config[cle] for cle in ("tracing", "metrics", "logs", "auto_configure"))


def test_refuse_les_autres_sites(client):
    # Un site qui se fait passer pour le serveur (DNS rebinding) ne lit rien.
    assert client.get("/api/etat", headers={"Host": "attaquant.example:7860"}).status_code == 403
    assert client.get("/", headers={"Host": "attaquant.example"}).status_code == 403
    # Une autre page ne peut pas déposer de photos, ni en retirer.
    autre = {"Origin": "https://attaquant.example"}
    reponse = client.post("/api/photos", files=[("fichiers", ("a.jpg", jpeg(), "image/jpeg"))], headers=autre)
    assert reponse.status_code == 403
    assert client.get("/api/etat").json()["photos"] == []
    assert client.post("/api/photos", files=[("fichiers", ("a.jpg", jpeg(), "image/jpeg"))], headers={"Origin": "null"}).status_code == 403
    # La page elle-même, et localhost, restent acceptées.
    reponse = client.post("/api/photos", files=[("fichiers", ("a.jpg", jpeg(), "image/jpeg"))], headers={"Origin": LOCAL})
    assert reponse.status_code == 200 and len(reponse.json()["ajoutees"]) == 1
    assert client.get("/api/etat", headers={"Host": "localhost:7860"}).status_code == 200
