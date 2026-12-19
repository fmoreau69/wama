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
 *   on(key)                 — la couche est-elle montrée ? (une clé inconnue : oui)
 *   set({key: bool})        — montrer / cacher, gardé au compte, tous les dessins redessinés
 *   setAll(keys, bool)      — « tout » / « rien » sur un ensemble de couches
 *   subscribe(fn)           — un dessin se redessine quand le choix change ; rend le désabonnement
 *   forBrick(brick)         — les couches qu'une brique déclare
 *   available(keys, dets)   — celles dont des détections portent la donnée (`needs`)
 *   bar(holder, keys, opts) — la barre de boutons (une couche, un bouton ; « tout », « rien »)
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
  var subscribers = [];

  function readConfig() {
    if (config) return config;
    var parsed = null;
    try {
      var source = page() && page().getElementById ? page().getElementById('wama-page-controls') : null;
      parsed = source ? JSON.parse(source.textContent) : null;
    } catch (e) { parsed = null; }
    config = (parsed && parsed.overlay) || {};
    config.layers = config.layers || [];
    config.bricks = config.bricks || {};
    config.groups = config.groups || {};
    return config;
  }

  /** Pour un test ou une page qui n'a pas le bloc : la configuration donnée en clair. */
  function configure(given) {
    config = null;
    chosen = null;
    var cfg = given || {};
    config = { layers: cfg.layers || [], bricks: cfg.bricks || {}, groups: cfg.groups || {},
               on: cfg.on || {}, set: cfg.set || {}, save_url: cfg.save_url || '' };
    return config;
  }

  function save(choices) {
    var url = readConfig().save_url;
    if (!url || !global.fetch) return;
    var app = global.WamaApp || {};
    var token = app.csrfToken ? app.csrfToken() : '';
    global.fetch(url, { method: 'POST', credentials: 'same-origin',
                        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token },
                        body: JSON.stringify({ layers: choices }) })
      .catch(function () { /* le choix vaut pour la page ; le compte le reprendra au prochain */ });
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

  function on(key) {
    return state()[key] !== false;
  }

  function notify() {
    subscribers = subscribers.filter(function (s) { return !s.gone; });
    subscribers.forEach(function (s) {
      try { s.fn(); } catch (e) { if (global.console) global.console.error('[WamaOverlayLayers]', e); }
    });
  }

  function set(choices) {
    var now = state();
    var changed = {};
    Object.keys(choices || {}).forEach(function (k) {
      var v = !!choices[k];
      if (now[k] !== v) { now[k] = v; changed[k] = v; }
    });
    if (!Object.keys(changed).length) return;
    save(changed);
    notify();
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

  /** La barre : un bouton par couche (son icône, son nom en bulle, `aria-pressed`), puis « tout » et
   *  « rien ». `keys` : les couches proposées ici (celles de la brique, réduites à ce que porte le
   *  document). `opts.inline` : posée dans une barre d'outils plutôt que sur l'image. Rend
   *  `{el, paint, setKeys}`. */
  function bar(holder, keys, opts) {
    var el = page().createElement('span');
    el.className = 'wama-overlay-display' + (opts && opts.inline ? ' is-inline' : '');
    var shown = (keys || []).slice();
    var buttons = [];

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
    }

    build();
    if (holder) holder.appendChild(el);
    var off = subscribe(function () {
      if (el.isConnected === false) { off(); return; }
      paint();
    });
    return { el: el, paint: paint, setKeys: setKeys };
  }

  global.WamaOverlayLayers = {
    on: on, set: set, setAll: setAll, subscribe: subscribe, layers: layers, forBrick: forBrick,
    available: available, bar: bar, configure: configure,
  };
})(window);
