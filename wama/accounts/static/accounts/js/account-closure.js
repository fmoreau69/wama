/**
 * La fenêtre « Supprimer le compte » de la page des utilisateurs (2026-12-29) : elle lit ce que contient le compte
 * (`accounts:user-contents`, des comptes par famille), puis envoie le choix (`accounts:user-delete`).
 * Tout ce qui s'affiche s'écrit par `textContent`.
 */
(function (global) {
    'use strict';

    function plural(n, one, many) { return n + ' ' + (n > 1 ? many : one); }

    /** Les phrases qui disent ce que contient un compte et ce qu'il en adviendra : `[{text, strong, url}]`. */
    function describe(data) {
        var lines = [];
        function say(text, strong) { lines.push({ text: text, strong: !!strong }); }
        if (data.closing) {
            say('Sa suppression est en cours.', true);
            if (data.waiting) say(plural(data.waiting, 'élément partagé attend', 'éléments partagés attendent')
                + ' la réponse de la personne à qui sa reprise est proposée.');
            if (data.to_review) {
                say(plural(data.to_review, 'élément attend', 'éléments attendent') + ' d’être examiné' + (data.to_review > 1 ? 's' : '') + '.');
                if (data.review_url) lines.push({ text: 'Examiner ce qu’il laisse', url: data.review_url });
            }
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
            + ' : la voix ou le visage d’une personne, une protection ou une session du Lab.');
        function counted(rows) {
            return rows.map(function (p) {
                return p.label + ' (' + [p.total, p.shared ? 'dont ' + plural(p.shared, 'partagé', 'partagés') : '',
                    p.held ? 'dont ' + plural(p.held, 'protégé', 'protégés') : '',
                    p.examined === undefined || p.examined === p.total ? '' : (p.examined ? 'dont ' + p.examined : 'aucun') + ' à examiner'].filter(Boolean).join(', ') + ')';
            }).join(', ');
        }
        var personal = data.personal || [];
        var follow = personal.filter(function (p) { return p.becomes === 'follows'; });
        var rest = personal.filter(function (p) { return p.becomes !== 'follows'; });
        if (follow.length) say(counted(follow) + ' : examinés ou remis à la personne désignée, selon votre choix, les classeurs'
            + ' avec ce qu’ils rangent ; sinon ils partent avec le compte.'
            + (follow.some(function (p) { return p.held; }) ? ' Ce qui est protégé n’est transféré à personne.' : ''));
        if (rest.length) say(counted(rest) + ' : examinés avec le reste si vous le faites examiner ; sinon ils partent avec le compte.'
            + (rest.some(function (p) { return p.shared; }) ? ' Ce qui en est partagé n’est alors plus lisible par personne.' : ''));
        say('Ses réglages, ses profils et ses clés partent toujours avec le compte.');
        if (data.apps) say(plural(data.apps, 'app du bac à sable passe', 'apps du bac à sable passent')
            + ' à la personne désignée si elle est développeur, sinon à ses autres développeurs ou aux administrateurs ;'
            + ' celles qu’il développait seul sont examinées avec le reste si vous le faites examiner.');
        var alone = data.projects_alone || 0, held = (data.projects || 0) - alone;
        if (held) say(plural(held, 'projet reste à ses membres', 'projets restent à leurs membres')
            + ' : un administrateur en propose la propriété depuis la page « Projets ».');
        if (alone) say(plural(alone, 'projet n’a pas d’autre membre', 'projets n’ont pas d’autre membre')
            + ' : examiné avec le reste, remis à la personne désignée ou effacé, selon votre choix.');
        if (data.files) say('Fichiers dans son espace : ' + data.files + ' (' + data.size_mb + ' Mo). Ceux qu’aucun élément'
            + ' d’un autre compte n’utilise sont supprimés.');
        return lines;
    }

    function start() {
        var modal = document.getElementById('closeAccountModal'), form = document.getElementById('closeAccountForm');
        if (!modal || !form) return;
        var contents = form.querySelector('[data-contents]'), choices = form.querySelector('[data-choices]');
        var error = form.querySelector('[data-error]'), submit = form.querySelector('[type="submit"]');
        var recipient = form.elements.recipient, someone = form.querySelector('[data-someone]');
        var asked = form.querySelector('[data-personal]'), forced = form.querySelector('[data-forced]');
        var opened = null, reviewer = '', written = false, talks = false;

        function fail(text) { error.textContent = text || ''; error.classList.toggle('d-none', !text); }
        function follow() {
            var choice = form.elements.choice.value, review = choice === 'review';
            someone.classList.toggle('d-none', choice === 'erase');
            someone.querySelector('[data-someone-label]').textContent = review ? 'Qui est prévenu' : 'Qui reçoit';
            recipient.required = choice === 'transfer';
            asked.classList.toggle('d-none', choice !== 'transfer' || !talks);      // qui examine lit déjà chaque élément
            forced.classList.toggle('d-none', review);                              // et décide de chacun : rien à forcer
            if (!written) recipient.value = review ? reviewer : '';   // proposé pour examiner, jamais pour recevoir
        }
        form.addEventListener('change', follow);
        recipient.addEventListener('input', function () { written = !!recipient.value; });
        if (global.WamaShare && WamaShare.attachPeople) WamaShare.attachPeople(recipient);

        document.querySelectorAll('.delete-user-btn').forEach(function (button) {
            button.addEventListener('click', function () {
                var id = opened = button.dataset.userId;
                reviewer = ''; written = false;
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
                            if (line.url) {
                                var link = document.createElement('a');
                                link.href = line.url; link.textContent = line.text;
                                row.appendChild(link);
                            } else row.textContent = line.text;
                            if (line.strong) row.className = 'fw-semibold mt-1';
                            contents.appendChild(row);
                        });
                        reviewer = data.reviewer || '';
                        talks = (data.personal || []).some(function (p) { return p.becomes === 'asked'; });
                        follow();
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
