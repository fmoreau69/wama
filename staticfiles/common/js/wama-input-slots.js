/**
 * WAMA — ZONE DE PREVIEW de la card d'entrée (card v4) : ports en onglets, modalités dans la
 * preview, bascule sur les fichiers attachés. Spec : CARD_DESIGN.md §11.11 B / B bis / D.
 *
 * Le contrat, en une phrase : le PORT est la case, la MODALITÉ est ce qu'on y met.
 *   - onglet `[data-port-tab]`  → montre le pane `[data-port-pane]` du port ;
 *   - face `mods` du pane       → TOUTES les modalités du port, visibles d'un coup ;
 *   - face `files`              → ce qui est attaché à l'input du port (liste ou aperçu) ;
 *   - la hauteur ne change JAMAIS (CSS) ; ce qui déborde défile.
 *
 * CE QUE CETTE BRIQUE NE FAIT PAS, et pourquoi : elle n'ENVOIE rien. L'import reste le geste
 * des briques existantes — `WamaImport` (liée aux ids `dropZoneId`/`fileInputId`/`folderInputId`,
 * qui sont ceux de la v3), `batch-import.js`, `MediaPicker`, `WamaInputMatch` (chip du fichier
 * de référence, requis/suggéré) — et du JS d'app, dont les ids sont préservés. La modalité
 * « attache » d'une card `data-wama-depot="attache"` n'est PAS un autre chemin : le fichier
 * entre dans l'input du port, et le `change` de l'app fait le reste (le geste de MediaPicker).
 *
 * Zéro code par app : auto-init sur DOMContentLoaded. Garde anti-double-init comme
 * wama-new-item-card.js. Une card rendue plus tard (modale du Studio) : `WamaInputSlots.wire`.
 *
 * `WamaInputSlots.filePorts(node)` (2026-10-20) : la SEULE lecture des ports d'une card hors de
 * cette brique — l'envoi (`WamaApp.addToQueue({ports: 'card'})`), le dépôt qui se joint
 * (`WamaImport({attach: 'card'})`), le réglage lié à un port (`wama-params`), les slots
 * d'appariement du composer et l'app qui cherche l'input d'UN port (avatarizer) relevaient chacun
 * les panes à leur façon.
 */
(function (global) {
    'use strict';

    /** Les ports FICHIER d'une card v4, `[{id, inputId, zoneId, urlInputId}]` — un par onglet qui
     *  porte un input (`data-port-kind="file"` : ni le live ni le lot), dans l'ordre de la card ;
     *  `zoneId`, l'id de l'onglet s'il en a un (`undefined` sinon) ; `urlInputId` (2026-10-20),
     *  l'id du champ de sa modalité URL s'il en a une. `node` : un
     *  élément DANS la card (bouton, zone de dépôt) ou la card elle-même ; `document` : les ports
     *  de toutes les cards de la page (`[]` hors de toute card). */
    function filePorts(node) {
        var scope = !node ? null
            : node.closest ? node.closest('[data-wama-ports]')
            : node.querySelectorAll ? node : null;
        if (!scope) return [];
        return Array.prototype.map.call(
            scope.querySelectorAll('[data-port-pane][data-port-kind="file"]'),
            function (pane) {
                // Une card qui EXISTE montre aussi ses ports (`wama-card-inputs.js`) : ils n'alimentent rien de la page.
                if (pane._wamaHeld) return {};
                var url = pane.querySelector ? pane.querySelector('.wama-mod-url input') : null;
                return { id: pane.getAttribute('data-port-pane'),
                         inputId: pane.getAttribute('data-port-input'),
                         zoneId: pane.id || undefined,
                         urlInputId: (url && url.id) || undefined };
            }).filter(function (p) { return p.inputId; });
    }

    /** Les PANES d'une card, tels que la page les porte — pour qui les remplit (`wama-card-inputs.js`). */
    function panes(card) { return Array.prototype.slice.call(card.querySelectorAll('[data-port-pane]')); }

    /** Ne laisse visibles que les onglets `ids` (ports, `lot`) de la card, et montre le premier
     *  — rend les ids gardés, dans l'ordre de la card (2026-10-20 : la card d'un port seul, ou du
     *  seul fichier de lot, dans la modale d'une card d'entrée du Studio). `ids` absent : tout. */
    function restrict(card, ids) {
        var kept = [];
        card.querySelectorAll('[data-port-tab]').forEach(function (tab) {
            var keep = !ids || ids.indexOf(tab.dataset.portTab) >= 0;
            tab.style.display = keep ? '' : 'none';
            if (keep) kept.push(tab.dataset.portTab);
        });
        if (kept.length) activate(card, kept[0]);
        return kept;
    }

    /** Le port « En direct » de la card (`data-port-kind="live"`), ou null. */
    function livePane(node) {
        var card = !node ? null : node.closest ? node.closest('[data-wama-ports]') : node;
        return (card && card.querySelector) ? card.querySelector('[data-port-pane][data-port-kind="live"]') : null;
    }

    /** CE QUE LE PORT « EN DIRECT » TIENT (2026-11-29, le geste explicite) : une capture terminée
     *  REMPLIT le port, comme un fichier déposé remplit le sien — rien n'est créé ; « Ajouter à la
     *  file » l'envoie (`WamaApp.addToQueue`). `held` = `{url, fields: [[nom, valeur, nom de
     *  fichier?]]}` — la route que la capture désigne et ce qu'elle y poste ; `null` le vide. Rend le
     *  pane, ou null sans port « En direct ». */
    function holdLive(node, held) {
        var pane = livePane(node);
        if (!pane) return null;
        pane._wamaLive = (held && held.url) ? held : null;
        pane.classList.toggle('is-filled', !!pane._wamaLive);
        checkReady(pane.closest('[data-wama-ports]'));
        return pane;
    }

    /** La capture que le port « En direct » de la card tient (`holdLive`), ou null. */
    function heldLive(node) {
        var pane = livePane(node);
        return (pane && pane._wamaLive) || null;
    }

    /** LA ZONE DU RÉSULTAT EN DIRECT de la card (`data-wama-live-result`, rendue pour les capacités
     *  `instant_preview` / `has_live_input`, 2026-12-01), ou null — trouvée depuis n'importe quel
     *  nœud de la card (son bouton Speak) : la page n'a aucun id à lui passer. Dans la file, une zone de MICRO reste repliée (`is-idle`) tant que la
     *  capture n'a pas démarré ; dans « Direct », la card dépliée la montre toujours. */
    function resultZone(node) {
        var card = !node ? null : node.closest ? node.closest('[data-wama-ports]') : node;
        return (card && card.querySelector) ? card.querySelector('[data-wama-live-result]') : null;
    }

    /** La capture démarre : la zone du résultat se montre, aussi dans la file. Rend la zone, ou null. */
    function wakeResult(node) {
        var zone = resultZone(node);
        if (zone) zone.classList.remove('is-idle');
        return zone;
    }

    /** « Copier » le résultat montré — le geste commun (`WamaApp.copyText`). */
    function wireResultCopy(card) {
        var zone = resultZone(card);
        var button = zone && zone.querySelector('[data-live-copy]');
        if (!button) return;
        button.addEventListener('click', function (e) {
            e.stopPropagation();
            var shown = zone.querySelector('[data-instant-text], [data-live-output]');
            var app = global.WamaApp || {};
            if (shown && app.copyText) app.copyText((shown.innerText || shown.textContent || '').trim(), button);
        });
    }

    function inputOf(pane) {
        var id = pane.dataset.portInput;
        return (id && document.getElementById(id)) || pane.querySelector('input[type="file"]');
    }

    function showFace(pane, name) {
        pane.querySelectorAll('[data-port-face]').forEach(function (f) {
            f.classList.toggle('is-active', f.dataset.portFace === name);
        });
    }

    /** Ces fichiers vont-ils sur UNE card ? Leurs extensions tiennent dans un même ensemble déclaré par
     *  le port (`gathered_files.gathering` : des images et des PDF, des sons…) ; aucun ensemble = toutes. */
    function goTogether(box, files) {
        var sets = (box.getAttribute('data-one-card-sets') || '').split(';').filter(Boolean);
        if (!sets.length) return true;
        return sets.some(function (set) {
            var extensions = set.split(',');
            return files.every(function (f) {
                var name = String(f.name || '').toLowerCase();
                return extensions.some(function (e) { return name.slice(-e.length) === e; });
            });
        });
    }

    /** « Une seule card » : l'interrupteur de la zone du port (`_one_card_switch.html`) est-il montré et
     *  posé ? Faux pour un port qui n'en a pas. LA lecture, partagée avec l'envoi (`WamaApp.addToQueue`). */
    function wantsOneCard(pane) {
        var box = pane && pane.querySelector ? pane.querySelector('[data-one-card-box]') : null;
        var input = box && box.querySelector('[data-one-card]');
        return !!(input && input.checked && !box.classList.contains('d-none'));
    }

    // ── Ce qu'un fichier MONTRE (2026-12-31, accord de Fabien du 2026-12-29 : « je ne vois plus les fichiers ») ──
    // Un seul : en grand, l'aperçu en ligne commun. Plusieurs : une vignette et un nom chacun, agrandie au survol ou au
    // clavier ; un clic ouvre la visionneuse, qui les parcourt. Un fichier du poste se montre sans partir au serveur.
    var LARGE = /^(image|video|audio|model)\/|^application\/pdf$/;
    var ZOOMED = /^(image|video)\//;
    var DESIGNATED_FACE = '/filemanager/api/preview/?path=';
    var localUrls = typeof WeakMap === 'function' ? new WeakMap() : null, pointedFaces = {}, playerCount = 0, zoom = null;

    /** `{name, url, mime_type}` d'une entrée du port : un fichier porté par la card, désigné, ou du poste. */
    function faceOf(entry, ready) {
        if (entry.held) return entry;
        if (entry.designation) {
            var known = pointedFaces[entry.designation];
            if (known) return known;
            pointedFaces[entry.designation] = { name: entry.name, url: '', mime_type: '' };
            if (typeof fetch === 'function') {
                fetch(DESIGNATED_FACE + encodeURIComponent(entry.designation), { credentials: 'same-origin' })
                    .then(function (r) { return r.ok ? r.json() : null; })
                    .then(function (face) {
                        if (!face || !face.url) return;
                        pointedFaces[entry.designation] = Object.assign({}, face, { name: entry.name || face.name });
                        ready();
                    }).catch(function () { /* le nom suffit */ });
            }
            return pointedFaces[entry.designation];
        }
        var url = localUrls && localUrls.get(entry);
        if (!url && localUrls && global.URL && global.URL.createObjectURL) {
            try { url = global.URL.createObjectURL(entry); localUrls.set(entry, url); } catch (e) { url = ''; }
        }
        return { name: entry.name, url: url || '', mime_type: entry.type || '' };
    }
    function closeZoom() { if (zoom) { zoom.remove(); zoom = null; } }
    function zoomOn(tile, face) {
        closeZoom();
        var view = global.WamaMediaPreview;
        if (!view || !face.url || !ZOOMED.test(face.mime_type || '')) return;
        zoom = document.createElement('div');
        zoom.className = 'wama-file-zoom';
        zoom.setAttribute('aria-hidden', 'true');
        zoom.innerHTML = view.tileHtml(face, {});
        document.body.appendChild(zoom);
        var at = tile.getBoundingClientRect(), box = zoom.getBoundingClientRect();
        var above = at.top - box.height - 6;
        zoom.style.left = Math.max(6, Math.min(at.left + at.width / 2 - box.width / 2, global.innerWidth - box.width - 6)) + 'px';
        zoom.style.top = (above >= 6 ? above : at.bottom + 6) + 'px';
    }
    function cross(name, act) {
        var x = document.createElement('span');
        x.className = 'wama-file-x'; x.textContent = '✕'; x.setAttribute('role', 'button'); x.title = 'Retirer';
        x.setAttribute('aria-label', 'Retirer ' + name);
        x.tabIndex = 0;
        x.addEventListener('click', function (ev) { ev.stopPropagation(); closeZoom(); act(); });
        x.addEventListener('keydown', function (ev) {
            if (ev.key !== 'Enter' && ev.key !== ' ') return;
            ev.preventDefault(); ev.stopPropagation(); act();
        });
        return x;
    }
    /** Le lecteur monté dans la liste d'un pane s'arrête : il vit hors du DOM, il jouerait encore. */
    function releaseFiles(pane) {
        closeZoom();
        var one = pane.querySelector('.wama-file-one-host');
        if (one && global.WamaMediaPreview) WamaMediaPreview.releaseMedia(one);
    }
    /** Pose `entries` dans la liste : `off(i)` retire la i-ème, null quand elle ne se retire pas. */
    function showFiles(pane, list, entries, off, redraw) {
        var view = global.WamaMediaPreview;
        var faces = entries.map(function (entry) { return faceOf(entry, redraw); });
        releaseFiles(pane);
        list.textContent = '';
        var only = faces.length === 1 && view && faces[0].url && LARGE.test(faces[0].mime_type || '');
        faces.forEach(function (face, i) {
            var tile = document.createElement('div'), remove = off(i);
            tile.className = (only ? 'wama-file-one' : 'wama-file-tile') + (entries[i].fresh ? ' is-fresh' : '');
            tile.title = entries[i].name;
            if (only) {
                var host = document.createElement('div');
                host.className = 'wama-file-one-host';
                host.dataset.playerId = 'port' + (++playerCount);
                tile.appendChild(host);
                view.renderInline(host, Object.assign({}, face, { name: '' }), false);
            } else {
                var pic = document.createElement('span'), name = document.createElement('span');
                pic.className = 'wama-file-pic';
                if (view) pic.innerHTML = view.tileHtml(face, {});
                name.className = 'wama-file-name';
                name.textContent = entries[i].name;
                tile.appendChild(pic); tile.appendChild(name);
            }
            if (view && face.url && !(only && /^(audio|video)\//.test(face.mime_type))) {
                var show = function (ev) { ev.stopPropagation(); closeZoom(); view.showWithNav(face, faces, i); };
                tile.tabIndex = 0;
                tile.setAttribute('role', 'button');
                tile.setAttribute('aria-label', 'Voir ' + entries[i].name);
                tile.addEventListener('click', show);
                tile.addEventListener('keydown', function (ev) {
                    if (ev.target === tile && (ev.key === 'Enter' || ev.key === ' ')) { ev.preventDefault(); show(ev); }
                });
                if (!only) {
                    ['mouseenter', 'focus'].forEach(function (kind) { tile.addEventListener(kind, function () { zoomOn(tile, face); }); });
                    ['mouseleave', 'blur'].forEach(function (kind) { tile.addEventListener(kind, closeZoom); });
                }
            }
            if (remove) tile.appendChild(cross(entries[i].name, remove));
            list.appendChild(tile);
        });
    }

    /** Les fichiers d'une card qui EXISTE (`pane._wamaHeld`, `card_inputs.held`) : ceux qu'elle porte, moins ceux qu'on
     *  retire, puis ceux qui attendent « Mettre à jour » — à leur place sur un port d'un seul fichier. */
    function renderHeld(card, pane, staged) {
        var held = pane._wamaHeld, list = pane.querySelector('[data-files-list]');
        var meta = pane.querySelector('[data-files-meta]'), title = pane.querySelector('[data-files-title]');
        var tab = card.querySelector('[data-port-tab="' + pane.dataset.portPane + '"] [data-port-count]');
        var kept = held.files.filter(function (f) { return held.gone.indexOf(f.rank) < 0; })
            .map(function (f) { return Object.assign({ held: true }, f); });
        var fresh = staged.map(function (f) { return f.designation ? Object.assign({ fresh: true }, f) : f; });
        var replaced = !held.several && staged.length ? kept[0] : null;
        var entries = replaced ? fresh : kept.concat(fresh), before = replaced ? 0 : kept.length;
        if (tab) tab.textContent = entries.length ? '· ' + entries.length : '';
        showFiles(pane, list, entries, function (i) {
            if (i >= before) return function () { removeAt(card, pane, i - before); };
            if (!held.removable) return null;
            return function () { held.gone.push(entries[i].rank); renderFiles(card, pane); };
        }, function () { renderFiles(card, pane); });
        Array.prototype.slice.call(list.children, before).forEach(function (tile) { tile.classList.add('is-fresh'); });
        if (title) title.textContent = entries.length === 1 ? entries[0].name : entries.length + ' fichiers';
        meta.textContent = '';
        var said = replaced ? 'Remplacera « ' + replaced.name + ' ».'
            : [staged.length && kept.length ? staged.length + (staged.length > 1 ? ' ajoutés' : ' ajouté') : '',
               held.gone.length ? held.gone.length + (held.gone.length > 1 ? ' retirés' : ' retiré') : ''].filter(Boolean).join(', ');
        if (said) {
            meta.appendChild(document.createTextNode(said + ' '));
            var keep = document.createElement('button');
            keep.type = 'button';
            keep.className = 'btn btn-link btn-sm p-0';
            keep.dataset.filesKeep = '';
            keep.textContent = replaced ? 'Garder « ' + replaced.name + ' »' : 'Revenir aux fichiers de la card';
            keep.addEventListener('click', function () { keepHeld(card, pane); });
            meta.appendChild(keep);
        }
        showFace(pane, entries.length ? 'files' : 'mods');
        held.changed();
    }
    function keepHeld(card, pane) {
        var input = inputOf(pane), url = pane.querySelector('[data-port-url]');
        pane._wamaHeld.gone = [];
        if (input) { input.value = ''; if (global.WamaApp) WamaApp.clearDesignation(input); }
        if (url) url.value = '';
        renderFiles(card, pane);
    }

    /** Les fichiers attachés au port, montrés (§11.11 E) : la règle vit ici, pour la card d'entrée comme pour une card
     *  de la file. */
    function renderFiles(card, pane) {
        var input = inputOf(pane);
        var list = pane.querySelector('[data-files-list]');
        var meta = pane.querySelector('[data-files-meta]');
        var title = pane.querySelector('[data-files-title]');
        var tab = card.querySelector('[data-port-tab="' + pane.dataset.portPane + '"] [data-port-count]');
        // Fichiers joints ou DÉSIGNÉS (médiathèque, arbre — pointés, pas téléversés) : même chip,
        // même ✕ (2026-09-28, `WamaApp.designateInto`) ; la lecture est celle de l'envoi.
        var files = (global.WamaApp && WamaApp.inputEntries) ? WamaApp.inputEntries(input)
            : ((input && input.files) ? Array.prototype.slice.call(input.files) : []);
        if (pane._wamaHeld) { renderHeld(card, pane, files); return; }
        var designation = files.length > 0 && !!files[0].designation;
        if (tab) tab.textContent = files.length ? '· ' + files.length : '';
        checkReady(card);
        if (!list) return;
        if (!files.length) {
            releaseFiles(pane);
            list.textContent = '';
            showFace(pane, 'mods');
            if (meta) meta.textContent = '';
            return;
        }
        var total = files.reduce(function (sum, f) { return sum + (f.size || 0); }, 0);
        showFiles(pane, list, files, function (i) { return function () { removeAt(card, pane, i); }; },
                  function () { renderFiles(card, pane); });
        if (title) title.textContent = files.length === 1 ? files[0].name : files.length + ' fichiers';
        // Un fichier DÉSIGNÉ n'a pas de taille côté navigateur : il est pointé, pas téléversé.
        // Plusieurs : le dire ICI, avant le geste — un LOT, ou UNE card quand l'interrupteur de la
        // zone le demande (§11.11 G ; « Une seule card », 2026-12-28).
        var box = pane.querySelector('[data-one-card-box]');
        if (box) box.classList.toggle('d-none', files.length < 2 || !goTogether(box, files));
        if (meta) meta.textContent = files.length + ' fichier(s) · ' + (designation
            ? 'désigné (pointé, non copié)' : (total / 1048576).toFixed(1) + ' Mio')
            + (files.length > 1 ? (pane.hasAttribute('data-port-several') || wantsOneCard(pane) ? ' · une seule card'
                                   : ' · un lot de ' + files.length + ' éléments') : '');
        showFace(pane, 'files');
    }

    /** Retire un fichier de l'input (DataTransfer : seule façon de rebâtir une FileList). */
    function removeAt(card, pane, index) {
        var input = inputOf(pane);
        if (!input || !input.files) return;
        var pointed = (!input.files.length && global.WamaApp && WamaApp.designationsOf)
            ? WamaApp.designationsOf(input) : [];
        if (pointed.length > 1) {                     // son `change` rafraîchit la face
            WamaApp.designateInto(input, pointed.filter(function (d, i) { return i !== index; })
                .map(function (d) { return { designation: d.path, name: d.name }; }));
            return;
        }
        if (pointed.length) {
            WamaApp.clearDesignation(input);          // la désignation affichée est la seule entrée
            renderFiles(card, pane);
            input.dispatchEvent(new Event('change', { bubbles: true }));
            return;
        }
        try {
            var dt = new DataTransfer();
            Array.prototype.forEach.call(input.files, function (f, i) { if (i !== index) dt.items.add(f); });
            input.files = dt.files;
        } catch (e) { return; }
        renderFiles(card, pane);
        input.dispatchEvent(new Event('change', { bubbles: true }));
    }

    function wirePane(card, pane) {
        var input = inputOf(pane);

        // Onglet → pane
        // (câblé au niveau card, voir wire)

        // Tuile IMPORT : c'est la dropzone — et cette brique NE la câble PAS. Sur une card
        // « crée », `WamaImport` s'y lie par ses ids (clic + drop + dossier) ; sur une card
        // « attache », c'est le JS de l'app (imager : routeFile ; avatarizer : handleAudioFile)
        // qui écoute sa zone, exactement comme en v3. Un second écouteur ici doublerait le
        // geste. La v4 change la PRÉSENTATION des modalités, jamais qui les traite.

        // Tuile MÉDIATHÈQUE — filtrée PAR PORT (exigence 5 du §11.8) : le filtre vient du
        // port, plus de la card. L'asset est DÉSIGNÉ par la voie d'import du port (même geste
        // que la tuile v3, `WamaApp.pickFromLibrary`, 2026-09-28) — pointé, jamais re-téléversé.
        // `prefer` = l'ONGLET d'ouverture que l'app déclare pour ce port (`library_natures` du
        // domaine : l'image de l'avatarizer s'ouvre sur « avatar », 2026-09-29).
        var lib = pane.querySelector('[data-mod-library-btn]');
        var own = pane.querySelector('[data-port-import-self]');
        if (lib && input) {
            lib.addEventListener('click', function () {
                if (global.WamaApp && WamaApp.pickFromLibrary) {
                    WamaApp.pickFromLibrary({ type: pane.dataset.portLibrary || 'all',
                                              prefer: pane.dataset.portLibraryPrefer || undefined,
                                              designate: !!own,
                                              fileInputId: input.id });
                }
            });
        }

        // Tuile IMPORT d'un port SANS voie d'import (`data-port-import-self` : port de travail
        // secondaire, port de référence) — celle-là, personne d'autre ne la câble : clic =
        // sélecteur, dépôt = fichier(s) posé(s) dans l'input du port. Le `change` fait le reste.
        if (own && input && own.dataset.slotsImportBound !== '1') {
            own.dataset.slotsImportBound = '1';
            own.addEventListener('click', function (e) {
                if (e.target && e.target.closest && e.target.closest('a, input')) return;
                input.click();
            });
            own.addEventListener('dragover', function (e) {
                e.preventDefault();
                own.classList.add('dragover', 'drag-over');
            });
            own.addEventListener('dragleave', function () { own.classList.remove('dragover', 'drag-over'); });
            own.addEventListener('drop', function (e) {
                e.preventDefault();
                own.classList.remove('dragover', 'drag-over');
                var files = (e.dataTransfer && e.dataTransfer.files) ? Array.prototype.slice.call(e.dataTransfer.files) : [];
                // Le DÉPÔT ne passe pas par le filtre du sélecteur (`accept`) : on refuse ici avec
                // la règle de la voie d'import (`WamaImport.accepts`, 2026-09-29) — un `.txt` posé
                // sur une mélodie de référence y serait entré, et serait parti comme audio.
                var check = global.WamaImport && WamaImport.accepts;
                var kept = check ? files.filter(function (f) { return check(input, f); }) : files;
                if (kept.length < files.length) {
                    var tabEl = card.querySelector('[data-port-tab="' + pane.dataset.portPane + '"]');
                    var label = tabEl ? tabEl.textContent.trim().replace(/\s+/g, ' ') : 'ce port';
                    toast('Non accepté par « ' + label + ' » : '
                          + files.filter(function (f) { return kept.indexOf(f) < 0; })
                                 .map(function (f) { return f.name; }).join(', '));
                }
                if (kept.length && global.WamaApp && WamaApp.injectFiles) WamaApp.injectFiles(input, kept);
            });
        }

        // Les fichiers arrivent par l'input, quelle que soit la modalité : un seul point
        // d'écoute → la face FICHIERS.
        if (input) {
            input.addEventListener('change', function () { renderFiles(card, pane); });
        }
        var oneCard = pane.querySelector('[data-one-card]');
        if (oneCard) oneCard.addEventListener('change', function () { renderFiles(card, pane); });
        var back = pane.querySelector('[data-files-back]');
        if (back) back.addEventListener('click', function () {
            releaseFiles(pane);
            showFace(pane, 'mods');
            if (pane._wamaHeld) backToFiles(card, pane);
        });
    }

    /** Une card qui a déjà ses fichiers : les tuiles d'import montrent aussi le chemin du retour. */
    function backToFiles(card, pane) {
        var face = pane.querySelector('[data-port-face="mods"]');
        if (face.querySelector('[data-files-return]')) return;
        var button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn btn-link btn-sm p-0 align-self-start';
        button.dataset.filesReturn = '';
        button.textContent = pane._wamaHeld.several ? '‹ Fichiers de la card' : '‹ Garder « ' + (pane._wamaHeld.files[0] || {}).name + ' »';
        button.addEventListener('click', function () { button.remove(); keepHeld(card, pane); });
        face.appendChild(button);
    }

    /** Montre l'onglet `id` et son pane. */
    function activate(card, id) {
        card.querySelectorAll('[data-port-tab]').forEach(function (t) {
            t.classList.toggle('is-active', t.dataset.portTab === id);
        });
        card.querySelectorAll('[data-port-pane]').forEach(function (p) {
            p.classList.toggle('is-active', p.dataset.portPane === id);
        });
    }

    function toast(msg) {
        if (global.WamaApp && WamaApp.toast) WamaApp.toast(msg, 'error'); else alert(msg);
    }

    /** Pane LOT (2026-09-29) — pas un port : il n'a pas d'input de port, il remet le fichier à
     *  la brique de lot de la card (`WamaBatchImport`, retrouvée par la base d'ids de sa barre),
     *  en intention DÉCLARÉE. Et il bascule dessus quand la barre s'ouvre, quelle que soit la
     *  voie qui a apporté le lot (dépôt sur le port de travail, texte collé). */
    function wireLot(card, pane) {
        var base = pane.dataset.lotBase || 'batch';
        var input = pane.querySelector('[data-lot-input]');
        var tile = pane.querySelector('[data-lot-import]');
        var tab = card.querySelector('[data-port-tab="lot"] [data-port-count]');

        function take(file) {
            var batch = global.WamaBatchImport && WamaBatchImport.instances
                && WamaBatchImport.instances[base];
            if (!batch || !batch.previewFile) {
                toast("L'import de lot n'est pas branché sur cette page.");
                return;
            }
            batch.previewFile(file);
        }

        if (tile && input) {
            tile.addEventListener('click', function (e) {
                if (e.target && e.target.closest && e.target.closest('a, input')) return;
                input.click();
            });
            tile.addEventListener('dragover', function (e) {
                e.preventDefault();
                tile.classList.add('dragover', 'drag-over');
            });
            tile.addEventListener('dragleave', function () { tile.classList.remove('dragover', 'drag-over'); });
            tile.addEventListener('drop', function (e) {
                e.preventDefault();
                e.stopPropagation();       // le lot n'est pas un fichier de travail
                tile.classList.remove('dragover', 'drag-over');
                var files = (e.dataTransfer && e.dataTransfer.files) || [];
                // La barre de lot ne tient QU'UN fichier : le dire plutôt qu'ignorer en silence
                // les suivants (la portée `each` de la v3 n'en gardait déjà que le dernier).
                if (files.length > 1) toast('Un lot à la fois : seul « ' + files[0].name + ' » est pris.');
                if (files.length) take(files[0]);
            });
            input.addEventListener('change', function () {
                if (input.files && input.files.length) take(input.files[0]);
                input.value = '';          // re-choisir le même fichier doit re-déclencher
            });
        }

        card.addEventListener('wama:batch-shown', function (e) {
            if (!e.detail || e.detail.base !== base) return;
            activate(card, 'lot');
            var list = pane.querySelector('[data-files-list]');
            var title = pane.querySelector('[data-files-title]');
            if (title) title.textContent = e.detail.name || 'lot';
            if (list) {
                list.textContent = '';
                var chip = document.createElement('span');
                chip.className = 'wama-file-chip';
                chip.textContent = e.detail.count + ' élément(s) reconnu(s)';
                list.appendChild(chip);
            }
            if (tab) tab.textContent = '· ' + e.detail.count;
            showFace(pane, 'files');
        });
        card.addEventListener('wama:batch-hidden', function (e) {
            if (!e.detail || e.detail.base !== base) return;
            if (tab) tab.textContent = '';
            showFace(pane, 'mods');
        });
        var back = pane.querySelector('[data-files-back]');
        if (back) back.addEventListener('click', function () { showFace(pane, 'mods'); });
    }

    /** URL du port principal d'une card qui CRÉE (2026-11-23) — l'URL est un lot d'UNE ligne,
     *  remis à la brique de lot de CETTE card (`data-url-lot`, la base d'ids de sa barre), comme le
     *  pane Lot : même parseur, même `batch_create`, qui range l'adresse dans la source que le
     *  modèle déclare (`WAMA_INGEST`). `WamaApp.initUrlImport` porte champ, bouton, Entrée,
     *  spinner, vidage et erreurs. Six apps et le générateur écrivaient ce câblage chacun. */
    function wireUrl(card) {
        var app = global.WamaApp;
        if (!app || !app.initUrlImport) return;
        card.querySelectorAll('[data-url-lot]').forEach(function (btn) {
            if (!btn.id || !btn.dataset.urlInput) return;
            var base = btn.dataset.urlLot || 'batch';
            app.initUrlImport({
                inputId: btn.dataset.urlInput,
                buttonId: btn.id,
                onEmpty: function () { if (app.toast) app.toast('Veuillez entrer une URL.', 'warning'); },
                onSubmit: function (url) {
                    var lots = global.WamaBatchImport && global.WamaBatchImport.instances;
                    var batch = lots && lots[base];
                    if (!batch || !batch.ingestText) throw new Error("L'import de lot n'est pas branché sur cette page.");
                    return batch.ingestText(url + '\n', 'url.txt');
                },
            });
        });
    }

    /** Le port `id` de la card est-il REMPLI ? Un port fichier : un fichier joint ou désigné, ou
     *  l'URL que son onglet poste à l'ajout (`[data-port-url]`) ; la consigne : du texte. `null` :
     *  le port n'est pas rendu sur cette card (domaine restreint, porté par un réglage).
     *  Un CONTENU texte (`work_text`, 2026-11-26) a les deux : la saisie ET son onglet de fichiers —
     *  l'un OU l'autre le remplit. */
    function portFilled(card, id) {
        var live = card.querySelector('[data-port-pane="' + id + '"][data-port-kind="live"]');
        if (live) return !!live._wamaLive;
        var prompt = card.querySelector('[data-port-prompt="' + id + '"]');
        if (prompt && (prompt.value || '').trim()) return true;
        var pane = card.querySelector('[data-port-pane="' + id + '"][data-port-kind="file"]');
        if (!pane) return prompt ? false : null;
        var input = inputOf(pane);
        var held = (global.WamaApp && WamaApp.inputEntries) ? WamaApp.inputEntries(input)
            : ((input && input.files) ? Array.prototype.slice.call(input.files) : []);
        if (held.length) return true;
        var url = pane.querySelector('[data-port-url]');
        return !!(url && (url.value || '').trim());
    }

    function portLabel(card, id) {
        if (card.querySelector('[data-port-prompt="' + id + '"]')) return 'le texte saisi';
        var tab = card.querySelector('[data-port-tab="' + id + '"]');
        return tab ? (tab.getAttribute('title') || id).split(' — ')[0] : id;
    }

    /** LE GESTE EXPLICITE (2026-11-25, décision de Fabien) : « Ajouter à la file » et « Lancer »
     *  s'activent quand l'obligation des ports est remplie — `data-wama-needs`, l'obligation que
     *  la forme d'entrée déduit des ports (`app_registry.entry_form`), un groupe par exigence, dont
     *  au moins un port doit être rempli. Un groupe qu'aucun port rendu ne porte ne se juge pas ici
     *  (le serveur dira). Jugé pour TOUTE card, qui que ce soit qui câble l'envoi (2026-12-25 : les
     *  cards dont la page câble le sien — composer, imager, synthesizer — gardaient leurs boutons
     *  actifs sans rien de fourni). Une page qui a une raison de plus la DIT (`hold`). */
    function checkReady(card) {
        var add = card.querySelector('[data-entry-add]');
        if (!add) return true;
        var missing = unmetNeeds(card).map(function (group) {
            return group.map(function (id) { return portLabel(card, id); }).join(' ou ');
        });
        var why = missing.length ? 'À fournir : ' + missing.join(' ; ') : (card._wamaHold || '');
        var ready = !why;
        card.querySelectorAll('[data-entry-add], [data-entry-launch]').forEach(function (b) {
            b.disabled = !ready;
            if (why) b.setAttribute('data-entry-why', why); else b.removeAttribute('data-entry-why');
            b.title = why || (b.hasAttribute('data-entry-launch') ? 'Ajouter à la file et lancer tout de suite' : '');
        });
        return ready;
    }

    /** Les exigences de la card qu'aucun port rempli ne satisfait encore — un groupe d'ids rendus
     *  par exigence de `data-wama-needs` (`app_registry.entry_form`) ; un groupe qu'aucun port
     *  rendu ne porte ne se juge pas ici. Lu par `checkReady`. */
    function unmetNeeds(card) {
        var needs = [];
        try { needs = JSON.parse(card.getAttribute('data-wama-needs') || '[]'); } catch (e) { needs = []; }
        var unmet = [];
        needs.forEach(function (group) {
            var states = group.map(function (id) { return portFilled(card, id); });
            if (states.every(function (s) { return s === null; })) return;
            if (states.some(function (s) { return s === true; })) return;
            unmet.push(group.filter(function (id, i) { return states[i] !== null; }));
        });
        return unmet;
    }

    /** Une raison PROPRE À LA PAGE de retenir la card d'entrée qui porte `node` (l'appariement de
     *  l'imager : le modèle choisi attend une image) — `''` la lève. Elle s'ajoute à l'obligation des
     *  ports, elle ne la remplace pas. */
    function hold(node, reason) {
        var card = node && node.closest ? node.closest('[data-wama-ports]') : null;
        if (!card) return;
        card._wamaHold = reason || '';
        checkReady(card);
    }

    /** La card redit ce qu'elle tient (chips, compteurs) et l'état de ses boutons — après un ajout,
     *  quand la brique de l'envoi a vidé ses ports sans `change` (`WamaApp.addToQueue`). */
    function refresh(node) {
        var card = node && node.closest ? node.closest('[data-wama-ports]') : node;
        if (!card || !card.querySelectorAll) return;
        card.querySelectorAll('[data-port-pane][data-port-kind="file"]').forEach(function (p) { renderFiles(card, p); });
        checkReady(card);
    }

    /** UN DOCUMENT DÉPOSÉ SUR LA CELLULE DE SAISIE (2026-12-15, décision de Fabien : « un prompt
     *  devient un fichier partout sauf si c'est une consigne ») — le geste commun de toute card,
     *  qui remplace celui que l'avatarizer câblait seul (`avatarizer:extract_text`, R300).
     *  - Le port de la cellule se VERSE (son onglet de fichiers existe : un contenu `work_text` que
     *    l'app lit en document — `app_registry.typed_only`) → le document y entre TEL QUEL, par
     *    l'input du port, à la règle de la voie d'import (`WamaImport.accepts`).
     *  - Sinon (une CONSIGNE, ou un contenu que l'app ne prend qu'en saisie) → son TEXTE remplit la
     *    cellule, lu par le lecteur commun (`common:document_text`, `document_text.read_text`).
     *  Jamais un lot : un fichier de lot entre par l'onglet « Fichier de lot ». Un dépôt interne
     *  (gestionnaire de fichiers : aucun fichier dans `dataTransfer`) passe aux briques globales. */
    var DOCUMENT_TEXT_URL = '/common/api/document-text/';

    function pourDocument(card, field, file) {
        var id = field.getAttribute('data-port-prompt');
        var pane = card.querySelector('[data-port-pane="' + id + '"][data-port-kind="file"]');
        var input = pane ? inputOf(pane) : null;
        if (input) {
            if (global.WamaImport && WamaImport.accepts && !WamaImport.accepts(input, file)) {
                var tab = card.querySelector('[data-port-tab="' + id + '"]');
                toast('Non accepté par « ' + (tab ? (tab.getAttribute('title') || id).split(' — ')[0] : id)
                      + ' » : ' + file.name);
                return Promise.resolve(false);
            }
            if (global.WamaApp && WamaApp.injectFiles) WamaApp.injectFiles(input, [file]);
            activate(card, id);
            return Promise.resolve(true);
        }
        var body = new FormData();
        body.append('file', file);
        var app = global.WamaApp || {};
        var token = app.csrfToken ? app.csrfToken() : '';
        return fetch(DOCUMENT_TEXT_URL, { method: 'POST', body: body, credentials: 'same-origin',
                                          headers: { 'X-CSRFToken': token } })
            .then(function (r) {
                return r.json().catch(function () { return {}; })
                    .then(function (d) { return { ok: r.ok, data: d || {} }; });
            })
            .then(function (res) {
                if (!res.ok || res.data.error) {
                    toast('Texte du document : ' + (res.data.error || 'lecture impossible'));
                    return false;
                }
                field.value = String(res.data.text || '').trim();
                field.dispatchEvent(new Event('input', { bubbles: true }));
                return true;
            })
            .catch(function () { toast('Texte du document : erreur réseau'); return false; });
    }

    function wireDocumentDrop(card, field) {
        field.addEventListener('dragover', function (e) {
            if (e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], 'Files') >= 0) {
                e.preventDefault();
            }
        });
        field.addEventListener('drop', function (e) {
            var files = (e.dataTransfer && e.dataTransfer.files) ? Array.prototype.slice.call(e.dataTransfer.files) : [];
            if (!files.length) return;
            e.preventDefault();
            e.stopPropagation();
            if (files.length > 1) toast('Un seul document à la fois sur cette cellule : « ' + files[0].name + ' » est pris.');
            pourDocument(card, field, files[0]);
        });
    }

    function wire(card) {
        if (card.dataset.slotsWired === '1') return;
        card.dataset.slotsWired = '1';
        wireUrl(card);
        card.querySelectorAll('[data-port-prompt], [data-port-url]').forEach(function (field) {
            field.addEventListener('input', function () { checkReady(card); });
        });
        card.querySelectorAll('textarea[data-port-prompt]').forEach(function (field) {
            wireDocumentDrop(card, field);
        });
        wireResultCopy(card);
        card.querySelectorAll('[data-port-tab]').forEach(function (tab) {
            tab.addEventListener('click', function (e) {
                e.stopPropagation();   // ne pas replier la card
                activate(card, tab.dataset.portTab);
            });
        });
        card.querySelectorAll('[data-port-pane]').forEach(function (p) {
            if (p.dataset.portKind === 'file') wirePane(card, p);
            else if (p.dataset.portKind === 'lot') wireLot(card, p);
        });
        checkReady(card);
    }

    function boot() { document.querySelectorAll('[data-wama-ports]').forEach(wire); }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
    else boot();

    // `wire(card)` (2026-10-20) : une card RENDUE APRÈS le chargement — la card d'entrée de l'app
    // qu'une card du Studio alimente, dans sa modale — se câble comme celles de la page
    // (la garde `data-slots-wired` empêche un second câblage).
    global.WamaInputSlots = { panes: panes, inputOf: inputOf, renderFiles: renderFiles, releaseFiles: releaseFiles, showFace: showFace, activate: activate,
                              filePorts: filePorts, wire: wire, restrict: restrict,
                              refresh: refresh, checkReady: checkReady, hold: hold,
                              holdLive: holdLive, heldLive: heldLive, wantsOneCard: wantsOneCard, goTogether: goTogether,
                              resultZone: resultZone, wakeResult: wakeResult };
})(window);
