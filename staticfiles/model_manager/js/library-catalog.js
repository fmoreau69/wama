/**
 * WAMA — la page des LIBRAIRIES : la fiche de la librairie cliquée et ses gestes, dans le volet droit
 * (décision de Fabien, 2026-11-07, `WAMA_VOLETS §2` point 2 : « les librairies reçoivent la fiche
 * des modèles, plus des actions »).
 *
 * Fiche = les champs du registre servis par la vue (`library_catalog`, `library-details`), rendus par
 * la brique déclarative `WamaDetails` d'après le schéma ci-dessous — la forme de la fiche d'un
 * modèle. Gestes = ceux de la ligne de commande (`install_library` / `uninstall_library`), demandés
 * par `api_library_action` → `model_installer.request_library_action`, le corps que l'outil de
 * l'assistant appelle aussi ; la tâche est suivie par le Poller commun jusqu'à son issue, et reprise
 * à la sélection (un F5 n'efface rien : l'état vit au cache du serveur).
 *
 * La grille déclare : data-action-url, data-state-url, data-can-plan, data-can-install.
 */
(function (global) {
    'use strict';

    function esc(value) {
        if (global.WamaApp && global.WamaApp.escapeHtml) { return global.WamaApp.escapeHtml(value); }
        return String(value == null ? '' : value).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }

    /** Les pastilles de la fiche sont CELLES DE LA TUILE cliquée (installée / absente, dérive,
     *  allowlist, route), rendues par le gabarit : leurs libellés ne vivent qu'à un endroit. */
    function tileBadges(card) {
        var badges = card ? card.querySelectorAll('.wama-cat-badge') : [];
        return Array.prototype.map.call(badges, function (b) { return b.outerHTML; }).join(' ');
    }

    /** Le schéma de la fiche — ce qu'on montre d'une librairie, et dans quel ordre. */
    var DETAIL_SCHEMA = [
        { description: 'summary' },
        { section: 'Version', rows: [
            { k: 'Déclarée', field: 'declared_version' },
            { k: 'Installée (référence)', field: 'live_version' },
            { k: 'Spécificateur', field: 'pip_spec', code: true },
            { k: 'Python', field: 'requires_python' },
        ] },
        // Multi-venv (2026-12-06) : chaque environnement nommé, sa version mesurée et ce qu'il déclare.
        { section: 'Environnements', rows: [
            { k: 'Par environnement', get: function (f) {
                return (f.environments || []).map(function (e) {
                    return e.environment + ' : ' + (e.version || 'absente')
                        + (e.declared ? ' (déclarée ' + e.declared + ')' : '');
                }).join(' · ');
            } },
            // Une installation HORS INDEX (2026-12-08) : ce que la route n'installe pas, mesuré.
            { k: 'Installée hors index', get: function (f) {
                return (f.environments || []).filter(function (e) { return e.origin; }).map(function (e) {
                    return e.environment + ' : ' + e.origin;
                }).join(' · ');
            } },
        ] },
        // Les mises à jour relevées chaque semaine (`library_updates`) : la version, le verdict de la
        // simulation, et ce que « Chercher les contraintes » a mesuré.
        { section: 'Mise à jour proposée', rows: [
            { k: 'Version', get: function (f) {
                return (f.updates || []).map(function (u) {
                    return u.environment + ' : ' + u.from + ' → ' + u.to + (u.state ? ' (' + u.state + ')' : '');
                }).join(' · ');
            } },
            { k: 'Verdict', get: function (f) {
                return (f.updates || []).map(function (u) { return u.environment + ' : ' + u.note; }).join(' · ');
            } },
            { k: 'Contraintes cherchées', get: function (f) {
                return (f.updates || []).filter(function (u) { return u.settled; }).map(function (u) {
                    return u.environment + ' : ' + u.settled;
                }).join(' · ');
            } },
        ] },
        { section: 'Provenance', rows: [
            { k: 'Licence', field: 'license' },
            { k: 'Rôle', field: 'role' },
            { k: 'Monde', field: 'world' },
            { k: 'Auteur', field: 'author' },
            { k: 'Dépôt', field: 'repository' },
            { k: 'Clone épinglé', field: 'vendor', code: true },
        ] },
        { section: 'Installation', rows: [
            { k: 'Versions tenues', field: 'constraints_pip' },
            { k: 'Sans dépendances', get: function (f) { return f.no_deps ? 'oui (--no-deps)' : ''; } },
            { k: 'Dépendances', field: 'dependencies' },
        ] },
    ];

    /** Les gestes — `when` lit la fiche ET le droit du compte (`can`). `decide` tranche une mise à jour
     *  proposée par la décision de la supervision (`supervision.decide`, type `library_update`). */
    function actionSchema(can, run, decide) {
        return [
            // Les mises à jour relevées (2026-12-09, décision de Fabien : elles vivent aussi ici) : la
            // première qui entre seule se met à jour ; une proposée, quelle qu'elle soit, s'ignore.
            { label: 'Mettre à jour', icon: 'fas fa-arrow-up', cls: 'btn btn-sm btn-success',
              when: function (f) { return can.install && !!decide && applicableUpdates(f).length > 0; },
              onClick: function (f) { decide(f, applicableUpdates(f)[0], true); } },
            { label: 'Ignorer cette version', icon: 'fas fa-eye-slash', cls: 'btn btn-sm btn-outline-secondary',
              when: function (f) { return can.install && !!decide && (f.updates || []).length > 0; },
              onClick: function (f) { decide(f, f.updates[0], false); } },
            { label: 'Simuler l’installation', icon: 'fas fa-flask', cls: 'btn btn-sm btn-outline-info',
              when: function () { return can.plan; },
              onClick: function (f) { run(f, 'plan'); } },
            { label: 'Installer', icon: 'fas fa-download', cls: 'btn btn-sm btn-success',
              when: function (f) { return can.install && !f.live_version; },
              onClick: function (f) { run(f, 'install'); } },
            { label: 'Aligner sur la version déclarée', icon: 'fas fa-arrows-rotate', cls: 'btn btn-sm btn-warning',
              when: function (f) { return can.install && f.drift; },
              onClick: function (f) { run(f, 'install'); } },
            // Déclarée dans un environnement À PART qui ne la porte pas encore à cette version (2026-12-29) :
            // l'y installer le construit, ou le met à jour d'un bloc (`environment_builder`). Le bouton
            // « Installer » vise l'environnement où elle vit ; celui-ci, le premier autre qui l'attend.
            { label: 'Installer dans l’environnement à part', icon: 'fas fa-layer-group', cls: 'btn btn-sm btn-success',
              when: function (f) { return can.install && !!awaitingEnvironment(f); },
              onClick: function (f) { run(f, 'install', awaitingEnvironment(f)); } },
            // Déjà à la version déclarée : la RÉÉCRIRE, reconstruite sans le cache de pip — un module
            // compilé contre un autre numpy, des fichiers abîmés (2026-12-09, `install_library
            // --reinstall`). Les gardes de l'installation tiennent, rupture comprise.
            { label: 'Réinstaller (reconstruire)', icon: 'fas fa-hammer', cls: 'btn btn-sm btn-outline-warning',
              when: function (f) { return can.install && !!f.live_version && !f.drift && f.route === 'pip'; },
              onClick: function (f) { run(f, 'reinstall'); } },
            { label: 'Désinstaller', icon: 'fas fa-trash', cls: 'btn btn-sm btn-outline-danger',
              when: function (f) { return can.install && !!f.live_version && f.route === 'pip'; },
              onClick: function (f) { run(f, 'uninstall'); } },
            // Une mise à jour qui déplacerait des paquets : la mesure du rôle `librarian`, pour
            // l'environnement où elle est relevée (`library_updates.settle`) — un administrateur.
            { label: 'Chercher les contraintes (librarian)', icon: 'fas fa-book', cls: 'btn btn-sm btn-outline-warning',
              // Un geste à la fois par librairie (l'état vit sous sa clé) : la première relevée ; la
              // page se recharge à l'issue, et le bouton revient tant qu'il en reste une.
              when: function (f) { return can.install && movingUpdates(f).length > 0; },
              onClick: function (f) { run(f, 'settle', movingUpdates(f)[0].environment); } },
        ];
    }

    /** Le premier environnement à part où la librairie est déclarée sans y être à cette version ('' : aucun). */
    function awaitingEnvironment(f) {
        var waiting = (f.environments || []).filter(function (e) {
            return e.environment !== f.home && e.declared && e.declared.split('==')[1] !== e.version;
        });
        return waiting.length ? waiting[0].environment : '';
    }

    /** Les mises à jour relevées qui entrent seules (`library_updates.applicable`, lu par le serveur). */
    function applicableUpdates(f) {
        return (f.updates || []).filter(function (u) { return u.can_accept; });
    }

    /** Les mises à jour relevées dont la version déplacerait des paquets (verdict `moves`). */
    function movingUpdates(f) {
        return (f.updates || []).filter(function (u) { return u.verdict === 'moves'; });
    }

    var ACTION_LABELS = { plan: 'Simulation', install: 'Installation', reinstall: 'Réinstallation',
                          uninstall: 'Retrait',
                          settle: 'Contraintes de la mise à jour' };

    /** Ce qu'un état publié par la tâche dit, en HTML — le plan (ce que pip ferait), l'issue. */
    function stateHtml(s) {
        if (!s || !s.state) { return ''; }
        var what = ACTION_LABELS[s.action] || s.action || '';
        if (s.state === 'RUNNING') {
            return '<div class="text-info small"><i class="fas fa-spinner fa-spin me-1"></i>'
                + esc(what) + ' : ' + esc(s.status || 'en cours') + '</div>';
        }
        var ok = s.state === 'SUCCESS' && s.ok !== false;
        var plan = s.plan || {};
        var where = s.environment || plan.environment;
        var out = '<div class="small ' + (ok ? 'text-success' : 'text-danger') + '">'
            + esc(what) + (where ? ' (environnement « ' + esc(where) + ' »)' : '')
            + (ok ? ' terminée' : ' en échec') + (s.error ? ' : ' + esc(s.error) : '') + '</div>';
        // Le principal ne peut pas l'accueillir : l'environnement à part que la route a mesuré.
        if (s.environment_answer && s.environment_answer.note) {
            out += '<div class="small text-warning text-break">' + esc(s.environment_answer.note) + '</div>';
        }
        // Ce que la mesure des contraintes d'une mise à jour a dit (`library_updates.settle`).
        if (s.action === 'settle' && s.note) {
            out += '<div class="small text-break ' + (s.verdict === 'clean' ? 'text-success' : 'text-warning')
                + '">' + esc(s.note) + '</div>';
        }
        var sim = plan.simulation || {};
        if (s.action === 'plan') {
            if (plan.already_satisfied) {
                out += '<div class="small text-muted">Déjà à la version déclarée : rien à installer.</div>';
            }
            if (sim.ok === false) {
                out += '<div class="small text-danger text-break">Simulation impossible : ' + esc(sim.error || '') + '</div>';
            }
            (sim.retrogradations || []).forEach(function (r) {
                out += '<div class="small text-warning text-break">Déplacerait ' + esc(r.paquet) + ' : '
                    + esc(r.installee) + ' → ' + esc(r.deviendrait) + '</div>';
            });
        }
        // Ce que l'installation romprait, rien ne bougeant (`model_installer.simulated_ruptures`) :
        // dit au plan comme au refus d'une installation réelle.
        (plan.ruptures || []).forEach(function (r) {
            out += '<div class="small text-warning text-break">Romprait : ' + esc(r.distribution) + ' '
                + esc(r.version) + ' exige ' + esc(r.requirement) + ' (trouvé : '
                + esc(r.found || 'absent') + ')</div>';
        });
        // L'environnement à part construit, ou mis à jour d'un bloc : ce qui y change, ce que la demande
        // autorise en plus, et pourquoi elle est refusée (`environment_builder`).
        var whole = plan.update || plan.build;
        if (whole) {
            [['Refusé : ', whole.refusal ? [whole.refusal] : [], 'danger'],
             [plan.update ? 'Met à jour l’environnement : ' : 'Construit l’environnement : ', whole.moved, 'muted'],
             ['Autorise aussi : ', whole.granted, 'muted'],
             ['Ne fonctionnerait pas dans cet environnement : ',
              (whole.ruptures || []).map(function (r) { return r.distribution; })
                  .filter(function (d, i, all) { return all.indexOf(d) === i; }), 'warning']].forEach(function (line) {
                var items = (line[1] || []).map(function (m) {
                    return typeof m === 'string' ? m
                        : m.distribution + ' ' + (m.reference || 'absent') + ' → ' + m.environment;
                });
                if (items.length) {
                    out += '<div class="small text-' + line[2] + ' text-break">' + line[0]
                        + items.map(esc).join(', ') + '</div>';
                }
            });
        }
        if (s.action === 'plan') {
            if ((sim.would_install || []).length) {
                out += '<div class="small text-muted text-break">pip installerait : '
                    + (sim.would_install || []).map(esc).join(', ') + '</div>';
            }
        }
        var requirers = plan.requirers || {};
        var needed = (requirers.packages || []).concat(requirers.manifests || []);
        if (needed.length) {
            out += '<div class="small text-warning text-break">Encore requise par : ' + needed.map(esc).join(', ') + '</div>';
        }
        if (s.patches && s.patches.ok === false) {
            out += '<div class="small text-warning">Patches du venv non rejoués proprement.</div>';
        }
        return out;
    }

    function mount(grid, details) {
        var byKey = {};
        (details || []).forEach(function (f) { byKey[f.key] = f; });
        var can = { plan: grid.dataset.canPlan === '1', install: grid.dataset.canInstall === '1' };
        var current = null;
        var shown = {};          // dernier état connu, par clé
        var launched = {};       // clés dont le geste a été lancé depuis CETTE page

        function show(key) {
            var host = document.getElementById('libraryActionResult');
            if (host && key === current) { host.innerHTML = stateHtml(shown[key]); }
        }

        var poller = global.WamaApp && global.WamaApp.Poller ? new global.WamaApp.Poller({
            urlTemplate: function (key) { return grid.dataset.stateUrl + '?key=' + encodeURIComponent(key); },
            interval: 2000, immediate: true, maxFails: Infinity,
            onData: function (key, data) {
                var s = (data && data.state) || {};
                shown[key] = s;
                show(key);
                if (s.state === 'RUNNING') { return; }
                poller.stop(key);
                // Le venv a changé : les tuiles sont rendues par le serveur, la page se recharge —
                // pour un geste lancé ici seulement (pas sous les yeux de qui relit une issue ancienne).
                if (launched[key] && s.state === 'SUCCESS' && s.ok !== false && s.action !== 'plan') {
                    global.location.reload();
                }
                delete launched[key];
            },
        }) : null;

        function follow(key) { if (poller) { poller.start(key); } }

        function run(f, action, environment) {
            var token = global.WamaApp && global.WamaApp.csrfToken ? global.WamaApp.csrfToken() : '';
            shown[f.key] = { state: 'RUNNING', action: action, status: 'demande envoyée…' };
            show(f.key);
            fetch(grid.dataset.actionUrl, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token },
                body: JSON.stringify({ key: f.key, action: action, environment: environment || '' }),
            }).then(function (r) { return r.json(); }).then(function (data) {
                if (!data.success) {
                    shown[f.key] = { state: 'FAILURE', action: action, ok: false, error: data.error || 'refusé' };
                    show(f.key);
                    return;
                }
                launched[f.key] = true;
                follow(f.key);
            }).catch(function (e) {
                shown[f.key] = { state: 'FAILURE', action: action, ok: false, error: String(e) };
                show(f.key);
            });
        }

        /** « Mettre à jour » / « Ignorer cette version » : le même corps que la supervision
         *  (`common:api_supervision_decide`) — une mise à jour acceptée lance l'installation, suivie
         *  ici comme les autres gestes ; une version ignorée recharge la page. */
        function decide(f, u, accept) {
            var token = global.WamaApp && global.WamaApp.csrfToken ? global.WamaApp.csrfToken() : '';
            var body = new URLSearchParams({ kind: 'library_update', id: u.id, accept: accept ? '1' : '0' });
            shown[f.key] = { state: 'RUNNING', action: 'install', status: accept ? 'mise à jour demandée…' : 'version ignorée…' };
            show(f.key);
            fetch(grid.dataset.decideUrl, {
                method: 'POST', body: body,
                headers: { 'X-CSRFToken': token, 'Content-Type': 'application/x-www-form-urlencoded' },
            }).then(function (r) { return r.json(); }).then(function (data) {
                if (!data.done) {
                    shown[f.key] = { state: 'FAILURE', action: 'install', ok: false, error: data.reason || 'refusé' };
                    show(f.key);
                    return;
                }
                if (!accept) { global.location.reload(); return; }
                launched[f.key] = true;
                follow(f.key);
            }).catch(function (e) {
                shown[f.key] = { state: 'FAILURE', action: 'install', ok: false, error: String(e) };
                show(f.key);
            });
        }

        var schema = actionSchema(can, run, grid.dataset.decideUrl ? decide : null);
        global.WamaInspector.init({
            queueContainer: grid,
            cardSelector: '.wama-cat-card',
            highlightClass: 'wama-cat-active',
            itemLabel: function (key) { var f = byKey[key]; return f ? f.key : key; },
            renderItemActions: function (host, card) {
                var f = byKey[card.dataset.id];
                current = f ? f.key : null;
                if (host) {
                    host.innerHTML = f ? '<div class="wai-badges">' + tileBadges(card) + '</div>'
                                         + global.WamaDetails.renderSections(f, DETAIL_SCHEMA)
                                       : '<p class="text-muted small">Librairie inconnue.</p>';
                }
                var buttons = document.getElementById('libraryActionButtons');
                if (buttons && f) {
                    var r = global.WamaDetails.renderActions(f, schema);
                    buttons.innerHTML = r.html + '<div id="libraryActionResult" class="mt-2 w-100"></div>';
                    r.wire(buttons);
                    show(f.key);
                    // Une tâche lancée ailleurs (l'assistant, un autre onglet) ou avant un F5 : relue.
                    follow(f.key);
                }
            },
        });
    }

    function mountAll() {
        var grid = document.querySelector('[data-library-catalog]');
        var data = document.getElementById('library-details');
        if (!grid || !data || !global.WamaInspector || !global.WamaDetails) { return; }
        mount(grid, JSON.parse(data.textContent || '[]'));
        // `?library=<clé>` (le lien « Inspecter » de la supervision, 2026-12-08) : la fiche de cette
        // librairie s'ouvre, par le même clic que celui de la main.
        var asked = global.URLSearchParams ? new URLSearchParams(global.location.search).get('library') : '';
        var card = asked ? libraryCard(grid, asked) : null;
        if (card) {
            card.click();
            if (card.scrollIntoView) { card.scrollIntoView({ block: 'center' }); }
        }
    }

    /** La tuile de la librairie `key` dans la grille, ou null. */
    function libraryCard(grid, key) {
        var cards = grid.querySelectorAll('.wama-cat-card');
        for (var i = 0; i < cards.length; i++) {
            if (cards[i].dataset.id === key) { return cards[i]; }
        }
        return null;
    }

    if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', mountAll); }
    else { mountAll(); }

    global.WamaLibraryCatalog = { mount: mount, stateHtml: stateHtml, DETAIL_SCHEMA: DETAIL_SCHEMA,
                                  actionSchema: actionSchema, libraryCard: libraryCard };
})(window);
