/**
 * wama-panel-layout.js — le VOLET d'une page en BRIQUES (2026-10-28, `WAMA_VOLETS §3-ter`,
 * étape ② ; décision de Fabien du 21/10 : « on passe tout WAMA progressivement en briques UI »).
 *
 * Chaque section du volet (assistant, bloc de tête, Aperçu, Infos, Paramètres, Actions) devient un
 * panneau de la disposition COMMUNE (`wama-brick-layout.js`, celle des surfaces) : on la réordonne,
 * on la retaille, on l'empile, on l'épingle à un bord de la zone centrale, et la disposition se
 * garde par compte et par page (`common:panel_layout`). La section est DÉPLACÉE telle quelle dans
 * son panneau — mêmes éléments, mêmes identifiants : l'inspecteur et les apps qui la remplissent
 * n'en savent rien. Ce que la page déclare (les sections, leur ordre et leur hauteur par défaut)
 * vient du serveur (`common/utils/volet.py`, `PANEL_SLOTS`) ; rien n'est recopié ici.
 *
 * Le rendu par défaut ne change pas : tant que le compte n'a rien disposé, le volet reste celui
 * d'avant et la grille n'est pas même chargée ; elle se monte au geste « Modifier la disposition »
 * (le cadenas de l'en-tête, `wama-page-controls.js`), ou au premier bord tiré (2026-12-24, `offerEdges`). Le contenu d'une brique DÉFILE en elle (la règle de toutes les
 * briques) ; une section que la page masque — l'aperçu tant que rien n'est sélectionné — retire
 * son panneau sans laisser de trou (`setShown`).
 *
 * LE CENTRE (2026-10-28, étape ④) : la card d'entrée, la progression globale, la barre de la file
 * et la file deviennent les briques de la GRILLE du centre, dans la même disposition que le volet
 * — une brique passe de l'une à l'autre en la glissant, comme sur une surface. Elles se trouvent
 * par la marque que leur pièce commune pose (`data-wama-brick`, son domaine
 * `data-wama-brick-domain`) ; un onglet de domaine masqué retire ses briques, son retour les rend
 * à leur rang. La grille se pose à la place de la première, ou sous les onglets.
 *
 * LE VOLET GAUCHE (2026-12-24, 4.4) : les sections de l'explorateur, dans la même disposition
 * (`WamaLayout.explorerBricks`, que les pages d'édition montent aussi). Une page SANS volet droit (la
 * médiathèque, une page de compte) dispose donc le gauche, et son centre s'il porte des briques.
 */
(function (global) {
    'use strict';

    var source = document.getElementById('wama-panel-layout');
    var me = document.currentScript;
    if (!source || !me) return;
    var config;
    try { config = JSON.parse(source.textContent); } catch (e) { return; }
    var content = document.querySelector('#wama-right-panel .right-panel-content');
    if (!config) return;
    var MARK = '[data-wama-brick]';
    var explorer = document.getElementById('filemanager-sidebar');
    /** Les marques du CENTRE : celles qu'aucun volet ne porte. */
    function centreMarks() {
        return Array.prototype.filter.call(document.querySelectorAll(MARK),
            function (el) { return !(content && content.contains(el)) && !(explorer && explorer.contains(el)); });
    }
    var withCentre = centreMarks().length > 0;
    // Une page sans rien à disposer (un visiteur, un cadre masqué) n'offre pas le cadenas.
    if (!withCentre && !content && !(explorer && explorer.querySelector('[data-wama-panel-body]'))) return;
    var subject = withCentre ? 'de la page' : 'du volet';

    var layout = null;              // la disposition commune, une fois montée
    // Ce que la page laisse faire de ses briques (`surfaces.arranging`) ; absent, ce que WAMA laisse partout.
    var arranging = (config.layout && config.layout.arranging) || { locked: 'resize', open: 'all' };

    // ── Les fichiers de la grille, chargés au premier geste (une page disposée les a déjà),
    // par la plomberie commune (`WamaApp.loadScript`, `loadStyle`).
    function loadGrid() {
        var App = global.WamaApp;
        App.loadStyle(me.dataset.gridstackCss);
        App.loadStyle(me.dataset.surfaceCss);
        return App.loadScript(me.dataset.gridstackJs, function () { return !!global.GridStack; })
            .then(function () {
                // L'interface commune des moteurs (`wama-layout.js`), avant le moteur.
                return App.loadScript(me.dataset.interfaceJs, function () { return !!global.WamaLayout; });
            })
            .then(function () {
                return App.loadScript(me.dataset.layoutJs, function () { return !!global.WamaBrickLayout; });
            });
    }

    // ── Les sections que la page porte ─────────────────────────────────────────────────────
    /** Une section commune se trouve par son identifiant ; un outil de la page (`volet.PANEL_TOOLS`), par sa marque. */
    function sectionOf(slot) {
        var el = slot.element ? document.getElementById(slot.element)
            : slot.zone === 'panel' && content ? content.querySelector('[data-wama-brick="' + slot.kind + '"]') : null;
        if (!el || !content || !content.contains(el)) return null;
        // Le bloc de tête n'est un panneau que s'il porte quelque chose (il est vide par défaut).
        if (slot.id === 'top' && !el.children.length) return null;
        return el;
    }
    /** Une section est montrée tant que la page ne l'a pas masquée (`style.display`, `hidden`). */
    function shown(el) { return el.style.display !== 'none' && !el.hidden; }
    function titleOf(el, slot) {
        var title = el.querySelector('.right-panel-section-title');
        return (title && title.textContent.trim()) || slot.id;
    }

    // ── Les briques du centre ──────────────────────────────────────────────────────────────
    /** L'emplacement déclaré d'une marque : celui de son domaine, sinon celui sans domaine (une
     *  app d'un seul domaine qui le nomme quand même). */
    function centreSlotOf(kind, domain) {
        var exact = null, plain = null;
        config.slots.forEach(function (slot) {
            if (slot.zone !== 'grid' || slot.kind !== kind) return;
            if (slot.domain === domain) exact = slot;
            else if (!slot.domain) plain = slot;
        });
        return exact || plain;
    }
    /** Les briques du centre, dans l'ordre de la page : `{slot, el, pane}`. Une marque sans
     *  domaine (la progression) prend celui d'une brique marquée de son onglet. */
    function centreBricks() {
        var marked = centreMarks();
        var found = [], taken = {};
        marked.forEach(function (el) {
            var pane = el.closest('.tab-pane');
            var domain = el.dataset.wamaBrickDomain || '';
            if (!domain && pane) {
                marked.some(function (other) {
                    domain = pane.contains(other) && other.dataset.wamaBrickDomain || '';
                    return !!domain;
                });
            }
            var slot = centreSlotOf(el.dataset.wamaBrick, domain);
            if (!slot || taken[slot.id]) return;
            taken[slot.id] = true;
            // Le TITRE posé juste avant une brique (« File d'attente images ») est celui du bloc
            // qu'il introduit : il part avec lui, au lieu de rester seul au-dessus de la grille.
            var prev = el.previousElementSibling;
            var heading = prev && /^H[1-6]$/.test(prev.tagName) ? prev : null;
            found.push({ slot: slot, el: el, pane: pane, heading: heading });
        });
        return found;
    }
    /** Empilées dans l'ordre de LA page (les pages ne rendent pas toutes leurs briques dans le même
     *  ordre), ESPACÉES : une brique `fit` prend ensuite la hauteur de son contenu, et la grille
     *  (sans flottement) remonte chacune sous la précédente. Collées, une brique grandie aurait
     *  chevauché la suivante, et gridstack les aurait permutées (vu à « Disposition par défaut »). Chacune laisse donc
     *  sa hauteur DÉCLARÉE et cet espace : un pas fixe suffisait tant que la seule haute était la dernière
     *  (2026-12-30, l’accueil : discussion et lanceur, tous deux plus hauts que le pas, s’ouvraient à l’envers). */
    var STACK_STEP = 20;
    function stackCentre(bricks) {
        var y = 0;
        bricks.forEach(function (b) {
            b.slot = Object.assign({}, b.slot, { y: y });
            y += (b.slot.h || 0) + STACK_STEP;
        });
    }
    /** La barre de file trouve sa file dans son frère SUIVANT (`wama-filter-bar.js`) : chacune
     *  dans sa brique, ce lien se nomme avant de les séparer. */
    function pinToolbarScope(bricks) {
        bricks.forEach(function (b) {
            if (b.slot.kind !== 'toolbar' || b.el.getAttribute('data-cible-dans') !== 'file-suivante') return;
            var next = b.el.nextElementSibling;
            if (next && next.id) b.el.setAttribute('data-cible-dans', '#' + next.id);
        });
    }

    function arrange() {
        if (layout) return Promise.resolve();
        return loadGrid().then(function () {
            if (layout) return;
            var elements = {}, panes = {}, headings = {};
            var slots = config.slots.filter(function (slot) { return !!sectionOf(slot); });
            slots.forEach(function (slot) { elements[slot.id] = sectionOf(slot); });
            var bricks = centreBricks(), left = global.WamaLayout.explorerBricks(config.slots);
            if (!slots.length && !bricks.length && !left) return;
            var column = null, grid = null, motherTitles = {};
            // Le titre que la page donne à une brique mère de ce volet reste le sien, une fois rangée.
            if (content) content.querySelectorAll('[data-panel-mother]').forEach(function (el) { motherTitles[el.dataset.panelMother] = el; });
            if (slots.length) {
                // Au premier niveau du volet : la première peut être une fille, dans le bloc de sa mère.
                var first = elements[slots[0].id];
                while (first.parentNode !== content) first = first.parentNode;
                column = document.createElement('div');
                column.className = 'grid-stack wama-surface-panel wama-panel-column';
                column.dataset.zone = 'panel';
                first.parentNode.insertBefore(column, first);
            }
            if (bricks.length) {
                stackCentre(bricks);
                pinToolbarScope(bricks);
                var anchor = bricks[0].el, tabs = anchor.closest('.tab-content');
                grid = document.createElement('div');
                grid.className = 'grid-stack wama-surface-grid wama-centre-grid';
                if (tabs) tabs.parentNode.insertBefore(grid, tabs.nextSibling);
                else anchor.parentNode.insertBefore(grid, anchor);
                bricks.forEach(function (b) {
                    elements[b.slot.id] = b.el;
                    panes[b.slot.id] = b.pane;
                    headings[b.slot.id] = b.heading;
                    slots.push(b.slot);
                });
            }
            layout = global.WamaBrickLayout.create({
                root: grid, panelRoot: column, leftRoot: left && left.root, page: grid || column || left.root,
                frameHost: document.body,
                slots: left ? slots.concat(left.slots) : slots, columns: config.columns, rowHeight: config.row_height, maxRows: config.max_rows,
                dockEdges: config.dock_edges,
                layout: config.layout, url: config.url, key: config.key,
                titleOf: function (slot) {
                    return slot.kind ? slot.title : titleOf(elements[slot.id], slot);
                },
                motherTitle: function (name) { return (left && left.motherTitle(name)) || motherTitles[name] || null; },
                mount: function (rec) {
                    if (left && left.mount(rec)) return;
                    // Une enveloppe : c'est elle, marges comprises, que mesure une brique `fit` —
                    // une section du volet comme une brique du centre.
                    var wrap = document.createElement('div');
                    if (!rec.slot.kind || rec.slot.zone === 'panel') {
                        wrap.className = 'wama-panel-body';
                        wrap.appendChild(elements[rec.slot.id]);
                        rec.body.appendChild(wrap);
                        return;
                    }
                    wrap.className = 'wama-centre-body';
                    if (headings[rec.slot.id]) wrap.appendChild(headings[rec.slot.id]);
                    wrap.appendChild(elements[rec.slot.id]);
                    rec.body.appendChild(wrap);
                },
                emit: function (name) { if (name === 'layout') syncTools(); },
            });
            layout.build();
            document.body.classList.add('wama-panel-arranged');
            // La brique suit sa section : masquée par la page — ou son onglet —, son panneau se retire.
            slots.forEach(function (slot) {
                var el = elements[slot.id], pane = panes[slot.id];
                var follow = function () {
                    layout.setShown(slot.id, shown(el) && (!pane || pane.classList.contains('active')));
                };
                follow();
                new MutationObserver(follow).observe(el, { attributes: true, attributeFilter: ['style', 'hidden'] });
                if (pane) new MutationObserver(follow).observe(pane, { attributes: true, attributeFilter: ['class'] });
            });
            if (left) left.follow(layout);
            syncTools();
        });
    }

    // ── Le cadenas : celui des CONTRÔLES DE PAGE de l'en-tête (2026-10-29), auquel le volet se
    // déclare — il vivait dans le titre du volet, qu'une disposition peut déplacer.
    function syncTools() {
        if (global.WamaPageControls) global.WamaPageControls.layoutChanged();
    }
    // (Quand il n'ouvrirait rien de plus que ce qu'on fait figé, la page n'a pas de cadenas.)
    if (global.WamaPageControls && arranging.open !== arranging.locked) {
        global.WamaPageControls.offerLayout({
            subject: subject,
            frozen: function () { return !layout || layout.frozen(); },
            setFrozen: function (on) {
                if (layout) { layout.setFrozen(on); return; }
                if (on) return;
                return arrange().then(function () { if (layout) layout.setFrozen(false); });
            },
            reset: function () { if (layout) layout.reset(); },
            // La palette des briques (2026-12-05) : sur une page d'app, elle REMET ce qu'on a retiré.
            palette: config.palette_url,
            // « Proposer » sa disposition comme interface par défaut de la page (2026-12-06).
            propose: config.propose || null,
            // « Par défaut » quand le défaut de la page est un agencement validé (2026-12-06).
            resetTo: config.reset_to || null,
            layout: function () { return layout; },
        });
    }

    // ── RETAILLER sans ouvrir le cadenas (2026-12-24, décision de Fabien) : sur une page jamais disposée,
    // les bords se tirent déjà — celui d'une section d'un volet, d'une brique du centre (`wama-edge-grip.js`),
    // la frontière d'un volet (`WamaPanels`). La page ne passe en briques qu'au premier bord TIRÉ : survolée,
    // elle reste celle d'avant.
    function loose() {
        if (layout) return [];
        var out = [];
        config.slots.forEach(function (slot) {
            if (slot.zone === 'panel') out.push({ id: slot.id, el: sectionOf(slot), sides: ['s'] });
            if (slot.zone !== 'left' || !explorer) return;
            var pieces = Array.prototype.filter.call(explorer.querySelectorAll('[data-wama-brick="' + slot.kind + '"]'),
                function (el) { return el.offsetHeight > 0; });
            if (pieces.length) out.push({ id: slot.id, el: pieces[pieces.length - 1], sides: ['s'] });
        });
        centreBricks().forEach(function (b) { out.push({ id: b.slot.id, el: b.el, sides: ['e', 'w'] }); });
        return out;
    }
    function offerEdges() {
        if (arranging.locked === 'none' || layout) return;
        if (global.WamaEdgeGrip) global.WamaEdgeGrip.offer({
            bricks: loose,
            prepare: arrange,
            resize: function (id, side, px) { if (layout) layout.resizeBy(id, side, px); },
        });
        if (global.WamaPanels) global.WamaPanels.follow({
            adjustable: function () { return true; },
            movable: function () { return false; },
            keep: function (side, px) {
                arrange().then(function () { if (layout) layout.resize(side + '_panel', { w: px, h: px }); }).catch(function (e) {
                    if (global.WamaApp) global.WamaApp.toast('Largeur non réglée : ' + (e && e.message || e), 'danger');
                });
            },
        });
    }

    // Une page déjà disposée par ce compte s'ouvre telle qu'il l'a laissée.
    function start() { if (config.arranged) arrange(); else offerEdges(); }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();

    global.WamaPanelLayout = { arrange: arrange, layout: function () { return layout; } };
})(window);
