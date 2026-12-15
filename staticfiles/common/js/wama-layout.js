/**
 * wama-layout.js — l'INTERFACE D'AGENCEMENT, entre les pages de WAMA et les moteurs d'agencement (2026-12-15,
 * `WAMA_VOLETS §3-ter`, décision de Fabien : « si on fait l'interface, on a les 2 librairies
 * utilisables »). Les moteurs — gridstack (`wama-brick-layout.js`) et dockview
 * (`wama-dock-layout.js`) — offrent le même contrat (`create(opts)`) ; ce module porte ce qui ne
 * dépend d'AUCUN d'eux : le VOCABULAIRE de WAMA pour dire une disposition, et les fonctions qui y
 * ramènent ce que chaque moteur sait de lui-même.
 *
 * Première marche : LIRE. Chaque moteur décrit sa disposition (`layout.describe()`) dans ce
 * vocabulaire ; une garde lit cette description, jamais l'intérieur d'une librairie
 * (`gridstackNode`, `toJSON`). Deuxième marche (même jour) : le FORMAT GARDÉ par compte, lu et
 * écrit ici (`fromStored`, `toStored`, plus bas). Troisième : les GESTES par leur nom, au CONTRAT
 * de tout moteur (`CONTRACT`, `missing`).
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
     *  où aucune brique ne la traverse. Des places qu'aucune découpe ne sépare — une brique vide
     *  cachée garde sa place, et celles du dessous sont remontées sur elle (passage du 2026-12-15 :
     *  les dix pages d'apps se lisaient « côte à côte ») — se lisent l'une SOUS l'autre, par rangée
     *  puis dans l'ordre donné. `{leaf: slot}` ou `{axis, children}`. */
    function treeOf(slots, axis) {
        axis = axis || 'y';
        if (slots.length === 1) return { leaf: slots[0] };
        var parts = cut(slots, axis);
        if (parts.length < 2) { axis = other(axis); parts = cut(slots, axis); }
        if (parts.length < 2) {
            axis = 'y';
            parts = slots.map(function (s, i) { return [s, i]; })
                .sort(function (a, b) { return (a[0].y - b[0].y) || (a[0].x - b[0].x) || (a[1] - b[1]); })
                .map(function (pair) { return [pair[0]]; });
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

    /** La COLONNE du volet (une seule colonne de grille) dans le vocabulaire : ses briques l'une
     *  sous l'autre, dans l'ordre de leurs rangées — deux places gardées à la même rangée (la
     *  grille les tasse) ne font jamais des briques côte à côte. */
    function fromColumn(places, leafOf) {
        if (!places.length) return null;
        leafOf = leafOf || function (id) { return { brick: id }; };
        var order = places.map(function (p, i) { return [p, i]; }).sort(function (a, b) {
            return (a[0].y - b[0].y) || (a[1] - b[1]);
        });
        return normalize({ rows: order.map(function (pair) { return leafOf(pair[0].id); }) });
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

    // ── Le FORMAT GARDÉ (2026-12-15) ─────────────────────────────────────────────────────────────
    // La disposition d'un compte se garde au serveur sous UNE forme, validée par `surfaces
    // .clean_layout` et lue par tout WAMA (agencements, « Par défaut », pages disposées) :
    //   { slots: {id: {x, y, w, h, zone, sized?}} | null, frozen, docked: {bord: [[id…]…]},
    //     stacks: {tête: [{id, h}…]}, removed: [id…], added: [clé…] }
    // Des places sur une grille de 12 colonnes (la colonne du volet : une seule) : la forme de
    // WAMA, pas l'intérieur d'une librairie — gridstack la lit telle quelle. Les deux fonctions
    // ci-dessous la traduisent dans le vocabulaire et retour, pour tout moteur qui pense en arbre.

    /** Les bords d'épinglage, dans l'ordre où ils se lisent. */
    var EDGES = ['top', 'bottom', 'left', 'right'];
    function isBand(edge) { return edge === 'top' || edge === 'bottom'; }

    /** La disposition GARDÉE `stored` d'une page dont les emplacements déclarés sont `slots`
     *  (`[{id, x, y, w, h, zone}]`, briques ajoutées comprises) dans le vocabulaire — ce que le
     *  moteur en service en montre à l'ouverture (`describe`), aux places près : une pile gardée
     *  n'est une brique imbriquée qu'à deux briques connues au moins (`buildAll`), une brique
     *  retirée n'est plus dans la disposition, une place gardée sans zone est dans la grille, et
     *  `has` dit les zones que la page porte (`{centre, panel}`, toutes deux par défaut) : faute
     *  de l'une, ses briques vont dans l'autre. */
    function fromStored(stored, slots, has) {
        stored = stored || {};
        has = has || { centre: true, panel: true };
        var saved = stored.slots || {}, removed = stored.removed || [];
        var keep = function (id) { return removed.indexOf(id) < 0; };
        var known = {};
        slots.forEach(function (s) { known[s.id] = true; });
        var groups = {}, headOf = {};
        Object.keys(stored.stacks || {}).forEach(function (key) {
            var ids = (stored.stacks[key] || []).map(function (e) { return e.id; })
                .filter(function (id) { return known[id] && !headOf[id]; });
            if (ids.length < 2) return;
            ids.forEach(function (id) { headOf[id] = ids[0]; });
            groups[ids[0]] = ids;
        });
        function leafOf(id) { return groups[id] ? { nest: groups[id].slice() } : { brick: id }; }
        var pinned = {}, edges = {};
        EDGES.forEach(function (edge) {
            var lines = ((stored.docked || {})[edge] || []).map(function (line) {
                var across = {};
                across[isBand(edge) ? 'columns' : 'rows'] = line.filter(function (id) { return known[id]; })
                    .map(function (id) { pinned[id] = true; return leafOf(headOf[id] || id); });
                return across;
            });
            var node = {};
            node[isBand(edge) ? 'rows' : 'columns'] = lines;
            var kept = lines.length ? prune(normalize(node), keep) : null;
            if (kept) edges[edge] = kept;
        });
        var inZone = { centre: [], panel: [] };
        slots.forEach(function (s) {
            if (pinned[s.id] || (headOf[s.id] && headOf[s.id] !== s.id)) return;
            var place = saved[s.id] || s;
            var zone = (place === s ? s.zone : place.zone) === 'panel' ? 'panel' : 'centre';
            if (!has[zone]) zone = zone === 'panel' ? 'centre' : 'panel';
            inZone[zone].push(zone === 'panel' ? { id: s.id, x: 0, y: place.y, w: 1, h: place.h }
                                               : { id: s.id, x: place.x, y: place.y, w: place.w, h: place.h });
        });
        return {
            frozen: !!stored.frozen,
            zones: { centre: prune(fromPlaces(inZone.centre, leafOf), keep),
                     panel: prune(fromColumn(inZone.panel, leafOf), keep) },
            edges: edges, away: [],
        };
    }

    /** L'inverse : une description (`{frozen, zones, edges}`) remise au FORMAT GARDÉ, pour un moteur
     *  qui pense en arbre. `sizeOf(id)` → `{w, h}` : la largeur relative et la hauteur en rangées
     *  de chaque brique (celles que le moteur mesure) ; `previous`, la disposition gardée d'avant
     *  — une brique hors des zones (épinglée, garée) y garde sa place. Les colonnes se partagent
     *  les 12 de la grille au prorata des largeurs, une colonne au moins chacune ; la colonne du
     *  volet n'en a qu'une : des briques côte à côte y passent l'une sous l'autre (`flattened`).
     *  Une SUPERPOSITION (`tabs`) n'a pas encore de forme gardée : elle se garde imbriquée, et
     *  `flattened` le dit. Rend `{layout, flattened: [id…]}`. */
    function toStored(desc, slots, sizeOf, previous) {
        previous = previous || {};
        var places = {}, stacks = {}, docked = {}, flattened = [];
        function sizeOfLeaf(node) {
            var ids = node.brick !== undefined ? [node.brick] : (node.nest || node.tabs);
            var s = sizeOf(ids[0]) || {};
            return { w: Math.max(1, s.w || 1), h: Math.max(1, Math.round(s.h || 1)), ids: ids };
        }
        function weight(node) {
            node = normalize(node);
            if (node.brick !== undefined || node.nest || node.tabs) return sizeOfLeaf(node).w;
            var ws = (node.rows || node.columns).map(weight);
            return node.rows ? Math.max.apply(null, ws) : ws.reduce(function (a, b) { return a + b; }, 0);
        }
        function leaf(node, zone, x, y, w) {
            var s = sizeOfLeaf(node);
            if (node.tabs) flattened.push(node.tabs[0]);
            if (s.ids.length > 1) {
                stacks[s.ids[0]] = s.ids.map(function (id) {
                    return { id: id, h: Math.max(1, Math.round((sizeOf(id) || {}).h || s.h)) };
                });
            }
            places[s.ids[0]] = { x: x, y: y, w: w, h: s.h, zone: zone };
            // Au volet, une hauteur réglée À LA MAIN (`sized`) le reste.
            var was = (previous.slots || {})[s.ids[0]];
            if (zone === 'panel' && was && was.sized) places[s.ids[0]].sized = true;
            return s.h;
        }
        /** Pose `node` à (x, y) sur `w` colonnes ; rend la hauteur posée, en rangées. */
        function place(node, zone, x, y, w) {
            node = normalize(node);
            if (node.brick !== undefined || node.nest || node.tabs) return leaf(node, zone, x, y, w);
            if (node.rows || w < node.columns.length) {
                if (node.columns) flattened.push(bricksOf(node)[0]);
                var top = 0;
                (node.rows || node.columns).forEach(function (c) { top += place(c, zone, x, y + top, w); });
                return top;
            }
            // Des colonnes : chacune sa part des colonnes, au prorata de sa largeur, une au moins.
            var ws = node.columns.map(weight), total = ws.reduce(function (a, b) { return a + b; }, 0);
            var exact = ws.map(function (v) { return Math.max(1, v * w / total); });
            var cols = exact.map(Math.floor), rest = w - cols.reduce(function (a, b) { return a + b; }, 0);
            exact.map(function (v, i) { return [v - cols[i], i]; })
                .sort(function (a, b) { return b[0] - a[0]; })
                .forEach(function (pair) { if (rest > 0) { cols[pair[1]] += 1; rest -= 1; } });
            while (rest < 0) {                           // trop de « une au moins » : la plus large cède
                var widest = cols.indexOf(Math.max.apply(null, cols));
                cols[widest] -= 1; rest += 1;
            }
            var left = x, tallest = 0;
            node.columns.forEach(function (c, i) {
                tallest = Math.max(tallest, place(c, zone, left, y, cols[i]));
                left += cols[i];
            });
            return tallest;
        }
        var zones = desc.zones || {};
        if (zones.centre) place(zones.centre, 'grid', 0, 0, 12);
        if (zones.panel) place(zones.panel, 'panel', 0, 0, 1);
        EDGES.forEach(function (edge) {
            var node = desc.edges && desc.edges[edge];
            if (!node) return;
            node = normalize(node);
            var lineNodes = node[isBand(edge) ? 'rows' : 'columns'] || [node];
            docked[edge] = lineNodes.map(function (line) {
                line = normalize(line);
                var heads = (line[isBand(edge) ? 'columns' : 'rows'] || [line]).map(function (n) {
                    n = normalize(n);
                    var ids = n.brick !== undefined ? [n.brick] : (n.nest || n.tabs || bricksOf(n));
                    if (n.nest || n.tabs) {
                        if (n.tabs) flattened.push(ids[0]);
                        stacks[ids[0]] = ids.map(function (id) {
                            return { id: id, h: Math.max(1, Math.round((sizeOf(id) || {}).h || 1)) };
                        });
                    }
                    return ids[0];
                });
                return heads;
            });
        });
        // Ce qui n'est plus dans la disposition : épinglé (sa place d'avant reste la sienne),
        // dans une autre fenêtre, ou RETIRÉ.
        var present = {};
        [zones.centre, zones.panel].concat(EDGES.map(function (e) { return desc.edges && desc.edges[e]; }))
            .forEach(function (n) { bricksOf(n).forEach(function (id) { present[id] = true; }); });
        var away = desc.away || [], removed = [];
        var before = previous.slots || {};
        slots.forEach(function (s) {
            if (!places[s.id] && (before[s.id] || !present[s.id])) {
                var p = before[s.id] || s;
                places[s.id] = { x: p.x, y: p.y, w: p.w, h: p.h, zone: (p.zone === 'panel' ? 'panel' : 'grid') };
            }
            if (!present[s.id] && away.indexOf(s.id) < 0) removed.push(s.id);
        });
        return {
            layout: { slots: places, frozen: !!desc.frozen, docked: docked, stacks: stacks, removed: removed },
            flattened: flattened,
        };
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

    /** Le CONTRAT d'un moteur d'agencement : ce que l'objet que rend `create(opts)` offre, quel que
     *  soit le moteur — monter, LIRE (`describe` ; `kept` : ce qu'il garde, au format gardé ;
     *  `places` : les places montrées, au même vocabulaire),
     *  figer, revenir au défaut, la palette, et les GESTES par leur nom :
     *    move(id, {zone, x, y, w?, h?})   placer une brique (son panneau) — le glisser, la poignée ;
     *    nest(id, into) / unnest(id)       imbriquer, désimbriquer ;
     *    pin(id, bord, à côté de?)         épingler à un bord ('' : revenir dans la page) ;
     *    remove(id) / putBack(id) / add(slot)   retirer, remettre, ajouter ;
     *    openWindow(id) / closeWindow(id)  une autre fenêtre.
     *  Ce qu'il manque à un moteur se lit par `missing(moteur)` (une garde le liste). */
    var CONTRACT = ['build', 'describe', 'kept', 'places', 'frozen', 'setFrozen', 'reset', 'saved', 'setShown',
                    'bricks', 'putBack', 'add', 'dragIn', 'elementOf', 'move', 'nest', 'unnest', 'pin',
                    'remove', 'openWindow', 'closeWindow'];
    function missing(layout) {
        return CONTRACT.filter(function (name) { return !layout || typeof layout[name] !== 'function'; });
    }

    // La disposition de la PAGE : chaque moteur s'y déclare à sa création (`adopt`) ; une garde ou
    // un geste commun la trouve là, quel que soit le moteur.
    var current = null;

    global.WamaLayout = {
        treeOf: treeOf, firstLeaf: firstLeaf, leaves: leaves,
        normalize: normalize, bricksOf: bricksOf, prune: prune,
        fromPlaces: fromPlaces, fromColumn: fromColumn, fromDock: fromDock, same: same, show: show,
        fromStored: fromStored, toStored: toStored,
        CONTRACT: CONTRACT, missing: missing,
        adopt: function (layout) { current = layout; return layout; },
        page: function () { return current; },
    };
})(window);
