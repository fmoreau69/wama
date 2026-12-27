
#: ── ROUTAGE nature → backend : LA déclaration que la chaîne de génération COMPOSE ─────────
#: (marche B1, 2026-09-02 — cadrage Fabien ROADMAP §23.5 : « composition DÉCLARÉE des
#: backends EXISTANTS », étage 2 ; un backend N'EST PAS une fonction du catalogue data.)
#:
#: CONTRAT COMMUN (normalisé le même jour — chaque signature l'honore) :
#:     callable(input_path, output_path, output_format, options=dict, progress_callback=fn)
#: `options` = valeurs EFFECTIVES lues des colonnes (modèle événementiel §23.2quater) ;
#: `progress_callback` accepté partout (ignoré par les conversions quasi instantanées).
#: Un moteur peut RENDRE une phrase (ce qu'il a fait et mesuré) : la tâche la dit dans la console de
#: l'élément (2026-12-27, objets 3D).
#: `kept=[[début, fin], …]` (vidéo, audio — les natures qui ont un axe de temps) : les plages de
#: la source que la card GARDE (`ProcessSpec.cut_inputs`, `TaskContext.kept_ranges`) ; le moteur
#: les taille dans sa propre commande (`media_cut.cut_graph`). Passé seulement quand la card
#: masque quelque chose (2026-11-29, `ROUTE §10.7.14 ⑱`).
#:
#: Chemins EN CHAÎNES (pas d'imports) : la déclaration se lit sans rien charger (extracteur
#: de manifeste), et la jumelle qui copie `backends/` résout vers SES copies via son propre
#: chemin de paquet (le composeur remplace le préfixe d'app).
ROUTES = {
    'image':    'backends.image_backend.convert_image',
    'video':    'backends.video_backend.convert_video',
    'audio':    'backends.audio_backend.convert_audio',
    'document': 'backends.document_backend.convert_document',
    'archive':  'backends.archive_backend.convert_archive',
    '3d':       'backends.object3d_backend.convert_object3d',
}
