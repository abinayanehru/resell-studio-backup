"""Crée « Resell Studio.app » dans le dossier du projet (appelé par installer.command).

L'application est un petit paquet macOS : un script qui lance la fenêtre avec le Python du
dossier .venv voisin, l'icône et la fiche d'identité (Info.plist). Elle est créée sur la
machine plutôt que fournie dans le dépôt : macOS l'ouvre alors sans avertissement, et elle
se retrouve toujours à côté de son .venv.

Usage : python -m resell_studio.interface.application [dossier_du_projet]
"""

import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

from .. import __version__
from .fenetre import ICONE, NOM

DOSSIER_PROJET = Path(__file__).resolve().parents[3]
EXECUTABLE = "resell-studio"
JOURNAL = f"$HOME/Library/Logs/{NOM}.log"

LANCEUR = f"""#!/bin/bash
# Lance {NOM} dans sa fenêtre. Créé par installer.command : ne pas modifier à la main.
# Les messages d'erreur éventuels vont dans ~/Library/Logs/{NOM}.log
PROJET="$(cd "$(dirname "$0")/../../.." && pwd)"
cd "$PROJET" || exit 1
if [ ! -x .venv/bin/python ]; then
  osascript -e 'display alert "{NOM}" message "Installation incomplète : double-clique sur installer.command dans le dossier du projet."'
  exit 1
fi
mkdir -p "$HOME/Library/Logs"
# -P : Python ne cherche pas de modules dans le dossier du projet (un yaml.py qui y
# traînerait serait exécuté à la place de la vraie bibliothèque).
exec .venv/bin/python -P -m resell_studio.interface >> "{JOURNAL}" 2>&1
"""


def _icns(png: Path, destination: Path) -> bool:
    """Icône macOS (.icns) à partir du PNG, avec l'outil iconutil du système."""
    if not shutil.which("iconutil"):
        return False
    image = Image.open(png).convert("RGBA")
    with tempfile.TemporaryDirectory() as dossier:
        jeu = Path(dossier) / "icone.iconset"
        jeu.mkdir()
        for cote in (16, 32, 128, 256, 512):
            image.resize((cote, cote), Image.Resampling.LANCZOS).save(jeu / f"icon_{cote}x{cote}.png")
            image.resize((2 * cote, 2 * cote), Image.Resampling.LANCZOS).save(jeu / f"icon_{cote}x{cote}@2x.png")
        resultat = subprocess.run(["iconutil", "-c", "icns", str(jeu), "-o", str(destination)], capture_output=True)
    return resultat.returncode == 0


def creer(dossier: Path = DOSSIER_PROJET) -> Path:
    """(Re)crée l'application dans dossier et renvoie son chemin."""
    application = dossier / f"{NOM}.app"
    if application.exists():
        shutil.rmtree(application)
    contenu = application / "Contents"
    (contenu / "MacOS").mkdir(parents=True)
    (contenu / "Resources").mkdir()

    lanceur = contenu / "MacOS" / EXECUTABLE
    lanceur.write_text(LANCEUR, encoding="utf-8")
    lanceur.chmod(0o755)
    avec_icone = _icns(ICONE, contenu / "Resources" / "icone.icns")

    infos = {
        "CFBundleName": NOM,
        "CFBundleDisplayName": NOM,
        "CFBundleIdentifier": "io.github.itsroffa.resell-studio",
        "CFBundleExecutable": EXECUTABLE,
        "CFBundlePackageType": "APPL",
        "CFBundleVersion": __version__,
        "CFBundleShortVersionString": __version__,
        "LSMinimumSystemVersion": "11.0",
        "NSHighResolutionCapable": True,
    }
    if avec_icone:
        infos["CFBundleIconFile"] = "icone"
    with open(contenu / "Info.plist", "wb") as fichier:
        plistlib.dump(infos, fichier)
    application.touch()  # le Finder relit l'icône
    return application


if __name__ == "__main__":
    print(creer(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DOSSIER_PROJET))
