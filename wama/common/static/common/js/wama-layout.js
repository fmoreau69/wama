/**
 * wama-layout.js — l'INTERFACE entre les pages de WAMA et les moteurs de disposition (2026-12-15,
 * `WAMA_VOLETS §3-ter`, décision de Fabien : « si on fait l'interface, on a les 2 librairies
 * utilisables »). Les moteurs — gridstack (`wama-brick-layout.js`) et dockview
 * (`wama-dock-layout.js`) — offrent le même contrat (`create(opts)`) ; ce module porte ce qui ne
 * dépend d'AUCUN d'eux : le VOCABULAIRE de WAMA pour dire une disposition, et les fonctions qui y
 * ramènent ce que chaque moteur sait de lui-même.
 *
 * Première marche : LIRE. Chaque moteur décrit sa disposition (`layout.describe()`) dans ce
 * vocabulaire ; une garde lit cette description, jamais l'intérieur d'une librairie
 * (`gridstackNode`, `toJSON`). Viendront le format gardé et les gestes composés, écrits une fois ici.
 *
 * Le vocabulaire (les mots décidés : placer à côté, superposer, imbriquer) — un NŒUD est :
 *   { brick: id }                  une brique ;
 *   { rows: [nœud, …] }            des nœuds placés l'un SOUS l'autre ;
 *   { columns: [nœud, …] }         des nœuds placés CÔTE À CÔTE ;
 *   { tabs: [id, …], active: id }  des briques SUPERPOSÉES, une seule visible (des onglets) ;
 *   { nest: [id, …] }              une brique IMBRIQUÉE : composée d'autres, toutes visibles, qui
 *                                  se déplacent d'un bloc (l'ancienne « pile », Fabien 2026-12-15).
 * Une description : `{ engine, frozen, zones: {centre, panel}, edges: {bord: nœud}, away: [id…] }`,
 * chaque zone un nœud ou `null`. Les fonctions ci-dessous sont PURES (testées en V8,
 * `tests_surfaces.LayoutInterfaceTest`).
 */
(function (global) {
    'use strict';

    /** Les emplacements d'une GRILLE (`{id, x, y, w, h}`) en ARBRE de découpes : des lignes
     *  (`axis: 'y'`), chacune coupée en colonnes (`'x'`), et ainsi de suite — une découpe passe là
     *  où aucune brique ne la traverse. Une disposition qu'aucune découpe ne sépare se range dans
     *  l'ordre. `{leaf: slot}` ou `{axis, children}`. */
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

    /** Un nœud ramené à sa forme UNIQUE : une découpe d'un seul enfant est cet enfant, une découpe
     *  dans le même sens que sa mère s'y fond, une superposition d'une brique est cette brique.
     *  Deux moteurs qui disposent pareil rendent alors le même nœud. */
    function normalize(node) {
        if (!node) return null;
        if (node.tabs) {
            return node.tabs.length === 1 ? { brick: node.tabs[0] }
                : { tabs: node.tabs.slice(), active: node.active || node.tabs[0] };
        }
        if (node.nest) return node.nest.length === 1 ? { brick: node.nest[0] } : { nest: node.nest.slice() };
        if (node.brick !== undefined) return { brick: node.brick };
        var dir = node.rows ? 'rows' : 'columns';
        var parts = [];
        node[dir].map(normalize).filter(Boolean).forEach(function (child) {
            if (child[dir]) parts.push.apply(parts, child[dir]); else parts.push(child);
        });
        if (!parts.length) return null;
        if (parts.length === 1) return parts[0];
        var out = {};
        out[dir] = parts;
        return out;
    }

    /** Les briques d'un nœud, dans l'ordre de lecture. */
    function bricksOf(node) {
        if (!node) return [];
        if (node.brick !== undefined) return [node.brick];
        if (node.tabs) return node.tabs.slice();
        if (node.nest) return node.nest.slice();
        return [].concat.apply([], (node.rows || node.columns).map(bricksOf));
    }

    /** Le nœud sans les briques que `keep(id)` écarte (une zone tirée d'un arbre qui en porte
     *  plusieurs). */
    function prune(node, keep) {
        if (!node) return null;
        if (node.brick !== undefined) return keep(node.brick) ? node : null;
        if (node.tabs || node.nest) {
            var key = node.tabs ? 'tabs' : 'nest', ids = node[key].filter(keep), out = {};
            if (!ids.length) return null;
            out[key] = ids;
            if (node.tabs) out.active = ids.indexOf(node.active) >= 0 ? node.active : ids[0];
            return out;
        }
        var dir = node.rows ? 'rows' : 'columns', kept = {};
        kept[dir] = node[dir].map(function (c) { return prune(c, keep); }).filter(Boolean);
        return normalize(kept);
    }

    /** Une grille (`[{id, x, y, w, h}]`) dans le vocabulaire ; `leafOf(id)` dit ce qu'une place
     *  porte (une brique, ou une brique imbriquée) — une brique seule par défaut. */
    function fromPlaces(places, leafOf) {
        if (!places.length) return null;
        leafOf = leafOf || function (id) { return { brick: id }; };
        function walk(t) {
            if (t.leaf) return leafOf(t.leaf.id);
            var out = {};
            out[t.axis === 'y' ? 'rows' : 'columns'] = t.children.map(walk);
            return out;
        }
        return normalize(walk(treeOf(places)));
    }

    /** L'arbre que garde dockview (`api.toJSON().grid`) dans le vocabulaire : une branche
     *  HORIZONTALE place ses enfants côte à côte, une VERTICALE l'un sous l'autre, et le sens
     *  alterne d'un niveau à l'autre ; un groupe de plusieurs panneaux les superpose. */
    function fromDock(grid) {
        if (!grid || !grid.root) return null;
        function across(o) { return o === 'HORIZONTAL' ? 'VERTICAL' : 'HORIZONTAL'; }
        function walk(node, orient) {
            if (node.type === 'leaf') {
                var views = (node.data && node.data.views) || [];
                return views.length > 1 ? { tabs: views.slice(), active: node.data.activeView || views[0] }
                    : (views.length ? { brick: views[0] } : null);
            }
            var out = {};
            out[orient === 'HORIZONTAL' ? 'columns' : 'rows'] = (node.data || [])
                .map(function (c) { return walk(c, across(orient)); }).filter(Boolean);
            return out;
        }
        return normalize(walk(grid.root, grid.orientation || 'HORIZONTAL'));
    }

    /** Deux nœuds disent-ils la même disposition ? (L'onglet actif d'une superposition est un
     *  état de lecture, pas de disposition : il ne compte pas.) */
    function same(a, b) {
        function key(n) {
            n = normalize(n);
            if (!n) return 'null';
            if (n.brick !== undefined) return 'b:' + n.brick;
            if (n.tabs) return 't(' + n.tabs.join(',') + ')';
            if (n.nest) return 'n(' + n.nest.join(',') + ')';
            var dir = n.rows ? 'rows' : 'columns';
            return dir + '(' + n[dir].map(key).join(',') + ')';
        }
        return key(a) === key(b);
    }

    /** Lisible d'un coup d'œil, pour un message de garde : `rows(columns(a,b),c)`. */
    function show(node) {
        node = normalize(node);
        if (!node) return '∅';
        if (node.brick !== undefined) return String(node.brick);
        if (node.tabs) return 'tabs(' + node.tabs.join(',') + ')';
        if (node.nest) return 'nest(' + node.nest.join(',') + ')';
        var dir = node.rows ? 'rows' : 'columns';
        return dir + '(' + node[dir].map(show).join(',') + ')';
    }

    // La disposition de la PAGE : chaque moteur s'y déclare à sa création (`adopt`) ; une garde ou
    // un geste commun la trouve là, quel que soit le moteur.
    var current = null;

    global.WamaLayout = {
        treeOf: treeOf, firstLeaf: firstLeaf, leaves: leaves,
        normalize: normalize, bricksOf: bricksOf, prune: prune,
        fromPlaces: fromPlaces, fromDock: fromDock, same: same, show: show,
        adopt: function (layout) { current = layout; return layout; },
        page: function () { return current; },
    };
})(window);
