/**
 * wama-brick-palette.js — la PALETTE DES BRIQUES d'une page (2026-12-05, `WAMA_VOLETS §3-ter`,
 * marches ② et ③ ; Fabien, 2026-12-01 : « une fenêtre qui contient toutes les briques ; on drag&drop
 * une brique UI depuis la fenêtre pour l'ajouter dans une page de WAMA »).
 *
 * Elle est une BRIQUE de la page depuis le 2026-12-25 (accord de Fabien : « une vraie brique, en onglet
 * avec l'explorateur par défaut et déplaçable ») : montée comme les autres dans `[data-wama-brick]` du
 * volet gauche (`WamaLayout.explorerBricks`), elle se met ailleurs, s'imbrique, s'épingle, s'ouvre dans sa
 * fenêtre et se ferme par les gestes de toutes. Elle n'a quelque chose à montrer que disposition modifiable
 * (le cadenas de l'en-tête) : figée, la page n'en porte rien. Le bouton « Briques » du bandeau l'amène au
 * premier plan, la remet si on l'avait retirée, et rend l'explorateur quand elle y est déjà.
 * Elle peut aussi FLOTTER au-dessus de la page (décision du 2026-12-01) : sa place et cet état se gardent
 * dans ce navigateur. C'est sa seule forme sur une page sans explorateur en briques.
 *
 * Il ne tient AUCUNE liste : le serveur rend le registre des briques et ce que la page peut en porter
 * (`volet.palette`), la disposition dit ce que la page porte déjà ou a perdu (`layout.bricks()`,
 * `wama-brick-layout.js`). Quatre groupes s'en déduisent — retirées de la page, à ajouter, sur la
 * page, pas sur cette page (avec la raison du serveur). Une brique se pose d'un clic, ou d'un glisser
 * aux mêmes repères que les panneaux de la page (`layout.dragIn`).
 *
 * Dans sa fenêtre (marche ④, 2026-12-05 ; celle de toute brique), un clic pose toujours une brique, et on
 * la GLISSE d'une fenêtre à l'autre : le glisser natif du navigateur, seul à traverser les fenêtres, arrive
 * sur les mêmes repères (`layout.dragIn`).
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
    var BRICK = 'brick_palette';        // la sienne au registre (`surfaces.PALETTE_BRICK`)
    var EDGE = 8;                       // px gardés entre la palette flottante et les bords de la fenêtre

    var box = null, list = null, provider = null, entries = null, loading = '', busy = false, opened = false;
    var carried = null;                 // la brique glissée depuis sa fenêtre vers la page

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

    // ── Où elle est ───────────────────────────────────────────────────────────────────────────
    function layoutNow() { return (provider && provider.layout && provider.layout()) || null; }
    /** Sa brique telle que la page la porte ({removed…}), null si elle n'en a pas. */
    function own() {
        var layout = layoutNow();
        return (layout && layout.bricks().filter(function (b) { return b.id === BRICK; })[0]) || null;
    }
    /** La fenêtre où sa brique est partie, null si elle est dans la page. */
    function windowed() {
        var doc = box && box.ownerDocument;
        return doc && doc !== document ? doc.defaultView : null;
    }
    function floats() { return !host || !own() || !!kept().floating; }
    /** Le volet dont elle est un onglet : `{id, side}`, null ailleurs. */
    function volet() {
        var region = box.closest('.wama-side-region'), id = region && region.dataset.edge;
        return id ? { id: id, side: global.WamaLayout.SIDE_PANELS[id] } : null;
    }

    var host = null;                    // la pièce du volet gauche que sa brique porte
    function build() {
        box = document.createElement('section');
        box.className = 'wama-palette';
        box.setAttribute('aria-label', 'Briques de la page');
        box.innerHTML =
            '<header class="wama-palette-head"><i class="fas fa-puzzle-piece"></i>' +
            '<span class="wama-palette-title">Briques</span>' +
            '<button type="button" class="btn btn-xs" data-palette="float" title="Faire flotter au-dessus de la page">' +
            '<i class="fas fa-window-restore"></i></button>' +
            '<button type="button" class="btn btn-xs" data-palette="dock" title="Remettre à sa place dans la page">' +
            '<i class="fas fa-table-columns"></i></button>' +
            '<button type="button" class="btn btn-xs" data-palette="close" title="Fermer la palette">' +
            '<i class="fas fa-xmark"></i></button></header>' +
            '<div class="wama-palette-list"></div>';
        list = box.querySelector('.wama-palette-list');
        host = document.querySelector('[data-wama-brick="' + BRICK + '"]');
        box.addEventListener('click', function (ev) {
            if (ev.target.closest('[data-palette="close"]')) { keep({ closed: true }); hide(); return; }
            if (ev.target.closest('[data-palette="float"]')) { keep({ floating: true, closed: false }); settleIn(); return; }
            if (ev.target.closest('[data-palette="dock"]')) { keep({ floating: false }); settleIn(); bringForward(); return; }
            var button = ev.target.closest('[data-palette="place"]');
            if (button) place(itemOf(button));
        });
        document.addEventListener('wama:bricks', render);
        global.addEventListener('resize', function () {
            if (!opened) return;
            if (global.innerWidth < narrow()) hide(); else if (floats()) settle();
        });
        gestures();
        carry();
    }

    /** La met où elle est : flottante, sur la page ; sinon dans sa brique, qui se montre dès qu'elle a
     *  quelque chose à montrer (`hidden`, que suit `explorerBricks`). */
    function settleIn() {
        var over = floats();
        if (over && windowed()) layoutNow().closeWindow(BRICK);
        box.classList.toggle('is-floating', over);
        box.querySelector('[data-palette="dock"]').hidden = !own();
        if (host) host.hidden = over || !opened;
        box.hidden = !opened;
        if (over) { if (box.parentNode !== document.body) document.body.appendChild(box); settle(); return; }
        box.style.left = ''; box.style.top = '';
        if (box.parentNode !== host) host.appendChild(box);
    }
    /** La montre : remise si on l'avait retirée, son onglet au premier plan, son volet déplié ; ailleurs dans la
     *  page, on y mène l'œil. */
    function bringForward() {
        var layout = layoutNow();
        if (own().removed) layout.putBack(BRICK);
        layout.setShown(BRICK, true);              // sans attendre l'observateur de sa pièce
        layout.showTab(BRICK);
        var at = volet();
        if (!at) { locate(BRICK); return; }
        if (global.WamaPanels.isCollapsed(at.side)) global.WamaPanels.setCollapsed(at.side, false);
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
            (can && windowed() ? ' draggable="true"' : '') + ' data-kind="' + kind +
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
        if (!box || !opened) return;
        var layout = layoutNow();
        if (!layout) return;
        if (!entries) {
            list.innerHTML = '<p class="wama-palette-empty">' + esc(loading || 'Chargement…') + '</p>';
            return;
        }
        list.querySelectorAll('details').forEach(function (d) { folded[d.dataset.group] = !d.open; });
        var top = list.scrollTop;
        shown = groups(entries, layout.bricks().filter(function (b) { return b.id !== BRICK; }));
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
        // Flottante, elle se déplace par son titre ; dans la page, comme toute brique.
        Gestures.track(box.querySelector('.wama-palette-head'), {
            threshold: 3,
            start: function (ev) {
                if (!floats() || ev.target.closest('button')) return false;
                var r = box.getBoundingClientRect();
                return { x: r.left, y: r.top };
            },
            move: function (ev, c, d) { c.at = settle(c.x + d.dx, c.y + d.dy); },
            end: function (ev, c) { if (c.at) keep(c.at); },
        });
        // Glisser une brique vers la page : au doigt, la liste défile — le bouton + la pose.
        Gestures.track(list, {
            touchAction: false, threshold: 6,
            start: function (ev) {
                if (windowed() || busy || ev.pointerType === 'touch' || ev.target.closest('button, summary')) return false;
                var item = itemOf(ev.target);
                return item ? { item: item } : false;
            },
            move: function (ev, c) {
                if (!c.drag) {
                    // Dans la page, la brique qu'on relâche sur la palette d'où elle vient ne se pose pas ;
                    // flottante, la palette s'efface : on vise ce qu'elle couvre.
                    c.drag = provider.layout().dragIn(c.item.id, c.item.name, c.item.size, floats() ? null
                        : function () { return box.getBoundingClientRect(); });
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

    /** D'une fenêtre à l'autre (marche ④) : la brique saisie dans la palette partie dans sa fenêtre
     *  (`dragstart`, qui ne porte que son identifiant), suivie sur la page (`dragover`, aux mêmes
     *  repères que le glisser au pointeur), posée au lâcher (`drop`) ; un glisser abandonné ne pose
     *  rien. Les deux écoutes vivent dans CE module : la fenêtre ne fait que porter la liste. */
    function carry() {
        list.addEventListener('dragstart', function (ev) {
            var item = windowed() && !busy ? itemOf(ev.target) : null;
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
        if (floats() && kept().closed) return;
        opened = true;
        settleIn();
        render();
        load();
    }
    /** La disposition se fige (ou la page devient étroite) : sa fenêtre se ferme, sa brique n'a plus rien à
     *  montrer. */
    function hide() {
        if (!opened) return;
        opened = false;
        if (windowed()) layoutNow().closeWindow(BRICK);
        if (host) host.hidden = true;
        box.hidden = true;
    }

    global.WamaBrickPalette = {
        /** La disposition s'ouvre : la palette aussi (flottante, sauf si on l'avait fermée). */
        show: open,
        hide: hide,
        /** Le bouton du bandeau. */
        toggle: function (with_) {
            provider = with_;
            if (!box) build();
            if (floats()) {
                keep({ closed: opened });
                if (opened) hide(); else open(with_);
                return;
            }
            open(with_);
            var at = volet();
            if (at && box.offsetHeight && !global.WamaPanels.isCollapsed(at.side)) layoutNow().showTab(at.id);
            else bringForward();
        },
        groups: groups,
        /** La fenêtre où elle est partie, ou null (les scénarios du navigateur la lisent). */
        windowed: windowed,
    };
})(window);
