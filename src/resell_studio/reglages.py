"""Tous les paramètres réglables de l'outil, regroupés ici."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ReglagesLumiere:
    # 1.0 = fond rendu parfaitement neutre, 0.0 = balance des blancs désactivée.
    force_balance_blancs: float = 1.0
    # Gain maximal par canal : au-delà, la « dominante » est plus probablement un fond
    # ou un vêtement réellement coloré qu'un défaut d'éclairage.
    gain_balance_max: float = 1.4
    # Niveau visé pour le fond clair (0-255, sRGB) : lumineux sans être brûlé.
    cible_fond: int = 238
    # Au-dessus de ce niveau (0-255, sRGB), ce qui dépasserait le blanc est compressé
    # en douceur au lieu d'être écrêté. Doit rester au-dessus de cible_fond.
    genou_hautes_lumieres: int = 240
    # Correction d'exposition autorisée, en IL (stops).
    ev_min: float = -1.0
    ev_max: float = 1.5
    # Le fond de référence est cherché parmi les pixels les plus clairs (au-dessus de ce
    # percentile de luminance), puis parmi eux les moins saturés (sous ce percentile).
    percentile_clair: float = 70.0
    percentile_neutre: float = 40.0
    # Pixels considérés comme écrêtés (lumière linéaire) : exclus de la mesure.
    seuil_ecretage: float = 0.97
    # En dessous de cette luminance (linéaire, ≈ 124 en sRGB), la zone la plus claire
    # n'est probablement pas un fond clair : la correction est signalée comme douteuse.
    luminance_min_fond: float = 0.2
    # Saturation (linéaire) du « fond » mesuré : jusqu'à saturation_fond_ok, correction
    # complète ; au-delà, elle diminue jusqu'à disparaître à saturation_fond_max.
    # Repères : fond blanc sous lumière très jaune ≈ 0.33 ; pull beige ≈ 0.48.
    saturation_fond_ok: float = 0.35
    saturation_fond_max: float = 0.50
    # Gros plan sans fond : si plus de part_gros_plan de l'image a la même teinte que le
    # « fond » et que cette teinte est colorée, rien n'est corrigé.
    part_gros_plan: float = 0.85
    saturation_gros_plan: float = 0.20
    ecart_meme_teinte: float = 0.04
    # Largeur du pourtour de l'image (part du petit côté) où l'on mesure le fond pour l'exposition.
    bande_pourtour: float = 0.05
    # Deux fonds de la même séance sont « le même » si leurs teintes diffèrent de moins
    # que cet écart (en proportion r/v/b) : une chemise blanche sur fond blanc est alors
    # reconnue comme fond, et un gros plan beige non.
    ecart_seance: float = 0.02
    # Au-delà de cette part de pixels brûlés, la photo n'est jamais assombrie.
    part_ecretee_max: float = 0.005
    # Au-dessus de ce niveau sur les trois canaux (linéaire, 0.85 ≈ 237 en sRGB), un pixel
    # est progressivement traité comme blanc brûlé : il reste neutre après correction.
    debut_blanc_brule: float = 0.85
    # Réglage de goût appliqué après la correction automatique, en IL : +0.3 plus clair,
    # -0.3 plus sombre. Les hautes lumières sont compressées, jamais brûlées.
    luminosite: float = 0.0
    # Contraste de goût, de -1 (plus doux) à 1 (plus marqué) ; blanc et noir ne bougent pas.
    contraste: float = 0.0


# Couleurs de fond proposées (sRGB).
FONDS = {
    "blanc": (255, 255, 255),
    "gris_clair": (236, 236, 234),
    "beige": (240, 233, 221),
}


# Ajouté au nom des photos prêtes (réglable dans config.yaml : `suffixe:`).
SUFFIXE = "-vinted"

# Modèles de détourage (rembg, exécutés en local) selon la vitesse choisie dans config.yaml.
# Mac Intel i9 : précis ≈ 13 s par photo, rapide ≈ 1 s mais moins fiable (voir CLAUDE.md).
MODELES = {"precis": "birefnet-general", "rapide": "isnet-general-use"}


@dataclass(frozen=True)
class ReglagesDetourage:
    # Modèle rembg (exécuté en local). Voir CLAUDE.md pour la comparaison.
    modele: str = "birefnet-general"
    fond: str = "blanc"  # clé de FONDS
    ombre: bool = True
    # Ombre portée douce : opacité, flou et décalage vers le bas (en part de la hauteur).
    ombre_opacite: float = 0.22
    ombre_flou: float = 0.02
    ombre_decalage: float = 0.012
    # Resserre le masque de quelques pixels pour ne pas garder de liseré de l'ancien fond.
    retrait_bord_px: int = 1
    # Nettoyage du masque : morceaux isolés plus petits que cette part du plus grand
    # supprimés ; trous plus petits que cette part de l'image bouchés.
    petits_morceaux: float = 0.02
    petits_trous: float = 0.001
    # Contrôles : en dehors de ces bornes, le détourage est jugé douteux et l'outil
    # se contente d'éclaircir le fond d'origine.
    masque_min: float = 0.05  # part de l'image
    masque_max: float = 0.90
    trous_max: float = 0.05  # part de la silhouette
    incertitude_max: float = 0.20  # part des bords flous (alpha entre 0.1 et 0.9) / silhouette
    contraste_min: float = 25.0  # écart de couleur vêtement / fond (0-255) en dessous duquel
    # le vêtement est « clair sur fond clair »
    # Éclaircissement de secours : pixels proches de la couleur du fond (écart 0-255)
    # entièrement remplacés en dessous de ecart_fond_plein, intacts au-dessus de ecart_fond_nul.
    ecart_fond_plein: float = 14.0
    ecart_fond_nul: float = 40.0
    # Le secours n'agit que si le pourtour de la photo est un fond clair et neutre.
    fond_clair_min: float = 150.0
    fond_ecart_teinte_max: float = 40.0
    # Au-dessus de ce niveau (0-255), le secours compresse au lieu d'écrêter : le relief d'un
    # vêtement blanc plus clair que l'ancien fond est conservé.
    genou_secours: int = 238
    # Au-delà de cette part du pourtour de l'image couverte par le masque, le vêtement
    # remplit le cadre (gros plan) : pas de détourage.
    bord_couvert_max: float = 0.5


# Formats de sortie (largeur, hauteur en pixels).
FORMATS = {
    "3:4": (1200, 1600),
    "1:1": (1600, 1600),
    "4:5": (1280, 1600),
}


@dataclass(frozen=True)
class ReglagesCadrage:
    format: str = "3:4"  # clé de FORMATS
    # Marge autour de l'article, en part du petit côté de l'image finale (même marge en
    # pixels sur les quatre côtés).
    marge: float = 0.08
    # "serie" : même échelle pour tous les articles détourés d'un dossier (un petit haut
    # paraît plus petit qu'un long manteau) ; "photo" : chaque article remplit le cadre.
    echelle: str = "serie"
    # Un article dont l'échelle propre est inférieure à cette part de l'échelle médiane de
    # la série (photo prise de plus près) prend sa propre échelle au lieu de rapetisser
    # tous les autres.
    ecart_echelle: float = 0.7
    # Agrandissement maximal de la photo d'origine (au-delà, perte de netteté visible).
    agrandissement_max: float = 1.3
    # Photos sans détourage : écart de couleur (0-255) au fond d'origine au-delà duquel un
    # pixel compte comme « important » pour placer le recadrage.
    seuil_important: float = 30.0
    # Photo au fond éclairci : on peut prolonger le fond (au lieu de couper l'article) si
    # le pourtour est à moins de cet écart (0-255) de la couleur du fond uni.
    ecart_prolongement: float = 10.0
    # Accentuation de la netteté (masque flou sur la luminance) : 0 = aucune, 1 = forte.
    nettete: float = 0.5
    rayon_nettete: float = 1.0  # en pixels de l'image finale
    # Les détails plus faibles que ce seuil (0-255) ne sont pas accentués : le grain du
    # fond et les artefacts restent discrets.
    seuil_nettete: float = 2.0
    # Renfort maximal par pixel (0-255) : la maille et le tissage gagnent en netteté, mais les
    # contours déjà francs (vêtement sombre sur fond blanc) ne prennent pas de liseré.
    limite_nettete: float = 16.0


@dataclass(frozen=True)
class ReglagesControle:
    """Seuils des avertissements « photo à refaire » (étalonnés sur des photos de synthèse)."""

    # Flou : largeur des contours les plus nets (pire orientation), en pixels de l'image de
    # travail (2000 px). Photos nettes 1.2-1.3 ; bougé ou mise au point ratée ≥ 2.4.
    flou_max: float = 1.8
    # Trop sombre : correction d'exposition nécessaire (IL) au-delà de laquelle grain et
    # couleurs ternes deviennent visibles.
    ev_sombre: float = 1.3
    # Vêtement coupé : part d'un bord de la photo touchée par le vêtement (le crochet du
    # cintre en touche moins de 1 %).
    bord_coupe: float = 0.02
    # Dominante : écart du fond corrigé au gris neutre (a*, b* en Lab). Fond bien corrigé < 1.
    dominante_max: float = 4.0
    # Éclairage mélangé : écart de chromaticité (part de rouge, vert, bleu) du fond entre
    # la gauche et la droite de la photo.
    melange_max: float = 0.03
    # Gros plan (étiquette, matière) : au moins cette part des pixels à moins de cet écart
    # (ΔE Lab) de la couleur médiane. Texture comprise, un gros plan est à 99-100 % ; une
    # photo avec fond et vêtement a deux familles de couleurs (≤ 85 %).
    gros_plan_part: float = 0.92
    gros_plan_ecart: float = 20.0


@dataclass(frozen=True)
class ReglagesExport:
    taille_max: int = 2000
    # Plus petit côté accepté (en dessous, refus clair) et taille conseillée (en dessous, la
    # photo est traitée mais signalée : agrandie, elle sera floue).
    taille_min: int = 100
    taille_conseillee: int = 1000
    qualite_jpeg: int = 90
    # Poids maximal des fichiers finaux (octets) : la qualité JPEG baisse seulement si besoin.
    poids_max: int = 1_000_000
    qualite_min: int = 70


@dataclass(frozen=True)
class Reglages:
    lumiere: ReglagesLumiere = field(default_factory=ReglagesLumiere)
    detourage: ReglagesDetourage = field(default_factory=ReglagesDetourage)
    cadrage: ReglagesCadrage = field(default_factory=ReglagesCadrage)
    controle: ReglagesControle = field(default_factory=ReglagesControle)
    export: ReglagesExport = field(default_factory=ReglagesExport)
