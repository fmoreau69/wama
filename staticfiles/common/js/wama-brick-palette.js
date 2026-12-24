/**
 * wama-brick-palette.js — la PALETTE DES BRIQUES d'une page (2026-12-05, `WAMA_VOLETS §3-ter`,
 * marches ② et ③ ; Fabien, 2026-12-01 : « une fenêtre qui contient toutes les briques ; on drag&drop
 * une brique UI depuis la fenêtre pour l'ajouter dans une page de WAMA »).
 *
 * Un panneau ouvert avec la disposition (« Modifier la disposition », le cadenas de l'en-tête) et
 * refermé avec elle : figée, la page n'en porte rien. Il s'ouvre RANGÉ au bas du volet gauche, l'explorateur
 * au-dessus (replié, il en tient toute la place) — il ne recouvre aucun panneau ; saisi par son titre, il
 * FLOTTE où on le pose, et son bouton le range de nouveau. Il se ferme, se rouvre par le bouton
 * « Briques » du bandeau ; sa place et son état se gardent dans ce navigateur.
 *
 * Il ne tient AUCUNE liste : le serveur rend le registre des briques et ce que la page peut en porter
 * (`volet.palette`), la disposition dit ce que la page porte déjà ou a perdu (`layout.bricks()`,
 * `wama-brick-layout.js`). Quatre groupes s'en déduisent — retirées de la page, à ajouter, sur la
 * page, pas sur cette page (avec la raison du serveur). Une brique se pose d'un clic, ou d'un glisser
 * aux mêmes repères que les panneaux de la page (`layout.dragIn`).
 *
 * Marche ④ (2026-12-05) : elle s'ouvre aussi dans SA FENÊTRE (`WamaLayout.popup`, celle des
 * panneaux), qu'on pose à côté de la page — un clic y pose toujours une brique, et on la GLISSE
 * d'une fenêtre à l'autre : le glisser natif du navigateur, seul à traverser les fenêtres, arrive
 * sur les mêmes repères (`layout.dragIn`). « Remettre dans la page », ou la fenêtre fermée, la
 * ramène à sa place. Rien ne se garde : un navigateur n'ouvre une fenêtre qu'au geste.
 *
 * Chargé au premier besoin par les contrôles de page (`wama-page-controls.js`), qui le montent :
 *     WamaBrickPalette.show(provider);   // provider : ce que la page a donné à `offerLayout` —
 *                                        //   `palette` (l'adresse), `layout()`, `prepare(entry)`
 *     WamaBrickPalette.hide();
 *     WamaBrickPalette.toggle(provider); // le bouton du bandeau
 */
(function (global) {
    'use strict';

    var STORE = 'wama.palette';
    var EDGE = 8;                       // px gardés entre le panneau et les bords de la fenêtre

    var box = null, list = null, provider = null, entries = null, loading = '', busy = false;
    var windowed = null;                // la fenêtre où la palette est partie (marche ④)
    var carried = null;                 // la brique glissée depuis cette fenêtre vers la page

    function App() { return global.WamaApp || {}; }
    /** En deçà, la disposition n'a qu'une colonne et ne se garde pas : pas de palette. Le seuil est
     *  celui de la grille (`WamaBrickLayout.narrow`). */
    function narrow() { return (global.WamaBrickLayout || {}).narrow || 0; }
    function esc(t) { return App().escapeHtml ? App().escapeHtml(t == null ? '' : String(t)) : ''; }
    function kept() {
        try { return JSON.parse(localStorage.getItem(STORE) || '{}') || {}; } catch (e) { return {}; }
    }
    function keep(change) {
        try { localStorage.setItem(STORE, JSON.stringify(Object.assign(kept(), change))); }
        catch (e) { /* stockage indisponible : la palette reprend sa place de départ */ }
    }
    function say(text, kind) { if (App().toast) App().toast(text, kind || 'warning'); }

    /** Les quatre groupes, des deux sources et de rien d'autre. Pure (testée en V8) : `rows`, le
     *  registre vu par le serveur ; `onPage`, ce que la disposition porte. */
    function groups(rows, onPage) {
        var out = { back: [], add: [], here: [], not: [] };
        var byKey = {};
        (rows || []).forEach(function (row) { byKey[row.key] = row; });
        var known = {};
        (onPage || []).forEach(function (b) {
            // Une brique AJOUTÉE puis retirée se propose de nouveau à l'ajout, comme au départ.
            if (b.added && b.removed) return;
            known[b.brick] = true;
            var row = byKey[b.brick] || {};
            out[b.removed ? 'back' : 'here'].push({
                id: b.id, name: b.title || row.name || b.id, description: row.description || '',
                thumbnail: row.thumbnail || '', empty: !!b.empty, size: { w: b.w, h: b.h } });
        });
        (rows || []).forEach(function (row) {
            if (known[row.key]) return;
            var item = { id: row.add ? row.add.slot.id : '', name: row.name, description: row.description,
                         thumbnail: row.thumbnail, reason: row.reason, entry: row.add };
            if (row.add) item.size = { w: row.add.slot.w, h: row.add.slot.h };
            out[row.add ? 'add' : 'not'].push(item);
        });
        return out;
    }

    // ── Le panneau ────────────────────────────────────────────────────────────────────────────
    var LABEL = 'Briques';
    function build() {
        box = document.createElement('section');
        box.className = 'wama-palette';
        box.setAttribute('aria-label', 'Briques de la page');
        box.hidden = true;
        box.innerHTML =
            '<header class="wama-palette-head"><i class="fas fa-puzzle-piece"></i>' +
            '<span class="wama-palette-title">' + LABEL + '</span>' +
            '<button type="button" class="btn btn-xs" data-palette="window" title="Ouvrir dans sa fenêtre, ' +
            'à poser à côté de la page : on y glisse les briques vers la page">' +
            '<i class="fas fa-up-right-from-square"></i></button>' +
            '<button type="button" class="btn btn-xs" data-palette="dock" title="Ranger dans le volet gauche">' +
            '<i class="fas fa-table-columns"></i></button>' +
            '<button type="button" class="btn btn-xs" data-palette="close" title="Fermer la palette">' +
            '<i class="fas fa-xmark"></i></button></header>' +
            '<div class="wama-palette-list"></div>';
        list = box.querySelector('.wama-palette-list');
        document.body.appendChild(box);
        box.addEventListener('click', function (ev) {
            if (ev.target.closest('[data-palette="close"]')) { keep({ closed: true }); hide(); return; }
            if (ev.target.closest('[data-palette="dock"]')) { keep({ floating: false }); arrange(); return; }
            if (ev.target.closest('[data-palette="window"]')) { detach(); return; }
            var button = ev.target.closest('[data-palette="place"]');
            if (button) place(itemOf(button));
        });
        document.addEventListener('wama:bricks', render);
        global.addEventListener('resize', function () {
            if (box.hidden || windowed) return;
            if (global.innerWidth < narrow()) hide(); else if (kept().floating) settle();
        });
        global.addEventListener('wama:panel-edges', function () { if (!box.hidden && !windowed && !kept().floating) docked(true); });
        gestures();
        carry();
    }

    /** RANGÉE (le départ) : dans le volet gauche (`body` `wama-palette-docked`, qui fixe la marge commune de
     *  son côté, et `wama-palette-over`, le volet qui lui laisse son bas) ; FLOTTANTE : où on l'a posée. */
    function arrange() {
        if (windowed) return;
        var floating = !!kept().floating;
        box.classList.toggle('is-docked', !floating);
        docked(!floating && !box.hidden);
        if (floating) settle();
        else { box.style.left = ''; box.style.top = ''; }
        global.dispatchEvent(new Event('resize'));     // la page a changé de largeur
    }
    /** Rangée ou non. Son côté est celui du volet gauche ; s'il est en haut ou en bas, le
     *  côté qu'aucun volet ne tient (2026-12-24). */
    function docked(on) {
        var body = document.body, context = global.WamaPanelsContext;
        var left = context ? context.edgeOf('left') : 'left', right = context ? context.edgeOf('right') : 'right';
        var beside = left === 'left' || left === 'right', edge = beside ? left : right === 'left' ? 'right' : 'left';
        body.classList.toggle('wama-palette-docked', on);
        body.classList.toggle('wama-palette-over', on && beside);
        if (on) body.dataset.paletteEdge = edge;
        else delete body.dataset.paletteEdge;
        if (global.WamaPanels) global.WamaPanels.refresh();
    }
    /** Sa place, flottante : celle que ce navigateur a gardée ; toujours entière dans la fenêtre. */
    function settle(x, y) {
        var at = kept();
        var header = document.querySelector('.wama-header');
        var top = (header ? header.getBoundingClientRect().bottom : 0) + EDGE;
        if (x == null) { x = at.x == null ? EDGE : at.x; y = at.y == null ? top : at.y; }
        x = Math.max(EDGE, Math.min(x, global.innerWidth - box.offsetWidth - EDGE));
        y = Math.max(top, Math.min(y, Math.max(top, global.innerHeight - box.offsetHeight - EDGE)));
        box.style.left = x + 'px';
        box.style.top = y + 'px';
        return { x: x, y: y };
    }

    function itemHtml(item, kind) {
        var can = kind === 'back' || kind === 'add';
        var note = item.reason || (item.empty
            ? (kind === 'back' ? 'Se montrera quand elle aura quelque chose à montrer.' : 'Rien à montrer pour l’instant.')
            : '');
        return '<li class="wama-palette-item' + (can ? ' is-placeable' : '') + '"' +
            (can && windowed ? ' draggable="true"' : '') + ' data-kind="' + kind +
            '" data-id="' + esc(item.id) + '" title="' + esc(item.description) + '">' +
            (item.thumbnail ? '<img src="' + esc(item.thumbnail) + '" alt="" draggable="false" loading="lazy">'
                            : '<span class="wama-palette-noshot"><i class="fas fa-puzzle-piece"></i></span>') +
            '<span class="wama-palette-text"><b>' + esc(item.name) + '</b>' +
            '<small>' + esc(note || item.description) + '</small></span>' +
            (can ? '<button type="button" class="btn btn-xs btn-outline-primary" data-palette="place" aria-label="' +
                   esc((kind === 'back' ? 'Remettre « ' : 'Ajouter « ') + item.name + ' » sur la page') + '" title="' +
                   (kind === 'back' ? 'Remettre sur la page' : 'Ajouter à la page') + '">' +
                   '<i class="fas fa-plus"></i></button>' : '') + '</li>';
    }

    var shown = null;                   // les groupes affichés : le clic et le glisser y relisent leur brique
    var folded = { here: true, not: true };
    function render() {
        if (!box || box.hidden || !provider) return;
        var layout = provider.layout && provider.layout();
        if (!layout) return;
        if (!entries) {
            list.innerHTML = '<p class="wama-palette-empty">' + esc(loading || 'Chargement…') + '</p>';
            return;
        }
        list.querySelectorAll('details').forEach(function (d) { folded[d.dataset.group] = !d.open; });
        var top = list.scrollTop;
        shown = groups(entries, layout.bricks());
        var html = '';
        [['back', 'Retirées de la page'], ['add', 'À ajouter']].forEach(function (g) {
            if (shown[g[0]].length) html += '<h6>' + g[1] + '</h6><ul>' +
                shown[g[0]].map(function (item) { return itemHtml(item, g[0]); }).join('') + '</ul>';
        });
        if (!html) {
            html = '<p class="wama-palette-empty">Cette page porte toutes les briques qu’elle peut recevoir. ' +
                'La croix du titre d’un panneau l’en retire : il se retrouvera ici.</p>';
        }
        [['here', 'Sur la page'], ['not', 'Pas sur cette page']].forEach(function (g) {
            if (shown[g[0]].length) html += '<details data-group="' + g[0] + '"' + (folded[g[0]] ? '' : ' open') +
                '><summary>' + g[1] + ' (' + shown[g[0]].length + ')</summary><ul>' +
                shown[g[0]].map(function (item) { return itemHtml(item, g[0]); }).join('') + '</ul></details>';
        });
        list.innerHTML = html;
        list.scrollTop = top;
    }

    function itemOf(el) {
        var li = el.closest('.wama-palette-item.is-placeable');
        if (!li || !shown) return null;
        var found = shown[li.dataset.kind].filter(function (item) { return item.id === li.dataset.id; })[0];
        return found ? Object.assign({ kind: li.dataset.kind }, found) : null;
    }

    // ── Poser ─────────────────────────────────────────────────────────────────────────────────
    /** Ce que la page doit charger avant de porter cette brique — rien pour une brique retirée, qui
     *  n'a jamais quitté la page (elle y est garée). */
    function prepared(item) {
        return item.entry && provider.prepare ? provider.prepare(item.entry) : Promise.resolve();
    }
    function bring(item) {
        var layout = provider.layout();
        // Une copie : la disposition garde et déplace l'emplacement qu'on lui donne.
        return item.entry ? layout.add(Object.assign({}, item.entry.slot)) : layout.putBack(item.id);
    }
    function failed(item, e) {
        console.error('[palette] « ' + item.name + ' » non posée', e);
        say('« ' + item.name + ' » n’a pas pu être posée : ' + ((e && e.message) || e), 'danger');
    }
    function place(item) {
        if (!item || busy) return;
        busy = true;
        prepared(item).then(function () { if (bring(item)) locate(item.id); })
            .catch(function (e) { failed(item, e); })
            .then(function () { busy = false; });
    }
    /** Mène l'œil à la brique posée : elle peut être au bas de la page. */
    function locate(id) {
        var el = provider.layout().elementOf(id);
        if (!el || !el.offsetParent) return;
        el.scrollIntoView({ block: 'nearest' });
        // La durée est celle de l'animation (`wama-page-controls.css`) : la classe part à sa fin.
        el.classList.remove('wama-brick-placed');
        void el.offsetWidth;                            // relancer l'animation si elle jouait déjà
        el.classList.add('wama-brick-placed');
        el.addEventListener('animationend', function done(ev) {
            if (ev.animationName !== 'wama-brick-placed') return;   // celle d'un élément du panneau
            el.removeEventListener('animationend', done);
            el.classList.remove('wama-brick-placed');
        });
    }

    function gestures() {
        var Gestures = global.WamaGestures;
        if (!Gestures) return;
        // Déplacer la palette : par son titre.
        Gestures.track(box.querySelector('.wama-palette-head'), {
            threshold: 3,
            start: function (ev) {
                if (windowed || ev.target.closest('button')) return false;
                var r = box.getBoundingClientRect();
                return { x: r.left, y: r.top, docked: !kept().floating };
            },
            move: function (ev, c, d) {
                if (c.docked) {                   // saisie rangée : elle se détache et flotte
                    c.docked = false;
                    keep({ floating: true, x: c.x, y: c.y });
                    arrange();
                }
                c.at = settle(c.x + d.dx, c.y + d.dy);
            },
            end: function (ev, c) { if (c.at) keep(c.at); },
        });
        // Glisser une brique vers la page : au doigt, la liste défile — le bouton + la pose.
        Gestures.track(list, {
            touchAction: false, threshold: 6,
            start: function (ev) {
                if (windowed || busy || ev.pointerType === 'touch' || ev.target.closest('button, summary')) return false;
                var item = itemOf(ev.target);
                return item ? { item: item } : false;
            },
            move: function (ev, c) {
                if (!c.drag) {
                    c.drag = provider.layout().dragIn(c.item.id, c.item.name, c.item.size);
                    if (!c.drag) return;
                    c.ready = prepared(c.item);
                    c.ready.catch(function () { /* dit au lâcher */ });
                    box.classList.add('is-dragging');
                }
                c.drag.move(ev.clientX, ev.clientY);
            },
            end: function (ev, c, how) {
                box.classList.remove('is-dragging');
                if (!c.drag) return;
                if (how.cancelled) { c.drag.cancel(); return; }
                busy = true;
                c.ready.then(function () {
                    if (c.drag.end(function () { return bring(c.item); })) locate(c.item.id);
                }).catch(function (e) { c.drag.cancel(); failed(c.item, e); })
                    .then(function () { busy = false; });
            },
        });
    }

    /** D'une fenêtre à l'autre (marche ④) : la brique saisie dans la fenêtre de la palette
     *  (`dragstart`, qui ne porte que son identifiant), suivie sur la page (`dragover`, aux mêmes
     *  repères que le glisser au pointeur), posée au lâcher (`drop`) ; un glisser abandonné ne pose
     *  rien. Les deux écoutes vivent dans CE module : la fenêtre ne fait que porter la liste. */
    function carry() {
        list.addEventListener('dragstart', function (ev) {
            var item = windowed && !busy ? itemOf(ev.target) : null;
            if (!item) { ev.preventDefault(); return; }
            carried = { item: item };
            ev.dataTransfer.effectAllowed = 'copy';
            // Un glisser natif doit porter une donnée pour partir (Firefox) ; la brique, elle, est
            // tenue par ce module.
            try { ev.dataTransfer.setData('text/plain', item.id); } catch (e) { /* refusé */ }
        });
        list.addEventListener('dragend', function () {
            if (carried && carried.drag) carried.drag.cancel();
            carried = null;
        });
        // Écoutées à la CAPTURE et arrêtées là : une zone de dépôt de FICHIERS de la page ne
        // s'allume pas sous une brique, et ne la prend pas. Une page qui ne peut pas la recevoir
        // (disposition figée, ou étroite) ne l'accepte pas : le pointeur le dit, rien n'est retenté.
        function over(ev) {
            if (!carried) return;
            ev.stopPropagation();
            if (!carried.drag && !carried.refused) {
                carried.drag = provider.layout().dragIn(carried.item.id, carried.item.name, carried.item.size);
                if (!carried.drag) { carried.refused = true; return; }
                carried.ready = prepared(carried.item);
                carried.ready.catch(function () { /* dit au lâcher */ });
            }
            if (!carried.drag) return;
            ev.preventDefault();
            ev.dataTransfer.dropEffect = 'copy';
            carried.drag.move(ev.clientX, ev.clientY);
        }
        document.addEventListener('dragenter', over, true);
        document.addEventListener('dragover', over, true);
        document.addEventListener('drop', function (ev) {
            if (!carried) return;
            ev.stopPropagation();
            ev.preventDefault();
            var c = carried;
            carried = null;
            if (!c.drag) return;
            busy = true;
            c.ready.then(function () {
                if (c.drag.end(function () { return bring(c.item); })) locate(c.item.id);
            }).catch(function (e) { c.drag.cancel(); failed(c.item, e); })
                .then(function () { busy = false; });
        }, true);
    }

    /** Dans SA fenêtre (marche ④), par le geste des panneaux (`WamaLayout.popup`) — la page
     *  reprend sa largeur ; la fenêtre fermée (« Remettre dans la page », ou sa croix) la ramène. */
    function detach() {
        var Layout = global.WamaLayout;
        if (windowed || !Layout || !Layout.popup) return;
        // Sa taille dans la page, comme un panneau qui part (`openWindow`) ; la barre de la fenêtre
        // porte son nom, d'où son titre effacé là-bas.
        var r = box.getBoundingClientRect();
        var opened = Layout.popup('wama-brick-palette', LABEL, Math.max(300, Math.round(r.width)),
                                  Math.max(420, Math.round(r.height) + 40));
        if (!opened) return;
        windowed = opened.win;
        box.classList.remove('is-docked');
        box.classList.add('is-windowed');
        box.style.left = ''; box.style.top = '';
        opened.carry(box, reattach);
        docked(false);
        global.dispatchEvent(new Event('resize'));
        render();
    }
    function reattach() {
        if (!windowed) return;
        var win = windowed;
        windowed = null;
        box.classList.remove('is-windowed');
        document.body.appendChild(box);
        arrange();
        render();
        try { if (!win.closed) win.close(); } catch (e) { /* déjà fermée */ }
    }

    // ── Ouvrir, fermer ────────────────────────────────────────────────────────────────────────
    function load() {
        if (entries || !provider.palette) return;
        loading = '';
        fetch(provider.palette, { credentials: 'same-origin' }).then(App().jsonOrExplain)
            .then(function (data) {
                if (data.error) throw new Error(data.error);
                entries = data.bricks || [];
                render();
            })
            .catch(function (e) { loading = 'Palette indisponible : ' + e.message; render(); });
    }
    function open(with_) {
        provider = with_;
        if (!box) build();
        box.hidden = false;
        render();
        arrange();
        load();
    }
    function hide() {
        if (!box || box.hidden) return;
        box.hidden = true;
        if (windowed) { reattach(); return; }      // revenue cachée : la page ne bouge qu'une fois
        if (document.body.classList.contains('wama-palette-docked')) {
            docked(false);
            global.dispatchEvent(new Event('resize'));
        }
    }

    global.WamaBrickPalette = {
        /** La disposition s'ouvre : la palette aussi, sauf si on l'avait fermée. */
        show: function (with_) { if (!kept().closed) open(with_); },
        hide: hide,
        toggle: function (with_) {
            var on = !box || box.hidden;
            keep({ closed: !on });
            if (on) open(with_); else hide();
        },
        groups: groups,
        /** La fenêtre où elle est partie, ou null (les scénarios du navigateur la lisent). */
        windowed: function () { return windowed; },
    };
})(window);
