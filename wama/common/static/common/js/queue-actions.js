/**
 * WAMA — Gestionnaire générique d'actions de file d'attente
 *
 * DOMICILE UNIQUE des actions de card. Ce fichier héberge TOUTES les actions possibles d'une
 * card et les distribue selon le besoin de l'app : une app qui ne rend pas le bouton n'a rien à
 * désactiver, une app qui le rend n'a rien à câbler. Ajouter une action ici, jamais dans l'app.
 *
 * Actions gérées :
 *   ⧉ Dupliquer  → <button class="… duplicate-btn" data-duplicate-url="{% url 'app:duplicate' o.id %}">
 *   🗑 Supprimer  → <button class="… delete-btn"    data-delete-url="{% url 'app:delete' o.id %}">
 *   ⚙ Paramètres → <button class="… settings-btn"  data-id="{{ o.id }}">
 *                  + côté app, UNE ligne : WamaQueueActions.onSettings((id, btn) => …)
 *                  Posé dans TOUS les états de la card, en cours compris : ses `data-*` (brique
 *                  `card_gear`) sont ce que le volet et la modale lisent des réglages
 *                  (`WamaInspector.gearValues`). Une card en cours qui l'omettait (transcriber,
 *                  avatarizer jusqu'au 2026-10-21) montrait au volet d'autres réglages que les siens.
 *                  Enregistrer PENDANT le traitement est accepté par toutes les vues (2026-10-22) ;
 *                  RELANCER une card en cours se confirme ici (bloc « RELANCER UNE CARD EN COURS »).
 *
 * Actions de FILE (barre d'outils, `_queue_actions.html`) — l'app passe une URL, rien d'autre :
 *   ▶ Lancer la file  → data-queue-start-url  (start_url au partial)
 *   🗑 Effacer la file → data-queue-clear-url  (clear_url au partial ; confirmation par défaut)
 *   ⬇ Télécharger   → AUCUN JS : `download_url` au partial rend un <a href> (GET FileResponse)
 *
 * Hooks optionnels (une spécificité se DÉCLARE) — tous acceptent `{domain: '…'}` (ou `within`)
 * pour être scopés, la déclaration sans scope servant de défaut :
 *   WamaQueueActions.onDeleted((id, data, btn) => …)      résidu d'app après suppression (la file,
 *                                                         lot compris, se met à jour sans
 *                                                         rechargement de la page — 2026-09-15)
 *   WamaQueueActions.applyBatchState(group, batch, id)    ce que devient un lot quitté par une card
 *   …onBatchStarted((data, id, btn) => …)                 suite du ▶ de LOT
 *   …onBatchStartBody((btn) => ({…}))                     corps du POST du ▶ de LOT
 *   …onQueueStarted((data, btn) => …)                     suite du ▶ de FILE
 *   …onQueueStartBody((btn) => ({…}))                     corps du POST du ▶ de FILE
 *
 * ⚠ Les quatre derniers existent parce que LOT et FILE partagent un seul algorithme
 * (`groupAction`) : un étage ne peut pas offrir un contrat plus pauvre que l'autre sans
 * rendre certaines apps INPORTABLES. Voir le bloc « ACTIONS DE FILE » plus bas.
 *
 * POURQUOI ⚙ N'EST PAS UN POST (et pourquoi la brique s'arrête au clic). Dupliquer et supprimer
 * SONT l'action : une URL, un POST, un rechargement — la brique peut tout faire. ⚙ ne fait
 * qu'OUVRIR une modale dont le contenu est propre à l'app (schéma, hooks decorate/collect/
 * onSaved de `WamaParams.settingsModal`). La brique possède donc exactement ce qui divergeait —
 * la GRAPHIE du bouton et la DÉLÉGATION du clic — et délègue l'ouverture à l'app. C'est le même
 * partage que `wama-cycle-button.js` : le bouton est commun, le verbe reste à l'app.
 *
 * Une SEULE délégation par action, posée sur le document. C'est ce qui satisfait l'intention de
 * CARD_DESIGN §3 (« un seul handler par file plutôt que N handlers ») : le mal visé y est le
 * double-fire né de N handlers accrochés par N apps, pas le fait que le sélecteur soit une
 * classe. Le nommage reste donc `.delete-btn`, symétrique de `.duplicate-btn` — deux boutons
 * voisins dans la même piste ACTIONS doivent porter le même genre de contrat (arbitrage Fabien,
 * 2026-08-22). Adopter `data-action` pour la seule suppression aurait fait cohabiter deux
 * contrats sur deux boutons côte à côte : moins homogène, pas plus.
 *
 * POURQUOI CETTE BRIQUE EXISTE (mesuré le 2026-08-22). La duplication, qui était déjà ici, est
 * uniforme sur 12 cards sur 12. La suppression, qui n'y était PAS, comptait SIX graphies pour
 * dix apps : `delete-btn` (6), `job-delete-btn` (converter ×2), `btn-delete-job` (avatarizer),
 * `js-audio-delete` et `js-delete-enhancement` (enhancer), `video-delete-btn` (imager vidéo),
 * et `data-action="delete"` sans classe (reader). Deux boutons côte à côte dans la même card,
 * l'un uniforme et l'autre éclaté : la divergence n'est pas une négligence de style, c'est la
 * conséquence mécanique de l'absence de brique.
 *
 * ⚙ A REFAIT LE MÊME PARCOURS (relevé du 2026-08-23). Six graphies pour dix apps :
 * `settings-btn` (anonymizer, composer, describer, imager image, synthesizer, transcriber),
 * `video-settings-btn` (imager vidéo), `job-settings-btn` (converter), `btn-settings-job`
 * (avatarizer), `js-open-settings` + `js-audio-settings` (enhancer), `data-action="settings"`
 * sans classe (reader). Exactement le compte de la suppression, pour exactement la même raison.
 *
 * ⚠ ET LA DIVERGENCE AVAIT DÉJÀ CONTAMINÉ UNE BRIQUE COMMUNE : le `cardSettings` par défaut de
 * `wama-inspector.js` devait porter en dur l'UNION des graphies
 * (`'.settings-btn, [data-action="settings"], .btn-settings-job, .job-settings-btn'`) pour
 * retrouver le bouton ⚙ d'une card quelle que soit l'app. Une liste de graphies d'apps écrite
 * dans le substrat est le symptôme le plus net qu'il manquait une brique ici : c'est le coût que
 * la divergence finit toujours par facturer au commun. Cette union se réduit à `.settings-btn`
 * une fois les 10 apps portées.
 */

(function () {
    'use strict';

    function getCsrf() {
        const m = document.cookie.match(/csrftoken=([^;]+)/);
        return m ? m[1] : '';
    }

    // `body` — corps JSON de la requête. Le défaut `{}` couvre la plupart des cas ; DEUX apps
    // mesurées font PORTER des réglages au lancement, et il a fallu deux relevés pour les voir :
    //   • enhancer AUDIO (relevé du 2026-08-27, niveau LOT) — son volet gauche est la surface de
    //     réglage vivante, appliquée à CHAQUE lancement (item comme lot) ;
    //   • synthesizer (relevé du 2026-08-29, niveau FILE) — `start_all` envoie un FormData et la
    //     vue le LIT (`views.py:922-929` : tts_model, language, voice_preset, speed, pitch,
    //     voice_reference…), donc « démarrer tout » y vaut aussi « appliquer à tout ».
    // Le porter en laissant le corps vide lancerait avec les valeurs stockées à la création — une
    // régression MUETTE. ⚠ Le commentaire d'avant disait « le SEUL cas mesuré » : il l'était au
    // niveau LOT, et je l'ai récrit comme une propriété des apps. Un relevé vaut pour le PÉRIMÈTRE
    // où il a été fait — le second étage n'avait jamais été regardé quand la phrase a été écrite.
    // ⚠⚠ ET LE HOOK NE SUFFISAIT PAS (2026-08-29, question de Fabien : « est-ce que le synthesizer
    // rentre proprement dans la brique ? »). Non — et le défaut était MUET des deux côtés :
    //   • `JSON.stringify(new FormData())` vaut `"{}"`. Un fournisseur de corps rendant un
    //     FormData (le seul moyen de porter `voice_reference`, un FICHIER) partait donc VIDE,
    //     sans erreur, sans warning ;
    //   • et même avec un objet plat, `request.POST` de Django reste vide sur un corps JSON —
    //     `synthesizer/views.py:922` ne lit QUE `request.POST`. Le lancement serait parti avec
    //     les valeurs stockées à la création, exactement la régression que le hook devait éviter.
    // Un FormData passe donc TEL QUEL, sans `Content-Type` : c'est le navigateur qui pose le
    // `multipart/form-data; boundary=…`, et l'écrire à la main casse le parsing côté Django.
    // *Ouvrir un point d'extension ne suffit pas : il faut vérifier que ce qu'une app y ferait
    // PASSE réellement.* Le hook seul aurait rendu le synthesizer « portable » sur le papier.
    function post(url, body) {
        const headers = { 'X-CSRFToken': getCsrf() };
        let payload;
        if (body instanceof FormData) {
            payload = body;                        // multipart : le navigateur pose la frontière
        } else {
            headers['Content-Type'] = 'application/json';
            payload = JSON.stringify(body || {});
        }
        return fetch(url, { method: 'POST', headers: headers, body: payload });
    }

    // Un 204 (No Content) est un succès sans corps : `r.json()` y lèverait. Les vues WAMA
    // répondent tantôt en JSON, tantôt en 204 — on accepte les deux plutôt que d'imposer une
    // graphie de réponse aux 10 apps (même raison que le repli `id`/`job_id`/`pk` du trou #24).
    function readResponse(r) {
        if (r.status === 204) return Promise.resolve({ success: true });
        return r.json().catch(function () { return { success: r.ok }; });
    }

    // ── Scoper une déclaration : par DOMAINE, jamais par sélecteur d'app ────────────────
    //
    // ⚠ REMPLACE `within: '#audio-enhancer-queue'` (2026-08-23). Ce `within` marchait, mais il
    // écrivait un id CSS d'app dans la déclaration d'une app — donc il ne se propageait pas : la
    // prochaine app à plusieurs domaines aurait dû inventer le sien. Le domaine, lui, est déjà
    // DÉCLARÉ (app_modes.py) et porté au DOM (`data-domain` sur la card et la card mère de lot),
    // donc la brique peut s'y scoper sans rien connaître d'aucune app.
    //
    // `within` reste accepté en ÉCHAPPATOIRE pour un cas qui ne serait pas un domaine — mais
    // aucun ne l'utilise, et en introduire un doit être un choix motivé, pas un réflexe.
    // Disposée en briques (`wama-panel-layout.js`), une page à plusieurs domaines a sorti sa barre et
    // sa file de leur onglet : la marque de brique que leur pièce commune pose dit alors leur domaine.
    function domainOf(el) {
        const host = el && (el.closest('[data-domain]') || el.closest('[data-wama-brick-domain]'));
        return host ? host.dataset.domain || host.dataset.wamaBrickDomain : null;
    }

    function matches(btn, o) {
        if (o.domain && domainOf(btn) !== o.domain) return false;
        if (o.within && !btn.closest(o.within)) return false;
        return true;
    }

    // Le plus SPÉCIFIQUE d'abord (domaine ou within), le défaut en dernier : sans cet ordre, une
    // déclaration sans scope masquerait une déclaration scopée écrite après elle.
    function pick(list, btn) {
        const scopes = list.filter(function (o) { return o.domain || o.within; });
        for (let i = 0; i < scopes.length; i++) {
            if (matches(btn, scopes[i])) return scopes[i].handler;
        }
        const defaults = list.filter(function (o) { return !o.domain && !o.within; });
        return defaults.length ? defaults[0].handler : null;
    }

    // ── ⧉ DUPLIQUER ────────────────────────────────────────────────────────────────────
    document.addEventListener('click', function (e) {
        const btn = e.target.closest('.duplicate-btn[data-duplicate-url]');
        if (!btn) return;

        const url = btn.dataset.duplicateUrl;
        if (!url) return;

        btn.disabled = true;
        const icon = btn.querySelector('i');
        if (icon) { icon.className = 'fas fa-spinner fa-spin'; }

        post(url)
        .then(readResponse)
        .then(function (data) {
            if (data.duplicated || data.success) {
                // Focus la card dupliquée après rechargement (WamaQueue.focusFromSession) —
                // comportement remonté du transcriber (03/08) : la repérer facilement,
                // surtout sortie/isolée d'un batch ou si elle n'atterrit pas en tête.
                if (data.duplicated && data.duplicated !== true && window.WamaQueue) {
                    window.WamaQueue.markFocus(data.duplicated, false);
                }
                location.reload();
            } else {
                alert(data.error || 'Duplication impossible');
                btn.disabled = false;
                if (icon) { icon.className = 'fas fa-copy'; }
            }
        })
        .catch(function () {
            alert('Erreur réseau lors de la duplication');
            btn.disabled = false;
            if (icon) { icon.className = 'fas fa-copy'; }
        });
    });

    // ── 🗑 SUPPRIMER ───────────────────────────────────────────────────────────────────
    //
    // ── Ce qui suit une suppression réussie ────────────────────────────────────────────
    //
    // ⚠ CORRECTION DU 2026-08-23 (remarque de Fabien, le jour même du premier jet). La première
    // version laissait CHAQUE app écrire sa propre suite via un hook, au motif d'une
    // « spécificité légitime ». **C'était faux, et la méthode qui m'y a mené est l'erreur que ce
    // dépôt répète de ne pas faire** : j'ai lu neuf NOMS DE FONCTIONS différents et j'en ai
    // déduit neuf comportements. Mises côte à côte, les neuf suites faisaient EXACTEMENT ceci —
    //
    //     batch_changed → recharger · retirer la card · retirer le groupe de lot s'il est vide ·
    //     remettre l'état vide · rafraîchir le compteur · signaler au gestionnaire de fichiers
    //
    // — un seul algorithme, recopié. La brique le tient donc elle-même, et l'app ne déclare plus
    // que le RÉSIDU. Le test du skill /brique (« que doit écrire la prochaine app ? ») passait de
    // douze lignes à une ou deux : c'est ce chiffre qui dit si une brique est une brique.
    //
    // CE QUI RESTE VRAIMENT À L'APP, ET POURQUOI CE N'EST PAS UNE SPÉCIFICITÉ. Arrêter le
    // polling de l'élément supprimé et rafraîchir un compteur d'en-tête. La brique ne peut pas
    // le faire tant que le poller vit dans une variable d'app — or `WamaApp.Poller` EXISTE et
    // n'est adopté que par 4 apps sur 10 (transcriber, enhancer, imager, reader ; mesuré le
    // 2026-08-23). Ce résidu n'est donc pas une divergence légitime : c'est **la trace d'un
    // mécanisme commun non encore adopté**, et il disparaîtra à mesure de son adoption. Le noter
    // ainsi, plutôt que « spécificité de l'app », est ce qui garde le chantier visible.
    const followUps = [];

    function onDeleted(handler, options) {
        if (typeof handler !== 'function') return;
        const o = options || {};
        followUps.push({ handler: handler, domain: o.domain || null, within: o.within || null });
    }

    // Spécifique d'abord, défaut ensuite — cf. le choix d'ouvreur côté ⚙, même règle. Le registre
    // (et non un slot unique) est indispensable : l'enhancer déclare DEUX suites, dans deux
    // fichiers JS séparés — un slot aurait laissé la seconde écraser la première en silence.
    function pickFollowUp(btn) { return pick(followUps, btn); }

    function notifyFileManager() {
        if (window.WamaFM && WamaFM.deleted) WamaFM.deleted();   // l'arborescence se rafraîchit
    }

    // ── RETIRER, c'est aussi décider du sort des fichiers (2026-10-01) ─────────────────────
    //
    // Décision de Fabien : retirer une card ne supprime plus son fichier (`MEDIA_STORAGE_TIERING`
    // D34) ; mais si c'était la DERNIÈRE card à l'utiliser, la confirmation DEMANDE s'il faut le
    // supprimer aussi — case DÉCOCHÉE par défaut. Les trois retraits (card, lot, « Tout effacer »)
    // passent ici, une fois :
    //   1. le serveur dit d'avance ce que le retrait LIBÉRERAIT (`api/released-files/preview/`,
    //      mêmes coordonnées `{surface, pk}` que le partage — `WamaShare.coordonnees`) ;
    //   2. la confirmation commune (`WamaApp.ask`) ne propose la case que s'il y en a ;
    //   3. après le retrait, la décision s'applique à CES chemins (`delete/` ou `keep/`), et le
    //      serveur revérifie chacun : un fichier repris entre-temps par une card est gardé.
    // Une app qui pose `data-confirm="false"` ne demande rien : ses fichiers libérés seront
    // annoncés par `released-files.js`, comme tout retrait qui ne passe pas par ici.
    const RELEASED_API = '/common/api/released-files/';

    // La file d'un bouton de barre, quand quelque chose la RÉDUIT : `{name, ids}` — ce qui la réduit, et
    // les cards montrées ; `null` quand elle est entière. « Lancer / Effacer la file » n'agissent que sur
    // elles (Fabien, 2026-12-24), quel que soit le filtre : un classeur (`WamaBinders.shown`), des
    // statuts ou la recherche (`WamaQueue.narrowedBy`, 2026-12-25 — « Tout effacer » sous une recherche
    // retirait aussi ce qu'elle masquait).
    function shownInQueue(btn) {
        const domain = domainOf(btn), names = [];
        let ids = [];
        document.querySelectorAll('[data-wama-dnd]').forEach(function (queue) {
            if (domain && domainOf(queue) !== domain) return;
            const binder = window.WamaBinders && WamaBinders.shown ? WamaBinders.shown(queue) : null;
            const others = window.WamaQueue && WamaQueue.narrowedBy ? WamaQueue.narrowedBy(queue) : [];
            (binder ? ['le classeur « ' + binder.name + ' »'] : []).concat(others).forEach(function (name) {
                if (names.indexOf(name) === -1) names.push(name);
            });
            ids = ids.concat(binder ? binder.ids
                : window.WamaQueue && WamaQueue.visibleCards ? WamaQueue.visibleCards(queue) : []);
        });
        return names.length ? { name: names.join(' et '), ids: ids } : null;
    }

    function removalTarget(btn, nature) {
        if (!window.WamaShare) return null;
        if (nature === 'element') {
            const card = btn.closest('.wama-card');
            const c = card && WamaShare.coordonnees(card);
            return c ? { surface: c.surface, pk: c.pk, nature: nature } : null;
        }
        if (nature === 'lot') {
            const c = WamaShare.coordonneesDuLot(btn);
            return c ? { surface: c.surface, pk: c.pk, nature: nature } : null;
        }
        // FILE : la surface se lit sur une card de la même file (même domaine que le bouton).
        // Le PÉRIMÈTRE choisi au menu ▾ (`?scope=` de l'adresse, 2026-10-29) : l'aperçu annonce
        // les fichiers de ce que l'effacement retire, pas ceux de toute la file.
        const domain = domainOf(btn);
        const address = btn.getAttribute('data-queue-clear-url') || '';
        const scope = new URL(address, window.location.href).searchParams.get('scope') || '';
        const hosts = document.querySelectorAll('.wama-card[data-preview-url], .wama-card [data-preview-url]');
        for (let i = 0; i < hosts.length; i++) {
            if (domain && domainOf(hosts[i]) !== domain) continue;
            const c = WamaShare.coordonnees(hosts[i]);
            if (c) return { surface: c.surface, pk: '', nature: 'queue', scope: scope, shown: shownInQueue(btn) };
        }
        return null;
    }

    // Rend `{files, rag, drawn, shared}` : les fichiers que le retrait libérera, les documents du RAG du
    // compte tirés de ce qui part (2026-12-25), ce qu'il en a tiré et qui reste (`drawn`, des noms) et
    // ce que dit le partage (`shared` : `{text, refused}` — cédé, pas supprimé) (2026-12-27).
    function previewFreedFiles(target) {
        const none = { files: [], rag: [], drawn: [], shared: {} };
        const unread = Object.assign({ unread: true }, none);      // la lecture a échoué : la fenêtre le dit
        if (!target) return Promise.resolve(none);
        const q = new URLSearchParams({ surface: target.surface, nature: target.nature, pk: target.pk,
                                        scope: target.scope || '' });
        const address = RELEASED_API + 'preview/?' + q.toString();
        return (target.shown ? post(address, { shown: target.shown.ids })
                             : fetch(address, { credentials: 'same-origin' }))
            .then(function (r) { return r.ok ? r.json() : unread; })
            .then(function (d) {
                return { unread: !!d.unread, files: d.files || [], rag: d.rag || [], drawn: d.drawn || [], shared: d.shared || {} };
            })
            .catch(function () { return unread; });
    }

    // La case de ce que l'utilisateur a TIRÉ de ce qui part (pistes, copies, extraits, assets, cards nées
    // de son résultat) : décochée — laissé tel quel, tout reste à lui (2026-12-27, `lineage.left_to`).
    // Partagée avec la page « Partages » (« Effacer partout »).
    function drawnExtras(drawn, verb) {
        if (!drawn || !drawn.length) return [];
        return [{ key: 'drawn', checked: false, details: drawn,
                  label: verb + ' aussi ' + (drawn.length === 1 ? 'l’élément que vous en avez tiré'
                      : 'les ' + drawn.length + ' éléments que vous en avez tirés') + ' — sinon '
                      + (drawn.length === 1 ? 'il reste' : 'ils restent') }];
    }

    // Rend `{ok, files, deleteFiles, rag, removeRag, drawn}` — `files` : ce que le retrait libérera,
    // `deleteFiles` : la case ; `rag` : les documents du RAG tirés de ce qui part, `removeRag` : la
    // seconde case. Décision de Fabien du 2026-12-25 : retirer une card ne retire rien du RAG (c'est
    // un geste à part) — la confirmation le DIT et DEMANDE, case décochée. `drawn` : la troisième, ce
    // qu'il en a tiré part aussi. Une entrée PARTAGÉE n'est pas supprimée : la fenêtre dit qu'il s'en
    // dessaisit, ou pourquoi il ne le peut pas maintenant (elle n'offre alors aucun geste).
    function confirmRemoval(btn, nature, defaultText) {
        const confirmAttr = btn.dataset.confirm;
        const nothing = { ok: true, files: [], deleteFiles: false, rag: [], removeRag: false, drawn: false };
        if (confirmAttr === 'false') return Promise.resolve(nothing);
        const seen = nature === 'queue' ? shownInQueue(btn) : null;
        const text = (confirmAttr || defaultText) + (seen ? '\n\nSeulement parmi ce que montre '
            + seen.name + ' : ce que le filtre masque reste dans la file.' : '');
        return previewFreedFiles(removalTarget(btn, nature)).then(function (found) {
            return askRemoval(found, text, { queue: nature === 'queue', filtered: !!seen });
        });
    }

    // LA fenêtre d'un retrait, à partir de ce que le serveur en a lu — celle de la file, du gestionnaire
    // de fichiers, de la médiathèque et du Lab (`WamaApp.confirmRemoval`, 2026-12-27). `queue` : toute
    // une file ; `filtered` : seulement ce qu'elle montre.
    function askRemoval(found, text, of) {
        const nothing = { ok: true, files: [], deleteFiles: false, rag: [], removeRag: false, drawn: false };
        of = of || {};
        const files = found.files || [], rag = found.rag || [], shared = found.shared || {};
        const drawn = found.drawn || [];
        // Une entrée est cédée OU supprimée ; une file, ou un lot partagé en partie, font les deux.
        const alone = !of.queue && !shared.partial;
        if (shared.refused) {
            const why = 'Rien n’est supprimé : ' + shared.refused + '.';
            if (window.WamaApp && WamaApp.toast) WamaApp.toast(why, 'warning'); else alert(why);
            return Promise.resolve(Object.assign({}, nothing, { ok: false }));
        }
        const question = (!shared.text ? text
            : alone ? shared.text : text + '\n\n' + shared.text)
            + (of.filtered && drawn.length ? '\n\nLa case ci-dessous, cochée, vaut aussi pour des '
                + 'cards que ce filtre masque.' : '')
            + (found.unread ? '\n\nWAMA n’a pas pu lire ce qui en dépend (partages, fichiers, éléments '
                + 'tirés de lui) : dans le doute, annulez et réessayez.' : '');
        if (!(window.WamaApp && WamaApp.ask)) {
            return Promise.resolve(Object.assign({}, nothing, { ok: window.confirm(question) }));
        }
        const one = files.length === 1;
        const option = files.length ? {
            label: one ? 'Supprimer aussi son fichier — plus aucune card ne l’utilisera'
                       : 'Supprimer aussi les ' + files.length + ' fichiers que plus aucune card n’utilisera',
            checked: false,
        } : null;
        // La case du RAG : la brique commune (`WamaApp.ragRemovalExtras`), la même que le
        // gestionnaire de fichiers et la médiathèque — elle dit aussi quand il est partagé.
        const extras = drawnExtras(drawn, 'Supprimer').concat(WamaApp.ragRemovalExtras(rag));
        return WamaApp.ask({ text: question, okLabel: alone && shared.text ? 'M’en dessaisir' : 'Supprimer',
                             option: option, extras: extras,
                             details: files.map(function (f) { return f.name; }) })
            .then(function (a) {
                return { ok: a.ok, files: files, deleteFiles: a.ok && a.option, rag: rag,
                         removeRag: !!(a.ok && a.extras && a.extras.rag),
                         drawn: !!(a.ok && a.extras && a.extras.drawn) };
            });
    }

    // Après un retrait RÉUSSI hors d'une file : ce que la fenêtre a décidé (RAG, fichiers libérés), les
    // cards de cette page parties avec lui, et ce que dit un partage — cédé, pas supprimé.
    function settleRemoval(answer, data) {
        if (data && data.relinquished && data.message && window.WamaApp && WamaApp.toast) {
            WamaApp.toast(data.message, 'info');
        }
        return settleFreedFiles(answer).then(function () { dropDrawn(data && data.drawn); });
    }

    // Après le retrait : les documents du RAG que l'utilisateur a demandé de retirer aussi — par la
    // route du geste « Retirer du RAG » (`WamaApp.removeFromRag`). Toujours résolue.
    function settleRag(answer) {
        if (!answer || !answer.removeRag || !answer.rag.length) return Promise.resolve();
        return WamaApp.removeFromRag(answer.rag);
    }

    // Après le retrait : appliquer la décision sur les fichiers libérés. Toujours résolue — un
    // échec ici laisse les fichiers en place (ils seront annoncés), jamais la file à moitié à jour.
    // Le RAG d'abord (la seconde case), puis les fichiers — les deux après un retrait RÉUSSI.
    function settleFreedFiles(answer) {
        return settleRag(answer).then(function () { return settleFiles(answer); });
    }

    function settleFiles(answer) {
        if (!answer || !answer.files.length) return Promise.resolve();
        const fd = new FormData();
        answer.files.forEach(function (f) { fd.append('paths', f.path); });
        return fetch(RELEASED_API + (answer.deleteFiles ? 'delete/' : 'keep/'),
                     { method: 'POST', body: fd, credentials: 'same-origin',
                       headers: { 'X-CSRFToken': getCsrf() } })
            .then(function (r) { return r.json(); })
            .then(function (res) {
                if (!answer.deleteFiles || !(window.WamaApp && WamaApp.toast)) return;
                const n = (res.deleted || []).length, kept = (res.kept || []).length;
                WamaApp.toast(n + ' fichier(s) supprimé(s)'
                              + (kept ? ' ; ' + kept + ' gardé(s) — repris par une card' : ''),
                              kept ? 'warning' : 'success');
            })
            .catch(function () {});
    }

    // Le champ de la case « aussi ce que vous en avez tiré » (`item_views.DRAWN`), en formulaire : la
    // seule forme que la vue lit.
    function drawnField() {
        const fd = new FormData();
        fd.append('drawn', '1');
        return fd;
    }

    // Séquence STANDARD — le DOM commun suffit à la conduire : `.wama-card[data-id]` est porté
    // par les 11 cards du dépôt (vérifié le 2026-08-23), `.batch-group` par tous les lots.
    //
    // ⚠ SANS RECHARGEMENT DE LA PAGE (2026-09-15, demande de Fabien : un rechargement ramène
    // l'utilisateur en haut de la file, et il doit retrouver où il en était). Jusque-là la brique
    // rechargeait dès que la réponse portait `batch_changed` — et deux apps qui ne le portaient
    // pas (converter, imager) laissaient un lot réduit à une card affiché comme un lot. C'était
    // un trou de la route elle-même : le 2026-08-23, le rechargement systématique était devenu
    // conditionnel à un champ que rien ne vérifiait. La vue dit maintenant ce que DEVIENT le lot
    // (`batch`, brique serveur `batch_common.batch_state`) et la file se met à jour ici.
    // L'heure du dernier retrait APPLIQUÉ à la file (2026-11-21) — lue par la remise en forme d'un
    // lot (`wama:poll-data`, plus bas).
    let lastRemovalAt = 0;

    function standardFollowUp(id, btn, batch) {
        dropCard(document.querySelector('.wama-card[data-id="' + id + '"]')
                 || (btn && btn.closest('.wama-card')), id, batch);
        notifyFileManager();
    }

    // Ce qui est parti AVEC la card (la case « supprimer aussi ce que vous en avez tiré ») : chaque
    // élément que cette page montre la quitte comme elle. Il se reconnaît à sa SURFACE et à son numéro —
    // un même numéro existe dans une autre app, dont la card n'est pas concernée.
    function dropDrawn(drawn) {
        if (!drawn) return;
        (drawn.removed || []).forEach(function (gone) {
            const hosts = document.querySelectorAll('.wama-card[data-id="' + gone.id + '"]');
            Array.prototype.forEach.call(hosts, function (card) {
                const c = window.WamaShare && WamaShare.coordonnees(card);
                if (c && c.surface === gone.surface) dropCard(card, gone.id, gone.batch);
            });
        });
        if (drawn.message && window.WamaApp && WamaApp.toast) WamaApp.toast(drawn.message, 'info');
    }

    function dropCard(card, id, batch) {
        lastRemovalAt = Date.now();
        // L'enveloppe la plus PROCHE : une card seule rangée sous une fille de lot (`.wama-derived`) est
        // dans SON entrée, pas dans le lot autour — la retirer ne dit rien de ce lot-là (2026-12-24).
        const holder = card && card.closest('.batch-group, .wama-queue-entry');
        const group = holder && holder.matches('.batch-group') ? holder : null;
        const entry = holder && !group ? holder : null;
        const derived = card && card.closest('.wama-derived');
        if (card) card.remove();
        // Card unitaire : son enrobage d'entrée (`data-entry-batch-id`, `_queue_entry.html`) ne
        // désigne plus rien une fois vide — le laisser garderait dans la file une entrée morte.
        if (entry && !entry.querySelector('.wama-card[data-id]')) entry.remove();
        if (group) applyBatchState(group, batch, id);
        if (derived && !derived.querySelector('.wama-card')) derived.remove();
        if (window.WamaEta && WamaEta.reset) WamaEta.reset(id);
    }

    // Ce que devient un LOT après le retrait d'une de ses cards. `batch` est la réponse du
    // serveur : `{id, total, success_count, running_count, failure_count, has_success}`.
    //   total 0 → le lot a disparu · 1 → il redevient une card simple · au-delà → sa card mère
    //   change ses compteurs.
    // Sans `batch` (vue qui ne dit pas le lot — une jumelle de bac à sable copiée avant le
    // 2026-09-15), seul le lot vidé part : on ne devine rien.
    // Les cards PROPRES à une entrée de file (un lot, ou l'enrobage d'une card seule) : pas celles
    // des lots DÉRIVÉS rangés dessous (`.wama-derived`, `_queue_entry.html`, 2026-11-23 — les pistes
    // séparées d'un morceau sont un lot à elles, montré sous leur card source). Tout compte d'une
    // entrée passe par ici : compter les pistes avec leur source ferait dire « le lot a changé »
    // à chaque tour du suivi.
    function ownCards(holder, selector) {
        return Array.prototype.filter.call(holder.querySelectorAll(selector || '.wama-card[data-id]'), function (c) {
            const nested = c.closest ? c.closest('.wama-derived') : null;
            return !nested || nested === holder || !holder.contains(nested);
        });
    }

    function applyBatchState(group, batch, removedId) {
        const children = ownCards(group);
        // Une variation de moins : le cadre de sa source se redemande au serveur, avec ses ▶.
        if (lotFrame(group) && window.WamaCardMenu) WamaCardMenu.refreshSource(group);
        if (!children.length || (batch && batch.total === 0)) { group.remove(); return; }
        if (!batch) return;
        // Le DOM et le serveur ne comptent pas pareil (la file a changé ailleurs — autre onglet,
        // traitement en cours) : seul le rendu serveur de la page est juste.
        if (batch.total !== children.length) { location.reload(); return; }
        if (batch.total === 1) { unwrapBatch(group, children[0]); return; }
        updateBatchHeader(group, batch, removedId);
    }

    // Un traitement qui fait NAÎTRE des cards dans son lot (2026-11-13, relevé par Fabien : les
    // pistes séparées du composer — la card unitaire ne passait en lot qu'après F5). La réponse de
    // suivi d'un élément dit son lot (`batch` : id, total — `progress_views`) ; le `Poller` commun
    // l'annonce (`wama:poll-data`). Quand l'entrée qui porte la card n'en montre pas autant, la
    // règle est celle d'`applyBatchState` : seul le rendu serveur de la page est juste — la card
    // est marquée pour être retrouvée (`WamaQueue.markFocus`, le geste du ⧉) et la page se
    // recharge. Une fois par (élément, total) : une entrée que la page ne peut pas montrer en
    // entier (une file filtrée) ne fait jamais boucler le rechargement.
    // ⚠ Les cards DÉRIVÉES nées sous la card (les pistes séparées, rangées dans LEUR lot) ne
    // rechargent plus la page (2026-12-25, décision de Fabien du 24/12 : « il faut la tenir à jour
    // en js local, comme pour le reste, pas la page ») : leur lot est pris du rendu serveur et posé
    // sous la card (`showBornCards`). Le rechargement ne reste que le REPLI : le lot de la card
    // elle-même a changé de taille ; la page redemandée est refusée ou ne porte pas l'entrée ; une
    // card née est EN COURS (son suivi ne démarre qu'au chargement) ; on est entré dans un des lots
    // à remplacer (le rechargement y laisse).
    // ⚠ Une réponse dont la requête est partie AVANT le dernier retrait appliqué dit le lot d'avant
    // ce retrait : elle compte encore la card retirée, et se lisait comme « des cards sont nées » —
    // la page se rechargeait (`enhancer.delete_from_batch`, 2026-11-21). Elle ne dit rien ; le tour
    // suivant du suivi, parti après, dit le lot tel qu'il est.
    // ⚠ Une card AJOUTÉE dans la page y est posée NUE (2026-12-25) : les apps la redemandent seule
    // (`WamaApp.fetchCard`) et la mettent en tête de file, sans son entrée — aucune enveloppe à
    // comparer, et ses cards nées n'étaient ni posées ni rechargées (ajouter un morceau, le lancer,
    // « séparer » : aucune piste sans recharger). Dès que le suivi lui compte des cards dérivées,
    // son entrée est prise du rendu serveur avec elles (`showBornCards`, `entryIn`).
    document.addEventListener('wama:poll-data', function (e) {
        const detail = e.detail || {}, data = detail.data || {}, batch = data.batch;
        // Sans lot ni COMPTE de cards dérivées, le suivi n'a rien à comparer. Un compte à ZÉRO en
        // est un (2026-12-26) : sorti ici comme « rien », il laissait à une entrée sans lot la
        // marque « une fois » d'un compte passé — ses cards retirées puis autant de relancées
        // n'étaient plus posées (`settled`, plus bas, ne se disait jamais pour elle).
        if (data.id == null || (!batch && data.derived == null)) return;
        if (detail.sentAt != null && detail.sentAt <= lastRemovalAt) return;
        const card = document.querySelector('.wama-card[data-id="' + data.id + '"]');
        const holder = holderOf(card);
        const bare = !holder && isBare(card) && !!data.derived;
        // Une entrée que le suivi ne dit dans AUCUN lot (une card rangée seule, ou posée nue puis
        // enveloppée ici) n'a que ses cards dérivées à comparer — elle n'attend pas qu'un rendu
        // de la page l'ait rangée dans un lot pour suivre ses cards nées.
        // Une card sans enveloppe et sans card dérivée n'a rien à montrer : suivi et page concordent.
        if (!bare && !holder) { if (data.derived === 0) settled(data.id); return; }
        // Les cards DÉRIVÉES de celle-ci, nées dans LEUR lot (`data.derived`, `progress_views`) : la
        // page les montre sous elle, dans `.wama-derived` — card seule ou fille d'un lot. Autant
        // que le serveur en compte, ou la page est à refaire — la même règle, la même fois unique.
        const derivedOk = !bare && (data.derived == null || data.derived === derivedShown(holder, data.id));
        const ownOk = bare || !batch || ownCards(holder).length === batch.total;
        if (ownOk && derivedOk) { settled(data.id); return; }
        const key = 'wama.queue.reshaped.' + data.id + '.' + (batch ? batch.total : 'alone')
                  + (data.derived == null ? '' : '.' + data.derived);
        // « Une fois » se retient dans la session (elle survit au rechargement) ; sans stockage, dans
        // la page seulement — assez pour POSER une fois, jamais pour recharger (rien ne garantirait
        // qu'on ne recharge pas en boucle).
        let stored = true;
        try {
            if (sessionStorage.getItem(key)) return;
            sessionStorage.setItem(key, '1');
        } catch (_) {
            if (unstored[key]) return;
            unstored[key] = true;
            stored = false;
        }
        const reshape = function () {
            if (!stored) return;
            if (window.WamaQueue && WamaQueue.markFocus) WamaQueue.markFocus(data.id, false);
            location.reload();
        };
        // Seules les cards dérivées diffèrent : elles se posent en place. Le dernier compte annoncé
        // l'emporte — une réponse plus ancienne, arrivée après, ne repose rien.
        if (!ownOk) { reshape(); return; }
        const turn = bornTurn[data.id] = (bornTurn[data.id] || 0) + 1;
        const wanted = function () { return bornTurn[data.id] === turn; };
        const forget = function () {
            delete unstored[key];
            try { sessionStorage.removeItem(key); } catch (_) { /* rien n'y a été retenu */ }
        };
        showBornCards(data.id, data.derived, wanted).then(function (set) {
            if (!wanted()) { forget(); return; }        // dépassée : la demande suivante dit le présent
            if (set === null) return;                   // la card n'est plus là
            if (!set) { reshape(); return; }
            // Posé tel que le serveur le rend. Un compte qui diffère encore (une card dérivée que
            // l'utilisateur a rangée ailleurs) GARDE sa marque : la page n'est pas redemandée à
            // chaque tour du suivi — un rechargement ne montrerait rien d'autre.
            if (set.exact) forget();
        });
    });

    // Suivi et page CONCORDENT pour la card `id` : une demande encore en vol pour elle est dépassée
    // (elle dit une page d'avant), et ses marques « une fois » sont levées — le même compte, plus
    // tard, sera un fait nouveau (N cards retirées puis N relancées ne restaient pas sans réponse
    // avant cela ; une entrée que la page ne peut pas montrer en entier ne concorde jamais, et
    // garde donc sa marque).
    const unstored = {};        // les marques « une fois » d'une page sans stockage de session
    function settled(id) {
        if (bornTurn[id]) bornTurn[id]++;
        const prefix = 'wama.queue.reshaped.' + id + '.';
        Object.keys(unstored).forEach(function (k) { if (k.indexOf(prefix) === 0) delete unstored[k]; });
        try {
            for (let i = sessionStorage.length - 1; i >= 0; i--) {
                const k = sessionStorage.key(i);
                if (k && k.indexOf(prefix) === 0) sessionStorage.removeItem(k);
            }
        } catch (_) { /* sans stockage, rien n'a été retenu */ }
    }

    // Les blocs des cards dérivées de la card `id` qui sont ceux de CETTE entrée (`.wama-derived`,
    // `_queue_entry.html`) — pas ceux d'une card homonyme d'un lot rangé plus bas.
    function derivedBlocks(holder, id) {
        return Array.prototype.filter.call(
            holder.querySelectorAll('.wama-derived[data-derived-of="' + id + '"]'), function (block) {
                const home = block.parentElement && block.parentElement.closest('.batch-group, .wama-queue-entry');
                return home === holder;
            });
    }

    // Combien de cards dérivées la page montre sous la card `id` — dans tous ses lots rangés.
    function derivedShown(holder, id) {
        return derivedBlocks(holder, id).reduce(function (n, block) { return n + ownCards(block).length; }, 0);
    }

    // L'entrée de file d'une card : l'enveloppe la plus PROCHE — le lot qui la tient, ou son
    // enrobage seul (une card SEULE rangée sous une fille de lot est dans SON entrée, pas dans le
    // lot autour : la règle du retrait, `standardFollowUp`, 2026-12-24).
    function holderOf(card) {
        return card && card.closest('.batch-group, .wama-queue-entry');
    }

    // Une card de file posée NUE : dans une file, sans enveloppe, avec l'adresse qui la redemande
    // (`data-card-url`, posée par `WamaApp.fetchCard` — celle de son entrée).
    function isBare(card) {
        return !!(card && card.dataset && card.dataset.cardUrl && !holderOf(card)
                  && card.closest('[data-wama-queue]'));
    }

    // L'entrée d'une card SEULE dans un autre rendu de la page, retrouvée par la CARD (posée nue,
    // elle n'a pas de lot à comparer) : même numéro, même adresse de card. Rangée dans un lot de
    // plusieurs cards, elle n'a pas d'entrée à elle : null.
    function entryIn(page, id, url) {
        const cards = page.querySelectorAll('.wama-card[data-id="' + id + '"]');
        for (let i = 0; i < cards.length; i++) {
            const holder = holderOf(cards[i]);
            if (holder && holder.matches('.wama-queue-entry') && (holder.dataset.cardUrl || '') === url) return holder;
        }
        return null;
    }

    // La MÊME entrée dans un autre rendu de la page : même forme (lot ou card seule), même lot, même
    // adresse de card (deux files d'une page — image et audio — peuvent porter le même numéro).
    function twinHolder(page, holder) {
        const lot = holder.matches('.batch-group');
        const id = lot ? holder.dataset.batchId : holder.dataset.entryBatchId;
        if (!id) return null;
        const found = page.querySelectorAll(lot ? '.batch-group[data-batch-id="' + id + '"]'
                                                : '.wama-queue-entry[data-entry-batch-id="' + id + '"]');
        for (let i = 0; i < found.length; i++) {
            if ((found[i].dataset.cardUrl || '') === (holder.dataset.cardUrl || '')) return found[i];
        }
        return null;
    }

    // La page telle que le serveur la rend MAINTENANT, lue en arrière-plan à sa propre adresse (le
    // rendu du rechargement, son filtre et son tri compris — aucune route par app). UNE demande en
    // vol à la fois : celles qui arrivent pendant ce temps partagent la SUIVANTE, partie après
    // elles — N cards sources dont les dérivées naissent ensemble coûtent deux rendus, pas N
    // (connexions du navigateur, `wama-app-base.js` « suivis qui repartent d'un tour »). Les
    // messages que ce rendu a consommés (`base.html`, `ul.messages`) sont redits en toast : le
    // rechargement les montrait. Rend le document, ou null (refusé, réseau).
    // Une lecture qui ne revient pas est ABANDONNÉE après `PAGE_WAIT_MS` (elle retenait toutes les
    // suivantes, sans fin) : rendue null, l'appelant recharge — une fois.
    const PAGE_WAIT_MS = 90000;
    let pageFlight = null, pageNext = null;
    function askPage() {
        const ask = function () {
            const options = { credentials: 'same-origin' };
            let timer = null;
            if (typeof AbortController !== 'undefined' && typeof setTimeout !== 'undefined') {
                const control = new AbortController();
                options.signal = control.signal;
                timer = setTimeout(function () { control.abort(); }, PAGE_WAIT_MS);
            }
            const flight = fetch(location.href, options)
                .then(function (r) { return r.ok ? r.text() : null; })
                .then(function (html) {
                    if (html == null) return null;
                    const page = new DOMParser().parseFromString(html, 'text/html');
                    Array.prototype.forEach.call(page.querySelectorAll('ul.messages > li'), function (li) {
                        const tags = li.className || '';
                        const kind = /error/.test(tags) ? 'danger' : /warning/.test(tags) ? 'warning'
                                   : /success/.test(tags) ? 'success' : 'info';
                        if (window.WamaApp && WamaApp.toast) WamaApp.toast((li.textContent || '').trim(), kind);
                    });
                    return page;
                })
                .catch(function () { return null; });
            pageFlight = flight;
            flight.then(function () {
                if (timer !== null) clearTimeout(timer);
                if (pageFlight === flight) pageFlight = null;
            });
            return flight;
        };
        if (!pageFlight) return ask();
        if (!pageNext) pageNext = pageFlight.then(function () { pageNext = null; return ask(); });
        return pageNext;
    }

    // Les cards NÉES sous la card `id` se posent EN PLACE (2026-12-25). Le markup n'a qu'une source,
    // le serveur (CARD_DESIGN §3) : les lots rangés sous CETTE card sont pris de la page redemandée
    // (`askPage`) et posés à leur place du gabarit — à la suite de la card, sous le même parent.
    // Rend `{exact}` quand c'est posé (`exact` : autant de cards que le suivi en compte) ; null quand
    // il n'y a rien à faire (demande dépassée, card retirée entre-temps) ; faux, et rien n'est
    // changé, quand seul le rechargement est juste (l'appelant recharge, une fois).
    // `wanted` : la demande est-elle encore la dernière ? Relu juste avant de poser.
    const bornTurn = {};
    // (Aussi pour une piste AJOUTÉE ou retirée depuis la card de son morceau, `wama-card-inputs.js`, 2026-12-31.)
    function showBornCards(id, expected, wanted) {
        const selector = '.wama-card[data-id="' + id + '"]';
        if (typeof DOMParser === 'undefined') return Promise.resolve(false);
        const askedAt = Date.now();
        return askPage().then(function (page) {
            if (wanted && !wanted()) return null;
            // Un retrait appliqué à la file PENDANT la lecture : cette page dit la file d'avant, la
            // poser ferait reparaître la card retirée — la page se relit (la garde du suivi, plus haut).
            if (lastRemovalAt >= askedAt) return showBornCards(id, expected, wanted);
            // La card a pu être re-rendue pendant la demande (le suivi la remplace) : relue ici.
            const card = document.querySelector(selector), holder = holderOf(card);
            if (!holder && !isBare(card)) return null;
            // Posée NUE (ajoutée dans la page) : son entrée est celle que le serveur rend pour elle.
            // Une entrée sans lot se retrouve comme une card nue : par sa card et son adresse.
            const lotless = holder && holder.matches('.wama-queue-entry') && !holder.dataset.entryBatchId;
            const twin = page && (!holder ? entryIn(page, id, card.dataset.cardUrl)
                : lotless ? entryIn(page, id, holder.dataset.cardUrl || '') : twinHolder(page, holder));
            if (!twin) return false;
            const fresh = derivedBlocks(twin, id), old = holder ? derivedBlocks(holder, id) : [];
            // Une card née EN COURS (une variation lancée à sa naissance) : les apps ne démarrent
            // leur suivi qu'au chargement — posée ici, elle resterait figée.
            const open = window.WamaApp && WamaApp.isCardOpen;
            if (open && fresh.some(function (block) {
                return Array.prototype.some.call(block.querySelectorAll('.wama-card[data-id]'), open);
            })) return false;
            // Le lot où l'on est ENTRÉ (`wama-queue-depth.js`) : le retirer en ferait sortir.
            if (old.some(function (block) {
                return block.matches('.wama-depth-root') || block.querySelector('.wama-depth-root');
            })) return false;
            const counted = fresh.reduce(function (n, block) { return n + ownCards(block).length; }, 0);
            if (!holder) {
                // L'enveloppe du serveur, SANS ses enfants (ses attributs n'ont qu'une source, le
                // gabarit) ; la card de la page y entre telle qu'elle est, son suivi continue.
                const shell = document.importNode(twin, false);
                card.insertAdjacentElement('afterend', shell);
                shell.appendChild(card);
            }
            // Une entrée restée SANS lot dans la page, que le serveur range désormais dans un lot :
            // elle prend son numéro (ses attributs n'ont qu'une source, le gabarit — c'est par lui
            // que la file nomme ses entrées, `_queue_entry.html`).
            if (lotless && twin.dataset.entryBatchId) holder.dataset.entryBatchId = twin.dataset.entryBatchId;
            old.forEach(function (block) { block.remove(); });
            let last = card;
            fresh.forEach(function (block) {
                const own = document.importNode(block, true);
                last.insertAdjacentElement('afterend', own);
                last = own;
            });
            // Un lot posé après le chargement retrouve son repli retenu, et l'accordéon.
            if (window.WamaQueue && WamaQueue.initPiles) WamaQueue.initPiles();
            // Ce que le chargement faisait : l'arbre des fichiers relu, les fichiers libérés recomptés.
            notifyFileManager();
            return { exact: counted === expected };
        }).catch(function () { return false; });
    }

    // MA VERSION d'une card reçue en « Modification » (`services/forks.py`, 2026-12-28) : née d'un geste sur
    // l'originale, elle prend sa place dans la file. Les deux se lisent dans la page redemandée (`askPage`) :
    // l'entrée de la version, et ce qu'il reste du lot reçu. Ce qui ne se pose pas juste (une version en cours,
    // dont l'app ne démarre le suivi qu'au chargement) recharge la page, la version mise en avant.
    const shownOwn = {};
    function receivedCard(surface, id) {
        return Array.prototype.find.call(
            document.querySelectorAll('[data-received-from] .wama-card[data-id="' + id + '"]'), function (card) {
                const coords = window.WamaShare && WamaShare.coordonnees(card);
                return !!coords && coords.surface === surface;
            });
    }

    function showOwnVersion(detail) {
        const key = detail.surface + ':' + detail.own;
        const card = receivedCard(detail.surface, detail.original);
        if (!card || shownOwn[key]) return Promise.resolve(false);
        shownOwn[key] = true;
        const owner = card.closest('[data-received-from]').getAttribute('data-received-from');
        if (window.WamaApp && WamaApp.toast) {
            WamaApp.toast('Votre version de cette card est créée : vos changements y vont, celle de ' + owner
                          + ' ne bouge pas. ' + owner + ' et les personnes qui la modifient aussi peuvent la regarder.', 'success');
        }
        return askPage().then(function (page) {
            const original = receivedCard(detail.surface, detail.original), holder = holderOf(original);
            if (!holder) return true;
            const url = holder.dataset.cardUrl || '';
            const born = page && entryIn(page, detail.own, url);
            const open = window.WamaApp && WamaApp.isCardOpen;
            if (!born || (open && Array.prototype.some.call(born.querySelectorAll('.wama-card[data-id]'), open))
                || holder.matches('.wama-depth-root') || holder.querySelector('.wama-depth-root')) {
                if (window.WamaQueue && WamaQueue.markFocus) WamaQueue.markFocus(detail.own, true);
                location.reload();
                return true;
            }
            const lot = holder.dataset.batchId || holder.dataset.entryBatchId;
            const left = lot && page.querySelector('[data-received-from][data-batch-id="' + lot + '"], '
                + '[data-received-from][data-entry-batch-id="' + lot + '"]');
            const own = document.importNode(born, true);
            holder.insertAdjacentElement('beforebegin', own);
            if (left && (left.dataset.cardUrl || '') === url) holder.replaceWith(document.importNode(left, true));
            else holder.remove();
            if (window.WamaQueue && WamaQueue.initPiles) WamaQueue.initPiles();
            notifyFileManager();
            if (window.WamaInspector && WamaInspector.selectItem) WamaInspector.selectItem(detail.own);
            return true;
        });
    }
    document.addEventListener('wama:own-version', function (e) { showOwnVersion(e.detail || {}); });

    // Une card qu'on RÉPÈTE (`passes` du suivi, 2026-12-04) dit où elle en est, à côté de son état.
    document.addEventListener('wama:poll-data', function (e) {
        const data = (e.detail || {}).data || {};
        if (data.id == null) return;
        const card = document.querySelector('.wama-card[data-id="' + data.id + '"]');
        const badge = card && card.querySelector('.status-badge');
        let said = card && card.querySelector('.wama-card-passes');
        if (!data.passes || !badge) { if (said) said.remove(); return; }
        if (!said) {
            said = document.createElement('small');
            said.className = 'wama-card-passes text-body-secondary ms-1';
            badge.insertAdjacentElement('afterend', said);
        }
        said.textContent = 'passage ' + data.passes.number + '/' + data.passes.total;
    });

    // Lot réduit à UNE card : il redevient une entrée UNITAIRE, exactement comme la file la rend
    // — enrobage `.wama-queue-entry[data-entry-batch-id]` (jumeau de `_queue_entry.html`, gardé
    // par `tests_queue_delete_contract`) et card REDEMANDÉE au serveur, qui la rend cette fois
    // hors lot (`in_batch` faux). Le JS ne retouche pas la card : sa forme de fille (marge,
    // titres, lecteur masqué) est une décision du gabarit d'app, pas une classe à retirer.
    function unwrapBatch(group, card) {
        const url = group.dataset.cardUrl;
        if (!url || !(window.WamaApp && WamaApp.fetchCard)) { location.reload(); return; }
        WamaApp.fetchCard(url, card.dataset.id).then(function (fresh) {
            if (!fresh) { location.reload(); return; }
            const entry = document.createElement('div');
            entry.className = 'wama-queue-entry';
            entry.style.display = 'contents';
            entry.dataset.entryBatchId = group.dataset.batchId;
            entry.dataset.cardUrl = url;
            // La route des réglages de l'élément suit l'enrobage (`_queue_entry.html`, 2026-11-17).
            if (group.dataset.settingsUrl) entry.dataset.settingsUrl = group.dataset.settingsUrl;
            entry.appendChild(fresh);
            group.replaceWith(entry);
        });
    }

    // Card mère d'un lot qui garde plusieurs cards : ses compteurs, repérés dans
    // `_batch_card.html` par `data-batch-field` (valeur) et `data-batch-show` (visible si > 0).
    function updateBatchHeader(group, batch, removedId) {
        const header = group.querySelector('.batch-group-header');
        if (!header) return;
        const total = batch.total;
        const counts = {
            success_count: batch.success_count || 0,
            running_count: batch.running_count || 0,
            failure_count: batch.failure_count || 0,
        };
        header.dataset.batchTotal = total;
        header.dataset.batchSuccess = counts.success_count;
        header.dataset.batchRunning = counts.running_count;
        header.dataset.batchFailure = counts.failure_count;
        function setField(field, text) {
            header.querySelectorAll('[data-batch-field="' + field + '"]')
                  .forEach(function (el) { el.textContent = text; });
        }
        setField('total', total);
        // Le pied d'un lot rangé sous sa source dit ce que sont ses cards : « 3 variations » (`_batch_foot.html`).
        header.querySelectorAll('[data-batch-field="total_label"]').forEach(function (el) {
            const one = (el.dataset && el.dataset.one) || 'élément', many = (el.dataset && el.dataset.many) || 'éléments';
            el.textContent = total + ' ' + (total > 1 ? many : one);
        });
        Object.keys(counts).forEach(function (key) {
            setField(key, counts[key]);
            header.querySelectorAll('[data-batch-show="' + key + '"]')
                  .forEach(function (el) { el.hidden = !counts[key]; });
        });
        const state = counts.running_count ? 'RUNNING' : counts.failure_count ? 'FAILURE'
            : total && counts.success_count === total ? 'SUCCESS' : 'PENDING';      // `wama_actions.lot_state`
        if (header.dataset.lotState) header.dataset.lotState = state;
        header.querySelectorAll('[data-batch-dot]').forEach(function (dot) { dot.dataset.s = state; });
        header.querySelectorAll('[data-batch-field="progress"]').forEach(function (el) {
            el.style.width = Math.round(100 * counts.success_count / total) + '%';
        });
        // Le ZIP du lot suit les sorties : masqué sans sortie, montré dès la première (le gabarit
        // le rend toujours quand l'app le déclare — 2026-09-24 ; il était RETIRÉ ici, donc
        // jamais montré sans rechargement).
        // Un lot de cards dérivées (`data-batch-derived`, 2026-11-27) offre ses pistes sans attendre.
        header.querySelectorAll('[data-batch-zip]').forEach(function (el) {
            el.hidden = !batch.has_success && !('batchDerived' in (el.dataset || {}));
        });
        // Le fichier COMBINÉ du lot (2026-11-10) : seulement quand TOUS ses éléments ont réussi —
        // la vue ne combine qu'un lot entier (`batch_download?combine=1`).
        header.querySelectorAll('[data-batch-combined]').forEach(function (el) {
            el.hidden = !(total && counts.success_count === total);
        });
        header.querySelectorAll('.wama-eta[data-eta-ids]').forEach(function (el) {
            el.dataset.etaIds = el.dataset.etaIds.split(',')
                .filter(function (x) { return x.trim() && x.trim() !== String(removedId); })
                .join(',');
        });
    }

    document.addEventListener('click', function (e) {
        const btn = e.target.closest('.delete-btn[data-delete-url]');
        if (!btn) return;

        const url = btn.dataset.deleteUrl;
        if (!url) return;

        // Confirmation CENTRALISÉE : chaque app réécrivait la sienne, avec des libellés
        // différents et parfois aucune. `data-confirm` permet un message propre à l'app ;
        // `data-confirm="false"` la supprime quand la suppression est déjà gardée en amont.
        // Depuis le 2026-10-01 elle porte aussi la case « supprimer aussi le fichier »
        // (`confirmRemoval`, plus haut).
        confirmRemoval(btn, 'element', 'Supprimer cet élément ? Cette action est définitive.')
        .then(function (answer) {
        if (!answer.ok) return;

        btn.disabled = true;
        const icon = btn.querySelector('i');
        const initialIcon = icon ? icon.className : '';
        if (icon) { icon.className = 'fas fa-spinner fa-spin'; }

        post(url, answer.drawn ? drawnField() : undefined)
        .then(readResponse)
        .then(function (data) {
            if (data.deleted || data.success || data.status === 'deleted') {
              // La décision sur les fichiers AVANT la mise à jour de la file : celle-ci émet
              // `media:deleted`, que `released-files.js` écoute — sans cet ordre, il annoncerait
              // des fichiers sur lesquels l'utilisateur vient de répondre.
              // PARTAGÉE (2026-12-23) : rien n'est retiré, son propriétaire s'en dessaisit — la
              // card quitte sa file comme une suppression, et la réponse dit qui peut la reprendre.
              if (data.relinquished && data.message && window.WamaApp && WamaApp.toast) {
                  WamaApp.toast(data.message, 'info');
              }
              return settleFreedFiles(answer).then(function () {
                const id = btn.dataset.id;
                // Sans rechargement de la page, lot compris : `data.batch` dit ce qu'il devient.
                standardFollowUp(id, btn, data.batch);
                dropDrawn(data.drawn);
                // Résidu déclaré par l'app (arrêt du polling, compteur d'en-tête) — voir plus haut
                // pourquoi ce n'est pas une spécificité mais un mécanisme commun non encore adopté.
                const followUp = pickFollowUp(btn);
                if (followUp) followUp(id, data, btn);
              });
            } else {
                alert(data.error || 'Suppression impossible');
                btn.disabled = false;
                if (icon) { icon.className = initialIcon; }
            }
        })
        .catch(function () {
            alert('Erreur réseau lors de la suppression');
            btn.disabled = false;
            if (icon) { icon.className = initialIcon; }
        });
        });
    });

    // ── ⚙ PARAMÈTRES ──────────────────────────────────────────────────────────────────
    //
    // L'app déclare SON ouvreur ; la brique tient le sélecteur et la délégation.
    //
    //   WamaQueueActions.onSettings(function (id, btn) { openSettingsModal(id); });
    //
    // `within` (optionnel) restreint l'ouvreur à un type de card — c'est ce qui permet à une app
    // à DEUX familles de cards (enhancer : audio / amélioration ; converter : job / média) d'en
    // déclarer deux sans que la brique connaisse une seule app. Le premier ouvreur dont le
    // `within` correspond gagne ; un ouvreur sans `within` sert de défaut, et il est évalué en
    // DERNIER pour ne jamais masquer un ouvreur plus spécifique déclaré après lui.
    const openers = [];

    function onSettings(handler, options) {
        if (typeof handler !== 'function') return;
        const o = options || {};
        openers.push({ handler: handler, domain: o.domain || null, within: o.within || null });
    }

    document.addEventListener('click', function (e) {
        // `.settings-btn` est un sélecteur de CLASSE : il matche le jeton exact et NE matche
        // donc ni `.batch-settings-btn` (bouton de lot, card mère) ni `save-settings-btn`
        // (pied de modale). C'est le piège de sous-chaîne du 2026-08-22 — réel côté grep et
        // côté `[class$=…]`, inexistant en CSS. Ne pas « durcir » ce sélecteur : ce serait
        // corriger un défaut qui n'existe pas ici.
        const btn = e.target.closest('.settings-btn[data-id]');
        if (!btn) return;

        const id = btn.dataset.id;
        if (!id) return;

        // ⚙ d'UN process (bande des process, P5) : le même ouvreur d'app, mais la modale commune
        // ne rend que les réglages que ce process SURVEILLE (`data-only`, lu de
        // `ProcessSpec.watched`) — portée posée pour le prochain `WamaParams.settingsModal`,
        // que l'ouvreur appelle sans rien savoir d'elle. Aucune ligne par app.
        if (btn.dataset.only && window.WamaParams && WamaParams.scopeNextModal) {
            WamaParams.scopeNextModal(btn.dataset.only.split(',').map(function (s) { return s.trim(); }),
                                      btn.dataset.scopeLabel || '', btn.dataset.process || '');
        }

        const opener = pick(openers, btn);
        if (opener) { opener(id, btn); return; }

        // Aucun ouvreur : le bouton est rendu mais rien ne l'écoute — c'est l'« écran mort »
        // que la grille d'adoption ne voit pas (WAMA_VERIFICATION §1). On le DIT, plutôt que
        // d'avaler le clic en silence.
        console.warn('[queue-actions] ⚙ cliqué (#' + id + ') mais aucune app n\'a déclaré '
                     + "d'ouvreur — appeler WamaQueueActions.onSettings(fn) au chargement.");
    });

    // ══ ACTIONS DE LOT ═══════════════════════════════════════════════════════════════════
    //
    // Le partial `common/_batch_card.html` rend les boutons de lot depuis le 22/07 : leur
    // NOMMAGE était donc uniforme par construction, `.batch-<action>-btn[data-batch-id]`. C'est
    // exactement ce qui a masqué le problème — **30 handlers écrits dans 8 apps** (mesuré le
    // 2026-08-23), pour trois actions qui font partout la même chose :
    //
    //     supprimer  → confirmation + POST + rechargement
    //     dupliquer  → POST + rechargement
    //     lancer     → POST + rechargement
    //
    // Leçon jumelle de celle des cards : au niveau ÉLÉMENT, c'est la divergence de nommage qui
    // signalait l'absence de brique ; au niveau LOT, le nommage venait d'un partial commun et
    // **rien ne signalait rien**. Un nommage uniforme peut donc cacher un comportement recopié —
    // il faut regarder les DEUX. C'est le cas le plus trompeur des deux.
    //
    // L'URL n'est plus construite en JS par chaque app : le partial l'émet
    // (`data-batch-<action>-url`), dérivée du nom d'app et de la convention de routes
    // `batch/<pk>/<action>/`. Une app dont la route n'existe pas ne rend pas l'attribut, donc la
    // brique ignore le bouton — pas de clic mort par accident.

    // ── L'ALGORITHME, une fois ──────────────────────────────────────────────────────────
    //
    // LOT et FILE font la même chose : confirmer (peut-être), POSTer (avec un corps peut-être),
    // puis rendre la main à une suite déclarée ou recharger. Les DEUX seules différences sont le
    // sélecteur et l'arrêt de propagation. Elles ont pourtant vécu quelques heures en deux copies
    // — et la copie du bas était la PAUVRE : elle avait perdu `body` et `followUp` en chemin, donc
    // une app qui porte des réglages au lancement (synthesizer) ou qui insère+polle au lieu de
    // recharger (describer) n'aurait PAS PU migrer, et aurait gardé son handler. Une brique dont
    // le contrat est plus pauvre que le code qu'elle remplace ne remplace rien.
    function groupAction(selector, attribute, options) {
        options = options || {};
        document.addEventListener('click', function (e) {
            const btn = e.target.closest(selector + '[' + attribute + ']');
            if (!btn) return;
            const url = btn.getAttribute(attribute);
            if (!url) return;
            // LOT seulement : la card mère est un toggle de repli — sans ça, agir sur un lot le
            // replie aussi. La barre de FILE n'est dans aucun toggle : ne pas l'y appliquer.
            if (options.stopPropagation) e.stopPropagation();

            // Confirmation : celle de l'ACTION (défaut de la brique) OU celle que le bouton
            // DÉCLARE (`data-confirm`). Le second cas existe pour une action qui ne confirme
            // pas par défaut mais qu'une app veut protéger — le synthesizer confirmait sa
            // duplication de lot, seul des 8 ; porter sans cela aurait RETIRÉ une garde à
            // l'utilisateur au nom de l'uniformité. `data-confirm="false"` neutralise.
            // Un RETRAIT (lot, file) passe par la confirmation commune qui demande aussi le sort
            // des fichiers libérés (`confirmRemoval`, 2026-10-01) ; les autres actions gardent
            // leur `confirm` natif, inchangé.
            if (options.removal) {
                confirmRemoval(btn, options.removal, options.confirmText)
                    .then(function (answer) {
                        if (answer.ok) run(btn, url, iconState(btn), answer, answer.drawn ? { drawn: '1' } : null);
                    });
                return;
            }
            const confirmAttr = btn.dataset.confirm;
            const text = (confirmAttr && confirmAttr !== 'false') ? confirmAttr : options.confirmText;
            if (text && confirmAttr !== 'false' && !window.confirm(text)) return;
            run(btn, url, iconState(btn), null);
        });

        function iconState(btn) {
            const icon = btn.querySelector('i');
            return { el: icon, initial: icon ? icon.className : '' };
        }

        // Le corps du POST : celui que l'action déclare, plus les champs de la RÉPONSE à une question
        // du serveur (`extra`) — en formulaire, la seule forme que `request.POST` lit (voir `post`).
        function bodyOf(btn, extra) {
            let own = options.body ? options.body(btn) : null;
            const seen = options.queue ? shownInQueue(btn) : null;
            if (seen && own instanceof FormData) own.append('shown', seen.ids.join(','));
            else if (seen) own = Object.assign({}, own, { shown: seen.ids });
            if (!extra) return own;
            // Un corps en objet garde ses champs en passant au formulaire : la file FILTRÉE (`shown`) les
            // perdait, et le geste aurait valu pour toute la file (2026-12-27).
            const body = own instanceof FormData ? own : new FormData();
            if (own && own !== body) Object.keys(own).forEach(function (name) {
                body.append(name, Array.isArray(own[name]) ? own[name].join(',') : own[name]);
            });
            Object.keys(extra).forEach(function (name) { body.append(name, extra[name]); });
            return body;
        }

        function run(btn, url, ic, answer, extra) {
            const icon = ic.el;
            const initialIcon = ic.initial;
            btn.disabled = true;
            if (icon) { icon.className = 'fas fa-spinner fa-spin'; }

            post(url, bodyOf(btn, extra))
            .then(readResponse)
            .then(function (data) {
                // Une QUESTION du serveur, pas un refus (428, `process_views.NEEDS_ANSWER`,
                // 2026-12-24) : rien n'est parti ; l'action qui sait la poser (`options.ask`) rend
                // les champs de la réponse, et le MÊME geste repart avec eux. Une seule fois : un
                // serveur qui redemande malgré la réponse est un refus, dit comme tel.
                if (data.question && options.ask && !extra) {
                    btn.disabled = false;
                    if (icon) { icon.className = initialIcon; }
                    return options.ask(data.question, btn).then(function (reply) {
                        if (reply) run(btn, url, ic, answer, reply);
                    });
                }
                if (data.error) {
                    alert(data.error);
                    btn.disabled = false;
                    if (icon) { icon.className = initialIcon; }
                    return;
                }
                // RIEN n'est parti parce que toutes les cards sont désactivées (`nothing_to_launch`,
                // 2026-12-24) : dit, et rien à suivre ni à recharger.
                if (data.nothing) {
                    alert(data.nothing);
                    btn.disabled = false;
                    if (icon) { icon.className = initialIcon; }
                    return;
                }
                // Les cards que le ▶ n'a PAS lancées, avec leur motif (`errors` de « Tout lancer »,
                // `left` du ▶ d'un lot, `[{id, error}]`) : une version qui n'a pas pu être gardée
                // arrête la relance de SA card, les autres partent (relecture du 2026-12-21 : le motif
                // n'arrivait qu'au JSON). Dit avant le rechargement, qui l'effacerait.
                const refused = [].concat(data.errors || [], data.left || []);
                if (refused.length) {
                    alert(refused.map(function (r) {
                        return (r && typeof r === 'object') ? '#' + r.id + ' : ' + r.error : String(r);
                    }).join('\n'));
                }
                // Un lot PARTAGÉ ne se retire pas, son propriétaire s'en dessaisit (2026-12-23) :
                // dit, lui aussi, avant le rechargement.
                if (data.relinquished && data.message) alert(data.message);
                if (data.drawn && data.drawn.message) alert(data.drawn.message);
                // Suite DÉCLARÉE (▶ seulement) : si l'app la fournit, elle remplace le
                // rechargement — voir pourquoi juste au-dessus de `onBatchStarted`.
                if (options.followUp) {
                    btn.disabled = false;
                    if (icon) { icon.className = initialIcon; }
                    if (options.followUp(data, btn.dataset.batchId, btn)) return;
                }
                // Des fichiers ont disparu : l'arborescence du gestionnaire doit le savoir.
                // Repris de transcriber/describer/enhancer, qui l'appelaient chacun — un
                // rechargement ne le remplace pas (le filemanager vit dans une autre surface).
                // La décision sur les fichiers libérés D'ABORD (retraits seulement) : le
                // rechargement qui suit ne doit pas les annoncer une seconde fois.
                return settleFreedFiles(answer).then(function () {
                    if (options.notifyFiles) notifyFileManager();
                    // Un lot touche N cards, leurs compteurs, sa propre card mère et parfois son
                    // existence même (lot vidé) : le recharger est ce que faisaient DÉJÀ les 8 apps,
                    // et c'est le seul rendu correct sans réécrire l'agrégat côté client. Les rares
                    // retraits chirurgicaux (transcriber retirait le `.batch-group` à la main) ne
                    // sont PAS repris : sur un lot, l'agrégat à recalculer est trop large pour
                    // qu'un retrait de nœud soit fiable — et 7 apps sur 8 rechargeaient déjà.
                    location.reload();
                });
            })
            .catch(function () {
                alert('Erreur réseau');
                btn.disabled = false;
                if (icon) { icon.className = initialIcon; }
            });
        }
    }

    function batchAction(cssClass, attribute, options) {
        const o = Object.assign({ stopPropagation: true }, options || {});
        groupAction('.' + cssClass, attribute, o);
    }

    batchAction('batch-delete-btn', 'data-batch-delete-url',
                { confirmText: 'Supprimer ce lot et tous ses éléments ? Cette action est définitive.',
                  notifyFiles: true, removal: 'lot' });
    batchAction('batch-duplicate-btn', 'data-batch-duplicate-url', {});
    // ↓ RÉALIGNER et ↑ PROMOUVOIR vivent dans le menu « … » (de la mère, de la fille —
    // `wama-card-menu.js`) depuis le 2026-11-02 : le bouton ↓ de la barre d'actions est retiré.

    // ▶ LOT — la seule des trois qui ne soit PAS uniforme, et c'est MESURÉ (2026-08-23) :
    //   rechargent      : avatarizer, converter, transcriber
    //   insèrent+pollent: composer, describer, enhancer — `(data.started||[]).forEach(id => …)`
    // Recharger partout aurait été une RÉGRESSION pour la seconde moitié : on perd le suivi en
    // direct du lot qu'on vient de lancer, ce qui est précisément ce qu'on regarde à ce
    // moment-là. Ne pas recharger du tout aurait cassé la première moitié.
    //
    // ⚠ C'est l'inverse du cas de la SUPPRESSION, où j'avais pris neuf copies d'un même
    // algorithme pour neuf spécificités. Ici la divergence est réelle, et c'est la MÊME
    // méthode qui l'établit : lire ce que le code FAIT après le POST, pas comment il s'appelle.
    // La règle qui en sort : mesurer d'abord, et n'ouvrir un hook que quand la mesure le montre.
    // ⚠ 2026-08-27 — la suite était une variable UNIQUE : la deuxième app à la déclarer écrasait
    // la première, et une app à DEUX files (l'enhancer : média + audio) ne pouvait pas en avoir
    // deux. Même liste scopée que `onBatchSettings`, donc même `pick` — le domaine décide.
    const batchFollowUps = [];

    function onBatchStarted(handler, options) {
        if (typeof handler !== 'function') return;
        const o = options || {};
        batchFollowUps.push({ handler: handler, domain: o.domain || null, within: o.within || null });
    }

    // Corps déclaré du ▶ de lot — voir le commentaire de `post`. Scopé comme le reste.
    const batchBodies = [];

    function onBatchStartBody(handler, options) {
        if (typeof handler !== 'function') return;
        const o = options || {};
        batchBodies.push({ handler: handler, domain: o.domain || null, within: o.within || null });
    }

    batchAction('batch-start-btn', 'data-batch-start-url', {
        body: function (btn) {
            const factory = pick(batchBodies, btn);
            const own = factory ? factory(btn) : null;
            // Plusieurs passages d'affilée (menu « … » du lot) : le nombre accompagne ce que l'app poste,
            // et le choix de garder chaque passage comme version (marche 5 de l'ordonnanceur de lot).
            // L'ORDRE choisi au menu accolé au ▶ (marche 6) voyage de la même façon : `batch_mode`,
            // un champ de GESTE que le lancement lit et qu'aucun réglage n'enregistre.
            const mode = btn.dataset.batchMode;
            delete btn.dataset.batchMode;                  // le choix vaut pour CE lancement
            if (!btn.dataset.passes && !mode) return own;
            const body = own instanceof FormData ? own : new FormData();
            if (btn.dataset.passes) {
                body.append('passes', btn.dataset.passes);
                if (btn.dataset.keepVersions) body.append('keep_versions', btn.dataset.keepVersions);
            }
            if (mode) body.append('batch_mode', mode);
            return body;
        },
        followUp: function (data, id, btn) {
            const followUp = pick(batchFollowUps, btn);
            if (followUp) { followUp(data, id, btn); return true; }
            return false;   // pas de suite déclarée → rechargement (défaut sûr)
        },
    });

    // L'ORDRE DU LOT, CHOISI À CÔTÉ DE SON ▶ (marche 6 de l'ordonnanceur de lot, 2026-12-24) : une
    // entrée du menu accolé (`_batch_card.html`, `.batch-order-choice[data-batch-mode]`) est le ▶
    // lui-même, lancé dans ce mode — même confirmation, même corps, même suite. Aucun second lancement.
    document.addEventListener('click', function (e) {
        const choice = e.target.closest ? e.target.closest('.batch-order-choice[data-batch-mode]') : null;
        if (!choice) return;
        const holder = choice.closest('.btn-group');
        const start = holder && holder.querySelector('.batch-start-btn');
        if (!start || start.disabled) return;
        start.dataset.batchMode = choice.dataset.batchMode;
        start.click();
    });

    // ▶ D'UNE ÉTAPE SUR TOUT LE LOT (2026-11-18, décision de Fabien : « le plus simple pour
    // permettre de relancer un sous-process sur toutes les cards filles ») — la bande des étapes de
    // la card mère (`_batch_processes.html`). Même réponse que le ▶ du lot (`started`), donc la
    // MÊME suite déclarée par l'app ; les cards passées (étape sans objet, déjà en cours) se disent.
    // « Rejouer un amont coûteux ? » (2026-12-24, Fabien : « ce n'est pas normal ») : le serveur
    // TIENT la question — sans réponse, il ne lance rien et la rend (`question`,
    // `process_views.batch_upstream_question`) ; elle se pose dans LA fenêtre du ▶ d'une card
    // (`askUpstreams`), et la réponse vaut pour tout le lot (`upstreams` : rejouer, ou reprendre).
    batchAction('batch-proc-run', 'data-batch-process-url', {
        ask: function (question) {
            return askUpstreams(null, question.process, { upstreams: question }).then(function (go) {
                return go ? { upstreams: go === 'keep' ? 'keep' : 'replay' } : null;
            });
        },
        followUp: function (data, id, btn) {
            const skipped = data.skipped || [];
            const said = skipped.length ? (data.started || []).length + ' card(s) lancée(s), '
                + skipped.length + ' passée(s) : ' + skipped.map(function (s) { return s.reason; })
                    .filter(function (r, i, all) { return all.indexOf(r) === i; }).join(' ; ') : '';
            const followUp = pick(batchFollowUps, btn);
            if (followUp) {
                if (said && window.WamaApp && WamaApp.toast) WamaApp.toast(said, 'warning');
                followUp(data, id, btn);
                return true;
            }
            // Sans suite déclarée, la page se recharge : un toast n'y survivrait pas.
            if (said) alert(said);
            return false;
        },
    });

    // ⚙ du lot : comme pour l'élément, la brique tient le clic et l'app déclare son ouvreur —
    // la modale de lot reste propre à l'app (schéma, contexte 'batch').
    const batchOpeners = [];

    function onBatchSettings(handler, options) {
        if (typeof handler !== 'function') return;
        const o = options || {};
        batchOpeners.push({ handler: handler, domain: o.domain || null, within: o.within || null });
    }

    document.addEventListener('click', function (e) {
        const btn = e.target.closest('.batch-settings-btn[data-batch-id]');
        if (!btn) return;
        e.stopPropagation();
        const id = btn.dataset.batchId;
        const opener = pick(batchOpeners, btn);
        if (opener) { opener(id, btn); return; }
        console.warn('[queue-actions] ⚙ de lot cliqué (#' + id + ') mais aucun ouvreur déclaré — '
                     + 'appeler WamaQueueActions.onBatchSettings(fn).');
    });

    // ══ ACTIONS DE FILE (barre d'outils) ═════════════════════════════════════════════════
    //
    // Troisième étage, et le dernier : élément → lot → FILE.
    //
    // ⚠⚠ CE QUE J'AI ÉCRIT ICI LE 2026-08-29 ÉTAIT FAUX, et la correction est la vraie leçon.
    // J'avais écrit que ces trois boutons « ont longtemps été DÉCORATIFS chez plusieurs apps »,
    // en m'appuyant sur UN commentaire trouvé dans `imager/index.html:96`. Le balayage EXHAUSTIF
    // des 10 apps (demandé par Fabien, fait le jour même) dit l'inverse :
    //
    //     12 barres incluses dans 10 apps — 10/10 câblent ▶ et 🗑 par `getElementById`,
    //     9/10 câblent aussi ⬇ (composer excepté : il passe `download_url`, donc un vrai lien).
    //
    // Le commentaire de l'imager disait que les boutons y étaient décoratifs — *dans l'imager*,
    // et la ligne d'à côté dit que `index.js` « les branche désormais ». J'ai lu un constat
    // DATÉ et LOCAL comme l'état général du parc, exactement le défaut que ce fichier documente
    // trois fois plus haut (neuf noms de fonctions lus comme neuf comportements).
    //
    // LE DÉFAUT RÉEL est donc l'autre, et c'est celui des deux étages du dessus, à l'identique :
    // **~22 handlers écrits à la main dans 10 apps pour deux actions qui font partout la même
    // chose** — POST, puis rechargement (12/12 des barres rechargent ou re-rendent). Le nommage
    // ne signalait rien, puisque les ids viennent d'un partial commun : *un nommage uniforme peut
    // cacher un comportement recopié*. Ce n'était pas « support ≠ adoption », c'était de la
    // duplication ordinaire — et pour le GABARIT, l'effet est le même : il ne peut pas écrire dix
    // lignes de handler, il ne peut que passer une URL. Sans cet étage, toute jumelle générée
    // naît avec une barre inerte.
    //
    // L'app DÉCLARE l'URL (`start_url` / `clear_url` au partial) et n'écrit rien. Celle qui
    // garde son handler ne passe pas d'URL : pas d'attribut, la brique ignore le bouton, donc
    // aucun double POST — même contrat de non-collision que `data-batch-<action>-url`.
    function queueAction(attribute, options) {
        groupAction('', attribute, Object.assign({ queue: true }, options || {}));
    }

    // Suite et corps déclarés du ▶ de FILE — mêmes hooks qu'au LOT, pour la même raison MESURÉE
    // (relevé du 2026-08-29, `start_all` des 10 apps) : la divergence est réelle, pas stylistique.
    //   rechargent        : converter, anonymizer, composer, avatarizer, reader, imager
    //   toast + polling   : describer (`data.count` puis `startPolling`), transcriber, enhancer
    //   PORTENT DES RÉGLAGES : synthesizer (FormData lu par la vue — voir `post`)
    // Ouvrir ces deux hooks n'est donc pas de la symétrie décorative : sans eux, les 4 apps de
    // la 2ᵉ et 3ᵉ ligne ne peuvent pas être portées, et l'étage ne sert qu'aux jumelles générées.
    const queueFollowUps = [];
    const queueBodies = [];

    function onQueueStarted(handler, options) {
        if (typeof handler !== 'function') return;
        const o = options || {};
        queueFollowUps.push({ handler: handler, domain: o.domain || null, within: o.within || null });
    }

    function onQueueStartBody(handler, options) {
        if (typeof handler !== 'function') return;
        const o = options || {};
        queueBodies.push({ handler: handler, domain: o.domain || null, within: o.within || null });
    }

    queueAction('data-queue-start-url', {
        body: function (btn) {
            const factory = pick(queueBodies, btn);
            return factory ? factory(btn) : null;
        },
        followUp: function (data, id, btn) {
            const followUp = pick(queueFollowUps, btn);
            if (followUp) { followUp(data, btn); return true; }
            return false;   // pas de suite déclarée → rechargement (défaut sûr)
        },
    });
    queueAction('data-queue-clear-url',
                 { confirmText: 'Effacer la file, sauf les éléments en cours ? Cette action est définitive.',
                   notifyFiles: true, removal: 'queue' });

    // Compteurs de la card mère TENUS À JOUR quand une fille change d'état (2026-09-24).
    // `updateBatchHeader` n'était appelée qu'après un 🗑 : pendant un traitement, chaque app
    // re-rend ses cards filles (`WamaApp.fetchCard`), mais la card mère gardait les compteurs
    // du dernier rendu serveur — « 0 réussi » jusqu'au rechargement manuel, et le volet de lot
    // de l'inspecteur (qui les lit) avec elle. Mesuré au geste `batch_processing` : describer ET
    // describer_01 rouges (tâches terminées en 20 s au worker, card mère figée à 0 %), seul le
    // converter vert — parce que ses jobs finissent AVANT le rechargement de « Démarrer tout ».
    // Les compteurs se lisent sur les filles (`data-status`, attribut uniforme des 10 cards) ;
    // si le DOM ne porte pas toutes les filles du lot, on ne devine rien.
    function syncBatchFromCards(group) {
        const header = group.querySelector('.batch-group-header');
        if (!header) return;
        const cards = ownCards(group);      // ses filles, sans les cards des lots rangés sous elles
        const total = parseInt(header.dataset.batchTotal || '0', 10);
        if (!cards.length || cards.length !== total) return;
        let success = 0, running = 0, failure = 0;
        cards.forEach(function (c) {
            const st = (c.dataset.status || '').toUpperCase();
            if (st === 'SUCCESS') success++;
            // EN VOL = l'ensemble du serveur (`WamaApp.isOpenStatus`, attente de VRAM comprise).
            else if (isOpen(st)) running++;
            else if (st === 'FAILURE') failure++;
        });
        syncBatchSteps(group, cards);
        syncSourceSteps(group);
        syncFoot(group, cards);
        syncBatchOrder(group, cards);
        if (String(success) === header.dataset.batchSuccess
                && String(running) === header.dataset.batchRunning
                && String(failure) === header.dataset.batchFailure) return;
        updateBatchHeader(group, { total: total, success_count: success, running_count: running,
                                   failure_count: failure, has_success: success > 0 }, null);
    }

    // Les ÉTAPES du lot (`_batch_processes.html`) suivent leurs filles (2026-12-07, lot #1990 du
    // Reader : les deux filles avaient fini leur pipeline, la card mère disait encore l'étape « en
    // cours »). La bande n'était rendue qu'au chargement de la page ; elle se relit désormais sur les
    // bandes des filles (`[data-processes] .wcv3-proc[data-process][data-state]` + leur point d'état,
    // `_card_process_step.html`), par la RÈGLE du serveur (`wama_actions.batch_process_rows`) :
    // les filles où l'étape a lieu (`active`), celles où elle est à jour, l'état commun — en vol,
    // échec, périmé, puis à jour si toutes le sont, sinon à faire. Une fille sans bande (rendue
    // ailleurs que dans la page) laisse la mère telle quelle : on ne devine rien.
    function batchStepStatus(statuses, done) {
        if (statuses.some(isOpen)) return 'RUNNING';
        if (statuses.indexOf('FAILURE') >= 0) return 'FAILURE';
        if (statuses.indexOf('STALE') >= 0) return 'STALE';
        return statuses.length && done === statuses.length ? 'SUCCESS' : 'PENDING';
    }
    function syncBatchSteps(group, cards) {
        const band = group.querySelector('.batch-group-header [data-batch-processes]');
        if (!band || !cards.length) return;
        band.querySelectorAll('.wcv3-proc[data-process]').forEach(function (step) {
            const key = step.dataset.process;
            const statuses = [];
            let seen = 0;
            cards.forEach(function (c) {
                const row = c.querySelector('[data-processes] .wcv3-proc[data-process="' + key + '"]');
                if (!row) return;
                seen++;
                if (row.dataset.state !== 'active') return;
                const dot = row.querySelector('.wama-status-dot');
                statuses.push(((dot && dot.dataset.s) || '').toUpperCase());
            });
            if (seen !== cards.length || !statuses.length) return;
            const done = statuses.filter(function (s) { return s === 'SUCCESS'; }).length;
            const status = batchStepStatus(statuses, done);
            const dot = step.querySelector('.wama-status-dot');
            if (dot && dot.dataset.s !== status) dot.dataset.s = status;
            const note = step.querySelector('small.wcv3-proc-note');   // pas le repère « = » / « ⑂ » du plan
            const text = done + '/' + statuses.length;
            if (note && note.textContent !== text) note.textContent = text;
            const label = step.querySelector('.wcv3-proc-name');
            const title = (label ? label.textContent : key) + ' : à jour sur ' + done + ' card'
                + (done > 1 ? 's' : '') + ' sur ' + statuses.length;
            if (step.title !== title) step.title = title;
        });
    }
    // Les mêmes étapes, dans le CADRE qu'elles ont sur la card SOURCE du lot (2026-12-29, `AppPipeline.
    // lot_steps`) : elle ne tourne pas elle-même quand on relance une étape sur son lot, sa progression ne
    // les dirait pas. Seules ses VARIATIONS comptent, celles que le serveur nomme (`data-lot-cards`) — un même lot
    // tient aussi des extraits, et ⧉ en fait un second ; si la page ne les montre pas toutes, ou qu'une bande
    // manque, le cadre reste tel que le serveur l'a dit.
    function lotFrame(group) {
        const under = group.parentElement;
        if (!under || !under.matches('.wama-derived[data-derived-of]')) return null;
        const near = Array.prototype.slice.call(under.parentElement.children), of = under.dataset.derivedOf;
        const source = near.filter(function (el) { return el.matches('.wama-card') && el.dataset.id === of; })[0];
        const steps = source ? Array.prototype.slice.call(source.querySelectorAll('[data-processes] .wcv3-proc[data-lot-step]')) : [];
        return steps.length ? { steps: steps, under: near.filter(function (el) {
            return el.matches('.wama-derived') && el.dataset.derivedOf === of; }) } : null;
    }
    function syncSourceSteps(group) {
        const frame = lotFrame(group);
        if (!frame || !window.WamaApp) return;
        const steps = frame.steps, named = (steps[0].dataset.lotCards || '').split(',').filter(Boolean);
        const cards = frame.under.reduce(function (all, el) { return all.concat(ownCards(el)); }, [])
                                 .filter(function (c) { return named.indexOf(c.dataset.id) !== -1; });
        if (!cards.length || cards.length !== named.length) return;
        const active = cards.filter(function (c) { return !c.classList.contains('wama-card-inactive'); });
        if (active.some(function (c) { return !c.querySelector('[data-processes]'); })) return;
        const labels = {};
        steps.forEach(function (step) {
            const name = step.querySelector('.wcv3-proc-name');
            labels[step.dataset.process] = name ? name.textContent : step.dataset.process;
        });
        const told = lotStepsSaid(labels, active.map(function (c) {
            const band = {};
            c.querySelectorAll('[data-processes] .wcv3-proc[data-process][data-state="active"]').forEach(function (row) {
                band[row.dataset.process] = ((row.querySelector('.wama-status-dot') || { dataset: {} }).dataset.s || '').toUpperCase();
            });
            return band;
        }));
        steps.forEach(function (step) { WamaApp.updateLotStep(step, told[step.dataset.process]); });
    }
    /** Ce que `AppPipeline.lot_steps` dit de ces étapes (`{clé: libellé}`), relu sur la bande de chaque card
     *  active (`{clé: état}`, là où l'étape a lieu) — la même règle, gardée à l'identique (`tests_process_views`). */
    function lotStepsSaid(labels, bands) {
        const keys = Object.keys(labels), ready = bands.filter(function (band) {
            return keys.every(function (key) { return !(key in band) || band[key] === 'SUCCESS'; }); }).length;
        const text = 'sur le lot, ' + (bands.length ? ready + ' card' + (ready > 1 ? 's' : '') + ' sur ' + bands.length
                                                    : 'aucune card active');
        const said = {};
        keys.forEach(function (key) {
            const statuses = bands.filter(function (band) { return key in band; }).map(function (band) { return band[key]; });
            const active = statuses.length, done = statuses.filter(function (s) { return s === 'SUCCESS'; }).length;
            said[key] = {
                active: active, done: done, status: batchStepStatus(statuses, done), text: text,
                confirm: 'Lancer « ' + labels[key] + ' » sur ' + (active > 1 ? 'les ' + active + ' cards' : 'la seule card')
                    + " du lot où l'étape a lieu ?",
                title: active ? 'à jour sur ' + done + ' card' + (done > 1 ? 's' : '') + ' du lot sur ' + active
                              : "n'a lieu sur aucune card active du lot" };
        });
        return said;
    }

    // Le PIED d'un lot (`_batch_foot.html`, 2026-12-29) : un point par card ACTIVE — un seul, l'état commun,
    // au-delà de FOOT_DOTS, la règle de `batch_identity.foot_of` — et « 2 sur 3 ». N'écrit que ce qui change :
    // l'observateur de la file relit le lot à chaque écriture.
    const FOOT_DOTS = 8;
    function syncFoot(group, cards) {
        const dots = group.querySelector('.is-lot-foot [data-foot-dots]');
        if (!dots) return;
        let states = cards.filter(function (c) { return !c.classList.contains('wama-card-inactive'); })
                          .map(function (c) { return (c.dataset.status || '').toUpperCase(); });
        const every = states, active = states.length, done = states.filter(function (s) { return s === 'SUCCESS'; }).length;
        if (active > FOOT_DOTS) states = [batchStepStatus(states, done)];
        const shown = Array.prototype.map.call(dots.children, function (dot) { return dot.dataset.s; });
        if (shown.join() !== states.join()) {
            dots.textContent = '';
            states.forEach(function (state) {
                const dot = document.createElement('span');
                dot.className = 'wama-status-dot';
                dot.dataset.s = state;
                dots.appendChild(dot);
            });
        }
        const running = every.filter(isOpen).length, failed = every.filter(function (s) { return s === 'FAILURE'; }).length;
        [['[data-foot-count]', active ? done + ' sur ' + active : 'aucune active', true],
         ['[data-foot-ratio]', active ? done + '/' + active : '–', true],
         ['[data-foot-running]', running + ' en cours', running], ['[data-foot-failed]', failed + ' en échec', failed]].forEach(function (one) {
            const el = group.querySelector('.is-lot-foot ' + one[0]);
            if (!el) return;
            if (el.textContent !== one[1]) el.textContent = one[1];
            if (el.hidden === !!one[2]) el.hidden = !one[2];
        });
    }

    // ── L'ORDRE DU LOT QUI TOURNE (marche 6 de l'ordonnanceur de lot, 2026-12-24) ─────────────
    //
    // Sous la card mère, ce que le lot DIT de lui : son ordre et pourquoi, le cycle de modèle en
    // cours, les cards qui attendent, le passage d'une répétition — et le bouton qui bascule l'ordre.
    // Le serveur le RECALCULE à chaque lecture (`common:api_batch_order` → `batch_plan.lot_progress`)
    // et rien n'est gardé ici non plus : la ligne se relit quand l'ÉTAT d'une fille change (une
    // card qui cède sa place, reprend, finit un passage change d'état), jamais à chaque sondage de
    // card. Un lot au repos ne lit rien ; une ligne montrée se relit une dernière fois à la fin du
    // lot, pour se vider.
    const ORDER_MIN_GAP = 3000;              // ms entre deux lectures d'un même lot
    const orderSeen = new WeakMap();         // .batch-group → { key, at, timer }

    function batchOrderUrl(group) {
        const c = window.WamaShare && WamaShare.coordonneesDuLot ? WamaShare.coordonneesDuLot(group) : null;
        return c ? '/common/api/batch/' + encodeURIComponent(c.surface) + '/'
                 + encodeURIComponent(c.pk) + '/order/' : '';
    }

    function renderBatchOrder(group, told) {
        const line = group.querySelector('.batch-group-header [data-batch-order]');
        if (!line) return;
        const lines = (told && told.lines) || [];
        line.textContent = '';
        line.dataset.batchOrderMode = (told && told.mode) || '';
        lines.forEach(function (row, index) {
            const span = document.createElement('span');
            span.className = 'wama-batch-order-line' + (row.level === 'warning' ? ' is-warning' : '');
            if (!index) {
                const icon = document.createElement('i');
                icon.className = 'fas fa-layer-group me-1';
                span.appendChild(icon);
            }
            span.appendChild(document.createTextNode(row.text));
            line.appendChild(span);
        });
        const offered = told && told.switch && told.switch.mode ? told.switch : null;
        if (offered && lines.length) {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'btn btn-sm btn-outline-secondary py-0 px-2 batch-order-switch';
            btn.dataset.batchOrderSwitch = offered.mode;
            btn.textContent = offered.label;
            btn.title = 'Prend effet à la prochaine étape de chaque card : rien n’est interrompu ni perdu.';
            line.appendChild(btn);
        }
        line.hidden = !lines.length;
        if (orderMirror && orderMirror.group === group) fillOrderMirror();
    }

    // Le VOLET d'un lot sélectionné dit le même ordre (« bande et volet », `ROUTE §10.6` 4.5) : un
    // MIROIR de la ligne de sa card mère — une lecture, deux vues, comme ses actions (clone des
    // boutons de la card, clic rendu au vrai bouton : `wama-inspector.js`, `cloneActions`). `host`
    // reçoit ce que la ligne dit maintenant, puis chaque nouvelle lecture ; un seul miroir à la
    // fois (le volet montre un lot), oublié dès que son hôte a quitté la page.
    let orderMirror = null;                  // { group, host }
    function fillOrderMirror() {
        const mirror = orderMirror;
        if (!mirror) return;
        if (mirror.host.isConnected === false) { orderMirror = null; return; }
        const line = mirror.group.querySelector('.batch-group-header [data-batch-order]');
        mirror.host.textContent = '';
        mirror.host.hidden = !line || line.hidden;
        if (!line) return;
        Array.prototype.forEach.call(line.childNodes, function (node) {
            const copy = node.cloneNode(true);
            mirror.host.appendChild(copy);
            if (!copy.matches || !copy.matches('.batch-order-switch')) return;
            // La bascule du volet EST celle de la card : le clic va au vrai bouton, une fois.
            copy.addEventListener('click', function (e) {
                e.stopPropagation();
                node.click();
                copy.disabled = node.disabled;
            });
        });
    }
    function mirrorBatchOrder(group, host) {
        orderMirror = group && host ? { group: group, host: host } : null;
        fillOrderMirror();
    }

    function readBatchOrder(group) {
        const url = batchOrderUrl(group);
        if (!url) return;
        const seen = orderSeen.get(group) || {};
        seen.at = Date.now();
        orderSeen.set(group, seen);
        fetch(url, { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (told) { if (told) renderBatchOrder(group, told); })
            .catch(function () { /* la ligne garde ce qu'elle disait : relue au prochain changement */ });
    }

    function syncBatchOrder(group, cards) {
        const line = group.querySelector('.batch-group-header [data-batch-order]');
        if (!line) return;
        const open = cards.some(function (c) { return isOpen((c.dataset.status || '').toUpperCase()); });
        if (!open && line.hidden) return;                    // lot au repos, rien de montré
        const key = cards.map(function (c) { return c.dataset.id + ':' + (c.dataset.status || ''); }).join(',');
        const seen = orderSeen.get(group) || {};
        if (seen.key === key) return;
        seen.key = key;
        orderSeen.set(group, seen);
        if (seen.timer) return;                              // une lecture est déjà prévue
        const wait = Math.max(0, ORDER_MIN_GAP - (Date.now() - (seen.at || 0)));
        seen.timer = setTimeout(function () {
            seen.timer = null;
            readBatchOrder(group);
        }, wait);
    }

    // La bascule : le POST de la même adresse, qui rend le nouvel état du lot.
    document.addEventListener('click', function (e) {
        const btn = e.target.closest ? e.target.closest('.batch-order-switch[data-batch-order-switch]') : null;
        if (!btn) return;
        const group = btn.closest('.batch-group');
        const url = group ? batchOrderUrl(group) : '';
        if (!url) return;
        btn.disabled = true;
        const body = new FormData();
        body.append('mode', btn.dataset.batchOrderSwitch);
        post(url, body).then(readResponse).then(function (told) {
            if (told.error) {
                btn.disabled = false;
                if (orderMirror && orderMirror.group === group) fillOrderMirror();
                if (window.WamaApp && WamaApp.toast) WamaApp.toast(told.error, 'danger'); else alert(told.error);
                return;
            }
            renderBatchOrder(group, told);
        }).catch(function () {
            btn.disabled = false;
            if (orderMirror && orderMirror.group === group) fillOrderMirror();
        });
    });

    // Au chargement : les lots qui tournent déjà disent leur ordre sans attendre un changement.
    function readOpenBatchOrders() {
        document.querySelectorAll('.batch-group[data-batch-id]').forEach(function (group) {
            if (group.querySelector('.batch-group-header [data-batch-order]')) syncBatchOrder(group, ownCards(group));
        });
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', readOpenBatchOrders);
    else readOpenBatchOrders();

    if (window.MutationObserver) {
        const pending = new Set();
        let scheduled = false;
        const flush = function () {
            scheduled = false;
            pending.forEach(syncBatchFromCards);
            pending.clear();
        };
        new MutationObserver(function (muts) {
            muts.forEach(function (m) {
                const el = m.target.nodeType === 1 ? m.target : m.target.parentElement;
                const group = el && el.closest && el.closest('.batch-group');
                if (group) pending.add(group);
            });
            if (pending.size && !scheduled) { scheduled = true; setTimeout(flush, 50); }
        // `data-s` : le point d'état d'une étape, que `WamaApp.updateProcessRows` change EN PLACE
        // pendant le traitement — les étapes du lot le suivent sans attendre le re-rendu de la fille.
        }).observe(document.documentElement, { subtree: true, childList: true,
                                               attributes: true, attributeFilter: ['data-status', 'data-s'] });
    }

    /** Une card EN VOL (2026-12-01) : l'ensemble du serveur (`WamaApp.isOpenStatus` ←
     *  `process_runs.OPEN_STATES`) — une card en attente de VRAM est en cours, pas finie. */
    function isOpen(st) {
        return window.WamaApp && WamaApp.isOpenStatus ? WamaApp.isOpenStatus(st)
            : st === 'RUNNING' || st === 'AWAITING_RESOURCES';
    }

    // ── RELANCER UNE CARD EN COURS : confirmer, puis laisser passer le geste (2026-10-22) ────
    //
    // Décision de Fabien : les réglages s'enregistrent pendant un traitement, et la card peut être
    // relancée — complète (« Enregistrer et relancer », ↻) ou par étape (▶ d'un process) —, mais
    // l'utilisateur CONFIRME d'abord que le traitement en cours s'arrête. Un seul endroit pour
    // toutes les apps : ce bloc intercepte le geste en phase de CAPTURE (avant la modale commune
    // et le bouton de cycle), demande, obtient l'accord du serveur (`api/replace-grant/`, à usage
    // unique, consommé par `begin_processing`), puis REJOUE le même clic. Le lancement qui suit
    // est celui de l'app, inchangé ; l'ancienne tâche se retire d'elle-même
    // (`task_skeleton.LaunchSuperseded`). Card hors « en cours » : rien n'est intercepté.
    const REPLACE_API = '/common/api/replace-grant/';
    const RELAUNCH = '.save-and-restart-btn, .wama-cycle-btn[data-cycle-action="start"], '
                   + '.wama-cycle-btn[data-cycle-action="restart"]';
    let settingsCard = null;                 // la card dont la ⚙ a ouvert la modale

    function relaunchedCard(btn) {
        if (!btn.classList.contains('save-and-restart-btn')) return btn.closest('.wama-card');
        const modal = btn.closest('.modal');
        const id = modal && modal.dataset.wamaItemId;
        if (!id) return null;
        if (settingsCard && settingsCard.isConnected && settingsCard.dataset.id === String(id)) {
            return settingsCard;
        }
        return document.querySelector('.wama-card[data-id="' + String(id).replace(/"/g, '') + '"]');
    }

    // ── …et ce que la relance RÉGÉNÈRE dans l'historique de la card (2026-12-12, étape 6 de
    // `WAMA_COLLABORATION §7.0bis`) : Fabien — « l'historique se garde à la relance ; WAMA prévient et
    // propose la remise à zéro ciblée ». Une card finie dont des gestes portent sur ce que la relance
    // réécrit (le texte corrigé d'une page d'édition) : la question est posée, un oui fige ces gestes
    // (`card_history.settle`) puis rejoue le clic. Rien à dire, ou une lecture qui échoue : le geste
    // passe tel quel, comme avant. Ce que la relance ne fait que PÉRIMER se dit avec, en option : sa
    // propre relance le demandera. La route est celle de `common:api_card_history` (tenue égale par
    // `tests_relaunch_during_processing`, comme `REPLACE_API`).
    const HISTORY_API = '/common/api/card/{app}/{pk}/history/';
    function historyUrl(coords) {
        return HISTORY_API.replace('{app}', encodeURIComponent(coords.surface))
            .replace('{pk}', encodeURIComponent(coords.pk));
    }

    // Le bouton du clic rejoué : le même, ou — la card redessinée par son suivi pendant la question —
    // celui qui l'a remplacé (même geste, même process).
    function liveButton(btn, coords) {
        if (btn.isConnected) return btn;
        const card = document.querySelector('.wama-card[data-id="' + String(coords.pk).replace(/"/g, '') + '"]');
        if (!card) return null;
        const action = btn.dataset.cycleAction, process = btn.dataset.process;
        return Array.prototype.find.call(card.querySelectorAll(RELAUNCH), function (one) {
            return one.dataset.cycleAction === action && one.dataset.process === process;
        }) || null;
    }

    function fieldsSaid(list) {
        return list.map(function (one) { return '« ' + (one.label || one.field) + ' » (' + one.count + (one.count > 1 ? ' gestes)' : ' geste)'); }).join(', ');
    }

    // ── …et ce que le ▶ d'une ÉTAPE rejouerait EN AMONT (2026-12-24) ─────────────────────────
    // Décision de Fabien du 2026-11-19 (`ROUTE §10.6`, (b)) : « un amont COÛTEUX n'est jamais rejoué
    // en silence […] le geste le DEMANDE avant, jamais après ». La même lecture d'avant relance dit
    // la question (`upstreams`, `AppPipeline.upstream_question` : sa formulation, et le libellé de la
    // case) ; « Lancer » rejoue l'amont comme avant, la case cochée pose l'accord à usage unique
    // « ne pas rejouer » (`api/replace-grant/`, `keep_upstreams`), que le lancement ordinaire de l'app
    // consomme. Rend une promesse : vrai, le geste peut partir — `'kept'` quand l'accord « ne pas
    // rejouer » est posé, faux sinon (refus, accord non obtenu, réseau : la question avait promis de
    // ne rien rejouer, rien ne part). `known` : la lecture déjà faite.
    // Deux temps (relecteur neuf du 2026-12-24) : la QUESTION (`askUpstreams` : vrai, `'keep'`, faux)
    // et l'ACCORD (`grantKeep`), posé au DERNIER moment — un geste abandonné à une question
    // suivante ne laisse aucun accord derrière lui, qui servirait le ▶ d'après.
    function confirmUpstreams(coords, process, known) {
        return askUpstreams(coords, process, known).then(function (go) {
            return go === 'keep' ? grantKeep(coords, process).then(function (ok) { return ok ? 'kept' : false; })
                                 : go;
        });
    }

    function grantKeep(coords, process) {
        const body = new FormData();
        body.append('surface', coords.surface);
        body.append('pk', coords.pk);
        body.append('keep_upstreams', process);
        // L'accord refusé, ou sa requête perdue : la question avait promis de ne rien
        // rejouer — rien ne part.
        const refused = function () {
            if (window.WamaApp && WamaApp.toast) {
                WamaApp.toast('Lancement annulé : les étapes précédentes auraient été rejouées', 'error');
            }
            return false;
        };
        return post(REPLACE_API, body).then(readResponse).then(function (res) {
            return (res && res.kept) ? true : refused();
        }, refused);
    }

    function askUpstreams(coords, process, known) {
        if (!process) return Promise.resolve(true);
        const read = known ? Promise.resolve(known)
            : fetch(historyUrl(coords) + '?relaunch=1&process=' + encodeURIComponent(process),
                    { credentials: 'same-origin' })
                .then(function (res) { return res.ok ? res.json() : {}; })
                .catch(function () { return {}; });
        return read.then(function (data) {
            const question = (data && data.upstreams) || {};
            if (!question.text) return true;
            const asking = (window.WamaApp && WamaApp.ask)
                ? WamaApp.ask({ text: question.text, okLabel: 'Lancer', danger: false,
                                option: { label: question.keep_label || 'Ne pas rejouer' } })
                : Promise.resolve({ ok: window.confirm(question.text), option: false });
            return asking.then(function (answer) {
                if (!answer.ok) return false;
                return answer.option ? 'keep' : true;
            });
        });
    }

    function settleThenReplay(btn, coords) {
        const url = historyUrl(coords) + '?relaunch=1&process=' + encodeURIComponent(btn.dataset.process || '');
        const replay = function () {
            const live = liveButton(btn, coords);
            if (!live) return;
            live.dataset.replaceGranted = '1';
            live.click();
        };
        // Une lecture qui échoue : rien à dire, le geste passe tel quel (comme avant) — mais une
        // RÉPONSE donnée qui n'a pas pu être tenue (l'accord perdu) ne lance rien.
        const reading = function (address) {
            return fetch(address, { credentials: 'same-origin' })
                .then(function (res) { return res.ok ? res.json() : {}; })
                .catch(function () { return {}; });
        };
        let read = null;
        const process = btn.dataset.process || '';
        return reading(url)
            .then(function (data) {
                read = data || {};
                return askUpstreams(coords, process, read);
            })
            .then(function (go) {
                // Les amonts GARDÉS ne sont pas réécrits : ce que la relance régénère se relit sans
                // eux — une relecture qui échoue garde la première (elle en dit plus, jamais moins).
                return go === 'keep' ? reading(url + '&keep=1').then(function (data) {
                    if (data && Array.isArray(data.now)) read = data;
                    return go;
                }) : go;
            })
            .then(function (go) {
                if (!go) return;
                // L'accord « ne pas rejouer » se pose ICI, juste avant le clic rejoué.
                const launch = function () {
                    if (go !== 'keep') { replay(); return; }
                    if (!liveButton(btn, coords)) return;         // plus de bouton : aucun accord posé
                    return grantKeep(coords, process).then(function (ok) { if (ok) replay(); });
                };
                const data = read;
                const now = (data && data.now) || [], stale = (data && data.stale) || [];
                if (!now.length) return launch();
                const said = 'Cette relance réécrit ' + fieldsSaid(now) + ' : les gestes faits dessus ne pourront '
                      + "plus se défaire. Ils restent dans l'historique, figés.";
                const asking = (window.WamaApp && WamaApp.ask)
                    ? WamaApp.ask({ text: said, okLabel: 'Relancer', danger: false,
                                    option: stale.length
                                        ? { label: 'Figer aussi les gestes des étapes que la relance périme ('
                                                   + fieldsSaid(stale) + ')' } : null })
                    : Promise.resolve({ ok: window.confirm(said), option: false });
                return asking.then(function (answer) {
                    if (!answer.ok) return;
                    const targets = now.concat(answer.option ? stale : [])
                        .map(function (one) { return one.target; });
                    const body = JSON.stringify({ action: 'settle', targets: targets });
                    const send = (window.WamaApp && WamaApp.postSettings)
                        ? WamaApp.postSettings(url.split('?')[0], body)
                        : Promise.resolve(true);
                    // La remise à zéro refusée (dite par `postSettings`) : la relance n'a pas lieu —
                    // la question avait promis des gestes figés.
                    return Promise.resolve(send).then(function (ok) { if (ok !== false) return launch(); });
                });
            });
    }

    function grantReplace(coords) {
        const body = new FormData();
        body.append('surface', coords.surface);
        body.append('pk', coords.pk);
        return post(REPLACE_API, body).then(readResponse);
    }

    document.addEventListener('click', function (e) {
        const gear = e.target.closest('.settings-btn[data-id]');
        if (gear) { settingsCard = gear.closest('.wama-card'); return; }
        const btn = e.target.closest(RELAUNCH);
        if (!btn) return;
        if (btn.dataset.replaceGranted) { delete btn.dataset.replaceGranted; return; }
        const card = relaunchedCard(btn);
        if (!card) return;
        const coords = window.WamaShare && WamaShare.coordonnees(card);
        if (!coords) return;
        if (!isOpen(String(card.dataset.status || '').toUpperCase())) {
            // Une card hors traitement, quel que soit son état montré : ce que la relance régénère dans
            // son historique, dit d'abord (le serveur seul sait s'il y a quelque chose à dire).
            e.preventDefault();
            e.stopImmediatePropagation();
            settleThenReplay(btn, coords);
            return;
        }
        // Reçue en « Modification » : sa version partira à côté, rien de l'originale ne s'arrête.
        if (window.WamaCardMenu && WamaCardMenu.makesOwnVersion && WamaCardMenu.makesOwnVersion(card)) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        const step = btn.dataset.process ? ' à partir de cette étape' : '';
        const text = 'Ce traitement est en cours : le relancer' + step + ' ARRÊTE le traitement '
                   + 'en cours, puis le relance avec les réglages enregistrés.';
        const asking = (window.WamaApp && WamaApp.ask)
            ? WamaApp.ask({ text: text, okLabel: 'Arrêter et relancer', danger: true })
            : Promise.resolve({ ok: window.confirm(text) });
        asking.then(function (answer) {
            if (!answer.ok) return;
            // Le ▶ d'une ÉTAPE : la question d'amont se pose ici comme hors traitement (relecteur
            // neuf du 2026-12-24 — cette porte rejouait un amont coûteux sans rien demander).
            return confirmUpstreams(coords, btn.dataset.process || '').then(function (go) {
                if (!go) return;
                return grantReplace(coords).then(function (data) {
                    // `granted: false` : la card a fini entre-temps — le geste passe tel quel.
                    btn.dataset.replaceGranted = '1';
                    btn.click();
                    return data;
                });
            });
        }).catch(function () {
            if (window.WamaApp && WamaApp.toast) WamaApp.toast('Relance impossible : erreur réseau', 'error');
        });
    }, true);

    window.WamaQueueActions = { onSettings: onSettings, onDeleted: onDeleted,
                                applyBatchState: applyBatchState,
                                showBornCards: showBornCards,
                                // L'ordre du lot, redit dans le volet (`wama-inspector.js`).
                                mirrorBatchOrder: mirrorBatchOrder,
                                // Les cards d'une entrée SANS celles des lots rangés dessous : ce
                                // que lisent le menu d'un lot et le volet (`wama-card-menu.js`,
                                // `wama-inspector.js`) pour agir sur les filles d'un lot.
                                ownCards: ownCards,
                                // Ce que montre une file filtrée, quel que soit le filtre (`wama-global-progress.js`).
                                shownInQueue: shownInQueue,
                                // La question d'avant le ▶ d'une étape (ses amonts périmés) : la
                                // page d'édition la pose par ici (`wama-surface.js`, `run`).
                                confirmUpstreams: confirmUpstreams,
                                // Les étapes d'un lot relues sur ses filles (gardé en V8).
                                syncBatchSteps: syncBatchSteps, batchStepStatus: batchStepStatus,
                                syncFoot: syncFoot, lotStepsSaid: lotStepsSaid,
                                // Une card désactivée ou réactivée ne change pas d'état : le menu le dit ici.
                                syncLot: syncBatchFromCards,
                                // Une card qui QUITTE la file sans être supprimée (« Transférer
                                // à… », 2026-10-01) : même séquence que la suppression — elle
                                // part, son lot dit ce qu'il devient, sans rechargement.
                                removeCard: standardFollowUp,
                                // La case « aussi ce que vous en avez tiré » (page « Partages »).
                                drawnExtras: drawnExtras,
                                // La fenêtre d'un retrait et sa suite, pour ce qui n'est pas une file
                                // (`WamaApp.confirmRemoval` / `settleRemoval`).
                                askRemoval: askRemoval, settleRemoval: settleRemoval,
                                onBatchSettings: onBatchSettings,
                                onBatchStarted: onBatchStarted,
                                onBatchStartBody: onBatchStartBody,
                                onQueueStarted: onQueueStarted,
                                onQueueStartBody: onQueueStartBody };
})();
