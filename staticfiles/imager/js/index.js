/**
 * WAMA Imager - Main JavaScript
 * Handles image and video generation UI and interactions
 * Supports multi-modal generation: txt2img, file2img, describe2img, style2img, img2img, txt2vid, img2vid
 */

(function() {
    'use strict';

    const config = window.IMAGER_CONFIG;
    let progressInterval = null;
    let reloadedGenerations = new Set(); // Track generations that already triggered a reload

    // Initialize on page load
    // ── Volet droit — GÉNÉRÉ depuis le schéma (params.py, surface "panel") ────────────────
    // Remplace 257 lignes de champs écrits à la main. Les `dom_id` du schéma reprennent les
    // IDs LEGACY du volet (#model, #steps, #num_images, #panel_video_*), donc tout le JS qui
    // les lit continue de fonctionner inchangé — recette common/README.md §3.1.
    function renderRightPanel() {
        if (!window.WamaParams) {
            console.warn('[imager] WamaParams absent — volet droit NON rendu.');
            return;
        }
        [['imagePanelParams', window.IMAGER_IMAGE_SCHEMA, window.IMAGER_IMAGE_GROUPS,
          window.IMAGER_IMAGE_PANEL_VALUES],
         ['videoPanelParams', window.IMAGER_VIDEO_SCHEMA, window.IMAGER_VIDEO_GROUPS,
          window.IMAGER_VIDEO_PANEL_VALUES]
        ].forEach(function (spec) {
            var host = document.getElementById(spec[0]);
            if (!host || !spec[1]) return;
            WamaParams.render(host, spec[1], {
                context: 'panel',
                groups: spec[2] || [],
                values: spec[3] || {}
            });
        });

        // Select modèle : peuplé par WamaParams depuis le CATALOGUE (schéma `options_source:
        // "catalog"`, route F4b, 2026-09-29) avec la valeur du volet — plus de remplissage ici.
        // La TAILLE de l'image est au schéma (`width`/`height`, 2026-11-29) : son choix de taille
        // est la liaison commune `cap_from` de mode `sizes` — la zone greffée ici est retirée.
    }

    // ── Inspecteur CONTEXTUEL (brique commune) ───────────────────────────────────────────
    // DEUX instances, une par domaine : la file de l'imager est scopée par onglet, et chaque
    // domaine a son propre volet + son propre schéma. Contrat : reader.js:624.
    // Le mapping dom_id(panel) ⇄ name est fait par la brique (`panelKey`), donc rien à traduire
    // ici — c'est ce qui rend params.py suffisant.
    function initInspector() {
        if (!window.WamaInspector || !WamaInspector.initFromSchema) {
            console.warn('[imager] WamaInspector absent — volet non contextuel.');
            return;
        }
        [{ queue: 'generationsQueue', panel: 'imagePanelParams',
           schema: window.IMAGER_IMAGE_SCHEMA, label: 'image' },
         { queue: 'videoGenerationsQueue', panel: 'videoPanelParams',
           schema: window.IMAGER_VIDEO_SCHEMA, label: 'vidéo' }
        ].forEach(function (d) {
            const q = document.getElementById(d.queue);
            const ph = document.getElementById(d.panel);
            if (!q || !ph) return;
            WamaInspector.initFromSchema({
                queueContainer: q,
                // [data-id] EXIGÉ : la card mère de batch porte .imager-card SANS data-id
                // (même correctif que pour le Poller — sinon requêtes sur `undefined`).
                cardSelector: '.imager-card[data-id]',
                batchSelector: '.batch-group',
                panelContainer: ph,
                schema: d.schema || [],
                itemLabel: function (id) { return "la génération #" + id; },
                // ── Volet ACTIONS (2026-08-26) ───────────────────────────────────────
                // ⚠ L'imager ne déclarait AUCUN des deux callbacks : `fillActions` fait
                // `if (renderFn)`, donc `#inspectorActions` restait VIDE — sans erreur, sans
                // journal. Les boutons existaient pourtant des deux côtés (`.btn-group-actions`
                // dans `_generation_card.html:94`, hôte `_inspector_actions.html`) : il ne
                // manquait que le geste, qui est commun. Cf. « ce qui ne plante pas ne se
                // signale pas ».
                renderItemActions: function (host, card) {
                    WamaInspector.cloneActions(host, card.querySelector('.btn-group-actions'),
                        '<i class="fas fa-crosshairs text-info"></i> Actions — génération #' + card.dataset.id);
                },
                renderBatchActions: function (host, batchId) { WamaInspector.cloneBatchActions(host, batchId); },
                // Enregistrer l'élément ou le lot : l'envoi COMMUN de `initFromSchema` (2026-11-18)
                // — la lecture du volet, vers les routes que la file déclare ; la card redemandée.
            });
        });
    }

    document.addEventListener('DOMContentLoaded', function() {
        initializeEventListeners();
        // Onglets de domaine et barres de file : pièces communes (`_domain_tabs.html`,
        // `_global_progress.html`), qui démarrent seules (2026-11-01).
        renderRightPanel();
        initInspector();          // après renderRightPanel : le volet doit exister
        bindModelSampling();

        // Flag active processing for file manager (bg-warning = RUNNING status)
        if (document.querySelector('#generationsQueue .badge.bg-warning, #videoGenerationsQueue .badge.bg-warning')) {
            document.body.setAttribute('data-wama-processing', 'true');
        }
    });

    /**
     * Initialize all event listeners
     */
    function initializeEventListeners() {

        // ── Actions globales : barre d'outils COMMUNE de la file (_queue_toolbar) ────────
        // ▶ Démarrer tout et 🗑 Tout effacer des deux files (image + vidéo) : brique
        // `queue-actions.js` depuis le 2026-10-17 (URLs passées au partial) — les deux handlers
        // `startAllGenerations` / `clearAllGenerations` d'ici sont retirés ; ⬇ est le lien de la
        // brique `_download_button.html` (son clic local aussi). Le volet droit reste réservé
        // aux actions de SÉLECTION (_inspector_actions), comme dans reader.

        // 🗑 (image ET vidéo) : plus de handler ici — brique commune queue-actions.js, une seule
        // délégation pour les deux domaines depuis que la graphie est unifiée (2026-08-23).
        // La suite est déclarée par `onDeleted` ; le domaine s'y lit sur la card.






        // downloadAllBtn RETIRÉ avec les boutons globaux du volet : « Tout télécharger » vit
        // désormais dans la barre d'outils commune de chaque file (câblée plus haut).

        // ⬇ : plus de handler — le bouton est redevenu un LIEN (brique commune
        // `_download_button.html`, 2026-08-23). Naviguer en JS sur un `<button>` privait
        // l'utilisateur du clic-droit « Enregistrer sous » et du nouvel onglet, pour un geste
        // que le navigateur sait faire seul.


        // Reset options button
        const resetBtn = document.getElementById('resetOptions');
        if (resetBtn) {
            resetBtn.addEventListener('click', function() {
                // Modèle sur sa première option : le DIRE (`change`) — le choix de taille commun
                // (`cap_from` de mode `sizes`) se remplit alors pour ce modèle et pose sa taille.
                const modelSelect = document.getElementById('model');
                if (modelSelect) {
                    modelSelect.selectedIndex = 0;
                    modelSelect.dispatchEvent(new Event('change', { bubbles: true }));
                }

                // Reset num images
                const numImagesSelect = document.getElementById('num_images');
                if (numImagesSelect) numImagesSelect.value = '1';

                // Reset sliders

                // Reset seed
                const seedInput = document.getElementById('seed');
                if (seedInput) seedInput.value = '';

                // Reset de l'agrandissement de sortie (select commun `output_upscale`) : sur
                // « Aucun », dont la valeur est `none` depuis le 2026-11-25 (`OUTPUT_UPSCALE_CHOICES`).
                const upscaleSelect = document.getElementById('output_upscale');
                if (upscaleSelect) upscaleSelect.value = 'none';
            });
        }



        // ============ VIDEO TAB EVENT LISTENERS ============



        // 🗑 vidéo : fusionné avec l'image dans la brique commune (même endpoint, même geste) —
        // c'est le doublon que la graphie par domaine entretenait (2026-08-23).

        // ⬇ vidéo : fusionné avec l'image dans la brique commune (même endpoint, même geste).







        // Le ✨ « Traduire et enrichir » est celui de la brique `WamaPromptEnrich` (option
        // `trigger`, input_card.js et settings_modal.js) depuis le 2026-10-05 : le handler
        // délégué qui vivait ici recopiait son appel, sans le modèle visé (donc sans contrat).
    }



    /**
     * Prompt de l'UTILISATEUR pour un champ (et non l'enrichi affiché).
     * Invariant : en base, `prompt` = ce qu'il a tapé ; l'enrichi vit dans `prompt_processed`.
     * À la création on poste donc toujours l'original — le serveur ré-enrichit à l'ingestion
     * (même skill, même cache → immédiat), sinon un clic sur ✨ avant l'ajout écraserait
     * définitivement le prompt d'origine par sa version enrichie.
     */
    function promptOf(field) {
        const c = window.WamaPromptEnrich && WamaPromptEnrich.get(field);
        return c ? c.snapshot().original : field.value;
    }




    /**
     * Delete a specific generation (image or video)
     */
    // 🗑 RÉSIDU de suppression — la brique commune (queue-actions.js) porte la confirmation, le
    // POST, le retrait de la card (dans l'une OU l'autre file : elle vise `.wama-card[data-id]`,
    // que les deux domaines portent) et le signal au gestionnaire de fichiers. Ne restent que
    // les deux compteurs d'onglet, qui comptent le DOM et doivent donc être relus APRÈS le
    // retrait. Portage 2026-08-23 : `deleteGeneration` a disparu avec ses deux handlers.
    WamaQueueActions.onDeleted(function () {
        updateQueueCount();
        updateVideoQueueCount();
    });

    // Barres de file : la pièce commune démarre seule, une par domaine (2026-11-01). Progression
    // PAR CARD : queue.js (WamaApp.Poller + refreshCard sur l'endpoint card_html).

    /**
     * Update image queue count badge (titre de la file ; l'onglet compte par sa barre de file)
     */
    function updateQueueCount() {
        const count = document.querySelectorAll('#generationsQueue [data-id]').length;
        const badge = document.getElementById('queueCount');
        if (badge) badge.textContent = count;
    }

    /**
     * Update video queue count badge
     */
    function updateVideoQueueCount() {
        const count = document.querySelectorAll('#videoGenerationsQueue [data-id]').length;
        const badge = document.getElementById('videoQueueCountInner');
        if (badge) badge.textContent = count;
    }

    /**
     * Show notification (Bootstrap toast or alert)
     */



    /**
     * Pas et guidage RECOMMANDÉS du modèle, posés dans le volet quand l'UTILISATEUR change de
     * modèle (capacités `recommended_steps` / `_guidance`, lues par `api_model_resolutions`).
     * Seul reste de l'ancien `updateResolutionsForModel` : le choix de TAILLE est au schéma depuis
     * le 2026-11-29 (`cap_from` de mode `sizes`), avec ses préréglages, sa taille native et sa
     * taille fixe — la liste, les ★ et les champs cachés tenus ici sont retirés.
     * ⚠ Un geste seulement (`isTrusted`) — deux dégâts mesurés le 2026-08-07 : sélectionner une
     * card dans l'inspecteur posait son `model` puis dispatchait `change`, et la réponse effaçait
     * ses pas ; le chargement de la page écrasait les réglages retenus de l'utilisateur.
     */
    function bindModelSampling() {
        const modelSelect = document.getElementById('model');
        if (!modelSelect || !config.urls.modelResolutions) return;
        modelSelect.addEventListener('change', function (e) {
            if (!(e && e.isTrusted === true)) return;
            fetch(config.urls.modelResolutions + '?model=' + encodeURIComponent(this.value))
                .then(function (r) { return r.ok ? r.json() : {}; })
                .then(function (data) {
                    [['guidance_scale', data.default_guidance_scale], ['steps', data.default_steps]]
                        .forEach(function (pair) {
                            const el = document.getElementById(pair[0]);
                            if (el && pair[1] !== undefined && pair[1] !== null) {
                                el.value = pair[1];
                                el.dispatchEvent(new Event('input', { bubbles: true }));
                            }
                        });
                })
                .catch(function (error) { console.warn('[imager] pas et guidage du modèle :', error); });
        });
    }


})();
