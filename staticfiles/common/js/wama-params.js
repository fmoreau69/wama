/*
 * wama-params.js — WamaParams : champs ÉDITABLES (réglages) d'une app dans toutes les surfaces
 * (modale item/batch, volet inspecteur) à partir d'un schéma (cf. params.py / param_schema.py).
 * Famille inspecteur : WamaInspector (panneau) · WamaParams (CE FICHIER, ÉDITABLE) · WamaDetails (READ-ONLY).
 *
 * But : une seule source → fin des divergences modale↔volet (markup dupliqué par template).
 * Le `context` gère les différences : 'item'/'batch' → inputs avec `name=` (POST de formulaire) ;
 * 'panel' → inputs avec `data-param=` (lus/écrits par l'inspecteur, pas de POST).
 *
 * API :
 *   WamaParams.render(container, schema, { context, values, optionsResolver })
 *   WamaParams.read(container)            -> { name: value }
 *   WamaParams.apply(container, values)   -> applique des valeurs
 *
 *   schema           : [ {name,type,label,help,default,choices,min,max,step,
 *                         contexts,options_source,show_if,advanced} ]  (Param.to_dict())
 *   optionsResolver  : (param) -> [ {value,label}, … ]  pour les options dynamiques
 *                      (param.options_source, ex. 'backends'). Optionnel.
 */
(function (global) {
  'use strict';

  function esc(s) {
    return (s == null ? '' : String(s)).replace(/[&<>"']/g, function (m) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m];
    });
  }

  // Attribut d'identité selon le contexte : name= (POST modale) ou data-param= (volet).
  function idAttr(ctx, name) {
    return ctx === 'panel' ? ('data-param="' + esc(name) + '"') : ('name="' + esc(name) + '"');
  }

  // ⚠ CHAÎNE de résolution (contrat depuis le 2026-09-01) : le resolver rend `null` pour dire
  // « cette clé n'est pas de ma famille » — on CONTINUE alors vers option_groups/choices au
  // lieu de rendre un select vide. Sans ce maillon, poser un resolver PAR DÉFAUT (registre
  // commun, cf. `render`) viderait `transcriber.backend` et les `voice_preset` du synthesizer
  // et de l'avatarizer : trois selects qui portent `options_source` ET des choices de repli
  // (mesuré avant le geste). Un `|| []` avalait cette distinction.
  function optionsFor(p, resolver) {
    if (p.options_source && typeof resolver === 'function') {
      try {
        const r = resolver(p);
        if (r) return r;
      } catch (e) { /* resolver fautif : on retombe sur le statique, jamais d'exception */ }
    }
    return (p.choices || []).map(function (c) { return { value: c[0], label: c[1] }; });
  }

  // UN SEUL rendu d'<option> et d'<optgroup> pour les DEUX chemins — le rendu SYNCHRONE
  // (`selectInnerHtml`) et la recharge ASYNCHRONE (`_bindOptionSources`). Jusqu'au 2026-09-22 ils
  // en avaient chacun un : l'asynchrone savait lire une option en PAIRE `[valeur, libellé]`
  // (la forme de `get_voice_groups`) et en posait les `data-*` ; le synchrone ne lisait que
  // `{value, label}` et ignorait les attributs. Mesuré dans V8 sur le fichier servi : des groupes
  // de voix rendus en synchrone donnaient `<option value="" selected></option>` — valeurs et
  // libellés VIDES, sans `data-language` —, réparés seulement quand la recharge arrivait. Et les
  // filtres qui lisent `data-language` (WamaModelCaps) voyaient, entre-temps, des options nues.
  //   o             : `[valeur, libellé]` OU `{value, label, disabled, title}`
  //                   `o.install` (2026-12-26) : le modèle n'est pas INSTALLÉ — ce que le serveur en dit
  //                   (`{key, name, size_gb, can_install}`) voyage en `data-install` ; le choisir pose
  //                   la question (`wama-model-install.js`)
  //   attrsByValue  : `g.attributes` — ce que l'option PORTE (ex. la langue d'une voix) → `data-*`
  //   selectedValue : valeur à présélectionner (le chemin synchrone ; l'asynchrone passe `undefined`)
  function optionHtml(o, attrsByValue, selectedValue) {
    const isPair = Array.isArray(o);
    const value = isPair ? o[0] : (o.value !== undefined ? o.value : o[0]);
    const label = isPair ? o[1] : (o.label !== undefined ? o.label : o[1]);
    // Grisage AUTOMATIQUE serveur (backend absent, 02/09) : l'option reste AFFICHÉE, non
    // sélectionnable, la raison en title — et se ré-autorise toute seule au prochain service.
    // `data-backend-missing` : le VERDICT SERVEUR, que le grisage CLIENT (wama-input-match, qui
    // réécrit disabled/title à chaque change) doit RESPECTER.
    const dis = (!isPair && o.disabled) ? ' disabled' : '';
    const tit = (!isPair && o.title) ? ' title="' + esc(o.title) + '"' : '';
    const dbm = (!isPair && o.disabled && o.title) ? ' data-backend-missing="' + esc(o.title) + '"' : '';
    const ins = (!isPair && o.install) ? ' data-install="' + esc(JSON.stringify(o.install)) + '"' : '';
    const attrs = (attrsByValue && attrsByValue[value]) || {};
    const data = Object.keys(attrs).filter(function (k) {
      return attrs[k] !== null && attrs[k] !== undefined && attrs[k] !== '';
    }).map(function (k) { return ' data-' + esc(k) + '="' + esc(String(attrs[k])) + '"'; }).join('');
    const sel = (String(value) === String(selectedValue)) ? ' selected' : '';
    return '<option value="' + esc(value) + '"' + sel + dis + tit + dbm + ins + data + '>' + esc(label) + '</option>';
  }

  // `data-group-key` : l'identité STABLE du groupe (`g.key`), le libellé n'étant qu'un texte
  // affiché. C'est par elle qu'un JS d'app retrouve un groupe (ex. « Mes voix », où le
  // synthesizer insère la voix qu'on vient de cloner) — plus par un `id` écrit à la main.
  function groupHtml(g, inner) {
    const key = g.key ? ' data-group-key="' + esc(g.key) + '"' : '';
    return '<optgroup label="' + esc(g.group || '') + '"' + key + '>' + inner + '</optgroup>';
  }

  // Contenu d'un <select> : gère le PLAT et les GROUPES (optgroup).
  // Source des groupes : (1) resolver renvoyant [{group, key?, options, attributes?}] (dynamique,
  // ex. voix par utilisateur), ou (2) p.option_groups statique [[libellé,[[v,l]]]].
  function selectInnerHtml(p, v, resolver) {
    function optEl(o) { return optionHtml(o, null, v); }
    let data = null;
    if (p.options_source && typeof resolver === 'function') {
      try { data = resolver(p); } catch (e) { data = null; }
    }
    if (data == null && p.option_groups) {
      data = p.option_groups.map(function (g) {
        return { group: g[0], options: (g[1] || []).map(function (c) { return { value: c[0], label: c[1] }; }) };
      });
    }
    if (data == null) {
      data = (p.choices || []).map(function (c) { return { value: c[0], label: c[1] }; });
    }
    const grouped = Array.isArray(data) && data.length && data[0] && data[0].options;
    if (grouped) {
      return data.map(function (g) {
        return groupHtml(g, (g.options || []).map(function (o) {
          return optionHtml(o, g.attributes, v);
        }).join(''));
      }).join('');
    }
    return (data || []).map(optEl).join('');
  }

  // dom_id / radio_name peuvent être une string (toutes surfaces) OU un objet { ctx: id }
  // pour scoper l'ID legacy PAR contexte (ex. panel='backendSelect', item='settingsBackend')
  // → on rend les DEUX surfaces depuis le même schéma sans collision d'ID dans la page.
  function perCtx(v, ctx) {
    if (v && typeof v === 'object') return v[ctx] || '';
    return v || '';
  }

  // ──────────────────────────────────────────────────────────────────────────────────────────
  // REGISTRY DE RENDERERS — vocabulaire FERMÉ de composants, mais EXTENSIBLE sans toucher au
  // moteur. Remplace la cascade `if (p.type === 'select') … else if (p.type === 'range') …` :
  // ajouter un type de champ était jusqu'ici une ÉDITION DE CE FICHIER COMMUN, donc impossible
  // depuis le codegen (templates_gen génère pourtant déjà l'appel à WamaParams.render) comme
  // depuis une app. Le déterminisme est INTACT : un schéma ne peut référencer qu'un type
  // ENREGISTRÉ (sinon repli texte), seule l'indirection change.
  //
  //   WamaParams.registerRenderer('mon-type', function (p, api) { return '<…>'; }, { … });
  //
  // Le renderer reçoit le param `p` (Param.to_dict()) et une `api` — TOUT ce dont il a besoin,
  // pour qu'un renderer défini HORS de ce fichier ait exactement les mêmes moyens qu'un natif :
  //   api.id        identifiant DOM résolu (dom_id legacy ou 'wp-{ctx}-{name}')
  //   api.idAttr    attribut d'identité PRÊT À POSER — name="…" (modale) ou data-param="…" (volet)
  //   api.ctx       'item' | 'batch' | 'panel'
  //   api.value     valeur courante (déjà repliée sur p.default)
  //   api.helpEl    <small> d'aide déjà rendu (help_html brut / help échappé)
  //   api.esc       échappement HTML — À UTILISER pour toute valeur venant du schéma
  //   api.options(p)            options plates [{value,label}] (choices ou optionsResolver)
  //   api.selectOptionsHtml(p)  <option>/<optgroup> prêts (plat ou groupé)
  //
  // Drapeaux (3ᵉ argument) — ce sont les CAPACITÉS du type, plus des `p.type === …` codés en dur
  // ailleurs dans le moteur (row, aide modèle, options async) :
  //   standalone    : le renderer rend TOUT (label + aide compris) → pas d'enveloppe label/aide
  //   noRow         : pas de <div class="wama-param"> autour (champ invisible)
  //   labelIsBlock  : le libellé est un <div> et non un <label for> (contrôle multi-éléments)
  //   helpInside    : le renderer place l'aide lui-même (infobulle) → pas de paragraphe d'aide
  //   emptyIsChoice : VIDE est un choix (« celui du modèle », « aléatoire »), pas une absence de valeur
  //                   — jumeau JS de `param_schema.EMPTY_IS_NONE_TYPES`
  //   modelHelp     : accepte l'aide MODÈLE dynamique (help_source → WamaModelHelp)
  //   optionSources : accepte le peuplement ASYNC des options (options_source → endpoint)
  const RENDERERS = {};

  function registerRenderer(type, fn, flags) {
    const r = { render: fn };
    if (flags) Object.keys(flags).forEach(function (k) { r[k] = flags[k]; });
    RENDERERS[type] = r;
    return r;
  }

  function rendererFor(type) {
    return RENDERERS[type] || RENDERERS.text;
  }

  // Un TYPE déclare-t-il telle capacité ? (remplace les `p.type === 'select'` du moteur)
  function typeSupports(type, flag) {
    const r = RENDERERS[type];
    return !!(r && r[flag]);
  }

  // ── Renderers natifs (le vocabulaire fermé actuel — HTML inchangé) ─────────────────────────

  // Champ porteur (ex. media_type d'un job) : invisible, mais lisible par read() et par les
  // conditions show_if {field: '<ce nom>'}. Rendu sans wrapper visible (cf. render()).
  // Une valeur en LISTE (2026-10-18) veut dire « l'une de » : la nature encore inconnue de ce que
  // recevra un nœud du Studio (image OU vidéo). Elle s'écrit jointe par « | », marquée
  // `data-any-of` : les conditions la relisent en liste (`met`), le jumeau serveur aussi
  // (`param_schema._show_if_met`).
  registerRenderer('hidden', function (p, api) {
    const v = api.value;
    const many = Array.isArray(v);
    // `carried` (2026-12-20) : la commande d'une condition, PORTÉE par la ⚙ d'une étape sans être
    // l'un de ses réglages (`scopedSchema`) — lue par les conditions, jamais postée (`read`).
    return '<input type="hidden" id="' + api.id + '" ' + api.idAttr +
      (many ? ' data-any-of="1"' : '') + (p.carried ? ' data-carried="1"' : '') +
      ' value="' + esc(many ? v.join('|') : (v != null ? v : '')) + '">';
  }, { standalone: true, noRow: true });

  registerRenderer('toggle', function (p, api) {
    const id = api.id, idA = api.idAttr, v = api.value;
    const on = switchShown(v);      // allumé, ou tenant ses deux états (`Param.several`)
    const tic = p.icon ? '<i class="fas ' + esc(p.icon) + ' me-1"></i>' : '';
    // pills=[off,on] : sélecteur segmenté (2 radios btn-check) — read()/show_if voient la même
    // valeur 'true'/'false' qu'un switch (radios de même name → la cochée gagne dans read()).
    if (Array.isArray(p.pills) && p.pills.length === 2) {
      // item : idA porte déjà name="…" (groupe les radios) ; panel : idA = data-param → name explicite.
      const rname = idA.indexOf('name=') === 0 ? '' : ' name="' + id + '-seg"';
      const seg = ['false', 'true'].map(function (val, i) {
        const rid = id + '-' + val;
        const it = p.pills[i];                          // "libellé" ou {label, icon}
        const plab = (it && typeof it === 'object') ? it.label : it;
        const pic = (it && typeof it === 'object' && it.icon)
          ? '<i class="fas ' + esc(it.icon) + ' me-1"></i>' : '';
        return '<input type="radio" class="btn-check" id="' + rid + '" ' + idA + rname +
          ' value="' + val + '"' + ((on ? 'true' : 'false') === val ? ' checked' : '') + '>' +
          '<label class="btn btn-outline-primary" for="' + rid + '">' + pic + esc(plab) + '</label>';
      }).join('');
      return (p.label ? '<div class="form-label small mb-1">' + tic + esc(p.label) + '</div>' : '') +
        '<div class="btn-group wama-param-pills w-100" role="group">' + seg + '</div>' + api.helpEl;
    }
    const checked = on ? 'checked' : '';
    return '<div class="form-check form-switch">' +
      '<input class="form-check-input" type="checkbox" id="' + id + '" ' + idA + ' ' + checked + '>' +
      '<label class="form-check-label" for="' + id + '">' + tic + esc(p.label) + '</label></div>' +
      _bothHtml(id, p, v) +
      api.helpEl;   // l'aide du toggle (manquait → bug corrigé)
  }, { standalone: true });

  // ── Sources d'options ADOSSÉES À LA MÉDIATHÈQUE (2026-09-30) ─────────────────────────────
  // Un select dont les options SONT des assets de la médiathèque (les voix : `sa_`/`ua_`) reçoit,
  // d'office, un bouton qui ouvre la fenêtre commune (`MediaPicker`) sur SA nature : écouter,
  // AJOUTER (fichier ou micro) puis choisir, sans quitter l'app. Déclaré ICI par source, jamais
  // par app : tout champ `options_source: 'voices'` — volet et modale du synthesizer, modale de
  // l'avatarizer, nœud du Studio — l'a sans une ligne de plus. `optionFor(asset)` traduit l'asset
  // choisi en option du champ (`{value, group, groupLabel, label}`).
  var LIBRARY_SOURCES = {
    voices: { nature: 'voice', category: 'audio',
              optionFor: function (a) {
                return global.WamaModelCaps && WamaModelCaps.voiceOptionFor
                  ? WamaModelCaps.voiceOptionFor(a) : null;
              } },
  };

  // ── UN SEUL MOYEN, AUCUN CHOIX PROPOSÉ (Fabien, 2026-12-14, ROUTE §10.6 5.5) ────────────────
  // Un menu qui n'a qu'une entrée ne propose pas de choix : la LIGNE du réglage reste (libellé,
  // place), le menu laisse la place au NOM du moyen — « Copisteria », et la même description que
  // sous un menu (Fabien, 2026-12-14 : « la seule différence, c'est menu déroulant ou pas »). Le <select> reste
  // dans le formulaire, masqué : sa valeur part comme avant, et un second moyen rend le menu sans
  // rien migrer. Les choix du CATALOGUE sont tranchés par le serveur, pour le compte qui demande
  // (`sole` de l'endpoint, `param_schema.sole_means`), qui dit aussi quelles valeurs tenues mènent
  // à ce moyen (`held` : lui, et « auto » si le tirage le retient) ; les choix FIXES d'un schéma, qui
  // ne dépendent d'aucun compte, par ce jumeau — même règle : un moyen est une option qu'on peut
  // retenir, toute option qui n'est pas grisée (l'« auto » d'une liste fixe est un choix).
  function soleMeans(options) {
    var means = (options || []).map(function (o) {
      return Array.isArray(o) ? { value: o[0], label: o[1] } : o;
    }).filter(function (o) { return !o.disabled; });
    return means.length === 1 ? { value: String(means[0].value), label: String(means[0].label) } : null;
  }

  var SOLE_TITLE = 'Un seul moyen pour ce réglage : le menu reviendra quand un second sera disponible.';
  var SOLE_CLASS = 'wp-sole-means form-control-plaintext form-control-sm py-0';
  // Le marqueur d'un select à moyen unique : il porte CE moyen, que lisent ceux qui demandent « quel
  // modèle ? » (bornes, tailles, besoins, aide de modèle : `heldMeans`). Les conditions d'affichage,
  // elles, lisent la valeur TENUE, comme sous un menu : rien d'autre ne change (le curseur de qualité
  // reste affiché — Fabien, 2026-12-14, qui retire l'étape 2). La valeur ENVOYÉE reste celle du select.
  var SOLE_ATTR = 'data-sole-value';

  function _isSole(el) {
    return !!(el && el.getAttribute && el.getAttribute(SOLE_ATTR) !== null);
  }

  // LE modèle que le select désigne, pour tout lecteur de « quel modèle ? » (condition d'affichage,
  // bornes `cap_from`, tailles, besoins d'un process, aide de modèle) : le moyen unique s'il est posé,
  // sinon la valeur tenue. Une seule lecture — la valeur ENVOYÉE reste `sel.value` (`read`).
  // Calculée sur la valeur DU MOMENT (la dernière réponse de l'endpoint, `_wpSole`), jamais sur le
  // seul marqueur : un lecteur appelé avant que la phrase soit re-jugée (ordre des écouteurs) lit
  // juste quand même. Un réglage tenu au lot (`dataset.unset`) se lit tel qu'il est.
  function heldMeans(sel) {
    if (!sel) return undefined;
    if (sel._wpSole !== undefined) {
      var sole = (sel.dataset && sel.dataset.unset) ? null : _soleHeld(sel._wpSole, sel.value);
      return sole ? sole.value : sel.value;
    }
    return _isSole(sel) ? sel.getAttribute(SOLE_ATTR) : sel.value;
  }

  function _soleText(sole) { return sole.label; }

  // La phrase d'un select porte l'id du select suivi de `-sole` : retrouvée sans ambiguïté, jamais
  // celle d'un réglage voisin. Un `<output>` (zone de résultat d'un formulaire) qui porte le nom du
  // réglage : le `<label for>` vise le select CACHÉ, un lecteur d'écran lirait la phrase sans dire
  // de quel réglage elle parle (revérification du 2026-12-14, écart C7).
  function _soleSpoken(label, sole) {
    return (label ? String(label).trim() + ' : ' : '') + _soleText(sole);
  }
  function _soleLineHtml(sole, selectId, label) {
    return '<output class="' + SOLE_CLASS + '" id="' + esc(selectId + '-sole') + '" for="' +
      esc(selectId) + '" title="' + esc(SOLE_TITLE) + '" aria-label="' +
      esc(_soleSpoken(label, sole)) + '">' + esc(_soleText(sole)) + '</output>';
  }

  // Le moyen unique que la valeur TENUE désigne, sinon null : une autre valeur (une option grisée
  // qu'un élément tient encore, un « auto » que le tirage ne mène pas à ce moyen) garde le menu —
  // la phrase dirait un moyen que le formulaire n'envoie pas.
  function _soleHeld(sole, held) {
    if (!sole) return null;
    return (sole.held || [sole.value]).map(String).indexOf(String(held)) >= 0 ? sole : null;
  }

  // Le même geste après une recharge asynchrone : la liste d'un compte, d'un mode, peut gagner ou
  // perdre son second moyen — le menu revient alors, la phrase se retire. Un réglage TENU (les
  // éléments d'un lot ne le partagent pas, `holdField`) garde son menu : c'est par lui qu'on aligne.
  function _showSoleMeans(sel, sole) {
    var byId = function (suffix) {
      return sel.id && document.getElementById ? document.getElementById(sel.id + suffix) : null;
    };
    var line = sel._wpSoleLine || byId('-sole');
    // L'aide FIXE du réglage (`help`, rendue sous le contrôle — `controlHtml`) parle du choix : elle
    // se tait sous la phrase, et revient avec le menu (Fabien, 2026-12-14 : « masque l'aide »).
    var hint = byId('-hint');
    if (sole && sel.dataset && sel.dataset.unset) sole = null;
    if (hint) hint.hidden = !!sole;
    if (!sole) {
      if (line) line.hidden = true;
      // Le select d'un choix à plusieurs valeurs reste caché : sa liste à cocher le montre.
      if (_isSole(sel)) { sel.hidden = _isSeveral(sel); sel.removeAttribute(SOLE_ATTR); }
      return;
    }
    if (!line) {
      if (typeof document.createElement !== 'function' || !sel.insertAdjacentElement) return;
      line = document.createElement('output');
      line.className = SOLE_CLASS;
      line.title = SOLE_TITLE;
      if (sel.id) { line.id = sel.id + '-sole'; line.setAttribute('for', sel.id); }
      sel.insertAdjacentElement('afterend', line);
    }
    sel._wpSoleLine = line;
    line.textContent = _soleText(sole);
    var named = sel.labels && sel.labels.length ? sel.labels[0].textContent : '';
    line.setAttribute('aria-label', _soleSpoken(named, sole));
    line.hidden = false;
    sel.hidden = true;
    sel.setAttribute(SOLE_ATTR, sole.value);
  }

  // La décision RE-JUGÉE sur la valeur du moment (revérification à neuf du 2026-12-14, écarts 1-2) :
  // `sel._wpSole` garde la dernière réponse de l'endpoint (`sole`, avec `held`), et chaque valeur
  // posée après le remplissage — un geste, une card inspectée (`apply`, l'inspecteur), une prévision
  // rafraîchie — repasse par la même règle. Rend vrai si le marqueur a changé.
  function _judgeSole(sel) {
    if (!sel || sel._wpSole === undefined) return false;
    var before = _isSole(sel) ? sel.getAttribute(SOLE_ATTR) : null;
    _showSoleMeans(sel, _soleHeld(sel._wpSole, sel.value));
    return (_isSole(sel) ? sel.getAttribute(SOLE_ATTR) : null) !== before;
  }

  // ── PLUSIEURS VALEURS d'un choix à valeur unique (`Param.several`, livrable 5 du plan d'essais,
  // 2026-12-23) ─────────────────────────────────────────────────────────────────────────────────
  // Décision de Fabien du 2026-12-23 : UN menu — « Auto (un modèle) », « Auto (plusieurs modèles) »
  // et les modèles qu'on COCHE ; ce qu'on coche dit ce qui se passera (un modèle : comme avant ;
  // plusieurs, ou l'auto à plusieurs : un plan d'essais). Le <select> reste l'UNIQUE porteur de la
  // valeur — son nom, `read`, et tout ce qui demande « quel modèle ? » (`heldMeans`, l'aide, les
  // bornes, les conditions) ; la liste à cocher, la forme compacte d'une multi-sélection (étiquettes,
  // recherche, ▾), n'en est que la VUE, refaite de ses options à chaque remplissage. Une liste se
  // tient dans le select par une option CACHÉE dont la valeur est son JSON : `read` la poste, le
  // serveur la relit (`param_schema.posted_several` — une liste d'un modèle est ce modèle,
  // `["auto"]` l'auto à plusieurs modèles). Une valeur que les options ne portent pas a sa case, comme
  // dans toute multi-sélection : la perdre au premier geste changerait le réglage sans le dire.
  //
  // 2026-12-26 (Fabien : « la voie 1 », plusieurs valeurs de TOUT réglage à valeur unique, comme les
  // modèles) : un choix FIXE — hors catalogue — tient plusieurs valeurs par la même vue, SOBRE
  // (`data-several="plain"`) : son « auto » est une valeur comme une autre, les deux lignes « Auto »
  // et les mots « modèle » restent aux choix du catalogue. Jumeau serveur : `posted_several`
  // (`options_source == 'catalog'`).
  var SEVERAL_ATTR = 'data-several';
  var SEVERAL_PLAIN = 'plain';
  var SEVERAL_OPTION = 'data-several-option';
  var AUTO_VALUE = 'auto';

  /** Le select d'un choix à plusieurs valeurs (rendu par le renderer `select` ci-dessous). */
  function _isSeveral(el) {
    return !!(el && el.hasAttribute && el.hasAttribute(SEVERAL_ATTR));
  }

  /** Un choix FIXE à plusieurs valeurs : pas de ligne « Auto », pas de tirage de modèles. */
  function _isPlainSeveral(el) {
    return !!(el && el.getAttribute && el.getAttribute(SEVERAL_ATTR) === SEVERAL_PLAIN);
  }

  /** Le JSON d'une LISTE de valeurs (une liste, ou le texte JSON d'une liste), sinon null. Pure. */
  function severalText(v) {
    var list = v;
    if (typeof v === 'string' && v.trim().charAt(0) === '[') {
      try { list = JSON.parse(v); } catch (e) { return null; }
    }
    return Array.isArray(list) ? JSON.stringify(list.map(String)) : null;
  }

  /** Les valeurs d'une liste (son JSON, ou la liste), sinon null. Pure. */
  function severalList(v) {
    var text = severalText(v);
    return text === null ? null : JSON.parse(text);
  }

  /** Ce que choisit une valeur : `one` (l'auto à un modèle), `many` (l'auto à plusieurs), `models`
   *  (les modèles désignés, dans l'ordre). `plain` : un choix fixe — toute valeur, « auto » comprise,
   *  est une valeur désignée. Pure. */
  function severalState(v, plain) {
    var list = severalList(v);
    if (plain) {
      return { one: false, many: false,
               models: list || ((v === null || v === undefined || v === '') ? [] : [String(v)]) };
    }
    if (list) {
      return { one: false, many: list.indexOf(AUTO_VALUE) !== -1,
               models: list.filter(function (x) { return x !== AUTO_VALUE; }) };
    }
    if (String(v) === AUTO_VALUE) return { one: true, many: false, models: [] };
    return { one: false, many: false,
             models: (v === null || v === undefined || v === '') ? [] : [String(v)] };
  }

  /** La valeur que tient un choix — l'inverse de `severalState` : « auto », un modèle, ou le JSON
   *  d'une liste (`"auto"` en dernier pour l'auto à plusieurs). null : rien de choisi. Pure. */
  function severalValue(state) {
    if (state.one) return AUTO_VALUE;
    var list = state.models.slice();
    if (state.many) list.push(AUTO_VALUE);
    if (!list.length) return null;
    return (list.length === 1 && !state.many) ? list[0] : JSON.stringify(list);
  }

  /** Le choix après le geste sur une case — `kind` : 'one', 'many' ou la valeur d'un modèle ; `on` :
   *  la case est cochée. L'auto à un modèle exclut tout le reste ; cocher un modèle ou l'auto à
   *  plusieurs le retire. null : il ne resterait rien (l'appelant revient à l'auto à un modèle quand le
   *  menu l'offre, sinon garde la valeur d'avant). Pure. */
  function severalPick(state, kind, on) {
    if (kind === 'one') return on ? { one: true, many: false, models: [] } : null;
    var next = { one: false, many: state.many, models: state.models.slice() };
    if (kind === 'many') next.many = !!on;
    else {
      var at = next.models.indexOf(String(kind));
      if (on && at === -1) next.models.push(String(kind));
      if (!on && at !== -1) next.models.splice(at, 1);
    }
    return (next.many || next.models.length) ? next : null;
  }

  /** Ce que dira le lancement, sous le menu (Q3 du 2026-12-09) : rien pour un seul modèle. `combines` :
   *  le réglage COMBINE son « Auto (plusieurs modèles) » dans la card (`Param.auto_combines`,
   *  2026-12-23 — l'Anonymizer : plusieurs détecteurs par objet, unis en une tâche). Pure. */
  function severalNote(state, combines, plain) {
    if (plain) {
      return state.models.length > 1
        ? 'Au lancement : une variation par valeur cochée — croisée avec les autres réglages qui en ' +
          'tiennent plusieurs —, puis la « Meilleure version ».' : '';
    }
    if (state.many && combines) {
      return 'Au lancement : ' + (state.models.length
        ? 'une variation par modèle coché, et une qui combine ' : 'la card combine ') +
        'les meilleurs modèles de chaque objet, en nombre selon le curseur Rapide ↔ Qualité' +
        (state.models.length ? ' — puis la « Meilleure version ».' : '.');
    }
    if (state.many) {
      return 'Au lancement : ' + (state.models.length ? 'les modèles cochés, et ' : '') +
        'les meilleurs modèles de moteurs différents, en nombre selon le curseur Rapide ↔ Qualité — ' +
        'une variation par modèle, puis la « Meilleure version ».';
    }
    return state.models.length > 1
      ? 'Au lancement : une variation par modèle, puis la « Meilleure version ».' : '';
  }

  /** Les options d'un select, dans l'ordre, avec leur groupe — sans l'option cachée d'une liste. */
  function _severalOptions(sel) {
    var out = [];
    Array.prototype.forEach.call(sel.options || [], function (o) {
      if (o.hasAttribute(SEVERAL_OPTION) || (_isHeld(o) && !o.value)) return;
      var g = o.parentNode && o.parentNode.tagName === 'OPTGROUP' ? o.parentNode.label : '';
      out.push({ value: o.value, label: o.textContent, disabled: o.disabled,
                 title: o.title || o.getAttribute('data-backend-missing') || '', group: g });
    });
    return out;
  }

  function _severalOptionLabel(sel, text) {
    var labels = {};
    _severalOptions(sel).forEach(function (o) { labels[o.value] = o.label; });
    var state = severalState(text, _isPlainSeveral(sel));
    return state.models.map(function (m) { return labels[m] || m; })
      .concat(state.many ? ['Auto (plusieurs modèles)'] : []).join(' + ');
  }

  /** L'option CACHÉE qui tient la liste `text` (JSON) dans le select — les autres retirées ; `text`
   *  null les retire toutes. */
  function _ensureSeveralOption(sel, text) {
    var held = false;
    Array.prototype.slice.call(sel.querySelectorAll('option[' + SEVERAL_OPTION + ']')).forEach(function (o) {
      if (o.value === text) held = true; else o.remove();
    });
    if (text === null || held || typeof document.createElement !== 'function') return;
    var opt = document.createElement('option');
    opt.value = text;
    opt.hidden = true;
    opt.setAttribute(SEVERAL_OPTION, '1');
    opt.textContent = _severalOptionLabel(sel, text);
    sel.appendChild(opt);
  }

  function _severalRowHtml(id, n, o, checked, kind) {
    var rid = id + '-several-' + n;
    return '<div class="form-check"' + (o.title ? ' title="' + esc(o.title) + '"' : '') + '>' +
      '<input class="form-check-input" type="checkbox" id="' + rid + '" data-multiselect-value="' +
      esc(o.value) + '" data-several-kind="' + esc(kind) + '"' + (checked ? ' checked' : '') +
      (o.disabled ? ' disabled' : '') + '>' +
      '<label class="form-check-label" for="' + rid + '">' + esc(o.label) + '</label></div>';
  }

  function _severalBoxHtml(id, p, plain) {
    var what = plain ? 'une valeur' : 'un modèle';
    return '<div class="wama-param-multiselect is-compact wama-several" data-several-for="' + id + '"' +
      (p.auto_combines ? ' data-auto-combines="1"' : '') +
      ' data-empty-label="' + esc(p.empty_label || 'Rien de choisi') + '">' +
      '<div class="wama-multi-picked"></div>' +
      '<div class="input-group input-group-sm">' +
      '<input type="text" class="form-control" data-multiselect-search autocomplete="off"' +
      ' placeholder="Ajouter ' + what + '…" aria-label="Chercher ' + what + ' à ajouter">' +
      '<button type="button" class="btn btn-outline-secondary" data-multiselect-all' +
      ' aria-expanded="false" title="Voir tous les choix"><i class="fas fa-chevron-down"></i></button></div>' +
      '<div class="wama-multi-list" hidden></div>' +
      '<div class="form-text small wama-several-note" hidden></div></div>';
  }

  /** La VUE refaite depuis le select : ses options (grisées comme lui), la valeur qu'il tient. */
  function _paintSeveral(box, sel) {
    var plain = _isPlainSeveral(sel);
    var state = severalState(sel.value, plain);
    var id = sel.id || 'several', n = 0, groups = [], byGroup = {}, hasAuto = false, offered = {};
    _severalOptions(sel).forEach(function (o) {
      if (!plain && o.value === AUTO_VALUE) { hasAuto = true; return; }
      offered[o.value] = true;
      var g = byGroup[o.group];
      if (!g) { g = byGroup[o.group] = { group: o.group, options: [] }; groups.push(g); }
      g.options.push(o);
    });
    var autos = hasAuto
      ? _severalRowHtml(id, n++, { value: AUTO_VALUE, label: 'Auto (un modèle)' }, state.one, 'one') +
        _severalRowHtml(id, n++, { value: AUTO_VALUE, label: 'Auto (plusieurs modèles)' }, state.many, 'many')
      : '';
    var own = state.models.filter(function (m) { return !offered[m]; });
    var html = (autos ? '<div class="wama-multi-group"><div class="wama-multi-group-body">' + autos + '</div></div>' : '') +
      (own.length ? '<div class="wama-multi-group" data-own-values="1"><div class="wama-multi-group-body">' +
        own.map(function (m) { return _severalRowHtml(id, n++, { value: m, label: m }, true, 'model'); }).join('') +
        '</div></div>' : '') +
      groups.map(function (g) {
        return '<div class="wama-multi-group">' +
          (g.group ? '<div class="wama-multi-group-title">' + esc(g.group) + '</div>' : '') +
          '<div class="wama-multi-group-body">' + g.options.map(function (o) {
            return _severalRowHtml(id, n++, o, state.models.indexOf(o.value) !== -1, 'model');
          }).join('') + '</div></div>';
      }).join('');
    var list = box.querySelector('.wama-multi-list');
    if (list) list.innerHTML = html;
    var note = box.querySelector('.wama-several-note');
    if (note) {
      note.textContent = severalNote(state, box.getAttribute('data-auto-combines') === '1', plain);
      note.hidden = !note.textContent;
    }
    // Un seul moyen pour ce compte (`_showSoleMeans`) : la phrase dit le choix, la vue se retire.
    box.hidden = _isSole(sel);
    _filterPickList(box);
    _paintPicked(box);
  }

  /** Un geste sur une case ÉCRIT la valeur du select, qui la dit (`change`) comme un menu : un seul
   *  évènement pour le champ, celui de son porteur. */
  function _bindSeveral(container) {
    container.querySelectorAll('[data-several-for]').forEach(function (box) {
      var sel = document.getElementById(box.getAttribute('data-several-for'));
      if (!sel || box._wpSeveral) return;
      box._wpSeveral = true;
      var paint = function () { _paintSeveral(box, sel); };
      box._wpPaint = paint;
      box.addEventListener('change', function (e) {
        var inp = e.target;
        if (!inp || !inp.getAttribute || !inp.getAttribute('data-several-kind')) return;
        e.stopPropagation();
        var kind = inp.getAttribute('data-several-kind');
        var plain = _isPlainSeveral(sel);
        var next = severalPick(severalState(sel.value, plain),
                               kind === 'model' ? inp.getAttribute('data-multiselect-value') : kind, inp.checked);
        // Un choix fixe dont on décoche la dernière valeur garde celle d'avant : rien ne le remplace.
        var hasAuto = !plain && _severalOptions(sel).some(function (o) { return o.value === AUTO_VALUE; });
        var value = next ? severalValue(next) : (kind !== 'one' && hasAuto ? AUTO_VALUE : null);
        if (value === null) { paint(); return; }
        _ensureSeveralOption(sel, severalText(value));
        sel.value = value;
        paint();
        sel.dispatchEvent(gestureEvent('change'));
      });
      sel.addEventListener('change', paint);
      sel.addEventListener('wama:options-filled', paint);
      // Le grisage des options (appariement des entrées, moteur absent) se pose sur le select, après
      // coup et sans évènement : la vue le suit.
      if (global.MutationObserver) {
        var queued = false;
        new MutationObserver(function () {
          if (queued) return;
          queued = true;
          Promise.resolve().then(function () { queued = false; paint(); });
        }).observe(sel, { childList: true, subtree: true, attributes: true,
                          attributeFilter: ['disabled', 'title'] });
      }
      _bindCompact(box);
      paint();
    });
  }

  // ── UNE CASE « AVEC ET SANS » (`Param.several` d'un interrupteur, 2026-12-26) ─────────────────
  // Plusieurs valeurs d'un interrupteur, ce sont ses deux états. La case reste l'UNIQUE porteuse du
  // réglage (son nom, les conditions, le verrou d'une étape imposée) ; une seconde case, sans nom,
  // lui fait tenir les deux (`_wpBoth`) : `read` poste alors la liste, que le serveur relit
  // (`param_schema.posted_several` — chaque valeur dans le type du réglage). Tenant les deux,
  // l'interrupteur se montre allumé : ce qui dépend de lui reste réglable, une variation s'en sert.
  var BOTH_ATTR = 'data-several-both';
  var BOTH_VALUE = '[true,false]';
  var BOTH_LABEL = 'Essayer avec et sans';
  var BOTH_NOTE = 'Au lancement : une variation avec, une variation sans — croisées avec les autres ' +
    'réglages qui tiennent plusieurs valeurs —, puis la « Meilleure version ».';

  function _isOn(v) { return v === true || v === 'true' || v === 1 || v === '1'; }

  /** Les deux états d'un interrupteur tenus ENSEMBLE : une liste (ou son JSON) qui porte un état
   *  allumé et un état éteint. Pure. */
  function holdsBoth(v) {
    var list = v;
    if (typeof v === 'string' && v.trim().charAt(0) === '[') {
      try { list = JSON.parse(v); } catch (e) { return false; }
    }
    return Array.isArray(list) && list.some(_isOn) && list.some(function (x) { return !_isOn(x); });
  }

  /** L'état MONTRÉ d'un interrupteur : allumé, ou tenant les deux. Pure. */
  function switchShown(v) { return _isOn(v) || holdsBoth(v); }

  /** La seconde case d'un interrupteur qui peut tenir ses deux états ('' sinon). */
  function _bothHtml(id, p, value) {
    if (!p || !p.several) return '';
    return '<div class="form-check wama-several-both" title="' + esc(BOTH_NOTE) + '">' +
      '<input class="form-check-input" type="checkbox" id="' + id + '-both" ' + BOTH_ATTR + '="' + id + '"' +
      (holdsBoth(value) ? ' checked' : '') + '>' +
      '<label class="form-check-label small" for="' + id + '-both">' + BOTH_LABEL + '</label></div>';
  }

  /** Pose l'état MONTRÉ d'un interrupteur — sur la valeur gardée de l'utilisateur quand une étape
   *  l'impose (`_settleImposed`). */
  function _showSwitch(box, on) {
    if (box._wpUserChecked !== undefined) box._wpUserChecked = on;
    else box.checked = on;
  }

  function _bindBoth(container) {
    container.querySelectorAll('[' + BOTH_ATTR + ']').forEach(function (both) {
      var box = document.getElementById(both.getAttribute(BOTH_ATTR));
      if (!box || both._wpBothBound) return;
      both._wpBothBound = true;
      box._wpBoth = both.checked;
      box._wpBothBox = both;
      both.addEventListener('change', function (e) {
        e.stopPropagation();        // la seconde case n'est pas un réglage : l'interrupteur le dit
        box._wpBoth = both.checked;
        if (both.checked) _showSwitch(box, true);
        box.dispatchEvent(gestureEvent('change'));
      });
      // Un geste sur l'interrupteur lui-même choisit UN état : il ne tient plus les deux.
      box.addEventListener('change', function (e) {
        if (!e || !e.isTrusted || !box._wpBoth) return;
        box._wpBoth = false;
        both.checked = false;
      });
    });
  }

  registerRenderer('select', function (p, api) {
    const lib = p.options_source && LIBRARY_SOURCES[p.options_source];
    // Choix FIXES (ou d'une donnée de page) : tranchés ici ; ceux d'un endpoint le sont à leur
    // arrivée (`_bindOptionSources`), sur la liste du compte.
    const fetched = !!(p.options_source && OPTION_SOURCES[p.options_source]);
    let soleOpts = [];
    if (!fetched && !lib) _choiceGroups(p, api).forEach(function (g) { soleOpts = soleOpts.concat(g.options); });
    const sole = soleOpts.length ? soleMeans(soleOpts) : null;
    // Plusieurs valeurs possibles : le select, caché, porte la valeur ; la liste à cocher la montre.
    const several = !!p.several && !lib && !sole;
    const plain = several && p.options_source !== 'catalog';
    const held = several ? severalText(api.value) : null;
    const select = '<select class="form-select form-select-sm" id="' + api.id + '" ' + api.idAttr +
      (lib ? ' data-library-source="' + esc(p.options_source) + '"' : '') +
      (several ? ' ' + SEVERAL_ATTR + '="' + (plain ? SEVERAL_PLAIN : '1') + '" hidden' : '') +
      (sole ? ' hidden ' + SOLE_ATTR + '="' + esc(sole.value) + '"' : '') + '>' +
      api.selectOptionsHtml(p) +
      // L'option qui tient une liste passe par le rendu UNIQUE d'une option (`optionHtml`).
      (held ? optionHtml([held, severalList(held).join(' + ')],
                         (function () { var a = {}; a[held] = { 'several-option': '1' }; return a; })(),
                         held) : '') + '</select>';
    if (sole) { api.sole = true; return select + _soleLineHtml(sole, api.id, p.label); }
    if (several) return select + _severalBoxHtml(api.id, p, plain);
    if (!lib) return select;
    return '<div class="input-group input-group-sm">' + select +
      '<button type="button" class="btn btn-outline-secondary" data-library-pick="' + api.id + '"' +
      ' title="Médiathèque : écouter, ajouter (fichier ou micro), choisir">' +
      '<i class="fas fa-photo-video"></i></button></div>';
  }, { modelHelp: true, optionSources: true });

  // ── GESTE ou REMPLISSAGE ? (2026-10-12) ───────────────────────────────────────────────────
  // Le moteur émet lui-même des `change` : à chaque recharge des options d'un select (pour que
  // l'appariement et les filtres se rejouent), et quand une fenêtre (médiathèque) pose une valeur
  // CHOISIE par l'utilisateur. Un consommateur qui ENREGISTRE ce qu'on règle — le graphe du
  // Studio, et son historique d'annulation — doit distinguer les deux : un remplissage n'est pas
  // une décision, un choix dans la médiathèque en est une, alors que ni l'un ni l'autre n'est un
  // évènement « de confiance » du navigateur. Les émissions qui portent un choix sont marquées
  // (`gestureEvent`) ; `isGesture(e)` répond pour tous les cas.
  function gestureEvent(type) {
    const e = new Event(type, { bubbles: true });
    e.wamaGesture = true;
    return e;
  }

  function isGesture(e) {
    return !!(e && (e.isTrusted || e.wamaGesture));
  }

  /** Un choix fait par un BOUTON (graine tirée, voix ou fichier de la médiathèque, clic sur une frise) :
   *  la page n'en voit aucun évènement « de confiance ». Dit comme un geste, et enregistré par le volet
   *  (`wama:user-edit`) — le 🎲 montrait une graine que la card ne recevait pas (2026-12-26). */
  function tellChoice(field) {
    field.dispatchEvent(gestureEvent('change'));
    field.dispatchEvent(new CustomEvent('wama:user-edit', { bubbles: true }));
  }

  // Pose l'option (l'insère dans son groupe si le select ne la connaît pas encore — une voix
  // qu'on vient d'ajouter), la choisit, et le DIT (`change`) : appariement, grisage des moteurs
  // et puce de la voix clonée écoutent ce select comme s'il avait été choisi à la main.
  function _selectLibraryOption(select, o) {
    let opt = Array.prototype.find.call(select.options, function (x) { return x.value === o.value; });
    if (!opt) {
      let group = select.querySelector('optgroup[data-group-key="' + o.group + '"]');
      if (!group) {
        group = document.createElement('optgroup');
        group.label = o.groupLabel || o.group;
        group.setAttribute('data-group-key', o.group);
        select.appendChild(group);
      }
      opt = document.createElement('option');
      opt.value = o.value;
      opt.textContent = o.label;
      if (o.language) opt.setAttribute('data-language', o.language);
      group.appendChild(opt);
      // Les options ont changé : le dire comme la recharge commune le dit — les filtres de
      // capacité se rejouent (une voix clonée ne reste pas offerte sous un moteur qui ne clone pas).
      select.dispatchEvent(new CustomEvent('wama:options-filled', { bubbles: true }));
    }
    select.value = o.value;
    tellChoice(select);   // l'utilisateur l'a CHOISIE dans la fenêtre
  }

  // UN écouteur délégué pour toutes les surfaces (volet, modales rendues à la volée). Gardé : une
  // double inclusion du fichier ouvrirait deux fenêtres par clic (bug déjà vécu, `base.html`).
  if (!global.__wamaLibraryPickBound) document.addEventListener('click', function (e) {
    const btn = e.target.closest && e.target.closest('[data-library-pick]');
    if (!btn) return;
    const select = document.getElementById(btn.getAttribute('data-library-pick'));
    const lib = select && LIBRARY_SOURCES[select.getAttribute('data-library-source')];
    if (!lib || !global.MediaPicker) return;
    MediaPicker.open({
      type: lib.category, prefer: lib.nature, only: true, sources: 'all',
      onPick: function (asset) {
        const o = lib.optionFor(asset);
        if (o) _selectLibraryOption(select, o);
      },
    });
  });
  global.__wamaLibraryPickBound = true;

  registerRenderer('radio', function (p, api) {
    // name = groupage des radios (obligatoire) ; radio_name = pont vers le nom legacy si fourni
    // (string ou objet par contexte, comme dom_id).
    const id = api.id, idA = api.idAttr, v = api.value;
    // UN seul `name` par bouton (corrigé le 2026-09-27) : on posait `name="<id>"` PUIS l'attribut
    // d'identité, qui vaut `name="<param>"` dans une modale — le navigateur garde le PREMIER, et
    // un réglage radio d'une modale partait sous `wp-item-<param>`, que le serveur ne lit jamais
    // (mesuré sur le mode de l'anonymizer). Le nom historique déclaré (`radio_name`) prime ;
    // sinon celui de la modale ; au volet (`data-param`), l'id sert à grouper les boutons.
    const legacy = perCtx(p.radio_name, api.ctx);
    const posts = idA.indexOf('name=') === 0;
    const nameAttrs = legacy ? ('name="' + esc(legacy) + '"' + (posts ? '' : ' ' + idA))
                             : (posts ? idA : ('name="' + id + '" ' + idA));
    const rcls = p.inline ? 'form-check form-check-inline' : 'form-check';
    return api.options(p).map(function (o, i) {
      const checked = (String(o.value) === String(v)) ? 'checked' : '';
      const rid = id + '-' + i;
      return '<div class="' + rcls + '">' +
        '<input class="form-check-input" type="radio" ' + nameAttrs + ' id="' + rid + '"' +
        ' value="' + esc(o.value) + '" ' + checked + '>' +
        '<label class="form-check-label" for="' + rid + '">' + esc(o.label) + '</label></div>';
    }).join('');
  }, { labelIsBlock: true });

  registerRenderer('textarea', function (p, api) {
    // Un champ que le LLM sait ÉCRIRE (`write_from`, 2026-11-08) : son bouton sous lui — la même
    // fonction que l'étape du pipeline qui l'écrit au lancement (`_bindWriteFrom`).
    const write = p.write_from
      ? '<button type="button" class="btn btn-sm btn-outline-secondary mt-1 wama-write-from"' +
        ' data-write-for="' + esc(api.id) + '" data-write-from="' + esc(JSON.stringify(p.write_from)) +
        '"><i class="fas fa-pen-nib me-1"></i>' + esc(p.write_from.label || 'Écrire') + '</button>'
      : '';
    // La PALETTE de mots-clés que le champ déclare (`Param.keywords`, 2026-11-24) : son hôte sous
    // lui, montée par `_bindKeywords` — un mot présent dans le texte s'allume (pré-coché).
    const keywords = p.keywords
      ? '<div class="wama-prompt-keywords mt-1" data-keywords-for="' + esc(api.id) +
        '" data-keywords="' + esc(JSON.stringify(p.keywords)) + '"></div>'
      : '';
    return '<textarea class="form-control form-control-sm" id="' + api.id + '" ' + api.idAttr +
      ' rows="2">' + esc(api.value) + '</textarea>' + keywords + write;
  });

  // L'UNITÉ déclarée se lit à côté de la valeur (2026-10-12) : un champ nombre la taisait — seul
  // le curseur l'affichait —, et un réglage de fonction en mètres ou en secondes perdait la
  // moitié de son sens en passant de la déclaration au formulaire. `step: 'any'` = décimal libre.
  registerRenderer('number', function (p, api) {
    const attrs = _numberAttrs(p);
    const input = '<input type="number" class="form-control form-control-sm" id="' + api.id + '" ' +
      api.idAttr + ' value="' + esc(api.value) + '" ' + attrs + '>';
    if (!p.unit) return input;
    return '<div class="input-group input-group-sm">' + input +
      '<span class="input-group-text">' + esc(p.unit) + '</span></div>';
  });

  // ── Désigner un média de la MÉDIATHÈQUE (2026-10-12, renderer commun) ─────────────────────
  // Un champ dont la valeur est le CHEMIN d'un asset (relatif à MEDIA_ROOT) : la valeur vit dans
  // un champ caché que `read()`/`apply()` voient comme tout champ ; un bouton ouvre la fenêtre
  // commune (`MediaPicker`) en DÉSIGNATION (`onPick` : l'asset est pointé, jamais recopié —
  // `MEDIA_STORAGE_TIERING §8.6` D10). Il n'existait que dans l'inspecteur du Studio, écrit à la
  // main et téléchargeant le fichier choisi pour n'en garder que l'URL : toute surface l'a
  // désormais, sans une ligne de plus.
  function _mediaShown(path) {
    return path ? String(path).split('/').pop() : '';
  }

  registerRenderer('media_picker', function (p, api) {
    const v = api.value || '';
    return '<input type="hidden" id="' + api.id + '" ' + api.idAttr + ' value="' + esc(v) + '">' +
      '<button type="button" class="btn btn-sm btn-outline-info w-100 text-truncate"' +
      ' data-media-pick="' + api.id + '" title="Médiathèque : choisir un média">' +
      '<i class="fas fa-photo-film me-1"></i><span class="wama-media-pick-name">' +
      esc(_mediaShown(v) || 'Choisir dans la médiathèque…') + '</span></button>';
  }, { labelIsBlock: true });

  if (!global.__wamaMediaPickBound) document.addEventListener('click', function (e) {
    const btn = e.target.closest && e.target.closest('[data-media-pick]');
    if (!btn) return;
    const field = document.getElementById(btn.getAttribute('data-media-pick'));
    if (!field || !global.MediaPicker) return;
    MediaPicker.open({
      type: 'all',
      onPick: function (asset) {
        if (!asset || !asset.path) return;
        field.value = asset.path;
        const name = btn.querySelector('.wama-media-pick-name');
        if (name) name.textContent = asset.name || _mediaShown(asset.path);
        tellChoice(field);
      },
    });
  });
  global.__wamaMediaPickBound = true;

  /** Libellé d'une VALEUR de réglage : le FORMAT déclaré (`display_format` : « duration » →
   *  « 3:30 », « size » → « 3,8 Go », formateurs communs de `WamaApp`), sinon la valeur suivie
   *  de son unité — l'affichage d'avant, inchangé pour tout réglage qui ne déclare rien. */
  function valueLabel(value, fmt, unit) {
    var A = global.WamaApp;
    if (fmt === 'duration' && A && A.formatDuration) return A.formatDuration(value);
    if (fmt === 'size' && A && A.formatSize) return A.formatSize(value);
    return String(value) + (unit || '');
  }

  registerRenderer('range', function (p, api) {
    const id = api.id, idA = api.idAttr, v = api.value;
    const rattrs = _numberAttrs(p);
    // Valeur courante à droite + bornes SOUS le slider — libellés FORMATÉS : min_label/max_label
    // déclarés priment (P2-bis), sinon le format déclaré (`display_format`), sinon valeur + unité.
    const unit = p.unit || '', fmt = p.display_format || '';
    return '<div class="wama-range">' +
      '<div class="d-flex align-items-center gap-2">' +
      '<input type="range" class="form-range" id="' + id + '" ' + idA + ' value="' + esc(v) + '" ' + rattrs +
      ' data-unit="' + esc(unit) + '" data-display-format="' + esc(fmt) + '"' +
      ' oninput="this.parentNode.querySelector(\'.wama-range-val\').textContent=' +
      'WamaParams.valueLabel(this.value,this.dataset.displayFormat,this.dataset.unit)">' +
      '<span class="wama-range-val small text-muted">' + esc(valueLabel(v, fmt, unit)) + '</span></div>' +
      ((p.min != null || p.max != null || p.min_label || p.max_label)
        ? '<div class="d-flex justify-content-between small text-muted" style="margin-top:-4px;opacity:.7">' +
          '<span>' + esc(p.min_label || (p.min != null ? valueLabel(p.min, fmt, unit) : '')) + '</span>' +
          '<span>' + esc(p.max_label || (p.max != null ? valueLabel(p.max, fmt, unit) : '')) + '</span></div>'
        : '') +
      '</div>';
  });

  // ── Curseur de QUALITÉ — échelle CONTINUE 0-100 (décision Fabien 02/09) ──────────────────
  // « L'intention n'est pas un branchement, c'est un POIDS dans le score » : la valeur
  // 0-100 voyage telle quelle jusqu'au sélecteur (les 3 politiques discrètes de la 1ʳᵉ
  // implémentation ne désignaient que 3 candidats sur N). Les positions nommées deviennent
  // des GRADUATIONS (Rapide 15 · Équilibré 50 · Qualité 85 — QUALITY_PRESETS serveur).
  // Tricolore par ZONE (tiers) : vert=léger/rapide · orange=équilibré · rouge=qualité (au
  // seuil serveur, l'offload ou l'attente de ressources est assumé — même rouge/orange que
  // les états de card). `!important` sur le libellé : les thèmes d'app posent la couleur
  // des small en !important (mesuré au smoke — sans lui le tricolore ne gagne jamais).
  // Le partial serveur `common/_intent_slider.html` (volets maison) rend ce MÊME markup :
  // la liaison ci-dessous est DÉLÉGUÉE au document, elle couvre les deux origines.
  var INTENT_ZONES = [
    { max: 33, label: 'Rapide', color: '#28a745' },
    { max: 66, label: 'Équilibré', color: '#fd7e14' },
    { max: 100, label: 'Qualité', color: '#dc3545' },
  ];
  function intentZone(value) {
    var v = parseInt(value, 10);
    if (isNaN(v)) v = 50;
    for (var i = 0; i < INTENT_ZONES.length; i++) {
      if (v <= INTENT_ZONES[i].max) return INTENT_ZONES[i];
    }
    return INTENT_ZONES[2];
  }
  registerRenderer('intent', function (p, api) {
    var v = parseInt(api.value, 10);
    if (isNaN(v)) v = 50;
    v = Math.max(0, Math.min(100, v));
    var z = intentZone(v);
    // L'échelle est 0-100 PAR CONTRAT (les zones en dépendent) ; seul le PAS se déclare —
    // un moteur à paliers discrets (anonymizer : 5 réels) dit ainsi la vérité du curseur.
    var step = parseInt(p.step, 10) || 1;
    // Les graduations vivent SOUS LE CURSEUR, dans sa colonne (`wama-intent-track`) : posées
    // sous toute la ligne, elles s'étalaient aussi sous la valeur affichée à droite (2026-10-13).
    // La valeur s'aligne sur le CURSEUR (haut de ligne, hauteur d'un `.form-range`), pas sur le
    // milieu de la colonne curseur + graduations.
    return '<div class="wama-intent">' +
      '<div class="d-flex align-items-start gap-2">' +
      '<div class="wama-intent-track flex-grow-1" style="min-width:0">' +
      '<input type="range" class="form-range wama-intent-slider" min="0" max="100" step="' + step + '"' +
      ' id="' + api.id + '" ' + api.idAttr + ' value="' + v + '"' +
      ' style="accent-color:' + z.color + '"' +
      ' aria-label="' + esc(p.label || 'Rapide ou qualité') + '">' +
      '<div class="d-flex justify-content-between small text-muted" style="margin-top:-4px;opacity:.7">' +
      '<span>Rapide</span><span>Équilibré</span><span>Qualité</span></div></div>' +
      '<span class="wama-intent-val small fw-bold text-nowrap" style="line-height:1.5rem;color:' +
      z.color + ' !important">' + v + ' · ' + z.label + '</span></div></div>';
  });
  document.addEventListener('input', function (e) {
    var slider = e.target;
    if (!slider.classList || !slider.classList.contains('wama-intent-slider')) return;
    var wrap = slider.closest('.wama-intent');
    if (!wrap) return;
    var z = intentZone(slider.value);
    slider.style.accentColor = z.color;
    var lab = wrap.querySelector('.wama-intent-val');
    if (lab) {
      lab.textContent = slider.value + ' · ' + z.label;
      lab.style.setProperty('color', z.color, 'important');
    }
    // Le slider porte lui-même id/name : read()/apply() le voient comme tout champ, et le
    // 'change' NATIF (au relâchement) déclenche la prévision — pas un fetch par pixel.
  });
  // Resynchronise la SURFACE d'un curseur depuis sa valeur (après apply()).
  function _syncIntentSliders(container) {
    (container || document).querySelectorAll('.wama-intent .wama-intent-slider').forEach(function (slider) {
      var z = intentZone(slider.value);
      slider.style.accentColor = z.color;
      var lab = slider.closest('.wama-intent').querySelector('.wama-intent-val');
      if (lab) {
        lab.textContent = slider.value + ' · ' + z.label;
        lab.style.setProperty('color', z.color, 'important');
      }
    });
  }

  // ── TEMPÉRATURE d'échantillonnage — commune à tout modèle qui tire (2026-10-21) ─────────────
  // `param_schema.temperature_param` : un curseur, et « Celle du modèle » cochée tant que
  // l'utilisateur n'a rien réglé. La VALEUR vit dans un champ caché (celui que `read()`/`apply()`
  // voient) : vide = celle du modèle, rien n'est envoyé. Le CURSEUR porte l'identifiant du
  // réglage : c'est lui que `cap_from` grise (le modèle ne la reçoit pas), borne (le maximum et le
  // minimum du moteur) et renseigne (`wamaModelCaps`, la fiche du modèle choisi : sa valeur
  // recommandée, où il se place quand on la laisse, et s'il est reproductible).
  function _temperatureCaps(slider) {
    return slider.wamaModelCaps || null;
  }

  /** La valeur du MODÈLE pour ce curseur : la capacité qu'il nomme (`data-recommended`, une plage
   *  `model_range`), sinon la température recommandée. */
  function _recommendedTemperature(slider) {
    var caps = _temperatureCaps(slider);
    var rec = caps ? caps[(slider.dataset && slider.dataset.recommended) || 'recommended_temperature'] : null;
    return (rec === undefined || rec === null || rec === '') ? null : Number(rec);
  }

  // La valeur À CÔTÉ du curseur — celle de l'éditeur quand on la lui laisse (la case le dit déjà ;
  // compacté le 2026-10-22, la valeur de l'éditeur était aussi redite sur une ligne de note).
  function _temperatureLabel(slider, own) {
    if (!own) return String(slider.value);
    var rec = _recommendedTemperature(slider);
    return rec !== null ? String(rec) : '—';
  }

  /** La REPRODUCTIBILITÉ que la valeur du moment implique (Fabien, 2026-10-21 : « il faut
   *  informer l'utilisateur que la reproductibilité dépend de la valeur ») — lue sur la fiche du
   *  modèle choisi : `reproducible` (même résultat quel que soit le réglage), `min_temperature`
   *  (un moteur qui ne descend pas à 0) ; à 0 le choix le plus probable, au-dessus un tirage.
   *  Pure (gardée en V8, `tests_temperature`). '' : rien à dire (le modèle ne la reçoit pas). */
  function _temperatureHint(caps, value, own, disabled) {
    if (caps && caps.reproducible) return 'Reproductible : ce modèle rend le même résultat à chaque lancement.';
    if (disabled) return '';
    var floor = caps && Number(caps.min_temperature) > 0 ? Number(caps.min_temperature) : 0;
    var t = own ? (caps && caps.recommended_temperature !== undefined && caps.recommended_temperature !== null
                   ? Number(caps.recommended_temperature) : null)
                : Number(value);
    if (t === null) return 'Celle du modèle : en général, le résultat varie d\'un lancement à l\'autre ; à 0, il est reproductible.';
    if (t <= 0 && floor === 0) return 'Reproductible : à 0, le modèle prend toujours le choix le plus probable.';
    // Une GRAINE fixée rend aussi le tirage reproductible (2026-10-22) — sous un modèle qui la lit.
    var seeded = caps && (caps.params || []).indexOf('seed') !== -1;
    if (floor > 0) return 'Le résultat varie d\'un lancement à l\'autre : ce modèle ne descend pas à 0' +
      (seeded ? ' ; une graine fixée le rend reproductible.' : '.');
    return 'Le résultat varie d\'un lancement à l\'autre ; à 0' +
      (seeded ? ', ou avec une graine fixée,' : ',') + ' il est reproductible.';
  }

  /** Le champ « celle du modèle » : un curseur et une case cochée tant que rien n'est réglé. Deux
   *  types : la température, et toute plage laissée au modèle (`model_range`, 2026-12-03 : les pas
   *  et le guidage de l'imager). `opts` : `recommended` (la capacité qui porte la valeur du modèle),
   *  `hint` (la ligne dessous, propre à la température). */
  function _ownValueHtml(p, api, opts) {
    var own = api.value === '' || api.value === null || api.value === undefined;
    var v = own ? '' : api.value;
    var rattrs = _numberAttrs(p);
    // L'IDENTIFIANT du réglage est celui du champ qui PORTE la valeur : tout lecteur par id
    // (l'inspecteur du volet, `WamaInspector.initFromSchema`, et ses jumeaux d'app) lit « celle du
    // modèle » vide, et pose une valeur que la surface suit. Le curseur, que `cap_from` grise et
    // borne, est désigné aux liaisons par `data-cap-target` (2026-10-22 — vécu : l'id était celui
    // du curseur, le volet envoyait sa position au lieu du vide).
    // COMPACT (2026-10-22, Fabien : « la température occupe beaucoup de place ») : curseur, valeur
    // et « Celle du modèle » sur UNE ligne ; dessous, la seule ligne de reproductibilité, l'aide
    // du schéma en infobulle (ⓘ) au lieu d'un paragraphe.
    var info = p.help ? ' ' + _infoIcon(p) : '';
    return '<div class="wama-temperature">' +
      '<input type="hidden" class="wama-temperature-value" id="' + api.id + '" ' +
      api.idAttr + ' data-cap-target="' + api.id + '-slider" value="' + esc(v) + '">' +
      '<div class="d-flex flex-wrap align-items-center column-gap-2">' +
      '<input type="range" class="form-range wama-temperature-slider' + (own ? ' is-own' : '') + '"' +
      (opts.recommended ? ' data-recommended="' + esc(opts.recommended) + '"' : '') +
      ' id="' + api.id + '-slider" ' + rattrs + ' value="' + esc(own ? (p.max != null ? p.max / 2 : 1) : v) + '"' +
      ' aria-label="' + esc(p.label || 'Température') + '">' +
      '<span class="wama-temperature-val small text-muted text-nowrap">' +
      (own ? '—' : esc(v)) + '</span>' +
      '<div class="form-check small mb-0 text-nowrap">' +
      '<input class="form-check-input wama-temperature-own" type="checkbox" id="' + api.id + '-own"' +
      (own ? ' checked' : '') + '>' +
      '<label class="form-check-label" for="' + api.id + '-own">' + esc(p.empty_label || (opts.hint ? 'Celle du modèle' : 'Du modèle')) +
      '</label></div>' +
      (opts.hint ? '' : info) + '</div>' +
      (opts.hint ? '<div class="small text-muted"><span class="wama-temperature-hint">' +
        esc(_temperatureHint(null, v, own, false)) + '</span>' + info + '</div>' : '') + '</div>';
  }
  registerRenderer('temperature', function (p, api) {
    return _ownValueHtml(p, api, { hint: true });
  }, { labelIsBlock: true, helpInside: true, emptyIsChoice: true });
  registerRenderer('model_range', function (p, api) {
    var bound = _capBindings(p).filter(function (cf) { return cf.mode === 'recommended'; })[0];
    return _ownValueHtml(p, api, { recommended: bound ? bound.capability : 'none' });
  }, { labelIsBlock: true, helpInside: true, emptyIsChoice: true });

  /** La SURFACE d'une température depuis sa valeur (champ caché) : case, position, libellé,
   *  grisage de la case avec celui du curseur. Rejouée après `apply()` et après chaque borne. */
  function _syncTemperature(root) {
    var wraps = root && root.classList && root.classList.contains('wama-temperature')
      ? [root] : (root || document).querySelectorAll('.wama-temperature');
    Array.prototype.forEach.call(wraps, function (wrap) {
      var value = wrap.querySelector('.wama-temperature-value');
      var slider = wrap.querySelector('.wama-temperature-slider');
      var box = wrap.querySelector('.wama-temperature-own');
      var label = wrap.querySelector('.wama-temperature-val');
      var hint = wrap.querySelector('.wama-temperature-hint');
      if (!value || !slider) return;
      var own = value.value === '';
      var rec = _recommendedTemperature(slider);
      if (own && rec !== null) slider.value = rec;
      if (!own) slider.value = value.value;
      slider.classList.toggle('is-own', own);
      // Les cards d'un lot qui divergent (`holdField`) : ni cochée ni décochée — un clic dit « du
      // modèle » pour toutes ; cochée d'avance, il fallait décocher puis recocher (2026-12-04).
      var mixed = !!(value.dataset && value.dataset.unset === 'batch');
      if (box) { box.indeterminate = mixed; box.checked = own && !mixed; box.disabled = slider.disabled; }
      if (label) label.textContent = _temperatureLabel(slider, own);
      if (hint) hint.textContent = _temperatureHint(_temperatureCaps(slider), value.value, own,
                                                    slider.disabled);
    });
  }

  function _temperatureParts(el) {
    var wrap = el.closest && el.closest('.wama-temperature');
    return wrap ? { wrap: wrap, value: wrap.querySelector('.wama-temperature-value'),
                    slider: wrap.querySelector('.wama-temperature-slider') } : null;
  }

  // Écouteurs DÉLÉGUÉS (toutes surfaces, modales rendues à la volée), liés une fois.
  if (!global.__wamaTemperatureBound) {
    document.addEventListener('input', function (e) {
      var t = e.target;
      if (!t.classList || !t.classList.contains('wama-temperature-slider')) return;
      var parts = _temperatureParts(t);
      // Un GESTE règle la température ; une borne qui ramène le curseur (maximum du moteur) ne
      // fait que suivre une valeur déjà réglée — « celle du modèle » reste celle du modèle.
      if (isGesture(e) || parts.value.value !== '') parts.value.value = t.value;
      _syncTemperature(parts.wrap);
    // En CAPTURE : la borne du modèle se réapplique à chaque `input` SUR le curseur (`_bindOneCap`)
    // et resynchronise la surface depuis la valeur — enregistrée après elle, celle du geste était
    // déjà remise à l'ancienne, et le curseur ne se réglait pas (mesuré au navigateur, 2026-12-03).
    }, true);
    document.addEventListener('change', function (e) {
      var t = e.target;
      if (!t.classList) return;
      var parts;
      if (t.classList.contains('wama-temperature-value')) {
        // La valeur POSÉE par un lecteur d'id (l'inspecteur) : la surface la suit.
        _syncTemperature(t.closest('.wama-temperature'));
        return;
      }
      if (t.classList.contains('wama-temperature-slider') && isGesture(e)) {
        parts = _temperatureParts(t);
        parts.value.value = t.value;
      } else if (t.classList.contains('wama-temperature-own')) {
        parts = _temperatureParts(t);
        parts.value.value = t.checked ? '' : parts.slider.value;
      } else {
        return;
      }
      _syncTemperature(parts.wrap);
      // La valeur a changé : le DIRE sur le champ qui la porte (enregistrement du volet,
      // conditions, prévision), comme un champ ordinaire.
      parts.value.dispatchEvent(gestureEvent('change'));
    });
    document.addEventListener('wama:cap-applied', function (e) {
      var t = e.target;
      if (t.classList && t.classList.contains('wama-temperature-slider')) {
        _syncTemperature(t.closest('.wama-temperature'));
      }
    });
    global.__wamaTemperatureBound = true;
  }

  // ── GRAINE et TOP P — les deux voisins de la température (2026-10-22) ─────────────────────
  // `param_schema.seed_param` / `top_p_param`. Un champ nombre dont VIDE est un choix (« un tirage
  // neuf », « celui du modèle ») : il porte lui-même id et nom, `cap_from` le grise sous un modèle
  // qui ne le lit pas. L'aide du schéma en infobulle, comme la température (compacts).
  function _infoIcon(p) {
    return p.help ? '<i class="fas fa-circle-info text-muted" title="' + esc(p.help) +
      '" aria-label="' + esc(p.help) + '"></i>' : '';
  }
  function _numberAttrs(p) {
    return [p.min != null ? 'min="' + esc(p.min) + '"' : '',
            p.max != null ? 'max="' + esc(p.max) + '"' : '',
            p.step != null ? 'step="' + esc(p.step) + '"' : ''].join(' ');
  }
  registerRenderer('seed', function (p, api) {
    var v = (api.value === null || api.value === undefined) ? '' : api.value;
    return '<div class="d-flex align-items-center gap-2">' +
      '<input type="number" class="form-control form-control-sm wama-seed-value" id="' + api.id + '" ' +
      api.idAttr + ' value="' + esc(v) + '" placeholder="Aléatoire" ' + _numberAttrs(p) + '>' +
      // 🎲 : tire une graine qu'on peut GARDER — « Aléatoire » en tire une neuve à chaque lancement.
      '<button type="button" class="btn btn-sm btn-outline-secondary wama-seed-draw" ' +
      'title="Tirer une graine à garder" aria-label="Tirer une graine à garder">' +
      '<i class="fas fa-dice"></i></button>' + _infoIcon(p) + '</div>';
  }, { helpInside: true, emptyIsChoice: true });
  registerRenderer('top_p', function (p, api) {
    var v = (api.value === null || api.value === undefined) ? '' : api.value;
    return '<div class="d-flex align-items-center gap-2">' +
      '<input type="number" class="form-control form-control-sm wama-top-p-value" id="' + api.id + '" ' +
      api.idAttr + ' value="' + esc(v) + '" placeholder="Celui du modèle" ' + _numberAttrs(p) + '>' +
      _infoIcon(p) + '</div>';
  }, { helpInside: true, emptyIsChoice: true });

  /** Le texte d'attente du top_p : celui de l'éditeur quand la fiche du modèle choisi le dit
   *  (`recommended_top_p`, laissée au champ par ses liaisons — `wamaModelCaps`). Pure. */
  function _topPPlaceholder(caps) {
    var rec = caps ? caps.recommended_top_p : null;
    if (rec === undefined || rec === null || rec === '') return 'Celui du modèle';
    return 'Celui du modèle : ' + _fmtNum(rec, 2);
  }
  if (!global.__wamaSeedTopPBound) {
    document.addEventListener('click', function (e) {
      var btn = e.target && e.target.closest ? e.target.closest('.wama-seed-draw') : null;
      if (!btn) return;
      var input = btn.parentNode.querySelector('.wama-seed-value');
      if (!input || input.disabled) return;
      // La borne du champ, celle du schéma (`param_schema.SEED_MAX`) — jamais redite ici.
      input.value = String(Math.floor(Math.random() * (Number(input.max) + 1)));
      tellChoice(input);
    });
    document.addEventListener('wama:cap-applied', function (e) {
      var t = e.target;
      if (t && t.classList && t.classList.contains('wama-top-p-value')) {
        t.placeholder = _topPPlaceholder(t.wamaModelCaps);
      }
      if (t && t.classList && t.classList.contains('wama-seed-value')) {
        var draw = t.parentNode && t.parentNode.querySelector('.wama-seed-draw');
        if (draw) draw.disabled = !!t.disabled;
      }
    });
    global.__wamaSeedTopPBound = true;
  }

  // Repli : type absent du registry → champ texte (comportement historique du `else` final).
  registerRenderer('text', function (p, api) {
    return '<input type="text" class="form-control form-control-sm" id="' + api.id + '" ' +
      api.idAttr + ' value="' + esc(api.value) + '">';
  });

  // Date et heure LOCALES (2026-09-28, programmation d'une card — `scheduled_actions.
  // schedule_params`). La valeur lue est celle du navigateur (`AAAA-MM-JJTHH:MM`, sans fuseau) :
  // le serveur la lit à l'heure de l'instance, comme le reste de l'interface.
  registerRenderer('datetime', function (p, api) {
    return '<input type="datetime-local" class="form-control form-control-sm w-auto" id="' +
      api.id + '" ' + api.idAttr + ' value="' + esc(api.value || '') + '">';
  });

  // Une date SEULE (2026-10-21, la date du document du transcriber) — `AAAA-MM-JJ`, vide = pas de
  // date (le serveur l'efface, `param_schema._coerce_date`).
  registerRenderer('date', function (p, api) {
    return '<input type="date" class="form-control form-control-sm w-auto" id="' +
      api.id + '" ' + api.idAttr + ' value="' + esc(api.value || '') + '">';
  });

  // Une CORRESPONDANCE `{clé: texte}` (2026-10-21, les noms des intervenants du transcriber) : une
  // ligne par clé de la VALEUR, son texte éditable. La valeur lue est le JSON de l'objet (champ
  // caché qui porte le nom), que le serveur assainit (`param_schema._coerce_mapping`). Les clés
  // viennent de qui rend : une brique qui les connaît (les locuteurs des segments) les pose dans
  // la valeur, vides si besoin.
  // Une correspondance de NOMBRES (`numeric_values`, 2026-11-25 : le seuil PAR CLASSE du floutage de
  // l'anonymizer) : un curseur par clé — les clés de la valeur, plus les CHOIX lus sur la sortie de
  // la card (`options_from`, les libellés trouvés). Une clé sans valeur propre montre celle de
  // `default_field` (le seuil commun) en retrait et la suit ; la bouger lui en donne une, ↺ la
  // rend au commun. La valeur postée ne garde que les valeurs PROPRES.
  function _numericMappingHtml(p, api, v) {
    var keys = api.options(p).map(function (o) { return { value: String(o.value), label: o.label }; });
    Object.keys(v).forEach(function (k) {
      if (!keys.some(function (o) { return o.value === k; })) keys.push({ value: k, label: k });
    });
    var hidden = '<input type="hidden" id="' + api.id + '" ' + api.idAttr + ' value="' +
      esc(JSON.stringify(v)) + '">';
    if (!keys.length) {
      return '<div class="small text-muted">' + esc(p.empty_label || 'Aucune classe pour l’instant') +
        '</div>' + hidden;
    }
    var bounds = ' min="' + esc(p.min != null ? p.min : 0) + '" max="' + esc(p.max != null ? p.max : 1) +
      '" step="' + esc(p.step || 0.05) + '"';
    // La valeur MESURÉE d'une clé (`key_defaults`, 2026-11-26 : le seuil mesuré d'une classe) vaut
    // pour elle tant qu'elle n'a pas la sienne, avant `default_field` ; ↺ y revient.
    var measured = (p.key_defaults && typeof p.key_defaults === 'object') ? p.key_defaults : {};
    var rows = keys.map(function (o) {
      var own = Object.prototype.hasOwnProperty.call(v, o.value);
      var known = Object.prototype.hasOwnProperty.call(measured, o.value);
      var value = own ? v[o.value] : (known ? measured[o.value] : (p.min != null ? p.min : 0));
      return '<div class="wama-param-mapping-row d-flex align-items-center gap-2" data-mapping-row="' +
        esc(o.value) + '" data-own="' + (own ? '1' : '0') + '"' +
        (known ? ' data-key-default="' + esc(measured[o.value]) + '"' : '') + '>' +
        '<span class="wama-param-mapping-key">' + esc(o.label) + '</span>' +
        '<input type="range" class="form-range"' + bounds + ' data-mapping-key="' + esc(o.value) +
        '" value="' + esc(value) + '" style="flex: 1 1 auto;">' +
        '<output class="small" style="min-width: 2.5rem;">' + esc(own ? value : '') + '</output>' +
        '<button type="button" class="btn btn-link btn-sm p-0" data-mapping-reset' +
        ' title="' + (known ? 'Revenir au seuil mesuré' : 'Suivre le seuil commun') + '"' +
        (own ? '' : ' hidden') + '>↺</button></div>';
    }).join('');
    return '<div class="wama-param-mapping" data-mapping-for="' + api.id + '" data-numeric="1"' +
      (p.default_field ? ' data-default-field="' + esc(p.default_field) + '"' : '') + '>' + rows +
      '</div>' + hidden;
  }

  registerRenderer('mapping', function (p, api) {
    var v = api.value;
    if (typeof v === 'string') { try { v = JSON.parse(v || '{}'); } catch (e) { v = {}; } }
    v = (v && typeof v === 'object' && !Array.isArray(v)) ? v : {};
    if (p.numeric_values) return _numericMappingHtml(p, api, v);
    var rows = Object.keys(v).map(function (k) {
      return '<div class="wama-param-mapping-row"><span class="wama-param-mapping-key">' + esc(k) + '</span>' +
        '<input type="text" class="form-control form-control-sm" data-mapping-key="' + esc(k) +
        '" value="' + esc(v[k] == null ? '' : v[k]) + '"></div>';
    }).join('');
    return '<div class="wama-param-mapping" data-mapping-for="' + api.id + '">' + rows + '</div>' +
      '<input type="hidden" id="' + api.id + '" ' + api.idAttr + ' value="' + esc(JSON.stringify(v)) + '">';
  });

  /** Correspondance de nombres : un curseur bougé devient une valeur PROPRE de sa clé, ↺ la rend
   *  au réglage commun (`data-default-field`), dont les clés sans valeur propre suivent la valeur. */
  function _bindNumericMapping(container, box, hidden) {
    var name = box.getAttribute('data-default-field');
    var common = name ? container.querySelector('[name="' + name + '"],[data-param="' + name + '"]') : null;
    function write() {
      var out = {};
      box.querySelectorAll('[data-mapping-row]').forEach(function (row) {
        if (row.getAttribute('data-own') === '1') {
          out[row.getAttribute('data-mapping-row')] = parseFloat(row.querySelector('input').value);
        }
      });
      hidden.value = JSON.stringify(out);
    }
    function follow() {
      box.querySelectorAll('[data-mapping-row][data-own="0"]').forEach(function (row) {
        var measured = row.getAttribute('data-key-default');
        if (measured != null) {               // la valeur mesurée de la clé, avant le commun
          row.querySelector('input').value = measured;
          row.querySelector('output').textContent = '';
          row.querySelector('input').title = 'Seuil mesuré pour cette classe : ' + measured;
          return;
        }
        if (!common) return;
        row.querySelector('input').value = common.value;
        row.querySelector('output').textContent = '';
        row.querySelector('input').title = 'Seuil commun : ' + common.value;
      });
    }
    box.addEventListener('input', function (e) {
      var row = e.target.closest('[data-mapping-row]');
      if (!row) return;
      row.setAttribute('data-own', '1');
      row.querySelector('output').textContent = e.target.value;
      row.querySelector('[data-mapping-reset]').hidden = false;
      write();
    });
    box.addEventListener('click', function (e) {
      var reset = e.target.closest('[data-mapping-reset]');
      if (!reset) return;
      var row = reset.closest('[data-mapping-row]');
      row.setAttribute('data-own', '0');
      reset.hidden = true;
      follow();
      write();
    });
    if (common) common.addEventListener('input', follow);
    follow();
  }

  /** Une ligne de correspondance éditée réécrit le JSON du champ caché que `read()` lit. */
  function _bindMapping(container) {
    container.querySelectorAll('[data-mapping-for]').forEach(function (box) {
      var hidden = document.getElementById(box.getAttribute('data-mapping-for'));
      if (!hidden || box._wpMapping) return;
      box._wpMapping = true;
      if (box.getAttribute('data-numeric') === '1') { _bindNumericMapping(container, box, hidden); return; }
      box.addEventListener('input', function () {
        var out = {};
        box.querySelectorAll('input[data-mapping-key]').forEach(function (inp) { out[inp.getAttribute('data-mapping-key')] = inp.value; });
        hidden.value = JSON.stringify(out);
      });
    });
  }

  // Une MULTI-SÉLECTION (2026-11-19, « ce qu'on floute » de l'anonymizer) : une case par option.
  // La valeur lue est le JSON de la liste (champ caché qui porte le nom), que le serveur assainit
  // (`param_schema._coerce_list`). `stores_unchecked` : la valeur liste les options DÉCOCHÉES —
  // une exclusion : une option qui apparaît plus tard part cochée. Sans aucune option, le champ dit
  // `empty_label` au lieu d'une liste vide muette ; la valeur reçue est gardée telle quelle.
  /** La valeur telle qu'un champ la PORTE : une liste ou une table en JSON (`String(['a','b'])` ferait
   *  « a,b », relu comme un seul choix). Pour qui pose une valeur : `apply`, l'inspecteur. */
  function fieldText(v) {
    return (v && typeof v === 'object') ? JSON.stringify(v) : v;
  }

  /** Le texte qui tient `v` sur un menu : une LISTE de valeurs par son option cachée, créée ici. */
  function choiceText(el, v) {
    if (!_isSeveral(el)) return fieldText(v);
    _ensureSeveralOption(el, severalText(v));
    return severalText(v) || fieldText(v);
  }

  function _listValue(v) {
    if (typeof v === 'string') { try { v = JSON.parse(v || '[]'); } catch (e) { v = [v]; } }
    return Array.isArray(v) ? v.map(String) : [];
  }
  // Une LONGUE liste (2026-12-03, décision de Fabien sur les classes à flouter de l'anonymizer, 82
  // cases) se montre COMPACTE, partout la même : ce qui est choisi en étiquettes qu'on retire d'un
  // ×, une recherche qui déplie ce qui y ressemble, « ▾ » qui déplie tout, groupé. Les cases restent
  // les MÊMES (`data-multiselect-value`) : les étiquettes n'en sont que le reflet, et tout ce qui
  // agit sur une case (grisage par capacité, inversion, scénarios) agit ici sans rien savoir de plus.
  // Déduit, jamais déclaré : au-delà de `MULTISELECT_INLINE` options, ou quand elles viennent d'un
  // endpoint. Une sélection qui garde ses DÉCOCHÉS reste en cases : tout y est coché d'office.
  var MULTISELECT_INLINE = 12;

  /** Les options d'une multi-sélection en GROUPES `[{group, options: [{value, label}]}]` — d'une
   *  réponse de source, des `option_groups` du schéma, ou de ses choix plats (un groupe sans nom). */
  function _choiceGroups(p, api) {
    var data = null;
    if (p.options_source && typeof api.resolver === 'function') {
      try { data = api.resolver(p); } catch (e) { data = null; }
    }
    if (!data && p.option_groups) {
      data = p.option_groups.map(function (g) { return { group: g[0], options: g[1] || [] }; });
    }
    if (!data) data = (p.choices || []);
    if (!(data.length && data[0] && data[0].options)) data = data.length ? [{ group: '', options: data }] : [];
    return data.map(function (g) {
      return { group: g.group || '', options: (g.options || []).map(function (o) {
        return Array.isArray(o) ? { value: o[0], label: o[1] } : o;
      }) };
    });
  }

  // `invertible` (2026-11-28, « l'inversion par catégorie de réglage ») : un geste échange les cases
  // cochées et décochées — la valeur dit le résultat, aucun état de plus. Dans les deux formes.
  function _invertHtml(p, opts) {
    return (p.invertible && opts.length > 1)
      ? '<button type="button" class="btn btn-link btn-sm p-0 align-baseline wama-param-invert"' +
        ' data-multiselect-invert title="Échanger ce qui est coché et ce qui ne l’est pas">' +
        '<i class="fas fa-right-left"></i> Inverser</button>'
      : '';
  }

  function _checkHtml(id, n, o, checked, inline) {
    var rid = id + '-' + n;
    return '<div class="form-check' + (inline ? ' form-check-inline' : '') + '">' +
      '<input class="form-check-input" type="checkbox" id="' + rid + '" data-multiselect-value="' +
      esc(o.value) + '"' + (checked ? ' checked' : '') + '>' +
      '<label class="form-check-label" for="' + rid + '">' + esc(o.label) + '</label></div>';
  }

  /** La liste dépliable d'une sélection compacte : un bloc par groupe. Une valeur gardée que les
   *  options ne portent pas (un modèle retiré, une classe écrite par un outil) a sa case elle aussi —
   *  la perdre au premier geste changerait le réglage sans le dire. */
  function _ownGroupHtml(id, values) {
    if (!values.length) return '';
    return '<div class="wama-multi-group" data-own-values="1"><div class="wama-multi-group-body">' +
      values.map(function (x, k) { return _checkHtml(id, 'own-' + k, { value: x, label: x }, true, false); })
        .join('') + '</div></div>';
  }

  function _pickListHtml(id, groups, v) {
    var known = {}, n = 0;
    groups.forEach(function (g) { g.options.forEach(function (o) { known[String(o.value)] = true; }); });
    return _ownGroupHtml(id, v.filter(function (x) { return !known[x]; })) + groups.map(function (g) {
      return '<div class="wama-multi-group">' +
        (g.group ? '<div class="wama-multi-group-title">' + esc(g.group) + '</div>' : '') +
        '<div class="wama-multi-group-body">' + g.options.map(function (o) {
          return _checkHtml(id, n++, o, v.indexOf(String(o.value)) >= 0, false);
        }).join('') + '</div></div>';
    }).join('');
  }

  registerRenderer('multiselect', function (p, api) {
    var v = _listValue(api.value);
    var hidden = '<input type="hidden" id="' + api.id + '" ' + api.idAttr + ' value="' +
      esc(JSON.stringify(v)) + '">';
    var groups = _choiceGroups(p, api);
    var opts = [];
    groups.forEach(function (g) { opts = opts.concat(g.options); });
    var fetched = !!(p.options_source && OPTION_SOURCES[p.options_source]);
    if (!p.stores_unchecked && (fetched || opts.length > MULTISELECT_INLINE)) {
      return '<div class="wama-param-multiselect is-compact" data-multiselect-for="' + api.id + '"' +
        ' data-empty-label="' + esc(p.empty_label || 'Rien de choisi') + '">' +
        '<div class="wama-multi-picked"></div>' +
        '<div class="input-group input-group-sm">' +
        '<input type="text" class="form-control" data-multiselect-search autocomplete="off"' +
        ' placeholder="Ajouter…" aria-label="Chercher un choix à ajouter">' +
        '<button type="button" class="btn btn-outline-secondary" data-multiselect-all' +
        ' aria-expanded="false" title="Voir tous les choix"><i class="fas fa-chevron-down"></i></button></div>' +
        '<div class="wama-multi-list" hidden>' + _pickListHtml(api.id, groups, v) + '</div>' +
        _invertHtml(p, opts) + '</div>' + hidden;
    }
    if (!opts.length) {
      return '<div class="small text-muted">' + esc(p.empty_label || 'Aucun choix pour l’instant') +
        '</div>' + hidden;
    }
    var boxes = opts.map(function (o, i) {
      var listed = v.indexOf(String(o.value)) >= 0;
      return _checkHtml(api.id, i, o, p.stores_unchecked ? !listed : listed, true);
    }).join('');
    return '<div class="wama-param-multiselect" data-multiselect-for="' + api.id + '"' +
      (p.stores_unchecked ? ' data-stores-unchecked="1"' : '') + '>' + boxes + _invertHtml(p, opts) +
      '</div>' + hidden;
  }, { labelIsBlock: true, optionSources: true });

  /** À quel point `asked` désigne ce choix, par son libellé ou sa valeur : le rang du moteur commun
   *  (`WamaSearch.rank`, 0 le nom même … null rien), le meilleur des deux. « car » désigne « Voiture » (la
   *  valeur `Car`) avant « Carotte », « table » la table avant l'ordinateur portable. `also` : ses traductions. */
  function choiceRank(asked, label, value, also) {
    var ranks = [label, value].map(function (name) { return WamaSearch.rank(name, asked, also); })
                              .filter(function (rank) { return rank !== null; });
    return ranks.length ? Math.min.apply(null, ranks) : null;
  }

  /** Les ÉTIQUETTES d'une sélection compacte, redites depuis ses cases. Une case grisée (le modèle
   *  choisi ne la sert pas) garde son étiquette, marquée, sa raison au survol : elle reste à retirer. */
  function _paintPicked(box) {
    var host = box.querySelector('.wama-multi-picked');
    if (!host) return;
    var tags = [];
    box.querySelectorAll('.wama-multi-list input[data-multiselect-value]').forEach(function (inp) {
      if (!inp.checked) return;
      var row = inp.closest('.form-check');
      var text = row.textContent.trim();
      tags.push('<span class="wama-multi-tag' + (inp.disabled ? ' is-unserved' : '') + '"' +
        (inp.disabled && row.title ? ' title="' + esc(row.title) + '"' : '') + '>' +
        (inp.disabled ? '<i class="fas fa-triangle-exclamation me-1"></i>' : '') + esc(text) +
        '<button type="button" data-multiselect-remove="' + inp.id + '" aria-label="Retirer ' + esc(text) +
        '" title="Retirer">×</button></span>');
    });
    host.innerHTML = tags.join('') ||
      '<span class="small text-muted">' + esc(box.getAttribute('data-empty-label')) + '</span>';
  }

  /** Les cases suivent la VALEUR du champ caché, quand c'est elle qui vient d'être posée (une card
   *  inspectée, un profil, ↺) — puis les étiquettes. Sur toute multi-sélection, compacte ou non. */
  function _syncMultiselect(container) {
    if (!container || !container.querySelectorAll) return;
    container.querySelectorAll('[data-multiselect-for]').forEach(function (box) {
      if (box._wpFollow) box._wpFollow();
    });
  }

  /** La liste dépliée d'une sélection compacte : tout (« ▾ »), ou ce qui ressemble à la recherche. Rend
   *  la case qu'Entrée cochera (la mieux désignée, pas encore choisie), marquée dans la liste. */
  function _filterPickList(box) {
    var list = box.querySelector('.wama-multi-list');
    var search = box.querySelector('[data-multiselect-search]');
    var all = box.querySelector('[data-multiselect-all]');
    var open = all.getAttribute('aria-expanded') === 'true';
    // Le moteur commun, et la traduction du mot tapé : « truck » trouve « Camion », quel que soit le choix.
    var session = box._wpSearch = box._wpSearch || WamaSearch.session({ onTerms: function () { _filterPickList(box); } });
    session.set(search.value);
    var asked = session.q;
    var next = null, nextRank = 9;
    list.hidden = !asked && !open;
    list.querySelectorAll('.wama-multi-group').forEach(function (group) {
      var shown = 0;
      group.querySelectorAll('input[data-multiselect-value]').forEach(function (inp) {
        var row = inp.closest('.form-check');
        var rank = asked ? choiceRank(asked, row.textContent, inp.getAttribute('data-multiselect-value'), session.also) : 9;
        row.hidden = rank === null;
        row.classList.remove('is-next');
        if (rank === null) return;
        shown += 1;
        if (rank < nextRank && !inp.checked && !inp.disabled) { next = inp; nextRank = rank; }
      });
      group.hidden = !shown;
    });
    if (next) next.closest('.form-check').classList.add('is-next');
    return next;
  }

  function _bindCompact(box) {
    var search = box.querySelector('[data-multiselect-search]');
    var all = box.querySelector('[data-multiselect-all]');
    if (!search || !all) return;
    // La recherche n'est pas un réglage : ses évènements ne sortent pas du champ — le volet qui
    // enregistre au geste (`autoSave`) aurait enregistré à chaque lettre.
    ['input', 'change'].forEach(function (type) {
      search.addEventListener(type, function (e) { e.stopPropagation(); _filterPickList(box); });
    });
    search.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') {
        e.preventDefault();           // jamais la soumission du formulaire qui porte le champ
        var next = _filterPickList(box);
        if (!next) return;
        next.click();
        search.value = '';
        _filterPickList(box);
      } else if (e.key === 'Escape' && search.value) {
        e.stopPropagation();          // Échap vide la recherche ; la modale, elle, reste ouverte
        e.preventDefault();
        search.value = '';
        _filterPickList(box);
      }
    });
    all.addEventListener('click', function () {
      all.setAttribute('aria-expanded', all.getAttribute('aria-expanded') === 'true' ? 'false' : 'true');
      _filterPickList(box);
    });
    box.addEventListener('click', function (e) {
      var btn = e.target && e.target.closest ? e.target.closest('[data-multiselect-remove]') : null;
      var inp = btn && document.getElementById(btn.getAttribute('data-multiselect-remove'));
      if (!inp) return;
      // Le geste est celui de la CASE (un vrai `change` du navigateur) ; grisée, elle se retire quand
      // même : c'est la seule façon d'ôter ce que le modèle choisi ne sert pas.
      var off = inp.disabled;
      inp.disabled = false;
      inp.click();
      inp.disabled = off;
      _paintPicked(box);
    });
    // Le grisage par les capacités du modèle arrive après coup (`wama-model-caps.js`).
    box.addEventListener('wama:controls-state', function () { _paintPicked(box); });
    _paintPicked(box);
  }

  /** Une case cochée ou décochée réécrit le JSON du champ caché que `read()` lit. */
  function _bindMultiselect(container) {
    container.querySelectorAll('[data-multiselect-for]').forEach(function (box) {
      var hidden = document.getElementById(box.getAttribute('data-multiselect-for'));
      if (!hidden || box._wpMultiselect) return;
      box._wpMultiselect = true;
      var unchecked = box.getAttribute('data-stores-unchecked') === '1';
      box.addEventListener('change', function () {
        var out = [];
        box.querySelectorAll('input[data-multiselect-value]').forEach(function (inp) {
          if (inp.checked !== unchecked) out.push(inp.getAttribute('data-multiselect-value'));
        });
        hidden.value = JSON.stringify(out);
        _paintPicked(box);
      });
      // L'inspecteur pose la valeur d'une card puis émet `change` sur le champ caché : les cases suivent.
      box._wpFollow = function () {
        var v = _listValue(hidden.value);
        var list = box.querySelector('.wama-multi-list');
        // Une valeur que la liste n'a pas (la card inspectée en porte une à elle) y prend sa case, à la
        // place de celles de la card d'avant ; les options, elles, ne se reconstruisent jamais ici.
        if (list) {
          var own = list.querySelector('[data-own-values]');
          if (own) own.remove();
          var offered = {};
          list.querySelectorAll('input[data-multiselect-value]').forEach(function (inp) {
            offered[inp.getAttribute('data-multiselect-value')] = true;
          });
          list.insertAdjacentHTML('afterbegin',
            _ownGroupHtml(hidden.id, v.filter(function (x) { return !offered[x]; })));
        }
        box.querySelectorAll('input[data-multiselect-value]').forEach(function (inp) {
          inp.checked = (v.indexOf(inp.getAttribute('data-multiselect-value')) >= 0) !== unchecked;
        });
        _paintPicked(box);
      };
      if (hidden.addEventListener) hidden.addEventListener('change', box._wpFollow);
      _bindCompact(box);
      // « Inverser » : chaque case change d'état, puis le champ le DIT comme un geste (`change`).
      box.addEventListener('click', function (e) {
        var btn = e.target && e.target.closest ? e.target.closest('[data-multiselect-invert]') : null;
        if (!btn) return;
        box.querySelectorAll('input[data-multiselect-value]').forEach(function (inp) {
          if (!inp.disabled) inp.checked = !inp.checked;
        });
        tellChoice(box);
      });
    });
  }

  // Une PLAGE entre deux bornes (`interval`, 2026-11-28 — le plan à flouter de l'anonymizer) : un
  // curseur à DEUX poignées sur `min`…`max`. La valeur lue est le JSON `{"low", "high"}` (champ
  // caché qui porte le nom), que le serveur assainit (`param_schema._coerce_interval`) ; `{}` =
  // toute l'étendue. `invertible` : une case garde ce qui est HORS de la plage (`"outside"`).
  // Les CHOIX lus sur la sortie de la card (`options_from`) sont des REPÈRES posés sous la piste —
  // où sont les objets ; sans aucun, le champ dit `empty_label` au lieu d'un curseur sans effet.
  function _intervalValue(v) {
    if (typeof v === 'string') { try { v = JSON.parse(v || '{}'); } catch (e) { v = {}; } }
    return (v && typeof v === 'object' && !Array.isArray(v)) ? v : {};
  }
  // `open_ends` (2026-12-01, la profondeur en mètres : « de 0 à 10 et de 20 m à l'infini ») : une
  // poignée posée à un BOUT laisse ce côté ouvert, et le libellé le dit (« dès 10 m »).
  function _intervalLabel(low, high, unit, outside, openLow, openHigh) {
    var u = unit ? ' ' + unit : '', a = _fmtNum(low, 2), b = _fmtNum(high, 2);
    if (openLow && openHigh) return outside ? 'rien' : 'tout';
    if (openLow) return (outside ? 'au-delà de ' : 'jusqu’à ') + b + u;
    if (openHigh) return (outside ? 'en deçà de ' : 'dès ') + a + u;
    var text = a + ' – ' + b + u;
    return outside ? 'hors de ' + text : text;
  }
  // La PISTE d'une plage : linéaire (les curseurs portent la valeur elle-même), ou LOGARITHMIQUE
  // (`scale: "log"`, 2026-12-01 — de 0,5 à 2 m y prend la place de 25 à 100 m) : les curseurs
  // portent alors une POSITION de 0 à INTERVAL_STEPS, la valeur s'en déduit, arrondie comme le
  // serveur la montre (deux chiffres significatifs, `detections.depth_shown`).
  var INTERVAL_STEPS = 1000;
  function _roundShown(v) { return Number(Number(v).toPrecision(2)); }
  function _intervalTrack(min, max, log) {
    if (!(log && min > 0 && max > min)) {
      return { log: false, toPos: function (v) { return v; }, toVal: function (pos) { return pos; } };
    }
    var span = Math.log(max / min);
    return {
      log: true,
      toPos: function (v) {
        var pos = Math.round(INTERVAL_STEPS * Math.log(Math.max(min, Math.min(max, v)) / min) / span);
        return Math.max(0, Math.min(INTERVAL_STEPS, pos));
      },
      toVal: function (pos) {
        if (pos <= 0) return min;
        if (pos >= INTERVAL_STEPS) return max;
        return Math.max(min, Math.min(max, _roundShown(min * Math.exp(pos / INTERVAL_STEPS * span))));
      },
    };
  }
  registerRenderer('interval', function (p, api) {
    var v = _intervalValue(api.value);
    var hidden = '<input type="hidden" id="' + api.id + '" ' + api.idAttr + ' value="' +
      esc(JSON.stringify(v)) + '">';
    var marks = api.options(p);
    if (p.options_from && !marks.length) {
      return '<div class="small text-muted">' + esc(p.empty_label || 'Rien à borner pour l’instant') +
        '</div>' + hidden;
    }
    var min = Number(p.min != null ? p.min : 0), max = Number(p.max != null ? p.max : 100);
    var track = _intervalTrack(min, max, p.scale === 'log');
    // Un réglage à VARIANTES (`variants`, 2026-12-01) porte son unité dans sa valeur : une valeur
    // d'une autre unité que la variante servie ne se lit pas comme si c'était la même (des mètres
    // pris pour des positions) — les poignées partent de toute l'étendue, la valeur reste postée.
    // Une valeur SANS unité est dans celle de la DÉCLARATION (`base_unit`, posé par la résolution
    // de la variante), comme au serveur — jamais dans celle de la variante servie.
    var own = p.variants ? (v.unit || p.base_unit || p.unit || '') : '';
    var readable = !p.variants || own === (p.unit || '');
    var low = (readable && v.low != null && !isNaN(Number(v.low))) ? Number(v.low) : min;
    var high = (readable && v.high != null && !isNaN(Number(v.high))) ? Number(v.high) : max;
    var outside = !!(readable && p.invertible && v.outside);
    var bounds = track.log
      ? ' min="0" max="' + INTERVAL_STEPS + '" step="1"'
      : ' min="' + esc(min) + '" max="' + esc(max) + '" step="' + esc(p.step || 1) + '"';
    var pmin = track.toPos(min), pmax = track.toPos(max);
    var name = p.label || 'Plage';
    var ticks = marks.map(function (o) {
      var at = (track.toPos(Number(o.value)) - pmin) / ((pmax - pmin) || 1) * 100;
      return (at >= 0 && at <= 100) ? '<i style="left:' + at.toFixed(2) + '%"></i>' : '';
    }).join('');
    var ends = !!p.open_ends;
    var scaleAttrs = (track.log ? ' data-scale="log" data-min="' + esc(min) + '" data-max="' + esc(max) + '"' : '') +
      (ends ? ' data-open-ends="1"' : '') +
      (p.variants ? ' data-value-unit="' + esc(p.unit || '') + '"' : '') +
      (p.on_image ? ' data-on-image="1"' : '') +
      (p.image_axis ? ' data-image-axis="' + esc(p.image_axis) + '"' : '') +
      (p.places ? ' data-places="' + esc(JSON.stringify(p.places)) + '"' : '');
    var shown = _intervalLabel(low, high, p.unit || '', outside, ends && low <= min, ends && high >= max);
    low = track.toPos(low); high = track.toPos(high);
    return '<div class="wama-interval' + (outside ? ' is-outside' : '') + '" data-interval-for="' +
      api.id + '" data-unit="' + esc(p.unit || '') + '"' + scaleAttrs + '>' +
      '<div class="wama-interval-track"><div class="wama-interval-rail">' +
      '<div class="wama-interval-fill"></div>' +
      '<div class="wama-interval-marks">' + ticks + '</div></div>' +
      '<input type="range" class="wama-interval-low"' + bounds + ' value="' + esc(low) +
      '" aria-label="' + esc(name) + ' : borne basse">' +
      '<input type="range" class="wama-interval-high"' + bounds + ' value="' + esc(high) +
      '" aria-label="' + esc(name) + ' : borne haute"></div>' +
      '<div class="d-flex justify-content-between small text-muted">' +
      '<span>' + esc(p.min_label || valueLabel(min, '', p.unit || '')) + '</span>' +
      '<span class="wama-interval-val">' + esc(shown) + '</span>' +
      '<span>' + esc(p.max_label || valueLabel(max, '', p.unit || '')) + '</span></div>' +
      (p.invertible
        ? '<div class="form-check small mb-0"><input class="form-check-input wama-interval-outside"' +
          ' type="checkbox" id="' + api.id + '-outside"' + (outside ? ' checked' : '') + '>' +
          '<label class="form-check-label" for="' + api.id + '-outside">Inverser : hors de la plage' +
          '</label></div>'
        : '') +
      (p.on_image ? '<div class="small text-muted wama-interval-image">' +
                    esc(_intervalImageLabel(v.time, low > pmin || high < pmax || outside)) + '</div>' : '') +
      '</div>' + hidden;
  }, { labelIsBlock: true });

  // L'IMAGE où une plage `on_image` se juge (2026-12-05, la zone de l'anonymizer, `ROADMAP §17bis`),
  // dite sous le curseur : le temps posé par la page qui montrait l'image, sinon la première image de
  // chaque objet (la ⚙ d'une card, l'assistant, un lot : aucune image montrée).
  function _intervalImageLabel(time, bounded) {
    if (!bounded) return '';
    var t = Number(time);
    return (time != null && time !== '' && isFinite(t))
      ? 'Jugée sur l’image à ' + _fmtNum(t, 2) + ' s'
      : 'Jugée sur la première image de chaque objet';
  }

  /** Une poignée bougée (ou la case d'inversion) réécrit le JSON du champ caché que `read()` lit ;
   *  les deux poignées ne se croisent pas, la partie gardée est peinte sur la piste. */
  function _bindInterval(container, imageTime) {
    // Les plages d'un même formulaire qui se jugent sur une image (`on_image`) en partagent UNE : la
    // sélection (la largeur ET la hauteur d'une zone) est définie sur l'image où on l'a réglée en
    // dernier — régler l'une recale les autres, sinon chacune garderait la sienne et le serveur
    // n'en lirait qu'une.
    var onImageBoxes = [];
    container.querySelectorAll('[data-interval-for]').forEach(function (box) {
      var hidden = document.getElementById(box.getAttribute('data-interval-for'));
      if (!hidden || box._wpInterval) return;
      box._wpInterval = true;
      var lowEl = box.querySelector('.wama-interval-low'), highEl = box.querySelector('.wama-interval-high');
      var fill = box.querySelector('.wama-interval-fill'), label = box.querySelector('.wama-interval-val');
      var outsideEl = box.querySelector('.wama-interval-outside');
      // Les curseurs portent des POSITIONS (`min`…`max` des inputs) ; une piste logarithmique dit
      // ses vraies bornes sur la boîte (`data-min` / `data-max`), une linéaire les a sur ses inputs.
      var min = Number(lowEl.min), max = Number(lowEl.max);
      var log = box.getAttribute('data-scale') === 'log';
      var track = _intervalTrack(log ? Number(box.getAttribute('data-min')) : min,
                                 log ? Number(box.getAttribute('data-max')) : max, log);
      var ends = box.getAttribute('data-open-ends') === '1';
      function paint(moved) {
        var low = Number(lowEl.value), high = Number(highEl.value);
        if (low > high) {                      // la poignée bougée s'arrête à l'autre
          if (moved === highEl) { high = low; highEl.value = high; }
          else { low = high; lowEl.value = low; }
        }
        var outside = !!(outsideEl && outsideEl.checked);
        var span = (max - min) || 1;
        fill.style.left = ((low - min) / span * 100) + '%';
        fill.style.width = ((high - low) / span * 100) + '%';
        box.classList.toggle('is-outside', outside);
        // La poignée basse passe DESSUS quand les deux sont au maximum : sinon elle est inatteignable.
        lowEl.style.zIndex = (low >= max) ? 3 : '';
        var openLow = ends && low <= min, openHigh = ends && high >= max;
        if (label) label.textContent = _intervalLabel(track.toVal(low), track.toVal(high),
          box.getAttribute('data-unit') || '', outside, openLow, openHigh);
        return { low: track.toVal(low), high: track.toVal(high), outside: outside,
                 whole: low <= min && high >= max };
      }
      var valueUnit = box.getAttribute('data-value-unit');
      // L'IMAGE où la plage a été réglée (`Param.on_image`, 2026-12-05) : la valeur garde son temps
      // (`time`, secondes — la marque d'un événement de l'axe). Réglée là où une image est MONTRÉE
      // (`opts.imageTime`, l'axe de la page), elle prend le temps de cette image ; ailleurs (la ⚙ d'une
      // card), bouger une poignée ne perd pas celui qu'elle avait.
      var onImage = box.getAttribute('data-on-image') === '1';
      var heldTime = _intervalValue(hidden.value).time;
      var imageEl = box.querySelector('.wama-interval-image');
      function write(moved, quiet) {
        var v = paint(moved);
        var all = v.whole && !v.outside;
        var out = all ? {} : (v.outside ? { low: v.low, high: v.high, outside: true }
                                        : { low: v.low, high: v.high });
        if (!all && valueUnit !== null) out.unit = valueUnit;   // l'unité de la variante servie
        if (onImage) {
          var shown = quiet ? null : (imageTime ? imageTime() : null);
          if (shown != null && isFinite(Number(shown)) && Number(shown) >= 0) {
            heldTime = Math.round(Number(shown) * 1000) / 1000;
            onImageBoxes.forEach(function (other) { if (other.box !== box) other.retime(heldTime); });
          }
          if (!all && heldTime != null) out.time = heldTime;
          if (imageEl) imageEl.textContent = _intervalImageLabel(out.time, !all);
        }
        hidden.value = JSON.stringify(out);
      }
      if (onImage) {
        onImageBoxes.push({ box: box, retime: function (t) { heldTime = t; write(null, true); } });
      }
      box.addEventListener('input', function (e) { write(e.target); });
      box.addEventListener('change', function (e) { write(e.target); });
      // Un clic SUR LA PISTE amène la poignée la plus proche (les curseurs superposés ne reçoivent
      // le pointeur que sur leurs poignées) ; à égale distance, celle du côté du clic.
      var rail = box.querySelector('.wama-interval-rail');
      if (rail) box.querySelector('.wama-interval-track').addEventListener('pointerdown', function (e) {
        if (e.target === lowEl || e.target === highEl || lowEl.disabled) return;
        var rect = rail.getBoundingClientRect();
        if (!rect.width) return;
        var step = Number(lowEl.step) || 1;
        var at = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
        var value = Math.round((min + at * (max - min)) / step) * step;
        var toLow = Math.abs(value - Number(lowEl.value)), toHigh = Math.abs(value - Number(highEl.value));
        var el = (toLow < toHigh || (toLow === toHigh && value < Number(lowEl.value))) ? lowEl : highEl;
        el.value = value;
        el.dispatchEvent(gestureEvent('input'));
        tellChoice(el);
      });
      paint(null);
    });
  }

  /** Pose une PLAGE rendue par `render` (2026-12-06 : la zone tracée sur l'image de la page
   *  d'édition) comme si l'utilisateur en avait bougé les poignées — le même chemin : la valeur
   *  écrite, l'image montrée retenue (`on_image`), l'enregistrement de qui écoute le formulaire.
   *  `outside` donné : la case « Inverser » posée aussi (un rectangle tracé EST la plage gardée).
   *  Rend false quand le formulaire n'a pas cette plage. */
  function placeInterval(container, name, low, high, outside) {
    var hidden = container && container.querySelector('[name="' + name + '"],[data-param="' + name + '"]');
    var box = hidden && hidden.id ? container.querySelector('[data-interval-for="' + hidden.id + '"]') : null;
    var lowEl = box && box.querySelector('.wama-interval-low');
    var highEl = box && box.querySelector('.wama-interval-high');
    if (!lowEl || !highEl || lowEl.disabled) return false;
    var log = box.getAttribute('data-scale') === 'log';
    var track = _intervalTrack(log ? Number(box.getAttribute('data-min')) : Number(lowEl.min),
                               log ? Number(box.getAttribute('data-max')) : Number(lowEl.max), log);
    var outsideEl = box.querySelector('.wama-interval-outside');
    if (outsideEl && outside !== undefined) outsideEl.checked = !!outside;
    lowEl.value = track.toPos(Math.min(low, high));
    highEl.value = track.toPos(Math.max(low, high));
    highEl.dispatchEvent(gestureEvent('input'));
    tellChoice(highEl);
    return true;
  }

  // ── La BOÎTE des axes de l'image (2026-12-07, `ROADMAP §17bis`, idée de Fabien : « les trois
  // curseurs en une présentation ») ──────────────────────────────────────────────────────────────
  // Les plages qu'un schéma déclare sur un axe de l'image (`Param.image_axis` : x la largeur, y la
  // hauteur, z la profondeur) se MONTRENT ensemble au-dessus de leurs curseurs : une boîte en
  // perspective dont la face avant est l'image — la largeur en bas, la hauteur sur le côté, la
  // profondeur sur l'arête qui fuit —, le volume choisi teinté dedans, les objets de la sortie en
  // points à leur place (`Param.places_from`). Ce n'est qu'un RENDU : les curseurs restent la valeur
  // (clavier, valeur exacte ; l'assistant, les lots, le manifeste n'en savent rien). Sans profondeur
  // mesurée, la boîte est un rectangle.
  var PLACE_BOX = { ox: 14, oy: 62, w: 176, h: 112, dx: 66, dy: -46 };

  /** Le dessin (SVG) de la boîte — `model` : `{x, y, z}` les fractions GARDÉES de chaque axe
   *  (`WamaPreviewOverlay.spanRanges` ; `z` absent : pas de profondeur, un rectangle) et `points`
   *  `[[fx, fy, fz]]` en fractions de leur axe (`fz` null : profondeur inconnue — jamais écartée, comme
   *  au floutage, posée sur la face avant). Un point est DANS la sélection quand chacun de ses axes
   *  l'est. L'élément racine dit `data-inside` / `data-total`. */
  function placeBoxSvg(model) {
    var B = PLACE_BOX, deep = !!(model && model.z);
    var dx = deep ? B.dx : 0, dy = deep ? B.dy : 0;
    function at(fx, fy, fz) { return [B.ox + fx * B.w + (fz || 0) * dx, B.oy + fy * B.h + (fz || 0) * dy]; }
    function poly(corners) {
      return corners.map(function (c) {
        var q = at(c[0], c[1], c[2]);
        return q[0].toFixed(1) + ',' + q[1].toFixed(1);
      }).join(' ');
    }
    function line(a, b, extra) {
      var p = at(a[0], a[1], a[2]), q = at(b[0], b[1], b[2]);
      return '<line x1="' + p[0].toFixed(1) + '" y1="' + p[1].toFixed(1) + '" x2="' + q[0].toFixed(1) +
        '" y2="' + q[1].toFixed(1) + '"' + (extra || '') + '/>';
    }
    function within(ranges, v) {
      return v == null || ranges.some(function (r) { return v >= r[0] - 1e-9 && v <= r[1] + 1e-9; });
    }
    var xs = (model && model.x) || [[0, 1]], ys = (model && model.y) || [[0, 1]];
    var zs = deep ? model.z : [[0, 0]];
    var out = [];
    // Le cadre : la face avant (l'image), et la face du fond reliée par les arêtes qui fuient.
    var frame = ' fill="none" stroke="currentColor" stroke-opacity="0.45"';
    out.push('<polygon class="wama-place-box-frame" points="' + poly([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]]) + '"' + frame + '/>');
    if (deep) {
      // Vues de face, en haut à droite : trois arêtes CACHÉES (le coin du fond en bas à gauche), en pointillé.
      var hidden = frame + ' stroke-dasharray="3 2"';
      out.push(line([0, 0, 1], [1, 0, 1], frame), line([1, 0, 1], [1, 1, 1], frame),
               line([0, 0, 1], [0, 1, 1], hidden), line([0, 1, 1], [1, 1, 1], hidden));
      [[0, 0], [1, 0], [1, 1], [0, 1]].forEach(function (c) {
        out.push(line([c[0], c[1], 0], [c[0], c[1], 1], c[0] === 0 && c[1] === 1 ? hidden : frame));
      });
    }
    // Le volume choisi : un pavé par combinaison des parties gardées (une plage inversée en donne deux).
    var tint = ' style="fill:var(--bs-info);fill-opacity:0.18;stroke:var(--bs-info)"';
    xs.forEach(function (rx) {
      ys.forEach(function (ry) {
        zs.forEach(function (rz) {
          var x0 = rx[0], x1 = rx[1], y0 = ry[0], y1 = ry[1], z0 = rz[0], z1 = rz[1];
          out.push('<polygon class="wama-place-box-volume" points="' + poly([[x0, y1, z0], [x1, y1, z0], [x1, y1, z1],
            [x1, y0, z1], [x0, y0, z1], [x0, y0, z0]]) + '"' + tint + '/>');
          if (deep) {
            var edge = ' style="stroke:var(--bs-info)" stroke-opacity="0.6"';
            out.push(line([x1, y0, z0], [x0, y0, z0], edge), line([x1, y0, z0], [x1, y1, z0], edge),
                     line([x1, y0, z0], [x1, y0, z1], edge));
          }
        });
      });
    });
    // Les objets, les plus lointains d'abord (un proche passe devant).
    var points = ((model && model.points) || []).filter(function (pt) { return pt && pt[0] != null && pt[1] != null; });
    var inside = 0;
    points.slice().sort(function (a, b) { return (b[2] || 0) - (a[2] || 0); }).forEach(function (pt) {
      var kept = within(xs, pt[0]) && within(ys, pt[1]) && (!deep || within(zs, pt[2]));
      if (kept) inside += 1;
      var q = at(pt[0], pt[1], deep ? pt[2] : 0);
      out.push('<circle class="wama-place-box-object' + (kept ? ' is-kept' : '') + '" cx="' + q[0].toFixed(1) +
        '" cy="' + q[1].toFixed(1) + '" r="2.6" stroke="currentColor" stroke-width="0.6"' +
        (kept ? ' style="fill:var(--bs-warning)"' : ' fill="none" stroke-opacity="0.55"') +
        (deep && pt[2] == null ? ' stroke-dasharray="1.5 1"' : '') + '/>');
    });
    // Les arêtes nommées : la largeur en bas, la hauteur sur le côté, la profondeur sur l'arête qui fuit.
    var caption = ' font-size="9" fill="currentColor" fill-opacity="0.7"';
    var bottom = at(0.5, 1, 0), side = at(0, 0.5, 0), back = at(1, 1, 0.5);
    out.push('<text x="' + bottom[0].toFixed(1) + '" y="' + (bottom[1] + 10).toFixed(1) + '" text-anchor="middle"' + caption + '>Largeur</text>');
    out.push('<text x="' + (side[0] - 4).toFixed(1) + '" y="' + side[1].toFixed(1) + '" text-anchor="middle" transform="rotate(-90 ' +
             (side[0] - 4).toFixed(1) + ' ' + side[1].toFixed(1) + ')"' + caption + '>Hauteur</text>');
    if (deep) {
      out.push('<text x="' + (back[0] + 6).toFixed(1) + '" y="' + (back[1] + 4).toFixed(1) + '"' + caption + '>Profondeur</text>');
    }
    var width = B.ox + B.w + dx + (deep ? 52 : 6), top = deep ? B.oy + dy - 6 : B.oy - 6;
    var height = B.oy + B.h + 14 - top;
    return '<svg class="wama-place-box-svg" role="img" viewBox="0 ' + top + ' ' + width + ' ' + height + '"' +
      ' data-inside="' + inside + '" data-total="' + points.length + '"' +
      ' aria-label="' + esc((deep ? 'Largeur, hauteur et profondeur choisies : ' : 'Largeur et hauteur choisies : ') +
        inside + ' objet(s) sur ' + points.length + ' dans la sélection') + '"' +
      ' style="width:100%;max-width:' + (deep ? 340 : 240) + 'px;height:auto;display:block;margin:0 auto">' +
      out.join('') + '</svg>';
  }

  /** La lecture d'un curseur d'axe AFFICHÉ : ce qu'il garde, en fractions de sa piste (ses poignées et
   *  sa case « Inverser », `spanRanges`), et `at(valeur)` la fraction d'une valeur sur la MÊME piste
   *  (logarithmique pour la profondeur en mètres). None sans curseur. */
  function _axisReading(div) {
    var lowEl = div && div.querySelector('.wama-interval-low'), highEl = div && div.querySelector('.wama-interval-high');
    var overlay = global.WamaPreviewOverlay;
    if (!lowEl || !highEl || !overlay || !overlay.spanRanges) return null;
    var log = div.getAttribute('data-scale') === 'log';
    var pmin = Number(lowEl.min), pmax = Number(lowEl.max);
    var track = _intervalTrack(log ? Number(div.getAttribute('data-min')) : pmin,
                               log ? Number(div.getAttribute('data-max')) : pmax, log);
    var outsideEl = div.querySelector('.wama-interval-outside');
    return {
      ranges: overlay.spanRanges({ low: Number(lowEl.value), high: Number(highEl.value),
                                   outside: !!(outsideEl && outsideEl.checked), min: pmin, max: pmax }),
      at: function (v) {
        if (v == null || !isFinite(Number(v))) return null;
        return Math.max(0, Math.min(1, (track.toPos(Number(v)) - pmin) / ((pmax - pmin) || 1)));
      },
    };
  }

  /** Pose la boîte au-dessus du premier curseur d'axe, et la redessine à chaque mouvement d'une
   *  poignée (une zone tracée sur l'image compris : `placeInterval` bouge les poignées). Rien sans
   *  largeur ET hauteur déclarées, ni sans objets à placer. */
  function _bindPlaceBox(container) {
    var divs = {};
    container.querySelectorAll('[data-image-axis]').forEach(function (div) {
      var axis = div.getAttribute('data-image-axis');
      if (!divs[axis]) divs[axis] = div;
    });
    container._wpPlaceBox = null;
    if (!divs.x || !divs.y) return;
    var source = ['x', 'y', 'z'].map(function (a) { return divs[a]; })
      .filter(function (div) { return div && div.hasAttribute('data-places'); })[0];
    var places = [];
    try { places = JSON.parse(source ? source.getAttribute('data-places') : '[]') || []; } catch (e) { places = []; }
    if (!places.length) return;
    var rows = ['x', 'y', 'z'].map(function (a) { return divs[a] && divs[a].closest('[data-param-row]'); })
      .filter(Boolean);
    rows.sort(function (a, b) { return (a.compareDocumentPosition(b) & 4) ? -1 : 1; });
    var holder = document.createElement('div');
    holder.className = 'wama-place-box mb-2';
    rows[0].parentNode.insertBefore(holder, rows[0]);
    function paint() {
      var x = _axisReading(divs.x), y = _axisReading(divs.y), z = divs.z ? _axisReading(divs.z) : null;
      if (!x || !y) { holder.innerHTML = ''; return; }
      var deep = !!z && places.some(function (pl) { return pl && pl[2] != null; });
      var svg = placeBoxSvg({
        x: x.ranges, y: y.ranges, z: deep ? z.ranges : null,
        points: places.map(function (pl) { return [x.at(pl[0]), y.at(pl[1]), deep ? z.at(pl[2]) : null]; }),
      });
      var counts = /data-inside="(\d+)" data-total="(\d+)"/.exec(svg) || [0, 0, 0];
      holder.innerHTML = svg + '<div class="small text-muted text-center">' + counts[1] + ' objet(s) sur ' +
        counts[2] + ' dans la sélection</div>';
    }
    container._wpPlaceBox = paint;
    if (!container._wpPlaceBoxBound) {
      container._wpPlaceBoxBound = true;
      ['input', 'change'].forEach(function (ev) {
        container.addEventListener(ev, function () { if (container._wpPlaceBox) container._wpPlaceBox(); });
      });
    }
    paint();
  }

  function controlHtml(p, ctx, value, resolver) {
    // dom_id : pont de MIGRATION — réutilise l'ID legacy d'un volet existant pour ne pas casser
    // le JS qui le référence (read/apply/save/async). Sinon ID schéma-driven 'wp-{ctx}-{name}'.
    const id = perCtx(p.dom_id, ctx) || ('wp-' + ctx + '-' + p.name);
    const idA = idAttr(ctx, p.name);
    const v = (value !== undefined && value !== null) ? value : p.default;

    // Aide : help_html (brut, ex. lien modal) prime sur help (échappé). Réutilisé par TOUS les types.
    // Son id (`<id>-hint`) la fait taire sous la phrase d'un seul moyen (`_showSoleMeans`).
    const hintOpen = '<small class="text-muted d-block" id="' + id + '-hint">';
    let helpEl = p.help_html
      ? hintOpen + p.help_html + '</small>'
      : (p.help ? hintOpen + esc(p.help) + '</small>' : '');

    const api = {
      id: id, idAttr: idA, ctx: ctx, value: v, resolver: resolver, helpEl: helpEl, esc: esc,
      options: function (pp) { return optionsFor(pp || p, resolver); },
      selectOptionsHtml: function (pp, vv) {
        return selectInnerHtml(pp || p, vv !== undefined ? vv : v, resolver);
      }
    };

    const r = rendererFor(p.type);
    const inner = r.render(p, api);
    if (r.standalone) return inner;   // le renderer a rendu son libellé et son aide lui-même
    // Un seul moyen tranché AU RENDU (choix fixes, `api.sole`) : l'aide naît tue, comme par
    // `_showSoleMeans` pour une liste arrivée après coup.
    if (api.sole && helpEl) helpEl = helpEl.replace(hintOpen, hintOpen.slice(0, -1) + ' hidden>');

    // Icône optionnelle (déclarée dans le schéma) — STRUCTURE seulement ; le look reste en CSS.
    const ic = p.icon ? '<i class="fas ' + esc(p.icon) + ' me-1"></i>' : '';
    const label = !p.label
      ? ''   // pas de label déclaré → on n'en rend aucun (évite un libellé vide/redondant)
      : (r.labelIsBlock
          ? '<div class="form-label small mb-1">' + ic + esc(p.label) + '</div>'
          : '<label class="form-label small mb-1" for="' + id + '">' + ic + esc(p.label) + '</label>');
    // Aide MODÈLE dynamique (desc courte + ⓘ longue + VRAM) : placeholder rempli par WamaModelHelp
    // dans render() pour les types qui déclarent la capacité `modelHelp` (catalogue model_manager).
    const modelHelp = (r.modelHelp && (p.help_source || p.help_fallback))
      ? '<div class="wama-model-help small text-muted mt-1" id="' + id + '-help"></div>' : '';
    return label + inner + (r.helpInside ? '' : helpEl) + modelHelp;
  }

  function _showIfAttr(cond) {
    if (!cond) return '';
    return ' data-show-if="' + esc(typeof cond === 'string' ? cond : JSON.stringify(cond)) + '"';
  }

  // CE QU'UN RÉGLAGE EXIGE DU MODÈLE, dérivé des process qu'il périme (2026-11-05). Pure : un
  // réglage ne sert que les process de son `stales` ; si CHACUN déclare ce qu'il exige du modèle de
  // la card (`ProcessSpec.needs`), le réglage l'exige aussi — l'une de ces exigences suffit
  // (`{any: [...]}` quand il en sert plusieurs : le modèle des partitions complètes sert l'entrée ET
  // la sortie). Un réglage d'un process sans exigence (le rendu) n'exige rien. -> `{needs, field}`
  // ou null.
  function settingNeeds(p, processes) {
    const byKey = {};
    (processes || []).forEach(function (proc) { byKey[proc.key] = proc; });
    const served = (p.stales || []).filter(function (k) { return k in byKey; });
    if (!served.length || !served.every(function (k) { return byKey[k].needs && byKey[k].model_field; })) {
      return null;
    }
    const all = served.map(function (k) { return byKey[k].needs; });
    return { needs: all.length === 1 ? all[0] : { any: all }, field: byKey[served[0]].model_field };
  }

  // SECTIONS PAR PROCESS (2026-10-26, demande de Fabien : « des sections automatiques en accordéon
  // par sous-process » dans la modale et le volet). Pure : `params` (non avancés) et les process de
  // l'app dans l'ordre de son pipeline (`[{key, label, optional, depends_on, toggle, watched…}]`, `window.WAMA_APP_PROCESSES`,
  // posé par la page de base) → `{general: [noms], sections: [{key, label, names}]}`, ou null quand
  // il n'y aurait qu'une seule case à ranger (rien à structurer). Un réglage va dans la section du
  // SEUL process qu'il périme (`stales`) ; s'il en périme plusieurs, en tête (la consigne, le
  // modèle) — sauf s'ils sont tous OPTIONNELS, ou tous des étapes de TÊTE (`depends_on` vide) dont
  // seule la première est requise : le premier d'entre eux (le modèle des deux partitions complètes
  // du composer ; le redressement des pages du reader, lecture du texte ou d'une partition). Sans
  // `stales` : en tête.
  // Une section SERT aussi les process optionnels de ses réglages partagés qui n'ont pas de section
  // à eux : son titre les nomme tous (2026-10-28, Fabien — le modèle de langage du reader sert la
  // mise en forme ET l'analyse : « Mise en forme · Analyse »). Dérivé des `stales`, rien à déclarer.
  //
  // UNE SECTION PAR ÉTAPE, DANS L'ORDRE CHRONOLOGIQUE, SON INTERRUPTEUR EN TÊTE (2026-11-07,
  // décision de Fabien, sur la cartographie des dix apps) :
  //   • un réglage rejoint le process qui le SURVEILLE (`processes[].watched`, la donnée du
  //     serveur `watched_of` — ses `stales`, et ce que le process déclare : la sortie surveille
  //     ses réglages communs, qui ne déclaraient aucun `stales` et passaient EN TÊTE) ;
  //   • l'INTERRUPTEUR d'un process (`processes[].toggle`) ne va plus dans un corps : il devient
  //     l'en-tête de la section de son étape (`section.toggle`), qui existe même sans autre
  //     réglage — repliées, les en-têtes forment la rangée des interrupteurs, dans l'ordre du
  //     pipeline. Avant, un interrupteur sans `stales` tombait en tête, un autre dans sa section.
  //
  // LA ⚙ D'UNE ÉTAPE (`focus`, 2026-11-08) : un réglage partagé que CETTE étape surveille se range
  // sous elle, et sa section ne nomme qu'elle. Sans cela, la ⚙ de « Paroles chantées » montrait le
  // modèle d'écoute sous le titre « Paroles de l'entrée » — la première étape optionnelle qui le
  // partage —, et celle de « Partition jouée » le modèle des partitions sous « Partition complète ».
  function processSections(params, processes, focus) {
    const order = {}, optional = {}, root = {}, label = {}, byToggle = {}, watchers = {};
    (processes || []).forEach(function (p, i) {
      order[p.key] = i; optional[p.key] = !!p.optional; label[p.key] = p.label;
      // Une étape de tête se SAIT (`depends_on` servi, vide) ; un process qui ne le dit pas n'en
      // est pas une.
      root[p.key] = Array.isArray(p.depends_on) && !p.depends_on.length;
      if (p.toggle) byToggle[p.toggle] = p.key;
      (p.watched || []).forEach(function (name) {
        (watchers[name] = watchers[name] || []).push(p.key);
      });
    });
    const buckets = {}, served = {}, general = [], switches = {};
    (params || []).forEach(function (p) {
      // Un interrupteur rendu en case simple (pas en pilules — la condition même du renderer
      // `toggle` : DEUX pilules ; le schéma sérialise `pills: []` pour un switch, vu au navigateur
      // le 2026-11-07) : l'en-tête de son étape.
      const pills = Array.isArray(p.pills) && p.pills.length === 2;
      if (p.name in byToggle && (!p.type || p.type === 'toggle') && !pills) {
        switches[byToggle[p.name]] = p.name;
        return;
      }
      const keys = (p.stales || []).concat(watchers[p.name] || [])
        .filter(function (k, i, all) { return k in order && all.indexOf(k) === i; })
        .sort(function (a, b) { return order[a] - order[b]; });
      let target = null;
      const focused = !!focus && keys.indexOf(focus) !== -1;
      if (focused) target = focus;
      else if (keys.length === 1) target = keys[0];
      else if (keys.length > 1 && keys.every(function (k) { return optional[k]; })) target = keys[0];
      // Des étapes de TÊTE seulement (`depends_on` vide), la première requise et les AUTRES
      // optionnelles : le réglage sert l'étape d'entrée et ce qui peut la remplacer ou s'y ajouter ;
      // il va avec elle (2026-12-15, Fabien : le modèle de redressement du reader, qui sert la
      // lecture du texte ET celle d'une partition, était seul en tête du volet, hors de la section
      // « Lecture »). Deux têtes REQUISES (la transcription et les images-clés du describer, qui
      // jouent toutes deux) : le réglage reste en tête.
      else if (keys.length > 1 && keys.every(function (k) { return root[k]; }) &&
               keys.slice(1).every(function (k) { return optional[k]; })) target = keys[0];
      if (target) {
        (buckets[target] = buckets[target] || []).push(p.name);
        served[target] = (served[target] || []).concat(focused ? [focus] : keys);
      } else general.push(p.name);
    });
    const own = function (k) { return buckets[k] || switches[k]; };
    const title = function (key) {
      const also = (served[key] || []).filter(function (k, i, all) {
        return k !== key && !own(k) && all.indexOf(k) === i;
      });
      return [key].concat(also).map(function (k) { return label[k]; }).join(' · ');
    };
    const sections = (processes || []).filter(function (p) { return own(p.key); })
      .map(function (p) {
        return { key: p.key, label: title(p.key), names: buckets[p.key] || [],
                 toggle: switches[p.key] || '' };
      });
    const visible = general.length ? 1 : 0;
    return sections.length + visible >= 2 ? { general: general, sections: sections } : null;
  }

  // Enveloppe d'un groupe déclaré (ParamGroup) : titre + corps ; show_if de GROUPE géré par
  // _bindConditional comme celui d'un champ ; collapsed → <details> natif (zéro JS) ;
  // `collapsible` (les sections par process) → <details> OUVERT, qu'on replie d'un clic.
  function _groupWrap(meta, inner) {
    if (!inner) return '';
    const ic = meta.icon ? '<i class="fas ' + esc(meta.icon) + ' me-1"></i>' : '';
    const title = ic + esc(meta.title || '');
    // Un groupe TITRÉ est une section qu'on range (`WamaLayout.sections`) ; sans titre, il n'est qu'un corps.
    const attrs = ' data-group="' + esc(meta.key) + '"' +
      (meta.title ? ' data-wama-section="' + esc(meta.key) + '"' : '') + _showIfAttr(meta.show_if);
    const body = 'wama-param-group-body' + (meta.columns === 2 ? ' wama-param-group-cols-2' : '');
    if (meta.collapsed || meta.collapsible) {
      return '<details class="wama-param-group"' + attrs + (meta.collapsed ? '' : ' open') + '>' +
        '<summary class="wama-param-group-title">' + title + '</summary>' +
        '<div class="' + body + '">' + inner + '</div></details>';
    }
    // Sans titre (un sous-groupe qui porterait le nom de la section qui le contient) : le corps
    // seul, qui garde sa condition (`show_if`) et ses colonnes.
    return '<div class="wama-param-group"' + attrs + '>' +
      (meta.title ? '<div class="wama-param-group-title">' + title + '</div>' : '') +
      '<div class="' + body + '">' + inner + '</div></div>';
  }

  // L'EN-TÊTE d'une section d'étape porte son interrupteur (2026-11-07) : le MÊME champ que le
  // renderer `toggle` (même identité `name=` / `data-param=`, même id, même valeur lue par
  // `read()`), sans son libellé — c'est le titre de la section qui le nomme. Son aide passe en
  // tête du corps. Ce que le process exige du modèle (`needs`) et ce qui l'IMPOSE — le modèle
  // (`required_by`) ou une autre étape activée (`required_by_steps`, 2026-11-18 : leurs
  // interrupteurs et leurs noms) — sont posés sur l'interrupteur : `_bindProcessNeeds` le grise ou
  // le verrouille.
  function _processSectionHtml(section, toggleP, inner, ctx, value, proc) {
    const key = section.key;
    let sw = '', help = '', both = '', on = true;
    if (toggleP) {
      const id = perCtx(toggleP.dom_id, ctx) || ('wp-' + ctx + '-' + toggleP.name);
      const v = (value !== undefined && value !== null) ? value : toggleP.default;
      on = switchShown(v);
      both = _bothHtml(id, toggleP, v);
      const field = proc && proc.model_field;
      let attrs = '';
      if (field && proc.needs) attrs += ' data-needs="' + esc(JSON.stringify(proc.needs)) + '"';
      if (field && proc.required_by) {
        attrs += ' data-imposed-by="' + esc(JSON.stringify(proc.required_by)) + '"';
      }
      if (attrs) attrs += ' data-needs-field="' + esc(field) + '"';
      if (proc && proc.required_by_steps && proc.required_by_steps.length) {
        attrs += ' data-imposed-by-steps="' + esc(JSON.stringify(proc.required_by_steps)) + '"';
      }
      sw = '<span class="wama-proc-switch" data-param-row="' + esc(toggleP.name) + '"' + attrs + '>' +
        '<span class="form-check form-switch"><input class="form-check-input" type="checkbox" id="' +
        id + '" ' + idAttr(ctx, toggleP.name) + (on ? ' checked' : '') + ' aria-label="' +
        esc(section.label) + '"></span></span>';
      help = toggleP.help_html ? '<small class="text-muted d-block mb-2">' + toggleP.help_html + '</small>'
        : (toggleP.help ? '<small class="text-muted d-block mb-2">' + esc(toggleP.help) + '</small>' : '');
    }
    // Repliée par défaut (2026-11-07) : l'utilisateur qui garde les réglages par défaut ne voit
    // que la rangée des étapes ; il ouvre celle qu'il veut régler. Une étape qu'on ACTIVE
    // s'ouvre (`_bindProcessSwitches`) : ses réglages apparaissent sous son interrupteur.
    return '<details class="wama-param-group wama-proc-section' + (on ? '' : ' wama-proc-section--off') +
      '" data-group="_process_' + esc(key) + '" data-wama-section="_process_' + esc(key) + '" data-process="' + esc(key) + '"' +
      (toggleP ? ' data-process-toggle="' + esc(toggleP.name) + '"' : '') + '>' +
      '<summary class="wama-param-group-title wama-proc-head"><span class="wama-proc-title">' +
      '<i class="fas fa-diagram-project me-1"></i>' + esc(section.label) +
      '<small class="wama-proc-note" hidden></small></span>' + sw + '</summary>' +
      '<div class="wama-param-group-body">' + help + both + inner + '</div></details>';
  }

  function render(container, schema, opts) {
    if (!container) return;
    opts = opts || {};
    const ctx = opts.context || 'panel';
    const values = opts.values || {};
    // Resolver PAR DÉFAUT = le registre commun des sources de PAGE (2026-09-01). Avant, une
    // app devait passer sa propre fonction pour que `options_source` résolve quoi que ce soit
    // — d'où les TROIS resolvers `formats` recopiés dans le converter (modale d'item, modale
    // de lot, volet), tous adossés à la même table que `PAGE_OPTION_SOURCES`. Le moteur sait
    // désormais résoudre seul ce que le SCHÉMA déclare ; une app ne passe un resolver que
    // pour une source qui lui est PROPRE. `resolvePageOptions` rend null hors de sa famille,
    // et `optionsFor`/`selectInnerHtml` continuent alors la chaîne (option_groups, choices).
    const resolver = opts.optionsResolver
      || function (p) { return resolvePageOptions(p, values, ctx); };

    const params = (schema || []).filter(function (p) {
      return !p.contexts || p.contexts.indexOf(ctx) !== -1;
    });
    const procs = opts.processes || global.WAMA_APP_PROCESSES || [];
    // L'INTERRUPTEUR D'UNE ÉTAPE porte le libellé de l'étape (2026-11-08, décision de Fabien) : la
    // bande et l'en-tête de section disaient « Partition jouée », la case rendue à plat (une ⚙
    // d'étape, le volet) « Partition de sortie (instruments) ». Lu sur l'étape, jamais recopié.
    const stepOfToggle = {};
    procs.forEach(function (proc) { if (proc.toggle) stepOfToggle[proc.toggle] = proc.label; });
    function rowHtml(p) {
      if (stepOfToggle[p.name] && (!p.type || p.type === 'toggle')) {
        p = Object.assign({}, p, { label: stepOfToggle[p.name] });
      }
      const value = (p.name in values) ? values[p.name] : undefined;
      // Types `noRow` (hidden) : input nu, sans wrapper visible (pas de marge/label).
      if (typeSupports(p.type, 'noRow')) return controlHtml(p, ctx, value, resolver);
      const needs = settingNeeds(p, procs);
      return '<div class="wama-param mb-2" data-param-row="' + esc(p.name) + '"' +
        _showIfAttr(p.show_if) +
        (needs ? ' data-needs="' + esc(JSON.stringify(needs.needs)) + '" data-needs-field="' +
                 esc(needs.field) + '"' : '') +
        (p.advanced ? ' data-advanced="1"' : '') + '>' +
        controlHtml(p, ctx, value, resolver) + '</div>';
    }

    // Les réglages AVANCÉS sans groupe forment le groupe implicite « Avancé », replié, en dernier —
    // sur TOUTE surface, groupes déclarés ou non (2026-10-22, Fabien : « c'est là si l'utilisateur
    // veut aller plus loin, mais s'il n'y touche pas, ça ne surcharge pas l'interface »). Il ne se
    // formait qu'avec `opts.groups` : le volet d'une app sans groupes montrait l'avancé à plat.
    const advancedGroup = function (adv) {
      return _groupWrap({ key: '_advanced', title: opts.advancedTitle || 'Avancé',
                          icon: 'fa-sliders', collapsed: true }, adv.map(rowHtml).join(''));
    };
    const isAdvanced = function (p) { return p.advanced && p.type !== 'hidden'; };
    const groups = (Array.isArray(opts.groups) && opts.groups.length) ? opts.groups : null;
    // Les SECTIONS PAR ÉTAPE (`processSections`) priment sur toute autre structure (2026-11-07) :
    // une app qui déclare des groupes (ParamGroup : l'imager, l'anonymizer, le converter) les
    // garde, DANS la section de chaque étape. Avancés compris : un réglage avancé d'une étape
    // va dans un « Avancé » replié de SA section ; seuls ceux qu'aucune étape ne prend restent
    // dans le « Avancé » commun, en dernier.
    const sections = processSections(params.filter(function (p) { return p.type !== 'hidden'; }), procs,
                                     opts.processFocus);
    let html;
    if (sections) {
      const byName = {}, procByKey = {};
      params.forEach(function (p) { byName[p.name] = p; });
      procs.forEach(function (p) { procByKey[p.key] = p; });
      const norm = function (s) { return String(s || '').trim().toLowerCase(); };
      // Les réglages d'un bloc, sous-groupés par leur groupe DÉCLARÉ (ordre déclaré) ; un
      // sous-groupe qui porterait le nom de sa section perd son titre, pas sa condition.
      const grouped = function (list, blockTitle) {
        if (!groups) return list.map(rowHtml).join('');
        const byGroup = {}, loose = [];
        list.forEach(function (p) {
          if (p.group) (byGroup[p.group] = byGroup[p.group] || []).push(p); else loose.push(p);
        });
        const known = {};
        groups.forEach(function (meta) { known[meta.key] = true; });
        Object.keys(byGroup).forEach(function (g) {
          if (!known[g]) { loose.push.apply(loose, byGroup[g]); }
        });
        return loose.map(rowHtml).join('') + groups.map(function (meta) {
          const own = byGroup[meta.key];
          if (!own) return '';
          const named = norm(meta.title) && norm(meta.title) !== norm(blockTitle);
          return _groupWrap(Object.assign({}, meta, named ? {} : { title: '', icon: '' },
                                          { collapsible: false }),
                            own.map(rowHtml).join(''));
        }).join('');
      };
      const advancedIn = function (key, list) {
        return list.length ? _groupWrap({ key: '_advanced_' + key, title: opts.advancedTitle || 'Avancé',
                                          icon: 'fa-sliders', collapsed: true }, grouped(list, ''))
          : '';
      };
      const placed = {};
      sections.sections.forEach(function (s) {
        s.names.forEach(function (n) { placed[n] = true; });
        if (s.toggle) placed[s.toggle] = true;
      });
      const head = params.filter(function (p) { return !placed[p.name]; });
      html = grouped(head.filter(function (p) { return !isAdvanced(p); }), '') +
        sections.sections.map(function (s) {
          const own = s.names.map(function (n) { return byName[n]; });
          const toggleP = s.toggle ? byName[s.toggle] : null;
          return _processSectionHtml(s, toggleP,
            grouped(own.filter(function (p) { return !isAdvanced(p); }), s.label) +
            advancedIn(s.key, own.filter(isAdvanced)),
            ctx, toggleP ? values[toggleP.name] : undefined, procByKey[s.key]);
        }).join('') + advancedGroup(head.filter(isAdvanced));
    } else if (groups) {
      // Rendu par GROUPES déclarés (ParamGroup) : 1) champs hors groupe non avancés (ordre schéma),
      // 2) groupes dans l'ordre déclaré, 3) avancés sans groupe → groupe implicite « Avancé » replié.
      const byGroup = {};
      const flat = [], adv = [];
      params.forEach(function (p) {
        if (p.group) (byGroup[p.group] = byGroup[p.group] || []).push(p);
        else if (isAdvanced(p)) adv.push(p);
        else flat.push(p);
      });
      html = flat.map(rowHtml).join('') +
        opts.groups.map(function (meta) {
          // Au volet, le titre d'un groupe le replie d'un clic, comme celui d'une étape (2026-12-31).
          return _groupWrap(ctx === 'panel' ? Object.assign({ collapsible: !!meta.title }, meta) : meta,
                            (byGroup[meta.key] || []).map(rowHtml).join(''));
        }).join('') + advancedGroup(adv);
    } else {
      // Sans groupes déclarés ni pipeline à structurer, un `group` ne désigne rien : seul
      // `advanced` range le réglage.
      html = params.filter(function (p) { return !isAdvanced(p); }).map(rowHtml).join('') +
        advancedGroup(params.filter(isAdvanced));
    }

    container.innerHTML = html;
    _bindConditional(container);
    _bindMapping(container);
    _bindMultiselect(container);
    _bindSeveral(container);
    _bindBoth(container);
    _bindInterval(container, opts.imageTime);
    _bindPlaceBox(container);
    _bindModelHelp(container, schema, ctx);
    _bindCapFrom(container, schema, ctx, values);
    _bindProcessNeeds(container, schema, ctx);
    _bindProcessSwitches(container);
    _bindWriteFrom(container);
    _bindKeywords(container);
    _bindDefaultFrom(container, schema, ctx);
    _bindIntentEffects(container, schema, ctx);
    _bindOptionSources(container, schema, ctx, null, values);
    _avertirSourcesNonResolues(container, params, ctx);
  }

  // Garde « clé qui ne résout nulle part » — PORTÉE AU COMMUN le 2026-09-01. Elle n'existait
  // que dans le resolver ÉMIS par le générateur d'apps ; les 10 apps écrites à la main n'en
  // avaient aucune, et un select vide n'y disait pas s'il l'était par absence d'options ou
  // par défaut de câblage. On ne signale QUE le cas insoluble : ni resolver, ni registre de
  // page, ni statique, ni endpoint async (ceux-là se peuplent après ce point).
  function _avertirSourcesNonResolues(container, params, ctx) {
    params.forEach(function (p) {
      if (!p.options_source || OPTION_SOURCES[p.options_source]) return;
      const sel = container.querySelector('[data-param="' + p.name + '"], [name="' + p.name + '"]');
      if (!sel || sel.tagName !== 'SELECT' || sel.options.length) return;
      console.warn('[WamaParams] options_source « ' + p.options_source + ' » (' + p.name +
                   ', contexte ' + ctx + ') : aucune source ne la résout — la déclarer au ' +
                   'registre commun PAGE_OPTION_SOURCES, ou fournir un optionsResolver.');
    });
  }

  // Sources d'options ASYNC centralisées (manifeste) : options_source → endpoint renvoyant {groups}.
  // Ex. 'voices' → /common/api/voices/ (peuple les optgroups voix sans markup serveur par app).
  // Surchageable via window.WAMA_OPTION_SOURCES. Si la clé n'est pas connue ici, l'app fournit un
  // optionsResolver synchrone à la place (rétro-compatible).
  // `catalog` (2026-08-31, route F4b) : les options d'un select de MODÈLE viennent du
  // CATALOGUE, plus d'une liste écrite dans l'app. Le domaine se déclare au schéma via
  // `options_query` (cf. ci-dessous) — sans quoi une clé, qui ne porte qu'une URL fixe,
  // ne saurait pas DE QUOI parler.
  // `avatar_gallery` (2026-10-12) : les avatars que l'utilisateur peut NOMMER — la liste même que
  // résout `designate_named_avatar` (`avatarizer/system_assets.py`). Elle n'était servie que par la
  // vue du Studio, en option de page : la clé était déclarée sans être résolue nulle part ailleurs.
  // Les affinages du tirage « auto » qui nomment UN champ de l'élément, dont la valeur part avec la
  // prévision sous leur propre nom — `auto_model.FIELD_RESOLUTION_KEYS`, hors `needs` (des paires) ;
  // `tests_auto_model` vérifie que les deux listes disent la même chose.
  var FIELD_REFINEMENTS = ['benchmark_family', 'language', 'usage', 'voice'];

  var OPTION_SOURCES = global.WAMA_OPTION_SOURCES || {
    voices: '/common/api/voices/',
    catalog: '/model-manager/api/models/options/',
    avatar_gallery: '/avatarizer/api/avatar-gallery/',
    // Les classes qu'on peut demander à un détecteur (2026-12-03, `classes2blur` de l'anonymizer).
    detection_classes: '/anonymizer/api/class-choices/',
    // Les styles d'une consigne (2026-12-25) : ceux de WAMA et ceux du compte.
    styles: '/common/api/styles/',
  };
  var _optionSourceCache = {};

  // Querystring déclarée au schéma : `options_query: {task: 'text-to-speech'}`.
  // ⚠ Ce qui a le droit d'y figurer borne le DOMAINE (task / model_type / modality /
  // source) — jamais les entrées fournies ni les capacités requises : celles-là GRISENT
  // côté client (WamaInputMatch/WamaModelCaps) sur la liste complète, elles n'excluent
  // pas côté serveur. Lister n'est pas pouvoir choisir (INPUT_MODEL_MATCHING §2).
  function _optionQuery(p) {
    var q = p.options_query;
    if (!q || typeof q !== 'object') return '';
    var parts = Object.keys(q).sort().filter(function (k) {
      return q[k] !== null && q[k] !== undefined && q[k] !== '';
    }).map(function (k) {
      return encodeURIComponent(k) + '=' + encodeURIComponent(q[k]);
    });
    return parts.length ? ('?' + parts.join('&')) : '';
  }

  // Valeur d'un champ VOISIN dans le même conteneur, quel que soit son rendu : `name` (modale),
  // `data-param` (volet), radios (la cochée), case à cocher. Sert `options_mode` ci-dessous.
  function _siblingValue(root, name) {
    var els = (root || document).querySelectorAll('[name="' + name + '"], [data-param="' + name + '"]');
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      if (el.type === 'radio') { if (el.checked) return el.value; continue; }
      return el.type === 'checkbox' ? (el.checked ? 'true' : 'false') : el.value;
    }
    return '';
  }

  // ── LES LISTES D'UN VOLET SONT-ELLES LÀ ? (2026-12-26) ─────────────────────────────────────────
  // Une valeur posée sur un menu dont la liste n'est pas arrivée ne prend pas : une card ouverte dès
  // l'arrivée sur la page de son app (depuis le journal, le calendrier) montrait « auto » au lieu de son
  // modèle, et le premier réglage touché l'aurait enregistré. Le pendant de `WamaQueue.afterWhole` : `gesture` est rejoué quand
  // les listes de `root` sont là ; faux quand elles y sont déjà — l'appelant continue, sans détour.
  const _filling = new Set();        // champs dont la liste est demandée
  const _afterFill = [];             // gestes en attente : {root, gesture}
  function _isFilling(root) {
    return Array.from(_filling).some(function (el) { return el.isConnected && root.contains(el); });
  }
  function _filled(el) {
    _filling.delete(el);
    _afterFill.splice(0).forEach(function (w) {
      if (_isFilling(w.root)) _afterFill.push(w); else setTimeout(w.gesture, 0);
    });
  }
  function afterOptions(root, gesture) {
    if (!_isFilling(root)) return false;
    _afterFill.push({ root: root, gesture: gesture });
    return true;
  }
  //: Une liste sans réponse ne retient pas les réglages pour toujours : passé ce délai, elle a échoué.
  const LISTS_MS = 30000;
  function _askOptions(url) {
    var limit = global.AbortSignal && global.AbortSignal.timeout ? global.AbortSignal.timeout(LISTS_MS) : undefined;
    return fetch(url, { credentials: 'same-origin', signal: limit }).then(function (r) {
      if (r.ok === false) throw new Error('HTTP ' + r.status);
      return r.json();
    });
  }
  // UN MENU SANS SA LISTE GARDE LA VALEUR ENREGISTRÉE (2026-12-27, Fabien : « corriger les limites qui
  // restent »). Il retombait sur sa première option — « auto » au lieu du modèle de la card —, et le premier
  // réglage touché l'enregistrait avec les autres. La valeur demandée y tient donc par une option à elle,
  // montrée et renvoyée telle quelle, jusqu'à ce que la liste arrive.
  const HELD_OPTION = 'data-held-value';
  const _missing = new WeakSet();    // selects dont la liste a échoué
  function _awaitsList(sel) { return _filling.has(sel) || _missing.has(sel); }
  function _isHeld(o) { return !!(o.hasAttribute && o.hasAttribute(HELD_OPTION)); }
  function _holdOption(sel, text) {
    const held = Array.prototype.find.call(sel.options, _isHeld);
    if (Array.prototype.some.call(sel.options, function (o) { return o !== held && o.value === text; })) {
      if (held) held.remove();
      return;
    }
    if (!(sel.appendChild && typeof document.createElement === 'function')) return;
    if (held) held.remove();                         // neuve à chaque fois : d'autres briques marquent les options
    const opt = document.createElement('option');
    opt.value = text;
    opt.setAttribute(HELD_OPTION, '');
    opt.textContent = _missing.has(sel) ? (text ? text + ' — ' : '') + 'liste non chargée' : 'Chargement…';
    sel.appendChild(opt);
  }
  /** À appeler AVANT de poser `text` sur un menu : sans effet quand sa liste est là. */
  function holdValue(sel, text) {
    if (sel && sel.options && _awaitsList(sel)) _holdOption(sel, String(text));
  }
  /** Un menu sans sa liste dont on ne connaît pas la valeur ne dit rien : il ne se poste pas. */
  function unstated(el) {
    return !!(el && el.options) && _awaitsList(el) && el.value === '' &&
      !Array.prototype.some.call(el.options, function (o) { return o.value === '' && !_isHeld(o); });
  }
  function _listFailed(sel) {
    _missing.add(sel);
    sel._wpModeTold = false;
    const held = Array.prototype.find.call(sel.options || [], _isHeld), shown = sel.value;
    if (!held) return;
    _holdOption(sel, held.value);                    // son libellé dit l'échec, plus l'attente
    sel.value = shown;
  }
  /** Dit une fois par page. */
  let _saidMissing = false;
  function _optionsMissing(url, e) {
    console.warn('[WamaParams] choix illisibles (' + url + ') : ' + e.message);
    if (_saidMissing || !(global.WamaApp && WamaApp.toast)) return;
    _saidMissing = true;
    WamaApp.toast('Une liste de choix n\'est pas arrivée : ce réglage garde sa valeur enregistrée. ' +
      'Rechargez la page pour le changer.', 'warning');
  }

  /** Les options d'une multi-sélection servies par un endpoint (même forme que celles d'un select,
   *  même cache) : la liste se remplit, la valeur du champ reste celle du moment. Une source muette
   *  laisse ce qui est choisi affiché, et le dit. */
  function _fillMultiselect(hidden, url) {
    var box = hidden && document.querySelector('[data-multiselect-for="' + hidden.id + '"]');
    if (!box || box._wpOptionsBound) return;
    box._wpOptionsBound = true;
    var use = function (d) {
      var list = box.querySelector('.wama-multi-list');
      if (!list) return;
      var groups = _choiceGroups({ options_source: 'fetched' },
                                 { resolver: function () { return (d || {}).groups || []; } });
      list.innerHTML = _pickListHtml(hidden.id, groups, _listValue(hidden.value));
      _filterPickList(box);
      _paintPicked(box);
      box.dispatchEvent(new CustomEvent('wama:options-filled', { bubbles: true }));
    };
    if (_optionSourceCache[url]) { use(_optionSourceCache[url]); return; }
    _filling.add(box);
    _askOptions(url)
      .then(function (d) { _optionSourceCache[url] = d || {}; use(d); })
      .catch(function (e) { _optionsMissing(url, e); })
      .then(function () { _filled(box); });
  }

  // `only` (optionnel) : prédicat de filtrage — permet à un appelant EXTERNE (volet via
  // WamaInspector.initFromSchema) de ne lier que certaines sources. Ce qu'il sert : ne pas
  // lier DEUX FOIS un champ que l'app a déjà rendu elle-même (le champ de voix du volet
  // synthesizer, généré et donc lié par son propre `render` — une seconde liaison
  // refetcherait et reconstruirait le select par-dessus).
  // ⚠ Jusqu'au 2026-09-23 cette ligne justifiait le filtre autrement : « les voix du volet
  // restent rendues SERVEUR, les remplacer casserait le clonage ». C'était la phrase du
  // schéma synthesizer, recopiée — elle est fausse depuis que ce volet génère son champ.
  let _regulated = null;                      // la card dont la ⚙ se construit
  function _bindOptionSources(container, schema, ctx, only, values) {
    (schema || []).forEach(function (p) {
      if (only && !only(p)) return;
      if (!typeSupports(p.type, 'optionSources') || !p.options_source) return;
      if (p.contexts && p.contexts.indexOf(ctx) === -1) return;
      var url = OPTION_SOURCES[p.options_source];
      if (!url) return;   // pas d'endpoint connu → l'app gère via optionsResolver (rendu synchrone)
      // La querystring fait partie de l'URL — donc aussi de la CLÉ DE CACHE : deux domaines
      // distincts sur la même page (ex. un select TTS et un select ASR) ne doivent pas se
      // servir mutuellement leur liste.
      url += _optionQuery(p);
      // Une multi-SÉLECTION n'est pas un <select> : ses options deviennent des cases (2026-12-03).
      if (p.type === 'multiselect') {
        _fillMultiselect(document.getElementById(perCtx(p.dom_id, ctx) || ('wp-' + ctx + '-' + p.name)), url);
        return;
      }
      // `options_auto` (schéma, route F4b) : « auto » en 1ʳᵉ option + PRÉVISION du modèle
      // retenu. Hors de `options_query` À DESSEIN : c'est un drapeau d'UI, pas une borne de
      // domaine — les consommateurs serveur du domaine (chips de card…) ne doivent pas le voir.
      // `options_auto: "group"` (2026-10-01) : un « auto:<tâche> » par groupe de tâche.
      // `options_auto: "silent"` (2026-10-03) : « auto » SANS prévision — le tirage dépend des
      // entrées de chaque élément, la prévision ne pourrait pas dire vrai (avatarizer).
      if (p.options_auto) url += (url.indexOf('?') >= 0 ? '&' : '?') + 'auto=' +
        (p.options_auto === 'group' ? 'group' : (p.options_auto === 'silent' ? 'silent' : '1'));
      // `options_cloud` (2026-09-16) : même nature que `options_auto` — un drapeau d'UI, pas une
      // borne de domaine. Le serveur ajoute alors les modèles DISTANTS que les clés de CET
      // utilisateur ouvrent, selon son niveau cloud. Une TÂCHE (2026-12-05) : ceux qu'un backend du
      // contrat de cette tâche exécute (le second lecteur du Reader, lancé en OCR).
      if (p.options_cloud) url += (url.indexOf('?') >= 0 ? '&' : '?') + 'cloud=' +
        (p.options_cloud === true ? '1' : encodeURIComponent(p.options_cloud));
      // `options_resolution` (2026-10-01) : les affinages du TIRAGE « auto » déclarés au schéma
      // (priorité, entrées fournies) — le lancement les lit au même schéma ; sans eux la
      // PRÉVISION annonçait un autre modèle que celui que le lancement retient.
      if (p.options_auto && p.options_resolution) {
        Object.keys(p.options_resolution).sort().forEach(function (k) {
          // des CHAMPS, dont la valeur est lue plus bas (`needsQuery`)
          if (k === 'needs' || FIELD_REFINEMENTS.indexOf(k) !== -1) return;
          var v = p.options_resolution[k];
          if (v && v.length) url += (url.indexOf('?') >= 0 ? '&' : '?') +
            encodeURIComponent(k) + '=' + encodeURIComponent([].concat(v).join(','));
        });
      }
      // `options_abilities` (2026-09-17) : le libellé porte les capacités déclarées du modèle.
      if (p.options_abilities) url += (url.indexOf('?') >= 0 ? '&' : '?') + 'abilities=1';
      // `options_group` (2026-09-27) : drapeau d'UI lui aussi — les options arrivent groupées.
      if (p.options_group) url += (url.indexOf('?') >= 0 ? '&' : '?') + 'group=' + encodeURIComponent(p.options_group);
      // Curseur d'INTENTION du même contexte : la prévision arbitre comme le tirage
      // arbitrera. L'intention entre dans l'URL — donc dans la clé de cache — et son
      // changement RAFRAÎCHIT la prévision (sans re-remplir le select : seule la note bouge).
      var intentEl = null;
      if (p.options_auto) {
        var pi = (schema || []).filter(function (x) { return x.type === 'intent'; })[0];
        if (pi && (!pi.contexts || pi.contexts.indexOf(ctx) !== -1)) {
          intentEl = document.getElementById(perCtx(pi.dom_id, ctx) || ('wp-' + ctx + '-' + pi.name));
        }
      }
      var baseUrl = url;   // figé AVANT l'ajout d'intention (la fermeture ci-dessous en dépend)
      // `options_mode` (2026-09-27) : la liste est BORNÉE PAR LE MODE de l'élément — la valeur du
      // champ déclaré (`app_modes.mode_param`), lue dans le MÊME conteneur, part avec la requête ;
      // le serveur en dérive ce que le mode impose au modèle. Sa valeur entre dans l'URL, donc
      // dans la clé de cache : deux modes ne se servent jamais la liste l'un de l'autre.
      var om = p.options_mode;
      var root = container || document;
      var modeQuery = function () {
        if (!om || !om.field) return '';
        var v = _siblingValue(root, om.field);
        return v ? ((baseUrl.indexOf('?') >= 0 ? '&' : '?') + 'app=' + encodeURIComponent(om.app) +
                    '&domain=' + encodeURIComponent(om.domain) + '&mode=' + encodeURIComponent(v)) : '';
      };
      // `options_resolution.needs` (2026-10-14) : le BESOIN de l'élément, {capacité: champ}. La
      // valeur du champ (enhancer : le facteur ×2/×4) part avec la requête — le lancement lit le
      // même champ sur l'élément ; sans elle la prévision se taisait (liste multi-tâches) et en
      // liste simple aurait annoncé un ×2 pour un élément ×4. Elle entre dans l'URL, donc dans la
      // clé de cache, et son changement rafraîchit la prévision comme celui de l'intention.
      var needEls = [];
      if (p.options_auto && p.options_resolution && p.options_resolution.needs) {
        Object.keys(p.options_resolution.needs).sort().forEach(function (cap) {
          var field = p.options_resolution.needs[cap];
          var pf = (schema || []).filter(function (x) { return x.name === field; })[0];
          needEls.push({ cap: cap, field: field,
                         el: pf ? document.getElementById(perCtx(pf.dom_id, ctx) || ('wp-' + ctx + '-' + field)) : null });
        });
      }
      // `options_resolution.voice` (2026-10-28) : le champ de VOIX — la voix choisie borne le tirage
      // aux modèles qui la disent ; sa valeur part avec la requête, comme un besoin.
      // `options_resolution.benchmark_family` (2026-12-06) : le même geste pour le TYPE de ce
      // qu'on traite (le mode de lecture du Reader) — le tirage classe sur la mesure de ce type.
      var fieldRefs = [];
      if (p.options_auto && p.options_resolution) {
        FIELD_REFINEMENTS.forEach(function (key) {
          var field = p.options_resolution[key];
          if (!field) return;
          var pf = (schema || []).filter(function (x) { return x.name === field; })[0];
          var el = pf ? document.getElementById(perCtx(pf.dom_id, ctx) || ('wp-' + ctx + '-' + field)) : null;
          fieldRefs.push({ key: key, field: field, el: el });
          needEls.push({ el: el });   // son changement rafraîchit la prévision (plus bas)
        });
      }
      var needsQuery = function () {
        var pairs = needEls.filter(function (n) { return n.cap; }).map(function (n) {
          var v = n.el ? n.el.value : _siblingValue(root, n.field);
          return v ? n.cap + ':' + v : '';
        }).filter(Boolean);
        var q = pairs.length ? 'needs=' + encodeURIComponent(pairs.join(',')) : '';
        fieldRefs.forEach(function (f) {
          var v = f.el ? f.el.value : _siblingValue(root, f.field);
          if (v) q += (q ? '&' : '') + f.key + '=' + encodeURIComponent(v);
        });
        return q;
      };
      // L'élément réglé est-il PROTÉGÉ (`wama-protection.js`) ? Son niveau part avec la requête d'un select qui
      // propose des distants : le serveur grise ceux qu'il ferme, et prévoit sous la même borne.
      var regulated = _regulated;
      var protectionQuery = function () {
        var level = p.options_cloud && global.WamaProtection && WamaProtection.levelOf(regulated);
        return level ? 'protection=' + level : '';
      };
      var urlWithIntent = function () {
        var u = baseUrl + modeQuery();
        var held = protectionQuery();
        if (held) u += (u.indexOf('?') >= 0 ? '&' : '?') + held;
        var nq = needsQuery();
        if (nq) u += (u.indexOf('?') >= 0 ? '&' : '?') + nq;
        return u + (intentEl && intentEl.value
          ? (u.indexOf('?') >= 0 ? '&' : '?') + 'quality_intent=' + encodeURIComponent(intentEl.value) : '');
      };
      url = urlWithIntent();
      var sid = perCtx(p.dom_id, ctx) || ('wp-' + ctx + '-' + p.name);
      var sel = document.getElementById(sid);
      if (!sel) return;
      // UNE liaison par select (2026-10-11). Un champ de volet GÉNÉRÉ est lié par son `render`,
      // puis l'inspecteur (`initFromSchema`) relie les selects `catalog` du volet — pensé pour les
      // volets rendus serveur. La seconde liaison relançait la requête : sa réponse, seule
      // retenue (`_wpOptionsSeq`), remplissait SANS la valeur demandée au rendu (`wanted`) — le
      // select retombait sur « auto ». Un `render` crée des éléments neufs : rien n'est sauté
      // à tort.
      if (sel._wpOptionsBound) return;
      sel._wpOptionsBound = true;
      // `options_install_first` (2026-12-26) : aucune TÂCHE n'installera ce modèle plus tard — la
      // question d'un modèle absent (`wama-model-install.js`) ne propose pas de le garder.
      if (p.options_install_first) sel.setAttribute('data-install-first', '1');
      // Une valeur posée après le remplissage (un geste, l'inspecteur qui pose celle d'une card et
      // émet `change`) : la phrase se re-juge. Les lecteurs du modèle n'en dépendent pas
      // (`heldMeans` calcule sur la valeur du moment), seul l'affichage suit ici.
      if (!sel._wpSoleJudgeBound) {
        sel._wpSoleJudgeBound = true;
        sel.addEventListener('change', function () { _judgeSole(sel); });
      }
      // The value ASKED FOR at render (2026-09-24). When the options arrive asynchronously, the
      // asked value is usually not an option yet at render time: the select falls back to its
      // first option, and restoring only the CURRENT value (below) then lost the stored one.
      // Measured on the avatarizer's generated item modal: stored 'synthesizer:coqui-xtts',
      // shown 'auto' — saving would have overwritten the chosen engine, silently. The static
      // modals it replaced never showed it: they were filled at page load, valued at open.
      // Applied on the FIRST fill only; afterwards the user's own choice prevails — and so does what was set
      // while the list was on its way (2026-12-27): the menu holds the asked value itself (`_holdOption`).
      // Une LISTE (un choix à plusieurs valeurs, `Param.several`) se demande par son JSON, la forme
      // que le select la tient (`_ensureSeveralOption`) — `String(liste)` en faisait « a,b », et
      // `["auto"]` devenait « auto » : la ⚙ d'une card qui en portait une la perdait à l'enregistrement
      // (mesuré à la lecture, 2026-12-23).
      var wanted = (values && p.name in values && values[p.name] !== null
                    && values[p.name] !== undefined && values[p.name] !== '')
        ? String(fieldText(values[p.name])) : null;
      var fill = function (d) {
        var cur = sel.value;
        // Vidé pendant l'attente (« Par défaut », une card sans valeur) : la valeur du rendu n'est plus demandée.
        var emptied = Array.prototype.some.call(sel.options, function (o) { return _isHeld(o) && o.value === ''; });
        // Même rendu d'option que le chemin synchrone (`optionHtml`/`groupHtml`, ci-dessus).
        sel.innerHTML = (d.groups || []).map(function (g) {
          var opts = (g.options || []).map(function (o) { return optionHtml(o, g.attributes); }).join('');
          return g.group ? groupHtml(g, opts) : opts;
        }).join('');
        if (cur || emptied) wanted = null;       // tenue par le menu, ou choisie depuis
        if (_isSeveral(sel)) _ensureSeveralOption(sel, severalText(wanted !== null ? wanted : cur));
        if (wanted !== null && Array.prototype.some.call(sel.options, function (o) { return o.value === wanted; })) {
          sel.value = wanted;
        } else if (cur) {
          sel.value = cur;
        }
        // Valeur disparue de la nouvelle liste (un modèle d'un autre mode) : la PREMIÈRE option,
        // jamais un select sans sélection — sa lecture rendrait '' (mesuré au smoke du 27/09).
        if (sel.selectedIndex < 0 && sel.options.length) sel.selectedIndex = 0;
        wanted = null;
        // Un mode choisi par l'utilisateur a retiré son modèle : ce que le menu montre à la place
        // s'enregistre, comme le mode — sur la card où il l'a choisi (`WamaInspector`, `saveLaid`).
        // Ni un modèle TENU : les filles d'un lot n'ont pas le même, et la note le dit inchangé.
        const told = sel._wpModeTold && cur && sel.value !== cur && !(sel.dataset && sel.dataset.unset);
        sel._wpModeTold = false;
        // Un seul moyen pour ce compte (`sole`, tranché par le serveur) : la phrase au lieu du menu —
        // posée AVANT la prévision, qui se tait sous elle. Gardée sur le select : toute valeur
        // posée ensuite est re-jugée (`_judgeSole`).
        sel._wpSole = d.sole || null;
        _judgeSole(sel);
        _bindAutoPreview(sel, d.auto_preview);
        // « Options prêtes » (2026-09-22) : les options de CE select viennent d'être REMPLACÉES.
        // Le `change` ci-dessous ne suffisait pas : les filtres de WamaModelCaps ne se rejouent
        // que sur un changement du select de MODÈLE — une recharge des VOIX qui arrivait après
        // eux effaçait en silence les voix masquées et les ⚠ de langue qu'ils avaient posés.
        // Ceux qui tiennent un état sur ces options (filtres, miroirs d'app) écoutent CE signal.
        sel.dispatchEvent(new CustomEvent('wama:options-filled', { bubbles: true }));
        if (told) tellChoice(sel);
        else sel.dispatchEvent(new Event('change', { bubbles: true }));   // re-déclenche WamaInputMatch/conditionnel
      };
      // Changement d'intention ou d'un BESOIN → seule la PRÉVISION se rafraîchit (les options du
      // domaine n'en dépendent pas — re-remplir le select perdrait la sélection).
      var refreshPreview = function () {
        var u = urlWithIntent();
        // La prévision décide aussi si « auto » mène au moyen unique (`held`) : la même réponse
        // re-juge la phrase ; un marqueur qui change le dit aux lecteurs du modèle (`change`).
        var use = function (d) {
          d = d || {};
          var moved = false;
          if (sel._wpSole !== undefined) { sel._wpSole = d.sole || null; moved = _judgeSole(sel); }
          _bindAutoPreview(sel, d.auto_preview);
          if (moved) sel.dispatchEvent(new Event('change', { bubbles: true }));
        };
        if (_optionSourceCache[u]) { use(_optionSourceCache[u]); return; }
        fetch(u, { credentials: 'same-origin' })
          .then(function (r) { return r.json(); })
          .then(function (d) { _optionSourceCache[u] = d || {}; use(_optionSourceCache[u]); })
          .catch(function () {});
      };
      if (intentEl && !intentEl._wpIntentPreviewBound) {
        intentEl._wpIntentPreviewBound = true;
        intentEl.addEventListener('change', refreshPreview);
      }
      needEls.forEach(function (n) {
        if (n.el && !n.el._wpNeedPreviewBound) {
          n.el._wpNeedPreviewBound = true;
          n.el.addEventListener('change', refreshPreview);
        }
      });
      // La DERNIÈRE demande seule remplit le select : la première part avant que le mode ne
      // soit connu, et sa réponse peut arriver APRÈS celle du mode — elle remettait alors la
      // liste non bornée (mesuré au smoke du 2026-09-27 : SAM3 proposé en mode « Classes »).
      var load = function (u) {
        var seq = sel._wpOptionsSeq = (sel._wpOptionsSeq || 0) + 1;
        _missing.delete(sel);
        if (_optionSourceCache[u]) { fill(_optionSourceCache[u]); _filled(sel); return; }
        _filling.add(sel);
        _askOptions(u)
          .then(function (d) {
            _optionSourceCache[u] = d || {};
            if (sel._wpOptionsSeq === seq) fill(_optionSourceCache[u]);
          })
          .catch(function (e) { if (sel._wpOptionsSeq === seq) { _listFailed(sel); _optionsMissing(u, e); } })
          .then(function () { if (sel._wpOptionsSeq === seq) _filled(sel); });
      };
      // Changement de MODE → la LISTE change (contrairement à l'intention) : on re-remplit. La
      // sélection est gardée si le modèle existe dans le nouveau mode, sinon le select revient
      // à sa première option (« auto » quand le schéma la sert).
      if (om && om.field && !sel._wpModeBound) {
        sel._wpModeBound = true;
        var isMode = function (tg) {
          return !!(tg && tg.matches && tg.matches('[name="' + om.field + '"], [data-param="' + om.field + '"]'));
        };
        // Le mode vient-il d'un GESTE ? (`WamaModes` pose sa valeur par code, puis le dit.)
        var tellMode = function () { if (_filling.has(sel)) sel._wpModeTold = true; };
        root.addEventListener('change', function (e) {
          if (!isMode(e.target)) return;
          sel._wpModeTold = false;
          load(urlWithIntent());
          if (isGesture(e)) tellMode();
        });
        root.addEventListener('wama:user-edit', function (e) { if (isMode(e.target)) tellMode(); });
      }
      // Le VOLET règle la card choisie : une card protégée après une qui ne l'est pas (ou l'inverse) redemande
      // la liste. La protection changée pendant qu'on regarde, de même.
      if (p.options_cloud && ctx === 'panel') {
        var laid = protectionQuery();
        var follow = function () { if (protectionQuery() !== laid) { laid = protectionQuery(); load(urlWithIntent()); } };
        document.addEventListener('wama:card-activate', function (e) { regulated = e.target; follow(); });
        document.addEventListener('wama:protection-read', follow);
      }
      // Un modèle vient d'être INSTALLÉ (`wama-model-install.js`) : la liste se redemande, sa
      // sélection gardée — sans quoi elle le dirait encore « à télécharger ».
      if (p.options_source === 'catalog') {
        document.addEventListener('wama:model-installed', function onInstalled() {
          if (!sel.isConnected) { document.removeEventListener('wama:model-installed', onInstalled); return; }
          Object.keys(_optionSourceCache).forEach(function (u) {
            if (u.indexOf(OPTION_SOURCES.catalog) === 0) delete _optionSourceCache[u];
          });
          load(urlWithIntent());
        });
      }
      if (wanted !== null) {
        wanted = choiceText(sel, wanted);        // une liste par SON option : la ⚙ l'écrit avec d'autres espaces
        _holdOption(sel, wanted);
        sel.value = wanted;
      }
      load(url);
    });
  }

  // ── Prévision du choix « auto » (route F4b, décision Fabien 2026-09-01) ─────────────────
  // Sous le select, quand la valeur est « auto » : le modèle qui SERAIT retenu maintenant.
  // La prévision vient de l'endpoint (même chemin que le tirage réel — VRAM libre, résidence) ;
  // c'est une photo au rendu, le lancement réévalue — et le dit dans la console de l'item.
  // Une prévision de l'ÉLÉMENT (`showItemAutoPreview`, 2026-12-06) prime sur celle du domaine,
  // qu'il se taise ou non : l'endpoint se tait là où le tirage dépend de ce que porte chaque élément
  // (`forecast_is_silent`), et sa réponse, qui arrive après le rendu, ne doit pas effacer ce que
  // l'app sait de l'élément. Seule l'app la retire (`null`), au geste qui la rend fausse.
  function _hasAutoPreview(preview) {
    return !!(preview && (preview.name || (preview.parts && preview.parts.length)));
  }

  function _bindAutoPreview(sel, preview) {
    var note = sel.parentNode ? sel.parentNode.querySelector('.wp-auto-preview') : null;
    if (_hasAutoPreview(sel._wpItemPreview)) preview = sel._wpItemPreview;
    if (!_hasAutoPreview(preview)) { if (note) note.hidden = true; return; }
    if (!note) {
      note = document.createElement('div');
      note.className = 'wp-auto-preview form-text text-muted small';
      sel.insertAdjacentElement('afterend', note);
    }
    note.textContent = _autoPreviewText(preview);
    // Sous la phrase d'un seul moyen (`_showSoleMeans`), la prévision ne dirait que la même chose.
    var refresh = function () { note.hidden = (sel.value !== 'auto') || _isSole(sel); };
    if (!sel._wpAutoPreviewBound) {
      sel._wpAutoPreviewBound = true;
      sel.addEventListener('change', refresh);
    }
    refresh();
  }

  // La prévision d'un ÉLÉMENT, calculée par l'app (l'anonymizer en mode Classes : qui cherchera
  // chaque objet, `tasks.classes_forecast`) et rendue ICI, comme celle du domaine. `null` la
  // retire — un geste qui change ce dont elle dépend : elle dit vrai ou se tait.
  function showItemAutoPreview(sel, preview) {
    if (!sel) return;
    sel._wpItemPreview = _hasAutoPreview(preview) ? preview : null;
    _bindAutoPreview(sel, sel._wpItemPreview);
  }

  // Texte de la prévision. La PROVENANCE y figure (2026-10-13, Fabien : « Prévu : qwen-3.8-27b »
  // ne disait pas que c'était ILaaS) — la phrase des intitulés de groupe du menu, calculée par le
  // serveur (`AIModel.origin_label`) : « WAMA local · Ollama », « Cloud souverain · ILaaS (ESR) ·
  // gratuit (quota) ». Un modèle distant n'a pas de VRAM locale : rien ne s'affiche à sa place.
  // La PRÉCISION des poids suit le nom (2026-10-29, Fabien) : une version quantisée hérite la note
  // de son modèle d'origine — « Q6_K » dit ce que cette note ne dit pas.
  // SUR QUOI le choix repose, et les modèles SANS note que le tirage n'a pas pu départager
  // (2026-11-12, Q10 — `WAMA_QUALITE §0`) : phrases du serveur (`auto_model.predict_model_choice`,
  // `model_selector.STAGE_LABELS`), vides quand il n'y a rien à dire — la phrase reste alors
  // celle d'avant. Trois noms au plus, le reste compté. Et les modèles de MÊME QUALITÉ mesurée,
  // plus coûteux, écartés pour celui-ci (2026-12-01, `model_selector._without_costlier_twins`).
  function _names(list) {
    return list.slice(0, 3).join(', ') + (list.length > 3 ? ' (+' + (list.length - 3) + ')' : '');
  }

  function _autoPreviewText(preview) {
    // Plusieurs modèles, chacun pour une part de l'élément (`parts` : `[{concept, by}]`, la forme de
    // `description_plan`) : « Visage → A · Plaque → aucun modèle installé ».
    if (preview.parts && preview.parts.length) {
      return 'Prévu : ' + preview.parts.map(function (part) {
        return part.concept + ' → ' + ((part.by || []).length ? part.by.join(', ')
                                                                : 'aucun modèle installé');
      }).join(' · ') + ' — réévalué au lancement';
    }
    var quant = preview.quantization ? ' · ' + preview.quantization : '';
    var vram = preview.vram_gb ? ' (' + preview.vram_gb + ' Go)' : '';
    var origin = preview.origin ? ' · ' + preview.origin : '';
    var basis = preview.basis ? ' — selon : ' + preview.basis : '';
    var unranked = preview.unranked || [];
    var others = unranked.length ? ' ; sans note, non comparés : ' + _names(unranked) : '';
    var twins = preview.same_quality || [];
    var aside = twins.length ? ' ; même qualité, plus coûteux : ' + _names(twins) : '';
    // Sous le seuil de qualité (2026-12-07, `model_selector._below_quality_floor`) : plus rapides,
    // mais nettement moins bons — dits, sinon on cherche pourquoi le plus rapide n'est pas pris.
    var floor = preview.below_floor || [];
    var below = floor.length ? ' ; trop peu fiables, écartés malgré leur vitesse : ' + _names(floor) : '';
    // Lot NON CHRONOMÉTRÉ (2026-12-19, `WAMA_QUALITE §10.13` M4) : le curseur a lu le coût à la
    // VRAM, faute de vitesse apprise pour ces modèles — dit, sinon « rapide » semble arbitraire.
    var slow = preview.unclocked || [];
    var clock = slow.length ? ' ; coût lu à la mémoire, sans vitesse apprise : ' + _names(slow) : '';
    return 'Prévu : ' + preview.name + quant + vram + origin + basis + aside + below + others
      + clock + ' — réévalué au lancement';
  }

  // ── Sources d'options adossées à une DONNÉE DE PAGE (résolution SYNCHRONE) ──────────────
  //
  // Deuxième famille de sources, à côté des endpoints ci-dessus. `options_source` déclare une
  // CLÉ ; les clés de `OPTION_SOURCES` se résolvent par un GET, celles-ci par une donnée déjà
  // posée sur la page. Sans ce registre, une clé de la seconde famille n'était résoluble que
  // par un resolver écrit à la main dans l'app — donc introuvable pour un GÉNÉRATEUR, qui
  // rendait un select vide ou un avertissement (« options « formats » non déclarées », relevé
  // sur la jumelle converter_01 le 2026-08-29 : plus aucun format de sortie proposé, donc rien
  // de lançable).
  //
  // ⚠ J'ai d'abord écrit que c'était un TROU DU FORMALISME — « rien, ni dans Param ni au
  // manifeste, ne dit d'où viennent ces options ». C'était faux pour `formats`, et faux de la
  // même façon que deux autres fois cette semaine : j'ai annoncé un trou avant d'avoir cherché
  // la déclaration. `CONVERTER_OUTPUT_FORMATS` est exposé à TOUTES les pages depuis
  // `accounts/context_processors.py` (processeur global) — la donnée était là, sur chaque
  // rendu, depuis longtemps. *Un trou constaté sans avoir cherché l'accesseur est une
  // hypothèse déguisée en mesure.*
  //
  // Une source de cette famille se DÉCLARE ici (registre commun), jamais dans une app :
  // `values` = valeurs courantes du formulaire, car une source peut en dépendre (les formats de
  // sortie dépendent de la nature du média de l'élément).
  var PAGE_OPTION_SOURCES = {
    // `formats` : formats de sortie du converter par type de média — la table de conversion de
    // la plateforme (`CONVERTER_OUTPUT_FORMATS`), pas une donnée d'app. Même rendu que le
    // resolver historique du converter (`converter.js`) : l'option vide puis « .PNG ».
    // La PREMIÈRE option (2026-10-18) : « Automatique (selon l'entrée) » — le format de la nature,
    // résolu par le serveur (`format_router.output_format_for`) au dépôt, sur un nœud du Studio,
    // à l'« Envoyer vers » ; dans une modale de LOT elle reste « — inchangé — » (vide = ne pas
    // toucher, la règle de `read_settings_payload`).
    formats: function (values, p, ctx) {
      var table = global.WAMA_OUTPUT_FORMATS || {};
      var mt = (values || {}).media_type;
      // Une nature encore inconnue parmi plusieurs (liste, nœud du Studio) : leurs formats réunis.
      var natures = Array.isArray(mt) ? mt : null;
      var liste = natures ? [] : (table[mt] || []);
      if (natures) {
        natures.forEach(function (k) {
          (table[k] || []).forEach(function (f) { if (liste.indexOf(f) === -1) liste.push(f); });
        });
      } else if (!mt) {
        // Sans media_type connu (hôte du volet rendu au CHARGEMENT, avant toute sélection) :
        // UNION des familles — même choix que le panel historique du converter (le media_type
        // varie par card inspectée, le select doit pouvoir AFFICHER la valeur de chacune ;
        // le show_if par media_type fait le tri). Une liste vide ici laissait le select du
        // volet sans aucun format, donc l'apply de la sélection sans option à montrer.
        var seen = {};
        liste = [];
        Object.keys(table).forEach(function (k) {
          (table[k] || []).forEach(function (f) {
            if (!seen[f]) { seen[f] = 1; liste.push(f); }
          });
        });
      }
      // « Automatique » a sa VRAIE valeur, `auto` (2026-11-25, décision de Fabien : un choix n'est
      // jamais vide) ; au LOT, le vide reste « — inchangé — » : rien n'est choisi, rien ne change.
      var first = ctx === 'batch' ? { value: '', label: '— inchangé —' }
                                  : { value: 'auto', label: 'Automatique (selon l’entrée)' };
      return [first].concat(liste.map(function (f) {
        return { value: f, label: '.' + String(f).toUpperCase() };
      }));
    },
  };

  // (param, valeurs, contexte) -> options plates, ou null si la clé n'appartient pas à cette
  // famille. Renvoyer null (et non []) est ce qui laisse l'appelant distinguer « pas ma famille »
  // de « ma famille, mais rien à proposer » — la distinction que le select vide effaçait.
  // `ctx` (2026-10-18) : la surface du rendu — la même valeur ne veut pas dire la même chose
  // partout (une modale de LOT lit « vide » comme « ne pas toucher »).
  function resolvePageOptions(p, values, ctx) {
    if (!p || !p.options_source) return null;
    var reg = global.WAMA_PAGE_OPTION_SOURCES || PAGE_OPTION_SOURCES;
    var f = reg[p.options_source];
    return f ? f(values || {}, p, ctx) : null;
  }

  // ── Réglages BORNÉS PAR LA CAPACITÉ DU MODÈLE choisi (`cap_from`, 2026-09-23) ─────────────
  // Demande de Fabien : « les paramètres modale/inspecteur tirent leurs infos des capacités des
  // modèles dans le registre ». Un param déclare `cap_from: {field, capability, extension?,
  // mode?, unit?, label?}` ; les capacités viennent du CATALOGUE (api/models/db/, champ
  // `capabilities`) — la même source que la tâche serveur lit, jamais une liste recopiée ici.
  //   • range (défaut) : zone NATIVE (bleue) jusqu'à la capacité. Au-delà : zone EXTRAPOLÉE
  //     (rouge) si le modèle déclare `extension`, sinon le curseur est BORNÉ à la capacité.
  //   • mode 'fixed'   : la capacité IMPOSE la valeur (cadence native) → champ verrouillé, dit.
  //   • mode 'note'    : la capacité est seulement RAPPELÉE sous le champ (résolution native).
  //   • mode 'reads'   : le champ est GRISÉ, raison dite, quand le modèle ne le lit pas —
  //     capacité liste (`params`) ou booléenne (`supports_*`) (2026-10-13).
  //   • mode 'voices'  : un select de VOIX (`options_source: 'voices'`) ne garde que celles que
  //     le modèle choisi peut dire — la règle commune `WamaModelCaps.cloneVoiceFilter` (voix
  //     clonées, voix propres d'un moteur), jamais une copie ici (2026-10-28).
  //   • mode 'sizes'   : le CHOIX DE TAILLE d'un couple largeur × hauteur (`pair`), rempli des
  //     tailles que le modèle accepte, lues au serveur (`_bindSizes`, 2026-11-29).
  //   • mode 'recommended' : la valeur que le modèle RECOMMANDE (pas, guidage), celle que VIDE
  //     désigne dans un champ `model_range` — montrée à côté du curseur, rappelée dessous quand
  //     l'utilisateur a réglé la sienne ; rien n'est écrit (2026-12-03).
  // Modèle « auto » ou sans la capacité → champ du schéma, intact (dégradation douce).
  var _capsBySource = {};
  // `query` (2026-09-29) : domaine d'un select peuplé du CATALOGUE (`_optionQuery` du param
  // modèle). Les capacités se lisent alors sur le MÊME lot que les options — sources confondues :
  // un modèle `huggingface:…` proposé à l'imager n'était jamais dans `?source=imager`.
  function _catalogCaps(source, query) {
    var cacheKey = source + '|' + (query || '');
    if (!_capsBySource[cacheKey]) {
      _capsBySource[cacheKey] = fetch('/model-manager/api/models/db/' +
                                      (query || ('?source=' + encodeURIComponent(source))))
        .then(function (r) { return r.json(); })
        .then(function (data) {
          var out = {};
          (data.models || []).forEach(function (m) {
            var key = m.model_key || '';
            // Clé ENTIÈRE et id NU (même règle que WamaModelHelp) : un select du catalogue porte
            // la clé entière, un select d'app en liste propre l'id nu.
            out[key] = m.capabilities || {};
            if (key.indexOf(source + ':') === 0) out[key.slice(source.length + 1)] = out[key];
          });
          return out;
        })
        .catch(function () { return {}; });
    }
    return _capsBySource[cacheKey];
  }

  // Domaine CATALOGUE d'un param de modèle (sa querystring d'options), ou '' s'il n'est pas peuplé
  // du catalogue — l'aide et `cap_from` se lisent alors sur le MÊME lot que ses options.
  function _catalogDomain(p) {
    return (p && p.options_source === 'catalog') ? _optionQuery(p) : '';
  }

  /** Les fiches où lire le modèle choisi : la source que la liaison nomme, sinon le DOMAINE du select de modèle, sinon son
   *  `help_source`. Un select tiré du catalogue porte des clés entières : son domaine suffit, même sur deux sources. Exigée,
   *  `help_source` laissait inactifs tous les réglages d'une app qui tire par TÂCHE (Modeler, 2026-12-30). Rien : null. */
  function _modelCaps(modelP, source) {
    var domain = source ? '' : _catalogDomain(modelP);
    var from = source || (modelP && modelP.help_source) || '';
    return (from || domain) ? _catalogCaps(from, domain) : null;
  }

  // Un nombre lisible : `digits` décimales au plus (une par défaut), virgule décimale.
  function _fmtNum(v, digits) {
    var n = Number(v), k = Math.pow(10, digits == null ? 1 : digits);
    return (Math.round(n * k) / k).toString().replace('.', ',');
  }

  /** Valeur PROPOSÉE d'après une ENTRÉE de la card (`default_from`, 2026-10-04 — la durée du
   *  composer reprend celle de la chanson à reprendre). Le port déclaré est retrouvé par la card
   *  d'entrée elle-même (`WamaInputSlots.filePorts`, la brique de la card) : aucune app ne nomme
   *  son input. Au dépôt OU à la désignation (`designateInto` émet le même `change`), la propriété est
   *  lue puis posée — un nombre arrondi au pas, BORNÉ par le max du moment (celui que `cap_from` a
   *  posé pour le modèle choisi) ; une CASE cochée ou décochée (2026-10-29 : l'OCR d'un PDF sans
   *  texte) — et sa NOTE est dite sous le réglage (pourquoi cette valeur). La durée se lit dans le
   *  navigateur ; toute autre propriété, à la sonde du serveur (`WamaApp.inputProposals`), dont
   *  le vocabulaire est `media_probe.INPUT_PROPERTIES`. Contexte : la surface de CRÉATION
   *  (`panel`, là où vit la card d'entrée) — une modale d'élément existant ne suit pas le fichier
   *  de la prochaine card. Un écouteur par input, qui relit ses cibles au moment du geste. */
  var DEFAULT_FROM_PROPERTIES = {
    duration: function (input) {
      if (!global.WamaApp || !global.WamaApp.mediaDuration) return Promise.resolve(null);
      return global.WamaApp.mediaDuration(input).then(function (v) {
        return Number(v) > 0 ? { value: Number(v), note: "Reprise du fichier d'entrée ("
                                 + global.WamaApp.formatDuration(v) + ').' } : null;
      });
    },
  };

  function _readInputProperty(input, property) {
    var own = DEFAULT_FROM_PROPERTIES[property];
    if (own) return own(input);
    if (!global.WamaApp || !global.WamaApp.inputProposals) return Promise.resolve(null);
    return global.WamaApp.inputProposals(input, [property])
      .then(function (all) { return (all && all[property]) || null; });
  }

  /** Pose une proposition `{value, note}` dans son réglage : une case suit la valeur, un nombre
   *  passe par `_proposedValue` ; la note (vide = retirée) s'écrit sous le réglage. */
  function _applyProposal(target, proposal) {
    if (!target || !proposal) return;
    if (target.type === 'checkbox') {
      target.checked = !!proposal.value;
    } else {
      if (!(Number(proposal.value) > 0)) return;
      target.value = _proposedValue(target, Number(proposal.value));
    }
    _inputNote(target, proposal.note);
    target.dispatchEvent(new Event('input', { bubbles: true }));
    target.dispatchEvent(new Event('change', { bubbles: true }));
  }

  // ── Un réglage qui ne se POSTE PAS (2026-11-03, `MODES_QUEUE_UX §5ter`) ───────────────────────
  // Une valeur affichée n'est pas toujours une décision : là où les filles d'un lot divergent, ou
  // tant qu'un port tient plusieurs fichiers qui proposent chacun la leur, le formulaire montre
  // une valeur que personne n'a choisie. La poster l'écrasait partout : changer la qualité d'un
  // lot remettait la durée du premier morceau sur tous les autres. Le réglage est donc TENU :
  // `read` ne le rend pas, une note le dit ; un GESTE sur sa ligne le rend (`isGesture` — un
  // remplissage n'est pas une décision), et ce geste vaut alors pour tout le lot.
  function _rowFields(el) {
    const row = el.closest && el.closest('[data-param-row]');
    return { row: (row && row.addEventListener) ? row : el,
             fields: (row && row.querySelectorAll) ? row.querySelectorAll('[name],[data-param]') : [el] };
  }

  function holdField(el, reason, note) {
    if (!el || !el.dataset) return;
    const line = _rowFields(el);
    Array.prototype.forEach.call(line.fields, function (f) { f.dataset.unset = reason; });
    if (_isSole(el)) _showSoleMeans(el, null);       // un réglage tenu s'aligne par son menu
    if (line.row.classList) line.row.classList.add('is-unset');
    _inputNote(el, note);
    if (line.row.querySelectorAll) _syncTemperature(line.row);
    if (!line.row._wpHoldBound) {
      line.row._wpHoldBound = true;
      const onGesture = function (e) { if (isGesture(e)) releaseField(el); };
      line.row.addEventListener('input', onGesture);
      line.row.addEventListener('change', onGesture);
    }
  }

  function releaseField(el) {
    if (!el || !el.dataset || !el.dataset.unset) return;
    const line = _rowFields(el);
    Array.prototype.forEach.call(line.fields, function (f) { delete f.dataset.unset; });
    if (line.row.classList) line.row.classList.remove('is-unset');
    _inputNote(el, '');
  }

  /** Rend les réglages tenus de `host` pour cette raison (`reason` absent : tous). */
  function releaseFields(host, reason) {
    if (!host || !host.querySelectorAll) return;
    host.querySelectorAll('[data-unset]').forEach(function (el) {
      if (reason && el.dataset.unset !== reason) return;
      releaseField(el);
      const row = _rowFields(el).row;
      if (row.querySelectorAll) _syncTemperature(row);
    });
  }

  const BATCH_DIVERGENT_NOTE = "Pas de valeur commune aux éléments : inchangé si vous n'y touchez pas.";

  /** Grise dans `host` les réglages qu'AUCUNE fille de `group` ne sert (un lot de vidéos) ; un lot mêlé
   *  les garde — ils agissent sur les filles qui les servent. */
  function greyBatchUnserved(host, group) {
    const common = (group && global.WamaInspector && global.WamaInspector.sharedGearValues)
      ? global.WamaInspector.sharedGearValues(group, ['unserved']) : {};
    setUnserved(host, common.unserved || '');
  }

  /** Tient, parmi `params`, chaque réglage que les filles de `group` ne partagent pas — le geste
   *  commun à la ⚙ d'un lot et au volet qui l'inspecte. `fieldOf(p)` : son champ. Rend ce qu'elles
   *  partagent. Un porteur (`hidden`, la nature du lot) n'est pas un réglage : il part toujours. */
  function holdBatchDivergences(group, params, fieldOf) {
    const settable = (params || []).filter(function (p) { return p && p.name && p.type !== 'hidden'; });
    const shared = (group && global.WamaInspector && WamaInspector.sharedGearValues)
      ? WamaInspector.sharedGearValues(group, settable.map(function (p) { return p.name; })) : {};
    settable.forEach(function (p) {
      // Un vide partagé n'est rien de commun à montrer — sauf là où VIDE est le choix : des cards
      // toutes « du modèle » s'annonçaient « pas de valeur commune » (2026-12-04).
      if (shared[p.name] === '' && !typeSupports(p.type, 'emptyIsChoice')) delete shared[p.name];
      if (p.name in shared) return;
      const el = fieldOf(p);
      // Une liste qu'on COMPLÈTE d'une étiquette : partir de celle d'une autre card (ou du lot ouvert
      // avant) poserait sur toutes ce que personne n'a choisi. Elle part vide, et dit ce qui sera posé.
      if (el && p.type === 'multiselect' && !p.stores_unchecked) {
        el.value = '[]';
        el.dispatchEvent(new Event('change', { bubbles: true }));
      }
      holdField(el, 'batch', BATCH_DIVERGENT_NOTE);
    });
    return shared;
  }

  /** Remplit la modale de ⚙ d'un LOT depuis ses filles : ce qu'elles partagent est affiché, le
   *  reste est tenu. Chaque app l'appelle à l'ouverture, une fois ses champs rendus. */
  function fillFromBatch(host, group, schema) {
    if (!host) return {};
    releaseFields(host, 'batch');
    const params = (schema || []).filter(function (p) {
      return !p.contexts || p.contexts.indexOf('batch') !== -1;
    });
    const shared = holdBatchDivergences(group, params, function (p) {
      return host.querySelector('[name="' + p.name + '"],[data-param="' + p.name + '"]');
    });
    apply(host, shared);
    greyBatchUnserved(host, group);
    bindBatchOwn(host, group, params);
    batchAlignment(host, group, null);
    return shared;
  }

  // ── VALEURS PROPRES DES FILLES et ALIGNEMENT DU LOT (2026-11-05, décision de Fabien) ────────
  // Une fille garde ce qui lui est PROPRE : une valeur liée à son ENTRÉE — tirée de son fichier
  // (`Param.default_from`, la durée d'un cover) ou entrée elle-même (sa consigne) — ou réglée à la
  // main. Sous une ligne concernée, la ⚙ du lot et le volet le DISENT, comptes à l'appui, et
  // proposent de les remplacer aussi : le choix se fait LIGNE PAR LIGNE. « Réaligner » et « faire de
  // ses réglages la référence » vivent ici, à côté des réglages (Fabien : « ne pas disperser »), avec
  // leur portée. Le serveur juge la même règle (`batch_settings.own_settings`, `make_batch_views`) ;
  // la page la montre (`common:api_batch_own_settings`).
  const REPLACE_OWN = 'replace_own';
  const SCOPE_CHOICES = [
    ['keep_own', 'Garder les valeurs propres à chaque card'],
    ['keep_computed', 'Remplacer les réglages faits à la main, garder les valeurs liées à leur entrée'],
    ['all', 'Tout remplacer'],
  ];

  function _lotUrl(group, tail) {
    const c = (group && global.WamaShare && WamaShare.coordonneesDuLot)
      ? WamaShare.coordonneesDuLot(group) : null;
    return c ? '/common/api/batch/' + encodeURIComponent(c.surface) + '/' + encodeURIComponent(c.pk) +
               '/' + tail + '/' : '';
  }

  /** Ce que la ligne dit des valeurs propres — pure (testée en V8). `counts` : {computed, personal}. */
  function ownLineText(counts, total, replaced) {
    const kept = (counts.computed || 0) + (counts.personal || 0);
    const why = [];
    if (counts.computed) why.push(counts.computed + ' liée' + (counts.computed > 1 ? 's' : '') + ' à leur entrée');
    if (counts.personal) why.push(counts.personal + ' réglée' + (counts.personal > 1 ? 's' : '') + ' à la main');
    if (replaced) {
      return 'S\'appliquera aux ' + total + ' cards, valeurs propres comprises (' + why.join(', ') + ').';
    }
    const rest = Math.max(0, total - kept);
    return 'S\'appliquera à ' + rest + ' card' + (rest > 1 ? 's' : '') + ' · ' + kept +
      (kept > 1 ? ' gardent leur valeur (' : ' garde sa valeur (') + why.join(', ') + ').';
  }

  function releaseBatchOwn(host) {
    if (!host || !host.querySelectorAll) return;
    host.querySelectorAll('.wama-batch-own').forEach(function (el) { el.remove(); });
    host.querySelectorAll('[data-replace-own]').forEach(function (row) { delete row.dataset.replaceOwn; });
  }

  /** Sous chaque ligne de `params` où des filles de `group` ont une valeur propre : les comptes, et
   *  « Remplacer aussi ». Rend la promesse de la lecture (ou null sans lot adressable). */
  function bindBatchOwn(host, group, params) {
    releaseBatchOwn(host);
    const url = _lotUrl(group, 'own-settings');
    if (!host || !url || !global.fetch) return null;
    return global.fetch(url, { credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data || !data.own) return data;
        (params || []).forEach(function (p) {
          const own = data.own[p.name];
          const counts = own ? { computed: (own.computed || []).length, personal: (own.personal || []).length }
                             : null;
          if (!counts || !(counts.computed + counts.personal)) return;
          const row = host.querySelector('[data-param-row="' + p.name + '"]');
          if (!row) return;
          const line = document.createElement('div');
          line.className = 'wama-batch-own form-text small mt-1';
          const text = document.createElement('span');
          const toggle = document.createElement('button');
          toggle.type = 'button';
          toggle.className = 'btn btn-link btn-sm p-0 ms-1 align-baseline';
          const paint = function () {
            const on = row.dataset.replaceOwn === '1';
            text.textContent = ownLineText(counts, data.total, on);
            toggle.textContent = on ? 'Garder leurs valeurs' : 'Remplacer aussi';
          };
          toggle.addEventListener('click', function () {
            if (row.dataset.replaceOwn === '1') delete row.dataset.replaceOwn;
            else row.dataset.replaceOwn = '1';
            paint();
          });
          paint();
          line.appendChild(text);
          line.appendChild(toggle);
          row.appendChild(line);
        });
        return data;
      })
      .catch(function () { return null; });
  }

  /** Le bloc « Alignement du lot » sous les réglages : sur la MÈRE (`card` absent), « Réaligner
   *  toutes les cards sur la référence » ; sur une FILLE d'un lot, « Faire de ses réglages la
   *  référence du lot ». Avec la portée du geste — par défaut, les valeurs liées à l'entrée de
   *  chaque card restent (Fabien, 2026-11-05). Rien sans la route du lot.
   *  `names` : ouvert depuis la ⚙ d'une ÉTAPE, le geste se borne à ses réglages (`only`, 2026-12-09,
   *  Fabien : « c'est uniquement les réglages du sous-process qui doivent être réalignés »). */
  function batchAlignment(host, group, card, names) {
    if (!host || !host.querySelector) return null;
    const old = host.querySelector('.wama-batch-align');
    if (old) old.remove();
    const header = group && group.querySelector
      ? group.querySelector(card ? '[data-batch-promote-url]' : '[data-batch-realign-url]') : null;
    if (!header) return null;
    const url = header.getAttribute(card ? 'data-batch-promote-url' : 'data-batch-realign-url');
    const noReference = !card && header.getAttribute('data-batch-reference') !== '1';
    const step = (names || []).filter(Boolean);
    const block = document.createElement('div');
    block.className = 'wama-batch-align wama-param-group mt-3';
    const options = SCOPE_CHOICES.map(function (c) { return optionHtml(c, null, 'keep_computed'); }).join('');
    block.innerHTML =
      '<div class="wama-param-group-title"><i class="fas fa-arrows-down-to-line me-1"></i>Alignement du lot</div>' +
      '<select class="form-select form-select-sm mb-2" data-batch-scope>' + options + '</select>' +
      '<button type="button" class="btn btn-sm btn-outline-secondary" data-batch-align' +
      (noReference ? ' disabled' : '') + '>' +
      (card ? (step.length ? 'Faire des réglages de cette étape la référence du lot'
                    : 'Faire de ses réglages la référence du lot')
            : (step.length ? 'Réaligner cette étape de toutes les cards sur la référence'
                    : 'Réaligner toutes les cards sur la référence')) +
      '</button>' +
      (noReference ? '<div class="form-text small mt-1">Aucune référence : réglez le lot, ou faites des ' +
                     'réglages d\'une card la référence.</div>' : '');
    block.querySelector('[data-batch-align]').addEventListener('click', function () {
      const fd = new FormData();
      fd.append('scope', block.querySelector('[data-batch-scope]').value);
      if (card && card.dataset) fd.append('source', card.dataset.id);
      if (step.length) fd.append('only', step.join(','));
      const app = global.WamaApp;
      const send = (app && app.csrfFetch)
        ? app.csrfFetch(url, app.csrfToken ? app.csrfToken() : '', { method: 'POST', body: fd })
        : global.fetch(url, { method: 'POST', body: fd });
      send.then(function (r) { return r.json(); }).then(function (res) {
        if (!res || res.error || res.success === false) {
          if (app && app.toast) app.toast('Alignement impossible — ' + ((res && res.error) || 'refusé'), 'error');
          return;
        }
        if (app && app.toast) app.toast('Lot aligné · ' + (res.updated || 0) + ' card(s)', 'success');
        setTimeout(function () { global.location.reload(); }, 600);
      });
    });
    host.appendChild(block);
    return block;
  }

  /** La NOTE sous un réglage qui suit une entrée : pourquoi cette valeur (vide = retirée). */
  function _inputNote(target, text) {
    var host = (target.closest && target.closest('.wama-param')) || target.parentNode;
    var note = host && host.querySelector('.wama-input-note');
    if (host && !note && text) {
      note = document.createElement('div');
      note.className = 'wama-input-note form-text small mt-1';
      host.appendChild(note);
    }
    if (note) note.textContent = text || '';
  }

  function _proposedValue(target, raw) {
    var step = Number(target.step) || 1, min = Number(target.min), max = Number(target.max);
    var v = Math.round(raw / step) * step;
    if (isFinite(max) && target.max !== '') v = Math.min(v, max);
    if (isFinite(min) && target.min !== '') v = Math.max(v, min);
    return v;
  }

  function _bindDefaultFrom(container, schema, ctx) {
    (schema || []).forEach(function (p) {
      var df = p.default_from;
      if (!df || !df.port || !df.property) return;
      if ((df.contexts || ['panel']).indexOf(ctx) === -1) return;
      if (p.contexts && p.contexts.indexOf(ctx) === -1) return;
      var targetId = perCtx(p.dom_id, ctx) || ('wp-' + ctx + '-' + p.name);
      if (!container.querySelector('#' + CSS.escape(targetId))) return;
      // Les panes n'existent qu'avec la card, qui charge sa brique avant eux : sans elle, pas de port.
      var port = (global.WamaInputSlots ? global.WamaInputSlots.filePorts(document) : [])
        .filter(function (q) { return q.id === df.port; })[0];
      var input = port && document.getElementById(port.inputId);
      if (!input) return;                    // pas de card d'entrée portant ce port sur la page
      input._wpDefaultFrom = input._wpDefaultFrom || {};
      var already = Object.keys(input._wpDefaultFrom).length > 0;
      input._wpDefaultFrom[targetId] = df.property;
      if (already) return;
      input.addEventListener('change', function () {
        var many = !!(global.WamaApp && global.WamaApp.inputEntries)
                   && global.WamaApp.inputEntries(input).length > 1;
        Object.keys(input._wpDefaultFrom).forEach(function (id) {
          var target = document.getElementById(id);
          // Sur un LOT, le premier fichier ne décide pas pour les autres : le réglage est tenu, et
          // chaque élément naît de la proposition de SON fichier (`new_element_settings`).
          if (many) {
            holdField(target, 'input', 'Chaque élément du lot reprendra la valeur de son fichier.');
            return;
          }
          if (target && target.dataset && target.dataset.unset === 'input') releaseField(target);
          _readInputProperty(input, input._wpDefaultFrom[id]).then(function (proposal) {
            // Une lecture partie avant que le port ne devienne un lot n'a plus d'objet.
            if (target && target.dataset && target.dataset.unset) return;
            _applyProposal(target, proposal);
          });
        });
      });
    });
  }

  // ── Ce que le CURSEUR pose (`Param.effect_source`, 2026-11-25, décision de Fabien) ───────────
  // « L'utilisateur est toujours informé des réglages posés automatiquement » : sous un curseur qui
  // ÉCRIT des réglages de l'élément (le converter : qualité JPEG, CRF, vitesse x264, débit…), la note
  // dit ce que sa position pose ; un GESTE du curseur l'écrit dans les champs, qui se retouchent dans
  // l'« Avancé ». Sur la surface de CRÉATION (`panel`, rendu), l'effet est écrit dès le rendu : ce que
  // le volet montre est ce qu'il postera, et la naissance applique la même déclinaison
  // (`user_settings.new_element_settings`). La déclinaison ne vit qu'au serveur, inscrite par l'app
  // qui possède la source (`common/utils/effect_sources`, 2026-11-26) — une route COMMUNE rend
  // `{effect}` pour une position et les porteurs de l'élément (`hidden` : sa nature) ; rien n'est
  // recopié ici, et aucune app n'est nommée. Les valeurs s'écrivent par `apply`, sans événement :
  // aucun enregistrement au geste (`isGesture`).
  var EFFECT_URL = global.WAMA_EFFECT_URL || '/common/api/intent-effect/';

  function _effectField(container, name) {
    return container.querySelector('[name="' + name + '"]:not(.wama-intent-slider),' +
                                   '[data-param="' + name + '"]:not(.wama-intent-slider)');
  }

  /** La note de l'effet — pure (garde V8) : chaque réglage par son LIBELLÉ et sa valeur dite (le
   *  libellé du choix pour un select). `current` : `{nom: valeur}` des champs présents — « à
   *  retoucher » n'est dit que s'il y en a, et un champ qui diffère de ce que pose la position est
   *  dit « retouché » (la note ne contredit jamais le formulaire). */
  function effectText(effect, schema, current) {
    var byName = {};
    (schema || []).forEach(function (p) { if (p && p.name) byName[p.name] = p; });
    var said = function (p, v) {
      var choice = (p.choices || []).filter(function (c) { return String(c[0]) === String(v); })[0];
      return choice ? choice[1] : String(v);
    };
    current = current || {};
    // Dans l'ordre du SCHÉMA (celui du formulaire), pas celui des clés de la réponse.
    var names = Object.keys(effect || {});
    var rank = function (n) { var i = (schema || []).findIndex(function (p) { return p && p.name === n; });
                              return i < 0 ? names.length + (schema || []).length : i; };
    names.sort(function (a, b) { return rank(a) - rank(b); });
    var parts = names.map(function (name) {
      var p = byName[name] || {};
      var part = (p.label || name) + ' : ' + said(p, effect[name]);
      if ((name in current) && String(current[name]) !== String(effect[name])) {
        part += ' (retouché : ' + said(p, current[name]) + ')';
      }
      return part;
    });
    if (!parts.length) return '';
    return 'Ce réglage pose ' + parts.join(' · ') +
      (Object.keys(current).length ? ' — à retoucher dans « Avancé ».' : '.');
  }

  function _bindIntentEffects(container, schema, ctx) {
    (schema || []).forEach(function (p) {
      if (p.type !== 'intent' || !p.effect_source) return;
      if (p.contexts && p.contexts.indexOf(ctx) === -1) return;
      var url = EFFECT_URL + encodeURIComponent(p.effect_source) + '/';
      var slider = container.querySelector('#' + CSS.escape(perCtx(p.dom_id, ctx) || ('wp-' + ctx + '-' + p.name)));
      if (!slider || !global.fetch) return;
      var carriers = (schema || []).filter(function (q) { return q.type === 'hidden' && q.name && !q.carried; });
      function tell(write, atRender) {
        var asked = String(slider.value);
        var query = carriers.map(function (q) {
          return encodeURIComponent(q.name) + '=' + encodeURIComponent(_siblingValue(container, q.name));
        }).concat(['position=' + encodeURIComponent(asked)]);
        return global.fetch(url + '?' + query.join('&'),
                            { credentials: 'same-origin' })
          .then(function (r) { return r.ok ? r.json() : null; })
          .catch(function () { return null; })
          .then(function (data) {
            // Une position plus récente a été demandée entre-temps : c'est elle qui parlera.
            if (!data || String(slider.value) !== asked || !slider.isConnected) return;
            var effect = data.effect || {};
            // Écrire = le geste commun qui pose des valeurs dans le formulaire (`apply` : celui d'un
            // profil, de « ↺ Par défaut ») — il rend un réglage TENU, resynchronise curseurs,
            // conditions et bornes. Il redit l'effet de chaque curseur : pas celui-ci, qui le dit
            // juste après.
            if (write) {
              slider._wpWriting = true;
              try { apply(container, effect); } finally { slider._wpWriting = false; }
            }
            // Ce que le formulaire posterait (`read`), sinon ce qu'il montre (un réglage tenu).
            var posted = read(container), current = {};
            Object.keys(effect).forEach(function (n) {
              var el = _effectField(container, n);
              if (el) current[n] = (n in posted) ? posted[n] : _fieldValue(el);
            });
            _inputNote(slider, effectText(effect, schema, current));
            slider.dispatchEvent(new CustomEvent('wama:intent-effect', {
              bubbles: true, detail: { effect: effect, written: !!write, atRender: !!atRender } }));
          });
      }
      slider._wpTellEffect = tell;
      slider.addEventListener('change', function (e) { tell(isGesture(e), false); });
      tell(ctx === 'panel', true);
    });
  }

  /** Libellé d'une CAPACITÉ (borne de modèle) : le format déclaré du réglage, sinon le nombre
   *  arrondi suivi de l'unité (l'affichage d'avant). */
  function _capLabel(cap, p, unit) {
    return p && p.display_format ? valueLabel(cap, p.display_format, unit) : _fmtNum(cap) + unit;
  }

  /** La fiche qui borne un réglage sous PLUSIEURS modèles (`keys`, un choix à plusieurs valeurs) :
   *  « lit-il ce réglage ? » (`reads`) se grise seulement si AUCUN ne le lit, chacun connu ; toute
   *  autre borne (maximum, valeur imposée…) ne se pose pas — chaque variation a la sienne au
   *  lancement. « auto » ou une fiche inconnue : null, on ne grise jamais sur une absence
   *  d'information. Pure (exposée pour sa garde V8). */
  function severalCaps(capsByKey, keys, cf, p) {
    if ((cf.mode || 'range') !== 'reads' || !keys.length) return null;
    var all = keys.map(function (k) { return (capsByKey || {})[k] || null; });
    if (all.some(function (c) { return !c; })) return null;
    var read = all.some(function (c) {
      var cap = c[cf.capability];
      return cap === undefined || cap === null ||
        (Array.isArray(cap) ? cap.indexOf(cf.param || p.name) !== -1 : !!cap);
    });
    return read ? null : all[0];
  }

  function _applyCap(el, note, row, p, cf, caps, key) {
    var cap = caps ? caps[cf.capability] : null;
    var unit = cf.unit || p.unit || '';
    var mode = cf.mode || 'range';
    note.textContent = '';
    note.classList.remove('is-extrapolated');
    if (row) row.classList.remove('is-extrapolated');
    if (mode === 'voices') {
      // Les voix que le modèle `key` peut dire : la règle de la brique des capacités, chargée par
      // la surface (la page, ou le chat avant sa modale). Absente : options intactes, et on le dit.
      var mc = global.WamaModelCaps;
      if (!mc || typeof mc.applyOptionFilter !== 'function') {
        if (global.console) console.warn('[WamaParams] cap_from « voices » de « ' + p.name +
          ' » : wama-model-caps.js absent — voix non filtrées');
        return;
      }
      mc.applyOptionFilter(el, mc.cloneVoiceFilter(el.id), caps, key);
      return;
    }
    if (mode === 'note' || mode === 'recommended') {
      // `cap != null` et non `cap` : une valeur NULLE est une valeur (température 0 de glm-ocr).
      // `recommended` ne le redit que sous une valeur RÉGLÉE (`is-recommended`, masquée par la
      // feuille de style sinon) : laissée au modèle, elle est déjà à côté du curseur.
      note.classList.toggle('is-recommended', mode === 'recommended');
      var known = cap !== undefined && cap !== null && cap !== '';
      if (known) note.textContent = (cf.label || (mode === 'recommended'
        ? 'Recommandé pour ce modèle :' : 'Natif :')) + ' ' + cap + unit;
      return;
    }
    if (mode === 'min') {
      // Le PLANCHER du modèle (2026-10-21, `min_temperature` : Bark ne descend pas à 0) : le
      // curseur s'y arrête, une valeur posée dessous y remonte — en le disant. Absent : le schéma.
      var lo = Number(p.min != null ? p.min : 0);
      var floor = (cap !== undefined && cap !== null && Number(cap) > lo) ? Number(cap) : lo;
      el.min = floor;
      if (Number(el.value) < floor) {
        el.value = floor;
        el.dispatchEvent(new Event('input', { bubbles: true }));
      }
      if (floor > lo) note.textContent = 'Minimum du modèle : ' + _capLabel(floor, p, unit);
      return;
    }
    if (mode === 'reads') {
      // Le modèle choisi LIT-il ce réglage ? Une capacité LISTE (`params`, les réglages que le
      // moteur lit) répond par l'appartenance du nom ; une capacité BOOLÉENNE (`supports_*`) par
      // sa valeur. Inconnu (« auto », capacité non déclarée) : intact — on ne grise jamais sur
      // une absence d'information. Grisé, jamais caché (INPUT_MODEL_MATCHING) ; la valeur reste
      // celle de l'utilisateur, `read()` l'envoie toujours (2026-10-13).
      var unread = cap !== undefined && cap !== null &&
        (Array.isArray(cap) ? cap.indexOf(cf.param || p.name) === -1 : !cap);
      var why = cf.reason || 'Ce modèle ne tient pas compte de ce réglage.';
      el.disabled = unread;
      el.title = unread ? why : '';
      if (row) row.classList.toggle('opacity-50', unread);
      if (unread) note.textContent = why;
      return;
    }
    if (mode === 'fixed') {
      if (el.dataset.userValue === undefined) el.dataset.userValue = el.value;
      if (cap != null && cap !== '') {
        el.value = cap;
        el.disabled = true;
        note.textContent = (cf.label || 'Imposé par le modèle :') + ' ' + cap + unit;
      } else if (el.disabled) {
        el.disabled = false;
        el.value = el.dataset.userValue;
      }
      return;
    }
    // range
    var min = Number(p.min != null ? p.min : el.min || 0);
    var max = Number(p.max != null ? p.max : el.max || 100);
    el.max = max;
    el.classList.remove('wama-range-capped');
    el.style.removeProperty('--wama-cap-pct');
    if (!(Number(cap) > 0)) return;
    var ext = cf.extension && caps[cf.extension];
    if (!ext) {
      // Pas d'au-delà : le curseur S'ARRÊTE à la capacité (jamais une valeur qui serait réduite
      // en silence à l'exécution).
      var bound = Math.max(min, Math.min(max, Math.floor(Number(cap))));
      // Valeur lue AVANT de baisser `max` : un navigateur ramène de lui-même la valeur d'un
      // <input range> dans ses bornes, SANS événement — la comparaison faite après ne voyait
      // donc jamais de dépassement, et ni le nombre affiché ni les écouteurs de l'app
      // (estimation) n'étaient mis à jour (vu au navigateur le 2026-10-03, composer).
      var asked = Number(el.value);
      el.max = bound;
      if (asked > bound) {
        el.value = bound;
        el.dispatchEvent(new Event('input', { bubbles: true }));
      }
      note.textContent = 'Limite du modèle : ' + _capLabel(cap, p, unit);
      return;
    }
    var pct = Math.max(0, Math.min(100, (Number(cap) - min) / ((max - min) || 1) * 100));
    // DEUX natures d'au-delà, déclarées par le modèle (`duration_extension`) : la CONTINUATION
    // (le passage suivant reprend les dernières images — mouvement continu, zone ORANGE) et le
    // départ d'UNE image (extrapolé, transitions visibles — zone ROUGE).
    var continuation = ext === 'continuation';
    el.classList.add('wama-range-capped');
    el.classList.toggle('wama-range-capped--continuation', continuation);
    el.style.setProperty('--wama-cap-pct', pct + '%');
    var beyond = Number(el.value) > Number(cap);
    var level = continuation ? 'is-continued' : 'is-extrapolated';
    ['is-extrapolated', 'is-continued'].forEach(function (c) {
      if (row) row.classList.toggle(c, beyond && c === level);
      note.classList.toggle(c, beyond && c === level);
    });
    var limit = esc(_capLabel(cap, p, unit));
    note.innerHTML = beyond
      ? (continuation
          ? '<i class="fas fa-link me-1"></i>Au-delà de ' + limit + ' : continué par segments ' +
            'qui reprennent les dernières images — mouvement continu, dérive possible sur la durée'
          : '<i class="fas fa-triangle-exclamation me-1"></i>Au-delà de ' + limit +
            ' : prolongé par segments — fonctionnement extrapolé, continuité non garantie')
      : 'Natif jusqu\'à ' + limit + (continuation
          ? ' · au-delà (zone orange) : continué'
          : ' · au-delà (zone rouge) : prolongé, extrapolé');
  }

  // Les liaisons d'un réglage, toujours en LISTE : un réglage peut lire PLUSIEURS capacités de son
  // modèle (la température : la lit-il, sa valeur recommandée, son maximum — 2026-10-21). Un dict
  // seul, la forme d'avant, en est une à un élément. Jumeau serveur : `param_schema.cap_bindings`.
  function _capBindings(p) {
    var cf = p && p.cap_from;
    if (!cf) return [];
    return (Array.isArray(cf) ? cf : [cf]).filter(Boolean);
  }

  // `values` : les valeurs du rendu — une liaison peut lire ce que l'ÉLÉMENT porte (`sizes` : la
  // taille de l'image d'entrée qui le guide, `reference_size`).
  function _bindCapFrom(container, schema, ctx, values) {
    // Les bornes de CE rendu, rejouables : `apply()` pose des valeurs par programme, sans
    // `change` — le modèle d'une modale de lot changeait sans que la borne suive (2026-10-02).
    container._wpCapApply = [];
    (schema || []).forEach(function (p) {
      _capBindings(p).forEach(function (cf) { _bindOneCap(container, schema, ctx, p, cf, values); });
    });
  }

  // ── Le CHOIX DE TAILLE d'un couple largeur × hauteur (`cap_from` de mode `sizes`, 2026-11-29) ──
  // Le réglage porteur (la largeur) déclare `{field: <champ modèle>, mode: 'sizes', pair: <la
  // hauteur>}` : un select de tailles se pose au-dessus des deux champs, rempli des tailles que le
  // modèle choisi accepte — la règle du SERVEUR (`common:api_model_sizes`,
  // `model_capabilities.recommended_sizes` : la native d'abord, la seule sous une taille FIXE, celle
  // de l'image d'entrée en tête quand l'élément en porte une), jamais une table recopiée ici. Choisir
  // une taille écrit les DEUX réglages ; une taille de l'élément qui tient dans les bornes reste la
  // sienne (« personnalisée »), une taille hors bornes ou une taille fixe laisse la première. Né du
  // widget de l'imager écrit trois fois à la main (gabarit, volet, ⚙), hors du schéma.
  var _sizesCache = {};
  function _modelSizes(model, app, ref) {
    var u = '/common/api/model-sizes/?model=' + encodeURIComponent(model || '') +
      (app ? '&app=' + encodeURIComponent(app) : '') + (ref ? '&ref=' + encodeURIComponent(ref) : '');
    if (!_sizesCache[u]) {
      _sizesCache[u] = fetch(u, { credentials: 'same-origin' })
        .then(function (r) { return r.ok ? r.json() : {}; })
        .catch(function () { return {}; });
    }
    return _sizesCache[u];
  }

  /** La taille à MONTRER pour l'élément : la sienne si elle est offerte, ou si elle tient dans les
   *  bornes d'un modèle qui n'impose pas la sienne ; sinon la première offerte. Pure (V8). */
  function sizeChoice(sizes, config, width, height) {
    var cur = width + 'x' + height, cfg = config || {};
    var offered = (sizes || []).some(function (s) { return s.key === cur; });
    var w = Number(width), h = Number(height), side = Math.max(w, h);
    var fits = w > 0 && h > 0 && !cfg.fixed && (!cfg.min_size || side >= cfg.min_size) &&
      (!cfg.max_size || side <= cfg.max_size);
    var keep = offered || fits;
    return { key: keep ? cur : ((sizes || [])[0] || {}).key, own: keep && !offered };
  }

  function _bindSizes(container, schema, ctx, p, cf, el, sel, row, app, values) {
    var pairP = (schema || []).filter(function (q) { return q.name === cf.pair; })[0];
    var pair = pairP && container.querySelector(
      '#' + CSS.escape(perCtx(pairP.dom_id, ctx) || ('wp-' + ctx + '-' + pairP.name)));
    if (!pair || !row || !row.parentNode) {
      if (global.console) console.warn('[WamaParams] cap_from « sizes » de « ' + p.name +
        ' » : son couple « ' + cf.pair + ' » n\'est pas dans ce rendu (' + ctx + ') — choix de taille absent');
      return;
    }
    var wrap = document.createElement('div');
    wrap.className = 'wama-param mb-2 wama-size-picker';
    var pid = (el.id || p.name) + '-sizes';
    wrap.innerHTML = '<label class="form-label small mb-1" for="' + esc(pid) + '">' +
      (p.icon ? '<i class="fas ' + esc(p.icon) + ' me-1"></i>' : '') + esc(cf.label || 'Taille') +
      '</label><select class="form-select form-select-sm" id="' + esc(pid) + '"></select>' +
      '<div class="wama-cap-note small mt-1"></div>';
    row.parentNode.insertBefore(wrap, row);
    var picker = wrap.querySelector('select'), note = wrap.querySelector('.wama-cap-note');
    var ref = values && Array.isArray(values.reference_size) && values.reference_size.length === 2
      ? values.reference_size[0] + 'x' + values.reference_size[1] : '';
    var last = null, seq = 0;

    function write(key, gesture) {
      var parts = String(key || '').split('x');
      if (parts.length !== 2) return;
      el.value = parts[0];
      pair.value = parts[1];
      [el, pair].forEach(function (f) {
        f.dispatchEvent(gesture ? gestureEvent('input') : new Event('input', { bubbles: true }));
        f.dispatchEvent(gesture ? gestureEvent('change') : new Event('change', { bubbles: true }));
      });
    }
    // Les champs ont bougé (frappe, valeurs posées) : le select montre leur taille.
    function sync() {
      if (!last) return;
      var choice = sizeChoice(last.sizes, last.config, el.value, pair.value);
      var opts = last.sizes.slice();
      if (choice.own) opts.push({ key: choice.key, label: choice.key + ' (personnalisée)' });
      picker.innerHTML = opts.map(function (s) {
        return optionHtml([s.key, s.label || s.key]);
      }).join('');
      picker.value = choice.key;
      return choice;
    }
    // `e` : l'événement qui a fait bouger le modèle — un GESTE de l'utilisateur fait de la taille
    // réécrite une décision (revérification du 2026-12-01).
    function apply(e) {
      var mine = ++seq, gesture = isGesture(e);
      _modelSizes(heldMeans(sel), app, ref).then(function (d) {
        if (mine !== seq) return;                    // la DERNIÈRE demande seule
        var sizes = (d && d.sizes) || [], cfg = (d && d.config) || {};
        // Route injoignable : le choix se tait, les deux champs restent ce qu'ils sont.
        wrap.hidden = !sizes.length;
        if (!sizes.length) { last = null; return; }
        last = { sizes: sizes, config: cfg };
        var choice = sync();
        if (choice && choice.key !== el.value + 'x' + pair.value) write(choice.key, gesture);
        // Une taille FIXE est imposée : les deux champs verrouillés, la raison dite.
        el.disabled = pair.disabled = !!cfg.fixed;
        note.textContent = cfg.fixed ? 'Taille imposée par le modèle : ' + sizes[0].key
          : (ref ? 'Le ratio de l\'image d\'entrée est conservé : la taille choisie fixe le plus ' +
                   'grand côté.' : '');
      });
    }
    picker.addEventListener('change', function () { write(picker.value, true); });
    [el, pair].forEach(function (f) { f.addEventListener('input', sync); });
    container._wpCapApply.push(apply);
    sel.addEventListener('change', apply);
    sel.addEventListener('wama:options-filled', apply);
    apply();
  }

  function _bindOneCap(container, schema, ctx, p, cf, values) {
      if (!cf || !cf.field || !cf.capability) return;
      if (p.contexts && p.contexts.indexOf(ctx) === -1) return;
      var el = container.querySelector('#' + CSS.escape(perCtx(p.dom_id, ctx) || ('wp-' + ctx + '-' + p.name)));
      if (!el) return;                       // ce réglage n'est pas rendu dans ce conteneur
      // Un champ COMPOSÉ désigne l'élément que ses bornes visent (la température : son curseur,
      // l'identifiant restant au champ qui porte la valeur).
      var target = el.getAttribute && el.getAttribute('data-cap-target');
      if (target) el = container.querySelector('#' + CSS.escape(target)) || el;
      var modelP = (schema || []).filter(function (q) { return q.name === cf.field; })[0];
      var source = cf.source || (modelP && modelP.help_source) || '';
      var sel = modelP && container.querySelector(
        '#' + CSS.escape(perCtx(modelP.dom_id, ctx) || ('wp-' + ctx + '-' + modelP.name)));
      if (!modelP || !sel || !(source || _catalogDomain(modelP))) {
        // La borne lie DEUX champs du même rendu. Le réglage est là, son champ modèle non
        // (volet découpé en plusieurs hôtes, schéma filtré) : la borne serait inactive EN
        // SILENCE — exactement le défaut qu'elle existe pour retirer. On le dit (2026-10-02).
        if (global.console) console.warn('[WamaParams] cap_from de « ' + p.name + ' » : le champ « ' +
          cf.field + ' » n\'est pas dans ce rendu (' + ctx + ') — borne inactive');
        return;
      }
      var row = el.closest('.wama-param');
      if (cf.mode === 'sizes') { _bindSizes(container, schema, ctx, p, cf, el, sel, row, source, values); return; }
      var note = document.createElement('div');
      note.className = 'wama-cap-note small mt-1';
      (row || el.parentNode).appendChild(note);
      _modelCaps(modelP, cf.source).then(function (capsByKey) {
        function apply() {
          // La FICHE du modèle choisi, lisible par le champ (2026-10-21) : un champ composé (la
          // température) en tire ce qu'il dit sous lui, sans relire le catalogue.
          var held = heldMeans(sel);   // le moyen unique sous la phrase, sinon la valeur tenue
          var many = severalList(held);
          var caps = many ? severalCaps(capsByKey, many, cf, p) : (capsByKey[held] || null);
          el.wamaModelCaps = caps;
          _applyCap(el, note, row, p, cf, caps, held);
          // Dit au champ que sa borne a bougé : un champ composé (la température) resynchronise
          // ses autres éléments sans que cette règle les connaisse.
          el.dispatchEvent(new Event('wama:cap-applied', { bubbles: true }));
        }
        container._wpCapApply.push(apply);
        sel.addEventListener('change', apply);
        el.addEventListener('input', apply);
        // Les options du select modèle arrivent souvent APRÈS le rendu (catalogue, décorateur
        // d'app) et sa valeur est posée par programme, sans `change` : on écoute le remplissage.
        sel.addEventListener('wama:options-filled', apply);
        // … et celles du champ LUI-MÊME (un select de voix rechargé de la source commune).
        el.addEventListener('wama:options-filled', apply);
        if (global.MutationObserver) {
          new MutationObserver(function () { apply(); }).observe(sel, { childList: true });
        }
        apply();
      });
  }

  // Aide MODÈLE : pour chaque select déclarant help_source, câble WamaModelHelp (desc courte + ⓘ longue
  // + VRAM) depuis le catalogue model_manager (fetchCatalogMeta). Métadonnée-driven, zéro JS par app.
  function _bindModelHelp(container, schema, ctx) {
    if (!global.WamaModelHelp) return;
    (schema || []).forEach(function (p) {
      if (!typeSupports(p.type, 'modelHelp') || (!p.help_source && !p.help_fallback)) return;
      if (p.contexts && p.contexts.indexOf(ctx) === -1) return;
      const sid = perCtx(p.dom_id, ctx) || ('wp-' + ctx + '-' + p.name);
      if (!document.getElementById(sid + '-help')) return;
      const cfg = { selectId: sid, helpId: sid + '-help', fallback: p.help_fallback || {} };
      // L'aide se REJOUE quand une valeur est posée sans geste (`apply` : la ⚙ d'un lot, un profil,
      // ↺) : un set programmatique ne déclenche pas `change`, et l'aide décrivait encore le modèle
      // d'avant (vu au navigateur le 2026-11-06 : « Choix automatique… » sous MusicGen Small).
      const init = function () {
        const help = global.WamaModelHelp.init(cfg);
        if (help && help.render) (container._wpCapApply = container._wpCapApply || []).push(help.render);
      };
      if (p.help_source) {
        Promise.resolve(global.WamaModelHelp.fetchCatalogMeta(
            p.help_source, { query: _catalogDomain(p) })).then(function (meta) {
          cfg.meta = meta || {}; init();
        }).catch(function () { cfg.meta = {}; init(); });
      } else {
        cfg.meta = {}; init();   // pas de catalogue → repli seul
      }
    });
  }

  // LA grammaire des conditions (`show_if`), jugée sur ce que `valueOf(champ)` rend : la valeur d'un
  // réglage rendu (`_bindConditional`), ou une CAPACITÉ du modèle choisi (`ProcessSpec.needs`,
  // `_bindProcessNeeds`, 2026-11-05). Jumeau serveur : `param_schema.condition_met` — même
  // vocabulaire, les deux changent ensemble (garde de parité `tests_cap_from_js`).
  function conditionMet(cond, valueOf) {
    if (!cond) return true;
    if (typeof cond === 'string') cond = { field: cond };
    if (cond.any) return cond.any.some(function (one) { return conditionMet(one, valueOf); });
    if (cond.all) return cond.all.every(function (one) { return conditionMet(one, valueOf); });
    if ('not' in cond) return !conditionMet(cond.not, valueOf);
    return _valueMeets(cond, valueOf(cond.field));
  }
  function _valueMeets(cond, cur) {
    // Une LISTE = « l'une de » : la condition vaut si l'une des valeurs la satisfait.
    if (Array.isArray(cur)) return cur.some(function (one) { return _valueMeets(cond, one); });
    if (cond.in) return cond.in.map(String).indexOf(String(cur)) !== -1;
    if ('equals' in cond) return String(cur) === String(cond.equals);
    if ('not_equals' in cond) return String(cur) !== String(cond.not_equals);
    return !!cur && cur !== 'false' && cur !== '0';   // défaut : truthy
  }
  // Les champs qu'une condition LIT — ceux de chaque branche d'un `any` ou d'un `all`, ceux de la
  // condition qu'un `not` retourne (jumeau serveur : `param_schema.condition_fields`).
  function conditionFields(cond) {
    if (!cond) return [];
    if (typeof cond !== 'object') return [cond];
    if (cond.any || cond.all) return [].concat.apply([], (cond.any || cond.all).map(conditionFields));
    if ('not' in cond) return conditionFields(cond.not);
    return cond.field ? [cond.field] : [];
  }

  // RÉGLAGES D'UN PROCESS QUE LE MODÈLE NE SERT PAS (2026-11-05, décision de Fabien : « caché pour
  // les sections »). Le process DÉCLARE ce qu'il exige du modèle de la card (`ProcessSpec.needs`,
  // posé dans `WAMA_APP_PROCESSES` avec le réglage qui choisit ce modèle) ; un réglage qui ne sert
  // que de tels process (`settingNeeds`) se cache sous un modèle dont la fiche du catalogue ne les
  // satisfait pas — un bruitage n'a ni partition de sortie ni paroles —, et une section dont TOUS
  // les réglages sont cachés se cache avec eux. Sous « auto » ou une fiche inconnue, rien ne se
  // cache : on ne devine pas le tirage. Le serveur juge la même donnée (`AppPipeline.model_serves`).
  //
  // ⚠ 2026-11-07, décision de Fabien (« grisée ») : un tel réglage, et une section dont tous les
  // réglages le sont, se GRISENT avec leur raison au lieu de se cacher — la règle de l'appariement
  // (`INPUT_MODEL_MATCHING §2` : « ne jamais cacher, désactiver + expliquer »), la même que la
  // bande de la card. La valeur reste celle de l'utilisateur, `read()` l'envoie toujours.
  // Et l'interrupteur d'une étape que le modèle IMPOSE (`required_by`, `data-imposed-by`) se coche
  // et se verrouille sous un tel modèle, en le disant ; il retrouve la valeur de l'utilisateur
  // sous un autre. De même pour une étape qu'impose une autre étape activée (`required_by_steps`,
  // `data-imposed-by-steps`, 2026-11-18 : le débruitage impose le nivellement).
  // La MÊME phrase que la bande de la card (`AppPipeline.REASONS['model']`) — garde V8.
  var UNSERVED_NOTE = 'Le modèle choisi ne fait pas cette étape.';
  // Les MÊMES phrases que la bande (`AppPipeline.IMPOSED_BY_MODEL` / `IMPOSED_BY_STEP`) — garde V8.
  var IMPOSED_NOTE = 'Imposée par le modèle choisi.';
  var IMPOSED_BY_STEP_NOTE = "Imposée par l'étape « {label} ».";

  function _sectionNote(section, text) {
    var note = section.querySelector && section.querySelector('.wama-proc-note');
    if (!note) return;
    note.textContent = text || '';
    note.hidden = !text;
  }

  // Ce que dit l'interrupteur d'une étape imposée : par le modèle d'abord (la règle du serveur,
  // `AppPipeline.imposed_by`), sinon par l'étape activée qui l'impose.
  function _imposedNote(group) {
    if (group._wpImposedModel) return IMPOSED_NOTE;
    return group._wpImposedStep ? IMPOSED_BY_STEP_NOTE.replace('{label}', group._wpImposedStep) : '';
  }

  // UNE règle coche et verrouille l'interrupteur d'une étape imposée, quelle que soit la source —
  // le modèle choisi (`required_by`) ou une autre étape activée (`required_by_steps`,
  // 2026-11-18) : chacune pose son verdict sur la ligne (`_wpImposedModel`, `_wpImposedStep`).
  // La valeur de l'UTILISATEUR est gardée (`_wpUserChecked`, ce que `read()` envoie — le serveur
  // impose de lui-même) et lui revient quand plus rien n'impose.
  function _settleImposed(group, box) {
    var imposed = !!(group._wpImposedModel || group._wpImposedStep);
    group._wpImposed = imposed;
    group.title = group._wpUnserved ? UNSERVED_NOTE : _imposedNote(group);
    if (!box) return;
    if (imposed && !box.disabled) {
      box._wpUserChecked = box.checked;
      box.checked = true;
      box.disabled = true;
      box.dispatchEvent(new Event('change', { bubbles: true }));
    } else if (!imposed && box.disabled && box._wpUserChecked !== undefined) {
      box.disabled = false;
      box.checked = box._wpUserChecked;
      box._wpUserChecked = undefined;
      box.dispatchEvent(new Event('change', { bubbles: true }));
    }
  }

  function _bindProcessNeeds(container, schema, ctx) {
    function groups() {
      container.querySelectorAll('[data-group]').forEach(function (group) {
        var rows = group.querySelectorAll('[data-param-row]');
        if (!rows.length) return;
        var unserved = Array.prototype.every.call(rows, function (r) { return r._wpUnserved; });
        if (group.classList) {
          group.classList.toggle('wama-param-group--unserved', unserved);
          group.classList.toggle('wama-proc-section--unserved', unserved);
        }
        var imposed = group.querySelector && group.querySelector('.wama-proc-switch');
        _sectionNote(group, unserved ? UNSERVED_NOTE : (imposed ? _imposedNote(imposed) : ''));
      });
    }
    container.querySelectorAll('[data-param-row][data-needs], [data-param-row][data-imposed-by], ' +
                               '[data-param-row][data-imposed-by-steps]').forEach(function (group) {
      var box = group.querySelector && group.querySelector('input[type="checkbox"]');
      // Imposée par une autre étape ACTIVÉE (`required_by_steps`) : son interrupteur, tel qu'il
      // s'affiche — coché par l'utilisateur, ou lui-même imposé —, celui que juge le serveur
      // (`AppPipeline.switched_on`). Le débruitage coché coche et verrouille le nivellement.
      var rawSteps = group.getAttribute('data-imposed-by-steps');
      if (rawSteps) {
        var switchOf = function (name) {
          return container.querySelector(
            '[name="' + CSS.escape(name) + '"],[data-param="' + CSS.escape(name) + '"]');
        };
        // `reads` : l'imposante n'impose que ce qu'elle LIT (`AppPipeline.reading_switches`) — le rendu
        // n'impose la refusion que si le cover la reprend. Un interrupteur absent d'ici n'impose rien.
        var imposers = JSON.parse(rawSteps).map(function (step) {
          return { label: step.label, inputs: [step.toggle].concat(step.reads || []).map(switchOf) };
        }).filter(function (step) { return step.inputs.every(Boolean); });
        var applySteps = function () {
          var on = imposers.filter(function (step) {
            return step.inputs.every(function (input) { return input.checked; });
          })[0];
          group._wpImposedStep = on ? on.label : '';
          _settleImposed(group, box);
          groups();
        };
        imposers.forEach(function (step) {
          step.inputs.forEach(function (input) { input.addEventListener('change', applySteps); });
        });
        (container._wpCapApply = container._wpCapApply || []).push(applySteps);
        applySteps();
      }
      var raw = group.getAttribute('data-needs');
      var needs = raw ? JSON.parse(raw) : null;
      var rawImposed = group.getAttribute('data-imposed-by');
      var imposedBy = rawImposed ? JSON.parse(rawImposed) : null;
      if (!needs && !imposedBy) return;
      var field = group.getAttribute('data-needs-field');
      var modelP = (schema || []).filter(function (q) { return q.name === field; })[0];
      var sel = modelP && container.querySelector(
        '#' + CSS.escape(perCtx(modelP.dom_id, ctx) || ('wp-' + ctx + '-' + modelP.name)));
      var fiches = modelP && sel && _modelCaps(modelP);
      if (!fiches) return;   // sans le choix du modèle : intacte
      fiches.then(function (capsByKey) {
        function apply() {
          var caps = capsByKey[heldMeans(sel)];
          var read = function (name) { return caps[name]; };
          // Sous « auto » ou une fiche inconnue (`caps` absent) : rien n'est jugé. Sous la phrase
          // d'un seul moyen, c'est CE modèle qui est jugé (`heldMeans`).
          var unserved = !!(caps && needs) && !conditionMet(needs, read);
          group._wpUnserved = unserved;
          group._wpImposedModel = !!(caps && imposedBy) && conditionMet(imposedBy, read);
          if (group.classList) {
            // Le marqueur, et l'estompage de `cap_from` (« reads ») — un seul idiome pour « grisé ».
            group.classList.toggle('wama-param--unserved', unserved);
            group.classList.toggle('opacity-50', unserved);
          }
          _settleImposed(group, box);
          groups();
        }
        (container._wpCapApply = container._wpCapApply || []).push(apply);
        sel.addEventListener('change', apply);
        sel.addEventListener('wama:options-filled', apply);
        if (global.MutationObserver) {
          new MutationObserver(function () { apply(); }).observe(sel, { childList: true });
        }
        apply();
      });
    });
  }

  // L'INTERRUPTEUR D'UNE ÉTAPE dans l'en-tête de sa section (2026-11-07) : coupée, la section est
  // estompée ; l'utilisateur qui l'ACTIVE la voit s'ouvrir sur ses réglages, et se replier quand
  // il la coupe. Un changement posé par programme (valeur préremplie, étape imposée par le modèle)
  // ne fait que l'estomper ou non — il n'ouvre rien. Rejoué par `apply()` (`_wpCapApply`).
  function _bindProcessSwitches(container) {
    container.querySelectorAll('[data-process-toggle]').forEach(function (section) {
      var input = section.querySelector('.wama-proc-switch input');
      if (!input || input._wpSwitch) return;
      input._wpSwitch = true;
      function sync(byUser) {
        var on = input.checked;
        if (section.classList) section.classList.toggle('wama-proc-section--off', !on);
        if (byUser) section.open = on;
      }
      input.addEventListener('change', function (e) { sync(!!(e && e.isTrusted)); });
      (container._wpCapApply = container._wpCapApply || []).push(function () { sync(false); });
      sync(false);
    });
  }

  // « ✍️ Écrire … » sous un champ qui le DÉCLARE (`Param.write_from`, 2026-11-08) : la description
  // (`source`), la durée (`duration`), le modèle (`model`) de CE rendu et le modèle de langage qui
  // écrit (`llm`, 2026-12-15 — le select du volet) partent à la route commune
  // (`common:write_lyrics`, la fonction de l'étape du pipeline) ; le texte rendu remplit le champ,
  // à relire et enregistrer comme une saisie. Un seul écouteur délégué par conteneur. L'appel passe
  // par les briques de `wama-app-base.js` (`csrfFetch`, `jsonOrExplain` : une page d'erreur se DIT).
  var WRITE_ENDPOINT = '/common/api/write-lyrics/';

  // La palette de mots-clés sous un champ qui la DÉCLARE (`Param.keywords`, 2026-11-24) : la brique
  // commune `WamaPromptChips`, chargée à la demande (le serveur dit son script et sa feuille),
  // ouverte — les cibles proposées se voient cochées d'office.
  function _bindKeywords(container) {
    if (!container || !container.querySelectorAll) return;
    container.querySelectorAll('.wama-prompt-keywords[data-keywords-for]').forEach(function (host) {
      if (host._wpKeywordsBound) return;
      host._wpKeywordsBound = true;
      var cfg = JSON.parse(host.getAttribute('data-keywords') || '{}');
      var field = container.querySelector('#' + CSS.escape(host.getAttribute('data-keywords-for')));
      if (!field) return;
      var App = global.WamaApp || {};
      if (cfg.style && App.loadStyle) App.loadStyle(cfg.style);
      var ready = global.WamaPromptChips ? Promise.resolve()
        : (cfg.script && App.loadScript
           ? App.loadScript(cfg.script, function () { return !!global.WamaPromptChips; })
           : Promise.reject(new Error('palette indisponible')));
      ready.then(function () {
        global.WamaPromptChips.init({ container: host, target: field, domain: cfg.domain || '',
                                      only: !!cfg.only, collapsed: false });
      }).catch(function (e) {
        console.warn('[WamaParams] palette de mots-clés non montée', e && e.message);
      });
    });
  }

  function _bindWriteFrom(container) {
    if (!container || container._wpWriteBound || !container.addEventListener) return;
    container._wpWriteBound = true;
    function valueOf(name) {
      if (!name) return '';
      var el = container.querySelector('[name="' + name + '"], [data-param="' + name + '"]');
      return el ? el.value : '';
    }
    container.addEventListener('click', function (e) {
      var btn = e.target && e.target.closest ? e.target.closest('.wama-write-from') : null;
      if (!btn || btn.disabled) return;
      var field = container.querySelector('#' + CSS.escape(btn.getAttribute('data-write-for')));
      var cfg = JSON.parse(btn.getAttribute('data-write-from') || '{}');
      if (!field) return;
      var App = global.WamaApp || {};
      var label = btn.innerHTML;
      btn.disabled = true;
      btn.innerHTML = '<i class="fas fa-spinner fa-spin me-1"></i>Écriture…';
      var opts = {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ app: cfg.app || '', target: cfg.target || '',
                               description: valueOf(cfg.source), duration: valueOf(cfg.duration),
                               model: valueOf(cfg.model), llm: valueOf(cfg.llm) })
      };
      var send = App.csrfFetch
        ? App.csrfFetch(WRITE_ENDPOINT, App.csrfToken ? App.csrfToken() : '', opts)
        : global.fetch(WRITE_ENDPOINT, opts);
      send.then(App.jsonOrExplain || function (r) { return r.json(); }).then(function (res) {
        if (res && res.lyrics) {
          field.value = res.lyrics;
          field.dispatchEvent(new Event('input', { bubbles: true }));
          field.dispatchEvent(new Event('change', { bubbles: true }));
        } else if (App.toast) {
          App.toast((res && res.error) || 'Paroles non écrites.', 'warning');
        }
      }).catch(function (err) {
        if (App.toast) App.toast('Paroles non écrites : ' + ((err && err.message) || 'le serveur ne répond pas.'), 'warning');
      }).then(function () { btn.disabled = false; btn.innerHTML = label; });
    });
  }

  // Visibilité conditionnelle (show_if) : un toggle pilote l'affichage d'autres champs.
  function _bindConditional(container) {
    // Valeur courante d'un champ par nom (toggle/select/radio/text), DANS ce conteneur.
    function valByName(name) {
      let val;
      container.querySelectorAll('[name],[data-param]').forEach(function (el) {
        const n = el.getAttribute('name') || el.getAttribute('data-param');
        if (n !== name) return;
        if (el.type === 'checkbox') val = el.checked;
        else if (el.type === 'radio') { if (el.checked) val = el.value; }
        // Un choix à plusieurs valeurs : sa LISTE, dont une condition demande « l'une de »
        // (`_valueMeets`, comme son jumeau serveur `condition_met`).
        else if (_isSeveral(el)) val = severalList(el.value) || el.value;
        else if (el.getAttribute('data-any-of')) val = el.value.split('|').filter(Boolean);
        else val = el.value;
      });
      return val;
    }
    // show_if : string « <champ> » (truthy) OU JSON {field, in:[…] | equals:… | not_equals:… }
    // OU {any: [conditions]} — l'une d'elles (2026-10-28 : la qualité de sortie, sous un format
    // choisi OU la résolution d'origine gardée) — OU {all: [conditions]} / {not: condition}
    // (2026-11-06, `conditionMet`).
    // Jumeau serveur : `param_schema._show_if_met` — même vocabulaire, les deux changent ensemble.
    function parseCond(raw) {
      if (!raw) return null;
      try { const o = JSON.parse(raw); if (o && typeof o === 'object') return o; } catch (e) {}
      return { field: raw };   // legacy : nom de champ, condition = truthy
    }
    function met(cond) { return conditionMet(cond, valByName); }
    // Le champ d'une condition est-il RENDU dans ce conteneur ? (même parcours que `valByName`)
    function rendered(name) {
      let found = false;
      container.querySelectorAll('[name],[data-param]').forEach(function (el) {
        if ((el.getAttribute('name') || el.getAttribute('data-param')) === name) found = true;
      });
      return found;
    }
    // Une condition se JUGE si son champ est rendu ici ; sinon elle laisse le réglage visible.
    // Un `any` est satisfait par l'une de ses branches — une branche non jugeable compte comme
    // satisfaite, par la même règle (on ne cache jamais sur une absence d'information).
    function judged(cond) {
      if (typeof cond === 'string') cond = { field: cond };
      if (cond.any) return cond.any.some(judged);
      if (cond.all) return cond.all.every(judged);
      // Sous un `not`, une condition qui ne se juge pas ici reste NON jugée : le réglage reste
      // visible — retourner une absence d'information la changerait en refus.
      if ('not' in cond) return !conditionFields(cond.not).every(rendered) || !met(cond.not);
      return !rendered(cond.field) || met(cond);
    }
    function apply() {
      container.querySelectorAll('[data-show-if]').forEach(function (row) {
        const cond = parseCond(row.getAttribute('data-show-if'));
        // Une condition dont le champ n'est PAS rendu ici ne se juge pas : le réglage reste
        // visible (2026-10-21, décision de Fabien — la règle de `cap_from` : on ne cache jamais
        // sur une absence d'information). Vécu : la voix de l'avatarizer, au volet, dépend du
        // texte de la card de dépôt, qui n'est pas dans le volet. Le jumeau serveur
        // (`_show_if_met`) juge des VALEURS, pas un rendu : il n'a rien à changer.
        row.style.display = (cond && judged(cond)) ? '' : 'none';
      });
      // Les réglages SANS OBJET pour la card que montre ce conteneur (2026-11-17, Fabien : une
      // piste séparée ne propose plus séparation ni refusion) : le serveur les nomme
      // (`process_pipeline.inapplicable_settings` → `data-inapplicable` de la card), la ⚙ et le
      // volet les posent sur leur conteneur (`setInapplicable`). Retirés, pas grisés : ils n'ont
      // pas d'objet ici, quel que soit le reste.
      // Un volet passe d'une card à l'autre : ce qu'il avait retiré pour la précédente revient (le
      // marqueur `data-wp-idle` dit ce que CETTE règle a retiré, rien d'autre n'est touché).
      const idle = (container.getAttribute && container.getAttribute('data-inapplicable') || '')
        .split(/\s+/).filter(Boolean);
      container.querySelectorAll('[data-param-row]').forEach(function (row) {
        if (!row.getAttribute || !row.style) return;
        if (idle.indexOf(row.getAttribute('data-param-row')) >= 0) {
          row.style.display = 'none';
          row.setAttribute('data-wp-idle', '1');
        } else if (row.hasAttribute && row.hasAttribute('data-wp-idle')) {
          row.removeAttribute('data-wp-idle');
          if (!row.hasAttribute('data-show-if')) row.style.display = '';
        }
      });
      // Un groupe dont TOUS les réglages sont cachés par leur condition se cache aussi (2026-10-22) :
      // sinon un « Avancé » replié s'ouvrait sur un corps vide (la qualité JPEG du converter, sous
      // un format qui n'est pas une image). Sa propre condition, jugée plus haut, prime.
      container.querySelectorAll('[data-group]').forEach(function (group) {
        if (!group.querySelectorAll || !group.style) return;
        if (group.getAttribute('data-show-if') && group.style.display === 'none') return;
        const rows = group.querySelectorAll('[data-param-row]');
        const shown = Array.prototype.some.call(rows, function (r) { return r.style.display !== 'none'; });
        group.style.display = (rows.length && !shown) ? 'none' : '';
      });
      _greyUnserved(container);
    }
    apply();
    // Un seul écouteur délégué, lié UNE fois par conteneur (apply re-interroge le DOM vivant →
    // reste correct après un re-render). Évite l'accumulation d'écouteurs au re-render.
    if (!container._wpCondBound) {
      container._wpCondBound = true;
      container.addEventListener('change', function () { apply(); });
      container.addEventListener('input', function () { apply(); });
    }
  }

  // Les réglages que l'élément montré ne SERT pas (`Param.applies_if`, 2026-12-04, Fabien : « on ne le
  // cache pas, on le désactive simplement ») : `data-unserved` = {nom: raison}, calculé au serveur. Grisé,
  // raison dite — l'idiome de `cap_from` « reads » ; la valeur reste celle de l'utilisateur, `read()`
  // l'envoie toujours. L'élément suivant, qui le sert, le retrouve.
  function _greyUnserved(container) {
    const raw = container.getAttribute && container.getAttribute('data-unserved');
    const reasons = raw ? JSON.parse(raw) : {};
    container.querySelectorAll('[data-param-row]').forEach(function (row) {
      if (!row.querySelectorAll || !row.classList) return;
      const why = reasons[row.getAttribute('data-param-row')] || '';
      let note = row.querySelector('.wama-param-unserved');
      if (!why && !note) return;                       // rien à griser ni à rendre
      if (why && !note) {
        note = document.createElement('div');
        note.className = 'wama-cap-note wama-param-unserved small mt-1';
        row.appendChild(note);
      }
      row.classList.toggle('opacity-50', !!why);
      row.querySelectorAll('input, select, textarea').forEach(function (el) {
        el.disabled = !!why;
        el.title = why;
      });
      if (why) note.textContent = why;
      else note.remove();
    });
  }

  /** Pose sur `container` les réglages non servis (`raw` : le JSON de `data-unserved`, '' pour aucun). */
  function setUnserved(container, raw) {
    if (!container || !container.setAttribute) return;
    if (raw) container.setAttribute('data-unserved', raw);
    else container.removeAttribute('data-unserved');
    _greyUnserved(container);
  }

  // Les réglages SANS OBJET pour une card (2026-11-17) : lus sur la card (`data-inapplicable` de son
  // ⚙, `card_gear`), posés sur le conteneur qui la montre — sa ⚙, le volet quand elle y est
  // choisie —, puis la visibilité rejugée (`_bindConditional`). Sans card (le volet sur le dépôt,
  // le lot) : rien n'est retiré.
  function setInapplicable(container, card) {
    if (!container || !container.setAttribute) return;
    let names = '', unserved = '';
    if (card && card.querySelectorAll) {
      const gear = Array.prototype.find.call(
        card.querySelectorAll('.settings-btn, [data-action="settings"]'),
        function (b) { return !(b.dataset && b.dataset.process); });
      names = (gear && gear.dataset.inapplicable) || (card.dataset && card.dataset.inapplicable) || '';
      unserved = (gear && gear.dataset.unserved) || (card.dataset && card.dataset.unserved) || '';
    }
    setUnserved(container, unserved);
    if (names) container.setAttribute('data-inapplicable', names);
    else container.removeAttribute('data-inapplicable');
    _bindConditional(container);
  }

  function _fieldValue(el) {
    // Un interrupteur qu'impose le modèle choisi ou une autre étape (`_bindProcessNeeds`,
    // `required_by`, `required_by_steps`) est coché
    // pour l'œil : c'est la valeur de l'UTILISATEUR qui part — le serveur impose de lui-même.
    if (el.type === 'checkbox') {
      // Un interrupteur qui tient ses DEUX états (`_bindBoth`) : la liste, que le serveur relit.
      if (el._wpBoth) return BOTH_VALUE;
      return el._wpUserChecked !== undefined ? el._wpUserChecked : el.checked;
    }
    return el.value;
  }

  function read(container) {
    const out = {};
    if (!container) return out;
    // radios : une seule valeur par nom ; on prend la cochée.
    container.querySelectorAll('[name],[data-param]').forEach(function (el) {
      if (el.dataset && el.dataset.unset) return;   // tenu : affiché, jamais posté (`holdField`)
      if (el.dataset && el.dataset.carried) return; // porté pour une condition (`scopedSchema`)
      if (unstated(el)) return;                     // sa liste n'est pas là, sa valeur est inconnue
      const n = el.getAttribute('name') || el.getAttribute('data-param');
      if (el.type === 'radio') { if (el.checked) out[n] = el.value; }
      else out[n] = _fieldValue(el);
    });
    // Les lignes dont les valeurs PROPRES des filles sont remplacées aussi (`bindBatchOwn`) : un
    // champ de plus, sa liste jointe par des virgules — il voyage dans le FormData de chaque app
    // comme dans un JSON, et le serveur la relit (`make_batch_views._gesture`).
    const replaced = [];
    if (container.querySelectorAll) {
      container.querySelectorAll('[data-replace-own="1"]').forEach(function (row) {
        const name = row.getAttribute('data-param-row');
        if (name) replaced.push(name);
      });
    }
    if (replaced.length) out[REPLACE_OWN] = replaced.join(',');
    return out;
  }

  function apply(container, values) {
    if (!container || !values) return;
    container.querySelectorAll('[name],[data-param]').forEach(function (el) {
      const n = el.getAttribute('name') || el.getAttribute('data-param');
      if (!(n in values)) return;
      releaseField(el);        // posé par un geste (profil, ↺ Par défaut) : il repart au prochain envoi
      const v = values[n];
      const on = (v === true || v === 'true' || v === 1 || v === '1');
      if (el.type === 'checkbox') {
        // « Avec et sans » (`_bindBoth`) : la seconde case suit la valeur posée.
        if (el._wpBothBox) { el._wpBoth = holdsBoth(v); el._wpBothBox.checked = el._wpBoth; }
        _showSwitch(el, on || holdsBoth(v));                           // imposé : la valeur gardée
      }
      else if (el.type === 'radio') el.checked = (String(el.value) === String(v));
      else {
        const text = choiceText(el, v);
        holdValue(el, text);
        el.value = text;
      }
    });
    // Re-sync l'affichage des sliders (range) : un set programmatique ne déclenche pas l'oninput.
    container.querySelectorAll('.wama-range').forEach(function (r) {
      const inp = r.querySelector('input[type="range"]');
      const span = r.querySelector('.wama-range-val');
      if (inp && span) span.textContent = inp.value;
    });
    // Le nom montré d'un média désigné suit sa valeur (champ caché posé ci-dessus).
    container.querySelectorAll('[data-media-pick]').forEach(function (btn) {
      const field = document.getElementById(btn.getAttribute('data-media-pick'));
      const name = btn.querySelector('.wama-media-pick-name');
      if (field && name) name.textContent = _mediaShown(field.value) || 'Choisir dans la médiathèque…';
    });
    _syncIntentSliders(container);   // curseur d'intention : hidden → position + tricolore
    // Ce que pose le curseur, REDIT sur les valeurs posées (une card inspectée) — sans rien écrire.
    container.querySelectorAll('.wama-intent-slider').forEach(function (s) {
      if (s._wpTellEffect && !s._wpWriting) s._wpTellEffect(false, false);
    });
    _syncTemperature(container);     // température : champ caché → case, position, libellé
    _syncMultiselect(container);     // multi-sélection : champ caché → cases, étiquettes
    container.querySelectorAll('[data-several-for]').forEach(function (box) {
      if (box._wpPaint) box._wpPaint();   // plusieurs valeurs : select → cases, étiquettes
    });
    // Un seul moyen, re-jugé sur la valeur posée (un `set` programmatique n'émet pas `change`).
    container.querySelectorAll('select').forEach(_judgeSole);
    _bindConditional(container);
    // Bornes par capacité du modèle (`cap_from`) : rejouées sur les valeurs qu'on vient de poser.
    (container._wpCapApply || []).forEach(function (replay) { replay(); });
  }

  // ── Coquille de modale « Paramètres » GÉNÉRÉE (brique commune) ────────────────────────────
  // Extrait du pattern DÉJÀ automatisé d'enhancer/reader (createSettingsModal) — cf.
  // UI_MECHANISMS_CONSOLIDATION §5/§9 (P1) : coquille (wrapper/header/body/footer) + CHAMPS
  // rendus par render() depuis le schéma params.py, en une seule source. Le câblage des
  // boutons reste à l'appelant (délégation par classes/data-*, inchangée par app).
  //
  //   WamaParams.renderSettingsModal({
  //     id,        // suffixe unique — modale par-item (enhancer) ou nom fixe (modale partagée)
  //     title,     // texte du header (échappé ici)
  //     titleIcon, // classe FA optionnelle (ex. 'fa-gear')
  //     schema, values,      // → render(host, schema, {context, values})
  //     context,   // contexte de rendu du schéma — défaut 'item' ; 'batch' pour la modale
  //                // de LOT (mêmes briques, seuls les params déclarant 'batch' se rendent)
  //     formClass, formData, // <form> : classe + data-* (délégation existante des apps)
  //     buttons,   // [{label, className, icon?, data?}] — défaut : Annuler + Enregistrer
  //   }) → { modal, host, form }   (remplace la modale existante de même id ; `settingsModal`
  //                                 la retire de la page à la fermeture)
  function renderSettingsModal(cfg) {
    cfg = cfg || {};
    const esc = function (s) {
      return String(s == null ? '' : s).replace(/[&<>"']/g, function (m) {
        return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m];
      });
    };
    const modalId = 'settingsModal' + (cfg.id != null ? cfg.id : '');
    const old = document.getElementById(modalId);
    if (old) old.remove();

    const buttons = cfg.buttons || [
      { label: 'Annuler', className: 'btn btn-secondary', data: { 'bs-dismiss': 'modal' } },
      { label: 'Enregistrer', className: 'btn btn-primary save-settings-btn' },
    ];
    const btnHtml = buttons.map(function (b) {
      const data = Object.keys(b.data || {}).map(function (k) {
        return ' data-' + k + '="' + esc(b.data[k]) + '"';
      }).join('');
      const icon = b.icon ? '<i class="fas ' + esc(b.icon) + '"></i> ' : '';
      return '<button type="button" class="' + esc(b.className || 'btn btn-secondary') + '"' +
             data + '>' + icon + esc(b.label) + '</button>';
    }).join('\n            ');

    const modal = document.createElement('div');
    modal.className = 'modal fade';
    modal.id = modalId;
    modal.setAttribute('tabindex', '-1');
    modal.innerHTML =
      '<div class="modal-dialog modal-dialog-centered">' +
      '  <div class="modal-content bg-body text-body-emphasis border-secondary">' +
      '    <div class="modal-header border-secondary">' +
      '      <h5 class="modal-title">' +
      (cfg.titleIcon ? '<i class="fas ' + esc(cfg.titleIcon) + ' me-2"></i>' : '') +
      esc(cfg.title || 'Paramètres') + '</h5>' +
      '      <button type="button" class="btn-close" data-bs-dismiss="modal"></button>' +
      '    </div>' +
      '    <div class="modal-body">' +
      '      <form class="' + esc(cfg.formClass || '') + '">' +
      '        <div class="wama-params wama-modal-fields"></div>' +
      '      </form>' +
      '    </div>' +
      '    <div class="modal-footer border-secondary">' +
      '      ' + btnHtml +
      '    </div>' +
      '  </div>' +
      '</div>';
    document.body.appendChild(modal);

    const form = modal.querySelector('form');
    Object.keys(cfg.formData || {}).forEach(function (k) {
      form.setAttribute('data-' + k, cfg.formData[k]);
    });
    const host = modal.querySelector('.wama-modal-fields');
    if (cfg.schema) render(host, cfg.schema, { context: cfg.context || 'item', values: cfg.values || {},
                                               groups: cfg.groups, optionsResolver: cfg.optionsResolver,
                                               processFocus: cfg.processFocus });
    return { modal: modal, host: host, form: form };
  }

  // ── Modale de réglages d'item : ORCHESTRATION commune ──────────────────────
  // `renderSettingsModal` ne fait que le MARKUP. Le cycle complet (charger les valeurs →
  // rendre → greffer le pied → afficher → lire → enregistrer → enchaîner) était recopié
  // par app (anonymizer, puis imager) : mêmes fonctions, mêmes noms, même ordre. Il vit
  // ici, les spécificités restent des HOOKS déclarés par l'app.
  //
  // cfg = {
  //   id, title, titleIcon, schema, groups, formClass,   // → renderSettingsModal
  //   fetchUrl,            // GET → JSON des valeurs (sinon passer `values`)
  //   values,              // valeurs déjà connues (alternative à fetchUrl)
  //   saveUrl, csrf,       // POST FormData
  //   footerTplId,         // <template> du pied commun (_settings_modal_footer.html)
  //   idField,             // nom du champ id à poster (défaut : aucun)
  //   decorate(host, data, ctx),   // zones d'app HORS schéma (prompt, présets, aperçus…)
  //   collect(fd, host, data, restart),  // champs d'app à ajouter au POST — `restart` est
  //                                      // fourni car certaines apps le postent (anonymizer)
  //                                      // au lieu d'enchaîner un second appel (imager)
  //   onSaved(id, restart, resp),  // suite (rafraîchir la card, relancer…)
  //   errorOf(resp),               // extraction du message d'erreur (défaut : resp.error)
  // }
  // ── PORTÉE d'une modale : les réglages d'UN process (P5, ROUTE §10.6 5.1 — 2026-10-03) ──
  // Le ⚙ d'une ligne de process (`_card_processes.html`) est le MÊME bouton que le ⚙ de la
  // card : l'app déclare un seul ouvreur, qui appelle `settingsModal` sans rien savoir du
  // process. La portée se pose donc JUSTE AVANT, pour le prochain appel (`queue-actions.js`
  // la lit sur `data-only`), et s'éteint seule si aucune modale ne la consomme à temps — un
  // ouvreur qui attend le réseau avant d'ouvrir a trois secondes, une modale ouverte plus tard
  // par un autre geste ne doit pas en hériter.
  let pendingScope = null;

  // `process` : la clé de l'étape dont c'est la ⚙ — la modale range ses réglages partagés sous
  // elle (`processSections`, `focus`).
  function scopeNextModal(names, label, process) {
    const kept = (names || []).filter(Boolean);
    pendingScope = kept.length ? { names: kept, label: label || '', process: process || '',
                                   until: Date.now() + 3000 } : null;
  }

  function takeScope() {
    const scope = pendingScope;
    pendingScope = null;
    return (scope && scope.until >= Date.now()) ? scope : null;
  }

  // Le schéma RÉDUIT aux réglages nommés — plus les porteurs `hidden` (ex. `media_type`), qui
  // conditionnent l'affichage des autres et ne se montrent pas, et le champ qui COMMANDE le
  // `show_if` d'un réglage retenu (2026-10-13) : sans lui la condition ne se juge pas, et le
  // réglage restait masqué — le type de résumé dans le ⚙ du process « Résumé », que
  // l'interrupteur du résumé commande. Les groupes sans champ restant sortent avec eux.
  // Pure (testée en V8, `tests_cap_from_js`).
  function scopedSchema(schema, names) {
    const wanted = {};
    (names || []).forEach(function (n) { wanted[n] = true; });
    const fields = conditionFields;
    let grew = true;
    while (grew) {                       // une commande peut avoir sa propre commande
      grew = false;
      (schema || []).forEach(function (p) {
        if (!wanted[p.name]) return;
        fields(p.show_if).forEach(function (field) {
          if (!wanted[field]) { wanted[field] = true; grew = true; }
        });
      });
    }
    // Un champ qui ne fait que COMMANDER une condition n'est pas un réglage de ce process : il est
    // PORTÉ, caché, à la valeur de la card — la condition se juge comme sur la ⚙ entière —, ni montré
    // ni posté (`carried`, 2026-12-20, Fabien : « les modales de réglage des sous-process ne sont
    // censées porter que les réglages relatifs au sous-process sélectionné. Celle du rendu comporte
    // tous les réglages » — la condition du curseur de qualité du composer nomme l'interrupteur et
    // le modèle de CHAQUE étape). Jumeau serveur : `param_schema.carried_names`.
    const own = {};
    (names || []).forEach(function (n) { own[n] = true; });
    return (schema || []).filter(function (p) { return p.type === 'hidden' || wanted[p.name]; })
      .map(function (p) {
        return (p.type === 'hidden' || own[p.name])
          ? p : Object.assign({}, p, { type: 'hidden', carried: true });
      });
  }

  function scopedGroups(groups, schema) {
    const used = {};
    (schema || []).forEach(function (p) { if (p.group) used[p.group] = true; });
    return (groups || []).filter(function (g) { return used[g.key || g.id || g.group || g.name]; });
  }

  // La configuration d'une modale SOUS PORTÉE — pure (testée en V8, `tests_cap_from_js`).
  function scopedConfig(cfg, scope) {
    if (!scope) return cfg;
    return Object.assign({}, cfg, {
      schema: scopedSchema(cfg.schema, scope.names),
      groups: scopedGroups(cfg.groups, scopedSchema(cfg.schema, scope.names)),
      title: (cfg.title || 'Paramètres') + (scope.label ? ' — ' + scope.label : ''),
      processFocus: scope.process || '',
      // Les zones d'app HORS schéma (prompt, classes à flouter, résolution…) ne sont pas
      // des réglages de CE process : une modale à portée ne rend que le schéma réduit.
      // `collect` reste appelé — il ne poste que ce qu'il trouve, et porte le drapeau de
      // relance de certaines apps.
      decorate: null,
    });
  }

  // Ce que la personne a CHANGÉ de `values` : un champ qui montre encore ce qu'il montrait (`shown`) ET ce que la card
  // tenait (`held`) ne part pas ; un menu retombé sur une autre valeur que celle de la card, si. Une page ouverte depuis un moment montre des valeurs qui ont pu changer ailleurs — sa version a suivi l'originale
  // (`fork_follow.py`), une card en collaboration : les renvoyer toutes les remettrait en son nom.
  function touched(values, shown, held) {
    const text = function (v) {
      const said = v == null ? '' : String(fieldText(v));       // « True », « ["a", "b"] », « 1.0 » d'un `data-*`
      try { return JSON.stringify(JSON.parse(/^(true|false)$/i.test(said) ? said.toLowerCase() : said)); } catch (e) { return said; }
    };
    const kept = {};
    Object.keys(values || {}).forEach(function (name) {
      const still = shown && held && name in shown && name in held
        && text(values[name]) === text(shown[name]) && text(values[name]) === text(held[name]);
      if (!still) kept[name] = values[name];
    });
    return kept;
  }

  function settingsModal(cfg) {
    cfg = scopedConfig(cfg || {}, takeScope());
    const toast = function (m, t) {
      if (global.WamaApp && WamaApp.toast) WamaApp.toast(m, t || 'info');
    };

    function graftFooter(modal) {
      const tpl = cfg.footerTplId && document.getElementById(cfg.footerTplId);
      if (!tpl || !tpl.content || !tpl.content.firstElementChild) return;
      const foot = tpl.content.firstElementChild.cloneNode(true);
      const old = modal.querySelector('.modal-footer');
      if (old) old.replaceWith(foot);
    }

    // « Garder la version actuelle » (2026-12-03) : au-dessus d'« Enregistrer et relancer », pour une card
    // qui a un résultat. Décochée : une relance le remplace, sauf choix explicite de l'utilisateur.
    function keepVersionChoice(modal, card) {
      const foot = modal.querySelector('.modal-footer');
      const coords = card && global.WamaShare && WamaShare.coordonnees(card);
      if (!foot || !foot.querySelector('.save-and-restart-btn') || !coords || !global.WamaCardVersions
          || String(card.dataset.status || '').toUpperCase() !== 'SUCCESS') return;
      const label = document.createElement('label');
      label.className = 'small d-flex align-items-center justify-content-end gap-2 px-3 py-2 wama-keep-version';
      label.title = 'Le résultat présent reste lisible dans le volet de la card, section « Versions »';
      label.innerHTML = '<input type="checkbox" class="form-check-input mt-0">'
        + '<span>Si je relance, garder la version actuelle</span>';
      label._coords = coords;
      foot.parentNode.insertBefore(label, foot);
    }

    // Enregistre — après avoir GARDÉ la version, quand la case le demande avant une relance. Une version
    // non gardée est dite par `keep` : on n'enregistre ni ne relance rien.
    function keepThenSave(modal, host, data, restart, shown) {
      const choice = restart && modal.querySelector('.wama-keep-version');
      const box = choice && choice.querySelector('input');
      if (!box || !box.checked) { doSave(modal, host, data, restart, shown); return; }
      // Le temps de la copie, un second clic garderait une seconde version.
      const button = modal.querySelector('.save-and-restart-btn');
      button.disabled = true;
      WamaCardVersions.keep(choice._coords).then(function () {
        box.checked = false;
        button.disabled = false;
        doSave(modal, host, data, restart, shown);
      }, function () { button.disabled = false; });
    }

    function build(data) {
      _regulated = cfg.id == null ? null : document.querySelector(cfg.context === 'batch'
        ? '.batch-group[data-batch-id="' + String(cfg.id) + '"] .wama-card.is-batch'
        : '.wama-card[data-id="' + String(cfg.id) + '"]:not(.is-batch)');
      const res = renderSettingsModal({
        id: cfg.id, title: cfg.title, titleIcon: cfg.titleIcon,
        schema: cfg.schema || [], groups: cfg.groups || [],
        values: data || {}, formClass: cfg.formClass, context: cfg.context,
        optionsResolver: cfg.optionsResolver, processFocus: cfg.processFocus,
      });
      _regulated = null;
      const modal = res.modal, host = res.host;
      let shown = null;                    // les réglages d'une card de la file : seuls ceux qu'on change partent
      modal.dataset.wamaItemId = cfg.id;
      graftFooter(modal);
      if (cfg.context !== 'batch' && cfg.id != null) {
        const card = document.querySelector('.wama-card[data-id="' + String(cfg.id) + '"]');
        const group = card && card.closest ? card.closest('.batch-group[data-batch-id]') : null;
        if (card) shown = read(host);
        // Depuis la ⚙ d'une étape (`processFocus`), le geste du lot se borne à ses réglages.
        if (group) batchAlignment(host, group, card, cfg.processFocus
          ? (cfg.schema || []).filter(function (p) { return p.type !== 'hidden'; })
              .map(function (p) { return p.name; })
          : null);
        setInapplicable(host, card);
        keepVersionChoice(modal, card);
      }
      if (typeof cfg.decorate === 'function') cfg.decorate(host, data || {}, res);

      // Délégation locale À LA MODALE (pas au document) : pas d'accumulation de
      // listeners quand la modale est rouverte sur un autre item.
      modal.addEventListener('click', function (e) {
        const save = e.target.closest('.save-settings-btn');
        const restart = e.target.closest('.save-and-restart-btn');
        if (save || restart) keepThenSave(modal, host, data || {}, !!restart, shown);
      });

      // Fermée, la modale QUITTE la page (2026-10-21, card 1532 de l'avatarizer). Ses champs
      // portent les ids du schéma (`dom_id`), les mêmes d'une card à l'autre : la modale d'une
      // card ouverte avant restait cachée dans le DOM, et tout ce qui résout un champ par
      // `getElementById` (sources d'options, WamaModelCaps, WamaInputMatch) visait SES champs.
      // Mesuré : le ⚙ d'une seconde card s'ouvrait sur un select de modèle TTS VIDE jusqu'au F5.
      // `renderSettingsModal` ne retirait que la modale de même id. Précédent : `WamaApp.confirm`.
      const bs = new bootstrap.Modal(modal);
      modal.addEventListener('hidden.bs.modal', function () {
        bs.dispose();
        modal.remove();
      });
      bs.show();
      return res;
    }

    function doSave(modal, host, data, restart, shown) {
      const fd = new FormData();
      const all = read(host), vals = touched(all, shown, data);
      Object.keys(vals).forEach(function (k) { fd.append(k, vals[k]); });
      if (cfg.idField) fd.append(cfg.idField, cfg.id);
      if (cfg.csrf) fd.append('csrfmiddlewaretoken', cfg.csrf);
      // Un prompt à DEUX ÉTATS (`WamaPromptEnrich`, le mien / le traité) poste son état sous
      // `<nom>_state` : le serveur choisit le champ qu'il écrit (`app_metadata.apply_prompt_state`).
      // Commun depuis le 2026-11-24 — l'imager et le composer le postaient à la main dans leur
      // `collect` (`prompt_state`, même nom), copies retirées. L'état se lit au CONTRÔLEUR
      // (`snapshot`) : l'attribut n'est posé qu'au rendu, pas à la frappe.
      host.querySelectorAll('textarea[data-prompt-state][name]').forEach(function (t) {
        const ctrl = global.WamaPromptEnrich && WamaPromptEnrich.get(t);
        // Une card de la file : ni touché ni changé d'état, il ne part pas, comme un autre réglage (`touched`).
        if (shown && ctrl && ctrl.changed && !ctrl.changed()) { fd.delete(t.name); return; }
        fd.set(t.name + '_state', ctrl ? ctrl.snapshot().state : t.dataset.promptState);
        // L'état ne s'applique qu'avec son texte : revenir au sien, inchangé, vide l'enrichi.
        if (t.name in all) fd.set(t.name, all[t.name]);
      });
      if (typeof cfg.collect === 'function') cfg.collect(fd, host, data, restart);

      const send = (global.WamaApp && WamaApp.csrfFetch)
        ? WamaApp.csrfFetch(cfg.saveUrl, cfg.csrf, { method: 'POST', body: fd })
        : fetch(cfg.saveUrl, { method: 'POST', body: fd });

      return send
        .then(function (r) {
          return r.json().catch(function () { return {}; }).then(function (resp) {
            // Un refus sans motif lisible (page d'erreur) reste un refus : il s'annonçait « enregistré ».
            return (r.ok || (resp && resp.error)) ? resp : { error: 'Enregistrement refusé (' + r.status + ')' };
          });
        })
        .then(function (resp) {
          const err = resp.error || (typeof cfg.errorOf === 'function' ? cfg.errorOf(resp) : '');
          if (err) { toast(err, 'error'); return; }
          const inst = bootstrap.Modal.getInstance(modal);
          if (inst) inst.hide();
          toast('Paramètres enregistrés', 'success');
          if (typeof cfg.onSaved === 'function') cfg.onSaved(cfg.id, restart, resp);
        })
        .catch(function () { toast("Erreur réseau à l'enregistrement", 'error'); });
    }

    if (cfg.values) return Promise.resolve(build(cfg.values));
    return fetch(cfg.fetchUrl)
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .then(build)
      .catch(function () { toast('Impossible de charger les paramètres', 'error'); });
  }

  // ── ⚙ de LOT — le même cycle, une fois pour toutes les apps (2026-12-04) ─────────────────────
  // Pré-remplie par ce que les filles PARTAGENT, elle ne poste que ce qu'on y change (`fillFromBatch`).
  // Un refus du serveur se dit et laisse la modale ouverte : quatre apps l'avalaient dans leur propre
  // enregistrement, puis lançaient le lot avec les anciens réglages.
  // cfg : { batchId, schema, groups, values, saveUrl, startUrl, csrf, footerTplId, optionsResolver, decorate } —
  // `values` : ce que la card mère dit du lot (sa nature), par-dessus ce que ses filles partagent.
  function batchSettingsModal(cfg) {
    const schema = cfg.schema || [];
    const group = document.querySelector('.batch-group[data-batch-id="' + cfg.batchId + '"]');
    const names = schema.map(function (p) { return p.name; });
    return settingsModal({
      id: 'Batch' + cfg.batchId,
      title: 'Paramètres du lot #' + cfg.batchId,
      titleIcon: 'fa-layer-group',
      schema: schema,
      groups: cfg.groups,
      context: 'batch',
      values: Object.assign((group && global.WamaInspector) ? WamaInspector.sharedGearValues(group, names) : {},
                            cfg.values || {}),
      footerTplId: cfg.footerTplId,
      saveUrl: cfg.saveUrl,
      csrf: cfg.csrf,
      optionsResolver: cfg.optionsResolver,
      decorate: function (host, data, res) {
        const note = document.createElement('p');
        note.className = 'small text-body-secondary mb-2';
        note.textContent = "Appliqués à tous les éléments du lot, sauf ceux en cours.";
        host.prepend(note);
        fillFromBatch(host, group, schema);
        if (typeof cfg.decorate === 'function') cfg.decorate(host, data, res);
      },
      onSaved: function (_id, restart) {
        if (!restart || !cfg.startUrl) { location.reload(); return; }
        fetch(cfg.startUrl, { method: 'POST', headers: { 'X-CSRFToken': cfg.csrf } })
          .then(function (r) {
            if (r.ok) { location.reload(); return; }
            return r.json().catch(function () { return {}; }).then(function (d) {
              global.WamaApp.toast('Réglages enregistrés, lot non lancé : ' + (d.error || r.status), 'error');
            });
          })
          .catch(function () { global.WamaApp.toast('Réglages enregistrés, lot non lancé (réseau)', 'error'); });
      },
    });
  }

  // ── « ↺ Par défaut » : remet le FORMULAIRE aux défauts du schéma — la moitié CLIENTE
  // du modèle ÉVÉNEMENTIEL (Fabien, 02/09, ROADMAP §23.2quater : reset/preset/profil sont
  // des GESTES qui écrasent, le dernier geste gagne). Délibérément SANS réseau : le reset
  // remplit le formulaire, l'utilisateur VOIT l'effet réel avant d'Enregistrer (qui écrit).
  // Champs sans default : remis au NEUTRE de leur type ('' / décoché) — un reset partiel
  // qui laisserait les autres champs en l'état ne serait pas « tout remettre à plat ».
  function applyDefaults(host, schema, context) {
    const ctx = context || 'item';
    const vals = {};
    (schema || []).forEach(function (p) {
      if (p.contexts && p.contexts.indexOf(ctx) === -1) return;
      if (p.type === 'hidden') return;              // les porteurs (media_type) ne se resettent pas
      vals[p.name] = (p.default !== undefined && p.default !== null) ? p.default
                   : (p.type === 'toggle' ? false : '');
    });
    apply(host, vals);
    return vals;
  }

  global.WamaParams = { render: render, read: read, touched: touched, apply: apply, placeInterval: placeInterval, placeBoxSvg: placeBoxSvg,
                        applyDefaults: applyDefaults,
                        fillFromBatch: fillFromBatch, holdBatchDivergences: holdBatchDivergences,
                        releaseFields: releaseFields,
                        // La règle `cap_from` elle-même (bornes, zones, champ imposé) — exposée
                        // pour que sa garde (`tests_cap_from_js`, V8) l'exerce sans navigateur.
                        applyCapFrom: _applyCap,
                        // Un choix à PLUSIEURS valeurs (`Param.several`) : sa règle, pure, pour
                        // sa garde V8 (`tests_cap_from_js`) — lire, choisir, écrire, borner.
                        holdsBoth: holdsBoth, switchShown: switchShown,
                        severalState: severalState, severalValue: severalValue,
                        severalPick: severalPick, severalNote: severalNote, severalCaps: severalCaps,
                        // …et son CÂBLAGE (champ modèle absent du rendu → dit ; valeurs posées
                        // par `apply` → borne rejouée), pour la même garde.
                        bindCapFrom: _bindCapFrom,
                        // La taille montrée par le choix de taille (`cap_from` de mode `sizes`).
                        sizeChoice: sizeChoice,
                        bindProcessNeeds: _bindProcessNeeds,
                        bindProcessSwitches: _bindProcessSwitches,
                        bindModelHelp: _bindModelHelp,
                        capBindings: _capBindings,
                        syncTemperature: _syncTemperature,
                        temperatureHint: _temperatureHint, topPPlaceholder: _topPPlaceholder,
                        // La visibilité `show_if` — exposée pour la garde de PARITÉ avec son
                        // jumeau serveur `param_schema._show_if_met` (`tests_cap_from_js`).
                        bindConditional: _bindConditional,
                        // Les réglages sans objet pour une card, retirés de sa ⚙ et du volet.
                        setInapplicable: setInapplicable, greyBatchUnserved: greyBatchUnserved,
                        // Libellé d'une valeur (`display_format`) — appelé par l'`oninput` du
                        // curseur rendu ; `proposedValue`/`bindDefaultFrom` : la règle de
                        // `default_from`, exposée pour sa garde V8.
                        valueLabel: valueLabel,
                        proposedValue: _proposedValue,
                        bindDefaultFrom: _bindDefaultFrom,
                        applyProposal: _applyProposal,
                        renderSettingsModal: renderSettingsModal,
                        settingsModal: settingsModal, batchSettingsModal: batchSettingsModal,
                        // Portée d'une modale au ⚙ d'un process (P5) : posée par la brique des
                        // actions, consommée par le prochain `settingsModal` ; `scopedSchema`
                        // est la règle pure, exposée pour sa garde V8.
                        scopeNextModal: scopeNextModal,
                        // Sections par process (2026-10-26) : la règle pure, pour sa garde V8.
                        processSections: processSections, conditionMet: conditionMet, conditionFields: conditionFields,
                        bindBatchOwn: bindBatchOwn, releaseBatchOwn: releaseBatchOwn,
                        batchAlignment: batchAlignment, ownLineText: ownLineText,
                        // Ce que pose un curseur (`effect_source`, 2026-11-25) : la note, pure.
                        effectText: effectText,
                        settingNeeds: settingNeeds,
                        scopedSchema: scopedSchema,
                        scopedConfig: scopedConfig,
                        takeModalScope: takeScope,
                        // Extension du vocabulaire de composants SANS toucher au moteur :
                        // un type absent du registry retombe sur le champ texte (jamais d'erreur).
                        registerRenderer: registerRenderer,
                        // Un `change` est-il une DÉCISION de l'utilisateur (geste, choix dans
                        // la médiathèque) ou un remplissage du moteur ? Pour qui enregistre.
                        isGesture: isGesture, gestureEvent: gestureEvent, tellChoice: tellChoice,
                        fieldText: fieldText, choiceText: choiceText,
                        choiceRank: choiceRank,
                        // Sources d'options adossées à une donnée de page (cf. PAGE_OPTION_SOURCES) —
                        // exposé pour qu'un optionsResolver (d'app ou GÉNÉRÉ) délègue au registre
                        // commun au lieu de réécrire la même résolution.
                        resolvePageOptions: resolvePageOptions,
                        // Exposé pour le VOLET (WamaInspector.initFromSchema) : un select de
                        // volet rendu serveur reçoit lui aussi ses options du catalogue
                        // (+ « auto » et sa prévision) — sans ça, seules les modales,
                        // rendues par render(), passaient par les sources d'options.
                        bindOptionSources: _bindOptionSources, afterOptions: afterOptions,
                        // Un menu sans sa liste : la valeur qu'on y pose tient, l'inconnue ne part pas.
                        holdValue: holdValue, unstated: unstated,
                        // La règle « un seul moyen » (jumeau de `param_schema.sole_means`) —
                        // exposée pour sa garde V8 (`tests_wama_params_options.SoleMeansTest`).
                        soleMeans: soleMeans, heldMeans: heldMeans,
                        // Le texte de la prévision « auto » (provenance comprise) — exposé pour
                        // sa garde V8 (`tests_auto_model.PreviewOriginTest`).
                        autoPreviewText: _autoPreviewText,
                        // La prévision d'un élément, calculée par l'app, rendue sous le select.
                        showItemAutoPreview: showItemAutoPreview,
                        // La note sous le select, telle que la réponse du domaine la pose — exposée
                        // pour sa garde V8 (`tests_auto_model.PreviewOriginTest`).
                        bindAutoPreview: _bindAutoPreview,
                        rendererTypes: function () { return Object.keys(RENDERERS); } };
})(window);
