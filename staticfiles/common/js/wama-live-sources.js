/*
 * WamaLiveSources — l'onglet « En direct » d'une app qui ENREGISTRE des sources (capacité `live_sources`,
 * 2026-12-28 ; Fabien : « prolonger l'idée d'OBS Studio par sélection d'une source de donnée, puis réglage, puis
 * lancement de l'enregistrement »). Rien à écrire dans l'app.
 *
 * Une source s'ouvre dès qu'on l'ajoute : on la voit, on la nomme (« Vue de face » — le nom de son fichier), on
 * choisit son appareil. « Enregistrer » les prend toutes ensemble (`WamaLiveTake`), « Arrêter » DÉSIGNE les
 * fichiers sur le port de travail de la card : « Ajouter à la file » reste le geste qui crée. Les sources restent
 * ouvertes pour la prise suivante ; ✕ les rend, quitter la page aussi (`wama-capture.js`).
 *
 * Une prise qu'aucune card n'a prise (page fermée, courant coupé) est proposée à l'ouverture.
 */
(function (global) {
  'use strict';

  // Un enregistrement garde le son tel qu'il est : les filtres du navigateur, faits pour l'appel vidéo,
  // coupent les silences et déforment la voix et la musique.
  var RAW_SOUND = { echoCancellation: false, noiseSuppression: false, autoGainControl: false };
  var FINE_IMAGE = { width: { ideal: 1920 }, height: { ideal: 1080 } };

  function element(tag, className, attributes) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    Object.keys(attributes || {}).forEach(function (k) { node.setAttribute(k, attributes[k]); });
    return node;
  }

  function clock(seconds) {
    var s = Math.floor(seconds), pad = function (n) { return String(n).padStart(2, '0'); };
    return (s >= 3600 ? Math.floor(s / 3600) + ':' : '') + pad(Math.floor(s / 60) % 60) + ':' + pad(s % 60);
  }

  function size(bytes) { return (bytes / 1048576).toFixed(1).replace('.', ',') + ' Mo'; }

  // Ce que dit la ligne d'état pendant l'envoi : ce qui est à l'abri, et où.
  function said(state) {
    if (state.message) return state.message;
    if (state.offline) {
      return 'Réseau coupé : ' + size(state.waiting) + ' en attente' +
        (state.local ? ', gardés sur ce poste. L\'enregistrement continue.' : '. L\'enregistrement continue.');
    }
    if (state.phase === 'sending') return 'Fin de l\'envoi : ' + size(state.waiting) + ' à venir. Gardez la page ouverte.';
    return size(state.sent) + ' sur WAMA' + (state.local ? '' : ' (sans copie sur ce poste)');
  }

  function wire(pane) {
    if (pane.dataset.sourcesWired) return;
    pane.dataset.sourcesWired = '1';
    var card = pane.closest('[data-wama-ports]');
    var zone = card.querySelector('[data-sources-zone]'), list = zone.querySelector('[data-sources-list]');
    var note = pane.querySelector('[data-take-note]'), record = pane.querySelector('[data-take-record]');
    var time = zone.querySelector('[data-take-clock]'), kept = pane.querySelector('[data-takes-kept]');
    var sources = [], count = 0, take = null, busy = false, ticking = null;

    function say(text) { note.textContent = text; }
    function refused(err, kind) { say(err.explained || !kind ? err.message : WamaCapture.explain(err, kind)); }

    function refresh() {
      zone.classList.toggle('is-idle', !sources.length);
      record.disabled = busy || !sources.length;
      record.querySelector('span').textContent = take ? 'Arrêter' : 'Enregistrer';
      record.querySelector('i').className = take ? 'fas fa-stop' : 'fas fa-circle';
      card.querySelectorAll('[data-source-add], [data-source-remove], [data-source-device], [data-source-name]')
        .forEach(function (b) { b.disabled = busy || !!take; });
      sources.forEach(function (s) { s.node.classList.toggle('is-recording', !!take && !s.lost); });
    }

    function constraints(source) {
      var wanted = Object.assign({}, source.kind === 'microphone' ? RAW_SOUND : FINE_IMAGE);
      if (source.device) wanted.deviceId = { exact: source.device };
      return source.kind === 'microphone' ? { audio: wanted } : { video: wanted };
    }

    function open(source) {
      return (source.kind === 'screen' ? WamaCapture.openScreen({ sound: true })
        : WamaCapture.open(constraints(source), { fallback: true, onFallback: function () {
          source.device = '';
          say('Cet appareil ne répond plus : celui par défaut le remplace.');
        } })).then(function (stream) {
          if (source.gone) { WamaCapture.close(stream); return; }
          source.stream = stream;
          source.lost = false;
          show(source);
        });
    }

    function show(source) {
      var view = source.node.querySelector('.wama-source-view');
      view.querySelectorAll('video, i').forEach(function (n) { n.remove(); });
      if (source.kind === 'microphone') {
        view.appendChild(element('i', 'fas fa-microphone fa-2x', { 'aria-hidden': 'true' }));
      } else {
        var video = element('video', '', { playsinline: '', autoplay: '' });
        video.muted = true;                 // l'aperçu ne se réenregistre pas par le micro
        video.srcObject = source.stream;
        view.appendChild(video);
      }
      meter(source, view.querySelector('.wama-source-level'));
      source.stream.getTracks().forEach(function (t) {
        t.addEventListener('ended', function () { if (!source.gone) lost(source); });
      });
      if (source.kind !== 'screen') devices(source);
    }

    // Le niveau du son : un micro muet se voit avant la prise, pas après.
    function meter(source, bar) {
      if (source.meter) { source.meter.close(); source.meter = null; }
      var Context = global.AudioContext || global.webkitAudioContext;
      if (!Context || !source.stream.getAudioTracks().length) { bar.style.width = 0; return; }
      var context = source.meter = new Context(), analyser = context.createAnalyser();
      analyser.fftSize = 512;
      context.createMediaStreamSource(source.stream).connect(analyser);
      var samples = new Uint8Array(analyser.fftSize);
      (function draw() {
        if (source.meter !== context) return;
        analyser.getByteTimeDomainData(samples);
        var peak = 0;
        for (var i = 0; i < samples.length; i++) peak = Math.max(peak, Math.abs(samples[i] - 128));
        bar.style.width = Math.min(100, peak / 1.28) + '%';
        global.requestAnimationFrame(draw);
      })();
    }

    function devices(source) {
      var choice = source.node.querySelector('[data-source-device]');
      WamaCapture.devices(source.kind).then(function (found) {
        var used = WamaCapture.trackSettings(source.stream, source.kind).deviceId;
        choice.textContent = '';
        found.forEach(function (d) {
          var option = element('option', '', { value: d.deviceId });
          option.textContent = d.label;
          option.selected = d.deviceId === used;
          choice.appendChild(option);
        });
        choice.hidden = found.length < 2;
      });
    }

    function lost(source) {
      if (source.lost) return;
      source.lost = true;
      source.node.classList.add('is-lost');
      say('« ' + source.label() + ' » s\'est arrêtée' + (take ? ' ; les autres continuent.' : '.'));
      refresh();
    }

    function remove(source) {
      source.gone = true;
      if (source.meter) { source.meter.close(); source.meter = null; }
      WamaCapture.close(source.stream);
      source.node.remove();
      sources = sources.filter(function (s) { return s !== source; });
      refresh();
    }

    function add(kind, name) {
      var node = element('div', 'wama-source position-relative', { 'data-source': kind });
      var view = element('div', 'wama-source-view');
      view.appendChild(element('div', 'wama-source-level'));
      var title = element('input', 'form-control form-control-sm', { type: 'text', maxlength: '60', 'data-source-name': '',
        'aria-label': 'Nom de la source', placeholder: name });
      var source = { id: kind + '-' + (++count), kind: kind, node: node, device: '', stream: null,
        label: function () { return title.value.trim() || name; } };
      node.appendChild(view);
      node.appendChild(title);
      if (kind !== 'screen') {
        var choice = element('select', 'form-select form-select-sm', { 'data-source-device': '', 'aria-label': 'Appareil' });
        choice.hidden = true;
        choice.addEventListener('change', function () {
          source.device = choice.value;
          WamaCapture.close(source.stream);
          open(source).catch(function (err) { refused(err, kind); remove(source); });
        });
        node.appendChild(choice);
      }
      var close = element('button', 'btn-close', { type: 'button', 'data-source-remove': '', 'aria-label': 'Retirer cette source' });
      close.addEventListener('click', function () { remove(source); });
      node.appendChild(close);
      return open(source).then(function () {
        sources.push(source);
        list.appendChild(node);
        say('Prêt : ' + sources.length + ' source' + (sources.length > 1 ? 's' : '') + '.');
        refresh();
      }, function (err) { refused(err, kind); });
    }

    function deliver(files) {
      var input = document.getElementById(pane.dataset.liveTarget);
      WamaApp.designateInto(input, files.map(function (f) { return { designation: f.path, name: f.name }; }));
      say('Prise prête (' + files.length + ' fichier' + (files.length > 1 ? 's' : '') + ') : « Ajouter à la file » la garde.');
      keptTakes();
    }

    function start() {
      // Une source arrêtée entre deux prises se rouvre ; l'écran se redemande, dans ce clic même.
      var closed = sources.filter(function (s) { return s.lost; });
      return Promise.all(closed.map(function (s) {
        return open(s).then(function () { s.node.classList.remove('is-lost'); });
      })).then(function () {
        return WamaCapture.session(sources.map(function (s) {
          return { id: s.id, kind: s.kind, label: s.label(), stream: s.stream };
        }));
      }).then(function (session) {
        return WamaLiveTake.start(session, { onState: function (state) { if (state.phase !== 'done') say(said(state)); } });
      }).then(function (started) {
        take = started;
        var began = performance.now();
        ticking = setInterval(function () { time.textContent = clock((performance.now() - began) / 1000); }, 500);
      });
    }

    function stop() {
      clearInterval(ticking);
      var ending = take;
      take = null;
      return ending.stop().then(deliver);
    }

    record.addEventListener('click', function () {
      busy = true;
      var going = take ? stop() : start();
      refresh();
      going.catch(function (err) { refused(err); }).then(function () { busy = false; refresh(); });
    });
    pane.querySelectorAll('[data-source-add]').forEach(function (button) {
      button.addEventListener('click', function () { add(button.dataset.sourceAdd, button.textContent.trim()); });
    });

    // Les prises gardées que rien n'utilise : les reprendre, ou les jeter.
    function keptTakes() {
      var input = document.getElementById(pane.dataset.liveTarget);
      WamaLiveTake.pending().then(function (found) {
        var held = WamaApp.inputEntries(input).map(function (e) { return e.designation; });
        kept.textContent = '';
        found.filter(function (t) { return !t.files.some(function (f) { return held.indexOf(f.path) !== -1; }); })
          .forEach(function (t) {
            var line = element('div', '', { 'data-take': t.take });
            line.appendChild(document.createTextNode('Prise du ' + t.began + ', pas encore dans la file '));
            [['Reprendre', 'btn-outline-info', function () { return WamaLiveTake.resume(t.take).then(deliver); }],
             ['Jeter', 'btn-outline-danger', function () { return WamaLiveTake.discard(t.take); }]].forEach(function (g) {
              var button = element('button', 'btn btn-sm ' + g[1] + ' me-1', { type: 'button' });
              button.textContent = g[0];
              button.addEventListener('click', function () {
                if (g[0] === 'Jeter' && !global.confirm('Jeter cette prise ? Ses fichiers seront effacés.')) return;
                button.disabled = true;
                g[2]().then(function () { line.remove(); }, function (err) { refused(err); button.disabled = false; });
              });
              line.appendChild(button);
            });
            kept.appendChild(line);
          });
      }, function () {});                   // sans réponse, rien à proposer : la page reste utilisable
    }

    if (!WamaCapture.available()) say(WamaCapture.explain({ reason: 'insecure' }, 'camera'));
    keptTakes();
    refresh();
  }

  function wireAll() { document.querySelectorAll('[data-live-sources]').forEach(wire); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', wireAll); else wireAll();

  global.WamaLiveSources = { wire: wire, said: said, clock: clock };
})(window);
