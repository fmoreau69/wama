/*
 * wama-app-base.js — Plomberie JS commune aux apps WAMA (file d'attente / cards).
 *
 * Extrait du Transcriber (app de référence) pour éliminer la duplication inter-apps :
 *   - helpers sans état : escapeHtml, getUrl, csrfHeaders, csrfFetch, wordCount
 *   - WamaApp.Poller    : boucle de polling de progression résiliente (par id)
 *   (l'état vide d'une file n'est plus ici : la file commune le rend et sa brique le bascule —
 *   `REMOVAL_LEDGER`, 2026-10-20)
 *
 * Aucune dépendance. Expose un namespace global `WamaApp`.
 * Adoption : charger ce script AVANT l'index.js de l'app, puis déléguer.
 */
(function (global) {
  'use strict';

  // ── UN MENU DÉROULANT SE POSE SUR LA FENÊTRE ─────────────────────────
  // (2026-12-25, Fabien : « le bandeau se met en scroll plutôt que d'afficher correctement le menu »).
  // Une brique défile et rogne ce qui dépasse d'elle : un menu posé DANS elle l'agrandit et s'y fait
  // couper. Le défaut de Bootstrap se change donc ICI, une fois pour toute la page : le menu se place
  // par rapport à la fenêtre, suit son bouton, et s'ouvre dans la COUCHE DU DESSUS du navigateur
  // (`popover`) — aucune brique voisine ne le recouvre. Plus haut que la place qu'il a, au-dessus ou
  // au-dessous de son bouton, il défile en lui-même. Un bouton n'a rien à déclarer ; le geste nocturne
  // `<page>.layout` ouvre chaque menu de sa page et refuse celui qui agrandit une boîte ou se coupe.
  // Les menus du bandeau du site (`navbar`) restent à Bootstrap : il les pose sans calcul.
  const Dropdown = global.bootstrap && global.bootstrap.Dropdown;
  if (Dropdown) {
    Dropdown.Default.popperConfig = { strategy: 'fixed' };
    const topLayer = function (event, open) {
      const held = Dropdown.getInstance(event.target), menu = held && held._menu;
      if (!menu || held._inNavbar || !menu.showPopover) return;
      if (open && !event.defaultPrevented) {
        const at = event.target.getBoundingClientRect();
        menu.style.maxHeight = Math.max(at.top, global.innerHeight - at.bottom) - 12 + 'px';
        menu.popover = 'manual';
        if (!menu.matches(':popover-open')) menu.showPopover();
      } else if (!open && menu.matches(':popover-open')) menu.hidePopover();
    };
    document.addEventListener('show.bs.dropdown', function (e) { topLayer(e, true); });
    document.addEventListener('hidden.bs.dropdown', function (e) { topLayer(e, false); });
  }

  // UN GESTE ALLÉ À LA VERSION DE LA PERSONNE (mode « Modification », `services/forks.py`, 2026-12-28) : la
  // réponse le dit par un en-tête (`OwnVersionMiddleware`), quelle que soit la route et qui l'a appelée. Lu ici
  // une fois, il devient un événement ; la file remplace alors la card (`queue-actions.js`).
  if (typeof global.fetch === 'function') {
    const plainFetch = global.fetch;
    global.fetch = function () {
      return plainFetch.apply(this, arguments).then(function (response) {
        const told = response && response.headers && response.headers.get && response.headers.get('X-Wama-Own-Version');
        (told ? told.split(',') : []).forEach(function (line) {
          const part = line.split(':');
          document.dispatchEvent(new CustomEvent('wama:own-version',
            { detail: { surface: part[0], original: part[1], own: part[2] } }));
        });
        return response;
      });
    };
  }

  // ── Helpers sans état ────────────────────────────────────────────────
  function escapeHtml(str) {
    // Toute valeur, pas seulement une chaîne (2026-11-11) : un identifiant NUMÉRIQUE levait ici
    // (`(34).replace` n'existe pas) et la file « Propositions à valider » du model manager
    // affichait son compte sans aucune proposition — le rendu cassait entre les deux.
    return String(str == null ? '' : str).replace(/[&<>"']/g, function (m) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m];
    });
  }

  // « Le clavier est-il à une saisie ? » vivait ici (`isTyping`, 2026-10-21) pour les briques du
  // temps ; RETIRÉ le 2026-10-29 : toutes passent par le clavier commun (`wama-keys.js`,
  // `WamaKeys.typing` et sa règle des contrôles — `WAMA_VOLETS §3-ter` étape 3).

  // Remplace le segment id factice « /0/ » d'un template d'URL Django par l'id réel.
  function getUrl(template, id) {
    return (template || '').replace('/0/', '/' + id + '/');
  }

  function csrfHeaders(csrfToken, extra) {
    return Object.assign({}, extra || {}, { 'X-CSRFToken': csrfToken });
  }

  // fetch() avec en-tête CSRF injecté (les autres options sont transmises telles quelles).
  function csrfFetch(url, csrfToken, opts) {
    opts = opts || {};
    opts.headers = csrfHeaders(csrfToken, opts.headers);
    return fetch(url, opts);
  }

  // ÉCRIRE des réglages (un élément, un lot) et DIRE un refus : POST de `body` (FormData), rend la
  // promesse de `true` si le serveur les a pris, `false` sinon — refus (statut, `error`,
  // `success: false`) ou réseau, annoncés par `toast`. Un geste, trois appelants qui l'écrivaient
  // chacun (revérification du 2026-11-18) : la case d'un process et « Relancer avec … » (plus
  // bas), l'enregistrement du volet (`WamaInspector.initFromSchema`).
  //
  // Le serveur peut DEMANDER une confirmation : 409 et `{confirm: "<la question>"}` (défaire le
  // geste d'un autre compte sur une card en collaboration — `card_history.NeedsConfirm`, 2026-12-09).
  // La question est posée ; un oui renvoie le même corps avec `confirm: true`, un non ne fait rien.
  // `onDone(réponse)` (facultatif) : lit ce que le serveur a rendu d'un geste abouti — la card
  // NÉE d'une extraction de segment (2026-12-10) —, avant que la promesse ne rende `true`.
  // `outlives` : l'envoi survit à la page quittée avant la réponse (`keepalive`, 64 Ko au plus en tout : à
  // l'appelant de le demander pour un petit corps).
  // `order` : le rang de l'envoi dans la page (`sendLine`), que le serveur lit (`utils/settings_order.py`).
  function postSettings(url, body, onDone, outlives, order) {
    return csrfFetch(url, csrfToken(), { method: 'POST', body: body, credentials: 'same-origin', keepalive: !!outlives,
                                         headers: order ? { 'X-Wama-Order': order } : {} })
      .then(function (r) {
        return r.json().catch(function () { return {}; })
          .then(function (d) { return { ok: r.ok, status: r.status, data: d || {} }; });
      })
      .then(function (res) {
        if (res.status === 409 && typeof res.data.confirm === 'string') {
          let asked;
          try { asked = JSON.parse(body); } catch (e) { asked = null; }
          if (!asked || typeof asked !== 'object' || asked.confirm) {
            toast(res.data.confirm, 'error');
            return false;
          }
          return ask({ text: res.data.confirm }).then(function (answer) {
            if (!answer.ok) return false;
            return postSettings(url, JSON.stringify(Object.assign(asked, { confirm: true })), onDone);
          });
        }
        if (!res.ok || res.data.error || res.data.success === false) {
          toast(res.data.error || 'Réglage refusé par le serveur', 'error');
          return false;
        }
        // Un pas de l'historique a changé des RÉGLAGES (`card_history.step`, 2026-12-27) : la card et son
        // volet se relisent, quelle que soit la page d'où le pas est parti.
        if (res.data.settings_changed) {
          document.dispatchEvent(new CustomEvent('wama:card-settings',
            { detail: { url: url, settings: res.data.settings_changed } }));
        }
        if (onDone) onDone(res.data);
        return true;
      })
      .catch(function () { toast('Erreur réseau', 'error'); return false; });
  }

  // UN ENVOI APRÈS L'AUTRE (2026-12-27) — la file que quatre briques écrivaient chacune : le volet de
  // l'inspecteur, l'agencement des cards, celui des briques, les réglages dans le temps. `sendLine()` rend
  // `line(send, key)` : `send(order)` part quand le précédent est fini, réussi ou non ; tout de suite s'il
  // n'y en a pas. Rend la promesse de CET envoi, refus compris. `order` : son rang parmi ceux de même `key`, à
  // joindre à la requête (`postSettings`) — le serveur écarte alors un ancien envoi qui arriverait après un plus
  // récent. Une MÊME `key` = les mêmes réglages à la même adresse : le dernier remplace ceux d'avant. Des réglages
  // différents prennent deux clés, sinon l'un ferait écarter l'autre.
  // `line.leave()`, au départ de la page : on n'attend plus de réponse ; de ce qui attend, le DERNIER envoi de
  // chaque `key` part seul (il porte tout), dans l'ordre où ils ont été demandés.
  const PAGE = (Date.now().toString(36) + Math.random().toString(36).slice(2)).replace(/[^a-z0-9]/g, '').slice(0, 24);
  let sendRank = 0;
  const sendKeys = [];
  function rankOf(key) {
    if (sendKeys.indexOf(key) < 0) sendKeys.push(key);
    return PAGE + sendKeys.indexOf(key).toString(36) + '.' + (++sendRank);
  }
  function sendLine() {
    let last = null, waiting = [];
    function line(send, key) {
      const order = rankOf(key);
      const one = { key: key, start: function () {
        waiting = waiting.filter(function (w) { return w !== one; });
        if (!one.sent) {
          try { one.sent = Promise.resolve(send(order)); } catch (e) { one.sent = Promise.reject(e); }
        }
        return one.sent;
      } };
      if (last) waiting.push(one);
      const mine = last ? last.then(one.start, one.start) : one.start();
      const over = function () { if (last === mine) last = null; };
      last = mine;
      mine.then(over, over);
      return mine;
    }
    line.leave = function () {
      const left = waiting.slice(), latest = new Map();
      left.forEach(function (one) { latest.set(one.key, one); });
      left.forEach(function (one) { if (latest.get(one.key) === one) one.start(); });
      left.forEach(function (one) { one.sent = latest.get(one.key).sent; one.start(); });
    };
    return line;
  }

  // Un PAS de l'historique d'une card (↶ ↷, le clic sur une ligne), d'où qu'il parte (2026-12-27). Il prend sa place
  // DERRIÈRE les réglages encore en route : parti avant eux, il aurait été défait par le leur, qui porte tout le
  // volet. `wama:card-step` l'annonce : qui a de quoi faire attendre pose sa promesse dans `wait` (rendue `false` : refusé) ; `over` finit avec
  // le pas, vrai s'il a changé des réglages (le volet, lui, les relit avant de se laisser toucher).
  /** Le réglage d'avant le pas vient d'être refusé : le pas déferait le geste d'AVANT lui, il ne part pas. */
  function nothingUndone() {
    toast('Le dernier réglage n’a pas été enregistré : rien n’a été défait.', 'warning');
    return false;
  }
  function stepHistory(url, payload, onDone) {
    const wait = [];
    let end, changed = false;
    const over = new Promise(function (resolve) { end = resolve; });
    document.dispatchEvent(new CustomEvent('wama:card-step', { detail: { url: url, wait: wait, over: over } }));
    return Promise.all(wait).then(function (landed) {
      if (landed.indexOf(false) >= 0) return nothingUndone();
      return postSettings(url, JSON.stringify(payload), function (data) {
        changed = !!data.settings_changed;
        if (onDone) onDone(data);
      }, true);
    }).finally(function () { end(changed); });
  }

  // Un envoi peut-il survivre à la page (`keepalive`) ? Le navigateur refuse au-delà de 64 Ko en route, tous envois
  // compris : 20 Ko par envoi, en OCTETS (une lettre accentuée en prend deux).
  function outlives(text) {
    return encodeURIComponent(text).replace(/%../g, '.').length < 20000;
  }

  // Lit une réponse JSON en DISANT ce qui s'est passé quand ce n'en est pas.
  //
  // ⚠⚠ MESURÉ le 2026-09-23. Les deux surfaces de l'assistant faisaient `await r.json()` sans
  // regarder `r.ok`. Un tour trop long (le modèle de niveau dev, 23 Go, chargé sur un budget
  // de 3,6 Go → offload CPU) dépasse le `timeout = 120` de gunicorn, qui rend une PAGE HTML
  // 504. L'utilisateur lisait alors « Network error: Unexpected token '<', "<html><hea"… » :
  // le message parle du parseur JSON, jamais de ce qui a échoué.
  // Un serveur qui rend du HTML à un appel JSON a TOUJOURS une raison ; la dire est le
  // minimum, et 504 en a une que l'utilisateur peut comprendre et corriger.
  function jsonOrExplain(response) {
    if (response.ok) return response.json();
    var messages = {
      504: 'Le serveur a mis trop de temps à répondre (plus de 2 minutes). '
         + 'Un modèle trop gros pour la mémoire libre peut mettre plusieurs minutes : '
         + 'réessayez, ou choisissez un modèle plus léger.',
      502: 'Le serveur a coupé la connexion (502). Le traitement a peut-être été interrompu.',
      401: 'Connexion requise (401) — session expirée ? Reconnectez-vous.',
      403: 'Accès refusé (403) — session expirée ? Rechargez la page.',
      500: 'Erreur interne du serveur (500). Elle est journalisée côté serveur.',
    };
    return Promise.reject(new Error(messages[response.status]
                                    || ('Le serveur a répondu ' + response.status + '.')));
  }

  // La réponse d'une route qui dit ses refus en JSON (`{error}`, quel que soit le statut — 400, 403,
  // 409…) : ce motif se LIT, il ne se remplace pas. Sans motif lisible (page HTML d'un 502/504),
  // l'explication commune. À l'appelant de regarder `.error`.
  function jsonOrReason(response) {
    if (response.ok) return response.json();
    return response.json()
      .then(function (j) { if (j && j.error) return j; throw new Error('sans motif'); })
      .catch(function () { return jsonOrExplain(response); });
  }

  // Jeton CSRF de la page : le champ caché d'un formulaire, sinon le cookie. (Le même geste
  // vivait en ligne dans base.html ; il est exposé ici pour les briques communes.)
  function csrfToken() {
    var el = document.querySelector('[name=csrfmiddlewaretoken]');
    if (el && el.value) return el.value;
    var m = document.cookie.match(/csrftoken=([^;]+)/);
    return m ? m[1] : '';
  }

  // ── « Libérer la carte et lancer » (B1, 2026-09-20) ───────────────────────────────────────
  // Un item EN ATTENTE DE RESSOURCES porte ce lien (`common/_card_state.html`, quand l'app lui
  // donne `app` et `pk`). C'est l'ACCORD EXPLICITE de l'utilisateur : le gouverneur ne décharge
  // jamais d'office. Délégué au document : aucune ligne par app, les cards rendues plus tard
  // sont couvertes. L'accord est consommé par la re-livraison suivante de l'item (≤ 45 s).
  document.addEventListener('click', function (e) {
    var a = e.target && e.target.closest ? e.target.closest('.vram-grant[data-vram-grant-url]') : null;
    if (!a) return;
    e.preventDefault();
    var ok = global.confirm('Libérer toute la carte graphique pour lancer cet élément ?\n' +
      'Les modèles résidents (voix de l\'assistant comprise) seront déchargés le temps du ' +
      'traitement, puis rechargés.');
    if (!ok) return;
    csrfFetch(a.dataset.vramGrantUrl, csrfToken(), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ app: a.dataset.app, item: a.dataset.item }),
    })
      .then(function (r) { return r.json().then(function (d) { return [r.ok, d]; }); })
      .then(function (res) {
        var d = res[1] || {};
        toast(d.message || (res[0] ? 'Accord enregistré' : 'Accord non enregistré'),
              res[0] && d.success ? 'success' : 'error');
      })
      .catch(function () { toast('Accord non enregistré', 'error'); });
  });

  function wordCount(text) {
    if (!text || !text.trim()) return 0;
    return text.trim().split(/\s+/).filter(Boolean).length;
  }

  // ── Poller : boucle d'interrogation résiliente, indexée par id ───────
  // cfg = { urlTemplate | request, onData(id,data), interval=1200, maxFails=10, onGiveUp(id),
  //         onError(id,err), immediate=false }
  //   urlTemplate : gabarit Django (« /0/ » remplacé par l'id) OU fonction(id) → URL ;
  //                 une fonction qui rend null saute ce tour (rien à demander).
  //   request     : fonction(id) → Promise, À LA PLACE de `urlTemplate` quand le tour n'est pas
  //                 un GET JSON (un POST, plusieurs appels, un chargeur qui rend lui-même) — sa
  //                 valeur va à `onData`, son rejet à `onError` (2026-10-13, cam_analyzer).
  // Une exception dans onData ne tue PAS la boucle ; une erreur réseau transitoire
  // n'arrête le poller qu'après `maxFails` échecs consécutifs (Infinity : jamais). Un `onData`
  // qui rend une promesse est ATTENDU avant le tour suivant.
  //
  // ⚠⚠ MESURÉ le 2026-10-13 (Imager figé, modales et aperçus ouverts « d'un coup », superposés) :
  // la boucle était un `setInterval` qui relançait sa requête SANS attendre la précédente, y
  // compris dans les onglets cachés. Serveur lent (8 requêtes simultanées, saturé par une
  // campagne de tests) → les requêtes s'empilaient, occupaient les ~6 connexions que le
  // navigateur ouvre vers un même hôte, et les clics de l'utilisateur attendaient derrière.
  // D'où deux règles, tenues ICI pour toutes les boucles qui passent par cette brique :
  //   1. le tour suivant ne part qu'APRÈS la réponse du précédent (+ intervalle) — jamais deux
  //      requêtes du même poller en vol ;
  //   2. onglet caché → plus aucune requête ; au retour, un tour immédiat remet à jour.
  function Poller(cfg) {
    cfg = cfg || {};
    this.urlTemplate = cfg.urlTemplate;
    this.request = cfg.request || null;
    this.onData = cfg.onData || function () {};
    this.onGiveUp = cfg.onGiveUp || function () {};
    this.onError = cfg.onError || null;
    this.interval = cfg.interval || 1200;
    this.maxFails = cfg.maxFails || 10;
    this.immediate = !!cfg.immediate;
    this._pollers = new Map();   // id → { timer, inFlight, fails }
  }

  // Les pollers qui suivent AU MOINS un id : le retour au premier plan les relance d'un tour.
  // Inscrits par `start`, retirés quand ils ne suivent plus rien — un Poller créé par geste (suivi
  // pendant le traitement de l'inspecteur, conversion rapide) n'y reste pas jusqu'au rechargement.
  const pollerRegistry = new Set();
  function pageHidden() { return typeof document !== 'undefined' && document.hidden === true; }
  if (typeof document !== 'undefined' && document.addEventListener) {
    document.addEventListener('visibilitychange', function () {
      if (pageHidden()) return;
      pollerRegistry.forEach(function (p) {
        p._pollers.forEach(function (st, id) { p._tick(id); });
      });
    });
  }

  // La clé d'un id DÉJÀ suivi, quel que soit son type (2026-10-21). Une app lance souvent le suivi
  // avec `parseInt(card.dataset.id)`, la brique de suppression l'arrête avec `btn.dataset.id`, une
  // chaîne : `stop('1769')` ne trouvait pas `1769`, et la card supprimée était interrogée jusqu'à
  // `maxFails` réponses 404 (mesuré sur le Reader, `reader.js:503` contre `queue-actions.js:451`).
  Poller.prototype._key = function (id) {
    if (this._pollers.has(id)) return id;
    let key = id;
    this._pollers.forEach(function (st, k) { if (String(k) === String(id)) key = k; });
    return key;
  };

  Poller.prototype.has = function (id) { return this._pollers.has(this._key(id)); };

  Poller.prototype._url = function (id) {
    return (typeof this.urlTemplate === 'function') ? this.urlTemplate(id)
                                                    : getUrl(this.urlTemplate, id);
  };

  Poller.prototype._schedule = function (id) {
    const st = this._pollers.get(id);
    if (!st) return;                       // arrêté entre-temps (souvent DANS onData)
    clearTimeout(st.timer);
    const self = this;
    st.timer = setTimeout(function () { self._tick(id); }, this.interval);
  };

  // Un tour : rien si une requête est déjà en vol ou si l'onglet est caché (le retour au
  // premier plan relance). Le tour suivant se programme à la RÉPONSE, jamais avant.
  Poller.prototype._tick = function (id) {
    const st = this._pollers.get(id);
    if (!st || st.inFlight) return;
    clearTimeout(st.timer);
    if (pageHidden()) return;
    const self = this;
    // L'heure de DÉPART de la requête, annoncée avec sa réponse (2026-11-21) : une réponse partie
    // avant un geste de la page (le retrait d'une card de son lot) dit la file d'AVANT ce geste.
    const sentAt = Date.now();
    let pending;
    if (this.request) {
      pending = Promise.resolve().then(function () { return self.request(id); });
    } else {
      const url = this._url(id);
      if (!url) { this._schedule(id); return; }
      pending = fetch(url)
        .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); });
    }
    st.inFlight = true;
    pending
      .then(function (data) {
        st.fails = 0;
        // Chaque réponse est ANNONCÉE à la page (2026-11-13) : une brique commune peut y lire ce
        // qui ne regarde pas l'app — le lot d'un élément suivi (`queue-actions.js`). Aucune app
        // n'a de ligne à écrire ; l'événement ne change rien à son `onData`.
        if (typeof document !== 'undefined' && typeof CustomEvent === 'function') {
          try {
            document.dispatchEvent(new CustomEvent('wama:poll-data',
                                   { detail: { id: id, data: data, sentAt: sentAt } }));
          } catch (e) { /* une écoute fautive ne casse pas le suivi */ }
        }
        let out;
        try { out = self.onData(id, data); }
        catch (e) { console.error('[WamaApp.Poller] onData', id, e); }
        return Promise.resolve(out).catch(function (e) {
          console.error('[WamaApp.Poller] onData', id, e);
        });
      }, function (err) {
        st.fails++;
        if (self.onError) { try { self.onError(id, err); } catch (e) { /* rappel d'app */ } }
        else console.warn('[WamaApp.Poller] poll', id, 'échec', st.fails, err);
        if (st.fails >= self.maxFails && self._pollers.get(id) === st) {
          self.stop(id); self.onGiveUp(id);
        }
      })
      .then(function () {
        st.inFlight = false;
        if (self._pollers.get(id) === st) self._schedule(id);
      });
  };

  Poller.prototype.start = function (id) {
    if (this.has(id)) return;
    this._pollers.set(id, { timer: null, inFlight: false, fails: 0 });
    pollerRegistry.add(this);
    if (this.immediate) this._tick(id);
    else this._schedule(id);
  };

  // Un tour tout de suite (changement de filtre, de variante…) — sauf si un tour est en vol :
  // sa réponse arrive, et le suivant lira l'état neuf.
  Poller.prototype.poke = function (id) { this._tick(this._key(id)); };

  Poller.prototype.stop = function (id) {
    id = this._key(id);
    const st = this._pollers.get(id);
    if (st) { clearTimeout(st.timer); this._pollers.delete(id); }
    if (!this._pollers.size) pollerRegistry.delete(this);
  };

  Poller.prototype.stopAll = function () {
    this._pollers.forEach(function (st) { clearTimeout(st.timer); });
    this._pollers.clear();
    pollerRegistry.delete(this);
  };

  // ── Toast non bloquant (généralise le toast composer ; remplace les alert()) ──
  // type ∈ {success, error|danger, info, warning} — mêmes couleurs que les badges Bootstrap.
  // ⚠ La DURÉE dépend du type depuis le 2026-09-27 (constat de Fabien : « le temps d'affichage
  // de la pop-up d'erreur est un peu court, je manque de temps pour copier le texte »). Une
  // confirmation se lit d'un coup d'œil ; un message d'ERREUR se lit, se comprend, et se
  // RECOPIE — souvent dans un rapport. Les 3,5 s uniformes traitaient les deux pareil.
  // Trois réponses, et non une seule : plus de temps, le survol qui SUSPEND la disparition
  // (on ne court pas après un texte qu'on est en train de sélectionner), et une croix.
  const TOAST_MS = { error: 15000, danger: 15000, warning: 10000 };
  const TOAST_DEFAULT_MS = 3500;

  function toast(message, type) {
    const colors = { success: '#198754', error: '#dc3545', danger: '#dc3545',
                     info: '#0dcaf0', warning: '#ffc107' };
    const lasting = TOAST_MS[type] || TOAST_DEFAULT_MS;
    const el = document.createElement('div');
    el.className = 'wama-toast';
    el.style.cssText = 'position:fixed;bottom:20px;right:20px;z-index:9999;' +
      'background:' + (colors[type] || '#333') + ';color:#fff;padding:10px 16px;' +
      'border-radius:6px;font-size:.9rem;box-shadow:0 4px 12px rgba(0,0,0,.4);max-width:420px;' +
      // `user-select` explicite : le texte d'une erreur est fait pour être COPIÉ.
      'user-select:text;white-space:pre-wrap;word-break:break-word;';
    el.textContent = message;

    let timer = null;
    const close = function () { if (timer) clearTimeout(timer); el.remove(); };
    const arm = function () { timer = setTimeout(close, lasting); };

    // Messages qui DURENT : on peut les fermer soi-même, et le survol suspend leur retrait.
    // ⚠ AUCUN nœud ajouté dans l'élément — pas de croix « × » : `textContent` d'un toast est
    // LU par les sondes du smoke (`ui_smoke.py:1319` collecte les textes, `:2233` compare la
    // réponse visible d'une action de pied de modale). Une croix insérée comme premier enfant
    // aurait fait lire « ×Erreur… » — une régression invisible en développement, et fausse
    // seulement là où quelqu'un compare. L'affordance passe donc par le `title` et le curseur.
    if (TOAST_MS[type]) {
      el.setAttribute('title', 'Cliquer pour fermer');
      el.style.cssText += 'cursor:pointer;';
      el.addEventListener('click', function () {
        // Un clic qui termine une SÉLECTION ne ferme pas : on est justement en train de
        // copier le message. C'est le geste que ce toast est fait pour permettre.
        const selected = window.getSelection ? String(window.getSelection()) : '';
        if (selected) return;
        close();
      });
      // Survol = lecture en cours : on ne retire pas sous les yeux de qui lit.
      el.addEventListener('mouseenter', function () { if (timer) clearTimeout(timer); });
      el.addEventListener('mouseleave', arm);
    }
    document.body.appendChild(el);
    arm();
    return el;
  }

  // ── Confirmation COMMUNE, avec une OPTION à cocher (2026-10-01) ────────────────────
  // `window.confirm` ne sait porter qu'une question : il ne peut pas demander, dans le même geste,
  // « supprimer aussi le fichier ? » (décision de Fabien : case DÉCOCHÉE par défaut). Cette
  // modale le fait, et rend une promesse `{ok, option}`.
  //   opts = { text, okLabel='Confirmer', cancelLabel='Annuler', danger=true,
  //            option: {label, checked=false} | null,   // case proposée (absente si null)
  //            details: ['nom', …],                      // ce que l'option concerne (5 montrés)
  //            input: {label, placeholder, value,         // champ texte (« Transférer à… »)
  //                    attach: fn(champ),                 // ex. une complétion (2026-10-07)
  //                    secret: true} | null,              // un MOT DE PASSE (2026-11-11) : masqué,
  //                                                       // ni rogné, ni demandé en clair sans Bootstrap
  //            extras: [{key, label, checked=false,       // d'AUTRES cases, chacune avec ce qu'elle
  //                      details: ['nom', …]}] }          // concerne (2026-12-25 : « retirer aussi
  //                                                       // de mon RAG » à côté du fichier)
  // Rend `{ok, option, value, extras}` — `value` : le texte saisi (champ `input`), '' sinon ;
  // `extras` : `{clé: cochée}` de chaque case supplémentaire.
  // Repli sur `window.confirm` si Bootstrap manque : la question reste posée, l'option tombe.
  // ⚠ Le harnais nocturne y répond par `ui_smoke.accept_dialogs` (comme il accepte un
  // `confirm` natif) : ne pas renommer `.wama-confirm` / `[data-confirm-ok]` / `[data-confirm-option]`
  // sans lui.
  function ask(opts) {
    opts = opts || {};
    if (!global.bootstrap || !global.bootstrap.Modal) {
      if (opts.choice || (opts.input && opts.input.secret)) {
        return Promise.resolve({ ok: false, option: false, value: '' });   // jamais en clair
      }
      if (opts.input) {
        const typed = global.prompt(opts.text || '', opts.input.value || '');
        return Promise.resolve({ ok: typed !== null, option: false, value: (typed || '').trim() });
      }
      return Promise.resolve({ ok: global.confirm(opts.text || ''), option: false, value: '' });
    }
    return new Promise(function (resolve) {
      const modal = document.createElement('div');
      modal.className = 'modal fade wama-confirm';
      modal.tabIndex = -1;
      const optionId = 'wama-confirm-opt-' + Date.now();
      const inputId = 'wama-confirm-input-' + Date.now();
      const input = opts.input ? (
        '<div class="mt-3"><label class="form-label small" for="' + inputId + '">' +
          escapeHtml(opts.input.label || '') + '</label>' +
          '<input type="' + (opts.input.secret ? 'password' : 'text') +
          '" class="form-control form-control-sm bg-body text-body-emphasis border-secondary" id="' +
          // Un mot de passe REDEMANDÉ se tape (décision du 2026-10-13, `tests_password_autofill`) :
          // `new-password`, la seule valeur que le navigateur ne remplit pas. Rempli, il posait aussi
          // l'identifiant dans le champ de texte d'avant lui dans la page — la recherche de la page
          // Exploitation, qui filtrait alors toutes les tuiles (relevé par Fabien, 2026-12-26).
          inputId + '" data-confirm-input autocomplete="' +
          (opts.input.secret ? 'new-password' : 'off') + '" placeholder="' +
          escapeHtml(opts.input.placeholder || '') + '" value="' + escapeHtml(opts.input.value || '') + '">' +
        '</div>') : '';
      function listed(details) {
        const shown = (details || []).slice(0, 5).map(function (n) {
          return '<li class="text-truncate">' + escapeHtml(n) + '</li>';
        }).join('');
        return shown + ((details || []).length > 5
          ? '<li>… et ' + ((details || []).length - 5) + ' autre(s)</li>' : '');
      }
      const names = listed(opts.details), more = '';
      // Un CHOIX dans une liste (2026-12-28) : `choice: {label, options: [{value, label, group?}]}` → `answer.choice`.
      const groups = {};
      ((opts.choice && opts.choice.options) || []).forEach(function (o) {
        (groups[o.group || ''] = groups[o.group || ''] || []).push(
          '<option value="' + escapeHtml(o.value) + '">' + escapeHtml(o.label) + '</option>');
      });
      const choice = !opts.choice ? '' :
        '<div class="mt-3"><label class="form-label small" for="' + inputId + '-choice">' + escapeHtml(opts.choice.label || '') +
          '</label><select class="form-select form-select-sm bg-body text-body-emphasis border-secondary" id="' + inputId +
          '-choice" data-confirm-choice>' + Object.keys(groups).map(function (name) {
            return name ? '<optgroup label="' + escapeHtml(name) + '">' + groups[name].join('') + '</optgroup>' : groups[name].join('');
          }).join('') + '</select></div>';
      const extras = (opts.extras || []).map(function (extra, i) {
        const id = optionId + '-x' + i, items = listed(extra.details);
        return '<div class="form-check mt-3">' +
          '<input class="form-check-input" type="checkbox" id="' + id + '" data-confirm-extra="' +
            escapeHtml(extra.key || String(i)) + '"' + (extra.checked ? ' checked' : '') + '>' +
          '<label class="form-check-label" for="' + id + '">' + escapeHtml(extra.label || '') + '</label>' +
          (items ? '<ul class="small mb-0 mt-1 ps-4 text-body-emphasis">' + items + '</ul>' : '') +
        '</div>';
      }).join('');
      const option = opts.option ? (
        '<div class="form-check mt-3">' +
          '<input class="form-check-input" type="checkbox" id="' + optionId + '" data-confirm-option' +
          (opts.option.checked ? ' checked' : '') + '>' +
          '<label class="form-check-label" for="' + optionId + '">' + escapeHtml(opts.option.label) + '</label>' +
          (names ? '<ul class="small mb-0 mt-1 ps-4 text-body-emphasis">' + names + more + '</ul>' : '') +
        '</div>') : '';
      modal.innerHTML =
        '<div class="modal-dialog modal-dialog-centered"><div class="modal-content bg-body text-body-emphasis border-secondary">' +
          '<div class="modal-body"><div style="white-space:pre-wrap">' + escapeHtml(opts.text || '') + '</div>' +
            choice + input + option + extras + '</div>' +
          '<div class="modal-footer border-secondary py-2">' +
            '<button type="button" class="btn btn-sm btn-outline-emphasis" data-confirm-cancel>' +
              escapeHtml(opts.cancelLabel || 'Annuler') + '</button>' +
            '<button type="button" class="btn btn-sm ' + (opts.danger === false ? 'btn-primary' : 'btn-danger') +
              '" data-confirm-ok>' + escapeHtml(opts.okLabel || 'Confirmer') + '</button>' +
          '</div></div></div>';
      document.body.appendChild(modal);
      let answer = { ok: false, option: false, value: '', choice: '', extras: {} };
      const picked = modal.querySelector('[data-confirm-choice]');
      const bs = global.bootstrap.Modal.getOrCreateInstance(modal);
      const field = modal.querySelector('[data-confirm-input]');
      // Bootstrap IGNORE une fermeture demandée pendant l'apparition (~0,3 s) : une réponse aussi rapide restait sans effet, et
      // un « Confirmer » retenu par une boîte encore ouverte survivait à l'« Annuler » d'après (2026-12-29).
      let ready = false, closing = false;
      function close() { closing = true; if (ready) bs.hide(); }
      // Ce que l'appelant branche sur le champ (la complétion des personnes de `WamaShare`) : la
      // boîte reste générique, elle ne connaît aucun usage.
      if (field && opts.input && typeof opts.input.attach === 'function') opts.input.attach(field);
      // « Annuler » (ou Échap, ou un clic à côté) l'emporte : un « Confirmer » donné ensuite, pendant que la boîte se ferme,
      // ne fait pas partir le geste.
      modal.addEventListener('hide.bs.modal', function () { closing = true; });
      modal.querySelector('[data-confirm-ok]').addEventListener('click', function () {
        if (closing) return;
        const box = modal.querySelector('[data-confirm-option]');
        const typed = field ? field.value : '';
        const ticked = {};
        modal.querySelectorAll('[data-confirm-extra]').forEach(function (b) {
          ticked[b.getAttribute('data-confirm-extra')] = b.checked;
        });
        answer = { ok: true, option: !!(box && box.checked), choice: picked ? picked.value : '',
                   value: opts.input && opts.input.secret ? typed : typed.trim(), extras: ticked };
        close();
      });
      if (field) {
        field.addEventListener('keydown', function (ev) {
          if (ev.key === 'Enter') { ev.preventDefault(); modal.querySelector('[data-confirm-ok]').click(); }
        });
      }
      modal.querySelector('[data-confirm-cancel]').addEventListener('click', function () { answer.ok = false; close(); });
      modal.addEventListener('shown.bs.modal', function () {
        ready = true;
        if (closing) { bs.hide(); return; }
        (picked || field || modal.querySelector('[data-confirm-ok]')).focus();
      });
      modal.addEventListener('hidden.bs.modal', function () {
        bs.dispose();
        modal.remove();
        resolve(answer);
      });
      bs.show();
    });
  }

  // ── Une suppression qui emporte la source d'un document du RAG (2026-12-25) ──────────
  // LA règle (`WAMA_MEMORY §7ter` « Quand la source disparaît ») : la confirmation le DIT et
  // PROPOSE de le retirer aussi, case DÉCOCHÉE — la même pour la file (`queue-actions.js`), le
  // gestionnaire de fichiers et la médiathèque. `rag` : `[{source_id, name, shared}]`
  // (`memory.index.rag_documents_from`) ; `shared` dit avec qui il est partagé : cocher le retire
  // aussi à ceux qui le reçoivent (ils en sont prévenus), la case le dit ; `others` : combien
  // d'autres origines le document garde (la filiation, 2026-12-26) — il ne vient pas que de ce qui
  // part, la ligne le dit.
  function ragRemovalExtras(rag) {
    if (!rag || !rag.length) return [];
    const one = rag.length === 1;
    const shared = rag.filter(function (d) { return d.shared; }).length;
    const label = (one ? 'Il est dans votre RAG : l’en retirer aussi'
                       : rag.length + ' documents de votre RAG en viennent : les en retirer aussi')
      + (!shared ? ''
         : one ? ' — il est partagé : ceux qui le reçoivent le perdront aussi'
         : shared === 1 ? ' — l’un est partagé : ceux qui le reçoivent le perdront aussi'
         : ' — ' + shared + ' sont partagés : ceux qui les reçoivent les perdront aussi');
    return [{ key: 'rag', checked: false, label: label,
              details: rag.map(function (d) {
                return d.name + (d.shared ? ' (partagé : ' + d.shared + ')' : '')
                  + (!d.others ? ''
                     : d.others === 1 ? ' — il vient aussi d’une autre source'
                     : ' — il vient aussi de ' + d.others + ' autres sources');
              }) }];
  }

  // Ce qu'une suppression HORS d'une file laisse ou emporte : `{files, rag, drawn, shared}`, la lecture de
  // la fenêtre (`WamaQueueActions.askRemoval`). `what` : `{paths, folder}` (des fichiers du gestionnaire ;
  // `folder` : tout ce que le dossier contient) ou `{asset}` (un asset de la médiathèque, et son fichier
  // s'il part) — `common:api_rag_from_files` ; `{surface, pk}` (une session du Lab) — la lecture d'une
  // card, `common:api_released_files_preview`. Toujours résolue ; un échec se dit (`unread`).
  function readRemoval(what) {
    const unread = { unread: true };
    const read = function (url) {
      return fetch(url, { credentials: 'same-origin' })
        .then(function (r) { return r.ok ? r.json() : unread; })
        .catch(function () { return unread; });
    };
    const q = new URLSearchParams();
    if (what && what.surface) {
      q.append('surface', what.surface);
      q.append('pk', String(what.pk));
      return read('/common/api/released-files/preview/?' + q.toString());
    }
    ((what && what.paths) || []).forEach(function (p) { if (p) q.append('path', p); });
    if (what && what.folder) q.append('folder', '1');
    if (what && what.asset) q.append('asset', String(what.asset));
    if (!q.has('path') && !q.has('asset')) return Promise.resolve({});
    return read('/common/api/rag/from-files/?' + q.toString());
  }

  // LA confirmation d'une suppression hors d'une file (gestionnaire de fichiers, médiathèque, Lab) : la
  // question de la page, et la fenêtre de la file quand il y a quelque chose à dire ou à choisir — un
  // document du RAG, ce que l'utilisateur en a tiré, un fichier libéré, un partage (2026-12-27). Rend sa
  // réponse (`{ok, drawn, …}`), que `settleRemoval` applique APRÈS une suppression réussie.
  function confirmRemoval(text, what) {
    return readRemoval(what).then(function (found) {
      const some = function (key) { return (found[key] || []).length > 0; };
      const shared = found.shared || {};
      if (window.WamaQueueActions && (found.unread || some('rag') || some('drawn') || some('files')
                                      || shared.text || shared.refused)) {
        return WamaQueueActions.askRemoval(found, text);
      }
      return { ok: window.confirm(text), files: [], rag: [], drawn: false };
    });
  }

  // `data` : la réponse de la suppression (`drawn`, `relinquished`, `message`). Toujours résolue.
  function settleRemoval(answer, data) {
    return window.WamaQueueActions ? WamaQueueActions.settleRemoval(answer, data) : Promise.resolve();
  }

  // Retire `rag` du RAG par la route du geste « Retirer » de « Mon RAG » (`common:rag_retirer`),
  // après une suppression RÉUSSIE dont la case était cochée. Toujours résolue ; un refus de la
  // route se DIT (la suppression a eu lieu, les documents restent : « Mon RAG » les retire).
  function removeFromRag(rag) {
    if (!rag || !rag.length) return Promise.resolve();
    const fd = new FormData();
    rag.forEach(function (d) { fd.append('source_id', d.source_id); });
    return csrfFetch('/common/api/rag/retirer/', csrfToken(),
                     { method: 'POST', body: fd, credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
      .then(function (data) {
        // Les DOCUMENTS retirés, que rend la route — pas le nombre demandé, ni ses fragments.
        const removed = (data && data.documents) || 0;
        if (!removed) throw new Error('none');
        toast(removed + ' document(s) retiré(s) de votre RAG', 'success');
      })
      .catch(function () {
        toast('Les documents n’ont pas été retirés de votre RAG : retirez-les depuis « Mon RAG »',
              'warning');
      });
  }

  // ── Import par URL : câble le bloc URL de la carte commune (_new_item_card.html) ──
  // Élimine le handler fetch/CSRF/spinner/erreur dupliqué dans chaque app. L'app
  // déclare la capacité dans son template (show_url=True + url_input_id/url_submit_id)
  // et fournit ici l'endpoint + un hook de succès ; TOUTE la plomberie (POST du
  // champ URL, CSRF, spinner, gestion d'erreur, reset du champ, touche Entrée) est
  // centralisée. No-op silencieux si le bloc URL n'est pas présent sur la page.
  //
  // cfg = {
  //   inputId, buttonId,        // = url_input_id / url_submit_id passés au template
  //   onSubmit(url),            // MODE DÉLÉGUÉ (préféré) : l'app traite l'URL
  //                             //   (ex. la router vers le pipeline batch commun,
  //                             //   WamaBatchImport.ingestText). Peut renvoyer une
  //                             //   Promise. Si fourni, endpoint/fieldName ignorés.
  //   endpoint,                 // MODE POST : URL d'upload de l'app (reçoit le champ)
  //   csrfToken,
  //   fieldName='media_url',    // nom du champ POST portant l'URL
  //   extraFields,              // optionnel : () => ({k:v}) champs additionnels
  //   onSuccess(data),          // MODE POST : ajout de l'item à la file (spéc. app)
  //   onEmpty,                  // optionnel : URL vide (défaut = focus input)
  //   onError(err),             // optionnel ; défaut = toast rouge
  // }
  // Retourne { submit } ou null si le bloc URL est absent.
  function initUrlImport(cfg) {
    cfg = cfg || {};
    const input = document.getElementById(cfg.inputId);
    const btn   = document.getElementById(cfg.buttonId);
    if (!input || !btn) return null;           // capacité URL non déclarée ici
    const field = cfg.fieldName || 'media_url';

    function submit() {
      const url = (input.value || '').trim();
      if (!url) {
        if (typeof cfg.onEmpty === 'function') cfg.onEmpty();
        else input.focus();
        return;
      }
      const original = btn.innerHTML;
      btn.disabled = true;
      btn.innerHTML = '<span class="spinner-border spinner-border-sm"></span>';

      // Mode délégué : l'app traite l'URL elle-même (ex. la router vers le
      // pipeline batch commun via WamaBatchImport.ingestText, réutilisant le
      // formalisme batch) au lieu du POST direct d'un champ vers un endpoint.
      if (typeof cfg.onSubmit === 'function') {
        Promise.resolve()
          .then(function () { return cfg.onSubmit(url); })
          .then(function () { input.value = ''; })
          .catch(function (err) {
            if (typeof cfg.onError === 'function') cfg.onError(err);
            else toast(err.message || "Échec de l'import de l'URL", 'error');
          })
          .finally(function () { btn.disabled = false; btn.innerHTML = original; });
        return;
      }

      const fd = new FormData();
      fd.append(field, url);
      const extra = (typeof cfg.extraFields === 'function') ? (cfg.extraFields() || {}) : {};
      Object.keys(extra).forEach(function (k) { fd.append(k, extra[k]); });
      csrfFetch(cfg.endpoint, cfg.csrfToken, { method: 'POST', body: fd })
        .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
        .then(function (res) {
          if (!res.ok || res.d.error) throw new Error(res.d.error || ('HTTP ' + (res.d.status || '')));
          input.value = '';
          if (typeof cfg.onSuccess === 'function') cfg.onSuccess(res.d);
        })
        .catch(function (err) {
          if (typeof cfg.onError === 'function') cfg.onError(err);
          else toast(err.message || "Échec du téléchargement de l'URL", 'error');
        })
        .finally(function () { btn.disabled = false; btn.innerHTML = original; });
    }

    btn.addEventListener('click', submit);
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); submit(); }
    });
    return { submit: submit };
  }

  // ── Maps statut → apparence (source UNIQUE ; recopiées par app avant 2026-07-06) ──
  // Alignées sur le tricolore CARD_DESIGN : gris=brouillon · orange=en cours · vert=fini · rouge=échec.
  const STATUS_BADGE = {
    DRAFT: 'bg-secondary', PENDING: 'bg-secondary', RUNNING: 'bg-warning text-dark',
    AWAITING_RESOURCES: 'bg-awaiting',
    SUCCESS: 'bg-success', FAILURE: 'bg-danger',
    STALE: 'bg-stale',
  };
  const STATUS_LABEL = {
    DRAFT: 'Brouillon', PENDING: 'En attente', RUNNING: 'En cours',
    AWAITING_RESOURCES: 'En attente de ressources',
    SUCCESS: 'Terminé', FAILURE: 'Échec',
    STALE: 'Périmé',
  };

  // ── Les états VIENNENT DU SERVEUR (2026-09-18) ─────────────────────────────────────────────
  // `window.WAMA_STATES` est poussé par `base.html` depuis `common/utils/state_presentation.py`
  // — la MÊME source que les gabarits et que le vocabulaire Python. Les deux maps ci-dessus
  // restent en REPLI : une page qui ne recevrait pas la charge continue d'afficher juste, au
  // lieu de n'afficher rien. (Elles ne portent PAS les alias : c'est voulu, le repli est un
  // filet, pas une seconde source.)
  function _states() { return global.WAMA_STATES || null; }

  // Jumeau client de `normalize_job_status` : traduit un état QUELCONQUE (minuscules du monde
  // Lab, vocabulaire Celery…) vers le vocabulaire commun. Sans lui, le navigateur ne sait pas
  // lire un `completed`, et chaque app réécrivait sa table — 5 copies mesurées.
  function normalizeStatus(value) {
    var s = String(value == null ? '' : value).toUpperCase();
    var srv = _states();
    return ((srv && srv.aliases) || {})[s] || s;
  }

  function statusLabel(value) {
    var s = normalizeStatus(value), srv = _states();
    return ((srv && srv.labels) || STATUS_LABEL)[s] || s;
  }

  function statusBadge(value) {
    var s = normalizeStatus(value), srv = _states();
    return ((srv && srv.badges) || STATUS_BADGE)[s] || 'bg-secondary';
  }

  // Un traitement EN VOL : parti, ou qui attend son tour en VRAM (2026-12-01) — l'ensemble que le
  // serveur déclare (`process_runs.OPEN_STATES`, poussé dans `WAMA_STATES.open`) ; repli sur le
  // même ensemble pour une page qui ne recevrait pas la charge.
  function isOpenStatus(value) {
    var s = normalizeStatus(value), srv = _states();
    // Sans la charge, ses alias (PROCESSING, STARTED) n'ont pas été traduits : ils comptent aussi.
    return ((srv && srv.open) || ['AWAITING_RESOURCES', 'RUNNING', 'PROCESSING', 'STARTED'])
      .indexOf(s) >= 0;
  }

  // L'état de l'ÉLÉMENT d'une card (`data-element-status`, 2026-10-13) : `data-status` est l'état
  // MONTRÉ, déduit de ses process — une card terminée dont un process optionnel reste à compléter
  // s'y montre « en attente ». Tout ce qui SUIT ou STOPPE une card se fie au premier.
  function elementStatus(card) {
    const data = (card && card.dataset) || {};
    return String(data.elementStatus || data.status || '').toUpperCase();
  }

  // Cette card a-t-elle un traitement EN VOL ? La décision unique des scripts d'apps (2026-12-03 :
  // quinze copies, dont celles qui cessaient de suivre une card dès qu'elle attendait sa VRAM).
  function isCardOpen(card) { return isOpenStatus(elementStatus(card)); }

  // L'état que le serveur vient de dire, posé sur la card : le montré et celui de l'élément (un
  // script n'écrivait que le premier — la card redite « en cours » se relisait dans son ancien état).
  function setCardStatus(card, status) {
    if (!card || !status) return;
    card.dataset.status = status;
    card.dataset.elementStatus = status;
  }

  // ── Le bloc « statut + progression » d'un élément rendu en JS (2026-11-06) ──────────────────
  // La forme de `common/_card_progress.html` (badge, barre, %, ETA) pour ce que le serveur ne rend
  // pas en gabarit. EXTRAIT du chat de l'assistant (sa ligne de suivi d'un job, 2026-10-20) au
  // 2ᵉ lecteur : la card d'une installation dans le model manager. `job` est la ligne de suivi
  // commune (`tool_api.job_progress`) : `status`, `progress`, `terminal`, `ok`,
  // `estimated_seconds`. L'ETA est celle de `WamaEta` (débit observé), sous la clé `etaId`.
  // Le libellé et la couleur d'un état sont lus sur `WamaApp` à l'appel (`statusLabel`,
  // `statusBadge`) — ceux du serveur. Rend le pourcentage peint.
  function progressBlockHtml(nameClass) {
    return '<div class="d-flex align-items-center gap-2 small">' +
      '<span class="badge status-badge"></span>' +
      '<span class="' + (nameClass || 'wama-progress-name') + ' text-truncate"></span>' +
      '<small class="ms-auto progress-text"></small></div>' +
      '<div class="wama-progress-track mt-1"><div class="wama-progress-fill"></div></div>' +
      '<span class="wama-eta d-block small"></span>';
  }

  function paintProgress(host, job, etaId) {
    var app = global.WamaApp || {};
    var pct = job.terminal && job.ok ? 100 : Math.max(0, Math.min(100, job.progress || 0));
    var badge = host.querySelector('.status-badge');
    badge.className = 'badge status-badge ' + (app.statusBadge ? app.statusBadge(job.status)
                                                                : 'bg-secondary');
    badge.textContent = app.statusLabel ? app.statusLabel(job.status) : job.status;
    host.querySelector('.progress-text').textContent = pct + '%';
    var fill = host.querySelector('.wama-progress-fill');
    fill.style.width = pct + '%';
    fill.classList.toggle('active', job.status === 'RUNNING');
    fill.classList.toggle('is-frozen', job.status === 'FAILURE');
    var eta = host.querySelector('.wama-eta');
    if (global.WamaEta && eta && etaId) {
      var est = global.WamaEta.update(etaId, { progress: pct, status: job.status,
                                               seedSeconds: job.estimated_seconds });
      global.WamaEta.render(eta, est);
      if (job.terminal) global.WamaEta.reset(etaId);
    }
    return pct;
  }

  // ── Réception « Envoyer vers app » du filemanager (source UNIQUE) ────────────────
  // Le filemanager émet `wama:fileimported` avec {app, ...} après avoir créé l'item dans
  // l'app cible. Chaque app recopiait le MÊME listener de 3 lignes dans son propre JS
  // (7 copies avant 2026-07-30, 3 apps oubliées au passage). L'app courante est connue
  // globalement (`window.WAMA_CURRENT_APP`, posé par base.html depuis APP_CATALOG) :
  // le listener est donc générique et vaut pour toutes les apps, présentes et futures.
  // Une app qui sait intégrer l'item SANS recharger (le reader insère la card) pose
  // `detail.handled = true` dans son propre listener ; le repli générique s'efface alors.
  // Le report d'un tick est ce qui rend l'échappatoire possible : sans lui, ce listener —
  // enregistré en premier puisque cette brique est chargée avant le JS d'app — rechargerait
  // la page avant même que le listener de l'app ait pu s'exprimer.
  document.addEventListener('wama:fileimported', function (e) {
    const detail = e && e.detail;
    if (!detail || detail.app !== global.WAMA_CURRENT_APP) return;
    setTimeout(function () { if (!detail.handled) global.location.reload(); }, 0);
  });

  // ── Le DOMAINE retenu d'une app (2026-11-01, ROUTE §11 #42 ③) ────────────────────────
  // La page d'une app à plusieurs domaines s'ouvre sur celui qu'on a choisi la dernière fois
  // (`WamaModes.domainTabs`) — ou sur celui qui vient de RECEVOIR un fichier envoyé d'ailleurs
  // (« Envoyer vers », `WamaSendTo`) : un son envoyé à l'enhancer s'y retrouve sous l'onglet
  // Audio. La clé vit ICI, une fois, parce que les deux briques la lisent et que seule celle-ci
  // est chargée sur toutes les pages.
  // Depuis le 2026-11-12 le domaine se retient PAR COMPTE, côté serveur (`navigation.page_domain`) :
  // il vivait dans le `localStorage`, donc par navigateur. Ce geste le dit au serveur — la page
  // de l'app s'ouvrira dessus.
  /** Le domaine que le SOCLE a choisi pour la page (`_page_domain.html`) : `{app, domain}`, ou
   *  null sur une page sans domaine. La seule lecture de cette marque — la bascule des volets
   *  (`wama-modes.js`) et la Console (`console.js`) la prennent ici. */
  function pageDomain() {
    var el = document.querySelector('[data-wama-page-domain]');
    return el ? { app: el.dataset.app, domain: el.dataset.wamaPageDomain } : null;
  }

  function rememberDomain(app, domain) {
    if (!app || !domain) return Promise.resolve(false);
    var body = 'app=' + encodeURIComponent(app) + '&domain=' + encodeURIComponent(domain);
    var headers = csrfHeaders(csrfToken(), { 'Content-Type': 'application/x-www-form-urlencoded' });
    // `keepalive` : l'envoi d'un fichier recharge la page aussitôt après.
    return fetch('/common/api/page-domain/', { method: 'POST', headers: headers, body: body,
                                             keepalive: true })
      .then(function (r) { return r.ok; })
      .catch(function () { return false; });
  }

  // ── Lecture exclusive globale (source UNIQUE ; fix transcriber edit.js porté 2026-08-04) ──
  // Démarrer un média met en pause tous les autres <audio>/<video> de la page (cards
  // avatarizer, aperçus du volet droit…). 'play' ne bulle pas → phase de capture.
  // Les players WamaAudioPlayer (Audio() HORS DOM : leurs événements n'atteignent jamais
  // ce listener) gèrent leur exclusivité interne et appellent pauseDomMedia() en retour —
  // les deux mondes se coupent mutuellement.
  // Échappatoire : data-wama-multiplay sur le média ou un ancêtre (lecture simultanée voulue).
  function pauseDomMedia(except) {
    document.querySelectorAll('audio, video').forEach(function (m) {
      if (m === except || m.paused) return;
      if (m.closest && m.closest('[data-wama-multiplay]')) return;
      try { m.pause(); } catch (_) {}
    });
  }
  // ── Exclusivité INTER-ONGLETS (BroadcastChannel) ───────────────────────────
  // L'exclusivité ci-dessus est locale à UNE page. Deux onglets WAMA s'ignorent :
  // vocaliser depuis l'AI-Assistant (accueil) puis lancer un aperçu dans un autre
  // onglet superposait les deux sons. On diffuse donc « je prends la parole » ;
  // les autres onglets se taisent. Aucun état partagé, aucun verrou : un message,
  // et seul l'émetteur continue. Pas de boucle possible — on n'émet que sur `play`,
  // et faire taire n'émet rien.
  // data-wama-multiplay garde sa sémantique : ces médias ne RÉCLAMENT pas le canal
  // (le cam_analyzer joue 4 caméras de front, il n'a pas à faire taire les autres).
  var mediaChannel = null;
  try {
    if (typeof BroadcastChannel !== 'undefined') mediaChannel = new BroadcastChannel('wama-media');
  } catch (_) { mediaChannel = null; }   // navigateur ancien / contexte restreint → dégradation locale
  var TAB_ID = Math.random().toString(36).slice(2) + Date.now().toString(36);

  function claimAudioChannel() {
    if (!mediaChannel) return;
    try { mediaChannel.postMessage({ t: 'play', tab: TAB_ID }); } catch (_) {}
  }
  function silenceLocal() {
    pauseDomMedia(null);
    if (global.WamaAudioPlayer) WamaAudioPlayer.pauseAll();
    stopSpeech();
  }

  // ── « Un son joue-t-il ? » — la question INVERSE de « faire taire » (2026-10-06) ──────────
  // Les mêmes sources que `silenceLocal`, interrogées au lieu d'être coupées : médias du DOM
  // (non muets), players hors DOM, voix de synthèse, et voix de l'assistant — avatar compris,
  // qui parle par TalkingHead et non par `Speech`. Sert le son des notifications, qui SE TAIT
  // pendant une lecture (décision de Fabien : ne rien couper, ne rien superposer).
  function isAudioPlaying() {
    let playing = false;
    document.querySelectorAll('audio, video').forEach(function (m) {
      if (!m.paused && !m.ended && !m.muted && m.volume > 0) playing = true;
    });
    if (playing) return true;
    const player = global.WamaAudioPlayer;
    if (player && player.isPlaying && player.isPlaying()) return true;
    if (speechAudio && !speechAudio.paused) return true;
    const voice = global.WamaAssistantVoice;
    return !!(voice && voice.isSpeaking && voice.isSpeaking());
  }

  // La même question aux AUTRES onglets, par le même canal : on demande (`ask`), un onglet qui
  // joue répond (`busy`) ; sans réponse dans le délai, personne ne joue. Toujours ni état
  // partagé ni verrou — deux messages, et un onglet fermé ne bloque rien.
  const ASK_WAIT_MS = 250;
  const pendingAsks = {};

  function askOthersPlaying(callback) {
    if (!mediaChannel) { callback(false); return; }
    const id = TAB_ID + ':' + Date.now();
    let busy = false;
    pendingAsks[id] = function () { busy = true; };
    try { mediaChannel.postMessage({ t: 'ask', tab: TAB_ID, id: id }); } catch (_) {}
    setTimeout(function () { delete pendingAsks[id]; callback(busy); }, ASK_WAIT_MS);
  }

  function onMediaMessage(d) {
    if (!d || d.tab === TAB_ID) return;
    if (d.t === 'ask') {
      if (isAudioPlaying()) {
        try { mediaChannel.postMessage({ t: 'busy', tab: TAB_ID, id: d.id }); } catch (_) {}
      }
      return;
    }
    if (d.t === 'busy') {
      if (pendingAsks[d.id]) pendingAsks[d.id]();
      return;
    }
    if (d.t === 'play') silenceLocal();
  }

  if (mediaChannel) {
    mediaChannel.onmessage = function (e) { onMediaMessage(e && e.data); };
  }

  document.addEventListener('play', function (e) {
    const playing = e.target;
    if (playing.closest && playing.closest('[data-wama-multiplay]')) return;
    pauseDomMedia(playing);
    if (global.WamaAudioPlayer) WamaAudioPlayer.pauseAll();
    stopSpeech();   // la voix de synthèse est un média comme un autre : elle se fait couper
    claimAudioChannel();
  }, true);

  // ── Vocalisation (TTS) : canal de parole UNIQUE pour toute la plateforme ────
  // L'exclusivité ci-dessus ne suffit pas pour la parole, et ce n'est PAS un
  // problème de lecture mais de REQUÊTE. Entre le clic sur 🔊 et l'arrivée de
  // l'audio il s'écoule un temps NON BORNÉ (au 1er appel, le modèle se charge).
  // N clics = N requêtes en vol dont les réponses reviennent ensemble : couper la
  // lecture au début de la fonction ne sert à rien, il n'y a encore rien à couper.
  // D'où un jeton de génération : une réponse issue d'une génération périmée est
  // JETÉE sans être jouée, et la requête en vol est abandonnée.
  // Constaté sur l'AI-Assistant (clics répétés pendant le chargement de Kokoro).
  let speechGen = 0;         // génération courante
  let speechAudio = null;    // lecture en cours (Audio() hors DOM)
  let speechAbort = null;    // requête en vol
  let speechUrl = null;      // ObjectURL à révoquer

  function stopSpeechPlayback() {
    if (speechAudio) { try { speechAudio.pause(); } catch (_) {} speechAudio = null; }
    if (speechUrl) { try { URL.revokeObjectURL(speechUrl); } catch (_) {} speechUrl = null; }
  }

  // ── La voix AU FIL DE L'EAU (2026-10-28) ────────────────────────────────────────────────
  // Le service rend du PCM 16 bits à mesure qu'il le calcule (`/tts/stream`) : le premier son
  // part en ~0,15 s au lieu d'attendre la phrase entière. Un `Audio` ne sait pas jouer un flux
  // PCM ; WebAudio, si. Le lecteur ci-dessous a la FORME d'un `Audio` — `pause()`, `paused`,
  // `ended`, événements `ended`/`error`/`pause` — : le canal (`play`, `stop`, `isSpeaking`) et ses
  // consommateurs le traitent comme tel, rien d'autre n'a à l'apprendre.
  // Il lit sa réponse DÈS sa création (`received` se résout au dernier octet) et ne JOUE qu'à
  // `start()` : la demande de la phrase suivante attend la fin de la RÉCEPTION, pas de la lecture
  // — le service ne calcule qu'une phrase à la fois, la lecture enchaîne sans trou.
  // UN contexte WebAudio pour la page : la voix en flux et les sons de notification (`playChime`)
  // le partagent — le premier geste qui l'ouvre (`unlockChime`) vaut pour les deux.
  let pageAudio = null;
  function audioContext() {
    const Ctx = global.AudioContext || global.webkitAudioContext;
    if (!Ctx) return null;
    if (!pageAudio || pageAudio.state === 'closed') {
      try { pageAudio = new Ctx(); } catch (e) { return null; }
    }
    if (pageAudio.state === 'suspended' && pageAudio.resume) pageAudio.resume().catch(function () {});
    return pageAudio;
  }

  /** Peut-on jouer une voix en flux ici ? (WebAudio + corps de réponse lisible) */
  function canStreamSpeech() {
    return !!((global.AudioContext || global.webkitAudioContext) && global.ReadableStream
              && global.Response && 'body' in global.Response.prototype);
  }

  /** Lit une réponse PCM 16 bits mono little-endian au fil de l'eau : `onChunk(ArrayBuffer)` reçoit
   *  des blocs d'échantillons ENTIERS (le réseau, lui, coupe n'importe où : l'octet impair d'un bloc
   *  passe au suivant). Rend `{done, cancel}` — `done` se résout à la fin, rejette sur une coupure.
   *  Partagée par le lecteur ci-dessous et par l'avatar (`WamaAvatar.streamPlayer`). */
  function readPcm16(response, onChunk) {
    const reader = response.body.getReader();
    let carry = null;
    const done = (function pump() {
      return reader.read().then(function (r) {
        if (r.done) return;
        let bytes = r.value;
        if (carry !== null) {
          const joined = new Uint8Array(bytes.length + 1);
          joined[0] = carry; joined.set(bytes, 1); bytes = joined; carry = null;
        }
        if (bytes.length % 2) { carry = bytes[bytes.length - 1]; bytes = bytes.subarray(0, bytes.length - 1); }
        if (bytes.length) onChunk(bytes.slice().buffer);   // copie alignée, à l'offset 0
        return pump();
      });
    })();
    return { done: done, cancel: function () { try { reader.cancel(); } catch (_) {} } };
  }

  /** Un WAV standard (PCM 16 bits, `rate` Hz, mono ou `channels` entrelacés) autour de `pcm` (ArrayBuffer ou vue) — l'écriture
   *  commune de la dictée (`wama-assistant-listen.js`) et de la voix gardée d'une page à l'autre
   *  (`wama-assistant-voice.js`). Rend un ArrayBuffer. */
  function wavBytes(pcm, rate, channels) {
    const data = pcm instanceof ArrayBuffer ? new Uint8Array(pcm)
      : new Uint8Array(pcm.buffer, pcm.byteOffset, pcm.byteLength);
    const wide = channels || 1;
    const buffer = new ArrayBuffer(44 + data.length);
    const view = new DataView(buffer);
    const text = function (at, s) { for (let i = 0; i < s.length; i++) view.setUint8(at + i, s.charCodeAt(i)); };
    text(0, 'RIFF'); view.setUint32(4, 36 + data.length, true); text(8, 'WAVE');
    text(12, 'fmt '); view.setUint32(16, 16, true); view.setUint16(20, 1, true);
    view.setUint16(22, wide, true); view.setUint32(24, rate, true); view.setUint32(28, rate * 2 * wide, true);
    view.setUint16(32, 2 * wide, true); view.setUint16(34, 16, true);
    text(36, 'data'); view.setUint32(40, data.length, true);
    new Uint8Array(buffer, 44).set(data);
    return buffer;
  }

  function pcmStreamPlayer(response, rate) {
    const listeners = { ended: [], error: [], pause: [] };
    const fire = function (type) { (listeners[type] || []).forEach(function (fn) { try { fn(); } catch (_) {} }); };
    const pending = [];          // morceaux reçus avant `start()`
    let ctx = null, gain = null, at = 0, live = [], started = false, finished = false;
    // Ce qui a été ENTENDU (`currentTime`, la forme d'un `Audio` — revérification du 2026-12-06) :
    // le temps écoulé depuis le départ, moins les TROUS (un morceau arrivé en retard), borné à ce qui
    // a été programmé. La voix de l'assistant y lit où reprendre une phrase coupée.
    let startAt = 0, holes = 0, scheduled = 0;
    const player = {
      paused: false, ended: false,
      get currentTime() {
        if (!started || !ctx) return 0;
        return Math.max(0, Math.min(scheduled, ctx.currentTime - startAt - holes));
      },
      addEventListener: function (type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
      start: function () {
        ctx = audioContext();
        if (!ctx) { player.ended = true; fire('error'); return; }
        gain = ctx.createGain();
        gain.connect(ctx.destination);
        at = ctx.currentTime + 0.03;
        startAt = at;
        started = true;
        pending.splice(0).forEach(schedule);
        maybeEnd();
      },
      pause: function () {
        if (player.paused || player.ended) return;
        player.paused = true;
        live.forEach(function (s) { try { s.stop(); } catch (_) {} });
        live = [];
        if (gain) { try { gain.disconnect(); } catch (_) {} }
        reading.cancel();
        fire('pause');
      },
    };
    function schedule(samples) {
      if (player.paused) return;
      const buffer = ctx.createBuffer(1, samples.length, rate);
      buffer.getChannelData(0).set(samples);
      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.connect(gain);
      // Un morceau arrivé en retard part tout de suite : un trou plutôt qu'un chevauchement.
      if (at < ctx.currentTime) { holes += ctx.currentTime - at; at = ctx.currentTime; }
      source.start(at);
      at += buffer.duration;
      scheduled += buffer.duration;
      live.push(source);
      source.onended = function () {
        live = live.filter(function (s) { return s !== source; });
        maybeEnd();
      };
    }
    function maybeEnd() {
      if (started && finished && !live.length && !pending.length && !player.paused && !player.ended) {
        player.ended = true;
        fire('ended');
      }
    }
    function decode(buffer) {
      const view = new DataView(buffer);
      const out = new Float32Array(buffer.byteLength / 2);
      for (let i = 0; i < out.length; i++) out[i] = view.getInt16(2 * i, true) / 32768;
      return out;
    }
    const reading = readPcm16(response, function (buffer) {
      const samples = decode(buffer);
      if (started) schedule(samples); else pending.push(samples);
    });
    player.received = reading.done.then(function () { finished = true; maybeEnd(); }, function () {
      finished = true;
      if (!player.paused && !player.ended) { player.ended = true; fire('error'); }
    });
    return player;
  }
  function stopSpeech() {
    stopSpeechPlayback();
    if (speechAbort) { try { speechAbort.abort(); } catch (_) {} speechAbort = null; }
  }

  const Speech = {
    /** Réserve le canal de parole et renvoie un jeton de tour.
     *  Coupe la vocalisation en cours ET invalide toute requête antérieure.
     *    const turn = WamaApp.Speech.claim();
     *    const r = await fetch(url, { signal: turn.signal, ... });
     *    turn.play(blob);            // ne joue QUE si ce tour est encore le dernier
     *  `turn.valid()` se teste après CHAQUE await si du travail s'intercale. */
    claim: function () {
      stopSpeech();
      const gen = ++speechGen;
      speechAbort = (typeof AbortController !== 'undefined') ? new AbortController() : null;
      return {
        signal: speechAbort ? speechAbort.signal : undefined,
        valid: function () { return gen === speechGen; },
        play: function (src) { return gen === speechGen ? Speech.play(src) : null; },
      };
    },

    /** Un lecteur de voix EN FLUX sur une réponse PCM 16 bits (`/tts/stream`) — il lit tout de
     *  suite, ne joue qu'à `play(lecteur)`. `received` se résout à la fin de la réception. */
    stream: pcmStreamPlayer,
    canStream: canStreamSpeech,
    readPcm16: readPcm16,
    wavBytes: wavBytes,
    /** Le CONTRAT d'une réponse de voix en flux (`common/tts/streaming`, 2026-12-01) : sa fréquence
     *  de LECTURE si c'est du PCM 16 bits (`audio/L16`, en-tête `X-Sample-Rate`), 0 sinon — lu ici
     *  pour toute surface (la voix de l'assistant, « Écouter » d'une card). */
    streamRate: function (response) {
      const type = (response && response.ok && response.headers
                    && response.headers.get('Content-Type')) || '';
      if (type.indexOf('audio/L16') !== 0) return 0;
      return parseInt(response.headers.get('X-Sample-Rate'), 10) || 24000;
    },

    /** Joue un Blob (ou une URL, ou un lecteur EN FLUX de `stream`) sur le canal de parole, en
     *  coupant le reste de la page. Renvoie l'Audio (ou le lecteur), ou null si la source est vide. */
    play: function (src) {
      if (!src) return null;
      stopSpeechPlayback();
      if (typeof src.start === 'function') {
        pauseDomMedia(null);
        if (global.WamaAudioPlayer) WamaAudioPlayer.pauseAll();
        claimAudioChannel();
        speechAudio = src;
        const finish = function () { if (speechAudio === src) speechAudio = null; };
        src.addEventListener('ended', finish);
        src.addEventListener('error', finish);
        src.start();
        return src;
      }
      let url = src;
      if (typeof Blob !== 'undefined' && src instanceof Blob) {
        url = URL.createObjectURL(src);
        speechUrl = url;
      }
      pauseDomMedia(null);
      if (global.WamaAudioPlayer) WamaAudioPlayer.pauseAll();
      claimAudioChannel();          // la voix fait taire les AUTRES onglets aussi
      const a = new Audio(url);
      speechAudio = a;
      const done = function () { if (speechAudio === a) stopSpeechPlayback(); };
      a.addEventListener('ended', done);
      a.addEventListener('error', done);
      const p = a.play();
      // Lecture refusée (aucun geste sur la page, 2026-12-05) : elle ne finira jamais, donc elle le
      // DIT — `error` —, sinon le tour de l'assistant attendait sa fin pour toujours (⏹ figé). Un
      // `AbortError` est notre propre arrêt (pause avant le début) : rien à signaler. ⚠ Vaut pour
      // l'élément Audio seul : le lecteur EN FLUX (`pcmStreamPlayer`) sur un contexte audio
      // suspendu ne le dit pas encore — la reprise d'une page à l'autre attend donc le son permis
      // (`wama-assistant-voice.js`, `whenSoundAllowed`) avant de jouer.
      if (p && p.catch) p.catch(function (e) {
        if (e && e.name === 'NotAllowedError' && speechAudio === a) a.dispatchEvent(new Event('error'));
      });
      return a;
    },

    stop: stopSpeech,
    isSpeaking: function () { return !!(speechAudio && !speechAudio.paused); },
  };

  // ── Onglet ciblé par l'ancre (#about-pane, #help-pane…) ─────────────────────
  // Les routes /about/ et /help/ des apps REDIRIGENT vers l'index ancré sur l'onglet
  // (brique AppAboutView/AppHelpView, common/views.py) : au chargement, on active
  // l'onglet Bootstrap dont le pane porte l'id de l'ancre. Générique — vaut pour tout
  // pane du gabarit, extra_tab_panes compris. Et quand l'ancre CHANGE sur la page déjà ouverte
  // (l'assistant ouvre l'onglet « Aide » de la page où l'on est, `open_page`, 2026-12-16) ; l'ancre
  // qui a servi est retirée de l'adresse, pour qu'une seconde demande du même onglet la refasse.
  function showPaneOfHash() {
    const id = (location.hash || '').slice(1);
    if (!id) return;
    const pane = document.getElementById(id);
    if (!pane || !pane.classList.contains('tab-pane')) return;
    const btn = document.querySelector('button[data-bs-target="#' + id + '"]');
    if (btn && global.bootstrap && bootstrap.Tab) bootstrap.Tab.getOrCreateInstance(btn).show();
    if (global.history && history.replaceState) {
      history.replaceState(history.state, '', location.pathname + location.search);
    }
  }
  document.addEventListener('DOMContentLoaded', showPaneOfHash);
  if (global.addEventListener) global.addEventListener('hashchange', showPaneOfHash);

  // ── À propos : modèles de l'app et leurs publications (2026-10-10) ──────────────
  // Le fragment (`common/_about_models.html`) se charge UNE fois, à la première ouverture de
  // l'onglet : le rendu de chaque page d'app n'interroge pas le catalogue pour un onglet caché.
  // Une réponse en erreur (route pas encore chargée par le serveur) laisse l'onglet tel quel.
  function loadAboutModels(holder) {
    if (!holder || holder.dataset.loaded) return;
    holder.dataset.loaded = '1';
    fetch(holder.dataset.aboutModels, { credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.text() : ''; })
      .then(function (html) {
        if (!html) return;
        holder.innerHTML = html;
        // « Écouter » DÉCLARÉ par le fragment (`data-wama-listen`, l'aide et l'« À propos »).
        const voice = global.WamaAssistantVoice;
        if (voice && voice.bindDeclaredListening) voice.bindDeclaredListening(holder);
      })
      .catch(function () {});
  }
  document.addEventListener('shown.bs.tab', function (event) {
    const target = event.target && event.target.getAttribute('data-bs-target');
    if (!target) return;
    const pane = document.querySelector(target);
    if (pane) loadAboutModels(pane.querySelector('[data-about-models]'));
  });

  // ── Un menu déroulant OUVERT se montre ENTIER (2026-11-29) ─────────────────────
  // Popper retourne un menu qui manque de place d'un côté, pas celui qui n'en a d'AUCUN : le ⬇
  // d'une card mère (archive, contenus au choix, fichier unique) s'ouvrait alors vers le bas et ses
  // dernières lignes sortaient de la zone qui défile (scénario `common.lot.output_menu`, rouge
  // depuis l'ajout des contenus au choix le 2026-11-27). Les conteneurs défilent juste assez pour le
  // montrer, comme un menu natif ; un menu déjà visible entier ne fait rien bouger (`nearest`).
  // Une image de rendu d'abord : Popper place le menu APRÈS l'événement `shown`.
  document.addEventListener('shown.bs.dropdown', function (event) {
    const toggle = event.target;
    const menu = toggle && toggle.parentElement && toggle.parentElement.querySelector('.dropdown-menu.show');
    if (!menu || typeof menu.scrollIntoView !== 'function') return;
    requestAnimationFrame(function () {
      if (menu.classList.contains('show')) menu.scrollIntoView({ block: 'nearest' });
    });
  });

  // ── Fichiers SERVEUR → File(s) du formulaire ──────────────────────────────────
  // Le geste commun de MediaPicker, du drag depuis l'explorateur et de tout canal à venir :
  // matérialiser un chemin serveur (temp utilisateur, MONTAGE) en `File`, puis le poser dans
  // l'`<input type=file>` de la card et déclencher son `change` — c'est l'app qui fait le
  // reste, par le handler qu'elle a déjà.
  //
  // GLOBAL PAR NÉCESSITÉ (2026-09-05, MEDIA_STORAGE_TIERING §8.6 D5) : l'explorateur est un
  // volet de base.html présent sur TOUTES les pages, donc son consommateur doit l'être aussi.
  // Une 1ʳᵉ version vivait dans wama-import.js — que seules les apps GÉNÉRÉES chargent
  // (`_app_scripts.html`, mesuré : 0 des 10 apps en place) — donc introuvable là où le drag
  // a lieu. Avant cette brique : un 3ᵉ canal d'événement (`filemanager:filedrop`) que chaque
  // app devait écouter, imager ne l'écoutait pas (drag muet), avatarizer re-téléchargeait
  // depuis /media/ (donc jamais un fichier de montage, servi ailleurs).
  function filesFromServerPaths(entries) {
    const mediaUrl = global.MEDIA_URL || '/media/';
    function urlOf(path) {
      const m = /^mounts\/(\d+)\/(.*)$/.exec(path || '');
      if (m) return '/filemanager/api/mounts/' + m[1] + '/serve/' + encodeURI(m[2]);
      return mediaUrl + encodeURI(path || '');
    }
    return Promise.all((entries || []).map(function (e) {
      return fetch(urlOf(e.path)).then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status + ' — ' + (e.name || e.path));
        return resp.blob();
      }).then(function (blob) {
        const name = e.name || String(e.path || '').split('/').pop() || 'fichier';
        return new File([blob], name, { type: blob.type || e.mime || '' });
      }).catch(function (err) {
        toast('Lecture impossible : ' + err.message, 'error');
        return null;
      });
    })).then(function (files) { return files.filter(Boolean); });
  }

  /** Ce qu'un port peut TENIR de `items` (`{name}`) : tout s'il est `multiple` — le port principal
   *  d'une card, qui en fera un lot —, sinon le premier, et les autres NOMMÉS à l'écran : un port
   *  qui écarte un fichier le dit (2026-11-03). La seule décision de ce genre, pour tout ce qui
   *  pose quelque chose dans un port. */
  function keptByPort(input, items) {
    if (input.multiple || items.length < 2) return items;
    toast('Ce port ne prend qu’un fichier — « ' + items[0].name + ' » est gardé, écartés : '
          + items.slice(1).map(function (i) { return i.name; }).join(', '), 'warning');
    return items.slice(0, 1);
  }

  /** Pose des File dans un input et déclenche son `change`. Rend false si le navigateur n'a pas
   *  DataTransfer. */
  function injectFiles(input, files) {
    if (!input || !files || !files.length) return false;
    try {
      const dt = new DataTransfer();
      keptByPort(input, Array.prototype.slice.call(files)).forEach(function (f) { dt.items.add(f); });
      input.files = dt.files;
    } catch (e) {
      return false;
    }
    input.dispatchEvent(new Event('change', { bubbles: true }));
    return true;
  }

  // ── DÉSIGNATIONS : un fichier déjà dans WAMA, POINTÉ au lieu d'être re-téléversé ──────
  // (2026-09-28, `media_paths.received_inputs`). Un `<input type=file>` ne peut pas porter un
  // chemin : la désignation vit sur l'input (`data-designated-path`), et le formulaire de
  // création la poste sous `<champ>__designated` par `appendInput`. Un fichier choisi ensuite
  // dans l'input la remplace (le `change` natif efface la désignation, cf. plus bas).
  const DESIGNATION_SUFFIX = '__designated';
  // Miroir de `media_paths.KEEP_RAG_SUFFIX` : « garder aussi dans mon RAG » sur un port de contexte.
  const KEEP_RAG_SUFFIX = '__keep_rag';

  /** Pose une désignation (`{designation, name}`) — ou PLUSIEURS, une liste (2026-11-03 : un dépôt
   *  de N fichiers de l'arbre sur le port principal, qui en fera un lot) — dans un input de port,
   *  puis UN `change`. Ce que le port tient : `keptByPort`. */
  function designateInto(input, items) {
    const list = (Array.isArray(items) ? items : [items]).filter(function (i) { return i && i.designation; })
      .map(function (i) { return { path: i.designation, name: i.name || i.designation.split('/').pop() }; });
    if (!input || !list.length) return false;
    const held = keptByPort(input, list);
    try { input.value = ''; } catch (e) { /* input en lecture seule : sans effet */ }
    clearDesignation(input);
    input.dataset.designatedPath = held[0].path;
    input.dataset.designatedName = held[0].name;
    if (held.length > 1) input.dataset.designatedRest = JSON.stringify(held.slice(1));
    input.dispatchEvent(new CustomEvent('change', { bubbles: true, detail: { designated: true } }));
    return true;
  }

  /** La (première) désignation d'un input, ou null. */
  function designationOf(input) {
    return (input && input.dataset && input.dataset.designatedPath)
      ? { path: input.dataset.designatedPath, name: input.dataset.designatedName || '' } : null;
  }

  /** TOUTES les désignations d'un input : `[{path, name}]`, vide s'il n'en porte aucune. */
  function designationsOf(input) {
    const first = designationOf(input);
    if (!first) return [];
    return [first].concat(input.dataset.designatedRest ? JSON.parse(input.dataset.designatedRest) : []);
  }

  function clearDesignation(input) {
    if (!input || !input.dataset) return;
    delete input.dataset.designatedPath;
    delete input.dataset.designatedName;
    delete input.dataset.designatedRest;
  }

  /** Ce qu'un port TIENT, une entrée par futur élément : ses fichiers, ou ses désignations sous la
   *  forme que `appendFile` poste (`{designation, name}`). La seule lecture du contenu d'un port. */
  function inputEntries(input) {
    const pointed = designationsOf(input);
    if (pointed.length) {
      return pointed.map(function (d) { return { designation: d.path, name: d.name }; });
    }
    return (input && input.files) ? Array.prototype.slice.call(input.files) : [];
  }

  /** Ajoute au FormData un fichier OU un pseudo-fichier désigné (`{designation}`, celui que
   *  `WamaImport` remet à `afterAttach`), sous `field`. Pour une app qui GARDE l'objet reçu
   *  plutôt que de relire l'input (avatarizer). Rend true si quelque chose a été posé. */
  function appendFile(fd, field, f) {
    if (!f) return false;
    if (typeof f.designation === 'string' && f.designation) {
      fd.append(field + DESIGNATION_SUFFIX, f.designation);
    } else {
      fd.append(field, f);
    }
    return true;
  }

  /** Ajoute au FormData le fichier de l'input OU sa désignation, sous `field`. Rend true si
   *  quelque chose a été posé. Le geste des formulaires de création des apps « attache ». */
  function appendInput(fd, input, field) {
    const d = designationOf(input);
    if (d) return appendFile(fd, field, { designation: d.path });
    return appendFile(fd, field, input && input.files && input.files[0]);
  }

  // Un fichier CHOISI dans l'input (sélecteur, dépôt) remplace une désignation antérieure : un
  // `change` natif (sans `detail.designated`) l'efface. Phase de capture : avant les écouteurs
  // de l'app, qui lisent donc l'état juste.
  document.addEventListener('change', function (e) {
    const t = e.target;
    if (t && t.type === 'file' && !(e.detail && e.detail.designated) && t.files && t.files.length) {
      clearDesignation(t);
    }
  }, true);

  /** La tuile MÉDIATHÈQUE d'une card : l'asset choisi est DÉSIGNÉ par la voie d'import de la
   *  card (`WamaImport`, qui connaît son mode crée/attache) — aucun téléchargement. Repli, pour
   *  une page sans cette voie : l'ancien geste (fichier matérialisé puis injecté). */
  function pickFromLibrary(opts) {
    opts = opts || {};
    if (typeof global.MediaPicker === 'undefined') {
      toast('Médiathèque indisponible sur cette page (media-picker.js non chargé).', 'error');
      return;
    }
    const input = document.getElementById(opts.fileInputId);
    // `onPick` = une DÉSIGNATION : la fenêtre montre les trois provenances (miens, partagés,
    // système) ; `prefer` = l'onglet d'ouverture (ex. `avatar` dans la catégorie `image`).
    global.MediaPicker.open({
      type: opts.type || 'all',
      prefer: opts.prefer,
      onPick: function (asset) {
        const imp = global.WamaImport && global.WamaImport.forElement
          && global.WamaImport.forElement(opts.fileInputId);
        const item = { path: asset.path, name: (asset.path || '').split('/').pop(),
                       type: asset.mime_type || '' };
        if (imp && imp.handleDesignations && asset.path) { imp.handleDesignations([item]); return; }
        // Un port qu'aucune voie d'import ne porte (port SECONDAIRE de la card v4, référence)
        // le DÉCLARE (`designate`) : l'asset y est pointé, et le formulaire de l'app le poste
        // par `appendInput` (2026-09-29). Sans cette déclaration, l'ancien geste ci-dessous.
        if (opts.designate && input && asset.path) {
          designateInto(input, { designation: asset.path, name: item.name });
          return;
        }
        filesFromServerPaths([{ path: asset.path, name: item.name, mime: item.type }])
          .then(function (files) { if (files.length) injectFiles(input, files); });
      },
    });
  }

  /** Identifiants d'une réponse d'ajout — scalaire à la racine (`id`, `job_id`, `pk`), objet sous
   *  `media` (anonymizer, un fichier) ou LISTE (`ids`, `created`, `added`, `items` : reader,
   *  anonymizer N fichiers). Les vues n'ont jamais eu de contrat commun ; la lecture TOLÉRANTE vivait
   *  dans `WamaImport` (2026-08-22, 2026-09-05) et passe ici le 2026-11-25 : « Ajouter à la file »
   *  envoie désormais ce qu'un dépôt envoyait, vers les mêmes vues (décision « geste explicite »). */
  function responseIds(data) {
    if (!data || typeof data !== 'object') return [];
    const one = function (d) {
      const v = (d.job_id != null) ? d.job_id : (d.id != null) ? d.id : (d.pk != null) ? d.pk : null;
      return (v === null || v === '') ? null : v;
    };
    const root = one(data);
    if (root != null) return [root];
    if (data.media && typeof data.media === 'object' && !Array.isArray(data.media)) {
      const single = one(data.media);
      if (single != null) return [single];
    }
    const list = data.ids || data.created || data.added || data.items;
    if (!Array.isArray(list)) return [];
    return list.map(function (x) { return (x && typeof x === 'object') ? one(x) : x; })
               .filter(function (v) { return v != null && v !== ''; });
  }

  /** POST d'un formulaire AVEC la progression d'envoi (`XMLHttpRequest.upload` : `fetch` ne l'expose
   *  pas) — rend la même forme que `fetch` (`ok`, `status`, `statusText`, `json()`). Écrit pour
   *  `WamaImport` (2026-09-07, une vidéo de 800 Mo restait muette jusqu'au rechargement), partagé
   *  avec « Ajouter à la file » le 2026-11-25. */
  function postWithProgress(url, fd, token, onProgress) {
    return new Promise(function (resolve, reject) {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', url);
      xhr.setRequestHeader('X-CSRFToken', token);
      xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
      xhr.upload.addEventListener('progress', function (e) {
        if (e.lengthComputable && onProgress) onProgress(e.loaded, e.total);
      });
      xhr.onload = function () {
        resolve({
          ok: xhr.status >= 200 && xhr.status < 300, status: xhr.status, statusText: xhr.statusText,
          json: function () {
            try { return Promise.resolve(JSON.parse(xhr.responseText)); }
            catch (e) { return Promise.reject(e); }
          },
        });
      };
      xhr.onerror = function () { reject(new Error('erreur réseau')); };
      xhr.send(fd);
    });
  }

  /** La barre d'ENVOI commune, posée dans `zone` (classes communes des cards, app_modern.css) :
   *  « Envoi i/N · nom · p % ». `uploadProgressDone(zone)` la retire. */
  function uploadProgress(zone, loaded, size, file, index, total) {
    if (!zone) return;
    let bloc = zone.querySelector('.wama-upload-progress');
    if (!bloc) {
      bloc = document.createElement('div');
      bloc.className = 'wama-upload-progress';
      bloc.innerHTML = '<div class="wama-progress-track"><div class="wama-progress-fill active"></div></div>'
                     + '<small class="wama-upload-progress-label"></small>';
      zone.appendChild(bloc);
    }
    const part = size ? loaded / size : 1;
    const pct = Math.min(100, Math.round(((index + part) / (total || 1)) * 100));
    bloc.querySelector('.wama-progress-fill').style.width = pct + '%';
    const name = (file && file.name) ? file.name : '';
    bloc.querySelector('.wama-upload-progress-label').textContent =
      'Envoi ' + (index + 1) + '/' + (total || 1) + (name ? ' · ' + name : '') + ' · ' + pct + ' %';
  }

  function uploadProgressDone(zone) {
    const bloc = zone && zone.querySelector('.wama-upload-progress');
    if (bloc) bloc.remove();
  }

  /** « LANCER » (2026-11-25) : le ▶ de chaque élément que la card vient de créer, l'un après
   *  l'autre — la route ▶ de l'app (`startUrl`, id factice `0`), la même que celle de la card. Un
   *  refus est DIT, il n'arrête pas les autres. Rend le nombre d'éléments lancés. */
  function startCreated(ids, startUrl, token) {
    let started = 0;
    let chain = Promise.resolve();
    (ids || []).forEach(function (id) {
      chain = chain.then(function () {
        return csrfFetch(getUrl(startUrl, id), token || csrfToken(), { method: 'POST' })
          .then(function (r) {
            if (r.ok) { started += 1; return null; }
            return r.json().catch(function () { return {}; }).then(function (d) {
              toast('Lancement refusé (#' + id + ') : ' + ((d && d.error) || r.statusText || r.status), 'error');
            });
          })
          .catch(function (err) { toast('Lancement : ' + String(err && err.message || err), 'error'); });
      });
    });
    return chain.then(function () { return started; });
  }

  /** AJOUT À LA FILE depuis la card d'entrée — le geste des formes ATTACHE et MIXTE (forme
   *  d'entrée déduite de l'obligation des ports, `app_registry.entry_form`, 2026-10-19).
   *
   *  POURQUOI une brique (2026-10-01, demande de Fabien) : imager, avatarizer, composer et
   *  synthesizer écrivaient chacun le même formulaire — consigne, réglages, fichier joint par
   *  port (ou désigné depuis la médiathèque), POST, bouton « Envoi… », toast, card affichée —
   *  et le générateur d'apps en écrivait une 5ᵉ version (Writer). Une seule ici.
   *  Règle des deux temps (CARD_DESIGN §11.11) : on AJOUTE, rien n'est lancé ; ▶ lance.
   *
   *  opts = {
   *    url:          vue d'ajout de l'app (POST, réponse JSON `{id}` ou `{error}`) ;
   *    button:       le bouton (élément ou id) — la brique s'y abonne ;
   *    csrfToken:    facultatif (repli : `csrfToken()` de la page) ;
   *    prompt:       {inputId, field} — la consigne de la card, postée sous `field` ;
   *    paramsHostId: hôte `WamaParams` dont les valeurs sont postées (les réglages du volet) ;
   *                  la consigne de la card PRIME sur un champ homonyme du volet ;
   *    ports:        [{inputId, field, urlField, urlInputId}] — fichier joint OU désigné
   *                  (`appendInput`) ; sans fichier, l'URL du port est postée sous `urlField`.
   *                  Le champ URL est `urlInputId`, sinon le `[data-port-url]` de l'onglet du
   *                  port ; à défaut d'`urlField`, le `data-port-url-field` que la card pose sur
   *                  ce champ (la source de `WAMA_INGEST`). Un port SANS aucun des deux dont l'URL est remplie est REFUSÉ, avec le
   *                  motif : une URL ignorée en silence est le pire des cas ;
   *                  `'card'` (2026-10-05) : les ports LUS sur la card d'entrée v4 du bouton
   *                  (`[data-wama-ports]`), relus à chaque envoi — un onglet par port, chacun posté
   *                  sous le nom de son PORT (`data-port-pane`), l'onglet Lot exclu. Le composer et
   *                  le générateur d'apps écrivaient chacun ce relevé ;
   *    portOptions:  avec `ports: 'card'`, `{<id de l'input>: {urlField, urlInputId, field}}` —
   *                  ce qu'un port précis ajoute (le champ URL du port principal) ;
   *    consolidateUrl: route de regroupement de l'app (2026-11-03). PLUSIEURS FICHIERS sur un port
   *                  = UN LOT (`CARD_DESIGN §11.11 G`) : une création par fichier — consigne,
   *                  réglages et autres ports communs —, puis le regroupement, le même contrat que
   *                  `WamaImport`. Sans cette route, les cards restent unitaires ;
   *    extraFields:  function (fd) — les champs propres à l'app ;
   *    validate:     function (fd) → message d'erreur, ou '' (rien n'est posté) ;
   *    successMessage: texte, ou function (data) → texte, du toast de succès ;
   *    onAdded:      function (data) — défaut : recharger la page ;
   *    onSettled:    function () — après l'envoi, réussi ou non, bouton rendu (l'app y
   *                  recalcule l'état de son bouton : appariement, entrées requises) ;
   *    reset:        vider la consigne et les ports après l'ajout (défaut true) ;
   *    — LE GESTE EXPLICITE (2026-11-25, décision de Fabien : un dépôt remplit la card, seuls ses
   *    boutons créent) :
   *    launchButton: le bouton « Lancer » (élément ou id) — crée PUIS lance chaque élément créé
   *                  (`startCreated`) ; défaut : le `[data-entry-launch]` de la card du bouton ;
   *    startUrl:     la route ▶ d'un élément (id factice `0`) ; défaut : le `data-start-url` de la
   *                  card (`entry_start_url`) ;
   *    together:     PLUSIEURS fichiers d'un port en UNE requête, sous le champ du port (le reader :
   *                  son serveur range le lot) ;
   *    afterAdded:   function (ids, réponses) — la suite propre à l'app après un ajout (la voie
   *                  d'import y passe la sienne, `afterImport`) ; prime sur `onAdded`.
   *    — LE PORT « EN DIRECT » (2026-11-29) : la capture que la card tient (`WamaInputSlots.holdLive`)
   *    part à SA route, avec les champs de l'envoi (réglages, `extraFields`), quand aucun fichier
   *    n'est joint ; un fichier ET une capture sont refusés avant tout envoi.
   *  }
   *  La consigne postée est l'ORIGINALE quand `WamaPromptEnrich` l'a enrichie à l'écran
   *  (invariant `WAMA_LLM` : l'enrichi se recalcule à l'ingestion, jamais figé à la création).
   *  Un lot recharge la page : sa card mère est rendue par le serveur (`onAdded` n'est pas appelé).
   *  Lancer recharge la page : les cards lancées sont rendues « en cours » par le serveur.
   *  Rend la fonction de soumission (appel programmatique, tests) ; `submit(true)` lance. */
  function addToQueue(opts) {
    opts = opts || {};
    const byId = function (b) { return typeof b === 'string' ? document.getElementById(b) : b; };
    const button = byId(opts.button);
    const card = button && button.closest ? button.closest('[data-wama-ports]') : null;
    const launchButton = byId(opts.launchButton)
      || (card && card.querySelector ? card.querySelector('[data-entry-launch]') : null);
    const startUrl = opts.startUrl || (card && card.dataset ? card.dataset.startUrl : '') || '';
    const token = function () { return opts.csrfToken || csrfToken(); };
    const urlOf = function (port) {
      if (port.urlInputId) return document.getElementById(port.urlInputId);
      const pane = port.inputId && document.querySelector('[data-port-input="' + port.inputId + '"]');
      const el = pane && pane.querySelector('[data-port-url]');
      return el ? el : null;
    };
    // Les ports de l'envoi : la liste donnée, ou ceux de la card du bouton (`ports: 'card'`,
    // lus par la brique de la card, `WamaInputSlots.filePorts`).
    const portsOf = function () {
      if (opts.ports !== 'card') return opts.ports || [];
      const slots = global.WamaInputSlots;
      const extra = opts.portOptions || {};
      return (slots ? slots.filePorts(button) : []).map(function (port) {
        return Object.assign({ inputId: port.inputId, field: port.id }, extra[port.inputId] || {});
      });
    };
    // Un port qui tient PLUSIEURS fichiers POUR l'élément (`app_registry.holds_several`, le contexte
    // d'une card, 2026-12-02 — `data-port-several` sur son volet) : ses fichiers partent ENSEMBLE
    // avec chaque élément, ils ne font jamais un lot.
    const paneOf = function (port) {
      return port.inputId ? document.querySelector('[data-port-input="' + port.inputId + '"]') : null;
    };
    const holdsSeveral = function (port) {
      const pane = paneOf(port);
      return !!(pane && pane.hasAttribute('data-port-several')) || oneCard(port);
    };
    // « UNE SEULE CARD » (décision de Fabien du 2026-12-08, universalisée le 2026-12-28) : l'interrupteur
    // de la zone de ce port (`WamaInputSlots.wantsOneCard`) — ses fichiers partent alors ensemble, avec
    // `one_card=1` ; le serveur les garde ou les réunit (`common/utils/gathered_files.py`).
    const oneCard = function (port) {
      const slots = global.WamaInputSlots;
      return !!(slots && slots.wantsOneCard && slots.wantsOneCard(paneOf(port)));
    };
    const promptValue = function (el) {
      const enrich = global.WamaPromptEnrich && global.WamaPromptEnrich.get
        && global.WamaPromptEnrich.get(el);
      if (enrich && enrich.snapshot && enrich.snapshot().state === 'processed') {
        return (enrich.original || '').trim();
      }
      return (el.value || '').trim();
    };

    // Les ports qui tiennent PLUSIEURS fichiers, et ces fichiers : `[{inputId, field, entries}]`.
    // Seul un input `multiple` peut en tenir plusieurs — le port principal de la card v4, et tout
    // port dont le jeton déclare `multi` (2026-11-18 : plusieurs partitions sur le composer).
    const lotsOf = function () {
      return portsOf().filter(function (port) { return !holdsSeveral(port); }).map(function (port) {
        return { inputId: port.inputId, field: port.field || 'file',
                 entries: inputEntries(document.getElementById(port.inputId)) };
      }).filter(function (held) { return held.entries.length > 1; });
    };

    /** `only` : `{inputId, entries}` — les fichiers de CE port pour cet envoi (un par élément du
     *  lot, ou tous avec `together`), au lieu de ceux de l'input. */
    function build(only) {
      const fd = new FormData();
      const host = opts.paramsHostId && document.getElementById(opts.paramsHostId);
      if (host && global.WamaParams && global.WamaParams.read) {
        const v = global.WamaParams.read(host);
        Object.keys(v).forEach(function (k) {
          if (v[k] !== '' && v[k] != null) fd.append(k, v[k]);
        });
      }
      const p = opts.prompt;
      const promptEl = p && document.getElementById(p.inputId);
      if (promptEl) fd.set(p.field || 'prompt', promptValue(promptEl));
      let refusal = '';
      portsOf().forEach(function (port) {
        const input = document.getElementById(port.inputId);
        let posted;
        if (only && only.inputId === port.inputId) {
          posted = false;
          only.entries.forEach(function (entry) {
            posted = appendFile(fd, port.field || 'file', entry) || posted;
          });
        } else if (holdsSeveral(port)) {
          posted = false;
          const entries = inputEntries(input);
          entries.forEach(function (entry) {
            posted = appendFile(fd, port.field || 'file', entry) || posted;
          });
          if (entries.length > 1 && oneCard(port)) fd.append('one_card', '1');
        } else {
          posted = appendInput(fd, input, port.field || 'file');
        }
        // « Garder aussi dans mon RAG » (2026-12-02) : la case du volet d'un port de CONTEXTE —
        // décochée par défaut ; cochée, le serveur range AUSSI ses fichiers au RAG
        // (`media_paths.keep_in_rag_field`, `port_fields.store_received_ports`).
        const keep = paneOf(port) && paneOf(port).querySelector('[data-port-keep-rag]');
        if (posted && keep && keep.checked) fd.append((port.field || 'file') + KEEP_RAG_SUFFIX, '1');
        if (posted) return;
        const url = urlOf(port);
        const value = url && url.value.trim();
        if (!value) return;
        // Le champ qui GARDE l'URL : celui que l'app passe, sinon celui que la card DÉCLARE sur son
        // champ (`data-port-url-field`, la source de `WAMA_INGEST`, 2026-11-23).
        const keeps = port.urlField || (url.dataset && url.dataset.portUrlField);
        if (keeps) fd.append(keeps, value);
        else refusal = refusal || ("Cette app ne télécharge pas encore depuis une URL : importez le "
                                   + "fichier ou prenez-le dans la médiathèque.");
      });
      if (typeof opts.extraFields === 'function') opts.extraFields(fd);
      return { fd: fd, refusal: refusal || (typeof opts.validate === 'function' ? opts.validate(fd) : '') };
    }

    // La capture que tient le port « En direct » de la card (`WamaInputSlots.holdLive`) : une SOURCE
    // à la place du fichier de travail, postée à la route qu'elle désigne (2026-11-29).
    const liveHeld = function () {
      const slots = global.WamaInputSlots;
      return (card && slots && slots.heldLive) ? slots.heldLive(card) : null;
    };

    function clear() {
      if (liveHeld()) global.WamaInputSlots.holdLive(card, null);
      const promptEl = opts.prompt && document.getElementById(opts.prompt.inputId);
      if (promptEl) promptEl.value = '';
      portsOf().forEach(function (port) {
        const input = document.getElementById(port.inputId);
        if (input) { try { input.value = ''; } catch (e) { /* lecture seule */ } clearDesignation(input); }
        const url = urlOf(port);
        if (url) url.value = '';
        // « Garder aussi dans mon RAG » redevient décochée : un choix par ajout, jamais l'inertie.
        const keep = paneOf(port) && paneOf(port).querySelector('[data-port-keep-rag]');
        if (keep) keep.checked = false;
      });
    }

    let active = button;
    const sending = function (label) {
      if (active) active.innerHTML = '<i class="fas fa-spinner fa-spin me-1"></i> ' + label;
    };

    // La barre d'envoi : dans la face « fichiers » du port qui part (celle que l'utilisateur voit).
    const zoneOf = function (inputId) {
      const pane = inputId && document.querySelector('[data-port-input="' + inputId + '"]');
      return pane ? (pane.querySelector('[data-port-face="files"]') || pane) : null;
    };
    const firstHeld = function () {
      const held = portsOf().filter(function (port) {
        return inputEntries(document.getElementById(port.inputId)).length;
      })[0];
      return held ? held.inputId : '';
    };

    function send(fd, progress, url) {
      // Avec la progression d'ENVOI quand le navigateur la donne (`postWithProgress`) : un fichier
      // lourd ne reste pas muet. Le même contrat de réponse que `fetch`. `url` : la route d'une
      // capture en direct, à la place de la vue d'ajout.
      const target = url || opts.url;
      const zone = progress && zoneOf(progress.inputId);
      const post = (zone && typeof XMLHttpRequest !== 'undefined')
        ? postWithProgress(target, fd, token(), function (loaded, size) {
            uploadProgress(zone, loaded, size, progress.file, progress.index, progress.total);
          })
        : csrfFetch(target, token(), { method: 'POST', body: fd });
      return post
        .then(jsonOrReason)
        .then(function (data) { if (zone) uploadProgressDone(zone); return data; },
              function (err) { if (zone) uploadProgressDone(zone); throw err; });
    }

    /** La suite d'un ajout réussi : lancer (puis recharger), sinon la suite de l'app, sinon
     *  recharger. */
    function after(ids, responses, launching, fallback) {
      // L'élément créé est SÉLECTIONNÉ au rechargement (2026-11-28, page « Direct » : on y reste, le
      // volet montre ce qu'on vient d'ajouter — aperçu, suivi, page d'édition) : la mise au point
      // commune (`WamaQueue.markFocus`). Une app qui insère la card sans recharger la verrait
      // rejouée plus tard : sans rechargement dans les 10 s, elle se retire.
      const queue = global.WamaQueue;
      if (queue && queue.markFocus && ids && ids.length) {
        queue.markFocus(ids[0], true);
        global.setTimeout(function () { if (queue.unmarkFocus) queue.unmarkFocus(); }, 10000);
        // Sans rechargement (l'app INSÈRE la card rendue par le serveur — describer, reader) : la
        // card est sélectionnée dès qu'elle est là, par la même brique (`focusCard`) ; la mise au
        // point posée ci-dessus ne sert alors plus, elle se retire.
        if (queue.focusCard && document.querySelector) {
          const selector = '.wama-card[data-id="' + ids[0] + '"]';
          let tries = 0;
          const look = function () {
            if (document.querySelector(selector)) {
              if (queue.unmarkFocus) queue.unmarkFocus();
              queue.focusCard(selector, { scroll: 'center', pulse: true, select: true });
            } else if ((tries += 1) < 20) {
              global.setTimeout(look, 250);
            }
          };
          global.setTimeout(look, 250);
        }
      }
      if (launching && startUrl) {
        sending('Lancement…');
        return startCreated(ids, startUrl, token()).then(function () { global.location.reload(); });
      }
      if (typeof opts.afterAdded === 'function') { opts.afterAdded(ids, responses); return null; }
      return fallback();
    }

    /** PLUSIEURS FICHIERS = UN LOT : une création par fichier, l'une après l'autre (l'ordre du dépôt
     *  est celui du lot), puis le regroupement. Un refus n'arrête pas les autres : il est DIT, avec
     *  les fichiers qu'il touche. Rend le nombre d'éléments créés. */
    function submitLot(lot, launching) {
      const ids = [], refused = [], responses = [];
      let created = 0;
      let chain = Promise.resolve();
      lot.entries.forEach(function (entry, index) {
        chain = chain.then(function () {
          sending('Envoi ' + (index + 1) + '/' + lot.entries.length + '…');
          const progress = { inputId: lot.inputId, file: entry, index: index, total: lot.entries.length };
          return send(build({ inputId: lot.inputId, entries: [entry] }).fd, progress).then(function (data) {
            if (!data || data.error) throw new Error((data && data.error) || 'Ajout refusé.');
            if (data.warning) toast(entry.name + ' : ' + data.warning, 'warning');
            created += 1;
            responses.push(data);
            // L'identifiant, lu comme toute réponse d'ajout (`responseIds`) : `id`, `job_id`…
            Array.prototype.push.apply(ids, responseIds(data).slice(0, 1));
          }).catch(function (err) {
            refused.push({ name: entry.name, reason: String(err && err.message || err) });
          });
        });
      });
      const notGrouped = function () {
        toast('Éléments ajoutés, mais le lot n’a pas pu être formé.', 'warning');
      };
      return chain.then(function () {
        if (created < 2 || !opts.consolidateUrl) return null;
        // Une réponse sans identifiant : ce regroupement partirait sans elle, en silence.
        if (ids.length < created) { notGrouped(); return null; }
        sending('Création du lot…');
        const body = new FormData();
        ids.forEach(function (id) { body.append('ids', id); });
        return csrfFetch(opts.consolidateUrl, token(), { method: 'POST', body: body })
          .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); })
          .catch(notGrouped);
      }).then(function () {
        refused.forEach(function (r) { toast('Refusé — ' + r.name + ' : ' + r.reason, 'error'); });
        if (!created) return created;
        toast(created + (launching ? ' éléments ajoutés à la file, lancement…'
                                   : ' éléments ajoutés à la file — réglez-les si besoin, puis ▶ pour lancer.'), 'success');
        if (global.WamaFM && global.WamaFM.uploaded) global.WamaFM.uploaded();
        // Un refus se LIT avant que la page ne se recharge sous lui.
        const reload = function () {
          global.setTimeout(function () { global.location.reload(); }, refused.length ? 4000 : 0);
        };
        return Promise.resolve(after(ids, responses, launching, reload)).then(function () { return created; });
      });
    }

    function submit(launching) {
      launching = launching === true;
      const built = build();
      if (built.refusal) { toast(built.refusal, 'error'); return Promise.resolve(null); }
      // Deux ports portant chacun plusieurs fichiers : rien ne dit comment les apparier — refusé
      // AVANT tout envoi, la règle de l'outil d'ajout de l'assistant (`tool_api._arrival`).
      const lots = lotsOf();
      if (lots.length > 1) {
        toast('Une seule entrée peut porter plusieurs fichiers à la fois ('
              + lots.map(function (l) { return l.field; }).join(', ') + ') : rien ne dit comment '
              + 'les apparier. Gardez un fichier sur l’une d’elles.', 'error');
        return Promise.resolve(null);
      }
      // Une capture en direct ET un fichier de travail : deux sources pour un seul élément.
      const live = liveHeld();
      if (live && (lots.length || firstHeld())) {
        toast('La card tient un fichier et un enregistrement en direct : gardez l’un des deux.', 'error');
        return Promise.resolve(null);
      }
      active = (launching && launchButton) ? launchButton : button;
      const idle = active ? active.innerHTML : '';
      [button, launchButton].forEach(function (b) { if (b) b.disabled = true; });
      sending('Envoi…');
      const settle = function (data) {
        if (active) active.innerHTML = idle;
        [button, launchButton].forEach(function (b) { if (b) b.disabled = false; });
        // La card redit ce qu'elle tient, et l'état de ses boutons (`WamaInputSlots.refresh`).
        if (card && global.WamaInputSlots && global.WamaInputSlots.refresh) global.WamaInputSlots.refresh(card);
        if (typeof opts.onSettled === 'function') opts.onSettled(data);
        return data;
      };
      if (lots.length && !opts.together) return submitLot(lots[0], launching).then(settle);
      // Tous les fichiers en UNE requête (`together`) : le serveur range le lot lui-même.
      const fd = (lots.length && opts.together) ? build({ inputId: lots[0].inputId, entries: lots[0].entries }).fd
                                                : built.fd;
      if (live) {
        (live.fields || []).forEach(function (field) {
          if (field[2]) fd.append(field[0], field[1], field[2]); else fd.append(field[0], field[1]);
        });
      }
      const held = lots.length ? lots[0].inputId : firstHeld();
      const progress = held ? { inputId: held, file: inputEntries(document.getElementById(held))[0],
                                index: 0, total: 1 } : null;
      return send(fd, progress, live ? live.url : '')
        .then(function (data) {
          if (!data || data.error) {
            toast((data && data.error) || 'Ajout refusé.', 'error');
            return null;
          }
          const msg = typeof opts.successMessage === 'function' ? opts.successMessage(data)
                                                                : opts.successMessage;
          toast(launching ? 'Ajouté à la file, lancement…'
                          : (msg || 'Ajouté à la file — réglez-le si besoin, puis ▶ pour lancer.'), 'success');
          // Ajouté avec une réserve DITE par le serveur (`warning`, ex. une référence désignée
          // refusée) : jamais lue avant le 2026-10-13, donc jamais montrée.
          if (data.warning) toast(data.warning, 'warning');
          if (global.WamaFM && global.WamaFM.uploaded) global.WamaFM.uploaded();
          if (opts.reset !== false) clear();
          return Promise.resolve(after(responseIds(data), [data], launching, function () {
            if (typeof opts.onAdded === 'function') opts.onAdded(data);
            else global.location.reload();
          })).then(function () { return data; });
        })
        .catch(function (err) { toast(String(err && err.message || err), 'error'); return null; })
        .then(settle);
    }

    if (button && !button._wamaAddToQueue) {
      button._wamaAddToQueue = true;
      button.addEventListener('click', function (e) { e.preventDefault(); submit(false); });
    }
    if (launchButton && !launchButton._wamaAddToQueue) {
      launchButton._wamaAddToQueue = true;
      launchButton.addEventListener('click', function (e) { e.preventDefault(); submit(true); });
    }
    return submit;
  }

  /** Card rendue par le SERVEUR (vue `card_html` de l'app), prête à insérer — ou null.
   *
   *  Source unique du markup (CARD_DESIGN §3) : le JS ne reconstruit jamais une card, il la
   *  redemande. `urlTemplate` porte l'id factice « /0/ » (`{% url '<app>:card_html' 0 %}`) ; les
   *  gabarits communs l'émettent sur l'entrée de file (`data-card-url`, `_queue_entry.html`).
   *  Les 10 vues `card_html` répondent du HTML depuis le 2026-09-15 (l'imager répondait du JSON).
   *  Écrite pour la suppression d'une card de lot sans rechargement de la page ; les copies
   *  locales de `refreshCard` (8 apps) sont à porter dessus. */
  function fetchCard(urlTemplate, id) {
    if (!urlTemplate || id == null) return Promise.resolve(null);
    return fetch(getUrl(urlTemplate, id), { credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.text() : ''; })
      .then(function (html) {
        const tpl = document.createElement('template');
        tpl.innerHTML = (html || '').trim();
        const card = tpl.content.firstElementChild;
        // La card porte l'adresse qui la redemande (`data-card-url`, celle de son entrée de file) :
        // une card INSÉRÉE sans son entrée (l'ajout à la file de plusieurs apps) se redemandait
        // sans elle — son suivi de téléchargement ne démarrait pas (2026-12-09). Les lecteurs ne
        // prennent que cette adresse sur l'ancêtre `[data-card-url]` : la même valeur.
        if (card && card.dataset && !card.dataset.cardUrl) card.dataset.cardUrl = urlTemplate;
        return card;
      })
      .catch(function () { return null; });
  }

  /** PLUSIEURS cards en une demande (`?also=`, `item_views.make_card_view`) — `{id: card}`, sans celles
   *  que le serveur n'a pas rendues ; null quand la demande a échoué. Le chargement progressif d'une
   *  file (`wama-queue.js`) les prend ainsi, par groupes. */
  function fetchCards(urlTemplate, ids) {
    if (!urlTemplate || !ids || !ids.length) return Promise.resolve(null);
    const rest = ids.slice(1).join(',');
    return fetch(getUrl(urlTemplate, ids[0]) + (rest ? '?also=' + rest : ''), { credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.text() : null; })
      .then(function (html) {
        if (html == null) return null;
        const tpl = document.createElement('template'), found = {};
        tpl.innerHTML = html;
        Array.prototype.forEach.call(tpl.content.children, function (card) {
          if (!card.dataset || !card.dataset.id) return;
          if (!card.dataset.cardUrl) card.dataset.cardUrl = urlTemplate;      // comme `fetchCard`
          found[card.dataset.id] = card;
        });
        return found;
      })
      .catch(function () { return null; });
  }

  /** Card dont l'ENTRÉE se télécharge encore (URL, tâche commune `common.ingest_source`) :
   *  redemandée au serveur toutes les 3 s, et REMPLACÉE dès que son marqueur a changé — fichier
   *  arrivé (vignette, nom, durée) ou échec. Avant le 2026-10-14, il fallait recharger la page.
   *  Le marqueur `[data-ingest-pending]` est posé par la bande commune `_card_processes.html`,
   *  que les onze cards incluent ; l'URL de la card par l'entrée de file (`data-card-url`).
   *  Aucune app n'écrit rien. Une card supprimée entre-temps arrête son suivi. */
  const ingestCards = new Map();          // clé → { url, id }
  function findIngestCard(key) {
    const ref = ingestCards.get(key);
    if (!ref) return null;
    const entries = document.querySelectorAll('[data-card-url]');
    const own = '.wama-card[data-id="' + ref.id + '"]';
    for (let i = 0; i < entries.length; i++) {
      if (entries[i].dataset.cardUrl !== ref.url) continue;
      // L'entrée de file, ou la card elle-même quand elle porte son adresse (`fetchCard`).
      const card = entries[i].matches(own) ? entries[i] : entries[i].querySelector(own);
      if (card) return card;
    }
    return null;
  }
  const ingestPoller = new Poller({
    interval: 3000,
    request: function (key) {
      const card = findIngestCard(key);
      if (!card) { ingestPoller.stop(key); ingestCards.delete(key); return null; }
      const ref = ingestCards.get(key);
      return fetchCard(ref.url, ref.id).then(function (fresh) {
        if (!fresh) return;
        const marker = fresh.querySelector('[data-ingest-pending]');
        if (marker && marker.dataset.ingestPending === 'downloading') return;   // pas encore
        ingestPoller.stop(key);
        ingestCards.delete(key);
        const current = findIngestCard(key) || card;
        if (current.isConnected) current.replaceWith(fresh);
      });
    },
  });
  function watchIngestCards(root) {
    if (!root || !root.querySelectorAll) return;
    root.querySelectorAll('[data-ingest-pending="downloading"]').forEach(function (marker) {
      const card = marker.closest('.wama-card[data-id]');
      const entry = card && card.closest('[data-card-url]');
      if (!entry) return;
      const key = entry.dataset.cardUrl + '|' + card.dataset.id;
      if (ingestPoller.has(key)) return;
      ingestCards.set(key, { url: entry.dataset.cardUrl, id: card.dataset.id });
      ingestPoller.start(key);
    });
  }
  if (typeof document !== 'undefined' && typeof MutationObserver !== 'undefined') {
    const startWatching = function () {
      watchIngestCards(document);
      // Les cards ajoutées sans recharger la page (ajout à la file, lot, card rafraîchie).
      // Seuls les nœuds AJOUTÉS qui portent le marqueur déclenchent un relevé.
      new MutationObserver(function (mutations) {
        mutations.forEach(function (m) {
          m.addedNodes.forEach(function (n) {
            if (n.nodeType !== 1) return;
            if (n.matches('[data-ingest-pending]') || n.querySelector('[data-ingest-pending]')) {
              watchIngestCards(n.parentNode || n);
            }
          });
        });
      }).observe(document.body, { childList: true, subtree: true });
    };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', startWatching);
    else startWatching();
  }

  /** Taille LISIBLE, unité choisie selon la valeur : « 512 Ko », « 3,8 Go ».
   *
   *  Pourquoi pas « tout en Go » (question de Fabien, 2026-09-29) : les tailles de WAMA vont
   *  d'un fichier de voix de quelques Ko à un modèle de 50 Go — en Go fixe, les petites
   *  s'écrivent « 0,0 Go » ; en Mo fixe (la liste « Idle Models »), 10 Go s'écrivent « 10240 MB ».
   *  `from` dit l'unité de la valeur REÇUE, pour que l'appelant n'ait pas à reconvertir ce que
   *  le serveur envoie déjà en Mo ou en Go. Base 1024, comme les valeurs VRAM du serveur.
   *  Unités en français : c'est un texte affiché (règle de langue d'AGENTS.md). */
  const SIZE_UNITS = ['o', 'Ko', 'Mo', 'Go', 'To'];
  function formatSize(value, from) {
    const n = Number(value);
    if (value == null || value === '' || !isFinite(n)) return '—';
    let i = Math.max(0, ['B', 'KB', 'MB', 'GB', 'TB'].indexOf(String(from || 'B').toUpperCase()));
    let v = Math.abs(n);
    while (v >= 1024 && i < SIZE_UNITS.length - 1) { v /= 1024; i++; }
    while (v > 0 && v < 1 && i > 0) { v *= 1024; i--; }
    const digits = (v >= 100 || i === 0) ? 0 : 1;
    return (n < 0 ? '-' : '') + v.toFixed(digits).replace('.', ',').replace(/,0$/, '')
      + ' ' + SIZE_UNITS[i];
  }

  /** Durée LISIBLE : « 0:45 », « 3:30 », « 1:02:30 » — le format de WAMA (cards, lecteur audio,
   *  jumeau Python `media_probe.format_duration`). `from` dit l'unité de la valeur reçue
   *  ('s' par défaut, 'ms', 'min'). Ajouté à côté de `formatSize` le 2026-10-04 (Fabien). */
  //  Depuis le 2026-11-19 : la brique commune `WamaDurations` (`wama-durations.js`, jumelle de
  //  `common/utils/durations.py`) — la valeur est TRONQUÉE comme partout (elle était arrondie ici :
  //  95,6 s se lisait « 1:36 » au navigateur, « 1:35 » au serveur). « — » quand elle est inconnue.
  function formatDuration(value, from) {
    return window.WamaDurations.duration(value, from) || '—';
  }

  /** ANCIENNETÉ d'une date ISO, comme on la dit : « à l'instant », « il y a 5 min », « il y a 2 h »,
   *  « hier », « il y a 3 j », puis la date. Née au panneau de la cloche, ramenée ici le 2026-12-04
   *  quand le menu des discussions de l'assistant l'a demandée. */
  function relativeTime(iso, now) {
    const t = Date.parse(iso || '');
    if (!isFinite(t)) return '';
    const s = Math.max(0, Math.round(((now || Date.now()) - t) / 1000));
    if (s < 45) return 'à l’instant';
    if (s < 3600) return 'il y a ' + Math.max(1, Math.round(s / 60)) + ' min';
    if (s < 86400) return 'il y a ' + Math.round(s / 3600) + ' h';
    const days = Math.floor(s / 86400);
    if (days === 1) return 'hier';
    if (days < 7) return 'il y a ' + days + ' j';
    const d = new Date(t);
    const pad = function (n) { return (n < 10 ? '0' : '') + n; };
    return pad(d.getDate()) + '/' + pad(d.getMonth() + 1) + '/' + d.getFullYear();
  }

  /** DURÉE (secondes) du fichier d'un input — Promise<number|null>. Téléversé : lue par le
   *  navigateur (métadonnées audio/vidéo, rien n'est envoyé) ; DÉSIGNÉ (`designateInto`) : sonde
   *  serveur `common:api_media_probe` (la garde de la désignation). null si illisible. */
  function mediaDuration(input) {
    const designated = designationOf(input);
    if (designated) {
      return fetch('/common/api/media-probe/?path=' + encodeURIComponent(designated.path),
                   { credentials: 'same-origin' })
        .then(function (r) { return r.ok ? r.json() : {}; })
        .then(function (d) { return Number(d.duration) > 0 ? Number(d.duration) : null; })
        .catch(function () { return null; });
    }
    const file = input && input.files && input.files[0];
    if (!file) return Promise.resolve(null);
    return new Promise(function (resolve) {
      const media = document.createElement(/^video\//.test(file.type) ? 'video' : 'audio');
      const url = URL.createObjectURL(file);
      const done = function (v) { URL.revokeObjectURL(url); resolve(v); };
      media.preload = 'metadata';
      media.onloadedmetadata = function () {
        done(isFinite(media.duration) && media.duration > 0 ? media.duration : null);
      };
      media.onerror = function () { done(null); };
      media.src = url;
    });
  }

  /** Les PROPOSITIONS que le fichier d'un input fait aux réglages (`Param.default_from`) quand le
   *  navigateur ne sait pas lire la propriété lui-même (la couche texte d'un PDF, 2026-10-29) —
   *  Promise<{propriété: {value, note}}>. DÉSIGNÉ : sonde serveur par son chemin ; TÉLÉVERSÉ : le
   *  fichier est envoyé à la même sonde, qui le lit dans un fichier jetable et ne garde rien.
   *  `{}` si rien à proposer ou illisible. */
  function inputProposals(input, properties) {
    const wanted = (properties || []).join(',');
    const designated = designationOf(input);
    let request;
    if (designated) {
      request = fetch('/common/api/media-probe/?path=' + encodeURIComponent(designated.path)
                      + '&properties=' + encodeURIComponent(wanted), { credentials: 'same-origin' });
    } else {
      const file = input && input.files && input.files[0];
      if (!file || !wanted) return Promise.resolve({});
      const body = new FormData();
      body.append('file', file);
      body.append('properties', wanted);
      request = csrfFetch('/common/api/media-probe/', csrfToken(), { method: 'POST', body: body });
    }
    return request
      .then(function (r) { return r.ok ? r.json() : {}; })
      .then(function (d) { return (d && d.proposals) || {}; })
      .catch(function () { return {}; });
  }

  /** Les PROCESS d'une card (bande `common/_card_processes.html`, ROUTE §10.6 5.1) mis à jour
   *  EN PLACE pendant le traitement, depuis les `processes` que la vue de progression renvoie
   *  (`[{key, status, duration_s, …}]`). Le re-rendu serveur complet n'arrive qu'en fin de tâche :
   *  sans ceci, « Partition ● en cours → Rendu » ne bougerait pas sous les yeux de l'utilisateur.
   *  Une ligne absente du DOM n'est pas créée (la bande est GÉNÉRÉE côté serveur, pas ici). */
  const PROCESS_NOTES = { RUNNING: 'en cours', AWAITING_RESOURCES: 'attend', STALE: 'périmé',
                          FAILURE: 'échec', PENDING: '' };
  /** L'étape d'une card SOURCE que ses cards de lot jouent (`on_lot` d'`AppPipeline.lot_steps` ;
   *  `queue-actions.js` la recompte sur les cards de la page) : `{status, done, active, text, title, confirm}`,
   *  et du serveur seul `cards`, `url` (des variations nées depuis).
   *  Son infobulle porte aussi ce que l'étape EST : seule la part du lot y change. Sans card où l'étape a lieu, pas de ▶. */
  function updateLotStep(el, lot) {
    const dot = el.querySelector('.wama-status-dot');
    if (dot && dot.dataset.s !== lot.status) dot.dataset.s = lot.status;
    const put = function (at, text) { if (at && at.textContent !== text) at.textContent = text; };
    put(el.querySelector('.wcv3-proc-note'), lot.active ? lot.done + '/' + lot.active : '');
    const frame = el.closest('[data-on-lot]');
    put(frame && frame.querySelector('.wcv3-proc-lot-said'), lot.text);
    const before = el.dataset.lotTitle || '';
    if (before && before !== lot.title) {
      el.title = el.title.split(before).join(lot.title);
      el.dataset.lotTitle = lot.title;
    }
    if (lot.cards && el.dataset.lotCards !== lot.cards.join(',')) el.dataset.lotCards = lot.cards.join(',');
    const run = el.querySelector('.batch-proc-run');
    if (run) {
      if (lot.url && run.dataset.batchProcessUrl !== lot.url) run.dataset.batchProcessUrl = lot.url;
      if (run.dataset.confirm !== lot.confirm) run.dataset.confirm = lot.confirm;
      if (run.hidden === !!lot.active) run.hidden = !lot.active;
    }
  }
  function updateProcessRows(card, rows) {
    if (!card || !Array.isArray(rows)) return;
    rows.forEach(function (row) {
      const el = card.querySelector('.wcv3-proc[data-process="' + row.key + '"]');
      if (!el) return;
      // Une étape que le LOT joue à la place de cette source : son compte, et ce que dit son cadre.
      if (row.on_lot) { updateLotStep(el, row.on_lot); return; }
      const dot = el.querySelector('.wama-status-dot');
      if (dot) dot.dataset.s = row.status;
      const note = el.querySelector('.wcv3-proc-note');
      if (note) {
        // Une sortie PERDUE (`lost` : rendu, fichier absent du disque, 2026-10-27) se dit avant la
        // durée — la même règle que le gabarit `_card_processes.html`.
        // Une étape SANS OBJET (`state` 'na', 2026-11-07) le reste dite, comme au gabarit.
        note.textContent = row.lost ? 'sortie perdue'
          : (row.status === 'SUCCESS' && row.duration_text) ? row.duration_text   // écrite par le serveur (2026-11-19)
          : (PROCESS_NOTES[row.status] || (row.state === 'na' && row.fold !== 'downstream' ? 'sans objet' : ''));
        note.classList.toggle('text-warning', !!row.lost);
        note.classList.toggle('text-body-secondary', !row.lost);
      }
      // Périmée : POURQUOI (`row.why`, 2026-12-27) ; relancée, la raison s'efface avec l'état.
      const why = el.querySelector('.wcv3-proc-why');
      if (why) {
        const said = (row.status === 'STALE' && row.why) || {};
        why.textContent = said.short || '';
        why.title = said.title || '';
        why.dataset.detail = said.detail || '';
      }
    });
  }

  /** CASE À COCHER d'un process OPTIONNEL (bande des process, ROUTE §10.6 3.2 / 5.1 — 2026-10-03) :
   *  elle écrit l'interrupteur que le process DÉCLARE (`ProcessSpec.toggle`, un champ booléen de
   *  l'élément) par la route de réglages de la card (`data-settings-url`, la même que sa ⚙), puis
   *  redemande la card au serveur (`data-card-url` de l'entrée de file) — l'état montré dépend
   *  des process activés. Un refus remet la case dans son état et le DIT. Aucune ligne par app. */
  document.addEventListener('change', function (e) {
    const box = e.target && e.target.closest ? e.target.closest('.wcv3-proc-toggle') : null;
    if (!box) return;
    const url = box.dataset.settingsUrl, field = box.dataset.toggleField;
    if (!url || !field) return;
    const body = new FormData();
    body.append(field, box.checked ? 'true' : 'false');
    box.disabled = true;
    postSettings(url, body)
      .then(function (ok) {
        if (!ok) {
          box.checked = !box.checked;
          return;
        }
        const proc = box.closest('.wcv3-proc');
        if (proc) proc.classList.toggle('wcv3-proc--off', !box.checked);
        const entry = box.closest('[data-card-url]');
        const card = box.closest('.wama-card[data-id]');
        if (entry && card) {
          fetchCard(entry.dataset.cardUrl, card.dataset.id)
            .then(function (fresh) { if (fresh) card.replaceWith(fresh); });
        }
      })
      .then(function () { box.disabled = false; });
  });

  /** « RELANCER AVEC … » d'un process dont la sortie a été jugée INSUFFISANTE (bande des process,
   *  `ProcessSpec.checks` — 2026-10-22) : la mesure PROPOSE un réglage (`data-field` =
   *  `data-value`, le modèle local quand la sortie venait d'un modèle distant). Le bouton l'écrit
   *  par la route de réglages de la card — la même que la case à cocher ci-dessus —, puis joue le
   *  ▶ de CE process (le même bouton de cycle, donc le même lancement que l'app câble). Un refus
   *  le DIT et ne lance rien. Aucune ligne par app. */
  document.addEventListener('click', function (e) {
    const btn = e.target && e.target.closest ? e.target.closest('.wcv3-proc-suggest') : null;
    if (!btn) return;
    const url = btn.dataset.settingsUrl, field = btn.dataset.field;
    if (!url || !field) return;
    const body = new FormData();
    body.append(field, btn.dataset.value || '');
    btn.disabled = true;
    postSettings(url, body)
      .then(function (ok) {
        if (!ok) return;
        const proc = btn.closest('.wcv3-proc');
        const run = proc && proc.querySelector('.wcv3-proc-run');
        if (run) run.click();
      })
      .then(function () { btn.disabled = false; });
  });

  /** COULEUR D'UN TOKEN DE THÈME (chantier thèmes, `ROADMAP §28` — 2026-10-18), pour ce qui ne
   *  lit pas le CSS : un canvas, un graphe Chart.js. `themeColor('--bs-danger')` rend la valeur du
   *  thème actif ; `themeColor('--bs-danger-rgb', .1)` compose un voile à partir des canaux d'un
   *  token `-rgb`. Lu au moment de l'appel : le dessin suit le thème posé sur <html>. */
  function themeColor(token, alpha) {
    const value = getComputedStyle(document.documentElement).getPropertyValue(token).trim();
    return alpha === undefined ? value : 'rgba(' + value + ', ' + alpha + ')';
  }

  /** Charger un SCRIPT À LA DEMANDE (2026-10-28) — un module que la page ne charge pas d'office
   *  (le moteur des réglages, l'import de la médiathèque, la grille du volet en briques) : trois
   *  briques en recopiaient chacune sa version privée. `ready()`, s'il est donné, dit que le module
   *  est déjà là ; deux demandes du même fichier partagent le même chargement. */
  const loadingScripts = {};
  function loadScript(src, ready) {
    if (ready && ready()) return Promise.resolve();
    if (!loadingScripts[src]) {
      loadingScripts[src] = new Promise(function (resolve, reject) {
        const tag = document.createElement('script');
        // Demandé par un geste, attendu tout de suite (2026-12-21) : un script ajouté à la volée part
        // en priorité BASSE, celle des médias — sur une file d'audios, celui des briques du volet
        // attendait derrière une cinquantaine de préchargements (`<audio>` des pistes), ~6 s.
        tag.fetchPriority = 'high';
        tag.src = src;
        tag.onload = function () { resolve(); };
        tag.onerror = function () {
          delete loadingScripts[src];
          reject(new Error('script introuvable : ' + src));
        };
        document.head.appendChild(tag);
      });
    }
    return loadingScripts[src];
  }
  /** PLUSIEURS scripts, un à un dans l'ordre donné (une librairie avant celui qui l'appelle) ; un
   *  script que la page a déjà ne s'exécute pas une seconde fois — deux exécutions, deux écouteurs. */
  function loadScripts(list) {
    return (list || []).reduce(function (before, src) {
      const bare = String(src).split('?')[0];
      return before.then(function () {
        if (!loadingScripts[src] && document.querySelector('script[src^="' + bare + '"]')) return undefined;
        return loadScript(src);
      });
    }, Promise.resolve());
  }
  /** Et sa FEUILLE DE STYLE, une seule fois par page. */
  function loadStyle(href) {
    if (!href || document.querySelector('link[rel="stylesheet"][href="' + href + '"]')) return;
    const link = document.createElement('link');
    link.rel = 'stylesheet';
    link.href = href;
    document.head.appendChild(link);
  }

  /** « Copier » — LE geste, pour toute surface (aperçu texte, cloche, page des notifications,
   *  bulles de l'assistant ; 2026-11-12, demande de Fabien). Copie `text` et le DIT sur `button` :
   *  une coche pendant deux secondes, puis son contenu d'avant. Hors contexte sécurisé (http sur
   *  le réseau local) `navigator.clipboard` n'existe pas : repli sur une zone de texte
   *  sélectionnée. Un échec est dit par un toast, jamais tu. Rend une promesse. */
  function copyText(text, button) {
    var value = text == null ? '' : String(text);
    var viaSelection = function () {
      var area = document.createElement('textarea');
      area.value = value;
      area.setAttribute('readonly', '');
      area.style.position = 'fixed';
      area.style.opacity = '0';
      document.body.appendChild(area);
      area.select();
      var copied = false;
      try { copied = document.execCommand('copy'); } catch (err) { copied = false; }
      area.remove();
      return copied ? Promise.resolve() : Promise.reject(new Error('copy'));
    };
    var written = (global.navigator && global.navigator.clipboard && global.navigator.clipboard.writeText)
      ? global.navigator.clipboard.writeText(value).catch(viaSelection)
      : viaSelection();
    return written.then(function () {
      if (!button || button.classList.contains('is-done')) return;
      var before = button.innerHTML;
      var labelled = !!button.querySelector('span');
      button.innerHTML = '<i class="fas fa-check" aria-hidden="true"></i>' + (labelled ? '<span>Copié</span>' : '');
      button.classList.add('is-done');
      setTimeout(function () { button.innerHTML = before; button.classList.remove('is-done'); }, 2000);
    }).catch(function () { toast('Copie impossible', 'error'); });
  }

  /**
   * « Est-ce une adresse web ? » — `http://` ou `https://`, casse et espaces ignorés : LA règle du
   * serveur (`source_ingest.is_remote`), pour le navigateur (2026-12-01, « il faut tout aligner »).
   */
  function isRemote(ref) {
    return /^https?:\/\//i.test(String(ref == null ? '' : ref).trim());
  }

  global.WamaApp = {
    isRemote: isRemote,
    copyText: copyText,
    loadScript: loadScript,
    loadScripts: loadScripts,
    loadStyle: loadStyle,
    themeColor: themeColor,
    formatSize: formatSize,
    formatDuration: formatDuration,
    relativeTime: relativeTime,
    mediaDuration: mediaDuration,
    inputProposals: inputProposals,
    updateProcessRows: updateProcessRows,
    updateLotStep: updateLotStep,
    escapeHtml: escapeHtml,
    getUrl: getUrl,
    csrfHeaders: csrfHeaders,
    csrfFetch: csrfFetch,
    postSettings: postSettings,
    sendLine: sendLine,
    stepHistory: stepHistory,
    outlives: outlives,
    nothingUndone: nothingUndone,
    csrfToken: csrfToken,
    jsonOrExplain: jsonOrExplain,
    jsonOrReason: jsonOrReason,
    wordCount: wordCount,
    Poller: Poller,
    toast: toast,
    ask: ask,
    ragRemovalExtras: ragRemovalExtras,
    confirmRemoval: confirmRemoval,
    settleRemoval: settleRemoval,
    removeFromRag: removeFromRag,
    filesFromServerPaths: filesFromServerPaths,
    injectFiles: injectFiles,
    keptByPort: keptByPort,
    designateInto: designateInto,
    designationOf: designationOf,
    designationsOf: designationsOf,
    clearDesignation: clearDesignation,
    inputEntries: inputEntries,
    appendFile: appendFile,
    appendInput: appendInput,
    pickFromLibrary: pickFromLibrary,
    addToQueue: addToQueue,
    responseIds: responseIds,
    postWithProgress: postWithProgress,
    uploadProgress: uploadProgress,
    uploadProgressDone: uploadProgressDone,
    startCreated: startCreated,
    fetchCard: fetchCard,
    fetchCards: fetchCards,
    initUrlImport: initUrlImport,
    pauseDomMedia: pauseDomMedia,
    claimAudioChannel: claimAudioChannel,
    audioContext: audioContext,
    Speech: Speech,
    STATUS_BADGE: STATUS_BADGE,
    STATUS_LABEL: STATUS_LABEL,
    normalizeStatus: normalizeStatus,
    statusLabel: statusLabel,
    statusBadge: statusBadge,
    isOpenStatus: isOpenStatus,
    elementStatus: elementStatus,
    isCardOpen: isCardOpen,
    setCardStatus: setCardStatus,
    progressBlockHtml: progressBlockHtml,
    paintProgress: paintProgress,
    rememberDomain: rememberDomain,
    pageDomain: pageDomain,
  };

  // ══ NOTIFICATIONS EN DIRECT (2026-10-03, question de Fabien) ═══════════════════════════════
  // La cloche de l'en-tête ne comptait les non lues qu'AU CHARGEMENT de la page, et rien ne
  // prévenait d'une notification arrivée pendant qu'on travaille. Ici, pour TOUTES les
  // notifications (demande d'accès, card transférée, worker arrêté…) : la cloche se met à jour,
  // et chaque NOUVELLE notification s'affiche en bas à droite avec son lien. Le dernier id vu est
  // gardé (localStorage) : une notification arrivée entre deux pages s'affiche à la suivante, une
  // déjà montrée ne revient pas. Route absente (avant relance) ou session perdue : silence.
  const NOTIF_EVERY_MS = 60000;
  const NOTIF_KEY = 'wama.notifications.lastSeen';

  function notifBell() {
    return (typeof document !== 'undefined' && document.getElementById)
      ? document.getElementById('wamaNotificationsLink') : null;
  }

  function setBellCount(n) {
    const bell = notifBell();
    if (!bell) return;
    let badge = bell.querySelector('.badge');
    if (!n) { if (badge) badge.remove(); return; }
    if (!badge) {
      // Même classe que le gabarit (`includes/header.html`) : la position vit dans
      // `.wama-bell-count` (wama-notifications.css), une seule fois.
      badge = document.createElement('span');
      badge.className = 'wama-bell-count badge rounded-pill bg-danger';
      bell.appendChild(badge);
    }
    badge.textContent = n;
    bell.title = 'Notifications — ' + n + ' non lue' + (n > 1 ? 's' : '');
  }

  function notifPopup(item) {
    let stack = document.getElementById('wama-notif-stack');
    if (!stack) {
      stack = document.createElement('div');
      stack.id = 'wama-notif-stack';
      // Au-dessus des toasts (bottom:20px) : les deux coexistent sans se recouvrir.
      stack.style.cssText = 'position:fixed;right:20px;bottom:76px;z-index:9998;display:flex;' +
        'flex-direction:column;gap:8px;max-width:380px;';
      document.body.appendChild(stack);
    }
    const el = document.createElement('div');
    el.className = 'wama-notif-popup';
    el.setAttribute('data-notification-id', item.id);
    el.style.cssText = 'background:#1e1b2e;color:#ede9fe;border:1px solid rgba(167,139,250,.55);' +
      'border-radius:8px;padding:10px 14px;box-shadow:0 6px 20px rgba(0,0,0,.45);font-size:.85rem;';
    el.innerHTML = '<div class="d-flex justify-content-between gap-2">' +
      '<b><i class="fas fa-bell me-1" style="color:#c4b5fd;"></i>' + escapeHtml(item.title) + '</b>' +
      '<button type="button" class="btn-close" style="font-size:.6rem;" ' +
      'aria-label="Fermer"></button></div>' +
      (item.body ? '<div class="mt-1" style="color:#ddd6fe;white-space:pre-line;">' +
        escapeHtml(item.body) + '</div>' : '') +
      // « Ouvrir » passe par la route qui MARQUE LUE avant de mener au lien (2026-10-07).
      '<div class="mt-2"><a href="/common/notifications/' + encodeURIComponent(item.id) +
      '/open/" class="btn btn-sm btn-outline-emphasis py-0">Ouvrir</a></div>';
    const close = function () { el.remove(); };
    el.querySelector('.btn-close').addEventListener('click', close);
    let timer = setTimeout(close, 20000);
    el.addEventListener('mouseenter', function () { clearTimeout(timer); });
    el.addEventListener('mouseleave', function () { timer = setTimeout(close, 8000); });
    stack.appendChild(el);
  }

  // ── Son des notifications (2026-10-06, demande de Fabien) ─────────────────────────────────
  // Le SERVEUR dit quel son jouer (`sound` de chaque notification : type sonore + préférence du
  // profil, `notifications.notification_sound`) ; la page ne connaît aucun type. Un son BREF et
  // GÉNÉRÉ (aucun fichier à servir), qui n'emprunte PAS le canal de la parole (`claimAudioChannel`) :
  // il ne coupe ni la voix de l'assistant ni un média en lecture.
  // ⚠ Un navigateur refuse tout son avant le premier geste de l'utilisateur dans la page : le
  // contexte audio s'ouvre au premier clic ou à la première touche, et un son refusé se tait.
  // Plusieurs onglets WAMA ouverts : UN seul sonne pour une notification (le dernier id sonné est
  // partagé par localStorage, comme le dernier vu).
  const CHIME_KEY = 'wama.notifications.lastChimed';
  // Deux notes : montantes pour « terminé », descendantes pour « échoué ».
  const CHIMES = { done: [660, 880], failed: [440, 330] };

  function chimeFor(items) {
    let sound = '';
    let lastId = 0;
    (items || []).forEach(function (item) {
      if (!item || !CHIMES[item.sound]) return;
      if (item.sound === 'failed' || !sound) sound = item.sound;
      lastId = Math.max(lastId, item.id || 0);
    });
    return { sound: sound, lastId: lastId };
  }

  function claimChime(lastId) {
    try {
      const rung = parseInt(localStorage.getItem(CHIME_KEY) || '', 10);
      if (isFinite(rung) && rung >= lastId) return false;
      localStorage.setItem(CHIME_KEY, String(lastId));
    } catch (e) { /* stockage indisponible : on sonne */ }
    return true;
  }

  function playChime(sound) {
    const notes = CHIMES[sound];
    const ctx = notes ? audioContext() : null;          // ouvert et repris s'il dormait
    if (!ctx) return false;
    const start = ctx.currentTime + 0.02;
    notes.forEach(function (freq, i) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      const t = start + i * 0.16;
      osc.type = 'sine';
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.0001, t);
      gain.gain.exponentialRampToValueAtTime(0.18, t + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.3);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(t);
      osc.stop(t + 0.32);
    });
    return true;
  }

  // Le son SE TAIT pendant une lecture, ici ou dans un autre onglet (décision de Fabien,
  // 2026-10-06) : il ne coupe rien et ne se superpose à rien — la pop-up, elle, s'affiche.
  function ringUnlessPlaying(sound) {
    if (isAudioPlaying()) return false;
    askOthersPlaying(function (busy) { if (!busy) playChime(sound); });
    return true;
  }

  function unlockChime() {
    audioContext();
  }

  function readLastSeen() {
    try { return parseInt(localStorage.getItem(NOTIF_KEY) || '', 10); } catch (e) { return NaN; }
  }
  function writeLastSeen(id) {
    try { localStorage.setItem(NOTIF_KEY, String(id)); } catch (e) { /* stockage indisponible */ }
  }

  // Les cards qui ont reçu quelque chose ailleurs (sa version suit l'originale, `fork_follow.moved_since`) depuis la
  // réponse d'avant : la file les relit (`wama-inspector.js`).
  let movedAt = '';
  function checkNotifications() {
    if (!notifBell() || !global.fetch) return;
    const seen = readLastSeen();
    // Au premier appel, depuis que la page a été demandée : ce qui est descendu pendant qu'elle se chargeait compte aussi.
    const age = global.performance && performance.now ? ['age=' + Math.ceil(performance.now() / 1000)] : [];
    const asked = (isFinite(seen) ? ['after=' + seen] : []).concat(movedAt ? ['moved=' + movedAt] : age);
    const q = asked.length ? '?' + asked.join('&') : '';
    fetch('/common/api/notifications/recent/' + q, { headers: { 'Accept': 'application/json' } })
      .then(function (r) {
        const type = r.headers.get('content-type') || '';
        return (r.ok && type.indexOf('json') !== -1) ? r.json() : null;
      })
      .then(function (d) {
        if (!d) return;
        setBellCount(d.unread);
        // Première visite (rien de mémorisé) : on prend le point de départ sans rien montrer —
        // l'historique est sur la page Notifications, pas en rafale à l'écran.
        if (isFinite(seen)) {
          // Panneau de la cloche OUVERT (2026-10-13) : la nouvelle s'y inscrit en tête — une
          // fenêtre en bas à droite la dirait une seconde fois. Le son, lui, sonne.
          const panelOpen = global.WamaNotifications && global.WamaNotifications.isOpen();
          if (!panelOpen) (d.items || []).forEach(notifPopup);
          const chime = chimeFor(d.items);
          if (chime.sound && claimChime(chime.lastId)) ringUnlessPlaying(chime.sound);
        }
        writeLastSeen(Math.max(d.last_id || 0, isFinite(seen) ? seen : 0));
        if (d.moved) {
          movedAt = d.moved.at;
          if (d.moved.cards.length && document.dispatchEvent && global.CustomEvent) {
            document.dispatchEvent(new CustomEvent('wama:cards-moved', { detail: d.moved }));
          }
        }
        // Ce qui vient d'arriver, pour qui l'écoute (le panneau de la cloche se relit).
        if (d.items && d.items.length && document.dispatchEvent && global.CustomEvent) {
          document.dispatchEvent(new CustomEvent('wama:notifications', { detail: d }));
        }
      })
      .catch(function () { /* hors ligne, route absente : rien à dire */ });
  }

  function startNotifications() {
    if (!notifBell()) return;
    // Le premier geste dans la page ouvre le contexte audio : sans lui, aucun son ne passerait.
    document.addEventListener('pointerdown', unlockChime, { once: true });
    document.addEventListener('keydown', unlockChime, { once: true });
    checkNotifications();
    setInterval(checkNotifications, NOTIF_EVERY_MS);
    document.addEventListener('visibilitychange', function () {
      if (document.visibilityState === 'visible') checkNotifications();
    });
  }
  global.WamaApp.checkNotifications = checkNotifications;
  global.WamaApp.setBellCount = setBellCount;          // le panneau de la cloche tient la pastille
  global.WamaApp.playNotificationSound = playChime;   // « écouter » du profil
  global.WamaApp.isAudioPlaying = isAudioPlaying;     // la question inverse de « faire taire »
  if (typeof document === 'undefined' || !document.addEventListener) {
    /* hors navigateur (V8 des tests) : rien à surveiller */
  } else if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', startNotifications);
  } else {
    startNotifications();
  }

  // ── Un FICHIER lâché hors d'une zone de dépôt ne quitte pas la page (2026-11-02) ──────────
  // Sans cela le navigateur l'OUVRE à la place de WAMA. Seule la page de l'anonymizer s'en
  // gardait, par une règle à elle sur `body` qui arrêtait aussi la propagation. Ici, sur toute
  // page : un glisser de FICHIERS que personne n'a pris (`defaultPrevented`) est seulement
  // empêché d'ouvrir le fichier — les zones de dépôt, la file et l'assistant le reçoivent avant.
  function carriesFiles(e) {
    const types = e.dataTransfer && e.dataTransfer.types;
    return !!types && Array.prototype.indexOf.call(types, 'Files') !== -1;
  }
  if (typeof window !== 'undefined' && window.addEventListener) {
    ['dragover', 'drop'].forEach(function (name) {
      window.addEventListener(name, function (e) {
        if (!e.defaultPrevented && carriesFiles(e)) e.preventDefault();
      });
    });
  }

  // ── La HAUTEUR d'une modale se règle au geste (2026-12-08) ────────────────────────────────
  // Fabien : « que penses-tu de permettre le redimensionnement manuel des modales ? Peut-être que
  // sur la hauteur (en général sa largeur est correctement adaptée) » — accord le soir même sur la
  // forme proposée : une POIGNÉE en bas de toute modale ouverte, la hauteur choisie tenue jusqu'à la
  // fermeture, jamais retenue d'une ouverture à l'autre (chaque contenu a sa hauteur juste ; une
  // hauteur figée recréerait le défilement à l'ouverture que l'aperçu vient de perdre). Double-clic
  // sur la poignée : la hauteur du contenu. Plus basse que son contenu, la modale DÉFILE dans son
  // corps — un défilement voulu, puisqu'on l'a réduite. Une modale plein écran n'a rien à régler ;
  // `data-wama-no-resize` sur la modale l'exclut. Le geste passe par `WamaGestures.track` (souris,
  // doigt, stylet). `--wama-modal-grow` (px, sur `.modal-dialog`) dit l'écart à la hauteur
  // d'origine : une modale qui se dimensionne sur l'écran (l'aperçu, `--wv-stage`) le lit pour que
  // son média suive. ⏳ Au clavier : une poignée DÉCLARÉE au clavier commun (règle du 2026-12-08,
  // « tout doit être déclaré ») — pas de touche écrite ici en attendant.
  const RESIZE_MIN = 160;          // px : sous cette hauteur, un en-tête et un pied ne tiennent plus
  const RESIZE_MARGIN = 16;        // px laissés au bord de la fenêtre

  function modalResizeLimits(dialog, content) {
    const viewport = window.innerHeight || 0;
    if (dialog.classList.contains('modal-dialog-centered')) return viewport - 2 * RESIZE_MARGIN;
    return viewport - Math.max(0, content.getBoundingClientRect().top) - RESIZE_MARGIN;
  }

  function resetModalHeight(modal) {
    const dialog = modal.querySelector('.modal-dialog');
    const content = modal.querySelector('.modal-content');
    if (!dialog || !content) return;
    content.style.removeProperty('height');
    content.classList.remove('wama-modal-resized');
    dialog.style.removeProperty('--wama-modal-grow');
  }

  function makeModalResizable(modal) {
    const dialog = modal && modal.querySelector && modal.querySelector('.modal-dialog');
    const content = dialog && dialog.querySelector('.modal-content');
    if (!content || modal.hasAttribute('data-wama-no-resize')) return null;
    if (/(^|\s)modal-fullscreen(\s|$)/.test(dialog.className)) return null;
    let handle = content.querySelector('.wama-modal-resize');
    if (handle && handle.parentElement === content) return handle;
    handle = document.createElement('div');
    handle.className = 'wama-modal-resize';
    handle.setAttribute('role', 'separator');
    handle.setAttribute('aria-orientation', 'horizontal');
    handle.setAttribute('aria-label', 'Hauteur de la fenêtre');
    handle.title = 'Glisser pour changer la hauteur — double-clic : la hauteur du contenu';
    content.appendChild(handle);
    const gestures = window.WamaGestures;
    if (gestures && gestures.track) {
      gestures.track(handle, {
        start: function () {
          const height = content.getBoundingClientRect().height;
          const natural = content.classList.contains('wama-modal-resized')
            ? height - (parseFloat(dialog.style.getPropertyValue('--wama-modal-grow')) || 0) : height;
          // Centrée, la modale grandit des DEUX côtés : la poignée suit le pointeur au double.
          return { height: height, natural: natural,
                   factor: dialog.classList.contains('modal-dialog-centered') ? 2 : 1 };
        },
        move: function (ev, ctx, d) {
          const max = Math.max(RESIZE_MIN, modalResizeLimits(dialog, content));
          const height = Math.round(Math.min(max, Math.max(RESIZE_MIN, ctx.height + d.dy * ctx.factor)));
          content.classList.add('wama-modal-resized');
          content.style.height = height + 'px';
          dialog.style.setProperty('--wama-modal-grow', Math.round(height - ctx.natural) + 'px');
        },
      });
    }
    handle.addEventListener('dblclick', function () { resetModalHeight(modal); });
    return handle;
  }

  if (typeof document !== 'undefined' && document.addEventListener) {
    document.addEventListener('shown.bs.modal', function (e) { makeModalResizable(e.target); });
    document.addEventListener('hidden.bs.modal', function (e) { resetModalHeight(e.target); });
  }
  global.WamaApp.makeModalResizable = makeModalResizable;
  global.WamaApp.resetModalHeight = resetModalHeight;
})(window);
