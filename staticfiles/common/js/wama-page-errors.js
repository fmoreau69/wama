/*
 * wama-page-errors.js — ce que la page voit ÉCHOUER, posté pour l'assistant (2026-12-01,
 * `WAMA_HARNESS §9` T4).
 *
 * Tour 940 (25/11) : « l'avatar ne charge plus » — l'assistant ne voyait ni l'image en échec ni
 * l'exception de la page. Ce script relève, dès le haut de la page (monté en tête par `base.html`
 * pour un compte connecté, avant tout autre script) :
 *   - un script qui lève (`error` de la fenêtre),
 *   - une image, une vidéo, un son, un script ou une feuille qui ne se charge pas (`error` en
 *     phase de CAPTURE : il ne remonte pas),
 *   - une promesse rejetée sans rattrapage (`unhandledrejection`),
 *   - un `console.error` (la forme par laquelle les briques disent un échec rattrapé),
 * et le poste, groupé, à l'adresse de `data-report-url` — le serveur en garde les dernières
 * (`common/services/page_errors.py`), l'outil `get_my_page_errors` les lit.
 *
 * Bornes : `MAX_PER_PAGE` erreurs au plus par chargement de page, une même erreur une fois,
 * l'envoi groupé après `FLUSH_MS` de calme (et au départ de la page). Ses propres envois ne se
 * relèvent jamais. Aucune dépendance : le jeton CSRF est lu par `WamaApp.csrfToken` au moment de
 * l'envoi (la brique de base est chargée d'ici là).
 */
(function (global) {
  'use strict';

  var script = document.currentScript;
  var REPORT_URL = script && script.getAttribute('data-report-url');
  if (!REPORT_URL || !global.fetch) return;

  var MAX_PER_PAGE = 20;
  var FLUSH_MS = 2000;
  var MESSAGE_CHARS = 300;
  // Ce que le navigateur signale sans que rien n'échoue : une observation de taille reportée à
  // l'image suivante. C'était l'essentiel de ce que les pages postaient (mesuré le 2026-12-03),
  // et l'assistant se voyait annoncer des erreurs sur une page saine.
  var HARMLESS = /^ResizeObserver loop/;

  var queue = [];
  var seen = {};
  var sent = 0;
  var timer = null;

  function text(value) {
    if (value == null) return '';
    if (value instanceof Error) return (value.name ? value.name + ': ' : '') + (value.message || '');
    if (typeof value === 'object') {
      try { return JSON.stringify(value); } catch (e) { return String(value); }
    }
    return String(value);
  }

  function isOwnReport(source) {
    return !!source && String(source).indexOf(REPORT_URL) !== -1;
  }

  function keep(entry) {
    entry.message = text(entry.message).replace(/\s+/g, ' ').trim().slice(0, MESSAGE_CHARS);
    if (!entry.message || HARMLESS.test(entry.message) || isOwnReport(entry.source)) return;
    var key = entry.kind + '|' + entry.message + '|' + (entry.source || '') + '|' + (entry.line || '');
    if (seen[key] || sent + queue.length >= MAX_PER_PAGE) return;
    seen[key] = true;
    queue.push(entry);
    if (timer) clearTimeout(timer);
    timer = setTimeout(flush, FLUSH_MS);
  }

  function flush(leaving) {
    timer = null;
    if (!queue.length) return;
    var batch = queue.splice(0, queue.length);
    sent += batch.length;
    var token = global.WamaApp && global.WamaApp.csrfToken ? global.WamaApp.csrfToken() : '';
    try {
      fetch(REPORT_URL, {
        method: 'POST',
        credentials: 'same-origin',
        keepalive: !!leaving,
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token },
        body: JSON.stringify({ page: global.location.pathname, errors: batch }),
      }).catch(function () { /* un envoi d'erreurs qui échoue ne se relève pas */ });
    } catch (e) { /* idem */ }
  }

  // Un script qui lève, et — en CAPTURE — une ressource qui ne se charge pas (son `error` ne
  // remonte pas jusqu'à la fenêtre).
  global.addEventListener('error', function (event) {
    var target = event.target;
    if (target && target !== global && target.tagName) {
      var source = target.currentSrc || target.src || target.href || '';
      // L'adresse va dans `source` seulement, que le serveur nettoie (requête retirée).
      keep({ kind: 'resource', source: source, message: target.tagName.toLowerCase() + ' non chargé' });
      return;
    }
    keep({ kind: 'script', message: event.message || text(event.error), source: event.filename,
           line: event.lineno, column: event.colno });
  }, true);

  global.addEventListener('unhandledrejection', function (event) {
    keep({ kind: 'promise', message: text(event.reason) || 'promesse rejetée' });
  });

  if (global.console && typeof global.console.error === 'function') {
    var original = global.console.error;
    global.console.error = function () {
      try {
        keep({ kind: 'console',
               message: Array.prototype.map.call(arguments, text).join(' ') });
      } catch (e) { /* relever ne casse jamais la console */ }
      return original.apply(this, arguments);
    };
  }

  global.addEventListener('pagehide', function () { flush(true); });

  global.WamaPageErrors = { flush: flush };
})(window);
