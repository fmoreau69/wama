/**
 * Brique `item_settings` — des RÉGLAGES de l'élément, sur la page (2026-10-21, décision de
 * Fabien : la correction du transcriber devenue surface — `ROUTE §F3b`, étape 2).
 *
 * Universelle : elle rend, par le moteur COMMUN des réglages (`WamaParams.render`, contexte
 * `surface`), les champs que l'emplacement nomme (`options.fields`) parmi ceux que la surface
 * déclare (`Surface.settings`), et les écrit par la route commune des réglages de l'app
 * (`ctx.saveSettings` → `update_settings`) après une courte pause de frappe — la même route que
 * la modale ⚙ : un réglage écrit ici se relit partout. Le titre et la date du document du
 * transcriber ; demain les paroles du composer, que sa surface ne savait pas éditer.
 * `options.facts` : le nom d'une valeur de contexte `[[icône, texte], …]` montrée en lecture seule.
 *
 * LA ZONE DE L'IMAGE (2026-12-06, `Param.image_axis`) : les plages qui bornent la place dans l'image
 * se disent aux autres briques par le bus (`zone` `{zone, axes, editable}`, à chaque mouvement d'une
 * poignée, et redite sur `zone-request`), et une zone TRACÉE sur l'image (`zone-set`
 * `{x: [début, fin], y: [début, fin]}`, en FRACTIONS de l'image) s'y pose comme si l'on avait bougé
 * les poignées (`WamaParams.placeInterval`) — l'image montrée retenue, l'enregistrement commun.
 *
 * LES RÉGLAGES DANS LE TEMPS (2026-12-06, `ROUTE §10.7.15` ②) : un chronomètre par réglage qui peut
 * varier, le champ qui suit la courbe, la ligne de temps commune de ses images clés — `keyframes`.
 * Et pendant la lecture (2026-12-07, ③), une passe s'ENREGISTRE dans les modes communs Touch, Latch,
 * Write (`WamaWriteModes`) : les valeurs du champ lues, rangées par le geste `write`.
 */
(function (global) {
    'use strict';

    var SAVE_AFTER_MS = 700;           // la pause de l'enregistrement de l'avant-propos de l'éditeur

    function esc(t) {
        var d = document.createElement('div'); d.textContent = t == null ? '' : t;
        return d.innerHTML;
    }

    function el(tag, cls, attrs) {
        var e = document.createElement(tag);
        if (cls) e.className = cls;
        Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
        return e;
    }

    var POST_AFTER_MS = 450;           // la pause avant de poser l'image clé d'une valeur tapée
    var HANDS_OFF_MS = 1500;           // un champ qu'on règle ne suit pas la courbe pendant ce temps

    /** LES RÉGLAGES DANS LE TEMPS, sur la page d'édition (2026-12-06, `ROUTE §10.7.15` ②). Pour
     *  chaque réglage montré qui peut varier sur cette card (ce que dit la route des pistes de
     *  réglage, `ctx.config.setting_tracks_url`), un CHRONOMÈTRE ⏱ — le geste des logiciels de
     *  montage : l'allumer pose une image clé à l'instant montré avec la valeur du champ ; l'éteindre
     *  retire la piste (le réglage reprend sa valeur de la card). Un réglage qui varie : le champ
     *  SUIT sa courbe pendant la lecture, et une valeur qu'on y règle devient l'image clé de l'instant
     *  montré (posée, ou changée s'il y en a déjà une). Ses images clés se voient et se reprennent
     *  sur la LIGNE DE TEMPS commune (`wama-timeline.js`), dessous — la même que la zone temporelle
     *  de l'aperçu, ses gestes posés par la même route (`common:api_marks_edit`). Rend `{names()}` :
     *  les réglages qui varient, que l'enregistrement de la card n'écrit pas ; null sans rien à
     *  faire varier. */
    function keyframes(body, form, schema, ctx, imageTime, said) {
        var url = ctx.config && ctx.config.setting_tracks_url;
        var Timeline = global.WamaTimeline, Tracks = global.WamaSettingTrack, App = global.WamaApp || {};
        var axis = url && Timeline && Tracks && ctx.axis ? ctx.axis() : null;
        if (!axis) return null;
        var shown = {};
        schema.forEach(function (p) { shown[p.name] = true; });
        var lanes = [], tracks = {}, editUrl = '', timeline = null, handsOff = {}, postTimer = {};
        var lines = {};                // réglage → SA file de gestes : un second attend la fin du premier (`typed`)
        function inLine(name, send) { return (lines[name] = lines[name] || App.sendLine())(send); }
        var section = el('div', 'wama-brick-keyframes mt-2', { 'data-keyframes': '' });
        // Le volet est étroit : le titre ne se coupe pas, les outils passent à la ligne (vu au
        // navigateur le 2026-12-07 : « Dans le temps » sur trois lignes, les outils hors du volet).
        var head = el('div', 'd-flex flex-wrap align-items-center gap-2 small text-body-secondary mb-1');
        var tools = el('div', 'wama-timeline-tools d-flex flex-wrap align-items-center gap-1 ms-auto');
        head.appendChild(el('span', 'text-nowrap')).innerHTML = '<i class="fas fa-stopwatch"></i> Dans le temps';
        // ENREGISTRER pendant la lecture (2026-12-07, marche 3) : les modes COMMUNS (`WamaWriteModes`,
        // ceux de l'écriture d'un texte à la lecture). On touche la commande en tenant le champ.
        var WriteModes = global.WamaWriteModes, modeSel = null, recBadge = null;
        if (WriteModes) {
            modeSel = WriteModes.select({
                hints: { touch: ' (tenir le réglage)', latch: ' (dès qu’on le touche)', write: ' (toute la lecture)' },
                title: 'Enregistrer pendant la lecture — Touch : tant qu’on tient le réglage ; Latch : dès qu’on '
                       + 'le touche, jusqu’à l’arrêt ; Write : les réglages qui varient, toute la lecture (un autre '
                       + 'les rejoint quand on le touche). La valeur tenue remplace la courbe dans la plage jouée.',
            });
            modeSel.className = 'form-select form-select-sm w-auto py-0';
            modeSel.setAttribute('data-keyframes-mode', '');
            recBadge = WriteModes.badge('Enregistrement : la valeur tenue remplace la courbe dans la plage jouée');
            recBadge.setAttribute('data-keyframes-rec', '');
            head.appendChild(modeSel);
            head.appendChild(recBadge);
        }
        head.appendChild(tools);
        var view = el('div');
        section.appendChild(head); section.appendChild(view);
        section.hidden = true;
        body.appendChild(section);

        function keysOf(name) { return tracks[name] || []; }
        /** La vitesse de LECTURE commune (2026-12-07) n'a pas de champ dans le formulaire : sa piste se
         *  montre et se modifie sur la ligne de temps, et c'est l'AXE qui la suit, par le PILOTE commun
         *  (`WamaTimeZone.speedDriver`, 2026-12-10 : le mode de la piste, la consigne du transport). */
        var TimeZone = global.WamaTimeZone || {};
        function playback(lane) { return !!(lane && lane.setting && lane.setting.honoured === TimeZone.PLAYBACK); }
        var speed = null;
        function applySpeed() {
            if (!axis.setSpeedTrack || !TimeZone.speedDriver) return;
            if (!speed) speed = TimeZone.speedDriver({ axis: axis, owner: 'item-settings', act: function (key, body) {
                return editUrl ? act(key, body) : false;
            } });
            speed.update(TimeZone.speedLaneOf(lanes), TimeZone.speedKeysOf(lanes));
        }
        function laneOf(name) { return lanes.filter(function (l) { return l.setting.name === name; })[0]; }
        function names() {
            var out = {};
            lanes.forEach(function (l) { if (keysOf(l.setting.name).length) out[l.setting.name] = true; });
            return out;
        }
        /** Les lignes de la ligne de temps : un réglage montré qui varie, ses images clés en marques. */
        function rows() {
            return lanes.filter(function (l) {
                return (shown[l.setting.name] || playback(l)) && keysOf(l.setting.name).length;
            })
                .map(function (l) {
                    var keys = keysOf(l.setting.name);
                    return { key: l.key, label: l.label, kind: l.kind, color_by: l.color_by, scale: l.scale, shade_by: l.shade_by,
                             steps: l.steps, entries: keys.map(function (m, i) { return { rank: i, mark: m }; }),
                             gestures: editUrl && l.editable ? (l.gestures || []) : [], edits: l.edits,
                             setting: l.setting, total: keys.length, edited: 0, until: null, note: '' };
                });
        }
        function now() {
            var t = imageTime();
            return Math.round((t != null ? t : axis.time() || 0) * 1000) / 1000;
        }
        function load() {
            return fetch(url, { credentials: 'same-origin' }).then(App.jsonOrExplain).then(function (res) {
                var before = names();
                lanes = res.lanes || []; tracks = res.tracks || {};
                // Une surface en lecture seule (`ctx.canEdit`, qui dit aussi `read_only`) ne pose rien.
                editUrl = ctx.canEdit ? (res.edit_url || '') : '';
                // Un réglage qui ne varie plus (sa piste retirée, d'ici ou de l'aperçu) reprend sa
                // valeur de la card dans son champ.
                var after = names(), back = {};
                Object.keys(before).forEach(function (name) {
                    if (!after[name] && laneOf(name)) back[name] = laneOf(name).setting.base;
                });
                if (Object.keys(back).length) { global.WamaParams.apply(form, back); followed = ''; }
                lanes.forEach(function (l) { recorderOf(l.setting.name); });
                applySpeed();
                render();
            }).catch(function (err) {
                // La route a dit son refus (`jsonOrExplain`) : rien ne varie ici, et la page le dit.
                if (App.toast) App.toast((err && err.message) || 'Pistes des réglages illisibles', 'warning');
            });
        }
        /** Pose un geste sur la piste `key` (`body` : celui de la ligne de temps ou du champ), puis
         *  relit les pistes. Promesse de vrai, faux si refusé (le refus est dit). */
        function act(key, body) {
            if (!editUrl || !App.postSettings) return Promise.resolve(false);
            // Le LIEU du geste (`ctx.place` : la page d'édition) ; l'aperçu ne le dit pas.
            return App.postSettings(editUrl, JSON.stringify(Object.assign({ track: key, place: ctx.place }, body)))
                .then(function (done) {
                    if (!done) return false;
                    // Un geste de plus dans l'historique de la card : la page recompte ses ↶ ↷.
                    if (ctx.emit) ctx.emit('gesture');
                    return load().then(function () { return true; });
                });
        }
        // Un pas de l'historique de la card a touché une piste de réglage : ses images clés se relisent.
        if (ctx.on) ctx.on('history', function (said) {
            if (((said && said.targets) || []).some(function (t) { return String(t).indexOf('setting:') === 0; })
                || (said && said.settings)) load();     // la valeur de la card, celle qu'on lit sous la courbe
        });
        // ── ENREGISTRER pendant la lecture (marche 3) ───────────────────────────────────────────
        // Une passe par réglage (`WamaWriteModes.writer`) : armée, elle LIT la valeur du champ à
        // chaque changement ; refermée, elle part en un geste `record` (la plage et ce qui a été lu),
        // que le serveur range dans la piste (`setting_tracks.write_pass`). Le champ d'un réglage dont
        // la passe est armée ne suit plus la courbe : c'est lui qu'on écrit.
        var writers = {}, samples = {}, passed = {}, origins = {}, mode = '';
        // Une passe trop brève pour une plage (un clic) se range comme une valeur réglée à cet
        // instant ; une passe longue part en tranches (comme l'écriture d'un texte, `WRITE_SLICE`).
        var MIN_PASS_S = 0.1, SLICE_S = 30, SLICE_SAMPLES = 2000;
        function armed(name) { return !!(writers[name] && writers[name].armedAt() != null); }
        function sample(name) {
            var list = samples[name];
            if (!list) return;
            var value = global.WamaParams.read(form)[name], last = list[list.length - 1];
            if (last && JSON.stringify(last[1]) === JSON.stringify(value)) return;
            list.push([now(), value]);
        }
        function showRec() {
            var any = Object.keys(writers).some(armed);
            if (recBadge) recBadge.classList.toggle('d-none', !any);
            var bands = Object.keys(writers).filter(armed).map(function (name) {
                return { start: writers[name].armedAt(), end: null, color: WriteModes.BAND };
            });
            if (ctx.emit) ctx.emit('bands', { key: 'item_settings', bands: bands });
        }
        function recorderOf(name) {
            if (!WriteModes || writers[name]) return writers[name];
            writers[name] = WriteModes.writer({
                axis: axis, now: now,   // la passe et ses valeurs à la même horloge
                // L'origine se FIGE à l'armement : le mode de CETTE passe (Latch pour un réglage
                // fixe touché pendant Write), même si l'on change de mode avant qu'elle se referme.
                onArm: function () {
                    samples[name] = []; passed[name] = true; origins[name] = writers[name].mode();
                    sample(name); showRec();
                },
                onDisarm: function (start, end) {
                    var read = samples[name] || [], origin = origins[name];
                    samples[name] = null;
                    showRec();
                    var lane = laneOf(name);
                    if (!lane || !editUrl || !origin) { delete passed[name]; return; }
                    var last = read.length ? read[read.length - 1][1] : undefined;
                    // Un geste à la fois par réglage (la file de `typed`) : la passe se range sur la
                    // piste relue après le geste précédent. Ce qu'elle a lu cesse d'être exclu de la
                    // card une fois le geste rangé ou refusé (le refus est dit).
                    inLine(name, function () {
                        if (end - start >= MIN_PASS_S) {
                            return act(lane.key, { gesture: 'write', start: start, end: end,
                                                   set: { origin: origin, samples: read } });
                        }
                        // Trop brève : une valeur réglée à cet instant, comme hors lecture — sur un
                        // réglage qui varie seulement, et si elle a changé (l'autre va à la card).
                        var at = Tracks.valueAt(keysOf(name), start, lane.setting.base);
                        if (!names()[name] || last === undefined || JSON.stringify(last) === JSON.stringify(at)) {
                            return false;
                        }
                        return place(name, start, last);
                    }).catch(function () { return false; }).then(function () { delete passed[name]; });
                },
            });
            return writers[name];
        }
        /** Le mode de chaque passe : Write n'écrit que les réglages qui VARIENT (chronomètre allumé),
         *  un autre la rejoint quand on le touche (Latch) — sans quoi Write aplatirait d'un coup tous
         *  les réglages de la page. */
        function setModes() {
            var varying = names();
            Object.keys(writers).forEach(function (name) {
                var wanted = !editUrl || !shown[name] ? '' : (mode === 'write' && !varying[name] ? 'latch' : mode);
                // Une passe Write ARMÉE n'est pas refermée parce que sa piste a changé sous elle (une
                // relecture) — seulement par le choix d'un autre mode.
                if (armed(name) && mode === 'write' && wanted === 'latch') return;
                writers[name].setMode(wanted);
            });
        }
        if (modeSel) modeSel.addEventListener('change', function () {
            mode = modeSel.value;
            setModes();
            modeSel.blur();
        });
        /** Le réglage dont la commande est TOUCHÉE (le pointeur ou une touche sur son champ). */
        function rowName(target) {
            var row = target && target.closest ? target.closest('[data-param-row]') : null;
            return row && target.closest('input, select, textarea') ? row.getAttribute('data-param-row') : '';
        }
        /** Une commande qu'on TIENT (un curseur, un nombre, un texte) ; un choix (case, liste) se
         *  touche par son changement, le temps d'un instant. */
        function continuous(target) {
            var tag = (target && target.tagName || '').toLowerCase(), type = (target && target.type || '').toLowerCase();
            return tag === 'textarea' || (tag === 'input' && ['checkbox', 'radio', 'button', 'submit', 'file']
                .indexOf(type) < 0);
        }
        /** Les touches qui ne changent aucune valeur (aller d'un champ à l'autre, sortir). */
        var IDLE_KEYS = ['Tab', 'Shift', 'Control', 'Alt', 'Meta', 'Escape', 'CapsLock', 'Enter', 'ContextMenu'];
        var held = {};
        function touch(name) {
            if (!name || !writers[name]) return;
            held[name] = true;
            writers[name].touch();
        }
        function release() {
            Object.keys(held).forEach(function (name) { if (writers[name]) writers[name].release(); });
            held = {};
        }
        form.addEventListener('pointerdown', function (e) { if (continuous(e.target)) touch(rowName(e.target)); });
        form.addEventListener('keydown', function (e) {
            if (!e.repeat && continuous(e.target) && IDLE_KEYS.indexOf(e.key) < 0) touch(rowName(e.target));
        });
        global.addEventListener('pointerup', release);
        global.addEventListener('pointercancel', release);
        global.addEventListener('keyup', release);
        form.addEventListener('input', function (e) { var name = rowName(e.target); if (armed(name)) sample(name); });
        // Un choix changé pendant une lecture en Latch arme sa passe ; en Touch, l'instant d'un choix
        // est une valeur réglée à cet instant (`typed`), comme hors lecture.
        form.addEventListener('change', function (e) {
            var name = rowName(e.target);
            if (continuous(e.target) || !name || !writers[name] || writers[name].mode() !== 'latch') return;
            writers[name].touch();
            if (armed(name)) sample(name);
        });

        /** Le champ d'un réglage qui varie prend la valeur de sa courbe à l'instant montré. */
        var followed = '';
        function follow() {
            var t = now(), values = {};
            Object.keys(names()).forEach(function (name) {
                if (!shown[name] || (handsOff[name] || 0) > Date.now() || armed(name)) return;
                var lane = laneOf(name);
                // Ce que la glu passe au process (`task_skeleton._setting_base`) : l'entier le plus
                // proche pour un champ entier (`setting.whole`), la valeur de la courbe sinon.
                var v = Tracks.valueAt(keysOf(name), t, lane.setting.base);
                values[name] = lane.setting.whole ? Tracks.rounded(v) : v;
            });
            // Rien de changé depuis le dernier battement : rien à réécrire, ni zone à redire.
            var key = JSON.stringify(values);
            if (key === followed || key === '{}') { followed = key; return; }
            followed = key;
            global.WamaParams.apply(form, values);
            if (said) said();
        }
        function stopwatch(lane) {
            var name = lane.setting.name;
            var row = form.querySelector('[data-param-row="' + name + '"]');
            if (!row) return;
            var b = row.querySelector('[data-keyframe-toggle]');
            if (!b) {
                b = el('button', 'btn btn-sm btn-link p-0 ms-1 wama-keyframe-toggle',
                       { type: 'button', 'data-keyframe-toggle': name });
                b.innerHTML = '<i class="fas fa-stopwatch"></i>';
                var label = row.querySelector('label') || row;
                label.appendChild(b);
                b.addEventListener('click', function (e) {
                    e.preventDefault();
                    if (!editUrl) return;
                    if (keysOf(name).length) {
                        var ask = App.ask ? App.ask({ text: 'Ne plus faire varier « ' + lane.label + ' » ? Ses images '
                                                     + 'clés sont retirées, le réglage reprend sa valeur de l’élément.',
                                                     okLabel: 'Retirer' }) : Promise.resolve({ ok: true });
                        ask.then(function (r) {
                            if (!r.ok) return;
                            // Une passe en cours sur ce réglage n'a plus de piste où se ranger : elle
                            // s'abandonne, et Write ne le reprend pas (il ne varie plus).
                            if (writers[name]) {
                                writers[name].cancel(); samples[name] = null; delete passed[name];
                                if (mode === 'write') writers[name].setMode('latch');
                                showRec();
                            }
                            act(lane.key, { gesture: 'reset' });
                        });
                    } else {
                        act(lane.key, { gesture: 'add', time: now(),
                                        set: { value: global.WamaParams.read(form)[name] } });
                    }
                });
            }
            var on = keysOf(name).length > 0;
            b.classList.toggle('text-warning', on);
            b.classList.toggle('text-body-secondary', !on);
            b.disabled = !editUrl;
            b.setAttribute('aria-pressed', on ? 'true' : 'false');
            b.title = on ? '« ' + lane.label + ' » varie dans le temps (' + keysOf(name).length
                           + ' image(s) clé(s)) — cliquer pour ne plus le faire varier'
                         : 'Faire varier « ' + lane.label + ' » dans le temps : une image clé à l’instant montré';
        }
        function render() {
            lanes.forEach(stopwatch);
            var any = rows().length > 0;
            // Une passe s'enregistre aussi sur un réglage qui ne varie pas encore : le choix du mode
            // se montre dès qu'un réglage PEUT varier et que la card se modifie ici.
            var recordable = !!(modeSel && editUrl && lanes.length);
            if (modeSel) modeSel.hidden = !recordable;
            section.hidden = !any && !recordable;
            setModes();
            if (any && !timeline) {
                timeline = Timeline.mount(view, {
                    axis: axis,
                    options: { wave: false, overview: true, zoom: true, window: 'all', minView: 0.5 },
                    tracks: rows,
                    duration: function () { return axis.duration() || 0; },
                    act: editUrl ? act : null,
                });
                if (timeline.tools) tools.appendChild(timeline.tools);
            }
            if (timeline) timeline.redraw();
            follow();
        }
        /** Une valeur réglée dans le champ d'un réglage qui varie : l'image clé de l'instant montré. */
        function typed(e) {
            var row = e.target && e.target.closest ? e.target.closest('[data-param-row]') : null;
            var name = row ? row.getAttribute('data-param-row') : '';
            // Une passe armée écrit ce réglage : sa valeur est LUE (`sample`), pas posée en image clé —
            // ni le `change` qu'un curseur émet en le lâchant, quand la passe se range (`passed`).
            if (!name || !names()[name] || !editUrl || armed(name) || passed[name]) return;
            handsOff[name] = Date.now() + HANDS_OFF_MS;
            clearTimeout(postTimer[name]);
            postTimer[name] = setTimeout(function () {
                var t = now(), value = global.WamaParams.read(form)[name];
                // Un geste à la fois par réglage : poser ou changer se décide sur la piste RELUE après
                // le précédent — deux « poser » au même instant seraient refusés.
                inLine(name, function () {
                    return place(name, t, value);
                }).catch(function () { return false; });
            }, POST_AFTER_MS);
        }
        /** La valeur `value` à l'instant `t` : l'image clé qui s'y trouve change, sinon une est posée. */
        function place(name, t, value) {
            var lane = laneOf(name);
            if (!lane) return Promise.resolve(false);
            var at = keysOf(name).map(function (k) {
                return Math.abs(Number(k.time) - t) < Timeline.KEY_GAP;
            }).indexOf(true);
            return act(lane.key, at >= 0 ? { gesture: 'label', mark: at, set: { value: value } }
                                         : { gesture: 'add', time: t, set: { value: value } });
        }
        form.addEventListener('input', typed);
        form.addEventListener('change', typed);
        axis.subscribe(function (st) {
            if (st && st.reason !== 'subscribe') follow();
            Object.keys(writers).forEach(function (name) {
                if (!armed(name)) return;
                sample(name);
                // Une passe longue part en tranches : le serveur en refuse une de plus de
                // `setting_tracks.MAX_SAMPLES` valeurs.
                if (now() - writers[name].armedAt() >= SLICE_S || (samples[name] || []).length >= SLICE_SAMPLES) {
                    writers[name].restart();
                }
            });
        });
        load();
        // Ce que l'enregistrement de la card n'écrit pas : les réglages qui varient, et ceux qu'une
        // passe a lus (leur piste arrive par le geste `write`, pas par la valeur de la card).
        return { names: function () { return Object.assign(names(), passed); } };
    }

    function mount(body, ctx, options) {
        options = options || {};
        var wanted = options.fields || [];
        var settings = ctx.settings() || { schema: [], values: {} };
        // Les réglages que la SURFACE déclare sont ceux d'un élément : ce que le schéma réserve à
        // un contexte de saisie (`contexts`, la ⚙ d'une card seule) vaut ici aussi — la
        // déclaration de la surface fait foi (2026-11-29, « ce qu'on floute » de l'anonymizer).
        var schema = (settings.schema || []).filter(function (p) {
            return !wanted.length || wanted.indexOf(p.name) >= 0;
        }).map(function (p) {
            return p.contexts ? Object.assign({}, p, { contexts: null }) : p;
        });
        body.classList.add('wama-brick-settings');
        var form = document.createElement('div');
        form.className = 'wama-params';
        form.setAttribute('data-settings', '');
        body.appendChild(form);
        // L'IMAGE MONTRÉE (2026-12-05, `Param.on_image`) : une plage qui se juge sur une image prend le
        // temps de celle que la page montre quand on la règle — l'axe partagé, s'il porte un média.
        // Le temps du MÉDIA montré (celui que le serveur traduit en image, `i / fps`), pas celui de l'axe :
        // un média suivi peut y être décalé.
        function imageTime() {
            var axis = ctx.axis ? ctx.axis() : null;
            var media = axis ? axis.media() : null;
            var time = media ? Number(media.currentTime) : NaN;
            return isFinite(time) ? time : null;
        }
        global.WamaParams.render(form, schema, { context: 'surface', values: settings.values || {},
                                                 imageTime: imageTime });
        if (!ctx.canEdit) form.querySelectorAll('input, select, textarea').forEach(function (e) { e.disabled = true; });

        var timer = null;
        function save() {
            timer = null;
            if (ctx.stepping && ctx.stepping()) { later(); return; }
            // Un réglage qui VARIE dans le temps ne s'écrit pas sur la card : sa valeur à l'instant
            // montré est une image clé (`keyframes`), la valeur de la card reste celle d'avant la
            // première.
            var read = global.WamaParams.read(form), out = {}, varying = animated ? animated.names() : {};
            schema.forEach(function (p) { if (p.name in read && !varying[p.name]) out[p.name] = read[p.name]; });
            if (Object.keys(out).length) ctx.saveSettings(out);
        }
        function later() { clearTimeout(timer); timer = setTimeout(save, SAVE_AFTER_MS); }
        // Un pas de l'historique a changé des réglages de la card (2026-12-27) : le formulaire les montre — sans
        // cela, le prochain réglage touché ici les renverrait à la valeur défaite.
        if (ctx.on) ctx.on('history', function (said) {
            var values = Object.assign({}, said && said.settings), varying = animated ? animated.names() : {};
            Object.keys(varying).forEach(function (name) { delete values[name]; });
            if (Object.keys(values).length) global.WamaParams.apply(form, values);
        });
        if (ctx.on) ctx.on('flush', function () { if (timer !== null) { clearTimeout(timer); save(); } });
        form.addEventListener('input', later);
        form.addEventListener('change', later);

        // La ZONE : les plages DÉCLARÉES sur un axe de l'image, parmi celles que la brique rend.
        var overlay = global.WamaPreviewOverlay;
        var axes = {}, bounds = {};
        schema.forEach(function (p) {
            if (p.type === 'interval' && (p.image_axis === 'x' || p.image_axis === 'y') && !axes[p.image_axis]) {
                axes[p.image_axis] = p.name;
                bounds[p.image_axis] = [Number(p.min != null ? p.min : 0), Number(p.max != null ? p.max : 100)];
            }
        });
        function sayZone() {
            if (!Object.keys(axes).length || !overlay) return;
            ctx.emit('zone', { zone: overlay.zoneOf(schema, global.WamaParams.read(form)), axes: axes,
                               editable: !!ctx.canEdit });
        }
        if (Object.keys(axes).length) {
            form.addEventListener('input', sayZone);
            form.addEventListener('change', sayZone);
            ctx.on('zone-request', sayZone);
            ctx.on('zone-set', function (z) {
                if (!z || !ctx.canEdit) return;
                Object.keys(axes).forEach(function (axis) {
                    var span = z[axis], b = bounds[axis];
                    if (!span || span.length !== 2) return;
                    global.WamaParams.placeInterval(form, axes[axis], b[0] + span[0] * (b[1] - b[0]),
                                                    b[0] + span[1] * (b[1] - b[0]), false);
                });
            });
            sayZone();
        }

        var animated = keyframes(body, form, schema, ctx, imageTime, sayZone);

        var facts = options.facts ? ((ctx.context() || {})[options.facts] || []) : [];
        if (facts.length) {
            var ro = document.createElement('div');
            ro.className = 'meta-ro';
            ro.innerHTML = facts.map(function (f) {
                return '<div><i class="fas ' + esc(f[0]) + '"></i> ' + esc(f[1]) + '</div>';
            }).join('');
            body.appendChild(ro);
        }
        return {};
    }

    global.WamaSurface.registerBrick('item_settings', { title: "Réglages de l'élément", mount: mount });
})(window);
