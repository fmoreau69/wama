"""
Gabarit `templates/<app>/index.html` (marche A — v1, marche S2).

Convention MESURÉE (témoin converter, 2026-08-18) : la page d'index est déjà largement
pilotée par les briques COMMUNES — extends du base d'app, `_global_progress`,
`_new_item_card` (paramétrée : accept dérivé d'identity.input_extensions), la FILE commune
(`_queue`, depuis le 2026-10-20 : barre, conteneur, entrées de lot, état vide). Le gabarit rend
CE squelette-là ; les parties d'app
restent des TROUS DE GLU marqués et VISIBLES (détecteur Playwright) :
  • volet droit réglages (contenu app) — hôte WamaParams minimal seulement ;
  • modales spécifiques, bloc javascript d'app ;
  • les PREVIEWS de la card (miniature/lecteur du média) — l'écart visuel résiduel EST la mesure.

⚠ Ce qui a QUITTÉ cette liste le 2026-08-29, et pourquoi c'est la leçon du fichier :
les ACTIONS de card et l'INSPECTEUR y étaient rangés comme trous de glu assumés. Ils ne
l'étaient pas. La barre d'actions est faite de CONTRATS COMMUNS à écouteur délégué
(`queue-actions.js`) et d'un partial commun (`_cycle_button.html`) ; l'inspecteur
s'initialise DEPUIS UN SCHÉMA (`WamaInspector.initFromSchema`) et clone les actions de la
card. Le manifeste déclarait déjà tout le nécessaire (facette `inspector`). C'est la
DEUXIÈME fois que ce gabarit range en « trou de glu » une facette qu'il lui suffisait de
lire — la première était `accepts_url` (2026-08-19), et les deux fois le constat est venu
d'une comparaison à l'œil entre la jumelle et sa source, jamais d'un contrôle automatique.
Les SECTIONS × CHIPS ont suivi le même jour (3ᵉ occurrence) : leur raison écrite disait
« décoration propre à la vue d'app » alors que `card_chips` est une brique COMMUNE nourrie
du schéma de params, lui aussi au manifeste. *Le classement « trou de glu » n'est jamais une
observation : c'est une hypothèse, et rien ici ne la réfute jamais.*
*Un trou déclaré assumé cesse d'être cherché : c'est le plus coûteux des classements.*
Avant d'écrire « TROU DE GLU », vérifier que l'information n'est pas DÉJÀ au manifeste.

Le HTML généré vise l'app SOURCE (`converter`) ; la substitution (app_sandbox) applique
ensuite les renommages de jumelle. Le nom de bloc `<app>_content` suit le base d'app
copié (non renommé par la copie : pas un littéral quoté) — le gabarit l'émet à
L'IDENTIQUE pour rester substituable.
"""
from __future__ import annotations

from wama.common.manifests.codegen.urls_gen import resolve_route


def render_index(manifest: dict, element: tuple = None) -> tuple:
    """(source, raison) — templates/<app>/index.html conventionnel, jamais partiel.

    `element` — `(surface, préfixe)` de l'élément d'un domaine à routes propres
    (`views_gen.element_bodies`, `ROUTE §11 #42` reste ii, 2026-11-16) : on rend alors, sur SON corps,
    les pièces de son volet de page (réglages, card d'entrée, barre, file, câblage) et sa card —
    ses routes sous son préfixe, son aperçu sous sa surface, son contexte `element_pages.<préfixe>`
    —, que la page de l'app range dans le volet de SON domaine, comme l'enhancer réel."""
    from ..builtin.app import _GEN_MARK
    app = manifest.get('key')
    body = manifest.get('body') or {}
    surface, prefix = element or (app, '')
    rp = f'{prefix}_' if prefix else ''       # le préfixe des NOMS de routes de l'élément
    card_template = f'{app}/_generic_{prefix}_card.html' if prefix else f'{app}/_generic_card.html'
    own_domain = next((str(d.get('id')) for d in ((body.get('modes') or {}).get('domains') or [])
                       if isinstance(d, dict) and d.get('id')), '') if prefix else ''
    from wama.common.manifests.codegen.views_gen import element_bodies
    elements = [] if prefix else element_bodies(body, app)[1:]
    ident = body.get('identity') or {}
    label = ident.get('verbose_name') or (manifest.get('name') or app)
    # `file_accept` — RÉTRÉCI aux catégories du PORT TRAVAIL (moitié TRAVAIL de §S2bis.6 (b),
    # débloquée le 2026-08-30 par le retrait de l'homonyme `text` : les .txt/.md/.csv du
    # describer sont désormais des `document`, donc plus de contre-exemple). L'union PLATE
    # d'`input_extensions` faisait proposer `.docx` au slot « image de travail » dès la 2ᵉ app
    # portée. On garde : les extensions dont la nature ∈ types du port travail, PLUS les
    # formats de FICHIER DE LOT si l'app a le batch (le même input les reçoit — détection
    # structurelle). Sans port travail (app prompt-primaire) : lot seul, sinon l'union.
    # La règle « déclaré ∩ natures du port » est la brique commune `accept_for_types` depuis le
    # 2026-09-29 — la card v4 (`input_slots`) la lit aussi : une règle, deux consommateurs.
    exts = [str(e) for e in (ident.get('input_extensions') or [])]
    work = next((p for p in ((body.get('ports') or {}).get('inputs') or [])
                 if p.get('group') == 'travail'), None)
    if work and exts:
        from wama.common.app_registry import accept_for_types
        retenues = accept_for_types(exts, work.get('types')).split(',')
        retenues = [e for e in retenues if e != '*/*']
        if (body.get('capabilities') or {}).get('has_batch'):
            from wama.common.utils.batch_parsers import SUPPORTED_BATCH_EXTENSIONS
            retenues += ['.' + b for b in SUPPORTED_BATCH_EXTENSIONS
                         if '.' + b not in retenues]
        exts = retenues or exts
    # Une app SANS ENTRÉE (`card_entry` : `settings_only`, 2026-12-26) ne prend que son fichier de lot.
    from wama.common.manifests.codegen.views_gen import card_entry
    settings_only = card_entry(body)['settings_only']
    if settings_only:
        from wama.common.utils.batch_parsers import SUPPORTED_BATCH_EXTENSIONS
        exts = ['.' + b for b in SUPPORTED_BATCH_EXTENSIONS]
    accept = ','.join(exts) or '*/*'
    mark = _GEN_MARK.format(app_id=app)
    # ── UNE FILE, OU UNE PAR DOMAINE (`ROUTE §11 #42` ⑦ b, 2026-11-15) ──────────────────────────
    # Les pièces de la page (card d'entrée, barre, file, hôte de réglages, câblage JS) s'écrivent
    # UNE fois, avec des jetons là où un domaine a son nom à dire : `_scoped` les pose pour la page
    # à une file (les ids historiques, `<app>Queue`…) ou pour chaque domaine que la page partage
    # (`views_gen.page_domains` — la vue lit la même réponse). La forme est celle des pages réelles
    # à plusieurs domaines : un volet `data-domain` par domaine, son hôte `data-domain-settings`,
    # ses ids, sa barre de lot (`idBase`), ses ouvreurs de ⚙ déclarés pour lui.
    from wama.common.manifests.codegen.views_gen import page_domains
    doms = page_domains(body)
    (PID, V_PARAMS, V_DEFAULTS, V_MATCH, OPENER, BATCH_VAR, BATCH_BASE, IMPORT_VAR, CARD_SCOPE,
     PROGRESS_SCOPE, QUEUE_SCOPE, CARD_DOMAIN) = (f'\x00{n}\x00' for n in (
        'pid', 'params', 'defaults', 'match', 'opener', 'batch_var', 'batch_base', 'import_var',
        'card_scope', 'progress_scope', 'queue_scope', 'card_domain'))

    def _scoped(text, dom=None, home=None):
        """Le texte d'UN domaine — ou, sans domaine, celui de la page à une file. `home` : le
        domaine de l'élément de l'app quand la page a aussi des éléments de domaine (ses ids et son
        contexte restent ceux de la page à une file, ses pièces disent leur domaine)."""
        if prefix:
            return _element_scoped(text)
        pid = app if dom is None else f'{app}_{dom}'
        # Le premier domaine garde la barre de lot et l'instance d'import par défaut ; les suivants
        # ont les leurs (règle des pages réelles : deux cards d'entrée = deux jeux d'ids).
        own = dom is not None and dom != doms[0]['id']
        if home:
            table = {PID: app, V_PARAMS: 'params_json', V_DEFAULTS: 'panel_defaults',
                     V_MATCH: 'input_match', OPENER: f", {{ domain: '{home}' }}",
                     BATCH_VAR: 'window._batchImport', BATCH_BASE: '', IMPORT_VAR: 'window._import',
                     CARD_SCOPE: f" card_domain='{home}' card_id='{app}NewItem'",
                     PROGRESS_SCOPE: f" domain='{home}' queue_id='{app}Queue'",
                     QUEUE_SCOPE: f" domain='{home}' queue_id='{app}Queue' batches=batches_list",
                     CARD_DOMAIN: f"'{home}'"}
            for token, value in table.items():
                text = text.replace(token, value)
            return text
        table = {
            PID: pid,
            V_PARAMS: 'params_json' if dom is None else f'domain_pages.{dom}.params_json',
            V_DEFAULTS: 'panel_defaults' if dom is None else f'domain_pages.{dom}.panel_defaults',
            V_MATCH: 'input_match' if dom is None else f'domain_pages.{dom}.input_match',
            OPENER: '' if dom is None else f", {{ domain: '{dom}' }}",
            BATCH_VAR: f'window._batchImport_{dom}' if own else 'window._batchImport',
            BATCH_BASE: f"\n        idBase:          '{pid}Batch'," if own else '',
            IMPORT_VAR: f'window._import_{dom}' if own else 'window._import',
            CARD_SCOPE: ('' if dom is None else f" card_domain='{dom}' card_id='{pid}NewItem'"
                         + (f" batch_bid='{pid}Batch'" if own else '')),
            PROGRESS_SCOPE: '' if dom is None else f" domain='{dom}' queue_id='{pid}Queue'",
            QUEUE_SCOPE: (f" queue_id='{pid}Queue' batches=batches_list" if dom is None else
                          f" domain='{dom}' queue_id='{pid}Queue' batches=domain_batches.{dom}"
                          f" collapse_prefix='{pid}BatchItems'"),
            CARD_DOMAIN: "''" if dom is None else f"'{dom}'",
        }
        for token, value in table.items():
            text = text.replace(token, value)
        return text

    def _element_scoped(text):
        """Le texte du volet de l'élément d'un domaine à routes propres : ses ids et son contexte
        (`element_pages.<préfixe>`, posé par la vue de page de l'app)."""
        pid, ctx = f'{app}_{own_domain}', f'element_pages.{prefix}'
        table = {
            PID: pid, V_PARAMS: f'{ctx}.params_json', V_DEFAULTS: f'{ctx}.panel_defaults',
            V_MATCH: f'{ctx}.input_match', OPENER: f", {{ domain: '{own_domain}' }}",
            BATCH_VAR: f'window._batchImport_{own_domain}',
            BATCH_BASE: f"\n        idBase:          '{pid}Batch',",
            IMPORT_VAR: f'window._import_{own_domain}',
            CARD_SCOPE: f" card_domain='{own_domain}' card_id='{pid}NewItem' batch_bid='{pid}Batch'",
            PROGRESS_SCOPE: f" domain='{own_domain}' queue_id='{pid}Queue'",
            QUEUE_SCOPE: (f" domain='{own_domain}' queue_id='{pid}Queue' batches={ctx}.batches_list"
                          f" collapse_prefix='{pid}BatchItems'"),
            CARD_DOMAIN: f"'{own_domain}'",
        }
        for token, value in table.items():
            text = text.replace(token, value)
        return text
    # FORME D'ENTRÉE — la MÊME lecture que la vue d'ajout (`views_gen.card_entry`, obligation des
    # ports). La card la rend elle-même (`input_slots`) : le gabarit n'émet que les ids et le câblage.
    _item = (((body.get('processing') or {}).get('model_spec') or {}).get('item') or {}).get('name')
    _cols = {f['name'] for m in ((body.get('data') or {}).get('models') or [])
             if m.get('name') == _item for f in m.get('fields') or []} or None
    entry = card_entry(body, _cols)
    adds, prompt_field = entry['adds'], entry['prompt_field']

    # Import par URL — DÉRIVÉ des capacités du manifeste (2026-08-19). La jumelle converter_01
    # n'offrait pas le champ URL alors que l'app source l'a : ce n'était PAS un trou de glu
    # assumé mais un manque du gabarit — l'information était DANS le manifeste
    # (`capabilities.accepts_url` / `has_url_import`) et n'était pas lue. Constat fait à l'œil en
    # comparant la jumelle à sa source.
    # Inspecteur contextuel + bouton de cycle — MÊME LEÇON que l'URL ci-dessus, reprise le
    # 2026-08-29 sur un second constat fait à l'œil : « les cards du bac à sable ne sont pas
    # cliquables, n'affichent rien, pas d'action — alors que le converter d'origine fonctionne ».
    # Ce n'était PAS un trou de glu assumé. La facette `inspector` est DÉCLARÉE au manifeste
    # (`detail_registered`, `preview_registered`, `detail_spec`, `preview`) et n'était pas lue,
    # exactement comme `accepts_url` ne l'était pas. ⚠ La première fois, la cause a été traitée
    # au cas par cas ; la voici une seconde fois, sur une autre facette. *Une facette déclarée
    # au manifeste et non projetée n'est pas un trou de glu — c'est un manque de gabarit, et le
    # marquer « TROU DE GLU » le rend invisible en le déclarant normal.*
    #
    # Rien de ce qui suit n'est propre à l'app : `initFromSchema` prend des sélecteurs
    # conventionnels, et `renderItemActions` CLONE la barre d'actions de la card
    # (`cloneActions`) au lieu de la redéclarer.
    # Noms de routes LUS au manifeste, jamais supposés (leçon du 2026-08-29, jumelle de celle
    # de `views_gen`) : 8 apps nomment l'arrêt `stop`, le converter le nomme `cancel`, et
    # l'édition d'un élément est `update`. Un nom deviné ici produit un POST 404 muet.
    proc = body.get('processing') or {}
    noms_routes = set(proc.get('endpoints') or []) | {
        str(e.get('name') or '') for e in (proc.get('extra_routes') or [])}
    route_stop = resolve_route('stop', noms_routes)
    # composer nomme la création de lot `import_batch` (alias de `urls_gen.ROUTE_ALIASES`) : le
    # nom se LIT, sinon `{% url %}` lève NoReverseMatch et l'index généré tombe (22/09).
    route_batch_create = resolve_route('batch_create', noms_routes) or 'batch_create'
    route_upload = resolve_route('upload', noms_routes) or 'upload'
    route_consolidate = resolve_route('consolidate', noms_routes) or 'consolidate'
    route_batch_preview = resolve_route('batch_preview', noms_routes) or 'batch_preview'
    route_batch_template = resolve_route('batch_template', noms_routes) or 'batch_template'
    # Item-edit route: an alias counts only if its declared pattern takes `<int:pk>`
    # (`urls_gen.ITEM_ROUTES`, 2026-09-24) — without it no ⚙ opener is emitted.
    motifs_routes = {str(e.get('name') or ''): str(e.get('pattern') or '')
                     for e in (proc.get('extra_routes') or [])}
    route_update = resolve_route('update', noms_routes, motifs_routes)
    champs_params = list(((proc.get('model_spec') or {}).get('item') or {})
                         .get('params_fields') or [])

    # Schéma primaire de l'app (le reste du gabarit en dérive : champs de card, chips…).
    # ⚠ AUCUN resolver d'options n'est plus émis (convergence P1, 2026-09-01) : le MOTEUR
    # (`WamaParams.render`) interroge seul le registre commun des sources de page et porte la
    # garde « clé qui ne résout nulle part ». Émettre un resolver ici recréerait dans chaque
    # app générée le chemin parallèle qu'on vient de retirer au converter (il l'avait TROIS
    # fois). Une app ne passe un resolver que pour une source qui lui est PROPRE.
    schemas = (body.get('params') or {}).get('schemas') or {}
    schema_primaire = schemas.get((body.get('params') or {}).get('primary') or '') or []

    insp = body.get('inspector') or {}
    insp_js = ''
    if insp.get('detail_registered') or insp.get('preview_registered'):
        stop_js = (f'''
            stop:  function (id) {{ return post(urlFor(U.stop, id)); }},'''
                   if route_stop else '''
            // TROU : aucune route d'arrêt déclarée au manifeste — ⏹ non câblé (plutôt qu'un POST 404 muet).''')
        insp_js = f'''
    // Bouton de cycle ▶/⏹/↻ : contrat commun (`_cycle_button.html` rend le bouton, `wire`
    // câble le clic, `autoSync` suit `data-status`). La brique est complète depuis le
    // 2026-08-13 et n'est pas en cause : elle DÉLÈGUE l'appel HTTP à l'app, par construction
    // (chaque app a ses routes). Ce qui manquait était ici, du côté appelant, et deux fois.
    var q = document.getElementById('{PID}Queue');
    if (q && window.WamaCycleButton) {{
        WamaCycleButton.wire(q, {{
            start: function (id) {{ return post(urlFor(U.start, id)); }},{stop_js}
        }});
        WamaCycleButton.autoSync({{ container: q, cardSelector: '.wama-card[data-id]' }});
    }}

    // Hôte PARAMÈTRES du volet : rendu au CHARGEMENT du MÊME schéma que la modale (context
    // 'panel' — seuls les params déclarant ce contexte y figurent), montré à la SÉLECTION.
    // Sans ce rendu, l'apply d'initFromSchema n'a AUCUN champ à remplir : c'était la section
    // PARAMÈTRES vide du volet (constat Fabien 31/08, hôte jamais rendu).
    var ph = document.getElementById('{PID}PanelParams');
    var PANEL_DEFAULTS = {{{{ {V_DEFAULTS}|default:'{{}}'|script_json }}}};
    if (ph && window.WamaParams) {{
        WamaParams.render(ph, {{{{ {V_PARAMS}|script_json }}}}, {{ context: 'panel', values: PANEL_DEFAULTS }});
    }}
    // Hors sélection : l'hôte montre les DÉFAUTS des prochains dépôts (mêmes valeurs que la
    // cascade serveur du dépôt) ; la sélection y applique la card, la désélection ré-applique
    // les défauts — un hôte, trois moments (paramètres de FILE, constat Fabien 31/08).
    function showPanelParams(on) {{ if (ph && !on && window.WamaParams) WamaParams.apply(ph, PANEL_DEFAULTS); }}

    // APPARIEMENT entrée ↔ modèle (2026-11-06) : sur ce que le serveur a lu (`input_match.card_match`,
    // la lecture de la modale d'entrée du Studio), par la brique qui câble ce que la modale câble
    // aussi (`WamaInputMatch.fromCardMatch`, 2026-11-09) — le select de modèle du schéma, rendu
    // ci-dessus au volet, et les seuls ports qu'il JUGE. Une entrée fournie grise les modèles qui
    // ne la prennent pas ; la ligne d'état de la card dit pourquoi. Rien à apparier : rien n'est câblé.
    var MATCH = {{{{ {V_MATCH}|default:'{{}}'|script_json }}}};
    var matchCard = document.getElementById('{PID}DropZone');
    matchCard = matchCard && matchCard.closest('.wama-new-item-card');
    if (window.WamaInputMatch && WamaInputMatch.fromCardMatch) {{
        WamaInputMatch.fromCardMatch(matchCard, ph, MATCH, {{ statusId: '{PID}MatchStatus' }});
    }}

    // Inspecteur contextuel — DÉRIVÉ de la facette `inspector` du manifeste.
    if (q && window.WamaInspector && WamaInspector.initFromSchema) {{
        WamaInspector.initFromSchema({{
            queueContainer: q,
            cardSelector:  '.wama-card[data-id]',
            batchSelector: '.batch-group',
            schema: {{{{ {V_PARAMS}|script_json }}}},
            panelContainer: ph,
            hideOnInspect: ['{PID}PanelDefaults'],
            itemLabel:  function (id) {{ return "l'élément #" + id; }},
            renderItemActions: function (host, card) {{
                showPanelParams(true);
                WamaInspector.cloneActions(host, card.querySelector('.btn-group-actions'),
                    '<i class="fas fa-clone text-info"></i> Actions — élément #' + card.dataset.id);
            }},
            renderBatchActions: function (host, batchId) {{
                showPanelParams(false);   // lot : réglages via la modale de LOT, pas l'hôte item
                WamaInspector.cloneActions(
                    host,
                    q.querySelector('.batch-group[data-batch-id="' + batchId + '"] .btn-group-actions'),
                    '<i class="fas fa-layer-group text-info"></i> Actions — batch #' + batchId);
            }},
            onDeselect: function () {{ showPanelParams(false); }},
        }});
    }}
'''

    # ⚙ des cards — DERNIER bouton inerte de la jumelle, et son trou n'était pas au gabarit de
    # card : `queue-actions.js` tient le clic depuis toujours et attendait qu'une app DÉCLARE
    # son ouvreur, ce qu'on ne pouvait pas faire tant que `views_gen` bouchait l'édition en 501.
    # Les deux se débloquent ensemble (même commit) — un bouton mort se referme des DEUX côtés
    # ou pas du tout. Rien d'app ici : le cycle complet (rendre → lire → POST → toast) est
    # `WamaParams.settingsModal` ; seules les VALEURS courantes et l'URL viennent du manifeste.
    # Sources d'options DYNAMIQUES (`options_source`) — le schéma déclare une CLÉ (`formats`,
    # `backends`, `voices`, `avatar_gallery`) et le gabarit doit savoir la résoudre. DEUX familles
    # de sources existent, toutes deux au COMMUN, aucune propre à une app :
    #   • endpoints ASYNC — registre `OPTION_SOURCES` de `wama-params.js` (`voices` →
    #     `/common/api/voices/`) : `_bindOptionSources` peuple le select après rendu ;
    #   • données de PAGE, résolution SYNCHRONE — registre `PAGE_OPTION_SOURCES`, interrogé par
    #     `WamaParams.resolvePageOptions(param, valeurs)`. C'est là que vit `formats`, adossé à
    #     `window.WAMA_OUTPUT_FORMATS` (= `CONVERTER_OUTPUT_FORMATS`, posé sur toutes les pages).
    #
    # ⚠⚠ CE COMMENTAIRE DISAIT LE CONTRAIRE, ET C'EST LA LEÇON. Il rangeait `options_source` en
    # « trou STRUCTUREL du formalisme » au motif que « RIEN, ni dans `Param` ni au manifeste, ne
    # dit d'où viennent ses options », et le resolver généré affichait donc « ⚠ options
    # « formats » non déclarées » — un select sans aucun format de sortie, donc une jumelle où
    # rien n'était lançable. La donnée existait pourtant sur CHAQUE page, exposée par un
    # processeur de contexte global. *Un trou annoncé sans avoir cherché l'accesseur est une
    # hypothèse déguisée en mesure* — troisième fois cette semaine dans ce même fichier, après
    # `accepts_url` et la facette `inspector`. Le réflexe qui manque n'est pas la prudence, c'est
    # le grep.
    #
    # Ce qui reste vrai : une clé qui n'est dans AUCUN des deux registres ne résout nulle part.
    # Le resolver le DIT alors (option nommée + `console.warn`) plutôt que de rendre un select
    # vide — *un select vide ne dit pas s'il l'est par absence d'options ou par défaut de
    # câblage ; une option qui se nomme le dit.* Y répondre, c'est ajouter la source au registre
    # commun (comme `formats` ici), jamais écrire un resolver dans l'app ou dans ce gabarit.
    # (schéma primaire : calculé plus haut. Les options dynamiques sont résolues par le
    # MOTEUR depuis le registre commun — le gabarit n'en émet aucune fonction.)
    # Les valeurs courantes d'un élément : les data-* du bouton ⚙, émis par la brique `card_gear`
    # (`elem.gear_data`, propriété du modèle — 2026-10-31), en graphie DU CONTRAT
    # (`data-<champ-à-tirets>` → `dataset.<camelCase>`) que lisent le lecteur commun
    # (`WamaInspector.gearValues`), le cardSettings du volet et `sharedGearValues` (modale de lot).
    # Le générateur les écrivait lui-même sur la racine de la card, d'une liste FIGÉE à la
    # génération ; l'idiome privé `data-param-<champ>` (avant le 02/09) ne doit pas revenir.

    params_js = ''
    if route_update and champs_params:
        params_js = f'''
    if (window.WamaQueueActions && window.WamaParams) {{
        WamaQueueActions.onSettings(function (id, btn) {{
            var card = btn.closest('.wama-card[data-id]');
            // Valeurs courantes lues sur la CARD par le lecteur COMMUN (`gearValues` : le bouton ⚙
            // porte les data-* de la brique `card_gear`) — la lecture des dix apps (2026-10-31).
            // Les NOMS sont ceux du schéma SERVI par la page, jamais une liste figée à la génération.
            var v = (card && window.WamaInspector && WamaInspector.gearValues)
                ? WamaInspector.gearValues(card, ({{{{ {V_PARAMS}|script_json }}}}).map(function (p) {{ return p.name; }}))
                : {{}};
            WamaParams.settingsModal({{
                id: id,
                title: 'Paramètres — élément #' + id,
                titleIcon: 'fa-gear',
                schema: {{{{ {V_PARAMS}|script_json }}}},
                values: v,
                saveUrl: urlFor(U.update, id),
                csrf: CSRF,
                // Le pied COMMUN (« Enregistrer » / « Enregistrer et démarrer »), comme les dix apps.
                footerTplId: '{app}SettingsFooterTpl',
                onSaved: function (sid, restart) {{
                    if (restart && U.start) {{ post(urlFor(U.start, id)); }} else {{ location.reload(); }}
                }},
            }});
        }}{OPENER});
    }}
'''

    # ⚙ de la card MÈRE de lot — la brique commune tient le clic (`queue-actions.js`) et
    # attend un OUVREUR déclaré par l'app (`onBatchSettings`) ; sans émission, le clic
    # n'aboutissait qu'à un `console.warn` — « la modale du batch ne s'affiche pas »
    # (constat Fabien 31/08). Même orchestration commune que l'élément, contexte 'batch'
    # (seuls les params déclarant ce contexte se rendent — préréglage, format).
    # Valeurs à l'ouverture = les PARTAGÉES des filles (2026-09-02, constat Fabien : la
    # modale s'ouvrait toujours sur « — inchangé — », comme si les réglages sauvés étaient
    # perdus — or un lot ne stocke rien, il APPLIQUE à ses éléments : le pré-remplissage
    # juste est la sémantique de la carte MÈRE — valeur si partagée par toutes les filles,
    # lue du MÊME lecteur de gear que la modale d'item, `WamaInspector.sharedGearValues`).
    # « inchangé » ne reste affiché que là où les filles DIVERGENT réellement.
    # `formats` s'y résout par l'UNION des familles (le registre commun, sans media_type)
    # — un lot n'expose pas sa nature ici.
    route_batch_update = resolve_route('batch_update', noms_routes)
    route_batch_start = resolve_route('batch_start', noms_routes)
    a_params_batch = any('batch' in (p.get('contexts') or [])
                         for p in schema_primaire if isinstance(p, dict))
    batch_js = ''
    if route_batch_update and a_params_batch:
        batch_js = f'''
    if (window.WamaQueueActions && window.WamaParams) {{
        WamaQueueActions.onBatchSettings(function (bid) {{
            WamaParams.batchSettingsModal({{
                batchId: bid,
                schema: {{{{ {V_PARAMS}|script_json }}}},
                saveUrl: urlFor(U.batch_update, bid),
                startUrl: U.batch_start ? urlFor(U.batch_start, bid) : '',
                csrf: CSRF,
                footerTplId: '{app}BatchSettingsFooterTpl',
            }});
        }}{OPENER});
    }}
'''

    # ── Polling des cards RUNNING — brique commune `WamaApp.Poller` (audit 31/08 : la
    # jumelle n'avait AUCUNE boucle, une card RUNNING n'avançait jamais sans recharger la
    # page). Au changement d'état, la card se remplace par son partial serveur (`card_html`,
    # source unique du markup — même geste que les apps réelles) ; les hydrateurs communs
    # (preview, autoSync du bouton de cycle) observent les nœuds ajoutés. Gaté par les DEUX
    # routes : pas de boucle sur un 404 muet. ⚠ Limite partagée avec le parc : le partial
    # rendu seul perd `in_batch` (le décalage de fille) jusqu'au prochain rechargement.
    route_progress = resolve_route('progress', noms_routes)
    route_card_html = resolve_route('card_html', noms_routes)
    poll_js = ''
    if route_progress and route_card_html:
        poll_js = f'''
    var qp = document.getElementById('{PID}Queue');
    if (qp && window.WamaApp && WamaApp.Poller) {{
        var _cardUrl = "{{% url '{app}:{rp}{route_card_html}' 0 %}}";
        var _poller = new WamaApp.Poller({{
            urlTemplate: "{{% url '{app}:{rp}{route_progress}' 0 %}}",
            interval: 1500,
            onData: function (id, data) {{
                var card = qp.querySelector('.wama-card[data-id="' + id + '"]');
                if (!card) {{ _poller.stop(id); return; }}
                // EN VOL = l'ensemble du serveur, attente de VRAM comprise (2026-12-03 : le suivi
                // s'arrêtait là, et la card restait « en attente de ressources » jusqu'au F5).
                var open = WamaApp.isOpenStatus(data.status);
                if (open && data.status === WamaApp.elementStatus(card)) {{
                    var fill = card.querySelector('.wama-progress-fill');
                    if (fill) fill.style.width = (data.progress || 0) + '%';
                    return;
                }}
                if (!open) _poller.stop(id);
                WamaApp.fetchCard(_cardUrl, id).then(function (fresh) {{
                    if (fresh) card.replaceWith(fresh);
                }});
            }},
        }});
        var _pollRunning = function () {{
            qp.querySelectorAll('.wama-card[data-id]').forEach(function (c) {{
                if (WamaApp.isCardOpen(c)) _poller.start(c.dataset.id);
            }});
        }};
        _pollRunning();
        setInterval(_pollRunning, 5000);   // un démarrage lancé ailleurs (volet, lot) entre en boucle
    }}
'''

    # Routes d'ÉLÉMENT — par `{% url %}` avec pk 0, JAMAIS par un chemin écrit à la main.
    # ⚠⚠ Défaut mesuré le 2026-08-29 dans ma propre génération de la veille : j'avais écrit
    # `"/" + app + "/" + id + "/start/"`. La substitution du bac à sable renomme les LITTÉRAUX
    # de gabarit (`{% url 'converter:…' %}` → `converter_01:…`) mais PAS une chaîne de chemin
    # construite en JS : la jumelle POSTait donc sur l'app SOURCE. Une jumelle qui agit sur son
    # original ne mesure plus rien — elle contamine ce qu'elle devait servir de témoin.
    # *Un chemin écrit à la main échappe à toute machinerie de renommage ; `{% url %}` non.*
    routes_dispo = [(nom, cle) for nom, cle in
                    (('start', 'start'), ('stop', route_stop), ('update', route_update),
                     ('batch_update', route_batch_update), ('batch_start', route_batch_start))
                    if cle and cle in noms_routes]
    routes_js = ''
    if routes_dispo:
        lignes = '\n'.join(f"""        {nom + ':':8} "{{% url '{app}:{rp}{cle}' 0 %}}","""
                           for nom, cle in routes_dispo)
        routes_js = f'''
    var U = {{
{lignes}
    }};
    function urlFor(t, id) {{ return t.replace('/0/', '/' + id + '/'); }}
    // ⚠ `csrfFetch(url, csrfToken, opts)` — TROIS arguments. Appelé à deux (2026-08-29), le
    // `{{method:'POST'}}` était reçu comme JETON et les options restaient vides : requête GET,
    // 405 face à `@require_POST`, et un bouton qui « ne fait rien » sans rien dire.
    // *Une signature de brique se LIT ; deviner un argument coûte un bouton mort.*
    function post(u) {{
        return WamaApp.csrfFetch(u, CSRF, {{ method: 'POST' }})
            .then(function () {{ location.reload(); }});
    }}
'''

    # Actions GLOBALES de la file (▶ Démarrer tout / ⬇ Télécharger tout / 🗑 Tout effacer).
    # 4ᵉ occurrence du motif du fichier, et la plus discrète : la barre était bien émise
    # (`_queue_toolbar.html`), avec ses trois ids — mais le contrat du partial dit « handlers JS
    # de l'app », et un gabarit ne peut pas écrire de handler. Les trois boutons étaient donc
    # rendus, visibles, cliquables et INERTES. Le bouton ⬇ était même désactivé PAR
    # CONSTRUCTION : sans `download_url`, le partial rend un `<button disabled>`.
    # ⚠ Ici la facette n'était ni absente ni mal lue — les routes `start_all` / `clear_all` /
    # `download_all` sont dans `ROUTE_TABLE`, générées par `views_gen`, présentes dans le urls
    # généré. *Trois routes existantes, trois boutons rendus, et rien entre les deux* : le
    # câblage était le seul maillon, et il n'appartenait à personne. Il appartient désormais au
    # COMMUN (`queue-actions.js`, 3ᵉ étage : élément → lot → file) ; le gabarit n'a plus qu'à
    # passer les URLs — même contrat que `data-batch-<action>-url` pour les lots.
    # ⚠ Depuis le 2026-10-20 ce câblage n'est plus émis ICI : la FILE commune
    # (`common/_queue.html`) lit les trois routes globales sous leurs orthographes admises, l'URL
    # du ZIP de chaque lot et les actions communes de la card mère — une route absente n'émet
    # rien, ce que faisait `lot_bits` (2026-08-30 : `converter_01.batch_actions`, card mère aux
    # boutons inertes). Le générateur écrit la même ligne que les dix apps.

    # La card d'import URL : la CARD la dérive de la déclaration depuis le 2026-11-23
    # (`WAMA_INGEST` du modèle du domaine, à la nature du port — `source_ingest.port_takes_url`,
    # `WAMA_APP_CONVENTIONS §URL`) et câble elle-même son bouton (`wama-input-slots.js`). Le
    # générateur ne décide plus rien : il nomme seulement les ids, comme les pages réelles. Avant,
    # il l'émettait sur la capacité `accepts_url` de l'APP — d'où une URL offerte sur le port de
    # texte de `synthesizer_01`, dont le modèle télécharge une VOIX (refusée à la ligne de lot).
    # Pas d'`url_submit_id` : la card qui CRÉE pose et câble son bouton ; une card qui JOINT n'en a
    # pas (le champ se lit à l'ajout) — un id passé y rendrait un bouton que rien n'écoute.
    caps = body.get('capabilities') or {}
    url_bits = (f" url_input_id='{PID}Url'"
                " url_placeholder='https://… (page web, média distant)'")
    url_js = ''

    # Slot de RÉFÉRENCE — DÉRIVÉ des ports `group='reference'` du manifeste (§S2bis.6 (b),
    # 2026-08-30). La card commune sait typer par slot depuis toujours (`reference_accept`,
    # `_new_item_card.html`) ; ce qui manquait était la DÉCLARATION : `inputs[]` ne se posait
    # que sur un MODE, or 6 apps sur 10 n'ont pas de switch. Un domaine sans switch les porte
    # désormais (app_modes), le port `reference` en dérive (studio_node_ports), et ce gabarit
    # lit LE PORT — jamais un littéral par app.
    ref_bits = ref_js = ''
    refs = [p for p in ((body.get('ports') or {}).get('inputs') or [])
            if p.get('group') == 'reference']
    if refs:
        # Les ids `reference_*` de la card désignent la PREMIÈRE référence ; la card v4 rend les
        # suivantes sous des ids dérivés de leur port (2026-10-01). ~~La card commune n'offre
        # qu'UN slot de référence~~ — vrai jusqu'au 2026-10-01, corrigé le 2026-10-05.
        ref = refs[0]
        # Même brique que le port travail : un port de référence `document` n'est plus perdu.
        from wama.common.app_registry import accept_for_types
        ref_accept = accept_for_types(ident.get('input_extensions'), ref.get('types'))
        ref_bits = (f" show_reference=True reference_zone_id='{PID}RefSlot'"
                    f" reference_input_id='{PID}RefInput' reference_chip_id='{PID}RefChip'"
                    f" reference_accept='{ref_accept}'"
                    f" reference_label='{ref.get('label') or 'Référence'}'")
        # Avec le bouton « Ajouter » (formes attache et mixte), les références secondaires sont
        # câblées (`addToQueue`, plus bas) : la card v4 les rend. Sans lui, le dépôt crée l'élément
        # et rien ne les joint : trou nommé.
        surplus = '' if adds else ''.join(
            f"\n    // TROU DE GLU {mark} — port de référence supplémentaire NON rendu : `{p.get('id')}`."
            for p in refs[1:])
        ref_js = f'''
    // TROU DE GLU {mark} — slot de référence RENDU (port `{ref.get('id')}`), câblage d'ATTACHE
    // non généré : joindre le fichier du slot au dépôt qui CRÉE l'élément (forme d'entrée sans
    // bouton « Ajouter », `card_entry`) est un geste d'app que la marche B remplit. Le slot est visible et nommé
    // plutôt qu'absent — l'écart avec l'app en place EST la mesure.{surplus}
''' if not adds else surplus.lstrip('\n') + ('\n' if surplus else '')

    # AJOUT À LA FILE — formes ATTACHE et MIXTE (`views_gen.card_entry`, la vue et le gabarit lisent
    # la MÊME forme). La card porte un bouton « Ajouter à la file » et, si ses ports la portent, la
    # consigne — la card les rend d'elle-même (`input_slots`), le gabarit n'émet que leurs ids. Le
    # geste est la brique commune `WamaApp.addToQueue` (wama-app-base.js) — celui que quatre apps
    # écrivaient à la main. Le dépôt joint (attache) ou crée (mixte) : `WamaImport({attach: 'card'})`
    # lit la card, plus bas.
    attach_bits = attach_js = ''
    if adds:
        p_param = next((f for s in ((body.get('params') or {}).get('schemas') or {}).values()
                        for f in s or [] if f.get('name') == prompt_field), {})
        # Sans réglage de ce nom (un CONTENU saisi n'en est pas un — le texte à traduire du
        # Translator, 2026-12-01), la description que le manifeste déclare pour le port saisi.
        p_port = next((p for p in (body.get('ports') or {}).get('inputs') or []
                       if p.get('id') and p.get('id') == entry.get('text_port')), {})
        placeholder = (p_param.get('help') or p_port.get('description')
                       or 'Décrivez ce que vous voulez obtenir…').replace("'", '’')
        # Le résultat INSTANTANÉ de la saisie poste les réglages du volet (`data-instant-params`,
        # `wama-instant.js`) : sans l'hôte nommé, la frappe ne voyait que les réglages enregistrés.
        instant_bits = (f" instant_params_id='{PID}PanelParams'"
                        if (body.get('capabilities') or {}).get('instant_preview') else '')
        # Sans port de saisie (aucune entrée, ou une seule entrée fichier facultative), rien ne s'écrit.
        typed = bool(entry['text_port'])
        typed_bits = ('' if not typed else f" prompt_input_id='{PID}Prompt'"
                      f" prompt_placeholder='{placeholder}' prompt_rows=3")
        typed_js = ('' if not typed else
                    f"\n        prompt:       {{ inputId: '{PID}Prompt', field: '{prompt_field or 'prompt'}' }},")
        attach_bits = (f"{typed_bits}{instant_bits}"
                       f" primary_btn_id='{PID}AddBtn' primary_btn_label='Ajouter à la file d’attente'"
                       " primary_btn_icon='fa-plus'")
        # L'URL d'un port n'est postée que si l'élément a de quoi la garder (`source_url`,
        # téléchargée au lancement) ; sinon la brique REFUSE une URL remplie, motif à l'appui.
        # Les ports sont ceux de la CARD (`ports: 'card'`, brique `addToQueue`, 2026-10-05) : un
        # onglet par port de la card v4, références secondaires comprises (ids dérivés de leur
        # port), chacun posté sous le nom de son PORT — `views_gen` les reçoit sous ce nom. Le
        # relevé vivait ici ET dans le composer ; il est dans la brique.
        url_field = (f",\n        portOptions:  {{ '{PID}RefInput': {{ urlField: 'source_url' }} }}"
                     if refs and 'source_url' in (_cols or ()) else '')
        ports_js = "'card'" + url_field
        # ⚠ Jamais de balise de gabarit CITÉE dans un commentaire JS ci-dessous : Django la lit
        # quand même (2026-11-06 : un `url` nu cité ici faisait tomber toute jumelle « attache »
        # au smoke, garde `tests_codegen_templates.GeneratedTemplatesCompileTest`).
        attach_js = f'''
    // AJOUT À LA FILE — brique commune : consigne + réglages du volet + fichier joint ou
    // désigné ; rien n'est lancé — on ajoute, on règle, puis ▶.
    WamaApp.addToQueue({{
        url:          "{{% url '{app}:{rp}{route_upload}' %}}",
        csrfToken:    CSRF,
        button:       '{PID}AddBtn',{typed_js}
        paramsHostId: '{PID}PanelParams',
        ports:        {ports_js},
        // Plusieurs fichiers = un lot. Forme `as` : une app sans cette route reste rendue, ses cards
        // restent unitaires (une balise url sans `as` lèverait NoReverseMatch et l'index tomberait).
        consolidateUrl: "{{% url '{app}:{rp}{route_consolidate}' as {app}_{rp}consolidate_url %}}{{{{ {app}_{rp}consolidate_url }}}}",
    }});
'''

    # Voie d'IMPORT — la brique `WamaImport`, selon la forme d'entrée (`card_entry`). ⚠ Depuis le
    # 2026-11-25 (geste explicite, décision de Fabien), un dépôt ne CRÉE plus rien sur la card v4 :
    # il joint toujours, et c'est la brique qui décide — sans `attach` déclaré, elle joint aux ports
    # de la card et câble « Ajouter » / « Lancer » sur sa vue d'ajout (`data-entry-add="import"`).
    # Les deux branches ci-dessous restent ce qu'elles DÉCLARENT, pas ce qu'elles faisaient :
    #   • le port de travail suffit (formes dépôt et mixte) : la vue d'ajout, dossier compris ;
    #   • il JOINT (forme attache) : `attach: 'card'` — le fichier entre dans le port de la card dont
    #     l'`accept` l'admet, ce qui n'est ni lot ni joignable est REFUSÉ ; pas d'URL d'envoi, pas de
    #     dossier (un dossier de N fichiers n'a pas d'objet sur un port qui se joint). C'est la forme
    #     des pages de l'imager, du composer et de l'avatarizer. Jusqu'au 2026-10-19, une jumelle
    #     « attache » émettait la voie qui CRÉE : un fichier déposé y naissait élément, à côté du
    #     bouton « Ajouter » de la même card.
    if entry['work_suffices']:
        import_js = f'''    // Fichier ORDINAIRE (dépôt, clic, médiathèque) : le maillon qu'aucune brique ne portait.
    {IMPORT_VAR} = WamaImport({{
        uploadUrl:      "{{% url '{app}:{rp}{route_upload}' %}}",
        consolidateUrl: "{{% url '{app}:{rp}{route_consolidate}' %}}",
        csrfToken:      CSRF,
        dropZoneId:     '{PID}DropZone',
        fileInputId:    '{PID}FileInput',
        folderInputId:  '{PID}FolderInput',   // dossier = le même geste (brique, 05/09)
        batch:          {BATCH_VAR},
        // Défauts de FILE postés avec chaque dépôt (hook extraFields de la brique — il
        // existait, personne ne le passait) : la cascade serveur fait alors POST > défauts,
        // exactement le geste de l'app réelle (readMainPanelOptions posté par converter.js).
        extraFields:    function (fd) {{
            var host = document.getElementById('{PID}PanelParams');
            if (!host || !window.WamaParams) return;
            var v = WamaParams.read(host);
            Object.keys(v).forEach(function (k) {{
                if (v[k] !== '' && v[k] != null) fd.append(k, v[k]);
            }});
        }},
    }});

    // Import de DOSSIER : porté par la brique (`folderInputId` + traversée du drop) depuis le
    // 05/09 — le câblage qui vivait ICI n'existait pour aucune app hors générateur.'''
        folder_bit = f" folder_input_id='{PID}FolderInput'"
    else:
        import_js = f'''    // Fichier déposé, choisi ou désigné : JOINT au port de la card qui l'accepte (`attach:
    // 'card'`) — « Ajouter à la file » crée l'élément. Un fichier de lot va à la brique de lot.
    {IMPORT_VAR} = WamaImport({{
        csrfToken:      CSRF,
        dropZoneId:     '{PID}DropZone',
        fileInputId:    '{PID}FileInput',
        batch:          {BATCH_VAR},
        attach:         'card',
    }});'''
        folder_bit = ''

    piece_panel = f'''<div id="{PID}PanelDefaults" class="small text-muted mb-1">
  <i class="fas fa-sliders"></i> Défauts des prochains dépôts</div>
<div class="wama-params" id="{PID}PanelParams"></div>'''
    piece_content = f'''    {{% comment %}}La barre de file porte son adresse, lue de la déclaration (`queue_context`), et
    démarre seule (2026-11-01) : le gabarit n'écrit plus `WAMA_GLOBAL_PROGRESS_URL`.{{% endcomment %}}
    {{% include 'common/_global_progress.html' with app='{app}'{PROGRESS_SCOPE} %}}

    {{% url '{app}:{rp}{route_batch_template}' as batch_tpl_url %}}
    {{% comment %}}Card d'entrée v4 (CARD_DESIGN §11.11 B) — DÉRIVÉE de la v3, mêmes ids, mêmes
    contrats : onglets = PORTS déclarés (tag `input_slots`), modalités du port actif toutes
    visibles dans la preview, bascule sur les fichiers attachés à hauteur constante. Le
    générateur en est le SEUL consommateur : les 10 apps en place gardent l'inclusion
    littérale de la v3 — le bac à sable sert à ça (route §10.3 marche S). ⚠ Une 1ʳᵉ v4
    (modèle du 04/09) avait fait tomber 3 gestes nocturnes et a été débranchée le 05/09 ;
    celle-ci ne se rebranche qu'en passant les 8 gestes de `converter_01`. `app_id` remplace
    les littéraux de modalité ; `file_accept`/`show_media_library`/`reference_*` restent
    émis parce que la v3 les lit (les 10 apps) et que la v4 honore les ids `reference_*`.{{% endcomment %}}
    {{% include 'common/_new_item_card_v4.html' with app_id='{app}'{CARD_SCOPE} drop_zone_id='{PID}DropZone' file_input_id='{PID}FileInput'{folder_bit} file_accept='{accept}' formats_label='{label}' show_batch_bar=True show_media_library=True batch_template_url=batch_tpl_url collapsible=True match_status_id='{PID}MatchStatus'{url_bits}{ref_bits}{attach_bits} %}}
    <hr class="border-secondary">

    {{% comment %}}LA FILE — pièce COMMUNE (barre, conteneur, entrées, état vide), la même ligne que
    les dix apps (2026-10-20). Le générateur en écrivait la composition — 11ᵉ copie, et la seule
    qui se réplique : le 09/09 déjà, un correctif y avait recopié l'enrobage d'entrée que la
    brique posait. `{PID}Queue` reste l'id du conteneur : le JS ci-dessous le lit. La card
    générée lit `elem` (`_decorer` pose `item.elem = item`, FK directe).{{% endcomment %}}
    {{% include 'common/_queue.html' with app='{app}'{QUEUE_SCOPE} card_template='{card_template}' card_class='job-card' meta_template='common/_batch_meta_chips.html' empty_text='Aucun élément dans la file.' %}}'''
    piece_js = f'''    // Fichier de LOT : détection structurelle + aperçu AVANT création (brique commune).
    {BATCH_VAR} = WamaBatchImport({{{BATCH_BASE}
        batchPreviewUrl: "{{% url '{app}:{rp}{route_batch_preview}' %}}",
        batchCreateUrl:  "{{% url '{app}:{rp}{route_batch_create}' %}}",
        csrfToken:       CSRF,
        // Le volet de SA card voyage avec le lot, comme avec un dépôt (`extraFields`) et comme dans
        // les apps réelles (`formDataBuilder` de l'imager) : la vue y lit les réglages ET le domaine
        // où l'élément naît. Sans lui, une URL ou un lot posés sur la card vidéo d'`imager_01`
        // naissaient dans le domaine image (2026-11-19).
        formDataBuilder: function (fd) {{
            var host = document.getElementById('{PID}PanelParams');
            if (!host || !window.WamaParams) return;
            var v = WamaParams.read(host);
            Object.keys(v).forEach(function (k) {{
                if (v[k] !== '' && v[k] != null && !fd.has(k)) fd.append(k, v[k]);
            }});
            // Et le DOMAINE de la card, comme l'imager réel (`fd.append('domain', …)`) : la vue y
            // lit où naît l'élément (`_birth_domain`, `app_modes.domain_birth_field`).
            var dom = {CARD_DOMAIN};
            if (dom && !fd.has('domain')) fd.append('domain', dom);
        }},
        afterCreate:     function () {{ location.reload(); }},
    }});

{import_js}
{url_js}{ref_js}{attach_js}{insp_js}{params_js}{batch_js}{poll_js}'''
    if prefix:
        # Les pièces de l'élément, rendues ici (sa portée a déjà ses ids) ; ses routes de card dans
        # SA portée JS — la page de l'app les range (`render_index` sans `element`).
        element_pieces = (_scoped(piece_panel), _scoped(piece_content),
                          routes_js + _scoped(piece_js))
    if elements:
        # L'élément de l'app dans le volet de SON domaine, puis celui de chaque domaine à routes
        # propres, rendu sur son corps (`views_gen.element_bodies`) — la page de l'enhancer réel.
        home = next((str(d.get('id')) for d in ((body.get('modes') or {}).get('domains') or [])
                     if isinstance(d, dict) and d.get('id') and not d.get('route_prefix')), '')
        parts = [(home, _scoped(piece_panel, home=home), _scoped(piece_content, home=home),
                  _scoped(piece_js, home=home))]
        extra_cards = {}
        for el_surface, el_prefix, el_body in elements:
            rendered, why = render_index({**manifest, 'body': el_body}, element=(el_surface, el_prefix))
            if rendered is None:
                return None, f'élément `{el_surface}` : {why}'
            el_domain = next((str(d.get('id')) for d in ((el_body.get('modes') or {}).get('domains')
                                                        or []) if d.get('id')), el_prefix)
            parts.append((el_domain, *rendered['pieces']))
            extra_cards[f'_generic_{el_prefix}_card.html'] = rendered['_card']
        panel_html = '\n'.join(f'<div data-domain-settings="{d}">\n{panel}\n</div>'
                                for d, panel, _c, _j in parts)
        panes = '\n'.join(
            f'''<div class="tab-pane fade{' show active' if i == 0 else ''}" id="{app}_{d}Tab" role="tabpanel" data-domain="{d}">
{content}
</div>''' for i, (d, _p, content, _j) in enumerate(parts))
        content_html = f'''    {{% comment %}}Le domaine de la page : pièce commune (`_domain_tabs.html`) — l'élément de l'app
    et celui de chaque domaine à routes propres ont leur card d'entrée, leur barre et leur file.{{% endcomment %}}
    {{% include 'common/_domain_tabs.html' with app='{app}' %}}
<div class="tab-content">
{panes}
</div>'''
        wiring_js = '\n'.join(
            f'''    // ── Domaine `{d}` ──
    (function () {{
{js}    }})();''' for d, _p, _c, js in parts)
        modes_bit = ' with_modes=True'
    elif not doms:
        panel_html, content_html, wiring_js = (_scoped(p) for p in (piece_panel, piece_content, piece_js))
        modes_bit = ''
    else:
        # Un hôte de réglages par domaine au volet, un volet de page par domaine (le premier
        # montré avant que la pièce commune ne restaure le domaine retenu), et le câblage de
        # chacun dans SA portée : les mêmes noms (`q`, `ph`, le poller) y vivent une fois par domaine.
        panel_html = '\n'.join(
            f'''<div data-domain-settings="{d['id']}">\n{_scoped(piece_panel, d['id'])}\n</div>'''
            for d in doms)
        panes = '\n'.join(
            f'''<div class="tab-pane fade{' show active' if i == 0 else ''}" id="{app}_{d['id']}Tab" role="tabpanel" data-domain="{d['id']}">
{_scoped(piece_content, d['id'])}
</div>''' for i, d in enumerate(doms))
        content_html = f'''    {{% comment %}}Le domaine de la page : pièce commune (`_domain_tabs.html`) — chaque domaine a
    sa card d'entrée, sa barre et sa file, comme dans les apps réelles.{{% endcomment %}}
    {{% include 'common/_domain_tabs.html' with app='{app}' %}}
<div class="tab-content">
{panes}
</div>'''
        wiring_js = '\n'.join(
            f'''    // ── Domaine `{d['id']}` ──
    (function () {{
{_scoped(piece_js, d['id'])}    }})();''' for d in doms)
        modes_bit = ' with_modes=True'

    src = f'''{{% extends '{app}/base.html' %}}
{{% load static %}}
{{% load wama_static wama_actions wama_json %}}
{{% block console_app_name %}}{app}{{% endblock %}}
{{% comment %}}{mark} — index.html GÉNÉRÉ (gabarit templates_gen v1, marche S2).
Squelette CONVENTIONNEL (briques communes) ; les TROUS DE GLU sont marqués — l'écart
visuel avec l'app en place est LA mesure (Playwright côte à côte).{{% endcomment %}}

{{% block title %}}{label} — WAMA{{% endblock %}}

{{% block app_right_panel_settings %}}
{{% comment %}}Convention : un libellé d'ancrage ({app}PanelDefaults — masqué pendant
l'inspection via `hideOnInspect`) et UN SEUL hôte schéma ({app}PanelParams), VISIBLE dès le
chargement avec les DÉFAUTS de file (⚠ plus de d-none depuis le 31/08 — le commentaire qui
l'annonçait encore a survécu 3 h au code, relevé R10 de l'audit), rendu du MÊME schéma que
la modale (context 'panel', script inspecteur en fin de page) puis rempli à la sélection
d'une card — `panelContainer` d'initFromSchema y applique alors les
valeurs de la card. L'émission précédente (31/08 matin) rendait la zone de composition et
passait comme panelContainer un SECOND hôte jamais rendu : section PARAMÈTRES vide à la
sélection (constat Fabien 31/08) — et rendre les deux hôtes du même schéma dupliquerait
les ids `wp-panel-*`. Un hôte, deux moments : rendu au chargement, montré à la sélection.{{% endcomment %}}
{{% comment %}}Paramètres de FILE (constat Fabien 31/08 : « les paramètres par défaut ne
s'affichent pas », volet générique hors sélection) : l'hôte unique joue DEUX rôles — hors
sélection il montre les DÉFAUTS des prochains dépôts (mêmes valeurs que la cascade serveur,
et `WamaImport.extraFields` les POSTE avec chaque dépôt) ; à la sélection, les valeurs de la
card ; à la désélection, les défauts reviennent. Le libellé sert d'ancre `hideOnInspect`.{{% endcomment %}}
{panel_html}
{{% endblock %}}

{{% block app_right_panel_actions %}}
{{% comment %}}Hôte d'actions COMMUN de l'inspecteur (ids fixes, contrat WamaInspector) —
le niveau CARD/BATCH du volet y clone les actions (`cloneActions`). Il manquait au gabarit
alors que la copie-témoin l'avait : skip `converter_01.inspector_actions` mesuré 30/08.{{% endcomment %}}
{{% include 'common/_inspector_actions.html' %}}
{{% endblock %}}

{{% block {app}_content %}}
<div style="overflow-x:clip;">

{content_html}

</div>
{{% endblock %}}

{{% comment %}}{mark} — COUCHE JS D'APPLICATION. Ce bloc manquait : le JS de l'app existait
dans static/ mais n'était JAMAIS chargé (le socle offre pourtant le point d'extension,
app_modern_base.html:294). Aucun écouteur n'était posé, aucune voie d'import n'émettait de
requête, et RIEN ne le signalait — zéro erreur console, puisque rien ne plante quand rien
n'est chargé. Mesuré sur converter_01 le 2026-08-22 : 0 card créable par 5 voies.

Une app générée n'a PAS besoin d'un JS sur mesure pour importer : les cinq modalités sont
des briques communes. On ne déclare donc ici que ce qui est propre à l'app — ses URL.{{% endcomment %}}
{{% block app_scripts %}}
{{% include 'common/_app_scripts.html' with with_input_match=True{modes_bit} %}}
{{% comment %}}Pieds COMMUNS des modales ⚙ (élément, lot), greffés par `WamaParams.settingsModal`
(`footerTplId`) — comme dans les dix apps (critère `settings_modal_footer`, 2026-10-30).{{% endcomment %}}
<template id="{app}SettingsFooterTpl">{{% include 'common/_settings_modal_footer.html' with save_class='save-settings-btn' save_start_class='save-and-restart-btn' %}}</template>
<template id="{app}BatchSettingsFooterTpl">{{% include 'common/_settings_modal_footer.html' with save_class='save-settings-btn' save_start_class='save-and-restart-btn' save_label='Appliquer' save_start_label='Appliquer et lancer' %}}</template>
<script>
document.addEventListener('DOMContentLoaded', function () {{
    var CSRF = '{{{{ csrf_token }}}}';
{routes_js}
{wiring_js}}});
</script>
{{% endblock %}}
'''

    # Card GÉNÉRIQUE (partial compagnon). Elle porte désormais les ACTIONS — cf. l'en-tête de
    # module : le commentaire qui vivait ici annonçait « actions conventionnelles inertes »
    # alors que la card n'en rendait AUCUNE. Un trou décrit comme comblé est un trou qu'on
    # cesse de chercher.
    # Valeurs courantes des `params_fields` PORTÉES par la card, en graphie DU CONTRAT
    # (`card_gear` : `data-<champ-à-tirets>` → `dataset.<camelCase>`) : la modale, le volet
    # (cardSettings dérivé) et la modale de LOT (`sharedGearValues`) les lisent sans route de
    # lecture supplémentaire. C'est le même choix que `data-status` pour `autoSync` — la card
    # est auto-suffisante (CARD_DESIGN). ⚠ Ne pas revenir à un préfixe (`data-param-*`) : ce
    # vocabulaire privé rendait la card ILLISIBLE aux lecteurs communs (02/09).
    # (2026-10-31) Ces data-* ne sont plus écrits sur la RACINE à la génération : le bouton ⚙
    # les porte par la brique `card_gear` (`elem.gear_data`, propriété du modèle généré), et
    # `WamaInspector.gearValues` les lit là — comme dans les dix apps.

    # Routes de card LUES au manifeste (jamais supposées — leçon `stop` vs `cancel`).
    route_download = resolve_route('download', noms_routes)
    route_duplicate = resolve_route('duplicate', noms_routes)
    route_delete = resolve_route('delete', noms_routes)
    bouton_dl = (f'''
        {{% url '{app}:{rp}{route_download}' elem.id as url_dl %}}
        {{% if elem.status == 'SUCCESS' %}}{{% download_button '{app}' url_dl True %}}{{% else %}}{{% download_button '{app}' url_dl False %}}{{% endif %}}''' if route_download else f'''
        {{% comment %}}TROU {mark} — aucune route de téléchargement déclarée au manifeste.{{% endcomment %}}''')
    bouton_dup = (f'''
        <button type="button" class="btn btn-sm btn-outline-warning duplicate-btn" title="Dupliquer"
                data-duplicate-url="{{% url '{app}:{rp}{route_duplicate}' elem.id %}}"><i class="fas fa-copy"></i></button>''' if route_duplicate else '')
    bouton_del = (f'''
        <button type="button" class="btn btn-sm btn-outline-danger delete-btn" title="Supprimer"
                data-delete-url="{{% url '{app}:{rp}{route_delete}' elem.id %}}"><i class="fas fa-trash"></i></button>''' if route_delete else '')
    # ✎ ÉDITER : un bouton par SURFACE déclarée au manifeste (facette `surfaces`, 2026-10-13) —
    # le tag commun le rend grisé avec sa raison quand la surface ne s'ouvre pas sur l'élément.
    from wama.common.manifests.codegen.surfaces_gen import declared_surfaces
    # La bande des process reçoit la route de réglages de l'élément (`settings_url`) : sans elle,
    # un process OPTIONNEL n'a pas sa case à cocher sur la card (2026-10-26, la « Partition de
    # sortie » du composer ; les cards réelles du transcriber, du describer et du reader la
    # passaient déjà).
    process_strip = (f'''{{% url '{app}:{rp}{route_update}' elem.id as url_settings %}}
      {{% include 'common/_card_processes.html' with processes=elem.processes card_id=elem.id settings_url=url_settings %}}'''
                     if route_update else
                     "{% include 'common/_card_processes.html' with processes=elem.processes card_id=elem.id %}")
    bouton_edit = ''.join(f'''
        {{% surface_button '{app}' '{s.get('key')}' elem %}}''' for s in declared_surfaces(manifest)
                          if s.get('key'))

    # Libellé de l'ENTRÉE : le nom du fichier de travail, sinon la consigne quand la spec de détail
    # en déclare une (`source_text` — Writer, comme imager et composer), sinon le numéro.
    source_text = str((((manifest.get('body') or {}).get('inspector') or {}).get('detail_spec')
                       or {}).get('source_text') or '')
    # Le nom ENTIER : la coupe est celle du CSS (`.wcv3-in-name`, ellipse), et le survol le montre
    # (`wama-full-text.js`) — une coupe serveur le retirait de la page (2026-11-13).
    entry_label = ('{{ elem.input_filename|default:elem.%s|default:elem.id }}'
                   % source_text if source_text.isidentifier()
                   else '{{ elem.input_filename|default:elem.id }}')
    # Sans entrée, la section dit ce que l'élément EST : son nom, aucune entrée à ouvrir.
    bare_face = (f'''<span class="wcv3-in-name">{entry_label}</span>
            <span class="wcv3-in-props">sans entrée : ses réglages</span>''')
    bare_icon = '<i class="fas fa-sliders text-info"></i>'
    if settings_only:
        entry_face, entry_icon = bare_face, bare_icon
    else:
        entry_face = f'''{{% comment %}}Geste COMMUN d'aperçu de l'entrée, TOUJOURS posé (règle des cards réelles du
            2026-10-12) : la face Entrée de l'aperçu unifié décide de ce qu'elle montre — le fichier de
            travail, sinon la consigne (`source_text` de la spec). Il dépendait de `elem.input_file`,
            un nom de champ supposé : aucune card générée n'ouvrait son entrée.{{% endcomment %}}
            <span role="button" class="wcv3-in-name preview-media-link" title="Aperçu de l'entrée"
                  data-preview-url="{{% url 'common:unified_preview' '{surface}' elem.id %}}?side=input">{entry_label}</span>
            <span class="wcv3-in-props">{{{{ elem.media_type|default:'—' }}}}{{% for p in elem.input_props %}} · {{{{ p }}}}{{% endfor %}}</span>'''
        entry_icon = ('''<i class="fas fa-file{% if elem.media_type == 'video' %}-video{% elif elem.media_type == 'audio' %}'''
                      '''-audio{% elif elem.media_type == 'image' %}-image{% endif %} text-info"></i>''')
        if entry['settings_suffice']:
            # Entrée FACULTATIVE (2026-12-28) : la card sans fichier dit ce qu'elle est, comme ci-dessus.
            spec = ((body.get('processing') or {}).get('model_spec') or {}).get('item') or {}
            given = f"elem.{spec.get('input_field') or 'input_file'}"
            entry_face = f'{{% if {given} %}}{entry_face}{{% else %}}{bare_face}{{% endif %}}'
            entry_icon = f'{{% if {given} %}}{entry_icon}{{% else %}}{bare_icon}{{% endif %}}'

    card = f'''{{% load wama_actions %}}{{% comment %}}{mark} — _generic_card.html GÉNÉRÉ.
CARD v3 « sections × chips » (CARD_DESIGN §11) émise DEPUIS LE MANIFESTE — recadrage Fabien
2026-08-30 : l'ancienne card squelette était l'INSTRUMENT de mesure d'écart (marche S2) ;
l'instrument a servi, on ferme l'écart. Blueprint = la card conventionnelle des apps portées
(5 sections à pistes fixes Entrée/Réglages/Sortie/État/Actions + barre ligne 2 + preview
unifiée). TOUT est contrat commun (classes wcv3, _card_chips, _cycle_button, download_button,
_processing_time, unified_preview, queue-actions) ; seuls l'app id, les routes (résolues au
manifeste) et les noms de champs varient — et chaque champ ABSENT du modèle généré dégrade en
silence (Django rend '' sur un attribut manquant : la card reste juste, jamais cassée).
On ne corrige JAMAIS ce fichier dans la jumelle : on corrige le générateur et on RÉGÉNÈRE.{{% endcomment %}}
<div class="job-card card bg-body border-secondary wama-card {{% if in_batch %}}mb-1 wcv3--batch-child{{% else %}}mb-2{{% endif %}}"
     data-id="{{{{ elem.id }}}}" data-status="{{{{ elem.shown_state|default:elem.status }}}}" data-element-status="{{{{ elem.status }}}}"
     data-preview-url="{{% url 'common:unified_preview' '{surface}' elem.id %}}">
  <div class="card-body py-2">
    <div class="wcv3-head">#{{{{ elem.id }}}}<span class="sep">·</span>{{{{ elem.created_at|date:"d/m H:i" }}}}</div>
    <div class="wcv3">

      <div class="wcv3-sec wcv3-sec--input">
        <span class="wcv3-lbl">Entrée</span>
        <div class="wcv3-in">
          <span class="wcv3-thumb">{entry_icon}</span>
          <div class="wcv3-in-lines">
            {entry_face}
          </div>
        </div>
      </div>

      <div class="wcv3-sec wcv3-sec--settings">
        <span class="wcv3-lbl">Réglages</span>
        <div class="wcv3-out">{{% include 'common/_card_chips.html' with chips=elem.chips.settings %}}</div>
      </div>

      <div class="wcv3-sec wcv3-sec--output">
        <span class="wcv3-lbl">Sortie</span>
        {{% if elem.status == 'FAILURE' and elem.error_message %}}
        <span class="wcv3-out-error"><i class="fas fa-triangle-exclamation"></i> {{{{ elem.error_message|escape }}}}</span>
        {{% else %}}
        <div class="wcv3-out">
          {{% include 'common/_card_chips.html' with chips=elem.chips.output %}}
          {{% if elem.status == 'RUNNING' %}}<span class="wcv3-out-step"><span class="pct progress-text">{{{{ elem.progress }}}}%</span> — en cours…</span>
          {{% elif elem.status == 'SUCCESS' and elem.output_filename %}}<span class="wcv3-out-step" title="{{{{ elem.output_filename }}}}"><i class="fas fa-check-circle text-success"></i> {{{{ elem.output_filename }}}}</span>{{% endif %}}
        </div>
        {{% endif %}}
      </div>

      <div class="wcv3-sec wcv3-sec--state">
        <span class="wcv3-lbl">État</span>
        <div class="wcv3-state">
          <span class="wcv3-state-line"><span class="wama-status-dot" data-s="{{{{ elem.status }}}}"></span>
            <span>{{{{ elem.get_status_display }}}}</span></span>
          {{% if elem.status == 'RUNNING' %}}<span class="wama-eta" data-eta-ids="{{{{ elem.id }}}}"></span>{{% endif %}}
          {{% if elem.status == 'SUCCESS' and elem.processing_display %}}{{% include 'common/_processing_time.html' with elapsed=elem.processing_display %}}{{% endif %}}
        </div>
      </div>

      <div class="wcv3-sec wcv3-sec--actions">
        <span class="wcv3-lbl">Actions</span>
        <div class="btn-group-actions wcv3-actions">
        <button type="button" class="btn btn-sm btn-outline-secondary settings-btn" title="Paramètres"
                data-id="{{{{ elem.id }}}}" {{% for k, v in elem.gear_data.items %}}data-{{{{ k }}}}="{{{{ v }}}}" {{% endfor %}}><i class="fas fa-cog"></i></button>
        {{% include 'common/_cycle_button.html' with id=elem.id status=elem.shown_state|default:elem.status %}}{bouton_edit}{bouton_dl}{bouton_dup}{bouton_del}
        </div>
      </div>

      {{# PROCESS : une ligne par process, générée des lignes d'exécution (P5, 5.2) — rien sous deux process #}}
      {process_strip}

      {{% comment %}}Barre TOUJOURS rendue, masquée en attente par la CSS commune (2026-10-04) : une
      card rendue en attente puis lancée n'avait pas de barre à remplir. (`{{# #}}` ne vaut que sur
      UNE ligne — sur deux, Django l'affiche : relevé à la régénération des jumelles, 2026-10-12.){{% endcomment %}}
      <div class="wcv3-bar" style="grid-column:1/-1;">
        <div class="wama-progress-track">
          <div class="wama-progress-fill{{% if elem.status == 'RUNNING' %}} active{{% elif elem.status == 'FAILURE' %}} is-frozen{{% endif %}}" style="width:{{% if elem.status == 'SUCCESS' %}}100{{% else %}}{{{{ elem.progress }}}}{{% endif %}}%"></div>
        </div>
      </div>

    </div>{{# /.wcv3 #}}
    {{# APERÇU PERMANENT (§11) : les faces de l'élément, par l'hôte COMMUN des cards (2026-11-18) #}}
    {{% include 'common/_card_preview.html' with surface='{surface}' id=elem.id mode='excerpt' %}}
  </div>
</div>
'''
    # Slot « méta communes aux filles » de la card mère — MÉCANISME DU PARC (`meta_template`
    # de _batch_card.html ; pilote transcriber). Depuis la promotion du 31/08, le rendu est
    # un PARTIAL COMMUN (`common/_batch_meta_chips.html`) et le calcul une BRIQUE
    # (`card_chips.common_chips_for_items`) : le générateur n'émet plus de partial d'app —
    # il passe le slot et la vue appelle la brique, comme n'importe quelle app portée.
    if prefix:
        return {'pieces': element_pieces, '_card': card}, None
    return {'index.html': src, '_generic_card.html': card, **(extra_cards if elements else {})}, None


def render_base(manifest: dict) -> tuple:
    """(fichiers, raison) — `templates/<app>/base.html`, la FINE couche d'app sur l'ossature
    commune `common/app_modern_base.html`, dérivée de la facette `identity`.

    ⚠ POURQUOI un gabarit À PART de l'index (2026-09-30) : les jumelles COPIENT le `base.html` de
    leur source, donc aucun générateur ne l'avait jamais produit — la 1ʳᵉ app créée DE ZÉRO
    (l'Editor) est tombée au smoke sur `TemplateDoesNotExist: <app>/base.html`. Il n'est PAS
    ajouté au rendu de l'index : la prochaine substitution `templates` d'une jumelle écraserait
    un `base.html` copié qui porte encore du propre à l'app (357 lignes chez l'imager). Cible
    opt-in pour les jumelles, d'office pour la création de zéro.

    « À propos » et « Aide » NE sont PAS écrits : l'ossature commune les AUTO-GÉNÈRE depuis
    `APP_CATALOG` (`app_modern_base.html`, blocs `about_content` / `help_content`) — les
    surcharger ici réintroduirait la prose à la main que la métadonnée remplace.
    """
    from django.utils.html import escape

    from ..builtin.app import _GEN_MARK
    app = manifest.get('key')
    mark = _GEN_MARK.format(app_id=app)
    src = f'''{{% extends 'common/app_modern_base.html' %}}
{{% comment %}}{mark} — base.html GÉNÉRÉ depuis la facette identity (render_base).
Fine couche sur l'ossature commune ; « À propos » et « Aide » viennent d'APP_CATALOG.
Ne pas éditer à la main : rejouer la génération après modification du manifeste.
L'icône, le titre et le sous-titre ne sont PAS écrits (2026-11-14) : le socle les lit de la
déclaration de l'app (`APP_CATALOG`), comme pour toute page d'app.{{% endcomment %}}

{{% block console_content_id %}}{app}-console-content{{% endblock %}}
{{% block console_app_name %}}{app}{{% endblock %}}

{{% block queue_content %}}
    {{% block {app}_content %}}{{% endblock %}}
{{% endblock %}}
'''
    # Le pied de page n'est pas écrit non plus : il recopiait le titre (retiré le 2026-11-14, et sa
    # ligne restée ici faisait lever `render_base` — toute création d'app de zéro tombait).
    return {'base.html': src}, None
