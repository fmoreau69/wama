/*
 * WamaAssistantVoice — la VOIX de l'assistant, brique commune (accueil + volet droit).
 *
 * POURQUOI. Jusqu'au 2026-09-22 la vocalisation (nettoyage du Markdown, découpage en phrases,
 * appel `/api/tts-kokoro/`, lecture par l'avatar ou par le canal commun) vivait dans `home.html`,
 * et « voix activée » n'était qu'une clé de `localStorage`. Le mini-chat du volet (toutes les
 * pages) devait parler exactement pareil : c'est donc ici, une fois. Demande de Fabien : un
 * bouton UNIQUE qui, pendant une lecture, l'ARRÊTE, et sinon coupe/rétablit la voix (muet) —
 * « actuellement, quand une lecture est active, on ne peut pas l'arrêter ».
 *
 * CONTRAT.
 *   configure({enabled, voice, lang, settingsUrl}) : état initial (préférence DURABLE `voice`
 *       de l'assistant, rendue en data-* par base.html ; `voice` = nom Kokoro, vide = voix de
 *       la langue du profil, choisie côté serveur).
 *   speak(text)      : vocalise (par phrases, la suivante demandée pendant la lecture) — si la
 *       voix est activée ; rend une Promise résolue à la fin.
 *   stop()           : coupe la lecture en cours (canal commun ET avatar).
 *   setEnabled(on)   : muet / actif, PERSISTÉ par la même route que les réglages de l'assistant.
 *   isAudible()      : la voix JOUE (premier son du tour passé), ou sort encore du haut-parleur
 *       (latence de sortie). Un tour ouvert qui n'a rien joué encore ne l'est pas.
 *   isOwnSpeech(text, heardAt) : une phrase entendue au micro n'est-elle que l'ÉCHO de ce que
 *       la voix disait ? — lu par l'écoute de la conversation (`wama-assistant-listen.js`).
 *   bindButton(btn)  : câble le bouton à trois états — ⏹ pendant une lecture (clic = arrêter),
 *       🔊 voix active (clic = muet), 🔇 muet (clic = réactiver). Plusieurs boutons peuvent
 *       être câblés (accueil + volet) : ils reflètent le même état.
 *   continueReply(text) : la réponse ENTIÈRE d'un tour que la page précédente n'avait reçue qu'en
 *       partie (le chat la lui passe quand il l'affiche) — la voix en dit la suite, après la
 *       reprise. Sans effet si rien n'était en suspens, ou si le texte ne prolonge pas ce qui a
 *       été reçu.
 *
 * Changer de page ne coupe plus la réponse (2026-12-05) : la page suivante reprend au début de la
 * phrase coupée — voir « La voix SURVIT à un changement de page » plus bas.
 *
 * Ce qui reste hors d'ici : le CHOIX de la voix (sélecteur de l'accueil, qui passe `voice`) et
 * le rendu 3D (`wama-avatar.js`, auquel on confie l'audio quand il est prêt).
 */
(function (global) {
  'use strict';

  var CHUNK_MIN_CHARS = 60;
  var state = { enabled: true, speaking: false, lang: 'fr', settingsUrl: '' };
  var listeners = [];
  // Les attentes du silence de l'avatar, une par appel (revérification du 2026-12-06 : un seul
  // intervalle partagé, effacé par l'appel suivant, laissait la première attente pendue).
  var avatarPolls = [];

  // ── Ce que la voix a DIT, et jusqu'à quand on l'entend (2026-10-13) ───────────────────────
  // La conversation vocale (`wama-assistant-listen.js`) a pris la fin d'une réponse pour une
  // réplique : « … si vous avez besoin d'autre chose » est reparti comme message de l'utilisateur,
  // et l'assistant s'est répondu. Le haut-parleur joue encore APRÈS la fin de l'audio (latence de
  // sortie, mesurée par le navigateur), et le micro l'entend. Ce qui tranche n'est pas
  // l'acoustique — l'annulation d'écho du navigateur ne couvre pas toujours ce que la page joue —
  // mais le TEXTE : la voix sait ce qu'elle vient de dire.
  //: Part des mots d'une phrase entendue qui doivent se retrouver, DANS L'ORDRE, dans ce que la
  //: voix vient de dire pour qu'elle soit son écho. Sous 1 : la transcription d'un écho perd ou
  //: déforme des mots ; mesuré sur l'écho du 13/10, la part était de 1.
  var ECHO_SHARE = 0.8;
  var said = { words: [], audibleUntil: 0 };    // le tour de parole en cours, ou le dernier
  //: Le tour de parole COURANT de la voix (2026-10-27). `stop()` l'avance : un tour arrêté ne
  //: joue plus rien et ne redevient jamais audible. C'est aussi lui, et non le jeton du canal
  //: commun, qui dit si la fin d'un tour doit rendre le silence — un autre lecteur qui prend le
  //: canal (Synthesizer) coupait la voix sans que la fin du tour la déclare muette : l'écoute de
  //: la conversation, qui la croyait encore audible, restait sourde pour de bon.
  var current = 0;

  function speechWords(text) {
    return String(text || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '')
      .split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  }

  // Le son quitte le haut-parleur après la latence de sortie : celle que l'avatar mesure.
  function markSilent() {
    var latency = avatarReady() ? global.WamaAvatar.outputLatencyMs() : 0;
    said.audibleUntil = Date.now() + latency;
  }

  /** La voix de l'assistant s'entend-elle encore ? (joue, ou sort encore du haut-parleur).
   *  Un tour OUVERT qui n'a encore rien joué — l'assistant réfléchit — ne s'entend pas
   *  (2026-10-27) : l'écoute de la conversation y reste ordinaire. */
  function isAudible() {
    return Date.now() < said.audibleUntil;
  }

  /**
   * `text` (une phrase entendue au micro, dont le son a commencé à `heardAt`, en ms) n'est-il que
   * l'écho de ce que la voix disait ? Il faut les DEUX : entendu pendant que la voix était
   * audible — une réponse de l'utilisateur qui reprend les mots de l'assistant APRÈS qu'il s'est
   * tu n'est pas un écho —, et fait de ses mots, dans l'ordre.
   */
  function isOwnSpeech(text, heardAt) {
    if (!said.words.length || !(heardAt <= said.audibleUntil)) return false;
    var words = speechWords(text);
    if (!words.length) return false;
    var at = 0, found = 0;
    words.forEach(function (word) {
      var index = said.words.indexOf(word, at);
      if (index >= 0) { found++; at = index + 1; }
    });
    return found / words.length >= ECHO_SHARE;
  }
  // ⚠ La page qui se DÉCHARGE abandonne les requêtes en vol, et le navigateur rend alors
  // `TypeError: Failed to fetch` — indiscernable d'un service TTS en panne si on le journalise.
  // Mesuré au smoke du 2026-09-26 : changer de page pendant une vocalisation écrivait une
  // erreur rouge en console à chaque fois. On note le départ, et on se tait à partir de là.
  var leaving = false;
  // `beforeunload` ne fait que TAIRE les erreurs : il peut être ANNULÉ (modifications non
  // enregistrées, `wama-surface.js`) — la page qui reste alors en vie reparle normalement une
  // seconde plus tard, et rien n'est ni arrêté ni gardé. Le départ réel, c'est `pagehide`.
  global.addEventListener('beforeunload', function () {
    leaving = true;
    setTimeout(function () { leaving = false; }, 1000);
  });
  global.addEventListener('pagehide', function () {
    rememberOnLeave();                        // AVANT l'arrêt : `stop()` clôt le tour
    leaving = true;
    stop();
    // Ce qui a été gardé appartient désormais à la page SUIVANTE : celle-ci, si le cache
    // aller-retour la rend, ne doit ni redire la suite ni rejouer une reprise au premier clic.
    tail = null;
    afterResume = null;
    waitingResume = null;
    lastReply = '';
    if (cancelGestureWait) cancelGestureWait();
  });
  // Une page RESTAURÉE par le cache aller-retour du navigateur (retour arrière) n'est pas
  // rechargée : elle repart d'ici, et reprend ce que la page quittée n'avait pas fini de dire —
  // si elle a configuré la voix (sinon, aucun bouton ⏹ pour l'arrêter, cf. `configure`).
  global.addEventListener('pageshow', function (event) {
    if (!event || !event.persisted) return;
    leaving = false;
    if (!configured) return;
    resumeTried = false;
    resumeOnArrival();
  });

  // ── La voix SURVIT à un changement de page (2026-12-05, demande de Fabien) ─────────────────
  // Le navigateur coupe tout son quand une page se ferme : aucune lecture ne la traverse. Ce qui
  // se garde, c'est OÙ la voix en était — la phrase en cours et celles qui restent, au départ
  // (`sessionStorage` : propre à l'ONGLET, un autre onglet ne se met pas à parler) — et le SON des
  // phrases déjà reçues (IndexedDB, au fil de leur arrivée : la fermeture ne laisse pas le temps
  // d'écrire). La page suivante reprend au DÉBUT de la phrase coupée, sans redemander au serveur
  // ce qu'il a déjà dit. ⏹ reste un ARRÊT : un tour arrêté ne laisse rien à reprendre.
  // Une réponse encore en cours d'écriture au départ : ce qui était reçu se reprend, et sa SUITE
  // se dit quand le chat de la nouvelle page affiche la réponse finie (`continueReply`).
  var RESUME_KEY = 'wama-voice-resume';
  var TAB_KEY = 'wama-voice-tab';
  //: Au-delà, la reprise surprendrait plus qu'elle ne servirait (une page lente, un retour arrière).
  var RESUME_WINDOW_MS = 20000;
  //: La suite d'une réponse encore en cours d'écriture s'attend au plus dix minutes (outils longs).
  var TAIL_WINDOW_MS = 600000;
  //: Son refusé par le navigateur (aucun geste sur la nouvelle page) : on attend le premier geste.
  var GESTURE_WAIT_MS = 60000;
  //: Un son gardé que personne n'a repris (onglet fermé) s'efface au chargement suivant.
  var KEPT_AUDIO_MAX_MS = 3600000;

  var log = null;          // le tour en cours : ses phrases, la prochaine à jouer, ses sons gardés
  var tail = null;         // `{received, since, force}` : la suite d'une réponse reçue en partie
  var lastReply = '';      // la dernière réponse entière que le chat a affichée (`continueReply`)
  var afterResume = null;  // `{mine, done}` : la reprise en cours, que la suite attend
  var waitingResume = null; // la reprise qui attend encore le son (un geste) : à regarder si on part
  var cancelGestureWait = null;
  var configured = false;  // la page a donné la préférence durable (`configure`)
  var resumeTried = false;

  function session(op, value) {
    try {
      var store = global.sessionStorage;
      if (!store) return null;
      if (op === 'take') {
        var raw = store.getItem(RESUME_KEY);
        store.removeItem(RESUME_KEY);
        return raw ? JSON.parse(raw) : null;
      }
      if (op === 'put') store.setItem(RESUME_KEY, JSON.stringify(value));
      if (op === 'tab') {
        var tab = store.getItem(TAB_KEY);
        if (!tab) { tab = Math.random().toString(36).slice(2) + Date.now().toString(36); store.setItem(TAB_KEY, tab); }
        return tab;
      }
    } catch (_) { /* stockage refusé (navigation privée) : pas de reprise */ }
    return null;
  }

  // Le SON gardé, une entrée par phrase : `{blob, at}` sous la clé de la phrase. Tout échec se tait
  // (IndexedDB absent ou refusé) : la phrase sera simplement redemandée au serveur.
  var keptDb = null;
  //: IndexedDB qui ne répond pas (un bogue connu de certains navigateurs) : le son se redemande.
  var STORE_WAIT_MS = 2000;
  function within(promise) {
    return Promise.race([promise, new Promise(function (resolve) { setTimeout(resolve, STORE_WAIT_MS, null); })]);
  }
  function audioStore(mode, work) {
    if (!global.indexedDB) return Promise.resolve(null);
    if (!keptDb) {
      keptDb = new Promise(function (resolve) {
        try {
          var open = global.indexedDB.open('wama-voice', 1);
          open.onupgradeneeded = function () { open.result.createObjectStore('speech'); };
          open.onsuccess = function () { resolve(open.result); };
          open.onerror = function () { resolve(null); };
        } catch (_) { resolve(null); }
      });
    }
    return within(keptDb).then(function (db) {
      if (!db) return null;
      return within(new Promise(function (resolve) {
        try {
          var tx = db.transaction('speech', mode);
          var request = work(tx.objectStore('speech'));
          tx.oncomplete = function () { resolve(request ? request.result : null); };
          tx.onerror = tx.onabort = function () { resolve(null); };
        } catch (_) { resolve(null); }
      }));
    });
  }
  // Le texte PRÉPARÉ par le serveur (`X-Spoken`) se garde avec le son : les lèvres de l'avatar
  // se calent dessus, pas sur le Markdown de la phrase.
  function keepAudio(key, blob, spoken) {
    if (key && blob) audioStore('readwrite', function (s) { return s.put({ blob: blob, spoken: spoken || '', at: Date.now() }, key); });
  }
  function keptAudio(key) {
    return audioStore('readonly', function (s) { return s.get(key); })
      .then(function (entry) { return entry && entry.blob ? entry : null; });
  }
  function forgetAudio(keys) {
    var list = (keys || []).filter(Boolean);
    if (list.length) audioStore('readwrite', function (s) { list.forEach(function (k) { s.delete(k); }); return null; });
  }
  function forgetOldAudio() {
    audioStore('readwrite', function (s) {
      var cursor = s.openCursor();
      cursor.onsuccess = function () {
        var c = cursor.result;
        if (!c) return;
        if (!c.value || !(Date.now() - c.value.at < KEPT_AUDIO_MAX_MS)) c.delete();
        c.continue();
      };
      return null;
    });
  }

  /** Le PCM 16 bits mono d'une voix en flux, en WAV (`WamaApp.Speech.wavBytes`, l'écriture commune
   *  à la dictée) : la forme que rejouent le canal et l'avatar. */
  function wavBlob(pcm, rate) {
    return new Blob([global.WamaApp.Speech.wavBytes(pcm, rate)], { type: 'audio/wav' });
  }

  // ── Un son gardé se rejoue par le MÊME lecteur que la voix en direct (2026-12-06) ──────────
  // Fabien, après l'essai : « une 2ème voix démarre et se superpose à la 1ère […] attention que le
  // volume ne fluctue pas ». Rejoué en son ENTIER, un son gardé passait par la file de l'avatar
  // (`speak` : il rend la main tout de suite), et la phrase suivante, reçue en flux, démarrait par
  // dessus ; et les deux chemins de l'avatar ne sortent pas au même volume. Rejoué EN FLUX, il suit
  // le chemin des phrases d'avant et d'après : lecture l'une après l'autre, même volume, mêmes lèvres.
  // Et il reprend là où la phrase avait été coupée, pas à son début.
  //: On recule jusqu'au silence le plus proche (entre deux mots) dans cette fenêtre, en secondes.
  var RESUME_REWIND_S = 0.6;

  /** `{rate, data}` (Int16Array) d'un WAV PCM 16 bits mono, ou null pour toute autre forme. */
  function wavPcm(buffer) {
    try {
      var view = new DataView(buffer), at = 12, rate = 0, format = null;
      var tag = function (i) { return String.fromCharCode(view.getUint8(i), view.getUint8(i + 1), view.getUint8(i + 2), view.getUint8(i + 3)); };
      if (tag(0) !== 'RIFF' || tag(8) !== 'WAVE') return null;
      while (at + 8 <= view.byteLength) {
        var id = tag(at), size = view.getUint32(at + 4, true);
        if (id === 'fmt ') {
          format = view.getUint16(at + 8, true) === 1 && view.getUint16(at + 10, true) === 1
                   && view.getUint16(at + 22, true) === 16;
          rate = view.getUint32(at + 12, true);
        } else if (id === 'data') {
          if (!format || !rate) return null;
          var length = Math.min(size, view.byteLength - at - 8) >> 1;
          return { rate: rate, data: new Int16Array(buffer.slice(at + 8, at + 8 + 2 * length)) };
        }
        at += 8 + size + (size % 2);
      }
    } catch (_) {}
    return null;
  }

  /** L'échantillon où reprendre près de `seconds` : le début de la tranche de 20 ms la plus
   *  silencieuse dans les `RESUME_REWIND_S` qui précèdent — redire un mot plutôt qu'en couper un. */
  function resumePoint(pcm, seconds) {
    var target = Math.min(Math.floor(seconds * pcm.rate), pcm.data.length);
    if (!(target > 0)) return 0;
    var frame = Math.max(1, Math.floor(pcm.rate / 50));
    var from = Math.max(0, target - Math.floor(RESUME_REWIND_S * pcm.rate));
    var best = from, quietest = Infinity;
    for (var start = from; start + frame <= target; start += frame) {
      var energy = 0;
      for (var i = start; i < start + frame; i++) energy += pcm.data[i] * pcm.data[i];
      if (energy <= quietest) { quietest = energy; best = start; }
    }
    return best;
  }

  /** Un son gardé, EN FLUX à partir de `offset` secondes — null si le flux n'est pas possible ici
   *  ou si le son n'est pas un PCM 16 bits mono (on le rejoue alors entier, comme avant). */
  function replayKept(entry, sentence, offset) {
    if (!wantsStream() || !entry.blob || typeof entry.blob.arrayBuffer !== 'function'
        || typeof global.Response !== 'function') return Promise.resolve(null);
    return entry.blob.arrayBuffer().then(function (buffer) {
      var pcm = wavPcm(buffer);
      if (!pcm) return null;
      var skip = offset > 0 ? resumePoint(pcm, offset) : 0;
      var spoken = entry.spoken || sentence;
      if (skip) {
        // Les lèvres : les mots qui restent, au prorata de ce qui reste du son.
        var words = spoken.split(/\s+/);
        spoken = words.slice(Math.floor(words.length * skip / pcm.data.length)).join(' ') || spoken;
      }
      var body = new Uint8Array(pcm.data.buffer.slice(2 * skip));
      return { player: streamPlayer(new global.Response(body), pcm.rate, spoken), spoken: spoken };
    }).catch(function () { return null; });
  }

  /** Au départ de la page : ce qui reste à dire du tour en cours, s'il n'a été ni arrêté ni fini. */
  function rememberOnLeave() {
    // Une reprise qui attendait encore le son n'a rien dit : elle passe telle quelle à la page d'après.
    if (waitingResume && !(log && log.mine === current && !log.finished)) {
      session('put', Object.assign({}, waitingResume, { at: Date.now() }));
      return;
    }
    var live = !!(log && log.mine === current && !log.finished);
    // Avec l'avatar, une phrase confiée ne dit pas quand elle est finie : s'il se TAIT, tout ce
    // qu'on lui a confié est dit ; s'il parle, on repart de la première qu'il avait reçue en silence.
    var start = live ? log.next : 0;
    if (live && log.handed > start && !avatarSpeaking()) start = log.handed;
    var rest = live ? log.sentences.slice(start) : [];
    // Le texte reçu d'une réponse encore en cours d'écriture — ou celui qu'une reprise attendait
    // encore de compléter (`tail`) : la suite se dira sur la page d'après. `from` : où elle
    // commence — après les phrases mises en file, donc au DÉBUT de celle qui n'était pas finie
    // (le texte reçu sans être encore une phrase n'a jamais été dit).
    var received = '', from = 0;
    if (live && !log.ended) { received = log.received; from = received.length - log.unqueued().length; }
    else if (tail) { received = tail.received; from = tail.from; }
    if (!rest.length && !received) return;
    var writing = live && !log.ended;
    // Où la phrase coupée en était (secondes) : la page suivante reprend là, pas à son début. Connu
    // seulement pour une phrase jouée par un lecteur qui la dit SEULE (pas la file de l'avatar) :
    // ce que le lecteur a fait ENTENDRE (`currentTime`, revérification du 2026-12-06 — un départ
    // retardé, un trou de réception ne sont pas de la voix dite), sinon le temps écoulé depuis qu'il
    // l'a reçue.
    var playing = (live && log.playing && log.playing.index === start) ? log.playing : null;
    var heard = playing && playing.audio && typeof playing.audio.currentTime === 'number'
      ? playing.audio.currentTime : null;
    var offset = playing ? Math.max(0, heard !== null ? heard : (Date.now() - playing.at) / 1000) : 0;
    session('put', { at: Date.now(), since: writing || !tail ? log.since : tail.since,
                     force: live ? log.force : !!(tail && tail.force),
                     sentences: rest, received: received, from: from, offset: offset });
    if (live) {
      // Les sons des phrases à reprendre servent à la page suivante ; ceux des phrases dites, non.
      forgetAudio(log.sentences.slice(0, start).map(function (s) { return s.key; }));
      log.kept = true;
    }
  }

  /** Le navigateur laissera-t-il jouer un son sur cette page, sans geste ? */
  function soundAllowed() {
    var nav = global.navigator || {};
    if (nav.userActivation && nav.userActivation.hasBeenActive) return Promise.resolve(true);
    if (typeof nav.getAutoplayPolicy === 'function') {
      try { return Promise.resolve(nav.getAutoplayPolicy('mediaelement') === 'allowed'); } catch (_) {}
    }
    var Ctx = global.AudioContext || global.webkitAudioContext;
    if (!Ctx) return Promise.resolve(true);   // rien pour le savoir : on tente, comme avant
    var probe;
    try { probe = new Ctx(); } catch (_) { return Promise.resolve(false); }
    return Promise.race([
      Promise.resolve(probe.resume ? probe.resume() : null).catch(function () {}),
      new Promise(function (resolve) { setTimeout(resolve, 300); }),
    ]).then(function () {
      var running = probe.state === 'running';
      try { probe.close(); } catch (_) {}
      return running;
    });
  }

  /** `go()` dès que le son est permis : tout de suite, ou au premier geste ; `giveUp()` sinon. */
  function whenSoundAllowed(go, giveUp) {
    soundAllowed().then(function (allowed) {
      if (allowed) { go(); return; }
      var done = false;
      var events = ['pointerdown', 'keydown'];
      function off() {
        events.forEach(function (e) { document.removeEventListener(e, onGesture, true); });
        if (cancelGestureWait === cancel) cancelGestureWait = null;
      }
      function onGesture() { if (done) return; done = true; off(); go(); }
      function cancel() { done = true; off(); }
      cancelGestureWait = cancel;
      events.forEach(function (e) { document.addEventListener(e, onGesture, true); });
      setTimeout(function () { if (done) return; done = true; off(); giveUp(); }, GESTURE_WAIT_MS);
    });
  }

  /** À l'arrivée sur la page : reprendre ce que la page précédente n'avait pas fini de dire. */
  function resumeOnArrival() {
    if (resumeTried) return;
    resumeTried = true;
    forgetOldAudio();
    var saved = session('take');
    if (!saved) return;
    var keys = (saved.sentences || []).map(function (s) { return s.key; });
    if (!(Date.now() - saved.at < RESUME_WINDOW_MS) || !(state.enabled || saved.force)) {
      forgetAudio(keys);
      return;
    }
    if (saved.received) {
      var from = saved.from == null ? saved.received.length : Math.min(saved.from, saved.received.length);
      tail = { received: saved.received, from: from,
               since: saved.since || saved.at, force: saved.force };
    }
    if (!(saved.sentences || []).length) { tryTail(); return; }
    // La suite attend la reprise, même quand celle-ci attend le son (un geste) : sinon elle partait
    // la première, et la reprise la coupait en réclamant le canal.
    afterResume = { waiting: true };
    waitingResume = saved;
    whenSoundAllowed(function () {
      waitingResume = null;
      var stream = speakStream({ force: saved.force, resumed: saved.sentences, since: saved.since,
                                 offset: saved.offset || 0 });
      afterResume = { mine: current, done: stream.end() };
      tryTail();
    }, function () { waitingResume = null; afterResume = null; forgetAudio(keys); tail = null; });
  }

  /** La suite d'une réponse reçue en partie, dès que le chat a affiché la réponse entière. */
  // La suite reste dans `tail` jusqu'à ce qu'elle parte : quitter la page pendant la reprise la
  // garde pour la page d'après (`rememberOnLeave`).
  function tryTail() {
    var t = tail;
    if (!t || t.claimed || !lastReply) return;
    if (afterResume && afterResume.waiting) return;
    var head = t.received.replace(/\s+$/, '');
    // Trop ancienne, ou pas le prolongement de ce qui avait été reçu : on se tait.
    if (!(Date.now() - t.since < TAIL_WINDOW_MS) || lastReply.slice(0, head.length) !== head) { tail = null; return; }
    var rest = lastReply.slice(t.from);
    if (!rest.trim()) { tail = null; return; }
    t.claimed = true;
    var pending = afterResume;
    Promise.resolve(pending && pending.done).then(function () {
      if (tail !== t) return;                                   // ⏹ pendant la reprise
      // Une autre lecture depuis : la suite ne s'impose pas.
      if (pending && current !== pending.mine) { tail = null; return; }
      whenSoundAllowed(function () {
        if (tail !== t) return;
        tail = null;
        speak(rest, { force: t.force });
      }, function () { if (tail === t) tail = null; });
    });
  }

  function continueReply(text) {
    lastReply = String(text || '');
    tryTail();
  }

  function csrfToken() {
    if (global.WamaApp && global.WamaApp.csrfToken) return global.WamaApp.csrfToken();
    var m = document.cookie.match(/csrftoken=([^;]+)/);
    return m ? m[1] : '';
  }

  function notify() {
    // Un bouton « Écouter » retiré de la page (message re-rendu, preview fermée) ne s'écoute plus.
    listeners = listeners.filter(function (fn) { return !(fn.gone && fn.gone()); });
    listeners.forEach(function (fn) { try { fn(state); } catch (_) {} });
  }

  function persist(values) {
    if (!state.settingsUrl) return Promise.resolve();
    return fetch(state.settingsUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
      body: JSON.stringify(values),
    }).catch(function () {});
  }

  // ⚠ PLUS DE NETTOYAGE ICI (2026-10-18). Un `stripMarkdown` vivait à cette place, double de la
  // brique serveur `tts_text.text_for_speech` par laquelle passe de toute façon tout texte dit,
  // et il faisait PIRE : il EFFAÇAIT le code en ligne — « (`instant_preview`) » arrivait à la voix
  // en « () », d'où « les mots entre parenthèses ne sont pas lus » (Fabien). Le texte part tel
  // quel ; le serveur rend `spoken`, le texte effectivement dit, sur lequel se calent les lèvres.

  /** Une fin de phrase à `end` tombe-t-elle DANS un bloc de code (nombre impair de ``` avant) ?
   *  Couper là donnerait au serveur un bloc sans sa clôture, qu'il ne saurait plus annoncer. */
  function insideCodeBlock(text, end) {
    return (text.slice(0, end).match(/```/g) || []).length % 2 === 1;
  }

  /**
   * Le plus COURT groupe de phrases achevées qui atteint CHUNK_MIN_CHARS, retiré de `text` —
   * `{chunk, rest}`, `chunk` vide tant qu'aucun groupe n'est prêt.
   *
   * ⚠ JAMAIS « tout jusqu'à la dernière phrase achevée » (2026-10-13). Le découpage tenait à
   * une expression GOURMANDE : en flux, les jetons arrivent un par un et elle rendait bien des
   * groupes de ~70 caractères ; mais une réponse reçue D'UN BLOC (bouton « Écouter », tour
   * synchrone, fournisseur sans flux) partait entière en UN seul audio. Or l'avatar répartit
   * les mots sur la durée de chaque audio (`wama-avatar.js`) : sur 30 s, l'estimation dérive
   * et les lèvres décrochent de la voix. Mesuré : 4 phrases → 4 morceaux en flux, 1 d'un bloc.
   * Le découpage ne dépend plus du rythme d'arrivée du texte.
   */
  function takeSentences(text) {
    var boundary = /[.!?…](?=\s)/g, match;
    while ((match = boundary.exec(text))) {
      var end = match.index + 1;
      if (end >= CHUNK_MIN_CHARS && !insideCodeBlock(text, end)) {
        return { chunk: text.slice(0, end), rest: text.slice(end) };
      }
    }
    return { chunk: '', rest: text };
  }

  // AU FIL DE L'EAU (2026-10-28) : la voix se joue pendant que le service la calcule — par le canal
  // commun (`WamaApp.Speech.stream`) ou par l'avatar (`WamaAvatar.streamPlayer`, lèvres calées sur
  // un débit de parole appris). Le serveur rend du PCM (`audio/L16`) ou, s'il ne peut pas, la
  // réponse entière d'avant : les deux se lisent ici.
  function wantsStream() {
    var speech = global.WamaApp && global.WamaApp.Speech;
    if (!(speech && speech.canStream && speech.canStream())) return false;
    return !avatarReady() || typeof global.WamaAvatar.streamPlayer === 'function';
  }

  function streamPlayer(resp, rate, spoken) {
    return avatarReady() ? global.WamaAvatar.streamPlayer(resp, rate, spoken, state.lang)
                         : global.WamaApp.Speech.stream(resp, rate);
  }

  function fetchSpeech(text, signal) {
    // Le modèle et la voix sont les réglages DURABLES du compte, lus par le serveur (2026-10-28) :
    // le navigateur n'envoie que le texte.
    var body = { text: text };
    var stream = wantsStream();
    if (stream) body.stream = true;
    return fetch('/api/tts-kokoro/', {
      method: 'POST', signal: signal,
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
      body: JSON.stringify(body),
    }).then(function (resp) {
      // Le contrat du flux, lu par le canal de parole commun (`WamaApp.Speech.streamRate`).
      var Speech = (global.WamaApp || {}).Speech;
      var rate = (stream && Speech && Speech.streamRate) ? Speech.streamRate(resp) : 0;
      if (rate) {
        var header = resp.headers.get('X-Spoken');
        var spoken = header ? decodeURIComponent(header) : text;
        // Une COPIE du flux, lue à côté de la lecture : le son de la phrase, gardé pour la page
        // suivante si l'on change de page pendant qu'elle se dit.
        var copy = resp.clone ? resp.clone() : null;
        var kept = copy ? copy.arrayBuffer().then(function (pcm) { return wavBlob(pcm, rate); },
                                                  function () { return null; }) : null;
        return { player: streamPlayer(resp, rate, spoken), spoken: spoken, kept: kept };
      }
      return resp.json().then(readWhole);
    });
    function readWhole(data) {
      if (!data.audio_b64) return null;
      var binStr = atob(data.audio_b64);
      var bytes = new Uint8Array(binStr.length);
      for (var i = 0; i < binStr.length; i++) bytes[i] = binStr.charCodeAt(i);
      // `spoken` : ce que le serveur a DIT après sa préparation (`tts_text`) — repli sur le
      // texte envoyé pour un serveur d'avant le 2026-10-18.
      return { blob: new Blob([bytes], { type: 'audio/wav' }), spoken: data.spoken || text };
    }
  }

  function avatarReady() {
    return !!(global.WamaAvatar && global.WamaAvatar.isReady && global.WamaAvatar.isReady());
  }

  function avatarSpeaking() {
    var head = global.WamaAvatar && global.WamaAvatar.instance && global.WamaAvatar.instance();
    return !!(head && head.isSpeaking);
  }

  // Un morceau : l'avatar le joue s'il est prêt (TalkingHead met en file, on enchaîne sans
  // attendre) ; sinon le canal commun, et on attend la fin.
  function playChunk(blob, text, turn, owns, heldBy) {
    if (avatarReady()) {
      return global.WamaAvatar.speak(blob, text, state.lang).then(function (ok) {
        if (ok) return;
        return playOnChannel(blob, turn, owns, heldBy);
      });
    }
    return playOnChannel(blob, turn, owns, heldBy);
  }

  // `audio` : un `Audio`, ou le lecteur EN FLUX du canal (`WamaApp.Speech.stream`), qui en a la forme.
  // ⚠ Une lecture COUPÉE par un autre son (média de la page, autre onglet : `silenceLocal`) est
  // mise en pause, et une pause ne déclenche jamais `ended` : la file attendait pour toujours,
  // le tour ne finissait pas et la voix restait audible (2026-10-27). Coupée, la voix s'arrête —
  // si ce tour est encore le sien (`owns`) : la pause arrive APRÈS coup, quand la voix a pu
  // ouvrir le tour suivant, et ne doit pas le couper.
  // `heldBy(lecteur)` : qui veut savoir ce qu'il a fait entendre (`currentTime`).
  function playOnChannel(blob, turn, owns, heldBy) {
    var audio = turn.play(blob);
    if (!audio) return Promise.resolve();
    if (heldBy) heldBy(audio);
    return new Promise(function (resolve) {
      audio.addEventListener('ended', resolve);
      audio.addEventListener('error', resolve);
      audio.addEventListener('pause', function () {
        if (!audio.ended && owns()) stop();
        resolve();
      });
    });
  }

  function setSpeaking(on) {
    if (state.speaking === on) return;
    state.speaking = on;
    notify();
  }

  // L'avatar joue en file : la lecture n'est finie que lorsqu'il se tait.
  function waitAvatarSilence() {
    if (!avatarReady()) return Promise.resolve();
    var head = global.WamaAvatar.instance && global.WamaAvatar.instance();
    if (!head) return Promise.resolve();
    return new Promise(function (resolve) {
      var poll = setInterval(function () {
        if (head.isSpeaking) return;
        clearInterval(poll);
        avatarPolls = avatarPolls.filter(function (p) { return p !== poll; });
        resolve();
      }, 250);
      avatarPolls.push(poll);
    });
  }

  function stop() {
    current++;
    if (global.WamaApp && global.WamaApp.Speech) global.WamaApp.Speech.stop();
    if (global.WamaAvatar && global.WamaAvatar.stop) global.WamaAvatar.stop();
    avatarPolls.splice(0).forEach(function (p) { clearInterval(p); });
    if (state.speaking) markSilent();
    setSpeaking(false);
  }

  /**
   * Ouvre UN tour de parole alimenté au fil de l'eau — c'est ce qui permet à l'assistant de
   * commencer à parler pendant qu'il écrit encore (flux, `WAMA_LLM §1bis` leviers 4+5).
   *
   * ⚠ POURQUOI CETTE API EXISTE : `speak()` RÉCLAME le canal à chaque appel (`Speech.claim()`),
   * donc l'appeler une fois par fragment reçu annulerait la phrase précédente à chaque fois.
   * Un flux a besoin d'UNE réclamation et d'une FILE.
   *
   * Rend `{push(texte), end()}` — `end()` rend une promesse résolue quand tout a été dit.
   * `options.force` : lire même en muet (geste explicite, bouton « Écouter »).
   */
  function speakStream(options) {
    if (!state.enabled && !(options && options.force)) {
      return { push: function () {}, end: function () { return Promise.resolve(false); } };
    }
    if (!global.WamaApp || !global.WamaApp.Speech) {
      return { push: function () {}, end: function () { return Promise.resolve(false); } };
    }
    var turn = global.WamaApp.Speech.claim();
    if (global.WamaAvatar && global.WamaAvatar.stop) global.WamaAvatar.stop();
    var mine = ++current;
    function owns() { return mine === current && turn.valid(); }
    said.words = [];
    setSpeaking(true);
    // Ce que le tour a à dire, pour une page suivante (`rememberOnLeave`) : ses phrases et leur
    // son gardé (une clé par phrase), la prochaine à jouer, le texte reçu. Une phrase REPRISE
    // garde la clé de son son : il ne se redemande pas.
    var own = { mine: mine, since: (options && options.since) || Date.now(), force: !!(options && options.force),
                sentences: [], next: 0, handed: 0, received: '', ended: false, finished: false, kept: false,
                id: (session('tab') || 'tab') + ':' + Date.now().toString(36) + ':' + mine,
                unqueued: function () { return pending; } };
    if (log && log.mine !== mine && !log.kept) forgetAudio(log.sentences.map(function (s) { return s.key; }));
    log = own;
    var pending = '';            // texte reçu, pas encore prononçable
    var playback = Promise.resolve();
    var ended = false;

    // Ne prend que des phrases ACHEVÉES (en flux, la dernière peut être coupée au milieu), par
    // groupes courts (`takeSentences`) ; la fin du tour vide ce qui reste, quoi qu'il arrive.
    function enqueueReady() {
      for (;;) {
        var taken = takeSentences(pending);
        if (!taken.chunk) return;
        pending = taken.rest;
        enqueue(taken.chunk);
      }
    }

    // ⚠ Un tour PÉRIMÉ n'a pas d'erreur à signaler : quitter la page ou relancer une question
    // pendant que l'assistant parle abandonne la requête en vol. Le navigateur rend alors
    // `AbortError` (notre propre annulation) ou `TypeError: Failed to fetch` (navigation), et
    // les journaliser remplissait la console de faux défauts — mesuré au smoke du 2026-09-26
    // en changeant de page pendant une vocalisation.
    function report(e) {
      if (!leaving && turn.valid() && e && e.name !== 'AbortError') {
        console.error('[WamaAssistantVoice]', e);
      }
    }

    // DEUX files, et c'est le point (2026-10-04) : les DEMANDES au service de voix partent
    // l'une après l'autre dès qu'une phrase est prête, sans attendre la LECTURE de la
    // précédente. Avant, une seule chaîne faisait « demander puis lire » : hors avatar, la
    // phrase suivante n'était demandée qu'une fois la précédente entièrement lue, d'où un
    // silence égal au temps de calcul entre deux phrases.
    var requests = Promise.resolve();

    function enqueue(text, keptKey, keptOffset) {
      // La PHRASE prête part entière, jamais fragment par fragment : préparer chaque fragment
      // retirait son espace de tête, donc les mots arrivaient COLLÉS au service de voix
      // (« Bonjour » + « je » → « Bonjourje ») — et un marqueur coupé entre deux fragments
      // n'était jamais reconnu. La préparation elle-même est au serveur (`tts_text`).
      var sentence = String(text || '').trim();
      if (!sentence) return;
      var index = own.sentences.length;
      var key = keptKey || own.id + ':' + index;
      own.sentences.push({ text: sentence, key: key });
      // Les mots de l'ÉCHO : ceux de la phrase (le Markdown n'y laisse aucune lettre de plus).
      said.words = said.words.concat(speechWords(sentence));
      var audio = requests.then(function () {
        if (!owns()) return null;
        // Une phrase REPRISE rejoue son son gardé ; s'il manque, on la redemande.
        var kept = keptKey ? keptAudio(keptKey) : Promise.resolve(null);
        return kept.then(function (entry) {
          if (entry) {
            return replayKept(entry, sentence, keptOffset).then(function (speech) {
              return speech || { blob: entry.blob, spoken: entry.spoken || sentence };
            });
          }
          if (!owns()) return null;
          return fetchSpeech(sentence, turn.signal).then(function (speech) {
            if (speech) Promise.resolve(speech.kept || speech.blob).then(function (b) { keepAudio(key, b, speech.spoken); });
            return speech;
          });
        });
      }).catch(function (e) { report(e); return null; });
      // La demande suivante attend la fin de la RÉCEPTION d'une voix en flux (`received`) : le
      // service dit une phrase à la fois, et sa lecture, elle, se fait pendant.
      requests = audio.then(function (speech) {
        return speech && speech.player ? speech.player.received : null;
      });
      playback = playback.then(function () {
        return audio.then(function (speech) {
          if (!owns() || !speech) return;
          // Audible dès le premier son, jusqu'à la fin du tour (`end()` la date).
          if (said.audibleUntil !== Infinity) { said.audibleUntil = Infinity; notify(); }
          // Coupée maintenant, elle se reprend à son début. ⚠ L'AVATAR met les phrases en file et
          // rend la main tout de suite : on ne sait pas laquelle il dit. Ce qu'on sait, c'est qu'un
          // avatar SILENCIEUX a fini les précédentes — `rememberOnLeave` repart alors après la
          // dernière confiée (`handed`) ; s'il parle encore, de la première qu'il a reçue en silence,
          // quitte à redire des phrases, jamais à en sauter une.
          var viaAvatar = !speech.player && avatarReady();
          // Un son ENTIER confié à l'avatar se met dans SA file et rend la main : une phrase EN FLUX
          // qui suit attend qu'il se taise, sinon les deux voix se superposent (2026-12-06).
          var settled = (speech.player && own.queuedOnAvatar) ? waitAvatarSilence() : null;
          own.queuedOnAvatar = viaAvatar;
          return Promise.resolve(settled).then(function () {
            if (!owns()) return;
            if (!viaAvatar || !avatarSpeaking()) own.next = index;
            // Ce qui se dit, et depuis quand : l'endroit où reprendre si l'on change de page.
            var playing = own.playing = viaAvatar ? null : { index: index, at: Date.now() };
            var heldBy = function (audio) { if (playing) playing.audio = audio; };
            var played = speech.player ? playOnChannel(speech.player, turn, owns, heldBy)
                                       : playChunk(speech.blob, speech.spoken, turn, owns, heldBy);
            return Promise.resolve(played).then(function () {
              if (!owns()) return;
              own.playing = null;
              if (viaAvatar) own.handed = index + 1; else own.next = index + 1;
            });
          });
        });
      }).catch(report);
    }

    (options && options.resumed || []).forEach(function (s, i) {
      enqueue(s.text, s.key, i === 0 ? (options.offset || 0) : 0);
    });

    return {
      push: function (fragment) {
        if (ended) return;
        pending += (fragment || '');
        own.received += (fragment || '');
        enqueueReady();
      },
      end: function () {
        if (ended) return playback;
        ended = true;
        own.ended = true;
        var rest = pending;
        pending = '';
        if (rest) enqueue(rest);
        return playback.then(waitAvatarSilence).then(function () {
          if (mine === current) {
            markSilent(); setSpeaking(false);
            own.finished = true;            // tout est dit : rien à reprendre, rien à garder
            if (!own.kept) forgetAudio(own.sentences.map(function (s) { return s.key; }));
          }
          return true;
        });
      },
    };
  }

  // `options.force` : lire même en muet — le bouton « Écouter » d'un message est un geste
  // explicite, pas une lecture automatique. Un texte ENTIER est le cas particulier d'un flux
  // qui reçoit tout d'un coup : une seule mécanique, donc un seul comportement à garder.
  function speak(text, options) {
    if (!String(text || '').trim()) return Promise.resolve(false);
    var stream = speakStream(options);
    stream.push(text);
    return stream.end();
  }

  function setEnabled(on, options) {
    state.enabled = !!on;
    if (!state.enabled) stop();
    notify();
    if (!options || options.persist !== false) return persist({ voice: state.enabled });
    return Promise.resolve();
  }

  function renderButton(btn) {
    var icon = btn.querySelector('i') || btn;
    icon.className = 'fas ' + (state.speaking ? 'fa-stop' : (state.enabled ? 'fa-volume-up' : 'fa-volume-mute'));
    btn.classList.toggle('btn-outline-info', state.enabled && !state.speaking);
    btn.classList.toggle('btn-outline-warning', state.speaking);
    btn.classList.toggle('btn-outline-secondary', !state.enabled && !state.speaking);
    btn.title = state.speaking ? 'Arrêter la lecture'
      : (state.enabled ? 'Couper la voix (muet)' : 'Activer la voix');
  }

  // ⏹ est un ARRÊT : le tour est clos et ses sons gardés s'effacent (`stop` avance le tour, donc la
  // page suivante n'a rien à reprendre). Le bouton de la voix et « Écouter » d'un texte le partagent.
  function stopTurn() {
    tail = null;
    if (log && !log.kept) forgetAudio(log.sentences.map(function (s) { return s.key; }));
    stop();
  }

  function bindButton(btn) {
    if (!btn) return;
    btn.addEventListener('click', function () {
      if (state.speaking) { stopTurn(); return; }
      setEnabled(!state.enabled);
    });
    listeners.push(function () { renderButton(btn); });
    renderButton(btn);
  }

  /** « Écouter » un texte — un message de l'assistant, une face texte de la preview commune.
   *  Un geste EXPLICITE : lu même en muet (`force`). Pendant SA lecture, le bouton l'ARRÊTE (le
   *  même arrêt que ⏹) ; un nouveau clic la relance du début (2026-12-05, Fabien : « un 2ᵉ clic
   *  stoppe la lecture du paragraphe, et un nouveau clic relance la lecture » — un 2ᵉ clic la
   *  relançait du début). Une lecture qui n'est pas la sienne (une autre réponse, un autre
   *  bouton) n'est pas arrêtée par lui : il la remplace. Le bouton dit son état : icône 🔊/⏹,
   *  libellé de son `<span>` s'il en porte un, titre. Un seul geste pour tous les boutons de
   *  lecture — la preview avait le sien, le message de l'assistant n'en avait pas. */
  function bindListenButton(btn, textOf, options) {
    if (!btn) return;
    var title = (options && options.title) || 'Écouter';
    var mine = 0, seen = false;
    function reading() { return !!mine && mine === current && state.speaking; }
    function paint() {
      var on = reading();
      var icon = btn.querySelector && btn.querySelector('i');
      if (icon && icon.classList) {
        icon.classList.toggle('fa-volume-up', !on);
        icon.classList.toggle('fa-stop', on);
      }
      var label = btn.querySelector && btn.querySelector('span');
      if (label) label.textContent = on ? 'Arrêter' : 'Écouter';
      btn.title = on ? 'Arrêter la lecture' : title;
    }
    btn.addEventListener('click', function () {
      if (reading()) { stopTurn(); mine = 0; paint(); return; }
      var before = current;
      var done = speak(textOf(), { force: true });
      mine = current !== before ? current : 0;
      // Tous les boutons : celui dont la lecture vient d'être REMPLACÉE n'en saurait rien (la voix
      // parlait déjà, `setSpeaking` ne prévient personne).
      notify();
      Promise.resolve(done).then(paint, paint);
    });
    function listener() { if (btn.isConnected) seen = true; paint(); }
    listener.gone = function () { return seen && btn.isConnected === false; };
    listeners.push(listener);
    // Déjà dans la page : VU dès maintenant (revérification du 2026-12-06) — un bouton retiré
    // avant tout changement d'état de la voix (le panneau de la cloche, réécrit à chaque ouverture)
    // restait sinon dans `listeners`, avec son nœud, pour la vie de la page.
    listener();
  }

  // ── Lecture DÉCLARÉE par la page (2026-12-06, Fabien : « dans toute la doc, il n'y a aucun
  // bouton de lecture audio ») ─────────────────────────────────────────────────────────────────
  // Un élément porte `data-wama-listen` et reçoit ses boutons « Écouter » — le geste commun
  // (`bindListenButton`), aucune page n'en écrit :
  //   "sections" : un bouton à chaque titre (`data-wama-listen-levels`, défaut h1–h3), qui lit SA
  //                section — le titre et ce qui le suit jusqu'au titre suivant de même niveau ou
  //                plus haut (la doc : un document entier se lit mal d'une traite) ;
  //   "text"     : un bouton qui lit l'élément en entier (l'aide d'une app, son « À propos », une
  //                description, un souvenir, une notification) — celui que la page a posé
  //                (`data-wama-listen-button`), sinon dans le premier titre, sinon à la fin du texte.
  // Ce qui ne se dit pas est écarté : blocs de code, tableaux, et tout ce qui porte
  // `data-wama-listen-skip` (une liste de puces techniques, des liens). Chaque bloc devient une
  // phrase (un titre ou une puce sans ponctuation finale en reçoit une) : le découpage de la voix
  // coupe aux fins de phrase.
  var LISTEN_SKIP = 'pre, table, script, style, button, [data-wama-listen-skip]';
  var LISTEN_BLOCKS = /^(P|LI|DT|DD|H[1-6]|DIV|BLOCKQUOTE|TR|UL|OL|DL|SECTION|ARTICLE|NAV)$/;

  /** Le texte DIT d'une suite de nœuds de la page — un bloc par phrase, l'écarté omis. */
  function spokenTextOf(nodes) {
    var lines = [], line = '';
    function flush() {
      var text = line.replace(/\s+/g, ' ').trim();
      if (text) lines.push(/[.!?…:;]$/.test(text) ? text : text + '.');
      line = '';
    }
    function walk(node) {
      if (node.nodeType === 3) { line += node.nodeValue; return; }
      if (node.nodeType !== 1 || (node.matches && node.matches(LISTEN_SKIP))) return;
      var block = LISTEN_BLOCKS.test(node.tagName);
      if (block) flush();
      Array.prototype.forEach.call(node.childNodes, walk);
      if (block) flush();
    }
    Array.prototype.forEach.call(nodes, walk);
    flush();
    return lines.join('\n');
  }

  /** La section d'un titre : lui, et ses suivants jusqu'au titre de même niveau ou plus haut. */
  function sectionOf(heading) {
    var level = +heading.tagName.slice(1), nodes = [heading], next = heading.nextElementSibling;
    while (next && !(/^H[1-6]$/.test(next.tagName) && +next.tagName.slice(1) <= level)) {
      nodes.push(next);
      next = next.nextElementSibling;
    }
    return nodes;
  }

  function listenButtonFor(heading, textOf, title) {
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'btn btn-sm btn-link text-secondary p-0 ms-2 align-baseline wama-listen';
    btn.setAttribute('aria-label', title);
    btn.innerHTML = '<i class="fas fa-volume-up" style="font-size:.7em" aria-hidden="true"></i>';
    heading.appendChild(btn);
    bindListenButton(btn, textOf, { title: title });
    return btn;
  }

  /** Pose les boutons des éléments `data-wama-listen` de `root` (la page, un fragment chargé) —
   *  une fois par élément. Rend le nombre de boutons posés. */
  function bindDeclaredListening(root) {
    root = root || document;
    var found = [];
    if (root.matches && root.matches('[data-wama-listen]')) found.push(root);
    Array.prototype.push.apply(found, root.querySelectorAll ? root.querySelectorAll('[data-wama-listen]') : []);
    var count = 0;
    found.forEach(function (holder) {
      if (holder.getAttribute('data-wama-listen-bound')) return;
      holder.setAttribute('data-wama-listen-bound', '1');
      var how = holder.getAttribute('data-wama-listen');
      if (how === 'sections') {
        var levels = holder.getAttribute('data-wama-listen-levels') || 'h1,h2,h3';
        Array.prototype.forEach.call(holder.querySelectorAll(levels), function (heading) {
          listenButtonFor(heading, function () { return spokenTextOf(sectionOf(heading)); },
                          'Écouter cette section');
          count++;
        });
      } else if (how === 'text') {
        // Le bouton que la page a posé elle-même (`data-wama-listen-button` : à côté de « Copier »
        // d'une notification), sinon dans le premier titre, sinon à la fin de l'élément (une
        // description, un souvenir : du texte sans titre) — 2026-12-06.
        var textOf = function () { return spokenTextOf([holder]); };
        var own = holder.querySelector('[data-wama-listen-button]');
        if (own) bindListenButton(own, textOf, { title: 'Écouter' });
        else listenButtonFor(holder.querySelector('h1,h2,h3,h4,h5,h6') || holder, textOf, 'Écouter');
        count++;
      }
    });
    return count;
  }

  if (typeof document !== 'undefined' && document.addEventListener) {
    var startListening = function () {
      bindDeclaredListening(document);
      // Ce qui s'ajoute sans recharger la page (un volet rempli, une liste relue) : seuls les nœuds
      // AJOUTÉS qui portent la déclaration déclenchent un relevé — le geste des cards en cours
      // d'import (`wama-app-base.js`, `watchIngestCards`).
      if (typeof MutationObserver === 'undefined' || !document.body) return;
      new MutationObserver(function (mutations) {
        mutations.forEach(function (m) {
          Array.prototype.forEach.call(m.addedNodes, function (n) {
            if (n.nodeType !== 1) return;
            if (n.matches('[data-wama-listen]') || n.querySelector('[data-wama-listen]')) {
              bindDeclaredListening(n);
            }
          });
        });
      }).observe(document.body, { childList: true, subtree: true });
    };
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', startListening);
    } else {
      setTimeout(startListening, 0);
    }
  }

  function configure(opts) {
    opts = opts || {};
    if (opts.enabled !== undefined) state.enabled = !!opts.enabled;
    if (opts.lang) state.lang = opts.lang;
    if (opts.settingsUrl !== undefined) state.settingsUrl = opts.settingsUrl || '';
    notify();
    // La préférence DURABLE est connue : la reprise peut décider (muet → rien ne reprend).
    if (opts.enabled !== undefined) { configured = true; setTimeout(resumeOnArrival, 0); }
  }
  // ⚠ Pas de reprise sur une page qui ne CONFIGURE pas la préférence (le volet de l'assistant le
  // fait, `wama-avatar-panel.js`) : elle n'aurait aucun bouton ⏹ pour l'arrêter.

  global.WamaAssistantVoice = {
    configure: configure,
    speak: speak,
    speakStream: speakStream,
    stop: stop,
    setEnabled: setEnabled,
    isEnabled: function () { return state.enabled; },
    isSpeaking: function () { return state.speaking; },
    isAudible: isAudible,
    isOwnSpeech: isOwnSpeech,
    bindButton: bindButton,
    bindListenButton: bindListenButton,
    bindDeclaredListening: bindDeclaredListening,
    spokenTextOf: spokenTextOf,
    onChange: function (fn) { listeners.push(fn); },
    takeSentences: takeSentences,
    continueReply: continueReply,
    wavBlob: wavBlob,
  };
})(window);
