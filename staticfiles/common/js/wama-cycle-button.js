/*
 * WamaCycleButton — bouton de CYCLE commun ▶ Lancer / ⏹ Stop / ↻ Relancer.
 * (cf. memory project_process_button_lifecycle)
 *
 * Principe : le bouton est TOUJOURS VERT (outline-success) ; SEULE L'ICÔNE change selon le statut.
 * L'ÉTAT (en cours/fini/échoué) est porté par le tricolore de la card/barre, pas par le bouton.
 * Source unique pour cards rendues en JS ET (potentiellement) partials serveur générés via JS.
 *
 * Usage :
 *   container.innerHTML += WamaCycleButton.html(status, id);
 *   WamaCycleButton.wire(root, {
 *     start:   (id) => {...},   // ▶ et ↻ (relancer = même endpoint que démarrer)
 *     stop:    (id) => {...},   // ⏹
 *   });
 */
(function (global) {
  // Statut applicatif → action effective + icône + libellé. Bouton toujours vert.
  // Vocabulaires de statut variables selon les apps (SUCCESS/DONE/COMPLETED, FAILURE/ERROR/FAILED…).
  var RUNNING_STATES = ['RUNNING', 'PROCESSING', 'STARTED'];
  // EN VOL = parti, ou en attente de VRAM (`WamaApp.isOpenStatus`, l'ensemble du serveur,
  // 2026-12-01) : une card en attente de ressources offrait ▶ « Démarrer » au lieu de ⏹.
  function inFlight(s) {
    var App = global.WamaApp;
    if (App && App.isOpenStatus) return App.isOpenStatus(s);
    return RUNNING_STATES.indexOf(s) !== -1 || s === 'AWAITING_RESOURCES';   // repli sans la base
  }
  // `DONE`/`ERROR` RETIRÉS le 2026-09-18 (décision Fabien) : zéro ligne en base sur les 18
  // modèles à `status`, les deux apps qui les employaient ayant migré. `COMPLETED`/`FAILED`
  // restent — c'est le vocabulaire VIVANT du monde Lab.
  var DONE_STATES = ['SUCCESS', 'FAILURE', 'COMPLETED', 'FAILED', 'CANCELLED', 'CANCELED'];
  function stateFor(status) {
    var s = (status || 'PENDING').toUpperCase();
    if (inFlight(s)) return { action: 'stop', icon: 'fa-stop', title: 'Arrêter' };
    // STALE (décision Fabien, 2026-09-17) : MÊME geste et même endpoint qu'un terminé, mais un
    // libellé distinct — « Relancer » laisserait croire qu'on refait tout, alors qu'il s'agit de
    // remettre à jour un résultat qui existe déjà et reste téléchargeable. Sans cette branche,
    // STALE tombait dans le repli ▶ « Démarrer », qui dit que rien n'a jamais tourné.
    if (s === 'STALE') return { action: 'restart', icon: 'fa-rotate-right', title: 'Recalculer ce qui est périmé' };
    if (DONE_STATES.indexOf(s) !== -1) return { action: 'restart', icon: 'fa-rotate-right', title: 'Relancer' };
    return { action: 'start', icon: 'fa-play', title: 'Démarrer' };  // PENDING / DRAFT / neuf
  }

  // Markup du bouton. data-cycle-action = action effective ; data-id = item. classe .wama-cycle-btn
  // pour le câblage commun. btnClass surchargable (défaut outline-success = vert).
  function html(status, id, opts) {
    opts = opts || {};
    var st = stateFor(status);
    var cls = (opts.btnClass || 'btn btn-sm btn-outline-success') + ' wama-cycle-btn' +
      (opts.extraClass ? (' ' + opts.extraClass) : '');
    return '<button type="button" class="' + cls + '" data-cycle-action="' + st.action +
      '" data-id="' + id + '" title="' + st.title + '"><i class="fas ' + st.icon + '"></i></button>';
  }

  // Le ▶ d'UN process (bande des process, `_card_processes.html`) est un bouton de cycle qui
  // porte `data-process` : lancement BORNÉ, route `start/<id>/<process>/` (ROUTE §10.6 5.1).
  // Les deux gestes que chaque app réécrivait vivent ici : lire le process du bouton
  // (`wire` le passe au handler), composer l'adresse (`processUrl`).
  function processOf(btn) {
    return (btn && btn.dataset && btn.dataset.process) || '';
  }

  function processUrl(startUrl, process) {
    return startUrl + (process ? process + '/' : '');
  }

  // Câblage délégué (un seul listener par root). handlers.start gère start ET restart (même endpoint),
  // handlers.stop gère l'arrêt. Lié UNE fois par root (pas d'accumulation au re-render).
  // `handlers.start(id, btn, process)` : `process` = '' pour le ▶ de la card.
  function wire(root, handlers) {
    if (!root || root._wamaCycleBound) return;
    root._wamaCycleBound = true;
    root.addEventListener('click', function (e) {
      var btn = e.target.closest('.wama-cycle-btn');
      if (!btn || !root.contains(btn)) return;
      var action = btn.getAttribute('data-cycle-action');
      var id = btn.getAttribute('data-id');
      if (action === 'stop') { if (handlers.stop) handlers.stop(id, btn); }
      else { if (handlers.start) handlers.start(id, btn, processOf(btn)); }   // start + restart
    });
  }

  // Met à jour un bouton de cycle déjà présent dans une card selon card.dataset.status (icône+action+titre).
  function refresh(card) {
    if (!card) return;
    var btn = card.querySelector('.wama-cycle-btn');
    if (!btn) return;
    var st = stateFor(card.dataset.status || card.getAttribute('data-status'));
    // Overrides DÉCLARÉS par la card (spécificité d'app métadonnée-driven — ex. transcriber
    // temps réel : ↻ = « Re-transcrire via le pipeline complet » + fa-rotate).
    if (st.action === 'restart') {
      st = {
        action: 'restart',
        icon: card.getAttribute('data-cycle-restart-icon') || st.icon,
        title: card.getAttribute('data-cycle-restart-title') || st.title,
      };
    }
    btn.setAttribute('data-cycle-action', st.action);
    btn.setAttribute('title', st.title);
    var icon = btn.querySelector('i');
    if (icon) icon.className = 'fas ' + st.icon;
  }

  // Déploiement PLUG-AND-PLAY : observe les changements de data-status des cards et rafraîchit leur
  // bouton de cycle. L'app n'a plus qu'à (1) rendre le bouton une fois via html(), (2) mettre à jour
  // card.dataset.status (ce que la plupart font déjà au poll) — l'icône ▶/⏹/↻ suit automatiquement.
  function autoSync(opts) {
    opts = opts || {};
    var container = opts.container;
    var cardSelector = opts.cardSelector || '.card[data-id], [data-id]';
    if (!container || container._wamaCycleSync || !global.MutationObserver) return;
    container._wamaCycleSync = true;
    new MutationObserver(function (muts) {
      muts.forEach(function (m) {
        if (m.type === 'attributes' && m.attributeName === 'data-status') refresh(m.target);
      });
    }).observe(container, { attributes: true, attributeFilter: ['data-status'], subtree: true });
    container.querySelectorAll(cardSelector).forEach(refresh);  // état initial
  }

  global.WamaCycleButton = { stateFor: stateFor, html: html, wire: wire, refresh: refresh, autoSync: autoSync,
                             processOf: processOf, processUrl: processUrl };
})(window);
