"""Surfaces de l'anonymizer — DÉCLARÉES, servies par les vues communes (`common/surface_views`).

La page de correction des détections suit la NATURE du média (décision de Fabien, 2026-11-15 :
« la page d'édition suit simplement la nature du fichier traité », sans onglet) — une surface par
nature, chacune réservée à la sienne (`Surface.only`) : la card n'en propose qu'une.

`review` (2026-10-10, 1ʳᵉ surface du chantier SURFACES) : corriger les détections d'une IMAGE —
ajouter une zone oubliée (un visage, une plaque), retirer une fausse alerte. Les corrections
vivent à part du document du détecteur (`Media.detection_corrections`, décision de Fabien) et le
Floutage les surveille : enregistrer le périme, « Appliquer » le rejoue.

`review_video` (2026-11-15) : les mêmes gestes sur une VIDÉO, image par image — la même brique
des zones, posée sur l'axe partagé, et le transport commun (lecture, sauts, pas d'une image). Une
correction porte l'indice de l'image où elle est faite (`i`), que le floutage relit
(`detections.apply_corrections`). Retirer ou rétablir un objet DÉTECTÉ vaut d'office pour toute
la séquence (`detections.object_chain`, demandé par la route commune `?only=chain`) : un retrait
par image, la même couche de corrections.

Un objet NON détecté se DÉSIGNE d'un clic (2026-11-16, brique `object_tracking`) : la boucle
commune `playhead_follow` le suit par le module de suivi de SAM3 (`tasks.live_track_task`,
`common/services/object_tracking`), sur toute la séquence d'une vidéo ou sur la seule image, et
PROPOSE ses zones — acceptées, elles entrent dans la même couche de corrections.

Les RÉGLAGES du floutage sur la page (2026-11-29, `ROADMAP §17quater` étape 5, décision de Fabien :
« tout réglage d'un process rapide réglable dans la page d'édition ») : la brique commune
`item_settings`, au volet, montre les réglages qui ne périment QUE l'étape que la page rejoue
(`BLUR_SETTINGS`, lus du schéma) — ce qu'on floute, les seuils, la plage de profondeur, le rendu.
Écrits par la route commune des réglages, comme la ⚙ ; « Appliquer » rejoue le floutage.
"""
from wama.anonymizer.utils.media_utils import sane_classes
from wama.common.surfaces import BrickSlot, Surface, register_surface

#: Plafonds de validation : une correction est un geste humain, pas un flux.
MAX_CORRECTIONS = 20000


def _box(value):
    box = [float(v) for v in value]
    if len(box) != 4 or box[2] <= box[0] or box[3] <= box[1]:
        raise ValueError(f"zone invalide : {value}")
    return [round(v, 1) for v in box]


def validate_corrections(value) -> dict:
    """La couche de corrections assainie — `{added: [{i, box, label}], removed: [{i, box}]}`."""
    if not isinstance(value, dict):
        raise ValueError("corrections : un objet est attendu")
    added = [{'i': int(a.get('i', 0)), 'box': _box(a['box']),
              'label': str(a.get('label') or 'face')[:64]} for a in value.get('added') or []]
    removed = [{'i': int(r.get('i', 0)), 'box': _box(r['box'])} for r in value.get('removed') or []]
    if len(added) + len(removed) > MAX_CORRECTIONS:
        raise ValueError(f"corrections : plus de {MAX_CORRECTIONS} gestes")
    return {'added': added, 'removed': removed} if (added or removed) else {}


#: Les routes de geste du SUIVI d'un objet désigné (`views.track_cursor`, `track_results`) — ce
#: que la brique `object_tracking` appelle sans les connaître.
TRACKING_ROUTES = {'track_cursor': 'track_cursor', 'track_results': 'track_results'}

#: Sous « Inverser », une zone ajoutée est ce qui RESTE NET : le geste fait le contraire de d'habitude, la page le dit.
def _tracking_options(where=''):
    return {'notice': {'setting': 'blur_invert', 'text':
                       "« Inverser » est activé : l'objet ajouté RESTERA NET. Pour flouter un objet net, retirer "
                       f"sa zone (✕){where}."}}


#: L'étape que la page rejoue (« Appliquer ») et les réglages qui ne périment QU'ELLE — ceux qui se
#: règlent sur la page sans rien redétecter. Lus par l'accesseur commun de ce que chaque réglage
#: périme (`process_pipeline.declared_stales`, celui de `AppPipeline.watched_of`) : un réglage neuf
#: du floutage y entre de lui-même, un réglage qui périme aussi une autre étape n'y entre jamais.
RERUNS = 'blur'


def _settings_staling_only(process: str) -> tuple:
    from wama.common.services.process_pipeline import declared_stales
    stales = declared_stales('anonymizer')
    elsewhere = {name for key, names in stales.items() if key != process for name in names}
    return tuple(name for name in stales.get(process, ()) if name not in elsewhere)


BLUR_SETTINGS = _settings_staling_only(RERUNS)
#: L'emplacement de ces réglages, au volet de la page — la même brique pour l'image et la vidéo.
SETTINGS_SLOT = BrickSlot('settings', 'item_settings', 0, 0, 1, 14,
                          {'title': 'Réglages du floutage'}, zone='panel')


def _offered_classes(media) -> list:
    """Les classes que la page propose pour une zone ajoutée (`WamaDetections.labelChoices`) :
    les DEMANDÉES — en mode Classes seulement ; en mode Description « face » ne s'y proposait que
    parce que la liste gardait son défaut — puis celles que la détection a TROUVÉES, toutes sous
    leur nom COMMUN (2026-11-24 : `License_Plate` et `license plate` étaient deux propositions).
    Assainies : une ancienne sauvegarde a laissé 'false' dans des listes de classes."""
    from wama.common.utils import detections
    out = []
    asked = sane_classes(media.classes2blur) if media.target_mode == 'classes' else []
    for label in [detections.common_label(c) for c in asked] + _found_labels(media):
        if label and label not in out:
            out.append(label)
    return out


def _found_labels(media) -> list:
    """Les libellés trouvés, lus sur la sortie déclarée de la détection — la même lecture que
    « ce qu'on floute » (`AppPipeline.output_property`)."""
    from wama.common.services.process_pipeline import pipeline_of
    pipeline = pipeline_of(media)
    return pipeline.output_property(media, 'detections', 'labels') if pipeline else []


def _review_available(media) -> tuple:
    if not media.detections_file:
        return False, "Aucune détection : lancer d'abord la détection."
    return True, ''


register_surface(Surface(
    app='anonymizer', key='review', label='Corriger les détections',
    model='anonymizer.Media',
    slots=(BrickSlot('image', 'image_boxes', 0, 0, 36, 14),
           BrickSlot('objects', 'object_list', 36, 0, 12, 5),
           BrickSlot('actions', 'surface_actions', 36, 9, 12, 5),
           # Les VERSIONS des corrections (2026-11-16) : chaque enregistrement en garde une.
           BrickSlot('versions', 'revision_history', 36, 14, 12, 5),
           # Un objet NON détecté, désigné d'un clic : segmenté, proposé, accepté ou refusé — AU-DESSUS des
           # versions (2026-12-04 : en bas de page, hors de vue, Fabien ne trouvait pas le geste).
           BrickSlot('tracking', 'object_tracking', 36, 5, 12, 4, _tracking_options()),
           SETTINGS_SLOT),
    reads={'image': 'file', 'detections': 'detections_file'},
    documents=('detections',),
    edits='detection_corrections', validate=validate_corrections,
    reruns=RERUNS, available=_review_available,
    settings=BLUR_SETTINGS,
    routes=TRACKING_ROUTES,
    only={'media_type': 'image'},
    context={'classes': _offered_classes},
    # L'élément témoin des vignettes du catalogue des briques (nocturne) : une image et ses
    # détections ; `media_type` et `file_ext` sont ce que l'import de l'app poserait.
    witness={'file': '.png', 'detections_file': 'detections', 'media_type': 'image',
             'file_ext': '.png',
             # La sortie de la QUALIFICATION (2026-12-02), un document à part : les réglages que la page
             # lit sur elle (couleurs, tailles, plage de profondeur) se montrent.
             'qualified_file': 'detections:qualified', 'qualify_objects': True, 'qualify_depth': True}))

register_surface(Surface(
    app='anonymizer', key='review_video', label='Corriger les détections',
    model='anonymizer.Media',
    slots=(BrickSlot('video', 'image_boxes', 0, 0, 36, 12,
                     {'role': 'video', 'video': True, 'title': 'Vidéo et zones'}),
           # Les commandes seules : la vidéo est posée sur l'axe par la brique des zones. Celles
           # d'une correction image par image (options du transport commun, 2026-11-15) : le pas
           # d'une image, le curseur de position (la page n'a pas de ligne de temps), le son de la
           # vidéo, et la position reprise à la réouverture de la page.
           BrickSlot('transport', 'media_transport', 0, 12, 36, 2,
                     {'media': False, 'jump': 5, 'step': True, 'position': True, 'volume': True,
                      'remember': True}),
           BrickSlot('objects', 'object_list', 36, 0, 12, 5),
           BrickSlot('actions', 'surface_actions', 36, 9, 12, 5),
           BrickSlot('versions', 'revision_history', 36, 14, 12, 5),
           # Un objet NON détecté, désigné d'un clic : suivi sur toute la séquence, proposé.
           BrickSlot('tracking', 'object_tracking', 36, 5, 12, 4, _tracking_options(', sur toute la séquence')),
           SETTINGS_SLOT),
    reads={'video': 'file', 'detections': 'detections_file'},
    documents=('detections',),
    edits='detection_corrections', validate=validate_corrections,
    reruns=RERUNS, available=_review_available,
    settings=BLUR_SETTINGS,
    routes=TRACKING_ROUTES,
    only={'media_type': 'video'},
    # `chain_gap` : le trou qu'un objet franchit d'une détection à la suivante quand un geste vaut
    # pour toute la séquence — le réglage d'interpolation de la card, celui que lit le floutage.
    context={'classes': _offered_classes, 'chain_gap': 'max_interpolation_frames'},
    # Le témoin des vignettes : la mire du harnais et ses détections, image par image.
    witness={'file': '.mp4', 'detections_file': 'detections', 'media_type': 'video',
             'file_ext': '.mp4',
             # La sortie de la qualification (2026-12-02), comme pour l'image.
             'qualified_file': 'detections:qualified', 'qualify_objects': True, 'qualify_depth': True}))
