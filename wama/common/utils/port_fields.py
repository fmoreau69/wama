"""OÙ SE RANGE LA VALEUR D'UN PORT — le lecteur commun des entrées d'un élément (2026-11-24).

Demande de Fabien : *« trouver une façon universelle, parfaitement alignée et pérenne »* de dire la
colonne d'un port, puis *« un fonctionnement universel qui ne bloque pas les évolutions de wama »*.

LE CONSTAT (mesuré le 2026-11-24, cartographie `INPUT_MODEL_MATCHING §6.13`) : les ports
(`work_audio`, `work_image`…, rôle × nature, `app_modes.INPUT_TYPES`) sont nés le 2026-06-24, après
les colonnes des apps (`voice_reference` 2025-11-26, `reference_image` 2026-01-05, `avatar_upload`
2026-02-28…). Aucune colonne n'a été renommée, et SIX endroits ont recopié la liaison, chacun pour
lui : `WAMA_INGEST['target']`, la spec du volet (`source_text`, `source_file`), `_LINE_FIELDS` /
`COVER_FIELDS` des vues (retirés le même jour : `batch_parsers.line_file_inputs` lit ce lecteur),
des littéraux de JS, le « premier FileField » de l'extracteur et le `file_field` de l'aperçu — et
une septième, trouvée à la revérification : `studio/services/generic_runner.port_argument_name`. Trois ports rendus n'avaient aucune déclaration (l'avatar de
l'avatarizer, photo ou `.glb` ; le fichier de travail du synthesizer).

LA RÈGLE : un consommateur ne nomme JAMAIS une colonne — il demande la valeur d'un PORT à ce
lecteur. Le stockage est alors un détail que le lecteur seul connaît, et il peut changer (colonne
renommée, liste de chemins, table commune des entrées) sans qu'aucun consommateur ne le voie :
c'est la règle « le lecteur d'abord, les tables ensuite » de `ROUTE §10.7.11`, celle qui fait déjà
tenir les tables de lot par app derrière `batch_of` / `batch_elements`.

LA RÉSOLUTION, dans cet ordre :
  1. la DÉCLARATION du modèle d'élément, `register_port_fields(Modèle, {port: champ})` dans le
     `ready()` de l'app. Elle ne porte QUE les ports dont le champ ne porte pas le nom : c'est la
     liste des écarts hérités, qui ne doit que baisser. Dans `ready()` et non sur le modèle (forme
     du 24/11 au matin) — mesuré le même jour : le `apps.py` des jumelles est GÉNÉRÉ pour les douze,
     leur `models.py` pour six seulement (les six autres sont des copies figées à leur création) ;
     une déclaration du modèle n'aurait jamais atteint ces six-là. C'est la forme des pistes
     (`catalog/marks.register_tracks`) : l'extracteur la lit au registre (`inspector.port_fields`),
     `apps_gen` la rejoue dans le `ready()` généré ;
  2. sinon un champ HOMONYME du port (les apps nées d'un manifeste nomment déjà leurs colonnes
     ainsi : `reference_layout` du Writer, `work_result` du transcriber) ;
  3. sinon '' — le port n'a pas de champ (porté par un réglage, une capture en direct…) : sa valeur
     vit dans la TABLE COMMUNE DES ENTRÉES (`common.models.ElementInput`, plus bas), un rang par
     fichier. Une app DÉCLARE les ports qui y vivent (`register_port_fields(…, table=…)`).

UN CHAMP POUR PLUSIEURS PORTS : la valeur ne revient qu'au port que le fichier FOURNIT d'après sa
nature (`input_match.work_token_for`, la traduction que lit déjà le tirage du modèle, `_owned_by`)
— le stockage hérité ne fait pas mentir le lecteur. ⚠ C'est une lecture d'un stockage HÉRITÉ, pas
une forme à imiter : la cible qui ne bloque aucune évolution est que la valeur d'un port ne demande
AUCUNE colonne (une nature de plus = un port de plus, sans migration) — `INPUT_MODEL_MATCHING §6.13`.
L'avatar de l'avatarizer (photo de MuseTalk ou objet 3D de TalkingHead, tous deux dans
`avatar_upload`) en était le cas : depuis le 2026-11-25 il vit dans la table, première app à y
passer, et son ancienne colonne n'est plus lue qu'en REPLI (`legacy=`, même règle de nature) le
temps que la migration de la relance la recopie.
"""
from __future__ import annotations


#: `{'app_label.Modèle': {port: champ}}` — écrit par `register_port_fields`, au `ready()` des apps.
_LISTED: dict = {}
#: `{'app_label.Modèle': {port: colonne}}` — les ports PASSÉS dans la table commune des entrées dont
#: l'ancienne colonne existe encore : lue en REPLI tant qu'une card n'a pas de ligne (le code neuf
#: est servi avant que la relance joue la migration qui recopie la colonne), vidée quand le port
#: s'écrit dans la table. Se retire avec la colonne (`register_port_fields(…, legacy=)`).
_LEGACY: dict = {}
#: `{'app_label.Modèle': (port, …)}` — les ports qu'une app DÉCLARE vivre dans la table commune des
#: entrées (sans colonne) : la déclaration durable, que `legacy` accompagne le temps d'une transition.
_TABLE: dict = {}
#: `{'app_label.Modèle': {ancien nom: port}}` — les ports RENOMMÉS, lus sous leur ancien nom le temps
#: que le catalogue et le corpus disent le nouveau (`register_port_fields(…, aliases=)`).
_ALIASES: dict = {}
#: `{'app_label.Modèle': {port de contenu: champ texte}}` — le CACHE du texte d'un contenu, quand la
#: spec du volet ne peut pas le nommer (`source_text` y désigne la CONSIGNE : la description du
#: composer, à côté de ses paroles — 2026-12-01). `register_port_fields(…, caches=)`.
_CACHES: dict = {}


def _label(model) -> str:
    if isinstance(model, str):
        return model
    model = model if isinstance(model, type) else type(model)
    return model._meta.label


def register_port_fields(model, mapping: dict, *, table=(), legacy: dict = None,
                         aliases: dict = None, caches: dict = None) -> None:
    """Déclare, pour le modèle d'élément `model` (classe, instance ou `'app.Modèle'`), le champ des
    ports qui ne portent pas son nom. Une seconde déclaration du même modèle la remplace (un
    rechargement de `ready()` ne double rien). Rien n'est vérifié ici — un `ready()` qui lève
    arrêterait tout WAMA ; la garde `tests_port_fields` refuse un port ou un champ fantôme.

    `table` (2026-11-25) : les ports qui vivent dans la table commune des entrées — la déclaration
    durable (`_TABLE`). `legacy` : `{port: colonne}` de ceux qui ont QUITTÉ leur colonne, la colonne
    existant encore — lue en repli, vidée à l'écriture (`_LEGACY`) ; un port `legacy` est un port
    de la table.

    `aliases` (2026-11-26) : `{ancien nom: port}` d'un port RENOMMÉ — le même port, lu sous son
    ancien nom tant que le catalogue ou le corpus le disent encore, et par les graphes du Studio
    enregistrés sous ce nom (`generic_runner._canonical_inputs`). Un alias n'est pas un second
    port qui partagerait la colonne : il en lit la valeur, sans départage par nature. Une
    déclaration de TRANSITION : elle se retire quand le catalogue et le corpus disent le nouveau
    nom — celle du synthesizer (`work_file`, devenu son contenu texte `work_text`) l'a été le
    2026-11-28 (`REMOVAL_LEDGER R256`) ; aucune app n'en déclare depuis.

    `caches` (2026-12-01) : `{port de contenu: champ texte}` — le CACHE du texte d'un contenu
    (`typed_content_cache`), pour une app qui a une consigne ET un contenu : sa spec de volet nomme
    la consigne (`source_text`), le cache se déclare ici. Sans lui, `source_text` reste le cache
    (le synthesizer, l'avatarizer, le Translator : leur saisie EST leur contenu)."""
    legacy = {str(port): str(field) for port, field in dict(legacy or {}).items()}
    _CACHES[_label(model)] = {str(port): str(field) for port, field in dict(caches or {}).items()}
    _LISTED[_label(model)] = {str(port): str(field) for port, field in dict(mapping or {}).items()}
    _LEGACY[_label(model)] = legacy
    _TABLE[_label(model)] = tuple(dict.fromkeys([str(p) for p in table or ()] + list(legacy)))
    _ALIASES[_label(model)] = {str(old): str(port) for old, port in dict(aliases or {}).items()}


def registered_caches() -> dict:
    """Les caches texte déclarés des contenus, par étiquette de modèle (`_CACHES`)."""
    return {label: dict(mapping) for label, mapping in _CACHES.items() if mapping}


def registered_aliases() -> dict:
    """Les anciens noms des ports renommés, par étiquette de modèle (`_ALIASES`)."""
    return {label: dict(mapping) for label, mapping in _ALIASES.items() if mapping}


def canonical_port(model, port: str) -> str:
    """Le port que désigne `port` — lui-même, ou le port dont il est l'ancien nom (`aliases`)."""
    return (_ALIASES.get(_label(model)) or {}).get(port) or port


def table_ports(model) -> tuple:
    """Les ports que le modèle déclare vivre dans la table commune des entrées (`table` / `legacy`)."""
    return tuple(_TABLE.get(_label(model)) or ())


def registered_table() -> dict:
    """Les ports déclarés « dans la table », par étiquette de modèle (`_TABLE`)."""
    return {label: list(ports) for label, ports in _TABLE.items() if ports}


def registered() -> dict:
    """Toutes les déclarations, par étiquette de modèle — ce que lisent l'extracteur et la garde."""
    return {label: dict(mapping) for label, mapping in _LISTED.items()}


def registered_legacy() -> dict:
    """Les anciennes colonnes des ports passés dans la table, par étiquette de modèle (`_LEGACY`)."""
    return {label: dict(mapping) for label, mapping in _LEGACY.items() if mapping}


def legacy_field(model, port: str) -> str:
    """L'ancienne colonne de `port` si elle existe encore sur le modèle, sinon ''."""
    model = model if isinstance(model, type) else type(model)
    field = (_LEGACY.get(_label(model)) or {}).get(port) or ''
    return field if field and field in _field_names(model) else ''


def element_value(element, name: str):
    """La valeur que désigne `name` sur un élément : son ATTRIBUT (champ, propriété) — ou, quand
    l'élément n'en a pas et que `name` est un PORT (`app_modes.INPUT_TYPES`), la valeur du port
    lue au lecteur (`port_value`). La règle commune des lecteurs de déclarations (2026-11-25) : la
    spec du volet (`detail_registry.spec_value`), l'aperçu (`preview_registry`) et la photo des
    réglages surveillés d'un process (`process_runs.snapshot`) nomment un champ OU un port — une
    app peut déclarer ses ports là où elle nommait sa colonne, et la colonne disparaître sans
    qu'aucun de ces lecteurs change. Un attribut existant prime toujours : rien ne change pour
    un nom qui était déjà lu."""
    marker = object()
    value = getattr(element, name, marker)
    if value is not marker:
        return value
    from wama.common.utils.app_modes import INPUT_TYPES
    if name in INPUT_TYPES and getattr(element, '_meta', None) is not None:
        return port_value(element, name)
    return None


def watched_value(element, name: str):
    """La valeur qu'un process SURVEILLE sous `name` (`process_runs.snapshot`) : celle
    d'`element_value` — sauf un port qui tient PLUSIEURS fichiers pour l'élément (son contexte),
    dont chaque fichier compte : retirer le second change ce que le process a lu. Un seul fichier
    garde la forme d'un port ordinaire (son chemin), aucun : None."""
    from wama.common.app_registry import holds_several
    from wama.common.utils.app_modes import INPUT_TYPES
    spec = INPUT_TYPES.get(name) or {}
    if (not holds_several({'multi': spec.get('multi'), 'group': spec.get('port')})
            or hasattr(element, name) or getattr(element, '_meta', None) is None):
        return element_value(element, name)
    names = [getattr(value, 'name', value) for value in port_files(element, name)]
    return names if len(names) > 1 else (names[0] if names else None)


def port_field_map(model) -> dict:
    """`{port: champ}` que le modèle d'élément déclare (`register_port_fields`), ou {}."""
    return dict(_LISTED.get(_label(model)) or {})


def _field_names(model) -> set:
    return {f.name for f in model._meta.get_fields() if getattr(f, 'concrete', False)}


def port_field(model, port: str) -> str:
    """Le champ du modèle d'élément `model` (classe ou instance) qui porte la valeur de `port` —
    déclaré, sinon homonyme, sinon ''. Un champ déclaré qui n'existe pas sur le modèle rend ''
    (la garde `tests_port_fields` le refuse : on ne lit jamais un champ fantôme)."""
    model = model if isinstance(model, type) else type(model)
    names = _field_names(model)
    port = canonical_port(model, port)
    listed = port_field_map(model).get(port)
    if listed:
        return listed if listed in names else ''
    return port if port in names else ''


def port_of_field(model, name: str) -> str:
    """Le port dont la colonne FICHIER `name` garde l'entrée ('' : ce n'en est pas une) — l'inverse de
    `port_field`. Une colonne que plusieurs ports se partagent rend le premier déclaré."""
    from django.db.models import FileField
    from wama.common.utils.app_modes import INPUT_TYPES
    column = next((f for f in model._meta.concrete_fields if f.name == name), None)
    if not isinstance(column, FileField):
        return ''
    return next((port for port in (*port_field_map(model), *INPUT_TYPES) if port_field(model, port) == name), '')


def ports_sharing(model, field: str) -> list:
    """Les ports que le modèle range dans le MÊME champ `field` (déclarés), dans l'ordre déclaré."""
    model = model if isinstance(model, type) else type(model)
    return [p for p, f in port_field_map(model).items() if f == field]


def port_value(element, port: str):
    """La valeur de `port` sur `element` : le fichier (`FieldFile`) ou le texte du champ qui le
    porte — ou, pour un port sans colonne, le fichier de son PREMIER rang dans la table commune des
    entrées (`port_files`) ; None quand rien ne le garde, que le champ est vide, ou que le champ,
    partagé par plusieurs ports, porte un fichier d'une autre nature que celle du port."""
    port = canonical_port(element, port)
    field = port_field(element, port)
    if not field:
        files = port_files(element, port)
        return files[0] if files else None
    value = getattr(element, field, None)
    if not value:
        return None
    return value if _owned_by(value, port, ports_sharing(element, field)) else None


def _owned_by(value, port: str, sharing: list) -> bool:
    """Le fichier d'une colonne que gardent plusieurs ports (`sharing`) revient-il à `port` ? Au
    jeton que le fichier FOURNIT, d'après sa nature — la traduction que le tirage du modèle lit déjà
    (`input_match.work_token_for`, 2026-09-30) ; un fichier sans jeton dédié revient au premier port
    déclaré. Une colonne d'un seul port lui rend toujours son fichier."""
    if len(sharing) < 2:
        return True
    from wama.common.utils.input_match import work_token_for
    token = work_token_for(getattr(value, 'name', value))
    return (token if token in sharing else sharing[0]) == port


# ── LA TABLE COMMUNE DES ENTRÉES (`common.models.ElementInput`, 2026-11-25) ────────────────────────
# Un port sans colonne garde ses fichiers ici, un rang par fichier. Une seule vérité par port : un
# port que garde une colonne ne s'écrit jamais dans la table (`store_port_inputs` le range dans sa
# colonne, la règle d'avant). Adresse de la card : `process_runs.address`, celle de ses lignes
# d'exécution et de son pipeline étendu.

#: Les lignes d'entrée d'une VERSION qu'on regarde (`revisions.item_at`) : lues ici, pas en base.
SHOWN_INPUTS = '_shown_inputs'


def _rows(element, port=None):
    from wama.common.models import ElementInput
    from wama.common.services.process_runs import address
    if getattr(element, 'pk', None) is None:
        return ElementInput.objects.none()
    rows = ElementInput.objects.filter(**address(element))
    return rows.filter(port=port) if port else rows


def input_rows(element, port=None) -> list:
    """Les lignes de la table commune des entrées de cette card (d'un port, ou de tous), par port
    puis par rang. `[]` pour un élément sans identifiant ; ne lève jamais."""
    shown = getattr(element, SHOWN_INPUTS, None)
    if isinstance(shown, list):
        return [row for row in shown if not port or row.port == port]
    try:
        return list(_rows(element, port).order_by('port', 'rank'))
    except Exception:
        return []


def port_files(element, port: str) -> list:
    """Les fichiers de `port` sur `element` : celui de sa colonne quand il en a une (0 ou 1 fichier,
    `port_value`), sinon ceux de ses lignes dans la table, par rang (N fichiers). Un port lu sous
    son ANCIEN nom (`aliases`) rend ceux du port renommé, colonne ou table."""
    port = canonical_port(element, port)
    if port_field(element, port):
        value = port_value(element, port)
        return [value] if value else []
    # Une ligne d'EMPLOI sans fichier (elle ne porte que des gestes, `store_port_edits`) n'est pas
    # un fichier : le port se lit comme si elle n'était pas là.
    rows = [row.file for row in input_rows(element, port) if row.file]
    if rows:
        return rows
    value = _legacy_value(element, port)
    return [value] if value else []


def files_label(element, port: str) -> str:
    """Le nom d'une card qui GARDE plusieurs fichiers sur `port` (`keeps_files`, 2026-12-28) : celui du
    premier, tel que la personne l'a donné, et le nombre des autres (« vue-de-face.webm + 2 »)."""
    import os
    names = [row.original_name or os.path.basename(row.file.name) for row in input_rows(element, port) if row.file]
    return f'{names[0]} + {len(names) - 1}' if len(names) > 1 else ''.join(names)


def instruction_fields(model) -> dict:
    """`{port: champ}` des CONSIGNES que le modèle d'élément garde en base : les ports de rôle
    `prompt` (`app_modes.INPUT_TYPES`) qu'il range (`port_field` : déclaré, sinon homonyme) — sauf
    le champ qui est le CACHE de son contenu texte (`typed_content_cache` : une app peut garder le
    texte de son document dans un champ nommé `prompt` ; ce n'est pas une consigne, son fichier le
    dit déjà). Une app sans port de CONTENU n'a pas de tel cache : le prompt de l'imager, que sa spec
    de volet nomme aussi, EST sa consigne (2026-12-04 : une version ne le rendait pas, « Les entrées »
    d'une archive non plus)."""
    from wama.common.utils.app_modes import INPUT_TYPES
    cache = typed_content_cache(model) if typed_content_port(model) else ''
    found = {}
    for port, spec in INPUT_TYPES.items():
        field = port_field(model, port) if spec.get('port') == 'prompt' else ''
        if field and field != cache:
            found[port] = field
    return found


def holds_table_input(element) -> bool:
    """Une ligne de la table commune des entrées porte-t-elle un FICHIER pour cette card ? UNE
    requête, et seulement pour un modèle qui y range un port. Ne lève jamais."""
    if not table_ports(element):
        return False
    if isinstance(getattr(element, SHOWN_INPUTS, None), list):
        return any(row.file for row in input_rows(element))
    try:
        return _rows(element).exclude(file='').exists()
    except Exception:
        return False


def card_inputs(element) -> list:
    """Ce que la card a REÇU, port par port : `[(port, valeur)]` — un fichier par rang pour un port
    de fichier (colonne ou table, `port_files`), le TEXTE pour une consigne gardée en base (port de
    rôle `prompt`, `instruction_fields`). Les ports sont ceux de la card
    (`app_registry.studio_node_ports`) et ceux que son modèle range (`port_field_map`,
    `table_ports`, ses consignes) ; un fichier que deux ports désignent n'est rendu qu'une fois.
    Lu par l'archive au contenu choisi (`batch_views.add_contents`) : « tout média qui accompagne
    le process » (Fabien, 2026-12-02). Ne lève jamais."""
    from wama.common.app_registry import studio_node_ports
    from wama.common.utils.app_modes import INPUT_TYPES
    model = type(element)
    try:
        offered = [p['id'] for p in (studio_node_ports(model._meta.app_label) or {}).get('inputs') or []]
    except Exception:
        offered = []
    instructions = instruction_fields(model)
    found, seen = [], set()
    for port in dict.fromkeys([*offered, *port_field_map(model), *table_ports(model), *instructions]):
        if (INPUT_TYPES.get(port) or {}).get('port') == 'prompt':
            field = instructions.get(port)
            text = str(getattr(element, field, '') or '').strip() if field else ''
            if text:
                found.append((port, text))
            continue
        try:
            files = port_files(element, port)
        except Exception:
            files = []
        for value in files:
            name = getattr(value, 'name', '') or ''
            if name and name not in seen:
                seen.add(name)
                found.append((port, value))
    return found


def ranked_files(element) -> list:
    """`[(port, rang, fichier)]` de ce que la card a reçu, dans son ordre — le RANG est celui de sa ligne
    dans la table, celui que nomme sa coupe (`media_marks.card_cut`). Un fichier donné DEUX fois au même
    port y est deux fois (un plan repris plus loin dans un montage, 2026-12-30) ; `card_inputs`, lui,
    réunit des fichiers et n'en rend qu'un."""
    found, seen = [], set()
    for port in dict.fromkeys(port for port, value in card_inputs(element) if getattr(value, 'name', '')):
        rows = [] if port_field(element, port) else [r for r in input_rows(element, port) if r.file]
        held = [(r.rank, r.file) for r in rows] or list(enumerate(port_files(element, port)))
        found += [(port, rank, value) for rank, value in held if value.name not in seen]
        seen.update(value.name for _rank, value in held)
    return found


def _legacy_value(element, port: str):
    """REPLI sur l'ancienne colonne d'un port passé dans la table (`legacy`) : la valeur qu'elle
    garde POUR CE PORT, ou None. Une colonne qu'ont partagée plusieurs ports rend son fichier au
    port que sa NATURE désigne (la règle de `port_value`)."""
    old = legacy_field(element, port)
    value = getattr(element, old, None) if old else None
    if not value:
        return None
    sharing = [p for p, f in ((_LEGACY.get(_label(element)) or {}).items()) if f == old]
    return value if _owned_by(value, port, sharing) else None


def store_port_inputs(element, port: str, received) -> int:
    """Range sur `element` (déjà créé) ce qu'il a REÇU sur `port` — des `ReceivedInput`
    (`media_paths.received_inputs` / `designate`), dans l'ordre. Le port a une colonne : le premier
    s'y pose, provenance comprise (`ReceivedInput.assign`, la règle d'avant). Sinon : un rang par
    fichier dans la table commune, qui REMPLACE les rangs précédents de ce port (ceux qu'ils
    portaient sont libérés, jamais effacés en silence). Un téléversement s'enregistre dans le
    dossier d'entrée de l'app de la card ; une désignation pose le chemin désigné. Rend le nombre
    de fichiers rangés."""
    from django.db import transaction
    received = [item for item in (received or []) if item is not None]
    port = canonical_port(element, port)       # un ancien nom range sous le port renommé
    field = port_field(element, port)
    if field:
        if received:
            # Le fichier que la colonne gardait est REMPLACÉ : libéré comme tout fichier qu'une
            # card lâche (annoncé, jamais orphelin en silence — la règle de la table ci-dessous,
            # 2026-11-29 : le contenu saisi d'un port à colonne se réécrit, `follow_typed_content`).
            held = getattr(getattr(element, field, None), 'name', '') or ''
            if held and not (received[0].designated and received[0].value == held):
                from wama.common.utils.queue_duplication import release_card_file
                release_card_file(element, field)
            received[0].assign(element, field)
            # Le fichier du port est REMPLACÉ : les gestes posés sur l'ancien (sa ligne d'emploi,
            # sans fichier) n'ont plus d'objet.
            _rows(element, canonical_port(element, port)).delete()
            _followed(element)
        return 1 if received else 0
    with transaction.atomic():
        release_inputs(element, port)
        forget_port_provenance(element, port)
        # L'ancienne colonne d'un port passé dans la table (`legacy`) ne garde plus rien : son
        # fichier est remplacé — LIBÉRÉ comme tout fichier qu'une card lâche, la colonne vidée.
        old = legacy_field(element, port)
        if old and _legacy_value(element, port):
            from wama.common.utils.queue_duplication import release_card_file
            release_card_file(element, old)
            setattr(element, old, None)
            element.save(update_fields=[old])
        for rank, item in enumerate(received):
            _lay_row(element, port, rank, item)
    _followed(element)
    return len(received)


def _lay_row(element, port: str, rank: int, item) -> None:
    """Pose le fichier reçu `item` au rang `rank` d'un port de la table."""
    from wama.common.models import ElementInput
    from wama.common.services.process_runs import address
    row = ElementInput(**address(element), port=port, rank=rank,
                       original_name=(item.name or '')[:255], user_id=element.user_id)
    if item.designated:
        row.file = item.value
    else:
        row.file.save(item.name, item.value, save=False)
    row.save()
    # La PROVENANCE d'un fichier désigné, sous le nom du PORT (rien pour un téléversement :
    # il n'a pas de source dans WAMA) — comme `ReceivedInput.assign` pour une colonne.
    item.record(element, port_provenance_field(port, rank))


def store_port_rank(element, port: str, item, rank: int = None) -> int:
    """UN fichier d'un port de la table qui en garde plusieurs (le contexte d'une card) : `item` prend la place de
    celui du rang `rank`, ou s'AJOUTE à la suite (None) — les autres ne bougent pas. Rend son rang. Lève `ValueError`
    pour un rang que le port n'a pas."""
    from django.db import transaction
    port = canonical_port(element, port)
    with transaction.atomic():
        rows = [row for row in input_rows(element, port) if row.file]
        if rank is None:
            rank = max((row.rank for row in rows), default=-1) + 1
        elif rank not in {row.rank for row in rows}:
            raise ValueError(f"le port « {port} » ne porte aucun fichier au rang {rank}")
        _release_rows(element, [row for row in input_rows(element, port) if row.rank == rank])
        _lay_row(element, port, rank, item)
    _followed(element)
    return rank


def drop_port_rank(element, port: str, rank: int) -> None:
    """RETIRE le fichier du rang `rank` d'un port de la table : il est libéré, et ceux qui le suivent se resserrent —
    un rang est une PLACE (`port_files`), une place vide décalerait les gestes et la provenance des suivants."""
    from django.db import transaction
    from wama.common.models import InputProvenance
    from wama.common.services.process_runs import address
    from wama.common.utils.provenance import forget_provenance
    port = canonical_port(element, port)
    with transaction.atomic():
        rows = input_rows(element, port)
        gone = [row for row in rows if row.rank == rank and row.file]
        if not gone:
            raise ValueError(f"le port « {port} » ne porte aucun fichier au rang {rank}")
        _release_rows(element, gone)
        forget_provenance(element, port_provenance_field(port, rank))
        for row in (row for row in rows if row.rank > rank):
            traces = InputProvenance.objects.filter(**address(element), field=port_provenance_field(port, row.rank))
            row.rank -= 1
            row.save(update_fields=['rank'])
            traces.update(field=port_provenance_field(port, row.rank))
    _followed(element)


def _followed(element) -> None:
    """L'entrée de `element`, ou un geste posé sur elle, vient de changer : ses versions la suivent (`fork_follow`)."""
    from wama.common.services import fork_follow
    fork_follow.changed(element)


def store_received_ports(request, user, element, app_name: str, ports=None) -> str:
    """Range sur `element` (déjà créé) ce que la requête de dépôt a reçu sur chacun des ports que
    son modèle DÉCLARE vivre dans la table commune (`register_port_fields(…, table=…)`), sous l'id
    du port (`media_paths.received_port`) — UN geste pour la vue écrite à la main (le Describer et
    son contexte, 2026-12-02) et pour celle que le générateur écrit (`views_gen`, 2026-12-03). Un
    port qui n'a rien reçu ne change pas. `ports` : ceux-là seulement (la vue générée nomme les
    ports de son manifeste qui accompagnent l'entrée).

    « Garder aussi dans mon RAG » (`media_paths.keep_in_rag_field`, posté par la card pour un port de
    CONTEXTE dont la case est cochée) : le texte de chaque fichier rangé entre AUSSI au RAG, sous son
    nom d'origine (`memory.index.add_document_text_to_rag`), au niveau des ajouts du profil — un
    geste de l'utilisateur, jamais l'inertie (la case est décochée par défaut). Par son TEXTE et non
    par son chemin : un lot de N cards en porte N copies, le RAG n'en garde qu'un document.

    Rend '' ou la réserve à dire (une désignation refusée, un fichier que le RAG n'a pas pris, un
    port qui n'a pas pu se ranger) : l'élément est créé quand même, la réserve se dit (`warning`) —
    ne lève jamais."""
    import logging
    import os

    from wama.common.app_registry import is_context_token
    from wama.common.utils.media_paths import keep_in_rag_field, received_port
    said = []
    for port in (table_ports(element) if ports is None else ports):
        try:
            received = received_port(request, user, app_name, port)
            if received.refusal:
                said.append(received.refusal)
            if not received:
                continue
            store_port_inputs(element, port, received)
            if not (is_context_token(port) and request.POST.get(keep_in_rag_field(port))):
                continue
            from wama.common.memory.index import add_document_text_to_rag, kept_text_origin
            for row in input_rows(element, port):
                if not getattr(row.file, 'name', ''):
                    continue
                name = row.original_name or os.path.basename(row.file.name)
                # La FILIATION dit de quelle card et de quel fichier vient le texte : l'effacement de
                # la card le retrouve quel que soit son propriétaire (`services/lineage.py`).
                res = add_document_text_to_rag(user, row.file.path, name,
                                               origin=kept_text_origin(element, row.file.name))
                if res.get('erreur'):
                    said.append(f"{name} : {res['erreur']}")
        except Exception as e:                     # la card existe : on DIT ce qui manque
            logging.getLogger(__name__).warning('[port_fields] %s non rangé : %s', port, e)
            said.append(f"{port} : non rangé ({type(e).__name__})")
    return ' ; '.join(said)


def store_by_nature(element, ports, received) -> str:
    """UNE entrée que plusieurs ports se disputent (l'avatar : photo OU objet 3D) : `received`
    (un `ReceivedInput`) se range sur celui des `ports` que sa NATURE désigne — la règle de
    `_owned_by`, un fichier sans jeton dédié allant au premier port —, et les autres ports sont
    VIDÉS (leurs fichiers libérés) : l'élément n'en garde qu'une. Rend le port choisi."""
    from wama.common.utils.input_match import work_token_for
    ports = list(ports)
    token = work_token_for(received.name)
    port = token if token in ports else ports[0]
    for other in ports:
        if other != port:
            store_port_inputs(element, other, [])
    store_port_inputs(element, port, [received])
    return port


def release_inputs(element, port=None) -> int:
    """La card part (ou un port est remplacé) : ses lignes de la table s'oublient, et chacun de
    leurs fichiers est LIBÉRÉ sous la règle de tout fichier d'une card
    (`queue_duplication.release_held_file` : il appartient à la card, aucune autre ligne ne le
    porte) — annoncé, jamais effacé en silence. Rend le nombre de fichiers libérés ; ne lève
    jamais."""
    return _release_rows(element, input_rows(element, port))


def _release_rows(element, rows) -> int:
    released = 0
    try:
        from wama.common.utils.queue_duplication import release_held_file
        for row in rows:
            # (Une ligne d'emploi sans fichier ne libère rien : la règle refuse un nom vide.)
            if release_held_file(element, row.file.name, holder=row, holder_field='file',
                                 origin=f'port {row.port}'):
                released += 1
            row.delete()
    except Exception:
        import logging
        logging.getLogger(__name__).warning('[port_fields] entrées de %s non libérées', element,
                                            exc_info=True)
    return released


def port_provenance_field(port: str, rank: int) -> str:
    """L'adresse, dans la provenance (`InputProvenance.field`), d'une entrée de la TABLE des ports —
    UNE forme pour ses deux écrivains, le dépôt (`store_port_inputs`) et la copie (`copy_inputs`) :
    le JETON du port pour sa première entrée (la forme que le dépôt écrivait déjà, et que lisent
    `batch_identity` et la migration de l'avatarizer), `<jeton>:<rang>` pour les suivantes — un port
    peut tenir plusieurs fichiers, là où une colonne n'en tient qu'un (relecture du 2026-12-24 : la
    copie écrivait une seconde forme, `port:<jeton>:<rang>`)."""
    rank = int(rank or 0)
    return f'{port}:{rank}' if rank else port


def forget_port_provenance(element, port) -> int:
    """Oublie les traces de provenance des entrées du port `port` de `element` (tous rangs) : elles
    sont remplacées — un fichier téléversé n'a pas de source dans WAMA, et une trace restée là
    désignerait encore l'ancien (l'effacement « copies comprises » retrouverait une card qui ne
    porte plus ce fichier, `share_removal.copies_by_others`). Rend combien ; ne lève jamais. L'oubli
    est celui de toute entrée (`provenance.forget_provenance`), tous rangs du port."""
    from wama.common.utils.provenance import forget_provenance
    return forget_provenance(element, port, ranks=True)


def copy_inputs(source, target, *, own_files=False, port=None) -> int:
    """La copie d'une card (`duplicate_instance`) porte les mêmes entrées : chaque ligne recopiée sur
    la copie — le MÊME fichier, partagé comme celui d'une colonne ; `own_files` (la copie d'une card
    REÇUE) : le fichier est recopié chez le propriétaire de la copie, qui ne désigne plus que les
    siens ; une fonction `(chemin) -> bool` ne recopie que ceux dont elle dit vrai. `port` : celui-là seul.
    Rend le nombre de lignes recopiées ; ne lève jamais."""
    copied = 0
    try:
        from django.core.files import File
        from wama.common.models import ElementInput
        from wama.common.services.light_inputs import read_path
        from wama.common.services.process_runs import address
        from wama.common.utils.media_paths import note_copy
        for row in input_rows(source, port):
            # La copie garde l'EMPLOI : le fichier et ce que la card en fait (ses gestes).
            new = ElementInput(**address(target), port=row.port, rank=row.rank,
                               original_name=row.original_name, user_id=target.user_id,
                               edits=dict(row.edits or {}))
            if row.file and (own_files(row.file.name) if callable(own_files) else own_files):
                with open(read_path(row.file.name), 'rb') as handle:
                    new.file.save(row.original_name or row.file.name.rsplit('/', 1)[-1],
                                  File(handle), save=False)
                note_copy(new.file.name)
                # Le fichier est recopié sous un autre nom : ses gestes le suivent.
                if new.edits.get('file') == row.file.name:
                    new.edits['file'] = new.file.name
                # La recopie garde l'adresse de l'original, comme celle d'une colonne
                # (`queue_duplication._copy_files_to`, `kind='app'`) : l'effacement « copies
                # comprises » la retrouve (`share_removal.copies_by_others`, décision de Fabien du
                # 2026-12-24 — elle était introuvable).
                from wama.common.utils.provenance import record_provenance
                record_provenance(target, port_provenance_field(row.port, row.rank), kind='app',
                                  ref=row.file.name, original_name=row.original_name)
            else:
                new.file = row.file.name
            if not row.file and row.edits and row.edits.get('file') == _use_file(source, row.port, row.rank):
                # Un port que garde une COLONNE : la copie a la sienne (le même fichier, ou sa
                # recopie chez un autre propriétaire) — ses gestes désignent celui-là.
                new.edits['file'] = _use_file(target, row.port, row.rank)
            new.save()
            copied += 1
    except Exception:
        import logging
        logging.getLogger(__name__).warning('[port_fields] entrées de %s non recopiées', source,
                                            exc_info=True)
    return copied


# ── LE CONTENU TEXTE SAISI (2026-11-29, `INPUT_MODEL_MATCHING §6.13`) ─────────────────────────────
# Décision de Fabien du 2026-11-26 : la CONSIGNE reste une valeur en base ; le CONTENU saisi (le
# texte à dire, à traduire, des paroles) devient un `.txt` rangé sur son port (`work_text`) et traité
# comme tout document déposé. Le champ texte de l'élément n'en est plus que le CACHE (affichage,
# recherche, lecture par la tâche) — celui que sa spec de détail déclare pour le texte de son entrée
# (`source_text`). Deux gestes, pour toute app, sans une ligne chez elle : la NAISSANCE
# (`store_typed_content`, appelée par la vue d'ajout — celle que le générateur écrit comprise) et
# l'ÉCRITURE du cache par un réglage (`follow_typed_content`, appelée par les écrivains de réglages).

def typed_content_port(model) -> str:
    """Le port de CONTENU texte (jeton de `kind: 'text'`, rôle `travail` — `app_modes.INPUT_TYPES`)
    que le modèle d'élément RANGE : déclaré (`register_port_fields`, colonne ou table), sinon
    homonyme. '' quand il n'en range aucun. Lu à la déclaration de l'app, jamais au catalogue : il
    vaut sans modèle installé."""
    from wama.common.app_registry import is_content_token
    from wama.common.utils.app_modes import INPUT_TYPES
    model = model if isinstance(model, type) else type(model)
    held = {*port_field_map(model), *table_ports(model), *_field_names(model)}
    return next((token for token in INPUT_TYPES if is_content_token(token) and token in held), '')


def typed_content_cache(model) -> str:
    """Le champ TEXTE où l'élément garde le texte de son contenu — un CACHE dérivé de son fichier :
    celui que la spec de détail de son app déclare pour le texte de l'entrée (`source_text`), quand
    c'est une colonne texte du modèle. '' sinon."""
    from django.db import models as dj

    from wama.common.utils.detail_registry import DetailRegistry
    model = model if isinstance(model, type) else type(model)
    # Le cache DÉCLARÉ du port de contenu (`caches=`, 2026-12-01) prime : la spec du volet nomme
    # la consigne d'une app qui a les deux (la description du composer, à côté de ses paroles).
    declared = (_CACHES.get(_label(model)) or {}).get(typed_content_port(model))
    if declared:
        name = declared
    else:
        surface = DetailRegistry.surface_of(model)
        name = ((DetailRegistry.get(surface) or {}).get('spec') or {}).get('source_text') if surface else None
    if not isinstance(name, str):
        return ''
    try:
        field = model._meta.get_field(name)
    except Exception:
        return ''
    return name if isinstance(field, (dj.TextField, dj.CharField)) else ''


def typed_content_text(element):
    """Le texte que DIT le fichier du port de contenu de `element` (lu en UTF-8, blancs de bord
    retirés) ; None quand le port ne porte rien, ou un document qui ne se lit pas comme un texte
    brut (un `.pdf`, un `.docx` versés)."""
    port = typed_content_port(element)
    value = port_value(element, port) if port else None
    if not value:
        return None
    try:
        with value.open('rb') as handle:
            return handle.read().decode('utf-8').strip()
    except Exception:
        return None


def store_typed_content(element, text, *, title: str = '') -> bool:
    """Le contenu SAISI de `element` (déjà créé) devient le `.txt` de son port de contenu
    (`media_paths.typed_content`), rangé comme tout fichier reçu (`store_port_inputs` : dans sa
    colonne s'il en a une, sinon dans la table commune ; le fichier qu'il remplace est LIBÉRÉ).
    Rend False sans rien écrire quand l'élément ne range aucun contenu texte, ou que le texte est
    vide. Le CACHE (`typed_content_cache`) reste l'affaire de l'appelant : il peut en garder une
    version nettoyée (le synthesizer)."""
    port = typed_content_port(element)
    text = str(text or '').strip()
    if not port or not text or getattr(element, 'pk', None) is None:
        return False
    from wama.common.utils.media_paths import typed_content
    return bool(store_port_inputs(element, port, [typed_content(
        text, title=title, fallback=type(element)._meta.app_label)]))


def _same_text(one, other) -> bool:
    """Deux textes disent la même chose, aux fins de ligne et aux blancs de bord près (un champ de
    formulaire rend `\r\n`, un fichier `\n`)."""
    def plain(text):
        return str(text or '').replace('\r\n', '\n').replace('\r', '\n').strip()
    return plain(one) == plain(other)


def content_file_text(element):
    """Le texte que DIT le fichier du port de contenu, quel que soit son format : un `.txt` lu tel
    quel (`typed_content_text`), un document versé lu par l'extracteur commun
    (`document_text.read_text`). None sans fichier, ou si le document ne se lit pas."""
    said = typed_content_text(element)
    if said is not None:
        return said
    port = typed_content_port(element)
    value = port_value(element, port) if port else None
    if not value:
        return None
    try:
        from wama.common.utils.document_text import read_text
        return read_text(value.path).strip()
    except Exception:
        return None


def follow_typed_content(element, touched=None, *, typed: bool = False) -> bool:
    """Le CACHE texte d'un contenu vient d'être ÉCRIT : le fichier de son port le SUIT — un `.txt`
    neuf remplace l'ancien, libéré. Le fichier fait foi (`INPUT_MODEL_MATCHING §6.13` : un contenu
    est un fichier, sa copie en base un cache). `touched` : les champs que l'écriture a changés
    (None : tous). Ne fait rien quand le cache n'en est pas, quand il est vide (un texte vide ne
    retire pas l'entrée) ou quand le fichier dit déjà ce texte. Rend True quand le fichier a été
    réécrit. Deux écrivains, deux règles :

    `typed` — une SAISIE de l'utilisateur (la ⚙ d'une card, celle de son lot, une étape du Studio :
    `batch_views.settings_saved`). Taper, coller, corriger ou verser prennent le MÊME chemin
    (Fabien, 2026-12-02) : le texte saisi devient le fichier du port, comme à la naissance de la
    card ; le fichier qu'il remplace — un document versé compris — est libéré, jamais effacé en
    silence. Un enregistrement qui ne change pas le texte ne touche à rien (le document versé est
    lu par l'extracteur commun, `content_file_text`).

    Sinon — un PROCESS a écrit le cache (`task_skeleton._follow_written_content`) : le fichier ne
    suit que pour un contenu pris en saisie seule (`app_registry.typed_only`, le texte à dire de
    l'avatarizer) ou quand le port n'a PAS ENCORE de fichier (des paroles écrites par un process
    deviennent le fichier). Un fichier présent se garde : le cache peut n'en être qu'une forme
    DÉRIVÉE (le texte nettoyé du synthesizer, remis en cache après chaque traitement), et la
    réécrire remplacerait l'original de l'utilisateur."""
    cache = typed_content_cache(element)
    if not cache or (touched is not None and cache not in touched):
        return False
    text = str(getattr(element, cache, '') or '').strip()
    if not text:
        return False
    if typed:
        return False if _same_text(content_file_text(element), text) else store_typed_content(
            element, text)
    from wama.common.app_registry import content_types, typed_only
    from wama.common.utils.app_modes import INPUT_TYPES
    port = typed_content_port(element)
    accept = (INPUT_TYPES.get(port) or {}).get('accept')
    if (port and port_value(element, port)) and not typed_only(
            {'id': port, 'group': 'travail', 'types': content_types(accept, element._meta.app_label)}):
        return False
    if _same_text(typed_content_text(element), text):
        return False
    return store_typed_content(element, text)


# ── L'EMPLOI : ce que la card FAIT du fichier d'un port (2026-11-29, `ROUTE §10.7.14 ㉑`) ──────────
# Décision de Fabien du 2026-11-28 (proposition (a'), conditions du concile) : une ligne de la table
# est l'EMPLOI d'un port par une card — son fichier et les GESTES que la card pose sur ses pistes
# (`ElementInput.edits`). La piste appartient au fichier (`media_marks`), les gestes à l'emploi :
# deux cards coupent différemment la même vidéo. Chaque liste de gestes NOMME sa piste (un fichier
# en porte plusieurs) ; l'unicité (card, port, rang) est celle de la table. Un port que garde une
# COLONNE reçoit, au premier geste, une ligne SANS fichier, qui ne porte que ses gestes et s'en va
# avec le dernier ; tout lecteur d'un fichier l'ignore (`port_files`, `release_inputs`,
# `copy_inputs`, le retrait, la purge, le transfert).

def _use_file(element, port: str, rank: int = 0) -> str:
    """Le nom du fichier de `port` au rang `rank` sur `element`, '' quand il n'y en a pas."""
    files = port_files(element, canonical_port(element, port))
    return (getattr(files[rank], 'name', '') or '') if 0 <= rank < len(files) else ''


def _use_row(element, port: str, rank: int = 0):
    return next((row for row in input_rows(element, canonical_port(element, port))
                 if row.rank == rank), None)


def port_edits(element, port: str, rank: int = 0) -> dict:
    """Les GESTES que la card a posés sur les pistes du fichier de `port` (rang `rank`) :
    `{clé de piste du fichier: [geste, …]}`, {} sans geste. Des gestes posés sur un AUTRE fichier
    que celui que le port porte aujourd'hui (il a été remplacé) ne se lisent plus : ils n'ont plus
    d'objet. Ne lève jamais."""
    try:
        stored = getattr(_use_row(element, port, rank), 'edits', None) or {}
        name = _use_file(element, port, rank)
        if not isinstance(stored, dict) or not name or stored.get('file') != name:
            return {}
        tracks = stored.get('tracks')
        return {str(key): list(edits) for key, edits in tracks.items()
                if isinstance(edits, list) and edits} if isinstance(tracks, dict) else {}
    except Exception:
        return {}


def port_start(element, port: str, rank: int = 0) -> float:
    """Le DÉPART du fichier de `port` sur l'axe de ce qui le compose, en secondes (décision D-h du 2026-12-08 : « le
    décalage d'un flux se range sur l'emploi du fichier, à côté de sa coupe ») ; 0 : il part avec lui. Négatif : il a
    commencé avant, son début ne s'entend pas. Ne lève jamais."""
    try:
        stored = getattr(_use_row(element, port, rank), 'edits', None) or {}
        return float(stored.get('start') or 0) if stored.get('file') == _use_file(element, port, rank) else 0.0
    except Exception:
        return 0.0


#: Un départ n'a de sens qu'à l'échelle d'un enregistrement.
START_LIMIT = 24 * 3600.0


def store_port_start(element, port: str, seconds, rank: int = 0) -> float:
    """Pose le départ (`port_start`) du fichier de `port`, à la milliseconde. Lève `ValueError` : aucun fichier à ce rang,
    ou un départ illisible."""
    import math
    try:
        seconds = float(str(seconds).strip().replace(',', '.'))
    except (TypeError, ValueError):
        seconds = math.nan
    if not math.isfinite(seconds) or abs(seconds) > START_LIMIT:
        raise ValueError("le départ se donne en secondes, par exemple 12,5.")
    seconds = round(seconds, 3)
    _store_use(element, port, rank, start=seconds)
    return seconds


def store_port_edits(element, port: str, track: str, edits, rank: int = 0) -> dict:
    """Range la liste `edits` des gestes de la piste `track` du fichier de `port` (rang `rank`) —
    une liste vide la retire. Rend ce qui est rangé pour cet emploi (`port_edits`). Un port que
    garde une colonne reçoit sa ligne d'emploi sans fichier ; elle s'en va quand il n'y reste aucun
    geste ni départ (une ligne qui garde un fichier reste, vidée). Lève `ValueError` quand le port ne porte
    aucun fichier à ce rang : un geste se pose sur un fichier."""
    return _store_use(element, port, rank, track=str(track), edits=edits)


def _store_use(element, port: str, rank: int, *, track: str = None, edits=(), start: float = None) -> dict:
    """L'emploi du fichier de `port`, réécrit : la liste `edits` de sa piste `track`, ou son départ `start`."""
    from django.db import transaction
    from wama.common.models import ElementInput
    from wama.common.services.process_runs import address
    port = canonical_port(element, port)
    name = _use_file(element, port, rank)
    if not name:
        raise ValueError(f"le port « {port} » ne porte aucun fichier au rang {rank}")
    with transaction.atomic():
        _followed(element)                            # à l'enregistrement de cette transaction
        kept = port_edits(element, port, rank)        # des gestes périmés ne se reportent pas
        start = port_start(element, port, rank) if start is None else start
        if track is not None:
            kept.pop(track, None)
            if edits:
                kept[track] = list(edits)
        row = _use_row(element, port, rank)
        if not kept and not start:
            if row is not None and not row.file:
                row.delete()
            elif row is not None and row.edits:
                row.edits = {}
                row.save(update_fields=['edits'])
            return {}
        if row is None:
            row = ElementInput(**address(element), port=port, rank=rank, user_id=element.user_id)
        row.edits = {'file': name, 'tracks': kept, **({'start': start} if start else {})}
        row.save()
    return kept


def adopt_file(rows, address: dict, port: str, name: str, *, user_id, original_name: str = '') -> bool:
    """Un port QUITTE sa colonne pour la table : son fichier entre dans la ligne d'emploi qui
    existe déjà (celle, sans fichier, qui garde ses gestes — ils restent ceux de ce fichier), sinon
    dans une ligne neuve. `rows` : le modèle des lignes — celui de la MIGRATION qui déplace la
    colonne (`apps.get_model('common', 'ElementInput')`), d'où des arguments tout en données.
    Rend False sans rien écrire quand le port porte déjà un fichier dans la table.

    ⚠ La forme d'avant (« créer la ligne si le port n'en a aucune », migration de l'avatar) aurait
    SAUTÉ un port qui n'avait qu'une ligne d'emploi : son fichier ne serait jamais entré dans la
    table, et serait parti avec la colonne."""
    held = rows.objects.filter(**address, port=port)
    if not name or held.exclude(file='').exists():
        return False
    use = held.filter(rank=0).first()
    if use is None:
        rows.objects.create(**address, port=port, rank=0, file=name,
                            original_name=(original_name or '')[:255], user_id=user_id)
    else:
        use.file = name
        use.original_name = (original_name or '')[:255]
        use.save(update_fields=['file', 'original_name'])
    return True
