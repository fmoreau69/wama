/**
 * WAMA — la recherche des deux MENUS de l'en-tête, « Applications » et le compte (2026-12-29).
 *
 * Demande de Fabien : *« pouvoir simplement taper le nom d'une page ou d'une app, qu'elle soit trouvée et
 * affichée et n'avoir qu'à cliquer dessus pour l'ouvrir »*. Le champ est le même dans les deux menus et cherche
 * la même liste : TOUTES les pages que ce compte peut ouvrir (`common:api_pages`, celle que lit l'assistant),
 * domaines compris (« Enhancer › Audio »). Tant que rien n'est tapé, le menu reste tel quel.
 *
 * Chaque réponse dit d'où elle vient (décision de Fabien, le même jour : *« on précise juste à quel menu
 * appartiennent les résultats »*) : celles du menu ouvert d'abord, les autres sous « Ailleurs dans WAMA » avec le
 * nom de leur menu. Le menu d'une page est dit par le serveur (`navigation.NAV_MENUS`).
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
    var KEPT_FOR_SECOND = 4;           // le second groupe reste visible quand le premier est long
    var DESCRIBED = 9;                 // le rang d'une page que seule sa description désigne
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
            var best = ranks.length ? Math.min.apply(null, ranks) : asked.answers(page.description || '') ? DESCRIBED : null;
            return { page: page, rank: best, i: i };
        }).filter(function (hit) { return hit.rank !== null; })
          .sort(function (a, b) { return a.rank - b.rank || a.i - b.i; });
    }

    /** Les réponses en groupes `[{title, own, hits}]`, celui du menu ouvert d'abord. L'autre ne passe devant que s'il
     *  porte le NOM demandé et pas ce menu : le nom exact, ou un nom là où ce menu n'a qu'une description — sinon
     *  Entrée ouvrirait la mauvaise page. Une liste qui ne dit pas ses menus reste d'un seul tenant. */
    function arrange(hits, menu) {
        function here(hit) { return hit.page.menu === undefined || hit.page.menu === menu; }
        var own = hits.filter(here), others = hits.filter(function (hit) { return !here(hit); });
        var elsewhere = { title: 'Ailleurs dans WAMA', own: false, hits: others };
        if (!own.length || !others.length) { return own.length ? [{ title: '', own: true, hits: own }] : others.length ? [elsewhere] : []; }
        var mine = own[0].rank, theirs = others[0].rank;
        var first = (theirs === 0 && mine > 0) || (theirs < DESCRIBED && mine === DESCRIBED);
        return first ? [elsewhere, { title: 'Dans ce menu', own: true, hits: own }]
                     : [{ title: '', own: true, hits: own }, elsewhere];
    }

    /** Combien de réponses montrer de chaque groupe, `SHOWN` en tout. */
    function shares(groups) {
        var second = groups[1] ? groups[1].hits.length : 0;
        var first = Math.min(groups[0] ? groups[0].hits.length : 0, SHOWN - Math.min(second, KEPT_FOR_SECOND));
        return [first, Math.min(second, SHOWN - first)];
    }

    function mount(host) {
        var field = host.querySelector('input'), box = host.querySelector('[data-nav-results]');
        var menu = host.closest('.dropdown-menu'), owner = host.closest('.dropdown');
        if (!field || !box || !menu || !owner) { return; }
        var hits = 0;
        var asked = window.WamaSearch.session({ onTerms: paint, wanted: function () { return !hits; } });

        function rows() { return Array.prototype.slice.call(box.querySelectorAll('a.dropdown-item')); }

        function row(page, own) {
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
            var place = [own ? '' : page.place, page.note].filter(Boolean).join(' · ');
            if (place) {
                var tag = document.createElement('span');
                tag.className = 'ms-auto ps-3 small text-body-secondary flex-shrink-0';
                tag.dataset.navPlace = '';
                tag.textContent = place;
                link.append(tag);
            }
            return link;
        }
        function head(title) {
            var line = document.createElement('div');
            line.className = 'dropdown-header small';
            line.dataset.navGroup = '';
            line.textContent = title;
            box.append(line);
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
                var groups = arrange(shown, host.dataset.navMenu), share = shares(groups);
                groups.forEach(function (group, g) {
                    if (group.title) { head(group.title); }
                    group.hits.slice(0, share[g]).forEach(function (hit) { box.append(row(hit.page, group.own)); });
                });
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

    window.WamaNavSearch = { found: found, arrange: arrange, shares: shares };

    function start() { document.querySelectorAll('[data-wama-nav-search]').forEach(mount); }
    if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', start); } else { start(); }
})();
