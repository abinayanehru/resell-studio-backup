"""Étape 7 : chaque défaut de prise de vue est signalé, et seulement lui."""

import io
import time

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from resell_studio.config import CONFIG_PAR_DEFAUT
from resell_studio.traitement.controle import controler, gros_plan_probable, largeur_flou
from resell_studio.traitement.detourage import detourer
from resell_studio.traitement.lot import resume, traiter_lot
from resell_studio.traitement.lumiere import corriger_lumiere, lineaire_vers_srgb, srgb_vers_lineaire
from resell_studio.reglages import Reglages
from resell_studio.interface.atelier import Atelier
from resell_studio.interface.serveur import creer_app

R = Reglages()
H, W = 1000, 750
VETEMENT = np.array([(235, 220), (320, 210), (375, 235), (430, 210), (515, 220), (645, 350), (575, 410),
                     (530, 370), (530, 850), (220, 850), (220, 370), (175, 410), (105, 350)])


class SeuilDetoureur:
    """Masque = ce qui s'écarte nettement de la couleur du coin (le fond), sans modèle."""

    def masque(self, img):
        a = cv2.GaussianBlur(np.asarray(img, np.float32), (0, 0), 2)
        return (np.linalg.norm(a - a[3, 3], axis=-1) > 30).astype(np.float32)


def photo(vetement=(45, 70, 130), fond=236, lumiere=(0.92, 1.0, 1.08), expo=0.9, flou=0.0, bouge=0,
          decalage=(0, 0), melange=False, texture=False, plein=False):
    a = np.full((H, W, 3), fond, np.float32)
    cv2.line(a, (375 + decalage[0], 90 + decalage[1]), (375 + decalage[0], 165 + decalage[1]), (90, 70, 50), 5)
    if plein:
        a[:] = vetement
    else:
        cv2.fillPoly(a, [VETEMENT + np.array(decalage)], vetement)
    if texture:  # maille : fines côtes et grain
        rng = np.random.default_rng(0)
        dans = np.all(np.abs(a - vetement) < 1, axis=2)
        a += ((np.sin(np.arange(W) * 2 * np.pi / 6)[None, :] * 16 + rng.normal(0, 6, (H, W))) * dans)[..., None]
    if flou:
        a = cv2.GaussianBlur(a, (0, 0), flou)
    if bouge:
        noyau = np.zeros((bouge, bouge), np.float32)
        noyau[bouge // 2] = 1 / bouge
        a = cv2.filter2D(a, -1, noyau)
    a += np.random.default_rng(1).normal(0, 2.5, a.shape)
    lin = srgb_vers_lineaire(np.clip(a, 0, 255) / 255) * expo
    if melange:  # fenêtre bleutée à gauche, lampe orangée à droite
        t = np.linspace(0, 1, W)[None, :, None]
        lin = lin * ((1 - t) * np.array([0.85, 0.98, 1.18]) + t * np.array([1.25, 1.0, 0.72]))
    else:
        lin = lin * np.array(lumiere)
    return Image.fromarray(np.rint(lineaire_vers_srgb(np.clip(lin, 0, 1)) * 255).astype(np.uint8))


def defauts(img):
    corrigee, dl = corriger_lumiere(img, R.lumiere)
    _, dd = detourer(corrigee, SeuilDetoureur(), R.detourage, dl.fond_visible)
    return [d.code for d in controler(img, corrigee, dl, dd, R.controle, R.lumiere, R.detourage)]


# --- chaque défaut ---------------------------------------------------------------


@pytest.mark.parametrize("nom, img", [
    ("nette", photo()),
    ("maille nette", photo((150, 60, 50), texture=True)),
    ("un peu sous-exposée", photo(expo=0.55)),
    ("fond crème neutralisé", photo((60, 120, 70), fond=(240, 230, 210), lumiere=(1, 1, 1))),
    ("gros plan uni", photo(plein=True)),
    ("gros plan de maille", photo((150, 60, 50), texture=True, plein=True)),
])
def test_bonne_photo_sans_alerte(nom, img):
    assert defauts(img) == []


@pytest.mark.parametrize("img", [photo(flou=2.0), photo(flou=4.0), photo(bouge=17), photo((150, 60, 50), texture=True, flou=2.0)])
def test_flou(img):
    assert defauts(img) == ["flou"]


def test_mesure_de_flou_independante_du_contraste():
    pale, franc = photo((200, 205, 215)), photo((20, 25, 40))
    assert abs(largeur_flou(pale) - largeur_flou(franc)) < 0.3
    assert largeur_flou(Image.new("RGB", (300, 400), (120, 80, 60))) is None  # rien pour juger


def test_trop_sombre():
    assert defauts(photo(expo=0.25)) == ["sombre"]
    assert defauts(photo(expo=0.10)) == ["sombre"]  # fond méconnaissable, mais pas un gros plan


@pytest.mark.parametrize("decalage, cote", [((0, 300), "en bas"), ((260, 0), "à droite"), ((-250, 0), "à gauche")])
def test_vetement_coupe(decalage, cote):
    img = photo(decalage=decalage)
    corrigee, dl = corriger_lumiere(img, R.lumiere)
    _, dd = detourer(corrigee, SeuilDetoureur(), R.detourage, dl.fond_visible)
    trouves = controler(img, corrigee, dl, dd, R.controle, R.lumiere, R.detourage)
    assert [d.code for d in trouves] == ["coupe"]
    assert cote in trouves[0].message


@pytest.mark.parametrize("lumiere", [(1.5, 1.0, 0.62), (1.7, 1.0, 0.5)])
def test_dominante_qui_persiste(lumiere):
    # Lumière plus jaune que ce que la correction peut rattraper ; au-delà, le fond n'est
    # même plus reconnu comme tel, mais garde sa dominante.
    img = photo(lumiere=lumiere)
    corrigee, dl = corriger_lumiere(img, R.lumiere)
    _, dd = detourer(corrigee, SeuilDetoureur(), R.detourage, dl.fond_visible)
    trouves = controler(img, corrigee, dl, dd, R.controle, R.lumiere, R.detourage)
    assert [d.code for d in trouves] == ["dominante"]
    assert "le jaune" in trouves[0].message


def test_eclairage_melange():
    img = photo(melange=True)
    corrigee, dl = corriger_lumiere(img, R.lumiere)
    _, dd = detourer(corrigee, SeuilDetoureur(), R.detourage, dl.fond_visible)
    (defaut,) = controler(img, corrigee, dl, dd, R.controle, R.lumiere, R.detourage)
    assert defaut.code == "melange"
    assert "gauche de la photo tire sur le bleu" in defaut.message and "droite sur le jaune" in defaut.message


def test_chaque_message_dit_comment_refaire():
    for img in [photo(flou=4), photo(expo=0.25), photo(decalage=(0, 300)), photo(melange=True), photo(lumiere=(1.7, 1, 0.5))]:
        corrigee, dl = corriger_lumiere(img, R.lumiere)
        _, dd = detourer(corrigee, SeuilDetoureur(), R.detourage, dl.fond_visible)
        for d in controler(img, corrigee, dl, dd, R.controle, R.lumiere, R.detourage):
            assert "Pour la refaire" in d.message and len(d.titre) <= 22


def test_gros_plan_reconnu_meme_avec_texture():
    assert gros_plan_probable(photo((150, 60, 50), texture=True, plein=True), R.controle)
    assert not gros_plan_probable(photo(), R.controle)


def test_controle_rapide():
    img = photo()
    corrigee, dl = corriger_lumiere(img, R.lumiere)
    _, dd = detourer(corrigee, SeuilDetoureur(), R.detourage, dl.fond_visible)
    debut = time.perf_counter()
    controler(img, corrigee, dl, dd, R.controle, R.lumiere, R.detourage)
    assert time.perf_counter() - debut < 1.0


# --- intégration ---------------------------------------------------------------------


def test_resume_du_lot_liste_les_photos_a_refaire(tmp_path):
    entree = tmp_path / "brutes"
    entree.mkdir()
    photo().save(entree / "1_face.jpg", quality=95)
    photo(flou=4).save(entree / "2_dos_flou.jpg", quality=95)
    photo(decalage=(0, 300)).save(entree / "3_coupee.jpg", quality=95)

    rapport = traiter_lot(entree, tmp_path / "pretes", Reglages(), SeuilDetoureur())
    texte = resume(rapport, tmp_path / "pretes", 10)

    assert "Photo(s) à refaire (2)" in texte
    assert "2_dos_flou.jpg — Photo floue : " in texte and "3_coupee.jpg — Vêtement coupé : " in texte
    assert "1_face.jpg —" not in texte
    assert (tmp_path / "pretes" / "2_dos_flou-vinted.jpg").exists()  # signalée, mais quand même traitée


def test_interface_renvoie_les_defauts():
    client = TestClient(creer_app(Atelier(CONFIG_PAR_DEFAUT, SeuilDetoureur())), base_url="http://127.0.0.1")
    fichiers = []
    for nom, img in [("a_nette.jpg", photo()), ("b_sombre.jpg", photo(expo=0.25))]:
        tampon = io.BytesIO()
        img.save(tampon, "JPEG", quality=95)
        fichiers.append(("fichiers", (nom, tampon.getvalue(), "image/jpeg")))
    client.post("/api/photos", files=fichiers)
    fin = time.monotonic() + 30
    while client.get("/api/etat").json()["en_cours"] and time.monotonic() < fin:
        time.sleep(0.1)

    photos = {p["nom"]: p for p in client.get("/api/etat").json()["photos"]}
    assert photos["a_nette.jpg"]["defauts"] == []
    (defaut,) = photos["b_sombre.jpg"]["defauts"]
    assert defaut["titre"] == "Photo trop sombre" and "Pour la refaire" in defaut["message"]
