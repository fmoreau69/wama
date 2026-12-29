/**
 * Brique `playback_writing` — ÉCRIRE PENDANT LA LECTURE : la lecture d'un média transcrit une suite
 * de segments (demande de Fabien du 2026-09-23, calquée sur les modes d'automation d'une station
 * audio). Un OUTIL DE DOMAINE abonné à l'axe partagé (2026-10-21, ROUTE §F3b, redécoupage décidé
 * par Fabien) : ce n'est ni du temps ni une vue, c'est un process qui agit sur la donnée pendant
 * qu'on écoute. Jusque-là une option du transport commun ; DÉPLACÉE telle quelle — même boucle,
 * mêmes gestes, parité attestée par le scénario `transcriber.editor_parity`.
 *
 * Quatre modes. Seul Complément ÉCRIT (il comble les blancs devant la tête de lecture) ; Touch (R
 * maintenu), Latch (R jusqu'à l'arrêt) et Write (toute la lecture) enregistrent des plages et
 * PROPOSENT un nouveau texte, qu'on écoute, accepte ou refuse — quand une passe s'arme et se
 * referme, c'est la conduite COMMUNE des modes (`wama-write-modes.js`, sortie d'ici le 2026-12-07
 * pour les réglages qui varient dans le temps). La boucle serveur est commune
 * (`playhead_follow`) : la brique pose le curseur que la boucle suit (route `write_cursor`) et lit
 * ses résultats (`write_results`) ; une plage acceptée remplace ce qui s'y disait par le recalage
 * commun (`retime`, `WamaSegments.applyRetime`). Les trois routes sont celles que la surface déclare.
 *
 * Les plages enregistrées et proposées se MARQUENT sur les vues du temps par le bus de la surface
 * (événement `bands`) : la brique ne connaît aucune vue.
 */
(function (global) {
    'use strict';

    var WRITE_SLICE = 20;             // une plage enregistrée se referme toutes les 20 s
    var COMPLEMENT_AHEAD = 20;        // Complément regarde 20 s devant la tête de lecture
    var ANSWER_MS = 90000;              // une demande sans réponse se rend : la suivante part
    var WAIT_RESULTS_MS = 60000;
    /** Les touches de la brique PAR DÉFAUT, `{touche: action}` — celles qu'elle déclare au registre
     *  (`surfaces.py`, `playback_writing.shortcuts`, tenues égales par `BrickShortcutsTest`). */
    var WRITING_KEYS = { 'KeyR': 'record' };
    var PROPOSAL_BAND ='rgba(239,68,68,0.16)';

    function mount(body, ctx) {
        var Seg = global.WamaSegments, Axis = global.WamaAxis;
        var axis = ctx.axis();
        var routes = ctx.config.routes || {};
        var segs = function () { var v = ctx.value(); return Array.isArray(v) ? v : []; };
        var edit = function (fn) { ctx.edit(fn); };
        var toast = function (m, k) { if (global.WamaApp && WamaApp.toast) WamaApp.toast(m, k); };
        body.classList.add('wama-brick-writing');

        var row = document.createElement('div');
        row.className = 'wama-writing-row';
        // Les modes d'enregistrement COMMUNS (`WamaWriteModes`, 2026-12-07 : la conduite sortie d'ici
        // telle quelle, pour les réglages qui varient) ; Complément, le mode propre à la brique.
        var WriteModes = global.WamaWriteModes;
        var writeSel = WriteModes.select({
            extra: [['complement', 'Complément']], hints: { touch: ' (R maintenu)', latch: ' (R)' },
            title: "Mode d'écriture — la lecture transcrit : Complément remplit les blancs ; Touch (R maintenu), " +
                   "Latch (R jusqu'à l'arrêt) et Write (toute la lecture) proposent un nouveau texte.",
        });
        writeSel.className = 'form-select form-select-sm wama-writing-mode';
        writeSel.dataset.writing = 'mode';
        var recBadge = WriteModes.badge('Enregistrement : la plage jouée sera retranscrite');
        recBadge.dataset.writing = 'rec';
        row.appendChild(writeSel);
        row.appendChild(recBadge);
        var proposalsHost = document.createElement('div');
        proposalsHost.className = 'write-proposals d-none';
        proposalsHost.dataset.writing = 'proposals';
        body.appendChild(row);
        body.appendChild(proposalsHost);

        var writeMode = '', recorded = [], resultsNext = -1, proposals = [], asking = false;
        var writeTimer = null, lastActivity = 0;
        // Une passe refermée devient une plage à retranscrire (une demi-seconde au moins).
        var rec = WriteModes.writer({
            axis: axis,
            onArm: function () { renderRec(); },
            onDisarm: function (start, end) {
                if (end - start >= 0.5) { recorded.push([start, end]); lastActivity = Date.now(); }
                renderRec();
            },
        });

        /** Les plages à marquer sur les vues du temps : propositions, enregistrement en cours. */
        function showBands() {
            var bands = proposals.map(function (p) { return { start: p.start, end: p.end, color: PROPOSAL_BAND }; });
            if (rec.armedAt() != null) bands.push({ start: rec.armedAt(), end: null, color: WriteModes.BAND });
            ctx.emit('bands', { key: 'playback_writing', bands: bands });
        }
        function isPlaying() { return axis.playing() && axis.rate() > 0; }
        function renderRec() { recBadge.classList.toggle('d-none', rec.armedAt() == null); showBands(); }
        function wantedRanges() {
            if (writeMode === 'complement') {
                var t = axis.time(), lo = Math.max(0, t - 1), hi = t + COMPLEMENT_AHEAD;
                var empty = segs().filter(function (s) { return !(s.text || '').trim(); })
                    .map(function (s) { return [s.start_time || 0, s.end_time || 0]; });
                return Seg.gaps(segs(), axis.duration()).concat(empty)
                    .map(function (r) { return [Math.max(r[0], lo), Math.min(r[1], hi)]; })
                    .filter(function (r) { return r[1] - r[0] >= 1; });
            }
            return recorded.slice(-50);
        }
        function post(url, payload) {
            var App = global.WamaApp || {};
            return App.csrfFetch(url, App.csrfToken(), {
                method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
            });
        }
        function postWriteCursor(enabled) {
            if (!routes.write_cursor) return Promise.resolve();
            var payload = enabled ? { mode: writeMode, t: axis.time(), wanted: wantedRanges() } : { enabled: false };
            return post(routes.write_cursor, payload).catch(function () {});
        }
        function pollWriteResults() {
            // UNE demande à la fois : empilées (serveur lent), une première demande (`since=-1`) servie en retard
            // avançait le repère au-delà d'une prise déjà arrivée, qui se perdait (2026-12-29).
            if (!routes.write_results || asking) return;
            asking = true;
            fetch(routes.write_results + '?since=' + resultsNext, { credentials: 'same-origin',
                                                                        signal: AbortSignal.timeout(ANSWER_MS) })
                .then(function (r) { return r.json(); })
                .then(function (d) {
                    var fresh = resultsNext < 0 ? [] : (d.results || []);
                    resultsNext = d.next || 0;
                    fresh.forEach(function (res) {
                        lastActivity = Date.now();
                        recorded = recorded.filter(function (r) { return r[1] <= res.start || r[0] >= res.end; });
                        if (!res.words || !res.words.length) return;          // rien entendu : rien à écrire
                        if (res.mode === 'complement') applySpan(res);         // comble du vide : direct
                        else { proposals.push(res); renderProposals(); }
                    });
                })
                .catch(function () {})
                .then(function () { asking = false; });
        }
        function writeTick() {
            if (!writeMode) return;
            rec.tick();
            if (rec.armedAt() != null && axis.time() - rec.armedAt() >= WRITE_SLICE) rec.restart();
            var waiting = recorded.length && Date.now() - lastActivity < WAIT_RESULTS_MS;
            if (isPlaying() || waiting) postWriteCursor(true);
            pollWriteResults();
        }
        function setWriteMode(mode) {
            rec.disarm();
            var was = writeMode;
            writeMode = mode || '';
            rec.setMode(writeMode);              // Complément n'est pas un mode d'enregistrement
            if (writeMode && !writeTimer) writeTimer = setInterval(writeTick, 1000);
            if (!writeMode) {
                if (writeTimer) { clearInterval(writeTimer); writeTimer = null; }
                recorded = [];
                if (was) postWriteCursor(false);
            }
            if (resultsNext < 0) pollWriteResults();
            if (writeSel.value !== writeMode) writeSel.value = writeMode;
        }
        /** Une plage transcrite remplace ce qui s'y disait, ou remplit un blanc (`replace_span`). */
        function applySpan(res) {
            var s = segs(), span = Seg.spanOf(s, res.start, res.end);
            var neighbour = s[span.first] || s[span.first - 1];
            return Seg.applyRetime({ url: routes.retime, segments: s, first: span.first, count: span.count,
                                     body: { op: 'replace', start: res.start, end: res.end, words: res.words,
                                             speaker_id: neighbour ? (neighbour.speaker_id || '') : '' },
                                     edit: edit, toast: toast });
        }
        function renderProposals() {
            proposalsHost.classList.toggle('d-none', !proposals.length);
            var fmt = Axis.formatTime;
            proposalsHost.innerHTML = proposals.map(function (p) {
                return '<div class="wp-item" data-id="' + p.id + '">' +
                    '<span class="wp-time">' + fmt(p.start) + '–' + fmt(p.end) + '</span>' +
                    '<span class="wp-text" title="' + global.WamaApp.escapeHtml(p.text) + '">' + global.WamaApp.escapeHtml(p.text) + '</span>' +
                    '<button class="btn btn-sm btn-success py-0 px-2 wp-accept" title="Remplacer le texte de cette plage">' +
                    '<i class="fas fa-check"></i></button>' +
                    '<button class="btn btn-sm btn-outline-secondary py-0 px-2 wp-reject" title="Garder le texte actuel">' +
                    '<i class="fas fa-xmark"></i></button></div>';
            }).join('');
            showBands();
        }
        function dropProposal(id) {
            proposals = proposals.filter(function (p) { return p.id !== id; });
            renderProposals();
        }
        writeSel.addEventListener('change', function () { setWriteMode(writeSel.value); writeSel.blur(); });
        proposalsHost.addEventListener('click', function (e) {
            var item = e.target.closest('.wp-item'); if (!item) return;
            var id = parseInt(item.dataset.id, 10);
            var p = proposals.filter(function (x) { return x.id === id; })[0]; if (!p) return;
            if (e.target.closest('.wp-accept')) applySpan(p).then(function (ok) { if (ok) dropProposal(id); });
            else if (e.target.closest('.wp-reject')) dropProposal(id);
            else axis.playFrom(p.start);                                     // écouter
        });
        // L'arrêt de la lecture AVANT (pause, fin, passage en arrière) referme la plage : `rec`.

        // ── Clavier : R (Touch / Latch) ; Échap rend le clavier quand il est à la brique ──────
        // Par le clavier commun (`WamaKeys`) : Échap à une saisie de la brique (son choix de mode
        // compris), quand elle a la main ; R, prioritaire de la page, jamais pendant une saisie.
        global.WamaKeys.register({ owner: 'playback_writing', scope: 'brick', root: body, typing: ['Escape'],
                                   handle: function (e) {
            var a = e.target;
            // Une saisie (la règle du module) ou une liste (son choix de mode).
            if (e.key !== 'Escape' || !a || !(global.WamaKeys.typing(a) || (a.matches && a.matches('select')))) return false;
            a.blur();
            return true;
        } });
        global.WamaKeys.register({ owner: 'playback_writing', scope: 'page', handle: function (e) {
            // L'ACTION de la frappe, lue à la table de la brique (`WamaKeys.action`, 2026-11-12).
            if (global.WamaKeys.action(e, 'playback_writing', WRITING_KEYS) !== 'record') return false;
            if (writeMode !== 'touch' && writeMode !== 'latch') return false;
            if (!e.repeat) rec.touch();
            return true;
        },
        // Touch : relâcher R ferme la plage — le relâché vient du clavier commun, à celui qui a
        // pris l'appui (2026-11-12 ; la brique écoutait le `keyup` de la page de son côté).
        up: function () { rec.release(); } });

        return {
            help: 'Écriture à la lecture : une proposition se clique pour l’écouter, ✓ remplace la plage, ✗ la refuse',
        };
    }

    // `rowWidth` : épinglée à côté d'un autre panneau (le transport), un menu n'a pas besoin de la
    // ligne entière (2026-10-27, Fabien) — seule sur sa ligne, elle la remplit.
    global.WamaSurface.registerBrick('playback_writing', { title: 'Écriture à la lecture', mount: mount,
                                                          rowWidth: '17rem' });
})(window);
