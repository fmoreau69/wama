/**
 * Brique `surface_actions` — les gestes de la SURFACE elle-même (chantier SURFACES, 2026-10-10).
 *
 * Défaire / rétablir : les boutons portent les classes de l'historique COMMUN (`.wama-undo`,
 * `.wama-redo`) — `wama-history.js` les branche et les grise lui-même, comme dans le
 * transcriber et le studio ; Ctrl+Z / Ctrl+Maj+Z valent partout sur la page. Ce qui n'est pas encore
 * enregistré se défait d'abord, puis le dernier geste de la CARD (2026-12-10, `wama-surface.js`). Leurs
 * icônes sont celles de l'historique (`WamaTimeline.HISTORY_ICONS`), jamais celles du transport.
 * Enregistrer : le champ déclaré par la surface, validé par le serveur.
 * Appliquer : enregistre puis rejoue le process que la modification a périmé (`reruns`).
 *
 * La DISPOSITION (figer, modifier, « Disposition par défaut ») et l'AIDE (raccourcis des briques
 * montées, gestes) ne sont plus ici depuis le 2026-10-29 (décision de Fabien) : elles valent pour
 * toute la page et vivent dans l'en-tête (`wama-page-controls.js`), où une disposition ne peut
 * pas les égarer. Un lien y renvoie.
 */
(function (global) {
    'use strict';

    function esc(t) {
        var d = document.createElement('div'); d.textContent = t == null ? '' : t;
        return d.innerHTML;
    }

    // ── La LISTE des gestes de la card (décision 6 du 2026-12-08 : la brique « reçoit la LISTE des
    // gestes ») ─────────────────────────────────────────────────────────────────────────────────
    // L'historique UNIQUE de la card (`card_history.entries`, la route de l'historique) : chaque ligne
    // dit OÙ le geste a été fait (son lieu — aperçu, page d'édition, Direct, assistant — et sa cible, la
    // piste ou le champ, nommée comme on la voit) ; jamais une pile par brique (décision 2). Défaire et
    // rétablir passent par la même route que la ligne de temps et Ctrl+Z ; chaque changement est ANNONCÉ
    // (`wama:card-history`, `{url, from}`) pour que toute vue de la même card (la zone temporelle de
    // l'aperçu, cette liste ailleurs) se relise.
    var STATES = { done: '', undone: 'défait', frozen: 'figé' };
    var HISTORY_EVENT = 'wama:card-history';

    function when(iso) {
        var d = new Date(iso);
        return isNaN(d) ? '' : d.toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' });
    }

    /** L'icône et ce que fait un geste rangé, d'après les outils de la ligne de temps qui le font. */
    function gestureOf(name) {
        var tools = (global.WamaTimeline && global.WamaTimeline.EDIT_TOOLS) || [];
        for (var i = 0; i < tools.length; i++) if (tools[i][0] === name) return { icon: tools[i][1], said: tools[i][2] };
        return { icon: 'fa-pen', said: name || 'geste' };
    }

    /** Une ligne de l'historique — pure (testée en V8). */
    function entryHtml(entry) {
        var g = gestureOf(entry.gesture);
        var meta = [entry.place_label, entry.by, when(entry.at), STATES[entry.state] || ''].filter(Boolean);
        return '<li class="wama-gesture-row" data-state="' + esc(entry.state) + '" data-target="' + esc(entry.target) +
            '" title="' + esc(g.said) + '"><i class="fas ' + esc(g.icon) + '"></i>' +
            '<span class="wama-gesture-what"><b>' + esc(entry.target_label || entry.target) + '</b>' +
            '<small>' + esc(meta.join(' · ')) + '</small></span></li>';
    }

    /** Monte la liste des gestes dans `host`, lue à `url` ; rend `{reload}`. */
    function gestureList(host, url) {
        var list = document.createElement('ol');
        list.className = 'wama-gesture-list';
        host.appendChild(list);
        function reload() {
            if (!url) return Promise.resolve(null);
            return fetch(url, { credentials: 'same-origin' }).then(function (r) { return r.json(); })
                .then(function (d) {
                    var rows = (d && d.entries) || [];
                    list.innerHTML = rows.length ? rows.map(entryHtml).join('')
                        : '<li class="wama-gesture-empty">Aucun geste pour l’instant.</li>';
                    return d;
                }).catch(function () { list.innerHTML = '<li class="wama-gesture-empty">Historique illisible.</li>'; return null; });
        }
        // Un geste fait AILLEURS sur la même card (la zone temporelle, la page d'édition) : la liste se relit.
        document.addEventListener(HISTORY_EVENT, function (e) {
            if (e.detail && e.detail.url === url && e.detail.from !== host && host.isConnected) reload();
        });
        reload();
        return { reload: reload };
    }

    function announce(url, from) {
        document.dispatchEvent(new CustomEvent(HISTORY_EVENT, { detail: { url: url, from: from } }));
    }

    /** AU VOLET, pour la card qu'on y regarde (`wama-inspector.js`, `fillCardBricks`) : ce que le détail
     *  en dit (`history_views.history_panel`, `ctx.config.card`) — ↶ ↷ sur le dernier geste de la CARD
     *  (la même règle que Ctrl+Z), puis la liste. Ni Enregistrer, ni Appliquer : il n'y a pas de page qui
     *  édite. Défaire est à qui peut modifier la card (`editable`). */
    function mountForCard(body, ctx) {
        var icons = (global.WamaTimeline && global.WamaTimeline.HISTORY_ICONS) || {};
        var history = ctx.config.card, url = history.url;
        body.classList.add('wama-brick-actions');
        body.innerHTML = history.editable ?
            '<div class="wama-actions-row">' +
            '  <button type="button" class="btn btn-sm btn-outline-secondary" data-step="undo" title="Défaire le dernier geste de la card"><i class="fas ' + icons.undo + '"></i></button>' +
            '  <button type="button" class="btn btn-sm btn-outline-secondary" data-step="redo" title="Rétablir le dernier geste défait"><i class="fas ' + icons.redo + '"></i></button>' +
            '</div>' : '';
        var listing = gestureList(body, url);
        function sync(d) {
            if (!d) return;
            body.querySelectorAll('[data-step]').forEach(function (b) {
                var none = !(d[b.dataset.step] > 0);
                b.setAttribute('aria-disabled', none ? 'true' : 'false');
                b.classList.toggle('disabled', none);
            });
        }
        listing.reload().then(sync);
        document.addEventListener(HISTORY_EVENT, function (e) {
            if (e.detail && e.detail.url === url && e.detail.from !== body && body.isConnected) {
                fetch(url + '?limit=1', { credentials: 'same-origin' }).then(function (r) { return r.json(); }).then(sync);
            }
        });
        body.addEventListener('click', function (ev) {
            var b = ev.target.closest('[data-step]');
            var App = global.WamaApp;
            if (!b || b.getAttribute('aria-disabled') === 'true' || !App || !App.postSettings) return;
            App.postSettings(url, JSON.stringify({ action: b.dataset.step })).then(function (done) {
                if (!done) return;
                announce(url, body);
                listing.reload().then(sync);
            });
        });
        return {};
    }

    function mount(body, ctx) {
        if (ctx.config.card) return mountForCard(body, ctx);
        var icons = (global.WamaTimeline && global.WamaTimeline.HISTORY_ICONS) || {};
        var reruns = ctx.config.surface.reruns;
        // « Terminer » (2026-10-21, `Surface.finish`) : le geste final d'une correction — un
        // enregistrement marqué fini, dont le serveur tire les conséquences (`Surface.saved`).
        var finish = ctx.config.surface.finish;
        body.classList.add('wama-brick-actions');
        body.innerHTML =
            '<div class="wama-actions-row">' +
            '  <button type="button" class="btn btn-sm btn-outline-secondary wama-undo" title="Défaire le dernier geste"><i class="fas ' + icons.undo + '"></i></button>' +
            '  <button type="button" class="btn btn-sm btn-outline-secondary wama-redo" title="Rétablir le dernier geste défait"><i class="fas ' + icons.redo + '"></i></button>' +
            '  <button type="button" class="btn btn-sm btn-outline-primary" data-act="save" title="Enregistrer les corrections"><i class="fas fa-floppy-disk"></i> Enregistrer</button>' +
            '</div>' +
            (reruns ? '<button type="button" class="btn btn-sm btn-success w-100" data-act="apply" title="Enregistrer puis relancer « ' + reruns + ' »"><i class="fas fa-play"></i> Appliquer</button>' : '') +
            (finish ? '<button type="button" class="btn btn-sm btn-success w-100" data-act="finish" title="Marquer la correction comme terminée"><i class="fas fa-check-double"></i> ' + esc(finish) + '</button>' : '') +
            '<div class="wama-actions-layout">' +
            '  <button type="button" class="btn btn-sm btn-link text-secondary" data-act="help" title="Raccourcis clavier, disposition et gestes de cette page (?)"><i class="fas fa-circle-question"></i> Raccourcis et aide</button>' +
            '</div>';

        body.addEventListener('click', function (ev) {
            var b = ev.target.closest('[data-act]');
            if (!b) return;
            if (b.dataset.act === 'save') ctx.save();
            else if (b.dataset.act === 'apply') ctx.apply();
            else if (b.dataset.act === 'finish') ctx.finish();
            else if (b.dataset.act === 'help' && global.WamaPageControls) global.WamaPageControls.openHelp('keys');
        });

        function refresh() {
            var dirty = ctx.dirty();
            body.querySelectorAll('[data-act="save"]').forEach(function (b) {
                b.disabled = !ctx.canEdit || !dirty;
            });
            // « Appliquer » rejoue le process que le champ PRINCIPAL périme : un autre champ édité
            // (`ctx.target()`, la partition complète du composer) ne le nourrit pas (2026-10-22).
            var other = !!(ctx.target && ctx.target());
            body.querySelectorAll('[data-act="apply"], [data-act="finish"]').forEach(function (b) {
                b.disabled = !ctx.canEdit || (other && b.dataset.act === 'apply');
            });
            ctx.history.syncButtons();
        }
        refresh();
        // La liste des gestes de la card ÉDITÉE, sous les boutons (décision 6) : relue à chaque pas
        // de la page (`history`) et à chaque enregistrement (`saved`, un geste de plus), et annoncée
        // aux autres vues de la card.
        var listing = ctx.config.history_url ? gestureList(body, ctx.config.history_url) : null;
        if (listing) {
            ['history', 'saved'].forEach(function (name) {
                ctx.on(name, function () { listing.reload(); announce(ctx.config.history_url, body); });
            });
        }
        return { refresh: refresh };
    }

    global.WamaSurface.registerBrick('surface_actions', { title: 'Actions', mount: mount });
    // Pure, pour les gardes (V8).
    global.WamaSurfaceActions = { entryHtml: entryHtml, gestureOf: gestureOf };
})(window);
