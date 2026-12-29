/**
 * Les CLASSEURS dans la page (`WAMA_COLLABORATION §4.9`, étape 1, 2026-12-24) — ranger sans déplacer.
 *
 *   • « Classer dans… » : UNE entrée de menu (`entry`), la même pour une card, un lot, une sélection
 *     (`wama-card-menu.js`) et une ligne de registre (`[data-binder-file]`). La coche dit « déjà classé »,
 *     un second clic retire — le geste de « Ajouter à la médiathèque… ».
 *   • La PASTILLE d'une card ou d'un lot classé : une teinte ET le nom, jamais la couleur seule.
 *   • Le FILTRE d'une file : il masque des entrées, le DIT au-dessus de la file, et se lève d'un clic.
 *   • L'ARBRE du volet gauche (`[data-wama-binders]`) : un clic filtre, un dépôt classe, un classeur
 *     déposé sur un autre s'y range ; « Tout lancer » lance ses cards, chacune dans sa file ; un classeur PARTAGÉ dit qui le voit, avant qu'on y classe.
 *
 * Glisser une card sur une card forme un LOT (`wama-queue-dnd.js`) : classer n'est donc jamais un geste
 * à l'intérieur de la file. Aucune décision ici : le serveur (`services/binders.py`) dit ce qui est
 * classé, ce qui se voit et le filtre en vigueur.
 */
(function (global) {
    'use strict';

    var API = '/common/api/binders/';
    var DRAG_TYPE = 'application/x-wama-binder';
    var HIDDEN = 'wama-binder-hidden';
    var states = new Map();                        // file → l'état rendu par le serveur

    function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
    function queues() { return $$('[data-wama-dnd][data-binders-url]'); }
    function surfaceOf(queue) {
        return new URL(queue.dataset.bindersUrl, location.href).searchParams.get('surface') || '';
    }
    function say(text, level) { if (global.WamaApp && WamaApp.toast) WamaApp.toast(text, level || 'info'); }
    function el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }
    function icon(name) { return el('i', 'fas ' + name); }

    function readJson(response) {
        return response.json().catch(function () { return {}; }).then(function (data) {
            if (!response.ok) {
                var refusal = new Error(data.error || 'le serveur a répondu ' + response.status);
                refusal.statement = data.statement;
                refusal.confirm = data.confirm;
                throw refusal;
            }
            return data;
        });
    }
    function post(url, payload) {
        return fetch(url, { method: 'POST', credentials: 'same-origin', body: JSON.stringify(payload),
                            headers: { 'Content-Type': 'application/json',
                                       'X-CSRFToken': WamaApp.csrfToken() } }).then(readJson);
    }

    /** UN geste, puis la page relue ; `null` et le motif affiché si le serveur refuse. Un geste qui DONNE À
     *  VOIR (classer, ranger ou créer dans un classeur partagé) est d'abord dit par le serveur : on fait
     *  valider avec qui on partage, puis on renvoie — ici, donc par tous les chemins de la page. De même le
     *  consentement d'un élément qui porte une personne. */
    function act(payload) {
        return post(API + 'act/', payload).then(function (done) {
            refresh();
            if (done.still_shared && done.still_shared.length) {
                say('Partage gardé, en partage direct, avec ' + done.still_shared.join(', ')
                    + ' : retirez-le par « Partager… » de l\'élément.', 'info');
            }
            if (done.not_shared) {
                say(done.not_shared + ' élément(s) protégé(s) : classé(s) ici, sans être partagé(s) avec le classeur.', 'info');
            }
            return done;
        }, function (error) {
            if (error.confirm && !payload.agreed) {
                return WamaApp.ask({ text: error.confirm, okLabel: 'Partager', danger: false }).then(function (answer) {
                    return answer.ok ? act(Object.assign({}, payload, { agreed: true })) : null;
                });
            }
            if (!error.statement || payload.consent) { say(error.message, 'danger'); return null; }
            return WamaApp.ask({ text: error.message + ' ' + error.statement, okLabel: 'Classer', danger: false,
                                 option: { label: 'Je valide ce consentement', checked: false } })
                .then(function (answer) {
                    if (answer.ok && answer.option) return act(Object.assign({}, payload, { consent: true }));
                    if (answer.ok) say('Rien n\'est classé : consentement non validé.', 'warning');
                    return null;
                });
        });
    }

    /** Le chemin d'un classeur, et QUI le voit s'il est partagé — dit avant d'y classer. */
    function pathOf(binder) { return binder.path + (binder.shared ? ' — visible par ' + binder.shared : ''); }

    /** « Partager… » : la fenêtre de tout WAMA ; rend la promesse de sa FERMETURE, l'arbre relu. */
    function share(binder) {
        return WamaShare.ouvrir('binders', binder.pk, binder.name, 'element').then(function (modal) {
            return modal && new Promise(function (resolve) {
                modal.addEventListener('hidden.bs.modal', function () { refresh(); resolve(true); }, { once: true });
            });
        });
    }

    // ── « Classer dans… » ────────────────────────────────────────────────────────────────────────

    /** Les coordonnées `[famille, nature, clé]` de cards — une card mère vaut son LOT. */
    function coordsOf(cards) {
        return cards.map(function (card) {
            var c = card.classList.contains('is-batch') ? WamaShare.coordonneesDuLot(card)
                                                        : WamaShare.coordonnees(card);
            return c && [c.surface, c.nature || 'element', String(c.pk)];
        }).filter(Boolean);
    }

    function askName(text, value) {
        return WamaApp.ask({ text: text, okLabel: 'Valider', danger: false,
                             input: { label: 'Nom', value: value || '' } })
            .then(function (answer) { return answer.ok && answer.value ? answer.value : null; });
    }

    function filingLines(coords) {
        return post(API + 'filed/', { elements: coords }).then(function (data) {
            var lines = data.binders.map(function (binder) {
                var all = binder.filed === coords.length, some = binder.filed > 0 && !all;
                return {
                    icone: all ? 'fas fa-check wama-cm-coche' : some ? 'fas fa-minus' : 'far fa-folder',
                    libelle: pathOf(binder) + (some ? ' (' + binder.filed + ' sur ' + coords.length + ')' : ''),
                    agir: function () {
                        act({ action: all ? 'unfile' : 'file', pk: binder.pk, elements: coords })
                            .then(function (done) {
                                if (done) say((all ? 'Retiré de « ' : 'Classé dans « ') + binder.name + ' »'
                                              + (done.shared ? ', visible par ' + done.shared : '') + '.', 'success');
                            });
                    },
                };
            });
            if (lines.length) lines.push({ separateur: true });
            lines.push({ icone: 'fas fa-folder-plus', libelle: 'Nouveau classeur…',
                         agir: function () { create(null, coords); } });
            return lines;
        });
    }

    function entry(coords) {
        return { icone: 'fas fa-folder-tree',
                 libelle: coords.length > 1 ? 'Classer ' + coords.length + ' éléments dans…' : 'Classer dans…',
                 sous: [{ chargement: true }], videLibelle: 'Classeurs indisponibles',
                 charger: function () { return filingLines(coords); } };
    }

    function openFiling(button) {
        var box = button.getBoundingClientRect();
        var coords = [[button.dataset.binderFile, 'element', button.dataset.pk]];
        WamaCardMenu.ouvrir(box.left, box.bottom + 4, [{
            chargement: true, charger: function () { return filingLines(coords); } }], 'Classer dans…');
    }

    /** `kind` : né avec son type (`binder_kinds`) — « Nouveau projet » crée le projet et son classeur du même nom. */
    function create(parent, coords, kind, title) {
        return askName(title || 'Nouveau classeur').then(function (name) {
            return name && act({ action: 'create', name: name, parent: parent, kind: kind || '', elements: coords || [] });
        }).then(function (done) {
            if (done) document.dispatchEvent(new CustomEvent('wama:binder-created'));
            return done;
        });
    }

    /** Les lignes du menu « Type » : libre, puis chaque type avec ce que le compte peut y désigner. */
    function kindLines(binder, after) {
        function choose(kind, more) {
            return act(Object.assign({ action: 'kind', pk: binder.pk, kind: kind.key }, more)).then(after || function () {});
        }
        return fetch(API + 'kinds/', { credentials: 'same-origin' }).then(readJson).then(function (data) {
            return data.kinds.map(function (kind) {
                var line = { icone: 'fas ' + (kind.key === binder.kind ? 'fa-check wama-cm-coche' : kind.icon),
                             libelle: kind.label };
                var lines = kind.subjects.map(function (subject) {
                    return { icone: 'fas ' + kind.icon, libelle: subject.name,
                             agir: function () { choose(kind, { subject: subject.key }); } };
                });
                if (kind.create_label) lines.push({ icone: 'fas fa-plus', libelle: kind.create_label, agir: function () {
                    askName(kind.create_label.replace('…', ''), binder.name).then(function (name) {
                        if (name) choose(kind, { new_name: name });
                    });
                } });
                if (kind.deposit_url) lines.push({ icone: 'fas fa-file-circle-plus', libelle: 'Déposer un jeu de données…',
                    agir: function () { location.href = kind.deposit_url; } });
                if (lines.length) line.sous = lines;
                else line.agir = function () { choose(kind, {}); };
                return line;
            });
        });
    }

    function chooseKind(binder, x, y, after) {
        return kindLines(binder, after).then(function (lines) {
            WamaCardMenu.ouvrir(x, y, lines, 'Type de « ' + binder.name + ' »');
        }, function (error) { say(error.message, 'danger'); });
    }

    // ── Les membres d'un projet, dans la fiche de son classeur ──

    /** Un geste sur un projet : le serveur dit d'abord ce qu'il ouvre, referme ou cède ; la page se relit ensuite. */
    function projectGesture(url, payload, okLabel, danger) {
        return post(url, payload).catch(function (error) {
            if (!error.confirm) throw error;
            return WamaApp.ask({ text: error.confirm, okLabel: okLabel, danger: danger }).then(function (answer) {
                return answer.ok ? post(url, Object.assign({}, payload, { agreed: true })) : null;
            });
        }).then(function (done) { if (done) location.reload(); return done; },
                function (error) { say(error.message, 'danger'); return null; });
    }
    /** `set` (ajouter, changer de rôle) ou `remove`. */
    function setMember(payload, okLabel) {
        return projectGesture('/common/api/projects/members/', payload, okLabel, payload.action === 'remove');
    }
    function bindMembers(box) {
        var project = box.dataset.projectMembers, form = box.querySelector('[data-member-add]');
        var whose = function (el) { return el.closest('[data-member]').dataset.member; };
        if (form) {
            WamaShare.attachPeople(form.elements.person);
            form.addEventListener('submit', function (ev) {
                ev.preventDefault();
                setMember({ action: 'set', project: project, person: form.elements.person.value, role: form.elements.role.value }, 'Ajouter');
            });
        }
        box.addEventListener('change', function (ev) {
            if (!ev.target.matches('[data-member-role]')) return;
            var select = ev.target;
            setMember({ action: 'set', project: project, person: whose(select), role: select.value }, 'Donner ce rôle').then(function (done) {
                if (done) return;                                 // refusé ou annulé : le rôle gardé se remontre
                Array.prototype.forEach.call(select.options, function (o) { o.selected = o.defaultSelected; });
            });
        });
        box.addEventListener('click', function (ev) {
            var gone = ev.target.closest('[data-member-remove]');
            if (gone) setMember({ action: 'remove', project: project, person: whose(gone) }, 'Retirer');
        });
    }

    /** Un bouton de la fiche ouvre son formulaire, dans la fiche même ; le refermer oublie la saisie. */
    function unfolds(button, form, first) {
        button.addEventListener('click', function () {
            form.hidden = !form.hidden;
            button.setAttribute('aria-expanded', String(!form.hidden));
            if (form.hidden) form.reset(); else form.elements[first].focus();
        });
    }

    /** « Transférer la propriété… » : la proposer à un membre, qui répond de son côté ; ou retirer la proposition. */
    var TRANSFER = '/common/api/projects/transfer/';
    function bindTransfer(form) {
        unfolds(document.querySelector('[data-project-cede]'), form, 'person');
        form.addEventListener('submit', function (ev) {
            ev.preventDefault();
            projectGesture(TRANSFER, { project: form.dataset.projectTransfer, person: form.elements.person.value }, 'Proposer', false);
        });
    }
    function bindOffer(box) {
        var button = box.querySelector('[data-project-offer-cancel]');
        if (button) button.addEventListener('click', function () {
            projectGesture(TRANSFER, { project: box.dataset.projectOffer, cancel: true });
        });
    }

    /** « Modifier le projet… » : son nom et sa description. */
    function bindProject(form) {
        unfolds(document.querySelector('[data-project-edit]'), form, 'name');
        form.addEventListener('submit', function (ev) {
            ev.preventDefault();
            // Ce qui a changé ICI, seulement : renvoyer l'autre champ déferait ce que quelqu'un vient d'y écrire.
            var changed = { project: form.dataset.projectForm };
            ['name', 'description'].forEach(function (key) {
                var field = form.elements[key];
                if (field.value !== field.defaultValue) changed[key] = field.value;
            });
            post('/common/api/projects/update/', changed)
                .then(function () { location.reload(); }, function (error) { say(error.message, 'danger'); });
        });
    }

    // ── « Tout lancer » ──────────────────────────────────────────────────────────────────────────

    function many(count, one, more) { return count + ' ' + (count > 1 ? more : one); }

    /** Les périmètres du menu ▾ d'une file, chacun avec ce qu'il lancerait dans CE classeur : ses cards ne sont
     *  pas à l'écran, le compte se dit donc avant. Ce qui ne partira pas aussi. */
    function launchLines(binder) {
        return fetch(API + binder.pk + '/launch/', { credentials: 'same-origin' }).then(readJson).then(function (plan) {
            var lines = [];
            plan.scopes.forEach(function (scope, i) {
                if (i === 1) lines.push({ separateur: true });
                lines.push({ icone: 'fas ' + (scope.key ? 'fa-angle-right' : 'fa-play'), desactive: !scope.count,
                             libelle: scope.label + ' (' + scope.count + ')',
                             agir: function () { launch(binder, scope); } });
            });
            if (plan.left.length) lines.push({ separateur: true });
            plan.left.forEach(function (row) { lines.push({ vide: true, libelle: 'À part : ' + leftText(row) }); });
            return lines;
        }).catch(function (error) { return [{ vide: true, libelle: error.message }]; });
    }
    function leftText(row) { return row.label + ', ' + many(row.count, 'card', 'cards') + ' (' + row.why + ')'; }

    /** Refaire une card réussie remplace son résultat : le SERVEUR le fait valider (409 `confirm`), au moment du
     *  clic — une card a pu finir depuis l'ouverture du menu. */
    function launch(binder, scope) {
        var url = API + binder.pk + '/launch/';
        return post(url, { scope: scope.key }).catch(function (error) {
            if (!error.confirm) throw error;
            return WamaApp.ask({ text: error.confirm, okLabel: 'Lancer', danger: true }).then(function (answer) {
                return answer.ok ? post(url, { scope: scope.key, agreed: true }) : null;
            });
        }).then(function (done) {
            if (!done) return;
            done.errors.forEach(function (e) { say(e.label + ' : ' + e.error, 'danger'); });
            var aside = done.left.map(leftText).join(' ; ');
            if (done.count) {
                say(many(done.count, 'card lancée', 'cards lancées') + ' : '
                    + done.families.map(function (f) { return f.label + ' ' + f.count; }).join(', ') + '.'
                    + (aside ? ' À part : ' + aside + '.' : ''), 'success');
            } else if (!done.errors.length) {
                say('Rien n\'est lancé : ' + (aside || 'plus aucune card dans ce périmètre') + '.', 'warning');
            }
            // Une file à l'écran se relit comme après son propre « Tout lancer ».
            if (done.count && queues().length) setTimeout(function () { location.reload(); }, 1200);
        }).catch(function (error) { say(error.message, 'danger'); });
    }

    function chooseLaunch(binder, x, y) {
        WamaCardMenu.ouvrir(x, y, [{ chargement: true, charger: function () { return launchLines(binder); } }],
                            'Tout lancer dans « ' + binder.name + ' »');
    }

    // ── La file : pastilles et filtre ────────────────────────────────────────────────────────────

    function byKey(state) {
        var found = {};
        state.binders.forEach(function (binder) { found[binder.pk] = binder; });
        return found;
    }

    /** La pastille d'une card (ou d'une mère) — réécrite seulement si elle change : l'observateur de la
     *  file voit chaque ajout de nœud, une réécriture sans fin s'y nourrirait d'elle-même. */
    function paintChips(card, pks, binders) {
        var shown = (pks || []).map(function (pk) { return binders[pk]; }).filter(Boolean);
        var signature = shown.map(function (b) { return b.pk + b.tone + b.name; }).join('|');
        var box = card.querySelector('.wama-binder-chips');
        if (((box && box.dataset.signature) || '') === signature) return;
        if (box) box.remove();
        if (!shown.length) return;
        box = el('span', 'wama-binder-chips');
        box.dataset.signature = signature;
        shown.forEach(function (binder) {
            var chip = el('span', 'wama-chip wama-binder-chip');
            chip.dataset.binderTone = binder.tone;
            chip.title = 'Classeur : ' + binder.path;
            chip.appendChild(el('i', 'wama-binder-dot'));
            chip.appendChild(el('span', 'wama-chip-label', binder.name));
            box.appendChild(chip);
        });
        var host = card.querySelector('.wcv3-sec--settings .wcv3-out')
            || card.querySelector('[data-batch-field="title"]');
        if (host && host.hasAttribute('data-batch-field')) host.closest('.filename').after(box);
        else (host || card).appendChild(box);
    }

    function paint(queue) {
        var state = states.get(queue);
        if (!state) return;
        var binders = byKey(state), kept = (state.filter.includes || []), masked = 0;
        function within(pks) { return (pks || []).some(function (pk) { return kept.indexOf(pk) !== -1; }); }
        $$('.wama-card[data-id]:not(.is-batch)', queue).forEach(function (card) {
            paintChips(card, state.items[card.dataset.id], binders);
        });
        $$('.batch-group[data-batch-id]', queue).forEach(function (group) {
            var mother = group.querySelector('.wama-card.is-batch');
            if (mother) paintChips(mother, state.batches[group.dataset.batchId], binders);
        });
        // Une ENTRÉE se garde entière : le lot classé, ou une seule de ses cards (dérivées comprises).
        Array.prototype.forEach.call(queue.children, function (item) {
            var own = item.dataset.batchId || item.dataset.entryBatchId;
            if (!own) return;
            var stays = !kept.length || within(state.batches[own])
                || $$('.wama-card[data-id]:not(.is-batch)', item).some(function (card) {
                    return within(state.items[card.dataset.id]);
                })
                || $$('[data-batch-id].batch-group', item).some(function (group) {
                    return within(state.batches[group.dataset.batchId]);
                });
            item.classList.toggle(HIDDEN, !stays);
            if (!stays) masked += 1;
        });
        if (global.WamaQueueDepth) WamaQueueDepth.settle(queue);
        paintBanner(queue, state.filter, masked);
    }

    function paintBanner(queue, filter, masked) {
        var banner = queue.previousElementSibling;
        if (!banner || !banner.classList.contains('wama-binder-banner')) banner = null;
        if (!filter.binder) { if (banner) banner.remove(); return; }
        if (!banner) {
            banner = el('div', 'wama-binder-banner');
            banner.setAttribute('role', 'status');
            queue.before(banner);
        }
        banner.textContent = '';
        banner.title = '« Lancer la file » et « Effacer la file » n\'agissent que sur ce qui est montré.';
        banner.appendChild(icon('fa-filter'));
        banner.appendChild(el('span', '', 'Classeur « ' + filter.name + ' », sous-classeurs compris'
            + (filter.level === 'everywhere' ? ' (partout)' : '') + ' — '
            + (masked ? masked + (masked > 1 ? ' entrées masquées' : ' entrée masquée') : 'rien de masqué')));
        var all = el('button', 'btn btn-link btn-sm p-0', 'Tout afficher');
        all.type = 'button';
        all.addEventListener('click', function () {
            // Un filtre qui vaut partout se lève ICI sans se lever ailleurs.
            act({ action: 'filter', surface: surfaceOf(queue), pk: filter.level === 'everywhere' ? 0 : null });
        });
        banner.appendChild(all);
    }

    /** Ce que la file MONTRE quand un classeur la filtre : `{name, ids}` — `null` sans filtre. Lu à l'écran :
     *  « Lancer la file » et « Effacer la file » n'agissent que sur ce qu'on voit (Fabien, 2026-12-24). */
    function shown(queue) {
        var state = states.get(queue);
        if (!state || !state.filter.binder) return null;
        return { name: state.filter.name, ids: global.WamaQueue.visibleCards(queue) };
    }

    function read(queue) {
        return fetch(queue.dataset.bindersUrl, { credentials: 'same-origin' }).then(readJson)
            .then(function (state) { states.set(queue, state); paint(queue); return state; })
            .catch(function () { /* état non lu : la file garde ce qu'elle montre */ });
    }

    // ── L'arbre du volet gauche ──────────────────────────────────────────────────────────────────

    function pageFilter(pk) {
        var here = queues();
        if (!here.length) return act({ action: 'filter', pk: pk });
        return Promise.all(here.map(function (queue) {
            return post(API + 'act/', { action: 'filter', surface: surfaceOf(queue), pk: pk });
        })).then(refresh, function (error) { say(error.message, 'danger'); });
    }

    function treeMenu(binder, tree, state, x, y) {
        var page = tree.dataset.pageUrl;
        var others = state.binders.filter(function (b) {
            return b.pk !== binder.pk && b.pk !== binder.parent
                && (b.path + ' › ').indexOf(binder.path + ' › ') !== 0;
        });
        var targets = others.map(function (b) {
            return { icone: 'far fa-folder', libelle: pathOf(b),
                     agir: function () { act({ action: 'move', pk: binder.pk, parent: b.pk }); } };
        });
        if (binder.parent) targets.unshift({ icone: 'fas fa-arrow-up', libelle: 'À la racine',
            agir: function () { act({ action: 'move', pk: binder.pk }); } });
        var entries = [{ icone: 'fas fa-folder-open', libelle: 'Ouvrir',
                         agir: function () { location.href = page + binder.pk + '/'; } }];
        if (queues().length) entries.push({ icone: 'fas fa-filter', libelle: 'Filtrer cette page',
            agir: function () { pageFilter(binder.pk); } });
        entries.push(
            { icone: 'fas fa-globe', libelle: 'Filtrer partout',
              agir: function () { act({ action: 'filter', pk: binder.pk }); } },
            { icone: 'fas fa-play', libelle: 'Tout lancer', sous: [{ chargement: true }],
              videLibelle: 'Lancement indisponible', charger: function () { return launchLines(binder); } },
            { separateur: true },
            { icone: 'fas fa-folder-plus', libelle: 'Nouveau sous-classeur…',
              agir: function () { create(binder.pk); } },
            { icone: 'fas fa-pen', libelle: 'Renommer…', agir: function () { rename(binder); } },
            { icone: 'fas fa-user-group', libelle: 'Partager…', agir: function () { share(binder); } });
        entries.push({ icone: 'fas fa-tag', libelle: 'Type', sous: [{ chargement: true }],
                       videLibelle: 'Types indisponibles', charger: function () { return kindLines(binder); } });
        if (targets.length) entries.push({ icone: 'fas fa-folder-tree', libelle: 'Ranger dans…', sous: targets });
        // Un classeur protège ce qu'il contient.
        if (global.WamaProtection) entries.push(WamaProtection.entry([['binders', 'element', String(binder.pk)]]));
        entries.push({ separateur: true },
            { icone: 'fas fa-trash', libelle: 'Supprimer le classeur…', danger: true,
              agir: function () { remove(binder); } });
        WamaCardMenu.ouvrir(x, y, entries, binder.name);
    }

    function rename(binder) {
        return askName('Renommer le classeur', binder.name).then(function (name) {
            return name && act({ action: 'update', pk: binder.pk, name: name });
        });
    }

    function remove(binder) {
        return WamaApp.ask({ text: 'Supprimer le classeur « ' + binder.name + ' » ? Ce qu\'il contient reste '
                                 + 'où il est ; ses sous-classeurs remontent d\'un cran.',
                             okLabel: 'Supprimer', danger: true })
            .then(function (answer) { return answer.ok ? act({ action: 'delete', pk: binder.pk }) : null; });
    }

    /** Ce qu'on tient au-dessus de l'arbre : un classeur, ou les cards de la file d'où part le geste. */
    function carriedCards() {
        var queue = document.querySelector('.wama-dnd-active[data-binders-url]');
        return queue ? coordsOf(WamaQueueDnd.selectedCards(queue).map(function (card) {
            return card.nodeType === 1 ? card
                : queue.querySelector('.wama-card[data-id="' + card + '"]:not(.is-batch)');
        }).filter(Boolean)) : [];
    }
    function isBinderDrag(ev) {
        return Array.prototype.indexOf.call(ev.dataTransfer.types || [], DRAG_TYPE) !== -1;
    }

    function treeRow(binder, tree, state) {
        var row = el('div', 'wama-binder-row');
        row.style.setProperty('--binder-depth', binder.depth);
        row.dataset.binderDepth = binder.depth;
        row.dataset.binderTone = binder.tone;
        var name = el('button', 'wama-binder-name');
        name.type = 'button';
        name.draggable = true;
        name.title = pathOf(binder) + (binder.kind_label ? ' — ' + binder.kind_label : '');
        var on = state.filter.binder === binder.pk;
        name.setAttribute('aria-pressed', on ? 'true' : 'false');
        name.appendChild(el('i', 'wama-binder-dot'));
        name.appendChild(el('span', '', binder.name));
        if (binder.kind_label) name.appendChild(icon(binder.icon + ' wama-binder-kind'));
        if (binder.shared) name.appendChild(icon('fa-user-group wama-binder-kind wama-binder-shared'));
        name.appendChild(el('small', '', String(binder.count)));
        name.addEventListener('click', function () {
            if (!queues().length) { location.href = tree.dataset.pageUrl + binder.pk + '/'; return; }
            pageFilter(!on ? binder.pk : state.filter.level === 'everywhere' ? 0 : null);
        });
        name.addEventListener('dragstart', function (ev) {
            ev.dataTransfer.effectAllowed = 'move';
            ev.dataTransfer.setData(DRAG_TYPE, String(binder.pk));
        });
        var more = el('button', 'wama-binder-more');
        more.type = 'button';
        more.title = 'Gestes du classeur';
        more.setAttribute('aria-label', 'Gestes du classeur ' + binder.name);
        more.appendChild(icon('fa-ellipsis'));
        more.addEventListener('click', function (ev) {
            ev.stopPropagation();
            var box = more.getBoundingClientRect();
            treeMenu(binder, tree, state, box.left, box.bottom + 4);
        });
        row.addEventListener('contextmenu', function (ev) {
            ev.preventDefault();
            ev.stopPropagation();
            treeMenu(binder, tree, state, ev.clientX, ev.clientY);
        });
        row.addEventListener('dragover', function (ev) {
            if (!isBinderDrag(ev) && !carriedCards().length) return;
            ev.preventDefault();
            ev.stopPropagation();
            ev.dataTransfer.dropEffect = 'move';
            row.classList.add('is-over');
        });
        row.addEventListener('dragleave', function () { row.classList.remove('is-over'); });
        row.addEventListener('drop', function (ev) {
            row.classList.remove('is-over');
            var moved = isBinderDrag(ev) ? Number(ev.dataTransfer.getData(DRAG_TYPE)) : 0;
            var coords = moved ? [] : carriedCards();
            if (!moved && !coords.length) return;
            ev.preventDefault();
            ev.stopPropagation();
            if (moved === binder.pk) return;
            var held = state.binders.filter(function (b) { return b.pk === moved; })[0];
            if (held && held.parent === binder.pk) return;                  // il y est déjà
            act(moved ? { action: 'move', pk: moved, parent: binder.pk }
                      : { action: 'file', pk: binder.pk, elements: coords }).then(function (done) {
                if (moved) return;
                if (done) say(done.added ? done.added + ' classé' + (done.added > 1 ? 's' : '') + ' dans « '
                                           + binder.name + ' »' + (done.shared ? ', visible par ' + done.shared : '')
                                           + '.' : 'Déjà dans « ' + binder.name + ' ».', 'success');
            });
        });
        row.append(name, more);
        return row;
    }

    function paintTree(tree, state) {
        var host = tree.querySelector('[data-binder-tree]');
        host.textContent = '';
        if (!state.binders.length) {
            host.appendChild(el('p', 'wama-explorer-empty', 'Aucun classeur. Rangez-y cards, lots et éléments sans les déplacer.'));
            return;
        }
        state.binders.forEach(function (binder) { host.appendChild(treeRow(binder, tree, state)); });
        matchTree(tree);
    }

    // ── La recherche de l'explorateur, dans ses classeurs (2026-12-25) ───────────────────────────
    var searched = '', searchedAlso = [];        // la requête, et ses traductions (`WamaSearch`)

    /** Ne laisse que les classeurs dont le nom porte la recherche, et ceux qui les contiennent ; la section
     *  repliée se déplie le temps de la recherche. Rend combien de noms répondent. */
    function matchTree(tree) {
        var found = 0, parents = 0;                 // lu à rebours : un parent est moins profond, et avant
        $$('.wama-binder-row', tree).reverse().forEach(function (row) {
            var depth = Number(row.dataset.binderDepth);
            var named = !!searched && WamaSearch.matches(row.querySelector('.wama-binder-name > span').textContent, searched, searchedAlso);
            if (named) found += 1;
            if (named || depth < parents) parents = depth;
            else if (searched) { row.classList.add('is-unmatched'); return; }
            row.classList.remove('is-unmatched');
        });
        if (searched && found && !tree.open) { tree.open = true; tree.classList.add('is-search-open'); }
        if (!searched && tree.classList.contains('is-search-open')) {
            tree.open = false;
            tree.classList.remove('is-search-open');
        }
        return found;
    }
    function search(query, also) {
        searched = String(query || '').trim();
        searchedAlso = also || [];
        return $$('[data-wama-binders]').reduce(function (sum, tree) { return sum + matchTree(tree); }, 0);
    }

    // ── Lecture ──────────────────────────────────────────────────────────────────────────────────

    function refresh() { return paintTrees(queues().map(read)); }

    /** L'arbre du volet, d'après les lectures des files (`reads`) — la sienne sur une page sans file. */
    function paintTrees(reads) {
        var trees = $$('[data-wama-binders]');
        if (!trees.length) return Promise.all(reads);
        var first = reads.length ? reads[0]
            : fetch(API, { credentials: 'same-origin' }).then(readJson).catch(function () { return null; });
        return first.then(function (state) {
            if (state) trees.forEach(function (tree) { paintTree(tree, state); });
        });
    }

    function start() {
        var reads = [], starting = true;               // `followQueue` lit chaque file en la prenant
        queues().forEach(function (queue) {
            WamaCardMenu.followQueue(queue, function () {
                var done = read(queue);
                if (starting) reads.push(done);
            }, function () { paint(queue); });
        });
        starting = false;
        $$('[data-wama-binders]').forEach(function (tree) {
            // La flèche est celle des arbres voisins : jsTree la dessine d'après ces deux noms.
            var arrow = function () {
                tree.firstElementChild.classList.toggle('jstree-open', tree.open);
                tree.firstElementChild.classList.toggle('jstree-closed', !tree.open);
            };
            tree.open = localStorage.getItem('wama-binders-open') !== '0';
            arrow();
            tree.addEventListener('toggle', function () {
                arrow();
                if (searched) return;                   // dépliée par la recherche, pas par vous
                localStorage.setItem('wama-binders-open', tree.open ? '1' : '0');
            });
        });
        document.addEventListener('click', function (ev) {
            var filing = ev.target.closest && ev.target.closest('[data-binder-file]');
            if (filing) { ev.preventDefault(); ev.stopPropagation(); openFiling(filing); return; }
            var fresh = ev.target.closest && ev.target.closest('[data-binder-new]');
            if (fresh) {
                ev.preventDefault();
                create(Number(fresh.dataset.binderNew) || null);
            }
        });
        $$('[data-project-members]').forEach(bindMembers);
        $$('[data-project-form]').forEach(bindProject);
        $$('[data-project-transfer]').forEach(bindTransfer);
        $$('[data-project-offer]').forEach(bindOffer);
        if (window.WamaAdditions) WamaAdditions.on('binder', function (row) { create(null, [], row.args.kind, row.label); });
        paintTrees(reads);
    }

    global.WamaBinders = { entry: entry, coordsOf: coordsOf, act: act, create: create, rename: rename,
                           remove: remove, share: share, chooseKind: chooseKind, chooseLaunch: chooseLaunch, refresh: refresh, shown: shown, search: search };

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
})(window);
