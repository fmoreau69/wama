/**
 * WAMA — MediaPicker
 * Composant réutilisable : ouvre une modale de sélection d'asset depuis la Médiathèque.
 *
 * Usage:
 *   MediaPicker.open({
 *     type:     'image',          // catégorie ('image', 'audio'…) ou nature exacte ('avatar')
 *     prefer:   'avatar',         // (option) l'ONGLET sur lequel la fenêtre s'ouvre
 *     sources:  'all' | 'mine',   // (option) défaut : 'all' avec onPick, 'mine' avec onSelect
 *     onSelect: (file, asset) => { ... }  // callback avec File + meta (le fichier est TÉLÉCHARGÉ)
 *     onPick:   (asset) => { ... }        // OU : l'asset seul, SANS téléchargement — pour qui
 *                                         // le DÉSIGNE (`asset.path`) au lieu de le re-téléverser
 *     add:      true,                     // (option) ouvre D'EMBLÉE la card d'ajout
 *     only:     true,                     // (option) avec `prefer` : cette nature SEULE (pas ses sœurs)
 *     browse:   true,                     // (option) rien à CHOISIR : on parcourt et on ajoute (le « + » de la
 *                                         // section Médiathèque de l'explorateur, 2026-12-28)
 *     files:    [File | {path, name, type}], // (option) à AJOUTER d'emblée, une fois leur nature dite
 *     onAdded:  (assets) => { ... }       // (option) ce qui vient d'être ajouté
 *   });
 *
 * AJOUTER (2026-09-30) : la fenêtre porte la card d'AJOUT de la page médiathèque
 * (`_new_item_card_library.html`, câblée par `WamaLibraryAdd`) — déposer, choisir, glisser depuis
 * l'arbre, et ENREGISTRER quand la nature le déclare. Ce qu'on vient d'ajouter est montré dans
 * l'aperçu, « Choisir » actif : ajouter puis retenir se fait sans quitter l'app.
 *
 * ONGLETS et PROVENANCES (2026-09-29, fenêtre universelle — `CARD_DESIGN §11.11` étape 3 (d)) :
 * les onglets sont ceux de la CATÉGORIE demandée — « Tous » puis chaque nature déclarée
 * (`natures.py`), servis par `api_list?tabs=1` ; rien n'est recopié ici. `sources:'all'` montre
 * les miens, ceux qu'on me PARTAGE (labo, projet, public) et ceux du SYSTÈME (la galerie
 * d'avatars) — chaque card dit sa provenance. Ce n'est PAS le défaut d'`onSelect` : ce chemin-là
 * télécharge le fichier pour le re-téléverser, il RECOPIERAIT l'asset d'autrui ; la portée se
 * demande (`media_library/views.py`, portée `mine`/`visible`).
 *
 * `onPick` (2026-09-28, D10 de MEDIA_STORAGE_TIERING §8.6) : le téléchargement du fichier avant
 * `onSelect` servait à le re-téléverser — une copie. Une card qui POINTE l'asset n'a besoin que de
 * son chemin ; `onPick` prime sur `onSelect` quand les deux sont donnés.
 *
 * APERÇU AVANT LE CHOIX (2026-09-29, demande : « sinon on ne sait pas de quoi il s'agit ») : un
 * clic MONTRE l'asset dans le volet d'aperçu de la fenêtre — le rendu INLINE commun
 * (`WamaMediaPreview.renderInline` : image, vidéo, lecteur audio commun, PDF, texte), celui
 * du volet droit des apps ; « Choisir » confirme, un DOUBLE-CLIC choisit directement. Avant, un
 * clic choisissait à l'aveugle, et tout ce qui n'était pas une image portait la même icône
 * « fichier audio » (vidéos, documents, modèles 3D compris).
 *
 * Prérequis: window.ML_LIST_URL doit être défini avant l'appel
 *   <script>const ML_LIST_URL = "{% url 'media_library:api_list' %}";</script>
 */
const MediaPicker = (() => {
  const MODAL_ID = 'wama-mediapicker-modal';
  let _options   = null;
  let _loading   = false;
  let _loadTurn  = 0;           // une recherche plus récente (frappe, traduction) l'emporte sur celle qui se lit
  let _asked     = null;        // ce qui est cherché et ses traductions (`WamaSearch`)
  let _activeType = 'all';   // l'onglet courant : catégorie ou nature
  let _activeExact = false;  // nature EXACTE (`image`, `video`, `document` sont aussi des catégories)
  let _tabsShown  = false;   // les onglets ne se demandent qu'une fois par ouverture
  let _focused    = null;    // l'asset montré dans l'aperçu, celui que « Choisir » retiendra
  let _tabInfo    = {};      // nature → {label, extensions, recordable} (onglets servis par api_list)
  let _add        = null;    // la card d'ajout câblée (WamaLibraryAdd), ou sa promesse
  let _focusAfterLoad = null; // l'id de l'asset qu'on vient d'AJOUTER : montré dès qu'il est listé

  // ── Modal HTML ─────────────────────────────────────────────────────────────

  function _ensureModal() {
    if (document.getElementById(MODAL_ID)) return;
    const wrapper = document.createElement('div');
    wrapper.innerHTML = `
<div class="modal fade" id="${MODAL_ID}" tabindex="-1">
  <div class="modal-dialog modal-xl modal-dialog-scrollable">
    <div class="modal-content bg-body text-body-emphasis border-secondary">
      <div class="modal-header border-secondary py-2">
        <h6 class="modal-title mb-0">
          <i class="fas fa-photo-video me-2 text-info"></i>Médiathèque
        </h6>
        <div class="d-flex align-items-center gap-2 ms-3">
          <input type="text" id="mp-search-input"
                 class="form-control form-control-sm bg-body text-body-emphasis border-secondary"
                 placeholder="Rechercher…" style="width:180px">
          <span class="small text-body-secondary" id="mp-search-also"></span>
          <button type="button" id="mp-add-toggle" class="btn btn-outline-success btn-sm"
                  title="Ajouter un fichier à ma médiathèque — ou l'enregistrer au micro">
            <i class="fas fa-plus me-1"></i>Ajouter
          </button>
        </div>
        <button type="button" class="btn-close ms-auto"
                data-bs-dismiss="modal"></button>
      </div>
      <div class="modal-body p-2">
        <div id="mp-tabs" class="nav nav-pills gap-1 mb-2" role="tablist"></div>
        <div id="mp-ask"></div>
        <div id="mp-add" class="mb-2" style="display:none"></div>
        <div class="row g-2">
          <div class="col-12 col-lg-8">
            <div id="mp-grid"
                 class="row row-cols-2 row-cols-sm-3 row-cols-md-4 g-2">
            </div>
            <div id="mp-spinner" class="text-center py-5">
              <div class="spinner-border text-info" role="status"></div>
              <p class="text-muted small mt-2">Chargement…</p>
            </div>
            <div id="mp-empty" class="text-center text-muted py-5" style="display:none">
              <i class="fas fa-inbox fa-2x mb-2"></i><br>Aucun asset trouvé
            </div>
            <div id="mp-error" class="alert alert-danger mt-2" style="display:none"></div>
          </div>
          <div class="col-12 col-lg-4">
            <div id="mp-preview" class="border border-secondary rounded p-2 h-100">
              <div id="mp-preview-empty" class="text-center text-muted small py-4">
                <i class="fas fa-eye fa-lg mb-2 d-block"></i>
                Cliquez sur un élément pour l'aperçu<span data-mp-choosing><br>— double-clic pour le choisir</span>.
              </div>
              <div id="mp-preview-body" style="display:none">
                <div id="mp-preview-media" class="mb-2 text-center"></div>
                <div class="small text-body-emphasis text-break" id="mp-preview-name"></div>
                <div class="small text-muted" id="mp-preview-meta"></div>
                <div class="small text-muted mt-1" id="mp-preview-desc"></div>
              </div>
            </div>
          </div>
        </div>
      </div>
      <div class="modal-footer border-secondary py-2">
        <small class="text-muted me-auto" id="mp-count"></small>
        <button id="mp-load-more" class="btn btn-outline-secondary btn-sm" style="display:none">
          <i class="fas fa-chevron-down me-1"></i>Charger plus
        </button>
        <button type="button" class="btn btn-secondary btn-sm"
                data-bs-dismiss="modal" id="mp-close">Annuler</button>
        <button type="button" id="mp-choose" class="btn btn-info btn-sm" disabled>
          <i class="fas fa-check me-1"></i>Choisir
        </button>
      </div>
    </div>
  </div>
</div>`;
    document.body.appendChild(wrapper.firstElementChild);

    // Search debounce
    _asked = WamaSearch.session({ onTerms: () => _load(1, true) });
    let _debTimer;
    document.getElementById('mp-search-input').addEventListener('input', () => {
      clearTimeout(_debTimer);
      _debTimer = setTimeout(() => _load(1, true), 400);
    });

    document.getElementById('mp-load-more').addEventListener('click', () => {
      const btn = document.getElementById('mp-load-more');
      _load(parseInt(btn.dataset.nextPage, 10), false);
    });

    document.getElementById('mp-choose').addEventListener('click', () => {
      if (_focused) _selectAsset(_focused);
    });
    // Fermer la fenêtre fait taire l'aperçu (un audio continuerait sinon, sans lecteur visible).
    document.getElementById(MODAL_ID).addEventListener('hidden.bs.modal', _clearPreview);

    // AJOUTER depuis la fenêtre (2026-09-30) : la card d'ajout de la page médiathèque, rendue par
    // `base.html` dans un <template>. Sans elle (visiteur non connecté), le bouton n'existe pas.
    const toggle = document.getElementById('mp-add-toggle');
    if (!document.getElementById('wama-mediapicker-add-tpl') || !window.WamaLibraryAdd) {
      toggle.remove();
    } else {
      toggle.addEventListener('click', () => _showAdd(document.getElementById('mp-add').style.display === 'none'));
    }
  }

  // ── Ajouter (card d'ajout commune) ─────────────────────────────────────────

  function _showAdd(show) {
    const host = document.getElementById('mp-add');
    if (!host) return;
    host.style.display = show ? '' : 'none';
    if (!show || _add) return;
    const tpl = document.getElementById('wama-mediapicker-add-tpl');
    host.appendChild(tpl.content.cloneNode(true));
    // La nature d'ajout est l'ONGLET ouvert quand c'est une nature exacte (« Voix ») ; sur
    // « Tous », la card le dit et n'envoie rien. Ses formats viennent de l'onglet (`api_list`).
    _add = Promise.resolve(WamaLibraryAdd.wire({
      root:      host.querySelector('[data-library-add]'),
      getType:   () => (_activeExact ? _activeType : ''),
      getNature: key => _tabInfo[key] || null,
      onAdded:   assets => {
        if (!assets.length) return;
        // Le nouvel asset est MONTRÉ (aperçu, « Choisir » actif) dès qu'il est listé : on
        // l'écoute avant de le retenir — un clic, pas un aller-retour par la page médiathèque.
        _focusAfterLoad = assets[assets.length - 1].id;
        _showAdd(false);
        _load(1, true);
        if (_options.onAdded) _options.onAdded(assets);
      },
    })).then(handle => { _add = handle; return handle; })
      .catch(err => {
        _add = null;
        const errorDiv = document.getElementById('mp-error');
        errorDiv.textContent = `Ajout indisponible : ${err.message}`;
        errorDiv.style.display = '';
      });
  }

  /** Les fichiers reçus à l'ouverture (`files`) : la nature que leur format admet s'ouvre et les prend ; s'il y en
   *  a plusieurs — une voix, une musique, un effet sont tous des .wav —, la personne la dit. */
  function _receive(files) {
    const ext = f => String(f.name || f.path || '').split('.').pop().toLowerCase();
    const fits = Object.keys(_tabInfo).filter(key => files.every(f => (_tabInfo[key].extensions || []).indexOf(ext(f)) !== -1));
    const names = files.length === 1 ? `« ${files[0].name || files[0].path} »` : `${files.length} fichiers`;
    const errorDiv = document.getElementById('mp-error');
    if (!fits.length) {
      errorDiv.textContent = files.length === 1 ? `Aucune nature de la médiathèque n'admet ${names}.`
        : 'Ces fichiers ne sont pas de la même nature : ajoutez-les séparément.';
      errorDiv.style.display = '';
      return;
    }
    const give = key => {
      document.getElementById('mp-ask').innerHTML = '';
      _openTab(key, true);
      _showAdd(true);
      Promise.resolve(_add).then(handle => {
        if (!handle) return;                       // l'ajout est indisponible : déjà dit
        handle.refresh();
        const uploaded = files.filter(f => f instanceof File), designated = files.filter(f => !(f instanceof File));
        if (uploaded.length) handle.handleFiles(uploaded);
        if (designated.length) handle.handleDesignations(designated);
      });
    };
    if (fits.length === 1) { give(fits[0]); return; }
    const ask = document.getElementById('mp-ask');
    ask.innerHTML = `<div class="alert alert-info py-2 px-3 mb-2 d-flex flex-wrap align-items-center gap-2">` +
      `<span>${_esc(names)} : qu'est-ce que c'est ?</span>` + fits.map(key =>
        `<button type="button" class="btn btn-sm btn-outline-emphasis" data-mp-nature="${_esc(key)}">` +
        `<i class="fas ${_esc(_tabInfo[key].icon)} me-1"></i>${_esc(_tabInfo[key].label)}</button>`).join('') + '</div>';
    ask.querySelectorAll('[data-mp-nature]').forEach(b => b.addEventListener('click', () => give(b.dataset.mpNature)));
    ask.querySelector('[data-mp-nature]').focus();
  }

  function _refreshAdd() {
    if (_add && typeof _add.refresh === 'function') _add.refresh();
  }

  // ── Aperçu (volet de la fenêtre) ───────────────────────────────────────────

  /** Le type pour l'aperçu : `preview_mime`, résolu par le SERVEUR (du fichier quand le type
   *  stocké manque — `media_library/views.py::_preview_mime`), que reçoit tout asset listé.
   *  Plus de repli sur la NATURE (2026-10-28) : il décidait par l'onglet, pas par le fichier ;
   *  mesuré ce jour-là, aucun asset de la base ne s'en servait. */
  function _mimeOf(asset) {
    return asset.preview_mime || asset.mime_type || '';
  }

  function _clearPreview() {
    _focused = null;
    const media = document.getElementById('mp-preview-media');
    if (window.WamaAudioPlayer && WamaAudioPlayer.pauseAll) WamaAudioPlayer.pauseAll();
    if (media) media.innerHTML = '';
    const body = document.getElementById('mp-preview-body');
    const empty = document.getElementById('mp-preview-empty');
    if (body) body.style.display = 'none';
    if (empty) empty.style.display = '';
    const choose = document.getElementById('mp-choose');
    if (choose) choose.disabled = true;
    document.querySelectorAll('#mp-grid .mp-asset-card.mp-focused').forEach(c => {
      c.classList.remove('mp-focused');
      c.style.borderColor = '';
    });
  }

  function _focus(asset, card) {
    _clearPreview();
    _focused = asset;
    card.classList.add('mp-focused');
    card.style.borderColor = '#0dcaf0';
    const media = document.getElementById('mp-preview-media');
    media.dataset.playerId = 'mediapicker';
    const data = { url: asset.file_url, name: asset.name, mime_type: _mimeOf(asset) };
    if (window.WamaMediaPreview && WamaMediaPreview.renderInline) {
      WamaMediaPreview.renderInline(media, data, false);
    } else if (data.mime_type.indexOf('image/') === 0) {
      media.innerHTML = `<img src="${_esc(asset.file_url)}" alt="" style="max-width:100%;max-height:220px">`;
    }
    // L'aperçu commun légende déjà le média par son nom : ne le répéter que s'il n'en a rien dit.
    document.getElementById('mp-preview-name').textContent =
      media.querySelector('small') ? '' : (asset.name || '');
    document.getElementById('mp-preview-meta').textContent =
      [asset.duration, asset.origin === 'system' ? 'Ressource système'
        : asset.origin === 'shared' ? 'Partagé par ' + (asset.owner || '—') : '']
        .filter(Boolean).join(' · ');
    document.getElementById('mp-preview-desc').textContent = asset.description || '';
    document.getElementById('mp-preview-empty').style.display = 'none';
    document.getElementById('mp-preview-body').style.display = '';
    document.getElementById('mp-choose').disabled = false;
  }

  // ── Load assets ────────────────────────────────────────────────────────────

  async function _load(page, reset) {
    if (_loading && !reset) return;
    _loading = true;
    const turn = ++_loadTurn;

    const q   = document.getElementById('mp-search-input').value.trim();
    const url = new URL(window.ML_LIST_URL || '/media-library/api/assets/', location.origin);
    url.searchParams.set('type', _activeType);
    if (_activeExact) url.searchParams.set('exact', '1');
    url.searchParams.set('page', page);
    _asked.set(q);
    document.getElementById('mp-search-also').textContent = _asked.said();
    if (q) url.searchParams.set('q', q);
    _asked.also.forEach(text => url.searchParams.append('also', text));
    if (_allSources()) {
      url.searchParams.set('scope', 'visible');
      url.searchParams.set('with_system', '1');
    }
    if (!_tabsShown) url.searchParams.set('tabs', '1');

    const spinner  = document.getElementById('mp-spinner');
    const empty    = document.getElementById('mp-empty');
    const errorDiv = document.getElementById('mp-error');
    const grid     = document.getElementById('mp-grid');
    const loadMore = document.getElementById('mp-load-more');
    const count    = document.getElementById('mp-count');

    errorDiv.style.display = 'none';
    if (reset) {
      _clearPreview();
      grid.innerHTML = '';
      spinner.style.display = '';
      empty.style.display   = 'none';
      loadMore.style.display = 'none';
    }

    try {
      const res  = await fetch(url);
      const data = await res.json();
      if (turn !== _loadTurn) return;
      spinner.style.display = 'none';
      if (data.tabs) _renderTabs(data.tabs);

      if (!data.assets || !data.assets.length) {
        if (reset) empty.style.display = '';
        _loading = false;
        return;
      }

      count.textContent = `${data.total} asset${data.total > 1 ? 's' : ''}`;

      for (const a of data.assets) {
        grid.appendChild(_buildCard(a));
      }
      // L'asset qu'on vient d'ajouter : montré et prêt à « Choisir » (les miens sont listés en
      // premier, `api_list` — il est donc sur la première page).
      if (_focusAfterLoad != null) {
        const col = Array.prototype.find.call(grid.children, c =>
          c._asset && c._asset.origin === 'mine' && c._asset.id === _focusAfterLoad);
        _focusAfterLoad = null;
        if (col) {
          _focus(col._asset, col.querySelector('.mp-asset-card'));
          col.scrollIntoView({ block: 'nearest' });
        }
      }

      if (data.has_more) {
        loadMore.style.display = '';
        loadMore.dataset.nextPage = page + 1;
      } else {
        loadMore.style.display = 'none';
      }
    } catch (err) {
      if (turn !== _loadTurn) return;
      spinner.style.display = 'none';
      errorDiv.textContent  = `Erreur : ${err.message}`;
      errorDiv.style.display = '';
    }

    _loading = false;
  }

  // ── Onglets (catégorie → natures) ──────────────────────────────────────────

  function _allSources() {
    const s = _options.sources || (_options.onPick ? 'all' : 'mine');
    return s === 'all';
  }

  function _renderTabs(tabs) {
    const host = document.getElementById('mp-tabs');
    host.innerHTML = '';
    // `only` : la fenêtre ne propose QUE la nature demandée — un champ de voix ne sait employer
    // qu'une VOIX ; lui laisser choisir une musique rendrait une valeur que le serveur refuse.
    if (_options.only && _options.prefer) tabs = tabs.filter(t => t.exact && t.key === _options.prefer);
    tabs.forEach(t => {
      if (t.exact) _tabInfo[t.key] = t;         // label, extensions, recordable : la card d'ajout les lit
      const b = document.createElement('button');
      b.type = 'button';
      const isActive = t.key === _activeType && !!t.exact === _activeExact;
      b.className = 'nav-link py-1 px-2 small' + (isActive ? ' active' : '');
      b.dataset.mpTab = t.key;
      b.innerHTML = `<i class="fas ${_esc(t.icon)} me-1"></i>${_esc(t.label)}` +
                    ` <span class="badge bg-secondary ms-1">${t.count}</span>`;
      b.dataset.mpExact = t.exact ? '1' : '';
      b.addEventListener('click', () => _openTab(t.key, !!t.exact));
      host.appendChild(b);
    });
    _tabsShown = true;
    _refreshAdd();
  }

  function _openTab(key, exact) {
    if (_activeType === key && _activeExact === exact) return;
    _activeType = key;
    _activeExact = exact;
    document.querySelectorAll('#mp-tabs [data-mp-tab]').forEach(x =>
      x.classList.toggle('active', x.dataset.mpTab === key && !!x.dataset.mpExact === exact));
    _refreshAdd();
    _load(1, true);
  }

  function _esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, c =>
      ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  // La PROVENANCE d'un asset partagé ou système se dit sur sa card ; les miens n'ont rien à dire.
  function _originBadge(asset) {
    if (asset.origin === 'system') {
      return '<span class="badge bg-body border border-info text-info mp-origin" title="Ressource système">' +
             '<i class="fas fa-building-columns me-1"></i>Système</span>';
    }
    if (asset.origin === 'shared') {
      return `<span class="badge bg-body border border-warning text-warning mp-origin" title="Partagé avec moi">` +
             `<i class="fas fa-share-nodes me-1"></i>${_esc(asset.owner || 'partagé')}</span>`;
    }
    return '';
  }

  // ── Build a card ───────────────────────────────────────────────────────────

  /** La vignette d'un asset : la brique commune (`WamaMediaPreview.tileHtml`, image, 1ʳᵉ image
   *  d'une vidéo, sinon l'icône de la famille du type), dans le cadre de cette fenêtre. */
  function _thumb(asset) {
    const box = 'height:80px;border-radius:4px 4px 0 0';
    const iconBox = { className: 'd-flex align-items-center justify-content-center bg-secondary bg-opacity-25',
                      style: box };
    const data = { url: asset.file_url, mime_type: _mimeOf(asset) };
    if (!window.WamaMediaPreview || !WamaMediaPreview.tileHtml) {
      return `<div class="${iconBox.className}" style="${box}"><i class="fas fa-file fa-2x text-secondary"></i></div>`;
    }
    const isVideo = data.mime_type.indexOf('video/') === 0;
    return WamaMediaPreview.tileHtml(data, {
      className: 'card-img-top' + (isVideo ? ' bg-black' : ''), style: box + ';object-fit:cover',
      iconClass: 'fa-2x text-secondary', iconBox: iconBox,
    });
  }

  function _buildCard(asset) {
    const col = document.createElement('div');
    col.className = 'col';
    col.innerHTML = `
<div class="card bg-body border-secondary h-100 mp-asset-card"
     style="cursor:pointer;transition:border-color .15s"
     title="${_esc(asset.name)} — clic : aperçu${_options.browse ? '' : ' · double-clic : choisir'}">
  ${_thumb(asset)}
  <div class="card-body p-1">
    <small class="text-body-emphasis d-block text-truncate" style="font-size:.7rem">${_esc(asset.name)}</small>
    ${_originBadge(asset)}
    ${asset.duration ? `<small class="text-muted" style="font-size:.65rem">${_esc(asset.duration)}</small>` : ''}
  </div>
</div>`;

    col._asset = asset;
    const card = col.querySelector('.mp-asset-card');
    card.addEventListener('mouseenter', () => { if (_focused !== asset) card.style.borderColor = '#6c757d'; });
    card.addEventListener('mouseleave', () => { if (_focused !== asset) card.style.borderColor = ''; });
    card.addEventListener('click', () => _focus(asset, card));
    card.addEventListener('dblclick', () => _selectAsset(asset));
    return col;
  }

  // ── Select & fetch ─────────────────────────────────────────────────────────

  async function _selectAsset(asset) {
    if (_options.browse) return;                    // rien à choisir : l'aperçu suffit
    const modal = bootstrap.Modal.getInstance(document.getElementById(MODAL_ID));
    if (window.WamaAudioPlayer && WamaAudioPlayer.pauseAll) WamaAudioPlayer.pauseAll();

    // Désignation : rien à télécharger, l'appelant pointe l'asset par son chemin.
    if (_options.onPick) {
      _options.onPick(asset);
      modal.hide();
      return;
    }

    // Show loading state on card
    try {
      const resp = await fetch(asset.file_url);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const blob = await resp.blob();

      // Build a proper File name with extension
      let name = asset.name;
      const urlExt = asset.file_url.split('?')[0].split('.').pop().toLowerCase();
      if (urlExt && urlExt.length <= 5 && !name.includes('.')) {
        name = name + '.' + urlExt;
      }
      const mime = asset.mime_type || blob.type || 'application/octet-stream';
      const file = new File([blob], name, { type: mime });

      if (_options.onSelect) {
        _options.onSelect(file, asset);
      }

      modal.hide();
    } catch (err) {
      const errorDiv = document.getElementById('mp-error');
      errorDiv.textContent  = `Impossible de charger le fichier : ${err.message}`;
      errorDiv.style.display = '';
    }
  }

  // ── Public API ─────────────────────────────────────────────────────────────

  function open(options) {
    _options = Object.assign({}, options);
    _ensureModal();
    const browse = !!_options.browse;
    document.getElementById('mp-choose').hidden = browse;
    document.querySelector(`#${MODAL_ID} [data-mp-choosing]`).hidden = browse;
    document.getElementById('mp-close').textContent = browse ? 'Fermer' : 'Annuler';
    document.getElementById('mp-ask').innerHTML = '';
    // L'onglet d'ouverture : la nature préférée si l'appelant en dit une, sinon ce qu'il filtre.
    _activeType = _options.prefer || _options.type || 'all';
    _activeExact = !!_options.prefer;          // une nature préférée est une nature EXACTE
    _tabsShown = false;

    // Reset state
    document.getElementById('mp-tabs').innerHTML = '';
    document.getElementById('mp-search-input').value = '';
    document.getElementById('mp-grid').innerHTML      = '';
    document.getElementById('mp-spinner').style.display = '';
    document.getElementById('mp-empty').style.display   = 'none';
    document.getElementById('mp-error').style.display   = 'none';
    document.getElementById('mp-load-more').style.display = 'none';
    document.getElementById('mp-count').textContent = '';
    _clearPreview();
    _tabInfo = {};
    _focusAfterLoad = null;
    // La card d'ajout s'ouvre D'EMBLÉE quand l'appelant le demande (`add: true` — « Ajouter une
    // voix » du synthesizer) ; sinon elle reste repliée derrière le bouton « Ajouter ».
    _showAdd(!!_options.add && !!document.getElementById('mp-add-toggle'));

    bootstrap.Modal.getOrCreateInstance(document.getElementById(MODAL_ID)).show();
    const files = _options.files || [];
    _load(1, true).then(() => { if (files.length) _receive(files); });   // les onglets disent les natures
  }

  return { open };
})();

// ⚠ Une `const` de haut niveau n'est PAS une propriété de `window` (binding lexical global) :
// `window.MediaPicker` valait `undefined`. Trois consommateurs le lisaient ainsi et sortaient EN
// SILENCE — la tuile Médiathèque de la card v4 (`wama-input-slots.js`) et le bouton médiathèque de
// `wama-modes.js` n'ont jamais rien ouvert (mesuré au navigateur le 2026-09-28) ; le studio le
// savait et contournait sur place (`wama-studio.js:414`). Exposé ici, une fois, pour tous.
window.MediaPicker = MediaPicker;
