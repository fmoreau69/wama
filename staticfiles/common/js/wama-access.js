/**
 * wama-access.js — DEMANDER un accès, CRÉER au bac à sable (2026-12-28, `WAMA_VOLETS §3-ter`) : les deux « + » qui
 * font entrer une application, où qu'ils soient (l'explorateur, le menu Applications).
 *
 *   [data-wama-request-access]   demander un métier ou une application du bac à sable qu'on n'a pas ;
 *   [data-wama-create-sandbox]   créer une application au bac à sable (qui développe seulement).
 *
 * Ce qui se demande et d'où une app peut naître vient du serveur (`accounts.access_options`,
 * `sandbox.creation_choices`) ; la boîte est celle de WAMA (`WamaApp.ask`). Rien n'est écrit ici.
 */
(function (global) {
    'use strict';
    var me = document.currentScript, urls = me ? me.dataset : {};

    function say(text, type) { global.WamaApp.toast(text, type || 'info'); }
    function read(url) {
        return fetch(url, { credentials: 'same-origin' }).then(function (r) {
            return r.json().then(function (data) { if (!r.ok) throw new Error(data.error || 'HTTP ' + r.status); return data; });
        });
    }
    function send(url, fields) {
        var form = new FormData();
        Object.keys(fields).forEach(function (key) { form.append(key, fields[key]); });
        return global.WamaApp.csrfFetch(url, global.WamaApp.csrfToken(), { method: 'POST', body: form }).then(function (r) { return r.json(); });
    }
    function failed(error) { say('Impossible — ' + (error && error.message || error), 'danger'); }

    function requestAccess() {
        return read(urls.accessUrl).then(function (found) {
            var waiting = [], options = [];
            [['role', 'Un métier', found.roles, 'key', 'label'],
             ['app', 'Une application du bac à sable', found.apps, 'app', 'app_label']].forEach(function (kind) {
                kind[2].forEach(function (row) {
                    if (row.pending) { waiting.push(row[kind[4]]); return; }
                    options.push({ value: kind[0] + ':' + row[kind[3]], label: row[kind[4]], group: kind[1] });
                });
            });
            if (!options.length) { say(waiting.length ? 'Déjà demandé : ' + waiting.join(', ') + '.' : 'Vous avez déjà tous les accès.'); return; }
            return global.WamaApp.ask({
                text: 'Demander un accès. Un métier ouvre ses applications ; un administrateur répond, vous êtes prévenu.'
                    + (waiting.length ? '\nDéjà demandé : ' + waiting.join(', ') + '.' : ''),
                okLabel: 'Demander', danger: false,
                choice: { label: 'Ce que vous demandez', options: options },
                input: { label: 'Pourquoi (facultatif)', placeholder: 'ce que vous voulez en faire' },
            }).then(function (answer) {
                if (!answer.ok || !answer.choice) return;
                var at = answer.choice.indexOf(':'), kind = answer.choice.slice(0, at), fields = { reason: answer.value };
                fields[kind] = answer.choice.slice(at + 1);
                return send(kind === 'role' ? urls.roleUrl : urls.accessUrl, fields).then(function (said) {
                    if (said.done) say('Demande envoyée.', 'success');
                    else say('Impossible — ' + (said.reason || 'refusé'), 'danger');
                });
            });
        }).catch(failed);
    }

    function createSandbox() {
        return read(urls.sandboxUrl).then(function (found) {
            var options = found.manifests.map(function (row) {
                return { value: 'manifest:' + row.path, label: row.label, group: 'Une application neuve, depuis son manifeste' };
            }).concat(found.apps.map(function (row) {
                return { value: 'app:' + row.app, label: row.label, group: 'La jumelle d’une application' };
            }));
            return global.WamaApp.ask({
                text: 'Créer une application au bac à sable. L’application d’origine n’est jamais modifiée.',
                okLabel: 'Créer', danger: false, choice: { label: 'À partir de', options: options },
            }).then(function (answer) {
                if (!answer.ok || !answer.choice) return;
                var at = answer.choice.indexOf(':'), fields = {};
                fields[answer.choice.slice(0, at)] = answer.choice.slice(at + 1);
                return send(urls.sandboxUrl, fields).then(function (said) {
                    if (said.error) { say('Impossible — ' + (said.detail || said.error), 'danger'); return; }
                    say('Création lancée : une notification en dira la fin. L’application apparaît une fois WAMA relancé '
                        + 'par un administrateur.', 'success');
                });
            });
        }).catch(failed);
    }

    document.addEventListener('click', function (ev) {
        var asked = ev.target.closest && ev.target.closest('[data-wama-request-access], [data-wama-create-sandbox]');
        if (!asked) return;
        ev.preventDefault();
        ev.stopPropagation();
        if (asked.hasAttribute('data-wama-request-access')) requestAccess();
        else createSandbox();
    }, true);

    global.WamaAccess = { request: requestAccess, createSandbox: createSandbox };
})(window);
