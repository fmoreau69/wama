/**
 * wama-additions.js — les « + » de WAMA (2026-12-29, `WAMA_VOLETS §3-ter`). Ce qui s'ajoute, son nom et sa page viennent
 * du serveur (`common/additions.py`, `#wama-additions`) ; ici, le geste qui l'ouvre, où qu'il soit proposé :
 *
 *   data-wama-adds="binder project"   un bouton : une clé ouvre, plusieurs offrent un menu ; vide, tout le menu.
 *
 * Ouvrir : le formulaire de la page (`data-addition-form="<clé>"`), sinon le script qui l'a pris (`on`), sinon la page qui
 * l'a, par `#add=<clé>` — qu'un lien ou l'assistant peuvent donner aussi. Ouvrir n'ajoute rien : c'est à remplir.
 */
(function (global) {
    'use strict';
    var openers = {}, wanted = '', loaded = false, rows = null;

    function all() {
        var el = rows ? null : document.getElementById('wama-additions');
        if (el) rows = JSON.parse(el.textContent) || [];
        return rows || [];
    }
    function find(key) { return all().filter(function (row) { return row.key === key; })[0]; }

    function show(form) {
        if (form.classList.contains('modal')) { global.bootstrap.Modal.getOrCreateInstance(form).show(); return; }
        for (var up = form; up; up = up.parentElement) if (up.tagName === 'DETAILS') up.open = true;
        form.scrollIntoView({ block: 'center' });
        var field = Array.prototype.filter.call(form.querySelectorAll('input:not([type=hidden]), textarea, select, button, a[href], [tabindex]'),
            function (el) { return !el.disabled && el.offsetHeight; })[0];
        if (!field) form.tabIndex = -1;
        (field || form).focus({ preventScroll: true });
    }
    /** Ouvre l'ajout `key` SUR cette page, si elle l'a. */
    function here(key) {
        var row = find(key), form = row && document.querySelector('[data-addition-form="' + row.key + '"]');
        if (form) { show(form); return true; }              // la médiathèque a le sien ; ailleurs, la fenêtre commune
        if (row && openers[row.opener]) { openers[row.opener](row); return true; }
        return false;
    }
    function run(key) {
        var row = find(key);
        if (row && !here(key)) global.location.href = row.url;
    }
    function on(opener, open) {
        openers[opener] = open;
        if (loaded) followAddress();
    }
    /** L'adresse demande un ajout : il s'ouvre dès que la page l'a, une fois. */
    function followAddress() {
        var asked = /^#add=([\w-]+)$/.exec(global.location.hash);
        if (asked) {
            wanted = asked[1];
            global.history.replaceState(global.history.state, '', global.location.pathname + global.location.search);
        }
        if (wanted && here(wanted)) wanted = '';
    }

    function offer(button) {
        var keys = button.dataset.wamaAdds.split(' ').filter(Boolean);
        var found = keys.length ? keys.map(find).filter(Boolean) : all().filter(function (row) { return row.group; });
        if (found.length < 2) { if (found.length) run(found[0].key); return; }
        var lines = [], at = button.getBoundingClientRect();
        found.forEach(function (row, i) {
            if (i && row.group !== found[i - 1].group) lines.push({ separateur: true });
            lines.push({ icone: 'fas ' + row.icon, libelle: row.label, agir: function () { run(row.key); } });
        });
        global.WamaCardMenu.ouvrir(at.left, at.bottom + 2, lines, 'Ajouter');
    }
    document.addEventListener('click', function (ev) {
        var button = ev.target.closest && ev.target.closest('[data-wama-adds]');
        if (!button) return;
        ev.preventDefault();
        ev.stopPropagation();
        offer(button);
    }, true);
    // Un fichier amené sur l'ajout replié d'une page l'ouvre : la zone de dépôt est dedans (2026-12-31).
    document.addEventListener('dragenter', function (ev) {
        var folded = ev.target.closest && ev.target.closest('details[data-wama-brick="catalog_addition"]:not([open])');
        if (folded && ev.dataTransfer && Array.prototype.indexOf.call(ev.dataTransfer.types, 'Files') >= 0) folded.open = true;
    });
    global.addEventListener('hashchange', function () { wanted = ''; followAddress(); });   // une demande restée sans page s'oublie
    global.addEventListener('load', function () { loaded = true; followAddress(); });

    global.WamaAdditions = { on: on, run: run, here: here, all: all };
})(window);
