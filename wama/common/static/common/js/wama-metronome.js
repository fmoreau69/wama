/**
 * wama-metronome.js — le MÉTRONOME : une VUE de l'axe qui fait entendre ses temps (2026-12-05,
 * Fabien : « il faudra rajouter un métronome accessible partout où il y a de la lecture »,
 * `ROUTE §10.7`). Même place que la boucle : il ne connaît aucun lecteur, il écoute l'AXE
 * (`wama-axis.js`) — ses temps (`axis.beats`), sa lecture, sa vitesse, son volume —, et le
 * transport commun en monte le bouton sur TOUT transport (`wama-transport.js`), MONTRÉ pour la
 * musique seulement (`offered`, 2026-12-09).
 *
 * Les temps viennent de ce que WAMA sait : la grille qu'une vue pose sur l'axe (la partition et
 * ses repères de mesure, `brick-score-view.js`), sinon le TEMPO RÉGLÉ (décision de Fabien, le
 * même jour : « Tempo réglable », battements par minute et temps par mesure, compté depuis le
 * début de l'axe), qu'on donne au champ ou en TAPANT le rythme (« avec un tap tempo pour
 * simplifier le réglage », `tapTempo`). Le premier temps d'une mesure est accentué.
 *
 * Un OUTIL À PART ENTIÈRE (2026-12-06, Fabien : « une brique fonctionnelle autonome dans le
 * commun […] flexible et paramétrable. Permettre d'ajouter des sons de métronome, un battement
 * cardiaque pourrait alors y être employé. Permettre de sous-diviser les pulsations dans un sens
 * comme dans un autre, suivre la signature rythmique d'une partition […] qu'il ait sa propre
 * brique UI ») — ses RÉGLAGES (`configure`) :
 *   `sound`    : un son DÉCLARÉ (`SOUNDS` : clic, bois, bip, cœur) ou un son de la MÉDIATHÈQUE
 *                (`file: {url, name}`, choisi par la fenêtre commune `MediaPicker`) — un pour le
 *                premier temps, un pour les autres, un pour les subdivisions (`LEVELS`) ;
 *   `division` : ×2, ×3, ×4 entre deux temps, ou un temps sur 2, sur 4, compté depuis le premier
 *                temps de chaque mesure (`DIVISIONS`, `expand`) — la signature suivie est celle
 *                des temps que l'axe connaît (`down`, `WamaAxis.barBeats`) ;
 *   `level`    : son volume propre, sous celui de l'axe ;
 *   `source`   : CE qu'il bat — la grille qui vaut (défaut), une grille posée nommément
 *                (`axis.grids`), ou le tempo réglé même sous une grille (`WamaAxis.TEMPO_SOURCE`).
 * Le son, la division et le volume se GARDENT d'une page à l'autre (stockage du navigateur, comme
 * la palette des briques) ; la source est propre à l'axe (ses grilles meurent avec la page).
 * Son interface est une brique à elle (`panel`), que le transport ouvre depuis son bouton et
 * qu'une surface pose comme toute brique (`brick-metronome.js`).
 *
 * Les clics sont PROGRAMMÉS sur l'horloge du son (Web Audio), un peu en avance (`LOOKAHEAD`), à
 * partir du temps de l'axe : un battement d'écran n'est pas assez précis pour un clic, et les
 * avis de l'axe s'espacent sous charge. Une lecture qui saute (un saut, la boucle qui repart, une
 * coupe sautée) annule ce qui était programmé au-delà. En arrière, les temps se font entendre
 * aussi, dans l'ordre où on les traverse.
 *
 *   var m = WamaMetronome.forAxis(axis);   // une fois par axe (le transport s'en charge)
 *   m.tap();                               // une frappe (bouton « Tap », touche T) : le tempo réglé
 *   m.configure({ sound: 'heart', division: 2 });   // un réglage, gardé pour les pages suivantes
 *   WamaMetronome.panel(host, axis);       // son interface, n'importe où il y a un axe
 *   WamaMetronome.tapTempo([0, 500, 1000, 1500]);   // → 120 (instants des frappes, en ms)
 *   var tap = WamaMetronome.tapper(); tap(performance.now());   // → le tempo dès la 2ᵉ frappe
 */
(function (global) {
    'use strict';

    /** Avance de programmation (s d'horloge réelle) : plus large que l'écart entre deux avis de
     *  l'axe, même espacés (`MAX_SKIP` images à 60 Hz = 0,1 s). */
    var LOOKAHEAD = 0.25;
    /** Le niveau de chaque coup : le premier temps de la mesure, un temps, une subdivision. */
    var LEVELS = { down: 1, beat: 0.6, sub: 0.35 };
    /** Les SONS déclarés — un timbre synthétisé (aucun fichier à servir) : forme d'onde, hauteur
     *  par coup (Hz), durée (s) ; le CŒUR, deux coups sourds (« boum-boum ») dont la hauteur tombe.
     *  Un son de la médiathèque s'y ajoute par `configure({file})`. */
    var SOUNDS = [
        { key: 'click', label: 'Clic', wave: 'sine', hz: { down: 1760, beat: 1100, sub: 880 }, length: 0.04 },
        { key: 'wood', label: 'Bois', wave: 'triangle', hz: { down: 1300, beat: 950, sub: 760 }, length: 0.025 },
        { key: 'beep', label: 'Bip', wave: 'square', hz: { down: 1000, beat: 800, sub: 640 }, length: 0.06 },
        { key: 'heart', label: 'Cœur', heart: true },
    ];
    /** Le son d'un fichier de la médiathèque (`settings.file`). */
    var FILE_SOUND = 'file';
    /** Le clic d'avant (compatibilité : `CLICK.down.hz`…) — le premier son déclaré. */
    var CLICK = { down: { hz: 1760, level: LEVELS.down }, beat: { hz: 1100, level: LEVELS.beat },
                  length: 0.04, gain: 0.5 };
    /** Les deux coups du cœur : le premier (« boum ») au temps, le second 0,16 s après, plus doux. */
    var HEART = [{ at: 0, from: 70, to: 42, length: 0.13, level: 1 },
                 { at: 0.16, from: 82, to: 50, length: 0.10, level: 0.7 }];
    /** La DIVISION des temps : plus de 1, autant de coups entre deux temps ; moins de 1, un temps
     *  sur 1/d, compté depuis le premier temps de la mesure. */
    var DIVISIONS = [
        { value: 0.25, label: '1 temps sur 4' }, { value: 0.5, label: '1 temps sur 2' },
        { value: 1, label: 'Chaque temps' }, { value: 2, label: '×2 (croches)' },
        { value: 3, label: '×3 (triolets)' }, { value: 4, label: '×4 (doubles)' },
    ];
    /** Ce qu'on relit de part et d'autre de la fenêtre pour diviser (le temps suivant) ou compter
     *  depuis le premier temps de la mesure (s de média) : une mesure de 12 temps à 50 bpm. */
    var DIVISION_PAD = 16;
    var DEFAULTS = { sound: 'click', division: 1, level: 1, file: null };
    var STORE = 'wama.metronome';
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

    /** Une division ADMISE (`DIVISIONS`), sinon chaque temps. */
    function divisionOf(d) {
        d = Number(d);
        return DIVISIONS.some(function (x) { return x.value === d; }) ? d : 1;
    }

    /** Les coups d'une suite de temps `beats` (`{t, down}`, dans l'ordre) selon la `division` :
     *  `{t, down, sub}` — `sub` pour un coup ENTRE deux temps. Un temps sur n se compte depuis le
     *  dernier premier temps de mesure (sans aucun, depuis le premier temps de la suite) ; une
     *  subdivision partage l'écart jusqu'au temps SUIVANT (le dernier n'en a pas). Pur. */
    function expand(beats, division) {
        var d = divisionOf(division), list = beats || [], out = [];
        if (d < 1) {
            var every = Math.round(1 / d), k = -1;
            list.forEach(function (b) {
                k = b.down ? 0 : k + 1;
                if (k % every === 0) out.push({ t: b.t, down: !!b.down, sub: false });
            });
            return out;
        }
        list.forEach(function (b, i) {
            out.push({ t: b.t, down: !!b.down, sub: false });
            var next = list[i + 1];
            if (d > 1 && next && next.t > b.t) {
                for (var j = 1; j < d; j++) out.push({ t: b.t + (next.t - b.t) * j / d, down: false, sub: true });
            }
        });
        return out;
    }

    /** Ce qu'il faut programmer : les coups traversés entre `from` (exclu, sauf au départ) et
     *  l'horizon, dans le SENS de la lecture, avec leur délai (s d'horloge réelle) depuis `time`.
     *  `opts` : `{division, source}` (les réglages du métronome). `{beats: [{t, down, sub, delay}],
     *  until}` — pur, pour qu'un banc le joue. */
    function pending(axis, time, rate, from, horizon, opts) {
        opts = opts || {};
        var forward = rate > 0, to = time + (forward ? 1 : -1) * horizon * Math.abs(rate);
        var start = from == null ? time : from, eps = 1e-6;
        var division = divisionOf(opts.division), pad = division === 1 ? 0 : DIVISION_PAD;
        var lo = Math.min(start, to), hi = Math.max(start, to);
        var raw = axis.beats(Math.max(0, lo - pad), hi + pad, opts.source);
        var beats = (division === 1 ? raw.map(function (b) { return { t: b.t, down: b.down, sub: false }; })
                                    : expand(raw, division)).filter(function (b) {
            if (b.t < lo - eps || b.t > hi + eps) return false;
            if (forward) return from == null ? b.t >= start - eps : b.t > start + eps;
            return from == null ? b.t <= start + eps : b.t < start - eps;
        });
        if (!forward) beats.reverse();
        return {
            beats: beats.map(function (b) {
                return { t: b.t, down: b.down, sub: !!b.sub, delay: Math.max(0, (b.t - time) / rate) };
            }),
            until: to,
        };
    }

    /** Un écart entre le temps de l'axe et l'horloge réelle au-delà duquel la lecture a SAUTÉ (s) :
     *  une coupe passée, un média qui a retenu l'axe. Plus large qu'un battement d'écran. */
    var DRIFT = 0.05;

    // ── Les réglages, gardés d'une page à l'autre ──────────────────────────────────────────
    /** Des réglages ADMIS : un son déclaré (ou le fichier, s'il en a un), une division offerte, un
     *  volume entre 0 et 2 ; une valeur qui ne l'est pas garde celle d'avant (`before`). */
    function cleanSettings(raw, before) {
        raw = raw || {};
        before = before || DEFAULTS;
        var file = raw.file && raw.file.url ? { url: String(raw.file.url), name: String(raw.file.name || '') } : null;
        var soundOk = SOUNDS.some(function (x) { return x.key === raw.sound; }) || (raw.sound === FILE_SOUND && !!file);
        var division = Number(raw.division), level = Number(raw.level);
        var divisionOk = DIVISIONS.some(function (x) { return x.value === division; });
        var levelOk = raw.level !== null && raw.level !== '' && isFinite(level);
        return { sound: soundOk ? raw.sound : before.sound, division: divisionOk ? division : before.division,
                 level: levelOk ? Math.min(2, Math.max(0, level)) : before.level, file: file };
    }
    function stored() {
        try { return cleanSettings(JSON.parse(global.localStorage.getItem(STORE) || 'null')); }
        catch (e) { return cleanSettings(null); }
    }
    var settings = null, instances = [];
    function currentSettings() { if (!settings) settings = stored(); return settings; }

    /** Change les réglages (`patch`, une partie) : gardés, et dits à TOUS les métronomes de la page
     *  — un son choisi sur un transport vaut pour l'autre. */
    function configureAll(patch) {
        settings = cleanSettings(Object.assign({}, currentSettings(), patch || {}), currentSettings());
        try { global.localStorage.setItem(STORE, JSON.stringify(settings)); } catch (e) { /* mode privé */ }
        instances.forEach(function (m) { m.changed(); });
        return Object.assign({}, settings);
    }

    /** Les sons à proposer : les déclarés, puis le fichier choisi s'il y en a un. */
    function soundChoices() {
        var s = currentSettings(), list = SOUNDS.map(function (x) { return { key: x.key, label: x.label }; });
        if (s.file) list.push({ key: FILE_SOUND, label: 'Fichier : ' + (s.file.name || s.file.url) });
        return list;
    }

    /** Les fichiers de son décodés, par adresse (une promesse tant qu'il se décode). */
    var samples = {};
    function loadSample(ac, url) {
        if (samples[url]) return samples[url];
        samples[url] = { buffer: null };
        global.fetch(url, { credentials: 'same-origin' })
            .then(function (r) { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); })
            .then(function (data) {
                return new Promise(function (ok, ko) {
                    var p = ac.decodeAudioData(data, ok, ko);
                    if (p && p.then) p.then(ok, ko);
                });
            })
            .then(function (buf) { samples[url].buffer = buf; })
            .catch(function () { samples[url].failed = true; });
        return samples[url];
    }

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
        var ac = null, scheduled = null, lastTime = null, lastAt = null, voices = [], source = '';
        var listeners = [], lastState = null;

        function audio() {
            if (!ac || ac.state === 'closed') { try { ac = makeContext(); } catch (e) { ac = null; } }
            if (ac && ac.state === 'suspended' && ac.resume) {
                try { var resumed = ac.resume(); if (resumed && resumed.catch) resumed.catch(function () {}); }
                catch (e) { /* le geste suivant */ }
            }
            return ac;
        }
        /** Annule les coups programmés qui n'ont pas COMMENCÉ ; celui qui sonne finit : une
         *  partition regravée pendant la lecture (chaque interrogation du serveur la repose sur
         *  l'axe) ou un volume changé ne le coupent pas en plein son. */
        function silence() {
            var at = ac ? ac.currentTime : 0;
            voices = voices.filter(function (v) {
                if (v.when <= at) return true;
                try { v.node.stop(); } catch (e) { /* déjà fini */ }
                return false;
            });
            scheduled = null;
        }
        function keep(node, when) {
            voices.push({ node: node, when: when });
            if (node.addEventListener) node.addEventListener('ended', function () {
                voices = voices.filter(function (v) { return v.node !== node; });
            });
        }
        /** Un ton : une onde, une hauteur qui peut tomber (`to`), une enveloppe qui s'éteint. */
        function tone(when, wave, hz, to, length, level) {
            var osc = ac.createOscillator(), gain = ac.createGain();
            osc.type = wave;
            osc.frequency.value = hz;
            if (to && osc.frequency.setValueAtTime && osc.frequency.exponentialRampToValueAtTime) {
                osc.frequency.setValueAtTime(hz, when);
                osc.frequency.exponentialRampToValueAtTime(to, when + length);
            }
            gain.gain.setValueAtTime(level, when);
            gain.gain.exponentialRampToValueAtTime(0.0001, when + length);
            osc.connect(gain); gain.connect(ac.destination);
            osc.start(when); osc.stop(when + length);
            keep(osc, when);
        }
        /** Un coup (`kind` : down, beat, sub) du son réglé, au volume `level`. */
        function strike(when, kind, level) {
            var s = currentSettings(), v = level * LEVELS[kind];
            if (s.sound === FILE_SOUND && s.file) {
                var sample = loadSample(ac, s.file.url);
                if (sample.buffer) {
                    var src = ac.createBufferSource(), gain = ac.createGain();
                    src.buffer = sample.buffer;
                    gain.gain.setValueAtTime(v, when);
                    src.connect(gain); gain.connect(ac.destination);
                    src.start(when);
                    keep(src, when);
                    return;
                }
                // Pas encore décodé (ou illisible) : le clic, plutôt que le silence.
            }
            var sound = SOUNDS.filter(function (x) { return x.key === s.sound; })[0] || SOUNDS[0];
            if (sound.heart) {
                // Une subdivision n'est qu'un coup sourd ; un temps, les deux.
                (kind === 'sub' ? HEART.slice(0, 1) : HEART).forEach(function (h) {
                    tone(when + h.at, 'sine', h.from, h.to, h.length, v * h.level);
                });
                return;
            }
            tone(when, sound.wave, sound.hz[kind], null, sound.length, v);
        }
        function play(st) {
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
            var s = currentSettings();
            var level = st.muted ? 0 : CLICK.gain * s.level * (st.volume == null ? 1 : st.volume);
            var due = pending(axis, st.time, st.rate, scheduled, LOOKAHEAD,
                              { division: s.division, source: sourceKey() });
            if (level > 0) due.beats.forEach(function (b) {
                strike(ac.currentTime + b.delay, b.sub ? 'sub' : (b.down ? 'down' : 'beat'), level);
            });
            scheduled = due.until;
        }
        axis.subscribe(function (st) { lastState = st; play(st); });

        /** La source CHOISIE si elle existe encore sur l'axe (une grille retirée rend la règle
         *  commune), sinon '' — la grille qui vaut, sinon le tempo réglé. */
        function sourceKey() {
            var Axis = global.WamaAxis || {};
            if (!source) return '';
            if (source === Axis.TEMPO_SOURCE) return source;
            var grids = axis.grids ? axis.grids() : [];
            return grids.some(function (g) { return g.owner === source; }) ? source : '';
        }
        /** Ce qu'il bat, en clair : `{key, label, tempo}` — `tempo` vrai quand c'est le tempo
         *  réglé (ses champs se montrent alors). */
        function beating() {
            var key = sourceKey(), Axis = global.WamaAxis || {};
            if (key === Axis.TEMPO_SOURCE) return { key: key, label: 'tempo réglé', tempo: true };
            var grids = axis.grids ? axis.grids() : [];
            var g = key ? grids.filter(function (x) { return x.owner === key; })[0] : grids[grids.length - 1];
            return g ? { key: key, label: 'temps de ' + g.from, tempo: false } : { key: key, label: 'tempo réglé', tempo: true };
        }
        /** Les sources à proposer : la règle commune, chaque grille posée, le tempo réglé. */
        function sources() {
            var Axis = global.WamaAxis || {};
            var list = [{ key: '', label: 'Automatique (ce que la page pose)' }];
            (axis.grids ? axis.grids() : []).forEach(function (g) {
                list.push({ key: g.owner, label: 'Temps de ' + g.from });
            });
            list.push({ key: Axis.TEMPO_SOURCE, label: 'Tempo réglé' });
            return list;
        }
        /** Un réglage a changé : ce qui était programmé l'était avec l'ancien, et les vues le disent. */
        function changed() {
            silence();
            if (lastState) play(Object.assign({}, lastState, { reason: 'settings' }));
            listeners.forEach(function (fn) { try { fn(); } catch (e) { /* une vue */ } });
        }
        // Taper le tempo : UNE suite de frappes par axe, que le bouton « Tap » du transport et la
        // touche T (`tap_tempo`, `wama-axis.js`) partagent — deux frappes, une de chaque, comptent.
        var taps = tapper();
        function tap(at) {
            var bpm = taps(at == null ? now() : Number(at));
            if (bpm) axis.setTempo({ bpm: Math.round(bpm) });
            return bpm;
        }
        /** Faire entendre le son réglé, hors lecture : une mesure de quatre temps et la division. */
        function preview() {
            if (!audio()) return;
            var s = currentSettings(), t0 = ac.currentTime + 0.05, beat = 0.5;
            var demo = expand([0, 1, 2, 3, 4].map(function (k) { return { t: k * beat, down: k % 4 === 0 }; }), s.division);
            demo.filter(function (b) { return b.t < 4 * beat; }).forEach(function (b) {
                strike(t0 + b.t, b.sub ? 'sub' : (b.down ? 'down' : 'beat'), CLICK.gain * s.level);
            });
        }
        var self = {
            silence: silence, tap: tap, preview: preview, sources: sources, beating: beating,
            changed: changed,
            settings: function () { return Object.assign({ source: source }, currentSettings()); },
            /** Un réglage : `source` est propre à l'axe, le reste vaut pour toute la page et se garde. */
            configure: function (patch) {
                patch = Object.assign({}, patch || {});
                if ('source' in patch) { source = String(patch.source || ''); delete patch.source; }
                if (Object.keys(patch).length) return configureAll(patch);
                changed();
                return self.settings();
            },
            /** Être prévenu d'un réglage changé (une vue du métronome se redessine). */
            onChange: function (fn) {
                listeners.push(fn);
                return function () { listeners = listeners.filter(function (f) { return f !== fn; }); };
            },
        };
        instances.push(self);
        axis.__metronome = self;
        return self;
    }

    /** Son ICÔNE, déclarée une fois (2026-12-09, Fabien : « un icône métronome comme partout » — le
     *  tambour d'avant se confondait avec une piste de percussions, et la police d'icônes servie
     *  n'a pas de métronome) : le corps, la fenêtre, le balancier et son poids, à la couleur du
     *  texte. Le bouton du transport, celui du panneau et le menu la montrent. */
    var ICON = '<svg class="wama-metronome-icon" viewBox="0 0 24 24" width="1em" height="1em" fill="none" '
             + 'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
             + 'style="vertical-align:-.125em" aria-hidden="true">'
             + '<path d="M9.5 3h5l4.5 18h-14z"/><path d="M7.4 15h9.2"/><path d="M12 18 17.5 5.5"/>'
             + '<path d="M14.2 10.2h2.6"/></svg>';

    /** Le métronome s'OFFRE-t-il sur cet axe (2026-12-09, Fabien : « ne l'afficher que pour ce qui
     *  est musical […] on le masque plutôt que le désactiver ») ? Quand ce qu'on lit est de la
     *  musique — une vue y a posé sa grille de temps (une partition, les mesures d'un morceau
     *  analysé : `axis.grids`) —, ou tant qu'il bat (il s'arrête où on l'a lancé). Ce que le
     *  transport et la zone temporelle montrent d'eux-mêmes ; une brique « Métronome » posée sur une
     *  page reste, c'est un choix. */
    function offered(axis) {
        if (!axis) return false;
        return !!((axis.grids && axis.grids().length) || (axis.metronome && axis.metronome()));
    }

    // ── Son interface ──────────────────────────────────────────────────────────────────────
    function el(tag, cls, attrs) {
        var e = global.document.createElement(tag);
        if (cls) e.className = cls;
        Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
        return e;
    }
    function fill(select, options, value) {
        select.innerHTML = '';
        options.forEach(function (o) {
            var opt = global.document.createElement('option');
            opt.value = String(o.key != null ? o.key : o.value);
            opt.textContent = o.label;
            select.appendChild(opt);
        });
        select.value = String(value);
    }

    /** Le TEMPO RÉGLÉ : le champ des battements par minute, les temps par mesure et « Tap » — UNE
     *  construction, que le transport et le panneau montent (`attr` : l'attribut qui nomme chaque
     *  commande, `data-transport` ou `data-metronome`). `refresh(show)` : montrés ou non, et les
     *  valeurs de l'axe (hors du champ qu'on est en train de taper). */
    function tempoControls(axis, attr) {
        attr = attr || 'data-metronome';
        var bounds = global.WamaAxis.TEMPO_BOUNDS, metro = forAxis(axis);
        var box = el('span', 'wama-transport-tempo', {}); box.setAttribute(attr, 'tempo');
        box.hidden = true;
        var bpm = el('input', 'form-control form-control-sm wama-transport-bpm',
                     { type: 'number', min: String(bounds.bpm[0]), max: String(bounds.bpm[1]), step: '1',
                       title: 'Tempo : battements par minute', 'aria-label': 'Tempo' });
        bpm.setAttribute(attr, 'bpm');
        var perBar = el('select', 'form-select form-select-sm wama-transport-per-bar',
                        { title: 'Temps par mesure (le premier est accentué)' });
        perBar.setAttribute(attr, 'per-bar');
        var counts = [];
        for (var n = bounds.perBar[0]; n <= bounds.perBar[1]; n++) counts.push({ value: n, label: n + ' t.' });
        fill(perBar, counts, axis.tempo().perBar);
        var tapBtn = el('button', 'btn btn-sm btn-outline-emphasis',
                        { type: 'button', title: 'Taper le tempo : cliquer en mesure, au moins deux fois' });
        tapBtn.setAttribute(attr, 'tap');
        tapBtn.innerHTML = ' Tap';
        box.appendChild(bpm);
        box.appendChild(el('span', 'text-body-secondary small')).textContent = 'bpm';
        box.appendChild(perBar);
        box.appendChild(tapBtn);
        bpm.addEventListener('change', function () { axis.setTempo({ bpm: Number(bpm.value) }); });
        perBar.addEventListener('change', function () { axis.setTempo({ perBar: Number(perBar.value) }); });
        // La suite de frappes de l'axe (`forAxis(axis).tap`), celle de la touche T.
        tapBtn.addEventListener('click', function () { metro.tap(); });
        return {
            node: box, bpm: bpm, perBar: perBar, tap: tapBtn,
            refresh: function (show) {
                var t = axis.tempo();
                box.hidden = !show;
                if (global.document.activeElement !== bpm) bpm.value = String(t.bpm);
                perBar.value = String(t.perBar);
            },
        };
    }

    /** Le PANNEAU du métronome — sa brique d'interface, montable partout où il y a un axe : le
     *  mettre en marche, choisir ce qu'il bat, le tempo réglé quand c'est lui, le son (déclaré ou
     *  de la médiathèque, à écouter), la division et le volume. `{node, refresh, destroy}`. */
    function panel(host, axis, opts) {
        opts = opts || {};
        var metro = forAxis(axis), doc = global.document;
        var root = el('div', 'wama-metronome', { 'data-metronome': 'panel' });
        function row(label, control) {
            var r = el('div', 'wama-metronome-row');
            var l = el('label', 'form-label small mb-0');
            l.textContent = label;
            r.appendChild(l); r.appendChild(control);
            root.appendChild(r);
            return r;
        }
        var toggle = el('button', 'btn btn-sm btn-outline-emphasis',
                        { type: 'button', 'data-metronome': 'toggle', 'aria-pressed': 'false', title: 'Métronome (Maj+M)' });
        toggle.innerHTML = ICON + ' <span>Métronome</span>';
        var head = el('div', 'wama-metronome-row');
        head.appendChild(toggle);
        var status = el('span', 'small text-body-secondary', { 'data-metronome': 'status' });
        head.appendChild(status);
        root.appendChild(head);

        var sourceSel = el('select', 'form-select form-select-sm', { 'data-metronome': 'source', 'aria-label': 'Ce qu\'il bat' });
        row('Bat', sourceSel);
        var tempo = tempoControls(axis, 'data-metronome');
        var tempoRow = row('Tempo', tempo.node);

        var soundSel = el('select', 'form-select form-select-sm', { 'data-metronome': 'sound', 'aria-label': 'Son' });
        var soundBox = el('span', 'wama-metronome-inline');
        soundBox.appendChild(soundSel);
        var listen = el('button', 'btn btn-sm btn-outline-emphasis',
                        { type: 'button', 'data-metronome': 'preview', title: 'Écouter le son et la division' });
        listen.innerHTML = '<i class="fas fa-volume-high"></i>';
        soundBox.appendChild(listen);
        var pick = null;
        if (global.MediaPicker && global.ML_LIST_URL) {
            pick = el('button', 'btn btn-sm btn-outline-emphasis',
                      { type: 'button', 'data-metronome': 'pick-sound', title: 'Un son de la médiathèque' });
            pick.innerHTML = '<i class="fas fa-folder-open"></i>';
            soundBox.appendChild(pick);
        }
        row('Son', soundBox);
        var divSel = el('select', 'form-select form-select-sm', { 'data-metronome': 'division', 'aria-label': 'Division' });
        row('Division', divSel);
        var level = el('input', 'form-range', { type: 'range', min: '0', max: '2', step: '0.05',
                                                'data-metronome': 'level', 'aria-label': 'Volume du métronome' });
        row('Volume', level);

        toggle.addEventListener('click', function () { axis.toggleMetronome(); });
        sourceSel.addEventListener('change', function () { metro.configure({ source: sourceSel.value }); });
        soundSel.addEventListener('change', function () { metro.configure({ sound: soundSel.value }); metro.preview(); });
        divSel.addEventListener('change', function () { metro.configure({ division: Number(divSel.value) }); metro.preview(); });
        level.addEventListener('change', function () { metro.configure({ level: Number(level.value) }); });
        listen.addEventListener('click', function () { metro.preview(); });
        if (pick) pick.addEventListener('click', function () {
            global.MediaPicker.open({
                type: 'audio', sources: 'all',
                onPick: function (asset) {
                    if (!asset || !asset.file_url) return;
                    metro.configure({ sound: FILE_SOUND, file: { url: asset.file_url, name: asset.name || '' } });
                    metro.preview();
                },
            });
        });

        var shown = null;
        function refresh() {
            var s = metro.settings(), b = metro.beating(), on = axis.metronome();
            var key = [on, b.key, b.label, s.sound, s.division, s.level, s.file && s.file.url,
                       (axis.grids ? axis.grids() : []).map(function (g) { return g.owner; }).join('|')].join(':');
            if (key !== shown) {
                shown = key;
                toggle.classList.toggle('active', on);
                toggle.setAttribute('aria-pressed', on ? 'true' : 'false');
                status.textContent = (on ? 'bat les ' : 'battrait les ') + b.label;
                fill(sourceSel, metro.sources(), s.source || '');
                if (sourceSel.value !== (s.source || '')) sourceSel.value = '';
                fill(soundSel, soundChoices(), s.sound);
                fill(divSel, DIVISIONS, s.division);
                if (doc.activeElement !== level) level.value = String(s.level);
            }
            tempoRow.hidden = !b.tempo;
            tempo.refresh(b.tempo);
        }
        var offAxis = axis.subscribe(function (st) { if (st.reason !== 'tick') refresh(); });
        var offMetro = metro.onChange(refresh);
        refresh();
        if (host) host.appendChild(root);
        return {
            node: root, refresh: refresh,
            destroy: function () {
                if (typeof offAxis === 'function') offAxis();
                offMetro();
                if (root.parentNode) root.parentNode.removeChild(root);
            },
        };
    }

    /** Le BOUTON qui ouvre le panneau dans un menu déroulant (Bootstrap ; un clic dehors le
     *  ferme, un clic dedans non) — `opts.attr` / `opts.name` : l'attribut qui le nomme ;
     *  `opts.split` : la flèche seule, à côté d'un bouton du métronome qui existe déjà (le
     *  transport), sinon un tambour (la zone temporelle d'un média). Le panneau se construit au
     *  premier clic ; le menu se place hors des boîtes qui rognent (`strategy: fixed`). */
    function menu(axis, opts) {
        opts = opts || {};
        var wrap = el('span', 'dropdown wama-metronome-menu');
        // Montré pour la musique seulement (`offered`), comme le bouton du transport.
        function follow() { wrap.hidden = !offered(axis); }
        if (axis && axis.subscribe) axis.subscribe(function (st) { if (st.reason !== 'tick') follow(); });
        follow();
        var btn = el('button', 'btn btn-sm btn-outline-emphasis dropdown-toggle'
                     + (opts.split ? ' dropdown-toggle-split' : ''),
                     { type: 'button', title: 'Réglages du métronome', 'aria-label': 'Réglages du métronome',
                       'aria-expanded': 'false', 'data-bs-toggle': 'dropdown', 'data-bs-auto-close': 'outside',
                       'data-bs-popper-config': '{"strategy":"fixed"}' });
        btn.setAttribute(opts.attr || 'data-metronome', opts.name || 'menu');
        if (!opts.split) btn.innerHTML = ICON;
        var box = el('div', 'dropdown-menu p-2 wama-metronome-dropdown');
        wrap.appendChild(btn);
        wrap.appendChild(box);
        var built = null;
        function build() { if (!built) built = panel(box, axis); }
        // Ouvert par Bootstrap (`data-bs-toggle`) : son écouteur délégué est posé sur le document en
        // phase de CAPTURE, il entend donc le clic même dans une zone qui arrête la propagation des
        // siens (la zone temporelle, sous une card). ⚠ Ne pas le rebasculer ici : vu au navigateur le
        // 2026-12-06, un `toggle()` de plus refermait le menu dans le même clic. Ici, seulement le
        // panneau construit avant l'ouverture, et le clic gardé pour soi.
        btn.addEventListener('show.bs.dropdown', build);
        btn.addEventListener('click', function (e) {
            build();
            if (e && e.stopPropagation) e.stopPropagation();
        });
        return wrap;
    }

    global.WamaMetronome = {
        forAxis: forAxis, tapTempo: tapTempo, tapper: tapper, pending: pending, expand: expand,
        panel: panel, tempoControls: tempoControls, menu: menu, offered: offered, ICON: ICON,
        LOOKAHEAD: LOOKAHEAD, CLICK: CLICK, LEVELS: LEVELS, SOUNDS: SOUNDS, DIVISIONS: DIVISIONS,
        FILE_SOUND: FILE_SOUND,
    };
})(window);
