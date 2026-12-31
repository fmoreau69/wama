/**
 * WAMA — MENU CONTEXTUEL de card / de lot, et DÉBORDEMENT « … » de la rangée d'actions.
 *
 * Décidé avec Fabien le 2026-09-08. Deux surfaces, UN seul constructeur d'entrées :
 *
 *   • le bouton « … » de la rangée = le DÉBORDEMENT SEUL. La rangée montre les 6 actions
 *     nominales (bouton édition compris) ; au-delà, tout passe dans le « … ». Rangée + « … »
 *     = la liste complète, sans rien de dupliqué.
 *   • le CLIC DROIT = la liste COMPLÈTE (les 6 visibles comprises) plus les actions de
 *     sélection multiple. C'est la surface de découverte, et celle qui agit sur N cards.
 *
 * D'OÙ VIENNENT LES ENTRÉES (modèle « hybride », option 1 retenue par Fabien — l'option 2, un
 * registre pour TOUT, est la direction à terme, pas ce commit) :
 *
 *   ① les actions EXISTANTES sont lues sur le `.btn-group-actions` de la card. C'est le contrat
 *     que `WamaInspector.cloneActions` utilise déjà depuis des mois : aucune hypothèse sur les
 *     fonctions ou les ids de l'app, et le clic est PROXIFIÉ vers le vrai bouton, donc déjà
 *     câblé. Zéro ligne par app, zéro gabarit touché.
 *   ② les actions TRANSVERSES (sortir du lot, ajouter à un lot, former un lot) sont DÉCLARÉES :
 *     elles n'existent dans aucune rangée, et leurs URLs sont déjà posées sur le conteneur de
 *     file par `{% queue_dnd_attrs %}`. Une route absente n'émet pas son attribut, donc
 *     l'entrée n'apparaît pas — même contrat de non-collision que le glisser-déposer :
 *     *ce qui n'est pas déclaré n'existe pas.*
 *
 * ⚠ POURQUOI PAS UN MENU TIERS. Celui du gestionnaire de fichiers était le `vakata-context` de
 * jsTree, rhabillé par des `!important` — il ne pouvait pas s'uniformiser parce que ce n'était
 * pas un composant WAMA. ✅ Migré le 2026-09-14 : l'arbre a quitté le plugin `contextmenu` de
 * jsTree et ouvre CE menu par `WamaCardMenu.ouvrir` (`filemanager.js:bindContextMenu`).
 *
 * Montage AUTOMATIQUE sur les files `[data-wama-dnd]`. Aucune page n'écrit de JS. Toute autre
 * surface (l'arbre de fichiers) appelle `ouvrir(x, y, entrees, titre)` avec ses propres entrées
 * — et, depuis le 2026-09-18, obtient les gestes d'ÉLÉMENT (Partager…, Ajouter à la
 * médiathèque…, Ajouter au RAG) par `entreesPourChemin(chemin, nom)` : le serveur dit de quel
 * élément le fichier est la SORTIE, et les entrées sont EXACTEMENT celles de la card.
 */
(function (global) {
    'use strict';

    //: Nombre d'actions NOMINALES dans la rangée, bouton édition compris (décision Fabien,
    //: 2026-09-08). Au-delà, le surplus part dans le « … ». Mesuré le même jour : aucune card
    //: du parc n'atteint ce seuil aujourd'hui (la plus fournie en a 5), donc le « … » n'apparaît
    //: que là où des actions TRANSVERSES s'ajoutent — l'apparence du parc ne change pas.
    var NOMINAL = 6;

    var SEL_CARD = '.wama-card[data-id]';
    //: La card MÈRE d'un lot ne porte PAS `data-id` (`_batch_card.html` : son pk est sur
    //: l'enveloppe `.batch-group`). Jusqu'au 2026-09-23 le menu ne montait que sur SEL_CARD : les
    //: gestes de LOT prévus ici (« Partager le lot… ») n'avaient donc AUCUNE surface — ni clic
    //: droit ni « … » sur la mère, constaté au navigateur en posant « Référence du lot… ».
    var SEL_MOTHER = '.wama-card.is-batch';
    var SEL_ANY_CARD = SEL_CARD + ', ' + SEL_MOTHER;
    var CLASSE_MASQUE = 'wama-cm-debord';        // bouton de rangée passé au débordement

    function $$(sel, racine) {
        return Array.prototype.slice.call((racine || document).querySelectorAll(sel));
    }

    function echapper(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }

    // ── Lecture d'une action EXISTANTE (①) ───────────────────────────────────────────────
    //
    // On lit ce que le bouton MONTRE, pas ce que l'app pense : l'icône telle quelle, et son nom
    // (ci-dessous). Les rangées de card de file n'ont pas de libellé texte, seulement des icônes +
    // infobulle : leur `title` reste leur nom.
    function entreeDepuisBouton(el) {
        // Le bouton de NIVEAU d'un document du RAG ouvre un sous-menu : au clic droit, ses niveaux
        // viennent EN sous-menu, au lieu d'un clic relayé qui ouvrirait un menu depuis un menu.
        var ragLevel = el.getAttribute('data-wama-rag-level');
        if (ragLevel) return entreeNiveauDocument(ragLevel);
        var icone = el.querySelector('i');
        // Son NOM, pas son infobulle (2026-12-08) : l'`aria-label` quand il en porte un (« Actualiser »
        // d'un registre, dont l'infobulle est la description du registre), sinon le TEXTE qu'il montre
        // (« Adopter », « Partager… » : leurs infobulles sont des phrases), sinon le `title` — un bouton
        // de card de file ne montre qu'une icône, son infobulle est son nom (mesuré ce jour-là).
        var libelle = el.getAttribute('aria-label')
            || ((el.querySelector('.wama-btn-label') || {}).textContent || '').trim()
            || (el.textContent || '').trim()
            || el.getAttribute('title') || '';
        libelle = libelle.trim();
        if (!libelle) return null;               // un bouton sans nom ne se met pas dans un menu
        return {
            icone: icone ? icone.className : 'fas fa-circle',
            libelle: libelle,
            danger: /btn-outline-danger|btn-danger/.test(el.className),
            desactive: !!el.disabled,
            // PROXY : on ne rejoue pas l'action, on clique le VRAI bouton, déjà câblé.
            agir: function () { el.click(); },
        };
    }

    function actionsDeLaRangee(card) {
        var rangee = card.querySelector('.btn-group-actions');
        if (!rangee) return [];
        // Les enfants DIRECTS interactifs : un `.dropdown` compte pour UN (son bouton), et les
        // entrées de son menu ne sont pas des actions de card.
        //
        // ⚠ Le bouton « … » est EXCLU. Il vit dans la rangée (c'est sa place), donc il se
        // relisait comme une action : le clic droit affichait une entrée « Plus d'actions » qui
        // n'aurait fait qu'ouvrir un menu depuis un menu. Mesuré à la 1ʳᵉ sonde du 2026-09-08.
        // *Une brique qui écrit dans le DOM qu'elle relit doit s'exclure elle-même.*
        // Un bouton dans un petit formulaire de la rangée (« Rétablir » d'un agencement, 2026-12-08)
        // compte aussi : le proxy le clique, le formulaire part comme au clic direct.
        return $$(':scope > button, :scope > a, :scope > .dropdown > button, ' +
                  ':scope > .btn-group > a, :scope > .btn-group > button, :scope > form > button', rangee)
            .filter(function (el) { return !el.classList.contains('wama-cm-plus'); })
            .map(entreeDepuisBouton)
            .filter(Boolean);
    }

    // ── Actions TRANSVERSES déclarées (②) ────────────────────────────────────────────────
    function file(card) { return card.closest('[data-wama-dnd]'); }
    function lotDe(card) { return card.closest('.batch-group'); }

    function csrf() {
        var m = document.cookie.match(/csrftoken=([^;]+)/);
        return m ? m[1] : '';
    }

    function avecPk(gabarit, pk) {
        if (global.WamaApp && WamaApp.getUrl) return WamaApp.getUrl(gabarit, pk);
        return (gabarit || '').replace('/0/', '/' + pk + '/');
    }

    function poster(url, champs) {
        var fd = new FormData();
        Object.keys(champs || {}).forEach(function (k) { fd.append(k, champs[k]); });
        return fetch(url, { method: 'POST', headers: { 'X-CSRFToken': csrf() }, body: fd })
            .then(function (r) {
                return r.json().catch(function () { return { success: r.ok }; })
                    .then(function (d) {
                        // Même règle que `wama-queue-dnd.js` : le STATUT ne se perd pas. Un 404
                        // rend une page HTML, donc un objet sans clé métier — sans ça le geste
                        // se féliciterait de son échec (défaut vécu le 2026-09-08).
                        if (!r.ok && d && typeof d === 'object') {
                            d.success = false;
                            if (d.reason === undefined) d.reason = 'le serveur a répondu ' + r.status;
                        }
                        return d;
                    });
            });
    }

    function dire(msg, type) {
        if (global.WamaApp && WamaApp.toast) { WamaApp.toast(msg, type || 'info'); return; }
        if (type === 'error') alert(msg);
    }

    /**
     * Cards actuellement sélectionnées. LA sélection de WAMA est unique (cf. `wama-queue-dnd` :
     * la brique annonce `wama:selection-change`, l'inspecteur rend) — on ne s'en fabrique pas
     * une seconde.
     *
     * ⚠ `WamaQueueDnd.selectedCards()` rend des **identifiants**, pas des éléments, malgré son
     * nom (relevé au code le 2026-09-08). On passe par l'API publique quand même — c'est elle
     * la source — et on absorbe les deux formes : le jour où le nom sera réparé, ce code
     * continuera de marcher.
     */
    function selection(q) {
        var racine = q || document;
        var brut = (global.WamaQueueDnd && WamaQueueDnd.selectedCards)
            ? WamaQueueDnd.selectedCards(racine) : null;
        if (!brut || !brut.length) return [];
        return brut.map(function (x) {
            if (x && x.nodeType === 1) return x;
            return racine.querySelector(SEL_CARD.replace('[data-id]', '[data-id="' + x + '"]'));
        }).filter(Boolean);
    }

    /**
     * Range la sortie d'un élément dans la médiathèque, sous le rôle CHOISI (2026-09-11).
     * Passe par la route COMMUNE — une seule pour toutes les apps, la brique lit le résultat au
     * schéma canonique. Aucune connaissance d'app ici, donc rien à ajouter par app.
     */
    function urlMediatheque(co) {
        return '/media-library/api/export/' + encodeURIComponent(co.surface)
            + '/' + encodeURIComponent(co.pk) + '/';
    }

    /**
     * Retire de la médiathèque ce qui y a été rangé depuis cet élément, sous ce rôle (2026-09-14).
     * MÊME route que le rangement (`action=remove`) : un geste et son inverse ne divergent pas.
     * Seule la COPIE rangée disparaît — la sortie de l'app reste intacte, et la confirmation le dit.
     */
    /**
     * Un CHOIX du sous-menu médiathèque = `{asset_type, format}` — un RÔLE (app early-binding :
     * le fichier est déjà rendu) ou un FORMAT rendu à la demande (app late-binding : le master
     * est un texte, l'asset un document). Le serveur décrit chaque clé (`choices`) ; le menu
     * n'a rien à savoir de l'archétype de l'app.
     */
    function champsDuChoix(choix) {
        return { asset_type: (choix && choix.asset_type) || '',
                 output_format: (choix && choix.format) || '' };
    }

    // LA confirmation des retraits hors d'une file (`WamaApp.confirmRemoval`, celle de la page de la
    // médiathèque) : elle dit les documents du RAG et les éléments tirés de ce qui part, cases
    // décochées, et qu'un asset partagé est cédé (2026-12-25, 2026-12-27 — ce geste posait un
    // `confirm` nu). Sans la brique : la question seule.
    function retirerDeMediatheque(co, choix, deja) {
        var nom = (deja && deja.name) || '';
        var texte = 'Retirer « ' + (nom || 'cet asset') + ' » de la médiathèque ?\n'
                    + 'Le résultat de l\'application n\'est pas touché.';
        var app = global.WamaApp;
        var question = (app && app.confirmRemoval && deja && deja.asset_id)
            ? app.confirmRemoval(texte, { asset: deja.asset_id })
            : Promise.resolve({ ok: window.confirm(texte) });
        question.then(function (reponse) {
            if (!reponse.ok) return;
            var champs = champsDuChoix(choix);
            champs.action = 'remove';
            if (reponse.drawn) champs.drawn = '1';
            poster(urlMediatheque(co), champs).then(function (res) {
                if (res && res.success) {
                    if (!res.relinquished) dire('Retiré de la médiathèque : ' + nom, 'ok');
                    if (res.kept_back) dire('Resté dans la médiathèque — ' + res.kept_back, 'error');
                    if (app && app.settleRemoval) app.settleRemoval(reponse, res);
                } else dire('Retrait impossible — ' + ((res && res.error) || 'refusé'), 'error');
            });
        });
    }

    function rangerEnMediatheque(co, choix) {
        var url = urlMediatheque(co);
        poster(url, champsDuChoix(choix)).then(function (res) {
            if (res && res.success) dire('Ajouté à la médiathèque : ' + (res.name || ''), 'ok');
            // Le motif du refus est DIT : « précisez le rôle », « existe déjà »… Un geste qui
            // échoue en silence se re-tente à l'identique.
            else dire('Ajout impossible — ' + ((res && res.error) || 'refusé'), 'error');
        });
    }

    /**
     * Indexe l'élément au RAG — le SEUL geste d'interface qui le fait, offert par le menu « … »
     * de la card, de la sélection et de l'arbre de fichiers. L'inspecteur portait un second
     * bouton sur le même endpoint : retiré le 2026-11-01 (décision de Fabien, « il n'a plus de
     * sens, l'ajout au RAG se fait par les boutons d'actions »).
     * Le NIVEAU se CHOISIT dans le sous-menu du geste (`entreeRag`, 2026-12-08 — il venait du
     * défaut du profil depuis le 21/08, sans choix au clic : Fabien, « ça ne va pas du tout »).
     * `champs` désigne un ÉLÉMENT (`{app, pk}`) ou, depuis le 2026-10-14, un FICHIER de l'arbre
     * (`{path}`) — même endpoint, même brique serveur (`memory.index`).
     */
    var URL_RAG = '/common/api/rag/ajouter/';

    function refusRag(res) {
        if (res && (res.erreur || res.success === false)) return res.erreur || res.reason || 'refusé';
        if (!res || res.fragments == null) return 'échec';
        return '';
    }

    function ajouterAuRag(champs) {
        poster(URL_RAG, champs).then(function (res) {
            var refus = refusRag(res);
            if (refus) { dire('RAG — ' + refus, 'error'); return; }
            // « en attente de vectorisation » est DIT, pas tu : sans embedding le document ne
            // remonte pas encore au rappel sémantique.
            dire(res.fragments + ' fragment' + (res.fragments > 1 ? 's' : '')
                + ' au RAG · ' + (res.niveau || '') + ' · en attente de vectorisation', 'ok');
        });
    }

    /**
     * Plusieurs FICHIERS de l'arbre (sélection multiple) : un POST par fichier, EN SÉRIE (le
     * serveur découpe chaque document), puis UN bilan — les refus nommés un par un, un document
     * scanné ou une image disant pourquoi. Ce n'est pas un « tout ajouter » (décision du 21/08) :
     * ce sont les fichiers que l'utilisateur a désignés.
     */
    function ajouterFichiersAuRag(chemins, niveau) {
        var avecNiveau = function (champs) { if (niveau) champs.niveau = niveau; return champs; };
        if (chemins.length === 1) { ajouterAuRag(avecNiveau({ path: chemins[0] })); return; }
        var faits = 0, fragments = 0, refus = [];
        chemins.reduce(function (suite, chemin) {
            return suite.then(function () {
                return poster(URL_RAG, avecNiveau({ path: chemin })).then(function (res) {
                    var motif = refusRag(res);
                    if (motif) refus.push(chemin.split('/').pop() + ' : ' + motif);
                    else { faits += 1; fragments += res.fragments; }
                }, function () { refus.push(chemin.split('/').pop() + ' : échec'); });
            });
        }, Promise.resolve()).then(function () {
            if (faits) dire(faits + ' fichier' + (faits > 1 ? 's' : '') + ' au RAG · ' + fragments
                + ' fragment' + (fragments > 1 ? 's' : '') + ' · en attente de vectorisation', 'ok');
            if (refus.length) dire('RAG — non ajouté : ' + refus.join(' ; '), 'error');
        });
    }

    /**
     * LE NIVEAU d'un geste du RAG (2026-12-08, Fabien : « On ne peut choisir aucune option comme le
     * niveau auquel on veut l'ajouter. […] un simple menu déroulant avec les niveaux ») : une entrée
     * à SOUS-MENU, les niveaux lus à l'ouverture (`rag_level`, GET — la portée commune bornée par le
     * registre du RAG, `index.rag_levels`), celui du document COCHÉ quand il y est déjà. Un clic
     * appelle `agir(niveau)` : ajouter à ce niveau, ou y faire passer le document. Les PERSONNES
     * restent à « Partager… » — ce sous-menu ne dit que des niveaux. `designation` : ce qui désigne
     * le document à la lecture (`{app, pk}`, `{path}`, `{source_id}`, ou rien pour plusieurs
     * fichiers, qui n'ont pas UN niveau courant).
     */
    var URL_RAG_LEVEL = '/common/api/rag/niveau/';

    function entreeRag(libelle, designation, agir) {
        var query = Object.keys(designation || {}).map(function (k) {
            return encodeURIComponent(k) + '=' + encodeURIComponent(designation[k]);
        }).join('&');
        return {
            icone: 'fas fa-book-open-reader', libelle: libelle,
            sous: [{ chargement: true }],
            videLibelle: 'Aucun niveau ouvert à ce compte',
            charger: function () { return niveauxRag(query, agir); },
        };
    }

    function niveauxRag(query, agir) {
        return fetch(URL_RAG_LEVEL + (query ? '?' + query : ''), { credentials: 'same-origin' })
            .then(function (r) { return r.ok ? r.json() : {}; })
            .then(function (d) {
                return (d.levels || []).map(function (l) {
                    return {
                        icone: l.value === d.current ? 'fas fa-check wama-cm-coche' : 'fas fa-layer-group',
                        libelle: l.label,
                        agir: function () { agir(l.value); },
                    };
                });
            });
    }

    /** Fait passer un document DÉJÀ au RAG à `niveau` (`rag_level`, POST : les vecteurs restent) ;
     *  la page qui le liste l'apprend par `wama:rag-level` pour se relire. */
    function changerNiveauRag(sourceId, niveau) {
        poster(URL_RAG_LEVEL, { source_id: sourceId, niveau: niveau }).then(function (res) {
            var refus = refusRag(res);
            if (refus) { dire('RAG — ' + refus, 'error'); return; }
            dire('Niveau du document : ' + (res.niveau || niveau), 'ok');
            document.dispatchEvent(new CustomEvent('wama:rag-level', { detail: { source_id: sourceId } }));
        });
    }

    /** L'entrée de NIVEAU d'un document de « Mon RAG », lue sur le bouton de sa rangée
     *  (`[data-wama-rag-level]` = son `source_id`) : le même sous-menu au clic droit qu'au bouton. */
    function entreeNiveauDocument(sourceId) {
        var entry = entreeRag('Niveau', { source_id: sourceId },
                              function (niveau) { changerNiveauRag(sourceId, niveau); });
        entry.icone = 'fas fa-layer-group';      // l'icône du bouton de la ligne
        return entry;
    }

    // ── Les gestes d'ÉLÉMENT, pour des coordonnées `{surface, pk}` ─────────────────────
    //
    // Sortis d'`actionsTransverses` le 2026-09-18 (demande de Fabien : « on ne duplique pas le
    // code, on le réutilise ») pour que l'ARBRE DE FICHIERS les offre sur un fichier qui est la
    // SORTIE d'un élément — sans réécrire une ligne. Deux surfaces, UNE liste d'entrées, donc un
    // seul endroit où elle peut dériver ; et les mêmes endpoints serveur (partage, route commune
    // de la médiathèque, RAG), donc les mêmes refus.

    /** « Partager… » d'un ÉLÉMENT (pas d'un lot — le lot est le cas propre à la card). */
    function entreePartager(co, nom) {
        if (!global.WamaShare) return null;
        return {
            icone: 'fas fa-share-nodes', libelle: 'Partager…',
            agir: function () { WamaShare.ouvrir(co.surface, co.pk, nom, 'element'); },
        };
    }

    /**
     * Les DEUX « sorties complémentaires » (décision Fabien, 2026-09-11) : ranger dans la
     * MÉDIATHÈQUE et ajouter au RAG — deux façons de garder une sortie. Elles vont dans le « … »
     * et PAS dans la rangée : celle-ci est figée à cinq actions par les conventions
     * (`[⚙][▶][⬇][⧉][🗑]`), et l'arbitrage du 2026-09-08 dit déjà que « les sorties manquantes
     * vont dans les "..." ».
     *
     * « Ajouter au RAG » n'existait d'abord que dans l'inspecteur : il fallait ouvrir le volet
     * pour le trouver. Il vit ici depuis le 2026-09-11, et ici seulement depuis le 2026-11-01
     * (le bouton du volet faisait doublon).
     */
    function entreesGarder(co) {
        return [
            // MÉDIATHÈQUE — sous-menu des CHOIX, chargé à l'ouverture : des RÔLES (app
            // early-binding — le serveur ne rend que les rôles admissibles pour l'extension, et
            // UN SEUL quand l'app déclare ce qu'elle produit, 2026-09-18) ou des FORMATS (app
            // late-binding — ceux du bouton ⬇, rendus à la demande, 2026-09-18). On ne propose
            // donc jamais ce que le serveur refuserait.
            // ÉTAT PERSISTÉ (2026-09-14, demande de Fabien) : le serveur rend aussi les clés sous
            // lesquelles la sortie est DÉJÀ rangée (provenance de l'asset). Celles-là portent une
            // COCHE, et leur clic RETIRE l'asset — sans aller dans la médiathèque.
            {
                icone: 'fas fa-photo-film', libelle: 'Ajouter à la médiathèque…',
                sous: [{ chargement: true }],
                videLibelle: 'Rien à ranger (pas encore de résultat)',
                charger: function () {
                    return fetch(urlMediatheque(co), { credentials: 'same-origin' })
                        .then(function (r) { return r.json(); })
                        .then(function (d) {
                            var deja = d.in_library || {};
                            var choix = d.choices || {};
                            var cles = (d.candidates || []).slice();
                            // Une clé déjà rangée reste retirable même si le résultat a changé de
                            // format depuis : on ne la fait pas disparaître du menu.
                            Object.keys(deja).forEach(function (k) {
                                if (cles.indexOf(k) === -1) cles.push(k);
                            });
                            return cles.map(function (cle) {
                                var libelle = (d.labels || {})[cle] || cle;
                                // Repli : un serveur sans `choices` décrit des rôles (contrat d'avant).
                                var c = choix[cle] || { asset_type: cle, format: '' };
                                if (deja[cle]) {
                                    return {
                                        icone: 'fas fa-check wama-cm-coche', libelle: libelle,
                                        agir: function () { retirerDeMediatheque(co, c, deja[cle]); },
                                    };
                                }
                                return {
                                    icone: 'fas fa-plus', libelle: libelle,
                                    agir: function () { rangerEnMediatheque(co, c); },
                                };
                            });
                        });
                },
            },
            entreeRag('Ajouter au RAG', { app: co.surface, pk: co.pk }, function (niveau) {
                ajouterAuRag({ app: co.surface, pk: co.pk, niveau: niveau });
            }),
        ];
    }

    /**
     * FILIATION (2026-12-26, `ROUTE §10.7.17` marche ③) — d'où vient cette card, ce qui en est issu :
     * chaque ligne nomme l'autre élément, et son clic ouvre sa card dans la file de son app. Lu au
     * serveur à l'ouverture (`common/api/lineage/`), qui ne nomme jamais l'élément d'un autre compte.
     */
    function lineageEntry(co) {
        var ICONS = { rag: 'fas fa-book', kept_text: 'fas fa-book', asset: 'fas fa-photo-film',
                      copy: 'fas fa-clone', part: 'fas fa-puzzle-piece', variation: 'fas fa-shuffle',
                      extract: 'fas fa-scissors', output: 'fas fa-diagram-project' };
        function line(row) {
            var open = row.url && row.pk && global.WamaQueue && WamaQueue.openCard;
            return { icone: ICONS[row.relation] || 'fas fa-right-to-bracket', libelle: row.text,
                     desactive: !open, agir: function () { WamaQueue.openCard(row.url, row.pk); } };
        }
        function group(title, rows) {
            return rows.length ? [{ vide: true, libelle: title }].concat(rows.map(line)) : [];
        }
        return {
            icone: 'fas fa-sitemap', libelle: 'Filiation',
            sous: [{ chargement: true }],
            videLibelle: "Rien d'autre : cette card ne vient d'aucun élément, et rien n'en est issu",
            charger: function () {
                return fetch('/common/api/lineage/?surface=' + encodeURIComponent(co.surface)
                             + '&pk=' + encodeURIComponent(co.pk), { credentials: 'same-origin' })
                    .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
                    .then(function (d) {
                        var origins = group('Vient de', d.origins || []);
                        var issued = group('En sont issus', d.issued || []);
                        if (d.others) {
                            issued.push({ vide: true, libelle: d.others > 1
                                ? "et " + d.others + " éléments d'autres comptes"
                                : "et un élément d'un autre compte" });
                        }
                        return origins.concat(origins.length && issued.length ? [{ separateur: true }] : [], issued);
                    });
            },
        };
    }

    /**
     * TOUS les gestes d'élément pour des coordonnées — Partager…, Ajouter à la médiathèque…,
     * Ajouter au RAG — dans l'ordre du menu de card. C'est ce que l'arbre de fichiers consomme
     * (« Envoyer vers… », lui, y existe déjà par chemin, résolu au serveur). `nom` : ce que la
     * modale de partage affiche.
     */
    function entreesPourElement(co, nom) {
        return [entreePartager(co, nom)].filter(Boolean).concat(entreesGarder(co),
            global.WamaProtection ? [WamaProtection.entry([[co.surface, co.nature || 'element', String(co.pk)]])] : []);
    }

    /**
     * « Ajouter au RAG » pour des FICHIERS de l'arbre (2026-10-14, demande de Fabien) — UNE
     * entrée, quel que soit leur nombre. Le serveur remonte d'un fichier à l'élément dont il est
     * la sortie, lit sinon le texte d'un document déjà textuel, et refuse en le DISANT une image,
     * un son, un PDF scanné (`memory.index.add_file_to_rag`).
     */
    function entreeRagPourChemins(chemins) {
        var n = chemins.length;
        return entreeRag(n > 1 ? 'Ajouter ' + n + ' fichiers au RAG' : 'Ajouter au RAG',
                         n === 1 ? { path: chemins[0] } : null,
                         function (niveau) { ajouterFichiersAuRag(chemins, niveau); });
    }

    /** Un dépôt temporaire ou un dossier connecté n'est la sortie d'aucun élément : on n'interroge
     *  pas le serveur pour l'entendre dire (même forme que `is_path_allowed`). */
    function peutEtreUneSortie(chemin) {
        return !!chemin && chemin.indexOf('mounts/') !== 0 && !/^users\/\d+\/temp(\/|$)/.test(chemin);
    }

    /**
     * Les gestes d'élément pour un CHEMIN de `media/` (2026-09-18) : le serveur dit de quel
     * élément ce fichier est la SORTIE (`/common/api/element-pour-chemin/`, inverse du résolveur
     * « Envoyer vers »), puis ce sont exactement les entrées ci-dessus. Un fichier qui n'est la
     * sortie de rien (dépôt temporaire, entrée d'app, montage) n'a qu'un geste : « Ajouter au
     * RAG » sur le FICHIER (2026-10-14) — il rendait une liste vide jusque-là.
     */
    function entreesPourChemin(chemin, nom) {
        var fichier = [entreeRagPourChemins([chemin])];
        if (!peutEtreUneSortie(chemin)) return Promise.resolve(fichier);
        return fetch('/common/api/element-pour-chemin/?path=' + encodeURIComponent(chemin),
                     { credentials: 'same-origin' })
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (d) {
                if (!d || !d.surface || !d.pk) return fichier;
                return entreesPourElement({ surface: d.surface, pk: String(d.pk) }, nom);
            })
            .catch(function () { return fichier; });
    }

    /**
     * Les gestes de fichier de l'ARBRE pour sa sélection : un fichier seul → `entreesPourChemin`
     * (gestes de son élément, ou du fichier) ; plusieurs → « Ajouter N fichiers au RAG », le seul
     * geste qui vaille pour un groupe (partager N éléments exigerait N portées, comme sur les
     * cards). Pendant d'`WamaSendTo.entreesPourChemins`.
     */
    function entreesPourChemins(chemins, nom) {
        chemins = (chemins || []).filter(Boolean);
        if (!chemins.length) return Promise.resolve([]);
        if (chemins.length === 1) return entreesPourChemin(chemins[0], nom);
        return Promise.resolve([entreeRagPourChemins(chemins)]);
    }

    // ── Résultat de référence (port `reference_result`) ──────────────────────────────────
    //
    // Une route COMMUNE pour toutes les surfaces évaluables : l'URL émise vise un élément au
    // pk 0, on y substitue la nature (`element` | `lot`) et le pk. Le serveur mesure au moment
    // de la pose et rend la mesure — elle est DITE tout de suite, la page se recharge ensuite
    // pour que la card (onglet) et la card mère (ligne de comparaison) la montrent.
    function referenceTarget(card) {
        if (card.classList.contains('is-batch')) {
            var lot = lotDe(card);
            return lot && lot.dataset.batchId ? { nature: 'lot', pk: lot.dataset.batchId } : null;
        }
        return card.dataset.id ? { nature: 'element', pk: card.dataset.id } : null;
    }

    function referenceUrl(base, target) {
        return base.replace(/element\/0\/$/, target.nature + '/' + target.pk + '/');
    }

    /** « WER 12.3 % » — la mesure principale d'un élément, ou '' s'il n'y en a pas encore. */
    function measureSaid(item) {
        var primary = item && item.metrics && item.metrics[0];
        return (primary && primary.value != null)
            ? primary.metric.toUpperCase() + ' ' + (primary.value * 100).toFixed(1) + ' %' : '';
    }

    function referenceSaid(res) {
        var measure = measureSaid(res && res.item);
        if (measure) return 'Référence posée · ' + measure;
        if (res && res.batch) {
            return 'Référence posée sur ' + res.targets + ' élément' + (res.targets > 1 ? 's' : '')
                + ' · ' + res.measured + ' mesuré' + (res.measured > 1 ? 's' : '');
        }
        return 'Référence posée — la mesure suivra le résultat';
    }

    function chooseReference(card, d) {
        var target = referenceTarget(card);
        if (!target) return;
        var input = document.createElement('input');
        input.type = 'file';
        if (d.resultReferenceAccept) input.accept = d.resultReferenceAccept;
        input.addEventListener('change', function () {
            if (!input.files || !input.files[0]) return;
            poster(referenceUrl(d.resultReferenceUrl, target), { file: input.files[0] })
                .then(function (res) {
                    if (!res || res.ok === false) {
                        dire('Référence refusée — ' + ((res && (res.reason || res.error)) || 'échec'),
                             'error');
                        return;
                    }
                    dire(referenceSaid(res), 'ok');
                    setTimeout(function () { location.reload(); }, 900);
                });
        });
        input.click();
    }

    function removeReference(card, d) {
        var target = referenceTarget(card);
        if (!target) return;
        poster(referenceUrl(d.resultReferenceUrl, target), { action: 'remove' }).then(function (res) {
            if (!res || res.ok === false) { dire('Retrait impossible', 'error'); return; }
            if (!res.removed) { dire('Aucune référence à retirer', 'info'); return; }
            dire('Référence retirée', 'ok');
            setTimeout(function () { location.reload(); }, 600);
        });
    }

    function referenceEntry(card, d) {
        var lot = card.classList.contains('is-batch');
        return {
            icone: 'fas fa-scale-balanced',
            libelle: lot ? 'Référence du lot…' : 'Résultat de référence…',
            sous: [
                { icone: 'fas fa-file-import', libelle: lot ? 'Joindre (à tout le lot)…' : 'Joindre…',
                  agir: function () { chooseReference(card, d); } },
                { icone: 'fas fa-xmark', libelle: 'Retirer', danger: true,
                  agir: function () { removeReference(card, d); } },
            ],
        };
    }

    function importUrl(base, pk) {
        return base.replace(/\/0\/$/, '/' + pk + '/');
    }

    function chooseResult(card, d) {
        var input = document.createElement('input');
        input.type = 'file';
        if (d.resultReferenceAccept) input.accept = d.resultReferenceAccept;
        input.addEventListener('change', function () {
            if (!input.files || !input.files[0]) return;
            poster(importUrl(d.resultImportUrl, card.dataset.id), { file: input.files[0] })
                .then(function (res) {
                    if (!res || res.ok === false) {
                        dire('Résultat refusé — ' + ((res && (res.reason || res.error)) || 'échec'),
                             'error');
                        return;
                    }
                    var measure = measureSaid(res.item);
                    dire('Résultat existant repris' + (measure ? ' · ' + measure : ''), 'ok');
                    setTimeout(function () { location.reload(); }, 900);
                });
        });
        input.click();
    }

    function importEntry(card, d) {
        return {
            icone: 'fas fa-file-circle-check', libelle: 'Résultat existant…',
            sous: [
                { icone: 'fas fa-file-import', libelle: 'Reprendre un fichier…',
                  agir: function () { chooseResult(card, d); } },
                { icone: 'fas fa-xmark', libelle: 'Retirer le fichier', danger: true,
                  agir: function () {
                      poster(importUrl(d.resultImportUrl, card.dataset.id), { action: 'remove' })
                          .then(function (res) {
                              dire(res && res.removed ? 'Fichier retiré — le résultat reste jusqu’à la relance'
                                                      : 'Aucun résultat existant à retirer',
                                   res && res.removed ? 'ok' : 'info');
                          });
                  } },
            ],
        };
    }

    /**
     * « Retirer de ma file » — une entrée REÇUE quitte la file de son destinataire, sans rien
     * supprimer : ni l'élément, ni la file de son propriétaire (`common/services/reception.py`).
     * L'unité est l'ENTRÉE : depuis une card d'un lot reçu, c'est le lot qui part (le libellé le
     * dit). Elle revient par « Réafficher » dans la barre de la file. Coordonnées = celles du
     * partage (`WamaShare`).
     */
    function entreeRetirerDeMaFile(card, enveloppe, estMere) {
        var groupe = enveloppe.classList.contains('batch-group');
        return {
            icone: 'fas fa-eye-slash',
            libelle: groupe ? 'Retirer le lot de ma file' : 'Retirer de ma file',
            agir: function () {
                var c = estMere ? WamaShare.coordonneesDuLot(card) : WamaShare.coordonnees(card);
                if (!c) { dire('Coordonnées de la card introuvables', 'error'); return; }
                poster('/common/api/reception/', {
                    surface: c.surface, pk: c.pk, nature: c.nature || 'element', action: 'hide',
                }).then(function (res) {
                    if (!res || !res.done) {
                        dire('Impossible de la retirer — ' + ((res && res.reason) || 'refusé'), 'error');
                        return;
                    }
                    enveloppe.remove();
                    dire('Retirée de votre file — rien n’est supprimé ; « Réafficher » dans la barre '
                         + 'de la file la remet.', 'ok');
                });
            },
        };
    }

    /**
     * « Désactiver » / « Réactiver » — une card sort de ce qui la CONTIENT, sans être retirée
     * (2026-12-01, décision de Fabien : « on a qu'à la désactiver ») : une card dérivée sort de ce
     * que sa source compose, toute card d'un lot sort de ce que le lot lance (généralisé le
     * 2026-12-20, `card_activity`). Ses réglages et ses fichiers restent, la réactiver la rend.
     * Route commune `data-card-active-url` (pk 0) ; l'état se lit sur la card (`INACTIVE_CLASS`).
     */
    var INACTIVE_CLASS = 'wama-card-inactive';
    // Les cards DÉSACTIVÉES lues ou réglées, par file (`app:id`) : une card RAFRAÎCHIE par la file
    // (`replaceWith` d'une card neuve, `wama-app-base.js`, `wama-inspector.js`) reprend son état,
    // que le serveur ne pose pas dans son gabarit (revérification du 2026-12-01).
    var inactiveKeys = new Set();

    function activityKey(queue, id) { return (queue.dataset.wamaDnd || '') + ':' + id; }

    function applyInactive(queue) {
        queue.querySelectorAll('.wama-card[data-id]:not(.is-batch)').forEach(function (c) {
            c.classList.toggle(INACTIVE_CLASS, inactiveKeys.has(activityKey(queue, c.dataset.id)));
        });
        // Le pied d'un lot et le cadre de sa source ne comptent que les cards actives.
        if (global.WamaQueueActions && WamaQueueActions.syncLot) {
            queue.querySelectorAll('.wama-derived > .batch-group').forEach(function (g) { WamaQueueActions.syncLot(g); });
        }
    }

    /** La card SOURCE d'une card dérivée, redemandée au serveur (2026-12-02) : le geste vient
     *  d'écrire un de ses réglages — ce que ses process montrent (« périmé ») en dépend. La file
     *  dit la source (`data-derived-of`) et l'adresse d'une card (`data-card-url`) ; le
     *  remplacement est celui de tout réglage enregistré (`WamaApp.fetchCard`). */
    function refreshSourceCard(card) {
        var under = card.closest('.wama-derived[data-derived-of]');
        var queue = file(card);
        if (!under || !queue || !global.WamaApp || !WamaApp.fetchCard) return;
        var id = under.dataset.derivedOf;
        var source = Array.prototype.filter.call(
            queue.querySelectorAll('.wama-card[data-id="' + id + '"]:not(.is-batch)'),
            function (c) { return !under.contains(c); })[0];
        var entry = source && source.closest('[data-card-url]');
        if (!entry) return;
        WamaApp.fetchCard(entry.dataset.cardUrl, id)
            .then(function (fresh) { if (fresh && source.isConnected) source.replaceWith(fresh); });
    }

    /** Une card a-t-elle un CONTENANT où l'on peut la désactiver : sa source, ou un lot ? */
    function contained(card) { return !!(card.closest('.wama-derived') || lotDe(card)); }

    /** Une source désactivée garde ses EXTRAITS actifs (décision de Fabien, 2026-12-24) : la page le
     *  dit et propose de les désactiver aussi. Ses variations et ses parties, elles, la suivent. */
    function offerExtractsOff(url, queue, extracts) {
        var n = (extracts || []).length;
        if (!n) return;
        WamaApp.ask({
            text: (n > 1 ? n + ' extraits de cette card restent actifs. Les désactiver aussi ?'
                         : 'Un extrait de cette card reste actif. Le désactiver aussi ?'),
            okLabel: 'Désactiver', danger: false,
        }).then(function (answer) { if (answer.ok) turnExtractsOff(url, queue, extracts); });
    }

    function turnExtractsOff(url, queue, extracts) {
        var fd = new FormData();
        extracts.forEach(function (id) { fd.append('ids', id); });
        fd.append('active', 'false');
        fetch(url, { method: 'POST', headers: { 'X-CSRFToken': csrf() }, body: fd })
            .then(function (r) { return r.json().catch(function () { return { error: 'HTTP ' + r.status }; }); })
            .then(function (res) {
                if (!res || res.error) { dire('Impossible — ' + ((res && res.error) || 'refusé'), 'error'); return; }
                if (queue) readInactive(queue);
                dire(res.changed + (res.changed > 1 ? ' extraits désactivés.' : ' extrait désactivé.'), 'ok');
            });
    }

    function cardActiveEntry(card, d) {
        if (!d.cardActiveUrl || !card.dataset.id || !contained(card)) return null;
        var inactive = card.classList.contains(INACTIVE_CLASS);
        return {
            icone: inactive ? 'fas fa-toggle-off' : 'fas fa-toggle-on',
            libelle: inactive ? 'Réactiver' : 'Désactiver',
            agir: function () {
                poster(avecPk(d.cardActiveUrl, card.dataset.id), { active: inactive ? 'true' : 'false' })
                    .then(function (res) {
                        if (!res || res.error || typeof res.active !== 'boolean') {
                            dire('Impossible — ' + ((res && res.error) || 'refusé'), 'error');
                            return;
                        }
                        var queue = file(card), key = queue && activityKey(queue, card.dataset.id);
                        if (key) { if (res.active) inactiveKeys.delete(key); else inactiveKeys.add(key); }
                        card.classList.toggle(INACTIVE_CLASS, !res.active);
                        if (res.changed) refreshSourceCard(card);
                        dire(res.active ? 'Réactivée : elle entre de nouveau dans ce qui la contient.'
                                        : 'Désactivée : son lot (ou ce que compose sa card) se fait '
                                          + 'sans elle — rien n’est retiré.', 'ok');
                        // Ses variations et ses parties suivent : la file relit l'état de toutes.
                        if (queue) readInactive(queue);
                        offerExtractsOff(d.cardActiveUrl, queue, res.active_extracts);
                    });
            },
        };
    }

    /**
     * Les mêmes gestes sur une SÉLECTION (2026-12-20, décision de Fabien) : « Désactiver (N) »,
     * « Réactiver (N) » et « Activer seulement la sélection (N) » — les autres cards de leurs lots
     * se désactivent. Activer n'est JAMAIS l'effet de bord d'un autre geste sur la sélection : ce
     * sont des gestes à part. Une requête ; la file relit ensuite l'état de toutes ses cards.
     */
    function selectionActiveEntries(targets, d) {
        var held = targets.filter(contained);
        if (!d.cardActiveUrl || held.length < 2) return [];
        function post(fields, ok) {
            var fd = new FormData();
            held.forEach(function (c) { fd.append('ids', c.dataset.id); });
            Object.keys(fields).forEach(function (k) { fd.append(k, fields[k]); });
            fetch(d.cardActiveUrl, { method: 'POST', headers: { 'X-CSRFToken': csrf() }, body: fd })
                .then(function (r) { return r.json().catch(function () { return { error: 'HTTP ' + r.status }; }); })
                .then(function (res) {
                    if (!res || res.error) { dire('Impossible — ' + ((res && res.error) || 'refusé'), 'error'); return; }
                    var queue = file(held[0]);
                    if (queue) readInactive(queue);
                    dire(ok, 'ok');
                    offerExtractsOff(d.cardActiveUrl, queue, res.active_extracts);
                });
        }
        var n = ' (' + held.length + ')';
        return [
            { icone: 'fas fa-toggle-on', libelle: 'Activer seulement la sélection' + n,
              agir: function () { post({ only: 'true' },
                  'Seule la sélection est active dans ses lots — les autres cards restent à leur place.'); } },
            { icone: 'fas fa-toggle-off', libelle: 'Désactiver' + n,
              agir: function () { post({ active: 'false' }, 'Désactivées — rien n’est retiré.'); } },
            { icone: 'fas fa-toggle-on', libelle: 'Réactiver' + n,
              agir: function () { post({ active: 'true' }, 'Réactivées.'); } },
        ];
    }

    /**
     * VERSIONS (2026-12-03, `WAMA_COLLABORATION §7.0`) : garder le résultat d'une card finie, ou le
     * garder puis la relancer. Un choix EXPLICITE : ↻ seul remplace le résultat, comme avant.
     * Deux gestes sur la même chose ne se suivent pas dans un menu (Fabien, 2026-12-08,
     * `CARD_DESIGN`) : ils se rangent sous UNE entrée « Versions », en sous-menu.
     */
    function versionEntries(card) {
        var coords = global.WamaShare && WamaShare.coordonnees(card);
        var queue = file(card);
        if (!global.WamaCardVersions || !coords || !card.dataset.id) return [];
        // L'INTERRUPTEUR (2026-12-13, décision de Fabien) : les versions s'activent pour une card ;
        // désactivées, on ne les montre ni n'en garde — aucune n'est effacée.
        var switchUrl = queue && queue.dataset.cardVersionsUrl;
        var on = !switchUrl || versionKeys.has(versionKey(coords));
        var toggle = switchUrl ? {
            icone: on ? 'fas fa-toggle-on' : 'fas fa-toggle-off',
            libelle: on ? 'Désactiver les versions' : 'Activer les versions',
            agir: function () {
                poster(versionSwitchUrl(switchUrl, coords), { on: on ? 'false' : 'true' }).then(function (res) {
                    if (!res || res.error || typeof res.on !== 'boolean') {
                        dire('Impossible — ' + ((res && res.error) || 'refusé'), 'error');
                        return;
                    }
                    if (res.on) versionKeys.add(versionKey(coords)); else versionKeys.delete(versionKey(coords));
                    dire(res.message, 'ok');
                    // Le volet montre (ou cesse de montrer) les versions de la card regardée.
                    // (l'événement de `wama-card-versions.js`, sa forme : `{surface, pks}`).
                    document.dispatchEvent(new CustomEvent('wama:card-versions',
                        { detail: { surface: String(coords.surface), pks: [String(coords.pk)] } }));
                });
            } } : null;
        var done = String(card.dataset.status || '').toUpperCase() === 'SUCCESS';
        var entries = [];
        if (on && done) {
            entries.push({ icone: 'fas fa-bookmark', libelle: 'Garder cette version',
                           agir: function () { WamaCardVersions.keep(coords).catch(function () {}); } });
            var again = card.querySelector('.wama-cycle-btn[data-cycle-action="restart"]:not([data-process])');
            if (again) entries.push({
                icone: 'fas fa-clock-rotate-left', libelle: 'Garder cette version et relancer',
                agir: function () {
                    WamaCardVersions.keep(coords).then(function () { again.click(); }, function () {});
                } });
        }
        if (toggle) entries.push(toggle);
        if (!entries.length) return [];
        if (entries.length === 1 && !toggle) return entries;
        return [{ icone: 'fas fa-bookmark', libelle: 'Versions', sous: entries }];
    }

    /** Les cards dont les versions sont ACTIVÉES, par `<surface>:<pk>` — lues par file au chargement. */
    var versionKeys = new Set();
    function versionKey(coords) { return coords.surface + ':' + coords.pk; }
    /** La route de l'interrupteur pour la SURFACE de la card (l'audio de l'enhancer a la sienne). */
    function versionSwitchUrl(url, coords) {
        return url.replace(/\/card\/[^/]+\/0\//, '/card/' + encodeURIComponent(coords.surface) + '/'
                           + encodeURIComponent(coords.pk) + '/');
    }

    /** Lit les cards d'une file dont les versions sont activées — UNE requête par surface présente. */
    function readVersions(queue) {
        if (!global.WamaShare) return;
        var bySurface = {};
        queue.querySelectorAll('.wama-card[data-id]:not(.is-batch)').forEach(function (c) {
            var coords = WamaShare.coordonnees(c);
            if (coords && coords.surface) (bySurface[coords.surface] = bySurface[coords.surface] || []).push(coords);
        });
        Object.keys(bySurface).forEach(function (surface) {
            var list = bySurface[surface];
            var url = versionSwitchUrl(queue.dataset.cardVersionsUrl, { surface: surface, pk: 0 });
            fetch(url + '?ids=' + encodeURIComponent(list.map(function (c) { return c.pk; }).join(',')),
                  { headers: { 'Accept': 'application/json' } })
                .then(function (r) { return r.ok ? r.json() : null; })
                .then(function (res) {
                    if (!res) return;
                    list.forEach(function (c) { versionKeys.delete(versionKey(c)); });
                    (res.on || []).forEach(function (pk) { versionKeys.add(surface + ':' + pk); });
                })
                .catch(function () { /* état non lu : les cards gardent l'état retenu */ });
        });
    }

    /** Le même geste pour CHAQUE card réussie d'un lot (2026-12-04) : les versions sont celles des cards. */
    function batchVersionEntry(card) {
        var coords = global.WamaShare && WamaShare.coordonneesDuLot(card);
        var group = card.closest('.batch-group');
        if (!global.WamaCardVersions || !coords || !group
            || !group.querySelector('.wama-card[data-id][data-status="SUCCESS"]:not(.is-batch)')) return null;
        return { icone: 'fas fa-bookmark', libelle: 'Garder une version de chaque card',
                 agir: function () { WamaCardVersions.keepBatch(coords).catch(function () {}); } };
    }

    /** Lancer un lot MESURÉ plusieurs fois d'affilée (2026-12-04) : un modèle ne rend pas deux fois la même
     *  chose, et l'écart entre les passages s'affiche sur la ligne « Évaluation » du lot. Le lancement est
     *  celui de son ▶ : mêmes réglages, même suite. Depuis la marche 5 de l'ordonnanceur de lot
     *  (`ROUTE §10.6` 4.5, 2026-12-14), le passage est une unité DU LOT — le suivant part quand toutes les
     *  cards ont fini celui-ci — et chaque passage se garde comme VERSION (case cochée par défaut), dans la
     *  limite « versions gardées » du propriétaire, que la card mère porte (`data-kept-versions` : absente
     *  quand ses cards n'ont pas de versions, 0 sans limite), comme la borne du nombre de passages
     *  (`data-max-passes`, `process_control.MAX_PASSES`). Le serveur refait le contrôle. */
    function batchPassesEntry(card) {
        var group = card.closest('.batch-group');
        var start = group && group.querySelector('.batch-start-btn[data-batch-start-url][data-max-passes]');
        if (!start || !group.querySelector('.wama-batch-evaluation[data-measured]')) return null;
        var maxPasses = parseInt(start.getAttribute('data-max-passes'), 10);
        var versions = start.hasAttribute('data-kept-versions');
        var limit = parseInt(start.getAttribute('data-kept-versions') || '0', 10) || 0;
        var most = limit ? Math.min(limit, maxPasses) : maxPasses;
        // Une limite sous deux versions ne laisse garder aucune répétition : la case part décochée.
        var canKeep = versions && (!limit || limit >= 2);
        return { icone: 'fas fa-repeat', libelle: 'Lancer plusieurs passages…', agir: function () {
            WamaApp.ask({
                text: 'Refaire tout le lot plusieurs fois d’affilée, sans rien changer, pour voir de combien la '
                    + 'mesure varie. Le passage suivant part quand toutes les cards ont fini le leur ; le résultat '
                    + 'de chaque card est celui du dernier passage ; arrêter une card arrête sa répétition.'
                    + (versions && limit
                        ? '\n\nVotre limite de versions gardées est de ' + limit + (canKeep
                            ? ' : au plus ' + most + ' passages se gardent comme versions.'
                            : ' : les passages ne peuvent pas se garder comme versions.') : ''),
                okLabel: 'Lancer', danger: false,
                input: { label: 'Nombre de passages (2 à ' + maxPasses + ')',
                         value: String(Math.max(2, Math.min(3, canKeep ? most : maxPasses))) },
                option: versions ? { label: 'Garder chaque passage comme version', checked: canKeep } : null,
            }).then(function (answer) {
                if (!answer.ok || !answer.value) return;
                var count = parseInt(answer.value, 10);
                if (versions && answer.option && limit && count > limit) {
                    WamaApp.toast('Au plus ' + limit + ' passages gardés comme versions (votre limite de versions'
                        + ' gardées) : lancez-en moins, ou décochez « Garder chaque passage comme version ».', 'warning');
                    return;
                }
                start.dataset.passes = answer.value;
                if (versions) start.dataset.keepVersions = answer.option ? '1' : '0';
                start.click();
                delete start.dataset.passes;
                delete start.dataset.keepVersions;
            });
        } };
    }

    var REREAD_AFTER_MS = 400;         // une rafale de cards remplacées, puis UNE relecture

    /** Lit les cards DÉSACTIVÉES d'une file — UNE requête — et REMPLACE l'état retenu de
     *  ces cards : ce que le serveur dit fait foi (une card réactivée ailleurs redevient active). */
    function readInactive(queue) {
        var cards = Array.prototype.slice.call(
            queue.querySelectorAll('.wama-card[data-id]:not(.is-batch)'));
        if (!cards.length) return;
        var ids = cards.map(function (c) { return c.dataset.id; });
        fetch(queue.dataset.cardActiveUrl + '?ids=' + encodeURIComponent(ids.join(',')),
              { headers: { 'Accept': 'application/json' } })
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (res) {
                if (!res) return;
                ids.forEach(function (id) { inactiveKeys.delete(activityKey(queue, id)); });
                (res.inactive || []).forEach(function (id) {
                    inactiveKeys.add(activityKey(queue, id));
                });
                applyInactive(queue);
            })
            .catch(function () { /* état non lu : les cards gardent l'état retenu */ });
    }

    /** Une card ENTIÈRE est-elle arrivée dans la file (remplacée par un rafraîchissement, née) ? */
    function cardCameIn(records) {
        return records.some(function (record) {
            return Array.prototype.some.call(record.addedNodes || [], function (node) {
                return node.nodeType === 1 && ((node.matches && node.matches('.wama-card'))
                    || (node.querySelector && node.querySelector('.wama-card')));
            });
        });
    }

    /** Les cards DÉSACTIVÉES d'une file, marquées au chargement — UNE requête par file. */
    function markInactiveCards() {
        document.querySelectorAll('[data-wama-dnd][data-card-active-url]').forEach(function (queue) {
            // Une card remplacée par un rafraîchissement — ou désactivée après le chargement —
            // reprend l'état retenu : un changement de classe n'est pas un ajout de nœud, l'observateur
            // ne se relance pas lui-même. L'état est un RÉGLAGE de la card source (2026-12-02), que
            // sa ⚙, la sélection ou l'assistant changent aussi : la file remplace alors la card source.
            followQueue(queue, readInactive, function () { applyInactive(queue); });
        });
        // Les versions ACTIVÉES (2026-12-13) : lues de même, et relues pour une card qui arrive.
        document.querySelectorAll('[data-wama-dnd][data-card-versions-url]').forEach(function (queue) {
            followQueue(queue, readVersions);
        });
    }

    /** Lit l'état des cards d'une file au chargement, puis le RELIT quand des cards y arrivent (une
     *  card née, remplacée par un rafraîchissement), une fois la rafale passée ; `each` à chaque
     *  changement. Un avancement qui réécrit un texte n'est pas une card qui arrive : aucune relecture. */
    function followQueue(queue, read, each) {
        if (global.MutationObserver) {
            var again = null;
            new MutationObserver(function (records) {
                if (each) each();
                if (!cardCameIn(records || [])) return;
                clearTimeout(again);
                again = setTimeout(function () { read(queue); }, REREAD_AFTER_MS);
            }).observe(queue, { childList: true, subtree: true });
        }
        read(queue);
    }

    /** Coordonnées de partage d'une card reçue (sa mère → le lot). */
    function coordonneesRecues(card, estMere) {
        if (!global.WamaShare) return null;
        return estMere ? WamaShare.coordonneesDuLot(card) : WamaShare.coordonnees(card);
    }

    /** DEMANDER un niveau (2026-10-03, `common/services/access_requests.py`) : le propriétaire est
     *  prévenu dans WAMA ; la réponse arrive en notification. */
    function demanderAcces(c, level) {
        return poster('/common/api/access/request/', {
            surface: c.surface, pk: c.pk, nature: c.nature || 'element', level: level,
        }).then(function (res) {
            if (res && res.requested) dire('Demande envoyée — le propriétaire est prévenu.', 'ok');
            else dire('Demande impossible — ' + ((res && res.reason) || 'refusée'), 'error');
        });
    }

    /**
     * « Mon accès » — sur une card REÇUE (décision de Fabien, 2026-10-03) : le niveau courant,
     * COCHÉ ; les demandes par niveau (modification, collaboration : grisées « bientôt » tant que
     * leur mode n'existe pas) ; la demande de PROPRIÉTÉ, honorable dès aujourd'hui. Résolu au
     * serveur à l'ouverture du sous-menu (une demande déjà en attente le dit).
     */
    function entreeMonAcces(card, estMere) {
        return {
            icone: 'fas fa-user-lock', libelle: 'Mon accès',
            sous: [{ chargement: true }],
            charger: function () {
                var c = coordonneesRecues(card, estMere);
                if (!c) return Promise.resolve([{ vide: true, libelle: 'Coordonnées introuvables' }]);
                var q = '?surface=' + encodeURIComponent(c.surface) + '&pk=' + encodeURIComponent(c.pk)
                    + '&nature=' + encodeURIComponent(c.nature || 'element');
                return fetch('/common/api/access/' + q, { headers: { 'Accept': 'application/json' } })
                    .then(function (r) { return r.ok ? r.json() : null; })
                    .then(function (d) {
                        if (!d) return [{ vide: true, libelle: 'Accès indisponible' }];
                        var pending = d.pending || {};
                        // La LECTURE est comprise dans tout accès supérieur : elle ne se « demande »
                        // pas quand on collabore déjà.
                        var lignes = (d.modes || []).filter(function (m) {
                            return !(m.key === 'read' && d.mode !== 'read');
                        }).map(function (m) {
                            if (m.key === d.mode) {
                                return { icone: 'fas fa-check wama-cm-coche', desactive: true,
                                         libelle: m.icon + ' ' + m.label + ' — votre accès' };
                            }
                            if (!m.available) {
                                return { icone: 'fas fa-hourglass-half', desactive: true,
                                         libelle: 'Demander : ' + m.label + ' (bientôt)' };
                            }
                            return pending[m.key]
                                ? { icone: 'fas fa-paper-plane', desactive: true,
                                    libelle: m.label + ' — demande envoyée' }
                                : { icone: 'fas fa-paper-plane', libelle: 'Demander : ' + m.label,
                                    agir: function () { demanderAcces(c, m.key); } };
                        });
                        lignes.push({ separateur: true });
                        lignes.push(pending.own
                            ? { icone: 'fas fa-crown', desactive: true,
                                libelle: 'Propriété — demande envoyée à ' + (d.owner || 'son propriétaire') }
                            : { icone: 'fas fa-crown', libelle: 'Demander à en devenir propriétaire',
                                agir: function () { demanderAcces(c, 'own'); } });
                        return lignes;
                    });
            },
        };
    }

    // RENOMMER LE LOT… (2026-10-19, `common/services/batch_identity.py`) : le nom donné prime sur
    // le titre que WAMA dérive du contenu (entrée commune, origine, plage des entrées) ; vide = le
    // lot reprend son titre dérivé. Le geste « Renommer » du gestionnaire de fichiers : une invite,
    // un POST. Coordonnées du lot = celles du partage (`WamaShare.coordonneesDuLot`).
    function renameBatchEntry(card, coords) {
        return {
            icone: 'fas fa-pen', libelle: 'Renommer le lot…',
            agir: function () {
                var current = card.dataset.batchLabel || card.dataset.batchTitle || '';
                var label = prompt('Nom du lot (vide : le nom déduit de son contenu)', current);
                if (label === null) return;
                poster('/common/api/batch/' + encodeURIComponent(coords.surface) + '/'
                       + encodeURIComponent(coords.pk) + '/label/', { label: label })
                    .then(function (res) {
                        if (!res || !res.ok) {
                            dire('Renommage impossible — ' + ((res && (res.error || res.reason)) || 'refusé'), 'error');
                            return;
                        }
                        showBatchIdentity(card, res.identity || {});
                    });
            },
        };
    }

    // L'identité recalculée par le serveur, posée sur la card mère sans rechargement : titre,
    // nom donné, ce qui varie (repères `data-batch-field` de `_batch_card.html`).
    function showBatchIdentity(card, identity) {
        var title = identity.title || '';
        card.dataset.batchTitle = title;
        card.dataset.batchLabel = identity.manual || '';
        var span = card.querySelector('[data-batch-field="title"]');
        // Le titre entier au survol s'il est coupé : `WamaFullText` (base.html), pas un `title` recopié.
        if (span) { span.textContent = title || 'Batch'; }
        var details = card.querySelector('[data-batch-field="details"]');
        // Le pied d'un lot de pistes ou d'extraits nomme ses cards : renommer le lot n'y change rien.
        if (details && !card.classList.contains('is-lot-foot')) {
            var text = (identity.details || []).join(' · ');
            details.textContent = text;
        }
    }

    function actionsTransverses(card, cibles) {
        var q = file(card);
        if (!q) return [];
        var d = q.dataset;
        var entrees = [];
        // Les gestes d'ÉLÉMENT (sortir du lot, ajouter à un lot) ne valent pas pour la MÈRE : elle
        // n'a pas de `data-id`, ils posteraient `undefined`. Elle a ses gestes de lot, plus bas.
        var estLot = card.classList.contains('is-batch');
        // Entrée REÇUE (2026-10-02, `WAMA_COLLABORATION §3bis.2`) : ses gestes sont ceux du
        // destinataire — la retirer de SA file, la dupliquer, l'envoyer vers… Les gestes qui
        // modifient l'élément ou son lot (sortir du lot, former un lot, partager, transférer)
        // appartiennent au propriétaire : le serveur les refuserait, on ne les offre pas.
        function recueDe(el) { return el.closest ? el.closest('[data-received-from]') : null; }
        var recue = recueDe(card);
        var selectionRecue = cibles.some(recueDe);
        var dansUnLot = (estLot || recue) ? [] : cibles.filter(lotDe);

        if (!estLot && cibles.length === 1 && makesOwnVersion(card)) {
            entrees.push({ icone: 'fas fa-pen', libelle: 'Créer ma version', agir: function () { createOwnVersion(card); } });
        }
        if (recue && cibles.length === 1 && global.WamaShare) {
            entrees.push(entreeMonAcces(card, estLot));
            entrees.push(entreeRetirerDeMaFile(card, recue, estLot));
        }

        // DÉSACTIVER / RÉACTIVER une card dérivée (2026-12-01, `card_activity`) : elle reste à sa
        // place ; ce que compose sa card source (le mélange des pistes) se fait sans elle.
        if (!estLot && !recue && cibles.length === 1) {
            var activeEntry = cardActiveEntry(card, d);
            if (activeEntry) entrees.push(activeEntry);
        }
        if (!estLot && !selectionRecue && cibles.length > 1) {
            selectionActiveEntries(cibles, d).forEach(function (entry) { entrees.push(entry); });
        }
        // Une version se garde par qui peut MODIFIER la card : son propriétaire, ou qui y collabore.
        if (cibles.length === 1 && (!recue || enCollaboration(recue, card))) {
            (estLot ? [batchPassesEntry(card), batchVersionEntry(card)] : versionEntries(card)).forEach(function (entry) {
                if (entry) entrees.push(entry);
            });
        }

        if (d.dndRemoveUrl && dansUnLot.length) {
            entrees.push({
                icone: 'fas fa-object-ungroup', libelle: dansUnLot.length > 1
                    ? 'Sortir du lot (' + dansUnLot.length + ')' : 'Sortir du lot',
                agir: function () {
                    // Séquentiel : chaque sortie recalcule le lot d'origine (et peut le vider).
                    dansUnLot.reduce(function (p, c) {
                        return p.then(function (motif) {
                            if (motif) return motif;
                            return poster(avecPk(d.dndRemoveUrl, c.dataset.id), {})
                                .then(function (res) {
                                    return (res && (res.success === false || res.unwrapped === false))
                                        ? (res.reason || 'refusé') : null;
                                });
                        });
                    }, Promise.resolve(null)).then(function (motif) {
                        if (motif) dire('Sortie du lot impossible — ' + motif, 'error');
                        else location.reload();
                    });
                },
            });
        }

        // ↑ PROMOUVOIR / ↓ RÉALIGNER : à côté des RÉGLAGES depuis le 2026-11-05 (Fabien : « ne pas
        // disperser les choses ») — la ⚙ et le volet d'une card mère ou fille les portent, avec leur
        // portée (`WamaParams.batchAlignment`). Ils étaient ici depuis le 2026-11-02.

        if (d.dndMergeUrl && cibles.length > 1 && !selectionRecue) {
            entrees.push({
                icone: 'fas fa-layer-group', libelle: 'Former un lot (' + cibles.length + ')',
                agir: function () {
                    // `ids` répété : la fabrique commune lit JSON ET champ répété
                    // (`queue_manipulation.ids_from_request`), vérifié au code.
                    var fd = new FormData();
                    cibles.forEach(function (c) { fd.append('ids', c.dataset.id); });
                    fetch(d.dndMergeUrl, {
                        method: 'POST', headers: { 'X-CSRFToken': csrf() }, body: fd,
                    }).then(function (r) {
                        return r.json().catch(function () { return { success: r.ok }; })
                            .then(function (res) {
                                if (res && res.consolidated) { location.reload(); return; }
                                dire('Lot impossible — ' + (res && res.reason
                                    ? res.reason : 'ces éléments ne peuvent pas cohabiter'), 'error');
                            });
                    });
                },
            });
        }

        // UN PROCESS DE LA CARD D'ORIGINE SUR UNE SÉLECTION DE SES CARDS DÉRIVÉES (2026-11-16,
        // demande de Fabien : sélectionner les pistes séparées à refusionner, clic droit). Les
        // process offerts sont DÉCLARÉS (`ProcessSpec.from_selection`, attribut posé par
        // `queue_dnd_attrs`) ; des cards d'un MÊME lot — celui où vivent les cards dérivées. Le
        // serveur juge le reste (toutes tirées d'une même card) et dit pourquoi il refuse.
        var memeLot = cibles.length > 1 && lotDe(cibles[0])
            && cibles.every(function (c) { return lotDe(c) === lotDe(cibles[0]); });
        if (d.selectionProcesses && memeLot && !estLot && !selectionRecue) {
            var offerts = [];
            try { offerts = JSON.parse(d.selectionProcesses) || []; } catch (e) { offerts = []; }
            offerts.forEach(function (p) {
                entrees.push({
                    icone: 'fas ' + (p.icon || 'fa-play'), libelle: p.label + ' (' + cibles.length + ')',
                    agir: function () {
                        var fd = new FormData();
                        cibles.forEach(function (c) { fd.append('ids', c.dataset.id); });
                        fetch(p.url, { method: 'POST', headers: { 'X-CSRFToken': csrf() }, body: fd })
                            .then(function (r) { return r.json().catch(function () { return { error: 'HTTP ' + r.status }; }); })
                            .then(function (res) {
                                if (res && res.success) { location.reload(); return; }
                                dire('« ' + p.label + ' » impossible — ' + ((res && res.error) || 'refusé'), 'error');
                            });
                    },
                });
            });
        }

        // PARTAGER — la premiere des « sorties complementaires » (arbitrage Fabien 2026-09-08 :
        // « les sorties manquantes vont dans les "..." »). L'entree n'apparait que si la card
        // porte ses coordonnees (`data-preview-url` → surface + pk, present sur les 10 gabarits
        // du parc, mesure) : une app non portee ne se voit rien proposer, plutot que d'ouvrir
        // une modale qui echouerait.
        // ⚠ UNE card a la fois : partager N elements exigerait N portees a la fois, ce qui n'est
        // pas la meme decision. On ne l'offre donc pas en selection multiple.
        // ⚠ DEUX CIBLES, et c'est ce sur quoi on a CLIQUÉ qui décide (question de Fabien :
        // « est-ce que le partage fonctionne pour les batch ? » — il ne fonctionnait pas) :
        //   • card MÈRE de lot  → on partage LE LOT (et le serveur descend à ses éléments) ;
        //   • card unitaire ou FILLE → on partage cet élément (le serveur remonte à son lot).
        // La mère ne porte pas `data-preview-url` (`_batch_card.html`, mesuré) : sa surface est
        // lue sur une card fille, son pk sur l'enveloppe `.batch-group`.
        if (cibles.length === 1 && global.WamaShare && !recue) {
            var estMere = card.classList.contains('is-batch');
            var dispo = estMere ? WamaShare.coordonneesDuLot(card) : WamaShare.coordonnees(card);
            var nom = (card.textContent || '').trim().slice(0, 70);
            if (dispo && estMere) {
                entrees.push({
                    icone: 'fas fa-share-nodes', libelle: 'Partager le lot…',
                    agir: function () { WamaShare.ouvrirPourLot(card, nom); },
                });
                // TRANSFÉRER LE LOT… (2026-10-01) : le lot et ses cards changent de propriétaire.
                if (WamaShare.transferLot) {
                    entrees.push({
                        icone: 'fas fa-right-left', libelle: 'Transférer le lot à…',
                        agir: function () { WamaShare.transferLot(card, nom); },
                    });
                }
                entrees.push(renameBatchEntry(card, dispo));
            } else if (dispo) {
                // L'entrée COMMUNE (celle de l'arbre aussi) : mêmes coordonnées, même modale.
                entrees.push(entreePartager(dispo, nom));
                // TRANSFÉRER À… (2026-10-01) : céder la card — le serveur refuse si elle n'est pas
                // à vous (même règle que « Partager… », qui n'est offert qu'au propriétaire côté
                // serveur). Une card à la fois, comme le partage.
                if (WamaShare.transfer) {
                    entrees.push({
                        icone: 'fas fa-right-left', libelle: 'Transférer à…',
                        agir: function () { WamaShare.transfer(card, nom); },
                    });
                }
            }
        }

        // ENVOYER VERS — la sortie de cette card devient l'entrée d'une autre app : le
        // chaînage progressif, sans passer par le studio (cadre Fabien 2026-09-08).
        //
        // ⚠ L'entrée est posée SANS savoir encore s'il y a des destinations : les connaître
        // exige un appel serveur, et un menu ne doit pas attendre le réseau pour s'ouvrir. Le
        // sous-menu se remplit au clic et DIT ce qu'il a trouvé — y compris « aucune app ne
        // prend ce format », qui est une réponse, pas un vide. La condition dure, elle, est
        // qu'il faut une SORTIE : une card sans résultat n'a rien à envoyer.
        if (cibles.length === 1 && !card.classList.contains('is-batch')
                && global.WamaSendTo && WamaSendTo.coordonnees(card)) {
            entrees.push({
                icone: 'fas fa-share-from-square', libelle: 'Envoyer vers…',
                sous: [{ chargement: true }],
                charger: function () { return WamaSendTo.entrees(card); },
            });
        }
        // ENVOYER LE LOT VERS (2026-10-14, demande de Fabien) — la même entrée sur la card MÈRE :
        // les sorties de TOUS ses éléments, un seul envoi, rangé en lot chez la destination.
        // Un lot REÇU aussi (2026-10-16) : en mode lecture, le destinataire peut « envoyer vers
        // une autre app » (`WAMA_COLLABORATION §3bis`) — le résolveur sert ce que le compte VOIT.
        if (cibles.length === 1 && estLot && global.WamaSendTo && WamaSendTo.entriesForBatch
                && global.WamaShare && WamaShare.coordonneesDuLot(card)) {
            entrees.push({
                icone: 'fas fa-share-from-square', libelle: 'Envoyer le lot vers…',
                sous: [{ chargement: true }],
                videLibelle: 'Aucune app ne prend ces formats',
                charger: function () { return WamaSendTo.entriesForBatch(card); },
            });
        }

        // ── LES DEUX « SORTIES COMPLÉMENTAIRES » : médiathèque + RAG (`entreesGarder`) ───────
        // Une card UNITAIRE qui porte ses coordonnées. Le bloc lui-même vit plus haut, partagé
        // avec l'arbre de fichiers (2026-09-18).
        if (cibles.length === 1 && !card.classList.contains('is-batch')
                && global.WamaShare && WamaShare.coordonnees(card)) {
            entrees.push.apply(entrees, entreesGarder(WamaShare.coordonnees(card)));
            entrees.push(lineageEntry(WamaShare.coordonnees(card)));
        }

        // CLASSER DANS… (2026-12-24, `WAMA_COLLABORATION §4.9`) — ranger sans déplacer : une card, une
        // sélection, ou le LOT. Vaut aussi pour une entrée REÇUE : classer n'accorde aucun droit.
        if (d.bindersUrl && global.WamaBinders) {
            var toFile = global.WamaBinders.coordsOf(estLot ? [card] : cibles);
            if (toFile.length) entrees.push(global.WamaBinders.entry(toFile));
        }
        // PROTECTION ▸ (`ROADMAP §16.4bis`) — la card, la sélection, ou le LOT ; une entrée reçue dit la sienne.
        if (d.cardProtectionUrl && global.WamaProtection) {
            var toProtect = global.WamaBinders.coordsOf(estLot ? [card] : cibles);
            if (toProtect.length) entrees.push(global.WamaProtection.entry(toProtect));
        }

        // PROGRAMMER — le lancement à une autre heure (calendrier, étape 3 — ROUTE §10.6 point 13 ;
        // arbitrage de Fabien, 2026-09-28 : ici et pas sur le ▶, qui garde UNE action). Offert si
        // la file porte `data-schedule-url` (un outil de lancement existe) : une card, la
        // sélection multiple, ou le LOT — dont on programme chacun des éléments.
        if (d.scheduleUrl && d.scheduleTool && global.WamaSchedule) {
            var toSchedule = estLot
                // Les filles du lot, sans les cards des lots rangés sous elles (`ownCards`).
                ? global.WamaQueueActions.ownCards(card.closest('.batch-group') || card)
                      .filter(function (c) { return c !== card; })
                : cibles.filter(function (c) { return c.dataset.id; });
            if (toSchedule.length) {
                entrees.push({
                    icone: 'fas fa-clock',
                    libelle: estLot ? 'Programmer le lot…'
                        : (toSchedule.length > 1 ? 'Programmer (' + toSchedule.length + ')…' : 'Programmer…'),
                    agir: function () {
                        WamaSchedule.open({
                            url: d.scheduleUrl, tool: d.scheduleTool, key: d.scheduleKey,
                            ids: toSchedule.map(function (c) { return c.dataset.id; }),
                            // Le NOM d'entrée de la card v3 (anatomie commune), pas tout son texte —
                            // lu dans le texte, rendu ENTIER depuis le 2026-11-13 (son `title` est
                            // une indication, « Aperçu », ou celui de `WamaFullText`).
                            subject: toSchedule.length > 1
                                ? toSchedule.length + ' éléments'
                                : ((toSchedule[0].querySelector('.wcv3-in-name') || {}).textContent
                                   || card.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 80),
                        });
                    },
                });
            }
        }

        // RÉSULTAT DE RÉFÉRENCE — le port `reference_result` (2026-09-23, WAMA_QUALITE Q6).
        // Offert SEULEMENT quand la file porte `data-result-reference-url`, que le serveur n'émet
        // que pour une surface ÉVALUABLE (`queue_dnd_attrs`). Sur la card MÈRE, la référence va
        // au LOT (le serveur la pose sur chacun de ses éléments, un seul fichier).
        if (d.resultReferenceUrl && cibles.length === 1) {
            entrees.push(referenceEntry(card, d));
        }
        // RÉSULTAT EXISTANT — le port `work_result` : un résultat produit ailleurs tient lieu de
        // traitement. Un ÉLÉMENT seulement (un résultat appartient à une entrée).
        if (d.resultImportUrl && cibles.length === 1 && !estLot && card.dataset.id) {
            entrees.push(importEntry(card, d));
        }

        // « Ajouter à un lot » — n'a de sens que s'il EXISTE un lot d'accueil autre que le sien.
        if (d.dndMoveUrl && !estLot) {
            var lots = $$('.batch-group[data-batch-id]', q).filter(function (g) {
                return !cibles.some(function (c) { return lotDe(c) === g; });
            });
            if (lots.length) {
                entrees.push({
                    icone: 'fas fa-folder-plus', libelle: 'Ajouter à un lot',
                    // Sous-entrées : un lot d'accueil par entrée. C'est ce qui évite le
                    // déplacement à la souris que Fabien voulait contourner.
                    sous: lots.map(function (g) {
                        // Le TITRE du lot (`data-batch-title`, identité posée par le serveur) —
                        // jusqu'au 2026-10-19, tout le texte de sa card mère, tronqué.
                        var titre = ((g.querySelector('.batch-group-header') || {}).dataset || {}).batchTitle || '';
                        return {
                            icone: 'fas fa-layer-group',
                            libelle: titre ? titre.slice(0, 40) + ' (#' + g.dataset.batchId + ')'
                                : 'Lot #' + g.dataset.batchId,
                            agir: function () {
                                cibles.reduce(function (p, c) {
                                    return p.then(function (motif) {
                                        if (motif) return motif;
                                        return poster(avecPk(d.dndMoveUrl, c.dataset.id),
                                                      { batch_id: g.dataset.batchId })
                                            .then(function (res) {
                                                return (res && (res.success === false || res.moved === false))
                                                    ? (res.reason || 'refusé') : null;
                                            });
                                    });
                                }, Promise.resolve(null)).then(function (motif) {
                                    if (motif) dire('Déplacement impossible — ' + motif, 'error');
                                    else location.reload();
                                });
                            },
                        };
                    }),
                });
            }
        }
        return entrees;
    }

    // ── Rendu du menu ────────────────────────────────────────────────────────────────────
    //
    // Une PILE de menus : [racine, sous-menu, sous-sous-menu…]. Un sous-menu s'ouvre À CÔTÉ de
    // son parent, qui RESTE ouvert (retour de Fabien, 2026-09-14 : le sous-menu s'ouvrait au
    // clic et REMPLAÇAIT son parent — « il apparaît après fermeture du menu contextuel »). Il
    // s'ouvre au SURVOL, après un court délai d'intention, et aussi au CLIC (tactile, clavier).
    var pile = [];
    var minuteur = null;
    //: L'élément focalisé AVANT l'ouverture du menu — Échap lui rend le focus (clavier, 2026-09-14).
    var retourFocus = null;
    //: Délai d'intention au survol (ms) : rejoindre un sous-menu en diagonale fait traverser
    //: une entrée voisine, qui ne doit pas basculer sur SON sous-menu au passage.
    var DELAI_SURVOL = 140;

    /** Referme les menus à partir de ce niveau (0 = tout) et éteint l'entrée qui les portait. */
    function fermerDepuis(niveau) {
        clearTimeout(minuteur);
        pile.splice(niveau).forEach(function (m) {
            if (m.parentNode) m.parentNode.removeChild(m);
        });
        var parent = pile[niveau - 1];
        if (parent) {
            $$('.wama-cm-ouvert', parent).forEach(function (b) { b.classList.remove('wama-cm-ouvert'); });
        }
    }

    function fermer() { fermerDepuis(0); }

    function dansUnMenu(noeud) {
        return pile.some(function (m) { return m.contains(noeud); });
    }

    function ligne(e, i) {
        if (e.separateur) return '<li class="wama-cm-sep" role="separator"></li>';
        if (e.chargement) {
            return '<li><span class="wama-cm-item wama-cm-attente">'
                + '<i class="fas fa-spinner fa-spin"></i><span>Recherche…</span></span></li>';
        }
        if (e.vide) {
            return '<li><span class="wama-cm-item wama-cm-attente">'
                + '<i class="fas fa-circle-info"></i><span>' + echapper(e.libelle)
                + '</span></span></li>';
        }
        return '<li><button type="button" class="wama-cm-item'
            + (e.danger ? ' wama-cm-danger' : '')
            + (e.sous ? ' wama-cm-parent' : '') + '"'
            + (e.desactive ? ' disabled' : '') + ' data-i="' + i + '">'
            + '<i class="' + echapper(e.icone) + '"></i>'
            + '<span>' + echapper(e.libelle) + '</span>'
            + (e.sous ? '<i class="fas fa-chevron-right wama-cm-fleche"></i>' : '')
            + '</button></li>';
    }

    /** Crée l'élément d'un menu de ce niveau, sur `document.body`, et l'inscrit dans la pile. */
    function creer(niveau) {
        var el = document.createElement('div');
        el.className = 'wama-card-menu' + (niveau ? ' wama-cm-sous' : '');
        el.setAttribute('role', 'menu');
        // Focalisable SANS entrer dans l'ordre de tabulation : c'est ce qui rend les flèches
        // utilisables dès l'ouverture, avant qu'aucune entrée n'ait le focus (2026-09-14).
        el.tabIndex = -1;
        document.body.appendChild(el);
        // Arriver dans un menu annule la bascule qu'a pu programmer l'entrée traversée en chemin.
        el.addEventListener('mouseenter', function () { clearTimeout(minuteur); });
        pile[niveau] = el;
        return el;
    }

    /**
     * Ouvre un menu aux coordonnées données. `entrees` peut contenir des `sous`.
     *
     * Le menu est posé sur `document.body` et non dans la card : une card peut vivre dans un
     * conteneur à `overflow` (la file en mosaïque, le `.collapse` d'un lot), qui rognerait le
     * menu. C'est le défaut classique des menus contextuels — on ne l'introduit pas.
     */
    function ouvrir(x, y, entrees, titre) {
        // L'élément qui avait le focus AVANT le menu : Échap le lui rend (on ne perd pas sa place).
        if (!pile.length) retourFocus = document.activeElement;
        fermer();
        if (!entrees.length) return;
        var el = creer(0);
        el._wamaAncre = { x: x, y: y };      // relu si une entrée différée change la taille
        remplir(el, entrees, titre, 0);
        placerRacine(el);
        el.focus({ preventScroll: true });
        return el;
    }

    /**
     * Placement du menu RACINE à son ancre : corrigé APRÈS insertion, quand la taille réelle
     * est connue — un menu dimensionné à l'aveugle sort de l'écran en bas de page. Rejoué quand
     * une entrée différée le remplit (sa hauteur change).
     */
    function placerRacine(el) {
        var a = el._wamaAncre || { x: 0, y: 0 };
        var r = el.getBoundingClientRect();
        el.style.left = Math.max(8, Math.min(a.x, window.innerWidth - r.width - 8)) + 'px';
        el.style.top = Math.max(8, Math.min(a.y, window.innerHeight - r.height - 8)) + 'px';
    }

    /**
     * ENTRÉE DIFFÉRÉE au niveau du menu lui-même (2026-09-18) : `{chargement: true, charger}`.
     *
     * Même contrat que le sous-menu différé, un cran plus haut : le menu s'ouvre TOUT DE SUITE
     * sur « Recherche… » à la place de l'entrée, et quand `charger()` rend ses entrées elles
     * REMPLACENT la ligne d'attente — aucune si la liste est vide (l'entrée disparaît, avec le
     * séparateur qui la précédait si plus rien ne le suit). Né pour l'arbre de fichiers : savoir
     * si un fichier est la SORTIE d'un élément exige un appel serveur, et un menu ne doit pas
     * attendre le réseau pour s'ouvrir.
     *
     * ⚠ Le FOCUS survit au remplissage : le re-rendu détruit les boutons, on rend le focus à
     * l'entrée qui l'avait (les objets d'entrée sont conservés, seul le DOM change).
     */
    function chargerDifferee(el, entrees, e, titre, niveau) {
        if (e._wamaLancee) return;            // un re-rendu ne relance pas un appel en vol
        e._wamaLancee = true;
        Promise.resolve().then(function () { return e.charger(); }).then(function (obtenues) {
            return obtenues || [];
        }, function () {
            return [];
        }).then(function (obtenues) {
            if (pile[niveau] !== el) return;          // le menu a été refermé entre-temps
            var i = entrees.indexOf(e);
            if (i === -1) return;
            var args = [i, 1].concat(obtenues);
            entrees.splice.apply(entrees, args);
            if (!obtenues.length) {
                // Un séparateur qui ne sépare plus rien (fin de liste, ou deux d'affilée) s'en va.
                var j = i - 1;
                if (j >= 0 && entrees[j] && entrees[j].separateur
                        && (i >= entrees.length || (entrees[i] && entrees[i].separateur))) {
                    entrees.splice(j, 1);
                }
            }
            var active = document.activeElement;
            var entreeActive = active && el.contains(active) ? active._wamaEntree : null;
            var menuAvaitLeFocus = active === el;
            remplir(el, entrees, titre, niveau);
            if (niveau === 0) placerRacine(el);
            else if (el._wamaDepuis) placerSous(el, el._wamaDepuis);
            if (entreeActive) {
                var b = $$('.wama-cm-item', el).filter(function (x) { return x._wamaEntree === entreeActive; })[0];
                if (b) b.focus({ preventScroll: true });
                else el.focus({ preventScroll: true });
            } else if (menuAvaitLeFocus || (active && !document.contains(active))) {
                el.focus({ preventScroll: true });
            }
        });
    }

    /**
     * Place un sous-menu contre le BORD de son menu parent — à droite, ou à gauche s'il n'y a pas
     * la place —, à hauteur de l'entrée qui le porte. Ancré sur le bord du MENU et non sur celui
     * de l'entrée : sinon il chevauche la marge intérieure du parent (5 px mesurés le 2026-09-14).
     */
    function placerSous(el, bouton) {
        var rb = bouton.getBoundingClientRect();
        var rp = (bouton.closest('.wama-card-menu') || bouton).getBoundingClientRect();
        var r = el.getBoundingClientRect();
        var x = rp.right + 2;
        if (x + r.width > window.innerWidth - 8) x = rp.left - r.width - 2;
        el.style.left = Math.max(8, x) + 'px';
        el.style.top = Math.max(8, Math.min(rb.top - 6, window.innerHeight - r.height - 8)) + 'px';
    }

    /** Les entrées ACTIONNABLES d'un menu (ni séparateur, ni « Recherche… », ni désactivée). */
    function entreesActives(menu) {
        return $$('button.wama-cm-item', menu).filter(function (b) { return !b.disabled; });
    }

    function premiereEntree(menu) {
        var b = entreesActives(menu)[0];
        (b || menu).focus({ preventScroll: true });
    }

    /**
     * Ouvre, au niveau donné, le sous-menu de l'entrée `e` portée par `bouton`.
     * `parClavier` : le focus ENTRE dans le sous-menu (→, Entrée) — à la souris il reste où il est.
     */
    function ouvrirSous(bouton, e, niveau, parClavier) {
        clearTimeout(minuteur);
        if (pile[niveau] && pile[niveau]._wamaDepuis === bouton) {       // déjà le sien
            if (parClavier) premiereEntree(pile[niveau]);
            return;
        }
        fermerDepuis(niveau);
        bouton.classList.add('wama-cm-ouvert');
        var el = creer(niveau);
        el._wamaDepuis = bouton;
        remplir(el, e.sous, null, niveau);
        placerSous(el, bouton);
        if (parClavier) premiereEntree(el);

        // SOUS-MENU DIFFÉRÉ : `charger()` rend une promesse d'entrées. Le sous-menu s'ouvre TOUT
        // DE SUITE sur « Recherche… » puis se remplit — un menu qui attend le réseau avant de
        // s'afficher se lit comme un geste perdu.
        if (typeof e.charger !== 'function') return;
        e.charger().then(function (entrees) {
            // Le sous-menu a pu être refermé (ou remplacé) entre-temps : on ne réécrit que CELUI
            // qu'on a ouvert.
            if (pile[niveau] !== el) return;
            var avaitLeFocus = el.contains(document.activeElement);
            // ⚠ Le message de vide était FIGÉ à « Aucune app ne prend ce format » — le
            // vocabulaire d'UN appelant (« Envoyer vers… ») dans la brique commune. Dès le 2ᵉ
            // sous-menu (médiathèque, 2026-09-11) il devenait faux. L'appelant le dit désormais ;
            // le repli garde l'existant intact.
            var liste = entrees && entrees.length ? entrees
                : [{ vide: true, libelle: e.videLibelle || "Aucune app ne prend ce format" }];
            remplir(el, liste, null, niveau);
            placerSous(el, bouton);          // la taille a changé : on replace
            // Le focus était sur « Recherche… » (ouverture au clavier) : il passe à la 1ʳᵉ entrée
            // réelle, sinon le rendu l'aurait détruit avec l'ancien contenu.
            if (avaitLeFocus) premiereEntree(el);
        }).catch(function () {
            if (pile[niveau] !== el) return;
            remplir(el, [{ vide: true, libelle: 'Indisponible' }], null, niveau);
            placerSous(el, bouton);
        });
    }

    /**
     * (Re)rend le CONTENU d'un menu déjà posé, et recâble ses entrées.
     *
     * Extrait d'`ouvrir` pour que le remplissage DIFFÉRÉ d'un sous-menu passe par le même code :
     * deux rendus auraient divergé au premier ajout de type d'entrée.
     */
    function remplir(el, entrees, titre, niveau) {
        el.innerHTML = (titre ? '<div class="wama-cm-titre">' + echapper(titre) + '</div>' : '')
            + '<ul>' + entrees.map(ligne).join('') + '</ul>';

        // Entrées DIFFÉRÉES de ce niveau : lancées au rendu, elles se remplacent elles-mêmes.
        entrees.forEach(function (e) {
            if (e && e.chargement && typeof e.charger === 'function') {
                chargerDifferee(el, entrees, e, titre, niveau);
            }
        });

        $$('.wama-cm-item', el).forEach(function (b) {
            var e = entrees[parseInt(b.dataset.i, 10)];
            if (!e) return;
            b._wamaEntree = e;          // lu par la navigation au clavier (→ ouvre son sous-menu)
            b.tabIndex = -1;            // on se déplace aux FLÈCHES, pas à la tabulation
            // SURVOL : après le délai d'intention, ouvre le sous-menu de cette entrée — ou
            // referme celui qu'une entrée voisine avait ouvert.
            b.addEventListener('mouseenter', function () {
                // Pointeur et clavier partagent UNE position : survoler une entrée y met le focus,
                // et les flèches repartent de là.
                if (!b.disabled) b.focus({ preventScroll: true });
                clearTimeout(minuteur);
                minuteur = setTimeout(function () {
                    if (e.sous && !b.disabled) ouvrirSous(b, e, niveau + 1);
                    else fermerDepuis(niveau + 1);
                }, DELAI_SURVOL);
            });
            if (e.sous) {
                // CLIC : même effet, immédiat — le tactile n'a pas de survol. `detail` 0 = clic
                // produit par Entrée/Espace : le focus ENTRE alors dans le sous-menu.
                b.addEventListener('click', function (ev) {
                    ev.stopPropagation();
                    ouvrirSous(b, e, niveau + 1, ev.detail === 0);
                });
                return;
            }
            b.addEventListener('click', function (ev) {
                ev.stopPropagation();
                // Choisir rend le focus à ce qui l'avait AVANT le menu, comme Échap (2026-12-09) :
                // l'entrée disparaît avec le menu, et la brique qui l'a ouvert garderait sans cela
                // pour « main » un élément détaché — ses touches (Ctrl+Z…) ne lui arriveraient plus.
                // Avant l'action : une modale qu'elle ouvre prend ensuite le focus, comme il se doit.
                fermerEtRendreLeFocus();
                try { e.agir(); } catch (err) { console.error('[WamaCardMenu]', err); }
            });
        });
    }

    // ── Assemblage des deux surfaces ─────────────────────────────────────────────────────

    /** Toutes les entrées pour ces cibles : rangée (①) puis transverses (②). */
    function entreesCompletes(card, cibles) {
        var rangee = cibles.length > 1 ? [] : actionsDeLaRangee(card);
        var transverses = actionsTransverses(card, cibles);
        if (rangee.length && transverses.length) {
            return rangee.concat([{ separateur: true }], transverses);
        }
        return rangee.concat(transverses);
    }

    /** Le DÉBORDEMENT : ce qui ne tient pas dans les `NOMINAL` premières places de la rangée. */
    function entreesDeDebordement(card) {
        var rangee = actionsDeLaRangee(card);
        var transverses = actionsTransverses(card, [card]);
        var surplus = rangee.slice(NOMINAL);          // 7ᵉ bouton et suivants, s'il en existe
        if (surplus.length && transverses.length) {
            return surplus.concat([{ separateur: true }], transverses);
        }
        return surplus.concat(transverses);
    }

    /**
     * Pose le bouton « … » sur une card, si elle a de quoi le remplir.
     *
     * Les boutons de rangée au-delà du nominal sont MASQUÉS (classe, pas `style`) : la rangée
     * garde exactement ses six premières places, et le reste est accessible par le « … ».
     */
    function poserDebordement(card) {
        var rangee = card.querySelector('.btn-group-actions');
        if (!rangee || rangee.querySelector('.wama-cm-plus')) return;
        var boutons = $$(':scope > button, :scope > a, :scope > .dropdown, :scope > .btn-group, :scope > form', rangee);
        boutons.slice(NOMINAL).forEach(function (b) { b.classList.add(CLASSE_MASQUE); });
        if (!entreesDeDebordement(card).length) return;

        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn btn-sm btn-outline-secondary wama-cm-plus py-0 px-2';
        b.title = "Plus d'actions";
        b.setAttribute('aria-label', "Plus d'actions");
        b.innerHTML = '<i class="fas fa-ellipsis"></i>';
        b.addEventListener('click', function (ev) {
            ev.preventDefault(); ev.stopPropagation();
            var r = b.getBoundingClientRect();
            ouvrir(r.left, r.bottom + 4, entreesDeDebordement(card));
        });
        rangee.appendChild(b);
    }

    /** Pose le « … » sur les cards de `root` qui répondent à `selector`, puis sur celles qui
     *  y sont INSÉRÉES ou REMPLACÉES ensuite. */
    function watchCards(root, selector) {
        $$(selector, root).forEach(poserDebordement);

        // Cards INSÉRÉES ou REMPLACÉES après le montage (2026-09-15). Une card redemandée au
        // serveur — `refreshCard` des apps, lot réduit à une card par `queue-actions.js` — arrivait
        // SANS son « … » : le clic droit, délégué sur la file, la voyait déjà ; le débordement,
        // posé card par card au montage, non. `poserDebordement` est idempotent (garde sur
        // `.wama-cm-plus`), et le bouton qu'il ajoute n'est pas une card : pas de boucle.
        if (global.MutationObserver) {
            new MutationObserver(function (mutations) {
                mutations.forEach(function (m) {
                    Array.prototype.forEach.call(m.addedNodes, function (n) {
                        if (n.nodeType !== 1) return;
                        var cards = (n.matches && n.matches(selector)) ? [n] : [];
                        cards.concat($$(selector, n)).forEach(poserDebordement);
                    });
                });
            }).observe(root, { childList: true, subtree: true });
        }
    }

    // ── Les cards de REGISTRE (2026-12-08, `CARD_DESIGN §4bis`, décision de Fabien) ───────────
    //
    // Une page de registre déclare DÉJÀ la surface de ses éléments, pour le volet droit
    // (`data-wama-inspecte="<sélecteur>"`, `wama-inspector.js::autoInitRegistres`) : c'est cette
    // même déclaration qui monte le menu — aucun attribut de plus. Une tuile qui range ses gestes
    // dans `.btn-group-actions` (le contrat de la card de file) reçoit le « … » au-delà du nominal
    // et le clic droit ; une tuile sans rangée ne reçoit rien et garde le menu du navigateur. Les
    // actions TRANSVERSES sont celles d'une FILE (`file(card)` est nul hors d'elle) : une tuile
    // n'a que les siennes.
    function registryEntries(tile) {
        return actionsDeLaRangee(tile);
    }

    function mountRegistry(container) {
        var selector = container.dataset.wamaInspecte;
        // Une file qui se déclarerait aussi inspectée garde son montage de file.
        if (!selector || container.dataset.wamaCardMenu === '1'
                || (container.closest && container.closest('[data-wama-dnd]'))) return;
        container.dataset.wamaCardMenu = '1';
        watchCards(container, selector);
        container.addEventListener('contextmenu', function (ev) {
            // Le clic droit dans un champ de saisie reste celui du navigateur (copier, coller).
            if (ev.target.closest('input, textarea, select, [contenteditable="true"]')) return;
            var tile = ev.target.closest(selector);
            if (!tile || !container.contains(tile)) return;
            var entries = registryEntries(tile);
            if (!entries.length) return;
            ev.preventDefault();
            ouvrir(ev.clientX, ev.clientY, entries, null);
        });
    }

    function monter(q) {
        if (q.dataset.wamaCardMenu === '1') return;
        q.dataset.wamaCardMenu = '1';

        watchCards(q, SEL_ANY_CARD);

        // CLIC DROIT — sur la card visée. Si elle fait partie d'une sélection multiple, le menu
        // agit sur TOUTE la sélection : c'est ce qui rend le geste utile à plusieurs cards.
        q.addEventListener('contextmenu', function (ev) {
            var card = ev.target.closest(SEL_ANY_CARD);
            if (!card || !q.contains(card)) return;
            ev.preventDefault();
            // La MÈRE agit sur son lot, jamais sur une sélection d'éléments : elle n'en fait pas
            // partie (la sélection ne porte que des `data-id`).
            var sel = card.classList.contains('is-batch') ? [] : selection(q);
            var cibles = (sel.length > 1 && sel.indexOf(card) !== -1) ? sel : [card];
            var titre = cibles.length > 1 ? cibles.length + ' éléments sélectionnés' : null;
            ouvrir(ev.clientX, ev.clientY, entreesCompletes(card, cibles), titre);
        });
    }

    function autoInit() {
        $$('[data-wama-dnd]').forEach(monter);
        $$('[data-wama-inspecte]').forEach(mountRegistry);
    }

    // FERMETURE — sur un geste de l'UTILISATEUR hors des menus, jamais sur un simple défilement.
    //
    // ⚠ La brique écoutait `scroll` (en capture). Mesuré le 2026-09-14 par la pile d'appels du
    // retrait : un clic droit dans l'arbre de fichiers donne le FOCUS à l'ancre, son conteneur
    // défile de lui-même pour la montrer, et ce défilement PROGRAMMATIQUE refermait le menu 7 ms
    // après son ouverture. Un `scroll` ne dit pas QUI a défilé ; `wheel` et `touchmove`, si.
    // `mousedown` (et non `click`) : un menu se ferme quand on appuie ailleurs, comme partout.
    document.addEventListener('mousedown', function (ev) {
        if (pile.length && !dansUnMenu(ev.target)) fermer();
    }, true);
    ['wheel', 'touchmove'].forEach(function (type) {
        window.addEventListener(type, function (ev) {
            if (pile.length && !dansUnMenu(ev.target)) fermer();
        }, { capture: true, passive: true });
    });
    // CLAVIER (2026-09-14, demande de Fabien) : ↑ ↓ Début Fin parcourent le menu où est le focus,
    // → (ou Entrée) ouvre le sous-menu et y entre, ← remonte au parent, Échap remonte d'un niveau
    // puis ferme en rendant le focus à qui l'avait, Tab ferme, PageUp/PageDown ferment (la page
    // défile : le menu ne resterait pas affiché loin de sa card).
    //
    // ⚠ EN CAPTURE sur `window`, et la propagation des touches TRAITÉES est arrêtée (audit du
    // 14/09). L'inspecteur (`wama-inspector.js`) et la file empilée (`wama-queue.js`) écoutent
    // aussi ↑ ↓ Entrée Espace Échap sur le document : en écoutant après eux, chaque ↓ changeait
    // la card sélectionnée derrière le menu, et Entrée était ANNULÉE par l'inspecteur au lieu de
    // déclencher l'entrée. Rien n'est intercepté quand le focus n'est pas dans un menu.
    function menuCourant() {
        for (var i = pile.length - 1; i >= 0; i--) {
            if (pile[i].contains(document.activeElement)) return i;
        }
        return pile.length - 1;
    }

    function fermerEtRendreLeFocus() {
        var retour = retourFocus;
        fermer();
        retourFocus = null;
        if (retour && retour.focus && document.contains(retour)) retour.focus({ preventScroll: true });
    }

    /** Le menu a-t-il le clavier ? Seulement quand le focus est DANS un menu : ailleurs, le
     *  clavier reste à la page. */
    function menuAuClavier() { return !!pile.length && dansUnMenu(document.activeElement); }

    /** Les touches du menu, DÉCLARÉES au registre (brique `card_menu`, `common/surfaces.py`,
     *  2026-12-08) : touche → action, lue par le clavier commun (`WamaKeys.action`) — un compte
     *  peut donc les régler, et l'aide de la page les dit. */
    var CARD_MENU_KEYS = {
        'ArrowUp': 'previous_entry', 'ArrowDown': 'next_entry', 'Home': 'first_entry',
        'End': 'last_entry', 'ArrowRight': 'open_submenu', 'Enter': 'choose', 'Space': 'choose',
        'ArrowLeft': 'back', 'Escape': 'close', 'Tab': 'leave', 'PageUp': 'scroll_away',
        'PageDown': 'scroll_away',
    };

    function clavier(ev) {
        if (!menuAuClavier()) return false;
        var act = global.WamaKeys.action(ev, 'card_menu', CARD_MENU_KEYS);
        var niveau = menuCourant();
        var menu = pile[niveau];
        var items = entreesActives(menu);
        var active = document.activeElement;
        var i = items.indexOf(active);
        var cible = null;
        switch (act) {
        case 'next_entry':     cible = items[(i + 1) % items.length]; break;
        case 'previous_entry': cible = items[(i <= 0 ? items.length : i) - 1]; break;
        case 'first_entry':    cible = items[0]; break;
        case 'last_entry':     cible = items[items.length - 1]; break;
        case 'open_submenu':
            if (active && active._wamaEntree && active._wamaEntree.sous && menu.contains(active)) {
                ouvrirSous(active, active._wamaEntree, niveau + 1, true);
            }
            break;
        case 'choose':
            // Une entrée (un bouton) qui a le focus garde Entrée et Espace : le clic natif, `detail`
            // 0, fait entrer le focus dans un sous-menu comme → (règle des contrôles du clavier
            // commun ; l'inspecteur, qui les annulait sur le document, n'en reçoit plus sous un
            // menu ouvert). Reste ici pour un focus hors d'une entrée.
            if (active && active.classList.contains('wama-cm-item') && !active.disabled) active.click();
            break;
        case 'back':
        case 'close':
            // ← referme un sous-menu ; Échap aussi, et au premier niveau le menu lui-même.
            if (niveau > 0) {
                var parent = pile[niveau]._wamaDepuis;
                fermerDepuis(niveau);
                if (parent) parent.focus({ preventScroll: true });
            } else if (act === 'close') {
                fermerEtRendreLeFocus();
            }
            break;
        case 'leave':
            fermerEtRendreLeFocus();
            return false;               // on laisse la tabulation suivre son cours
        case 'scroll_away':
            fermer();
            return false;               // la page défile ; le menu ne reste pas loin de sa card
        default:
            return false;
        }
        if (cible) cible.focus({ preventScroll: true });
        return true;
    }

    // Une COUCHE du clavier commun (`WamaKeys`, 2026-10-29) : ouvert et le focus dedans, le menu
    // SEUL reçoit les frappes — l'inspecteur et la file ne rejouent pas la même touche (audit du
    // 14/09 : en bulle sur le document, chaque ↓ changeait la card choisie derrière le menu ; d'où
    // l'ancienne écoute en capture sur `window`).
    if (global.WamaKeys) global.WamaKeys.register({ owner: 'card_menu', scope: 'layer', open: menuAuClavier,
                                                    handle: clavier });
    window.addEventListener('resize', fermer);

    /**
     * « N élément(s) reçu(s) retiré(s) de votre file · Réafficher » — sous la barre de la file
     * (2026-10-02, `WAMA_COLLABORATION §3bis.2`). C'est le chemin du RETOUR de « Retirer de ma
     * file » : sans lui, retirer serait définitif en pratique.
     * Posé par le JS et non par une balise de gabarit À DESSEIN : un gabarit est relu à chaud en
     * production, une balise neuve y rendrait toutes les files en 500 jusqu'à la relance ; ici, une
     * route absente répond 404 et rien ne s'affiche. L'app est celle que la page dit (`WAMA_CURRENT_APP` : une app publiée a
     * une autre adresse), à défaut le 1ᵉʳ segment de l'adresse — c'est le libellé d'app des modèles de file (`/converter/`, `/enhancer/` pour ses deux files).
     */
    function annoncerRetirees() {
        // Rien à faire hors d'une vraie page de file (et hors navigateur : le V8 des tests n'a ni
        // `location` ni `fetch`).
        var barre = document.querySelector && document.querySelector('.wama-queue-toolbar');
        if (!barre || !global.location || !global.fetch) return;
        var app = global.WAMA_CURRENT_APP || global.location.pathname.split('/')[1] || '';
        if (!app || document.querySelector('[data-reception-hidden]')) return;
        fetch('/common/api/reception/hidden/?app=' + encodeURIComponent(app),
              { headers: { 'Accept': 'application/json' } })
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (res) {
                if (!res || !res.count) return;
                var ligne = document.createElement('div');
                ligne.className = 'small mb-2';
                ligne.style.color = '#c4b5fd';
                ligne.setAttribute('data-reception-hidden', res.count);
                ligne.innerHTML = '<i class="fas fa-eye-slash me-1"></i>' + res.count
                    + (res.count > 1 ? ' éléments reçus retirés' : ' élément reçu retiré')
                    + ' de votre file · <button type="button" class="btn btn-link btn-sm p-0 '
                    + 'align-baseline" data-reception-show-all>Réafficher</button>';
                ligne.querySelector('[data-reception-show-all]').addEventListener('click', function () {
                    poster('/common/api/reception/show-all/', { app: app }).then(function (r2) {
                        if (r2 && r2.shown !== undefined) location.reload();
                        else dire('Impossible de les réafficher', 'error');
                    });
                });
                barre.insertAdjacentElement('afterend', ligne);
            })
            .catch(function () { /* route absente : rien à annoncer */ });
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', annoncerRetirees);
    } else {
        annoncerRetirees();
    }

    // ══ CARD REÇUE : LES BOUTONS DU PROPRIÉTAIRE, MONTRÉS EN LECTURE SEULE (2026-10-03) ═════════
    // Décision de Fabien : *« plutôt que de masquer les boutons, les afficher en lecture seule dans
    // un style qui montre explicitement qu'ils ne sont pas utilisables, avec l'encart qui précise
    // lecture seule, dupliquer ou s'approprier la card »*. ▶ (`.wama-cycle-btn`, commun aux 11
    // cards) et 🗑 (`.delete-btn`, idem) — plus ▶ 🗑 ⚙ du LOT — sont estompés par la CSS commune ;
    // un clic est arrêté en CAPTURE (avant `wama-cycle-button.js` et `queue-actions.js`, qui
    // écoutent à la remontée) et ouvre l'encart. ⚙ d'une CARD reste actif : la modale s'ouvre en
    // CONSULTATION (option 2). Le serveur refuse de toute façon ces gestes (`owned_or_404`) : ceci
    // dit POURQUOI au lieu de laisser un refus sec.
    var OWNER_ONLY = '.wama-cycle-btn, .delete-btn, .batch-start-btn, .batch-proc-run, .batch-delete-btn, .batch-settings-btn';
    // En COLLABORATION (E1-E5, 2026-10-03) le destinataire règle et relance : seule la SUPPRESSION
    // reste au propriétaire (E2) — elle seule ouvre encore l'encart.
    var OWNER_ONLY_COLLAB = '.delete-btn, .batch-delete-btn';
    // En « Modification », le ▶ d'une étape que le LOT joue (cadre de la card source, 2026-12-29) relancerait
    // les variations de l'originale : sa version n'en a pas.
    function ownerOnly(collab, ownVersion) {
        return collab ? OWNER_ONLY_COLLAB : ownVersion ? OWNER_ONLY_COLLAB + ', .batch-proc-run' : OWNER_ONLY;
    }
    var notice = null;

    // `el` : la card visée. Dans un lot reçu, une card peut se modifier quand ses sœurs se lisent seulement
    // (2026-12-27, `reception.received_mode`) : le lot nomme celles-là.
    function enCollaboration(enveloppe, el) {
        if (!enveloppe) return false;
        if (enveloppe.getAttribute('data-share-mode') === 'collaborate') return true;
        var card = el && el.closest('.wama-card[data-id]');
        return !!card && (enveloppe.getAttribute('data-worked-cards') || '').split(' ')
            .indexOf(card.getAttribute('data-id')) >= 0;
    }

    // Reçue en « Modification » (2026-12-28, `services/forks.py`) : la changer fait naître SA version. Vrai d'une
    // CARD — la mère d'un lot n'en a pas, ses gestes agiraient sur les originales.
    function makesOwnVersion(el) {
        var enveloppe = el && el.closest && el.closest('[data-received-from]');
        var card = el && el.closest && el.closest('.wama-card');
        if (!enveloppe || !card || card.classList.contains('is-batch')) return false;
        return enveloppe.getAttribute('data-share-mode') === 'fork'
            || (enveloppe.getAttribute('data-fork-cards') || '').split(' ').indexOf(card.getAttribute('data-id')) >= 0;
    }

    /** « Créer ma version », demandée d'avance : la réponse porte l'en-tête que la file lit
     *  (`queue-actions.js::showOwnVersion`), comme pour un premier changement. */
    function createOwnVersion(card) {
        var c = coordonneesRecues(card, false);
        if (!c) return;
        poster('/common/api/own-version/', { surface: c.surface, pk: c.pk }).then(function (res) {
            if (!res || !res.own) dire('Version impossible — ' + ((res && res.error) || 'refusée'), 'error');
        });
    }

    function fermerEncart() {
        if (notice) { notice.remove(); notice = null; }
    }

    function readOnlyNotice(btn, enveloppe) {
        fermerEncart();
        var owner = enveloppe.getAttribute('data-received-from') || 'son propriétaire';
        var card = btn.closest('.wama-card') || enveloppe.querySelector('.wama-card');
        var estMere = !!(card && card.classList.contains('is-batch'));
        notice = document.createElement('div');
        notice.className = 'wama-readonly-notice';
        notice.setAttribute('role', 'dialog');
        var titre = enCollaboration(enveloppe, btn)
            ? '<b>Suppression réservée</b> — vous collaborez sur cette ' + (estMere ? 'série' : 'card')
              + ' de ' + echapperTexte(owner) + ' : la supprimer reste à son propriétaire.'
            : makesOwnVersion(btn)
            ? '<b>Modification</b> — card de ' + echapperTexte(owner) + ' : la supprimer reste à son propriétaire. '
              + 'Vos changements vont à votre propre version.'
            : enveloppe.getAttribute('data-share-mode') === 'fork'
            ? '<b>Modification</b> — lot de ' + echapperTexte(owner) + ' : chaque card se change à part, par ses '
              + 'propres boutons ; ceux du lot agiraient sur les siennes.'
            : '<b>Lecture seule</b> — ' + (estMere ? 'lot' : 'card') + ' de ' + echapperTexte(owner) + '.';
        notice.innerHTML = '<div class="mb-1"><i class="fas fa-lock me-1"></i>' + titre + '</div>'
            + '<div class="mb-1">Pour en avoir une à vous : <button type="button" class="btn btn-link" '
            + 'data-ro-dup>⧉ la dupliquer</button> (la copie est à vous), ou '
            + '<button type="button" class="btn btn-link" data-ro-own>demander à en devenir '
            + 'propriétaire</button>.</div>';
        document.body.appendChild(notice);
        var r = btn.getBoundingClientRect();
        var w = notice.offsetWidth, h = notice.offsetHeight;
        notice.style.left = Math.max(8, Math.min(window.innerWidth - w - 8, r.right - w)) + 'px';
        notice.style.top = (r.bottom + h + 12 < window.innerHeight ? r.bottom + 6 : r.top - h - 6) + 'px';
        notice.querySelector('[data-ro-dup]').addEventListener('click', function () {
            fermerEncart();
            var dup = estMere ? enveloppe.querySelector('.batch-duplicate-btn')
                              : card && card.querySelector('.duplicate-btn');
            if (dup) dup.click();
        });
        notice.querySelector('[data-ro-own]').addEventListener('click', function () {
            fermerEncart();
            var c = card && coordonneesRecues(card, estMere);
            if (c) demanderAcces(c, 'own');
        });
    }

    function echapperTexte(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (ch) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch];
        });
    }

    // ⚙ en CONSULTATION : la prochaine modale qui s'ouvre (quelle que soit l'app — l'ouvreur reçoit
    // le pk, pas l'enveloppe) est marquée `data-wama-readonly` : la CSS commune masque ses boutons
    // d'enregistrement, ses champs sont désactivés, un bandeau dit à qui sont ces réglages. Le
    // marquage est défait à la fermeture : un même élément de modale sert aussi aux cards à soi.
    // `ownVersion` : reçue en « Modification », la modale enregistre — le bandeau dit où ça va.
    function armerConsultation(owner, ownVersion) {
        var expire = setTimeout(desarmer, 6000);
        function desarmer() {
            clearTimeout(expire);
            document.removeEventListener('show.bs.modal', surOuverture, true);
        }
        function verrouiller(modal) {
            modal.querySelectorAll('input, select, textarea, button').forEach(function (el) {
                if (el.closest('.modal-header') || el.matches('[data-bs-dismiss]')) return;
                if (!el.disabled) { el.disabled = true; el.setAttribute('data-wama-ro', ''); }
            });
        }
        function surOuverture(ev) {
            var modal = ev.target;
            desarmer();
            var body = modal.querySelector('.modal-body');
            if (ownVersion) {
                if (body && !body.querySelector('[data-wama-own-banner]')) {
                    body.insertAdjacentHTML('afterbegin', '<div class="wama-own-version-banner small py-2 px-3 mb-3" '
                        + 'data-wama-own-banner><i class="fas fa-pen me-1"></i>Card de <b>' + echapperTexte(owner)
                        + '</b> : un changement enregistré ici va à votre propre version, que cette personne et celles qui '
                        + 'modifient aussi la card peuvent regarder ; la sienne ne bouge pas.</div>');
                }
                modal.addEventListener('hidden.bs.modal', function () {
                    modal.querySelectorAll('[data-wama-own-banner]').forEach(function (b) { b.remove(); });
                }, { once: true });
                return;
            }
            modal.setAttribute('data-wama-readonly', '');
            if (body && !body.querySelector('[data-wama-ro-banner]')) {
                body.insertAdjacentHTML('afterbegin', '<div class="alert small py-2 mb-3" '
                    + 'data-wama-ro-banner style="background:rgba(139,92,246,.15);color:#ede9fe;'
                    + 'border:1px solid rgba(167,139,250,.45);"><i class="fas fa-lock me-1"></i>'
                    + 'Réglages de <b>' + echapperTexte(owner) + '</b>, en lecture seule. Pour les '
                    + 'changer, dupliquez la card (⧉) : la copie est à vous.</div>');
            }
            // Les champs peuvent être rendus APRÈS l'ouverture (valeurs lues au serveur) : on
            // verrouille à l'ouverture, puis ce qui arrive pendant que la modale est ouverte.
            var obs = new MutationObserver(function () { verrouiller(modal); });
            modal.addEventListener('shown.bs.modal', function () { verrouiller(modal); }, { once: true });
            obs.observe(modal, { childList: true, subtree: true });
            modal.addEventListener('hidden.bs.modal', function () {
                obs.disconnect();
                modal.removeAttribute('data-wama-readonly');
                modal.querySelectorAll('[data-wama-ro-banner]').forEach(function (b) { b.remove(); });
                modal.querySelectorAll('[data-wama-ro]').forEach(function (el) {
                    el.disabled = false; el.removeAttribute('data-wama-ro');
                });
            }, { once: true });
        }
        document.addEventListener('show.bs.modal', surOuverture, true);
    }

    // VERROU DOUX (E4, décision de Fabien 2026-10-03) : quand les réglages d'une card EN
    // COLLABORATION s'ouvrent (chez le collaborateur comme chez le propriétaire), la modale prend
    // le verrou ; si quelqu'un d'autre le tient, un bandeau le dit — rien n'est refusé, le dernier
    // enregistrement gagne (tracé au journal). Renouvelé tant que la modale est ouverte, rendu à
    // la fermeture ; il expire seul si la page disparaît.
    /**
     * TENIR le verrou doux d'un élément (`services/edit_lock`) tant qu'on l'édite : pris tout de
     * suite, renouvelé chaque minute (il expire seul à 120 s), `onState(res)` reçoit à chaque fois
     * `{held_by_other, name}`. Rend la fonction qui le RELÂCHE. Une seule écriture du geste pour
     * la fenêtre des réglages et les pages d'édition longues (correction du Transcriber,
     * 2026-10-07 — `WAMA_COLLABORATION §2.4`).
     */
    function holdEditLock(coords, onState) {
        var champs = { surface: coords.surface, pk: coords.pk, nature: coords.nature || 'element' };
        function prendre() {
            return poster('/common/api/edit-lock/', Object.assign({ action: 'acquire' }, champs))
                .then(function (res) { if (onState && res) onState(res); });
        }
        prendre();
        var battement = setInterval(prendre, 60000);
        return function release() {
            clearInterval(battement);
            poster('/common/api/edit-lock/', Object.assign({ action: 'release' }, champs));
        };
    }

    function armerVerrou(card) {
        var c = global.WamaShare && WamaShare.coordonnees(card);
        if (!c) return;
        var expire = setTimeout(desarmer, 6000);
        function desarmer() {
            clearTimeout(expire);
            document.removeEventListener('show.bs.modal', surOuverture, true);
        }
        function surOuverture(ev) {
            var modal = ev.target;
            desarmer();
            var release = holdEditLock(c, function (res) {
                var body = modal.querySelector('.modal-body');
                var deja = modal.querySelector('[data-wama-lock-banner]');
                if (res.held_by_other && body && !deja) {
                    body.insertAdjacentHTML('afterbegin', '<div class="alert alert-warning small '
                        + 'py-2 mb-3" data-wama-lock-banner><i class="fas fa-user-pen me-1"></i>'
                        + '<b>' + echapperTexte(res.name) + '</b> modifie ces réglages en ce '
                        + 'moment. Le dernier enregistrement l’emporte.</div>');
                } else if (!res.held_by_other && deja) {
                    deja.remove();
                }
            });
            modal.addEventListener('hidden.bs.modal', function () {
                release();
                modal.querySelectorAll('[data-wama-lock-banner]').forEach(function (b) { b.remove(); });
            }, { once: true });
        }
        document.addEventListener('show.bs.modal', surOuverture, true);
    }

    window.addEventListener('click', function (ev) {
        if (!ev.target || !ev.target.closest) return;
        if (notice && !notice.contains(ev.target)) fermerEncart();
        var reglages = ev.target.closest('.settings-btn[data-id]');
        var enCommun = ev.target.closest('[data-collaborators]')
            || enCollaboration(ev.target.closest('[data-received-from]'), ev.target);
        if (reglages && enCommun) armerVerrou(reglages.closest('.wama-card') || reglages);
        var enveloppe = ev.target.closest('[data-received-from]');
        if (!enveloppe) return;
        var collab = enCollaboration(enveloppe, ev.target), ownVersion = makesOwnVersion(ev.target);
        var btn = ev.target.closest(ownerOnly(collab, ownVersion));
        if (btn) {
            ev.preventDefault();
            ev.stopImmediatePropagation();
            readOnlyNotice(btn, enveloppe);
            return;
        }
        if (!collab && ev.target.closest('.settings-btn[data-id]')) {
            armerConsultation(enveloppe.getAttribute('data-received-from') || '', ownVersion);
        }
    }, true);
    // Échap referme l'encart « lecture seule » — et rien d'autre. Une COUCHE NON BLOQUANTE du clavier
    // commun (`modal: false`, 2026-12-12) : affiché, l'encart passe avant l'inspecteur (Échap ne
    // désélectionne pas la card en même temps) et laisse à la page les touches qu'il ne prend pas —
    // la portée que le registre déclare (`layer`), qu'il disait sans que l'inscription la suive.
    // La touche est celle de « refermer » du menu (`CARD_MENU_KEYS`) : un réglage la suit ici aussi.
    if (global.WamaKeys) global.WamaKeys.register({ owner: 'card_menu', scope: 'layer', modal: false,
                                                    open: function () { return !!notice; },
                                                    handle: function (ev) {
        if (!notice || global.WamaKeys.action(ev, 'card_menu', CARD_MENU_KEYS) !== 'close') return false;
        fermerEncart();
        return true;
    } });

    // Le bouton de NIVEAU d'un document du RAG (`[data-wama-rag-level]`, rangée de « Mon RAG »,
    // 2026-12-08) : ses niveaux en menu, sous le bouton — le sous-menu du clic droit, à plat.
    document.addEventListener('click', function (ev) {
        var b = ev.target && ev.target.closest ? ev.target.closest('[data-wama-rag-level]') : null;
        if (!b || dansUnMenu(b)) return;
        ev.preventDefault();
        var sourceId = b.getAttribute('data-wama-rag-level');
        var r = b.getBoundingClientRect();
        ouvrir(r.left, r.bottom + 4, [{
            chargement: true,
            charger: function () {
                return niveauxRag('source_id=' + encodeURIComponent(sourceId),
                                  function (niveau) { changerNiveauRag(sourceId, niveau); });
            },
        }], 'Niveau du document');
    });

    global.WamaCardMenu = {
        autoInit: autoInit, ouvrir: ouvrir, fermer: fermer,
        entreesCompletes: entreesCompletes, entreesDeDebordement: entreesDeDebordement,
        // Les cards de REGISTRE (2026-12-08) : leurs seules actions de rangée, et le montage.
        registryEntries: registryEntries, mountRegistry: mountRegistry,
        refreshSource: refreshSourceCard, ownerOnly: ownerOnly,
        // Les gestes d'ÉLÉMENT pour d'autres surfaces que la card (l'arbre de fichiers) :
        // par coordonnées, ou par chemin de `media/` résolu au serveur (2026-09-18).
        entreesPourElement: entreesPourElement, entreesPourChemin: entreesPourChemin,
        // …et pour une SÉLECTION de fichiers de l'arbre (« Ajouter N fichiers au RAG », 2026-10-14).
        entreesPourChemins: entreesPourChemins,
        NOMINAL: NOMINAL,
        // Le verrou doux d'un élément édité (E4), pour les pages d'édition longues (2026-10-07).
        holdEditLock: holdEditLock,
        // Changer cette card fait-il naître MA version (mode « Modification », 2026-12-28) ?
        makesOwnVersion: makesOwnVersion,
        // Lire l'état d'une file, et le relire quand des cards y arrivent (`wama-binders.js`).
        followQueue: followQueue,
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', autoInit);
        document.addEventListener('DOMContentLoaded', markInactiveCards);
    } else {
        autoInit();
        markInactiveCards();
    }
})(window);
