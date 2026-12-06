/**
 * Anonymizer — modale « Paramètres du média », SCHÉMA-DRIVEN (port 2026-08-03).
 *
 * La modale est GÉNÉRÉE par la brique commune WamaParams.renderSettingsModal depuis
 * window.WAMA_ANONYMIZER_SCHEMA (params.py = source unique typage/bornes) ; le pied vient
 * du gabarit serveur #mediaSettingsFooterTpl (_settings_modal_footer.html, délégation par
 * classes .save-settings-btn / .save-and-restart-btn).
 *
 * Plus aucun réglage hors schéma (2026-12-03 : les objets à flouter, multi-sélection commune). Le
 * menu de modèle : WamaParams le remplit depuis le catalogue, borné par le mode (`options_mode`).
 *
 * Remplace l'ancien settings_modal.js hand-built (listes sliders/booleans en dur qui
 * recopiaient le schéma).
 */
(function () {
  'use strict';

  const cfg = window.WAMA_ANON || {};
  const getUrl = (tpl, id) => (tpl || '').replace('/0/', '/' + id + '/');

  function esc(s) {
    const d = document.createElement('div');
    d.textContent = s == null ? '' : String(s);
    return d.innerHTML;
  }


  // ── Ce que le système a COMPRIS de la description, et QUI cherchera chaque concept
  // (`tasks.description_plan`, le routeur du lancement lu sans LLM, 2026-11-24). Rien tant que
  // rien n'a été compris : le lancement ou ✨ le posent. ──
  function appendUnderstood(field, plan) {
    if (!plan || !plan.length) return;
    const box = document.createElement('div');
    box.className = 'small text-body-secondary mt-1 anon-understood';
    // Les attributs qu'on MESURERA après ce détecteur (`attrs`, la qualification), le rang et
    // l'objet auquel il appartient (`rank`, `of`), 2026-11-25 ; un objet cherché pour RELIER
    // seulement (`owner`) n'est pas flouté ; ce que la consigne ÉPARGNE (`except`, « sauf… »,
    // 2026-12-03) se dit avec sa règle : seulement ce qui est reconnu avec certitude — et, quand elle
    // ne jouera pas ou fera refuser le lancement, pourquoi (`why`).
    function badge(values) {
      return values.length ? ' <span class="badge text-bg-secondary">' + esc(values.join(', ')) + '</span>' : '';
    }
    function part(p) { return '<b>' + esc(p.concept) + '</b>' + badge(Object.values(p.attrs || {})); }
    box.innerHTML = '<i class="fas fa-route"></i> Compris : ' + plan.map(function (step) {
      return (step.except ? '<span class="badge text-bg-success" title="Mis à part seulement s’il est reconnu ' +
        'avec certitude ; dans le doute, il suit le reste">sauf</span> ' : '') +
        (step.rank ? badge([step.rank]) + ' ' : '') + part(step) +
        (step.of ? ' de ' + part(step.of) : '') +
        (step.owner ? ' <i>(pour relier, non flouté)</i>' : '') + ' → ' +
        (step.why ? '<span class="text-warning">' + esc(step.why) + '</span>'
          : step.by && step.by.length ? esc(step.by.join(', ')) : '<span class="text-warning">aucun détecteur</span>');
    }).join(' · ') + (plan.some(function (step) {
      return step.attrs || step.rank || (step.of && step.of.attrs);
    }) ? ' — la qualification les mesurera (activée au lancement)' : '');
    const anchor = field.parentNode.querySelector('.wama-prompt-enrich-original') || field;
    anchor.insertAdjacentElement('afterend', box);
  }

  // ── La PRÉVISION de « auto » en mode Classes (`tasks.classes_forecast`, 2026-12-06) : qui
  // cherchera chaque objet choisi, par la couverture que le lancement consulte. Sous le select de
  // modèle, comme la prévision commune, et visible seulement sur « auto ». Elle dit ce que donnent
  // les réglages ENREGISTRÉS : changer les objets, le curseur ou le mode la retire — elle dit vrai
  // ou se tait. ──
  const FORECAST_INPUTS = ['classes2blur', 'precision_level', 'target_mode'];

  function appendForecast(host, forecast) {
    const sel = host.querySelector('select[name="model_to_use"]');
    if (!sel || !forecast || !forecast.length) return;
    const box = document.createElement('div');
    box.className = 'form-text text-muted small anon-auto-forecast';
    box.innerHTML = 'Prévu : ' + forecast.map(function (step) {
      return '<b>' + esc(step.concept) + '</b> → ' + (step.by && step.by.length ? esc(step.by.join(', '))
        : '<span class="text-warning">aucun détecteur installé</span>');
    }).join(' · ') + ' — réévalué au lancement';
    sel.insertAdjacentElement('afterend', box);
    const refresh = function () { box.hidden = (sel.value !== 'auto'); };
    sel.addEventListener('change', refresh);
    refresh();
    const drop = function (e) {
      // Un geste de l'utilisateur seulement (la règle `isGesture` de WamaParams) : le rendu et le
      // remplissage des listes émettent aussi des `change`, qui ne changent aucun réglage.
      if (!(e.isTrusted || e.wamaGesture)) return;
      const t = e.target;
      const list = t && t.closest ? t.closest('[data-multiselect-for]') : null;
      const field = list ? document.getElementById(list.getAttribute('data-multiselect-for')) : t;
      if (field && FORECAST_INPUTS.indexOf(field.name) !== -1) box.remove();
    };
    host.addEventListener('change', drop);
    host.addEventListener('input', drop);
  }

  // ── Pastille d'état SAM3 dans le titre du groupe « Mode de détection » — la MÊME que celle
  // du volet (`AnonSam3Badge`, right_panel.js) : mêmes états, même renvoi au profil. ──
  function appendSam3Badge(host) {
    const title = host.querySelector('[data-group="mode"] .wama-param-group-title');
    if (!title || !window.AnonSam3Badge) return;
    const badge = document.createElement('span');
    badge.dataset.baseClass = 'float-end';
    badge.className = 'badge bg-secondary float-end';
    badge.innerHTML = '<i class="fas fa-circle-notch fa-spin"></i>';
    title.appendChild(badge);
    AnonSam3Badge.fetch()
      .then(d => AnonSam3Badge.render(badge, d))
      .catch(() => badge.remove());
  }

  // Ouverture : ORCHESTRATION COMMUNE (WamaParams.settingsModal). Ce fichier ne declare
  // plus que les specificites anonymizer via les hooks decorate/onSaved/errorOf.
  async function openSettingsModal(id) {
    let data;
    try {
      const resp = await fetch(getUrl(cfg.settingsGetUrlTemplate, id));
      data = await resp.json();
    } catch (e) {
      if (window.WamaApp) WamaApp.toast('Impossible de charger les paramètres', 'error');
      return;
    }
    if (!data || !data.success) {
      if (window.WamaApp) WamaApp.toast((data && data.error) || 'Paramètres indisponibles', 'error');
      return;
    }

    return WamaParams.settingsModal({
      id: id,
      title: 'Paramètres du média #' + id,
      titleIcon: 'fa-user-secret',
      // Le schéma du DOMAINE du média, servi avec ses valeurs (2026-11-02 : un document a le
      // sien) ; à défaut, celui de la page.
      schema: data.schema || window.WAMA_ANONYMIZER_SCHEMA || [],
      groups: data.groups || window.WAMA_ANONYMIZER_GROUPS || [],   // sections calquées sur le volet droit
      values: data.values || {},
      formClass: 'anon-settings-form',
      footerTplId: 'mediaSettingsFooterTpl',
      saveUrl: getUrl(cfg.settingsSaveUrlTemplate, id),   // `settings/<id>/` (§3.1)
      csrf: cfg.csrfToken,
      decorate: function (host) {
        appendSam3Badge(host);
        appendForecast(host, data.forecast);
        // La description à DEUX ÉTATS (pipeline commune) : ce que l'utilisateur a tapé, et ce que
        // le système en a COMPRIS (`sam3_prompt_processed` — gardé au lancement ou posé par ✨),
        // qui est ce qui part aux détecteurs ; son état est posté par la modale commune.
        const promptEl = host.querySelector('textarea[name="sam3_prompt"]');
        if (promptEl && window.WamaPromptEnrich) {
          promptEl.id = promptEl.id || 'msSam3Prompt' + id;
          WamaPromptEnrich.attach('#' + promptEl.id, {
            app: 'anonymizer', domain: 'detection', csrf: cfg.csrfToken, trigger: true,
            stateLabel: 'Compris', triggerLabel: 'Comprendre la description',
            original: (data.values || {}).sam3_prompt || '',
            processed: (data.values || {}).sam3_prompt_processed || '',
          });
          appendUnderstood(promptEl, data.understood);
        }
      },
      errorOf: function (resp) {
        return resp && resp.success ? null : ((resp && resp.error) || 'Enregistrement impossible');
      },
      // « Enregistrer & relancer » : le ▶ de la card, après l'enregistrement (comme les autres
      // apps) — la route de réglages ne relance plus elle-même.
      onSaved: function (mid, restart) {
        if (!window.AnonQueue) return;
        if (restart) return AnonQueue.startMedia(mid);
        return AnonQueue.refreshCard(mid);
      },
    });
  }


  // Ouverture (⚙ des cards) : ouvreur DÉCLARÉ à la brique commune (queue-actions.js), qui tient
  // le sélecteur et la délégation. `within` conserve à l'identique le périmètre de l'ancien
  // handler local (`openBtn.closest('.anon-card')`) — une garde d'app se DÉCLARE, elle ne se
  // recode pas. Le pied de modale, lui, était déjà câblé par WamaParams sur la modale elle-même.
  WamaQueueActions.onSettings(function (id) {
    openSettingsModal(id);
  }, { within: '.anon-card' });

  window.AnonSettingsModal = { open: openSettingsModal };
})();
