/**
 * WAMA — la recherche des deux MENUS de l'en-tête, « Applications » et le compte (2026-12-29).
 *
 * Demande de Fabien : *« pouvoir simplement taper le nom d'une page ou d'une app, qu'elle soit trouvée et
 * affichée et n'avoir qu'à cliquer dessus pour l'ouvrir »*. Le champ est le même dans les deux menus et cherche
 * la même liste : TOUTES les pages que ce compte peut ouvrir (`common:api_pages`, celle que lit l'assistant),
 * domaines compris (« Enhancer › Audio »). Tant que rien n'est tapé, le menu reste tel quel.
 *
 * La règle de réponse et la traduction viennent du moteur commun (`WamaSearch`) ; une traduction n'est demandée
 * que si rien ne porte le mot tapé. Clavier : ↓ entre dans les réponses, ↑ en revient, Entrée ouvre la première,
 * Échap vide le champ puis ferme le menu.
 *
 * MONTAGE : automatique sur `[data-wama-nav-search]` (un `<li>` en tête de menu, `includes/_nav_search.html`).
 */
(function () {
    'use strict';

    var SHOWN = 12;
    var pages = null;                  // la liste du compte, lue une fois par page, à la première ouverture

    function load(url) {
        pages = pages || fetch(url, { credentials: 'same-origin' })
            .then(function (r) { return r.ok ? r.json() : Promise.reject(r.status); })
            .then(function (said) { return said.pages; })
            .catch(function () { pages = null; return null; });
        return pages;
    }

    /** Les pages qui répondent, la mieux nommée d'abord ; une page que seule sa description désigne vient après. */
    function found(list, asked) {
        return list.map(function (page, i) {
            var ranks = [page.label].concat(page.aliases).map(asked.rank).filter(function (r) { return r !== null; });
            var best = ranks.length ? Math.min.apply(null, ranks) : asked.answers(page.description || '') ? 9 : null;
            return { page: page, rank: best, i: i };
        }).filter(function (hit) { return hit.rank !== null; })
          .sort(function (a, b) { return a.rank - b.rank || a.i - b.i; })
          .map(function (hit) { return hit.page; });
    }

    function mount(host) {
        var field = host.querySelector('input'), box = host.querySelector('[data-nav-results]');
        var menu = host.closest('.dropdown-menu'), owner = host.closest('.dropdown');
        if (!field || !box || !menu || !owner) { return; }
        var hits = 0;
        var asked = window.WamaSearch.session({ onTerms: paint, wanted: function () { return !hits; } });

        function rows() { return Array.prototype.slice.call(box.querySelectorAll('a.dropdown-item')); }

        function row(page) {
            var link = document.createElement('a');
            link.className = 'dropdown-item d-flex align-items-center';
            link.href = page.url;
            if (page.description) { link.title = page.description; }
            var icon = document.createElement('i');
            icon.className = (page.icon || 'fas fa-file') + ' fa-fw me-2';
            if (page.color) { icon.style.color = page.color; }
            var name = document.createElement('span');
            name.className = 'text-truncate';
            name.textContent = page.label;
            link.append(icon, name);
            return link;
        }
        function say(text) {
            var line = document.createElement('div');
            line.className = 'px-3 py-1 small text-body-secondary';
            line.textContent = text;
            box.append(line);
        }

        function paint() {
            asked.set(field.value);
            menu.classList.toggle('is-searched', !!asked.q);
            if (!asked.q) { hits = 0; box.textContent = ''; return; }
            load(host.dataset.wamaNavSearch).then(function (list) {
                if (!asked.q) { return; }
                box.textContent = '';
                if (!list) { say('La liste des pages n’a pas pu être lue.'); return; }
                var shown = found(list, asked);
                hits = shown.length;
                shown.slice(0, SHOWN).forEach(function (page) { box.append(row(page)); });
                if (!hits) { say('Aucune page de ce nom.'); }
                if (hits > SHOWN) { say('… et ' + (hits - SHOWN) + ' autres : précisez.'); }
                if (asked.said() && hits) { say(asked.said()); }
            });
        }

        field.addEventListener('input', paint);
        owner.addEventListener('shown.bs.dropdown', function () {
            load(host.dataset.wamaNavSearch);
            // Au doigt, le focus ouvrirait le clavier de l'écran par-dessus le menu.
            if (window.matchMedia('(pointer: fine)').matches) { field.focus(); }
        });
        owner.addEventListener('hidden.bs.dropdown', function () { field.value = ''; paint(); });

        // En CAPTURE sur `window`, comme les sous-menus de l'en-tête : Bootstrap capte sur le document le
        // clavier de ses menus, il passerait avant.
        window.addEventListener('keydown', function (ev) {
            var inField = ev.target === field, at = rows().indexOf(ev.target);
            if (!inField && at < 0) { return; }
            var to = null;
            if (ev.key === 'ArrowDown') {
                to = asked.q ? rows()[at + 1] || ev.target
                             : menu.querySelector(':scope > li:not([data-wama-nav-search]) .dropdown-item');
            } else if (ev.key === 'ArrowUp') { to = at > 0 ? rows()[at - 1] : field;
            } else if (ev.key === 'Enter' && inField) { to = rows()[0]; if (to) { to.click(); }
            } else if (ev.key === 'Escape' && field.value) { field.value = ''; paint(); to = field;
            } else { return; }
            ev.preventDefault();
            ev.stopPropagation();
            if (to) { to.focus(); }
        }, true);
    }

    function start() { document.querySelectorAll('[data-wama-nav-search]').forEach(mount); }
    if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', start); } else { start(); }
})();
