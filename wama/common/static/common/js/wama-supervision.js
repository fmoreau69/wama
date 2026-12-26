/**
 * Section « Supervision » — brique COMMUNE (`common/_supervision.html`, 2026-12-02).
 *
 * Les lignes sont rendues par le serveur depuis le registre déclaratif (`common/supervision.py`).
 * Ce script ne connaît aucune nature : il poste `kind`, `id` et `accept` à l'adresse que le bloc
 * porte (`data-decide-url`), dit la réponse, et retire la ligne tranchée.
 */
(function (global) {
  'use strict';

  function decide(host, card, accept, button) {
    var app = global.WamaApp;
    var body = 'kind=' + encodeURIComponent(card.dataset.kind)
      + '&id=' + encodeURIComponent(card.dataset.item)
      + '&accept=' + (accept ? '1' : '0');
    var headers = app.csrfHeaders(app.csrfToken(), { 'Content-Type': 'application/x-www-form-urlencoded' });
    var buttons = card.querySelectorAll('[data-supervision-accept]');
    buttons.forEach(function (b) { b.disabled = true; });
    fetch(host.dataset.decideUrl, { method: 'POST', headers: headers, body: body })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (data.done) {
          // La suite de la route d'un modèle, quand le domaine la dit (`decide_proposal`).
          // Et ce que le geste laisse à savoir (`note`) : une modification de code appliquée dont les
          // tests ne sont pas partis se lisait « Fait » (2026-12-26).
          var unproven = accept && data.verification && data.verification.error;
          app.toast(!accept ? 'Refusé' : 'Fait' + (data.human_gesture
            ? '. Étape suivante : ' + data.next_step + ' → ' + data.human_gesture : '')
            + (data.note ? ' — ' + data.note : ''), unproven ? 'warning' : 'success');
          card.remove();
          if (!host.querySelector('.wama-cat-card')) {
            var empty = document.createElement('p');
            empty.className = 'text-body-secondary mb-0';
            empty.textContent = "Rien n'attend votre décision.";
            host.appendChild(empty);
          }
        } else {
          app.toast(data.reason || 'Décision impossible', 'error');
          buttons.forEach(function (b) { b.disabled = false; });
        }
      })
      .catch(function (err) {
        app.toast('Décision impossible : ' + err.message, 'error');
        buttons.forEach(function (b) { b.disabled = false; });
      });
  }

  function start() {
    document.querySelectorAll('[data-wama-supervision]').forEach(function (host) {
      host.addEventListener('click', function (event) {
        var button = event.target.closest ? event.target.closest('[data-supervision-accept]') : null;
        var card = button ? button.closest('.wama-cat-card') : null;
        if (!card) return;
        event.stopPropagation();
        decide(host, card, button.dataset.supervisionAccept === '1', button);
      });
    });
  }

  global.WamaSupervision = { _decide: decide };

  if (typeof document === 'undefined' || !document.addEventListener) {
    /* hors navigateur (V8 des tests) */
  } else if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
})(typeof window !== 'undefined' ? window : this);
