/**
 * La PROTECTION d'un élément dans la page (`ROADMAP §16.4bis`, 2026-12-29) — « Verrouillée », « Données
 * sensibles ».
 *
 *   • « Protection ▸ » : UNE entrée de menu (`entry`), la même pour une card, un lot, une sélection
 *     (`wama-card-menu.js`), un classeur (`wama-binders.js`) et une ligne de registre (`[data-protection]`).
 *   • La PASTILLE d'une card ou d'un lot protégé : un cadenas ET le nom du niveau.
 *
 * Aucune décision ici : le serveur (`services/protection.py`) dit le niveau, d'où il vient, ce que
 * l'élément peut porter et qui le règle.
 */
(function (global) {
    'use strict';

    var API = '/common/api/protection/';
    var ICONS = { locked: 'fa-lock', sensitive: 'fa-user-shield' };
    var states = new Map();                            // « famille|nature|clé » → {level, label}

    function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
    function queues() { return $$('[data-wama-dnd][data-card-protection-url]'); }
    function keyOf(coord) { return coord.join('|'); }
    function say(text, level) { if (global.WamaApp && WamaApp.toast) WamaApp.toast(text, level || 'info'); }

    function post(action, payload) {
        return fetch(API + action + '/', { method: 'POST', credentials: 'same-origin', body: JSON.stringify(payload),
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': WamaApp.csrfToken() } })
            .then(function (response) {
                return response.json().catch(function () { return {}; }).then(function (data) {
                    if (!response.ok) throw new Error(data.error || 'le serveur a répondu ' + response.status);
                    return data;
                });
            });
    }

    // ── L'état de ce que la page montre ─────────────────────────────────────────────────────────

    var MOST = 1000;                                                  // ce qu'une requête désigne au plus (le serveur)

    /** Relit ces éléments — UNE requête — puis repeint. Ce que le serveur dit fait foi. */
    function read(coords) {
        if (!coords.length) return Promise.resolve();
        if (coords.length > MOST) return read(coords.slice(0, MOST)).then(function () { return read(coords.slice(MOST)); });
        return post('read', { elements: coords }).then(function (data) {
            coords.forEach(function (coord) { states.delete(keyOf(coord)); });
            data.protected.forEach(function (row) {
                states.set(keyOf(row.slice(0, 3)), { level: row[3], label: row[4] });
            });
            paint();
            document.dispatchEvent(new CustomEvent('wama:protection-read'));
            return data;
        }).catch(function () { /* état non lu : la page garde ce qu'elle montre */ });
    }

    function cardCoord(card) { return WamaBinders.coordsOf([card])[0]; }
    function rowCoord(filing) { return [filing.dataset.binderFile, 'element', String(filing.dataset.pk)]; }
    function buttonCoord(button) { return [button.dataset.protection, 'element', String(button.dataset.pk)]; }

    /** Réécrite seulement si elle change : l'observateur de la file voit chaque ajout de nœud. */
    function paintCard(card) {
        var coord = cardCoord(card), state = coord && states.get(keyOf(coord));
        var chip = card.querySelector('.wama-protection-chip');
        if (((chip && chip.dataset.level) || '') === ((state && state.level) || '')) return;
        if (chip) chip.remove();
        if (!state) return;
        chip = document.createElement('span');
        chip.className = 'wama-chip wama-protection-chip';
        chip.dataset.level = state.level;
        chip.title = 'Protection : ' + state.label;
        var icon = document.createElement('i');
        icon.className = 'fas ' + ICONS[state.level];
        var label = document.createElement('span');
        label.className = 'wama-chip-label';
        label.textContent = state.label;
        chip.append(icon, label);
        var title = card.querySelector('[data-batch-field="title"]');
        if (title) title.closest('.filename').after(chip);
        else (card.querySelector('.wcv3-sec--settings .wcv3-out') || card).appendChild(chip);
    }

    function paintButton(button) {
        var state = states.get(keyOf(buttonCoord(button)));
        button.textContent = '';
        var icon = document.createElement('i');
        icon.className = 'fas ' + (state ? ICONS[state.level] : 'fa-lock-open');
        button.append(icon, ' ' + (state ? state.label : 'Protection…'));
    }

    function paint() {
        queues().forEach(function (queue) { $$('.wama-card', queue).forEach(paintCard); });
        $$('[data-protection]').forEach(paintButton);
    }

    function readQueue(queue) { return read(WamaBinders.coordsOf($$('.wama-card', queue))); }

    var missed = 0;

    /** « Protection… » suit « Classer dans… » sur chaque ligne de registre que le serveur dit protégeable. */
    function mountButtons() {
        var rows = $$('[data-binder-file]:not([data-protection-read])').slice(0, MOST);
        if (!rows.length) return;
        rows.forEach(function (filing) { filing.dataset.protectionRead = '1'; });
        return post('read', { elements: rows.map(rowCoord) }).then(function (data) {
            var known = data.known.map(keyOf);
            rows.filter(function (filing) { return known.indexOf(keyOf(rowCoord(filing))) >= 0; }).forEach(function (filing) {
                var button = document.createElement('button');
                button.type = 'button';
                button.className = filing.className;
                button.dataset.protection = filing.dataset.binderFile;
                button.dataset.pk = filing.dataset.pk;
                button.title = 'Ne pas partager, ne pas sortir de WAMA, ne pas faire lire à un modèle distant';
                filing.after(' ', button);
                paintButton(button);
            });
            read($$('[data-protection]').map(buttonCoord));
            mountButtons();                                           // le reste d'une très longue page
        }).catch(function () {
            // Un échec passager se retente deux fois ; la ligne garde ses autres gestes.
            missed += 1;
            if (missed < 3) rows.forEach(function (filing) { delete filing.dataset.protectionRead; });
        });
    }

    /** Une page de registre redessine ses lignes : les neuves reçoivent leur bouton. */
    function followRows() {
        mountButtons();
        var waiting = null;
        new MutationObserver(function () {
            clearTimeout(waiting);
            waiting = setTimeout(function () {
                if (document.querySelector('[data-binder-file]:not([data-protection-read])')) mountButtons();
            }, 200);
        }).observe(document.body, { childList: true, subtree: true });
    }

    // ── « Protection ▸ » ────────────────────────────────────────────────────────────────────────

    /** Une protection se propage (un lot à ses cards, une card à ce qu'on en tire) : tout l'écran se relit. */
    function readAll(coords) {
        queues().forEach(readQueue);
        read($$('[data-protection]').map(buttonCoord));
        document.dispatchEvent(new CustomEvent('wama:protection', { detail: { elements: coords } }));
    }

    /** Ce qu'un AUTRE tient se lui demande ; un administrateur lève seul ce que plus personne ne tient. */
    function askLift(coords) {
        return post('ask', { elements: coords }).then(function (done) {
            say(done.asked ? 'Demande envoyée : la réponse vous sera notifiée.'
                : done.level ? 'Cette protection est levée ; il reste « ' + done.label + ' ».' : 'Protection levée.',
                'success');
            readAll(coords);
            return done;
        }, function (error) { say(error.message, 'danger'); return null; });
    }

    function apply(coords, level, label) {
        return post('set', { elements: coords, level: level }).then(function (done) {
            say(done.label ? 'Protection : ' + done.label + '.' : level ? 'Protection : ' + label + '.'
                : 'Protection levée.', 'success');
            readAll(coords);
            return done;
        }, function (error) { say(error.message, 'danger'); return null; });
    }

    function choice(coords, level, label, held, allowed) {
        return { icone: held ? 'fas fa-check wama-cm-coche' : 'fas ' + (ICONS[level] || 'fa-lock-open'),
                 libelle: label, desactive: held || !allowed,
                 agir: function () { apply(coords, level, label); } };
    }

    function linesOf(coords) {
        // Une SÉLECTION se règle d'un geste : son état est celui de sa première card, les choix les mêmes.
        return post('read', { elements: [coords[0]], detail: true }).then(function (state) {
            var one = coords.length === 1;
            if (!state.offered.length) return [];
            var lines = [choice(coords, '', 'Aucune', one && !state.level, state.can_set)];
            state.offered.forEach(function (offer) {
                lines.push(choice(coords, offer.level, offer.label, one && state.level === offer.level, state.can_set));
                lines.push({ vide: true, libelle: offer.means });
            });
            if (one && state.from.length) {
                lines.push({ separateur: true });
                state.from.forEach(function (source) {
                    lines.push({ vide: true, libelle: '« ' + source.label + ' » vient de ' + source.name
                        + (source.holds ? ', qui le contient : elle se lève là' : ', dont il est tiré') });
                });
            }
            if (!state.can_set) lines.push({ separateur: true },
                                           { vide: true, libelle: 'Seul son propriétaire règle sa protection' });
            if (one && state.ask) {
                lines.push({ separateur: true },
                           { icone: 'fas ' + (state.ask.waiting ? 'fa-hourglass-half' : 'fa-hand'),
                             libelle: state.ask.waiting ? 'Demande de levée en attente' : state.ask.label,
                             desactive: state.ask.waiting, agir: function () { askLift(coords); } },
                           { vide: true, libelle: state.ask.means });
            }
            return lines;
        });
    }

    function entry(coords) {
        var states_ = coords.map(function (coord) { return states.get(keyOf(coord)); }).filter(Boolean);
        return { icone: 'fas ' + (states_.length ? ICONS[states_[0].level] : 'fa-lock-open'),
                 libelle: coords.length > 1 ? 'Protection (' + coords.length + ')' : 'Protection',
                 sous: [{ chargement: true }], videLibelle: 'Cet élément ne se protège pas',
                 charger: function () { return linesOf(coords); } };
    }

    function openFor(button) {
        var box = button.getBoundingClientRect(), coords = [buttonCoord(button)];
        WamaCardMenu.ouvrir(box.left, box.bottom + 4, [{
            chargement: true, charger: function () { return linesOf(coords); } }], 'Protection');
    }

    function start() {
        queues().forEach(function (queue) { WamaCardMenu.followQueue(queue, readQueue, paint); });
        followRows();
        document.addEventListener('click', function (ev) {
            var button = ev.target.closest && ev.target.closest('[data-protection]');
            if (button) { ev.preventDefault(); ev.stopPropagation(); openFor(button); }
        });
    }

    /** Le niveau de cette CARD, tel que la page l'a lu ('' : aucun). */
    function levelOf(card) {
        var coord = card && global.WamaBinders && cardCoord(card), state = coord && states.get(keyOf(coord));
        return state ? state.level : '';
    }

    global.WamaProtection = { entry: entry, read: read, levelOf: levelOf };

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
})(window);
