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
 *   • la place se REMPLIT : la page tient dans la fenêtre, un voisin grandit quand on réduit l'autre
 *     (séparateurs entre groupes, jamais de trou) ;
 *   • SUPERPOSER = des ONGLETS : une pile gardée (`stacks`) devient un groupe à onglets, et on en
 *     forme d'autres en glissant un onglet au CENTRE d'un groupe ; à un BORD, on place à côté ;
 *   • RÉDUIRE : un panneau part au bord droit, en bande repliable (groupe de bord de dockview) ;
 *   • FIGER : la disposition se verrouille (`locked`, `disableDnd`).
 *
 * ⚠ Maquette : la disposition se garde dans le NAVIGATEUR seulement (clé `<layout_key>.dock`), pas
 * par compte — la route `layout` garde la forme de la grille (`surfaces.clean_layout`), et la
 * convertir est une décision qui suit l'essai. Sous 768 px rien n'est encore prévu.
 */
(function (global) {
    'use strict';

    var CELL_HEIGHT = 46;
    var COLUMNS = 12;
    /** Ce qui reste sous la page, en px : la marge du bas, le pied éventuel. */
    var BOTTOM_GAP = 16;
    var EDGE = 'right';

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

        // Les gestes de groupe, à droite de ses onglets : réduire au bord, ou en revenir.
        function createRightHeaderActionComponent(group) {
            var element = document.createElement('div');
            element.className = 'wama-dock-actions';
            var button = document.createElement('button');
            button.type = 'button';
            button.className = 'wama-dock-action';
            element.appendChild(button);
            function sync() {
                var onEdge = group.api.location && group.api.location.type === 'edge';
                button.title = onEdge ? 'Remettre dans la page' : 'Réduire au bord droit';
                button.innerHTML = onEdge ? '<i class="fas fa-arrow-left"></i>'
                                          : '<i class="fas fa-arrow-right-to-bracket"></i>';
            }
            button.addEventListener('click', function () {
                var panel = group.activePanel;
                if (!panel || state.frozen) return;
                if (group.api.location && group.api.location.type === 'edge') {
                    var home = api.groups.filter(function (g) {
                        return g !== group && (!g.api.location || g.api.location.type === 'grid');
                    })[0];
                    if (home) panel.api.moveTo({ group: home, position: 'left' });
                } else {
                    api.revealEdgeGroupWithData(EDGE, { groupId: group.id, panelId: panel.id });
                }
                sync();
            });
            return { element: element, init: sync, dispose: function () {} };
        }

        var api = dv.createDockview(root, {
            className: 'dockview-theme-wama',
            createComponent: createComponent,
            createRightHeaderActionComponent: createRightHeaderActionComponent,
            // Les onglets cachés gardent leur contenu dans la page : une brique garde son état.
            defaultRenderer: 'always',
            locked: state.frozen,
            disableDnd: state.frozen,
        });

        // ── La hauteur : la page tient dans la fenêtre ────────────────────────────────────────
        function fitHost() {
            var top = root.getBoundingClientRect().top + (global.scrollY || 0);
            var foot = document.querySelector('footer');
            var below = foot && global.getComputedStyle(foot).position === 'fixed' ? foot.offsetHeight : 0;
            root.style.height = Math.max(320, global.innerHeight - top - below - BOTTOM_GAP) + 'px';
        }
        global.addEventListener('resize', fitHost);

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

        api.onDidLayoutChange(function () { save(); resized(); });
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
            });
        }

        function build() {
            building = true;
            fitHost();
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
