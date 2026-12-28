/*
 * WamaLiveTake — une PRISE en direct envoyée à WAMA PENDANT qu'elle a lieu (2026-12-28, `ROADMAP §32.8`).
 *
 * POURQUOI (Fabien, 2026-12-28) : « la méthode habituelle des buffers avec écriture par paquets », « l'acquisition
 * doit être locale sur le pc distant + streaming vers WAMA pour être sûr de ne rien perdre », et « ne pas saturer le
 * navigateur ». Une heure de caméra ne tient ni dans la mémoire d'une page ni dans un envoi final.
 *
 * Chaque morceau suit donc deux chemins : une COPIE SUR LE POSTE (l'espace privé que le navigateur donne au site,
 * OPFS), gardée jusqu'à ce que WAMA ait la prise entière ; et l'ENVOI, dans l'ordre, un à la fois par source. Le
 * réseau tombe : l'enregistrement continue, l'envoi reprend où il en était. La page se ferme : la prise se
 * retrouve (`pending`) et ce qui manquait part du poste (`resume`).
 *
 *   start(session, opts)  → Promise<Take>. `session` : celle de `WamaCapture.session`, prête. Rien n'est enregistré
 *                         tant que WAMA n'a pas ouvert la prise. `opts.onState(state)` : ce qu'il faut montrer —
 *                         {phase 'recording' | 'sending' | 'done', sent, waiting (octets), offline, local (la copie
 *                         sur le poste se fait), message}.
 *     .stop()             → Promise<[{path, name, size}]> : l'arrêt, la fin de l'envoi, puis les fichiers à DÉSIGNER
 *                         sur le port d'une card (`WamaApp.designateInto`).
 *     .discard()          y renonce : rien ne reste, ni sur le poste ni sur WAMA.
 *   pending()             → Promise<[{take, began, files}]> : les prises qu'aucune card n'a prises.
 *   resume(take)          → Promise<files> : envoie ce que le poste a encore, puis la termine.
 *   discard(take)
 *
 * Dépend de `wama-capture.js` (la session) ; adresses et jeton lus par `WamaApp`.
 */
(function (global) {
  'use strict';

  var URL_TAKES = '/common/api/takes/';
  var PACKET = 8 * 1024 * 1024;             // au plus par envoi (le serveur en prend 32)
  var RETRY_MS = [1000, 2000, 5000, 10000, 30000];
  var LOCAL_FOLDER = 'wama-takes';

  function post(url, body, type) {
    var headers = { 'X-CSRFToken': (global.WamaApp && WamaApp.csrfToken) ? WamaApp.csrfToken() : '' };
    if (type) headers['Content-Type'] = type;
    return fetch(url, { method: 'POST', credentials: 'same-origin', headers: headers, body: body });
  }

  // La réponse lue, ou une erreur qui garde ce que le serveur a dit.
  function read(response) {
    return response.json().catch(function () { return {}; }).then(function (data) {
      if (response.ok) return data;
      var err = new Error(data.error || ('Réponse ' + response.status + ' de WAMA.'));
      err.status = response.status;
      err.expected = data.expected;
      throw err;
    });
  }

  function ask(url, body) { return post(url, JSON.stringify(body || {}), 'application/json').then(read); }
  function wait(ms) { return new Promise(function (resolve) { setTimeout(resolve, ms); }); }

  // ── La copie sur le poste : un petit fichier par morceau, nommé par sa place. Un seul grand fichier ne
  // serait écrit qu'à sa fermeture : une page tuée perdrait tout, justement le cas qu'elle couvre. ──────────
  function folder(names, create) {
    var storage = global.navigator && navigator.storage;
    if (!storage || !storage.getDirectory) return Promise.reject(new Error('sans espace privé'));
    return names.reduce(function (parent, name) {
      return parent.then(function (d) { return d.getDirectoryHandle(String(name), { create: !!create }); });
    }, storage.getDirectory());
  }

  function keepLocal(take, rank, offset, blob) {
    return folder([LOCAL_FOLDER, take, rank], true).then(function (d) {
      return d.getFileHandle(String(offset).padStart(15, '0'), { create: true });
    }).then(function (f) { return f.createWritable(); })
      .then(function (w) { return w.write(blob).then(function () { return w.close(); }); });
  }

  function dropLocal(take) {
    return folder([LOCAL_FOLDER]).then(function (d) { return d.removeEntry(take, { recursive: true }); })
      .catch(function () {});
  }

  // Les morceaux gardés d'une source : [{offset, file}], dans l'ordre.
  function localPackets(take, rank) {
    return folder([LOCAL_FOLDER, take, rank]).then(async function (d) {
      var found = [];
      for await (var handle of d.values()) found.push({ offset: Number(handle.name), file: await handle.getFile() });
      return found.sort(function (a, b) { return a.offset - b.offset; });
    }).catch(function () { return []; });
  }

  // ── Une source : ce qui attend, et l'envoi en cours. ─────────────────────────────────────────────────────
  function lane(take, rank, sent, tell) {
    var self = { sent: sent, waiting: 0, offline: false, failed: null };
    var queue = [], busy = null, tries = 0;

    function take_(max) {                   // le prochain envoi : les morceaux en attente, bout à bout
      var parts = [], size = 0;
      while (queue.length && (!parts.length || size + queue[0].size <= max)) { size += queue[0].size; parts.push(queue.shift()); }
      return new Blob(parts);
    }

    function send(blob) {
      return post(URL_TAKES + take + '/' + rank + '/?offset=' + self.sent, blob, 'application/octet-stream').then(read)
        .then(function () { return blob.size; }, function (err) {
          // Déjà reçu en partie (la réponse s'était perdue) : la suite seulement.
          if (err.status === 409 && err.expected > self.sent) return Math.min(blob.size, err.expected - self.sent);
          throw err;
        });
    }

    function pump() {
      if (busy || !queue.length || self.failed) return busy || Promise.resolve();
      var blob = take_(PACKET);
      busy = send(blob).then(function (done) {
        tries = 0;
        self.offline = false;
        self.sent += done;
        self.waiting -= done;
        if (done < blob.size) queue.unshift(blob.slice(done));
      }, function (err) {
        queue.unshift(blob);
        // Un refus que réessayer ne changera pas : le disque plein, la prise disparue, un morceau manquant.
        if ([404, 409, 413, 507].indexOf(err.status) !== -1) { self.failed = err; return; }
        self.offline = true;
        tell();
        return wait(RETRY_MS[Math.min(tries++, RETRY_MS.length - 1)]);
      }).then(function () { busy = null; tell(); return pump(); });
      return busy;
    }

    self.push = function (blob) { queue.push(blob); self.waiting += blob.size; tell(); pump(); };
    self.drained = function () { return pump().then(function () { if (self.failed) throw self.failed; }); };
    return self;
  }

  // ── Une prise. ───────────────────────────────────────────────────────────────────────────────────────────
  var unsent = 0;                           // des prises dont tout n'est pas arrivé : quitter la page se demande
  function hold(e) { e.preventDefault(); e.returnValue = ''; }
  function busyPage(more) {
    unsent += more;
    if (!global.addEventListener) return;
    if (unsent === 1 && more === 1) global.addEventListener('beforeunload', hold);
    if (!unsent) global.removeEventListener('beforeunload', hold);
  }

  function start(session, opts) {
    opts = opts || {};
    var sources = session.sources();
    var asked = sources.map(function (s) {
      var f = WamaCapture.format(s.kind);
      return { kind: s.kind, label: s.label, extension: f && f.extension };
    });
    if (asked.some(function (s) { return !s.extension; })) {
      return Promise.reject(new Error('Ce navigateur ne sait pas enregistrer.'));
    }
    return ask(URL_TAKES, { sources: asked }).then(function (opened) {
      var phase = 'recording', local = true, over = null, ended = false;
      function tell() {
        if (!opts.onState) return;
        var failed = lanes.filter(function (l) { return l.failed; })[0];
        opts.onState({
          phase: phase, local: local,
          sent: lanes.reduce(function (n, l) { return n + l.sent; }, 0),
          waiting: lanes.reduce(function (n, l) { return n + l.waiting; }, 0),
          offline: lanes.some(function (l) { return l.offline; }),
          message: failed ? failed.failed.message : '',
        });
      }
      var lanes = [];
      opened.files.forEach(function (f) { lanes.push(lane(opened.take, f.rank, 0, function () { tell(); })); });
      var ranks = {}, places = {};
      sources.forEach(function (s, i) { ranks[s.id] = i; places[s.id] = 0; });

      try {
        session.start({ onPacket: function (source, blob) {
          var i = ranks[source.id], offset = places[source.id];
          places[source.id] += blob.size;
          lanes[i].push(blob);
          if (local) keepLocal(opened.take, opened.files[i].rank, offset, blob).catch(function () { local = false; tell(); });
        } });
      } catch (err) {                       // ce navigateur n'enregistre pas : la prise ouverte ne reste pas
        return discard(opened.take).then(function () { throw err; }, function () { throw err; });
      }
      busyPage(1);
      tell();
      function release() { if (!ended) { ended = true; busyPage(-1); } }

      return {
        take: opened.take,
        stop: function () {
          if (over) return over;
          over = session.stop().then(function () {
            phase = 'sending';
            tell();
            // Une source en échec n'empêche pas les autres d'arriver.
            return Promise.all(lanes.map(function (l) { return l.drained().catch(function (e) { return e; }); }));
          }).then(function (results) {
            var lost = results.filter(function (e) { return e instanceof Error; })[0];
            return finish(opened.take, !!lost).then(function (files) {
              phase = 'done';
              release();
              tell();
              return files;
            });
          });
          return over;
        },
        discard: function () {
          return session.stop().then(function () { release(); return discard(opened.take); });
        },
      };
    });
  }

  // `partial` : tout n'est pas arrivé (disque plein) — la copie du poste reste, `resume` enverra la suite.
  function finish(take, partial) {
    return ask(URL_TAKES + take + '/finish/', { partial: partial }).then(function (done) {
      return (partial ? Promise.resolve() : dropLocal(take)).then(function () { return done.files; });
    });
  }

  function pending() {
    return fetch(URL_TAKES, { credentials: 'same-origin' }).then(read).then(function (d) {
      return d.takes.filter(function (t) { return !t.writing; });
    });
  }

  function resume(take) {
    return pending().then(function (all) {
      var found = all.filter(function (t) { return t.take === take; })[0];
      if (!found) throw new Error("Cette prise n'existe pas, ou plus.");
      return Promise.all(found.files.map(function (f) {
        return localPackets(take, f.rank).then(function (packets) {
          var rest = lane(take, f.rank, f.size, function () {});
          packets.forEach(function (p) {
            var end = p.offset + p.file.size;
            if (end > f.size) rest.push(p.offset < f.size ? p.file.slice(f.size - p.offset) : p.file);
          });
          return rest.drained();
        });
      }));
    }).then(function () { return finish(take, false); });
  }

  function discard(take) {
    return ask(URL_TAKES + take + '/discard/').then(function () { return dropLocal(take); });
  }

  global.WamaLiveTake = { start: start, pending: pending, resume: resume, discard: discard };
})(window);
