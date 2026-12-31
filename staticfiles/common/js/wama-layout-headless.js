/*
 * WamaLayoutHeadless — un moteur d'agencement SANS ÉCRAN (2026-12-23, `WAMA_VOLETS §3-ter`, accord de
 * Fabien du 2026-12-22 : les gestes de la disposition donnés à l'assistant).
 *
 * L'assistant dispose la page d'un compte sans l'ouvrir : le serveur joue ce module sous V8
 * (`common/utils/layout_engine.py`), comme `midi_render` joue le lecteur MIDI de la page. Ce n'est pas
 * une seconde écriture des gestes : imbriquer, sortir, superposer, ranger, insérer sont ceux de
 * l'interface (`wama-layout.js`), et les places sont tenues par le moteur de gridstack
 * (`GridStack.Engine`, qui n'a pas besoin de page) — les mêmes règles que `wama-brick-layout.js`, à
 * ceci près que rien ne se MESURE ici : une brique qui suit son contenu retrouve sa hauteur à
 * l'ouverture de la page. Aucune page ne charge ce fichier.
 */
(function (global) {
    'use strict';
    var Layout = global.WamaLayout, Docks = Layout.docks;

    /** `opts` : `slots` (les emplacements de la page, briques ajoutées comprises), `layout` (la
     *  disposition gardée, validée par `surfaces.clean_layout`), `columns`, `maxRows`, `dockEdges`. */
    function create(opts) {
        var slots = opts.slots || [], layout = opts.layout || {};
        var COLUMNS = opts.columns || Layout.COLUMNS, MAX_ROWS = opts.maxRows || Infinity;
        var byId = {}, known = {}, handSizes = {}, away = {};
        slots.forEach(function (s) { byId[s.id] = s; known[s.id] = true; });
        layout.docked = Layout.homeDocks(layout, slots);
        layout.removed = layout.removed || [];
        var lone = {};                      // ce qui n'est plus qu'un groupe d'onglets est un panneau
        layout.nests = Layout.cleanNests(layout.nests, known, null, lone);
        layout.tabs = Layout.cleanTabs(layout.tabs, known, layout.nests, lone);
        // Les zones que la page porte : sans brique au centre (le journal), tout est dans la colonne.
        // Celle d'un volet n'y est que si une de ses sections est une brique ; le droit en a toujours.
        var SIDES = Object.keys(Layout.SIDE_ZONES), ZONES = ['grid'].concat(SIDES);
        var has = { centre: slots.some(function (s) { return !Layout.SIDE_ZONES[s.zone]; }) };
        SIDES.forEach(function (zone) {
            has[zone] = zone === 'panel' || slots.some(function (s) { return s.zone === zone; });
        });
        function engine(columns) { return new global.GridStack.Engine({ column: columns, float: false }); }
        var engines = { grid: engine(COLUMNS) };
        SIDES.forEach(function (zone) { engines[zone] = engine(Layout.panelColumns(layout, COLUMNS, zone)); });
        /** La zone que dit `said`, sur cette page (`grid` : le centre). */
        function zoneIn(said) { var zone = Layout.zoneIn(said, has); return zone === 'centre' ? 'grid' : zone; }
        /** Les colonnes d'une zone ; `isColumn`, un volet à gauche ou à droite, qui n'en a qu'une. */
        function columnsOf(zone) { return engines[zone].column; }
        function isColumn(zone) { return !!Layout.SIDE_ZONES[zone] && columnsOf(zone) === 1; }
        function widthIn(w, from, to) { return Layout.widthIn(w, isColumn(from), isColumn(to), COLUMNS); }

        function panelOf(id) { return Layout.panelOf(layout, id); }
        function keyOf(id) { return known[id] ? panelOf(id) : null; }
        function nestHead(id) { return Layout.groupOf(layout.nests, id); }
        function contentsOf(key) { return layout.tabs[key] ? layout.tabs[key].ids.slice() : [key]; }
        function bricksIn(head) { return layout.nests[head] ? Layout.nestIds(layout.nests[head]) : [head]; }
        function membersOf(key) { return [].concat.apply([], contentsOf(key).map(bricksIn)); }
        function isShown(id) { return layout.removed.indexOf(id) < 0; }
        // Les briques repliées à leur titre. Rien ne se mesure ici : les panneaux y ont leur hauteur
        // DÉPLIÉE, la page replie et déplie à l'ouverture.
        var folds = Layout.folds(layout, function (id) { return byId[id]; });
        var opacities = Layout.opacities(layout, function (id) { return byId[id]; });
        var sections = Layout.sections(layout, function (id) { return byId[id]; });
        function handSized(key) { return contentsOf(key).some(function (id) { return handSizes[id]; }); }
        function containers() {
            return slots.map(function (s) { return s.id; }).filter(function (id) { return panelOf(id) === id; });
        }
        /** L'onglet montré du groupe `key` : l'ouvert, sauf si toutes ses briques sont retirées. */
        function front(key) {
            var group = layout.tabs[key], open = function (id) { return bricksIn(id).some(isShown); };
            return open(group.active) ? group.active : group.ids.filter(open)[0] || group.active;
        }

        // ── Les places ──────────────────────────────────────────────────────────────────────────
        function nodeOf(key) {
            for (var i = 0; i < ZONES.length; i++) {
                var node = engines[ZONES[i]].nodes.filter(function (n) { return n.id === key; })[0];
                if (node) return { node: node, zone: ZONES[i] };
            }
            return null;
        }
        function placeOf(key) {
            var at = nodeOf(key);
            return at ? { x: at.node.x, y: at.node.y, w: at.node.w, h: at.node.h, grid: at.zone } : away[key] || null;
        }
        function land(key, place) {
            engines[place.grid].addNode(Object.assign({ id: key }, Layout.inPanel(place, columnsOf(place.grid))));
        }
        function lift(key) {
            var at = nodeOf(key), place = placeOf(key);
            if (at) engines[at.zone].removeNode(at.node, false);
            return place;
        }
        function take(key) {
            var byHand = handSized(key), place = lift(key);
            contentsOf(key).forEach(function (id) { delete handSizes[id]; });
            delete away[key];
            var at = { x: place.x, y: place.y, w: place.w, h: place.h };
            if (byHand) at.sized = true;
            return { at: at, grid: place.grid };
        }
        function put(key, at, zone) {
            if (at.sized) handSizes[key] = true;
            land(key, { x: at.x, y: at.y, w: at.w, h: at.h, grid: zone });
        }
        function update(key, size) {
            var at = nodeOf(key), engine = engines[at.zone];
            engine.beginUpdate(at.node);
            engine.moveNode(at.node, size);
            engine.endUpdate();
        }
        /** Un panneau épinglé, ou dont toutes les briques sont retirées, quitte sa zone et y garde sa
         *  place ; il y revient quand il ne l'est plus. */
        function sync() {
            Layout.settleFronts(layout, keyOf);
            containers().forEach(function (key) {
                var out = !!Docks.edgeOf(layout.docked, key) || !membersOf(key).some(isShown);
                if (out && nodeOf(key)) {
                    away[key] = lift(key);
                } else if (!out && away[key]) {
                    var place = away[key];
                    delete away[key];
                    land(key, place);
                }
            });
        }
        /** Les places de la zone `zone`, par panneau. */
        function placesIn(zone) {
            var out = {};
            containers().forEach(function (key) {
                var p = placeOf(key);
                if (p && p.grid === zone) out[key] = { x: p.x, y: p.y, w: p.w, h: p.h };
            });
            return out;
        }

        // ── Les gestes communs, sur ce moteur ────────────────────────────────────────────────────
        var placer = {
            layout: layout, placeOf: placeOf, take: take, solo: put, front: front, isShown: isShown,
            nest: function (tree, at, zone) { put(Layout.nestIds(tree)[0], at, zone); },
            tabs: function (group, at, zone) { put(group.ids[0], at, zone); },
            quietly: function (fn) { fn(); },
        };
        var nesting = Layout.nests(Object.assign({}, placer, {
            maxRows: MAX_ROWS, renested: sync, reshared: function () {},
            room: function (place, side, skip) {
                return isColumn(place.grid) ? 0
                    : Layout.freeColumns(engines[place.grid].nodes.filter(function (n) { return n.id !== skip; }), place, side, COLUMNS);
            },
            widthIn: widthIn,
            // La hauteur qu'une brique aurait SEULE n'est connue ici que si la page la lui déclare.
            rowsOf: function (ids) {
                var slot = byId[ids[0]];
                return ids.length === 1 && !Layout.SIDE_ZONES[slot.zone] && !slot.added ? slot.h : 0;
            },
            spanOf: function (ids) {
                var head = nestHead(ids[0]), place = placeOf(panelOf(ids[0])), share = Layout.nestShare(layout.nests[head], ids);
                return ids.some(isShown) ? { w: place.w * share.w, h: place.h * share.h } : { w: 0, h: 0 };
            },
            grows: function (head) { return !handSized(panelOf(head)); }, folds: folds,
        }));
        var tabbing = Layout.superposing(Object.assign({}, placer, { shown: function () {}, retabbed: sync }));
        function canArrange(key, gesture) { return !!key && Layout.may(layout, gesture || 'move') && membersOf(key).some(isShown); }
        var api = Layout.arranging({ layout: layout, nesting: nesting, tabbing: tabbing, keyOf: keyOf, canArrange: canArrange, isShown: isShown,
                                     folds: folds, refolded: function () {}, opacities: opacities, sections: sections, repainted: function () {},
                                     pin: function (id, edge, beside, before) { return api.pin(id, edge, beside, before); },
                                     showSide: function (side, key) {
                                         var row = (layout.docked[side] || [])[0] || [], open = ((layout.side_panels || {})[side] || {}).front;
                                         if (key === (keyOf(open) || open || '') || (key && row.indexOf(key) < 0)) return false;
                                         Layout.frontSidePanel(layout, side, key);
                                         return true;
                                     } });

        function fixed(id) { return !Layout.allows(byId[id], 'move') || !Layout.allows(byId[id], 'resize'); }
        function unpinned(key) {
            layout.docked = Docks.without(layout.docked, key);
            sync();
        }
        /** Placer le panneau de `id` en `where` = `{zone, x, y}` ; épinglé, il revient dans la page. */
        api.move = function (id, where) {
            var key = keyOf(id), zone = Layout.SIDE_ZONES[where.zone] ? where.zone : 'grid';
            if (!canArrange(key) || !has[zone === 'grid' ? 'centre' : zone]) return false;
            unpinned(key);
            var at = nodeOf(key);
            if (at.zone !== zone) {
                var from = lift(key);
                land(key, { x: where.x, y: where.y, h: from.h, grid: zone, w: widthIn(from.w, at.zone, zone) });
                at = nodeOf(key);
            }
            update(key, { x: isColumn(zone) ? 0 : Math.min(where.x, COLUMNS - at.node.w), y: where.y });
            return true;
        };
        /** Retailler le panneau de `id` : `w` colonnes, `h` rangées ou `'content'` ; épinglé, sa ligne. */
        api.resize = function (id, how) {
            if (Layout.SIDE_PANELS[id]) return Layout.sizeSidePanel(layout, id, how);
            var key = keyOf(id), edge = key && Docks.edgeOf(layout.docked, key);
            if (!canArrange(key, 'resize')) return false;
            if (Layout.SIDE_PANELS[edge]) return false;           // en onglet d'un volet, il en prend toute la place
            if (edge) {
                var row = layout.docked[edge].filter(function (r) { return r.indexOf(key) >= 0; })[0];
                var field = Layout.isSide(edge) ? 'w' : 'h';
                if (!(how[field] > 0)) return false;
                // Les bornes de l'écran (`edges`, `span`) : ce qui reste de sa zone en largeur ; en hauteur, au
                // moins un titre, et ce qu'on agrandit se rouvre.
                var kept = away[row[0]];
                if (field === 'h') folds.set(membersOf(row[0]), false);
                kept[field] = field === 'w' ? Math.max(1, Math.min(how.w, columnsOf(kept.grid) - (isColumn(kept.grid) ? 0 : kept.x)))
                    : Math.max(Math.ceil(Layout.LEGACY_ROW_HEIGHT / Layout.ROW_HEIGHT), Math.min(how.h, MAX_ROWS));
                return true;
            }
            if (how.h === 'content') {
                if (!handSized(key)) return false;
                contentsOf(key).forEach(function (i) { delete handSizes[i]; });
                return true;
            }
            var at = nodeOf(key), wide = !isColumn(at.zone) && how.w > 0;
            var tall = how.h > 0 && !(byId[key].fit && membersOf(key).length === 1);
            if (wide) {
                var places = placesIn(at.zone), from = places[key];
                var out = Layout.joints(places, key, from, { x: from.x, y: from.y, h: from.h,
                                                             w: Math.min(how.w, COLUMNS - from.x) },
                                        { edges: ['e', 'w'], fixed: fixed });
                var own = function () { update(key, { x: out.place.x, w: out.place.w }); };
                // Ce qui rétrécit d'abord : rien ne se recouvre, la grille n'écarte personne.
                if (out.place.w < from.w) own();
                Object.keys(out.moves).forEach(function (other) {
                    update(other, { x: out.moves[other].x, w: out.moves[other].w });
                });
                if (out.place.w >= from.w) own();
            }
            if (tall) {
                folds.set(membersOf(key), false);            // on l'agrandit, elle se rouvre
                handSizes[layout.tabs[key] ? front(key) : key] = true;
                update(key, { h: Math.min(how.h, MAX_ROWS) });
            }
            return wide || tall;
        };
        api.resizePart = function (id, how) {
            return canArrange(keyOf([].concat(id)[0]), 'resizePart') && nesting.resize(id, how);
        };
        /** Insérer le panneau de `id` entre ceux de `left` et `right`, qui se touchent — côte à côte, ou
         *  l'un sous l'autre, au centre comme dans le volet ; l'un des deux vide, au bout de leur colonne. */
        api.insert = function (id, left, right) {
            var key = keyOf(id), a = left ? keyOf(left) : '', b = right ? keyOf(right) : '';
            if (!canArrange(key) || (!a && !b) || key === a || key === b) return false;
            var zone = (placeOf(a || b) || {}).grid, places = zone ? placesIn(zone) : {}, mine = placeOf(key);
            Object.keys(away).forEach(function (other) { delete places[other]; });
            var seam = Layout.seams(places, key).filter(function (s) { return s.left === a && s.right === b; })[0];
            var own = { w: widthIn(mine.w, mine.grid, zone), h: mine.h };
            var plan = seam && Layout.insertAt(places, seam, own, { fixed: fixed, skip: key });
            if (!plan) return false;
            unpinned(key);
            lift(key);
            engines[zone].batchUpdate(true);
            Layout.putAll(plan.moves, update);
            land(key, Object.assign({ grid: zone }, plan.place));
            engines[zone].batchUpdate(false);
            return true;
        };
        /** Épingler le panneau de `id` au bord `edge` — le nom d'un volet : en onglet, qui passe au premier
         *  plan —, à côté de `beside`, avant lui si `before` ; `edge` vide : dans la page. */
        api.pin = function (id, edge, beside, before) {
            var near = Layout.SIDE_PANELS[beside] ? beside : beside ? keyOf(beside) : undefined;
            if (Layout.SIDE_PANELS[id]) return pinSide(id, edge, near, before);
            edge = Layout.sideHost(layout, edge) || edge;         // un volet lui-même en onglet : chez qui le porte
            var key = keyOf(id);
            if (!canArrange(key) || (edge && !Layout.SIDE_PANELS[edge] && (opts.dockEdges || []).indexOf(edge) < 0)) return false;
            if (!edge && !Docks.edgeOf(layout.docked, key)) return false;
            layout.docked = edge ? Docks.put(layout.docked, key, edge, near, before)
                                 : Docks.without(layout.docked, key);
            if (Layout.SIDE_PANELS[edge]) Layout.frontSidePanel(layout, edge, key);
            sync();
            return true;
        };
        /** Épingler un VOLET (`WamaLayout.pinSidePanel` : un bord, '' le sien ; à côté de l'autre volet ; en
         *  onglet de lui) : sa zone y prend ses colonnes — celle du volet qui en devient l'onglet aussi —, ses
         *  panneaux leurs places (`WamaLayout.turnPanel`), ceux qui en sont sortis aussi. */
        function pinSide(id, edge, beside, before) {
            if (edge && !Layout.SIDE_PANELS[edge] && (opts.dockEdges || []).indexOf(edge) < 0) return false;
            if (!Layout.pinSidePanel(layout, id, edge, beside, before)) return false;
            SIDES.forEach(turnZone);
            return true;
        }
        function turnZone(zone) {
            var columns = Layout.panelColumns(layout, COLUMNS, zone), all = placesIn(zone);
            if (columns === columnsOf(zone)) return;
            var places = Layout.turnPanel(all, columns, null, function (key) { return !!away[key]; });
            Object.keys(places).forEach(function (key) { if (away[key]) Object.assign(away[key], places[key]); });
            var shown = engines[zone].nodes.map(function (n) { return n.id; });
            engines[zone] = engine(columns);
            engines[zone].batchUpdate(true);
            Object.keys(places).forEach(function (key) {
                if (shown.indexOf(key) >= 0) land(key, Object.assign({ grid: zone }, places[key]));
            });
            engines[zone].batchUpdate(false);
            if (Object.keys(all).length) turned = true;
        }
        var turned = false;
        // Ce qu'une brique refuse, par la règle de l'interface (`GATES`), comme sur la page.
        api.bricks = function () {
            return slots.map(function (s) {
                return Object.assign({ id: s.id, collapsed: folds.has(s.id) }, Layout.limitsOf(s));
            });
        };
        api = Layout.guard(api);

        // ── Un geste DIT par ses mots : ce que l'assistant demande ───────────────────────────────
        /** La case que vise `move` : celle de `target` (il descend dessous), sous lui (`side` `bottom`),
         *  ou, sans lui, sous tout ce que porte la zone. */
        function cellFor(key, how) {
            var over = how.target && placeOf(keyOf(how.target));
            if (over) return { zone: over.grid, x: over.x, y: over.y + (how.side === 'bottom' ? over.h : 0) };
            var zone = Layout.SIDE_ZONES[how.zone] ? how.zone : 'grid', places = placesIn(zone);
            delete places[key];
            return { zone: zone, x: 0, y: Object.keys(places).reduce(function (y, k) {
                return Math.max(y, places[k].y + places[k].h);
            }, 0) };
        }
        /** Joue le geste `name` (`CONTRACT`) sur `id` ; `how` : `{target, side, index, zone, width (part
         *  de la largeur, 0 à 1 ; d'un volet, en px), rows (rangées, ou 'content'), title, opacity, sections}`. Vrai s'il a eu lieu. */
        function play(name, id, how) {
            var key = keyOf([].concat(id)[0]), target = how.target;
            if (!Layout.may(layout, name)) return false;
            if (name === 'move') return api.move(id, cellFor(key, how));
            if (name === 'insert') return api.insert(id, target[0], target[1]);
            if (name === 'nest') {
                // Déjà dans le panneau visé : elle en sort d'abord, comme quand on la glisse (2026-12-24).
                var own = keyOf([].concat(target)[0]);
                for (var up = 0; up < 9 && keyOf([].concat(id)[0]) === own && nestHead([].concat(id)[0]); up++) {
                    if (id === target || !api.unnest(id)) return false;
                    own = keyOf([].concat(target)[0]);
                }
                return api.nest(id, target, how.side);
            }
            if (name === 'superpose') return api.superpose(target, id, how.index);
            if (name === 'rename') return api.rename(id, how.title);
            if (name === 'setOpacity') return api.setOpacity(id, how.opacity);
            if (name === 'orderSections') return api.orderSections(id, how.sections);
            if (name === 'pin') return api.pin(id, how.side, target, how.index === 0);
            if (name === 'shift' || name === 'reorderTab') return api[name](id, how.index);
            if (name === 'resize' && Layout.SIDE_PANELS[id]) {
                // (La largeur dite, en px : sa hauteur quand il est en haut ou en bas.)
                return api.resize(id, { w: how.width, h: how.rows === 'content' ? 'content' : how.width });
            }
            if (name === 'resize') {
                // Une brique d'une composition se retaille dedans, une autre avec son panneau.
                var part = !!nestHead([].concat(id)[0]), whole = part ? placeOf(key).w : COLUMNS;
                var size = { h: how.rows, w: how.width ? Math.max(1, Math.round(Math.min(how.width, 1) * whole)) : 0 };
                return api[part ? 'resizePart' : 'resize'](id, size);
            }
            return api[name](id);
        }

        // La disposition gardée posée dans les moteurs, comme la page la monte.
        ZONES.forEach(function (zone) { engines[zone].batchUpdate(true); });
        containers().forEach(function (key) {
            var saved = (layout.slots || {})[key], p = saved || byId[key];
            var zone = zoneIn(p.zone);
            if (saved && saved.sized) handSizes[key] = true;
            land(key, Object.assign(zone !== 'grid' ? Layout.inPanel(p, columnsOf(zone), !!saved) : { x: p.x, y: p.y, w: p.w },
                                    { h: p.open || p.h, grid: zone }));
        });
        ZONES.forEach(function (zone) { engines[zone].batchUpdate(false); });
        sync();

        /** Une zone, en une ligne : ses panneaux dans l'ordre de lecture, leur largeur et leur hauteur. */
        function said(zone) {
            var places = placesIn(zone);
            return JSON.stringify(Object.keys(places).sort(function (a, b) {
                return places[a].y - places[b].y || places[a].x - places[b].x;
            }).map(function (k) { return [k, places[k].x, places[k].w, places[k].h, handSized(k)]; }));
        }
        var before = {};
        ZONES.forEach(function (zone) { before[zone] = said(zone); });
        /** La disposition à garder. Les places d'une zone que le geste n'a pas changée ne s'écrivent pas :
         *  la page garde les siennes (l'ordre du centre d'une page jamais disposée est celui de son
         *  gabarit, que le serveur ne connaît pas) ; épingler et ouvrir un onglet n'en changent aucune. */
        function kept(name) {
            var out = Object.assign({}, layout.slots);
            if ((name !== 'pin' && name !== 'showTab') || turned) {
                ZONES.forEach(function (zone) {
                    if (said(zone) === before[zone] || (turned && zone === 'grid')) return;
                    var places = placesIn(zone);
                    Object.keys(places).forEach(function (key) {
                        out[key] = Object.assign({ zone: zone }, places[key]);
                        if (handSized(key)) out[key].sized = true;
                    });
                });
            }
            return { slots: Object.keys(out).length ? out : null, columns: COLUMNS, row_height: Layout.ROW_HEIGHT,
                     frozen: !!layout.frozen, docked: layout.docked, nests: layout.nests, tabs: layout.tabs,
                     removed: layout.removed, added: layout.added || [], collapsed: layout.collapsed,
                     opacity: layout.opacity, sections: layout.sections,
                     side_panels: layout.side_panels || {} };
        }
        /** La disposition en une phrase par endroit, au vocabulaire de l'interface (`show`). */
        function describe() {
            var stored = kept(''), found = Layout.fromStored(stored, slots, has), out = {};
            Object.keys(found.zones).forEach(function (zone) { out[zone] = Layout.show(found.zones[zone]); });
            Object.keys(found.edges).forEach(function (edge) { out[edge] = Layout.show(found.edges[edge]); });
            Object.keys(found.sides).forEach(function (id) { out[id] = found.sides[id].map(Layout.show).join(' | '); });
            return out;
        }
        return Object.assign(api, { play: play, kept: kept, describe: describe });
    }

    global.WamaLayoutHeadless = { create: create };
})(window);
