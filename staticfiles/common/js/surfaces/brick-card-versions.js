/**
 * Brique `card_versions` — les VERSIONS gardées de la card (chantier SURFACES, 2026-10-13 ; marche
 * 8a, `WAMA_COLLABORATION §7.2` restes 2-3, 1ʳᵉ surface : le fond du Writer). Nommée
 * `revision_history` jusqu'au 2026-12-21 (Fabien : le nom faisait penser à l'historique, pas aux
 * versions).
 *
 * Universelle : elle liste les VERSIONS gardées de l'élément (`…/revisions/`), la plus récente
 * d'abord — quand, par qui —, et « Reprendre » charge le texte gardé dans la page. Un champ de
 * DONNÉE (la couche de corrections des détections) garde sa valeur dans la version elle-même : la
 * brique la reprend de même, sans rien savoir de la différence. Depuis le 2026-12-13, un
 * enregistrement de la page n'est plus une révision (il entre dans l'historique de la card), et la
 * page ne monte la brique que si les versions de la card sont ACTIVÉES (`Surface.for_versions`).
 *
 * Reprendre n'est PAS un retour en arrière destructif (§7.1 : « restaurer ne détruit rien ») :
 * c'est un geste d'édition comme une frappe — `ctx.edit()`, donc un cran de l'historique commun
 * (Ctrl+Z l'annule), qui part en base comme tout geste. Les versions plus récentes restent dans la
 * liste.
 *
 * Elle suit le champ ÉDITÉ (2026-10-22, `ctx.target()` — la partition complète du composer a ses
 * propres copies) : la liste se relit quand la page en change (`target`).
 */
(function (global) {
    'use strict';

    function when(iso) {
        try {
            return new Date(iso).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' });
        } catch (e) { return iso || ''; }
    }

    /** AU VOLET, pour la card qu'on y regarde (décision 6 du 2026-12-08, `wama-inspector.js`,
     *  `fillCardBricks`) : ce que le détail de la card en dit (`version_panel`, `ctx.config.card`),
     *  rendu et branché par la brique commune des versions (`WamaCardVersions`) — regarder, comparer,
     *  reprendre AU SERVEUR, télécharger, supprimer. Il n'y a pas de page qui édite : « Reprendre »
     *  y remplace le résultat de la card au lieu de charger un éditeur. */
    function mountForCard(body, ctx) {
        var V = global.WamaCardVersions;
        var versions = ctx.config.card;
        body.classList.add('wama-brick-revisions');
        if (!V) { body.textContent = 'Versions indisponibles ici.'; return {}; }
        body.innerHTML = V.render(versions);
        V.bind(body, versions, ctx.config.hooks || {});
        return {};
    }

    function mount(body, ctx) {
        if (ctx.config.card) return mountForCard(body, ctx);
        var App = global.WamaApp || {};
        var url = ctx.config.revisions_url || '';
        /** `?field=` du champ édité, quand ce n'est pas le principal. */
        function query() {
            var field = ctx.target ? ctx.target() : '';
            return field ? '?field=' + encodeURIComponent(field) : '';
        }
        body.classList.add('wama-brick-revisions');
        var list = document.createElement('div');
        list.className = 'wama-revision-list';
        body.appendChild(list);

        function note(text) {
            list.innerHTML = '';
            var p = document.createElement('div');
            p.className = 'wama-revision-empty';
            p.textContent = text;
            list.appendChild(p);
        }

        function row(r) {
            var el = document.createElement('div');
            el.className = 'wama-revision-row';
            var head = document.createElement('div');
            head.className = 'wama-revision-head';
            var num = document.createElement('b');
            num.textContent = 'v' + r.number;
            var meta = document.createElement('span');
            meta.className = 'wama-revision-meta';
            meta.textContent = [r.origin_label, when(r.created_at), r.user].filter(Boolean).join(' · ');
            head.appendChild(num);
            head.appendChild(meta);
            if (r.published) {
                var pub = document.createElement('span');
                pub.className = 'badge text-bg-success';
                pub.textContent = 'publiée';
                head.appendChild(pub);
            }
            var btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'btn btn-xs btn-outline-emphasis';
            btn.dataset.number = String(r.number);
            btn.textContent = 'Reprendre';
            btn.disabled = !r.kept || !ctx.canEdit;
            btn.title = !r.kept ? 'Cette version n’est plus gardée (ou elle n’a pas modifié ce qu’on édite ici)'
                : (ctx.canEdit ? 'Charger cette version dans la page' : 'Lecture seule');
            el.appendChild(head);
            el.appendChild(btn);
            return el;
        }

        function load() {
            if (!url) { note('Versions indisponibles ici.'); return; }
            fetch(url + query(), { credentials: 'same-origin' }).then(App.jsonOrExplain).then(function (res) {
                if (!res.keeps) { note('Les versions ne sont pas gardées ici.'); return; }
                if (!(res.revisions || []).length) { note('Aucune version pour l’instant.'); return; }
                list.innerHTML = '';
                res.revisions.forEach(function (r) { list.appendChild(row(r)); });
            }).catch(function (e) { note('Versions illisibles : ' + e.message); });
        }

        list.addEventListener('mousedown', function (e) { e.stopPropagation(); });
        list.addEventListener('click', function (e) {
            var btn = e.target.closest('button[data-number]');
            if (!btn || btn.disabled) return;
            var n = btn.dataset.number;
            btn.disabled = true;
            fetch(url + n + '/' + query(), { credentials: 'same-origin' }).then(App.jsonOrExplain).then(function (res) {
                if (res.error) throw new Error(res.error);
                ctx.edit(function () { return res.value; });
                ctx.status('Version ' + n + ' reprise — Ctrl+Z l’annule', 'dirty');
            }).catch(function (e2) {
                ctx.status('Version ' + n + ' illisible : ' + e2.message, 'error');
            }).then(function () { btn.disabled = false; });
        });

        // Une révision NAÎT d'un enregistrement (correction à la main) ou d'un process qui finit.
        var lastStates = JSON.stringify(ctx.processes());
        ctx.on('saved', load);
        ctx.on('target', load);
        ctx.on('processes', function (states) {
            var now = JSON.stringify(states || {});
            var finished = Object.keys(states || {}).some(function (k) { return states[k] === 'SUCCESS'; });
            if (now !== lastStates && finished) load();
            lastStates = now;
        });
        load();
        return {
            help: 'Versions : « Reprendre » charge une version dans la page, comme un geste — ' +
                  'Ctrl+Z l’annule, rien n’est effacé.',
        };
    }

    global.WamaSurface.registerBrick('card_versions', { title: 'Versions', mount: mount });
})(window);
