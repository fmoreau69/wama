"""
Gabarit `models.py` (palier A5, route §10.3) — squelette du SPINE + champs dérivés des params.

Cadrage A0 : 9/10 apps partagent le spine `Item(ProcessingTimeMixin, ScopedVisibility)` +
`Batch(BatchMixin, ScopedVisibility)` + table de liaison, réglages en champs individuels
(le converter est le déviant double — options JSON + batch FK-direct — et n'est jamais
rendu : CREATE-ONLY). Le gabarit rend :
  - le spine (user, fichier d'entrée, ingest, création, task_id/status/progress/error_message,
    Meta, __str__, propriété filename) depuis `processing.model_spec` (MESURÉ par
    introspection à l'extraction ; DÉCLARÉ pour une app neuve) ;
  - les champs d'OPTION depuis la facette `params` — l'INVERSE de `derive_from_model`
    (`param_schema._django_field_to_param`) : select→CharField+choices, toggle→BooleanField,
    number/range→Integer/FloatField, textarea→TextField, sinon CharField ;
  - un TROU marqué pour les champs de RÉSULTAT et la logique (properties, méthodes) —
    marche B, comme les corps de `tasks_gen`.

Un models.py EXISTANT est de la glu réelle avec des MIGRATIONS appliquées : jamais comparé,
jamais régénéré (contrat CREATE-ONLY de `_project_tasks`). Le juge du rendu = compilation +
couverture de champs vs le modèle réel (pilote transcriber, spine conforme) ; le juge
complet = pilote B.
"""
from __future__ import annotations

from pathlib import Path

from wama.common.catalog.function_catalog import PORT_GROUPS

# Libellés canoniques du vocabulaire de statuts (contrat F5) — une app neuve part de là.
# ⚠ Ils ne s'écrivent plus ICI : ils VIENNENT du vocabulaire commun (`common/models.py`),
# sinon chaque app générée naît avec un vocabulaire à elle. Mesuré le 2026-09-17 (marche P2,
# `ROUTE §10.6 4.2`) : cette table portait QUATRE états et ignorait `AWAITING_RESOURCES` — une
# app neuve ne pouvait donc pas afficher l'état que pose le gouverneur de ressources — et
# libellait `FAILURE` « Erreur » quand les 13 files du monde Médias affichent « Échec ».
# Import PARESSEUX : ce module est volontairement léger (`pathlib` seul) et la génération
# ne doit pas dépendre du cycle de chargement des apps Django.


def _status_labels() -> dict:
    from wama.common.models import JOB_STATUS_CHOICES
    return dict(JOB_STATUS_CHOICES)


# Champs posés par le spine : une entrée params homonyme serait un doublon, jamais rendue.
_SPINE_FIELDS = {'user', 'created_at', 'task_id', 'status', 'progress', 'error_message'}


def models_file_path(app_id: str) -> Path:
    import wama
    return Path(wama.__file__).parent / app_id / 'models.py'


def _champ_option(entry: dict) -> str:
    """Ligne de champ Django pour une entrée de schéma — inverse de `_django_field_to_param`."""
    nom = entry['name']
    t = entry.get('type')
    d = entry.get('default')
    choices = entry.get('choices') or None
    if choices:
        paires = [(c[0], str(c[1])) if isinstance(c, (list, tuple)) and len(c) >= 2
                  else (c, str(c)) for c in choices]
        longueur = max(32, max((len(str(v)) for v, _ in paires), default=0))
        rendu = ', '.join(f'({v!r}, {l!r})' for v, l in paires)
        defaut = d if d is not None else paires[0][0]
        return (f"{nom} = models.CharField(max_length={longueur}, "
                f"choices=[{rendu}], default={defaut!r})")
    if t == 'toggle':
        return f"{nom} = models.BooleanField(default={bool(d)})"
    if t == 'intent':
        # Le curseur rapide/qualité (`auto_model.intent_param`) : un entier 0-100, VIDE = suivre
        # le réglage de l'utilisateur puis équilibré (`quality_intent_of`). Forme majoritaire
        # du parc (converter, enhancer, composer, imager). Sans ce cas, il devenait un CharField.
        return f"{nom} = models.IntegerField(null=True, blank=True)"
    # Les réglages de TIRAGE (`param_schema.EMPTY_IS_NONE_TYPES`, 2026-10-22) : VIDE = celui du
    # modèle (la graine : un tirage neuf). Sans ces cas, ils devenaient des CharField — la
    # température comprise depuis le 2026-10-21.
    if t in ('temperature', 'top_p'):
        return f"{nom} = models.FloatField(null=True, blank=True)"
    if t == 'seed':
        return f"{nom} = models.IntegerField(null=True, blank=True)"
    if t == 'model_range':                       # une plage laissée au modèle (2026-12-03)
        whole = not any(isinstance(entry.get(k), float) for k in ('min', 'max', 'step'))
        return f"{nom} = models.{'Integer' if whole else 'Float'}Field(null=True, blank=True)"
    if t in ('number', 'range'):
        bornes = (d, entry.get('min'), entry.get('max'), entry.get('step'))
        if any(isinstance(x, float) for x in bornes):
            return f"{nom} = models.FloatField(default={float(d or 0)})"
        return f"{nom} = models.IntegerField(default={int(d or 0)})"
    if t == 'textarea':
        return f"{nom} = models.TextField(blank=True, default={str(d or '')!r})"
    return f"{nom} = models.CharField(max_length=255, blank=True, default={str(d or '')!r})"


def _declares_step_outputs(app_id: str) -> bool:
    """L'app déclare-t-elle un pipeline dont un process a des SORTIES fichier (`pipeline_decl`) ?"""
    from wama.common.manifests.codegen.pipeline_decl import declared_pipeline, process_specs
    pipeline, _ = declared_pipeline(app_id)
    steps = process_specs(pipeline) if pipeline else []
    return any(s['outputs'] for s in steps)


def declared_result_fields(body: dict, input_field: str = '') -> list:
    """Champs de RÉSULTAT que le manifeste DÉCLARE déjà : `[(nom, 'text' | 'file')]`, dans
    l'ordre de déclaration, sans doublon ni champ d'entrée.

    Deux déclarations les nomment : `processing.backend_result` (`{field, kind}`) et le schéma
    de détail (`inspector.detail_spec.result_file` / `result_text`).
    ⚠ PAS l'aperçu (`inspector.preview.file_field`) : il désigne parfois une ENTRÉE — l'avatar
    déposé de l'avatarizer, l'image de référence de l'imager (mesuré par la contre-épreuve du
    2026-09-30). Il a son propre accesseur, `declared_preview_field`.

    ⚠ POURQUOI (mesuré le 2026-09-30 sur la 1ʳᵉ app créée de zéro, l'Editor) : le squelette
    laissait ces champs au « TROU DE GLU » alors que les trois déclarations étaient là — et
    `apps_gen`, lui, enregistrait l'aperçu sur `output_file` : l'app générée aurait cassé à la
    première card. *Une facette DÉCLARÉE et non projetée est un manque de GABARIT, pas un trou
    de glu* (leçon S2bis, `ROUTE §10.3`).
    """
    proc = body.get('processing') or {}
    insp = body.get('inspector') or {}
    spec = insp.get('detail_spec') or {}
    found = []

    def add(name, kind):
        # Un champ de résultat se GÉNÈRE quand la spec le NOMME (chaîne). Les formes calculées
        # (liste « premier non vide », constante, valeur selon la présence — `spec_value`) ne
        # désignent pas UN champ à créer : elles sont ignorées ici.
        if not isinstance(name, str):
            return
        if name and name != input_field and name not in (n for n, _ in found):
            found.append((name, kind))

    br = proc.get('backend_result') or {}
    if isinstance(br, dict) and br.get('field'):
        add(br['field'], 'text' if br.get('kind') == 'text' else 'file')
    add(spec.get('result_file'), 'file')
    add(spec.get('result_text'), 'text')
    return found


def declared_port_storage(body: dict, item: str = '') -> tuple:
    """`({port: colonne}, {ports de la table})` que l'app DÉCLARE pour son modèle d'élément `item`
    (défaut : `processing.item_model`, sinon `model_spec.item.name`) — `inspector.port_fields` et
    `inspector.port_table`, la déclaration que `apps_gen` rejoue dans `register_port_fields`. LA
    lecture du générateur de « où vit la valeur d'un port » : le gabarit des modèles (colonnes des
    ports), la vue d'ajout (ports secondaires, champ de la saisie) — chacun la relisait à sa façon
    (2026-12-01, revérification). Un port absent des deux vit dans sa colonne homonyme, s'il y en a
    une : c'est la règle du lecteur commun (`port_fields.port_field`)."""
    item = _declared_item(body, item)
    insp = body.get('inspector') or {}
    return (dict((insp.get('port_fields') or {}).get(item) or {}),
            set((insp.get('port_table') or {}).get(item) or []))


def declared_port_caches(body: dict, item: str = '') -> dict:
    """`{port de contenu: champ texte}` que l'app DÉCLARE pour son modèle d'élément
    (`inspector.port_caches`, 2026-12-01) — le cache des paroles du composer, à côté de sa
    description. La même lecture que `declared_port_storage`, pour la déclaration `caches=`."""
    return dict(((body.get('inspector') or {}).get('port_caches') or {}).get(_declared_item(body, item)) or {})


def kept_work_port(body: dict, item: str = '') -> str:
    """Le port de TRAVAIL dont la card garde TOUS les fichiers (`modes.domains[].keeps_files`) et que
    l'app range dans la table commune (2026-12-28, le Recorder), ou ''. L'élément n'a alors pas de colonne
    d'entrée : `input_file` se LIT (le premier fichier) et s'écrit par `port_fields.store_port_inputs`."""
    tabled = declared_port_storage(body, item)[1]
    kept = {port for domain in (body.get('modes') or {}).get('domains') or [] for port in domain.get('keeps_files') or ()}
    return next((p['id'] for p in ((body.get('ports') or {}).get('inputs') or [])
                 if p.get('group') == 'travail' and p.get('id') in tabled & kept), '')


def _declared_item(body: dict, item: str = '') -> str:
    """Le modèle d'élément que nomment les déclarations des ports : `item`, sinon
    `processing.item_model`, sinon `model_spec.item.name`."""
    proc = body.get('processing') or {}
    return item or proc.get('item_model') or ((proc.get('model_spec') or {}).get('item') or {}).get('name') or ''


def declared_preview_field(body: dict) -> str:
    """Le champ fichier que l'aperçu déclare (`inspector.preview.file_field`), ou ''.
    `apps_gen` l'enregistre tel quel : il doit donc EXISTER sur le modèle généré.

    ⚠ Un aperçu qui nomme un PORT (ou une liste de ports — l'avatar de l'avatarizer, 2026-11-25)
    ne désigne AUCUNE colonne : le port vit dans la table commune des entrées (`port_fields`), il
    ne redevient jamais un champ du modèle généré. Rend '' dans ce cas."""
    from wama.common.utils.app_modes import INPUT_TYPES
    value = ((body.get('inspector') or {}).get('preview') or {}).get('file_field') or ''
    return value if isinstance(value, str) and value not in INPUT_TYPES else ''


def _is_django_model(path: str) -> bool:
    """La base désignée par `path` (`module.Classe`) est-elle un modèle Django ? Une base
    illisible est tenue pour un mixin pur : `models.Model` sera ajouté, jamais oublié."""
    try:
        from django.db import models as _m
        from django.utils.module_loading import import_string
        return issubclass(import_string(path), _m.Model)
    except Exception:
        return False


def _render_from_data(app_id: str, data: dict, ingest: dict = None,
                      item_name: str = '', params_symbol: str = '', input_field: str = '',
                      ingests: dict = None, settings_only: bool = False,
                      optional_entry: bool = False, kept_port: str = '') -> str:
    """Rendu FIDÈLE depuis la facette `data` (marche S2) : chaque modèle avec ses champs tels
    que les migrations les sérialisent (`MigrationWriter.serialize` à l'extraction) — la
    fidélité de schéma est PAR CONSTRUCTION, verdict mesurable = makemigrations « No
    changes » sur la jumelle. La GLU (properties propres à l'app, méthodes) reste le trou déclaré
    des marches B — le SCHÉMA, lui, est complet, avec le nom du spine (`__str__`, `filename`) et
    les constantes littérales du module (2026-11-10).

    ⚠ `WAMA_INGEST` N'EST PLUS DANS CE TROU (2026-08-22, sur question posée en session a propos des
    « sous-chemins parallèles »). Il l'était par CONSTRUCTION : ce rendu part du sérialiseur
    de migrations, qui ne voit que des CHAMPS — or `WAMA_INGEST` est un attribut de classe
    sans champ correspondant, donc structurellement invisible ici. Le rendu frère (squelette
    A5, app créée de zéro) l'émettait, lui, depuis `processing.ingest` : **les deux chemins
    ne produisaient pas la même app**, et c'est exactement le piège soupçonné — le champ URL
    de la card vient d'un troisième endroit (les CAPACITÉS, côté gabarit), si bien qu'une app
    régénérée pouvait AFFICHER le champ sans rien derrière pour résoudre l'URL.
    Mesuré : les 10 apps déclarent `WAMA_INGEST` (enhancer deux fois) et toutes le perdaient.
    Le manifeste le porte (`processing.ingest`) — il n'y avait plus de raison de l'abandonner.
    Les `*_CHOICES`, eux, survivent : l'introspection les recopie inline dans `choices=`."""
    from ..builtin.app import _GEN_MARK
    mark = _GEN_MARK.format(app_id=app_id)
    imports = set()
    blocs = []
    # Un `default` CALLABLE logé dans le module même (`default=default_classes2blur`) : le
    # sérialiseur le rend `wama.<app>.models.<nom>` — le modèle généré s'importait lui-même
    # (import circulaire, `check` KO sur anonymizer_01, 2026-10-20) et la fonction n'existait
    # nulle part, alors que les migrations la désignent par ce chemin. Elle est réémise sous son
    # nom (`_own_default`).
    own_module = f'wama.{app_id}.models'
    own_defaults = []
    for m in data.get('models') or []:
        corps = []
        mgr = m.get('manager')
        if mgr:
            mod, cls = mgr.rsplit('.', 1)
            imports.add(f'from {mod} import {cls}')
            corps.append('    # Manager par défaut du modèle SOURCE (les vues en dépendent — visible_to()…).')
            corps.append(f'    objects = {cls}()')
            corps.append('')
        # Déclaration d'ingest sur le modèle d'ITEM (source_ingest.ensure_local_input la lit
        # en tête de tâche). Invisible au sérialiseur de champs : elle vient du manifeste.
        # Et celle du modèle d'un ÉLÉMENT de domaine (`ingests`, par nom de modèle).
        own_ingest = (ingest if ingest and item_name and m.get('name') == item_name
                      else (ingests or {}).get(m.get('name')))
        if own_ingest:
            corps.append('    # Ingest déclaratif commun (source_ingest.ensure_local_input).')
            corps.append(f'    WAMA_INGEST = {dict(own_ingest)!r}')
            corps.append('')
        for f in m.get('fields') or []:
            if f.get('_error'):
                corps.append(f"    # CHAMP INSÉRIALISABLE {f['name']} — trou documenté : {f['_error']}")
                continue
            path = f['class']
            if path.startswith('django.db.models'):
                cls_expr = 'models.' + path.rsplit('.', 1)[1]
            else:
                mod, cls = path.rsplit('.', 1)
                imports.add(f'from {mod} import {cls}')
                cls_expr = cls
            def expr(val):
                text = val['expr']
                name = text[len(own_module) + 1:] if text.startswith(own_module + '.') else ''
                if name.isidentifier():
                    if name not in own_defaults:
                        own_defaults.append(name)
                    return name
                return text

            morceaux = [expr(a) for a in f.get('args') or []]
            morceaux += [f"{k}={expr(v)}" for k, v in (f.get('kwargs') or {}).items()]
            for val in list(f.get('args') or []) + list((f.get('kwargs') or {}).values()):
                imports.update(i for i in (val.get('imports') or []) if i != f'import {own_module}')
            corps.append(f"    {f['name']} = {cls_expr}({', '.join(morceaux)})")
        # Les data-* du bouton ⚙ de la card : la brique COMMUNE `card_gear`, dérivés du schéma
        # comme dans les dix sources (schéma du domaine de l'élément, 2026-11-18). Une PROPRIÉTÉ :
        # aucun champ, aucune migration. Les réglages hors colonnes viennent du conteneur
        # `options` quand le modèle en a un. Sans elle, la card générée écrivait ses data-* à la
        # génération (critère `card_gear`) et son bouton ⚙ ne portait rien.
        if params_symbol and item_name and m.get('name') == item_name:
            corps += _gear_data_lines(params_symbol, any(
                f.get('name') == 'options' for f in m.get('fields') or []))
        # `__str__` et `filename` du SPINE, comme le chemin squelette (2026-11-10) : la glu de toutes
        # les apps lit `item.filename` (console, notifications, nom de card) — ce chemin ne
        # l'émettait pas, et une jumelle générée perdait un membre que sa source et une app neuve
        # portent. Une app dont `filename` est un CHAMP (le describer) le garde, sans propriété.
        if item_name and m.get('name') == item_name:
            corps += _spine_name_lines(
                item_name, (ingest or {}).get('target') or input_field or (
                    'input_file' if not settings_only else ''),
                (ingest or {}).get('name_field') or '',
                has_field=any(f.get('name') == 'filename' for f in m.get('fields') or []),
                columns=[f.get('name') for f in m.get('fields') or []], optional_entry=optional_entry,
                kept_port=kept_port)
        meta = m.get('meta') or {}
        if meta:
            corps.append('')
            corps.append('    class Meta:')
            if meta.get('ordering'):
                corps.append(f"        ordering = {meta['ordering']!r}")
            if meta.get('unique_together'):
                corps.append(f"        unique_together = {meta['unique_together']!r}")
        # Les BASES COMMUNES du modèle source (mixins du substrat, facette `data` depuis le
        # 2026-10-07) : leur comportement est partagé, pas de la glu. `models.Model` ferme la
        # liste quand aucune n'en dérive (un mixin pur : `BatchMixin`).
        bases = []
        for path in m.get('bases') or []:
            mod, cls = path.rsplit('.', 1)
            imports.add(f'from {mod} import {cls}')
            bases.append(cls)
        if not any(_is_django_model(p) for p in m.get('bases') or []):
            bases.append('models.Model')
        blocs.append(f"class {m['name']}({', '.join(bases)}):\n" + '\n'.join(corps or ['    pass']))

    tete = [
        '"""',
        f'{mark} — models.py GÉNÉRÉ depuis la facette `data` (marche S2, spine introspecté).',
        '',
        'SCHÉMA COMPLET par construction (sérialiseur des migrations à l\'extraction).',
        'La GLU reste le trou déclaré (marche B) : properties propres à l\'app, méthodes.',
        'CREATE-ONLY après le premier makemigrations (même contrat que le gabarit A5).',
        '"""',
        'from django.db import models',
        *sorted(i for i in imports if i != 'from django.db import models'),
        '', '',
    ]
    defaults = [_own_default(own_module, name, mark) for name in own_defaults]
    constants = _own_constants(own_module)
    return ('\n'.join(tete) + (constants + '\n\n\n' if constants else '')
            + '\n\n\n'.join(defaults + blocs) + '\n')


def _own_constants(module: str) -> str:
    """Les CONSTANTES de module de la source (`SCORE_TITLE_MAX = 200`), réémises : un nom en
    majuscules assigné au niveau du module, blocs de tête compris (relu dans son fichier par LA
    lecture du bac à sable, `sandbox.module_level_statements` : jamais un nom importé), sa
    valeur relue à la génération quand c'est un littéral — la règle d'`_own_default`. Un autre
    fichier du paquet les importe (2026-11-10, `reader_01` : la glu de partition lisait
    `SCORE_TITLE_MAX`), et le sérialiseur des champs les avait déjà remplacées par leur valeur.
    Une valeur non littérale n'est pas réémise : elle reste de la glu."""
    import ast
    import importlib
    import inspect
    from wama.common.manifests.codegen.params_gen import _literal
    from wama.common.sandbox import module_level_statements
    try:
        source = importlib.import_module(module)
        tree = ast.parse(inspect.getsource(source))
    except Exception:
        return ''
    lines, seen = [], set()
    for node in module_level_statements(tree.body):
        targets = node.targets if isinstance(node, ast.Assign) else []
        if len(targets) != 1 or not isinstance(targets[0], ast.Name):
            continue
        name = targets[0].id
        if not (name.isupper() and not name.startswith('_')) or name in seen:
            continue
        seen.add(name)
        try:
            value = _literal(getattr(source, name))
            ast.literal_eval(repr(value))
        except Exception:
            continue
        # La valeur qu'a le module CHARGÉ : posée deux fois (un `try` et son repli), une seule ligne.
        lines.append(f'{name} = {value!r}')
    return '\n'.join(lines)


def _own_default(module: str, name: str, mark: str) -> str:
    """La fonction de `default` d'un champ, réémise : elle rend la valeur que la SOURCE rend à la
    génération quand c'est un littéral (une liste de classes, un dict de réglages) — la règle de
    `params_gen._literal` ; sinon un TROU DE GLU marqué (une app née d'un manifeste n'a pas de
    source à lire)."""
    import ast
    import importlib
    from wama.common.manifests.codegen.params_gen import _literal
    try:
        value = _literal(getattr(importlib.import_module(module), name)())
        ast.literal_eval(repr(value))
    except Exception:
        return (f'def {name}():\n'
                f'    """TROU DE GLU {mark} — `default` de champ déclaré par la source, marche B."""\n'
                f"    raise NotImplementedError('{mark} default `{name}` non généré (marche B)')")
    return (f'def {name}():\n'
            f'    """`default` de champ : la valeur que la source rend (relue à la génération)."""\n'
            f'    return {value!r}')


def _gear_data_lines(params_symbol: str, has_options: bool) -> list:
    """La propriété `gear_data` de l'élément — les data-* du bouton ⚙ de la card par la brique
    COMMUNE `card_gear`, dérivés du schéma (`gear_data(self, PARAMS)`, comme les dix sources,
    2026-10-31). Une PROPRIÉTÉ : aucun champ, aucune migration. Les réglages hors colonnes
    viennent du conteneur `options` quand le modèle en a un. UNE émission pour les deux chemins
    de rendu (introspecté et squelette).

    Le schéma est celui du DOMAINE de l'élément (`app_modes.element_schema`, le principal pour une
    app sans domaine), comme la source de l'imager et de l'anonymizer (2026-11-18) : avec le
    principal pour tous, une card du second domaine d'`anonymizer_01` ne portait pas ses réglages.
    `params_symbol` reste exigé : il dit que l'app a un schéma."""
    values = ', values=dict(self.options or {})' if has_options else ''
    return ['', '    @property', '    def gear_data(self):',
            '        """data-* du bouton ⚙ — brique commune `card_gear`, dérivés du schéma du domaine."""',
            '        from wama.common.utils.app_modes import element_schema',
            '        from wama.common.utils.card_gear import gear_data',
            f'        return gear_data(self, element_schema(self){values})']


def _spine_name_lines(item_name: str, input_field: str, name_field: str,
                      has_field: bool = False, columns=(), optional_entry: bool = False,
                      kept_port: str = '') -> list:
    """`__str__` et la propriété `filename` de l'élément — le nom affiché : le champ de nom de
    l'ingest s'il est rempli, sinon celui du fichier d'entrée. UNE émission pour les deux chemins
    de rendu (introspecté et squelette, 2026-11-10). `has_field` : le modèle porte un CHAMP
    `filename`, la propriété ne s'émet pas. Sans champ d'entrée (`input_field` vide : une app à
    RÉGLAGES seuls, 2026-12-26), l'élément porte le nom que ses réglages lui donnent (parmi `columns`,
    un champ de `batch_views.LABEL_FIELDS`), sinon son numéro. `optional_entry` (2026-12-28) : un
    fichier d'entrée FACULTATIF — le nom réglé, sinon celui du fichier, sinon le numéro. `kept_port`
    (même jour) : la card garde plusieurs fichiers dans la table commune (`kept_work_port`)."""
    lines = ['',
             '    def __str__(self):',
             f'        return f"{item_name} {{self.id}} ({{self.filename}})"']
    if kept_port:
        from wama.common.utils.batch_views import LABEL_FIELDS
        own = next((f'self.{n} or ' for n in LABEL_FIELDS if n in columns), '')
        lines += ['', '    @property', f'    def {input_field}(self):',
                  f'        """Le premier fichier de `{kept_port}` : la card les garde TOUS, dans la table commune."""',
                  '        from wama.common.utils.port_fields import port_files',
                  f"        return next(iter(port_files(self, '{kept_port}')), None)"]
        if not has_field:
            lines += ['', '    @property', '    def filename(self):',
                      '        from wama.common.utils.port_fields import files_label',
                      f"        return {own}files_label(self, '{kept_port}')"]
        return lines
    if has_field:
        return lines
    lines += ['', '    @property', '    def filename(self):', '        import os']
    if name_field:
        lines += [f'        if self.{name_field}:', f'            return self.{name_field}']
    if not input_field or optional_entry:
        from wama.common.utils.batch_views import LABEL_FIELDS
        own = next((n for n in LABEL_FIELDS if n in columns), '')
        numbered = f"{f'self.{own} or ' if own else ''}f'{{self._meta.verbose_name}} {{self.pk}}'"
        if input_field:
            lines += [f'        if self.{input_field}{f" and not self.{own}" if own else ""}:',
                      f'            return os.path.basename(self.{input_field}.name)']
        else:
            lines.remove('        import os')
        lines.append(f'        return {numbered}')
        return lines
    lines.append(f"        return os.path.basename(self.{input_field}.name) "
                 f"if self.{input_field} else ''")
    return lines


def _optional_entry(body: dict) -> bool:
    """L'app déclare-t-elle une entrée FACULTATIVE (`views_gen.card_entry` : un port, des réglages qui suffisent) ?"""
    from .views_gen import card_entry
    form = card_entry(body)
    return form['settings_suffice'] and not form['settings_only']


def _settings_only(body: dict) -> bool:
    """L'app déclare-t-elle un élément décrit par ses seuls réglages (`views_gen.card_entry`) ?"""
    from .views_gen import card_entry
    return card_entry(body)['settings_only']


def render_models(manifest: dict) -> tuple:
    """(source, raison) — models.py. Depuis la facette `data` (spine INTROSPECTÉ, fidèle au
    schéma) quand elle est là — repli sur le squelette A5 (spine conventionnel + params)
    pour une app SANS existant (création de zéro). Jamais de fichier partiel."""
    from ..builtin.app import _GEN_MARK, _params_facet
    app_id = manifest.get('key')
    body = manifest.get('body') or {}
    data = body.get('data') or {}
    proc = body.get('processing') or {}
    # Le `derive` de l'ingest suit le `tasks.py` GÉNÉRÉ quand il vivait dans un module de tâches
    # que celui-ci remplace (`workers`) : sinon la déclaration pointe un module retiré.
    from .tasks_gen import generated_task_path
    ingest = dict(proc.get('ingest') or {})
    if ingest.get('derive'):
        ingest['derive'] = generated_task_path(manifest, ingest['derive'])
    if data.get('models'):
        # Le chemin INTROSPECTÉ reçoit désormais l'ingest et le nom du modèle d'item : sans
        # eux il rendait une app au schéma parfait mais SANS sa déclaration d'ingest, quand
        # le chemin frère (squelette) la posait — deux rendus, deux comportements.
        # L'ingest de CHAQUE élément : celui de l'app sur son modèle d'item, celui d'un domaine à
        # routes propres sur le sien (`processing.elements[].ingest`, 2026-11-19 — l'audio de
        # l'enhancer perdait le sien, que ce docstring disait déjà « déclaré deux fois »).
        ingests = {}
        for _entry in (proc.get('elements') or {}).values():
            if isinstance(_entry, dict) and _entry.get('item_model') and _entry.get('ingest'):
                _own = dict(_entry['ingest'])
                if _own.get('derive'):
                    _own['derive'] = generated_task_path(manifest, _own['derive'])
                ingests[_entry['item_model']] = _own
        return _render_from_data(
            app_id, data,
            ingest=ingest, ingests=ingests,
            item_name=((proc.get('model_spec') or {}).get('item') or {}).get('name') or '',
            input_field=((proc.get('model_spec') or {}).get('item') or {}).get('input_field') or '',
            settings_only=_settings_only(body), optional_entry=_optional_entry(body),
            kept_port=kept_work_port(body),
            params_symbol=(((body.get('params') or {}).get('schemas') or {}) and
                           ((body.get('params') or {}).get('primary') or 'PARAMS_JSON')) or '',
        ), None
    spec = proc.get('model_spec') or {}
    item = spec.get('item') or {}
    if not item.get('name'):
        return None, 'processing.model_spec.item absent (DetailRegistry non renseigné ?)'

    facet = _params_facet(manifest)
    schemas = (facet or {}).get('schemas') or {}
    entrees = {e.get('name'): e for e in (schemas.get((facet or {}).get('primary')) or [])
               if isinstance(e, dict)}
    options = [n for n in (item.get('params_fields') or []) if n not in _SPINE_FIELDS]
    manquants = [n for n in options if n not in entrees]
    if manquants:
        return None, f"params_fields sans entrée de schéma : {', '.join(manquants)}"

    mark = _GEN_MARK.format(app_id=app_id)
    # Une app qui DÉCLARE n'avoir aucun port d'entrée n'a pas de fichier d'entrée (2026-12-26).
    input_field = (item.get('input_field') or ingest.get('target')
                   or ('' if _settings_only(body) else 'input_file'))
    name_field = ingest.get('name_field')
    source_field = ingest.get('source')
    taken = set(_SPINE_FIELDS) | set(options) | {input_field, name_field, source_field}
    results = [(n, k) for n, k in declared_result_fields(body, input_field) if n not in taken]
    # Le TEXTE de l'entrée que déclare la spec de détail (`detail_spec.source_text`, 2026-12-01) :
    # le CACHE d'un contenu saisi (`work_text` — le texte à traduire du Translator). Un contenu n'est
    # pas un réglage (décision du 2026-11-26 : sa copie en base n'est jamais éditée directement) ; le
    # squelette, qui ne posait de colonne texte que pour un réglage, ne la rendait plus. Un PORT
    # de l'app nommé là n'est pas une colonne (`port_fields.element_value`) ; le Translator garde
    # son cache sous `prompt`, qui n'est plus un de ses ports.
    _port_ids = {p.get('id') for p in ((body.get('ports') or {}).get('inputs') or [])}
    cache = ((body.get('inspector') or {}).get('detail_spec') or {}).get('source_text')
    cache = (cache if isinstance(cache, str) and cache not in _port_ids
             and cache not in taken | {n for n, _ in results} else '')
    # Les ports dont l'app DÉCLARE la colonne ou la place dans la table commune des entrées.
    port_columns, port_tabled = declared_port_storage(body, item['name'])
    # Le fichier que l'aperçu désigne, s'il n'est ni l'entrée ni un résultat : une ENTRÉE de plus
    # (avatar, image de référence) — rangé côté entrées, jamais présumé résultat.
    preview_field = declared_preview_field(body)
    if preview_field and preview_field not in taken | {n for n, _ in results}:
        results.append((preview_field, 'input_file'))
    status_labels = _status_labels()
    statuses = proc.get('statuses') or list(status_labels)
    ordering = item.get('ordering') or ['-created_at']
    nom_item = item['name']
    # Les fichiers des VERSIONS (`kept_outputs`) viennent de leur mixin, jamais d'une colonne écrite ici —
    # pour TOUTE app depuis le 2026-12-03 : garder une version est un geste commun.
    bases = 'KeptOutputsMixin, ProcessingTimeMixin, ScopedVisibility'

    l = [
        '"""',
        f"{mark} — models.py GÉNÉRÉ par write_back_app (facette processing, gabarit A5).",
        '',
        'SQUELETTE : spine conventionnel (cadrage A0) + champs d\'option dérivés de la facette',
        'params (inverse de derive_from_model). Les champs de RÉSULTAT et la logique métier',
        '(properties, méthodes) sont le TROU de la marche B. Après le premier makemigrations,',
        'ce fichier devient de la GLU RÉELLE : write_back ne le touchera plus jamais',
        '(CREATE-ONLY) — le faire évoluer À LA MAIN, migrations comprises.',
        '"""',
        'from django.contrib.auth.models import User',
        'from django.db import models',
        '',
        'from wama.common.models import (BatchMixin, KeptOutputsMixin, ProcessingTimeMixin,',
        '                                QueueOrderMixin, ScopedManager, ScopedVisibility)',
        ('from wama.common.utils.media_paths import upload_to_user_input, upload_to_user_output'
         if any(k == 'file' for _n, k in results) or _declares_step_outputs(app_id)
         else 'from wama.common.utils.media_paths import upload_to_user_input'),
        '',
        '',
        f'class {nom_item}({bases}):',
        '    # Partage F7 : lectures via visible_to()/visible_or_404, mutations par user.',
        '    objects = ScopedManager()',
        '',
    ]
    if ingest:
        l += ['    # Ingest déclaratif commun (source_ingest.ensure_local_input).',
              f'    WAMA_INGEST = {dict(ingest)!r}',
              '']
    rn = item.get('user_related_name') or f'{app_id}_items'
    l += [f"    user = models.ForeignKey(User, on_delete=models.CASCADE, "
          f"related_name='{rn}')"]
    if input_field and not kept_work_port(body):
        l += [f"    {input_field} = models.FileField(upload_to=upload_to_user_input('{app_id}'), "
              f"max_length=500, blank=True, null=True)"]
    if name_field:
        l += [f"    {name_field} = models.CharField(max_length=255, blank=True, default='')"]
    if source_field:
        l += [f"    {source_field} = models.CharField(max_length=2000, blank=True, default='')"]
    l += ['    created_at = models.DateTimeField(auto_now_add=True)', '']
    if options:
        l += ["    # Options (facette params — l'inverse de derive_from_model)"]
        l += [f'    {_champ_option(entrees[n])}' for n in options]
        l += ['']
    if cache:
        l += ["    # Texte de l'entrée (detail_spec.source_text) — le CACHE de son contenu saisi",
              f"    {cache} = models.TextField(blank=True, default='')",
              '']
    l += ['    # État de traitement (spine F5)',
          "    task_id = models.CharField(max_length=255, blank=True, default='')",
          '    STATUS_CHOICES = [']
    l += [f"        ('{s}', '{status_labels.get(s, s.title())}')," for s in statuses]
    # Longueur DÉRIVÉE des états : la valeur figée à 16 datait d'avant `AWAITING_RESOURCES`
    # (18 caractères) — la 1ʳᵉ app créée de zéro (Editor, 2026-09-30) est tombée dessus au
    # `makemigrations` (fields.E009) ; relire les `choices` ne l'aurait jamais montré.
    status_len = max(20, max((len(s) for s in statuses), default=0))
    l += ["    ]",
          f"    status = models.CharField(max_length={status_len}, choices=STATUS_CHOICES, "
          "default='PENDING')",
          '    progress = models.IntegerField(default=0)',
          "    error_message = models.TextField(blank=True, default='')",
          '']
    if results:
        # Champs de RÉSULTAT DÉCLARÉS au manifeste (`declared_result_fields`) : projetés ici,
        # ils ne sont plus un trou. Les autres (non déclarés) restent la marche B.
        l += ['    # Résultat (déclaré au manifeste : backend_result / detail_spec / preview)']
        for nom, kind in results:
            if kind == 'text':
                l.append(f"    {nom} = models.TextField(blank=True, default='')")
            elif kind == 'input_file':
                l.append(f"    {nom} = models.FileField(upload_to=upload_to_user_input("
                         f"'{app_id}'), max_length=500, blank=True, null=True)")
            else:
                l.append(f"    {nom} = models.FileField(upload_to=upload_to_user_output("
                         f"'{app_id}'), max_length=500, blank=True, null=True)")
        l += ['']
    # App à PROCESS déclarés (2026-10-05, patron composer — décision n°11, ROUTE §10.6) : le
    # pipeline se lit par la CLÉ (`pipeline_decl`). Deux familles de colonnes en DÉRIVENT :
    #  • les SORTIES déclarées des process (`ProcessSpec.outputs` : `planned_score` au composer) —
    #    des FICHIERS de la card : retrait, rétention, révisions et l'empreinte « entrée remplacée »
    #    ne savent suivre qu'un fichier ;
    #  • les PORTS d'entrée fichier de l'app autres que l'entrée principale, nommés comme LUI
    #    (`reference_score` au composer : la card, l'outil et le nœud du studio disent le même
    #    nom — « un port = l'argument du même nom »). Réservé aux apps à pipeline : sur les dix
    #    apps réelles, un port n'est PAS une colonne du même nom (mesuré le 2026-10-05) ; la
    #    règle vaut pour les ports NOUVEAUX, pas en rattrapage.
    from wama.common.manifests.codegen.pipeline_decl import declared_pipeline, process_specs
    _pipeline, _ = declared_pipeline(app_id)
    _steps = process_specs(_pipeline) if _pipeline else []
    if _steps:
        have = taken | {n for n, _k in results} | ({cache} if cache else set())
        step_outputs = [o for s in _steps for o in s['outputs'] if o not in have]
        # Le champ d'un port : celui que l'app déclare, sinon son homonyme ; aucun pour un port de
        # la table. Jusqu'au 2026-12-01 l'homonyme seul : le Translator, qui range son texte de
        # travail dans `source_document`, recevait en plus une colonne `work_file` — le même
        # fichier pouvait se ranger deux fois (`INPUT_MODEL_MATCHING §6.13`).
        ports = [port_columns.get(p['id']) or p['id']
                 for p in ((body.get('ports') or {}).get('inputs') or [])
                 if p.get('group') in PORT_GROUPS and p.get('id')
                 and p['id'] not in port_tabled]
        ports = [n for n in ports if n not in have and n not in step_outputs]
        if step_outputs or ports:
            l += ['    # Pipeline de la card (function_specs.PIPELINE) — sorties des process, ports.']
        for nom in dict.fromkeys(step_outputs):
            l.append(f"    {nom} = models.FileField(upload_to=upload_to_user_output("
                     f"'{app_id}'), max_length=500, blank=True, null=True)")
        for nom in dict.fromkeys(ports):
            l.append(f"    {nom} = models.FileField(upload_to=upload_to_user_input("
                     f"'{app_id}'), max_length=500, blank=True, null=True)")
        if step_outputs or ports:
            l += ['']
    l += [f'    # TROU DE GLU {mark} — autres champs de RÉSULTAT (non déclarés au manifeste)',
          '    # et logique métier : marche B, puis migration dédiée. Le spine ne bouge pas.',
          '',
          '    class Meta:',
          f'        ordering = {list(ordering)!r}']
    if item.get('verbose_name'):                 # le nom de l'élément à l'écran, s'il est déclaré
        l += [f"        verbose_name = {item['verbose_name']!r}"]
    l += _spine_name_lines(nom_item, input_field, name_field, columns=options,
                           optional_entry=_optional_entry(body), kept_port=kept_work_port(body))
    # Le ⚙ de la card, comme le chemin introspecté (2026-11-06) : une app NÉE d'un manifeste
    # passe par ce squelette, et sa card n'avait aucun data-* de réglage (`card_gear` rouge sur
    # writer_01 et translator_01) — deux rendus, deux comportements.
    if (facet or {}).get('primary') and entrees:
        l += _gear_data_lines(facet['primary'], 'options' in options)

    batch = spec.get('batch') or {}
    if batch.get('name') and batch.get('link_name'):
        rn_b = batch.get('user_related_name') or f'batch_{app_id}s'
        vn = batch.get('verbose_name') or f'Batch {app_id}'
        vnp = batch.get('verbose_name_plural') or f'Batchs {app_id}'
        item_field = batch.get('link_item_field') or 'item'
        # L'ordre MANUEL de la file se porte sur le lot (`QueueOrderMixin.queue_index`, que la
        # fabrique `queue_manipulation` écrit) — les dix sources le portent ; le squelette ne
        # l'émettait pas (2026-11-06) : le glisser-déposer d'une app NÉE d'un manifeste écrivait
        # une colonne absente. Mêmes bases, même ordre que les sources.
        l += ['',
              '',
              f"class {batch['name']}(BatchMixin, QueueOrderMixin, ScopedVisibility):",
              f'    """Groupe d\'items créé depuis un fichier batch (unité de partage F7)."""',
              '    objects = ScopedManager()',
              '',
              f"    user = models.ForeignKey(User, on_delete=models.CASCADE, "
              f"related_name='{rn_b}')",
              '    created_at = models.DateTimeField(auto_now_add=True)',
              f"    batch_file = models.FileField(upload_to=upload_to_user_input('{app_id}'), "
              f"max_length=500, blank=True, null=True)",
              '    total = models.IntegerField(default=0)',
              '',
              '    class Meta:',
              f'        verbose_name = {vn!r}',
              f'        verbose_name_plural = {vnp!r}',
              "        ordering = ['-created_at']",
              '',
              '    def __str__(self):',
              '        return f"Batch #{self.id} — {self.user.username} ({self.total} items)"',
              '',
              '',
              f"class {batch['link_name']}(models.Model):",
              f'    """Lien {batch["name"]} ⟷ {nom_item}."""',
              f"    {batch.get('link_batch_field') or 'batch'} = "
              f"models.ForeignKey({batch['name']}, on_delete=models.CASCADE, "
              f"related_name='{batch.get('link_batch_related') or 'items'}')",
              f"    {item_field} = models.OneToOneField(",
              f"        {nom_item}, on_delete=models.CASCADE,",
              f"        related_name='{batch.get('link_item_related') or 'batch_item'}', "
              f"null=True, blank=True,",
              '    )',
              '    row_index = models.IntegerField(default=0)',
              '',
              '    class Meta:',
              "        ordering = ['row_index']"]
    l.append('')
    return '\n'.join(l), None
