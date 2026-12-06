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
        var queued = {};               // réglage → le geste en vol : un second attend sa fin (`typed`)
        var section = el('div', 'wama-brick-keyframes mt-2', { 'data-keyframes': '' });
        var head = el('div', 'd-flex align-items-center gap-2 small text-body-secondary mb-1');
        var tools = el('div', 'wama-timeline-tools d-flex align-items-center gap-1 ms-auto');
        head.appendChild(el('span')).innerHTML = '<i class="fas fa-stopwatch"></i> Dans le temps';
        head.appendChild(tools);
        var view = el('div');
        section.appendChild(head); section.appendChild(view);
        section.hidden = true;
        body.appendChild(section);

        function keysOf(name) { return tracks[name] || []; }
        function laneOf(name) { return lanes.filter(function (l) { return l.setting.name === name; })[0]; }
        function names() {
            var out = {};
            lanes.forEach(function (l) { if (keysOf(l.setting.name).length) out[l.setting.name] = true; });
            return out;
        }
        /** Les lignes de la ligne de temps : un réglage montré qui varie, ses images clés en marques. */
        function rows() {
            return lanes.filter(function (l) { return shown[l.setting.name] && keysOf(l.setting.name).length; })
                .map(function (l) {
                    var keys = keysOf(l.setting.name);
                    return { key: l.key, label: l.label, kind: l.kind, color_by: l.color_by, scale: l.scale,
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
            return App.postSettings(editUrl, JSON.stringify(Object.assign({ track: key }, body)))
                .then(function (done) { return done ? load().then(function () { return true; }) : false; });
        }
        /** Le champ d'un réglage qui varie prend la valeur de sa courbe à l'instant montré. */
        var followed = '';
        function follow() {
            var t = now(), values = {};
            Object.keys(names()).forEach(function (name) {
                if (!shown[name] || (handsOff[name] || 0) > Date.now()) return;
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
                        ask.then(function (r) { if (r.ok) act(lane.key, { gesture: 'reset' }); });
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
            section.hidden = !any;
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
            if (!name || !names()[name] || !editUrl) return;
            handsOff[name] = Date.now() + HANDS_OFF_MS;
            clearTimeout(postTimer[name]);
            postTimer[name] = setTimeout(function () {
                var t = now(), value = global.WamaParams.read(form)[name];
                // Un geste à la fois par réglage : poser ou changer se décide sur la piste RELUE après
                // le précédent — deux « poser » au même instant seraient refusés.
                queued[name] = (queued[name] || Promise.resolve()).then(function () {
                    var lane = laneOf(name);
                    if (!lane) return false;
                    var at = keysOf(name).map(function (k) {
                        return Math.abs(Number(k.time) - t) < Timeline.KEY_GAP;
                    }).indexOf(true);
                    return act(lane.key, at >= 0 ? { gesture: 'label', mark: at, set: { value: value } }
                                                 : { gesture: 'add', time: t, set: { value: value } });
                }).catch(function () { return false; });
            }, POST_AFTER_MS);
        }
        form.addEventListener('input', typed);
        form.addEventListener('change', typed);
        axis.subscribe(function (st) { if (st && st.reason !== 'subscribe') follow(); });
        load();
        return { names: names };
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
            // Un réglage qui VARIE dans le temps ne s'écrit pas sur la card : sa valeur à l'instant
            // montré est une image clé (`keyframes`), la valeur de la card reste celle d'avant la
            // première.
            var read = global.WamaParams.read(form), out = {}, varying = animated ? animated.names() : {};
            schema.forEach(function (p) { if (p.name in read && !varying[p.name]) out[p.name] = read[p.name]; });
            if (Object.keys(out).length) ctx.saveSettings(out);
        }
        function later() { clearTimeout(timer); timer = setTimeout(save, SAVE_AFTER_MS); }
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
