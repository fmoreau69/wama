/*
 * WamaSendingComputers — brancher un appareil que le navigateur ne tient pas, et suivre le poste qui l'envoie (2026-12-30,
 * `ROADMAP §32.8`). Fabien : « que les téléchargements et installations soient proposés à l'utilisateur pour le guider […] et
 * que wama suive l'avancée ». Dans l'onglet « En direct », le bouton « Appareil » : la voie (`common/devices.py`), ce qu'il faut
 * faire, puis soit l'adresse d'un PC dont WAMA écoute les flux, soit ce que ce PC télécharge.
 *
 * L'état des postes arrive avec la liste des prises (`wama:computers`, `wama-live-take.js`) : chaque étape, et le geste qui lève
 * ce qui la bloque. Une écoute de WAMA se termine ici ; un relais lancé sur un PC ne s'arrête que là-bas.
 */
(function (global) {
  'use strict';

  function element(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function post(url, body) {
    return WamaApp.csrfFetch(url, WamaApp.csrfToken(), { method: 'POST', body: JSON.stringify(body || {}),
      headers: { 'Content-Type': 'application/json' } }).then(function (answer) {
      return answer.json().catch(function () { return {}; }).then(function (said) {
        if (!answer.ok) throw new Error(said.error || 'WAMA a répondu une erreur (' + answer.status + '). Réessayez ; si elle revient, signalez-la.');
        return said;
      });
    });
  }

  // Un poste, en une phrase : l'étape, ce qu'il entend, et quoi faire.
  function told(computer) {
    var heard = computer.streams.map(function (s) { return s.name + ' (' + s.count.toLocaleString('fr-FR') + ')'; }).join(', ');
    var state = computer.silent ? 'plus de nouvelles' : computer.stopping ? 'fin demandée' : computer.label.toLowerCase();
    return computer.name + ' : ' + state + (heard ? ' — ' + heard : '');
  }
  function help(computer) {
    if (computer.advice) return computer.advice;
    if (computer.silent) return computer.here ? "L'écoute s'est interrompue : la recommencer. Ce qui est reçu est gardé."
      : "Regarder la fenêtre du relais sur ce PC : elle garde tout, même sans réseau.";
    if (computer.phase === 'waiting' && !computer.here) return 'Extraire le dossier téléchargé sur le PC de l\'appareil, puis le lancer.';
    return computer.phase === 'failed' ? computer.said : '';
  }

  function wire(pane) {
    var panel = pane.querySelector('[data-device-panel]');
    if (!panel || panel.dataset.wired) return;
    panel.dataset.wired = '1';
    var opener = pane.querySelector('[data-device-open]'), way = panel.querySelector('[data-device-way]');
    var address = panel.querySelector('[data-device-address]'), search = panel.querySelector('[data-device-search]');
    var download = panel.querySelector('[data-device-download]'), found = panel.querySelector('[data-device-found]');
    var lines = pane.querySelector('[data-computers]'), shown = '';

    function chosen() { return way.options[way.selectedIndex].dataset; }
    function choose() {
      panel.querySelector('[data-device-how]').textContent = chosen().how;
      search.hidden = !chosen().connect;
      download.hidden = !chosen().download;
      download.querySelector('span').textContent = chosen().connect ? 'Garder aussi une copie sur ce PC' : 'Télécharger pour ce PC';
      address.placeholder = chosen().connect ? 'Adresse du PC (192.168.1.20)' : 'Nom de ce PC';
      found.textContent = '';
    }
    opener.addEventListener('click', function () {
      panel.hidden = !panel.hidden;
      opener.setAttribute('aria-expanded', String(!panel.hidden));
      if (!panel.hidden) address.focus();
    });
    way.addEventListener('change', choose);
    address.addEventListener('keydown', function (e) {
      if (e.key !== 'Enter') return;
      e.preventDefault();
      if (!search.hidden) search.click();
    });

    function asking(button, text, going) {
      button.disabled = true;
      found.textContent = text;
      return going.catch(function (err) { found.textContent = err.message; }).then(function () { button.disabled = false; });
    }

    search.addEventListener('click', function () {
      var url = chosen().connect;
      asking(search, 'Recherche…', post(url, { address: address.value.trim() }).then(function (heard) {
        found.textContent = heard.reason;
        if (!heard.streams.length) return;
        heard.streams.forEach(function (s) {
          var label = element('label', 'me-3'), box = element('input', 'form-check-input me-1');
          box.type = 'checkbox';
          box.checked = true;
          box.value = s.name;
          label.appendChild(box);
          label.appendChild(document.createTextNode(s.name + ' (' + s.type + ', ' + s.channels + ' voie' + (s.channels > 1 ? 's' : '') +
            (s.rate ? ', ' + s.rate + ' Hz' : '') + ')'));
          found.appendChild(label);
        });
        var listen = element('button', 'btn btn-danger btn-sm', 'Enregistrer ces flux');
        listen.type = 'button';
        listen.dataset.deviceListen = '';
        listen.addEventListener('click', function () {
          var names = Array.from(found.querySelectorAll('input:checked')).map(function (b) { return b.value; });
          asking(listen, 'WAMA commence à écouter…', post(url, { address: heard.address, streams: names }).then(function () {
            panel.hidden = true;
            opener.setAttribute('aria-expanded', 'false');
            found.textContent = '';
            pane.dispatchEvent(new CustomEvent('wama:computer-started'));
          }));
        });
        found.appendChild(listen);
      }));
    });

    // Une archive à la clé de CE poste : un envoi de formulaire, la page reste.
    download.addEventListener('click', function () {
      var form = element('form');
      form.method = 'post';
      form.action = chosen().download;
      [['csrfmiddlewaretoken', WamaApp.csrfToken()], ['name', address.value.trim()]].forEach(function (pair) {
        var input = element('input');
        input.type = 'hidden';
        input.name = pair[0];
        input.value = pair[1];
        form.appendChild(input);
      });
      document.body.appendChild(form);
      form.submit();
      form.remove();
      found.textContent = 'Sur le PC de l\'appareil : extraire ce dossier, puis le lancer. Ses étapes paraîtront ici.';
    });

    pane.addEventListener('wama:computers', function (event) {
      var state = JSON.stringify(event.detail);
      if (state === shown) return;                 // un bouton sous la souris ne disparaît pas
      shown = state;
      lines.textContent = '';
      event.detail.filter(function (c) { return !(c.here && c.phase === 'done'); }).forEach(function (c) {
        var line = element('div', '', told(c) + ' ');
        line.dataset.computer = c.id;
        if (help(c)) line.appendChild(element('span', 'text-warning', help(c) + ' '));
        var ends = c.here && !c.over && !c.silent;
        var button = element('button', 'btn btn-sm ' + (ends ? 'btn-outline-danger' : 'btn-outline-secondary'), ends ? 'Terminer' : 'Retirer');
        button.type = 'button';
        button.disabled = c.stopping && !c.silent;
        button.addEventListener('click', function () {
          if (!ends && !c.here && !global.confirm('Retirer ce poste ? Sa clé ne permettra plus d\'envoyer ; ses prises restent.')) return;
          button.disabled = true;
          post('/common/api/takes/computers/' + c.id + (ends ? '/stop/' : '/forget/')).then(function () {
            if (!ends) line.remove();
          }, function (err) { line.appendChild(element('span', 'text-warning', err.message)); button.disabled = false; });
        });
        line.appendChild(button);
        lines.appendChild(line);
      });
    });
    choose();
  }

  function wireAll() { document.querySelectorAll('[data-live-sources]').forEach(wire); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', wireAll); else wireAll();

  global.WamaSendingComputers = { wire: wire, told: told, help: help };
})(window);
