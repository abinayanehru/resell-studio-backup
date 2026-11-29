# Resell Studio : photos de vêtements prêtes pour les annonces, traitées en local

## Objectif

Transformer les photos de vêtements prises par l'utilisateur en photos homogènes et
professionnelles pour les annonces de seconde main (Vinted, Leboncoin…) : **fond uni, bonne lumière, cadrage identique** d'une photo à
l'autre.

Prise de vue existante : lumière du jour, fond clair, vêtement sur cintre. L'outil corrige et
uniformise ; il ne doit pas réinventer la photo.

## Contraintes (non négociables)

- **100 % local** : aucun appel réseau pendant le traitement, aucun service en ligne, aucune API.
  Seule exception : le téléchargement initial des modèles de détourage (rembg), une seule
  fois, stockés ensuite sur la machine (`~/.rembg/models/`). Ne jamais utiliser les sessions
  rembg qui appellent un service distant (ex. `atlascloud`).
- **Python** uniquement (3.12, environnement virtuel `.venv/`).
- **Pas de perte de qualité visible** : traitement à 2000 px max (côté le plus long), une seule
  compression, JPEG qualité 90 avec sous-échantillonnage 4:4:4 (choix de l'utilisateur), conversion
  en sRGB (les iPhone sont en Display P3), orientation EXIF appliquée.
- Les EXIF ne sont pas recopiés en sortie (retire notamment la position GPS).
- **Sortie en JPEG**, nom d'origine + suffixe (`-vinted` par défaut). Les originaux ne sont
  **jamais** modifiés.
- Projet open source (AGPL-3.0 ou ultérieure depuis la 1.1.1, MIT avant) : nom neutre, aucune marque de plateforme dans le nom de l'outil
  ni dans son interface ; aucune photo réelle dans le dépôt.
- Fidélité des couleurs du vêtement : la correction ne doit pas changer la couleur perçue de
  l'article (un acheteur doit recevoir ce qu'il a vu).

## Décisions validées

- **Fond (étape 2)** : blanc par défaut ; gris clair et beige au choix (`FONDS` dans
  `reglages.py`). Rendu propre sans effet « trop retouché » : ombre douce activée par défaut.
- **Format** : portrait 3:4 (1200×1600) par défaut ; carré 1:1 (1600×1600) et portrait 4:5
  (1280×1600) au choix (`FORMATS` dans `reglages.py`). Remplace le 4:5 décidé au départ.
- **Fichiers finaux sous 1 Mo** : qualité JPEG 90 en 4:4:4, abaissée seulement si besoin
  (et signalée).
- **Interface** : page web locale dans le navigateur, FastAPI + une page HTML sans
  bibliothèque ni CDN (`src/resell_studio/interface/page.html`). Gradio écarté : télémétrie et polices en
  ligne à neutraliser, mal adapté aux options par photo, API instable d'une version à l'autre.

## Correction de lumière (étape 1) : principes

- Référence = le fond clair, supposé neutre. Calculs en lumière linéaire.
- Dans le doute, on corrige moins : un vêtement à la mauvaise couleur est pire qu'une photo
  un peu chaude. Toute correction douteuse est signalée.
- **Référence de séance** : un gros plan sans fond (étiquette, matière) reprend la balance des
  blancs de la photo sur cintre fiable précédente (sinon suivante), dans l'ordre des fichiers.
  Photo par photo, un gros plan beige et une chemise blanche sous lumière jaune sont
  indiscernables : seule la séance tranche.
- Exposition réglée sur le pourtour de l'image (le vrai fond) : un vêtement blanc, plus clair
  que le fond, n'est pas ramené au niveau du fond (il paraîtrait gris).
- Une photo déjà brûlée n'est jamais assombrie ; les blancs brûlés restent neutres.
- Limite connue : un fond réellement crème est neutralisé comme une dominante jaune.

## Détourage (étape 2) : principes

- Masque rembg → nettoyage (poussières retirées, petits trous bouchés) → contrôles.
- Recomposition en lumière linéaire en retirant la part d'ancien fond dans les pixels de bord
  (pas de halo), masque resserré d'1 px (pas de liseré). Les cintres peuvent disparaître.
- Détourage douteux (masque trop petit / trop grand / troué, contours incertains, vêtement
  clair sur fond clair) → on éclaircit seulement le fond d'origine, et on le signale.
- `outils/comparer_modeles.py` compare les modèles (zoom des bords sur fond
  sombre pour voir les halos).
- **Modèle retenu : `birefnet-general`** (provisoire, à confirmer sur `photos_test/`). Sur le
  jeu de synthèse, `isnet-general-use` efface les rayures blanches d'une marinière et troue
  une veste noire ; birefnet est propre partout. Coût : ~13 s/photo contre ~1 s (Mac Intel).
- Gros plans (pas de fond trouvé à l'étape 1, ou masque couvrant plus de la moitié du pourtour) :
  aucun détourage, les modèles y produisent n'importe quoi.
- Trou dans le masque = défaut seulement si son contenu n'a pas la couleur du fond (le fond vu
  entre le cintre et les épaules est normal).
- Secours : fond local (pas une couleur unique), vêtement protégé par le masque même douteux,
  gain linéaire + compression douce (le relief d'un vêtement blanc n'est pas brûlé).
- Blanc sur blanc : peu lisible par nature ; le fond `gris_clair` met mieux en valeur.

## Cadrage (étape 3) : principes

- Une série = un dossier. Les articles détourés y sont à la **même échelle** (fixée par le plus
  grand, marge 8 % du petit côté) et centrés. Exception : à partir de 3 photos, un article bien
  plus grand que les autres (photo prise de plus près) garde sa propre échelle, signalée.
- Un fond éclairci réussi (masque plausible, pourtour déjà de la couleur du fond uni) est cadré
  comme un article détouré : la série reste homogène.
- Sans détourage (gros plan, étiquette, défaut, ou `--ne-pas-detourer`) : plus grande fenêtre au
  format, sans zoom, placée sur ce qui se distingue du pourtour. Rien n'est inventé ; si
  l'article ne tient pas, la photo est coupée et c'est signalé. Une photo d'iPhone (3:4) en
  3:4 garde tout son champ.
- Article coupé par un bord de la photo : la fenêtre s'arrête au même bord (pas de bande de fond
  sous un vêtement tranché net).
- Agrandissement limité à ×1,3. Netteté : masque flou sur la luminance seule, avec seuil (le
  grain du fond n'est pas renforcé) et renfort plafonné (pas de liseré sur les contours francs).

## Utilisation au quotidien (étape 4)

- `resell-studio photos_brutes/ --sortie pretes/ [--prereglage a_plat] [--ne-pas-detourer 'etiq*'] [--planche]`
- Réglages dans le `config.yaml` personnel, hors du dossier du projet (`config.dossier_reglages`) :
  `~/Library/Application Support/Resell Studio/` (Mac), `%APPDATA%\Resell Studio\` (Windows),
  `~/.config/resell-studio/` (Linux, ou `$XDG_CONFIG_HOME`). Créé au premier lancement en copiant
  l'ancien `config.yaml` de la racine du projet s'il existe (1.0.x), sinon le modèle
  `src/resell_studio/config_modele.yaml`. Les mises à jour ne le remplacent jamais. `--config` lit
  un autre fichier ; le dossier courant n'est plus consulté (l'application se lance depuis le
  dossier du projet et y lirait un vieux fichier oublié). Si le dossier personnel ne peut pas être
  créé, le modèle est lu sans copie. Les erreurs de réglages donnent le chemin du fichier.
  Lien « Modifier les réglages… » en bas de la colonne de gauche : dans la fenêtre, `Pont.ouvrir_reglages`
  ouvre le fichier dans l'éditeur de texte (`open -t`, Bloc-notes, xdg-open) ; dans un navigateur,
  la page affiche le chemin (`/api/reglages`). Réglages invalides au démarrage de l'application :
  l'écran d'ouverture montre l'erreur et un bouton qui ouvre le fichier.
- Contenu de `config.yaml` : section
  `commun` puis préréglages nommés (`vetement_cintre`, `a_plat`, `chaussures`) qui n'écrivent
  que ce qui change. Clés : fond, format, marge, ombre, nettete, luminosite, echelle ; toute
  erreur est expliquée en français (le format s'écrit entre guillemets : YAML lit 3:4 comme 184).
- Sortie : nom d'origine + suffixe (`suffixe:` de config.yaml, `-vinted` par défaut ; jamais
  vide, pour qu'aucune sortie ne porte le nom d'un original), arborescence reproduite ; chaque sous-dossier est
  une série. Les fichiers `*-vinted` et le dossier de sortie rangé dans l'entrée sont ignorés
  (relancer ne retraite rien). Aucun fichier écrit ne peut porter le chemin d'un original.
- Résumé final : détourées, détourages abandonnés (fond éclairci ou laissé tel quel) avec la
  raison, gros plans, sans détourage demandé, points à vérifier, échecs.
- `luminosite` : décalage en IL après la correction automatique, hautes lumières compressées.

## Interface (étapes 5 et 9)

- **Application Mac** : `installer.command` crée « Resell Studio.app » (`interface/application.py` :
  Info.plist, icône .icns générée depuis `icone.png` avec iconutil, lanceur bash qui exécute le
  `.venv` voisin par chemin relatif ; journal dans `~/Library/Logs/Resell Studio.log`). Elle est
  générée sur la machine (pas de mise en quarantaine Gatekeeper) et ignorée par git.
- **Fenêtre** (`interface/fenetre.py`, `python -m resell_studio.interface`) : pywebview (WebKit
  natif) affiche la page du serveur local, lancé dans un fil ; fermer la fenêtre arrête tout.
  Nom « Resell Studio » dans la barre des menus (CFBundleName forcé avant de créer l'appli),
  menus et dialogues natifs traduits (`textes_natifs`, langue de config.yaml), stockage
  persistant (`private_mode=False`) pour retenir la langue. Confirmation à la fermeture
  seulement s'il y a des photos (`Atelier.au_changement` → `fenetre.confirm_close`).
- **Ouverture animée** (`interface/intro.html`, `page_intro`) : la fenêtre s'ouvre aussitôt
  (≈ 0,4 s) sur une animation (cintre qui se dessine, titre lettre par lettre, accroche
  « Lumière. Fond. Cadrage. » qui s'envole et laisse place à « Light. Background. Frame. »,
  signature Roffa) pendant
  que le serveur démarre dans un fil. Les imports lourds (traitement, serveur) sont faits dans ce
  fil, pas au chargement de fenetre.py. La page passe à l'interface quand l'animation (4,15 s) ET
  le serveur sont prêts (`serveurPret`), par un disque clair qui s'ouvre ; un clic écourte.
  L'interface entre ensuite en douceur (`?intro=1` → classe `entree` sur body). Erreur de
  démarrage affichée sur l'ouverture (`echec`). Respecte `prefers-reduced-motion`.
- Zip dans la fenêtre : la page appelle `window.pywebview.api.enregistrer_zip` (classe `Pont`) →
  boîte « Enregistrer sous… » du système, puis le zip est montré dans le Finder. Dans un
  navigateur, la page télécharge le zip elle-même (`/api/zip`).
- Mode navigateur toujours disponible : `python -m resell_studio.interface.serveur`.
- `interface/atelier.py` : session en mémoire. Le masque (≈ 13 s) est calculé une fois par photo
  dans un fil d'arrière-plan ; ensuite un réglage ne relance que lumière de goût + composition +
  cadrage de la photo affichée (≈ 1,7 s en 2000 px). L'échelle de série vient des boîtes
  mémorisées des autres photos. Le zip recadre toutes les photos ensemble (`cadrer_serie`).
- Les photos déposées restent en mémoire : les fichiers d'origine ne sont jamais touchés.
- La page ne fait qu'un calcul d'aperçu à la fois (les curseurs ne saturent pas la machine).
- Aucune requête hors de la machine (vérifié avec Chrome piloté par Playwright) ; pas de pages
  `/docs` FastAPI (elles chargeraient Swagger depuis un CDN) ; télémétrie FastAPI coupée.

## Fiabilité et performances (étape 6)

- `charger()` lève `PhotoIllisible` avec un message français pour chaque cas :
  - fichier vide ;
  - image coupée ;
  - fichier qui n'est pas une image ;
  - image abîmée ;
  - image trop petite (< 100 px) ou trop grande (> 250 Mpx, couvre les téléphones 200 Mpx).

  Lot, commande et interface affichent ce message tel quel, et le reste du lot continue.
  Les tests sont dans `tests/test_robustesse.py`.
- Photo < 1000 px : traitée mais signalée (agrandie, elle sera floue). PNG 16 bits gris ramené
  sur 8 bits. Grand JPEG décodé directement à taille réduite (`draft`).
- **Temps mesuré** (Mac Intel i9, 10 photos) :
  - le modèle birefnet seul prend ≈ 13 s à froid ;
  - il monte jusqu'à ≈ 24 s quand macOS bride le processeur à cause de la chaleur
    (`pmset -g therm` : CPU_Speed_Limit 27-37 %) ;
  - tout le reste prend ≈ 1 s.
- Pistes essayées sans succès pour accélérer birefnet :
  - CoreML : plus de 10 min de préparation ;
  - réglage des fils de calcul : rien ou pire ;
  - birefnet-general-lite : à peine plus rapide ;
  - quantification int8 : 0 % de gain (IoU 0,9996).

  Les modèles rembg ont une entrée fixe en 1024×1024. Sous 5 s, il faut le mode
  `detourage: rapide` (isnet, ≈ 2 à 4 s par photo).
- Optimisations faites, sans effet visible (vérifié par comparaison des sorties) :
  - tables de conversion sRGB ↔ linéaire au lieu d'une puissance par pixel ;
  - max/min par canal en comparaisons directes ;
  - dans un lot, le modèle travaille sur les photos suivantes pendant que la précédente est
    composée (`lot._traiter_serie`, avance de 2 photos).
- onnxruntime propose un moteur « Azure » (calcul distant) : `Detoureur` impose
  `CPUExecutionProvider`.

## Contrôle qualité (étape 7)

- `controle.controler()` renvoie les défauts de prise de vue (`Defaut` : code, titre court pour le
  badge, phrase « problème + Pour la refaire : … »). Mesures sur l'original réduit à 2000 px
  et sur la photo corrigée, avant la pose sur fond uni. Seuils dans `ReglagesControle`,
  étalonnés sur 24 photos de synthèse (`outils/photos_synthese.py`) : aucune fausse alerte, chaque
  défaut trouvé.
- **Flou** : largeur des contours les plus nets = pente / courbure (≈ σ gaussien, insensible
  au contraste). Calculée par orientation de contour, on garde la pire : un bougé ne floute
  que les contours perpendiculaires au mouvement (la médiane globale le manquait). Nettes
  1,2-1,3 ; floues ≥ 2,4 ; seuil 1,8.
- **Trop sombre** : correction d'exposition ≥ 1,3 IL, ou fond neutre trop sombre pour être
  reconnu (photo qui n'est pas un gros plan).
- **Coupé** : part d'un bord touchée par le masque > 2 % (le crochet du cintre < 1 %).
- **Couleur** : sur le fond corrigé (hors masque dilaté, sinon pourtour).
  - Dominante : écart moyen (a*, b*) > 4.
  - Éclairage mélangé : écart de chromaticité linéaire gauche / droite > 0,03. Pas en Lab :
    le dégradé de luminosité d'une fenêtre y passait pour un mélange. Pixels brûlés exclus.
- **Gros plan** = ≥ 92 % des pixels à ΔE < 20 de la médiane. Plus sûr que la teinte seule, qui
  ratait les mailles texturées. Sur un gros plan, seul le flou est contrôlé.
- Limite : un gros plan de tissu uni sans contour net ne peut pas être jugé flou.
- Lot : section « Photo(s) à refaire » en tête du résumé. Interface : calcul une fois à
  l'analyse (sur le vrai détourage, même si « ne pas détourer »), pastille rouge « ! » sur la
  vignette, encadré rouge par défaut dans le panneau, compteur « n à refaire » en en-tête.
- Seuils à revérifier sur `photos_test/` (photos de téléphone : accentuation du capteur, JPEG).

## Langues (interface et commande)

- Français par défaut, anglais au choix. `langue:` dans `config.yaml` fixe la langue de la
  commande et celle d'ouverture de l'interface. Interface : boutons FR | EN (choix retenu dans
  le navigateur). Commande : `--langue en` / `--language en`, lue avant le reste pour que
  `--help` soit traduit ; chaque option a son nom anglais (`--output`, `--preset`,
  `--no-cutout`, `--contact-sheet`).
- Textes de la page : dictionnaire `TEXTES` (fr / en, mêmes clés) dans `page.html`.
- Messages du traitement (alertes, photos à refaire, fichiers illisibles) : catalogue
  `src/resell_studio/textes.py`, avec aussi le résumé de lot, la planche, l'aide de la commande et
  les erreurs de `config.yaml`. Un `Texte` est une chaîne française ordinaire (les tests et le
  code qui ne traduisent pas la voient en français) qui garde sa clé et ses paramètres ;
  `traduire(texte, langue)` la rend dans l'autre langue (API : `?langue=`). Paramètres
  traduisibles : `Mot` (côté, couleur, oui / non…) et `Texte` imbriqué.
- **Tout nouveau message montré à l'utilisateur passe par `Texte("cle", …)` avec ses deux
  versions dans `TEXTES`** ; `tests/test_textes.py` vérifie les clés et les paramètres.

## Structure

```
src/resell_studio/
  commande.py      commande `resell-studio` / `python -m resell_studio` (traitement d'un dossier)
  config.py        emplacement, création et vérification de config.yaml (table CLES)
  config_modele.yaml  modèle copié comme config.yaml de l'utilisateur au premier lancement
  reglages.py      tous les paramètres et leurs valeurs par défaut, avec leur raison d'être
  textes.py        catalogue des messages montrés à l'utilisateur (fr / en)
  traitement/      fichiers, lumiere, detourage, cadrage, controle, pipeline, lot, planche
  interface/       fenetre.py (application, `python -m resell_studio.interface`), intro.html
                   (ouverture animée), application.py (crée le .app), serveur.py (FastAPI),
                   atelier.py (session), page.html, icone.png
tests/             tests pytest (aucune photo réelle dans le dépôt)
outils/            mise au point : photos_synthese.py, etalonner_controle.py, comparer_modeles.py
docs/              images du README
installer.command  double-clic (Mac) : crée .venv, installe tout et crée « Resell Studio.app »
README.md          page GitHub et mode d'emploi complet, en anglais (un seul README)
CHANGELOG.md       changements par version (à compléter à chaque version, en anglais)
SECURITY.md        signaler une faille en privé, ce qui est concerné
AGENTS.md          ce fichier : contraintes, décisions et conventions (CLAUDE.md l'importe)
.github/           modèles de pull request et d'issue (avertissement vie privée sur les photos),
                   workflows/tests.yml (tests sur GitHub Actions, macOS)
photos_test/       vraies photos de référence, locales seulement (ignorées par git)
```

## Environnement

```
./installer.command        # ou à la main :
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"     # dépendances dans pyproject.toml
.venv/bin/pytest
.venv/bin/resell-studio photos_test --sortie pretes --planche       # lot + planche avant / après
.venv/bin/python -m resell_studio.interface                         # fenêtre de l'application
.venv/bin/python -m resell_studio.interface.serveur                 # même interface, dans le navigateur
.venv/bin/python outils/photos_synthese.py                   # photos de synthèse (series/, defauts/)
.venv/bin/python outils/etalonner_controle.py photos_synthese/defauts
.venv/bin/python outils/comparer_modeles.py photos_test pretes
```

Machine de développement : Mac Intel. `llvmlite` / `numba` sont épinglés (sur Mac Intel
seulement) car les versions récentes n'ont pas de paquet précompilé pour cette architecture.

## Historique des étapes

Chaque étape a été validée par l'utilisateur avant de passer à la suivante.

1. **Pipeline de base** : chargement (JPEG, PNG, HEIC), orientation EXIF, balance des blancs,
   exposition / contraste, export JPEG haute qualité.
2. **Détourage** : séparation vêtement + cintre du fond avec rembg, puis pose sur un fond uni
   (couleur configurable), avec une ombre douce optionnelle pour éviter l'effet « collé ».
3. **Cadrage** : format identique pour toutes les photos (portrait 3:4 par défaut), vêtement
   centré, marges constantes, même échelle relative.
4. **Traitement par lot** : un dossier en entrée → dossier de sortie, rapport des photos traitées et
   des photos en échec ou douteuses.
5. **Interface** : page locale dans le navigateur, glisser-déposer, réglages avec aperçu,
   avant / après, option par photo, zip.
6. **Fiabiliser** : cas limites (EXIF, HEIC, très petite / énorme image, PNG transparent,
   fichiers corrompus), mesure et optimisation du temps, README. Reste à faire dès que
   `photos_test/` existe : non-régression sur les vraies photos.
7. **Contrôle qualité** : flou, trop sombre, vêtement coupé, dominante / éclairage mélangé,
   avec badge et conseil pour refaire la photo.
8. **Ouverture au public** : nom neutre (resell-studio), un seul paquet, outils de mise au
   point, README anglais, licence MIT (AGPL-3.0 depuis la 1.1.1).
9. **Application Mac** : fenêtre intégrée (pywebview) au lieu du navigateur + Terminal.
10. **Ouverture animée** : animation de lancement (nom, accroche, signature) qui masque le
    démarrage du serveur ; interface qui entre en douceur.
11. **Revue et publication de la 1.0.0** (28 novembre 2026) : revue de code et de sécurité,
    serveur limité à 127.0.0.1 (nom d'hôte et origine vérifiés), lanceur en `python -P`, test
    « 100 % local » (réseau coupé pendant toute la suite), CHANGELOG, SECURITY, modèles
    d'issue et de pull request. Publiée sur https://github.com/itsroffa/resell-studio.

## Après la 1.0.0 : pistes écartées et suites prévues

**Écarté, ne pas reproposer sans élément nouveau :**

- **Décoder chaque photo une seule fois** (`pipeline.photos_corrigees` la lit deux fois) : le
  2e décodage est déjà caché derrière le calcul du modèle, et garder les photos entre les deux
  passages coûte ≈ 9 Mo chacune (450 Mo pour 50 photos). Mesurer sur une version réduite
  changerait la correction de lumière.
- **Ne pas refaire `detourer()` dans `atelier._analyser`** : ≈ 0,7 s sur ≈ 15 s par photo, et
  le contrôle doit voir le vrai masque même quand la photo est marquée « ne pas détourer ».
- **Exporter le zip en parallèle** : ≈ 1 Go de mémoire en plus, risqué sur un Mac 8 Go.
- **Empaqueter une vraie `.app`** (py2app, PyInstaller) : plusieurs centaines de Mo et une
  signature Apple payante, pour remplacer l'icône de Python dans le dialogue de fermeture.
  À reprendre seulement si l'outil vise des gens qui ne connaissent pas Python.
- **Supprimer le mode navigateur** (`python -m resell_studio.interface.serveur`) : il sert de
  secours sur Linux et Windows et pour le développement.

**Fait après la 1.0.0 :**

1. **Fait** (28 novembre 2026) : tests sur GitHub Actions, macOS (`.github/workflows/tests.yml`),
   à chaque push sur main et chaque pull request ; 153 tests en ≈ 1 min 40, installation comprise.
2. **Fait** (28 novembre 2026) : tests sur Linux et Windows aussi (151 réussis, 2 propres au Mac
   ignorés). README : installation et usage en ligne de commande et dans le navigateur ;
   systèmes déclarés dans `pyproject.toml`. Pas encore essayé : la fenêtre pywebview sur ces
   systèmes (Edge WebView2 sous Windows, GTK ou Qt à installer sous Linux).
3. **Fait** (28 novembre 2026) : réglages personnels hors du dossier du projet (voir
   « Utilisation au quotidien »). Remplacer le dossier ne perd plus `config.yaml`, et `git pull`
   n'entre plus en conflit avec lui.

**Backlog : les issues GitHub** (https://github.com/itsroffa/resell-studio/issues), plus cette
liste. Une idée ou un bug → une issue, en anglais (le dépôt est public). Étiquettes : `bug`,
`enhancement`, `documentation`, `good first issue`, `help wanted`, et `waiting for users` (à faire
seulement si des utilisateurs le demandent). Écrire « Fixes #7 » dans une pull request ferme
l'issue à la fusion. Ici ne restent que les décisions et les pistes écartées.

**Licence :** AGPL-3.0 ou ultérieure depuis la 1.1.1 (29 novembre 2026), pour qu'aucune version
modifiée ne puisse être fermée ni vendue comme service en ligne sans publier son code. Le dépôt
a été recréé à cette occasion, sans l'historique MIT : les versions 1.0.0 et 1.1.0 avaient été
publiées sous MIT, et deux forks publics en gardent une copie (sous MIT, définitivement). Le nom
« Resell Studio » n'est pas couvert par la licence (README, section License).

**Publication :** les tags publiés sont figés. Une correction devient une version suivante :
numéro dans `pyproject.toml` et `__init__.py`, section dans `CHANGELOG.md`, tag, push,
`gh release create`.

## Conventions

- Code et commentaires en français ou anglais. Messages utilisateur en français ou en anglais
  (voir « Langues »). Les outils de mise au point (`outils/`) restent en français.
- Chaque étape du pipeline est une fonction pure (image en entrée → image en sortie),
  testable isolément.
- Paramètres réglables regroupés dans `reglages.py` (valeurs par défaut) ; ceux que l'utilisateur
  règle au quotidien sont exposés dans `config.yaml` (table `CLES` de `config.py`).
