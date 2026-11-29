"""Traite un dossier de photos brutes, prêtes ensuite pour les annonces en ligne.

Usage : python -m resell_studio photos_brutes/ --sortie pretes/ [--prereglage chaussures]
        [--config config.yaml] [--ne-pas-detourer 'etiquette*' ...] [--planche] [--langue en]
        En anglais : --output, --preset, --no-cutout, --contact-sheet, --language.

Chaque sous-dossier est une série (un article) ; les photos sortent sous le nom
d'origine suivi de -vinted (le suffixe se règle dans config.yaml). Les photos d'origine ne sont jamais modifiées. Les messages
sont en français, ou en anglais (`langue: en` dans config.yaml, ou --langue en). Sans --config, le
config.yaml lu est celui de l'utilisateur, hors du dossier du projet (config.dossier_reglages).
"""

import argparse
import sys
import time
from pathlib import Path

from .config import ErreurConfig, dossier_reglages, langue_de, lire_config, reglages_depuis, suffixe_de, trouver_config
from .traitement.detourage import Detoureur
from .traitement.fichiers import exporter
from .traitement.lot import PLANCHE, lignes_planche, resume, traiter_lot
from .traitement.planche import planche
from .reglages import FORMATS, MODELES, Reglages
from .textes import LANGUES, MOTS, Mot, Texte, message_de, traduire

VITESSES = {modele: vitesse for vitesse, modele in MODELES.items()}


def _mot(valeur: str):
    return Mot(valeur) if valeur in MOTS else valeur


def _description(nom: str, chemin: Path, r: Reglages) -> Texte:
    largeur, hauteur = FORMATS[r.cadrage.format]
    return Texte(
        "description_reglages",
        nom=nom,
        chemin=chemin,
        fond=_mot(r.detourage.fond),
        format=r.cadrage.format,
        largeur=largeur,
        hauteur=hauteur,
        marge=f"{r.cadrage.marge:.0%}",
        ombre=Mot("oui" if r.detourage.ombre else "non"),
        nettete=f"{r.cadrage.nettete:g}",
        luminosite=f"{r.lumiere.luminosite:+g}",
        contraste=f"{r.lumiere.contraste:+g}",
        vitesse=_mot(VITESSES.get(r.detourage.modele, r.detourage.modele)),
    )


def _langue(argv: list[str] | None) -> str:
    """Langue des messages : --langue, sinon celle de config.yaml, sinon le français.

    Lue avant le reste, pour que l'aide (--help) soit elle aussi dans la bonne langue.
    """
    avant = argparse.ArgumentParser(add_help=False)
    avant.add_argument("--langue", "--language", dest="langue")
    avant.add_argument("--config", type=Path)
    connus, _ = avant.parse_known_args(argv)
    if connus.langue in LANGUES:
        return connus.langue
    try:
        return langue_de(lire_config(trouver_config(connus.config)))
    except ErreurConfig:
        return "fr"


def main(argv: list[str] | None = None, detoureur=None) -> int:
    langue = _langue(argv)

    def t(cle: str, **params) -> str:
        return traduire(Texte(cle, **params), langue)

    # Chaque option a son nom français et son équivalent anglais ; l'aide montre d'abord
    # celui de la langue choisie.
    def option(fr: str, en: str) -> list[str]:
        return [fr, en] if langue == "fr" else [en, fr]

    en_anglais = langue == "en"
    parser = argparse.ArgumentParser(prog="resell-studio", description=t("aide_description"))
    parser.add_argument("entree", type=Path, metavar="FOLDER" if en_anglais else "DOSSIER", help=t("aide_entree"))
    dossier = "FOLDER" if en_anglais else "DOSSIER"
    parser.add_argument(
        *option("--sortie", "--output"), dest="sortie", type=Path, default=Path("pretes"), metavar=dossier, help=t("aide_sortie"),
    )
    parser.add_argument(
        *option("--prereglage", "--preset"), dest="prereglage", metavar="NAME" if en_anglais else "NOM", help=t("aide_prereglage"),
    )
    parser.add_argument("--config", type=Path, metavar="FILE" if en_anglais else "FICHIER", help=t("aide_config", chemin=dossier_reglages() / "config.yaml"))
    parser.add_argument(
        *option("--ne-pas-detourer", "--no-cutout"), dest="ne_pas_detourer", nargs="+", action="extend", default=[],
        metavar="PATTERN" if en_anglais else "MOTIF", help=t("aide_ne_pas_detourer"),
    )
    parser.add_argument(*option("--planche", "--contact-sheet"), dest="planche", action="store_true", help=t("aide_planche", fichier=PLANCHE))
    parser.add_argument(*option("--langue", "--language"), dest="langue", choices=LANGUES, help=t("aide_langue"))
    args = parser.parse_args(argv)

    chemin_config = args.config
    try:
        chemin_config = trouver_config(args.config)
        config = lire_config(chemin_config)
        nom, reglages = reglages_depuis(config, args.prereglage)
    except ErreurConfig as erreur:
        print(t("erreur_reglages", chemin=chemin_config, erreur=traduire(message_de(erreur), langue)), file=sys.stderr)
        return 2
    if not args.entree.is_dir():
        print(t("dossier_introuvable", dossier=args.entree), file=sys.stderr)
        return 2

    print(traduire(_description(nom, chemin_config, reglages), langue))
    debut = time.monotonic()
    rapport = traiter_lot(
        args.entree,
        args.sortie,
        reglages,
        detoureur or Detoureur(reglages.detourage.modele),
        args.ne_pas_detourer,
        suffixe=suffixe_de(config),
        vignettes=args.planche,
        barre=True,
    )
    if not rapport.resultats and not rapport.echecs:
        print(t("aucune_photo_dans", dossier=args.entree))
        return 1
    print(resume(rapport, args.sortie, time.monotonic() - debut, langue))
    if args.planche and rapport.resultats:
        entetes = [t("planche_avant"), t("planche_apres")]
        exporter(planche(entetes, lignes_planche(rapport, langue)), args.sortie / PLANCHE, reglages.export.qualite_jpeg)
        print(t("planche_controle", chemin=args.sortie / PLANCHE))
    return 1 if rapport.echecs else 0


def principal() -> None:
    """Point d'entrée de `python -m resell_studio` et de la commande `resell-studio`."""
    sys.exit(main())
