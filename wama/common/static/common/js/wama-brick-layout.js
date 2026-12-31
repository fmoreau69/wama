/**
 * wama-brick-layout.js — la DISPOSITION d'une page de briques : où chaque brique se pose, ce que
 * l'utilisateur en fait, ce qui se garde par compte. Sortie le 2026-10-28 du noyau des surfaces
 * (`surfaces/wama-surface.js`, où elle vivait depuis le 2026-10-10) pour que les pages d'apps la
 * montent SANS le noyau d'édition — leur volet devient une zone de briques (`WAMA_VOLETS §3-ter`,
 * étape ②). Déplacée telle quelle : aucun geste n'a changé.
 *
 * Ce qu'elle fait, et elle seule — une page ou une brique n'en réécrit rien :
 *   • la GRILLE (gridstack) : chaque brique est un élément déplaçable par son titre et
 *     redimensionnable ; la disposition se garde PAR COMPTE (route `layout`, 2026-10-21 — le
 *     stockage du navigateur ne sert plus qu'en secours) et se réinitialise à celle que la page
 *     déclare. Elle se FIGE (`setFrozen`) : la grille ne bouge plus et les panneaux prennent un
 *     habit fini ; une page jamais disposée s'ouvre FIGÉE (pour tous depuis le 2026-10-21,
 *     décision de Fabien). Des ZONES : la grille du centre et la COLONNE de chaque volet — le droit
 *     (`panelRoot`, `zone='panel'`), et le gauche depuis le 2026-12-24 (`leftRoot`, `zone='left'`,
 *     `WamaLayout.SIDE_ZONES`) —, où l'on réordonne et règle la hauteur ; une brique passe de
 *     l'une à l'autre en la glissant, sans être remontée.
 *     Sous 768 px de fenêtre, les panneaux s'empilent sur une colonne (rien n'est alors gardé) ;
 *   • GARDER à l'écran (2026-10-26) : des briques réunies en un seul panneau — une brique COMPOSÉE
 *     depuis le 2026-12-21 (`nests`, un arbre de briques l'une sous l'autre ou côte à côte, la tête
 *     d'abord ; avant, une pile `stacks`) : affichage seul, chaque brique garde son code et son
 *     état — et un panneau ÉPINGLÉ à
 *     un bord de la fenêtre (`docked` : haut, bas, gauche, droite), le centre défilant entre les
 *     bords ; tous deux gardés avec la disposition du compte. Depuis le 2026-10-27, un seul CADRE
 *     fixe borné par l'en-tête, le pied et les volets, des LIGNES de panneaux côte à côte à
 *     chaque bord (`docked` : `{bord: [[panneau, …]]}`, `WamaLayout.docks`), et le
 *     GLISSER-DÉPOSER vers les bords. Depuis le 2026-12-15, bords, glisser et compositions sont
 *     COMMUNS à tout moteur (`WamaLayout.edges`, `WamaLayout.nests`) : ce moteur n'y fournit que la
 *     grille — sortir un panneau, le poser seul ou composé, la case visée, les titres et les
 *     sections de ses panneaux ;
 *   • SUPERPOSER en onglets (2026-12-21, marche 3 de `WAMA_VOLETS §3-ter`) : lâchée sur le titre
 *     (l'onglet) d'un autre panneau, une brique s'y superpose à la place que montre le trait, une
 *     seule visible (`tabs`, l'onglet ouvert compris, `WamaLayout.superposing`) ; lâchée DANS une
 *     brique (marche 4), elle s'y imbrique — du côté visé près d'un bord intérieur, dessous au centre ;
 *   • RETIRER une brique de la page (2026-12-01) : la croix de son titre, disposition modifiable
 *     (`removed`, gardé avec la disposition) — garée, jamais démontée ; « Par défaut » la ramène ;
 *   • POSER une brique depuis la PALETTE (2026-12-05, `wama-brick-palette.js`) : une brique retirée
 *     revient (`putBack`), une brique que la page ne déclare pas s'y ajoute (`add`, gardée avec la
 *     disposition, `added`) — d'un clic, ou d'un glisser aux mêmes repères qu'un panneau de la page.
 *
 * Ce qu'elle ne fait pas : MONTER une brique (la page la monte, par `mount(rec)`), ni rien savoir
 * de ce que la page édite, de son bus ou de son enregistrement.
 *
 * Le VOLET d'une page d'app (2026-10-28, `wama-panel-layout.js`) n'a pas de grille au centre : il
 * passe la seule colonne (`panelRoot`, sans `root`) et l'endroit du cadre des bords (`frameHost`).
 * Un panneau dont le contenu se RETIRE — l'aperçu masqué tant que rien n'est sélectionné — sort
 * de sa zone sans laisser de trou et y revient à sa place (`setShown`) : ce n'est pas un geste,
 * rien ne se garde.
 *
 * Usage :
 *     var layout = WamaBrickLayout.create({
 *         root, page, panelRoot,   // la grille, l'élément qui porte `.is-frozen`, la colonne du volet droit
 *         leftRoot,                // celle du volet gauche, si ses sections sont des briques
 *         frameHost,               // où poser le cadre des bords (défaut : à côté de la grille)
 *         slots,                   // les emplacements DÉCLARÉS : [{id, x, y, w, h, zone?, fit?}]
 *                                  // (`fit` : à la hauteur de son contenu, `sized`)
 *         columns, maxRows, dockEdges,     // ce que le serveur applique — jamais recopié ici
 *         layout,                  // la disposition gardée : {slots, frozen, stored, nests, tabs,
 *                                  //   docked, removed, added}
 *         url, key,                // la route qui la garde ; la clé du secours du navigateur
 *         defOf(slot),             // ce que le module de la brique déclare : `rowWidth`
 *         titleOf(slot, def),      // le titre de son panneau
 *         motherTitle(name),       // l'élément que la page montre comme titre d'une brique mère — facultatif
 *         mount(rec),              // monte la brique dans `rec.body` ; ses outils dans `rec.head`,
 *                                  // `rec.hasTools` s'il y en a
 *         emit(name, payload),     // `resize`, `layout` (`{frozen}`)
 *     });
 *     layout.build();              // pose les cadres, monte les briques, épingle
 *     layout.frozen(); layout.setFrozen(on); layout.reset();
 *     layout.setShown(id, on);     // le contenu d'une brique s'est retiré / est revenu
 *     layout.bricks();             // ce que la page porte : [{id, brick, title, removed, added, empty}]
 *     layout.putBack(id); layout.add(slot);      // la palette, d'un clic
 *     layout.dragIn(brick, label, size);         // …et d'un glisser : {move(x, y), end(bring), cancel()}
 * Chaque brique retirée ou posée se dit à la page par l'événement `wama:bricks` du document.
 */
(function (global) {
    'use strict';

    /** La plus petite hauteur d'un panneau qu'on règle, en px : deux rangées de 46 px, celles d'avant
     *  le 2026-12-21 — une taille de LECTURE (un titre et une ligne de corps), pas une unité. */
    var LEAST = 92;
    /** px de fenêtre sous lesquels les panneaux s'empilent sur une colonne (rien ne se garde). */
    var NARROW = 768;

    // Sans clé (une app publiée, figée pour ses utilisateurs) : rien ne se garde dans le navigateur.
    function readLayout(key) {
        if (!key) return null;
        try { return JSON.parse(localStorage.getItem(key) || 'null'); } catch (e) { return null; }
    }
    function writeLayout(key, value) {
        if (!key) return;
        try {
            if (value) localStorage.setItem(key, JSON.stringify(value));
            else localStorage.removeItem(key);
        } catch (e) { /* stockage indisponible : la disposition déclarée reste */ }
    }

    function create(opts) {
        var App = global.WamaApp || {};
        // L'INTERFACE d'agencement (`wama-layout.js`) porte ce qui ne dépend d'aucun moteur : le
        // vocabulaire, le format gardé, et les BORDS d'épinglage (`Layout.edges`, plus bas).
        var Layout = global.WamaLayout, Docks = Layout.docks;
        var root = opts.root || null;
        var slots = opts.slots || [];
        var emit = opts.emit || function () {};

        // ── Grille ────────────────────────────────────────────────────────────────────────
        // `surfaces.GRID_COLUMNS` (48 depuis le 2026-12-20), passé par la page.
        var COLUMNS = opts.columns || Layout.COLUMNS;
        // La hauteur d'une rangée : `surfaces.ROW_HEIGHT` (11,5 px depuis le 2026-12-21, 46 avant),
        // passée par la page — gridstack la prend telle quelle (`cellHeight`).
        var CELL_HEIGHT = opts.rowHeight || Layout.ROW_HEIGHT;
        /** Le titre d'une brique FILLE d'une composition (pas la tête) : il la sort (`dragMembers`). */
        var MEMBER_HEAD = '.wama-brick-head.is-member';
        /** La poignée d'une SOUS-COMPOSITION, dans le titre de sa première brique : elle la tire d'un bloc. */
        var BLOCK_GRIP = '.wama-nest-block';
        /** Les rangées qu'il faut pour `px` (au moins une). */
        function rowsFor(px) { return Math.max(1, Math.ceil(px / CELL_HEIGHT)); }
        // Le plafond de lignes et les bords d'épinglage sont ceux que le serveur applique
        // (`surfaces.MAX_LAYOUT_ROWS`, `DOCK_EDGES`), passés par la page — jamais recopiés ici.
        var MAX_ROWS = opts.maxRows || Infinity;
        var layout = opts.layout || { slots: null, frozen: true, stored: false };
        // Une disposition rendue dans une autre unité (une gardée illisible, rendue telle quelle,
        // 2026-12-20) se lit dans celle de la grille.
        if (layout.slots && layout.columns && layout.columns !== COLUMNS) {
            layout.slots = Layout.inColumns(layout.slots, layout.columns, COLUMNS);
            layout.columns = COLUMNS;
        }
        // … et dans ses rangées (2026-12-21 : 46 px si elle ne les dit pas).
        if (layout.slots && layout.row_height && layout.row_height !== CELL_HEIGHT) {
            layout.slots = Layout.inRows(layout.slots, layout.row_height, CELL_HEIGHT);
            layout.row_height = CELL_HEIGHT;
        }
        // La COLONNE d'un volet (2026-10-21, décision de Fabien) : une autre zone, d'une colonne —
        // on y réordonne, on y règle la hauteur, une brique passe d'une zone à l'autre en la
        // glissant. Absente (page sans volet), tout reste dans la grille. Sans grille (le volet
        // d'une page d'app, 2026-10-28), tout est dans la colonne.
        // Son volet mis en haut ou en bas de la page (2026-12-24, `WamaLayout.pinSidePanel`), elle
        // devient une grille comme celle du centre : ses sections côte à côte, aux mêmes gestes.
        // `sideRoots`, l'élément de chaque zone de volet que porte la page ; `sides`, sa grille.
        var sideRoots = {}, sides = {};
        if (opts.panelRoot) sideRoots.panel = opts.panelRoot;
        if (opts.leftRoot) sideRoots.left = opts.leftRoot;
        var SIDES = Object.keys(sideRoots);
        /** Les colonnes qu'a la zone `zone` d'un volet dans ce contexte : en étroit, chaque volet est à son
         *  bord. */
        function panelColumns(zone) {
            var context = global.WamaPanelsContext;
            return context && context.narrow() ? 1 : Layout.panelColumns(layout, COLUMNS, zone);
        }
        var page = opts.page || root || sideRoots[SIDES[0]];
        var grid = root ? global.GridStack.init({
            column: COLUMNS, cellHeight: CELL_HEIGHT, margin: 6, float: false,
            handle: '.wama-brick-head', resizable: { handles: 'e, se, s, sw, w' },
            // Le titre d'une brique FILLE la sort de sa composition (`dragMembers`), il ne tire pas
            // tout le panneau : la grille l'ignore (2026-12-22).
            draggable: { handle: '.wama-brick-head', cancel: MEMBER_HEAD },
            acceptWidgets: !!SIDES.length,
            // Téléphone : une colonne, les panneaux dans l'ordre de la grille (option de gridstack).
            // Au-dessus du seuil, gridstack prend `columnMax` — 12 s'il n'est pas dit (relevé le
            // 2026-12-20, la grille passant à 48 : toutes les briques rognées à 12, empilées).
            columnOpts: { breakpointForWindow: true, breakpoints: [{ w: NARROW, c: 1 }], layout: 'list',
                          columnMax: COLUMNS },
        }, root) : null;
        SIDES.forEach(function (zone) {
            sides[zone] = global.GridStack.init({
                column: panelColumns(zone), cellHeight: CELL_HEIGHT, margin: 6, float: false, minRow: rowsFor(LEAST),
                // (Une colonne ne montre que la poignée du bas : la feuille, `.is-row`.)
                handle: '.wama-brick-head', resizable: { handles: 'e, se, s, sw, w' },
                draggable: { handle: '.wama-brick-head', cancel: MEMBER_HEAD },
                acceptWidgets: true,
            }, sideRoots[zone]);
        });
        var zones = [grid].concat(SIDES.map(function (zone) { return sides[zone]; })).filter(Boolean);
        /** La zone du volet dont `g` est la grille, '' si ce n'en est pas une ; `zoneName`, le nom de toute
         *  zone de la page (`grid` : le centre), '' hors d'elles (un bord, une autre fenêtre). */
        function sideZone(g) { return SIDES.filter(function (zone) { return sides[zone] === g; })[0] || ''; }
        function zoneName(g) { return sideZone(g) || (g && g === grid ? 'grid' : ''); }
        function showFrozen(on) {
            page.classList.toggle('is-frozen', on);
            SIDES.forEach(function (zone) { sideRoots[zone].classList.toggle('is-frozen', on); });
            if (pins) Object.keys(pins.covers).forEach(function (id) { pins.covers[id].region.classList.toggle('is-frozen', on); });
        }
        showFrozen(!!layout.frozen);
        /** Ce que la page permet en ce moment (`WamaLayout.may`). */
        function may(gesture) { return Layout.may(layout, gesture); }
        /** La GRILLE suit : au niveau du moment, on y retaille, on y tire les titres, ou rien. Figée sur une
         *  colonne (téléphone), rien — un doigt qui fait défiler y prendrait les poignées. */
        function applyLevel() {
            var fixed = !may('resize') || (!!layout.frozen && !onFullGrid());
            zones.forEach(function (g) {
                // Dans une autre fenêtre, ses poignées suivraient le pointeur de la page.
                var still = fixed || (sideWindows && sideWindows.has(Layout.SIDE_ZONES[sideZone(g)]));
                g.setStatic(still);
                if (!still) g.enableMove(may('move') && onFullGrid());   // sur une colonne, rien ne se garderait
            });
            // Rien à tirer : la feuille retire aussi les frontières des briques composées.
            [page].concat(SIDES.map(function (zone) { return sideRoots[zone]; })).forEach(function (el) {
                el.classList.toggle('is-fixed', fixed);
            });
        }
        /** La zone d'une place : celle qu'elle porte (gardée), sinon celle que l'emplacement
         *  déclare ; une place gardée sans zone date d'avant la colonne : la grille. */
        function zoneOf(slot, place) {
            var zone = Layout.zoneIn((place || {}).zone, has());
            return zone === 'centre' ? 'grid' : zone;
        }
        /** Les zones que la page porte, au vocabulaire de l'interface. */
        function has() {
            var out = { centre: !!grid };
            Object.keys(Layout.SIDE_ZONES).forEach(function (zone) { out[zone] = !!sides[zone]; });
            return out;
        }
        function gridOf(zone) { return sides[zone] || grid; }
        /** La zone `g` est-elle une COLONNE (un volet à gauche ou à droite) ? Une brique y a toute la largeur. */
        function isColumn(g) { return !!sideZone(g) && g.getColumn() === 1; }
        function placeIn(zone, place, known) {
            return sides[zone] ? Layout.inPanel(place, sides[zone].getColumn(), known)
                               : { x: place.x, y: place.y, w: place.w, h: place.h };
        }
        function showAcross(zone) { sideRoots[zone].classList.toggle('is-row', !isColumn(sides[zone])); }
        SIDES.forEach(showAcross);
        // Une disposition gardée par ce navigateur AVANT la garde par compte est reprise une fois.
        // Elle dit son unité depuis le 2026-12-20 (`{columns, slots}`, `keepHere`) ; avant, elle
        // n'était que ses places, en douzièmes (`WamaLayout.inColumns`). Ses rangées depuis le
        // 2026-12-21 (`row_height`) ; avant, des rangées de 46 px (`WamaLayout.inRows`).
        var here = !layout.stored && readLayout(opts.key);
        var migrated = here ? Layout.inRows(Layout.inColumns(here.columns ? here.slots : here, here.columns, COLUMNS),
                                            here.row_height, CELL_HEIGHT) : null;
        if (migrated) layout.slots = migrated;
        // Ce qu'elle dit des briques que cette page ne porte pas repart avec elle (`WamaLayout.elsewhere`).
        var away = Layout.elsewhere(layout, slots.reduce(function (known, s) { known[s.id] = true; return known; }, {}));
        function withAway(what) { return layout[what] && Object.assign({}, away[what], layout[what]); }
        /** Les places gardées, celles d'un volet dites pour les colonnes qu'il a ICI : la disposition d'un volet
         *  en bande s'ouvre en colonne sur un écran étroit, sans rien perdre de la sienne (`layoutNow`). */
        function keptPlaces() {
            return SIDES.reduce(function (kept, zone) {
                var columns = sides[zone].getColumn();
                return columns === Layout.panelColumns(layout, COLUMNS, zone) ? kept
                    : Object.assign({}, kept, Layout.turnPanel(keptIn(zone), columns));
            }, layout.slots || {});
        }
        /** Les places que la disposition garde dans la zone `zone`. */
        function keptIn(zone) {
            var out = {};
            Object.keys(layout.slots || {}).forEach(function (key) {
                if (layout.slots[key] && (layout.slots[key].zone || 'grid') === zone) out[key] = layout.slots[key];
            });
            return out;
        }
        var saved = keptPlaces();
        /** Les briques du volet dont la hauteur a été réglée À LA MAIN : elles ne suivent plus leur
         *  contenu (`followsContent`) — gardé avec la disposition (`sized`). */
        var sizedByHand = {};
        Object.keys(saved).forEach(function (id) { if (saved[id] && saved[id].sized) sizedByHand[id] = true; });
        /** Les briques REPLIÉES à leur titre (`WamaLayout.folds`), et la hauteur, en rangées, qu'un panneau
         *  replié reprendra DÉPLIÉ — gardée avec sa place (`open`). */
        var folds = Layout.folds(layout, function (id) { return frames[id] && frames[id].slot; });
        /** L'opacité de chacune, cadenas fermé (`WamaLayout.opacities`). */
        var opacities = Layout.opacities(layout, function (id) { return frames[id] && frames[id].slot; });
        /** L'ordre des sections de chacune (`WamaLayout.sections`). */
        var sections = Layout.sections(layout, function (id) { return frames[id] && frames[id].slot; });
        var openRows = {};
        Object.keys(saved).forEach(function (id) { if (saved[id] && saved[id].open) openRows[id] = saved[id].open; });

        // Le titre (la poignée `handle`) existe AVANT que gridstack ne prenne l'élément :
        // gridstack cherche ses poignées une seule fois, à `makeWidget`, et faute d'en trouver
        // rend TOUTE la brique déplaçable — un glisser dans l'image (redimensionner une zone)
        // devenait, après quelques pixels, un déplacement de la brique (relevé par Fabien,
        // 2026-10-13). D'où l'élément construit à la main plutôt que `addWidget`.
        //
        // La SECTION (titre + corps) est ce qu'une brique apporte dans un panneau : seule, elle
        // remplit le sien ; IMBRIQUÉE, elle passe dans le panneau du groupe — le même élément, la
        // brique n'est jamais remontée. Deux temps : `build` pose les cadres (et reforme les
        // compositions gardées), `mountBrick` monte les briques une fois tout attaché à la page.
        var frames = {};                    // emplacement → {slot, def, el, section, head, body, brick}
        function build(slot, placed) {
            var place = saved[slot.id] || slot;
            var zone = zoneOf(slot, place);
            var el = document.createElement('div');
            el.className = 'grid-stack-item';
            var content = document.createElement('div');
            content.className = 'grid-stack-item-content';
            el.appendChild(content);
            var def = opts.defOf ? opts.defOf(slot) || {} : {};
            var made = Layout.brickSection(opts.titleOf ? opts.titleOf(slot, def) : (def.title || slot.id));
            made.section.dataset.slot = slot.id;
            content.appendChild(made.section);
            var rec = { slot: slot, def: def, el: el, section: made.section, head: made.head, body: made.body,
                        brick: {}, zone: zone, place: placeIn(zone, place, place !== slot) };
            frames[slot.id] = rec;
            watchBand(el);
            if (placed) putSolo(slot.id, rec.place, gridOf(zone));
            return rec;
        }

        /** La page monte la brique (`opts.mount`), la disposition pose ses outils de titre. */
        function mountBrick(rec) {
            if (opts.mount) opts.mount(rec);
            layoutTools(rec);
            watchContent(rec);
            return rec;
        }

        // ── Une brique À LA HAUTEUR DE SON CONTENU (2026-10-28, étape ④ : la card d'entrée, la
        // progression, la barre de la file — une hauteur fixe y laissait un vide, ou faisait défiler
        // une card dépliée dans sa brique). L'emplacement le déclare (`slot.fit`) ; ET toute brique
        // posée dans la COLONNE DU VOLET (2026-10-31, Fabien : « avoir un scroll dans une section
        // d'un volet qui scrolle, ce n'est pas une bonne idée ») — selon la zone où elle EST, pas
        // celle qu'elle déclare : une brique se glisse d'une zone à l'autre. `refit` la retaille au
        // montage, quand son contenu change, quand elle change de zone et quand la disposition se
        // fige ; une brique déclarée `fit` se déplace et se règle en largeur, pas en hauteur
        // (`gs-resize-handles`). Dans une brique composée, elle demande la hauteur qu'elle aurait seule
        // (`refitNest`, plus bas).
        //
        // 2026-11-18 (Fabien : « seules les briques UI succinctes doivent s'auto-ajuster dans le
        // volet droit. Si une brique contient énormément de texte ou d'infos, la brique doit se
        // mettre en mode slide ») — la source ABC posée au volet s'étalait sur toute sa hauteur.
        // Depuis le 2026-12-19, la borne suit la NATURE de hauteur que la brique déclare
        // (`WamaLayout.fitLimit`) : une brique `content` s'y déroule entière, une `fill` ou une
        // `scroll` s'arrête à sa taille utile, au-delà son corps défile. Une hauteur réglée À LA MAIN y tient (`sizedByHand`, gardée par compte avec la disposition) :
        // le recalage la défaisait au fil du geste — la brique clignotait — et la redéroulait au
        // passage suivant en disposition modifiable. Pendant le geste, rien ne la recale.
        //
        // AU CENTRE (2026-12-19, décision de Fabien, voie 1 de l'avis du concile) : la règle est
        // celle de l'interface (`WamaLayout.follows`), la nature lue face au contenant. La hauteur
        // que la PAGE déclare à cet endroit est une hauteur choisie, qui tient pour une `scroll` (la
        // partition au-dessus du transport) et sert de PLANCHER à une `content` (2026-12-20,
        // `WamaLayout.floorOf` : le transport grandit à ses contrôles), sauf ce qu'elle déclare à la
        // hauteur de son contenu (`slot.fit`) ;
        // sans hauteur choisie (ajoutée depuis la palette, venue du volet) une brique qui n'est pas
        // `fill` suit son contenu et c'est la page qui défile.
        // Une rangée ÉPINGLÉE à un bord garde la règle d'avant (l'emplacement le déclare, `slot.fit`) :
        // elle prend la hauteur de son premier panneau (Fabien, 2026-10-28), et une `content` qui y
        // rétrécissait écrasait le panneau composé voisin (`check_surface_nests`, 2026-12-19) — la brique qui y
        // tombe sous le minimum se réduit désormais à son titre (`syncBands`, ci-dessous).
        /** Le nœud gridstack du panneau qui MONTRE la brique `rec` : le sien, ou celui de son groupe
         *  d'onglets quand elle en est l'onglet montré (2026-12-21 : la hauteur d'un groupe suit la
         *  nature de la brique visible) ; null dans une brique composée, ou onglet caché. */
        function shownNode(rec) {
            if (nestHead(rec.slot.id)) return null;
            var key = Layout.tabGroupOf(layout.tabs, rec.slot.id);
            if (!key) return rec.el.gridstackNode;
            return shownTab(key) === rec.slot.id && shells[key] ? shells[key].gridstackNode : null;
        }
        /** La hauteur du panneau `key` est-elle réglée à la main ? Dans un groupe d'onglets, celle de
         *  l'un d'eux vaut pour le groupe : ils n'ont qu'une hauteur, gardée sous la tête (2026-12-22 —
         *  réglée sur un autre onglet que le premier, elle se perdait au rechargement). */
        function handSized(key) { return contentsOf(key).some(function (id) { return sizedByHand[id]; }); }
        function followsContent(rec) {
            var node = shownNode(rec);
            if (rec.resizing || !node || !node.grid) return false;
            // Réduite dans la largeur, son corps est masqué : rien à suivre (`syncBands`).
            if (rec.section.classList.contains('is-narrow')) return false;
            var zone = zoneName(node.grid);
            if (!zone) return !handSized(panelOf(rec.slot.id)) && !!rec.slot.fit;
            return Layout.follows(rec.slot, zone, chosenHeight(rec, zone));
        }
        /** Qui a choisi la hauteur de la brique `rec`, posée dans `zone` : `'hand'`, `'page'` (un
         *  emplacement que la page déclare au centre, et qui y est) ou `''`. */
        function chosenHeight(rec, zone) {
            if (handSized(panelOf(rec.slot.id))) return 'hand';
            return declaredHere(rec, zone) ? 'page' : '';
        }
        /** La page déclare-t-elle la brique `rec` dans la zone `zone` du centre ? */
        function declaredHere(rec, zone) {
            return zone === 'grid' && !rec.slot.added && (rec.slot.zone || 'grid') === 'grid';
        }
        function sized(key, at) {
            var rec = frames[key];
            if (rec && rec.slot.fit && !shells[key]) rec.el.setAttribute('gs-resize-handles', 'e,w');
            // Une brique qui refuse d'être réagencée (`WamaLayout.allows`) : ni glisser ni poignée.
            if (rec && !lets(key, 'move')) at.noMove = true;
            if (rec && !lets(key, 'resize')) at.noResize = true;
            return at;
        }
        /** La brique `id` permet-elle ce geste ? La règle est celle de l'interface. */
        function lets(id, gesture) { return Layout.allows(frames[id] && frames[id].slot, gesture); }
        /** La hauteur que demande le contenu du corps : le bas de son enfant le plus bas, marges
         *  comprises. ⚠ Pas `resizeToContent` de gridstack, qui ne mesure que le PREMIER enfant :
         *  une brique de surface monte les siens directement dans son corps, et certaines font
         *  défiler ce corps (la partition, les segments) — une enveloppe le leur aurait retiré. */
        function contentHeight(body) {
            var bottom = 0;
            Array.prototype.forEach.call(body.children, function (child) {
                if (!child.offsetParent && global.getComputedStyle(child).position !== 'fixed') return;
                bottom = Math.max(bottom, child.offsetTop + child.offsetHeight + marginBelow(child));
            });
            return bottom + (parseFloat(global.getComputedStyle(body).paddingBottom) || 0);
        }
        /** La marge sous `el`, celles qui la TRAVERSENT comprises : la marge basse de son dernier
         *  enfant passe sous lui tant que rien ne l'arrête (ni bordure, ni marge intérieure, ni
         *  défilement, un bloc) — la règle des marges qui fusionnent. Le corps la compte dans ce
         *  qu'il fait défiler, `marginBottom` ne la dit pas : mesuré le 2026-12-21 (rangées de
         *  11,5 px), les réglages de l'anonymizer cachaient ainsi 16 px — la rangée de 46 px les
         *  couvrait jusque-là. */
        function marginBelow(el) {
            var margin = 0;
            for (var e = el; e; e = e.lastElementChild) {
                var css = global.getComputedStyle(e);
                margin = Math.max(margin, parseFloat(css.marginBottom) || 0);
                if (e !== el && css.position !== 'static' && css.position !== 'relative') break;
                if ((parseFloat(css.paddingBottom) || 0) || (parseFloat(css.borderBottomWidth) || 0)
                    || css.display !== 'block' || css.overflow !== 'visible') break;
            }
            return margin;
        }
        /** Recalée sur son contenu — après un changement de contenu, de zone, ou de son titre
         *  (figé, il se masque). Le calcul de gridstack : rangées = (contenu + habillage) / rangée. */
        function refit(rec) {
            var head = rec && nestHead(rec.slot.id);
            if (head) { refitNest(head); return; }
            if (rec && shownOfPanel(panelOf(rec.slot.id)) === rec.slot.id && syncFold(panelOf(rec.slot.id))) return;
            var node = rec && shownNode(rec);
            if (!node || !node.grid || rec.section.hidden || !followsContent(rec)) return;
            var cell = node.grid.getCellHeight(true);
            if (!cell || !node.el.clientHeight) return;
            // L'habillage : ce qui n'est pas le corps. Une brique plus basse que son titre (revenue à l'écran, sa
            // hauteur en train de s'animer) n'a pas de corps : son titre se compte alors lui-même, sinon elle
            // gardait une rangée de moins et défilait en elle-même (2026-12-24).
            var chrome = Math.max(node.el.clientHeight - rec.body.clientHeight,
                                  node.el.clientHeight - rec.section.offsetHeight + rec.head.offsetHeight);
            var rows = Math.max(1, Math.ceil((contentHeight(rec.body) + chrome) / cell));
            var zone = zoneName(node.grid);
            if (sides[zone]) rows = Math.min(rows, panelFitRows(rec, zone, cell));
            // Au centre, une brique qui suit son contenu ne descend pas sous le plancher que la page
            // lui déclare (`WamaLayout.floorOf`, 2026-12-20), et n'a d'autre borne que la hauteur
            // d'une disposition (`maxRows`, celle que le serveur valide).
            rows = Math.min(Math.max(rows, Layout.floorOf(rec.slot, zone, chosenHeight(rec, zone))), MAX_ROWS);
            setRows(node, rows);
        }
        /** Le panneau `node` prend `rows` rangées. Ce n'est pas un geste : la hauteur suit le contenu,
         *  rien ne se garde pour autant. TENU en main, il attend le lâcher : mettre à jour la brique qu'on
         *  glisse casse la fin de geste de gridstack (`_orig` effacé, 2026-12-23). */
        var heldRefit = false;
        function setRows(node, rows) {
            if (rows === node.h) return;
            if (node._moving) { heldRefit = true; return; }
            var was = resetting;
            resetting = true;
            try { node.grid.update(node.el, { h: rows }); } finally { resetting = was; }
        }

        // ── REPLIÉE à son titre (2026-12-23, `WAMA_VOLETS §3-ter`, préalable de la card composée) : un
        // choix — le chevron de son titre —, gardé avec la disposition ; à ne pas confondre avec la bande
        // d'une brique trop petite (`syncBands`), dont elle prend l'allure. Un panneau dont tout ce qu'il
        // montre est replié prend la hauteur de ses titres et retrouve la sienne en se dépliant, réglée à
        // la main comprise ; dans une composition, elle demande son titre et ses sœurs suivent
        // (`WamaLayout.nestAsk`). Rien d'autre ne bouge : c'est une LECTURE, permise figée et sur téléphone.
        /** Les briques que le panneau `key` montre : celles de son contenu, l'onglet montré d'un groupe. */
        function shownIn(key) { return Layout.visibleIds(nesting.treeOf(shownOfPanel(key)), isShown); }
        function isFolded(key) {
            var ids = shownIn(key);
            return ids.length > 0 && ids.every(folds.has);
        }
        /** La hauteur, en rangées, des titres du panneau replié `key` ; 0 tant qu'il ne se mesure pas. */
        function titleRows(key) {
            var el = containerEl(key), content = el.querySelector('.grid-stack-item-content'), one = shownOfPanel(key);
            var bar = content.querySelector(':scope > .wama-brick-tabbar');
            var titles = layout.nests[one] ? Layout.nestAsk(layout.nests[one], nestView(one)) : frames[one].head.offsetHeight;
            return titles > 0 ? rowsFor(titles + (bar ? bar.offsetHeight : 0) + Math.max(0, el.offsetHeight - content.clientHeight)) : 0;
        }
        /** Le panneau `key` à la hauteur de ses titres s'il est replié, à la sienne s'il ne l'est plus —
         *  épinglé aussi, où c'est sa place gardée qui la dit. Vrai s'il est replié. */
        function syncFold(key) {
            var node = containerEl(key).gridstackNode, pinned = pins.docked(key), closed = isFolded(key);
            containerEl(key).classList.toggle('is-collapsed', closed);
            var place = pinned || (node && node.grid ? node : null);
            if (!place || frames[shownOfPanel(key)].resizing) return closed;     // (sous la main, elle ne se recale pas)
            var rows = closed ? titleRows(key) : openRows[key];
            if (closed && rows && openRows[key] === undefined) openRows[key] = place.h;
            if (!closed) delete openRows[key];
            if (rows && pinned) pinned.h = rows;
            else if (rows) setRows(node, rows);
            return closed;
        }
        /** Les briques que montre la brique mère dont `bar` est le titre. */
        function motherShown(bar) { return JSON.parse(bar.dataset.nestIds).filter(isShown); }
        /** Le titre d'une brique MÈRE (`WamaLayout.fillNest`, 2026-12-28) : son nom — l'élément que la page montre
         *  déjà, sinon celui du registre, ou celui que le compte lui a donné —, et le triangle qui replie toutes ses
         *  filles à leur titre. */
        function wireTitle(bar) {
            var key = bar.dataset.nestName, name = bar.dataset.nestTitle || (layout.names || {})[key] || key;
            var own = key && opts.motherTitle && opts.motherTitle(key);
            bar.title = name;
            if (own) {
                bar.classList.add('has-own-title');
                bar.appendChild(own);
                if (own.hasAttribute('data-wama-mother')) return;     // il replie lui-même (l'explorateur)
            } else {
                var title = document.createElement('span');
                title.className = 'wama-brick-title';
                title.textContent = name;
                bar.appendChild(title);
            }
            Layout.foldButton(bar, function () {
                var ids = motherShown(bar);
                api[ids.every(folds.has) ? 'expand' : 'collapse'](ids);
            });
        }
        /** Chaque titre dit si sa brique est repliée : posé avant toute mesure, un corps masqué ne se mesure pas. */
        function paintFolds() {
            Object.keys(shells).forEach(function (key) {
                Layout.ownAll(shells[key], '.wama-nest-title').forEach(function (bar) {
                    var btn = bar.querySelector('.wama-brick-fold'), ids = motherShown(bar);
                    bar.hidden = !ids.length;
                    if (!btn) return;
                    Layout.paintFold(btn, bar.title, ids.length > 0 && ids.every(folds.has));
                    btn.classList.toggle('is-optional', !ids.some(function (id) { return folds.declares(id) || folds.has(id); }));
                });
            });
            Object.keys(frames).forEach(function (id) {
                var section = frames[id].section, on = folds.has(id);
                if (on !== section.classList.contains('is-collapsed')) section.classList.toggle('is-reduced', on);
                section.classList.toggle('is-collapsed', on);
                paintFoldBtn(frames[id], on);
            });
        }
        /** L'opacité de chaque panneau, et des briques qui s'en distinguent (`WamaLayout.paintOpacity`). */
        function paintOpacities() {
            containers().forEach(function (key) {
                Layout.paintOpacity(containerEl(key), membersOf(key).filter(isShown).map(function (id) {
                    return { el: frames[id].section, value: opacities.of(id) };
                }));
            });
        }
        /** Les sections des briques qui en ont, à leur place, et leur poignée quand on peut les ranger. */
        function paintSections() {
            Object.keys(frames).forEach(function (id) {
                var rec = frames[id];
                if (!rec.slot.sections || !rec.body) return;
                if (rec.paintSections) { rec.paintSections(); return; }
                rec.paintSections = Layout.watchSections(rec.body, function () { return sections.of(id); },
                    function () { return may('orderSections') && onFullGrid(); },
                    function (keys, natural) { arranging.orderSections(id, keys, natural); });
            });
        }
        function repainted() { paintOpacities(); paintSections(); persistLayout(); }
        /** « Cadre… » : l'opacité des briques `ids` — une seule, ou toutes celles d'une brique mère. */
        var OPACITY_STEPS = [0, 20, 35, 50, 75, 100];
        function opacityTool(ids) {
            return toolButton('fa-circle-half-stroke', 'Cadre et fond, cadenas fermé…', function (btn) {
                var values = ids.map(opacities.of), homes = ids.map(opacities.declared);
                var alike = function (list) { return list.every(function (one) { return one === list[0]; }); };
                var own = ids.some(function (id) { return layout.opacity[id] !== undefined; });
                var entry = function (label, value, on) {
                    return { icone: on ? 'fas fa-check wama-cm-coche' : 'fas fa-circle-half-stroke', libelle: label,
                             agir: function () { arranging.setOpacity(ids, value); } };
                };
                var home = !alike(homes) ? '' : homes[0] === null
                    ? ' (votre réglage, ' + Layout.accountOpacity() + ' %)' : ' (' + homes[0] + ' %)';
                Layout.menuAt(btn, [entry('Par défaut' + home, null, !own)].concat(OPACITY_STEPS.map(function (step) {
                    return entry(step ? step + ' %' : '0 % : ni cadre ni fond', step, own && alike(values) && values[0] === step);
                })), 'Cadre, cadenas fermé');
            });
        }
        /** La brique `id` se replie-t-elle, disposition figée ? Celle que la page déclare, ou déjà repliée. */
        function mayFold(id) { return may('collapse') || folds.declares(id) || folds.has(id); }
        /** Le CHEVRON du titre, hors des outils de disposition : figée, il reste où la page l'a voulu. */
        function paintFoldBtn(rec, on) {
            var btn = rec.foldBtn, id = rec.slot.id;
            if (!btn) return;
            Layout.paintFold(btn, titleOf(id), on);
            btn.classList.toggle('is-optional', !on && !folds.declares(id));
        }
        /** Les briques `ids` viennent de se replier ou de se déplier : leurs panneaux suivent, et ça se garde. */
        function refolded(ids) {
            paintFolds();
            syncLayoutTools();
            ids.map(panelOf).filter(function (key, i, all) { return all.indexOf(key) === i; })
                .forEach(function (key) { refit(frames[shownOfPanel(key)]); });
            pins.apply();
            queueBands();
            if (onFullGrid()) layout.slots = layoutNow();
            persistLayout();
            emit('resize');
        }
        /** Le panneau `key`, qu'on retaille à `px` de haut, se ROUVRE — « on l'agrandit, elle se rouvre » —,
         *  sauf trop bas pour montrer son corps. Vrai s'il est ouvert. */
        function reopen(key, px) {
            if (!isFolded(key)) return true;
            if (!(px >= Layout.MIN_SIZE)) return false;
            folds.set(shownIn(key), false);
            delete openRows[key];
            paintFolds();
            syncLayoutTools();
            return true;
        }

        // ── La hauteur d'une brique COMPOSÉE (4.2b, 2026-12-23) : la règle est celle de l'interface
        // (`WamaLayout.askOf`, `nestAsk`, `sharesOf`). Ce moteur mesure ce que chaque brique
        // demande, taille le panneau quand il suit ses briques, et pose la part de chacune (`syncBands`).
        /** L'élément où `fillNest` a posé la composition de tête `head` : tout le panneau, ou son onglet. */
        function nestEl(head) {
            var shell = shells[panelOf(head)];
            return shell && (shell.querySelector('[data-tab-content="' + head + '"]')
                             || shell.querySelector('.grid-stack-item-content'));
        }
        /** Ce que la brique `rec` demande dans sa composition, en px : la hauteur qu'elle aurait seule.
         *  Son corps masqué (réduite en bande), la dernière mesurée — sans quoi elle ne demanderait plus
         *  que son titre, et ne se rouvrirait jamais. */
        function measured(rec, zone, chrome) {
            if (rec.body.offsetParent) {
                rec.natural = Math.round(rec.head.getBoundingClientRect().height + contentHeight(rec.body)
                                         + rec.body.offsetHeight - rec.body.clientHeight);
            }
            // Celle qui remplit (`fill`) a, seule, la hauteur de son emplacement, d'où qu'elle vienne — la
            // palette comprise : son contenu n'en a pas à lui.
            var own = declaredHere(rec, zone) || (zone === 'grid' && Layout.heightOf(rec.slot) === 'fill');
            var declared = own && !rec.slot.fit && rec.slot.h > 0
                ? rec.slot.h * CELL_HEIGHT - chrome : 0;
            if (rec.natural === undefined) return declared || null;
            return Layout.askOf(rec.slot, zone, rec.natural, declared, global.innerHeight);
        }
        /** La hauteur du titre de la brique `rec` OUVERTE : réduite, il ne porte plus ses outils à elle, et
         *  juger de sa hauteur d'alors la rouvrirait aussitôt. */
        function openHead(rec) {
            var closed = rec.section.classList.contains('is-reduced');
            if (closed) rec.section.classList.remove('is-reduced');
            var height = rec.head.offsetHeight;
            if (closed) rec.section.classList.add('is-reduced');
            return height;
        }
        /** Ce que l'interface lit de la composition de tête `head` (`view` de `WamaLayout.nestAsk`) ;
         *  `opened` : comme si aucune de ses briques n'était repliée. */
        function nestView(head, opened) {
            var shell = shells[panelOf(head)], node = shell && shell.gridstackNode, asks = {};
            var zone = (node && sideZone(node.grid)) || 'grid';
            // Ce qu'un panneau de la grille prend autour de son contenu : `n` rangées en montrent d'autant moins.
            var chrome = node && node.grid ? shell.clientHeight - shell.querySelector('.grid-stack-item-content').clientHeight : 0;
            return {
                look: function (id) {
                    if (!isShown(id)) return null;
                    if (!asks[id]) {
                        var rec = frames[id], narrow = rec.section.classList.contains('is-narrow');
                        if (!narrow && !opened && folds.has(id)) {
                            var title = rec.head.offsetHeight;
                            return asks[id] = { height: 'content', ask: title, head: title, collapsed: true };
                        }
                        asks[id] = { height: Layout.heightOf(rec.slot), ask: narrow ? null : measured(rec, zone, chrome),
                                     head: narrow ? 0 : openHead(rec) };
                    }
                    return asks[id];
                },
                px: function (rows) { return rows * CELL_HEIGHT - chrome; },
                bar: Array.prototype.reduce.call(shell ? Layout.ownAll(shell, '.wama-brick-tabbar.is-member') : [],
                                                 function (most, bar) { return Math.max(most, bar.offsetHeight); }, 0),
                title: Array.prototype.reduce.call(shell ? Layout.ownAll(shell, '.wama-nest-title') : [],
                                                   function (most, bar) { return Math.max(most, bar.offsetHeight); }, 0),
                limit: dockFrame.clientHeight || global.innerHeight,
            };
        }
        /** Le panneau de la composition `head` suit-il ses briques ? Oui, au centre comme au volet : ils
         *  défilent d'un seul tenant, la composition y grandit — même quand une de ses briques remplit sa
         *  place (`fill`), qui demande alors la hauteur choisie pour elle (`askOf`) : la page défile, pas les
         *  autres briques (question de Fabien sur le centre, 2026-12-23). Non sous une hauteur réglée à la
         *  main, ni dans une ligne épinglée, qui a la sienne. */
        function nestFollows(head) {
            var node = (shells[panelOf(head)] || {}).gridstackNode;
            if (!node || !zoneName(node.grid) || frames[head].resizing) return false;
            return !handSized(panelOf(head));
        }
        function refitNest(head) {
            queueBands();                                   // la part de chacune se relit, même tenu
            if (shownOfPanel(panelOf(head)) !== head || syncFold(panelOf(head))) return;
            var view = nestView(head), el = nestEl(head);
            if (!el || !el.clientHeight || !nestFollows(head)) return;
            var node = shells[panelOf(head)].gridstackNode, ask = Layout.nestAsk(layout.nests[head], view);
            if (!(ask > 0)) return;
            var around = node.el.clientHeight - el.clientHeight;
            setRows(node, Math.min(MAX_ROWS, Math.max(1, Math.ceil((ask + around) / node.grid.getCellHeight(true) - 0.01))));
        }
        /** L'élément de la PART que forment les briques `ids` d'une composition : la section d'une brique,
         *  le conteneur d'une sous-composition. */
        function partEl(ids) {
            if (ids.length === 1) return frames[ids[0]].section;
            var head = nestHead(ids[0]), path = Layout.nestPathOf(layout.nests[head], ids), all = nestEl(head);
            return path && all ? (path.length ? all.querySelector('[data-nest-path="' + path.join('.') + '"]') : all) : null;
        }
        /** `px` de hauteur d'une part de la composition `head`, en rangées d'un panneau qui la montrerait. */
        function rowsIn(head, px) {
            var row = CELL_HEIGHT;
            return px > 0 ? Math.min(MAX_ROWS, Math.max(1, Math.round((px + row - nestView(head).px(1)) / row))) : 0;
        }
        /** La hauteur, en rangées, que la part `ids` aurait SEULE : celle qu'elle montre ; réduite à ses
         *  titres, celle qu'elle demande. */
        function rowsOf(ids) {
            ids = [].concat(ids);
            var head = nestHead(ids[0]), tree = layout.nests[head], el = partEl(ids);
            var closed = !el || !el.offsetHeight || el.classList.contains('is-reduced');
            return rowsIn(head, closed ? Layout.nestAsk(Layout.nestPartAt(tree, Layout.nestPathOf(tree, ids)), nestView(head, true))
                                       : el.offsetHeight);
        }
        /** La largeur d'une colonne de la grille, en px (celle qu'elle aurait, sur une page sans grille). */
        function columnPx() { return grid ? grid.cellWidth() : global.innerWidth / COLUMNS; }
        /** La place que la part `ids` OCCUPE, en colonnes et en rangées ; 0, elle ne se montre pas. */
        function spanOf(ids) {
            var el = partEl(ids);
            return { w: el ? el.offsetWidth / columnPx() : 0, h: el ? rowsIn(nestHead(ids[0]), el.offsetHeight) : 0 };
        }
        /** Le plus de rangées que la brique `rec` prend dans le volet en suivant son contenu (au
         *  moins `LEAST` px) : la borne de sa nature, celle de l'interface (`WamaLayout.fitLimit`). */
        function panelFitRows(rec, zone, cell) {
            var limit = Layout.fitLimit(rec.slot, zone, global.innerHeight);
            return limit === Infinity ? Infinity : Math.max(Math.ceil(LEAST / cell), Math.floor(limit / cell));
        }
        function refitAll() { Object.keys(frames).forEach(function (id) { refit(frames[id]); }); }
        /** Le contenu change de taille (une card dépliée, une liste qui s'allonge) ou d'enfants :
         *  la brique suit — observée quelle que soit sa zone, elle peut changer de zone. Son TITRE
         *  aussi : dans une brique étroite il passe sur deux lignes, le contenu n'en sait rien, et la brique
         *  défilait de quelques pixels en elle-même (2026-12-24). */
        function watchContent(rec) {
            if (!global.ResizeObserver) return;
            var sizes = new global.ResizeObserver(function () { refit(rec); });
            sizes.observe(rec.head);
            var watch = function () {
                Array.prototype.forEach.call(rec.body.children, function (child) { sizes.observe(child); });
            };
            watch();
            if (global.MutationObserver) {
                new global.MutationObserver(function () { watch(); refit(rec); })
                    .observe(rec.body, { childList: true });
            }
        }

        // ── RÉDUITE EN BANDE (B17, marche 2, 2026-12-19 — Fabien y tient) : sous sa taille minimale,
        // une brique ne montre que sa barre de titre ; on l'agrandit, elle se rouvre. La règle est
        // celle de l'interface (`WamaLayout.reduces`, `bandsOf`), lue de la place que son PANNEAU
        // reçoit — seule, sa hauteur ; dans une brique composée, la part de son poids —, jamais de sa
        // taille du moment, que la réduction change : réduite dans une composition, elle rend sa place
        // aux autres (CSS). Une rangée ÉPINGLÉE prend la hauteur de son premier panneau : un panneau composé posé à côté
        // d'un panneau bas y gardait 16 px de corps illisible (48 px, `check_surface_nests`), elle y
        // montre son titre. Relue quand un panneau change de taille, de composition, ou se fige.
        var bandsQueued = false;
        var bandWatch = global.ResizeObserver ? new global.ResizeObserver(function () { queueBands(); }) : null;
        function queueBands() {
            if (bandsQueued) return;
            bandsQueued = true;
            (global.requestAnimationFrame || global.setTimeout)(syncBands);
        }
        /** Le panneau `el` (une brique seule ou composée) : sa taille se suit. */
        function watchBand(el) {
            var content = el.querySelector('.grid-stack-item-content');
            if (bandWatch && content) bandWatch.observe(content);
            queueBands();
        }
        // Dans la LARGEUR (2026-12-20, `WamaLayout.narrows`) : trop étroite, une brique — seule, ou
        // la part de la largeur qu'elle reçoit dans une brique composée (`narrowsOf`) — ne montre que
        // son titre écrit à la verticale (`is-narrow`). Une brique ainsi réduite ne suit plus son contenu, masqué
        // (`followsContent`) : elle garde sa hauteur ; élargie, elle se rouvre et le suit de nouveau.
        function syncBands() {
            bandsQueued = false;
            // La page est passée sur une colonne, ou en est revenue : les outils des titres suivent.
            if (arranged !== null && arranged !== onFullGrid()) { applyLevel(); syncLayoutTools(); }
            var reduced = {}, narrow = {};
            paintFolds();
            containers().forEach(function (key) {
                var el = containerEl(key), content = el.querySelector('.grid-stack-item-content');
                var width = content ? content.clientWidth : 0, node = el.gridstackNode;
                // La largeur que la grille lui DONNE, quand il la rejoint encore : jugé en chemin, un panneau
                // qu'on vient de poser se réduisait le temps d'une image — et le focus de son titre se perdait.
                if (width && node && node.grid) width = Math.max(width, node.w * node.grid.cellWidth() - el.clientWidth + width);
                contentsOf(key).forEach(function (one) {
                    var tree = layout.nests[one];
                    (tree ? Layout.narrowsOf(tree, width) : Layout.narrows(width) ? [one] : [])
                        .forEach(function (id) { narrow[id] = true; });
                });
            });
            var reopened = [];
            Object.keys(frames).forEach(function (id) {
                var was = frames[id].section.classList.contains('is-narrow');
                frames[id].section.classList.toggle('is-narrow', !!narrow[id]);
                // Imbriquée, elle ne demande plus sa hauteur une fois réduite : ses sœurs en décident.
                if (was !== !!narrow[id] && (was || nestHead(id))) reopened.push(frames[id]);
            });
            var follows = function (id) { return !!frames[id] && followsContent(frames[id]); };
            containers().forEach(function (key) {
                var content = containerEl(key).querySelector('.grid-stack-item-content');
                // Un groupe d'onglets : seul le contenu montré a une hauteur, celle du panneau sous sa
                // barre d'onglets.
                var bar = content && content.querySelector(':scope > .wama-brick-tabbar');
                var height = content ? content.clientHeight - (bar ? bar.offsetHeight : 0) : 0;
                var one = shownOfPanel(key), tree = layout.nests[one], view = tree ? nestView(one) : null;
                if (tree && height > 0) {
                    // Un panneau qui suit ses briques leur donne ce qu'elles demandent, même le temps que
                    // la grille l'anime jusqu'à cette hauteur : aucune ne se réduit en chemin.
                    if (nestFollows(one)) height = Math.max(height, Layout.nestAsk(tree, view));
                    Layout.shareNest(nestEl(one), tree, Layout.sharesOf(tree, height, view));
                }
                (tree ? Layout.bandsOf(tree, height, view)
                      : folds.has(one) || Layout.reduces(height, follows(one), openHead(frames[one])) ? [one] : [])
                    .forEach(function (id) { if (!narrow[id]) reduced[id] = true; });
            });
            Object.keys(frames).forEach(function (id) {
                frames[id].section.classList.toggle('is-reduced', !!reduced[id]);
            });
            // Une sous-composition dont toutes les briques sont réduites se replie à leurs titres
            // (`collapsedOf`, décision de Fabien du 2026-12-22).
            Object.keys(layout.nests).forEach(function (key) {
                var shell = shells[panelOf(key)], folded = {};
                if (!shell) return;
                Layout.collapsedOf(layout.nests[key], Object.keys(reduced)).forEach(function (path) { folded[path] = true; });
                Layout.ownAll(shell, '.wama-brick-nest').forEach(function (n) {
                    // (Un groupe d'onglets porte plusieurs compositions : chacune les siennes.)
                    var tab = n.closest('[data-tab-content]');
                    if (tab && tab.dataset.tabContent !== key) return;
                    n.classList.toggle('is-reduced', !!folded[n.dataset.nestPath]);
                });
            });
            reopened.forEach(refit);
        }

        // ── IMBRIQUER des briques en UN panneau : la brique COMPOSÉE, commune à tout moteur depuis le
        // 2026-12-15 (`WamaLayout.nests` — l'arbre, les poids, la tête ; elle remplace la pile le
        // 2026-12-21). Ce moteur pose un panneau seul (`putSolo`) ou composé (`buildShell`) dans sa
        // zone, et l'en retire (`take`).
        layout.nests = layout.nests || {};
        layout.docked = Layout.homeDocks(layout, slots);
        // RETIRER une brique de la page (2026-12-01, `WAMA_VOLETS §3-ter` marche ①) : un geste de
        // DISPOSITION, gardé avec elle (`removed`, `surfaces._clean_removed`). La brique reste
        // montée, garée hors des zones comme un panneau dont le contenu s'est retiré (`syncShown`) :
        // la page la retrouve, rien ne se démonte ; « Par défaut » la ramène.
        layout.removed = layout.removed || [];
        // SUPERPOSER en onglets (2026-12-21, marche 3 de `WAMA_VOLETS §3-ter`) : un groupe est un
        // panneau qui porte plusieurs briques, comme une brique composée, mais une seule visible — l'onglet
        // ouvert (`WamaLayout.superposing`).
        layout.tabs = layout.tabs || {};
        var shells = {};                    // tête → l'élément du panneau composé ou d'un groupe

        // Une brique se résout en DEUX temps, par l'interface (2026-12-22, décision de Fabien : « une
        // brique d'onglet doit pouvoir comporter des sous-briques ») : sa composition, puis le groupe
        // d'onglets où celle-ci — ou elle, seule — est un onglet.
        /** La tête du panneau où est la brique `id` (elle-même, seule). */
        function panelOf(id) { return Layout.panelOf(layout, id); }
        /** La tête de la composition où est la brique `id`, ou null. */
        function nestHead(id) { return Layout.groupOf(layout.nests, id); }
        /** Le contenu que le panneau `key` montre : son onglet montré pour un groupe d'onglets, lui
         *  sinon — une brique seule ou la tête d'une composition, dont le titre porte ses outils. */
        function shownOfPanel(key) { return layout.tabs[key] ? shownTab(key) : key; }
        /** Les contenus du panneau `key` : ses onglets, dans l'ordre, ou lui seul. */
        function contentsOf(key) { return layout.tabs[key] ? layout.tabs[key].ids.slice() : [key]; }
        /** Les briques du contenu de tête `head`. */
        function bricksIn(head) { return layout.nests[head] ? Layout.nestIds(layout.nests[head]) : [head]; }
        /** Les briques du panneau `key`, dans leur ordre (lui seul s'il n'en porte pas d'autres). */
        function membersOf(key) { return [].concat.apply([], contentsOf(key).map(bricksIn)); }
        /** La brique `id` montre-t-elle quelque chose (ni retirée, ni son contenu) ? */
        function isShown(id) { return !!frames[id] && !frames[id].section.hidden && !isRemoved(id); }
        /** Les panneaux de la page : une brique seule, ou la tête d'un panneau composé — hors de ceux qui sont
         *  partis dans une autre fenêtre (`windows`), que la page ne range plus. */
        function containers() {
            return slots.map(function (s) { return s.id; }).filter(function (id) {
                return !!frames[id] && !windows.has(id) && panelOf(id) === id;
            });
        }
        function containerEl(key) { return shells[key] || frames[key].el; }
        // Un panneau dont le contenu s'est RETIRÉ (`setShown`) sort de sa zone, comme épinglé, et y
        // revient à SA place : la grille se referme derrière lui, rien ne se garde.
        var hiddenPlaces = {};              // panneau → {x, y, w, h, grid}
        /** La place d'un panneau dans sa zone, qu'il y soit ou qu'il en soit sorti, épinglé, retiré
         *  ou parti dans une autre fenêtre. */
        function placeOf(key) {
            if (pins.docked(key)) return pins.docked(key);
            if (hiddenPlaces[key]) return hiddenPlaces[key];
            if (windows.placeOf(key)) return windows.placeOf(key);
            var node = containerEl(key).gridstackNode;
            return node ? { x: node.x, y: node.y, w: node.w, h: node.h, grid: node.grid } : null;
        }
        /** SORT un panneau de sa zone : rend sa place, ou null s'il n'est dans aucune. */
        function lift(key) {
            var el = containerEl(key), node = el.gridstackNode;
            if (!node || !node.grid) return null;
            var place = { x: node.x, y: node.y, w: node.w, h: node.h, grid: node.grid };
            node.grid.removeWidget(el, false, false);
            return place;
        }
        /** Le REMET dans sa zone, à `place`. */
        function land(key, place) {
            var el = containerEl(key), at = fit(place, place.grid);
            at.id = key;
            place.grid.el.appendChild(el);
            place.grid.makeWidget(el, sized(key, at));
        }
        function titleOf(id) { return frames[id].head.querySelector('.wama-brick-title').textContent; }
        /** Le nom du contenu de tête `head` : ses briques, celles qu'il montre s'il y en a. */
        function contentLabel(head) { return namesOf(bricksIn(head)); }
        /** Le nom des briques `ids` prises ensemble : celui de la brique mère qu'elles forment, sinon les leurs. */
        function namesOf(ids) {
            var all = nesting.whole(panelOf(ids[0])), part = Layout.nestPartAt(all, Layout.nestPathOf(all, ids) || []);
            if (Layout.titled(part) && Layout.nestIds(part).length === ids.length) return part.title || (layout.names || {})[part.name] || part.name;
            var shown = ids.filter(isShown);
            return (shown.length ? shown : ids).map(titleOf).join(' + ');
        }
        function labelOf(key) { return contentsOf(key).map(contentLabel).join(' | '); }
        /** La place d'une zone : la colonne du volet n'a qu'une colonne. */
        function fit(at, g) {
            return isColumn(g) ? { x: 0, y: at.y, w: 1, h: at.h }
                               : { x: at.x, y: at.y, w: Math.min(at.w, COLUMNS), h: at.h };
        }
        /** La section de la brique `id`, rendue à elle-même : ni poids, ni onglet caché, ni frontière. */
        function sectionOf(id) {
            var section = frames[id].section;
            section.style.removeProperty('--wama-nest-weight');
            section.classList.remove('is-tab-hidden');
            delete section.dataset.tabContent;
            delete section.dataset.nestTab;
            section.querySelectorAll(':scope > .wama-nest-grip').forEach(function (grip) { grip.remove(); });
            return section;
        }
        function putSolo(id, at, g) {
            var rec = frames[id];
            if (at.sized) sizedByHand[id] = true;
            sectionOf(id);
            rec.el.querySelector('.grid-stack-item-content').appendChild(rec.section);
            rec.el.dataset.panel = id;
            g.el.appendChild(rec.el);
            var place = fit(at, g);
            place.id = id;
            g.makeWidget(rec.el, sized(id, place));
        }
        /** Une brique COMPOSÉE (`tree`, une composition de `WamaLayout`) posée en un panneau à `at` :
         *  ses sections, chacune à son poids, dans des conteneurs de leur sens, sans limite de niveaux. */
        function buildShell(tree, at, g) {
            var key = Layout.nestIds(tree)[0];
            if (at.sized) sizedByHand[key] = true;
            var el = document.createElement('div');
            el.className = 'grid-stack-item wama-brick-shell wama-brick-composed';
            el.dataset.panel = key;
            var content = document.createElement('div');
            content.className = 'grid-stack-item-content';
            Layout.fillNest(content, tree, sectionOf, wireTabs);
            el.appendChild(content);
            g.el.appendChild(el);
            var place = fit(at, g);
            place.id = key;
            g.makeWidget(el, place);
            shells[key] = el;
            watchBand(el);
            syncTabs(key);
            return el;
        }
        /** Un groupe d'ONGLETS (`{ids, active}`) posé en un panneau à `at` : une barre d'onglets — son
         *  espace vide est la poignée du groupe entier (Premiere), un onglet se clique pour passer au
         *  premier plan et se glisse pour sortir du groupe (`dragTabs`) — puis les contenus, un seul
         *  montré : la section d'une brique seule, qui garde son titre (ses outils) sans son nom, déjà
         *  sur l'onglet, ou une COMPOSITION (2026-12-22), dont chaque brique garde le sien. */
        function buildTabs(group, at, g) {
            var key = group.ids[0];
            if (at.sized) sizedByHand[key] = true;
            var el = document.createElement('div');
            el.className = 'grid-stack-item wama-brick-shell wama-brick-tabs';
            el.dataset.panel = key;
            var content = document.createElement('div');
            content.className = 'grid-stack-item-content';
            var bar = Layout.tabBar(group.ids.map(bricksIn));
            wireTabs(bar);
            content.appendChild(bar);
            group.ids.forEach(function (id) {
                var tree = layout.nests[id], body = tree ? document.createElement('div') : sectionOf(id);
                if (tree) Layout.fillNest(body, tree, sectionOf, wireTabs);
                body.dataset.tabContent = id;
                content.appendChild(body);
            });
            el.appendChild(content);
            g.el.appendChild(el);
            var place = fit(at, g);
            place.id = key;
            g.makeWidget(el, sized(key, place));
            shells[key] = el;
            syncTabs(key);
            watchBand(el);
            return el;
        }
        /** La barre d'un groupe d'onglets, d'un panneau ou d'une composition — ou le titre d'une brique mère : un clic ouvre, un glisser sort. */
        function wireTabs(bar) {
            if (bar.classList.contains('wama-nest-title')) { wireTitle(bar); return; }
            bar.addEventListener('click', function (ev) {
                var tab = ev.target.closest('.wama-brick-tab');
                if (tab) tabbing.show(JSON.parse(tab.dataset.tabIds));
            });
            dragTabs(bar);
        }
        /** L'onglet MONTRÉ du groupe `key` : l'ouvert, s'il a quelque chose à montrer, sinon le premier
         *  qui en a — un onglet dont toutes les briques sont retirées, ou vides, ne se montre pas. */
        function shownTab(key) {
            return layout.tabs[key] ? Layout.nestIds(Layout.frontTab(nesting.whole(key), isShown))[0] : undefined;
        }
        /** Les barres et les contenus des groupes d'onglets du panneau `key` d'après l'onglet ouvert : le
         *  sien, et ceux de ses compositions. */
        function syncTabs(key) {
            var el = shells[key];
            if (!el) return;
            if (layout.tabs[key]) Layout.paintTabs(el.querySelector('.grid-stack-item-content'), nesting.whole(key), isShown, namesOf);
            contentsOf(key).forEach(function (head) {
                if (layout.nests[head]) Layout.ownAll(nestEl(head), '.wama-brick-nest.is-tabs').forEach(function (n) {
                    var path = n.dataset.nestPath.split('.').map(Number);
                    Layout.paintTabs(n, Layout.nestPartAt(layout.nests[head], path), isShown, namesOf);
                });
            });
        }
        /** Les ONGLETS que la brique `id` ouvre — d'un groupe de sa composition, puis de son panneau —,
         *  chacun par ses briques : ceux dont elle est la première visible. */
        function tabsOf(id) {
            var all = nesting.whole(panelOf(id)), path = Layout.nestPathOf(all, [id]) || [], out = [];
            for (var depth = path.length; depth > 0; depth--) {
                var tab = Layout.nestPartAt(all, path.slice(0, depth));
                if (Layout.nestPartAt(all, path.slice(0, depth - 1)).tabs
                    && Layout.visibleIds(tab, isShown)[0] === id) out.push(Layout.nestIds(tab));
            }
            return out;
        }
        /** La brique `id` est-elle, seule, un onglet ? Elle en sort par son onglet, pas par son titre. */
        function isTab(id) { return tabsOf(id).some(function (ids) { return ids.length === 1; }); }
        /** La brique dont le titre porte les outils du panneau `key` et le tire entier : la première qu'il
         *  montre. */
        function leadOf(key) {
            var head = shownOfPanel(key);
            return Layout.visibleIds(nesting.treeOf(head), isShown)[0] || head;
        }
        // La PART d'un panneau qu'on en tire, son panneau restant en place : `{id, as}` — un onglet
        // entier (`'tab'`, `dragTabs`), une brique de sa composition (`'brick'`, `dragMembers`) ou une de
        // ses sous-compositions (`'block'`, ses briques en `ids`).
        var pulled = null;
        function isPart(id) { return !!pulled && pulled.id === id; }
        /** Les briques de ce qu'on glisse sous le nom `id` : ce qui n'est pas sa propre cible. */
        function mineOf(id) {
            return isPart(id) && pulled.ids ? pulled.ids : [id];
        }
        /** D'où part la part qu'on tire — son onglet, son titre : relâchée là, elle y reste. */
        function homeOf(id) {
            if (!isPart(id)) return null;
            if (pulled.home) return pulled.home();
            var shell = shells[panelOf(id)], mine = JSON.stringify(mineOf(id)), tab = pulled.as === 'tab';
            // Un groupe d'onglets se tire par sa barre, une brique par son titre.
            var el = shell && Array.prototype.filter.call(
                Layout.ownAll(shell, tab ? '.wama-brick-tab' : '.wama-brick-tabbar.is-member, .wama-nest-title'),
                function (n) { return (tab ? n.dataset.tabIds : n.dataset.nestIds) === mine; })[0];
            var one = !tab && !el && mineOf(id).filter(isShown)[0];
            if (one) el = frames[one].head;
            return el ? el.getBoundingClientRect() : null;
        }
        /** Le glisser de la PALETTE (`pins.dragIn`). Une brique RETIRÉE garde sa part dans sa composition,
         *  ou son onglet : cliquée, elle y revient ; TIRÉE, elle en sort et va, SEULE, où on la lâche —
         *  tout son panneau partait avec elle (revérification du 2026-12-22). `home()` : le rectangle de la
         *  palette quand elle est une brique de la page, null sinon — relâchée là, rien ne se pose. */
        function dragFromPalette(id, label, size, home) {
            var stayed = false;
            pulled = { id: id, as: 'brick', home: home };
            var drag = pins.dragIn(id, label, size);
            if (!drag) { pulled = null; return null; }
            return {
                move: drag.move,
                end: function (bring) {
                    pulled = null;
                    return drag.end(function (target) {
                        var home = !!frames[id] && target.kind === 'tabs' && tabbing.together([id], target.tabIds);
                        if (!bring(target)) return false;
                        if (home) {
                            stayed = tabbing.reorder([id], target.index);     // dans son propre groupe
                            return false;
                        }
                        if (nestHead(id)) nesting.detach(id);
                        else tabbing.leave(id);
                        return true;
                    }) || stayed;
                },
                cancel: function () { pulled = null; drag.cancel(); },
            };
        }
        /** Le glisser de l'ONGLET que forment les briques `ids` : il sort de son groupe, ou se replace dans
         *  le sien (`reorder`). */
        function pullTab(ids) {
            var key = keyOf(ids[0]), place = placeOf(key) || { w: FROM_PANEL_W, h: rowsFor(184) };
            var share = Layout.nestShare(nesting.whole(key), ids);
            return pull({ id: ids[0], as: 'tab', ids: ids }, namesOf(ids),
                        { w: Math.max(1, Math.round(place.w * share.w)), h: Math.max(1, Math.round(place.h * share.h)),
                          grid: place.grid }, function (target) {
                if (target.kind === 'tabs' && tabbing.together(ids, target.tabIds)) {
                    tabbing.reorder(ids, target.index);
                    return false;
                }
                return tabbing.leave(ids);
            });
        }
        /** …et le glisser des briques `ids` d'une composition — une fille, ou toute une sous-composition. */
        function pullPart(ids) {
            var id = ids[0], place = placeOf(keyOf(id)) || { w: FROM_PANEL_W, h: rowsFor(184) };
            var share = Layout.nestShare(layout.nests[nestHead(id)], ids);
            return pull({ id: id, as: ids.length > 1 ? 'block' : 'brick', ids: ids }, namesOf(ids),
                        { w: Math.max(1, Math.round(place.w * share.w)), h: rowsOf(ids) || 1, grid: place.grid },
                        function () { nesting.detach(ids); return true; });
        }
        /** Tire la part `part` de son panneau (`pins.dragIn`), à la souris comme au clavier ; `bring` l'en sort. */
        function pull(part, label, size, bring) {
            pulled = part;
            var drag = pins.dragIn(part.id, label, size, 'unnest');       // sa brique est déjà sur la page
            if (!drag) { pulled = null; return null; }
            return {
                move: drag.move,
                end: function () { pulled = null; return drag.end(bring); },
                cancel: function () { pulled = null; drag.cancel(); },
            };
        }
        /** Glisser un ONGLET le sort de son groupe — vers un autre titre, une frontière, une case de
         *  la page —, ou le replace dans le sien (`reorder`) : le chemin du glisser de la palette
         *  (`pins.dragIn`), dont `bring` est ici la sortie du groupe. Disposition modifiable seulement,
         *  et dans la page : parti dans une autre fenêtre, un groupe ne se range pas. */
        function dragTabs(bar) {
            if (!global.WamaGestures) return;
            global.WamaGestures.track(bar, {
                touchAction: false, threshold: 6,
                start: function (ev) {
                    var tab = ev.target.closest('.wama-brick-tab');
                    if (!tab || !may('leaveTab') || !lets(tab.dataset.tab, 'leaveTab')
                        || windows.has(keyOf(tab.dataset.tab))) return false;
                    return { ids: JSON.parse(tab.dataset.tabIds), drag: null };
                },
                move: function (ev, c) {
                    c.drag = c.drag || pullTab(c.ids);
                    if (c.drag) c.drag.move(ev.clientX, ev.clientY);
                },
                end: function (ev, c, how) {
                    if (c.drag) c.drag[how.cancelled ? 'cancel' : 'end']();
                },
            });
        }
        /** Glisser le titre d'une brique FILLE la sort de sa composition et la pose où on la lâche,
         *  avec la grammaire de tout lâcher (décision de Fabien du 2026-12-22 : « déplacer une brique
         *  fille pour la placer directement au niveau supérieur ou inférieur ») — la bande d'une
         *  brique mère la remonte d'un niveau, l'intérieur d'une sœur la descend, ailleurs elle va où
         *  irait un panneau. Le chemin de l'onglet (`dragTabs`), dont `bring` est ici `detach`. Le
         *  titre de la brique de TÊTE tire tout le panneau ; dans un groupe d'onglets, où la barre tire
         *  le panneau et l'onglet sa composition, il n'est que le sien (`is-member`). Une
         *  SOUS-COMPOSITION se tire d'un bloc par la poignée que porte le titre de sa première brique
         *  (`BLOCK_GRIP`, décision de Fabien du 2026-12-23) : le même geste. Un groupe d'onglets d'une
         *  composition se tire aussi par le vide de sa barre, comme celui d'un panneau. */
        function dragMembers(zone) {
            if (!global.WamaGestures) return;
            global.WamaGestures.track(zone, {
                touchAction: false, threshold: 6,
                start: function (ev) {
                    var block = may('unnest') && ev.target.closest(BLOCK_GRIP);
                    if (block) return { ids: JSON.parse(block.dataset.nestIds), drag: null };
                    if (!may('unnest') || ev.target.closest('button, select, input, textarea, a')) return false;
                    var head = ev.target.closest(MEMBER_HEAD), section = head && head.closest('.wama-brick-section');
                    if (head && head.dataset.nestIds) {
                        var group = JSON.parse(head.dataset.nestIds);
                        // Une brique mère qui EST un onglet en sort par son titre comme par son onglet.
                        if (bricksIn(nestHead(group[0])).length === group.length) {
                            return lets(group[0], 'leaveTab') ? { ids: group, drag: null, tab: true } : false;
                        }
                        return group.every(function (one) { return lets(one, 'unnest'); }) ? { ids: group, drag: null } : false;
                    }
                    var id = section && section.dataset.slot;
                    if (!id || !frames[id] || !nestHead(id) || !lets(id, 'unnest')) return false;
                    return { ids: [id], drag: null };
                },
                move: function (ev, c) {
                    c.drag = c.drag || (c.tab ? pullTab : pullPart)(c.ids);
                    if (c.drag) c.drag.move(ev.clientX, ev.clientY);
                },
                end: function (ev, c, how) {
                    if (!c.drag) return;
                    if (how.cancelled) { c.drag.cancel(); return; }
                    // Relâchée sur sa poignée, elle reste où elle est : ce n'est pas un clic.
                    justPulled = true;
                    setTimeout(function () { justPulled = false; }, 0);
                    c.drag.end();
                },
            });
        }
        var justPulled = false;
        /** Ce que le titre de `id` laisse PRENDRE au clavier, du plus petit au plus grand : `[{icon, said,
         *  pull}]` — ce que la souris y tire : la brique hors de sa composition, une sous-composition
         *  qu'elle ouvre, l'onglet, le panneau entier (`syncLayoutTools` lit les mêmes règles). */
        function takeable(id) {
            var out = [], key = panelOf(id), head = nestHead(id), tree = head ? layout.nests[head] : null;
            if (!onFullGrid() || windows.has(key) || !isShown(id)) return out;
            if (tree && !isTab(id) && lets(id, 'unnest')) {
                out.push({ icon: 'fa-puzzle-piece', said: 'La brique « ' + titleOf(id) + ' »', pull: function () { return pullPart([id]); } });
            }
            if (tree) blocksOf(id, tree).forEach(function (ids) {
                out.push({ icon: 'fa-grip-vertical', said: 'Le bloc « ' + namesOf(ids) + ' »', pull: function () { return pullPart(ids); } });
            });
            if (lets(id, 'leaveTab')) tabsOf(id).forEach(function (ids) {
                out.push({ icon: 'fa-folder', said: 'L’onglet « ' + namesOf(ids) + ' »', pull: function () { return pullTab(ids); } });
            });
            if (leadOf(key) === id && lets(key, 'move')) {
                out.push({ icon: 'fa-window-maximize', said: 'Le panneau entier', pull: function () { return pins.dragPanel(key); } });
            }
            return out;
        }
        /** Les sous-compositions que la brique `id` OUVRE, la plus extérieure d'abord. */
        function blocksOf(id, tree) {
            return Layout.nestBlocks(tree).filter(function (ids) {
                var part = Layout.nestPartAt(tree, Layout.nestPathOf(tree, ids));
                return Layout.visibleIds(part, isShown)[0] === id && ids.every(function (one) { return lets(one, 'unnest'); });
            });
        }
        /** Les groupes SANS nom que la brique `id` ouvre, le plus extérieur d'abord, chacun par ses briques : le
         *  panneau entier — un onglet compris — et ses sous-compositions, sans les groupes d'onglets, dont chaque onglet
         *  dit déjà le sien. */
        function unnamedGroups(id, tree) {
            var whole = Layout.visibleIds(tree, isShown)[0] === id ? [Layout.nestIds(tree)] : [];
            return whole.concat(blocksOf(id, tree)).filter(function (ids) {
                var part = Layout.nestPartAt(tree, Layout.nestPathOf(tree, ids));
                return !part.tabs && !Layout.titled(part) && ids.every(function (one) { return lets(one, 'rename'); });
            });
        }
        /** « Nommer ce groupe » : le seul se nomme ; sinon un menu demande lequel. */
        function nameGroup(groups, btn) {
            if (groups.length === 1) askGroupName(groups[0], '');
            else Layout.menuAt(btn, groups.map(function (ids) {
                return { icone: 'fas fa-tag', libelle: namesOf(ids), agir: function () { askGroupName(ids, ''); } };
            }), 'Nommer quel groupe ?');
        }
        function askGroupName(ids, name) {
            global.WamaApp.ask({ title: name ? 'Renommer ce groupe' : 'Nommer ce groupe', danger: false,
                                 text: name ? 'Sans nom, le titre au-dessus de ces briques s’en va.'
                                            : 'Un titre se met au-dessus de ces briques : il les tire et les replie ensemble.',
                                 okLabel: name ? 'Renommer' : 'Nommer',
                                 input: { label: 'Nom du groupe', value: name } }).then(function (said) {
                if (said.ok) api.rename(ids, said.value);
            });
        }
        /** « Placer… » : la seule chose à prendre se prend ; sinon un menu demande laquelle. */
        function placeFrom(id, btn) {
            var take = function (what) {
                pins.place(what.pull(), frames[id].head.getBoundingClientRect(), function () {
                    // Ses outils ont été reposés : le focus revient au même bouton, où que soit la brique.
                    var again = frames[id].head.querySelector('.wama-brick-place');
                    if (again) again.focus();
                });
            };
            var list = takeable(id);
            if (list.length === 1) take(list[0]);
            else if (list.length) Layout.menuAt(btn, list.map(function (what) {
                return { icone: 'fas ' + what.icon, libelle: what.said, agir: function () { take(what); } };
            }), 'Placer');
        }
        /** La FRONTIÈRE de deux sœurs (`grip`, posée par `fillNest`) : la composition, et de part et
         *  d'autre les briques de chaque part — `before`, la sœur montrée la plus proche avant elle. */
        function sistersAt(grip) {
            var tab = grip.closest('[data-tab-content]');
            var head = tab ? tab.dataset.tabContent : grip.closest('[data-panel]').dataset.panel;
            var tree = layout.nests[head], path = grip.dataset.nestPart.split('.').map(Number);
            var mother = tree && Layout.nestPartAt(tree, path.slice(0, -1)), kids = mother && (mother.rows || mother.columns);
            if (!kids) return null;
            var at = path[path.length - 1], before = kids.slice(0, at).map(Layout.nestIds)
                .filter(function (ids) { return ids.some(isShown); }).pop();
            return before ? { head: head, tree: tree, rows: !!mother.rows, before: before, after: Layout.nestIds(kids[at]) } : null;
        }
        /** TIRER la frontière de deux sœurs (décision de Fabien du 2026-12-23) : le geste du bord d'un
         *  panneau, dans une brique composée. L'une sous l'autre, celle du dessus prend la hauteur tirée ;
         *  côte à côte, elles se partagent leur largeur. Un DOUBLE-CLIC rend sa hauteur au contenu — sur
         *  une frontière, celle des deux sœurs ; sur la poignée d'un panneau, la sienne (relevé de Fabien
         *  du même jour : des réglages dont la hauteur avait été réglée défilaient en eux-mêmes, et seul
         *  « Par défaut », pour toute la page, la leur rendait). */
        function dragBorders(zone) {
            zone.addEventListener('dblclick', function (ev) {
                if (!may('resize')) return;
                var grip = ev.target.closest('.wama-nest-grip'), handle = ev.target.closest('.ui-resizable-handle');
                if (grip) {
                    var pair = sistersAt(grip);
                    if (pair && pair.rows) [pair.before, pair.after].forEach(function (ids) { api.resizePart(ids, { h: 'content' }); });
                } else if (handle && !handle.matches('.ui-resizable-e, .ui-resizable-w')) {
                    api.resize(handle.closest('[data-panel]').dataset.panel, { h: 'content' });
                }
            });
            if (!global.WamaGestures) return;
            global.WamaGestures.track(zone, {
                touchAction: false, threshold: 2,
                start: function (ev) {
                    var grip = may('resizePart') && onFullGrid() && ev.target.closest('.wama-nest-grip');
                    var c = grip && sistersAt(grip);
                    if (!c || !c.before.concat(c.rows ? [] : c.after).every(function (id) { return lets(id, 'resizePart'); })) return false;
                    var el = partEl(c.before);
                    c.from = c.rows ? el.offsetHeight : el.offsetWidth;
                    c.closed = c.before.every(folds.has);
                    return c;
                },
                move: function (ev, c, d) {
                    nesting.resize(c.before, c.rows ? { h: rowsIn(c.head, Math.max(1, c.from + d.dy)) }
                                                     : { w: Math.max(1, c.from + d.dx) / columnPx(), edge: 'e' });
                },
                end: function (ev, c, how) {
                    if (how.cancelled) {
                        layout.nests[c.head] = c.tree;
                        if (c.closed) folds.set(c.before, true);         // rouverte en la tirant
                        paintFolds();
                        refitNest(c.head);
                        return;
                    }
                    if (how.moved) { settle(); emit('resize'); }
                },
            });
        }
        /** Retire un panneau de sa zone (sans détruire ses briques) : rend sa place et sa zone. Une
         *  hauteur réglée à la main part avec elle (`sized`) ; où elle se repose, c'est la pose qui le dit. */
        function take(key) {
            var el = containerEl(key), node = el.gridstackNode, place = placeOf(key), byHand = handSized(key);
            contentsOf(key).forEach(function (id) { delete sizedByHand[id]; });
            var g = (place && place.grid) || zones[0];
            // Repliée, elle part avec la hauteur qu'elle a dépliée.
            var at = place ? { x: place.x, y: place.y, w: place.w, h: openRows[key] || place.h }
                           : { x: 0, y: 0, w: Math.round(COLUMNS / 3), h: rowsFor(184) };   // un tiers de la grille, 184 px
            if (node && node.grid) node.grid.removeWidget(el, false, false);
            if (el.parentNode) el.parentNode.removeChild(el);
            pins.forget(key, el);
            el.hidden = false;
            delete shells[key];
            delete hiddenPlaces[key];
            delete openRows[key];
            if (byHand) at.sized = true;
            return { at: at, grid: g };
        }
        /** Un geste mené SANS enregistrer à chaque pas (les compositions, les fenêtres, les bords) : la
         *  disposition se garde une fois, à la fin. */
        function quietly(fn) {
            var was = resetting;
            resetting = true;
            try { fn(); } finally { resetting = was; }
        }
        /** Les colonnes LIBRES du côté `side` (`left`, `right`) de `place` (`{x, y, w, h, grid}`), sur
         *  toute sa hauteur — sans compter le panneau `skip` (celui qu'on glisse) : imbriquées côte à
         *  côte, deux briques y gardent chacune leur largeur (décision de Fabien du 2026-12-22). Rien
         *  dans la colonne du volet ni hors d'une grille. */
        function room(place, side, skip) {
            var g = place && place.grid;
            if (!g || isColumn(g) || !g.engine) return 0;
            return Layout.freeColumns(g.engine.nodes.filter(function (n) {
                return !(n.el && skip && !isPart(skip) && n.el.dataset.panel === skip);
            }), place, side, g.getColumn());
        }
        /** Les panneaux ont changé de forme (une composition, des onglets) : la disposition se garde, la
         *  hauteur d'un groupe suit la brique qu'il montre, la part de chacune se relit. */
        function rearranged() {
            // Désépinglé, il regagne sa zone avant que `syncShown` ne l'y gare.
            if (undockEmpty()) pins.apply();
            Object.keys(layout.nests).forEach(refitNest);
            if (onFullGrid()) layout.slots = layoutNow();
            Object.keys(layout.tabs).forEach(function (key) { refit(frames[shownTab(key)]); });
            syncLayoutTools();
            syncShown();
            pins.apply();
            persistLayout();
            queueBands();
            emit('resize');
        }
        /** Un panneau dont TOUTES les briques sont retirées n'a plus rien à épingler — la règle du
         *  serveur (`clean_layout`), après une croix comme après un « Détacher » —, sauf celui que la page
         *  DÉCLARE là (`slot.dock`, la palette) : il y reviendra. Vrai si l'un d'eux a quitté son bord. */
        function undockEmpty() {
            var left = containers().filter(function (key) {
                var edge = Docks.edgeOf(layout.docked, key);
                return edge && frames[key].slot.dock !== edge && membersOf(key).every(isRemoved);
            });
            left.forEach(function (key) { layout.docked = Docks.without(layout.docked, key); });
            return left.length > 0;
        }
        /** La largeur `w` d'un panneau de la zone `from`, dite dans la zone `to` : venu du volet, qui n'a
         *  qu'une colonne, il prend au centre celle d'une colonne de droite (`FROM_PANEL_W`). */
        function widthIn(w, from, to) {
            return Layout.widthIn(w, isColumn(from), isColumn(to), COLUMNS);
        }
        // Poser un panneau — seul, composé ou en onglets — : ce que ce moteur fournit aux deux briques
        // communes (`WamaLayout.placing`).
        var placer = { layout: layout, placeOf: placeOf, isShown: isShown, take: take, solo: putSolo, nest: buildShell,
                       tabs: buildTabs, quietly: quietly, wide: onFullGrid, front: shownTab };
        var nesting = Layout.nests(Object.assign({}, placer, {
            maxRows: MAX_ROWS, room: room, widthIn: widthIn, rowsOf: rowsOf, renested: rearranged,
            spanOf: spanOf, reshared: function (head) { paintFolds(); refitNest(head); }, grows: nestFollows, folds: folds,
        }));
        // SUPERPOSER : commun à tout moteur (`WamaLayout.superposing` — l'ordre des onglets, l'onglet
        // ouvert, la tête) ; ce moteur pose un groupe (`buildTabs`) et montre l'onglet ouvert.
        var tabbing = Layout.superposing(Object.assign({}, placer, {
            // L'onglet ouvert change : une préférence de LECTURE, gardée figée aussi — la hauteur du
            // panneau suit la nature de la brique montrée.
            shown: function (key) {
                syncTabs(key);
                refit(frames[shownOfPanel(key)]);
                syncLayoutTools();
                queueBands();
                persistLayout();
                emit('resize');
            },
            retabbed: rearranged,
        }));

        // Les AUTRES FENÊTRES : communes à tout moteur depuis le 2026-12-15 (`WamaLayout.windows`) ;
        // ce moteur sort le panneau de sa zone (`lift`) et l'y remet (`bringBack`).
        var windows = Layout.windows({
            elementOf: containerEl, labelOf: labelOf, lift: lift, bringBack: bringBack,
            docked: function (key) { return !!pins.docked(key); },
            quietly: quietly,
            opened: function () { syncLayoutTools(); pins.apply(); tellBricks(); },
            closed: function () { syncShown(); pins.apply(); syncLayoutTools(); tellBricks(); },
            resized: function () { emit('resize'); },
        });
        // Un VOLET aussi (2026-12-25) : l'élément entier, ses sections et ses onglets avec lui. Sa place dans la
        // page est celle qu'il avait dans le document ; son bord, lui, est dans la disposition.
        var sideWindows = Layout.windows({
            elementOf: sideEl, labelOf: function (id) { return pins.covers[id].name; }, quietly: quietly,
            docked: function () { return false; },
            lift: function (id) { return { parent: sideEl(id).parentNode, next: sideEl(id).nextSibling }; },
            bringBack: function (id, at) { at.parent.insertBefore(sideEl(id), at.next); },
            opened: movedAway, closed: movedAway,
            resized: function () { emit('resize'); },
        });
        /** Un volet est parti dans une autre fenêtre, ou en revient : la page prend sa place, ou la lui rend. */
        function movedAway() {
            Object.keys(pins.covers).forEach(function (id) { global.WamaPanels.sendAway(Layout.SIDE_PANELS[id], sideWindows.has(id)); });
            applyLevel();
            pins.apply();
            tellBricks();
        }
        /** L'élément du volet `id` : retenu, pour le retrouver aussi parti dans une autre fenêtre. */
        function sideEl(id) { return pins && pins.covers[id] ? pins.covers[id].el : global.WamaPanels ? global.WamaPanels.panelOf(Layout.SIDE_PANELS[id]) : null; }
        /** La zone `g` est-elle là où l'on peut viser : ni dans une autre fenêtre, ni dans un volet qu'un onglet
         *  couvre ? */
        function inSight(g) {
            var id = Layout.SIDE_ZONES[sideZone(g)];
            return !id || !pins.covers[id] || pins.sideShown(id);
        }

        // ── Les BORDS d'épinglage (cadre fixe, lignes, poignée, menu de l'épingle) : communs à tout
        // moteur depuis le 2026-12-15 (`WamaLayout.edges`). Ce moteur ne fournit que de quoi SORTIR
        // un panneau de sa zone et l'y REMETTRE, et la taille d'une case.
        var pins = Layout.edges({
            layout: layout, dockEdges: opts.dockEdges,
            frameHost: opts.frameHost || (page === root ? root.parentNode : page),
            panels: containers, elementOf: containerEl, lift: lift, land: land,
            span: function (place, side) {
                return side ? { field: 'w', unit: place.grid.cellWidth(),
                                max: (isColumn(place.grid) ? 1 : COLUMNS) - place.x }
                            : { field: 'h', unit: CELL_HEIGHT, max: MAX_ROWS };
            },
            wide: function () { return onFullGrid(); }, sidesWide: sidesWide,
            rowWidthOf: function (id) { return frames[id].def.rowWidth; },
            labelOf: labelOf, shownOf: shownOf,
            openWindow: openWindowGesture, sideAway: sideWindows.has,
            titles: pageTitles, cellAt: cellTarget, placeOf: placeOf, superpose: tabbing.superpose,
            // IMBRIQUER (marche 4, 2026-12-21) : du côté visé d'une brique, de la page ou épinglée
            // (`target`, `side`) — dans un groupe d'onglets, en l'onglet montré (2026-12-22) ; sous le
            // panneau tout entier sans visée (le menu, le cadre d'un panneau épinglé). Un groupe y entre
            // comme une brique (2026-12-23).
            nest: function (own, other, at, target, side) {
                nesting.nest(own, other, target == null ? null : target, side, at);
            },
            sections: pageSections, room: room, reaches: inPanel, view: seenArea, pinSide: pinSide, homeOf: homeOf, mineOf: mineOf, lets: lets, mayPin: mayPin,
            moveTo: moveTo,
            // Un VOLET reçoit des panneaux en onglets, dans son titre ; l'onglet qu'il montre est une lecture.
            sideEl: sideEl,
            fronted: function () { showSidePanels(); queueBands(); persistLayout(); emit('resize'); },
            showTab: function (ids) { return tabbing.show(ids); },
            seams: seamTargets, insert: insertAt,
            keyOf: panelOf,
            quietly: quietly,
            pinned: function () { showSidePanels(); syncLayoutTools(); persistLayout(); },
            keep: function () { if (onFullGrid()) layout.slots = layoutNow(); persistLayout(); },
            reopen: reopen,
            resized: function () { emit('resize'); },
        });
        var dockFrame = pins.frame;
        showFrozen(!!layout.frozen);
        [root].concat(SIDES.map(function (zone) { return sideRoots[zone]; }), dockFrame,
                      Object.keys(pins.covers).map(function (id) { return pins.covers[id].region; })).filter(Boolean).forEach(function (zone) { dragMembers(zone); dragBorders(zone); });

        /** Un bouton de titre. `pulls` : il se TIRE aussi (le geste commun lit l'appui, qu'il laisse donc
         *  passer ; la grille, elle, ne part jamais d'un bouton). */
        function toolButton(icon, title, fn, pulls) {
            var b = Layout.headButton(icon, title, function () { if (!pulls || !justPulled) fn(b); });
            if (!pulls) b.addEventListener('mousedown', function (e) { e.stopPropagation(); });
            return b;
        }
        function layoutTools(rec) {
            rec.foldBtn = Layout.foldButton(rec.head, function () {
                arranging[folds.has(rec.slot.id) ? 'expand' : 'collapse'](rec.slot.id);
            });
            rec.foldBtn.addEventListener('mousedown', function (e) { e.stopPropagation(); });
            paintFoldBtn(rec, folds.has(rec.slot.id));
            var box = document.createElement('span');
            box.className = 'wama-brick-layout-tools';
            rec.head.appendChild(box);
            rec.layoutTools = box;
            if (rec.slot.dockable === false) return;
            // C'est le PANNEAU qui s'épingle : sa tête, celle de son groupe d'onglets aussi.
            rec.dockBtn = toolButton('fa-thumbtack', '', function (b) { pins.menu(keyOf(rec.slot.id), b); });
            rec.dockBtn.classList.add('wama-brick-dock');
            rec.head.appendChild(rec.dockBtn);
        }

        /** Le panneau `key` s'épingle-t-il ? Pas quand sa brique dit non (`dockable: false`, ou non
         *  déplaçable) — le menu, le glisser et le geste nommé lisent la même règle. */
        function mayPin(key) { return lets(key, 'pin'); }
        /** Une brique qui DÉCLARE son épingle (`UIBrick.dockable`, le transport) l'offre figée aussi. */
        function declaresPin(id) { return frames[id].slot.dockable === true; }
        /** …et disposition FIGÉE ? Une brique qui le déclare (le transport), ou un panneau déjà épinglé
         *  — ce que montre l'épingle de son titre. */
        function keepsFrozen(key) {
            return may('pin') || (may('resize') && (!!Docks.edgeOf(layout.docked, key)
                || membersOf(key).some(declaresPin)));
        }
        function openNestMenu(key, btn) {
            // Seuls les panneaux qui se laissent imbriquer (`WamaLayout.allows`) — le glisser vers un
            // titre suit la même règle (`pageTitles`).
            // Un groupe d'onglets reçoit en son onglet ouvert ; il entre entier.
            var others = containers().filter(function (k) {
                return shownOf(k) && lets(k, 'nest') && nesting.can(key, k);
            });
            Layout.menuAt(btn, others.length ? others.map(function (k) {
                return { icone: 'fas fa-object-group', libelle: labelOf(k),
                         agir: function () { nesting.join(key, k); } };
            }) : [{ vide: true, libelle: 'Aucun autre panneau sur la page' }],
            'Imbriquer dans ce panneau');
        }

        // ── Un panneau dont le contenu se RETIRE (2026-10-28, le volet des pages d'apps : l'aperçu
        // est masqué tant que rien n'est sélectionné, les infos aussi) ne laisse pas de trou : il
        // sort de sa zone — la grille se referme — et y revient à SA place. Épinglé, il se cache
        // dans sa ligne. Un panneau composé reste tant qu'une de ses briques a quelque chose à montrer. Ce
        // n'est pas un geste de l'utilisateur : rien ne se garde.
        /** Le panneau `key` (brique seule ou composée) a-t-il quelque chose à montrer ? */
        function shownOf(key) {
            return membersOf(key).some(isShown);
        }
        function isRemoved(id) { return layout.removed.indexOf(id) >= 0; }
        /** Une brique a quitté la page, y est revenue ou s'y est ajoutée : la palette se relit. */
        function tellBricks() { document.dispatchEvent(new CustomEvent('wama:bricks')); }
        /** Les briques que le compte a AJOUTÉES, par leur clé au registre — ce qui se garde. */
        function addedNow() {
            return slots.filter(function (s) { return s.added && !isRemoved(s.id); })
                .map(function (s) { return s.brick; });
        }
        /** Une brique retirée d'un panneau composé se masque dans son panneau ; seule, le panneau se gare. */
        function syncRemoved() {
            Object.keys(frames).forEach(function (id) {
                frames[id].section.style.display = isRemoved(id) ? 'none' : '';
            });
            syncAllTabs();
        }
        /** Chaque groupe d'onglets d'après ce que ses briques montrent : un onglet retiré, ou dont le
         *  contenu s'est retiré, n'a plus d'onglet, et un autre passe au premier plan. */
        function syncAllTabs() { Object.keys(shells).forEach(syncTabs); }
        /** La croix d'un titre : la brique `id` quitte la page — disposition modifiable seulement.
         *  Un panneau dont toutes les briques sont retirées quitte aussi son bord (`undockEmpty`). */
        function removeBrick(id) {
            if (!may('remove') || isRemoved(id) || !lets(id, 'remove')) return;
            layout.removed = layout.removed.concat([id]);
            undockEmpty();
            syncRemoved();
            pins.apply();                   // désépinglé, il regagne sa zone pour s'y garer
            syncShown();
            syncLayoutTools();
            if (onFullGrid()) layout.slots = layoutNow();
            persistLayout();
            tellBricks();
        }
        // ── POSER une brique (2026-12-05, la palette) ──────────────────────────────────────────
        /** Une brique retirée REVIENT, à son rang — disposition modifiable seulement. Vrai si elle
         *  est revenue. */
        function putBack(id) {
            if (!may('putBack') || !frames[id] || !isRemoved(id)) return false;
            layout.removed = layout.removed.filter(function (other) { return other !== id; });
            syncRemoved();
            syncShown();
            settle();
            return true;
        }
        /** Une brique que la page ne déclare pas S'AJOUTE, sous les autres : `slot`, tel que le
         *  serveur l'a composé (`volet.palette`). Déjà ajoutée puis retirée, elle revient. */
        function add(slot) {
            if (frames[slot.id]) return putBack(slot.id);
            if (!may('add') || !grid || !onFullGrid()) return false;
            var rec;
            slots.push(slot);
            building = true;                     // sa pose n'est pas un geste : elle se garde à la fin
            try {
                rec = build(Object.assign(slot, { y: grid.getRow() }), true);
                mountBrick(rec);
            } finally { building = false; }
            settle();
            emit('resize');
            return true;
        }
        function settle() {
            pins.apply();
            syncLayoutTools();
            if (onFullGrid()) layout.slots = layoutNow();
            persistLayout();
            tellBricks();
        }
        // Retiré, il reste DANS la page, garé à l'abri des zones : la page qui l'a masqué le
        // retrouve par son identifiant pour le montrer de nouveau (l'inspecteur, `getElementById`).
        var parking = document.createElement('div');
        parking.className = 'wama-brick-parking';
        parking.hidden = true;
        dockFrame.parentNode.appendChild(parking);
        /** Le RANG d'un panneau dans sa zone — ce qui ne bouge pas quand un panneau se retire : lu dans la
         *  disposition gardée de cette zone (`WamaLayout.slotRank`), dans la déclarée quand rien n'y est gardé. */
        function rankOf(key, across, zone) {
            var place = frames[key].slot;
            return Layout.slotRank(key, keptIn(zone), slots.map(function (slot) { return slot.id; }), across)
                || (across ? Layout.acrossRank(place) : [place.y, place.x, 0]).concat(0, slots.indexOf(place));
        }
        var before = Layout.beforeRank;
        /** Les places que la disposition garde au volet de zone `zone` sont-elles celles d'une bande ? */
        function keptAcross(zone) { return Layout.isAcross(keptIn(zone)); }
        /** Les panneaux `keys` de la zone `zone` d'un volet, dans l'ordre que la disposition garde : d'un bord
         *  à l'autre quand elle les a rangés en bande. */
        function inRank(zone, keys) {
            var band = keptAcross(zone);
            return keys.sort(function (a, b) { return before(rankOf(a, band, zone), rankOf(b, band, zone)) ? -1 : 1; });
        }
        /** Tous les panneaux de la zone `zone` d'un volet, dans l'ordre : ceux qu'on voit, `shown`, tels qu'ils
         *  sont ; ceux que la page masque, chacun derrière celui qu'il suivait. */
        function panelOrder(zone, shown) {
            var ids = Object.keys(shown).sort(function (a, b) { return shown[a].y - shown[b].y || shown[a].x - shown[b].x; });
            var all = inRank(zone, ids.concat(hiddenIn(zone)));
            hiddenIn(zone).sort(function (a, b) { return all.indexOf(a) - all.indexOf(b); }).forEach(function (key) {
                var at = 0;
                ids.forEach(function (id, i) { if (all.indexOf(id) < all.indexOf(key)) at = i + 1; });
                ids.splice(at, 0, key);
            });
            return ids;
        }
        function hiddenIn(zone) {
            return Object.keys(hiddenPlaces).filter(function (key) { return hiddenPlaces[key].grid === sides[zone]; });
        }
        /** Les places de la zone `zone` d'un volet, celles qui attendent comprises (`WamaLayout.holdHidden`). */
        function heldPanel(zone, shown) {
            var held = {};
            hiddenIn(zone).forEach(function (key) { held[key] = hiddenPlaces[key]; });
            return Layout.holdHidden(shown, held, panelOrder(zone, shown), sides[zone].getColumn());
        }
        /** La rangée où un panneau retiré revient : à la place du premier panneau montré qui le SUIT
         *  dans sa colonne (la grille écarte ce dernier), sinon sous le dernier. L'ordre ne dépend
         *  donc pas de l'ordre dans lequel la page montre ses sections (l'aperçu, puis les infos). */
        function backAt(key, place) {
            var zone = zoneName(place.grid), across = isColumn(place.grid) && keptAcross(zone);
            var mine = rankOf(key, across, zone), next = null, end = 0;
            place.grid.getGridItems().forEach(function (item) {
                var n = item.gridstackNode;
                if (!n || !frames[n.id] || n.x >= place.x + place.w || n.x + n.w <= place.x) return;
                if (before(mine, rankOf(n.id, across, zone))) next = next === null ? n.y : Math.min(next, n.y);
                else end = Math.max(end, n.y + n.h);
            });
            return next === null ? end : next;
        }
        // Un volet en BANDE (2026-12-24) : ses sections s'en partagent la largeur, et beaucoup ne se montrent
        // qu'à leur tour (l'aperçu, les infos). Celle qui revient prend sa part de la rangée, celle qui se
        // retire la rend aux autres (`WamaLayout.joinRow`, `leaveRow`), et la rangée redevient ce qu'elle était
        // (`rowMemory`).
        var bandRows = {};
        SIDES.forEach(function (zone) { bandRows[zone] = Layout.rowMemory(); });
        /** La rangée `were` de la grille `g` d'un volet, à celle des briques `ids` : revue (`rowMemory`) ou
         *  calculée ; null hors d'une bande. */
        function turnRow(g, were, ids, reckon) {
            return Object.keys(were).length ? bandRows[sideZone(g)].turn(were, ids, reckon) : null;
        }
        /** Les places de la grille `g` quand elle est celle d'un volet en bande ; {} sinon. */
        function bandPlaces(g) {
            var out = {};
            if (sideZone(g) && !isColumn(g)) g.engine.nodes.forEach(function (n) { if (n.id) out[n.id] = { x: n.x, y: n.y, w: n.w }; });
            return out;
        }
        /** Pose les largeurs `row` (`{id: {x, w}}`) dans la grille `g` : écartées d'abord, aucune n'en pousse
         *  une autre. */
        function setRow(g, row) {
            var nodes = g.engine.nodes.filter(function (n) { return row[n.id]; }), below = g.getRow();
            g.batchUpdate();
            nodes.forEach(function (n) { g.update(n.el, { y: below }); below += n.h; });
            nodes.forEach(function (n) { g.update(n.el, { x: row[n.id].x, w: row[n.id].w }); });
            nodes.forEach(function (n) { g.update(n.el, { y: 0 }); });
            g.batchUpdate(false);
        }
        /** Range chaque panneau selon ce qu'il montre ; rend vrai si l'un a changé de place. */
        function syncShown() {
            var was = resetting, moved = false;
            resetting = true;               // la grille qui se referme n'est pas un geste à garder
            // Une section qui arrive ou s'en va est À SA PLACE tout de suite : glissée en 300 ms, elle se
            // montrait d'abord SOUS celle qu'elle précède (2026-12-25).
            zones.forEach(function (g) { g.setAnimation(false); });
            try {
                containers().forEach(function (key) {
                    var el = containerEl(key), on = shownOf(key);
                    if (pins.docked(key)) { el.hidden = !on; return; }
                    el.hidden = false;
                    if (!on && !hiddenPlaces[key]) {
                        var g = (el.gridstackNode || {}).grid, were = bandPlaces(g), away = lift(key);
                        if (!away) return;
                        hiddenPlaces[key] = away;
                        parking.appendChild(el);
                        var row = were[key] && turnRow(g, were, Object.keys(were).filter(function (id) { return id !== key; }),
                            function () { return Layout.leaveRow(were, key, COLUMNS); });
                        if (row) setRow(g, row);
                        moved = true;
                    } else if (on && hiddenPlaces[key]) {
                        var place = hiddenPlaces[key];
                        delete hiddenPlaces[key];
                        bringBack(key, place);
                        moved = true;
                    }
                });
            } finally {
                resetting = was;
                if (moved) void page.offsetHeight;      // posées, avant que le mouvement ne reprenne
                zones.forEach(function (g) { g.setAnimation(true); });
            }
            return moved;
        }
        /** Rend un panneau à sa zone, à son RANG (`backAt`). */
        function bringBack(key, place) {
            var el = containerEl(key), g = place.grid, at = fit(place, g), were = bandPlaces(g), zone = zoneName(g);
            var next = Object.keys(were).filter(function (id) { return before(rankOf(key, true, zone), rankOf(id, true, zone)); })
                .sort(function (a, b) { return were[a].x - were[b].x; })[0];
            var row = turnRow(g, were, Object.keys(were).concat(key), function () { return Layout.joinRow(were, key, next, at.w, COLUMNS); });
            if (row) {
                var mine = row[key];
                delete row[key];
                setRow(g, row);
                Object.assign(at, { x: mine.x, y: 0, w: mine.w, id: key });
                g.el.appendChild(el);
                g.makeWidget(el, sized(key, at));
                return;
            }
            at.y = backAt(key, place);
            at.id = key;
            g.el.appendChild(el);
            g.makeWidget(el, sized(key, at));
            // Une place occupée, la grille pose le nouveau venu DESSOUS : on l'y remonte, et c'est
            // alors l'occupant qu'elle écarte.
            if (el.gridstackNode && el.gridstackNode.y > at.y) g.update(el, { y: at.y });
        }
        /** Le contenu de la brique `id` s'est retiré (`on` faux) ou est revenu. */
        function setShown(id, on) {
            var rec = frames[id];
            if (!rec || rec.section.hidden === !on) return;
            rec.section.hidden = !on;
            syncAllTabs();
            if (shells[panelOf(id)]) syncLayoutTools();   // l'onglet montré, la première brique ont pu changer
            syncShown();
            pins.apply();                   // revenu, un panneau épinglé regagne son bord
            if (!layout.frozen) tellBricks();
        }

        var arranged = null;                // la page se rangeait-elle à la dernière pose des outils ?
        /** Les outils de disposition de chaque titre, d'après les compositions et les épinglages. Refaits, ils
         *  rendent le FOCUS à celui qui l'avait : une flèche pressée deux fois au clavier reste sous la main. */
        function syncLayoutTools() {
            var focused = document.activeElement, of = null, tool = '';
            Object.keys(frames).forEach(function (id) {
                if (frames[id].layoutTools && frames[id].layoutTools.contains(focused)) of = id;
            });
            if (of) tool = (focused.querySelector('i') || {}).className || '';
            poseLayoutTools();
            if (!of) return;
            var again = Array.prototype.filter.call(frames[of].layoutTools.children, function (b) {
                return (b.querySelector('i') || {}).className === tool;
            })[0];
            if (again) again.focus({ preventScroll: true });
        }
        function poseLayoutTools() {
            paintOpacities();
            paintSections();
            // Le titre d'une brique mère tire son panneau ; dans un groupe d'onglets, son onglet.
            Object.keys(shells).forEach(function (key) {
                Layout.ownAll(shells[key], '.wama-nest-title').forEach(function (bar) {
                    bar.classList.toggle('is-member', !!layout.tabs[key] || bar.parentNode.dataset.nestPath !== '');
                    bar.querySelectorAll(':scope > .wama-brick-layout-tools').forEach(function (old) { old.remove(); });
                });
            });
            // Sur une colonne (téléphone), rien ne se range : ni flèche, ni « Détacher », ni « Imbriquer »
            // — les gestes nommés y refusent aussi (`canArrange`). La croix et l'épingle restent.
            var wide = arranged = onFullGrid();
            // Le nom qu'un compte a donné à un groupe se change là où il se lit.
            if (wide) Object.keys(shells).forEach(function (key) {
                Layout.ownAll(shells[key], '.wama-nest-title').forEach(function (bar) {
                    var ids = JSON.parse(bar.dataset.nestIds);
                    var box = document.createElement('span');
                    box.className = 'wama-brick-layout-tools';
                    if (may('setOpacity')) box.appendChild(opacityTool(ids));      // le titre d'un groupe : toutes ses briques
                    bar.appendChild(box);
                    if (!bar.dataset.nestTitle || !ids.every(function (id) { return lets(id, 'rename'); })) return;
                    box.appendChild(toolButton('fa-pen', 'Renommer « ' + bar.dataset.nestTitle + ' »',
                        function () { askGroupName(ids, bar.dataset.nestTitle); })).classList.add('wama-nest-rename');
                });
            });
            Object.keys(frames).forEach(function (id) {
                var rec = frames[id], key = panelOf(id), head = nestHead(id);
                var tree = head ? layout.nests[head] : null, tabbed = !!layout.tabs[key];
                // Sa place parmi ses sœurs (le sens de sa mère : monter/descendre, ou gauche/droite).
                var sib = tree ? Layout.nestPlace(tree, id, isShown) : null;
                // Le titre qui porte les outils du PANNEAU : celui de la première brique qu'il montre — dans
                // un groupe, de l'onglet MONTRÉ (une brique seule n'y a pas de nom à elle, l'onglet le dit).
                var lead = leadOf(key) === id;
                // Une brique qui SORT de sa composition par son titre (`dragMembers`) : une fille, pas la
                // tête d'un panneau, dont le titre le tire entier — dans un groupe d'onglets, toutes.
                // Sous une brique mère, c'est le titre de celle-ci qui tire le panneau : chaque fille n'est qu'elle.
                rec.head.classList.toggle('is-member', !!tree && (tabbed || !lead || Layout.titled(tree)));
                var box = rec.layoutTools;
                if (!box) return;
                box.innerHTML = '';
                // Ce qui vaut pour le PANNEAU entier (imbriquer, épingler) est au titre de sa brique mère, quand il en a une.
                var mother = lead && tree && Layout.titled(tree) && !tabbed ? shells[key].querySelector('.wama-nest-title') : null;
                var whole = mother ? document.createElement('span') : box;
                if (mother) {
                    whole.className = box.className;
                    mother.insertBefore(whole, rec.dockBtn && rec.dockBtn.parentNode === mother ? rec.dockBtn : null);
                }
                if (rec.dockBtn && rec.dockBtn.parentNode !== (mother || rec.head)) (mother || rec.head).appendChild(rec.dockBtn);
                // Ce que la brique refuse (`WamaLayout.allows`) n'a pas d'outil dans son titre.
                var movable = wide && lets(id, 'nest');
                var across = !!(sib && sib.dir === 'columns');
                if (sib && movable && sib.index > 0) box.appendChild(toolButton(across ? 'fa-chevron-left' : 'fa-chevron-up',
                    across ? 'Vers la gauche dans le panneau' : 'Monter dans le panneau',
                    function () { nesting.move(id, -1); }));
                if (sib && movable && sib.index < sib.count - 1) box.appendChild(toolButton(
                    across ? 'fa-chevron-right' : 'fa-chevron-down',
                    across ? 'Vers la droite dans le panneau' : 'Descendre dans le panneau',
                    function () { nesting.move(id, 1); }));
                if (tree && wide && !isTab(id) && lets(id, 'unnest')) box.appendChild(toolButton('fa-object-ungroup', 'Détacher du panneau',
                    function () { nesting.detach(id); }));
                // Les sous-compositions qu'elle ouvre, la plus extérieure d'abord : chacune se tire d'un bloc.
                if (tree && wide) blocksOf(id, tree).forEach(function (ids) {
                    var block = box.appendChild(toolButton('fa-grip-vertical', 'Tirer d’un bloc « ' + namesOf(ids)
                        + ' » (un clic : le détacher du panneau)', function () { nesting.detach(ids); }, true));
                    block.classList.add('wama-nest-block');
                    block.dataset.nestIds = JSON.stringify(ids);
                });
                // Un groupe sans nom en reçoit un depuis le titre de sa première brique.
                var unnamed = tree && wide && lets(id, 'rename') ? unnamedGroups(id, tree) : [];
                if (unnamed.length) box.appendChild(toolButton('fa-tag', 'Nommer ce groupe : un titre au-dessus de ses briques',
                    function (b) { nameGroup(unnamed, b); })).classList.add('wama-nest-rename');
                // Deux gestes, deux dessins : sortir CETTE brique d'un niveau (ci-dessus), sortir l'ONGLET
                // entier de son groupe.
                if (wide && lets(id, 'leaveTab')) tabsOf(id).forEach(function (ids) {
                    box.appendChild(toolButton('fa-right-from-bracket', 'Sortir l’onglet « ' + namesOf(ids)
                        + ' » de son groupe (il reprend une place à lui)', function () { tabbing.leave(ids); }));
                });
                if (lead && movable) whole.appendChild(toolButton('fa-object-group',
                    tabbed ? 'Imbriquer un autre panneau dans cet onglet'
                           : 'Imbriquer un autre panneau dans celui-ci (une seule brique, déplacée ensemble)',
                    function (b) { openNestMenu(key, b); }));
                if (wide && may('setOpacity')) box.appendChild(opacityTool([id]));
                // Le clavier : ce que la souris tire de ce titre (sa touche se lit au registre, `layout_placing`).
                if (takeable(id).length) box.appendChild(toolButton('fa-up-down-left-right', 'Placer au clavier…',
                    function (b) { placeFrom(id, b); })).classList.add('wama-brick-place');
                // L'épingle : sur la tête du panneau seulement — c'est le panneau qui s'épingle.
                var dockable = membersOf(key).some(declaresPin);
                var edge = lead ? Docks.edgeOf(layout.docked, key) : '';
                if (rec.dockBtn) {
                    rec.dockBtn.hidden = !lead || !lets(id, 'pin');
                    rec.dockBtn.classList.toggle('active', !!edge);
                    rec.dockBtn.classList.toggle('is-optional', !dockable && !edge);
                    rec.dockBtn.title = (edge ? pins.said(edge) + ' — ' : '') + 'Garder ce panneau à l’écran…';
                    rec.dockBtn.setAttribute('aria-pressed', edge ? 'true' : 'false');
                }
                // La croix : retirer cette brique de la page (masquée, figée, comme les autres outils).
                // Seul outil gardé par une brique réduite en bande dans la largeur (Fabien, 2026-12-20 :
                // « ne laisser que la croix pour pouvoir fermer l'onglet », comme ailleurs).
                if (may('remove') && lets(id, 'remove')) box.appendChild(toolButton('fa-xmark',
                    'Retirer de la page (la palette des briques la remet)', function () { removeBrick(id); }))
                    .classList.add('wama-brick-remove');
                rec.head.classList.toggle('has-tools', !!rec.hasTools || folds.declares(id) || folds.has(id)
                    || !!(rec.dockBtn && !mother && !rec.dockBtn.hidden && (dockable || edge)));
            });
        }

        /** Pose les cadres — les compositions gardées reformées (une ancienne pile `stacks` relue en
         *  `rows`), une brique dans une seule —, puis monte les briques dans l'ordre déclaré, chacune
         *  déjà attachée à la page où qu'elle soit. */
        function buildAll() {
            var known = {};
            slots.forEach(function (s) { known[s.id] = true; });
            var lone = {};                  // ce qui n'est plus qu'un groupe d'onglets est un panneau
            layout.nests = Layout.cleanNests(layout.nests, known, layout.stacks, lone);
            delete layout.stacks;
            // Les groupes d'onglets gardés, par la règle commune : un onglet est une brique seule ou la
            // tête d'une composition.
            layout.tabs = Layout.cleanTabs(layout.tabs, known, layout.nests, lone);
            // Tous posés avant que la grille ne les remonte (2026-12-23) : une composition ou un groupe
            // d'onglets, posé après les briques seules, arrivait sous celles qui avaient déjà pris sa place.
            zones.forEach(function (g) { g.batchUpdate(); });
            slots.forEach(function (slot) {
                build(slot, !nestHead(slot.id) && !Layout.tabGroupOf(layout.tabs, slot.id));
            });
            // Une composition qui est un onglet se pose avec son groupe.
            Object.keys(layout.nests).forEach(function (key) {
                if (Layout.tabGroupOf(layout.tabs, key)) return;
                buildShell(layout.nests[key], frames[key].place, gridOf(frames[key].zone));
            });
            Object.keys(layout.tabs).forEach(function (key) {
                buildTabs(layout.tabs[key], frames[key].place, gridOf(frames[key].zone));
            });
            zones.forEach(function (g) { g.batchUpdate(false); });
            slots.forEach(function (slot) { mountBrick(frames[slot.id]); });
        }
        // Les GESTES de la disposition, montrés par la barre de page, vivent au serveur depuis le
        // 2026-10-29 (`surfaces.LAYOUT_HELP`) : l'assistant les dit aussi.

        // ── GLISSER-DÉPOSER vers les bords : commun à tout moteur depuis le 2026-12-15
        // (`WamaLayout.edges` — repères, cible visée, lâcher). Ce moteur fournit ce que vise un
        // glisser dans SES zones : les titres des panneaux, la case sous le pointeur, poser à une
        // case ; et il branche son propre glisser (plus bas).
        /** Les TITRES des panneaux — de la page et épinglés — où le panneau `key` peut se SUPERPOSER
         *  (2026-12-21) : `[{key, head, rect, index, …}]` — chaque onglet d'un groupe (`index`, sa place ;
         *  `into`, les briques de ce groupe dans une composition), et le titre de chaque brique montrée,
         *  d'une composition aussi (`levels`, ce qu'il désigne, `WamaLayout.titleLevels` ; 2026-12-23), où
         *  ils feront un groupe. Hors du panneau `key` — sauf quand on n'en tire qu'une PART, qui peut y
         *  revenir en onglet —, de l'onglet qu'on tire, de celui que la grille fait glisser, et d'un
         *  panneau qui refuse d'en recevoir un autre. */
        function pageTitles(key) {
            var out = [], part = isPart(key), mine = mineOf(key);
            // Ce qu'on tire n'est plus là quand on le lâche : les briques visées se disent sans lui.
            var stays = function (id) { return mine.indexOf(id) < 0; };
            var offer = function (title) {
                title.rect = title.head.getBoundingClientRect();
                if (title.rect.width) out.push(title);
            };
            containers().forEach(function (other) {
                var el = containerEl(other);
                if ((other === key && !part) || hiddenPlaces[other] || el.hidden
                    || !shownOf(other) || el.classList.contains('ui-draggable-dragging')
                    || !lets(other, 'superpose')) return;
                Layout.ownAll(el, '.wama-brick-tabbar').forEach(function (bar) {
                    var into = bar.dataset.nestIds ? JSON.parse(bar.dataset.nestIds).filter(stays) : null;
                    Array.prototype.forEach.call(bar.children, function (tab, index) {
                        var ids = JSON.parse(tab.dataset.tabIds);
                        if (tab.hidden || !ids.some(stays)) return;
                        offer({ key: other, head: tab, index: index, tabIds: ids, into: into || undefined,
                                names: into ? namesOf(into) : '' });
                    });
                });
                // Le titre d'une brique mère la désigne tout entière.
                Layout.ownAll(el, '.wama-nest-title').forEach(function (bar) {
                    var ids = JSON.parse(bar.dataset.nestIds), left = ids.filter(stays);
                    if (left.length === ids.length && !(layout.tabs[other] && bar.parentNode.dataset.nestPath === '')) {
                        offer({ key: other, head: bar, index: 0, levels: [{ ids: ids, names: namesOf(ids) }] });
                    }
                });
                var tree = Layout.nestRoot(nesting.treeOf(shownOfPanel(other)), stays);
                if (tree) Layout.visibleIds(tree, isShown).forEach(function (id) {
                    var levels = Layout.titleLevels(tree, id, isShown, !!layout.tabs[other]);
                    if (levels.length) offer({ key: other, head: frames[id].head, index: 0, levels: levels.map(function (ids) {
                        return { ids: ids, names: namesOf(ids) };
                    }) });
                });
            });
            return out;
        }
        /** Les SECTIONS des panneaux de la page où le panneau `key` peut s'IMBRIQUER (marche 4,
         *  2026-12-21) : `[{key, id, title, rect, el, docked}]` — chaque brique d'un panneau seul ou
         *  composé, ou de l'onglet MONTRÉ d'un groupe (2026-12-22), de la page ou épinglé (`docked`, son
         *  bord), au début du geste, avec son titre et sa section (`el` : l'interface y lit ses briques
         *  mères). Hors du panneau `key` — de la seule part qu'on en tire —, d'un panneau caché, retiré,
         *  ou qui refuse d'en recevoir un autre ; rien si `key` lui-même ne se laisse pas imbriquer. */
        function pageSections(key) {
            var out = [], part = isPart(key);
            if (!key || !lets(key, 'nest')) return out;
            // Ce qu'on glisse n'est pas sa propre cible : l'onglet entier, la brique, la sous-composition.
            var mine = mineOf(key);
            containers().forEach(function (other) {
                var el = containerEl(other);
                if ((other === key && !part) || hiddenPlaces[other] || el.hidden
                    || !shownOf(other) || el.classList.contains('ui-draggable-dragging')
                    || !lets(other, 'nest')) return;
                // Un panneau ÉPINGLÉ aussi (2026-12-22) : ses briques offrent la même grammaire,
                // `docked` dit son bord (la bande extérieure de sa ligne pose à côté).
                var docked = pins.docked(other) ? (el.dataset.docked || '') : '';
                Layout.visibleIds(nesting.treeOf(shownOfPanel(other)), isShown).forEach(function (id) {
                    var section = frames[id].section;
                    if (mine.indexOf(id) >= 0) return;
                    out.push({ key: other, id: id, title: titleOf(id), rect: section.getBoundingClientRect(),
                               el: section, docked: docked });
                });
            });
            return out;
        }
        /** La case d'une zone sous le pointeur, pour un panneau de `size` : `{grid, x, y, rect}` (le
         *  rectangle, relatif au cadre, se dessine) ; null hors des zones. Sous la dernière rangée,
         *  la zone continue : on pose une brique au bas de la page. */
        function cellTarget(x, y, size) {
            var f = dockFrame.getBoundingClientRect(), found = null;
            zones.forEach(function (g) {
                var r = g.el.getBoundingClientRect(), bottom = sideZone(g) ? panelBox(g).bottom : f.bottom;
                if (found || !inSight(g) || !r.width || x < r.left || x > r.right || y < r.top || y > bottom) return;
                var columns = g.getColumn(), cw = g.cellWidth(), ch = g.getCellHeight(true);
                var w = Math.min(size.grid ? widthIn(size.w, size.grid, g) : size.w, columns), h = size.h;
                var cx = Math.max(0, Math.min(columns - w, Math.floor((x - r.left) / cw)));
                var cy = Math.max(0, Math.min(g.getRow(), Math.floor((y - r.top) / ch)));
                found = { kind: 'cell', grid: g, x: cx, y: cy, said: 'Poser ici',
                          rect: { left: r.left - f.left + cx * cw, top: r.top - f.top + cy * ch,
                                  width: w * cw, height: h * ch } };
            });
            return found;
        }
        /** Un panneau ÉPINGLÉ revient d'abord dans sa zone : ce qui le pose ailleurs l'y prend. */
        function unpinned(key) {
            if (pins.docked(key)) pins.pin(Docks.without(layout.docked, key));
        }
        /** Le panneau `key` va à la case visée — l'occupant est écarté —, dans sa zone ou l'autre. */
        function moveTo(key, at) {
            unpinned(key);
            var el = containerEl(key), node = el && el.gridstackNode;
            if (!node || !node.grid) return;         // garé ou dans une autre fenêtre
            var was = resetting, w = node.w, h = node.h;
            resetting = true;
            try {
                if (node.grid !== at.grid) {
                    node.grid.removeWidget(el, false, false);
                    delete el.dataset.fromPanel;
                    at.grid.el.appendChild(el);
                    var place = fit({ x: at.x, y: at.y, w: widthIn(w, node.grid, at.grid), h: h },
                                    at.grid);
                    place.id = key;
                    at.grid.makeWidget(el, sized(key, place));
                }
                at.grid.update(el, { x: isColumn(at.grid) ? 0 : Math.min(at.x, COLUMNS - el.gridstackNode.w), y: at.y });
            } finally { resetting = was; }
            settle();
        }
        /** Le point est-il dans un VOLET, là où sa colonne se voit (elle défile dans le sien) ? */
        function inPanel(x, y) {
            return SIDES.some(function (zone) {
                var g = sides[zone], r = g.el.getBoundingClientRect(), seen = panelBox(g);
                return inSight(g) && !!r.width && x >= r.left && x <= r.right && y >= seen.top && y <= seen.bottom;
            });
        }
        /** Ce qui se VOIT de la zone `g` d'un volet, `{top, bottom}` : ce qui la fait défiler — en colonne,
         *  entre l'en-tête et le pied ; en bande, le volet s'y tient déjà. */
        function panelBox(g) {
            var box = g.el.parentElement;
            while (box && !/auto|scroll|hidden/.test(getComputedStyle(box).overflowY)) box = box.parentElement;
            var seen = box ? box.getBoundingClientRect() : { top: 0, bottom: global.innerHeight };
            if (!isColumn(g)) return seen;
            var f = dockFrame.getBoundingClientRect();
            return { top: Math.max(seen.top, f.top), bottom: Math.min(seen.bottom, f.bottom) };
        }
        /** Ce qui se voit de la page entre l'en-tête et le pied : le cadre, et les volets en bande qui le
         *  bordent. */
        function seenArea() {
            var f = dockFrame.getBoundingClientRect(), out = { top: f.top, bottom: f.bottom };
            SIDES.forEach(function (zone) {
                if (isColumn(sides[zone]) || !inSight(sides[zone])) return;
                var side = panelBox(sides[zone]);
                out = { top: Math.min(out.top, side.top), bottom: Math.max(out.bottom, side.bottom) };
            });
            return out;
        }
        // px : l'épaisseur du TRAIT qui montre où l'on insère entre deux briques l'une sous l'autre.
        var SEAM_LINE = 4;
        /** Les frontières JOINTES de chaque zone — le centre, le volet — où le panneau `key` (de place
         *  `own`) peut s'insérer, au début du geste : la règle de l'interface (`WamaLayout.seams`,
         *  `insertAt`) sur les places du moment, et leurs pixels — `at`, la frontière ; `rect`, ce qui la
         *  montre : la place qu'il aurait, ou le trait entre deux briques l'une sous l'autre. Rien sur un
         *  téléphone. */
        function seamTargets(key, own) {
            if (!onFullGrid()) return [];
            var live = livePlaces(), skip = isPart(key) ? null : key, out = [];
            var width = own && isColumn(own.grid) ? FROM_PANEL_W : (own && own.w) || FROM_PANEL_W;
            var fixed = function (id) { return !lets(id, 'move') || !lets(id, 'resize'); };
            zones.filter(inSight).forEach(function (g) {
                var places = {}, zone = zoneName(g);
                Object.keys(live).forEach(function (id) { if (live[id].zone === zone) places[id] = live[id]; });
                var r = g.el.getBoundingClientRect(), cw = g.cellWidth(), ch = g.getCellHeight(true);
                Layout.seams(places, skip).forEach(function (seam) {
                    var plan = Layout.insertAt(places, seam, { w: width, h: own && own.h }, { fixed: fixed, skip: skip });
                    if (!plan) return;
                    plan.grid = g;
                    var p = plan.place, left = r.left + seam.x * cw, top = r.top + seam.y * ch;
                    out.push(Object.assign(seam, seam.w ? { plan: plan,
                        at: { left: left, top: top, width: seam.w * cw },
                        rect: { left: left, top: top - SEAM_LINE / 2, width: seam.w * cw, height: SEAM_LINE } } : { plan: plan,
                        at: { left: left, top: top, height: seam.h * ch },
                        rect: { left: r.left + p.x * cw, top: r.top + p.y * ch, width: p.w * cw, height: p.h * ch } }));
                });
            });
            return out;
        }
        /** Le panneau `key` s'INSÈRE sur une frontière jointe (`plan`, de `WamaLayout.insertAt`) : ses
         *  voisines se retaillent ou descendent, il prend la place entre elles — venu de l'autre zone
         *  aussi. */
        function insertAt(key, plan) {
            unpinned(key);
            var el = containerEl(key), node = el && el.gridstackNode;
            if (!node || !node.grid || !plan) return;      // garé ou dans une autre fenêtre
            var was = resetting, to = plan.grid || grid, all = {};
            // Une voisine partie entre-temps (elle portait ce qu'on glisse) n'a plus de place à reprendre.
            Object.keys(plan.moves).forEach(function (id) {
                var other = containerEl(id);
                if (id !== key && other && other.gridstackNode && other.gridstackNode.grid === to) all[id] = plan.moves[id];
            });
            all[key] = plan.place;
            resetting = true;
            try {
                to.batchUpdate();
                if (node.grid !== to) {
                    node.grid.removeWidget(el, false, false);
                    delete el.dataset.fromPanel;
                    to.el.appendChild(el);
                    var at = fit(plan.place, to);
                    at.id = key;
                    to.makeWidget(el, sized(key, at));
                }
                Layout.putAll(all, function (id, place) { to.update(containerEl(id), place); });
                to.batchUpdate(false);
            } finally { resetting = was; }
            settle();
        }
        /** Ce que la page PORTE, pour la palette : chaque brique, son titre, si elle en a été retirée,
         *  si le compte l'a ajoutée, si son contenu s'est retiré de lui-même (l'aperçu sans card). */
        function bricksOnPage() {
            return slots.filter(function (s) { return frames[s.id]; }).map(function (s) {
                var place = hiddenPlaces[panelOf(s.id)] || frames[s.id].place;
                return Object.assign({ id: s.id, brick: s.brick || s.kind || '', title: titleOf(s.id),
                         removed: isRemoved(s.id), added: !!s.added, empty: frames[s.id].section.hidden,
                         // Réduite à sa barre de titre (`syncBands`).
                         reduced: frames[s.id].section.classList.contains('is-reduced'),
                         // … parce qu'on l'a repliée (`folds`).
                         collapsed: folds.has(s.id),
                         // Réduite dans la largeur, son titre à la verticale (`syncBands`).
                         narrow: frames[s.id].section.classList.contains('is-narrow'),
                         w: place.w, h: place.h },
                         // Ce que la brique refuse : l'interface le fait respecter aux gestes nommés.
                         Layout.limitsOf(s));
            });
        }

        // Un panneau de la PAGE : gridstack mène le glisser (`dragstart` / `dragstop`) ; le
        // pointeur se suit au geste commun — l'événement `drag` de gridstack ne part qu'aux
        // changements de cellule (mesuré : arrêté à 200 px du bord visé, la page ne pouvant
        // monter plus haut). La page a fini de bouger quand il se pose : le lâcher s'applique
        // juste après. (Le glisser d'un panneau ÉPINGLÉ est celui des bords, `WamaLayout.edges`.)
        zones.forEach(function (g) {
            onGesture(g, 'dragstart', function (e, el) { pins.startDrop(el && el.dataset.panel, false); });
            onGesture(g, 'dragstop', function () {
                setTimeout(function () {
                    pins.endDrop();
                    if (heldRefit) { heldRefit = false; refitAll(); }
                }, 0);
            });
            // Passé d'une zone à l'autre, gridstack n'annonce pas `dragstop` mais `dropped`, sur la zone
            // d'arrivée (mesuré le 2026-12-23) : sans lui, le bord ou le titre visé était ignoré.
            onGesture(g, 'dropped', function () { setTimeout(pins.endDrop, 0); });
            if (global.WamaGestures) {
                global.WamaGestures.track(g.el, {
                    touchAction: false, threshold: 0,
                    start: function (ev) {
                        return may('move') && ev.target.closest('.wama-brick-head') ? {} : false;
                    },
                    move: function (ev) { if (pins.dropping()) pins.moveDrop(ev.clientX, ev.clientY); },
                });
            }
        });

        /** Les places MONTRÉES : chaque panneau présent dans une zone (une brique, ou la tête de sa
         *  brique imbriquée), au vocabulaire du format gardé — ce qu'une garde lit au lieu de
         *  l'intérieur de gridstack (`places` de l'interface d'agencement). */
        function livePlaces() {
            var out = {};
            zones.forEach(function (g) {
                var zone = zoneName(g);
                g.getGridItems().forEach(function (el) {
                    var n = el.gridstackNode;
                    if (!n || !n.id) return;
                    out[n.id] = { x: n.x, y: n.y, w: n.w, h: n.h, zone: zone };
                    if (handSized(n.id)) out[n.id].sized = true;
                    if (openRows[n.id]) out[n.id].open = openRows[n.id];
                });
            });
            return out;
        }
        function layoutNow() {
            var out = livePlaces();
            // Un panneau épinglé, retiré ou parti dans une autre fenêtre a quitté la grille, pas la
            // disposition : sa place reste la sienne.
            [pins.places(), hiddenPlaces, windows.places()].forEach(function (away) {
                Object.keys(away).forEach(function (key) {
                    var p = away[key];
                    out[key] = { x: p.x, y: p.y, w: p.w, h: p.h, zone: sideZone(p.grid) || 'grid' };
                    // …sa hauteur réglée à la main aussi (2026-12-22 : épinglée, elle l'oubliait).
                    if (handSized(key)) out[key].sized = true;
                    if (openRows[key]) out[key].open = openRows[key];
                });
            });
            // Celles que la page masque gardent leur rang, à une place que rien n'occupe (2026-12-24 : la
            // rangée du moment où elles s'étaient retirées ne disait plus rien une fois les autres grandies).
            SIDES.forEach(function (zone) {
                var shown = {}, columns = Layout.panelColumns(layout, COLUMNS, zone);
                Object.keys(out).forEach(function (key) {
                    if (out[key].zone === zone && !hiddenPlaces[key] && !pins.docked(key) && !windows.placeOf(key)) shown[key] = out[key];
                });
                var held = heldPanel(zone, shown);
                Object.keys(held).forEach(function (key) {
                    Object.assign(out[key], { x: held[key].x, y: held[key].y, w: held[key].w });
                });
                // En étroit, un volet en bande se montre en colonne : la disposition garde les places de la bande.
                if (sides[zone].getColumn() === columns) return;
                Object.keys(out).forEach(function (key) {
                    var was = (layout.slots || {})[key];
                    if (out[key].zone !== zone) return;
                    if (was && was.zone === zone) out[key] = was;
                    else Object.assign(out[key], Layout.inPanel(out[key], columns, false));
                });
            });
            return out;
        }

        // La disposition part ENTIÈRE au serveur une fois le geste posé (un glisser émet plusieurs
        // `change`), un envoi après l'autre. Refusée ou injoignable, cela se DIT : elle vaut encore ici, et
        // le geste suivant la renverra ; sans réseau, ses places restent aussi dans ce navigateur, reprises
        // à l'ouverture par un compte qui n'a rien au serveur. `layout.mark` : l'empreinte de ce que cette page
        // a lu — le serveur refuse d'écraser ce qu'un autre onglet, ou l'assistant, a gardé depuis.
        var persistTimer = null, layoutLine = App.sendLine(), persisting = Promise.resolve();
        function sendLayout() {
            clearTimeout(persistTimer);
            persistTimer = null;
            persisting = layoutLine(postLayout);
            persisting.catch(function (e) {
                if (App.toast) App.toast('Disposition non enregistrée : ' + (e && e.message || e), 'warning');
            });
            return persisting;
        }
        // Quitter la page dans la foulée d'un geste ne le perd pas : l'envoi en route lui survit, et ce qui attend — la
        // minuterie, la file — part sans attendre sa réponse (2026-12-31 : le second de deux gestes rapprochés se perdait).
        var leaving = false;
        global.addEventListener('pagehide', function () {
            leaving = true;
            if (persistTimer) sendLayout();
            layoutLine.leave();
            leaving = false;                    // la page peut revenir du cache du navigateur
        });
        /** `order` : son rang dans la page. Le serveur écarte un ancien envoi qui arriverait après, et reconnaît les
         *  écritures de CETTE page : le second geste part avant d'avoir lu l'empreinte que rend le premier. */
        function postLayout(order) {
            // Une page que personne ne range (`none`) ne garde rien : ce qu'on y lit ne dure que la visite.
            if (Layout.levelOf(layout) === 'none') return Promise.resolve();
            if (!opts.url) { keepHere(layout.slots); return Promise.resolve(); }
            // L'unité des places (2026-12-20, 2026-12-21) : sans elle, le serveur les lit en
            // douzièmes et en rangées de 46 px.
            var body = JSON.stringify({ mark: layout.mark, slots: withAway('slots'), columns: COLUMNS, row_height: CELL_HEIGHT,
                                        frozen: !!layout.frozen,
                                        docked: layout.docked || {},
                                        nests: withAway('nests') || {},
                                        tabs: withAway('tabs') || {},
                                        removed: layout.removed || [],
                                        added: addedNow(), collapsed: layout.collapsed, opacity: layout.opacity,
                                        sections: layout.sections,
                                        side_panels: layout.side_panels || {} });
            return App.csrfFetch(opts.url, App.csrfToken(), {
                method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Wama-Order': order },
                keepalive: leaving || App.outlives(body), body: body,
            }).catch(function (e) { keepHere(layout.slots); throw e; }).then(App.jsonOrExplain).then(function (res) {
                if (res && res.error) throw new Error(res.error);
                if (res && res.mark !== undefined) layout.mark = res.mark;
                writeLayout(opts.key, null);
            });
        }
        /** Garder la disposition dans CE navigateur, en secours : ses places et leur unité. */
        function keepHere(places) {
            writeLayout(opts.key, places ? { columns: COLUMNS, row_height: CELL_HEIGHT, slots: places } : null);
        }
        function persistLayout() {
            clearTimeout(persistTimer);
            persistTimer = setTimeout(sendLayout, 300);
        }
        /** Le dernier geste ENREGISTRÉ : l'envoi en attente part tout de suite, la promesse se
         *  tient quand le serveur l'a reçu, et ÉCHOUE quand il l'a refusé — pour un geste qui lit la disposition gardée
         *  (« Proposer », « Par défaut » vers un agencement validé, 2026-12-06). */
        function savedLayout() {
            return persistTimer ? sendLayout() : persisting;
        }
        if (migrated) persistLayout();

        /** Sur une colonne (téléphone), la grille n'est qu'un empilement : rien ne se garde. Sans
         *  grille (le volet seul), c'est la largeur de la fenêtre qui le dit. */
        function onFullGrid() {
            return grid ? grid.getColumn() === COLUMNS : global.innerWidth >= NARROW;
        }
        /** Les VOLETS se rangent en ce moment : la grille est entière, et la fenêtre plus large que leur contexte
         *  étroit (992 px, `WamaPanelsContext`), où chacun est à son bord — la seule réponse à cette question
         *  (2026-12-26 : entre 768 et 992 px, un volet se croyait couvert par l'autre, et s'ouvrait vide). */
        function sidesWide() {
            var context = global.WamaPanelsContext;
            return onFullGrid() && !(context && context.narrow());
        }

        // Le montage des briques ajoute leurs éléments aux zones (`added`) : ce n'est pas un geste.
        var resetting = false, building = false;
        function resetLayout() {
            if (!may('reset') || !onFullGrid()) return;
            layout.slots = null;                 // la disposition DÉCLARÉE, qui suit la page
            away = { slots: {}, nests: {}, tabs: {} };
            // Chaque brique retirée revient ; celles que le compte avait AJOUTÉES s'en vont.
            layout.removed = slots.filter(function (s) { return s.added; }).map(function (s) { return s.id; });
            syncRemoved();
            sizedByHand = {};                    // chaque brique du volet suit de nouveau son contenu
            folds.clear();                       // repliée ou non : ce que la page en déclare
            opacities.clear();                   // … l'opacité de chacune
            sections.clear();                    // … et l'ordre de ses sections
            // Chaque volet, son bord et sa taille de la page, ni en onglet ni dans une autre fenêtre.
            layout.side_panels = {};
            Object.keys(Layout.SIDE_PANELS).forEach(function (id) { layout.docked = Docks.without(layout.docked, id); });
            sideWindows.closeAll();
            turnPanels();
            showSidePanels();
            openRows = {};
            paintFolds();
            windows.closeAll();                          // chacun revient dans la page
            resetting = true;
            restoreHidden();                     // un panneau retiré se range aussi, puis se retire
            pins.releaseAll();                         // chacun reprend place dans la grille, pour s'y ranger
            // Des onglets, une composition sont des gestes de disposition : défaits — les groupes
            // d'abord, chaque composition d'un onglet redevient un panneau.
            tabbing.dissolveAll();
            nesting.dissolveAll();
            zones.forEach(function (g) { g.batchUpdate(); });
            slots.forEach(function (slot) {
                var m = frames[slot.id];
                if (!m) return;
                var zone = zoneOf(slot, slot), target = gridOf(zone), at = placeIn(zone, slot);
                var from = m.el.gridstackNode && m.el.gridstackNode.grid;
                if (from && from !== target) {
                    // Rendue à sa zone déclarée : le même élément change de grille, la brique
                    // montée ne se remonte pas.
                    from.removeWidget(m.el, false, false);
                    target.el.appendChild(m.el);
                    at.id = slot.id;
                    target.makeWidget(m.el, sized(slot.id, at));
                } else {
                    target.update(m.el, at);
                }
            });
            zones.forEach(function (g) { g.batchUpdate(false); });
            // Les compositions que la page DÉCLARE se reforment.
            Object.keys(layout.home || {}).forEach(function (key) { nesting.compose(layout.home[key]); });
            resetting = false;
            // La palette, où qu'on l'ait menée, revient à sa place de départ — emportée dans l'autre volet comprise.
            slots.forEach(function (s) { if (s.dock) layout.docked = Docks.without(layout.docked, s.id); });
            layout.docked = Layout.homeDocks(layout, slots);
            syncLayoutTools();
            syncShown();
            refitAll();                          // comme à l'ouverture : contenus suivis, replis déclarés
            pins.apply();
            persistLayout();
            tellBricks();
        }
        /** Tous les panneaux retirés rendus à leur zone (avant de la réordonner). */
        function restoreHidden() {
            Object.keys(hiddenPlaces).forEach(function (key) {
                var place = hiddenPlaces[key];
                delete hiddenPlaces[key];
                land(key, place);
            });
        }

        /** FIGER : la grille ne bouge plus, les panneaux perdent leur habit d'atelier (CSS
         *  `.is-frozen`) ; le titre d'un panneau qui porte des outils reste, en bande discrète. */
        function setFrozen(on) {
            layout.frozen = !!on;
            applyLevel();
            syncLayoutTools();
            showFrozen(layout.frozen);
            refitAll();                          // figée, un titre sans outils se masque
            pins.apply();                        // rendue modifiable, un panneau épinglé reste immobile
            queueBands();
            if (global.WamaPanels) global.WamaPanels.refresh();
            persistLayout();
            emit('layout', { frozen: layout.frozen });
            emit('resize');
        }

        // Un geste posé dans l'une des deux zones — y compris une brique glissée de l'une à
        // l'autre (`added` / `removed`) — garde la disposition ENTIÈRE, les deux zones ensemble.
        // ⚠ Nommé `layoutChanged` : dans le noyau des surfaces, où ce code a vécu, `changed` est le
        // geste de VALEUR — une seconde déclaration le remplaçait dans toute la fonction (vécu le
        // 2026-10-21 : la parité de l'éditeur l'a vu).
        function layoutChanged() {
            if (resetting || building || !onFullGrid()) return;
            layout.slots = layoutNow();
            persistLayout();
        }
        // gridstack ne garde qu'UN gestionnaire par événement de GESTE (`resizestart`, `resize`,
        // `resizestop`, `drag*` : `_gsEventHandler[nom] = rappel`, gridstack 13.3) — un second `on`
        // remplace le premier, sans rien dire (vécu le 2026-12-19 : le magnétisme avait retiré à la
        // grille l'annonce `emit('resize')` de fin de retaillage). Chaque geste passe donc par cette
        // liste, qui les appelle tous, dans l'ordre où ils s'inscrivent.
        // (Inscrits aussi plus haut — le glisser —, avant que cette ligne ne s'exécute : la table
        // naît au premier appel.)
        var gestureHandlers;
        function onGesture(g, name, fn) {
            if (!gestureHandlers) gestureHandlers = new Map();
            var lists = gestureHandlers.get(g);
            if (!lists) gestureHandlers.set(g, lists = {});
            if (!lists[name]) {
                var list = lists[name] = [];
                g.on(name, function (e, el) { list.forEach(function (f) { f(e, el); }); });
            }
            lists[name].push(fn);
        }
        zones.forEach(function (g) {
            g.on('change added removed', layoutChanged);
            onGesture(g, 'resizestop', function () { emit('resize'); });
            g.on('added', function () { emit('resize'); });      // la brique a changé de largeur
            // Une brique arrivée dans la colonne du volet y suit son contenu (`followsContent`).
            g.on('added', function (e, items) {
                (items || []).forEach(function (n) { if (n.id && frames[n.id]) refit(frames[shownOfPanel(n.id)]); });
            });
        });
        // Une hauteur réglée À LA MAIN : pendant le geste, rien ne la recale ; à la fin, elle est
        // celle de la brique (`sizedByHand`) et se garde avec la disposition. Dans le volet, puis au
        // centre depuis le 2026-12-19 (une brique qui y suit son contenu se borne à la main) — et
        // seulement quand la HAUTEUR a changé : élargir une brique ne fige pas la sienne.
        var byGesture = function (el) {
            var n = el && el.gridstackNode;
            return n && n.id && frames[n.id] ? frames[shownOfPanel(n.id)] : null;
        };
        zones.forEach(function (g) {
            onGesture(g, 'resizestart', function (e, el) {
                var rec = byGesture(el);
                if (rec) { rec.resizing = true; rec.startH = el.gridstackNode.h; }
            });
            onGesture(g, 'resize', function (e, el) {
                var rec = byGesture(el), h = el.gridstackNode.h;
                if (rec && h !== rec.startH && isFolded(el.dataset.panel) && reopen(el.dataset.panel, h * CELL_HEIGHT)) queueBands();
            });
            onGesture(g, 'resizestop', function (e, el) {
                var rec = byGesture(el);
                if (!rec) return;
                rec.resizing = false;
                if (resetting || building || el.gridstackNode.h === rec.startH) return;
                // Repliée et tirée trop bas pour se rouvrir, elle reprend la hauteur de son titre.
                if (syncFold(el.dataset.panel)) return;
                sizedByHand[rec.slot.id] = true;
                layoutChanged();
            });
        });
        // Le MAGNÉTISME (2026-12-19, décision de Fabien) : une voisine JOINTE suit la frontière qu'on
        // tire, son bord opposé reste ; séparée par un espace, elle ne bouge pas. La règle est celle
        // de l'interface (`WamaLayout.joints`), sur les places d'AVANT le geste, prises à son début.
        // Dans la LARGEUR seulement (bords e/w) : en hauteur, gridstack fait déjà descendre et
        // remonter les briques (sans flottement), et une brique qui suit son contenu n'a pas de
        // hauteur à partager. Une brique fixe (`WamaLayout.allows`) arrête qu'on la pousse.
        // Au CHOIX (décision de Fabien du 2026-12-19) : la touche que l'interface nomme
        // (`WamaLayout.DETACH_KEY`, Maj) tenue pendant le geste décolle la frontière — seul le bord
        // tiré bouge, et une voisine qui suivait déjà reprend sa place.
        var jointStart = null, followed = {};
        var placeOfNode = function (n) { return { x: n.x, y: n.y, w: n.w, h: n.h }; };
        var nodeOf = function (g, id) { return g.engine.nodes.filter(function (o) { return o.id === id; })[0]; };
        var placesNow = function (g) {
            var out = {};
            g.engine.nodes.forEach(function (n) { if (n.id) out[n.id] = placeOfNode(n); });
            return out;
        };
        /** La brique `id` retaillée à `place`, d'après les places `start` d'avant le geste : les
         *  voisines jointes suivent, ou aucune (`alone`, la frontière décollée). */
        var pulledTo = function (start, id, place, alone) {
            return alone ? { place: place, moves: {} } : Layout.joints(start, id, start[id], place, {
                edges: ['e', 'w'], fixed: function (other) { return !lets(other, 'move') || !lets(other, 'resize'); } });
        };
        // Au centre comme dans le volet en bande (2026-12-24) : la colonne, elle, n'a pas de largeur à partager.
        zones.forEach(function (g) {
            onGesture(g, 'resizestart', function () {
                jointStart = isColumn(g) ? null : placesNow(g);
                followed = {};
            });
            onGesture(g, 'resize', function (e, el) {
                var n = el && el.gridstackNode;
                if (!jointStart || !n || !jointStart[n.id]) return;
                // (La touche tenue est suivie par l'interface.)
                var out = pulledTo(jointStart, n.id, placeOfNode(n), Layout.detaching(e));
                // Une voisine qui suivait et ne suit plus (frontière décollée) reprend sa place.
                Object.keys(followed).forEach(function (id) {
                    if (!out.moves[id]) out.moves[id] = { x: jointStart[id].x, w: jointStart[id].w };
                });
                var others = Object.keys(out.moves);
                if (!others.length && out.place.x === n.x && out.place.w === n.w) return;
                g.batchUpdate();
                followed = {};
                others.forEach(function (id) {
                    var other = nodeOf(g, id);
                    if (!other) return;
                    g.update(other.el, out.moves[id]);
                    if (out.moves[id].x !== jointStart[id].x || out.moves[id].w !== jointStart[id].w) followed[id] = true;
                });
                if (out.place.x !== n.x || out.place.w !== n.w) g.update(el, { x: out.place.x, w: out.place.w });
                g.batchUpdate(false);
            });
            onGesture(g, 'resizestop', function () { jointStart = null; followed = {}; });
        });
        // Une brique venue d'un volet en colonne arrive au centre — ou dans un volet en bande — avec la
        // largeur de la colonne (1) : on lui donne celle de la colonne de droite d'une surface (un tiers),
        // qu'on retaille ensuite.
        var FROM_PANEL_W = Math.round(COLUMNS / 3);
        if (zones.length > 1) zones.forEach(function (g) {
            g.on('removed', function (e, items) {
                if (isColumn(g)) (items || []).forEach(function (n) { if (n.el) n.el.dataset.fromPanel = '1'; });
            });
            g.on('added', function (e, items) {
                if (building || resetting) return;
                (items || []).forEach(function (n) {
                    if (!n.el || !n.el.dataset.fromPanel) return;
                    delete n.el.dataset.fromPanel;
                    if (!isColumn(g) && n.w < FROM_PANEL_W) g.update(n.el, { w: FROM_PANEL_W });
                });
            });
        });
        global.addEventListener('resize', function () {
            emit('resize');
            queueBands();
            Object.keys(layout.nests).forEach(refitNest);   // côte à côte, la fenêtre borne leur hauteur
        });
        // gridstack change de colonnes APRÈS la fenêtre (100 ms, `cellHeightThrottle`) : c'est son
        // changement qui fait suivre les outils des titres (`syncBands`), pas celui de la fenêtre —
        // redevenue large, la page les gardait absents (2026-12-22).
        if (grid) grid.on('change', queueBands);

        // ── Les GESTES par l'interface d'agencement (2026-12-15, `WamaLayout.CONTRACT`) : ceux
        // que font le glisser, les poignées et les menus des titres, appelables par leur NOM —
        // une garde ou l'assistant les joue sans toucher gridstack. Ce sont les mêmes fonctions
        // que l'interface appelle : un geste nommé n'a pas de chemin à lui. Chacun rend vrai s'il
        // a eu lieu ; disposition figée, ou sur une colonne (téléphone), rien.
        /** Le panneau qui porte la brique `id` (`panelOf`), null si la page ne la porte pas. */
        function keyOf(id) { return frames[id] ? panelOf(id) : null; }
        function zoneGrid(zone) { return Layout.SIDE_ZONES[zone] ? sides[zone] : grid; }
        function canArrange(key, gesture) { return !!key && may(gesture || 'move') && onFullGrid() && !windows.has(key); }
        /** Placer la brique `id` (son panneau) en `where` = `{zone: 'centre'|'panel'|'left', x, y, w?, h?}`
         *  — le glisser ; épinglé, il revient dans la page, à cette case. Retailler seul : `resizeGesture`. */
        function moveGesture(id, where) {
            var key = keyOf(id), g = zoneGrid(where && where.zone);
            if (!canArrange(key) || !g || hiddenPlaces[key]) return false;
            unpinned(key);
            var node = containerEl(key).gridstackNode;
            if (!node || !node.grid) return false;
            var size = {};
            if (where.w && !isColumn(g)) size.w = Math.min(where.w, COLUMNS);
            if (where.h) size.h = Math.min(where.h, MAX_ROWS);
            var resize = function () {
                if (!size.w && !size.h) return;
                if (size.h) reopen(key, Infinity);
                resetting = true;
                try { g.update(containerEl(key), size); } finally { resetting = false; }
                // Une hauteur donnée est réglée À LA MAIN (`sized`), comme la poignée — au volet, et
                // au centre depuis le 2026-12-19, où une brique peut aussi suivre son contenu.
                if (size.h && frames[key]) sizedByHand[key] = true;
            };
            // Dans sa zone, la taille d'abord (la place visée tient compte de la largeur) ; vers
            // l'autre zone, après (la brique y arrive à la largeur de cette zone).
            var sameZone = node.grid === g;
            if (sameZone) resize();
            moveTo(key, { grid: g, x: where.x || 0, y: where.y || 0 });
            if (!sameZone && (size.w || size.h)) { resize(); settle(); }
            return true;
        }
        /** RETAILLER le panneau de `id` — les poignées. `how` : `h` rangées (réglées À LA MAIN, `sized`),
         *  `w` colonnes par son bord `edge` (`e` ; `w`, le gauche) : les voisines jointes suivent, sauf
         *  `alone` (Maj). Épinglé, c'est sa LIGNE : `h` pour une bande, `w` pour une colonne.
         *  `h: 'content'` : la hauteur réglée à la main s'oublie (`releaseHeight`). */
        function resizeGesture(id, how) {
            if (Layout.SIDE_PANELS[id]) {
                if (!Layout.sizeSidePanel(layout, id, how)) return false;
                showSidePanels();
                persistLayout();
                return true;
            }
            var key = keyOf(id);
            how = how || {};
            if (!canArrange(key, 'resize') || hiddenPlaces[key]) return false;
            if (pins.docked(key)) {
                var cells = Layout.isSide(Docks.edgeOf(layout.docked, key)) ? how.w : how.h;
                return cells > 0 && pins.resize(key, cells);
            }
            if (how.h === 'content') return releaseHeight(key);
            var el = containerEl(key), node = el.gridstackNode;
            var g = node && node.grid, wide = !!g && !isColumn(g) && how.w > 0;
            // Déclarée à la hauteur de son contenu (`slot.fit`), une brique seule n'a de poignée que
            // dans la largeur (`sized`).
            var tall = how.h > 0 && !(frames[key].slot.fit && !shells[key]);
            if (!node || !node.grid || (!wide && !tall)) return false;
            quietly(function () {
                if (wide) {
                    var from = placeOfNode(node), left = how.edge === 'w', right = from.x + from.w;
                    var w = Math.min(how.w, left ? right : COLUMNS - from.x);
                    var out = pulledTo(placesNow(g), key, { x: left ? right - w : from.x, y: from.y, w: w, h: from.h }, !!how.alone);
                    var own = function () { g.update(el, { x: out.place.x, w: out.place.w }); };
                    // Ce qui rétrécit d'abord : rien ne se recouvre, la grille n'écarte personne.
                    g.batchUpdate();
                    if (out.place.w < from.w) own();
                    Object.keys(out.moves).forEach(function (other) {
                        g.update(nodeOf(g, other).el, { x: out.moves[other].x, w: out.moves[other].w });
                    });
                    if (out.place.w >= from.w) own();
                    g.batchUpdate(false);
                }
                if (tall) {
                    reopen(key, Infinity);
                    sizedByHand[shownOfPanel(key)] = true;
                    node.grid.update(el, { h: Math.min(how.h, MAX_ROWS) });
                }
            });
            settle();
            queueBands();
            emit('resize');
            return true;
        }
        /** Retailler le panneau de `id` de `px` pixels par son bord `side` (`s`, `e`, `w`) : ce que tire la
         *  poignée d'une page qui n'est pas encore en briques (`wama-edge-grip.js`), compté depuis la taille
         *  que le panneau a une fois posé : celle que la GRILLE lui donne, jamais celle de l'élément, que la
         *  grille anime encore quand la page vient de passer en briques (2026-12-30 : 240 px lus pour 115). */
        function resizeBy(id, side, px) {
            var key = keyOf(id), el = key && containerEl(key), node = el && el.gridstackNode;
            if (!node || !node.grid) return false;
            refit(frames[shownOfPanel(key)]);        // (posée à l'instant, elle peut n'avoir pas encore pris la hauteur de son contenu)
            if (side === 's') return api.resize(id, { h: Math.max(1, node.h + Math.round(px / CELL_HEIGHT)) });
            return api.resize(id, { w: Math.max(1, node.w + Math.round(px / node.grid.cellWidth())), edge: side });
        }
        /** Les VOLETS au bord et à la taille de la disposition (`WamaPanels`). */
        function showSidePanels() {
            if (!global.WamaPanels) return;
            var kept = layout.side_panels || {}, said = { inner: Layout.SIDE_PANELS[Layout.innerSidePanel(layout)] };
            Object.keys(Layout.SIDE_PANELS).forEach(function (id) {
                var at = Layout.sideHost(layout, id);
                said[Layout.SIDE_PANELS[id]] = kept[id];
                if (at) { said.tab = Layout.SIDE_PANELS[id]; said.front = (kept[at] || {}).front === id; }
            });
            global.WamaPanels.place(said);
        }
        /** ÉPINGLER le volet `id` (2026-12-24, marche 4.3) : à un bord ('' : le sien), à côté de l'autre volet, ou
         *  en onglet de lui (2026-12-25, `WamaLayout.pinSidePanel`). Les sections d'un
         *  volet se rangent côte à côte quand il devient une bande, l'une sous l'autre quand il
         *  redevient une colonne. Rien en étroit, où chaque volet est à son bord. */
        function pinSide(id, edge, beside, before) {
            if (!sidesWide() || (edge && !pins.allowed(edge))) return false;
            if (sideWindows.has(id) || !Layout.pinSidePanel(layout, id, edge, beside, before)) return false;
            turnPanels();
            showSidePanels();
            pins.apply();
            layout.slots = layoutNow();
            persistLayout();
            queueBands();
            emit('resize');
            return true;
        }
        /** La zone de chaque volet prend les colonnes de son bord : ses panneaux — montrés, épinglés, retirés,
         *  partis dans une autre fenêtre — y retrouvent leur place gardée pour elle (`kept`), ou celle que leur
         *  ordre leur donne (`WamaLayout.turnPanel`). Ce n'est pas un geste : rien ne se garde pour autant. */
        function turnPanels(kept) {
            var turning = SIDES.filter(function (zone) { return sides[zone].getColumn() !== panelColumns(zone); });
            turning.forEach(function (zone) { turnZone(zone, kept); });
            if (turning.length) refitAll();
        }
        function turnZone(zone, kept) {
            var panel = sides[zone], columns = panelColumns(zone);
            quietly(function () {
                var live = {}, away = {}, all = {};
                [pins.places(), hiddenPlaces, windows.places()].forEach(function (places) {
                    Object.keys(places).forEach(function (key) {
                        if (places[key].grid === panel) away[key] = all[key] = places[key];
                    });
                });
                panel.engine.nodes.forEach(function (n) { if (n.id) live[n.id] = { x: n.x, y: n.y, w: n.w, h: n.h }; });
                var order = panelOrder(zone, live), others = Object.keys(all).filter(function (key) { return order.indexOf(key) < 0; });
                order = order.concat(others);
                Object.keys(live).forEach(function (key) { live[key] = all[key] = lift(key); });
                panel.column(columns, 'none');
                showAcross(zone);
                var turned = Layout.turnPanel(all, columns, order, function (key) { return !!away[key]; }), places = kept ? kept() : {};
                Object.keys(all).forEach(function (key) {
                    var own = places[key] && places[key].zone === zone ? places[key] : turned[key];
                    turned[key] = { x: own.x, y: own.y, w: own.w, h: all[key].h, grid: panel };
                });
                Object.keys(away).forEach(function (key) { Object.assign(away[key], turned[key]); });
                panel.batchUpdate();
                Object.keys(live).sort(function (a, b) { return turned[a].y - turned[b].y || turned[a].x - turned[b].x; })
                    .forEach(function (key) { land(key, turned[key]); });
                panel.batchUpdate(false);
            });
        }
        // L'écran devient étroit, ou cesse de l'être : chaque volet reprend le bord de ce contexte.
        global.addEventListener('wama:panel-edges', function () { turnPanels(keptPlaces); });
        if (global.WamaPanels) {
            global.WamaPanels.follow({
                adjustable: function () { return may('resize'); },
                movable: function () { return may('pin'); },
                keep: function (side, px) {
                    if (!api.resize(side + '_panel', { w: px, h: px })) showSidePanels();
                },
                show: function (side) { api.showTab(side + '_panel'); },
            });
            // Le TITRE d'un volet le déplace, et son épingle en ouvre le menu — au clavier
            // aussi : les gestes d'un panneau.
            Object.keys(Layout.SIDE_PANELS).forEach(function (id) {
                var side = Layout.SIDE_PANELS[id], el = global.WamaPanels.panelOf(side);
                var head = el && el.querySelector('[data-wama-panel-head]');
                if (!head) return;
                var pinBtn = Layout.headButton('fa-thumbtack', 'Garder ce volet à un autre bord de la page…', function () {
                    pins.sideMenu(id, pinBtn);
                });
                pinBtn.classList.add('wama-panel-pin');
                head.appendChild(pinBtn);
                if (global.WamaGestures) global.WamaGestures.track(head, {
                    touchAction: false, threshold: 6,
                    start: function (ev) {
                        // Un de ses ONGLETS tire le panneau qu'il porte ; le sien, comme le vide du titre, le volet.
                        var tab = ev.target.closest('[data-side-tab]'), key = tab && tab.dataset.sideTab !== id ? tab.dataset.sideTab : '';
                        if (!may('pin') || global.WamaPanels.isNarrow() || sideWindows.has(id) || (!tab && ev.target.closest('button, a, input'))) return false;
                        // (L'autre volet peut être un de ces onglets.)
                        if (!key || Layout.SIDE_PANELS[key]) return { side: key || id };
                        return lets(key, 'move') ? { key: key } : false;
                    },
                    move: function (ev, c) {
                        if (!c.drag) c.drag = c.key ? pins.dragPanel(c.key) : pins.dragSide(c.side, pins.covers[c.side].name);
                        if (!c.key) document.body.classList.add('wama-panel-moving');
                        if (c.drag) c.drag.move(ev.clientX, ev.clientY);
                    },
                    end: function (ev, c, how) {
                        document.body.classList.remove('wama-panel-moving');
                        if (!c.drag) return;
                        if (how.cancelled) c.drag.cancel(); else c.drag.end();
                    },
                });
            });
        }
        /** Le panneau `key` oublie sa hauteur réglée à la main : il reprend celle de sa nature — son contenu,
         *  ou ce que la page lui déclare là. Faux s'il n'en avait pas. */
        function releaseHeight(key) {
            if (!handSized(key)) return false;
            contentsOf(key).forEach(function (id) { delete sizedByHand[id]; });
            var one = shownOfPanel(key), rec = frames[one], node = containerEl(key).gridstackNode;
            // Repliée, elle le reste : c'est la hauteur qu'elle aura dépliée qui s'oublie.
            if (isFolded(key)) { if (declaredHere(rec, 'grid')) openRows[key] = rec.slot.h; }
            else if (layout.nests[one] || followsContent(rec)) refit(rec);
            else if (node && node.grid === grid && declaredHere(rec, 'grid')) setRows(node, rec.slot.h);
            settle();
            queueBands();
            emit('resize');
            return true;
        }
        /** RETAILLER une PART dans sa brique composée — la frontière de deux sœurs (`WamaLayout.nests`,
         *  `resize`) ; `id`, une LISTE : la sous-composition de ces briques. */
        function resizePartGesture(id, how) {
            var first = [].concat(id)[0];
            if (!canArrange(keyOf(first), 'resizePart') || !nestHead(first) || !nesting.resize(id, how || {})) return false;
            settle();
            emit('resize');
            return true;
        }
        /** INSÉRER le panneau de `id` sur la frontière jointe de ceux de `left` et `right` — le lâcher
         *  sur cette frontière ; l'un des deux vide, en haut ou en bas de leur colonne ; faux s'ils ne se
         *  touchent pas, ou si la place manque. */
        function insertGesture(id, left, right) {
            var key = keyOf(id), a = left ? keyOf(left) : '', b = right ? keyOf(right) : '';
            if (!canArrange(key) || (!a && !b) || hiddenPlaces[key] || key === a || key === b) return false;
            var seam = seamTargets(key, placeOf(key)).filter(function (s) { return s.left === a && s.right === b; })[0];
            if (!seam) return false;
            insertAt(key, seam.plan);
            return true;
        }
        // Imbriquer, sortir, ranger, superposer et les onglets : les gestes communs à tout moteur.
        var arranging = Layout.arranging({ layout: layout, nesting: nesting, tabbing: tabbing, isShown: isShown,
                                           keyOf: keyOf, canArrange: canArrange,
                                           folds: folds, refolded: refolded, mayFold: mayFold,
                                           opacities: opacities, sections: sections, repainted: repainted, showSide: pins.showSide, pin: pinGesture });
        /** Épingler le panneau de `id` au bord `edge` — à côté du panneau de `beside` quand on le
         *  donne (après lui, avant si `before`) ; `edge` vide : il revient dans la page. Une
         *  préférence de LECTURE : vaut aussi disposition figée (le menu de l'épingle le permet), pas
         *  sur une colonne. */
        function pinGesture(id, edge, beside, before) {
            var near = Layout.SIDE_PANELS[beside] ? beside : beside ? keyOf(beside) : undefined;
            if (Layout.SIDE_PANELS[id]) return pinSide(id, edge, near, !!before);
            var key = keyOf(id);
            if (!key || windows.has(key) || !mayPin(key) || !keepsFrozen(key)) return false;
            if (edge && !pins.allowed(edge)) return false;
            if (edge) pins.dock(key, edge, near, !!before);
            else pins.pin(Docks.without(layout.docked, key));
            return true;
        }
        /** Le panneau de `id` dans une AUTRE FENÊTRE — le menu de l'épingle, à ses conditions (pas sur
         *  une colonne) —, puis de retour. Vrai s'il est parti (le navigateur peut bloquer), revenu. */
        function openWindowGesture(id) {
            if (Layout.SIDE_PANELS[id]) {
                if (!pins.covers[id] || sideWindows.has(id) || !sidesWide() || !may('openWindow')) return false;
                sideWindows.open(id);
                return sideWindows.has(id);
            }
            var key = keyOf(id);
            if (!key || windows.has(key) || !onFullGrid() || !shownOf(key) || !mayPin(key) || !keepsFrozen(key)) return false;
            windows.open(key);
            return windows.has(key);
        }
        function closeWindowGesture(id) {
            if (sideWindows.has(id)) { sideWindows.close(id); return true; }
            var key = keyOf(id);
            if (!key || !windows.has(key)) return false;
            windows.close(key);
            return true;
        }
        /** Retirer la brique `id` de la page (la croix de son titre). */
        function removeGesture(id) {
            if (!may('remove') || !frames[id] || isRemoved(id)) return false;
            removeBrick(id);
            return true;
        }

        /** La disposition dans le VOCABULAIRE de WAMA (`wama-layout.js`, 2026-12-15) — ce qu'une
         *  garde lit au lieu de l'intérieur de gridstack. Chaque zone : ses places, un panneau
         *  composé y est une brique COMPOSÉE (`nest`, son arbre) ; un panneau dont le contenu s'est retiré garde sa place ;
         *  les bords d'épinglage à part ; ce qui est parti dans une autre fenêtre est `away`. */
        function describe() {
            // Une brique RETIRÉE n'est plus dans la disposition (son panneau garde sa place, caché) ;
            // un panneau dont le contenu s'est seulement retiré, si.
            var keep = function (id) { return !isRemoved(id); };
            var leafOf = function (key) { return Layout.leafOf(layout.nests, layout.tabs, key); };
            var inZone = { grid: [], panel: [] };
            SIDES.forEach(function (zone) { inZone[zone] = []; });
            // Les panneaux CACHÉS d'abord : à rangée égale, ceux que la grille a remontés sur leur
            // place viennent après eux — c'est là qu'ils reviennent quand leur contenu revient.
            Object.keys(hiddenPlaces).forEach(function (key) {
                var p = hiddenPlaces[key];
                inZone[sideZone(p.grid) || 'grid'].push({ id: key, x: p.x, y: p.y, w: p.w, h: p.h });
            });
            zones.forEach(function (g) {
                g.getGridItems().forEach(function (el) {
                    var n = el.gridstackNode;
                    if (n && n.id) inZone[zoneName(g)].push({ id: n.id, x: n.x, y: n.y, w: n.w, h: n.h });
                });
            });
            var found = { centre: Layout.prune(Layout.fromPlaces(inZone.grid, leafOf), keep), panel: null };
            // Dans un volet, chacun à son rang (`heldPanel`), comme la disposition le garde.
            SIDES.forEach(function (zone) {
                var shown = {};
                inZone[zone].forEach(function (p) { if (!hiddenPlaces[p.id]) shown[p.id] = p; });
                var held = heldPanel(zone, shown);
                var places = Object.keys(held).map(function (key) { return Object.assign({}, held[key], { id: key }); });
                found[zone] = Layout.prune(Layout.fromPanel(places, leafOf, sides[zone].getColumn()), keep);
            });
            return {
                engine: 'grid', frozen: !!layout.frozen, zones: found,
                edges: Layout.edgeNodes(layout.docked, leafOf, keep), sides: Layout.sideNodes(layout.docked, leafOf, keep),
                away: windows.keys().concat(sideWindows.keys()),
            };
        }

        var api = {
            /** Les titres des briques mères, refaits : la page a maintenant le sien à y mettre (`motherTitle`). */
            retitle: function () {
                Object.keys(shells).forEach(function (key) {
                    Layout.ownAll(shells[key], '.wama-nest-title').forEach(function (bar) { bar.textContent = ''; wireTitle(bar); });
                });
                paintFolds();
                syncLayoutTools();
            },
            /** La disposition dans le vocabulaire de WAMA (`describe`, ci-dessus). */
            describe: describe,
            /** Ce que la disposition GARDE, au format commun (`WamaLayout.fromStored`), avec les
             *  emplacements d'où elle part et les zones que la page porte : de quoi vérifier que
             *  la lecture commune du format rend ce que ce moteur montre. */
            kept: function () {
                return {
                    layout: { slots: layout.slots, frozen: !!layout.frozen, docked: layout.docked || {},
                              nests: layout.nests || {}, tabs: layout.tabs || {}, removed: layout.removed || [],
                              collapsed: layout.collapsed, opacity: layout.opacity, sections: layout.sections, side_panels: layout.side_panels || {} },
                    slots: slots.map(function (s) {
                        return { id: s.id, x: s.x, y: s.y, w: s.w, h: s.h, zone: s.zone, dock: s.dock };
                    }),
                    has: has(),
                    mark: layout.mark || '',         // '' : le compte ne garde rien, la page est celle du défaut
                };
            },
            /** Pose les cadres, monte les briques (`opts.mount`), reforme compositions et épinglages. */
            build: function () {
                building = true;
                try { buildAll(); }
                finally { building = false; }
                applyLevel();
                syncLayoutTools();
                paintFolds();
                refitAll();
                syncRemoved();                   // les briques que le compte a retirées se garent
                syncShown();
                pins.apply();
            },
            /** La disposition est-elle figée ? Une préférence du LECTEUR : vaut aussi en lecture seule. */
            frozen: function () { return !!layout.frozen; },
            setFrozen: setFrozen,
            /** « Disposition par défaut » : celle que la page déclare (l'épinglage reste). */
            reset: resetLayout,
            /** La disposition enregistrée : une promesse, tenue une fois le dernier geste reçu. */
            saved: savedLayout,
            /** Le contenu de la brique `id` s'est retiré ou est revenu : son panneau suit. */
            setShown: setShown,
            /** Le panneau d'une brique dans une autre fenêtre (geste de l'utilisateur), puis de retour. */
            openWindow: openWindowGesture,
            closeWindow: closeWindowGesture,
            /** La palette : ce que la page porte, remettre, ajouter, glisser. */
            bricks: bricksOnPage, putBack: putBack, add: add, dragIn: dragFromPalette,
            /** Les gestes par leur nom (ci-dessus) : placer, retailler, insérer, imbriquer, ranger,
             *  désimbriquer, épingler, retirer, superposer. */
            places: livePlaces,
            move: moveGesture, nest: arranging.nest, unnest: arranging.unnest, pin: pinGesture,
            remove: removeGesture, superpose: arranging.superpose, showTab: arranging.showTab, leaveTab: arranging.leaveTab,
            resize: resizeGesture, resizeBy: resizeBy, resizePart: resizePartGesture, insert: insertGesture, shift: arranging.shift, reorderTab: arranging.reorderTab,
            collapse: arranging.collapse, expand: arranging.expand, rename: arranging.rename, setOpacity: arranging.setOpacity,
            orderSections: arranging.orderSections,
            /** L'élément du panneau d'une brique (la palette y mène l'œil après la pose). */
            elementOf: function (id) { return frames[id] ? frames[id].section : null; },
        };
        // L'INTERFACE (`wama-layout.js`) connaît la disposition de la page, quel que soit son moteur.
        return Layout.adopt(api);
    }

    global.WamaBrickLayout = { create: create, narrow: NARROW,
                               /** La rangée de la grille (`WamaLayout.ROW_HEIGHT`, celle du serveur). */
                               get cellHeight() { return global.WamaLayout.ROW_HEIGHT; } };
})(window);
