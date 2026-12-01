/**
 * wama-direct.js — la page « DIRECT », premier onglet de toute app (2026-11-28 ; décisions de
 * Fabien du 25/11 : une page d'arrivée en premier onglet, nommée « Direct », composée en briques ;
 * du 28/11 : la card d'entrée vit dans Direct ET dans la file, qui ne change pas ; après un ajout,
 * on reste sur Direct). Spec : `CARD_DESIGN §11.8` exigence 6.
 *
 * Ce que Direct reçoit est DÉCLARÉ (`volet.DIRECT_BRICKS`, une case par brique rendue par le socle) :
 * des briques du centre, suivies par leur marque `data-wama-brick` — aujourd'hui la card d'entrée.
 *
 * UNE card, pas deux : la card d'entrée est une BRIQUE (`data-wama-brick="entry_card"`), qu'une
 * page ne rend qu'une fois — ses identifiants sont ceux que le JS de l'app et la voie d'import
 * attendent. Elle SUIT l'onglet montré : posée dans Direct quand Direct est montré, rendue à sa
 * place dans la file sinon (un repère reste à sa place). Les fichiers joints, la consigne, l'état
 * du temps réel la suivent, puisque c'est le même élément — le geste de la disposition commune, qui
 * DÉPLACE ses briques (`wama-panel-layout.js`), jamais ne les recopie.
 *
 * Ce que le module fait aussi : il RETIENT l'onglet de la session (une page rechargée après
 * « Ajouter à la file » rouvre Direct) ; il retire l'onglet d'une page sans card d'entrée.
 * L'onglet d'ARRIVÉE (première visite) est décidé au serveur (`navigation.landing_tab`).
 *
 * ⚠ Une page que le compte a DISPOSÉE (`wama-panel-arranged`) range la card dans la grille du
 * centre : la disposition la porte, Direct ne la déplace pas (la grille suit l'onglet de la file).
 */
(function (global) {
    'use strict';

    var pane = document.getElementById('direct-pane');
    var tab = document.getElementById('direct-tab');
    var queuePane = document.getElementById('queue-pane');
    var queueTab = document.getElementById('queue-tab');
    if (!pane || !tab || !queuePane || !queueTab) return;
    // Les CASES de Direct, une par brique DÉCLARÉE (`volet.DIRECT_BRICKS`, rendues par le socle) :
    // chacune reçoit les éléments que leur pièce commune marque `data-wama-brick="<clé>"`.
    var slots = Array.prototype.slice.call(pane.querySelectorAll('[data-direct-slot]'));
    var MEMORY = 'wama.tab.' + (pane.getAttribute('data-page') || global.location.pathname);

    /** La page est-elle disposée, ou va-t-elle l'être au chargement ? La déclaration que lit la
     *  disposition commune (`#wama-panel-layout`, `arranged`), puis sa marque une fois montée. */
    var declared = false, withdrawn = false;
    try {
        var source = document.getElementById('wama-panel-layout');
        var config = source ? JSON.parse(source.textContent) : null;
        declared = !!(config && config.arranged);
        // Une brique de Direct que le compte a RETIRÉE de la page (`removed`, 2026-12-01) : Direct le
        // dit, au lieu de renvoyer à la file où elle n'est plus.
        var gone = (config && config.layout && config.layout.removed) || [];
        var keys = slots.map(function (s) { return s.getAttribute('data-direct-slot'); });
        withdrawn = (config && config.slots || []).some(function (s) {
            return gone.indexOf(s.id) >= 0 && keys.indexOf(s.kind) >= 0;
        });
    } catch (e) { declared = false; }
    function arranged() { return declared || document.body.classList.contains('wama-panel-arranged'); }

    /** Le domaine montré par la page (une app à plusieurs domaines) — '' sinon. */
    function shownDomain() {
        var active = document.querySelector('.tab-pane[data-domain].active');
        return active ? active.getAttribute('data-domain') || '' : '';
    }

    /** Les briques que Direct reçoit, chacune avec sa case : `[{card, slot}]`, dans l'ordre déclaré. */
    function placed() {
        var out = [];
        slots.forEach(function (slot) {
            var key = slot.getAttribute('data-direct-slot');
            document.querySelectorAll('[data-wama-brick="' + key + '"]').forEach(function (card) {
                out.push({ card: card, slot: slot });
            });
        });
        return out;
    }
    function cards() { return placed().map(function (p) { return p.card; }); }

    /** Les briques dans Direct : celles du domaine montré seulement, les autres masquées. */
    function toDirect() {
        if (arranged()) return;
        var domain = shownDomain();
        placed().forEach(function (p) {
            var card = p.card, slot = p.slot;
            if (!slot.contains(card)) {
                var home = document.createComment('wama-direct-home');
                card.parentNode.insertBefore(home, card);
                card._wamaDirectHome = home;
                slot.appendChild(card);
            }
            var other = domain && card.getAttribute('data-wama-brick-domain')
                && card.getAttribute('data-wama-brick-domain') !== domain;
            if (other && !card.hidden) { card.hidden = true; card._wamaDirectHid = true; }
            unfold(card, true);
        });
    }

    /** La card d'une app à résultat EN DIRECT se DÉPLIE dans Direct (2026-12-01, décision de
     *  Fabien, « à la DeepL ») : l'entrée et le résultat côte à côte (`wama-input-slots.css`,
     *  `is-unfolded`). Une card sans zone de résultat (`data-wama-live-result`) reste telle quelle. */
    function unfold(card, on) {
        var has = !!card.querySelector('[data-wama-live-result]');
        card.classList.toggle('is-unfolded', !!on && has);
    }

    /** Les cards rendues à leur place, dans la file. */
    function toHome() {
        cards().forEach(function (card) {
            var home = card._wamaDirectHome;
            if (home && home.parentNode) {
                home.parentNode.insertBefore(card, home);
                home.parentNode.removeChild(home);
            }
            card._wamaDirectHome = null;
            if (card._wamaDirectHid) { card.hidden = false; card._wamaDirectHid = false; }
            unfold(card, false);
        });
    }

    function remember(which) {
        try { global.sessionStorage.setItem(MEMORY, which); } catch (e) { /* stockage indisponible */ }
    }
    function recalled() {
        try { return global.sessionStorage.getItem(MEMORY); } catch (e) { return null; }
    }
    function show(button) {
        if (global.bootstrap && global.bootstrap.Tab) global.bootstrap.Tab.getOrCreateInstance(button).show();
    }

    document.addEventListener('shown.bs.tab', function (event) {
        var target = event.target && event.target.getAttribute('data-bs-target');
        if (target === '#direct-pane') { toDirect(); remember('direct'); }
        else if (target === '#queue-pane') { toHome(); remember('queue'); }
    });

    // La disposition se monte (page disposée, ou cadenas ouvert) : elle range la card dans sa grille,
    // Direct la lui laisse — repères retirés, rien n'est plus déplacé.
    new MutationObserver(function () {
        if (!arranged()) return;
        cards().forEach(function (card) {
            var home = card._wamaDirectHome;
            if (home && home.parentNode) home.parentNode.removeChild(home);
            card._wamaDirectHome = null;
            unfold(card, false);
        });
    }).observe(document.body, { attributes: true, attributeFilter: ['class'] });

    function start() {
        // Une page sans card d'entrée n'a pas de Direct : l'onglet part, la file s'ouvre.
        if (!cards().length) {
            var item = tab.closest('li');
            if (tab.classList.contains('active')) show(queueTab);
            (item || tab).remove();
            pane.remove();
            return;
        }
        var note = pane.querySelector('[data-direct-arranged]');
        var removedNote = pane.querySelector('[data-direct-removed]');
        if (note) note.hidden = !arranged() || (withdrawn && !!removedNote);
        if (removedNote) removedNote.hidden = !withdrawn;
        pane.querySelectorAll('[data-direct-to-queue]').forEach(function (link) {
            link.addEventListener('click', function (e) { e.preventDefault(); show(queueTab); });
        });
        var again = recalled();
        if (again === 'queue' && tab.classList.contains('active')) { show(queueTab); return; }
        if (again === 'direct' && !tab.classList.contains('active')) { show(tab); return; }
        if (tab.classList.contains('active')) toDirect();
    }
    // Après la disposition commune, qui se pose au même moment (`wama-panel-layout.js`) : une page
    // disposée garde sa card dans la grille, les autres la prêtent à Direct.
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { setTimeout(start, 0); });
    else setTimeout(start, 0);

    global.WamaDirect = { toDirect: toDirect, toHome: toHome };
})(window);
