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
 * de tout moteur (`CONTRACT`, `missing`). Quatrième : les BORDS d'épinglage, communs à tout moteur
 * (`docks`, `edges(host)`) — un moteur ne fournit que de quoi sortir un panneau de sa zone et l'y
 * remettre. Cinquième : la brique IMBRIQUÉE (`nests(host)`) — la liste, l'ordre, les poids et la
 * tête d'une pile ; le moteur ne fait que poser un panneau seul ou une pile dans sa zone. Sixième :
 * les AUTRES FENÊTRES (`windows(host)`, `popup`) — le moteur ne fait que sortir le panneau et l'y
 * remettre. Septième (2026-12-21, marche 3 de `WAMA_VOLETS §3-ter`) : SUPERPOSER en onglets — la
 * forme gardée (`tabs`), la place d'un onglet, et la GRAMMAIRE DE DÉPÔT décidée par Fabien, la même
 * partout : l'onglet (le titre) d'une brique SUPERPOSE, à la place que montre le trait ; un bord
 * intérieur pose À CÔTÉ ; une frontière jointe INSÈRE entre les deux ; le vide de la grille POSE
 * (le magnétisme) ; un bord de page n'ÉPINGLE plus — figer est un geste explicite, l'épingle.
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
    //     stacks: {tête: [{id, h}…]}, tabs: {tête: {ids: [id…], active}}, removed: [id…], added: [clé…] }
    // Des places sur une grille de 48 colonnes (la colonne du volet : une seule) : la forme de
    // WAMA, pas l'intérieur d'une librairie — gridstack la lit telle quelle. Les deux fonctions
    // ci-dessous la traduisent dans le vocabulaire et retour, pour tout moteur qui pense en arbre.
    // 48 depuis le 2026-12-20 (décision de Fabien, la bande en largeur), 12 avant : la forme gardée
    // dit son unité (`columns`) ; une place qui ne la dit pas est en douzièmes (`surfaces.grid_factor`,
    // `inColumns`).

    /** Colonnes de la grille : `surfaces.GRID_COLUMNS`, que la page passe aux moteurs (`columns`) —
     *  ce défaut ne sert qu'à qui ne la passe pas, et un test le confronte au serveur. */
    var COLUMNS = 48;
    /** L'unité d'une place écrite avant le 2026-12-20 (`surfaces.LEGACY_GRID_COLUMNS`). */
    var LEGACY_COLUMNS = 12;
    /** La hauteur d'une RANGÉE de la grille, en px : `surfaces.ROW_HEIGHT` (11,5 depuis le
     *  2026-12-21, décision de Fabien : « affiner comme on a fait pour la largeur »), que la page
     *  passe aux moteurs (`rowHeight`) — ce défaut ne sert qu'à qui ne la passe pas. */
    var ROW_HEIGHT = 11.5;
    /** La rangée d'une place écrite avant le 2026-12-21 (`surfaces.LEGACY_ROW_HEIGHT`). */
    var LEGACY_ROW_HEIGHT = 46;

    /** Les places `slots` (`{id: {x, y, w, h, zone}}`) écrites sur `from` colonnes — des douzièmes
     *  s'il n'est pas dit —, dans l'unité de `to` : la règle de `surfaces.grid_factor`, pour une
     *  disposition que ce NAVIGATEUR a gardée (le serveur convertit les siennes). La colonne du volet
     *  n'a pas d'unité ; une unité qui ne divise pas la grille rend null (la place ne se devine pas). */
    function inColumns(slots, from, to) {
        from = from || LEGACY_COLUMNS;
        to = to || COLUMNS;
        if (!slots || from === to) return slots || null;
        if (to % from) return null;
        var k = to / from, out = {};
        Object.keys(slots).forEach(function (id) {
            var p = slots[id] || {}, q = {};
            Object.keys(p).forEach(function (f) { q[f] = p[f]; });
            if ((p.zone || 'grid') === 'grid') { q.x = p.x * k; q.w = p.w * k; }
            out[id] = q;
        });
        return out;
    }

    /** Les places `slots` dont les rangs et hauteurs (`y`, `h`) sont écrits en rangées de `from` px
     *  — 46 s'il n'est pas dit —, dans les rangées de `to` px : la règle de `surfaces.row_factor`,
     *  pour une disposition que ce NAVIGATEUR a gardée ou qu'il reçoit telle quelle. Les deux zones
     *  (la colonne du volet compte en rangées comme la grille). Une rangée qui n'est pas un multiple
     *  entier de celle du jour rend null (une hauteur ne se devine pas). */
    function inRows(slots, from, to) {
        from = from || LEGACY_ROW_HEIGHT;
        to = to || ROW_HEIGHT;
        if (!slots || from === to) return slots || null;
        var k = from / to;
        if (k < 1 || k !== Math.round(k)) return null;
        var out = {};
        Object.keys(slots).forEach(function (id) {
            var p = slots[id] || {}, q = {};
            Object.keys(p).forEach(function (f) { q[f] = p[f]; });
            q.y = p.y * k; q.h = p.h * k;
            out[id] = q;
        });
        return out;
    }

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
        // Les piles gardées, par la règle commune (`cleanStacks` : une brique dans une seule pile,
        // deux au moins, la tête est la première) — elle était recopiée ici jusqu'au 2026-12-16.
        var groups = {}, headOf = {}, piles = cleanStacks(stored.stacks, known);
        Object.keys(piles).forEach(function (head) {
            groups[head] = piles[head].map(function (e) { headOf[e.id] = head; return e.id; });
        });
        // Les groupes d'ONGLETS gardés (2026-12-21), par la même règle (`cleanTabs`) : une brique
        // déjà dans une pile n'y entre pas.
        var tabbed = cleanTabs(stored.tabs, known, headOf);
        Object.keys(tabbed).forEach(function (head) {
            tabbed[head].ids.forEach(function (id) { headOf[id] = head; });
        });
        function leafOf(id) {
            if (groups[id]) return { nest: groups[id].slice() };
            return tabbed[id] ? { tabs: tabbed[id].ids.slice(), active: tabbed[id].active } : { brick: id };
        }
        var pinned = {};
        var edges = edgeNodes(stored.docked, function (id) {
            if (!known[id]) return null;
            pinned[id] = true;
            return leafOf(headOf[id] || id);
        }, keep);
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
     *  les `columns` de la grille (`COLUMNS` à défaut) au prorata des largeurs, une colonne au moins
     *  chacune ; la colonne du
     *  volet n'en a qu'une : des briques côte à côte y passent l'une sous l'autre (`flattened`).
     *  Une SUPERPOSITION (`tabs`) se garde telle quelle depuis le 2026-12-21 (`tabs`, l'onglet
     *  ouvert compris). Rend `{layout, flattened: [id…]}`. */
    function toStored(desc, slots, sizeOf, previous, columns) {
        previous = previous || {};
        columns = columns || COLUMNS;
        var places = {}, stacks = {}, tabs = {}, docked = {}, flattened = [];
        /** Le groupe de la feuille `node` (une pile, des onglets) gardé sous sa tête `ids[0]`. */
        function group(node, ids, rows) {
            if (node.tabs) {
                tabs[ids[0]] = { ids: ids.slice(), active: ids.indexOf(node.active) >= 0 ? node.active : ids[0] };
            } else if (ids.length > 1) {
                stacks[ids[0]] = ids.map(function (id) {
                    return { id: id, h: Math.max(1, Math.round((sizeOf(id) || {}).h || rows)) };
                });
            }
        }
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
            group(node, s.ids, s.h);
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
        if (zones.centre) place(zones.centre, 'grid', 0, 0, columns);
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
                    if (n.nest || n.tabs) group(n, ids, 1);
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
            layout: { slots: places, columns: columns, frozen: !!desc.frozen, docked: docked, stacks: stacks,
                      tabs: tabs, removed: removed },
            flattened: flattened,
        };
    }

    // ── Quatrième marche : les BORDS (2026-12-15) ────────────────────────────────────────────────
    // Épingler un panneau à un bord de la fenêtre ne dépend d'aucune librairie : le CADRE fixe des
    // bords, les LIGNES de panneaux de chaque bord, la poignée qui retaille une ligne, le menu
    // « Garder ce panneau à l'écran ». Sortis du moteur gridstack, où ils vivaient depuis le
    // 2026-10-26, pour que tout moteur les ait tels quels : un moteur ne fournit que de quoi SORTIR
    // un panneau de sa zone et l'y REMETTRE (`edges(host)`, plus bas).

    /** Les bords gardés (`docked`) dans le vocabulaire : par bord, des lignes de panneaux — une
     *  bande en haut ou en bas, une colonne à gauche ou à droite. `leafOf(id)` : le nœud du panneau
     *  `id` (null : inconnu, il ne compte pas) ; `keep(id)` : la brique est encore dans la
     *  disposition. */
    function edgeNodes(docked, leafOf, keep) {
        var out = {};
        EDGES.forEach(function (edge) {
            var lines = ((docked || {})[edge] || []).map(function (line) {
                var across = {};
                across[isBand(edge) ? 'columns' : 'rows'] = line.map(leafOf).filter(Boolean);
                return across;
            });
            var node = {};
            node[isBand(edge) ? 'rows' : 'columns'] = lines;
            var kept = lines.length ? prune(normalize(node), keep) : null;
            if (kept) out[edge] = kept;
        });
        return out;
    }

    /** L'ÉPINGLAGE en LIGNES (2026-10-27, Fabien : un petit élément « se placerait à côté, collé
     *  au transport ») : `{bord: [[panneau, …], …]}` — en haut et en bas des lignes de panneaux
     *  côte à côte, à gauche et à droite des colonnes (`surfaces._clean_docked`). Chaque fonction
     *  rend un NOUVEL objet. Pures (testées en V8). */
    var Docks = {
        /** Le bord d'un panneau, '' s'il n'est pas épinglé. */
        edgeOf: function (docked, key) {
            for (var edge in docked || {}) {
                if (docked[edge].some(function (row) { return row.indexOf(key) >= 0; })) return edge;
            }
            return '';
        },
        /** Le panneau retiré de son bord ; une ligne vidée disparaît. */
        without: function (docked, key) {
            var out = {};
            Object.keys(docked || {}).forEach(function (edge) {
                var rows = docked[edge].map(function (row) {
                    return row.filter(function (id) { return id !== key; });
                }).filter(function (row) { return row.length; });
                if (rows.length) out[edge] = rows;
            });
            return out;
        },
        /** La tête d'une pile a changé : son épinglage la suit, à la même place. */
        renamed: function (docked, from, to) {
            var out = {};
            Object.keys(docked || {}).forEach(function (edge) {
                out[edge] = docked[edge].map(function (row) {
                    return row.map(function (id) { return id === from ? to : id; });
                });
            });
            return out;
        },
        /** Épingle un panneau : à CÔTÉ de `beside` (dans sa ligne, juste après — juste avant si
         *  `before`), sinon sur une ligne neuve au bord EXTÉRIEUR — le plus près du bord de la
         *  fenêtre. */
        put: function (docked, key, edge, beside, before) {
            var out = Docks.without(docked, key);
            var rows = out[edge] = out[edge] || [];
            for (var i = 0; beside && i < rows.length; i++) {
                var at = rows[i].indexOf(beside);
                if (at >= 0) { rows[i].splice(before ? at : at + 1, 0, key); return out; }
            }
            if (edge === 'bottom' || edge === 'right') rows.push([key]); else rows.unshift([key]);
            return out;
        },
        /** Deux panneaux dans la même ligne ? */
        together: function (docked, a, b) {
            var edge = Docks.edgeOf(docked, a);
            return !!edge && docked[edge].some(function (row) {
                return row.indexOf(a) >= 0 && row.indexOf(b) >= 0;
            });
        },
    };

    // GARDER un panneau à l'écran : ÉPINGLÉ à un bord de la fenêtre (2026-10-26, demande de
    // Fabien : « locker le transport […] pour qu'il ne défile pas avec la page », puis le jour
    // même : à gauche et à droite aussi, une colonne fixe pendant que le centre défile). Une bande
    // en haut ou en bas, une colonne à gauche ou à droite ; plusieurs panneaux sur un même bord se
    // rangent l'un après l'autre. Jamais « sur place » au milieu de la page : on choisit un BORD.
    // Gardé avec la disposition (`docked`) : une préférence de LECTURE, valable aussi en lecture
    // seule et disposition figée — pour une brique qui le DÉCLARE (`dockable`, le transport) ou un
    // panneau déjà épinglé ; disposition modifiable, pour tout panneau.
    var EDGE_CHOICES = [
        ['top', 'fa-arrow-up', 'En haut de la fenêtre'],
        ['bottom', 'fa-arrow-down', 'En bas de la fenêtre'],
        ['left', 'fa-arrow-left', 'À gauche — une colonne fixe'],
        ['right', 'fa-arrow-right', 'À droite — une colonne fixe'],
        ['', 'fa-arrows-up-down', 'Dans la page — défile avec elle'],
    ];
    var EDGE_SAID = { top: 'Épinglé en haut de la fenêtre', bottom: 'Épinglé en bas de la fenêtre',
                      left: 'Épinglé à gauche', right: 'Épinglé à droite' };
    /** Une colonne (gauche, droite) n'a pas sa place sur une fenêtre de téléphone. */
    function isSide(edge) { return edge === 'left' || edge === 'right'; }

    /** Un menu de titre, sous le bouton qui l'ouvre (le menu commun des cards). */
    function menuAt(btn, entries, title) {
        var r = btn.getBoundingClientRect();
        if (global.WamaCardMenu) global.WamaCardMenu.ouvrir(r.left, r.bottom + 4, entries, title);
    }

    /** Les BORDS d'une page, pour tout moteur. `host` — ce que le moteur fournit :
     *    layout                  la disposition (`docked`, `stacks`, `frozen`) — le même objet que le
     *                            moteur, que les bords lisent et dont ils changent `docked` ;
     *    dockEdges               les bords que le serveur applique (`surfaces.DOCK_EDGES`) ;
     *    frameHost               l'élément où poser le cadre ;
     *    panels()                les panneaux de la page (une brique, ou la tête de sa pile) ;
     *    elementOf(key)          l'élément d'un panneau ;
     *    lift(key)               le SORT de sa zone : rend sa place (`{x, y, w, h, …}`, celle du
     *                            moteur), ou null s'il n'est dans aucune ;
     *    land(key, place)        l'y REMET, à cette place ;
     *    span(place, side)       `{field: 'w'|'h', unit, max}` — en travers d'une colonne (`side`)
     *                            ou d'une bande : le champ de la place, les px d'une case, le plus
     *                            de cases ;
     *    wide()                  la page tient sur plusieurs colonnes (pas un téléphone) ;
     *    rowWidthOf(id)          la largeur que déclare une brique dans une ligne PARTAGÉE (`rowWidth`) ;
     *    labelOf(key), shownOf(key), openWindow(key)   le nom, s'il montre quelque chose, une fenêtre ;
     *    titles(key), cellAt(x, y, size), placeOf(key), nest(own, other, place), moveTo(key, cell),
     *    keyOf(id)               ce que le GLISSER vise dans la page (plus bas) ;
     *    quietly(fn)             `fn` n'est pas un geste : rien de ce qu'elle bouge ne se garde ;
     *    pinned()                un panneau a changé de bord : la disposition se garde ;
     *    keep()                  une ligne a été retaillée : les places et la disposition se gardent ;
     *    resized()               les bords ont changé de taille.
     *  Rend `{frame, regions, apply, release, releaseAll, docked(key), forget(key), pin(docked),
     *  menu(key, btn), allowed(edge), said(edge), margins}`. */
    function edges(host) {
        var layout = host.layout;
        var choices = EDGE_CHOICES.filter(function (c) {
            return !c[0] || !host.dockEdges || host.dockEdges.indexOf(c[0]) >= 0;
        });
        // Un panneau ÉPINGLÉ quitte sa zone — la page se referme derrière lui — et y retrouve SA
        // place quand on le désépingle : elle est gardée ici, et dans la disposition du compte.
        var places = {};

        // Le CADRE des bords (2026-10-27, Fabien : « une garde permanente pour ne jamais avoir
        // d'élément masqué par le header ou le pied de page », et de même pour les volets). UN
        // seul élément fixe, borné par l'en-tête, le pied et les deux volets — les marges que lit
        // la frontière des volets (`wama-panel-toggle.css`) ; un panneau épinglé est DÉPLACÉ dans
        // la région de son bord, comme il passe d'une zone à l'autre. Rien ne se place panneau par
        // panneau : rien ne peut passer sous l'en-tête, le pied ou un volet.
        var frame = document.createElement('div');
        frame.className = 'wama-dock-frame';
        var regions = {};
        ['top', 'left', 'right', 'bottom'].forEach(function (edge) {
            var region = document.createElement('div');
            region.className = 'wama-dock-region';
            region.dataset.edge = edge;
            frame.appendChild(region);
            regions[edge] = region;
        });
        host.frameHost.appendChild(frame);
        // La page s'écarte de ce que chaque bord occupe — relu quand une région change de taille
        // (une bande plafonnée à la hauteur de la fenêtre, une colonne bornée par sa largeur).
        if (global.ResizeObserver) {
            var watcher = new global.ResizeObserver(function () { margins(); });
            Object.keys(regions).forEach(function (edge) { watcher.observe(regions[edge]); });
        }

        function clear(el) {
            el.classList.remove('is-docked', 'is-fit');
            choices.forEach(function (c) { if (c[0]) el.classList.remove('is-docked-' + c[0]); });
            el.style.removeProperty('--wama-fit-width');
            delete el.dataset.docked;
        }
        /** La taille d'un panneau épinglé se LIT dans sa place — cases × taille d'une case, en
         *  travers d'une bande ou d'une colonne —, jamais mesurée sur l'élément : reconstruit à
         *  l'instant (« Détacher », « Empiler », rechargement), il n'a pas encore sa hauteur, et la
         *  mesure rendait une cellule (46 px) — la bande s'écrasait sur le pied (relevé par Fabien le
         *  2026-10-27, reproduit sur le live). */
        function sizeOf(place, edge) {
            var s = host.span(place, isSide(edge));
            return Math.round(place[s.field] * s.unit);
        }
        /** La largeur qu'un panneau prend dans une ligne de bande quand il la PARTAGE : celle que
         *  ses briques déclarent (`rowWidth` — l'écriture à la lecture, un menu, à côté du
         *  transport), si toutes la déclarent ; sinon il partage la ligne avec les autres. */
        function fitWidthOf(key) {
            var widths = (layout.stacks[key] || [{ id: key }]).map(function (e) {
                return host.rowWidthOf(e.id) || '';
            });
            if (!widths.every(Boolean)) return '';
            return widths.length === 1 ? widths[0] : 'max(' + widths.join(', ') + ')';
        }
        /** Pose chaque panneau épinglé dans sa LIGNE, au bord gardé (`docked`), dans l'ordre gardé.
         *  Une ligne prend la taille de son PREMIER panneau (2026-10-28, Fabien : la taille du plus
         *  grand laissait un vide sous le transport quand l'écriture à la lecture, plus haute, se
         *  posait à côté) : ce qu'on pose « à côté » s'aligne sur ce qui était là. La poignée de la
         *  ligne la retaille sur place (`resizeRow`). Une colonne n'a pas sa place sur une fenêtre
         *  de téléphone : le panneau y reste dans la page. */
        function apply() {
            var narrow = !host.wide();
            var placed = {};                // panneau → le bord qu'il occupe
            host.quietly(function () {      // la page qui se referme n'est pas un geste à garder
                host.panels().forEach(function (key) {
                    var el = host.elementOf(key);
                    var edge = Docks.edgeOf(layout.docked, key);
                    if (narrow && isSide(edge)) edge = '';
                    if (!edge) { release(key, el); return; }
                    if (!places[key]) {
                        var place = host.lift(key);
                        if (place) places[key] = place;
                    }
                    if (!places[key]) return;   // hors de toute zone : rien à épingler
                    var fit = isSide(edge) ? '' : fitWidthOf(key);
                    el.classList.toggle('is-fit', !!fit);
                    if (fit) el.style.setProperty('--wama-fit-width', fit);
                    else el.style.removeProperty('--wama-fit-width');
                    el.dataset.docked = edge;
                    el.classList.add('is-docked');
                    choices.forEach(function (c) {
                        if (c[0]) el.classList.toggle('is-docked-' + c[0], c[0] === edge);
                    });
                    placed[key] = edge;
                });
                Object.keys(regions).forEach(function (edge) {
                    var region = regions[edge], rows = [];
                    (layout.docked[edge] || []).forEach(function (ids) {
                        var row = document.createElement('div'), head = '', count = 0;
                        row.className = 'wama-dock-row';
                        ids.forEach(function (key) {
                            if (placed[key] !== edge) return;
                            row.appendChild(host.elementOf(key));
                            head = head || key;
                            count += 1;
                        });
                        if (!head) return;
                        row.dataset.head = head;
                        // Partagée : un panneau qui déclare sa largeur (`rowWidth`) la prend ; seul,
                        // il remplit la ligne.
                        row.classList.toggle('is-shared', count > 1);
                        row.style.setProperty('--wama-row-size', sizeOf(places[head], edge) + 'px');
                        // La POIGNÉE, au bord intérieur de la ligne (côté page) : on la tire pour
                        // retailler la ligne sur place (2026-10-28).
                        var grip = document.createElement('div');
                        grip.className = 'wama-dock-resize';
                        grip.title = 'Glisser pour retailler';
                        row.appendChild(grip);
                        rows.push(row);
                    });
                    while (region.firstChild) region.removeChild(region.firstChild);
                    rows.forEach(function (row) { region.appendChild(row); });
                });
            });
            margins();
            host.resized();
        }
        /** Désépinglé : le panneau retrouve SA place dans sa zone (le moteur écarte les autres). */
        function release(key, el) {
            var place = places[key];
            clear(el || host.elementOf(key));
            if (!place) return;
            delete places[key];
            host.land(key, place);
        }
        /** Tous les panneaux épinglés rendus à leur zone (avant de la réordonner). */
        function releaseAll() {
            Object.keys(places).forEach(function (key) { release(key); });
        }
        /** Ce que chaque bord occupe — la taille de sa RÉGION, où les panneaux se rangent l'un
         *  après l'autre : la page s'en écarte. Posé sur le corps : la colonne du volet le lit aussi. */
        function margins() {
            Object.keys(regions).forEach(function (edge) {
                var region = regions[edge];
                var used = isSide(edge) ? region.offsetWidth : region.offsetHeight;
                document.body.style.setProperty('--wama-dock-' + edge, used + 'px');
            });
        }
        global.addEventListener('resize', function () { if (host.panels().length) apply(); });

        /** RETAILLER une ligne épinglée sur place (2026-10-28, Fabien : un panneau épinglé ne se
         *  retaillait qu'en le rendant à la page). La taille suit le pointeur pendant le geste ; au
         *  lâcher elle s'aligne sur les cases (rangées pour une bande, colonnes pour une colonne) et
         *  se garde dans la place du PREMIER panneau de la ligne — la même source que sa taille
         *  (`sizeOf`), et celle qu'il retrouve rendu à la page. */
        function resizeRow(row, px) {
            var key = row.dataset.head, place = places[key];
            if (!place) return;
            var s = host.span(place, isSide(Docks.edgeOf(layout.docked, key)));
            place[s.field] = Math.max(1, Math.min(s.max, Math.round(px / s.unit)));
            host.keep();
            apply();
        }
        if (global.WamaGestures) {
            global.WamaGestures.track(frame, {
                touchAction: false, threshold: 2,
                start: function (ev) {
                    var grip = !layout.frozen && ev.target.closest('.wama-dock-resize');
                    if (!grip) return false;
                    var row = grip.parentNode, edge = Docks.edgeOf(layout.docked, row.dataset.head);
                    var side = isSide(edge);
                    // Le sens du geste : une bande du BAS grandit vers le haut, une colonne de
                    // DROITE vers la gauche. Une ligne garde au moins la hauteur d'un titre : une
                    // rangée de 46 px, celle d'avant le 2026-12-21 (une rangée de 11,5 px l'écraserait).
                    var sign = (edge === 'bottom' || edge === 'right') ? -1 : 1;
                    return { row: row, side: side, sign: sign, px: null,
                             least: Math.max(host.span(places[row.dataset.head], false).unit, LEGACY_ROW_HEIGHT),
                             from: side ? row.offsetWidth : row.offsetHeight };
                },
                move: function (ev, c, d) {
                    c.px = Math.max(c.least, c.from + c.sign * (c.side ? d.dx : d.dy));
                    c.row.style.setProperty('--wama-row-size', c.px + 'px');
                    margins();
                },
                end: function (ev, c, how) {
                    if (how.moved && !how.cancelled && c.px != null) resizeRow(c.row, c.px);
                    else apply();
                },
            });
        }

        /** Un bord que la page offre, là où elle est (une colonne : pas sur un téléphone). */
        function allowed(edge) {
            return choices.some(function (c) { return c[0] === edge; }) && !(isSide(edge) && !host.wide());
        }
        /** Le panneau change de bord : `docked` est la disposition des bords d'après. */
        function pin(docked) {
            layout.docked = docked;
            apply();
            host.pinned();
        }
        /** Le menu de l'épingle d'un titre : un bord, la page, une autre fenêtre, ou À CÔTÉ d'un
         *  panneau déjà épinglé (2026-10-27) — dans sa ligne, une bande en haut ou en bas, sa
         *  colonne à gauche ou à droite. */
        function menu(key, btn) {
            var current = Docks.edgeOf(layout.docked, key);
            var narrow = !host.wide();
            var entries = choices.map(function (c) {
                return {
                    icone: 'fas ' + (c[0] === current ? 'fa-check' : c[1]), libelle: c[2],
                    desactive: c[0] === current || (narrow && isSide(c[0])),
                    agir: function () {
                        pin(c[0] ? Docks.put(layout.docked, key, c[0]) : Docks.without(layout.docked, key));
                    },
                };
            });
            // Dans une AUTRE FENÊTRE (2026-10-28) — un second écran ; pas sur un téléphone.
            entries.push({
                icone: 'fas fa-up-right-from-square', libelle: 'Dans une autre fenêtre',
                desactive: narrow, agir: function () { host.openWindow(key); },
            });
            host.panels().forEach(function (other) {
                var edge = Docks.edgeOf(layout.docked, other);
                if (other === key || !edge || !host.shownOf(other) || (narrow && isSide(edge))) return;
                entries.push({
                    icone: 'fas fa-table-columns',
                    libelle: (isSide(edge) ? 'Dans la colonne de « ' : 'À côté de « ') + host.labelOf(other) + ' »',
                    desactive: Docks.together(layout.docked, key, other),
                    agir: function () { pin(Docks.put(layout.docked, key, edge, other)); },
                });
            });
            menuAt(btn, entries, 'Garder ce panneau à l’écran');
        }

        // ── GLISSER-DÉPOSER (2026-10-27 ; GRAMMAIRE UNIQUE le 2026-12-21, décision de Fabien, alignée
        // sur Adobe Premiere — `WAMA_VOLETS §3-ter`, révision de B12). Pendant qu'on glisse un
        // panneau — de la page (le glisser du moteur), déjà épinglé (par son titre, `WamaGestures
        // .track`) ou venu de la palette —, une pastille DIT ce que fera le lâcher, la même partout :
        //   • sur le TITRE (l'onglet) d'un autre panneau, SUPERPOSER en onglets, à la place que montre
        //     le trait (moitié gauche : avant cet onglet, moitié droite : après) ;
        //   • dans la ZONE DE BORD de la zone centrale (le cadre), y PLACER le panneau, de ce côté —
        //     l'imbrication par zone : il ne défile plus avec la page ;
        //   • au bord d'un panneau épinglé, poser À CÔTÉ, de ce côté ; à son centre, l'IMBRIQUER ;
        //   • sur une FRONTIÈRE JOINTE de la page, INSÉRER entre les deux ;
        //   • dans le vide de la page, POSER (le moteur, le magnétisme).
        // Les zones de bord ont été retirées puis RÉTABLIES le 2026-12-21 (Fabien : « il faut garder
        // les zones et les afficher comme c'était déjà le cas ») — le cadre est la zone centrale,
        // bornée par l'en-tête, le pied et les volets : y placer un panneau, c'est déjà l'imbriquer
        // de ce côté. L'épingle du titre (`menu`) reste l'autre chemin. Lâché hors de toute cible,
        // un panneau épinglé revient dans la page. Les MÊMES gestes que les menus : le glisser n'est
        // qu'un autre chemin vers eux. Tout se dessine DANS le cadre. Ce que le moteur ajoute
        // (`host`) : les titres des panneaux (`titles(key)` → `[{key, head, rect, index}]` : `index`,
        // la place de cet onglet dans son panneau), la case visée d'une zone (`cellAt`), la place
        // d'un panneau (`placeOf`), superposer (`superpose(target, moving, index, place)`), imbriquer
        // (`nest(target, moving, place)`), poser à une case (`moveTo`), le panneau d'une brique
        // (`keyOf`) — et il appelle `startDrop` / `moveDrop` / `endDrop` depuis son propre glisser.
        var EDGE_ZONE = 56;                 // px : la zone d'un bord, qui y place le panneau
        var EDGE_FIRST = 16;                // px : au plus près du bord, le bord l'emporte sur un panneau
        var dropZones = {};
        Object.keys(regions).forEach(function (edge) {
            var zone = document.createElement('div');
            zone.className = 'wama-dock-zone';
            zone.dataset.edge = edge;
            frame.appendChild(zone);
            dropZones[edge] = zone;
        });
        var dropHint = document.createElement('div');
        dropHint.className = 'wama-dock-hint';
        var dropChip = document.createElement('div');
        dropChip.className = 'wama-dock-chip';
        frame.appendChild(dropHint);
        frame.appendChild(dropChip);
        var dropping = null;                // {key, fromDock, target}

        function pointIn(r, x, y) { return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom; }
        /** Ce qu'un lâcher ferait en (x, y) : `{kind: 'edge' | 'tabs' | 'nest' | 'seam' | 'beside'
         *  | 'stay', …, rect, said}`, ou null (dans la page). Les rectangles sont relatifs au cadre. */
        function dropTarget(x, y, key) {
            var f = frame.getBoundingClientRect();
            if (x < f.left || x > f.right || y < f.top || y > f.bottom) return null;
            var dist = { top: y - f.top, bottom: f.bottom - y, left: x - f.left, right: f.right - x };
            var near = '';
            Object.keys(dist).forEach(function (edge) {
                if (allowed(edge) && dist[edge] <= EDGE_ZONE && (!near || dist[edge] < dist[near])) near = edge;
            });
            function edgeTarget() {
                return { kind: 'edge', edge: near, said: EDGE_SAID[near].replace('Épinglé', 'Épingler') };
            }
            if (near && dist[near] <= EDGE_FIRST) return edgeTarget();
            // Le TITRE (l'onglet) sous le pointeur, épinglé ou dans la page : c'est lui qui superpose.
            var title = titleUnder(x, y, key);
            var items = frame.querySelectorAll('.wama-dock-row > [data-panel]');
            for (var i = 0; i < items.length; i++) {
                var el = items[i], other = el.dataset.panel, r = el.getBoundingClientRect();
                if (!pointIn(r, x, y)) continue;
                // Relâché sur lui-même : il reste où il est (un titre à peine bougé ne désépingle pas).
                if (other === key) return { kind: 'stay', said: host.labelOf(key) };
                if (title && title.key === other) return tabsTarget(title, x, f);
                var column = isSide(el.dataset.docked);
                var t = column ? (y - r.top) / r.height : (x - r.left) / r.width;
                var box = { left: r.left - f.left, top: r.top - f.top, width: r.width, height: r.height };
                // Son CENTRE l'IMBRIQUE (Fabien, 2026-12-21 : « déposer à l'intérieur d'une brique
                // UI hors des bords place la brique à l'intérieur de celle sur laquelle on dépose ») ;
                // ses côtés posent à côté.
                if (t > 0.3 && t < 0.7) {
                    return { kind: 'nest', other: other, rect: box,
                             said: 'Imbriquer dans « ' + host.labelOf(other) + ' »' };
                }
                var before = t <= 0.3;
                if (column) {
                    box.height /= 2;
                    if (!before) box.top += box.height;
                } else {
                    box.width /= 2;
                    if (!before) box.left += box.width;
                }
                return { kind: 'beside', other: other, edge: el.dataset.docked, before: before, rect: box,
                         said: 'À côté de « ' + host.labelOf(other) + ' »' };
            }
            // Une FRONTIÈRE JOINTE de la page (2026-12-20) : lâchée dessus, la brique s'insère entre
            // les deux — prises au DÉBUT du geste (`host.seams`), le moteur bougeant les briques
            // pendant le survol.
            var seam = seamUnder(x, y);
            if (seam) {
                var sr = seam.rect;
                return { kind: 'seam', plan: seam.plan,
                         rect: { left: sr.left - f.left, top: sr.top - f.top, width: sr.width, height: sr.height },
                         said: 'Insérer entre « ' + host.labelOf(seam.left) + ' » et « ' + host.labelOf(seam.right) + ' »' };
            }
            if (title) return tabsTarget(title, x, f);
            return near ? edgeTarget() : null;
        }
        // px : l'épaisseur du TRAIT qui montre où l'onglet s'insère.
        var TAB_LINE = 4;
        /** SUPERPOSER sur le titre `title` (`{key, rect, index}`) : la moitié gauche de l'onglet visé
         *  insère avant lui, la droite après ; le trait se dessine à cette frontière. */
        function tabsTarget(title, x, f) {
            var tr = title.rect, after = x > tr.left + tr.width / 2;
            var lineX = (after ? tr.right : tr.left) - f.left - TAB_LINE / 2;
            var top = Math.max(0, tr.top - f.top);
            return { kind: 'tabs', other: title.key, tab: title.tab || title.key,
                     index: (title.index || 0) + (after ? 1 : 0), page: true,
                     rect: { left: Math.max(0, Math.min(lineX, f.width - TAB_LINE)), top: top, width: TAB_LINE,
                             height: Math.min(tr.bottom - f.top, f.height) - top },
                     said: 'Superposer à « ' + host.labelOf(title.key) + ' » (onglets)' };
        }
        // px : de part et d'autre d'une frontière jointe, la bande qui y insère.
        var SEAM_ZONE = 12;
        /** La frontière jointe de la page sous le pointeur (`dropping.seams`, prises au début du
         *  geste : `[{left, right, at: {left, top, height}, plan, rect}]`, en px de la fenêtre). */
        function seamUnder(x, y) {
            var list = (dropping && dropping.seams) || [];
            for (var i = 0; i < list.length; i++) {
                var at = list[i].at;
                if (Math.abs(x - at.left) <= SEAM_ZONE && y >= at.top && y <= at.top + at.height) return list[i];
            }
            return null;
        }
        /** Le TITRE (l'onglet) d'un panneau sous le pointeur — de la page ou épinglé (2026-10-28 pour
         *  la page ; tout panneau depuis le 2026-12-21). Le titre et non le corps : le moteur écarte
         *  le panneau qu'on survole, son corps se déroberait sous le pointeur. */
        function titleUnder(x, y, key) {
            var live = host.titles(key);
            for (var i = 0; i < live.length; i++) if (pointIn(live[i].rect, x, y)) return live[i];
            // …ou là où le titre ÉTAIT au début du geste (`dropping.titles`) : c'est là que
            // l'utilisateur vise, et le moteur a pu écarter le panneau entre-temps. Le repère se
            // dessine sur le titre RÉEL.
            var then = (dropping && dropping.titles) || [];
            for (var j = 0; j < then.length; j++) {
                if ((then[j].tab || then[j].key) !== key && pointIn(then[j].rect, x, y)) {
                    return { key: then[j].key, tab: then[j].tab, index: then[j].index,
                             rect: then[j].head.getBoundingClientRect() };
                }
            }
            return null;
        }
        // px : une cible saisie sur un titre de la page le RESTE tant que le pointeur ne s'en
        // éloigne pas davantage — le moteur déplace le panneau visé pendant qu'on le survole.
        var STACK_HOLD = 24;
        function showDrop(x, y) {
            var t = dropping.target;
            Object.keys(dropZones).forEach(function (edge) {
                dropZones[edge].classList.toggle('is-off', !allowed(edge));
                dropZones[edge].classList.toggle('is-active', !!t && t.kind === 'edge' && t.edge === edge);
            });
            dropHint.classList.toggle('is-shown', !!(t && t.rect));
            dropHint.classList.toggle('is-line', !!(t && t.kind === 'tabs'));
            if (t && t.rect) {
                dropHint.style.left = t.rect.left + 'px';
                dropHint.style.top = t.rect.top + 'px';
                dropHint.style.width = t.rect.width + 'px';
                dropHint.style.height = t.rect.height + 'px';
            }
            var f = frame.getBoundingClientRect();
            dropChip.textContent = t ? t.said : dropping.label
                || (dropping.fromDock ? 'Remettre dans la page' : host.labelOf(dropping.key));
            // En haut à gauche du pointeur — le panneau glissé, saisi par son titre, s'étend vers la
            // droite et le bas —, et toujours DANS le cadre.
            var w = dropChip.offsetWidth, h = dropChip.offsetHeight, gap = 12;
            var left = x - f.left - w - gap, top = y - f.top - h - gap;
            if (left < 0) left = x - f.left + gap;
            if (top < 0) top = y - f.top + gap;
            dropChip.style.left = Math.max(0, Math.min(left, f.width - w)) + 'px';
            dropChip.style.top = Math.max(0, Math.min(top, f.height - h)) + 'px';
        }
        function startDrop(key, fromDock, size) {
            if (layout.frozen || !key) return;
            dropping = { key: key, fromDock: fromDock, target: null, titles: host.titles(key),
                         places: {}, seams: [] };
            // La place de chaque panneau de la page AU DÉBUT du geste : une pile s'y posera.
            dropping.titles.forEach(function (t) {
                if (!dropping.places[t.key]) dropping.places[t.key] = host.placeOf(t.key);
            });
            frame.classList.add('is-dropping');
            // Les frontières jointes, d'après les places du DÉBUT (`own` : la place du panneau glissé,
            // ou celle qu'aura la brique de la palette — `dragIn` les relit).
            if (host.seams) dropping.seams = host.seams(key, size || host.placeOf(key)) || [];
        }
        function moveDrop(x, y) {
            if (!dropping) return;
            var t = dropTarget(x, y, dropping.key), lock = dropping.lock;
            if (t && t.page) {
                // La place de la cible au moment où on la SAISIT : le groupe s'y posera, pas là où le
                // moteur l'aura poussée pendant le survol.
                t.place = dropping.places[t.other] || host.placeOf(t.other);
                dropping.lock = { x: x, y: y, target: t };
            } else if (!t && lock && Math.hypot(x - lock.x, y - lock.y) <= STACK_HOLD) {
                t = lock.target;
            } else {
                dropping.lock = null;
            }
            dropping.target = t;
            showDrop(x, y);
        }
        function cancelDrop() { dropping = null; frame.classList.remove('is-dropping'); }
        function endDrop() {
            var d = dropping;
            cancelDrop();
            if (!d) return;
            settleDrop(d);
        }
        function settleDrop(d) {
            var t = d.target;
            if (!t) { if (d.fromDock) pin(Docks.without(layout.docked, d.key)); return; }
            if (t.kind === 'stay') return;
            if (t.kind === 'cell') host.moveTo(d.key, t);
            else if (t.kind === 'tabs') host.superpose(t.other, d.key, t.index, t.place);
            else if (t.kind === 'nest') host.nest(t.other, d.key, t.place);
            else if (t.kind === 'seam') host.insert(d.key, t.plan);
            else if (t.kind === 'beside') pin(Docks.put(layout.docked, d.key, t.edge, t.other, t.before));
            else pin(Docks.put(layout.docked, d.key, t.edge));
        }
        // ── Un glisser venu de la PALETTE (2026-12-05) : la brique n'est pas encore sur la page, le
        // moteur ne peut pas mener le geste — mais les repères et les cibles sont les mêmes (un
        // titre, une frontière, à côté d'un panneau épinglé), plus une : la CASE visée d'une zone
        // (`host.cellAt`). Le même chemin sert à l'ONGLET qu'on sort de son groupe (2026-12-21) :
        // `bring` l'en sort, puis il va où on l'a lâché.
        /** Le glisser d'une brique de la palette : `id`, l'emplacement qu'elle aura ; `label`, son nom ;
         *  `size`, la place qu'elle prendra. `end(bring)` : lâchée sur une cible, `bring()` la pose
         *  (`putBack`, `add`), puis elle va où on l'a lâchée ; ailleurs, rien ne se pose. */
        function dragIn(id, label, size) {
            if (layout.frozen || !host.wide()) return null;
            startDrop(id, false, size);
            if (!dropping) return null;
            dropping.label = label;
            return {
                move: function (x, y) {
                    if (!dropping) return;
                    moveDrop(x, y);
                    if (!dropping.target) { dropping.target = host.cellAt(x, y, size); showDrop(x, y); }
                },
                end: function (bring) {
                    var d = dropping;
                    cancelDrop();
                    if (!d || !d.target || d.target.kind === 'stay' || !bring(d.target)) return false;
                    d.key = host.keyOf(id);
                    // `bring` a pu renommer le panneau visé (un onglet sorti de la tête du groupe) :
                    // on le relit par l'onglet visé.
                    if (d.target.other) d.target.other = host.keyOf(d.target.tab || d.target.other);
                    if (d.target.other !== d.key && host.shownOf(d.key)) settleDrop(d);
                    return true;
                },
                cancel: cancelDrop,
            };
        }
        // Un panneau ÉPINGLÉ : par son titre (ni ses boutons ni ses champs), au geste commun.
        if (global.WamaGestures) {
            global.WamaGestures.track(frame, {
                touchAction: false, threshold: 6,
                start: function (ev) {
                    if (layout.frozen || ev.target.closest('button, select, input, textarea, a')) return false;
                    var head = ev.target.closest('.wama-brick-head');
                    var el = head && head.closest('.wama-dock-row > [data-panel]');
                    return el ? { el: el } : false;
                },
                move: function (ev, c) {
                    if (!dropping) { startDrop(c.el.dataset.panel, true); c.el.classList.add('is-dragging'); }
                    moveDrop(ev.clientX, ev.clientY);
                },
                end: function (ev, c, how) {
                    c.el.classList.remove('is-dragging');
                    if (how.cancelled) { cancelDrop(); return; }
                    if (how.moved) endDrop();
                },
            });
        }

        return {
            frame: frame, regions: regions, apply: apply, release: release, releaseAll: releaseAll,
            margins: margins, pin: pin, menu: menu, allowed: allowed,
            startDrop: startDrop, moveDrop: moveDrop, endDrop: endDrop, dragIn: dragIn,
            /** Un glisser de panneau de la PAGE est-il en cours ? */
            dropping: function () { return !!dropping && !dropping.fromDock; },
            /** La place dans sa zone d'un panneau épinglé (undefined s'il ne l'est pas). */
            docked: function (key) { return places[key]; },
            /** Toutes ces places, par panneau (ce qu'un moteur garde de la disposition). */
            places: function () { return places; },
            /** Le panneau quitte la page des bords sans regagner de zone (il est remonté ailleurs). */
            forget: function (key, el) { clear(el); delete places[key]; },
            /** Ce que dit un bord (le titre de l'épingle, le repère d'un glisser). */
            said: function (edge) { return EDGE_SAID[edge] || ''; },
        };
    }

    // ── Cinquième marche : la brique IMBRIQUÉE (2026-12-15) ──────────────────────────────────────
    // EMPILER des briques en UN panneau (2026-10-26, Fabien : « empiler/imbriquer des briques pour
    // les compacter en une seule, uniquement en affichage » — le transport, la ligne de temps et
    // l'écriture à la lecture, qu'on fixe ensemble). Chaque brique garde son code et son état ; seul
    // son CADRE change. Gardé par compte (`stacks` : `{tête: [{id, h}]}`, `surfaces.clean_layout`) ;
    // la tête donne au panneau sa place et son épinglage. Un geste de DISPOSITION : il se fait
    // disposition modifiable, comme déplacer ou redimensionner. Ce qui ne dépend d'aucun moteur —
    // la liste, l'ordre, les poids, la tête que l'épinglage suit — vit ici ; le moteur pose et
    // retire les panneaux dans ses zones.

    /** Les poids d'une pile (`[{id, h}]`) ramenés à `rows` rangées : chaque brique garde sa part
     *  de la hauteur du panneau (au moins une rangée) — ce qu'elle retrouve détachée, ce qu'elle
     *  apporte à une autre pile. Pure (testée en V8). */
    function scaleWeights(list, rows) {
        var total = list.reduce(function (s, e) { return s + (e.h > 0 ? e.h : 1); }, 0) || 1;
        return list.map(function (e) {
            return { id: e.id, h: Math.max(1, Math.round((e.h > 0 ? e.h : 1) * rows / total)) };
        });
    }
    /** La tête de la pile qui porte la brique `id`, ou null. Pure. */
    function groupOf(stacks, id) {
        for (var key in stacks) {
            if (stacks[key].some(function (e) { return e.id === id; })) return key;
        }
        return null;
    }
    /** Les piles gardées ramenées aux briques de la page (`known[id]`) : une brique n'est que dans
     *  une pile, une pile en a deux au moins, sa tête est sa première. Pure. */
    function cleanStacks(stacks, known) {
        var inGroup = {}, groups = {};
        Object.keys(stacks || {}).forEach(function (key) {
            var list = (stacks[key] || []).filter(function (e) { return known[e.id] && !inGroup[e.id]; });
            if (list.length < 2) return;
            list.forEach(function (e) { inGroup[e.id] = true; });
            groups[list[0].id] = list;
        });
        return groups;
    }
    /** Les groupes d'ONGLETS gardés (`{tête: {ids, active}}`) ramenés aux briques de la page
     *  (`known[id]`), hors de celles déjà dans une pile (`taken[id]`) — la règle de `surfaces
     *  ._clean_tabs` : une brique dans un seul groupe, deux au moins, la tête est la première, un
     *  onglet ouvert inconnu revient au premier. Pure. */
    function cleanTabs(tabs, known, taken) {
        var inGroup = {}, groups = {};
        taken = taken || {};
        Object.keys(tabs || {}).forEach(function (key) {
            var group = tabs[key] || {};
            var ids = (group.ids || []).filter(function (id) { return known[id] && !inGroup[id] && !taken[id]; });
            if (ids.length < 2) return;
            ids.forEach(function (id) { inGroup[id] = true; });
            groups[ids[0]] = { ids: ids, active: ids.indexOf(group.active) >= 0 ? group.active : ids[0] };
        });
        return groups;
    }
    /** La tête du groupe d'onglets où est la brique `id`, ou null. Pure. */
    function tabGroupOf(tabs, id) {
        for (var key in (tabs || {})) {
            if ((tabs[key].ids || []).indexOf(id) >= 0) return key;
        }
        return null;
    }
    /** Le groupe `ids` où `moving` (une ou plusieurs briques) entre à la place `index` — les briques
     *  déjà du groupe en sortent d'abord, l'index se lit dans le groupe d'AVANT (le trait que
     *  l'utilisateur a vu). Rend la liste d'après. Pure. */
    function insertTabs(ids, moving, index) {
        var at = Math.max(0, Math.min(index == null ? ids.length : index, ids.length));
        var before = ids.slice(0, at).filter(function (id) { return moving.indexOf(id) < 0; }).length;
        var rest = ids.filter(function (id) { return moving.indexOf(id) < 0; });
        return rest.slice(0, before).concat(moving, rest.slice(before));
    }

    /** Les sections d'une pile posées dans le corps de son panneau, chacune à son poids dans la
     *  hauteur (`sectionOf(id)` : la section — titre et corps — d'une brique). */
    function fillNest(content, list, sectionOf) {
        list.forEach(function (entry) {
            var section = sectionOf(entry.id);
            section.style.flexGrow = String(entry.h);     // son poids dans la hauteur du panneau
            content.appendChild(section);
        });
    }

    /** Les BRIQUES IMBRIQUÉES d'une page, pour tout moteur. `host` — ce que le moteur fournit :
     *    layout                  la disposition (`stacks`, `docked`, `frozen`) ;
     *    placeOf(key)            la place d'un panneau (`{x, y, w, h, grid}`), où qu'il soit ;
     *    take(key)               le panneau retiré de sa zone : `{at: {x, y, w, h}, grid}` ;
     *    solo(id, at, grid)      une brique posée seule à `at` ;
     *    nest(list, at, grid)    une pile posée en un panneau à `at` ;
     *    maxRows                 la plus grande hauteur d'un panneau ;
     *    quietly(fn)             `fn` sans que le moteur le garde comme un geste ;
     *    restacked()             les piles ont changé : garder, outils, bords.
     *  Rend `{groupOf, entriesOf, join, move, detach, dissolveAll}`. */
    function nests(host) {
        var layout = host.layout;
        layout.stacks = layout.stacks || {};
        function headOf(id) { return groupOf(layout.stacks, id); }
        /** Ses briques et leur poids, ramenés à sa hauteur actuelle (un panneau a pu être retaillé). */
        function entriesOf(key) {
            var place = host.placeOf(key), rows = place ? place.h : 1;
            var list = layout.stacks[key];
            if (!list) return [{ id: key, h: rows }];
            return scaleWeights(list, rows);
        }
        function restack(fn) {
            if (layout.frozen) return;
            host.quietly(fn);
            host.restacked();
        }
        /** Le panneau `other` (brique ou pile) rejoint celui de `own`, sous ses briques — à la place
         *  `at` de `own` quand on la donne (celle qu'il avait quand un glisser l'a visé, avant que
         *  le moteur ne l'écarte), sinon à sa place du moment. */
        function join(own, other, at) {
            restack(function () {
                var a = entriesOf(own), b = entriesOf(other);
                var ta = host.take(own), tb = host.take(other);
                delete layout.stacks[own]; delete layout.stacks[other];
                layout.docked = Docks.without(layout.docked, other);
                var list = a.concat(b);
                layout.stacks[list[0].id] = list;
                var where = at && at.grid === ta.grid ? at : ta.at;
                host.nest(list, { x: where.x, y: where.y, w: ta.at.w,
                                  h: Math.min(ta.at.h + tb.at.h, host.maxRows) }, ta.grid);
            });
        }
        /** Monte ou descend une brique dans sa pile ; la tête peut changer, son épinglage la suit. */
        function move(id, delta) {
            restack(function () {
                var key = headOf(id), list = entriesOf(key);
                var i = list.findIndex(function (e) { return e.id === id; }), j = i + delta;
                if (j < 0 || j >= list.length) return;
                var moved = list[i]; list[i] = list[j]; list[j] = moved;
                var t = host.take(key);
                delete layout.stacks[key];
                layout.stacks[list[0].id] = list;
                layout.docked = Docks.renamed(layout.docked, key, list[0].id);
                host.nest(list, t.at, t.grid);
            });
        }
        /** Sort une brique de sa pile : elle reprend sa hauteur, juste sous le panneau. */
        function detach(id) {
            restack(function () {
                var key = headOf(id), list = entriesOf(key);
                var gone = list.filter(function (e) { return e.id === id; })[0];
                var rest = list.filter(function (e) { return e.id !== id; });
                var t = host.take(key);
                delete layout.stacks[key];
                layout.docked = Docks.renamed(layout.docked, key, rest[0].id);
                var restH = Math.max(1, t.at.h - gone.h);
                var at = { x: t.at.x, y: t.at.y, w: t.at.w, h: restH };
                if (rest.length > 1) {
                    layout.stacks[rest[0].id] = rest;
                    host.nest(rest, at, t.grid);
                } else {
                    host.solo(rest[0].id, at, t.grid);
                }
                host.solo(id, { x: t.at.x, y: t.at.y + restH, w: t.at.w, h: gone.h }, t.grid);
            });
        }
        /** Défait toutes les piles, chaque brique à sa hauteur (« Disposition par défaut »). */
        function dissolveAll() {
            Object.keys(layout.stacks).forEach(function (key) {
                var list = entriesOf(key), t = host.take(key), y = t.at.y;
                list.forEach(function (e) {
                    host.solo(e.id, { x: t.at.x, y: y, w: t.at.w, h: e.h }, t.grid);
                    y += e.h;
                });
            });
            layout.stacks = {};
        }
        return { groupOf: headOf, entriesOf: entriesOf, join: join, move: move, detach: detach,
                 dissolveAll: dissolveAll };
    }

    // ── Septième marche : SUPERPOSER en onglets (2026-12-21, marche 3 de `WAMA_VOLETS §3-ter`) ──
    // La grammaire de dépôt décidée par Fabien le même jour, alignée sur Adobe Premiere : lâcher une
    // brique sur l'ONGLET (le titre) d'une autre les SUPERPOSE — une seule visible —, à la place que
    // montre le trait, et la brique lâchée passe au premier plan. ⚠ Superposer n'est pas imbriquer
    // (Fabien, 2026-12-15) : une pile (`stacks`) n'est jamais un groupe d'onglets, et une pile
    // n'entre pas dans un groupe (une brique composée dans un onglet est la marche 4).
    /** Les briques SUPERPOSÉES d'une page, pour tout moteur. `host` — ce que le moteur fournit :
     *    layout                  la disposition (`tabs`, `stacks`, `docked`, `frozen`) ;
     *    placeOf(key)            la place d'un panneau (`{x, y, w, h, grid}`), où qu'il soit ;
     *    take(key)               le panneau retiré de sa zone : `{at: {x, y, w, h}, grid}` ;
     *    solo(id, at, grid)      une brique posée seule à `at` ;
     *    tabs(group, at, grid)   un groupe d'onglets (`{ids, active}`) posé en un panneau à `at` ;
     *    shown(key)              l'onglet ouvert a changé dans le panneau `key` (rien d'autre) ;
     *    quietly(fn)             `fn` sans que le moteur le garde comme un geste ;
     *    retabbed()              les groupes ont changé : garder, outils, bords.
     *  Rend `{groupOf, idsOf, can, superpose, show, reorder, leave, dissolveAll}`. */
    function superposing(host) {
        var layout = host.layout;
        layout.tabs = layout.tabs || {};
        function headOf(id) { return tabGroupOf(layout.tabs, id); }
        /** Les briques du panneau `key`, dans l'ordre de ses onglets (une seule s'il n'en a pas). */
        function idsOf(key) { return layout.tabs[key] ? layout.tabs[key].ids.slice() : [key]; }
        /** Le panneau `moving` peut-il se superposer à `target` ? Ni l'un ni l'autre n'est une pile. */
        function can(target, moving) {
            return !!target && !!moving && target !== moving && !(layout.stacks || {})[target]
                && !(layout.stacks || {})[moving];
        }
        function regroup(fn) {
            if (layout.frozen) return;
            host.quietly(fn);
            host.retabbed();
        }
        /** Le panneau `moving` (une brique ou un groupe) rejoint les onglets de `target`, à la place
         *  `index` (à la fin sans elle) ; sa première brique passe au premier plan. `at` : la place
         *  qu'avait `target` quand le glisser l'a visé (le moteur a pu l'écarter depuis). */
        function superpose(target, moving, index, at) {
            if (!can(target, moving)) return false;
            regroup(function () {
                var incoming = idsOf(moving), ids = insertTabs(idsOf(target), incoming, index);
                var tt = host.take(target);
                host.take(moving);
                delete layout.tabs[target]; delete layout.tabs[moving];
                layout.docked = Docks.renamed(Docks.without(layout.docked, moving), target, ids[0]);
                var group = { ids: ids, active: incoming[0] };
                layout.tabs[ids[0]] = group;
                var where = at && at.grid === tt.grid ? at : tt.at;
                host.tabs(group, { x: where.x, y: where.y, w: tt.at.w, h: tt.at.h }, tt.grid);
            });
            return true;
        }
        /** L'onglet `id` passe au premier plan — une préférence de LECTURE, gardée avec la
         *  disposition, figée aussi (comme on lit une page figée). */
        function show(id) {
            var key = headOf(id);
            if (!key || layout.tabs[key].active === id) return false;
            layout.tabs[key].active = id;
            host.shown(key);
            return true;
        }
        /** L'onglet `id` change de place DANS son groupe (`index`, lu dans le groupe d'avant) et passe
         *  au premier plan — le glisser d'un onglet lâché sur son propre groupe. */
        function reorder(id, index) {
            var key = headOf(id);
            if (!key) return false;
            regroup(function () {
                var ids = insertTabs(layout.tabs[key].ids, [id], index), t = host.take(key);
                delete layout.tabs[key];
                layout.docked = Docks.renamed(layout.docked, key, ids[0]);
                var group = { ids: ids, active: id };
                layout.tabs[ids[0]] = group;
                host.tabs(group, t.at, t.grid);
            });
            return true;
        }
        /** L'onglet `id` SORT de son groupe : il reprend une place à lui, juste sous le panneau, à la
         *  même hauteur ; le groupe garde la sienne (une brique seule, s'il n'en reste qu'une). */
        function leave(id) {
            var key = headOf(id);
            if (!key) return false;
            regroup(function () {
                var group = layout.tabs[key], rest = group.ids.filter(function (o) { return o !== id; });
                var t = host.take(key);
                delete layout.tabs[key];
                layout.docked = Docks.renamed(layout.docked, key, rest[0]);
                if (rest.length > 1) {
                    var kept = { ids: rest, active: group.active === id ? rest[0] : group.active };
                    layout.tabs[rest[0]] = kept;
                    host.tabs(kept, t.at, t.grid);
                } else {
                    host.solo(rest[0], t.at, t.grid);
                }
                host.solo(id, { x: t.at.x, y: t.at.y + t.at.h, w: t.at.w, h: t.at.h }, t.grid);
            });
            return true;
        }
        /** Défait tous les groupes, chaque brique sous la précédente (« Disposition par défaut »). */
        function dissolveAll() {
            Object.keys(layout.tabs).forEach(function (key) {
                var ids = layout.tabs[key].ids, t = host.take(key), y = t.at.y;
                ids.forEach(function (id) {
                    host.solo(id, { x: t.at.x, y: y, w: t.at.w, h: t.at.h }, t.grid);
                    y += t.at.h;
                });
            });
            layout.tabs = {};
        }
        return { groupOf: headOf, idsOf: idsOf, can: can, superpose: superpose, show: show, reorder: reorder,
                 leave: leave, dissolveAll: dissolveAll };
    }

    // ── Sixième marche : les AUTRES FENÊTRES (2026-12-15) ─────────────────────────────────────────
    // Ouvrir un panneau dans une AUTRE FENÊTRE (2026-10-28, `WAMA_DATA_WORLD §8.2 ⑤`, demande
    // de Fabien) : un second écran porte le transport, l'aperçu ou une vue pendant que la page
    // reste sur le premier. Le panneau y est DÉPLACÉ, pas recréé : la brique garde son code, son
    // état et l'axe partagé — rien à synchroniser. Deux relais le permettent : un geste fait dans
    // la fenêtre (pointeur, clavier hors d'une saisie) est rejoué sur la page, où les briques
    // l'écoutent ; et la page retrouve par son identifiant un élément parti dans la fenêtre
    // (l'inspecteur remplit l'aperçu du volet). Fermer la fenêtre — ou « Remettre dans la page » —
    // rend le panneau à sa place ; quitter la page ferme ses fenêtres. Rien ne se garde : un
    // navigateur n'ouvre une fenêtre qu'au geste de l'utilisateur.
    // Commun à tout moteur depuis le 2026-12-15 : un moteur ne fournit que de quoi sortir le
    // panneau de sa zone et l'y remettre.
    var RELAYED = ['pointermove', 'pointerup', 'pointercancel', 'mousemove', 'mouseup',
                   'keydown', 'keyup'];
    /** Les gestes faits dans la fenêtre, rejoués sur la page (les briques y écoutent `document`
     *  et `window`) ; une frappe que garde l'élément qui a le focus — un champ, un bouton qu'on
     *  active d'Espace — lui reste, par la règle du clavier commun (`WamaKeys.focusKeeps`). Rejoués sur le CORPS : un élément,
     *  comme le lit une écoute (`e.target.closest`), d'où ils remontent au document et à la
     *  fenêtre. */
    function relay(win) {
        RELAYED.forEach(function (type) {
            win.document.addEventListener(type, function (e) {
                if (type.indexOf('key') === 0 && global.WamaKeys && global.WamaKeys.focusKeeps(e.target, e)) return;
                var Kind = global[e.constructor.name] || global.Event;
                document.body.dispatchEvent(new Kind(type, e));
            });
        });
    }

    /** Une FENÊTRE de WAMA pour un élément de la page — le geste des panneaux (`openWindow`), sorti
     *  le 2026-12-05 pour que la palette des briques le prenne tel quel : même origine, le thème et
     *  les feuilles de la page, une barre qui porte le nom et « Remettre dans la page » (qui la
     *  ferme) ; quitter la page la ferme. `{win, doc, carry}`, ou null si le navigateur l'a bloquée
     *  (c'est dit). `carry(el, onClose)` y pose l'élément, rejoue ses gestes sur la page (`relay`) et
     *  rappelle `onClose` quand la fenêtre se ferme, pour le reprendre. */
    function popup(name, label, width, height) {
        var App = global.WamaApp || {};
        var win = global.open('', name, 'popup,width=' + width + ',height=' + height);
        if (!win) {
            if (App.toast) App.toast('Le navigateur a bloqué la fenêtre : autorisez les fenêtres de WAMA', 'warning');
            return null;
        }
        var doc = win.document;
        doc.open();
        doc.write('<!doctype html><html><head><meta charset="utf-8"><title></title></head><body></body></html>');
        doc.close();
        // Le thème et les feuilles de la page : la fenêtre a l'allure de WAMA.
        Array.prototype.forEach.call(document.documentElement.attributes, function (a) {
            doc.documentElement.setAttribute(a.name, a.value);
        });
        doc.title = label + ' — WAMA';
        document.querySelectorAll('link[rel="stylesheet"], style').forEach(function (sheet) {
            doc.head.appendChild(doc.importNode(sheet, true));
        });
        doc.body.className = 'wama-panel-window';
        var bar = doc.createElement('div');
        bar.className = 'wama-window-bar';
        var title = doc.createElement('span');
        title.textContent = label;
        var back = doc.createElement('button');
        back.type = 'button';
        back.className = 'btn btn-sm btn-outline-secondary';
        back.innerHTML = '<i class="fas fa-arrow-right-to-bracket me-1"></i> Remettre dans la page';
        back.addEventListener('click', function () { win.close(); });
        bar.appendChild(title);
        bar.appendChild(back);
        doc.body.appendChild(bar);
        // Quitter la page ferme ses fenêtres : ce qu'elles portent vit dans la page. L'écoute part
        // avec la fenêtre, pour ne pas s'empiler d'une ouverture à l'autre.
        function leave() { try { win.close(); } catch (e) { /* déjà fermée */ } }
        global.addEventListener('pagehide', leave);
        win.addEventListener('pagehide', function () { global.removeEventListener('pagehide', leave); });
        return {
            win: win, doc: doc,
            carry: function (el, onClose) {
                doc.body.appendChild(el);
                relay(win);
                win.addEventListener('pagehide', onClose);
            },
        };
    }

    /** Les AUTRES FENÊTRES d'une page, pour tout moteur. `host` — ce que le moteur fournit :
     *    elementOf(key), labelOf(key)   l'élément d'un panneau, son nom ;
     *    lift(key)               le panneau sorti de sa zone : sa place, ou null ;
     *    bringBack(key, place)   le panneau remis à sa place ;
     *    docked(key)             épinglé ? il retrouvera alors son bord ;
     *    quietly(fn)             `fn` sans que le moteur le garde comme un geste ;
     *    opened(), closed()      un panneau est parti, revenu : outils, bords ;
     *    resized()               la fenêtre a changé de taille.
     *  Rend `{open, close, closeAll, has, keys, placeOf, places}`. */
    function windows(host) {
        var away = {};                      // panneau → {win, place}
        /** La page retrouve par son identifiant un élément parti dans une fenêtre. Posé une fois, au
         *  premier panneau ouvert ; la page cherche d'abord chez elle. */
        var ownById = null;
        function findInWindows() {
            if (ownById) return;
            ownById = document.getElementById;
            document.getElementById = function (id) {
                var found = ownById.call(document, id);
                for (var key in away) {
                    if (found) break;
                    var doc = away[key].win.document;
                    found = doc ? doc.getElementById(id) : null;
                }
                return found || null;
            };
        }
        function open(key) {
            var el = host.elementOf(key);
            if (away[key] || !el) return;
            var r = el.getBoundingClientRect();
            var opened = popup('wama-panel-' + key, host.labelOf(key),
                               Math.max(420, Math.round(r.width)), Math.max(280, Math.round(r.height) + 40));
            if (!opened) return;
            var win = opened.win;
            // Sa place dans la page, gardée pour son retour ; épinglé, il retrouvera son bord.
            host.quietly(function () {
                var place = host.docked(key) ? null : host.lift(key);
                away[key] = { win: win, place: place };
                el.hidden = false;
                el.classList.add('is-windowed');
                opened.carry(el, function () { close(key); });
            });
            findInWindows();
            win.addEventListener('resize', function () { host.resized(); });
            host.opened();
        }
        /** Le panneau revient à sa place (son bord, s'il était épinglé) ; la fenêtre se ferme. */
        function close(key) {
            var w = away[key];
            if (!w) return;
            delete away[key];
            host.elementOf(key).classList.remove('is-windowed');
            host.quietly(function () {
                if (!host.docked(key) && w.place) host.bringBack(key, w.place);
            });
            host.closed();
            try { if (!w.win.closed) w.win.close(); } catch (e) { /* déjà fermée */ }
        }
        return {
            open: open, close: close,
            /** Chacun revient dans la page (« Disposition par défaut »). */
            closeAll: function () { Object.keys(away).forEach(close); },
            has: function (key) { return !!away[key]; },
            /** Les panneaux partis dans une autre fenêtre. */
            keys: function () { return Object.keys(away); },
            placeOf: function (key) { return away[key] ? away[key].place : null; },
            /** Les places gardées des panneaux partis : `{panneau: place}`. */
            places: function () {
                var out = {};
                Object.keys(away).forEach(function (key) { if (away[key].place) out[key] = away[key].place; });
                return out;
            },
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
     *    nest(id, into) / unnest(id)       imbriquer, sortir de son panneau (pile ou onglets) ;
     *    superpose(into, id, index?)       superposer en onglet, à la place `index` (2026-12-21) ;
     *    showTab(id)                       l'onglet `id` au premier plan ;
     *    pin(id, bord, à côté de?)         épingler à un bord ('' : revenir dans la page) ;
     *    remove(id) / putBack(id) / add(slot)   retirer, remettre, ajouter ;
     *    openWindow(id) / closeWindow(id)  une autre fenêtre.
     *  Ce qu'il manque à un moteur se lit par `missing(moteur)` (une garde le liste). */
    var CONTRACT = ['build', 'describe', 'kept', 'places', 'frozen', 'setFrozen', 'reset', 'saved', 'setShown',
                    'bricks', 'putBack', 'add', 'dragIn', 'elementOf', 'move', 'nest', 'unnest', 'pin',
                    'remove', 'openWindow', 'closeWindow', 'superpose', 'showTab'];
    function missing(layout) {
        return CONTRACT.filter(function (name) { return !layout || typeof layout[name] !== 'function'; });
    }

    /** Ce qu'une brique PERMET (2026-12-16, proposé par Fabien le 15/12) : chaque geste nommé, et
     *  le réglage de la brique qui peut le refuser. Déclarés au registre (`surfaces.UIBrick`,
     *  oui par défaut), portés par l'emplacement quand ils disent non (`brick_limits`). Retirer
     *  demande `removable` ; placer, retailler, imbriquer — la brique comme le panneau qui la
     *  reçoit —, désimbriquer, épingler, ouvrir dans une autre fenêtre demandent `movable`. */
    var GATES = { remove: 'removable', move: 'movable', nest: 'movable', unnest: 'movable',
                  pin: 'movable', openWindow: 'movable', superpose: 'movable' };
    /** La brique d'emplacement `slot` permet-elle `gesture` ? Un moteur le lit pour montrer ou
     *  non la croix, la poignée, l'épingle ; `adopt` le fait respecter aux gestes nommés. */
    function allows(slot, gesture) {
        var flag = GATES[gesture];
        return !flag || !slot || slot[flag] !== false;
    }
    /** Ce que la brique d'emplacement `slot` déclare au registre, tel que la liste d'un moteur
     *  (`bricks()`) le dit : ses deux réglages et sa nature de hauteur — UNE écriture pour tous les
     *  moteurs (revérification du 2026-12-16 — chaque moteur les recopiait, et la maquette dockview
     *  les avait oubliés). */
    function limitsOf(slot) {
        return { removable: allows(slot, 'remove'), movable: allows(slot, 'move'), height: heightOf(slot) };
    }

    // ── La HAUTEUR d'une brique, par nature (B17 ; décidée le 2026-12-14, règle confirmée par Fabien
    // le 2026-12-19). La brique la DÉCLARE au registre (`surfaces.UIBrick.height`), l'emplacement la
    // porte (`brick_height`) : `content` suit son contenu sans borne (un formulaire), `fill` remplit
    // sa place (une scène, une visionneuse), `scroll` suit son contenu jusqu'à sa taille UTILE puis
    // défile en elle (une file, un long texte). Elle remplace le plafond qui bornait TOUTE brique du
    // volet (`PANEL_FIT_SHARE`, 2026-11-18) : les réglages de l'assistant y défilaient dans leur
    // brique, et une brique y retrouvait sa hauteur au seul rechargement, figée (relevé du 19/12).
    var HEIGHTS = ['content', 'fill', 'scroll'];
    /** La taille UTILE d'une brique `fill` ou `scroll` dans une colonne qui défile : cette part de
     *  la hauteur de la fenêtre (la borne du 2026-11-18, désormais par nature). */
    var USEFUL_SHARE = 0.5;
    /** La nature de hauteur de l'emplacement `slot` ; `content` quand il n'en dit rien. Pure. */
    function heightOf(slot) {
        var height = slot && slot.height;
        return HEIGHTS.indexOf(height) >= 0 ? height : HEIGHTS[0];
    }
    /** Le plus de pixels que prend, en suivant son contenu, la brique d'emplacement `slot` posée
     *  dans la zone `zone` d'une fenêtre haute de `viewport` : dans la colonne du VOLET (`'panel'`),
     *  qui défile d'un seul tenant, sa taille utile pour une `fill` ou une `scroll` — au-delà son
     *  corps défile —, et aucune borne pour une `content`, qui s'y déroule entière (pas de
     *  défilement dans un défilement, Fabien, 2026-10-31). Hors du volet : aucune borne ici. Pure. */
    function fitLimit(slot, zone, viewport) {
        if (zone !== 'panel' || heightOf(slot) === 'content') return Infinity;
        return (viewport || 800) * USEFUL_SHARE;
    }
    /** La brique d'emplacement `slot`, posée dans la zone `zone`, SUIT-ELLE son contenu ? — la
     *  nature lue face au CONTENANT (décision de Fabien du 2026-12-19, voie 1 de l'avis du concile,
     *  `WAMA_VOLETS §3-ter`). `chosen` dit qui a choisi sa hauteur : `'hand'` (réglée à la main),
     *  `'page'` (déclarée par la page à cet endroit), `''` (personne : ajoutée depuis la palette,
     *  venue du volet). Une hauteur réglée à la main tient partout. Dans la colonne du VOLET, toute
     *  autre suit son contenu (bornée par `fitLimit`). Au CENTRE, qui défile d'un seul tenant :
     *  une `fill` remplit sa place ; ce que la page déclare À LA HAUTEUR DE SON CONTENU le suit
     *  (`slot.fit` : la card, la progression et la barre d'une page d'app) ; la hauteur que la page
     *  donne à toute autre est une hauteur choisie, qui tient — une `scroll` y défile en elle (la
     *  partition au-dessus du transport, la liste des segments au-dessus de la frise) ; sans hauteur
     *  choisie, une `content` ou une `scroll` suit son contenu, et c'est la page qui défile. Pure. */
    function follows(slot, zone, chosen) {
        if (chosen === 'hand') return false;
        if (zone === 'panel') return true;
        if (heightOf(slot) === 'fill') return false;
        // Une `content` que la page déclare au centre suit son contenu AU-DESSUS de sa hauteur
        // déclarée (`floorOf`, 2026-12-20) ; une `scroll` y tient la sienne.
        return !!(slot && slot.fit) || chosen !== 'page' || heightOf(slot) === 'content';
    }
    /** Le PLANCHER, en rangées, de la brique d'emplacement `slot` posée dans `zone` quand elle suit
     *  son contenu : la hauteur que la PAGE lui déclare au centre, pour une `content` qu'elle ne
     *  déclare pas à la hauteur de son contenu (`slot.fit`) — elle grandit à son contenu, jamais
     *  sous cette hauteur (décision de Fabien du 2026-12-20, « le plancher du transport » : une
     *  hauteur qui TENAIT coupait les contrôles du transport — 18 à 29 px mesurés —, et suivre sans
     *  plancher réduisait les Actions et écrasait la rangée épinglée, 19/12). 0 ailleurs. Pure. */
    function floorOf(slot, zone, chosen) {
        if (zone !== 'grid' || chosen !== 'page' || !slot || slot.fit || heightOf(slot) !== 'content') return 0;
        return slot.h > 0 ? slot.h : 0;
    }

    // ── RÉDUIRE en bande (B17, marche 2 de l'ordre du 2026-12-19 ; Fabien, 2026-12-13 : « comme
    // dans Ableton Live, une brique UI trop réduite devient une sorte d'onglet qui porte juste son
    // titre » — il y tient). Sous sa taille MINIMALE, une brique ne montre plus que sa barre de
    // titre : son corps se masque, la place qu'elle ne prend plus va aux voisines de sa pile ; on
    // l'agrandit, elle se rouvre. La HAUTEUR d'abord (`WAMA_VOLETS §3-ter`, « la hauteur
    // d'abord ») : la bande est horizontale. Rien ne se garde de plus — la réduction se LIT de la
    // taille, que la disposition garde déjà.
    /** Le minimum, en px : 46 px n'ont la place que du titre, 92 px celle du titre et d'une ligne de
     *  corps (le transport, mesuré : 46 px de corps) ; la frontière passe entre les deux. Écrit en
     *  rangées (1,5 rangée de 46 px) jusqu'au 2026-12-21 : les rangées de 11,5 px l'auraient divisé
     *  par quatre — c'est une taille de LECTURE, pas une unité de la grille. */
    var MIN_SIZE = 69;
    /** La brique, haute de `height` px, se RÉDUIT-ELLE en bande ? Jamais celle qui suit son contenu
     *  (`follows`) : sa hauteur EST son contenu (la barre d'une file tient sur une ligne). Pure. */
    function reduces(height, follows) {
        return !follows && height > 0 && height < MIN_SIZE;
    }
    /** Les briques RÉDUITES d'une pile haute de `height` px qui partage sa hauteur par poids
     *  (`list` : `[{id, h}]`, `h` le poids) — d'après la part que chacune RECEVRAIT, pas sa taille
     *  du moment, que la réduction change (la bande rend sa place aux autres). `follows(id)` : la
     *  brique suit-elle son contenu ? Rend la liste des ids réduits, dans l'ordre de la pile. Pure. */
    function bandsOf(list, height, follows) {
        var total = (list || []).reduce(function (s, e) { return s + (e.h > 0 ? e.h : 1); }, 0) || 1;
        return (list || []).filter(function (e) {
            return reduces(height * (e.h > 0 ? e.h : 1) / total, follows ? follows(e.id) : false);
        }).map(function (e) { return e.id; });
    }
    /** La brique, large de `width` px, se réduit-elle en bande dans la LARGEUR (B17, marche 2,
     *  2026-12-20 — permise par la grille de 48 colonnes) ?
     *  Le MÊME minimum que la hauteur (`MIN_SIZE`, 69 px) : une brique a une taille
     *  minimale, quel que soit le sens. Réduite, elle ne montre que son titre, écrit à la VERTICALE
     *  (la bande d'Ableton) ; une pile partage la largeur de son panneau, elle s'y réduit entière.
     *  Une brique qui suit son contenu le suit en HAUTEUR : sa largeur, elle, se choisit — elle
     *  s'y réduit comme une autre, et ne suit plus son contenu le temps de l'être (son corps est
     *  masqué : le suivre l'écraserait à la hauteur de sa barre). Pure. */
    function narrows(width) {
        return width > 0 && width < MIN_SIZE;
    }

    // ── Les FRONTIÈRES JOINTES — le MAGNÉTISME (décision de Fabien du 2026-12-19, `WAMA_VOLETS
    // §3-ter`) : « deux briques juxtaposées suivent la frontière que l'on déplace ; si un espace est
    // présent entre les deux, seul le bord que l'on déplace bouge ». Il remplace « aucun espace vide »
    // (B13) : la grille reste libre (les vues caméra du cam_analyzer), une frontière jointe se
    // partage. La règle est ici, pure ; un moteur ne fait que l'appliquer pendant le geste.

    /** La touche qui DÉCOLLE une frontière le temps d'un geste (décision de Fabien du 2026-12-19 :
     *  le magnétisme par défaut, au choix) : tenue pendant le retaillage, seul le bord tiré bouge,
     *  comme sans magnétisme. Le nom de la propriété de l'événement qui la dit (`shiftKey`, « Maj »). */
    var DETACH_KEY = 'shiftKey';
    // La touche TENUE, suivie une fois pour la page (revérification du 2026-12-20 : chaque moteur
    // créé ajoutait trois écouteurs à la fenêtre, jamais retirés). Un événement de geste qui la porte
    // suffit ; à défaut (gridstack ne transmet pas toujours la touche), la dernière frappe le dit.
    var detachHeld = false;
    if (global.addEventListener) {
        global.addEventListener('keydown', function (e) { if (e[DETACH_KEY]) detachHeld = true; });
        global.addEventListener('keyup', function (e) {
            if ((e.key || '').toLowerCase() === DETACH_KEY.replace(/Key$/, '')) detachHeld = false;
        });
        global.addEventListener('blur', function () { detachHeld = false; });
    }
    /** Le geste `e` (un événement, ou rien) décolle-t-il la frontière ? */
    function detaching(e) { return detachHeld || !!(e && e[DETACH_KEY]); }
    /** Pour chaque bord : l'axe, la taille, et de quel côté de la brique il est. */
    var JOINT_AXES = { e: ['x', 'w', 1], w: ['x', 'w', -1], s: ['y', 'h', 1], n: ['y', 'h', -1] };
    /** Les places `a` et `b` se touchent-elles par le bord `edge` de `a` (bout à bout, et se
     *  recouvrant sur l'autre axe) ? Pure. */
    function joinedBy(a, b, edge) {
        var ax = JOINT_AXES[edge];
        if (!ax) return false;
        var pos = ax[0], size = ax[1], across = pos === 'x' ? 'y' : 'x', span = size === 'w' ? 'h' : 'w';
        var overlaps = b[across] < a[across] + a[span] && a[across] < b[across] + b[span];
        return overlaps && (ax[2] > 0 ? b[pos] === a[pos] + a[size] : b[pos] + b[size] === a[pos]);
    }
    /** La brique `id` retaillée de `before` à `after`, dans une zone dont `places` sont les places
     *  AVANT le geste (`{id: {x, y, w, h}}`) : chaque voisine JOINTE au bord tiré le suit — son bord
     *  opposé ne bouge pas, elle se retaille d'autant ; une voisine séparée par un espace ne bouge
     *  pas. Une voisine ne descend pas sous `opts.min` (1) et une voisine que `opts.fixed(id)` dit
     *  fixe ne se retaille pas : le bord tiré s'arrête là où elle le permet (une brique fixe arrête
     *  qu'on la pousse ; on peut s'en éloigner, l'espace reste). `opts.edges` borne les bords suivis
     *  (tous par défaut). Rend `{place, moves: {voisine: place}}` — `place`, la brique retaillée,
     *  arrêtée s'il le fallait. Pure. */
    function joints(places, id, before, after, opts) {
        opts = opts || {};
        var min = opts.min || 1, fixed = opts.fixed || function () { return false; };
        var edges = opts.edges || ['e', 'w', 's', 'n'];
        var place = { x: after.x, y: after.y, w: after.w, h: after.h }, moves = {};
        edges.forEach(function (edge) {
            var ax = JOINT_AXES[edge], pos = ax[0], size = ax[1], far = ax[2] > 0;
            var was = far ? before[pos] + before[size] : before[pos];
            var now = far ? place[pos] + place[size] : place[pos];
            if (now === was) return;
            var grows = far ? now > was : now < was;
            var near = Object.keys(places).filter(function (other) {
                return other !== String(id) && joinedBy(before, places[other], edge);
            });
            if (!near.length) return;
            var bound = now;
            near.forEach(function (other) {
                var o = places[other];
                if (fixed(other)) { if (grows) bound = was; return; }
                // Le bord opposé de la voisine reste : elle garde au moins `min`.
                bound = far ? Math.min(bound, o[pos] + o[size] - min) : Math.max(bound, o[pos] + min);
            });
            if (bound !== now) {
                if (far) place[size] = bound - place[pos];
                else { place[size] = place[pos] + place[size] - bound; place[pos] = bound; }
            }
            near.forEach(function (other) {
                if (fixed(other)) return;
                var o = places[other], moved = moves[other] || { x: o.x, y: o.y, w: o.w, h: o.h };
                if (far) { moved[size] = moved[pos] + moved[size] - bound; moved[pos] = bound; }
                else moved[size] = bound - moved[pos];
                moves[other] = moved;
            });
        });
        return { place: place, moves: moves };
    }
    // ── INSÉRER sur une frontière jointe (marche 2 de l'ordre du 2026-12-19, `WAMA_VOLETS §3-ter` :
    // « lâcher sur une frontière jointe insère entre les deux »). gridstack, au lâcher, pousse les
    // briques vers le BAS, jamais de côté (mesuré, 2026-12-14) : la règle est ici, pure ; le moteur
    // l'applique au lâcher.
    /** Les frontières VERTICALES jointes de `places` (`{id: {x, y, w, h}}`, une même zone) : deux
     *  briques bout à bout dans la largeur qui se recouvrent en hauteur — `[{left, right, x, y, h}]`,
     *  `x` la colonne de la frontière, `y`/`h` la hauteur qu'elles partagent. `skip` : une brique qui
     *  n'y compte pas (celle qu'on glisse). Pure. */
    function seams(places, skip) {
        var ids = Object.keys(places).filter(function (id) { return id !== String(skip) && places[id]; });
        var out = [];
        ids.forEach(function (a) {
            ids.forEach(function (b) {
                var A = places[a], B = places[b];
                if (a === b || !joinedBy(A, B, 'e')) return;
                var top = Math.max(A.y, B.y), bottom = Math.min(A.y + A.h, B.y + B.h);
                out.push({ left: a, right: b, x: B.x, y: top, h: bottom - top });
            });
        });
        return out;
    }
    /** La brique de place `own` lâchée sur la frontière `seam` (`seams`) : elle prend la place
     *  entre les deux, sur la hauteur qu'elles partagent ; sa largeur, la sienne, au plus un TIERS
     *  de la leur (la grille en garde la finesse : trois briques égales au plus large) ; chacune la
     *  donne au prorata de sa largeur et garde au moins `opts.min` (1) colonne. Une brique que
     *  `opts.fixed(id)` dit fixe ne cède rien : l'insertion n'a pas lieu (null), comme lorsque la
     *  place manque. Rend `{place, moves: {voisine: place}}`. Pure. */
    function insertAt(places, seam, own, opts) {
        opts = opts || {};
        var min = opts.min || 1, fixed = opts.fixed || function () { return false; };
        var L = places[seam.left], R = places[seam.right];
        if (!L || !R || fixed(seam.left) || fixed(seam.right)) return null;
        var total = L.w + R.w;
        var n = Math.max(1, Math.min(own && own.w > 0 ? own.w : total, Math.floor(total / 3)));
        var fromL = Math.min(L.w - min, Math.round(n * L.w / total)), fromR = n - fromL;
        if (fromR > R.w - min) { fromR = R.w - min; fromL = n - fromR; }
        if (fromL < 0 || fromR < 0 || L.w - fromL < min || R.w - fromR < min) return null;
        var moves = {};
        moves[seam.left] = { x: L.x, y: L.y, w: L.w - fromL, h: L.h };
        moves[seam.right] = { x: R.x + fromR, y: R.y, w: R.w - fromR, h: R.h };
        return { place: { x: L.x + L.w - fromL, y: seam.y, w: n, h: seam.h }, moves: moves };
    }
    /** Les gestes nommés du moteur passent par la règle : un geste qu'une brique refuse n'a pas
     *  lieu (faux), quel que soit le moteur. Le moteur dit ce que chaque brique refuse par sa
     *  liste (`bricks()`, dont chaque ligne prend `limitsOf` de son emplacement). */
    function guard(layout) {
        Object.keys(GATES).forEach(function (name) {
            var gesture = layout[name];
            if (typeof gesture !== 'function') return;
            layout[name] = function (id, other) {
                var rows = typeof layout.bricks === 'function' ? layout.bricks() || [] : [];
                var ids = name === 'nest' || name === 'superpose' ? [id, other] : [id];
                var refused = ids.some(function (one) {
                    return rows.some(function (row) { return row.id === one && !allows(row, name); });
                });
                return refused ? false : gesture.apply(layout, arguments);
            };
        });
        return layout;
    }

    // La disposition de la PAGE : chaque moteur s'y déclare à sa création (`adopt`) ; une garde ou
    // un geste commun la trouve là, quel que soit le moteur.
    var current = null;

    global.WamaLayout = {
        treeOf: treeOf, firstLeaf: firstLeaf, leaves: leaves,
        normalize: normalize, bricksOf: bricksOf, prune: prune,
        fromPlaces: fromPlaces, fromColumn: fromColumn, fromDock: fromDock, same: same, show: show,
        fromStored: fromStored, toStored: toStored, COLUMNS: COLUMNS, LEGACY_COLUMNS: LEGACY_COLUMNS,
        inColumns: inColumns,
        CONTRACT: CONTRACT, missing: missing, GATES: GATES, allows: allows, limitsOf: limitsOf,
        HEIGHTS: HEIGHTS, USEFUL_SHARE: USEFUL_SHARE, heightOf: heightOf, fitLimit: fitLimit,
        follows: follows, floorOf: floorOf, seams: seams, insertAt: insertAt, DETACH_KEY: DETACH_KEY, detaching: detaching, MIN_SIZE: MIN_SIZE, ROW_HEIGHT: ROW_HEIGHT, LEGACY_ROW_HEIGHT: LEGACY_ROW_HEIGHT, inRows: inRows, reduces: reduces, bandsOf: bandsOf,
        narrows: narrows,
        joinedBy: joinedBy, joints: joints,
        docks: Docks, edges: edges, edgeNodes: edgeNodes, isSide: isSide, menuAt: menuAt,
        nests: nests, scaleWeights: scaleWeights, groupOf: groupOf, cleanStacks: cleanStacks,
        superposing: superposing, cleanTabs: cleanTabs, tabGroupOf: tabGroupOf, insertTabs: insertTabs,
        fillNest: fillNest, windows: windows, popup: popup,
        adopt: function (layout) { current = guard(layout); return current; },
        page: function () { return current; },
    };
})(window);
