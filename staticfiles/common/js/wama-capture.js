/*
 * WamaCapture — la CAPTURE caméra / micro / écran du navigateur, brique commune (montée par base.html).
 *
 * POURQUOI (2026-10-26, décision de Fabien : « la brique commune, méticuleusement, sans rien
 * casser, sans rien perdre »). Quatre pages ouvraient la caméra ou le micro, chacune à sa façon —
 * l'écoute de l'assistant (`wama-assistant-listen.js`), l'enregistrement de la médiathèque
 * (`library-add.js`), les mains (`wama-hands.js`) et le temps réel du Face Analyzer. Chacune avait
 * une partie de ce qu'il faut, aucune le tout : le contexte sécurisé vérifié par deux sur quatre,
 * cinq messages de refus chez l'une, un seul chez l'autre, aucun chez la troisième ; le repli sur
 * la caméra par défaut chez les mains seulement ; et une caméra ouverte pour lire les NOMS des
 * périphériques, jamais refermée (Face Analyzer : le voyant restait allumé deux fois).
 *
 * CE QUE FAIT LA BRIQUE — l'accès au périphérique, rien de ce qu'on fait du flux (le découpage de
 * la parole reste à l'écoute, les gestes aux mains) :
 *   available()                 la page peut-elle demander caméra / micro (https ou localhost) ?
 *   open(constraints, opts)     → Promise<MediaStream>. Refus : une Error dont `message` est LISIBLE
 *                               (`explain`), `reason` le nom d'origine ('insecure' hors contexte
 *                               sécurisé), `cause` l'erreur du navigateur. `opts.fallback` : une
 *                               caméra / un micro CHOISI qui ne répond plus → celui par défaut, et
 *                               `opts.onFallback(err)` le dit à la page (qui oublie son choix).
 *   close(stream)               rend les pistes (sans danger sur null, ou deux fois).
 *   devices(kind, {ask})        → [{deviceId, label}] ; `kind` 'camera' | 'microphone'. Les noms ne
 *                               sont donnés qu'après une autorisation : `ask` l'obtient par un flux
 *                               bref, REFERMÉ aussitôt. Sans `ask`, ne rejette jamais ([] au pire).
 *   permission(kind)            → Promise<'granted'|'denied'|'prompt'|'unknown'>, sans rien demander.
 *   trackSettings(stream, kind) ce que le périphérique a réellement accordé (taille, écho…).
 *   trackLabel(stream, kind)    le nom du périphérique ouvert ('' si le navigateur le tait).
 *   zoomRange(stream)           le zoom MATÉRIEL de la caméra {min, max, step}, ou null.
 *   setZoom(stream, value)      → Promise ; borné à la plage, sans effet si la caméra refuse.
 *   record(stream, {type, slice}) → {state(), stop() → Promise<Blob|null>, seconds(), over}, ou null
 *                               sans MediaRecorder. `over` : la promesse de la fin, que la page l'ait
 *                               demandée ou que le périphérique soit parti (débranché, partage arrêté)
 *                               — ce qui a été enregistré avant est GARDÉ. `slice` (ms) : rend
 *                               l'enregistrement par morceaux au lieu de tout tenir jusqu'à la fin.
 *                               `onPacket(blob)` : chaque morceau est REMIS à la page au lieu d'être gardé
 *                               (`stop()` rend alors null) ; `format` : celui de `format(kind)`.
 *   format(kind)                {mime, extension} de ce que CE navigateur enregistre pour cette sorte de
 *                               source, ou null — à dire avant le premier morceau (`wama-live-take.js`).
 *   available('screen'), openScreen({sound}) → le PARTAGE D'ÉCRAN (écran, fenêtre ou onglet : c'est la
 *                               personne qui choisit, dans la fenêtre du navigateur). À appeler DANS le
 *                               clic. `sound` : le son de l'écran, quand le navigateur l'offre.
 *   session([{kind, id, label, constraints, sound}]) → Promise<Session> : PLUSIEURS sources à la fois
 *                               (`kind` 'camera' | 'microphone' | 'screen'), CHACUNE dans SON fichier,
 *                               pour que la mise en page et le mixage se fassent après (2026-12-28,
 *                               `ROADMAP §32.8` ①). Tout ou rien : une source refusée referme les
 *                               autres, et l'erreur la nomme (`err.source`).
 *     .sources()                [{id, kind, label, stream}] — de quoi les montrer avant de lancer.
 *     .state()                  'ready' | 'recording' | 'stopped'
 *     .start({onPacket})        tous les enregistreurs dans le même geste. `onPacket(source, blob)` : les
 *                               morceaux au fil de l'eau, les fichiers de `stop()` étant alors vides.
 *     Une source peut arriver OUVERTE (`stream`) : la page qui la montrait la garde, et la refermera.
 *     .stop()                   → Promise<[{id, kind, label, blob, seconds, lost}]>, et rend les
 *                               périphériques. Tous les fichiers COMMENCENT AU MÊME INSTANT : aucun
 *                               décalage n'est à appliquer (mesuré le 2026-12-28 sous Chromium, un
 *                               éclair et un bip simultanés dans deux fichiers : 7 à 25 ms d'écart sur
 *                               douze prises, moins d'une image ; corriger par l'événement `start` des
 *                               enregistreurs, en retard de 55 ms, l'aggravait à 62). Reste le retard
 *                               propre à chaque appareil réel, que seul le contenu peut dire.
 *                               `lost` : la source s'est arrêtée avant les autres (`seconds` plus court).
 *     .close()                  renonce : rien n'est rendu, les périphériques le sont.
 *     `opts.onLost(source)`     dit à la page qu'une source vient de s'arrêter ; les autres continuent.
 *   explain(err, kind)          le message lisible d'un refus (celui d'`open` rendu tel quel).
 * Et en quittant la page (`pagehide`), tout flux ouvert par la brique est rendu : une page gardée
 * en cache par le navigateur ne garde pas la caméra allumée.
 *
 * Chargée par base.html AVANT ses consommateurs ; aucune dépendance.
 */
(function (global) {
  'use strict';

  // Les mots de chaque périphérique, pour des messages accordés (« la caméra est utilisée… »).
  var WORDS = {
    camera: { noun: 'La caméra', short: 'Caméra', refused: 'Caméra refusée : autorisez-la', none: 'Aucune caméra détectée sur ce poste',
              remote: 'rediriger la webcam', used: 'La caméra est utilisée', input: 'videoinput', unnamed: 'Caméra' },
    microphone: { noun: 'Le micro', short: 'Micro', refused: 'Micro refusé : autorisez-le', none: 'Aucun micro détecté sur ce poste',
                  remote: "activer l'enregistrement audio à distance", used: 'Le micro est utilisé', input: 'audioinput', unnamed: 'Micro' },
    // L'écran n'est pas un périphérique que l'on autorise une fois : la personne le choisit à chaque
    // fois, et peut renoncer. Ses refus ont donc leurs propres phrases.
    screen: { noun: "Le partage d'écran", short: "Partage d'écran", unnamed: 'Écran', said: {
      NotAllowedError: "Partage d'écran annulé ou refusé : choisissez un écran, une fenêtre ou un onglet, puis « Partager ».",
      InvalidStateError: "Le partage d'écran se demande par un clic : recommencez.",
      NotFoundError: 'Aucun écran à partager sur ce poste.',
      NotReadableError: 'Le système de ce poste empêche de capturer cet écran.',
      unsupported: "Ce navigateur ne sait pas partager l'écran (c'est le cas des téléphones et des tablettes).",
    } },
  };
  // L'adresse sécurisée de l'instance, dite dans le message quand la page est servie en http : son
  // adresse PUBLIQUE déclarée (`WAMA_PUBLIC_URL`, posée par base.html sur cette balise), si elle
  // est en https. Rien sinon — jusqu'au 2026-10-26 une adresse écrite ici, fausse ailleurs.
  var script = global.document && document.currentScript;
  var declared = (script && script.getAttribute('data-public-url')) || '';
  var SECURE_ADDRESS = declared.indexOf('https://') === 0 ? declared : '';

  var open_ = [];                         // les flux ouverts par la brique, rendus au `pagehide`

  function words(kind) { return WORDS[kind] || WORDS.camera; }
  function now() { return (global.performance && performance.now) ? performance.now() : Date.now(); }
  function kindOf(constraints) { return constraints && constraints.video ? 'camera' : 'microphone'; }

  function available(kind) {
    var need = kind === 'screen' ? 'getDisplayMedia' : 'getUserMedia';
    return !!(global.isSecureContext && global.navigator && navigator.mediaDevices && navigator.mediaDevices[need]);
  }

  function explain(err, kind) {
    if (err && err.explained) return err.message;       // déjà rendue lisible par `open`
    var w = words(kind), name = err && (err.reason || err.name);
    if (name === 'insecure') {
      return w.noun + " n'est disponible qu'en connexion sécurisée : https" +
        (SECURE_ADDRESS ? ' (' + SECURE_ADDRESS + ')' : '') + " ou l'adresse localhost.";
    }
    if (w.said && w.said[name]) return w.said[name];
    if (w.refused && (name === 'NotAllowedError' || name === 'SecurityError')) {
      return w.refused + " pour ce site (cadenas de la barre d'adresse › " + w.short + ').';
    }
    if (w.none && (name === 'NotFoundError' || name === 'OverconstrainedError')) {
      return w.none + ' (en bureau à distance : ' + w.remote + ').';
    }
    if (w.used && name === 'NotReadableError') return w.used + ' par une autre application.';
    return w.short + ' indisponible : ' + ((err && err.message) || name || 'erreur inconnue');
  }

  // L'erreur rendue aux pages : lisible, et qui garde l'origine.
  function failure(err, kind) {
    var e = new Error(explain(err, kind));
    e.reason = (err && (err.reason || err.name)) || '';
    e.cause = err;
    e.explained = true;
    return e;
  }

  function track(stream, kind) {
    if (!stream) return null;
    var list = kind === 'microphone' ? stream.getAudioTracks() : stream.getVideoTracks();
    return list[0] || null;
  }

  function close(stream) {
    if (!stream) return;
    var i = open_.indexOf(stream);
    if (i !== -1) open_.splice(i, 1);
    stream.getTracks().forEach(function (t) {
      if (t.readyState !== 'ended') { try { t.stop(); } catch (_) {} }
    });
  }

  // Le périphérique CHOISI retiré de la demande : celui par défaut (la caméra de face).
  function withoutChoice(constraints) {
    var out = {};
    Object.keys(constraints).forEach(function (k) {
      var c = constraints[k];
      if (!c || typeof c !== 'object' || !c.deviceId) { out[k] = c; return; }
      var copy = {};
      Object.keys(c).forEach(function (key) { if (key !== 'deviceId') copy[key] = c[key]; });
      if (k === 'video') copy.facingMode = 'user';
      out[k] = copy;
    });
    return out;
  }

  function chose(constraints) {
    return ['video', 'audio'].some(function (k) {
      return constraints[k] && typeof constraints[k] === 'object' && constraints[k].deviceId;
    });
  }

  function keep(stream) { open_.push(stream); return stream; }

  function open(constraints, opts) {
    opts = opts || {};
    var kind = kindOf(constraints);
    if (!available()) return Promise.reject(failure({ reason: 'insecure' }, kind));
    return navigator.mediaDevices.getUserMedia(constraints).then(keep, function (err) {
      var refused = err && (err.name === 'NotAllowedError' || err.name === 'SecurityError');
      if (!opts.fallback || refused || !chose(constraints)) throw failure(err, kind);
      if (opts.onFallback) { try { opts.onFallback(err); } catch (_) {} }
      return navigator.mediaDevices.getUserMedia(withoutChoice(constraints)).then(keep, function (again) {
        throw failure(again, kind);
      });
    });
  }

  function openScreen(opts) {
    if (!available('screen')) {
      return Promise.reject(failure({ reason: global.isSecureContext ? 'unsupported' : 'insecure' }, 'screen'));
    }
    return navigator.mediaDevices.getDisplayMedia({ video: true, audio: !!(opts && opts.sound) })
      .then(keep, function (err) { throw failure(err, 'screen'); });
  }

  function devices(kind, opts) {
    var w = words(kind);
    function raw() {
      if (!global.navigator || !navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) return Promise.resolve([]);
      return navigator.mediaDevices.enumerateDevices().catch(function () { return []; }).then(function (all) {
        return all.filter(function (d) { return d.kind === w.input; });
      });
    }
    function named(found) {
      return found.map(function (d, i) { return { deviceId: d.deviceId, label: d.label || (w.unnamed + ' ' + (i + 1)) }; });
    }
    if (!(opts && opts.ask)) return raw().then(named);
    // Les noms n'existent qu'une fois l'accès accordé : un flux bref, refermé aussitôt.
    return raw().then(function (found) {
      if (found.length && found.every(function (d) { return d.label; })) return named(found);
      return open(kind === 'microphone' ? { audio: true } : { video: true }).then(function (probe) {
        close(probe);
        return raw().then(named);
      });
    });
  }

  function permission(kind) {
    if (!global.navigator || !navigator.permissions || !navigator.permissions.query) return Promise.resolve('unknown');
    return navigator.permissions.query({ name: kind === 'microphone' ? 'microphone' : 'camera' })
      .then(function (status) { return status.state; }, function () { return 'unknown'; });
  }

  function trackSettings(stream, kind) {
    var t = track(stream, kind || 'camera');
    return (t && t.getSettings) ? t.getSettings() : {};
  }

  // Un écran partagé se nomme par ce que la personne a choisi : le navigateur ne donne qu'un
  // identifiant technique (« screen:0:0 »).
  var SURFACES = { monitor: 'Écran', window: 'Fenêtre', browser: 'Onglet' };

  function trackLabel(stream, kind) {
    var t = track(stream, kind || 'camera');
    if (kind === 'screen') return SURFACES[trackSettings(stream, kind).displaySurface] || '';
    return (t && t.label) || '';
  }

  function zoomRange(stream) {
    var t = track(stream, 'camera');
    var caps = (t && t.getCapabilities) ? t.getCapabilities() : {};
    return caps.zoom || null;
  }

  function setZoom(stream, value) {
    var z = zoomRange(stream);
    if (!z) return Promise.resolve();
    var v = Math.min(z.max, Math.max(z.min, value == null ? z.min : value));
    return track(stream, 'camera').applyConstraints({ advanced: [{ zoom: v }] }).catch(function () {});
  }

  function record(stream, opts) {
    opts = opts || {};
    if (!stream || !global.MediaRecorder) return null;
    var recorder, chunks = [], asked = false, began = now(), stopped = null, finish;
    var over = new Promise(function (resolve) { finish = resolve; });
    try {
      recorder = opts.format ? new global.MediaRecorder(stream, { mimeType: opts.format.mime })
                             : new global.MediaRecorder(stream);
    } catch (_) { return null; }
    recorder.ondataavailable = function (e) {
      if (!e.data || !e.data.size) return;
      if (opts.onPacket) opts.onPacket(e.data); else chunks.push(e.data);
    };
    // Demandée ou non : un micro débranché arrête l'enregistreur de lui-même, et ce qu'il avait
    // enregistré se perdait (`stop()` rendait null sur un enregistreur déjà arrêté, jusqu'au 2026-12-28).
    recorder.onstop = function () {
      stopped = now();
      finish(!opts.onPacket && (asked || chunks.length)
        ? new Blob(chunks, { type: recorder.mimeType || opts.type || 'audio/webm' }) : null);
    };
    try { if (opts.slice) recorder.start(opts.slice); else recorder.start(); } catch (_) { return null; }
    return {
      state: function () { return recorder.state; },
      seconds: function () { return ((stopped === null ? now() : stopped) - began) / 1000; },
      over: over,
      stop: function () {
        if (!asked && recorder.state !== 'inactive') { asked = true; recorder.stop(); }
        return over;
      },
    };
  }

  // Ce que les navigateurs savent écrire, dans l'ordre : Chrome et Firefox, puis Safari.
  var FORMATS = {
    video: [['video/webm', '.webm'], ['video/mp4', '.mp4']],
    audio: [['audio/webm', '.weba'], ['audio/ogg', '.ogg'], ['audio/mp4', '.m4a']],
  };

  function format(kind) {
    var known = global.MediaRecorder && global.MediaRecorder.isTypeSupported;
    var found = known && FORMATS[kind === 'microphone' ? 'audio' : 'video']
      .filter(function (f) { return global.MediaRecorder.isTypeSupported(f[0]); })[0];
    return found ? { mime: found[0], extension: found[1] } : null;
  }

  // Un morceau par seconde : le navigateur range les morceaux hors de la mémoire de la page, qui sans
  // cela tiendrait tout un cours filmé jusqu'à son dernier instant.
  var SESSION_SLICE_MS = 1000;

  function openSource(source) {
    if (source.kind === 'screen') return openScreen({ sound: source.sound });
    var wanted = source.constraints || true;
    return open(source.kind === 'microphone' ? { audio: wanted } : { video: wanted });
  }

  function session(wanted, opts) {
    opts = opts || {};
    var sources = wanted.map(function (s, i) {
      return { id: s.id || (s.kind + '-' + (i + 1)), kind: s.kind, label: s.label || '', ask: s,
               stream: s.stream || null, given: !!s.stream, take: null, lost: false };
    });
    var state = 'ready';
    function closeAll() { sources.forEach(function (s) { if (!s.given) close(s.stream); }); }

    // Les écrans D'ABORD, et le premier dans l'appel même : le navigateur ne les donne que dans le clic,
    // que la question posée pour la caméra ou le micro laisserait expirer.
    var order = sources.filter(function (s) { return s.kind === 'screen'; })
      .concat(sources.filter(function (s) { return s.kind !== 'screen'; }));
    function openFrom(i) {
      if (i === order.length) return Promise.resolve();
      var s = order[i];
      return (s.given ? Promise.resolve(s.stream) : openSource(s.ask)).then(function (stream) {
        s.stream = stream;
        s.label = s.label || trackLabel(stream, s.kind) || words(s.kind).unnamed;
        return openFrom(i + 1);
      }, function (err) {
        closeAll();
        err.source = s.id;
        throw err;
      });
    }

    function start(how) {
      if (state !== 'ready') return;
      var onPacket = how && how.onPacket;
      sources.forEach(function (s) {
        s.take = record(s.stream, onPacket ? { slice: SESSION_SLICE_MS, format: format(s.kind),
                                               onPacket: function (blob) { onPacket(s, blob); } }
                                           : { slice: SESSION_SLICE_MS });
      });
      var mute = sources.filter(function (s) { return !s.take; })[0];
      if (mute) {
        state = 'stopped';
        closeAll();
        var err = new Error('Ce navigateur ne sait pas enregistrer « ' + mute.label + ' ».');
        err.source = mute.id;
        err.explained = true;
        throw err;
      }
      state = 'recording';
      sources.forEach(function (s) {
        s.take.over.then(function () {
          if (state !== 'recording') return;
          if (!s.given) close(s.stream);
          if (opts.onLost) { try { opts.onLost({ id: s.id, kind: s.kind, label: s.label }); } catch (_) {} }
        });
      });
    }

    var ended = null;
    function stop() {
      if (ended) return ended;
      if (state !== 'recording') { close_(); return Promise.resolve([]); }
      state = 'stopped';
      sources.forEach(function (s) { if (s.take.state() === 'inactive') s.lost = true; });
      ended = Promise.all(sources.map(function (s) { return s.take.stop(); })).then(function (blobs) {
        closeAll();
        return sources.map(function (s, i) {
          return { id: s.id, kind: s.kind, label: s.label, blob: blobs[i], seconds: s.take.seconds(), lost: s.lost };
        });
      });
      return ended;
    }

    function close_() { state = 'stopped'; closeAll(); }

    return openFrom(0).then(function () {
      return {
        sources: function () {
          return sources.map(function (s) { return { id: s.id, kind: s.kind, label: s.label, stream: s.stream }; });
        },
        state: function () { return state; },
        start: start,
        stop: stop,
        close: close_,
      };
    });
  }

  if (global.addEventListener) {
    global.addEventListener('pagehide', function () { open_.slice().forEach(close); });
  }

  global.WamaCapture = {
    available: available,
    open: open,
    openScreen: openScreen,
    close: close,
    devices: devices,
    permission: permission,
    trackSettings: trackSettings,
    trackLabel: trackLabel,
    zoomRange: zoomRange,
    setZoom: setZoom,
    record: record,
    format: format,
    session: session,
    explain: explain,
  };
})(window);
