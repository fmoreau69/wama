/**
 * WamaOverlayLayers — ce qu'un lecteur MONTRE par-dessus un média : les COUCHES d'une surcouche
 * (2026-12-19, `WAMA_VOLETS.md §3-ter`, « profil de surcouches » ; demande de Fabien : « universel,
 * uniforme, schéma-driven et commun à tout WAMA […] il ne sert pas seulement la vidéo »).
 *
 * Les couches sont DÉCLARÉES au serveur (`common/utils/overlay_layers.py` : le commun, puis ce
 * qu'une app ajoute) et chaque brique qui dessine déclare celles qu'elle sait dessiner
 * (`UIBrick.layers`). La page les sert avec ses contrôles (bloc `wama-page-controls`, clé
 * `overlay`) : rien n'est recopié ici. Le choix est celui du COMPTE (comme ses touches) : une couche
 * éteinte l'est sur toutes les surcouches de toutes les pages.
 *
 *   on(key, family)         — la couche est-elle montrée ? (une clé inconnue : oui) ; avec une
 *                             famille d'objets, ce que la famille en dit, sinon le choix de la couche
 *   set({key: bool}, family)— montrer / cacher, gardé au compte, tous les dessins redessinés ; avec
 *                             une famille, pour elle seule (`null` : le choix de la couche)
 *   setAll(keys, bool)      — « tout » / « rien » sur un ensemble de couches
 *   subscribe(fn)           — un dessin se redessine quand le choix change ; rend le désabonnement
 *   forBrick(brick)         — les couches qu'une brique déclare
 *   available(keys, dets)   — celles dont des détections portent la donnée (`needs`)
 *   familyOf(label)         — la famille d'objets d'une classe (`model_coverage.OBJECT_FAMILIES`)
 *   familiesIn(dets)        — les familles que des détections portent, dans l'ordre déclaré
 *   bar(holder, keys, opts) — la barre de boutons (une couche, un bouton ; « tout », « rien » ; et,
 *                             quand le document porte des familles d'objets, le panneau ci-dessous)
 *   panel(host, keys, opts) — le panneau « Affichage » : une section repliable par groupe de
 *                             couches, une colonne par famille d'objets, cases maîtresses dérivées
 *
 * Remplace le choix PAR NAVIGATEUR de `WamaPreviewOverlay` (`localStorage` 'wama.overlay.display',
 * 2026-11-28) : un choix qui y restait est repris une fois au compte, puis oublié.
 */
(function (global) {
  'use strict';

  var LEGACY_KEY = 'wama.overlay.display';
  // Le document de la page (une page réelle l'a sur `window` ; un banc sans navigateur, en global).
  function page() {
    return global.document || (typeof document !== 'undefined' ? document : null);
  }
  var config = null;
  var chosen = null;
  var familyChosen = null;
  var subscribers = [];

  function complete(cfg) {
    cfg.layers = cfg.layers || [];
    cfg.bricks = cfg.bricks || {};
    cfg.groups = cfg.groups || {};
    cfg.families = cfg.families || [];
    cfg.class_family = cfg.class_family || {};
    cfg.family_set = cfg.family_set || {};
    return cfg;
  }

  function readConfig() {
    if (config) return config;
    var parsed = null;
    try {
      var source = page() && page().getElementById ? page().getElementById('wama-page-controls') : null;
      parsed = source ? JSON.parse(source.textContent) : null;
    } catch (e) { parsed = null; }
    config = complete((parsed && parsed.overlay) || {});
    return config;
  }

  /** Pour un test ou une page qui n'a pas le bloc : la configuration donnée en clair. */
  function configure(given) {
    config = null;
    chosen = null;
    familyChosen = null;
    var cfg = given || {};
    config = complete({ layers: cfg.layers, bricks: cfg.bricks, groups: cfg.groups, on: cfg.on || {},
                        set: cfg.set || {}, save_url: cfg.save_url || '', families: cfg.families,
                        class_family: cfg.class_family, family_set: cfg.family_set });
    return config;
  }

  // Les envois partent UN par UN (2026-12-26) : la route fond chaque envoi dans le choix du compte
  // (lire, fondre, écrire) — deux envois partis dans le même instant se recouvraient et l'un était
  // perdu (vécu le 2026-12-24 sur le geste nocturne de la surcouche). Le suivant part quand le
  // précédent a répondu ; un `fetch` qui ne rend pas de promesse (banc) ne fait pas attendre.
  var outbox = [];
  var sending = false;

  function pump() {
    var body = outbox.shift();
    if (!body) { sending = false; return; }
    sending = true;
    var url = readConfig().save_url;
    var app = global.WamaApp || {};
    var token = app.csrfToken ? app.csrfToken() : '';
    var answer = null;
    try {
      answer = global.fetch(url, { method: 'POST', credentials: 'same-origin',
                                   headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token },
                                   body: JSON.stringify(body) });
    } catch (e) { answer = null; }
    // Un échec : le choix vaut pour la page ; le compte le reprendra au prochain.
    if (answer && typeof answer.then === 'function') answer.then(pump, pump);
    else pump();
  }

  function save(choices, family) {
    if (!readConfig().save_url || !global.fetch) return;
    var body = { layers: choices };
    if (family) body.family = family;
    outbox.push(body);
    if (!sending) pump();
  }

  // L'ancien choix par navigateur (2026-11-28) : repris une fois au compte s'il n'a rien posé.
  function takeLegacy(state) {
    var raw = null;
    try { raw = global.localStorage ? global.localStorage.getItem(LEGACY_KEY) : null; } catch (e) { raw = null; }
    if (!raw) return;
    var stored = null;
    try { stored = JSON.parse(raw); } catch (e) { stored = null; }
    var cfg = readConfig();
    var taken = {};
    if (stored && typeof stored === 'object' && !Object.keys(cfg.set || {}).length) {
      ['boxes', 'labels', 'confidence'].forEach(function (k) {
        if (stored[k] === false) { state[k] = false; taken[k] = false; }
      });
    }
    if (Object.keys(taken).length) save(taken);
    try { global.localStorage.removeItem(LEGACY_KEY); } catch (e) { /* rien à oublier */ }
  }

  function state() {
    if (!chosen) {
      chosen = Object.assign({}, readConfig().on || {});
      takeLegacy(chosen);
    }
    return chosen;
  }

  // Ce que le compte a posé FAMILLE PAR FAMILLE d'objets (2026-12-26) : `{famille: {couche: bool}}`,
  // seul ce qui s'écarte du choix de la couche.
  function familyState() {
    if (!familyChosen) {
      familyChosen = {};
      var given = readConfig().family_set || {};
      Object.keys(given).forEach(function (f) { familyChosen[f] = Object.assign({}, given[f]); });
    }
    return familyChosen;
  }

  function on(key, family) {
    if (family) {
      var own = familyState()[family];
      if (own && typeof own[key] === 'boolean') return own[key];
    }
    return state()[key] !== false;
  }

  function notify() {
    subscribers = subscribers.filter(function (s) { return !s.gone; });
    subscribers.forEach(function (s) {
      try { s.fn(); } catch (e) { if (global.console) global.console.error('[WamaOverlayLayers]', e); }
    });
  }

  // Applique un choix sans prévenir : rend ce qui a changé (`null` : la famille rend la couche).
  function apply(choices, family) {
    var changed = {};
    if (family) {
      var all = familyState();
      var own = all[family] || {};
      Object.keys(choices || {}).forEach(function (k) {
        var v = choices[k];
        if (v === null || v === undefined) {
          if (k in own) { delete own[k]; changed[k] = null; }
        } else if (own[k] !== !!v) { own[k] = !!v; changed[k] = !!v; }
      });
      if (Object.keys(own).length) all[family] = own; else delete all[family];
      return changed;
    }
    var now = state();
    Object.keys(choices || {}).forEach(function (k) {
      var v = !!choices[k];
      if (now[k] !== v) { now[k] = v; changed[k] = v; }
    });
    return changed;
  }

  /** Plusieurs choix en UN geste — `[[{couche: bool|null}, famille|null], …]` : gardés dans l'ordre,
   *  les dessins redessinés une fois. */
  function change(entries) {
    var any = false;
    (entries || []).forEach(function (entry) {
      var changed = apply(entry[0], entry[1] || null);
      if (Object.keys(changed).length) { any = true; save(changed, entry[1] || null); }
    });
    if (any) notify();
  }

  function set(choices, family) {
    change([[choices, family || null]]);
  }

  function setAll(keys, value) {
    var choices = {};
    (keys || []).forEach(function (k) { choices[k] = !!value; });
    set(choices);
  }

  function subscribe(fn) {
    var entry = { fn: fn, gone: false };
    subscribers.push(entry);
    return function () { entry.gone = true; };
  }

  function layers(keys) {
    var wanted = keys ? keys.slice() : null;
    var declared = readConfig().layers;
    if (!wanted) return declared.slice();
    return declared.filter(function (l) { return wanted.indexOf(l.key) >= 0; });
  }

  function forBrick(brick) {
    return (readConfig().bricks[brick] || []).slice();
  }

  /** Les couches de `keys` dont la donnée est PORTÉE : sans `needs`, toujours ; sinon au moins une
   *  détection de `dets` (liste, ou liste de listes — les images d'un document) a l'un des champs. */
  function available(keys, dets) {
    var seen = {};
    (function walk(list, depth) {
      (list || []).forEach(function (d) {
        if (Array.isArray(d)) { if (depth < 2) walk(d, depth + 1); return; }
        if (d && typeof d === 'object') {
          Object.keys(d).forEach(function (f) {
            if (d[f] != null && !(Array.isArray(d[f]) && !d[f].length)) seen[f] = true;
          });
        }
      });
    })(dets, 0);
    return layers(keys).filter(function (l) {
      return !(l.needs || []).length || l.needs.some(function (f) { return seen[f]; });
    }).map(function (l) { return l.key; });
  }

  // ── Les FAMILLES d'objets (2026-12-26, `model_coverage.OBJECT_FAMILIES`) ────────────────────
  // Une détection se range sous la famille de sa classe ; la table vient du serveur (chaque classe
  // et ses alias, normalisés comme `model_coverage.normaliser_classe`).
  function familyOf(label) {
    var n = String(label || '').trim().toLowerCase().replace(/[_\-]+/g, ' ');
    return n ? (readConfig().class_family[n] || null) : null;
  }

  function familyDecl(key) {
    var found = null;
    readConfig().families.forEach(function (f) { if (f.key === key) found = f; });
    return found;
  }

  /** Les familles que portent des détections (liste, ou liste de listes), dans l'ordre déclaré. */
  function familiesIn(dets) {
    var seen = {};
    (function walk(list, depth) {
      (list || []).forEach(function (d) {
        if (Array.isArray(d)) { if (depth < 2) walk(d, depth + 1); return; }
        if (!d || typeof d !== 'object') return;
        var f = familyOf(d.stable_class || d.class_name || d.label);
        if (f) seen[f] = true;
      });
    })(dets, 0);
    return readConfig().families.filter(function (f) { return seen[f.key]; })
      .map(function (f) { return f.key; });
  }

  // Le panneau « Affichage » ouvert depuis une barre (2026-12-26) : UN par page, au premier plan
  // (`popover`, comme les menus de `wama-app-base.js` — un aperçu est souvent plus petit que lui). Il vit
  // dans la fenêtre (`.modal`, qui tient le clavier) ou la page, jamais dans l'aperçu, qu'un traitement en
  // cours remplace à chaque partiel. `{el, panel, root, owner}` — `owner` : la barre qui l'a ouvert.
  var sheet = null;

  function sheetOpen() {
    return !!(sheet && sheet.el.matches(':popover-open'));
  }

  function overlaySheet() {
    if (sheet) return sheet;
    var el = page().createElement('div');
    el.className = 'wama-overlay-sheet';
    el.setAttribute('popover', 'auto');
    // Ce qui se passe dans le panneau n'est pas un geste sur l'aperçu, ni une touche de la fenêtre.
    ['click', 'dblclick', 'pointerdown'].forEach(function (type) {
      el.addEventListener(type, function (e) { e.stopPropagation(); });
    });
    el.addEventListener('keydown', function (e) {
      e.stopPropagation();
      if (e.key === 'Escape' && el.hidePopover) el.hidePopover();
    });
    sheet = { el: el, panel: panel(el, [], { storageKey: 'wama.overlay.sections' }), root: null, owner: null };
    return sheet;
  }

  /** La barre : un bouton par couche (son icône, son nom en bulle, `aria-pressed`), puis « tout » et
   *  « rien ». `keys` : les couches proposées ici (celles de la brique, réduites à ce que porte le
   *  document). `opts.inline` : posée dans une barre d'outils plutôt que sur l'image. Quand le
   *  document porte des familles d'objets (`setFamilies`, 2026-12-26), un bouton de plus ouvre le
   *  panneau « Affichage » (`panel`) au premier plan : les mêmes couches, famille par famille. Rend
   *  `{el, paint, setKeys, setFamilies}`. */
  function bar(holder, keys, opts) {
    var el = page().createElement('span');
    el.className = 'wama-overlay-display' + (opts && opts.inline ? ' is-inline' : ' wama-reveal');
    var shown = (keys || []).slice();
    var buttons = [];
    var families = [];
    var closing = false;   // le bouton pressé panneau ouvert : le navigateur le ferme avant le clic

    function rootOf() {
      return (el.closest && el.closest('.modal')) || page().body;
    }

    function openSheet(anchor) {
      var s = overlaySheet(), wasClosing = closing;
      closing = false;
      if (!s.el.showPopover) return;
      if (sheetOpen()) { s.el.hidePopover(); return; }
      if (wasClosing) return;
      var root = rootOf();
      if (s.root !== root) { root.appendChild(s.el); s.root = root; }
      s.owner = el;
      s.panel.setKeys(shown);
      s.panel.setFamilies(families);
      s.el.showPopover();
      var at = anchor.getBoundingClientRect(), box = s.el.getBoundingClientRect();
      var view = page().documentElement;
      var room = 8;
      var top = at.bottom + 4 + box.height > view.clientHeight ? at.top - 4 - box.height : at.bottom + 4;
      s.el.style.left = Math.max(room, Math.min(at.left, view.clientWidth - box.width - room)) + 'px';
      s.el.style.top = Math.max(room, top) + 'px';
    }

    // L'aperçu d'un traitement en cours est refait à chaque partiel, sa barre avec : le panneau resté
    // ouvert passe à la barre qui remplace la sienne, au lieu de se fermer sous la main.
    function adoptSheet() {
      if (!families.length || !sheetOpen() || sheet.owner === el) return;
      if (sheet.owner.isConnected !== false || rootOf() !== sheet.root) return;
      sheet.owner = el;
      sheet.panel.setKeys(shown);
      sheet.panel.setFamilies(families);
    }

    function button(key, icon, title, onClick) {
      var b = page().createElement('button');
      b.type = 'button';
      if (key) b.setAttribute('data-display', key);
      b.title = title;
      b.setAttribute('aria-label', title);
      b.innerHTML = '<i class="fas ' + icon + '"></i>';
      b.addEventListener('click', function (e) {
        e.preventDefault();
        e.stopPropagation();
        onClick();
      });
      return b;
    }

    function build() {
      el.textContent = '';
      buttons = [];
      layers(shown).forEach(function (l) {
        var b = button(l.key, l.icon, l.label + (l.description ? ' — ' + l.description : ''),
                       function () { var c = {}; c[l.key] = !on(l.key); set(c); });
        buttons.push({ key: l.key, el: b });
        el.appendChild(b);
      });
      if (shown.length > 1) {
        el.appendChild(button('', 'fa-eye', 'Tout montrer', function () { setAll(shown, true); }));
        el.appendChild(button('', 'fa-eye-slash', 'Ne rien montrer', function () { setAll(shown, false); }));
      }
      if (families.length && shown.length) {
        var more = button('', 'fa-sliders', "Affichage, famille d'objets par famille", function () { openSheet(more); });
        more.setAttribute('data-overlay-panel', '');
        more.addEventListener('pointerdown', function () {
          closing = sheetOpen() && sheet.owner === el;
        });
        el.appendChild(more);
      }
      paint();
    }

    function paint() {
      buttons.forEach(function (entry) {
        var isOn = on(entry.key);
        entry.el.setAttribute('aria-pressed', isOn ? 'true' : 'false');
        entry.el.className = isOn ? '' : 'is-off';
      });
    }

    function setKeys(next) {
      var same = next.length === shown.length && next.every(function (k, i) { return k === shown[i]; });
      if (same) return;
      shown = next.slice();
      build();
      adoptSheet();
    }

    function setFamilies(next) {
      var same = next.length === families.length && next.every(function (k, i) { return k === families[i]; });
      if (same) return;
      families = next.slice();
      build();
      adoptSheet();
    }

    build();
    if (holder) holder.appendChild(el);
    var off = subscribe(function () {
      if (el.isConnected === false) { off(); return; }
      paint();
    });
    return { el: el, paint: paint, setKeys: setKeys, setFamilies: setFamilies };
  }

  function readOpen(key) {
    if (!key) return {};
    try { return JSON.parse(global.localStorage.getItem(key) || '{}') || {}; } catch (e) { return {}; }
  }

  function writeOpen(key, value) {
    if (!key) return;
    try { global.localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* le choix vaut pour la page */ }
  }

  /** Le panneau « Affichage » (2026-12-26, demande de Fabien : les noms écrits en clair, rangés
   *  comme le panneau des bascules, `WamaFeatureFlags`) : une section repliable par GROUPE de couches
   *  (Détection, Mesures, Vue — `overlay_layers.GROUPS`), une ligne par couche, une colonne « Tous »
   *  puis une par FAMILLE d'objets que le document porte. Les cases maîtresses ne gardent rien :
   *  elles se DÉRIVENT de leurs cases (cochée quand toutes le sont, mixte sinon) et les règlent
   *  toutes — celle d'une section, d'une ligne (« Tous » : le choix de la couche, les écarts des
   *  familles effacés) ou d'une colonne. Une case de famille égale au choix de la couche n'est pas
   *  gardée comme un écart.
   *    opts.families   — les familles en colonnes (`familiesIn` du document) ; aucune : une colonne
   *    opts.storageKey — où le navigateur retient les sections ouvertes
   *    opts.confidence — {value, min, max, step, onInput(v)} : la section « Filtre » (la confiance
   *                      minimale montrée, réglée par la page)
   *  Rend `{el, paint, setKeys, setFamilies, setConfidence}`. */
  function panel(host, keys, opts) {
    opts = opts || {};
    var d = page();
    var el = d.createElement('div');
    el.className = 'wama-overlay-panel small';
    var shown = (keys || []).slice();
    var families = (opts.families || []).slice();
    var painters = [];
    var confidence = null;

    function columns() {
      return families.map(familyDecl).filter(Boolean);
    }

    function cells(group, fam) {
      var cols = fam ? [familyDecl(fam)] : columns();
      var out = [];
      layers(shown).filter(function (l) { return !group || (l.group || 'detection') === group; })
        .forEach(function (l) {
          if (!cols.length) out.push(on(l.key));
          else cols.forEach(function (f) { if (f) out.push(on(l.key, f.key)); });
        });
      return { on: out.filter(Boolean).length, total: out.length };
    }

    // Combien de colonnes montrent une couche (sans famille en colonne : la couche elle-même).
    function rowOn(key) {
      var cols = columns();
      if (!cols.length) return on(key) ? 1 : 0;
      return cols.filter(function (f) { return on(key, f.key); }).length;
    }

    // « Tous » d'une couche : le choix de la couche, et les écarts de TOUTES les familles effacés.
    function rowEntries(key, value) {
      var entries = [[{}, null]];
      entries[0][0][key] = value;
      var own = familyState();
      Object.keys(own).forEach(function (f) {
        if (key in own[f]) { var c = {}; c[key] = null; entries.push([c, f]); }
      });
      return entries;
    }

    function cellEntry(key, fam, value) {
      var c = {};
      c[key] = value === on(key) ? null : value;
      return [c, fam];
    }

    function checkbox(attrs, title, onClick) {
      var cb = d.createElement('input');
      cb.type = 'checkbox';
      Object.keys(attrs).forEach(function (k) { cb.setAttribute(k, attrs[k]); });
      if (title) cb.title = title;
      cb.addEventListener('click', function (e) {
        e.stopPropagation();
        onClick();
        paint();   // la case montre l'état DÉRIVÉ, pas le clic
      });
      return cb;
    }

    function paintMaster(cb, state, count) {
      cb.checked = state.total > 0 && state.on === state.total;
      cb.indeterminate = state.on > 0 && state.on < state.total;
      if (count) count.textContent = state.on + '/' + state.total;
    }

    function cell(content) {
      var td = d.createElement('td');
      td.className = 'text-center px-1';
      if (content) td.appendChild(content);
      return td;
    }

    function section(group, label) {
      var mine = layers(shown).filter(function (l) { return (l.group || 'detection') === group; });
      if (!mine.length) return;
      var opened = readOpen(opts.storageKey);
      var box = d.createElement('details');
      box.className = 'mb-1';
      box.open = group in opened ? !!opened[group] : true;
      var head = d.createElement('summary');
      head.className = 'fw-semibold text-info mt-1 mb-1';
      head.style.cursor = 'pointer';
      var master = checkbox({ 'data-group': group }, 'Tout montrer ou tout cacher dans cette section',
        function () {
          var now = cells(group);
          var value = now.on < now.total;
          var entries = [];
          mine.forEach(function (l) { entries = entries.concat(rowEntries(l.key, value)); });
          change(entries);
        });
      master.className = 'me-1';
      var count = d.createElement('span');
      count.className = 'text-secondary fw-normal ms-1';
      head.appendChild(master);
      head.appendChild(d.createTextNode(label));
      head.appendChild(count);
      box.appendChild(head);
      painters.push(function () { paintMaster(master, cells(group), count); });

      var table = d.createElement('table');
      table.className = 'table table-sm table-borderless mb-1 align-middle';
      var cols = columns();
      if (cols.length) {
        var tr = d.createElement('tr');
        tr.appendChild(cell(null));
        var all = d.createElement('span');
        all.textContent = 'Tous';
        all.title = 'Tous les objets : le choix de la couche';
        tr.appendChild(cell(all));
        cols.forEach(function (f) {
          var colMaster = checkbox({ 'data-group': group, 'data-column': f.key },
            'Tout montrer ou tout cacher pour « ' + f.label + ' » dans cette section', function () {
              var now = cells(group, f.key);
              var value = now.on < now.total;
              change(mine.map(function (l) { return cellEntry(l.key, f.key, value); }));
            });
          var head2 = d.createElement('label');
          head2.className = 'd-flex flex-column align-items-center';
          head2.title = f.label + (f.description ? ' — ' + f.description : '');
          var name = d.createElement('span');
          name.innerHTML = '<i class="fas ' + f.icon + ' me-1"></i>';
          name.appendChild(d.createTextNode(f.label));
          head2.appendChild(name);
          head2.appendChild(colMaster);
          painters.push(function () { paintMaster(colMaster, cells(group, f.key)); });
          tr.appendChild(cell(head2));
        });
        table.appendChild(tr);
      }
      mine.forEach(function (l) {
        var row = d.createElement('tr');
        var name = d.createElement('td');
        name.className = 'pe-1';
        name.textContent = l.label;
        name.title = l.description || '';
        row.appendChild(name);
        var global2 = checkbox({ 'data-layer': l.key, 'data-family': '' },
          cols.length ? 'Tous les objets' : (l.description || l.label), function () {
            change(rowEntries(l.key, rowOn(l.key) < (cols.length || 1)));
          });
        row.appendChild(cell(global2));
        painters.push(function () { paintMaster(global2, { on: rowOn(l.key), total: cols.length || 1 }); });
        cols.forEach(function (f) {
          var cb = checkbox({ 'data-layer': l.key, 'data-family': f.key }, l.label + ' — ' + f.label,
            function () { change([cellEntry(l.key, f.key, !on(l.key, f.key))]); });
          painters.push(function () { cb.checked = on(l.key, f.key); });
          row.appendChild(cell(cb));
        });
        table.appendChild(row);
      });
      box.appendChild(table);
      box.addEventListener('toggle', function () {
        var kept = readOpen(opts.storageKey);
        kept[group] = box.open;
        writeOpen(opts.storageKey, kept);
      });
      el.appendChild(box);
    }

    function filterSection() {
      var c = opts.confidence;
      if (!c) return;
      var box = d.createElement('details');
      box.className = 'mb-1';
      box.open = true;
      var head = d.createElement('summary');
      head.className = 'fw-semibold text-info mt-1 mb-1';
      head.style.cursor = 'pointer';
      head.textContent = 'Filtre';
      box.appendChild(head);
      var row = d.createElement('label');
      row.className = 'd-flex align-items-center gap-2 ms-3';
      row.title = c.title || 'Les détections moins sûres ne sont pas montrées (sans nouvelle analyse).';
      row.appendChild(d.createTextNode('Confiance ≥'));
      var range = d.createElement('input');
      range.type = 'range';
      range.setAttribute('data-filter', 'confidence');
      range.min = String(c.min != null ? c.min : 0);
      range.max = String(c.max != null ? c.max : 1);
      range.step = String(c.step != null ? c.step : 0.05);
      var value = d.createElement('span');
      value.className = 'text-secondary';
      function show(v) {
        range.value = String(v);
        value.textContent = Math.round(Number(v) * 100) + ' %';
      }
      range.addEventListener('input', function () {
        show(range.value);
        if (c.onInput) c.onInput(parseFloat(range.value) || 0);
      });
      row.appendChild(range);
      row.appendChild(value);
      box.appendChild(row);
      el.appendChild(box);
      confidence = show;
      show(c.value != null ? c.value : 0);
    }

    function build() {
      el.textContent = '';
      painters = [];
      var legend = d.createElement('div');
      legend.className = 'text-secondary mb-1';
      legend.textContent = 'La case d’une section, de « Tous » ou d’une famille les règle toutes.';
      el.appendChild(legend);
      var groups = readConfig().groups || {};
      var order = Object.keys(groups);
      layers(shown).forEach(function (l) {
        var g = l.group || 'detection';
        if (order.indexOf(g) < 0) order.push(g);
      });
      order.forEach(function (g) { section(g, groups[g] || g); });
      filterSection();
      paint();
    }

    function paint() {
      painters.forEach(function (p) { p(); });
    }

    function same(a, b) {
      return a.length === b.length && a.every(function (k, i) { return k === b[i]; });
    }

    build();
    if (host) host.appendChild(el);
    var off = subscribe(function () {
      if (el.isConnected === false) { off(); return; }
      paint();
    });
    return {
      el: el, paint: paint,
      setKeys: function (next) { if (!same(next, shown)) { shown = next.slice(); build(); } },
      setFamilies: function (next) { if (!same(next, families)) { families = next.slice(); build(); } },
      setConfidence: function (v) { if (confidence) confidence(v); },
    };
  }

  global.WamaOverlayLayers = {
    on: on, set: set, change: change, setAll: setAll, subscribe: subscribe, layers: layers,
    forBrick: forBrick, available: available, familyOf: familyOf, familiesIn: familiesIn, bar: bar,
    panel: panel, configure: configure,
  };
})(window);
