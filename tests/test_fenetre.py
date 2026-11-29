"""Fenêtre de l'application : enregistrement du zip, confirmation à la fermeture, paquet .app."""

import io
import os
import plistlib
import shutil
import time
import zipfile

import numpy as np
import pytest
from PIL import Image

from resell_studio.config import CONFIG_PAR_DEFAUT
from resell_studio.interface import application, fenetre
from resell_studio.interface.atelier import Atelier


class SeuilDetoureur:
    def masque(self, img):
        a = np.asarray(img, np.float32)
        return (np.linalg.norm(a - a[3, 3], axis=-1) > 40).astype(np.float32)


class FausseFenetre:
    """Remplace la fenêtre pywebview : la boîte « Enregistrer sous… » répond toute seule."""

    def __init__(self, reponse):
        self.reponse = reponse
        self.demandes = []

    def create_file_dialog(self, *args, **kwargs):
        self.demandes.append(kwargs)
        return self.reponse


def jpeg():
    a = np.full((800, 600, 3), 236, np.uint8)
    a[200:600, 180:420] = (45, 70, 130)
    tampon = io.BytesIO()
    Image.fromarray(a).save(tampon, "JPEG", quality=95)
    return tampon.getvalue()


@pytest.fixture
def atelier():
    atelier = Atelier(CONFIG_PAR_DEFAUT, SeuilDetoureur())
    atelier.ajouter("face.jpg", jpeg())
    fin = time.monotonic() + 30
    while atelier.en_cours() and time.monotonic() < fin:
        time.sleep(0.05)
    return atelier


@pytest.fixture(autouse=True)
def pas_de_finder(monkeypatch):
    monkeypatch.setattr(fenetre, "montrer_dans_le_finder", lambda chemin: None)


def test_zip_enregistre_par_la_boite_du_systeme(atelier, tmp_path):
    pont = fenetre.Pont(atelier)
    pont._fenetre = FausseFenetre(str(tmp_path / "mes-photos.zip"))

    resultat = pont.enregistrer_zip({"prereglage": "vetement_cintre", "format": "1:1", "langue": "fr"})

    assert resultat == {"chemin": str(tmp_path / "mes-photos.zip")}
    assert pont._fenetre.demandes[0]["save_filename"] == "resell-studio-photos.zip"
    archive = zipfile.ZipFile(tmp_path / "mes-photos.zip")
    assert archive.namelist() == ["face-vinted.jpg"]
    assert Image.open(io.BytesIO(archive.read("face-vinted.jpg"))).size == (1600, 1600)


def test_zip_annule_ou_refuse(atelier, tmp_path):
    pont = fenetre.Pont(atelier)
    pont._fenetre = FausseFenetre(None)
    assert pont.enregistrer_zip({"langue": "en"}) == {"annule": True}

    assert "between" in pont.enregistrer_zip({"marge": "5", "langue": "en"})["erreur"]
    atelier.photos[next(iter(atelier.photos))].etat = "analyse"
    assert pont.enregistrer_zip({"langue": "en"}) == {"erreur": "some photos are still being cut out"}


def test_reglages_ouverts_dans_l_editeur(monkeypatch, tmp_path):
    ouverts = []
    monkeypatch.setattr(fenetre, "ouvrir_dans_editeur", ouverts.append)
    # Avant le démarrage du serveur (écran d'ouverture, réglages invalides) comme après.
    assert fenetre.Pont(chemin_config=tmp_path / "config.yaml").ouvrir_reglages() == {"chemin": str(tmp_path / "config.yaml")}
    fenetre.Pont(Atelier(CONFIG_PAR_DEFAUT, SeuilDetoureur())).ouvrir_reglages()
    assert ouverts == [tmp_path / "config.yaml", CONFIG_PAR_DEFAUT]


def test_confirmation_a_la_fermeture_seulement_avec_des_photos():
    atelier = Atelier(CONFIG_PAR_DEFAUT, SeuilDetoureur())
    nombres = []
    atelier.au_changement = nombres.append
    photo = atelier.ajouter("a.jpg", jpeg())
    atelier.retirer(photo.id)
    assert nombres == [1, 0]


@pytest.mark.parametrize("langue, quitter", [("fr", "Quitter"), ("en", "Quit")])
def test_menus_et_dialogues_natifs_traduits(langue, quitter):
    textes = fenetre.textes_natifs(langue)
    assert textes["global.quit"] == textes["cocoa.menu.quit"] == quitter
    assert "Resell Studio" in textes["global.quitConfirmation"]


@pytest.mark.skipif(not shutil.which("iconutil"), reason="iconutil : macOS seulement")
def test_application_mac(tmp_path):
    chemin = application.creer(tmp_path)

    assert chemin.name == "Resell Studio.app"
    infos = plistlib.loads((chemin / "Contents" / "Info.plist").read_bytes())
    assert infos["CFBundleName"] == "Resell Studio" and infos["CFBundleExecutable"] == "resell-studio"
    assert (chemin / "Contents" / "Resources" / f"{infos['CFBundleIconFile']}.icns").stat().st_size > 10_000
    lanceur = chemin / "Contents" / "MacOS" / "resell-studio"
    assert os.access(lanceur, os.X_OK)
    script = lanceur.read_text()
    assert "-P -m resell_studio.interface" in script and '../../..' in script  # .venv voisin, chemin relatif

    application.creer(tmp_path)  # recréer par-dessus ne pose pas de problème
    assert len(list(tmp_path.iterdir())) == 1


@pytest.mark.parametrize("langue", ["fr", "en"])
def test_ouverture_animee(langue):
    page = fenetre.page_intro(langue)
    assert f'<html lang="{langue}">' in page
    # L'accroche passe toujours du français à l'anglais.
    assert '<div class="ligne fr" lang="fr"><span>Lumière.</span><span>Fond.</span><span>Cadrage.</span></div>' in page
    assert '<div class="ligne en" lang="en"><span>Light.</span><span>Background.</span><span>Frame.</span></div>' in page
    assert "Resell Studio" in page and "<b>Roffa</b>" in page
    assert "{{" not in page  # aucun champ oublié
    # Rien à charger en ligne : ni script, ni feuille de style, ni police, ni image distante.
    assert "<link" not in page and 'src="http' not in page and "url(http" not in page and "@import" not in page
    assert "function serveurPret(" in page and "function echec(" in page
