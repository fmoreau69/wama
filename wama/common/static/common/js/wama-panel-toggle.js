/*
 * WamaPanels — replier / rouvrir un volet latéral d'un clic sur sa FRONTIÈRE (2026-10-10).
 *
 * Global, monté par base.html sur TOUTE page : aucune app n'écrit une ligne. Une frontière n'est
 * créée que pour un volet présent dans la page — pas de volet droit (`volet.actif` faux, classe
 * `wama-sans-volet`) = pas de frontière droite.
 *
 * LES DEUX D'UN GESTE (2026-10-27, décision de Fabien) : le bouton de l'en-tête
 * (`[data-wama-panels-switch]`, une icône) replie les deux volets, puis chacun se rouvre seul par
 * sa frontière ; les deux rouverts, le bouton reprend sa forme « déployés ». Il REMPLACE le mode
 * simplifié, qui masquait les volets sans pouvoir en rouvrir un seul (retiré le même jour).
 * L'assistant passe par le même geste (`fold_side_panels`).
 *
 * L'ÉTAT est une préférence de NAVIGATEUR (localStorage), pas de profil : replier un volet sur
 * une tablette ne doit pas le replier sur le poste de bureau. Il est appliqué AVANT le premier
 * rendu par le script en tête de `<body>` (base.html) — sans quoi la page
 * s'afficherait volets ouverts puis se replierait sous les yeux.
 *
 * DEUX CONTEXTES DE LARGEUR (2026-10-12, ROADMAP §27 étape 2). Sous le point de rupture `lg` de
 * Bootstrap — tablette en portrait, fenêtre étroite —, deux volets ouverts ne laissent au centre
 * que 364 à 394 px (mesuré). Le contexte ÉTROIT (classe `wama-narrow`) : volets repliés
 * d'office, UN SEUL ouvert à la fois (en ouvrir un replie l'autre), mémoire à part
 * (`wama_panel_<côté>_narrow`). Le choix fait en grand n'est donc jamais écrasé : il revient tel
 * quel quand la fenêtre s'élargit (rotation de la tablette comprise). Le contexte, la clé et
 * l'application vivent dans `WamaPanelsContext` (base.html), qui sert aussi avant le premier
 * rendu : une seule écriture de la règle.
 * Ouvrir un volet POUSSE la zone centrale, il ne la recouvre pas : le glisser de l'explorateur
 * vers une app et le clic sur une card qui remplit l'inspecteur exigent un centre VIVANT pendant
 * que le volet est ouvert. Aussi aucun voile ni fermeture « au clic dehors ».
 *
 * LA TAILLE (2026-12-23, `WAMA_VOLETS §3-ter`, marche 4.3 ; Fabien : « les volets étant étroits par
 * défaut, mais ajustables à volonté »). Tant que la page laisse retailler ses briques (toujours, dans WAMA :
 * le cadenas n'y est plus pour rien depuis le 2026-12-24), la frontière se
 * TIRE ; sans glisser, le clic replie toujours. Au clavier, les flèches de son axe. Près de la taille
 * de la page, elle la reprend. LE BORD (2026-12-24) : un volet s'épingle à tout bord, comme un panneau ;
 * en haut ou en bas il est une bande, dont se règle la hauteur. AU MÊME BORD, ou EN ONGLET (2026-12-25, Fabien :
 * ils « doivent avoir les comportements des briques UI ») : côte à côte, chacun sa frontière et son repli ; en
 * onglet de l'autre, un volet n'a plus de frontière — il se replie avec lui, et le rouvrir le montre. Ce module MESURE et montre ; la taille et
 * le bord se gardent avec la disposition de la page, qui s'y déclare (`follow`) et qui porte le geste
 * (wama-brick-layout.js) — le contexte étroit garde les siens.
 *
 * Après chaque bascule, une fois l'animation finie : un `resize` (tout ce qui mesure sa largeur
 * — cards v3, liens du studio, carte Leaflet — se recale sans rien connaître de cette brique)
 * et un événement `wama:panels` {side, collapsed} pour qui veut réagir précisément.
 *
 * API :
 *   WamaPanels.toggle('left' | 'right')
 *   WamaPanels.setCollapsed(side, bool)
 *   WamaPanels.reveal(side)         — l'ouvrir ET le mettre devant l'onglet qui le couvre
 *   WamaPanels.isCollapsed(side)
 *   WamaPanels.setAll(bool)         — les deux volets d'un geste (en étroit : n'en rouvre qu'un)
 *   WamaPanels.allOpen()            — « déployés » : aucun volet présent n'est replié
 *   WamaPanels.isNarrow()           — le contexte étroit est-il actif ?
 *   WamaPanels.place({left, right, inner, tab, front}) — où sont les deux volets et leur taille (`left`, `right` :
 *                                     `{edge, width, height}`, absents : ceux de la page) ; `inner` : au même
 *                                     bord, celui du côté du centre ; `tab` : celui qui est un onglet de
 *                                     l'autre, `front` s'il est montré
 *   WamaPanels.sendAway(side, bool) — il est parti dans une autre fenêtre, ou en revient
 *   WamaPanels.tabOf(side)          — le volet dont il est un onglet, '' sinon
 *   WamaPanels.edgeOf(side)         — le bord où il est (étroit : le sien)
 *   WamaPanels.panelOf(side)        — son élément
 *   WamaPanels.follow({adjustable(), movable(), keep(side, px), show(side)}) — la disposition qui garde les
 *                                     tailles ; `movable` : les volets changent-ils de bord en ce moment ?
 *                                     `show` : montrer le volet parmi ses onglets, ou le sien
 *   WamaPanels.refresh()            — le cadenas a changé
 *   événement `wama:panel-edges`    — un volet vient de changer de place
 */
(function (global) {
  'use strict';

  var SIDES = {
    left:  { panel: 'filemanager-sidebar', cls: 'wama-left-collapsed',  other: 'right',
             name: 'Explorateur', what: 'l’explorateur' },
    right: { panel: 'wama-right-panel',    cls: 'wama-right-collapsed', other: 'left',
             name: 'Panneau', what: 'le panneau' },
  };
  var ANIM_MS = 240;   // un peu plus que la transition CSS (.22 s)
  var edges = {};
  var context = global.WamaPanelsContext;   // posé par base.html, avant le premier rendu
  // Une page rendue par un processus plus ancien (gabarit gardé en mémoire jusqu'à la relance) ne connaît que
  // les bords : ni onglet, ni fenêtre, ni côte à côte.
  if (context && !context.tabOf) {
    context.windows = {};
    context.inner = context.tabOf = function () { return ''; };
  }

  // ── La taille et le bord ─────────────────────────────────────────────────────────────────
  // Une colonne se règle en largeur, une bande (en haut, en bas) en hauteur : les mêmes gestes, lus sur
  // le bord où est le volet (`axis`). Les bornes : au moins (`SIDE_PANEL_WIDTHS`, `SIDE_PANEL_HEIGHTS`),
  // ce qui reste à la zone centrale, et en deçà de quoi la frontière tirée réduit le volet à sa bande.
  var COLUMN = { size: 'width', least: 200, centre: 360, band: 120, view: 'clientWidth' };
  var ROW = { size: 'height', least: 120, centre: 240, band: 70, view: 'clientHeight' };
  var SCREEN_SHARE = 0.4;  // jamais plus de la fenêtre (la borne de la feuille)
  var SNAP = 10;           // à ce peu de la taille de la page, on la reprend
  var KEY_STEP = 16;
  var OPPOSITE = { left: 'right', right: 'left', top: 'bottom', bottom: 'top' };
  var AWAY = { left: 'left', right: 'right', top: 'up', bottom: 'down' };   // le chevron qui replie
  var keeper = null;       // la disposition de la page (`follow`)

  function edgeOf(side) { return context ? context.edgeOf(side) : side; }
  function axis(side) { var edge = edgeOf(side); return edge === 'top' || edge === 'bottom' ? ROW : COLUMN; }
  /** Vers le centre, la frontière agrandit le volet : +1 depuis la gauche et le haut. */
  function sign(side) { var edge = edgeOf(side); return edge === 'left' || edge === 'top' ? 1 : -1; }
  function adjustable() { return !!keeper && !isNarrow() && !!keeper.adjustable(); }
  function shownSize(side) {
    var el = document.getElementById(SIDES[side].panel);
    return !el ? 0 : axis(side) === ROW ? el.offsetHeight : el.offsetWidth;
  }
  function nameOf(side, field) { return '--wama-' + side + '-' + field; }
  function paintSize(side, field, px) {
    // `initial` : la taille que le serveur a posée (`_side_panels.html`) ne vaut plus non plus.
    document.documentElement.style.setProperty(nameOf(side, field), px ? px + 'px' : 'initial');
  }
  /** La taille que la PAGE donne au volet, sans réglage. */
  function pageSize(side) {
    var style = document.documentElement.style, name = nameOf(side, axis(side).size), was = style.getPropertyValue(name);
    style.setProperty(name, 'initial');
    var px = shownSize(side);
    if (was) style.setProperty(name, was); else style.removeProperty(name);
    return px;
  }
  /** `px` dans ce que l'écran permet ; 0 près de la taille de la page (`own`). */
  function fitting(side, px, own) {
    var by = axis(side), edge = edgeOf(side), root = document.documentElement, view = root[by.view];
    // Ce que l'autre bord occupe vraiment : son volet, ou sa bande ; en
    // hauteur, l'en-tête ou le pied avec.
    var centre = document.querySelector('body > .container, body > .container-fluid');
    var across = 'margin' + OPPOSITE[edge].charAt(0).toUpperCase() + OPPOSITE[edge].slice(1);
    var taken = centre ? parseFloat(getComputedStyle(centre)[across]) || 0 : 0;
    // …et au même bord, l'autre volet, ou sa bande.
    var other = SIDES[side].other, beside = context && context.inner() ? edges[other] : null;
    if (beside) taken += !isCollapsed(other) ? shownSize(other) : by === ROW ? beside.offsetHeight : beside.offsetWidth;
    var bar = by === ROW ? parseFloat(getComputedStyle(document.body).getPropertyValue(edge === 'top' ? '--fm-header-height' : '--fm-footer-height')) || 0 : 0;
    var most = Math.max(by.least, Math.min(view * SCREEN_SHARE, view - taken - bar - by.centre));
    px = Math.round(Math.min(Math.max(px, by.least), most));
    return Math.abs(px - own) <= SNAP ? 0 : px;
  }
  /** Les volets tels que la disposition les garde, d'UN coup : `{left, right, inner, tab, front}` — ce qui n'y
   *  est pas est celui de la page. Rien n'a bougé (seul l'onglet d'une brique a changé) : rien ne s'annonce —
   *  le `resize` fermerait un menu qu'on vient d'ouvrir. */
  var placed = '';
  function place(said) {
    var next = JSON.stringify([said.inner, said.tab, !!said.front].concat(present().map(function (side) {
      var one = said[side] || {};
      return [one.edge, one.width, one.height];
    })));
    present().forEach(function (side) {
      ['width', 'height'].forEach(function (field) { paintSize(side, field, (said[side] || {})[field] || 0); });
    });
    changing(function () {
      context.edges = { inner: said.inner || '', tab: said.tab || '', front: !!said.front };
      Object.keys(SIDES).forEach(function (side) { context.edges[side] = (said[side] || {}).edge || side; });
    });
    if (next === placed) return;
    placed = next;
    announce(present());
  }
  /** Le volet `side` est parti dans une autre fenêtre, ou en revient : la page prend sa place, ou la lui rend. */
  function sendAway(side, on) {
    changing(function () { context.windows[side] = !!on; });
    announce([side]);
  }
  /** `fn` change la place des volets : la page suit, et ce qui se cale sur eux s'ils ont bougé. */
  function changing(fn) {
    if (!context) return;
    var was = where();
    fn();
    context.apply();
    if (where() !== was) moved(); else refresh();
    paintSwitch();
  }
  function where() {
    return JSON.stringify([context.inner()].concat(Object.keys(SIDES).map(function (side) {
      return [edgeOf(side), context.tabOf(side), !!context.windows[side]];
    })));
  }
  function tabOf(side) { return context ? context.tabOf(side) : ''; }
  /** Un volet a changé de place : ce qui se cale dessus (la grille du volet) le suit aussitôt. */
  function moved() {
    refresh();
    sayWhere();
    global.dispatchEvent(new CustomEvent('wama:panel-edges'));
  }
  /** Le texte qui DIT où est un volet (`data-wama-panel-where`, la card d'entrée : « volet de droite »)
   *  dit son bord du moment. */
  var WHERE = { left: 'volet de gauche', right: 'volet de droite', top: 'volet du haut', bottom: 'volet du bas' };
  function sayWhere() {
    document.querySelectorAll('[data-wama-panel-where]').forEach(function (el) {
      el.textContent = WHERE[edgeOf(el.dataset.wamaPanelWhere)];
    });
  }
  function refresh() {
    document.body.classList.toggle('wama-panels-adjustable', adjustable());
    document.body.classList.toggle('wama-panels-movable', adjustable() && !!keeper.movable && !!keeper.movable());
    Object.keys(edges).forEach(paint);
  }
  function follow(layout) { keeper = layout; refresh(); }

  /** La frontière `edge` se tire ; rend `swallowed()` : le clic qui suit un glisser n'est pas un clic. */
  function pullable(edge, side) {
    var pulled = false;
    if (global.WamaGestures) global.WamaGestures.track(edge, {
      touchAction: false,
      start: function () {
        pulled = false;
        if (!adjustable()) return false;
        var by = axis(side), shut = isCollapsed(side), name = nameOf(side, by.size);
        return { by: by, sign: sign(side), shut: shut, own: pageSize(side), name: name,
                 from: !shut ? shownSize(side) : by === ROW ? edge.offsetHeight : edge.offsetWidth,
                 was: document.documentElement.style.getPropertyValue(name) };
      },
      move: function (ev, c, d) {
        pulled = true;
        document.body.classList.add('wama-panel-resizing');
        document.body.classList.toggle('is-tall', c.by === ROW);
        var size = c.from + c.sign * (c.by === ROW ? d.dy : d.dx);
        c.band = size < c.by.band;
        document.body.classList.toggle(SIDES[side].cls, c.band);
        paint(side);
        if (!c.band) { c.px = fitting(side, size, c.own); paintSize(side, c.by.size, c.px); }
      },
      end: function (ev, c, how) {
        document.body.classList.remove('wama-panel-resizing', 'is-tall');
        if (c.band == null) return;                      // pas tirée : le clic décide
        var kept = how.moved && !how.cancelled;
        document.body.classList.toggle(SIDES[side].cls, c.shut);
        paint(side);
        if (kept) setCollapsed(side, c.band);
        if (kept && !c.band) { keeper.keep(side, c.px); return; }
        // Réduit à sa bande, il garde la taille d'avant : c'est à elle qu'il se rouvre d'un clic.
        if (c.was) document.documentElement.style.setProperty(c.name, c.was);
        else document.documentElement.style.removeProperty(c.name);
      },
    });
    edge.addEventListener('keydown', function (e) {
      var way = axis(side) === ROW ? { ArrowUp: -1, ArrowDown: 1 }[e.key] : { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (!way || !adjustable() || isCollapsed(side)) return;
      e.preventDefault();
      var from = shownSize(side), own = pageSize(side);
      // Le pas dépasse le cran : on quitte la taille de la page comme on y revient.
      keeper.keep(side, fitting(side, from + KEY_STEP * sign(side) * way, own));
    });
    return function () { var was = pulled; pulled = false; return was; };
  }

  function isNarrow() { return !!(context && context.narrow()); }

  function isCollapsed(side) {
    return document.body.classList.contains(SIDES[side].cls);
  }

  function remember(side, collapsed) {
    if (!context) return;
    try { localStorage.setItem(context.key(side, isNarrow()), collapsed ? 'collapsed' : 'open'); }
    catch (e) { /* navigation privée : l'état vaut pour la page */ }
  }

  function paint(side) {
    var edge = edges[side];
    if (!edge) return;
    var s = SIDES[side], collapsed = isCollapsed(side), at = edgeOf(side);
    var label = (collapsed ? 'Afficher ' : 'Masquer ') + s.what;
    edge.dataset.edge = at;
    edge.hidden = !!tabOf(side) || !!(context && context.windows[side]);
    edge.dataset.shut = collapsed ? 'true' : 'false';
    edge.dataset.band = collapsed && !isNarrow() ? 'true' : 'false';
    edge.title = label + (adjustable() ? ' — tirez pour régler sa ' + (axis(side) === ROW ? 'hauteur' : 'largeur') : '');
    edge.setAttribute('aria-label', label);
    edge.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
    edge.querySelector('i').className = 'fas fa-chevron-' + AWAY[collapsed ? OPPOSITE[at] : at];
  }

  // Une fois l'animation finie : la page se recale, et qui veut réagir est prévenu.
  function announce(sides) {
    // Le volet droit porte l'avatar : il ne se charge que si le volet est visible.
    if (sides.indexOf('right') >= 0 && global.WamaAvatarPanel) global.WamaAvatarPanel.refresh();
    setTimeout(function () {
      global.dispatchEvent(new Event('resize'));
      sides.forEach(function (side) {
        global.dispatchEvent(new CustomEvent('wama:panels', { detail: { side: side, collapsed: isCollapsed(side) } }));
      });
    }, ANIM_MS);
  }

  function setCollapsed(side, collapsed) {
    var s = SIDES[side];
    if (!s || !document.getElementById(s.panel)) return;
    // En onglet, c'est le volet qui le porte qu'on ouvre ou replie ; ouvert, il le montre.
    if (tabOf(side)) {
      setCollapsed(tabOf(side), collapsed);
      if (!collapsed) show(side);
      return;
    }
    if (isCollapsed(side) === !!collapsed) return;
    var changed = [side];
    document.body.classList.toggle(s.cls, !!collapsed);
    remember(side, !!collapsed);
    // Contexte étroit : un seul volet ouvert. L'autre est retenu replié même s'il est absent de
    // cette page — la page suivante, qui l'a peut-être, ne doit pas en ouvrir deux.
    if (!collapsed && isNarrow()) {
      if (!isCollapsed(s.other) && document.getElementById(SIDES[s.other].panel)) {
        document.body.classList.add(SIDES[s.other].cls);
        changed.push(s.other);
      }
      remember(s.other, true);
    }
    // L'onglet qu'il porte suit.
    if (tabOf(s.other)) {
      document.body.classList.toggle(SIDES[s.other].cls, !!collapsed || !context.edges.front);
      changed.push(s.other);
    }
    changed.forEach(paint);
    paintSwitch();
    announce(changed);
  }
  /** Le volet `side` au premier plan de ses onglets (`follow`) : couvert par l'un d'eux, il est ouvert
   *  sans qu'on le voie. */
  function show(side) { if (keeper && keeper.show) keeper.show(side); }
  /** MONTRER le volet `side` : ouvert, et devant l'onglet qui le couvrait — ce que demande qui y mène l'œil. */
  function reveal(side) { setCollapsed(side, false); show(side); }

  function toggle(side) { setCollapsed(side, !isCollapsed(side)); }

  /** Les volets PRÉSENTS dans la page : un volet absent n'a ni état ni frontière. */
  function present() {
    return ['left', 'right'].filter(function (side) { return !!document.getElementById(SIDES[side].panel); });
  }
  /** … ceux qui s'ouvrent et se replient par eux-mêmes : ni un onglet de l'autre, ni dans une autre fenêtre. */
  function standing() {
    return present().filter(function (side) { return !tabOf(side) && !(context && context.windows[side]); });
  }

  /** Les deux volets d'un geste. Déployer, en contexte étroit, n'en ouvre qu'un — la règle d'un
   *  seul ouvert : le volet droit, celui de l'assistant. */
  function setAll(collapsed) {
    var sides = standing();
    if (collapsed) { sides.forEach(function (side) { setCollapsed(side, true); }); return; }
    if (isNarrow()) { if (sides.length) setCollapsed(sides.indexOf('right') >= 0 ? 'right' : sides[0], false); return; }
    sides.forEach(function (side) { setCollapsed(side, false); });
  }

  /** « Déployés » : aucun volet présent n'est replié — en contexte étroit, où un seul s'ouvre,
   *  l'un d'eux est ouvert. */
  function allOpen() {
    var sides = standing();
    if (!sides.length) return false;
    return isNarrow() ? sides.some(function (side) { return !isCollapsed(side); })
                      : sides.every(function (side) { return !isCollapsed(side); });
  }

  /** Le bouton de l'en-tête dit l'état : volets déployés (un clic les replie) ou repliés. */
  function paintSwitch() {
    var open = allOpen(), shown = standing().length > 0;
    var label = open ? 'Replier les volets' : 'Déployer les volets';
    document.querySelectorAll('[data-wama-panels-switch]').forEach(function (btn) {
      btn.hidden = !shown;
      btn.title = label;
      btn.setAttribute('aria-label', label);
      btn.setAttribute('aria-pressed', open ? 'false' : 'true');
      var icon = btn.querySelector('i');
      if (icon) icon.className = 'fas ' + (open ? 'fa-table-columns' : 'fa-expand');
    });
  }

  // La largeur change de contexte (rotation, fenêtre redimensionnée) : chaque contexte reprend
  // SA mémoire — rien n'est écrit, rien n'est écrasé.
  function onContextChange() {
    var before = { left: isCollapsed('left'), right: isCollapsed('right') };
    context.apply();
    var changed = ['left', 'right'].filter(function (side) { return isCollapsed(side) !== before[side]; });
    moved();                                              // en étroit, chaque volet est à son bord
    paintSwitch();
    if (changed.length) announce(changed);
  }

  function mountEdge(side) {
    var s = SIDES[side];
    if (edges[side] || !document.getElementById(s.panel)) return;
    var edge = document.createElement('button');
    edge.type = 'button';
    // La pastille apparaît au survol de la frontière : convention commune (wama-touch.css).
    edge.className = 'wama-panel-edge wama-reveal-host';
    edge.dataset.side = side;
    edge.setAttribute('aria-controls', s.panel);
    edge.innerHTML = '<span class="wama-panel-edge-name">' + s.name + '</span>' +
                     '<span class="wama-panel-edge-pill wama-reveal" aria-hidden="true"><i></i></span>';
    // La pastille suit le pointeur le long de la frontière : elle apparaît là où l'on regarde.
    edge.addEventListener('pointermove', function (e) {
      var r = edge.getBoundingClientRect();
      var flat = axis(side) === ROW, long = flat ? r.width : r.height;
      var y = Math.min(Math.max(flat ? e.clientX - r.left : e.clientY - r.top, 24), long - 24);
      edge.style.setProperty('--y', y + 'px');
    });
    var swallowed = pullable(edge, side);
    edge.addEventListener('click', function () { if (!swallowed()) toggle(side); });
    document.body.appendChild(edge);
    edges[side] = edge;
    paint(side);
  }

  function mount() {
    mountEdge('left');
    mountEdge('right');
    document.querySelectorAll('[data-wama-panels-switch]').forEach(function (btn) {
      btn.addEventListener('click', function () { setAll(allOpen()); });
    });
    paintSwitch();
    sayWhere();
    if (context && global.matchMedia) {
      var mq = global.matchMedia(context.query);
      if (mq.addEventListener) mq.addEventListener('change', onContextChange);
      else if (mq.addListener) mq.addListener(onContextChange);   // Safari < 14
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();

  // Un lien qui ROUVRE un volet (`data-wama-panel-open="right"`), ex. l'indication « Réglages »
  // de la card d'entrée quand le volet droit est replié. En CAPTURE : la card se déplie au clic
  // sur son en-tête, et ce lien vit dans cet en-tête.
  document.addEventListener('click', function (e) {
    var link = e.target.closest && e.target.closest('[data-wama-panel-open]');
    if (!link) return;
    e.preventDefault();
    e.stopPropagation();
    var side = link.getAttribute('data-wama-panel-open');
    setCollapsed(side, false);
    show(side);
  }, true);

  global.WamaPanels = { toggle: toggle, setCollapsed: setCollapsed, reveal: reveal, isCollapsed: isCollapsed, isNarrow: isNarrow,
                        setAll: setAll, allOpen: allOpen, place: place, sendAway: sendAway, tabOf: tabOf, edgeOf: edgeOf, follow: follow, refresh: refresh,
                        panelOf: function (side) { return SIDES[side] ? document.getElementById(SIDES[side].panel) : null; } };
})(window);
