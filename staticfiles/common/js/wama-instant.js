/**
 * WamaInstant — le résultat INSTANTANÉ de la saisie (CARD_DESIGN §11.11 D bis, 2026-10-16).
 *
 * Une app qui DÉCLARE `instant_preview` (le Translator « à la DeepL ») reçoit, sous la consigne
 * de sa card d'entrée, une zone `[data-wama-instant]` (`_new_item_card_v4.html`, tag
 * `instant_result_url`). Pendant la frappe, la saisie part à la route `instant` de l'app, qui
 * joue sa glu `instant_result(item)` sur un élément NON enregistré : rien en file, rien en base.
 *
 * Contrat avec la vue générée (`views_gen`, corps `instant`) : la saisie est postée sous
 * `instant_text` ; la réponse est `{text}` ou `{error}`. Les réglages du volet sont postés quand la
 * card nomme leur hôte (`data-instant-params`, lu par `WamaParams.read`) ; sinon la vue applique la
 * cascade de l'ajout (réglages enregistrés, puis défauts).
 *
 * Trois règles, parce qu'on tape plus vite qu'un modèle ne répond :
 *  - un DÉLAI de saisie (DELAY_MS) : on n'envoie pas à chaque touche ;
 *  - seule la DERNIÈRE réponse s'affiche (numéro de demande) : une réponse lente d'une saisie
 *    périmée n'écrase jamais celle d'une saisie plus récente ;
 *  - une saisie vide efface le résultat, sans appel.
 *
 * Mode ÉCOUTER (`data-instant-mode="listen"`, 2026-12-01, CARD_DESIGN §11.8 exigence 6) : pour
 * une app dont le résultat est un SON (la nature de sortie déclarée, `ports.entry.result`), rien
 * ne part à la frappe — le bouton « Écouter » poste la saisie et ses réglages à la même route, qui
 * répond le son EN FLUX (`audio/L16`, `X-Sample-Rate` : `common/tts/streaming`) ; il se joue sur
 * le canal de parole commun (`WamaApp.Speech` : `claim` coupe toute autre voix, `stream` lit au
 * fil de l'eau). Un second clic l'arrête ; un refus revient en `{error}`.
 */
(function (global) {
  'use strict';

  var DELAY_MS = 600;

  /** La saisie et les réglages que la card nomme (`data-instant-params`), comme la vue les lit. */
  function formOf(zone, text) {
    var fd = new FormData();
    var host = zone.dataset.instantParams && document.getElementById(zone.dataset.instantParams);
    if (host && global.WamaParams && global.WamaParams.read) {
      var values = global.WamaParams.read(host);
      Object.keys(values).forEach(function (k) {
        if (values[k] !== '' && values[k] != null) fd.append(k, values[k]);
      });
    }
    fd.set('instant_text', text);
    return fd;
  }

  function wireListen(zone, input) {
    var button = zone.querySelector('[data-instant-listen]');
    var state = zone.querySelector('[data-instant-state]');
    if (!button) return;
    var label = button.innerHTML, playing = null;
    function say(text) { if (state) state.textContent = text || ''; }
    function idle() { playing = null; button.innerHTML = label; }
    button.addEventListener('click', function () {
      var app = global.WamaApp || {}, Speech = app.Speech;
      if (playing) {                                  // second clic : on arrête
        if (playing.pause) playing.pause();
        if (Speech) Speech.claim();                   // la requête encore en vol, abandonnée
        idle(); say(''); return;
      }
      var text = (input.value || '').trim();
      if (!text) { say("Écrivez d'abord le texte à dire."); return; }
      if (!Speech || !Speech.canStream()) { say('Lecture en flux indisponible dans ce navigateur.'); return; }
      var turn = Speech.claim();
      playing = {};
      button.innerHTML = '<i class="fas fa-stop" aria-hidden="true"></i> Arrêter';
      say('…');
      app.csrfFetch(zone.dataset.instantUrl, app.csrfToken(),
                    { method: 'POST', body: formOf(zone, text), signal: turn.signal })
        .then(function (r) {
          if (!turn.valid()) return;
          if (!r.ok || (r.headers.get('Content-Type') || '').indexOf('audio/L16') !== 0) {
            return r.json().catch(function () { return { error: 'réponse illisible (' + r.status + ')' }; })
              .then(function (data) { throw new Error((data && data.error) || ('erreur ' + r.status)); });
          }
          var player = Speech.stream(r, parseInt(r.headers.get('X-Sample-Rate'), 10) || 24000);
          playing = player;
          player.addEventListener('ended', function () { if (playing === player) { idle(); say(''); } });
          player.addEventListener('error', function () { if (playing === player) { idle(); say('La lecture a été coupée.'); } });
          // Une autre voix ou un autre média a pris le canal : le bouton redevient « Écouter ».
          player.addEventListener('pause', function () { if (playing === player) idle(); });
          turn.play(player);
          say('');
        })
        .catch(function (err) {
          if (err && err.name === 'AbortError') return;   // arrêté, ou une autre voix a pris le canal
          idle();
          say('Écoute indisponible : ' + (err && err.message || err));
        });
    });
  }

  function wire(zone) {
    var input = document.getElementById(zone.dataset.instantInput);
    if (zone.dataset.instantMode === 'listen') {
      if (!input || !zone.dataset.instantUrl || zone.dataset.instantWired) return;
      zone.dataset.instantWired = '1';
      wireListen(zone, input);
      return;
    }
    var out = zone.querySelector('[data-instant-text]');
    var state = zone.querySelector('[data-instant-state]');
    if (!input || !out || !zone.dataset.instantUrl || zone.dataset.instantWired) return;
    zone.dataset.instantWired = '1';
    var timer = null;
    var asked = 0;

    function say(text) { if (state) state.textContent = text || ''; }

    function send() {
      var text = (input.value || '').trim();
      var ticket = ++asked;
      if (!text) { out.textContent = ''; say(''); return; }
      var fd = formOf(zone, text);
      say('…');
      var app = global.WamaApp || {};
      app.csrfFetch(zone.dataset.instantUrl, app.csrfToken(), { method: 'POST', body: fd })
        .then(function (r) {
          return r.json().catch(function () { return { error: 'réponse illisible (' + r.status + ')' }; });
        })
        .then(function (data) {
          if (ticket !== asked) return;              // une saisie plus récente est partie
          if (data && data.error) { say(data.error); return; }
          out.textContent = (data && data.text) || '';
          say('');
        })
        .catch(function (err) {
          if (ticket === asked) say('Résultat indisponible : ' + (err && err.message || err));
        });
    }

    input.addEventListener('input', function () {
      clearTimeout(timer);
      timer = setTimeout(send, DELAY_MS);
    });
  }

  function wireAll(root) {
    Array.prototype.forEach.call((root || document).querySelectorAll('[data-wama-instant]'), wire);
  }

  global.WamaInstant = { wireAll: wireAll, DELAY_MS: DELAY_MS };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { wireAll(); });
  else wireAll();
})(window);
