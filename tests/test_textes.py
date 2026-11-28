"""Interface bilingue : chaque message du traitement existe en français et en anglais."""

import copy
import io
import json
import re
import string
import time
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

from resell_studio.config import CONFIG_PAR_DEFAUT
from resell_studio.traitement.fichiers import PhotoIllisible, charger
from resell_studio.textes import MOTS, TEXTES, Mot, Texte, message_de, traduire
from resell_studio.interface.atelier import Atelier
from resell_studio.commande import main
from resell_studio.interface.serveur import creer_app

SOURCES = Path(__file__).parents[1] / "src"


def champs(modele):
    return {nom for _, nom, _, _ in string.Formatter().parse(modele) if nom}


def test_chaque_texte_existe_dans_les_deux_langues_avec_les_memes_parametres():
    for cle, (fr, en) in TEXTES.items():
        assert fr and en and fr != en, cle
        assert champs(fr) == champs(en), cle
    for cle, (fr, en) in MOTS.items():
        assert fr and en, cle


def test_chaque_cle_utilisee_dans_le_code_existe():
    code = "\n".join(p.read_text(encoding="utf-8") for p in SOURCES.rglob("*.py"))
    cles = set(re.findall(r'(?:Texte|\b_?t)\("(\w+)"', code))
    defauts = set(re.findall(r'_defaut\("(\w+)"', code))
    mots = set(re.findall(r'Mot\("(\w+)"', code)) | set(re.findall(r'"(\w+)": plein\[', code))
    assert cles and defauts
    assert cles <= TEXTES.keys()
    assert {d for d in defauts} | {f"{d}_titre" for d in defauts} <= TEXTES.keys()
    assert mots <= MOTS.keys()


def test_texte_reste_une_chaine_francaise():
    texte = Texte("petite_photo", largeur=120, hauteur=160)
    assert texte == "petite photo (120×160 px) : agrandie, elle sera peu nette"
    assert "120×160" in texte and isinstance(texte, str)
    assert traduire(texte, "en") == "small photo (120×160 px): enlarged, it will look soft"
    assert traduire(texte, "fr") == texte
    assert traduire("texte libre", "en") == "texte libre"  # rien à traduire : tel quel
    assert traduire(copy.deepcopy(texte), "en").startswith("small photo")  # la copie garde la clé


def test_mots_et_listes_traduits():
    texte = Texte("coupe", cotes=[Mot("bas"), Mot("droite")])
    assert "en bas et à droite" in texte
    assert "at the bottom and on the right" in traduire(texte, "en")
    assert "towards yellow and the right towards blue" in traduire(Texte("melange", gauche=Mot("jaune"), droite=Mot("bleu")), "en")


def test_erreur_de_fichier_traduisible(tmp_path):
    chemin = tmp_path / "vide.jpg"
    chemin.write_bytes(b"")
    try:
        charger(chemin)
    except PhotoIllisible as erreur:
        assert str(erreur) == "fichier vide (copie interrompue ?)"
        assert traduire(message_de(erreur), "en") == "empty file (interrupted copy?)"
    assert message_de(ValueError()) == "ValueError"


# --- API ----------------------------------------------------------------------------


class SeuilDetoureur:
    def masque(self, img):
        a = np.asarray(img, np.float32)
        return (np.linalg.norm(a - a[3, 3], axis=-1) > 40).astype(np.float32)


def jpeg(expo=1.0):
    a = np.full((800, 600, 3), 236, np.float32)
    a[200:600, 180:420] = (45, 70, 130)
    a = np.clip(a * expo, 0, 255).astype(np.uint8)
    tampon = io.BytesIO()
    Image.fromarray(a).save(tampon, "JPEG", quality=95)
    return tampon.getvalue()


def test_api_en_anglais():
    client = TestClient(creer_app(Atelier(CONFIG_PAR_DEFAUT, SeuilDetoureur())), base_url="http://127.0.0.1")
    reponse = client.post(
        "/api/photos?langue=en",
        files=[("fichiers", ("sombre.jpg", jpeg(0.45), "image/jpeg")), ("fichiers", ("vide.jpg", b"", "image/jpeg"))],
    ).json()
    assert reponse["refusees"][0]["erreur"] == "empty file (interrupted copy?)"
    fin = time.monotonic() + 30
    while client.get("/api/etat").json()["en_cours"] and time.monotonic() < fin:
        time.sleep(0.1)

    fr = client.get("/api/etat").json()
    en = client.get("/api/etat?langue=en").json()
    assert fr["langue"] == "fr"  # langue par défaut de config.yaml
    assert fr["photos"][0]["defauts"][0]["titre"] == "Photo trop sombre"
    assert en["photos"][0]["defauts"][0]["titre"] == "Photo too dark"
    assert "To retake it:" in en["photos"][0]["defauts"][0]["message"]
    assert client.get("/api/etat?langue=klingon").json()["photos"][0]["defauts"][0]["titre"] == "Photo trop sombre"

    id = en["photos"][0]["id"]

    infos = json.loads(client.get(f"/api/photos/{id}/apres.jpg?langue=en").headers["X-Infos"])
    assert infos["alertes"] and all(not any(c in a for c in "éèàç") for a in infos["alertes"])  # rien en français


# --- commande python -m resell_studio --------------------------------------------------------

FRANCAIS = re.compile(r"\b(Terminé|prêtes?|détour\w*|refaire|vérifier|Préréglage|fond|ombre|netteté|traitées?|Réglages|Dossier|demande|gros plan)\b", re.I)


def lot_varie(tmp_path):
    entree = tmp_path / "brutes"
    entree.mkdir()
    for nom, expo in [("a_face.jpg", 1.0), ("b_sombre.jpg", 0.45)]:
        (entree / nom).write_bytes(jpeg(expo))
    (entree / "c_vide.jpg").write_bytes(b"")
    return entree


def test_commande_en_anglais(tmp_path, capsys, monkeypatch, config_perso):
    monkeypatch.chdir(tmp_path)
    config_perso.write_text("prereglages: {cintre: {}}", encoding="utf-8")
    entree = lot_varie(tmp_path)

    code = main([str(entree), "--output", "pretes", "--language", "en", "--contact-sheet", "--no-cutout", "a_*"], SeuilDetoureur())

    sortie = capsys.readouterr().out
    assert code == 1
    assert "Preset “cintre”" in sortie and "background white" in sortie and "shadow yes" in sortie
    assert "Done in" in sortie and "2 photo(s) ready in pretes/" in sortie
    assert "Photo(s) to retake (1):" in sortie and "b_sombre.jpg — Photo too dark: the photo lacked" in sortie
    assert "not cut out at your request: a_face.jpg" in sortie
    assert "c_vide.jpg: empty file (interrupted copy?)" in sortie
    assert "Contact sheet:" in sortie
    assert not FRANCAIS.findall(sortie.split("\n", 1)[1]), FRANCAIS.findall(sortie)  # hors chemin du config


def test_commande_langue_lue_dans_config(tmp_path, capsys, monkeypatch, config_perso):
    monkeypatch.chdir(tmp_path)
    config_perso.write_text("langue: en\nprereglages: {p: {fond: violet}}", encoding="utf-8")
    assert main(["x/"], SeuilDetoureur()) == 2
    erreur = capsys.readouterr().err
    assert erreur.startswith(f"Settings ({config_perso}): ") and "“violet” unknown (possible values:" in erreur

    with __import__("pytest").raises(SystemExit):
        main(["--help"], SeuilDetoureur())
    aide = capsys.readouterr().out
    assert "folder of raw photos" in aide and "--output FOLDER, --sortie FOLDER" in aide

    # --langue l'emporte sur config.yaml
    assert main(["x/", "--langue", "fr"], SeuilDetoureur()) == 2
    assert capsys.readouterr().err.startswith(f"Réglages ({config_perso}) : ")


def test_commande_en_francais_par_defaut(tmp_path, capsys, monkeypatch, config_perso):
    monkeypatch.chdir(tmp_path)
    config_perso.write_text("prereglages: {p: {}}", encoding="utf-8")
    assert main(["introuvable/"], SeuilDetoureur()) == 2
    assert capsys.readouterr().err.startswith("Dossier introuvable : ")
