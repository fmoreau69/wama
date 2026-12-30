/**
 * Brique `text_proposals` — les MODIFICATIONS PROPOSÉES sur le texte édité, passage par passage
 * (2026-12-04, demande de Fabien : une proposition qu'on ne peut pas appliquer ne sert à rien ;
 * l'appliquer ne doit pas écraser l'original).
 *
 * Elle ne connaît aucune app : elle lit les propositions de l'élément (`config.proposals_url`,
 * `services/text_proposals`), les RETROUVE dans la valeur éditée (`wama-text-proposals.js`) et n'en
 * montre que celles qui y sont encore.
 *   • ✓ applique : `ctx.edit()`, un cran de l'historique commun. Ctrl+Z l'annule, et la proposition
 *     revient d'elle-même ; c'est l'enregistrement de la page qui l'écrit, dans la version corrigée.
 *   • ✗ écarte : dit au serveur, remis d'un clic tant que la page est ouverte.
 *   • un clic montre le passage : `passage` (texte) ou `select` et la lecture (segments).
 *   • une proposition sans remplacement ne fait que SIGNALER : on corrige à la main, ou on écarte.
 *   • un FILTRE par gravité (2026-12-28, `WamaAgreement`) : les rouges, rouges et orange, tout — ce dernier
 *     cran ajoute les PETITS ÉCARTS (hésitations, répétitions, ponctuation : `minor`, dit par le serveur).
 *     Sans choix de la personne, la fidélité de la card décide : tout pour un verbatim, sans les petits
 *     écarts pour un texte à lire. L'ordre reste celui du temps. Ce qui est masqué n'est ni effacé ni
 *     emporté par « Tout accepter ».
 *   • « Tout accepter » laisse les mots d'une autre version que le vote a écartés (`one_by_one`) ; le menu à
 *     côté accepte UN type à la fois — petits écarts, contrôle de cohérence, autre version… (2026-12-30,
 *     Fabien : « un petit menu déroulant proposant par types identifiés »).
 *   • « Demander » : une consigne sur tout le texte, la section ou le segment choisi. La page
 *     s'enregistre d'abord — le serveur travaille sur le texte qu'on lit.
 */
(function (global) {
    'use strict';

    var POLL_MS = 2500;
    var REFRESH_MS = 350;               // la liste suit la frappe à distance
    /** Ce qu'on montre, au plus, de ce qui ne change pas autour de la différence. */
    var AROUND = 60;

    function el(tag, cls, text) {
        var node = document.createElement(tag);
        if (cls) node.className = cls;
        if (text != null) node.textContent = text;
        return node;
    }

    function button(icon, title, cls) {
        var node = el('button', 'btn btn-xs ' + cls);
        node.type = 'button';
        node.title = title;
        node.setAttribute('aria-label', title);
        node.appendChild(el('i', 'fas ' + icon));
        return node;
    }

    function mount(body, ctx) {
        var App = global.WamaApp || {}, Rules = global.WamaTextProposals;
        var url = ctx.config.proposals_url || '';
        body.classList.add('wama-brick-proposals');
        var items = [], refused = {}, loaded = false, scope = null, polling = null, later = null;

        // ── L'en-tête : combien, et tout accepter ───────────────────────────────────────────
        var tools = el('span', 'wama-proposals-tools');
        var count = el('span', 'badge text-bg-secondary');
        var all = el('button', 'btn btn-xs btn-outline-success', 'Tout accepter');
        all.type = 'button';
        // Le menu des types, ouvert par Bootstrap (`data-bs-toggle`), comme celui de la vitesse du transport.
        var accepts = el('span', 'btn-group wama-proposals-accept');
        var byKind = el('button', 'btn btn-xs btn-outline-success dropdown-toggle');
        byKind.type = 'button';
        byKind.title = 'Accepter un type de propositions à la fois';
        byKind.setAttribute('aria-label', byKind.title);
        byKind.setAttribute('aria-expanded', 'false');
        byKind.setAttribute('data-bs-toggle', 'dropdown');
        byKind.setAttribute('data-bs-popper-config', '{"strategy":"fixed"}');
        var kindMenu = el('span', 'dropdown-menu dropdown-menu-end');
        [all, byKind, kindMenu].forEach(function (node) { accepts.appendChild(node); });
        var Agreement = global.WamaAgreement;
        // `null` : la personne n'a pas choisi sur cette page, la card décide.
        var chosen = null;
        var filter = el('select', 'form-select form-select-sm wama-proposals-filter d-none');
        filter.setAttribute('aria-label', 'Quelles propositions montrer');
        filter.title = 'Ce que la liste montre, et ce que « passage suivant à revoir » parcourt. ' +
            'Les petits écarts (hésitation, répétition, ponctuation) comptent pour un verbatim, pas pour le sens. ' +
            'Masquer n’efface rien.';
        tools.appendChild(count);
        tools.appendChild(filter);
        tools.appendChild(accepts);

        var list = el('div', 'wama-proposal-list');
        body.appendChild(list);

        // ── Demander ────────────────────────────────────────────────────────────────────────
        var form = el('form', 'wama-proposal-ask');
        var wish = el('textarea', 'form-control form-control-sm');
        wish.rows = 2;
        wish.placeholder = 'Demander une modification : « raccourcis », « rédige cette section »…';
        wish.setAttribute('aria-label', 'Demander une modification du texte');
        var line = el('div', 'wama-proposal-ask-line');
        var where = el('select', 'form-select form-select-sm');
        where.setAttribute('aria-label', 'Sur quelle partie du texte');
        var send = el('button', 'btn btn-sm btn-outline-primary', 'Proposer');
        send.type = 'submit';
        line.appendChild(where);
        line.appendChild(send);
        var said = el('div', 'wama-proposal-said');
        form.appendChild(wish);
        form.appendChild(line);
        form.appendChild(said);
        if (ctx.canEdit && url) body.appendChild(form);

        function segments() { return Array.isArray(ctx.value()); }

        function showScope() {
            var kept = where.value;
            where.innerHTML = '';
            where.appendChild(new Option('Tout le texte', ''));
            if (scope) where.appendChild(new Option(scope.label, 'part'));
            where.value = kept === 'part' && scope ? 'part' : (scope ? 'part' : '');
        }

        function post(payload) {
            return App.csrfFetch(url, App.csrfToken(), {
                method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
            }).then(global.WamaSurface.readAnswer).then(function (res) {
                if (res.error) throw new Error(res.error);
                return res;
            });
        }

        // ── La liste ────────────────────────────────────────────────────────────────────────
        function around(text, side) {
            if (text.length <= AROUND) return text;
            return side === 'before' ? '…' + text.slice(-AROUND) : text.slice(0, AROUND) + '…';
        }

        function row(p, place) {
            var node = el('div', 'wama-proposal' + (refused[p.id] ? ' is-refused' : ''));
            node.dataset.id = p.id;
            node.dataset.level = markOf(p).level;
            if (!refused[p.id]) node.style.borderLeftColor = Agreement.color(markOf(p));
            var text = el('div', 'wama-proposal-text');
            if (p.replacement) {
                var d = Rules.difference(p.passage, p.replacement);
                text.appendChild(document.createTextNode(around(d.before, 'before')));
                if (d.gone) text.appendChild(el('del', '', d.gone));
                if (d.added) text.appendChild(el('ins', '', d.added));
                text.appendChild(document.createTextNode(around(d.after, 'after')));
            } else {
                text.appendChild(el('mark', '', p.passage));
            }
            var meta = el('div', 'wama-proposal-meta',
                          [segments() && global.WamaAxis ? global.WamaAxis.formatTime(p.at) : '',
                           p.reason, p.source_label].filter(Boolean).join(' · '));
            var main = el('div', 'wama-proposal-main');
            main.appendChild(text);
            main.appendChild(meta);
            node.appendChild(main);
            if (ctx.canEdit) {
                var acts = el('div', 'wama-proposal-acts');
                if (refused[p.id]) {
                    var back = button('fa-rotate-left', 'Remettre cette proposition', 'btn-outline-secondary');
                    back.dataset.act = 'reopen';
                    acts.appendChild(back);
                } else {
                    if (p.replacement) {
                        var yes = button('fa-check', 'Appliquer', 'btn-outline-success');
                        yes.dataset.act = 'accept';
                        acts.appendChild(yes);
                    }
                    var no = button('fa-xmark', p.replacement ? 'Écarter' : 'Vu, rien à changer', 'btn-outline-secondary');
                    no.dataset.act = 'reject';
                    acts.appendChild(no);
                }
                node.appendChild(acts);
            }
            return node;
        }

        /** La marque d'une proposition, sur l'échelle commune : un petit écart est vert clair. */
        function markOf(p) {
            return { level: Agreement.LEVELS[p.minor ? 0 : p.severity === 'error' ? 2 : 1], exact: false };
        }
        function wanted() { return chosen || Agreement.filterFor(Agreement.fidelity(ctx)); }
        function masked(p) { return !Agreement.wants(wanted(), markOf(p)); }

        /** Les crans et ce que chacun montrerait ; rien à filtrer (un seul niveau) : pas de filtre — sauf si
         *  les segments de la page suivent le même cran (`agreement_url`) : il reste, même tout décidé. */
        function showFilter(marks) {
            var kinds = {};
            marks.forEach(function (m) { kinds[m.level] = true; });
            filter.classList.toggle('d-none', !ctx.config.agreement_url && Object.keys(kinds).length < 2 && marks.every(function (m) {
                return Agreement.wants(wanted(), m); }));
            filter.innerHTML = '';
            Agreement.FILTERS.forEach(function (f) {
                filter.appendChild(new Option(f[1] + ' (' + Agreement.left(marks, f[0]) + ')', f[0]));
            });
            filter.value = wanted();
        }

        /** « Tout accepter » et ses types, sur ce qui est montré et reste à décider (`open`). */
        function showAccepts(open) {
            var whole = Rules.whole(open), kinds = Rules.kinds(open);
            var apart = open.filter(function (p) { return p.replacement && p.one_by_one; }).length;
            accepts.classList.toggle('d-none', !ctx.canEdit || !kinds.length);
            all.classList.toggle('d-none', !whole.length);
            // Un seul type, que « Tout accepter » prend en entier : le menu ne dirait rien de plus.
            byKind.classList.toggle('d-none', kinds.length < 2 && !apart);
            byKind.textContent = whole.length ? '' : 'Accepter par type';
            all.title = 'Appliquer ' + whole.length + ' proposition(s) — un seul cran, Ctrl+Z annule tout.' +
                (apart ? ' Les ' + apart + ' mots d’une autre version, que le vote a écartés, se décident un à un ou par leur type.' : '');
            kindMenu.innerHTML = '';
            kinds.forEach(function (kind) {
                var item = el('button', 'dropdown-item', kind.label + ' (' + kind.list.length + ')');
                item.type = 'button';
                item.dataset.kind = kind.key;
                kindMenu.appendChild(item);
            });
        }

        function render() {
            var value = ctx.value(), shown = [], there = [];
            items.forEach(function (p) {
                var place = Rules.pending(value, p);
                if (!place) return;
                if (!refused[p.id]) there.push(markOf(p));
                if (!masked(p)) shown.push([p, place]);
            });
            showFilter(there);
            var open = shown.filter(function (s) { return !refused[s[0].id]; });
            count.textContent = String(open.length);
            count.title = open.length + ' passage(s) à décider';
            showAccepts(open.map(function (s) { return s[0]; }));
            var kept = list.scrollTop;
            list.innerHTML = '';
            shown.forEach(function (s) { list.appendChild(row(s[0], s[1])); });
            if (!shown.length) {
                list.appendChild(el('div', 'wama-revision-empty',
                    !url ? 'Propositions indisponibles ici.' : !loaded ? 'Chargement…'
                        : there.length ? 'Rien à ce niveau : ' + there.length + ' proposition(s) masquée(s) par le filtre.'
                        : items.length ? 'Tout est décidé.' : 'Aucune proposition sur ce texte.'));
            }
            list.scrollTop = kept;
        }

        function undecided() { return items.filter(function (p) { return !refused[p.id] && !masked(p); }); }
        function byId(id) { return items.filter(function (p) { return String(p.id) === String(id); })[0]; }

        function accept(some) {
            var result = Rules.apply(ctx.value(), some);
            if (!result.done.length) return;
            ctx.edit(function () { return result.value; });
            ctx.status(result.done.length > 1 ? result.done.length + ' propositions appliquées'
                                              : 'Proposition appliquée', 'dirty');
        }

        function show(p) {
            var place = Rules.pending(ctx.value(), p);
            if (!place) return;
            if (place.rank == null) { ctx.emit('passage', { start: place.start, end: place.end }); return; }
            ctx.select(place.rank);
            var axis = ctx.axis && ctx.axis(), segment = ctx.value()[place.rank];
            if (axis && segment) axis.seek(segment.start_time || 0);
        }

        function decide(p, action) {
            post({ action: action, ids: [p.id] }).then(function () {
                if (action === 'reject') refused[p.id] = true; else delete refused[p.id];
                render();
            }).catch(function (e) { ctx.status('Non pris en compte : ' + e.message, 'error'); });
        }

        list.addEventListener('mousedown', function (ev) { ev.stopPropagation(); });
        list.addEventListener('click', function (ev) {
            var node = ev.target.closest('.wama-proposal');
            var p = node && byId(node.dataset.id);
            if (!p) return;
            var act = (ev.target.closest('button') || { dataset: {} }).dataset.act;
            if (act === 'accept') accept([p]);
            else if (act) decide(p, act);
            else show(p);
        });
        all.addEventListener('click', function () {
            accept(Rules.whole(undecided()));
        });
        kindMenu.addEventListener('click', function (ev) {
            var item = ev.target.closest('[data-kind]');
            if (item) accept(undecided().filter(function (p) { return (p.minor ? 'minor' : p.source) === item.dataset.kind; }));
        });
        filter.addEventListener('change', function () {
            chosen = filter.value;
            ctx.emit('review_filter', { value: chosen });       // « passage suivant » suit le même cran
            render();
        });
        // La fidélité se change dans « Document » : la liste suit, sans rien recharger.
        ctx.on('settings', render);

        // ── Lire, et suivre une demande ─────────────────────────────────────────────────────
        function busy(on) { send.disabled = on; wish.disabled = on; }

        function load() {
            if (!url) { render(); return; }
            clearTimeout(polling);
            fetch(url, { credentials: 'same-origin' }).then(App.jsonOrExplain).then(function (res) {
                var known = {};
                (res.proposals || []).forEach(function (p) { known[p.id] = true; });
                // Une proposition écartée n'est plus servie : elle reste à l'écran, remise d'un clic.
                items = items.filter(function (p) { return refused[p.id] && !known[p.id]; })
                    .concat(res.proposals || []).sort(function (a, b) { return a.at - b.at; });
                loaded = true;
                var request = res.request || {};
                busy(request.state === 'running');
                if (request.state === 'running') {
                    said.textContent = !request.total ? 'En attente du modèle…'
                        : 'Le modèle travaille' +
                          (request.total > 1 ? ' (' + request.done + ' / ' + request.total + ')' : '') + '…';
                    polling = setTimeout(load, POLL_MS);
                } else if (request.state === 'error') {
                    said.textContent = 'La demande a échoué : ' + request.error;
                } else if (request.state === 'done') {
                    said.textContent = request.count ? request.count + ' proposition(s) ajoutée(s).'
                                                     : 'Le modèle ne propose aucun changement.';
                }
                render();
            }).catch(function (e) { said.textContent = 'Propositions illisibles : ' + e.message; });
        }

        form.addEventListener('submit', function (ev) {
            ev.preventDefault();
            if (!wish.value.trim()) return;
            busy(true);
            said.textContent = 'Envoi…';
            var payload = { action: 'ask', instruction: wish.value.trim(), field: ctx.target ? ctx.target() : '' };
            if (where.value === 'part' && scope) { payload.start = scope.start; payload.end = scope.end; }
            (ctx.dirty() ? ctx.save() : Promise.resolve(true)).then(function (ok) {
                if (!ok) throw new Error('la page n’a pas pu s’enregistrer');
                return post(payload);
            }).then(function () { wish.value = ''; load(); })
              .catch(function (e) { busy(false); said.textContent = 'Non envoyé : ' + e.message; });
        });

        ctx.on('section', function (s) {
            scope = { start: s.start, end: s.end, label: 'Cette section' + (s.title ? ' : ' + s.title.slice(0, 40) : '') };
            showScope();
        });
        ctx.on('select', function (p) {
            var segment = segments() && ctx.value()[p.id];
            if (!segment) return;
            var start = Number(segment.start_time) || 0;
            scope = { start: start, end: start + 0.001, label: 'Le segment choisi' };
            showScope();
        });
        // Un process qui finit (le contrôle de cohérence rejoué) rend d'autres propositions.
        ctx.on('redone', load);
        ctx.on('target', load);

        showScope();
        render();
        load();
        return {
            tools: tools,
            refresh: function () { clearTimeout(later); later = setTimeout(render, REFRESH_MS); },
            help: 'Propositions : ✓ applique (Ctrl+Z annule), ✗ écarte, un clic montre le passage ; ' +
                  '« Demander » en fait proposer d’autres. Rien n’est écrit sans « Enregistrer ».',
        };
    }

    global.WamaSurface.registerBrick('text_proposals', { title: 'Propositions', mount: mount });
})(window);
