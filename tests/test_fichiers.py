from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageCms

from resell_studio.traitement.pipeline import nom_sortie
from resell_studio.traitement.fichiers import charger, exporter, lister_photos, redimensionner

from conftest import fabriquer_photo


def test_orientation_exif_appliquee(tmp_path):
    # Photo de téléphone tenue verticalement : pixels en paysage + EXIF « tourner de 90° ».
    img = Image.new("RGB", (400, 300), (200, 200, 200))
    exif = Image.Exif()
    exif[0x0112] = 6
    chemin = tmp_path / "portrait.jpg"
    img.save(chemin, exif=exif)

    assert charger(chemin).size == (300, 400)


def test_heic_accepte(tmp_path):
    chemin = tmp_path / "iphone.heic"
    fabriquer_photo().save(chemin, quality=90)

    img = charger(chemin)
    assert img.mode == "RGB"
    assert img.size == (600, 800)


def test_profil_display_p3_converti_en_srgb(tmp_path):
    # Les iPhone enregistrent en Display P3, plus large que le sRGB : un orange P3
    # doit devenir plus saturé une fois converti, sinon le profil a été ignoré.
    chemin_icc = Path("/System/Library/ColorSync/Profiles/Display P3.icc")
    if not chemin_icc.exists():
        pytest.skip("profil Display P3 absent de ce système")
    p3 = ImageCms.ImageCmsProfile(str(chemin_icc))
    chemin = tmp_path / "p3.jpg"
    Image.new("RGB", (50, 50), (200, 120, 60)).save(
        chemin, icc_profile=p3.tobytes(), quality=100, subsampling=0
    )

    r, _, b = np.asarray(charger(chemin))[25, 25].astype(int)
    assert r > 205 and b < 60


def test_png_transparent_pose_sur_blanc(tmp_path):
    img = Image.new("RGBA", (20, 20), (0, 0, 0, 0))
    chemin = tmp_path / "transparent.png"
    img.save(chemin)

    assert np.asarray(charger(chemin)).min() == 255


def test_redimensionnement_2000_max_sans_agrandir():
    assert redimensionner(Image.new("RGB", (4032, 3024)), 2000).size == (2000, 1500)
    assert redimensionner(Image.new("RGB", (3024, 4032)), 2000).size == (1500, 2000)
    assert redimensionner(Image.new("RGB", (800, 600)), 2000).size == (800, 600)


def test_export_jpeg_qualite_sans_gps(tmp_path):
    chemin = tmp_path / "sortie.jpg"
    exporter(fabriquer_photo(), chemin, 90)

    with Image.open(chemin) as img:
        assert img.format == "JPEG"
        assert not img.getexif()
        assert img.info.get("icc_profile")


def test_lister_photos_ignore_les_autres_fichiers(tmp_path):
    for nom in ["a.JPG", "b.heic", "c.png", "notes.txt", ".DS_Store", "._a.jpg"]:
        (tmp_path / nom).touch()

    assert [p.name for p in lister_photos(tmp_path)] == ["a.JPG", "b.heic", "c.png"]


def test_nom_sortie_sans_collision():
    pris = set()
    assert nom_sortie(Path("robe.jpg"), pris) == "robe.jpg"
    assert nom_sortie(Path("robe.HEIC"), pris) == "robe_heic.jpg"
