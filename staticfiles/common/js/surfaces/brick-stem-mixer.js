/**
 * Brique `stem_mixer` — le MIXAGE EN TEMPS RÉEL des pistes séparées d'un morceau (2026-11-17,
 * décision de Fabien : « le mixage temps réel va dans la page d'édition, la card porte les
 * process » ; `common/surfaces.py`).
 *
 * Universelle — l'emplacement nomme ce qu'elle lit et écrit :
 *   • `tracks` : la valeur de contexte `{original, tracks: [{key, label, url, gain}], error}` que la
 *     surface déclare (`Surface.context`) — chaque piste avec le niveau que l'élément porte ;
 *   • `role` : le média lu dont le mixage devient une VERSION de plus (`ctx.addSource`) — le
 *     transport la joue sur l'axe partagé, comme la lecture MIDI d'une partition ;
 *   • `levels` : le réglage de l'élément où s'écrivent les niveaux (`{piste: gain}`, ceux qui ne
 *     sont pas à 100 %, 0 compris) — par la route commune des réglages, celle de la ⚙. Une piste
 *     se RETIRE en désactivant sa card, qui l'écrit dans « Pistes à retirer » (2026-12-02 : un
 *     seul fait ; chaque piste arrive avec son état, `active`) — la brique ne l'écrit jamais, et ne
 *     LISTE pas une piste désactivée (2026-12-24, décision de Fabien) : elle la retranche seulement ;
 *   • une piste AJOUTÉE (`added`, 2026-12-31) a en plus son DÉPART dans le morceau, écrit sur sa card (`start_url`, la
 *     route des fichiers d'une card) ;
 *   • la COUPE du morceau (`cut`, 2026-12-31) : le transport la pose sur l'axe tant qu'on écoute le mixage ;
 *   • `process` : l'étape qui écrit le fichier du mixage (« Rendre le mixage », `ctx.run`).
 * Le son se fait dans la page (`wama-stem-mix.js`) avec la règle de la refusion : ce qu'on entend
 * est ce que l'étape rendra.
 */
(function (global) {
    'use strict';

    var SAVE_AFTER_MS = 600;           // une pause dans les gestes, puis les niveaux s'écrivent
    var LIVE_KEY = 'live-mix';         // la version « Mixage » du média lu

    /** La BORNE d'un niveau, en % : le `max` que le réglage nommé par l'emplacement (`levels`)
     *  déclare au schéma servi (2026-11-17 — elle était écrite ici ET dans la refusion, ×2 et ×4).
     *  Un réglage sans borne : 100 %, jamais plus fort que la piste telle quelle. */
    function maxPercent(ctx, name) {
        var schema = ((ctx.settings && ctx.settings()) || {}).schema || [];
        for (var i = 0; i < schema.length; i++) {
            if (schema[i].name === name && Number(schema[i].max) > 0) return Math.round(Number(schema[i].max) * 100);
        }
        return 100;
    }

    /** Ce qu'on ENTEND de la piste `key` : son niveau, ou rien quand D'AUTRES pistes sont en solo
     *  (`solo` : `{piste: vrai}`) — la règle d'une console — ou quand sa card est DÉSACTIVÉE
     *  (`off` : `{piste: vrai}`, 2026-12-01, `card_activity`). Pure. */
    function heardLevel(levels, solo, key, off) {
        if (off && off[key]) return 0;
        var anySolo = Object.keys(solo || {}).some(function (k) { return solo[k]; });
        return anySolo && !solo[key] ? 0 : levels[key];
    }

    function esc(t) {
        var d = document.createElement('div'); d.textContent = t == null ? '' : t;
        return d.innerHTML;
    }
    /** Un niveau tel qu'il s'écrit : deux décimales au plus. */
    function level(g) { return String(Math.round(g * 100) / 100); }

    function mount(body, ctx, options) {
        options = options || {};
        var role = options.role || 'audio';
        var data = (ctx.context() || {})[options.tracks || 'tracks'];
        body.classList.add('wama-brick-mixer');
        // L'étape qu'elle lance est SANS OBJET pour cet élément (2026-11-17, Fabien : une piste
        // séparée n'a plus qu'une piste — `config.excluded`, la règle de la bande) : le dire, et
        // mener à la card d'origine d'une card dérivée, où le mixage a lieu (`config.origin`).
        var config = ctx.config || {};
        var excluded = options.process && (config.excluded || {})[options.process];
        if (excluded) {
            var origin = config.origin || {};
            body.innerHTML = '<p class="small text-body-secondary mb-0">' +
                (origin.id ? 'Cette card est tirée de #' + esc(origin.id) + ' : le mixage des pistes se ' +
                             'fait sur sa card d’origine. <a href="' + esc(origin.url) + '">Ouvrir #' +
                             esc(origin.id) + '</a>'
                           : esc(excluded)) + '</p>';
            return {};
        }
        if (!data || !(data.tracks || []).length) {
            body.innerHTML = '<p class="small text-body-secondary mb-0">' +
                esc(options.empty || 'Aucune piste à mixer pour cet élément.') + '</p>';
            return {};
        }
        // Une piste dont la card est DÉSACTIVÉE (`active` faux, 2026-12-01) : on ne l'entend pas, et le
        // mixeur ne la liste pas (2026-12-24) ; son NIVEAU reste le sien — il s'écrit tel quel (`values`).
        var off = {};
        data.tracks.forEach(function (t) { if (t.active === false) off[t.key] = true; });
        var listed = data.tracks.filter(function (t) { return !off[t.key]; });
        if (!listed.length) {
            body.innerHTML = '<p class="small text-body-secondary mb-0">Toutes les pistes sont désactivées : ' +
                'en réactiver une depuis le menu « … » de sa card.</p>';
            return {};
        }
        var mix = global.WamaStemMix.create({
            original: data.original, playback: data.playback,
            tracks: data.tracks.map(function (t) { return off[t.key] ? Object.assign({}, t, { gain: 0 }) : t; }),
            status: function (text, kind) { say(text, kind); },
        });
        var MAX_PERCENT = maxPercent(ctx, options.levels);
        var canWrite = !!(ctx.canEdit && options.levels);
        var canRender = !!(ctx.canEdit && options.process && ctx.run);

        body.innerHTML =
            '<div class="wama-mixer-rows"></div>' +
            '<div class="d-flex gap-1 mt-2">' +
            '  <button type="button" class="btn btn-sm btn-outline-secondary" data-mixer="reset" ' +
            '          title="Toutes les pistes à 100 %' +
            (listed.some(function (t) { return t.added; }) ? '' : ' : le morceau d\'origine') + '">' +
            '    <i class="fas fa-arrow-rotate-left"></i> Tout à 100 %</button>' +
            (canRender ? '  <button type="button" class="btn btn-sm btn-success flex-grow-1" data-mixer="render" ' +
                         '          title="Écrire ce mixage dans un fichier : une sortie de l’étape, sur cette card">' +
                         '    <i class="fas fa-file-audio"></i> Rendre le mixage</button>' : '') +
            '</div>' +
            '<div class="small text-body-secondary mt-1" data-mixer="status" aria-live="polite"></div>';
        var rows = body.querySelector('.wama-mixer-rows');
        var statusLine = body.querySelector('[data-mixer="status"]');
        function say(text, kind) {
            statusLine.textContent = text || '';
            statusLine.classList.toggle('text-danger', kind === 'error');
        }
        if (data.error) say(data.error, 'error');
        else if (data.note) say(data.note);

        // Le NIVEAU de chaque piste (ce qui s'écrit et se rend) et le SOLO (2026-11-18, Fabien : « un
        // bouton S à gauche du bouton speaker ») : une aide d'ÉCOUTE, comme sur une console — les
        // pistes en solo seules s'entendent, à leur niveau ; leurs niveaux, eux, ne bougent pas.
        var lastAudible = {}, levels = {}, solo = {};
        data.tracks.forEach(function (t) {
            var g = isFinite(t.gain) ? Number(t.gain) : 1;
            levels[t.key] = g;
            lastAudible[t.key] = g > 0 ? g : 1;
            if (off[t.key]) return;
            var row = document.createElement('div');
            row.className = 'wama-mixer-row d-flex align-items-center gap-2 mb-1';
            row.dataset.track = t.key;
            row.innerHTML =
                '<button type="button" class="btn btn-sm btn-outline-secondary py-0 px-1" data-mixer="solo" ' +
                '        aria-pressed="false" title="Solo : n’entendre que « ' + esc(t.label) + ' » ' +
                '(et les autres pistes en solo)">S</button>' +
                '<button type="button" class="btn btn-sm btn-outline-secondary py-0 px-1" data-mixer="mute" ' +
                '        title="Couper / rendre « ' + esc(t.label) + ' »"><i class="fas"></i></button>' +
                '<span class="text-truncate" style="flex:0 0 5.2em" title="' + esc(t.label) + '">' + esc(t.label) + '</span>' +
                '<input type="range" class="form-range flex-grow-1" style="min-width:3em" min="0" max="' + MAX_PERCENT + '" step="1" ' +
                '       data-mixer="level" aria-label="Niveau de ' + esc(t.label) + '" ' +
                '       title="Niveau de « ' + esc(t.label) + ' » — double-clic : 100 %">' +
                '<span class="small text-end text-nowrap" style="flex:0 0 3.6em" data-mixer="value"></span>';
            rows.appendChild(row);
            show(t.key, g);
            if (t.added) startRow(t);
        });

        // Le DÉPART d'une piste ajoutée : sous sa ligne, en secondes du morceau.
        function startRow(t) {
            var line = document.createElement('div');
            line.className = 'd-flex align-items-center gap-1 mb-2 small text-body-secondary wama-mixer-start';
            line.innerHTML = '<label for="mixer-start-' + esc(t.card) + '">Départ de « ' + esc(t.label) + ' »</label>' +
                '<input type="number" step="0.1" class="form-control form-control-sm py-0" style="width:6em" ' +
                '       id="mixer-start-' + esc(t.card) + '" data-mixer-start="' + esc(t.key) + '"' +
                (canWrite && t.start_url ? '' : ' disabled') +
                '       title="L’instant du morceau où cette piste commence ; négatif, son début ne s’entend pas"> s';
            rows.appendChild(line);
            line.querySelector('input').value = String(t.start || 0);
        }
        function startField(t) { return rows.querySelector('[data-mixer-start="' + t.key + '"]'); }
        function heardFrom(t, start) {
            t.start = Number(start) || 0;
            if (startField(t)) startField(t).value = String(t.start);
            mix.setStart(t.key, t.start);
        }
        function saveStart(t, field) {
            var App = global.WamaApp, body = new FormData();
            body.append('start', field.value);
            body.append('place', ctx.place || 'preview');
            App.csrfFetch(t.start_url, App.csrfToken(), { method: 'POST', body: body }).then(App.jsonOrExplain).then(function (d) {
                heardFrom(t, d.start);
                listenLive();
                if (ctx.emit) ctx.emit('gesture');
            }).catch(function (e) {
                field.value = String(t.start || 0);
                App.toast(e && e.message || 'Départ non enregistré.', 'error');
            });
        }
        /** Un pas de l'historique a pu changer un départ : chacun se relit sur sa card. */
        function rereadStarts() {
            listed.filter(function (t) { return t.added && t.start_url; }).forEach(function (t) {
                global.WamaApp.csrfFetch(t.start_url, '', {}).then(global.WamaApp.jsonOrExplain).then(function (d) {
                    if (Number(d.start) !== t.start) heardFrom(t, d.start);
                }).catch(function () { /* le départ montré reste celui d'avant, le serveur garde le juste */ });
            });
        }
        rows.addEventListener('change', function (ev) {
            var field = ev.target.closest('[data-mixer-start]');
            if (field) saveStart(listed.filter(function (t) { return t.key === field.dataset.mixerStart; })[0], field);
        });
        function rowOf(key) { return rows.querySelector('[data-track="' + key + '"]'); }
        function heard(key) { return heardLevel(levels, solo, key, off); }
        function show(key, g) {
            var row = rowOf(key);
            row.querySelector('[data-mixer="level"]').value = String(Math.round(g * 100));
            row.querySelector('[data-mixer="value"]').textContent = Math.round(g * 100) + ' %';
            var icon = row.querySelector('[data-mixer="mute"] i');
            icon.className = 'fas ' + (g === 0 ? 'fa-volume-xmark' : 'fa-volume-high');
            var soloBtn = row.querySelector('[data-mixer="solo"]');
            soloBtn.classList.toggle('btn-warning', !!solo[key]);
            soloBtn.classList.toggle('btn-outline-secondary', !solo[key]);
            soloBtn.setAttribute('aria-pressed', solo[key] ? 'true' : 'false');
            row.classList.toggle('opacity-50', heard(key) === 0);
        }

        // La version « Mixage » du média lu : le transport la joue comme une autre. Son « rendu » est
        // le décodage du morceau (le transport le dit en cours) ; les pistes viennent à la demande.
        ctx.addSource(role, {
            key: LIVE_KEY, label: options.label || 'Mixage des pistes', url: '', cut: data.cut,
            render: function () {
                return mix.preload().then(function () {
                    if (mix.media.error) throw mix.media.error;
                    return { media: mix.media, sync: global.WamaStemMix.SYNC,
                             from: options.label || 'mixage des pistes' };
                });
            },
        });

        var timer = null;
        /** Ce qui s'ÉCRIT : les niveaux réglés, 0 compris — un niveau, jamais un retrait (2026-12-01 :
         *  une piste se retire en DÉSACTIVANT sa card ; la liste des pistes retirées que la brique
         *  écrivait aussi est retirée) — et jamais l'effet du solo, qui n'est qu'une écoute. */
        function values() {
            var written = {};
            data.tracks.forEach(function (t) {
                var g = levels[t.key];
                if (g !== 1) written[t.key] = level(g);
            });
            var out = {};
            out[options.levels] = written;
            return out;
        }
        /** Le mixage entendu suit les niveaux et le solo, piste par piste. */
        function hearAll() {
            data.tracks.forEach(function (t) {
                if (mix.gains()[t.key] !== heard(t.key)) mix.setGain(t.key, heard(t.key));
            });
            listed.forEach(function (t) { show(t.key, levels[t.key]); });
        }
        function listenLive() {
            // Bouger une piste, c'est vouloir l'entendre : la lecture passe au mixage.
            if (ctx.source(role).key !== LIVE_KEY) ctx.setSource(role, LIVE_KEY);
        }
        function save() {
            clearTimeout(timer); timer = null;
            return canWrite ? ctx.saveSettings(values()) : Promise.resolve(true);
        }
        function set(key, g) {
            g = Math.max(0, Math.min(MAX_PERCENT / 100, g));
            if (g > 0) lastAudible[key] = g;
            levels[key] = g;
            listenLive();
            hearAll();
            if (canWrite) later();
        }
        // Un pas de l'historique en route : les niveaux montrés sont ceux d'avant lui, rien ne part.
        function later() {
            clearTimeout(timer);
            timer = setTimeout(function () {
                if (ctx.stepping && ctx.stepping()) later(); else save();
            }, SAVE_AFTER_MS);
        }
        // Un pas de l'historique a changé les niveaux (2026-12-27) : le mixeur les montre et les joue, sinon la prochaine
        // piste touchée renverrait les niveaux défaits. Le niveau à peine touché part d'abord (`flush`), page quittée comprise.
        if (ctx.on) ctx.on('history', function (said) {
            if (((said && said.targets) || []).some(function (t) { return String(t).indexOf('start:') === 0; })) rereadStarts();
            var back = ((said && said.settings) || {})[options.levels];
            if (back === undefined) return;
            data.tracks.forEach(function (t) { levels[t.key] = back && t.key in back ? Number(back[t.key]) : 1; });
            hearAll();
        });
        if (listed.some(function (t) { return t.added; }) && global.document.addEventListener) {
            global.document.addEventListener('wama:card-step', function (e) {        // un pas parti d'ailleurs (volet, aperçu)
                if (body.isConnected && e.detail && e.detail.over) e.detail.over.then(rereadStarts);
            });
        }
        if (ctx.on) ctx.on('flush', function () { if (timer) save(); });
        function toggleSolo(key) {
            solo[key] = !solo[key];
            listenLive();
            hearAll();
        }

        rows.addEventListener('input', function (ev) {
            var range = ev.target.closest('[data-mixer="level"]');
            if (range) set(range.closest('[data-track]').dataset.track, Number(range.value) / 100);
        });
        rows.addEventListener('dblclick', function (ev) {
            var range = ev.target.closest('[data-mixer="level"]');
            if (range) set(range.closest('[data-track]').dataset.track, 1);
        });
        rows.addEventListener('click', function (ev) {
            var soloBtn = ev.target.closest('[data-mixer="solo"]');
            if (soloBtn) { toggleSolo(soloBtn.closest('[data-track]').dataset.track); return; }
            var mute = ev.target.closest('[data-mixer="mute"]');
            if (!mute) return;
            var key = mute.closest('[data-track]').dataset.track;
            set(key, levels[key] === 0 ? lastAudible[key] : 0);
        });
        body.querySelector('[data-mixer="reset"]').addEventListener('click', function () {
            solo = {};
            listed.forEach(function (t) { set(t.key, 1); });
        });
        var render = body.querySelector('[data-mixer="render"]');
        if (render) render.addEventListener('click', function () {
            render.disabled = true;
            save().then(function (ok) {
                return ok === false ? false : ctx.run(options.process);
            }).then(function (ok) {
                say(ok ? 'Mixage en cours d’écriture : il arrivera dans l’onglet de son étape.' : '', ok ? 'ok' : '');
            }).then(function () { render.disabled = false; });
        });

        return { help: 'Mixage : glisser un curseur, double-clic = 100 % · S = solo (écoute seule, ne s’écrit pas) · haut-parleur = couper' };
    }

    global.WamaSurface.registerBrick('stem_mixer', { title: 'Mixage', mount: mount });
})(window);
