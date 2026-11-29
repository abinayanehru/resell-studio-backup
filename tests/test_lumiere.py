import numpy as np
import pytest
from PIL import Image

from resell_studio.traitement.lumiere import (
    corriger_lumiere,
    lineaire_vers_srgb,
    mesurer,
    references_seance,
    srgb_vers_lineaire,
)
from resell_studio.reglages import ReglagesLumiere

from conftest import fabriquer_photo, zone_fond, zone_vetement

R = ReglagesLumiere()


def ecart_neutre(rgb):
    return float(rgb.max() - rgb.min())


def test_conversion_srgb_aller_retour():
    v = np.linspace(0, 1, 256, dtype=np.float32)
    assert np.allclose(lineaire_vers_srgb(srgb_vers_lineaire(v)), v, atol=1e-5)


@pytest.mark.parametrize(
    "dominante",
    [(1.12, 1.0, 0.80), (0.88, 1.0, 1.18), (1.0, 1.06, 0.95)],
    ids=["jaune", "bleue", "verte"],
)
def test_dominante_supprimee_sur_le_fond(dominante):
    avant = fabriquer_photo(dominante=dominante)
    assert ecart_neutre(zone_fond(avant)) > 8

    apres, diag = corriger_lumiere(avant, R)

    assert ecart_neutre(zone_fond(apres)) <= 2
    assert not diag.alertes


def test_couleur_du_vetement_retrouvee():
    reference = fabriquer_photo(couleur_vetement=(150, 40, 45))
    avant = fabriquer_photo(couleur_vetement=(150, 40, 45), dominante=(1.12, 1.0, 0.80), exposition=0.6)

    apres_ref, _ = corriger_lumiere(reference, R)
    apres, _ = corriger_lumiere(avant, R)

    # Après correction, la photo mal éclairée doit rejoindre la photo bien éclairée.
    assert np.abs(zone_vetement(apres) - zone_vetement(apres_ref)).max() <= 3


def test_sous_exposition_corrigee_au_niveau_cible():
    avant = fabriquer_photo(exposition=0.45)
    apres, diag = corriger_lumiere(avant, R)

    assert diag.ev > 0.5
    assert abs(zone_fond(apres).mean() - R.cible_fond) <= 2


def test_sur_exposition_ramene_le_fond_sans_ecretage():
    avant = fabriquer_photo(fond=(250, 250, 250), couleur_vetement=(200, 190, 180))
    apres, diag = corriger_lumiere(avant, R)

    assert diag.ev < 0
    assert (np.asarray(apres) == 255).mean() == 0


def test_ne_brule_pas_les_blancs():
    # Vêtement blanc très proche du fond : les deux doivent rester distincts et sous 255.
    avant = fabriquer_photo(couleur_vetement=(245, 245, 245), fond=(215, 215, 215), exposition=1.0)
    apres, _ = corriger_lumiere(avant, R)

    assert zone_vetement(apres).max() < 255
    assert zone_vetement(apres).mean() - zone_fond(apres).mean() >= 4


def test_ne_bouche_pas_les_noirs():
    # Vêtement noir avec un léger motif : le motif doit survivre à la correction.
    avant = fabriquer_photo(couleur_vetement=(22, 22, 24), fond=(252, 252, 252))
    a = np.asarray(avant).copy()
    a[300:320, 200:400] = (34, 34, 36)
    avant = Image.fromarray(a)

    apres, _ = corriger_lumiere(avant, R)
    b = np.asarray(apres, dtype=np.int16)

    assert b[300:320, 200:400].mean() - b[350:370, 200:400].mean() >= 8
    assert b[350:370, 200:400].min() > 5


def test_dominante_forte_plafonnee_et_signalee():
    avant = fabriquer_photo(dominante=(1.0, 1.0, 0.68))
    _, diag = corriger_lumiere(avant, R)

    assert max(diag.gains) <= R.gain_balance_max + 1e-6
    assert any("plafonnée" in a for a in diag.alertes)


def test_dominante_invraisemblable_correction_reduite():
    # Aucune lumière du jour ne donne ça : c'est plutôt un fond coloré, on ne force pas.
    avant = fabriquer_photo(dominante=(1.0, 1.0, 0.45))
    _, diag = corriger_lumiere(avant, R)

    assert diag.confiance < 0.5
    assert diag.alertes


def test_gros_plan_beige_laisse_tel_quel():
    # Gros plan sur un tissu beige : pas de fond, il ne doit surtout pas devenir gris.
    avant = fabriquer_photo(couleur_vetement=(215, 195, 165), fond=(215, 195, 165))
    apres, diag = corriger_lumiere(avant, R)

    assert np.abs(zone_vetement(apres) - zone_vetement(avant)).max() <= 1
    assert any("gros plan" in a for a in diag.alertes)


def test_blanc_pur_reste_blanc():
    # Photo correcte avec un vêtement blanc brûlé : il doit rester à 255, pas virer au gris.
    avant = fabriquer_photo(couleur_vetement=(255, 255, 255), fond=(236, 236, 236))
    apres, _ = corriger_lumiere(avant, R)

    assert zone_vetement(apres).min() >= 253


def test_photo_brulee_pas_assombrie():
    avant = fabriquer_photo(couleur_vetement=(255, 255, 255), fond=(250, 250, 250))
    apres, diag = corriger_lumiere(avant, R)

    assert diag.ev == 0.0
    assert zone_vetement(apres).min() >= 253


def test_vetement_colore_plein_cadre_peu_modifie():
    # Pas de fond visible : le vêtement ne doit pas être « neutralisé » vers le gris.
    avant = fabriquer_photo(couleur_vetement=(200, 60, 50), fond=(200, 60, 50))
    apres, _ = corriger_lumiere(avant, R)

    av, ap = zone_vetement(avant), zone_vetement(apres)
    teinte_avant = av / av.sum()
    teinte_apres = ap / ap.sum()
    assert np.abs(teinte_apres - teinte_avant).max() < 0.12


def test_seance_gros_plan_reprend_la_balance_de_la_photo_sur_cintre():
    lumiere_jaune = (1.12, 1.0, 0.80)
    cintre = fabriquer_photo(dominante=lumiere_jaune)
    gros_plan = fabriquer_photo(couleur_vetement=(215, 195, 165), fond=(215, 195, 165), dominante=lumiere_jaune)
    verite = fabriquer_photo(couleur_vetement=(215, 195, 165), fond=(215, 195, 165))

    refs = references_seance(["cintre", "gros_plan"], [mesurer(cintre, R), mesurer(gros_plan, R)], R)
    apres, diag = corriger_lumiere(gros_plan, R, refs[1])

    # Le beige retrouve sa vraie teinte : ni jaune comme à la prise de vue, ni gris.
    teinte = zone_vetement(apres) / zone_vetement(apres).sum()
    teinte_vraie = zone_vetement(verite) / zone_vetement(verite).sum()
    assert np.abs(teinte - teinte_vraie).max() < 0.01
    assert "cintre" in diag.resume()


def test_seance_blanc_sur_blanc_reconnu_comme_fond():
    lumiere_jaune = (1.10, 1.0, 0.82)
    pull = fabriquer_photo(dominante=lumiere_jaune)
    chemise = fabriquer_photo(couleur_vetement=(250, 250, 248), dominante=lumiere_jaune, exposition=0.8)

    refs = references_seance(["pull", "chemise"], [mesurer(pull, R), mesurer(chemise, R)], R)
    apres, _ = corriger_lumiere(chemise, R, refs[1])

    assert ecart_neutre(zone_vetement(apres)) <= 3
    assert ecart_neutre(zone_fond(apres)) <= 2


def test_seance_reference_precedente_puis_suivante():
    neutre = mesurer(fabriquer_photo(), R)
    gros_plan = mesurer(fabriquer_photo(couleur_vetement=(200, 60, 50), fond=(200, 60, 50)), R)

    refs = references_seance(["a", "b", "c", "d"], [gros_plan, neutre, gros_plan, neutre], R)

    assert [ref.nom for ref in refs] == ["b", "b", "b", "d"]


def test_blancs_brules_restent_neutres_malgre_la_balance():
    # Fond légèrement bleuté (mesurable) mais chemise brûlée à 255 : elle doit rester blanche.
    avant = fabriquer_photo(couleur_vetement=(255, 255, 255), fond=(200, 215, 232))
    apres, diag = corriger_lumiere(avant, R)

    assert diag.gains[2] < 0.95  # la balance a bien retiré du bleu
    assert ecart_neutre(zone_vetement(apres)) <= 1
    assert zone_vetement(apres).min() >= 253


def test_jaune_vif_sature_garde_sa_couleur():
    avant = fabriquer_photo(couleur_vetement=(255, 215, 0), dominante=(0.92, 1.0, 1.08))
    apres, _ = corriger_lumiere(avant, R)

    r, v, b = zone_vetement(apres)
    assert r > 240 and b < 40


def test_chemise_blanche_reste_plus_claire_que_le_fond():
    # Le vêtement blanc est plus clair que le fond : c'est le fond (pourtour) qui fixe
    # l'exposition, sinon la chemise serait ramenée au niveau du fond et paraîtrait grise.
    avant = fabriquer_photo(couleur_vetement=(250, 250, 248), fond=(225, 225, 225), exposition=0.8)
    apres, _ = corriger_lumiere(avant, R)

    assert abs(zone_fond(apres).mean() - R.cible_fond) <= 3
    assert zone_vetement(apres).mean() >= 248
