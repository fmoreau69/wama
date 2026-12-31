/**
 * Brique `card_history` — l'HISTORIQUE de la card (ex-`surface_actions`, « Actions de la surface »,
 * renommée le 2026-12-21 : Fabien, « les actions correspondent aux boutons d'actions des cards […]
 * rien à voir avec l'historique des gestes utilisateur »).
 *
 * Ce qu'elle porte, et rien d'autre (`WAMA_COLLABORATION §7.0bis`, décision 6 et ses suites) :
 *   • la LISTE des gestes de la card — l'historique UNIQUE (`card_history.entries`), chaque ligne dit
 *     OÙ le geste a été fait (son lieu, sa cible nommée comme on la voit), qui, quand, son état ;
 *   • ↶ ↷ sur le dernier geste de la card (la règle de Ctrl+Z), et « ⋯ » : par 5, tout ;
 *   • le CLIC SUR UNE LIGNE — le fonctionnement habituel des historiques des logiciels audiovisuels
 *     (Fabien, 2026-12-21) : la card revient à l'état juste APRÈS ce geste (les gestes faits après se
 *     défont, les défaits jusqu'à lui se rétablissent ; `card_history.go_to`).
 * Ce qui en est SORTI le 2026-12-21 : « Enregistrer » (chaque geste part en base de lui-même,
 * `wama-surface.js`), « Appliquer » (le ▶ du process périmé) et « Terminer » (la BARRE de la page,
 * `pageActions`), « Raccourcis et aide » (l'en-tête, `wama-page-controls.js`).
 *
 * Sur une page d'édition, ↶ ↷ portent les classes de l'historique COMMUN (`.wama-undo`, `.wama-redo`) :
 * `wama-history.js` les branche, ce qui part encore en base passe d'abord, puis le dernier geste de la
 * CARD (`beyond`) ; les autres pas passent par `ctx.historyStep`, qui relit la valeur éditée. Au VOLET,
 * pour la card qu'on y regarde, la même brique va droit à la route de l'historique. Chaque pas est
 * ANNONCÉ (`wama:card-history`, `{url, from}`) : toute vue de la même card se relit. Icônes : celles
 * de l'historique (`WamaTimeline.HISTORY_ICONS`), jamais celles du transport.
 */
(function (global) {
    'use strict';

    function esc(t) {
        return String(t == null ? '' : t).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }

    var STATES = { done: '', undone: 'défait', frozen: 'figé' };
    var HISTORY_EVENT = 'wama:card-history';

    // Les icônes et la règle du « ⋯ » sont celles de la ligne de temps (`requires` de la brique).
    var Timeline = global.WamaTimeline;

    function when(iso) {
        var d = new Date(iso);
        return isNaN(d) ? '' : d.toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' });
    }

    /** L'icône et ce que fait un geste rangé, d'après les outils de la ligne de temps qui le font. */
    function gestureOf(name) {
        if (name === 'set') return { icon: 'fa-sliders', said: 'réglage changé' };
        var tools = Timeline.EDIT_TOOLS || [];
        for (var i = 0; i < tools.length; i++) if (tools[i][0] === name) return { icon: tools[i][1], said: tools[i][2] };
        return { icon: 'fa-pen', said: name || 'geste' };
    }

    /** Le geste de la liste qui porte l'état PRÉSENT de la card : le plus récent qui est fait (ou
     *  figé). `rows` : du plus récent au plus ancien, comme la route les rend — pure (V8). */
    function currentSeq(rows) {
        for (var i = 0; i < (rows || []).length; i++) if (rows[i].state !== 'undone') return rows[i].seq;
        return null;
    }

    /** Une ligne de l'historique — pure (testée en V8). `clickable` : à qui peut modifier la card. */
    function entryHtml(entry, clickable, current) {
        var g = gestureOf(entry.gesture);
        var meta = [entry.place_label, entry.by, when(entry.at), STATES[entry.state] || ''].filter(Boolean);
        var title = clickable ? 'Revenir à l’état juste après ce geste' : g.said;
        if (entry.said) title = entry.said + ' — ' + title;      // un réglage : avant → après (2026-12-27)
        return '<li class="wama-gesture-row" data-state="' + esc(entry.state) + '" data-target="' + esc(entry.target) +
            '" data-seq="' + esc(entry.seq) + '"' + (clickable ? ' role="button" tabindex="0"' : '') +
            (current ? ' data-current="1"' : '') + ' title="' + esc(title) + '"><i class="fas ' + esc(g.icon) + '"></i>' +
            '<span class="wama-gesture-what"><b>' + esc(entry.target_label || entry.target) + '</b>' +
            (entry.said ? '<span class="wama-gesture-said">' + esc(entry.said) + '</span>' : '') +
            '<small>' + (entry.author ? '<i class="wama-author-dot" data-by="' + esc(entry.author) + '"></i>' : '') + esc(meta.join(' · ')) + '</small></span></li>';
    }

    /** Ce qu'un pas abouti dit encore (`warning` : un clic sur une ligne fait à moitié, `card_history.go_to`). */
    function warnOf(answer) {
        var App = global.WamaApp;
        if (answer && answer.warning && App && App.toast) App.toast(answer.warning, 'warning');
    }

    function announce(url, from) {
        document.dispatchEvent(new CustomEvent(HISTORY_EVENT, { detail: { url: url, from: from } }));
    }

    /** Les entrées du menu « ⋯ » d'après les comptes de la card (`{undo, redo}`) : la règle du « ⋯ »
     *  d'une piste (`WamaTimeline.historySteps`), chaque pas dit comme la route le prend. Pure (V8). */
    function moreEntries(said) {
        return Timeline.historySteps(said).map(function (one) {
            return { payload: one.every ? { action: one.action, every: true } : { action: one.action, count: one.count },
                     icon: one.icon, label: one.label };
        });
    }

    /**
     * Monte la brique dans `body`. `opts` :
     *   url       la route de l'historique de la card ;
     *   editable  à qui peut modifier la card (↶ ↷ ⋯ et le clic sur une ligne) ;
     *   page      vrai sur une page d'édition (↶ ↷ par l'historique commun de la page) ;
     *   step      `fn(payload)` → promesse de vrai : UN pas (`{action, count?, every?}`, `{action: to, seq}`).
     */
    function build(body, opts) {
        var ic = Timeline.HISTORY_ICONS, said = { undo: 0, redo: 0 };
        body.classList.add('wama-brick-history');
        body.innerHTML = opts.editable ?
            '<div class="wama-history-row">' +
            '  <button type="button" class="btn btn-sm btn-outline-secondary' + (opts.page ? ' wama-undo' : '') +
            '" data-step="undo" title="Défaire le dernier geste de la card"><i class="fas ' + ic.undo + '"></i></button>' +
            '  <button type="button" class="btn btn-sm btn-outline-secondary' + (opts.page ? ' wama-redo' : '') +
            '" data-step="redo" title="Rétablir le dernier geste défait"><i class="fas ' + ic.redo + '"></i></button>' +
            '  <button type="button" class="btn btn-sm btn-outline-secondary" data-more="1" title="Défaire ou rétablir plusieurs gestes">⋯</button>' +
            '</div>' : '';
        var list = document.createElement('ol');
        list.className = 'wama-gesture-list';
        body.appendChild(list);

        function sync(d) {
            if (!d) return;
            said = { undo: d.undo || 0, redo: d.redo || 0 };
            // Sur une page d'édition, ↶ ↷ sont tenus par l'historique de la page (`wama-history.js`).
            if (!opts.page) body.querySelectorAll('[data-step]').forEach(function (b) {
                var none = !(said[b.dataset.step] > 0);
                b.setAttribute('aria-disabled', none ? 'true' : 'false');
                b.classList.toggle('disabled', none);
            });
            var more = body.querySelector('[data-more]');
            if (more) more.disabled = !moreEntries(said).length;
        }
        function reload() {
            if (!opts.url) return Promise.resolve(null);
            return fetch(opts.url, { credentials: 'same-origin' }).then(function (r) { return r.json(); })
                .then(function (d) {
                    var rows = (d && d.entries) || [], now = currentSeq(rows);
                    list.innerHTML = rows.length
                        ? rows.map(function (e) { return entryHtml(e, !!opts.editable, e.seq === now); }).join('')
                        : '<li class="wama-gesture-empty">Aucun geste pour l’instant.</li>';
                    sync(d);
                    return d;
                }).catch(function () { list.innerHTML = '<li class="wama-gesture-empty">Historique illisible.</li>'; return null; });
        }
        function stepped(payload) {
            return Promise.resolve(opts.step(payload)).then(function (done) {
                if (!done) return false;
                // Sur la page, le pas fait émettre `history`, qui relit et annonce déjà (`mount`).
                if (opts.page) return true;
                announce(opts.url, body);
                return reload().then(function () { return true; });
            });
        }

        body.addEventListener('click', function (ev) {
            if (!opts.editable) return;
            var b = ev.target.closest('[data-step]');
            if (b && !opts.page && b.getAttribute('aria-disabled') !== 'true') { stepped({ action: b.dataset.step }); return; }
            var more = ev.target.closest('[data-more]');
            if (more) {
                var entries = moreEntries(said).map(function (one) {
                    return { icone: 'fas ' + one.icon, libelle: one.label, agir: function () { stepped(one.payload); } };
                });
                var r = more.getBoundingClientRect();
                if (global.WamaCardMenu && entries.length) global.WamaCardMenu.ouvrir(r.left, r.bottom + 4, entries, 'Historique');
                return;
            }
            var row = ev.target.closest('.wama-gesture-row[data-seq]');
            if (row && !row.hasAttribute('data-current')) stepped({ action: 'to', seq: Number(row.dataset.seq) });
        });
        list.addEventListener('keydown', function (ev) {
            var row = ev.target.closest('.wama-gesture-row[data-seq][role="button"]');
            if (row && (ev.key === 'Enter' || ev.key === ' ')) { ev.preventDefault(); row.click(); }
        });
        // Un geste fait AILLEURS sur la même card (la zone temporelle, la page d'édition) : la liste se relit.
        // Un corps retiré (le volet remonte la brique pour une autre card) se retire de l'écoute.
        document.addEventListener(HISTORY_EVENT, function heard(e) {
            if (!body.isConnected) { document.removeEventListener(HISTORY_EVENT, heard); return; }
            if (e.detail && e.detail.url === opts.url && e.detail.from !== body) reload();
        });
        reload();
        return { reload: reload };
    }

    /** AU VOLET, pour la card qu'on y regarde (`wama-inspector.js`, `fillCardBricks`) : ce que le détail
     *  en dit (`history_views.history_panel`, `ctx.config.card`). */
    function mountForCard(body, ctx) {
        var history = ctx.config.card, url = history.url;
        build(body, { url: url, editable: !!history.editable, page: false, step: function (payload) {
            var App = global.WamaApp;
            return App && App.stepHistory ? App.stepHistory(url, payload, warnOf) : false;
        } });
        return {};
    }

    function mount(body, ctx) {
        if (ctx.config.card) return mountForCard(body, ctx);
        var url = ctx.config.history_url || '';
        var brick = build(body, { url: url, editable: !!ctx.canEdit && !!url, page: true,
                                  step: function (payload) { return ctx.historyStep(payload, warnOf); } });
        ctx.history.syncButtons();
        // Relue à chaque pas de la page (`history`) et à chaque geste de plus (`saved`, le texte ; `gesture`, un réglage),
        // et annoncée aux autres vues de la card.
        ['history', 'saved', 'gesture'].forEach(function (name) {
            ctx.on(name, function () { brick.reload(); announce(url, body); });
        });
        return { refresh: function () { ctx.history.syncButtons(); } };
    }

    global.WamaSurface.registerBrick('card_history', { title: 'Historique', mount: mount });
    // Pures, pour les gardes (V8).
    global.WamaCardHistory = { entryHtml: entryHtml, gestureOf: gestureOf, currentSeq: currentSeq,
                               moreEntries: moreEntries };
})(window);
