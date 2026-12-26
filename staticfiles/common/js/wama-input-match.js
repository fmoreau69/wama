/**
 * WAMA — Appariement card d'entrée ↔ modèles (brique COMMUNE — INPUT_MODEL_MATCHING.md).
 *
 * Doctrine (validée Fabien 2026-07-03, état de l'art Suno/Kling/ComfyUI) :
 *   • ENTRÉE-D'ABORD : une entrée fournie (chip retirable ✕) DÉSACTIVE les modèles incompatibles
 *     — jamais cachés, toujours « grisé + raison » ; la ligne d'état explique la causalité et la
 *     réversibilité (« retirez la chip pour les retrouver »).
 *   • Complément MODÈLE→ENTRÉES : choisir un modèle met en évidence les slots qu'il attend
 *     (requis → lancement gaté avec raison ; optionnel → suggestion), sans jamais bloquer le choix.
 *
 * Déclaratif : `meta` vient du CATALOGUE (AIModel.capabilities.inputs_required/optional, ids
 * d'INPUT_TYPES) ; les libellés d'INPUT_TYPES ; les slots présents dans la card. Zéro hardcode/app.
 *
 * Usage :
 *   const m = WamaInputMatch.init({
 *     selectId: 'modelSelect',
 *     meta: { 'composer:musicgen-melody': { inputs_optional: ['work_audio'] }, … },
 *     inputLabels: { work_audio: 'Audio de travail' },
 *     slots: { work_audio: { inputId: 'melodyInput', zoneId: 'melodySlot' } },   // chipId facultatif
 *     statusId: 'inputMatchStatus',
 *     onState: (st) => WamaInputSlots.hold(generateBtn, st.launchable ? '' : st.reason),
 *   });
 *   m.refresh() après tout changement programmatique ; m.isLaunchable() avant lancement.
 *
 * Slots NON-fichier (2026-08-17, adoption synthesizer — voix de clonage choisie dans un
 * <select>) : un slot peut déclarer ses crochets — `isProvided(el)` (l'entrée est-elle
 * fournie ?), `describe(el)` (texte de la chip), `clear(el)` (geste ✕). Défauts = input
 * fichier (files.length / files[0].name / value=''). Déclaratif : zéro cas d'app ici.
 */
(function (global) {
  'use strict';

  // ── Le ✕ d'une chip : UN écouteur pour toute la page (2026-09-24) ─────────────────────
  // Chaque `init` posait le sien sur `document`. Tant que les surfaces étaient STATIQUES (un
  // init par page), c'était sans effet ; une modale GÉNÉRÉE à chaque ouverture (cycle commun
  // `WamaParams.settingsModal`, qui détruit et recrée la modale) en accumulait un par ouverture,
  // et les anciens, résolvant leurs slots PAR ID, visaient les champs de la NOUVELLE modale.
  // Chaque instance s'inscrit ici ; celle dont le select a quitté la page se retire d'elle-même.
  const instances = new Set();
  let clearBound = false;
  function bindClearOnce() {
    if (clearBound) return;
    clearBound = true;
    document.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-wim-clear]');
      if (!btn) return;
      instances.forEach((inst) => {
        if (!inst.select.isConnected) { instances.delete(inst); return; }
        inst.clear(btn.getAttribute('data-wim-clear'));
      });
    });
  }

  /* Une valeur de select demande-t-elle le TIRAGE ? `auto`, ou l'« auto » borné à une tâche
     (`auto:text-to-music`). Jumeau client de `common/utils/auto_model.is_auto` /
     `model_keys.AUTO_TASK_PREFIX` — la garde `tests_input_match_capability` confronte les deux. */
  const AUTO_TASK_PREFIX = 'auto:';
  function isAutoValue(v) {
    return v === 'auto' || (typeof v === 'string' && v.indexOf(AUTO_TASK_PREFIX) === 0);
  }

  function init(cfg) {
    cfg = cfg || {};
    const select = document.getElementById(cfg.selectId);
    if (!select) return null;
    const meta = cfg.meta || {};
    const labels = cfg.inputLabels || {};
    const slots = cfg.slots || {};
    const status = cfg.statusId ? document.getElementById(cfg.statusId) : null;

    // Un slot peut porter son propre libellé (slot de VALEUR, hors INPUT_TYPES : la langue) — un
    // texte, ou une fonction quand il dépend de la valeur (la voix choisie, 2026-10-28).
    const label = (id) => {
      const s = slots[id];
      const own = s && (typeof s.label === 'function'
        ? s.label(document.getElementById(s.inputId)) : s.label);
      return own || labels[id] || id;
    };
    const acceptsOf = (mid) => {
      const m = meta[mid] || {};
      return new Set([].concat(m.inputs_required || [], m.inputs_optional || []));
    };
    const requiredOf = (mid) => (meta[mid] || {}).inputs_required || [];
    // Une pièce jointe se RETIRE (✕) : une pastille déclarée (`chipId`), ou un input FICHIER — la
    // card v4 pose un ✕ sur chaque fichier de sa face « fichiers » (`wama-input-slots`). Une valeur
    // (la langue) se CHANGE. Avant le 2026-10-03, seul `chipId` comptait : un port de travail de la
    // card v4, sans pastille, faisait dire « changez-la » d'un fichier.
    const removable = (sid) => {
      const s = slots[sid];
      if (!s) return false;
      if (s.chipId) return true;
      const inp = document.getElementById(s.inputId);
      return !!(inp && inp.type === 'file');
    };

    // Capacités COMPLÈTES d'un modèle : `meta` (entrées, injectée par la vue) + le cache de
    // WamaModelCaps.init (`capsProvider`, le même catalogue que la direction modèle→choix).
    // Sans lui, `input_match_meta` ne porte que les entrées — jamais les langues.
    const capsProvider = typeof cfg.capsProvider === 'function' ? cfg.capsProvider : null;
    const capsOf = (mid) => Object.assign(
      {}, meta[mid] || {}, (capsProvider && (capsProvider() || {})[mid]) || {});
    // `capsReady` (2026-10-05, la promesse `ready` de WamaModelCaps) : tant que les capacités du
    // catalogue ne sont pas arrivées, un slot qui en JUGE (`accepts`) ne grise rien — il jugerait
    // sur du vide, et un modèle courant grisé fait basculer le select (cf. `refresh`). À
    // l'arrivée, l'appariement est REJOUÉ : la première passe n'était pas un verdict.
    let capsLoaded = !cfg.capsReady;

    // Un slot peut porter son PROPRE prédicat de compatibilité (`accepts(caps, el)`). C'est ce
    // qui fait entrer une VALEUR (la langue) dans l'appariement, là où le défaut ne sait juger
    // qu'un IDENTIFIANT d'entrée (membre de inputs_required ∪ inputs_optional). Mesuré le
    // 2026-09-12 : la langue n'était filtrée que modèle→langue (langFilter) ; choisir une
    // langue d'abord ne désactivait AUCUN modèle — la voix, elle, l'était dans les deux sens.
    function slotAccepts(sid, mid) {
      // « auto » n'est pas un moteur : c'est le TIRAGE, qui reçoit la contrainte au lancement
      // (`resolve_model_choice(requires=…)` — une voix clonée exige `supports_cloning`). Le
      // griser excluait « auto » et « ma voix » l'un l'autre (observé 13/09, décision Fabien).
      // L'« auto » d'un GROUPE (`auto:<tâche>`, composer) aussi (2026-10-05) : seul `auto` nu
      // était reconnu — sans incidence tant que ses slots étaient des FICHIERS (la vue lui
      // injecte l'union des entrées du groupe), faux pour un slot de VALEUR, lu sur le catalogue.
      if (isAutoValue(mid)) return true;
      const s = slots[sid] || {};
      if (typeof s.accepts === 'function') {
        if (!capsLoaded) return true;
        return !!s.accepts(capsOf(mid), document.getElementById(s.inputId));
      }
      return acceptsOf(mid).has(sid);
    }

    // ── Entrées fournies (état) ─────────────────────────────────────────────
    // Un input fichier est fourni par un fichier JOINT ou DÉSIGNÉ (médiathèque, arbre — pointé,
    // `WamaApp.designateInto`, 2026-09-28) : les deux se voient et s'appareillent pareil.
    const designationOf = (inp) =>
      (global.WamaApp && WamaApp.designationOf) ? WamaApp.designationOf(inp) : null;
    const hasValue = (s, inp) =>
      s.isProvided ? !!s.isProvided(inp)
                   : !!((inp.files && inp.files.length) || designationOf(inp));

    function provided() {
      const out = [];
      Object.keys(slots).forEach((sid) => {
        const inp = document.getElementById(slots[sid].inputId);
        if (inp && hasValue(slots[sid], inp)) out.push(sid);
      });
      return out;
    }

    // ── Chips (vignette retirable = l'annulation évidente) ─────────────────
    function renderChips() {
      Object.keys(slots).forEach((sid) => {
        const s = slots[sid];
        const chip = s.chipId ? document.getElementById(s.chipId) : null;
        const inp = document.getElementById(s.inputId);
        if (!chip || !inp) return;
        if (hasValue(s, inp)) {
          const name = s.describe ? String(s.describe(inp) || '')
                                  : (inp.files && inp.files.length ? inp.files[0].name
                                     : ((designationOf(inp) || {}).name || ''));
          chip.innerHTML =
            '<span class="badge bg-info text-dark d-inline-flex align-items-center gap-1">' +
            '<i class="fas fa-paperclip"></i> ' + name.replace(/[<>&]/g, '') +
            ' <button type="button" class="btn-close btn-sm ms-1" ' +
            'title="Retirer (réactive les modèles filtrés)" data-wim-clear="' + sid + '"></button></span>';
          chip.style.display = '';
        } else {
          chip.innerHTML = '';
          chip.style.display = 'none';
        }
      });
    }

    // ── Cœur : appliquer l'appariement dans les deux directions ────────────
    function refresh() {
      // Une instance dont le select a QUITTÉ la page (volet re-rendu, modale recréée) ne fait plus
      // rien (2026-10-21) : ses slots écoutent encore, et sa bascule réécrirait un select détaché
      // — dont le volet du Studio aurait enregistré la valeur périmée dans le graphe. `=== false` :
      // un select sans la propriété (faux DOM de test) reste jugé.
      if (select.isConnected === false) return { provided: [], launchable: true, reason: '' };
      const prov = provided();
      const causes = {};   // input_id -> nb de modèles désactivés
      Array.from(select.options).forEach((opt) => {
        if (!opt.value) return;
        const bad = prov.filter((i) => !slotAccepts(i, opt.value));
        // Le VERDICT SERVEUR (data-backend-missing, grisage automatique 02/09) PRIME et
        // se RESPECTE : cette passe réécrivait disabled/title à chaque change et effaçait
        // le grisage « backend absent » posé par le fill (mesuré au smoke). Deux sources
        // de grisage composent : la sienne est réversible (✕), celle du serveur ne se
        // lève que quand le backend existe — le verdict est relu à chaque service.
        const serveur = opt.dataset.backendMissing || '';
        opt.disabled = !!serveur || bad.length > 0;
        // Le geste de réactivation dépend du slot : une pièce jointe se RETIRE (✕), une valeur
        // (la langue, toujours choisie) se CHANGE.
        const geste = (ids) => ids.some(removable)
          ? 'retirez la pièce (✕) ou changez la valeur pour réactiver'
          : 'changez la valeur pour réactiver';
        opt.title = serveur || (bad.length
          ? 'Incompatible avec : ' + bad.map(label).join(', ') + ' — ' + geste(bad)
          : '');
        bad.forEach((i) => { causes[i] = (causes[i] || 0) + 1; });
      });
      // Groupes entièrement désactivés : grisés (pas cachés).
      Array.from(select.querySelectorAll('optgroup')).forEach((g) => {
        const all = Array.from(g.querySelectorAll('option'));
        g.classList.toggle('text-muted', all.length > 0 && all.every((o) => o.disabled));
      });
      // Si le modèle courant vient d'être désactivé → basculer sur le 1er compatible (visible).
      const cur = select.selectedOptions[0];
      if (cur && cur.disabled) {
        // Un modèle PRÉSENT d'abord (2026-12-26) : la bascule est automatique, un modèle à installer
        // se choisit par un geste, qui pose la question (`wama-model-install.js`).
        const usable = Array.from(select.options).filter((o) => o.value && !o.disabled);
        const first = usable.find((o) => !o.dataset.install) || usable[0];
        if (first) {
          select.value = first.value;
          // La bascule SUIT un geste (une entrée fournie a exclu le modèle) : elle se marque comme
          // telle (`WamaParams.isGesture`, 2026-10-21) — le Studio n'enregistre que les gestes, et
          // sans ce marquage son volet montrait le modèle basculé quand le nœud gardait l'exclu.
          const changed = new Event('change', { bubbles: true });
          changed.wamaGesture = true;
          select.dispatchEvent(changed);
        }
      }
      // Direction MODÈLE→ENTRÉES : mettre en évidence les slots attendus.
      let launchable = true, reason = '';
      const mid = select.value;
      const req = requiredOf(mid).filter((i) => prov.indexOf(i) === -1);
      const opt = ((meta[mid] || {}).inputs_optional || []).filter((i) => prov.indexOf(i) === -1);
      Object.keys(slots).forEach((sid) => {
        const zone = slots[sid].zoneId ? document.getElementById(slots[sid].zoneId) : null;
        if (zone) {
          zone.classList.toggle('wama-slot-required', req.indexOf(sid) !== -1);
          zone.classList.toggle('wama-slot-suggested', opt.indexOf(sid) !== -1);
        }
      });
      // Le GATE ne porte que sur les entrées que la card matérialise en SLOT : `provided()`
      // ne sait détecter qu'un input FICHIER, donc une entrée requise sans slot (ex. le
      // `prompt` déclaré au catalogue, saisi dans un textarea) ne pourrait JAMAIS être
      // satisfaite → bouton bloqué à vie (constat imager 06/08 : hunyuan requiert 'prompt',
      // le lancement restait impossible même prompt rempli). La ligne d'état, elle, continue
      // d'annoncer TOUTES les attentes du modèle — informer sans bloquer.
      const gating = req.filter((i) => slots[i]);
      if (gating.length) { launchable = false; reason = 'Ce modèle requiert : ' + gating.map(label).join(', '); }
      // Ligne d'état : causalité + réversibilité, ou attentes du modèle.
      if (status) {
        const parts = [];
        Object.keys(causes).forEach((i) => {
          const retour = removable(i) ? '✕ pour les retrouver' : 'changez-la pour les retrouver';
          parts.push(causes[i] + ' modèle(s) désactivé(s) par « ' + label(i) + ' » — ' + retour);
        });
        // Informatif : TOUTES les attentes du modèle (indépendant du gate ci-dessus).
        if (req.length) parts.push('⚠ Ce modèle requiert : ' + req.map(label).join(', '));
        else if (opt.length) parts.push('Ce modèle accepte : ' + opt.map(label).join(', '));
        status.textContent = parts.join(' · ');
        status.style.display = parts.length ? '' : 'none';
      }
      renderChips();
      if (cfg.onState) cfg.onState({ provided: prov, launchable: launchable, reason: reason });
      return { provided: prov, launchable: launchable, reason: reason };
    }

    // ── Écouteurs : slots (fourniture/retrait) + select (direction A) + chips ✕ ──
    Object.keys(slots).forEach((sid) => {
      const inp = document.getElementById(slots[sid].inputId);
      if (inp) inp.addEventListener('change', refresh);
    });
    select.addEventListener('change', refresh);
    // Options REMPLIES après coup (`options_source`, WamaParams émet `wama:options-filled`) : les
    // juger à nouveau — même règle que WamaModelCaps (2026-09-22). Sans ce rejeu, un select peuplé
    // du catalogue après l'init n'était apparié qu'au premier geste de l'utilisateur.
    select.addEventListener('wama:options-filled', refresh);
    instances.add({
      select: select,
      clear: (sid) => {
        const s = slots[sid];
        const inp = s && document.getElementById(s.inputId);
        if (inp) {
          if (s.clear) s.clear(inp);
          else {
            inp.value = '';
            if (global.WamaApp && WamaApp.clearDesignation) WamaApp.clearDesignation(inp);
          }
          refresh();
        }
      },
    });
    bindClearOnce();

    refresh();
    if (cfg.capsReady && typeof cfg.capsReady.then === 'function') {
      cfg.capsReady.then(() => { capsLoaded = true; if (select.isConnected) refresh(); },
                         () => { capsLoaded = true; });
    }
    return { refresh: refresh, isLaunchable: () => refresh().launchable, provided: provided };
  }

  /*
   * Slot VOIX prêt à l'emploi — direction voix → MODÈLE : une voix choisie DÉSACTIVE les moteurs
   * qui ne la disent pas (grisés avec raison, jamais cachés ; « auto » jamais — le tirage reçoit
   * la contrainte, `auto_model.narrow_by_voice`).
   *   • un enregistrement de la médiathèque (`ua_`, et `sa_` depuis le 2026-10-28) → les moteurs
   *     qui n'acceptent pas de voix de référence (entrée `reference_voice`, la règle d'avant) ;
   *   • une voix propre de moteur (2026-10-28) → les modèles qui ne la NOMMENT pas
   *     (`WamaModelCaps.voiceFits`, la règle du filtre de voix, lue dans l'autre sens).
   * Les prédicats sont ceux de `wama-model-caps.js`, définis UNE fois : ce slot vivait recopié
   * dans le synthesizer et l'avatarizer (isProvided/describe/clear, 12 lignes chacun).
   *
   *   slots: { reference_voice: WamaInputMatch.voiceSlot('voice_preset', { chipId, zoneId }) },
   *   capsProvider: modelCaps.caps     // requis pour les voix des moteurs (`capabilities.voices`)
   */
  function voiceSlot(inputId, opts) {
    opts = opts || {};
    const brick = function () {
      const mc = global.WamaModelCaps;
      if (!mc || typeof mc.isClonedVoice !== 'function') {
        // Pas de repli local : ce serait la 2ᵉ copie du prédicat qu'on vient de retirer.
        console.error('[wama-input-match] voiceSlot exige wama-model-caps.js (isClonedVoice)');
        return null;
      }
      return mc;
    };
    const chosen = function (el) { return (el && el.selectedOptions && el.selectedOptions[0]) || null; };
    const ownedByEngines = function (mc, el) { return mc.voiceModels(chosen(el)).length > 0; };
    return {
      inputId: inputId, chipId: opts.chipId, zoneId: opts.zoneId,
      label: function (el) {
        const o = chosen(el);
        return o ? 'Voix « ' + (o.dataset.capsLabel || o.textContent).trim() + ' »' : '';
      },
      isProvided: function (el) {
        const mc = brick();
        return !!mc && !!el && (mc.isReferenceVoice(el.value) || ownedByEngines(mc, el));
      },
      accepts: function (caps, el) {
        const mc = brick();
        if (!mc) return true;
        if (ownedByEngines(mc, el)) return mc.voiceFits(caps, chosen(el)) !== false;
        const entries = [].concat(caps.inputs_required || [], caps.inputs_optional || []);
        return entries.indexOf('reference_voice') !== -1;
      },
      describe: function (el) {
        const o = chosen(el);
        return o ? (o.dataset.capsLabel || o.textContent).trim() : 'voix';
      },
      clear: function (el) {
        el.value = opts.reset || 'default';
        el.dispatchEvent(new Event('change', { bubbles: true }));
      },
    };
  }

  /*
   * Slot LANGUE — la direction qui MANQUAIT. Mesuré le 2026-09-12 : la langue n'était filtrée
   * que modèle → langue (langFilter) ; choisir une langue d'abord ne désactivait aucun
   * modèle, alors que la voix l'était dans les deux sens. Cadre Fabien : « la langue et les
   * voix doivent être à double sens aussi ».
   *
   * Même fait canonique et mêmes trois états que langFilter (`capabilities.languages` +
   * `fallback_languages`) : gérée → compatible ; en repli → compatible (le ⚠ reste sur le
   * select de langue, côté langFilter) ; inconnue du moteur → INCOMPATIBLE, grisé avec raison.
   * `languages` vide/absent ou `*` ⇒ aucune restriction affirmée (catalogue muet ≠ rien).
   * Sans chip : une langue est TOUJOURS choisie, un ✕ n'aurait pas de sens — on réactive en
   * changeant de langue. Requiert `capsProvider` : `input_match_meta` ne porte que les entrées.
   *
   *   slots: { language: WamaInputMatch.langSlot('language') }, capsProvider: modelCaps.caps
   */
  function langSlot(inputId, opts) {
    opts = opts || {};
    return {
      inputId: inputId,
      label: opts.label || 'Langue',
      isProvided: function (el) { return !!(el && el.value); },
      describe: function (el) {
        const o = el && el.selectedOptions && el.selectedOptions[0];
        return o ? o.textContent.trim() : (el ? el.value : '');
      },
      accepts: function (caps, el) {
        const v = el ? el.value : '';
        const langs = Array.isArray(caps.languages) ? caps.languages : [];
        if (!v || !langs.length || langs.indexOf('*') !== -1) return true;
        if (langs.indexOf(v) !== -1) return true;
        return (caps.fallback_languages || []).indexOf(v) !== -1;
      },
    };
  }

  /*
   * Slot CAPACITÉ — une VALEUR de réglage qui exige une capacité du MODÈLE (2026-10-05).
   * Déclencheur : le réglage « Voix » du composer. « Chanson » demande un modèle qui CHANTE
   * (`supports_vocals`) ; jusque-là la console le disait au lancement, le sélecteur ne grisait
   * rien. Même forme que `langSlot` (une valeur, un prédicat `accepts` sur les capacités du
   * catalogue lues par `capsProvider`), généralisée : la page déclare l'id du champ, les valeurs
   * qui exigent la capacité et le nom de la capacité — aucun cas d'app ici.
   * Une valeur se CHANGE (pas de chip, pas de ✕) ; « auto » n'est jamais grisé (le tirage reçoit
   * la contrainte au lancement — `slotAccepts`). Capacité absente du catalogue = non : un modèle
   * qui ne la DÉCLARE pas ne la promet pas.
   *
   *   slots: { vocals: WamaInputMatch.capabilitySlot('vocalsSelect',
   *              { capability: 'supports_vocals', values: ['song'], label: 'Voix : chanson' }) },
   *   capsProvider: modelCaps.caps
   */
  function capabilitySlot(inputId, opts) {
    opts = opts || {};
    const values = opts.values || [];
    return {
      inputId: inputId,
      label: opts.label || opts.capability,
      isProvided: function (el) { return !!(el && values.indexOf(el.value) !== -1); },
      describe: function (el) {
        const o = el && el.selectedOptions && el.selectedOptions[0];
        return o ? o.textContent.trim() : (el ? el.value : '');
      },
      accepts: function (caps) { return !!(caps && caps[opts.capability]); },
    };
  }

  /*
   * Slot MODALITÉ — le fichier de la card, jugé par ce que le modèle LIT (2026-10-13).
   * Déclencheur : le describer. Une seule entrée (`work_file`, quatre natures) alimente trois
   * sélecteurs (transcription, vision, langage) : le jeton du port ne dit pas ce qu'une étape
   * reçoit, la NATURE du fichier le dit — une image va au modèle de vision, un audio au modèle de
   * transcription. Le slot est fourni quand le fichier (joint OU désigné) est d'une des `natures`
   * déclarées ; un modèle l'accepte quand ses `modalities` (vocabulaire canonique, portées par la
   * meta : `extra_caps=('modalities',)`) contiennent `modality`. Modalités non déclarées : rien
   * d'affirmé, rien de grisé — un catalogue muet n'est pas un refus.
   * La nature vient de l'EXTENSION, lue dans `extensions` ({nature: [ext…]}, la table serveur
   * `app_registry.media_extensions`, passée par la vue — jamais recopiée ici). Un dépôt de
   * plusieurs fichiers est jugé sur le premier.
   *
   *   slots: { work_image: WamaInputMatch.modalitySlot('fileInput',
   *              { modality: 'image', natures: ['image', 'video'], extensions: EXT, label: 'Image' }) }
   */
  function modalitySlot(inputId, opts) {
    opts = opts || {};
    const natures = opts.natures || [];
    const natureByExt = {};
    Object.keys(opts.extensions || {}).forEach(function (nature) {
      (opts.extensions[nature] || []).forEach(function (ext) {
        natureByExt[String(ext).replace(/^\./, '').toLowerCase()] = nature;
      });
    });
    const nameOf = function (el) {
      const d = (global.WamaApp && WamaApp.designationOf) ? WamaApp.designationOf(el) : null;
      if (d) return d.name || d.path || '';
      return (el && el.files && el.files.length) ? el.files[0].name : '';
    };
    const natureOf = function (el) {
      const m = /\.([^./\\]+)$/.exec(nameOf(el));
      return m ? (natureByExt[m[1].toLowerCase()] || '') : '';
    };
    return {
      inputId: inputId,
      label: opts.label || opts.modality,
      isProvided: function (el) { return natures.indexOf(natureOf(el)) !== -1; },
      describe: function (el) { return nameOf(el); },
      accepts: function (caps) {
        const read = Array.isArray(caps && caps.modalities) ? caps.modalities : null;
        return !read || !read.length || read.indexOf(opts.modality) !== -1;
      },
    };
  }

  /*
   * ── Les voix SUIVENT la langue choisie (2026-09-27, constat de Fabien) ──────────────────
   * « Il y a un sélecteur de langue et un sélecteur de voix, mais le sélecteur de langue ne
   * filtre pas les voix. » Mesuré : exact, et ce n'était pas un défaut mais un TROU — le
   * `data-language` d'une voix n'était confronté qu'aux langues du MOTEUR
   * (`WamaModelCaps.cloneVoiceFilter`), jamais à la langue choisie. La direction
   * « langue → voix » n'existait pas.
   *
   * ⚠ On ne MASQUE rien, et c'est une décision, pas une facilité : la doctrine du filtre de
   * voix dit « avertissement, jamais masquage — un timbre se clone d'une langue à l'autre,
   * seule la prononciation n'est pas garantie ». Une voix anglaise reste donc choisissable
   * pour un texte français. Ce qui change, c'est l'ORDRE : les groupes de la langue choisie
   * remontent en tête. C'est ce qui répond aussi à « le menu va devenir ingérable » quand
   * l'inventaire grandira — sans retirer à personne ce qu'il pouvait faire hier.
   *
   * Réversible par construction : l'ordre d'ORIGINE est relu à chaque remplissage du select
   * (`wama:options-filled`), donc changer de langue réordonne à partir du même état.
   */
  function groupLanguage(group) {
    /* La langue d'un groupe = celle de ses options quand elles s'accordent ; '' sinon
       (« Voix par défaut », « Mes voix », « Bark » n'ont pas de langue — elles ne bougent
       jamais, et c'est voulu : ce sont les entrées les plus employées). */
    const langs = Array.prototype.map.call(group.querySelectorAll('option'), function (o) {
      return (o.dataset && o.dataset.language) || '';
    });
    const first = langs[0] || '';
    return (first && langs.every(function (l) { return l === first; })) ? first : '';
  }

  /* Cœur PUR, testable sans DOM : l'ordre des groupes pour une langue donnée.
     Rend les indices d'origine réordonnés — les groupes de la langue choisie d'abord, chacun
     gardant sa position relative, les autres ensuite dans leur ordre initial. */
  function voiceGroupOrder(languages, chosen) {
    const first = [], rest = [];
    languages.forEach(function (lang, i) {
      (chosen && lang === chosen ? first : rest).push(i);
    });
    return first.concat(rest);
  }

  /* L'option de la 1ʳᵉ voix d'une langue, ou `null` — ce que « la voix de cette langue » désigne.
     Jumeau CLIENT de `common/tts/voice_refs.default_voice_for_language` : même règle (la
     première dans l'ORDRE DU MENU), deux langages. Une garde Python confronte les deux — deux
     règles « la première » qui divergeraient rendraient le libellé menteur. */
  function firstVoiceOfLanguage(select, lang) {
    if (!lang) return null;
    const options = select.querySelectorAll('optgroup option');
    for (let i = 0; i < options.length; i++) {
      const o = options[i];
      if (o.dataset && o.dataset.language === lang) return o;
    }
    return null;
  }

  function voicesFollowLanguage(voiceSelectId, languageSelectId) {
    const voices = document.getElementById(voiceSelectId);
    const language = document.getElementById(languageSelectId);
    if (!voices || !language) return null;

    /* ── « Voix par défaut » SUIT la langue (décision de Fabien, 2026-09-27) ───────────────
       Elle était une voix FIXE — le preset plat `default`, un clip LJSpeech ANGLOPHONE
       (`voice_refs.LEGACY_FLAT_VOICES`) : choisir l'espagnol donnait une locutrice anglaise,
       et rien ne le disait. C'est le SERVEUR qui la résout désormais
       (`voice_refs.default_voice_for_language`), et c'est ce qui compte ici :
       ⚠ la valeur stockée reste `default`, donc l'automatisme ne se défait jamais tout seul.
       Poser la voix DANS le select l'aurait figée au premier changement de langue — « auto »
       serait devenu un choix manuel dans le dos de l'utilisateur, et la card l'aurait affiché
       comme tel. Même partage que le curseur rapide/qualité : l'automatique porte le cas
       courant, le choix manuel reste entier.
       Le client ne fait donc qu'une chose : DIRE quelle voix cela désigne. */
    function tellDefaultVoice() {
      const option = voices.querySelector('option[value="default"]');
      if (!option) return;
      // Le libellé d'origine se mémorise : sans lui, chaque passage empilerait sa parenthèse.
      if (!option.dataset.baseLabel) option.dataset.baseLabel = option.textContent;
      const target = firstVoiceOfLanguage(voices, language.value);
      const group = (target && target.parentNode && target.parentNode.label) || '';
      option.textContent = target
        ? option.dataset.baseLabel + ' (' + (group ? group + ' — ' : '') + target.textContent + ')'
        : option.dataset.baseLabel;
    }

    /* Ordre d'ORIGINE — celui que le serveur a rendu. ⚠⚠ Il DOIT être mémorisé : réordonner
       à partir de l'ordre COURANT fait DÉRIVER la liste. Mesuré au navigateur le 2026-09-27,
       après trois changements de langue (fr → en → de → fr) : « Voix par défaut » était
       passée de la 2ᵉ à la 4ᵉ place, chaque langue visitée laissant son groupe devant elle.
       La garde purement calculatoire ne pouvait pas le voir — elle recevait à chaque appel la
       liste que le test lui donnait, jamais celle que le DOM avait gardée.
       *Une fonction juste, appelée sur un état qui dérive, produit une dérive.* */
    let baseline = null;

    function remember() {
      baseline = Array.prototype.slice.call(voices.querySelectorAll('optgroup'));
    }

    function reorder() {
      if (!baseline || !baseline.length) remember();
      if (!baseline.length) return;
      const langs = baseline.map(function (g) { return groupLanguage(g); });
      const order = voiceGroupOrder(langs, language.value);
      // Réinsérer dans l'ordre voulu : `appendChild` DÉPLACE un nœud déjà attaché, donc la
      // valeur sélectionnée et les annotations des filtres de capacité survivent.
      const kept = voices.value;
      order.forEach(function (i) { voices.appendChild(baseline[i]); });
      if (kept) voices.value = kept;
    }

    function apply() {
      reorder();
      tellDefaultVoice();
    }

    language.addEventListener('change', apply);
    // Le select de voix est GÉNÉRÉ : ses options reviennent de l'endpoint commun après coup.
    // Le remplissage produit des optgroups NEUFS — l'ordre d'origine se relit là, et là seul.
    voices.addEventListener('wama:options-filled', function () { remember(); apply(); });
    remember();
    apply();
    return { reorder: reorder, tellDefaultVoice: tellDefaultVoice };
  }

  /*
   * ── L'appariement que le SERVEUR a lu (`input_match.card_match`, 2026-11-09) ──────────────
   * La page d'une app générée et la modale d'entrée du Studio câblaient la même chose, chacune
   * à sa façon (ROUTE §11 #41, INPUT_MODEL_MATCHING §6.4) : le select du champ `match.field`
   * rendu sous `host`, et les seuls ports de la card que le serveur JUGE (`match.ports`), pris
   * par leur brique (`WamaInputSlots.filePorts`). Une fois, ici.
   * `opts` : `statusId` (la ligne d'état que la card rend), `keep(port)` (les ports que
   * l'appelant garde), `isProvided(port, input)` (ce qui compte pour « fourni » chez lui),
   * `onPort(port)` (un port câblé), `unless(select)` (le select est déjà câblé : rien de neuf).
   * Rend l'instance d'`init`, avec son `select`, ou null quand il n'y a rien à apparier.
   */
  function fromCardMatch(card, host, match, opts) {
    opts = opts || {};
    if (!card || !host || !match || !match.field || !global.WamaInputSlots) return null;
    const row = host.querySelector('[data-param-row="' + match.field + '"]');
    const select = row ? row.querySelector('select') : null;
    if (!select || !select.id || (opts.unless && opts.unless(select))) return null;
    const slots = {};
    WamaInputSlots.filePorts(card).forEach(function (p) {
      if ((match.ports || []).indexOf(p.id) < 0 || (opts.keep && !opts.keep(p))) return;
      slots[p.id] = { inputId: p.inputId, zoneId: p.zoneId };
      if (opts.isProvided) slots[p.id].isProvided = function (input) { return opts.isProvided(p, input); };
      if (opts.onPort) opts.onPort(p);
    });
    if (!Object.keys(slots).length) return null;
    const instance = init({ selectId: select.id, meta: match.meta || {}, inputLabels: match.labels || {},
                            slots: slots, statusId: opts.statusId });
    instance.select = select;
    return instance;
  }

  global.WamaInputMatch = { init: init, fromCardMatch: fromCardMatch,
                            voiceSlot: voiceSlot, langSlot: langSlot,
                            capabilitySlot: capabilitySlot, modalitySlot: modalitySlot,
                            isAutoValue: isAutoValue,
                            voicesFollowLanguage: voicesFollowLanguage,
                            voiceGroupOrder: voiceGroupOrder };
})(window);
