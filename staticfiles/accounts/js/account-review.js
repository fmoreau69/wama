/**
 * La page de revue d'un compte supprimé (2026-12-30) : garder ou rejeter chaque tuile, une card d'un lot, ou tout ce que la
 * barre de filtre laisse affiché. La décision est au serveur (`accounts/closure_review.decide`), par paquets.
 * Tout ce qui s'affiche s'écrit par `textContent`.
 */
(function (global) {
    'use strict';

    /** `keys` par paquets de `size` : une requête ne décide pas tout un compte. */
    function packs(keys, size) {
        var found = [];
        for (var i = 0; i < keys.length; i += size) found.push(keys.slice(i, i + size));
        return found;
    }

    /** Les portées offertes à TOUS les éléments `keys` (`{clé: [{value, label}]}`), dans l'ordre du premier. */
    function common(scopes, keys) {
        var lists = keys.map(function (key) { return scopes[key] || []; });
        return (lists[0] || []).filter(function (choice) {
            return lists.every(function (list) { return list.some(function (c) { return c.value === choice.value; }); });
        });
    }

    /** La question posée avant de décider : `{text, okLabel, danger, choice}` de `WamaApp.ask`. Plusieurs : cinq noms au plus.
     *  `about` : `{shared, protected}`, ce que l'élément est encore. */
    function question(keep, labels, offered, about) {
        about = about || {};
        var many = labels.length > 1, asked = {};
        var names = !many ? '' : labels.slice(0, 5).map(function (label) { return '\n• ' + label; }).join('')
            + (labels.length > 5 ? '\n… et ' + (labels.length - 5) + ' de plus' : '');
        if (!keep) {
            asked.text = many ? 'Rejeter ces ' + labels.length + ' éléments ? Ils sont effacés, sans retour possible ; leurs fichiers partent avec le compte.' + names
                : 'Rejeter « ' + labels[0] + ' » ? Il est effacé, sans retour possible ; ses fichiers partent avec le compte.'
                    + (about.shared ? '\nIl est encore partagé : il disparaît aussi chez toutes les personnes qui l’ont.' : '');
            asked.okLabel = 'Rejeter'; asked.danger = true;
            return asked;
        }
        asked.text = many ? 'Garder ces ' + labels.length + ' éléments ? Ils deviennent les vôtres'
            + (offered.length ? '.' : ' et restent privés : filtrez par famille pour en ouvrir plusieurs à un même niveau.') + names
            : 'Garder « ' + labels[0] + ' » ? Il devient le vôtre.'
                + (about.shared ? '\nIl reste partagé avec les personnes qui l’ont.' : '')
                + (about.protected ? '\nIl est protégé : sa protection le suit chez vous, et votre accord est enregistré.' : '');
        asked.okLabel = 'Garder'; asked.danger = false;
        if (offered.length) asked.choice = { label: 'Qui le verra', options: [{ value: 'private', label: 'Vous seul' }].concat(offered) };
        return asked;
    }

    function start() {
        var grid = document.getElementById('reviewGrid');
        if (!grid) return;
        var scopes = JSON.parse(document.getElementById('reviewScopes').textContent);
        var refused = document.querySelector('[data-review-refused]'), reasonsBox = document.querySelector('[data-review-reasons]'), count = document.querySelector('[data-count]');
        var bulk = document.querySelector('[data-review-bulk]'), busy = false;

        function tiles() { return Array.from(grid.querySelectorAll('[data-review-key]')); }
        function shown(tile) { return tile.offsetParent !== null; }
        function labelOf(place) {
            return place.dataset.reviewPart ? place.querySelector('span').textContent : place.dataset.id;
        }
        function post(keys, keep, scope, everywhere) {
            var body = new FormData();
            keys.forEach(function (key) { body.append('keys', key); });
            body.append('keep', keep ? '1' : '0');
            body.append('scope', scope || '');
            body.append('everywhere', everywhere ? '1' : '0');
            return fetch(grid.dataset.decideUrl, { method: 'POST', credentials: 'same-origin',
                headers: { 'X-CSRFToken': WamaApp.csrfToken() }, body: body }).then(function (r) { return r.json(); });
        }
        function working(on) {
            busy = on;
            grid.setAttribute('aria-busy', on ? 'true' : 'false');
            document.querySelectorAll('[data-decide], [data-bulk]').forEach(function (b) { b.disabled = on; });
        }

        /** Décide des `places` (`{clé: tuile ou ligne d'un lot}`), paquet après paquet ; ce qui est refusé reste, avec sa raison. */
        function decide(places, keep, scope, everywhere) {
            var keys = Object.keys(places), done = 0, reasons = [], last = null, parts = false, next = null;
            working(true);
            return packs(keys, Number(grid.dataset.atOnce) || 25).reduce(function (chain, pack) {
                return chain.then(function () { return post(pack, keep, scope, everywhere); }).then(function (res) {
                    if (!res.ok) throw new Error(res.reason || 'refusé');
                    last = res;
                    res.results.forEach(function (row) {
                        var place = places[row.key];
                        if (!row.done) { reasons.push(labelOf(place) + ' : ' + row.reason); return; }
                        done += 1;
                        if (place.dataset.reviewPart) parts = true;
                        next = place.nextElementSibling || place.previousElementSibling || next;
                        place.remove();
                    });
                });
            }, Promise.resolve()).catch(function (error) {
                reasons.push(error && error.message ? error.message : 'La demande n’est pas partie.');
            }).then(function () {
                working(false);
                reasonsBox.textContent = reasons.join('\n');
                refused.classList.toggle('d-none', !reasons.length);
                if (done) WamaApp.toast(done + (keep ? ' gardé(s).' : ' rejeté(s).'), 'success');
                if (last) count.textContent = Math.max(0, Number(count.textContent) - (parts ? 0 : done));
                // Une card sortie de son lot change la tuile ; et plus aucune tuile : les suivantes, ou la fin.
                if (last && last.finished) {
                    grid.textContent = 'Tout est décidé : le compte disparaît dès que plus rien n’attend.';
                    if (bulk) bulk.classList.add('d-none');
                } else if (last && !reasons.length && (parts || !tiles().length)) location.reload();
                else if (bulk) bulk.classList.toggle('d-none', !tiles().length);
                // Le clavier continue où il en était : la tuile décidée n'est plus là pour garder le focus.
                while (next && !shown(next)) next = next.nextElementSibling;
                var button = next && next.isConnected && next.querySelector(next.dataset.reviewKey ? '.wama-cat-actions [data-decide]' : '[data-decide]');
                if (button) button.focus();
            });
        }
        function ask(places, keep) {
            var keys = Object.keys(places);
            if (busy || !keys.length) return;
            // Une card d'un lot reçoit l'offre de son lot : même famille, même portée.
            var offers = keys.map(function (key) { return places[key].closest('[data-review-key]').dataset.reviewKey; });
            var alone = keys.length === 1 ? places[keys[0]].dataset : {};
            var offered = keep && !alone.shared && !alone.protected ? common(scopes, offers) : [];
            WamaApp.ask(question(keep, keys.map(function (key) { return labelOf(places[key]); }), offered, alone))
                .then(function (answer) { if (answer.ok) decide(places, keep, keep ? answer.choice : '', !keep && !!alone.shared); });
        }

        grid.addEventListener('click', function (event) {
            var button = event.target.closest('[data-decide]');
            if (!button) return;
            event.stopPropagation();
            var place = button.closest('[data-review-part]') || button.closest('[data-review-key]'), places = {};
            places[place.dataset.reviewPart || place.dataset.reviewKey] = place;
            ask(places, button.dataset.decide === 'keep');
        });
        document.querySelector('[data-review-reload]').addEventListener('click', function () { location.reload(); });
        if (bulk) bulk.addEventListener('click', function (event) {
            var button = event.target.closest('[data-bulk]');
            if (!button) return;
            var keep = button.dataset.bulk === 'keep', places = {};
            // Protégé ou encore partagé, un élément se décide à part : sa question en dit plus.
            tiles().filter(shown).forEach(function (tile) {
                var d = tile.dataset;
                if (!d.shared && !d.protected && !(keep ? d.cannotKeep : d.cannotReject)) places[d.reviewKey] = tile;
            });
            if (!Object.keys(places).length) { WamaApp.toast(keep ? 'Rien d’affiché ne se garde d’un bloc.' : 'Rien d’affiché ne se rejette d’un bloc.', 'info'); return; }
            ask(places, keep);
        });
    }

    global.WamaAccountReview = { packs: packs, common: common, question: question };
    if (global.document) document.addEventListener('DOMContentLoaded', start);
})(window);
