/**
 * WAMA — WamaInspector : le PANNEAU inspecteur commun (volet droit) : card / batch / file.
 * Famille : WamaInspector (CE FICHIER, panneau) · WamaParams (réglages ÉDITABLES) · WamaDetails (affichage READ-ONLY).
 *
 * Le volet droit devient un inspecteur :
 *   - clic sur une card  → réglages + actions de la card,
 *   - clic sur l'en-tête d'un batch → réglages communs (appliqués à tous les items) + actions batch,
 *   - rien de sélectionné → niveau file (valeurs par défaut).
 * Pendant l'inspection, le volet n'affiche QUE les infos de l'élément (sections globales masquées).
 *
 * Module GÉNÉRIQUE : toute la logique app-spécifique est fournie via `config` (callbacks).
 * Aucune dépendance app ici — réutilisable par toutes les apps WAMA (transcriber = référence).
 *
 * Usage :
 *   const insp = WamaInspector.init({
 *     queueContainer,                       // élément de la file
 *     ids: { banner, label, deselect, actions, hint },   // ids du volet (défauts ci-dessous)
 *     hideOnInspect: ['resetOptions'],      // ids masqués pendant l'inspection
 *     showOnInspect: ['actions-section'],   // ids masqués TANT QUE rien n'est sélectionné
 *                                           // (une section d'actions vide ne doit pas s'afficher)
 *     settingsTitleSelector, settingsTitleInspect,        // titre de section contextualisé
 *     panel: { read(), apply(values) },     // lecture/écriture du formulaire du volet
 *     cardSettings(card) -> values,         // extrait les réglages d'une card (data-*)
 *     renderItemActions(host, card),        // remplit le conteneur d'actions pour une card
 *     renderBatchActions(host, batchId),    // ... pour un batch
 *     onDeselect(),                         // pendant : remise à l'état « aucune sélection »
 *                                           // (appelé quel que soit le chemin : croix, Échap…)
 *     saveItem(id), saveBatch(batchId), saveGlobal(),    // routage de la sauvegarde
 *     itemLabel(id), batchLabel(id),        // libellés de la bannière
 *     cardSelector, batchSelector, batchIdAttr, highlightClass,  // sélecteurs (défauts)
 *   });
 *   insp.save();  insp.deselect();  insp.state(); // {itemId, batchId}
 */
(function (global) {
  'use strict';

  // Actions de l'inspecteur = CLONE des boutons de la card/batch source + PROXY du clic vers
  // le vrai bouton (déjà câblé). APPROCHE UNIQUE pour toutes les apps (CARD_DESIGN §10) : aucune
  // hypothèse sur les fonctions/IDs de l'app. Les dropdowns (data-bs-toggle) et liens <a href>
  // fonctionnent nativement sur le clone. sourceEl = conteneur d'actions de la card/batch source.
  function cloneActions(host, sourceEl, label) {
    if (!host) return;
    if (!sourceEl) { host.innerHTML = ''; return; }
    host.innerHTML =
      '<div class="small text-body-secondary mb-1">' + (label || '') + '</div>' +
      '<div class="btn-group-actions flex-wrap gap-1">' + sourceEl.innerHTML + '</div>' +
      '<hr class="border-secondary my-2">';
    const real = sourceEl.querySelectorAll('button');
    const clones = host.querySelectorAll('button');
    clones.forEach(function (clone, i) {
      const r = real[i];
      if (!r) return;
      if (clone.getAttribute('data-bs-toggle') === 'dropdown') return;  // Bootstrap gère le clone
      // stopPropagation : le clone peut porter une classe déléguée au document (.batch-*-btn) →
      // sans ça, clic = délégation directe du clone + proxy = DOUBLE déclenchement. On coupe la
      // remontée du clone ; seul r.click() (le vrai bouton) déclenche l'action, une seule fois.
      clone.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); r.click(); });
    });
  }

  // Actions d'un LOT : résout la card mère depuis son IDENTIFIANT, puis clone ses boutons.
  //
  // ⚠⚠ Existe parce que le contrat était INVERSÉ dans 4 apps (2026-08-26). `fillActions` passe
  // un IDENTIFIANT (`renderBatchActions(host, batchId)`, cf. l'en-tête de ce fichier) ; or
  // anonymizer, avatarizer, enhancer (×2) et synthesizer écrivaient `function (host, group)`
  // puis `group.querySelector(...)` — c'est-à-dire qu'elles attendaient un ÉLÉMENT DOM. Un
  // clic sur une card mère y levait `TypeError: group.querySelector is not a function`, et le
  // volet Actions restait vide.
  //
  // ⚠ Ce n'était PAS théorique : mesuré le 26/08, `anonymizer` (2 lots, jusqu'à 8 éléments) et
  // `synthesizer` (3 lots, jusqu'à 39) portaient de vrais lots multi-éléments sur le compte de
  // Fabien. Le nocturne ne le voyait pas — `batch_actions` clique les boutons de la card sans
  // passer par la SÉLECTION, qui est le chemin qui lève.
  //
  // Les apps au contrat correct recopiaient ces 3 lignes à l'identique : le geste est commun,
  // il vit donc ici. ✅ PORTAGE TERMINÉ le 2026-08-26 — 10 apps sur 10 passent par ce helper.
  //
  // ⚠ Le relevé du 26/08 nommait « transcriber, converter, describer, reader, imager » ; la
  // mesure site par site en a corrigé DEUX : `composer` était un 6ᵉ site (il résolvait la card
  // mère par un BOUTON portant data-batch-id puis `.closest()` — survivance d'avant
  // `_queue_entry.html`), et `imager` ne déclarait AUCUN callback d'actions, ni item ni batch :
  // son volet Actions était VIDE, en silence. Une liste par motif oriente ; elle ne conclut pas.
  function cloneBatchActions(host, batchId, label) {
    var groupe = document.querySelector('.batch-group[data-batch-id="' + batchId + '"]');
    cloneActions(host, groupe ? groupe.querySelector('.btn-group-actions') : null,
      label || '<i class="fas fa-layer-group text-info"></i> Actions — batch #' + batchId);
  }

  // ── Les ARRÊTS de la file au clavier (2026-10-14) — pures, gardées en V8 ────────────────────
  // `queueStops` : les entrées de la page (dans son ordre) → {id} pour un élément, {batch} pour un
  // LOT ; une entrée sans l'un ni l'autre reste à sa place mais n'est jamais un arrêt.
  // `nextStop` : l'indice de l'arrêt suivant (`dir` = ±1) après la sélection `current`
  // ({id} ou {batch}), le premier arrêt si rien de la liste n'est sélectionné, -1 au bord.
  // `count` (2026-12-12, accord de Fabien : Ctrl+↑/↓ de 5 en 5, Ctrl+Début/Fin) : le n-ième arrêt
  // dans ce sens, le DERNIER atteignable si la file finit avant (`Infinity` : le bord) ; 1 par défaut.
  function queueStops(entries) {
    return (entries || []).map(function (e) {
      var id = (e && e.id != null && e.id !== '') ? String(e.id) : null;
      var batch = (!id && e && e.batch != null && e.batch !== '') ? String(e.batch) : null;
      return { id: id, batch: batch };
    });
  }

  function nextStop(stops, current, dir, count) {
    var isStop = function (s) { return !!(s && (s.id || s.batch)); };
    var cur = current || {};
    var at = -1;
    for (var i = 0; i < stops.length; i++) {
      var s = stops[i];
      if ((cur.id != null && s.id === String(cur.id))
          || (cur.id == null && cur.batch != null && s.batch === String(cur.batch))) { at = i; break; }
    }
    if (at < 0) {
      for (var k = 0; k < stops.length; k++) if (isStop(stops[k])) return k;
      return -1;
    }
    var found = -1, left = count > 0 ? count : 1;
    for (var j = at + dir; j >= 0 && j < stops.length && left > 0; j += dir) {
      if (isStop(stops[j])) { found = j; left -= 1; }
    }
    return found;
  }

  // ── La GRILLE (2026-12-13, Fabien : « flèche droite, on va sur la card suivante à droite ;
  // flèche bas, sur la card juste en dessous ») — pure, gardée en V8. `boxes[i]` : la boîte à
  // l'écran de l'arrêt i ({left, top, right, bottom}), `null` s'il est caché (fille d'un lot
  // replié). `axis` : 'x' pour ←/→, 'y' pour ↑/↓, rien pour Ctrl+Début/Fin (l'ordre de la file).
  //  · MOSAÏQUE (deux cards côte à côte quelque part) : ←/→ suivent l'ordre de la file — à droite,
  //    puis la rangée suivante ; un lot replié s'ouvre quand on atteint sa première fille, sans geste,
  //    comme ↓ en ligne — ; ↑/↓ vont à la card de la rangée voisine la plus proche de la colonne de
  //    départ. Ctrl : `count` cases dans le sens de la flèche, sans quitter la rangée (←/→ : sur une
  //    rangée de trois, la dernière) ni dépasser la dernière rangée (↑/↓ : la colonne).
  //  · EN LIGNE (ligne, pile : aucune rangée de deux) : les quatre flèches suivent la file, ← et ↑ en
  //    arrière, → et ↓ en avant — ←/→ y sont aussi ceux de la visionneuse (Fabien, même jour).
  // La sélection inconnue ou cachée suit l'ordre de la file (`nextStop`).
  function _overlapY(a, b) { return a.top < b.bottom && b.top < a.bottom; }
  function _sideBySide(a, b) {
    return _overlapY(a, b) && (a.right <= b.left + 1 || b.right <= a.left + 1);
  }
  function gridStop(stops, boxes, current, dir, count, axis) {
    var shown = function (i) { var s = stops[i]; return !!(s && (s.id || s.batch) && boxes[i]); };
    var linear = function () { return nextStop(stops, current, dir, count); };
    if (axis !== 'x' && axis !== 'y') return linear();
    var cur = current || {}, at = -1, i;
    for (i = 0; i < stops.length; i++) {
      if ((cur.id != null && stops[i].id === String(cur.id))
          || (cur.id == null && cur.batch != null && stops[i].batch === String(cur.batch))) { at = i; break; }
    }
    if (at < 0 || !shown(at)) return linear();
    var grid = false, prev = null;
    for (i = 0; i < stops.length && !grid; i++) {
      if (!shown(i)) continue;
      if (prev && _sideBySide(prev, boxes[i])) grid = true;
      prev = boxes[i];
    }
    var steps = count > 0 ? count : 1;
    if (!grid || (axis === 'x' && steps === 1)) return linear();
    var box = boxes[at];
    if (axis === 'x') {
      var row = [];
      for (i = 0; i < stops.length; i++) {
        if (i === at || !shown(i) || !_overlapY(box, boxes[i])) continue;
        if (dir > 0 ? boxes[i].left >= box.right - 1 : boxes[i].right <= box.left + 1) row.push(i);
      }
      row.sort(function (a, b) { return dir * (boxes[a].left - boxes[b].left); });
      return row.length ? row[Math.min(steps, row.length) - 1] : -1;
    }
    // ↑/↓ : rangée par rangée, la colonne de DÉPART gardée (cinq rangées ne dérivent pas).
    var x = (box.left + box.right) / 2, from = box, found = -1;
    for (var step = 0; step < steps; step++) {
      var edge = -1;
      for (i = 0; i < stops.length; i++) {
        if (!shown(i) || _overlapY(from, boxes[i])) continue;
        if (dir > 0 ? boxes[i].top < from.top : boxes[i].top > from.top) continue;
        if (edge < 0 || (dir > 0 ? boxes[i].top < boxes[edge].top : boxes[i].bottom > boxes[edge].bottom)) edge = i;
      }
      if (edge < 0) break;
      var best = -1;
      for (i = 0; i < stops.length; i++) {
        if (!shown(i) || _overlapY(from, boxes[i]) || !_overlapY(boxes[edge], boxes[i])) continue;
        var d = Math.abs((boxes[i].left + boxes[i].right) / 2 - x);
        if (best < 0 || d < Math.abs((boxes[best].left + boxes[best].right) / 2 - x)) best = i;
      }
      found = best;
      from = boxes[best];
    }
    return found;
  }

  // L'arrêt CACHÉ qui suit (`dir` = 1) ou précède (-1) tout ce qui est montré ; -1 s'il n'y en a pas.
  function beyondShown(stops, boxes, dir) {
    var edge = -1;
    for (var i = 0; i < stops.length; i++) if (boxes[i] && (edge < 0 || dir > 0)) edge = i;
    for (var j = edge + dir; edge >= 0 && j >= 0 && j < stops.length; j += dir) if (stops[j].id || stops[j].batch) return j;
    return -1;
  }

  // Les touches de la SÉLECTION, `{touche: action}` — celles que la brique déclare au registre
  // (`surfaces.py`, `inspector_panel.shortcuts`, tenues égales par `tests_surfaces`). L'ACTION
  // d'une frappe se lit au clavier commun (`WamaKeys.action`, 2026-11-14), modificateurs
  // COMPRIS depuis le 2026-12-12 : Ctrl+↑/↓ sautent de 5 cards et Ctrl+Début/Fin vont au bord
  // (accord de Fabien — ils faisaient ↑/↓ par accident, la table ignorant Ctrl). ←/→ depuis le
  // 2026-12-13 (Fabien) : la GRILLE (`gridStop`) — en mosaïque, la card à droite, celle d'en
  // dessous, Ctrl cinq cases dans le sens de la flèche ; en ligne, ←/→ font ↑/↓. Les noms de ↑/↓
  // restent `previous_card`/`next_card` : un compte qui les a réglés les garde. Échap ne se nomme
  // pas. Au niveau du module depuis le 2026-12-16 : le volet (`init`) et une liste sans volet
  // inspecteur (`bindCardKeys`) lisent la MÊME table — un réglage du compte vaut pour les deux.
  const INSPECTOR_KEYS = { 'ArrowUp': 'previous_card', 'ArrowDown': 'next_card',
                           'ArrowLeft': 'card_left', 'ArrowRight': 'card_right',
                           'Ctrl+ArrowUp': 'back_five_cards', 'Ctrl+ArrowDown': 'forward_five_cards',
                           'Ctrl+ArrowLeft': 'five_cards_left', 'Ctrl+ArrowRight': 'five_cards_right',
                           'Ctrl+Home': 'first_card', 'Ctrl+End': 'last_card',
                           'Enter': 'toggle_card', 'Space': 'toggle_card',
                           // Les repères de la card choisie (option `marks`, `bindCardKeys` seul) :
                           // le volet les lit sans rien en faire, Tab y reste la tabulation.
                           'Tab': 'next_mark', 'Shift+Tab': 'previous_mark' };
  // Le sens de chaque pas de repère.
  const MARK_MOVES = { next_mark: 1, previous_mark: -1 };
  // Chaque déplacement : son sens, son nombre de cases et son axe (`gridStop`) ; sans axe, l'ordre
  // de la file.
  const CARD_MOVES = { previous_card: [-1, 1, 'y'], next_card: [1, 1, 'y'],
                       card_left: [-1, 1, 'x'], card_right: [1, 1, 'x'],
                       back_five_cards: [-1, 5, 'y'], forward_five_cards: [1, 5, 'y'],
                       five_cards_left: [-1, 5, 'x'], five_cards_right: [1, 5, 'x'],
                       first_card: [-1, Infinity], last_card: [1, Infinity] };

  // ── Les flèches d'une liste SANS volet inspecteur (2026-12-16, Fabien : « balayer les cards
  // comme dans les registres, avec les flèches et les combos ») — les résultats du cam_analyzer,
  // dont le volet est un panneau de travail (carte, passages : `WAMA_VOLETS §5`), pas un
  // inspecteur. Les MÊMES touches (`INSPECTOR_KEYS`, réglables au même endroit), la même grille
  // (`gridStop`), les mêmes arrêts (une tuile écartée par un filtre n'en est pas un) ; choisir
  // une tuile la surligne, la page dit ce qu'elle en fait (`onSelect`). Inscrite en brique qui A
  // LA MAIN (`root` = la liste) : les flèches lui reviennent après un clic dans la liste, et vont
  // de nouveau aux autres briques de la page (un lecteur) après un clic ailleurs. Entrée/Espace
  // ne sont pris que si la page donne `onActivate` ; sinon ils restent aux autres.
  // Les REPÈRES d'une card (2026-12-17, Fabien : les événements t0, t1, t2… d'une même card, par un
  // combo) : `marks` = le sélecteur des repères DANS une card ; Tab / Maj+Tab vont au suivant / au
  // précédent de la card choisie (registre : `inspector_panel`, option `marks`), la page dit ce
  // qu'elle en fait (`onMark(card, repère)`). Une card sans repère laisse Tab à la tabulation ; au
  // dernier repère, la touche reste prise. Choisir une autre card repart de son début.
  //   WamaInspector.bindCardKeys({ container, cardSelector, highlightClass,
  //                                onSelect(el), onDeselect(), onActivate(el),
  //                                marks, onMark(el, mark) })
  function bindCardKeys(o) {
    o = o || {};
    var root = o.container, sel = o.cardSelector;
    if (!root || !sel || !global.WamaKeys) return null;
    var hl = o.highlightClass || 'inspector-selected';
    var current = null, markAt = -1, markEl = null;
    function setMark(el, i) {
      if (markEl && markEl.classList) markEl.classList.remove('inspector-mark-current');
      markEl = el; markAt = el ? i : -1;
      if (el && el.classList) el.classList.add('inspector-mark-current');
    }
    function stepMark(sense) {
      var list = (o.marks && current) ? Array.prototype.slice.call(current.querySelectorAll(o.marks)) : [];
      if (!list.length) return false;                                   // rien à parcourir : Tab suit son cours
      var at = list.indexOf(markEl);
      var i = at < 0 ? (sense > 0 ? 0 : list.length - 1) : at + sense;
      if (i < 0 || i >= list.length) return true;                       // au bord : la touche reste prise
      setMark(list[i], i);
      if (o.onMark) o.onMark(current, list[i]);
      return true;
    }
    function cards() {
      return Array.prototype.slice.call(root.querySelectorAll(sel))
        .filter(function (el) { return !el.closest('.wama-f-hors-filtre'); });
    }
    function box(el) {
      var r = el.getBoundingClientRect ? el.getBoundingClientRect() : null;
      return (r && r.width > 0 && r.height > 0)
        ? { left: r.left, top: r.top, right: r.right, bottom: r.bottom } : null;
    }
    function mark(el) {
      if (current && current !== el && current.classList) current.classList.remove(hl);
      if (current !== el) setMark(null);
      current = el;
      if (el) el.classList.add(hl);
    }
    function select(el) {
      mark(el);
      if (el.scrollIntoView) el.scrollIntoView({ block: 'nearest' });
      if (o.onSelect) o.onSelect(el);
    }
    function deselect() {
      mark(null);
      if (o.onDeselect) o.onDeselect();
    }
    // Un clic choisit la tuile ; ce que le clic fait d'autre reste à la page (pas de double geste).
    // En CAPTURE : la brique le voit avant la page, même quand la page en arrête la propagation (la
    // puce d'un repère, qui ne doit pas aussi rejouer le clic de sa tuile) ; un clic sur un repère en
    // fait le repère en cours, Tab repart de lui (revérification du 2026-12-17).
    root.addEventListener('click', function (e) {
      var el = e.target && e.target.closest ? e.target.closest(sel) : null;
      if (!el || !root.contains(el)) return;
      mark(el);
      var m = (o.marks && e.target.closest(o.marks)) || null;
      if (m && el.contains(m)) setMark(m, Array.prototype.indexOf.call(el.querySelectorAll(o.marks), m));
    }, true);
    var off = global.WamaKeys.register({ owner: 'inspector_panel', scope: 'brick', root: root, handle: function (e) {
      if (current && !root.contains(current)) current = null;       // la liste a été redessinée
      var act = global.WamaKeys.action(e, 'inspector_panel', INSPECTOR_KEYS);
      var move = CARD_MOVES[act];
      if (move && current) {
        var list = cards(), at = list.indexOf(current);
        var i = gridStop(list.map(function (_, k) { return { id: String(k) }; }), list.map(box),
                         at >= 0 ? { id: String(at) } : {}, move[0], move[1], move[2]);
        if (i >= 0 && list[i] !== current) select(list[i]);
        return true;                                                   // au bord : la touche reste prise
      }
      if (MARK_MOVES[act] && current) return stepMark(MARK_MOVES[act]);
      if (e.key === 'Escape' && current) { deselect(); return true; }
      if (act === 'toggle_card' && current && o.onActivate) { o.onActivate(current); return true; }
      return false;
    } });
    return { select: select, deselect: deselect, current: function () { return current; },
             currentMark: function () { return markAt; }, off: off };
  }

  function escapeHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  // ── L'APERÇU vient de LA brique commune `media-preview.js` (`WamaMediaPreview`) ─────────────
  // Rendu en ligne, faces (bascule, Comparer, Pendant), visionneuse et navigation y vivent depuis
  // le 2026-10-13 : ils étaient ICI (la visionneuse les empruntait à `WamaInspector`) et le volet
  // recopiait la bascule des faces, sans Pendant. Le volet n'en est plus qu'un CONSOMMATEUR ; ses
  // anciens noms restent exportés en renvois (`WamaInspector.renderInlinePreview`…).
  function _P() { return global.WamaMediaPreview || {}; }
  function _alias(name) {
    return function () { var P = _P(); return P[name].apply(P, arguments); };
  }

  // Rendu COMPACT des infos d'item = chips (cohérent avec les cards ; INSPECTOR_DETAIL_FIELDS.md).
  var DETAIL_META = {
    created_at: { label: 'Créé le', icon: 'fa-calendar-alt' },
    source_duration_display: { label: 'Durée', icon: 'fa-clock' },
    engine: { label: 'Moteur / Modèle', icon: 'fa-microchip' },
    // « Employé » (2026-11-23) : le modèle qui a réellement tourné, à côté de celui qui est demandé
    // — sous « Automatique », c'est le tirage (`detail_registry` : `employed_models`).
    engine_effective: { label: 'Employé', icon: 'fa-shield-alt' },
    output_format: { label: 'Format', icon: 'fa-file-export' },
    output_quality: { label: 'Qualité', icon: 'fa-sliders' },
    processing_time_display: { label: 'Temps de traitement', icon: 'fa-stopwatch' },
  };
  // Basename LISIBLE d'un chemin/URL : l'URL média percent-encode les accents (%C3%A9…) —
  // on décode pour l'AFFICHAGE (constat Fabien 17/08, « Au_th%C3%A9%C3%A2tre_… ») ; le lien
  // href, lui, garde l'URL encodée. Fallback brut si séquence invalide.
  function _basename(p) {
    var n = String(p).split('/').pop();
    try { return decodeURIComponent(n); } catch (e) { return n; }
  }
  // Valeur AFFICHÉE d'un réglage : un booléen vrai se lit « Oui » (un réglage faux n'arrive pas
  // jusqu'ici — `build_detail` l'omet). UNE règle pour toutes les apps (2026-10-03) : la donnée
  // reste `true`, l'affichage ne dit plus « true » ; le transcriber l'écrivait à la main dans son
  // adapter, les apps au détail tiré du schéma affichaient le mot anglais.
  function _settingValue(value) {
    return value === true ? 'Oui' : value;
  }
  function _detailChip(icon, value, label) {
    // Inspecteur = vue détaillée : le LABEL est VISIBLE (contrairement aux chips de card, denses).
    var lbl = label ? '<span class="opacity-75">' + escapeHtml(label) + '</span> ' : '';
    return '<span class="wama-chip" title="' + escapeHtml(label || '') + '"><i class="fas ' + icon + '"></i> ' + lbl + escapeHtml(value) + '</span>';
  }
  // Groupement par SECTION — miroir de l'anatomie card v3 (CARD_DESIGN §11 : Entrée /
  // Réglages / Sortie ; l'ÉTAT vit dans l'en-tête id+badge+date+temps). Décision Fabien
  // 18/08 : les chips « en vrac » sur une seule rangée étaient illisibles.
  function _chipRow(chips) {
    return chips.length ? '<div class="d-flex flex-wrap gap-1">' + chips.join('') + '</div>' : '';
  }
  function _section(key, label, inner) {
    return inner ? '<div class="wama-insp-sec" data-wama-section="' + key + '"><span class="wama-insp-sec-lbl">' + label + '</span>' + inner + '</div>' : '';
  }
  function renderDetailChips(d) {
    // Libellé ET classe viennent de la DÉCLARATION UNIQUE (2026-09-18). Ce bloc portait sa
    // propre mise en majuscules, son PROPRE ternaire de classe — qui ne connaissait que 4 états
    // sur 7 (ni l'attente de ressources, ni le périmé, ni le brouillon) — et lisait la map en
    // direct : la 5ᵉ écriture du même fait, et elle était DANS le commun. `normalizeStatus` lui
    // donne en prime les états du monde Lab, qu'il ne savait pas lire.
    var A = global.WamaApp || {};
    var st = A.normalizeStatus ? A.normalizeStatus(d.status) : String(d.status || '').toUpperCase();
    var stCls = A.statusBadge ? A.statusBadge(d.status) : 'bg-secondary';
    var stLbl = A.statusLabel ? A.statusLabel(d.status) : st;
    var head = '<div class="d-flex align-items-center gap-2 flex-wrap mb-1">';
    if (d.id != null) head += '<strong class="text-body-emphasis">#' + escapeHtml(d.id) + '</strong>';
    // ⚠ `stCls` est la classe COMPLÈTE (`bg-success`, `bg-stale`), plus un suffixe : préfixer
    // par `bg-` produirait `bg-bg-success`, une classe inexistante — donc un badge GRIS, sans
    // la moindre erreur. Piège mesuré au moment de brancher la déclaration unique.
    if (st) head += '<span class="badge ' + stCls + '">' + escapeHtml(stLbl) + '</span>';
    if (d.created_at) head += '<small class="text-body-secondary"><i class="fas fa-calendar-alt"></i> ' + escapeHtml(d.created_at) + '</small>';
    // La PROTECTION en vigueur, et d'où elle vient (`services/protection.describe`) ; elle se règle au menu.
    if (d.protection) {
      const from = d.protection.from.map(function (s) { return s.name; }).join(', ');
      head += ' <small class="wama-detail-protection" title="' + escapeHtml(d.protection.label + ' : ' + d.protection.means) + '"><i class="fas '
        + (d.protection.level === 'sensitive' ? 'fa-user-shield' : 'fa-lock') + '"></i> ' + escapeHtml(d.protection.label)
        + (from ? ' (vient de ' + escapeHtml(from) + ')' : '') + '</small>';
    }
    if (d.processing_time_display) head += '<small class="text-body-secondary" title="Temps de traitement"><i class="fas fa-stopwatch"></i> ' + escapeHtml(d.processing_time_display) + '</small>';
    head += '<button type="button" class="btn btn-sm btn-link text-body-secondary p-0 ms-auto wama-info-deselect" title="Fermer la sélection"><i class="fas fa-xmark"></i></button>';
    head += '</div>';

    // ── ENTRÉE : fichier source + durée + propriétés ──────────────────────────
    var srcLine = '';
    if (d.source_file) {
      var fn = _basename(d.source_file);
      srcLine = '<div class="small text-truncate mb-1" title="' + escapeHtml(d.source_file) + '"><i class="fas fa-file text-info"></i> ' + escapeHtml(fn) + '</div>';
    }
    var inChips = [];
    if (d.source_duration_display) inChips.push(_detailChip(DETAIL_META.source_duration_display.icon, d.source_duration_display, DETAIL_META.source_duration_display.label));
    if (d.source_properties) inChips.push(_detailChip(d.source_properties_icon || 'fa-circle-info', d.source_properties, 'Propriétés'));
    var secIn = _section('input', 'Entrée', srcLine + _chipRow(inChips));

    // ── RÉGLAGES : moteur(s) + extras déclarés par l'app ─────────────────────
    var regChips = [];
    // Le modèle DEMANDÉ puis le modèle EMPLOYÉ, en une lecture : « Automatique (Texte → musique)
    // → ACE-Step 1.5 » (2026-11-23) — la forme de tout sélecteur de modèle laissé à « Automatique »
    // (`detail_registry.requested_and_employed`). Le LIBELLÉ quand le serveur en donne un
    // (`<clé>_label` : l'option telle que la card la montre, le nom au catalogue) ; la clé garde
    // la valeur technique. Un employé sans demandé se lit seul.
    var asked = d.engine_label || d.engine, used = d.engine_effective_label || d.engine_effective;
    if (asked) regChips.push(_detailChip(DETAIL_META.engine.icon, used ? asked + ' → ' + used : asked, DETAIL_META.engine.label));
    else if (used) regChips.push(_detailChip(DETAIL_META.engine_effective.icon, used, DETAIL_META.engine_effective.label));
    if (d.extra) Object.keys(d.extra).forEach(function (lbl) { regChips.push(_detailChip('fa-sliders', _settingValue(d.extra[lbl]), lbl)); });
    var secReg = _section('settings', 'Réglages', _chipRow(regChips));

    // ── SORTIE : format/qualité + fichier résultat ; l'ERREUR remplace (§11) ──
    var secOut;
    if (d.error_message) {
      secOut = _section('output', 'Sortie', '<div class="small text-danger"><i class="fas fa-triangle-exclamation"></i> ' + escapeHtml(d.error_message) + '</div>');
    } else {
      var outChips = [];
      ['output_format', 'output_quality'].forEach(function (k) {
        if (d[k]) outChips.push(_detailChip(DETAIL_META[k].icon, d[k], DETAIL_META[k].label));
      });
      if (d.result_file) { var rf = _basename(d.result_file); outChips.push('<a class="wama-chip" href="' + d.result_file + '" title="Résultat"><i class="fas fa-download"></i> ' + escapeHtml(rf) + '</a>'); }
      secOut = _section('output', 'Sortie', _chipRow(outChips));
    }
    return head + secIn + secReg + secOut;
  }

  function _cookie(nom) {
    var m = ('; ' + document.cookie).split('; ' + nom + '=');
    return m.length === 2 ? m.pop().split(';').shift() : '';
  }

  // ── Instances COEXISTANT sur une même page ────────────────────────────────────────────
  // Les hôtes du volet sont UNIQUES par page : #inspectorInfo, #inspectorActions,
  // #info-section, #media-section, #preview-container sont lus par `document.getElementById`,
  // pas configurables. Deux instances sur la même page se les disputent donc forcément —
  // c'est le cas d'`enhancer` (image + audio) et d'`imager` (image + vidéo), qui en câblent
  // deux, une par domaine. Symptôme mesuré le 2026-08-22 : sélectionner dans un domaine puis
  // basculer sur l'autre laissait le volet peuplé par le PREMIER (actions, infos, réglages) et
  // sa card surlignée dans une file devenue invisible — deux sélections vivantes à la fois.
  //
  // Une sélection CHASSE donc les autres. Inerte par construction là où le défaut n'existe
  // pas : sur une page à instance unique le registre ne contient que l'instance courante, que
  // la boucle saute. Aucune des 14 autres instances ne change de comportement.
  //
  // ⚠ LIMITE ASSUMÉE : « même page » vaut ici « mêmes hôtes », ce qui est vrai tant que la
  // brique lit ces hôtes par id fixe. Le jour où le volet devient déclaratif et où deux
  // inspecteurs peuvent viser des hôtes DISTINCTS, il faudra les grouper par hôte plutôt que
  // par page.
  var _coexistantes = [];

  function _cederLaMain(courante) {
    _coexistantes.forEach(function (autre) {
      if (autre === courante) return;
      var s = autre.state();
      if (s.itemId !== null || s.batchId !== null) autre.deselect();
    });
  }

  // CE QUE MONTRE LE VOLET où se trouve `field`, en un mot (`''` : rien d'inspecté, les réglages du
  // compte ; `null` : ce champ n'est au volet d'aucun inspecteur) — ce que retient une brique dont la
  // suite arrive plus tard, et ce que `show` remet après un rechargement (`wama-model-install.js`, un
  // choix de modèle qui attend son installation, 2026-12-26).
  function shown(field) {
    var at = null;
    _coexistantes.forEach(function (one, i) {
      if (!one.holds(field)) return;
      if (at === null) at = '';
      var s = one.state();
      if (s.itemId !== null) at = i + ':item:' + s.itemId;
      else if (s.batchId !== null) at = i + ':batch:' + s.batchId;
    });
    return at;
  }
  /** Une card ou un lot est-il choisi, dans n'importe quel volet de la page ? En montrer un autre le quitterait. */
  function anyShown() {
    return _coexistantes.some(function (one) { var s = one.state(); return s.itemId !== null || s.batchId !== null; });
  }
  function show(what) {
    var parts = String(what || '').split(':'), one = _coexistantes[parts[0]], id = parts.slice(2).join(':');
    if (one && id) one.show(parts[1], id);
  }

  function init(cfg) {
    cfg = cfg || {};
    const qc = cfg.queueContainer;
    if (!qc) return null;

    // Renseignée juste avant le `return` : les gestes de sélection ne peuvent survenir
    // qu'après, puisqu'ils naissent d'un clic de l'utilisateur.
    var api = null;

    const CARD_SEL   = cfg.cardSelector   || '.synthesis-card';
    const BATCH_SEL  = cfg.batchSelector  || '.batch-group';
    const BATCH_ATTR = cfg.batchIdAttr    || 'batchId';     // dataset key (data-batch-id)
    const HL         = cfg.highlightClass || 'inspector-selected';
    const ids = Object.assign({
      banner: 'inspectorBanner', label: 'inspectorLabel', deselect: 'inspectorDeselect',
      actions: 'inspectorActions', hint: 'inspectorActionsHint',
    }, cfg.ids || {});
    // Le bloc de tête du volet (`#right-panel-top`, `base.html`) porte ce qui appartient à la FILE
    // (processus d'Exploitation, catalogue du gestionnaire de modèles) : il cède la place quand un
    // élément est inspecté, et revient à la désélection — règle de Fabien du 2026-12-09, commune à
    // toute page qui monte l'inspecteur : « on affiche le contexte si on clique sur un élément,
    // sinon ce qui appartient à la file ».
    const hideOnInspect = (cfg.hideOnInspect || []).concat(['right-panel-top']);
    const showOnInspect = cfg.showOnInspect || [];   // masqués tant que RIEN n'est sélectionné
    const itemLabel  = cfg.itemLabel  || function (id) { return "l'élément #" + id; };
    // Le lot se dit par son TITRE (identité posée par le serveur sur sa card mère,
    // `data-batch-title`, 2026-10-19), sinon par son numéro. Huit apps et le générateur
    // recopiaient « le batch #N (tous les éléments) » dans leur configuration : la phrase vit ici.
    const batchLabel = cfg.batchLabel || function (id) {
      const g = qc && qc.querySelector(BATCH_SEL + '[data-batch-id="' + id + '"]');
      const h = g && g.querySelector('.batch-group-header');
      const title = (h && h.dataset.batchTitle) || '';
      return (title ? 'le lot « ' + title + ' » (#' + id + ', tous les éléments)'
                    : 'le batch #' + id + ' (tous les éléments)');
    };
    const panel = cfg.panel || {};

    let itemId = null, batchId = null, defaults = null;
    const $ = function (id) { return document.getElementById(id); };

    function clearHighlight() {
      qc.querySelectorAll('.' + HL).forEach(function (c) { c.classList.remove(HL); });
    }

    function toggleSections(inspecting) {
      hideOnInspect.forEach(function (id) {
        const el = $(id);
        if (el) el.style.display = inspecting ? 'none' : '';
      });
      // Symétrique : sections qui n'ont de sens QUE pendant l'inspection (2026-08-19).
      // Sans elle, une section d'actions vide — TITRE COMPRIS — restait affichée en bas du
      // volet « aucune sélection » : le titre annonçait des actions qui n'existaient pas
      // (constaté sur model_manager, « Actions du modèle » sous un volet système).
      showOnInspect.forEach(function (id) {
        const el = $(id);
        if (el) el.style.display = inspecting ? '' : 'none';
      });
      const hint = $(ids.hint);
      if (hint) hint.style.display = inspecting ? 'none' : '';
      if (cfg.settingsTitleSelector) {
        const t = document.querySelector(cfg.settingsTitleSelector);
        if (t) {
          if (!t.dataset.orig) t.dataset.orig = t.innerHTML;
          t.innerHTML = inspecting ? (cfg.settingsTitleInspect || t.dataset.orig) : t.dataset.orig;
        }
      }
    }

    // Contraction française du préfixe : « de » + « le/les … » → « du/des … ».
    // ⚠ Les 9 apps écrivent leur libellé de lot « le batch #N » et le bandeau préfixe
    // « Réglages de » → on lisait « Réglages de le batch #2 » (relevé par Fabien le
    // 2026-08-26). Corriger les 9 libellés aurait recopié la rustine et laissé la 10ᵉ app
    // refaire la faute : une règle de LANGUE se traite une fois, au point d'assemblage.
    // Les libellés d'ÉLÉMENT (« l'élément #N ») s'élident déjà seuls et ne sont pas touchés.
    function _contracter(prefixe, libelle) {
      if (!/\bde$/i.test(prefixe)) return null;               // préfixe personnalisé : on ne touche à rien
      var m = /^(le|les)\s+(.+)$/i.exec(libelle);
      if (!m) return null;
      return { prefixe: prefixe.replace(/de$/i, m[1].toLowerCase() === 'le' ? 'du' : 'des'),
               libelle: m[2] };
    }

    function showBanner(text) {
      const b = $(ids.banner), l = $(ids.label);
      const p = document.getElementById('inspectorPrefix');
      if (p && text) {
        // Le préfixe d'origine est mémorisé : sans ça, une 2ᵉ sélection contracterait « du » → « dudu ».
        if (!p.dataset.prefixeOrigine) p.dataset.prefixeOrigine = p.textContent.trim();
        const c = _contracter(p.dataset.prefixeOrigine, text);
        p.textContent = c ? c.prefixe : p.dataset.prefixeOrigine;
        if (c) text = c.libelle;
      }
      if (l) l.textContent = text;
      if (b) { b.classList.remove('d-none'); b.classList.add('d-flex'); }
    }
    function hideBanner() {
      const b = $(ids.banner);
      if (b) { b.classList.add('d-none'); b.classList.remove('d-flex'); }
    }

    // LES RÉGLAGES D'UNE SÉLECTION attendent les LISTES du volet (`WamaParams.afterOptions`, 2026-12-26) :
    // avant elles, le modèle de la card ne prend pas et les réglages du compte se liraient vides. Eux
    // seuls : la card est choisie aussitôt (surlignage, aperçu, détail, actions). Pendant l'attente le
    // volet montre encore les réglages d'avant : il est INERTE (`panel.hold`), l'utilisateur n'y change rien
    // (ce qu'une liste y change encore : `saveLaid`). Le dernier geste l'emporte. Ils attendent aussi les
    // ENREGISTREMENTS en route qui les changent (`cfg.landing`, `tied`), jusqu'à la réponse : la card se lit
    // une fois rendue à neuf, sinon le volet montrerait la valeur d'avant, que le réglage suivant enregistrerait.
    // Ceux d'une autre card ne le retiennent pas (2026-12-27 ; tous le retenaient, 5 s au plus).
    let turn = 0, waiting = false;
    let ofAccount = true;                    // le volet montre les réglages du compte
    let laid = {};                           // …ou ceux de {item} / {batch} — pendant une attente, la sélection d'avant
    function hold(on) {
      if (on === waiting) return;
      waiting = on;
      if (panel.hold) panel.hold(on);
    }
    /** Les cards d'un lot — jamais sa card MÈRE, qui porte la même classe, ni celles d'un lot rangé dessous. */
    function cardsOf(group) {
      const cards = CARD_SEL + '[data-id]';
      return global.WamaQueueActions ? global.WamaQueueActions.ownCards(group, cards) : Array.from(group.querySelectorAll(cards));
    }
    /** Un enregistrement en route de `of` change-t-il les réglages de la sélection ? Le même élément, le même
     *  lot, ou un lot et l'une de ses cards. */
    function tied(of) { return about(of, itemId, batchId); }
    function about(of, item, batch) {
      if (of.item && item) return String(of.item) === String(item);
      if (of.batch && batch) return String(of.batch) === String(batch);
      const group = qc.querySelector(BATCH_SEL + '[data-batch-id="' + (of.batch || batch) + '"]');
      return !!group && cardsOf(group).some(function (c) { return c.dataset.id === String(of.item || item); });
    }
    let steps = [];                          // les pas d'historique en route : {of: {item}, url, done}
    function landing() { return (cfg.landing && cfg.landing()) || []; }
    function settings(gesture) {
      const mine = ++turn;
      // Relu à chaque étape : une liste qui arrive peut elle-même enregistrer un réglage (`saveLaid`).
      const step = function () {
        if (mine !== turn) return;
        const saves = landing().concat(steps).filter(function (s) { return tied(s.of); });
        if (saves.length) {
          hold(true);
          Promise.all(saves.map(function (s) { return s.done; })).then(step);
          return;
        }
        if (panel.after && panel.after(step)) { hold(true); return; }
        hold(false);
        gesture();
      };
      step();
    }
    /** Avant de poser ceux d'une card ou d'un lot : ceux du compte sont retenus, pour y revenir. */
    function leaveAccount() {
      if (ofAccount && panel.read) defaults = panel.read(true);
      ofAccount = false;
      if (panel.releaseHolds) panel.releaseHolds();
    }
    /** Plus rien d'inspecté (ou plusieurs à la fois) : le volet rend les réglages du compte. */
    function backToAccount() {
      const rest = function () {
        if (panel.releaseHolds) panel.releaseHolds();
        if (panel.idle) panel.idle(null);
        if (!ofAccount && defaults && panel.apply) panel.apply(defaults);
        ofAccount = true;
        laid = {};
      };
      if (ofAccount) { turn++; hold(false); rest(); } else settings(rest);
    }
    /** Un réglage qui vient de changer s'enregistre là où il a été fait, avant que le volet change. */
    function flush() { if (cfg.flush) cfg.flush(); }

    function fillActions(renderFn, arg) {
      const host = $(ids.actions);
      if (!host) return;
      host.innerHTML = '';
      if (renderFn) renderFn(host, arg);
    }
    // Les boutons du volet cliquent ceux de la card (`cloneActions`) : rendue à neuf (un réglage enregistré, son
    // entrée arrivée, un process coché), l'ancienne ne répond plus. Le volet suit la neuve, quel que soit celui
    // qui l'a remplacée. Mesuré le 2026-12-27 : après un réglage, ⚙ ▶ 🗑 du volet ne faisaient plus rien.
    let acting = null;                       // la card dont le volet montre les boutons
    function actOn(card) {
      acting = card;
      fillActions(cfg.renderItemActions, card);
    }
    /** Les mêmes boutons, repris de la card rendue à neuf : un menu qu'on y avait ouvert (⬇ ▾) le reste, le clavier
     *  garde sa place — sur le bouton de même rang et de même rôle (ses classes) ; sinon ni l'un ni l'autre. */
    function actAgain() {
      const host = $(ids.actions), Dropdown = global.bootstrap && global.bootstrap.Dropdown;
      const all = function (what) { return host ? Array.from(host.querySelectorAll(what)) : []; };
      const MENUS = '[data-bs-toggle="dropdown"]', KEYS = 'button, a, input, select, textarea';
      const same = function (was, now, i) {
        return (now.length === was.length && now[i] && now[i].className === was[i].className) ? now[i] : null;
      };
      const list = function (menu) { return menu.parentElement && menu.parentElement.querySelector('.dropdown-menu'); };
      const active = document.activeElement, keys = all(KEYS), menus = all(MENUS);
      const roles = keys.map(function (k) { return { className: k.className }; });
      const held = Dropdown ? menus.map(function (m) { return m.classList.contains('show') && Dropdown.getInstance(m); }) : [];
      const open = held.findIndex(Boolean), at = keys.indexOf(active);
      const scrolled = open >= 0 && list(menus[open]) ? list(menus[open]).scrollTop : 0;
      if (open >= 0) { held[open].hide(); held[open].dispose(); }
      const closed = menus.map(function (m) { return { className: m.className }; });
      actOn(acting);
      const menu = open >= 0 ? same(closed, all(MENUS), open) : null;
      if (menu) Dropdown.getOrCreateInstance(menu).show();
      if (menu && scrolled && list(menu)) list(menu).scrollTop = scrolled;
      const back = at >= 0 ? same(roles, all(KEYS), at) : (menu ? active : null);     // ouvrir un menu prend le clavier
      if (back && back.focus) back.focus({ preventScroll: true });
    }
    if (global.MutationObserver) {
      new global.MutationObserver(function (changes) {
        // POSÉE À SA PLACE par le même geste, jamais retrouvée par son numéro : deux partages portent le même
        // nom, dix apps les mêmes numéros — la card RETIRÉE aurait donné au volet les boutons d'une autre.
        const was = acting;
        changes.forEach(function (change) {
          if (!itemId || Array.from(change.removedNodes).indexOf(acting) < 0) return;
          acting = Array.from(change.addedNodes).find(function (n) {
            return n.dataset && n.dataset.id === acting.dataset.id;
          }) || acting;
        });
        // Une page de REGISTRE se relit entière (« Mon RAG » après un geste, 2026-12-30) et ses numéros y sont
        // uniques : l'élément choisi s'y retrouve par le sien ; retiré, le volet ne garde pas sa fiche.
        if (cfg.uniqueIds && acting === was && acting && itemId && !qc.contains(acting)) {
          acting = Array.from(qc.querySelectorAll(CARD_SEL)).find(function (n) {
            return n.dataset.id === was.dataset.id;
          }) || was;
          if (acting === was) { deselect(); return; }
        }
        if (acting === was) return;
        acting.classList.add(HL);
        actAgain();
        // Rendue à neuf après un réglage : un geste de plus dans son HISTORIQUE — la liste se relit ; au tout
        // premier, la brique paraît.
        if (historyUrl) document.dispatchEvent(new CustomEvent('wama:card-history', { detail: { url: historyUrl } }));
        else fillDetail(acting, shownVersion);
      }).observe(qc, { childList: true, subtree: true });
    }

    // --- Aperçu inline dans le volet (section media/#preview-container) ---
    var previewHost = cfg.previewHost ? $(cfg.previewHost) : document.getElementById('preview-container');
    var previewTitleEl = cfg.previewTitleSel ? $(cfg.previewTitleSel) : document.getElementById('rightPanelMediaTitle');
    var previewPlaceholder = previewHost ? previewHost.innerHTML : '';
    var previewTitleDefault = previewTitleEl ? previewTitleEl.innerHTML : '';
    var infoHost = document.getElementById('inspectorInfo');
    var infoSection = document.getElementById('info-section');
    var mediaSection = document.getElementById('media-section');  // section Médias/aperçu (n'a de sens que pour un ITEM)
    function hideDetail() {
      if (infoHost) infoHost.innerHTML = '';
      if (infoSection) infoSection.style.display = 'none';
      fillCardBricks(null, null);
    }
    // Les BRIQUES que le volet monte pour la card regardée (décision 6 du 2026-12-08,
    // `WAMA_COLLABORATION §7.0bis`) : « Versions » et l'historique de ses gestes, celles des pages
    // d'édition, par le noyau des surfaces hors d'une page (`WamaSurface.view`) — comme une face de la
    // visionneuse. Le détail dit lesquelles (`bricks.slots`, section → brique, `volet.card_bricks`) et
    // ce que chacune montre sous la clé de sa section (`versions`, `history`) ; sans rien à montrer, la
    // section reste masquée. `mounted` : une sélection plus récente l'emporte sur un montage en route.
    var mounted = 0;
    var historyUrl = '';            // la route de l'historique de la card regardée ('' : aucun geste encore)
    var historyOf = null;           // … et cette card : l'historique affiché peut encore être celui de la précédente
    function fillCardBricks(card, d, version) {
      historyUrl = (d && d.history && d.history.url) || '';
      historyOf = card ? card.dataset.id : null;
      var turn = ++mounted;
      var bricks = d && d.bricks;
      document.querySelectorAll('[data-card-brick]').forEach(function (host) {
        var slot = host.dataset.cardBrick, section = host.closest('.right-panel-section');
        var shows = d && d[slot], brick = bricks && bricks.slots && bricks.slots[slot];
        host.innerHTML = '';
        if (section) section.style.display = 'none';
        if (!card || !shows || !brick || !global.WamaApp || !WamaApp.loadScripts) return;
        (bricks.styles || []).forEach(function (href) { WamaApp.loadStyle(href); });
        WamaApp.loadScripts(bricks.scripts || []).then(function () {
          if (turn !== mounted || !global.WamaSurface) return;
          host.innerHTML = '';
          if (section) section.style.display = '';
          // Un CORPS NEUF à chaque montage (relecture du 2026-12-21) : une brique pose ses écouteurs
          // sur le corps qu'on lui donne ; remontée dans l'hôte lui-même, chaque card regardée en
          // ajoutait, et un ↶ partait aussi vers les cards regardées avant. Vidé, l'hôte les emporte.
          var body = document.createElement('div');
          host.appendChild(body);
          global.WamaSurface.view({
            config: { pk: card.dataset.id, card: shows, hooks: {
              show: function (number) { showVersion(card, number); },
              changed: function (number) {
                showVersion(card, String(version || '') === String(number) ? '' : version);
              },
              restored: function () { rereadCard(card); },
            } },
            slots: [{ brick: brick, body: body }],
          });
        });
      });
    }
    // `version` (2026-12-03) : la card telle qu'elle était à cette version gardée ('' : telle qu'elle est).
    var shownVersion = '';
    function fillDetail(card, version) {
      shownVersion = version || '';
      if (!infoHost || !card) { hideDetail(); return; }
      var link = (card.matches && card.matches('[data-preview-url]')) ? card : card.querySelector('[data-preview-url]');
      var purl = link && link.getAttribute('data-preview-url');
      if (!purl) { hideDetail(); return; }
      var durl = purl.replace('/preview/', '/detail/');
      var V = global.WamaCardVersions;
      if (V) durl = V.address(durl, version);
      fetch(durl).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
        if (!d || d.error) { hideDetail(); return; }
        infoHost.innerHTML = renderDetailChips(d);
        if (global.WamaQueueDepth) WamaQueueDepth.nameLineage(card, infoHost);   // d'où elle vient, à tout étage
        // Ses VERSIONS et son HISTORIQUE : deux briques, chacune dans sa section (`fillCardBricks`).
        fillCardBricks(card, d, version);
        if (infoSection) infoSection.style.display = '';
        // Identité + désélection remontées ici → le bandeau Paramètres (#N redondant) est masqué.
        // (Apps portées au détail : le bandeau est RETIRÉ du template — §21.3.6 ; on ne proxifie
        // donc plus par son bouton, le ✕ des Infos appelle la désélection directement.)
        var banner = $(ids.banner);
        if (banner) banner.style.display = 'none';
        var db = infoHost.querySelector('.wama-info-deselect');
        if (db) db.addEventListener('click', deselect);
      }).catch(hideDetail);
    }
    // L'aperçu du volet = l'AFFICHEUR DE FACES commun (`WamaMediaPreview.faceViewer`, 2026-10-28),
    // celui des lignes de job de l'échange de l'assistant : face par défaut, Pendant suivi puis
    // Sortie, onglets des faces, Comparer, double-clic vers la VISIONNEUSE (les cards voisines au
    // clavier). Le volet le portait seul jusque-là ; il n'y ajoute que son titre et le bouton
    // d'agrandissement de ce titre.
    // Ce BOUTON fait ce que fait le double-clic, dans le TITRE de la section (le motif de l'outil
    // de l'Assistant), hors de la zone qui défile. Jusqu'au 2026-10-13 c'était une icône posée en
    // absolu SUR l'aperçu, en simple décor (`pointer-events:none`) : visible mais inerte, et
    // par-dessus l'ascenseur d'un texte long ou d'un PDF (relevé par Fabien).
    var _viewer = null;
    var _openViewer = null;
    function _stopViewer() { if (_viewer) { _viewer.stop(); _viewer = null; } }

    function _showExpandButton() {
      if (!previewTitleEl || !_openViewer) return;
      var btn = previewTitleEl.querySelector('.wama-preview-expand');
      if (!btn) {
        btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'btn btn-sm btn-link p-0 float-end text-secondary wama-preview-expand';
        btn.title = 'Agrandir l’aperçu (ou double-clic dessus)';
        btn.innerHTML = '<i class="fas fa-expand"></i>';
        btn.addEventListener('click', function (e) {
          e.stopPropagation();
          if (_openViewer) _openViewer();
        });
        previewTitleEl.appendChild(btn);
      }
    }

    // Le titre de la section : un texte (le nom de l'élément), ou son contenu d'origine — le bouton
    // d'agrandissement y est reposé tant qu'un aperçu est montré.
    function _setPreviewTitle(text) {
      if (!previewTitleEl) return;
      if (text == null) previewTitleEl.innerHTML = previewTitleDefault;
      else previewTitleEl.textContent = text;
      _showExpandButton();
    }

    function restorePreview() {
      _stopViewer();
      _openViewer = null;
      // Ce qui jouait s'arrête : un lecteur audio commun vit hors du DOM (2026-10-15).
      if (previewHost && _P().releaseMedia) _P().releaseMedia(previewHost);
      if (previewHost) previewHost.innerHTML = previewPlaceholder;
      _setPreviewTitle(null);
    }
    // Regarder une version : l'aperçu et les infos de la MÊME card, relus à cette version.
    function showVersion(card, version) {
      fillPreview(card, version ? 'Aperçu — version ' + version : 'Aperçu', version);
      fillDetail(card, version);
    }
    function fillPreview(card, title, version) {
      _stopViewer();
      var P = _P();
      if (!previewHost || !card || !P.faceViewer) return;
      var link = (card.matches && card.matches('[data-preview-url]')) ? card : card.querySelector('[data-preview-url]');
      var url = link && link.getAttribute('data-preview-url');
      if (!url) { restorePreview(); return; }
      // L'adresse de l'ÉLÉMENT, sans la face que porte le lien (`?side=input` du nom d'entrée).
      if (P.itemAddress) url = P.itemAddress(url);
      if (version && global.WamaCardVersions) url = WamaCardVersions.address(url, version);
      // Défaut INTELLIGENT (2026-07-12) : item terminé → la SORTIE (le serveur replie sur
      // l'entrée si l'app n'a pas de result_file), sinon l'entrée ; en cours, la face PENDANT
      // suivie (auto-arrêt si l'app ne publie rien) — la règle de l'afficheur commun.
      // Une autre card : sa lecture part de son début (un afficheur neuf, une horloge neuve).
      var viewer = P.faceViewer(previewHost, url, {
        compact: true,
        card: card,
        // Une version est un résultat fini, quoi que fasse la card depuis.
        status: function () { return version ? 'SUCCESS' : (card.dataset && card.dataset.status) || ''; },
        autoplay: (cfg.autoplay != null) ? cfg.autoplay : global.WAMA_INSPECTOR_AUTOPLAY,
        onShown: function (d) {
          _openViewer = viewer.open;
          if (title && d.side !== 'during') _setPreviewTitle(title);
          else _showExpandButton();
        },
        onEmpty: restorePreview,
      });
      _viewer = viewer;
      viewer.refresh();
    }

    // Agrégats (file / batch) affichés dans la section Infos quand rien / un batch est sélectionné.
    // Compteurs NON recomptes : on LIT les sources serveur uniques.
    // File -> window.WamaQueueStats (wama-global-progress.js). Batch -> data-* de la card mere
    // (_batch_card.html, depuis build_batches_list). Une source, plusieurs vues.
    function _fileCounts() {
      var s = global.WamaQueueStats;
      if (!s) return null;
      var t = s.total || 0, d = s.done || 0, r = s.running || 0, f = s.failed || 0;
      return { total: t, success: d, running: r, failure: f, pending: Math.max(0, t - d - r - f) };
    }
    function _batchCounts(group) {
      var h = group && group.querySelector('[data-batch-total]');
      if (!h) return { total: 0, success: 0, running: 0, failure: 0, pending: 0 };
      var n = function (a) { return parseInt(h.getAttribute(a) || '0', 10) || 0; };
      var t = n('data-batch-total'), su = n('data-batch-success'), ru = n('data-batch-running'), fa = n('data-batch-failure');
      return { total: t, success: su, running: ru, failure: fa, pending: Math.max(0, t - su - ru - fa) };
    }
    function _renderAggInfo(label, c) {
      var chip = function (icon, n) { return '<span class="wama-chip"><i class="fas ' + icon + '"></i> ' + n + '</span>'; };
      var chips = chip('fa-layer-group', 'Total ' + c.total)
        + (c.success ? '<span class="wama-chip"><i class="fas fa-check text-success"></i> ' + c.success + '</span>' : '')
        + (c.running ? '<span class="wama-chip"><i class="fas fa-spinner text-warning"></i> ' + c.running + '</span>' : '')
        + (c.pending ? '<span class="wama-chip"><i class="fas fa-clock text-body-secondary"></i> ' + c.pending + '</span>' : '')
        + (c.failure ? '<span class="wama-chip"><i class="fas fa-xmark text-danger"></i> ' + c.failure + '</span>' : '');
      return '<div class="small text-body-secondary mb-1">' + label + '</div><div class="d-flex flex-wrap gap-1">' + chips + '</div>';
    }
    // #media-section = aperçu du média, qui n'a de sens que pour un ITEM sélectionné.
    // Exceptions déclarées par l'app via keepMediaSection : certaines pages y logent un
    // contenu permanent au lieu d'un aperçu.
    //   true           → jamais masqué (contenu permanent en toutes circonstances)
    //   'no-selection' → visible HORS sélection, masqué dès qu'un item/batch est inspecté.
    //                    model_manager y place les ressources système (CPU/RAM/GPU/Disque) :
    //                    elles cèdent la place à l'inspecteur du modèle, sinon il faut
    //                    scroller tout le monitoring pour atteindre les infos du modèle.
    function setMediaSection(visible) {
      if (!mediaSection) return;
      if (cfg.keepMediaSection === 'no-selection') {
        mediaSection.style.display = visible ? 'none' : '';
        return;
      }
      if (!visible && cfg.keepMediaSection) return;
      mediaSection.style.display = visible ? '' : 'none';
    }
    function showQueueInfo() {
      setMediaSection(false);
      if (!infoHost) return;
      var c = _fileCounts();
      if (!c || !c.total) { hideDetail(); return; }
      infoHost.innerHTML = _renderAggInfo('<i class="fas fa-list text-info"></i> File · ' + c.total + ' élément' + (c.total > 1 ? 's' : ''), c);
      if (infoSection) infoSection.style.display = '';
      var banner = $(ids.banner); if (banner) banner.style.display = '';
    }
    function showBatchInfo(bid, group) {
      setMediaSection(false);
      if (!infoHost) return;
      var c = _batchCounts(group);
      // Le TITRE du lot (identité posée par le serveur sur sa card mère, `data-batch-title`,
      // 2026-10-19) ; sans titre, le numéro seul, comme avant.
      var header = group && group.querySelector ? group.querySelector('.batch-group-header') : null;
      var title = (header && header.dataset.batchTitle) || '';
      // Le NUMÉRO et la DATE sur leur ligne, jamais dans le titre tronqué (2026-10-21, lot #489 :
      // un nom de fichier de 39 caractères poussait « #489 » sous les points de suspension, et la
      // date n'était qu'en tête de la card mère).
      var created = (header && header.dataset.batchCreated) || '';
      infoHost.innerHTML = '<div class="d-flex align-items-center gap-2"><strong class="text-body-emphasis text-truncate"'
        + (title ? ' title="' + escapeHtml(title) + '">' + escapeHtml(title) : '>Batch') + '</strong>'
        + '<button type="button" class="btn btn-sm btn-link text-body-secondary p-0 ms-auto wama-info-deselect" title="Fermer la sélection"><i class="fas fa-xmark"></i></button></div>'
        + '<small class="text-body-secondary d-block mb-1" data-batch-field="identity">#' + escapeHtml(bid)
        + (created ? ' · <i class="fas fa-calendar-alt"></i> créé le ' + escapeHtml(created) : '') + '</small>'
        + _renderAggInfo('<i class="fas fa-layer-group text-info"></i> ' + c.total + ' élément' + (c.total > 1 ? 's' : ''), c)
        // L'ORDRE du lot qui tourne et sa bascule (2026-12-24, `ROUTE §10.6` 4.5 : « bande et
        // volet ») : le miroir de la ligne de la card mère, tenu par la brique qui la lit
        // (`queue-actions.js`) — le volet ne relit ni ne recalcule rien.
        + '<div class="wama-batch-order" data-batch-order-mirror hidden></div>';
      if (global.WamaQueueActions && global.WamaQueueActions.mirrorBatchOrder) {
        global.WamaQueueActions.mirrorBatchOrder(group, infoHost.querySelector('[data-batch-order-mirror]'));
      }
      if (infoSection) infoSection.style.display = '';
      var banner = $(ids.banner); if (banner) banner.style.display = 'none';
      var db = infoHost.querySelector('.wama-info-deselect');
      // ✕ → `deselect` EN DIRECT, comme le ✕ du chemin ITEM (fillDetail, plus haut).
      // Ce chemin proxifiait encore par le bouton du bandeau (`$(ids.deselect).click()`),
      // reliquat d'avant le 2026-07-08 : ce jour-là la mini-card « Réglages de l'élément #N »
      // a été RETIRÉE des apps portées au détail (PROJECT_STATUS §21.3.6) et le chemin item
      // est passé à l'appel direct — le chemin BATCH a été oublié. Conséquence mesurée le
      // 2026-08-22 : sans bandeau dans la page, `od` vaut null et le clic ne faisait RIEN
      // sur 7 pages (anonymizer, composer, converter, describer, enhancer, reader,
      // transcriber) ; seul Échap désélectionnait. Le proxy n'avait aucune vertu propre —
      // sur les pages AVEC bandeau il déclenchait ce même `deselect` (écouteur posé plus bas),
      // et `showBatchInfo` masque le bandeau juste au-dessus.
      if (db) db.addEventListener('click', deselect);
    }

    // ══ SÉLECTION MULTIPLE (Ctrl / Maj) ═══════════════════════════════════════════════════
    //
    // UNE SEULE sélection dans WAMA (arbitrage Fabien, 2026-09-04) : celle du drag&drop EST
    // celle de l'inspecteur. Le clic simple garde donc exactement son comportement d'avant
    // (1 card → détail) ; Ctrl/Maj l'étendent, et le volet bascule ici.
    //
    // ⚠ L'inspecteur ne DÉCIDE pas de la sélection, il la SUIT : `wama-queue-dnd.js` émet
    // `wama:selection-change`, ici on ne fait que rendre. Deux briques qui décideraient
    // chacune de « ce qui est sélectionné » finiraient par ne pas être d'accord — et c'est
    // l'écran qui trancherait, au hasard de l'ordre des écouteurs.
    //
    // Ce qu'on affiche est délibérément MAIGRE : combien, et les deux gestes de composition
    // (former un lot / sortir du lot). Pas de réglages — appliquer des réglages à N éléments
    // hétérogènes est une autre question (héritage batch→item, conventions §9.9), et la
    // trancher au passage aurait été la trancher mal.
    function showMultiInfo(cards) {
      setMediaSection(false);
      if (!infoHost) return;
      flush();
      itemId = null; batchId = null;
      clearHighlight();
      // ⚠ Le volet RÉGLAGES doit lâcher les valeurs du dernier élément inspecté. Sans ça il
      // continue d'afficher « Paramètres de l'élément » avec le moteur, les mots-clés et les
      // interrupteurs d'UNE card pendant que N sont sélectionnées — un volet qui ment sur ce
      // qu'il édite, et dont un Enregistrer aurait écrit on ne sait où. Vu à la capture du
      // smoke, pas au code.
      backToAccount();
      var n = cards.length;
      var dansLot = cards.filter(function (c) { return !!c.closest('.batch-group'); }).length;
      var q = cards[0] && cards[0].closest('[data-wama-dnd]');
      var d = q ? q.dataset : {};
      var actions = '';
      // Un bouton n'apparaît que si la route existe ET que le geste a un sens ici : proposer
      // « sortir du lot » quand rien n'est dans un lot est un bouton mort de plus.
      if (d.dndMergeUrl && n > 1) {
        actions += '<button type="button" class="btn btn-sm btn-outline-info wama-multi-group">'
                 + '<i class="fas fa-layer-group"></i> Former un lot</button>';
      }
      if (d.dndRemoveUrl && dansLot) {
        actions += '<button type="button" class="btn btn-sm btn-outline-secondary wama-multi-ungroup">'
                 + '<i class="fas fa-object-ungroup"></i> Sortir du lot (' + dansLot + ')</button>';
      }
      infoHost.innerHTML =
        '<div class="d-flex align-items-center gap-2 mb-2">'
        + '<strong class="text-body-emphasis"><i class="fas fa-check-double text-info"></i> '
        + n + ' éléments sélectionnés</strong>'
        + '<button type="button" class="btn btn-sm btn-link text-body-secondary p-0 ms-auto wama-info-deselect"'
        + ' title="Fermer la sélection"><i class="fas fa-xmark"></i></button></div>'
        + (actions ? '<div class="d-flex flex-wrap gap-1">' + actions + '</div>' : '')
        + '<div class="small text-body-secondary mt-2">Glissez la sélection sur une card pour former '
        + 'un lot, ou entre deux cards pour la déplacer.</div>';
      if (infoSection) infoSection.style.display = '';
      var banner = $(ids.banner); if (banner) banner.style.display = 'none';
      var db = infoHost.querySelector('.wama-info-deselect');
      if (db) db.addEventListener('click', function () {
        if (global.WamaQueueDnd) WamaQueueDnd.clear(q);
        deselect();
      });
      var g = infoHost.querySelector('.wama-multi-group');
      if (g) g.addEventListener('click', function () { _multiGrouper(cards, d); });
      var u = infoHost.querySelector('.wama-multi-ungroup');
      if (u) u.addEventListener('click', function () { _multiSortir(cards, d); });
      toggleSections(true);
      // ⚠ …puis on REND son titre neutre au volet Réglages. `toggleSections(true)` pose le
      // libellé d'inspection (« Paramètres de l'ÉLÉMENT »), juste pour un item ou un lot,
      // faux pour une sélection multiple : les valeurs affichées sont les défauts, plus
      // celles d'aucune card en particulier. Titre et contenu doivent dire la même chose —
      // c'est un titre qui ment qui rend un volet dangereux, pas un volet vide.
      if (cfg.settingsTitleSelector) {
        var t = document.querySelector(cfg.settingsTitleSelector);
        if (t && t.dataset.orig) t.innerHTML = t.dataset.orig;
      }
    }

    function _csrf() { var m = document.cookie.match(/csrftoken=([^;]+)/); return m ? m[1] : ''; }

    function _multiGrouper(cards, d) {
      var fd = new FormData();
      cards.forEach(function (c) { fd.append('ids', c.dataset.id); });
      fetch(d.dndMergeUrl, { method: 'POST', headers: { 'X-CSRFToken': _csrf() }, body: fd })
        // Le statut est retenu : sans lui, un 404 se racontait « ces éléments ne peuvent pas
        // former un lot » — un motif MÉTIER pour une panne de TRANSPORT, qui envoie chercher
        // le défaut au mauvais endroit.
        .then(function (r) {
          return r.json().catch(function () { return {}; }).then(function (res) {
            if (!r.ok && res && res.reason === undefined) res.reason = 'le serveur a répondu ' + r.status;
            return res;
          });
        })
        .then(function (res) {
          if (res && res.consolidated) { location.reload(); return; }
          var msg = res && res.reason ? res.reason : 'ces éléments ne peuvent pas former un lot';
          if (global.WamaApp && WamaApp.toast) WamaApp.toast('Lot impossible — ' + msg, 'error');
          else alert('Lot impossible — ' + msg);
        });
    }

    // Substitution du pk — brique commune `WamaApp.getUrl` (segment `/0/` où qu'il soit).
    // ⚠ L'expression écrite ici (`\/0\/?$`) ne remplaçait le `0` qu'en FIN d'URL : sur les
    // routes de l'imager (`/imager/queue/0/remove-from-batch/`, pk au MILIEU) le gabarit
    // repartait tel quel → 404 sur pk=0, puis `location.reload()` → « rien ne change ».
    // Le même défaut vivait à l'identique dans `wama-queue-dnd.js:withPk` : une garde se pose
    // avec ses jumeaux, et celle-ci était une brique commune réécrite deux fois en moins bien.
    function _avecPk(gabarit, pk) {
      if (global.WamaApp && WamaApp.getUrl) return WamaApp.getUrl(gabarit, pk);
      return (gabarit || '').replace('/0/', '/' + pk + '/');
    }

    function _multiSortir(cards, d) {
      // Séquentiel : chaque sortie recalcule le lot d'origine (et peut le supprimer).
      var aSortir = cards.filter(function (c) { return !!c.closest('.batch-group'); });
      // ⚠ Les réponses étaient IGNORÉES et le `.then` rechargeait quoi qu'il arrive : un 404
      // (pk non substitué) ou un refus métier produisait le même écran qu'un succès. C'est ce
      // qui rendait le défaut de l'imager indétectable à l'usage — « rien ne change », sans un
      // mot. On s'arrête au premier échec et on le DIT.
      aSortir.reduce(function (p, c) {
        return p.then(function (motif) {
          if (motif) return motif;
          return fetch(_avecPk(d.dndRemoveUrl, c.dataset.id),
                       { method: 'POST', headers: { 'X-CSRFToken': _csrf() } })
            .then(function (r) {
              if (!r.ok) return 'le serveur a répondu ' + r.status;
              return r.json().catch(function () { return {}; }).then(function (res) {
                return (res && res.unwrapped === false) ? (res.reason || 'refusé') : null;
              });
            });
        });
      }, Promise.resolve(null)).then(function (motif) {
        if (!motif) { location.reload(); return; }
        var msg = 'Sortie du lot impossible — ' + motif;
        if (global.WamaApp && WamaApp.toast) WamaApp.toast(msg, 'error'); else alert(msg);
      });
    }

    // `el` : la card VISÉE, quand l'appelant la tient (clic, flèches, visionneuse). Le journal et le
    // calendrier mêlent les éléments de dix apps : deux cards y portent le même `data-id` (le n° 5
    // du transcriber et celui de l'imager), et la recherche par numéro prenait la première
    // (2026-10-18). Sans `el`, l'appel d'une app reste celui d'avant.
    function selectItem(id, el) {
      const card = (el && qc.contains(el)) ? el : qc.querySelector(CARD_SEL + '[data-id="' + id + '"]');
      if (!card) return;
      // Pas encore chargée (`wama-queue.js`, chargement progressif) : ses réglages se liraient vides.
      if (global.WamaQueue && WamaQueue.afterWhole && WamaQueue.afterWhole(card, function () { selectItem(id); })) return;
      flush();
      // APRÈS le garde : une sélection qui échoue ne doit pas défaire celle d'à côté.
      _cederLaMain(api);
      itemId = id; batchId = null;
      clearHighlight(); card.classList.add(HL);
      settings(function () {
        leaveAccount();
        laid = { item: id };
        // Rendue à neuf pendant l'attente (son résultat arrivé) : ses réglages se lisent sur la neuve.
        const now = (card.isConnected === false && qc.querySelector(CARD_SEL + '[data-id="' + id + '"]')) || card;
        if (panel.idle) panel.idle(now);
        const held = cfg.cardSettings ? cfg.cardSettings(now) : null;
        if (panel.apply && held) panel.apply(held);
        if (cfg.filled) cfg.filled(id, held);
        // Une FILLE d'un lot : « faire de ses réglages la référence du lot », à côté de ses réglages.
        if (panel.align) panel.align(now.closest ? now.closest(BATCH_SEL) : null, now);
      });
      actOn(card);
      fillPreview(card, 'Aperçu');
      setMediaSection(true);
      fillDetail(card);
      toggleSections(true);
      showBanner(itemLabel(id));
    }

    function selectBatch(bid) {
      const group = qc.querySelector(BATCH_SEL + '[data-batch-id="' + bid + '"]');
      if (!group) return;
      // Le volet d'un lot compare les réglages de ses filles : il les lui faut toutes.
      if (global.WamaQueue && WamaQueue.afterWhole && WamaQueue.afterWhole(group, function () { selectBatch(bid); })) return;
      flush();
      _cederLaMain(api);                       // cf. selectItem
      batchId = bid; itemId = null;
      clearHighlight(); group.classList.add(HL);
      settings(function () {
        leaveAccount();
        laid = { batch: bid };
        if (panel.idle) panel.idle(null);
        // Réglages = ceux de sa 1re card — jamais de la card MÈRE, qui porte la même classe et aucun réglage : le
        // volet gardait ceux de la sélection d'avant, et le réglage suivant les écrivait sur tout le lot (2026-12-27).
        const first = cardsOf(group)[0];
        if (first && panel.apply && cfg.cardSettings) panel.apply(cfg.cardSettings(first));
        // Le volet montre le 1er élément, mais il parle pour le LOT : ce que les filles ne partagent
        // pas n'est pas posté tant qu'on n'y touche pas (toucher un curseur reposte tout le volet).
        if (panel.holdDivergences) panel.holdDivergences(group);
        // Les valeurs PROPRES des filles sous chaque ligne, et « réaligner » (2026-11-05).
        if (panel.align) panel.align(group, null);
      });
      fillActions(cfg.renderBatchActions, bid);
      showBatchInfo(bid, group);
      toggleSections(true);
      showBanner(batchLabel(bid));
    }

    function deselect() {
      flush();
      itemId = null; batchId = null;
      clearHighlight();
      backToAccount();
      const host = $(ids.actions);
      if (host) host.innerHTML = '';
      toggleSections(false);
      hideBanner();
      restorePreview();
      showQueueInfo();
      // Pendant contraire de renderItemActions : l'app remet SON volet à l'état
      // « aucune sélection » (invite, boutons d'action…). Indispensable parce que
      // la désélection a PLUSIEURS chemins — clic sur la croix, touche Échap,
      // clic hors card. Une app qui ne branchait que le clic laissait le volet
      // dans un état bâtard après Échap (constaté sur model_manager).
      if (cfg.onDeselect) { try { cfg.onDeselect(); } catch (e) { console.warn('onDeselect:', e); } }
    }

    /** Rend la promesse de l'enregistrement d'une card ou d'un lot ; rien pour ceux du compte. */
    function save() {
      if (waiting) return null;      // le volet ne montre pas encore les réglages de la sélection
      return saveOf(itemId, batchId);
    }
    function saveOf(item, batch) {
      if (batch) return cfg.saveBatch ? cfg.saveBatch(batch) : null;
      if (item)  return cfg.saveItem  ? cfg.saveItem(item)   : null;
      if (cfg.saveGlobal) cfg.saveGlobal();
      return null;
    }
    /** Le volet attend la sélection, et ce qu'il montre ENCORE vient de changer : la liste du mode choisi sur
     *  la card d'avant est arrivée, sans son modèle. C'est cette card-là qu'on enregistre. Faux sans attente. */
    function saveLaid() {
      if (!waiting) return false;
      saveOf(laid.item, laid.batch);
      return true;
    }

    // Délégation : clic card → inspecteur item ; clic en-tête batch → inspecteur batch.
    // (on ignore boutons/liens/champs et les zones d'actions pour ne pas voler leurs clics.)
    qc.addEventListener('click', function (e) {
      if (e.target.closest('button, a, input, select, textarea, .wama-card-preview, .wcv3-inputs, .btn-group-actions')) return;
      const card = e.target.closest(CARD_SEL);
      if (card && card.dataset.id) { selectItem(card.dataset.id, card); return; }
      const batch = e.target.closest(BATCH_SEL);
      if (batch && batch.dataset[BATCH_ATTR]) selectBatch(batch.dataset[BATCH_ATTR]);
    });

    // La sélection multiple est ANNONCÉE par `wama-queue-dnd.js`, jamais décidée ici.
    // 0 ou 1 élément → on laisse le chemin d'avant faire son travail (`deselect`/`selectItem`
    // ont déjà été appelés par le clic) ; ≥ 2 → le volet passe en vue de sélection.
    qc.addEventListener('wama:selection-change', function (e) {
      const sel = (e.detail && e.detail.cards) || [];
      if (sel.length >= 2) showMultiInfo(sel);
      else if (!sel.length && !itemId && !batchId) deselect();
    });
    const db = $(ids.deselect);
    if (db) db.addEventListener('click', deselect);
    // La card est REDEMANDÉE au serveur et reste choisie : son résultat et ses réglages ont changé.
    // Deux relectures qui se suivent : la dernière demandée seule compte, sur la card de la file à CET instant.
    const rereads = {};
    let reread = Promise.resolve();          // la dernière : sa card est posée dans la file
    function rereadCard(card, busy) {     // `busy(card)` : elle vient d'être prise en main, cette lecture attendra
      const id = card.dataset.id, mine = rereads[id] = (rereads[id] || 0) + 1;
      const holder = card.closest('[data-card-url]');
      const fetched = holder && global.WamaApp && WamaApp.fetchCard
        ? WamaApp.fetchCard(holder.dataset.cardUrl, card.dataset.id) : Promise.resolve(null);
      reread = fetched.catch(function () { return null; }).then(function (fresh) {
        if (mine !== rereads[id]) return;
        const chosen = String(itemId) === String(id), now = (chosen && inspectedCard()) || card;
        if (busy && busy(now, fresh)) return;
        if (fresh && now.isConnected) now.replaceWith(fresh);
        else if (holder && !fresh && WamaApp.toast) WamaApp.toast('La file montre encore les réglages précédents : rechargez la page.', 'warning');
        if (chosen) selectItem(itemId, fresh || now);
      });
    }

    // Une version vient d'être gardée (menu, modale, lot) : la card inspectée la montre aussitôt — dans son
    // état PRÉSENT, l'aperçu avec les infos, même si on en regardait une autre.
    document.addEventListener('wama:card-versions', function (e) {
      const card = itemId != null && Array.prototype.filter.call(
        qc.querySelectorAll(CARD_SEL + '[data-id="' + itemId + '"]'),
        function (c) { return c.classList.contains(HL); })[0];
      const at = card && global.WamaShare && WamaShare.coordonnees(card);
      if (at && at.surface === e.detail.surface && e.detail.pks.indexOf(at.pk) >= 0) showVersion(card, '');
    });

    // Une version a suivi son originale pendant que la page était ouverte (`wama:cards-moved`, 2026-12-28) : sa card est
    // redemandée, sans recharger la page. Jamais sous les mains de la personne — sa ⚙ ouverte, un champ du volet en
    // cours de saisie, un son ou une vidéo qui joue : elle attend, et se relit dès que c'est fini.
    const behind = {};
    let again = null;
    function inHand(card) {
      const at = document.activeElement;
      const typing = at && (card.contains(at) || (String(itemId) === String(card.dataset.id) && !qc.contains(at)))
        && (at.isContentEditable || (/^(INPUT|TEXTAREA|SELECT)$/.test(at.tagName) && !/^(checkbox|radio|button)$/.test(at.type)));
      return !!document.querySelector('.modal.show') || typing || !!(global.WamaApp && WamaApp.isAudioPlaying && WamaApp.isAudioPlaying())
        || Array.prototype.some.call(document.querySelectorAll('video'), function (m) { return !m.paused && !m.ended && !m.loop; });
    }
    function readMoved() {
      Object.keys(behind).forEach(function (key) {
        const at = behind[key];
        const card = Array.prototype.filter.call(qc.querySelectorAll(CARD_SEL + '[data-id="' + at.pk + '"]'), function (c) {
          const its = !c.classList.contains('is-batch') && global.WamaShare && WamaShare.coordonnees(c);
          return its && its.surface === at.surface;
        })[0];
        if (card && inHand(card)) return;
        delete behind[key];
        if (card) rereadCard(card, function (now, fresh) {
          // Pas de réponse (WAMA relancé) : on redemande quelques fois, de plus en plus tard, avant de le dire.
          if (!fresh && (at.tries = (at.tries || 0) + 1) > 5) return false;
          if (fresh && !inHand(now)) return false;
          behind[key] = at;
          waitMoved(fresh ? 0 : at.tries);
          return true;
        });
      });
      waitMoved();
    }
    function waitMoved(tries) {
      clearTimeout(again);
      if (Object.keys(behind).length) again = setTimeout(readMoved, 2000 * Math.pow(2, tries || 0));
    }
    document.addEventListener('wama:cards-moved', function (e) {
      e.detail.cards.forEach(function (at) { behind[at.surface + ':' + at.pk] = at; });
      readMoved();
    });

    // Un PREMIER geste sur la card regardée (la zone temporelle de l'aperçu l'annonce,
    // `wama:card-history`) : la brique de l'historique, absente tant qu'il n'y en avait aucun, paraît.
    document.addEventListener('wama:card-history', function () {
      const section = document.getElementById('history-section');
      if (itemId == null || !section || section.style.display !== 'none') return;
      const card = inspectedCard();
      if (card) fillDetail(card, '');
    });
    function inspectedCard() {
      return Array.prototype.filter.call(
        qc.querySelectorAll(CARD_SEL + '[data-id="' + itemId + '"]'),
        function (c) { return c.classList.contains(HL); })[0];
    }
    /** La card de la file dont `url` est l'historique (`/api/card/<surface>/<pk>/history/`) — celle du volet, ou une
     *  autre : la visionneuse passée à la voisine défait les gestes de la voisine. */
    function cardOfHistory(url) {
      const named = function (id) { return qc.querySelector(CARD_SEL + '[data-id="' + id + '"]'); };
      if (url && url === historyUrl && historyOf != null) {
        return (String(historyOf) === String(itemId) && inspectedCard()) || named(historyOf);
      }
      const at = /\/card\/([^/]+)\/(\d+)\/history\//.exec(url || ''), card = at && named(at[2]);
      const its = card && global.WamaShare && WamaShare.coordonnees(card);
      return its && its.surface === at[1] ? card : null;
    }
    // Un pas de l'historique a changé ses RÉGLAGES (`WamaApp.postSettings`, 2026-12-27) : la card, sa bande
    // d'étapes et les valeurs du volet se relisent.
    document.addEventListener('wama:card-settings', function (e) {
      const url = (e.detail && e.detail.url) || '', step = steps.filter(function (s) { return s.url === url; })[0];
      const card = step ? (String(step.of.item) === String(itemId) && inspectedCard())
                          || qc.querySelector(CARD_SEL + '[data-id="' + step.of.item + '"]') : cardOfHistory(url);
      if (card) rereadCard(card);
    });

    // Un pas de l'historique d'une card de la file (`WamaApp.stepHistory`) : le réglage à peine touché et ceux en route
    // passent d'abord. Il compte comme un enregistrement en route (`settings`) jusqu'à la card relue : le volet ne se
    // laisse pas toucher tant qu'il montre les valeurs d'avant — le réglage suivant porterait tout, et les remettrait.
    document.addEventListener('wama:card-step', function (e) {
      const url = (e.detail && e.detail.url) || '', card = cardOfHistory(url);
      if (!card) return;
      flush();
      const id = card.dataset.id, mine = { of: { item: id }, url: url };
      landing().concat(steps).forEach(function (s) { if (about(s.of, id, null)) e.detail.wait.push(s.done); });
      mine.done = e.detail.over.then(function (changed) { return changed ? reread : null; }).then(function () {
        steps = steps.filter(function (s) { return s !== mine; });
      });
      steps.push(mine);
      // Déjà en attente : la pose des réglages de la sélection relit `steps`, et ne se remplace pas par rien.
      if (tied(mine.of) && !waiting) settings(function () {});
    });

    // La visionneuse refermée sur une AUTRE card que celle d'où on l'a ouverte la désigne
    // (`media-preview.js`, `wama:preview-card`) : le volet la sélectionne — une seule sélection,
    // et les flèches du volet reprennent de là.
    qc.addEventListener('wama:preview-card', function (e) {
      const card = e.target && e.target.closest && e.target.closest(CARD_SEL);
      if (!card || !card.dataset.id || !qc.contains(card)) return;
      selectItem(card.dataset.id, card);
      if (card.scrollIntoView) card.scrollIntoView({ block: 'nearest' });
    });

    // ── Navigation clavier (générique) ──────────────────────────────────────
    // Les flèches (↑/↓, et ←/→ depuis le 2026-12-13) : déplacent la sélection dans la file — UNIQUEMENT si quelque chose est déjà sélectionné
    // (on n'usurpe pas le scroll de page tant que l'utilisateur n'est pas « entré » dans la file).
    // Entrée/Espace : active la card (événement `wama:card-activate`). Échap : déselectionne.
    //
    // Les ARRÊTS sont ceux de la file, dans l'ordre de la page : chaque LOT (sa card mère), puis
    // ses filles, et chaque card seule (`queueStops`). Mesuré le 2026-10-14 (relevé par Fabien :
    // « avant je pouvais naviguer à travers toutes les cards batch, filles, unitaires ; maintenant
    // ça bloque ») : la liste était `CARD_SEL`, que la card MÈRE porte aussi (`card_class` de
    // `_queue_entry.html`, depuis le 2026-08-25) sans `data-id` — ↓ d'une card seule vers un lot
    // visait la mère, qui n'avait pas d'identifiant, et rien ne bougeait ; un lot sélectionné,
    // lui, ignorait les flèches. Une fille d'un lot REPLIÉ ouvre son lot quand on l'atteint
    // (`_reveal`) : sélectionnée cachée, elle laissait la file immobile à l'écran.
    // ⚠ Une card écartée par un FILTRE (`.wama-f-hors-filtre`, posé par la barre de filtrage
    // commune, sur elle ou sur son enrobage) n'est pas un arrêt : sans cela ↑/↓ sélectionnait des
    // cards invisibles (relevé par Fabien sur le model manager, 2026-09-23).
    function stopEntries(beyond) {
      return Array.prototype.slice.call(qc.querySelectorAll(CARD_SEL + ', ' + BATCH_SEL))
        .filter(function (el) {
          return !el.closest('.wama-f-hors-filtre')
            && !(global.WamaQueue && WamaQueue.masked && WamaQueue.masked(el, beyond));
        })
        .map(function (el) {
          if (el.matches(BATCH_SEL)) return { batch: el.dataset[BATCH_ATTR] || '', el: el };
          return { id: el.dataset.id, el: el };
        });
    }
    function _reveal(el) {
      // Hors du lot où l'on est entré (`wama-queue-depth.js`), un arrêt est masqué : en sortir d'abord.
      if (global.WamaQueueDepth) WamaQueueDepth.reveal(el);
      const fold = el.closest('.collapse');
      const scroll = function () { el.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); };
      if (fold && !fold.classList.contains('show') && global.bootstrap && bootstrap.Collapse) {
        fold.addEventListener('shown.bs.collapse', scroll, { once: true });
        bootstrap.Collapse.getOrCreateInstance(fold, { toggle: false }).show();
        return;
      }
      scroll();
    }
    // La boîte d'un arrêt à l'écran (`gridStop`) : la card, ou la card MÈRE d'un lot (son enrobage
    // n'a pas de boîte en mosaïque) ; `null` cachée — une fille d'un lot replié.
    function _box(e) {
      const el = e.id ? e.el : (e.el.querySelector('.is-batch') || e.el);
      const r = el && el.getBoundingClientRect ? el.getBoundingClientRect() : null;
      return (r && r.width > 0 && r.height > 0)
        ? { left: r.left, top: r.top, right: r.right, bottom: r.bottom } : null;
    }
    function moveSelection(dir, count, axis) {
      let entries = stopEntries(), i = gridStop(queueStops(entries), entries.map(_box), { id: itemId, batch: batchId }, dir, count, axis);
      // Au bord du lot où l'on est ENTRÉ, la file continue : la flèche en sort.
      if (i < 0 && axis && (qc.closest('[data-queue-entered]') || qc.querySelector('[data-queue-entered]'))) {
        entries = stopEntries(true);
        i = beyondShown(queueStops(entries), entries.map(_box), dir);
      }
      if (i < 0) return;
      const e = entries[i];
      if (e.id) selectItem(e.id, e.el); else selectBatch(e.batch);
      _reveal(e.id ? e.el : (e.el.querySelector('.is-batch') || e.el));
    }
    // Le clavier de la sélection : une inscription PRIORITAIRE au clavier commun (`wama-keys.js`,
    // 2026-10-29). Il décide à sa place ce que cet écouteur refaisait à la main — une saisie, une
    // MODALE ouverte (↑/↓ déplaçaient la sélection derrière la visionneuse, mesuré le 2026-10-13),
    // et désormais un PANNEAU en dialogue (↓ dans les notifications déplaçait aussi la card, Échap
    // qui le fermait la désélectionnait — mesuré le 2026-10-29) ou un bouton atteint au clavier
    // (Entrée l'active au lieu de déplier la card). Toute page le charge (`base.html`) ; un banc
    // V8 qui monte le panneau seul s'en passe. Ses touches et ses déplacements : `INSPECTOR_KEYS`
    // et `CARD_MOVES`, au niveau du module (partagés avec `bindCardKeys`).
    if (cfg.keyboardNav !== false) {
      if (global.WamaKeys) global.WamaKeys.register({ owner: 'inspector_panel', scope: 'page', handle: function (e) {
        const act = global.WamaKeys.action(e, 'inspector_panel', INSPECTOR_KEYS);
        if (CARD_MOVES[act] && (itemId !== null || batchId !== null)) {
          moveSelection(CARD_MOVES[act][0], CARD_MOVES[act][1], CARD_MOVES[act][2]);
          return true;
        }
        if (e.key === 'Escape' && (itemId !== null || batchId !== null)) {
          deselect();
          return true;
        }
        if (act === 'toggle_card' && itemId !== null) {
          const card = qc.querySelector(CARD_SEL + '[data-id="' + itemId + '"]');
          if (card) {
            card.dispatchEvent(new CustomEvent('wama:card-activate', { bubbles: true, detail: { id: itemId } }));
            return true;
          }
        }
        return false;
      } });
    }

    // État INITIAL du volet : rien n'est sélectionné au chargement. Sans cet appel, les
    // sections `showOnInspect` restaient visibles jusqu'à la première sélection/désélection
    // — exactement le symptôme corrigé (une section d'actions vide affichée d'entrée).
    try { toggleSections(false); } catch (e) {}
    try { showQueueInfo(); } catch (e) {}
    document.addEventListener('media:processed', function () {
      if (itemId == null && batchId == null) { try { showQueueInfo(); } catch (e) {} }
    });
    // Première arrivée des compteurs (wama-global-progress) : au chargement, l'appel
    // ci-dessus court AVANT le premier poll — WamaQueueStats est indéfini et le résumé
    // « File · N éléments » restait invisible jusqu'à la première désélection (constat
    // Fabien 02/09, converter_01 — mais la course existe sur toutes les pages à file).
    document.addEventListener('wama:queue-stats', function () {
      if (itemId == null && batchId == null) { try { showQueueInfo(); } catch (e) {} }
    });

    api = {
      selectItem: selectItem,
      selectBatch: selectBatch,
      deselect: deselect,
      save: save,
      saveLaid: saveLaid,
      state: function () { return { itemId: itemId, batchId: batchId }; },
      holds: function (field) { return !!(field && panel.contains && panel.contains(field)); },
      // Remise sous les yeux, son lot ouvert s'il est replié — comme les flèches (`moveSelection`).
      show: function (kind, id) {
        if (kind === 'batch') selectBatch(id); else selectItem(id);
        const at = qc.querySelector('.' + HL);
        if (at) _reveal(at.matches(BATCH_SEL) ? (at.querySelector('.is-batch') || at) : at);
      },
    };
    _coexistantes.push(api);
    return api;
  }

  // ── Câblage CONTEXTUEL générique depuis un schéma WamaParams ──────────────────
  // Évite à chaque app de réécrire panel.read/apply + cardSettings : on les DÉRIVE du schéma.
  //   - panel.read/apply  → WamaParams.read/apply sur le conteneur du volet (data-param ↔ name)
  //   - cardSettings(card) → { paramName: card.dataset[...] } pour chaque param du schéma
  // L'app ne fournit plus que : queueContainer, panelContainer, schema, libellés, saveItem/saveBatch,
  // et, pour ses préférences, `saveGlobalUrl` — le volet enregistre au geste (`autoSave`, par
  // défaut ; `autoSave: false` pour s'en dispenser).
  function initFromSchema(cfg) {
    cfg = cfg || {};
    const schema = cfg.schema || [];
    const ph = cfg.panelContainer;                       // conteneur du volet (rendu WamaParams panel)
    const WP = global.WamaParams;
    const names = schema.map(function (p) { return p.name; });

    // dom_id du contexte panel pour un param (objet {panel:…} ou string), repli sur le nom.
    function panelKey(p) {
      const d = p.dom_id;
      return (d && typeof d === 'object') ? (d.panel || p.name) : (d || p.name);
    }
    // name= du groupe radio (radio_name legacy, même sémantique par contexte que dom_id),
    // repli sur panelKey — sans ça les radios à nom legacy (ex. transcriber globalSummaryType)
    // échappent au read/apply dérivés.
    function radioKey(p) {
      const r = p.radio_name;
      const k = (r && typeof r === 'object') ? (r.panel || '') : (r || '');
      return k || panelKey(p);
    }
    // Élément d'un champ par dom_id : #id, sinon [name=]/[data-param=] dans le volet.
    function fieldEl(key) {
      return document.getElementById(key) ||
        (ph && ph.querySelector('[name="' + key + '"],[data-param="' + key + '"]'));
    }
    // Panel read/apply ROBUSTE (id OU name OU radios OU checkbox) — marche que les champs soient
    // rendus par WamaParams (id=dom_id) ou des champs maison (compose). Surchargable via cfg.panel.
    // Une valeur qui n'a pas pris attend sa liste (`apply`) — sauf si une autre card a parlé
    // entre-temps, ou l'utilisateur SUR CE CHAMP.
    let applied = 0;
    const answered = new Map();              // champ → la pose à laquelle un geste a répondu
    if (ph && ph.addEventListener) ph.addEventListener('change', function (e) {
      if (WP && WP.isGesture ? WP.isGesture(e) : e.isTrusted) answered.set(e.target, applied);
    });
    /** Pose `val` sur un menu ; faux, sans rien changer, si sa liste ne la propose pas. */
    function choose(el, val) {
      const text = String(WP && WP.choiceText ? WP.choiceText(el, val) : val);
      if (WP && WP.holdValue) WP.holdValue(el, text);      // sa liste n'est pas là : la valeur y tient
      if (!Array.prototype.some.call(el.options, function (o) { return o.value === text; })) return false;
      el.value = text;
      return true;
    }
    const panel = cfg.panel || {
      // `whole` : la photo où revenir, un menu sans sa liste compris — omis, il garderait la valeur de la card.
      read: function (whole) {
        const out = {};
        schema.forEach(function (p) {
          if (p.contexts && p.contexts.indexOf('panel') === -1) return;
          const key = panelKey(p);
          const radios = (ph || document).querySelectorAll('input[type="radio"][name="' + radioKey(p) + '"]');
          if (radios.length) {
            radios.forEach(function (r) { if (r.checked && !r.dataset.unset) out[p.name] = r.value; });
            return;
          }
          const el = fieldEl(key);
          if (!whole && WP && WP.unstated && WP.unstated(el)) return;
          if (el && !el.dataset.unset) out[p.name] = (el.type === 'checkbox') ? el.checked : el.value;
        });
        // « Remplacer aussi » choisi sous une ligne (`WamaParams.bindBatchOwn`) : la règle de `read`.
        const replaced = [];
        if (ph) ph.querySelectorAll('[data-replace-own="1"]').forEach(function (row) {
          if (row.getAttribute('data-param-row')) replaced.push(row.getAttribute('data-param-row'));
        });
        if (replaced.length) out.replace_own = replaced.join(',');
        return out;
      },
      // Inspecter un LOT : ce que ses filles ne partagent pas est tenu (`WamaParams.holdField`).
      holdDivergences: function (group) {
        if (!WP || !WP.holdBatchDivergences) return;
        WP.holdBatchDivergences(group, schema.filter(function (p) {
          return !p.contexts || p.contexts.indexOf('panel') !== -1;
        }), function (p) {
          return (ph || document).querySelector('input[type="radio"][name="' + radioKey(p) + '"]')
            || fieldEl(panelKey(p));
        });
        if (WP.greyBatchUnserved && ph) WP.greyBatchUnserved(ph, group);
      },
      releaseHolds: function () {
        if (WP && WP.releaseFields && ph) WP.releaseFields(ph, 'batch');
        if (WP && WP.releaseBatchOwn && ph) WP.releaseBatchOwn(ph);
        const block = ph && ph.querySelector('.wama-batch-align');
        if (block) block.remove();
      },
      // Les réglages SANS OBJET pour la card choisie (2026-11-17) : retirés du volet comme de sa ⚙
      // (`WamaParams.setInapplicable`) ; sans card (dépôt, lot, plusieurs), rien n'est retiré.
      idle: function (card) {
        if (WP && WP.setInapplicable && ph) WP.setInapplicable(ph, card || null);
      },
      // Le lot d'une card inspectée : ses valeurs propres sous les lignes (mère) et son alignement
      // (`WamaParams.bindBatchOwn` / `batchAlignment`, les mêmes que la ⚙ du lot).
      align: function (group, card) {
        if (!WP || !ph || !group) return;
        if (!card && WP.bindBatchOwn) {
          WP.bindBatchOwn(ph, group, schema.filter(function (p) {
            return !p.contexts || p.contexts.indexOf('panel') !== -1;
          }));
        }
        if (WP.batchAlignment) WP.batchAlignment(ph, group, card);
      },
      apply: function (vals) {
        vals = vals || {};
        const mine = ++applied;
        schema.forEach(function (p) {
          if (!(p.name in vals)) return;
          const key = panelKey(p);
          const radios = (ph || document).querySelectorAll('input[type="radio"][name="' + radioKey(p) + '"]');
          if (radios.length) {
            radios.forEach(function (r) {
              r.checked = (String(r.value) === String(vals[p.name]));
              if (r.checked) r.dispatchEvent(new Event('change', { bubbles: true }));
            });
            return;
          }
          const el = fieldEl(key);
          if (!el) return;
          let took = true;
          const val = (WP && WP.fieldText) ? WP.fieldText(vals[p.name]) : vals[p.name];
          if (el.type === 'checkbox') {
            // val vient d'un data-* (string) → "false"/"0" doivent décocher (!!"false" valait true).
            el.checked = (val === true || val === 'true' || val === 1 || val === '1');
          } else if (el.tagName === 'SELECT' && (val === '' || val == null)) {
            // Bug #1532 : un data-* vide ne doit pas écraser le <select> (el.value = '' sans option
            // correspondante laisse selectedIndex = -1 → le tirage du modèle TTS était perdu).
            // On garde la sélection courante ; sans sélection, on retombe sur la 1re option.
            // SAUF si le select déclare une option vide (converter : rotation « Aucune », format
            // « Automatique »…) : '' est alors la valeur de la card, et garder la sélection
            // afficherait — puis enregistrerait — celle de la card inspectée avant.
            if (WP && WP.holdValue) WP.holdValue(el, '');    // sans liste : jamais la valeur de la card d'avant
            const emptyIdx = Array.prototype.findIndex.call(el.options, function (o) { return o.value === ''; });
            if (emptyIdx >= 0) el.selectedIndex = emptyIdx;
            else if (el.selectedIndex < 0 && el.options.length) el.selectedIndex = 0;
          } else if (el.tagName === 'SELECT') {
            took = choose(el, val);
            if (!took && el.options.length) el.selectedIndex = 0;
          } else {
            el.value = val;
          }
          // 'input' (sliders/affichages de valeur qui écoutent input) ET 'change' (WamaModelCaps, etc.).
          el.dispatchEvent(new Event('input', { bubbles: true }));
          el.dispatchEvent(new Event('change', { bubbles: true }));
          // Select à options ASYNC (ex. voix filtrées par WamaModelCaps après le change du modèle) :
          // si la valeur n'a pas pris (option pas encore présente), re-essai au tick suivant — ou quand
          // la liste arrive (un mode qui change la redemande).
          if (!took) {
            const retry = function () {
              if (mine !== applied || answered.get(el) === mine) return;
              if (choose(el, val)) el.dispatchEvent(new Event('change', { bubbles: true }));
            };
            setTimeout(function () { if (!panel.after || !panel.after(retry)) retry(); }, 200);
          }
        });
      },
    };
    // Aussi pour l'app qui écrit son `panel` : ses listes arrivent par la même brique.
    if (!panel.after && WP && WP.afterOptions && ph) {
      panel.after = function (gesture) { return WP.afterOptions(ph, gesture); };
    }
    if (!panel.hold && ph) {
      panel.hold = function (on) { ph.inert = on; ph.classList.toggle('opacity-50', on); };
    }
    if (!panel.contains && ph) panel.contains = function (field) { return ph.contains(field); };

    const cardSettings = cfg.cardSettings || function (card) { return gearValues(card, names); };

    // Sources d'options du VOLET (route F4b, 2026-09-02) : un select de volet rendu SERVEUR
    // reçoit lui aussi ses options du catalogue (+ « auto » et sa prévision si le schéma
    // déclare options_auto). Seule la source `catalog` est liée ici — un champ que l'app
    // GÉNÈRE (le select de voix du synthesizer depuis le 2026-09-23) est déjà lié par son
    // propre `WamaParams.render` ; le lier une seconde fois le reconstruirait par-dessus.
    // Sans cet appel, seules les modales (rendues par WamaParams.render) passaient par les
    // sources d'options — mesuré sur /synthesizer/ : le select du volet gardait sa liste
    // serveur pendant que la modale servait « auto ».
    if (WP && WP.bindOptionSources) {
      WP.bindOptionSources(ph || document, schema, 'panel',
        function (p) { return p.options_source === 'catalog'; });
    }

    // UN ENVOI À LA FOIS, dans l'ordre des gestes : tant que le précédent n'est pas confirmé, le suivant porte TOUT le
    // volet, et deux envois arrivés dans le désordre remettraient la valeur d'avant. Les réglages du compte ont LEUR file (2026-12-27) : ils ne font pas
    // attendre une card. Un envoi survit à la page (`outlives`), et la quitter fait partir ce qui attend encore, le
    // réglage à peine touché compris : sans cela, le dernier ne partirait jamais derrière un serveur lent.
    // Un volet de plus de 20 Ko part sans survivre à la page (`WamaApp.outlives`).
    function outlives(values) {
      return !!(global.WamaApp && global.WamaApp.outlives) && global.WamaApp.outlives(JSON.stringify(values || {}));
    }
    // La file commune (`WamaApp.sendLine`) ; sans elle (une page qui ne charge pas la base), chacun part aussitôt.
    const newLine = (global.WamaApp && global.WamaApp.sendLine)
      || function () { return Object.assign(function (send) { return send(''); }, { leave: function () {} }); };
    const cardLine = newLine(), accountLine = newLine();
    // `beforeunload` peut être ANNULÉ (un ⬇ le déclenche aussi) : il avance le réglage à peine touché, sans rompre
    // l'ordre. Le départ réel, `pagehide`, n'a plus le temps d'attendre une réponse : ce qui attend part (`leave`).
    // Il peut croiser l'envoi déjà EN ROUTE : le serveur lit leur rang et écarte l'ancien (`settings_order.py`).
    function leave(event) {
      flush();
      if (event.type === 'pagehide') [cardLine, accountLine].forEach(function (line) { line.leave(); });
    }
    if (global.addEventListener) ['beforeunload', 'pagehide'].forEach(function (when) { global.addEventListener(when, leave); });

    // Préférences de l'UTILISATEUR (rien d'inspecté) — COMMUN (2026-09-27). `saveGlobalUrl` =
    // la route de la brique serveur `user_settings.make_panel_settings_views` ; le volet est lu
    // par le lecteur DÉRIVÉ du schéma (jamais tout le conteneur : il porte aussi des widgets hors
    // schéma, dont les valeurs brutes se glissaient dans l'enregistrement). Le transcriber et
    // l'anonymizer écrivaient chacun ce `fetch`.
    function saveUserValues(values) {
      const body = JSON.stringify(values || {});
      return accountLine(function (order) {
        return fetch(cfg.saveGlobalUrl, {
          method: 'POST', body: body, keepalive: outlives(values),
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': _cookie('csrftoken'), 'X-Wama-Order': order },
        }).then(function (r) { return r.json().then(function (d) { return { ok: r.ok, data: d }; }); });
      }, cfg.saveGlobalUrl).then(function (res) {
        const d = res.data;
        // Un réglage REFUSÉ (illisible, hors choix) se dit, comme à la ⚙ : rien n'est enregistré.
        if (!res.ok && d && d.error && global.WamaApp && WamaApp.toast) WamaApp.toast(d.error, 'error');
        return d;
      }, function () {                         // coupure, ou réponse illisible : dite, comme pour une card
        if (global.WamaApp && WamaApp.toast) WamaApp.toast('Erreur réseau', 'error');
        return {};
      });
    }
    const saveGlobal = cfg.saveGlobal ||
      (cfg.saveGlobalUrl ? function () { return saveUserValues(panel.read()); } : null);

    // Réglages d'un ÉLÉMENT et d'un LOT depuis le volet — COMMUN (2026-11-17, Fabien : « on avait
    // fait un chantier pour […] aligner les cards filles par ligne de réglage mais je ne le vois
    // pas dans le composer »). Mesuré : dix apps écrivaient cet envoi ; ceux du composer et de
    // l'avatarizer postaient TOUT le schéma — « Remplacer aussi » choisi au volet de la mère était
    // ignoré, une ligne où les filles divergent partait avec la valeur affichée. Le volet se lit
    // ici par SA lecture (`panel.read` : lignes tenues hors de l'envoi, `replace_own`) et part vers
    // la route que la file DÉCLARE — `data-settings-url` de l'entrée (`_queue_entry.html`),
    // `data-batch-update-url` de la card mère (`_batch_card.html`). Une app ne passe `saveItem` /
    // `saveBatch` que pour un envoi qui n'est pas celui-là.
    const qc = cfg.queueContainer || document;
    // Le volet devient un FormData (une valeur par case d'une liste, booléens en `true`/`false`) ;
    // l'écriture et le refus dit sont LE geste commun (`WamaApp.postSettings`).
    function postSettings(url, values) {
      const app = global.WamaApp;
      if (!(app && app.postSettings)) return Promise.resolve(false);
      const body = new FormData();
      Object.keys(values || {}).forEach(function (k) {
        [].concat(values[k]).forEach(function (v) {
          body.append(k, v === true ? 'true' : v === false ? 'false' : (v == null ? '' : v));
        });
      });
      return cardLine(function (order) { return app.postSettings(url, body, null, outlives(values), order); }, url);
    }
    function cardOf(id) {
      return qc.querySelector((cfg.cardSelector || '.wama-card[data-id]') + '[data-id="' + id + '"]');
    }
    // Une card est REDEMANDÉE au serveur (`WamaApp.fetchCard`, sa vue `card_html`) : sa ⚙, ses pastilles et
    // sa bande disent les réglages enregistrés ; elle reste choisie. Celle de la file à CET instant : un
    // autre enregistrement a pu la remplacer ; et la dernière demande seule compte. Rend `false` quand le
    // serveur ne l'a pas rendue : elle montre alors ses réglages d'avant (`sayUnread`).
    const renewals = {};
    function renew(url, id) {
      const app = global.WamaApp;
      if (!(url && app && app.fetchCard)) return Promise.resolve();
      const mine = renewals[id] = (renewals[id] || 0) + 1;
      return app.fetchCard(url, id).then(function (fresh) {
        const card = cardOf(id);
        if (!card || mine !== renewals[id]) return;
        if (!fresh) return false;
        const mark = cfg.highlightClass || 'inspector-selected';
        if (card.classList.contains(mark)) fresh.classList.add(mark);
        card.replaceWith(fresh);
      });
    }
    function sayUnread(read) {
      if ([].concat(read).indexOf(false) < 0 || !global.WamaApp.toast) return;
      global.WamaApp.toast('Réglages enregistrés, mais la file montre encore les précédents : rechargez la page.', 'warning');
    }
    // Ce que le volet montrait de la card `id`, et ce qu'elle tenait, quand il l'a posée ou depuis son dernier
    // enregistrement réussi : seul ce que la personne a changé part (`WamaParams.touched`). Un envoi en route, ou
    // échoué : le suivant porte tout.
    let filled = { id: null, values: null, held: null };
    const saveItem = cfg.saveItem || function (id) {
      const card = cardOf(id);
      const entry = card && card.closest('[data-settings-url]');
      if (!entry) return Promise.resolve(false);
      const holder = card.closest('[data-card-url]'), values = panel.read();
      const its = String(filled.id) === String(id) ? filled : {};
      const sent = WP && WP.touched ? WP.touched(values, its.values, its.held) : values;
      if (!Object.keys(sent).length) return Promise.resolve(true);
      const mine = filled = { id: id, values: null, held: null };
      return postSettings(entry.dataset.settingsUrl.replace('/0/', '/' + id + '/'), sent)
        .then(function (ok) {
          if (ok && filled === mine) filled = { id: id, values: values, held: values };
          return ok && holder ? renew(holder.dataset.cardUrl, id).then(sayUnread).then(function () { return ok; }) : ok;
        });
    };
    const saveBatch = cfg.saveBatch || function (bid) {
      const group = qc.querySelector((cfg.batchSelector || '.batch-group') + '[data-batch-id="' + bid + '"]');
      const header = group && group.querySelector('[data-batch-update-url]');
      if (!header) return Promise.resolve(false);
      // Ses filles sont REDEMANDÉES au serveur (`WamaApp.fetchCard`), sans recharger la page : un
      // volet qui enregistre au geste (`autoSave`, le transcriber) la rechargerait à chaque réglage.
      // La mère retient désormais une référence (`batch_settings.remember`) : « réaligner » la lit.
      return postSettings(header.getAttribute('data-batch-update-url'), panel.read())
        .then(function (ok) {
          if (!ok) return ok;
          if (header.hasAttribute('data-batch-realign-url')) header.setAttribute('data-batch-reference', '1');
          const url = group.getAttribute('data-card-url');
          if (!url) return ok;
          const sel = (cfg.cardSelector || '.wama-card[data-id]');
          // Ses filles, sans les cards des lots rangés sous elles (`queue-actions.js::ownCards`).
          return Promise.all(global.WamaQueueActions.ownCards(group, sel).map(function (card) {
            return renew(url, card.dataset.id);
          })).then(sayUnread).then(function () { return ok; });
        });
    };

    let timer = null;                        // un réglage changé, pas encore enregistré (`autoSave`)
    let landing = [];                        // les enregistrements en route : {of: {item} | {batch}, done}
    function land(of, sent) {
      if (!sent || !sent.then) return sent;
      const one = { of: of };
      const over = function (ok) { landing = landing.filter(function (s) { return s !== one; }); return ok; };
      one.done = sent.then(over, function () { return over(false); });
      landing.push(one);
      return sent;
    }
    function saveNow() {
      clearTimeout(timer);
      timer = null;
      api.save();
    }
    function saveSoon() { clearTimeout(timer); timer = setTimeout(saveNow, 250); }
    function flush() { if (timer !== null) saveNow(); }
    const api = init(Object.assign({}, cfg, { panel: panel, cardSettings: cardSettings, saveGlobal: saveGlobal,
                                              saveItem: function (id) { return land({ item: id }, saveItem(id)); },
                                              saveBatch: function (bid) { return land({ batch: bid }, saveBatch(bid)); },
                                              filled: function (id, held) { filled = { id: id, values: panel.read(), held: held }; },
                                              landing: function () { return landing; },
                                              flush: flush }));

    // `autoSave` : un réglage changé au volet s'enregistre là où il doit (élément, lot ou
    // préférences — `save()` route). Seuls les gestes RÉELS comptent (`isTrusted`) : l'inspecteur
    // émet lui-même des `change` quand il affiche une card ou revient aux défauts, et les prendre
    // pour des choix réécrivait l'élément à chaque clic — et figeait les défauts en préférences.
    // ⚠ PAR DÉFAUT depuis le 2026-12-12 (Fabien : « quand je règle la qualité […] dans le volet
    // droit d'une card sélectionnée ou du lot, quand je recharge la page, le réglage est perdu ») :
    // l'envoi était commun depuis le 18/11 (`saveItem`/`saveBatch` ci-dessus) mais son déclencheur
    // restait une option que seuls le transcriber et l'anonymizer passaient — mesuré au navigateur
    // sur le reader, le curseur bougeait et rien ne partait. Huit apps (et leurs jumelles)
    // montraient un volet modifiable qui n'enregistrait rien. `autoSave: false` s'en dispense.
    if (cfg.autoSave !== false && ph) {
      const onEdit = function (e) { if (e.isTrusted) saveSoon(); };
      ph.addEventListener('input', onEdit);
      ph.addEventListener('change', onEdit);
      // Un widget qui traduit un geste en valeur (switch de mode `WamaModes`) le dit par
      // `wama:user-edit` : son `change` est émis par code, donc non « trusted ».
      ph.addEventListener('wama:user-edit', function () { if (!api.saveLaid()) saveSoon(); });
    }
    // Le lecteur et l'applicateur DÉRIVÉS du schéma, exposés (2026-09-26) : l'app en a besoin
    // hors inspection — au dépôt, pour ses défauts utilisateur, pour « ↺ Par défaut ». Sans
    // eux le transcriber relisait son volet champ par champ, par id, et un réglage ajouté au
    // schéma s'affichait sans jamais être lu.
    api.read = function () { return panel.read(); };
    api.apply = panel.apply;
    // L'envoi d'un élément / d'un lot (le commun, ou celui que l'app a passé) : ce que `save()`
    // route, appelable par l'app pour un geste à elle (« enregistrer et relancer »).
    api.saveItem = saveItem;
    api.saveBatch = saveBatch;
    // Pour un widget HORS schéma d'un volet (aucun appelant au 2026-12-27) : même route. `values` = TOUT ce que le
    // volet enregistre : au départ de la page, seul le dernier envoi qui attend part (`leave`).
    if (cfg.saveGlobalUrl) api.saveUserValues = saveUserValues;
    return api;
  }

  // L'aperçu de résultat DANS les cards (`[data-card-preview]`, mécanisme commun n°30) est
  // hydraté par la brique d'aperçu (`WamaMediaPreview.hydrateCardPreviews`, 2026-10-13).
  document.addEventListener('DOMContentLoaded', function () {
    // Inspecteur de REGISTRE : une page declare `data-wama-inspecte`, rien de plus.
    try { autoInitRegistres(); } catch (e) { console.warn('[WamaInspector] registres', e); }
  });

  // ── Lecture des réglages d'une card depuis ses data-* — LE lecteur unique ──────────────
  // Extrait de la closure d'initFromSchema le 2026-09-02, parce qu'un second consommateur est
  // né (la modale de LOT pré-remplie) : deux lecteurs auraient re-divergé, c'est le motif
  // « deux lecteurs, deux sources » que la session du 30/08 a déjà payé (modale vs volet).
  // Les data-* peuvent être sur la RACINE de card OU sur le bouton ⚙ (cas le plus courant).
  // UNE seule graphie depuis le 2026-08-23 : `.settings-btn` (contrat queue-actions, porté par
  // les 10 apps) ; `[data-action="settings"]` GARDÉ — enhancer et reader le portent en plus,
  // et il dit l'INTENTION indépendamment du nommage.
  // ⚠ Le ⚙ de la CARD, jamais celui d'une ligne de process (`_card_processes.html`, même classe,
  // marqué `data-process`) : il ouvre une modale à PORTÉE et ne porte aucun réglage. Mesuré le
  // 2026-10-21 (transcriber #2522) : quand le ⚙ de la card manquait, c'est lui qui était lu — le
  // volet recevait {} et gardait ses valeurs d'avant au lieu de celles de la card.
  function gearValues(card, names) {
    const out = {};
    const btn = Array.prototype.find.call(
      card.querySelectorAll('.settings-btn, [data-action="settings"]'),
      function (b) { return !(b.dataset && b.dataset.process); }) || null;
    const datasets = btn ? [card.dataset, btn.dataset] : [card.dataset];
    (names || []).forEach(function (n) {
      const camel = n.replace(/_([a-z])/g, function (_, c) { return c.toUpperCase(); });
      let v;
      datasets.forEach(function (ds) {
        if (v !== undefined) return;
        if (ds[n] !== undefined) v = ds[n];
        else if (ds[camel] !== undefined) v = ds[camel];
      });
      if (v !== undefined) out[n] = v;
    });
    return out;
  }

  // Valeurs PARTAGÉES par toutes les filles d'un lot — la sémantique de la carte MÈRE
  // (« valeur si partagée par toutes »), appliquée à la modale de LOT (2026-09-02, constat
  // Fabien : la modale s'ouvrait toujours sur « — inchangé — », comme si rien n'était
  // enregistré — or un lot n'a PAS d'état propre, ses réglages vivent sur les filles ; le
  // pré-remplissage juste est donc l'intersection, et « inchangé » ne reste que là où les
  // filles DIVERGENT réellement).
  function sharedGearValues(groupEl, names) {
    // ⚠ Sélecteur STRICT (racines de card, mère exclue) : un `[data-id]` nu attrapait aussi
    // les BOUTONS d'action des filles — leur gearValues rend {}, et {} en intersection
    // annule TOUT (mesuré le 02/09 : modale de lot toujours vide malgré des filles unanimes).
    // … et les filles du LOT seulement : pas les cards d'un lot rangé sous l'une d'elles
    // (`queue-actions.js::ownCards`), qui ont leurs propres réglages communs.
    const cards = groupEl
      ? global.WamaQueueActions.ownCards(
          groupEl, '.wama-card[data-id]:not(.is-batch), .job-card[data-id]:not(.is-batch)')
      : [];
    let commun = null;
    cards.forEach(function (card) {
      const v = gearValues(card, names);
      if (commun === null) { commun = v; return; }
      Object.keys(commun).forEach(function (k) {
        if (String(commun[k]) !== String(v[k])) delete commun[k];
      });
    });
    return commun || {};
  }

  // ══ INSPECTEUR DE REGISTRE — auto-monté, détail DÉRIVÉ de l'élément ═══════════════════
  //
  // Demande de Fabien (2026-09-08) : « certaines pages de registres ou listes comme les
  // licences n'utilisent pas l'inspecteur contextuel pour permettre d'avoir accès au détail
  // des informations de chaque élément ».
  //
  // ÉTAT MESURÉ le 2026-09-09 : sur les 8 pages transversales, TROIS montent l'inspecteur
  // (`apps`, `external_sources`, `journal`) et CINQ ne le montent pas (`licences`, `registres`,
  // `rag`, `skills`, `backends`). ⚠ Mon relevé de la veille disait « backends l'a » : il
  // comptait des MENTIONS du fichier (lien CSS, commentaire), pas des MONTAGES. Une mesure par
  // motif oriente, elle ne conclut pas.
  //
  // POURQUOI DÉRIVER PLUTÔT QUE DÉCLARER. Les trois pages qui l'ont écrivent chacune ~40 lignes
  // de JS : un `DETAIL_SCHEMA`, une table `byId` sérialisée depuis la vue, et un
  // `renderItemActions`. Le reproduire cinq fois serait cinq fois la même duplication — et
  // c'est justement pour ça que ces cinq pages ne l'ont jamais eu : le coût d'entrée était de
  // quarante lignes. Ici la page déclare UN attribut, et le détail se dérive de ce que
  // l'élément PORTE DÉJÀ.
  //
  // ⚠ CE N'EST PAS `fillDetail`. Celle-ci dérive une URL `/common/detail/<app>/<pk>/` du
  // `data-preview-url` de la card : elle est faite pour les ITEMS D'APP, dont le détail suit le
  // schéma canonique (`INSPECTOR_DETAIL_FIELDS`). Une ligne de registre n'a pas d'endpoint de
  // détail — et lui en inventer un voudrait dire un adapter par registre, c'est-à-dire le coût
  // qu'on cherche à supprimer.
  //
  // DEUX FORMES D'ÉLÉMENT, les deux du parc :
  //   • une LIGNE DE TABLEAU  → les `<th>` de l'en-tête donnent les libellés, les `<td>` les
  //     valeurs. Le tableau porte déjà sa sémantique : la reprendre, c'est ne rien inventer ;
  //   • une TUILE de catalogue → son titre, sa description, et ses facettes `data-f-<clé>`
  //     (celles-là même que la barre de filtrage consomme).

  /** Libellé d'une clé de facette : celui de la barre qui la filtre, sinon la clé rendue lisible (`unit_type` → « Unit type »). */
  function _libelleDeCle(cle) {
    var label = document.querySelector('label[for="f-' + cle + '"]');
    var told = label ? (label.textContent || '').replace(/[\s\u00a0]*:?[\s\u00a0]*$/, '').trim() : '';
    if (told) return told;
    var s = String(cle || '').replace(/[-_]+/g, ' ').trim();
    return s ? s.charAt(0).toUpperCase() + s.slice(1) : cle;
  }

  /**
   * Données + schéma dérivés d'un élément de registre, pour `WamaDetails.renderSections`.
   *
   * On réutilise `WamaDetails` plutôt que d'écrire un second rendu : c'est lui qui sait masquer
   * une ligne vide et une section entièrement vide, et deux rendus auraient divergé.
   */
  function detailDeriveDe(el) {
    var donnees = {};
    var lignes = [];

    if (el.tagName === 'TR') {
      var table = el.closest('table');
      var entetes = table
        ? Array.prototype.map.call(table.querySelectorAll('thead th'),
                                   function (h) { return (h.textContent || '').trim(); })
        : [];
      Array.prototype.forEach.call(el.cells, function (cell, i) {
        var libelle = entetes[i] || _libelleDeCle('colonne ' + (i + 1));
        var valeur = (cell.textContent || '').replace(/\s+/g, ' ').trim();
        if (!valeur || valeur === '—') return;      // une cellule vide n'est pas une donnée
        var cle = 'c' + i;
        donnees[cle] = valeur;
        lignes.push({ k: libelle, field: cle });
      });
      return { donnees: donnees, schema: [{ section: 'Détail', rows: lignes, hideIfEmpty: true }] };
    }

    // TUILE : titre + description + facettes déclarées.
    var titre = el.querySelector('h3, h4, h5, .wama-cat-title');
    if (titre) { donnees.titre = (titre.textContent || '').replace(/\s+/g, ' ').trim(); }
    var desc = el.querySelector('.wama-cat-desc, .wama-cat-description');
    if (desc) { donnees.description = (desc.textContent || '').replace(/\s+/g, ' ').trim(); }

    Array.prototype.forEach.call(el.attributes || [], function (attribute) {
      // `data-f-<facette>` — le MÊME vocabulaire que la barre de filtrage, dont le libellé se lit par ce nom exact
      // (`dataset` y mettait une majuscule : « Origin » au lieu d'« Origine » jusqu'au 2026-12-30). `data-f-text` est
      // l'index de recherche, pas une donnée à montrer : on l'écarte.
      if (attribute.name.indexOf('data-f-') !== 0 || attribute.name === 'data-f-text') return;
      var cle = attribute.name.slice(7);
      var valeur = String(attribute.value || '').trim();
      if (!valeur) return;
      donnees['f_' + cle] = valeur;
      lignes.push({ k: _libelleDeCle(cle), field: 'f_' + cle });
    });

    var meta = el.querySelector('.wama-cat-meta, .li-meta');
    if (meta) {
      donnees.meta = (meta.textContent || '').replace(/\s+/g, ' ').trim();
    }

    // REPLI — un élément dont aucune structure connue ne ressort (la liste « Mon RAG » :
    // des `<span>` de classe, sans titre ni facette). On rend alors son TEXTE sous un libellé
    // neutre, et surtout on ne fabrique PAS de libellés à partir de noms de classes CSS :
    // « Rag niveau », « Ref », « Meta » feraient fuiter l'implémentation dans l'interface.
    // *Mieux vaut un résumé vrai qu'une fiche aux libellés inventés.*
    if (!lignes.length && !donnees.titre) {
      var brut = (el.textContent || '').replace(/\s+/g, ' ').trim();
      if (brut) {
        donnees.resume = brut.slice(0, 600);
        lignes.push({ k: '', field: 'resume' });
      }
    }

    return {
      donnees: donnees,
      schema: [
        { description: 'description' },
        { section: 'Caractéristiques', rows: lignes, hideIfEmpty: true },
        { section: 'Détail', rows: [{ k: '', field: 'meta' }], hideIfEmpty: true },
      ],
    };
  }

  /**
   * La section du volet qui porte la fiche d'un élément de registre, À MASQUER tant que rien n'est
   * sélectionné — `[]` quand la page n'a rien dans le bloc de sa file (`#right-panel-top`).
   */
  function recordSectionBesideFileBlock() {
    var top = document.getElementById('right-panel-top');
    var host = document.getElementById('inspectorRegistreDetail');
    var section = host && host.closest ? host.closest('.right-panel-section') : null;
    return (top && top.children.length && section && section.id) ? [section.id] : [];
  }

  /**
   * Auto-montage : une page de registre déclare `data-wama-inspecte="<sélecteur d'élément>"`
   * sur son conteneur, et n'écrit AUCUN JS.
   *
   * `data-wama-inspecte-actif` (option) : la classe de surbrillance, si la page en a une à elle
   * (`wama-cat-active` pour les grilles de catalogue).
   */
  function autoInitRegistres() {
    var conteneurs = Array.prototype.slice.call(
      document.querySelectorAll('[data-wama-inspecte]'));
    conteneurs.forEach(function (conteneur) {
      if (conteneur.dataset.wamaInspecteMonte === '1') return;
      conteneur.dataset.wamaInspecteMonte = '1';
      var selecteur = conteneur.dataset.wamaInspecte;
      if (!selecteur) return;

      init({
        queueContainer: conteneur,
        cardSelector: selecteur,
        highlightClass: conteneur.dataset.wamaInspecteActif || undefined,
        // Le pendant du bloc de la file (`hideOnInspect`, plus haut) : quand la page en a un, la
        // fiche d'un élément ne s'affiche que pendant une sélection. Une page sans bloc de file
        // garde son invite (« Sélectionnez un élément… ») : un volet vide ne dirait rien.
        showOnInspect: recordSectionBesideFileBlock(),
        // ⚠ On DÉCLARE notre hôte comme hôte d'ACTIONS, et c'est le point d'extension prévu
        // (`ids` est fusionné par `Object.assign`, donc surcharger la seule clé suffit).
        // Sans ça `fillActions` sort tôt sur `if (!host) return` : ces pages déclarent un
        // volet SANS section Actions — le rappel n'était jamais appelé, la surbrillance
        // s'appliquait, et le panneau restait sur son texte d'invite. Mesuré au navigateur le
        // 2026-09-09 : un geste à moitié branché ne lève rien, il ne fait rien.
        ids: { actions: 'inspectorRegistreDetail' },
        uniqueIds: true,
        itemLabel: function (id) { return id; },
        renderItemActions: function (hote, el) {
          if (!hote) return;
          var d = detailDeriveDe(el);
          // Les ACTIONS de la tuile en tête du volet (2026-12-08, `CARD_DESIGN §4bis`) : le même
          // clone + proxy que pour une card de file (`cloneActions`), lu sur la même rangée
          // (`.btn-group-actions`). Une tuile sans rangée n'en montre pas.
          hote.innerHTML = '<div data-role="tile-actions"></div><div data-role="tile-detail">'
            + ((global.WamaDetails && WamaDetails.renderSections)
              ? WamaDetails.renderSections(d.donnees, d.schema) : '')
            + '</div>';
          var row = el.querySelector('.btn-group-actions');
          if (row && row.querySelector('button, a')) {
            cloneActions(hote.firstChild, row,
              '<i class="fas fa-bolt text-warning" aria-hidden="true"></i> Actions');
          }
          // La VIGNETTE de la tuile (2026-10-18, catalogue des briques UI) : la même image en
          // tête du détail, agrandie au même clic. Une tuile qui n'en porte pas n'en montre pas.
          var thumb = el.querySelector('img.wama-cat-thumb');
          var detail = hote.lastChild;
          if (thumb) { detail.insertBefore(thumb.cloneNode(false), detail.firstChild); }
        },
      });
    });
    wireThumbnails();
  }

  /**
   * Un clic sur une vignette de tuile (`img.wama-cat-thumb`, dans la grille ou dans le volet)
   * l'agrandit dans la visionneuse COMMUNE — sa surcouche image, celle « des galeries sans
   * élément » (`media-preview.js`, `openWamaFullscreen`) : aucune visionneuse de plus. Délégué
   * sur le document, posé une fois : il survit au re-rendu du volet.
   */
  var _thumbnailsWired = false;
  function wireThumbnails() {
    if (_thumbnailsWired) return;
    _thumbnailsWired = true;
    document.addEventListener('click', function (e) {
      var img = e.target.closest && e.target.closest('img.wama-cat-thumb');
      if (!img || typeof global.openWamaFullscreen !== 'function') return;
      global.openWamaFullscreen(img.currentSrc || img.src, img.alt || '');
    });
  }

  global.WamaInspector = { shown: shown, anyShown: anyShown, show: show, init: init, initFromSchema: initFromSchema, cloneActions: cloneActions,
                           autoInitRegistres: autoInitRegistres,
                           detailDeriveDe: detailDeriveDe,
                           cloneBatchActions: cloneBatchActions,
                           gearValues: gearValues, sharedGearValues: sharedGearValues,
                           queueStops: queueStops, nextStop: nextStop, gridStop: gridStop, beyondShown: beyondShown,
                           bindCardKeys: bindCardKeys,
                           // Renvois vers LA brique d'aperçu (`WamaMediaPreview`, 2026-10-13) :
                           // ces noms ont des appelants (pages, tests) — ils ne cassent pas.
                           renderInlinePreview: _alias('renderInline'),
                           duringUrl: _alias('duringUrl'), variantToggle: _alias('variantToggle'),
                           followDuring: _alias('followDuring'), isRunningCard: _alias('isRunningCard'),
                           compareView: _alias('compareView'), cardOfPreview: _alias('cardOfPreview'),
                           hydrateCardPreviews: _alias('hydrateCardPreviews') };
})(window);
