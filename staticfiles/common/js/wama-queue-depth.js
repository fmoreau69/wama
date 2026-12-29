/**
 * wama-queue-depth.js — LA PROFONDEUR d'une famille de cards (D9 de `ROUTE §10.7`, `CARD_DESIGN §11.2`).
 *
 * Le lot des cards dérivées d'une card se range SOUS elle (`.wama-derived`, `_queue_entry.html`), à toute
 * profondeur. Deux étages s'ouvrent sur place ; OUVRIR un lot plus profond y fait ENTRER : la file ne montre
 * plus que lui, à pleine taille, sous un fil d'Ariane qui ramène à chaque étage. En ligne comme en mosaïque.
 *
 * Entrer ne déplace aucun nœud et ne change rien au serveur : le chemin jusqu'au lot est marqué, la feuille
 * (`wama-queue-depth.css`) masque le reste. Le suivi, les menus et le glisser gardent leurs repères, et une
 * card née ailleurs reste hors de vue d'elle-même. Les gestes de la BARRE portent toujours sur toute la file.
 *
 * Le volet droit dit la lignée de la card choisie (« morceau › piano ») dès le premier étage : la mosaïque,
 * elle, ne montre pas la profondeur par un retrait.
 */
(function () {
    'use strict';

    var LEVELS = 2;                              // étages ouverts sur place (D9, décision du 2026-11-24)
    var DERIVED = '.wama-derived', FOLD = '.collapse[data-wama-batch-key]';
    var ROOT = 'wama-depth-root', PATH = 'wama-depth-path', CRUMBS = 'wama-depth-crumbs';

    function queueOf(el) { return el.closest('[data-wama-queue]'); }
    function rootOf(queue) { return queue.querySelector('.' + ROOT); }

    /** Les lots dérivés qui contiennent `el`, du plus haut au plus profond. */
    function lineage(el) {
        var found = [];
        for (var at = el.closest(DERIVED); at; at = at.parentElement.closest(DERIVED)) found.unshift(at);
        return found;
    }

    /** L'étage de `el` dans ce que la file MONTRE : compté depuis le lot où l'on est entré, s'il y en a un. */
    function levelOf(el, root) {
        var lots = lineage(el);
        return lots.length - 1 - (root ? lots.indexOf(root) : -1);
    }

    /** La card dont ce lot dérive : celle qui le précède, sous le même parent. */
    function sourceOf(derived) {
        var at = derived.previousElementSibling;
        while (at && !(at.matches('.wama-card') && at.dataset.id === derived.dataset.derivedOf)) {
            at = at.previousElementSibling;
        }
        return at;
    }

    // ── Le PIED d'un lot, posé sur sa source ──────────────────────────────────────────────────────

    /** Le pied du lot rangé là (`_batch_foot.html`) ; une card dérivée seule n'en a pas. */
    function footOf(derived) { return derived.querySelector(':scope > .batch-group > .is-lot-foot'); }

    function put(el, name, value) {
        if (el.style.getPropertyValue(name) !== value) el.style.setProperty(name, value);
    }

    /** Donner à chaque pied sa place au bas de la tuile de sa source (mosaïque) ou sur sa ligne (Compact) : le
     *  nom de l'ancre, la hauteur que la source lui réserve, ce que tiennent les pieds suivants. Les règles
     *  sont dans la feuille ; ici, seulement ce qui se mesure. */
    function placeFeet(queue) {
        var sources = new Map();
        queue.querySelectorAll(DERIVED).forEach(function (derived) {
            var foot = footOf(derived), source = foot && !derived.classList.contains(ROOT) ? sourceOf(derived) : null;
            var shown = !!(source && source.offsetParent);
            derived.classList.toggle('is-attached', shown);
            if (!shown) return;
            if (!sources.has(source)) sources.set(source, []);
            sources.get(source).push({ derived: derived, foot: foot });
        });
        queue.querySelectorAll('.has-lot-foot').forEach(function (card) {
            if (!sources.has(card)) card.classList.remove('has-lot-foot');
        });
        sources.forEach(function (feet, source) {
            var anchor = '--wama-' + (queue.id || 'queue') + '-' + source.dataset.id, below = 0;
            feet.slice().reverse().forEach(function (one, i) {
                put(one.derived, '--wama-foot-of', anchor);
                put(one.derived, '--wama-foot-line-of', anchor + '-line');
                put(one.derived, '--wama-foot-below', below + 'px');
                put(one.derived, '--wama-foot-rank', String(i));
                var mark = one.foot.querySelector('.wama-foot-mark');       // Compact : un repère sur la ligne, sans hauteur
                if (!(mark && mark.offsetWidth)) below += one.foot.offsetHeight;
                if (sizes) sizes.observe(one.foot);
            });
            source.classList.add('has-lot-foot');
            put(source, 'anchor-name', anchor);
            put(source, '--wama-foot-line-of', anchor + '-line');
            put(source, '--wama-foot-room', below + 'px');
            put(source, '--wama-foot-marks', String(feet.length));
            if (sizes) sizes.observe(source);
        });
    }

    // Un pied qui s'ouvre, une source masquée par un filtre ou montrée dans un onglet : leur taille le dit.
    var due = new Set(), sizes = window.ResizeObserver ? new ResizeObserver(function (seen) {
        seen.forEach(function (one) {
            var queue = one.target.isConnected && queueOf(one.target);
            if (queue) due.add(queue); else sizes.unobserve(one.target);
        });
        requestAnimationFrame(function () { due.forEach(placeFeet); due.clear(); });
    }) : null;

    /** La card que montre un pied : sa source. */
    function sourceOfFoot(el) {
        var derived = el && el.closest(DERIVED);
        return derived && footOf(derived) ? sourceOf(derived) : null;
    }

    function nameOf(card) {
        var name = card && card.querySelector('.wcv3-in-name, .filename');
        return (name && name.textContent.trim()) || (card && card.dataset.id ? '#' + card.dataset.id : 'card');
    }

    function mark(queue, root) {
        queue.querySelectorAll('.' + PATH).forEach(function (el) { el.classList.remove(PATH); });
        queue.querySelectorAll('.' + ROOT).forEach(function (el) { if (el !== root) el.classList.remove(ROOT); });
        queue.toggleAttribute('data-queue-entered', !!root);
        if (!root) return;
        root.classList.add(ROOT);
        for (var at = root.parentElement; at !== queue; at = at.parentElement) at.classList.add(PATH);
    }

    /** Le lot rangé là : ⧉ peut en mettre plusieurs sous la même source, sa source ne le désigne pas. */
    function lotOf(derived) {
        var lot = derived.querySelector('[data-batch-id], [data-entry-batch-id]');
        return lot ? lot.dataset.batchId || lot.dataset.entryBatchId || '' : '';
    }

    function fold(derived, open) {
        var inside = derived.querySelector(FOLD);
        if (!inside || inside.classList.contains('show') === open || !window.bootstrap) return;
        bootstrap.Collapse.getOrCreateInstance(inside, { toggle: false })[open ? 'show' : 'hide']();
    }

    // ── Se souvenir du lot où l'on est : ⧉, 🗑 et d'autres gestes rechargent la page ─────────────
    function memory(queue) { return 'wama.queue.depth.' + location.pathname + '.' + queue.id; }
    function remember(queue, root) {
        try {
            if (root) sessionStorage.setItem(memory(queue), lotOf(root));
            else sessionStorage.removeItem(memory(queue));
        } catch (_) { /* stockage indisponible : on revient à toute la file au rechargement */ }
    }

    // ── Entrer, sortir ───────────────────────────────────────────────────────────────────────────

    /** La sélection ne vaut que pour ce qu'on voit : la redire au volet quand la file change de vue. */
    function reannounce(queue) {
        if (window.WamaQueueDnd && queue.matches('[data-wama-dnd]')) WamaQueueDnd.announce(queue);
    }

    function enter(derived) {
        var queue = queueOf(derived), before = rootOf(queue);
        if (before === derived) return;
        mark(queue, derived);
        if (before && !before.contains(derived)) fold(before, false);
        remember(queue, derived);
        fold(derived, true);
        paint(queue);
        placeFeet(queue);
        reannounce(queue);
    }

    function leave(queue) {
        var before = rootOf(queue);
        mark(queue, null);
        remember(queue, null);
        if (before && lineage(before).length > LEVELS) fold(before, false);
        paint(queue);
        placeFeet(queue);
        reannounce(queue);
    }

    /** Remettre l'affichage d'accord avec ce que la file porte MAINTENANT : une card rafraîchie change de
     *  nœud et peut changer de nom ; un lot vidé, retiré ou écarté par un classeur rend la file entière. */
    function settle(queue) {
        if (!queue.hasAttribute('data-queue-entered')) return;
        var root = rootOf(queue);
        if (!root || !root.querySelector('.wama-card') || root.closest('.wama-binder-hidden')) { leave(queue); return; }
        mark(queue, root);
        paint(queue);
    }

    /** Amener la file là où `el` se voit : sortir du lot où l'on est s'il n'y est pas, entrer dans le sien
     *  s'il est trop profond. Sans effet sur une card déjà montrée. */
    function reveal(el) {
        var queue = queueOf(el);
        if (!queue) return;
        var root = rootOf(queue);
        if (root && !root.contains(el)) { leave(queue); root = null; }
        // La mère d'un lot se voit là où se voit sa source : pas besoin d'entrer dans le lot pour elle.
        var under = el.matches('.is-batch') && el.closest(DERIVED), at = (under && sourceOf(under)) || el;
        if (under && root === under) return;
        if (levelOf(at, root) > LEVELS) enter(lineage(at).pop());
    }

    // ── Le fil d'Ariane ──────────────────────────────────────────────────────────────────────────

    function crumb(text, go) {
        var el = document.createElement(go ? 'button' : 'span');
        el.textContent = text;
        el.title = text;
        if (go) { el.type = 'button'; el.addEventListener('click', go); }
        else el.setAttribute('aria-current', 'location');
        return el;
    }

    /** Le bouton du fil d'Ariane s'efface avec son geste, et le clavier avec lui : la card où l'on arrive le reprend. */
    function land(card) {
        if (!card) return;
        if (!card.hasAttribute('tabindex')) card.tabIndex = -1;
        card.focus({ preventScroll: true });
    }

    function paint(queue) {
        var bar = queue.querySelector(':scope > .' + CRUMBS), root = rootOf(queue);
        if (!root) { if (bar) bar.remove(); return; }
        if (!bar) {
            bar = document.createElement('nav');
            bar.className = CRUMBS;
            bar.setAttribute('aria-label', 'Où vous êtes dans la file');
        }
        // Rien à redire : ne pas réécrire (l'observateur de la file rappelle cette fonction).
        var lots = lineage(root), names = lots.map(function (derived) { return nameOf(sourceOf(derived)); });
        if (bar.isConnected && bar.dataset.trail === JSON.stringify(names)) return;
        bar.dataset.trail = JSON.stringify(names);
        bar.textContent = '';
        bar.appendChild(crumb('Toute la file', function () {
            var source = sourceOf(lots[0]);
            leave(queue);
            land(source);
        }));
        lots.forEach(function (derived, i) {
            bar.appendChild(crumb(names[i], derived === root ? null : function () {
                var source = sourceOf(derived);          // au moment du clic : le suivi remplace les cards
                if (window.WamaQueue && source) WamaQueue.focusCard(source, { scroll: 'center' });
                land(source);
            }));
        });
        if (!bar.isConnected) queue.prepend(bar);
    }

    /** La lignée de la card choisie, en tête de son identité dans le volet droit (`WamaInspector`) — jamais
     *  au-dessus de la file : elle la ferait bouger sous le pointeur à chaque clic. */
    function nameLineage(card, host) {
        var names = queueOf(card) ? lineage(card).map(function (derived) { return nameOf(sourceOf(derived)); }) : [];
        if (!names.length) return;
        var line = document.createElement('div');
        line.className = 'wama-depth-lineage';
        line.textContent = names.join(' › ') + ' ›';
        line.title = line.textContent;
        host.prepend(line);
    }

    /** Un lot trop profond n'est jamais déplié sur place, même si le repli retenu le dit ouvert : au
     *  chargement, et pour un lot POSÉ ensuite (les cards nées, `queue-actions.js::showBornCards` —
     *  `WamaQueue.initPiles` lui rend son repli retenu juste après la pose). */
    function closeDeep(queue) {
        var root = rootOf(queue);
        queue.querySelectorAll(FOLD + '.show').forEach(function (el) {
            if (levelOf(el, root) <= LEVELS) return;
            el.classList.remove('show');
            queue.querySelectorAll('[data-bs-target="#' + el.id + '"]')
                .forEach(function (toggle) { toggle.setAttribute('aria-expanded', 'false'); });
        });
    }

    /** Ces changements de la file y ont-ils ajouté un lot repliable ? */
    function addsFold(mutations) {
        return mutations.some(function (m) {
            return Array.prototype.some.call(m.addedNodes, function (n) {
                return n.nodeType === 1 && (n.matches(FOLD) || !!n.querySelector(FOLD));
            });
        });
    }

    // ── Init ─────────────────────────────────────────────────────────────────────────────────────

    /** « Voir la card source » (`_card_processes_elsewhere.html`) : la card désignée, amenée et choisie. */
    document.addEventListener('click', function (e) {
        var link = e.target.closest && e.target.closest('[data-show-card]'), queue = link && queueOf(link);
        if (!queue || !window.WamaQueue) return;
        e.stopPropagation();
        var card = queue.querySelector('.wama-card[data-id="' + link.dataset.showCard + '"]:not(.is-batch)');
        if (card) WamaQueue.focusCard(card, { scroll: 'center', select: true });
        else if (window.WamaApp && WamaApp.toast) WamaApp.toast('La card source n’est pas dans ce que montre la file.', 'info');
    });

    function init() {
        // En CAPTURE : avant la mémoire du repli et « une pile ouverte à la fois » (`wama-queue.js`), que
        // cette ouverture-là ne concerne pas. Toute ouverture passe ici : clic, clavier, mise au point.
        document.addEventListener('show.bs.collapse', function (ev) {
            var queue = ev.target.matches(FOLD) && queueOf(ev.target);
            if (!queue || levelOf(ev.target, rootOf(queue)) <= LEVELS) return;
            ev.preventDefault();
            ev.stopPropagation();
            enter(lineage(ev.target).pop());
        }, true);
        document.querySelectorAll('[data-wama-queue]').forEach(function (queue) {
            var kept = null;
            try { kept = sessionStorage.getItem(memory(queue)); } catch (_) { /* rien de retenu */ }
            closeDeep(queue);
            var root = kept && Array.prototype.filter.call(queue.querySelectorAll(DERIVED),
                function (derived) { return lotOf(derived) === kept; })[0];
            if (root) enter(root); else if (kept) remember(queue, null);
            placeFeet(queue);
            // Après ce qui a changé la file (l'observateur passe une fois le geste fini, repli rendu).
            new MutationObserver(function (mutations) {
                if (addsFold(mutations)) closeDeep(queue);
                settle(queue);
                placeFeet(queue);
            }).observe(queue, { childList: true, subtree: true });
        });
    }

    window.WamaQueueDepth = { enter: enter, leave: leave, reveal: reveal, settle: settle, nameLineage: nameLineage,
                              sourceOfFoot: sourceOfFoot };

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
})();
