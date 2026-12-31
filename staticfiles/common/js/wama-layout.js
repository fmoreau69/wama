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
 * remettre. Cinquième : la brique COMPOSÉE (`nests(host)`) — l'arbre de ses briques, leurs poids et
 * sa tête ; le moteur ne fait que poser un panneau seul ou composé dans sa zone. Sixième :
 * les AUTRES FENÊTRES (`windows(host)`, `popup`) — le moteur ne fait que sortir le panneau et l'y
 * remettre. Septième (2026-12-21, marche 3 de `WAMA_VOLETS §3-ter`) : SUPERPOSER en onglets — la
 * forme gardée (`tabs`), la place d'un onglet, et la GRAMMAIRE DE DÉPÔT décidée par Fabien, la même
 * partout : l'onglet (le titre) d'une brique SUPERPOSE, à la place que montre le trait ; un bord
 * intérieur IMBRIQUE de ce côté, et son centre DANS la brique visée (marche 4) ; une frontière
 * jointe INSÈRE entre les deux ; le vide de la grille POSE (le magnétisme) ; la zone d'un bord de
 * la page y PLACE (rétablie le 2026-12-21 au soir, marche 4.1).
 *
 * Le vocabulaire (les mots décidés : placer à côté, superposer, imbriquer) — un NŒUD est :
 *   { brick: id }                  une brique ;
 *   { rows: [nœud, …] }            des nœuds placés l'un SOUS l'autre ;
 *   { columns: [nœud, …] }         des nœuds placés CÔTE À CÔTE ;
 *   { tabs: [onglet, …], active }  des ONGLETS superposés, un seul visible : chacun une brique
 *                                  (`id`) ou une composition (`{nest}`, 2026-12-22, décision de
 *                                  Fabien : « une brique d'onglet doit pouvoir comporter des
 *                                  sous-briques ») ; `active`, la tête de l'onglet ouvert ;
 *   { nest: composition }          une brique COMPOSÉE d'autres, toutes visibles, qui se déplacent
 *                                  d'un bloc — un arbre `{rows|columns: [part…]}` dont chaque part
 *                                  est `{brick, size}` ou une composition, `size` son poids, ou un
 *                                  groupe d'onglets `{tabs: [part…], active, size}` (2026-12-23) — la
 *                                  forme gardée `nests`, plus bas ; elle remplace la « pile »
 *                                  (Fabien, 2026-12-21 : « remplacée par l'imbrication »).
 * Une description : `{ engine, frozen, zones: {centre, panel, left}, edges: {bord: nœud}, away: [id…] }`,
 * chaque zone un nœud ou `null` — le centre, le volet droit, et le volet gauche (`left`, absent d'une page
 * dont ses sections ne sont pas des briques, 2026-12-24). Les fonctions ci-dessous sont PURES (testées en V8,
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
            var contents = [], open = null;
            node.tabs.map(tabNode).filter(Boolean).forEach(function (content) {
                if (headOf(content) === node.active) open = content.tabs ? content.active : node.active;
                // Un onglet qui n'est plus qu'un groupe d'onglets se fond dans le sien.
                contents = contents.concat(content.tabs ? content.tabs.map(tabNode) : [content]);
            });
            if (contents.length < 2) return contents[0] || null;
            return { tabs: contents.map(tabOf), active: open || headOf(contents[0]) };
        }
        if (node.nest) return nestNode(nestRoot(node.nest));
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

    /** L'ONGLET `tab` (un `id`, ou une composition `{nest}`) en nœud, et l'inverse : une brique seule
     *  s'y écrit par son `id`. `headOf(node)` : la tête d'un nœud, sa première brique — c'est elle
     *  qui nomme l'onglet, sa composition et le panneau. */
    function tabNode(tab) { return typeof tab === 'string' ? { brick: tab } : normalize(tab); }
    function tabOf(node) { return node.brick !== undefined ? node.brick : node; }
    function headOf(node) { return bricksOf(node)[0]; }

    /** Les briques d'un nœud, dans l'ordre de lecture. */
    function bricksOf(node) {
        if (!node) return [];
        if (node.brick !== undefined) return [node.brick];
        if (node.tabs) return [].concat.apply([], node.tabs.map(tabNode).map(bricksOf));
        if (node.nest) return nestIds(node.nest);
        return [].concat.apply([], (node.rows || node.columns).map(bricksOf));
    }

    /** Le nœud sans les briques que `keep(id)` écarte (une zone tirée d'un arbre qui en porte
     *  plusieurs). */
    function prune(node, keep) {
        if (!node) return null;
        if (node.brick !== undefined) return keep(node.brick) ? node : null;
        if (node.nest) return nestNode(nestRoot(node.nest, keep));
        if (node.tabs) {
            // Une composition qui perd sa tête en change : l'onglet ouvert reste ouvert sous la neuve.
            var active = null;
            var left = node.tabs.map(function (tab) {
                var whole = tabNode(tab), part = prune(whole, keep);
                if (part && headOf(whole) === node.active) active = headOf(part);
                return part;
            });
            return normalize({ tabs: left.filter(Boolean), active: active });
        }
        var dir = node.rows ? 'rows' : 'columns', kept = {};
        kept[dir] = node[dir].map(function (c) { return prune(c, keep); }).filter(Boolean);
        return normalize(kept);
    }

    /** Ce que porte la place du panneau de tête `id` : un groupe d'onglets, une composition, ou la
     *  brique seule — chaque onglet lui-même une brique ou une composition. `nests` et `tabs`, à leur
     *  forme gardée. Le premier onglet d'un groupe peut être une composition : l'une et l'autre
     *  portent alors la même tête, et c'est le groupe qui est à la place. */
    function leafOf(nests, tabs, id) {
        function content(c) { return (nests || {})[c] ? { nest: nests[c] } : { brick: c }; }
        var group = (tabs || {})[id];
        if (!group) return content(id);
        return { tabs: group.ids.map(content).map(tabOf), active: group.active };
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

    /** La zone du VOLET dans le vocabulaire : une colonne, ou, le volet en bande (`panelColumns`), une grille
     *  comme celle du centre. */
    function fromPanel(places, leafOf, columns) {
        return columns > 1 ? fromPlaces(places, leafOf) : fromColumn(places, leafOf);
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
    //   { slots: {id: {x, y, w, h, zone, sized?, open?}} | null, frozen, docked: {bord: [[id…]…]},
    //     nests: {tête: composition}, tabs: {tête: {ids: [id…], active}}, removed: [id…], added: [clé…],
    //     collapsed: {id: bool} }                          (`open`, `collapsed` : `folds`, 2026-12-23)
    // (`nests` le 2026-12-21, à la place des piles `stacks: {tête: [{id, h}…]}`, relues en `rows`).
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
            if (p.open) q.open = p.open * k;
            out[id] = q;
        });
        return out;
    }

    /** Les bords d'épinglage, dans l'ordre où ils se lisent. */
    var EDGES = ['top', 'bottom', 'left', 'right'];
    function isBand(edge) { return edge === 'top' || edge === 'bottom'; }

    /** La disposition GARDÉE `stored` d'une page dont les emplacements déclarés sont `slots`
     *  (`[{id, x, y, w, h, zone}]`, briques ajoutées comprises) dans le vocabulaire — ce que le
     *  moteur en service en montre à l'ouverture (`describe`), aux places près : une composition
     *  gardée n'en est une qu'à deux briques connues au moins (`buildAll`), une brique
     *  retirée n'est plus dans la disposition, une place gardée sans zone est dans la grille, et
     *  `has` dit les zones que la page porte (`{centre, panel, left}`, les deux premières par défaut) : faute
     *  de l'une, ses briques vont dans la première des autres (`zoneIn`). */
    function fromStored(stored, slots, has) {
        stored = stored || {};
        has = has || { centre: true, panel: true };
        var saved = stored.slots || {}, removed = stored.removed || [];
        var keep = function (id) { return removed.indexOf(id) < 0; };
        var known = {};
        slots.forEach(function (s) { known[s.id] = true; });
        // Les compositions gardées, par la règle commune (`cleanNests` : une brique dans une seule,
        // deux au moins, la tête est la première ; une ancienne pile `stacks` lue en `rows`).
        var lone = {}, composed = cleanNests(stored.nests, known, stored.stacks, lone);
        // Les groupes d'ONGLETS gardés (2026-12-21), par la même règle (`cleanTabs`) : un onglet est
        // une brique seule ou la TÊTE d'une composition (2026-12-22).
        var tabbed = cleanTabs(stored.tabs, known, composed, lone);
        var layout = { nests: composed, tabs: tabbed };
        function panel(id) { return leafOf(composed, tabbed, id); }
        var pinned = {}, docked = homeDocks(stored, slots);
        function pin(id) {
            if (!known[id]) return null;
            pinned[id] = true;
            return panel(panelOf(layout, id));
        }
        var edges = edgeNodes(docked, pin, keep), sides = sideNodes(docked, pin, keep);
        var inZone = { centre: [], panel: [], left: [] }, columns = {};
        Object.keys(SIDE_ZONES).forEach(function (zone) { columns[zone] = panelColumns(stored, COLUMNS, zone); });
        slots.forEach(function (s) {
            if (pinned[s.id] || panelOf(layout, s.id) !== s.id) return;
            var place = saved[s.id] || s;
            var zone = zoneIn(place === s ? s.zone : place.zone, has);
            inZone[zone].push(Object.assign({ id: s.id }, SIDE_ZONES[zone] ? inPanel(place, columns[zone], place !== s)
                                               : { x: place.x, y: place.y, w: place.w, h: place.h }));
        });
        var zones = { centre: prune(fromPlaces(inZone.centre, panel), keep) };
        Object.keys(SIDE_ZONES).forEach(function (zone) {
            if (zone === 'panel' || has[zone]) zones[zone] = prune(fromPanel(inZone[zone], panel, columns[zone]), keep);
        });
        return { frozen: !!stored.frozen, zones: zones, edges: edges, sides: sides, away: [] };
    }

    /** L'inverse : une description (`{frozen, zones, edges, sides}`) remise au FORMAT GARDÉ, pour un moteur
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
        var places = {}, nested = {}, tabs = {}, docked = {}, flattened = [];
        /** Ce que porte la feuille `node` (normalisée), gardé sous sa tête : une composition, un groupe
         *  d'onglets et la composition de chacun. */
        function group(node) {
            if (node.tabs) {
                var contents = node.tabs.map(tabNode);
                tabs[headOf(node)] = { ids: contents.map(headOf), active: node.active };
                contents.forEach(group);
            } else if (node.nest) {
                nested[headOf(node)] = nestRoot(node.nest);
            }
        }
        function sizeOfLeaf(node) {
            var ids = bricksOf(node);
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
            group(node);
            places[s.ids[0]] = { x: x, y: y, w: w, h: s.h, zone: zone };
            // Au volet, une hauteur réglée À LA MAIN (`sized`) le reste.
            var was = (previous.slots || {})[s.ids[0]];
            if (SIDE_ZONES[zone] && was && was.sized) places[s.ids[0]].sized = true;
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
        var sides = Object.keys(SIDE_ZONES);
        sides.forEach(function (zone) {
            if (zones[zone]) place(zones[zone], zone, 0, 0, panelColumns(previous, columns, zone));
        });
        EDGES.forEach(function (edge) {
            var node = desc.edges && desc.edges[edge];
            if (!node) return;
            node = normalize(node);
            var lineNodes = node[isBand(edge) ? 'rows' : 'columns'] || [node];
            docked[edge] = lineNodes.map(function (line) {
                line = normalize(line);
                var heads = (line[isBand(edge) ? 'columns' : 'rows'] || [line]).map(function (n) {
                    n = normalize(n);
                    group(n);
                    return headOf(n);
                });
                return heads;
            });
        });
        var covering = [];                  // ce que les volets portent en onglets
        Object.keys(desc.sides || {}).forEach(function (id) {
            docked[id] = [desc.sides[id].map(function (n) {
                n = normalize(n);
                group(n);
                covering.push(n);
                return headOf(n);
            })];
        });
        // Ce qui n'est plus dans la disposition : épinglé (sa place d'avant reste la sienne),
        // dans une autre fenêtre, ou RETIRÉ.
        var present = {};
        [zones.centre].concat(sides.map(function (zone) { return zones[zone]; }), EDGES.map(function (e) { return desc.edges && desc.edges[e]; }), covering)
            .forEach(function (n) { bricksOf(n).forEach(function (id) { present[id] = true; }); });
        var away = desc.away || [], removed = [];
        var before = previous.slots || {};
        slots.forEach(function (s) {
            if (!places[s.id] && (before[s.id] || !present[s.id])) {
                var p = before[s.id] || s;
                places[s.id] = { x: p.x, y: p.y, w: p.w, h: p.h, zone: SIDE_ZONES[p.zone] ? p.zone : 'grid' };
            }
            if (!present[s.id] && away.indexOf(s.id) < 0) removed.push(s.id);
        });
        return {
            layout: { slots: places, columns: columns, frozen: !!desc.frozen, docked: docked, nests: nested,
                      row_height: ROW_HEIGHT, tabs: tabs, removed: removed,
                      collapsed: previous.collapsed || {}, side_panels: previous.side_panels || {} },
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

    /** Ce que chaque VOLET porte en ONGLETS à côté du sien (2026-12-25, `docked` au nom d'un volet), dans
     *  l'ordre : `{volet: [nœud, …]}`. Une liste, pas un nœud `tabs` : un panneau peut être lui-même un groupe
     *  d'onglets, et les deux se confondraient. L'AUTRE volet peut en être un : il s'y dit par son nom. */
    function sideNodes(docked, leafOf, keep) {
        var out = {};
        Object.keys(SIDE_PANELS).forEach(function (id) {
            var kept = [].concat.apply([], (docked || {})[id] || []).map(function (key) {
                return SIDE_PANELS[key] ? { brick: key } : prune(leafOf(key), keep);
            }).filter(Boolean);
            if (kept.length) out[id] = kept;
        });
        return out;
    }
    /** Les bords de la disposition `layout`, où chaque emplacement que la page déclare en onglet d'un volet
     *  (`slot.dock`, la palette) est à cette place de DÉPART tant que la disposition n'en dit rien — ni place,
     *  ni bord, ni composition, ni onglet. Pure. */
    function homeDocks(layout, slots) {
        var docked = layout.docked || {}, said = {};
        [].concat(Object.keys(layout.slots || {}),
                  [].concat.apply([], Object.keys(layout.nests || {}).map(function (head) {
                      return nestIds(nestRoot(layout.nests[head]));
                  })),
                  [].concat.apply([], Object.keys(layout.tabs || {}).map(function (key) {
                      return (layout.tabs[key] || {}).ids || [];
                  })),
                  [].concat.apply([], Object.keys(docked).map(function (edge) { return [].concat.apply([], docked[edge]); }))
        ).forEach(function (id) { said[id] = true; });
        return slots.reduce(function (out, slot) {
            return slot.dock && !said[slot.id] ? Docks.put(out, slot.id, sideHost({ docked: out }, slot.dock) || slot.dock) : out;
        }, docked);
    }

    /** L'ÉPINGLAGE en LIGNES (2026-10-27, Fabien : un petit élément « se placerait à côté, collé
     *  au transport ») : `{bord: [[panneau, …], …]}` — en haut et en bas des lignes de panneaux
     *  côte à côte, à gauche et à droite des colonnes (`surfaces._clean_docked`) ; au nom d'un VOLET
     *  (`SIDE_PANELS`, 2026-12-25), une seule ligne : ses onglets, dont peut être l'autre volet. Chaque
     *  fonction rend un NOUVEL objet.
     *  Pures (testées en V8). */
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
        /** La tête d'une brique composée (ou d'un groupe d'onglets) a changé : son épinglage la suit. */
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
            if (SIDE_PANELS[edge] && rows.length) rows[0].push(key);
            else if (edge === 'bottom' || edge === 'right') rows.push([key]);
            else rows.unshift([key]);
            return out;
        },
        /** `edge` est-il un des quatre bords ? (Un côté où imbriquer se dit des mêmes mots.) */
        isEdge: function (edge) { return EDGES.indexOf(edge) >= 0; },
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
                      left: 'Épinglé à gauche', right: 'Épinglé à droite',
                      left_panel: 'En onglet du volet gauche', right_panel: 'En onglet du volet droit' };
    /** Une colonne (gauche, droite) n'a pas sa place sur une fenêtre de téléphone. */
    function isSide(edge) { return edge === 'left' || edge === 'right'; }

    /** Un menu de titre, sous le bouton qui l'ouvre (le menu commun des cards). */
    function menuAt(btn, entries, title) {
        var r = btn.getBoundingClientRect();
        if (global.WamaCardMenu) global.WamaCardMenu.ouvrir(r.left, r.bottom + 4, entries, title);
    }

    /** Les BORDS d'une page, pour tout moteur. `host` — ce que le moteur fournit :
     *    layout                  la disposition (`docked`, `nests`, `tabs`, `frozen`) — le même objet que le
     *                            moteur, que les bords lisent et dont ils changent `docked` ;
     *    dockEdges               les bords que le serveur applique (`surfaces.DOCK_EDGES`) ;
     *    frameHost               l'élément où poser le cadre ;
     *    panels()                les panneaux de la page (une brique, ou la tête de sa brique composée) ;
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
     *    titles(key), sections(key), seams(key, own), cellAt(x, y, size), placeOf(key), room(place,
     *    side, skip), superpose(target, moving, index, place), nest(own, other, place, brick, side),
     *    moveTo(key, cell), insert(key, plan), keyOf(id)   ce que le GLISSER vise dans la page (plus
     *                            bas) ; `moveTo` et `insert` rendent d'abord à la page un panneau épinglé ;
     *    reaches(x, y)           ce point est-il dans une zone HORS du cadre — un volet —, là où elle se
     *                            voit (2026-12-23) : la même grammaire y vaut, sauf épingler — facultatif ;
     *    view()                  `{top, bottom}` : ce qui se voit de la page entre l'en-tête et le pied, un
     *                            volet en bande compris — facultatif, le cadre à défaut ;
     *    pinSide(id, edge, beside, before)   épingler un VOLET (`SIDE_PANELS`) ailleurs (`pinSidePanel`) —
     *                            facultatif ; `sideAway(id)`, il est dans une autre fenêtre ;
     *    sideEl(id)              l'élément du volet `id`, dont le titre (`[data-wama-panel-head]`) reçoit
     *                            des panneaux en onglets — facultatif ; `fronted()`, son onglet ouvert a changé ;
     *    showTab(ids)            ouvrir l'onglet que forment ces briques (un glisser s'y attarde) ;
     *    homeOf(key)             le rectangle d'où part une PART qu'on tire (son onglet, son titre) :
     *                            relâchée là, elle reste — facultatif ;
     *    lets(key, geste), mayPin(key)   ce que le panneau permet (`allows` ; s'épingler) — facultatifs ;
     *    quietly(fn)             `fn` n'est pas un geste : rien de ce qu'elle bouge ne se garde ;
     *    pinned()                un panneau a changé de bord : la disposition se garde ;
     *    keep()                  une ligne a été retaillée : les places et la disposition se gardent ;
     *    reopen(key, px)         une bande qu'on retaille à `px` rouvre le panneau REPLIÉ qui la commande
     *                            (`folds`) ; faux s'il reste replié (trop bas) — facultatif ;
     *    resized()               les bords ont changé de taille.
     *  Rend `{frame, regions, covers, apply, release, releaseAll, docked(key), places(), forget(key),
     *  pin(docked), dock(key, bord, à côté de?, avant?), showSide(volet, key), sideOf(key), resize(key, cases),
     *  menu(key, btn), allowed(edge), said(edge), sideShown(volet), margins, startDrop,
     *  moveDrop, endDrop, dragIn, dragPanel, dragSide, sideMenu, place, dropping}`. */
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
        // Les VOLETS reçoivent des panneaux EN ONGLETS (2026-12-25, accord de Fabien : la palette « en onglet
        // avec l'explorateur ») : `docked` au nom d'un volet. Leur région est DANS le volet, sous son titre,
        // où une barre d'onglets commence par le volet lui-même. Hors du cadre et de ses quatre bords : rien
        // ne s'écarte pour eux. Le volet couvert garde sa mise en page dessous (la feuille le rend invisible) :
        // ses sections, mesurées à zéro, y perdraient leur hauteur.
        var covers = {};
        Object.keys(SIDE_PANELS).forEach(function (id) {
            var el = host.sideEl ? host.sideEl(id) : null, head = el && el.querySelector('[data-wama-panel-head]');
            if (!head) return;
            var region = document.createElement('div'), bar = document.createElement('div');
            region.className = 'wama-side-region';
            region.dataset.edge = id;
            region.hidden = true;
            head.parentNode.insertBefore(region, head.nextSibling);
            bar.className = 'wama-brick-tabbar wama-side-tabs';
            bar.setAttribute('role', 'tablist');
            covers[id] = { el: el, head: head, region: region, bar: bar,
                           name: (head.querySelector('h5') || head).textContent.trim() };
            bar.addEventListener('click', function (ev) {
                var tab = ev.target.closest('[data-side-tab]');
                if (tab) showSide(id, tab.dataset.sideTab);
            });
            head.insertBefore(bar, head.firstChild);
        });
        /** Le volet `id` est-il dans une autre fenêtre ? */
        function awaySide(id) { return !!(host.sideAway && host.sideAway(id)); }
        /** Le volet de cette page dont la disposition GARDÉE fait de `id` un onglet, quelle que soit la largeur ;
         *  '' sinon. Un volet logé chez l'autre ne porte rien : ce qu'on lui destine va chez son hôte. */
        function lodgedIn(id) {
            var at = covers[id] ? sideHost(layout, id) : '';
            return at && covers[at] ? at : '';
        }
        /** Le volet que porte EN CE MOMENT celui dont `id` est un onglet : en large, aucun des deux dans une
         *  autre fenêtre ; '' sinon — `id` se tient seul. */
        function carrierOf(id) {
            var at = host.sidesWide() ? lodgedIn(id) : '';
            return at && !awaySide(id) && !awaySide(at) ? at : '';
        }
        /** Les onglets du volet `id`, dans l'ordre : ses panneaux, ceux qui ont quelque chose à montrer, et
         *  l'autre volet s'il en est un (2026-12-25). */
        function tabsIn(id) {
            var here = Array.prototype.map.call(covers[id].region.children, function (el) { return el.dataset.panel; });
            return [].concat.apply([], layout.docked[id] || []).filter(function (key) {
                return SIDE_PANELS[key] ? carrierOf(key) === id : here.indexOf(key) >= 0 && host.shownOf(key);
            });
        }
        /** Le nom de ce qu'on épingle : un panneau, ou un volet. */
        function nameOf(key) { return covers[key] ? covers[key].name : host.labelOf(key); }
        /** Voit-on le volet `id` LUI-MÊME — ni sous un de ses onglets, ni sous un autre du volet qui le porte ? */
        function sideShown(id) {
            var at = carrierOf(id);
            return !awaySide(id) && (at ? frontIn(at) === id : !frontIn(id));
        }
        /** `el` est-il là où l'on peut viser : ni dans une autre fenêtre, ni dans un volet qu'un onglet couvre ? */
        function inSight(el) {
            return el.ownerDocument === document && !Object.keys(covers).some(function (id) {
                return covers[id].el.contains(el) && !covers[id].region.contains(el) && !sideShown(id);
            });
        }
        /** Celui qu'il montre ; '' : le volet lui-même — le choix gardé (`side_panels`, `front`) n'a plus rien
         *  à montrer (la palette, disposition figée), ou il n'y en a pas. */
        function frontIn(id) {
            var said = ((layout.side_panels || {})[id] || {}).front, key = said && !SIDE_PANELS[said] ? host.keyOf(said) : said;
            return key && tabsIn(id).indexOf(key) >= 0 ? key : '';
        }
        function paintSide(id) {
            var c = covers[id], keys = tabsIn(id), front = frontIn(id), tabs = keys.length ? [''].concat(keys) : [];
            c.el.classList.toggle('is-covered', !!front);
            c.region.hidden = !front || !!SIDE_PANELS[front];       // l'autre volet se pose lui-même dessus (la feuille)
            var below = c.head.offsetTop + c.head.offsetHeight;
            c.region.style.top = below + 'px';
            Array.prototype.forEach.call(c.region.children, function (el) {
                el.classList.toggle('is-front', el.dataset.panel === front);
            });
            c.head.classList.toggle('has-tabs', !!tabs.length);
            while (c.bar.children.length > tabs.length) c.bar.removeChild(c.bar.lastChild);
            tabs.forEach(function (key, i) {
                var tab = c.bar.children[i];
                if (!tab) {
                    tab = c.bar.appendChild(document.createElement('button'));
                    tab.type = 'button';
                    tab.className = 'wama-brick-tab';
                    tab.setAttribute('role', 'tab');
                }
                tab.dataset.sideTab = key || id;
                tab.textContent = nameOf(key || id);
                tab.classList.toggle('is-active', key === front);
                tab.setAttribute('aria-selected', key === front ? 'true' : 'false');
            });
        }
        /** Le volet `id` montre son onglet `key` (le nom du volet : lui-même) — une LECTURE, comme l'onglet
         *  ouvert d'un groupe : figée aussi. Vrai s'il a changé. */
        function showSide(id, key) {
            if (!covers[id]) return false;
            if (key === id) key = '';
            if (key === frontIn(id) || (key && tabsIn(id).indexOf(key) < 0)) return false;
            frontSidePanel(layout, id, key);
            paintSide(id);
            if (host.fronted) host.fronted();
            return true;
        }
        /** Le volet dont le panneau `key` est un onglet, '' sinon. */
        function sideOf(key) {
            var edge = Docks.edgeOf(layout.docked, key);
            return covers[edge] ? edge : '';
        }
        // La page s'écarte de ce que chaque bord occupe — relu quand une région change de taille
        // (une bande plafonnée à la hauteur de la fenêtre, une colonne bornée par sa largeur).
        if (global.ResizeObserver) {
            var watcher = new global.ResizeObserver(function () { margins(); });
            Object.keys(regions).forEach(function (edge) { watcher.observe(regions[edge]); });
        }

        function clear(el) {
            el.classList.remove('is-docked', 'is-fit', 'is-front');
            choices.forEach(function (c) { if (c[0]) el.classList.remove('is-docked-' + c[0]); });
            el.style.removeProperty('--wama-fit-width');
            delete el.dataset.docked;
        }
        /** La taille d'un panneau épinglé se LIT dans sa place — cases × taille d'une case, en
         *  travers d'une bande ou d'une colonne —, jamais mesurée sur l'élément : reconstruit à
         *  l'instant (« Détacher », « Imbriquer », rechargement), il n'a pas encore sa hauteur, et la
         *  mesure rendait une cellule (46 px) — la bande s'écrasait sur le pied (relevé par Fabien le
         *  2026-10-27, reproduit sur le live). */
        function sizeOf(place, edge) {
            var s = host.span(place, isSide(edge));
            return Math.round(place[s.field] * s.unit);
        }
        /** La largeur qu'un panneau prend dans une ligne de bande quand il la PARTAGE : celle que
         *  ses briques déclarent (`rowWidth` — l'écriture à la lecture, un menu, à côté du
         *  transport), si toutes la déclarent — la plus large de parts l'une sous l'autre, la somme
         *  de parts côte à côte, la plus large de ses onglets ; sinon il partage la ligne avec les
         *  autres. */
        function fitWidthOf(key) {
            function widthOf(part) {
                if (part.brick !== undefined) return host.rowWidthOf(part.brick) || '';
                if (part.nest) return widthOf(part.nest);
                var parts = part.tabs ? part.tabs.map(tabNode) : part.rows || part.columns, ws = parts.map(widthOf);
                if (!ws.every(Boolean)) return '';
                return part.columns ? 'calc(' + ws.join(' + ') + ')' : 'max(' + ws.join(', ') + ')';
            }
            return widthOf(leafOf(layout.nests, layout.tabs, key));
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
                    if (narrow && (isSide(edge) || SIDE_PANELS[edge])) edge = '';
                    if (SIDE_PANELS[edge] && !covers[edge]) edge = '';      // cette page n'a pas ce volet
                    if (!edge) { release(key, el); return; }
                    if (!places[key]) {
                        var place = host.lift(key);
                        if (place) places[key] = place;
                    }
                    if (!places[key]) return;   // hors de toute zone : rien à épingler
                    var fit = isSide(edge) || SIDE_PANELS[edge] ? '' : fitWidthOf(key);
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
                        if (may(layout, 'resize') && (!host.lets || host.lets(head, 'resize'))) {
                            var grip = document.createElement('div');
                            grip.className = 'wama-dock-resize';
                            grip.title = 'Glisser pour retailler';
                            row.appendChild(grip);
                        }
                        rows.push(row);
                    });
                    while (region.firstChild) region.removeChild(region.firstChild);
                    rows.forEach(function (row) { region.appendChild(row); });
                });
                Object.keys(covers).forEach(function (id) {
                    var region = covers[id].region;
                    var wanted = [].concat.apply([], layout.docked[id] || [])
                        .filter(function (key) { return placed[key] === id; }).map(host.elementOf);
                    // Déjà rangés ainsi : les déplacer leur ferait perdre où ils défilent.
                    if (wanted.length === region.children.length
                        && wanted.every(function (el, i) { return region.children[i] === el; })) return;
                    while (region.firstChild) region.removeChild(region.firstChild);
                    wanted.forEach(function (el) { region.appendChild(el); });
                });
            });
            settleFronts(layout, host.keyOf);
            Object.keys(covers).forEach(paintSide);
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
         *  (`sizeOf`), et celle qu'il retrouve rendu à la page. `head`, ce premier panneau ; `cells`, la
         *  taille en cases : la poignée et le geste nommé (`resize`) passent par ici. */
        function resizeRow(head, cells) {
            var place = places[head];
            if (!place) return false;
            var side = isSide(Docks.edgeOf(layout.docked, head)), s = host.span(place, side);
            // Une bande garde au moins la hauteur d'un titre (une rangée d'avant, 46 px).
            var least = side ? 1 : Math.ceil(LEGACY_ROW_HEIGHT / s.unit);
            if (!side && host.reopen && !host.reopen(head, cells * s.unit)) { apply(); return false; }
            place[s.field] = Math.max(least, Math.min(s.max, Math.round(cells)));
            host.keep();
            apply();
            return true;
        }
        /** La ligne qui porte le panneau `key`, retaillée à `cells` cases — disposition modifiable. */
        function resize(key, cells) {
            var row = may(layout, 'resize') ? host.elementOf(key).closest('.wama-dock-row') : null;
            return !!row && resizeRow(row.dataset.head, cells);
        }
        if (global.WamaGestures) {
            global.WamaGestures.track(frame, {
                touchAction: false, threshold: 2,
                start: function (ev) {
                    var grip = may(layout, 'resize') && ev.target.closest('.wama-dock-resize');
                    if (!grip) return false;
                    var row = grip.parentNode, edge = Docks.edgeOf(layout.docked, row.dataset.head);
                    var side = isSide(edge);
                    // Le sens du geste : une bande du BAS grandit vers le haut, une colonne de
                    // DROITE vers la gauche. Une ligne garde au moins la hauteur d'un titre : une
                    // rangée de 46 px, celle d'avant le 2026-12-21 (une rangée de 11,5 px l'écraserait).
                    var sign = (edge === 'bottom' || edge === 'right') ? -1 : 1;
                    return { row: row, side: side, sign: sign, px: null,
                             unit: host.span(places[row.dataset.head], side).unit,
                             least: Math.max(host.span(places[row.dataset.head], false).unit, LEGACY_ROW_HEIGHT),
                             from: side ? row.offsetWidth : row.offsetHeight };
                },
                move: function (ev, c, d) {
                    c.px = Math.max(c.least, c.from + c.sign * (c.side ? d.dx : d.dy));
                    c.row.style.setProperty('--wama-row-size', c.px + 'px');
                    margins();
                },
                end: function (ev, c, how) {
                    if (how.moved && !how.cancelled && c.px != null) resizeRow(c.row.dataset.head, c.px / c.unit);
                    else apply();
                },
            });
        }

        /** Un bord que la page offre, là où elle est (une colonne : pas sur un téléphone). */
        function allowed(edge) {
            if (SIDE_PANELS[edge]) return !!covers[edge] && host.wide() && !awaySide(sideHost(layout, edge) || edge);
            return choices.some(function (c) { return c[0] === edge; }) && !(isSide(edge) && !host.wide());
        }
        /** Le panneau change de bord : `docked` est la disposition des bords d'après. */
        function pin(docked) {
            layout.docked = docked;
            apply();
            host.pinned();
        }
        /** Le panneau `key` épinglé au bord `edge`, à côté de `beside` ; en onglet d'un volet, il passe au
         *  premier plan, comme tout ce qu'on superpose. */
        function dock(key, edge, beside, before) {
            edge = lodgedIn(edge) || edge;      // un volet lui-même en onglet : à côté de lui, chez qui le porte
            if (SIDE_PANELS[edge]) frontSidePanel(layout, edge, key);
            pin(Docks.put(layout.docked, key, edge, beside, before));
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
            // En ONGLET d'un volet (2026-12-25), le dernier de sa barre. Pas d'un volet logé chez l'autre, même
            // revenu à son bord en étroit : le panneau irait chez son hôte, pas où le menu le dit.
            Object.keys(covers).filter(function (id) { return !lodgedIn(id) && !awaySide(id); }).forEach(function (id) {
                entries.push({ icone: 'fas ' + (current === id ? 'fa-check' : 'fa-folder'), libelle: EDGE_SAID[id],
                               desactive: current === id || narrow, agir: function () { dock(key, id); } });
            });
            // Dans une AUTRE FENÊTRE (2026-10-28) — un second écran ; pas sur un téléphone.
            entries.push({
                icone: 'fas fa-up-right-from-square', libelle: 'Dans une autre fenêtre',
                desactive: narrow, agir: function () { host.openWindow(key); },
            });
            host.panels().forEach(function (other) {
                var edge = Docks.edgeOf(layout.docked, other);
                if (other === key || !edge || SIDE_PANELS[edge] || !host.shownOf(other) || (narrow && isSide(edge))) return;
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
        //     le trait (moitié gauche : avant cet onglet, moitié droite : après) — sur celui d'une brique
        //     d'une composition, à elle, DANS la composition (2026-12-23) ;
        //   • dans la ZONE DE BORD de la zone centrale (le cadre), y PLACER le panneau, de ce côté —
        //     l'imbrication par zone : il ne défile plus avec la page ;
        //   • au bord d'un panneau épinglé, poser À CÔTÉ, de ce côté ; à son centre, l'IMBRIQUER ;
        //   • sur une FRONTIÈRE JOINTE de la page, INSÉRER entre les deux ;
        //   • DANS une brique de la page (marche 4, 2026-12-21) : près d'un de ses bords intérieurs,
        //     l'y IMBRIQUER de ce côté — les deux dans une composition, placée de ce côté ; hors de
        //     ses bords, au centre, l'imbriquer DANS elle, dessous (Fabien : « déposer à l'intérieur
        //     d'une brique UI hors des bords place la brique à l'intérieur de celle sur laquelle on
        //     dépose ») ;
        //   • là où plusieurs zones se RECOUVRENT sur un même bord — le cadre, une brique mère, sa
        //     fille — la bande de ce bord se PARTAGE en parts égales, la plus extérieure au bord
        //     (`levelAt`, décision de Fabien du 2026-12-22 : « la zone de dépôt de la fille serait
        //     déportée de la zone de dépôt de la mère, scindée en deux ») ; un panneau épinglé offre
        //     la même grammaire, la bande extérieure de sa ligne posant À CÔTÉ ; côte à côte,
        //     chacune garde sa largeur s'il y a la place à côté (`host.room`), sinon elles la
        //     partagent, et sous la taille minimale d'une brique le côté n'est pas offert ;
        //   • sur le TITRE d'un VOLET, SUPERPOSER à lui en onglet (2026-12-25) ;
        //   • dans le vide de la page, POSER (le moteur, le magnétisme) ;
        //   • ATTARDÉ sur un onglet qui n'est pas ouvert, il l'OUVRE, et vise ce qu'il porte (`lingerOn`).
        // Les zones de bord ont été retirées puis RÉTABLIES le 2026-12-21 (Fabien : « il faut garder
        // les zones et les afficher comme c'était déjà le cas ») — le cadre est la zone centrale,
        // bornée par l'en-tête, le pied et les volets : y placer un panneau, c'est déjà l'imbriquer
        // de ce côté. L'épingle du titre (`menu`) reste l'autre chemin. Lâché dans la page, un
        // panneau épinglé y revient À LA CASE VISÉE, comme tout ce qu'on lâche (2026-12-22 — il
        // reprenait son ancienne place). Les MÊMES gestes que les menus : le glisser n'est
        // qu'un autre chemin vers eux. Tout se dessine DANS le cadre. Ce que le moteur ajoute
        // (`host`) : les titres des panneaux (`titles(key)` → `[{key, head, rect, index, …}]` : `index`,
        // la place de cet onglet dans son groupe ; `into` et `names`, les briques et le nom de ce groupe
        // dans une composition ; `tabIds`, les briques de cet onglet ; `levels`, ce que désigne le titre
        // d'une brique d'une composition, `tabsTarget`), la case visée d'une zone (`cellAt`), la place
        // d'un panneau (`placeOf`), superposer (`superpose(target, moving, index, place)`), imbriquer
        // (`nest(target, moving, place, brick, side)`), les sections où imbriquer (`sections(key)` →
        // `[{key, id, title, rect, el, docked}]`), la place libre à côté d'un panneau
        // (`room(place, side, skip)`), poser à une case (`moveTo`), le panneau d'une brique
        // (`keyOf`) — et il appelle `startDrop` / `moveDrop` / `endDrop` depuis son propre glisser.
        /** Ce qui se voit de la page, `{top, bottom}` : le cadre, et le volet en bande qui le borde. */
        function seenArea() { return host.view ? host.view() : frame.getBoundingClientRect(); }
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
        dropChip.tabIndex = -1;                             // elle prend le focus d'un placement au clavier
        dropChip.setAttribute('role', 'status');            // ce que fera le lâcher se dit aussi
        frame.appendChild(dropHint);
        frame.appendChild(dropChip);
        var dropping = null;                // {key, fromDock, target, led}

        /** Le bord `edge` s'offre-t-il à ce qu'on glisse — un bord de la page, une brique qui s'épingle ? */
        function offered(edge) { return allowed(edge) && (!dropping || dropping.pins); }
        function pointIn(r, x, y) { return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom; }
        /** Superposer à un VOLET : l'onglet visé de son titre, avant ou après lui ; ailleurs sur le titre, après
         *  le dernier. Son propre onglet reste le premier. */
        function sideTarget(x, y, key, f) {
            var id = !dropping.pins ? '' : Object.keys(covers).filter(function (one) {
                if (one === key || lodgedIn(one) || awaySide(one)) return false;
                var r = covers[one].head.getBoundingClientRect();
                return r.width > 0 && pointIn(r, x, y);
            })[0];
            if (!id) return null;
            var c = covers[id], keys = tabsIn(id).filter(function (k) { return k !== key; });
            var tab = Array.prototype.filter.call(c.bar.children, function (one) {
                return pointIn(one.getBoundingClientRect(), x, y);
            })[0];
            var aimed = tab ? tab.dataset.sideTab : '', r = (tab || c.bar.lastElementChild || c.head.querySelector('h5') || c.head).getBoundingClientRect();
            if (aimed === key || (sideOf(key) === id && !keys.length)) return { kind: 'stay', said: dropping.label || nameOf(key) };
            var before = !!tab && aimed !== id && x < r.left + r.width / 2, head = c.head.getBoundingClientRect();
            return { kind: 'over', edge: id, line: true,
                     other: aimed === id ? keys[0] || '' : aimed || keys[keys.length - 1] || '',
                     before: before || aimed === id,
                     rect: { left: (before ? r.left : r.right) - f.left - TAB_LINE / 2, top: head.top - f.top,
                             width: TAB_LINE, height: head.height },
                     said: 'Superposer à « ' + nameOf(aimed || id) + ' » (onglets)' };
        }
        /** Le panneau que montre, sous le pointeur, un volet couvert. */
        function coverAt(x, y) {
            var id = Object.keys(covers).filter(function (one) {
                return !covers[one].region.hidden && pointIn(covers[one].region.getBoundingClientRect(), x, y);
            })[0];
            return id ? frontIn(id) : '';
        }
        /** Ce qu'un lâcher ferait en (x, y) : `{kind: 'edge' | 'tabs' | 'over' | 'nest' | 'seam' | 'beside'
         *  | 'stay', …, rect, said}`, ou null (dans la page). Les rectangles sont relatifs au cadre.
         *  Dans un VOLET (`host.reaches`), la même grammaire que dans la page (Fabien, 2026-12-23 : « une
         *  règle universelle dépendant de la largeur de la brique ») ; il n'a pas de bord où épingler.
         *  Dans l'ordre : le bord tout proche, un panneau épinglé, une frontière jointe, un titre, une
         *  brique de la page, la zone d'un bord. */
        function dropTarget(x, y, key) {
            var f = frame.getBoundingClientRect();
            var framed = pointIn(f, x, y), cover = coverAt(x, y), side = sideTarget(x, y, key, f);
            if (!framed && !cover && !side && !(host.reaches && host.reaches(x, y))) return null;
            // Une PART relâchée là d'où on l'a tirée — son onglet, son titre — reste où elle est
            // (2026-12-22) : un titre à peine bougé ne la sort pas de son panneau.
            if (dropping.home && pointIn(dropping.home, x, y)) {
                return { kind: 'stay', said: dropping.label || host.labelOf(key) };
            }
            if (side) return side;
            var dist = framed ? { top: y - f.top, bottom: f.bottom - y, left: x - f.left, right: f.right - x }
                : { top: Infinity, bottom: Infinity, left: Infinity, right: Infinity };
            var near = '';
            Object.keys(dist).forEach(function (edge) {
                if (offered(edge) && dist[edge] <= EDGE_ZONE && (!near || dist[edge] < dist[near])) near = edge;
            });
            if (near && dist[near] <= EDGE_FIRST) return edgeTarget(near);
            // Le panneau que montre un volet couvert : ses briques, aux mêmes gestes ; rien de ce qu'il couvre.
            if (cover) {
                var over = cover === key && dropping.fromDock ? null : titleUnder(x, y, key, cover);
                return (over ? tabsTarget(over, x, y, f) : cover === key && dropping.fromDock ? null : sectionTarget(x, y, f, dist, cover))
                    || { kind: 'stay', said: dropping.label || host.labelOf(key) };
            }
            // Le TITRE (l'onglet) sous le pointeur, épinglé ou dans la page : c'est lui qui superpose.
            var title = titleUnder(x, y, key);
            var items = frame.querySelectorAll('.wama-dock-row > [data-panel]');
            for (var i = 0; i < items.length; i++) {
                var el = items[i], other = el.dataset.panel, r = el.getBoundingClientRect();
                if (!pointIn(r, x, y)) continue;
                // Relâché sur lui-même : il reste où il est (un titre à peine bougé ne désépingle pas).
                // (Une PART qu'on en tire — un onglet, une brique — peut, elle, y viser une autre place.)
                if (other === key && dropping.fromDock) return { kind: 'stay', said: host.labelOf(key) };
                if (title && title.key === other) return tabsTarget(title, x, y, f);
                // Ses briques offrent la même grammaire que celles de la page (décision de Fabien du
                // 2026-12-22) : la bande extérieure de sa ligne pose À CÔTÉ, ses bords intérieurs
                // imbriquent de ce côté, le centre d'une brique l'imbrique dedans.
                var inner = sectionTarget(x, y, f, dist, other);
                if (inner) return inner;
                var column = isSide(el.dataset.docked);
                var t = column ? (y - r.top) / r.height : (x - r.left) / r.width;
                var box = { left: r.left - f.left, top: r.top - f.top, width: r.width, height: r.height };
                // Hors de ses briques (son cadre, sa poignée) : son CENTRE l'IMBRIQUE — si ses briques
                // le permettent (`sections`) —, ses côtés posent à côté.
                var opens = dropping.sections.some(function (sec) { return sec.key === other; });
                if (opens && t > 0.3 && t < 0.7) {
                    return { kind: 'nest', other: other, rect: box,
                             said: 'Imbriquer dans « ' + host.labelOf(other) + ' »' };
                }
                return dropping.pins ? besideTarget(other, el.dataset.docked, t < 0.5, r, f) : null;
            }
            // Une FRONTIÈRE JOINTE de la page (2026-12-20) : lâchée dessus, la brique s'insère entre
            // les deux — prises au DÉBUT du geste (`host.seams`), le moteur bougeant les briques
            // pendant le survol.
            var seam = seamUnder(x, y);
            if (seam) {
                var sr = seam.rect;
                var said = !seam.left ? 'Insérer avant « ' + host.labelOf(seam.right) + ' »'
                    : !seam.right ? 'Insérer après « ' + host.labelOf(seam.left) + ' »'
                    : 'Insérer entre « ' + host.labelOf(seam.left) + ' » et « ' + host.labelOf(seam.right) + ' »';
                return { kind: 'seam', plan: seam.plan, line: !!seam.at.width, said: said,
                         rect: { left: sr.left - f.left, top: sr.top - f.top, width: sr.width, height: sr.height } };
            }
            if (title) return tabsTarget(title, x, y, f);
            // Une brique de la page : la zone d'un bord du cadre qui la recouvre n'en est qu'un niveau
            // (2026-12-22) ; dans le vide, cette zone garde toute sa largeur.
            return sectionTarget(x, y, f, dist, null) || (near ? edgeTarget(near) : null);
        }
        function edgeTarget(edge) {
            return { kind: 'edge', edge: edge, said: EDGE_SAID[edge].replace('Épinglé', 'Épingler') };
        }
        /** À CÔTÉ du panneau épinglé `other` (de bord `edge`, rectangle `r`), avant ou après lui. */
        function besideTarget(other, edge, before, r, f) {
            var box = { left: r.left - f.left, top: r.top - f.top, width: r.width, height: r.height };
            if (isSide(edge)) {
                box.height /= 2;
                if (!before) box.top += box.height;
            } else {
                box.width /= 2;
                if (!before) box.left += box.width;
            }
            return { kind: 'beside', other: other, edge: edge, before: before, rect: box,
                     said: 'À côté de « ' + host.labelOf(other) + ' »' };
        }
        var SIDE_SAID = { top: 'au-dessus de', bottom: 'en dessous de', left: 'à gauche de', right: 'à droite de' };
        /** Les NIVEAUX qui se rejoignent sur le bord `side` de la section `s`, du plus extérieur au
         *  plus intérieur (décision de Fabien du 2026-12-22) : le cadre, quand sa zone de bord la
         *  recouvre (une brique de la page) ; « à côté », quand c'est un bout de la ligne d'un
         *  panneau épinglé ; chaque brique mère dont le bord est le sien (`s.levels`, lu au début du
         *  geste) ; elle-même. */
        function levelsOf(s, side, dist) {
            var out = [];
            if (!s.docked && offered(side) && dist[side] <= EDGE_ZONE) out.push({ frame: true });
            if (s.docked && !SIDE_PANELS[s.docked] && dropping.pins && isSide(s.docked) !== isSide(side)
                && (s.levels || {}).outer && s.levels.outer[side]) {
                out.push({ beside: true });
            }
            ((s.levels || {})[side] || []).forEach(function (lv) { out.push(lv); });
            out.push({ leaf: true });
            return out;
        }
        /** Les colonnes libres à côté du panneau `key`, au début du geste (sans le panneau glissé). */
        function roomOf(key, side) {
            var memo = dropping.rooms, k = key + ':' + side;
            if (!(k in memo)) {
                var place = dropping.places[key] || host.placeOf(key);
                memo[k] = host.room && place ? host.room(place, side, dropping.key) : 0;
            }
            return memo[k];
        }
        /** Côte à côte, chacune garderait-elle au moins la taille minimale d'une brique ? Elles
         *  s'élargissent s'il y a la place à côté (le panneau entier) ; sinon elles partagent la
         *  largeur visée, et sous le minimum le côté n'est pas offert (décision du 2026-12-22). */
        function fitsBeside(s, lv, side, width) {
            if (!isSide(side)) return true;
            if (!s.docked && ((lv.leaf && !(s.levels && s.levels.composed)) || (lv.path && !lv.path.length))) {
                if (roomOf(s.key, side) > 0) return true;
            }
            return !narrows(width / 2);
        }
        /** IMBRIQUER dans une brique — de la page (`pinned` vide) ou du panneau épinglé `pinned` —
         *  sous le pointeur (`dropping.sections`, prises au début du geste : le moteur écarte les
         *  panneaux pendant le survol). Près d'un bord, la bande se PARTAGE entre les niveaux qui s'y
         *  rejoignent (`levelAt`) : le cadre (l'épingler), « à côté » (la ligne d'un panneau épinglé),
         *  une brique mère (`{path}`, une composition de ce côté), la brique elle-même (de ce côté) ;
         *  hors des bords, au centre, l'imbriquer DANS elle, dessous. */
        function sectionTarget(x, y, f, dist, pinned) {
            var list = (dropping && dropping.sections) || [];
            for (var i = 0; i < list.length; i++) {
                var s = list[i], r = s.rect;
                if ((pinned ? s.key !== pinned : !!s.docked) || !pointIn(r, x, y) || !r.width || !r.height) continue;
                var d = { top: y - r.top, bottom: r.bottom - y, left: x - r.left, right: r.right - x };
                var best = null;
                EDGES.forEach(function (side) {
                    var dim = isSide(side) ? r.width : r.height, levels = levelsOf(s, side, dist);
                    var at = levelAt(d[side], dim, levels.length);
                    if (at < 0) return;
                    var band = borderBand(dim, levels.length);
                    if (!best || d[side] / band < best.ratio) best = { side: side, level: levels[at], ratio: d[side] / band };
                });
                var lv = best && best.level;
                if (lv && lv.frame) return edgeTarget(best.side);
                if (lv && lv.beside) {
                    var item = frame.querySelector('.wama-dock-row > [data-panel="' + s.key + '"]');
                    if (item) return besideTarget(s.key, s.docked, best.side === 'left' || best.side === 'top',
                                                  item.getBoundingClientRect(), f);
                }
                var side = lv && !lv.beside ? best.side : '';
                var whole = lv && lv.path ? lv.rect : r;
                if (side && !fitsBeside(s, lv, side, whole.width)) side = '';
                var box = { left: whole.left - f.left, top: whole.top - f.top, width: whole.width, height: whole.height };
                if (!side) box = { left: r.left - f.left, top: r.top - f.top, width: r.width, height: r.height };
                if (side === 'top' || side === 'bottom') box.height /= 2;
                if (side === 'left' || side === 'right') box.width /= 2;
                if (side === 'bottom') box.top += box.height;
                if (side === 'right') box.left += box.width;
                var named = side && lv.path ? lv.names : s.title;
                var target = side && lv.path ? { path: lv.path, ids: lv.ids } : s.id;
                return { kind: 'nest', other: s.key, target: target, side: side || 'bottom', page: !s.docked,
                         rect: box, said: side ? 'Imbriquer ' + SIDE_SAID[side] + ' « ' + named + ' »'
                                               : 'Imbriquer dans « ' + s.title + ' »' };
            }
            return null;
        }
        /** Les briques MÈRES dont un bord est aussi celui de la section (`el`, rectangle `r`), côté par
         *  côté, de la plus extérieure à la plus proche : `{side: [{path, rect, names}]}` — la
         *  composition (`fillNest`, `data-nest-path`) dont le bord touche le sien, à 3 px près ;
         *  `composed`, la section est-elle dans une composition ? `outer`, côté par côté, son bord
         *  est-il celui de son panneau ? Lu au début du geste. */
        function nestLevels(el, r, sections) {
            var out = { composed: false, outer: {} };
            var item = el.closest('[data-panel]'), ir = item ? item.getBoundingClientRect() : null;
            /** La brique mère `n` — une composition, un groupe d'onglets —, que son bord partagé désigne. */
            function mother(n, path) {
                return {
                    path: path,
                    // Ses briques, celles qu'elle ne montre pas comprises (retirées, vides), sauf
                    // celle qu'on en tire : elle se retrouve par elles si la composition change
                    // avant le lâcher (une brique fille qu'on en sort, `nestFind`).
                    ids: ownAll(n, '.wama-brick-section').map(function (o) {
                        return o.dataset.slot;
                    }).filter(function (id) { return dropping.mine.indexOf(id) < 0; }),
                    rect: n.getBoundingClientRect(),
                    names: (n.querySelector(':scope > .wama-nest-title') || {}).title
                        || sections.filter(function (o) { return o.el && n.contains(o.el); })
                            .map(function (o) { return o.title; }).join(' + '),
                };
            }
            EDGES.forEach(function (side) {
                var at = r[side];
                /** Le bord de `n` est-il celui de ce qu'il porte ? En haut d'un groupe d'onglets ou d'une brique
                 *  mère, sa barre les sépare. */
                function shares(n) {
                    var bar = side === 'top' ? nestBar(n) : null;
                    var edge = n.getBoundingClientRect()[side], near = Math.abs(edge - at) <= 3 + (bar ? bar.offsetHeight : 0);
                    at = edge;
                    return near;
                }
                var found = [], group = item && ownAll(item, '.wama-brick-tabbar:not(.is-member)')[0];
                // Son bord est-il celui de son panneau (la bande extérieure de la ligne d'un épinglé) ?
                out.outer[side] = !!ir && Math.abs(ir[side] - r[side]) <= 3;
                for (var n = el.parentElement; n && !n.dataset.panel; n = n.parentElement) {
                    if (!n.classList.contains('wama-brick-nest') || n.dataset.nestPath == null) continue;
                    out.composed = true;
                    if (!shares(n)) break;
                    found.unshift(mother(n, n.dataset.nestPath ? n.dataset.nestPath.split('.').map(Number) : []));
                }
                // Le panneau est un groupe d'onglets : son bord le désigne tout entier (2026-12-23).
                if (group && !(n && !n.dataset.panel) && shares(group.parentNode)) found.unshift(mother(group.parentNode, []));
                out[side] = found;
            });
            return out;
        }
        // px : l'épaisseur du TRAIT qui montre où l'onglet s'insère.
        var TAB_LINE = 4;
        /** SUPERPOSER sur le titre `title` (`{key, rect, index}`) : la moitié gauche de l'onglet visé
         *  insère avant lui, la droite après ; le trait se dessine à cette frontière. Le titre d'une brique
         *  d'une COMPOSITION (`levels` : `[{ids, names}]`, ce qu'il désigne) superpose à elle ; celui de sa
         *  première brique est aussi le sien : ses niveaux s'y partagent la hauteur, le plus extérieur en
         *  haut (2026-12-23) — la règle d'un bord partagé (`levelAt`). */
        function tabsTarget(title, x, y, f) {
            var tr = title.rect, after = x > tr.left + tr.width / 2, seen = title.seen || tr;
            var lineX = (after ? tr.right : tr.left) - f.left - TAB_LINE / 2;
            var levels = title.levels || [], count = levels.length || 1, band = tr.height / count;
            var at = Math.max(0, Math.min(count - 1, Math.floor((y - seen.top) / (seen.height / count))));
            var area = seenArea(), top = Math.max(area.top, tr.top + at * band) - f.top, aimed = levels[at];
            return { kind: 'tabs', other: title.key, into: aimed ? aimed.ids : title.into, tabIds: title.tabIds,
                     index: (title.index || 0) + (after ? 1 : 0), page: true,
                     rect: { left: Math.max(0, Math.min(lineX, f.width - TAB_LINE)), top: top, width: TAB_LINE,
                             height: Math.min(tr.top + (at + 1) * band, area.bottom) - f.top - top },
                     said: 'Superposer à « ' + (aimed ? aimed.names : title.names || host.labelOf(title.key)) + ' » (onglets)' };
        }
        // px : de part et d'autre d'une frontière jointe, la bande qui y insère.
        var SEAM_ZONE = 12;
        // … au bout d'une colonne, ce qu'elle prend sur la brique : la marge autour d'elle, pas son bord.
        var SEAM_END = 6;
        /** La frontière jointe sous le pointeur — la plus proche (`dropping.seams`, prises au début du
         *  geste : `[{left, right, at: {left, top, height | width}, plan, rect}]`, en px de la fenêtre ;
         *  `width` : une frontière entre deux briques l'une sous l'autre). Au BOUT d'une colonne, elle ne vaut
         *  qu'au-delà de la brique : son bord garde ses niveaux d'imbrication (Fabien, 2026-12-22). */
        function seamUnder(x, y) {
            var best = null, least = SEAM_ZONE;
            ((dropping && dropping.seams) || []).forEach(function (s) {
                var at = s.at, off = Math.abs(at.width ? y - at.top : x - at.left);
                var into = !s.left ? y - at.top : !s.right ? at.top - y : 0;
                if (into > SEAM_END) return;
                var along = at.width ? x >= at.left && x <= at.left + at.width : y >= at.top && y <= at.top + at.height;
                if (along && off <= least && !(best && off === least)) { best = s; least = off; }
            });
            return best;
        }
        /** Le panneau de `el` est-il en train de glisser vers sa place ? */
        function inMotion(el) {
            var panel = el && el.closest('[data-panel]');
            return !!(panel && panel.getAnimations && panel.getAnimations().length);
        }
        /** Le TITRE (l'onglet) d'un panneau sous le pointeur — de la page ou épinglé (2026-10-28 pour
         *  la page ; tout panneau depuis le 2026-12-21). Le titre et non le corps : le moteur écarte
         *  le panneau qu'on survole, son corps se déroberait sous le pointeur. `only` : ceux de ce panneau. */
        function titleUnder(x, y, key, only) {
            var mine = function (t) { return !only || t.key === only; };
            var live = seenTitles(key).filter(mine);
            // Un titre EN CHEMIN n'est pas une cible : le moteur fait glisser les panneaux qu'on survole, et
            // celui qui passe sous le pointeur prenait la place de la brique visée (2026-12-23).
            for (var i = 0; i < live.length; i++) if (pointIn(live[i].rect, x, y) && !inMotion(live[i].head)) return live[i];
            // …ou là où le titre ÉTAIT au début du geste (`dropping.titles`) : c'est là que
            // l'utilisateur vise, et le moteur a pu écarter le panneau entre-temps. Le repère se
            // dessine sur le titre RÉEL.
            var then = ((dropping && dropping.titles) || []).filter(mine);
            for (var j = 0; j < then.length; j++) {
                if (pointIn(then[j].rect, x, y)) {
                    return Object.assign({}, then[j], { seen: then[j].rect, rect: then[j].head.getBoundingClientRect() });
                }
            }
            return null;
        }
        // px : une cible saisie sur un titre de la page le RESTE tant que le pointeur ne s'en
        // éloigne pas davantage — le moteur déplace le panneau visé pendant qu'on le survole.
        var TARGET_HOLD = 24;
        function showDrop(x, y) {
            var t = dropping.target;
            Object.keys(dropZones).forEach(function (edge) {
                dropZones[edge].classList.toggle('is-off', !offered(edge));
                dropZones[edge].classList.toggle('is-active', !!t && t.kind === 'edge' && t.edge === edge);
            });
            dropHint.classList.toggle('is-shown', !!(t && t.rect));
            dropHint.classList.toggle('is-line', !!(t && (t.kind === 'tabs' || t.line)));
            var f = frame.getBoundingClientRect();
            if (t && t.rect) {
                // Une brique plus haute que l'écran : le repère ne passe ni sous l'en-tête ni sous le pied. (Le
                // titre d'un volet est à la hauteur de l'en-tête, à côté de lui.)
                var area = t.kind === 'over' || t.whole ? { top: -Infinity, bottom: Infinity } : seenArea();
                var least = area.top - f.top, most = area.bottom - f.top;
                var from = Math.max(least, Math.min(t.rect.top, most)), to = Math.min(most, t.rect.top + t.rect.height);
                dropHint.style.left = t.rect.left + 'px';
                dropHint.style.top = from + 'px';
                dropHint.style.width = t.rect.width + 'px';
                dropHint.style.height = Math.max(0, to - from) + 'px';
            }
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
            // (Venue de la palette, elle s'ajoute : le geste d'une page entièrement modifiable.)
            if (!may(layout, 'move') || !key) return;
            // Sur une colonne, un panneau de la page n'a pas où aller ; un panneau épinglé, lui, y revient.
            if (!fromDock && !host.wide()) return;
            dropping = { key: key, fromDock: fromDock, target: null, size: size || host.placeOf(key),
                         pins: !host.mayPin || host.mayPin(key),
                         mine: host.mineOf ? host.mineOf(key) : [key], places: {}, rooms: {} };
            readTargets();
            frame.classList.add('is-dropping');
        }
        /** Les titres qu'on voit : un volet qu'un onglet couvre garde les siens dessous. */
        function seenTitles(key) { return host.titles(key).filter(function (t) { return inSight(t.head); }); }
        /** Ce que le geste peut viser, là où c'est à l'écran : au début du geste — et de nouveau quand la
         *  page a défilé sous un placement au clavier (`place`). */
        function readTargets() {
            var key = dropping.key;
            dropping.titles = seenTitles(key);
            dropping.home = host.homeOf ? host.homeOf(key) : null;
            dropping.sections = (host.sections ? host.sections(key) : []).filter(function (s) { return !s.el || inSight(s.el); });
            // Les briques mères qui partagent un bord avec chaque section (2026-12-22).
            dropping.sections.forEach(function (s) {
                s.levels = s.el ? nestLevels(s.el, s.rect, dropping.sections) : {};
            });
            // La place de chaque panneau de la page AU DÉBUT du geste : un groupe ou une composition
            // s'y posera.
            dropping.titles.concat(dropping.sections).forEach(function (t) {
                if (!dropping.places[t.key]) dropping.places[t.key] = host.placeOf(t.key);
            });
            // Les frontières jointes, d'après les places du DÉBUT (`own` : la place du panneau glissé,
            // ou celle qu'aura la brique de la palette).
            dropping.seams = (host.seams && host.seams(key, dropping.size)) || [];
        }
        /** Dans le vide de la page, la CASE visée : pour tout ce que le moteur ne mène pas lui-même.
         *  (Sur une colonne, il n'y a pas de case : un panneau épinglé reprend sa place.) */
        function cellUnder(x, y) {
            if (!(dropping.fromDock || dropping.led) || !dropping.size || !host.wide()) return null;
            var t = host.cellAt(x, y, dropping.size);
            if (t && dropping.fromDock) t.said = 'Remettre dans la page, ici';
            return t;
        }
        // ms : un glisser qui s'attarde sur un onglet fermé l'ouvre.
        var TAB_OPENS = 600;
        /** L'onglet FERMÉ sous le pointeur, et ce qui l'ouvre : `{el, open}` — celui d'un volet, ou d'un groupe.
         *  Le volet d'où le moteur tire le panneau ne se couvre pas : il masquerait ce qu'on tient. */
        function closedTabUnder(x, y) {
            var found = null;
            Object.keys(covers).forEach(function (id) {
                // (Celui qu'il porte en onglet compte : l'autre onglet ouvert le cacherait aussi.)
                if (!dropping.led && !dropping.fromDock && [id].concat(tabsIn(id)).some(function (one) {
                    return covers[one] && covers[one].el.contains(host.elementOf(dropping.key));
                })) return;
                Array.prototype.forEach.call(covers[id].bar.children, function (tab) {
                    if (tab.classList.contains('is-active') || !pointIn(tab.getBoundingClientRect(), x, y)) return;
                    found = { el: tab, open: function () { return showSide(id, tab.dataset.sideTab); } };
                });
            });
            var title = found || !host.showTab ? null : titleUnder(x, y, dropping.key, coverAt(x, y));
            if (title && title.tabIds && !title.head.classList.contains('is-active')) {
                found = { el: title.head, open: function () { return host.showTab(title.tabIds); } };
            }
            return found;
        }
        /** Un glisser S'ATTARDE sur un onglet fermé (2026-12-25, accord de Fabien) : il l'ouvre, et ce qu'il
         *  montre devient une cible. Une seule règle pour tous les onglets, à la souris comme au clavier. */
        function lingerOn(x, y) {
            var tab = closedTabUnder(x, y), was = dropping.linger;
            if (was && tab && was.el === tab.el) return;
            if (was) clearTimeout(was.timer);
            dropping.linger = tab;
            if (!tab) return;
            tab.timer = setTimeout(function () {
                if (!dropping || dropping.linger !== tab || !tab.open()) return;
                dropping.lock = null;
                readTargets();
                moveDrop(dropping.at.x, dropping.at.y);
            }, TAB_OPENS);
        }
        function moveDrop(x, y) {
            if (!dropping) return;
            dropping.at = { x: x, y: y };
            lingerOn(x, y);
            var t = dropTarget(x, y, dropping.key), lock = dropping.lock;
            if (t && t.page) {
                // La place de la cible au moment où on la SAISIT : le groupe s'y posera, pas là où le
                // moteur l'aura poussée pendant le survol.
                t.place = dropping.places[t.other] || host.placeOf(t.other);
                dropping.lock = { x: x, y: y, target: t };
            } else if (!t && lock && Math.hypot(x - lock.x, y - lock.y) <= TARGET_HOLD) {
                t = lock.target;
            } else {
                dropping.lock = null;
            }
            dropping.target = t || cellUnder(x, y);
            showDrop(x, y);
        }
        function cancelDrop() {
            if (dropping && dropping.linger) clearTimeout(dropping.linger.timer);
            dropping = null;
            frame.classList.remove('is-dropping');
        }
        // ÉCHAP pendant un glisser que mène le moteur : il remet le panneau à sa place, mais annonce le même
        // `dragstop` qu'un lâcher — sans ceci, la cible visée était jouée quand même (2026-12-24).
        global.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && dropping && !dropping.led) cancelDrop();
        }, true);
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
            else if (t.kind === 'tabs') host.superpose(t.into || t.other, d.key, t.index, t.place);
            else if (t.kind === 'nest') host.nest(t.other, d.key, t.place, t.target, t.side);
            else if (t.kind === 'seam') host.insert(d.key, t.plan);
            else if (t.kind === 'beside') pin(Docks.put(layout.docked, d.key, t.edge, t.other, t.before));
            else if (t.kind === 'over') dock(d.key, t.edge, t.other || undefined, t.before);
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
        function dragIn(id, label, size, gesture) {
            if (!may(layout, gesture || 'dragIn') || !host.wide()) return null;
            startDrop(id, false, size);
            if (!dropping) return null;
            dropping.label = label;
            dropping.led = true;             // son appelant le mène : le moteur n'y suit pas le pointeur
            return {
                move: function (x, y) {
                    moveDrop(x, y);
                },
                end: function (bring) {
                    var d = dropping;
                    cancelDrop();
                    if (!d || !d.target || d.target.kind === 'stay') return false;
                    // `bring` a pu renommer les panneaux visés — la cible, les deux voisins d'une
                    // frontière — quand la part qu'on en a sortie était leur tête : on les retrouve par
                    // les briques qu'ils portaient, celles qui y restent.
                    var t = d.target, aimed = !!t.other;
                    var keys = (aimed ? [t.other] : []).concat(t.plan ? Object.keys(t.plan.moves) : []);
                    var there = keys.map(function (k) { return bricksOf(leafOf(layout.nests, layout.tabs, k)); });
                    if (!bring(t)) return false;
                    d.key = host.keyOf(id);
                    var now = there.map(function (ids) {
                        return ids.map(function (b) { return host.keyOf(b); })
                            .filter(function (k) { return k && k !== d.key; })[0];
                    });
                    if (aimed) t.other = now[0];
                    if (t.plan) {
                        var moves = {};
                        keys.forEach(function (k, i) { if (now[i] && t.plan.moves[k]) moves[now[i]] = t.plan.moves[k]; });
                        t.plan = Object.assign({}, t.plan, { moves: moves });
                    }
                    if ((!aimed || t.other) && host.shownOf(d.key)) settleDrop(d);
                    return true;
                },
                cancel: cancelDrop,
            };
        }
        /** Le glisser d'un PANNEAU entier, de la page ou épinglé, que son appelant mène — au même contrat
         *  que `dragIn`. Sans cible, il reste où il est. */
        function dragPanel(key) {
            if (!may(layout, 'move') || !host.wide()) return null;
            startDrop(key, !!Docks.edgeOf(layout.docked, key));
            if (!dropping) return null;
            dropping.label = host.labelOf(key);
            dropping.led = true;
            return {
                move: moveDrop,
                end: function () {
                    var d = dropping;
                    cancelDrop();
                    if (!d || !d.target || d.target.kind === 'stay') return false;
                    settleDrop(d);
                    return true;
                },
                cancel: cancelDrop,
            };
        }

        // ── Un VOLET se place (2026-12-24, marche 4.3 ; B14 : « les volets deviennent des régions de la même
        // disposition ») : par son titre, ou par le menu de son épingle. Depuis le 2026-12-25 (GO de Fabien :
        // ils « doivent avoir les comportements des briques UI »), la grammaire est celle d'un panneau épinglé :
        // un bord de la page, À CÔTÉ de l'autre volet — la moitié visée dit avant ou après lui —, ou son TITRE, en
        // onglet. Lâché ailleurs, ou là où il est, il reste. Il ne quitte pas la page, il se replie.
        /** Placer ainsi le volet `id` changerait-il quelque chose ? Essayé sur une copie. */
        function sideMoves(id, edge, beside, before) {
            var trial = Object.assign({}, layout, { side_panels: JSON.parse(JSON.stringify(layout.side_panels || {})) });
            return pinSidePanel(trial, id, edge, beside, before);
        }
        /** L'autre volet que `id`, s'il se tient à un bord de cette page ; '' sinon. */
        function sideBeside(id) {
            var other = otherSide(id);
            return covers[other] && !awaySide(other) && !carrierOf(other) ? other : '';
        }
        /** Ce que fera le lâcher du volet `id` au bord `edge` : l'autre, s'il y est, garde sa place. */
        function sideSaid(id, edge) {
            var other = sideBeside(id);
            return EDGE_SAID[edge].replace('Épinglé', 'Épingler')
                + (other && sidePanelEdge(layout, other) === edge ? ', à côté de « ' + nameOf(other) + ' »' : '');
        }
        /** Ce que vise en (x, y) le volet `id`, nommé `label`. */
        function sideDrop(id, label, x, y) {
            var f = frame.getBoundingClientRect(), other = sideBeside(id), stay = { kind: 'stay', said: label };
            var over = sideTarget(x, y, id, f);
            if (over) return over.kind === 'stay' || !sideMoves(id, over.edge, over.other || undefined, over.before) ? stay : over;
            var tabbed = carrierOf(id), own = (tabbed ? covers[id].head : covers[id].el).getBoundingClientRect();
            if (own.width && pointIn(own, x, y)) return stay;
            // Le corps de l'autre volet : la moitié du côté de la fenêtre, ou celle du côté du centre.
            var r = other ? covers[other].el.getBoundingClientRect() : null;
            if (r && !(global.WamaPanels && global.WamaPanels.isCollapsed(SIDE_PANELS[other])) && pointIn(r, x, y)) {
                var edge = sidePanelEdge(layout, other), column = isSide(edge);
                var before = column ? x < r.left + r.width / 2 : y < r.top + r.height / 2;
                if (!sideMoves(id, edge, other, before)) return stay;
                var box = { left: r.left - f.left, top: r.top - f.top, width: r.width, height: r.height };
                var side = column ? 'width' : 'height';
                box[side] /= 2;
                if (!before) box[column ? 'left' : 'top'] += box[side];
                return { kind: 'beside', edge: edge, other: other, before: before, rect: box, whole: true,
                         said: 'À côté de « ' + nameOf(other) + ' »' };
            }
            // Au bord le plus DÉPASSÉ : hors du cadre — sur une bande de volet —, ou dans sa zone de bord.
            var dist = { top: y - f.top, bottom: f.bottom - y, left: x - f.left, right: f.right - x };
            var aimed = Object.keys(dist).filter(offered)
                .reduce(function (best, edge) { return !best || dist[edge] < dist[best] ? edge : best; }, '');
            if (!aimed || dist[aimed] > EDGE_ZONE) return null;
            return sideMoves(id, aimed) ? { kind: 'edge', edge: aimed, said: sideSaid(id, aimed) } : stay;
        }
        /** Le glisser du volet `id`, nommé `label`, que son appelant mène — au même contrat que `dragIn`. */
        function dragSide(id, label) {
            if (!may(layout, 'pin') || !host.sidesWide() || !host.pinSide || awaySide(id)) return null;
            dropping = { key: id, target: null, label: label, led: true, pins: true };
            frame.classList.add('is-dropping');
            return {
                move: function (x, y) {
                    if (!dropping) return;
                    dropping.target = sideDrop(id, label, x, y);
                    showDrop(x, y);
                },
                end: function () {
                    var t = dropping && dropping.target;
                    cancelDrop();
                    return !!t && t.kind !== 'stay' && host.pinSide(id, t.edge, t.other || undefined, t.before);
                },
                cancel: cancelDrop,
            };
        }
        /** Le menu de l'épingle du volet `id` : les lieux de celui d'un panneau (`menu`), sauf la page — les
         *  bords, en onglet de l'autre volet, une autre fenêtre, à côté de l'autre ; le sien coché. */
        function sideMenu(id, btn) {
            var tabbed = carrierOf(id), at = tabbed || sidePanelEdge(layout, id), other = tabbed || sideBeside(id);
            var entry = function (edge, icon, label, beside, before) {
                var off = !sideMoves(id, edge, beside, before);
                return { icone: 'fas ' + (!beside && edge === at ? 'fa-check' : icon), libelle: label, desactive: off,
                         agir: function () { host.pinSide(id, edge, beside, before); } };
            };
            var entries = choices.filter(function (c) { return !!c[0]; }).map(function (c) { return entry(c[0], c[1], c[2]); });
            if (other) entries.push(entry(other, 'fa-folder', EDGE_SAID[other]));
            entries.push({ icone: 'fas fa-up-right-from-square', libelle: 'Dans une autre fenêtre',
                           agir: function () { host.openWindow(id); } });
            if (other) {
                // Au même bord déjà, l'entrée les INVERSE : la souris le fait par la moitié visée, le clavier par ici.
                var edge = sidePanelEdge(layout, other), inner = innerSidePanel(layout);
                var first = !!inner && (inner === id) === (edge === 'right' || edge === 'bottom');
                entries.push(entry(edge, 'fa-table-columns', (!inner ? 'À côté de « ' : first ? 'Après « ' : 'Avant « ')
                    + nameOf(other) + ' »', other, !!inner && !first));
            }
            menuAt(btn, entries, 'Garder ce volet à l’écran');
        }

        // ── PLACER AU CLAVIER (proposition acceptée par Fabien le 2026-12-23) : le bouton « Placer… »
        // d'un titre prend ce que son titre tirerait ; une flèche saute à la cible la plus proche de ce
        // côté, Entrée pose, Échap annule. Aucune seconde grammaire : une cible est un POINT de l'écran
        // que `dropTarget` a nommé, et sauter, c'est y mener le même glisser (`moveDrop`). Le temps du
        // geste, une COUCHE du clavier commun a seule les frappes : aucune touche de la page ne change.
        var PLACING_KEYS = {
            'ArrowLeft': 'aim_left', 'ArrowRight': 'aim_right', 'ArrowUp': 'aim_up', 'ArrowDown': 'aim_down',
            'Enter': 'place', 'Escape': 'cancel',
        };
        var AIM = { aim_left: 'left', aim_right: 'right', aim_up: 'top', aim_down: 'bottom' };
        var AIM_STEP = 8;                   // px : le pas du relevé des bandes d'un bord
        var AIM_GAP = 14;                   // px : hors d'un panneau, dans le vide qui le borde
        var placing = null;                 // {drag, x, y, column, near, done}
        /** La colonne du point `x` : le volet de gauche, le centre ou le volet de droite. */
        function columnOf(x) {
            var f = frame.getBoundingClientRect();
            return x < f.left ? -1 : x > f.right ? 1 : 0;
        }
        /** Les cibles à l'écran : `[{x, y, near, edge, column}]`, une par lâcher possible — au milieu des
         *  points qui y mènent ; `near`, le panneau où elle est ; `edge`, un bord de la page. */
        function aims() {
            var f = frame.getBoundingClientRect(), area = seenArea(), found = {}, key = dropping.key;
            function probe(x, y, near, empty, over) {
                if (!over && (y < area.top || y > area.bottom)) return;
                var t = dropTarget(x, y, key) || (empty ? cellUnder(x, y) : null);
                if (!t || t.kind === 'stay' || t.kind === 'edge') return;
                var r = t.rect, id = [t.kind, t.said].concat(r ? [r.left, r.top, r.width, r.height].map(Math.round) : []).join('|');
                (found[id] = found[id] || []).push({ x: x, y: y, near: near });
            }
            // Le titre de chaque volet : ses onglets, ou lui seul.
            Object.keys(covers).forEach(function (id) {
                var c = covers[id];
                if (carrierOf(id) || awaySide(id)) return;
                (c.bar.children.length ? Array.prototype.slice.call(c.bar.children) : [c.head]).forEach(function (one) {
                    var r = one.getBoundingClientRect(), own = one.dataset.sideTab;
                    if (r.width) [0.25, 0.75].forEach(function (part) {
                        probe(r.left + part * r.width, r.top + r.height / 2, own && own !== id ? own : '', false, true);
                    });
                });
            });
            dropping.titles.forEach(function (t) {
                var count = (t.levels || []).length || 1;
                for (var level = 0; level < count; level++) {
                    [0.25, 0.75].forEach(function (part) {
                        probe(t.rect.left + part * t.rect.width, t.rect.top + (level + 0.5) * t.rect.height / count, t.key);
                    });
                }
            });
            dropping.sections.forEach(function (s) {
                var r = s.rect, cx = r.left + r.width / 2, cy = r.top + r.height / 2;
                probe(cx, cy, s.key);
                EDGES.forEach(function (side) {
                    var dim = isSide(side) ? r.width : r.height;
                    for (var d = AIM_STEP / 2; d < dim / 2; d += AIM_STEP) {
                        probe(side === 'left' ? r.left + d : side === 'right' ? r.right - d : cx,
                              side === 'top' ? r.top + d : side === 'bottom' ? r.bottom - d : cy, s.key);
                    }
                });
            });
            dropping.seams.forEach(function (s) {
                probe(s.at.left + (s.at.width || 0) / 2, s.at.top + (s.at.height || 0) / 2, s.left || s.right);
            });
            // Le vide qui borde un panneau — et, dans une colonne, la place avant lui.
            host.panels().forEach(function (other) {
                if (Docks.edgeOf(layout.docked, other) || !host.shownOf(other) || !inSight(host.elementOf(other))) return;
                var r = host.elementOf(other).getBoundingClientRect();
                if (!r.width) return;
                probe(r.left + AIM_GAP, r.bottom + AIM_GAP, other, true);
                if (other === key) return;
                probe(r.right + AIM_GAP, r.top + AIM_GAP, other, true);
                probe(r.left + AIM_GAP, r.top + AIM_GAP, other, true);
            });
            var out = Object.keys(found).map(function (id) { return found[id][Math.floor(found[id].length / 2)]; });
            Object.keys(regions).filter(offered).forEach(function (edge) {
                var inset = EDGE_FIRST / 2;
                out.push({ edge: edge,
                           x: edge === 'left' ? f.left + inset : edge === 'right' ? f.right - inset : f.left + f.width / 2,
                           y: edge === 'top' ? f.top + inset : edge === 'bottom' ? f.bottom - inset : f.top + f.height / 2 });
            });
            out.forEach(function (a) { a.column = columnOf(a.x); });
            return out;
        }
        /** Fait défiler ce qui porte la dernière cible, de plus d'une demi-fenêtre : rend de combien. */
        function scrollOn(side) {
            var key = placing.near && !Docks.edgeOf(layout.docked, placing.near) ? placing.near
                : host.panels().filter(function (k) { return !Docks.edgeOf(layout.docked, k) && host.shownOf(k); })[0];
            var box = key ? host.elementOf(key).parentElement : null;
            while (box && !(box.scrollHeight > box.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(box).overflowY))) {
                box = box.parentElement;
            }
            box = box || document.scrollingElement;
            var before = box.scrollTop, step = Math.min(box.clientHeight, frame.clientHeight) * 0.6;
            box.scrollTo({ top: before + (side === 'top' ? -step : step), behavior: 'instant' });
            return box.scrollTop - before;
        }
        /** Une flèche : la cible suivante de ce côté (`nextAim`) ; à court de cibles, la page défile
         *  d'abord. */
        function aimOn(side) {
            readTargets();                  // la page a pu défiler, à la molette aussi
            var list = aims(), next = nextAim(list, placing, side, true);
            for (var moved; !next && !isSide(side) && (moved = scrollOn(side));) {
                placing.y -= moved;
                readTargets();
                list = aims();
                next = nextAim(list, placing, side, true);
            }
            next = next || nextAim(list, placing, side);
            if (!next) return;
            placing.x = next.x;
            placing.y = next.y;
            placing.column = next.column;
            placing.near = next.near || placing.near;
            dropping.lock = null;           // un saut : la cible d'avant ne retient pas
            placing.drag.move(next.x, next.y);
        }
        function endPlacing(put) {
            var p = placing;
            if (!p) return;
            placing = null;
            var placed = !!put && p.drag.end();
            if (!put) p.drag.cancel();
            p.done(placed);
        }
        /** Mène `drag` (ce que rendent `dragIn` et `dragPanel`) au clavier, depuis le rectangle `from` ;
         *  `done(posé)` à la fin. Le focus parti ailleurs, rien ne se pose. */
        function place(drag, from, done) {
            if (!drag || !dropping || placing) return false;
            placing = { drag: drag, x: from.left + from.width / 2, y: from.top + from.height / 2,
                        column: columnOf(from.left + from.width / 2), near: host.keyOf(dropping.key), done: done };
            showDrop(placing.x, placing.y);
            dropChip.focus({ preventScroll: true });
            return true;
        }
        dropChip.addEventListener('focusout', function () {
            if (!placing) return;
            setTimeout(function () { if (placing && document.activeElement !== dropChip) endPlacing(false); }, 0);
        });
        if (global.WamaKeys) {
            global.WamaKeys.register({ owner: 'layout_placing', scope: 'layer', open: function () { return !!placing; },
                                       handle: function (e) {
                var act = global.WamaKeys.action(e, 'layout_placing', PLACING_KEYS);
                if (AIM[act]) aimOn(AIM[act]);
                else if (act === 'place' || act === 'cancel') endPlacing(act === 'place');
                else return false;
                return true;
            } });
        }
        // Un panneau ÉPINGLÉ : par son titre (ni ses boutons ni ses champs), au geste commun — au bord de la
        // page, ou sous le titre d'un volet.
        if (global.WamaGestures) [frame].concat(Object.keys(covers).map(function (id) { return covers[id].region; })).forEach(function (zone) {
            global.WamaGestures.track(zone, {
                touchAction: false, threshold: 6,
                start: function (ev) {
                    if (!may(layout, 'move') || ev.target.closest('button, select, input, textarea, a')) return false;
                    var head = ev.target.closest('.wama-brick-head');
                    // (Le titre d'une brique FILLE la sort de sa composition : le geste du moteur.)
                    if (head && head.classList.contains('is-member')) return false;
                    var el = head && head.closest('.wama-dock-row > [data-panel], .wama-side-region > [data-panel]');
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
        });

        return {
            frame: frame, regions: regions, covers: covers, apply: apply, release: release, releaseAll: releaseAll,
            dock: dock, showSide: showSide, sideOf: sideOf, sideShown: sideShown,
            margins: margins, pin: pin, resize: resize, menu: menu, allowed: allowed,
            startDrop: startDrop, moveDrop: moveDrop, endDrop: endDrop, dragIn: dragIn, dragPanel: dragPanel,
            dragSide: dragSide, sideMenu: sideMenu, place: place,
            /** Un glisser de panneau de la PAGE est-il en cours ? */
            // Un glisser que le MOTEUR mène (ni un panneau épinglé, ni `dragIn` : le suivre aussi ici
            // effaçait la case visée — un onglet ou une brique fille lâchés dans le vide de la page n'y
            // allaient pas, relevé du 2026-12-22).
            dropping: function () { return !!dropping && !dropping.fromDock && !dropping.led; },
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

    // ── Cinquième marche : la brique COMPOSÉE (2026-12-15 ; marche 4 de `WAMA_VOLETS §3-ter`, le
    // 2026-12-21) ──────────────────────────────────────────────────────────────────────────────────
    // Des briques en UN panneau, toutes visibles, qui se déplacent d'un bloc (2026-10-26, Fabien :
    // « empiler/imbriquer des briques pour les compacter en une seule, uniquement en affichage »).
    // Le 2026-12-21, Fabien : « la pile n'existe plus, elle est remplacée par l'imbrication » — une
    // brique COMPOSÉE est un arbre sans limite de niveaux : ses parts l'une sous l'autre (`rows`) ou
    // côte à côte (`columns`), chacune une brique ou une composition. Chaque brique garde son code et
    // son état ; seul son CADRE change. Gardée par compte (`nests` : `{tête: composition}`,
    // `surfaces._clean_nests`) ; la tête — sa première brique — donne au panneau sa place et son
    // épinglage. Une part : `{brick: id, size}` ou `{rows|columns: [part…], size}` ; `size` est son
    // POIDS, relatif à ses sœurs (sa part de la hauteur dans des `rows`, de la largeur dans des
    // `columns`). Depuis le 2026-12-23 (Fabien : « ce qu'on peut faire sur des briques UI hors
    // composition, on peut aussi le faire dans une composition »), une part peut être un groupe
    // d'ONGLETS : `{tabs: [part…], active, size}`, ses parts superposées, une seule visible — `active`,
    // la tête de l'ouverte ; un onglet n'a ni poids ni hauteur, la place est celle du groupe. À la RACINE,
    // un groupe d'onglets est un panneau (`tabs` de la disposition), jamais une composition.
    // Des `rows` peuvent être une brique MÈRE du registre (`name`, 2026-12-28 : « Mes fichiers ») : elles ont un
    // titre à elles, qui les tire et les replie, ne se fondent pas dans leur mère, et cessent d'être elle quand il
    // n'y reste qu'une brique.
    // L'ancienne pile (`stacks` : `{tête: [{id, h}]}`) se lit dans cette forme, des
    // `rows`, le même rendu. Un geste de DISPOSITION ; ce qui ne dépend d'aucun moteur — l'arbre, ses
    // poids, sa tête que l'épinglage suit — vit ici ; le moteur pose et retire les panneaux.

    function nestDir(node) { return node.rows ? 'rows' : node.tabs ? 'tabs' : 'columns'; }
    /** La composition `node`, ses parts devenues `kids` — son poids, sa hauteur, son onglet ouvert
     *  gardés. Pure. */
    function withKids(node, kids) {
        var out = {};
        Object.keys(node).forEach(function (k) { out[k] = node[k]; });
        out[nestDir(node)] = kids;
        return out;
    }
    function weightOf(part) { return part.size > 0 ? part.size : 1; }
    /** Un poids à quatre décimales, jamais nul (un zéro rendrait la disposition illisible au
     *  serveur — revérification du 2026-12-21). La règle de `surfaces._weight`. */
    function round4(v) { return Math.max(NEST_WEIGHT_MIN, Math.round(v * 10000) / 10000); }
    var NEST_WEIGHT_MIN = 0.0001;
    function withSize(part, size) {
        var out = {};
        Object.keys(part).forEach(function (k) { out[k] = part[k]; });
        out.size = size;
        return out;
    }
    /** La hauteur CHOISIE À LA MAIN d'une part (`h`, en rangées de la grille, 2026-12-23) passe de
     *  `from` à `to` : comme un panneau réglé à la main (`sized`), elle tient quel que soit son
     *  contenu. Absente, la part demande celle de sa nature (`nestAsk`). */
    function holding(from, to) {
        if (from.h > 0) to.h = from.h;
        return to;
    }
    /** Les briques d'une composition, dans l'ordre de lecture. Pure. */
    function nestIds(node) {
        if (!node) return [];
        if (node.brick !== undefined) return [node.brick];
        return [].concat.apply([], node[nestDir(node)].map(nestIds));
    }
    /** Une composition a-t-elle un TITRE à elle : le nom d'une brique mère du registre (`name`), ou celui que le
     *  compte lui a donné (`title`, 2026-12-29) ? Pure. */
    function titled(node) { return !!(node.name || node.title); }
    /** Le plus long nom d'un groupe (`surfaces.NEST_TITLE_MAX`), et ce nom en une ligne ('' : aucun). Pure. */
    var NEST_TITLE_MAX = 40;
    function cleanTitle(text) {
        return Array.from(String(text || '').split(/\s+/).filter(Boolean).join(' ')).slice(0, NEST_TITLE_MAX).join('').trim();
    }
    /** `tree` dont la composition faite des briques d'une brique mère de `home` (`{tête: composition nommée}`, ce que
     *  la page déclare), toutes et elles seules, en prend le nom — refaite à la main, c'est elle (2026-12-29). La
     *  règle de `surfaces._name_nest`. Pure. */
    function nestNamed(tree, home) {
        Object.keys(home || {}).forEach(function (head) {
            var name = home[head].name, want = nestIds(home[head]).sort().join('|');
            if (name) tree = (function walk(part) {
                if (part.brick !== undefined || part.name === name) return part;
                if (part.rows && !titled(part) && nestIds(part).sort().join('|') === want) {
                    var out = withKids(part, part.rows);
                    out.name = name;
                    return out;
                }
                return withKids(part, part[nestDir(part)].map(walk));
            })(tree);
        });
        return tree;
    }
    /** Une part ramenée à sa forme UNIQUE — la règle de `surfaces._clean_nest_node` : une
     *  composition d'une seule part EST cette part (le poids de la mère gardé), une part dans le même
     *  sens que sa mère s'y fond (ses poids répartis dans le sien), un onglet n'a ni poids ni hauteur,
     *  et l'ouvert le reste sous sa nouvelle tête. `keep(id)` écarte des briques.
     *  Rend la part, ou null si elle est vide. Pure. */
    function nestTidy(node, keep) {
        if (!node) return null;
        var size = weightOf(node);
        if (node.brick !== undefined) {
            return !keep || keep(node.brick) ? holding(node, { brick: node.brick, size: size }) : null;
        }
        var dir = nestDir(node), parts = [], active = null;
        // Une forme illisible (une disposition gardée que le serveur n'a pas pu relire, rendue
        // telle quelle) s'écarte au lieu d'arrêter la page.
        if (!Array.isArray(node[dir])) return null;
        node[dir].forEach(function (child) {
            var kept = nestTidy(child, keep);
            if (!kept) return;
            if (dir === 'tabs') {
                if (nestIds(child).indexOf(node.active) >= 0) active = kept.tabs ? kept.active : nestIds(kept)[0];
                (kept.tabs || [kept]).forEach(function (p) {
                    var tab = withSize(p, 1);
                    delete tab.h;
                    parts.push(tab);
                });
            } else if (kept[dir] && !titled(kept)) {
                var inner = kept[dir].reduce(function (s, p) { return s + p.size; }, 0) || 1;
                kept[dir].forEach(function (p) { parts.push(withSize(p, round4(kept.size * p.size / inner))); });
            } else {
                parts.push(kept);
            }
        });
        if (!parts.length) return null;
        var name = dir === 'rows' ? node.name : undefined, title = dir === 'rows' && !name ? cleanTitle(node.title) : '';
        if (parts.length === 1 && (!(name || title) || parts[0].brick !== undefined)) return holding(node, withSize(parts[0], size));
        var out = {};
        out[dir] = parts;
        out.size = size;
        if (name) out.name = name;
        if (title) out.title = title;
        if (dir === 'tabs') out.active = active || nestIds(parts[0])[0];
        return holding(node, out);
    }
    /** La composition gardée : sa forme unique, sans poids ni hauteur à la racine (celle d'un
     *  panneau est à sa place, `sized`) — une brique restée seule garde la sienne. Pure. */
    function nestRoot(node, keep) {
        var tidy = nestTidy(node, keep);
        if (tidy) delete tidy.size;
        if (tidy && tidy.brick === undefined) delete tidy.h;
        return tidy;
    }
    /** Une composition (ou ce qu'il en reste) comme NŒUD du vocabulaire : `{nest}` à deux briques
     *  au moins, la brique seule sinon, null si vide ; un groupe d'onglets est `{tabs}`. Pure. */
    function nestNode(tree) {
        if (!tree) return null;
        if (tree.tabs) {
            return { tabs: tree.tabs.map(function (tab) { return tabOf(nestNode(nestRoot(tab))); }), active: tree.active };
        }
        return tree.brick !== undefined ? { brick: tree.brick } : { nest: tree };
    }
    /** La composition dans le VOCABULAIRE (sans les poids). Pure. */
    function nestShape(node) {
        if (node.brick !== undefined) return { brick: node.brick };
        var out = {}, dir = nestDir(node);
        out[dir] = node[dir].map(nestShape);
        if (node.name) out.name = node.name;
        if (node.title) out.title = node.title;
        if (node.tabs) out.active = node.active;
        return out;
    }
    /** L'inverse : un nœud du vocabulaire (`{rows|columns}`, `{brick}`) en composition, le poids de
     *  chaque brique lu par `weight(id, dir)` (dir : le sens de sa mère) — 1 à défaut. Pure. */
    function nestFromShape(shape, weight) {
        function walk(n, dir) {
            if (n.brick !== undefined) return { brick: n.brick, size: (weight && weight(n.brick, dir)) || 1 };
            var d = nestDir(n), out = {};
            out[d] = n[d].map(function (c) { return walk(typeof c === 'string' ? { brick: c } : c, d); });
            out.size = 1;
            if (n.name) out.name = n.name;
            if (n.title) out.title = n.title;
            if (n.tabs) out.active = n.active;
            return out;
        }
        if (Array.isArray(shape)) shape = { rows: shape.map(function (id) { return { brick: id }; }) };
        return nestRoot(walk(shape, 'rows'));
    }
    /** Une ancienne PILE (`[{id, h}]`) en composition : des `rows`, ses poids gardés. Pure. */
    function nestOfPile(list) {
        return nestRoot({ rows: (list || []).map(function (e) { return { brick: e.id, size: e.h > 0 ? e.h : 1 }; }) });
    }
    /** `moving` (une part : une brique ou une composition) posée du côté `side` (`top`, `bottom`,
     *  `left`, `right`) de la brique `target` de la composition `node` — de toute la composition si
     *  `target` est null (« à l'intérieur », le centre d'un panneau entier). La part visée se partage
     *  entre elles au prorata de `weights` (`[visée, posée]`, moitié-moitié à défaut). Dans le sens de
     *  sa mère, la posée s'insère à côté ; sinon la visée devient une composition de deux parts, dans
     *  le sens du côté (Fabien, 2026-12-21 : « imbrication des deux briques dans une nouvelle
     *  parente, placée de ce côté »). Rend la composition (forme unique). Pure. */
    function nestPut(node, target, moving, side, weights) {
        var dir = side === 'left' || side === 'right' ? 'columns' : 'rows';
        var before = side === 'top' || side === 'left';
        var w = weights || [1, 1], tw = w[0] > 0 ? w[0] : 1, mw = w[1] > 0 ? w[1] : 1;
        function pair(part) {
            var out = {}, a = withSize(part, tw), b = withSize(moving, mw);
            out[dir] = before ? [b, a] : [a, b];
            out.size = weightOf(part);
            return out;
        }
        function walk(part) {
            if (part.brick !== undefined) return part.brick === target ? pair(part) : part;
            var pdir = nestDir(part), kids = [];
            part[pdir].forEach(function (child) {
                if (pdir === dir && child.brick !== undefined && child.brick === target) {
                    var s = weightOf(child), t = withSize(child, round4(s * tw / (tw + mw))),
                        m = withSize(moving, round4(s * mw / (tw + mw)));
                    if (before) kids.push(m, t); else kids.push(t, m);
                } else {
                    kids.push(walk(child));
                }
            });
            return withKids(part, kids);
        }
        var root = withSize(node, 1);
        return nestRoot(target == null ? pair(root) : walk(root));
    }
    /** `moving` posée du côté `side` d'une SOUS-COMPOSITION de `node`, désignée par son chemin
     *  (`path` : l'index de chaque part depuis la racine — celui que `fillNest` écrit dans
     *  `data-nest-path`) : la sous-composition et la posée deviennent une composition de deux
     *  parts, de ce côté, à part égale ; la sous-composition garde sa place chez sa mère (décision
     *  de Fabien du 2026-12-22 : « placer à l'intérieur d'une brique crée une nouvelle brique
     *  composée qui la contient en plus de la nouvelle »). Rend la composition, ou null si le
     *  chemin ne désigne plus rien. Pure. */
    function nestAt(node, path, moving, side) {
        var dir = side === 'left' || side === 'right' ? 'columns' : 'rows';
        var before = side === 'top' || side === 'left', found = true;
        function walk(part, depth) {
            var out = {};
            if (depth === path.length) {
                var a = withSize(part, 1), b = withSize(moving, 1);
                out[dir] = before ? [b, a] : [a, b];
                out.size = weightOf(part);
                return out;
            }
            var kids = part.brick === undefined ? part[nestDir(part)] : null;
            if (!kids || !(path[depth] >= 0 && path[depth] < kids.length)) { found = false; return part; }
            return withKids(part, kids.map(function (c, i) { return i === path[depth] ? walk(c, depth + 1) : c; }));
        }
        var tree = walk(withSize(node, 1), 0);
        return found ? nestRoot(tree) : null;
    }
    /** La part de `node` dont les briques sont exactement `ids` (dans n'importe quel ordre) :
     *  `{path}` d'une composition, `{brick}` d'une brique seule, ou null. Pure. */
    function nestFind(node, ids) {
        var path = nestPathOf(node, ids), part = path && nestPartAt(node, path);
        return !part ? null : part.brick !== undefined ? { brick: part.brick } : { path: path };
    }
    /** Le chemin, dans `node`, de la part que forment exactement les briques `ids` — une brique seule,
     *  une sous-composition —, ou null. Et la part à ce chemin. Pures. */
    function nestPathOf(node, ids) {
        if (!node || !ids || !ids.length) return null;
        var want = ids.slice().sort().join('|');
        return (function walk(part, path) {
            if (nestIds(part).sort().join('|') === want) return path;
            var kids = part.brick !== undefined ? [] : part[nestDir(part)] || [];
            for (var i = 0; i < kids.length; i++) {
                var hit = walk(kids[i], path.concat(i));
                if (hit) return hit;
            }
            return null;
        })(node, []);
    }
    function nestPartAt(node, path) {
        return path.reduce(function (part, i) {
            return part && part.brick === undefined ? part[nestDir(part)][i] : undefined;
        }, node);
    }
    /** Les SOUS-COMPOSITIONS de `node`, chacune par ses briques, la plus extérieure d'abord — jamais la
     *  racine, qui est le panneau, ni un onglet, qui se tire par son onglet. Pure. */
    function nestBlocks(node) {
        var out = [];
        (function walk(part, inner) {
            if (part.brick !== undefined) return;
            if (inner) out.push(nestIds(part));
            part[nestDir(part)].forEach(function (kid) { walk(kid, !part.tabs); });
        })(node, false);
        return out;
    }
    /** L'onglet MONTRÉ du groupe `part` (`{tabs, active}`) : l'ouvert, s'il a quelque chose à montrer
     *  (`shown(id)`), sinon le premier qui en a. Et les briques VISIBLES de `node`, dans l'ordre de
     *  lecture : celles qui se montrent, sans les onglets cachés. Pures. */
    function frontTab(part, shown) {
        function on(tab) { return nestIds(tab).some(shown); }
        var open = part.tabs.filter(function (tab) { return nestIds(tab).indexOf(part.active) >= 0; })[0] || part.tabs[0];
        return on(open) ? open : part.tabs.filter(on)[0] || open;
    }
    function visibleIds(node, shown) {
        if (node.brick !== undefined) return shown(node.brick) ? [node.brick] : [];
        var kids = node.tabs ? [frontTab(node, shown)] : node[nestDir(node)];
        return [].concat.apply([], kids.map(function (kid) { return visibleIds(kid, shown); }));
    }
    /** Ce que désigne le TITRE de la brique `id` de la composition `node` : chaque part dont elle est la
     *  première brique visible, de la plus extérieure à elle-même, chacune par ses briques. Un groupe
     *  d'onglets, un onglet et une brique mère nommée n'y sont pas : leur barre les désigne (`tabbed`, `node` est
     *  un onglet). Pure. */
    function titleLevels(node, id, shown, tabbed) {
        var path = nestPathOf(node, [id]) || [], out = [];
        for (var depth = 0; depth <= path.length; depth++) {
            var part = nestPartAt(node, path.slice(0, depth));
            if (!part.tabs && !titled(part) && !tabbed && visibleIds(part, shown)[0] === id) out.push(nestIds(part));
            tabbed = !!part.tabs;
        }
        return out;
    }
    /** `node` dont la part au chemin `path` est à l'écran : chaque groupe d'onglets qui la porte l'ouvre.
     *  Pure. */
    function nestOpen(node, path) {
        if (!path || !path.length) return node;
        var kids = node[nestDir(node)];
        var out = withKids(node, kids.map(function (kid, i) { return i === path[0] ? nestOpen(kid, path.slice(1)) : kid; }));
        if (node.tabs) out.active = nestIds(kids[path[0]])[0];
        return out;
    }
    /** `moving` SUPERPOSÉE à la part au chemin `path` : elles font un groupe d'onglets, à la place et à la
     *  hauteur de celle-ci ; déjà un groupe, ou un onglet, `moving` rejoint les siens à la place `index` (à
     *  la fin sans elle), au premier plan. Rend la composition (forme unique). Pure. */
    function nestTab(node, path, moving, index) {
        var mother = path.length ? nestPartAt(node, path.slice(0, -1)) : null;
        if (mother && mother.tabs) path = path.slice(0, -1);
        return nestRoot(nestEdit(node, path, function (part) {
            var tabs = part.tabs || [part], at = index == null ? tabs.length : Math.max(0, Math.min(index, tabs.length));
            return holding(part, { tabs: tabs.slice(0, at).concat(moving.tabs || [moving], tabs.slice(at)),
                                   size: weightOf(part), active: moving.active || nestIds(moving)[0] });
        }));
    }
    /** `node` dont la part au chemin `path` devient `change(part)`. Pure. */
    function nestEdit(node, path, change) {
        if (!path.length) return change(node);
        return withKids(node, node[nestDir(node)].map(function (kid, i) {
            return i === path[0] ? nestEdit(kid, path.slice(1), change) : kid;
        }));
    }
    /** La part au chemin `path` prend la hauteur `h`, choisie à la main, en rangées ; 0 la lui retire :
     *  elle redemande celle de son contenu. Pure. */
    function nestHeld(node, path, h) {
        return nestRoot(nestEdit(node, path, function (part) {
            var out = withSize(part, weightOf(part));
            delete out.h;
            if (h > 0) out.h = h;
            return out;
        }));
    }
    /** Deux sœurs CÔTE À CÔTE — la part au chemin `path` et la `other`-ième de sa mère — se partagent
     *  leurs deux poids : `share` (0 à 1) à la première. Les autres ne bougent pas. Pure. */
    function nestSplit(node, path, other, share) {
        var index = path[path.length - 1];
        return nestRoot(nestEdit(node, path.slice(0, -1), function (mother) {
            var dir = nestDir(mother), both = weightOf(mother[dir][index]) + weightOf(mother[dir][other]);
            return withKids(mother, mother[dir].map(function (kid, i) {
                return i === index ? withSize(kid, round4(both * share))
                    : i === other ? withSize(kid, round4(both * (1 - share))) : kid;
            }));
        }));
    }
    /** La part d'un bord qui imbrique, de chaque côté d'une brique (avant le 2026-12-22, le quart de
     *  la brique, toujours). */
    var NEST_BORDER = 0.25;
    /** px : le moins qu'un niveau reçoive de la bande d'un bord partagé. */
    var LEVEL_STRIP = 16;
    /** px : la bande d'un bord où `count` niveaux se rejoignent, dans une brique de `dim` px. Pure. */
    function borderBand(dim, count) { return Math.min(dim / 2, Math.max(NEST_BORDER * dim, LEVEL_STRIP * count)); }
    /** Sur un bord où `count` niveaux se rejoignent — le cadre, une brique mère, …, la brique
     *  sous le pointeur —, lequel reçoit le lâcher, à `d` px de ce bord dans une brique large (ou
     *  haute) de `dim` px ? La bande est le quart de la brique, au moins `LEVEL_STRIP` px par
     *  niveau, jamais plus de la moitié ; elle se PARTAGE en parts égales, la plus extérieure au
     *  bord (Fabien, 2026-12-22 : « la zone de dépôt de la fille serait déportée de la zone de
     *  dépôt de la mère, scindée en deux »). Rend l'index du niveau (0, le plus extérieur), ou -1
     *  hors de la bande. Pure. */
    function levelAt(d, dim, count) {
        var band = borderBand(dim, count);
        if (!(count > 0) || !(d >= 0) || d >= band) return -1;
        return Math.min(count - 1, Math.floor(d / (band / count)));
    }
    var AIM_ASIDE = 14;                     // px : ce qu'une cible toute proche peut être de travers
    /** La cible qu'une flèche vise, de `list` (`[{x, y, column?, edge?}]`), depuis le point `at`, du côté
     *  `side` : la plus proche de ce côté, un écart de travers comptant double ; à défaut, si loin de
     *  travers soit-elle. Haut et bas restent dans la COLONNE (`column` : un volet, le centre), qui
     *  défile pour elle-même ; gauche et droite en changent. Le BORD de la page de ce côté (`edge`) se
     *  vise avant ce qui est au-delà de lui (le volet), et quand il ne reste rien d'autre. `straight` :
     *  ce qui est à peu près droit devant, sans le haut ni le bas de la fenêtre (la page peut encore
     *  défiler). Pure. */
    function nextAim(list, at, side, straight) {
        if (!isSide(side)) list = list.filter(function (a) { return a.column === at.column; });
        function ahead(a) {
            var dx = a.x - at.x, dy = a.y - at.y;
            return side === 'left' ? -dx : side === 'right' ? dx : side === 'top' ? -dy : dy;
        }
        function nearest(wide) {
            var best = null, least = Infinity;
            list.forEach(function (a) {
                var go = ahead(a), aside = Math.abs(isSide(side) ? a.y - at.y : a.x - at.x);
                if (a.edge || go <= 1 || (!wide && aside > 2 * go + AIM_ASIDE)) return;
                if (go + 2 * aside < least) { least = go + 2 * aside; best = a; }
            });
            return best;
        }
        var border = list.filter(function (a) { return a.edge === side && ahead(a) > 1; })[0] || null;
        var best = nearest(false);
        if (straight && (best || !isSide(side))) return best && border && ahead(border) < ahead(best) ? border : best;
        best = best || nearest(true);
        return best && !(border && ahead(border) < ahead(best)) ? best : border;
    }
    /** La sœur la plus proche du rang `at`, du côté `delta` — parmi celles qui se MONTRENT (`shown(id)`, sans
     *  quoi toutes) : passer devant une brique vide ou retirée ne se verrait pas. -1 sans elle. Pure. */
    function nextSister(list, at, delta, shown) {
        for (var i = at + delta; i >= 0 && i < list.length; i += delta) {
            if (!shown || nestIds(list[i]).some(shown)) return i;
        }
        return -1;
    }
    /** Monte (`delta` -1) ou descend (+1) la brique `id` parmi ses sœurs, au-delà de la prochaine qui se
     *  montre (`shown`). Pure. */
    function nestMove(node, id, delta, shown) {
        function walk(part) {
            if (part.brick !== undefined) return part;
            var dir = nestDir(part), list = part[dir].map(walk);
            var i = list.findIndex(function (p) { return p.brick === id; });
            var j = i < 0 || !delta ? -1 : nextSister(list, i, delta, shown);
            if (j >= 0) list.splice(j, 0, list.splice(i, 1)[0]);
            return withKids(part, list);
        }
        return nestRoot(walk(withSize(node, 1)));
    }
    /** La place de la brique `id` parmi ses sœurs : `{index, count, dir}` (`dir`, le sens de sa mère
     *  — `rows`, l'une sous l'autre ; `columns`, côte à côte), ou null — un onglet se range par sa
     *  barre. `shown(id)` : ne compter que les sœurs qui se montrent. Pure. */
    function nestPlace(node, id, shown) {
        if (!node || node.brick !== undefined) return null;
        var dir = nestDir(node), list = node[dir];
        for (var i = 0; i < list.length; i++) {
            if (dir !== 'tabs' && list[i].brick === id) {
                var seen = list.filter(function (part) { return part === list[i] || !shown || nestIds(part).some(shown); });
                return { index: seen.indexOf(list[i]), count: seen.length, dir: dir };
            }
            var inner = nestPlace(list[i], id, shown);
            if (inner) return inner;
        }
        return null;
    }
    /** La part de la hauteur (`h`) et de la largeur (`w`) du panneau que prend la brique `id` — ou, une
     *  LISTE, la sous-composition que ces briques forment. Pure. */
    function nestShare(node, id) {
        var out = { h: 1, w: 1 };
        (nestPathOf(node, [].concat(id)) || []).reduce(function (part, i) {
            var dir = nestDir(part), total = part[dir].reduce(function (s, p) { return s + weightOf(p); }, 0) || 1;
            if (dir === 'tabs') return part.tabs[i];             // un onglet a toute la place du groupe
            out[dir === 'rows' ? 'h' : 'w'] *= weightOf(part[dir][i]) / total;
            return part[dir][i];
        }, node);
        return out;
    }
    /** La tête de la composition qui porte la brique `id`, ou null. Pure. */
    function groupOf(nests, id) {
        for (var key in (nests || {})) {
            if (nestIds(nests[key]).indexOf(id) >= 0) return key;
        }
        return null;
    }
    /** Les compositions gardées ramenées aux briques de la page (`known[id]`) — une ancienne pile
     *  (`legacy`, la forme `stacks`) comprise : une brique dans une seule, deux au moins, la tête est
     *  sa première brique. Un FILET : la règle est celle de `surfaces._clean_nests`, qui a validé ce
     *  que la page reçoit et REFUSE une brique dans deux panneaux ; ici elle s'ignore. `groups`
     *  (`{tête: {ids, active}}`) reçoit celles qui ne sont plus qu'un groupe d'onglets. Pure. */
    function cleanNests(nests, known, legacy, groups) {
        var seen = {}, out = {}, all = [];
        Object.keys(legacy || {}).forEach(function (head) { all.push(nestOfPile(legacy[head])); });
        Object.keys(nests || {}).forEach(function (head) { all.push(nests[head]); });
        all.forEach(function (node) {
            var mine = {};
            var tree = nestRoot(node, function (id) {
                if (!known[id] || seen[id] || mine[id]) return false;
                mine[id] = true;
                return true;
            });
            var ids = nestIds(tree);
            if (ids.length < 2) return;
            ids.forEach(function (id) { seen[id] = true; });
            var found = keptOf(tree);
            Object.assign(out, found.nests);
            if (groups) Object.assign(groups, found.tabs);
        });
        return out;
    }
    /** L'arbre d'un panneau (forme unique) à la forme GARDÉE : `{nests, tabs}`, chacun sous sa tête — un
     *  groupe d'onglets et les compositions de ses onglets, une composition, ou rien (une brique). Pure. */
    function keptOf(tree) {
        var nests = {}, tabs = {};
        (tree.tabs || [tree]).forEach(function (content) {
            if (content.brick === undefined) nests[nestIds(content)[0]] = nestRoot(content);
        });
        if (tree.tabs) {
            tabs[nestIds(tree)[0]] = { ids: tree.tabs.map(function (tab) { return nestIds(tab)[0]; }), active: tree.active };
        }
        return { nests: nests, tabs: tabs };
    }
    /** Les groupes d'ONGLETS gardés (`{tête: {ids, active}}`) ramenés aux briques de la page
     *  (`known[id]`) — un FILET, comme `cleanNests`, après `surfaces._clean_tabs` : une brique dans
     *  un seul groupe, deux onglets au moins, la tête est le premier, un onglet ouvert inconnu
     *  revient au premier. Un onglet est une brique seule ou une COMPOSITION, nommée par sa tête (`nests`, à leur forme
     *  ramenée) : une brique qui n'est pas la tête de la sienne n'est pas un onglet. `melted`
     *  (`cleanNests`, `groups`) : ses onglets sont ceux du groupe qui le portait, ou il en est un. Pure. */
    function cleanTabs(tabs, known, nests, melted) {
        var inGroup = {}, groups = {}, left = Object.assign({}, melted);
        function free(id) {
            var composed = groupOf(nests, id);
            return known[id] && !inGroup[id] && (!composed || composed === id);
        }
        Object.keys(tabs || {}).forEach(function (key) {
            var group = tabs[key] || {}, ids = [], active = group.active;
            (group.ids || []).forEach(function (tab) {
                var inner = left[tab];
                if (inner && tab === active) active = inner.active;
                delete left[tab];
                (inner ? inner.ids : [tab]).forEach(function (id) { if (free(id) && ids.indexOf(id) < 0) ids.push(id); });
            });
            if (ids.length < 2) return;
            ids.forEach(function (id) { inGroup[id] = true; });
            groups[ids[0]] = { ids: ids, active: ids.indexOf(active) >= 0 ? active : ids[0] };
        });
        return Object.assign(groups, left);
    }
    /** La tête du groupe dont `id` nomme un onglet, ou null. Pure. */
    function tabGroupOf(tabs, id) {
        for (var key in (tabs || {})) {
            if ((tabs[key].ids || []).indexOf(id) >= 0) return key;
        }
        return null;
    }
    /** Le CONTENU qui porte la brique `id` : la tête de sa composition, ou elle-même — ce qu'un
     *  onglet nomme. Et son PANNEAU, en deux temps (2026-12-22, décision de Fabien : « une brique
     *  d'onglet doit pouvoir comporter des sous-briques ») : la brique, sa composition, son groupe
     *  d'onglets. `layout` : `{nests, tabs}`. Pures. */
    function contentOf(layout, id) { return groupOf(layout.nests, id) || id; }
    function panelOf(layout, id) {
        var head = contentOf(layout, id);
        return tabGroupOf(layout.tabs, head) || head;
    }
    /** Le groupe `ids` où `moving` (un ou plusieurs onglets) entre à la place `index` — les briques
     *  déjà du groupe en sortent d'abord, l'index se lit dans le groupe d'AVANT (le trait que
     *  l'utilisateur a vu). Rend la liste d'après. Pure. */
    function insertTabs(ids, moving, index) {
        var at = Math.max(0, Math.min(index == null ? ids.length : index, ids.length));
        var before = ids.slice(0, at).filter(function (id) { return moving.indexOf(id) < 0; }).length;
        var rest = ids.filter(function (id) { return moving.indexOf(id) < 0; });
        return rest.slice(0, before).concat(moving, rest.slice(before));
    }

    /** Les sections d'une composition posées dans `content` : chaque part à son poids, une
     *  composition intérieure dans un conteneur de son sens (`wama-brick-nest is-rows|is-columns`),
     *  sans limite de niveaux (`sectionOf(id)` : la section — titre et corps — d'une brique). Un groupe
     *  d'onglets (`is-tabs`) est sa barre, que le moteur branche par `wire(barre)`, puis ses contenus. Une
     *  ancienne pile (`[{id, h}]`) se pose en `rows`. */
    function fillNest(content, node, sectionOf, wire, path) {
        if (Array.isArray(node)) node = nestOfPile(node);
        var dir = nestDir(node);
        path = path || [];
        content.classList.add('wama-brick-nest', 'is-' + dir);
        // Son chemin dans la composition : un lâcher sur son bord l'y désigne (`nestAt`).
        content.dataset.nestPath = path.join('.');
        if (dir === 'tabs') {
            var bar = tabBar(node.tabs.map(nestIds));
            // La barre d'un groupe d'une composition le tire, lui, pas le panneau (comme un titre de fille).
            bar.classList.add('is-member');
            bar.dataset.nestIds = JSON.stringify(nestIds(node));
            content.appendChild(bar);
            if (wire) wire(bar);
        }
        if (titled(node)) {
            var title = nestTitle(node, path.length > 0);
            content.appendChild(title);
            if (wire) wire(title);
        }
        node[dir].forEach(function (part, i) {
            var el;
            if (part.brick !== undefined) {
                el = sectionOf(part.brick);
            } else {
                el = document.createElement('div');
                fillNest(el, part, sectionOf, wire, path.concat(i));
            }
            if (dir === 'tabs') el.dataset.nestTab = nestIds(part)[0];
            // Son poids dans le sens de sa mère, par une variable que la feuille lit : un style posé
            // en ligne passerait devant la règle d'une brique réduite en bande, qui doit rendre sa
            // place aux autres (revérification du 2026-12-21 ; `wama-surface.css`).
            el.style.setProperty('--wama-nest-weight', String(weightOf(part)));
            // La FRONTIÈRE avec la sœur d'avant (décision de Fabien du 2026-12-23) : elle se tire comme le
            // bord d'un panneau. Le DERNIER enfant de la part : ses parts à elle gardent leurs rangs.
            if (i && dir !== 'tabs') {
                var grip = document.createElement('div');
                grip.className = 'wama-nest-grip';
                grip.dataset.nestPart = path.concat(i).join('.');
                grip.title = dir === 'rows' ? 'Tirer pour régler la hauteur ; double-clic : celle du contenu'
                                            : 'Tirer pour partager la largeur';
                el.appendChild(grip);
            }
            content.appendChild(el);
        });
    }

    /** Le TITRE d'une brique mère (`node.name`, 2026-12-28), ou d'un groupe que le compte a nommé (`node.title`,
     *  2026-12-29) : la poignée qui la tire d'un bloc — `inner`, elle est
     *  une part ; sinon elle est le panneau. Le moteur y pose son nom (`wire`). */
    function nestTitle(node, inner) {
        var bar = document.createElement('div');
        bar.className = 'wama-brick-head wama-nest-title has-tools' + (inner ? ' is-member' : '');
        bar.dataset.nestName = node.name || '';
        bar.dataset.nestTitle = node.title || '';
        bar.dataset.nestIds = JSON.stringify(nestIds(node));
        return bar;
    }
    /** La barre qui ouvre la composition posée dans `el` : ses onglets, ou le titre d'une brique mère ; null. */
    function nestBar(el) { return el.querySelector(':scope > .wama-brick-tabbar, :scope > .wama-nest-title'); }
    /** La BARRE d'un groupe d'onglets, la même pour un panneau et dans une composition : un bouton par
     *  onglet, qui dit sa tête (`data-tab`) et toutes ses briques (`data-tab-ids`). `tabs` : la liste des
     *  briques de chacun. */
    function tabBar(tabs) {
        var bar = document.createElement('div');
        bar.className = 'wama-brick-head wama-brick-tabbar has-tools';
        bar.setAttribute('role', 'tablist');
        tabs.forEach(function (ids) {
            var tab = document.createElement('button');
            tab.type = 'button';
            tab.className = 'wama-brick-tab';
            tab.dataset.tab = ids[0];
            tab.dataset.tabIds = JSON.stringify(ids);
            tab.setAttribute('role', 'tab');
            bar.appendChild(tab);
        });
        return bar;
    }
    /** La barre et les contenus d'un groupe d'onglets (`el`, leur conteneur) d'après l'onglet montré :
     *  `group`, le groupe en arbre (`{tabs, active}`) ; `shown(id)`, la brique se montre-t-elle ;
     *  `label(ids)`, le nom d'un onglet. */
    function paintTabs(el, group, shown, label) {
        var front = nestIds(frontTab(group, shown))[0], some = false;
        var bar = el.querySelector(':scope > .wama-brick-tabbar');
        Array.prototype.forEach.call(bar.children, function (tab, i) {
            var ids = nestIds(group.tabs[i]), on = ids[0] === front;
            tab.textContent = label(ids);
            tab.hidden = !ids.some(shown);
            some = some || !tab.hidden;
            tab.classList.toggle('is-active', on);
            tab.setAttribute('aria-selected', on ? 'true' : 'false');
        });
        bar.style.display = some ? '' : 'none';
        el.querySelectorAll(':scope > [data-tab-content], :scope > [data-nest-tab]').forEach(function (body) {
            body.classList.toggle('is-tab-hidden', (body.dataset.tabContent || body.dataset.nestTab) !== front);
        });
    }

    // ── Le TITRE d'une brique, le même posé par un moteur ou dans une composition sans moteur (`composed`).
    /** Un bouton de titre. */
    function headButton(icon, title, fn) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn btn-xs';
        b.title = title;
        b.setAttribute('aria-label', title);
        b.innerHTML = '<i class="fas ' + icon + '"></i>';
        b.addEventListener('click', function (e) { e.stopPropagation(); fn(b); });
        return b;
    }
    /** La SECTION d'une brique : `{section, head, body}` — son titre et son corps. */
    function brickSection(name) {
        var out = { section: document.createElement('div'), head: document.createElement('div'),
                    body: document.createElement('div') };
        var title = document.createElement('span');
        out.section.className = 'wama-brick-section';
        out.head.className = 'wama-brick-head';
        out.body.className = 'wama-brick-body';
        title.className = 'wama-brick-title';
        title.textContent = name;
        out.head.appendChild(title);
        out.section.appendChild(out.head);
        out.section.appendChild(out.body);
        return out;
    }
    /** Le TRIANGLE qui replie une brique, juste après son nom — « Monter » et « Descendre » ont les
     *  chevrons. Pas devant lui : on y saisit la brique pour la glisser (`centre_layout`, 2026-12-23). */
    function foldButton(head, fn) {
        var btn = headButton('fa-caret-down', '', fn);
        btn.classList.add('wama-brick-fold');
        head.insertBefore(btn, head.firstChild.nextSibling);
        return btn;
    }
    /** … et ce qu'il dit : `on`, la brique `name` est repliée. */
    function paintFold(btn, name, on) {
        btn.title = on ? 'Déplier' : 'Replier au titre';
        btn.setAttribute('aria-label', btn.title + ' « ' + name + ' »');
        btn.setAttribute('aria-expanded', on ? 'false' : 'true');
        btn.firstElementChild.className = 'fas ' + (on ? 'fa-caret-right' : 'fa-caret-down');
    }

    /** Les onglets ouverts d'une composition : la tête de celui de chaque groupe, du plus extérieur au plus
     *  intérieur. Pure. */
    function openTabs(node) {
        if (!node || node.brick !== undefined) return [];
        return [].concat.apply(node.tabs ? [node.active] : [], node[nestDir(node)].map(openTabs));
    }
    /** `node` dont les onglets `ids` (de `openTabs`) sont ouverts : les groupes intérieurs d'abord, l'extérieur
     *  a le dernier mot — ouvrir une brique ouvre tout ce qui la porte. Une brique partie s'oublie. Pure. */
    function reopenTabs(node, ids) {
        return (ids || []).slice().reverse().reduce(function (tree, id) {
            var path = tree && nestPathOf(tree, [id]);
            return path ? nestOpen(tree, path) : tree;
        }, node);
    }

    /** Une composition DÉCLARÉE, rendue sans moteur de grille (2026-12-23, `WAMA_VOLETS §3-ter`, préalable de la
     *  card universelle) : une brique faite de briques dont la page ne range pas les parts — une card dans une
     *  file, le contenu d'une fenêtre. Le même arbre (`nests`), les mêmes titres, les mêmes onglets, le même
     *  repli ; seule la hauteur diffère : celle du contenu, que rien ne borne — c'est la page qui défile. Côte
     *  à côte, des parts trop étroites passent à la ligne, d'après la largeur de la brique.
     *    spec.tree        l'arbre déclaré (`UIBrick.composition`) ; une feuille peut dire `collapsed` ;
     *    spec.parts       `{id: {title, el | mount(body)}}` — `el`, un élément de la page, posé tout de suite ;
     *                     `mount`, appelé la première fois que la part se montre (une file a mille cards) ;
     *                     une part absente ne se pose pas ;
     *    spec.state       ce que l'utilisateur avait choisi (`state()`) ;
     *    spec.onState     appelé à chaque choix, avec ce qu'il y a à garder.
     *  Rend `{el, collapse(ids), expand(ids), showTab(id), setShown(id, on), state(), reset(), bricks()}` ;
     *  `state()` ne dit que ce qui s'écarte de la déclaration : `{collapsed: {id: bool}, active: [id]}`. */
    function composed(host, spec) {
        var parts = spec.parts || {}, recs = {}, hidden = {}, declared = {};
        (function read(node) {
            if (!node) return;
            if (node.brick !== undefined) declared[node.brick] = { collapsed: node.collapsed };
            else node[nestDir(node)].forEach(read);
        })(spec.tree);
        var home = nestRoot(spec.tree, function (id) { return !!parts[id]; });
        var said = spec.state || {}, tree = reopenTabs(home, said.active);
        var layout = { collapsed: Object.assign({}, said.collapsed) };
        var fold = folds(layout, function (id) { return parts[id] && declared[id]; });
        var root = document.createElement('div'), content = document.createElement('div');
        root.className = 'wama-brick-composition';
        root.appendChild(content);
        function shown(id) { return !hidden[id]; }
        function nameOf(id) { return parts[id].title || id; }
        function sectionOf(id) {
            var rec = recs[id] = brickSection(nameOf(id));
            rec.section.dataset.part = id;
            // Sa barre porte un outil : elle se montre aussi dans une page figée ; et elle n'est pas la
            // poignée du panneau qui la contient.
            rec.head.classList.add('has-tools', 'is-member');
            rec.btn = foldButton(rec.head, function () { refold([id], !fold.has(id)); });
            if (parts[id].el) rec.body.appendChild(parts[id].el);
            rec.waits = !parts[id].el && !!parts[id].mount;
            return rec.section;
        }
        function paint() {
            if (!tree) return;
            Object.keys(recs).forEach(function (id) {
                var on = fold.has(id), rec = recs[id];
                rec.section.hidden = !shown(id);
                rec.section.classList.toggle('is-collapsed', on);
                rec.section.classList.toggle('is-reduced', on);
                paintFold(rec.btn, nameOf(id), on);
            });
            var closed = collapsedOf(tree, Object.keys(recs).filter(fold.has));
            root.querySelectorAll('.wama-brick-nest').forEach(function (n) {
                if (n.closest('.wama-brick-composition') !== root) return;       // une brique composée d'une part
                var node = nestPartAt(tree, n.dataset.nestPath ? n.dataset.nestPath.split('.').map(Number) : []);
                n.hidden = !nestIds(node).some(shown);
                n.classList.toggle('is-reduced', closed.indexOf(n.dataset.nestPath) >= 0);
                if (node.tabs) paintTabs(n, node, shown, function (ids) { return ids.filter(shown).map(nameOf).join(' + '); });
            });
            visibleIds(tree, shown).forEach(function (id) {
                if (!recs[id].waits || fold.has(id)) return;
                recs[id].waits = false;
                parts[id].mount(recs[id].body);
            });
        }
        function state() {
            var active = openTabs(tree);
            return { collapsed: Object.assign({}, layout.collapsed),
                     active: JSON.stringify(active) === JSON.stringify(openTabs(home)) ? [] : active };
        }
        function chosen() {
            paint();
            if (spec.onState) spec.onState(state());
            return true;
        }
        function refold(ids, on) { return fold.set([].concat(ids), on) && chosen(); }
        function showTab(id) {
            var next = reopenTabs(tree, [id]);
            if (JSON.stringify(next) === JSON.stringify(tree)) return false;
            tree = next;
            return chosen();
        }
        if (tree && tree.brick !== undefined) content.appendChild(sectionOf(tree.brick));
        else if (tree) {
            fillNest(content, tree, sectionOf, function (bar) {
                bar.addEventListener('click', function (ev) {
                    var tab = ev.target.closest('.wama-brick-tab');
                    if (tab) showTab(tab.dataset.tab);
                });
            });
        }
        host.appendChild(root);
        paint();
        return {
            el: root,
            collapse: function (ids) { return refold(ids, true); },
            expand: function (ids) { return refold(ids, false); },
            showTab: showTab,
            /** Une part sans contenu se retire (une card sans sortie) ; ce n'est pas un choix à garder. */
            setShown: function (id, on) { hidden[id] = !on; paint(); },
            state: state,
            reset: function () { fold.clear(); tree = home; return chosen(); },
            bricks: function () {
                return tree ? nestIds(tree).map(function (id) {
                    return { id: id, title: nameOf(id), collapsed: fold.has(id), shown: shown(id) };
                }) : [];
            },
        };
    }
    /** Les éléments `selector` de `el`, sans ceux d'une composition rendue DANS une brique (`composed`) : la
     *  page range ses briques, pas ce que l'une contient. */
    function ownAll(el, selector) {
        return Array.prototype.filter.call(el.querySelectorAll(selector), function (n) {
            var inner = n.closest('.wama-brick-composition');
            return !inner || inner.contains(el);
        });
    }

    /** Les parts d'une composition posée par `fillNest` prennent la HAUTEUR que la règle leur donne
     *  (`shares`, de `sharesOf`) : dans des `rows`, la variable de leur poids la dit en pixels. Dans la
     *  largeur, c'est leur poids. */
    function shareNest(content, node, shares, path) {
        var dir = nestDir(node);
        path = path || [];
        node[dir].forEach(function (part, i) {
            // (Un groupe d'onglets commence par sa barre, une brique mère par son titre.)
            var el = content.children[node.tabs || titled(node) ? i + 1 : i], at = path.concat(i);
            if (!el) return;
            el.style.setProperty('--wama-nest-weight', dir === 'rows' ? (shares[at.join('.')] || 0).toFixed(2)
                                                                      : String(weightOf(part)));
            if (part.brick === undefined) shareNest(el, part, shares, at);
        });
    }

    /** POSER un panneau, commun aux compositions et aux onglets. `host` — ce que tout moteur fournit
     *  aux deux :
     *    layout                  la disposition (`nests`, `tabs`, `docked`, `frozen`) ;
     *    placeOf(key)            la place d'un panneau (`{x, y, w, h, grid}`), où qu'il soit ;
     *    take(key)               le panneau retiré de sa zone : `{at: {x, y, w, h, sized?}, grid}` —
     *                            `sized`, une hauteur réglée à la main, qu'une pose rend à `at` ;
     *    solo(id, at, grid)      une brique posée seule à `at` ;
     *    nest(tree, at, grid)    une composition posée en un panneau à `at` ;
     *    tabs(group, at, grid)   un groupe d'onglets (`{ids, active}`, chacun une brique seule ou la
     *                            tête d'une composition de `layout.nests`) posé à `at` ;
     *    quietly(fn)             `fn` sans que le moteur le garde comme un geste ;
     *    wide()                  la page tient sur plusieurs colonnes ? Sur une seule (téléphone), rien
     *                            ne se range : ce n'est qu'un empilement — facultatif ;
     *    front(key)              l'onglet MONTRÉ du groupe `key` (l'ouvert, sauf s'il n'a rien à
     *                            montrer) — facultatif : l'ouvert. */
    function placing(host) {
        var layout = host.layout;
        layout.nests = layout.nests || {};
        layout.tabs = layout.tabs || {};
        /** Le contenu de tête `head` : sa composition, ou la brique seule, qui est sa propre part. */
        function treeOf(head) { return layout.nests[head] || { brick: head }; }
        /** Les contenus du panneau `key` : ses onglets, dans l'ordre, ou lui seul. */
        function idsOf(key) { return layout.tabs[key] ? layout.tabs[key].ids.slice() : [key]; }
        /** Le panneau `key` ENTIER, en un arbre : un groupe d'onglets en est la racine comme il en serait
         *  une part (2026-12-23) — chaque geste s'y écrit une fois, à tout niveau. */
        function whole(key) {
            var group = layout.tabs[key];
            return group ? { tabs: group.ids.map(treeOf), active: group.active } : treeOf(key);
        }
        /** Oublie ce que portait le panneau `key`, déjà retiré de sa zone. */
        function clear(key) {
            idsOf(key).forEach(function (id) { delete layout.nests[id]; });
            delete layout.tabs[key];
        }
        /** Garde l'arbre `tree` (forme unique) d'un panneau, sous sa tête. */
        function store(tree) {
            var kept = keptOf(tree);
            Object.assign(layout.nests, kept.nests);
            Object.assign(layout.tabs, kept.tabs);
        }
        /** Pose à `at` le panneau de l'arbre `tree` : un groupe d'onglets, une brique seule, une
         *  composition. */
        function put(tree, at, grid) {
            tree = nestNamed(nestRoot(tree), layout.home);
            var head = nestIds(tree)[0];
            store(tree);
            if (tree.tabs) host.tabs(layout.tabs[head], at, grid);
            else if (tree.brick !== undefined) host.solo(head, at, grid);
            else host.nest(layout.nests[head], at, grid);
        }
        /** Le panneau `key` (déjà retiré de sa zone) est devenu `tree` et se repose à `at` : son épinglage
         *  suit la tête neuve ; `front`, la brique que ses onglets montrent. */
        function settle(key, tree, at, grid, front) {
            tree = nestRoot(tree);
            if (front) tree = nestOpen(tree, nestPathOf(tree, [front]));
            clear(key);
            layout.docked = Docks.renamed(layout.docked, key, nestIds(tree)[0]);
            put(tree, at, grid);
        }
        /** SORT de son panneau la part que forment les briques `ids` — une fille, une sous-composition, un
         *  onglet : elle garde la hauteur qu'elle y montre, juste sous le panneau ; ce qui reste garde sa
         *  place (toute sa hauteur si elle était à côté, ou superposée). Une hauteur réglée à la main — la
         *  sienne, celle du panneau — le reste. */
        function extract(ids) {
            var key = panelOf(layout, ids[0]), tree = whole(key), path = nestPathOf(tree, ids);
            var part = nestPartAt(tree, path), own = nestRoot(part);
            var rest = nestRoot(tree, function (b) { return ids.indexOf(b) < 0; });
            // Un onglet du panneau : il en a toute la hauteur, et le panneau garde la sienne.
            var tab = !!tree.tabs && path.length === 1, inner = tree.tabs ? 2 : 1;
            var alone = !tab && host.rowsOf ? host.rowsOf(ids) : 0, spent = !tab && host.spanOf ? host.spanOf(ids).h : 0;
            var share = nestShare(tree, ids), t = host.take(key), mine = Math.max(1, Math.round(t.at.h * share.h));
            var goneH = part.h || alone || mine;
            // Ce qui reste perd ce qu'elle OCCUPAIT, pas ce qu'elle demande : réduite à son titre dans
            // un panneau épinglé, elle emportait la hauteur des autres.
            // Et rien, si des sœurs à côté d'elle, ou d'une de ses mères, tiennent cette hauteur.
            var frees = path.length === inner && !!nestPartAt(tree, path.slice(0, -1)).rows;
            var restH = frees ? Math.max(1, t.at.h - (spent || mine)) : t.at.h;
            var kept = rest.brick !== undefined ? rest.h : 0;
            settle(key, rest, { x: t.at.x, y: t.at.y, w: t.at.w, h: kept || restH, sized: !!(t.at.sized || kept) }, t.grid);
            put(own, { x: t.at.x, y: t.at.y + (kept || restH), w: t.at.w, h: goneH, sized: !!(t.at.sized || part.h) }, t.grid);
        }
        /** La disposition se range-t-elle : à ce geste, et sur plusieurs colonnes ? */
        function open(gesture) { return may(layout, gesture || 'nest') && !(host.wide && !host.wide()); }
        return { treeOf: treeOf, idsOf: idsOf, whole: whole, clear: clear, store: store, put: put, settle: settle,
                 extract: extract, open: open };
    }

    /** Les BRIQUES COMPOSÉES d'une page, pour tout moteur. `host` — ce que le moteur fournit, en plus
     *  de quoi poser un panneau (`placing`) :
     *    maxRows                 la plus grande hauteur d'un panneau ;
     *    room(place, side, skip) les colonnes LIBRES du côté `side` (`left`, `right`) de `place`, sur
     *                            toute sa hauteur, sans compter le panneau `skip` (0 hors d'une
     *                            grille) — facultatif ;
     *    widthIn(w, from, to)    la largeur `w` d'un panneau de la zone `from`, dite dans la zone `to`
     *                            (une colonne de volet n'est pas une colonne de grille) — facultatif ;
     *    rowsOf(ids)             la hauteur, en rangées, que la part de ces briques aurait SEULE : celle
     *                            qu'elle montre, ou ce qu'elle demande, réduite à son titre —
     *                            facultatif : sa part par les poids ;
     *    spanOf(ids)             la place qu'elle OCCUPE, `{w, h}` en colonnes et en rangées (0, elle ne
     *                            se montre pas) — sans lui, une part ne se retaille pas ;
     *    grows(head)             le panneau de cette composition suit-il ses briques ? — facultatif ;
     *    folds                   les briques repliées à leur titre (`WamaLayout.folds`) — facultatif ;
     *    reshared(head)          la part de chacune a changé, rien d'autre ;
     *    renested()              les compositions ont changé : garder, outils, bords.
     *  Une composition est un panneau, ou un ONGLET d'un groupe (2026-12-22) : chaque geste vaut
     *  pareil dans les deux, sur l'arbre du panneau entier (`placing.whole`).
     *  Rend `{groupOf, treeOf, whole, can, nest, join, move, detach, name, resize, compose, dissolveAll}`. */
    function nests(host) {
        var layout = host.layout, panels = placing(host), treeOf = panels.treeOf;
        function nestHead(id) { return groupOf(layout.nests, id); }
        /** Ce que `target` désigne dans `all`, l'arbre du panneau `own` : `{content, path}` — le chemin du
         *  contenu (un onglet, ou le panneau), puis celui de la part visée dans ce contenu (`[]`, lui tout
         *  entier). `target` : une brique ; une brique mère (`{path, ids}`, retrouvée par ses briques, l'une
         *  d'elles a pu sortir avant le lâcher) — un groupe d'onglets entier compris ; rien, l'onglet
         *  montré. */
        function spotOf(all, own, target) {
            var ids = typeof target === 'string' ? [target] : (target && target.ids) || [];
            var hit = ids.length ? nestPathOf(all, ids) : null;
            if (hit && (!hit.length || !all.tabs)) return { content: [], path: hit };
            if (hit) return { content: hit.slice(0, 1), path: hit.slice(1) };
            var here = ids.filter(function (id) { return panelOf(layout, id) === own; })[0];
            var head = here ? contentOf(layout, here) : !all.tabs ? own : host.front ? host.front(own) : all.active;
            return { content: all.tabs ? [panels.idsOf(own).indexOf(head)] : [], path: (target && target.path) || [] };
        }
        /** Le panneau `other` peut-il entrer dans `own` ? Une brique seule, une composition ou un groupe
         *  d'onglets (2026-12-23), dans tout autre panneau. */
        function can(own, other) {
            return !!own && !!other && panelOf(layout, own) !== other;
        }
        function restack(fn) {
            if (!panels.open()) return;
            host.quietly(fn);
            host.renested();
        }
        /** Les colonnes libres du côté `side` du panneau `own` (à la place `at` quand on la donne), où
         *  `other` viendrait : lues AVANT de retirer l'un ou l'autre — un moteur qui tasse ses panneaux
         *  ferait monter le voisin du dessous dans la place qu'on mesure (revérification du 2026-12-22).
         *  0 en haut, en bas, ou pour un panneau épinglé, qui garde la largeur de sa ligne. */
        function roomBeside(own, other, side, at) {
            if (!host.room || !isSide(side) || Docks.edgeOf(layout.docked, own)) return 0;
            var p = host.placeOf(own), q = host.placeOf(other);
            if (!p || !q) return 0;
            var where = at && at.grid === p.grid ? at : p;
            return host.room({ x: where.x, y: where.y, w: p.w, h: Math.max(p.h, q.h), grid: p.grid }, side, other);
        }
        /** IMBRIQUER le panneau `other` (seul, composé ou en onglets) dans le panneau `own`, du côté
         *  `side` de sa brique `target` — de tout le contenu si `target` est null ou EST ce contenu (une
         *  brique seule), sous lui si `side` manque (le centre : « déposer à l'intérieur d'une brique UI hors des bords place la brique
         *  à l'intérieur de celle sur laquelle on dépose », Fabien, 2026-12-21). À la place `at` de
         *  `own` quand on la donne (celle qu'il avait quand un glisser l'a visé, avant que le moteur ne
         *  l'écarte). Posés l'un sous l'autre à la racine, chacun garde sa hauteur (le panneau prend
         *  leur somme) ; ailleurs la part visée se partage. Dans un groupe
         *  d'ONGLETS, c'est l'onglet de la brique visée (l'ouvert, sans visée) qui la reçoit, et il
         *  passe au premier plan : ce qu'on pose se voit. */
        function nest(own, other, target, side, at) {
            if (!can(own, other)) return;
            own = panelOf(layout, own);
            restack(function () {
                side = side || 'bottom';
                var all = panels.whole(own), spot = spotOf(all, own, target);
                var a = nestPartAt(all, spot.content), b = panels.whole(other), front = visibleIds(b, function () { return true; })[0];
                var free = roomBeside(own, other, side, at);
                var ta = host.take(own), tb = host.take(other);
                // Une hauteur réglée À LA MAIN tient dans la composition comme dehors (2026-12-23) :
                // celle d'une brique seule devient la sienne parmi ses sœurs (`h`) ; celle d'un panneau
                // déjà composé, ou d'un groupe d'onglets, reste au panneau.
                var held = !!ta.at.sized && (a.brick === undefined || !!layout.tabs[own]);
                if (ta.at.sized && !held) a = { brick: a.brick, h: ta.at.h };
                if (tb.at.sized) { b = withSize(b, 1); b.h = tb.at.h; }
                panels.clear(other);
                layout.docked = Docks.without(layout.docked, other);
                // La visée EST le panneau, ou n'y est plus : tout le panneau, chacun gardant sa hauteur — la
                // même règle que le centre d'un panneau épinglé et que le menu (revérification du
                // 2026-12-21) ; une visée absente ne perd jamais le panneau posé, déjà retiré du moteur.
                // Sinon la part visée — une brique, une brique mère — et la posée en une composition de ce
                // côté (`nestAt`), que la mère du même sens absorbe.
                var placed = spot.path.length ? nestAt(a, spot.path, b, side) : null;
                var rows = side === 'top' || side === 'bottom', whole = !placed;
                var where = at && at.grid === ta.grid ? at : ta.at;
                var x = where.x, w = ta.at.w, weights = whole && rows ? [ta.at.h, tb.at.h] : null;
                // CÔTE À CÔTE, chacune garde sa largeur s'il y a la place à côté — comme l'une sous
                // l'autre chacune garde sa hauteur ; sinon elles partagent la largeur de la visée
                // (décision de Fabien du 2026-12-22 : « une limite de largeur, mais seulement s'il
                // n'y a plus de place à côté, sinon la brique pourrait simplement s'élargir »).
                // (Un panneau épinglé garde la largeur de sa ligne : la place libre est celle de la page.)
                if (whole && !rows) {
                    var wide = host.widthIn ? host.widthIn(tb.at.w, tb.grid, ta.grid) : tb.at.w;
                    var gain = Math.min(wide, free);
                    if (gain > 0) {
                        weights = [ta.at.w, wide];
                        w = ta.at.w + gain;
                        if (side === 'left') x -= gain;
                    }
                }
                var tree = placed || nestPut(a, null, b, side, weights);
                var h = whole && rows ? Math.min(ta.at.h + tb.at.h, host.maxRows) : Math.max(ta.at.h, rows ? 1 : tb.at.h);
                panels.settle(own, nestEdit(all, spot.content, function () { return tree; }),
                              { x: x, y: where.y, w: w, h: Math.min(h, host.maxRows), sized: held }, ta.grid, front);
            });
        }
        /** Le panneau `other` sous tout le panneau `own` (le menu « Imbriquer dans… »). */
        function join(own, other, at) { nest(own, other, null, 'bottom', at); }
        /** Monte ou descend une brique parmi ses sœurs ; la tête peut changer, son épinglage la suit. */
        function move(id, delta) {
            restack(function () {
                var key = panelOf(layout, id), tree = nestMove(panels.whole(key), id, delta, host.isShown), t = host.take(key);
                panels.settle(key, tree, t.at, t.grid);
            });
        }
        /** Sort une part de sa composition — la brique `id`, ou, une LISTE, la SOUS-COMPOSITION que ces
         *  briques forment, d'un bloc (décision de Fabien du 2026-12-23) : `placing.extract`. */
        function detach(id) {
            var ids = [].concat(id), was = nestHead(ids[0]), path = was && nestPathOf(treeOf(was), ids);
            if (!path || !path.length) return;               // pas une part : rien à sortir
            restack(function () { panels.extract(ids); });
        }
        /** RETAILLER une part — la brique `id`, ou la sous-composition des briques d'une LISTE — dans sa
         *  composition (décision de Fabien du 2026-12-23 : « ce qu'on peut faire sur des briques UI hors
         *  composition, on peut aussi le faire dans une composition »). L'une sous l'autre, `h` rangées
         *  réglées à la main, comme un panneau : les autres gardent la leur et le panneau suit, ou, s'il a
         *  sa propre hauteur, se partagent le reste, au moins leur titre ; `h: 'content'` lui rend celle de son
         *  contenu. Côte à côte, `w` colonnes par son bord `edge` (`e`, `w` ; par défaut celui qu'elle
         *  partage avec la suivante) : la sœur qui le touche suit, une composition n'a pas de vide. Un
         *  onglet n'a pas de taille à lui : c'est son groupe qui se retaille. Faux si rien ne change. */
        function resize(id, how) {
            var ids = [].concat(id), head = nestHead(ids[0]), tree = head && treeOf(head);
            var path = tree && nestPathOf(tree, ids);
            if (!panels.open('resizePart') || !path || !path.length || !host.spanOf) return false;
            while (nestPartAt(tree, path.slice(0, -1)).tabs) path = path.slice(0, -1);
            var mother = nestPartAt(tree, path.slice(0, -1)), kids = mother[nestDir(mother)];
            var index = path[path.length - 1], next = null, held = kids[index].h || 0;
            var span = function (kid) { return host.spanOf(nestIds(kid)); };
            var beside = function (step) {
                for (var i = index + step; i >= 0 && i < kids.length; i += step) if (span(kids[i]).w > 0) return i;
                return -1;
            };
            if (how.h === 'content') {
                if (held) next = nestHeld(tree, path, 0);
            } else if (mother.rows && how.h > 0) {
                var least = Math.ceil(LEGACY_ROW_HEIGHT / ROW_HEIGHT), most = host.maxRows;
                if (host.grows && !host.grows(head)) {
                    var others = kids.filter(function (kid, i) { return i !== index && span(kid).h > 0; });
                    most = Math.min(most, others.reduce(function (sum, kid) { return sum + span(kid).h - least; },
                                                        span(kids[index]).h));
                }
                var h = Math.max(least, Math.min(most, Math.round(how.h)));
                // Repliée à son titre, on l'agrandit, elle se rouvre — comme celle que sa taille réduit.
                var closed = !!host.folds && nestIds(kids[index]).every(host.folds.has);
                if (closed && h * ROW_HEIGHT < MIN_SIZE) return false;
                if (closed) host.folds.set(nestIds(kids[index]), false);
                if (h !== held || closed) next = nestHeld(tree, path, h);
            } else if (mother.columns && how.w > 0) {
                var other = how.edge === 'w' ? beside(-1) : how.edge === 'e' ? beside(1)
                    : beside(1) >= 0 ? beside(1) : beside(-1);
                var a = span(kids[index]).w, both = other < 0 ? 0 : a + span(kids[other]).w;
                if (a > 0 && both > 0) {
                    var narrowest = Math.min(1, both / 2);
                    next = nestSplit(tree, path, other, Math.max(narrowest, Math.min(both - narrowest, how.w)) / both);
                }
            }
            if (!next) return false;
            layout.nests[head] = next;
            host.reshared(head);
            return true;
        }
        /** NOMMER un groupe (2026-12-29, Fabien : une imbrication faite à la main « n'a pas créé de brique mère portant
         *  un onglet de nom ») : la composition que forment les briques `ids` — une brique seule : la plus proche qui la
         *  porte — reçoit le titre `text`, au-dessus d'elle ; vide, elle le perd. Des briques CÔTE À CÔTE le portent
         *  au-dessus d'elles toutes. Faux pour des onglets, qui se nomment par leur contenu, pour une brique mère du
         *  registre, qui a son nom, et si rien ne change. */
        function name(ids, text) {
            var key = panelOf(layout, ids[0]), all = panels.whole(key), path = nestPathOf(all, ids);
            if (!panels.open('rename') || !path) return false;
            var part = nestPartAt(all, path), up = function () { path = path.slice(0, -1); part = nestPartAt(all, path); };
            if (part.brick !== undefined) {
                if (!path.length) return false;
                up();
                if (part.columns && path.length && nestPartAt(all, path.slice(0, -1)).title
                    && nestPartAt(all, path.slice(0, -1)).rows.length === 1) up();
            }
            text = cleanTitle(text);
            if (part.tabs || part.name || (part.title || '') === text) return false;
            var next = nestEdit(all, path, function (group) {
                var out = group.rows ? withKids(group, group.rows) : holding(group, { rows: [withSize(group, 1)], size: weightOf(group) });
                if (!group.rows) delete out.rows[0].h;
                delete out.title;
                if (text) out.title = text;
                return out;
            });
            restack(function () {
                var t = host.take(key);
                panels.settle(key, next, t.at, t.grid);
            });
            return true;
        }
        /** REFORME la composition `tree` que la page déclare, ses briques étant chacune un panneau (« Disposition par
         *  défaut ») : à la place de la première, sur la hauteur de toutes. */
        function compose(tree) {
            tree = nestRoot(tree, function (id) { return panelOf(layout, id) === id && !!host.placeOf(id); });
            if (!tree || tree.brick !== undefined) return;
            var taken = nestIds(tree).map(function (id) { return host.take(id); }), first = taken[0];
            var h = taken.reduce(function (sum, t) { return sum + t.at.h; }, 0);
            panels.put(tree, { x: first.at.x, y: first.at.y, w: first.at.w, h: Math.min(h, host.maxRows) }, first.grid);
        }
        /** Défait toutes les compositions, chaque brique à sa part de la hauteur, dans l'ordre de
         *  lecture (« Disposition par défaut »). Les groupes d'onglets se défont AVANT (`superposing
         *  .dissolveAll`) : chaque composition est alors un panneau. */
        function dissolveAll() {
            Object.keys(layout.nests).forEach(function (key) {
                var tree = layout.nests[key], t = host.take(key), y = t.at.y;
                nestIds(tree).forEach(function (id) {
                    var h = Math.max(1, Math.round(t.at.h * nestShare(tree, id).h));
                    host.solo(id, { x: t.at.x, y: y, w: t.at.w, h: h }, t.grid);
                    y += h;
                });
            });
            layout.nests = {};
        }
        return { groupOf: nestHead, treeOf: treeOf, whole: panels.whole, can: can, nest: nest, join: join, move: move, detach: detach, name: name,
                 resize: resize, compose: compose, dissolveAll: dissolveAll };
    }

    // ── Septième marche : SUPERPOSER en onglets (2026-12-21, marche 3 de `WAMA_VOLETS §3-ter`) ──
    // La grammaire de dépôt décidée par Fabien le même jour, alignée sur Adobe Premiere : lâcher une
    // brique sur l'ONGLET (le titre) d'une autre les SUPERPOSE — une seule visible —, à la place que
    // montre le trait, et la brique lâchée passe au premier plan. ⚠ Superposer n'est pas imbriquer
    // (Fabien, 2026-12-15) : un groupe d'onglets montre un seul contenu, une composition tous les
    // siens. Mais un onglet peut PORTER une composition (Fabien, 2026-12-22 : « une brique d'onglet
    // doit pouvoir comporter des sous-briques, sinon ça ne sert à rien ») : son nom est celui de la
    // tête, et toute brique de la composition désigne cet onglet. Et une composition peut porter un groupe
    // d'onglets (2026-12-23), aux mêmes gestes : une brique désigne l'onglet le plus proche qui la porte,
    // une LISTE de briques l'onglet qu'elles forment.
    /** Les briques SUPERPOSÉES d'une page, pour tout moteur. `host` — ce que le moteur fournit, en
     *  plus de quoi poser un panneau (`placing`) :
     *    shown(key)              l'onglet ouvert a changé dans le panneau `key` (rien d'autre) ;
     *    retabbed()              les groupes ont changé : garder, outils, bords.
     *  Rend `{idsOf, tabOf, together, can, superpose, show, reorder, leave, dissolveAll}`. */
    function superposing(host) {
        var layout = host.layout, panels = placing(host), idsOf = panels.idsOf;
        /** L'ONGLET qui porte `tab` — une brique : le plus proche ; une liste : celui qu'elles forment — :
         *  `{key, tree, path, ids}`, son panneau, l'arbre de celui-ci, son chemin et ses briques ; null si
         *  ce n'en est pas un. */
        function tabOf(tab) {
            var ids = [].concat(tab), key = panelOf(layout, ids[0]), tree = panels.whole(key), path = nestPathOf(tree, ids);
            while (!Array.isArray(tab) && path && path.length && !nestPartAt(tree, path.slice(0, -1)).tabs) path = path.slice(0, -1);
            if (!path || !path.length || !nestPartAt(tree, path.slice(0, -1)).tabs) return null;
            return { key: key, tree: tree, path: path, ids: nestIds(nestPartAt(tree, path)) };
        }
        /** Les onglets `a` et `b` sont-ils du même groupe ? */
        function together(a, b) {
            var one = a && tabOf(a), two = b && tabOf(b);
            return !!one && !!two && one.key === two.key
                && one.path.slice(0, -1).join('.') === two.path.slice(0, -1).join('.');
        }
        /** Le panneau `moving` peut-il se superposer à `target` (une brique, ou les briques d'une part) ?
         *  Deux panneaux distincts, seuls, composés ou déjà en onglets. */
        function can(target, moving) {
            target = [].concat(target)[0];
            return !!target && !!moving && panelOf(layout, target) !== panelOf(layout, moving);
        }
        function regroup(fn) {
            if (!panels.open()) return;
            host.quietly(fn);
            host.retabbed();
        }
        /** Le panneau `moving` (une brique, une composition ou un groupe) se SUPERPOSE à `target`, à la place
         *  `index` de ses onglets (à la fin sans elle), au premier plan : son contenu ouvert, le premier s'il
         *  n'était pas un groupe. `target` se lit comme un TITRE : la tête d'un panneau ou d'un onglet le
         *  désigne tout entier ; une autre brique d'une composition, elle seule, dans sa composition ; une
         *  LISTE, la part que ces briques forment (faux si elles n'en forment pas une).
         *  `at` : la place qu'avait `target` quand le glisser l'a visé (le moteur a pu l'écarter depuis). */
        function superpose(target, moving, index, at) {
            if (!can(target, moving)) return false;
            var ids = [].concat(target), own = panelOf(layout, ids[0]), tree = panels.whole(own);
            if (!Array.isArray(target) && contentOf(layout, target) === target) ids = nestIds(panels.treeOf(target));
            var path = nestPathOf(tree, ids);
            if (!path) return false;
            moving = panelOf(layout, moving);
            regroup(function () {
                var next = nestTab(tree, path, panels.whole(moving), index), t = host.take(own);
                host.take(moving);
                panels.clear(moving);
                layout.docked = Docks.without(layout.docked, moving);
                var where = at && at.grid === t.grid ? at : t.at;
                panels.settle(own, next, { x: where.x, y: where.y, w: t.at.w, h: t.at.h, sized: t.at.sized }, t.grid);
            });
            return true;
        }
        /** L'onglet `tab` passe au premier plan, à tous les niveaux qui le portent — une préférence de
         *  LECTURE, gardée avec la disposition, figée aussi (comme on lit une page figée). */
        function show(tab) {
            var ids = [].concat(tab), key = panelOf(layout, ids[0]), tree = panels.whole(key);
            var next = nestOpen(tree, nestPathOf(tree, ids));
            if (JSON.stringify(next) === JSON.stringify(tree)) return false;
            panels.clear(key);
            panels.store(nestRoot(next));
            host.shown(key);
            return true;
        }
        /** L'onglet `tab` change de place DANS son groupe (`index`, lu dans le groupe d'avant) et passe au
         *  premier plan — le glisser d'un onglet lâché sur son propre groupe. */
        function reorder(tab, index) {
            var one = tabOf(tab);
            if (!one) return false;
            regroup(function () {
                var from = one.path[one.path.length - 1], t = host.take(one.key);
                panels.settle(one.key, nestEdit(one.tree, one.path.slice(0, -1), function (group) {
                    var order = insertTabs(group.tabs.map(function (_, i) { return i; }), [from], index);
                    return withKids(group, order.map(function (i) { return group.tabs[i]; }));
                }), t.at, t.grid, one.ids[0]);
            });
            return true;
        }
        /** L'onglet `tab` SORT de son groupe, ENTIER : il reprend une place à lui, juste sous le panneau ;
         *  le groupe garde la sienne (une part simple, s'il n'en reste qu'un). */
        function leave(tab) {
            var one = tabOf(tab);
            if (!one) return false;
            regroup(function () { panels.extract(one.ids); });
            return true;
        }
        /** Défait tous les groupes, chaque onglet sous le précédent, ses compositions entières
         *  (« Disposition par défaut » les défait ensuite, `nests.dissolveAll`). */
        function dissolveAll() {
            Object.keys(layout.tabs).forEach(function (key) {
                var tree = panels.whole(key), t = host.take(key), y = t.at.y;
                panels.clear(key);
                tree.tabs.forEach(function (tab) {
                    panels.put(tab, { x: t.at.x, y: y, w: t.at.w, h: t.at.h }, t.grid);
                    y += t.at.h;
                });
            });
        }
        return { idsOf: idsOf, tabOf: tabOf, together: together, can: can, superpose: superpose, show: show, reorder: reorder,
                 leave: leave, dissolveAll: dissolveAll };
    }

    /** Les GESTES NOMMÉS qui ne dépendent d'aucun moteur (2026-12-23) : imbriquer, sortir d'un niveau,
     *  ranger parmi ses sœurs, superposer, et les onglets. Écrits dans le moteur gridstack jusque-là ;
     *  le moteur sans écran (`wama-layout-headless.js`, l'assistant) joue les mêmes. `host` :
     *  `{layout, nesting, tabbing (les deux briques ci-dessus), keyOf(id) — le panneau de la brique,
     *  null si la page ne la porte pas —, canArrange(key), folds (`WamaLayout.folds`), refolded(ids) —
     *  ces briques viennent de se replier ou de se déplier —, opacities (`WamaLayout.opacities`), repainted(ids) — leur opacité, ou l'ordre de leurs sections (`sections`), a changé —, showSide(volet, key) — le volet montre cet
     *  onglet, '' lui-même ; vrai s'il a changé —, pin(id, bord, à côté de?, avant?) — le geste nommé
     *  du moteur —, mayFold(id), facultatif}`. Chacun rend vrai
     *  s'il a eu lieu. */
    function arranging(host) {
        var layout = host.layout, nesting = host.nesting, tabbing = host.tabbing;
        var keyOf = host.keyOf, canArrange = host.canArrange, nestHead = nesting.groupOf;
        function refold(id, on) {
            var ids = [].concat(id).filter(function (one) { return !!keyOf(one) && (!host.mayFold || host.mayFold(one)); });
            if (!host.folds.set(ids, on)) return false;
            host.refolded(ids);
            return true;
        }
        return {
            /** Imbriquer : le panneau de `id` entre DANS la brique `into` — du côté `side` (`top`,
             *  `bottom`, `left`, `right`) quand on le donne, sous elle sinon (le lâcher au centre : « la
             *  brique à l'intérieur de celle sur laquelle on dépose », Fabien, 2026-12-21) ; dans un groupe
             *  d'onglets, en l'onglet de `into` (2026-12-22). `into` est une LISTE : la brique MÈRE que ces
             *  briques forment — la bande d'une mère, et le menu « Imbriquer dans ce panneau » pour toutes. */
            nest: function (id, into, side) {
                var mother = Array.isArray(into), first = mother ? into[0] : into;
                var key = keyOf(id), own = keyOf(first);
                if (!canArrange(key) || !canArrange(own) || !nesting.can(own, key)) return false;
                if (side && !Docks.isEdge(side)) return false;
                if (mother && !nestPathOf(nesting.whole(own), into)) return false;
                nesting.nest(own, key, mother ? { path: [], ids: into } : into, side || 'bottom');
                return true;
            },
            /** Ranger `id` parmi ses sœurs — les flèches de son titre ; faux au bout, ou sans sœur. */
            shift: function (id, delta) {
                var sib = canArrange(keyOf(id)) && nestHead(id) ? nestPlace(layout.nests[nestHead(id)], id, host.isShown) : null;
                if (!sib || !delta || !(sib.index + delta >= 0 && sib.index + delta < sib.count)) return false;
                nesting.move(id, delta);
                return true;
            },
            /** Sortir `id` d'UN niveau : de sa composition (elle reprend sa part), sinon de son groupe
             *  d'onglets (une place à elle), juste sous le panneau. Une LISTE : la sous-composition que ces
             *  briques forment (un groupe d'onglets compris), d'un bloc — faux si elles n'en forment pas une. */
            unnest: function (id) {
                if (Array.isArray(id)) {
                    var tree = canArrange(keyOf(id[0])) && nestHead(id[0]) ? nesting.treeOf(nestHead(id[0])) : null;
                    var path = tree && nestPathOf(tree, id);
                    if (!path || !path.length || nestPartAt(tree, path).brick !== undefined) return false;
                    nesting.detach(id);
                    return true;
                }
                if (!canArrange(keyOf(id))) return false;
                if (!nestHead(id)) return tabbing.leave(id);
                nesting.detach(id);
                return true;
            },
            /** NOMMER le groupe que forment ces briques (une seule : le plus proche qui la porte) : un titre au-dessus
             *  d'elles ; vide, il s'en va. */
            rename: function (id, text) {
                var ids = [].concat(id);
                return canArrange(keyOf(ids[0])) && nesting.name(ids, text);
            },
            /** Sortir de son groupe l'ONGLET qui porte `id` (le plus proche ; une LISTE : celui que ces
             *  briques forment), entier — sa composition le suit. */
            leaveTab: function (id) { return canArrange(keyOf([].concat(id)[0])) && tabbing.leave(id); },
            /** SUPERPOSER le panneau de `id` en onglet(s) de `into`, à la place `index` (à la fin sans elle) —
             *  le lâcher sur un titre ; la brique passe au premier plan. La tête d'un panneau le désigne tout
             *  entier, une autre brique elle seule dans sa composition, une LISTE la part qu'elles forment. */
            superpose: function (into, id, index) {
                // À un VOLET (2026-12-25) : dans sa barre d'onglets, où son propre onglet reste le premier.
                var aimed = [].concat(into)[0];
                if (SIDE_PANELS[aimed]) {
                    var own = SIDE_PANELS[id] ? id : keyOf([].concat(id)[0]);
                    var tabs = [].concat.apply([], (layout.docked || {})[sideHost(layout, aimed) || aimed] || [])
                        .filter(function (key) { return key !== own; });
                    var next = index == null ? undefined : tabs[Math.max(0, index - 1)];
                    return host.pin([].concat(id)[0], aimed, next, !!next);
                }
                var key = keyOf(id), own = keyOf(aimed);
                if (!canArrange(key) || !canArrange(own) || !tabbing.can(own, key)) return false;
                return tabbing.superpose(into, key, index);
            },
            /** L'onglet qui porte `id` à la place `index` de SON groupe (lue dans le groupe d'avant) — le
             *  lâcher d'un onglet sur la barre d'où il vient. */
            reorderTab: function (id, index) { return canArrange(keyOf([].concat(id)[0])) && tabbing.reorder(id, index); },
            /** L'onglet `id` au premier plan de son groupe — figée aussi : c'est une lecture. */
            showTab: function (id) {
                // Dans son groupe, et dans le VOLET dont son panneau est un onglet (2026-12-25) ; le nom d'un
                // volet : le volet lui-même.
                var one = [].concat(id)[0], key = SIDE_PANELS[one] ? '' : keyOf(one);
                if (SIDE_PANELS[one]) return host.showSide(sideHost(layout, one) || one, sideHost(layout, one) ? one : '');
                var opened = !!key && tabbing.show(id), side = key && Docks.edgeOf(layout.docked, key);
                return (!!SIDE_PANELS[side] && host.showSide(side, key)) || opened;
            },
            /** REPLIER la brique `id` à son titre (le chevron) — une LISTE : toutes, leurs titres restant
             *  visibles (« il faut toujours laisser les onglets de ses filles repliées visibles », Fabien,
             *  2026-12-22). Une lecture, comme l'onglet ouvert : figée aussi, là où la page le permet. */
            collapse: function (id) { return refold(id, true); },
            /** … et la DÉPLIER, à la hauteur qu'elle avait. */
            expand: function (id) { return refold(id, false); },
            /** L'OPACITÉ, cadenas fermé, du cadre et du fond de la brique `id` (2026-12-31), en pour cent — une LISTE :
             *  toutes, le geste d'une brique mère ; `null` : celle qu'elles déclarent, ou le réglage du compte. */
            setOpacity: function (id, value) {
                var ids = [].concat(id).filter(function (one) { return !!keyOf(one); });
                if (!may(layout, 'setOpacity') || !host.opacities.set(ids, value)) return false;
                host.repainted(ids);
                return true;
            },
            /** L'ORDRE des sections de la brique `id` (2026-12-31) : leurs clés, dans l'ordre voulu ; `null` : celui de la page. */
            orderSections: function (id, keys, natural) {
                if (!keyOf(id) || !may(layout, 'orderSections') || !host.sections.set(id, keys, natural)) return false;
                host.repainted([id]);
                return true;
            },
        };
    }

    // ── Les SECTIONS d'une brique (2026-12-31, décision de Fabien : « les sections doivent être des sous-briques ») ──
    // Un groupe de réglages, une étape, une part de fiche : la page rend chacune avec sa clé (`data-wama-section`) à
    // chaque élément choisi. L'agencement ne garde que leur ORDRE, par brique (`layout.sections`, `{id: [clé, …]}`).
    var SECTION = '[data-wama-section]';
    var SECTION_TITLE = '.right-panel-section-title, .wama-param-group-title, .wai-section-title, .wama-insp-sec-lbl';
    /** L'ordre de `keys` (celui de la page) quand le compte a dit `said` : les clés dites se rangent entre elles, aux
     *  places qu'elles occupaient ; une clé que `said` ne nomme pas ne bouge pas. Pure. */
    function sectionOrder(keys, said) {
        var known = keys.filter(function (k) { return said.indexOf(k) !== -1; })
            .sort(function (a, b) { return said.indexOf(a) - said.indexOf(b); });
        var next = 0;
        return keys.map(function (k) { return said.indexOf(k) === -1 ? k : known[next++]; });
    }
    /** L'ordre gardé des sections, pour tout moteur : `{of(id), set(id, clés, celles de la page dans leur ordre) — vrai s'il
     *  a changé ; `null` : l'ordre de la page —, clear()}`. Pure. */
    function sections(layout, slotOf) {
        layout.sections = layout.sections || {};
        function of(id) { return layout.sections[id] || []; }
        return {
            of: of,
            set: function (id, keys, natural) {
                if (!(slotOf(id) || {}).sections) return false;
                var before = of(id).join();
                var others = keys ? of(id).filter(function (k) { return keys.indexOf(k) === -1; }) : [];
                var kept = !keys || (natural && natural.join() === keys.join()) ? others : others.concat(keys);
                if (kept.length) layout.sections[id] = kept; else delete layout.sections[id];
                return of(id).join() !== before;
            },
            clear: function () { layout.sections = {}; },
        };
    }
    /** Les sections sœurs que porte `root`, un groupe par parent, dans l'ordre de la PAGE (retenu à leur arrivée). */
    function sectionGroups(root) {
        var groups = [];
        root.querySelectorAll(SECTION).forEach(function (el) {
            var group = groups.filter(function (one) { return one[0].parentNode === el.parentNode; })[0];
            if (group) group.push(el); else groups.push([el]);
        });
        return groups.map(function (group) {
            var last = group.reduce(function (rank, el) { return Math.max(rank, el.wamaRank || 0); }, 0);
            group.forEach(function (el) { if (!el.wamaRank) el.wamaRank = ++last; });
            return { shown: group, natural: group.slice().sort(function (a, b) { return a.wamaRank - b.wamaRank; }) };
        });
    }
    function sectionKey(el) { return el.dataset.wamaSection; }
    /** Range des sœurs `shown` dans l'ordre `wanted` : chacune prend la place d'une autre, ce qui les sépare ne bouge pas. */
    function placeSections(shown, wanted) {
        if (wanted.every(function (el, i) { return el === shown[i]; })) return;
        var marks = shown.map(function (el) {
            var mark = document.createComment('');
            el.parentNode.insertBefore(mark, el);
            return mark;
        });
        wanted.forEach(function (el, i) { marks[i].parentNode.replaceChild(el, marks[i]); });
    }
    /** Montre les sections de `root` dans l'ordre `said`. */
    function arrangeSections(root, said) {
        sectionGroups(root).forEach(function (group) {
            var left = group.natural.slice();
            placeSections(group.shown, sectionOrder(group.natural.map(sectionKey), said).map(function (key) {
                return left.splice(left.map(sectionKey).indexOf(key), 1)[0];
            }));
        });
    }
    /** La POIGNÉE de chaque section de `root` (`on` : on peut les ranger) : on la tire, ou les flèches haut et bas la
     *  déplacent. `moved(clés, clés dans l'ordre de la page)` quand l'ordre a changé. */
    function sectionGrips(root, on, moved) {
        sectionGroups(root).forEach(function (group) {
            group.shown.forEach(function (el) {
                // Son titre, ou celui de la seule section qu'elle contient : la poignée se retient par SA section.
                var title = el.querySelector(SECTION_TITLE), grip = el.contains(el.wamaGrip || null) && el.wamaGrip;
                if (!title || !on || group.shown.length < 2) { if (grip) grip.remove(); return; }
                if (grip) return;
                var name = title.textContent.trim().replace(/\s+/g, ' ');
                grip = headButton('fa-grip-vertical', 'Déplacer la section « ' + name + ' » (glisser, ou flèches haut et bas)',
                                  function () {});
                grip.classList.add('wama-section-grip');
                el.wamaGrip = grip;
                grip.addEventListener('mousedown', function (e) { e.stopPropagation(); });
                if (global.WamaGestures) pullSection(root, el, grip, moved);
                grip.addEventListener('keydown', function (e) {
                    var step = { ArrowUp: -1, ArrowDown: 1 }[e.key];
                    if (!step) return;
                    e.preventDefault();
                    e.stopPropagation();
                    shiftSection(root, el, step, moved);
                    grip.focus();
                });
                title.insertBefore(grip, title.firstChild);
            });
        });
    }
    /** Le groupe de `el`, et ses sœurs VISIBLES : une étape sans objet, un domaine caché ne comptent pas pour une place. */
    function sistersOf(root, el) {
        var group = sectionGroups(root).filter(function (one) { return one.shown.indexOf(el) !== -1; })[0];
        return group && Object.assign(group, { visible: group.shown.filter(function (s) { return s === el || s.offsetParent; }) });
    }
    /** `el` juste avant (`-1`) ou juste après (`1`) la sœur `beside`. */
    function besideSection(shown, el, beside, side) {
        var order = shown.filter(function (s) { return s !== el; });
        order.splice(order.indexOf(beside) + (side > 0 ? 1 : 0), 0, el);
        placeSections(shown, order);
    }
    function saySections(root, el, moved) {
        var group = sistersOf(root, el);
        if (group) moved(group.shown.map(sectionKey), group.natural.map(sectionKey));
    }
    function shiftSection(root, el, step, moved) {
        var group = sistersOf(root, el), beside = group && group.visible[group.visible.indexOf(el) + step];
        if (!beside) return;
        besideSection(group.shown, el, beside, step);
        saySections(root, el, moved);
    }
    /** Tire `el` par sa poignée : elle prend la place de la sœur dont le pointeur passe le milieu. */
    function pullSection(root, el, grip, moved) {
        function middle(s) { var box = s.getBoundingClientRect(); return box.top + box.height / 2; }
        global.WamaGestures.track(grip, {
            start: function () {
                var group = sistersOf(root, el);
                return group ? { shown: group.shown.slice() } : false;
            },
            move: function (e) {
                var now = sistersOf(root, el);
                if (!now) return;                            // la page a rendu sa fiche à neuf sous la main
                el.classList.add('is-pulled');
                var at = now.visible.indexOf(el), before = now.visible[at - 1], after = now.visible[at + 1];
                if (before && e.clientY < middle(before)) besideSection(now.shown, el, before, -1);
                else if (after && e.clientY > middle(after)) besideSection(now.shown, el, after, 1);
            },
            end: function (e, start, how) {
                el.classList.remove('is-pulled');
                var now = how.moved && sistersOf(root, el);
                if (!now) return;
                if (how.cancelled) placeSections(now.shown, start.shown);
                else if (now.shown.some(function (s, i) { return s !== start.shown[i]; })) saySections(root, el, moved);
            },
        });
    }
    /** Tient les sections du corps `root` d'une brique dans l'ordre du compte (`said()`), à chaque rendu de la page, avec
     *  leurs poignées tant qu'on peut les ranger (`on()`). Rend de quoi les repeindre. */
    function watchSections(root, said, on, moved) {
        var seen = new MutationObserver(paint);
        function paint() {
            if (root.querySelector(SECTION + '.is-pulled')) return;      // sous la main : l'ordre se dit au lâcher
            arrangeSections(root, said());
            sectionGrips(root, on(), moved);
            seen.takeRecords();                              // ce qu'on vient de déplacer n'est pas un rendu de la page
        }
        seen.observe(root, { childList: true, subtree: true });
        paint();
        return paint;
    }

    /** L'OPACITÉ des briques, cadenas fermé (2026-12-31, décision de Fabien : « permettre une surcharge par brique UI
     *  dans son agencement […] à toutes les sous-briques »), pour tout moteur. `layout.opacity` (`{id: 0 à 100}`, gardé
     *  avec la disposition) ne dit que ce qui s'écarte de l'emplacement : `slot.opacity`, ce que la brique DÉCLARE au
     *  registre ; sans l'un ni l'autre, le réglage du COMPTE (`null`). Rend `{of(id), declared(id), set(ids, valeur ou
     *  null) — vrai si l'une a changé —, clear()}`. Pure. */
    function opacities(layout, slotOf) {
        layout.opacity = layout.opacity || {};
        function declared(id) { var said = (slotOf(id) || {}).opacity; return said === undefined ? null : said; }
        function of(id) { var own = layout.opacity[id]; return own === undefined ? declared(id) : own; }
        return {
            of: of, declared: declared,
            set: function (ids, value) {
                if (value === undefined) value = null;
                if (value !== null && !(value >= 0 && value <= 100)) return false;
                return ids.filter(function (id) {
                    var before = of(id);
                    if (value === null || Math.round(value) === declared(id)) delete layout.opacity[id];
                    else layout.opacity[id] = Math.round(value);
                    return before !== of(id);
                }).length > 0;
            },
            clear: function () { layout.opacity = {}; },
        };
    }
    /** Le réglage du compte, posé sur `<html>` par la page de base. */
    var ACCOUNT_OPACITY = '--wama-account-opacity';
    function accountOpacity() {
        return parseFloat(getComputedStyle(document.documentElement).getPropertyValue(ACCOUNT_OPACITY)) || 0;
    }
    /** Pose l'opacité d'un PANNEAU `el` qui montre les briques `parts` (`[{el, value}]`, `value` de `opacities().of`) :
     *  un seul cadre, celui du panneau, à la plus faible des leurs — la même pour toutes, d'ordinaire ; une brique plus
     *  marquée que les autres dessine le sien dans ce cadre (`has-own-opacity`). La feuille lit la variable. */
    function paintOpacity(el, parts) {
        var account = accountOpacity();
        function level(said) { return said === null ? account : said; }
        function css(said) { return said === null ? 'var(' + ACCOUNT_OPACITY + ', 0%)' : said + '%'; }
        if (!parts.length) return;
        var low = parts.reduce(function (one, part) { return level(part.value) < level(one.value) ? part : one; }).value;
        el.style.setProperty('--wama-brick-opacity', css(low));
        parts.forEach(function (part) {
            var own = level(part.value) > level(low);
            part.el.classList.toggle('has-own-opacity', own);
            if (own) part.el.style.setProperty('--wama-brick-opacity', css(part.value));
            else part.el.style.removeProperty('--wama-brick-opacity');
        });
    }

    /** Les briques REPLIÉES à leur titre (2026-12-23, `WAMA_VOLETS §3-ter`), pour tout moteur. `layout
     *  .collapsed` (`{id: bool}`, gardé avec la disposition) ne dit que ce qui s'écarte de l'emplacement :
     *  `slot.collapsed` vrai, la page la déclare repliée au départ ; faux, dépliée ; absent, elle n'en dit
     *  rien. À ne pas confondre avec la brique que sa TAILLE réduit (`reduces`) : celle-là se lit de sa
     *  place, celle-ci est un choix. `slotOf(id)` : l'emplacement, ou rien.
     *  Rend `{has(id), declares(id), set(ids, on) — vrai si l'une a changé —, clear()}`. */
    function folds(layout, slotOf) {
        layout.collapsed = layout.collapsed || {};
        function byPage(id) { return (slotOf(id) || {}).collapsed === true; }
        function has(id) {
            var said = layout.collapsed[id];
            return said === undefined ? byPage(id) : said;
        }
        return {
            has: has,
            declares: function (id) { return typeof (slotOf(id) || {}).collapsed === 'boolean'; },
            set: function (ids, on) {
                var changed = ids.filter(function (id) { return !!slotOf(id) && has(id) !== on; });
                changed.forEach(function (id) {
                    if (on === byPage(id)) delete layout.collapsed[id];
                    else layout.collapsed[id] = on;
                });
                return changed.length > 0;
            },
            clear: function () { layout.collapsed = {}; },
        };
    }

    /** Les VOLETS de la page (2026-12-23, `WAMA_VOLETS §3-ter`, marche 4.3), briques mères : leur bord.
     *  Ceux du serveur (`surfaces.SIDE_PANELS`, `SIDE_PANEL_EDGES`), comme leurs tailles admises
     *  (`SIDE_PANEL_WIDTHS`, `SIDE_PANEL_HEIGHTS`, px). */
    var SIDE_PANELS = { left_panel: 'left', right_panel: 'right' };
    /** La ZONE des sections de chaque volet, et le volet qui la porte (2026-12-24, marche 4.4 : « le volet
     *  gauche une brique COMPOSÉE de ces briques »). Celle du volet droit garde son nom d'origine, `panel`,
     *  que portent les dispositions gardées. Celles du serveur (`surfaces.SIDE_ZONES`). */
    var SIDE_ZONES = { panel: 'right_panel', left: 'left_panel' };
    /** La zone où va, sur une page qui porte les zones `has`, une brique de la zone `zone` : la sienne, sinon
     *  la première que la page porte — le centre, le volet droit, le gauche. Pure. */
    function zoneIn(zone, has) {
        if (!SIDE_ZONES[zone]) zone = 'centre';
        if (has[zone]) return zone;
        return ['centre'].concat(Object.keys(SIDE_ZONES)).filter(function (z) { return has[z]; })[0] || 'centre';
    }
    var SIDE_PANEL_WIDTHS = [200, 1600], SIDE_PANEL_HEIGHTS = [120, 1200];
    /** L'autre volet que `id`. */
    function otherSide(id) { return Object.keys(SIDE_PANELS).filter(function (one) { return one !== id; })[0]; }
    /** Le volet dont le volet `id` est un ONGLET (2026-12-25), '' s'il se tient seul. Pure. */
    function sideHost(layout, id) {
        var at = SIDE_PANELS[id] ? Docks.edgeOf(layout.docked, id) : '';
        return SIDE_PANELS[at] ? at : '';
    }
    /** Le bord où est épinglé le volet `id` : celui que le compte a choisi, sinon le sien ; en onglet de
     *  l'autre, le bord de l'autre. Pure. */
    function sidePanelEdge(layout, id) {
        id = sideHost(layout, id) || id;
        return ((layout.side_panels || {})[id] || {}).edge || SIDE_PANELS[id];
    }
    /** Les deux volets au MÊME bord (2026-12-25, GO de Fabien : ils s'y rangent côte à côte, comme les
     *  briques épinglées) : celui qui est du côté du centre ; '' quand ils n'y sont pas. Pure. */
    function innerSidePanel(layout) {
        var ids = Object.keys(SIDE_PANELS);
        if (ids.some(function (id) { return !!sideHost(layout, id); })
            || sidePanelEdge(layout, ids[0]) !== sidePanelEdge(layout, ids[1])) return '';
        return ids.filter(function (id) { return !!((layout.side_panels || {})[id] || {}).inner; })[0] || ids[0];
    }
    /** Écrit ce que le compte garde du volet `id` (`{width?, height?, edge?, inner?, front?}`) : sans rien de
     *  vide, ni son bord à lui. */
    function keepSidePanel(layout, id, said) {
        var out = {};
        ['width', 'height', 'edge', 'inner', 'front'].forEach(function (k) { if (said[k] && said[k] !== SIDE_PANELS[id]) out[k] = said[k]; });
        layout.side_panels = Object.assign({}, layout.side_panels);
        if (Object.keys(out).length) layout.side_panels[id] = out;
        else delete layout.side_panels[id];
    }
    /** Le volet `id` montre, parmi ses onglets, celui de la brique `brick` — ou l'autre volet — ('' : lui-même). Écrit
     *  `layout.side_panels` ; vrai s'il a changé. */
    function frontSidePanel(layout, id, brick) {
        var was = (layout.side_panels || {})[id] || {};
        if ((was.front || '') === (brick || '')) return false;
        keepSidePanel(layout, id, Object.assign({}, was, { front: brick || '' }));
        return true;
    }
    /** Un volet oublie l'onglet qu'il montrait quand son panneau l'a quitté. */
    function settleFronts(layout, keyOf) {
        Object.keys(layout.side_panels || {}).forEach(function (id) {
            var front = layout.side_panels[id].front, key = front && keyOf(front);
            if (front && Docks.edgeOf(layout.docked, key || front) !== id) frontSidePanel(layout, id, '');
        });
    }
    /** RETAILLER le volet `id` : `how.w` px à gauche ou à droite, `how.h` px en haut ou en bas, ou la taille
     *  de la page (`h: 'content'` — ce qu'une brique appelle « suivre son contenu » —, 0). Écrit
     *  `layout.side_panels` ; vrai si elle a changé. En onglet, il a la taille du volet qui le porte. */
    function sizeSidePanel(layout, id, how) {
        if (!SIDE_PANELS[id] || !may(layout, 'resize') || sideHost(layout, id)) return false;
        var band = isBand(sidePanelEdge(layout, id)), field = band ? 'height' : 'width';
        var bounds = band ? SIDE_PANEL_HEIGHTS : SIDE_PANEL_WIDTHS, asked = how && (band ? how.h : how.w);
        var px = how && how.h !== 'content' && asked > 0
            ? Math.round(Math.min(Math.max(asked, bounds[0]), bounds[1])) : 0;
        var was = (layout.side_panels || {})[id] || {}, said = Object.assign({}, was);
        if ((was[field] || 0) === px) return false;
        said[field] = px;
        keepSidePanel(layout, id, said);
        return true;
    }
    /** ÉPINGLER le volet `id` au bord `edge` (2026-12-24, marche 4.3 : « épinglables à tout bord par le cadre
     *  existant ») ; '' : le sien. Comme une brique épinglée (2026-12-25, Fabien : les volets « doivent avoir
     *  les comportements des briques UI ») : l'autre volet y est déjà, il se range CONTRE LUI, du côté du centre —
     *  ou, `beside` le nommant, juste après lui à l'écran, juste avant si `before` ; et `edge` au nom de
     *  l'autre volet : en ONGLET de lui, à côté de l'onglet `beside`, ses propres onglets le suivant.
     *  Écrit `layout.side_panels` et `layout.docked` ; vrai s'il a changé. */
    function pinSidePanel(layout, id, edge, beside, before) {
        if (!SIDE_PANELS[id] || !may(layout, 'pin')) return false;
        var other = otherSide(id), was = sidePlaces(layout), said = function (one) { return (layout.side_panels || {})[one] || {}; };
        var keep = function (one, change) { keepSidePanel(layout, one, Object.assign({}, said(one), change)); };
        edge = edge || SIDE_PANELS[id];
        if (SIDE_PANELS[edge]) {
            if (edge !== other || sideHost(layout, other)) return false;       // lui-même, ou celui qu'il porte
            var mine = [].concat.apply([], (layout.docked || {})[id] || []);
            layout.docked = Docks.put(layout.docked, id, edge, beside, before);
            mine.reduce(function (last, key) {
                layout.docked = Docks.put(layout.docked, key, edge, last);
                return key;
            }, id);
            keep(id, { edge: '', inner: false, front: '' });
            keep(edge, { inner: false, front: id });
            return sidePlaces(layout) !== was;
        }
        if (EDGES.indexOf(edge) < 0) return false;
        var arrives = !!sideHost(layout, id) || sidePanelEdge(layout, id) !== edge;
        var meets = sideHost(layout, other) !== id && sidePanelEdge(layout, other) === edge;
        // À droite et en bas, le premier à l'écran est du côté du centre ; à gauche et en haut, le second.
        var inner = !meets ? '' : beside === other ? (!!before === (edge === 'right' || edge === 'bottom') ? id : other)
            : arrives ? id : innerSidePanel(layout);
        layout.docked = Docks.without(layout.docked, id);
        keep(id, { edge: edge, inner: inner === id });
        keep(other, { inner: inner === other, front: said(other).front === id ? '' : said(other).front });
        return sidePlaces(layout) !== was;
    }
    /** Où sont les deux volets, d'un coup : ce qui change quand l'un d'eux bouge. */
    function sidePlaces(layout) {
        return JSON.stringify([innerSidePanel(layout)].concat(Object.keys(SIDE_PANELS).map(function (id) {
            return [sidePanelEdge(layout, id), [].concat.apply([], (layout.docked || {})[id] || [])];
        })));
    }
    /** Les colonnes de la zone d'un volet (`zone`, celle du volet droit à défaut) : une, à gauche ou à
     *  droite ; celles de la grille (`columns`) quand ce volet est une bande en haut ou en bas — ses sections
     *  s'y rangent côte à côte, aux mêmes gestes qu'au centre (`surfaces.panel_columns`). Pure. */
    function panelColumns(layout, columns, zone) {
        return isBand(sidePanelEdge(layout, SIDE_ZONES[zone || 'panel'])) ? columns || COLUMNS : 1;
    }
    /** La place `place` d'un panneau posé dans la zone du volet, qui a `columns` colonnes. `known` faux :
     *  une place que la page déclare pour une colonne, et que la bande n'a jamais rangée — un tiers. Pure. */
    function inPanel(place, columns, known) {
        if (columns === 1) return { x: 0, y: place.y, w: 1, h: place.h };
        if (known === false) return { x: 0, y: place.y, w: Math.round(columns / 3), h: place.h };
        return { x: place.x, y: place.y, w: Math.min(place.w, columns), h: place.h };
    }
    /** Les briques `ids`, dans l'ordre, sur `columns` colonnes, à proportion de `widths` : `{id: {x, w}}`,
     *  jointes, au moins une colonne chacune. Pure. */
    function spread(ids, widths, columns) {
        var out = {}, total = 0, done = 0, at = 0;
        ids.forEach(function (id) { total += widths[id]; });
        ids.forEach(function (id, i) {
            done += widths[id];
            var next = Math.min(columns - (ids.length - 1 - i), Math.max(at + 1, Math.round(done * columns / total)));
            out[id] = { x: at, w: next - at };
            at = next;
        });
        return out;
    }
    /** Les places de la zone du volet, celles que la page MASQUE (l'aperçu tant que rien n'est choisi)
     *  comprises : `shown`, à l'écran ; `hidden`, `{id: {w, h, …}}` ; `ids`, toutes, dans l'ordre. Aucune ne
     *  se recouvre, donc rien ne bouge à la relecture, et chacune y garde son RANG : en colonne, la masquée
     *  tient sa place entre ses voisines ; en bande, elle attend sous la rangée, à l'aplomb de celle qu'elle
     *  suit (`acrossRank`) — les largeurs réglées restent celles qu'on voit. Pure. */
    function holdHidden(shown, hidden, ids, columns) {
        var out = {}, y = 0, x = 0, below = 0;
        Object.keys(shown).forEach(function (id) { below = Math.max(below, shown[id].y + shown[id].h); });
        ids.forEach(function (id) {
            var p = shown[id] || hidden[id];
            if (columns === 1) out[id] = Object.assign({}, p, { x: 0, y: y, w: 1 });
            else if (shown[id]) { out[id] = Object.assign({}, p); x = p.x + p.w; }
            else { out[id] = Object.assign({}, p, { x: Math.min(x, columns - p.w), y: below }); below += p.h; }
            y += p.h;
        });
        return out;
    }
    /** Le rang, d'un bord à l'autre de la bande, d'une place que `holdHidden` y garde : sa colonne, puis
     *  celles qui attendent dessous avant celle qui les suit. Pure. */
    function acrossRank(place) { return [place.x, place.y ? 0 : 1, place.y]; }
    /** Le RANG d'une brique dans une zone dont la disposition gardée est `kept` (`{id: place}`) : sa place
     *  gardée. Celle que la disposition ne connaît PAS (déclarée après qu'elle a été gardée, ou masquée ce
     *  jour-là) se range par ses VOISINES de déclaration (`declared`, les identifiants dans l'ordre) : juste
     *  derrière la plus proche qui la précède et que la disposition connaît, sinon juste devant la première
     *  qui la suit. Sa place déclarée, elle, est d'une AUTRE disposition : la comparer aux places gardées
     *  mettait « Infos » après « Paramètres » selon les hauteurs du jour (2026-12-25). `across` : en bande.
     *  Null quand la disposition n'en connaît aucune. Se compare terme à terme (`beforeRank`). Pure. */
    function slotRank(id, kept, declared, across) {
        var at = declared.indexOf(id), beside = kept[id] ? id : null, side = 0, i;
        for (i = at - 1; !beside && i >= 0; i--) if (kept[declared[i]]) { beside = declared[i]; side = 1; }
        for (i = at + 1; !beside && i < declared.length; i++) if (kept[declared[i]]) { beside = declared[i]; side = -1; }
        if (!beside) return null;
        var place = kept[beside];
        return (across ? acrossRank(place) : [place.y, place.x, 0]).concat(side, at);
    }
    function beforeRank(a, b) {
        for (var i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] < b[i];
        return false;
    }
    /** Les places `places` de la zone du volet sont-elles celles d'une BANDE ? Lu sur elles : quand il
     *  change de bord, le nouveau est déjà écrit et elles sont encore celles de l'ancien. Pure. */
    function isAcross(places) {
        return Object.keys(places).some(function (id) { return places[id].x > 0 || places[id].w > 1; });
    }
    /** Les briques `places` dans leur ordre : de haut en bas, ou d'un bord à l'autre. Pure. */
    function inOrder(places) {
        var across = isAcross(places), rank = function (id) { return across ? acrossRank(places[id]) : [places[id].y, places[id].x, 0]; };
        return Object.keys(places).sort(function (a, b) {
            a = rank(a); b = rank(b);
            return a[0] - b[0] || a[1] - b[1] || a[2] - b[2];
        });
    }
    /** Les places `places` (`{id: {x, y, w, h, …}}`) de la zone du volet quand elle PASSE à `columns`
     *  colonnes, dans l'ordre `ids` : vers la bande, côte à côte, à parts égales — celles que la page masque
     *  (`hidden(id)`) n'en prennent pas (`holdHidden`) ; vers la colonne, l'une sous l'autre. Le reste d'une
     *  place (`h`, `sized`, `open`, `zone`) la suit. Pure. */
    function turnPanel(places, columns, ids, hidden) {
        ids = ids || inOrder(places);
        var seen = {}, held = {}, equal = {}, shown = ids.filter(function (id) { return !hidden || !hidden(id); });
        shown.forEach(function (id) { equal[id] = 1; });
        var row = columns > 1 ? spread(shown, equal, columns) : {}, part = Math.max(1, Math.round(columns / (shown.length + 1)));
        ids.forEach(function (id) {
            if (equal[id]) seen[id] = Object.assign({}, places[id], { y: 0 }, row[id]);
            else held[id] = Object.assign({}, places[id], { w: part });
        });
        return holdHidden(seen, held, ids, columns);
    }
    /** Les briques `places` forment-elles UNE rangée, en haut de leur zone ? Rend leurs identifiants, de
     *  gauche à droite, ou null. Pure. */
    function oneRow(places) {
        var ids = Object.keys(places);
        return ids.length && ids.every(function (id) { return places[id].y === 0; })
            ? ids.sort(function (a, b) { return places[a].x - places[b].x; }) : null;
    }
    function widthsOf(places, ids) {
        var out = {}, sum = 0;
        ids.forEach(function (id) { sum += out[id] = places[id].w; });
        return { of: out, sum: sum };
    }
    /** La brique `key` REVIENT dans la rangée du volet en bande (`places`, celles qui y sont) avant la brique
     *  `next` ('' : au bout), large de `w` : elle prend le vide, et ce qui lui manque aux autres, à
     *  proportion. `{id: {x, w}}`, la sienne comprise, ou null (plusieurs rangées : la grille la pose).
     *  Pure. */
    function joinRow(places, key, next, w, columns) {
        var ids = oneRow(places);
        if (!ids || ids.length >= columns) return null;
        var now = widthsOf(places, ids), at = next ? ids.indexOf(next) : ids.length, out = {};
        w = Math.max(1, Math.min(w, Math.round(columns / 2)));
        var room = Math.max(ids.length, Math.min(now.sum, columns - w));
        var share = spread(ids, now.of, room), x = 0;
        ids.splice(at < 0 ? ids.length : at, 0, key);
        ids.forEach(function (id) {
            out[id] = { x: x, w: id === key ? Math.min(w, columns - room) : share[id].w };
            x += out[id].w;
        });
        return out;
    }
    /** La brique `key` QUITTE cette rangée (`places`, elle comprise) : pleine, les autres en reprennent la
     *  largeur, à proportion ; sinon rien ne bouge (null). Pure. */
    function leaveRow(places, key, columns) {
        var ids = oneRow(places);
        if (!ids || ids.length < 2 || widthsOf(places, ids).sum !== columns) return null;
        ids.splice(ids.indexOf(key), 1);
        return spread(ids, widthsOf(places, ids).of, columns);
    }
    /** La MÉMOIRE de cette rangée : avec les mêmes briques, elle redevient ce qu'elle était — recalculées à
     *  chaque aller et retour (l'aperçu qui se montre, puis se retire), les parts arrondies dérivaient, et la
     *  largeur réglée avec elles. `turn(places, ids, reckon)` : de la rangée du moment à celle des briques
     *  `ids`, revue ou calculée (`reckon`). Une rangée retouchée entre-temps par un geste oublie les autres. */
    function rowMemory() {
        var seen = {}, laid = '';
        function names(ids) { return ids.slice().sort().join(); }
        function said(row) {
            return Object.keys(row).sort().map(function (id) { return [id, row[id].x, row[id].w].join(':'); }).join();
        }
        function copy(row) {
            var out = {};
            Object.keys(row).forEach(function (id) { out[id] = { x: row[id].x, w: row[id].w }; });
            return out;
        }
        return { turn: function (places, ids, reckon) {
            if (!oneRow(places)) return reckon();
            if (said(places) !== laid) seen = {};
            seen[names(Object.keys(places))] = copy(places);
            var row = seen[names(ids)] ? copy(seen[names(ids)]) : reckon();
            laid = row ? said(row) : '';
            return row;
        } };
    }

    /** La largeur `w` d'un panneau, dite dans une autre zone (`fromPanel`, `toPanel` : la colonne du volet
     *  ou une grille de `columns` colonnes — le centre, le volet en bande) : la colonne n'a qu'une colonne ; venu de lui, il prend au centre
     *  celle d'une colonne de droite, un tiers de la grille. Pure. */
    function widthIn(w, fromPanel, toPanel, columns) {
        return toPanel ? 1 : fromPanel ? Math.max(w, Math.round((columns || COLUMNS) / 3)) : w;
    }
    /** Les colonnes LIBRES du côté `side` (`left`, `right`) de `place` (`{x, y, w, h}`), sur toute sa
     *  hauteur, entre les places `nodes` d'une grille de `columns` colonnes : imbriquées côte à côte, deux
     *  briques y gardent chacune leur largeur (décision de Fabien du 2026-12-22). Pure. */
    function freeColumns(nodes, place, side, columns) {
        var free = 0, step = side === 'left' ? -1 : 1;
        var level = nodes.filter(function (n) { return n.y < place.y + place.h && n.y + n.h > place.y; });
        for (var c = side === 'left' ? place.x - 1 : place.x + place.w; c >= 0 && c < columns; c += step) {
            if (level.some(function (n) { return n.x <= c && c < n.x + n.w; })) break;
            free++;
        }
        return free;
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
            if (n.tabs) return 't(' + n.tabs.map(tabNode).map(key).join(',') + ')';
            if (n.nest) return 'n(' + key(nestShape(n.nest)) + ')';     // sa forme, sans ses poids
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
        if (node.tabs) return 'tabs(' + node.tabs.map(tabNode).map(show).join(',') + ')';
        if (node.nest) return 'nest(' + show(nestShape(node.nest)) + ')';
        var dir = node.rows ? 'rows' : 'columns';
        return dir + '(' + node[dir].map(show).join(',') + ')';
    }

    /** Le CONTRAT d'un moteur d'agencement : ce que l'objet que rend `create(opts)` offre, quel que
     *  soit le moteur — monter, LIRE (`describe` ; `kept` : ce qu'il garde, au format gardé ;
     *  `places` : les places montrées, au même vocabulaire),
     *  figer, revenir au défaut, la palette, et les GESTES par leur nom :
     *    move(id, {zone, x, y, w?, h?})   placer une brique (son panneau) à une case — le glisser ;
     *                                      épinglée, elle revient dans la page, à cette case ;
     *    resize(id, {w?, h?, edge?, alone?})   retailler, disposition figée aussi (2026-12-24, `NEEDS`) — un volet aussi (`SIDE_PANELS` : `w` en px, `h` en
     *                                      px s'il est en haut ou en bas) : en largeur, par son bord `edge`
     *                                      ('e', ou 'w'), les voisines jointes suivent, sauf `alone`
     *                                      (Maj) ; épinglée, sa ligne — les poignées ; `h: 'content'`
     *                                      (2026-12-23) lui rend la hauteur de son contenu — le
     *                                      double-clic sur sa poignée ;
     *    resizePart(id, {w?, h?, edge?})   retailler une PART dans sa brique composée (2026-12-23), la
     *                                      frontière de deux sœurs : `w` colonnes, `h` rangées ou
     *                                      `'content'` ; `id`, une LISTE : une sous-composition ;
     *    insert(id, left, right)           insérer entre deux panneaux joints (2026-12-22) — côte à côte,
     *                                      ou l'un sous l'autre (`left` au-dessus, 2026-12-23) ; l'un des
     *                                      deux vide : tout en haut, ou tout en bas, de leur colonne ;
     *    nest(id, into, side?) / unnest(id) imbriquer (du côté `side` de la brique `into`, dessous
     *                                      sinon — dans un groupe d'onglets, en l'onglet de `into`) ;
     *                                      `into`, une LISTE de briques : la brique MÈRE qu'elles
     *                                      forment, le panneau entier comme un de ses niveaux ;
     *                                      sortir d'UN niveau : de sa composition, sinon de ses onglets ;
     *                                      une LISTE : la sous-composition de ces briques, d'un bloc ;
     *    rename(id, title)                 nommer le groupe imbriqué que ces briques forment (2026-12-29) — une
     *                                      seule : le plus proche qui la porte ; '' : lui retirer ce nom ;
     *    shift(id, delta)                  la ranger parmi ses sœurs (-1 : avant, 1 : après) ;
     *    superpose(into, id, index?)       superposer en onglet, à la place `index` (2026-12-21) : à un
     *                                      panneau ou un onglet, par sa tête ; à une brique d'une
     *                                      composition, dedans ; à une part, une LISTE (2026-12-23) ; à un
     *                                      VOLET, en onglet du sien — l'autre volet aussi (2026-12-25) ;
     *    showTab(id)                       l'onglet qui porte `id` au premier plan ; ici comme dessous, une
     *                                      LISTE désigne l'onglet que ces briques forment ; en onglet d'un
     *                                      volet aussi, et le nom d'un volet le montre lui-même (2026-12-25) ;
     *    reorderTab(id, index)             l'onglet qui porte `id` à la place `index` de son groupe ;
     *    leaveTab(id)                      sortir de son groupe l'onglet qui porte `id`, ENTIER —
     *                                      avec sa composition (2026-12-22) ;
     *    pin(id, bord, à côté de?, avant?) épingler à un bord ('' : revenir dans la page) — un volet aussi
     *                                      (2026-12-24 ; '' : son bord à lui ; au bord de l'autre, il se range
     *                                      contre lui, 2026-12-25). Le bord `left_panel` ou
     *                                      `right_panel` : en onglet de ce volet (2026-12-25) ;
     *    collapse(id) / expand(id)         replier la brique à son titre, la déplier (2026-12-23) ;
     *                                      une LISTE : toutes ;
     *    setOpacity(id, valeur)            l'opacité de son cadre et de son fond, cadenas fermé, 0 à 100 (2026-12-31) ;
     *                                      `null` : son défaut ; une LISTE : toutes ;
     *    orderSections(id, clés)           l'ordre de ses sections (2026-12-31) ; `null` : celui de la page ;
     *    remove(id) / putBack(id) / add(slot)   retirer, remettre, ajouter ;
     *    openWindow(id) / closeWindow(id)  une autre fenêtre — un volet aussi (2026-12-25).
     *  Un geste vaut pour le PANNEAU de la brique. Tirer une PART — un onglet, une fille — se dit en
     *  deux gestes, ceux que fait le glisser : la sortir (`leaveTab`, `unnest`), puis la poser.
     *  Ce qu'il manque à un moteur se lit par `missing(moteur)` (une garde le liste). */
    var CONTRACT = ['build', 'describe', 'kept', 'places', 'frozen', 'setFrozen', 'reset', 'saved', 'setShown',
                    'bricks', 'putBack', 'add', 'dragIn', 'elementOf', 'move', 'nest', 'unnest', 'pin',
                    'remove', 'openWindow', 'closeWindow', 'superpose', 'showTab', 'leaveTab',
                    'resize', 'resizePart', 'insert', 'shift', 'reorderTab', 'collapse', 'expand', 'rename', 'setOpacity', 'orderSections'];
    function missing(layout) {
        return CONTRACT.filter(function (name) { return !layout || typeof layout[name] !== 'function'; });
    }

    /** Ce qu'une brique PERMET (2026-12-16, proposé par Fabien le 15/12) : chaque geste nommé, et
     *  le réglage de la brique qui peut le refuser. Déclarés au registre (`surfaces.UIBrick`,
     *  oui par défaut), portés par l'emplacement quand ils disent non (`brick_limits`). Retirer
     *  demande `removable` ; retailler, `resizable` ; placer, imbriquer — la brique comme le panneau qui
     *  la reçoit —, désimbriquer, épingler, ouvrir dans une autre fenêtre demandent `movable` ; et
     *  l'épingle, que la brique ne la refuse pas (`dockable`). */
    var GATES = { remove: ['removable'], move: ['movable'], nest: ['movable'], unnest: ['movable'],
                  pin: ['movable', 'dockable'], openWindow: ['movable', 'dockable'], superpose: ['movable'],
                  leaveTab: ['movable'], resize: ['resizable'], resizePart: ['resizable'], insert: ['movable'],
                  shift: ['movable'], reorderTab: ['movable'], rename: ['movable'] };
    /** La brique d'emplacement `slot` permet-elle `gesture` ? Un moteur le lit pour montrer ou
     *  non la croix, la poignée, l'épingle ; `adopt` le fait respecter aux gestes nommés. */
    function allows(slot, gesture) {
        return !slot || (GATES[gesture] || []).every(function (flag) { return slot[flag] !== false; });
    }
    // ── Ce que la PAGE permet (décision de Fabien du 2026-12-24 : « différents niveaux de manipulation des
    // briques UI », pas « tout ou rien ») : une échelle, où chaque niveau permet aussi ceux d'avant. La page
    // dit le sien, disposition FIGÉE (`locked`) et modifiable (`open`) : c'est le serveur qui les calcule
    // de sa déclaration (`surfaces.arranging`). Dans WAMA, figée, on RETAILLE toujours ; le cadenas ouvre le
    // reste. `none` : une application finie, dont personne ne range l'interface.
    var LEVELS = ['none', 'resize', 'move', 'all'];
    /** Quand la page n'en dit rien (`surfaces.LOCKED_LEVEL`, une garde les compare). */
    var ARRANGING = { locked: 'resize', open: 'all' };
    /** Le niveau que demande chaque geste ; ranger (`move`) pour celui qui n'est pas dit. Rendre la page à
     *  son défaut n'y range rien : permis dès qu'on y retaille, donc sans ouvrir le cadenas (2026-12-27). */
    var NEEDS = { resize: 'resize', resizePart: 'resize', reset: 'resize', setOpacity: 'resize',
                  remove: 'all', putBack: 'all', add: 'all', dragIn: 'all' };
    /** Le niveau de la disposition `layout` en ce moment. Pure. */
    function levelOf(layout) {
        var said = (layout && layout.arranging) || ARRANGING;
        return said[layout && layout.frozen ? 'locked' : 'open'] || ARRANGING.open;
    }
    /** La disposition `layout` permet-elle `gesture` en ce moment ? LA question que posent les poignées, les
     *  titres, les menus et les gestes nommés, quel que soit le moteur. Pure. */
    function may(layout, gesture) {
        return LEVELS.indexOf(levelOf(layout)) >= LEVELS.indexOf(NEEDS[gesture] || 'move');
    }
    /** Ce que la brique d'emplacement `slot` déclare au registre, tel que la liste d'un moteur
     *  (`bricks()`) le dit : ses réglages et sa nature de hauteur — UNE écriture pour tous les
     *  moteurs (revérification du 2026-12-16 — chaque moteur les recopiait, et la maquette dockview
     *  les avait oubliés). */
    function limitsOf(slot) {
        return { removable: allows(slot, 'remove'), movable: allows(slot, 'move'), resizable: allows(slot, 'resize'),
                 dockable: !slot || slot.dockable !== false, height: heightOf(slot) };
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
     *  dans la zone `zone` d'une fenêtre haute de `viewport` : dans la colonne d'un VOLET (`SIDE_ZONES`),
     *  qui défile d'un seul tenant, sa taille utile pour une `fill` ou une `scroll` — au-delà son
     *  corps défile —, et aucune borne pour une `content`, qui s'y déroule entière (pas de
     *  défilement dans un défilement, Fabien, 2026-10-31). Hors du volet : aucune borne ici. Pure. */
    function fitLimit(slot, zone, viewport) {
        if (!SIDE_ZONES[zone] || heightOf(slot) === 'content') return Infinity;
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
        if (SIDE_ZONES[zone]) return true;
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

    // ── La HAUTEUR dans une brique COMPOSÉE (4.2b, `WAMA_VOLETS §3-ter` ; règle acceptée par Fabien le
    // 2026-12-21, précisée le 22, écrite le 23). Dans une composition, chaque brique DEMANDE la hauteur
    // qu'elle aurait seule (`askOf`). L'une sous l'autre, les demandes s'additionnent ; côte à côte, la
    // plus grande l'emporte, sans dépasser la hauteur de la fenêtre : au-delà, seule la brique au long
    // contenu défile en elle-même, la courte reste entière. Quand la place manque (un panneau réglé à
    // la main, une ligne épinglée), les courtes gardent leur contenu d'abord, les longues se partagent
    // le reste (`pour`) — la mère ne fait jamais défiler le contenu d'une fille hors de vue.
    //
    // `view`, ce que le moteur mesure, le même objet pour toutes :
    //    look(id)    `{height, ask, head, collapsed}` : la nature de la brique, ce qu'elle demande et la
    //                hauteur de son titre, en px ; null, elle ne montre rien ; `ask` null, elle ne demande
    //                rien (réduite dans la largeur) ; `collapsed`, REPLIÉE : elle demande son titre, une
    //                hauteur réglée à la main l'attend ;
    //    px(rows)    la hauteur en px de `rows` rangées ;
    //    bar         la hauteur, en px, de la barre d'un groupe d'onglets ;
    //    title       celle du titre d'une brique mère (`name`) ;
    //    limit       la hauteur de la fenêtre, en px.
    function viewed(view) {
        view = view || {};
        return { look: view.look || function () { return { height: 'fill', ask: null }; },
                 px: view.px || function (rows) { return rows * ROW_HEIGHT; }, bar: view.bar || 0,
                 title: view.title || 0,
                 limit: view.limit > 0 ? view.limit : Infinity };
    }
    /** Ce que demande, en px, la brique d'emplacement `slot` posée dans `zone`, dont le contenu mesure
     *  `natural` px avec son titre — la hauteur qu'elle aurait SEULE (`follows`, `fitLimit`,
     *  `floorOf`) : au volet, son contenu, borné par sa nature ; au centre, la hauteur que la page lui
     *  déclare (`declared`, en px) tient, plancher d'une `content` ; sans elle, son contenu — sa taille
     *  utile pour une `fill`, dont le contenu n'a pas de hauteur à lui. Pure. */
    function askOf(slot, zone, natural, declared, viewport) {
        if (SIDE_ZONES[zone]) return Math.min(natural, fitLimit(slot, zone, viewport));
        if (heightOf(slot) === 'content' || (slot && slot.fit)) return Math.max(natural, declared || 0);
        return declared || (heightOf(slot) === 'fill' ? (viewport || 800) * USEFUL_SHARE : natural);
    }
    function isShownPart(part, view) {
        return nestIds(part).some(function (id) { return !!view.look(id); });
    }
    /** La part est-elle REPLIÉE — toutes les briques qu'elle montre à leur titre (`folds`) ? Pure. */
    function isCollapsedPart(part, view) {
        var ids = visibleIds(part, function (id) { return !!view.look(id); });
        return ids.length > 0 && ids.every(function (id) { return !!view.look(id).collapsed; });
    }
    /** La hauteur, en rangées, réglée À LA MAIN d'une part ; 0 sans elle, ou tant qu'elle est repliée. */
    function heldRows(part, view) { return part.h > 0 && !isCollapsedPart(part, view) ? part.h : 0; }
    /** L'onglet montré du groupe `part`, d'après ce que le moteur montre. */
    function frontOf(part, view) { return frontTab(part, function (id) { return !!view.look(id); }); }
    /** La NATURE d'une part de composition, celle de ses briques — l'onglet montré d'un groupe : une
     *  `fill` et elle remplit la place qu'on lui laisse, toutes `content` et elle est leur contenu, sinon
     *  elle défile (règle du 2026-12-21). `chosen` : une part dont la hauteur est choisie à la main ne remplit plus. Pure. */
    function natureOf(part, view, chosen) {
        var kinds = [];
        (function walk(node) {
            if (!isShownPart(node, view)) return;
            if (chosen && heldRows(node, view)) kinds.push('content');
            else if (node.tabs) walk(frontOf(node, view));
            else if (node.brick === undefined) node[nestDir(node)].forEach(walk);
            else if (view.look(node.brick).ask !== null) kinds.push(view.look(node.brick).height);
        })(part);
        if (kinds.indexOf('fill') >= 0) return 'fill';
        return kinds.indexOf('scroll') >= 0 ? 'scroll' : 'content';
    }
    /** La hauteur, en px, que demande la composition `tree` ; 0 si elle ne demande rien. Pure. */
    function nestAsk(tree, view) {
        view = viewed(view);
        return (function ask(part) {
            if (!isShownPart(part, view)) return 0;
            if (heldRows(part, view)) return view.px(part.h);
            if (part.brick !== undefined) return view.look(part.brick).ask || 0;
            // En onglets : celle de l'onglet montré, sous leur barre.
            if (part.tabs) return view.bar + ask(frontOf(part, view));
            // L'une sous l'autre : leur somme, et le filet qui les sépare.
            if (part.rows) {
                return part.rows.reduce(function (sum, kid, i) {
                    return sum + (isShownPart(kid, view) ? ask(kid) + (i ? 1 : 0) : 0);
                }, titled(part) ? view.title : 0);
            }
            // Côte à côte : la plus haute, bornée à la fenêtre — sauf une hauteur choisie à la main.
            return part.columns.reduce(function (most, kid) {
                return Math.max(most, heldRows(kid, view) ? ask(kid) : Math.min(view.limit, ask(kid)));
            }, 0);
        })(tree);
    }
    /** Répartit `height` px entre des parts `[{ask, weight}]` : à chacune ce qu'elle demande, les plus
     *  petites d'abord ; ce qui manque se partage entre celles qui demandent plus (`Infinity` : tout ce
     *  qu'il y a), à leur poids. Rend `{px, left}` — `left`, ce que personne n'a demandé. Pure. */
    function pour(parts, height) {
        var px = parts.map(function () { return 0; }), left = Math.max(0, height);
        var open = parts.map(function (_, i) { return i; });
        while (open.length) {
            var total = open.reduce(function (s, i) { return s + parts[i].weight; }, 0), level = left / total;
            var full = open.filter(function (i) { return parts[i].ask <= level * parts[i].weight; });
            if (!full.length) {
                open.forEach(function (i) { px[i] = level * parts[i].weight; });
                return { px: px, left: 0 };
            }
            full.forEach(function (i) { px[i] = parts[i].ask; left -= px[i]; });
            open = open.filter(function (i) { return full.indexOf(i) < 0; });
        }
        return { px: px, left: Math.max(0, left) };
    }
    /** La hauteur, en px, de chaque part de `tree` haute de `height` : `{chemin: px}` (les chemins de
     *  `fillNest`, « 0.1 » ; '' : elle-même). Des parts qui remplissent prennent, à leur poids, ce que
     *  les autres laissent ; sans elles, une place en trop va à celles qui défilent, sinon à la
     *  dernière. Pure. */
    function sharesOf(tree, height, view) {
        if (Array.isArray(tree)) tree = nestOfPile(tree);
        view = viewed(view);
        var out = {};
        (function walk(part, path, mine) {
            out[path.join('.')] = mine;
            if (part.brick !== undefined) return;
            if (part.tabs) {
                part.tabs.forEach(function (tab, i) {
                    walk(tab, path.concat(i), tab === frontOf(part, view) ? Math.max(0, mine - view.bar) : 0);
                });
                return;
            }
            var kids = part[nestDir(part)], shown = kids.map(function (kid) { return isShownPart(kid, view); });
            var px = kids.map(function (_, i) { return shown[i] ? mine : 0; });
            if (part.rows) {
                var on = kids.map(function (_, i) { return i; }).filter(function (i) { return shown[i]; });
                var room = mine - (titled(part) ? view.title : 0) - Math.max(0, on.length - 1);
                // Une hauteur choisie à la main passe d'abord, tant que chaque autre garde son titre.
                var chosen = on.filter(function (i) { return heldRows(kids[i], view) > 0; });
                var rest = on.filter(function (i) { return chosen.indexOf(i) < 0; });
                var first = pour(chosen.map(function (i) { return { ask: nestAsk(kids[i], view), weight: 1 }; }),
                                 room - rest.length * LEGACY_ROW_HEIGHT);
                chosen.forEach(function (i, n) { px[i] = first.px[n]; room -= px[i]; });
                var asks = rest.map(function (i) {
                    var free = natureOf(kids[i], view, true) === 'fill' || !nestAsk(kids[i], view);
                    return { ask: free ? Infinity : nestAsk(kids[i], view), weight: free ? weightOf(kids[i]) : 1 };
                });
                // Les poids ne comptent qu'entre celles qui remplissent : à elles toutes, un poids moyen de 1.
                var free = asks.filter(function (a) { return a.ask === Infinity; });
                var mean = free.reduce(function (s, a) { return s + a.weight; }, 0) / (free.length || 1);
                free.forEach(function (a) { a.weight /= mean; });
                // Assez de place pour tout ce qui se demande : chacune son contenu entier, puis celles qui
                // remplissent se partagent le reste ; à l'étroit, une longue le leur dispute.
                var need = rest.reduce(function (s, i) { return s + nestAsk(kids[i], view); }, 0), whole = room + 1 >= need;
                rest.forEach(function (i, n) {
                    if (!whole || asks[n].ask === Infinity) return;
                    px[i] = asks[n].ask;
                    room -= px[i];
                });
                var wait = rest.filter(function (_, n) { return !whole || asks[n].ask === Infinity; });
                var got = pour(asks.filter(function (a) { return !whole || a.ask === Infinity; }), room);
                wait.forEach(function (i, n) { px[i] = got.px[n]; });
                // Jamais à une part repliée, tant qu'une autre peut la prendre.
                var opened = function (list) { return list.filter(function (i) { return !isCollapsedPart(kids[i], view); }); };
                var mayTake = opened(rest).length ? opened(rest) : opened(on).length ? opened(on) : on;
                var takers = mayTake.filter(function (i) { return natureOf(kids[i], view, false) !== 'content'; });
                if (!takers.length) takers = mayTake.slice(-1);
                takers.forEach(function (i) { px[i] += got.left / takers.length; });
            }
            kids.forEach(function (kid, i) { walk(kid, path.concat(i), px[i]); });
        })(tree, [], height);
        return out;
    }

    // ── RÉDUIRE en bande (B17, marche 2 de l'ordre du 2026-12-19 ; Fabien, 2026-12-13 : « comme
    // dans Ableton Live, une brique UI trop réduite devient une sorte d'onglet qui porte juste son
    // titre » — il y tient). Sous sa taille MINIMALE, une brique ne montre plus que sa barre de
    // titre : son corps se masque, la place qu'elle ne prend plus va à ses sœurs (brique composée) ; on
    // l'agrandit, elle se rouvre. La HAUTEUR d'abord (`WAMA_VOLETS §3-ter`, « la hauteur
    // d'abord ») : la bande est horizontale. Rien ne se garde de plus — la réduction se LIT de la
    // taille, que la disposition garde déjà.
    /** Le minimum, en px : 46 px n'ont la place que du titre, 92 px celle du titre et d'une ligne de
     *  corps (le transport, mesuré : 46 px de corps) ; la frontière passe entre les deux. Écrit en
     *  rangées (1,5 rangée de 46 px) jusqu'au 2026-12-21 : les rangées de 11,5 px l'auraient divisé
     *  par quatre — c'est une taille de LECTURE, pas une unité de la grille. */
    var MIN_SIZE = 69;
    /** La brique, haute de `height` px, se RÉDUIT-ELLE en bande ? Jamais celle qui suit son contenu
     *  (`follows`) : sa hauteur EST son contenu (la barre d'une file tient sur une ligne). `head`, la
     *  hauteur de son titre : quand ses outils le font passer sur plusieurs lignes, le minimum grandit
     *  d'autant — à 74 px, un titre de 73 laissait 1 px de corps (mesuré, 2026-12-23). Pure. */
    function reduces(height, follows, head) {
        return !follows && height > 0 && height < Math.max(MIN_SIZE, (head || 0) + MIN_SIZE - LEGACY_ROW_HEIGHT);
    }
    /** Les briques RÉDUITES d'une brique composée haute de `height` px (`tree`, une composition ;
     *  une ancienne pile `[{id, h}]` se lit en `rows`) — d'après la hauteur que chacune RECEVRAIT
     *  (`sharesOf`), pas sa taille du moment, que la réduction change (la bande rend sa place aux
     *  autres), et celles qu'on a REPLIÉES. Jamais celle qui reçoit tout ce qu'elle demande : sa hauteur EST son contenu. `view` :
     *  ce que le moteur mesure (`look`) ; sans lui, chacune à son poids. Rend la liste des ids réduits,
     *  dans l'ordre de lecture. Pure. */
    function bandsOf(tree, height, view) {
        if (Array.isArray(tree)) tree = nestOfPile(tree);
        view = viewed(view);
        var shares = sharesOf(tree, height, view), out = [];
        (function walk(part, path) {
            if (part.brick === undefined) {
                part[nestDir(part)].forEach(function (kid, i) { walk(kid, path.concat(i)); });
                return;
            }
            var is = view.look(part.brick), px = shares[path.join('.')];
            if (is && (is.collapsed || reduces(px, is.ask !== null && is.ask <= px + 1, is.head))) out.push(part.brick);
        })(tree, []);
        return out;
    }
    /** Les SOUS-COMPOSITIONS de `tree` dont toutes les briques sont réduites (`reduced`, la liste
     *  des ids réduits) : leurs chemins (`data-nest-path`, indices joints par « . »), jamais la
     *  racine. Une telle sous-composition se replie à leurs titres, qui restent visibles (décision
     *  de Fabien du 2026-12-22 : « il faut toujours laisser les onglets de ses filles repliées
     *  visibles »), et rend sa place à ses sœurs, comme une brique réduite. D'un groupe d'onglets, seul
     *  l'ouvert compte. Pure. */
    function collapsedOf(tree, reduced) {
        if (Array.isArray(tree)) tree = nestOfPile(tree);
        var out = [], down = {};
        (reduced || []).forEach(function (id) { down[id] = true; });
        (function walk(part, path) {
            if (!part || part.brick !== undefined) return;
            var ids = visibleIds(part, function () { return true; });
            if (path.length && ids.length && ids.every(function (id) { return down[id]; })) out.push(path.join('.'));
            (part[nestDir(part)] || []).forEach(function (kid, i) { walk(kid, path.concat(i)); });
        })(tree, []);
        return out;
    }
    /** Les briques ÉTROITES d'une brique composée large de `width` px : celles dont la part de la
     *  largeur passe sous le minimum (`narrows`) — des parts côte à côte. Pure. */
    function narrowsOf(tree, width) {
        if (Array.isArray(tree)) tree = nestOfPile(tree);
        return nestIds(tree).filter(function (id) { return narrows(width * nestShare(tree, id).w); });
    }
    /** La brique, large de `width` px, se réduit-elle en bande dans la LARGEUR (B17, marche 2,
     *  2026-12-20 — permise par la grille de 48 colonnes) ?
     *  Le MÊME minimum que la hauteur (`MIN_SIZE`, 69 px) : une brique a une taille
     *  minimale, quel que soit le sens. Réduite, elle ne montre que son titre, écrit à la VERTICALE
     *  (la bande d'Ableton) ; dans une brique composée, chacune selon sa part (`narrowsOf`).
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
    /** Les frontières jointes de `places` (`{id: {x, y, w, h}}`, une même zone). Deux briques bout à
     *  bout dans la largeur qui se recouvrent en hauteur : `{left, right, x, y, h}`, `x` la colonne de la
     *  frontière, `y`/`h` la hauteur qu'elles partagent. L'une SOUS l'autre (2026-12-23 — le corps d'une
     *  brique IMBRIQUE, passer avant ou après elle se vise donc entre deux) : `{left, right, x, y, w}`,
     *  `left` celle du dessus, `x`/`w` les colonnes qu'elles partagent ; `left` vide, tout en haut de la
     *  zone ; `right` vide, sous la dernière d'une colonne. `skip` : une brique qui n'y compte pas (celle
     *  qu'on glisse). Pure. */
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
        ids.forEach(function (a) {
            var A = places[a], under = 0;
            Object.keys(places).forEach(function (b) {
                var B = places[b];
                if (a === b || !B || B.y < A.y + A.h || B.x >= A.x + A.w || A.x >= B.x + B.w) return;
                under += 1;
                if (b === String(skip) || !joinedBy(A, B, 's')) return;
                var x = Math.max(A.x, B.x);
                out.push({ left: a, right: b, x: x, y: B.y, w: Math.min(A.x + A.w, B.x + B.w) - x });
            });
            if (!A.y) out.push({ left: '', right: a, x: A.x, y: 0, w: A.w });
            if (!under) out.push({ left: a, right: '', x: A.x, y: A.y + A.h, w: A.w });
        });
        return out;
    }
    /** La brique de place `own` lâchée sur la frontière `seam` (`seams`) : elle prend la place
     *  entre les deux, sur la hauteur qu'elles partagent ; sa largeur, la sienne, au plus un TIERS
     *  de la leur (la grille en garde la finesse : trois briques égales au plus large) ; chacune la
     *  donne au prorata de sa largeur et garde au moins `opts.min` (1) colonne. Une brique que
     *  `opts.fixed(id)` dit fixe ne cède rien : l'insertion n'a pas lieu (null), comme lorsque la
     *  place manque. Rend `{place, moves: {voisine: place}}`.
     *  Entre deux briques l'une SOUS l'autre, personne ne cède rien : elle garde sa hauteur, prend les
     *  colonnes qu'elles partagent, et ce qui est plus bas descend d'autant (la grille le remonte
     *  ailleurs). Chacune y retrouve sa place du début : le moteur les a bougées pendant le survol. Pure. */
    function insertAt(places, seam, own, opts) {
        opts = opts || {};
        if (seam.w) {
            var h = Math.max(1, (own && own.h) || 1), shifted = {};
            Object.keys(places).forEach(function (id) {
                if (id === String(opts.skip) || !places[id]) return;
                shifted[id] = { x: places[id].x, y: places[id].y + (places[id].y >= seam.y ? h : 0) };
            });
            return { place: { x: seam.x, y: seam.y, w: seam.w, h: h }, moves: shifted };
        }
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
    /** Pose les `places` (`{id: place}`, sans recouvrement entre elles) d'un bloc, par `put(id, place)` :
     *  d'abord toutes au loin, puis chacune à la sienne — sinon la première posée en écarterait une autre,
     *  qui en écarterait une troisième, déjà à sa place. À jouer dans un `batchUpdate`. */
    function putAll(places, put) {
        var FAR = 10000;
        [FAR, 0].forEach(function (off) {
            Object.keys(places).forEach(function (id) {
                put(id, Object.assign({}, places[id], { y: places[id].y + off }));
            });
        });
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
                var ids = [].concat(id, name === 'nest' || name === 'superpose' ? other : []);
                var refused = ids.some(function (one) {
                    return rows.some(function (row) { return row.id === one && !allows(row, name); });
                });
                return refused ? false : gesture.apply(layout, arguments);
            };
        });
        return layout;
    }

    /** Ce que la disposition gardée dit des briques que CETTE page ne porte pas (2026-12-24) — `{slots,
     *  nests, tabs}`. Plusieurs pages partagent une disposition sans montrer les mêmes briques (les pages de
     *  compte n'ont pas de volet droit) : ces places repartent telles quelles, sinon un geste ici rangeait
     *  l'autre page. Une composition qui mêle les deux n'en garde que ses briques absentes. */
    function elsewhere(stored, known) {
        var absent = {}, slots = {}, lone = {}, all = [].concat(
            Object.keys(stored.slots || {}), [].concat.apply([], Object.keys(stored.nests || {}).map(function (head) {
                return nestIds(nestRoot(stored.nests[head]));      // une forme illisible s'écarte (`nestTidy`)
            })), [].concat.apply([], Object.keys(stored.tabs || {}).map(function (key) {
                return (stored.tabs[key] || {}).ids || [];
            })));
        all.forEach(function (id) { if (!known[id]) absent[id] = true; });
        Object.keys(stored.slots || {}).forEach(function (id) { if (absent[id]) slots[id] = stored.slots[id]; });
        var nests = cleanNests(stored.nests, absent, null, lone);
        return { slots: slots, nests: nests, tabs: cleanTabs(stored.tabs, absent, nests, lone) };
    }

    /** Le volet GAUCHE en briques (2026-12-24) — les sections de l'explorateur, les mêmes sur toute page :
     *  ce qu'une page passe au moteur, qu'elle soit d'app ou d'édition. `slots` : les emplacements déclarés
     *  (ceux de la zone `left` sont lus). `{root, slots, mount(rec), follow(layout, asleep)}` ; null sans
     *  explorateur (la page le masque, un visiteur n'a pas d'arbre). `asleep` : une page JAMAIS disposée ne
     *  change pas — ses briques attendent, masquées, et les sections restent où le gabarit les met,
     *  jusqu'à ce que la disposition soit rendue modifiable (`wake`). Une brique réunit tout ce que le
     *  gabarit marque de sa clé, dans l'arbre lui-même (`[data-wama-panel-body]`), que le volet fait
     *  défiler ; la recherche et le titre du volet n'en sont pas. */
    function explorerBricks(slots) {
        var explorer = document.getElementById('filemanager-sidebar');
        var body = explorer && explorer.querySelector('[data-wama-panel-body]');
        if (!body) return null;
        var pieces = {};
        var found = (slots || []).filter(function (slot) {
            if (slot.zone !== 'left') return false;
            var parts = Array.prototype.slice.call(explorer.querySelectorAll('[data-wama-brick="' + slot.kind + '"]'));
            if (parts.length) pieces[slot.id] = parts;
            return parts.length > 0;
        });
        if (!found.length) return null;
        var column = document.createElement('div');
        column.className = 'grid-stack wama-surface-panel wama-panel-column';
        column.dataset.zone = 'left';
        body.insertBefore(column, body.firstChild);
        var bodies = {}, awake = false, mothers = {};
        Array.prototype.forEach.call(explorer.querySelectorAll('[data-wama-mother]'), function (el) {
            mothers[el.dataset.wamaMother] = el;
        });
        function shown(id) {
            return awake && pieces[id].some(function (el) { return getComputedStyle(el).display !== 'none'; });
        }
        return {
            root: column, slots: found,
            /** Monte la brique `rec` si elle est de l'explorateur ; rend si elle l'était. */
            mount: function (rec) {
                var parts = pieces[rec.slot.id];
                if (!parts) return false;
                var wrap = document.createElement('div');
                wrap.className = 'wama-panel-body';
                rec.body.appendChild(wrap);
                bodies[rec.slot.id] = wrap;
                return true;
            },
            /** Le titre que le gabarit montre déjà pour la brique mère `name` (`data-wama-mother`) : une fois les
             *  sections dans leurs briques, le moteur le met en tête de la composition. */
            motherTitle: function (name) { return awake && mothers[name] || null; },
            /** Une brique de plusieurs pièces est montrée tant que l'une d'elles l'est (la recherche en retire). */
            follow: function (layout, asleep) {
                this.layout = layout;
                if (!asleep) this.wake();
                found.forEach(function (slot) {
                    var follow = function () { layout.setShown(slot.id, shown(slot.id)); };
                    follow();
                    pieces[slot.id].forEach(function (el) {
                        new MutationObserver(follow).observe(el, {
                            attributes: true, attributeFilter: ['style', 'hidden', 'class'] });
                    });
                });
            },
            /** Les sections qu'on retaille tant qu'elles n'y sont pas encore (`wama-edge-grip.js`) : le bas de
             *  la dernière pièce montrée de chacune. */
            loose: function () {
                return awake ? [] : found.filter(function (slot) { return !slot.dock; }).map(function (slot) {
                    var seen = pieces[slot.id].filter(function (el) { return el.offsetHeight > 0; });
                    return { id: slot.id, el: seen[seen.length - 1], sides: ['s'] };
                });
            },
            /** Les sections entrent dans leurs briques ; sans effet la seconde fois. */
            wake: function () {
                if (awake || !this.layout) return;
                awake = true;
                explorer.classList.add('is-bricks');
                found.forEach(function (slot) {
                    pieces[slot.id].forEach(function (el) { bodies[slot.id].appendChild(el); });
                });
                Object.keys(mothers).forEach(function (name) { mothers[name].remove(); });
                var layout = this.layout;
                found.forEach(function (slot) { layout.setShown(slot.id, shown(slot.id)); });
                if (layout.retitle) layout.retitle();
            },
        };
    }

    // La disposition de la PAGE : chaque moteur s'y déclare à sa création (`adopt`) ; une garde ou
    // un geste commun la trouve là, quel que soit le moteur.
    var current = null;

    global.WamaLayout = {
        explorerBricks: explorerBricks, elsewhere: elsewhere,
        SIDE_PANELS: SIDE_PANELS, SIDE_PANEL_WIDTHS: SIDE_PANEL_WIDTHS, SIDE_PANEL_HEIGHTS: SIDE_PANEL_HEIGHTS,
        sizeSidePanel: sizeSidePanel, pinSidePanel: pinSidePanel, sidePanelEdge: sidePanelEdge, sideHost: sideHost, innerSidePanel: innerSidePanel, frontSidePanel: frontSidePanel, settleFronts: settleFronts,
        SIDE_ZONES: SIDE_ZONES, zoneIn: zoneIn, panelColumns: panelColumns, inPanel: inPanel, turnPanel: turnPanel, holdHidden: holdHidden, acrossRank: acrossRank, slotRank: slotRank, beforeRank: beforeRank, isAcross: isAcross, joinRow: joinRow, leaveRow: leaveRow, rowMemory: rowMemory, fromPanel: fromPanel,
        treeOf: treeOf, firstLeaf: firstLeaf, leaves: leaves,
        normalize: normalize, bricksOf: bricksOf, prune: prune, leafOf: leafOf,
        contentOf: contentOf, panelOf: panelOf,
        fromPlaces: fromPlaces, fromColumn: fromColumn, fromDock: fromDock, same: same, show: show,
        fromStored: fromStored, toStored: toStored, COLUMNS: COLUMNS, LEGACY_COLUMNS: LEGACY_COLUMNS,
        inColumns: inColumns,
        CONTRACT: CONTRACT, missing: missing, GATES: GATES, allows: allows, limitsOf: limitsOf,
        LEVELS: LEVELS, ARRANGING: ARRANGING, NEEDS: NEEDS, levelOf: levelOf, may: may,
        HEIGHTS: HEIGHTS, USEFUL_SHARE: USEFUL_SHARE, heightOf: heightOf, fitLimit: fitLimit,
        follows: follows, floorOf: floorOf, seams: seams, insertAt: insertAt, putAll: putAll, DETACH_KEY: DETACH_KEY, detaching: detaching, MIN_SIZE: MIN_SIZE, ROW_HEIGHT: ROW_HEIGHT, LEGACY_ROW_HEIGHT: LEGACY_ROW_HEIGHT, inRows: inRows, reduces: reduces, bandsOf: bandsOf, collapsedOf: collapsedOf,
        narrows: narrows,
        joinedBy: joinedBy, joints: joints,
        docks: Docks, homeDocks: homeDocks, edges: edges, edgeNodes: edgeNodes, sideNodes: sideNodes, isSide: isSide, menuAt: menuAt,
        nests: nests, nestIds: nestIds, titled: titled, cleanTitle: cleanTitle, nestNamed: nestNamed, nestTidy: nestTidy, nestRoot: nestRoot, nestPut: nestPut, nestAt: nestAt, nestFind: nestFind, levelAt: levelAt, nextAim: nextAim,
        nestPathOf: nestPathOf, nestPartAt: nestPartAt, nestBlocks: nestBlocks, nestHeld: nestHeld, nestSplit: nestSplit,
        nestOpen: nestOpen, nestTab: nestTab, frontTab: frontTab, visibleIds: visibleIds, titleLevels: titleLevels,
        tabBar: tabBar, nestBar: nestBar, paintTabs: paintTabs, keptOf: keptOf,
        nestMove: nestMove, nestShare: nestShare, nestPlace: nestPlace,
        askOf: askOf, nestAsk: nestAsk, sharesOf: sharesOf, shareNest: shareNest, nestOfPile: nestOfPile, nestShape: nestShape,
        nestFromShape: nestFromShape, groupOf: groupOf, cleanNests: cleanNests, narrowsOf: narrowsOf,
        composed: composed, openTabs: openTabs, reopenTabs: reopenTabs, ownAll: ownAll,
        headButton: headButton, brickSection: brickSection, foldButton: foldButton, paintFold: paintFold,
        arranging: arranging, folds: folds, opacities: opacities, paintOpacity: paintOpacity, sections: sections, sectionOrder: sectionOrder, arrangeSections: arrangeSections, watchSections: watchSections, accountOpacity: accountOpacity, widthIn: widthIn, freeColumns: freeColumns,
        superposing: superposing, cleanTabs: cleanTabs, tabGroupOf: tabGroupOf, insertTabs: insertTabs,
        fillNest: fillNest, windows: windows, popup: popup,
        guard: guard, adopt: function (layout) { current = guard(layout); return current; },
        page: function () { return current; },
    };
})(window);
