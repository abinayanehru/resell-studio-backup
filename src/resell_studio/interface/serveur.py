"""Serveur local de l'interface (FastAPI) et page HTML.

Utilisé par la fenêtre de l'application (fenetre.py), ou seul dans le navigateur :
python -m resell_studio.interface.serveur (fermer le terminal l'arrête). Le serveur n'écoute
que sur cette machine (127.0.0.1) et la page n'utilise aucune ressource en ligne.
"""

import json
import socket
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, Response

from ..config import CLES, ErreurConfig, trouver_config
from ..reglages import FONDS, FORMATS, Reglages
from ..textes import LANGUES, Texte, message_de, traduire

from .atelier import Atelier, PasPrete

PAGE = Path(__file__).with_name("page.html")
NOM_ZIP = "resell-studio-photos.zip"
_NOMBRES = {"marge", "nettete", "luminosite", "contraste"}
_HOTES = {"127.0.0.1", "localhost"}


def _hote(adresse: str | None) -> str | None:
    """« 127.0.0.1:7860 » ou « http://127.0.0.1:7860 » → « 127.0.0.1 »."""
    if not adresse:
        return None
    try:
        return urlsplit(adresse if "//" in adresse else f"//{adresse}").hostname
    except ValueError:
        return None


def _langue(requete: Request) -> str:
    langue = requete.query_params.get("langue", "fr")
    return langue if langue in LANGUES else "fr"


def lire_parametres(atelier: Atelier, parametres: dict) -> Reglages:
    """Réglages envoyés par la page (préréglage + valeurs des curseurs, en texte), vérifiés
    comme config.yaml ; ErreurConfig si une valeur est invalide."""
    params = dict(parametres)
    prereglage = params.pop("prereglage", None) or None
    surcharges = {}
    for cle, v in params.items():
        if cle not in CLES:
            continue  # langue, paramètres anti-cache du navigateur, etc.
        if cle in _NOMBRES:
            try:
                surcharges[cle] = float(v)
            except (TypeError, ValueError):
                surcharges[cle] = v  # la vérification de config.yaml expliquera l'erreur
        elif cle == "ombre":
            surcharges[cle] = str(v).lower() in ("1", "true", "oui")
        else:
            surcharges[cle] = v
    return atelier.reglages(prereglage, surcharges)


def _reglages(atelier: Atelier, requete: Request) -> Reglages:
    try:
        return lire_parametres(atelier, dict(requete.query_params))
    except ErreurConfig as erreur:
        raise HTTPException(400, traduire(message_de(erreur), _langue(requete))) from None


def creer_app(atelier: Atelier) -> FastAPI:
    # Pas de pages de documentation automatiques (elles chargeraient des fichiers en ligne) et
    # télémétrie OpenTelemetry coupée explicitement : rien ne doit quitter la machine.
    app = FastAPI(
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False},
    )

    # Écouter sur 127.0.0.1 ne suffit pas : une page web ouverte dans le navigateur peut aussi
    # s'adresser au serveur. Refusé : un autre nom que le sien (un site qui se fait passer pour
    # lui, « DNS rebinding », lirait les photos) et toute modification envoyée par une autre page.
    @app.middleware("http")
    async def seulement_cette_machine(requete: Request, suivant):
        if _hote(requete.headers.get("host")) not in _HOTES:
            return Response("hôte refusé", status_code=403)
        origine = requete.headers.get("origin")
        if requete.method not in ("GET", "HEAD") and origine is not None and _hote(origine) not in _HOTES:
            return Response("origine refusée", status_code=403)
        return await suivant(requete)

    def photo_ou_404(id: str):
        if id not in atelier.photos:
            raise HTTPException(404, "photo inconnue")

    @app.get("/", response_class=HTMLResponse)
    def page():
        return PAGE.read_text(encoding="utf-8")

    @app.get("/api/etat")
    def etat(requete: Request):
        try:
            prereglages = atelier.prereglages()
        except ErreurConfig as erreur:
            texte = Texte("erreur_reglages", chemin=atelier.config_chemin, erreur=message_de(erreur))
            raise HTTPException(500, traduire(texte, _langue(requete))) from None
        return {
            "prereglages": prereglages,
            "prereglage": atelier.prereglage_defaut(),
            "fonds": {nom: "#%02x%02x%02x" % rgb for nom, rgb in FONDS.items()},
            "formats": FORMATS,
            "photos": atelier.etat(_langue(requete)),
            "langue": atelier.config.get("langue", "fr"),
            "en_cours": atelier.en_cours(),
        }

    @app.get("/api/reglages")
    def reglages():
        """Chemin du config.yaml, affiché par la page dans un navigateur (la fenêtre l'ouvre)."""
        return {"chemin": str(atelier.config_chemin)}

    @app.post("/api/photos")
    def deposer(requete: Request, fichiers: list[UploadFile] = File(...)):
        ajoutees, refusees = [], []
        for fichier in fichiers:
            try:
                ajoutees.append(atelier.ajouter(fichier.filename or "photo", fichier.file.read()).id)
            except Exception as erreur:
                refusees.append({"nom": fichier.filename, "erreur": traduire(message_de(erreur), _langue(requete))})
        return {"ajoutees": ajoutees, "refusees": refusees}

    @app.delete("/api/photos/{id}")
    def retirer(id: str):
        photo_ou_404(id)
        atelier.retirer(id)
        return {"ok": True}

    @app.patch("/api/photos/{id}")
    async def modifier(id: str, requete: Request):
        photo_ou_404(id)
        corps = await requete.json()
        atelier.ne_pas_detourer(id, bool(corps.get("ne_pas_detourer")))
        return {"ok": True}

    @app.get("/api/photos/{id}/vignette.jpg")
    def vignette(id: str):
        photo_ou_404(id)
        return Response(atelier.vignette(id), media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})

    @app.get("/api/photos/{id}/avant.jpg")
    def avant(id: str):
        photo_ou_404(id)
        return Response(atelier.avant(id), media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})

    @app.get("/api/photos/{id}/apres.jpg")
    def apres(id: str, requete: Request):
        photo_ou_404(id)
        reglages = _reglages(atelier, requete)
        try:
            donnees, infos = atelier.apres(id, reglages)
        except PasPrete as etat:
            raise HTTPException(409, f"photo pas encore prête ({etat})") from None
        # En-tête ASCII : les accents passent en \\u.... et sont relus par JSON.parse.
        langue = _langue(requete)
        infos = {**infos, "alertes": [traduire(a, langue) for a in infos["alertes"]]}
        return Response(donnees, media_type="image/jpeg", headers={"X-Infos": json.dumps(infos)})

    @app.get("/api/zip")
    def telecharger(requete: Request):
        reglages = _reglages(atelier, requete)
        if atelier.en_cours():
            raise HTTPException(409, traduire(Texte("zip_en_cours"), _langue(requete)))
        donnees = atelier.zip(reglages)
        return Response(
            donnees,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{NOM_ZIP}"'},
        )

    return app


def port_libre(depart: int = 7860) -> int:
    for port in range(depart, depart + 50):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError(Texte("aucun_port_libre", debut=depart, fin=depart + 49))


def main() -> None:
    import uvicorn

    chemin = trouver_config()
    try:
        atelier = Atelier(chemin)
    except ErreurConfig as erreur:
        raise SystemExit(traduire(Texte("erreur_reglages", chemin=chemin, erreur=message_de(erreur)), "fr")) from None
    port = port_libre()
    adresse = f"http://127.0.0.1:{port}"
    print(f"Interface : {adresse}\nPour arrêter : fermer cette fenêtre (ou Ctrl+C).", flush=True)
    threading.Timer(1.5, webbrowser.open, args=(adresse,)).start()
    uvicorn.run(creer_app(atelier), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
