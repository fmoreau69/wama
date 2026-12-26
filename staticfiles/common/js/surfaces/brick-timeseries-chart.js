/**
 * Brique `timeseries_chart` — des COURBES dans le temps (2026-10-29 ; la première brique d'interface
 * du monde Data, `WAMA_DATA_WORLD §8.4`, écrit sur le face_analyzer).
 *
 * Universelle : elle lit une donnée de type `timeseries` (`TypedFrame.to_payload()` : des colonnes,
 * `time` en tête, libellés et unités dans `meta.columns`), servie par la surface sous le nom que
 * l'emplacement donne (`options.source`, défaut `series`). L'emplacement choisit ses colonnes
 * (`options.columns`, défaut : toutes) — une surface pose plusieurs graphes sur la même donnée.
 *
 * Abonnée à l'AXE partagé (`ctx.axis()`), la seule horloge : un trait marque l'instant joué, et la
 * légende dit les valeurs de l'échantillon le PLUS PROCHE de cet instant (BIND n'interpole jamais —
 * la recherche est celle de uPlot, `valToIdx`) tant que le pointeur n'est pas sur le graphe ; un
 * clic y amène la lecture. Elle DÉCLARE sa cadence à l'axe (`cadenceOf`) : le pas image est celui
 * de la donnée la plus fine. Elle ne pilote jamais une autre vue (`WAMA_DATA_WORLD §5bis`).
 *
 * PLUSIEURS FLUX sur un graphe (2026-12-25) : la donnée est alors `{tracks: {flux: donnée}}`, chacun à SA
 * cadence — les instants se réunissent pour le dessin (`uPlot.join`), aucune valeur n'est inventée entre
 * deux échantillons — et chaque unité a son échelle : un cœur en mV et une vitesse en m/s se lisent ensemble.
 *
 * Une FENÊTRE d'un enregistrement trop long pour être servi entier (2026-12-25) : la donnée est alors
 * `{window_url, path, view}` — la déclaration de ce qu'on regarde (`wama_data/view.py`) et la route qui
 * l'applique. La brique demande la fenêtre à la résolution de son dessin, et la redemande quand on zoome.
 * Trop dense, une mesure arrive en BANDE (`meta.bands` : son minimum et son maximum par tranche). Les gestes
 * sont ceux de la ligne de temps (`wama-timeline.js`) : molette et pincer zooment, glisser déplace, un clic
 * place la lecture ; la fenêtre se recentre quand la tête de lecture en sort. Ce que la lecture laisse de
 * côté (une colonne de texte, les colonnes au-delà des premières) se DIT à côté des boutons.
 *
 * Le dessin est uPlot (vendorisé, MIT — le candidat retenu par `WAMA_DATA_WORLD`, « Position sur
 * les BIBLIOTHÈQUES » : une bibliothèque qui DESSINE, jamais une qui décide de la mise en page). Ses
 * couleurs sont celles du thème (`WamaApp.themeColor`), aucune n'est écrite ici.
 */
(function (global) {
    'use strict';

    //: Les couleurs des séries, dans l'ordre : des JETONS du thème, jamais des valeurs.
    var PALETTE = ['--bs-primary', '--bs-danger', '--bs-success', '--bs-warning', '--bs-info',
                   '--bs-purple', '--bs-orange', '--bs-teal', '--bs-pink', '--bs-indigo'];

    function color(token, alpha) {
        var App = global.WamaApp;
        return App && App.themeColor ? App.themeColor(token, alpha) : '';
    }

    function bandsOf(payload) { return ((payload && payload.meta) || {}).bands || {}; }

    /** Les mesures que l'emplacement montre, parmi celles que la donnée porte ; une bande compte pour UNE.
     *  Pure (V8). */
    function chartColumns(payload, wanted) {
        var fields = (payload && payload.fields) || [];
        var bands = bandsOf(payload), lows = {}, highs = {};
        Object.keys(bands).forEach(function (n) { lows[bands[n][0]] = n; highs[bands[n][1]] = true; });
        var present = fields.filter(function (n) { return n !== 'time' && !highs[n]; })
            .map(function (n) { return lows[n] || n; });
        if (!wanted || !wanted.length) return present;
        return wanted.filter(function (n) { return present.indexOf(n) >= 0; });
    }

    /** Le libellé d'une série : celui que la donnée déclare, et son unité. Pure (V8). */
    function seriesLabel(payload, name) {
        var meta = ((payload && payload.meta) || {}).columns || {};
        var declared = meta[name] || {};
        var label = declared.label || name;
        return declared.unit ? label + ' (' + declared.unit + ')' : label;
    }

    /** La cadence (Hz) d'une colonne de temps : l'inverse de l'écart MÉDIAN entre deux instants
     *  (un trou ne la fausse pas) ; 0 si elle ne se lit pas. Pure (V8). */
    function cadenceOf(times) {
        var gaps = [];
        for (var i = 1; i < (times || []).length; i++) {
            var g = times[i] - times[i - 1];
            if (g > 0 && isFinite(g)) gaps.push(g);
        }
        if (!gaps.length) return 0;
        gaps.sort(function (a, b) { return a - b; });
        return 1 / gaps[Math.floor(gaps.length / 2)];
    }

    /** Les flux d'une donnée : elle-même, ou ceux de `{tracks: {nom: donnée}}`. Pure (V8). */
    function tracksOf(datum) {
        if (datum && datum.tracks) {
            return Object.keys(datum.tracks).map(function (name) { return { name: name, payload: datum.tracks[name] }; })
                .filter(function (t) { return timesOf(t.payload).length; });
        }
        return timesOf(datum).length ? [{ name: '', payload: datum }] : [];
    }
    function timesOf(payload) { return (payload && payload.columns && payload.columns.time) || []; }

    /** Les courbes à dessiner : `{keys, label, scale}` par flux, `keys` = la colonne, ou `[minimum, maximum]`
     *  d'une bande. Un seul flux garde UNE échelle ; plusieurs en ont une par unité (à défaut, par flux).
     *  Pure (V8). */
    function curvesOf(tracks, wanted) {
        return tracks.map(function (t) {
            var bands = bandsOf(t.payload);
            return chartColumns(t.payload, wanted).map(function (name) {
                var unit = ((((t.payload.meta || {}).columns || {})[name]) || {}).unit;
                var label = seriesLabel(t.payload, name);
                return { keys: bands[name] || [name],
                         label: tracks.length > 1 ? t.name + ' · ' + label : label,
                         // `x` est l'échelle du temps : un flux de ce nom ne la prend pas.
                         scale: tracks.length > 1 ? unit || 'flux ' + t.name : 'y' };
            });
        });
    }

    /** Ce que la lecture n'a pas rendu : `{text, more}` — les colonnes qui ne sont pas des nombres, et
     *  celles au-delà des premières (à choisir dans la vue). Pure (V8). */
    function leftOut(datum) {
        var out = { text: [], more: [] }, streams = (datum && datum.tracks) || {}, names = Object.keys(streams);
        names.forEach(function (stream) {
            var meta = streams[stream].meta || {}, before = names.length > 1 ? stream + ' · ' : '';
            (meta.not_drawn || []).forEach(function (n) { out.text.push(before + n); });
            (meta.not_shown || []).forEach(function (n) { out.more.push(before + n); });
        });
        return out;
    }

    /** Les colonnes que l'EMPLACEMENT choisit et qu'il faut DEMANDER : null tant que la lecture les rend
     *  d'elle-même. Un flux large n'en rend que les premières ; celles qu'il n'a pas s'ignorent, comme au
     *  tracé (`chartColumns`) — les demander ferait refuser la fenêtre entière. Pure (V8). */
    function chosenFields(datum, wanted) {
        var tracks = (datum && datum.tracks) || {}, names = Object.keys(tracks);
        if (!wanted || !wanted.length || names.length !== 1) return null;
        var hidden = (tracks[names[0]].meta || {}).not_shown || [];
        if (!wanted.some(function (n) { return hidden.indexOf(n) >= 0; })) return null;
        var present = chartColumns(tracks[names[0]]).concat(hidden);
        return wanted.filter(function (n) { return present.indexOf(n) >= 0; });
    }

    /** La vue à demander : la déclarée, à cette fenêtre, avec les colonnes de `chosenFields` si la piste
     *  n'en choisit pas elle-même. Pure (V8). */
    function viewFor(view, chosen, asked) {
        var tracks = (view || {}).tracks || [], alone = tracks.length === 1 && tracks[0];
        if (chosen && alone && !(alone.fields || []).length) {
            tracks = [Object.assign({}, alone, { fields: chosen })];
        }
        return Object.assign({}, view, { tracks: tracks, window: asked });
    }

    /** Une fenêtre `[début, fin]` tenue dans l'étendue, jamais plus étroite que `least`. Pure (V8). */
    function clampWindow(span, from, to, least) {
        var whole = span[1] - span[0];
        var width = Math.min(whole, Math.max(least || 0, to - from));
        var start = Math.max(span[0], Math.min(span[1] - width, from));
        return [start, start + width];
    }

    /** La fenêtre zoomée de `factor` (> 1 : plus large), l'instant `at` restant SOUS le pointeur. Pure (V8). */
    function zoomed(win, factor, at) {
        var share = (at - win[0]) / ((win[1] - win[0]) || 1), width = (win[1] - win[0]) * factor;
        return [at - share * width, at + (1 - share) * width];
    }

    //: L'intérieur d'une bande : sa couleur, au quart. Le thème donne ses couleurs en `#rrggbb`.
    function faded(value) { return /^#[0-9a-f]{6}$/i.test(value) ? value + '40' : 'transparent'; }

    function mount(body, ctx, options) {
        options = options || {};
        var source = options.source || 'series';
        var axis = ctx.axis ? ctx.axis() : null;
        var Plot = global.uPlot;
        body.classList.add('wama-brick-chart');
        var host = document.createElement('div');
        host.className = 'wama-chart-host';
        var empty = document.createElement('div');
        empty.className = 'wama-chart-empty';
        body.appendChild(host);
        body.appendChild(empty);

        var plot = null, now = null, frame = 0, fitting = 0, dropCadence = null;
        // La fenêtre regardée d'un enregistrement (`declared`) : ce que le serveur en a rendu, son
        // étendue, ce qu'on regarde ; une lecture est-elle en cours, une autre l'attend-elle ; depuis quand
        // un geste attend la sienne ; la résolution et les colonnes demandées.
        var shown = null, span = null, win = null, busy = false, again = false, waiting = 0, since = 0;
        var finest = 0, resolution = 0, chosen = null;

        function declared() {
            var d = (ctx.context() || {})[source];
            return d && d.window_url ? d : null;
        }
        function datum() { return declared() ? shown : (ctx.context() || {})[source]; }

        /** La place du graphe : le corps de la brique, moins la légende que uPlot pose dessous. */
        function size() {
            var legend = plot && plot.root.querySelector('.u-legend');
            return { width: Math.max(120, body.clientWidth - 8),
                     height: Math.max(60, body.clientHeight - (legend ? legend.offsetHeight : 24) - 12) };
        }

        // Le graphe suit son cadre : la disposition le pose, le retaille, le replie — un rendu par
        // image au plus.
        function fit() {
            if (!plot || fitting) return;
            fitting = global.requestAnimationFrame(function () {
                fitting = 0;
                if (!plot) return;
                plot.setSize(size());
                // Un cadre agrandi montre plus de détail : la mesure se relit à sa largeur.
                if (shown && slices() > resolution) later();
                // uPlot vide la légende en se redessinant, au tour suivant : la redire après lui.
                global.requestAnimationFrame(tellNearest);
            });
        }

        // Le trait de l'instant joué, dessiné par uPlot à chaque rendu.
        var cursorLine = { hooks: { draw: function (u) {
            if (now == null) return;
            var x = u.valToPos(now, 'x', true);
            if (!isFinite(x)) return;
            var c = u.ctx;
            c.save();
            c.strokeStyle = color('--wama-chart-text');
            c.lineWidth = 1;
            c.beginPath();
            c.moveTo(x, u.bbox.top);
            c.lineTo(x, u.bbox.top + u.bbox.height);
            c.stroke();
            c.restore();
        } } };

        function say(message) {
            empty.hidden = !message;
            host.hidden = !!message;
            if (message) empty.textContent = message;
        }

        function build() {
            if (plot) { plot.destroy(); plot = null; }
            if (dropCadence) { dropCadence(); dropCadence = null; }
            var tracks = tracksOf(datum());
            var curves = curvesOf(tracks, options.columns);
            finest = tracks.reduce(function (most, t) {
                return Math.max(most, (t.payload.meta || {}).cadence || cadenceOf(timesOf(t.payload)));
            }, 0);
            if (axis && axis.cadence && finest) dropCadence = axis.cadence(finest);
            var drawn = curves.reduce(function (n, list) { return n + list.length; }, 0);
            var left = leftOut(datum());
            say(!Plot ? 'Bibliothèque de courbes indisponible.'
                : drawn ? '' : declared() && !shown ? 'Lecture des mesures…'
                : left.text.length ? 'Aucune mesure à tracer : ' + left.text.join(', ') + ' (du texte).'
                : 'Pas encore de mesures à montrer.');
            if (!drawn || !Plot) return;
            var text = color('--wama-chart-text');
            var grid = color('--wama-overlay-rgb', 0.08);
            var axisStyle = { stroke: text, grid: { stroke: grid, width: 1 }, ticks: { stroke: grid } };
            var dims = size();
            // Le temps se lit dans la légende (« temps : 1.20 s ») : l'axe ne lui donne pas une
            // ligne de libellé, prise sur la hauteur du tracé.
            var series = [{ label: 'temps', value: function (u, v) { return v == null ? '--' : v.toFixed(2) + ' s'; } }];
            var axes = [axisStyle], bands = [], scales = [], place = 0;
            var parts = tracks.map(function (t, k) {
                var part = [timesOf(t.payload)];
                curves[k].forEach(function (curve) {
                    var stroke = color(PALETTE[place++ % PALETTE.length]), first = series.length;
                    if (scales.indexOf(curve.scale) < 0) {
                        scales.push(curve.scale);
                        // Deux échelles se lisent, à gauche et à droite ; les suivantes, à la légende.
                        if (scales.length === 1) axes.push(Object.assign({ scale: curve.scale }, axisStyle));
                        if (scales.length === 2) axes.push({ scale: curve.scale, side: 1, stroke: text,
                                                             grid: { show: false }, ticks: { stroke: grid } });
                    }
                    curve.keys.forEach(function (key, i) {
                        part.push(t.payload.columns[key]);
                        series.push({ label: curve.keys.length > 1 ? curve.label + (i ? ' max' : ' min') : curve.label,
                                      scale: curve.scale, stroke: stroke, width: curve.keys.length > 1 ? 1 : 1.5 });
                    });
                    if (curve.keys.length > 1) bands.push({ series: [first + 1, first], fill: faded(stroke) });
                });
                return part;
            });
            var cursor = { drag: { x: false, y: false } };
            // Le double-clic de uPlot recadre sur les échantillons reçus : la fenêtre est à nous.
            if (declared()) cursor.bind = { dblclick: function () { return null; } };
            plot = new Plot({
                width: dims.width, height: dims.height,
                scales: { x: { time: false } },
                axes: axes, bands: bands, series: series,
                legend: { live: true },
                cursor: cursor,
                plugins: [cursorLine],
            }, parts.length > 1 ? Plot.join(parts) : parts[0], host);
            if (win) plot.setScale('x', { min: win[0], max: win[1] });
            fit();
        }

        // ── La FENÊTRE d'un enregistrement : la demander, la déplacer ─────────────────────────
        /** La résolution du dessin, à cent près : deux largeurs voisines partagent leur lecture. */
        function slices() { return Math.max(100, Math.min(4000, Math.ceil(size().width / 100) * 100)); }

        /** Relire quand le geste se pose, ou au plus tard 600 ms après son début : une lecture qui avance
         *  déplace la fenêtre sans jamais se poser. */
        function later() {
            var t = Date.now();
            if (!waiting) since = t;
            global.clearTimeout(waiting);
            waiting = global.setTimeout(load, Math.max(0, Math.min(150, since + 600 - t)));
        }

        /** UNE lecture à la fois : ce qui est demandé pendant qu'elle court part à son retour, à la fenêtre
         *  d'alors. Une lecture large coûte des secondes au serveur, un geste n'en empile pas. */
        function load() {
            var d = declared();
            global.clearTimeout(waiting);
            waiting = 0;
            if (!d) return;
            if (busy) { again = true; return; }
            busy = true;
            var asked = (d.view || {}).window || {};
            var from = win ? win[0] : asked.t0, to = win ? win[1] : asked.t1;
            resolution = slices();
            var view = viewFor(d.view, chosen, {
                t0: from == null ? null : from, t1: to == null ? null : to, buckets: resolution });
            body.setAttribute('aria-busy', 'true');
            fetch(d.window_url + '?' + new URLSearchParams({ path: d.path, view: JSON.stringify(view) }),
                  { credentials: 'same-origin' })
                .then(global.WamaApp.jsonOrReason)
                .then(function (data) {
                    if (data.error) throw new Error(data.error);
                    if (!shown) {
                        chosen = chosenFields(data, options.columns);
                        again = again || !!chosen;
                    }
                    shown = data;
                    span = data.span;
                    if (!win && span) win = clampWindow(span, from == null ? span[0] : from, to == null ? span[1] : to, 0);
                    build();
                    tell();
                })
                .catch(function (error) {
                    // Ce qui est déjà dessiné reste ; sans rien de dessiné, le graphe dit pourquoi.
                    if (!plot) say(error.message);
                    else if (global.WamaApp && global.WamaApp.toast) global.WamaApp.toast(error.message, 'error');
                })
                .then(function () {
                    busy = false;
                    if (again) { again = false; load(); }
                    else body.removeAttribute('aria-busy');
                });
        }

        /** Regarder `[from, to]` : l'échelle suit le geste tout de suite, la lecture suit quand il se pose. */
        function look(range) {
            if (!span || !win) return;
            var next = clampWindow(span, range[0], range[1], finest ? 5 / finest : 0.01);
            if (next[0] === win[0] && next[1] === win[1]) return;
            win = next;
            if (plot) plot.setScale('x', { min: win[0], max: win[1] });
            tell();
            later();
        }
        function timeAt(clientX) {
            var over = plot.over.getBoundingClientRect();
            return win[0] + (clientX - over.left) / (over.width || 1) * (win[1] - win[0]);
        }

        var tools = document.createElement('div'), told = document.createElement('span');
        var aside = document.createElement('span');
        function tell() {
            var left = leftOut(shown), count = left.text.length + left.more.length;
            aside.hidden = !count;
            aside.textContent = count + (count > 1 ? ' colonnes non tracées' : ' colonne non tracée');
            aside.title = [left.text.length ? 'Du texte : ' + left.text.join(', ') : '',
                           left.more.length ? 'Au-delà des premières, à choisir : ' + left.more.join(', ') : '']
                .filter(Boolean).join(' — ');
            if (win) told.textContent = (win[1] - win[0]).toFixed(win[1] - win[0] < 10 ? 2 : 0) + ' s';
        }
        if (declared()) {
            tools.className = 'wama-timeline-tools';
            told.className = 'badge bg-secondary wama-timeline-zoom';
            told.setAttribute('data-chart', 'window');
            told.title = 'Durée regardée';
            aside.className = 'badge bg-secondary';
            aside.setAttribute('data-chart', 'left-out');
            aside.hidden = true;
            var act = function (name, icon, title, run) {
                var b = document.createElement('button');
                b.type = 'button';
                b.className = 'btn btn-sm btn-outline-emphasis';
                b.setAttribute('data-chart', name);
                b.title = title;
                b.innerHTML = '<i class="fas ' + icon + '"></i>';
                b.addEventListener('click', run);
                return b;
            };
            // Les pas de la ligne de temps (`setZoom` : 0,6 et 1,7), autour du milieu de la fenêtre.
            var around = function (factor) { return function () { if (win) look(zoomed(win, factor, (win[0] + win[1]) / 2)); }; };
            [act('zoom-out', 'fa-minus', 'Dézoomer', around(1.7)), told, act('zoom-in', 'fa-plus', 'Zoomer', around(0.6)),
             act('all', 'fa-arrows-left-right', "Voir tout l'enregistrement", function () { if (span) look(span); }), aside]
                .forEach(function (e) { tools.appendChild(e); });
            host.addEventListener('wheel', function (ev) {
                if (!plot || !win) return;
                ev.preventDefault();
                look(zoomed(win, ev.deltaY > 0 ? 1.25 : 0.8, timeAt(ev.clientX)));
            }, { passive: false });
            global.WamaGestures.track(host, {
                touchAction: 'pan-y', threshold: 2,
                start: function () { return plot && win ? {} : false; },
                move: function (ev, held, d) {
                    var shift = d.mx / (plot.over.clientWidth || 1) * (win[1] - win[0]);
                    look([win[0] - shift, win[1] - shift]);
                },
                pinch: function (p) {
                    if (!plot || !win) return;
                    var shift = p.dx / (plot.over.clientWidth || 1) * (win[1] - win[0]);
                    var next = zoomed(win, 1 / p.scale, timeAt(p.cx));
                    look([next[0] - shift, next[1] - shift]);
                },
            });
        }

        /** Le pointeur hors du graphe : la légende dit l'échantillon le plus proche de l'instant joué —
         *  celui de CHAQUE flux, s'ils n'ont pas la même cadence. */
        function tellNearest() {
            if (!plot || now == null || plot.cursor.left >= 0) return;
            var idx = plot.valToIdx(now);
            plot.setLegend({ idxs: plot.series.map(function (one, i) {
                return plot.cursor.dataIdx(plot, i, idx, now);
            }) });
        }

        // Un clic dans le graphe y amène la lecture — lu au point du clic, dans la zone de tracé. La fin
        // d'un glisser n'en est pas un : uPlot la retient (`cursor.drag.click`), et un graphe reconstruit
        // pendant le geste (la fenêtre relue) n'en reçoit aucun : l'élément pressé n'existe plus.
        host.addEventListener('click', function (ev) {
            if (!plot || !axis) return;
            var over = plot.over.getBoundingClientRect();
            var x = ev.clientX - over.left;
            if (x < 0 || x > over.width || ev.clientY < over.top || ev.clientY > over.bottom) return;
            axis.seek(Math.max(0, plot.posToVal(x, 'x')));
        });
        if (global.ResizeObserver) new global.ResizeObserver(fit).observe(body);

        if (axis) {
            axis.subscribe(function (s) {
                now = s.time;
                // La tête de lecture sort de la fenêtre : la vue s'y recentre, comme la ligne de temps.
                if (win && now >= span[0] && now <= span[1] && (now < win[0] || now > win[1])) {
                    look([now - (win[1] - win[0]) / 2, now + (win[1] - win[0]) / 2]);
                }
                if (!plot || frame) return;
                // Un rendu par image au plus : la lecture notifie plus vite que l'écran.
                frame = global.requestAnimationFrame(function () {
                    frame = 0;
                    if (!plot) return;
                    plot.redraw(false);
                    tellNearest();
                });
            });
            // Le pointeur s'en va, à l'arrêt : uPlot vide la légende et l'axe ne dira plus rien.
            host.addEventListener('mouseleave', function () { global.requestAnimationFrame(tellNearest); });
        }
        ctx.on('change', function () { if (!plot && !declared()) build(); });
        ctx.on('resize', fit);
        build();
        if (!declared()) return {};
        load();
        return { tools: tools };
    }

    global.WamaSurface.registerBrick('timeseries_chart', { title: 'Courbes', mount: mount });
    // Les lectures pures, gardées en V8 (`tests_surfaces.DataPluginBricksTest`).
    global.WamaTimeseriesChart = { chartColumns: chartColumns, seriesLabel: seriesLabel, cadenceOf: cadenceOf,
                                   tracksOf: tracksOf, curvesOf: curvesOf, clampWindow: clampWindow, zoomed: zoomed,
                                   leftOut: leftOut, chosenFields: chosenFields, viewFor: viewFor };
})(window);
