"""Cas limites de bout en bout : chaque fichier doit donner une photo prête ou un message
clair en français, et un fichier raté ne doit jamais arrêter le reste du lot."""

import io
import time

import numpy as np
import pytest
from PIL import Image
from pillow_heif import register_heif_opener

from resell_studio.traitement.fichiers import PhotoIllisible, charger
from resell_studio.traitement.lot import resume, traiter_lot
from resell_studio.reglages import Reglages
from resell_studio.commande import main

register_heif_opener()


class SeuilDetoureur:
    def masque(self, img):
        a = np.asarray(img, np.float32)
        return (np.linalg.norm(a - a[2, 2], axis=-1) > 40).astype(np.float32)


def scene(largeur=600, hauteur=800, vetement=(40, 60, 130), fond=236):
    """Vêtement haut et étroit sur fond clair."""
    a = np.full((hauteur, largeur, 3), fond, np.uint8)
    a[hauteur // 4 : hauteur * 3 // 4, largeur * 3 // 10 : largeur * 7 // 10] = vetement
    return Image.fromarray(a)


def traiter(dossier, tmp_path):
    rapport = traiter_lot(dossier, tmp_path / "pretes", Reglages(), SeuilDetoureur())
    return rapport, {source.name: erreur for source, erreur in rapport.echecs}


def boite_sombre(img):
    ys, xs = np.nonzero(np.asarray(img).mean(axis=-1) < 150)
    return xs.max() - xs.min(), ys.max() - ys.min()


# --- formats et orientation ----------------------------------------------------


def test_orientation_exif_appliquee_de_bout_en_bout(tmp_path):
    # Capteur en paysage + EXIF « tourner de 90° » : le vêtement doit sortir debout.
    entree = tmp_path / "brutes"
    entree.mkdir()
    couchee = scene().transpose(Image.Transpose.ROTATE_90)  # 800×600, vêtement couché
    exif = Image.Exif()
    exif[0x0112] = 6  # 6 = afficher tourné de 90° dans le sens horaire
    couchee.save(entree / "telephone.jpg", exif=exif, quality=95)

    rapport, echecs = traiter(entree, tmp_path)

    assert not echecs
    largeur, hauteur = boite_sombre(Image.open(tmp_path / "pretes" / "telephone-vinted.jpg"))
    assert hauteur > 1.5 * largeur  # debout, pas couché


def test_heic_de_bout_en_bout(tmp_path):
    entree = tmp_path / "brutes"
    entree.mkdir()
    scene().save(entree / "IMG_0001.HEIC")

    rapport, echecs = traiter(entree, tmp_path)

    assert not echecs and rapport.resultats[0].methode == "détourage"
    assert Image.open(tmp_path / "pretes" / "IMG_0001-vinted.jpg").size == (1200, 1600)


def test_png_transparent_de_bout_en_bout(tmp_path):
    # Vêtement déjà détouré par une autre appli : fond transparent → posé sur blanc, traité.
    entree = tmp_path / "brutes"
    entree.mkdir()
    a = np.zeros((800, 600, 4), np.uint8)
    a[200:600, 180:420] = (150, 30, 40, 255)
    Image.fromarray(a, "RGBA").save(entree / "detoure.png")

    rapport, echecs = traiter(entree, tmp_path)

    assert not echecs
    sortie = np.asarray(Image.open(tmp_path / "pretes" / "detoure-vinted.jpg"))
    assert sortie[10, 10].min() >= 250  # pas de fond noir (la transparence n'est pas du noir)


def test_png_16_bits_niveaux_de_gris(tmp_path):
    a = (np.full((400, 300), 50000, np.uint16))
    a[100:300, 90:210] = 8000
    chemin = tmp_path / "scan.png"
    Image.fromarray(a).save(chemin)
    img = np.asarray(charger(chemin)).astype(int)
    assert 180 < img[10, 10, 0] < 200 and img[200, 150, 0] < 40  # pas tout blanc


# --- tailles extrêmes ------------------------------------------------------------


def test_tres_petite_image_traitee_et_signalee(tmp_path):
    entree = tmp_path / "brutes"
    entree.mkdir()
    scene(120, 160).save(entree / "vignette.jpg", quality=95)

    rapport, echecs = traiter(entree, tmp_path)

    assert not echecs
    assert any("petite photo (120×160 px)" in a for a in rapport.resultats[0].alertes)
    assert Image.open(tmp_path / "pretes" / "vignette-vinted.jpg").size == (1200, 1600)


@pytest.mark.parametrize("taille", [(1, 1), (40, 30), (99, 60)])
def test_image_minuscule_refusee_clairement(tmp_path, taille):
    entree = tmp_path / "brutes"
    entree.mkdir()
    Image.new("RGB", taille, (200, 50, 50)).save(entree / "minuscule.png")
    scene().save(entree / "normale.jpg")

    rapport, echecs = traiter(entree, tmp_path)

    assert "trop petite" in echecs["minuscule.png"] and f"{taille[0]}×{taille[1]} px" in echecs["minuscule.png"]
    assert [r.source.name for r in rapport.resultats] == ["normale.jpg"]  # le reste du lot passe


def test_image_enorme_rapide_et_legere(tmp_path):
    # 48 Mpx (téléphone récent) : décodée directement à taille réduite.
    chemin = tmp_path / "enorme.jpg"
    scene(8000, 6000).save(chemin, quality=90)
    debut = time.perf_counter()
    img = charger(chemin, taille_max=2000)
    assert time.perf_counter() - debut < 2.0
    assert max(img.size) <= 8000 // 2  # le décodeur a sauté les détails inutiles
    assert max(img.size) >= 2000  # sans descendre sous la taille de travail


def test_image_au_dela_de_la_limite_refusee_clairement(tmp_path, monkeypatch):
    # Limite abaissée pour le test : une vraie image de 250 Mpx prendrait 750 Mo en mémoire.
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1_000_000)
    chemin = tmp_path / "geante.png"
    Image.new("RGB", (3000, 1000), (240, 240, 240)).save(chemin)
    with pytest.raises(PhotoIllisible, match="trop grande"):
        charger(chemin)


# --- fichiers corrompus -------------------------------------------------------------


def jpeg_octets():
    tampon = io.BytesIO()
    scene().save(tampon, "JPEG", quality=95)
    return tampon.getvalue()


CORROMPUS = {
    "coupee.jpg": (lambda: jpeg_octets()[: len(jpeg_octets()) // 2], "incomplète"),
    "vide.jpg": (lambda: b"", "vide"),
    "texte.jpg": (lambda: "Liste de courses".encode(), "pas une image reconnue"),
    "faux.heic": (lambda: b"\x00\x00\x00\x18ftypheic" + bytes(200), "pas une image reconnue"),
    "entete_seul.png": (lambda: b"\x89PNG\r\n\x1a\n" + bytes(30), "pas une image reconnue"),
}


@pytest.mark.parametrize("nom", list(CORROMPUS))
def test_fichier_corrompu_message_clair(tmp_path, nom):
    octets, attendu = CORROMPUS[nom]
    chemin = tmp_path / nom
    chemin.write_bytes(octets())
    with pytest.raises(PhotoIllisible) as erreur:
        charger(chemin)
    message = str(erreur.value)
    assert attendu in message
    assert "Traceback" not in message


def test_lot_avec_fichiers_corrompus_ne_plante_pas(tmp_path, capsys):
    entree = tmp_path / "brutes"
    entree.mkdir()
    for nom, (octets, _) in CORROMPUS.items():
        (entree / nom).write_bytes(octets())
    scene().save(entree / "bonne.jpg")

    code = main([str(entree), "--sortie", str(tmp_path / "pretes")], SeuilDetoureur())

    texte = capsys.readouterr().out
    assert code == 1  # signale qu'il y a eu des échecs
    assert "1 photo(s) prête(s)" in texte
    assert f"{len(CORROMPUS)} photo(s) non traitée(s)" in texte
    for nom in CORROMPUS:
        assert nom in texte
    assert (tmp_path / "pretes" / "bonne-vinted.jpg").exists()


def test_resume_lisible_pour_un_fichier_coupe(tmp_path):
    entree = tmp_path / "brutes"
    entree.mkdir()
    (entree / "coupee.jpg").write_bytes(jpeg_octets()[:3000])
    rapport, _ = traiter(entree, tmp_path)
    assert "coupee.jpg : image incomplète (fichier coupé, copie interrompue ?)" in resume(rapport, tmp_path, 1)
