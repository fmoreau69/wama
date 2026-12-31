/**
 * WAMA FileManager - jstree integration with dark theme
 * Sidebar is always visible (fixed position)
 */
(function() {
    'use strict';

    const config = window.FILEMANAGER_CONFIG || {};
    const csrfToken = config.csrfToken || '';

    // State
    // Un arbre par SECTION (2026-12-24, `WAMA_VOLETS §3-ter`, marche 4.4 : chaque section du gestionnaire
    // devient une brique) : le gabarit en dit les conteneurs (`[data-fm-section]`, l'identifiant de la racine
    // que rend `api_tree`). `tree` répond pour tous, sous les noms de jsTree ; le nœud dit son arbre.
    const trees = [];
    const ownerOf = ref => trees.find(t => t.get_node(ref));
    const tree = {
        get_node: ref => { const t = ownerOf(ref); return t ? t.get_node(ref) : false; },
        get_selected: full => [].concat(...trees.map(t => t.get_selected(full))),
        /** Chercher un nom dans TOUTES les sections (2026-12-25) : d'abord ce que la page porte déjà, puis ce
         *  que le serveur trouve ailleurs — un dossier replié n'est pas lu tant qu'on ne l'ouvre pas, la
         *  recherche ne le voyait donc pas. Les dossiers qui portent une réponse se chargent, et eux seuls. */
        search: function (query) {
            asked.set(query);
            const turn = ++searchTurn;
            const any = searchLoaded(query);
            saySearch(asked.said());
            if (query.length < 2 || !config.apiSearchUrl) return;
            $.getJSON(config.apiSearchUrl, $.param({ q: query, also: asked.also }, true)).done(said => {
                if (turn !== searchTurn) return;
                // Un fichier de la médiathèque est rangé par nature : sa branche se dit (`holder`), son chemin non.
                loadHolders(said.results.flatMap(file => file.holder ? [file.holder + '/', file.path] : [file.path]), new Set(), () => {
                    if (turn !== searchTurn) return;
                    const all = searchLoaded(query), out = (said.incomplete || []).map(root => root.location);
                    saySearch([
                        asked.said() ? asked.said() + '.' : '',
                        all ? '' : 'Aucun nom ne répond.',
                        said.count > said.results.length
                            ? 'Les ' + said.results.length + ' premiers fichiers sur ' + said.count + '.' : '',
                        out.length ? 'Pas lu jusqu\'au bout : ' + out.join(', ') + '.' : '',
                    ].filter(Boolean).join(' '));
                });
            }).fail(() => {
                if (turn === searchTurn) saySearch((any ? '' : 'Aucun nom ne répond ici. ')
                                                   + 'Les dossiers repliés n\'ont pas pu être lus.');
            });
        },
        refresh: () => trees.forEach(reread),
        deselect_all: () => trees.forEach(t => t.deselect_all()),
    };
    ['is_selected', 'select_node', 'activate_node', 'is_open', 'open_node', 'close_node', 'open_all', 'close_all',
     'delete_node'].forEach(name => {
        tree[name] = function (ref) {
            const t = ownerOf(ref);
            return t ? t[name].apply(t, arguments) : false;
        };
    });
    /** Les arbres en train de se lire, et s'il faut recommencer. Une actualisation demandée pendant qu'un arbre se
     *  lit attend qu'il ait fini : deux lectures qui se croisent font oublier à jsTree les dossiers ouverts. */
    const reading = new Map();
    function reread(t) {
        const busy = reading.has(t);
        reading.set(t, busy);
        if (!busy) whenLoaded(t, () => t.refresh());
    }
    /** `then` quand plus aucun dossier de l'arbre ne se charge : sa réponse arriverait dans un arbre vidé. */
    function whenLoaded(t, then) {
        if (Object.values(t._model.data).some(node => node.state.loading)) setTimeout(() => whenLoaded(t, then), 100);
        else then();
    }
    function hasRead(t) {
        const again = reading.get(t);
        reading.delete(t);
        if (again) setTimeout(() => reread(t));       // jsTree finit d'abord la sienne
    }
    /** Le nom qu'on cherche : celui affiché, et pour un fichier de la médiathèque celui du fichier aussi, comme le
     *  serveur (`user_files._library_matches`). */
    const searchedName = node => node.text + (node.data && node.data.asset ? ' ' + node.data.path.split('/').pop() : '');
    const isSection = node => !!node && String(node.id).startsWith('section_');
    /** Un DOSSIER qu'on ouvre d'un clic droit : « Temporaires » en est un, tout titre de section qu'il soit. */
    const isFolder = node => node.type === 'folder' || (isSection(node) && !!(node.data && node.data.path));
    let searchTurn = 0;
    /** Ce qui est cherché, et ses traductions (moteur commun `WamaSearch`) : à leur arrivée, la recherche se rejoue. */
    const asked = WamaSearch.session({ onTerms: () => tree.search(asked.q) });
    /** La recherche dans ce que la page porte : chaque arbre, et les classeurs. Une section où rien ne répond
     *  se retire quand une autre répond ; seule, elle reste entière (jsTree). Rend si un nom répond. */
    function searchLoaded(query) {
        const found = trees.map(t => {
            let count = 0;
            const note = (e, data) => { count = data.res.length; };
            t.element.on('search.jstree', note);
            t.search(query);
            t.element.off('search.jstree', note);
            return count;
        });
        const binders = window.WamaBinders && WamaBinders.search ? WamaBinders.search(query, asked.also) : 0;
        const any = binders > 0 || found.some(Boolean);
        // C'est la PIÈCE de la brique qui s'efface, son titre et ses gestes avec elle.
        const piece = (el, gone) => el.closest('[data-wama-brick]').classList.toggle('is-unmatched', gone);
        trees.forEach((t, i) => piece(t.element[0], any && !found[i]));
        document.querySelectorAll('[data-wama-binders]').forEach(el => piece(el, any && !binders));
        return any;
    }
    /** Charge, niveau après niveau, les dossiers pas encore lus qui mènent à `paths` ; `done` à la fin. */
    function loadHolders(paths, asked, done) {
        const holders = [];
        trees.forEach(t => Object.values(t._model.data).forEach(node => {
            const at = node.data && node.data.path;
            if (!at || node.state.loaded || asked.has(node.id)) return;
            if (paths.some(path => path.startsWith(at + '/'))) holders.push([t, node.id]);
        }));
        if (!holders.length) { done(); return; }
        let left = holders.length;
        holders.forEach(([t, id]) => {
            asked.add(id);
            t.load_node(id, () => { if (--left === 0) loadHolders(paths, asked, done); });
        });
    }
    function saySearch(text) {
        const said = document.getElementById('filemanager-search-said');
        if (said) said.textContent = text;
    }
    /** Le squelette (`api_tree`), lu UNE fois pour les sections qui le demandent ensemble. */
    let skeleton = null;
    function loadSkeleton() {
        skeleton = skeleton || $.getJSON(config.apiTreeUrl || '/filemanager/api/tree/')
            .always(() => { skeleton = null; });
        return skeleton;
    }
    /** Ce que le navigateur gardait de l'arbre unique, rendu à chaque section : rien ne se replie. */
    const STATE_KEY = 'wama_filemanager_state';
    function inheritState(keys) {
        const kept = $.vakata.storage.get(STATE_KEY);
        if (!kept) return;
        keys.forEach(key => { if (!$.vakata.storage.get(key)) $.vakata.storage.set(key, kept); });
        $.vakata.storage.del(STATE_KEY);
    }

    // Preview navigation state
    let currentPreviewNode = null;
    let previewSiblings = [];
    let previewIndex = -1;

    // Initialize on DOM ready
    document.addEventListener('DOMContentLoaded', init);

    function init() {
        // Visiteur sans compte : la page ne porte pas d'arbre, ses routes lui sont fermées
        // (2026-10-12, `accounts.middleware.VISITOR_CLOSED_PREFIXES`).
        if (!document.getElementById('filemanager-tree')) return;
        // Check if jstree is available
        if (typeof $.jstree === 'undefined') {
            console.error('jstree not loaded');
            return;
        }

        initJstree();
        setupSearch();
        setupUploadDropzone();
        setupLibrarySection();
        setupMotherTitles();
        setupCustomEventListeners();
    }

    // L'arbre se tient à jour par ÉVÉNEMENTS (ci-dessous : les apps signalent fichier déposé,
    // traité, supprimé — `wama-fm-notify.js`). L'ancienne surveillance périodique de l'arbre
    // (`setupAutoRefresh` / `checkForChanges`, empreinte `api/tree/mtime/`) n'était plus appelée
    // depuis le 2026-03-17 — retirée volontairement, elle repliait et dépliait l'arbre en continu
    // — et a été supprimée le 2026-10-13 avec sa route : elle ne coûtait plus qu'une requête
    // inutile à chaque page.
    function setupCustomEventListeners() {
        // Listen for custom refresh events from other apps
        document.addEventListener('filemanager:refresh', function() {
            console.log('[FileManager] Refresh triggered by custom event');
            refreshTree();
        });

        // Also listen for common events that might indicate file changes
        document.addEventListener('media:uploaded', refreshTree);
        document.addEventListener('media:deleted', refreshTree);
        document.addEventListener('media:processed', refreshTree);
    }

    function initJstree() {
        const containers = Array.from(document.querySelectorAll('[data-fm-section]'));
        const stateKey = el => STATE_KEY + '.' + el.dataset.fmSection;
        inheritState(containers.map(stateKey));
        containers.forEach(el => initSection(el, el.dataset.fmSection, stateKey(el)));
        bindVakataDrag();
        // Setup external drag & drop
        setupExternalDragDrop();
    }

    /** Les entrées « Ouvrir » d'une app (`opens`) : sa page, puis ses domaines — les liens du menu Applications. */
    function openEntries(opens) {
        const go = (label, icon, url) => ({ label: label, icon: icon, action: function () { window.location.href = url; } });
        const items = { openApp: go(opens.label, 'fas fa-arrow-up-right-from-square', opens.url) };
        opens.domains.forEach((d, i) => { items['openDomain' + i] = go(d.label, 'fas ' + (d.icon || 'fa-angle-right'), d.url); });
        return items;
    }

    /** Les gestes au bout de la ligne d'un nœud, DÉCLARÉS par le serveur : le « + » du niveau « Bac à sable » (`adds`),
     *  la page d'une app (`opens`, 2026-12-29) et, si elle a plusieurs domaines, la flèche qui les liste. Les mêmes que ceux
     *  d'un titre de section (`_brick_title_actions.html`), redessinés par jsTree avec le nœud. Hors du parcours de
     *  Tab, que chaque app allongerait de deux arrêts : au clavier, la touche « menu » de la ligne les offre. */
    if ($.jstree) $.jstree.plugins.wamaAdds = function (options, parent) {
        this.redraw_node = function (ref) {
            const el = parent.redraw_node.apply(this, arguments);
            const node = el && this.get_node(ref), adds = node && node.original && node.original.adds;
            const opens = node && node.original && node.original.opens;
            if (adds) {
                const box = document.createElement('span'), button = document.createElement('button');
                box.className = 'wama-title-actions';
                button.type = 'button';
                button.title = adds.label;
                button.setAttribute('aria-label', adds.label);
                button.dataset.wamaAdds = adds.key;
                button.innerHTML = '<i class="fas fa-plus"></i>';
                box.appendChild(button);
                el.appendChild(box);
            }
            if (opens) {
                const box = document.createElement('span'), link = document.createElement('a');
                box.className = 'wama-title-actions';
                if (opens.domains.length) {
                    const more = document.createElement('button');
                    more.type = 'button';
                    more.tabIndex = -1;
                    more.title = 'Choisir le domaine à ouvrir';
                    more.setAttribute('aria-label', more.title);
                    more.setAttribute('aria-haspopup', 'menu');
                    more.dataset.fmDomains = '';
                    more.innerHTML = '<i class="fas fa-caret-down"></i>';
                    more.addEventListener('click', function () {
                        const at = more.getBoundingClientRect(), entries = openEntries(opens);
                        delete entries.openApp;
                        WamaCardMenu.ouvrir(at.left, at.bottom + 2, toCardMenuEntries(entries), opens.label);
                    });
                    box.appendChild(more);
                }
                link.href = opens.url;
                link.tabIndex = -1;
                link.title = opens.label;
                link.setAttribute('aria-label', opens.label);
                link.dataset.fmOpen = '';
                link.innerHTML = '<i class="fas fa-arrow-up-right-from-square"></i>';
                box.appendChild(link);
                el.appendChild(box);
            }
            return el;
        };
    };

    /** Ce dossier garde-t-il son état d'une page à l'autre ? Les sections (« Temporaires » en est une) et ses
     *  sous-dossiers, les natures de la médiathèque, les dossiers connectés, celui d'un monde (`world_<monde>`, nommé par le serveur) et celui de l'app
     *  courante ; pas ceux des autres apps (voir `state.filter`). */
    function isRestored(id) {
        const parts = window.location.pathname.split('/').filter(Boolean);
        const app = (parts[0] === 'lab' && parts[1]) ? parts[1].replace(/-/g, '_') : (parts[0] || '');
        return /^(section|mount|world_|library_|folder_users_\d+_temp_)/.test(id)
            || (!!app && (id === app || id.indexOf(app + '_') === 0));
    }

    function initSection(treeContainer, section, stateKey) {
        /** Ce que le serveur ouvre d'office vaut pour la PREMIÈRE visite. Ensuite, l'état gardé fait foi : jsTree
         *  rouvre ce qui était ouvert mais ne referme rien, un dossier replié revenait donc ouvert
         *  (« Temporaires », 2026-12-26). */
        function asKept(node) {
            if (!$.vakata.storage.get(stateKey)) return node;
            const children = Array.isArray(node.children) ? node.children.map(asKept) : node.children;
            return Object.assign({}, node, { state: Object.assign({}, node.state, { opened: false }), children });
        }
        $(treeContainer).jstree({
            'core': {
                'force_text': true,     // un nom de fichier ou de média est du texte, jamais du HTML
                'themes': {
                    'name': 'default-dark',
                    // Au doigt : la variante « large » de jsTree (lignes de 32 px au lieu de 24),
                    // sur le critère tactile commun de WAMA (wama-touch.css). `responsive` ne joue
                    // qu'à 768 px de large : une tablette en portrait (834) n'y entre pas.
                    'variant': (window.matchMedia && window.matchMedia('(pointer: coarse)').matches) ? 'large' : false,
                    'responsive': true,
                    'dots': false,
                    'icons': true
                },
                'data': function(node, cb) {
                    // Root (#): load the skeleton tree (folder structure, no files).
                    // Any other node: lazy-load its children (files + subfolders) on expand.
                    if (node.id === '#') {
                        loadSkeleton().done(data => cb(data.filter(root => root.id === section).map(asKept)))
                                      .fail(() => cb([]));
                        return;
                    }
                    const url = (config.apiChildrenUrl || '/filemanager/api/children/') +
                                '?path=' + encodeURIComponent((node.data && node.data.path) || '');
                    $.getJSON(url, function(data) { cb(data); })
                      .fail(function() { cb([]); });
                },
                'check_callback': function(operation, node, parent, position, more) {
                    // Allow move only within temp folder (for internal tree moves)
                    if (operation === 'move_node') {
                        // D'une section à l'autre, rien ne se déplace : tout le dossier temporaire
                        // tient dans la sienne.
                        if (more && more.is_multi) return false;
                        const inst = tree;

                        // Check if source is in temp folder
                        const sourcePath = node.data?.path || '';
                        const isSourceInTemp = sourcePath.includes('/temp') || sourcePath.includes('\\temp');

                        if (!isSourceInTemp) {
                            console.log('[FileManager] Move denied: source not in temp folder', sourcePath);
                            return false;
                        }

                        // Get parent node
                        let parentNode;
                        if (typeof parent === 'string') {
                            parentNode = inst.get_node(parent);
                        } else {
                            parentNode = parent;
                        }

                        if (!parentNode || parentNode.id === '#') {
                            console.log('[FileManager] Move denied: invalid parent node');
                            return false;
                        }

                        // Prevent moving a folder into itself or its children
                        if (node.type === 'folder') {
                            // Check if parent is the node itself
                            if (parentNode.id === node.id) {
                                console.log('[FileManager] Move denied: cannot move folder into itself');
                                return false;
                            }
                            // Check if parent is a descendant of the node
                            let checkNode = parentNode;
                            while (checkNode && checkNode.id !== '#') {
                                if (checkNode.id === node.id) {
                                    console.log('[FileManager] Move denied: cannot move folder into its child');
                                    return false;
                                }
                                checkNode = inst.get_node(checkNode.parent);
                            }
                        }

                        // Check if destination is in temp folder
                        const destPath = parentNode.data?.path || '';
                        const parentId = parentNode.id || '';

                        // Valid destinations:
                        // 1. The « Temporaires » section itself, whose path is the temp folder
                        // 2. Any folder whose path contains '/temp' or '\temp'
                        // 3. Any folder whose id starts with 'folder_users_' (subfolders in temp)
                        const isDestInTemp = destPath.includes('/temp') ||
                                            destPath.includes('\\temp') ||
                                            parentId.startsWith('folder_users_');

                        if (!isDestInTemp) {
                            console.log('[FileManager] Move denied: destination not in temp folder', parentId, destPath);
                        }

                        return isDestInTemp;
                    }
                    return true;
                },
                'multiple': true
            },
            // ⚠ PAS de plugin 'contextmenu' (retiré le 2026-09-14) : le clic droit ouvre le menu
            // COMMUN de WAMA (`WamaCardMenu`), câblé plus bas par `bindContextMenu`.
            'plugins': ['search', 'wholerow', 'dnd', 'types', 'state', 'wamaAdds'],
            // Persistance de l'état plié/déplié (gère le lazy-loading nativement,
            // contrairement à l'ancienne restauration manuelle). La section
            // « Fichiers » conserve ainsi son état entre apps et rafraîchissements.
            'state': {
                'key': stateKey,
                // Ne restaure QUE la section « Fichiers » + l'app courante.
                // Sinon le plugin rouvre tous les dossiers jamais dépliés de TOUTES
                // les apps → un api_children par dossier → cascade de requêtes (~10 s
                // au changement d'app). Or autoExpandCurrentAppFolder referme de toute
                // façon les autres apps : les rouvrir d'abord était du gaspillage pur.
                'filter': function (state) {
                    try {
                        var open = state && state.core && state.core.open;
                        if (Array.isArray(open)) {
                            state.core.open = open.filter(isRestored);
                        }
                    } catch (e) { /* en cas d'erreur, garder l'état tel quel */ }
                    return state;
                }
            },
            'types': {
                'folder':  { 'icon': 'fa fa-folder text-warning' },
                'file':    { 'icon': 'fa fa-file text-secondary' },
                'mount':   { 'icon': 'fa fa-plug text-info' },
                'section': { 'icon': 'fa fa-home text-secondary' },
                'nature':  { 'icon': 'fa fa-folder text-secondary' },   // une nature de la médiathèque : rien à y faire
                'error':   { 'icon': 'fa fa-exclamation-triangle text-warning' },
            },
            'search': {
                'search_callback': (query, node) => asked.answers(searchedName(node)),
                'show_only_matches': true,
                'show_only_matches_children': true
            },
            'dnd': {
                'is_draggable': function(nodes) {
                    // Allow ALL files and folders to be dragged (for external drop to apps)
                    // Internal move restrictions are handled by check_callback
                    const result = nodes.every(n => {
                        const isDraggable = n.type === 'file' || n.type === 'folder';
                        return isDraggable;
                    });
                    return result;
                },
                'copy': false,  // Move, not copy
                'inside_pos': 'last',
                'touch': 'selected',
                'large_drop_target': true,
                'large_drag_target': true,
                'drag_selection': false,  // Don't drag selection, just the clicked node
                'always_copy': false
            }
        });

        const own = $(treeContainer).jstree(true);
        trees.push(own);
        reading.set(own, false);
        console.log('[FileManager] jstree initialized:', section);
        // UNE sélection pour tout l'explorateur : choisir ici, sans Ctrl ni Maj, lâche les autres sections.
        $(treeContainer).on('activate_node.jstree', function(e, data) {
            const ev = data.event;
            if (ev && (ev.ctrlKey || ev.metaKey || ev.shiftKey)) return;
            trees.forEach(t => { if (t !== own && t.get_selected().length) t.deselect_all(); });
            // Un TITRE de section se replie au clic, comme celui des classeurs (2026-12-27) : il ne se choisit pas.
            if (ev && ev.type === 'click' && isSection(data.node)) {
                own.deselect_node(data.node);
                own.toggle_node(data.node);
            }
        });

        // Event handlers
        bindContextMenu(treeContainer);
        $(treeContainer).on('dblclick.jstree', '.jstree-anchor', handleDoubleClick);
        // … et deux clics valent deux clics : jsTree en ferait un troisième repli.
        treeContainer.addEventListener('dblclick', e => {
            if (isSection(own.get_node(e.target))) e.stopPropagation();
        }, true);
        $(treeContainer).on('loaded.jstree', handleTreeLoaded);
        $(treeContainer).on('refresh.jstree', handleTreeRefreshed);

        // Le nom entier d'un nœud coupé, au survol : brique commune `WamaFullText` (base.html) —
        // la copie locale qui écrivait le texte de CHAQUE nœud dans `title` est retirée le
        // 2026-11-13. L'état plié/déplié est persisté par le plugin 'state' ; quand il a fini de
        // restaurer l'arbre, on force l'expansion de l'app courante (sans toucher la section
        // utilisateur) — quand la sienne est prête, pas à chaque section.
        $(treeContainer).on('state_ready.jstree', function() {
            if (own.get_node('section_apps')) autoExpandCurrentAppFolder();
        });
        $(treeContainer).on('state_ready.jstree refresh.jstree', () => hasRead(own));

        // Handle internal move (drag & drop within tree)
        $(treeContainer).on('move_node.jstree', handleMoveNode);
    }

    function bindVakataDrag() {
        // Handle vakata dnd events for external drops
        // vakata.dnd doesn't use native HTML5 drag events, so we need to track the dragged data globally
        $(document).on('dnd_start.vakata', function(e, data) {
            console.log('[FileManager DND] dnd_start event fired', data);
            // Store the dragged node data globally for external drops.
            // On capture TOUS les fichiers sélectionnés (pas seulement le 1er) →
            // un drag multi-fichiers vers une app peut être consolidé en batch.
            if (data.data && data.data.nodes && data.data.nodes.length > 0) {
                // jstree ne met souvent que le nœud SAISI dans data.data.nodes.
                // Si ce nœud fait partie d'une multi-sélection, on glisse TOUTE la
                // sélection → drag multi-fichiers depuis l'arbre fonctionne.
                let nodeIds = data.data.nodes;
                try {
                    const sel = tree.get_selected();
                    if (sel && sel.length > 1 && nodeIds.some(function (id) { return sel.indexOf(id) !== -1; })) {
                        nodeIds = sel;
                    }
                } catch (e) { /* garder data.data.nodes */ }

                const files = [];
                nodeIds.forEach(function (nodeId) {
                    const node = tree.get_node(nodeId);
                    if (node && node.type === 'file' && node.data?.path) {
                        files.push({
                            path: node.data.path,
                            // Un asset porte le nom que sa médiathèque lui donne, souvent sans extension : une
                            // zone de dépôt juge celui du FICHIER.
                            name: node.data.asset ? node.data.path.split('/').pop() : node.text,
                            mime: node.data.mime || 'application/octet-stream',
                            asset: node.data.asset,
                        });
                    }
                });
                if (files.length) {
                    // path/name/mime = 1er fichier (rétrocompat avec le code existant)
                    window._fileManagerDragData = Object.assign({ files: files }, files[0]);
                    console.log('[FileManager DND] Stored drag data:', files.length, 'fichier(s)');
                }
            }
        });
        $(document).on('dnd_stop.vakata', function(e, data) {
            console.log('[FileManager DND] dnd_stop event fired', data);
            // Clear the drag data after a delay (to allow drop handlers to read it and perform imports)
            setTimeout(function() {
                window._fileManagerDragData = null;
            }, 500);
        });
    }

    // « ENVOYER VERS… » — plus AUCUN calcul de destinations ici (2026-09-14).
    //
    // L'arbre croisait `WAMA_APP_CATALOG` (ce qu'une app ACCEPTE) et `WAMA_FILEMANAGER_IMPORTERS`
    // (ce que le serveur sait REMPLIR) chez le client, pendant que la card demandait les siennes au
    // serveur (`common/services/send_to.py`) : deux dérivations des mêmes conditions — et celle-ci
    // ne vérifiait pas l'ACCÈS à l'app. Le sous-menu interroge désormais le MÊME résolveur
    // (`WamaSendTo.entreesPourChemins` / `entreesPourDossier`). Historique de la leçon qui fonde
    // ces conditions : `WAMA_VERIFICATION §Geste 14` (apps offertes puis refusées, 2026-08-28).

    // ── Converter quick-convert from FileManager ─────────────────────────────

    // Extension → nature : les extensions que le converter ACCEPTE, SERVIES par la page
    // (`format_router.SUPPORTED_CONVERSIONS`, lues aussi par `detect_media_type`) — la table était
    // recopiée ici (« mirrors format_router.py », 2026-11-19).
    const _converterFormats = (config.converterOutputFormats) || {};
    const _extToMediaType = {};
    Object.entries(config.converterInputExtensions || {}).forEach(([type, exts]) => {
        exts.forEach(e => { _extToMediaType[e] = type; });
    });

    // Revoke a running quick-convert job server-side (Celery revoke + cleanup).
    function _converterCancel(jobId) {
        if (!jobId) return;
        const url = (config.converterCancelUrl || '/converter/0/cancel/').replace('/0/', '/' + jobId + '/');
        const fd = new FormData(); fd.append('csrfmiddlewaretoken', csrfToken);
        fetch(url, { method: 'POST', body: fd }).catch(() => {});
    }

    // Quick convert (on-the-fly, no queue): ephemeral job, output written next
    // to the source, inline progress in the modal, row dismissed when delivered.
    function convertFileFromManager(filePath, filename, ext) {
        const mediaType = _extToMediaType[ext.toLowerCase()];
        const outputFormats = mediaType ? (_converterFormats[mediaType] || []) : [];

        const modal       = document.getElementById('converterQuickModal');
        const fmtSel      = document.getElementById('converterQuickFormat');
        const qualityHost = document.getElementById('converterQuickQuality');
        const fnameEl     = document.getElementById('converterQuickFilename');
        const errEl       = document.getElementById('converterQuickError');
        const confirmBtn  = document.getElementById('converterQuickConfirmBtn');
        const progWrap    = document.getElementById('converterQuickProgressWrap');
        const progBar     = document.getElementById('converterQuickProgressBar');
        const progPct     = document.getElementById('converterQuickProgressPct');

        if (!modal || !fmtSel) {
            alert('Convertisseur non disponible (modal manquant).');
            return;
        }

        // Populate format dropdown
        fmtSel.innerHTML = '<option value="">— choisissez —</option>';
        outputFormats.forEach(fmt => {
            const opt = document.createElement('option');
            opt.value = fmt;
            opt.textContent = '.' + fmt.toUpperCase();
            fmtSel.appendChild(opt);
        });

        fnameEl.textContent = filename || filePath;

        // QUALITÉ : le CURSEUR commun du converter (2026-11-19), RENDU par `WamaParams` depuis le
        // schéma que sert converter:api_presets, à sa position de NAISSANCE pour ce compte — comme
        // dans la ⚙ et le volet. Ce que la position POSE (question Fabien 02/09 : « faut-il afficher
        // les paramètres correspondants ? »), c'est le curseur commun qui le dit sous lui
        // (`Param.effect_source`, 2026-11-25 — la même note que la ⚙ et le volet) : la modale avait
        // sa propre ligne d'effet, ses libellés et sa lecture de l'effet. Elle reste rapide : l'app
        // est le lieu du réglage fin.
        const presetsUrl = config.converterPresetsUrl || '/converter/api/presets/';
        function chosenQuality() {
            return (qualityHost && window.WamaParams) ? (WamaParams.read(qualityHost) || {}).quality_intent : '';
        }
        if (qualityHost) qualityHost.innerHTML = '';
        if (qualityHost && mediaType && window.WamaApp && WamaApp.loadScript) {
            const query = '?media_type=' + encodeURIComponent(mediaType || '');
            Promise.all([WamaApp.loadScript(config.paramsScript, () => !!window.WamaParams),
                         fetch(presetsUrl + query, { credentials: 'same-origin' })
                             .then(r => r.ok ? r.json() : null).catch(() => null)])
                .then(([, data]) => {
                    if (!data || !data.schema || !window.WamaParams) return;
                    WamaParams.render(qualityHost, data.schema, { context: 'item', values: data.values || {} });
                })
                .catch(() => {});
        }
        errEl.style.display = 'none';
        errEl.textContent   = '';
        if (progWrap) progWrap.style.display = 'none';
        if (progBar)  progBar.style.width = '0%';
        if (progPct)  progPct.textContent = '0%';
        // Clean state from any previous use of the (reused) modal.
        if (modal._poller) { modal._poller.stopAll(); modal._poller = null; }
        modal._activeJobId = null;

        const setProgress = (pct) => {
            if (progWrap) progWrap.style.display = '';
            if (progBar)  progBar.style.width = pct + '%';
            if (progPct)  progPct.textContent = pct + '%';
        };

        const STALL_TICKS = 20;  // ~20 réponses (≥ 20 s) without progress → assume worker down

        function stopPolling() {
            if (modal._poller) { modal._poller.stopAll(); modal._poller = null; }
        }

        // Poll the ephemeral job status until SUCCESS/FAILURE (with stall guard) — boucle COMMUNE
        // `WamaApp.Poller` (2026-10-13 : c'était un `setInterval` local à la seconde, qui relançait
        // sans attendre la réponse et tournait en onglet caché). Les tours se comptent aux
        // RÉPONSES : un serveur lent ne fait plus déclarer le worker muet.
        // modal._activeJobId tracks the job still needing cancellation if closed.
        function pollStatus(jobId, fmt) {
            modal._activeJobId = jobId;
            const statusUrl  = (config.converterStatusUrl  || '/converter/0/status/').replace('/0/', '/' + jobId + '/');
            const dismissUrl = (config.converterDismissUrl || '/converter/0/dismiss/').replace('/0/', '/' + jobId + '/');
            let ticks = 0;
            stopPolling();
            modal._poller = new WamaApp.Poller({
                urlTemplate: () => statusUrl,
                interval: 1000,
                maxFails: Infinity,
                onError: () => { /* keep polling */ },
                onData: (_jobId, s) => {
                    ticks++;
                    setProgress(s.progress || 0);
                    // L'état COMMUN de l'élément (`make_progress_views`, depuis le 2026-10-03 :
                    // SUCCESS / FAILURE / RUNNING…), lu par la brique commune (2026-11-19). La modale
                    // attendait `DONE` / `ERROR`, retirés du vocabulaire le 2026-09-18 : une
                    // conversion réussie ne se terminait jamais à l'écran (ni toast, ni libération
                    // de la ligne éphémère), et la fermer ANNULAIT une conversion déjà faite.
                    const state = WamaApp.normalizeStatus(s.status);

                    // Stall guard: still RUNNING at 0% after STALL_TICKS → worker likely down.
                    if (state === 'RUNNING' && (s.progress || 0) === 0 && ticks >= STALL_TICKS) {
                        stopPolling();
                        _converterCancel(jobId);     // revoke the zombie so it won't run later
                        modal._activeJobId = null;
                        errEl.textContent = "Le worker ne répond pas (Celery arrêté ?). Réessayez.";
                        errEl.style.display = '';
                        if (progWrap) progWrap.style.display = 'none';
                        resetBtn();
                        return;
                    }

                    if (state === 'SUCCESS') {
                        stopPolling();
                        modal._activeJobId = null;
                        setProgress(100);
                        refreshParentOfPath(filePath);
                        showToast(`Converti → .${fmt.toUpperCase()} : ${s.output_filename || ''}`, 'success');
                        const fd = new FormData(); fd.append('csrfmiddlewaretoken', csrfToken);
                        fetch(dismissUrl, { method: 'POST', body: fd }).catch(() => {});
                        bootstrap.Modal.getInstance(modal).hide();
                    } else if (state === 'FAILURE') {
                        stopPolling();
                        modal._activeJobId = null;
                        errEl.textContent = s.error_message || 'Erreur de conversion';
                        errEl.style.display = '';
                        if (progWrap) progWrap.style.display = 'none';
                        resetBtn();
                    }
                },
            });
            modal._poller.start(jobId);
        }

        // Cancel a still-running job whenever the modal closes (footer Annuler,
        // X, Esc or backdrop). Registered once per modal element.
        if (!modal.dataset.cancelHookBound) {
            modal.dataset.cancelHookBound = '1';
            modal.addEventListener('hide.bs.modal', function() {
                if (modal._poller) { modal._poller.stopAll(); modal._poller = null; }
                if (modal._activeJobId) {
                    _converterCancel(modal._activeJobId);
                    modal._activeJobId = null;
                }
            });
        }

        // Wire confirm button (clone to drop previous listeners)
        const oldBtn = confirmBtn.cloneNode(true);
        confirmBtn.parentNode.replaceChild(oldBtn, confirmBtn);
        const newBtn = document.getElementById('converterQuickConfirmBtn');
        function resetBtn() {
            newBtn.disabled = false;
            newBtn.innerHTML = '<i class="fas fa-exchange-alt"></i> Convertir';
        }
        newBtn.addEventListener('click', async function() {
            const fmt = fmtSel.value;
            if (!fmt) {
                errEl.textContent = 'Choisissez un format de sortie.';
                errEl.style.display = '';
                return;
            }
            newBtn.disabled = true;
            newBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i>';
            errEl.style.display = 'none';

            try {
                const fd = new FormData();
                fd.append('csrfmiddlewaretoken', csrfToken);
                fd.append('file_path', filePath);
                fd.append('output_format', fmt);
                const quality = chosenQuality();
                if (quality !== undefined && quality !== null && quality !== '') fd.append('quality_intent', quality);
                const resp = await fetch(config.converterQuickUrl || '/converter/quick/', {
                    method: 'POST',
                    body: fd,
                });
                const data = await resp.json();
                if (!resp.ok || data.error) {
                    errEl.textContent = data.error || 'Erreur conversion';
                    errEl.style.display = '';
                    resetBtn();
                    return;
                }
                // Job started — show progress and poll until done. `id` : le contrat COMMUN des vues
                // d'ajout (la vue le rend depuis le 2026-08-22, `eedb84465`) ; ce code lisait
                // encore `job_id`, et suivait `/converter/undefined/status/` (2026-11-19).
                setProgress(data.progress || 1);
                pollStatus(data.id, fmt);
            } catch(err) {
                errEl.textContent = 'Erreur réseau : ' + err.message;
                errEl.style.display = '';
                resetBtn();
            }
        });

        new bootstrap.Modal(modal).show();
    }

    // Refresh the jstree node that contains the given file path so a newly
    // created sibling file becomes visible.
    function refreshParentOfPath(filePath) {
        try {
            const parentPath = filePath.replace(/\/[^/]+$/, '');
            // Find a node whose data.path matches the parent dir; refresh it.
            for (const jst of trees) {
                for (const n of jst.get_json('#', { flat: true })) {
                    const full = jst.get_node(n.id);
                    if (full && full.data && full.data.path === parentPath) {
                        jst.refresh_node(n.id);
                        return;
                    }
                }
            }
            tree.refresh();  // fallback: full refresh
        } catch (_) { /* non-fatal */ }
    }

    // ── Clic droit : le menu COMMUN de WAMA (2026-09-14) ────────────────────────────────────
    //
    // Le menu de l'arbre était le `vakata-context` de jsTree, rhabillé par des `!important`
    // dans `filemanager.css` : un composant tiers qui ne pouvait pas ressembler au menu des
    // cards (`wama-card-menu.js`, 2026-09-08 — qui annonçait déjà cette migration). L'arbre
    // délègue désormais son clic droit à `WamaCardMenu.ouvrir` : même rendu et mêmes gestes
    // que sur une card (sous-menus en cascade au survol ou au clic, titre « N éléments
    // sélectionnés », clavier, fermeture par Échap ou par un geste de l'utilisateur hors du menu
    // — jamais par un simple défilement).
    //
    // ⚠ DEUX cibles, pas une. Le plugin `wholerow` peint la ligne par-dessus l'ancre et ne
    // RELAIE le clic droit vers elle que si le plugin `contextmenu` est chargé
    // (`this._data.contextmenu`, jstree.min.js) : écouter la seule ancre laisserait mort un
    // clic droit posé sur la marge de la ligne.
    function bindContextMenu(container) {
        $(container).on('contextmenu', '.jstree-anchor, .jstree-wholerow', function (ev) {
            const nodeEl = ev.currentTarget.closest('.jstree-node');
            const node = nodeEl ? tree.get_node(nodeEl.id) : null;
            if (!node) return;
            ev.preventDefault();
            if (!window.WamaCardMenu) {
                console.error('[FileManager] WamaCardMenu absent : menu contextuel indisponible');
                return;
            }
            // Même règle que l'ancien plugin (`select_node: true`) : un clic droit HORS de la
            // sélection la remplace par le nœud visé ; DANS la sélection, il la conserve.
            if (!tree.is_selected(node)) tree.activate_node(node, ev);
            const entries = toCardMenuEntries(contextMenuItems(node));
            if (!entries.length) return;
            let x = ev.clientX, y = ev.clientY;
            if (!x && !y) {   // touche « menu » du clavier : pas de pointeur, on ancre au nœud
                const r = (nodeEl.querySelector('.jstree-anchor') || nodeEl).getBoundingClientRect();
                x = r.left; y = r.bottom;
            }
            const n = tree.get_selected().length;
            WamaCardMenu.ouvrir(x, y, entries, n > 1 ? n + ' éléments sélectionnés' : null);
        });
    }

    // Les nœuds décrivent toujours leurs actions dans l'ancien format d'entrée (`label`, `icon`,
    // `action`, `_class`, `separator_before`, `submenu`) : la logique PAR NŒUD de
    // `contextMenuItems` n'a pas bougé d'une ligne à la migration. Seule sa TRADUCTION vers les
    // entrées de la brique commune est neuve — un seul endroit, donc un seul où elle peut dériver.
    function toCardMenuEntries(items) {
        const entries = [];
        Object.keys(items || {}).forEach(function (key) {
            const it = items[key];
            if (!it) return;
            const entry = {
                icone: it.icon || 'fa fa-circle',
                libelle: it.label,
                danger: /danger/.test(it._class || ''),
            };
            if (typeof it.charger === 'function' && it.differe) {
                // GROUPE DIFFÉRÉ au niveau du menu (2026-09-18) : la brique rend « Recherche… »
                // à sa place, puis les entrées obtenues — ou rien, si la liste est vide.
                entry.chargement = true;
                entry.charger = it.charger;
            } else if (typeof it.charger === 'function') {
                // Sous-menu DIFFÉRÉ (résolu au serveur) : la brique l'ouvre sur « Recherche… »
                // puis le remplit, et DIT une liste vide au lieu d'un sous-menu creux.
                entry.sous = [{ chargement: true }];
                entry.charger = it.charger;
                entry.videLibelle = it.videLibelle;
            } else if (it.submenu) {
                entry.sous = toCardMenuEntries(it.submenu);
                if (!entry.sous.length) return;   // un sous-menu vide ne s'offre pas
            } else {
                entry.agir = it.action;
            }
            if (it.separator_before && entries.length) entries.push({ separateur: true });
            entries.push(entry);
        });
        return entries;
    }

    function contextMenuItems(node) {
        console.log('[FileManager] Context menu requested for node:', node.id, 'type:', node.type);

        // Mount root node — its option (the results beside the files) and "Démonter"
        if (node.type === 'mount') {
            const placing = !!(node.data && node.data.place_outputs);
            return {
                placeOutputs: {
                    label: placing ? 'Ne plus déposer les résultats à côté des fichiers'
                                   : 'Déposer les résultats à côté des fichiers',
                    icon: placing ? 'fa fa-toggle-on text-success' : 'fa fa-toggle-off',
                    action: function() { placeOutputs(node, !placing); }
                },
                unmount: {
                    label: 'Démonter',
                    icon: 'fa fa-unlink',
                    action: function() { unmountFolder(node); },
                    _class: 'context-menu-danger'
                }
            };
        }

        // Return false to disable context menu for nodes without a type
        if (!node.type || (node.type !== 'file' && !isFolder(node))) {
            return false;
        }

        const items = {};
        const nodePath = node.data && node.data.path;
        const isMount = !!(nodePath && nodePath.startsWith('mounts/'));
        // Un fichier de la MÉDIATHÈQUE se lit et s'envoie d'ici ; il se renomme et se retire chez elle.
        const kept = !!(node.data && node.data.asset);

        // Multi-selection: get all selected nodes
        const selectedNodes = tree.get_selected(true);
        const isMultiSelect = selectedNodes.length > 1;

        if (node.type === 'file') {
            items.preview = {
                label: 'Aperçu',
                icon: 'fa fa-eye',
                action: function() { previewFile(node); }
            };
            items.download = {
                label: 'Télécharger',
                icon: 'fa fa-download',
                action: function() { downloadFile(node); }
            };
            items.info = {
                label: 'Informations',
                icon: 'fa fa-info-circle',
                action: function() { showFileInfo(node); }
            };

            const filePath = node.data && node.data.path;
            const ext = filePath ? filePath.split('.').pop().toLowerCase() : '';

            // "Conversion rapide" — action mono-fichier uniquement.
            if (!isMultiSelect && !kept && filePath && _extToMediaType[ext]) {
                items.quickConvert = {
                    label: 'Conversion rapide',
                    icon: 'fa fa-exchange-alt',
                    separator_before: true,
                    action: function() { convertFileFromManager(filePath, node.text, ext); }
                };
            }

            // "Envoyer vers…" — UN SEUL bouton, contextuel à la sélection, résolu au SERVEUR
            // (`WamaSendTo`, même résolveur que les cards, 2026-09-14) :
            //   • 1 fichier  → envoi simple
            //   • N fichiers → envoi groupé ; chaque app DIT combien de fichiers elle en prend
            const cheminsEnvoyables = isMultiSelect
                ? selectedNodes.filter(n => n.type === 'file').map(n => n.data && n.data.path).filter(Boolean)
                : (filePath ? [filePath] : []);
            if (cheminsEnvoyables.length && window.WamaSendTo) {
                items.sendTo = {
                    label: isMultiSelect ? `Envoyer ${cheminsEnvoyables.length} fichier(s) vers…`
                                         : 'Envoyer vers…',
                    icon: 'fa fa-share-square',
                    separator_before: true,
                    charger: () => WamaSendTo.entreesPourChemins(cheminsEnvoyables),
                    videLibelle: 'Aucune app ne prend ce format',
                };
            }

            // LES GESTES D'ÉLÉMENT du menu « … » des cards — Partager…, Ajouter à la
            // médiathèque…, Ajouter au RAG (2026-09-18, demande de Fabien : « les options des
            // "…" au filemanager, en réutilisant l'existant »). Un fichier de l'arbre n'est pas un
            // élément : c'est le serveur qui dit de quel élément il est la SORTIE (inverse du
            // résolveur « Envoyer vers »), et les entrées sont alors EXACTEMENT celles de la card
            // (`WamaCardMenu.entreesPourChemin` → `entreesPourElement`) — zéro entrée écrite ici.
            // Différé : le menu s'ouvre tout de suite, la ligne « Recherche… » se remplace.
            // Depuis le 2026-10-14 (demande de Fabien : « ajouter des fichiers au RAG depuis le
            // filemanager »), un fichier qui n'est la sortie de RIEN — dépôt temporaire, entrée
            // d'app, dossier connecté — reçoit aussi « Ajouter au RAG », sur le fichier lui-même,
            // et une sélection de N fichiers « Ajouter N fichiers au RAG ». Toujours zéro entrée
            // écrite ici : la brique décide (`WamaCardMenu.entreesPourChemins`), y compris de ne
            // pas interroger le serveur pour un dépôt temporaire ou un montage.
            if (cheminsEnvoyables.length && window.WamaCardMenu && WamaCardMenu.entreesPourChemins) {
                items.element = {
                    separator_before: true,
                    differe: true,
                    charger: () => WamaCardMenu.entreesPourChemins(cheminsEnvoyables, node.text),
                };
            }

            if (!isMount && !kept) {
                items.rename = {
                    label: 'Renommer',
                    icon: 'fa fa-edit',
                    separator_before: true,
                    action: function() { renameFile(node); }
                };
                items.delete = {
                    label: 'Supprimer',
                    icon: 'fa fa-trash',
                    action: function() { deleteFile(node); },
                    _class: 'context-menu-danger'
                };
            }

            // "Nouveau dossier ici" — create at temp root level (files live in temp folder)
            if (!isMount && !kept) items.mkdir = {
                label: 'Nouveau dossier ici',
                icon: 'fa fa-folder-plus',
                separator_before: true,
                action: function() {
                    const name = prompt('Nom du nouveau dossier :');
                    if (!name || !name.trim()) return;
                    mkdirFolder(name.trim(), '')
                        .then(result => {
                            if (result.success) {
                                showToast(`Dossier "${name.trim()}" créé`, 'success');
                                refreshTree();
                            } else {
                                showToast(result.error || 'Erreur création dossier', 'danger');
                            }
                        })
                        .catch(err => showToast(`Erreur : ${err.message}`, 'danger'));
                },
            };

        } else if (isFolder(node)) {
            const opens = node.original && node.original.opens;
            if (opens) Object.assign(items, openEntries(opens));
            items.refresh = {
                label: 'Actualiser',
                separator_before: !!opens,
                icon: 'fa fa-sync',
                action: function() { refreshTree(); }
            };
            items.expand = {
                label: 'Tout déplier',
                icon: 'fa fa-folder-open',
                action: function() { tree.open_all(node); }
            };
            items.collapse = {
                label: 'Tout replier',
                icon: 'fa fa-folder',
                action: function() { tree.close_all(node); }
            };

            // "Envoyer dossier vers…" — destinations résolues au SERVEUR (`WamaSendTo`, 2026-09-14).
            // L'expansion RÉCURSIVE et le filtre d'extensions restent à l'import (2026-08-13) :
            // l'ancienne collecte `children_d` lisait un arbre jstree PARESSEUX — un dossier jamais
            // déplié n'envoyait que ses nœuds déjà chargés. « Aucun fichier compatible » est dit à
            // l'envoi, et un événement `wama:fileimported` part par fichier reçu.
            const folderPath = node.data && node.data.path;
            if (folderPath && window.WamaSendTo) {
                items.sendFolderTo = {
                    label: 'Envoyer dossier vers…',
                    icon: 'fa fa-share-square',
                    separator_before: true,
                    charger: () => WamaSendTo.entreesPourDossier(folderPath),
                    videLibelle: 'Aucune app ne sait recevoir un dossier',
                };
            }

            // "Nouveau dossier" — create subfolder inside this folder (only in temp)
            const folderPathForMkdir = node.data && node.data.path;
            const isInTemp = folderPathForMkdir && folderPathForMkdir.includes('/temp');
            if (isInTemp) {
                // Determine the relative path within temp to use as parent
                // folderPath format: users/{id}/temp[/subpath]
                let parentRelPath = '';
                if (folderPathForMkdir) {
                    const tempMarker = '/temp/';
                    const idx = folderPathForMkdir.indexOf(tempMarker);
                    if (idx !== -1) {
                        parentRelPath = folderPathForMkdir.slice(idx + tempMarker.length);
                    }
                    // else it IS the temp root, parentRelPath stays ''
                }
                items.mkdir = {
                    label: 'Nouveau dossier',
                    icon: 'fa fa-folder-plus',
                    action: function() {
                        const name = prompt('Nom du nouveau dossier :');
                        if (!name || !name.trim()) return;
                        mkdirFolder(name.trim(), parentRelPath)
                            .then(result => {
                                if (result.success) {
                                    showToast(`Dossier "${name.trim()}" créé`, 'success');
                                    refreshTree();
                                } else {
                                    showToast(result.error || 'Erreur création dossier', 'danger');
                                }
                            })
                            .catch(err => showToast(`Erreur : ${err.message}`, 'danger'));
                    },
                };
            }

            if (!isMount) {
                items.deleteAll = {
                    label: 'Vider le dossier',
                    icon: 'fa fa-trash',
                    separator_before: true,
                    action: function() { deleteAllInFolder(node); },
                    _class: 'context-menu-danger'
                };
            }
        }

        return items;
    }

    function handleDoubleClick(e) {
        const node = tree.get_node(e.target);
        if (node && node.type === 'file') {
            previewFile(node);
        }
    }

    async function handleMoveNode(e, data) {
        const node = data.node;
        const newParent = data.parent;
        const oldParent = data.old_parent;
        const isFolder = node.type === 'folder';

        // If same parent, no need to move on server
        if (newParent === oldParent) return;

        const sourcePath = node.data?.path;
        if (!sourcePath) {
            console.error('[FileManager] No source path for move');
            refreshTree();
            return;
        }

        // Get destination folder path
        const destPath = tree.get_node(newParent)?.data?.path;

        if (!destPath) {
            console.error('[FileManager] No destination path for move');
            refreshTree();
            return;
        }

        console.log('[FileManager] Moving', isFolder ? 'folder' : 'file', sourcePath, 'to', destPath);

        try {
            const response = await fetch(config.apiMoveUrl || '/filemanager/api/move/', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': csrfToken
                },
                body: JSON.stringify({
                    source: sourcePath,
                    destination: destPath
                })
            });

            const result = await response.json();

            if (result.moved) {
                const message = isFolder ? 'Dossier déplacé' : 'Fichier déplacé';
                showToast(message, 'success');

                // Update node data with new path
                node.data.path = result.new_path;

                // If it's a folder, we need to update all children paths
                if (isFolder && node.children_d && node.children_d.length > 0) {
                    const oldPrefix = sourcePath;
                    const newPrefix = result.new_path;
                    updateChildrenPaths(node, oldPrefix, newPrefix);
                }
            } else {
                showToast(result.error || 'Erreur lors du déplacement', 'danger');
                refreshTree();
            }
        } catch (error) {
            console.error('[FileManager] Move error:', error);
            showToast('Erreur lors du déplacement', 'danger');
            refreshTree();
        }
    }

    function updateChildrenPaths(parentNode, oldPrefix, newPrefix) {
        // Recursively update paths of all children
        if (!parentNode.children_d) return;

        parentNode.children_d.forEach(childId => {
            const childNode = tree.get_node(childId);
            if (childNode && childNode.data && childNode.data.path) {
                const oldPath = childNode.data.path;
                if (oldPath.startsWith(oldPrefix)) {
                    childNode.data.path = oldPath.replace(oldPrefix, newPrefix);
                    console.log('[FileManager] Updated child path:', oldPath, '->', childNode.data.path);
                }
            }
        });
    }

    function handleTreeLoaded() {
        console.log('FileManager tree loaded');
        // L'état plié/déplié est restauré par le plugin 'state' (event
        // state_ready, qui déclenche aussi autoExpandCurrentAppFolder).
    }

    function handleTreeRefreshed() {
        console.log('FileManager tree refreshed');

        // Le plugin 'state' restaure l'ouverture après refresh (state_ready) ;
        // on garde un filet pour l'app courante.
        setTimeout(() => {
            autoExpandCurrentAppFolder();
        }, 100);
    }

    function autoExpandCurrentAppFolder() {
        // Get current app from URL pathname (e.g., /anonymizer/ -> anonymizer)
        const pathParts = window.location.pathname.split('/').filter(p => p);
        let currentApp = pathParts[0];

        // Handle WAMA Lab apps with nested URL structure (e.g., /lab/face-analyzer/)
        if (currentApp === 'lab' && pathParts.length > 1) {
            // Convert URL format (face-analyzer) to folder ID format (face_analyzer)
            currentApp = pathParts[1].replace(/-/g, '_');
        }

        // Les nœuds d'app et de monde sont MARQUÉS par le serveur (`app_node`, `world_node`,
        // portés par `node.original`) et le nœud d'une app a pour identifiant l'identifiant de
        // l'app. Cette fonction tenait jusqu'au 2026-10-02 sa propre table app → nœuds, qui
        // avait déjà divergé de l'arbre (dossiers de l'enhancer, galerie de l'avatarizer).
        const sectionApps = tree.get_node('section_apps');
        if (!sectionApps) return;
        const currentNode = tree.get_node(currentApp);
        const isCurrent = !!(currentNode && currentNode.original && currentNode.original.app_node);
        // Ancêtres du nœud courant : la section, et le dossier de son monde s'il en a un.
        const keepOpen = isCurrent ? [currentNode.id].concat(currentNode.parents || []) : [];

        // Refermer les autres apps et les mondes qui ne contiennent pas l'app courante.
        (sectionApps.children_d || []).forEach(nodeId => {
            if (keepOpen.indexOf(nodeId) !== -1) return;
            const node = tree.get_node(nodeId);
            const marked = node && node.original && (node.original.app_node || node.original.world_node);
            if (marked && tree.is_open(node)) tree.close_node(node);
        });

        if (!isCurrent) return;
        console.log(`FileManager: Auto-expanding ${currentApp} folders`);

        // Ouvrir du plus haut au plus bas : la section (repliée par défaut), le monde, l'app,
        // puis ses dossiers.
        (currentNode.parents || []).slice().reverse().forEach(parentId => {
            if (parentId !== '#') tree.open_node(parentId);
        });
        tree.open_node(currentNode);
        (currentNode.children || []).forEach(childId => tree.open_node(childId));
    }

    let _refreshTimer = null;
    function refreshTree() {
        // Debounce : des événements rapprochés (media:processed émis à CHAQUE
        // tâche terminée pendant un batch) déclenchaient autant de tree.refresh()
        // complets — chacun rechargeant le squelette + relançant le lazy-load de
        // tous les dossiers ouverts → plusieurs secondes de latence. On coalesce.
        clearTimeout(_refreshTimer);
        _refreshTimer = setTimeout(function () {
            tree.refresh();
        }, 600);
    }

    // === FILE OPERATIONS ===

    function previewFile(node) {
        const path = node.data?.path;
        if (!path) return;

        // Store current node and find siblings for navigation
        currentPreviewNode = node;
        updatePreviewSiblings(node);

        fetchFilePreview(path)
            .then(data => {
                if (data.url || typeof data.content === 'string') {
                    // La visionneuse COMMUNE et SA navigation (2026-10-13) : la séquence est celle
                    // des fichiers du dossier, chargés à la demande. Le gestionnaire avait son propre
                    // écouteur de flèches, actif même quand la visionneuse montrait une CARD : une
                    // flèche y affichait alors un fichier de ce dossier.
                    const P = window.WamaMediaPreview;
                    if (P && P.openSequence && previewSiblings.length > 1) {
                        P.openSequence({
                            count: previewSiblings.length, index: previewIndex, data: data,
                            load: i => fetchFilePreview(previewSiblings[i].data.path),
                            onMove: i => { previewIndex = i; currentPreviewNode = previewSiblings[i]; },
                        });
                    } else if (typeof window.showPreviewModal === 'function') {
                        window.showPreviewModal(data);
                    }
                } else {
                    showToast('Aperçu non disponible pour ce type de fichier', 'warning');
                }
            })
            .catch(err => {
                console.error('Preview error:', err);
                showToast('Erreur lors du chargement de l\'aperçu', 'danger');
            });
    }

    /** L'aperçu d'un fichier de l'arbre (`api_preview`, la fabrique de face commune `file_face`). */
    function fetchFilePreview(path) {
        return fetch(`${config.apiPreviewUrl || '/filemanager/api/preview/'}?path=${encodeURIComponent(path)}`)
            .then(res => res.json());
    }

    function updatePreviewSiblings(node) {
        // Get parent node to find siblings
        const parentId = node.parent;
        if (!parentId) {
            previewSiblings = [node];
            previewIndex = 0;
            return;
        }

        const parentNode = tree.get_node(parentId);
        if (!parentNode || !parentNode.children) {
            previewSiblings = [node];
            previewIndex = 0;
            return;
        }

        // Get all file siblings (not folders) that are previewable
        previewSiblings = parentNode.children
            .map(childId => tree.get_node(childId))
            .filter(child => child && child.type === 'file' && isPreviewable(child));

        // Find current index
        previewIndex = previewSiblings.findIndex(s => s.id === node.id);
        if (previewIndex === -1) {
            previewSiblings = [node];
            previewIndex = 0;
        }

        console.log(`[FileManager] Preview navigation: ${previewIndex + 1}/${previewSiblings.length} files`);
    }

    function isPreviewable(node) {
        // Check if file extension is previewable
        const name = (node.data && node.data.path) || node.text || '';     // un média gardé porte un nom sans extension
        const ext = name.split('.').pop()?.toLowerCase();
        const previewableExts = [
            // Images
            'jpg', 'jpeg', 'png', 'gif', 'webp', 'svg', 'bmp', 'ico',
            // Videos
            'mp4', 'webm', 'mov', 'avi', 'mkv', 'wmv', 'flv',
            // Audio
            'mp3', 'wav', 'ogg', 'flac', 'm4a', 'aac',
            // Documents
            'pdf',
            // Text
            'txt', 'md', 'json', 'xml', 'csv', 'log', 'py', 'js', 'css', 'html', 'yml', 'yaml'
        ];
        return previewableExts.includes(ext);
    }

    function downloadFile(node) {
        const path = node.data?.path;
        if (!path) return;

        const downloadUrl = `${config.apiDownloadUrl || '/filemanager/api/download/'}${path}`;
        window.location.href = downloadUrl;
    }

    function showFileInfo(node) {
        const path = node.data?.path;
        if (!path) return;

        fetch(`${config.apiInfoUrl || '/filemanager/api/info/'}?path=${encodeURIComponent(path)}`)
            .then(res => res.json())
            .then(data => {
                if (data.error) {
                    showToast(data.error, 'danger');
                    return;
                }
                showInfoModal(data);
            })
            .catch(err => {
                console.error('Info error:', err);
                showToast('Erreur lors du chargement des informations', 'danger');
            });
    }

    function renameFile(node) {
        const path = node.data?.path;
        const currentName = node.text;
        if (!path) return;

        const newName = prompt('Nouveau nom:', currentName);
        if (!newName || newName === currentName) return;

        fetch(config.apiRenameUrl || '/filemanager/api/rename/', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrfToken
            },
            body: JSON.stringify({ path: path, new_name: newName })
        })
            .then(res => res.json())
            .then(data => {
                if (data.renamed) {
                    showToast('Fichier renommé avec succès', 'success');
                    refreshTree();
                } else {
                    showToast(data.error || 'Erreur lors du renommage', 'danger');
                }
            })
            .catch(err => {
                console.error('Rename error:', err);
                showToast('Erreur lors du renommage', 'danger');
            });
    }

    /** Copier (ou non) les résultats des cards auprès des fichiers de ce dossier connecté. */
    function placeOutputs(node, enabled) {
        const mountId = node.data && node.data.mount_id;
        if (!mountId) return;
        fetch(`${config.apiMountDeleteUrl}${mountId}/place-outputs/`, {
            method: 'POST',
            headers: { 'X-CSRFToken': csrfToken, 'Content-Type': 'application/json' },
            body: JSON.stringify({ enabled: enabled })
        })
            .then(res => res.json())
            .then(data => {
                if (!data.success) { showToast(data.error || 'Erreur', 'danger'); return; }
                node.data.place_outputs = data.place_outputs;
                showToast(data.place_outputs
                    ? `Les résultats des fichiers de « ${node.text} » seront aussi déposés à côté d'eux. `
                      + 'WAMA ne gardera plus de copie de ces fichiers : laissez le dossier connecté.'
                    : `Les résultats ne sont plus déposés dans « ${node.text} »`, 'success');
            })
            .catch(err => showToast(`Erreur : ${err.message}`, 'danger'));
    }

    function unmountFolder(node) {
        const mountId = node.data && node.data.mount_id;
        if (!mountId) return;
        // Une card déposée relit son entrée dans ce dossier (common/services/light_inputs.py).
        const held = node.data.place_outputs
            ? "\nLes cards nées de ses fichiers ne montreront plus leur entrée tant qu'il n'est pas reconnecté." : '';
        if (!confirm(`Démonter "${node.text}" ?\nLes fichiers ne seront pas supprimés.${held}`)) return;

        fetch(`${config.apiMountDeleteUrl}${mountId}/delete/`, {
            method: 'POST',
            headers: { 'X-CSRFToken': csrfToken }
        })
            .then(res => res.json())
            .then(data => {
                if (data.success) {
                    showToast(`Dossier "${node.text}" démonté`, 'success');
                    tree.delete_node(node);
                } else {
                    showToast(data.error || 'Erreur lors du démontage', 'danger');
                }
            })
            .catch(err => showToast(`Erreur : ${err.message}`, 'danger'));
    }

    // ── Mount — connecteur de dossier (aucune copie de fichiers) ────────────
    const mountModalEl   = document.getElementById('mountModal');
    const mountPathInput = document.getElementById('mountPathInput');
    const mountPathStatus= document.getElementById('mountPathStatus');
    const mountNameInput = document.getElementById('mountNameInput');
    const mountSaveBtn   = document.getElementById('mountSaveBtn');
    let _mountModal      = null;
    let _mountValidateTimer = null;
    // Le bouton « Connecter » : chemin vérifié, aucune connexion par le navigateur en cours, et
    // — quand le stockage en offre une — la voie « identifiants » choisie (dépliée). Les deux
    // voies lancées ensemble enregistraient deux fois le même dossier (vécu le 2026-10-12).
    let _pathReady = false;
    let _browserFlowActive = false;

    if (mountModalEl && window.WamaAdditions) WamaAdditions.on('folder', () => {
        if (mountPathInput)  { mountPathInput.value = ''; mountPathInput.classList.remove('is-valid','is-invalid'); }
        if (mountNameInput)  mountNameInput.value = '';
        if (mountPathStatus) mountPathStatus.innerHTML = '';
        _pathReady = false;
        _renderStorage(null);
        _showDeclaredClouds();
        _mountModal = _mountModal || new bootstrap.Modal(mountModalEl);
        _mountModal.show();
        setTimeout(() => mountPathInput?.focus(), 300);
    });

    const mountSmbSection  = document.getElementById('mountSmbSection');
    const mountCredFields  = document.getElementById('mountCredFields');
    const mountCredTitle   = document.getElementById('mountCredTitle');
    const mountCredIcon    = document.getElementById('mountCredIcon');
    // Le TYPE de stockage du dossier saisi, tel que le serveur le décrit (`remote_mounts.
    // storage_form`) : ses champs, l'accès invité, la connexion par le navigateur. Les champs
    // ne sont plus écrits ici : partage réseau, nuage, Google Drive… se déclarent côté serveur
    // (2026-10-11).
    let _mountStorage = null;
    const mountBrowserLogin    = document.getElementById('mountBrowserLogin');
    const mountBrowserLoginBtn = document.getElementById('mountBrowserLoginBtn');
    let _loginPollTimer = null;
    const mountCredDetails = document.getElementById('mountCredDetails');
    const mountCredSummary = document.getElementById('mountCredSummary');

    function _credInputs() {
        return Array.from(mountCredFields?.querySelectorAll('input[data-field]') || []);
    }

    function _refreshSaveBtn() {
        if (!mountSaveBtn) return;
        const typedChosen = !_mountStorage?.browser_login || !!mountCredDetails?.open;
        mountSaveBtn.disabled = !_pathReady || _browserFlowActive || !typedChosen;
    }

    function _setBrowserFlowActive(active) {
        _browserFlowActive = active;
        if (mountBrowserLoginBtn) mountBrowserLoginBtn.disabled = active;
        if (active && mountCredDetails) mountCredDetails.open = false;
        _refreshSaveBtn();
    }

    mountCredDetails?.addEventListener('toggle', () => {
        // Pendant une connexion par le navigateur, l'autre voie reste fermée.
        if (_browserFlowActive && mountCredDetails.open) mountCredDetails.open = false;
        _refreshSaveBtn();
    });

    function _renderStorage(storage) {
        // Une valeur déjà saisie survit à une nouvelle vérification du même type de dossier.
        const previous = {};
        const sameType = !!(storage && _mountStorage && storage.type === _mountStorage.type);
        if (sameType) {
            _credInputs().forEach(input => { previous[input.dataset.field] = input.value; });
        }
        _mountStorage = storage;
        if (!storage) {
            if (mountSmbSection) mountSmbSection.style.display = 'none';
            mountCredFields?.replaceChildren();
            _refreshSaveBtn();
            return;
        }
        // Deux voies quand le navigateur en offre une : elle d'abord, les identifiants repliés
        // dessous. Sans elle (partage réseau), les champs sont la seule voie, toujours ouverts.
        const hasFields = (storage.fields || []).length > 0;
        if (mountCredDetails) {
            mountCredDetails.style.display = hasFields ? '' : 'none';
            if (!storage.browser_login) mountCredDetails.open = true;
            else if (!sameType) mountCredDetails.open = false;
        }
        if (mountCredSummary) mountCredSummary.style.display = storage.browser_login ? '' : 'none';
        if (mountCredIcon)  mountCredIcon.className = storage.icon + ' me-1';
        if (mountCredTitle) mountCredTitle.textContent = storage.label;
        mountCredFields?.replaceChildren(...(storage.fields || []).map(field => {
            const input = document.createElement('input');
            input.type = field.secret ? 'password' : 'text';
            input.className = 'form-control form-control-sm border-secondary mb-1';
            input.style.cssText = 'background:#1e2228; color:#dee2e6;';
            input.placeholder = field.label;
            if (field.help) input.title = field.help;
            // Jamais rempli par le navigateur : un même compte peut avoir un identifiant
            // pour le nuage et un autre pour le partage réseau, et WAMA est une seule page
            // pour lui. « new-password » est la seule valeur que Chrome ne remplit pas.
            input.autocomplete = field.secret ? 'new-password' : 'off';
            input.dataset.field = field.name;
            input.dataset.secret = field.secret ? '1' : '';
            input.value = previous[field.name] || field.value || '';
            return input;
        }));
        if (mountBrowserLogin) mountBrowserLogin.style.display = storage.browser_login ? '' : 'none';
        if (mountSmbSection) mountSmbSection.style.display = '';
        _refreshSaveBtn();
    }

    function _mountStatus(cls, icon, text) {
        const span = document.createElement('span');
        span.className = cls;
        span.innerHTML = `<i class="fas ${icon} me-1"></i>`;
        span.appendChild(document.createTextNode(text));
        mountPathStatus.replaceChildren(span);
    }

    // Connexion PAR LE NAVIGATEUR : Nextcloud (Login Flow v2, 2026-10-11) ou OAuth (Google
    // Drive, OneDrive). L'utilisateur accorde l'accès dans un onglet du fournisseur, WAMA reçoit
    // un secret qu'il garde chiffré — rien à copier.
    mountBrowserLoginBtn?.addEventListener('click', () => {
        const rawPath = mountPathInput?.value.trim();
        const name    = mountNameInput?.value.trim();
        const oauth   = _mountStorage?.browser_login === 'oauth';
        if (!name || (!oauth && !rawPath)) { showToast('Adresse et nom requis', 'warning'); return; }
        // L'onglet s'ouvre DANS le clic : ouvert après une requête, le navigateur le bloquerait.
        const tab = window.open('', '_blank');
        if (tab) tab.opener = null;
        _setBrowserFlowActive(true);
        _mountStatus('text-muted', 'fa-spinner fa-spin', 'Ouverture de la page de connexion…');
        const mountsUrl = config.apiMountsUrl || '/filemanager/api/mounts/';
        const start = oauth
            ? { url: mountsUrl + 'oauth/', body: { name, type: _mountStorage.type } }
            : { url: mountsUrl + 'login-flow/', body: { name, local_path: rawPath } };
        fetch(start.url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
            body: JSON.stringify(start.body),
        })
            .then(r => r.json())
            .then(data => {
                if (!data.login_url) {
                    tab?.close();
                    _setBrowserFlowActive(false);
                    _mountStatus('text-danger', 'fa-times', data.error || 'Erreur');
                    return;
                }
                if (tab) tab.location.href = data.login_url;
                else window.open(data.login_url, '_blank', 'noopener');
                // L'accès accordé, le montage prend encore quelques secondes (vérification des
                // identifiants, puis rclone) : le dire, pour qu'on n'aille pas « revalider ».
                _mountStatus('text-info', 'fa-spinner fa-spin',
                    'En attente de votre accord dans l’onglet ouvert. Le dossier est ensuite monté '
                    + '(quelques secondes) : cette fenêtre se fermera seule.');
                _pollBrowserLogin(mountsUrl + 'login-flow/' + encodeURIComponent(data.flow_id) + '/', tab);
            })
            .catch(err => {
                tab?.close();
                _setBrowserFlowActive(false);
                showToast('Erreur : ' + err.message, 'danger');
            });
    });

    function _connectedToast(data) {
        showToast(data.already ? `"${data.name}" est déjà connecté` : `"${data.name}" connecté`,
                  data.already ? 'info' : 'success');
    }

    function _pollBrowserLogin(url, tab) {
        const tick = () => fetch(url, { method: 'POST', headers: { 'X-CSRFToken': csrfToken } })
            .then(r => r.json())
            .then(data => {
                if (data.status === 'pending') {
                    // Fenêtre fermée entre-temps : une requête déjà partie ne relance plus rien.
                    if (_browserFlowActive) _loginPollTimer = setTimeout(tick, 2000);
                    return;
                }
                _setBrowserFlowActive(false);
                try { tab?.close(); } catch (e) { /* onglet déjà fermé */ }
                if (data.success) {
                    _mountModal?.hide();
                    _connectedToast(data);
                    refreshTree();
                } else {
                    _mountStatus('text-danger', 'fa-times', data.error || 'Connexion refusée');
                }
            })
            .catch(() => { if (_browserFlowActive) _loginPollTimer = setTimeout(tick, 4000); });
        _loginPollTimer = setTimeout(tick, 2000);
    }
    // Fenêtre fermée : on cesse d'interroger (la connexion expire seule côté serveur).
    mountModalEl?.addEventListener('hidden.bs.modal', () => {
        clearTimeout(_loginPollTimer);
        _setBrowserFlowActive(false);
    });

    // Les nuages DÉCLARÉS par l'instance (adresse posée par un admin, page Sources externes) :
    // un bouton par nuage remplit l'adresse — l'utilisateur n'a plus qu'à s'identifier. Les
    // stockages à connexion OAuth (client posé par un admin) : un bouton, et rien à saisir.
    function _showDeclaredClouds() {
        const holder = document.getElementById('mountCloudSuggestions');
        if (!holder) return;
        holder.replaceChildren();
        const button = (icon, label, onClick) => {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'btn btn-sm btn-outline-info py-0';
            btn.style.fontSize = '0.75rem';
            btn.innerHTML = `<i class="${icon} me-1"></i>`;
            btn.appendChild(document.createTextNode(label));
            btn.addEventListener('click', onClick);
            holder.appendChild(btn);
        };
        fetch(config.apiMountsUrl || '/filemanager/api/mounts/', { headers: { 'X-CSRFToken': csrfToken } })
            .then(r => r.json())
            .then(data => {
                (data.clouds || []).forEach(cloud => button('fas fa-cloud', cloud.label, () => {
                    mountPathInput.value = cloud.url + '/';
                    clearTimeout(_mountValidateTimer);
                    _checkMountPath(mountPathInput.value);
                }));
                (data.storages || []).forEach(storage => button(storage.icon, storage.label, () => {
                    clearTimeout(_mountValidateTimer);
                    mountPathInput.value = '';
                    _pathReady = false;
                    if (!mountNameInput.value.trim()) mountNameInput.value = storage.label;
                    _renderStorage({ type: storage.key, label: storage.label, icon: storage.icon,
                                     fields: [], guest: false, browser_login: 'oauth' });
                    _mountStatus('text-info', 'fa-right-to-bracket',
                        `${storage.label} : connectez-vous par le navigateur.`);
                }));
            })
            .catch(() => {});
    }

    function _checkMountPath(raw) {
        if (!raw.trim()) {
            mountPathStatus.innerHTML = '';
            _pathReady = false;
            _renderStorage(null);
            return;
        }
        mountPathStatus.innerHTML = '<span class="text-muted"><i class="fas fa-spinner fa-spin me-1"></i></span>';
        const url = (config.apiValidatePathUrl || '/filemanager/api/validate-path/') + '?path=' + encodeURIComponent(raw);
        fetch(url, { headers: { 'X-CSRFToken': csrfToken } })
            .then(r => r.json())
            .then(data => {
                const last = raw.replace(/\\/g,'/').replace(/\/+$/,'').split('/').pop() || raw;
                if (!mountNameInput.value.trim()) mountNameInput.value = data.name || last;

                // Partage réseau ou nuage : les champs du type de stockage (déclarés au serveur).
                _pathReady = true;
                _renderStorage(data.storage || null);
                if (data.is_remote) {
                    _mountStatus('text-info', 'fa-cloud', data.remote_hint || '');
                    return;
                }

                if (data.accessible) {
                    mountPathStatus.innerHTML = `<span class="text-success"><i class="fas fa-check-circle me-1"></i>Accessible</span>`;
                } else if (data.is_smb && data.smb_hint) {
                    _mountStatus('text-info', 'fa-network-wired', data.smb_hint);
                } else {
                    mountPathStatus.innerHTML = `<span class="text-warning"><i class="fas fa-exclamation-triangle me-1"></i>Non accessible — sera disponible quand le partage sera connecté</span>`;
                }
            })
            .catch(() => {
                _pathReady = true;
                _refreshSaveBtn();
            });
    }

    mountPathInput?.addEventListener('input', () => {
        clearTimeout(_mountValidateTimer);
        _pathReady = false;
        _refreshSaveBtn();
        _mountValidateTimer = setTimeout(() => _checkMountPath(mountPathInput.value), 500);
    });
    mountPathInput?.addEventListener('keydown', e => {
        if (e.key === 'Enter') { clearTimeout(_mountValidateTimer); _checkMountPath(mountPathInput.value); }
    });

    mountSaveBtn?.addEventListener('click', () => {
        const rawPath = mountPathInput?.value.trim();
        const name    = mountNameInput?.value.trim();
        if (!name || !rawPath) { showToast('Chemin et nom requis', 'warning'); return; }
        if (_browserFlowActive) return;
        mountSaveBtn.disabled = true;
        if (mountBrowserLoginBtn) mountBrowserLoginBtn.disabled = true;
        const saved = () => {
            if (mountBrowserLoginBtn) mountBrowserLoginBtn.disabled = false;
            _refreshSaveBtn();
        };
        mountPathStatus.innerHTML = '<span class="text-muted"><i class="fas fa-spinner fa-spin me-1"></i>Connexion en cours…</span>';

        // Chaque champ part sous le nom que son type de stockage déclare.
        const body = { name, local_path: rawPath };
        _credInputs().forEach(input => {
            body[input.dataset.field] = input.dataset.secret ? input.value : input.value.trim();
        });

        fetch(config.apiMountsUrl || '/filemanager/api/mounts/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
            body: JSON.stringify(body)
        })
            .then(r => r.json())
            .then(data => {
                saved();
                if (data.success) {
                    _mountModal?.hide();
                    _connectedToast(data);
                    refreshTree();
                } else if (data.needs_auth) {
                    if (mountSmbSection) mountSmbSection.style.display = '';
                    // Deux refus DIFFÉRENTS : rien n'a été envoyé (accès invité refusé), ou
                    // les identifiants envoyés ont été rejetés — le serveur dit lequel.
                    const guestRefused = _mountStorage?.guest && !data.auth_refused;
                    const authText = guestRefused
                        ? 'Ce partage n’accepte pas l’accès invité — renseignez vos identifiants'
                        : (data.error || 'Renseignez l’identifiant et le mot de passe');
                    _mountStatus('text-danger', 'fa-lock', authText);
                    const inputs = _credInputs();
                    (data.auth_refused ? inputs.find(i => i.dataset.secret) : inputs[0])?.focus();
                } else {
                    _mountStatus('text-danger', 'fa-times', data.error || 'Erreur');
                    showToast(data.error || 'Erreur', 'danger');
                }
            })
            .catch(err => {
                saved();
                showToast('Erreur : ' + err.message, 'danger');
            });
    });

    // Suppression en deux temps quand des cards utilisent le(s) fichier(s) : le serveur répond
    // `{in_use, count, message}` — en 200, parce que demander confirmation est le déroulement
    // NORMAL du geste (un statut d'erreur ferait écrire « Failed to load resource » dans la
    // console, que le filet nocturne surveille). L'utilisateur confirme en connaissance de cause,
    // et la même requête repart avec `confirm: true`. Rend la réponse finale, ou `null` si abandon.
    function postDeletion(url, payload) {
        const send = body => fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
            body: JSON.stringify(body)
        }).then(res => res.json().then(data => ({ status: res.status, data })));
        return send(payload).then(({ status, data }) => {
            if (!data.in_use) return data;
            if (!confirm(`${data.message}\n\nSupprimer quand même ?`)) return null;
            return send(Object.assign({}, payload, { confirm: true })).then(r => r.data);
        });
    }

    function detachedMessage(base, detached) {
        return detached > 0 ? `${base} — ${detached} card(s) à qui redonner un fichier` : base;
    }

    // La question de la page — et, quand des documents du RAG ou des éléments viennent de ce qui va
    // partir, leurs cases « aussi », DÉCOCHÉES (`WAMA_MEMORY §7ter` « Quand la source disparaît »,
    // 2026-12-25 ; 2026-12-27) : la confirmation commune (`WamaApp.confirmRemoval`), celle de la
    // médiathèque. `settleRemoval` applique sa réponse APRÈS une suppression réussie.
    function confirmDeletion(text, path, folder) {
        const app = window.WamaApp;
        if (!app || !app.confirmRemoval) return Promise.resolve({ ok: confirm(text) });
        return app.confirmRemoval(text, { paths: [path], folder: folder });
    }

    function deleteFile(node) {
        const path = node.data?.path;
        if (!path) return;

        confirmDeletion(`Supprimer "${node.text}" ?`, path, false).then(answer => {
            if (!answer.ok) return;
            // D20 : un fichier qu'une card utilise revient avec `in_use` et le compte de cards — on le
            // DIT, et la suppression ne part qu'après une seconde confirmation (`confirm: true`).
            postDeletion(config.apiDeleteUrl || '/filemanager/api/delete/', { path: path, drawn: !!answer.drawn })
                .then(data => {
                    if (!data) return;
                    if (data.deleted) {
                        showToast(detachedMessage('Fichier supprimé', data.detached), 'success');
                        tree.delete_node(node);
                        window.WamaApp?.settleRemoval?.(answer, data);
                    } else {
                        showToast(data.error || 'Erreur lors de la suppression', 'danger');
                    }
                })
                .catch(err => {
                    console.error('Delete error:', err);
                    showToast('Erreur lors de la suppression', 'danger');
                });
        });
    }

    function deleteAllInFolder(node) {
        const path = node.data?.path;
        if (!path) {
            showToast('Ce dossier ne peut pas être vidé', 'warning');
            return;
        }

        // Count files to give user feedback
        const childCount = countFilesRecursive(node);

        if (childCount === 0) {
            showToast('Le dossier est déjà vide', 'info');
            return;
        }

        const message = `Supprimer ${childCount} fichier(s) dans "${node.text}" et ses sous-dossiers ?\n\nCette action est irréversible.`;
        confirmDeletion(message, path, true).then(answer => {
            if (!answer.ok) return;

            postDeletion(config.apiDeleteAllUrl || '/filemanager/api/delete-all/', { path: path, drawn: !!answer.drawn })
                .then(data => {
                    if (!data) return;
                    if (data.deleted_count !== undefined) {
                        let message = `${data.deleted_count} fichier(s) supprimé(s)`;
                        if (data.deleted_folders > 0) {
                            message += `, ${data.deleted_folders} dossier(s) vide(s) supprimé(s)`;
                        }
                        showToast(detachedMessage(message, data.detached), 'success');
                        refreshTree();
                        window.WamaApp?.settleRemoval?.(answer, data);
                    } else {
                        showToast(data.error || 'Erreur lors de la suppression', 'danger');
                    }
                })
                .catch(err => {
                    console.error('Delete all error:', err);
                    showToast('Erreur lors de la suppression', 'danger');
                });
        });
    }

    function countFilesRecursive(node) {
        let count = 0;
        if (node.children && node.children.length > 0) {
            node.children.forEach(childId => {
                const child = tree.get_node(childId);
                if (child) {
                    if (child.type === 'file') {
                        count++;
                    } else if (child.type === 'folder') {
                        count += countFilesRecursive(child);
                    }
                }
            });
        }
        return count;
    }

    // === SEARCH ===

    function setupSearch() {
        const searchInput = document.getElementById('filemanager-tree-filter');
        if (!searchInput) return;

        let searchTimeout = null;

        searchInput.addEventListener('input', function() {
            clearTimeout(searchTimeout);
            const query = this.value.trim();

            searchTimeout = setTimeout(function() {
                tree.search(query);
            }, 300);
        });
    }

    // === UPLOAD DROPZONE ===

    function setupUploadDropzone() {
        const dropzone = document.getElementById('filemanager-dropzone');
        if (!dropzone) return;

        const fileInput = document.createElement('input');
        fileInput.type = 'file';
        fileInput.multiple = true;
        fileInput.style.display = 'none';
        document.body.appendChild(fileInput);

        // Also create a folder input for click-to-select folders
        const folderInput = document.createElement('input');
        folderInput.type = 'file';
        folderInput.webkitdirectory = true;
        folderInput.multiple = true;
        folderInput.style.display = 'none';
        document.body.appendChild(folderInput);

        // Click handler - show choice between files or folder
        dropzone.addEventListener('click', (e) => {
            // If shift key is held, select folder, otherwise files
            if (e.shiftKey) {
                folderInput.click();
            } else {
                fileInput.click();
            }
        });

        // La zone de la fenêtre, et la SECTION elle-même : y lâcher des fichiers du poste les dépose, sans fenêtre.
        const deposit = list => { closeDeposit(); return uploadFilesWithPaths(list); };
        takeDrops(dropzone, deposit);
        takeDrops(document.querySelector('[data-fm-section="section_user"]')?.closest('[data-wama-brick]'), deposit);

        fileInput.addEventListener('change', (e) => {
            closeDeposit();
            handleFileUpload(e.target.files);
            fileInput.value = '';
        });

        folderInput.addEventListener('change', (e) => {
            // webkitdirectory gives us files with webkitRelativePath
            closeDeposit();
            handleFolderFilesUpload(e.target.files);
            folderInput.value = '';
        });
    }

    /** La fenêtre de dépôt a fait son office : la suite se dit par les messages, l'arbre montre ce qui arrive. */
    function closeDeposit() {
        const modal = document.getElementById('fmDepositModal');
        const shown = modal && window.bootstrap && bootstrap.Modal.getInstance(modal);
        if (shown) shown.hide();
    }

    /** `el` prend les fichiers et dossiers du POSTE qu'on y lâche ; `receive` les reçoit, `[{file, relativePath}]`.
     *  La traversée est la brique COMMUNE (extraite d'ici le 2026-08-13 — `WamaFolderImport`). */
    function takeDrops(el, receive) {
        if (!el) return;
        el.addEventListener('dragover', (e) => {
            if (!Array.from(e.dataTransfer.types || []).includes('Files')) return;
            e.preventDefault();
            el.classList.add('drag-over');
        });
        el.addEventListener('dragleave', (e) => {
            if (!el.contains(e.relatedTarget)) el.classList.remove('drag-over');
        });
        el.addEventListener('drop', async (e) => {
            el.classList.remove('drag-over');
            if (!e.dataTransfer.files.length) return;
            e.preventDefault();
            showToast('Lecture des fichiers...', 'info');
            const list = await WamaFolderImport.collect(e.dataTransfer);
            if (list.length) await receive(list);
            else showToast('Aucun fichier trouvé', 'warning');
        });
    }

    /** La section MÉDIATHÈQUE (2026-12-28) : son « + », un fichier du poste ou un fichier d'une autre section qu'on y
     *  lâche ouvrent la fenêtre commune (`MediaPicker`, `browse`), sur sa card d'ajout — sans quitter la page. */
    function setupLibrarySection() {
        const section = document.querySelector('[data-fm-section="section_library"]')?.closest('[data-wama-brick]');
        if (!section) return;
        const add = files => MediaPicker.open({ browse: true, add: !files, files, onAdded: refreshTree });
        if (window.WamaAdditions) WamaAdditions.on('media', () => add());
        takeDrops(section, list => add(list.map(item => item.file)));
        section.addEventListener('filemanager:designate', e => {
            const files = e.detail.files.filter(f => !f.asset);      // un asset lâché chez lui y est déjà
            if (files.length) add(files.map(f => ({ path: f.path, name: f.name, type: f.mime })));
        });
    }

    /** Le titre d'une brique MÈRE (`data-wama-mother`) replie ou déplie d'un clic les sections qu'elle porte : celles
     *  de son bloc, ou de sa composition une fois agencée. L'état est le LEUR, gardé par chacune — rien de plus. */
    function setupMotherTitles() {
        const mothers = Array.from(document.querySelectorAll('[data-wama-mother]'));
        const inside = el => {
            const bar = el.closest('.wama-nest-title'), scope = (bar || el).parentNode;
            return trees.map(t => [t, t.get_node('#').children[0]])
                .filter(([t, root]) => root && scope && scope.contains(t.element[0]) && t.is_parent(root));
        };
        const paint = () => mothers.forEach(el => {
            const title = el.querySelector('.wama-explorer-mother');
            const open = inside(el).some(([t, root]) => t.is_open(root));
            title.classList.toggle('jstree-open', open);
            title.classList.toggle('jstree-closed', !open);
            title.setAttribute('aria-expanded', String(open));
            title.title = open ? 'Replier les sections à leur titre' : 'Déplier les sections';
        });
        mothers.forEach(el => {
            // Un `div` et non un `button` : la grille ne tire jamais un bouton, et ce titre est la poignée de la mère.
            el.addEventListener('keydown', e => {
                if (e.target !== el.querySelector('.wama-explorer-mother') || !['Enter', ' '].includes(e.key)) return;
                e.preventDefault();
                e.target.click();
            });
            let from = null;                                      // un titre qu'on a TIRÉ n'a pas été cliqué
            el.addEventListener('pointerdown', e => { from = [e.clientX, e.clientY]; });
            el.addEventListener('click', e => {
                if (from && e.detail && Math.hypot(e.clientX - from[0], e.clientY - from[1]) > 4) return;
                const all = inside(el), open = all.some(([t, root]) => t.is_open(root));
                all.forEach(([t, root]) => (open ? t.close_node(root) : t.open_node(root)));
                paint();
            });
        });
        trees.forEach(t => t.element.on('open_node.jstree close_node.jstree state_ready.jstree refresh.jstree', paint));
        paint();
    }

    /**
     * Handle files from folder input — la traversée vit dans la brique commune
     * WamaFolderImport (extraite d'ici le 2026-08-13).
     */
    async function handleFolderFilesUpload(files) {
        if (!files.length) return;
        await uploadFilesWithPaths(WamaFolderImport.fromInput(files));
    }

    /**
     * Upload files with their relative paths preserved
     */
    async function uploadFilesWithPaths(filesWithPaths) {
        const formData = new FormData();
        const paths = [];

        for (const { file, relativePath } of filesWithPaths) {
            formData.append('files', file);
            paths.push(relativePath);
        }

        // Send paths as JSON
        formData.append('paths', JSON.stringify(paths));

        showToast(`Upload de ${filesWithPaths.length} fichier(s)...`, 'info');

        try {
            const response = await fetch(config.apiUploadUrl || '/filemanager/api/upload/', {
                method: 'POST',
                headers: {
                    'X-CSRFToken': csrfToken
                },
                body: formData
            });

            const data = await response.json();

            if (data.count > 0) {
                const folderInfo = data.folders_created ? ` (${data.folders_created} dossier(s) créé(s))` : '';
                showToast(`${data.count} fichier(s) uploadé(s)${folderInfo}`, 'success');
                refreshTree();
            } else {
                showToast('Aucun fichier uploadé', 'warning');
            }
        } catch (err) {
            console.error('Upload error:', err);
            showToast('Erreur lors de l\'upload', 'danger');
        }
    }

    /**
     * Une ADRESSE déposée dans Temp sans créer de card (2026-12-15) : le serveur la télécharge hors
     * de la requête et prévient à l'arrivée (`source_ingest.queue_sas_download`) — le même geste que
     * l'outil `fetch_url_to_my_files` de l'assistant.
     */
    const fetchUrlForm = document.getElementById('fmFetchUrlForm');
    fetchUrlForm?.addEventListener('submit', async (event) => {
        event.preventDefault();
        const input = document.getElementById('fmFetchUrlInput');
        const url = (input?.value || '').trim();
        if (!url) return;
        const body = new FormData();
        body.append('url', url);
        try {
            const response = await fetch(config.apiFetchUrlUrl, {
                method: 'POST', headers: { 'X-CSRFToken': csrfToken }, body: body,
            });
            const data = await response.json().catch(() => ({}));
            if (response.ok && data.queued) {
                showToast('Téléchargement lancé : le fichier arrivera dans Temp, une notification le dira.', 'success');
                input.value = '';
                closeDeposit();
            } else {
                showToast(data.error || `Adresse refusée (HTTP ${response.status})`, 'danger');
            }
        } catch (err) {
            console.error('Fetch URL error:', err);
            showToast('Erreur lors de l\'envoi de l\'adresse', 'danger');
        }
    });

    /**
     * Simple file upload (no folder structure)
     */
    function handleFileUpload(files) {
        if (!files.length) return;

        const formData = new FormData();
        for (let i = 0; i < files.length; i++) {
            formData.append('files', files[i]);
        }

        showToast(`Upload de ${files.length} fichier(s)...`, 'info');

        fetch(config.apiUploadUrl || '/filemanager/api/upload/', {
            method: 'POST',
            headers: {
                'X-CSRFToken': csrfToken
            },
            body: formData
        })
            .then(res => res.json())
            .then(data => {
                if (data.count > 0) {
                    showToast(`${data.count} fichier(s) uploadé(s)`, 'success');
                    refreshTree();
                } else {
                    showToast('Aucun fichier uploadé', 'warning');
                }
            })
            .catch(err => {
                console.error('Upload error:', err);
                showToast('Erreur lors de l\'upload', 'danger');
            });
    }

    // === EXTERNAL DRAG & DROP ===

    function setupExternalDragDrop() {
        // Track the current drop zone element during vakata drag
        let currentDropZone = null;

        // Find all WAMA drop zones (elements with .drop-zone class).
        // Une zone dans une card d'entrée REPLIÉE (collapsible) est display:none
        // (rect 0×0) : on retombe sur le rect de la card [data-wama-nic] parente,
        // et on DÉPLIE au survol (le dnd jstree est souris, pas de dragover natif).
        // ⚠ DEUX passes (2026-09-30). Une zone de taille nulle n'est pas forcément dans une card
        // REPLIÉE : la card v4 masque les tuiles des onglets INACTIFS (port secondaire, Lot…).
        // La passe unique d'avant renvoyait la PREMIÈRE zone masquée dont la card contenait le
        // pointeur — déposer sur la tuile Lot visible partait vers la tuile de travail cachée.
        // Donc : d'abord les zones VISIBLES ; le repli sur une zone masquée ne vaut que si sa card
        // est réellement repliée (et c'est alors la 1ʳᵉ zone, celle du 1ᵉʳ onglet).
        // ⚠ Une cible peut aussi se DÉCLARER hors des cards : `data-fm-designate` (2026-10-18, le
        // chat de l'assistant) — elle reçoit les CHEMINS glissés, sans import ni app (cf. dnd_stop).
        function findDropZoneAt(x, y) {
            const dropZones = document.querySelectorAll('.drop-zone, [data-fm-designate]');
            const inside = function (rect) {
                return x >= rect.left && x <= rect.right && y >= rect.top && y <= rect.bottom;
            };
            for (const zone of dropZones) {
                // L'ajout replié d'une page de liste (`catalog_page.html`) : le survoler l'ouvre, comme une card (2026-12-31).
                const folded = zone.closest('details:not([open])');
                if (folded) {
                    if (!inside(folded.getBoundingClientRect())) continue;
                    folded.open = true;
                    return zone;
                }
                const rect = zone.getBoundingClientRect();
                if ((rect.width || rect.height) && inside(rect)) return zone;
            }
            for (const zone of dropZones) {
                const rect = zone.getBoundingClientRect();
                if (rect.width || rect.height) continue;
                const host = zone.closest('[data-wama-nic]');
                if (!host) continue;
                const body = host.querySelector('.collapse');
                if (!body || body.classList.contains('show')) continue;   // masquée par un onglet
                if (inside(host.getBoundingClientRect())) {
                    if (window.bootstrap) {
                        bootstrap.Collapse.getOrCreateInstance(body, { toggle: false }).show();
                    }
                    return zone;
                }
            }
            return null;
        }

        // Get app name from drop zone
        function getAppFromDropZone(zone) {
            if (!zone) return null;
            // L'app de la PAGE héberge la zone — source FIABLE. Les ids sont ambigus :
            // 'dropZone' existe chez describer ET reader (un drag sur reader partait
            // vers describer, bug historique corrigé 2026-07-27).
            //
            // ⚠ Cette identité est DÉCLARÉE par le serveur (`window.WAMA_CURRENT_APP`,
            // base.html — 1er segment du path résolu dans APP_CATALOG). Elle était ici
            // RE-DEVINÉE contre une liste de dix noms écrite à la main : mesuré le
            // 2026-08-29, cette liste valait exactement « APP_CATALOG moins la seule app
            // qui n'y était pas au moment où je l'ai écrite ». Toute app ajoutée ensuite
            // (une jumelle générée, `converter_01`) tombait donc à `null` — et un `null`
            // ne déclenchait RIEN, sans un mot. *Une liste d'apps écrite à la main est
            // une copie périmée d'un catalogue qui existe.*
            const declaree = (window.WAMA_CURRENT_APP || '').trim();
            if (declaree) {
                // Cas particulier : la file AUDIO d'enhancer reste enhancer (même app).
                return declaree;
            }
            // Pages SANS app courante (le catalogue ne connaît pas leur 1er segment) :
            // WAMA Lab (`/lab/face-analyzer/…`), médiathèque, studio. Les ids restent
            // le seul repère — vérifié le 2026-08-29 : `current_app` y rend ''.
            const id = zone.id || '';
            if (id === 'dropZone') return 'describer';
            if (id === 'dropZoneEnhancer') return 'enhancer';
            if (id === 'dropZoneAudio') return 'enhancer';
            if (id === 'dropZoneTranscriber' || id.includes('transcriber')) return 'transcriber';
            if (id === 'dropZoneAnonymizer' || id.includes('anonymizer')) return 'anonymizer';
            if (id === 'dropZoneSynthesizer' || id.includes('synthesizer')) return 'synthesizer';
            if (id === 'dropZoneFaceAnalyzer' || id.includes('face_analyzer') || id.includes('face-analyzer')) return 'face_analyzer';
            // Try to get from data attribute
            return zone.dataset.wamaApp || null;
        }

        // Listen to vakata dnd move events to detect drop zones
        $(document).on('dnd_move.vakata', function(e, data) {
            // Only handle if we have file drag data
            if (!window._fileManagerDragData) return;

            const x = data.event.pageX;
            const y = data.event.pageY;
            const dropZone = findDropZoneAt(x, y);

            // Remove highlight from previous drop zone
            if (currentDropZone && currentDropZone !== dropZone) {
                currentDropZone.classList.remove('dragover', 'drag-over');
            }

            // Add highlight to new drop zone
            if (dropZone) {
                dropZone.classList.add('dragover', 'drag-over');
                currentDropZone = dropZone;

                // Change cursor to indicate drop is allowed
                if (data.helper) {
                    data.helper.find('.jstree-icon').first().removeClass('jstree-er').addClass('jstree-ok');
                }
            } else {
                currentDropZone = null;
            }
        });

        // Handle vakata dnd stop - perform the actual drop
        $(document).on('dnd_stop.vakata', function(e, data) {
            const dragData = window._fileManagerDragData;

            // Remove highlight from drop zone
            if (currentDropZone) {
                currentDropZone.classList.remove('dragover', 'drag-over');
            }

            // Cible DÉCLARÉE hors card (`data-fm-designate`, le chat de l'assistant) : elle reçoit
            // les fichiers par leur CHEMIN dans l'espace de l'utilisateur (pointés, jamais
            // recopiés) et décide seule de leur sort. Avant la résolution d'app : l'accueil n'en
            // déclare aucune, et le dépôt y finissait en « cette page ne déclare pas d'application ».
            if (dragData && currentDropZone && currentDropZone.hasAttribute('data-fm-designate')) {
                const designated = (dragData.files && dragData.files.length) ? dragData.files
                    : (dragData.path ? [{ path: dragData.path, name: dragData.name, mime: dragData.mime }] : []);
                currentDropZone.dispatchEvent(new CustomEvent('filemanager:designate', {
                    detail: { files: designated }, bubbles: false,
                }));
                currentDropZone = null;
                return;
            }

            // Check if we dropped on a valid drop zone
            if (dragData && currentDropZone) {
                const app = getAppFromDropZone(currentDropZone);
                console.log('[FileManager DND] Dropping on app:', app, 'file:', dragData.path);

                // Tous les fichiers glissés (multi-sélection) — rétrocompat : si
                // pas de tableau `files`, on retombe sur le fichier unique.
                const dragFiles = (dragData.files && dragData.files.length)
                    ? dragData.files
                    : (dragData.path ? [{ path: dragData.path, name: dragData.name, mime: dragData.mime }] : []);

                // Une page sans app (la médiathèque) reçoit par SA voie d'import, comme une card (2026-12-30) :
                // l'app ne sert qu'à l'import par le serveur, plus bas.
                const zoneWay = window.WamaImport && WamaImport.forElement && WamaImport.forElement(currentDropZone.id);
                if ((app || (zoneWay && zoneWay.receives(dragFiles))) && dragFiles.length) {
                    // Le canal se DÉCLARE, il ne se devine plus par nom d'app (2026-09-05,
                    // MEDIA_STORAGE_TIERING §8.6 D5). Deux cas :
                    //   1. card commune « attache » (`data-wama-depot="attache"` : imager,
                    //      avatarizer) → le fichier rejoint le FORMULAIRE : File matérialisé
                    //      puis injecté dans l'input de la zone — le chemin de MediaPicker ;
                    //   2. tout le reste (card « crée », zone de WAMA Lab telle que
                    //      face_analyzer) → import SERVEUR par chemin, aucun aller-retour.
                    // ⚠ L'ancienne liste `imager || avatarizer || cam_analyzer` envoyait imager
                    // sur un événement qu'AUCUN JS d'imager n'écoutait : drag muet, sans un mot.
                    // ⚠ L'événement `filemanager:filedrop` n'a PLUS de consommateur vivant
                    // (2026-09-06) : avatarizer est passé au cas 1, et les zones de cam_analyzer
                    // sont des `.camera-drop-zone` que `findDropZoneAt('.drop-zone')` ne trouve
                    // jamais — son écouteur était déjà mort. Une 1ʳᵉ version de cette branche
                    // envoyait l'événement à toute zone hors card commune : face_analyzer, qui
                    // vivait de l'import serveur, devenait muette. Retirée.
                    const carteCommune = currentDropZone.closest('[data-wama-depot]');
                    const attache = carteCommune && carteCommune.dataset.wamaDepot === 'attache';
                    const cible = attache && (currentDropZone.querySelector('input[type="file"]')
                                              || carteCommune.querySelector('input[type="file"]'));
                    // 0. DÉSIGNATION d'abord (2026-09-28, `media_paths.received_inputs`) : une
                    //    card dont la voie d'import est connue reçoit les fichiers de l'arbre par
                    //    leur CHEMIN — pointés, jamais recopiés, et par sa vue d'upload, donc AVEC
                    //    l'état du volet (l'import serveur ci-dessous le perdait). La voie connaît
                    //    elle-même le mode crée / attache, et si elle prend un fichier de dossier
                    //    CONNECTÉ (`receives`) : un traitement ne lit pas un disque réseau.
                    const voie = zoneWay || (cible && window.WamaImport && WamaImport.forElement
                        && WamaImport.forElement(cible.id));
                    const locaux = dragFiles.every(function (f) { return !/^mounts\//.test(f.path || ''); });
                    // Port SANS voie d'import (card v4 : port de travail secondaire, référence —
                    // `data-port-import-self`, 2026-09-29) : désigné dans l'input du port lui-même.
                    const portInput = currentDropZone.hasAttribute('data-port-import-self')
                        && currentDropZone.querySelector('input[type="file"]');
                    // Onglet LOT de la card v4 (2026-09-29) : le fichier y EST un lot — il va à la
                    // brique de lot par l'input de l'onglet (dont le `change` appelle
                    // `previewFile`), jamais à l'import serveur, qui en ferait un fichier de TRAVAIL
                    // (défaut relevé le 2026-09-30 à la revérification demandée par Fabien).
                    const lotInput = currentDropZone.hasAttribute('data-lot-import')
                        && currentDropZone.querySelector('[data-lot-input]');
                    // Un port ne reçoit que ce que son `accept` admet — la règle de la voie
                    // d'import (`WamaImport.accepts`) ; sans elle, un `.txt` glissé sur une mélodie
                    // de référence y était DÉSIGNÉ (le dépôt v3 le refusait ou en faisait un lot).
                    const admis = function (input) {
                        const check = window.WamaImport && WamaImport.accepts;
                        if (!check) return dragFiles;
                        const ok = dragFiles.filter(function (f) {
                            return check(input, { name: f.name || String(f.path || '').split('/').pop(),
                                                  type: f.mime || '' });
                        });
                        if (ok.length < dragFiles.length) {
                            showToast('Non accepté ici : ' + dragFiles.filter(function (f) { return ok.indexOf(f) < 0; })
                                .map(function (f) { return f.name || f.path; }).join(', '), 'warning');
                        }
                        return ok;
                    };
                    if (lotInput && window.WamaApp && WamaApp.filesFromServerPaths) {
                        WamaApp.filesFromServerPaths(dragFiles.slice(0, 1)).then(function (files) {
                            if (files.length) WamaApp.injectFiles(lotInput, files);
                        });
                        if (dragFiles.length > 1) showToast('Un lot à la fois : seul « ' + (dragFiles[0].name || dragFiles[0].path) + ' » est pris.', 'warning');
                    } else if (!voie && portInput && locaux && window.WamaApp && WamaApp.designateInto) {
                        const pris = admis(portInput);
                        if (pris.length) WamaApp.designateInto(portInput, pris.map(function (f) {
                            return { designation: f.path, name: f.name };
                        }));
                    } else if (voie && voie.receives(dragFiles)) {
                        voie.handleDesignations(dragFiles.map(function (f) {
                            return { path: f.path, name: f.name, type: f.mime };
                        }));
                    } else if (attache && cible && window.WamaApp && WamaApp.filesFromServerPaths) {
                        // Fichier de MONTAGE sur une tuile de port : matérialisé, mais seulement ce
                        // que le port admet (même règle que la désignation ci-dessus).
                        const pris = portInput ? admis(portInput) : dragFiles;
                        if (!pris.length) { currentDropZone = null; return; }
                        WamaApp.filesFromServerPaths(pris).then(function (files) {
                            if (!files.length) return;   // déjà signalé par la brique
                            if (WamaApp.injectFiles(cible, files)) {
                                showToast(files.length + ' fichier(s) joint(s) à la card', 'success');
                            }
                        });
                    } else {
                        // Autres apps : UNE SEULE requête pour TOUT le dépôt (`paths[]`) — le
                        // regroupement en LOT se fait CÔTÉ SERVEUR sur les items importés
                        // ENSEMBLE (consolidation « par arrivée », 2026-08-14). ⚠ L'ancienne
                        // boucle Promise.all envoyait N requêtes d'un fichier : le serveur ne
                        // les voyait jamais « ensemble », et son commentaire s'appuyait sur
                        // l'auto-wrap par ACCUMULATION… supprimé le 14/08 — 2 fichiers déposés
                        // restaient 2 cards unitaires (constat Fabien 31/08, vrai sur toutes
                        // les apps). Un seul fichier → même requête, réponse rétro-compatible.
                        const capturedZone = currentDropZone;
                        fetch(config.apiImportUrl || '/filemanager/api/import/', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
                            body: JSON.stringify({ paths: dragFiles.map(function (f) { return f.path; }), app: app }),
                        }).then(function (resp) {
                            return resp.json().then(function (d) { return { httpOk: resp.ok, data: d }; });
                        }).then(function (rep) {
                            const data = rep.data || {};
                            const ok = (data.results || (data.imported ? [data] : [])).filter(function (r) { return r && r.imported; });
                            if (!rep.httpOk || !ok.length) {
                                // JAMAIS d'échec silencieux : dire pourquoi (ex. Access denied).
                                const failed = (data.errors && data.errors[0]) || {};
                                showToast("Import vers " + app + " refusé : " + (failed.error || data.error || 'aucun fichier accepté'), 'danger');
                                return;
                            }
                            showToast(`${ok.length} fichier(s) importé(s) vers ${app}`, 'success');

                            // Évènement annulable par fichier (synthesizer & co peuvent gérer)
                            let anyDefault = false;
                            ok.forEach(function (result) {
                                const ev = new CustomEvent('filemanager:imported', {
                                    detail: result, bubbles: false, cancelable: true,
                                });
                                if (capturedZone) capturedZone.dispatchEvent(ev);
                                if (!ev.defaultPrevented) anyDefault = true;
                            });

                            if (anyDefault) {
                                if (app === 'face_analyzer' && ok.length === 1 && ok[0].id) {
                                    window.location.href = `/lab/face-analyzer/video/?session=${ok[0].id}`;
                                } else {
                                    window.location.reload();  // un seul reload → orphelins groupés
                                }
                            }
                        }).catch(function (error) {
                            console.error('[FileManager DND] Import error:', error);
                            showToast('Erreur d\'import: ' + error.message, 'danger');
                        });
                    }
                } else if (!app) {
                    // JAMAIS de dépôt muet : sans app résolue, l'utilisateur voyait la zone
                    // s'allumer puis… rien (aucun toast, aucune requête). Le seul indice
                    // était un console.log. Dire la cause vaut mieux que la taire.
                    showToast("Dépôt impossible : cette page ne déclare pas d'application "
                              + "de destination (window.WAMA_CURRENT_APP absent).", 'danger');
                }
            }

            currentDropZone = null;
            // Clear drag data is handled by the other dnd_stop handler
        });
    }

    // === MODALS ===
    // L'aperçu d'un fichier s'ouvre dans la visionneuse COMMUNE (`media-preview.js`), qui porte la
    // navigation au clavier et le plein écran (`previewFile`). Retirés le 2026-10-13 : l'écouteur
    // de flèches propre au gestionnaire (actif sur toute visionneuse ouverte — il y montrait les
    // fichiers du dossier à la place d'une card), sa surcouche plein écran et `updatePreviewContent`,
    // morts depuis le retrait de la modale `#filePreviewModal` (REMOVAL_LEDGER R123).

    function showInfoModal(data) {
        let modal = document.getElementById('fileInfoModal');

        if (!modal) {
            modal = document.createElement('div');
            modal.id = 'fileInfoModal';
            modal.className = 'modal fade';
            modal.innerHTML = `
                <div class="modal-dialog modal-dialog-centered">
                    <div class="modal-content bg-body text-body-emphasis">
                        <div class="modal-header border-secondary">
                            <h5 class="modal-title">Informations</h5>
                            <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
                        </div>
                        <div class="modal-body">
                            <table class="file-info-table"></table>
                        </div>
                    </div>
                </div>
            `;
            document.body.appendChild(modal);
        }

        const table = modal.querySelector('.file-info-table');
        // L'USAGE (2026-09-30) : combien de cards l'appellent ; s'il n'en a plus aucune, on le dit
        // EN ROUGE (depuis quand, s'il a été libéré par une card) — la suppression reste un geste
        // de l'utilisateur, il est simplement prévenu.
        const u = data.usage;
        const usageRow = !u ? '' : (u.unused
            ? `<tr><td>Utilisation</td><td class="text-danger fw-semibold">Utilisé par aucune card ni la médiathèque${
                u.unused_days != null ? ` depuis ${u.unused_days} jour(s)` : ''} — vous pouvez le supprimer s'il ne vous sert plus
                (<a href="/media-library/?tab=unused" class="link-body-emphasis">fichiers inutilisés</a>)</td></tr>`
            : `<tr><td>Utilisation</td><td>Utilisé par ${u.cards} élément(s) (cards, médiathèque)</td></tr>`);
        // Ce qu'est le MÉDIA (2026-10-04) : la sonde commune (`api_info` → `media`) — la durée
        // par le formateur commun (« 3:30 »), le reste tel que la sonde le dit.
        const m = data.media || {};
        const mediaRows =
            (m.duration ? `<tr><td>Durée</td><td>${WamaApp.formatDuration(m.duration)}</td></tr>` : '') +
            (m.properties ? `<tr><td>Propriétés</td><td>${escapeHtml(m.properties)}</td></tr>` : '');
        // Sa FILIATION (2026-12-26, `lineage.of_file`) : d'où il vient, ce qui en est issu — une ligne
        // par lien, rédigée par le serveur ; les issus d'autres comptes sont seulement comptés.
        const lin = data.lineage || {};
        const lineageList = (items) => (items || []).map(i => escapeHtml(i.text)).join('<br>');
        const issued = lineageList(lin.issued) + (lin.others
            ? `${(lin.issued || []).length ? '<br>' : ''}${lin.others} élément(s) d'autres comptes` : '');
        const lineageRows =
            ((lin.origins || []).length ? `<tr><td>Vient de</td><td>${lineageList(lin.origins)}</td></tr>` : '') +
            (issued ? `<tr><td>En sont issus</td><td>${issued}</td></tr>` : '');
        table.innerHTML = `
            <tr><td>Nom</td><td>${escapeHtml(data.name)}</td></tr>
            <tr><td>Chemin</td><td>${escapeHtml(data.path)}</td></tr>
            <tr><td>Type</td><td>${escapeHtml(data.mime)}</td></tr>
            <tr><td>Taille</td><td>${formatFileSize(data.size)}</td></tr>
            ${mediaRows}
            <tr><td>Modifié</td><td>${formatDate(data.modified)}</td></tr>
            ${usageRow}
            ${lineageRows}
        `;

        const bsModal = new bootstrap.Modal(modal);
        bsModal.show();
    }

    // === UTILITIES ===

    function showToast(message, type = 'info') {
        // Use Bootstrap toast or simple alert
        const toastContainer = document.getElementById('toast-container') ||
            createToastContainer();

        const toast = document.createElement('div');
        toast.className = `toast align-items-center text-white bg-${type} border-0`;
        toast.setAttribute('role', 'alert');
        toast.innerHTML = `
            <div class="d-flex">
                <div class="toast-body">${escapeHtml(message)}</div>
                <button type="button" class="btn-close me-2 m-auto" data-bs-dismiss="toast"></button>
            </div>
        `;

        toastContainer.appendChild(toast);
        const bsToast = new bootstrap.Toast(toast, { delay: 3000 });
        bsToast.show();

        toast.addEventListener('hidden.bs.toast', () => toast.remove());
    }

    function createToastContainer() {
        const container = document.createElement('div');
        container.id = 'toast-container';
        container.className = 'toast-container position-fixed bottom-0 end-0 p-3';
        container.style.zIndex = '1100';
        document.body.appendChild(container);
        return container;
    }

    // Brique commune (`WamaApp.formatSize`, 2026-09-29) — la copie locale est retirée.
    function formatFileSize(bytes) {
        return WamaApp.formatSize(bytes, 'B');
    }

    function formatDate(timestamp) {
        if (!timestamp) return '-';
        const date = new Date(timestamp * 1000);
        return date.toLocaleString('fr-FR');
    }

    function escapeHtml(str) {
        const div = document.createElement('div');
        div.textContent = str;
        return div.innerHTML;
    }

    // === IMPORT TO APP ===

    /**
     * Import a file from FileManager to a specific app.
     * @param {string} filePath - The file path in media folder
     * @param {string} targetApp - The target app name (enhancer, anonymizer, synthesizer, transcriber)
     * @returns {Promise<object>} - The import result
     */
    async function importToApp(filePath, targetApp) {
        const response = await fetch(config.apiImportUrl || '/filemanager/api/import/', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrfToken
            },
            body: JSON.stringify({
                path: filePath,
                app: targetApp
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || 'Import failed');
        }

        return data;
    }

    /**
     * Import multiple files from FileManager to a specific app.
     * @param {string[]} paths - Array of file paths in media folder
     * @param {string} targetApp - The target app name
     * @returns {Promise<object>} - The import result
     */
    async function importMultipleToApp(paths, targetApp) {
        const response = await fetch(config.apiImportUrl || '/filemanager/api/import/', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': config.csrfToken || csrfToken,
            },
            body: JSON.stringify({ paths: paths, app: targetApp }),
        });
        if (!response.ok) {
            const data = await response.json().catch(() => ({}));
            throw new Error(data.error || `HTTP ${response.status}`);
        }
        return response.json();
    }

    // (`importFolderToApp` retiré le 2026-09-14 : l'envoi d'un DOSSIER passe par
    // `WamaSendTo.entreesPourDossier`, qui poste le même `{folder}` sur l'endpoint d'import.)

    /**
     * Create a new subfolder inside the user's temp directory.
     * @param {string} name - Folder name
     * @param {string} parentPath - Relative path of parent folder ('' for temp root)
     * @returns {Promise<object>}
     */
    async function mkdirFolder(name, parentPath) {
        const mkdirUrl = config.apiMkdirUrl || '/filemanager/api/mkdir/';
        const response = await fetch(mkdirUrl, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': config.csrfToken || csrfToken,
            },
            body: JSON.stringify({ name: name, parent: parentPath || '' }),
        });
        if (!response.ok) {
            const data = await response.json().catch(() => ({}));
            throw new Error(data.error || `HTTP ${response.status}`);
        }
        return response.json();
    }

    /**
     * Check if a drop event contains a FileManager file.
     * @param {DragEvent} event - The drop event
     * @returns {object|null} - The file data or null
     */
    function getFileManagerData(event) {
        // First, try native dataTransfer (for HTML5 drag events)
        if (event && event.dataTransfer) {
            const wamaData = event.dataTransfer.getData('application/x-wama-file');
            if (wamaData) {
                try {
                    return JSON.parse(wamaData);
                } catch (e) {
                    // Continue to fallbacks
                }
            }

            // Fallback to plain text (path only)
            const textData = event.dataTransfer.getData('text/plain');
            if (textData && !WamaApp.isRemote(textData) && textData.includes('/')) {
                return { path: textData };
            }
        }

        // Fallback to global variable (for vakata.dnd which doesn't use native dataTransfer)
        if (window._fileManagerDragData) {
            const dragData = window._fileManagerDragData;
            // Clear it after use to prevent stale data
            window._fileManagerDragData = null;
            return dragData;
        }

        return null;
    }

    /**
     * Handle drop from FileManager to an app dropzone.
     * @param {DragEvent} event - The drop event
     * @param {string} targetApp - The target app name
     * @param {function} onSuccess - Callback on successful import
     * @param {function} onError - Callback on error
     * @returns {boolean} - True if handled, false if not a FileManager drop
     */
    async function handleDropFromFileManager(event, targetApp, onSuccess, onError) {
        const fileData = getFileManagerData(event);

        if (!fileData || !fileData.path) {
            return false; // Not a FileManager drop
        }

        event.preventDefault();
        event.stopPropagation();

        try {
            showToast(`Import de ${fileData.name || 'fichier'} vers ${targetApp}...`, 'info');
            const result = await importToApp(fileData.path, targetApp);

            if (result.imported) {
                showToast(`Fichier importé avec succès`, 'success');
                if (onSuccess) {
                    onSuccess(result);
                }
            } else {
                throw new Error(result.error || 'Import failed');
            }
        } catch (error) {
            showToast(`Erreur: ${error.message}`, 'danger');
            if (onError) {
                onError(error);
            }
        }

        return true;
    }

    // Helper to trigger refresh via custom event (useful for other apps)
    function triggerRefresh() {
        document.dispatchEvent(new CustomEvent('filemanager:refresh'));
    }

    // Expose to global scope
    window.FileManager = {
        // L'arbre, toutes sections comprises (`get_node`, `open_node`, `get_selected`…).
        tree: tree,
        refresh: refreshTree,
        triggerRefresh: triggerRefresh,
        importToApp: importToApp,
        importMultipleToApp: importMultipleToApp,
        getFileManagerData: getFileManagerData,
        handleDropFromFileManager: handleDropFromFileManager,
        showToast: showToast,
        // Les informations d'un fichier désigné par son CHEMIN (pas par un nœud de l'arbre) : ce
        // que lit le geste nocturne `common.released_files` (usage en rouge, 2026-10-01).
        showInfo: function (path) { showFileInfo({ data: { path: path } }); },
        // « Supprimer » d'un fichier désigné par son CHEMIN, la confirmation comprise (case RAG) : ce
        // que joue le même geste nocturne, étape ⑦ (2026-12-25).
        deleteFile: function (path) {
            deleteFile({ data: { path: path }, text: String(path).split('/').pop() });
        }
    };
})();
