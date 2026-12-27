/*
 * L'accueil d'un nouvel utilisateur (`accounts/welcome.py`, 2026-12-27) — la fenêtre à étapes de la
 * première connexion, ouverte par le gabarit qui la rend.
 *
 * Elle n'enregistre aucun réglage : les données d'annuaire et le métier vont par
 * `directory-consent.js`, les applications par `wama-subscription.js`, et l'étape « Mes préférences »
 * porte des JUMEAUX (`data-mirror`) des contrôles du profil, qu'elle actionne.
 *
 * Trois sorties : « Plus tard » ne répond à rien (la fenêtre revient à la prochaine connexion) ;
 * « Passer » lève la présentation seule ; « Terminer » la lève, et répond aux données d'annuaire si
 * — et seulement si — la personne en a VU l'étape.
 */
(function () {
  'use strict';

  function post(url, body) {
    return window.WamaApp.csrfFetch(url, window.WamaApp.csrfToken(), {
      method: 'POST', body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' },
    }).then(function (response) {
      if (!response.ok) { throw new Error('HTTP ' + response.status); }
      return response.json();
    });
  }

  // Un jumeau suit le contrôle du profil, et l'actionne : la valeur et l'enregistrement restent les siens.
  // Ce que le profil répond (enregistré, refusé) s'écrit DERRIÈRE la fenêtre : `report` le redit dedans.
  function mountMirror(twin, report) {
    const source = document.querySelector(twin.dataset.mirror);
    if (!source) { twin.hidden = true; return; }
    const isSelect = twin.tagName === 'SELECT';
    if (isSelect) {
      twin.replaceChildren.apply(twin, Array.from(source.options).map(function (option) { return option.cloneNode(true); }));
    }
    function paint() {
      if (isSelect) { twin.value = source.value; return; }
      twin.querySelectorAll('[data-value]').forEach(function (button) {
        const on = button.dataset.value === source.value;
        button.classList.toggle('active', on);
        button.classList.toggle('btn-primary', on);
        button.classList.toggle('text-body-emphasis', !on);
        button.setAttribute('aria-pressed', String(on));
      });
    }
    function choose(value) {
      source.value = value;
      source.dispatchEvent(new Event('change', { bubbles: true }));
      const save = twin.dataset.mirrorSave && document.querySelector(twin.dataset.mirrorSave);
      if (save) { save.click(); }
      paint();
    }
    if (isSelect) {
      twin.addEventListener('change', function () { choose(twin.value); });
    } else {
      twin.addEventListener('click', function (event) {
        const button = event.target.closest('[data-value]');
        if (button) { choose(button.dataset.value); }
      });
    }
    source.addEventListener('change', paint);
    const answer = twin.dataset.mirrorMessage && document.querySelector(twin.dataset.mirrorMessage);
    if (answer) {
      new MutationObserver(function () { report(answer.textContent, answer.classList.contains('text-danger')); })
        .observe(answer, { childList: true, characterData: true, subtree: true });
    }
    paint();
  }

  function mount(modal) {
    const tabs = Array.from(modal.querySelectorAll('[data-welcome-step]'));
    const nextButton = modal.querySelector('[data-welcome-next]');
    const doneButton = modal.querySelector('[data-welcome-done]');
    const message = modal.querySelector('[data-welcome-message]');
    const seen = new Set();
    let position = 0;

    function report(text, failed) {
      message.classList.toggle('text-danger', failed);
      message.classList.toggle('text-success', !failed);
      message.textContent = text;
    }

    function show(index) {
      position = index;
      message.textContent = '';
      seen.add(tabs[index].dataset.welcomeStep);
      const last = index === tabs.length - 1;
      nextButton.hidden = last;
      doneButton.hidden = !last;
    }

    function leave(finished) {
      const answers = [post(modal.dataset.welcomeUrl, { done: true })];
      if (finished && seen.has('directory')) {
        answers.push(post(modal.dataset.url, { acknowledge: true }));
      }
      return Promise.all(answers).then(function () {
        window.location.assign(modal.dataset.next || window.location.pathname);
      }).catch(function () {
        report("Votre réponse n'a pas pu être enregistrée. Réessayez.", true);
      });
    }

    tabs.forEach(function (tab, index) {
      tab.addEventListener('shown.bs.tab', function () { show(index); });
    });
    nextButton.addEventListener('click', function () {
      window.bootstrap.Tab.getOrCreateInstance(tabs[position + 1]).show();
    });
    doneButton.addEventListener('click', function () { leave(true); });
    const skipButton = modal.querySelector('[data-welcome-skip]');
    if (skipButton) { skipButton.addEventListener('click', function () { leave(false); }); }
    modal.querySelectorAll('[data-mirror]').forEach(function (twin) { mountMirror(twin, report); });
    show(0);
    window.bootstrap.Modal.getOrCreateInstance(modal).show();
  }

  document.addEventListener('DOMContentLoaded', function () {
    const modal = document.getElementById('welcomeModal');
    if (modal && window.bootstrap) { mount(modal); }
  });
})();
