/*
 * WamaEdgeGrip — tirer le BORD d'une brique sur une page qui n'est pas encore en briques (2026-12-24,
 * `WAMA_VOLETS §3-ter`, décision de Fabien : dans WAMA, retailler ne demande pas d'ouvrir le cadenas).
 *
 * Une page jamais disposée garde son gabarit : aucune grille, donc aucune poignée. Ce module en montre UNE,
 * posée au-dessus de la page contre le bord que le pointeur approche — rien n'entre dans les éléments de
 * l'app. Tant qu'on ne tire pas, rien ne change ; au premier bord tiré la page passe en briques (`prepare`),
 * et la taille se règle au lâcher par le geste commun (`WamaBrickLayout`, `resizeBy`). Une fois en briques,
 * les poignées sont celles de la grille : la page n'a plus de bord à offrir ici (`bricks()` vide).
 *
 * À la souris et au stylet : au doigt, qui fait défiler, on ouvre le cadenas. Rien en contexte étroit.
 *
 *   WamaEdgeGrip.offer({ bricks(),            // [{id, el, sides: ['s' | 'e' | 'w']}] : les bords du moment
 *                        prepare(),           // facultatif : met la page en briques (une promesse)
 *                        resize(id, side, px) // le bord a été tiré de `px`, vers l'extérieur de la brique
 *                      });
 */
(function (global) {
  'use strict';

  var NEAR = 5;                 // à ce peu du bord, la poignée se montre
  var LEAST = 4;                // en deçà, on n'a pas tiré
  var offers = [];
  var grip = null, at = null, pulling = false, asked = 0;

  function narrow() { return !!(global.WamaPanels && global.WamaPanels.isNarrow()); }

  /** Le bord que touche (x, y), sous l'élément `target` : `{offer, id, side, box}` ou null. Ce qui recouvre la
   *  brique (une modale, un menu) n'en est ni le contenu ni le contenant : son bord ne se prend pas à travers. */
  function edgeAt(x, y, target) {
    var best = null;
    offers.forEach(function (offer) {
      offer.bricks().forEach(function (brick) {
        var el = brick.el;
        if (!el || !target || !(el.contains(target) || target.contains(el))) return;
        var box = el.getBoundingClientRect();
        if (!box.width || !box.height) return;
        brick.sides.forEach(function (side) {
          var flat = side === 's', off = Math.abs(flat ? y - box.bottom : x - (side === 'e' ? box.right : box.left));
          var along = flat ? x >= box.left && x <= box.right : y >= box.top && y <= box.bottom;
          if (along && off <= NEAR && (!best || off < best.off)) best = { offer: offer, id: brick.id, side: side, box: box, off: off };
        });
      });
    });
    return best;
  }

  function show(edge, moved) {
    var box = edge.box, style = grip.style, flat = edge.side === 's';
    grip.dataset.side = edge.side;
    style.left = (flat ? box.left : (edge.side === 'e' ? box.right : box.left) - 4 + (moved || 0)) + 'px';
    style.top = (flat ? box.bottom - 4 + (moved || 0) : box.top) + 'px';
    style.width = flat ? box.width + 'px' : '';
    style.height = flat ? '' : box.height + 'px';
    grip.title = 'Tirez pour régler la ' + (flat ? 'hauteur' : 'largeur');
    grip.classList.add('is-near');
  }
  function hide() { at = null; if (grip) grip.classList.remove('is-near', 'is-pulled'); }

  function build() {
    grip = document.createElement('div');
    grip.className = 'wama-edge-grip';
    grip.setAttribute('aria-hidden', 'true');       // sans la souris : le cadenas, puis le menu du titre (ou de la part, sur une card)
    document.body.appendChild(grip);
    global.WamaGestures.track(grip, {
      start: function (ev) { return ev.pointerType === 'touch' || !at ? false : { edge: at, px: 0 }; },
      move: function (ev, c, d) {
        pulling = true;
        c.px = c.edge.side === 's' ? d.dy : d.dx;
        grip.classList.add('is-pulled');
        show(c.edge, c.px);
        // La grille se charge pendant qu'on tire : au lâcher, la page est déjà en briques.
        if (Math.abs(c.px) >= LEAST && !c.ready && c.edge.offer.prepare) c.ready = c.edge.offer.prepare();
      },
      end: function (ev, c, how) {
        pulling = false;
        hide();
        if (how.cancelled || Math.abs(c.px) < LEAST) return;
        var px = c.edge.side === 'w' ? -c.px : c.px;
        Promise.resolve(c.ready).then(function () { c.edge.offer.resize(c.edge.id, c.edge.side, px); }).catch(function (e) {
          if (global.WamaApp) global.WamaApp.toast('Taille non réglée : ' + (e && e.message || e), 'danger');
        });
      },
    });
  }

  function follow(ev) {
    if (pulling || ev.pointerType === 'touch' || ev.buttons || asked) return;
    var x = ev.clientX, y = ev.clientY, target = ev.target;
    asked = global.requestAnimationFrame(function () {
      asked = 0;
      if (pulling) return;
      if (target === grip) return;                  // dessus : elle reste où elle est
      at = narrow() ? null : edgeAt(x, y, target);
      if (at) show(at); else hide();
    });
  }

  function offer(what) {
    offers.push(what);
    if (grip || !global.WamaGestures) return;
    build();
    document.addEventListener('pointermove', follow, { passive: true });
    // La page défile sous le pointeur : le bord n'est plus là.
    document.addEventListener('scroll', function () { if (!pulling) hide(); }, { capture: true, passive: true });
  }

  global.WamaEdgeGrip = { offer: offer };
})(window);
