/**
 * WAMA — gestes COMMUNS d'une ligne d'auteur : « Supprimer » et « Rendre système », le MÊME geste
 * pour toutes les familles d'un registre porté (skill, prononciation, thème, agencement, jeu de
 * données, fonction, pipeline… — `WAMA_COLLABORATION §4.8`, 2026-12-08).
 *
 * Chaque page de registre recopiait le même gestionnaire (confirmer, poster `{action, pk}` à
 * l'adresse des gestes de sa famille, recharger) : il vit ici, et le gabarit commun des gestes
 * (`common/_owned_row_gestures.html`) pose ce qu'il lit sur le bouton :
 *
 *   <button data-owned-gesture="delete" data-gestures-api="/common/registries/skills/gestures/"
 *           data-pk="12" data-confirm="Supprimer ce skill ?">Supprimer</button>
 *
 * `data-confirm` : la question que la PAGE pose (elle dit ce que le geste emporte) ; vide, aucune.
 * La page se recharge après le geste : elle est DÉRIVÉE, le serveur dit ce qui est vu et permis.
 * « Partager… » ouvre la modale commune (`wama-share.js`), « Demander la promotion » passe par
 * `wama-promotion.js` ; les gestes PROPRES d'une famille (copier, enregistrer, adopter) restent à
 * sa page. Délégué sur le document : une page dessinée par le navigateur en profite.
 *
 * « Copier = nommer » (décision de Fabien, `WAMA_COLLABORATION §4.8`, 2026-12-08) : copier ouvre la
 * MÊME petite modale pour tout élément — `copyName(nom)` la pose (`WamaApp.ask`), le nom de la source
 * proposé. Le garder fait de la copie SA version de l'élément ; en choisir un autre, un élément neuf.
 * Le lien à la source vit dans `copied_from`, côté serveur, jamais dans le nom. La page poste
 * ensuite sa copie avec `as_name`.
 *
 * `registryPage` (2026-12-30) : les gestes propres d'une page qui LISTE un registre à auteur — créer, enregistrer,
 * copier une ligne reçue, « Personnaliser » un élément système. Les skills et les prononciations les écrivaient chacune.
 */
(function (global) {
    'use strict';

    // Les briques communes de `wama-app-base.js` (montée globalement avant ce fichier) : la requête
    // CSRF, la confirmation et le message — rien n'est réécrit ici (relecture du 2026-12-09).
    var app = global.WamaApp;

    function say(msg, tone) { app.toast(msg, tone); }

    function post(url, payload) {
        return app.csrfFetch(url, app.csrfToken(), {
            method: 'POST', credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        }).then(function (r) { return r.json().catch(function () { return { error: 'réponse illisible' }; }); });
    }

    /** Poste le geste ; rend la réponse du serveur ({success} ou {error}). */
    function perform(url, action, pk) { return post(url, { action: action, pk: Number(pk) }); }

    /** La modale de copie : rend le nom choisi, ou null si l'on renonce. */
    function copyName(proposal) {
        return app.ask({ text: 'Copier dans les miens. Garder ce nom en fait votre version ; '
                               + 'un autre nom en fait un élément neuf.',
                         okLabel: 'Copier', danger: false,
                         input: { label: 'Nom de la copie', value: proposal || '' } })
            .then(function (res) { return res.ok ? (res.value || proposal || '') : null; });
    }

    /** La question de la page (`data-confirm`), par la confirmation commune ; vide, aucune. */
    function confirmed(question) {
        if (!question) { return Promise.resolve(true); }
        return app.ask({ text: question, okLabel: 'Confirmer' }).then(function (res) { return res.ok; });
    }

    document.addEventListener('click', function (ev) {
        var b = ev.target.closest && ev.target.closest('[data-owned-gesture]');
        if (!b) { return; }
        ev.preventDefault();
        ev.stopPropagation();          // le clic sur un geste n'ouvre pas le détail dans le volet
        confirmed(b.dataset.confirm).then(function (ok) {
            if (!ok) { return; }
            b.disabled = true;
            perform(b.dataset.gesturesApi, b.dataset.ownedGesture, b.dataset.pk).then(function (res) {
                if (res && res.success) { global.location.reload(); return; }
                say((res && res.error) || 'Échec', 'danger');
                b.disabled = false;
            })['catch'](function (e) { say('Échec : ' + e, 'danger'); b.disabled = false; });
        });
    });

    /**
     * Les gestes propres d'une page de registre à auteur, à l'adresse `api` : `create(form)` rend les champs du
     * formulaire `form`, `update(card)` ceux qu'une tuile modifie, `source(card)` ce qui désigne un élément système à
     * personnaliser. Une tuile porte `data-pk` (ligne d'un compte) et `data-name` ; un bouton `data-action` : `update`,
     * `copy`, `customize`. La page se recharge après le geste.
     */
    function registryPage(options) {
        var grid = document.querySelector('.wama-cat-grid');
        if (!options.api || !grid) { return; }
        function send(payload) {
            return post(options.api, payload).then(function (res) {
                if (res && res.success) { global.location.reload(); return; }
                say((res && res.error) || 'Échec', 'danger');
            })['catch'](function (e) { say('Échec : ' + e, 'danger'); });
        }
        function copy(card, designated) {
            copyName(card.dataset.name).then(function (name) {
                if (name !== null) { send(Object.assign({ action: 'copy' }, designated, { as_name: name })); }
            });
        }
        if (options.form) {
            options.form.addEventListener('submit', function (ev) {
                ev.preventDefault();
                send(Object.assign({ action: 'create' }, options.create(options.form)));
            });
        }
        grid.addEventListener('click', function (ev) {
            var b = ev.target.closest('button[data-action]');
            if (!b) { return; }
            ev.stopPropagation();          // le clic sur un geste n'ouvre pas le détail dans le volet
            var card = b.closest('.wama-cat-card'), pk = Number(card.dataset.pk);
            if (b.dataset.action === 'update') { send(Object.assign({ action: 'update', pk: pk }, options.update(card))); }
            if (b.dataset.action === 'copy') { copy(card, { pk: pk }); }
            if (b.dataset.action === 'customize') { copy(card, options.source(card)); }
        });
    }

    global.WamaOwnedGestures = { perform: perform, copyName: copyName, registryPage: registryPage };
})(window);
