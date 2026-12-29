/**
 * WAMA Media Library — JS (Phase 2)
 * Search, pagination, preview modal, inline edit, badges.
 */

(function () {
    'use strict';

    // ── Config ────────────────────────────────────────────────────────────────

    // Les tables DÉRIVENT de la déclaration des natures servie par la page (`NATURES`,
    // natures.py). Elles étaient recopiées ici en dur — et aucune n'avait `object3d`. Les formats
    // admis (et leur libellé) sont lus par la card d'ajout commune (`library-add.js`) depuis le
    // 2026-09-30 ; ne reste ici que l'icône.
    const natures = (typeof NATURES === 'object' && NATURES) || {};
    const TYPE_ICONS = {};
    Object.keys(natures).forEach(function (t) {
        TYPE_ICONS[t]  = natures[t].icon || 'fa-file';
    });
    // Types qui utilisent un player audio — AUDIO_TYPES vient du script global de la page
    // (TYPE_GROUPS['audio'] côté serveur, media_library/models.py — source unique, plus de
    // liste dupliquée ici depuis 2026-07-09).

    // L'adresse d'UN asset : le gabarit la rend pour l'identifiant 0, la page y met le sien. Jusqu'au
    // 2026-12-27 elle était recomposée à moitié : « Modifier » et « Supprimer » répondaient 404.
    const assetUrl = (address, id) => address.replace('/0/', `/${id}/`);

    // ── State ─────────────────────────────────────────────────────────────────

    let currentType          = document.querySelector('#assetTypeTabs .nav-link.active')?.dataset.type || 'voice';
    let currentPage          = 1;
    let hasMore              = false;
    let editingAsset         = null;
    let currentAssets        = [];   // assets visibles dans la grille (pour navigation)
    let currentSearchResults = [];   // résultats de recherche provider (pour navigation)

    // ── DOM ───────────────────────────────────────────────────────────────────

    const assetGrid       = document.getElementById('assetGrid');
    const loadMoreBtn     = document.getElementById('loadMoreBtn');
    // BARRE COMMUNE (`wama-filter-bar.js`, mode `remote`, 2026-10-01) : recherche, filtres, tri et
    // compteur. Elle dit QUOI charger (`wama:filter-change`) ; la grille reste chargée ici, page par
    // page. Elle remplace le champ de recherche propre à la page.
    const filterHost      = document.getElementById('mlFilterBar');
    function filterBar() {
        const el = filterHost && filterHost.querySelector('[data-wama-filter-bar]');
        if (!el || !window.WamaFilterBar) return null;
        let bar = WamaFilterBar.get(el);
        if (!bar && el.getAttribute('data-monte') !== '1') {    // montage pas encore passé
            el.setAttribute('data-monte', '1');
            bar = WamaFilterBar.init({ bar: el });
        }
        return bar;
    }
    // Les filtres d'ATTRIBUTS portent leur nature (`data-f-nature`) : seuls ceux de l'onglet ouvert
    // se montrent, et un filtre masqué revient à « Tous » — il ne doit rien restreindre en silence.
    function syncFacetsWithTab() {
        if (!filterHost) return;
        filterHost.querySelectorAll('[data-f-nature]').forEach(col => {
            col.hidden = col.dataset.fNature !== currentType;
            if (col.hidden) col.querySelectorAll('select').forEach(s => { s.value = 'all'; });
        });
    }
    function searchFor(text) {
        const bar = filterBar();
        if (bar) bar.setSearch(text);          // la barre annonce, la grille se recharge
    }
    // Card d'ajout COMMUNE (`common/_new_item_card_library.html`, 2026-09-30) : elle remplace la zone
    // « Ajouter » propre à la page. La nature est celle de l'onglet ouvert.
    const newItemWrap     = document.getElementById('mlNewItemWrap');

    // NB : la prévisualisation passe par le composant commun
    // (window.showPreviewModalWithNav) — pas de modal local.
    // Reparenter le modal directement sous <body> : évite qu'un ancêtre à contexte d'empilement
    // (transform/filter/position du layout sombre) ne « grise » le modal sous son backdrop.
    const _editModalEl = document.getElementById('editModal');
    if (_editModalEl && _editModalEl.parentElement !== document.body) {
        document.body.appendChild(_editModalEl);
    }
    const editModal        = new bootstrap.Modal(_editModalEl);

    // ── Toast ─────────────────────────────────────────────────────────────────

    function toast(msg, type = 'success') {
        const el   = document.getElementById('mlToast');
        const body = document.getElementById('mlToastBody');
        if (!el || !body) return;
        body.textContent = msg;
        el.className = `toast align-items-center text-white border-0 bg-${type === 'success' ? 'success' : 'danger'}`;
        bootstrap.Toast.getOrCreateInstance(el, { delay: 3000 }).show();
    }

    // ── Badges de comptage ────────────────────────────────────────────────────

    async function loadCounts() {
        try {
            // `scope=visible` : la PAGE médiathèque montre aussi ce qui m'est partagé. Le
            // sélecteur de médias des apps, lui, ne passe rien et reste sur « les miens ».
            const data = await (await fetch(`${ML_URLS.counts}?scope=visible`)).json();
            Object.entries(data.counts || {}).forEach(([type, n]) => {
                const badge = document.getElementById(`badge-${type}`);
                if (badge) badge.textContent = n || '0';
            });
        } catch (_) {}
    }

    // ── Panels ────────────────────────────────────────────────────────────────

    const searchPanel   = document.getElementById('searchPanel');
    const keywordsPanel = document.getElementById('keywordsPanel');
    const unusedPanel   = document.getElementById('unusedPanel');
    let _kwBrick = null;

    // UN panneau visible à la fois : la grille (avec sa barre et sa card d'ajout), les fournisseurs,
    // les mots-clés ou les fichiers inutilisés.
    function showPanel(which) {
        const grid = which === 'library';
        filterHost.style.display = grid ? '' : 'none';
        newItemWrap.style.display = grid ? '' : 'none';
        document.getElementById('assetGrid').style.display = grid ? '' : 'none';
        document.getElementById('loadMoreBtn').parentElement.style.display = grid ? '' : 'none';
        searchPanel.style.display = which === 'search' ? 'block' : 'none';
        if (keywordsPanel) keywordsPanel.style.display = which === 'keywords' ? 'block' : 'none';
        if (unusedPanel) unusedPanel.style.display = which === 'unused' ? 'block' : 'none';
    }

    function showLibraryMode() { showPanel('library'); }

    function showSearchMode() {
        showPanel('search');
        loadProviderButtons();
    }

    function showKeywordsMode() {
        showPanel('keywords');
        // Mode gestion : pas de prompt cible — seuls l'ajout/suppression de mots-clés perso comptent.
        if (window.WamaPromptChips && !_kwBrick) {
            _kwBrick = WamaPromptChips.init({
                container: '#keywordsManager', manage: true,
                onCount: function (n) {
                    var b = document.getElementById('badge-keywords');
                    if (b) b.textContent = n;
                },
            });
        }
    }

    // ── Onglets ───────────────────────────────────────────────────────────────

    document.querySelectorAll('#assetTypeTabs .nav-link').forEach(tab => {
        tab.addEventListener('click', e => {
            e.preventDefault();
            if (tab.dataset.type === currentType) return;
            document.querySelectorAll('#assetTypeTabs .nav-link').forEach(t => t.classList.remove('active'));
            tab.classList.add('active');
            currentType = tab.dataset.type;

            if (currentType === 'search') {
                showSearchMode();
            } else if (currentType === 'keywords') {
                showKeywordsMode();
            } else if (currentType === 'unused') {
                showUnusedMode();
            } else {
                showLibraryMode();
                describeNewItemCard();
                syncFacetsWithTab();
                // La recherche repart à vide ; la barre l'annonce, et c'est ce qui recharge la
                // grille (un seul chemin de chargement).
                searchFor('');
            }
        });
    });

    // ── FICHIERS INUTILISÉS (2026-10-01, décision de Fabien) ─────────────────────────────
    // Les fichiers qu'une card retirée a laissés et que plus rien n'utilise. On les supprime un par
    // un ou par sélection ; le serveur REVÉRIFIE chacun (repris par une card entre-temps → gardé).
    // ⚠ Chemin écrit en clair, comme `released-files.js` : un `{% url %}` vers une route neuve
    // ferait tomber cette page en 500 tant que le serveur n'a pas été relancé (gabarit lu à chaud).
    const UNUSED_API = '/common/api/released-files/';
    const unusedList = document.getElementById('unusedList');
    const unusedAll = document.getElementById('unusedSelectAll');
    const unusedDeleteBtn = document.getElementById('unusedDeleteSelected');
    const unusedRenewBtn = document.getElementById('unusedRenewSelected');
    const unusedRetention = document.getElementById('unusedRetention');
    let unusedDays = 0;           // durée de conservation de l'utilisateur ; 0 = infinie
    const unusedSummary = document.getElementById('unusedSummary');

    function showUnusedMode() {
        showPanel('unused');
        loadUnused();
    }

    function selectedUnused() {
        return [...unusedList.querySelectorAll('input[data-unused-id]:checked')].map(c => c.dataset.unusedId);
    }

    function refreshUnusedSelection() {
        const all = unusedList.querySelectorAll('input[data-unused-id]');
        const n = selectedUnused().length;
        unusedDeleteBtn.disabled = !n;
        unusedDeleteBtn.innerHTML = `<i class="fas fa-trash me-1"></i>Supprimer la sélection${n ? ` (${n})` : ''}`;
        unusedRenewBtn.hidden = !unusedDays;
        unusedRenewBtn.disabled = !n;
        unusedRenewBtn.innerHTML = `<i class="fas fa-clock-rotate-left me-1"></i>Garder la sélection${n ? ` (${n})` : ''}`;
        unusedAll.checked = !!all.length && n === all.length;
        unusedAll.indeterminate = n > 0 && n < all.length;
    }

    async function loadUnused() {
        unusedList.innerHTML = '<div class="text-center py-4" style="color:#c8c8d8;"><i class="fas fa-spinner fa-spin me-1"></i>Chargement…</div>';
        let data = { files: [], total_size: 0 };
        try { data = await (await fetch(UNUSED_API + 'all/')).json(); } catch (_) {}
        const files = data.files || [];
        // Rétention FINIE : la durée choisie s'applique aussi à ces fichiers — on le DIT, avec la
        // date de chacun, et « Garder » leur redonne la durée (décision de Fabien, 2026-10-01).
        unusedDays = data.retention_days || 0;
        unusedRetention.hidden = false;
        unusedRetention.innerHTML = unusedDays
            ? `<i class="fas fa-clock me-1"></i>Votre durée de conservation est de ${unusedDays} jours : un fichier inutilisé est supprimé à son terme (annoncé avant). « Garder » lui redonne ${unusedDays} jours — la durée se règle dans <a href="/accounts/profile/" class="link-body-emphasis">votre profil</a>.`
            : `<i class="fas fa-infinity me-1"></i>Sans durée de conservation, rien n'est supprimé sans vous.`;
        const badge = document.getElementById('badge-unused');
        if (badge) badge.textContent = files.length;
        const size = window.WamaApp ? WamaApp.formatSize(data.total_size) : `${data.total_size} o`;
        unusedSummary.textContent = files.length ? `${files.length} fichier(s) · ${size}` : '';
        if (!files.length) {
            unusedList.innerHTML = `<div class="text-center py-5" style="color:#c8c8d8;">
                <i class="fas fa-circle-check fa-2x mb-2 d-block" style="color:#20c997;"></i>
                Aucun fichier inutilisé.</div>`;
            refreshUnusedSelection();
            return;
        }
        unusedList.innerHTML = files.map(f => `
            <div class="d-flex align-items-center gap-3 py-2 px-2 border-bottom" style="border-color:#2a2a3e !important;" data-unused-row="${f.id}">
                <input class="form-check-input mt-0" type="checkbox" data-unused-id="${f.id}" aria-label="Sélectionner ${esc(f.name)}">
                <div class="flex-grow-1 text-truncate">
                    <a href="/filemanager/api/download/${encodeURI(f.path)}" class="text-body-emphasis" title="${esc(f.path)}">${esc(f.name)}</a>
                    <div class="small text-truncate" style="color:#a8a8c0;">inutilisé depuis ${f.unused_days} jour(s)${f.origin_label ? ` · ${esc(f.origin_label)}` : ''}${f.deletes_on ? ` · <span style="color:#ffd27a;">supprimé le ${new Date(f.deletes_on).toLocaleDateString('fr-FR')}</span>` : ''}</div>
                </div>
                <span class="small text-nowrap" style="color:#c8c8d8;">${window.WamaApp ? WamaApp.formatSize(f.size) : f.size}</span>
                ${f.deletes_on ? `<button type="button" class="btn btn-sm btn-outline-emphasis" data-unused-renew="${f.id}" title="Garder : ${unusedDays} jours de plus">
                    <i class="fas fa-clock-rotate-left"></i></button>` : ''}
                <button type="button" class="btn btn-sm btn-outline-danger" data-unused-delete="${f.id}" title="Supprimer ce fichier">
                    <i class="fas fa-trash"></i></button>
            </div>`).join('');
        refreshUnusedSelection();
    }

    async function deleteUnused(ids, label) {
        if (!ids.length) return;
        const ok = window.WamaApp && WamaApp.ask
            ? (await WamaApp.ask({ text: label, okLabel: 'Supprimer' })).ok
            : window.confirm(label);
        if (!ok) return;
        const fd = new FormData();
        ids.forEach(id => fd.append('ids', id));
        try {
            const res = await (await fetch(UNUSED_API + 'delete/', { method: 'POST', body: fd,
                headers: { 'X-CSRFToken': CSRF_TOKEN } })).json();
            const n = (res.deleted || []).length, kept = (res.kept || []).length;
            toast(`${n} fichier(s) supprimé(s)` + (kept ? ` ; ${kept} gardé(s) — repris par une card` : ''));
            if (window.WamaFM && WamaFM.deleted) WamaFM.deleted();
        } catch (_) {
            toast('Suppression impossible', 'error');
        }
        loadUnused();
    }

    async function renewUnused(ids) {
        if (!ids.length) return;
        const fd = new FormData();
        ids.forEach(id => fd.append('ids', id));
        try {
            await fetch(UNUSED_API + 'renew/', { method: 'POST', body: fd, headers: { 'X-CSRFToken': CSRF_TOKEN } });
            toast(`${ids.length} fichier(s) gardé(s) ${unusedDays} jours de plus`);
        } catch (_) {
            toast('Impossible de garder ces fichiers', 'error');
        }
        loadUnused();
    }

    if (unusedList) {
        unusedList.addEventListener('change', e => { if (e.target.matches('[data-unused-id]')) refreshUnusedSelection(); });
        unusedList.addEventListener('click', e => {
            const btn = e.target.closest('[data-unused-delete]');
            if (btn) deleteUnused([btn.dataset.unusedDelete], 'Supprimer ce fichier ? Cette action est définitive.');
            const keep = e.target.closest('[data-unused-renew]');
            if (keep) renewUnused([keep.dataset.unusedRenew]);
        });
        unusedRenewBtn.addEventListener('click', () => renewUnused(selectedUnused()));
        unusedAll.addEventListener('change', () => {
            unusedList.querySelectorAll('input[data-unused-id]').forEach(c => { c.checked = unusedAll.checked; });
            refreshUnusedSelection();
        });
        unusedDeleteBtn.addEventListener('click', () => {
            const ids = selectedUnused();
            deleteUnused(ids, `Supprimer ${ids.length} fichier(s) ? Cette action est définitive.`);
        });
    }

    // Init : si l'onglet actif est 'search' / 'keywords' / 'unused', afficher le bon panneau
    if (currentType === 'search') {
        showSearchMode();
    } else if (currentType === 'keywords') {
        showKeywordsMode();
    } else if (currentType === 'unused') {
        showUnusedMode();
    }

    // ── Recherche, filtres, tri : la barre commune annonce, la grille recharge ──────────

    if (filterHost) {
        filterHost.addEventListener('wama:filter-change', () => { resetGrid(); loadAssets(true); });
    }

    // ── Chargement des assets ─────────────────────────────────────────────────

    function resetGrid() {
        window.WamaMediaPreview?.closeQuick();      // un son lancé dans une card ne survit pas à sa card
        currentPage = 1;
        hasMore     = false;
        loadMoreBtn.style.display = 'none';
        assetGrid.innerHTML = '';
    }

    let loadTurn = 0;                  // une recherche plus récente (frappe, traduction) l'emporte

    async function loadAssets(showSpinner = false) {
        const turn = ++loadTurn;
        if (showSpinner) {
            assetGrid.innerHTML = `
                <div class="text-muted text-center w-100 py-5">
                    <i class="fas fa-spinner fa-spin fa-2x mb-2 d-block"></i>Chargement…
                </div>`;
        }

        const bar = filterBar();
        const asked = bar ? bar.state() : { q: '', facets: {}, sort: '' };
        const q = asked.q;
        const params = new URLSearchParams({ type: currentType, page: currentPage,
                                             scope: 'visible' });
        if (q) params.set('q', q);
        (asked.also || []).forEach(text => params.append('also', text));
        if (asked.sort) params.set('sort', asked.sort);
        // `origin` et `attr__<nature>__<attribut>` : les noms des filtres SONT les paramètres.
        Object.entries(asked.facets).forEach(([key, value]) => params.set(key, value));

        try {
            const [userResp, sysResp] = await Promise.all([
                fetch(`${ML_URLS.list}?${params}`),
                fetch(`${ML_URLS.systemList}?${params}`),
            ]);
            const userData = await userResp.json();
            const sysData  = await sysResp.json();
            if (turn !== loadTurn) return;

            const userAssets   = userData.assets || [];
            const systemAssets = sysData.assets  || [];
            const total        = (userData.total || 0) + (sysData.total || 0);

            hasMore = userData.has_more || sysData.has_more;
            loadMoreBtn.style.display = hasMore ? 'inline-block' : 'none';

            if (bar) bar.setCount(total > 0 ? `${total} asset${total > 1 ? 's' : ''}` : '');

            if (currentPage === 1) {
                assetGrid.innerHTML = '';
            } else {
                assetGrid.querySelector('.empty-state')?.remove();
            }

            if (currentPage === 1 && userAssets.length === 0 && systemAssets.length === 0) {
                assetGrid.innerHTML = `
                    <div class="text-muted text-center w-100 py-5 empty-state">
                        <i class="fas fa-inbox fa-2x mb-2 d-block"></i>
                        ${q ? `Aucun résultat pour "<strong>${esc(q)}</strong>"` : 'Aucun asset. Utilisez le bouton + pour en ajouter.'}
                    </div>`;
                return;
            }

            // Assets système en premier (seulement page 1)
            if (currentPage === 1) {
                systemAssets.forEach(a => assetGrid.appendChild(buildCard(a, true)));
                currentAssets = [...systemAssets, ...userAssets];
            } else {
                currentAssets = [...currentAssets, ...userAssets];
            }
            userAssets.forEach(a => assetGrid.appendChild(buildCard(a, false)));

        } catch (err) {
            assetGrid.innerHTML = `<div class="text-danger p-3">Erreur : ${err.message}</div>`;
        }
    }

    // ── Load more ─────────────────────────────────────────────────────────────

    loadMoreBtn.addEventListener('click', () => {
        currentPage++;
        loadAssets(false);
    });

    // ── Menu contextuel (clic droit) — brique COMMUNE `WamaCardMenu` (2026-09-29) ────────────
    // Demande de Fabien : la médiathèque a son menu contextuel, comme les files et l'arbre de
    // fichiers. Ses entrées sont les boutons de la rangée de la card (aperçu, modifier, partager,
    // supprimer, télécharger — selon ce que la card offre à CE visiteur), lus par la brique : un
    // asset système ou partagé n'offre donc que ce qu'il permet. Délégué sur la grille : les cards
    // sont reconstruites à chaque chargement.
    assetGrid.addEventListener('contextmenu', e => {
        const card = e.target.closest('.asset-card');
        if (!card || !window.WamaCardMenu) return;
        const entries = WamaCardMenu.entreesCompletes(card, [card]);
        if (!entries.length) return;
        e.preventDefault();
        const name = card.querySelector('.asset-name');
        WamaCardMenu.ouvrir(e.clientX, e.clientY, entries, name ? name.textContent : '');
    });

    // ── Attributs de nature, en clair ─────────────────────────────────────────

    /** Les attributs DÉCLARÉS que cet asset porte, libellés — `[{label, value}]`.
     *
     *  L'ordre est celui de la DÉCLARATION (natures.py), pas celui du JSON stocké : deux voix
     *  doivent se lire dans le même ordre. Une clé non déclarée est ignorée ici — elle est
     *  conservée en base (`normalize_attributes` ne perd rien), mais l'afficher sans savoir
     *  la nommer ferait un libellé brut au milieu de libellés soignés. */
    function assetAttributes(asset) {
        const declared = (natures[asset.asset_type || currentType] || {}).attributes || {};
        const held = asset.attributes || {};
        return Object.keys(declared).filter(function (key) {
            return held[key] !== undefined && held[key] !== null && held[key] !== '';
        }).map(function (key) {
            const spec = declared[key];
            const value = held[key];
            return { label: spec.label || key,
                     value: [].concat(value).map(v => (spec.labels && spec.labels[v]) || String(v)).join(', ') };
        });
    }

    function describeAttributes(asset) {
        const parts = assetAttributes(asset).map(function (a) {
            return `<span class="asset-attr" title="${esc(a.label)}">${esc(a.value)}</span>`;
        });
        return parts.length ? `<div class="asset-attrs">${parts.join('')}</div>` : '';
    }

    // ── Construction d'une carte ──────────────────────────────────────────────

    function buildCard(asset, isSystem) {
        const card = document.createElement('div');
        // `wama-reveal-host` : ses actions apparaissent au survol, toujours au doigt (wama-touch.css).
        card.className = `asset-card wama-reveal-host${isSystem ? ' system-asset' : ''}`;
        card.dataset.id = asset.id;

        // Preview — la vignette COMMUNE (`WamaMediaPreview.tileHtml`), décidée par le TYPE que le
        // serveur résout (`preview_mime`), plus par la nature de l'onglet : un avatar qui n'est
        // pas une image ne s'affiche plus en image cassée, une vidéo montre sa 1ʳᵉ image.
        // L'icône de repli reste celle de la NATURE (voix, bruitage…), plus parlante que la famille.
        const isAudio = AUDIO_TYPES.includes(currentType) && asset.file_url;
        const tile = { url: asset.file_url || '', mime_type: isAudio ? '' : assetToPreviewData(asset).mime_type };
        const tileOpts = { alt: asset.name || '', icon: TYPE_ICONS[currentType] || 'fa-file',
                           iconClass: 'asset-preview-icon' };
        if (/^video\//.test(tile.mime_type)) tileOpts.className = 'asset-preview-video';
        else if (/^image\//.test(tile.mime_type)) tileOpts.className = 'asset-preview-img';
        // Un son, une vidéo, un objet 3D, un document s'ouvrent DANS la card (`quickPreview`, plus bas).
        const previewHtml = `<div class="asset-preview-wrap"${isAudio ? ' style="min-height:60px;"' : ''}>
                ${window.WamaMediaPreview && WamaMediaPreview.tileHtml
                    ? WamaMediaPreview.tileHtml(tile, tileOpts)
                    : `<i class="fas ${tileOpts.icon} asset-preview-icon"></i>`}
            </div>`;

        // Attributs déclarés par la NATURE (langue, âge, genre pour une voix ; bpm/tonalité pour
        // une musique ; format/rigged pour un objet 3D…). Ils étaient sérialisés depuis A′ et
        // affichés NULLE PART : la médiathèque stockait la taxonomie sans jamais la montrer, et
        // une voix s'y lisait `french/adult/male_adult_1_fr` quand le synthesizer, lui, disait
        // « Français — Adulte — Homme 1 ». Rendu GÉNÉRIQUE : rien ici ne connaît les voix, tout
        // vient de `natures_as_json()` — une nature qui déclare un attribut l'affiche.
        const attrsHtml = describeAttributes(asset);

        // Tags
        const tagsHtml = asset.tags
            ? asset.tags.split(',').map(t => t.trim()).filter(Boolean)
                .map(t => `<span class="asset-tag" data-tag="${esc(t)}">${esc(t)}</span>`).join('')
            : '';

        // Meta
        const metaParts = [];
        // Échappés : la licence est un texte LIBRE saisi par l'auteur, et un asset partagé
        // s'affiche chez ses destinataires (XSS stocké, audit de sécurité du 2026-11-06).
        if (asset.file_size)  metaParts.push(`<span title="Taille"><i class="fas fa-hdd me-1"></i>${esc(asset.file_size)}</span>`);
        if (asset.duration)   metaParts.push(`<span title="Durée"><i class="fas fa-clock me-1"></i>${esc(asset.duration)}</span>`);
        if (asset.license)    metaParts.push(`<span class="text-success" title="Licence"><i class="fas fa-balance-scale me-1"></i>${esc(asset.license)}</span>`);
        if (asset.created_at) metaParts.push(`<span title="Ajouté le">${esc(asset.created_at)}</span>`);

        // Actions overlay — la classe `btn-group-actions` est le CONTRAT de la rangée d'actions
        // commune : le menu contextuel (`WamaCardMenu.entreesCompletes`) en lit les entrées, comme
        // sur les cards de file. Aucune liste d'entrées n'est écrite pour la médiathèque.
        const actionsHtml = `
            <div class="card-actions-overlay btn-group-actions wama-reveal">
                ${asset.file_url ? `
                <button class="btn btn-sm btn-dark preview-btn" title="Aperçu" data-id="${asset.id}">
                    <i class="fas fa-expand"></i>
                </button>` : ''}
                ${!isSystem && asset.is_mine ? `
                <button class="btn btn-sm btn-dark edit-btn" title="Modifier" data-id="${asset.id}">
                    <i class="fas fa-pen"></i>
                </button>
                <button class="btn btn-sm btn-dark share-btn" title="Partager…" data-id="${asset.id}">
                    <i class="fas fa-share-nodes"></i>
                </button>
                <button class="btn btn-sm btn-dark delete-btn" title="Supprimer" data-id="${asset.id}">
                    <i class="fas fa-trash-alt text-danger"></i>
                </button>` : ''}
                ${asset.file_url ? `
                <a class="btn btn-sm btn-dark" href="${asset.file_url}" download title="Télécharger">
                    <i class="fas fa-download"></i>
                </a>` : ''}
            </div>`;

        // Un asset PARTAGÉ par quelqu'un d'autre se dit : sans cela, il serait indiscernable du
        // mien alors qu'il n'est ni modifiable ni supprimable (le serveur répondrait 404).
        const sharedHtml = (!isSystem && asset.is_mine === false)
            ? `<span class="asset-badge-system" title="Partagé avec vous — lecture seule">
                   <i class="fas fa-share-nodes me-1"></i>${esc(asset.owner || 'partagé')}</span>`
            : '';

        card.innerHTML = `
            ${isSystem ? '<span class="asset-badge-system"><i class="fas fa-lock me-1"></i>intégré</span>' : ''}
            ${sharedHtml}
            ${actionsHtml}
            ${previewHtml}
            <div class="asset-card-body">
                <div class="asset-name" data-id="${asset.id}">${esc(asset.name)}</div>
                ${asset.description ? `<div class="asset-meta text-truncate mt-1">${esc(asset.description)}</div>` : ''}
                ${attrsHtml}
                <div class="asset-meta">${metaParts.join(' · ')}</div>
                ${tagsHtml ? `<div class="asset-tags">${tagsHtml}</div>` : ''}
            </div>`;

        // Clic sur la zone preview → preview modal
        // Note : .asset-preview-video a pointer-events:none (couche GPU), on écoute le wrap parent
        const wrap = card.querySelector('.asset-preview-wrap');
        wrap.addEventListener('click', () => { if (!wrap.classList.contains('is-quick')) openPreview(asset); });
        window.WamaMediaPreview?.quickPreview(wrap, assetToPreviewData(asset));
        // Clic sur le nom → preview aussi
        card.querySelector('.asset-name')?.addEventListener('click', () => openPreview(asset));
        // Bouton preview
        card.querySelector('.preview-btn')?.addEventListener('click', () => openPreview(asset));
        // Edit
        card.querySelector('.edit-btn')?.addEventListener('click', () => openEdit(asset, card));
        // Delete
        card.querySelector('.delete-btn')?.addEventListener('click', () => deleteAsset(asset.id, card));
        // Partage — la MÊME route que les cards de file (`/common/api/partage/<surface>/…`).
        // `WamaShare.ouvrir` prend des coordonnées explicites : aucun contrat DOM à imiter, et
        // rien à réécrire ici (la modale, les portées offrables et le POST viennent du commun).
        card.querySelector('.share-btn')?.addEventListener('click', () => {
            if (window.WamaShare) {
                WamaShare.ouvrir('media_library', asset.id, asset.name, 'element');
            }
        });
        // Filtre par tag
        card.querySelectorAll('.asset-tag').forEach(tagEl => {
            tagEl.addEventListener('click', () => searchFor(tagEl.dataset.tag));
        });

        return card;
    }

    // ── Preview modal ─────────────────────────────────────────────────────────

    // Le type d'aperçu est celui que le SERVEUR résout (`preview_mime`,
    // `media_library/views.py::_preview_mime` : le type stocké, sinon celui du FICHIER), que la
    // fenêtre de sélection lit déjà. Tous les chemins de cette page le reçoivent (listes, envoi,
    // modification). Jusqu'au 2026-10-28 la page le devinait elle-même par la NATURE : toute image
    // en `image/jpeg`, toute vidéo en `video/mp4`, rien pour une partition ; et avant le 21/09 par
    // le NOM d'asset (« smoke-0802-desc-text » affichait « Preview not available »). Mesuré sur la
    // base le 28/10 avant de retirer cette règle : aucune famille d'aperçu ne change sur les 139
    // assets (2 avatars passent de `image/jpeg` à `image/png`, leur vrai type).
    function assetToPreviewData(asset) {
        return {
            url:        asset.file_url || '',
            name:       asset.name || '',
            mime_type:  asset.preview_mime || '',
            duration:   asset.duration || '',
            properties: asset.file_size || '',
        };
    }

    function searchResultToPreviewData(r) {
        // Note : base.py sérialise le download_url sous '_download_url' (préfixe _ = CDN public)
        let mime = '';
        let url  = '';
        if (r.asset_type === 'image' || r.asset_type === 'avatar') {
            mime = 'image/jpeg';
            url  = r.preview_url || '';
        } else if (AUDIO_TYPES.includes(r.asset_type)) {
            mime = 'audio/mpeg';
            url  = r.preview_url || r._download_url || '';
        } else if (r.asset_type === 'video') {
            // Préférer la vraie vidéo (meilleure UX) ; fallback vers thumbnail Vimeo
            if (r._download_url) {
                mime = 'video/mp4';
                url  = r._download_url;
            } else {
                mime = 'image/jpeg';
                url  = r.preview_url || '';
            }
        } else if (r.preview_url) {
            // Un objet 3D d'une médiathèque : son image, tant qu'il n'est pas importé.
            mime = 'image/jpeg';
            url  = r.preview_url;
        }
        return {
            url,
            name:       r.title || '',
            mime_type:  mime,
            duration:   window.WamaDurations.duration(r.duration),   // l'horloge commune (2026-11-19)
            properties: r.author || '',
        };
    }

    function openPreview(asset) {
        const idx = currentAssets.findIndex(a => a.id === asset.id);
        window.showPreviewModalWithNav(
            assetToPreviewData(asset),
            currentAssets.map(assetToPreviewData),
            idx >= 0 ? idx : 0
        );
    }

    // ── Edit modal ────────────────────────────────────────────────────────────

    function openEdit(asset, card) {
        editingAsset = { asset, card };
        document.getElementById('editAssetId').value = asset.id;
        document.getElementById('editName').value = asset.name;
        document.getElementById('editDescription').value = asset.description || '';
        document.getElementById('editTags').value = asset.tags || '';
        editModal.show();
    }

    document.getElementById('saveEditBtn').addEventListener('click', async () => {
        if (!editingAsset) return;
        const { asset, card } = editingAsset;
        const name  = document.getElementById('editName').value.trim();
        const desc  = document.getElementById('editDescription').value.trim();
        const tags  = document.getElementById('editTags').value.trim();

        if (!name) { document.getElementById('editName').focus(); return; }

        try {
            const resp = await fetch(assetUrl(ML_URLS.edit, asset.id), {
                method: 'POST',
                headers: { 'X-CSRFToken': CSRF_TOKEN, 'Content-Type': 'application/json' },
                body: JSON.stringify({ name, description: desc, tags }),
            });
            const data = await resp.json();
            if (resp.ok) {
                editModal.hide();
                toast('Modifications enregistrées');
                updateCard(card, data);
                editingAsset = null;
                loadCounts();
            } else {
                toast(data.error || 'Erreur', 'error');
            }
        } catch (_) {
            toast('Erreur réseau', 'error');
        }
    });

    function updateCard(card, asset) {
        const nameEl = card.querySelector('.asset-name');
        // Le nom entier au survol s'il est coupé : `WamaFullText` (base.html).
        if (nameEl) { nameEl.textContent = asset.name; }

        const descEl = card.querySelector('.asset-meta.text-truncate');
        if (descEl && asset.description) {
            descEl.textContent = asset.description;
            descEl.title = asset.description;
        }

        const tagsWrap = card.querySelector('.asset-tags');
        if (tagsWrap) {
            const tagsHtml = asset.tags
                ? asset.tags.split(',').map(t => t.trim()).filter(Boolean)
                    .map(t => `<span class="asset-tag" data-tag="${esc(t)}">${esc(t)}</span>`).join('')
                : '';
            tagsWrap.innerHTML = tagsHtml;
            tagsWrap.querySelectorAll('.asset-tag').forEach(tagEl => {
                tagEl.addEventListener('click', () => searchFor(tagEl.dataset.tag));
            });
        }
    }

    // ── Suppression ───────────────────────────────────────────────────────────

    // La confirmation commune (`WamaApp.confirmRemoval`), celle du gestionnaire de fichiers : elle dit
    // les documents du RAG et les éléments tirés de l'asset, cases décochées, et qu'un asset PARTAGÉ est
    // cédé à ceux qui l'ont reçu (2026-12-25, 2026-12-27).
    async function deleteAsset(id, card) {
        const question = 'Supprimer cet asset définitivement ?';
        const app = window.WamaApp;
        const answer = app && app.confirmRemoval ? await app.confirmRemoval(question, { asset: id })
                                                 : { ok: confirm(question) };
        if (!answer.ok) return;
        try {
            const resp = await fetch(assetUrl(ML_URLS.delete, id), {
                method: 'POST',
                headers: { 'X-CSRFToken': CSRF_TOKEN },
                body: new URLSearchParams(answer.drawn ? { drawn: '1' } : {}),
            });
            const data = await resp.json();
            if (resp.ok && data.deleted) {
                card.style.transition = 'opacity .25s';
                card.style.opacity = '0';
                setTimeout(() => {
                    card.remove();
                    if (assetGrid.querySelectorAll('.asset-card').length === 0) loadAssets(true);
                    loadCounts();
                }, 250);
                if (!data.relinquished) toast('Asset supprimé');
                if (app && app.settleRemoval) app.settleRemoval(answer, data);
            } else {
                toast(data.error || 'Erreur', 'error');
            }
        } catch (_) {
            toast('Erreur réseau', 'error');
        }
    }

    // ── Ajout : la card d'ajout COMMUNE (`WamaLibraryAdd`, 2026-09-30) ─────────
    // Le câblage (formats de la nature, `WamaImport` → `api_upload`, « Enregistrer » d'une nature
    // `recordable`) vivait ici ; il est passé dans `common/js/library-add.js` pour que la fenêtre
    // commune de sélection (`MediaPicker`) ajoute EXACTEMENT comme cette page. La page ne DÉCLARE
    // que la nature (l'onglet ouvert) et ce qu'il faut rafraîchir.
    const addRoot = document.querySelector('[data-library-add="ml"]');
    let libraryAdd = null;
    function describeNewItemCard() { if (libraryAdd) libraryAdd.refresh(); }
    if (addRoot && window.WamaLibraryAdd) {
        Promise.resolve(WamaLibraryAdd.wire({
            root:      addRoot,
            csrfToken: CSRF_TOKEN,
            toast:     toast,
            getType:   () => (natures[currentType] ? currentType : ''),
            getNature: key => natures[key],
            onAdded:   () => { resetGrid(); loadAssets(true); loadCounts(); },
        })).then(handle => { libraryAdd = handle; });
    } else {
        console.error('[media_library] library-add.js absent : la card d’ajout est inerte');
    }

    // ── Provider search ───────────────────────────────────────────────────────

    let currentProvider   = null;
    let providerSearch    = null;      // la recherche en cours : ses mots (tapé, traduit) et leurs pages
    let providerSearchTimer = null;
    let allProviders      = [];

    async function loadProviderButtons() {
        const container = document.getElementById('providerButtons');
        if (!container) return;
        if (allProviders.length > 0) { renderProviderButtons(); return; }

        try {
            const data = await (await fetch(ML_URLS.providers)).json();
            allProviders = data.providers || [];
            renderProviderButtons();
        } catch (_) {
            container.innerHTML = '<span class="text-danger small">Erreur chargement providers</span>';
        }
    }

    function renderProviderButtons() {
        const container  = document.getElementById('providerButtons');
        const typeSelect = document.getElementById('providerTypeSelect');
        const selType    = typeSelect ? typeSelect.value : '';

        const filtered = allProviders.filter(p =>
            !selType || (p.supported_types || []).includes(selType)
        );

        if (filtered.length === 0) {
            container.innerHTML = '<span class="text-muted small">Aucun provider pour ce type.</span>';
            currentProvider = null;
            return;
        }

        container.innerHTML = filtered.map(p => `
            <button class="provider-btn ${p.has_key ? 'ready' : ''} ${currentProvider === p.slug ? 'active' : ''}"
                    data-slug="${p.slug}" title="${esc(p.description)}">
                <span class="provider-dot"></span>
                ${esc(p.name)}
                ${!p.has_key && p.requires_api_key
                    ? '<i class="fas fa-key ms-1 text-warning" title="Clé API requise"></i>' : ''}
            </button>
        `).join('');

        container.querySelectorAll('.provider-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                currentProvider = btn.dataset.slug;
                renderProviderButtons();
            });
        });

        // Sélection auto du premier provider ready si aucun actif
        if (!currentProvider || !filtered.find(p => p.slug === currentProvider)) {
            const first = filtered.find(p => p.has_key) || filtered[0];
            if (first) {
                currentProvider = first.slug;
                renderProviderButtons();
            }
        }
    }

    // Quand le type change dans la recherche, recharger les providers filtrés
    document.getElementById('providerTypeSelect')?.addEventListener('change', () => {
        allProviders = [];  // force refresh
        currentProvider = null;
        loadProviderButtons();
        document.getElementById('searchResultGrid').innerHTML = '';
        document.getElementById('providerResultCount').textContent = '';
    });

    document.getElementById('providerSearchBtn')?.addEventListener('click', () => {
        runProviderSearch(true);
    });

    document.getElementById('providerSearchInput')?.addEventListener('keydown', e => {
        if (e.key === 'Enter') runProviderSearch(true);
    });

    document.getElementById('loadMoreSearchBtn')?.addEventListener('click', () => {
        runProviderSearch(false);
    });

    // Une banque ne cherche que les mots qu'on lui dit, et la plupart ne parlent qu'anglais (mesuré le 2026-12-29 :
    // « banc » ne rend rien chez Freesound, « bench » 311 sons). La requête tapée d'abord, puis sa traduction
    // (`WamaSearch.terms`), dont les résultats S'AJOUTENT, sans doublon ; chacune a ses pages.
    async function runProviderSearch(reset) {
        const q        = document.getElementById('providerSearchInput').value.trim();
        const grid     = document.getElementById('searchResultGrid');

        if (!currentProvider) { toast('Sélectionnez une source', 'error'); return; }
        if (!q) { document.getElementById('providerSearchInput').focus(); return; }

        if (reset) {
            window.WamaMediaPreview?.closeQuick();
            grid.innerHTML = '';
            document.getElementById('loadMoreSearchBtn').style.display = 'none';
            document.getElementById('providerResultCount').textContent = '';
            currentSearchResults = [];
            providerSearch = { q, provider: currentProvider, pending: 0,
                               type: document.getElementById('providerTypeSelect').value,
                               asks: [{ text: q, page: 0, more: true, total: 0, error: '' }] };
        }
        const search = providerSearch;
        if (!search) return;
        const asks = search.asks.filter(ask => ask.more).map(ask => askProvider(search, ask));
        if (reset) {
            search.pending++;
            asks.push(WamaSearch.terms(q).then(also => {
                search.pending--;
                const added = also.map(text => ({ text, page: 0, more: true, total: 0, error: '' }));
                search.asks.push(...added);
                sayProviderSearch(search);
                return Promise.all(added.map(ask => askProvider(search, ask)));
            }));
        }
        await Promise.all(asks);
    }

    /** La page suivante d'UN mot cherché, ajoutée à la grille. */
    async function askProvider(search, ask) {
        search.pending++;
        sayProviderSearch(search);
        try {
            const params = new URLSearchParams({ provider: search.provider, type: search.type, q: ask.text,
                                                 page: ask.page + 1 });
            const data = await (await fetch(`${ML_URLS.providerSearch}?${params}`)).json();
            if (search !== providerSearch) return;             // une recherche plus récente l'emporte
            ask.page++;
            ask.more  = !!data.has_more;
            ask.total = data.total || 0;
            ask.error = data.error || '';
            const known = new Set(currentSearchResults.map(r => String(r.provider_id)));
            const fresh = (data.results || []).filter(r => !known.has(String(r.provider_id)));
            currentSearchResults = [...currentSearchResults, ...fresh];
            const grid = document.getElementById('searchResultGrid');
            fresh.forEach(r => grid.appendChild(buildSearchCard(r)));
        } catch (err) {
            ask.more  = false;
            ask.error = `Erreur : ${err.message}`;
        } finally {
            search.pending--;
            if (search === providerSearch) sayProviderSearch(search);
        }
    }

    /** Où en est la recherche : en cours, rien trouvé, ou combien, et sous quels mots. */
    function sayProviderSearch(search) {
        if (search !== providerSearch) return;
        const grid = document.getElementById('searchResultGrid');
        grid.querySelector('.sr-state')?.remove();
        const error = search.asks.map(ask => ask.error).find(Boolean);
        if (!currentSearchResults.length) {
            const [icon, text] = search.pending ? ['fa-spinner fa-spin', 'Recherche en cours…']
                : error ? ['fa-triangle-exclamation', error]
                : ['fa-inbox', `Aucun résultat pour « ${search.asks.map(ask => ask.text).join(' », « ')} ».`];
            grid.insertAdjacentHTML('beforeend', `<div class="sr-state text-muted text-center w-100 py-5" style="grid-column:1/-1;">
                <i class="fas ${icon} fa-2x mb-2 d-block"></i>${esc(text)}</div>`);
        }
        document.getElementById('providerResultCount').textContent = search.asks.filter(ask => ask.total)
            .map((ask, i) => search.asks.length > 1 ? `${ask.text} : ${ask.total}`
                                                    : `${ask.total} résultat${ask.total > 1 ? 's' : ''}`).join(' · ');
        document.getElementById('loadMoreSearchBtn').style.display =
            currentSearchResults.length && !search.pending && search.asks.some(ask => ask.more) ? 'inline-block' : 'none';
    }

    function buildSearchCard(r) {
        const card = document.createElement('div');
        card.className = 'sr-card wama-reveal-host';

        // La vignette COMMUNE : l'image que la banque donne, sinon l'icône de la nature. Le son, la vidéo se lisent
        // dans la card (`quickPreview`) — le reste de ce que la visionneuse montre d'eux est inchangé.
        const picture = AUDIO_TYPES.includes(r.asset_type) ? '' : r.preview_url || '';
        const thumbHtml = `<div class="sr-thumb-wrap">${WamaMediaPreview.tileHtml(
            { url: picture, mime_type: picture ? 'image/jpeg' : '' },
            { className: 'sr-thumb', alt: r.title || '', icon: TYPE_ICONS[r.asset_type] || 'fa-file',
              iconBox: { className: 'sr-thumb-icon' } })}</div>`;

        const meta = [];
        if (r.author)   meta.push(esc(r.author));
        if (r.duration) meta.push(window.WamaDurations.duration(r.duration));
        if (r.width)    meta.push(`${r.width}×${r.height}`);

        card.innerHTML = `
            ${thumbHtml}
            <button class="btn btn-sm btn-primary sr-import-btn wama-reveal" title="Importer dans ma médiathèque">
                <i class="fas fa-plus"></i>
            </button>
            <div class="sr-body">
                <div class="sr-title">${esc(r.title)}</div>
                <div class="sr-meta">
                    ${r.license ? `<span class="sr-license">${esc(r.license)}</span> ` : ''}
                    ${meta.join(' · ')}
                </div>
            </div>`;

        card.querySelector('.sr-import-btn').addEventListener('click', () => importSearchResult(r, card));

        // Clic sur la carte (hors bouton import) → preview avec navigation
        // Toujours actif : on peut avoir un _download_url même sans preview_url (vidéos sans thumb)
        const hasPreview = r.preview_url || r._download_url;
        if (hasPreview) {
            card.style.cursor = 'pointer';
            WamaMediaPreview.quickPreview(card.querySelector('.sr-thumb-wrap'), searchResultToPreviewData(r));
            card.addEventListener('click', e => {
                if (e.target.closest('.sr-import-btn, .is-quick')) return;
                const idx = currentSearchResults.indexOf(r);
                window.showPreviewModalWithNav(
                    searchResultToPreviewData(r),
                    currentSearchResults.map(searchResultToPreviewData),
                    idx >= 0 ? idx : 0
                );
            });
        }

        return card;
    }

    async function importSearchResult(r, card) {
        const btn = card.querySelector('.sr-import-btn');
        btn.disabled = true;
        btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i>';

        try {
            const resp = await fetch(ML_URLS.providerDownload, {
                method:  'POST',
                headers: { 'X-CSRFToken': CSRF_TOKEN, 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    provider:      currentProvider,
                    provider_id:   r.provider_id,
                    title:         r.title,
                    asset_type:    r.asset_type,
                    license:       r.license,
                    author:        r.author,
                    tags:          r.tags,
                    source_url:    r.source_url,
                    _download_url: r._download_url,
                }),
            });
            const data = await resp.json();
            if (resp.ok && data.id) {
                btn.innerHTML = '<i class="fas fa-check"></i>';
                btn.className = 'btn btn-sm btn-success sr-import-btn wama-reveal';
                toast(`"${data.name}" importé dans votre médiathèque`);
                loadCounts();
            } else {
                btn.disabled = false;
                btn.innerHTML = '<i class="fas fa-plus"></i>';
                toast(data.error || 'Erreur import', 'error');
            }
        } catch (_) {
            btn.disabled = false;
            btn.innerHTML = '<i class="fas fa-plus"></i>';
            toast('Erreur réseau', 'error');
        }
    }

    // ── Utilitaires ───────────────────────────────────────────────────────────

    function esc(str) {
        return String(str ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    // ── Init ──────────────────────────────────────────────────────────────────

    loadCounts();
    syncFacetsWithTab();
    if (!['search', 'keywords', 'unused'].includes(currentType)) {
        loadAssets(true);
    }

})();
