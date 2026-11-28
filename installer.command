#!/bin/bash
# Double-clic pour installer l'outil (une seule fois). Durée : quelques minutes.
cd "$(dirname "$0")" || exit 1

fin() {
  echo
  read -r -p "Appuie sur Entrée pour fermer cette fenêtre."
  exit "$1"
}

PYTHON=$(command -v python3.12)
if [ -z "$PYTHON" ]; then
  echo "Python 3.12 est introuvable."
  echo "Installe-le depuis https://www.python.org/downloads/ (version 3.12.x, « macOS 64-bit universal2 installer »),"
  echo "puis double-clique à nouveau sur installer.command."
  fin 1
fi

echo "1/3  Création de l'environnement Python (dossier .venv)…"
"$PYTHON" -m venv .venv || fin 1

echo "2/3  Installation des bibliothèques (quelques minutes)…"
.venv/bin/pip install --quiet --upgrade pip || fin 1
.venv/bin/pip install --quiet -e . || { echo "Échec de l'installation (connexion Internet ?)."; fin 1; }

echo "3/3  Vérification et création de l'application…"
# -P : ne pas chercher de modules dans le dossier du projet (voir application.py).
.venv/bin/python -P -c "import resell_studio, resell_studio.interface.fenetre, rembg, fastapi, webview" || fin 1
.venv/bin/python -P -m resell_studio.interface.application > /dev/null || fin 1

echo
echo "Installation terminée."
echo "Pour ouvrir l'outil : double-clic sur « Resell Studio.app » (tu peux la glisser dans le Dock)."
echo "La première photo détourée télécharge le modèle de détourage (environ 1 Go, une seule fois)."
fin 0
