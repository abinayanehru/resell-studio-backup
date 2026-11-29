import hashlib
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from resell_studio import config as module_config
from resell_studio.config import CONFIG_PAR_DEFAUT, ErreurConfig, dossier_reglages, lire_config, reglages_depuis, trouver_config
from resell_studio.traitement.lot import resume, series, traiter_lot
from resell_studio.traitement.lumiere import ajuster_rendu
from resell_studio.reglages import Reglages, ReglagesLumiere
from resell_studio.commande import main


class SeuilDetoureur:
    """Masque = tout ce qui s'écarte nettement du fond (coin haut gauche), sans modèle."""

    def masque(self, img):
        a = np.asarray(img, np.float32)
        return (np.linalg.norm(a - a[5, 5], axis=-1) > 40).astype(np.float32)


def photo(chemin, vetement=(40, 60, 130), fond=236):
    a = np.full((800, 600, 3), fond, np.uint8)
    a[200:600, 180:420] = vetement
    chemin.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(a).save(chemin, quality=95)


def empreintes(dossier):
    return {p: (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns) for p in dossier.rglob("*") if p.is_file()}


# --- config.yaml -------------------------------------------------------------


def ecrire(tmp_path, texte):
    chemin = tmp_path / "config.yaml"
    chemin.write_text(texte, encoding="utf-8")
    return lire_config(chemin)


def test_config_livree_valide_pour_chaque_prereglage():
    config = lire_config(CONFIG_PAR_DEFAUT)
    assert {"vetement_cintre", "a_plat", "chaussures"} <= set(config["prereglages"])
    for nom in config["prereglages"]:
        assert reglages_depuis(config, nom)[0] == nom
    nom, r = reglages_depuis(config)
    assert nom == "vetement_cintre" and r.cadrage.format == "3:4" and r.detourage.ombre
    assert not reglages_depuis(config, "a_plat")[1].detourage.ombre


def test_config_personnelle_creee_au_premier_lancement(tmp_path, monkeypatch, config_perso):
    # Un config.yaml du dossier courant n'est plus lu (seulement avec --config).
    monkeypatch.chdir(tmp_path)
    (tmp_path / "config.yaml").write_text("prereglages: {p: {fond: violet}}", encoding="utf-8")

    assert trouver_config() == config_perso
    assert config_perso.read_bytes() == CONFIG_PAR_DEFAUT.read_bytes()
    assert trouver_config(tmp_path / "config.yaml") == tmp_path / "config.yaml"

    # Ensuite, le fichier de l'utilisateur est gardé tel quel.
    config_perso.write_text("prereglages: {mien: {}}", encoding="utf-8")
    assert trouver_config() == config_perso
    assert list(lire_config(config_perso)["prereglages"]) == ["mien"]
    assert sorted(p.name for p in config_perso.parent.iterdir()) == ["config.yaml"]


def test_ancienne_config_du_projet_reprise(tmp_path, monkeypatch, config_perso):
    ancienne = tmp_path / "projet" / "config.yaml"
    ancienne.parent.mkdir()
    ancienne.write_text("prereglages: {a_moi: {fond: beige}}", encoding="utf-8")
    monkeypatch.setattr(module_config, "ANCIENNE_CONFIG", ancienne)

    assert trouver_config() == config_perso
    assert config_perso.read_text(encoding="utf-8") == ancienne.read_text(encoding="utf-8")
    assert ancienne.exists()  # l'original n'est pas déplacé


def test_dossier_personnel_impossible_a_creer(tmp_path, monkeypatch):
    (tmp_path / "fichier").write_text("", encoding="utf-8")
    monkeypatch.setattr(module_config, "dossier_reglages", lambda: tmp_path / "fichier" / "reglages")
    assert trouver_config() == CONFIG_PAR_DEFAUT  # lu sans être copié


@pytest.mark.parametrize("systeme, variables, attendu", [
    ("darwin", {}, Path.home() / "Library" / "Application Support" / "Resell Studio"),
    ("win32", {"APPDATA": "/appdata"}, Path("/appdata") / "Resell Studio"),
    ("linux", {"XDG_CONFIG_HOME": "/xdg"}, Path("/xdg") / "resell-studio"),
    ("linux", {"XDG_CONFIG_HOME": ""}, Path.home() / ".config" / "resell-studio"),
])
def test_dossier_reglages_selon_le_systeme(monkeypatch, systeme, variables, attendu):
    monkeypatch.setattr(sys, "platform", systeme)
    for nom, valeur in variables.items():
        monkeypatch.setenv(nom, valeur)
    assert dossier_reglages() == attendu  # la fonction d'origine, pas celle des tests


def test_prereglage_complete_les_reglages_communs(tmp_path):
    config = ecrire(tmp_path, """
commun: {fond: gris_clair, marge: 0.1, luminosite: 0.2}
prereglages:
  chaussures: {format: "1:1", marge: 0.05, nettete: 0.8}
""")
    nom, r = reglages_depuis(config)
    assert nom == "chaussures"
    assert (r.detourage.fond, r.cadrage.format, r.cadrage.marge, r.cadrage.nettete) == ("gris_clair", "1:1", 0.05, 0.8)
    assert r.lumiere.luminosite == 0.2
    assert r.detourage.modele == Reglages().detourage.modele  # le reste garde ses valeurs par défaut


@pytest.mark.parametrize(
    "texte, message",
    [
        ("prereglages: {p: {couleur: rouge}}", "inconnu"),
        ("prereglages: {p: {format: 3:4}}", "guillemets"),
        ("prereglages: {p: {fond: violet}}", "violet"),
        ("prereglages: {p: {marge: 2}}", "entre"),
        ("prereglages: {p: {ombre: peut-être}}", "true ou false"),
        ("commun: {fond: blanc}", "prereglages"),
    ],
)
def test_config_erreurs_expliquees(tmp_path, texte, message):
    with pytest.raises(ErreurConfig, match=message):
        reglages_depuis(ecrire(tmp_path, texte))


def test_prereglage_inconnu(tmp_path):
    with pytest.raises(ErreurConfig, match="a_plat"):
        reglages_depuis(ecrire(tmp_path, "prereglages: {a_plat: {}}"), "chaussure")


# --- luminosité --------------------------------------------------------------


def test_luminosite_eclaircit_sans_bruler_ni_changer_la_teinte():
    a = np.zeros((10, 30, 3), np.uint8)
    a[:, :10] = (120, 80, 60)
    a[:, 10:20] = (250, 250, 250)
    a[:, 20:] = (246, 230, 200)
    img = Image.fromarray(a)
    plus = np.asarray(ajuster_rendu(img, ReglagesLumiere(luminosite=0.5))).astype(int)
    moins = np.asarray(ajuster_rendu(img, ReglagesLumiere(luminosite=-0.5))).astype(int)

    assert plus[0, 0].sum() > a[0, 0].astype(int).sum() + 40 and moins[0, 0].sum() < a[0, 0].sum() - 40
    assert plus[0, 0, 0] > plus[0, 0, 1] > plus[0, 0, 2]  # toujours un brun
    assert plus[0, 15].max() <= 255 and plus[0, 25, 2] < plus[0, 25, 0]  # crème pas brûlé en blanc
    assert ajuster_rendu(img, ReglagesLumiere()) is img


# --- traitement par lot --------------------------------------------------------


def test_noms_sous_dossiers_et_originaux_intacts(tmp_path):
    entree = tmp_path / "photos_brutes"
    photo(entree / "IMG_1.jpg")
    photo(entree / "robe" / "face.jpg")
    photo(entree / "robe" / "face.png")  # même nom, autre format
    (entree / "notes.txt").write_text("pas une photo")
    avant = empreintes(entree)

    rapport = traiter_lot(entree, tmp_path / "pretes", Reglages(), SeuilDetoureur())

    assert empreintes(entree) == avant
    sorties = sorted(p.relative_to(tmp_path / "pretes").as_posix() for p in (tmp_path / "pretes").rglob("*.jpg"))
    assert sorties == ["IMG_1-vinted.jpg", "robe/face-vinted.jpg", "robe/face_png-vinted.jpg"]
    assert len(rapport.resultats) == 3 and not rapport.echecs


def test_sortie_dans_le_dossier_d_origine_puis_relance(tmp_path):
    entree = tmp_path / "photos"
    photo(entree / "a.jpg")
    avant = empreintes(entree)

    traiter_lot(entree, entree, Reglages(), SeuilDetoureur())
    assert (entree / "a-vinted.jpg").exists()
    assert {p: v for p, v in empreintes(entree).items() if p in avant} == avant

    # Relancer ne retraite pas les fichiers -vinted (pas de a-vinted-vinted.jpg).
    rapport = traiter_lot(entree, entree, Reglages(), SeuilDetoureur())
    assert [r.source.name for r in rapport.resultats] == ["a.jpg"]
    assert not (entree / "a-vinted-vinted.jpg").exists()


def test_dossier_de_sortie_range_dans_l_entree_est_ignore(tmp_path):
    entree = tmp_path / "brutes"
    photo(entree / "a.jpg")
    photo(entree / "pretes" / "vieux.jpg")
    assert [rel.as_posix() for rel, _ in series(entree, entree / "pretes")] == ["."]


def test_resume_signale_les_abandons_et_les_echecs(tmp_path):
    entree = tmp_path / "brutes"
    photo(entree / "1_pull.jpg")
    photo(entree / "2_chemise_blanche.jpg", vetement=(250, 250, 248))  # blanc sur blanc
    photo(entree / "3_etiquette.jpg")
    (entree / "4_abime.jpg").write_bytes(b"pas un jpeg")

    rapport = traiter_lot(entree, tmp_path / "pretes", Reglages(), SeuilDetoureur(), ["3_*"])
    texte = resume(rapport, tmp_path / "pretes", 75)

    assert "3 photo(s) prête(s)" in texte and "1 min 15 s" in texte
    assert "1 détourée" in texte
    assert "Détourage abandonné pour 1 photo(s)" in texte and "2_chemise_blanche.jpg" in texte
    assert "sans détourage à ta demande : 3_etiquette.jpg" in texte
    assert "1 photo(s) non traitée(s)" in texte and "4_abime.jpg" in texte


# --- commande python -m resell_studio --------------------------------------------------


def test_commande_complete(tmp_path, capsys, monkeypatch, config_perso):
    monkeypatch.chdir(tmp_path)
    photo(tmp_path / "photos_brutes" / "a.jpg")
    config_perso.write_text(
        'prereglage: cintre\nprereglages:\n  cintre: {}\n  plat: {format: "1:1", ombre: false}\n', encoding="utf-8"
    )

    code = main(["photos_brutes/", "--sortie", "pretes/", "--prereglage", "plat", "--planche"], SeuilDetoureur())

    sortie = capsys.readouterr().out
    assert code == 0
    assert "Préréglage « plat »" in sortie and "1:1" in sortie and "ombre non" in sortie
    assert Image.open(tmp_path / "pretes" / "a-vinted.jpg").size == (1600, 1600)
    assert (tmp_path / "pretes" / "_planche_controle.jpg").exists()


def test_commande_erreurs(tmp_path, capsys, monkeypatch, config_perso):
    monkeypatch.chdir(tmp_path)
    config_perso.write_text("prereglages: {p: {fond: violet}}", encoding="utf-8")
    assert main(["x/"], SeuilDetoureur()) == 2
    assert "violet" in capsys.readouterr().err

    config_perso.write_text("prereglages: {p: {}}", encoding="utf-8")
    assert main(["introuvable/"], SeuilDetoureur()) == 2
    assert "introuvable" in capsys.readouterr().err


def test_contraste_courbe_en_s_sans_toucher_blanc_ni_noir():
    a = np.zeros((4, 4, 3), np.uint8)
    a[0], a[1], a[2], a[3] = 255, 0, 80, (180, 120, 90)
    img = Image.fromarray(a)
    plus = np.asarray(ajuster_rendu(img, ReglagesLumiere(contraste=0.6))).astype(int)
    moins = np.asarray(ajuster_rendu(img, ReglagesLumiere(contraste=-0.6))).astype(int)

    assert plus[0, 0].min() == 255 and plus[1, 0].max() == 0  # blanc et noir fixes
    assert plus[2, 0, 0] < 80 < moins[2, 0, 0]  # ombres plus sombres / plus claires
    brun = plus[3, 0]
    assert brun[0] > brun[1] > brun[2]  # teinte gardée


def test_surcharges_de_l_interface_verifiees(tmp_path):
    config = ecrire(tmp_path, "prereglages: {p: {marge: 0.1}}")
    _, r = reglages_depuis(config, "p", {"marge": 0.2, "contraste": 0.3})
    assert r.cadrage.marge == 0.2 and r.lumiere.contraste == 0.3
    with pytest.raises(ErreurConfig, match="entre"):
        reglages_depuis(config, "p", {"contraste": 5})


def test_vitesse_de_detourage(tmp_path):
    assert reglages_depuis(lire_config(CONFIG_PAR_DEFAUT))[1].detourage.modele == "birefnet-general"
    config = ecrire(tmp_path, "detourage: rapide\nprereglages: {p: {}}")
    assert reglages_depuis(config)[1].detourage.modele == "isnet-general-use"
    with pytest.raises(ErreurConfig, match="turbo"):
        ecrire(tmp_path, "detourage: turbo\nprereglages: {p: {}}")


def test_suffixe_reglable(tmp_path, capsys, monkeypatch, config_perso):
    monkeypatch.chdir(tmp_path)
    photo(tmp_path / "brutes" / "a.jpg")
    config_perso.write_text("suffixe: -leboncoin\nprereglages: {p: {}}", encoding="utf-8")
    assert main(["brutes", "--sortie", "pretes"], SeuilDetoureur()) == 0
    assert (tmp_path / "pretes" / "a-leboncoin.jpg").exists()

    for mauvais in ['""', "../x", "-é"]:
        config_perso.write_text(f"suffixe: {mauvais}\nprereglages: {{p: {{}}}}", encoding="utf-8")
        assert main(["brutes"], SeuilDetoureur()) == 2
        assert "suffixe" in capsys.readouterr().err
