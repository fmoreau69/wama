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
 *   • GARDER à l'écran (2026-10-26) : des briques EMPILÉES en un seul panneau (`stacks`, la tête
 *     d'abord — affichage seul, chaque brique garde son code et son état) et un panneau ÉPINGLÉ à
 *     un bord de la fenêtre (`docked` : haut, bas, gauche, droite), le centre défilant entre les
 *     bords ; tous deux gardés avec la disposition du compte. Depuis le 2026-10-27, un seul CADRE
 *     fixe borné par l'en-tête, le pied et les volets, des LIGNES de panneaux côte à côte à
 *     chaque bord (`docked` : `{bord: [[panneau, …]]}`, `WamaBrickLayout.docks`), et le
 *     GLISSER-DÉPOSER vers les bords ;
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
 *         layout,                  // la disposition gardée : {slots, frozen, stored, stacks, docked,
 *                                  //   removed, added}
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

    var CELL_HEIGHT = 46;
    /** px de fenêtre sous lesquels les panneaux s'empilent sur une colonne (rien ne se garde). */
    var NARROW = 768;
    /** La part de la hauteur de la fenêtre qu'une brique du VOLET prend au plus en suivant son
     *  contenu ; au-delà, son corps défile (2026-11-18). */
    var PANEL_FIT_SHARE = 0.5;

    function readLayout(key) {
        try { return JSON.parse(localStorage.getItem(key) || 'null'); } catch (e) { return null; }
    }
    function writeLayout(key, value) {
        try {
            if (value) localStorage.setItem(key, JSON.stringify(value));
            else localStorage.removeItem(key);
        } catch (e) { /* stockage indisponible : la disposition déclarée reste */ }
    }

    /** Les poids d'une pile (`[{id, h}]`) ramenés à `rows` rangées : chaque brique garde sa part
     *  de la hauteur du panneau (au moins une rangée) — ce qu'elle retrouve détachée, ce qu'elle
     *  apporte à une autre pile. Pure (testée en V8). */
    function scaleWeights(list, rows) {
        var total = list.reduce(function (s, e) { return s + (e.h > 0 ? e.h : 1); }, 0) || 1;
        return list.map(function (e) {
            return { id: e.id, h: Math.max(1, Math.round((e.h > 0 ? e.h : 1) * rows / total)) };
        });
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

    function create(opts) {
        var App = global.WamaApp || {};
        var root = opts.root || null;
        var slots = opts.slots || [];
        var emit = opts.emit || function () {};

        // ── Grille ────────────────────────────────────────────────────────────────────────
        var COLUMNS = opts.columns || 12;
        // Le plafond de lignes et les bords d'épinglage sont ceux que le serveur applique
        // (`surfaces.MAX_LAYOUT_ROWS`, `DOCK_EDGES`), passés par la page — jamais recopiés ici.
        var MAX_ROWS = opts.maxRows || Infinity;
        var layout = opts.layout || { slots: null, frozen: true, stored: false };
        // La COLONNE du volet (2026-10-21, décision de Fabien) : une seconde zone, d'une colonne —
        // on y réordonne, on y règle la hauteur, une brique passe d'une zone à l'autre en la
        // glissant. Absente (page sans volet), tout reste dans la grille. Sans grille (le volet
        // d'une page d'app, 2026-10-28), tout est dans la colonne.
        var panelRoot = opts.panelRoot || null;
        var page = opts.page || root || panelRoot;
        var grid = root ? global.GridStack.init({
            column: COLUMNS, cellHeight: CELL_HEIGHT, margin: 6, float: false,
            handle: '.wama-brick-head', resizable: { handles: 'e, se, s, sw, w' },
            staticGrid: !!layout.frozen, acceptWidgets: !!panelRoot,
            // Téléphone : une colonne, les panneaux dans l'ordre de la grille (option de gridstack).
            columnOpts: { breakpointForWindow: true, breakpoints: [{ w: NARROW, c: 1 }], layout: 'list' },
        }, root) : null;
        var panel = panelRoot ? global.GridStack.init({
            column: 1, cellHeight: CELL_HEIGHT, margin: 6, float: false, minRow: 2,
            handle: '.wama-brick-head', resizable: { handles: 's' },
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
        var migrated = !layout.stored && readLayout(opts.key);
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
        // remplit le sien ; EMPILÉE, elle passe dans le panneau du groupe — le même élément, la
        // brique n'est jamais remontée. Deux temps : `build` pose les cadres (et reforme les piles
        // gardées), `mountBrick` monte les briques une fois tout attaché à la page.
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
        // (`gs-resize-handles`). Seule dans son panneau : une pile partage sa hauteur.
        //
        // 2026-11-18 (Fabien : « seules les briques UI succinctes doivent s'auto-ajuster dans le
        // volet droit. Si une brique contient énormément de texte ou d'infos, la brique doit se
        // mettre en mode slide ») — la source ABC posée au volet s'étalait sur toute sa hauteur.
        // Dans le volet, une brique suit son contenu JUSQU'À une borne (`PANEL_FIT_SHARE` de la
        // hauteur de la fenêtre) ; au-delà, elle garde cette hauteur et son corps défile. Une
        // hauteur réglée À LA MAIN y tient (`sizedByHand`, gardée par compte avec la disposition) :
        // le recalage la défaisait au fil du geste — la brique clignotait — et la redéroulait au
        // passage suivant en disposition modifiable. Pendant le geste, rien ne la recale.
        function followsContent(rec) {
            var node = rec.el.gridstackNode;
            if (sizedByHand[rec.slot.id] || rec.resizing) return false;
            return !!rec.slot.fit || !!(panel && node && node.grid === panel);
        }
        function sized(key, at) {
            var rec = frames[key];
            if (rec && rec.slot.fit && !shells[key]) rec.el.setAttribute('gs-resize-handles', 'e,w');
            return at;
        }
        /** La hauteur que demande le contenu du corps : le bas de son enfant le plus bas, marges
         *  comprises. ⚠ Pas `resizeToContent` de gridstack, qui ne mesure que le PREMIER enfant :
         *  une brique de surface monte les siens directement dans son corps, et certaines font
         *  défiler ce corps (la partition, les segments) — une enveloppe le leur aurait retiré. */
        function contentHeight(body) {
            var bottom = 0;
            Array.prototype.forEach.call(body.children, function (child) {
                if (!child.offsetParent && global.getComputedStyle(child).position !== 'fixed') return;
                var margin = parseFloat(global.getComputedStyle(child).marginBottom) || 0;
                bottom = Math.max(bottom, child.offsetTop + child.offsetHeight + margin);
            });
            return bottom + (parseFloat(global.getComputedStyle(body).paddingBottom) || 0);
        }
        /** Recalée sur son contenu — après un changement de contenu, de zone, ou de son titre
         *  (figé, il se masque). Le calcul de gridstack : rangées = (contenu + habillage) / rangée. */
        function refit(rec) {
            var node = rec && rec.el.gridstackNode;
            if (!node || !node.grid || rec.section.hidden || !followsContent(rec)) return;
            var cell = node.grid.getCellHeight(true);
            if (!cell || !rec.el.clientHeight) return;
            var chrome = rec.el.clientHeight - rec.body.clientHeight;
            var rows = Math.max(1, Math.ceil((contentHeight(rec.body) + chrome) / cell));
            if (node.grid === panel) rows = Math.min(rows, panelFitRows(cell));
            if (rows === node.h) return;
            // Ce n'est pas un geste : la hauteur suit le contenu, rien ne se garde pour autant.
            var was = resetting;
            resetting = true;
            try { node.grid.update(rec.el, { h: rows }); } finally { resetting = was; }
        }
        /** Le plus de rangées qu'une brique du volet prend en suivant son contenu (au moins 2). */
        function panelFitRows(cell) {
            return Math.max(2, Math.floor((global.innerHeight || 800) * PANEL_FIT_SHARE / cell));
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

        // ── EMPILER des briques en UN panneau (2026-10-26, Fabien : « empiler/imbriquer des
        // briques pour les compacter en une seule, uniquement en affichage » — le transport, la
        // ligne de temps et l'écriture à la lecture, qu'on fixe ensemble). Chaque brique garde son
        // code et son état ; seul son CADRE change. Gardé par compte (`stacks` : `{tête: [{id, h}]}`,
        // `surfaces.clean_layout`) ; la tête donne au panneau sa place et son épinglage. Un geste de
        // DISPOSITION : il se fait disposition modifiable, comme déplacer ou redimensionner.
        layout.stacks = layout.stacks || {};
        layout.docked = layout.docked || {};
        // RETIRER une brique de la page (2026-12-01, `WAMA_VOLETS §3-ter` marche ①) : un geste de
        // DISPOSITION, gardé avec elle (`removed`, `surfaces._clean_removed`). La brique reste
        // montée, garée hors des zones comme un panneau dont le contenu s'est retiré (`syncShown`) :
        // la page la retrouve, rien ne se démonte ; « Par défaut » la ramène.
        layout.removed = layout.removed || [];
        var shells = {};                    // tête → l'élément du panneau d'une pile

        function groupOf(id) {
            for (var key in layout.stacks) {
                if (layout.stacks[key].some(function (e) { return e.id === id; })) return key;
            }
            return null;
        }
        /** Les panneaux de la page : une brique seule, ou la tête d'une pile — hors de ceux qui sont
         *  partis dans une autre fenêtre (`windows`), que la page ne range plus. */
        function containers() {
            return slots.map(function (s) { return s.id; }).filter(function (id) {
                if (!frames[id] || windows[id]) return false;
                var key = groupOf(id);
                return !key || key === id;
            });
        }
        function containerEl(key) { return shells[key] || frames[key].el; }
        // Un panneau ÉPINGLÉ quitte la grille — la page se referme derrière lui — et y retrouve SA
        // place quand on le désépingle : elle est gardée ici, et dans la disposition du compte.
        var dockPlaces = {};                // panneau → {x, y, w, h, grid}
        // Un panneau dont le contenu s'est RETIRÉ (`setShown`) sort de sa zone, comme épinglé, et y
        // revient à SA place : la grille se referme derrière lui, rien ne se garde.
        var hiddenPlaces = {};              // panneau → {x, y, w, h, grid}
        var windows = {};                   // panneau → {win, place} (`openWindow`)
        /** La place d'un panneau dans sa zone, qu'il y soit ou qu'il en soit sorti, épinglé, retiré
         *  ou parti dans une autre fenêtre. */
        function placeOf(key) {
            if (dockPlaces[key]) return dockPlaces[key];
            if (hiddenPlaces[key]) return hiddenPlaces[key];
            if (windows[key] && windows[key].place) return windows[key].place;
            var node = containerEl(key).gridstackNode;
            return node ? { x: node.x, y: node.y, w: node.w, h: node.h, grid: node.grid } : null;
        }
        function titleOf(id) { return frames[id].head.querySelector('.wama-brick-title').textContent; }
        function labelOf(key) {
            return (layout.stacks[key] || [{ id: key }]).map(function (e) { return titleOf(e.id); })
                .join(' + ');
        }
        /** La place d'une zone : la colonne du volet n'a qu'une colonne. */
        function fit(at, g) {
            return g === panel ? { x: 0, y: at.y, w: 1, h: at.h }
                               : { x: at.x, y: at.y, w: Math.min(at.w, COLUMNS), h: at.h };
        }
        function putSolo(id, at, g) {
            var rec = frames[id];
            rec.section.style.flexGrow = '';
            rec.el.querySelector('.grid-stack-item-content').appendChild(rec.section);
            rec.el.dataset.panel = id;
            g.el.appendChild(rec.el);
            var place = fit(at, g);
            place.id = id;
            g.makeWidget(rec.el, sized(id, place));
        }
        function buildShell(list, at, g) {
            var el = document.createElement('div');
            el.className = 'grid-stack-item wama-brick-stack-shell';
            el.dataset.panel = list[0].id;
            var content = document.createElement('div');
            content.className = 'grid-stack-item-content';
            list.forEach(function (entry) {
                var section = frames[entry.id].section;
                section.style.flexGrow = String(entry.h);     // son poids dans la hauteur du panneau
                content.appendChild(section);
            });
            el.appendChild(content);
            g.el.appendChild(el);
            var place = fit(at, g);
            place.id = list[0].id;
            g.makeWidget(el, place);
            shells[list[0].id] = el;
            return el;
        }
        /** Retire un panneau de sa zone (sans détruire ses briques) : rend sa place et sa zone. */
        function take(key) {
            var el = containerEl(key), node = el.gridstackNode, place = placeOf(key);
            var g = (place && place.grid) || zones[0];
            var at = place ? { x: place.x, y: place.y, w: place.w, h: place.h } : { x: 0, y: 0, w: 4, h: 4 };
            if (node && node.grid) node.grid.removeWidget(el, false, false);
            if (el.parentNode) el.parentNode.removeChild(el);
            clearDock(el);
            el.hidden = false;
            delete shells[key];
            delete dockPlaces[key];
            delete hiddenPlaces[key];
            return { at: at, grid: g };
        }
        /** Ses briques et leur poids, ramenés à sa hauteur actuelle (un panneau a pu être retaillé). */
        function entriesOf(key) {
            var place = placeOf(key), rows = place ? place.h : 1;
            var list = layout.stacks[key];
            if (!list) return [{ id: key, h: rows }];
            return scaleWeights(list, rows);
        }

        function restack(fn) {
            if (layout.frozen) return;
            resetting = true;
            try { fn(); } finally { resetting = false; }
            if (onFullGrid()) layout.slots = layoutNow();
            syncLayoutTools();
            syncShown();
            applyDocks();
            persistLayout();
        }
        /** Le panneau `other` (brique ou pile) rejoint celui de `own`, sous ses briques — à la place
         *  `at` de `own` quand on la donne (celle qu'il avait quand un glisser l'a visé, avant que
         *  la grille ne l'écarte), sinon à sa place du moment. */
        function join(own, other, at) {
            restack(function () {
                var a = entriesOf(own), b = entriesOf(other);
                var ta = take(own), tb = take(other);
                delete layout.stacks[own]; delete layout.stacks[other];
                layout.docked = Docks.without(layout.docked, other);
                var list = a.concat(b);
                layout.stacks[list[0].id] = list;
                var where = at && at.grid === ta.grid ? at : ta.at;
                buildShell(list, { x: where.x, y: where.y, w: ta.at.w,
                                   h: Math.min(ta.at.h + tb.at.h, MAX_ROWS) }, ta.grid);
            });
        }
        /** Monte ou descend une brique dans sa pile ; la tête peut changer, son épinglage la suit. */
        function moveInStack(id, delta) {
            restack(function () {
                var key = groupOf(id), list = entriesOf(key);
                var i = list.findIndex(function (e) { return e.id === id; }), j = i + delta;
                if (j < 0 || j >= list.length) return;
                var moved = list[i]; list[i] = list[j]; list[j] = moved;
                var t = take(key);
                delete layout.stacks[key];
                layout.stacks[list[0].id] = list;
                layout.docked = Docks.renamed(layout.docked, key, list[0].id);
                buildShell(list, t.at, t.grid);
            });
        }
        /** Sort une brique de sa pile : elle reprend sa hauteur, juste sous le panneau. */
        function detach(id) {
            restack(function () {
                var key = groupOf(id), list = entriesOf(key);
                var gone = list.filter(function (e) { return e.id === id; })[0];
                var rest = list.filter(function (e) { return e.id !== id; });
                var t = take(key);
                delete layout.stacks[key];
                layout.docked = Docks.renamed(layout.docked, key, rest[0].id);
                var restH = Math.max(1, t.at.h - gone.h);
                var at = { x: t.at.x, y: t.at.y, w: t.at.w, h: restH };
                if (rest.length > 1) {
                    layout.stacks[rest[0].id] = rest;
                    buildShell(rest, at, t.grid);
                } else {
                    putSolo(rest[0].id, at, t.grid);
                }
                putSolo(id, { x: t.at.x, y: t.at.y + restH, w: t.at.w, h: gone.h }, t.grid);
            });
        }
        /** Défait toutes les piles, chaque brique à sa hauteur (« Disposition par défaut »). */
        function dissolveAll() {
            Object.keys(layout.stacks).forEach(function (key) {
                var list = entriesOf(key), t = take(key), y = t.at.y;
                list.forEach(function (e) {
                    putSolo(e.id, { x: t.at.x, y: y, w: t.at.w, h: e.h }, t.grid);
                    y += e.h;
                });
            });
            layout.stacks = {};
        }

        // ── GARDER un panneau à l'écran : ÉPINGLÉ à un bord de la fenêtre (2026-10-26, demande de
        // Fabien : « locker le transport […] pour qu'il ne défile pas avec la page », puis le jour
        // même : à gauche et à droite aussi, une colonne fixe pendant que le centre défile). Une
        // bande en haut ou en bas, une colonne à gauche ou à droite ; plusieurs panneaux sur un
        // même bord se rangent l'un après l'autre. Jamais « sur place » au milieu de la page : on
        // choisit un BORD. Gardé avec la disposition (`docked`) : une préférence de LECTURE, valable
        // aussi en lecture seule et disposition figée — pour une brique qui le DÉCLARE (`dockable`,
        // le transport) ou un panneau déjà épinglé ; disposition modifiable, pour tout panneau.
        var DOCK_CHOICES = [
            ['top', 'fa-arrow-up', 'En haut de la fenêtre'],
            ['bottom', 'fa-arrow-down', 'En bas de la fenêtre'],
            ['left', 'fa-arrow-left', 'À gauche — une colonne fixe'],
            ['right', 'fa-arrow-right', 'À droite — une colonne fixe'],
            ['', 'fa-arrows-up-down', 'Dans la page — défile avec elle'],
        ].filter(function (c) {
            return !c[0] || !opts.dockEdges || opts.dockEdges.indexOf(c[0]) >= 0;
        });
        var DOCK_SAID = { top: 'Épinglé en haut de la fenêtre', bottom: 'Épinglé en bas de la fenêtre',
                          left: 'Épinglé à gauche', right: 'Épinglé à droite' };
        var SIDES = ['left', 'right'];

        // Le CADRE des bords (2026-10-27, Fabien : « une garde permanente pour ne jamais avoir
        // d'élément masqué par le header ou le pied de page », et de même pour les volets). UN
        // seul élément fixe, borné par l'en-tête, le pied et les deux volets — les marges que lit
        // la frontière des volets (`wama-panel-toggle.css`) ; un panneau épinglé est DÉPLACÉ dans
        // la région de son bord, comme il passe de la grille à la colonne du volet. Rien ne se
        // place panneau par panneau : rien ne peut passer sous l'en-tête, le pied ou un volet.
        var dockFrame = document.createElement('div');
        dockFrame.className = 'wama-dock-frame';
        var regions = {};
        ['top', 'left', 'right', 'bottom'].forEach(function (edge) {
            var region = document.createElement('div');
            region.className = 'wama-dock-region';
            region.dataset.edge = edge;
            dockFrame.appendChild(region);
            regions[edge] = region;
        });
        (opts.frameHost || (page === root ? root.parentNode : page)).appendChild(dockFrame);
        // La page s'écarte de ce que chaque bord occupe — relu quand une région change de taille
        // (une bande plafonnée à la hauteur de la fenêtre, une colonne bornée par sa largeur).
        if (global.ResizeObserver) {
            var watcher = new global.ResizeObserver(function () { dockMargins(); });
            Object.keys(regions).forEach(function (edge) { watcher.observe(regions[edge]); });
        }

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
        function openMenu(btn, entries, title) {
            var r = btn.getBoundingClientRect();
            if (global.WamaCardMenu) global.WamaCardMenu.ouvrir(r.left, r.bottom + 4, entries, title);
        }

        function layoutTools(rec) {
            var box = document.createElement('span');
            box.className = 'wama-brick-stack-tools';
            rec.head.appendChild(box);
            rec.stackTools = box;
            if (rec.def.dockable === false) return;
            rec.dockBtn = toolButton('fa-thumbtack', '', function (b) { openDockMenu(rec.slot.id, b); });
            rec.dockBtn.classList.add('wama-brick-dock');
            rec.head.appendChild(rec.dockBtn);
        }

        function redock(docked) {
            layout.docked = docked;
            applyDocks();
            syncLayoutTools();
            persistLayout();
        }
        function openDockMenu(key, btn) {
            var current = Docks.edgeOf(layout.docked, key);
            var narrow = !onFullGrid();
            var entries = DOCK_CHOICES.map(function (c) {
                return {
                    icone: 'fas ' + (c[0] === current ? 'fa-check' : c[1]), libelle: c[2],
                    desactive: c[0] === current || (narrow && SIDES.indexOf(c[0]) >= 0),
                    agir: function () {
                        redock(c[0] ? Docks.put(layout.docked, key, c[0])
                                    : Docks.without(layout.docked, key));
                    },
                };
            });
            // Dans une AUTRE FENÊTRE (2026-10-28) — un second écran ; pas sur un téléphone.
            entries.push({
                icone: 'fas fa-up-right-from-square', libelle: 'Dans une autre fenêtre',
                desactive: narrow, agir: function () { openWindow(key); },
            });
            // À CÔTÉ d'un panneau déjà épinglé (2026-10-27) : dans sa ligne — une bande en haut ou
            // en bas, sa colonne à gauche ou à droite.
            containers().forEach(function (other) {
                var edge = Docks.edgeOf(layout.docked, other);
                if (other === key || !edge || !shownOf(other) || (narrow && SIDES.indexOf(edge) >= 0)) return;
                entries.push({
                    icone: 'fas fa-table-columns',
                    libelle: (SIDES.indexOf(edge) >= 0 ? 'Dans la colonne de « ' : 'À côté de « ')
                        + labelOf(other) + ' »',
                    desactive: Docks.together(layout.docked, key, other),
                    agir: function () { redock(Docks.put(layout.docked, key, edge, other)); },
                });
            });
            openMenu(btn, entries, 'Garder ce panneau à l’écran');
        }

        function openStackMenu(key, btn) {
            var others = containers().filter(function (k) { return k !== key && shownOf(k); });
            openMenu(btn, others.length ? others.map(function (k) {
                return { icone: 'fas fa-layer-group', libelle: labelOf(k),
                         agir: function () { join(key, k); } };
            }) : [{ vide: true, libelle: 'Aucun autre panneau sur la page' }],
            'Empiler dans ce panneau');
        }

        // ── Un panneau dont le contenu se RETIRE (2026-10-28, le volet des pages d'apps : l'aperçu
        // est masqué tant que rien n'est sélectionné, les infos aussi) ne laisse pas de trou : il
        // sort de sa zone — la grille se referme — et y revient à SA place. Épinglé, il se cache
        // dans sa ligne. Une pile reste tant qu'une de ses briques a quelque chose à montrer. Ce
        // n'est pas un geste de l'utilisateur : rien ne se garde.
        /** Le panneau `key` (brique seule ou pile) a-t-il quelque chose à montrer ? */
        function shownOf(key) {
            return (layout.stacks[key] || [{ id: key }]).some(function (e) {
                return !frames[e.id].section.hidden && !isRemoved(e.id);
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
        }
        /** La croix d'un titre : la brique `id` quitte la page — disposition modifiable seulement.
         *  Un panneau qui n'a plus rien à montrer quitte aussi son bord. */
        function removeBrick(id) {
            if (layout.frozen || isRemoved(id)) return;
            layout.removed = layout.removed.concat([id]);
            var key = groupOf(id) || id;
            if (!shownOf(key)) layout.docked = Docks.without(layout.docked, key);
            syncRemoved();
            applyDocks();                   // désépinglé, il regagne sa zone pour s'y garer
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
            applyDocks();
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
                    if (dockPlaces[key]) { el.hidden = !on; return; }
                    el.hidden = false;
                    if (!on && !hiddenPlaces[key]) {
                        var node = el.gridstackNode;
                        if (!node || !node.grid) return;
                        hiddenPlaces[key] = { x: node.x, y: node.y, w: node.w, h: node.h, grid: node.grid };
                        node.grid.removeWidget(el, false, false);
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
            syncShown();
            applyDocks();                   // revenu, un panneau épinglé regagne son bord
            if (!layout.frozen) tellBricks();
        }

        /** Les outils de disposition de chaque titre, d'après les piles et les épinglages. */
        function syncLayoutTools() {
            Object.keys(frames).forEach(function (id) {
                var rec = frames[id], key = groupOf(id), list = key ? layout.stacks[key] : null;
                var i = list ? list.findIndex(function (e) { return e.id === id; }) : 0;
                var box = rec.stackTools;
                if (!box) return;
                box.innerHTML = '';
                if (list && i > 0) box.appendChild(toolButton('fa-chevron-up', 'Monter dans le panneau',
                    function () { moveInStack(id, -1); }));
                if (list && i < list.length - 1) box.appendChild(toolButton('fa-chevron-down',
                    'Descendre dans le panneau', function () { moveInStack(id, 1); }));
                if (list) box.appendChild(toolButton('fa-object-ungroup', 'Détacher du panneau',
                    function () { detach(id); }));
                if (i === 0) box.appendChild(toolButton('fa-layer-group',
                    'Empiler un autre panneau dans celui-ci (une seule bande, fixée ensemble)',
                    function (b) { openStackMenu(key || id, b); }));
                // L'épingle : sur la tête du panneau seulement — c'est le panneau qui s'épingle.
                var dockable = (list || [{ id: id }]).some(function (e) { return frames[e.id].def.dockable; });
                var edge = i === 0 ? Docks.edgeOf(layout.docked, key || id) : '';
                if (rec.dockBtn) {
                    rec.dockBtn.hidden = i !== 0;
                    rec.dockBtn.classList.toggle('active', !!edge);
                    rec.dockBtn.classList.toggle('is-optional', !dockable && !edge);
                    rec.dockBtn.title = (edge ? DOCK_SAID[edge] + ' — ' : '') + 'Garder ce panneau à l’écran…';
                    rec.dockBtn.setAttribute('aria-pressed', edge ? 'true' : 'false');
                }
                // La croix : retirer cette brique de la page (masquée, figée, comme les outils de pile).
                box.appendChild(toolButton('fa-xmark', 'Retirer de la page (la palette des briques la remet)',
                    function () { removeBrick(id); }));
                rec.head.classList.toggle('has-tools', !!rec.hasTools
                    || !!(rec.dockBtn && i === 0 && (dockable || edge)));
            });
        }

        /** Pose les cadres — les piles gardées reformées, une brique dans une seule —, puis monte
         *  les briques dans l'ordre déclaré, chacune déjà attachée à la page où qu'elle soit. */
        function buildAll() {
            var known = {}, inGroup = {}, groups = {};
            slots.forEach(function (s) { known[s.id] = true; });
            Object.keys(layout.stacks || {}).forEach(function (key) {
                var list = (layout.stacks[key] || []).filter(function (e) {
                    return known[e.id] && !inGroup[e.id];
                });
                if (list.length < 2) return;
                list.forEach(function (e) { inGroup[e.id] = true; });
                groups[list[0].id] = list;
            });
            layout.stacks = groups;
            slots.forEach(function (slot) { build(slot, !inGroup[slot.id]); });
            Object.keys(groups).forEach(function (key) {
                buildShell(groups[key], frames[key].place, gridOf(frames[key].zone));
            });
            slots.forEach(function (slot) { mountBrick(frames[slot.id]); });
        }
        // Les GESTES de la disposition, montrés par la barre de page, vivent au serveur depuis le
        // 2026-10-29 (`surfaces.LAYOUT_HELP`) : l'assistant les dit aussi.

        function clearDock(el) {
            el.classList.remove('is-docked', 'is-fit');
            DOCK_CHOICES.forEach(function (c) { if (c[0]) el.classList.remove('is-docked-' + c[0]); });
            el.style.removeProperty('--wama-fit-width');
            delete el.dataset.docked;
        }
        /** La taille d'un panneau épinglé se LIT dans sa place de grille — rangées × hauteur de
         *  cellule (une bande), colonnes × largeur de colonne (une colonne) —, jamais mesurée sur
         *  l'élément : reconstruit à l'instant (« Détacher », « Empiler », rechargement), il n'a pas
         *  encore sa hauteur, et la mesure rendait une cellule (46 px) — la bande s'écrasait sur le
         *  pied (relevé par Fabien le 2026-10-27, reproduit sur le live). */
        function dockSize(place, edge) {
            return SIDES.indexOf(edge) >= 0 ? Math.round(place.w * place.grid.cellWidth())
                                            : place.h * CELL_HEIGHT;
        }
        /** La largeur qu'un panneau prend dans une ligne de bande quand il la PARTAGE : celle que
         *  ses briques déclarent (`rowWidth` — l'écriture à la lecture, un menu, à côté du
         *  transport), si toutes la déclarent ; sinon il partage la ligne avec les autres. */
        function fitWidthOf(key) {
            var widths = (layout.stacks[key] || [{ id: key }]).map(function (e) {
                return frames[e.id].def.rowWidth || '';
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
        function applyDocks() {
            var narrow = !onFullGrid();
            var was = resetting;
            var placed = {};                // panneau → le bord qu'il occupe
            resetting = true;               // la page qui se referme n'est pas un geste à garder
            try {
                containers().forEach(function (key) {
                    var el = containerEl(key);
                    var edge = Docks.edgeOf(layout.docked, key);
                    if (narrow && SIDES.indexOf(edge) >= 0) edge = '';
                    if (!edge) { undock(key, el); return; }
                    var node = el.gridstackNode;
                    if (!dockPlaces[key] && node && node.grid) {
                        dockPlaces[key] = { x: node.x, y: node.y, w: node.w, h: node.h, grid: node.grid };
                        node.grid.removeWidget(el, false, false);
                    }
                    if (!dockPlaces[key]) return;   // hors de toute zone : rien à épingler
                    var fit = SIDES.indexOf(edge) < 0 ? fitWidthOf(key) : '';
                    el.classList.toggle('is-fit', !!fit);
                    if (fit) el.style.setProperty('--wama-fit-width', fit);
                    else el.style.removeProperty('--wama-fit-width');
                    el.dataset.docked = edge;
                    el.classList.add('is-docked');
                    DOCK_CHOICES.forEach(function (c) {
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
                            row.appendChild(containerEl(key));
                            head = head || key;
                            count += 1;
                        });
                        if (!head) return;
                        row.dataset.head = head;
                        // Partagée : un panneau qui déclare sa largeur (`rowWidth`) la prend ; seul,
                        // il remplit la ligne.
                        row.classList.toggle('is-shared', count > 1);
                        row.style.setProperty('--wama-row-size', dockSize(dockPlaces[head], edge) + 'px');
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
            } finally { resetting = was; }
            dockMargins();
            emit('resize');
        }
        /** Désépinglé : le panneau retrouve SA place dans sa zone (gridstack écarte les autres). */
        function undock(key, el) {
            var place = dockPlaces[key];
            clearDock(el);
            if (!place) return;
            delete dockPlaces[key];
            var at = fit(place, place.grid);
            at.id = key;
            place.grid.el.appendChild(el);
            place.grid.makeWidget(el, sized(key, at));
        }
        /** Tous les panneaux épinglés rendus à la grille (avant de la réordonner). */
        function undockAll() {
            Object.keys(dockPlaces).forEach(function (key) { undock(key, containerEl(key)); });
        }
        /** Ce que chaque bord occupe — la taille de sa RÉGION, où les panneaux se rangent l'un
         *  après l'autre : la page s'en écarte. Posé sur le corps : la colonne du volet le lit aussi. */
        function dockMargins() {
            Object.keys(regions).forEach(function (edge) {
                var region = regions[edge];
                var used = SIDES.indexOf(edge) >= 0 ? region.offsetWidth : region.offsetHeight;
                document.body.style.setProperty('--wama-dock-' + edge, used + 'px');
            });
        }
        global.addEventListener('resize', function () { if (Object.keys(frames).length) applyDocks(); });

        /** RETAILLER une ligne épinglée sur place (2026-10-28, Fabien : un panneau épinglé ne se
         *  retaillait qu'en le rendant à la page). La taille suit le pointeur pendant le geste ; au
         *  lâcher elle s'aligne sur la grille (rangées pour une bande, colonnes pour une colonne) et
         *  se garde dans la place du PREMIER panneau de la ligne — la même source que sa taille
         *  (`dockSize`), et celle qu'il retrouve rendu à la page. */
        function resizeRow(row, px) {
            var key = row.dataset.head, place = dockPlaces[key];
            if (!place) return;
            if (SIDES.indexOf(Docks.edgeOf(layout.docked, key)) >= 0) {
                var columns = place.grid === panel ? 1 : COLUMNS;
                place.w = Math.max(1, Math.min(columns - place.x, Math.round(px / place.grid.cellWidth())));
            } else {
                place.h = Math.max(1, Math.min(MAX_ROWS, Math.round(px / CELL_HEIGHT)));
            }
            if (onFullGrid()) layout.slots = layoutNow();
            applyDocks();
            persistLayout();
        }
        if (global.WamaGestures) {
            global.WamaGestures.track(dockFrame, {
                touchAction: false, threshold: 2,
                start: function (ev) {
                    var grip = !layout.frozen && ev.target.closest('.wama-dock-resize');
                    if (!grip) return false;
                    var row = grip.parentNode, edge = Docks.edgeOf(layout.docked, row.dataset.head);
                    var side = SIDES.indexOf(edge) >= 0;
                    // Le sens du geste : une bande du BAS grandit vers le haut, une colonne de
                    // DROITE vers la gauche.
                    var sign = (edge === 'bottom' || edge === 'right') ? -1 : 1;
                    return { row: row, side: side, sign: sign,
                             from: side ? row.offsetWidth : row.offsetHeight, px: null };
                },
                move: function (ev, c, d) {
                    c.px = Math.max(CELL_HEIGHT, c.from + c.sign * (c.side ? d.dx : d.dy));
                    c.row.style.setProperty('--wama-row-size', c.px + 'px');
                    dockMargins();
                },
                end: function (ev, c, how) {
                    if (how.moved && !how.cancelled && c.px != null) resizeRow(c.row, c.px);
                    else applyDocks();
                },
            });
        }

        // ── GLISSER-DÉPOSER vers les bords (2026-10-27, Fabien : « par simple drag&drop aux
        // extrémités de la zone centrale, on visualise directement si l'élément va se fixer […]
        // et de même pour l'empilement, avec la possibilité d'empiler aussi latéralement »).
        // Pendant qu'on glisse un panneau — de la page (le glisser de gridstack) ou déjà épinglé
        // (par son titre, `WamaGestures.track`) —, les bords de la zone centrale s'éclairent ;
        // au-dessus d'un panneau épinglé, son centre EMPILE, ses côtés posent À CÔTÉ ; lâché
        // ailleurs, un panneau épinglé revient dans la page. Les MÊMES gestes que les menus
        // (`Docks.put`, `join`) : le glisser n'est qu'un autre chemin vers eux. Dans la page,
        // rien ne change — la grille magnétique garde la main. Tout se dessine DANS le cadre :
        // un repère ne passe pas plus sous l'en-tête qu'un panneau.
        var EDGE_ZONE = 56;                 // px : la bande d'un bord qui épingle
        var EDGE_FIRST = 16;                // px : au plus près du bord, le bord l'emporte sur un panneau
        var dropZones = {};
        Object.keys(regions).forEach(function (edge) {
            var zone = document.createElement('div');
            zone.className = 'wama-dock-zone';
            zone.dataset.edge = edge;
            dockFrame.appendChild(zone);
            dropZones[edge] = zone;
        });
        var dropHint = document.createElement('div');
        dropHint.className = 'wama-dock-hint';
        var dropChip = document.createElement('div');
        dropChip.className = 'wama-dock-chip';
        dockFrame.appendChild(dropHint);
        dockFrame.appendChild(dropChip);
        var dropping = null;                // {key, fromDock, target}

        function pointIn(r, x, y) { return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom; }
        function edgeAllowed(edge) {
            return DOCK_CHOICES.some(function (c) { return c[0] === edge; })
                && !(SIDES.indexOf(edge) >= 0 && !onFullGrid());
        }
        /** Ce qu'un lâcher ferait en (x, y) : `{kind: 'edge' | 'stack' | 'beside', …, rect, said}`,
         *  ou null (dans la page). Les rectangles sont relatifs au cadre. */
        function dropTarget(x, y, key) {
            var f = dockFrame.getBoundingClientRect();
            if (x < f.left || x > f.right || y < f.top || y > f.bottom) return null;
            var dist = { top: y - f.top, bottom: f.bottom - y, left: x - f.left, right: f.right - x };
            var near = '';
            Object.keys(dist).forEach(function (edge) {
                if (edgeAllowed(edge) && dist[edge] <= EDGE_ZONE && (!near || dist[edge] < dist[near])) near = edge;
            });
            function edgeTarget() {
                return { kind: 'edge', edge: near, said: DOCK_SAID[near].replace('Épinglé', 'Épingler') };
            }
            if (near && dist[near] <= EDGE_FIRST) return edgeTarget();
            var items = dockFrame.querySelectorAll('.wama-dock-row > .grid-stack-item');
            for (var i = 0; i < items.length; i++) {
                var el = items[i], other = el.dataset.panel, r = el.getBoundingClientRect();
                if (!pointIn(r, x, y)) continue;
                // Relâché sur lui-même : il reste où il est (un titre à peine bougé ne désépingle pas).
                if (other === key) return { kind: 'stay', said: labelOf(key) };
                var column = SIDES.indexOf(el.dataset.docked) >= 0;
                var t = column ? (y - r.top) / r.height : (x - r.left) / r.width;
                var box = { left: r.left - f.left, top: r.top - f.top, width: r.width, height: r.height };
                if (t > 0.3 && t < 0.7) {
                    return { kind: 'stack', other: other, rect: box,
                             said: 'Empiler dans « ' + labelOf(other) + ' »' };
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
                         said: 'À côté de « ' + labelOf(other) + ' »' };
            }
            var title = pageTitleUnder(x, y, key);
            if (title) {
                var tr = title.rect;
                var tl = Math.max(0, tr.left - f.left), tt = Math.max(0, tr.top - f.top);
                return { kind: 'stack', other: title.key, page: true,
                         rect: { left: tl, top: tt, width: Math.min(tr.right - f.left, f.width) - tl,
                                 height: Math.min(tr.bottom - f.top, f.height) - tt },
                         said: 'Empiler dans « ' + labelOf(title.key) + ' »' };
            }
            return near ? edgeTarget() : null;
        }
        /** Le TITRE d'un panneau de la PAGE sous le pointeur (2026-10-28, Fabien : empiler dans la
         *  page d'un glisser, puis épingler la pile d'un seul geste). Le titre et non le corps : la
         *  grille écarte le panneau qu'on survole, son corps se déroberait sous le pointeur. */
        function pageTitles(key) {
            var out = [];
            zones.forEach(function (g) {
                g.getGridItems().forEach(function (item) {
                    var other = item.dataset.panel;
                    if (!other || other === key || item.classList.contains('ui-draggable-dragging')) return;
                    item.querySelectorAll('.wama-brick-head').forEach(function (head) {
                        out.push({ key: other, head: head, rect: head.getBoundingClientRect() });
                    });
                });
            });
            return out;
        }
        function pageTitleUnder(x, y, key) {
            var live = pageTitles(key);
            for (var i = 0; i < live.length; i++) if (pointIn(live[i].rect, x, y)) return live[i];
            // …ou là où le titre ÉTAIT au début du geste (`dropping.titles`) : c'est là que
            // l'utilisateur vise, et la grille a pu écarter le panneau entre-temps. Le repère se
            // dessine sur le titre RÉEL.
            var then = (dropping && dropping.titles) || [];
            for (var j = 0; j < then.length; j++) {
                if (then[j].key !== key && pointIn(then[j].rect, x, y)) {
                    return { key: then[j].key, rect: then[j].head.getBoundingClientRect() };
                }
            }
            return null;
        }
        // px : une cible saisie sur un titre de la page le RESTE tant que le pointeur ne s'en
        // éloigne pas davantage — la grille déplace le panneau visé pendant qu'on le survole.
        var STACK_HOLD = 24;
        function showDrop(x, y) {
            var t = dropping.target;
            Object.keys(dropZones).forEach(function (edge) {
                dropZones[edge].classList.toggle('is-off', !edgeAllowed(edge));
                dropZones[edge].classList.toggle('is-active', !!t && t.kind === 'edge' && t.edge === edge);
            });
            dropHint.classList.toggle('is-shown', !!(t && t.rect));
            if (t && t.rect) {
                dropHint.style.left = t.rect.left + 'px';
                dropHint.style.top = t.rect.top + 'px';
                dropHint.style.width = t.rect.width + 'px';
                dropHint.style.height = t.rect.height + 'px';
            }
            var f = dockFrame.getBoundingClientRect();
            dropChip.textContent = t ? t.said : dropping.label
                || (dropping.fromDock ? 'Remettre dans la page' : labelOf(dropping.key));
            // En haut à gauche du pointeur — le panneau glissé, saisi par son titre, s'étend vers la
            // droite et le bas —, et toujours DANS le cadre.
            var w = dropChip.offsetWidth, h = dropChip.offsetHeight, gap = 12;
            var left = x - f.left - w - gap, top = y - f.top - h - gap;
            if (left < 0) left = x - f.left + gap;
            if (top < 0) top = y - f.top + gap;
            dropChip.style.left = Math.max(0, Math.min(left, f.width - w)) + 'px';
            dropChip.style.top = Math.max(0, Math.min(top, f.height - h)) + 'px';
        }
        function startDrop(key, fromDock) {
            if (layout.frozen || !key) return;
            dropping = { key: key, fromDock: fromDock, target: null, titles: pageTitles(key),
                         places: {} };
            // La place de chaque panneau de la page AU DÉBUT du geste : une pile s'y posera.
            dropping.titles.forEach(function (t) {
                if (!dropping.places[t.key]) dropping.places[t.key] = placeOf(t.key);
            });
            dockFrame.classList.add('is-dropping');
        }
        function moveDrop(x, y) {
            if (!dropping) return;
            var t = dropTarget(x, y, dropping.key), lock = dropping.lock;
            if (t && t.page) {
                // La place de la cible au moment où on la SAISIT : la pile s'y posera, pas là où la
                // grille l'aura poussée pendant le survol.
                t.place = dropping.places[t.other] || placeOf(t.other);
                dropping.lock = { x: x, y: y, target: t };
            } else if (!t && lock && Math.hypot(x - lock.x, y - lock.y) <= STACK_HOLD) {
                t = lock.target;
            } else {
                dropping.lock = null;
            }
            dropping.target = t;
            showDrop(x, y);
        }
        function endDrop() {
            var d = dropping;
            dropping = null;
            dockFrame.classList.remove('is-dropping');
            if (!d) return;
            settleDrop(d);
        }
        function settleDrop(d) {
            var t = d.target;
            if (!t) { if (d.fromDock) redock(Docks.without(layout.docked, d.key)); return; }
            if (t.kind === 'stay') return;
            if (t.kind === 'cell') moveTo(d.key, t);
            else if (t.kind === 'stack') join(t.other, d.key, t.place);
            else if (t.kind === 'beside') redock(Docks.put(layout.docked, d.key, t.edge, t.other, t.before));
            else redock(Docks.put(layout.docked, d.key, t.edge));
        }
        // ── Un glisser venu de la PALETTE (2026-12-05) : la brique n'est pas encore sur la page, la
        // grille ne peut pas mener le geste — mais les repères et les cibles sont les mêmes (un
        // bord, une pile, à côté d'un panneau épinglé), plus une : la CASE visée d'une zone.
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
        /** Le glisser d'une brique de la palette : `id`, l'emplacement qu'elle aura ; `label`, son nom ;
         *  `size`, la place qu'elle prendra. `end(bring)` : lâchée sur une cible, `bring()` la pose
         *  (`putBack`, `add`), puis elle va où on l'a lâchée ; ailleurs, rien ne se pose. */
        function dragIn(id, label, size) {
            if (layout.frozen || !onFullGrid()) return null;
            startDrop(id, false);
            dropping.label = label;
            return {
                move: function (x, y) {
                    if (!dropping) return;
                    moveDrop(x, y);
                    if (!dropping.target) { dropping.target = cellTarget(x, y, size); showDrop(x, y); }
                },
                end: function (bring) {
                    var d = dropping;
                    dropping = null;
                    dockFrame.classList.remove('is-dropping');
                    if (!d || !d.target || !bring()) return false;
                    d.key = groupOf(id) || id;
                    if (d.target.other !== d.key && shownOf(d.key)) settleDrop(d);
                    return true;
                },
                cancel: function () { dropping = null; dockFrame.classList.remove('is-dropping'); },
            };
        }
        /** Ce que la page PORTE, pour la palette : chaque brique, son titre, si elle en a été retirée,
         *  si le compte l'a ajoutée, si son contenu s'est retiré de lui-même (l'aperçu sans card). */
        function bricksOnPage() {
            return slots.filter(function (s) { return frames[s.id]; }).map(function (s) {
                var place = hiddenPlaces[groupOf(s.id) || s.id] || frames[s.id].place;
                return { id: s.id, brick: s.brick || s.kind || '', title: titleOf(s.id),
                         removed: isRemoved(s.id), added: !!s.added, empty: frames[s.id].section.hidden,
                         w: place.w, h: place.h };
            });
        }

        // Un panneau de la PAGE : gridstack mène le glisser (`dragstart` / `dragstop`) ; le
        // pointeur se suit au geste commun — l'événement `drag` de gridstack ne part qu'aux
        // changements de cellule (mesuré : arrêté à 200 px du bord visé, la page ne pouvant
        // monter plus haut). La page a fini de bouger quand il se pose : le lâcher s'applique
        // juste après.
        zones.forEach(function (g) {
            g.on('dragstart', function (e, el) { startDrop(el && el.dataset.panel, false); });
            g.on('dragstop', function () { setTimeout(endDrop, 0); });
            if (global.WamaGestures) {
                global.WamaGestures.track(g.el, {
                    touchAction: false, threshold: 0,
                    start: function (ev) {
                        return !layout.frozen && ev.target.closest('.wama-brick-head') ? {} : false;
                    },
                    move: function (ev) { if (dropping && !dropping.fromDock) moveDrop(ev.clientX, ev.clientY); },
                });
            }
        });
        // Un panneau ÉPINGLÉ : par son titre (ni ses boutons ni ses champs), au geste commun.
        if (global.WamaGestures) {
            global.WamaGestures.track(dockFrame, {
                touchAction: false, threshold: 6,
                start: function (ev) {
                    if (layout.frozen || ev.target.closest('button, select, input, textarea, a')) return false;
                    var head = ev.target.closest('.wama-brick-head');
                    var el = head && head.closest('.wama-dock-row > .grid-stack-item');
                    return el ? { el: el } : false;
                },
                move: function (ev, c) {
                    if (!dropping) { startDrop(c.el.dataset.panel, true); c.el.classList.add('is-dragging'); }
                    moveDrop(ev.clientX, ev.clientY);
                },
                end: function (ev, c, how) {
                    c.el.classList.remove('is-dragging');
                    if (how.cancelled) { dropping = null; dockFrame.classList.remove('is-dropping'); return; }
                    if (how.moved) endDrop();
                },
            });
        }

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
                    if (zone === 'panel' && sizedByHand[n.id]) out[n.id].sized = true;
                });
            });
            return out;
        }
        function layoutNow() {
            var out = livePlaces();
            // Un panneau épinglé, retiré ou parti dans une autre fenêtre a quitté la grille, pas la
            // disposition : sa place reste la sienne.
            var inWindows = {};
            Object.keys(windows).forEach(function (key) {
                if (windows[key].place) inWindows[key] = windows[key].place;
            });
            [dockPlaces, hiddenPlaces, inWindows].forEach(function (away) {
                Object.keys(away).forEach(function (key) {
                    var p = away[key];
                    out[key] = { x: p.x, y: p.y, w: p.w, h: p.h, zone: p.grid === panel ? 'panel' : 'grid' };
                });
            });
            return out;
        }

        // ── Ouvrir un panneau dans une AUTRE FENÊTRE (2026-10-28, `WAMA_DATA_WORLD §8.2 ⑤`, demande
        // de Fabien) : un second écran porte le transport, l'aperçu ou une vue pendant que la page
        // reste sur le premier. Le panneau y est DÉPLACÉ, pas recréé : la brique garde son code, son
        // état et l'axe partagé — rien à synchroniser. Deux relais le permettent : un geste fait dans
        // la fenêtre (pointeur, clavier hors d'une saisie) est rejoué sur la page, où les briques
        // l'écoutent ; et la page retrouve par son identifiant un élément parti dans la fenêtre
        // (l'inspecteur remplit l'aperçu du volet). Fermer la fenêtre — ou « Remettre dans la page » —
        // rend le panneau à sa place ; quitter la page ferme ses fenêtres. Rien ne se garde : un
        // navigateur n'ouvre une fenêtre qu'au geste de l'utilisateur.
        /** La page retrouve par son identifiant un élément parti dans une fenêtre. Posé une fois, au
         *  premier panneau ouvert ; la page cherche d'abord chez elle. */
        var ownById = null;
        function findInWindows() {
            if (ownById) return;
            ownById = document.getElementById;
            document.getElementById = function (id) {
                var found = ownById.call(document, id);
                for (var key in windows) {
                    if (found) break;
                    var doc = windows[key].win.document;
                    found = doc ? doc.getElementById(id) : null;
                }
                return found || null;
            };
        }
        function openWindow(key) {
            var el = containerEl(key);
            if (windows[key] || !el) return;
            var r = el.getBoundingClientRect();
            var opened = popup('wama-panel-' + key, labelOf(key),
                               Math.max(420, Math.round(r.width)), Math.max(280, Math.round(r.height) + 40));
            if (!opened) return;
            var win = opened.win;
            // Sa place dans la page, gardée pour son retour ; épinglé, il retrouvera son bord.
            var node = el.gridstackNode, place = null, was = resetting;
            resetting = true;
            try {
                if (!dockPlaces[key] && node && node.grid) {
                    place = { x: node.x, y: node.y, w: node.w, h: node.h, grid: node.grid };
                    node.grid.removeWidget(el, false, false);
                }
                windows[key] = { win: win, place: place };
                el.hidden = false;
                el.classList.add('is-windowed');
                opened.carry(el, function () { closeWindow(key); });
            } finally { resetting = was; }
            findInWindows();
            win.addEventListener('resize', function () { emit('resize'); });
            syncLayoutTools();
            applyDocks();
        }
        /** Le panneau revient à sa place (son bord, s'il était épinglé) ; la fenêtre se ferme. */
        function closeWindow(key) {
            var w = windows[key];
            if (!w) return;
            delete windows[key];
            var el = containerEl(key), was = resetting;
            el.classList.remove('is-windowed');
            resetting = true;
            try {
                if (!dockPlaces[key] && w.place) bringBack(key, w.place);
            } finally { resetting = was; }
            syncShown();
            applyDocks();
            syncLayoutTools();
            try { if (!w.win.closed) w.win.close(); } catch (e) { /* déjà fermée */ }
        }

        // La disposition part au serveur une fois le geste posé (un glisser émet plusieurs
        // `change`) ; refusée ou injoignable, elle reste dans ce navigateur, en secours.
        var persistTimer = null, persisting = Promise.resolve();
        function sendLayout() {
            persistTimer = null;
            if (!opts.url) { writeLayout(opts.key, layout.slots); return Promise.resolve(); }
            return App.csrfFetch(opts.url, App.csrfToken(), {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ slots: layout.slots, frozen: !!layout.frozen,
                                       docked: layout.docked || {},
                                       stacks: layout.stacks || {},
                                       removed: layout.removed || [],
                                       added: addedNow() }),
            }).then(App.jsonOrExplain).then(function (res) {
                if (res && res.error) throw new Error(res.error);
                writeLayout(opts.key, null);
            }).catch(function () { writeLayout(opts.key, layout.slots); });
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
            Object.keys(windows).forEach(closeWindow);   // chacun revient dans la page
            resetting = true;
            restoreHidden();                     // un panneau retiré se range aussi, puis se retire
            undockAll();                         // chacun reprend place dans la grille, pour s'y ranger
            dissolveAll();                       // une pile est un geste de disposition : défaite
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
            applyDocks();
            persistLayout();
            tellBricks();
        }
        /** Tous les panneaux retirés rendus à leur zone (avant de la réordonner). */
        function restoreHidden() {
            Object.keys(hiddenPlaces).forEach(function (key) {
                var el = containerEl(key), place = hiddenPlaces[key], at = fit(place, place.grid);
                delete hiddenPlaces[key];
                at.id = key;
                place.grid.el.appendChild(el);
                place.grid.makeWidget(el, sized(key, at));
            });
        }

        /** FIGER : la grille ne bouge plus, les panneaux perdent leur habit d'atelier (CSS
         *  `.is-frozen`) ; le titre d'un panneau qui porte des outils reste, en bande discrète. */
        function setFrozen(on) {
            layout.frozen = !!on;
            zones.forEach(function (g) { g.setStatic(layout.frozen); });
            showFrozen(layout.frozen);
            refitAll();                          // figée, un titre sans outils se masque
            applyDocks();                        // rendue modifiable, un panneau épinglé reste immobile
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
        zones.forEach(function (g) {
            g.on('change added removed', layoutChanged);
            g.on('resizestop', function () { emit('resize'); });
            g.on('added', function () { emit('resize'); });      // la brique a changé de largeur
            // Une brique arrivée dans la colonne du volet y suit son contenu (`followsContent`).
            g.on('added', function (e, items) {
                (items || []).forEach(function (n) { if (n.id && frames[n.id]) refit(frames[n.id]); });
            });
        });
        // Une hauteur réglée À LA MAIN dans le volet : pendant le geste, rien ne la recale ; à la fin,
        // elle est celle de la brique (`sizedByHand`) et se garde avec la disposition.
        if (panel) {
            var byGesture = function (el) {
                var n = el && el.gridstackNode;
                return n && n.id && frames[n.id] ? frames[n.id] : null;
            };
            panel.on('resizestart', function (e, el) { var rec = byGesture(el); if (rec) rec.resizing = true; });
            panel.on('resizestop', function (e, el) {
                var rec = byGesture(el);
                if (!rec) return;
                rec.resizing = false;
                if (resetting || building) return;
                sizedByHand[rec.slot.id] = true;
                layoutChanged();
            });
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
        function canArrange(key) { return !!key && !layout.frozen && onFullGrid() && !windows[key]; }
        /** Placer la brique `id` (son panneau) en `where` = `{zone: 'centre'|'panel', x, y, w?, h?}`
         *  — le glisser et la poignée de taille. */
        function moveGesture(id, where) {
            var key = keyOf(id), g = zoneGrid(where && where.zone);
            if (!canArrange(key) || !g || dockPlaces[key] || hiddenPlaces[key]) return false;
            var node = containerEl(key).gridstackNode;
            if (!node || !node.grid) return false;
            var size = {};
            if (where.w && g !== panel) size.w = Math.min(where.w, COLUMNS);
            if (where.h) size.h = Math.min(where.h, MAX_ROWS);
            var resize = function () {
                if (!size.w && !size.h) return;
                resetting = true;
                try { g.update(containerEl(key), size); } finally { resetting = false; }
                // Au volet, une hauteur donnée est réglée À LA MAIN (`sized`), comme la poignée.
                if (size.h && g === panel && frames[key]) sizedByHand[key] = true;
            };
            // Dans sa zone, la taille d'abord (la place visée tient compte de la largeur) ; vers
            // l'autre zone, après (la brique y arrive à la largeur de cette zone).
            var sameZone = node.grid === g;
            if (sameZone) resize();
            moveTo(key, { grid: g, x: where.x || 0, y: where.y || 0 });
            if (!sameZone && (size.w || size.h)) { resize(); settle(); }
            return true;
        }
        /** Imbriquer : le panneau de `id` rejoint celui de `into`, sous ses briques. */
        function nestGesture(id, into) {
            var key = keyOf(id), own = keyOf(into);
            if (!canArrange(key) || !canArrange(own) || key === own) return false;
            join(own, key);
            return true;
        }
        /** Sortir `id` de sa brique imbriquée : elle reprend sa hauteur, juste sous le panneau. */
        function unnestGesture(id) {
            if (!canArrange(keyOf(id)) || !groupOf(id)) return false;
            detach(id);
            return true;
        }
        /** Épingler le panneau de `id` au bord `edge` — à côté du panneau de `beside` quand on le
         *  donne ; `edge` vide : il revient dans la page. Une préférence de LECTURE : vaut aussi
         *  disposition figée (le menu de l'épingle le permet), pas sur une colonne. */
        function pinGesture(id, edge, beside) {
            var key = keyOf(id);
            if (!key || windows[key] || (frames[key] && frames[key].def.dockable === false)) return false;
            // Figée : seulement une brique qui le déclare (le transport) ou un panneau déjà épinglé.
            if (layout.frozen && !Docks.edgeOf(layout.docked, key) && !(frames[key] && frames[key].def.dockable)) return false;
            if (edge && (!onFullGrid() && SIDES.indexOf(edge) >= 0)) return false;
            if (edge && opts.dockEdges && opts.dockEdges.indexOf(edge) < 0) return false;
            redock(edge ? Docks.put(layout.docked, key, edge, beside ? keyOf(beside) : undefined)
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
         *  garde lit au lieu de l'intérieur de gridstack. Chaque zone : ses places, une pile y est
         *  une brique IMBRIQUÉE (`nest`) ; un panneau dont le contenu s'est retiré garde sa place ;
         *  les bords d'épinglage à part ; ce qui est parti dans une autre fenêtre est `away`. */
        function describe() {
            var Layout = global.WamaLayout;
            // Une brique RETIRÉE n'est plus dans la disposition (son panneau garde sa place, caché) ;
            // un panneau dont le contenu s'est seulement retiré, si.
            var keep = function (id) { return !isRemoved(id); };
            var leafOf = function (key) {
                return layout.stacks[key] ? { nest: layout.stacks[key].map(function (e) { return e.id; }) }
                                          : { brick: key };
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
            var edges = {};
            Object.keys(layout.docked || {}).forEach(function (edge) {
                var lines = layout.docked[edge].map(function (line) {
                    var across = {};
                    across[edge === 'top' || edge === 'bottom' ? 'columns' : 'rows'] = line.map(leafOf);
                    return across;
                });
                var node = {};
                node[edge === 'top' || edge === 'bottom' ? 'rows' : 'columns'] = lines;
                var kept = lines.length ? Layout.prune(Layout.normalize(node), keep) : null;
                if (kept) edges[edge] = kept;
            });
            return {
                engine: 'grid', frozen: !!layout.frozen,
                zones: { centre: Layout.prune(Layout.fromPlaces(inZone.grid, leafOf), keep),
                         panel: Layout.prune(Layout.fromColumn(inZone.panel, leafOf), keep) },
                edges: edges,
                away: Object.keys(windows),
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
                              stacks: layout.stacks || {}, removed: layout.removed || [] },
                    slots: slots.map(function (s) {
                        return { id: s.id, x: s.x, y: s.y, w: s.w, h: s.h, zone: s.zone };
                    }),
                    has: { centre: !!grid, panel: !!panel },
                };
            },
            /** Pose les cadres, monte les briques (`opts.mount`), reforme piles et épinglages. */
            build: function () {
                building = true;
                try { buildAll(); }
                finally { building = false; }
                syncLayoutTools();
                refitAll();
                syncRemoved();                   // les briques que le compte a retirées se garent
                syncShown();
                applyDocks();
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
            openWindow: openWindow,
            closeWindow: closeWindow,
            /** La palette : ce que la page porte, remettre, ajouter, glisser. */
            bricks: bricksOnPage, putBack: putBack, add: add, dragIn: dragIn,
            /** Les gestes par leur nom (ci-dessus) : placer, imbriquer, désimbriquer, épingler,
             *  retirer. */
            places: livePlaces,
            move: moveGesture, nest: nestGesture, unnest: unnestGesture, pin: pinGesture,
            remove: removeGesture,
            /** L'élément du panneau d'une brique (la palette y mène l'œil après la pose). */
            elementOf: function (id) { return frames[id] ? frames[id].section : null; },
        };
        // L'INTERFACE (`wama-layout.js`) connaît la disposition de la page, quel que soit son moteur.
        return global.WamaLayout ? global.WamaLayout.adopt(api) : api;
    }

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

    global.WamaBrickLayout = { create: create, docks: Docks, scaleWeights: scaleWeights,
                               cellHeight: CELL_HEIGHT, narrow: NARROW, popup: popup,
                               panelFitShare: PANEL_FIT_SHARE };
})(window);
