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
 *     décision de Fabien). Deux ZONES : la grille du centre et la COLONNE du volet droit
 *     (`panelRoot`, `zone='panel'`), où l'on réordonne et règle la hauteur ; une brique passe de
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
 *         root, page, panelRoot,   // la grille, l'élément qui porte `.is-frozen`, la colonne du volet
 *         frameHost,               // où poser le cadre des bords (défaut : à côté de la grille)
 *         slots,                   // les emplacements DÉCLARÉS : [{id, x, y, w, h, zone?, fit?}]
 *                                  // (`fit` : à la hauteur de son contenu, `sized`)
 *         columns, maxRows, dockEdges,     // ce que le serveur applique — jamais recopié ici
 *         layout,                  // la disposition gardée : {slots, frozen, stored, nests, tabs,
 *                                  //   docked, removed, added}
 *         url, key,                // la route qui la garde ; la clé du secours du navigateur
 *         defOf(slot),             // ce que la brique déclare : `dockable`, `rowWidth`
 *         titleOf(slot, def),      // le titre de son panneau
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

    function readLayout(key) {
        try { return JSON.parse(localStorage.getItem(key) || 'null'); } catch (e) { return null; }
    }
    function writeLayout(key, value) {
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
        // La COLONNE du volet (2026-10-21, décision de Fabien) : une seconde zone, d'une colonne —
        // on y réordonne, on y règle la hauteur, une brique passe d'une zone à l'autre en la
        // glissant. Absente (page sans volet), tout reste dans la grille. Sans grille (le volet
        // d'une page d'app, 2026-10-28), tout est dans la colonne.
        var panelRoot = opts.panelRoot || null;
        var page = opts.page || root || panelRoot;
        var grid = root ? global.GridStack.init({
            column: COLUMNS, cellHeight: CELL_HEIGHT, margin: 6, float: false,
            handle: '.wama-brick-head', resizable: { handles: 'e, se, s, sw, w' },
            // Le titre d'une brique FILLE la sort de sa composition (`dragMembers`), il ne tire pas
            // tout le panneau : la grille l'ignore (2026-12-22).
            draggable: { handle: '.wama-brick-head', cancel: MEMBER_HEAD },
            staticGrid: !!layout.frozen, acceptWidgets: !!panelRoot,
            // Téléphone : une colonne, les panneaux dans l'ordre de la grille (option de gridstack).
            // Au-dessus du seuil, gridstack prend `columnMax` — 12 s'il n'est pas dit (relevé le
            // 2026-12-20, la grille passant à 48 : toutes les briques rognées à 12, empilées).
            columnOpts: { breakpointForWindow: true, breakpoints: [{ w: NARROW, c: 1 }], layout: 'list',
                          columnMax: COLUMNS },
        }, root) : null;
        var panel = panelRoot ? global.GridStack.init({
            column: 1, cellHeight: CELL_HEIGHT, margin: 6, float: false, minRow: rowsFor(LEAST),
            handle: '.wama-brick-head', resizable: { handles: 's' },
            draggable: { handle: '.wama-brick-head', cancel: MEMBER_HEAD },
            staticGrid: !!layout.frozen, acceptWidgets: true,
        }, panelRoot) : null;
        var zones = [grid, panel].filter(Boolean);
        function showFrozen(on) {
            page.classList.toggle('is-frozen', on);
            if (panelRoot) panelRoot.classList.toggle('is-frozen', on);
        }
        showFrozen(!!layout.frozen);
        /** La zone d'une place : celle qu'elle porte (gardée), sinon celle que l'emplacement
         *  déclare ; une place gardée sans zone date d'avant la colonne : la grille. */
        function zoneOf(slot, place) {
            var zone = place === slot ? (slot.zone || 'grid') : ((place && place.zone) || 'grid');
            return (zone === 'panel' && panel) || !grid ? 'panel' : 'grid';
        }
        function gridOf(zone) { return zone === 'panel' ? panel : grid; }
        function placeIn(zone, place) {
            return zone === 'panel' ? { x: 0, y: place.y, w: 1, h: place.h }
                                    : { x: place.x, y: place.y, w: place.w, h: place.h };
        }
        // Une disposition gardée par ce navigateur AVANT la garde par compte est reprise une fois.
        // Elle dit son unité depuis le 2026-12-20 (`{columns, slots}`, `keepHere`) ; avant, elle
        // n'était que ses places, en douzièmes (`WamaLayout.inColumns`). Ses rangées depuis le
        // 2026-12-21 (`row_height`) ; avant, des rangées de 46 px (`WamaLayout.inRows`).
        var here = !layout.stored && readLayout(opts.key);
        var migrated = here ? Layout.inRows(Layout.inColumns(here.columns ? here.slots : here, here.columns, COLUMNS),
                                            here.row_height, CELL_HEIGHT) : null;
        if (migrated) layout.slots = migrated;
        var saved = layout.slots || {};
        /** Les briques du volet dont la hauteur a été réglée À LA MAIN : elles ne suivent plus leur
         *  contenu (`followsContent`) — gardé avec la disposition (`sized`). */
        var sizedByHand = {};
        Object.keys(saved).forEach(function (id) { if (saved[id] && saved[id].sized) sizedByHand[id] = true; });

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
            content.appendChild(section);
            var rec = { slot: slot, def: def, el: el, section: section, head: head, body: body,
                        brick: {}, zone: zone, place: placeIn(zone, place) };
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
        // (`gs-resize-handles`). Seule dans son panneau : une brique composée partage sa hauteur.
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
        // rétrécissait écrasait le panneau composé voisin (`check_surface_stack`, 2026-12-19) — la brique qui y
        // tombe sous le minimum se réduit désormais à son titre (`syncBands`, ci-dessous).
        /** Le nœud gridstack du panneau qui MONTRE la brique `rec` : le sien, ou celui de son groupe
         *  d'onglets quand elle en est l'onglet montré (2026-12-21 : la hauteur d'un groupe suit la
         *  nature de la brique visible) ; null dans une brique composée, ou onglet caché. */
        function shownNode(rec) {
            var key = Layout.tabGroupOf(layout.tabs, rec.slot.id);
            if (!key) return rec.el.gridstackNode;
            return shownTab(key) === rec.slot.id && shells[key] ? shells[key].gridstackNode : null;
        }
        function followsContent(rec) {
            var node = shownNode(rec);
            if (rec.resizing || !node || !node.grid) return false;
            // Réduite dans la largeur, son corps est masqué : rien à suivre (`syncBands`).
            if (rec.section.classList.contains('is-narrow')) return false;
            if (node.grid !== grid && node.grid !== panel) return !sizedByHand[rec.slot.id] && !!rec.slot.fit;
            var zone = node.grid === panel ? 'panel' : 'grid';
            return Layout.follows(rec.slot, zone, chosenHeight(rec, zone));
        }
        /** Qui a choisi la hauteur de la brique `rec`, posée dans `zone` : `'hand'`, `'page'` (un
         *  emplacement que la page déclare au centre, et qui y est) ou `''`. */
        function chosenHeight(rec, zone) {
            if (sizedByHand[rec.slot.id]) return 'hand';
            return zone === 'grid' && !rec.slot.added && (rec.slot.zone || 'grid') === 'grid' ? 'page' : '';
        }
        function sized(key, at) {
            var rec = frames[key];
            if (rec && rec.slot.fit && !shells[key]) rec.el.setAttribute('gs-resize-handles', 'e,w');
            // Une brique qui refuse d'être réagencée (`WamaLayout.allows`) : ni glisser ni poignée.
            if (rec && !lets(key, 'move')) { at.noMove = true; at.noResize = true; }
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
            var node = rec && shownNode(rec);
            if (!node || !node.grid || rec.section.hidden || !followsContent(rec)) return;
            var cell = node.grid.getCellHeight(true);
            if (!cell || !node.el.clientHeight) return;
            var chrome = node.el.clientHeight - rec.body.clientHeight;
            var rows = Math.max(1, Math.ceil((contentHeight(rec.body) + chrome) / cell));
            if (node.grid === panel) rows = Math.min(rows, panelFitRows(rec, cell));
            // Au centre, une brique qui suit son contenu ne descend pas sous le plancher que la page
            // lui déclare (`WamaLayout.floorOf`, 2026-12-20), et n'a d'autre borne que la hauteur
            // d'une disposition (`maxRows`, celle que le serveur valide).
            var zone = node.grid === panel ? 'panel' : node.grid === grid ? 'grid' : '';
            rows = Math.min(Math.max(rows, Layout.floorOf(rec.slot, zone, chosenHeight(rec, zone))), MAX_ROWS);
            if (rows === node.h) return;
            // Ce n'est pas un geste : la hauteur suit le contenu, rien ne se garde pour autant.
            var was = resetting;
            resetting = true;
            try { node.grid.update(node.el, { h: rows }); } finally { resetting = was; }
        }
        /** Le plus de rangées que la brique `rec` prend dans le volet en suivant son contenu (au
         *  moins `LEAST` px) : la borne de sa nature, celle de l'interface (`WamaLayout.fitLimit`). */
        function panelFitRows(rec, cell) {
            var limit = Layout.fitLimit(rec.slot, 'panel', global.innerHeight);
            return limit === Infinity ? Infinity : Math.max(Math.ceil(LEAST / cell), Math.floor(limit / cell));
        }
        function refitAll() { Object.keys(frames).forEach(function (id) { refit(frames[id]); }); }
        /** Le contenu change de taille (une card dépliée, une liste qui s'allonge) ou d'enfants :
         *  la brique suit — observée quelle que soit sa zone, elle peut changer de zone. */
        function watchContent(rec) {
            if (!global.ResizeObserver) return;
            var sizes = new global.ResizeObserver(function () { refit(rec); });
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
        // d'un panneau bas y gardait 16 px de corps illisible (48 px, `check_surface_stack`), elle y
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
            var reduced = {}, narrow = {};
            containers().forEach(function (key) {
                var content = containerEl(key).querySelector('.grid-stack-item-content');
                var width = content ? content.clientWidth : 0, tree = layout.nests[key];
                (tree ? Layout.narrowsOf(tree, width) : Layout.narrows(width) ? membersOf(key) : [])
                    .forEach(function (id) { narrow[id] = true; });
            });
            var reopened = [];
            Object.keys(frames).forEach(function (id) {
                var was = frames[id].section.classList.contains('is-narrow');
                frames[id].section.classList.toggle('is-narrow', !!narrow[id]);
                if (was && !narrow[id]) reopened.push(frames[id]);
            });
            var follows = function (id) { return !!frames[id] && followsContent(frames[id]); };
            containers().forEach(function (key) {
                var content = containerEl(key).querySelector('.grid-stack-item-content');
                var height = content ? content.clientHeight : 0;
                var tree = layout.nests[key];
                // Un groupe d'onglets : seule la brique montrée a une hauteur, celle du panneau.
                var one = layout.tabs[key] ? shownTab(key) : key;
                (tree ? Layout.bandsOf(tree, height, follows)
                      : Layout.reduces(height, follows(one)) ? [one] : [])
                    .forEach(function (id) { if (!narrow[id]) reduced[id] = true; });
            });
            Object.keys(frames).forEach(function (id) {
                frames[id].section.classList.toggle('is-reduced', !!reduced[id]);
            });
            // Une sous-composition dont toutes les briques sont réduites se replie à leurs titres
            // (`collapsedOf`, décision de Fabien du 2026-12-22).
            Object.keys(layout.nests).forEach(function (key) {
                var shell = shells[key], folded = {};
                if (!shell) return;
                Layout.collapsedOf(layout.nests[key], Object.keys(reduced)).forEach(function (path) { folded[path] = true; });
                shell.querySelectorAll('.wama-brick-nest').forEach(function (n) {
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
        layout.docked = layout.docked || {};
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

        /** La tête du panneau (brique composée ou onglets) où est la brique `id`, ou null. */
        function groupOf(id) { return Layout.groupOf(layout.nests, id) || Layout.tabGroupOf(layout.tabs, id); }
        /** La brique que le panneau `key` montre en titre : son onglet montré pour un groupe d'onglets,
         *  sa tête sinon. */
        function shownOfPanel(key) { return layout.tabs[key] ? shownTab(key) : key; }
        /** Les briques du panneau `key`, dans leur ordre (lui seul s'il n'en porte pas d'autres). */
        function membersOf(key) {
            if (layout.nests[key]) return Layout.nestIds(layout.nests[key]);
            return layout.tabs[key] ? layout.tabs[key].ids.slice() : [key];
        }
        /** Les panneaux de la page : une brique seule, ou la tête d'un panneau composé — hors de ceux qui sont
         *  partis dans une autre fenêtre (`windows`), que la page ne range plus. */
        function containers() {
            return slots.map(function (s) { return s.id; }).filter(function (id) {
                if (!frames[id] || windows.has(id)) return false;
                var key = groupOf(id);
                return !key || key === id;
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
        function labelOf(key) {
            return membersOf(key).map(titleOf).join(layout.tabs[key] ? ' | ' : ' + ');
        }
        /** La place d'une zone : la colonne du volet n'a qu'une colonne. */
        function fit(at, g) {
            return g === panel ? { x: 0, y: at.y, w: 1, h: at.h }
                               : { x: at.x, y: at.y, w: Math.min(at.w, COLUMNS), h: at.h };
        }
        /** La section de la brique `id`, rendue à elle-même : ni poids, ni onglet caché. */
        function sectionOf(id) {
            var section = frames[id].section;
            section.style.removeProperty('--wama-nest-weight');
            section.classList.remove('is-tab-hidden');
            return section;
        }
        function putSolo(id, at, g) {
            var rec = frames[id];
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
            var el = document.createElement('div');
            el.className = 'grid-stack-item wama-brick-stack-shell wama-brick-composed';
            el.dataset.panel = key;
            var content = document.createElement('div');
            content.className = 'grid-stack-item-content';
            Layout.fillNest(content, tree, sectionOf);
            el.appendChild(content);
            g.el.appendChild(el);
            var place = fit(at, g);
            place.id = key;
            g.makeWidget(el, place);
            shells[key] = el;
            watchBand(el);
            return el;
        }
        /** Un groupe d'ONGLETS (`{ids, active}`) posé en un panneau à `at` : une barre d'onglets — son
         *  espace vide est la poignée du groupe entier (Premiere), un onglet se clique pour passer au
         *  premier plan et se glisse pour sortir du groupe (`dragTab`) — puis les sections, une seule
         *  montrée. La section montrée garde son titre (ses outils), sans son nom, déjà sur l'onglet. */
        function buildTabs(group, at, g) {
            var key = group.ids[0];
            var el = document.createElement('div');
            el.className = 'grid-stack-item wama-brick-stack-shell wama-brick-tabs';
            el.dataset.panel = key;
            var content = document.createElement('div');
            content.className = 'grid-stack-item-content';
            var bar = document.createElement('div');
            bar.className = 'wama-brick-head wama-brick-tabbar has-tools';
            bar.setAttribute('role', 'tablist');
            group.ids.forEach(function (id) {
                var tab = document.createElement('button');
                tab.type = 'button';
                tab.className = 'wama-brick-tab';
                tab.dataset.tab = id;
                tab.setAttribute('role', 'tab');
                tab.textContent = titleOf(id);
                tab.addEventListener('click', function () { tabbing.show(id); });
                bar.appendChild(tab);
            });
            dragTabs(bar);
            content.appendChild(bar);
            group.ids.forEach(function (id) { content.appendChild(sectionOf(id)); });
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
        /** L'onglet MONTRÉ du groupe `key` : l'ouvert, s'il a quelque chose à montrer, sinon le premier
         *  qui en a — un onglet retiré de la page ou dont le contenu s'est retiré n'a pas d'onglet. */
        function shownTab(key) {
            var group = layout.tabs[key], ids = group ? group.ids : [];
            var open = function (id) { return frames[id] && !frames[id].section.hidden && !isRemoved(id); };
            return open(group && group.active) ? group.active : ids.filter(open)[0] || (group && group.active);
        }
        /** La barre et les sections du groupe `key` d'après l'onglet ouvert. */
        function syncTabs(key) {
            var el = shells[key], group = layout.tabs[key];
            if (!el || !group) return;
            var shown = shownTab(key);
            el.querySelectorAll('.wama-brick-tab').forEach(function (tab) {
                var id = tab.dataset.tab, on = id === shown;
                tab.hidden = frames[id].section.hidden || isRemoved(id);
                tab.classList.toggle('is-active', on);
                tab.setAttribute('aria-selected', on ? 'true' : 'false');
            });
            group.ids.forEach(function (id) { frames[id].section.classList.toggle('is-tab-hidden', id !== shown); });
        }
        /** Glisser un ONGLET le sort de son groupe — vers un autre titre, une frontière, une case de
         *  la page —, ou le replace dans le sien (`reorder`) : le chemin du glisser de la palette
         *  (`pins.dragIn`), dont `bring` est ici la sortie du groupe. Disposition modifiable seulement. */
        var draggingTab = null;             // l'onglet qu'on tire hors de son groupe (`dragTabs`)
        function dragTabs(bar) {
            if (!global.WamaGestures) return;
            global.WamaGestures.track(bar, {
                touchAction: false, threshold: 6,
                start: function (ev) {
                    var tab = ev.target.closest('.wama-brick-tab');
                    if (!tab || layout.frozen || !lets(tab.dataset.tab, 'unnest')) return false;
                    return { id: tab.dataset.tab, drag: null };
                },
                move: function (ev, c) {
                    if (!c.drag) {
                        var place = placeOf(keyOf(c.id)) || { w: FROM_PANEL_W, h: rowsFor(184) };
                        draggingTab = c.id;
                        c.drag = pins.dragIn(c.id, titleOf(c.id), { w: place.w, h: place.h });
                        if (!c.drag) { draggingTab = null; return; }
                    }
                    c.drag.move(ev.clientX, ev.clientY);
                },
                end: function (ev, c, how) {
                    draggingTab = null;
                    if (!c.drag) return;
                    if (how.cancelled) { c.drag.cancel(); return; }
                    c.drag.end(function (target) {
                        var own = keyOf(c.id);
                        if (target.kind === 'tabs' && keyOf(target.tab) === own) {
                            tabbing.reorder(c.id, target.index);
                            return false;
                        }
                        return tabbing.leave(c.id);
                    });
                },
            });
        }
        /** Glisser le titre d'une brique FILLE la sort de sa composition et la pose où on la lâche,
         *  avec la grammaire de tout lâcher (décision de Fabien du 2026-12-22 : « déplacer une brique
         *  fille pour la placer directement au niveau supérieur ou inférieur ») — la bande d'une
         *  brique mère la remonte d'un niveau, l'intérieur d'une sœur la descend, ailleurs elle va où
         *  irait un panneau. Le chemin de l'onglet (`dragTabs`), dont `bring` est ici `detach`. Le
         *  titre de la brique de TÊTE tire tout le panneau, comme avant. */
        function dragMembers(zone) {
            if (!global.WamaGestures) return;
            global.WamaGestures.track(zone, {
                touchAction: false, threshold: 6,
                start: function (ev) {
                    if (layout.frozen || ev.target.closest('button, select, input, textarea, a')) return false;
                    var head = ev.target.closest(MEMBER_HEAD), section = head && head.closest('.wama-brick-section');
                    var id = section && section.dataset.slot;
                    if (!id || !frames[id] || !layout.nests[groupOf(id)] || !lets(id, 'unnest')) return false;
                    return { id: id, drag: null };
                },
                move: function (ev, c) {
                    if (!c.drag) {
                        var place = placeOf(keyOf(c.id)) || { w: FROM_PANEL_W, h: rowsFor(184) };
                        var share = Layout.nestShare(layout.nests[keyOf(c.id)], c.id);
                        c.drag = pins.dragIn(c.id, titleOf(c.id), { w: Math.max(1, Math.round(place.w * share.w)),
                                                                     h: Math.max(1, Math.round(place.h * share.h)) });
                        if (!c.drag) return;
                    }
                    c.drag.move(ev.clientX, ev.clientY);
                },
                end: function (ev, c, how) {
                    if (!c.drag) return;
                    if (how.cancelled) { c.drag.cancel(); return; }
                    c.drag.end(function () { stacking.detach(c.id); return true; });
                },
            });
        }
        /** Retire un panneau de sa zone (sans détruire ses briques) : rend sa place et sa zone. */
        function take(key) {
            var el = containerEl(key), node = el.gridstackNode, place = placeOf(key);
            var g = (place && place.grid) || zones[0];
            var at = place ? { x: place.x, y: place.y, w: place.w, h: place.h }
                           : { x: 0, y: 0, w: Math.round(COLUMNS / 3), h: rowsFor(184) };   // un tiers de la grille, 184 px
            if (node && node.grid) node.grid.removeWidget(el, false, false);
            if (el.parentNode) el.parentNode.removeChild(el);
            pins.forget(key, el);
            el.hidden = false;
            delete shells[key];
            delete hiddenPlaces[key];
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
            if (!g || g === panel || !g.engine) return 0;
            var columns = g.getColumn(), free = 0, step = side === 'left' ? -1 : 1;
            var nodes = g.engine.nodes.filter(function (n) {
                return !(n.el && skip && n.el.dataset.panel === skip)
                    && n.y < place.y + place.h && n.y + n.h > place.y;
            });
            for (var c = side === 'left' ? place.x - 1 : place.x + place.w; c >= 0 && c < columns; c += step) {
                if (nodes.some(function (n) { return n.x <= c && c < n.x + n.w; })) break;
                free++;
            }
            return free;
        }
        var stacking = Layout.nests({
            layout: layout, placeOf: placeOf, take: take, solo: putSolo, nest: buildShell,
            maxRows: MAX_ROWS, quietly: quietly, room: room,
            restacked: function () {
                if (onFullGrid()) layout.slots = layoutNow();
                syncLayoutTools();
                syncShown();
                pins.apply();
                persistLayout();
                queueBands();                    // une composition change : la part de chacune aussi
            },
        });
        // SUPERPOSER : commun à tout moteur (`WamaLayout.superposing` — l'ordre des onglets, l'onglet
        // ouvert, la tête) ; ce moteur pose un groupe (`buildTabs`) et montre l'onglet ouvert.
        var tabbing = Layout.superposing({
            layout: layout, placeOf: placeOf, take: take, solo: putSolo, tabs: buildTabs, quietly: quietly,
            // L'onglet ouvert change : une préférence de LECTURE, gardée figée aussi — la hauteur du
            // panneau suit la nature de la brique montrée.
            shown: function (key) {
                syncTabs(key);
                refit(frames[shownTab(key)]);
                syncLayoutTools();
                queueBands();
                persistLayout();
                emit('resize');
            },
            retabbed: function () {
                if (onFullGrid()) layout.slots = layoutNow();
                Object.keys(layout.tabs).forEach(function (key) { refit(frames[shownTab(key)]); });
                syncLayoutTools();
                syncShown();
                pins.apply();
                persistLayout();
                queueBands();
                emit('resize');
            },
        });

        // Les AUTRES FENÊTRES : communes à tout moteur depuis le 2026-12-15 (`WamaLayout.windows`) ;
        // ce moteur sort le panneau de sa zone (`lift`) et l'y remet (`bringBack`).
        var windows = Layout.windows({
            elementOf: containerEl, labelOf: labelOf, lift: lift, bringBack: bringBack,
            docked: function (key) { return !!pins.docked(key); },
            quietly: quietly,
            opened: function () { syncLayoutTools(); pins.apply(); },
            closed: function () { syncShown(); pins.apply(); syncLayoutTools(); },
            resized: function () { emit('resize'); },
        });

        // ── Les BORDS d'épinglage (cadre fixe, lignes, poignée, menu de l'épingle) : communs à tout
        // moteur depuis le 2026-12-15 (`WamaLayout.edges`). Ce moteur ne fournit que de quoi SORTIR
        // un panneau de sa zone et l'y REMETTRE, et la taille d'une case.
        var pins = Layout.edges({
            layout: layout, dockEdges: opts.dockEdges,
            frameHost: opts.frameHost || (page === root ? root.parentNode : page),
            panels: containers, elementOf: containerEl, lift: lift, land: land,
            span: function (place, side) {
                return side ? { field: 'w', unit: place.grid.cellWidth(),
                                max: (place.grid === panel ? 1 : COLUMNS) - place.x }
                            : { field: 'h', unit: CELL_HEIGHT, max: MAX_ROWS };
            },
            wide: function () { return onFullGrid(); },
            rowWidthOf: function (id) { return frames[id].def.rowWidth; },
            labelOf: labelOf, shownOf: shownOf, openWindow: windows.open,
            titles: pageTitles, cellAt: cellTarget, placeOf: placeOf, superpose: tabbing.superpose,
            // IMBRIQUER (marche 4, 2026-12-21) : au centre d'un panneau épinglé, sous lui tout entier ;
            // dans une section de la page, du côté visé de cette brique (`target`, `side`). Jamais dans
            // un groupe d'onglets ni un groupe dans une composition — superposer n'est pas imbriquer.
            nest: function (own, other, at, target, side) {
                if (layout.tabs[own] || layout.tabs[other]) return;
                stacking.nest(own, other, target == null ? null : target, side, at);
            },
            sections: pageSections, room: room,
            moveTo: moveTo,
            seams: seamTargets, insert: insertAt,
            keyOf: function (id) { return groupOf(id) || id; },
            quietly: quietly,
            pinned: function () { syncLayoutTools(); persistLayout(); },
            keep: function () { if (onFullGrid()) layout.slots = layoutNow(); persistLayout(); },
            resized: function () { emit('resize'); },
        });
        var dockFrame = pins.frame;
        [root, panelRoot, dockFrame].filter(Boolean).forEach(dragMembers);

        function toolButton(icon, title, fn) {
            var b = document.createElement('button');
            b.type = 'button';
            b.className = 'btn btn-xs';
            b.title = title;
            b.setAttribute('aria-label', title);
            b.innerHTML = '<i class="fas ' + icon + '"></i>';
            b.addEventListener('mousedown', function (e) { e.stopPropagation(); });
            b.addEventListener('click', function (e) { e.stopPropagation(); fn(b); });
            return b;
        }
        function layoutTools(rec) {
            var box = document.createElement('span');
            box.className = 'wama-brick-stack-tools';
            rec.head.appendChild(box);
            rec.stackTools = box;
            if (rec.def.dockable === false) return;
            // C'est le PANNEAU qui s'épingle : sa tête, celle de son groupe d'onglets aussi.
            rec.dockBtn = toolButton('fa-thumbtack', '', function (b) { pins.menu(keyOf(rec.slot.id), b); });
            rec.dockBtn.classList.add('wama-brick-dock');
            rec.head.appendChild(rec.dockBtn);
        }

        function openStackMenu(key, btn) {
            // Seuls les panneaux qui se laissent imbriquer (`WamaLayout.allows`) — le glisser vers un
            // titre suit la même règle (`pageTitles`).
            // Superposer n'est pas imbriquer : un groupe d'onglets n'entre pas dans une composition.
            var others = containers().filter(function (k) {
                return k !== key && shownOf(k) && lets(k, 'nest') && !layout.tabs[k];
            });
            Layout.menuAt(btn, others.length ? others.map(function (k) {
                return { icone: 'fas fa-object-group', libelle: labelOf(k),
                         agir: function () { stacking.join(key, k); } };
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
            return membersOf(key).some(function (id) {
                return !frames[id].section.hidden && !isRemoved(id);
            });
        }
        function isRemoved(id) { return layout.removed.indexOf(id) >= 0; }
        /** Une brique a quitté la page, y est revenue ou s'y est ajoutée : la palette se relit. */
        function tellBricks() { document.dispatchEvent(new CustomEvent('wama:bricks')); }
        /** Les briques que le compte a AJOUTÉES, par leur clé au registre — ce qui se garde. */
        function addedNow() {
            return slots.filter(function (s) { return s.added && !isRemoved(s.id); })
                .map(function (s) { return s.brick; });
        }
        /** Une brique retirée d'une PILE se masque dans son panneau ; seule, le panneau se gare. */
        function syncRemoved() {
            Object.keys(frames).forEach(function (id) {
                frames[id].section.style.display = isRemoved(id) ? 'none' : '';
            });
            syncAllTabs();
        }
        /** Chaque groupe d'onglets d'après ce que ses briques montrent : un onglet retiré, ou dont le
         *  contenu s'est retiré, n'a plus d'onglet, et un autre passe au premier plan. */
        function syncAllTabs() { Object.keys(layout.tabs).forEach(syncTabs); }
        /** La croix d'un titre : la brique `id` quitte la page — disposition modifiable seulement.
         *  Un panneau qui n'a plus rien à montrer quitte aussi son bord. */
        function removeBrick(id) {
            if (layout.frozen || isRemoved(id) || !lets(id, 'remove')) return;
            layout.removed = layout.removed.concat([id]);
            var key = groupOf(id) || id;
            if (!shownOf(key)) layout.docked = Docks.without(layout.docked, key);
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
            if (layout.frozen || !frames[id] || !isRemoved(id)) return false;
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
            if (layout.frozen || !grid || !onFullGrid()) return false;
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
        /** Le RANG d'un panneau dans sa zone : sa rangée dans la disposition gardée, sinon dans la
         *  déclarée, puis l'ordre de déclaration — ce qui ne bouge pas quand un panneau se retire. */
        function rankOf(key) {
            var place = (layout.slots && layout.slots[key]) || frames[key].slot;
            return [place.y, slots.indexOf(frames[key].slot)];
        }
        function before(a, b) { return a[0] < b[0] || (a[0] === b[0] && a[1] < b[1]); }
        /** La rangée où un panneau retiré revient : à la place du premier panneau montré qui le SUIT
         *  dans sa colonne (la grille écarte ce dernier), sinon sous le dernier. L'ordre ne dépend
         *  donc pas de l'ordre dans lequel la page montre ses sections (l'aperçu, puis les infos). */
        function backAt(key, place) {
            var mine = rankOf(key), next = null, end = 0;
            place.grid.getGridItems().forEach(function (item) {
                var n = item.gridstackNode;
                if (!n || !frames[n.id] || n.x >= place.x + place.w || n.x + n.w <= place.x) return;
                if (before(mine, rankOf(n.id))) next = next === null ? n.y : Math.min(next, n.y);
                else end = Math.max(end, n.y + n.h);
            });
            return next === null ? end : next;
        }
        /** Range chaque panneau selon ce qu'il montre ; rend vrai si l'un a changé de place. */
        function syncShown() {
            var was = resetting, moved = false;
            resetting = true;               // la grille qui se referme n'est pas un geste à garder
            try {
                containers().forEach(function (key) {
                    var el = containerEl(key), on = shownOf(key);
                    if (pins.docked(key)) { el.hidden = !on; return; }
                    el.hidden = false;
                    if (!on && !hiddenPlaces[key]) {
                        var away = lift(key);
                        if (!away) return;
                        hiddenPlaces[key] = away;
                        parking.appendChild(el);
                        moved = true;
                    } else if (on && hiddenPlaces[key]) {
                        var place = hiddenPlaces[key];
                        delete hiddenPlaces[key];
                        bringBack(key, place);
                        moved = true;
                    }
                });
            } finally { resetting = was; }
            return moved;
        }
        /** Rend un panneau à sa zone, à son RANG (`backAt`). */
        function bringBack(key, place) {
            var el = containerEl(key), at = fit(place, place.grid);
            at.y = backAt(key, place);
            at.id = key;
            place.grid.el.appendChild(el);
            place.grid.makeWidget(el, sized(key, at));
            // Une place occupée, la grille pose le nouveau venu DESSOUS : on l'y remonte, et c'est
            // alors l'occupant qu'elle écarte.
            if (el.gridstackNode && el.gridstackNode.y > at.y) place.grid.update(el, { y: at.y });
        }
        /** Le contenu de la brique `id` s'est retiré (`on` faux) ou est revenu. */
        function setShown(id, on) {
            var rec = frames[id];
            if (!rec || rec.section.hidden === !on) return;
            rec.section.hidden = !on;
            syncAllTabs();
            if (Layout.tabGroupOf(layout.tabs, id)) syncLayoutTools();   // l'onglet montré a pu changer
            syncShown();
            pins.apply();                   // revenu, un panneau épinglé regagne son bord
            if (!layout.frozen) tellBricks();
        }

        /** Les outils de disposition de chaque titre, d'après les compositions et les épinglages. */
        function syncLayoutTools() {
            Object.keys(frames).forEach(function (id) {
                var rec = frames[id], key = groupOf(id), tree = key ? layout.nests[key] : null;
                var tabbed = !!(key && layout.tabs[key]);
                // Sa place parmi ses sœurs (le sens de sa mère : monter/descendre, ou gauche/droite) ;
                // la tête du panneau (`i` 0) porte les outils du panneau.
                var sib = tree ? Layout.nestPlace(tree, id) : null;
                var i = tree ? (Layout.nestIds(tree)[0] === id ? 0 : 1) : 0;
                // Dans un groupe d'onglets, le titre MONTRÉ porte les outils du panneau (la tête de
                // l'épinglage) ; il n'a pas de nom à lui, l'onglet le dit.
                if (tabbed) i = id === shownTab(key) ? 0 : -1;
                // Une brique FILLE (pas la tête) : son titre la sort de la composition (`dragMembers`).
                rec.head.classList.toggle('is-member', !!tree && !tabbed && i !== 0);
                var box = rec.stackTools;
                if (!box) return;
                box.innerHTML = '';
                // Ce que la brique refuse (`WamaLayout.allows`) n'a pas d'outil dans son titre.
                var movable = lets(id, 'nest');
                var across = !!(sib && sib.dir === 'columns');
                if (sib && movable && sib.index > 0) box.appendChild(toolButton(across ? 'fa-chevron-left' : 'fa-chevron-up',
                    across ? 'Vers la gauche dans le panneau' : 'Monter dans le panneau',
                    function () { stacking.move(id, -1); }));
                if (sib && movable && sib.index < sib.count - 1) box.appendChild(toolButton(
                    across ? 'fa-chevron-right' : 'fa-chevron-down',
                    across ? 'Vers la droite dans le panneau' : 'Descendre dans le panneau',
                    function () { stacking.move(id, 1); }));
                if (tree && lets(id, 'unnest')) box.appendChild(toolButton('fa-object-ungroup', 'Détacher du panneau',
                    function () { stacking.detach(id); }));
                if (tabbed && lets(id, 'unnest')) box.appendChild(toolButton('fa-object-ungroup',
                    'Sortir cet onglet du groupe (il reprend une place à lui)', function () { tabbing.leave(id); }));
                if (i === 0 && movable && !tabbed) box.appendChild(toolButton('fa-object-group',
                    'Imbriquer un autre panneau dans celui-ci (une seule brique, déplacée ensemble)',
                    function (b) { openStackMenu(key || id, b); }));
                // L'épingle : sur la tête du panneau seulement — c'est le panneau qui s'épingle.
                var dockable = membersOf(key || id).some(function (one) { return frames[one].def.dockable; });
                var edge = i === 0 ? Docks.edgeOf(layout.docked, key || id) : '';
                if (rec.dockBtn) {
                    rec.dockBtn.hidden = i !== 0 || !lets(id, 'pin');
                    rec.dockBtn.classList.toggle('active', !!edge);
                    rec.dockBtn.classList.toggle('is-optional', !dockable && !edge);
                    rec.dockBtn.title = (edge ? pins.said(edge) + ' — ' : '') + 'Garder ce panneau à l’écran…';
                    rec.dockBtn.setAttribute('aria-pressed', edge ? 'true' : 'false');
                }
                // La croix : retirer cette brique de la page (masquée, figée, comme les autres outils).
                // Seul outil gardé par une brique réduite en bande dans la largeur (Fabien, 2026-12-20 :
                // « ne laisser que la croix pour pouvoir fermer l'onglet », comme ailleurs).
                if (lets(id, 'remove')) box.appendChild(toolButton('fa-xmark',
                    'Retirer de la page (la palette des briques la remet)', function () { removeBrick(id); }))
                    .classList.add('wama-brick-remove');
                rec.head.classList.toggle('has-tools', !!rec.hasTools
                    || !!(rec.dockBtn && !rec.dockBtn.hidden && (dockable || edge)));
            });
        }

        /** Pose les cadres — les compositions gardées reformées (une ancienne pile `stacks` relue en
         *  `rows`), une brique dans une seule —, puis monte les briques dans l'ordre déclaré, chacune
         *  déjà attachée à la page où qu'elle soit. */
        function buildAll() {
            var known = {}, inGroup = {};
            slots.forEach(function (s) { known[s.id] = true; });
            var groups = layout.nests = Layout.cleanNests(layout.nests, known, layout.stacks);
            delete layout.stacks;
            Object.keys(groups).forEach(function (key) {
                Layout.nestIds(groups[key]).forEach(function (id) { inGroup[id] = true; });
            });
            // Les groupes d'onglets gardés, par la règle commune : une brique déjà dans une
            // composition n'y entre pas.
            var tabbed = layout.tabs = Layout.cleanTabs(layout.tabs, known, inGroup);
            Object.keys(tabbed).forEach(function (key) {
                tabbed[key].ids.forEach(function (id) { inGroup[id] = true; });
            });
            slots.forEach(function (slot) { build(slot, !inGroup[slot.id]); });
            Object.keys(groups).forEach(function (key) {
                buildShell(groups[key], frames[key].place, gridOf(frames[key].zone));
            });
            Object.keys(tabbed).forEach(function (key) {
                buildTabs(tabbed[key], frames[key].place, gridOf(frames[key].zone));
            });
            slots.forEach(function (slot) { mountBrick(frames[slot.id]); });
        }
        // Les GESTES de la disposition, montrés par la barre de page, vivent au serveur depuis le
        // 2026-10-29 (`surfaces.LAYOUT_HELP`) : l'assistant les dit aussi.

        // ── GLISSER-DÉPOSER vers les bords : commun à tout moteur depuis le 2026-12-15
        // (`WamaLayout.edges` — repères, cible visée, lâcher). Ce moteur fournit ce que vise un
        // glisser dans SES zones : les titres des panneaux, la case sous le pointeur, poser à une
        // case ; et il branche son propre glisser (plus bas).
        /** Les TITRES des panneaux — de la page et épinglés — où le panneau `key` peut se SUPERPOSER
         *  (2026-12-21) : `[{key, tab, head, rect, index}]` — le titre d'une brique seule (`index` 0),
         *  chaque onglet d'un groupe (`index`, sa place). Hors du panneau `key` (de l'onglet `key`,
         *  glissé hors de son groupe), de celui que la grille fait glisser, d'une brique composée
         *  (superposer n'est pas imbriquer) et d'un panneau qui refuse d'en recevoir un autre. */
        function pageTitles(key) {
            var out = [], tabOut = draggingTab === key;
            if (layout.nests[key]) return out;           // une brique composée ne se superpose pas
            containers().forEach(function (other) {
                var el = containerEl(other);
                // Le panneau glissé lui-même — sauf quand on n'en tire qu'un onglet, qui peut s'y replacer.
                if ((other === key && !tabOut) || layout.nests[other] || hiddenPlaces[other] || el.hidden
                    || !shownOf(other) || el.classList.contains('ui-draggable-dragging')
                    || !lets(other, 'superpose')) return;
                if (layout.tabs[other]) {
                    el.querySelectorAll('.wama-brick-tab').forEach(function (tab, index) {
                        if (tab.hidden || tab.dataset.tab === key) return;
                        out.push({ key: other, tab: tab.dataset.tab, head: tab, index: index,
                                   rect: tab.getBoundingClientRect() });
                    });
                } else if (other !== key) {
                    var head = frames[other].head;
                    out.push({ key: other, tab: other, head: head, index: 0, rect: head.getBoundingClientRect() });
                }
            });
            return out;
        }
        /** Les SECTIONS des panneaux de la page où le panneau `key` peut s'IMBRIQUER (marche 4,
         *  2026-12-21) : `[{key, id, title, rect, el, docked}]` — chaque brique d'un panneau seul ou
         *  composé, de la page ou épinglé (`docked`, son bord, depuis le 2026-12-22), au début du
         *  geste, avec son titre et sa section (`el` : l'interface y lit ses briques mères). Hors du
         *  panneau `key`, d'un groupe d'onglets (superposer n'est pas imbriquer), d'un panneau caché,
         *  retiré, ou qui refuse d'en recevoir un autre ; rien si `key` lui-même ne se laisse pas
         *  imbriquer. */
        function pageSections(key) {
            var out = [];
            if (!key || layout.tabs[key] || !lets(key, 'nest')) return out;
            containers().forEach(function (other) {
                var el = containerEl(other);
                if (other === key || layout.tabs[other] || hiddenPlaces[other] || el.hidden
                    || !shownOf(other) || el.classList.contains('ui-draggable-dragging')
                    || !lets(other, 'nest')) return;
                // Un panneau ÉPINGLÉ aussi (2026-12-22) : ses briques offrent la même grammaire,
                // `docked` dit son bord (la bande extérieure de sa ligne pose à côté).
                var docked = pins.docked(other) ? (el.dataset.docked || '') : '';
                membersOf(other).forEach(function (id) {
                    var section = frames[id].section;
                    // (La brique fille qu'on sort de sa composition n'est pas sa propre cible.)
                    if (id === key || section.hidden || isRemoved(id)) return;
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
                var r = g.el.getBoundingClientRect();
                if (found || !r.width || x < r.left || x > r.right || y < r.top || y > f.bottom) return;
                var columns = g.getColumn(), cw = g.cellWidth(), ch = g.getCellHeight(true);
                var w = Math.min(size.w, columns), h = size.h;
                var cx = Math.max(0, Math.min(columns - w, Math.floor((x - r.left) / cw)));
                var cy = Math.max(0, Math.min(g.getRow(), Math.floor((y - r.top) / ch)));
                found = { kind: 'cell', grid: g, x: cx, y: cy, said: 'Poser ici',
                          rect: { left: r.left - f.left + cx * cw, top: r.top - f.top + cy * ch,
                                  width: w * cw, height: h * ch } };
            });
            return found;
        }
        /** Le panneau `key` va à la case visée — l'occupant est écarté —, dans sa zone ou l'autre. */
        function moveTo(key, at) {
            var el = containerEl(key), node = el && el.gridstackNode;
            if (!node || !node.grid) return;         // épinglé, garé ou dans une autre fenêtre
            var was = resetting, w = node.w, h = node.h;
            resetting = true;
            try {
                if (node.grid !== at.grid) {
                    node.grid.removeWidget(el, false, false);
                    delete el.dataset.fromPanel;
                    at.grid.el.appendChild(el);
                    var place = fit({ x: at.x, y: at.y, w: at.grid === grid ? Math.max(w, FROM_PANEL_W) : w, h: h },
                                    at.grid);
                    place.id = key;
                    at.grid.makeWidget(el, sized(key, place));
                }
                at.grid.update(el, { x: at.grid === panel ? 0 : Math.min(at.x, COLUMNS - el.gridstackNode.w), y: at.y });
            } finally { resetting = was; }
            settle();
        }
        /** Les frontières JOINTES de la grille du centre où le panneau `key` (de place `own`) peut
         *  s'insérer, au début du geste : la règle de l'interface (`WamaLayout.seams`, `insertAt`) sur
         *  les places du moment, et leurs pixels — `at`, la frontière, `rect`, la place qu'il aurait.
         *  Grille pleine seulement (une colonne n'a pas de frontière verticale), et une page qui en a
         *  une : sans grille du centre (le volet seul), `onFullGrid` lit la fenêtre (revérifié le
         *  2026-12-20 : la palette du volet du journal levait « reading 'el' » de `grid` nul). */
        function seamTargets(key, own) {
            if (!grid || !onFullGrid()) return [];
            var live = livePlaces(), places = {};
            Object.keys(live).forEach(function (id) { if (live[id].zone === 'grid') places[id] = live[id]; });
            var width = own && own.grid === panel ? FROM_PANEL_W : (own && own.w) || FROM_PANEL_W;
            var r = grid.el.getBoundingClientRect(), cw = grid.cellWidth(), ch = grid.getCellHeight(true);
            var fixed = function (id) { return !lets(id, 'move'); };
            return Layout.seams(places, key).map(function (seam) {
                var plan = Layout.insertAt(places, seam, { w: width }, { fixed: fixed });
                if (!plan) return null;
                var p = plan.place;
                return Object.assign(seam, { plan: plan,
                    at: { left: r.left + seam.x * cw, top: r.top + seam.y * ch, height: seam.h * ch },
                    rect: { left: r.left + p.x * cw, top: r.top + p.y * ch, width: p.w * cw, height: p.h * ch } });
            }).filter(Boolean);
        }
        /** Le panneau `key` s'INSÈRE sur une frontière jointe (`plan`, de `WamaLayout.insertAt`) : ses
         *  deux voisines se retaillent, il prend la place entre elles — venu du volet aussi. */
        function insertAt(key, plan) {
            var el = containerEl(key), node = el && el.gridstackNode;
            if (!node || !node.grid || !plan) return;      // épinglé, garé ou dans une autre fenêtre
            var was = resetting;
            resetting = true;
            try {
                if (node.grid !== grid) {
                    node.grid.removeWidget(el, false, false);
                    delete el.dataset.fromPanel;
                    grid.el.appendChild(el);
                    var at = fit(plan.place, grid);
                    at.id = key;
                    grid.makeWidget(el, sized(key, at));
                }
                grid.batchUpdate();
                Object.keys(plan.moves).forEach(function (id) { grid.update(containerEl(id), plan.moves[id]); });
                grid.update(el, plan.place);
                grid.batchUpdate(false);
            } finally { resetting = was; }
            settle();
        }
        /** Ce que la page PORTE, pour la palette : chaque brique, son titre, si elle en a été retirée,
         *  si le compte l'a ajoutée, si son contenu s'est retiré de lui-même (l'aperçu sans card). */
        function bricksOnPage() {
            return slots.filter(function (s) { return frames[s.id]; }).map(function (s) {
                var place = hiddenPlaces[groupOf(s.id) || s.id] || frames[s.id].place;
                return Object.assign({ id: s.id, brick: s.brick || s.kind || '', title: titleOf(s.id),
                         removed: isRemoved(s.id), added: !!s.added, empty: frames[s.id].section.hidden,
                         // Réduite à sa barre de titre (`syncBands`).
                         reduced: frames[s.id].section.classList.contains('is-reduced'),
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
            onGesture(g, 'dragstop', function () { setTimeout(pins.endDrop, 0); });
            if (global.WamaGestures) {
                global.WamaGestures.track(g.el, {
                    touchAction: false, threshold: 0,
                    start: function (ev) {
                        return !layout.frozen && ev.target.closest('.wama-brick-head') ? {} : false;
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
                var zone = g === panel ? 'panel' : 'grid';
                g.getGridItems().forEach(function (el) {
                    var n = el.gridstackNode;
                    if (!n || !n.id) return;
                    out[n.id] = { x: n.x, y: n.y, w: n.w, h: n.h, zone: zone };
                    if (sizedByHand[n.id]) out[n.id].sized = true;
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
                    out[key] = { x: p.x, y: p.y, w: p.w, h: p.h, zone: p.grid === panel ? 'panel' : 'grid' };
                });
            });
            return out;
        }

        // La disposition part au serveur une fois le geste posé (un glisser émet plusieurs
        // `change`) ; refusée ou injoignable, elle reste dans ce navigateur, en secours.
        var persistTimer = null, persisting = Promise.resolve();
        function sendLayout() {
            persistTimer = null;
            if (!opts.url) { keepHere(layout.slots); return Promise.resolve(); }
            return App.csrfFetch(opts.url, App.csrfToken(), {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                // L'unité des places (2026-12-20, 2026-12-21) : sans elle, le serveur les lit en
                // douzièmes et en rangées de 46 px.
                body: JSON.stringify({ slots: layout.slots, columns: COLUMNS, row_height: CELL_HEIGHT,
                                       frozen: !!layout.frozen,
                                       docked: layout.docked || {},
                                       nests: layout.nests || {},
                                       tabs: layout.tabs || {},
                                       removed: layout.removed || [],
                                       added: addedNow() }),
            }).then(App.jsonOrExplain).then(function (res) {
                if (res && res.error) throw new Error(res.error);
                writeLayout(opts.key, null);
            }).catch(function () { keepHere(layout.slots); });
        }
        /** Garder la disposition dans CE navigateur, en secours : ses places et leur unité. */
        function keepHere(places) {
            writeLayout(opts.key, places ? { columns: COLUMNS, row_height: CELL_HEIGHT, slots: places } : null);
        }
        function persistLayout() {
            clearTimeout(persistTimer);
            persistTimer = setTimeout(function () { persisting = sendLayout(); }, 300);
        }
        /** Le dernier geste ENREGISTRÉ : l'envoi en attente part tout de suite, la promesse se
         *  tient quand le serveur l'a reçu — pour un geste qui lit la disposition gardée
         *  (« Proposer », « Par défaut » vers un agencement validé, 2026-12-06). */
        function savedLayout() {
            if (persistTimer) { clearTimeout(persistTimer); persisting = sendLayout(); }
            return persisting;
        }
        if (migrated) persistLayout();

        /** Sur une colonne (téléphone), la grille n'est qu'un empilement : rien ne se garde. Sans
         *  grille (le volet seul), c'est la largeur de la fenêtre qui le dit. */
        function onFullGrid() {
            return grid ? grid.getColumn() === COLUMNS : global.innerWidth >= NARROW;
        }

        // Le montage des briques ajoute leurs éléments aux zones (`added`) : ce n'est pas un geste.
        var resetting = false, building = false;
        function resetLayout() {
            if (layout.frozen || !onFullGrid()) return;
            layout.slots = null;                 // la disposition DÉCLARÉE, qui suit la page
            // Chaque brique retirée revient ; celles que le compte avait AJOUTÉES s'en vont.
            layout.removed = slots.filter(function (s) { return s.added; }).map(function (s) { return s.id; });
            syncRemoved();
            sizedByHand = {};                    // chaque brique du volet suit de nouveau son contenu
            windows.closeAll();                          // chacun revient dans la page
            resetting = true;
            restoreHidden();                     // un panneau retiré se range aussi, puis se retire
            pins.releaseAll();                         // chacun reprend place dans la grille, pour s'y ranger
            stacking.dissolveAll();              // une composition est un geste de disposition : défaite
            tabbing.dissolveAll();               // un groupe d'onglets aussi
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
            resetting = false;
            syncLayoutTools();
            syncShown();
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
            zones.forEach(function (g) { g.setStatic(layout.frozen); });
            showFrozen(layout.frozen);
            refitAll();                          // figée, un titre sans outils se masque
            pins.apply();                        // rendue modifiable, un panneau épinglé reste immobile
            queueBands();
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
            onGesture(g, 'resizestop', function (e, el) {
                var rec = byGesture(el);
                if (!rec) return;
                rec.resizing = false;
                if (resetting || building || el.gridstackNode.h === rec.startH) return;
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
        if (grid) {
            var jointStart = null, followed = {};
            var placeOfNode = function (n) { return { x: n.x, y: n.y, w: n.w, h: n.h }; };
            var nodeOf = function (id) { return grid.engine.nodes.filter(function (o) { return o.id === id; })[0]; };
            onGesture(grid, 'resizestart', function () {
                jointStart = {};
                followed = {};
                grid.engine.nodes.forEach(function (n) { if (n.id) jointStart[n.id] = placeOfNode(n); });
            });
            onGesture(grid, 'resize', function (e, el) {
                var n = el && el.gridstackNode;
                if (!jointStart || !n || !jointStart[n.id]) return;
                var detached = Layout.detaching(e);   // la touche tenue, suivie par l'interface
                var out = detached ? { place: placeOfNode(n), moves: {} }
                    : Layout.joints(jointStart, n.id, jointStart[n.id], placeOfNode(n), {
                        edges: ['e', 'w'], fixed: function (id) { return !lets(id, 'move'); } });
                // Une voisine qui suivait et ne suit plus (frontière décollée) reprend sa place.
                Object.keys(followed).forEach(function (id) {
                    if (!out.moves[id]) out.moves[id] = { x: jointStart[id].x, w: jointStart[id].w };
                });
                var others = Object.keys(out.moves);
                if (!others.length && out.place.x === n.x && out.place.w === n.w) return;
                grid.batchUpdate();
                followed = {};
                others.forEach(function (id) {
                    var other = nodeOf(id);
                    if (!other) return;
                    grid.update(other.el, out.moves[id]);
                    if (out.moves[id].x !== jointStart[id].x || out.moves[id].w !== jointStart[id].w) followed[id] = true;
                });
                if (out.place.x !== n.x || out.place.w !== n.w) grid.update(el, { x: out.place.x, w: out.place.w });
                grid.batchUpdate(false);
            });
            onGesture(grid, 'resizestop', function () { jointStart = null; followed = {}; });
        }
        // Une brique venue du volet arrive dans la grille avec la largeur de la colonne (1) : on lui
        // donne celle de la colonne de droite d'une surface (un tiers), qu'on retaille ensuite.
        var FROM_PANEL_W = Math.round(COLUMNS / 3);
        if (panel && grid) {
            panel.on('removed', function (e, items) {
                (items || []).forEach(function (n) { if (n.el) n.el.dataset.fromPanel = '1'; });
            });
            grid.on('added', function (e, items) {
                if (building || resetting) return;
                (items || []).forEach(function (n) {
                    if (!n.el || !n.el.dataset.fromPanel) return;
                    delete n.el.dataset.fromPanel;
                    if (n.w < FROM_PANEL_W) grid.update(n.el, { w: FROM_PANEL_W });
                });
            });
        }
        global.addEventListener('resize', function () { emit('resize'); });

        // ── Les GESTES par l'interface d'agencement (2026-12-15, `WamaLayout.GESTURES`) : ceux
        // que font le glisser, les poignées et les menus des titres, appelables par leur NOM —
        // une garde ou l'assistant les joue sans toucher gridstack. Ce sont les mêmes fonctions
        // que l'interface appelle : un geste nommé n'a pas de chemin à lui. Chacun rend vrai s'il
        // a eu lieu ; disposition figée, ou sur une colonne (téléphone), rien.
        /** Le panneau qui porte la brique `id` : elle-même, ou la tête de sa brique imbriquée. */
        function keyOf(id) { return frames[id] ? (groupOf(id) || id) : null; }
        function zoneGrid(zone) { return zone === 'panel' ? panel : grid; }
        function canArrange(key) { return !!key && !layout.frozen && onFullGrid() && !windows.has(key); }
        /** Placer la brique `id` (son panneau) en `where` = `{zone: 'centre'|'panel', x, y, w?, h?}`
         *  — le glisser et la poignée de taille. */
        function moveGesture(id, where) {
            var key = keyOf(id), g = zoneGrid(where && where.zone);
            if (!canArrange(key) || !g || pins.docked(key) || hiddenPlaces[key]) return false;
            var node = containerEl(key).gridstackNode;
            if (!node || !node.grid) return false;
            var size = {};
            if (where.w && g !== panel) size.w = Math.min(where.w, COLUMNS);
            if (where.h) size.h = Math.min(where.h, MAX_ROWS);
            var resize = function () {
                if (!size.w && !size.h) return;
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
        /** Imbriquer : le panneau de `id` entre DANS la brique `into` — du côté `side` (`top`,
         *  `bottom`, `left`, `right`) quand on le donne, sous elle sinon (le lâcher au centre : « la
         *  brique à l'intérieur de celle sur laquelle on dépose », Fabien, 2026-12-21). */
        function nestGesture(id, into, side) {
            var key = keyOf(id), own = keyOf(into);
            if (!canArrange(key) || !canArrange(own) || key === own) return false;
            if (layout.tabs[key] || layout.tabs[own]) return false;   // superposer n'est pas imbriquer
            if (side && ['top', 'bottom', 'left', 'right'].indexOf(side) < 0) return false;
            stacking.nest(own, key, into, side || 'bottom');
            return true;
        }
        /** Sortir `id` de son panneau composé — une brique composée (elle reprend sa part) ou un groupe
         *  d'onglets (sa place à lui) —, juste sous le panneau. */
        function unnestGesture(id) {
            if (!canArrange(keyOf(id)) || !groupOf(id)) return false;
            if (Layout.tabGroupOf(layout.tabs, id)) return tabbing.leave(id);
            stacking.detach(id);
            return true;
        }
        /** SUPERPOSER le panneau de `id` en onglet(s) de celui de `into`, à la place `index` (à la fin
         *  sans elle) — le lâcher sur un titre ; la brique passe au premier plan. */
        function superposeGesture(into, id, index) {
            var key = keyOf(id), own = keyOf(into);
            if (!canArrange(key) || !canArrange(own) || !tabbing.can(own, key)) return false;
            return tabbing.superpose(own, key, index);
        }
        /** L'onglet `id` au premier plan de son groupe — figée aussi : c'est une lecture. */
        function showTabGesture(id) { return !!frames[id] && tabbing.show(id); }
        /** Épingler le panneau de `id` au bord `edge` — à côté du panneau de `beside` quand on le
         *  donne ; `edge` vide : il revient dans la page. Une préférence de LECTURE : vaut aussi
         *  disposition figée (le menu de l'épingle le permet), pas sur une colonne. */
        function pinGesture(id, edge, beside) {
            var key = keyOf(id);
            if (!key || windows.has(key) || (frames[key] && frames[key].def.dockable === false)) return false;
            // Figée : seulement une brique qui le déclare (le transport) ou un panneau déjà épinglé.
            if (layout.frozen && !Docks.edgeOf(layout.docked, key) && !(frames[key] && frames[key].def.dockable)) return false;
            if (edge && !pins.allowed(edge)) return false;
            pins.pin(edge ? Docks.put(layout.docked, key, edge, beside ? keyOf(beside) : undefined)
                        : Docks.without(layout.docked, key));
            return true;
        }
        /** Retirer la brique `id` de la page (la croix de son titre). */
        function removeGesture(id) {
            if (layout.frozen || !frames[id] || isRemoved(id)) return false;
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
            var leafOf = function (key) {
                if (layout.nests[key]) return { nest: layout.nests[key] };
                return layout.tabs[key] ? { tabs: membersOf(key), active: layout.tabs[key].active } : { brick: key };
            };
            var inZone = { grid: [], panel: [] };
            // Les panneaux CACHÉS d'abord : à rangée égale, ceux que la grille a remontés sur leur
            // place viennent après eux — c'est là qu'ils reviennent quand leur contenu revient.
            Object.keys(hiddenPlaces).forEach(function (key) {
                var p = hiddenPlaces[key];
                inZone[p.grid === panel ? 'panel' : 'grid'].push({ id: key, x: p.x, y: p.y, w: p.w, h: p.h });
            });
            zones.forEach(function (g) {
                g.getGridItems().forEach(function (el) {
                    var n = el.gridstackNode;
                    if (n && n.id) inZone[g === panel ? 'panel' : 'grid'].push({ id: n.id, x: n.x, y: n.y, w: n.w, h: n.h });
                });
            });
            return {
                engine: 'grid', frozen: !!layout.frozen,
                zones: { centre: Layout.prune(Layout.fromPlaces(inZone.grid, leafOf), keep),
                         panel: Layout.prune(Layout.fromColumn(inZone.panel, leafOf), keep) },
                edges: Layout.edgeNodes(layout.docked, leafOf, keep),
                away: windows.keys(),
            };
        }

        var api = {
            /** La disposition dans le vocabulaire de WAMA (`describe`, ci-dessus). */
            describe: describe,
            /** Ce que la disposition GARDE, au format commun (`WamaLayout.fromStored`), avec les
             *  emplacements d'où elle part et les zones que la page porte : de quoi vérifier que
             *  la lecture commune du format rend ce que ce moteur montre. */
            kept: function () {
                return {
                    layout: { slots: layout.slots, frozen: !!layout.frozen, docked: layout.docked || {},
                              nests: layout.nests || {}, tabs: layout.tabs || {}, removed: layout.removed || [] },
                    slots: slots.map(function (s) {
                        return { id: s.id, x: s.x, y: s.y, w: s.w, h: s.h, zone: s.zone };
                    }),
                    has: { centre: !!grid, panel: !!panel },
                };
            },
            /** Pose les cadres, monte les briques (`opts.mount`), reforme compositions et épinglages. */
            build: function () {
                building = true;
                try { buildAll(); }
                finally { building = false; }
                syncLayoutTools();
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
            /** Le panneau `key` dans une autre fenêtre (geste de l'utilisateur), puis de retour. */
            openWindow: windows.open,
            closeWindow: windows.close,
            /** La palette : ce que la page porte, remettre, ajouter, glisser. */
            bricks: bricksOnPage, putBack: putBack, add: add, dragIn: pins.dragIn,
            /** Les gestes par leur nom (ci-dessus) : placer, imbriquer, désimbriquer, épingler,
             *  retirer. */
            places: livePlaces,
            move: moveGesture, nest: nestGesture, unnest: unnestGesture, pin: pinGesture,
            remove: removeGesture, superpose: superposeGesture, showTab: showTabGesture,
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
