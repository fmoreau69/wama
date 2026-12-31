/**
 * WAMA — « ÉLÉMENTS D'ENTRÉE » : les fichiers d'une card de file, dans la card (2026-12-31, `CARD_DESIGN` « La card
 * d'entrée imbriquée », accord de Fabien du 2026-12-29). Les revoir, les remplacer, en ajouter, en retirer.
 *
 * L'onglet se demande quand il se montre (`input_views.card_inputs`, `?pane=1`) : une file de cent cards ne lit rien de
 * plus. Ses ports, ses tuiles et l'affichage de ses fichiers sont ceux de la card d'entrée (`wama-input-slots.js`) ;
 * ici, ce qui n'existe que sur une card qui EXISTE :
 *   • rien ne part avant « Mettre à jour » : un fichier choisi, un fichier retiré attendent, et se défont ;
 *   • une card d'un seul fichier n'en prend pas plusieurs : rien ne change, la card le dit et propose de nouvelles
 *     cards — par la première card de la file, le seul endroit qui en crée ;
 *   • « et relancer » presse le ▶ de la card elle-même.
 * Une card remplacée par le serveur (fin d'une étape, réglage enregistré) garde son onglet et ce qui y attendait, la
 * technique de l'aperçu (`media-preview.js`, `_keepMountedHosts`).
 */
(function (global) {
    'use strict';
    var App = global.WamaApp, me = document.currentScript;
    if (!App || !me) return;
    var HOST = '[data-card-inputs]', VIEW = '[data-card-view]';
    var held = new Set();                        // les hôtes remplis ou qui se remplissent : sans eux, rien à garder ni à suivre

    function slots() { return global.WamaInputSlots; }
    function needs() {
        App.loadStyle(me.dataset.style);
        return App.loadScripts(me.dataset.needs.split(' '));
    }
    function cardOf(host) { return host.closest('.wama-card'); }
    function el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) node.className = className;
        if (text) node.textContent = text;
        return node;
    }

    /** La card mère d'un lot n'a pas de prévisualisation : un bouton ouvre et referme ses fichiers. */
    function lotButton(view) {
        var body = view.closest('.wama-batch-body');
        return body && body.querySelector('[data-lot-files]');
    }

    // ── Les onglets de la card ─────────────────────────────────────────────────────────────────
    function open(view, name) {
        view.classList.toggle('is-inputs', name === 'inputs');
        var lot = lotButton(view);
        if (lot) lot.setAttribute('aria-expanded', String(name === 'inputs'));
        view.querySelector(HOST)._wamaView = name === 'inputs';        // l'onglet ouvert suit l'hôte gardé
        view.querySelectorAll(':scope > .wcv3-tabs > [data-card-tab]').forEach(function (tab) {
            var on = tab.dataset.cardTab === name;
            tab.setAttribute('aria-selected', String(on));
            tab.tabIndex = on ? 0 : -1;
        });
        if (name === 'inputs') fill(view.querySelector(HOST));
    }
    document.addEventListener('click', function (e) {
        var tab = e.target.closest && e.target.closest('[data-card-tab]');
        if (tab) open(tab.closest(VIEW), tab.dataset.cardTab);
        var lot = e.target.closest && e.target.closest('[data-lot-files]');
        if (!lot) return;
        var view = lot.closest('.wama-batch-body').querySelector(VIEW);
        open(view, view.classList.contains('is-inputs') ? 'preview' : 'inputs');
    });
    // Les flèches d'un onglet changent d'onglet, elles ne parcourent pas la file : écoutées sur l'onglet lui-même, plus
    // près du focus que le clavier commun (`wama-keys.js`). Une card se redessine : posé quand l'onglet prend le focus.
    document.addEventListener('focusin', function (e) {
        var tab = e.target.closest && e.target.closest('[data-card-tab]');
        if (!tab || tab.wamaKeysOn) return;
        tab.wamaKeysOn = true;
        tab.addEventListener('keydown', moveAlongTabs);
    });
    function moveAlongTabs(e) {
        var tab = e.currentTarget;
        if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].indexOf(e.key) < 0) return;
        e.preventDefault();
        e.stopPropagation();
        var tabs = Array.prototype.slice.call(tab.parentNode.children), at = tabs.indexOf(tab);
        var next = e.key === 'Home' ? 0 : e.key === 'End' ? tabs.length - 1
            : (at + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
        open(tab.closest(VIEW), tabs[next].dataset.cardTab);
        tabs[next].focus();
    }

    // ── Remplir l'onglet ───────────────────────────────────────────────────────────────────────
    function ask(host, pane) {
        return fetch(host.dataset.cardInputs + (pane ? '?pane=1' : ''), {
            credentials: 'same-origin', headers: { Accept: 'application/json' },
        }).then(App.jsonOrExplain);
    }
    function fill(host, again) {
        if (!host || (host._wamaInputs && !again)) return Promise.resolve();
        var state = host._wamaInputs = { data: null };
        held.add(host);                          // dès maintenant : la card peut être remplacée pendant la lecture
        if (!host.firstChild) host.appendChild(el('p', 'wama-held-note', 'Lecture des fichiers…'));
        return Promise.all([needs(), ask(host, true)]).then(function (got) {
            if (host._wamaInputs === state) draw(host, state, got[1]);
        }).catch(function (e) {
            if (host._wamaInputs !== state) return;
            host._wamaInputs = null;
            held.delete(host);
            var line = el('p', 'wama-held-note', 'Fichiers non lus : ' + (e && e.message || 'erreur réseau') + ' ');
            var retry = el('button', 'btn btn-sm btn-outline-info py-0', 'Réessayer');
            retry.type = 'button';
            retry.addEventListener('click', function () { fill(host); });
            line.appendChild(retry);
            host.replaceChildren(line);
        });
    }
    /** Les ports montrés : aucun tant que l'onglet n'a pas été rempli (la brique des ports n'est pas encore chargée). */
    function panes(host) { return slots() && host.firstChild ? slots().panes(host) : []; }
    function inputOf(pane) { return slots().inputOf(pane); }
    function draw(host, state, data) {
        panes(host).forEach(function (pane) { slots().releaseFiles(pane); });
        host.innerHTML = data.html;
        state.data = data;
        var root = host.querySelector('[data-held-card]');
        panes(host).forEach(function (pane) {
            var port = data.ports.filter(function (p) { return p.id === pane.dataset.portPane; })[0];
            pane._wamaHeld = Object.assign({ gone: [], changed: function () { judge(host); } }, port);
        });
        // Avant la liste des fichiers (capture) : une card d'un seul fichier n'en montre pas plusieurs qui attendraient.
        root.addEventListener('change', function (e) {
            var pane = e.target.type === 'file' && e.target.closest('[data-port-pane]');
            if (!pane || !pane._wamaHeld) return;
            var entries = App.inputEntries(e.target);
            if (pane._wamaHeld.several || entries.length < 2) { say(host, ''); return; }
            e.stopPropagation();
            App.clearDesignation(e.target);
            e.target.value = '';
            offer(host, 'Cette card travaille sur un seul fichier, vous en donnez ' + entries.length + ' : rien n’a changé.',
                  [{ port: pane.dataset.portPane, entries: entries }]);
        }, true);
        root.addEventListener('input', function (e) { if (e.target.matches('[data-port-url]')) judge(host); });
        // Un fichier posé ici est pour CETTE card : ni la file ni la page ne le reprennent.
        ['dragover', 'drop'].forEach(function (kind) { root.addEventListener(kind, function (e) { e.stopPropagation(); }); });
        root.addEventListener('click', function (e) {
            var on = function (name) { return e.target.closest('[' + name + ']'); };
            if (on('data-held-apply')) apply(host, false);
            else if (on('data-held-launch')) apply(host, true);
            else if (on('data-held-undo')) { host._wamaInputs = null; fill(host); }
            else if (on('data-held-source')) goTo(host, on('data-held-source').dataset.heldSource);
        });
        slots().wire(root);
        panes(host).forEach(function (pane) { slots().renderFiles(root, pane); });
        judge(host);
        if (data.arriving) follow(host);
    }

    // ── Ce qui attend ──────────────────────────────────────────────────────────────────────────
    function staged(host) {
        var out = { given: [], gone: [], addresses: [] };
        panes(host).forEach(function (pane) {
            if (!pane._wamaHeld) return;
            var port = pane.dataset.portPane, entries = App.inputEntries(inputOf(pane));
            var url = pane.querySelector('[data-port-url]'), address = url && url.value.trim();
            if (entries.length) out.given.push({ port: port, entries: entries });
            else if (address) out.addresses.push(port + ':' + address);
            pane._wamaHeld.gone.forEach(function (rank) { out.gone.push(port + ':' + rank); });
        });
        out.any = !!(out.given.length || out.gone.length || out.addresses.length);
        return out;
    }
    /** Le ▶ de la card elle-même (jamais celui d'une étape), ou null. */
    function ownStart(host) {
        var card = cardOf(host);
        return Array.prototype.filter.call(card ? card.querySelectorAll('.wama-cycle-btn:not([data-process])') : [], function (b) {
            return b.closest('.wama-card') === card;
        })[0] || null;
    }
    function judge(host) {
        var state = host._wamaInputs, bar = host.querySelector('[data-held-actions]');
        if (!state || !state.data || !bar) return;
        var now = staged(host), start = ownStart(host), busy = state.data.busy;
        var filled = state.data.ports.some(function (p) { return p.files.length && !p.cards; });
        var others = now.given.concat(now.addresses, now.gone).some(function (one) { return !cardsPort(state, one); });
        var verb = state.data.lot ? 'Mettre à jour le lot' : filled ? 'Mettre à jour' : 'Ajouter';
        var again = start && start.dataset.cycleAction !== 'start';
        var apply_ = bar.querySelector('[data-held-apply]'), launch = bar.querySelector('[data-held-launch]');
        bar.hidden = !now.any;
        apply_.querySelector('span').textContent = verb;
        launch.querySelector('span').textContent = verb + ' et ' + (again ? 'relancer' : 'lancer');
        launch.hidden = !start;
        apply_.disabled = !!busy || !!state.sending;
        launch.disabled = apply_.disabled || !!now.addresses.length;
        apply_.title = busy || '';
        launch.title = busy || (now.addresses.length ? 'Le fichier arrive d’abord : lancez la card ensuite.' : '');
        if (state.told) return;                                  // ce qu'on vient de dire reste jusqu'au geste suivant
        say(host, now.any && !others ? 'Une ' + cardsPort(state).noun[0] + ' ajoutée devient une card, rangée sous celle-ci : son fichier se '
              + 'remplace sur elle. La prochaine refusion en tient compte.'
            : now.any && filled && again && !busy ? 'Le résultat actuel restera lisible, marqué périmé. Ce qui avait été tiré de l’ancien fichier quitte la card, '
              + 'comme sa référence de mesure ; rien n’est effacé. Pour garder cette card telle quelle, dupliquez-la d’abord.' : '');
        state.told = false;
    }
    /** Le port dont chaque fichier est une CARD (les pistes ajoutées à un morceau) — celui que `one` touche, ou null. */
    function cardsPort(state, one) {
        var id = one && (one.port || String(one).split(':')[0]);
        return state.data.ports.filter(function (p) { return p.cards && (!one || p.id === id); })[0] || null;
    }
    function say(host, text, extra) {
        var line = host.querySelector('[data-held-said]');
        if (!line) return;
        if (host._wamaInputs) host._wamaInputs.told = !!text;
        line.replaceChildren(document.createTextNode(text + (extra ? ' ' : '')));
        if (extra) line.appendChild(extra);
        line.hidden = !text;
    }

    // ── De nouvelles cards : par la première card de la file ───────────────────────────────────
    function offer(host, why, given) {
        var button = el('button', 'btn btn-sm btn-outline-info py-0', 'En faire de nouvelles cards');
        button.type = 'button';
        button.dataset.heldNewCards = '';
        button.addEventListener('click', function () { toEntryCard(host, given); });
        say(host, why, button);
    }
    /** L'entrée du port dans la première card de la file — celle du domaine de cette card quand la page en a plusieurs. */
    function entryInput(host, port) {
        var found = slots().filePorts(document).filter(function (p) { return p.id === port; })
            .map(function (p) { return document.getElementById(p.inputId); })
            .filter(function (input) { return input && input.closest('.wama-new-item-card'); });
        return found.filter(function (input) {
            return input.closest('.wama-new-item-card').dataset.wamaBrickDomain === host._wamaInputs.data.domain;
        })[0] || found[0] || null;
    }
    function toEntryCard(host, given) {
        var laid = 0, card = null;
        var steps = given.map(function (one) {
            var input = entryInput(host, one.port);
            if (!input) return null;
            card = card || input.closest('.wama-new-item-card');
            laid += one.entries.length;
            slots().activate(input.closest('.wama-new-item-card'), one.port);
            return Promise.resolve(lay(input, one.entries)).then(function () {
                var pane = input.closest('[data-port-pane]'), together = pane && pane.querySelector('[data-one-card]');
                if (together && together.checked) {
                    together.checked = false;                    // « de nouvelles cards » : une par fichier
                    together.dispatchEvent(new Event('change', { bubbles: true }));
                }
            });
        }).filter(Boolean);
        if (!card) { App.toast('Cette page n’a pas de card d’entrée pour ces fichiers.', 'warning'); return; }
        Promise.all(steps).then(function () {
            host._wamaInputs = null;
            fill(host);
            if (global.WamaQueue) WamaQueue.focusCard(card, { scroll: 'center', pulse: true });
            App.toast(laid + (laid > 1 ? ' fichiers posés' : ' fichier posé') + ' dans la première card de la file : « Ajouter à la file » '
                      + (laid > 1 ? 'en fera ' + laid + ' cards.' : 'en fera une card.'), 'info');
        });
    }
    function lay(input, entries) {
        var way = global.WamaImport && WamaImport.forElement(input.id);
        if (entries[0].designation) {
            return way ? way.handleDesignations(entries.map(function (d) { return { path: d.designation, name: d.name }; }))
                : App.designateInto(input, entries);
        }
        return way ? way.handleFiles(entries) : App.injectFiles(input, entries);
    }

    // ── Envoyer ────────────────────────────────────────────────────────────────────────────────
    function apply(host, launch) {
        var state = host._wamaInputs, now = staged(host), root = host.querySelector('[data-held-card]');
        if (!state || state.sending || !now.any) return;
        var cards = now.gone.filter(function (one) { return state.data.lot || cardsPort(state, one); });
        if (cards.length && !state.agreed) {                 // retirer un fichier d'un lot, une piste ajoutée : supprimer sa card
            var n = cards.length;
            App.ask({
                text: (n > 1 ? 'Supprimer ces ' + n + ' cards, avec leurs résultats ? Leurs fichiers sont libérés, pas effacés.'
                             : 'Supprimer la card de ce fichier, avec son résultat ? Le fichier est libéré, pas effacé.'),
                okLabel: 'Supprimer', danger: true,
            }).then(function (answer) { if (answer.ok) { state.agreed = true; apply(host, launch); } });
            return;
        }
        state.agreed = false;
        var body = new FormData(), size = 0, named = null;
        now.given.forEach(function (one) {
            one.entries.forEach(function (f) { App.appendFile(body, one.port, f); size += f.size || 0; named = named || f; });
        });
        now.gone.forEach(function (one) { body.append('remove', one); });
        now.addresses.forEach(function (one) { body.append('address', one); });
        state.sending = true;
        judge(host);
        App.postWithProgress(host.dataset.cardInputs, body, App.csrfToken(), function (loaded, total) {
            if (size) App.uploadProgress(root, loaded, total, named, 0, 1);
        }).then(function (res) {
            return res.json().catch(function () { return {}; }).then(function (d) { return { ok: res.ok, status: res.status, d: d }; });
        }).then(function (res) {
            state.sending = false;
            App.uploadProgressDone(root);
            if (res.ok) return taken(host, state, res.d, now, launch);
            var why = res.d.error || 'Le serveur a refusé (' + res.status + ') : rien n’a changé.';
            if (res.d.new_cards && now.given.length) offer(host, why, now.given); else say(host, why);
            judge(host);
        }).catch(function (e) {
            state.sending = false;
            App.uploadProgressDone(root);
            say(host, 'Fichiers non envoyés : ' + (e && e.message || 'erreur réseau') + '.');
            judge(host);
        });
    }
    function taken(host, state, answer, now, launch) {
        if (answer.lot) { lotTaken(answer); return undefined; }
        if (String(answer.id) !== String(state.data.id)) {       // une version née pour qui n'écrit pas l'original
            App.toast('Votre version de cette card porte les nouveaux fichiers.', 'success');
            global.location.reload();
            return undefined;
        }
        var followers = [].concat.apply([], (answer.changed || []).map(function (c) { return c.variations || []; }));
        var detached = [].concat.apply([], (answer.changed || []).map(function (c) { return c.detached || []; }));
        var many = detached.length > 1;
        var born = [].concat.apply([], (answer.changed || []).map(function (c) { return c.added || []; }));
        var parts = born.length + (answer.removed || []).length;
        App.toast(now.addresses.length ? 'Téléchargement lancé : la card prendra ce fichier à son arrivée.'
            : parts ? [born.length ? born.length + (born.length > 1 ? ' cards ajoutées' : ' card ajoutée') : '',
                       (answer.removed || []).length ? answer.removed.length + (answer.removed.length > 1 ? ' cards supprimées' : ' card supprimée') : '']
                .filter(Boolean).join(', ') + ' sous la card #' + answer.id + '.'
            : 'Fichiers de la card #' + answer.id + ' mis à jour'
              + (followers.length ? ', ses variations suivent' : '') + '.'
              + (detached.length ? ' ' + detached.map(function (n) { return '« ' + n + ' »'; }).join(', ')
                  + (many ? ' décrivaient l’ancien fichier : détachés de cette card, pas effacés.'
                          : ' décrivait l’ancien fichier : détaché de cette card, pas effacé.') : ''),
            detached.length ? 'warning' : 'success');
        return renewCard(host, followers).then(function (card) {
            // Les cards nées ou retirées se posent sous elle, sans recharger ; sinon la page se relit.
            return !parts ? card : global.WamaQueueActions.showBornCards(answer.id).then(function (laid) {
                if (laid === false) global.location.reload();
                return laid === false ? null : card;
            });
        }).then(function (card) {
            var start = launch && card && ownStart(card.querySelector(HOST) || host);
            if (start) start.click();
        });
    }
    /** Le lot a changé de cards : la file se relit (sa card mère est rendue par le serveur). Ce qui n'y est pas entré se
     *  lit avant. */
    function lotTaken(answer) {
        var count = function (n, one, many) { return n ? n + (n > 1 ? many : one) : ''; };
        App.toast([count(answer.added.length - answer.apart.length, ' card ajoutée au lot', ' cards ajoutées au lot'),
                   count(answer.removed.length, ' card supprimée', ' cards supprimées')].filter(Boolean).join(', ') || 'Lot inchangé.', 'success');
        answer.apart.forEach(function (one) { App.toast(one.name + ' fait une card à part : ' + one.reason, 'warning'); });
        answer.refused.forEach(function (one) { App.toast('Refusé — ' + one.name + ' : ' + one.reason, 'error'); });
        setTimeout(function () { global.location.reload(); }, answer.apart.length || answer.refused.length ? 4000 : 600);
    }
    /** La card redemandée au serveur, à sa place, onglet ouvert sur ses fichiers neufs ; le volet et les variations se
     *  relisent par l'annonce commune (`wama:cards-moved`). Rend la card de la file. */
    function renewCard(host, followers) {
        var card = cardOf(host), entry = card && card.closest('[data-card-url]'), id = host._wamaInputs.data.id;
        host._wamaInputs = null;
        held.delete(host);
        if (!entry) return fill(host).then(function () { return card; });
        return App.fetchCard(entry.dataset.cardUrl, id).then(function (fresh) {
            if (!fresh) { App.toast('La file montre encore l’état d’avant : rechargez la page.', 'warning'); return card; }
            var chosen = card.classList.contains('inspector-selected');
            fresh.classList.toggle('inspector-selected', chosen);
            card.replaceWith(fresh);
            var view = fresh.querySelector(VIEW);
            if (view) open(view, 'inputs');
            // L'aperçu gardé au remplacement montrait l'ancienne entrée : il se relit.
            setTimeout(function () {
                var preview = fresh.querySelector('[data-card-preview]');
                if (preview && preview._wamaFaces) preview._wamaFaces.refresh();
            }, 0);
            var surface = (/\/card\/([^/]+)\//.exec(host.dataset.cardInputs) || [])[1];
            var moved = followers.concat(chosen ? [id] : []).map(function (pk) { return { surface: surface, pk: pk }; });
            if (moved.length) document.dispatchEvent(new CustomEvent('wama:cards-moved', { detail: { cards: moved } }));
            return fresh;
        });
    }
    function goTo(host, id) {
        var card = document.querySelector('.wama-card[data-id="' + id + '"]:not(.is-batch)');
        if (card && global.WamaQueue) WamaQueue.focusCard(card, { scroll: 'center', pulse: true });
        else App.toast('La card #' + id + ' n’est pas dans la file montrée.', 'warning');
    }

    // ── Un fichier qui arrive d'une adresse ────────────────────────────────────────────────────
    var arrivals = new App.Poller({
        interval: 4000,
        request: function (address) {
            var host = hostAt(address);
            if (!host || !host._wamaInputs) { arrivals.stop(address); return null; }
            return ask(host).then(function (data) {
                if (data.arriving) return;
                arrivals.stop(address);
                var now = hostAt(address);
                if (now && now._wamaInputs && !staged(now).any) renewCard(now, []);
                else if (now) renewState(now);
            });
        },
    });
    function hostAt(address) {
        return Array.from(held).filter(function (h) { return h.isConnected && h.dataset.cardInputs === address; })[0] || null;
    }
    function follow(host) { arrivals.start(host.dataset.cardInputs); }

    // ── La card change, l'onglet la suit ───────────────────────────────────────────────────────
    /** L'état de la card a bougé (partie, finie) : rien n'attend → l'onglet se relit ; sinon seul « en cours » se redit. */
    function renewState(host) {
        var state = host._wamaInputs;
        if (!state || !state.data || state.sending) return;
        if (!staged(host).any) { fill(host, true); return; }
        ask(host).then(function (data) {
            if (host._wamaInputs !== state) return;
            state.data.busy = data.busy;
            say(host, data.busy);
            judge(host);
        }).catch(function () { /* le prochain changement d'état relira */ });
    }
    var seen = global.IntersectionObserver && new IntersectionObserver(function (entries) {
        entries.forEach(function (e) { if (e.isIntersecting) fill(e.target); });     // montré sans onglet (agencement)
    });
    function each(node, act) {
        if (node.nodeType !== 1) return;
        if (node.matches(HOST)) act(node);
        node.querySelectorAll(HOST).forEach(act);
    }
    function watch(host) { if (seen) seen.observe(host); }
    function start() {
        each(document.body, watch);
        new MutationObserver(function (muts) {
            var gone = {}, some = false;
            muts.forEach(function (m) {
                if (m.type === 'attributes') {
                    if (m.oldValue !== m.target.dataset.status) held.forEach(function (h) { if (cardOf(h) === m.target) renewState(h); });
                    return;
                }
                m.addedNodes.forEach(function (n) { each(n, watch); });
                if (held.size) m.removedNodes.forEach(function (n) {
                    each(n, function (h) { if (h._wamaInputs && !h.isConnected) { gone[h.dataset.cardInputs] = h; some = true; } });
                });
            });
            if (!some) return;
            document.querySelectorAll(HOST).forEach(function (fresh) {
                var kept = !fresh._wamaInputs && gone[fresh.dataset.cardInputs];
                if (!kept) return;
                var was = kept._wamaView;
                delete gone[fresh.dataset.cardInputs];
                fresh.replaceWith(kept);
                if (was) open(kept.closest(VIEW), 'inputs');
                renewState(kept);
            });
            Object.keys(gone).forEach(function (key) {
                panes(gone[key]).forEach(function (pane) { slots().releaseFiles(pane); });
                held.delete(gone[key]);
            });
        }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeOldValue: true, attributeFilter: ['data-status'] });
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();

    global.WamaCardInputs = { open: open, fill: fill, staged: staged };
})(window);
