/**
 * wama-write-modes.js — LES MODES D'ÉCRITURE pendant la lecture (`WamaWriteModes`, 2026-12-07,
 * `ROUTE §10.7.15` marche 3) : Touch, Latch, Write, ceux d'automation des stations audio. UNE
 * conduite pour toute brique qui écrit pendant qu'on écoute — l'écriture d'un texte à la lecture
 * (`surfaces/brick-playback-writing.js`, d'où elle est sortie telle quelle) et les réglages qui
 * varient dans le temps (`surfaces/brick-item-settings.js`). Jamais un second jeu de modes : les
 * noms sont ceux que le serveur déclare (`utils/setting_tracks.WRITE_PASS_MODES`), tenus égaux par
 * un test sous V8. Ex-`wama-recording.js` (`WamaRecording`) : renommée le 2026-12-07 (Fabien) — le
 * mot « Recording » est réservé à l'enregistrement de DONNÉES (webcam, micro, capteurs : une app
 * à venir), et cette conduite n'enregistre rien, elle ÉCRIT pendant la lecture.
 *
 * Une PASSE s'arme et se referme sur l'axe partagé (`WamaAxis`), seulement pendant une lecture en
 * avant :
 *   • Touch — armée quand on TOUCHE la commande (la touche R maintenue, le curseur d'un réglage
 *             tenu), refermée quand on la lâche ;
 *   • Latch — armée quand on la touche, refermée à l'arrêt de la lecture ;
 *   • Write — armée pendant toute la lecture.
 * L'arrêt de la lecture (pause, fin, passage en arrière) referme toujours la passe. Un SAUT (aller à,
 * la boucle qui revient au début de sa plage) la referme là où la lecture était, puis en rouvre une
 * là où elle reprend — Write et Latch restent armés, Touch tant qu'on tient : une passe ne couvre
 * jamais une plage qui n'a pas été jouée. Ce que la passe écrit (des plages à retranscrire, des
 * valeurs lues) est l'affaire de la brique : `onArm(t)`, `onDisarm(début, fin)` ; `cancel()` la
 * referme sans rien écrire (ce qu'elle écrivait vient d'être retiré).
 *
 * Les bornes d'une passe se lisent à l'horloge de la brique (`now`, par défaut le temps de l'axe) :
 * celle qui date aussi ce que la passe écrit — une seule horloge par passe.
 *
 * `WamaWriteModes.writer({axis, now, onArm, onDisarm})` rend `{mode(), setMode(m), armedAt(), touch(),
 * release(), tick(), restart(), disarm(), cancel()}` ; un mode qui n'est pas d'enregistrement (la
 * lecture seule, un mode propre à la brique) n'arme rien. `WamaWriteModes.select({extra, hints,
 * title})` rend la liste des modes, « Lecture » en tête ; `WamaWriteModes.badge(title)` le témoin
 * « ● REC » et `WamaWriteModes.BAND` la couleur de la plage en cours d'enregistrement, communs aux
 * briques.
 */
(function (global) {
    'use strict';

    /** Les modes, dans l'ordre que le serveur déclare (`setting_tracks.WRITE_PASS_MODES`). */
    var MODES = ['touch', 'latch', 'write'];
    var LABELS = { touch: 'Touch', latch: 'Latch', write: 'Write' };
    var READ = ['', 'Lecture'];
    /** La plage en cours d'enregistrement sur les vues du temps. */
    var BAND = 'rgba(239,68,68,0.32)';
    /** Un saut : le temps qui recule pendant une lecture en avant (la boucle), d'au moins cela. */
    var BACK_S = 0.05;

    function writer(opts) {
        var axis = opts.axis, mode = '', armedAt = null, seen = null, touched = false;
        var now = opts.now || function () { return axis.time(); };
        function playing() { return axis.playing() && axis.rate() > 0; }
        function arm() {
            if (armedAt != null || !playing()) return;
            armedAt = now();
            if (opts.onArm) opts.onArm(armedAt);
        }
        function disarm(at) {
            if (armedAt == null) return;
            var start = armedAt, end = at != null ? at : now();
            armedAt = null;
            if (opts.onDisarm) opts.onDisarm(start, end);
        }
        function rearm() { return mode === 'write' || mode === 'latch' || (mode === 'touch' && touched); }
        // L'arrêt de la lecture en avant referme la passe ; Write s'arme dès que la lecture part ; un
        // saut referme la passe là où la lecture était (le dernier instant vu) et en rouvre une.
        axis.subscribe(function (st) {
            var t = now();
            if (!(st && st.playing && st.rate > 0)) disarm();
            else if (armedAt != null && seen != null
                     && (st.reason === 'seek' || st.reason === 'goto' || t < seen - BACK_S)) {
                disarm(seen);
                if (rearm()) arm();
            } else if (mode === 'write') arm();
            seen = t;
        });
        return {
            mode: function () { return mode; },
            setMode: function (m) {
                var next = MODES.indexOf(m) >= 0 ? m : '';
                if (next === mode) return;
                disarm();
                mode = next;
                if (mode === 'write') arm();
            },
            armedAt: function () { return armedAt; },
            /** La commande est touchée : Touch et Latch s'arment (pendant une lecture). */
            touch: function () { touched = true; if (mode === 'touch' || mode === 'latch') arm(); },
            /** La commande est lâchée : Touch se referme. */
            release: function () { touched = false; if (mode === 'touch') disarm(); },
            /** Un battement : Write armée pendant la lecture, refermée à l'arrêt. */
            tick: function () { if (mode === 'write') { if (playing()) arm(); else disarm(); } },
            /** Referme la passe et en rouvre une (une plage trop longue découpée). */
            restart: function () { if (armedAt != null) { disarm(); arm(); } },
            disarm: function () { disarm(); },
            /** Referme la passe sans rien écrire. */
            cancel: function () { armedAt = null; },
        };
    }

    /** La liste des modes — « Lecture », les modes propres à la brique (`extra`, `[[valeur,
     *  libellé], …]`), puis Touch, Latch, Write, chacun suivi de ce que la brique dit de son geste
     *  (`hints`, `{touch: ' (R maintenu)'}`). */
    function select(opts) {
        opts = opts || {};
        var sel = document.createElement('select');
        if (opts.title) sel.title = opts.title;
        var hints = opts.hints || {};
        [READ].concat(opts.extra || [], MODES.map(function (m) { return [m, LABELS[m] + (hints[m] || '')]; }))
            .forEach(function (pair) {
                var opt = document.createElement('option');
                opt.value = pair[0]; opt.textContent = pair[1];
                sel.appendChild(opt);
            });
        return sel;
    }

    /** Le témoin « ● REC », caché tant que rien ne s'enregistre (`d-none`). */
    function badge(title) {
        var b = document.createElement('span');
        b.className = 'badge bg-danger d-none';
        b.textContent = '● REC';
        if (title) b.title = title;
        return b;
    }

    global.WamaWriteModes = { MODES: MODES, LABELS: LABELS, BAND: BAND, writer: writer, select: select,
                             badge: badge };
})(window);
