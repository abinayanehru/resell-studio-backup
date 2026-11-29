"""Affiche, photo par photo, les mesures du contrôle qualité et les alertes déclenchées.

Usage : python outils/etalonner_controle.py dossier [dossier…]

Sert à revérifier les seuils de `ReglagesControle` (reglages.py) sur de vraies photos :
chaque photo nette doit rester sans alerte, chaque photo ratée doit avoir la sienne.
Utilise le vrai modèle de détourage (≈ 15 s par photo).
"""

import sys
from pathlib import Path

import cv2
import numpy as np

from resell_studio.reglages import Reglages
from resell_studio.traitement.controle import controler, largeur_flou
from resell_studio.traitement.detourage import Detoureur, detourer
from resell_studio.traitement.fichiers import charger, lister_photos, redimensionner
from resell_studio.traitement.lumiere import corriger_lumiere


def main(dossiers: list[str]) -> None:
    r = Reglages()
    detoureur = Detoureur(r.detourage.modele)
    print(f"Seuils : flou > {r.controle.flou_max} px, sombre ≥ {r.controle.ev_sombre} IL, coupé > "
          f"{r.controle.bord_coupe:.0%} d'un bord, dominante > {r.controle.dominante_max}, mélange > {r.controle.melange_max}\n")
    for dossier in dossiers:
        for chemin in lister_photos(Path(dossier)):
            img = redimensionner(charger(chemin, r.export.taille_max), r.export.taille_max)
            corrigee, dl = corriger_lumiere(img, r.lumiere)
            _, dd = detourer(corrigee, detoureur, r.detourage, dl.fond_visible)
            zone = None
            if dd.masque is not None:
                zone = cv2.dilate((dd.masque > 0.5).astype(np.uint8), np.ones((41, 41), np.uint8)).astype(bool)
            flou = largeur_flou(img, zone)
            defauts = controler(img, corrigee, dl, dd, r.controle, r.lumiere, r.detourage)
            print(
                f"{chemin.name[:34]:34s} {dd.methode[:12]:12s} flou {'—' if flou is None else f'{flou:.2f}':>5s} "
                f"expo {dl.ev:+.2f} IL → {', '.join(d.titre for d in defauts) or 'aucune alerte'}"
            )


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
