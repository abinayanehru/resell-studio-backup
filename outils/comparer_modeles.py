"""Compare plusieurs modèles de détourage rembg sur un dossier de photos.

Usage : python outils/comparer_modeles.py [dossier_entree] [dossier_sortie]

Pour chaque photo : résultat de chaque modèle sur fond blanc, puis un zoom sur un bord
posé sur fond sombre, où le moindre halo ou liseré clair saute aux yeux.
"""

import argparse
import dataclasses
import sys
import time
from pathlib import Path

import numpy as np

from resell_studio.reglages import Reglages
from resell_studio.traitement.detourage import Detoureur, composer, nettoyer_masque
from resell_studio.traitement.fichiers import exporter
from resell_studio.traitement.pipeline import Echec, photos_corrigees
from resell_studio.traitement.planche import Ligne, planche

MODELES = ["isnet-general-use", "birefnet-general"]
FOND_SOMBRE = (45, 50, 60)


def _point_de_bord(alpha: np.ndarray) -> tuple[int, int]:
    """Bord droit de la silhouette, au niveau de l'épaule (30 % de la hauteur du masque)."""
    lignes = np.flatnonzero((alpha > 0.5).any(axis=1))
    if lignes.size == 0:
        return alpha.shape[1] // 2, alpha.shape[0] // 2
    y = int(lignes[0] + 0.3 * (lignes[-1] - lignes[0]))
    x = int(np.flatnonzero(alpha[y] > 0.5).max(initial=alpha.shape[1] // 2))
    return x, y


def _zoom(img, centre, taille=360):
    x, y = centre
    gauche = min(max(0, x - taille // 2), img.width - taille)
    haut = min(max(0, y - taille // 2), img.height - taille)
    return img.crop((gauche, haut, gauche + taille, haut + taille))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("entree", nargs="?", default="photos_test", type=Path)
    parser.add_argument("sortie", nargs="?", default="sortie", type=Path)
    parser.add_argument("--modeles", nargs="+", default=MODELES)
    args = parser.parse_args(argv)

    reglages = Reglages()
    r = dataclasses.replace(reglages.detourage, ombre=False)
    detoureurs = {m: Detoureur(m) for m in args.modeles}
    durees = {m: [] for m in args.modeles}

    lignes = []
    for photo in photos_corrigees(args.entree, reglages):
        if isinstance(photo, Echec):
            print(f"✗ {photo.chemin.name} : {photo.erreur}")
            continue
        sur_blanc, zooms, mesures, centre = [], [], [], None
        for modele, detoureur in detoureurs.items():
            debut = time.perf_counter()
            alpha = detoureur.masque(photo.corrigee)
            durees[modele].append(time.perf_counter() - debut)
            alpha, trous = nettoyer_masque(alpha, r, np.asarray(photo.corrigee, dtype=np.float32))
            centre = centre or _point_de_bord(alpha)
            flous = ((alpha > 0.1) & (alpha < 0.9)).sum() / max((alpha > 0.5).sum(), 1)
            sur_blanc.append(composer(photo.corrigee, alpha, r))
            zooms.append(_zoom(composer(photo.corrigee, alpha, r, FOND_SOMBRE), centre))
            mesures.append(f"{modele} : {durees[modele][-1]:.1f} s, silhouette {(alpha > 0.5).mean():.0%}, trous {trous:.1%}, flous {flous:.0%}")
        print(f"{photo.chemin.name}\n  " + "\n  ".join(mesures))
        lignes.append(Ligne(photo.chemin.name, [photo.corrigee, *sur_blanc, *zooms], "   ".join(mesures)))

    if not lignes:
        print(f"Aucune photo trouvée dans {args.entree}/")
        return 1
    entetes = ["PHOTO", *args.modeles, *(f"zoom {m}" for m in args.modeles)]
    chemin_planche = args.sortie / "comparaison_modeles.jpg"
    exporter(planche(entetes, lignes), chemin_planche, reglages.export.qualite_jpeg)
    print(f"\nPlanche : {chemin_planche}")
    for modele, d in durees.items():
        # La première photo inclut le chargement du modèle : on l'écarte de la moyenne.
        utiles = d[1:] or d
        print(f"{modele} : {sum(utiles) / len(utiles):.1f} s par photo")
    return 0


if __name__ == "__main__":
    sys.exit(main())
