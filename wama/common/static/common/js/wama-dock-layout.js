/**
 * wama-dock-layout.js — MAQUETTE (2026-12-14, `WAMA_VOLETS §3-ter`, demande de Fabien : « fais la
 * maquette dockview sur une page ») : la disposition d'une page de briques confiée à dockview
 * (MIT, vendorisé par `tools/update_vendors.sh`, section `dockview`) au lieu de gridstack.
 *
 * Le MÊME contrat que `wama-brick-layout.js` — `create(opts)` et l'objet qu'il rend (`build`,
 * `frozen`, `setFrozen`, `reset`, `saved`, `setShown`, `bricks`, `putBack`, `add`, `dragIn`,
 * `elementOf`) : le noyau des surfaces et les briques n'en savent rien, et la même brique se monte
 * dans le même cadre (`.wama-brick-section` : titre + corps). Seul le moteur de disposition change.
 * La page choisit le moteur par l'adresse (`?layout=dock`, `surface_views.surface_page`).
 *
 * Ce que dockview apporte ici, et que la grille contredisait :
 *   • la place se REMPLIT en LARGEUR : un voisin grandit quand on réduit l'autre (séparateurs entre
 *     groupes, jamais de trou) ; en HAUTEUR, la page défile d'UN bloc, comme aujourd'hui (Fabien,
 *     2026-12-15 : « Je veux conserver le comportement et l'UI/UX que l'on a aujourd'hui ») — la
 *     disposition prend la hauteur de ses briques, pas celle de la fenêtre (`fitPage`) ;
 *   • SUPERPOSER = des ONGLETS : une brique composée gardée (`nests`) devient un groupe à onglets, et on en
 *     forme d'autres en glissant un onglet au CENTRE d'un groupe ; à un BORD, on place à côté ;
 *   • FIGER : la disposition se verrouille (`locked`, `disableDnd`).
 *
 * ⚠ Essai du 2026-12-15 (`WAMA_VOLETS §3-ter`) : le centre défile d'un bloc, la molette passe, aucune
 * brique ne déborde, les hauteurs ne dérivent plus et une hauteur tirée à la main tient (gardée,
 * relue au rechargement). Restent la colonne du volet posée DANS le centre au lieu du volet, et la
 * brique composée rendue en onglets au lieu de son arbre (marche 4, 2026-12-21).
 * ⚠ Maquette : la disposition se garde dans le NAVIGATEUR seulement (clé `<layout_key>.dock`), pas
 * par compte — la route `layout` garde la forme de la grille (`surfaces.clean_layout`), et la
 * convertir est une décision qui suit l'essai. Sous 768 px rien n'est encore prévu.
 */
(function (global) {
    'use strict';

    /** La hauteur d'une ligne de titre, en px : le plus bas qu'un panneau descend (deux pour un panneau
     *  qu'on règle). C'était la rangée de la grille jusqu'au 2026-12-21 ; la rangée est passée à
     *  11,5 px (`ROW`), la taille de lecture est restée. */
    var LINE = 46;
    /** L'écart entre deux groupes, en px : celui des panneaux de la grille. */
    var GAP = 6;

    function readStore(key) {
        try { return JSON.parse(localStorage.getItem(key) || 'null'); } catch (e) { return null; }
    }
    function writeStore(key, value) {
        try {
            if (value) localStorage.setItem(key, JSON.stringify(value));
            else localStorage.removeItem(key);
        } catch (e) { /* stockage indisponible : la disposition déclarée reste */ }
    }

    // L'arbre de découpes d'une grille et le vocabulaire commun vivent dans l'INTERFACE
    // (`wama-layout.js`, chargée avant ce moteur).
    var Layout = global.WamaLayout;
    var treeOf = Layout.treeOf, firstLeaf = Layout.firstLeaf;

    function create(opts) {
        var dv = global.dockview;
        // Les colonnes de la grille où sont écrites les places déclarées (`surfaces.GRID_COLUMNS`).
        var COLUMNS = opts.columns || Layout.COLUMNS;
        // La rangée où sont écrites les hauteurs déclarées (`surfaces.ROW_HEIGHT`, 2026-12-21).
        var ROW = opts.rowHeight || Layout.ROW_HEIGHT;
        var root = opts.root;
        var page = opts.page || root;
        var emit = opts.emit || function () {};
        var slots = (opts.slots || []).slice();
        var stored = readStore(opts.key + '.dock') || {};
        var state = {
            frozen: !!(opts.layout && opts.layout.frozen),
            arranging: opts.layout && opts.layout.arranging,
            removed: (stored.removed || []).slice(),
            // Les briques composées gardées (`nests`, 2026-12-21 ; une ancienne pile `stacks` relue).
            nests: Layout.cleanNests((opts.layout && opts.layout.nests) || {},
                                     (opts.slots || []).reduce(function (k, s) { k[s.id] = true; return k; }, {}),
                                     opts.layout && opts.layout.stacks),
        };
        var frames = {};
        var building = false;
        // Un panneau retiré de la disposition garde sa brique montée, garée hors de la page.
        var parking = document.createElement('div');
        parking.className = 'wama-brick-parking';
        parking.hidden = true;
        document.body.appendChild(parking);

        // La COLONNE du volet n'est pas la place de cette maquette : ses briques rejoignent la
        // disposition, en colonne à droite. Le centre perd sa grille.
        if (opts.panelRoot) opts.panelRoot.hidden = true;
        root.classList.remove('grid-stack');
        root.classList.add('wama-dock-host');

        function frameOf(slot) {
            if (frames[slot.id]) return frames[slot.id];
            var def = opts.defOf ? opts.defOf(slot) || {} : {};
            var section = document.createElement('div');
            section.className = 'wama-brick-section';
            section.dataset.slot = slot.id;
            var head = document.createElement('div');
            head.className = 'wama-brick-head';
            var title = document.createElement('span');
            title.className = 'wama-brick-title';
            title.textContent = opts.titleOf ? opts.titleOf(slot, def) : (def.title || slot.id);
            head.appendChild(title);
            var body = document.createElement('div');
            body.className = 'wama-brick-body';
            section.appendChild(head);
            section.appendChild(body);
            parking.appendChild(section);
            frames[slot.id] = { slot: slot, def: def, el: section, section: section, head: head,
                                body: body, brick: {}, mounted: false };
            return frames[slot.id];
        }
        function titleOf(id) { return frames[id].head.querySelector('.wama-brick-title').textContent; }

        // Le contenu d'un panneau : le cadre de la brique, déplacé — jamais remonté.
        function createComponent(options) {
            var element = document.createElement('div');
            element.className = 'wama-dock-panel';
            return {
                element: element,
                init: function () {
                    var rec = frames[options.id];
                    if (rec) element.appendChild(rec.section);
                },
                layout: function () { if (!building) resized(); },
                dispose: function () {
                    var rec = frames[options.id];
                    if (rec && rec.section.parentNode === element) parking.appendChild(rec.section);
                },
            };
        }

        var api = dv.createDockview(root, {
            // Le thème « wama » (`wama-dock-layout.css`) et l'ÉCART entre deux groupes : celui de
            // la grille (6 px, `margin` de gridstack) — une option libre du thème de dockview.
            theme: { name: 'wama', className: 'dockview-theme-wama', gap: GAP },
            createComponent: createComponent,
            // Les onglets cachés gardent leur contenu dans la page : une brique garde son état.
            defaultRenderer: 'always',
            locked: !Layout.may(state, 'resize'),
            disableDnd: !Layout.may(state, 'move'),
        });

        // ── La HAUTEUR : celle des briques, la PAGE défile d'un bloc (2026-12-15) ────────────────
        // La référence est la grille d'aujourd'hui : une brique a la hauteur déclarée (`h`, en
        // rangées) ou réglée à la main, celle qui suit son contenu (`slot.fit`) la hauteur de son
        // contenu ; une colonne additionne ses briques, une ligne prend la plus haute ; la
        // disposition prend ce total, et c'est la page qui défile. Tirer le bas d'une brique la
        // règle ELLE (gardée à la main) et pousse les suivantes, au lieu de reprendre la place à sa
        // voisine — le geste de la grille.
        var applying = false;
        /** Écart toléré entre deux mesures, en px : en deçà, rien ne bouge (arrondis). */
        var TOLERANCE = 1;
        // Panneau → hauteur réglée à la main (px), gardée avec la disposition.
        var hand = {};
        Object.keys(stored.hand || {}).forEach(function (id) {
            if (stored.hand[id] > 0) hand[id] = stored.hand[id];
        });
        var lastPlan = null;    // le dernier calage posé : `{total, sizes: [[groupe, px]…]}`
        // Panneau → px ajoutés à la mesure de son contenu : ce qui déborde encore une fois posé
        // (une marge qui s'échappe d'un enfant, un arrondi). Ne fait que croître, borné : un
        // débordement corrigé ne revient pas, et rien n'oscille.
        var slack = {};
        var SLACK_MAX = 12;
        function groupById(id) { return api.groups.filter(function (g) { return g.id === id; })[0]; }
        /** Le bas de l'enfant le plus bas du corps, marges comprises — la mesure de la grille
         *  (`wama-brick-layout.js`, `contentHeight`). */
        function contentHeight(body) {
            var bottom = 0;
            Array.prototype.forEach.call(body.children, function (child) {
                if (!child.offsetParent && global.getComputedStyle(child).position !== 'fixed') return;
                var margin = parseFloat(global.getComputedStyle(child).marginBottom) || 0;
                bottom = Math.max(bottom, child.offsetTop + child.offsetHeight + margin);
            });
            return bottom + (parseFloat(global.getComputedStyle(body).paddingBottom) || 0);
        }
        /** Tout ce qui, dans le groupe, n'est pas la place du corps — onglets, bordures, outils de
         *  la brique —, MESURÉ et non deviné : c'est l'écart qui laissait une barre de défilement
         *  de quelques px (essai du 2026-12-15). */
        function chromeOf(g, rec) {
            if (!rec.body.offsetParent) return null;
            var group = g.element.getBoundingClientRect().height;
            return group ? group - rec.body.getBoundingClientRect().height : null;
        }
        function wantOf(groupId) {
            var g = groupById(groupId);
            var panel = g && g.activePanel, rec = panel && frames[panel.id];
            var header = g && g.element.querySelector('.dv-tabs-and-actions-container');
            var top = header ? header.offsetHeight : 32;
            if (!rec) return top + LINE;
            if (hand[panel.id]) return hand[panel.id];
            // Comme dans la grille : suit son contenu ce que l'emplacement déclare (`fit`), et toute
            // brique de la colonne du volet (`followsContent`, `wama-brick-layout.js`).
            if (rec.slot.fit || rec.slot.zone === 'panel') {
                var chrome = chromeOf(g, rec);
                if (chrome === null) chrome = top + (rec.head.offsetHeight || 0) + 2;
                // + 1 px : le corps a une hauteur fractionnaire (positions de dockview), son
                // `clientHeight` arrondi ne doit pas passer sous le contenu.
                var natural = Math.ceil(chrome + Math.max(LINE, contentHeight(rec.body)) + 1 + (slack[panel.id] || 0));
                // Au volet, la borne de sa NATURE (`WamaLayout.fitLimit`, 2026-12-19) : aucune pour
                // une brique `content`, sa taille utile pour une `fill` ou une `scroll`.
                var limit = Layout.fitLimit(rec.slot, rec.slot.zone, global.innerHeight);
                return limit === Infinity ? natural
                    : Math.min(natural, Math.max(2 * LINE, Math.round(limit)));
            }
            return Math.max(2 * LINE, rec.slot.h ? rec.slot.h * ROW : 4 * LINE);
        }
        function across(orient) { return orient === 'HORIZONTAL' ? 'VERTICAL' : 'HORIZONTAL'; }
        function sum(list) { return list.reduce(function (a, b) { return a + b; }, 0); }
        /** La hauteur que demande un nœud de l'arbre : une colonne (`VERTICAL`) additionne, une
         *  ligne (`HORIZONTAL`) prend la plus haute. */
        function desired(node, orient) {
            if (node.type === 'leaf') return wantOf(node.data.id);
            var sizes = node.data.map(function (c) { return desired(c, across(orient)); });
            return orient === 'VERTICAL' ? sum(sizes) + GAP * (sizes.length - 1) : Math.max.apply(null, sizes);
        }
        /** Le calage, sans le poser : chaque groupe et sa hauteur, dans l'ordre de l'arbre. */
        function plan(node, orient, height, out) {
            if (node.type === 'leaf') { out.push([node.data.id, Math.round(height)]); return out; }
            if (orient === 'HORIZONTAL') {
                node.data.forEach(function (c) { plan(c, across(orient), height, out); });
                return out;
            }
            var sizes = node.data.map(function (c) { return desired(c, across(orient)); });
            // Une colonne plus courte que sa ligne : la place qui reste va à sa dernière brique.
            sizes[sizes.length - 1] += Math.max(0, height - sum(sizes) - GAP * (sizes.length - 1));
            node.data.forEach(function (c, i) { plan(c, across(orient), sizes[i], out); });
            return out;
        }
        function samePlan(a, b) {
            return !!(a && b) && Math.abs(a.total - b.total) <= TOLERANCE && a.sizes.length === b.sizes.length
                && a.sizes.every(function (s, i) {
                    return s[0] === b.sizes[i][0] && Math.abs(s[1] - b.sizes[i][1]) <= TOLERANCE;
                });
        }
        /** Caler la disposition sur ses briques. Un calage identique au dernier posé ne se repose
         *  pas : c'est ce qui coupe la boucle contenu ↔ disposition qui faisait dériver les
         *  hauteurs de quelques px. `force` : la largeur ou une frontière a changé. */
        function fitPage(force) {
            if (applying || !api.groups.length) return;
            var grid = api.toJSON().grid;
            var total = Math.ceil(desired(grid.root, grid.orientation));
            var next = { total: total, sizes: plan(grid.root, grid.orientation, total, []) };
            if (!force && samePlan(next, lastPlan)) return;
            applying = true;
            try {
                root.style.height = total + 'px';
                api.layout(root.clientWidth, total, true);
                next.sizes.forEach(function (s) {
                    var g = groupById(s[0]);
                    if (g) g.api.setSize({ height: s[1] });
                });
            } finally { applying = false; }
            lastPlan = next;
        }
        /** Une fois posé : une brique qui suit son contenu et déborde encore de quelques px reçoit
         *  ces px (au volet, le défilement au-delà de la borne est voulu : il reste). */
        function settleOverflow() {
            var grew = false;
            api.groups.forEach(function (g) {
                var panel = g.activePanel, rec = panel && frames[panel.id];
                if (!rec || hand[panel.id] || !(rec.slot.fit || rec.slot.zone === 'panel')) return;
                if (!rec.body.offsetParent) return;
                var over = rec.body.scrollHeight - rec.body.clientHeight;
                var room = (slack[panel.id] || 0) + over;
                if (over > 0 && room <= SLACK_MAX) { slack[panel.id] = room; grew = true; }
            });
            if (grew) fitSoon();
        }
        var fitFrame = null, fitForce = false;
        function fitSoon(force) {
            fitForce = fitForce || force === true;
            if (fitFrame) return;
            fitFrame = global.requestAnimationFrame(function () {
                var f = fitForce;
                fitFrame = null; fitForce = false;
                fitPage(f);
                // Après CHAQUE passe, même sans calage neuf : un contenu arrivé sans changer la
                // mesure peut déborder quand même.
                global.requestAnimationFrame(settleOverflow);
            });
        }
        global.addEventListener('resize', function () { fitSoon(true); });
        // Tirer une frontière HORIZONTALE : les briques dont le bas la touche sont celles qu'on
        // règle — de l'écart mesuré pendant le geste, ajouté à la hauteur posée ; les autres
        // reprennent la leur, la page s'allonge ou raccourcit. Une frontière VERTICALE ne règle
        // que des largeurs : dockview les garde.
        var sashDrag = null;
        root.addEventListener('pointerdown', function (e) {
            var sash = e.target.closest && e.target.closest('.dv-sash');
            if (!sash) return;
            var r = sash.getBoundingClientRect(), mid = r.top + r.height / 2;
            sashDrag = { above: [] };
            if (r.width <= r.height) return;
            api.groups.forEach(function (g) {
                var b = g.element.getBoundingClientRect();
                if (Math.abs(b.bottom - mid) <= GAP + 4 && b.left < r.right && b.right > r.left) {
                    sashDrag.above.push({ id: g.id, before: b.height });
                }
            });
        }, true);
        document.addEventListener('pointerup', function () {
            if (!sashDrag) return;
            var drag = sashDrag;
            sashDrag = null;
            var posed = {};
            (lastPlan ? lastPlan.sizes : []).forEach(function (s) { posed[s[0]] = s[1]; });
            drag.above.forEach(function (a) {
                var g = groupById(a.id);
                if (!g || !g.activePanel) return;
                var delta = g.element.getBoundingClientRect().height - a.before;
                if (Math.abs(delta) <= TOLERANCE) return;
                hand[g.activePanel.id] = Math.max(2 * LINE, Math.round((posed[a.id] || a.before) + delta));
            });
            save();
            fitPage(true);
        });
        /** Le contenu d'une brique qui suit son contenu change de taille : la page suit — au-delà
         *  de la tolérance seulement (un arrondi ne relance rien). */
        function watchContent(rec) {
            if (!global.ResizeObserver || !(rec.slot.fit || rec.slot.zone === 'panel')) return;
            var seen = new global.WeakMap();
            var sizes = new global.ResizeObserver(function (entries) {
                var moved = entries.some(function (entry) {
                    var h = entry.target.offsetHeight, was = seen.get(entry.target);
                    seen.set(entry.target, h);
                    return was === undefined || Math.abs(h - was) > TOLERANCE;
                });
                if (moved) fitSoon();
            });
            var watch = function () {
                Array.prototype.forEach.call(rec.body.children, function (child) { sizes.observe(child); });
            };
            watch();
            if (global.MutationObserver) {
                new global.MutationObserver(function () { watch(); fitSoon(); })
                    .observe(rec.body, { childList: true });
            }
        }

        var resizeTimer = null;
        function resized() {
            clearTimeout(resizeTimer);
            resizeTimer = setTimeout(function () { emit('resize'); }, 60);
        }

        // ── Poser la disposition DÉCLARÉE : lignes de la grille, colonne du volet, compositions
        function isRemoved(id) { return state.removed.indexOf(id) >= 0; }
        function stackOf(id) { return Layout.groupOf(state.nests, id); }
        function addPanel(slot, position) {
            frameOf(slot);
            return api.addPanel({ id: slot.id, component: 'brick', title: titleOf(slot.id),
                                  position: position });
        }
        function placeDeclared() {
            var visible = slots.filter(function (s) { return !isRemoved(s.id); });
            // Une brique composée : sa tête prend la place, les autres deviennent ses onglets (la
            // maquette en attente ne rend pas encore l'arbre — marche 4 de `WAMA_VOLETS §3-ter`).
            var heads = visible.filter(function (s) { var k = stackOf(s.id); return !k || k === s.id; });
            var grid = heads.filter(function (s) { return (s.zone || 'grid') !== 'panel'; });
            var column = heads.filter(function (s) { return s.zone === 'panel'; });
            // Le premier de chaque branche est posé avant ses voisins, puis chaque branche se
            // déploie : un voisin coupe le panneau qui la représente, dans le sens de la branche.
            function realize(node) {
                if (node.leaf) return;
                var direction = node.axis === 'y' ? 'below' : 'right';
                var previous = firstLeaf(node.children[0]);
                node.children.slice(1).forEach(function (child) {
                    var lead = firstLeaf(child);
                    addPanel(lead, { referencePanel: previous.id, direction: direction });
                    previous = lead;
                });
                node.children.forEach(realize);
            }
            var trees = [grid.length ? treeOf(grid) : null, column.length ? treeOf(column, 'y') : null]
                .filter(Boolean);
            trees.forEach(function (tree, i) {
                addPanel(firstLeaf(tree), i ? { direction: 'right' } : undefined);
            });
            trees.forEach(realize);
            Object.keys(state.nests).forEach(function (key) {
                if (!api.getPanel(key)) return;
                Layout.nestIds(state.nests[key]).forEach(function (id) {
                    if (id === key || isRemoved(id) || api.getPanel(id)) return;
                    var slot = slots.filter(function (s) { return s.id === id; })[0];
                    if (slot) addPanel(slot, { referencePanel: key, direction: 'within' });
                });
                api.getPanel(key).api.setActive();
            });
            // Les proportions déclarées : largeur en colonnes, hauteur en rangées.
            var width = root.clientWidth || 1200;
            grid.concat(column).forEach(function (s) {
                var panel = api.getPanel(s.id);
                if (!panel) return;
                // Le volet : un quart de la largeur (3 des 12 colonnes d'avant le 2026-12-20).
                panel.group.api.setSize({ width: Math.round(width * (s.zone === 'panel' ? COLUMNS / 4 : s.w) / COLUMNS),
                                          height: s.h * ROW });
            });
        }

        function save() {
            if (building) return;
            writeStore(opts.key + '.dock', { json: api.toJSON(), removed: state.removed, hand: hand });
        }
        function tellBricks() { document.dispatchEvent(new CustomEvent('wama:bricks')); }

        api.onDidLayoutChange(function () { save(); resized(); if (!applying && !sashDrag) fitSoon(); });
        if (api.onDidActivePanelChange) api.onDidActivePanelChange(fitSoon);
        // Fermer un onglet RETIRE la brique de la page (garée, jamais démontée) ; la palette ou
        // « Par défaut » la ramène.
        api.onDidRemovePanel(function (panel) {
            if (building || isRemoved(panel.id)) return;
            state.removed.push(panel.id);
            save();
            tellBricks();
        });

        function mountAll() {
            slots.forEach(function (s) {
                var rec = frameOf(s);
                if (rec.mounted) return;
                rec.mounted = true;
                if (opts.mount) opts.mount(rec);
                watchContent(rec);
            });
        }

        function build() {
            building = true;
            root.style.height = Math.max(320, global.innerHeight - root.getBoundingClientRect().top) + 'px';
            slots.forEach(frameOf);
            try {
                var restored = false;
                if (stored.json) {
                    try { api.fromJSON(stored.json); restored = true; }
                    catch (e) { console.warn('[dock] disposition gardée illisible, celle déclarée la remplace', e); }
                }
                if (!restored) { api.clear(); placeDeclared(); }
            } finally { building = false; }
            mountAll();
            showFrozen();
            fitPage(true);
            fitSoon();
            resized();
        }

        function showFrozen() {
            page.classList.toggle('is-frozen', state.frozen);
            root.classList.toggle('is-frozen', state.frozen);
        }
        function setFrozen(on) {
            state.frozen = !!on;
            api.updateOptions({ locked: !Layout.may(state, 'resize'), disableDnd: !Layout.may(state, 'move') });
            showFrozen();
            emit('layout', { frozen: state.frozen });
        }

        function reset() {
            writeStore(opts.key + '.dock', null);
            stored = {};
            state.removed = [];
            hand = {};
            building = true;
            try { api.clear(); placeDeclared(); } finally { building = false; }
            mountAll();
            tellBricks();
            fitPage(true);
            fitSoon();
            resized();
        }

        /** Le contenu d'une brique s'est retiré (l'aperçu sans card) : seule dans son groupe, le
         *  groupe se cache ; en onglet, elle reste — l'onglet dit qu'elle est là. */
        function setShown(id, on) {
            var panel = api.getPanel(id);
            if (frames[id]) frames[id].section.hidden = !on;
            if (panel && panel.group.panels.length === 1 && panel.group.api.setVisible) {
                panel.group.api.setVisible(!!on);
            }
        }

        function putBack(id) {
            var slot = slots.filter(function (s) { return s.id === id; })[0];
            if (!slot) return false;
            state.removed = state.removed.filter(function (k) { return k !== id; });
            if (!api.getPanel(id)) addPanel(slot, api.panels.length ? { direction: 'right' } : undefined);
            api.getPanel(id).api.setActive();
            save();
            tellBricks();
            fitSoon();
            return true;
        }
        function add(slot) {
            if (!slot || !slot.id) return false;
            if (!slots.some(function (s) { return s.id === slot.id; })) { slot.added = true; slots.push(slot); }
            var ok = putBack(slot.id);
            mountAll();
            return ok;
        }

        /** La disposition dans le VOCABULAIRE de WAMA (`wama-layout.js`) : l'arbre de dockview, et
         *  chaque brique dans la zone que déclare son emplacement — la colonne du volet, posée dans
         *  le même arbre par cette maquette, en est tirée. */
        function describe() {
            var tree = api.groups.length ? Layout.fromDock(api.toJSON().grid) : null;
            var zoneOf = {};
            slots.forEach(function (s) { zoneOf[s.id] = s.zone === 'panel' ? 'panel' : 'centre'; });
            var inZone = function (zone) { return function (id) { return (zoneOf[id] || 'centre') === zone; }; };
            var placed = Layout.bricksOf(tree);
            return {
                engine: 'dock', frozen: state.frozen,
                zones: { centre: Layout.prune(tree, inZone('centre')), panel: Layout.prune(tree, inZone('panel')) },
                edges: {},
                away: slots.filter(function (s) { return frames[s.id] && placed.indexOf(s.id) < 0; })
                    .map(function (s) { return s.id; }),
            };
        }

        return Layout.adopt({
            build: build,
            describe: describe,
            frozen: function () { return state.frozen; },
            setFrozen: setFrozen,
            reset: reset,
            saved: function () { return Promise.resolve(true); },
            setShown: setShown,
            bricks: function () {
                return slots.filter(function (s) { return frames[s.id]; }).map(function (s) {
                    // Ce que la brique refuse (`WamaLayout.limitsOf`) : la règle des gestes le lit ici.
                    return Object.assign({ id: s.id, brick: s.brick || s.kind || '', title: titleOf(s.id),
                             removed: isRemoved(s.id), added: !!s.added,
                             empty: frames[s.id].section.hidden, w: s.w, h: s.h }, Layout.limitsOf(s));
                });
            },
            putBack: putBack,
            add: add,
            // Glisser depuis la palette : pas dans la maquette — le « + » de la palette pose.
            dragIn: function () { return null; },
            elementOf: function (id) { return frames[id] ? frames[id].section : null; },
            /** Le moteur lui-même, pour l'essai depuis la console. */
            api: api,
        });
    }

    global.WamaDockLayout = { create: create };
})(window);
