/**
 * WamaImport — LA voie d'import commune d'une app (2026-08-22).
 *
 * POURQUOI CETTE BRIQUE. Elle manquait, et son absence rendait toute app GÉNÉRÉE incapable
 * de créer la moindre card, en silence : `batch-import.js` sait s'accrocher à la zone de
 * dépôt mais ne traite QUE les fichiers de lot — pour un fichier ordinaire son propre
 * commentaire dit « laissons l'app s'en occuper » (hookDropZone), c'est-à-dire personne.
 * Chaque app écrivait donc son propre `handleFiles` (converter.js, reader.js, index.js…) :
 * la même boucle upload → consolidation → rafraîchissement, réécrite dix fois, et absente
 * de la onzième dès qu'elle est générée.
 *
 * CE QU'ELLE FAIT. Une app DÉCLARE ses URL et les ids de sa zone de dépôt ; elle n'écrit
 * plus de JS d'import. Le lot est délégué à WamaBatchImport (détection structurelle), le
 * reste part vers l'endpoint d'upload de l'app.
 *
 * AGNOSTIQUE DU MONDE (garde-fou demandé par Fabien) : aucune hypothèse « média » ici —
 * ni type MIME, ni extension, ni notion de durée. Une app du monde Data ou Lab peut s'en
 * servir telle quelle. Ce qui est propre au média (détection de type, formats de sortie)
 * reste dans les apps ou dans des briques dédiées.
 *
 * Usage :
 *   window._import = WamaImport({
 *     uploadUrl:      APP.urls.upload,
 *     csrfToken:      APP.csrfToken,
 *     dropZoneId:     'converterDropZone',
 *     fileInputId:    'converterFileInput',
 *     folderInputId:  'converterFolderInput',       // optionnel : <input webkitdirectory>
 *     batch:          window._batchImport,          // instance WamaBatchImport (optionnel)
 *     batchScope:     'single' | 'each',            // défaut 'single' : lot testé si fichier SEUL
 *     consolidateUrl: APP.urls.consolidate,         // optionnel : regroupe N dépôts en lot
 *     consolidateField: 'ids',                      // le champ que lit la fabrique commune
 *     multiple:       false,                        // true : N fichiers en UNE requête (champ `files`)
 *     joinPages:      false,                        // true (ou un libellé) : case « un seul document » → `join_pages=1`
 *     fieldName:      'file',                       // nom du champ POST (défaut : l'id du port de la card, sinon file / files)
 *     attach:         ['melodyInput'],               // optionnel : ATTACHE au 1er input dont l'accept admet le fichier
 *                                                    //   — ou 'card' : les ports de la card, si un dépôt y JOINT
 *     afterAttach:    function (input, file) {…},   // optionnel : l'app pose son état après l'attache
 *     beforeFile:     function (file) { … },        // optionnel : rendre false = fichier écarté
 *     extraFields:    function (fd, file) { … },    // optionnel : champs POST supplémentaires
 *     onProgress:     function (loaded, size, file, index, total) {…}, // optionnel : REMPLACE la barre commune
 *     onSettled:      function (ids, reponses) {…}, // optionnel : fin d'envoi (avec onProgress)
 *     afterImport:    function (ids, reponses) {…}, // défaut : rechargement de la page
 *   });
 *
 * Réponse d'upload acceptée : `{id}` / `{job_id}` / `{pk}` (scalaire), un OBJET `{media:{id}}`
 * (anonymizer, un fichier), ou une LISTE — `{ids:[…]}`, `{created:[{id}…]}`, `{added:[{id}…]}`
 * (reader, anonymizer N fichiers).
 *
 * Évolutions du 2026-09-05 (ROUTE « Portage F2 ») — chacune répond à un comportement qu'une
 * app en place a DÉJÀ et que la brique ne savait pas faire ; les DÉFAUTS sont inchangés, le
 * gabarit généré se comporte exactement comme avant.
 */
(function (global) {
  'use strict';

  /**
   * DÉSIGNATION (2026-09-28, `media_paths.received_inputs`) : un fichier que la card reçoit SANS
   * qu'on le lui téléverse — choisi dans la médiathèque, glissé depuis l'arbre. Il suit le MÊME
   * chemin qu'un fichier (même vue d'upload, mêmes `extraFields` du volet, même lecture des ids,
   * même regroupement en lot) ; seule la requête change : `<champ>__designated` porte son chemin
   * au lieu du fichier. Le serveur le POINTE. Le suffixe est celui de `designation_field` (Python).
   */
  var DESIGNATION_SUFFIX = '__designated';
  function designated(f) { return !!f && typeof f.designation === 'string' && f.designation !== ''; }
  /** `{path, name?, type?}` → pseudo-fichier désigné (nom par défaut : fin du chemin). */
  function toDesignation(item) {
    var path = String(item.path || '');
    return { name: item.name || path.split('/').pop() || 'fichier', type: item.type || item.mime || '',
             size: 0, designation: path };
  }

  // Un input ACCEPTE-t-il ce fichier ? Lecture de son attribut `accept` (familles MIME
  // `audio/*`, types exacts, extensions `.wav`) — vide ou « tout type » (étoile/étoile) = tout.
  // Niveau MODULE et exposée (`WamaImport.accepts`, 2026-09-29) : la tuile Importer d'un port
  // de la card v4 (`wama-input-slots.js`) refuse avec la MÊME règle qu'ici — un `.txt` déposé
  // sur « Mélodie de référence » n'entre plus dans l'input audio. « Tout type » était lu comme
  // « un type qui commence par étoile-barre », c'est-à-dire AUCUN fichier.
  // (Commentaire en `//` : la graphie du jeton « tout type » fermerait un commentaire bloc.)
  function accepts(input, file) {
    var spec = (input.getAttribute('accept') || '').split(',').map(function (s) { return s.trim().toLowerCase(); }).filter(Boolean);
    if (!spec.length || spec.indexOf('*/*') >= 0 || spec.indexOf('*') >= 0) return true;
    var type = (file.type || '').toLowerCase();
    var nom = (file.name || '').toLowerCase();
    return spec.some(function (s) {
      if (s.charAt(0) === '.') return nom.slice(-s.length) === s;
      if (s.slice(-2) === '/*') return type.indexOf(s.slice(0, -1)) === 0;
      return type === s;
    });
  }

  /** Instances par id de zone de dépôt ET d'input fichier : la tuile Médiathèque et le glisser
   *  depuis l'arbre retrouvent la voie d'import de LEUR card sans connaître l'app. */
  var REGISTRY = {};

  function WamaImport(cfg) {
    cfg = cfg || {};

    function el(id) { return id ? document.getElementById(id) : null; }

    function poster(url, fd) {
      if (global.WamaApp && WamaApp.csrfFetch) {
        return WamaApp.csrfFetch(url, cfg.csrfToken, { method: 'POST', body: fd });
      }
      fd.append('csrfmiddlewaretoken', cfg.csrfToken);
      return fetch(url, { method: 'POST', body: fd });
    }

    // Envoi AVEC progression (évolution 8, 2026-09-07 : `XMLHttpRequest.upload`, une vidéo de 800 Mo
    // restait muette jusqu'au rechargement) : `WamaApp.postWithProgress`, partagé depuis le
    // 2026-11-25 avec « Ajouter à la file », qui envoie désormais ce qu'un dépôt envoyait.

    /**
     * Les ports d'ATTACHE de l'instance. `attach: 'card'` (2026-10-19) : les ports FICHIER de la
     * card d'entrée v4 de la zone de dépôt (`WamaInputSlots.filePorts`, la brique de la card), relus
     * à chaque dépôt — et AUCUN quand la card dit qu'un dépôt CRÉE (`data-wama-depot`, forme
     * d'entrée déduite de l'obligation des ports, `app_registry.entry_form`) : le fichier part alors
     * vers `uploadUrl`. Jumelle de `WamaApp.addToQueue({ports: 'card'})` ; le composer et le
     * générateur d'apps écrivaient chacun ce relevé. Une LISTE d'ids reste lue telle quelle.
     */
    function attachInputs() {
      var mode = cfg.attach || (entryCard() ? 'card' : null);
      if (mode !== 'card') return mode || [];
      var card = entryCard();
      if (!card || !global.WamaInputSlots) return [];
      return WamaInputSlots.filePorts(card).map(function (port) { return port.inputId; });
    }

    /**
     * La card d'entrée v4 de l'instance, quand un dépôt y JOINT (`data-wama-depot="attache"`) — null
     * sinon. LE GESTE EXPLICITE (2026-11-25, décision de Fabien) : sur une telle card, un dépôt
     * REMPLIT ses ports et n'envoie RIEN ; « Ajouter à la file » et « Lancer » créent. La card les
     * rend pour toute app (`_new_item_card_v4.html`) : sans `attach` déclaré, l'instance joint aux
     * ports de sa card (`attach: 'card'` implicite), et câble ses boutons quand la page ne le fait
     * pas elle-même (`data-entry-add="import"`, `wireEntryButtons`).
     */
    function entryCard() {
      var zone = el(cfg.dropZoneId) || el(cfg.fileInputId);
      var card = zone && zone.closest ? zone.closest('[data-wama-ports]') : null;
      return (card && card.getAttribute('data-wama-depot') === 'attache') ? card : null;
    }

    /** Un PORT de la card prend-il ce fichier ? Les ports où un dépôt se JOINT (`attachInputs`) et
     *  l'input de la zone — celui d'un port, sur une card qui CRÉE au dépôt. Un input sans `accept`
     *  prend tout (`accepts`). Ce que la réponse décide : un tel fichier n'est jamais testé comme
     *  lot (`handleFiles`, 2026-12-15). */
    function takenByAPort(file) {
      var ids = attachInputs().concat(cfg.fileInputId ? [cfg.fileInputId] : []);
      return ids.some(function (id) { var inp = el(id); return !!inp && accepts(inp, file); });
    }

    /** L'input porte-t-il déjà CE fichier (même nom, taille, date) ? */
    function holds(input, file) {
      return Array.prototype.some.call(input.files || [], function (x) {
        return x === file || (x.name === file.name && x.size === file.size
                              && x.lastModified === file.lastModified);
      });
    }

    /** Pose des fichiers dans l'input d'un port, puis UN `change` marqué `attached`. */
    function placeInPort(input, files) {
      try {
        var dt = new DataTransfer();
        files.forEach(function (f) { dt.items.add(f); });
        input.files = dt.files;
      } catch (e) { return; }
      input.dispatchEvent(new CustomEvent('change', { bubbles: true, detail: { attached: true } }));
    }

    function signaler(msg, niveau) {
      if (global.WamaApp && WamaApp.toast) WamaApp.toast(msg, niveau || 'error');
      else console.error('[WamaImport]', msg);
    }

    // Barre de progression d'ENVOI commune, dans la zone de dépôt (`WamaApp.uploadProgress`, classes
    // communes des cards) ; une app peut la REMPLACER (`onProgress` + `onSettled`) — aucune ne le
    // fait : c'est le même retour partout, c'est le but.
    function progressionCommune(loaded, size, file, index, total) {
      global.WamaApp.uploadProgress(el(cfg.dropZoneId), loaded, size, file, index, total);
    }

    function finCommune() { global.WamaApp.uploadProgressDone(el(cfg.dropZoneId)); }

    /**
     * Le champ POST du fichier : `fieldName` quand l'app le donne, sinon l'ID DU PORT de la card
     * qui porte `fileInputId` (lu par la brique de la card, `WamaInputSlots.filePorts`) — le
     * contrat de tout geste qui crée un élément (« Ajouter » de la card, l'outil d'ajout de
     * l'assistant et du Studio, 2026-11-27). `file` / `files` ne restent que hors d'une card v4.
     */
    function fileField() {
      if (cfg.fieldName) return cfg.fieldName;
      var slots = global.WamaInputSlots;
      var input = el(cfg.fileInputId);
      var port = (slots && input ? slots.filePorts(input) : []).filter(function (p) {
        return p.inputId === cfg.fileInputId;
      })[0];
      return (port && port.id) || (cfg.multiple ? 'files' : 'file');
    }

    // Identifiants d'une réponse — lecture TOLÉRANTE (`id`/`job_id`/`pk`, `media`, listes `ids`/
    // `created`/`added`) : `WamaApp.responseIds` depuis le 2026-11-25 (elle vivait ici, « Ajouter à
    // la file » en a besoin pour les mêmes vues). Sa raison : converter répondait `job_id` là où la
    // vue générée répond `id`, et l'identifiant sortait `undefined`, sans card ni erreur.

    /**
     * Envoie UN fichier, ou TOUS (`cfg.multiple` : une seule requête, champ répété — reader
     * poste `files` × N et son serveur groupe le lot lui-même, évolution 2). Rend
     * `{ids, data}` ; `ids` vide si erreur (déjà signalée).
     */
    async function envoyer(fichiers, index, total) {
      var fd = new FormData();
      var champ = fileField();
      fichiers.forEach(function (f) {
        if (designated(f)) fd.append(champ + DESIGNATION_SUFFIX, f.designation);
        else fd.append(champ, f);
      });
      if (typeof cfg.extraFields === 'function') cfg.extraFields(fd, fichiers[0], fichiers);
      if (joinPagesWanted()) fd.append('join_pages', '1');
      var afficher = (typeof cfg.onProgress === 'function') ? cfg.onProgress : progressionCommune;
      try {
        // TOUJOURS par XHR (08/09) : la progression d'envoi est un retour COMMUN, pas une
        // option d'app. `poster` (fetch) ne sert plus qu'aux requêtes sans fichier (consolidation).
        // `onProgress(loaded, size, fichier, index, total)` : la part de CE fichier et sa place.
        var resp = await global.WamaApp.postWithProgress(cfg.uploadUrl, fd, cfg.csrfToken, function (loaded, size) {
          afficher(loaded, size, fichiers[0], index || 0, total || 1);
        });
        var data = {};
        try { data = await resp.json(); } catch (e) { data = {}; }
        if (!resp.ok || data.error) {
          signaler('Import : ' + (data.error || resp.statusText || 'échec'));
          return { ids: [], data: data };
        }
        if (global.WamaFM && WamaFM.uploaded) WamaFM.uploaded();
        // Ajouté, mais avec une réserve que le serveur DIT (`warning` : une désignation refusée,
        // une nature hors vocabulaire) — jamais lue avant le 2026-10-13, donc jamais montrée.
        if (data.warning) signaler('Import : ' + data.warning, 'warning');
        return { ids: global.WamaApp.responseIds(data), data: data };
      } catch (err) {
        signaler('Import : ' + (err && err.message ? err.message : 'erreur réseau'));
        return { ids: [], data: null };
      }
    }

    /**
     * Point d'entrée UNIQUE, quelle que soit la provenance : glisser-déposer (explorateur
     * ou médiathèque), sélecteur de fichiers, ou appel direct d'une app.
     */
    async function handleFiles(files) {
      files = Array.prototype.slice.call(files || []);
      if (!files.length) return;

      // Un fichier peut être un descripteur de LOT : la décision appartient au formalisme
      // commun (structure du contenu), pas à cette brique. Portée DÉCLARÉE (évolution 6) :
      //   'single' (défaut) — seulement quand un fichier est déposé SEUL (le gabarit généré) ;
      //   'each'            — chaque fichier est testé, les lots reconnus sortent de l'envoi
      //                       (enhancer, synthesizer font ainsi aujourd'hui).
      // ⚠ Une DÉSIGNATION n'est jamais testée comme lot : la détection lit le CONTENU, qu'un
      // pseudo-fichier n'a pas (le serveur, lui, a le fichier).
      // ⚠ Un fichier qu'un PORT de la card prend non plus (2026-12-15, Fabien : « Un .txt fourni
      // au synthesizer sur son port work […] doit être pris comme un texte, pas comme un lot. On a
      // fait 2 ports séparés justement pour retirer l'ambiguïté ») : le fichier de LOT a son onglet,
      // qui DÉCLARE l'intention (`WamaBatchImport.previewFile`). La structure ne se lit que pour ce
      // qu'aucun port ne prend — un `.txt` posé sur l'image de l'imager ou sur l'audio de l'enhancer.
      if (cfg.batch && cfg.batch.detectAndHandle) {
        if ((cfg.batchScope || 'single') === 'each') {
          var restants = [];
          for (var b = 0; b < files.length; b++) {
            if (designated(files[b]) || takenByAPort(files[b])
                || !(await cfg.batch.detectAndHandle(files[b]))) restants.push(files[b]);
          }
          files = restants;
          if (!files.length) return;
        } else if (files.length === 1 && !designated(files[0]) && !takenByAPort(files[0])) {
          if (await cfg.batch.detectAndHandle(files[0])) return;
        }
      }

      // Refus AVANT envoi (évolution 3) : `beforeFile(file) → false` écarte le fichier — 4 apps
      // refusent une extension ou exigent un réglage avant d'envoyer (converter, enhancer audio,
      // imager, avatarizer). `extraFields` ne pouvait pas annuler ; ce hook le peut. Il dit
      // lui-même pourquoi (toast) : la brique ne signale pas un refus qu'elle n'a pas décidé.
      if (typeof cfg.beforeFile === 'function') {
        var gardes = [];
        for (var g = 0; g < files.length; g++) {
          if ((await cfg.beforeFile(files[g])) !== false) gardes.push(files[g]);
        }
        files = gardes;
        if (!files.length) return;
      }

      // ATTACHE (évolution 5, 2026-09-08 — composer, 8ᵉ adoption) : le fichier ne part pas vers
      // `uploadUrl`, il ENTRE dans l'input d'un port de référence — le même mouvement que
      // `WamaApp.injectFiles` (drag depuis l'explorateur), une seule mécanique, deux entrées.
      // DÉCLARATIF : `attach: ['melodyInput', …]` = les inputs candidats ; le fichier va au
      // premier dont l'attribut `accept` l'admet (le port DÉCLARE ce qu'il prend — la brique ne
      // connaît ni MIME ni extension par elle-même). Le `change` déclenché réveille ce qui
      // écoute l'input (`WamaInputMatch` pose sa chip). Une app SANS `uploadUrl` (composer :
      // prompt + lot + référence, rien à téléverser tel quel) REFUSE ce qui n'est ni lot ni
      // attachable — avant, un tel fichier était AVALÉ SANS TRACE (`batch-import.js:256`).
      var attach = attachInputs();
      if (attach.length) {
        var restes = [];
        // L'input de la zone, quand il est LUI-MÊME un port : un fichier choisi par son
        // sélecteur et routé vers un AUTRE port doit le quitter (2026-09-29, avatarizer : une
        // image choisie depuis la zone audio restait aussi dans `audio_input`, et serait partie
        // comme audio).
        var zoneInput = attach.indexOf(cfg.fileInputId) >= 0 ? el(cfg.fileInputId) : null;
        var moved = [];
        // PAR PORT, tout le dépôt d'un coup (2026-11-03, signalé par Fabien sur le composer) : la
        // boucle posait les fichiers UN PAR UN, chacun remplaçant le précédent — de plusieurs
        // fichiers glissés, seul le dernier restait. « Plusieurs fichiers d'un coup = un lot »
        // (`CARD_DESIGN §11.11 G`) : le port les garde tous, l'ajout à la file en fait le lot.
        var ports = [];
        files.forEach(function (f) {
          var cible = null;
          for (var a = 0; a < attach.length; a++) {
            var inp = el(attach[a]);
            if (inp && accepts(inp, f)) { cible = inp; break; }
          }
          if (!cible) { restes.push(f); return; }
          var port = ports.filter(function (p) { return p.input === cible; })[0];
          if (!port) { port = { input: cible, files: [] }; ports.push(port); }
          port.files.push(f);
        });
        ports.forEach(function (port) {
          var cible = port.input;
          var kept = (global.WamaApp && WamaApp.keptByPort) ? WamaApp.keptByPort(cible, port.files) : port.files;
          // Une DÉSIGNATION rejoint le port par son chemin (`WamaApp.designateInto`) — y compris
          // quand l'input de la zone EST le port : elle n'y est pas encore, contrairement à un
          // fichier. Le formulaire de création la poste par `WamaApp.appendFile`.
          var pointed = kept.filter(designated);
          var real = kept.filter(function (f) { return !designated(f); });
          if (pointed.length && global.WamaApp && WamaApp.designateInto) WamaApp.designateInto(cible, pointed);
          if (real.length && cible !== el(cfg.fileInputId)) {
            if (global.WamaApp && WamaApp.injectFiles) WamaApp.injectFiles(cible, real);
          } else if (real.length && !real.every(function (f) { return holds(cible, f); })) {
            // DÉPOSÉ sur la zone dont l'input EST le port (2026-09-29) : les fichiers viennent du
            // `dataTransfer`, ils ne sont pas encore dans l'input — la face « fichiers » de la card
            // v4 les lit là. On les y pose, avec un `change` MARQUÉ que la brique ignore (sinon il
            // reviendrait ici) : les écouteurs de la page, eux, le voient. Déjà dans l'input
            // (choisis par le sélecteur de la zone, qui EST le port) : rien à ré-injecter.
            placeInPort(cible, real);
          }
          if (zoneInput && cible !== zoneInput) {
            port.files.forEach(function (f) { if (!designated(f) && holds(zoneInput, f)) moved.push(f); });
          }
          // `afterAttach(input, file)` : l'app pose son ÉTAT (imager rafraîchit l'appariement,
          // avatarizer retient le fichier pour Générer) — après la détection de lot, jamais avant.
          if (typeof cfg.afterAttach === 'function') kept.forEach(function (f) { cfg.afterAttach(cible, f); });
        });
        if (moved.length) {
          try {
            var kept = new DataTransfer();
            Array.prototype.forEach.call(zoneInput.files, function (x) {
              if (!holds({ files: moved }, x)) kept.items.add(x);
            });
            zoneInput.files = kept.files;
            zoneInput.dispatchEvent(new CustomEvent('change', { bubbles: true, detail: { attached: true } }));
          } catch (e) { /* navigateur sans DataTransfer : l'app garde l'ancien état */ }
        }
        files = restes;
        if (!files.length) return;
      }
      // Sur une card d'entrée qui joint, ce qu'aucun port n'admet est REFUSÉ et dit — jamais envoyé
      // à côté des boutons de la card (geste explicite, 2026-11-25).
      if (!cfg.uploadUrl || entryCard()) {
        signaler('Fichier non attendu ici : ' + files.map(function (f) { return f.name; }).join(', '), 'warning');
        return;
      }

      var ids = [], reponses = [];
      if (cfg.multiple) {
        var r = await envoyer(files, 0, 1);
        ids = r.ids; reponses.push(r.data);
      } else {
        for (var i = 0; i < files.length; i++) {
          var ri = await envoyer([files[i]], i, files.length);
          ids = ids.concat(ri.ids); reponses.push(ri.data);
        }
      }
      // Fin de l'envoi, ids vides compris : la barre commune se retire (`finCommune`), ou
      // `onSettled(ids, reponses)` si l'app a remplacé l'affichage. `afterImport`, lui, n'est
      // appelé que si quelque chose a été créé (et recharge la page par défaut).
      try { ((typeof cfg.onSettled === 'function') ? cfg.onSettled : finCommune)(ids, reponses); }
      catch (e) { /* non bloquant */ }
      if (!ids.length) return;

      // Regroupement en lot(s) — l'app le déclare ; sans URL, les cards restent unitaires.
      //
      // ⚠ Se tromper de champ ne PLANTE PAS : le regroupement répond simplement
      // `{"consolidated": false}` et les cards restent isolées, sans message. La vue est celle de
      // la fabrique commune (`queue_manipulation`), qui lit `ids` — dans toutes les apps depuis
      // que le converter a perdu sa vue propre et son champ `job_ids` (2026-10-16 ; mesuré le
      // 2026-08-22 : `job_ids` repris de converter.js créait les cards sans jamais les grouper).
      // Commentaire corrigé le 2026-11-10 : il décrivait encore les deux contrats.
      if (cfg.consolidateUrl && ids.length > 1) {
        var fd = new FormData();
        var champ = cfg.consolidateField || 'ids';
        ids.forEach(function (id) { fd.append(champ, id); });
        try { await poster(cfg.consolidateUrl, fd); } catch (e) { /* non bloquant */ }
      }

      // `afterImport(ids, reponses)` (évolution 7) : 5 apps insèrent la card dans le DOM au
      // lieu de recharger — elles ont besoin de la RÉPONSE, pas seulement de l'id.
      if (typeof cfg.afterImport === 'function') cfg.afterImport(ids, reponses);
      else global.location.reload();
    }

    /** Fait passer du TEXTE (URL collée, liste saisie) par le même chemin qu'un fichier. */
    function ingestText(text, filename) {
      if (cfg.batch && cfg.batch.ingestText) return cfg.batch.ingestText(text, filename);
      return handleFiles([new File([text], filename || 'import.txt', { type: 'text/plain' })]);
    }

    /**
     * « UN SEUL DOCUMENT » (2026-11-10, décision de Fabien : « proposer à l'ajout de plusieurs
     * images […] de les fusionner en 1 seul fichier pdf ») — un choix du DÉPÔT, pas un réglage
     * d'élément : l'app le DÉCLARE (`joinPages: true`, ou le libellé), la brique pose la case
     * DANS la zone, sous son texte, et poste `join_pages=1` avec les fichiers. Le serveur réunit
     * les images en UN PDF, une seule card (`reader/views._joined_pages`, brique
     * `pdf_pages.pages_to_pdf`). Dans la zone et non à côté (vu au navigateur le 2026-11-10) : la
     * zone est une TUILE d'une rangée flex, une sœur devenait une tuile de plus et l'écrasait. Son
     * clic n'ouvre pas le sélecteur : la garde du clic laisse passer les libellés.
     */
    var JOIN_PAGES_LABEL = 'Un seul document (PDF)';
    var JOIN_PAGES_TITLE = 'Les images déposées ensemble deviennent un seul document PDF, une seule card';
    function joinPagesBox() { return cfg.dropZoneId ? el(cfg.dropZoneId + 'JoinPages') : null; }
    function joinPagesWanted() { var box = joinPagesBox(); return !!(box && box.checked); }
    function placeJoinPagesBox(dz) {
      if (!cfg.joinPages || !dz || joinPagesBox()) return;
      var wrap = document.createElement('div');
      wrap.className = 'form-check small mb-0';
      wrap.title = JOIN_PAGES_TITLE;
      var box = document.createElement('input');
      box.type = 'checkbox';
      box.className = 'form-check-input';
      box.id = cfg.dropZoneId + 'JoinPages';
      var label = document.createElement('label');
      label.className = 'form-check-label';
      label.htmlFor = box.id;
      label.textContent = (typeof cfg.joinPages === 'string') ? cfg.joinPages : JOIN_PAGES_LABEL;
      wrap.appendChild(box);
      wrap.appendChild(label);
      dz.appendChild(wrap);
    }

    /**
     * « Ajouter à la file » et « Lancer » d'une card d'entrée dont la page ne câble pas l'ajout
     * (`data-entry-add="import"`) — par la brique commune `WamaApp.addToQueue`, avec CE QUE
     * l'instance envoyait au dépôt : sa vue d'upload, ses champs (`extraFields`), le champ du
     * fichier (`fileField` : l'id du port), l'envoi en une requête (`multiple`), la case « un
     * seul document », le regroupement en lot et sa suite (`afterImport`). Le moment change, pas
     * l'envoi (geste explicite, 2026-11-25).
     */
    function wireEntryButtons() {
      var card = entryCard();
      var add = card && card.querySelector('[data-entry-add="import"]');
      if (!add || !cfg.uploadUrl || !global.WamaApp || !global.WamaApp.addToQueue) return;
      var portOptions = {};
      if (cfg.fileInputId) portOptions[cfg.fileInputId] = { field: fileField() };
      global.WamaApp.addToQueue({
        url: cfg.uploadUrl, csrfToken: cfg.csrfToken, button: add,
        ports: 'card', portOptions: portOptions,
        consolidateUrl: cfg.consolidateUrl, together: !!cfg.multiple,
        extraFields: function (fd) {
          if (typeof cfg.extraFields === 'function') cfg.extraFields(fd);
          if (joinPagesWanted()) fd.append('join_pages', '1');
        },
        afterAdded: function (ids, reponses) {
          if (typeof cfg.afterImport === 'function') cfg.afterImport(ids, reponses);
          else global.location.reload();
        },
      });
    }

    function brancher() {
      var dz = el(cfg.dropZoneId);
      var fi = el(cfg.fileInputId);
      placeJoinPagesBox(dz);
      wireEntryButtons();

      if (dz) {
        // Repères posés sur l'élément : un second branchement (batch-import pose les siens)
        // ne doit pas doubler les envois — la leçon de la double inclusion du 18/08.
        if (dz.dataset.wamaImportBound !== '1') {
          dz.dataset.wamaImportBound = '1';
          // Clic = ouvrir le sélecteur — SAUF sur un LIEN ou un INPUT de la zone.
          //
          // Les liens : la card commune y rend « gabarit de lot » et « ou importer un
          // dossier » ; sans la garde, télécharger le gabarit ouvrait AUSSI le sélecteur
          // (le reader s'en protégeait seul ; porté à la brique le 2026-09-07).
          //
          // ⚠ LES INPUTS, et c'est le défaut que Fabien a signalé le 2026-09-08 : « quand
          // je clique sur "ou importer un dossier", c'est la fenêtre FICHIER qui s'ouvre ».
          // Le lien faisait pourtant son travail. MESURÉ (trace des phases de capture sur
          // la zone, + `filechooser` de Playwright) : son `onclick` appelle
          // `folderInput.click()`, et ce clic PROGRAMMATIQUE sur l'input caché — qui vit
          // DANS la zone — remonte jusqu'ici. Sa cible n'est pas un `<a>`, la garde le
          // laissait passer, et la zone demandait une SECONDE fenêtre, celle des fichiers,
          // qui recouvrait la bonne. Défaut mesuré sur les 7 apps qui offrent l'affordance.
          // *Une garde qui nomme la SOURCE du clic (un lien) rate le clic que ce lien
          // ÉMET.* Le geste nocturne ne pouvait pas le voir : il vérifie que l'`onclick`
          // cite l'input, puis pilote l'input DIRECTEMENT (`set_input_files`) — il
          // n'emprunte jamais le chemin humain.
          // Les LIBELLÉS (2026-11-10) : celui de la case « un seul document » (`joinPages`), posée
          // dans la zone — son clic coche la case, il n'ouvre pas le sélecteur.
          if (fi) dz.addEventListener('click', function (e) {
            if (e.target && e.target.closest && e.target.closest('a, input, label')) return;
            fi.click();
          });
          // DEUX classes de survol, à dessein (2026-09-07, 1ʳᵉ adoption par une app EN
          // PLACE) : la card v4 stylise `.wama-mod-import.dragover`, la card v3 commune
          // (`_new_item_card.html`, 10 apps) stylise `.drop-zone.drag-over` (app_modern.css).
          // N'en poser qu'une aurait fait perdre au transcriber son surlignage au survol —
          // une régression VISUELLE, que les 5 gestes nocturnes ne mesurent pas.
          dz.addEventListener('dragover', function (e) {
            e.preventDefault();
            dz.classList.add('dragover', 'drag-over');
          });
          dz.addEventListener('dragleave', function () { dz.classList.remove('dragover', 'drag-over'); });
          dz.addEventListener('drop', function (e) {
            e.preventDefault();
            dz.classList.remove('dragover', 'drag-over');
            if (!e.dataTransfer) return;
            // IMPORT = UN SEUL GESTE (décision Fabien 05/09, CARD_DESIGN §11.11 B bis) :
            // fichier(s) ET dossier(s), dépôt ET clic. La brique GLOBALE WamaFolderImport
            // traverse un drop mêlant les deux (récursif) et rend une liste plate ; sans
            // elle, repli sur `dataTransfer.files`. ⚠ Jusqu'au 05/09 cette brique ne lisait
            // que `files` : un DOSSIER déposé sur une app générée n'était pas traversé —
            // alors que 9 apps en place le faisaient chacune dans leur handler. Câbler le
            // parc sur la brique sans ce maillon aurait RÉGRESSÉ le drop de dossier.
            if (global.WamaFolderImport && global.WamaFolderImport.collect) {
              global.WamaFolderImport.collect(e.dataTransfer).then(function (liste) {
                var files = global.WamaFolderImport.files(liste);
                if (files.length) handleFiles(files);
              });
            } else if (e.dataTransfer.files && e.dataTransfer.files.length) {
              handleFiles(e.dataTransfer.files);
            }
          });
        }
      }

      if (fi && fi.dataset.wamaImportBound !== '1') {
        fi.dataset.wamaImportBound = '1';
        fi.addEventListener('change', function (e) {
          if (e.detail && e.detail.attached) return;   // posé par `placeInPort` : déjà traité
          if (this.files && this.files.length) {
            handleFiles(this.files);
            // Re-déposer le MÊME fichier doit re-déclencher → on vide l'input… SAUF s'il est
            // lui-même un port d'attache (`attach` le cite) : le fichier doit y RESTER.
            if (attachInputs().indexOf(this.id) < 0) this.value = '';
          }
        });
      }

      // Sélecteur de DOSSIER (`<input webkitdirectory>`, `folder_input_id` de la card) :
      // l'autre moitié du même geste, par le clic. Déclaré par l'app (`folderInputId`) —
      // ce câblage vivait dans le gabarit GÉNÉRÉ, hors brique, donc absent de toute app
      // qui adopterait la brique sans passer par le générateur.
      var fdi = el(cfg.folderInputId);
      if (fdi && fdi.dataset.wamaImportBound !== '1') {
        fdi.dataset.wamaImportBound = '1';
        fdi.addEventListener('change', function () {
          if (!this.files || !this.files.length) return;
          var files = global.WamaFolderImport
            ? global.WamaFolderImport.files(global.WamaFolderImport.fromInput(this.files))
            : Array.prototype.slice.call(this.files);
          if (files.length) handleFiles(files);
          this.value = '';
        });
      }
    }

    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', brancher);
    } else {
      brancher();
    }

    /** Fichiers DÉSIGNÉS (`[{path, name?, type?}]`) : le même chemin qu'un dépôt, sans octets. */
    function handleDesignations(items) {
      return handleFiles((items || []).filter(function (i) { return i && i.path; }).map(toDesignation));
    }

    var api = { handleFiles: handleFiles, handleDesignations: handleDesignations,
                ingestText: ingestText, brancher: brancher, takes: takenByAPort };
    if (cfg.fileInputId) REGISTRY[cfg.fileInputId] = api;
    if (cfg.dropZoneId) REGISTRY[cfg.dropZoneId] = api;
    return api;
  }

  /** La voie d'import d'une card, par l'id de sa zone de dépôt ou de son input fichier. */
  WamaImport.forElement = function (id) { return (id && REGISTRY[id]) || null; };
  WamaImport.DESIGNATION_SUFFIX = DESIGNATION_SUFFIX;

  // ⚠ Les helpers « chemin serveur → File → input » (drag depuis l'explorateur, montages)
  // vivent dans wama-app-base.js (`WamaApp.filesFromServerPaths` / `injectFiles`) : ce
  // fichier-ci n'est chargé que par les apps GÉNÉRÉES, l'explorateur est sur toutes les pages.

  // ── ARRIVÉE d'un « Envoyer vers » (2026-12-26) ─────────────────────────────────────────────
  // Une app qui ne crée rien d'un fichier seul s'ouvre avec ce fichier JOINT : la source le laisse
  // sous l'adresse de la page (`wama-send-to.js`), la voie d'import dont un port le prend le reçoit
  // comme un fichier glissé depuis l'arbre. Lu UNE fois : un rechargement ne le rejoint pas ; laissé par
  // une navigation interrompue, il ne se joint pas à une visite ultérieure (`FRESH`).
  var ARRIVAL = 'wama.arrival:', FRESH = 2 * 60 * 1000;
  function arrive(items) {
    var voies = Object.keys(REGISTRY).map(function (id) { return REGISTRY[id]; })
      .filter(function (api, i, all) { return all.indexOf(api) === i; });
    var left = (items || []).filter(function (i) { return i && i.path; });
    voies.forEach(function (api) {
      var mine = left.filter(function (item) { return api.takes(toDesignation(item)); });
      if (!mine.length) return;
      left = left.filter(function (item) { return mine.indexOf(item) < 0; });
      api.handleDesignations(mine);
    });
    if (left.length && global.WamaApp && WamaApp.toast) {
      WamaApp.toast('Fichier non attendu ici : '
                    + left.map(function (i) { return i.name || i.path; }).join(', '), 'warning');
    }
  }
  function takeArrival() {
    var held = null;
    try {
      held = sessionStorage.getItem(ARRIVAL + location.pathname);
      if (held) sessionStorage.removeItem(ARRIVAL + location.pathname);
      held = held && JSON.parse(held);
    } catch (e) { held = null; }
    if (held && Date.now() - held.at < FRESH) arrive(held.files);
  }
  // Après `load` : la card et ses ports sont câblés (briques et page chargées), quel que soit l'ordre.
  if (global.addEventListener) global.addEventListener('load', function () { setTimeout(takeArrival, 0); });

  WamaImport.arrive = arrive;
  WamaImport.accepts = accepts;
  global.WamaImport = WamaImport;
})(window);
