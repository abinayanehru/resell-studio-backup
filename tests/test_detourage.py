import cv2
import numpy as np
from PIL import Image

from resell_studio.traitement.detourage import composer, detourer, eclaircir_fond, nettoyer_masque
from resell_studio.reglages import FONDS, ReglagesDetourage

R = ReglagesDetourage(ombre=False)
H, W = 400, 300


class FauxDetoureur:
    """Renvoie un masque fixé à l'avance, sans modèle."""

    def __init__(self, alpha):
        self.alpha = alpha

    def masque(self, img):
        return self.alpha


def scene(couleur=(150, 30, 40), fond=(238, 238, 238), flou=1.5):
    """Vêtement rectangulaire à bords doux, mélangé au fond comme le ferait un appareil photo."""
    alpha = np.zeros((H, W), np.float32)
    alpha[100:300, 75:225] = 1.0
    alpha = cv2.GaussianBlur(alpha, (0, 0), flou)
    a = alpha[..., None]
    rgb = a * np.array(couleur, np.float32) + (1 - a) * np.array(fond, np.float32)
    return Image.fromarray(np.rint(rgb).astype(np.uint8)), alpha


def test_fond_remplace_par_la_couleur_choisie():
    img, alpha = scene()
    for nom, couleur in FONDS.items():
        sortie = np.asarray(composer(img, alpha, ReglagesDetourage(fond=nom, ombre=False)))
        assert np.abs(sortie[10, 10].astype(int) - couleur).max() <= 1


def test_pas_de_halo_clair_sur_fond_sombre():
    # Sur fond sombre, un liseré de l'ancien fond clair serait plus lumineux que le
    # vêtement ET que le nouveau fond : aucun pixel de bord ne doit l'être.
    img, alpha = scene(couleur=(150, 30, 40))
    sortie = np.asarray(composer(img, alpha, R, couleur=(40, 40, 50))).astype(int)

    bord = (alpha > 0.02) & (alpha < 0.98)
    plafond = max(np.array((150, 30, 40)).sum(), np.array((40, 40, 50)).sum())
    assert sortie[bord].sum(axis=1).max() <= plafond + 6


def test_interieur_du_vetement_intact():
    img, alpha = scene()
    sortie = np.asarray(composer(img, alpha, R)).astype(int)
    assert np.abs(sortie[200, 150] - np.asarray(img)[200, 150]).max() <= 1


def test_ombre_douce_sous_le_vetement():
    img, alpha = scene()
    sortie = np.asarray(composer(img, alpha, ReglagesDetourage(fond="blanc", ombre=True))).astype(int)

    juste_dessous = sortie[306, 150].mean()
    loin = sortie[390, 10].mean()
    assert loin >= 254
    assert 255 * (1 - 0.3) < juste_dessous < 250


def test_nettoyage_morceaux_et_trous():
    alpha = np.zeros((H, W), np.float32)
    alpha[100:300, 75:225] = 1.0
    alpha[20:24, 20:24] = 1.0  # poussière isolée
    alpha[150:152, 150:152] = 0.0  # petit trou parasite
    alpha[200:260, 100:200] = 0.0  # grand trou

    propre, part_trous = nettoyer_masque(alpha, R)

    assert propre[20:24, 20:24].max() == 0.0
    assert propre[150:152, 150:152].min() == 1.0
    assert propre[230, 150] == 0.0
    assert 0.15 < part_trous < 0.25


def test_masque_trop_petit_bascule_sur_eclaircissement():
    img, _ = scene(couleur=(30, 40, 90))
    minuscule = np.zeros((H, W), np.float32)
    minuscule[190:200, 140:150] = 1.0

    sortie, diag = detourer(img, FauxDetoureur(minuscule), R)

    assert diag.methode == "éclaircissement"
    assert any("trop petit" in a for a in diag.alertes)
    s = np.asarray(sortie).astype(int)
    assert s[10, 10].min() >= 254  # fond éclairci vers le blanc
    assert np.abs(s[200, 150] - (30, 40, 90)).max() <= 2  # vêtement intact


def test_blanc_sur_blanc_bascule_sur_eclaircissement():
    img, alpha = scene(couleur=(250, 250, 248))
    _, diag = detourer(img, FauxDetoureur(alpha), R)

    assert diag.methode == "éclaircissement"
    assert any("clair sur fond clair" in a for a in diag.alertes)


def test_bon_masque_detoure():
    img, alpha = scene()
    _, diag = detourer(img, FauxDetoureur(alpha), R)

    assert diag.methode == "détourage"
    assert not diag.alertes


def test_eclaircissement_vers_beige_garde_le_vetement():
    img, _ = scene(couleur=(30, 40, 90))
    sortie, eclairci = eclaircir_fond(img, ReglagesDetourage(fond="beige"))
    s = np.asarray(sortie).astype(int)

    assert eclairci

    assert np.abs(s[10, 10] - FONDS["beige"]).max() <= 2
    assert np.abs(s[200, 150] - (30, 40, 90)).max() <= 2


def test_pas_de_liseré_sombre_avec_masque_resserre():
    # Le resserrage d'1 px ne doit pas assombrir le bord du vêtement.
    img, alpha = scene(couleur=(150, 30, 40), flou=0.8)
    sortie = np.asarray(composer(img, alpha, ReglagesDetourage(fond="blanc", ombre=False, retrait_bord_px=1))).astype(int)

    ligne = sortie[200, 60:90]
    rouge = ligne[:, 0]
    assert rouge.min() >= 145  # ni plus sombre que le vêtement (150) ni liseré noir


def test_gros_plan_signale_par_l_etape1_non_detoure():
    img, alpha = scene()
    sortie, diag = detourer(img, FauxDetoureur(alpha), R, fond_visible=False)

    assert diag.methode == "gros plan"
    assert sortie is img


def test_vetement_qui_remplit_le_cadre_non_detoure():
    img, _ = scene()
    plein = np.ones((H, W), np.float32)
    plein[:5] = 0.0

    sortie, diag = detourer(img, FauxDetoureur(plein), R)

    assert diag.methode == "gros plan"
    assert sortie is img


def test_fond_vu_entre_cintre_et_epaules_n_est_pas_un_defaut():
    img, alpha = scene()
    alpha = alpha.copy()
    alpha[160:220, 110:190] = 0.0  # « trou » qui montre le fond
    rgb = np.asarray(img, np.float32).copy()
    rgb[160:220, 110:190] = 238
    _, part = nettoyer_masque(alpha, R, rgb)
    assert part == 0.0

    rgb[160:220, 110:190] = (150, 30, 40)  # même trou, mais rempli de vêtement : défaut
    _, part = nettoyer_masque(alpha, R, rgb)
    assert part > 0.1


def test_secours_refuse_si_le_pourtour_n_est_pas_un_fond_clair():
    img, _ = scene(couleur=(150, 30, 40), fond=(120, 90, 60))
    sortie, eclairci = eclaircir_fond(img, ReglagesDetourage())

    assert not eclairci
    assert sortie is img


def test_secours_garde_le_relief_d_un_vetement_blanc():
    # Chemise blanche avec des plis (240 à 252) sur fond 232 : après secours, les plis
    # doivent rester visibles au lieu d'être tous brûlés à 255. Le relief est forcément
    # tassé : le fond devenu blanc ne laisse que quelques niveaux au-dessus de lui.
    img, alpha = scene(couleur=(246, 246, 246), fond=(232, 232, 232))
    a = np.asarray(img).astype(np.int16).copy()
    a[100:300:8, 75:225] -= 6  # plis
    a[104:300:8, 75:225] += 6
    img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))

    sortie, eclairci = eclaircir_fond(img, ReglagesDetourage(), alpha)
    s = np.asarray(sortie).astype(int)

    assert eclairci
    assert s[10, 10].min() >= 254
    chemise = s[110:290, 90:210, 1]
    assert chemise.max() - chemise.min() >= 3
    assert (chemise == 255).mean() < 0.5


def test_secours_vers_beige_ne_teinte_pas_la_chemise_blanche():
    img, alpha = scene(couleur=(246, 246, 246), fond=(232, 232, 232))
    sortie, _ = eclaircir_fond(img, ReglagesDetourage(fond="beige"), alpha)
    s = np.asarray(sortie).astype(int)

    assert np.abs(s[200, 150] - 246).max() <= 2  # chemise intacte, pas beige
    assert np.abs(s[10, 10] - FONDS["beige"]).max() <= 3
