/**
 * La fenêtre « Supprimer le compte » de la page des utilisateurs (2026-12-29) : elle lit ce que contient le compte
 * (`accounts:user-contents`, des comptes par famille), puis envoie le choix (`accounts:user-delete`).
 * Tout ce qui s'affiche s'écrit par `textContent`.
 */
(function (global) {
    'use strict';

    function plural(n, one, many) { return n + ' ' + (n > 1 ? many : one); }

    /** Les phrases qui disent ce que contient un compte et ce qu'il en adviendra : `[{text, strong}]`. */
    function describe(data) {
        var lines = [];
        function say(text, strong) { lines.push({ text: text, strong: !!strong }); }
        if (data.closing) {
            say('Sa suppression est en cours.', true);
            if (data.waiting) say(plural(data.waiting, 'élément partagé attend', 'éléments partagés attendent')
                + ' la réponse de la personne à qui sa reprise est proposée.');
            (data.left || []).forEach(function (row) { say(plural(row.count, 'élément', 'éléments') + ' : ' + row.reason + '.'); });
            say('Réactiver le compte annule la suppression ; ce qui est déjà parti ne revient pas.');
        }
        if (!data.total) say('Il ne contient aucun élément.');
        (data.families || []).forEach(function (f) {
            say(f.label + ' : ' + f.total + (f.shared ? ' (dont ' + plural(f.shared, 'partagé', 'partagés') + ')' : ''));
        });
        if (data.shared) say(plural(data.shared, 'élément est partagé', 'éléments sont partagés')
            + ' : rien n’est retiré à ceux qui les ont reçus, et l’un d’eux est invité à en devenir propriétaire.', true);
        if (data.held) say(plural(data.held, 'élément ne se transfère pas', 'éléments ne se transfèrent pas')
            + ' : la voix ou le visage d’une personne, une protection, une session du Lab ou une exécution du Studio.');
        if ((data.personal || []).length) say('Partent avec le compte : ' + data.personal.map(function (p) {
            return p.label + ' (' + p.total + (p.shared ? ', dont ' + plural(p.shared, 'partagé', 'partagés') : '') + ')';
        }).join(', ') + ', ses réglages, ses profils et ses clés.' + (data.personal.some(function (p) { return p.shared; })
            ? ' Ce qui en est partagé n’est plus lisible par personne.' : ''));
        if (data.projects) say(plural(data.projects, 'projet reste à ses membres', 'projets restent à leurs membres')
            + ' : un administrateur en propose la propriété depuis la page « Projets ».');
        if (data.files) say('Fichiers dans son espace : ' + data.files + ' (' + data.size_mb + ' Mo). Ceux qu’aucun élément'
            + ' d’un autre compte n’utilise sont supprimés.');
        return lines;
    }

    function start() {
        var modal = document.getElementById('closeAccountModal'), form = document.getElementById('closeAccountForm');
        if (!modal || !form) return;
        var contents = form.querySelector('[data-contents]'), choices = form.querySelector('[data-choices]');
        var error = form.querySelector('[data-error]'), submit = form.querySelector('[type="submit"]');
        var recipient = form.elements.recipient, opened = null;

        function fail(text) { error.textContent = text || ''; error.classList.toggle('d-none', !text); }
        function follow() {
            var transfer = form.elements.choice.value === 'transfer';
            recipient.classList.toggle('d-none', !transfer);
            recipient.required = transfer;
        }
        form.addEventListener('change', follow);
        if (global.WamaShare && WamaShare.attachPeople) WamaShare.attachPeople(recipient);

        document.querySelectorAll('.delete-user-btn').forEach(function (button) {
            button.addEventListener('click', function () {
                var id = opened = button.dataset.userId;
                form.reset(); follow(); fail('');
                form.querySelector('[data-name]').textContent = button.dataset.username;
                contents.textContent = 'Lecture de ce que contient le compte…';
                choices.classList.add('d-none'); submit.disabled = true;
                bootstrap.Modal.getOrCreateInstance(modal).show();
                fetch('/accounts/users/' + id + '/contents/', { credentials: 'same-origin' })
                    .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
                    .then(function (data) {
                        if (opened !== id) return;             // une autre ligne a été ouverte entre-temps
                        contents.textContent = '';
                        describe(data).forEach(function (line) {
                            var row = document.createElement('div');
                            row.textContent = line.text;
                            if (line.strong) row.className = 'fw-semibold mt-1';
                            contents.appendChild(row);
                        });
                        choices.classList.remove('d-none'); submit.disabled = false;
                    })
                    .catch(function () { if (opened === id) fail('Ce que contient le compte n’a pas pu être lu : rien n’est supprimé.'); });
            });
        });

        form.addEventListener('submit', function (event) {
            event.preventDefault();
            submit.disabled = true; fail('');
            fetch('/accounts/users/' + opened + '/delete/', { method: 'POST', credentials: 'same-origin',
                headers: { 'X-CSRFToken': WamaApp.csrfToken() }, body: new FormData(form) })
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    if (data.success) { location.reload(); return; }
                    submit.disabled = false; fail(data.error);
                })
                .catch(function () { submit.disabled = false; fail('La demande n’est pas partie : rien n’est supprimé.'); });
        });
    }

    global.WamaAccountClosure = { describe: describe };
    if (global.document) document.addEventListener('DOMContentLoaded', start);
})(window);
