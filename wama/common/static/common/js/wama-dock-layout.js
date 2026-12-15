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
 *   • SUPERPOSER = des ONGLETS : une pile gardée (`stacks`) devient un groupe à onglets, et on en
 *     forme d'autres en glissant un onglet au CENTRE d'un groupe ; à un BORD, on place à côté ;
 *   • FIGER : la disposition se verrouille (`locked`, `disableDnd`).
 *
 * ⚠ Essai du 2026-12-15 (`WAMA_VOLETS §3-ter`) : le centre défile d'un bloc et la molette passe ;
 * restent des barres de défilement de quelques px (arrondis), le réglage à la main d'une hauteur, la
 * colonne du volet posée DANS le centre au lieu du volet, la pile rendue en onglets.
 * ⚠ Maquette : la disposition se garde dans le NAVIGATEUR seulement (clé `<layout_key>.dock`), pas
 * par compte — la route `layout` garde la forme de la grille (`surfaces.clean_layout`), et la
 * convertir est une décision qui suit l'essai. Sous 768 px rien n'est encore prévu.
 */
(function (global) {
    'use strict';

    var CELL_HEIGHT = 46;
    var COLUMNS = 12;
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

    /** Les emplacements de la GRILLE en ARBRE de découpes, comme dockview les range : des lignes
     *  (`axis: 'y'`), chacune coupée en colonnes (`'x'`), et ainsi de suite — une découpe passe là
     *  où aucune brique ne la traverse. Une disposition qu'aucune découpe ne sépare se range dans
     *  l'ordre. `{leaf: slot}` ou `{axis, children}`. Pure (testée en V8). */
    function treeOf(slots, axis) {
        axis = axis || 'y';
        if (slots.length === 1) return { leaf: slots[0] };
        var parts = cut(slots, axis);
        if (parts.length < 2) { axis = other(axis); parts = cut(slots, axis); }
        if (parts.length < 2) {
            parts = slots.slice().sort(function (a, b) { return a[axis] - b[axis]; })
                .map(function (s) { return [s]; });
        }
        return { axis: axis, children: parts.map(function (part) { return treeOf(part, other(axis)); }) };
    }
    function other(axis) { return axis === 'y' ? 'x' : 'y'; }
    function cut(slots, axis) {
        var size = axis === 'y' ? 'h' : 'w';
        var parts = [], current = null, end = -Infinity;
        slots.slice().sort(function (a, b) { return a[axis] - b[axis]; }).forEach(function (s) {
            if (!current || s[axis] >= end) { current = []; parts.push(current); }
            current.push(s);
            end = Math.max(end, s[axis] + s[size]);
        });
        return parts;
    }
    function firstLeaf(node) { return node.leaf || firstLeaf(node.children[0]); }
    function leaves(node) {
        return node.leaf ? [node.leaf] : [].concat.apply([], node.children.map(leaves));
    }

    function create(opts) {
        var dv = global.dockview;
        var root = opts.root;
        var page = opts.page || root;
        var emit = opts.emit || function () {};
        var slots = (opts.slots || []).slice();
        var stored = readStore(opts.key + '.dock') || {};
        var state = {
            frozen: !!(opts.layout && opts.layout.frozen),
            removed: (stored.removed || []).slice(),
            stacks: (opts.layout && opts.layout.stacks) || {},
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
            locked: state.frozen,
            disableDnd: state.frozen,
        });

        // ── La HAUTEUR : celle des briques, la PAGE défile d'un bloc (2026-12-15) ────────────────
        // La référence est la grille d'aujourd'hui : une brique a la hauteur déclarée (`h`, en
        // rangées) ou réglée à la main, celle qui suit son contenu (`slot.fit`) la hauteur de son
        // contenu ; une colonne additionne ses briques, une ligne prend la plus haute ; la
        // disposition prend ce total, et c'est la page qui défile. Tirer le bas d'une brique la
        // règle ELLE (gardée à la main) et pousse les suivantes, au lieu de reprendre la place à sa
        // voisine — le geste de la grille.
        var applying = false;
        var hand = {};          // panneau → hauteur réglée à la main (px)
        var lastHeights = {};   // groupe → hauteur après le dernier calage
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
        function wantOf(groupId) {
            var g = groupById(groupId);
            var panel = g && g.activePanel, rec = panel && frames[panel.id];
            var header = g && g.element.querySelector('.dv-tabs-and-actions-container');
            var top = header ? header.offsetHeight : 32;
            if (!rec) return top + CELL_HEIGHT;
            if (hand[panel.id]) return hand[panel.id];
            // Comme dans la grille : suit son contenu ce que l'emplacement déclare (`fit`), et toute
            // brique de la colonne du volet (`followsContent`, `wama-brick-layout.js`).
            if (rec.slot.fit || rec.slot.zone === 'panel') {
                var natural = top + (rec.head.offsetHeight || 0) + Math.max(CELL_HEIGHT, Math.ceil(contentHeight(rec.body)));
                // Au volet, la borne de la grille : la moitié de la fenêtre, puis le corps défile
                // (`PANEL_FIT_SHARE`, 2026-11-18).
                return rec.slot.zone === 'panel'
                    ? Math.min(natural, Math.max(2 * CELL_HEIGHT, (global.innerHeight || 800) * 0.5)) : natural;
            }
            return Math.max(2, rec.slot.h || 4) * CELL_HEIGHT;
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
        function assign(node, orient, height) {
            if (node.type === 'leaf') {
                var g = groupById(node.data.id);
                if (g) g.api.setSize({ height: Math.round(height) });
                return;
            }
            if (orient === 'HORIZONTAL') {
                node.data.forEach(function (c) { assign(c, across(orient), height); });
                return;
            }
            var sizes = node.data.map(function (c) { return desired(c, across(orient)); });
            // Une colonne plus courte que sa ligne : la place qui reste va à sa dernière brique.
            sizes[sizes.length - 1] += Math.max(0, height - sum(sizes) - GAP * (sizes.length - 1));
            node.data.forEach(function (c, i) { assign(c, across(orient), sizes[i]); });
        }
        function snapshot() {
            lastHeights = {};
            api.groups.forEach(function (g) { lastHeights[g.id] = g.element.offsetHeight; });
        }
        function fitPage() {
            if (applying || !api.groups.length) return;
            var grid = api.toJSON().grid;
            var total = Math.ceil(desired(grid.root, grid.orientation));
            applying = true;
            try {
                root.style.height = total + 'px';
                api.layout(root.clientWidth, total, true);
                assign(grid.root, grid.orientation, total);
            } finally { applying = false; }
            snapshot();
        }
        var fitFrame = null;
        function fitSoon() {
            if (fitFrame) return;
            fitFrame = global.requestAnimationFrame(function () { fitFrame = null; fitPage(); });
        }
        global.addEventListener('resize', fitSoon);
        // Tirer une frontière : la brique AU-DESSUS est celle qu'on règle (son bord bas) ; les autres
        // reprennent leur hauteur, la page s'allonge ou raccourcit.
        var sashDrag = false;
        root.addEventListener('pointerdown', function (e) {
            if (e.target.closest && e.target.closest('.dv-sash')) sashDrag = true;
        }, true);
        document.addEventListener('pointerup', function () {
            if (!sashDrag) return;
            sashDrag = false;
            var changed = api.groups.filter(function (g) {
                return Math.abs(g.element.offsetHeight - (lastHeights[g.id] || 0)) > 2;
            }).sort(function (a, b) {
                return a.element.getBoundingClientRect().top - b.element.getBoundingClientRect().top;
            });
            if (changed.length && changed[0].activePanel) {
                hand[changed[0].activePanel.id] = changed[0].element.offsetHeight;
            }
            fitPage();
        });
        /** Le contenu d'une brique qui suit son contenu change de taille : la page suit. */
        function watchContent(rec) {
            if (!global.ResizeObserver || !(rec.slot.fit || rec.slot.zone === 'panel')) return;
            var sizes = new global.ResizeObserver(fitSoon);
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

        // ── Poser la disposition DÉCLARÉE : lignes de la grille, colonne du volet, piles ────────
        function isRemoved(id) { return state.removed.indexOf(id) >= 0; }
        function stackOf(id) {
            for (var key in state.stacks) {
                if (state.stacks[key].some(function (e) { return e.id === id; })) return key;
            }
            return null;
        }
        function addPanel(slot, position) {
            frameOf(slot);
            return api.addPanel({ id: slot.id, component: 'brick', title: titleOf(slot.id),
                                  position: position });
        }
        function placeDeclared() {
            var visible = slots.filter(function (s) { return !isRemoved(s.id); });
            // Une pile : sa tête prend la place, les autres deviennent ses onglets.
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
            Object.keys(state.stacks).forEach(function (key) {
                if (!api.getPanel(key)) return;
                state.stacks[key].forEach(function (e) {
                    if (e.id === key || isRemoved(e.id) || api.getPanel(e.id)) return;
                    var slot = slots.filter(function (s) { return s.id === e.id; })[0];
                    if (slot) addPanel(slot, { referencePanel: key, direction: 'within' });
                });
                api.getPanel(key).api.setActive();
            });
            // Les proportions déclarées : largeur en colonnes, hauteur en rangées.
            var width = root.clientWidth || 1200;
            grid.concat(column).forEach(function (s) {
                var panel = api.getPanel(s.id);
                if (!panel) return;
                panel.group.api.setSize({ width: Math.round(width * (s.zone === 'panel' ? 3 : s.w) / COLUMNS),
                                          height: s.h * CELL_HEIGHT });
            });
        }

        function save() {
            if (building) return;
            writeStore(opts.key + '.dock', { json: api.toJSON(), removed: state.removed });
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
            fitPage();
            resized();
        }

        function showFrozen() {
            page.classList.toggle('is-frozen', state.frozen);
            root.classList.toggle('is-frozen', state.frozen);
        }
        function setFrozen(on) {
            state.frozen = !!on;
            api.updateOptions({ locked: state.frozen, disableDnd: state.frozen });
            showFrozen();
            emit('layout', { frozen: state.frozen });
        }

        function reset() {
            writeStore(opts.key + '.dock', null);
            stored = {};
            state.removed = [];
            building = true;
            try { api.clear(); placeDeclared(); } finally { building = false; }
            mountAll();
            tellBricks();
            fitPage();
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

        return {
            build: build,
            frozen: function () { return state.frozen; },
            setFrozen: setFrozen,
            reset: reset,
            saved: function () { return Promise.resolve(true); },
            setShown: setShown,
            bricks: function () {
                return slots.filter(function (s) { return frames[s.id]; }).map(function (s) {
                    return { id: s.id, brick: s.brick || s.kind || '', title: titleOf(s.id),
                             removed: isRemoved(s.id), added: !!s.added,
                             empty: frames[s.id].section.hidden, w: s.w, h: s.h };
                });
            },
            putBack: putBack,
            add: add,
            // Glisser depuis la palette : pas dans la maquette — le « + » de la palette pose.
            dragIn: function () { return null; },
            elementOf: function (id) { return frames[id] ? frames[id].section : null; },
            /** Le moteur lui-même, pour l'essai depuis la console. */
            api: api,
        };
    }

    global.WamaDockLayout = { create: create, treeOf: treeOf, leaves: leaves };
})(window);
