/**
 * WamaPreviewOverlay — ce qui se superpose à un aperçu.
 *
 * Né le 2026-10-05 (demande de Fabien : voir la détection de l'anonymizer APRÈS le traitement,
 * et la comparer au floutage « comme le mode comparaison des autres apps ») :
 *
 *   • `attach(mediaEl, overlay)` — dessine un document `detections` (type de donnée commun,
 *     `common/utils/detections.py` : boîtes, contours, libellés) par-dessus une image ou une
 *     vidéo, sur l'image que la vidéo MONTRE. Rien n'est réencodé : la vue « Détection » est
 *     l'entrée + le document, dessinés dans le navigateur. `overlay` = { url | doc, thresholds }
 *     (servi par la face d'aperçu de l'app, `preview_utils` ; `doc` : un document donné EN LIGNE,
 *     l'image « Pendant » et ses détections).
 *
 * CE QU'ON AFFICHE (2026-11-28, décision de Fabien : « Quoi afficher » quitte les réglages de la
 * card) : boîtes, libellés, confiance sont des options d'AFFICHAGE de la surcouche — trois bascules
 * posées sur elle, gardées par navigateur (`localStorage`), les mêmes pour toutes les surcouches de
 * la page (volet, visionneuse, Comparer, face « Pendant »). Elles ne changent rien au fichier rendu.
 *
 * L'image montrée, et pas l'instant de lecture (2026-11-05) : le navigateur rappelle à chaque image
 * envoyée à l'écran avec SON instant (`requestVideoFrameCallback`, `mediaTime`), noté, et la
 * surcouche se dessine dans la même mise à jour, par la boucle du rendu qui suit le rappel (dessiner
 * dans le rappel même désaccordait Comparer en HD, banc du 2026-11-07). `currentTime` avance ENTRE
 * deux images : mesuré sur le banc de
 * l'aperçu (vidéos dont chaque image porte son numéro), la boîte ne tombait sur l'image montrée
 * qu'une fois sur deux à 25 i/s, presque toujours une image en retard — juste au ralenti seulement.
 * Une surcouche suit l'image de SA vidéo, jamais l'axe (`wama-axis.js`) : un suiveur peut être à
 * quelques dizaines de millisecondes de l'axe.
 *
 * Comparer (deux vidéos ensemble) n'est plus ici : les deux vidéos SUIVENT l'axe de temps commun
 * (`WamaMediaPreview.compareView`) — `syncVideos`, qui calait la seconde sur la première au-delà de
 * 120 ms, est retiré le 2026-11-05.
 *
 * Les fonctions pures (`frameAt`, `presentedFrameAt`, `contentRect`) sont gardées en V8
 * (`tests_cap_from_js`).
 */
(function (global) {
  'use strict';

  var cache = {};

  function load(url) {
    if (!cache[url]) {
      cache[url] = fetch(url, { credentials: 'same-origin' })
        .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
        .then(function (doc) {
          var by = {};
          (doc.frames || []).forEach(function (f) { by[f.i] = f.d || []; });
          doc._byFrame = by;
          return doc;
        });
    }
    return cache[url];
  }

  // L'indice de frame d'un instant de lecture (une image : toujours 0).
  function frameAt(doc, seconds) {
    if (!doc || doc.media !== 'video' || !doc.fps) return 0;
    return Math.max(0, Math.floor((seconds || 0) * doc.fps + 1e-6));
  }

  // L'indice de l'image PRÉSENTÉE, dont l'instant est le sien (`mediaTime` d'un rappel d'image) :
  // l'ARRONDI, pas la partie entière — un instant d'image arrondi par le lecteur (au µs) tombe
  // parfois juste sous `i / fps`, et `frameAt` rendrait l'image d'avant.
  function presentedFrameAt(doc, mediaTime) {
    if (!doc || doc.media !== 'video' || !doc.fps) return 0;
    return Math.max(0, Math.round((mediaTime || 0) * doc.fps));
  }

  // Où l'image est RÉELLEMENT dessinée dans l'élément (`object-fit: contain`, bandes comprises).
  function contentRect(boxW, boxH, naturalW, naturalH) {
    if (!naturalW || !naturalH || !boxW || !boxH) return { x: 0, y: 0, scale: 1 };
    var scale = Math.min(boxW / naturalW, boxH / naturalH);
    return { x: (boxW - naturalW * scale) / 2, y: (boxH - naturalH * scale) / 2, scale: scale };
  }

  var SEEN = '#ffc800';
  // Une détection DÉDUITE (interpolée entre deux relevées) : grise, en pointillé, sans confiance —
  // ce que le dessin côté serveur montrait jusqu'au 2026-11-28 (`detections.draw`, retiré).
  var DEDUCED = '#b4b4b4';

  // ── Les options d'AFFICHAGE, par navigateur ──────────────────────────────────────────────
  var DISPLAY_KEY = 'wama.overlay.display';
  var DISPLAY = [{ key: 'boxes', icon: 'fa-vector-square', label: 'Boîtes' },
                 { key: 'labels', icon: 'fa-tag', label: 'Libellés' },
                 { key: 'confidence', icon: 'fa-percent', label: 'Confiance' }];
  var display = null;
  var renderers = [];

  // Tout est montré par défaut ; un stockage absent, bloqué ou illisible ne change rien.
  function readDisplay(raw) {
    var out = { boxes: true, labels: true, confidence: true };
    var stored = null;
    try { stored = raw ? JSON.parse(raw) : null; } catch (e) { stored = null; }
    if (stored && typeof stored === 'object') {
      DISPLAY.forEach(function (o) { if (stored[o.key] === false) out[o.key] = false; });
    }
    return out;
  }

  function displayOptions() {
    if (!display) {
      var raw = null;
      try { raw = global.localStorage ? global.localStorage.getItem(DISPLAY_KEY) : null; } catch (e) { raw = null; }
      display = readDisplay(raw);
    }
    return display;
  }

  function setDisplay(key, on) {
    displayOptions()[key] = !!on;
    try { if (global.localStorage) global.localStorage.setItem(DISPLAY_KEY, JSON.stringify(display)); } catch (e) { /* par navigateur, sans garantie */ }
    renderers = renderers.filter(function (r) { return r.alive(); });
    renderers.forEach(function (r) { r.render(); });
  }

  // Les trois bascules, posées sur la surcouche ; chacune dit son état (`aria-pressed`).
  function displayBar(holder) {
    var bar = document.createElement('span');
    bar.className = 'wama-overlay-display';
    var buttons = [];
    function paint() {
      var now = displayOptions();
      buttons.forEach(function (entry) {
        var on = now[entry.key] !== false;
        entry.el.setAttribute('aria-pressed', on ? 'true' : 'false');
        entry.el.className = on ? '' : 'is-off';
      });
    }
    DISPLAY.forEach(function (o) {
      var b = document.createElement('button');
      b.type = 'button';
      buttons.push({ key: o.key, el: b });
      b.setAttribute('data-display', o.key);
      b.title = o.label;
      b.setAttribute('aria-label', o.label);
      b.innerHTML = '<i class="fas ' + o.icon + '"></i>';
      b.addEventListener('click', function (e) {
        e.preventDefault();
        e.stopPropagation();
        setDisplay(o.key, displayOptions()[o.key] === false);
      });
      bar.appendChild(b);
    });
    holder.appendChild(bar);
    paint();
    return paint;
  }

  // Une détection SOUS le seuil de floutage de sa classe (2026-11-25) — la jumelle de
  // `detections.threshold_of` : `thresholds` = `detections.threshold_payload` ({threshold, classes,
  // names}), servi avec la surcouche ou la page. Sans seuils, ou sans confiance : jamais sous lui.
  function commonLabel(label, names) {
    var n = String(label || '').trim().toLowerCase().replace(/[_\-]+/g, ' ');
    return (names && names[n]) || n;
  }
  // Un objet SUIVI se juge à sa confiance d'objet (`object_conf`, 2026-11-26) — la jumelle de
  // `detections.confident`.
  function belowThreshold(d, thresholds) {
    if (!thresholds || !d) return false;
    var conf = d.object_conf != null ? d.object_conf : d.conf;
    if (conf == null) return false;
    var own = (thresholds.classes || {})[commonLabel(d.label, thresholds.names)];
    var limit = own != null ? own : (thresholds.threshold || 0);
    return Number(conf) < limit - 1e-9;
  }

  function draw(ctx, found, rect, opts) {
    ctx.lineWidth = 2;
    ctx.font = '12px sans-serif';
    (found || []).forEach(function (d) {
      // Ce qui ne sera pas flouté reste montré (sa confiance aussi), en pointillé et estompé.
      var below = belowThreshold(d, opts.thresholds);
      var deduced = !!d.interpolated;
      var color = deduced ? DEDUCED : SEEN;
      var fill = deduced ? 'rgba(180, 180, 180, 0.25)' : 'rgba(255, 200, 0, 0.25)';
      ctx.strokeStyle = color;
      ctx.fillStyle = fill;
      if (ctx.setLineDash) ctx.setLineDash(below || deduced ? [3, 3] : []);
      ctx.globalAlpha = below ? 0.55 : 1;
      (d.polygons || []).forEach(function (poly) {
        if (!poly.length) return;
        ctx.beginPath();
        poly.forEach(function (p, i) {
          var x = rect.x + p[0] * rect.scale, y = rect.y + p[1] * rect.scale;
          if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        });
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      });
      var b = d.box || [0, 0, 0, 0];
      var x1 = rect.x + b[0] * rect.scale, y1 = rect.y + b[1] * rect.scale;
      if (opts.boxes !== false) {
        ctx.strokeRect(x1, y1, (b[2] - b[0]) * rect.scale, (b[3] - b[1]) * rect.scale);
      }
      var text = [opts.labels !== false ? d.label : '',
                  opts.confidence !== false && !deduced && d.conf != null ? Number(d.conf).toFixed(2) : '']
        .filter(Boolean).join(' ');
      if (text) {
        ctx.fillStyle = color;
        ctx.fillText(text, x1, Math.max(12, y1 - 4));
        ctx.fillStyle = fill;
      }
    });
    if (ctx.setLineDash) ctx.setLineDash([]);
    ctx.globalAlpha = 1;
  }

  /**
   * SUIT l'image qu'un média MONTRE (2026-11-15, sorti d'`attach` pour la page de correction des
   * détections d'une vidéo, brique `image_boxes` — la même règle, écrite une fois) : `render()` est
   * rappelé à chaque image présentée — dans la boucle du rendu pendant la lecture, tout de suite à
   * l'arrêt — et `index()` rend l'indice de cette image dans le document que rend `getDoc()`
   * (toujours 0 pour une image fixe). Rend `{index, state}`.
   */
  function follow(mediaEl, getDoc, render) {
    var state = { raf: null, presented: null, settled: false };
    var video = mediaEl.tagName === 'VIDEO';
    var frames = video && typeof mediaEl.requestVideoFrameCallback === 'function';

    // L'image notée est-elle celle que montre un média POSÉ à `t` — son instant dans l'image qui
    // contient `t`, à la précision d'un conteneur près (2 ms) ?
    function shows(mediaTime, t) {
      var doc = getDoc();
      var fps = doc && doc.fps;
      if (!fps) return true;
      return mediaTime <= t + 0.002 && mediaTime > t - 1 / fps - 0.002;
    }

    function index() {
      if (!video) return 0;
      if (frames && state.presented != null) {
        // À l'arrêt, après un positionnement : le navigateur ne rappelle pas toujours l'image qu'il
        // vient de poser (mesuré sous charge, 2026-11-12 : la vidéo montre l'image 206, son dernier
        // rappel dit 208, celui de la lecture d'avant la pause). Une image notée qui ne peut pas
        // être celle du temps du média est périmée : le temps du média dit l'image.
        if (state.settled && mediaEl.paused && !mediaEl.seeking
            && !shows(state.presented, mediaEl.currentTime)) {
          return frameAt(getDoc(), mediaEl.currentTime);
        }
        return presentedFrameAt(getDoc(), state.presented);
      }
      return frameAt(getDoc(), mediaEl.currentTime);
    }

    // La boucle du rendu pendant la lecture — sur l'image présentée, ou sans rappel d'image
    // (navigateur ancien) sur `currentTime`.
    function loop() {
      render();
      if (video && !mediaEl.paused && !mediaEl.ended) state.raf = global.requestAnimationFrame(loop);
      else state.raf = null;
    }

    // Avec : chaque image montrée est NOTÉE ; on dessine dans la boucle du rendu (le rappel passe
    // avant elle au même rendu), et à l'arrêt tout de suite (une image posée par un positionnement).
    // ⚠ Dessiner DANS le rappel désaccordait les deux vidéos de Comparer en HD (même image 68 %
    // du temps contre 92 % en dessinant au rendu, horloges égales — banc du 2026-11-07).
    function onFrame(now, meta) {
      state.presented = meta && typeof meta.mediaTime === 'number' ? meta.mediaTime : null;
      if (mediaEl.paused) render();
      mediaEl.requestVideoFrameCallback(onFrame);
    }

    ['loadedmetadata', 'loadeddata', 'load'].concat(frames ? [] : ['seeked', 'timeupdate'])
      .forEach(function (ev) { mediaEl.addEventListener(ev, render); });
    if (frames) {
      mediaEl.requestVideoFrameCallback(onFrame);
      // Posé à l'arrêt : on redessine même sans rappel d'image (il ne vient pas toujours).
      mediaEl.addEventListener('seeked', function () {
        if (!mediaEl.paused) return;
        state.settled = true;
        render();
      });
    }
    if (video) mediaEl.addEventListener('play', function () {
      state.settled = false;
      if (!state.raf) loop();
    });
    return { index: index, state: state };
  }

  // Un document donné en ligne, indexé par image comme un document chargé.
  function indexed(doc) {
    var by = {};
    ((doc && doc.frames) || []).forEach(function (f) { by[f.i] = f.d || []; });
    return Object.assign({}, doc, { _byFrame: by });
  }

  function attach(mediaEl, overlay) {
    if (!mediaEl || !overlay || !(overlay.url || overlay.doc) || mediaEl._wamaOverlay) return;
    var holder = document.createElement('span');
    holder.className = 'wama-preview-overlay';
    holder.style.cssText = 'position:relative;display:inline-block;max-width:100%;line-height:0;';
    mediaEl.parentNode.insertBefore(holder, mediaEl);
    holder.appendChild(mediaEl);
    var canvas = document.createElement('canvas');
    canvas.style.cssText = 'position:absolute;left:0;top:0;pointer-events:none;';
    holder.appendChild(canvas);
    var doc = null;
    var video = mediaEl.tagName === 'VIDEO';

    function render() {
      var w = mediaEl.clientWidth, h = mediaEl.clientHeight;
      if (canvas.width !== w) canvas.width = w;
      if (canvas.height !== h) canvas.height = h;
      canvas.style.width = w + 'px';
      canvas.style.height = h + 'px';
      var ctx = canvas.getContext('2d');
      ctx.clearRect(0, 0, w, h);
      if (!doc) return;
      var nw = video ? mediaEl.videoWidth : mediaEl.naturalWidth;
      var nh = video ? mediaEl.videoHeight : mediaEl.naturalHeight;
      // Le document est en pixels de la SOURCE (sa largeur) : l'échelle part de là.
      var rect = contentRect(w, h, nw, nh);
      if (doc.width && nw) rect.scale *= nw / doc.width;
      var now = displayOptions();
      draw(ctx, doc._byFrame[shown.index()], rect,
           { thresholds: overlay.thresholds, boxes: now.boxes, labels: now.labels,
             confidence: now.confidence });
    }

    var shown = follow(mediaEl, function () { return doc; }, render);
    mediaEl._wamaOverlay = shown.state;
    var paintBar = displayBar(holder);
    renderers.push({ alive: function () { return holder.isConnected !== false; },
                     render: function () { paintBar(); render(); } });
    if (overlay.doc) { doc = indexed(overlay.doc); render(); }
    else load(overlay.url).then(function (loaded) { doc = loaded; render(); })
      .catch(function () { holder.title = 'Détections indisponibles'; });
    if (global.ResizeObserver) new global.ResizeObserver(render).observe(mediaEl);
  }

  global.WamaPreviewOverlay = {
    attach: attach, follow: follow, frameAt: frameAt, presentedFrameAt: presentedFrameAt,
    contentRect: contentRect, belowThreshold: belowThreshold,
    displayOptions: displayOptions, setDisplay: setDisplay, readDisplay: readDisplay, draw: draw,
  };
})(window);
