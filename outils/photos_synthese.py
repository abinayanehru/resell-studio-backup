"""Photos de synthèse pour mettre au point et étalonner Resell Studio sans vraies photos.

Usage : python outils/photos_synthese.py [dossier]   (défaut : photos_synthese/)

Deux séries :
- `series/` : cas de prise de vue difficiles mais corrects (lumière chaude ou bleutée, gros
  plans, chemise blanche sur fond blanc, marinière, veste noire, fond crème). Aucune ne doit
  être signalée « à refaire ».
- `defauts/` : photos ratées exprès (floue, bougée, sombre, coupée, dominante, éclairage
  mélangé). Chacune doit déclencher exactement l'alerte correspondante.

Les seuils de `ReglagesControle` ont été étalonnés sur ces photos ; à revérifier sur de
vraies photos de téléphone avec outils/etalonner_controle.py.
"""

import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from resell_studio.traitement.lumiere import lineaire_vers_srgb, srgb_vers_lineaire

L, H = 1500, 2000
SILHOUETTE = [(470, 440), (640, 420), (750, 470), (860, 420), (1030, 440), (1290, 700), (1150, 820),
              (1060, 740), (1060, 1700), (440, 1700), (440, 740), (350, 820), (210, 700)]
CHAUDE = (1.12, 1.0, 0.80)  # fin de journée
BLEUTEE = (0.90, 0.99, 1.10)  # lumière du jour


def photo(chemin: Path, vetement, fond=(236, 234, 231), dominante=BLEUTEE, expo=0.9, plein=False,
          rayures=False, maille=False, flou=0.0, bouge=0, decalage=(0, 0), melange=False, graine=0):
    """Vêtement sur cintre devant un fond clair, éclairé par une fenêtre à gauche."""
    rng = np.random.default_rng(graine)
    dx, dy = decalage
    forme = [(x + dx, y + dy) for x, y in SILHOUETTE]
    img = Image.new("RGB", (L, H), fond)
    trait = ImageDraw.Draw(img)
    trait.line([(750 + dx, 180 + dy), (750 + dx, 330 + dy)], fill=(90, 70, 50), width=10)
    trait.line([(420 + dx, 470 + dy), (750 + dx, 330 + dy), (1080 + dx, 470 + dy)], fill=(120, 90, 60), width=22)
    ombre = Image.new("L", (L, H), 0)
    ImageDraw.Draw(ombre).polygon([(x + 35, y + 40) for x, y in forme], fill=90)
    ombre = ombre.filter(ImageFilter.GaussianBlur(40))
    a = np.asarray(img, np.float32) * (1 - np.asarray(ombre, np.float32)[..., None] / 255 * 0.5)
    img = Image.fromarray(a.astype(np.uint8))
    trait = ImageDraw.Draw(img)
    if plein:
        trait.rectangle([0, 0, L, H], fill=vetement)
    else:
        trait.polygon(forme, fill=vetement)
    a = np.asarray(img, np.float32)
    dans = np.all(np.abs(a - vetement) < 1, axis=2)
    if rayures:
        a[((np.arange(H) // 60) % 2 == 0)[:, None] & dans] = (245, 245, 240)
    if maille:  # fines côtes verticales et grain du tricot
        cotes = np.sin(np.arange(L) * 2 * np.pi / 7)[None, :] * 14 + rng.normal(0, 6, (H, L))
        a += (cotes * dans)[..., None]
    if flou:
        a = cv2.GaussianBlur(a, (0, 0), flou)
    if bouge:
        noyau = np.zeros((bouge, bouge), np.float32)
        noyau[bouge // 2] = 1 / bouge
        a = cv2.filter2D(a, -1, noyau)
    a += rng.normal(0, 3, a.shape)  # bruit du capteur
    lin = srgb_vers_lineaire(np.clip(a, 0, 255) / 255) * np.linspace(1.08, 0.88, L)[None, :, None] * expo
    if melange:  # fenêtre bleutée à gauche, lampe orangée à droite
        t = np.linspace(0, 1, L)[None, :, None]
        lin = lin * ((1 - t) * np.array([0.85, 0.98, 1.18]) + t * np.array([1.25, 1.0, 0.72]))
    else:
        lin = lin * np.array(dominante)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.rint(lineaire_vers_srgb(np.clip(lin, 0, 1)) * 255).astype(np.uint8)).save(chemin, quality=92)


def generer(dossier: Path) -> None:
    bleu, rouille = (45, 70, 130), (150, 60, 50)
    series = dossier / "series"
    photo(series / "A1_pull_bleu_cintre.jpg", bleu, dominante=CHAUDE, expo=0.7)
    photo(series / "A2_gros_plan_pull_bleu.jpg", bleu, dominante=CHAUDE, plein=True)
    photo(series / "A3_chemise_blanche_cintre.jpg", (250, 250, 248), dominante=CHAUDE, expo=0.8)
    photo(series / "A4_gros_plan_beige.jpg", (205, 185, 155), dominante=CHAUDE, expo=1.0, plein=True)
    photo(series / "A5_mariniere_cintre.jpg", (30, 40, 90), dominante=CHAUDE, expo=1.0, rayures=True)
    photo(series / "B1_tshirt_rouge_cintre.jpg", (170, 35, 40))
    photo(series / "B2_gros_plan_beige_clair.jpg", (225, 210, 185), expo=1.0, plein=True)
    photo(series / "B3_veste_noire_sombre.jpg", (25, 25, 28), expo=0.5)
    photo(series / "B4_chemise_blanche_surexposee.jpg", (250, 250, 248), expo=1.25)
    photo(series / "C1_robe_verte_fond_creme.jpg", (60, 120, 70), fond=(240, 230, 210), dominante=(1, 1, 1), expo=1.0)

    defauts = dossier / "defauts"
    photo(defauts / "D01_net.jpg", bleu, graine=1)
    photo(defauts / "D02_flou_leger.jpg", bleu, flou=1.5, graine=1)
    photo(defauts / "D03_flou_fort.jpg", bleu, flou=4, graine=1)
    photo(defauts / "D04_bouge.jpg", bleu, bouge=21, graine=1)
    photo(defauts / "D05_maille_nette.jpg", rouille, maille=True, graine=1)
    photo(defauts / "D06_maille_floue.jpg", rouille, maille=True, flou=2, graine=1)
    photo(defauts / "D07_sombre.jpg", bleu, expo=0.28, graine=1)
    photo(defauts / "D08_tres_sombre.jpg", bleu, expo=0.12, graine=1)
    photo(defauts / "D09_coupe_bas.jpg", bleu, decalage=(0, 520), graine=1)
    photo(defauts / "D10_coupe_cote.jpg", bleu, decalage=(420, 0), graine=1)
    photo(defauts / "D11_dominante_forte.jpg", bleu, dominante=(1.7, 1.0, 0.5), graine=1)
    photo(defauts / "D12_lumieres_melangees.jpg", bleu, melange=True, graine=1)
    photo(defauts / "D13_gros_plan_flou.jpg", rouille, maille=True, plein=True, flou=3, graine=1)
    photo(defauts / "D14_gros_plan_net.jpg", rouille, maille=True, plein=True, graine=1)


if __name__ == "__main__":
    cible = Path(sys.argv[1] if len(sys.argv) > 1 else "photos_synthese")
    generer(cible)
    print(f"Photos de synthèse écrites dans {cible}/ (series/ et defauts/)")
