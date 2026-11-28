import cv2
import numpy as np
from PIL import Image

from resell_studio.traitement.cadrage import (
    ACadrer,
    accentuer,
    boite_masque,
    cadrer_serie,
    cadrer_sans_detourage,
    zone_importante,
)
from resell_studio.traitement.fichiers import exporter
from resell_studio.reglages import FORMATS, ReglagesCadrage

R = ReglagesCadrage(nettete=0.0)
BLANC = (255, 255, 255)


def detoure(boite, taille=(1500, 2000), couleur=(30, 60, 140)):
    """Article rectangulaire déjà posé sur fond blanc, avec sa boîte."""
    a = np.full((taille[1], taille[0], 3), 255, np.uint8)
    x0, y0, x1, y1 = boite
    a[y0:y1, x0:x1] = couleur
    return ACadrer(Image.fromarray(a), tuple(map(float, boite)), detoure=True, fond=BLANC)


def boite_sombre(img, seuil=200):
    a = np.asarray(img).mean(axis=-1) < seuil
    ys, xs = np.nonzero(a)
    return xs.min(), ys.min(), xs.max() + 1, ys.max() + 1


def test_formats_de_sortie():
    item = detoure((500, 400, 1000, 1600))
    for nom, taille in FORMATS.items():
        (sortie,) = cadrer_serie([item], ReglagesCadrage(format=nom, nettete=0))
        assert sortie.image.size == taille
    assert FORMATS["3:4"] == (1200, 1600)


def test_article_centre_avec_la_marge():
    (sortie,) = cadrer_serie([detoure((200, 300, 700, 1700))], R)  # 500 × 1400, contraint en hauteur
    x0, y0, x1, y1 = boite_sombre(sortie.image)
    marge = 0.08 * 1200
    assert abs(y0 - marge) <= 2 and abs(1600 - y1 - marge) <= 2
    assert abs((x0 + x1) / 2 - 600) <= 2


def test_meme_echelle_dans_une_serie():
    grand = detoure((400, 200, 1100, 1800))  # 1600 px de haut
    petit = detoure((500, 450, 1000, 1550))  # 1100 px de haut
    s_grand, s_petit = cadrer_serie([grand, petit], R)
    hauteur = lambda img: boite_sombre(img)[3] - boite_sombre(img)[1]
    assert abs(hauteur(s_petit.image) / hauteur(s_grand.image) - 1100 / 1600) < 0.01
    assert not s_petit.alertes and not s_grand.alertes

    s_grand, s_petit = cadrer_serie([grand, petit], ReglagesCadrage(echelle="photo", nettete=0))
    assert abs(hauteur(s_petit.image) - hauteur(s_grand.image)) <= 2


def test_photo_prise_de_bien_plus_pres_garde_sa_propre_echelle():
    normaux = [detoure((500, 500, 1000, 1500)) for _ in range(3)]
    gros = detoure((20, 20, 1480, 1980))
    sorties = cadrer_serie(normaux + [gros], R)
    hauteur = boite_sombre(sorties[0].image)[3] - boite_sombre(sorties[0].image)[1]
    assert hauteur > 0.8 * 1600 * 0.84  # les autres ne sont pas rapetissés
    assert any("propre échelle" in a for a in sorties[-1].alertes)


def test_agrandissement_limite():
    (sortie,) = cadrer_serie([detoure((700, 900, 800, 1100))], R)  # minuscule
    x0, y0, x1, y1 = boite_sombre(sortie.image)
    assert abs((y1 - y0) - 200 * R.agrandissement_max) <= 3


def test_article_coupe_par_le_bas_reste_au_bord():
    # Long manteau qui sort de la photo par le bas : pas de bande blanche dessous.
    (sortie,) = cadrer_serie([detoure((400, 600, 1100, 2000))], R)
    a = np.asarray(sortie.image)
    assert a[-1, 600].mean() < 200


def test_sans_detourage_meme_format_rien_n_est_coupe():
    # Une photo 3:4 (iPhone) mise en 3:4 garde tout son champ.
    a = np.random.default_rng(0).integers(0, 255, (2000, 1500, 3), np.uint8)
    item = ACadrer(Image.fromarray(a))
    sortie = cadrer_sans_detourage(item, (1200, 1600), R)
    attendu = Image.fromarray(a).resize((1200, 1600), Image.Resampling.LANCZOS)
    ecart = np.abs(np.asarray(sortie.image).astype(int) - np.asarray(attendu).astype(int))
    assert ecart.mean() < 1
    assert not sortie.alertes


def test_sans_detourage_carre_garde_l_etiquette_decentree():
    # Étiquette dans le haut d'un gros plan de tissu : le carré la garde entière.
    a = np.full((2000, 1500, 3), (120, 90, 70), np.uint8)
    a[150:550, 500:1000] = (250, 250, 245)
    img = Image.fromarray(a)
    assert zone_importante(img, R) is not None
    sortie = cadrer_sans_detourage(ACadrer(img), (1600, 1600), R)
    clair = np.asarray(sortie.image).mean(axis=-1) > 200
    assert clair.sum() / (1600 / 1500) ** 2 > 0.97 * 400 * 500
    assert not sortie.alertes


def test_sans_detourage_fond_eclairci_prolonge_au_lieu_de_couper():
    # Chemise haute sur fond déjà éclairci au blanc, mise au carré : le fond est prolongé.
    a = np.full((2000, 1500, 3), 255, np.uint8)
    a[100:1900, 400:1100] = 235
    item = ACadrer(Image.fromarray(a), (400.0, 100.0, 1100.0, 1900.0), fond=BLANC)
    sortie = cadrer_sans_detourage(item, (1600, 1600), R)
    x0, y0, x1, y1 = boite_sombre(sortie.image, seuil=245)
    assert y0 > 10 and y1 < 1590  # chemise entière, avec une marge
    assert not sortie.alertes


def test_sans_detourage_vrai_fond_coupe_et_signale():
    a = np.full((2000, 1500, 3), 200, np.uint8)  # fond d'origine gris, non prolongeable
    a[100:1900, 400:1100] = (30, 40, 90)
    item = ACadrer(Image.fromarray(a), (400.0, 100.0, 1100.0, 1900.0), fond=BLANC)
    sortie = cadrer_sans_detourage(item, (1600, 1600), R)
    assert any("coupe" in a for a in sortie.alertes)
    assert np.asarray(sortie.image)[0, 800].mean() < 100  # pas de bande blanche inventée


def test_accentuation_renforce_les_bords_sans_toucher_aux_aplats():
    a = np.full((200, 200, 3), 120, np.uint8)
    a[:, 100:] = 160
    bruit = np.random.default_rng(1).integers(-1, 2, a.shape)
    img = Image.fromarray(np.clip(a + bruit, 0, 255).astype(np.uint8))
    net = np.asarray(accentuer(img, ReglagesCadrage(nettete=0.5))).astype(int)
    origine = np.asarray(img).astype(int)

    assert net[100, 100, 1] > origine[100, 100, 1] + 3  # bord plus franc des deux côtés
    assert net[100, 99, 1] < origine[100, 99, 1] - 3
    assert np.abs(net[:, 20:80] - origine[:, 20:80]).max() == 0  # grain du fond non renforcé
    assert accentuer(img, ReglagesCadrage(nettete=0)) is img


def test_accentuation_ne_change_pas_la_teinte():
    a = np.full((100, 100, 3), (150, 40, 50), np.uint8)
    a[:, 50:] = (110, 20, 30)
    net = np.asarray(accentuer(Image.fromarray(a), ReglagesCadrage(nettete=1.0))).astype(int)
    ecarts = net[50, 48:53] - a[50, 48:53].astype(int)
    assert np.all(np.ptp(ecarts, axis=1) <= 1)  # même décalage sur les trois canaux


def test_fichier_final_sous_1_mo(tmp_path):
    rng = np.random.default_rng(2)
    maille = np.clip(128 + cv2.GaussianBlur(rng.normal(0, 60, (1600, 1200, 3)).astype(np.float32), (0, 0), 0.8), 0, 255)
    bruit = rng.integers(0, 255, (1600, 1200, 3))  # pire cas : incompressible
    for nom, a in (("maille", maille), ("bruit", bruit)):
        qualite = exporter(Image.fromarray(a.astype(np.uint8)), tmp_path / f"{nom}.jpg", 90, 1_000_000, 70)
        assert (tmp_path / f"{nom}.jpg").stat().st_size <= 1_000_000
        assert qualite < 90
    assert qualite < 70 < exporter(Image.fromarray(maille.astype(np.uint8)), tmp_path / "m.jpg", 90, 1_000_000, 70)

    uni = Image.new("RGB", (1200, 1600), (240, 240, 240))
    assert exporter(uni, tmp_path / "uni.jpg", 90, 1_000_000, 70) == 90


def test_boite_masque():
    m = np.zeros((50, 40), np.float32)
    m[10:20, 5:15] = 1.0
    assert boite_masque(m) == (5.0, 10.0, 15.0, 20.0)
    assert boite_masque(np.zeros((5, 5))) is None
    assert boite_masque(None) is None


class SeuilDetoureur:
    """Masque = tout ce qui s'écarte nettement du fond gris clair, sans modèle."""

    def masque(self, img):
        a = np.asarray(img, np.float32)
        return (np.linalg.norm(a - a[5, 5], axis=-1) > 40).astype(np.float32)


def test_dossier_complet_avec_photo_a_ne_pas_detourer(tmp_path):
    from resell_studio.reglages import Reglages
    from resell_studio.traitement.lot import DEMANDE, traiter_lot

    entree = tmp_path / "entree"
    entree.mkdir()
    for nom in ("a_face.jpg", "b_etiquette.jpg"):
        a = np.full((2000, 1500, 3), 236, np.uint8)
        a[500:1500, 450:1050] = (40, 60, 130)
        Image.fromarray(a).save(entree / nom, quality=95)

    rapport = traiter_lot(entree, tmp_path / "sortie", Reglages(), SeuilDetoureur(), ["B_*"], suffixe="")

    assert not rapport.echecs and len(rapport.resultats) == 2
    face = Image.open(tmp_path / "sortie" / "a_face.jpg")
    etiquette = Image.open(tmp_path / "sortie" / "b_etiquette.jpg")
    assert face.size == etiquette.size == (1200, 1600)
    assert np.asarray(face)[20, 20].min() >= 253  # détourée sur blanc
    assert np.asarray(etiquette)[20, 20].max() < 250  # fond d'origine gardé
    assert rapport.resultats[1].methode == DEMANDE
    for f in (tmp_path / "sortie").iterdir():
        assert f.stat().st_size <= 1_000_000


def test_fond_eclairci_uni_cadre_a_l_echelle_de_la_serie():
    # Chemise blanche au fond éclairci (déjà blanc) : même échelle que l'article détouré.
    a = np.full((2000, 1500, 3), 255, np.uint8)
    a[200:1800, 400:1100] = 246
    eclairci = ACadrer(Image.fromarray(a), (400.0, 200.0, 1100.0, 1800.0), fond=BLANC)
    sorties = cadrer_serie([detoure((400, 200, 1100, 1800)), eclairci], R)
    b0, b1 = boite_sombre(sorties[0].image), boite_sombre(sorties[1].image, seuil=250)
    assert np.abs(np.subtract(b0, b1)).max() <= 3

    a[:, :60] = 200  # pourtour non uni : pas de prolongement, recadrage simple
    gris = ACadrer(Image.fromarray(a), (400.0, 200.0, 1100.0, 1800.0), fond=BLANC)
    assert not gris.a_l_echelle(R)


def test_accentuation_sans_liseré_sur_contour_tres_contraste():
    a = np.full((100, 100, 3), 255, np.uint8)
    a[:, 50:] = (20, 30, 60)  # vêtement sombre sur fond blanc
    net = np.asarray(accentuer(Image.fromarray(a), ReglagesCadrage(nettete=1.0))).astype(int)
    assert np.abs(net - a.astype(int)).max() <= 16
