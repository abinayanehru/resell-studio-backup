"""Resell Studio dans sa propre fenêtre : python -m resell_studio.interface

L'interface habituelle, affichée dans une fenêtre native (WebKit, via pywebview) au lieu du
navigateur : pas de Terminal, pas d'onglet. Le serveur local tourne en arrière-plan et
s'arrête avec la fenêtre. Sur Mac, installer.command crée « Resell Studio.app » qui lance
ce module (voir application.py).
"""

import html
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

from ..config import ErreurConfig, langue_de, lire_config, trouver_config
from ..textes import Texte, message_de, traduire

# Le traitement d'image et le serveur (imports lents) sont chargés pendant l'animation
# d'ouverture, pas avant : la fenêtre apparaît aussitôt.

NOM = "Resell Studio"
ICONE = Path(__file__).with_name("icone.png")
INTRO = Path(__file__).with_name("intro.html")

# Textes des dialogues et menus natifs (clés de pywebview → clés du catalogue).
_TEXTES_NATIFS = {
    "global.quitConfirmation": "fenetre_quitter_confirmation",
    "global.quit": "fenetre_quitter",
    "global.cancel": "fenetre_annuler",
    "global.saveFile": "fenetre_enregistrer",
    "cocoa.menu.about": "fenetre_a_propos",
    "cocoa.menu.view": "fenetre_presentation",
    "cocoa.menu.edit": "fenetre_edition",
    "cocoa.menu.hide": "fenetre_masquer",
    "cocoa.menu.hideOthers": "fenetre_masquer_autres",
    "cocoa.menu.showAll": "fenetre_tout_afficher",
    "cocoa.menu.quit": "fenetre_quitter",
    "cocoa.menu.fullscreen": "fenetre_plein_ecran",
    "cocoa.menu.cut": "fenetre_couper",
    "cocoa.menu.copy": "fenetre_copier",
    "cocoa.menu.paste": "fenetre_coller",
    "cocoa.menu.selectAll": "fenetre_tout_selectionner",
}


def page_intro(langue: str) -> str:
    """Ouverture animée, dans la langue de l'interface (affichée pendant le démarrage du serveur)."""
    valeurs = {
        "LANGUE": langue,
        # L'accroche s'affiche en français puis en anglais, quelle que soit la langue choisie.
        **{f"MOT_{l.upper()}_{i}": traduire(Texte(f"intro_mot_{i}"), l) for l in ("fr", "en") for i in (1, 2, 3)},
        "PAR": traduire(Texte("intro_par"), langue),
        "OUVRIR_REGLAGES": traduire(Texte("ouvrir_reglages"), langue),
    }
    page = INTRO.read_text(encoding="utf-8")
    for cle, valeur in valeurs.items():
        page = page.replace("{{" + cle + "}}", html.escape(valeur))
    return page


def textes_natifs(langue: str) -> dict[str, str]:
    return {cle: traduire(Texte(texte), langue) for cle, texte in _TEXTES_NATIFS.items()}


class Pont:
    """Fonctions que la page appelle dans la fenêtre (window.pywebview.api.…).

    Dans un navigateur, la page télécharge le zip elle-même ; dans la fenêtre, on passe par
    une vraie boîte « Enregistrer sous… » du système.
    """

    def __init__(self, atelier=None, chemin_config: Path | None = None):
        self._atelier = atelier  # attaché quand le serveur a démarré
        self._fenetre = None  # attachée une fois la fenêtre créée
        # Connu avant le serveur : l'écran d'ouverture l'ouvre si les réglages sont invalides.
        self._chemin_config = chemin_config or (atelier.config_chemin if atelier else None)

    def ouvrir_reglages(self) -> dict:
        ouvrir_dans_editeur(self._chemin_config)
        return {"chemin": str(self._chemin_config)}

    def enregistrer_zip(self, parametres: dict) -> dict:
        from .serveur import NOM_ZIP, lire_parametres

        langue = parametres.get("langue", "fr")
        try:
            reglages = lire_parametres(self._atelier, parametres)
        except ErreurConfig as erreur:
            return {"erreur": traduire(message_de(erreur), langue)}
        if self._atelier.en_cours():
            return {"erreur": traduire(Texte("zip_en_cours"), langue)}
        import webview

        choix = self._fenetre.create_file_dialog(
            webview.FileDialog.SAVE, directory=str(Path.home() / "Downloads"), save_filename=NOM_ZIP
        )
        if not choix:
            return {"annule": True}
        chemin = Path(choix if isinstance(choix, str) else choix[0])
        chemin.write_bytes(self._atelier.zip(reglages))
        montrer_dans_le_finder(chemin)
        return {"chemin": str(chemin)}


def montrer_dans_le_finder(chemin: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["open", "-R", str(chemin)], check=False)


def ouvrir_dans_editeur(chemin: Path) -> None:
    """config.yaml dans l'éditeur de texte du système (TextEdit sur Mac, en texte brut)."""
    if sys.platform == "darwin":
        subprocess.run(["open", "-t", str(chemin)], check=False)
    elif sys.platform == "win32":
        subprocess.Popen(["notepad.exe", str(chemin)])
    else:
        subprocess.run(["xdg-open", str(chemin)], check=False)


def _nommer_application() -> None:
    """Nom affiché dans la barre des menus (sinon « Python »). Avant de créer l'application."""
    try:
        from Foundation import NSBundle

        NSBundle.mainBundle().infoDictionary()["CFBundleName"] = NOM
    except Exception:  # autre système, ou PyObjC absent : sans importance
        pass


def main() -> None:
    _nommer_application()
    import webview

    # La fenêtre s'ouvre tout de suite sur l'animation ; le serveur démarre pendant ce temps.
    chemin_config = trouver_config()
    try:
        langue = langue_de(lire_config(chemin_config))
    except ErreurConfig:
        langue = "fr"  # l'erreur sera expliquée sur l'écran d'ouverture
    pont = Pont(chemin_config=chemin_config)
    fenetre = webview.create_window(
        NOM,
        html=page_intro(langue),
        js_api=pont,
        width=1400,
        height=900,
        min_size=(1000, 680),
        background_color="#061b1a",
    )
    pont._fenetre = fenetre
    demarre: dict = {}

    def demarrer() -> None:
        """Fil d'arrière-plan : serveur local, puis passage de l'ouverture à l'interface."""
        try:
            import uvicorn

            from .atelier import Atelier
            from .serveur import creer_app, port_libre

            atelier = Atelier(chemin_config)
            pont._atelier = atelier

            # Confirmation à la fermeture seulement s'il y a des photos (elles ne sont pas gardées).
            def au_changement(nombre: int) -> None:
                fenetre.confirm_close = nombre > 0

            atelier.au_changement = au_changement
            port = port_libre()
            serveur = uvicorn.Server(uvicorn.Config(creer_app(atelier), host="127.0.0.1", port=port, log_level="warning"))
            demarre["serveur"] = serveur
            threading.Thread(target=serveur.run, daemon=True, name="serveur").start()
            limite = time.monotonic() + 60
            while not serveur.started:
                if time.monotonic() > limite:
                    raise RuntimeError(Texte("serveur_pas_demarre"))
                time.sleep(0.05)
            fenetre.evaluate_js(f"serveurPret({json.dumps(f'http://127.0.0.1:{port}/?intro=1')})")
        except Exception as erreur:  # réglages invalides, port introuvable… : on l'affiche
            print(f"Démarrage impossible : {erreur}", file=sys.stderr, flush=True)
            reglages = isinstance(erreur, ErreurConfig)
            texte = Texte("erreur_reglages", chemin=chemin_config, erreur=message_de(erreur)) if reglages else message_de(erreur)
            fenetre.evaluate_js(f"echec({json.dumps(traduire(texte, langue))}, {json.dumps(reglages)})")

    # private_mode=False : la page retient la langue choisie d'une fois sur l'autre.
    webview.start(demarrer, private_mode=False, icon=str(ICONE), localization=textes_natifs(langue))
    if "serveur" in demarre:
        demarre["serveur"].should_exit = True


if __name__ == "__main__":
    main()
