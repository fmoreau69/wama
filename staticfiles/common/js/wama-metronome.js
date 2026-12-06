/**
 * wama-metronome.js — le MÉTRONOME : une VUE de l'axe qui fait entendre ses temps (2026-12-05,
 * Fabien : « il faudra rajouter un métronome accessible partout où il y a de la lecture »,
 * `ROUTE §10.7`). Même place que la boucle : il ne connaît aucun lecteur, il écoute l'AXE
 * (`wama-axis.js`) — ses temps (`axis.beats`), sa lecture, sa vitesse, son volume —, et le
 * transport commun en monte le bouton sur TOUT transport (`wama-transport.js`).
 *
 * Les temps viennent de ce que WAMA sait : la grille qu'une vue pose sur l'axe (la partition et
 * ses repères de mesure, `brick-score-view.js`), sinon le TEMPO RÉGLÉ (décision de Fabien, le
 * même jour : « Tempo réglable », battements par minute et temps par mesure, compté depuis le
 * début de l'axe), qu'on donne au champ ou en TAPANT le rythme (« avec un tap tempo pour
 * simplifier le réglage », `tapTempo`). Le premier temps d'une mesure est accentué.
 *
 * Les clics sont PROGRAMMÉS sur l'horloge du son (Web Audio), un peu en avance (`LOOKAHEAD`), à
 * partir du temps de l'axe : un battement d'écran n'est pas assez précis pour un clic, et les
 * avis de l'axe s'espacent sous charge. Une lecture qui saute (un saut, la boucle qui repart, une
 * coupe sautée) annule ce qui était programmé au-delà. En arrière, les temps se font entendre
 * aussi, dans l'ordre où on les traverse.
 *
 *   var m = WamaMetronome.forAxis(axis);   // une fois par axe (le transport s'en charge)
 *   m.tap();                               // une frappe (bouton « Tap », touche T) : le tempo réglé
 *   WamaMetronome.tapTempo([0, 500, 1000, 1500]);   // → 120 (instants des frappes, en ms)
 *   var tap = WamaMetronome.tapper(); tap(performance.now());   // → le tempo dès la 2ᵉ frappe
 */
(function (global) {
    'use strict';

    /** Avance de programmation (s d'horloge réelle) : plus large que l'écart entre deux avis de
     *  l'axe, même espacés (`MAX_SKIP` images à 60 Hz = 0,1 s). */
    var LOOKAHEAD = 0.25;
    /** Un clic : hauteur (Hz), durée (s), niveau ; le premier temps de la mesure plus haut et plus fort. */
    var CLICK = { down: { hz: 1760, level: 1 }, beat: { hz: 1100, level: 0.6 }, length: 0.04, gain: 0.5 };
    /** Tap tempo : deux frappes séparées de plus de `TAP_RESET_MS` recommencent la mesure ; au plus
     *  `TAP_KEEP` frappes comptent (le tempo suit qui ralentit ou accélère). */
    var TAP_RESET_MS = 2000, TAP_KEEP = 8;

    /** Le tempo (battements par minute, au dixième) de frappes `taps` (ms, dans l'ordre) : l'écart
     *  MOYEN des dernières, depuis la dernière pause. null sous deux frappes. */
    function tapTempo(taps) {
        var kept = [];
        (taps || []).forEach(function (t) {
            t = Number(t);
            if (!isFinite(t)) return;
            if (kept.length && (t - kept[kept.length - 1] > TAP_RESET_MS || t <= kept[kept.length - 1])) kept = [];
            kept.push(t);
        });
        kept = kept.slice(-TAP_KEEP);
        if (kept.length < 2) return null;
        var mean = (kept[kept.length - 1] - kept[0]) / (kept.length - 1);
        return mean > 0 ? Math.round(600000 / mean) / 10 : null;
    }

    /** Une suite de frappes : chaque appel (l'instant, ms) rend le tempo, ou null. */
    function tapper() {
        var taps = [];
        return function (at) {
            taps.push(Number(at));
            if (taps.length > TAP_KEEP * 4) taps = taps.slice(-TAP_KEEP);
            return tapTempo(taps);
        };
    }

    /** Ce qu'il faut programmer : les temps traversés entre `from` (exclu, sauf au départ) et
     *  l'horizon, dans le SENS de la lecture, avec leur délai (s d'horloge réelle) depuis `time`.
     *  `{beats: [{t, down, delay}], until}` — pur, pour qu'un banc le joue. */
    function pending(axis, time, rate, from, horizon) {
        var forward = rate > 0, to = time + (forward ? 1 : -1) * horizon * Math.abs(rate);
        var start = from == null ? time : from, eps = 1e-6;
        var beats = axis.beats(start, to).filter(function (b) {
            if (forward) return from == null ? b.t >= start - eps : b.t > start + eps;
            return from == null ? b.t <= start + eps : b.t < start - eps;
        });
        if (!forward) beats.reverse();
        return {
            beats: beats.map(function (b) { return { t: b.t, down: b.down, delay: Math.max(0, (b.t - time) / rate) }; }),
            until: to,
        };
    }

    /** Un écart entre le temps de l'axe et l'horloge réelle au-delà duquel la lecture a SAUTÉ (s) :
     *  une coupe passée, un média qui a retenu l'axe. Plus large qu'un battement d'écran. */
    var DRIFT = 0.05;

    /** Le son de l'axe : abonné à `axis`, une fois par axe. `opts.context` : une fabrique de
     *  contexte audio (un banc en donne une fausse) — sinon LE contexte de la page
     *  (`WamaApp.audioContext`, partagé avec la voix et les sons de notification) ; `opts.now` :
     *  l'horloge réelle (ms). */
    function forAxis(axis, opts) {
        if (axis.__metronome) return axis.__metronome;
        opts = opts || {};
        var makeContext = opts.context || function () {
            if (global.WamaApp && global.WamaApp.audioContext) return global.WamaApp.audioContext();
            var Ctx = global.AudioContext || global.webkitAudioContext;
            return Ctx ? new Ctx() : null;
        };
        var now = opts.now || function () { return global.performance ? global.performance.now() : Date.now(); };
        var ac = null, scheduled = null, lastTime = null, lastAt = null, voices = [];

        function audio() {
            if (!ac || ac.state === 'closed') { try { ac = makeContext(); } catch (e) { ac = null; } }
            if (ac && ac.state === 'suspended' && ac.resume) {
                try { var resumed = ac.resume(); if (resumed && resumed.catch) resumed.catch(function () {}); }
                catch (e) { /* le geste suivant */ }
            }
            return ac;
        }
        /** Annule les clics programmés qui n'ont pas COMMENCÉ ; celui qui sonne finit (4 centièmes) :
         *  une partition regravée pendant la lecture (chaque interrogation du serveur la repose sur
         *  l'axe) ou un volume changé ne le coupent pas en plein son. */
        function silence() {
            var at = ac ? ac.currentTime : 0;
            voices = voices.filter(function (v) {
                if (v.when <= at) return true;
                try { v.osc.stop(); } catch (e) { /* déjà fini */ }
                return false;
            });
            scheduled = null;
        }
        function click(when, down, level) {
            var tone = down ? CLICK.down : CLICK.beat;
            var osc = ac.createOscillator(), gain = ac.createGain();
            osc.frequency.value = tone.hz;
            gain.gain.setValueAtTime(tone.level * level, when);
            gain.gain.exponentialRampToValueAtTime(0.0001, when + CLICK.length);
            osc.connect(gain); gain.connect(ac.destination);
            osc.start(when); osc.stop(when + CLICK.length);
            voices.push({ osc: osc, when: when });
            if (osc.addEventListener) osc.addEventListener('ended', function () {
                voices = voices.filter(function (v) { return v.osc !== osc; });
            });
        }

        axis.subscribe(function (st) {
            var at = now();
            if (!st.metronome || !st.playing || !st.rate) { silence(); lastTime = st.time; lastAt = at; return; }
            // Une lecture qui a SAUTÉ (un saut, la boucle, une coupe passée, un média qui l'a retenue,
            // un autre tempo) : ce qui était programmé ne vaut plus. Le temps de l'axe se juge contre
            // l'horloge réelle — une coupe courte ne se voit à rien d'autre.
            var expected = lastTime == null ? null : lastTime + (at - lastAt) / 1000 * st.rate;
            var jumped = st.reason !== 'tick' || expected == null || Math.abs(st.time - expected) > DRIFT;
            if (jumped) silence();
            lastTime = st.time; lastAt = at;
            if (!audio()) return;
            var level = st.muted ? 0 : CLICK.gain * (st.volume == null ? 1 : st.volume);
            var due = pending(axis, st.time, st.rate, scheduled, LOOKAHEAD);
            if (level > 0) due.beats.forEach(function (b) { click(ac.currentTime + b.delay, b.down, level); });
            scheduled = due.until;
        });
        // Taper le tempo : UNE suite de frappes par axe, que le bouton « Tap » du transport et la
        // touche T (`tap_tempo`, `wama-axis.js`) partagent — deux frappes, une de chaque, comptent.
        var taps = tapper();
        function tap(at) {
            var bpm = taps(at == null ? now() : Number(at));
            if (bpm) axis.setTempo({ bpm: Math.round(bpm) });
            return bpm;
        }
        axis.__metronome = { silence: silence, tap: tap };
        return axis.__metronome;
    }

    global.WamaMetronome = {
        forAxis: forAxis, tapTempo: tapTempo, tapper: tapper, pending: pending,
        LOOKAHEAD: LOOKAHEAD, CLICK: CLICK,
    };
})(window);
