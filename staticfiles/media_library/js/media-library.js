/**
 * WAMA — la MÉDIATHÈQUE : ce qui remplit la page de liste commune (`common/catalog_page.html`, 2026-12-30).
 *
 * Quatre listes, une seule forme. Le filtre « Nature » de la barre dit laquelle : les médias (d'une nature ou de
 * toutes), les mots-clés de prompt, les fichiers inutilisés, une banque de médias. La barre (mode `remote`) annonce ce
 * qui est demandé, `reload` va le chercher à sa source et le rend en tuiles (`.wama-cat-card`) dans la même grille. Le
 * clic, le clic droit, la fiche du volet : ceux de toute tuile (`wama-inspector.js`, `wama-card-menu.js`), lus sur sa
 * rangée de gestes.
 */
(function () {
    'use strict';

    const natures = (typeof NATURES === 'object' && NATURES) || {};
    const icons = Object.fromEntries(Object.keys(natures).map(key => [key, natures[key].icon || 'fa-file']));
    const LIBRARY = 'library';                       // toutes les natures, pour un filtre qui vaut pour chacune

    // L'adresse d'UN média : le gabarit la rend pour l'identifiant 0, la page y met le sien. Jusqu'au
    // 2026-12-27 elle était recomposée à moitié : « Modifier » et « Supprimer » répondaient 404.
    const assetUrl = (address, id) => address.replace('/0/', `/${id}/`);

    const grid  = document.getElementById('assetGrid');
    const barEl = document.querySelector('.wama-cat-wrap [data-wama-filter-bar]');
    const bar   = WamaFilterBar.get(barEl) || (barEl.setAttribute('data-monte', '1'), WamaFilterBar.init({ bar: barEl }));

    let list = '';                                   // la liste montrée : 'all', une nature, 'keywords', 'unused', 'search'
    let turn = 0;                                    // un chargement plus récent (frappe, traduction) l'emporte
    let shownMedia = [];                             // les médias de la grille, pour la navigation de l'aperçu

    // ── Aides ─────────────────────────────────────────────────────────────────

    const esc   = text => WamaApp.escapeHtml(text == null ? '' : String(text));
    const size  = bytes => WamaApp.formatSize(bytes);
    const toast = (message, type) => WamaApp.toast(message, type === 'error' ? 'danger' : type || 'success');
    const count = n => `${n} élément${n > 1 ? 's' : ''}`;

    function element(html) {
        const holder = document.createElement('div');
        holder.innerHTML = html.trim();
        return holder.firstElementChild;
    }
    function say(text, icon) {
        return element(`<div class="wama-cat-empty">${icon ? `<i class="fas ${icon} me-1"></i>` : ''}${text}</div>`);
    }
    const loading = () => say('Chargement…', 'fa-spinner fa-spin');

    function gesture(className, title, icon, attributes) {
        return `<button type="button" class="btn btn-sm btn-outline-secondary ${className}" title="${esc(title)}"
                        aria-label="${esc(title)}" ${attributes || ''}><i class="fas ${icon}"></i></button>`;
    }
    function moreButton(act) {
        const row = element('<div class="wama-cat-wide text-center"><button type="button" class="btn btn-outline-secondary btn-sm px-4">'
                            + '<i class="fas fa-chevron-down me-1"></i>Charger plus</button></div>');
        row.firstElementChild.addEventListener('click', () => { row.remove(); act(); });
        return row;
    }
    /** Le média d'une tuile : la vignette commune, le lecteur sur place de ce qui se joue, et la visionneuse au clic. */
    function dressMedia(tile, tileData, data, icon, open) {
        const host = tile.querySelector('.wama-cat-media');
        host.innerHTML = WamaMediaPreview.tileHtml(tileData, { alt: data.name || '', icon: icon });
        WamaMediaPreview.quickPreview(host, data);
        host.addEventListener('click', () => { if (!host.classList.contains('is-quick') && data.url) open(); });
    }
    /** Ce que la fiche du volet dira d'une tuile (`detailDeriveDe` lit ses `data-f-…`). */
    function tell(tile, facts) {
        Object.entries(facts).forEach(([label, value]) => {
            if (value) tile.setAttribute('data-f-' + label.replace(/[\s'"/>=]+/g, '-'), value);
        });
    }

    // ── Quelle liste, et ses filtres ──────────────────────────────────────────

    const isLibrary = key => key === 'all' || !!natures[key];

    /** Chaque filtre dit les listes où il a un sens (`data-f-nature`) : les autres se cachent et ne restreignent rien. */
    function syncFilters() {
        barEl.querySelectorAll('[data-f-nature]').forEach(col => {
            const held = col.dataset.fNature.split(' ');
            col.hidden = !(held.includes(list) || (held.includes(LIBRARY) && isLibrary(list)));
            if (col.hidden) col.querySelectorAll('select').forEach(s => { if (s.querySelector('[value="all"]')) s.value = 'all'; });
        });
        const sorter = barEl.querySelector('[data-f-role="sort"]');
        const column = sorter && (sorter.closest('[class*="col-"]') || sorter);
        if (column) column.hidden = !isLibrary(list);
    }

    const LOADERS = { keywords: showKeywords, unused: showUnused, search: showBank };

    function reload() {
        const wanted = bar.state().facets.type || 'all', changed = wanted !== list;
        list = wanted;
        if (changed) {
            syncFilters();
            if (libraryAdd) libraryAdd.refresh();
            unusedFiles = null;
            bankSearch = null;
            bankAsked = '';
        }
        WamaMediaPreview.closeQuick();               // un son lancé dans une tuile ne survit pas à sa tuile
        (LOADERS[list] || showLibrary)(bar.state(), ++turn);
    }
    barEl.addEventListener('wama:filter-change', reload);

    async function loadCounts() {
        try {
            const data = await (await fetch(`${ML_URLS.counts}?scope=visible`)).json();
            Object.entries(data.counts || {}).forEach(([key, n]) => setCount(key, n));
        } catch (_) { /* les compteurs restent ceux d'avant */ }
    }
    function setCount(key, n) {
        const badge = document.getElementById('badge-' + key);
        if (badge) badge.textContent = n || 0;
    }

    // ── Les médias ────────────────────────────────────────────────────────────

    function showLibrary(asked, mine) {
        shownMedia = [];
        grid.replaceChildren(loading());
        loadPage(asked, mine, 1);
    }

    async function loadPage(asked, mine, page) {
        // `scope=visible` : ce qui m'est partagé aussi ; `exact` : la nature, pas la catégorie du même nom.
        const params = new URLSearchParams({ page: page, scope: 'visible' });
        if (list !== 'all') { params.set('type', list); params.set('exact', '1'); }
        if (asked.q) params.set('q', asked.q);
        (asked.also || []).forEach(text => params.append('also', text));
        if (asked.sort) params.set('sort', asked.sort);
        // `origin` et `attr__<nature>__<attribut>` : les noms des filtres SONT les paramètres.
        Object.entries(asked.facets).forEach(([key, value]) => { if (key !== 'type') params.set(key, value); });
        let own, system;
        try {
            [own, system] = await Promise.all([ML_URLS.list, ML_URLS.systemList].map(
                address => fetch(`${address}?${params}`).then(answer => answer.json())));
        } catch (error) {
            if (mine === turn) grid.replaceChildren(say(`Erreur : ${esc(error.message)}`, 'fa-triangle-exclamation'));
            return;
        }
        if (mine !== turn) return;
        const total = (own.total || 0) + (system.total || 0);
        const found = [...(system.assets || []), ...(own.assets || [])];
        shownMedia = shownMedia.concat(found);
        bar.setCount(count(total));
        if (page === 1) grid.replaceChildren();
        if (!shownMedia.length) {
            grid.append(say(asked.q || Object.keys(asked.facets).some(key => key !== 'type')
                ? 'Aucun média ne répond à cette recherche.' : 'Aucun média de cette nature. « Ajouter un média » en ajoute un.'));
            return;
        }
        found.forEach(asset => grid.append(mediaTile(asset)));
        if (own.has_more || system.has_more) grid.append(moreButton(() => loadPage(asked, mine, page + 1)));
    }

    // Le type d'aperçu est celui que le SERVEUR résout (`views._preview_mime`) : la page ne le devine pas.
    function assetToPreviewData(asset) {
        return { url: asset.file_url || '', name: asset.name || '', mime_type: asset.preview_mime || '',
                 duration: asset.duration || '', properties: asset.file_size || '' };
    }

    /** Les attributs DÉCLARÉS par la nature que ce média porte, dans l'ordre de la déclaration — `[{label, value}]`. */
    function assetAttributes(asset) {
        const declared = (natures[asset.asset_type] || {}).attributes || {}, held = asset.attributes || {};
        const inWords = (spec, value) => (spec.labels && spec.labels[value]) || (value === true ? 'oui' : value === false ? 'non' : String(value));
        return Object.keys(declared).filter(key => held[key] !== undefined && held[key] !== null && String(held[key]) !== '')
            .map(key => ({ label: declared[key].label || key, bare: ['number', 'boolean'].includes(typeof held[key]),
                           value: [].concat(held[key]).map(value => inWords(declared[key], value)).join(', ') }));
    }

    function mediaTile(asset) {
        const system = asset.origin === 'system', mine = !system && asset.is_mine;
        const attributes = assetAttributes(asset), tags = (asset.tags || '').split(',').map(tag => tag.trim()).filter(Boolean);
        const origin = system ? 'Système' : mine ? 'À moi' : `Partagé par ${asset.owner || 'un autre compte'}`;
        const icon = icons[asset.asset_type] || 'fa-file';
        // Tout est échappé : la licence est un texte LIBRE, et un média partagé s'affiche chez ses destinataires.
        const facts = [asset.file_size, asset.duration, asset.license, asset.created_at].filter(Boolean).map(esc).join(' · ');
        const tile = element(`
            <div class="wama-cat-card asset-card${system ? ' system-asset' : ''}" data-id="${system ? 'system-' : ''}${asset.id}">
              <h4><i class="fas ${icon}"></i><span class="asset-name">${esc(asset.name)}</span>
                ${mine ? '' : `<span class="wama-cat-badge tone-${system ? 'green' : 'purple'}">${esc(origin)}</span>`}</h4>
              <div class="wama-cat-media"></div>
              ${asset.description ? `<div class="wama-cat-desc">${esc(asset.description)}</div>` : ''}
              ${attributes.length ? `<div class="wama-cat-chips">${attributes.map(a =>
                    `<span class="wama-cat-chip tone-blue" title="${esc(a.label)}">${a.bare ? esc(a.label) + ' : ' : ''}${esc(a.value)}</span>`).join('')}</div>` : ''}
              ${tags.length ? `<div class="wama-cat-chips">${tags.map(tag =>
                    `<button type="button" class="wama-cat-chip asset-tag" title="Chercher ce tag">${esc(tag)}</button>`).join('')}</div>` : ''}
              <div class="wama-cat-meta">${facts}</div>
              <div class="wama-cat-actions btn-group-actions">
                ${asset.file_url ? gesture('preview-btn', 'Aperçu', 'fa-expand') : ''}
                ${mine ? gesture('edit-btn', 'Modifier', 'fa-pen') + gesture('share-btn', 'Partager…', 'fa-share-nodes') : ''}
                ${asset.file_url ? `<a class="btn btn-sm btn-outline-secondary" href="${esc(asset.file_url)}" download
                    title="Télécharger" aria-label="Télécharger"><i class="fas fa-download"></i></a>` : ''}
                ${mine ? gesture('delete-btn', 'Supprimer', 'fa-trash') : ''}
              </div>
            </div>`);
        tell(tile, { type: (natures[asset.asset_type] || {}).label, origin: origin,
                     ...Object.fromEntries(attributes.map(a => [a.label.toLowerCase(), a.value])), tags: tags.join(', ') });
        // Un son garde l'icône de sa nature : son lecteur n'a pas d'image à montrer.
        const data = assetToPreviewData(asset), sound = AUDIO_TYPES.includes(asset.asset_type);
        const open = () => showPreviewModalWithNav(data, shownMedia.map(assetToPreviewData), Math.max(0, shownMedia.indexOf(asset)));
        dressMedia(tile, { url: data.url, mime_type: sound ? '' : data.mime_type }, data, icon, open);
        const on = (selector, act) => tile.querySelector(selector)?.addEventListener('click', act);
        on('.preview-btn', open);
        on('.edit-btn', () => openEdit(asset, tile));
        on('.share-btn', () => WamaShare.ouvrir('media_library', asset.id, asset.name, 'element'));
        on('.delete-btn', () => deleteAsset(asset, tile));
        tile.querySelectorAll('.asset-tag').forEach(tag => tag.addEventListener('click', () => bar.setSearch(tag.textContent)));
        return tile;
    }

    // ── Modifier, supprimer ───────────────────────────────────────────────────

    // Sous <body> : un ancêtre à contexte d'empilement griserait la fenêtre sous son voile.
    const editModalEl = document.body.appendChild(document.getElementById('editModal'));
    const editModal = new bootstrap.Modal(editModalEl);
    const field = id => document.getElementById(id);
    let editing = null;

    function openEdit(asset, tile) {
        editing = { asset, tile };
        field('editName').value = asset.name;
        field('editDescription').value = asset.description || '';
        field('editTags').value = asset.tags || '';
        editModal.show();
    }

    field('saveEditBtn').addEventListener('click', async () => {
        if (!editing) return;
        const { asset, tile } = editing, name = field('editName').value.trim();
        if (!name) { field('editName').focus(); return; }
        try {
            const resp = await fetch(assetUrl(ML_URLS.edit, asset.id), {
                method: 'POST',
                headers: { 'X-CSRFToken': CSRF_TOKEN, 'Content-Type': 'application/json' },
                body: JSON.stringify({ name, description: field('editDescription').value.trim(), tags: field('editTags').value.trim() }),
            });
            const data = await resp.json();
            if (!resp.ok) { toast(data.error || 'Erreur', 'error'); return; }
            editModal.hide();
            toast('Modifications enregistrées');
            const fresh = { ...asset, ...data };
            shownMedia[shownMedia.indexOf(asset)] = fresh;
            tile.replaceWith(mediaTile(fresh));
            editing = null;
        } catch (_) {
            toast('Erreur réseau', 'error');
        }
    });

    // La confirmation commune (`WamaApp.confirmRemoval`) dit les documents du RAG et les éléments tirés du média, cases
    // décochées, et qu'un média PARTAGÉ est cédé à ceux qui l'ont reçu (2026-12-25, 2026-12-27).
    async function deleteAsset(asset, tile) {
        const answer = await WamaApp.confirmRemoval('Supprimer ce média définitivement ?', { asset: asset.id });
        if (!answer.ok) return;
        try {
            const resp = await fetch(assetUrl(ML_URLS.delete, asset.id), {
                method: 'POST',
                headers: { 'X-CSRFToken': CSRF_TOKEN },
                body: new URLSearchParams(answer.drawn ? { drawn: '1' } : {}),
            });
            const data = await resp.json();
            if (!resp.ok || !data.deleted) { toast(data.error || 'Erreur', 'error'); return; }
            tile.remove();
            shownMedia = shownMedia.filter(other => other !== asset);
            if (!data.relinquished) toast('Média supprimé');
            WamaApp.settleRemoval(answer, data);
            loadCounts();
            if (!grid.querySelector('.asset-card')) reload();
        } catch (_) {
            toast('Erreur réseau', 'error');
        }
    }

    // ── Les mots-clés de prompt : une tuile par catégorie ─────────────────────

    const keywordsHost = element('<div id="keywordsManager" style="display:contents"></div>');
    let keywords = null;

    function showKeywords(asked) {
        grid.replaceChildren(keywordsHost);
        keywords = keywords || WamaPromptChips.init({
            container: keywordsHost, manage: true, onCount: n => setCount('keywords', n),
            onShown: (shown, total) => { if (list === 'keywords') bar.setCount(shown === total ? count(total) : `${shown} sur ${total}`); },
        });
        keywords.match(asked.q ? text => WamaSearch.matches(text, asked.q, asked.also) : null);
    }

    // ── Les fichiers inutilisés (2026-10-01, décision de Fabien) ──────────────
    // Ce qu'une card retirée a laissé et que plus rien n'utilise. Le serveur REVÉRIFIE chacun à la suppression.
    // ⚠ Adresse écrite en clair, comme `released-files.js` : un `{% url %}` vers une route neuve ferait tomber la page.
    const UNUSED_API = '/common/api/released-files/';
    let unusedFiles = null, unusedDays = 0;          // lus une fois par ouverture : la liste revérifie chaque fichier

    async function showUnused(asked, mine) {
        if (!unusedFiles) {
            grid.replaceChildren(loading());
            let data = { files: [] };
            try { data = await (await fetch(UNUSED_API + 'all/')).json(); } catch (_) { /* une liste vide le dira */ }
            if (list !== 'unused') return;
            unusedFiles = data.files || [];
            unusedDays = data.retention_days || 0;
            setCount('unused', unusedFiles.length);
            if (mine !== turn) asked = bar.state();
        }
        const files = unusedFiles.filter(f => !asked.q || WamaSearch.matches(f.name, asked.q, asked.also));
        bar.setCount(files.length === unusedFiles.length ? count(files.length) : `${files.length} sur ${unusedFiles.length}`);
        grid.replaceChildren(unusedLine(files), ...files.map(unusedTile));
        if (!files.length) grid.append(say(unusedFiles.length ? 'Aucun fichier ne répond à cette recherche.' : 'Aucun fichier inutilisé.'));
        countChecked();
    }

    /** La première ligne de la grille : ce qui agit sur toute la liste. */
    function unusedLine(files) {
        const total = files.reduce((sum, f) => sum + f.size, 0);
        const line = element(`
            <div class="wama-cat-wide d-flex align-items-center gap-3 flex-wrap" data-released-files-list>
              <div class="form-check mb-0"><input class="form-check-input" type="checkbox" id="unusedSelectAll"${files.length ? '' : ' disabled'}>
                <label class="form-check-label" for="unusedSelectAll">Tout sélectionner</label></div>
              <button type="button" class="btn btn-sm btn-outline-danger" id="unusedDeleteSelected" disabled>
                <i class="fas fa-trash me-1"></i>Supprimer la sélection <span></span></button>
              ${unusedDays ? `<button type="button" class="btn btn-sm btn-outline-secondary" id="unusedRenewSelected" disabled>
                <i class="fas fa-clock-rotate-left me-1"></i>Garder la sélection <span></span></button>` : ''}
              <span class="wama-cat-quiet">${files.length ? esc(size(total)) + ' · ' : ''}${unusedDays
                ? `conservés ${unusedDays} jours, puis supprimés après annonce (durée réglée dans <a href="/accounts/profile/">votre profil</a>)`
                : "rien n'est supprimé sans vous"}</span>
            </div>`);
        line.querySelector('#unusedSelectAll').addEventListener('change', e => {
            grid.querySelectorAll('[data-unused-id]').forEach(box => { box.checked = e.target.checked; });
            countChecked();
        });
        line.querySelector('#unusedDeleteSelected').addEventListener('click', () =>
            deleteUnused(checkedUnused(), `Supprimer ${checkedUnused().length} fichier(s) ? Cette action est définitive.`));
        line.querySelector('#unusedRenewSelected')?.addEventListener('click', () => renewUnused(checkedUnused()));
        return line;
    }

    function unusedTile(f) {
        const until = f.deletes_on ? new Date(f.deletes_on).toLocaleDateString('fr-FR') : '';
        const tile = element(`
            <div class="wama-cat-card" data-id="unused-${f.id}" data-unused-row="${f.id}">
              <h4><input class="form-check-input mt-0" type="checkbox" data-unused-id="${f.id}" aria-label="Sélectionner ${esc(f.name)}">
                <span title="${esc(f.path)}">${esc(f.name)}</span></h4>
              <div class="wama-cat-meta">${esc(size(f.size))} · inutilisé depuis ${f.unused_days} jour(s)${f.origin_label ? ` · ${esc(f.origin_label)}` : ''}</div>
              ${until ? `<div class="wama-cat-warn">Supprimé le ${until}</div>` : ''}
              <div class="wama-cat-actions btn-group-actions">
                <a class="btn btn-sm btn-outline-secondary" href="/filemanager/api/download/${encodeURI(f.path)}"
                   title="Télécharger" aria-label="Télécharger"><i class="fas fa-download"></i></a>
                ${until ? gesture('', `Garder : ${unusedDays} jours de plus`, 'fa-clock-rotate-left', `data-unused-renew="${f.id}"`) : ''}
                ${gesture('', 'Supprimer ce fichier', 'fa-trash', `data-unused-delete="${f.id}"`)}
              </div>
            </div>`);
        tell(tile, { chemin: f.path, provenance: f.origin_label, taille: size(f.size) });
        tile.querySelector('[data-unused-id]').addEventListener('change', countChecked);
        tile.querySelector('[data-unused-delete]').addEventListener('click', () =>
            deleteUnused([f.id], 'Supprimer ce fichier ? Cette action est définitive.'));
        tile.querySelector('[data-unused-renew]')?.addEventListener('click', () => renewUnused([f.id]));
        return tile;
    }

    const checkedUnused = () => [...grid.querySelectorAll('[data-unused-id]:checked')].map(box => box.dataset.unusedId);

    function countChecked() {
        const n = checkedUnused().length, all = grid.querySelectorAll('[data-unused-id]').length, box = field('unusedSelectAll');
        box.checked = !!all && n === all;
        box.indeterminate = n > 0 && n < all;
        ['unusedDeleteSelected', 'unusedRenewSelected'].map(field).filter(Boolean).forEach(button => {
            button.disabled = !n;
            button.querySelector('span').textContent = n ? `(${n})` : '';
        });
    }

    function postUnused(address, ids) {
        const body = new FormData();
        ids.forEach(id => body.append('ids', id));
        return fetch(UNUSED_API + address, { method: 'POST', body, headers: { 'X-CSRFToken': CSRF_TOKEN } }).then(answer => answer.json());
    }
    function readUnusedAgain() { unusedFiles = null; if (list === 'unused') reload(); }

    async function deleteUnused(ids, question) {
        if (!ids.length || !(await WamaApp.ask({ text: question, okLabel: 'Supprimer' })).ok) return;
        try {
            const said = await postUnused('delete/', ids), kept = (said.kept || []).length;
            toast(`${(said.deleted || []).length} fichier(s) supprimé(s)` + (kept ? ` ; ${kept} gardé(s) — repris par une card` : ''));
            window.WamaFM?.deleted?.();
        } catch (_) {
            toast('Suppression impossible', 'error');
        }
        readUnusedAgain();
    }

    async function renewUnused(ids) {
        if (!ids.length) return;
        try {
            await postUnused('renew/', ids);
            toast(`${ids.length} fichier(s) gardé(s) ${unusedDays} jours de plus`);
        } catch (_) {
            toast('Impossible de garder ces fichiers', 'error');
        }
        readUnusedAgain();
    }

    // ── Les banques de médias ─────────────────────────────────────────────────
    // Une banque ne cherche que les mots qu'on lui dit, et la plupart ne parlent qu'anglais (mesuré le 2026-12-29 :
    // « banc » ne rend rien chez Freesound, « bench » 311 sons). Les mots tapés d'abord, puis leur traduction, que la
    // barre annonce (`also`) : ses résultats S'AJOUTENT, sans doublon ; chacun a ses pages.
    // Une banque est un service TIERS, sur la clé de la personne : elle ne cherche que ce qu'on lui DEMANDE (Entrée,
    // « Rechercher »), jamais les mots à moitié tapés que la barre annonce à chaque pause (2026-12-31).
    let banks = null, bankSearch = null, bankAsked = '';
    const typed = barEl.querySelector('[data-f-role="recherche"]');
    function askBanks() {
        bankAsked = typed.value.trim();
        if (bankSearch) bankSearch.asks = bankSearch.asks.filter(ask => !ask.error);      // demander de nouveau réessaie
        reload();
    }
    typed.addEventListener('keydown', ev => { if (ev.key === 'Enter' && list === 'search') { ev.preventDefault(); askBanks(); } });

    async function showBank(asked, mine) {
        if (!banks) {
            grid.replaceChildren(loading());
            try { banks = (await (await fetch(ML_URLS.providers)).json()).providers || []; } catch (_) { banks = null; }
            if (mine !== turn) return;
            if (!banks) { grid.replaceChildren(say('Les banques ne répondent pas.', 'fa-triangle-exclamation')); return; }
        }
        const type = asked.facets.bank_type, offered = banks.filter(b => (b.supported_types || []).includes(type));
        const select = barEl.querySelector('[data-f-facette="provider"]'), kept = asked.facets.provider || 'all';
        while (select.options.length > 1) select.remove(1);
        offered.forEach(b => select.add(new Option(b.name + (b.has_key ? '' : ' (clé requise)'), b.slug)));
        select.value = offered.some(b => b.slug === kept) ? kept : 'all';
        const bank = offered.find(b => b.slug === select.value) || offered.find(b => b.has_key) || offered[0];
        const key = [bank && bank.slug, type, asked.q].join('|');
        if (!bankSearch || bankSearch.key !== key) {
            bankSearch = { key, bank, type, asks: [], results: [], pending: 0 };
            bar.setCount('');
            grid.replaceChildren(bankLine(bank));
        }
        if (!bank) { grid.replaceChildren(say('Aucune banque ne propose cette nature.')); return; }
        if (!asked.q) { bankAsked = ''; grid.replaceChildren(bankLine(bank), say('Tapez un mot dans la barre pour chercher dans cette banque.')); return; }
        if (asked.q !== bankAsked) {
            const go = say(`<button type="button" class="btn btn-outline-secondary btn-sm" data-bank-ask><i class="fas fa-search me-1"></i>Rechercher « ${esc(asked.q)} »</button>`);
            go.firstElementChild.addEventListener('click', askBanks);
            grid.replaceChildren(bankLine(bank), go);
            return;
        }
        const known = bankSearch.asks.map(ask => ask.text);
        const added = [asked.q, ...(asked.also || [])].filter(text => !known.includes(text))
            .map(text => ({ text, page: 0, more: true, total: 0, error: '' }));
        bankSearch.asks.push(...added);
        added.forEach(ask => askBank(bankSearch, ask));
    }

    function bankLine(bank) {
        return element(`<div class="wama-cat-wide d-flex align-items-center gap-3 flex-wrap">
            <span class="wama-cat-desc">${bank ? `<b>${esc(bank.name)}</b> — ${esc(bank.description)}` : ''}</span>
            ${bank && !bank.has_key ? '<span class="wama-cat-warn">Cette banque demande votre clé.</span>' : ''}
            <a href="${ML_URLS.keys}" class="btn btn-outline-secondary btn-sm ms-auto"><i class="fas fa-key me-1"></i>Gérer mes clés API</a></div>`);
    }

    /** La page suivante d'UN mot cherché, ajoutée à la grille. */
    async function askBank(search, ask) {
        search.pending++;
        sayBank(search);
        try {
            const params = new URLSearchParams({ provider: search.bank.slug, type: search.type, q: ask.text, page: ask.page + 1 });
            const data = await (await fetch(`${ML_URLS.providerSearch}?${params}`)).json();
            if (search !== bankSearch) return;
            Object.assign(ask, { page: ask.page + 1, more: !!data.has_more, total: data.total || 0, error: data.error || '' });
            const known = new Set(search.results.map(r => String(r.provider_id)));
            const fresh = (data.results || []).filter(r => !known.has(String(r.provider_id)));
            search.results.push(...fresh);
            fresh.forEach(r => grid.append(resultTile(search, r)));
        } catch (error) {
            Object.assign(ask, { more: false, error: `Erreur : ${error.message}` });
        } finally {
            search.pending--;
            if (search === bankSearch) sayBank(search);
        }
    }

    /** Où en est la recherche : en cours, rien trouvé, ou combien, et sous quels mots. */
    function sayBank(search) {
        grid.querySelectorAll('.wama-cat-empty, .bank-more').forEach(row => row.remove());
        const error = search.asks.map(ask => ask.error).find(Boolean);
        if (!search.results.length) {
            grid.append(search.pending ? say('Recherche en cours…', 'fa-spinner fa-spin')
                : error ? say(esc(error), 'fa-triangle-exclamation')
                : say(`Aucun résultat pour « ${search.asks.map(ask => esc(ask.text)).join(' », « ')} ».`));
        }
        const told = search.asks.filter(ask => ask.total);
        bar.setCount(told.length > 1 ? told.map(ask => `${ask.text} : ${ask.total}`).join(' · ') : told.length ? count(told[0].total) : '');
        if (search.results.length && !search.pending && search.asks.some(ask => ask.more)) {
            const more = moreButton(() => search.asks.filter(ask => ask.more).forEach(ask => askBank(search, ask)));
            more.classList.add('bank-more');
            grid.append(more);
        }
    }

    // `_download_url` : l'adresse publique du fichier chez la banque (`providers/base.py`).
    function resultPreview(r) {
        let mime = 'image/jpeg', url = r.preview_url || '';
        if (AUDIO_TYPES.includes(r.asset_type)) { mime = 'audio/mpeg'; url = url || r._download_url || ''; }
        else if (r.asset_type === 'video' && r._download_url) { mime = 'video/mp4'; url = r._download_url; }
        return { url, name: r.title || '', mime_type: url ? mime : '', duration: WamaDurations.duration(r.duration), properties: r.author || '' };
    }

    function resultTile(search, r) {
        const facts = [r.author, r.duration && WamaDurations.duration(r.duration), r.width && `${r.width}×${r.height}`].filter(Boolean);
        const icon = icons[r.asset_type] || 'fa-file';
        const tile = element(`
            <div class="wama-cat-card sr-card" data-id="${esc(search.bank.slug)}-${esc(r.provider_id)}">
              <h4><i class="fas ${icon}"></i><span>${esc(r.title)}</span>
                ${r.license ? `<span class="wama-cat-badge tone-green">${esc(r.license)}</span>` : ''}</h4>
              <div class="wama-cat-media"></div>
              <div class="wama-cat-meta">${facts.map(esc).join(' · ')}</div>
              <div class="wama-cat-actions btn-group-actions">
                ${gesture('sr-import-btn', 'Importer dans ma médiathèque', 'fa-plus')}
                ${r.preview_url || r._download_url ? gesture('preview-btn', 'Aperçu', 'fa-expand') : ''}
              </div>
            </div>`);
        tell(tile, { type: (natures[r.asset_type] || {}).label, banque: search.bank.name, auteur: r.author, licence: r.license });
        const data = resultPreview(r), picture = AUDIO_TYPES.includes(r.asset_type) ? '' : r.preview_url || '';
        const open = () => showPreviewModalWithNav(data, search.results.map(resultPreview), Math.max(0, search.results.indexOf(r)));
        dressMedia(tile, { url: picture, mime_type: picture ? 'image/jpeg' : '' }, data, icon, open);
        tile.querySelector('.preview-btn')?.addEventListener('click', open);
        tile.querySelector('.sr-import-btn').addEventListener('click', e => importResult(search, r, e.currentTarget));
        return tile;
    }

    async function importResult(search, r, button) {
        const shows = icon => { button.innerHTML = `<i class="fas ${icon}"></i>`; };
        button.disabled = true;
        shows('fa-spinner fa-spin');
        try {
            const resp = await fetch(ML_URLS.providerDownload, {
                method: 'POST',
                headers: { 'X-CSRFToken': CSRF_TOKEN, 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    provider: search.bank.slug, provider_id: r.provider_id, title: r.title, asset_type: r.asset_type,
                    license: r.license, author: r.author, tags: r.tags, source_url: r.source_url, _download_url: r._download_url,
                }),
            });
            const data = await resp.json();
            if (resp.ok && data.id) {
                shows('fa-check');
                toast(`« ${data.name} » importé dans votre médiathèque`);
                loadCounts();
                return;
            }
            toast(data.error || "Erreur d'import", 'error');
        } catch (_) {
            toast('Erreur réseau', 'error');
        }
        button.disabled = false;
        shows('fa-plus');
    }

    // ── L'ajout : la card COMMUNE (`library-add.js`) ; la nature est celle que la barre montre ──

    let libraryAdd = null;
    Promise.resolve(WamaLibraryAdd.wire({
        root: document.querySelector('[data-library-add="ml"]'), csrfToken: CSRF_TOKEN, toast: toast,
        getType: () => (natures[list] ? list : ''), getNature: key => natures[key],
        onAdded: () => { reload(); loadCounts(); },
    })).then(handle => { libraryAdd = handle; handle.refresh(); });

    loadCounts();
    reload();
})();
