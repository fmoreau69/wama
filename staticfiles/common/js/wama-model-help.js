/**
 * WAMA — Descriptif dynamique du modèle/moteur sélectionné (commun à toutes les apps).
 *
 * Affiche, sous un <select> de modèle, la description COURTE du choix courant (mise à jour
 * au `change`), avec une icône ⓘ (tooltip) portant la description LONGUE si elle diffère.
 * Toutes les apps WAMA utilisent des modèles → informer l'utilisateur de façon homogène.
 *
 * Deux tiers de description (cf. AIModel.description / description_short) :
 *   - court (`description`)       → affiché sous le sélecteur
 *   - long  (`description_long`)  → tooltip détaillé (à-propos)
 *
 * Source des `meta` :
 *   - apps dont le sélecteur = un MOTEUR/granularité propre (ex. Transcriber : whisper/
 *     vibevoice/qwen) → fournir `meta` depuis l'endpoint backends de l'app (descriptions
 *     opérationnelles, qui DIVERGENT légitimement du catalogue).
 *   - apps dont le sélecteur = un MODÈLE du catalogue → `WamaModelHelp.fetchCatalogMeta(source)`
 *     construit `meta` depuis model_manager (api/models/db/), source de vérité unique.
 *
 * Usage :
 *   const help = WamaModelHelp.init({ selectId:'backendSelect', helpId:'backendHelp',
 *                                     meta:{}, fallback:{auto:'…'} });
 *   help.setMeta({ whisper:{description:'…', description_long:'…', recommended_vram_gb:10}, … });
 *
 * meta : { <valeur option> : { description, description_long?, recommended_vram_gb|vram_gb } }
 * fallback : { <valeur option> : 'texte' } — utilisé si meta absent (ex. option « auto »).
 */
(function (global) {
  'use strict';

  function _escAttr(s) {
    return (s || '').replace(/[&<>"']/g, function (m) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m];
    });
  }

  // Les LIMITES d'un modèle dites sous son sélecteur, DÉRIVÉES de ses capacités (2026-09-23) —
  // jamais recopiées dans sa description : « 5 s max, 24 fps » écrit à la main dans une chaîne
  // aurait dérivé de `max_frames`/`fps` au premier changement (CogVideoX disait « 24 fps » dans
  // sa description pendant que sa cadence réelle était 8).
  function capabilityFacts(caps) {
    if (!caps) return '';
    const out = [];
    if (caps.max_duration_s) {
      out.push('natif ≤ ' + String(Math.round(caps.max_duration_s * 10) / 10).replace('.', ',') + ' s'
               + (caps.duration_extension === 'continuation' ? ' (continuable)'
                  : caps.duration_extension ? ' (prolongeable, extrapolé)' : ''));
    }
    if (caps.fps) out.push(caps.fps + ' i/s');
    if (caps.native_resolution) out.push(String(caps.native_resolution).replace('x', '×'));
    return out.join(', ');
  }

  // Une valeur de banc telle qu'elle se lit (la règle de la page du model manager, venue ici le
  // 2026-11-14 pour n'être écrite qu'une fois) : une décimale.
  function benchValue(v) {
    const n = Number(v);
    return Number.isFinite(n) ? n.toFixed(1) : String(v);
  }

  // Une MESURE WAMA (`internal_quality` : un taux, erreurs / longueur de référence) telle qu'elle se
  // lit — la métrique, le taux en %, le sens. Partagée avec la page du model manager.
  function internalValueText(s) {
    return String(s.metric || s.scale || '').toUpperCase() + ' ' + (Number(s.value) * 100).toFixed(1)
      + ' %' + (s.direction === 'lower' ? ' (plus bas = mieux)' : '');
  }

  // Les NOTES d'un modèle dites sous son sélecteur (2026-11-14, Q10 — `WAMA_QUALITE §0`, décision de
  // Fabien : « compléter les descriptions avec les notes pertinentes pour aider l'utilisateur dans
  // son choix manuel »), DÉRIVÉES du catalogue à l'affichage, jamais recopiées dans une description.
  // La plus forte de l'échelle des signaux : la mesure WAMA, sinon le banc tiers (son échelle, son
  // sens, son rang dans SA population, sa provenance, sa péremption), sinon l'a priori. Une note
  // garde son échelle : deux notes ne se comparent que sur la même.
  function qualityNote(m) {
    if (!m) return '';
    const internal = (m.internal_quality || [])[0];
    if (internal && internal.value != null) return 'mesure WAMA : ' + internalValueText(internal);
    if (m.benchmark_index != null) {
      const meta = m.benchmark_meta || {};
      let note = 'banc tiers : ' + benchValue(m.benchmark_index) + ' ' + (meta.scale || meta.category || '')
        + (meta.direction === 'lower' ? ' (plus bas = mieux)' : '');
      if (meta.percentile_rank != null) {
        note += ' · ' + meta.percentile_rank + 'e centile sur ' + (meta.population || '?');
      }
      if (meta.provenance === 'self_declared') note += " · déclaré par l'auteur";
      // Une note RETIRÉE du classement (2026-12-05 — version de l'indice remplacée, ou modèle sorti
      // du classement) : gardée, dite, et son estimation sur une échelle actuelle quand un pont la
      // fonde (`benchmark_sync.bridge_for`).
      if (meta.stale_since) {
        note += ' · note retirée du classement';
        if (meta.bridged) note += ' (≈ ' + benchValue(meta.bridged.value) + ' ' + meta.bridged.scale + ', estimée)';
      }
      return note;
    }
    if (m.quality_index != null) return 'a priori : ' + benchValue(m.quality_index);
    return '';
  }

  function init(cfg) {
    cfg = cfg || {};
    const sel = document.getElementById(cfg.selectId);
    const help = document.getElementById(cfg.helpId);
    if (!sel || !help) return null;
    let meta = cfg.meta || {};
    const fallback = cfg.fallback || {};

    function render() {
      // Un seul modèle possible (ROUTE §10.6 5.5) : l'aide décrit CE modèle, jamais l'« auto » que
      // le select tient encore — « Choisi au lancement… » annoncerait un choix qui n'a pas lieu
      // (Fabien, 2026-12-14). La lecture commune de « quel modèle ? » (`WamaParams.heldMeans`).
      const key = (global.WamaParams && global.WamaParams.heldMeans)
        ? global.WamaParams.heldMeans(sel) : sel.value;
      // fallback[valeur] peut être une CHAÎNE (reader, converter) ou un OBJET
      // {description, description_long, …} (enhancer params.py) — on normalise.
      let fb = fallback[key] || '';
      if (fb && typeof fb === 'object') { fb = fb.description || ''; }
      const rawMeta = meta[key];
      const m = (rawMeta && typeof rawMeta === 'object') ? rawMeta
                : (typeof fallback[key] === 'object' ? fallback[key] : {});
      let txt = m.description || fb || (typeof rawMeta === 'string' ? rawMeta : '');
      // ORIGINE (2026-10-04) : où le modèle tourne — « Cloud souverain · Albert API (DINUM) ·
      // gratuit », « WAMA local · Ollama »… Dérivée par le catalogue (`AIModel.origin_label`), posée
      // en TÊTE : c'est la première chose à savoir quand une liste mêle local et distant.
      if (m.origin) txt = txt ? (m.origin + ' — ' + txt) : m.origin;
      const vram = m.recommended_vram_gb || m.vram_gb;
      if (txt && vram) txt += ' · ' + vram + ' Go VRAM';
      const facts = capabilityFacts(m.capabilities);
      if (txt && facts) txt += ' · ' + facts;
      if (txt && m.quality_note) txt += ' · ' + m.quality_note;

      const long = m.description_long || '';
      if (txt && long && long !== (m.description || '')) {
        // Court + ⓘ portant le descriptif long en tooltip natif.
        help.innerHTML = _escAttr(txt) +
          ' <i class="fas fa-circle-info" style="cursor:help;opacity:.65;" title="' +
          _escAttr(long) + '"></i>';
      } else {
        help.textContent = txt;
      }
    }

    // Le moyen unique se re-juge avec la liste du compte et chaque valeur posée : WamaParams émet
    // `change` (remplissage, prévision qui le déplace) ou rejoue cette aide (`apply`, `_wpCapApply`).
    sel.addEventListener('change', render);
    render();

    return {
      setMeta: function (m) { meta = m || {}; render(); },
      render: render,
    };
  }

  /**
   * Construit une `meta` depuis le catalogue model_manager pour les apps dont les
   * options du <select> sont des modèles du catalogue.
   *   source : valeur ModelSource (ex. 'imager', 'describer', …)
   *   opts.keyBy : champ de to_dict() à utiliser comme clé d'option (def. 'model_key',
   *                souvent surchargé en 'id' selon les valeurs réelles du <select>)
   *   opts.url   : override de l'URL de l'API (def. /model-manager/api/models/db/)
   *   opts.query : querystring du DOMAINE (`?task=…`) — pour un select dont les options viennent
   *                du catalogue (route F4b) : la meta se lit alors sur le MÊME lot que les
   *                options, sources confondues, au lieu de la seule `source` de l'app.
   * → Promise<meta> : { <clé> : {description, description_short, vram_gb, …} }
   * NB : on mappe `description_short` du catalogue vers `description` (champ court attendu
   *      par init()) et `description` (long) vers `description_long`.
   */
  function fetchCatalogMeta(source, opts) {
    opts = opts || {};
    const keyBy = opts.keyBy || 'model_key';
    const base = opts.url || '/model-manager/api/models/db/';
    const url = base + (opts.query || ('?source=' + encodeURIComponent(source))) +
                (opts.downloadedOnly ? '&downloaded=true' : '');
    return fetch(url)
      .then(function (r) { return r.json(); })
      .then(function (data) {
        const meta = {};
        // L'origine ne se dit que si elle APPREND quelque chose : toujours pour un modèle
        // distant ; pour un modèle local, seulement quand la liste en propose aussi des
        // distants. Un sélecteur d'app tout local n'affiche pas « Local » sur chaque ligne.
        const mixed = (data.models || []).some(function (m) { return m.execution === 'cloud'; });
        // Même règle pour la NOTE : « sans note » ne se dit que si un autre modèle de la liste en a
        // une — une liste où rien n'est noté n'affiche pas « sans note » sur chaque ligne.
        const anyRated = (data.models || []).some(function (m) { return qualityNote(m) !== ''; });
        (data.models || []).forEach(function (m) {
          const key = m[keyBy];
          if (key == null) return;
          const entry = {
            description: m.description_short || m.description || '',
            description_long: m.description || '',
            vram_gb: m.vram_gb,
            capabilities: m.capabilities || null,
            origin: (m.execution === 'cloud' || mixed) ? (m.origin || '') : '',
            quality_note: qualityNote(m) || (anyRated ? 'sans note' : ''),
          };
          // La meta s'indexe sous la clé ENTIÈRE et sous l'id NU (2026-09-29) : un select peuplé
          // du catalogue porte des clés entières (`synthesizer:kokoro`, `huggingface:org/nom`),
          // un select d'app encore en liste propre porte l'id nu (`kokoro`). Indexer d'un seul
          // côté laissait l'autre sans aide — c'est ce qui arrivait aux selects déjà portés.
          meta[key] = entry;
          if (typeof key === 'string' && key.indexOf(source + ':') === 0) {
            meta[key.slice(source.length + 1)] = entry;
          }
        });
        return meta;
      })
      .catch(function () { return {}; });
  }

  global.WamaModelHelp = { init: init, fetchCatalogMeta: fetchCatalogMeta,
                           capabilityFacts: capabilityFacts, qualityNote: qualityNote,
                           benchValue: benchValue, internalValueText: internalValueText };
})(window);
