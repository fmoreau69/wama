/**
 * wama-surface.js — le NOYAU d'une surface : une page d'édition COMPOSÉE de briques
 * (chantier SURFACES, 2026-10-10 ; déclaration : `wama/common/surfaces.py`).
 *
 * Ce que fait le noyau, et lui seul — une brique n'en réécrit rien :
 *   • la DISPOSITION, par la brique commune `wama-brick-layout.js` (sortie de ce noyau le
 *     2026-10-28, pour que les pages d'apps la montent sans lui) : la grille et la COLONNE du
 *     volet droit (`.wama-surface-panel`, `zone='panel'`), figer (`ctx.setFrozen`), empiler,
 *     épingler à un bord, glisser vers les bords, la disposition gardée PAR COMPTE (route
 *     `layout`) ; une surface jamais disposée s'ouvre FIGÉE. Le noyau lui passe ce que la surface
 *     déclare et monte chaque brique dans le cadre qu'elle pose ;
 *   • le CONTEXTE partagé : ce que la page lit (`reads`), la valeur ÉDITÉE (la seule donnée que
 *     la page écrit), la SÉLECTION commune et un bus d'événements entre briques ;
 *   • l'HISTORIQUE commun de WAMA (`wama-history.js`) : chaque geste d'édition passe par
 *     `ctx.edit()`, qui marque le cran AVANT de muter (contrat `push()`) ;
 *   • l'ENREGISTREMENT (le champ déclaré, validé côté serveur) et « Appliquer » (le process que
 *     la modification périme, par la route commune `<app>:start_process`).
 *
 * Contrat d'une brique :
 *     WamaSurface.registerBrick('clé', {
 *         title: 'Titre affiché',
 *         mount: function (body, ctx, options) { … ; return { refresh: fn?, tools: el?, help: '…'? }; },
 *     });
 * `refresh()` est rappelé quand la valeur change (`change`) ou que l'élément est redimensionné
 * (`resize`). `help` : les gestes de la brique, que la brique d'actions affiche (`ctx.helps()`).
 * Événements du bus : `change`, `select`, `resize`, `saved`, `applied`, `focus`, `processes`,
 * `redone` (le process rejoué par « Appliquer » et son aval ont réussi : les médias lus sont neufs),
 * `layout` (la disposition vient d'être figée ou rendue modifiable : `{frozen}`), `bands` (des
 * plages du temps qu'une brique MARQUE — `{key, bands: [{start, end, color}]}`, une liste par
 * brique, `end` nul = jusqu'à la tête de lecture — que les vues du temps dessinent), `source` (la
 * VERSION écoutée d'un média lu a changé — `{role, key}` ; 2026-10-21 : l'original, ou la sortie
 * d'un process du même type, `Surface.sources_of` — que le transport recharge et dont la ligne de
 * temps relit les pics), `frame` (l'IMAGE qu'une brique montre d'une vidéo a changé — `{i}` ;
 * 2026-11-15, la brique des zones sur une vidéo : la liste des objets la suit), `scope` (la
 * PORTÉE d'un retrait ou d'un rétablissement — `{sequence}` : l'objet sur toute la séquence),
 * `pick-request` / `pick` (une brique demande un POINT du média montré, la brique qui le montre
 * le rend — `{i, point}`, `point` nul : renoncé ; son bouton s'offre à cette brique par `pick-offer`
 * `{key, text, title, enabled, active}`, qui rend le clic par `pick-toggle` `{key, label}`), `overlay` (des zones PROPOSÉES à dessiner sur le média —
 * `{key, frames: {image: [{box, label}]}}`, 2026-11-16, le suivi d'un objet désigné).
 *
 * L'AXE PARTAGÉ (2026-10-15, `wama-axis.js`) : `ctx.axis()` rend LE temps de la surface — un
 * seul par page, créé au premier appel. Le transport le pilote, les vues s'y abonnent ; une
 * brique ne parle jamais à une autre (`WAMA_DATA_WORLD §5bis`). Quatre niveaux depuis le
 * 2026-10-21 : l'axe, le transport (`media_transport`), les vues (`media_timeline`,
 * `score_view`, `segment_list`), les outils de domaine (`playback_writing`). Un emplacement
 * peut nommer son titre (`options.title`) : la même brique sert deux rôles sur une page.
 *
 * Un geste de FRAPPE passe `ctx.edit(fn, {burst: true})` : une rafale = UN cran d'annulation
 * (`WamaHistory.beginBurst`, la règle de la page de correction du Transcriber). Un geste
 * structurel (tracer, déplacer, retirer) reste un cran à lui seul.
 *
 * CONFLIT et VERROU DOUX (2026-10-13, `WAMA_COLLABORATION §2.4`, portés de la page de correction
 * du Transcriber pour toutes les surfaces) : chaque enregistrement dit de quel état il part
 * (`base`) ; un état périmé est refusé (409) et la page cesse d'enregistrer en proposant de
 * recharger. UN SEUL enregistrement en vol : demandé pendant le vol, il part avec l'empreinte que
 * la réponse rend. Le verrou doux (`WamaCardMenu.holdEditLock`) dit qui d'autre édite.
 *
 * Depuis la correction du TRANSCRIBER devenue surface (2026-10-21, ROUTE §F3b), ce que la surface
 * DÉCLARE (`common/surfaces.py`) : geste « Terminer » (`ctx.finish()`, un enregistrement marqué
 * fini) et ▶ du process que l'écriture périme (`reruns`), tous deux dans la BARRE de la page depuis
 * le 2026-12-21 (`pageActions`) — l'enregistrement après une pause vaut pour toute page (« chaque
 * geste part en base ») —, RÉGLAGES de l'élément lus et écrits
 * par la route commune des réglages (`ctx.settings()`, `ctx.saveSettings()`, événement `settings`),
 * routes de geste de l'app (`ctx.config.routes`), pics fins d'un média lu (`ctx.peaks(rôle)`).
 * `ctx.edit(fn, {inPlace: true})` MODIFIE la valeur sans la copier (une frappe dans une longue
 * transcription) ; `{untracked: true}` ne fait pas de cran (une case « revu », qui ne s'annulait
 * pas dans la page d'origine).
 *
 * UN AUTRE CHAMP ÉDITÉ (2026-10-22, la partition complète du composer, `Surface.also_edits`) :
 * `ctx.retarget(champ)` enregistre ce qui est en cours, relit la valeur de ce champ et en fait
 * la valeur éditée — l'historique repart de là ; `''` revient au champ principal. Événement
 * `target` (`{field}`) ; `ctx.target()` dit le champ édité.
 *
 * L'HISTORIQUE DE LA CARD (2026-12-10, `WAMA_COLLABORATION §7.0bis`, étape 3) : chaque
 * enregistrement de la page est un GESTE de l'historique de la card (`edit:<champ>`, rangé par le
 * serveur, `surface_views.write_edited`) ; la pile de la page ne garde que les crans PAS ENCORE
 * enregistrés, vidée à chaque enregistrement. Pile vide, ↶ ↷ et Ctrl+Z / Ctrl+Y défont et rétablissent
 * le dernier geste de la CARD (`config.history_url`) — fait ici, dans l'aperçu ou par l'assistant —, et
 * la page relit sa valeur quand le pas l'a touchée. Événement `history` (`{targets}` : les cibles dont
 * le compte a changé) ; une brique qui range un geste ailleurs que dans la valeur éditée (une piste de
 * réglage) émet `gesture`, et la page recompte. `ctx.place` : le lieu que ses gestes disent (`edit`).
 */
(function (global) {
    'use strict';

    var BRICKS = {};

    function registerBrick(key, def) { BRICKS[key] = def; }

    function clone(v) { return JSON.parse(JSON.stringify(v == null ? {} : v)); }


    /** La version écoutée GARDÉE sur la card, par rôle (le réglage `setting`, `Surface.
     *  sources_setting`) — seulement une version que le serveur propose encore : un process
     *  décoché, une sortie libérée, laissent l'original. Lue AVANT le montage des briques, qui
     *  jouent `ctx.source(rôle)` à leur montage. Pure (testée en V8). */
    function keptSources(sources, values, setting, reads) {
        var kept = (setting && (values || {})[setting]) || {};
        var chosen = {};
        Object.keys(sources || {}).forEach(function (role) {
            var key = kept[role];
            var list = sources[role] || [];
            if (key && list.some(function (v) { return v.key === key; })) {
                chosen[role] = key;
            } else if (!(reads || {})[role] && list.length && list[0].key) {
                // Le champ lu est VIDE (un cover sans rendu, 2026-11-12, #1516) : la première
                // version servie — l'Entrée — est jouée d'office, plutôt qu'un lecteur muet.
                chosen[role] = list[0].key;
            }
        });
        return chosen;
    }

    /** Les versions SERVIES, plus celles que la page a rendues elle-même (`render` : la lecture
     *  MIDI d'une partition, `ctx.addSource`) — une actualisation de l'état ne les efface plus
     *  (2026-11-12 : `res.sources || state.sources` les remplaçait par la liste du serveur). */
    function mergedSources(served, current) {
        var merged = {};
        Object.keys(served || {}).forEach(function (role) { merged[role] = served[role].slice(); });
        Object.keys(current || {}).forEach(function (role) {
            (current[role] || []).forEach(function (version) {
                if (!version.render) return;
                var list = merged[role] = merged[role] || [];
                if (!list.some(function (v) { return v.key === version.key; })) list.push(version);
            });
        });
        return merged;
    }


    /** La réponse d'une route de la surface : 409 et 400 portent un corps JSON qui DIT la raison
     *  (une partition illisible, un conflit), lu avant le repli commun, qui n'en dirait que le code. */
    function readAnswer(response) {
        if (response.status === 409 || response.status === 400) {
            return response.json().then(function (res) { res.httpStatus = response.status; return res; });
        }
        return global.WamaApp.jsonOrExplain(response);
    }

    /** Le BUS d'événements entre briques : un écouteur qui lève ne coupe pas les autres. */
    function makeBus() {
        var listeners = {};
        return {
            on: function (name, fn) { (listeners[name] = listeners[name] || []).push(fn); },
            emit: function (name, payload) {
                (listeners[name] || []).forEach(function (fn) {
                    try { fn(payload); } catch (e) { console.error('[surface]', name, e); }
                });
            },
        };
    }

    /** Le contexte de LECTURE d'une brique : ce que la page lit (`reads`, `media`), les VERSIONS
     *  écoutables d'un média lu et celle qu'on écoute, l'axe, l'état des process, le bus. Commun à
     *  la page d'une surface (`mount`, qui y ajoute l'édition) et aux briques montées HORS d'elle
     *  (`view`) — une seule écriture du choix de ce qu'on écoute (2026-11-16). `hooks` : `axis()`
     *  rend l'axe, `status(texte, sorte)` le dit, `chosen(rôle)` suit un choix de version. */
    function readContext(config, state, bus, hooks) {
        return {
            config: config,
            canEdit: false,
            reads: function () { return state.reads; },
            /** `{rôle: {peaks, duration}}` des médias lus que le serveur a préparés (pics d'un audio long). */
            media: function () { return state.media; },
            /** `{rôle: [{key, label, url, peaks?}]}` : les VERSIONS d'un média lu entre lesquelles
             *  choisir ce qu'on écoute (l'original d'abord, `key` vide) — absent : rien à choisir. */
            sources: function () { return state.sources; },
            /** La version écoutée d'un rôle : l'entrée de `sources()`, sinon celle du rôle lu. */
            source: function (role) {
                var list = state.sources[role] || [];
                var key = state.chosen[role] || '';
                for (var i = 0; i < list.length; i++) if (list[i].key === key) return list[i];
                return { key: '', url: state.reads[role] || '', peaks: state.media[role] };
            },
            /** Choisit la version écoutée d'un rôle ; émet `source` (`{role, key, at, measures}`) —
             *  `at` : le temps de l'axe AVANT le changement, `measures` : les mesures qu'on y entendait
             *  (`axis.measures`), relevés une fois pour tous les écouteurs : la place musicale se
             *  garde d'après elles (2026-12-05, « calé mesure par mesure »), jamais d'après un axe
             *  qu'un écouteur précédent aurait déjà déplacé. */
            setSource: function (role, key) {
                var axis = hooks.axis ? hooks.axis() : null;
                var at = axis ? axis.time() : null;
                var heard = axis && axis.measures ? axis.measures() : null;
                state.chosen[role] = key || '';
                bus.emit('source', { role: role, key: state.chosen[role], at: at, measures: heard });
                if (hooks.chosen) hooks.chosen(role);
            },
            /** Ajoute (ou remplace, même `key`) une VERSION écoutable d'un rôle, faite DANS la page
             *  (2026-11-08 : la lecture MIDI de la partition, `wama-midi-player.js`). Sans `url`,
             *  elle porte `render()` -> Promise<{url, from}> : le transport la rend à la demande.
             *  L'original reste en tête de la liste ; émet `sources` (`{role}`). */
            addSource: function (role, version) {
                var list = state.sources[role] = state.sources[role] || [];
                if (!list.length && state.reads[role]) {
                    list.push({ key: '', label: 'Audio', url: state.reads[role], peaks: state.media[role] });
                }
                var at = -1;
                for (var i = 0; i < list.length; i++) if (list[i].key === version.key) at = i;
                if (at < 0) list.push(version); else list[at] = version;
                bus.emit('sources', { role: role });
            },
            /** Retire une version que la page avait ajoutée (`addSource`) — une partition devenue
             *  vide n'a plus rien à faire entendre (2026-11-12, #1516). Choisie, la lecture revient
             *  à la version par défaut. */
            removeSource: function (role, key) {
                var list = state.sources[role] || [];
                var kept = list.filter(function (v) { return v.key !== key; });
                if (kept.length === list.length) return;
                state.sources[role] = kept;
                if (state.chosen[role] === key) {
                    state.chosen[role] = '';
                    bus.emit('source', { role: role, key: '' });
                }
                bus.emit('sources', { role: role });
            },
            context: function () { return state.context; },
            /** L'axe de temps PARTAGÉ (`WamaAxis`) ; null si aucune brique chargée ne l'a demandé. */
            axis: hooks.axis,
            /** `{process: état}` de l'élément (`STALE`, `RUNNING`, `SUCCESS`…). */
            processes: function () { return state.processes || {}; },
            value: function () { return state.value; },
            /** Hors d'une page qui édite : aucun geste d'édition. */
            edit: function () {},
            on: bus.on, emit: bus.emit, status: hooks.status,
        };
    }

    /** Les GESTES D'ÉCRITURE d'un élément à côté de sa valeur éditée (2026-11-19, décision de
     *  Fabien : « l'aperçu en écriture là où c'est justifié ») : ses réglages, par la route commune
     *  (celle de la ⚙) ; le lancement d'une étape, par la route du ▶ de la bande ; le suivi de
     *  l'étape lancée. UNE écriture, pour la page (`mount`) et pour les briques montées hors d'elle
     *  quand l'hôte le déclare (`view`, `edit`). `hooks` : `emit`, `status(texte, sorte)`. */
    function gestures(config, state, ctx, hooks) {
        var App = global.WamaApp || {};
        var emit = hooks.emit, status = hooks.status;

        /** Lance l'étape `process` de l'élément (2026-11-17 : « Rendre le mixage », une autre étape
         *  que celle qu'« Appliquer » rejoue) par la route du ▶ de la bande, après avoir COCHÉ sa case
         *  quand elle est optionnelle (`config.toggles`) — sinon la route la refuse, « désactivée ».
         *  Suivie comme « Appliquer ». Rend une promesse de `true` si elle est partie. */
        function run(process) {
            if (!process || !config.process_url) return Promise.resolve(false);
            var toggle = (config.toggles || {})[process];
            var enabled = {};
            if (toggle) enabled[toggle] = true;
            return (toggle ? saveSettings(enabled) : Promise.resolve(true)).then(function (ok) {
                if (!ok) return false;
                // La question commune du ▶ d'une étape, posée APRÈS la case cochée (elle change ce
                // qui a lieu).
                return askUpstreams(process).then(function (go) {
                    // L'étape remplace le marqueur que le serveur a nommé (`config.process_slot`).
                    return go ? launch(config.process_url.replace(config.process_slot, encodeURIComponent(process)),
                                       process) : false;
                });
            });
        }

        /** Un amont périmé et COÛTEUX ne se rejoue pas en silence (2026-12-24, décision de Fabien du
         *  2026-11-19) : la question commune du ▶ d'une étape (`WamaQueueActions.confirmUpstreams`),
         *  posée par TOUT geste d'ici qui lance une étape — `run` (une brique, dans la page ou dans
         *  l'onglet de l'aperçu) et le ▶ de la barre de la page (`apply`). L'élément : l'app que le
         *  serveur nomme (`config.app`, `gesture_config`) et sa clé (`config.pk`). Rend une
         *  promesse : vrai, le geste peut partir. */
        function askUpstreams(process) {
            var Actions = global.WamaQueueActions;
            if (!process || !Actions || !Actions.confirmUpstreams || !config.app || config.pk == null) {
                return Promise.resolve(true);
            }
            return Actions.confirmUpstreams({ surface: config.app, pk: config.pk }, process);
        }

        function launch(url, process) {
            status('Lancement…', 'busy');
            return App.csrfFetch(url, App.csrfToken(), { method: 'POST' })
                .then(App.jsonOrExplain).then(function (res) {
                    if (res && res.error) throw new Error(res.error);
                    status('Relancé : ' + (process || ''), 'ok');
                    if (App.toast) App.toast('Traitement relancé', 'success');
                    emit('applied', res);
                    track(process);
                    return true;
                }).catch(function (e) {
                    status('Échec du lancement : ' + e.message, 'error');
                    return false;
                });
        }

        // ── Réglages de l'élément (`Surface.settings`) ──────────────────────────────────────
        // La route commune des réglages d'UN élément (`update_settings`), en JSON : la même qui
        // sert la modale ⚙ — un réglage écrit ici se relit partout. Ce n'est pas la valeur éditée :
        // ni cran d'annulation, ni empreinte de conflit (la règle de la modale).
        // Un envoi après l'autre, avec son rang (`WamaApp.sendLine`, 2026-12-27), et un pas de l'historique prend sa place
        // dans la même file. Chaque brique envoie SES réglages (le formulaire, les niveaux, les noms) : la clé les nomme.
        var settingsLine = null;
        function inLine(send, key) { return (settingsLine = settingsLine || App.sendLine())(send, key); }
        var saves = [];                    // les réglages en route : `{refused, done}`
        global.addEventListener('pagehide', function () {
            emit('flush');
            if (settingsLine) settingsLine.leave();
        });
        function saveSettings(values) {
            if (!ctx.canEdit || !config.settings_url) return Promise.resolve(false);
            var body = JSON.stringify(values || {});
            Object.keys(values || {}).forEach(function (k) { state.settings.values[k] = values[k]; });
            emit('settings', state.settings.values);
            var mine = { refused: false };
            saves.push(mine);
            // Le verdict est rendu AVANT que la file passe au suivant : un pas d'historique le lit.
            return (mine.done = inLine(function (order) {
                return App.csrfFetch(config.settings_url, App.csrfToken(), {
                    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Wama-Order': order },
                    body: body, keepalive: App.outlives(body),
                }).then(App.jsonOrExplain).then(function (res) {
                    if (res && res.error) throw new Error(res.error);
                    return true;
                }).catch(function (e) {
                    if (App.toast) App.toast('Réglage non enregistré : ' + e.message, 'danger');
                    mine.refused = true;
                    return false;
                });
            }, 'settings ' + Object.keys(values || {}).sort().join(' ')).then(function (ok) {
                saves = saves.filter(function (s) { return s !== mine; });
                if (ok) emit('gesture');   // un geste de plus dans l'historique de la card (2026-12-27)
                return ok;
            }));
        }

        // ── Suivi du process rejoué ───────────────────────────────────────────────────────
        // Après « Appliquer », la page relit l'état des process (lecture légère `only=state`)
        // jusqu'à ce que le process rejoué ait FINI — réussi ou échoué ; `STALE` ou en attente,
        // il n'a pas encore été pris — ET que son aval ne tourne plus (2026-10-15 : le rendu du
        // composer est suivi du process de sortie, qui écrit l'audio que la page relit). Chaque
        // relecture émet `processes` ; les rôles lus (`reads`) sont rafraîchis au passage : un
        // rendu refait peut changer d'adresse.
        var TRACK_EVERY_MS = 4000, TRACK_MAX_MS = 20 * 60 * 1000;
        var BUSY = ['PENDING', 'RUNNING', 'AWAITING_RESOURCES'];
        var tracking = null;

        function track(key) {
            if (!key) return;
            clearTimeout(tracking);
            var until = Date.now() + TRACK_MAX_MS;
            function tick() {
                fetch(config.data_url + '?only=state', { credentials: 'same-origin' })
                    .then(App.jsonOrExplain)
                    .then(function (res) {
                        state.reads = res.reads || state.reads;
                        state.media = res.media || state.media;
                        if (res.sources) {
                            state.sources = mergedSources(res.sources, state.sources);
                            Object.keys(state.sources).forEach(function (role) {
                                emit('sources', { role: role });
                            });
                        }
                        state.processes = res.processes || {};
                        emit('processes', state.processes);
                        var s = state.processes[key];
                        var busy = Object.keys(state.processes).some(function (k) {
                            return BUSY.indexOf(state.processes[k]) >= 0;
                        });
                        if (((s === 'SUCCESS' || s === 'FAILURE') && !busy) || Date.now() > until) {
                            // `redone` : les médias lus ont été refaits — une brique qui les montre
                            // (ou en tire une grille) les recharge ; une règle, pas une par brique.
                            if (s === 'SUCCESS' && !busy) emit('redone', state.reads);
                            return;
                        }
                        tracking = setTimeout(tick, TRACK_EVERY_MS);
                    })
                    .catch(function () { tracking = setTimeout(tick, TRACK_EVERY_MS * 2); });
            }
            tracking = setTimeout(tick, TRACK_EVERY_MS);
        }

        return { saveSettings: saveSettings, launch: launch, run: run, track: track,
                 askUpstreams: askUpstreams, inLine: inLine,
                 saves: function () { return saves.slice(); } };
    }

    /** Monte la brique `key` dans `body` ; rend ce qu'elle rend (`{}` au pire). Une brique non
     *  chargée, ou qui LÈVE à son montage, le dit dans son cadre et dans la console, et n'emporte
     *  pas les autres (2026-11-16) : elle arrêtait la mise en page, et l'erreur ne s'écrivait que
     *  dans la barre d'état — la partition du composer sans transport, « aucune erreur » (un
     *  script de brique plus récent que la liste servie par le service). */
    function mountOne(key, body, ctx, options) {
        var def = BRICKS[key] || {};
        if (!def.mount) {
            body.textContent = 'Brique « ' + key + ' » non chargée.';
            return {};
        }
        try {
            return def.mount(body, ctx, options || {}) || {};
        } catch (e) {
            console.error('[surface] brique « ' + key + ' » non montée', e);
            body.textContent = 'Brique « ' + key + ' » indisponible : ' + ((e && e.message) || e);
            return {};
        }
    }

    /** Des briques montées HORS d'une page de surface (2026-11-16, Fabien : « on ne laisse pas deux
     *  fonctionnements parallèles ») — la face « Partition » de la visionneuse monte la partition et
     *  le transport de la page d'édition, plus une copie de leur lecture. Le contexte est celui de
     *  LECTURE (`readContext`) : ni valeur éditée, ni enregistrement, ni disposition. `spec` :
     *  `config` (`pk`, `sound_banks`…), `reads`, `sources`, `chosen` (`{rôle: clé}`), `axis` (l'axe
     *  que tient l'hôte), `status(texte, sorte)`, `slots` = `[{brick, options, body, head}]` montés
     *  dans l'ordre — les outils d'une brique vont dans `head`. `config.scope` vaut `view` : ce que
     *  la brique nomme dans la page (un lecteur) ne se confond pas avec la page ouverte derrière.
     *  `hostKeys` : l'hôte DONNE déjà les touches du temps à l'axe (la visionneuse) — le transport
     *  n'inscrit pas les siennes à la page (`config.host_keys`, option `keys: false` du transport).
     *  `context`, `processes` : les valeurs de l'élément passées aux briques (`Surface.context`) et
     *  l'état de ses étapes. `edit` (2026-11-19, décision de Fabien : l'aperçu en écriture là où il
     *  le déclare — `BrickSlot.face`) : les briques ÉCRIVENT les réglages de l'élément et lancent
     *  ses étapes, par les gestes de la page (`gestures`) — `canEdit`, `settings` (`{schema,
     *  values}`) et, dans `config`, les routes de la page (`settings_url`, `process_url`…). Jamais
     *  la valeur éditée : ni enregistrement, ni historique, ni disposition. */
    function view(spec) {
        var bus = makeBus();
        var config = Object.assign({ scope: 'view', host_keys: !!spec.hostKeys }, spec.config || {});
        var state = { reads: spec.reads || {}, media: spec.media || {}, sources: spec.sources || {},
                      chosen: spec.chosen || {}, context: spec.context || {},
                      processes: spec.processes || {}, value: {},
                      settings: spec.settings || { schema: [], values: {} } };
        var status = spec.status || function () {};
        var ctx = readContext(config, state, bus, {
            axis: function () { return spec.axis || null; },
            status: status,
        });
        if (spec.edit) {
            ctx.canEdit = !!spec.canEdit;
            var acts = gestures(config, state, ctx, { emit: bus.emit, status: status });
            Object.assign(ctx, {
                settings: function () { return state.settings; },
                saveSettings: acts.saveSettings,
                run: acts.run,
            });
            followSteps(config, state, ctx, acts, bus.emit);
        }
        (spec.slots || []).forEach(function (slot) {
            var brick = mountOne(slot.brick, slot.body, ctx, slot.options);
            if (brick.tools && slot.head) slot.head.appendChild(brick.tools);
        });
        return ctx;
    }

    /** Hors de la page d'édition, le pas de l'historique (↶ ↷) part d'AILLEURS : du volet, de la zone temporelle
     *  (`WamaApp.stepHistory`, 2026-12-27). Les réglages que ces briques n'ont pas encore envoyés passent d'abord,
     *  et elles reprennent les valeurs que le pas a remises — dans la page, `historyStep` fait les deux. */
    function followSteps(config, state, ctx, acts, emit) {
        var stepping = 0, tail = '/card/' + config.app + '/' + config.pk + '/history/';
        function ours(e) { var url = (e.detail && e.detail.url) || ''; return url.slice(-tail.length) === tail; }
        ctx.stepping = function () { return stepping > 0; };
        document.addEventListener('wama:card-step', function (e) {
            if (!ours(e)) return;
            emit('flush');
            acts.saves().forEach(function (s) { e.detail.wait.push(s.done); });
            stepping++;
            e.detail.over.then(function () { stepping--; });
        });
        document.addEventListener('wama:card-settings', function (e) {
            if (!ours(e) || !e.detail.settings) return;
            Object.assign(state.settings.values, e.detail.settings);
            emit('settings', state.settings.values);
            emit('history', { targets: [], settings: e.detail.settings });
        });
    }

    function mount(root, config) {
        var App = global.WamaApp || {};
        var surface = config.surface;
        // Le PRÉRÉGLAGE de touches de la page (`Surface.keymap`, 2026-11-14) : donné au clavier
        // commun AVANT de monter les briques — chacune y lit ensuite l'action d'une frappe
        // (`WamaKeys.action`), et l'aide montre les touches que le serveur a résolues de même.
        if (global.WamaKeys) Object.keys(surface.keys || {}).forEach(function (brick) {
            global.WamaKeys.remap(brick, surface.keys[brick]);
        });
        var bus = makeBus();
        var on = bus.on, emit = bus.emit;
        var statusEl = document.querySelector('.wama-surface-status');
        var state = { reads: {}, media: {}, sources: {}, chosen: {}, context: {}, value: {}, saved: '{}',
                      selected: null, token: '', settings: { schema: [], values: {} } };
        var axis = null;
        var conflicted = false;
        var authors = null;                 // qui a écrit quoi, le suivi des autres (`wama-edit-authors.js`)
        var inFlight = null, queued = false, finishing = false;
        var stepping = 0;                   // pas de l'historique en route (`historyStep`)
        var autosaveTimer = null;
        var target = '';                    // le champ édité : '' = le principal de la surface
        var AUTOSAVE_MS = 800;              // la pause de l'enregistrement automatique de l'éditeur
        var helps = [];

        function status(text, kind) {
            if (!statusEl) return;
            statusEl.textContent = text || '';
            statusEl.dataset.kind = kind || '';
        }

        var history = global.WamaHistory.create({
            snapshot: function () { return clone(state.value); },
            restore: function (s) { state.value = s; changed(); },
            shortcuts: true,
            // Au-delà des crans non enregistrés : l'historique de la card.
            beyond: config.history_url ? {
                can: function (kind) { return !!ctx.canEdit && !conflicted && cardCount(kind) > 0; },
                step: stepCard,
            } : null,
        });

        // ── L'historique de la CARD (étape 3) ───────────────────────────────────────────────────
        var counts = {};                    // `{cible: {undo, redo}}`, `card_history.counts`
        function cardCount(kind) {
            return Object.keys(counts).reduce(function (n, k) { return n + ((counts[k] || {})[kind] || 0); }, 0);
        }
        /** Les comptes neufs : rend les cibles dont le compte a changé. */
        function recounted(next) {
            next = next || {};
            var moved = Object.keys(Object.assign({}, counts, next)).filter(function (k) {
                return JSON.stringify(counts[k] || {}) !== JSON.stringify(next[k] || {});
            });
            counts = next;
            history.syncButtons();
            return moved;
        }
        function recount() {
            if (!config.history_url) return Promise.resolve([]);
            return fetch(config.history_url + '?limit=1', { credentials: 'same-origin' })
                .then(readAnswer).then(function (d) { return recounted(d.targets); })
                .catch(function () { return []; });
        }
        /** Défait (`undo`) ou rétablit (`redo`) le dernier geste de la card. */
        function stepCard(kind) {
            if (!ctx.canEdit || conflicted) return false;
            historyStep({ action: kind });
            return true;
        }
        /** UN pas de l'historique de la card, tel que la route le prend (`{action: undo|redo, count?,
         *  every?}` ou `{action: to, seq}`, le clic sur une ligne) — ce qui part encore en base l'est
         *  d'abord —, puis relit la valeur si le pas l'a touchée. Promesse de vrai si le pas a eu lieu.
         *  `onDone(réponse)` (facultatif) lit ce que la route a rendu (`WamaApp.postSettings`). */
        function historyStep(payload, onDone) {
            var App = global.WamaApp || {};
            if (!ctx.canEdit || conflicted || !App.postSettings || !config.history_url) return Promise.resolve(false);
            history.endBurst();
            clearTimeout(autosaveTimer);
            emit('flush');                     // un réglage à peine touché part d'abord : c'est lui, le dernier geste
            stepping++;
            var before = acts.saves();
            var settings = null;                // les réglages que le pas a changés : le formulaire les reprend
            function answered(d) { settings = d && d.settings_changed; if (onDone) onDone(d); }
            return (dirty() ? save() : Promise.resolve(true)).then(function (ok) {
                return ok ? acts.inLine(function () {
                    if (before.some(function (s) { return s.refused; })) return App.nothingUndone();
                    return App.postSettings(config.history_url, JSON.stringify(payload), answered, true);
                }, {}) : false;             // chacun compte : un pas ne porte pas les autres
            }).then(function (done) {
                if (!done) return false;
                return recount().then(function (moved) {
                    if (settings && state.settings) {
                        Object.assign(state.settings.values, settings);
                        emit('settings', state.settings.values);       // les briques qui les lisent (segments, suivi…)
                    }
                    emit('history', { targets: moved, settings: settings });
                    return moved.indexOf('edit:' + state.field) >= 0 ? reread().then(function () { return true; }) : true;
                });
            }).finally(function () { stepping--; });
        }

        /** Un bandeau au-dessus de la grille (conflit, verrou doux) — un seul par nature. */
        function banner(kind, cls, html) {
            var host = root.parentNode;
            var shown = host.querySelector('[data-surface-banner="' + kind + '"]');
            if (!html) { if (shown) shown.remove(); return null; }
            if (!shown) {
                shown = document.createElement('div');
                shown.dataset.surfaceBanner = kind;
                host.insertBefore(shown, root);
            }
            shown.className = 'alert small py-2 mb-2 ' + cls;
            shown.innerHTML = html;
            return shown;
        }

        function dirty() { return JSON.stringify(state.value) !== state.saved; }
        // Chaque geste part en base (Fabien, 2026-12-21 : « On fait les gestes et modifications, tout
        // s'ajoute dans l'historique, il n'y a rien à enregistrer ») : après une pause, la valeur part
        // d'elle-même, sur TOUTE page d'édition — une frappe va par paquets (décision 11 du 2026-12-08,
        // « la FLUIDITÉ prime »). L'interrupteur `autosave`, propre au Transcriber, est retiré.
        function changed() {
            var d = dirty();
            // Ce qui ne partira pas ne s'annonce pas en partance (relecture du 2026-12-21) : en conflit,
            // le « Non enregistré » reste ; sans droit d'écrire, rien ne s'affiche.
            if (!conflicted) status(d && ctx.canEdit ? 'Enregistrement…' : '', d && ctx.canEdit ? 'dirty' : '');
            emit('change', state.value);
            if (d && ctx.canEdit && !conflicted) {
                clearTimeout(autosaveTimer);
                autosaveTimer = setTimeout(function () { save(); }, AUTOSAVE_MS);
            }
        }

        var ctx = readContext(config, state, bus, {
            /** L'axe de temps PARTAGÉ de la surface, créé au premier appel ; null si aucune brique
             *  chargée ne l'a demandé (`requires`). */
            axis: function () {
                if (!axis && global.WamaAxis) axis = global.WamaAxis.create();
                return axis;
            },
            status: status,
            /** La surface qui le déclare (`sources_setting`) GARDE le choix de la version écoutée sur
             *  la card, par la route commune des réglages : la prochaine ouverture le reprend
             *  (2026-10-22). */
            chosen: function () {
                if (!surface.sources_setting) return;
                var kept = {}, values = {};
                Object.keys(state.chosen).forEach(function (r) {
                    if (state.chosen[r]) kept[r] = state.chosen[r];
                });
                values[surface.sources_setting] = kept;
                saveSettings(values);
            },
        });
        ctx.canEdit = !!config.can_edit;
        // Le LIEU que disent les gestes rangés depuis cette page (`card_history.PLACES`).
        ctx.place = 'edit';
        // Une brique a rangé un geste hors de la valeur éditée (une piste de réglage) : on recompte.
        on('gesture', function () { recount(); });
        // Les gestes d'écriture à côté de la valeur éditée : la fabrique commune (`gestures`), que
        // les briques montées hors de la page partagent (`view`).
        var acts = gestures(config, state, ctx, { emit: emit, status: status });
        var saveSettings = acts.saveSettings, launch = acts.launch, run = acts.run, track = acts.track;
        Object.assign(ctx, {
            /** UN geste d'édition = un cran d'historique : `fn(copie)` rend la nouvelle valeur.
             *  `{burst: true}` : une frappe — la rafale entière ne fait qu'un cran. */
            edit: function (fn, opts) {
                if (!ctx.canEdit) return;
                opts = opts || {};
                if (opts.untracked) { /* pas de cran : un état de relecture, pas une correction */ }
                else if (opts.burst) history.beginBurst(); else history.push();
                var next = fn(opts.inPlace ? state.value : clone(state.value));
                state.value = next === undefined ? state.value : next;
                changed();
            },
            /** Les RÉGLAGES déclarés de l'élément : `{schema, values}`. */
            settings: function () { return state.settings; },
            /** Écrit des réglages par la route commune des réglages de l'app ; émet `settings`. */
            saveSettings: saveSettings,
            /** « Terminer » : enregistre la valeur, marquée finie (`Surface.finish`). */
            finish: function () { finishing = true; clearTimeout(autosaveTimer); return save(); },
            /** Les pics fins d'un média lu : promesse de `{status, peaks?, duration?}`. `poll` :
             *  une page qui interroge en attendant (un échec n'y est pas retenté). */
            peaks: function (role, poll) {
                var key = state.chosen[role] || '';
                return fetch(config.data_url + '?only=peaks&role=' + encodeURIComponent(role) +
                             (key ? '&source=' + encodeURIComponent(key) : '') + (poll ? '&poll=1' : ''),
                             { credentials: 'same-origin' }).then(App.jsonOrExplain);
            },
            helps: function () { return helps.slice(); },
            /** Les raccourcis clavier des briques montées, tels que le REGISTRE les déclare
             *  (`UIBrick.shortcuts`, 2026-10-29) : `[{title, items: [{label, action, scope}]}]`, une
             *  fois par brique, ceux qu'une option d'emplacement conditionne seulement si elle est
             *  posée. Une brique tait les siens en rendant `keys: false` (une partition seulement
             *  lue). */
            shortcuts: function () {
                var seen = {}, groups = [];
                mounted.forEach(function (rec) {
                    var key = rec && rec.slot && rec.slot.brick;
                    var declared = (surface.bricks[key] || {}).shortcuts || [];
                    if (!key || seen[key] || (rec.brick && rec.brick.keys === false)) return;
                    var options = rec.slot.options || {};
                    var items = declared.filter(function (s) { return !s.option || options[s.option]; });
                    if (!items.length) return;
                    seen[key] = true;
                    groups.push({ title: options.title || (rec.def || {}).title
                                         || (surface.bricks[key] || {}).name || key, items: items });
                });
                return groups;
            },
            selected: function () { return state.selected; },
            select: function (id, opts) {
                state.selected = id;
                emit('select', { id: id, focus: !!(opts && opts.focus) });
            },
            history: history, dirty: dirty,
            /** UN pas de l'historique de la CARD (`{action: undo|redo, count?, every?}`, `{action: to,
             *  seq}`) : la brique « Historique » le fait par ici, la valeur relue s'il l'a touchée. */
            historyStep: historyStep,
            // Un pas est en route : le formulaire des réglages montre encore les valeurs d'avant, il n'en envoie rien.
            stepping: function () { return stepping > 0; },
            save: save, apply: apply, run: run, resetLayout: resetLayout,
            /** Le champ édité : '' = le principal, sinon l'un des `also_edits` de la surface. */
            target: function () { return target; },
            retarget: retarget,
            /** Le champ PRINCIPAL que l'élément remplit (2026-11-19), '' sans partition principale,
             *  null avant le chargement : deux vues d'une page ne montrent pas deux fois la même. */
            main: function () { return state.main == null ? null : state.main; },
            /** La disposition est-elle figée ? `setFrozen(bool)` la fige ou la rend modifiable
             *  (événement `layout`). Une préférence du LECTEUR : vaut aussi en lecture seule. */
            frozen: function () { return layout.frozen(); },
            setFrozen: function (on) { layout.setFrozen(on); },
        });

        /** Un autre a enregistré entre-temps. La page redit d'où ELLE partait (`base_value`) : le serveur réunit
         *  les deux, et ne rend que ce qui se touche — que la personne choisit (`WAMA_COLLABORATION §2.4`). */
        /** L'état dont la page est partie, tel que le serveur le relit. */
        function origin() { return JSON.parse(state.base || state.saved); }
        // Les envois sans réponse (coupure, WAMA relancé) : l'un d'eux a pu être ÉCRIT. Le serveur le dit
        // (`written`), et la page repart de lui, sans se prendre elle-même pour une autre personne.
        var unanswered = {}, sends = 0, page = Math.random().toString(36).slice(2);
        function settle(res, sent, finished) {
            if (res.written && res.written in unanswered) {
                state.saved = unanswered[res.written];
                state.base = null;
                state.token = res.written_token;
                unanswered = {};
                return send({ base_value: origin() }, finished);
            }
            if (!('base_value' in sent)) return send({ base_value: origin() }, finished);
            if (!res.conflicts || !global.WamaEditAuthors) { showConflict(res); return Promise.resolve(false); }
            conflicted = true;
            if (finished) finishing = true;
            status('Non enregistré — un choix à faire', 'error');
            global.WamaEditAuthors.choose(banner('conflict', 'alert-warning', ' '), res.by, res.conflicts, function (chosen) {
                conflicted = false;
                banner('conflict', '', null);
                choices = Object.assign(choices || {}, chosen);
                save();
            });
            return Promise.resolve(false);
        }
        var choices = null;                 // ce qui a été choisi, jusqu'à l'enregistrement qui aboutit

        function showConflict(res) {
            conflicted = true;
            status('Non enregistré', 'error');
            var box = banner('conflict', 'alert-danger',
                '<i class="fas fa-code-merge me-1"></i><span></span> ' +
                '<button type="button" class="btn btn-sm btn-light py-0 ms-2">Recharger</button>');
            box.querySelector('span').textContent = (res && res.reason) ||
                'Cet élément a été modifié depuis votre ouverture — rechargez pour reprendre la dernière version.';
            box.querySelector('button').addEventListener('click', function () { location.reload(); });
        }

        function save() {
            if (!ctx.canEdit || conflicted) return Promise.resolve(false);
            if (inFlight) { queued = true; return inFlight; }
            inFlight = send().then(function (ok) {
                inFlight = null;
                if (queued && ok && !conflicted) { queued = false; return save(); }
                queued = false;
                return ok;
            });
            return inFlight;
        }

        function send(more, ending) {
            status('Enregistrement…', 'busy');
            clearTimeout(autosaveTimer);
            // Ce qui part, figé en TEXTE : la valeur peut être modifiée en place pendant le vol, et
            // comparer l'objet à lui-même dirait toujours « rien n'a changé depuis l'envoi ».
            var sentJson = JSON.stringify(state.value);
            var finished = finishing || !!ending;
            finishing = false;
            var body = Object.assign({ value: state.value, base: state.token }, more || {});
            if (choices) Object.assign(body, { base_value: origin(), choices: choices });
            var name = page + '.' + (++sends), lost = Object.keys(unanswered);
            body.save = name;
            if (lost.length) body.unanswered = lost;
            // Le premier est celui que WAMA a le plus sûrement reçu : au-delà de vingt, il reste.
            if (lost.length > 20) delete unanswered[lost[1]];
            unanswered[name] = sentJson;
            if (target) body.field = target;
            if (finished) body.finished = true;
            return App.csrfFetch(config.save_url, App.csrfToken(), {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
            }).then(readAnswer).then(function (res) {
                if (res.httpStatus) delete unanswered[name];        // refusé : rien n'a été écrit
                if (res.httpStatus === 409) return settle(res, body, finished);
                if (res.error) throw new Error(res.error);
                choices = null;
                unanswered = {};
                var typedOn = JSON.stringify(state.value) !== sentJson;
                if (res.merged && typedOn) {
                    // Réuni avec l'écriture d'un autre pendant qu'on tapait encore : l'écran ne la porte pas. On reste
                    // sur l'ancienne empreinte, partis de ce qui a été envoyé — l'enregistrement suivant réunit de même.
                    state.saved = sentJson;
                    state.base = null;
                    if (authors) authors.saved(res);
                    status('Modifications non enregistrées', 'dirty');
                    queued = true;
                    return true;
                }
                if (res.token) state.token = res.token;
                state.saved = JSON.stringify(res.value);
                state.base = 'kept' in res ? JSON.stringify(res.kept) : null;
                // Ce qui a été tapé PENDANT le vol reste la valeur éditée ; sinon la valeur
                // assainie du serveur (fins de ligne) la remplace.
                if (!typedOn) state.value = res.value;
                (res.stale || []).forEach(function (k) {
                    state.processes = state.processes || {};
                    state.processes[k] = 'STALE';
                });
                // Ce qui vient d'être enregistré est un geste de la card : la pile de la page ne
                // garde que ce qui ne l'est pas encore (rien, sauf une frappe pendant le vol).
                // Elle n'a pas ce qu'un AUTRE vient d'écrire : y revenir l'effacerait.
                if (!typedOn && (res.history || res.merged)) history.reset();
                if (res.history) recounted(res.history);
                emit('saved', res);
                if (res.stale && res.stale.length) emit('processes', state.processes);
                // Une valeur réunie redessine sous le curseur : il garde sa place.
                if (res.merged && global.WamaEditAuthors) {
                    global.WamaEditAuthors.keepCaret(pageOf(), function () { emit('change', state.value); });
                } else emit('change', state.value);
                if (authors) authors.saved(res);
                // Après `change` : ce qui a été tapé pendant le vol reste « non enregistré ».
                if (dirty()) status('Modifications non enregistrées', 'dirty');
                else if (res.finished) status('Terminé', 'ok');
                else if (res.merged) status('Enregistré, réuni avec ce qu’a écrit : ' + (res.by || 'une autre personne'), 'ok');
                else status(res.stale && res.stale.length
                    ? 'Enregistré — à rejouer : ' + res.stale.join(', ') : 'Enregistré', 'ok');
                return true;
            }).catch(function (e) {
                if (finished) finishing = true;             // « Terminer » n'est jamais perdu
                status('Échec : ' + e.message, 'error');
                if (App.toast) App.toast('Enregistrement impossible : ' + e.message, 'danger');
                return false;
            });
        }

        /** Édite un autre champ (`Surface.also_edits`), ou le principal (`''`) : ce qui est en
         *  cours s'enregistre d'abord ; la valeur du champ est relue, l'historique repart. */
        function retarget(field) {
            field = field || '';
            if (field === target) return Promise.resolve(true);
            if (field && (surface.also_edits || []).indexOf(field) < 0) return Promise.resolve(false);
            return (dirty() && ctx.canEdit ? save() : Promise.resolve(true)).then(function (ok) {
                if (!ok) return false;
                return reread(field).then(function () {
                    emit('target', { field: field });
                    emit('change', state.value);
                    return true;
                });
            }).catch(function (e) {
                status('Chargement impossible : ' + e.message, 'error');
                return false;
            });
        }

        /** RELIT la valeur éditée — du champ `field` (un `also_edits`, '' le principal), du champ
         *  édité sans argument : après un changement de champ, ou un pas de l'historique de la card
         *  qui l'a réécrite. L'historique de la page repart de là. */
        function pageOf() { return root.closest('.wama-surface-page') || root; }
        /** L'état servi devient celui de la page : la valeur, son empreinte, l'historique qui repart de là. */
        function take(data) {
            state.field = data.field || '';
            state.value = data.value == null ? {} : data.value;
            state.saved = JSON.stringify(state.value);
            state.token = data.token || ''; state.base = null;
            unanswered = {};
            history.reset();
            if (data.history) recounted(data.history);
        }
        function reread(field) {
            var asked = field === undefined ? target : field;
            status('Chargement…', 'busy');
            return fetch(config.data_url + (asked ? '?field=' + encodeURIComponent(asked) : ''),
                         { credentials: 'same-origin' })
                .then(readAnswer).then(function (data) {
                    if (data.error) throw new Error(data.error);
                    target = asked;
                    take(data);
                    status(ctx.canEdit ? '' : 'Lecture seule', ctx.canEdit ? '' : 'readonly');
                    if (field === undefined) emit('change', state.value);
                    return true;
                });
        }

        function apply() {
            // Le process rejoué lit le champ PRINCIPAL : un autre champ édité ne fait qu'enregistrer.
            if (!config.run_url || target) return save();
            return (dirty() ? save() : Promise.resolve(true)).then(function (ok) {
                if (!ok) return false;
                // Après l'enregistrement (il peut périmer un amont), avant le lancement.
                return acts.askUpstreams(surface.reruns).then(function (go) {
                    return go ? launch(config.run_url, surface.reruns) : false;
                });
            });
        }

        /** La BARRE de la page (2026-12-21, Fabien : ni « Appliquer » ni « Terminer la correction »
         *  n'ont à faire dans la brique de l'historique) : ce que la surface DÉCLARE et qui vaut pour la
         *  page entière — le ▶ du process que l'écriture périme (`reruns`, l'ex-« Appliquer ») et le geste
         *  final d'une correction (`finish`). À qui peut modifier ; le ▶ se tait quand un autre champ
         *  que le principal est édité (le process rejoué ne lit pas celui-là). */
        function pageActions() {
            var page = root.closest('.wama-surface-page');
            var head = page && page.querySelector('.wama-surface-head');
            if (!head || !ctx.canEdit || head.querySelector('.wama-surface-actions')) return null;
            var bar = document.createElement('span');
            bar.className = 'wama-surface-actions';
            if (config.run_url && surface.reruns) {
                var rerun = document.createElement('button');
                rerun.type = 'button';
                rerun.className = 'btn btn-sm btn-success';
                rerun.dataset.act = 'rerun';
                rerun.title = 'Relancer « ' + (config.reruns_label || surface.reruns) + ' » avec ce qui est édité ici';
                rerun.innerHTML = '<i class="fas fa-play"></i> ';
                rerun.appendChild(document.createTextNode(config.reruns_label || surface.reruns));
                bar.appendChild(rerun);
            }
            if (surface.finish) {
                var ending = document.createElement('button');
                ending.type = 'button';
                ending.className = 'btn btn-sm btn-outline-success';
                ending.dataset.act = 'finish';
                ending.title = 'Marquer la correction comme terminée';
                ending.innerHTML = '<i class="fas fa-check-double"></i> ';
                ending.appendChild(document.createTextNode(surface.finish));
                bar.appendChild(ending);
            }
            if (!bar.children.length) return null;
            head.insertBefore(bar, head.querySelector('.wama-surface-status'));
            bar.addEventListener('click', function (ev) {
                var b = ev.target.closest('[data-act]');
                if (!b || b.disabled) return;
                if (b.dataset.act === 'rerun') apply();
                else if (b.dataset.act === 'finish') ctx.finish();
            });
            function sync() {
                bar.querySelectorAll('[data-act="rerun"]').forEach(function (b) { b.disabled = !!target; });
            }
            on('target', sync);
            sync();
            return bar;
        }
        pageActions();

        // ── Disposition : la brique commune `wama-brick-layout.js` (2026-10-28) ────────────────
        // La grille et la colonne du volet, figer, empiler, épingler, glisser vers les bords, la
        // disposition gardée par compte : sortis de ce noyau pour que les pages d'apps les montent
        // sans lui. Le noyau lui passe ce que la surface déclare et monte les briques dans les
        // cadres qu'elle pose.
        var mounted = [];
        // Le MOTEUR de disposition : gridstack, ou dockview pour la maquette (`?layout=dock`,
        // 2026-12-14) — le même contrat, le noyau n'en sait rien d'autre.
        var engine = (config.layout_engine === 'dock' && global.WamaDockLayout) || global.WamaBrickLayout;
        // Le volet gauche est celui de toute page : l'explorateur en briques (`WamaLayout.explorerBricks`,
        // 2026-12-24), à côté de ce que la surface déclare. La maquette dockview ne dispose que le centre.
        var explorer = engine === global.WamaBrickLayout ? global.WamaLayout.explorerBricks(config.left_slots) : null;
        var arranging = (config.layout && config.layout.arranging) || global.WamaLayout.ARRANGING;
        var layout = engine.create({
            root: root, page: root.closest('.wama-surface-page') || root,
            panelRoot: document.querySelector('#wama-right-panel .wama-surface-panel'),
            leftRoot: explorer && explorer.root,
            slots: explorer ? surface.slots.concat(explorer.slots) : surface.slots, columns: surface.columns, rowHeight: surface.row_height,
            maxRows: surface.max_rows, dockEdges: surface.dock_edges,
            layout: config.layout, url: config.layout_url, key: config.layout_key,
            defOf: function (slot) { return BRICKS[slot.brick] || {}; },
            titleOf: function (slot, def) {
                return (slot.options || {}).title || def.title
                    || (surface.bricks[slot.brick] || {}).name || slot.title || slot.brick;
            },
            motherTitle: explorer && explorer.motherTitle,
            mount: mountBrick,
            emit: emit,
        });
        function resetLayout() { layout.reset(); }

        /** Les CONTRÔLES DE PAGE de l'en-tête (`wama-page-controls.js`, 2026-10-29) : la surface y
         *  déclare sa disposition (le cadenas et son bandeau), les raccourcis des briques montées
         *  et leurs gestes (l'aide de la page) — la brique Actions ne les porte plus. */
        function offerToPage() {
            var controls = global.WamaPageControls;
            if (!controls) return;
            // Quand il n'ouvrirait rien de plus que ce qu'on fait figé (`surfaces.arranging`), pas de cadenas.
            if (arranging.open !== arranging.locked) controls.offerLayout({
                subject: 'de la page',
                frozen: function () { return layout.frozen(); },
                setFrozen: function (on) { layout.setFrozen(on); },
                reset: resetLayout,
                palette: config.palette_url,
                // « Proposer » sa disposition comme interface par défaut de la page (2026-12-06).
                propose: config.propose || null,
                // « Par défaut » quand le défaut de la page est un agencement validé (2026-12-06).
                resetTo: config.reset_to || null,
                layout: function () { return layout; },
                prepare: prepareBrick,
            });
            controls.addShortcuts(ctx.shortcuts);
            controls.addHelp(ctx.helps);
            on('layout', controls.layoutChanged);
        }

        /** Ce qu'il faut à la page pour porter une brique qu'elle ne déclare pas (2026-12-05, la
         *  palette ; `entry` : ce que `volet.palette` en dit) : ses feuilles et ses scripts, dans
         *  l'ordre, ses raccourcis et ses touches — ensuite elle se monte comme les autres. */
        function prepareBrick(entry) {
            (entry.styles || []).forEach(App.loadStyle);
            return App.loadScripts(entry.scripts).then(function () {
                surface.bricks[entry.brick.key] = entry.brick;
                if (global.WamaKeys && Object.keys(entry.keys || {}).length) {
                    global.WamaKeys.remap(entry.brick.key, entry.keys);
                }
            });
        }

        /** Monte une brique dans le cadre que la disposition lui a posé (ses outils dans le titre),
         *  par le montage protégé commun (`mountOne`). */
        function mountBrick(rec) {
            if (explorer && explorer.mount(rec)) return;
            rec.brick = mountOne(rec.slot.brick, rec.body, ctx, rec.slot.options);
            if (rec.brick.tools) {
                rec.head.appendChild(rec.brick.tools);
                rec.head.classList.add('has-tools');
                rec.hasTools = true;
            }
            // Une fois par texte : deux vues d'une même brique (la partition et son rendu, page
            // d'édition du composer) disaient deux fois les mêmes gestes (relevé par Fabien le
            // 2026-12-08) — comme les touches, données une fois par brique (`shortcuts`).
            if (rec.brick.help && helps.indexOf(rec.brick.help) < 0) helps.push(rec.brick.help);
            mounted.push(rec);
        }

        on('change', function () { mounted.forEach(function (m) { m && m.brick.refresh && m.brick.refresh(); }); });
        on('resize', function () { mounted.forEach(function (m) { m && m.brick.refresh && m.brick.refresh(); }); });

        global.addEventListener('beforeunload', function (ev) {
            if (dirty()) { ev.preventDefault(); ev.returnValue = ''; }
        });

        // QUI A ÉCRIT QUOI et le suivi en direct (2026-12-31, `WAMA_COLLABORATION §6`) : montés ici, donc sur toute
        // page d'édition ; une brique dit seulement où elle montre chaque chemin de la valeur (`authors`).
        function followAuthors() {
            var head = config.authors_url && global.WamaEditAuthors ? pageOf().querySelector('.wama-surface-head') : null;
            if (!head) return;
            authors = global.WamaEditAuthors.create({
                root: root, page: pageOf(), head: head, url: config.authors_url, dataUrl: config.data_url,
                bricks: function () { return mounted.map(function (m) { return m.brick || {}; }); },
                field: function () { return target || ''; }, token: function () { return state.token; },
                dirty: dirty, busy: function () { return !!inFlight || conflicted || stepping > 0; },
                canEdit: function () { return !!ctx.canEdit; },
                settled: function () { return dirty() ? save() : Promise.resolve(true); },
                adopt: function (data) {
                    // Une brique choisit un élément par son rang : il a pu se décaler, ou partir.
                    var chosen = global.WamaEditAuthors.followed(state.value, data.value, state.selected);
                    take(data);
                    if (chosen !== state.selected) ctx.select(chosen);
                    emit('change', state.value);
                    if (config.history_url) document.dispatchEvent(new CustomEvent('wama:card-history', { detail: { url: config.history_url } }));
                },
                banner: banner, status: status, on: on, emit: emit,
            });
            authors.start();
        }
        ctx.authorOf = function (path) { return authors ? authors.authorOf(path) : null; };
        ctx.showAuthor = function (id, rect) { if (authors) authors.showAuthor(id, rect); };

        // PRÉSENCE : dite tant que la page est ouverte par qui peut éditer ; rien n'est refusé à l'ouverture,
        // et deux enregistrements se réunissent (`settle`).
        function holdLock() {
            var menu = global.WamaCardMenu;
            if (!ctx.canEdit || !menu || !menu.holdEditLock) return;
            var release = menu.holdEditLock({ surface: surface.app, pk: config.pk }, function (res) {
                if (authors) authors.here(res.people || []);
            });
            global.addEventListener('pagehide', release);
        }

        var LOADING = 'Chargement…';
        status(LOADING, 'busy');
        // Le champ demandé par l'adresse (`config.field`, un `also_edits` validé par le serveur —
        // la visionneuse ouvre la page sur la partition qu'elle montre, 2026-11-15).
        fetch(config.data_url + (config.field ? '?field=' + encodeURIComponent(config.field) : ''),
              { credentials: 'same-origin' }).then(readAnswer)
            .then(function (data) {
                if (data.error) throw new Error(data.error);
                state.reads = data.reads || {};
                state.media = data.media || {};
                state.sources = data.sources || {};
                state.context = data.context || {};
                state.value = data.value == null ? {} : data.value;
                state.saved = JSON.stringify(state.value);
                state.token = data.token || ''; state.base = null;
                state.main = data.main || '';
                state.field = data.field || '';
                counts = data.history || {};
                // Le serveur peut servir un `also_edits` d'emblée — le principal vide, celui-ci
                // rempli (`Surface.target`, 2026-11-13) : la page édite alors ce champ-là.
                target = (surface.also_edits || []).indexOf(data.field) >= 0 ? data.field : '';
                state.processes = data.processes || {};
                if (data.settings) state.settings = { schema: data.settings.schema || [],
                                                      values: data.settings.values || {} };
                state.chosen = keptSources(state.sources, state.settings.values,
                                           surface.sources_setting, state.reads);
                ctx.canEdit = !!data.can_edit;
                history.reset();
                layout.build();
                if (explorer) {
                    explorer.follow(layout, !config.arranged);
                    on('layout', function () { if (!layout.frozen()) explorer.wake(); });
                    // Figée, ses sections se retaillent quand même : la première qu'on tire les met en briques.
                    if (arranging.locked !== 'none' && global.WamaEdgeGrip) global.WamaEdgeGrip.offer({
                        bricks: explorer.loose,
                        resize: function (id, side, px) { explorer.wake(); layout.resizeBy(id, side, px); },
                    });
                }
                offerToPage();
                // Ce qu'une brique a DIT en se montant (un fichier d'origine perdu, une copie de
                // lecture en préparation) reste affiché : la page ne remplace que son propre
                // « Chargement… » (2026-11-24 — le message de la card #1047 s'effaçait aussitôt).
                if (!statusEl || statusEl.textContent === LOADING) {
                    status(ctx.canEdit ? '' : 'Lecture seule', ctx.canEdit ? '' : 'readonly');
                } else if (!ctx.canEdit) {
                    status(statusEl.textContent + ' — lecture seule', statusEl.dataset.kind);
                }
                emit('change', state.value);
                followAuthors();
                holdLock();
            })
            .catch(function (e) { status('Chargement impossible : ' + e.message, 'error'); });

        return ctx;
    }

    global.WamaSurface = { registerBrick: registerBrick, mount: mount, view: view, keptSources: keptSources,
                           readAnswer: readAnswer };
})(window);
