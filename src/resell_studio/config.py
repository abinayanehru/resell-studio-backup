"""Lecture de config.yaml : réglages communs et préréglages nommés (vetement_cintre, a_plat…).

Le config.yaml de l'utilisateur est rangé hors du dossier du projet (dossier_reglages) :
remplacer ce dossier ou faire git pull ne le touche pas.
"""

import dataclasses
import os
import re
import shutil
import sys
from pathlib import Path

import yaml

from .reglages import FONDS, FORMATS, MODELES, SUFFIXE, Reglages
from .textes import LANGUES, Texte

# Modèle livré avec l'outil, copié au premier lancement.
CONFIG_PAR_DEFAUT = Path(__file__).with_name("config_modele.yaml")
# Emplacement des versions 1.0.x (racine du projet) : repris au premier lancement s'il existe.
ANCIENNE_CONFIG = Path(__file__).resolve().parents[2] / "config.yaml"


class ErreurConfig(Exception):
    pass


def _choix(possibles):
    def verifier(cle, v):
        if v not in possibles:
            raise ErreurConfig(Texte("choix_inconnu", cle=cle, valeur=v, possibles=", ".join(possibles)))
        return v

    return verifier


def _nombre(mini, maxi):
    def verifier(cle, v):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not mini <= v <= maxi:
            raise ErreurConfig(Texte("pas_un_nombre", cle=cle, valeur=v, mini=mini, maxi=maxi))
        return float(v)

    return verifier


def _oui_non(cle, v):
    if not isinstance(v, bool):
        raise ErreurConfig(Texte("pas_oui_non", cle=cle, valeur=v))
    return v


def _format(cle, v):
    if isinstance(v, int):
        # YAML lit 3:4 sans guillemets comme un nombre en base 60 (3×60+4 = 184).
        raise ErreurConfig(Texte("format_guillemets", cle=cle))
    return _choix(list(FORMATS))(cle, v)


# Réglage du fichier → (partie de Reglages, champ, vérification).
CLES = {
    "fond": ("detourage", "fond", _choix(list(FONDS))),
    "ombre": ("detourage", "ombre", _oui_non),
    "format": ("cadrage", "format", _format),
    "marge": ("cadrage", "marge", _nombre(0.0, 0.3)),
    "echelle": ("cadrage", "echelle", _choix(["serie", "photo"])),
    "nettete": ("cadrage", "nettete", _nombre(0.0, 1.0)),
    "luminosite": ("lumiere", "luminosite", _nombre(-1.0, 1.0)),
    "contraste": ("lumiere", "contraste", _nombre(-1.0, 1.0)),
}


def dossier_reglages() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Resell Studio"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Resell Studio"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "resell-studio"


def config_personnelle() -> Path:
    """config.yaml de l'utilisateur, créé s'il n'existe pas : copie de l'ancien config.yaml du
    dossier du projet (versions 1.0.x), sinon du modèle."""
    chemin = dossier_reglages() / "config.yaml"
    if chemin.is_file():
        return chemin
    source = ANCIENNE_CONFIG if ANCIENNE_CONFIG.is_file() else CONFIG_PAR_DEFAUT
    try:
        chemin.parent.mkdir(parents=True, exist_ok=True)
        provisoire = chemin.with_suffix(".yaml.tmp")
        shutil.copyfile(source, provisoire)
        provisoire.replace(chemin)  # jamais de fichier à moitié copié
    except OSError:
        return source  # dossier personnel impossible à créer : on lit la source sans la copier
    return chemin


def trouver_config(chemin: Path | None = None) -> Path:
    """Fichier donné par --config, sinon le config.yaml personnel."""
    if chemin is not None:
        if not chemin.is_file():
            raise ErreurConfig(Texte("config_introuvable", chemin=chemin))
        return chemin
    return config_personnelle()


def lire_config(chemin: Path) -> dict:
    try:
        contenu = yaml.safe_load(chemin.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as erreur:
        raise ErreurConfig(Texte("config_illisible", chemin=chemin, detail=erreur)) from erreur
    if not isinstance(contenu, dict) or not isinstance(contenu.get("prereglages"), dict) or not contenu["prereglages"]:
        raise ErreurConfig(Texte("config_sans_prereglages", chemin=chemin))
    _choix(list(MODELES))("detourage", contenu.get("detourage", "precis"))
    _choix(list(LANGUES))("langue", contenu.get("langue", "fr"))
    suffixe = contenu.get("suffixe", SUFFIXE)
    if not isinstance(suffixe, str) or not re.fullmatch(r"[-_A-Za-z0-9]{1,30}", suffixe):
        raise ErreurConfig(Texte("suffixe_invalide", valeur=suffixe))
    return contenu


def valeurs_prereglage(config: dict, nom: str) -> dict:
    """Valeurs du fichier pour ce préréglage (commun + préréglage), vérifiées."""
    if nom not in config["prereglages"]:
        raise ErreurConfig(Texte("prereglage_inconnu", nom=nom, possibles=", ".join(config["prereglages"])))
    return _verifier({}, [("commun", config.get("commun")), (nom, config["prereglages"][nom])])


def valeurs_completes(config: dict, nom: str) -> dict:
    """Toutes les clés de CLES pour ce préréglage, les absentes prenant la valeur par défaut de l'outil."""
    defaut = Reglages()
    valeurs = {cle: getattr(getattr(defaut, partie), champ) for cle, (partie, champ, _) in CLES.items()}
    return valeurs | valeurs_prereglage(config, nom)


def _verifier(valeurs: dict, sections) -> dict:
    for section, contenu in sections:
        if contenu is not None and not isinstance(contenu, dict):
            raise ErreurConfig(Texte("section_invalide", section=section))
        for cle, v in (contenu or {}).items():
            if cle not in CLES:
                raise ErreurConfig(Texte("reglage_inconnu", section=section, cle=cle, possibles=", ".join(CLES)))
            valeurs[cle] = CLES[cle][2](f"{section}.{cle}", v)
    return valeurs


def langue_de(config: dict) -> str:
    return config.get("langue", "fr")


def suffixe_de(config: dict) -> str:
    """Ajouté au nom des photos prêtes (IMG_1234 → IMG_1234-vinted.jpg)."""
    return config.get("suffixe", SUFFIXE)


def prereglage_par_defaut(config: dict) -> str:
    return config.get("prereglage") or next(iter(config["prereglages"]))


def reglages_depuis(config: dict, nom: str | None = None, surcharges: dict | None = None) -> tuple[str, Reglages]:
    """Réglages = valeurs par défaut de l'outil, puis section « commun », puis le préréglage,
    puis les surcharges éventuelles (curseurs de l'interface)."""
    nom = nom or prereglage_par_defaut(config)
    valeurs = _verifier(valeurs_prereglage(config, nom), [("réglage", surcharges)])

    # La vitesse de détourage vaut pour tout le fichier (les masques ne se mélangent pas).
    modele = MODELES[config.get("detourage", "precis")]
    reglages = dataclasses.replace(Reglages(), detourage=dataclasses.replace(Reglages().detourage, modele=modele))
    parties = {}
    for cle, v in valeurs.items():
        partie, champ, _ = CLES[cle]
        parties.setdefault(partie, {})[champ] = v
    for partie, champs in parties.items():
        reglages = dataclasses.replace(reglages, **{partie: dataclasses.replace(getattr(reglages, partie), **champs)})
    return nom, reglages
