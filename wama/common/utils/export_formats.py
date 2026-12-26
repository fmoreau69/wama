"""
Vocabulaire COMMUN des formats de TÉLÉCHARGEMENT — libellé, icône et regroupement.

Pendant d'`output_formats.py`, mais pour l'autre bout de la chaîne : `output_formats` sert les
apps **early-binding** (le format est un réglage AVANT génération, donc un `Param` de schéma) ;
ce module-ci sert les apps **late-binding**, où le format est choisi AU TÉLÉCHARGEMENT et rendu
par le split-button de `WAMA_APP_CONVENTIONS §6.3`.

POURQUOI CE MODULE EXISTE (mesuré le 2026-08-23). Des six boutons d'action d'une card, ⬇ était le
SEUL sans brique — et le seul encore divergent : trois apps écrivaient leur dropdown à la main
(describer, reader, transcriber) et deux rendaient un `<button>`+JS là où leur PROPRE déclaration
disait « lien » (anonymizer, imager). La doctrine, elle, était écrite depuis longtemps (§6.3) et
la déclaration `export_binding` était JUSTE sur 10 apps sur 10. Ce qui manquait n'était donc ni
la règle ni la donnée : c'était le morceau de code qui les relie.

Le relevé des trois dropdowns écrits à la main a montré des icônes et libellés **identiques** pour
les formats partagés — la table ci-dessous ne tranche donc aucun arbitrage, elle constate.

⚠ RENOMMAGE DU 2026-08-30 (question de Fabien : « je vois encore un nom de fonction en français »).
`VOCABULAIRE` / `entree` / `entrees` / `entrees_pour_app` et les clés de payload `valeur`/`icone`/
`groupe`/`separateur` sont passés à l'anglais. Ce module est IMPORTÉ et son tag est lu dans 12
gabarits : c'est une API, donc la règle de AGENTS.md s'applique sans exception. Il avait échappé
à la passe du 29/08 parce que celle-ci visait le model_manager et le JS commun — *un renommage se
mesure sur un CRITÈRE, jamais sur la liste des fichiers qu'on avait en tête*.
"""
from __future__ import annotations

from django.utils.translation import gettext_lazy as _

# Groupes d'affichage : un SÉPARATEUR est inséré à chaque changement de groupe. C'est ainsi que
# reader et transcriber séparaient déjà « formats texte » / « documents » / « brut » — le
# regroupement REPRODUIT leur mise en forme au lieu de l'aplatir (règle : généraliser sans
# changer ce que l'utilisateur voit).
TEXT, DOCUMENT, RAW = 'text', 'document', 'raw'
#: Les PARTITIONS (2026-11-08, la partition lue du Reader) : leur propre groupe, séparé du texte.
SCORE = 'score'

_DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'

#: `mime` (2026-10-28) : le type servi au téléchargement d'UN élément (`download_response`) — les
#: trois vues d'app l'écrivaient chacune à la main.
VOCABULARY: dict[str, dict] = {
    'txt':  {'label': 'TXT',        'icon': 'fas fa-file-alt',           'group': TEXT,
             'mime': 'text/plain; charset=utf-8'},
    'md':   {'label': 'Markdown',   'icon': 'fab fa-markdown',           'group': TEXT,
             'mime': 'text/markdown; charset=utf-8'},
    'srt':  {'label': 'SRT',        'icon': 'fas fa-closed-captioning',  'group': TEXT,
             'mime': 'text/plain; charset=utf-8'},
    'vtt':  {'label': 'VTT',        'icon': 'fas fa-closed-captioning',  'group': TEXT,
             'mime': 'text/vtt; charset=utf-8'},
    'pdf':  {'label': 'PDF',        'icon': 'fas fa-file-pdf text-danger',   'group': DOCUMENT,
             'mime': 'application/pdf'},
    'docx': {'label': 'DOCX',       'icon': 'fas fa-file-word text-primary', 'group': DOCUMENT,
             'mime': _DOCX_MIME},
    'json': {'label': _('JSON brut'), 'icon': 'fas fa-code text-warning',    'group': RAW,
             'mime': 'application/json; charset=utf-8'},
    # L'ordre d'une partition : ce qu'on échange, ce qu'on joue, le texte de WAMA (2026-12-02).
    'musicxml': {'label': 'MusicXML', 'icon': 'fas fa-music text-primary', 'group': SCORE,
                 'mime': 'application/vnd.recordare.musicxml+xml'},
    'mid':  {'label': 'MIDI',       'icon': 'fas fa-music text-success', 'group': SCORE,
             'mime': 'audio/midi'},
    'abc':  {'label': 'ABC',        'icon': 'fas fa-music',              'group': SCORE,
             'mime': 'text/vnd.abc; charset=utf-8'},
}

# Ordre d'affichage stable, quel que soit l'ordre de déclaration de l'app : le premier format
# reste le format PAR DÉFAUT du bouton principal, les autres suivent le vocabulaire.
_ORDER = list(VOCABULARY)


def entry(value: str) -> dict:
    """Décrit UN format. Un format inconnu du vocabulaire reste affichable (repli neutre) —
    une app ne doit jamais perdre un bouton parce qu'elle a déclaré un format exotique."""
    v = (value or '').lower().lstrip('.')
    meta = VOCABULARY.get(v) or {'label': v.upper(), 'icon': 'fas fa-file', 'group': DOCUMENT}
    return {'value': v, **meta}


def entries(formats, available=None) -> list[dict]:
    """
    Liste ordonnée d'entrées prêtes pour `common/_download_button.html`.

    `formats`   : ce que l'app DÉCLARE (`APP_CATALOG[app]['conventions']['export_formats']`).
    `available` : restriction au niveau de l'ITEM (optionnelle) — reader n'offre `json` que si
                  l'item porte un `raw_result`. Un format déclaré mais indisponible sur CET
                  élément ne doit pas s'afficher : la déclaration dit ce que l'app sait faire,
                  l'item dit ce qu'il a.
    Chaque entrée porte `separator=True` quand elle ouvre un nouveau groupe (jamais la première).
    Des entrées DÉJÀ construites (`lot_menu`) passent telles quelles.
    """
    if isinstance(formats, (list, tuple)) and formats and isinstance(formats[0], dict):
        return list(formats)
    if isinstance(formats, str):
        formats = [f for f in formats.replace(' ', '').split(',') if f]
    wanted = [f.lower().lstrip('.') for f in (formats or [])]
    if available is not None:
        # Accepte une CHAÎNE « txt,md,pdf » : un gabarit Django ne sait pas construire une liste
        # sans contorsion (`{% with %}` refuse une expression filtrée), et exiger une property de
        # modèle pour une restriction d'affichage serait faire payer le modèle pour l'UI.
        if isinstance(available, str):
            available = [d for d in available.replace(' ', '').split(',') if d]
        allowed = {f.lower().lstrip('.') for f in available}
        wanted = [f for f in wanted if f in allowed]
    # Ordre du vocabulaire, puis les inconnus à la fin (dans l'ordre déclaré).
    known = [f for f in _ORDER if f in wanted]
    unknown = [f for f in wanted if f not in VOCABULARY]
    out, previous_group = [], None
    for f in known + unknown:
        e = entry(f)
        e['separator'] = previous_group is not None and e['group'] != previous_group
        previous_group = e['group']
        out.append(e)
    return out


def entries_for_app(app_name: str, available=None) -> list[dict]:
    """Idem, en lisant la déclaration de l'app — l'appelant n'a que son nom à donner."""
    try:
        from wama.common.app_registry import APP_CATALOG
        conv = (APP_CATALOG.get(app_name, {}) or {}).get('conventions', {}) or {}
    except Exception:
        return []
    return entries(conv.get('export_formats') or (), available)


#: Les formats déclarés qu'un élément NE PEUT PAS rendre : `{app: (élément) -> formats}` — le
#: `json` du reader suppose un `raw_result`. Déclaré par l'app (`register_export_missing`), lu
#: par le bouton ⬇ de la card ET par la visionneuse : la règle vivait dans le gabarit de la
#: card seul (2026-10-13), la visionneuse l'aurait ignorée. Par ce qui MANQUE, pour ne jamais
#: recopier la liste déclarée.
_MISSING: dict = {}


def register_export_missing(app_name: str, missing) -> None:
    """`missing` : `(élément) -> itérable des formats déclarés` que CET élément n'a pas."""
    _MISSING[app_name] = missing


def available_formats(app_name: str, item):
    """Les formats déclarés que `item` peut rendre, ou None (= tous ceux que l'app déclare)."""
    missing = _MISSING.get(app_name)
    if missing is None or item is None:
        return None
    absent = {f.lower() for f in missing(item)}
    return [e['value'] for e in entries_for_app(app_name) if e['value'] not in absent]


def requested_format(app_name: str, query) -> str:
    """Le format DEMANDÉ à un téléchargement d'une app late-binding, lu dans la query du bouton ⬇
    commun (`?format=`) et borné aux formats que l'app DÉCLARE ; absent ou inconnu → le premier
    déclaré (celui du bouton principal). `''` pour une app qui ne déclare aucun format.

    `?fmt=` reste lu : c'était la graphie des menus de LOT, écrits à la main par app jusqu'au
    2026-10-02 (les deux autres niveaux, card et barre de file, disaient déjà `format`) — un lien
    gardé en favori ou une page ouverte avant le rechargement ne doit pas retomber sur le défaut.
    """
    declared = [e['value'] for e in entries_for_app(app_name)]
    if not declared:
        return ''
    asked = str(query.get('format') or query.get('fmt') or '').lower().lstrip('.')
    return asked if asked in declared else declared[0]


def download_response(app_name: str, item, query, stem: str):
    """Le ⬇ d'UN élément d'une app late-binding : le format DEMANDÉ (`requested_format`, borné aux
    formats déclarés), rendu par le rendu que l'app a ENREGISTRÉ (`export_builder_for`) — le même
    que son ZIP de lot, la médiathèque et l'assistant. Rend la réponse, ou None si l'élément ne
    peut pas rendre ce format (pas encore de résultat, rendu en échec — le rendu le journalise).

    Avant le 2026-10-28, les trois vues `download` (transcriber, describer, reader) recodaient
    chacune leurs formats à côté de ce rendu : le SRT du transcriber s'écrivait de quatre façons
    selon le chemin, et le fichier d'un élément n'était pas celui de son entrée dans le ZIP."""
    render = export_builder_for(app_name)
    fmt = requested_format(app_name, query)
    built = render(item, fmt) if (render is not None and fmt) else None
    if not built:
        return None
    ext, data = built
    return attachment(data, ext, stem)


def attachment(data, ext: str, stem: str):
    """La réponse qui sert `data` en fichier `<stem>.<ext>`, au type du vocabulaire — celle d'un
    élément (`download_response`) et du fichier combiné d'un lot (`batch_download?combine=1`)."""
    from django.http import HttpResponse
    from django.utils.http import content_disposition_header
    response = HttpResponse(data, content_type=(VOCABULARY.get(ext) or {}).get(
        'mime', 'application/octet-stream'))
    response['Content-Disposition'] = content_disposition_header(True, f'{stem}.{ext}')
    return response


def rendered_stem(app_name: str, instance, source_name: str = '') -> str:
    """Souche du nom d'un rendu late-binding — la convention du téléchargement
    (`compose_output_name` : tag de process + identifiant de card), lue par la médiathèque et par
    « Envoyer vers » (2026-11-03). `source_name` : le nom d'entrée quand l'élément n'a pas de
    `filename`."""
    from pathlib import Path

    from wama.common.utils.output_naming import compose_output_name
    source = getattr(instance, 'filename', '') or source_name
    try:
        return Path(compose_output_name(app=app_name, source_name=source or '',
                                        item_id=instance.pk)).stem
    except Exception:
        return f'{app_name}_{instance.pk}'


def is_late_binding(app_name: str) -> bool:
    """L'app choisit-elle son format AU TÉLÉCHARGEMENT (`export_binding='late'`, §6.4) ?
    Le master est alors un texte structuré ; le fichier n'existe qu'une fois RENDU."""
    try:
        from wama.common.app_registry import APP_CATALOG
        conv = (APP_CATALOG.get(app_name, {}) or {}).get('conventions', {}) or {}
    except Exception:
        return False
    return conv.get('export_binding') == 'late' or bool(conv.get('multi_format_download'))


# ── Le RENDU d'un format, par app (2026-09-18) ──────────────────────────────────────────────
#
# Les apps late-binding rendent leur master dans un format par UNE fonction, déjà partagée par
# leurs trois téléchargements (unitaire, lot, « tout ») : `build_transcript_bytes(t, fmt)`,
# `build_description_bytes(d, fmt)`, `build_reading_bytes(item, fmt)` → `(ext, bytes)` ou
# `None`. Elle vivait sans registre : seul le JS de l'app savait l'appeler, via `?format=`.
# Le geste « ranger en médiathèque » en avait besoin — sans lui il disait « rien à ranger »
# sur un transcript terminé. Chaque app DÉCLARE son rendu ici, par chemin pointé (résolu au
# premier usage : `apps.ready()` n'importe pas ses vues au boot), et le commun l'appelle.
_BUILDERS: dict = {}


def register_export_builder(app_name: str, builder) -> None:
    """`builder` : callable `(instance, fmt) -> (ext, bytes) | None`, ou son chemin pointé
    `'wama.<app>.views:build_x_bytes'` (résolu paresseusement)."""
    _BUILDERS[app_name] = builder


def export_builder_for(app_name: str):
    """Le rendu déclaré par l'app, ou `None`. Une app early-binding n'en déclare pas : son
    fichier est déjà rendu (`apply_inline_conversion` l'a converti à la génération).

    ⚠ Une JUMELLE de bac à sable (`generated_from` au catalogue) HÉRITE du builder de sa source
    — même dérivation que `importer_for` pour les importeurs : ses vues sont générées et ne
    déclarent rien, mais ses éléments ont la forme de ceux de la source, et le builder ne lit
    que l'élément. Trouvé par le parcours de TOUTES les apps du registre (19/09) : `describer_01`
    répondait « rien à ranger » sur une description terminée.
    """
    return _registered(_BUILDERS, app_name)


def _registered(registry: dict, app_name: str):
    """Le callable inscrit pour `app_name` dans `registry` — son chemin pointé résolu au premier
    usage —, sinon celui de la SOURCE d'une jumelle de bac à sable (`generated_from`), sinon None."""
    b = registry.get(app_name)
    if b is None:
        try:
            from wama.common.app_registry import APP_CATALOG
            source = (APP_CATALOG.get(app_name) or {}).get('generated_from')
        except Exception:
            source = None
        return _registered(registry, source) if source and source != app_name else None
    if isinstance(b, str):
        from importlib import import_module
        module, _, attr = b.partition(':')
        try:
            b = getattr(import_module(module), attr)
        except Exception:
            return None
        registry[app_name] = b
    return b if callable(b) else None


# ── Le fichier COMBINÉ d'un lot (2026-11-10) ────────────────────────────────────────────────
#
# Décision de Fabien (inventaire mesuré des files + concile, 2026-11-09) : un lot fait tourner le
# même traitement une fois par élément (`CARD_DESIGN.md §Le LOT n'a PAS de port`), et rien, dans
# aucune app, ne faisait UN fichier de ses éléments — le lot n'offrait que le ZIP. Le lot garde sa
# règle ; une app qui sait COMBINER les résultats de ses éléments (les pages d'une partition en une
# partition) le DÉCLARE ici, et le ⬇ du lot l'offre dans son menu (`batch_download?combine=1`,
# `make_batch_views`). Seul un lot dont TOUS les éléments ont réussi se combine : un fichier fait
# d'une partie du lot se lirait comme le tout.
#
# Et pour TOUTE app, sans rien déclarer : un lot dont les résultats sont des PAGES (images, PDF)
# se combine en UN PDF (`pages_to_pdf`). Les formats d'une app EARLY-binding ne sont pas ceux du
# téléchargement (`export_formats`, vide chez elle) : ils se règlent AVANT la génération
# (`output_formats.output_format_params`, table du converter par nature). Le PDF y est la sortie
# DÉCLARÉE de la nature image (`CONVERTER_OUTPUT_FORMATS['image']`) : assembler les images d'un
# lot, c'est la conversion image → PDF du converter passée d'un fichier à N (§6.4).
#
# Et de même pour un lot de TEXTES (2026-11-10, Fabien : « aligner le fonctionnement ») : une app
# qui rend ses éléments (`register_export_builder`) les réunit sans rien déclarer de plus, chacun
# rendu par son builder, dans l'ordre du lot (`_joined_texts`).
_LOT_BUILDERS: dict = {}
_LOT_FORMATS: dict = {}
#: Le format du lot fait de PAGES.
PAGES_FORMAT = 'pdf'
#: Les formats qui se réunissent, parmi ceux que l'app déclare : pas les sous-titres (`srt`, `vtt`, dont
#: les temps repartent de zéro à chaque élément), ni le brut d'un moteur (`json`).
#: ⚠ Ce n'est PAS `document_export.TEXT_DOCUMENT_FORMATS`, bien que les valeurs soient les mêmes
#: aujourd'hui : celle-là dit ce que le rendu d'un document COMPOSÉ sait écrire ; celle-ci ce que
#: `_joined_texts` sait RÉUNIR (le builder de l'app par élément, puis `join_docx`, les pages d'un
#: PDF, sinon du texte mis bout à bout). Un format de plus au rendu commun n'est pas un format de
#: réunion : fondues le 2026-12-25, séparées le soir même (seconde relecture à neuf).
TEXT_JOINS = ('txt', 'md', 'pdf', 'docx')


def register_lot_builder(app_name: str, builder, formats) -> None:
    """`builder` : `(éléments, fmt) -> (ext, bytes) | None` — UN fichier fait des résultats des
    éléments d'un lot, dans l'ordre du lot ; `formats` : `(éléments) -> formats` — ceux qu'il sait
    combiner pour CES éléments, parmi les formats que l'app rend (aucun : il ne combine pas ce lot).
    Chacun peut être un chemin pointé `'wama.<app>.views:…'`, résolu à l'usage."""
    _LOT_BUILDERS[app_name] = builder
    _LOT_FORMATS[app_name] = formats


def lot_builder_for(app_name: str):
    """Le rendu combiné déclaré par l'app (`register_lot_builder`), ou None."""
    return _registered(_LOT_BUILDERS, app_name)


def _own_formats(app_name: str, items) -> list:
    """Les formats que le rendu DÉCLARÉ de l'app combine pour `items` — bornés, pour une app
    late-binding, aux formats qu'elle déclare au téléchargement."""
    formats = _registered(_LOT_FORMATS, app_name)
    if formats is None or lot_builder_for(app_name) is None:
        return []
    found = list(formats(items) or ())
    if is_late_binding(app_name):
        declared = [e['value'] for e in entries_for_app(app_name)]
        found = [f for f in found if f in declared]
    return found


def _result_field(item) -> str:
    """Le champ que la spec de détail déclare pour le résultat de la card ('' : aucun, ou plusieurs)."""
    from wama.common.utils.detail_registry import DetailRegistry
    entry = DetailRegistry.get(DetailRegistry.surface_of(type(item)) or '') or {}
    field = (entry.get('spec') or {}).get('result_file')
    return field if isinstance(field, str) else ''


def step_outputs(item, on_disk=True) -> list:
    """Les FICHIERS que les étapes du pipeline de l'élément ont écrits (`ProcessSpec.outputs`) et
    que le disque porte — `[{field, label, name, path}]` dans l'ordre du graphe ; `label` est celui
    de l'étape. Offerts au ⬇ de la card à côté de son résultat (2026-11-19, décision de Fabien :
    « avec tous les médias que porte la card, comment gère-t-on le bouton de téléchargement ? » —
    il ne donnait que le rendu du cover). Un fichier de DONNÉES (un index JSON) n'est pas offert :
    c'est une écriture interne de l'étape — SAUF celui qu'une surface de l'app montre comme TEXTE
    (`surfaces.text_fields` : les paroles horodatées du composer, un contenu que
    `INPUT_MODEL_MATCHING §6.13` range parmi ses fichiers ; elles étaient écartées avec les index
    par la seule extension — relevé du 2026-12-02, demande de Fabien : « la partition et les
    paroles d'une nouvelle chanson rendue »). `[]` sans pipeline. `on_disk=False` : les champs
    remplis seuls, sans lire le disque (le menu d'un lot, rendu à chaque affichage de la file).

    Un fichier de MOTS HORODATÉS (`ProcessSpec.result_format='timed_words'`) porte en plus `timed_text` :
    le texte du contenu de la card (`port_fields.typed_content_cache`, le champ « Paroles ») — il se
    rend en sous-titres aux mots que l'utilisateur a relus (`file_formats`, 2026-12-04)."""
    import os
    from pathlib import Path
    from django.conf import settings
    from wama.common.services.process_pipeline import pipeline_of
    from wama.common.utils.request_memo import file_exists
    try:
        pipeline = pipeline_of(item)
    except Exception:
        return []
    out = []
    shown_as_text = None
    specs = pipeline.ordered() if pipeline is not None else ()
    # Une étape SEULE n'est pas une étape à côté d'un résultat : ce qu'elle écrit EST le résultat de la
    # card, que son ⬇ offre déjà (2026-12-26, le premier pipeline à un process : le même fichier deux fois).
    result = _result_field(item) if len(specs) == 1 else ''
    for spec in specs:
        for field in spec.outputs:
            if field == result:
                continue
            name = getattr(getattr(item, field, None), 'name', '') or ''
            if not name:
                continue
            if name.lower().endswith('.json'):
                if shown_as_text is None:        # lu une fois, et seulement devant un JSON
                    try:
                        from wama.common.surfaces import text_fields
                        shown_as_text = text_fields(item._meta.app_label)
                    except Exception:
                        shown_as_text = set()
                if field not in shown_as_text:
                    continue
            path = Path(settings.MEDIA_ROOT) / name
            if on_disk is False or file_exists(path, os.path.isfile):
                found = {'field': field, 'label': spec.label or spec.key,
                         'name': os.path.basename(name), 'path': path}
                if spec.result_format == 'timed_words' and path.suffix.lower() == '.json':
                    from wama.common.utils.port_fields import typed_content_cache
                    cache = typed_content_cache(item)
                    found['timed_text'] = str(getattr(item, cache, '') or '') if cache else ''
                out.append(found)
    return out


def has_declared_result(item):
    """L'élément porte-t-il un résultat que sa spec de détail déclare (`result_file` ou la
    collection `result_files` — les deux que lit `send_to.sorties_de` —, par `spec_value`, le
    langage de la spec) ? Sur les champs, sans le disque ni l'adapter : le menu d'un lot se rend
    à chaque affichage de la file. None quand l'app n'a pas de spec (un adapter code) : on ne sait
    pas. L'ENTRÉE déclarée a déjà sa lecture : `batch_identity.entry_file`."""
    from wama.common.utils.detail_registry import DetailRegistry, spec_value
    entry = DetailRegistry.get(DetailRegistry.surface_of(type(item)) or '') or {}
    if not entry.get('spec'):
        return None
    for key in ('result_file', 'result_files'):
        form = entry['spec'].get(key)
        try:
            value = spec_value(item, form) if form else None
        except Exception:
            value = None
        if value and getattr(value, 'name', value):
            return True
    return False


def offers_inputs(item) -> bool:
    """La card porte-t-elle de quoi remplir « Les entrées » de son archive ? Sans le disque (le menu
    se rend à chaque affichage de la file), du moins coûteux au plus coûteux : ses COLONNES — le
    texte de son contenu (le cache de son port de contenu) ou de sa consigne
    (`port_fields.instruction_fields`, rendue en `.txt` à l'export) —, puis une ligne de la table
    commune des entrées (UNE requête, pour un modèle qui y range un port), puis son entrée déclarée
    (`batch_identity.entry_file`). Ce que `port_fields.card_inputs` réunira."""
    if not hasattr(item, '_meta'):               # pas un élément de file : rien à réunir
        return False
    from wama.common.utils.port_fields import (holds_table_input, instruction_fields,
                                               typed_content_cache)
    names = [typed_content_cache(item), *instruction_fields(item).values()]
    if any(str(getattr(item, name, '') or '').strip() for name in names if name):
        return True
    if holds_table_input(item):
        return True
    from wama.common.services.batch_identity import entry_file
    return bool(entry_file(item))


def lot_content_entries(lot_url: str, items) -> list:
    """Les CONTENUS qu'un lot offre à son ⬇, à côté de l'archive de ses résultats (2026-11-27,
    demande de Fabien : « laisser le choix à l'utilisateur de ce qu'il veut dans le zip »,
    comme le menu d'une card) : tout (un dossier par card), les entrées, puis chaque sortie
    d'étape que porte au moins une card — servis par `batch_download?content=` / `?output=`
    (`batch_views.ResultArchive.add_contents`). [] quand le lot n'a ni entrée ni sortie d'étape."""
    if not lot_url:
        return []
    items = list(items or ())
    fields, held = {}, {}
    for item in items:
        for found in step_outputs(item, on_disk=False):
            fields.setdefault(found['field'], found)
            held[found['field']] = held.get(found['field'], 0) + 1
    inputs = any(offers_inputs(item) for item in items)
    if not inputs and not fields:
        return []
    join = '&' if '?' in lot_url else '?'
    out = [{'value': 'content:all', 'label': str(_('Tout : entrées et sorties, un dossier par card')),
            'icon': 'fas fa-folder-tree', 'url': f'{lot_url}{join}content=all'}]
    if inputs:
        out.append({'value': 'content:inputs', 'label': str(_('Les entrées')),
                    'icon': 'fas fa-file-import', 'url': f'{lot_url}{join}content=inputs'})
    founds = list(fields.values())
    out += [_step_entry(found, lot_url, label, pdf=held[found['field']] <= LOT_PDF_LIMIT)
            for found, label in zip(founds, _labels(founds))]
    out[0] = {**out[0], 'separator': True, 'heading': str(_('Choisir le contenu'))}
    return out


def card_content_entries(item, url: str) -> list:
    """Les CONTENUS qu'UNE card offre à son ⬇, à côté de son résultat et de ses sorties d'étapes
    (2026-12-02, plan du 26/11 — « l'option résultat + entrées du bouton ⬇ ») : tout (ses entrées,
    ses résultats, ses fichiers d'étapes) et ses entrées seules — les mêmes contenus que le menu
    d'un lot (`lot_content_entries`), servis par le ⬇ de l'élément (`?content=`). [] quand la card
    ne porte aucune entrée (rien à réunir : son ⬇ suffit)."""
    if not url or item is None or not offers_inputs(item):
        return []
    join = '&' if '?' in url else '?'
    return [{'value': 'content:all', 'label': str(_('Tout : entrées et sorties')),
             'icon': 'fas fa-folder-tree', 'url': f'{url}{join}content=all',
             'separator': True, 'heading': str(_('Choisir le contenu'))},
            {'value': 'content:inputs', 'label': str(_('Les entrées')),
             'icon': 'fas fa-file-import', 'url': f'{url}{join}content=inputs'}]


#: Au-delà, le menu d'un lot n'offre plus ses partitions en PDF : 2 à 3 s chacune, dans UNE requête.
LOT_PDF_LIMIT = 30


def file_formats(found: dict) -> tuple:
    """Les formats dans lesquels le fichier `found` (`step_outputs`) s'emporte, le plus lisible d'abord :
    ceux d'une PARTITION (`score_export.SCORE_FORMATS`), ceux de MOTS HORODATÉS
    (`subtitles.TIMED_WORDS_FORMATS`). () : il se télécharge tel quel."""
    from wama.common.utils.score_export import SCORE_FORMATS, is_score
    from wama.common.utils.subtitles import TIMED_WORDS_FORMATS
    if is_score(found['name']):
        return SCORE_FORMATS
    return TIMED_WORDS_FORMATS if 'timed_text' in found else ()


def _labels(founds: list, with_names: bool = False) -> list:
    """Le libellé de chaque sortie d'étape. Deux partitions d'une même étape (le Reader : l'ABC et le
    MusicXML lu) se distinguent par leur format ; un autre fichier porte son nom sur une card."""
    from collections import Counter
    from pathlib import Path
    seen = Counter(found['label'] for found in founds)
    return [f"{o['label']} ({Path(o['name']).suffix.lstrip('.')})" if file_formats(o) and seen[o['label']] > 1
            else o['label'] if file_formats(o) or not with_names else f"{o['label']} — {o['name']}"
            for o in founds]


def _step_entry(found: dict, url: str, label: str, pdf: bool = True) -> dict:
    """L'entrée de menu d'UNE sortie d'étape, d'une card ou d'un lot. Une PARTITION, des paroles
    horodatées s'offrent dans les formats qu'on peut emporter (`file_formats`, 2026-12-02) : le clic donne
    le premier (le PDF, le SRT), `variants` les autres, sur la même ligne — une card en porte jusqu'à
    cinq."""
    address = f"{url}{'&' if '?' in url else '?'}output={found['field']}"
    out = {'value': f"output:{found['field']}", 'label': label, 'icon': 'fas fa-file-arrow-down',
           'url': address}
    variants = [{'value': fmt, 'label': entry(fmt)['label'], 'url': f'{address}&format={fmt}'}
                for fmt in file_formats(found) if pdf or fmt != 'pdf']
    if variants:
        out.update(url=variants[0]['url'], variants=variants,
                   icon='fas fa-closed-captioning' if 'timed_text' in found else 'fas fa-music')
    return out


def step_output_file(found: dict, fmt: str = '', title: str = ''):
    """`(nom, donnée)` d'une sortie d'étape (`step_outputs`) : le fichier tel quel (son chemin), ou
    RENDU quand un format est demandé (`?format=`) — une partition (`title` au-dessus de celle qui
    n'en écrit pas) ou des mots horodatés. None : ce format ne se rend pas pour ce fichier."""
    if not fmt:
        return found['name'], found['path']
    import os
    from wama.common.utils.score_export import rendered_or_none
    from wama.common.utils.subtitles import render_timed_words
    fmt = str(fmt).lower().lstrip('.')
    if fmt not in file_formats(found):
        return None
    built = (render_timed_words(found['path'], fmt, found['timed_text']) if 'timed_text' in found
             else rendered_or_none(found['path'], fmt, title))
    return None if built is None else (f"{os.path.splitext(found['name'])[0]}.{built[0]}", built[1])


def download_address(app_name: str, item) -> str:
    """L'adresse du ⬇ d'une card, par sa SURFACE (`enhancer.audio` → `enhancer:audio_download`) ; ''
    quand son app n'en sert pas. Lue par le volet des versions (`version_views.version_panel`) et par
    `download_links` — qui composait `<clé>:download` et ne rendait donc RIEN pour une surface de
    domaine (relecture à neuf du 2026-12-26 : ni lien dans la ligne d'une tâche de l'échange, ni
    `downloads` de `get_item_result` pour l'audio de l'enhancer)."""
    from django.urls import reverse

    from wama.common.manifests.codegen.urls_gen import served_route
    from wama.common.utils.app_modes import surface_routes
    app, prefix = surface_routes(app_name)
    route = served_route(app, 'download', [item.pk], prefix=prefix)
    return reverse(f'{app}:{route}', args=[item.pk]) if route else ''


def download_links(app_name: str, item, plain: bool = False) -> list:
    """Ce que le ⬇ d'une card offre, en données : `[{label, url, formats?}]` — les formats de son
    résultat, puis ses sorties d'étapes, une partition ou des paroles avec leurs formats
    (`variants`). Ce que
    l'assistant rend à qui demande « le PDF de ma partition » (`tool_api.get_item_result`).
    `plain` : d'une app qui ne déclare AUCUN format, le lien simple de son ⬇ (le fichier tel quel) —
    pour qui montre le bouton (la ligne d'une tâche dans l'échange, `tool_api.job_progress`) ; sans
    lui, `get_item_result` rend ce fichier par son adresse (`output_url`)."""
    url = download_address(app_name, item)
    if not url:
        return []
    can = available_formats(app_name, item)
    done = getattr(item, 'status', '') == 'SUCCESS'
    declared = entries_for_app(app_name)
    results = [] if not done else [
        {'label': str(e['label']), 'url': f"{url}?format={e['value']}"}
        for e in declared if can is None or e['value'] in can]
    if plain and done and not declared:
        results = [{'label': 'Résultat', 'url': url}]
    return results + [
        {'label': str(e['label']), 'url': e['url'],
         **({'formats': {v['value']: v['url'] for v in e['variants']}} if e.get('variants') else {})}
        for e in step_output_entries(item, url)]


def step_output_entries(item, url: str) -> list:
    """Les entrées du menu ⬇ d'une card pour ses sorties d'étapes (`step_outputs`) : l'adresse de
    téléchargement de l'élément avec `?output=<champ>`, que la vue commune sert
    (`item_views.make_item_views` → `download`)."""
    founds = step_outputs(item) if url else []
    entries_ = [_step_entry(o, url, label) for o, label in zip(founds, _labels(founds, with_names=True))]
    if entries_:
        entries_[0] = {**entries_[0], 'separator': True, 'heading': str(_('Sorties des étapes'))}
    return entries_


def result_pages(item) -> list:
    """Les fichiers résultats DÉCLARÉS de `item` (`send_to.result_paths`, la lecture du ZIP et
    d'« Envoyer vers ») quand ce sont TOUS des pages — images ou PDF —, sinon []."""
    from wama.common.app_registry import category_of_path
    from wama.common.services.send_to import result_paths
    from wama.common.utils.detail_registry import DetailRegistry
    surface = DetailRegistry.surface_of(type(item))
    paths = result_paths(surface, item) if surface else []
    if paths and all(p.suffix.lower() == '.pdf' or category_of_path(p) == 'image' for p in paths):
        return paths
    return []


def _pages_combine(items) -> bool:
    """Le lot se combine-t-il en PDF ? Tous ses éléments ont des pages pour résultat, et le PDF est
    une sortie déclarée de la nature image (`CONVERTER_OUTPUT_FORMATS`)."""
    from wama.common.app_registry import CONVERTER_OUTPUT_FORMATS
    return (PAGES_FORMAT in (CONVERTER_OUTPUT_FORMATS.get('image') or ())
            and all(result_pages(item) for item in items))


def _text_formats(app_name: str) -> list:
    """Les formats en lesquels un lot de TEXTES se réunit : ceux de `TEXT_JOINS` que l'app déclare
    au téléchargement, dès qu'elle sait rendre un élément. Ne lit aucun résultat : le menu d'une
    card mère se rend à chaque affichage de la file, la section attend que le lot ait réussi."""
    if export_builder_for(app_name) is None:
        return []
    return [e['value'] for e in entries_for_app(app_name) if e['value'] in TEXT_JOINS]


def combined_formats(app_name: str, items) -> list:
    """Les formats en lesquels les éléments `items` d'un lot se combinent en UN fichier : ceux du
    rendu que l'app déclare, sinon le PDF quand leurs résultats sont des pages, sinon les formats
    de texte de l'app ; [] pour un lot d'un seul élément (son ⬇ suffit). Les pages se lisent sur
    les RÉSULTATS : un lot dont un élément n'a pas encore rendu n'offre pas le PDF."""
    items = list(items or ())
    if len(items) < 2:
        return []
    return (_own_formats(app_name, items) or ([PAGES_FORMAT] if _pages_combine(items) else [])
            or _text_formats(app_name))


def combined_url(lot_url: str) -> str:
    """L'adresse du fichier combiné d'un lot : celle de son ZIP (`batch_download`), `combine=1`
    ajouté — lue par le bouton de la card mère (`lot_combined`) et par l'assistant."""
    return f"{lot_url}{'&' if '?' in lot_url else '?'}combine=1" if lot_url else ''


def lot_menu(app_name: str, lot_url: str, items, ready: bool) -> list:
    """Les entrées du bouton ⬇ UNIQUE de la card mère d'un lot (2026-11-10, Fabien : un bouton qui
    regroupe toutes les sorties, comme sur une fille) : les formats de l'archive ZIP, puis ceux du
    fichier unique. Sans fichier unique possible, la forme que l'app déclare (un lien, ou le menu
    de ses formats). Les entrées du fichier unique portent `joined`, et `hidden` tant que le lot
    n'a pas entièrement réussi (`queue-actions.js::updateBatchHeader` les montre alors)."""
    items = list(items or ())
    archive = entries_for_app(app_name)
    joined = entries(combined_formats(app_name, items)) if lot_url else []
    # Les CONTENUS au choix (2026-11-27) : tout, les entrées, chaque sortie d'étape.
    contents = lot_content_entries(lot_url, items)
    if not joined and not contents:
        return archive
    # L'archive des RÉSULTATS seulement quand une card réussie en porte un (un lot de pistes pas
    # encore traitées n'en a aucun : l'entrée rendrait une archive vide). Sans spec, on ne sait pas.
    # Les FORMATS de l'archive suivent la même règle (2026-12-22) : un lot de variations pas encore
    # lancées offrait txt, srt… d'une archive qui n'aurait rien contenu.
    results = any(getattr(item, 'status', '') == 'SUCCESS'
                  and has_declared_result(item) is not False for item in items)
    if contents and not results:
        head = []
    elif archive:
        head = [{**archive[0], 'heading': _('Archive ZIP')}, *archive[1:]]
    else:
        head = [{'value': 'zip', 'label': _('Archive ZIP des résultats'), 'icon': 'fas fa-file-archive',
                 'url': lot_url}]
    head += contents
    if head and head[0].get('separator'):
        head[0] = {**head[0], 'separator': False}       # aucun trait au-dessus de la 1re entrée
    base = combined_url(lot_url)
    return head + [{**e, 'url': f"{base}&format={e['value']}", 'joined': True, 'hidden': not ready,
                    'separator': not index, 'heading': _('Tout le lot en un seul fichier') if not index else ''}
                   for index, e in enumerate(joined)]


def _pages_pdf(pages, folder) -> bytes:
    """Les octets du PDF fait de `pages` (`pdf_pages.pages_to_pdf`), écrit dans `folder`."""
    from pathlib import Path

    from wama.common.utils.pdf_pages import pages_to_pdf
    target = Path(folder) / 'lot.pdf'
    pages_to_pdf(pages, str(target))
    return target.read_bytes()


def _joined_texts(app_name: str, items, fmt: str, item_label=None):
    """`(ext, bytes)` d'UN document fait des éléments d'un lot de textes, dans l'ordre du lot, chacun
    sous son nom (`element_label`, le nom que le ZIP et l'état du lot donnent, `item_label` compris)
    — ou None. Chaque élément est rendu par le builder de l'app : un PDF ou un DOCX
    garde ainsi la mise en forme d'un élément téléchargé seul. Un élément sans texte (une page
    blanche) est sauté ; un texte qu'on ne sait pas rendre refuse le tout, un document incomplet
    se lirait comme le lot entier."""
    from pathlib import Path

    from wama.common.utils.batch_views import element_label
    render = export_builder_for(app_name)
    parts = []
    for rank, item in enumerate(items, 1):
        built = render(item, fmt)
        if built is None:
            if render(item, 'txt') is not None:
                return None
            continue
        parts.append((element_label(item, item_label) or f'Élément {rank}', built[1]))
    if not parts:
        return None
    if fmt == 'docx':
        from wama.common.utils.document_export import join_docx
        return fmt, join_docx([data for _name, data in parts])
    if fmt == PAGES_FORMAT:
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            pages = []
            for rank, (_name, data) in enumerate(parts):
                page = Path(folder) / f'{rank}.pdf'
                page.write_bytes(data)
                pages.append(page)
            return fmt, _pages_pdf(pages, folder)
    blocks = []
    for name, data in parts:
        title = f'# {name}' if fmt == 'md' else f"{name}\n{'=' * len(name)}"
        blocks.append(f"{title}\n\n{data.decode('utf-8', errors='replace').strip()}\n")
    return fmt, '\n'.join(blocks).encode('utf-8')


def combine_lot(app_name: str, items, fmt: str, item_label=None):
    """`(ext, bytes)` du fichier combiné des `items` au format `fmt`, ou None — le rendu déclaré de
    l'app pour ses formats, sinon les pages assemblées (`pdf_pages.pages_to_pdf`), sinon ses textes
    réunis (`_joined_texts`, chacun sous le nom que l'app déclare : `item_label`)."""
    items = list(items)
    if fmt in _own_formats(app_name, items):
        return lot_builder_for(app_name)(items, fmt)
    if fmt == PAGES_FORMAT and _pages_combine(items):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            return PAGES_FORMAT, _pages_pdf([page for item in items for page in result_pages(item)], folder)
    if fmt in _text_formats(app_name):
        return _joined_texts(app_name, items, fmt, item_label)
    return None
