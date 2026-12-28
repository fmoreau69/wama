"""
Gabarit `views.py` (marche A — le morceau annoncé au cadrage A0, écrit à la marche S2).

Contrat : le fichier généré DÉFINIT un callable pour CHAQUE route du urls.py généré
(facette processing : `endpoints` conventionnels + `extra_routes`) — sinon l'import du
module urls casse la jumelle entière. Deux régimes :

  • CONVENTIONNEL (implémentation réelle) : la vue est un idiome MESURÉ (cadrage A0 /
    pilote converter) paramétré par le manifeste — modèle d'item (processing.model_spec),
    modèle de batch et FK (DÉRIVÉS de la facette `data` : la FK de l'item vers *Batch),
    tâche Celery (processing.tasks), statuts, briques communes (fabriques `make_item_views` —
    ▶ ⏹ ⬇ 🗑 ⧉ ⚙ d'une card, ▶ et 🗑 de la file —, `make_batch_views`, `make_progress_views`,
    `make_queue_manipulation_views[_direct]`, `make_card_view` ; `build_batches_list`,
    `auto_wrap_orphans`, `apply_queue_sort_filter`, `get_console_lines`).
  • TROU DE GLU (stub 501) : politique d'app non conventionnelle (batch_preview/create —
    parsing+consolidation ; consolidate ; toutes les extra_routes). ⚠ `card_html` a quitté
    cette liste le 2026-08-29 : sa raison — « nom du partial inconnaissable » — datait d'avant
    `templates_gen`, qui émet ce partial. Une raison périmée ne se relit pas. La page BOOTE, la fonctionnalité manque VISIBLEMENT —
    c'est le détecteur (Playwright/diff), pas un échec silencieux.

⚠ Ce qui a QUITTÉ la liste des stubs le 2026-08-29 — et pourquoi ce n'étaient pas des
trous de glu : `cancel` et `update`/`update_job`. Le premier est le corps `stop` sous un
autre NOM (8 manifestes disent `stop`, le converter dit `cancel` — et le converter est
justement la seule app que ce gabarit sait générer entièrement) ; le second est
`batch_update` un cran plus bas, sur les MÊMES `params_fields`. Dans les deux cas le
gabarit savait déjà faire, et bouchait quand même.
*Un gabarit qui suppose un nom au lieu de le LIRE au manifeste rend une app qui boote et
ne marche pas* — et 501 sur ces deux-là, c'était le ⏹ qui POSTait dans le vide et le ⚙
sans URL d'enregistrement, donc trois boutons de card morts pour deux corps déjà écrits.

Formes de file — LES DEUX sont rendues depuis le 2026-09-22 (trou #30 de la ROUTE) :
  • FK DIRECTE (converter) : l'item porte `batch` + `batch_row_index` — dérivée de la facette
    `data` ;
  • modèle de LIAISON (9 apps sur 10) : `BatchXItem(batch FK, <item> OneToOne, row_index)` —
    LUE au manifeste, `processing.model_spec.batch` (`link_name`, `link_item_field`,
    `link_batch_field`, `link_batch_related`), jamais devinée sur un nom de classe.
Les vues de lot lisent le lot par la BRIQUE (`batch_common.batch_elements`, ordre des lignes
garanti, les deux formes) et y rattachent par la brique (`attach_to_batch`) : le fichier généré
ne porte de sa forme que les kwargs déclarés, passés aux fabriques. Un seul corps par vue.
Jusqu'au 22/09 la seconde forme était un « trou déclaré » : `describer_01`, `composer_01` et
`imager_01` gardaient leurs vues COPIÉES et ne suivaient plus le commun.
"""
from __future__ import annotations

from wama.common.app_registry import MEDIA_CATEGORIES
from wama.common.catalog.function_catalog import PORT_GROUPS
from wama.common.manifests.codegen.urls_gen import ROUTE_ALIASES, alias_fits, route_variants


def card_entry(body: dict, fields=None) -> dict:
    """La FORME D'ENTRÉE de la card d'une app générée — `app_registry.entry_form` lu sur la facette
    `ports` du manifeste, où l'obligation de chaque port voyage avec lui (2026-10-19, décision de
    Fabien « par port »). Partagée par la vue (`upload`) et le gabarit (`templates_gen`) pour
    qu'ils ne divergent jamais ; égale à celle que la card rend à l'exécution (`input_slots`), qui
    applique la même fonction aux mêmes ports.

    {'work_suffices' : le port de travail principal suffit seul (ex-`drop_creates` : un dépôt y
                       CRÉAIT l'élément jusqu'au geste explicite du 2026-11-25) ;
     'adds'         : la card a son bouton « Ajouter à la file » — consigne et/ou fichiers JOINTS
                      (forme ATTACHE : imager, composer, avatarizer ; forme MIXTE : synthesizer,
                      Translator, où la consigne seule et le fichier seul suffisent chacun) ;
     'prompt_field' : le champ où la consigne se pose — sa cible de prompt, sinon son port
                      (`prompt_port_field`) ; '' si la card ne la porte pas ;
     'content_port' : l'id du port de CONTENU texte quand la saisie de la card en est un
                      (`work_text`) — son texte devient alors un `.txt` rangé sur ce port à l'ajout
                      (`port_fields.store_typed_content`), le champ ci-dessus en restant le cache ;
                      '' pour une consigne ;
     'work_port'    : l'id du port de travail PRINCIPAL ('' sans port) — le nom sous lequel la
                      card le connaît, donc celui que nomme un `Param.default_from` (2026-10-29 :
                      le Translator reçoit `work_file` dans son champ `source_document`) ;
     'settings_only': l'app DÉCLARE n'avoir aucun port d'entrée (`ports.inputs` vide — une facette
                      absente est un silence, pas une déclaration) : l'élément se décrit par ses
                      seuls réglages, la card a son bouton « Ajouter », rien ne s'y dépose
                      (2026-12-26, la modélisation de personnages) ;
     'settings_suffice': les réglages suffisent, AVEC ou sans port : aucun, ou tous déclarés
                      facultatifs (2026-12-28, « Modélisation » : une photo, ou rien) — la card a son
                      bouton « Ajouter », et une ligne de lot peut ne porter que des réglages}.
    `fields` : les colonnes de l'élément, pour ne rendre qu'un champ qui existe (None = ne pas
    vérifier).

    ⚠ Remplace `prompt_entry` (2026-10-01 → 10-19), qui décidait « attache = une consigne et AUCUN
    port de travail » faute d'obligation au manifeste : imager et avatarizer restaient hors de la
    dérivation, et la forme MIXTE n'existait pas (la page du Translator n'avait NI saisie NI zone
    instantanée — `ROADMAP §10.B`)."""
    from wama.common.app_registry import entry_form
    ports = body.get('ports') or {}
    form = entry_form(ports.get('inputs') or [])
    settings_only = 'inputs' in ports and form['settings_only']
    settings_suffice = 'inputs' in ports and form['settings_suffice']
    return {'work_suffices': form['work_suffices'], 'settings_only': settings_only,
            'settings_suffice': settings_suffice,
            'adds': (bool(form['prompt']) or settings_suffice
                     or (bool(form['work']) and not form['work_suffices'])),
            'prompt_field': prompt_port_field(body, fields) if form['prompt'] else '',
            # La saisie de la card est-elle un CONTENU ? Alors son texte devient un `.txt` sur ce
            # port une fois la card ajoutée (2026-11-29).
            'content_port': content_port_of(body, form['prompt']),
            # L'id du port que la saisie REMPLIT : le texte s'y poste (l'outil d'ajout de
            # l'assistant et du Studio, `tool_api._deposit_on_card`), la card le poste sous son champ.
            'text_port': form['prompt'] or '',
            'work_port': form['work'] or ''}


def content_port_of(body: dict, typed: str) -> str:
    """Le port de CONTENU texte que remplit la saisie `typed` d'une card (l'id de son port texte
    principal) : elle-même quand c'est un contenu (jeton de `kind: 'text'`, rôle `travail` —
    `work_text`), ou le port dont elle est l'ANCIEN NOM (`inspector.port_aliases` : le texte à dire
    de l'avatarizer, renommé `work_text` le 2026-11-29 et lu sous `prompt` tant que son catalogue
    le dit). '' pour une consigne. La règle du vocabulaire, `app_registry.is_content_token`."""
    from wama.common.app_registry import is_content_token
    if not typed:
        return ''
    item = (body.get('processing') or {}).get('item_model') or ''
    aliases = ((body.get('inspector') or {}).get('port_aliases') or {}).get(item) or {}
    port = aliases.get(typed) or typed
    return port if is_content_token(port) else ''


def page_domains(body: dict) -> list:
    """`[{'id', 'label', 'schema'}]` — les domaines qui PARTAGENT la page générée : plusieurs
    domaines sans préfixe de routes (un modèle d'élément pour tous), que la spec de détail
    désigne PAR ÉLÉMENT (`params_schema` — ce que lit `app_modes.element_domain`). `[]` : la page
    a UNE file — un seul domaine, ou des éléments que rien ne distingue (`app_modes.domain_filters`
    rend `{}` dans ce cas). Un domaine à préfixe a son modèle d'élément à lui : le générateur n'en
    émet qu'un (`model_spec.item`), ce domaine reste hors de la page générée.

    La vue et le gabarit lisent la MÊME réponse (`ROUTE §11 #42` ⑦ b, 2026-11-15)."""
    shared = [d for d in ((body.get('modes') or {}).get('domains') or [])
              if isinstance(d, dict) and d.get('id') and not d.get('route_prefix')]
    spec = (body.get('inspector') or {}).get('detail_spec') or {}
    if len(shared) < 2 or not spec.get('params_schema'):
        return []
    primary = (body.get('params') or {}).get('primary') or ''
    return [{'id': str(d['id']), 'label': str(d.get('label') or d['id']),
             'schema': str(d.get('params_schema') or primary)} for d in shared]


def element_bodies(body: dict, app: str = '') -> list:
    """`[(surface, préfixe de routes, corps)]` — un corps de manifeste PAR ÉLÉMENT de l'app : le
    sien d'abord (surface `''`), puis celui de chaque domaine à routes propres
    (`processing.elements`, extrait par `builtin.app._elements`).

    Le corps d'une surface est celui de l'app où l'élément est le SIEN : `processing.item_model`,
    `batch_link_model`, `model_spec`, la facette `inspector` et le schéma principal
    (`params.primary`) sont ceux de l'entrée, les domaines sont les siens, sans préfixe ; ses
    tâches sont celles qui passent SON modèle au squelette (`processing.tasks[].model`), ses routes
    celles de son préfixe, le préfixe retiré (`audio_start` → `start`) — pour un gabarit, une app à
    un élément. L'élément de l'app perd, lui, ce qui est aux autres. Un générateur n'a donc pas une
    seconde lecture à écrire : il rend chaque corps comme celui d'une app et préfixe ce qu'il nomme
    (`ROUTE §11 #42`, reste ii, 2026-11-16) — la convention des routes de l'enhancer réel.

    La clé suit LA règle commune (`<app>.<domaine>`, `app_modes.domain_surface`) sur la clé `app`
    qu'on rend — une jumelle a donc la sienne (`enhancer_01.audio`) ; sans `app`, celle qu'a
    mesurée l'extraction.
    Une app sans élément de domaine rend son corps tel quel."""
    processing = body.get('processing') or {}
    elements = [(surface, entry) for surface, entry in sorted((processing.get('elements') or {}).items())
                if isinstance(entry, dict) and entry.get('route_prefix')]
    if not elements:
        return [('', '', body)]
    from wama.common.utils.app_modes import DOMAIN_SEPARATOR
    prefixes = [str(entry['route_prefix']) + '_' for _s, entry in elements]
    own_models = {entry.get('item_model') for _s, entry in elements}

    def _routes(proc: dict, prefix: str = '') -> dict:
        """Les routes et les tâches d'UN élément : celles de son préfixe, préfixe retiré ; pour
        l'élément de l'app (`prefix` vide), celles d'aucun préfixe d'élément."""
        def mine(name):
            name = str(name or '')
            return name.startswith(prefix) if prefix else not any(name.startswith(p) for p in prefixes)

        def bare(name):
            return str(name)[len(prefix):] if prefix else name
        out = dict(proc)
        out['endpoints'] = [bare(e) for e in proc.get('endpoints') or [] if mine(e)]
        if proc.get('extra_routes'):
            out['extra_routes'] = [
                {**e, 'name': bare(e.get('name')),
                 'view': '.'.join(str(e.get('view') or '').split('.')[:-1]
                                  + [bare(str(e.get('view') or '').split('.')[-1])]),
                 'pattern': str(e.get('pattern') or '')[len(prefix.rstrip('_')) + 1:]
                 if prefix else e.get('pattern')}
                for e in proc['extra_routes'] if mine(e.get('name'))]
        return out

    main = _routes({k: v for k, v in processing.items() if k != 'elements'})
    main['tasks'] = [t for t in processing.get('tasks') or [] if t.get('model') not in own_models]
    out = [('', '', {**body, 'processing': main})]
    for surface, entry in elements:
        prefix = str(entry['route_prefix'])
        own = _routes({k: v for k, v in processing.items()
                       if k not in ('elements', 'item_model', 'batch_link_model', 'model_spec',
                                    'ingest')},
                      prefix + '_')
        # L'ingest est celui de SON modèle (`builtin.app._elements`), jamais celui de l'élément de
        # l'app : l'audio de l'enhancer ingère en `audio`, l'image/vidéo en `media`.
        own.update({k: entry[k] for k in ('item_model', 'batch_link_model', 'model_spec', 'ingest')
                    if entry.get(k)})
        own['tasks'] = [t for t in processing.get('tasks') or []
                        if t.get('model') == entry.get('item_model')]
        params = dict(body.get('params') or {})
        if entry.get('params_schema'):
            params['primary'] = entry['params_schema']
        domains = [{k: v for k, v in d.items() if k != 'route_prefix'}
                   for d in ((body.get('modes') or {}).get('domains') or [])
                   if isinstance(d, dict) and d.get('id') in (entry.get('domains') or [])]
        # Ses ports d'entrée : ceux que les modes de SES domaines nomment (`modes[].inputs`) —
        # l'audio de l'enhancer n'a que `work_audio`. Aucun nommé : ceux de l'app.
        named = {i for d in domains for m in d.get('modes') or [] for i in m.get('inputs') or []}
        ports = dict(body.get('ports') or {})
        if named:
            ports['inputs'] = [p for p in ports.get('inputs') or [] if p.get('id') in named]
        domain = next(iter(entry.get('domains') or ()), None) or prefix
        out.append((f'{app}{DOMAIN_SEPARATOR}{domain}' if app else str(surface), prefix,
                    {**body, 'processing': own, 'inspector': dict(entry.get('inspector') or {}),
                     'params': params, 'ports': ports,
                     'modes': {**(body.get('modes') or {}), 'domains': domains}}))
    return out


def prompt_port_field(body: dict, fields=None) -> str:
    """Le champ où la SAISIE de la card se pose : sa cible de prompt, sinon le PORT de consigne
    lui-même, sinon `prompt` — '' si aucune n'est une colonne (`fields`, None = ne pas vérifier).

    Le PORT de consigne nomme son champ, comme tout port (2026-10-16) : translate_01 déclarait son
    texte à traduire en port `text` du groupe prompt, SANS cible de prompt — à juste titre, le
    pipeline de prompts traduirait ou enrichirait le texte avant la traduction. Faute de cible et de
    colonne `prompt`, le champ restait vide : rien de ce qu'on tapait n'était gardé. Partagé par
    l'ajout à la file (`card_entry`) et le résultat instantané (`instant`)."""
    exists = (lambda n: True) if fields is None else (lambda n: n in fields)
    targets = (body.get('prompts') or {}).get('targets') or []
    inputs = (body.get('ports') or {}).get('inputs') or []
    ports = [p['id'] for p in inputs if p.get('group') == 'prompt' and p.get('id')]
    from wama.common.app_registry import principal_text_port
    if content_port_of(body, principal_text_port(inputs)):
        # La saisie est un CONTENU texte (`work_text`, 2026-11-26 — ou une consigne qui en est
        # l'ancien nom, `content_port_of`) : sa valeur est un DOCUMENT, dans une colonne fichier
        # ou dans la table des entrées ; le texte saisi va au champ que la spec déclare pour le
        # texte de l'entrée (`inspector.detail_spec.source_text` — le `text_content` du
        # synthesizer et de l'avatarizer), son cache.
        text = (((body.get('inspector') or {}).get('detail_spec') or {}).get('source_text') or '')
        if text and exists(text):
            return next((t['field'] for t in targets if t.get('field') and exists(t['field'])), text)
    # Le champ que l'app DÉCLARE pour son port de consigne (`inspector.port_fields`, 2026-11-25 —
    # le lecteur commun `port_fields`) : la consigne d'avatarizer_01 et de synthesizer_01 vit dans
    # `text_content`, que rien ici ne nommait — leur ajout répondait « Rien à ajouter ».
    from wama.common.manifests.codegen.models_gen import declared_port_storage
    listed, _tabled = declared_port_storage(body)
    stated = [listed[p] for p in ports if listed.get(p) and exists(listed[p])]
    return next((t['field'] for t in targets if t.get('field') and exists(t['field'])),
                next(iter(stated),
                     next((p for p in ports if exists(p)), 'prompt' if exists('prompt') else '')))


def _donnees(manifest: dict) -> dict:
    """Paramètres du gabarit dérivés du manifeste — (dict, jamais None) ; clé '_raison'
    posée si un préalable manque."""
    body = manifest.get('body') or {}
    proc = body.get('processing') or {}
    spec = (proc.get('model_spec') or {}).get('item') or {}
    data_models = {m['name']: m for m in (body.get('data') or {}).get('models') or []}

    item = spec.get('name')
    if not item:
        return {'_raison': 'processing.model_spec.item absent'}
    if item not in data_models:
        return {'_raison': f'facette data sans le modèle {item}'}

    from wama.common.models import job_status_values

    d = {
        'app_id': manifest.get('key'),
        'item': item,
        'input_field': (spec.get('input_field')
                        or ('' if card_entry(body)['settings_only'] else 'input_file')),
        'endpoints': list(proc.get('endpoints') or []),
        # Les tâches que les vues DISPATCHENT : celles du cycle de vie d'un élément — les seules que
        # `tasks_gen` émet, dans le `tasks.py` généré que la vue importe. Toutes les tâches ici, la
        # première déclarée était lancée par « ▶ » : `download_voice_refs_task` du synthesizer,
        # absente du `tasks.py` généré (2026-10-20, manque ④ de l'étape 3).
        'tasks': [t.get('function') for t in (proc.get('tasks') or [])
                  if t.get('function') and t.get('lifecycle')],
        # Repli : le vocabulaire COMMUN (cette ligne en portait une copie figée à 4 états).
        'statuses': list(proc.get('statuses') or job_status_values()),
        'params_fields': list(spec.get('params_fields') or []),
    }

    # Routes hors convention : le NOM du callable, et s'il s'agit d'une vue de CLASSE
    # (`views.ProcessView.as_view()`). Jusqu'au 2026-09-22 le dernier segment de l'expression
    # était pris tel quel — `as_view()` — et le bouchon émis `def as_view()(request…)` ne
    # compilait pas : la seule app à vues de classe (anonymizer) tombait à la première ligne.
    # Un nom qui n'est pas un identifiant n'est pas un callable à définir : on l'écarte.
    d['extras'], d['extra_classes'] = [], set()
    # View name → declared pattern: an item-route alias gets the conventional `(request, pk)`
    # body only if its pattern takes `<int:pk>` (`urls_gen.alias_fits`, 2026-09-24).
    d['view_patterns'] = {}
    # View name → declared ROUTE name. They differ when an app aligned its route on the
    # convention and kept its view: the imager's `settings/<int:pk>/` is named `update_settings`
    # and served by `generation_settings` (2026-09-29). Keyed by view name only, the item-edit
    # body was emitted under the route name and the view the urls call stayed a 501 stub.
    d['view_routes'] = {}
    for e in (proc.get('extra_routes') or []):
        expr = str(e.get('view') or '')
        if not expr:
            continue
        is_cbv = expr.endswith('.as_view()')
        base = expr[:-len('.as_view()')] if is_cbv else expr
        nom = base.split('.')[-1]
        if not nom.isidentifier():
            continue
        d['view_patterns'][nom] = str(e.get('pattern') or '')
        d['view_routes'][nom] = str(e.get('name') or '')
        d['extras'].append(nom)
        if is_cbv:
            d['extra_classes'].add(nom)

    champs = {f['name']: f for f in data_models[item].get('fields') or []}
    d['champ_noms'] = set(champs)
    # FORME D'ENTRÉE — déduite de l'obligation des PORTS déclarés (`card_entry`, 2026-10-19 ; la
    # règle du 2026-10-01 ne voyait qu'« une consigne sans port de travail »). Quand la card a son
    # bouton « Ajouter à la file » (formes ATTACHE et MIXTE), l'ajout reçoit consigne et fichiers
    # par la vue ci-dessous ; sinon le dépôt crée. Le générateur ne connaissait d'abord que la forme
    # « le dépôt crée » : la 1ʳᵉ app consigne-d'abord née de zéro (le Writer) n'avait aucun moyen
    # d'ajouter un élément (relevé par Fabien).
    d['entry'] = card_entry(body, champs)
    # La card GARDE tous les fichiers de son port de travail (`keeps_files`, 2026-12-28, le Recorder) :
    # ils vivent dans la table commune, et `input_file` n'est qu'une lecture (`models_gen.kept_work_port`).
    from .models_gen import kept_work_port
    d['kept_port'] = kept_work_port(body)
    if d['kept_port'] and d['entry']['adds']:
        return {'_raison': f"`{d['kept_port']}` garde plusieurs fichiers (keeps_files) et l'entrée est facultative "
                           "ou accompagnée d'une consigne : cette forme n'est pas écrite"}
    # Ports FICHIER SECONDAIRES (2026-10-05, le Writer : `reference_layout` à côté de
    # `reference_document`) — chacun posté sous le nom de son PORT, comme au composer
    # (`addToQueue(ports: 'card')`). Le port principal se reçoit sous le sien, `file` en repli
    # (le nom d'une dépose `WamaImport`). Chacun se range là où le LECTEUR le dit (2026-11-25) :
    # le champ que l'app déclare (`inspector.port_fields`), sinon son homonyme, sinon la table
    # commune des entrées (`port_fields.store_received_ports`, champ ''). Jusqu'ici seul un port qui
    # ÉTAIT une colonne était reçu : la partition de composer_01 (`work_score` → `reference_score`)
    # ou l'avatar d'avatarizer_01 (→ `avatar_upload`) se perdaient en silence.
    # Le port dont le champ EST la colonne d'entrée se reçoit plus bas, comme le principal.
    from wama.common.manifests.codegen.models_gen import declared_port_storage
    listed_fields, tabled = declared_port_storage(body, item)
    d['secondary_fields'], d['reference_ports'] = {}, []
    for p in ((body.get('ports') or {}).get('inputs') or []):
        pid = p.get('id')
        if not pid or p.get('group') not in PORT_GROUPS:
            continue
        field = '' if pid in tabled else (listed_fields.get(pid) or (pid if pid in champs else ''))
        if field and (field == d['input_field'] or field not in champs):
            continue
        if pid == d['entry'].get('work_port'):
            # Le principal, reçu dans la colonne d'entrée (`received_port`) — même quand le modèle
            # porte aussi un champ de son nom : relu ici, le même téléversement était consommé
            # deux fois (translator_01 : `work_file` à côté de `source_document`, FileNotFoundError
            # sur le fichier temporaire, mesuré le 2026-11-29).
            continue
        d['secondary_fields'][pid] = field
        # Ce que reçoit AUSSI la forme « le dépôt crée » : les ports qui accompagnent le fichier
        # déposé. Un port de TRAVAIL y est le fichier déposé lui-même (`received_work`).
        if p.get('group') != 'travail':
            d['reference_ports'].append(pid)
    d['secondary_ports'] = list(d['secondary_fields'])
    d['a_output'] = 'output_file' in champs
    # Le champ de PROGRESSION enregistrée de l'élément (2026-10-27) : `progress` par convention,
    # sinon celui que l'app DÉCLARE à son statut (`tool_api.triad_spec.status_fields.progress` —
    # l'anonymizer : `blur_progress`). Le gabarit écrivait `progress` en dur à quatre endroits : la
    # jumelle `anonymizer_01` rendait une FieldError sur `global_progress` (`tests_endpoints`).
    _declared = ((((body.get('tool_api') or {}).get('triad_spec') or {}).get('status_fields') or {})
                 .get('progress'))
    d['progress_field'] = ('progress' if 'progress' in champs
                           else _declared if isinstance(_declared, str) and _declared in champs
                           else 'progress')
    # Ce que lance « tout lancer » — la règle du BOUTON de la source, déclarée à sa fabrique
    # (`item_views`) et portée par le manifeste (`tool_api.start_selection`, 2026-10-29). Absente :
    # la règle par défaut de la fabrique (les éléments en attente). La clé de progression, elle,
    # ne se reprend PAS : la tâche générée publie sous `<app>_progress_<pk>` (squelette commun),
    # quelle que soit la clé que la tâche de la source écrivait (anonymizer : `media_progress_`).
    _selection = ((body.get('tool_api') or {}).get('start_selection') or {})
    d['start_selection'] = {k: _selection[k] for k in ('pending', 'pending_exclude')
                            if _selection.get(k) is not None}
    d['file_fields'] = [n for n, f in champs.items()
                        if str(f.get('class', '')).rsplit('.', 1)[-1] in ('FileField', 'ImageField')]
    d['name_field'] = ('input_filename' if 'input_filename' in champs
                       else 'input_name' if 'input_name' in champs else '')
    # RÉSULTAT servi au téléchargement — la DÉCLARATION (`processing.backend_result`, lue au
    # `RESULT` du paquet backends) que `tasks_gen` lit déjà pour PERSISTER (2026-09-24). Le
    # gabarit ne connaissait que `output_file` : describer (`{'kind': 'text', 'field':
    # 'result_text'}`) finissait en SUCCESS derrière un téléchargement 501, vu au geste
    # `describer_01.processing`. Fichier → sa colonne ; texte → une pièce jointe `.txt`.
    _res = proc.get('backend_result') or {}
    _res_field = _res.get('field') or ''
    d['out_file'] = ('output_file' if d['a_output']
                     else _res_field if (_res.get('kind') or 'file') == 'file'
                     and _res_field in d['file_fields'] else '')
    d['out_text'] = (_res_field if not d['out_file'] and _res.get('kind') == 'text'
                     and _res_field in champs else '')

    # Forme de file — la DÉCLARATION d'abord, la dérivation ensuite (2026-09-22).
    #   • LIAISON : `processing.model_spec.batch` la déclare (`link_name`, `link_item_field`,
    #     `link_batch_field`, `link_batch_related`) — 9 apps sur 10. On exige que le lot ET la
    #     liaison soient dans la facette `data` et que la liaison porte `row_index` (la
    #     colonne qu'ordonnent `wrap_in_batch`/`build_batches_list`) ;
    #   • FK DIRECTE : l'item porte lui-même sa FK vers un modèle *Batch de la même app +
    #     `batch_row_index` (converter) — dérivée de la facette `data`.
    # `batch_fk` ne se pose QUE sur la forme directe : `apps_gen` s'en sert pour brancher
    # `register_batch_sync(<Item>, direct_fk=True)`, la liaison passant par `batch_link_model`.
    d['batch'], d['batch_fk'], d['row_field'] = '', '', ''
    d['form'], d['link'], d['link_fk'], d['link_batch'], d['items_related'] = '', '', '', 'batch', 'items'
    batch_spec = (proc.get('model_spec') or {}).get('batch') or {}
    link_name = batch_spec.get('link_name') or ''
    link_fields = {f['name'] for f in (data_models.get(link_name) or {}).get('fields') or []}
    if (link_name and batch_spec.get('name') in data_models and link_name in data_models
            and 'row_index' in link_fields):
        d['form'] = 'link'
        d['batch'] = batch_spec['name']
        d['link'] = link_name
        d['link_fk'] = batch_spec.get('link_item_field') or item.lower()
        d['link_batch'] = batch_spec.get('link_batch_field') or 'batch'
        d['items_related'] = batch_spec.get('link_batch_related') or 'items'
        d['row_field'] = 'row_index'
    else:
        for nom, f in champs.items():
            to = ((f.get('kwargs') or {}).get('to') or {}).get('expr', '')
            cible = to.strip('\'"').split('.')[-1]
            for m_name in data_models:
                if cible.lower() == m_name.lower() and m_name.lower().endswith('batch'):
                    d['batch'], d['batch_fk'] = m_name, nom
        if d['batch'] and 'batch_row_index' in champs:
            d['row_field'] = 'batch_row_index'
            d['form'] = 'direct'
    # Colonne de NATURE de l'élément — la DÉCLARATION d'abord (`processing.backend_nature_field`,
    # lue au `NATURE_FIELD` du paquet backends), `media_type` en repli. C'est la MÊME règle que
    # `tasks_gen` (2026-09-24) : les deux gabarits la devinaient chacun, et divergeaient —
    # describer déclare `detected_type`, la tâche générée le lisait, la vue générée ne
    # connaissait que `media_type` et ne l'écrivait donc jamais (« nature '' sans backend »).
    # ⚠ Deux colonnes distinctes : l'ÉLÉMENT porte sa nature (`nature_field`), le LOT ne la
    # porte que s'il a la même colonne (`batch_extra`) — describer : oui / non.
    _declared = proc.get('backend_nature_field') or ''
    d['nature_field'] = (_declared if _declared in champs
                         else 'media_type' if 'media_type' in champs else '')
    d['batch_extra'] = (d['nature_field'] if (d['batch'] and d['nature_field'] and d['nature_field'] in
                        {f['name'] for f in data_models[d['batch']].get('fields') or []})
                        else '')

    # VOCABULAIRE D'ENTRÉE de l'app — LU au manifeste, jamais supposé. Il est déclaré DEUX fois
    # et les deux déclarations sont d'accord sur 10/10 apps (mesuré le 2026-08-29) :
    #   • `body.ports.inputs[].types`   ← APP_CATALOG['<app>']['input_types'] (PORTS_FIELDS) ;
    #   • `body.modes.domains[].accepts` ← app_modes.APP_MODES (l'axe UX).
    # On lit les ports en premier (c'est la facette de TYPAGE) et les domaines en repli.
    #
    # ⚠ On ne retient que les ports qui portent des FICHIERS — `group` travail/référence — et
    # jamais le port `prompt`. Historique : `text` était un HOMONYME (texte brut vs fichier
    # texte) et ce bloc devait s'en protéger à la main. ✅ TRANCHÉ le 2026-08-30
    # (`ROUTE §S2bis.6bis`) : la saisie s'appelle `prompt` (jeton de RÔLE, hors
    # MEDIA_CATEGORIES), les fichiers texte sont des `document` — les filtres ci-dessous
    # tiennent désormais par construction, sans exception codée en dur.
    # Les natures des ports de TRAVAIL d'abord, celles des autres ports (références) ensuite : le
    # premier type est celui de l'ENTRÉE de l'app (la règle « jamais un port de référence » de
    # l'aperçu). Mesuré le 2026-11-27 : l'ordre alphabétique de TOUTES les natures faisait de
    # l'exemple du gabarit de lot du synthesizer un `.mp3` (sa voix de RÉFÉRENCE, `audio` avant
    # `document`) — le geste nocturne y déposait un .wav, rangé comme texte à dire.
    work, others = [], []
    for port in ((body.get('ports') or {}).get('inputs') or []):
        if (port.get('group') or 'travail') == 'prompt':
            continue
        bucket = work if (port.get('group') or 'travail') == 'travail' else others
        for t in (port.get('types') or []):
            if t not in bucket and t in MEDIA_CATEGORIES:
                bucket.append(t)
    types = sorted(work) + sorted(t for t in others if t not in work)
    if not types:
        for dom in ((body.get('modes') or {}).get('domains') or []):
            for t in (dom.get('accepts') or []):
                # `prompt` (jeton de rôle, ex-homonyme `text` — tranché 30/08) n'est pas dans
                # MEDIA_CATEGORIES : le filtre l'écarte par construction, plus d'exception.
                if t not in types and t in MEDIA_CATEGORIES:
                    types.append(t)
        types = sorted(types)
    d['types_entree'] = tuple(types)
    return d


def render_views(manifest: dict) -> tuple:
    """(source, raison) — views.py complet, ou (None, raison). Jamais de fichier partiel.

    Un élément PAR DOMAINE À ROUTES PROPRES (`element_bodies`, `ROUTE §11 #42`, reste ii,
    2026-11-16) : chacun est rendu comme une app — ses fabriques sous SA surface, sa card — puis
    ses noms de module prennent le préfixe de ses routes (`start` → `audio_start`), la convention
    de l'enhancer réel. Un élément qu'on ne sait pas rendre laisse ses routes en bouchons VISIBLES."""
    app = manifest.get('key')
    elements = element_bodies(manifest.get('body') or {}, app)
    src, why = _render_element({**manifest, 'body': elements[0][2]},
                               with_elements=len(elements) > 1)
    if src is None:
        return None, why
    if len(elements) > 1:
        src += ('\n\ndef _element_pages(request):\n'
                '    """Le contexte de la page de chaque élément de domaine à routes propres — son volet\n'
                '    sur la page de l\'app (`templates_gen`, `element_pages.<préfixe>`)."""\n'
                '    return {' + ', '.join(f"'{p}': {p}__page(request)" for _s, p, _b in elements[1:])
                + '}\n')
    for surface, prefix, body in elements[1:]:
        own, own_why = _render_element({**manifest, 'body': body}, surface=surface, prefix=prefix)
        if own is None:
            from ..builtin.app import _GEN_MARK
            msg = f'[manifest-gen app:{app}] élément `{surface}` non généré ({own_why})'
            own = '\n\n'.join(
                f"def {ep}(request, *args, **kwargs):\n    return JsonResponse({{'error': {msg!r}}}, status=501)"
                for ep in (body.get('processing') or {}).get('endpoints') or [])
        src += (f'\n\n# ══ Élément du domaine à routes propres `{prefix}` — surface `{surface}` '
                f'(`views_gen.element_bodies`) ══\n\n' + prefixed_names(own, prefix) + '\n')
    # Les fonctions qu'une AUTRE déclaration nomme par chaîne DANS LES VUES de l'app (le `derive`
    # d'un ingest : `wama.composer.views._ingested_name`) : un trou de glu chacune, le geste de
    # `tasks_gen`, `function_specs_gen` et `surfaces_gen` pour leurs modules. Sans lui, le modèle
    # d'une jumelle nommait une fonction que ses vues générées n'avaient pas, et toute
    # régénération de ses vues revenait à la copie (`composer_01` recréée, 2026-11-29). Ce que
    # le module expose déjà se lit comme le juge de substitution le lit (`sandbox.exposed_names`).
    import ast
    from wama.common.sandbox import exposed_names
    from ..builtin.app import _GEN_MARK
    from .pipeline_decl import declared_pipeline, process_specs
    from .tasks_gen import declared_glue_holes
    pipeline, _ = declared_pipeline(app)
    holes = declared_glue_holes(manifest, process_specs(pipeline) if pipeline else [],
                                _GEN_MARK.format(app_id=app), exposed_names(ast.parse(src)),
                                modules={'views'})
    if holes:
        src = src.rstrip('\n') + '\n' + '\n'.join(holes) + '\n'
    return src, None


def prefixed_names(src: str, prefix: str) -> str:
    """`src` (un module de vues rendu pour un élément) où chaque nom que le module DÉFINIT
    (fonction, classe, affectation de niveau module, y compris dans un `try`) prend le préfixe
    `<prefix>_` — `start` → `audio_start`, la convention des routes d'un domaine qui a les
    siennes. Les attributs (`x.start`), les arguments nommés (`f(start=…)`) et les noms importés
    gardent le leur. Lève si un nom défini sert aussi de paramètre : le renommage serait ambigu."""
    import ast
    import io as _io
    import tokenize
    tree = ast.parse(src)
    bound = set()

    def collect(statements):
        for node in statements:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                bound.add(node.name)
            elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                    bound.update(n.id for n in ast.walk(target) if isinstance(n, ast.Name))
            elif isinstance(node, ast.Try):
                collect(node.body + node.orelse + node.finalbody
                        + [s for h in node.handlers for s in h.body])
            elif isinstance(node, ast.If):
                collect(node.body + node.orelse)
    collect(tree.body)
    params = {a.arg for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.Lambda,
                                                                ast.AsyncFunctionDef))
              for a in n.args.args + n.args.kwonlyargs + n.args.posonlyargs}
    clash = bound & params
    if clash:
        raise ValueError(f'noms définis ET paramètres : {sorted(clash)}')
    lines = src.splitlines(True)
    edits, depth, previous = [], 0, None
    tokens = list(tokenize.generate_tokens(_io.StringIO(src).readline))
    for index, tok in enumerate(tokens):
        if tok.type == tokenize.OP and tok.string in '([{':
            depth += 1
        elif tok.type == tokenize.OP and tok.string in ')]}':
            depth -= 1
        if tok.type == tokenize.NAME and tok.string in bound:
            after = next((t for t in tokens[index + 1:]
                          if t.type not in (tokenize.NL, tokenize.COMMENT)), None)
            keyword = depth > 0 and after is not None and after.string == '='
            attribute = previous is not None and previous.string == '.'
            if not keyword and not attribute:
                edits.append(tok.start)
        if tok.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT, tokenize.INDENT,
                            tokenize.DEDENT):
            previous = tok
    for row, col in sorted(edits, reverse=True):
        line = lines[row - 1]
        lines[row - 1] = line[:col] + f'{prefix}_' + line[col:]
    return ''.join(lines)


def _render_element(manifest: dict, surface: str = '', prefix: str = '',
                    with_elements: bool = False) -> tuple:
    """Le module de vues d'UN élément. `surface` : celle de l'élément d'un domaine à routes
    propres (ses fabriques, sa porte, sa card, son aperçu la nomment) ; sans elle, l'app."""
    from ..builtin.app import _GEN_MARK
    d = _donnees(manifest)
    if d.get('_raison'):
        return None, d['_raison']
    if not d['tasks']:
        return None, 'aucune tâche lifecycle déclarée (processing.tasks) : rien à dispatcher'
    if not (d['form'] and d['batch'] and d['row_field']):
        return None, ('forme de file inconnue : ni liaison déclarée '
                      '(processing.model_spec.batch avec link_name + row_index) ni FK directe '
                      'item→Batch + batch_row_index')

    app, item, batch = d['app_id'], d['item'], d['batch']
    surface = surface or app
    # La card d'un élément de domaine est la sienne (le gabarit la rend : `templates_gen`).
    card_template = f'{app}/_generic_{prefix}_card.html' if prefix else f'{app}/_generic_card.html'
    # L'appariement de la card d'un élément de domaine est celui de SON domaine (`card_match`).
    _element_domains = [dd.get('id') for dd in (((manifest.get('body') or {}).get('modes') or {})
                                                .get('domains') or [])]
    match_scope = (f", domain='{_element_domains[0]}'" if prefix and len(_element_domains) == 1
                   else '')
    # La page de l'app montre aussi ses éléments de domaine : sa vue leur demande leur contexte.
    element_keys = ("\n            'element_pages': _element_pages(request)," if with_elements
                    else '')
    progress = d['progress_field']
    fk, row, task = d['batch_fk'], d['row_field'], d['tasks'][0]
    is_link, link, link_fk = d['form'] == 'link', d['link'], d['link_fk']
    if not is_link and (fk, row) != ('batch', 'batch_row_index'):
        # La file et l'enveloppement des orphelins à FK directe se font par les briques
        # (`build_batches_list(work_attr=None)`, `auto_wrap_orphans` sans liaison), qui lisent la
        # convention `batch` + `batch_row_index` — celle de la seule source de cette forme (le
        # converter). Un autre nommage se dit, plutôt qu'une file qui se lirait de travers.
        return None, (f"forme FK directe nommée '{fk}' / '{row}' : les briques de file lisent "
                      "`batch` / `batch_row_index`")
    link_batch, items_related = d['link_batch'], d['items_related']
    mark = _GEN_MARK.format(app_id=app)
    stub_msg = f'[manifest-gen app:{app}] endpoint non généré (glu — marche B)'
    # Symbole du schéma de params — LU au manifeste (`body.params.primary`), jamais supposé.
    # `PARAMS_JSON` reste le repli conventionnel, mais l'écrire en dur ferait de la 3ᵉ facette
    # devinée de ce fichier en deux jours (routes, signature de brique, et celle-ci).
    schema_symbole = (((manifest.get('body') or {}).get('params') or {}).get('primary')
                      or 'PARAMS_JSON')
    # Champs FICHIER de l'item — la brique commune prend (instance, NOM DE CHAMP) et non
    # l'objet FileField : `safe_delete_file(f)` levait un TypeError sur les trois vues de
    # suppression (delete, clear_all, batch_delete). Les 10 apps écrites à la main appellent
    # toutes à DEUX arguments — c'est le gabarit seul qui avait deviné la signature.
    # *Une signature de brique se lit ; devinée, elle rend une vue qui plante à l'usage,
    # pas à la génération — donc invisible à `check` comme aux tests de codegen.*
    # TOUS les champs FICHIER de l'item, LUS à la facette `data` (classe `FileField`/`ImageField`),
    # l'entrée déclarée en tête. Jusqu'au 2026-09-22 le gabarit n'en connaissait que deux noms
    # (`input_field` + `output_file`) : sur `describer_01` le `result_file` et sur `composer_01`
    # l'`audio_output` restaient sur le disque après suppression — vu par le contrat GÉNÉRIQUE
    # `tests_queue_delete_contract` dès que leurs vues ont été générées. Les sorties = les
    # champs fichier qui ne sont pas l'entrée (c'est ce que « Dupliquer » vide).
    # ⚠ Depuis le 2026-10-02 le RETRAIT n'émet plus cette liste : la card se retire par la fabrique
    # (`_iv['delete']` → `discard_element` → `release_card_files(item)`, qui lit ce que la card
    # porte : ses champs fichier, ses listes de chemins déclarées) — la liste ne sert plus qu'à
    # dériver les SORTIES (`output_fields` de `_bv`, que le ⧉ vide).
    champs_fichiers = ([d['input_field']] if d['input_field'] and not d['kept_port'] else []) + [
        n for n in d['file_fields'] if n != d['input_field']]
    # Les PORTS d'entrée sont des ENTRÉES, pas des sorties : une copie les garde (2026-10-05 — le
    # port `reference_layout` du Writer, une colonne du même nom, aurait été vidé à la duplication).
    ports_entree = {p.get('id') for p in
                    (((manifest.get('body') or {}).get('ports') or {}).get('inputs') or [])}
    # … et le CHAMP de chaque port qui ne porte pas son nom (`inspector.port_fields`, 2026-11-24 —
    # `ROUTE §10.6` couche 2, point 4.6 : « le champ du port au manifeste, puis la liste du générateur
    # dérivée de lui ») : le ⧉ d'une jumelle vidait l'avatar, la voix ou la partition de référence
    # que l'utilisateur avait donnés, rangés dans un champ au nom hérité.
    _insp = (manifest.get('body') or {}).get('inspector') or {}
    port_field_names = set(((_insp.get('port_fields') or {}).get(d['item']) or {}).values())
    # … et l'ANCIENNE colonne d'un port passé dans la table (`port_legacy_fields`, 2026-11-25) :
    # elle garde encore l'entrée d'une card que la migration n'a pas recopiée — une copie la garde.
    port_field_names |= set(((_insp.get('port_legacy_fields') or {}).get(d['item']) or {}).values())
    # Ce que les PROCESS déclarent écrire, la brique de duplication le vide elle-même — et
    # seulement s'ils l'ont écrit (`AppPipeline.produced_fields`, 2026-10-21) : la liste n'en
    # garde que le reste, comme les vues des apps réelles (2026-10-22, garde
    # `tests_process_pipeline…names_a_field_the_pipeline_derives`). L'écrire ici aussi viderait
    # ce que l'utilisateur a DONNÉ dans un champ qu'un process sait aussi produire.
    from wama.common.manifests.codegen.pipeline_decl import declared_pipeline, process_specs
    _declared, _ = declared_pipeline(app)
    derives = {f for spec in (process_specs(_declared) if _declared else ())
               for f in spec['outputs']}
    champs_sortie = [n for n in champs_fichiers
                     if n != d['input_field'] and n not in ports_entree
                     and n not in port_field_names and n not in derives]
    # Nom de fichier pour les propriétés d'ENTRÉE de la card (input_props_for) : le champ
    # nom déclaré, sinon le nom du FileField lui-même.
    settings_only = d['entry']['settings_only']
    # Une entrée FACULTATIVE (2026-12-28) : un port, et des réglages qui suffisent sans lui.
    optional_entry = d['entry']['settings_suffice'] and not settings_only
    nom_pour_props = (f"getattr(item, '{d['name_field']}', '') or ''" if d['name_field']
                      else "''" if not d['input_field']
                      else f"(item.{d['input_field']}.name if item.{d['input_field']} else '')")
    name_expr = (f'j.{d["name_field"]}' if d['name_field']
                 else 'j.filename' if not d['input_field']
                 else f'(j.{d["input_field"]}.name if j.{d["input_field"]} else "")')

    # ── NATURE DE L'ENTRÉE — dérivée, plus un trou (2026-08-29) ──────────────────
    # 4ᵉ occurrence du motif que ce fichier documente déjà deux fois (`accepts_url`, puis
    # `inspector`) : une facette DÉCLARÉE au manifeste et non projetée n'est pas un trou de
    # glu, c'est un manque de gabarit. Ici les DEUX pièces existaient — le détecteur commun
    # `category_of_path` et le vocabulaire `body.ports.inputs[].types` — et le gabarit ne
    # lisait ni l'un ni l'autre : il déclarait le trou et rouvrait un arbitrage.
    # ⚠ Depuis le 2026-11-14 (`ROUTE §11 #42` ⑦ c-d) la vue générée lit la porte COMMUNE de sa
    # surface, celle des apps réelles, de « Envoyer vers », des importeurs et de l'outil de
    # l'assistant (`app_modes.surface_file_nature`, `surface_source_nature`) : les extensions que
    # l'app déclare, puis un domaine qui prend la nature, lue comme il la déclare
    # (`extension_natures`). Elle portait un vocabulaire recopié du manifeste (`_TYPES_ENTREE`) et
    # `category_of_path`, qui range « document » toute extension inconnue.
    nature_champ = d['nature_field']         # colonne de nature de l'ÉLÉMENT, sinon ''
    bloc_nature = f'''

def _nature(nom):
    """La nature d'un fichier qui entre par cette surface — la porte COMMUNE du dépôt
    (`app_modes.surface_file_nature`) ; '' quand elle le refuse. L'appelant le SIGNALE : un champ
    vide et dit se répare, une valeur fausse et muette se propage."""
    from wama.common.utils.app_modes import surface_file_nature
    return surface_file_nature('{app}', '{surface}', nom) or ''


def _nature_url(url):
    """La nature d'une SOURCE avant l'arrivée de son fichier (`app_modes.surface_source_nature`) :
    None quand la porte la refuse, '' quand seul le téléchargement le dira."""
    from wama.common.utils.app_modes import surface_source_nature
    return surface_source_nature('{app}', '{surface}', url)

''' if nature_champ else ''

    # ── Suppression physique : la PROPRIÉTÉ et le PARTAGE sont jugés par la brique ──
    # `safe_delete_file` porte elle-même les deux règles depuis le 2026-09-22 (`owns_file` +
    # `is_shared_elsewhere`, pour tout le parc). Le gabarit émettait une garde de propriété
    # `_fichier_de_l_app` (trou A5, audit 31/08, dérivée du converter réel) : REDONDANTE depuis,
    # et retirée le jour même sur décision de Fabien — une règle ne vit qu'à un endroit, et
    # une garde générée qui doublait la brique aurait dérivé à la première évolution de celle-ci
    # (elle l'avait déjà fait : l'ANCIEN domicile `<app>/{item.user_id}/` y a survécu au
    # déménagement des médias). Les vues de suppression appellent la brique seule.
    up_nature = (f"""_avert = ''
    nature = _nature(f.name)
    if nature:
        kwargs['{nature_champ}'] = nature
    else:
        _avert = f.name + " : nature hors vocabulaire d'entrée de l'app\""""
                 if nature_champ else "_avert = ''")

    def stub(nom, pk=False):
        # ⚠ Signature OUVERTE (`*args, **kwargs`) depuis le 2026-09-22 : un bouchon n'a rien à
        # lire, et deviner ses arguments d'après son nom a raté DEUX fois — `batch_preview` le
        # 22/08 (cf. l'assemblage plus bas), puis `profile_delete`, dont la route passe un `pk`
        # que le bouchon ne prenait pas : `TypeError` → 500 au lieu du 501 annoncé. Trouvé par le
        # parcours générique des adresses (`common/tests/tests_endpoints.py`). `pk` reste accepté par
        # compatibilité des appelants de cette fonction, et n'a plus d'effet.
        return (f"def {nom}(request, *args, **kwargs):\n"
                f"    \"\"\"TROU DE GLU {mark} — politique d'app non conventionnelle.\"\"\"\n"
                f"    return JsonResponse({{'error': {stub_msg!r}}}, status=501)")

    def stub_class(nom):
        # Vue de CLASSE hors convention (`views.X.as_view()` dans l'URLconf) : le bouchon doit
        # être une classe à `as_view`, sinon le urls généré ne s'importe pas.
        return (f"class {nom}(View):\n"
                f"    \"\"\"TROU DE GLU {mark} — vue de classe non conventionnelle.\"\"\"\n"
                f"    def dispatch(self, request, *args, **kwargs):\n"
                f"        return JsonResponse({{'error': {stub_msg!r}}}, status=501)")

    # ── Découpage colonnes ↔ conteneur JSON du schéma (idiome params_storage) ──
    # Ne décide ici que de ce qui s'ÉMET (l'aplatissement du conteneur dans `_decorer`) : les
    # listes de noms, elles, sont LUES à l'exécution par le module généré (`_SETTING_NAMES`…).
    body = manifest.get('body') or {}
    _schemas = (body.get('params') or {}).get('schemas') or {}
    _schema_prim = _schemas.get((body.get('params') or {}).get('primary') or '') or []
    _noms_schema = [str(p.get('name')) for p in _schema_prim
                    if isinstance(p, dict) and p.get('name')]
    _champs_modeles = {m.get('name'): {f.get('name') for f in (m.get('fields') or [])}
                       for m in ((body.get('data') or {}).get('models') or [])
                       if isinstance(m, dict)}
    _champs_item = _champs_modeles.get(item) or set()
    hors_colonnes = [n for n in _noms_schema
                     if n not in _champs_item and n not in d['params_fields']]
    conteneur_options = 'options' if ('options' in _champs_item and hors_colonnes) else None

    # ── Réglages d'un élément NAISSANT — la cascade COMMUNE (2026-10-18) ──
    # L'élément naît COMPLET (`ROADMAP §23.2quater`) par `user_settings.new_element_settings` :
    # défauts du schéma applicables à la nature détectée ← préférences du volet de l'auteur ←
    # ce qui est posté, coercés par le schéma. Ce gabarit en émettait jusque-là sa propre copie
    # (`_reglages_du_depot`, recopiée du converter réel le 31/08), avec les noms de réglages figés
    # à la génération — le reste n°4 du `PROJECT_STATUS §CLÔTURE 2026-09-27`. La nature détectée
    # n'est jamais écrasée (la détection prime). Un DÉPÔT garde aussi ce qu'il poste comme
    # mémoire du volet (`save_panel_settings`) : le geste du transcriber (`_deposit_settings`).
    contexte_nature = f"{{{nature_champ!r}: nature}}" if nature_champ else 'None'
    # Une page à plusieurs domaines (`page_domains`) : l'élément NAÎT avec le schéma et la mémoire
    # de volet de SON domaine. Son domaine est la règle de la card (`element_domain_or_first`), lue
    # sur un témoin non sauvé qui porte ce que la spec de détail regarde (`params_schema.field`) —
    # la nature détectée quand c'est elle, sinon ce que le dépôt poste (l'idiome de l'anonymizer et
    # de l'imager réels). Une spec qui désigne le domaine sans champ : le premier domaine.
    multi = bool(page_domains(body))
    _form = ((body.get('inspector') or {}).get('detail_spec') or {}).get('params_schema')
    spec_field = str(_form.get('field') or '') if isinstance(_form, dict) else ''
    known_nature = 'nature' if spec_field and spec_field == nature_champ else "''"
    posted_value = (f'(post.get({spec_field!r}) if post is not None else None)' if spec_field
                    else 'None')
    bloc_domaine = '' if not (multi and _noms_schema) else f'''

def _birth_domain(nature='', post=None):
    """Le domaine où NAÎT un élément — celui que la card POSTE (`domain`, son lot et son URL, comme
    les pages réelles), sinon la règle de la card, sur un témoin non sauvé."""
    from wama.common.utils.app_modes import element_domain_or_first, get_domains
    posted = (post.get('domain') if post is not None else None) or ''
    if posted and posted in [d.get('id') for d in get_domains('{app}')]:
        return posted
    value = {posted_value} or {known_nature}
    return element_domain_or_first({item}(**({{{spec_field!r}: value}} if value else {{}})))
'''
    # … et l'élément d'un domaine POSTÉ naît avec le champ qui le range dans ce domaine
    # (`app_modes.domain_birth_field`, la table de la spec lue à l'envers) — 2026-11-19.
    birth_field = ('' if not multi else '''
    from wama.common.utils.app_modes import domain_birth_field
    _born = domain_birth_field('{app}', domain) if post is not None and post.get('domain') == domain else None
    if _born:
        values.setdefault(_born[0], _born[1])'''.replace('{app}', app))
    birth = ('' if not multi else f'''
    from wama.common.utils.app_modes import domain_schema
    domain = _birth_domain(nature, post)
    schema = domain_schema('{app}', domain)''')
    birth_schema = 'schema' if multi else '_SCHEMA'
    birth_scope = ', domain=domain' if multi else ''
    retrait_nature = f"\n    values.pop({nature_champ!r}, None)" if nature_champ else ''
    bloc_reglages = '' if not _noms_schema else bloc_domaine + f'''

def _element_settings(user, nature='', post=None, inputs=None):
    """Les réglages d'un élément NAISSANT (dépôt, lot, résultat instantané) — la cascade COMMUNE
    `user_settings.new_element_settings` ; la nature détectée n'est jamais écrasée. `inputs` :
    les fichiers reçus par port, qui PROPOSENT leurs réglages (`Param.default_from`)."""
    from wama.common.utils.user_settings import new_element_settings{birth}
    values = new_element_settings(user, '{app}', {birth_schema}, {item}, post=post,
                                  context={contexte_nature}, options_field=_OPTIONS_FIELD,
                                  inputs=inputs{birth_scope}){retrait_nature}{birth_field}
    return values


def _deposit_settings(user, nature, post, inputs=None):
    """Un DÉPÔT : ce qu'il poste devient la mémoire du volet (`save_panel_settings`) — sauf ce
    qu'un curseur y a écrit, lu d'après la nature —, puis l'élément naît par la cascade commune."""
    from wama.common.utils.user_settings import save_panel_settings{birth}
    save_panel_settings(user, '{app}', {birth_schema}, post, context={contexte_nature}, inputs=inputs{birth_scope})
    return _element_settings(user, nature, post, inputs)
'''
    # Une app sans champ de nature n'a rien à lire (`kwargs.get('', '')` s'émettait).
    arg_nature = f"kwargs.get({nature_champ!r}, '')" if nature_champ else "''"
    # Le fichier reçu (`f`, dans les deux formes de dépôt) est passé sous son PORT — le nom que la
    # card lui donne et que nomme `Param.default_from` (2026-10-29) ; le champ d'entrée à défaut.
    work_port_key = repr(d['entry'].get('work_port') or d['input_field'])
    up_reglages = '' if not _noms_schema else f'''
    kwargs.update(_deposit_settings(user, {arg_nature}, request.POST{'' if settings_only else f', {{{work_port_key}: f}}'}))'''
    # Méta COMMUNES aux filles pour la card MÈRE (slot `meta_template` de _batch_card.html —
    # mécanisme du PARC : transcriber calcule ses common_* dans l'extra de
    # build_batches_list, « valeur si partagée par toutes les filles, sinon Mixte »).
    # Dérivation SCHÉMA-driven ici : mêmes chips que les filles (brique card_chips), retenus
    # quand TOUTES les filles s'accordent — la jumelle ne passait pas le slot, mère sans
    # réglages (constat Fabien 31/08 : « c'est déjà acté et en place, juste à câbler »).
    # Une page à plusieurs domaines (`page_domains`) : chaque card lit le schéma de SON domaine
    # (`app_modes.element_schema`, la lecture des apps réelles) — un lot ne mêle pas les natures,
    # son premier élément dit le schéma de ses réglages communs.
    import_schema = ('from wama.common.utils.app_modes import element_schema' if multi
                     else f'from .params import {schema_symbole}')
    schema_of_item = 'element_schema(item)' if multi else schema_symbole
    ligne_commun = '' if not _noms_schema else (f'''
            try:
                from wama.common.utils.card_chips import common_chips_for_items as _ccfi
                from wama.common.utils.app_modes import element_schema as _es
                _cc = _ccfi(items, _es(items[0]) if items else [])
            except Exception:
                _cc = {{}}''' if multi else f'''
            try:
                from wama.common.utils.card_chips import common_chips_for_items as _ccfi
                from .params import {schema_symbole} as _sch_m
                _cc = _ccfi(items, _sch_m)   # items déjà _decorer-és : valeurs aplaties
            except Exception:
                _cc = {{}}''')
    # Le contexte PAR DOMAINE de la page : ses lots (`batch_common.batches_by_domain`), son schéma
    # et les réglages retenus de son volet — lus de la déclaration à l'exécution, aucun domaine
    # n'est écrit ici.
    domain_context = '' if not multi else f'''
        from wama.common.utils.app_modes import domain_schema
        from wama.common.utils.batch_common import batches_by_domain
        from wama.common.utils.user_settings import read_panel_settings as _rps
        domain_batches = batches_by_domain('{app}', batches_list)

        def _domain_match(dom):
            # L'appariement de la card de CE domaine : le select et les modèles de SON schéma.
            try:
                return json.dumps(card_match(
                    '{app}', (studio_node_ports('{app}') or {{}}).get('inputs') or [], domain=dom))
            except Exception:
                return '{{}}'

        domain_pages = {{
            dom: {{'params_json': json.dumps(domain_schema('{app}', dom)),
                  'panel_defaults': json.dumps(_rps(user, '{app}', domain_schema('{app}', dom),
                                                    domain=dom)),
                  'input_match': _domain_match(dom)}}
            for dom in domain_batches}}'''
    domain_keys = ('' if not multi else
                     "\n            'domain_batches': domain_batches, 'domain_pages': domain_pages,")
    cle_commun = ("'common_chips': _cc," if _noms_schema else "'common_chips': {},")
    # Défauts de FILE pour le volet (index) : les réglages du volet de l'auteur, par NOM de
    # param — la brique commune `read_panel_settings`, celle des routes JSON du volet.
    ligne_defauts = (("from wama.common.utils.user_settings import read_panel_settings\n"
                      f"        panel_defaults = json.dumps(read_panel_settings(user, '{app}', _SCHEMA))")
                     if _noms_schema else "panel_defaults = '{}'")
    # Le volet de la card qui a posté le lot (`formDataBuilder` du gabarit généré) : ses réglages et
    # le DOMAINE où naît l'élément (`_birth_domain` le lit du POST), comme pour un dépôt. Sans le POST,
    # un lot posé sur la card vidéo d'`imager_01` naissait image (2026-11-19).
    # Et ceux de SA LIGNE par-dessus (`line_post`, 2026-12-04) : ils étaient lus puis perdus.
    line_schema = (f"domain_schema('{app}', _birth_domain({arg_nature}, request.POST))" if multi else '_SCHEMA')
    bc_reglages = '' if not _noms_schema else f'''
                kwargs.update(_element_settings(user, {arg_nature}, line_post(
                    request.POST, ligne, {line_schema}, avertissements)))'''
    settings_schema = line_schema if _noms_schema else '_SCHEMA'     # celui d'une app sans entrée
    bc_domain_import = ('' if not (multi and _noms_schema) else
                        '\n    from wama.common.utils.app_modes import domain_schema')
    bc_judged = '' if not _noms_schema else '''
    _element_settings(user, post=request.POST)      # les réglages du LOT, jugés une fois : 400, rien n'est créé
'''

    # ── Corps conventionnels (idiomes MESURÉS, paramétrés) ─────────────────────
    vues = {}
    # ENVELOPPEMENT DES ORPHELINS — convention commune, et non un détail (2026-08-22).
    # `batch_common.auto_wrap_orphans` la formule : « chaque orphelin → SON batch-of-1, la
    # règle depuis 2026-08-14 (10 apps) », et `build_batches_list` s'y adosse (« une card
    # isolée est déjà auto-enveloppée dans son propre batch »). L'app générée l'ignorait et
    # laissait des items HORS LOT : `apply_queue_sort_filter` lit alors `b['obj'].created_at`
    # sur un None et la file entière tombe en AttributeError — un seul item isolé suffisait.
    # Le contrat de la brique n'était pas trop strict, c'est la vue générée qui le violait.
    # Les DEUX formes de file passent par les MÊMES briques (2026-11-06) : `auto_wrap_orphans` et
    # `build_batches_list` prennent la FK DIRECTE depuis le 2026-11-02 (R207 — le converter, seule
    # source de cette forme, y écrivait sa boucle et sa file à la main, et ce gabarit les recopiait :
    # sans les attentes de ressources, les résultats périmés, l'évaluation ni la référence du lot).
    # La brique construit la file : les entrées sont les LIAISONS (ou les éléments eux-mêmes en
    # forme directe), l'élément voyage sous `elem` (alias posé par la brique) et se décore là. Le
    # `extra` rend les réglages communs que la card MÈRE lit ; son ETA agrégée (`eta_ids`) vient de
    # la brique (2026-10-16).
    # Les éléments RUNNING orphelins se RÉCONCILIENT au chargement, comme sur les pages des dix
    # apps (`process_control.reconcile_queue_of`, 2026-10-30 : la vue générée ne le faisait pas).
    work_attr = f"'{link_fk}'" if is_link else 'None'
    # Les noms de réglages : ceux du schéma de l'app — ou, quand sa page porte plusieurs domaines,
    # ceux de TOUS ses schémas (`app_modes.app_schemas`) : la ⚙ pose les colonnes du schéma de
    # l'élément (`element_schema`, que la fabrique appelle par élément), parmi cette union.
    setting_names = ("_SETTING_NAMES = [p['name'] for p in _SCHEMA if p.get('name')]" if not multi else
                     f'''from wama.common.utils.app_modes import app_schemas as _app_schemas
from wama.common.utils.app_modes import element_schema as _element_schema
_SETTING_NAMES = list(dict.fromkeys(p['name'] for _dom, _sch in _app_schemas('{app}')
                                    for p in _sch if p.get('name')))''')
    index_head = f'''class IndexView(View):
    def get(self, request):
        user = _user(request)
        _auto_wrap_orphans(user)
        from wama.common.utils.process_control import reconcile_queue_of
        reconcile_queue_of({item}, user)

        def _extra(b, liens, items):
            for e in items:
                _decorer(e){ligne_commun}
            return {{{cle_commun}}}

        batches_list = build_batches_list(user, batch_model={batch}, work_attr={work_attr},
                                          items_related='{items_related}', order_by='-id',
                                          extra=_extra)
        queue_count = sum(len(b['items']) for b in batches_list)
        batches_list, q_sort, q_filter = apply_queue_sort_filter(
            request, batches_list,
            name_of=lambda b: ({name_expr.replace('j.', 'b["items"][0].elem.')}
                               if b['items'] and b['items'][0].elem else ''))
        try:'''
    # `index` existe AUSSI comme FONCTION : l'imager route `path('', views.index)` (pas de
    # classe) — sans l'alias, le urls généré ne s'importait pas (`AttributeError: no attribute
    # 'index'`, page en 404, mesuré sur imager_01 le 22/09). Une ligne, pour toutes les apps.
    vues['index'] = index_head + f'''
            from .params import {schema_symbole}
            params_json = json.dumps({schema_symbole})
        except Exception:
            params_json = '[]'
        # Défauts des prochains dépôts (paramètres de FILE) : la MÊME cascade que le dépôt
        # lui-même (défauts du schéma ← user_settings), sans nature ni POST — le volet les
        # montre hors sélection, WamaImport les POSTE (extraFields), la boucle est fermée.
        {ligne_defauts}
        # Appariement entrée ↔ modèle de la card (2026-11-06) : la lecture COMMUNE que sert la modale
        # d'entrée du Studio (`input_match.card_match`) — le select de modèle du schéma, son domaine
        # au catalogue, les ports de la card qu'il juge ; `{{}}` quand il n'y a rien à apparier.
        try:
            from wama.common.app_registry import studio_node_ports
            from wama.common.utils.input_match import card_match
            input_match = json.dumps(card_match(
                '{app}', (studio_node_ports('{app}') or {{}}).get('inputs') or []{match_scope}))
        except Exception:
            input_match = '{{}}'{domain_context}
        # TROU DE GLU {mark} — contexte SPÉCIFIQUE d'app (profils, formats…) non généré :
        # le gabarit ne fournit que le contexte CONVENTIONNEL de file.
        return render(request, '{app}/index.html', {{
            'batches_list': batches_list, 'queue_count': queue_count,
            'q_sort': q_sort, 'q_filter': q_filter, 'params_json': params_json,
            'panel_defaults': panel_defaults, 'input_match': input_match,{domain_keys}{element_keys}
        }})


index = IndexView.as_view()   # la même vue sous forme de FONCTION (route `views.index`)'''
    if prefix:
        # L'élément d'un domaine à routes propres n'a pas de page : la page de l'app le montre dans
        # le volet de SON domaine, et sa vue lui demande ce contexte (`_element_pages`, `render_views`).
        get_body = vues['index'].split('\n', 2)[2].split("\n        return render(request,")[0]
        vues['page_context'] = ('def _page(request):\n'
                                + '\n'.join(line[4:] if line.startswith('    ') else line
                                            for line in get_body.split('\n'))
                                + "\n    return {'batches_list': batches_list, 'queue_count': queue_count,"
                                "\n            'params_json': params_json, 'panel_defaults': panel_defaults,"
                                "\n            'input_match': input_match}")

    # Le dépôt ENVELOPPE à la création sur la forme à liaison (idiome des 9 apps réelles :
    # `wrap_in_batch` après `create`) ; la forme directe laisse `_auto_wrap_orphans` le faire
    # au chargement de la page (idiome converter).
    up_wrap = (f"\n    wrap_in_batch(item, batch_model={batch}, item_model={link}, fk_name='{link_fk}')"
               if is_link else '')
    # TÉLÉVERSÉ ou DÉSIGNÉ (médiathèque, glisser depuis l'arbre) — brique `received_inputs`, comme
    # les sources (`enhancer.upload`, 2026-09-30) et la forme attache ci-dessous. Lire
    # `request.FILES` seul répondait « Aucun fichier fourni » au glisser depuis l'arbre
    # (`<jumelle>.tree_drop`, 2026-11-18).
    # Sous l'id du port de travail que la card déclare (`received_work` : le contrat du créateur
    # dérivé de la card, 2026-11-26), ou sous `file`, le nom d'une dépose (`WamaImport`).
    # Les ports qui ACCOMPAGNENT le fichier déposé (le contexte du Describer, 2026-12-03) : par le
    # geste commun des vues écrites à la main, une fois l'élément créé. Jusque-là cette forme ne
    # recevait que le fichier de travail : un contexte posté à `describer_01` se perdait.
    def stored_ports(ports):
        if not ports:
            return ''
        return ("\n    from wama.common.utils.port_fields import store_received_ports"
                f"\n    _avert = ' ; '.join(filter(None, (_avert, store_received_ports("
                f"\n        request, user, item, '{app}', ports={tuple(ports)!r}))))")
    # Le fichier reçu se pose dans SA colonne ; ceux qu'une card garde ensemble, à leur rang dans la table.
    up_given = '' if d['kept_port'] else f", '{d['input_field']}': f.value"
    up_stored = (f"""from wama.common.utils.port_fields import store_port_inputs
    store_port_inputs(item, '{d['kept_port']}', received)   # tous les fichiers de la card, dans l'ordre"""
                 if d['kept_port'] else f"f.record(item, '{d['input_field']}')   # provenance d'un fichier DÉSIGNÉ")
    bc_stored = (f"""obj = {item}.objects.create(**kwargs)
                from wama.common.utils.media_paths import designate
                from wama.common.utils.port_fields import store_port_inputs
                store_port_inputs(obj, '{d['kept_port']}', [designate(src, user, '{app}')])""" if d['kept_port'] else
                 f"""# Un fichier DÉJÀ dans l'arbre de l'utilisateur est POINTÉ, jamais recopié (règle de
                # Fabien, 2026-09-23 puis 2026-12-21) : la brique décide, le site ne sait rien.
                _dest, rel = reference_or_copy(absolu, '{app}', user.id, 'input')
                {f"kwargs['{d['name_field']}'] = _dest.name" if d['name_field'] else "pass"}
                obj = {item}.objects.create(**kwargs)
                obj.{d['input_field']}.name = rel
                obj.save(update_fields=['{d['input_field']}'])
                # Provenance : l'entrée se souvient de sa source (brique commune, 2026-09-23 —
                # le lot généré était le dernier site de copie sans trace, D20/D21).
                from wama.common.utils.provenance import kind_of, record_origin
                record_origin(rel, kind=kind_of(_rel_src), ref=_rel_src, source_path=str(absolu))""")
    if settings_only:
        # Aucun port d'entrée : l'élément naît de ses SEULS réglages, par la même cascade que partout
        # (`_deposit_settings`). Un fichier posté ici n'a pas de place : il se refuse, il ne se perd pas.
        vues['upload'] = f'''@require_POST
def upload(request):
    """Ajout à la file d'un élément décrit par ses SEULS réglages — l'app ne déclare aucun port
    d'entrée (`card_entry`). Rien n'est lancé : on ajoute, on règle, puis ▶."""
    if request.FILES:
        return JsonResponse({{'error': "Cette app n'a pas d'entrée : ses réglages suffisent."}}, status=400)
    user = _user(request)
    kwargs = {{'user': user}}{up_reglages}
    item = {item}.objects.create(**kwargs){up_wrap}
    return JsonResponse({{'id': item.id, 'status': item.status, 'warning': ''}})'''
    else:
        vues['upload'] = f'''@require_POST
def upload(request):
    from wama.common.utils.media_paths import received_work
    user = _user(request)
    received = received_work(request, user, '{app}', 'file')
    if not received:
        return JsonResponse({{'error': received.refusal or 'Aucun fichier fourni'}}, status=400)
    f = received[0]
    kwargs = {{'user': user{up_given}}}
    {f"kwargs['{d['name_field']}'] = f.name" if d['name_field'] else ''}
    {up_nature}{up_reglages}
    item = {item}.objects.create(**kwargs){up_wrap}
    {up_stored}{stored_ports(d['reference_ports'])}
    return JsonResponse({{'id': item.id, 'status': item.status, 'warning': _avert}})'''
    if d['entry']['adds'] and not settings_only:
        # Formes ATTACHE et MIXTE : la consigne et les réglages arrivent par la cascade (POST >
        # défauts), le fichier est FACULTATIF et peut être DÉSIGNÉ (médiathèque) — brique
        # `received_inputs`, celle des vues de création du composer et de l'avatarizer. La même vue
        # reçoit le DÉPÔT d'une card mixte (le fichier seul, posté sous `file`). Rien n'est lancé :
        # on ajoute, on règle, puis ▶ (CARD_DESIGN §11.11, règle des deux temps).
        p_field = d['entry']['prompt_field']
        vide = (f"not str(kwargs.get('{p_field}') or '').strip()" if p_field else 'True')
        # URL d'un port (`WamaApp.addToQueue` la poste sous `source_url` quand l'élément peut la
        # garder — même condition qu'au gabarit) : téléchargée dès la création (`source_ingest`).
        has_url = 'source_url' in d['champ_noms']
        ligne_url = ("\n    _url = (request.POST.get('source_url') or '').strip()"
                     "\n    if f is None and _url:\n        kwargs['source_url'] = _url"
                     if has_url else '')
        if has_url:
            vide += " and not kwargs.get('source_url')"
        if optional_entry:
            vide = 'received.refusal'      # rien donné = ses réglages suffisent ; un fichier refusé se dit
        # Ports secondaires : rangés une fois l'élément créé, chacun sous son nom de port, par le
        # geste commun des vues écrites à la main (`port_fields.store_received_ports`, 2026-12-03 —
        # cette vue en tenait sa propre boucle, sans « garder aussi dans mon RAG » ni réserve par
        # port). Chacun va là où le LECTEUR le dit : sa colonne, provenance comprise, ou la table
        # commune des entrées, un rang par fichier. Un port secondaire ne suffit pas à créer
        # l'élément (une référence de forme n'est pas une consigne).
        sec = d['secondary_fields']
        record_sec = stored_ports(sec)
        # La CONSIGNE vient de la card seule : passée par la cascade, une consigne vide
        # retomberait sur la DERNIÈRE consigne enregistrée, et chaque ajout l'enregistrerait
        # comme défaut du suivant. Elle sort du POST donné à la cascade et se pose après.
        # ⚠ `_poste` n'existe QUE s'il y a une consigne à retirer (2026-10-16) : la substitution
        # était faite pour toute app, la définition seulement avec `p_field` — une app SANS champ
        # de consigne (translate_01 : on dépose un texte, pas une consigne) levait `NameError:
        # name '_poste' is not defined` à chaque ajout, en 500.
        # Le port de TRAVAIL se reçoit sous le nom que la card lui donne (son id de port,
        # `d['entry']['work_port']`), comme les ports secondaires ci-dessus ; sa COLONNE reste
        # `input_field`. Lu sous la colonne, un fichier joint depuis la card n'arrivait jamais
        # (`work_audio` posté, `audio_input` lu : « Rien à ajouter » sur avatarizer_01, mesuré le
        # 2026-11-23 au balayage des jumelles, rouge depuis le 2026-10-26).
        work_post = d['entry'].get('work_port') or d['input_field']
        att_reglages = up_reglages
        if p_field:
            # Le texte se lit sous l'id de son PORT, puis sous son champ (`media_paths.posted_port`,
            # 2026-12-01) : la card poste le champ, l'outil d'ajout le port. Lu sous le champ seul,
            # un texte donné par l'assistant à une card dont le port ne porte pas le nom de sa
            # colonne (`work_text` → `text_content` de synthesizer_01) répondait « Rien à ajouter ».
            names = list(dict.fromkeys(n for n in (d['entry'].get('text_port'), p_field) if n))
            att_reglages = (f"\n    _poste = request.POST.copy()"
                            + ''.join(f"\n    _poste.pop('{n}', None)" for n in names)
                            + up_reglages.replace('request.POST', '_poste')
                            + "\n    from wama.common.utils.media_paths import posted_port"
                            + f"\n    kwargs['{p_field}'] = posted_port(request, "
                            + ', '.join(repr(n) for n in names) + ")")
        # Un CONTENU saisi (`content_port`, 2026-11-29 — décision de Fabien du 2026-11-26 : la
        # consigne reste une valeur, le contenu saisi devient un fichier) : une fois la card créée,
        # son texte devient le `.txt` de son port (`port_fields.store_typed_content` : la colonne du
        # port, sinon la table commune des entrées) ; le champ de la saisie en reste le cache. Quand
        # ce port est aussi celui du fichier joint (un document VERSÉ, le synthesizer), le document
        # prime : il est gardé tel quel.
        typed_lines = ''
        if p_field and d['entry'].get('content_port'):
            alone = 'f is None and ' if d['entry']['content_port'] == work_post else ''
            typed_lines = (f"\n    if {alone}kwargs.get('{p_field}'):"
                           "\n        from wama.common.utils.port_fields import store_typed_content"
                           f"\n        store_typed_content(item, kwargs['{p_field}'])")
        # Un CONTENU texte qui n'est PAS la saisie de la card (2026-12-01 : les paroles du composer,
        # à côté de sa description) : posté sous son port (l'outil d'ajout, le Studio) ou sous son
        # cache déclaré (`inspector.port_caches`), il devient le `.txt` de son port une fois
        # l'élément créé — la même règle que la saisie, pour le second texte.
        from wama.common.app_registry import is_content_token
        from wama.common.manifests.codegen.models_gen import declared_port_caches
        caches = declared_port_caches(body, d['item'])
        second = [(p['id'], caches[p['id']]) for p in ((body.get('ports') or {}).get('inputs') or [])
                  if p.get('id') and is_content_token(p['id']) and p['id'] != d['entry'].get('content_port')
                  and caches.get(p['id']) in d['champ_noms']]
        content_post = ''.join(
            f"\n    kwargs['{cache}'] = posted_port(request, '{port}', '{cache}') or kwargs.get('{cache}', '')"
            for port, cache in second)
        if content_post and 'posted_port' not in att_reglages:
            content_post = "\n    from wama.common.utils.media_paths import posted_port" + content_post
        for port, cache in second:
            # Un document VERSÉ sur ce port (rangé juste avant, port secondaire) prime : le texte ne
            # le remplace pas — la règle de la saisie principale (`alone`).
            versed = f" and not port_value(item, '{port}')" if port in sec else ''
            typed_lines += ("\n    from wama.common.utils.port_fields import port_value, store_typed_content"
                            f"\n    if kwargs.get('{cache}'){versed}:"
                            f"\n        store_typed_content(item, kwargs['{cache}'])")
        att_reglages += content_post
        vues['upload'] = f'''@require_POST
def upload(request):
    """Ajout à la file depuis la card d'entrée : consigne + fichier facultatif (téléversé ou
    désigné). Forme d'entrée déduite de l'obligation des ports du manifeste (`card_entry`)."""
    from wama.common.utils.media_paths import received_port
    user = _user(request)
    # Chaque port est posté sous SON nom (`addToQueue(ports: 'card')`, le créateur dérivé de la
    # card) ; `file` reste le nom d'une dépose (`WamaImport`), accepté en repli pour le port
    # principal. Le port principal sous son id EXACT (`received_port`) : une card à plusieurs ports
    # de travail (l'audio et l'avatar) ne prend jamais l'un pour l'autre.
    received = received_port(request, user, '{app}', '{work_post}', 'file')
    kwargs = {{'user': user}}
    f = received[0] if received else None
    if f is not None:
        kwargs['{d['input_field']}'] = f.value
        {f"kwargs['{d['name_field']}'] = f.name" if d['name_field'] else ''}
    if f is not None:
        {up_nature.replace(chr(10) + '    ', chr(10) + '        ')}
    else:
        _avert = received.refusal{att_reglages}{ligne_url}
    if f is None and {vide}:
        return JsonResponse({{'error': received.refusal or 'Rien à ajouter : écrivez une consigne '
                                       'ou joignez un fichier.'}}, status=400)
    item = {item}.objects.create(**kwargs){up_wrap}
    if f is not None:
        f.record(item, '{d['input_field']}')   # provenance d'un fichier DÉSIGNÉ{record_sec}{typed_lines}
    return JsonResponse({{'id': item.id, 'status': item.status, 'warning': _avert}})'''

    # RÉSULTAT INSTANTANÉ (2026-10-16, le Translator « à la DeepL » — capacité `instant_preview`,
    # `CARD_DESIGN §11.11 D bis`). La card l'appelle PENDANT la frappe : la glu de l'app
    # (`tasks.instant_result`) joue sur un élément NON enregistré — rien en file, rien en base.
    # Le texte vient de la card, les réglages de la MÊME cascade que l'ajout (la saisie retirée du
    # POST, comme pour une consigne). Sans champ de saisie, pas de corps : le bouchon 501 le dit.
    input_field = prompt_port_field(manifest.get('body') or {}, set(d['champ_noms']))
    if input_field:
        instant_settings = ''
        if _noms_schema:
            # La cascade SANS mémoire : la frappe n'écrit rien en base, préférences comprises —
            # c'est l'ajout à la file (le dépôt) qui les retient.
            instant_settings = ("\n    _posted = request.POST.copy()\n    _posted.pop('instant_text', None)"
                                "\n    kwargs.update(_element_settings(user, '', _posted))")
        vues['instant'] = f'''@require_POST
def instant(request):
    """Résultat INSTANTANÉ de la saisie (capacité `instant_preview`) : `tasks.instant_result`
    joué sur un élément NON enregistré — rien en file, rien en base. La card poste sa saisie sous
    `instant_text` (contrat de `wama-instant.js`) ; elle se pose ici dans le champ de l'app."""
    user = _user(request)
    text = (request.POST.get('instant_text') or '').strip()
    if not text:
        return JsonResponse({{'text': ''}})
    kwargs = {{'user': user}}{instant_settings}
    kwargs['{input_field}'] = text   # APRÈS les réglages : la saisie n'est jamais écrasée
    from .tasks import instant_result
    from django.http.response import HttpResponseBase
    try:
        result = instant_result({item}(**kwargs))
        # Un résultat SONORE se rend EN FLUX (« Écouter », 2026-12-01) : la glu rend la réponse
        # (`common/tts/streaming.speech_stream_response`), qui passe telle quelle.
        if isinstance(result, HttpResponseBase):
            return result
        return JsonResponse({{'text': result}})
    except NotImplementedError as exc:
        return JsonResponse({{'error': str(exc)}}, status=501)
    except Exception as exc:  # le modèle indisponible se DIT dans la zone, jamais un 500 muet
        return JsonResponse({{'error': f'Résultat indisponible : {{exc}}'}}, status=502)'''

    # APERÇU DE LOT — conventionnel, plus un stub (2026-08-22). Le parsing d'un fichier de lot
    # n'a jamais été une « politique d'app » : `batch_media_list_preview_response` fait tout le
    # travail (parse, nom de fichier, avertissements, JSON {items, warnings, count}) et c'est
    # déjà ce qu'appelle l'app en place. Sans cette route, le front ne peut RIEN faire d'un
    # fichier de lot — et il ne peut pas non plus décider qu'un texte n'en est pas un, puisque
    # c'est le `count == 0` du serveur qui le lui dit (batch-import.js:140).
    vues['batch_preview'] = '''@require_POST
def batch_preview(request):
    """Aperçu d'un fichier de lot AVANT création — brique commune, zéro code d'app."""
    from wama.common.utils.batch_parsers import batch_media_list_preview_response
    return batch_media_list_preview_response(request)'''
    line_entry = ', entry=True' if optional_entry else ''
    if d['entry']['settings_suffice']:
        vues['batch_preview'] = f'''@require_POST
def batch_preview(request):
    """Aperçu d'un fichier de lot AVANT création — une ligne est une ligne de RÉGLAGES ({
        "le fichier d'entrée y est facultatif" if optional_entry else "l'app n'a pas d'entrée"})
    : brique commune, zéro code d'app."""
    from wama.common.utils.batch_parsers import batch_settings_preview_response{bc_domain_import}
    return batch_settings_preview_response(request, {settings_schema}{line_entry})'''

    # CRÉATION DE LOT — conventionnelle, plus un stub (trou 22, 2026-08-22). L'aperçu marchait,
    # le bouton ne produisait rien : le dernier maillon bouchonné du chemin de lot. Rien de
    # neuf n'est écrit ici, tout existait —
    #   `parse_batch_file_from_request` (lecture du fichier, déjà utilisée par batch_preview),
    #   `reference_or_copy` (le fichier de l'arbre de l'utilisateur POINTÉ, copié sinon — la même
    #   décision que les apps réelles, 2026-12-21 : le générateur copiait toujours),
    #   `consolidate_arrival` (le regroupement à l'arrivée déclaré par la fabrique, un lot par
    #   nature — conventions §9 ; 2026-10-16, il était recopié ici).
    #
    # ⚠ UNE URL N'EST PAS TÉLÉCHARGÉE ICI. On enregistre la SOURCE ; le récepteur commun
    # (`source_ingest`, 2026-10-13) la télécharge dès la création, HORS de la requête, et
    # `ensure_local_input` rattrape en tête de tâche (idempotent, WAMA_INGEST). Deux raisons : la requête ne
    # part pas chercher N fichiers distants sous le nez de l'utilisateur (le converter, lui,
    # télécharge en eager et un lot de 30 URL y tient la requête ouverte), et le seul chemin de
    # téléchargement reste celui qui passe par la garde SSRF. Une app SANS ingest déclaré le dit
    # dans `warnings` plutôt que d'échouer en silence.
    # Fragments PRÉCALCULÉS (pas de f-string imbriquée : elle dépendrait de PEP 701 et se
    # relit mal — le gabarit doit rester lisible par qui n'écrit pas de générateur).
    _nom = d['name_field']
    bc_nom_url = (f"""if nom:
                    obj.{_nom} = nom
                    obj.save(update_fields=['{_nom}'])""" if _nom else "pass")
    # La nature et les réglages d'une ligne se jugent AVANT de copier son fichier (2026-12-04).
    # L'adresse d'abord ; le nom de fichier que la ligne donne tranche quand elle ne dit rien.
    # Une nature encore inconnue ('') n'est ni écrite ni signalée : le `derive` de l'ingest la
    # pose à l'arrivée du fichier. Seul un REFUS de la porte se dit.
    bc_nature_url = (f"""nature = _nature_url(src)
                if not nature and nom:
                    nature = _nature(nom) or None
                if nature:
                    kwargs['{nature_champ}'] = nature
                elif nature is None:
                    avertissements.append((nom or src) + ' : nature hors vocabulaire')"""
                     if nature_champ else "pass")
    bc_nature_fichier = (f"""nature = _nature(_Path(absolu).name)
                if nature:
                    kwargs['{nature_champ}'] = nature
                else:
                    avertissements.append(_Path(absolu).name + ' : nature hors vocabulaire')"""
                         if nature_champ else "pass")
    bc_nature = (f"str(getattr(o, '{nature_champ}', '') or '')" if nature_champ else "''")
    # ⚠ ÉMISE COMME FONCTION NOMMÉE, plus comme lambda inline (2026-09-04). Ce n'est pas du
    # style : elle servait DEUX consommateurs — le groupement à l'import (`nature_of`) et la
    # fusion par glisser-déposer (`group_key` de la fabrique de manipulation) — et une lambda
    # inline ne se partage pas : import refusant de mélanger les natures, drag&drop les
    # mélangeant. Depuis le 2026-10-16 l'import passe lui-même par la fabrique
    # (`consolidate_arrival`) : un seul consommateur, `group_key`, pour les deux gestes.
    # ⚠ NOM DISTINCT de `bloc_nature` (plus haut), qui porte `def _nature` et `def _nature_url`.
    # Ma première graphie réutilisait ce nom et l'ÉCRASAIT : l'app générée perdait son
    # vocabulaire d'entrée et sa détection de nature, tout en gardant les appels `_nature(...)`
    # — donc un NameError à la première utilisation. Trois tests de `tests_codegen_lot` l'ont
    # dit tout de suite ; à l'œil, le diff n'avait l'air que d'un ajout.
    bloc_nature_de_lot = f'''def _nature_de_lot(o):
    """Nature de l'élément — ce qui peut cohabiter dans un lot.

    UNE déclaration, lue par la fabrique de manipulation de file (`group_key`) pour ses DEUX
    gestes : le regroupement à l'arrivée et la fusion par drag&drop."""
    return {bc_nature}'''
    # Émis sous CHAQUE orthographe admise (`urls_gen.ROUTE_ALIASES` : composer dit
    # `import_batch`) — même doctrine que `stop`/`cancel` : le corps est la convention, le nom
    # est lu au manifeste. L'assemblage plus bas ne retient que le nom déclaré par l'app.
    for _nom_bc in route_variants('batch_create'):
        vues[_nom_bc] = f'''@require_POST
def {_nom_bc}(request):
    """Crée N éléments depuis un fichier de lot, puis les regroupe — briques communes."""
    from pathlib import Path as _Path
    from django.conf import settings as _settings
    from wama.common.utils.batch_parsers import line_post, parse_batch_file_from_request
    from wama.common.utils.media_paths import InputRefused, designated_source, reference_or_copy
    from wama.common.utils.source_ingest import is_remote{bc_domain_import}

    user = _user(request)
    try:
        lignes, avertissements = parse_batch_file_from_request(request)
    except ValueError as e:
        return JsonResponse({{'error': str(e)}}, status=400)
    if not lignes:
        return JsonResponse({{'error': 'Aucun élément valide trouvé dans le fichier'}}, status=400)
{bc_judged}
    # Clé 'source' (défaut 'source_url') — c'est celle que lit `ensure_local_input`
    # (source_ingest.py:77) et celle que porte le manifeste (`processing.ingest`).
    # On vérifie AUSSI que le champ existe : un modèle généré avant le 2026-08-22 peut
    # déclarer l'ingest sans porter le champ, et écrire dans un attribut fantôme
    # échouerait à la création avec un message illisible.
    ingest = getattr({item}, 'WAMA_INGEST', None) or {{}}
    champ_source = ingest.get('source') or ('source_url' if ingest else '')
    if champ_source and not any(f.name == champ_source for f in {item}._meta.get_fields()):
        champ_source = ''
    racine = _Path(_settings.MEDIA_ROOT).resolve()
    crees = []
    for ligne in lignes:
        src = (ligne.get('path') or '').strip()
        if not src:
            continue
        try:
            kwargs = {{'user': user}}
            if is_remote(src):
                if not champ_source:
                    avertissements.append('URL non prise en charge (app sans ingest) : ' + src)
                    continue
                kwargs[champ_source] = src
                nom = (ligne.get('filename') or '').strip()
                {bc_nature_url}{bc_reglages}
                obj = {item}.objects.create(**kwargs)
                {bc_nom_url}
            else:
                try:
                    # La désignation commune : lisible par CE compte, pas seulement confinée.
                    absolu, _rel_src = designated_source(src, user)
                except InputRefused:
                    avertissements.append('Introuvable ou inaccessible : ' + src)
                    continue
                {bc_nature_fichier}{bc_reglages}
                {bc_stored}
            crees.append(obj)
        except Exception as e:                 # un réglage de la ligne refusé compris : elle est écartée
            avertissements.append(src + ' : ' + str(e))

    # La NATURE de l'entrée est renseignée plus haut, dans LES DEUX branches (URL et fichier),
    # par `_nature` — et `upload` la renseigne pareillement. Doter un seul des deux chemins est
    # ce qui a produit les trois derniers défauts de codegen ; le groupement ci-dessous en
    # dépend directement (`nature_of` lisait un champ que personne n'écrivait, donc UN lot
    # fourre-tout au lieu d'un lot par nature). Le regroupement est celui de la FABRIQUE
    # déclarée plus bas (`group_key`, `batch_extra`) : `consolidate_arrival`, commun aux apps.
    if not crees:                          # aucune ligne retenue : 400, le motif de chacune
        from wama.common.utils.batch_parsers import NoLineRetained
        raise NoLineRetained(avertissements)
    from wama.common.utils.queue_manipulation import consolidate_arrival
    lots = consolidate_arrival({item}, [o.id for o in crees], user)
    return JsonResponse({{'success': True, 'count': len(crees),
                         'batches': len(lots), 'warnings': avertissements}})'''

        if settings_only:
            # Une ligne = un élément décrit par ses réglages : les briques des vues écrites à la main
            # (`born_lines` juge chaque ligne AVANT que rien ne soit créé), sans fichier ni adresse.
            vues[_nom_bc] = f'''@require_POST
def {_nom_bc}(request):
    """Crée un élément par ligne de RÉGLAGES d'un fichier de lot, puis les regroupe — briques communes
    (l'app n'a pas d'entrée)."""
    from wama.common.utils.batch_parsers import (born_lines, parse_batch_file_from_request,
                                                 settings_batch_parser)
    from wama.common.utils.queue_manipulation import consolidate_arrival{bc_domain_import}

    user = _user(request)
    schema = {settings_schema}
    try:
        lines, warnings = parse_batch_file_from_request(request, parser=settings_batch_parser(schema))
    except ValueError as e:
        return JsonResponse({{'error': str(e)}}, status=400)
    if not lines:
        return JsonResponse({{'error': ' · '.join(warnings) or 'Aucune ligne dans le fichier'}}, status=400)
{bc_judged}
    born = born_lines(lines, request.POST, schema,
                      lambda posted, _line: {'_element_settings(user, post=posted)' if _noms_schema else '{}'}, warnings)
    created = [{item}.objects.create(user=user, **settings) for _line, settings in born]
    batches = consolidate_arrival({item}, [o.id for o in created], user)
    return JsonResponse({{'success': True, 'count': len(created),
                         'batches': len(batches), 'warnings': warnings}})'''
        elif optional_entry:
            # La même ligne de réglages, qui peut DONNER le fichier de l'élément : reçu par les briques des
            # vues écrites à la main (`line_file_ports` → `line_file_inputs` → `attach_line_inputs`, comme le
            # composer), jugé avec les réglages, AVANT toute création.
            born_settings = '_element_settings(user, post=posted)' if _noms_schema else '{}'
            nature_line = (f"\n        if line.get('input'):\n            settings['{nature_champ}'] = _nature(line['input'])"
                           if nature_champ else '')
            vues[_nom_bc] = f'''@require_POST
def {_nom_bc}(request):
    """Crée un élément par ligne d'un fichier de lot — ses RÉGLAGES, et le fichier qu'elle donne s'il y en a
    un (l'entrée est facultative) —, puis les regroupe : briques communes."""
    from wama.common.utils.batch_parsers import (attach_line_inputs, born_lines, line_file_inputs,
                                                 line_file_ports, parse_batch_file_from_request,
                                                 settings_batch_parser)
    from wama.common.utils.queue_manipulation import consolidate_arrival{bc_domain_import}

    user = _user(request)
    schema = {settings_schema}
    try:
        lines, warnings = parse_batch_file_from_request(request, parser=settings_batch_parser(schema, entry=True))
    except ValueError as e:
        return JsonResponse({{'error': str(e)}}, status=400)
    if not lines:
        return JsonResponse({{'error': ' · '.join(warnings) or 'Aucune ligne dans le fichier'}}, status=400)
{bc_judged}
    def _born(posted, line):
        settings = {born_settings}{nature_line}
        return settings, line_file_inputs(user, '{app}', line_file_ports('{app}', line), model={item})

    created = []
    for _line, (settings, given) in born_lines(lines, request.POST, schema, _born, warnings):
        item = {item}.objects.create(user=user, **settings)
        attach_line_inputs(item, *given)
        created.append(item)
    batches = consolidate_arrival({item}, [o.id for o in created], user)
    return JsonResponse({{'success': True, 'count': len(created),
                         'batches': len(batches), 'warnings': warnings}})'''

    # ▶ d'UN process (P5, `ROUTE §10.6` 5.1) — app qui déclare son pipeline (à UN process aussi depuis
    # le 2026-12-26 : c'est la ligne d'exécution qui garde le modèle et la graine joués ; il se
    # lit par la CLÉ, `pipeline_decl`) : la fabrique COMMUNE `make_process_start_view`, comme les
    # six apps réelles. Seules les sorties DÉCLARÉES du process lancé sont remplacées
    # (`reset_outputs`) ; la sortie d'un amont reste — c'est ce qu'un lancement borné reprend.
    from wama.common.manifests.codegen.pipeline_decl import declared_pipeline, process_specs
    _pipeline, _ = declared_pipeline(app)
    if _pipeline and process_specs(_pipeline):
        vues['start_process'] = f'''def _reset_for_process(item, process):
    """Remise à zéro d'un ▶ borné, sous le verrou (`begin_processing`)."""
    from .function_specs import PIPELINE
    PIPELINE.reset_outputs(item, (process,))
    item.{progress} = 0
    item.error_message = ''


start_process = make_process_start_view(
    work_model={item}, task_for=lambda _item: {task}, get_user=_user,
    reset_for_process=_reset_for_process)'''

    # ▶ de la card, ▶ et 🗑 de la file : les vues de la fabrique COMMUNE déclarée en tête
    # (`_iv`, `item_views.make_item_views`, ROUTE §11 #39, 2026-10-29) — celle des dix apps.
    # Le gabarit écrivait ses trois corps, et « tout lancer » sans verrou (critère `anti_race`).
    # L'accès à l'app se juge au middleware, pour toutes ses routes : aucune vue ne le redit
    # (R215, 2026-11-05 — le décorateur `app_access` reprenait la même décision).
    vues['start'] = "start = _iv['start']"

    # LES GESTES D'UNE CARD — ⏹ ⬇ 🗑 ⧉ ⚙ — par la MÊME fabrique (`_iv`, `item_views.make_item_views`,
    # ROUTE §11 #42 ④, 2026-11-01/02), celle des dix apps (R200, R201). Elle les lit à la déclaration
    # que le module donne à sa fabrique de lot (`_bv`, plus bas : sorties vidées de la copie, forme de
    # rattachement, schéma et écrivain de réglages, résultat servi). Ce gabarit en écrivait les cinq
    # corps jusqu'au 2026-11-06 — le critère `element_views_common` était rouge sur les douze jumelles.
    # Le NOM, lui, se lit au manifeste : le ⏹ du converter s'appelle `cancel`, l'édition `update_job`
    # ou `update_settings` (`urls_gen.ROUTE_ALIASES`, propriétaire du vocabulaire de routes).
    for _nom in route_variants('stop'):
        vues[_nom] = f"{_nom} = _iv['stop']"

    # CARD RENDUE SERVEUR — conventionnelle, et elle ne l'a pas toujours paru. L'en-tête de
    # ce module la rangeait en trou de glu avec pour raison « nom du partial inconnaissable ».
    # Cette raison était vraie AVANT que `templates_gen` n'existe ; depuis, le partial est
    # émis par le MÊME gabarit, sous un nom que lui seul choisit (`_generic_card.html`).
    # ⚠ Troisième occurrence du même défaut, et la plus instructive : ici la facette n'était
    # pas « non lue » — la raison écrite était juste PÉRIMÉE, et personne ne relit une raison.
    # *Un trou justifié par une contrainte disparue survit à la contrainte.*
    # Mesuré le 2026-08-29 : 10 apps sur 10 définissent `card_html`, toutes de la même forme
    # (récupérer → décorer → rendre le partial de card). La décoration elle-même est une
    # BRIQUE COMMUNE (`card_chips.chips_by_section`) appliquée au schéma déjà déclaré au
    # manifeste (`params.primary`), donc rien ici n'est propre à l'app.
    # Point d'attache UNIQUE (leçon describer, recopiée telle quelle dans converter) : la même
    # décoration sert l'index ET card_html, sinon la card se vide à son premier rafraîchissement.
    # Idiome de STOCKAGE des réglages hors-colonnes — DÉRIVÉ de deux facettes (le cadrage A0
    # le listait « params_storage : à déclarer ») : les champs du SCHÉMA de params qui ne sont
    # PAS des colonnes du modèle item s'écrivent dans son conteneur JSON `options` s'il
    # existe. Mesuré sur le converter (le « déviant double ») : 3 colonnes + 17 champs de
    # schéma routés en JSON — sans cette voie, la modale générée s'affichait COMPLÈTE mais
    # n'ENREGISTRAIT que les 3 colonnes, et le volet PARAMÈTRES restait vide (constats Fabien
    # 31/08 ; le vide du volet vient aussi de `gear_data`, @property du modèle RÉEL = glu non
    # sérialisée par la facette data, absente du modèle jumeau — d'où l'aplatissement de
    # `_decorer` ci-dessous, qui porte les valeurs du conteneur sur l'instance).
    # ⚠ Glu RESTANTE nommée : le sous-split `cross_app_options` du converter réel (upscale/
    # denoise/audio_enhance) n'est pas dérivé — ces clés atterrissent dans `options`.
    # (`conteneur_options` est décidé PLUS HAUT ; les noms aplatis sont ceux que le module
    # généré lit au schéma, `_SETTINGS_OUTSIDE`.)

    aplat = '' if not conteneur_options else f'''
    # Valeurs du conteneur JSON portées sur l'instance (transitoire) : la card émet ses
    # `data-param-*` par `item.<champ>`, le volet et la modale les relisent — mêmes valeurs
    # que ce que `update` écrit (idiome params_storage dérivé).
    try:
        _opts = dict(item.{conteneur_options} or {{}})
        for _k in _SETTINGS_OUTSIDE:
            setattr(item, _k, _opts.get(_k, ''))
    except Exception:
        pass'''
    # Nom du fichier de RÉSULTAT — la card générée l'affiche (`elem.output_filename`). Sur le
    # modèle réel c'est une @property (converter, describer) : glu non sérialisée, perdue par
    # le `models` généré — la card rendait une sortie SANS NOM, en silence (juge des membres
    # perdus, `converter_02`, 2026-10-07). Dérivé du champ que le manifeste déclare servir.
    # Même règle pour le nom d'ENTRÉE (`elem.input_filename`, titre de la card) et pour une app
    # dont le résultat n'est pas un fichier (sortie sans nom) : la card générée ne lit que ce que
    # `_decorer` pose — `describer_01` (20/10) perdait les deux @property du modèle réel. Le nom
    # d'entrée suit la règle COMMUNE du nom lisible d'un élément (`batch_views.element_label` :
    # statut de lot, ZIP, suivi de l'assistant), le fichier en repli.
    out_file = d['out_file']
    output_name_line = f'''
    _set_unless_property(item, 'input_filename',
                         element_label(item) or Path({nom_pour_props}).name)''' + (f'''
    _set_unless_property(item, 'output_filename',
                         Path(item.{out_file}.name).name if item.{out_file} else '')''' if out_file else '''
    _set_unless_property(item, 'output_filename', '')''')
    input_props = ("""_set_unless_property(item, 'input_props', [])""" if not d['input_field'] else
                   f"""try:
        from wama.common.utils.card_chips import input_props_for
        _set_unless_property(item, 'input_props',
                             input_props_for(item, '{d['input_field']}', {nom_pour_props}))
    except Exception:
        _set_unless_property(item, 'input_props', [])""")
    decorateur = f'''def _set_unless_property(item, name, value):
    """Pose une valeur DÉCORATIVE sur l'instance — sauf si le modèle la calcule déjà.

    Les substitutions se font UNE À UNE : des vues GÉNÉRÉES peuvent servir un `models.py`
    encore COPIÉ, dont `gear_data` est une @property sans setter (glu de l'app réelle).
    Mesuré le 2026-09-22 sur `describer_01` : `item.gear_data = …` levait AttributeError au
    premier rendu de card, page vide 200, page habitée 500. La propriété du modèle réel
    rend déjà ce que la brique reconstituerait : on la laisse parler.
    """
    attr = getattr(type(item), name, None)
    if isinstance(attr, property) and attr.fset is None:
        return
    setattr(item, name, value)


def _decorer(item):
    """Chips de card GÉNÉRÉS du schéma (brique commune) — point d'attache unique index/card_html."""{aplat}
    # ⚠ L'aplatissement DOIT précéder les chips : ils lisent les valeurs SUR l'instance —
    # calculés avant, ils voyaient une instance vide (card sans Réglages, constat Fabien
    # 31/08 : les chips vivaient au volet mais pas sur la card).
    try:
        from wama.common.utils.card_chips import chips_by_section
        {import_schema}
        _set_unless_property(item, 'chips', chips_by_section(item, {schema_of_item}))
    except Exception:
        _set_unless_property(item, 'chips', {{}})
    # `gear_data` : le VOLET lit les data-* du bouton ⚙ (pas les data-param-* de la card —
    # deux lecteurs, deux sources). Sur le modèle RÉEL c'est une @property (glu non
    # sérialisée) : la brique commune `card_gear` la reconstitue depuis le schéma + les
    # valeurs de l'instance (aplaties ci-dessus) — volet PARAMÈTRES vide sinon (Fabien 31/08).
    try:
        from wama.common.utils.card_gear import gear_data
        {import_schema}{'' if multi else ' as _sch'}
        _set_unless_property(item, 'gear_data', gear_data(item, {schema_of_item if multi else '_sch'}))
    except Exception:
        _set_unless_property(item, 'gear_data', {{}})
    # Propriétés RÉELLES du fichier d'entrée (extension, poids) — sous-ligne de la section
    # ENTRÉE (brique commune extraite du pilote reader ; constat Fabien 31/08 : la card ne
    # montrait que la nature).
    {input_props}{output_name_line}
    # Alias NORMALISÉ `elem` (2026-09-09) : `common/_queue_entry.html` atteint l'élément
    # métier par `item.elem` — alias que `build_batches_list` pose sur chaque LIAISON. Pour la
    # card SEULE (`card_html`) comme pour la forme directe, liaison et élément COÏNCIDENT :
    # l'alias pointe sur l'item lui-même. Posé dans `_decorer`, point d'attache UNIQUE des
    # deux chemins de rendu (index et card_html).
    _set_unless_property(item, 'elem', item)
    # PIPELINE de la card (P5, 5.2) : lignes de process + état MONTRÉ, par la brique commune —
    # rien sans pipeline déclaré (la card lit alors `status`, la bande ne se rend pas).
    try:
        from wama.common.services.process_pipeline import decorate as _decorate_pipeline
        _decorate_pipeline(item)
    except Exception:
        pass
    return item'''

    # Card = partial serveur UNIQUE, que le JS redemande : la fabrique COMMUNE des apps réelles
    # (`item_views.make_card_view`, 2026-11-02, R207), qui donne au gabarit les clés de la file
    # (`elem`, `in_batch`, `card_label`, `domain`) — ce gabarit en écrivait le corps.
    vues['card_html'] = f'''from wama.common.utils.item_views import make_card_view  # noqa: E402

card_html = make_card_view(work_model={item}, template='{card_template}',
                           decorate=lambda item: _decorer(item))'''

    # PROGRESSION d'une card et de la file : la fabrique COMMUNE (`progress_views`, ROUTE §11 #37,
    # 2026-10-03), construite en tête du module (`_pv`, après `_user`) — ces vues n'en sont que
    # des noms. Lecture par `visible_or_404` (le sien OU reçu), progression vivante du cache que
    # publie le squelette de tâche, formule et vocabulaire du contrat de la barre commune.
    vues['status'] = "status = _pv['progress']"
    vues['progress'] = "progress = _pv['progress']"

    out_file, out_text = d['out_file'], d['out_text']
    # ⬇ 🗑 ⧉ d'une card : les gestes de la fabrique (`_iv`, voir le ⏹ plus haut). ⬇ sert le résultat
    # comme le ZIP du lot l'écrit (`ResultArchive` : le champ ou le TEXTE déclarés à `_bv`, nommés par
    # `compose_output_name`) — l'app sans résultat déclaré n'a plus de bouchon 501, la fabrique dit
    # « Aucun résultat ». 🗑 relève le lot AVANT de retirer la card (`batch_snapshot`), la retire par le
    # geste de « tout effacer » (`discard_element` : tâche révoquée, progression oubliée, fichiers
    # LIBÉRÉS) et laisse le lot vidé au signal `batch_sync` — la vue écrite ici le supprimait aussi, et
    # rendait 500 (2026-09-09, `tests_codegen_lot`). ⧉ remet la copie à zéro (`reset_on_duplicate`),
    # vide ses sorties (`output_fields`) et la range auprès de l'original (`place_copy`).
    vues['download'] = "download = _iv['download']"
    vues['delete'] = "delete = _iv['delete']"
    vues['duplicate'] = "duplicate = _iv['duplicate']"

    vues['start_all'] = "start_all = _iv['start_all']"
    vues['clear_all'] = "clear_all = _iv['clear_all']"

    # Le ZIP de FILE par la fabrique (2026-10-17) : la file que compte `_pv`, les entrées écrites
    # comme celles du lot. TOUJOURS émis (2026-10-31) : la fabrique lit d'abord les fichiers de
    # résultat que DÉCLARE la spec de détail (`sorties_de`, la lecture d'« Envoyer vers… »), puis
    # la colonne ou le texte déclarés à `make_batch_views` (`bv_output` plus bas). Le bouchon 501
    # émis faute de colonne déclarée coupait cinq jumelles d'un ZIP que la fabrique savait faire.
    vues['download_all'] = "download_all = _pv['download_all']"

    # Contrat du COMPOSANT COMMUN (`wama-global-progress.js`) : rendu par la fabrique (`_pv`).
    vues['global_progress'] = "global_progress = _pv['global_progress']"

    vues['console'] = f'''def console_content(request):
    user = _user(request)
    return JsonResponse({{'lines': get_console_lines(user.id, app='{app}')}})'''

    # ÉDITION D'UN ÉLÉMENT — le geste ⚙ de la fabrique (`_iv['update_settings']`) : la lecture du
    # corps (`read_settings_payload`, coercée par le schéma) et l'écrivain de la ⚙ de LOT (`_bv` :
    # colonnes déclarées + conteneur JSON des hors-colonnes, idiome `params_storage`), seules les
    # colonnes changées s'écrivant ; la réponse rend les réglages tels qu'enregistrés. Ce gabarit en
    # écrivait le corps, sans ces deux derniers points, jusqu'au 2026-11-06.
    # Plusieurs noms pour une seule vue : le converter route `update/` vers `views.update_job`.
    def corps_update(nom):
        return f"{nom} = _iv['update_settings']"

    for _nom in route_variants('update'):
        if alias_fits('update', _nom, d['view_patterns']):
            vues[_nom] = corps_update(_nom)
    # … and under the VIEW name when the route carries a conventional name the view does not.
    for _view, _route in d['view_routes'].items():
        if (_view not in vues and _route in route_variants('update')
                and '<int:pk>' in d['view_patterns'].get(_view, '')):
            vues[_view] = corps_update(_view)

    # Les SIX vues de lot viennent de la FABRIQUE COMMUNE `make_batch_views` (bloc `fabrique`
    # ci-dessous) — extraite de ce gabarit le 2026-09-22 (ROUTE §11 #36) : ce fichier n'émet plus
    # leurs corps. `batch_download` répond 404 JSON quand l'élément n'a pas de `output_file`.

    # Gabarit de lot : par la BRIQUE COMMUNE, avec une LIGNE D'EXEMPLE déposable — un gabarit
    # fait de seuls commentaires n'est pas déposable (mesuré `converter_01.batch_import`,
    # 2026-08-30 : la détection structurelle n'y reconnaît rien). L'extension d'exemple est
    # DÉRIVÉE du vocabulaire d'entrée, jamais écrite au hasard.
    _EXEMPLES = {'image': '.jpg', 'video': '.mp4', 'audio': '.mp3',
                 'document': '.pdf', 'archive': '.zip', '3d': '.glb', 'dataset': '.csv'}
    ext_exemple = _EXEMPLES.get((d.get('types_entree') or ('video',))[0], '.mp4')
    # Les formats acceptés d'un élément de domaine sont ceux de SON domaine (l'appel de l'app réelle).
    _own_domains = [dd.get('id') for dd in (((manifest.get('body') or {}).get('modes') or {})
                                            .get('domains') or [])]
    batch_scope = (f", app='{app}', domain='{_own_domains[0]}'" if prefix and len(_own_domains) == 1
                   else '')
    # Servi par `batch_template_response` (2026-11-02, R207) : le nom de fichier commun et les
    # formats que l'app déclare — la réponse était écrite ici, sous un autre nom de fichier.
    vues['batch_template'] = f'''def batch_template(request):
    from wama.common.utils.batch_parsers import batch_template_response
    return batch_template_response(
        '{surface}', ['fichier'], {{'fichier': 'https://example.com/exemple{ext_exemple}'}},
        label='{app} (un chemin local ou une URL par ligne)'{batch_scope})'''
    if d['entry']['settings_suffice']:
        vues['batch_template'] = f'''def batch_template(request):
    from wama.common.utils.batch_parsers import settings_template_response
    return settings_template_response('{surface}', _SCHEMA{line_entry})'''

    batch_extra_kw = (f"""
    batch_extra=lambda w: {{'{d['batch_extra']}': w.{d['batch_extra']}}},""" if d['batch_extra'] else '')
    # Fabrique des VUES DE LOT — les kwargs de forme sont ceux de `attach_to_batch` ; le reste
    # est LU au manifeste (champs fichier de la facette data, params déclarés, schéma).
    form_kwargs = (f"item_model={link}, fk_name='{link_fk}'" if is_link
                   else f"batch_attr='{fk}', row_field='{row}'")
    # Sortie servie par le ZIP de lot — le MÊME résultat déclaré que `download` (défaut de la
    # brique : `output_file`, rien à émettre).
    bv_output = (f"\n    output_text='{out_text}'," if out_text
                 else f"\n    output_field='{out_file}'," if out_file and out_file != 'output_file'
                 else '')
    bv_extra = (f"""
    batch_extra=lambda lot: {{'{d['batch_extra']}': lot.{d['batch_extra']}}},""" if d['batch_extra'] else '')
    # Une colonne de progression nommée autrement se DÉCLARE à la fabrique (`progress_field`,
    # 2026-11-09) : ses remises à zéro par défaut (▶ et ⧉ du lot, ⧉ d'une card) et `batch_status`
    # la visent — ces clés étaient recopiées ici à la main, et le ▶ de lot laissait la progression.
    bv_reset = '' if progress == 'progress' else f"\n    progress_field='{progress}',"
    fabrique_lot = f'''

# Fabrique COMMUNE des VUES DE LOT (`batch_views`, 2026-09-22) : les six actions de lot,
# paramétrées par le manifeste — champs de SORTIE de la facette data, réglages déclarés, schéma.
_bv = make_batch_views(
    work_model={item}, batch_model={batch}, get_user=_user, task={task},
    output_fields={champs_sortie!r},
    params_fields=_SETTING_COLUMNS, schema={'_element_schema' if multi else '_SCHEMA'},
    options_field=_OPTIONS_FIELD, extra_names=_SETTINGS_OUTSIDE,
    {form_kwargs}, items_related='{items_related}',{bv_extra}{bv_output}{bv_reset}
)
batch_start     = _bv['batch_start']
batch_update    = _bv['batch_update']
batch_delete    = _bv['batch_delete']
batch_duplicate = _bv['batch_duplicate']
batch_download  = _bv['batch_download']
batch_status    = _bv['batch_status']
batch_promote   = _bv['batch_promote']
batch_realign   = _bv['batch_realign']'''
    fabrique_link = f'''# Fabrique COMMUNE de manipulation de file (forme à LIAISON — lue au manifeste,
# `processing.model_spec.batch`) : la meme brique que les 9 apps reelles.
_qm = make_queue_manipulation_views(
    work_model={item}, batch_model={batch},
    item_model={link}, fk_name='{link_fk}',
    get_user=_user,{batch_extra_kw}
    # La meme regle decide de ce qui peut cohabiter dans un lot, qu'on y arrive par import
    # groupe (`consolidate_arrival`) ou par glisser-deposer.
    group_key=_nature_de_lot,
)'''
    fabrique_direct = f'''# Fabrique COMMUNE de manipulation de file (forme FK-DIRECTE — dérivée de la facette data).
_qm = make_queue_manipulation_views_direct(
    work_model={item}, batch_model={batch},
    batch_fk='{fk}', row_field='{row}',
    get_user=_user,{batch_extra_kw}
    # La meme regle decide de ce qui peut cohabiter dans un lot, qu'on y arrive par import
    # groupe (`consolidate_arrival`) ou par glisser-deposer.
    group_key=_nature_de_lot,
)'''
    fabrique = (fabrique_link if is_link else fabrique_direct) + fabrique_lot + f'''
reorder           = _qm['reorder']
reorder_queue     = _qm['reorder_queue']
# `merge` = fusion STRICTE (geste du drag&drop) — distincte de `consolidate`, qui range
# par nature a l'import. Voir le bloc « DEUX OPERATIONS, DEUX NOMS » de queue_manipulation.
merge             = _qm['merge']
move_to_batch     = _qm['move_to_batch']
remove_from_batch = _qm['remove_from_batch']
# `consolidate` était BOUCHONNÉ en 501 alors que la fabrique ci-dessus le rend depuis
# toujours — quatre clés, trois reprises (2026-08-22). Rien à écrire : le regroupement de
# N dépôts en un lot était déjà là, dans le fichier même de l'app.
consolidate       = _qm['consolidate']'''

    # ── Chaque corps conventionnel existe AUSSI sous ses orthographes déclarées ──
    # `urls_gen.ROUTE_ALIASES` est le propriétaire du vocabulaire : un alias qui y entre est
    # servi ici sans qu'un gabarit ait à le connaître (stop/cancel et update/update_job avaient
    # chacun leur boucle ; `upload/generate` du composer a montré le 22/09 qu'il en faudrait une
    # par alias — donc une règle générale). Le premier `def <canon>(` du corps prend le nom
    # déclaré ; une classe (index) n'a pas d'alias.
    # Un corps est une fonction (`def <canon>(`) OU une vue de fabrique affectée
    # (`<canon> = _pv[…]`) : les deux formes se renomment. Seule la première l'était — l'alias
    # `download_all_media` de l'anonymizer redéfinissait `download_all`, et sa route n'avait plus
    # de vue (2026-10-20, manque ② de l'étape 3).
    import re as _re
    for _canon, _alts in ROUTE_ALIASES.items():
        if _canon in vues:
            for _alt in _alts:
                if _alt not in vues and alias_fits(_canon, _alt, d['view_patterns']):
                    body, renamed = _re.subn(rf'^(def |class )?{_canon}\b', rf'\g<1>{_alt}',
                                             vues[_canon], count=1, flags=_re.M)
                    if renamed:     # sinon : un bouchon VISIBLE, jamais une seconde `<canon>`
                        vues[_alt] = body

    # ── Assemblage : UNE définition par callable exigé (conventionnel ou stub) ──
    # `batch_preview` RETIRÉ de cet ensemble (2026-08-22) : sa route conventionnelle est
    # `batch/preview/` — SANS pk. Le stub était généré avec `(request, pk)` et Django levait
    # TypeError avant d'entrer dedans : 500 au lieu du 501 annoncé. Un bouchon dont toute la
    # raison d'être est d'échouer VISIBLEMENT se sabordait donc lui-même — le front recevait
    # une page d'erreur HTML au lieu de JSON (« Unexpected token '<' ») et le vrai manque
    # devenait indéchiffrable. Le second chemin d'assemblage (`extras`, plus bas) l'excluait
    # déjà correctement : les deux se contredisaient.
    # `card_html` a quitté cet ensemble le 2026-08-29 : il a un corps conventionnel
    # (cf. plus haut). L'ensemble reste — d'autres routes à `pk` s'y ajouteront.
    stubs_pk = set()
    couverts_fabrique = {'reorder', 'reorder_queue', 'merge', 'move_to_batch',
                         'remove_from_batch', 'consolidate',
                         'batch_start', 'batch_update', 'batch_delete', 'batch_duplicate',
                         'batch_download', 'batch_status', 'batch_promote', 'batch_realign'}
    ignores = {'about', 'help'}     # servis par common.views dans le urls généré
    blocs, deja = [], set()
    for ep in d['endpoints']:
        if ep in ignores or ep in couverts_fabrique or ep in deja:
            continue
        deja.add(ep)
        if ep in vues:
            blocs.append(vues[ep])
        else:
            # `cancel`/`update` ont quitté cette liste d'arité le 2026-08-29 : ils ne sont plus
            # jamais bouchés (corps conventionnel émis sous le nom déclaré). Y laisser leur nom
            # aurait fait croire au lecteur suivant qu'ils sont encore des trous.
            blocs.append(stub(ep, pk=ep in stubs_pk or ep.rstrip('_') == 'dismiss'))
    # ⚠ Cette boucle consulte `vues` AVANT de boucher (2026-08-22). Elle ne le faisait pas : une
    # route déclarée en `extra_routes` plutôt qu'en `endpoints` recevait un STUB 501 alors que
    # la fabrique savait la rendre. C'est ce qui gardait `batch_create` bouché — le corps était
    # à écrire, mais même écrit il n'aurait pas été émis pour une app qui le déclare en extra.
    # Deux chemins d'assemblage qui ne donnent pas la même app : le défaut exact déjà trouvé
    # sur `WAMA_INGEST` (models_gen) et sur le `pk` de `batch_preview` ci-dessus.
    for nom in d['extras']:
        if nom not in deja:
            deja.add(nom)
            if nom in couverts_fabrique:
                # `batch_status` (describer, enhancer…) est déclaré en EXTRA : la fabrique le rend,
                # un bouchon en plus ferait deux définitions (mesuré le 22/09 sur describer).
                continue
            if nom in vues:
                blocs.append(vues[nom])
                continue
            if nom in d['extra_classes']:
                # `IndexView` est DÉJÀ la classe conventionnelle émise par `vues['index']`
                # (l'anonymizer route son `upload` sur elle) : la redéfinir écraserait la file.
                if nom != 'IndexView':
                    blocs.append(stub_class(nom))
                continue
            blocs.append(stub(nom, pk=True) if nom not in ('quick_convert', 'batch_preview',
                                                           'batch_create', 'consolidate',
                                                           'profile_list', 'profile_save')
                         else stub(nom))
    if 'page_context' in vues:
        blocs.append(vues['page_context'])
    blocs.insert(0, decorateur)
    # La nature AVANT la fabrique : c'est elle qui la consomme (`group_key`), et le module
    # généré est lu de haut en bas — `_nature_de_lot` doit exister au moment de l'appel.
    blocs.append(bloc_nature_de_lot)
    blocs.append(fabrique)

    # ── Ce que le fichier généré sait de sa forme de file ──
    # Les kwargs de forme sont passés aux FABRIQUES (manipulation de file, vues de lot), qui
    # rattachent par `attach_to_batch` — les corps de vues sont IDENTIQUES d'une forme à
    # l'autre. Une forme = un endroit. La lecture d'un lot passe par `batch_elements(b,
    # <Item>)` (brique, ordre des lignes garanti) — un helper généré `_batch_elements` a vécu
    # quelques heures le 22/09 : c'était un chemin parallèle. `_link_to_batch` aussi, retiré le
    # 2026-11-06 : sa dernière appelante était la boucle d'orphelins de la forme directe.
    # Enveloppement des orphelins : la brique, dans les deux formes (sans `item_model`, la FK est
    # DIRECTE — l'élément porte `batch`, comme la seule source de cette forme, le converter).
    wrap_form = f", item_model={link}, fk_name='{link_fk}'" if is_link else ''
    wrap_extra = (f",\n                      batch_extra=lambda w: {{'{d['batch_extra']}': w.{d['batch_extra']}}}"
                  if d['batch_extra'] else '')
    helpers_forme = f'''

def _auto_wrap_orphans(user):
    """Chaque item HORS LOT devient son propre lot-de-1 — brique COMMUNE, stratégie par
    défaut (orphelin → batch-of-1, règle des 10 apps depuis le 2026-08-14)."""
    auto_wrap_orphans(user, work_model={item}, batch_model={batch}{wrap_form}{wrap_extra})
'''
    if is_link:
        imports_forme = f'''from wama.common.utils.batch_common import (auto_wrap_orphans, build_batches_list,
                                            wrap_in_batch)
from wama.common.utils.queue_manipulation import make_queue_manipulation_views'''
        import_models = f'from .models import {batch}, {link}, {item}'
        forme_doc = f"liaison {link} (FK '{link_fk}' → item, '{link_batch}' → lot)"
    else:
        imports_forme = '''from wama.common.utils.batch_common import auto_wrap_orphans, build_batches_list
from wama.common.utils.queue_manipulation import make_queue_manipulation_views_direct'''
        import_models = f'from .models import {batch}, {item}'
        forme_doc = f"FK directe '{fk}'"

    # La sortie FICHIER d'une card, ajoutée au suivi de la card (`output_url`, ce que lit le
    # rafraîchissement généré) — la seule clé propre d'une app conventionnelle.
    pv_extra = (",\n                          extra=lambda item: ({'output_url': item.output_file.url}"
                " if item.output_file else {})" if d['a_output'] else '')
    if progress != 'progress':
        pv_extra = f",\n                          progress_field='{progress}'" + pv_extra
    # « Tout lancer » : la sélection que le bouton de la SOURCE déclare (`d['start_selection']`).
    iv_selection = ''.join(f",\n                      {k}={v!r}"
                           for k, v in sorted(d['start_selection'].items()))
    tete = f'''"""
{mark} — views.py GÉNÉRÉ par le gabarit A (views_gen, marche S2).

CONVENTIONNEL paramétré par le manifeste (item={item}, batch={batch}, forme de file :
{forme_doc}, tâche {task}) ; les endpoints hors convention sont des STUBS 501 marqués
TROU DE GLU (marche B) — la page boote, la fonctionnalité manque VISIBLEMENT (détecteur).
"""
import json
from pathlib import Path

from django.http import JsonResponse
from django.shortcuts import render
from django.views import View
from django.views.decorators.http import require_POST

from wama.accounts.views import get_or_create_anonymous_user
from wama.common.utils.console_utils import get_console_lines
from wama.common.utils.batch_views import element_label, make_batch_views
from wama.common.utils.item_views import make_item_views
from wama.common.utils.progress_views import make_progress_views
{imports_forme}
{'from wama.common.utils.process_views import make_process_start_view' + chr(10) if 'start_process' in vues else ''}from wama.common.utils.queue_view import apply_queue_sort_filter

{import_models}
from .tasks import {task}

# Schéma de réglages de l'app — LU au manifeste (`params.primary`) ; absent → aucun réglage.
try:
    from .params import {schema_symbole} as _SCHEMA
except Exception:
    _SCHEMA = []

# Les noms de réglages LUS au schéma, et les COLONNES de l'élément parmi eux LUES au modèle —
# jamais une liste figée à la génération (`check_redundancy` les relevait dans huit jumelles :
# elles dérivaient au premier réglage ajouté à la source). Un réglage du schéma sans colonne va
# au conteneur JSON `options` quand le modèle en porte un (idiome `params_storage`).
{setting_names}
_ITEM_COLUMNS = {{f.name for f in {item}._meta.concrete_fields}}
_SETTING_COLUMNS = [n for n in _SETTING_NAMES if n in _ITEM_COLUMNS]
_SETTINGS_OUTSIDE = [n for n in _SETTING_NAMES if n not in _ITEM_COLUMNS]
_OPTIONS_FIELD = 'options' if _SETTINGS_OUTSIDE and 'options' in _ITEM_COLUMNS else None


def _user(request):
    return request.user if request.user.is_authenticated else get_or_create_anonymous_user()


# Les vues de PROGRESSION (une card, la file) : fabrique COMMUNE (`progress_views`, ROUTE §11 #37).
_pv = make_progress_views(work_model={item}, app_id='{surface}'{pv_extra})

# ▶ de la card, ▶ et 🗑 de la file : fabrique COMMUNE (`item_views`, ROUTE §11 #39) — sa
# déclaration est celle que lit l'outil `start_{app}` de l'assistant.
_iv = make_item_views(work_model={item}, app_id='{surface}', task={task}, get_user=_user,
                      reset_on_start={{'{progress}': 0, 'error_message': ''}},
                      batch_model={batch}, items_related='{items_related}'{iv_selection})
{helpers_forme}{bloc_nature}{bloc_reglages}
'''
    return tete + '\n\n\n'.join(blocs) + '\n', None
