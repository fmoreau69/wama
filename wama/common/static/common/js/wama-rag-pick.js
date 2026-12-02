/**
 * WAMA — « DEPUIS MON RAG » : choisir des documents déjà au RAG comme CONTEXTE d'une card
 * (2026-12-02, décision de Fabien : « un sélecteur en modale à partir du RAG dans la card d'entrée
 * v4 des apps », `WAMA_MEMORY` 4ᵉ surface).
 *
 * Le bouton `[data-port-rag-pick]` vit dans le volet d'un port de CONTEXTE (`_context_port_mods.html`,
 * rendu quand `input_slots` marque le port `context`). La liste vient du serveur
 * (`common:rag_documents` : les documents du compte et ceux qu'on lui a partagés) ; chaque document
 * choisi est relu (`?pk=`) et entre dans l'input du port comme un fichier `.txt` — AJOUTÉ à ce que le
 * port tient déjà —, puis la card l'envoie comme tout fichier (`WamaApp.addToQueue`). La card garde
 * ainsi le contexte tel qu'il était au choix ; rien n'est nommé par app.
 *
 * Aucun texte venu du serveur n'est écrit en HTML : noms et auteurs passent par `textContent`.
 * Câblage par délégation (une card rendue plus tard, la modale du Studio, est couverte).
 */
(function (global) {
    'use strict';
    if (global.WamaRagPick) return;

    var URL = '/common/api/rag/documents/';

    function say(text, level) {
        var app = global.WamaApp || {};
        if (app.toast) app.toast(text, level || 'info'); else global.alert(text);
    }

    function stem(name) {
        // Les lettres de TOUTES les langues restent (« Procédure », pas « Proc dure ») : `\p{L}`.
        var base = String(name || 'document').replace(/\.[A-Za-z0-9]{1,5}$/, '');
        return (base.replace(/[^\p{L}\p{N}\s._-]+/gu, ' ').trim().slice(0, 60) || 'document') + '.txt';
    }

    /** Ajoute `files` à ce que l'input tient déjà (`WamaApp.injectFiles` REMPLACE). Un port tient
     *  des fichiers OU des désignations (médiathèque) : des documents désignés y seraient remplacés
     *  — c'est DIT, jamais tu. */
    function append(input, files) {
        var held = Array.prototype.slice.call(input.files || []);
        var app = global.WamaApp || {};
        var pointed = app.designationsOf ? app.designationsOf(input) : [];
        if (pointed.length) {
            say('Remplacés par les documents de votre RAG : '
                + pointed.map(function (d) { return d.name || d.path; }).join(', ')
                + ' (pris dans la médiathèque). Joignez-les à nouveau depuis le poste si besoin.', 'warning');
        }
        if (app.injectFiles) return app.injectFiles(input, held.concat(files));
        return false;
    }

    function build(documents) {
        var modal = document.createElement('div');
        modal.className = 'modal fade wama-rag-pick';
        modal.tabIndex = -1;
        var dialog = document.createElement('div');
        dialog.className = 'modal-dialog modal-dialog-centered modal-dialog-scrollable';
        var content = document.createElement('div');
        content.className = 'modal-content bg-body text-body-emphasis border-secondary';
        var head = document.createElement('div');
        head.className = 'modal-header border-secondary py-2';
        var title = document.createElement('h2');
        title.className = 'modal-title h6 mb-0';
        title.textContent = 'Depuis mon RAG — documents de contexte';
        head.appendChild(title);
        var body = document.createElement('div');
        body.className = 'modal-body';
        var hint = document.createElement('p');
        hint.className = 'small text-body-secondary';
        hint.textContent = "Le texte des documents choisis est joint à cette card, tel qu'il est aujourd'hui ; "
            + "il ne quitte pas votre RAG et n'y est pas modifié.";
        body.appendChild(hint);
        if (!documents.length) {
            var none = document.createElement('p');
            none.className = 'small mb-0';
            none.textContent = "Votre RAG ne contient encore aucun document (page « Mon RAG »).";
            body.appendChild(none);
        }
        documents.forEach(function (d) {
            var row = document.createElement('label');
            row.className = 'form-check d-flex align-items-center gap-2 mb-1';
            var box = document.createElement('input');
            box.type = 'checkbox';
            box.className = 'form-check-input';
            box.value = d.pk;
            box.dataset.name = d.name;
            var text = document.createElement('span');
            text.className = 'small text-truncate';
            text.textContent = d.name + (d.mine ? '' : ' — de ' + d.owner);
            row.appendChild(box);
            row.appendChild(text);
            body.appendChild(row);
        });
        var foot = document.createElement('div');
        foot.className = 'modal-footer border-secondary py-2';
        var cancel = document.createElement('button');
        cancel.type = 'button';
        cancel.className = 'btn btn-sm btn-outline-emphasis';
        cancel.textContent = 'Annuler';
        cancel.setAttribute('data-bs-dismiss', 'modal');
        var ok = document.createElement('button');
        ok.type = 'button';
        ok.className = 'btn btn-sm btn-primary';
        ok.textContent = 'Joindre à la card';
        ok.setAttribute('data-rag-pick-ok', '');
        foot.appendChild(cancel);
        foot.appendChild(ok);
        content.appendChild(head);
        content.appendChild(body);
        content.appendChild(foot);
        dialog.appendChild(content);
        modal.appendChild(dialog);
        return modal;
    }

    function open(input) {
        if (!input || !global.bootstrap) return;
        fetch(URL, { credentials: 'same-origin' })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                var modal = build(data.documents || []);
                document.body.appendChild(modal);
                var bs = global.bootstrap.Modal.getOrCreateInstance(modal);
                modal.querySelector('[data-rag-pick-ok]').addEventListener('click', function () {
                    var chosen = Array.prototype.slice.call(modal.querySelectorAll('input[type=checkbox]:checked'));
                    if (!chosen.length) { bs.hide(); return; }
                    Promise.all(chosen.map(function (box) {
                        return fetch(URL + '?pk=' + encodeURIComponent(box.value), { credentials: 'same-origin' })
                            .then(function (r) { return r.ok ? r.json() : null; })
                            .then(function (doc) {
                                if (!doc || !doc.text) return null;
                                return new File([doc.text], stem(doc.name), { type: 'text/plain' });
                            }).catch(function () { return null; });
                    })).then(function (files) {
                        var kept = files.filter(Boolean);
                        if (kept.length < chosen.length) say("Un document n'a pas pu être relu.", 'warning');
                        if (kept.length) append(input, kept);
                        bs.hide();
                    });
                });
                modal.addEventListener('hidden.bs.modal', function () { bs.dispose(); modal.remove(); });
                bs.show();
            })
            .catch(function () { say("La liste de votre RAG n'a pas pu être lue.", 'error'); });
    }

    document.addEventListener('click', function (event) {
        var button = event.target && event.target.closest ? event.target.closest('[data-port-rag-pick]') : null;
        if (!button) return;
        event.preventDefault();
        event.stopPropagation();
        var pane = button.closest('[data-port-pane]');
        var id = pane && pane.getAttribute('data-port-input');
        open(id ? document.getElementById(id) : null);
    });

    global.WamaRagPick = { open: open };
})(window);
