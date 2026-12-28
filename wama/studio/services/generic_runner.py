"""
Studio — runner GÉNÉRIQUE piloté par le CONTRAT d'app (STUDIO_VISION « principe directeur »,
2026-07-12). Zéro logique par app : tout vient des sources uniques.

Une app est éligible quand sa triade est NORMALISÉE :
  1. `wama.tool_api.add_to_<app>(user, file_path, **params)` → `{'item_id': int, ...}`
     (les params sont FILTRÉS sur la signature réelle — introspection, pas d'encodage) ;
  2. `wama.tool_api.start_<app>(user, item_id)` ;
  3. adapter DETAIL enregistré (clés canoniques `status`/`result_file`,
     INSPECTOR_DETAIL_FIELDS.md) + champ `progress` canonique du modèle (CONV §2) ;
  4. `params.py` (…PARAMS_JSON) = source UNIQUE des paramètres de nœud — `params_attr`
     est un POINTEUR vers ce schéma, jamais une copie.

Déclarer une app ici = quelques lignes de manifeste. Vocabulaire optionnel (spécificités
DÉCLARÉES, pas codées) : `primary_input='prompt'` (entrée = texte) ; `extra_params_spec`
(réglages PROPRES AU NŒUD, absents du schéma d'app, déclarés sous la forme commune `Param` —
2026-10-12) ; `param_ports` (`{réglage du nœud: port}` : le réglage REMPLIT ce port quand aucun
lien n'y arrive — l'avatar nommé de l'avatarizer, 2026-11-26). `input_kwarg`, `fixed_kwargs` et
`auto_start` sont RETIRÉS le 2026-11-26 (`REMOVAL_LEDGER R250`) : l'outil d'ajout est dérivé de la
card (`tool_api._card_creator`), il prend chaque port sous son nom et ne lance rien. Le shim
`runners.py` se vide en miroir. Les réglages d'un nœud se lisent à UN endroit :
`services/node_params.node_schema`.
"""
from __future__ import annotations


# Manifeste des apps NORMALISÉES (contrat rempli). Depuis 2026-08-11 (route §10.1), les E/S
# (`input_kinds`/`primary_input`/`output_type`) sont DÉRIVÉES des ports (`studio_node_ports`,
# accesseur unique) par `_fill_io_from_ports()` ci-dessous — fin de la double saisie qui avait
# dérivé (converter avait perdu `archive`). L'ordre du port travail = priorité de résolution
# quand plusieurs entrées typées arrivent sur le nœud (ordre d'APP_CATALOG.input_types, préservé).
#
# Déclarer une E/S ici reste possible mais devient un OVERRIDE : un nœud volontairement plus
# étroit que l'app le DIT via `io_scope` (spécificité déclarée). Sans `io_scope`, une E/S
# déclarée à la main est traitée comme une DÉRIVE par studio_redundancy.
GENERIC_APPS = {
    'synthesizer': {
        'params_module': 'wama.synthesizer.params',
        'params_attr': 'PARAMS_JSON',
    },
    'composer': {
        'params_module': 'wama.composer.params',
        'params_attr': 'PARAMS_JSON',
    },
    'imager': {
        'primary_input': 'prompt',
        'io_scope': "entrée principale = la consigne ; l'image de départ arrive par son port. "
                    "L'app a un nœud par domaine (image, vidéo) : cette entrée est celle de son outil",
        'params_module': 'wama.imager.params',
        'params_attr': 'IMAGE_PARAMS_JSON',
    },
    'transcriber': {
        'params_module': 'wama.transcriber.params',
        'params_attr': 'PARAMS_JSON',
    },
    'describer': {
        'params_module': 'wama.describer.params',
        'params_attr': 'PARAMS_JSON',
    },
    'reader': {
        'params_module': 'wama.reader.params',
        'params_attr': 'PARAMS_JSON',
    },
    'enhancer': {
        'input_kinds': ('image', 'video'),
        'io_scope': "entrée principale de l'outil de l'app = image ou vidéo. L'app a un nœud par "
                    "domaine : l'audio a le sien, à ses ports",
        'params_module': 'wama.enhancer.params',
        'params_attr': 'MEDIA_PARAMS_JSON',
    },
    'converter': {
        'params_module': 'wama.converter.params',
        'params_attr': 'PARAMS_JSON',
    },
    'avatarizer': {
        'input_kinds': ('audio',),
        'io_scope': "nœud V1 = audio en entrée principale ; l'avatar arrive par son port image, ou "
                    "NOMMÉ par un réglage du nœud (avatars de la médiathèque que l'utilisateur voit)",
        'params_module': 'wama.avatarizer.params',
        'params_attr': 'PARAMS_JSON',
        # L'avatar est une ENTRÉE de la card (port image), pas un réglage : il n'a pas sa place au
        # schéma de l'app, dont la modale règle un élément. Le nœud le NOMME aussi par un réglage
        # propre — sous la forme commune (`Param`, 2026-10-12), sa liste servie par la source
        # `avatar_gallery` (les noms que la médiathèque résout) —, qui REMPLIT le port image quand
        # aucun lien n'y arrive (`param_ports`, 2026-11-26 : l'outil d'ajout dérivé de la card prend
        # le nom d'un asset sur un port fichier). Les pipelines enregistrés le portent sous ce nom.
        # ⚠ Un LITTÉRAL, jamais une expression : ce registre est écrit par la facette `studio` du
        # manifeste (`manifests/builtin/app._project_studio`), qui ne relit et n'écrit que des
        # littéraux — un `schema_to_dicts([Param(…)])` y était lu « expression », donc projeté en
        # écart perpétuel et refusé à l'écriture (mesuré le 2026-10-13). Chaque entrée est un
        # `Param` réduit à ses champs déclarés (les autres gardent leur défaut) ; `node_params`
        # la normalise par `Param(**entrée)`, qui refuse un champ inconnu.
        'extra_params_spec': [
            {'name': 'avatar_gallery_name', 'type': 'select', 'label': 'Avatar',
             'options_source': 'avatar_gallery', 'contexts': ['item'], 'stales': [],
             'help': 'Les avatars de la médiathèque que vous voyez : les vôtres, les partagés, '
                     'la galerie.'},
        ],
        'param_ports': {'avatar_gallery_name': 'work_image'},
    },
    'anonymizer': {
        'params_module': 'wama.anonymizer.params',
        'params_attr': 'PARAMS_JSON',
    },
}


def _twin_can_create(label: str) -> bool:
    """Un nœud studio CRÉE l'élément par l'outil `add_to_<app>` : une jumelle sans cet outil
    afficherait un nœud qui ne peut pas tourner. Elle n'entre donc au registre que s'il existe —
    le manque est celui du GÉNÉRATEUR, il ne se maquille pas ici. (Une app née d'un manifeste a le
    sien depuis le 2026-11-01, dérivé de la vue de dépôt de sa card : `tool_api._card_creator`, celui de toute app depuis le 2026-11-26.)
    La règle de dérivation est lue telle quelle (`creator_derivable`) : ce module peut se charger
    PENDANT `tool_api`, avant que l'outil ne soit enregistré."""
    from wama.tool_api import TOOL_REGISTRY, creator_derivable
    return f'add_to_{label}' in TOOL_REGISTRY or creator_derivable(label)


def _born_studio_entry(declarations: dict):
    """Le nœud qu'une app NÉE D'UN MANIFESTE déclare (facette `studio`, `runnable` vrai), réduit au
    DÉCLARATIF que `write_back` écrirait dans ce registre (`builtin/app._studio_target`,
    `STUDIO_FIELDS`) — la même projection, jamais une seconde liste de champs."""
    studio = declarations.get('studio') or {}
    if not studio.get('runnable'):
        return None
    from wama.common.manifests.builtin.app import _studio_target
    return _studio_target({'body': {'studio': studio}}) or None


# Les JUMELLES du bac à sable : le nœud de leur source, module de params re-ciblé sur leur paquet
# (décision de Fabien, 2026-10-06 — `sandbox.inject_sandbox_registry`), AVANT la dérivation des E/S ;
# une app NÉE D'UN MANIFESTE, celui que son manifeste déclare (2026-11-01).
from wama.common.sandbox import inject_sandbox_registry  # noqa: E402
inject_sandbox_registry(GENERIC_APPS, runnable=_twin_can_create, born=_born_studio_entry)


def _derive_io_from_ports(app_id):
    """E/S du nœud depuis l'accesseur UNIQUE de ports (route §10.1 — fin de la double saisie).

    L'ordre des types du port `travail` est PRÉSERVÉ : c'est la priorité de résolution de
    l'entrée primaire (cf. `create()`), héritée de l'ordre d'APP_CATALOG.input_types. Ne pas
    trier — la variante manifeste (`projection.derive_io_from_ports`) trie, elle, parce
    qu'elle ne sert qu'à une comparaison insensible à l'ordre.
    """
    from wama.common.app_registry import node_ports, principal_entry
    ports = node_ports(app_id) or {}
    # L'entrée principale est celle qui SUFFIT à créer l'élément (`principal_entry`, lue sur la
    # forme d'entrée que la card applique aussi). Les deux règles écrites ici le 30/09 et le 03/10
    # en sont deux cas : le fichier de travail du synthesizer (« l'un OU l'autre » avec la consigne)
    # arrive en argument nommé (`port_arguments`), comme le morceau à reprendre du composer (un port
    # de travail qu'aucun modèle n'exige, à côté d'une consigne que tous exigent) — sans quoi une
    # chaîne « Texte → Composer » échouait (mesuré sur le catalogue réel).
    io = dict(principal_entry(ports.get('inputs', [])))
    out_types = [t for t in ((ports.get('output') or {}).get('types') or []) if t]
    io['output_type'] = out_types[0] if len(out_types) == 1 else ('auto' if out_types else None)
    return io


def _fill_io_from_ports():
    """Complète à l'import les E/S manquantes de chaque entrée depuis les ports.

    Une entrée SANS côté entrée déclaré reçoit `input_kinds` (prioritaire) ou
    `primary_input` ; une entrée sans `output_type` le reçoit des ports. Les clés remplies
    sont tracées dans `_io_derived` — `studio_redundancy` s'en sert pour distinguer
    « dérivé » (concordance par construction) / « rétréci déclaré » (`io_scope`) / « dérive ».
    """
    for app_id, conf in GENERIC_APPS.items():
        derived = _derive_io_from_ports(app_id)
        filled = []
        if 'input_kinds' not in conf and 'primary_input' not in conf:
            if derived.get('input_kinds'):
                conf['input_kinds'] = derived['input_kinds']
                filled.append('input_kinds')
            elif derived.get('primary_input'):
                conf['primary_input'] = derived['primary_input']
                filled.append('primary_input')
        if 'output_type' not in conf and derived.get('output_type') is not None:
            conf['output_type'] = derived['output_type']
            filled.append('output_type')
        conf['_io_derived'] = tuple(filled)


_fill_io_from_ports()


# ── UN NŒUD PAR DOMAINE (décision de Fabien du 2026-11-14, `ROUTE §10.6 4.5`, étape ⑦) ─────────
# `GENERIC_APPS` reste indexé par APP : c'est la déclaration que la facette `studio` du manifeste
# écrit, et la vue de l'OUTIL (`add_to_<app>` est celui de l'app, le domaine en argument — D1).
# Un NŒUD, lui, se nomme comme le domaine se nomme partout (`app_modes.domain_names`) : l'app pour
# une app d'un seul domaine, `<app>.<domaine>` pour chaque domaine d'une app qui en a plusieurs.
# Tout ce qu'il a de propre se DÉRIVE de la déclaration du domaine — ses ports par la règle de sa
# card (`app_registry.node_ports`), ses E/S de ces ports, son schéma (`app_modes.domain_schema`,
# `node_params.node_schema`), son élément (`DetailRegistry`, qui lit le nom) : rien ne se redit ici.

def node_app(key) -> str:
    """L'app d'un nœud (`enhancer.audio` → `enhancer`)."""
    from wama.common.utils.app_modes import surface_app
    return surface_app(key or '')


def node_domain(key):
    """Le domaine que NOMME un nœud (`enhancer.audio` → `audio`), None pour le nœud d'une app."""
    from wama.common.utils.app_modes import surface_domain
    return surface_domain(key or '')


def node_key(app, domain=None) -> str:
    """Le nœud de `domain` dans `app` : `<app>.<domaine>` quand l'app a plusieurs domaines, l'app
    sinon — la lecture inverse de `node_app` / `node_domain`, pour qui part d'un ÉLÉMENT."""
    from wama.common.utils.app_modes import DOMAIN_SEPARATOR, has_domain_tabs
    return f'{app}{DOMAIN_SEPARATOR}{domain}' if domain and has_domain_tabs(app) else app


def node_keys() -> list:
    """Les nœuds d'app que le Studio sait exécuter, dans l'ordre du registre : un par app, un par
    DOMAINE pour une app qui en a plusieurs."""
    from wama.common.utils.app_modes import domain_names
    return [name for app in GENERIC_APPS for name in domain_names(app)]


def node_conf(key):
    """La déclaration d'un nœud, ou None : celle de l'app (`GENERIC_APPS`) pour un nœud d'app — et
    pour l'app ENTIÈRE d'une app à plusieurs domaines, la vue de son outil —, et pour le nœud d'un
    domaine celle de son app avec les E/S de CE domaine, dérivées de ses ports. Une E/S écrite à
    la main sur l'app (`io_scope`) décrivait un nœud unique : elle ne vaut pas pour un domaine."""
    if key in GENERIC_APPS:
        return GENERIC_APPS[key]
    from wama.common.utils.app_modes import get_domain
    app, domain = node_app(key), node_domain(key)
    if app not in GENERIC_APPS or not domain or not get_domain(app, domain):
        return None
    conf = {k: v for k, v in GENERIC_APPS[app].items()
            if k not in ('input_kinds', 'primary_input', 'output_type', 'io_scope', '_io_derived')}
    conf.update({k: v for k, v in _derive_io_from_ports(key).items() if v is not None})
    return conf


def _error_text(res):
    """Texte LISIBLE d'un retour d'outil en erreur : `detail` s'il existe, sinon `error`.

    Les refus de permission renvoient {'error': 'forbidden', 'detail': '<phrase>'} (forme
    partagée avec `AppAccessMiddleware._deny`) — sans ça, le run afficherait « forbidden ».
    """
    return res.get('detail') or res.get('error')


# ── Les PORTS du nœud → les arguments de l'outil (2026-09-30) ──────────────────────────────────
# Constat de Fabien : « le studio utilise les apps en tant que card ; si l'app déclare ses
# capacités, le studio en hérite, c'est tout ». Mesuré le même jour : le nœud AFFICHAIT tous les
# ports de l'app (`studio_node_ports`, dérivés des modèles) mais le runner n'en transmettait
# qu'UN — l'entrée principale ; les autres liens étaient ignorés sans un mot (synthesizer : voix de
# référence ; composer : mélodie ; avatarizer : image, objet 3D…). La règle est désormais une
# convention, pas une table : **un port arrive dans l'argument DU MÊME NOM de l'outil**
# (`add_to_<app>`). Une app qui lit un port de plus l'ajoute à sa signature — rien ici ne change.
# Un port que l'outil ne lit pas encore est une ERREUR DITE au lancement ; la liste de ces ports
# est tenue par un test qui ne peut que descendre (`studio/tests/tests_node_ports.py`).

def _node_ports(app_id):
    from wama.common.app_registry import node_ports
    return (node_ports(app_id) or {}).get('inputs', [])


def _tool_ports(app_id):
    """Les ports de L'OUTIL d'ajout quand il les porte (`wama_ports`, l'outil dérivé de la card) :
    ceux dont il a tiré sa signature, au catalogue de son chargement ; sinon ceux du nœud. Ce qui
    juge les ARGUMENTS de l'outil (l'entrée principale, les arguments à plusieurs fichiers) les lit
    ici — le catalogue peut avoir bougé depuis, en base de test il est vide."""
    from wama.tool_api import TOOL_REGISTRY
    carried = getattr(TOOL_REGISTRY.get(f'add_to_{node_app(app_id)}'), 'wama_ports', None)
    if not carried:
        return _node_ports(app_id)
    if node_domain(app_id):        # le nœud d'un domaine : ceux de l'outil que ce domaine garde
        from wama.common.app_registry import ports_for_domain
        return ports_for_domain(node_app(app_id), node_domain(app_id), carried)
    return carried


def primary_ports(app_id, ports=None) -> set:
    """Les ports par lesquels arrive l'ENTRÉE PRINCIPALE du nœud (transmise par `create`).
    `ports` : ceux que l'appelant a déjà lus (`_node_ports` relit les capacités des modèles)."""
    conf = node_conf(app_id)
    ports = _node_ports(app_id) if ports is None else ports
    if conf.get('primary_input') == 'prompt':
        # Le port TEXTE principal en est aussi quand il n'est pas une consigne (le contenu texte,
        # `work_text`, 2026-11-26) ; un lien enregistré sur `prompt` reste lu (`create`).
        from wama.common.app_registry import principal_text_port
        text = principal_text_port(ports)
        return ({'prompt'} | {p['id'] for p in ports if p.get('group') == 'prompt'}
                | ({text} if text else set()))
    kinds = set(conf.get('input_kinds') or ())
    return {p['id'] for p in ports
            if p.get('group') == 'travail' and kinds & set(p.get('types') or [])}


def port_argument_name(app_id, port_id, accepted=None):
    """L'argument de l'outil où ARRIVE le port `port_id` : celui du MÊME NOM ; à défaut, le CHAMP
    qui garde la valeur du port sur l'élément de l'app, quand l'outil le prend sous ce nom (le texte
    à dire de l'avatarizer, `text_content`) — lu au lecteur commun (`port_fields.port_field`,
    2026-11-24 ; c'était `source_text` de la spec de détail, une copie de la même liaison, et pour la
    seule consigne). `None` : l'outil ne le lit pas."""
    if accepted is None:
        from wama.tool_api import tool_arg_names
        accepted = tool_arg_names(f'add_to_{node_app(app_id)}')
    if port_id in accepted:
        return port_id
    from wama.common.utils.detail_registry import DetailRegistry
    from wama.common.utils.port_fields import canonical_port, port_field, registered_aliases
    model = (DetailRegistry.get(app_id) or {}).get('model')
    if model is not None:
        # Un port RENOMMÉ (`aliases`) : l'outil, dérivé de la card à son chargement, le prend sous
        # le nom que le catalogue disait ALORS — le nouveau, ou l'ancien tant que le processus n'a
        # pas été relancé depuis la synchro (le texte à dire de l'avatarizer, 2026-11-29). Le même
        # port, quel que soit le nom lu ici.
        current = canonical_port(model, port_id)
        former = [old for old, port in (registered_aliases().get(model._meta.label) or {}).items()
                  if port == current]
        for name in (current, *former):
            if name in accepted:
                return name
    field = port_field(model, port_id) if model is not None else ''
    return field if field and field in accepted else None


def work_arguments(app_id) -> set:
    """Les arguments de `add_to_<app>` où arrivent PLUSIEURS fichiers ensemble
    (`tool_api.arrival_arguments`, 2026-11-17) : ceux d'un port de travail dont le jeton déclare
    `multi` (`app_modes.INPUT_TYPES`) — la déclaration que la card lit pour son `input multiple`
    (2026-11-18 ; un résultat existant, `work_result`, n'en est pas). La règle de `create` et de
    `port_arguments`, lue ici une fois : l'entrée principale dans son argument
    (`primary_argument`), un autre port dans l'argument du même nom ; un port que l'outil ne lit
    pas encore (`unwired_ports`) n'en donne aucun."""
    return _file_arguments(app_id, several=True)


def single_file_arguments(app_id) -> set:
    """Les arguments de `add_to_<app>` d'un port FICHIER qui en prend UN (référence, résultat
    existant : jeton sans `multi`) — l'`input` sans `multiple` de la card. `tool_api._arrival` y
    refuse une liste de plusieurs fichiers, pour toute app, réelle ou née d'un manifeste
    (2026-11-18)."""
    return _file_arguments(app_id, several=False)


def _file_arguments(app_id, *, several: bool) -> set:
    """Les arguments des ports FICHIER du nœud qui prennent plusieurs fichiers (`several`, port de
    travail `multi`) ou un seul — la lecture commune de `work_arguments` et `single_file_arguments`."""
    if node_conf(app_id) is None:
        return set()
    from wama.tool_api import tool_arg_names
    accepted = tool_arg_names(f'add_to_{node_app(app_id)}')
    ports = _tool_ports(app_id)
    primary = primary_ports(app_id, ports)
    found = set()
    from wama.common.app_registry import holds_several, typed_only
    for port in ports:
        if typed_only(port):       # une consigne, un contenu que l'app ne prend qu'en saisie
            continue
        # Plusieurs fichiers POUR un élément (le contexte, 2026-12-02) : ni une arrivée qui fait un
        # lot, ni un port à un seul fichier — l'outil d'ajout les prend en liste.
        if holds_several(port):
            continue
        takes_several = port.get('group') == 'travail' and bool(port.get('multi'))
        if takes_several != several:
            continue
        name = (primary_argument(app_id) if port['id'] in primary
                else port_argument_name(app_id, port['id'], accepted))
        if name in accepted:
            found.add(name)
    return found


def primary_argument(app_id):
    """L'argument de `add_to_<app>` où arrive l'ENTRÉE PRINCIPALE du nœud : le premier de ses ports
    principaux (`primary_ports`, dans l'ordre des ports) que l'outil prend sous son nom — l'outil
    dérivé de la card les prend tous (`tool_api._card_creator`, 2026-11-26) —, sinon le premier
    argument de l'outil de la MÊME nature (un texte pour une entrée consigne, un fichier sinon :
    la signature de l'outil est tirée du catalogue à son chargement, les ports du nœud à la
    lecture), sinon le premier argument. Lu par `create` et par `work_arguments`."""
    from wama.common.utils.app_modes import INPUT_TYPES
    from wama.tool_api import TOOL_REGISTRY, _tool_signature, primary_arg_name, tool_arg_names
    accepted = tool_arg_names(f'add_to_{node_app(app_id)}')
    ports = _tool_ports(app_id)
    primary = primary_ports(app_id, ports)
    found = next((p['id'] for p in ports if p['id'] in primary and p['id'] in accepted), None)
    if found:
        return found
    sig = _tool_signature(TOOL_REGISTRY.get(f'add_to_{node_app(app_id)}'))
    wants_text = node_conf(app_id).get('primary_input') == 'prompt'
    same_nature = [n for n, p in (sig.parameters.items() if sig else ())
                   if p.kind is p.KEYWORD_ONLY and n != 'domain'
                   and ((INPUT_TYPES.get(n) or {}).get('kind') == 'text') == wants_text]
    return same_nature[0] if same_nature else primary_arg_name(f'add_to_{node_app(app_id)}')


def unwired_ports(app_id) -> list:
    """Les ports du nœud que l'outil de l'app ne LIT pas encore — le portage qui reste."""
    from wama.tool_api import tool_arg_names
    accepted = tool_arg_names(f'add_to_{node_app(app_id)}')
    primary = primary_ports(app_id)
    return sorted(p['id'] for p in _node_ports(app_id)
                  if p['id'] not in primary and port_argument_name(app_id, p['id'], accepted) is None)


#: Ports AFFICHÉS au nœud que l'outil de l'app ne lit pas encore — le portage qui reste, MESURÉ
#: sur le catalogue réel le 2026-09-30 (`ROUTE §10.6`, « on finit le port, jamais de colle côté
#: studio »). Ne peut que DESCENDRE : une app qui lit un port de plus retire sa ligne ; un port non
#: lu qui n'y figure pas fait échouer le geste nocturne `studio.node_ports_wired`.
#: ⚠ Ne jamais AJOUTER une ligne pour faire passer un port neuf : c'est l'outil qu'on complète.
#: VIDE depuis le 2026-11-26 : l'outil d'ajout de toute app est DÉRIVÉ de sa card
#: (`tool_api._card_creator`), qui prend chaque port sous son nom — les sept ports restants
#: (image de l'imager, audio de l'enhancer, avatar de l'avatarizer, consigne de l'anonymizer,
#: résultats du transcriber) sont soldés du même geste. La garde reste : un outil réécrit à la main
#: qui oublierait un port la ferait rougir.
UNWIRED_PORTS_BUDGET = {}


def unwired_ports_report(measure=None):
    """(ok, détail) — la liste MESURÉE des ports non lus confrontée au budget, dans les deux
    sens : un port non lu hors budget (ajout), une ligne de budget soldée mais pas retirée.

    Une JUMELLE se juge sur la ligne de sa SOURCE (`sandbox.declaring_app`) : son outil est celui
    de sa source re-ciblé (`tool_api._register_twin_creators`), elle hérite donc de ses ports non
    lus, et se solde avec elle. Le budget ne nommait que les apps réelles : depuis que les jumelles
    ont leur nœud (2026-10-29), le geste nocturne `studio.node_ports_wired` était rouge chaque
    nuit sur leurs ports hérités (mesuré du 2026-10-30 au 2026-11-25)."""
    from wama.common.sandbox import declaring_app
    measure = measure or unwired_ports
    # Par NŒUD (`node_keys` : un par domaine pour une app qui en a plusieurs, 2026-12-24) — le
    # budget, lui, se tient par app : un port non lu l'est pour l'outil de l'app.
    measured = {key: measure(key) for key in node_keys()}
    grown = {key: [p for p in ports
                   if p not in UNWIRED_PORTS_BUDGET.get(declaring_app(node_app(key)), [])]
             for key, ports in measured.items()}
    grown = {app: ports for app, ports in grown.items() if ports}
    unread = {}
    for key, ports in measured.items():
        unread.setdefault(node_app(key), set()).update(ports)
    solved = {app: [p for p in ports if p not in unread.get(app, ())]
              for app, ports in UNWIRED_PORTS_BUDGET.items()}
    solved = {app: ports for app, ports in solved.items() if ports}
    total = sum(len(p) for p in measured.values())
    if grown:
        return False, (f'port(s) du nœud NON LUS par l’outil, hors budget : {grown} — compléter '
                       f'`add_to_<app>` (argument du même nom que le port), jamais le budget')
    if solved:
        return False, f'port(s) désormais lus : retirer du budget (il ne peut que descendre) : {solved}'
    return True, f'{total} port(s) restant à porter, conformes au budget'


def port_arguments(app_id, inputs) -> dict:
    """Les liens reçus sur les ports NON principaux, en arguments nommés de l'outil.
    Lève `ValueError` si un lien arrive sur un port que l'app ne lit pas encore."""
    primary, unwired = primary_ports(app_id), set(unwired_ports(app_id))
    args = {}
    for port in _node_ports(app_id):
        pid = port['id']
        if pid in primary or not inputs.get(pid):
            continue
        if pid in unwired:
            raise ValueError(f"Nœud {app_id} : le port « {port.get('label') or pid} » est branché, "
                             f"mais l'app ne le lit pas encore (portage en cours) — débranchez-le.")
        args[port_argument_name(app_id, pid)] = inputs[pid]
    return args


def _canonical_inputs(app_id, inputs) -> dict:
    """Les entrées reçues d'un nœud, sous le nom ACTUEL de leur port : un lien sur l'ancien nom
    d'un port renommé (`port_fields.canonical_port`) arrive au port — le nom actuel prime.

    Et le TEXTE reçu sous `prompt` — le nom sous lequel le Studio porte le texte d'une entrée
    (`entries`, la card universelle ; un lien enregistré), celui que `graph_flow` lit déjà comme
    le texte du nœud — arrive au port texte PRINCIPAL du nœud quand celui-ci n'a pas de port de ce
    nom (`principal_text_port` : le contenu `work_text` de l'avatarizer, 2026-11-29). Une règle du
    Studio, pas un ancien nom par app : sans elle, le texte d'une card « audio + texte » branchée
    sur un nœud dont l'entrée principale n'est pas le texte était perdu."""
    from wama.common.app_registry import principal_text_port
    from wama.common.utils.detail_registry import DetailRegistry
    from wama.common.utils.port_fields import canonical_port
    model = (DetailRegistry.get(app_id) or {}).get('model')
    out = {}
    for port, value in (inputs or {}).items():
        name = canonical_port(model, port) if model is not None else port
        if name not in out or name == port:
            out[name] = value
    if 'prompt' in out and node_conf(app_id) is not None:
        ports = _node_ports(app_id)
        text = principal_text_port(ports)
        if text and text != 'prompt' and text not in out and 'prompt' not in {p['id'] for p in ports}:
            out[text] = out.pop('prompt')
    return out


def build_generic_runner(app_id):
    """Le runner du nœud `app_id` (`node_keys`) : l'outil est celui de son APP, et le nœud d'un
    domaine passe ce domaine à l'outil qui le prend (`domain`, D1 du 2026-12-14)."""
    conf = node_conf(app_id)
    tool_app, domain = node_app(app_id), node_domain(app_id)

    def _with_domain(tool, call_args):
        from wama.tool_api import tool_arg_names
        if domain and 'domain' in tool_arg_names(tool):
            call_args['domain'] = domain
        return call_args

    def create(user, inputs, params):
        # Passe par execute_tool : MÊME point d'exécution que l'assistant IA et l'API REST
        # (gating d'app, coercition par schéma, filtre de signature). Le studio n'ajoute que
        # ce qui relève du GRAPHE : d'où vient l'entrée principale, et les kwargs figés.
        from wama.tool_api import execute_tool
        tool = f'add_to_{tool_app}'
        # Un lien sur l'ANCIEN nom d'un port renommé (`port_fields` `aliases`, 2026-11-26) arrive
        # au port, le temps de la transition que l'app déclare.
        inputs = _canonical_inputs(app_id, inputs)
        # Les AUTRES ports branchés (voix de référence, fichier de travail, résultat existant…)
        # arrivent dans l'argument DU MÊME NOM de l'outil (2026-09-30). Avant, seule l'entrée
        # principale était transmise : un port branché était IGNORÉ en silence.
        extra = port_arguments(app_id, inputs)
        # Une app sans aucun port (`entry_form`, 2026-12-26) : son nœud n'a rien à relier, ses
        # réglages suffisent à créer l'élément. Des ports INCONNUS ne sont pas « aucun port ».
        from wama.common.app_registry import entry_form, node_ports
        declared = node_ports(app_id)
        form = entry_form(declared.get('inputs')) if declared is not None else {}
        settings_only = bool(form.get('settings_only'))
        if settings_only:
            primary = ''
        elif conf.get('primary_input') == 'prompt':
            # Sous `prompt` (le nom historique, celui des liens enregistrés), ou sous l'id du port
            # texte principal du nœud (`primary_ports` : `work_text` d'un contenu, 2026-11-26).
            linked_text = next((inputs[p] for p in sorted(primary_ports(app_id))
                                if isinstance(inputs.get(p), str) and inputs[p].strip()), '')
            primary = (inputs.get('prompt') or inputs.get('text') or linked_text
                       or (params or {}).get('prompt') or (params or {}).get('text')
                       or (params or {}).get('text_content') or '').strip()
            # « L'un OU l'autre » (ex. synthesizer : le texte OU un fichier de travail) : un
            # prompt vide n'est une erreur que si aucun autre port n'apporte l'entrée.
            if not primary and not extra:
                raise ValueError(f"Nœud {app_id} : aucun prompt (connectez un nœud Texte "
                                 f"ou renseignez le paramètre).")
        else:
            primary = next((inputs[k] for k in conf['input_kinds'] if inputs.get(k)), '')
            # « L'un OU l'autre », comme pour le prompt ci-dessus : un autre port branché peut
            # apporter l'entrée (avatarizer : l'audio OU le texte à dire — l'outil DÉRIVE son mode
            # des entrées, et dit lui-même ce qui manque).
            # Une entrée FACULTATIVE (`settings_suffice`, 2026-12-28) : ses réglages suffisent.
            if not primary and not extra and not form.get('settings_suffice'):
                raise ValueError(f"Nœud {app_id} : aucune entrée "
                                 f"({' / '.join(conf['input_kinds'])}).")
        # Params du nœud : on écarte ceux qui ont SERVI à construire l'entrée principale, et
        # les valeurs vides (un champ de formulaire non renseigné arrive à '' — il ne doit pas
        # écraser le défaut de la fonction). Le typage/bornage, lui, est fait par execute_tool.
        consumed = {'prompt', 'text', 'text_content'} if conf.get('primary_input') == 'prompt' else set()
        call_args = {k: v for k, v in (params or {}).items()
                     if k not in consumed and v not in (None, '')}
        # Un réglage du nœud qui REMPLIT un port (`param_ports`) y arrive quand aucun lien ne le
        # porte : l'avatar nommé de l'avatarizer, pris par l'outil sur son port image.
        for setting, port in (conf.get('param_ports') or {}).items():
            value = call_args.pop(setting, None)
            if value not in (None, '') and not extra.get(port):
                extra[port] = value

        # L'entrée principale est passée PAR NOM, celui de son port (`primary_argument`). Plus de
        # position à deviner, et l'appel devient un appel d'outil normal.
        # Sans entrée donnée à une app dont les réglages suffisent, il n'y a rien à nommer.
        bare = not primary and bool(form.get('settings_suffice'))
        kwarg = '' if bare else primary_argument(app_id)
        if not kwarg and not bare:
            raise ValueError(f"{app_id} : {tool} n'expose aucun paramètre d'entrée (contrat).")
        call_args.update(extra)
        if primary:
            call_args[kwarg] = primary

        res = execute_tool(tool, _with_domain(tool, call_args), user)
        if not isinstance(res, dict):
            raise ValueError(f"{app_id} : {tool} n'a pas renvoyé de dict (contrat).")
        if 'error' in res:
            raise ValueError(f"{app_id} : {_error_text(res)}")
        if 'item_id' not in res:
            raise ValueError(f"{app_id} : retour non conforme au contrat (clé item_id absente) "
                             f"— normaliser la triade dans wama/tool_api.py.")
        return res['item_id']

    def start(user, item_id):
        # Aucun créateur ne lance plus rien (2026-11-26, `auto_start` retiré) : le ▶ de la card.
        from wama.tool_api import execute_tool, primary_arg_name
        tool = f'start_{tool_app}'
        kwarg = primary_arg_name(tool)
        if not kwarg:
            raise ValueError(f"{app_id} : {tool} absent du registre central (contrat).")
        res = execute_tool(tool, _with_domain(tool, {kwarg: item_id}), user)
        if isinstance(res, dict) and res.get('error'):
            raise ValueError(f"{app_id} : {_error_text(res)}")

    def poll(user, item_id):
        from wama.common.utils.detail_registry import DetailRegistry
        entry = DetailRegistry.get(app_id)
        if not entry:
            raise ValueError(f"{app_id} : pas d'adapter detail (contrat) — porter l'app.")
        instance = entry['model'].objects.get(pk=item_id, user=user)
        d = entry['adapter'](instance) or {}
        # Textualité LUE DU RÉEL, plus déduite de la nature (piège n°1 du retrait de `text`,
        # 2026-08-30) : `output_type` est DÉRIVÉ des ports et vaut désormais 'document' pour
        # describer/reader/transcriber — l'ancien `== 'text'` aurait rendu leur sortie VIDE
        # dans tout pipeline, sans exception ni log. L'adapter detail dit ce qu'il a : un
        # `result_text` non vide EST la sortie texte ; sinon, le fichier.
        texte = d.get('result_text') or ''
        is_text = bool(texte)
        if is_text:
            result = texte
        else:
            # `result_file` est une URL (`FieldFile.url`) : elle est ENCODÉE. Sans `unquote`, un
            # nom accentué (`étudie` → `%C3%A9tudie`) arrivait au nœud suivant sous un chemin qui
            # n'existe pas — mesuré le 2026-09-25 sur synthesizer → transcriber : « Fichier
            # introuvable », alors que le fichier était bien produit.
            from urllib.parse import unquote
            result = unquote(d.get('result_file') or '')
            if result.startswith('/media/'):
                result = result[len('/media/'):]
        return {
            'status': d.get('status') or getattr(instance, 'status', ''),
            'progress': getattr(instance, 'progress', 0) or 0,
            'output': result,
            'is_text': is_text,
            'error': getattr(instance, 'error_message', '') or '',
        }

    return {
        'create': create,
        'start': start,
        'poll': poll,
        'output_type': conf.get('output_type', 'auto'),
        'generic': True,
    }
