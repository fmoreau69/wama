/* WamaModelInstall — INSTALLER un modèle depuis n'importe quelle page, et la question posée quand on
 * CHOISIT un modèle qui n'est pas installé (2026-12-26).
 *
 * Décision de Fabien, le jour même : « laisser l'utilisateur pouvoir sélectionner des modèles tirés non
 * installés et proposer explicitement l'installation du modèle ou demande de sélectionner un autre
 * modèle », et « le bouton "installer" cliqué afficherait la modale d'installation des choix de
 * variante comme dans le modèle manager ».
 *
 * 1. LE GESTE « Installer » (sorti de la page du model manager, qui l'emploie désormais d'ici) :
 *    `open(clé)` relève les options, montre LA modale (variantes, taille, suite de la route), envoie
 *    la demande par la route d'installation (garde d'espace disque comprise) et suit l'avancement.
 *    Toute page qui porte un `[data-install-for="<clé>"]` y voit la barre commune.
 * 2. LA QUESTION : une option de modèle que le serveur dit ABSENTE porte `data-install` (JSON
 *    `{key, name, size_gb, can_install}`, posé par `api_model_options` et rendu par
 *    `WamaParams` — jamais lu dans le libellé). La choisir ne l'enregistre pas : la valeur d'avant
 *    est remise AVANT que l'événement n'atteigne la page, puis la question est posée. Installé, le
 *    modèle est choisi si le réglage n'a pas bougé entre-temps ; sinon un message le dit.
 *
 * Seul un GESTE de l'utilisateur pose la question (`isTrusted`) : une card inspectée, un remplissage
 * de liste, un script posent une valeur sans rien demander — la card qui tient déjà un modèle absent
 * garde le comportement du 2026-10-16 (la tâche l'installe et attend, `model_readiness`).
 *
 * Le choix en attente SURVIT à un rechargement et à une autre page (« LE CHOIX RETENU », plus bas).
 */
(function (global) {
  'use strict';

  var ROUTES = {
    options: '/model-manager/api/prospect/install/options/',
    install: '/model-manager/api/prospect/install/',
    progress: '/model-manager/api/prospect/install/progress/',
  };
  //: Le select d'un réglage que RIEN n'installe plus tard (`Param.options_install_first`).
  var INSTALL_FIRST_ATTR = 'data-install-first';

  // Ce qu'une page peut ajouter : `busy(texte)` / `idle()` (son voile), `ended()` (sa liste à relire).
  // Sans voile, l'attente du relevé (le réseau, quelques secondes) se dit par un message.
  var hooks = { busy: function (text) { toast(text, 'info'); }, idle: function () {}, ended: function () {} };
  function configure(cfg) { Object.keys(cfg || {}).forEach(function (k) { hooks[k] = cfg[k]; }); }

  var App = function () { return global.WamaApp || {}; };
  var OPTIONS_MS = 60000;
  //: Une page qui se charge laisse ce temps à ses menus avant qu'on dise le modèle prêt sans le poser.
  var MENUS_MS = 10000;
  function esc(text) { return App().escapeHtml(text === null || text === undefined ? '' : String(text)); }
  function toast(message, type) { if (App().toast) App().toast(message, type); }

  // ── LES INSTALLATIONS EN COURS, sur la place de leur modèle ───────────────────────────────────
  // Le bloc COMMUN (`WamaApp.progressBlockHtml` / `paintProgress`) et l'étape en clair, sur la ligne
  // de suivi du serveur (`install_history`, `?since=` : ce qui tourne et ce qui a fini depuis le
  // passage précédent). Plusieurs installations se suivent à la fois (2026-11-06).
  var installs = {};        // clé du modèle → ligne de suivi en cours
  var since = '';           // l'heure du SERVEUR au passage précédent
  var poller = null;
  var awaited = {};         // clé du modèle → [ce qu'on fait à la fin] (les choix en attente)
  var asked = {};           // clé du modèle → demandée ici, pas encore vue finie
  var settled = {};         // clé du modèle → sa dernière issue (une fin plus courte que la modale)

  function slotHtml(key) { return '<div class="mm-install mb-2" data-install-for="' + esc(key) + '"></div>'; }

  function slotsOf(key) {
    return Array.prototype.filter.call(document.querySelectorAll('[data-install-for]'),
      function (el) { return el.dataset.installFor === key; });
  }

  function paintOne(row) {
    slotsOf(row.model_key).forEach(function (slot) {
      if (!slot.firstChild) slot.innerHTML = App().progressBlockHtml();
      App().paintProgress(slot, row, 'mm-install:' + row.id);
      var gb = row.total_gb ? ' · ' + (row.done_gb || 0) + ' / ' + row.total_gb + ' Go'
                            : (row.done_gb ? ' · ' + row.done_gb + ' Go' : '');
      slot.querySelector('.wama-progress-name').textContent = (row.step || '') + gb;
    });
  }

  function paint() { Object.keys(installs).forEach(function (key) { paintOne(installs[key]); }); }

  /** L'issue d'une installation suivie — dite une fois. Installé mais pas encore utilisable : l'étape
   *  suivante est dite (`remaining`, `install_history.integration_text`). */
  function finished(row) {
    toast(row.ok ? row.label + ' : terminée' + (row.remaining ? ' — ' + row.remaining : '')
                 : row.label + ' : échec — ' + (row.error || 'inconnu'),
          row.ok ? (row.remaining ? 'warning' : 'success') : 'danger');
    var waiting = awaited[row.model_key] || [];
    delete awaited[row.model_key];
    delete installs[row.model_key];
    delete asked[row.model_key];
    settled[row.model_key] = row;
    // Les choix en attente se jugent AVANT le signal : il recharge les listes, qui bougeraient. (Sauf pendant
    // une question, `answered` : la liste rechargée garde sa sélection, et le choix s'y pose après la réponse.)
    waiting.forEach(function (then) { then(row); });
    if (row.ok) announce(row.model_key);
    endedUnseen(row);
  }

  /** Les listes qui le disaient absent se relisent (`WamaParams`). */
  function announce(key) {
    document.dispatchEvent(new CustomEvent('wama:model-installed', { detail: { key: key } }));
  }

  function follow() {
    if (!poller) {
      poller = new global.WamaApp.Poller({
        urlTemplate: function () {
          return ROUTES.progress + (since ? '?since=' + encodeURIComponent(since) : '');
        },
        interval: 2000,
        // Une barre ne renonce jamais (`wama-global-progress.js`) : une installation dure jusqu'à
        // l'heure, et une relance du serveur ne doit pas la figer en silence.
        maxFails: Infinity,
        onError: function () { /* réseau : ignorer ce tour */ },
        onData: function (pid, data) {
          since = data.now || since;
          var ended = false;
          (data.installs || []).forEach(function (row) {
            if (row.terminal) {
              if (installs[row.model_key] || asked[row.model_key]) {
                ended = true;
                finished(row);
              }
              return;
            }
            installs[row.model_key] = row;
            paintOne(row);
          });
          dropUnknown(data.installs || []);
          if (ended) hooks.ended();
          if (!Object.keys(installs).length && !Object.keys(asked).length) poller.stop(pid);
        },
      });
    }
    poller.start('installs');
  }

  // ── LA DEMANDE ────────────────────────────────────────────────────────────────────────────────
  /** L'heure du serveur AVANT la demande : une installation qui échoue aussitôt finit avant le premier
   *  passage de suivi, et ne se lirait plus que par `?since=`. */
  function clock() {
    if (since) return Promise.resolve();
    return fetch(ROUTES.progress, { credentials: 'same-origin' })
      .then(function (r) { return r.json(); })
      .then(function (data) { since = since || data.now || ''; })
      .catch(function () {});
  }

  function post(body) {
    return fetch(ROUTES.install, {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': App().csrfToken() },
      body: JSON.stringify(body),
    }).then(function (r) {
      return r.json().then(function (data) { return { status: r.status, data: data }; });
    });
  }

  /** Demande l'installation (choix de variante éventuel). 507 = garde d'espace disque : le forçage se
   *  propose, JAMAIS par défaut — un volume plein casse aussi les journaux et la base. Rend
   *  'started' (partie, ou déjà en cours), 'restored' (ses poids étaient là : rendu aux choix, rien
   *  ne se télécharge), ou false. */
  function request(key, extra) {
    var body = Object.assign({ model_id: key }, extra || {});
    var started = function (data) {
      hooks.idle();
      if (data.restored) {
        toast(data.note || 'Modèle rendu aux choix des applications.', 'success');
        hooks.ended();
        announce(key);
        return 'restored';
      }
      // La route qu'on a demandé de mener et qui ne l'est pas se dit ; la barre, elle, suit.
      if (data.follow_error) {
        toast('Installation lancée ; la route ne sera pas menée : ' + data.follow_error, 'warning');
      }
      asked[key] = true;
      delete settled[key];
      follow();
      return 'started';
    };
    hooks.busy('Installation…');
    return clock().then(function () { return post(body); }).then(function (res) {
      if (res.data.success) return started(res.data);
      // Installé d'ailleurs depuis que la page est ouverte (autre onglet, tâche, collègue) : il est là.
      if (res.data.reason === 'already_downloaded') {
        return started({ restored: true, note: 'Ce modèle vient d\'être installé.' });
      }
      hooks.idle();
      if (res.status !== 507 || !res.data.force_possible) {
        global.alert('Échec : ' + (res.data.error || 'inconnu'));
        return false;
      }
      if (!global.confirm((res.data.error || 'Espace insuffisant.') +
                          '\n\nInstaller quand même ? Le disque risque la saturation.')) return false;
      hooks.busy('Installation forcée…');
      return post(Object.assign({}, body, { force: true })).then(function (forced) {
        if (forced.data.success) return started(forced.data);
        hooks.idle();
        global.alert('Échec : ' + (forced.data.error || 'inconnu'));
        return false;
      });
    }).catch(function (err) {
      hooks.idle();
      global.alert('Erreur : ' + err.message);
      return false;
    });
  }

  // ── LA MODALE ─────────────────────────────────────────────────────────────────────────────────
  /** « Installer » : les options d'abord (2026-08-27 — tailles, faisabilité, variantes), puis la
   *  modale. Rend une promesse : ce que `request` a rendu, false si rien n'est parti. */
  function open(key) {
    hooks.busy("Relevé des options d'installation…");
    // Borné : le relevé interroge un dépôt distant ; sans réponse, la modale confirme sans choix.
    var limit = global.AbortSignal && global.AbortSignal.timeout ? global.AbortSignal.timeout(OPTIONS_MS) : undefined;
    return fetch(ROUTES.options + '?model_id=' + encodeURIComponent(key),
                 { credentials: 'same-origin', signal: limit })
      .then(function (r) { return r.json(); })
      .catch(function () { return null; /* relevé indisponible : la modale confirme, sans choix */ })
      .then(function (opts) {
        hooks.idle();
        opts = (opts && opts.success) ? opts : {};
        // Rien d'installable dans ce dépôt : dit ICI, pas après le clic « Installer ».
        if (opts.refusal) { global.alert(opts.refusal); return false; }
        var options = opts.options || [];
        if (options.length === 1 && options[0].runnable === false) {
          global.alert('Ce modèle ne tournerait pas sur cette machine : ' + options[0].reason);
          return false;
        }
        return dialog(key, opts.choice ? options : [], opts);
      });
  }

  function kindBadge(o) {
    if (o.kind === 'full') return '<span class="badge bg-secondary">canonique</span>';
    if (o.kind === 'family') return '<span class="badge bg-info text-dark">famille</span>';
    return '<span class="badge bg-success">' +
      (o.kind === 'library_tag' ? esc(o.quantization || 'Ollama') : 'quantisé') + '</span>';
  }

  function optionRow(o, i, preselect, recommended) {
    var off = o.runnable === false;
    return '<label class="list-group-item d-flex align-items-start gap-2 bg-transparent text-body-emphasis' +
        (off ? ' opacity-50' : '') + '">' +
      '<input class="form-check-input mt-1" type="radio" name="mmVariantChoice" value="' + i + '"' +
        (i === preselect ? ' checked' : '') + (off ? ' disabled' : '') + '>' +
      '<span class="flex-grow-1"><span class="d-block">' + esc(o.label) + '</span>' +
      '<span class="small text-muted">' +
        (o.disk_gb != null ? Number(o.disk_gb).toFixed(1) + ' Go disque' : 'taille inconnue') +
        (o.vram_estimated_gb ? ' · VRAM estimée ' + Number(o.vram_estimated_gb).toFixed(1) + ' Go' : '') +
        (o.vram_note ? ' · ' + esc(o.vram_note) : '') +
        (o.downloads != null ? ' · ' + o.downloads.toLocaleString() + ' téléchargements' : '') + '</span>' +
      (off ? '<span class="d-block small text-warning-emphasis">' + esc(o.reason) + '</span>' : '') + '</span>' +
      (i === recommended ? '<span class="badge bg-primary">recommandé</span>' : '') + kindBadge(o) + '</label>';
  }

  /** La modale : les poids à choisir, ou — sans choix (`options` vide) — la confirmation, avec la
   *  taille à télécharger quand le serveur la donne (`pulls`). `can_follow` : ce serveur sait MENER
   *  la route (2026-12-04), la case la demande avec l'installation. */
  function dialog(key, options, opts) {
    var old = document.getElementById('mmVariantModal');
    if (old) old.remove();
    // Présélection : l'option que le SERVEUR recommande (`prospector.recommended_option`) — la même
    // que l'assistant reçoit.
    var preselect = Number.isInteger(opts.recommended) ? opts.recommended
      : options.findIndex(function (o) { return o.runnable !== false; });
    if (preselect < 0) preselect = 0;
    var after = opts.after_install || [];
    var pulls = opts.pulls || {};
    var size = pulls.disk_gb ? Number(pulls.disk_gb).toFixed(1).replace('.', ',') + ' Go à télécharger. ' : '';
    var intro = options.length
      ? "WAMA recommande l'option la plus précise qui tourne sur cette machine et tient sur la carte " +
        "graphique ; une option grisée ne tournerait pas ici (raison indiquée). Le téléchargement se " +
        "fait en tâche de fond, dans le dossier canonique du modèle. Une option « famille » est un " +
        "AUTRE modèle que l'auteur relie à celui-ci : le poids ne dit pas lequel est meilleur, sa " +
        "fiche le dit — jamais recommandée d'office."
      : size + 'Le téléchargement se fait en tâche de fond.';
    var el = document.createElement('div');
    el.id = 'mmVariantModal';
    el.className = 'modal fade';
    el.tabIndex = -1;
    el.innerHTML =
      '<div class="modal-dialog modal-lg modal-dialog-scrollable">' +
      '<div class="modal-content bg-body text-body-emphasis"><div class="modal-header">' +
      '<h5 class="modal-title"><i class="fas fa-scale-balanced me-2"></i>' +
        (options.length ? 'Quels poids installer ?' : 'Installer ce modèle ?') + '</h5>' +
      '<button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Fermer"></button></div>' +
      '<div class="modal-body"><p class="small text-body-secondary mb-2">' + intro + '</p>' +
      // La garde d'espace, dite AVANT le clic : la demande serait refusée (507), forçage proposé alors.
      (pulls.passes === false ? '<p class="small text-warning-emphasis mb-2">' + esc(pulls.refusal) + '</p>' : '') +
      (after.length ? '<p class="small mb-2">Le téléchargement apporte les POIDS. Pour que le modèle ' +
        'serve dans une app, la route demande ensuite : ' + after.map(esc).join(' ; ') + '. La fin de ' +
        "l'installation dit l'étape suivante.</p>" : '') +
      '<div class="list-group">' + options.map(function (o, i) {
        return optionRow(o, i, preselect, opts.recommended);
      }).join('') + '</div>' +
      (opts.can_follow && after.length ? '<div class="form-check mt-3">' +
        '<input class="form-check-input" type="checkbox" id="mmFollowRoute" checked>' +
        '<label class="form-check-label" for="mmFollowRoute">Mener le modèle jusqu\'à l\'usage</label>' +
        '<div class="small text-body-secondary">WAMA enchaîne les étapes suivantes. Il s\'arrête pour ce ' +
        "qu'un administrateur doit Valider, et repart dès que c'est fait.</div></div>" : '') +
      '</div><div class="modal-footer">' +
      '<button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Annuler</button>' +
      '<button type="button" class="btn btn-primary" id="mmVariantGo"' +
        (options.length && options.every(function (o) { return o.runnable === false; }) ? ' disabled' : '') +
        '><i class="fas fa-download me-1"></i>' + (options.length ? 'Installer la sélection' : 'Installer') +
      '</button></div></div></div>';
    document.body.appendChild(el);
    var modal = new global.bootstrap.Modal(el);
    return new Promise(function (resolve) {
      var asked = null;
      el.querySelector('#mmVariantGo').addEventListener('click', function () {
        this.disabled = true;      // un double clic ne demande pas deux fois
        var checked = el.querySelector('input[name="mmVariantChoice"]:checked');
        var o = options[parseInt((checked || {}).value || '0', 10)] || options[0] || {};
        var lead = el.querySelector('#mmFollowRoute');
        asked = request(key, { variant_ref: o.ref, variant_file: o.file || undefined,
                               follow: !!(lead && lead.checked) || undefined });
        modal.hide();
      });
      el.addEventListener('hidden.bs.modal', function () { el.remove(); resolve(asked || false); });
      modal.show();
    });
  }

  // ── LA QUESTION : on vient de CHOISIR un modèle absent ────────────────────────────────────────
  /** Ce que le serveur dit d'une option dont le modèle est absent (`data-install`), sinon null. */
  function absentOf(option) {
    var raw = option && option.getAttribute && option.getAttribute('data-install');
    if (!raw) return null;
    try { return JSON.parse(raw); } catch (e) { return null; }
  }

  /** Les mots de la question, selon ce que le compte peut faire et ce qui attend derrière. Pure.
   *  `install` : le compte installe (développeur, administrateur) ; `keep` : une TÂCHE l'installera au
   *  lancement et attendra (2026-10-16) ; `refuse` : rien ne l'installera d'ici, il en prend un autre
   *  — dont un modèle Ollama RETIRÉ, qui ne revient que par sa proposition (`by_proposal`). */
  function question(absent, installFirst) {
    var size = absent.size_gb ? ' (' + String(absent.size_gb).replace('.', ',') + ' Go à télécharger)' : '';
    var head = '« ' + absent.name + ' » n\'est pas installé' + size + '.';
    if (absent.by_proposal) {
      return { kind: 'refuse', text: '« ' + absent.name + ' » a été retiré de WAMA : ' +
        (absent.can_install ? 'demandez à l\'assistant de le chercher et de l\'installer'
                            : 'demandez à un développeur de le réinstaller') + ', ou choisissez un autre modèle.' };
    }
    if (absent.can_install) {
      return { kind: 'install', okLabel: 'Installer', text: head +
        '\n\nLe modèle actuel reste choisi pendant l\'installation, et si elle échoue.' };
    }
    if (!installFirst) {
      return { kind: 'keep', okLabel: 'Le garder', text: head +
        '\n\nIl sera installé au premier lancement : la tâche attendra la fin de l\'installation, ' +
        'puis reprendra d\'elle-même.' };
    }
    return { kind: 'refuse', text: head + ' Demandez à un développeur de l\'installer, ou choisissez un ' +
      'autre modèle.' };
  }

  function select(control) {
    var box = control.closest && control.closest('[data-several-for]');
    return box ? document.getElementById(box.getAttribute('data-several-for')) : control;
  }

  function optionOf(sel, value) {
    return Array.prototype.find.call(sel.options || [], function (o) { return o.value === value; }) || null;
  }

  /** Le choix POSÉ comme l'utilisateur l'aurait fait : l'événement porte sa marque (`wamaGesture`) et
   *  le volet l'enregistre (`wama:user-edit`, la voie des widgets qui traduisent un geste). Rend faux,
   *  sans rien poser, si la liste ne le propose plus (rechargée entre-temps) ou le grise. */
  function pick(sel, value, several) {
    var target = sel, option = optionOf(sel, value);
    if (!option || option.disabled) return false;
    if (several) {
      var box = document.querySelector('[data-several-for="' + sel.id + '"]');
      target = box && Array.prototype.find.call(box.querySelectorAll('[data-several-kind="model"]'),
        function (c) { return c.getAttribute('data-multiselect-value') === value; });
      if (!target || target.disabled) return false;
      target.checked = true;
    } else {
      sel.value = value;
    }
    target.dispatchEvent(global.WamaParams.gestureEvent('change'));
    sel.dispatchEvent(new CustomEvent('wama:user-edit', { bubbles: true }));
    return true;
  }

  // Ce qui a bougé sur un menu depuis qu'on a posé la question. `card` : sa valeur posée par du CODE ;
  // `choices` : les autres choix de l'utilisateur, qui l'emportent (sauf un menu à cases, où les choix
  // s'ajoutent) — comptés par SUJET : le menu du volet sert à toutes les cards, un choix fait sur l'une
  // ne dit rien de l'autre. Une liste qui se remplit n'est ni l'un ni l'autre.
  var moves = new WeakMap();      // select → {card, choices: {sujet: nombre}}
  var before = new WeakMap();     // select → sa valeur avant le geste en cours
  var swallowed = new WeakSet();  // contrôles dont le `change` qui suit ne doit pas atteindre la page
  var filling = new WeakSet();    // selects dont la liste vient d'arriver (son `change` suit aussitôt)
  //: UNE question à la fois, modale comprise : deux lettres tapées dans un menu le choisissent deux fois.
  var asking = '';                // la clé en question
  var answered = [];              // les fins d'installation lues pendant la question
  /** La question est close, et ce qu'elle a changé ou rendu l'est aussi. */
  function closed() { answered.splice(0).forEach(function (then) { then(); }); }
  function movesOf(sel) {
    if (!moves.has(sel)) moves.set(sel, { card: 0, choices: {} });
    return moves.get(sel);
  }
  /** DE QUI ce menu règle le modèle : un choix en attente ne change JAMAIS celui d'une autre card. Le
   *  volet le dit (`WamaInspector.shown`) ; un réglage de l'assistant est celui du compte, partout ;
   *  ailleurs (la ⚙ d'une card, un nœud du Studio : le même menu sert à tous) rien ne le dit — null. */
  function subjectOf(sel) {
    if (sel.hasAttribute(INSTALL_FIRST_ATTR)) return '';
    var inspector = global.WamaInspector;
    return inspector && inspector.shown && !sel.closest('.modal') ? inspector.shown(sel) : null;
  }
  /** L'état d'un menu, à comparer plus tard. Sans sujet connu, toute valeur posée par du code compte
   *  pour une autre card. La VALEUR en fait partie : `WamaParams.apply` en pose une sans `change` (la ⚙
   *  de l'assistant enregistrée pendant l'installation). */
  function stateOf(sel, several) {
    var m = movesOf(sel), subject = subjectOf(sel);
    var whose = subject === null ? 'moves:' + m.card : subject;
    return several ? whose : whose + '|' + (m.choices[subject] || 0) + '|' + sel.value;
  }
  function whoseOf(state) { return state.split('|')[0]; }

  /** La question, puis ce qu'elle décide. `at` : l'état du menu au moment du GESTE — tout ce qui suit
   *  (question, relevé des options, modale, installation) laisse le temps d'inspecter une autre card. */
  function ask(sel, value, absent, several, at) {
    var q = question(absent, sel.hasAttribute(INSTALL_FIRST_ATTR));
    if (q.kind === 'refuse') { toast(q.text, 'warning'); return Promise.resolve(false); }
    asking = absent.key;
    var done = function (result) { asking = ''; return result; };
    return App().ask({ text: q.text, okLabel: q.okLabel, cancelLabel: 'Choisir un autre modèle',
                       danger: false }).then(function (answer) {
      if (!answer.ok) { if (sel.isConnected && !several) sel.focus(); return false; }
      if (q.kind === 'keep') { settle(sel, value, several, at); return true; }
      return open(absent.key).then(function (started) {
        if (started === 'restored') ready(sel, value, absent, several, at);
        else if (started) awaitInstall(sel, value, absent, several, at);
        return started;
      });
    }).then(done, function (err) { done(); throw err; });
  }

  /** Le choix posé si le menu est encore là, montre bien SES réglages (un volet inerte attend ceux de sa
   *  card), n'a pas bougé et le propose. Rend vrai s'il l'est. `at` : l'état du menu au geste. */
  function settle(sel, value, several, at) {
    return sel.isConnected && !sel.closest('[inert]') && stateOf(sel, several) === at && pick(sel, value, several);
  }
  /** Un volet inerte montrera dans un instant les réglages de sa card (`WamaInspector`) : on l'attend. */
  var ACTIVE_MS = 40000;
  function ready(sel, value, absent, several, at, waited) {
    if (sel.isConnected && sel.closest('[inert]') && (waited || 0) < ACTIVE_MS) {
      setTimeout(function () { ready(sel, value, absent, several, at, (waited || 0) + 250); }, 250);
    } else if (!settle(sel, value, several, at)) {
      sayReady(absent.name);
    }
  }
  function sayReady(name) { toast('« ' + name + ' » est installé : vous pouvez le choisir.', 'success'); }

  /** L'installation est partie : sa barre sous le réglage, et le choix posé à la fin. `entry` : ce
   *  choix, repris du stockage de l'onglet ; sinon il s'y range. */
  function awaitInstall(sel, value, absent, several, at, entry) {
    var host = (several && document.querySelector('[data-several-for="' + sel.id + '"]')) || sel;
    var next = function () { return host.nextElementSibling; };
    if (!(next() && next().dataset.installFor === absent.key)) {
      host.insertAdjacentHTML('afterend', slotHtml(absent.key));
    }
    var slot = next();
    var then = function (row) {
      // Une question est ouverte : sa réponse dit si ce choix-ci tient encore (refusée, elle n'a rien changé).
      if (asking) { answered.push(function () { then(row); }); return; }
      if (slot) slot.remove();
      if (entry) forget(entry);
      if (row.ok) ready(sel, value, absent, several, at);   // sinon : le modèle d'avant est resté choisi
    };
    if (settled[absent.key]) { then(settled[absent.key]); return; }
    entry = entry || keep(sel, value, absent, several, at);
    // Le même modèle re-choisi au même endroit : une seule suite, la dernière. Une autre card a la sienne.
    then.menu = sel;
    then.whose = whoseOf(at);
    awaited[absent.key] = (awaited[absent.key] || []).filter(function (f) {
      return f.menu !== sel || f.whose !== then.whose;
    }).concat(then);
    paint();
  }

  // ── LE CHOIX RETENU ───────────────────────────────────────────────────────────────────────────
  // Fabien, 2026-12-26 : recharger la page pendant l'installation perdait le choix (pas l'installation).
  // Il est rangé dans l'ONGLET, par compte, avec ce qui permet de le reconnaître : le menu, sa page, de
  // qui il règle le modèle (`subjectOf`) et la valeur d'avant. Une page qui se charge reprend les siens :
  // le volet remontre la card, la barre revient sous le réglage, et la fin pose le choix — même finie
  // entre-temps (`?since=`, l'heure de la demande). La card rouverte sur une autre valeur garde la
  // sienne : le modèle est dit prêt, jamais posé. Un réglage de l'assistant vaut sur toute page, sous
  // l'identifiant de chacune (volet de l'accueil, ⚙ du chat) : reconnu à son nom, il attend son menu.
  var STORE = 'wama.model-pick:' + (((document.currentScript || {}).dataset || {}).account || '');
  var resumed = [];         // les choix que CETTE page a repris
  var kept = [];            // ceux qui y ont été faits
  var reopened = false;     // la card d'un choix repris a déjà été rouverte
  function stored() {
    try { return JSON.parse(global.sessionStorage.getItem(STORE)) || []; } catch (e) { return []; }
  }
  function store(list) {
    try { global.sessionStorage.setItem(STORE, JSON.stringify(list)); } catch (e) { /* vaut pour la page */ }
  }
  function forget(entry) {
    entry.over = true;
    store(stored().filter(function (e) { return e.id !== entry.id; }));
  }
  function amend(entry, change) {
    Object.assign(entry, change);
    store(stored().map(function (e) { return e.id === entry.id ? Object.assign(e, change) : e; }));
  }
  function here() { return (global.location || {}).pathname || ''; }
  /** Ce qui désigne un menu d'une page à l'autre. */
  function addressOf(sel) {
    return sel.hasAttribute(INSTALL_FIRST_ATTR) ? 'assistant:' + (sel.name || sel.getAttribute('data-param'))
                                                : sel.id || '';
  }

  function keep(sel, value, absent, several, at) {
    var anywhere = sel.hasAttribute(INSTALL_FIRST_ATTR), subject = subjectOf(sel);
    // Sans adresse sûre — un menu sans identifiant, dont on ne sait pas de qui il règle le modèle, ou qui
    // a déjà bougé —, la fin se DIT après un rechargement, elle ne se pose pas.
    var known = subject !== null && stateOf(sel, several) === at;
    var entry = { id: absent.key + '|' + Date.now(), key: absent.key, name: absent.name, value: value,
                  several: several, menu: known ? addressOf(sel) : '', page: anywhere ? '' : here(),
                  subject: subject || '', anywhere: anywhere, held: sel.value, since: since };
    // Le même modèle re-choisi au même endroit : une seule attente, la dernière.
    store(stored().filter(function (e) {
      return !(e.key === entry.key && e.page === entry.page && e.subject === entry.subject);
    }).concat(entry));
    kept.push(entry);
    return entry;
  }

  /** L'utilisateur vient de choisir AUTRE CHOSE dans ce menu : ce qu'on y attendait se dira prêt, il ne
   *  se posera plus — même s'il revient ensuite au modèle d'avant. Un menu à cases ajoute ses choix. Rend
   *  de quoi l'annuler : une question refusée n'a rien choisi. */
  function chose(sel) {
    var subject = subjectOf(sel), choices = movesOf(sel).choices, address = addressOf(sel);
    choices[subject] = (choices[subject] || 0) + 1;
    var outdated = resumed.concat(kept).filter(function (e) {
      return !e.over && !e.several && e.menu && e.menu === address && e.subject === subject;
    });
    outdated.forEach(function (e) { amend(e, { menu: '' }); });
    return function () {
      choices[subject] -= 1;
      outdated.forEach(function (e) { if (!e.over) amend(e, { menu: address }); });
    };
  }

  /** Les choix de cette page, repris au chargement : leurs installations se suivent. */
  function resume() {
    resumed = stored().filter(function (e) { return !e.page || e.page === here(); });
    resumed.forEach(function (e) {
      if (e.ended && !e.menu) { forget(e); return; }       // un choix plus récent l'a remplacé
      if (e.ended) { settled[e.key] = { ok: true, model_key: e.key }; return; }
      asked[e.key] = true;
      if (e.since && (!since || e.since < since)) since = e.since;
    });
    if (Object.keys(asked).length) follow();
  }

  /** Un menu vient d'être rempli, ou une card de s'y montrer : est-ce celui d'un choix repris ? */
  function rejoin(sel) {
    var mine = resumed.filter(function (e) { return !e.over && !e.bound && e.menu && e.menu === addressOf(sel); });
    // La card du DERNIER choix se rouvre, une fois, au chargement : une card ouverte (d'un clic, en
    // arrivant du journal) ou qui s'ouvrira dès qu'elle sera chargée l'emporte, et rien ne s'ouvre plus
    // tard sans geste.
    var last = mine.filter(function (e) { return e.subject; }).pop();
    var queue = global.WamaQueue;
    if (last && !reopened && subjectOf(sel) !== null) {
      reopened = true;
      if (!global.WamaInspector.anyShown() && !(queue && queue.awaiting && queue.awaiting())) {
        global.WamaInspector.show(last.subject);
      }
    }
    if (sel.closest('[inert]')) return;      // il montre encore d'autres réglages ; les siens posés le diront
    mine.forEach(function (e) {
      if (subjectOf(sel) !== e.subject || (!e.several && sel.value !== e.held)) return;
      e.bound = true;
      awaitInstall(sel, e.value, { key: e.key, name: e.name }, e.several, stateOf(sel, e.several), e);
    });
  }

  // Un tour plus tard : la card dont on pose les réglages finit de se montrer d'abord.
  function rejoinSoon(sel) { if (resumed.length) setTimeout(function () { rejoin(sel); }, 0); }

  /** Finie sans que son menu se soit montré : la page finit de se charger, puis on le dit. Un réglage de
   *  l'assistant attend son menu, ici ou sur une autre page. */
  function endedUnseen(row) {
    resumed.forEach(function (e) {
      if (e.over || e.bound || e.key !== row.model_key) return;
      if (!row.ok) { forget(e); return; }
      if (e.anywhere && e.menu) {
        amend(e, { ended: true });
        return;
      }
      setTimeout(function () {
        if (e.over) return;
        forget(e);
        sayReady(e.name);
      }, e.menu ? MENUS_MS : 0);
    });
  }

  /** Une installation reprise que le serveur ne connaît pas (ou plus) : on cesse de l'attendre. */
  function dropUnknown(rows) {
    resumed.forEach(function (e) {
      if (e.over || e.ended || e.checked) return;
      e.checked = true;
      if (rows.some(function (r) { return r.model_key === e.key; })) return;
      delete asked[e.key];
      delete awaited[e.key];
      slotsOf(e.key).forEach(function (slot) { slot.remove(); });
      forget(e);
      toast('« ' + e.name + ' » : son installation n\'est plus suivie. Choisissez-le de nouveau.', 'info');
    });
  }

  /** Un geste sur un choix de modèle, AVANT la page (capture sur `window`) : un modèle absent ne
   *  l'atteint pas. Rend vrai si la question est posée. */
  function intercept(e) {
    var control = e.target;
    if (!control || !e.isTrusted) return false;
    var several = !!(control.getAttribute && control.getAttribute('data-several-kind') === 'model');
    if (control.tagName !== 'SELECT' && !(several && control.checked)) return false;
    var sel = select(control);
    if (!sel) return false;
    var value = several ? control.getAttribute('data-multiselect-value') : sel.value;
    var absent = absentOf(optionOf(sel, value));
    if (!absent) return false;
    if (several) control.checked = false;
    else sel.value = before.has(sel) ? before.get(sel) : (sel.options[0] || {}).value;
    e.stopImmediatePropagation();
    swallowed.add(control);
    setTimeout(function () { swallowed.delete(control); }, 0);
    if (asking) {
      if (asking !== absent.key) toast('« ' + absent.name + ' » : terminez d\'abord la demande en cours, ' +
        'puis choisissez-le de nouveau.', 'info');
      return true;
    }
    var undo = chose(sel);         // le dernier choix l'emporte sur un choix encore en attente
    ask(sel, value, absent, several, stateOf(sel, several)).then(function (went) {
      if (!went) undo();
      closed();
    }, function (err) { undo(); closed(); throw err; });
    return true;
  }

  function remember(e) {
    if (e.target && e.target.tagName === 'SELECT') before.set(e.target, e.target.value);
  }

  if (global.addEventListener) {
    ['pointerdown', 'keydown', 'focusin'].forEach(function (type) {
      global.addEventListener(type, remember, true);
    });
    global.addEventListener('input', intercept, true);
    global.addEventListener('wama:options-filled', function (e) {
      var sel = e.target;
      filling.add(sel);
      Promise.resolve().then(function () { filling.delete(sel); });
      rejoinSoon(sel);
    }, true);
    global.addEventListener('change', function (e) {
      if (e.target && swallowed.has(e.target)) {
        swallowed.delete(e.target);
        e.stopImmediatePropagation();
        return;
      }
      remember(e);
      if (!e.target || e.target.tagName !== 'SELECT' || filling.has(e.target)) return;
      if (e.isTrusted || e.wamaGesture) chose(e.target);
      else movesOf(e.target).card += 1;
      rejoinSoon(e.target);
    }, true);
    resume();
  }

  global.WamaModelInstall = {
    configure: configure, open: open, request: request, follow: follow, paint: paint,
    slotHtml: slotHtml, question: question, intercept: intercept,
  };
})(window);
