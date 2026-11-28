"""Textes montrés à l'utilisateur, en français (langue de référence) et en anglais.

Un `Texte` est une chaîne française ordinaire : le traitement, la commande et les tests
l'utilisent telle quelle. Il garde sa clé et ses paramètres, ce qui permet à l'interface
de l'afficher dans la langue choisie avec `traduire`.
"""

LANGUES = ("fr", "en")
# Séparateur des listes de messages (alertes d'une même photo).
SEPARATEURS = {"fr": " ; ", "en": "; "}


class Mot(str):
    """Paramètre qui se traduit lui aussi (un côté de la photo, une couleur…)."""


class Texte(str):
    def __new__(cls, cle: str, /, **params):
        objet = super().__new__(cls, _rendre(cle, "fr", params))
        objet.cle, objet.params = cle, params
        return objet

    def __reduce__(self):  # copie et sérialisation : garder la clé
        return (_recreer, (self.cle, self.params))


def _recreer(cle, params):
    return Texte(cle, **params)


def traduire(texte: str, langue: str) -> str:
    """Le texte dans la langue demandée (un texte ordinaire reste tel quel)."""
    if isinstance(texte, Texte) and langue in LANGUES:
        return _rendre(texte.cle, langue, texte.params)
    return str(texte)


def message_de(erreur: Exception) -> str:
    """Message d'une erreur, traduisible s'il vient du catalogue."""
    if erreur.args and isinstance(erreur.args[0], Texte):
        return erreur.args[0]
    return str(erreur) or type(erreur).__name__


def _rendre(cle: str, langue: str, params: dict) -> str:
    i = LANGUES.index(langue)
    valeurs = {}
    for nom, v in params.items():
        if isinstance(v, Mot):
            v = MOTS[v][i]
        elif isinstance(v, Texte):  # message dans un message (résumé reprenant un défaut…)
            v = _rendre(v.cle, langue, v.params)
        elif isinstance(v, (list, tuple)):
            v = (" et " if langue == "fr" else " and ").join(MOTS[m][i] if isinstance(m, Mot) else str(m) for m in v)
        valeurs[nom] = v
    return TEXTES[cle][i].format(**valeurs)


MOTS = {
    "haut": ("en haut", "at the top"),
    "bas": ("en bas", "at the bottom"),
    "gauche": ("à gauche", "on the left"),
    "droite": ("à droite", "on the right"),
    "jaune": ("le jaune", "yellow"),
    "bleu": ("le bleu", "blue"),
    "rose": ("le rose", "pink"),
    "vert": ("le vert", "green"),
    "oui": ("oui", "yes"),
    "non": ("non", "no"),
    "blanc": ("blanc", "white"),
    "gris_clair": ("gris_clair", "light grey"),
    "beige": ("beige", "beige"),
    "precis": ("precis", "precise"),
    "rapide": ("rapide", "fast"),
}

_REFAIRE_FR = "Pour la refaire : "
_REFAIRE_EN = "To retake it: "

TEXTES = {
    # --- lumière (étape 1) ---
    "fond_colore": (
        "fond très coloré ou pas de fond, correction réduite",
        "very colourful background or no background, correction reduced",
    ),
    "gros_plan_lumiere": (
        "aucun fond distinct du vêtement (gros plan ?), photo laissée telle quelle",
        "no background distinct from the garment (close-up?), photo left as is",
    ),
    "pas_de_fond_clair": (
        "pas de fond clair identifié, correction peu fiable",
        "no light background found, correction unreliable",
    ),
    "balance_reprise": (
        "pas de fond fiable, balance des blancs reprise de {nom}",
        "no reliable background, white balance taken from {nom}",
    ),
    "aucun_fond": (
        "aucun fond mesurable, photo laissée telle quelle",
        "no measurable background, photo left as is",
    ),
    "dominante_plafonnee": (
        "dominante très forte, correction plafonnée",
        "very strong colour cast, correction capped",
    ),
    "exposition_plafonnee": (
        "exposition hors limites, correction plafonnée",
        "exposure out of range, correction capped",
    ),
    "blancs_brules": (
        "blancs déjà brûlés à la prise de vue, pas d'assombrissement",
        "whites already blown out when shot, not darkened",
    ),
    # --- détourage (étape 2) ---
    "pas_de_fond_visible": (
        "pas de fond visible (gros plan ?), photo laissée sans détourage",
        "no background visible (close-up?), photo not cut out",
    ),
    "remplit_le_cadre": (
        "le vêtement remplit le cadre (gros plan ?), photo laissée sans détourage",
        "the garment fills the frame (close-up?), photo not cut out",
    ),
    "masque_petit": ("masque trop petit", "mask too small"),
    "masque_grand": ("presque rien n'a été détouré", "almost nothing was cut out"),
    "masque_troue": ("masque troué", "mask has holes"),
    "contours_incertains": ("contours incertains", "uncertain edges"),
    "clair_sur_clair": ("vêtement clair sur fond clair", "light garment on a light background"),
    "fond_eclairci": ("fond d'origine simplement éclairci", "original background simply brightened"),
    "fond_pas_neutre": (
        "fond d'origine ni clair ni neutre, photo laissée telle quelle",
        "original background neither light nor neutral, photo left as is",
    ),
    # --- cadrage (étape 3) ---
    "format_coupe": (
        "le format coupe une partie de l'article",
        "the format crops part of the item",
    ),
    "echelle_propre": (
        "article bien plus grand que le reste de la série : cadré à sa propre échelle",
        "item much larger than the rest of the series: framed at its own scale",
    ),
    # --- export et lot (étapes 3, 4, 6) ---
    "petite_photo": (
        "petite photo ({largeur}×{hauteur} px) : agrandie, elle sera peu nette",
        "small photo ({largeur}×{hauteur} px): enlarged, it will look soft",
    ),
    "qualite_abaissee": (
        "qualité JPEG abaissée à {qualite} pour rester sous {ko} Ko",
        "JPEG quality lowered to {qualite} to stay under {ko} KB",
    ),
    "ecraserait_original": (
        "{nom} est une photo d'origine : elle ne sera pas écrasée",
        "{nom} is an original photo: it will not be overwritten",
    ),
    # --- fichiers illisibles (étape 6) ---
    "fichier_vide": ("fichier vide (copie interrompue ?)", "empty file (interrupted copy?)"),
    "trop_grande": (
        "image trop grande (plus de {mpx} mégapixels)",
        "image too large (more than {mpx} megapixels)",
    ),
    "pas_une_image": (
        "ce fichier n'est pas une image reconnue (formats acceptés : JPEG, PNG, HEIC, WebP, TIFF)",
        "this file is not a recognised image (accepted formats: JPEG, PNG, HEIC, WebP, TIFF)",
    ),
    "memoire": (
        "image trop grande pour la mémoire disponible",
        "image too large for the available memory",
    ),
    "incomplete": (
        "image incomplète (fichier coupé, copie interrompue ?)",
        "incomplete image (truncated file, interrupted copy?)",
    ),
    "abimee": (
        "image abîmée, impossible à lire ({detail})",
        "damaged image, cannot be read ({detail})",
    ),
    "trop_petite": (
        "image trop petite ({largeur}×{hauteur} px) : il faut au moins {minimum} px de côté",
        "image too small ({largeur}×{hauteur} px): at least {minimum} px per side is needed",
    ),
    # --- réglages (config.yaml) ---
    "choix_inconnu": (
        "{cle} : « {valeur} » inconnu (possibles : {possibles})",
        "{cle}: “{valeur}” unknown (possible values: {possibles})",
    ),
    "pas_un_nombre": (
        "{cle} : « {valeur} » doit être un nombre entre {mini} et {maxi}",
        "{cle}: “{valeur}” must be a number between {mini} and {maxi}",
    ),
    "pas_oui_non": ("{cle} : « {valeur} » doit valoir true ou false", "{cle}: “{valeur}” must be true or false"),
    "format_guillemets": (
        '{cle} : mettre le format entre guillemets, par exemple "3:4"',
        '{cle}: put the format in quotes, for example "3:4"',
    ),
    "suffixe_invalide": (
        "suffixe : « {valeur} » invalide (de 1 à 30 caractères : lettres sans accent, chiffres, - ou _)",
        "suffixe: “{valeur}” is invalid (1 to 30 characters: unaccented letters, digits, - or _)",
    ),
    "config_introuvable": ("fichier de réglages introuvable : {chemin}", "settings file not found: {chemin}"),
    "config_illisible": ("{chemin} illisible : {detail}", "{chemin} unreadable: {detail}"),
    "config_sans_prereglages": (
        "{chemin} : section « prereglages » absente ou vide",
        "{chemin}: “prereglages” section missing or empty",
    ),
    "prereglage_inconnu": (
        "préréglage « {nom} » inconnu (possibles : {possibles})",
        "preset “{nom}” unknown (possible values: {possibles})",
    ),
    "reglage_inconnu": (
        "{section} : réglage « {cle} » inconnu (possibles : {possibles})",
        "{section}: setting “{cle}” unknown (possible values: {possibles})",
    ),
    "section_invalide": (
        "{section} : doit contenir des réglages sous la forme « clé: valeur »",
        "{section}: must contain settings written as “key: value”",
    ),
    # --- interface ---
    "zip_en_cours": ("des photos sont encore en cours de détourage", "some photos are still being cut out"),
    "aucun_port_libre": ("aucun port libre entre {debut} et {fin}", "no free port between {debut} and {fin}"),
    "serveur_pas_demarre": ("le serveur local n'a pas démarré", "the local server did not start"),
    "ouvrir_reglages": ("Modifier les réglages", "Edit settings"),
    # --- ouverture animée de l'application ---
    "intro_mot_1": ("Lumière.", "Light."),
    "intro_mot_2": ("Fond.", "Background."),
    "intro_mot_3": ("Cadrage.", "Frame."),
    "intro_par": ("par", "by"),
    # --- fenêtre de l'application (dialogues et menus natifs) ---
    "fenetre_quitter_confirmation": (
        "Quitter Resell Studio ? Les photos déposées ne sont pas gardées : pense à télécharger le zip.",
        "Quit Resell Studio? Dropped photos are not kept: download the zip first.",
    ),
    "fenetre_quitter": ("Quitter", "Quit"),
    "fenetre_annuler": ("Annuler", "Cancel"),
    "fenetre_enregistrer": ("Enregistrer", "Save"),
    "fenetre_a_propos": ("À propos de", "About"),
    "fenetre_presentation": ("Présentation", "View"),
    "fenetre_edition": ("Édition", "Edit"),
    "fenetre_masquer": ("Masquer", "Hide"),
    "fenetre_masquer_autres": ("Masquer les autres", "Hide Others"),
    "fenetre_tout_afficher": ("Tout afficher", "Show All"),
    "fenetre_plein_ecran": ("Passer en plein écran", "Enter Full Screen"),
    "fenetre_couper": ("Couper", "Cut"),
    "fenetre_copier": ("Copier", "Copy"),
    "fenetre_coller": ("Coller", "Paste"),
    "fenetre_tout_selectionner": ("Tout sélectionner", "Select All"),
    # --- commande python -m resell_studio ---
    "aide_description": (
        "Prépare un dossier de photos de vêtements pour les annonces (Vinted, Leboncoin…).",
        "Prepares a folder of clothing photos for online listings (Vinted, eBay…).",
    ),
    "aide_entree": ("dossier des photos brutes (sous-dossiers compris)", "folder of raw photos (subfolders included)"),
    "aide_sortie": ("dossier des photos prêtes (défaut : pretes/)", "folder for the finished photos (default: pretes/)"),
    "aide_prereglage": ("nom d'un préréglage de config.yaml", "name of a preset from config.yaml"),
    "aide_config": ("fichier de réglages (défaut : {chemin})", "settings file (default: {chemin})"),
    "aide_ne_pas_detourer": (
        "noms de fichiers (jokers acceptés, ex. 'etiquette*') à laisser sans détourage",
        "file names (wildcards allowed, e.g. 'label*') to leave without cut-out",
    ),
    "aide_planche": ("planche avant / après dans la sortie ({fichier})", "before / after contact sheet in the output ({fichier})"),
    "aide_langue": (
        "langue des messages : fr ou en (défaut : celle de config.yaml)",
        "language of the messages: fr or en (default: the one in config.yaml)",
    ),
    "erreur_reglages": ("Réglages ({chemin}) : {erreur}", "Settings ({chemin}): {erreur}"),
    "dossier_introuvable": ("Dossier introuvable : {dossier}", "Folder not found: {dossier}"),
    "aucune_photo_dans": ("Aucune photo trouvée dans {dossier}/", "No photos found in {dossier}/"),
    "planche_controle": ("Planche de contrôle : {chemin}", "Contact sheet: {chemin}"),
    "description_reglages": (
        "Préréglage « {nom} » ({chemin}) : fond {fond}, format {format} ({largeur}×{hauteur}), "
        "marge {marge}, ombre {ombre}, netteté {nettete}, luminosité {luminosite} IL, "
        "contraste {contraste}, détourage {vitesse}",
        "Preset “{nom}” ({chemin}): background {fond}, format {format} ({largeur}×{hauteur}), "
        "margin {marge}, shadow {ombre}, sharpness {nettete}, brightness {luminosite} EV, "
        "contrast {contraste}, cut-out {vitesse}",
    ),
    # --- résumé de fin de lot et planche ---
    "resume_termine": (
        "Terminé en {duree} : {n} photo(s) prête(s) dans {sortie}/",
        "Done in {duree}: {n} photo(s) ready in {sortie}/",
    ),
    "resume_a_refaire": ("  ✗ Photo(s) à refaire ({n}) :", "  ✗ Photo(s) to retake ({n}):"),
    "resume_defaut": ("      {source} — {titre} : {message}", "      {source} — {titre}: {message}"),
    "resume_detourees": ("  ✓ {n} détourée(s)", "  ✓ {n} cut out"),
    "resume_abandons": ("  ⚠ Détourage abandonné pour {n} photo(s) :", "  ⚠ Cut-out abandoned for {n} photo(s):"),
    "resume_ligne": ("      {source} : {texte}", "      {source}: {texte}"),
    "resume_gros_plans": (
        "  • {n} gros plan(s) laissé(s) sans détourage : {noms}",
        "  • {n} close-up(s) left without cut-out: {noms}",
    ),
    "resume_demandees": ("  • {n} sans détourage à ta demande : {noms}", "  • {n} not cut out at your request: {noms}"),
    "resume_a_verifier": ("  ⚠ À vérifier ({n}) :", "  ⚠ To check ({n}):"),
    "resume_echecs": ("  ✗ {n} photo(s) non traitée(s) :", "  ✗ {n} photo(s) not processed:"),
    "planche_avant": ("AVANT", "BEFORE"),
    "planche_apres": ("APRÈS", "AFTER"),
    "planche_a_refaire": ("À REFAIRE : {titres}", "RETAKE: {titres}"),
    "poids_ko": ("{n} Ko", "{n} KB"),
    "methode_detourage": ("détourage", "cut-out"),
    "methode_eclaircissement": ("éclaircissement", "background brightened"),
    "methode_aucun": ("aucun", "none"),
    "methode_gros_plan": ("gros plan", "close-up"),
    "methode_demande": ("sans détourage (demandé)", "no cut-out (requested)"),
    "defaut_texte": ("{titre} : {message}", "{titre}: {message}"),
    # --- photos à refaire (étape 7) ---
    "flou_titre": ("Photo floue", "Blurry photo"),
    "flou": (
        "les contours du vêtement sont flous (mise au point ratée ou téléphone qui a bougé). "
        + _REFAIRE_FR
        + "tiens le téléphone à deux mains ou pose-le, touche l'écran sur le vêtement pour faire "
        "la mise au point, et photographie près d'une fenêtre : avec plus de lumière, la photo "
        "est prise plus vite et ne bouge pas.",
        "the garment's edges are blurry (missed focus or the phone moved). "
        + _REFAIRE_EN
        + "hold the phone with both hands or rest it on something, tap the screen on the garment "
        "to focus, and shoot near a window: with more light, the photo is taken faster and "
        "doesn't shake.",
    ),
    "sombre_titre": ("Photo trop sombre", "Photo too dark"),
    "sombre": (
        "la photo manquait beaucoup de lumière ; l'éclaircir fait apparaître du grain et ternit "
        "les couleurs. "
        + _REFAIRE_FR
        + "photographie en journée, face à une fenêtre (la fenêtre derrière toi, jamais en "
        "contre-jour), sans lampe allumée.",
        "the photo lacked a lot of light; brightening it brings out grain and dulls the colours. "
        + _REFAIRE_EN
        + "shoot during the day, facing a window (the window behind you, never against the "
        "light), with no lamp on.",
    ),
    "coupe_titre": ("Vêtement coupé", "Garment cut off"),
    "coupe": (
        "le vêtement touche le bord de la photo {cotes} : une partie manque. "
        + _REFAIRE_FR
        + "recule d'un pas pour que tout le vêtement tienne dans la photo, avec un peu de fond "
        "tout autour.",
        "the garment touches the edge of the photo {cotes}: part of it is missing. "
        + _REFAIRE_EN
        + "step back so the whole garment fits in the photo, with a little background all around.",
    ),
    "dominante_titre": ("Couleur faussée", "Colour cast"),
    "dominante": (
        "le fond tire encore sur {teinte} après correction : la lumière était trop colorée "
        "(lampe) ou le fond n'est ni blanc ni gris, et la couleur du vêtement est sans doute "
        "fausse elle aussi. "
        + _REFAIRE_FR
        + "photographie sur un fond blanc ou gris clair, à la lumière du jour, lampes éteintes.",
        "the background still leans towards {teinte} after correction: the light was too "
        "coloured (lamp) or the background is neither white nor grey, so the garment's colour "
        "is probably off too. "
        + _REFAIRE_EN
        + "shoot on a white or light grey background, in daylight, with the lamps off.",
    ),
    "melange_titre": ("Éclairage mélangé", "Mixed lighting"),
    "melange": (
        "la gauche de la photo tire sur {gauche} et la droite sur {droite} : deux lumières "
        "différentes (fenêtre et lampe) se mélangent, impossible à corriger partout. "
        + _REFAIRE_FR
        + "éteins les lampes et garde seulement la lumière de la fenêtre.",
        "the left of the photo leans towards {gauche} and the right towards {droite}: two "
        "different lights (window and lamp) are mixing, which can't be corrected everywhere. "
        + _REFAIRE_EN
        + "switch off the lamps and keep only the window light.",
    ),
}
