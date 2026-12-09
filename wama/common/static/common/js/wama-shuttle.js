/*
 * WamaShuttle — commande de lecture J/K/L d'éditeur (shuttle), mutualisée entre apps
 * (Transcriber, cam_analyzer, …). Gère l'ÉTAT (paliers de vitesse + direction) ; chaque app
 * fournit son callback `apply(speed)` pour appliquer la vitesse à son lecteur (audio, vidéos
 * synchronisées, …). Évite de dupliquer la logique.
 *
 *   Gestes : forward = avance / accélère (cran +1), reverse = ralentit / arrière (cran −1),
 *            stop = retour à 0 — J / K / L par défaut.
 *
 * Usage :
 *   const sh = WamaShuttle.create({
 *       levels: [-4,-2,-1,0,1,2,4],          // optionnel (défaut = paliers éditeur)
 *       apply(speed) { ... },                // requis : négatif=arrière, 0=stop
 *       onChange(speed) { ... },             // optionnel : label/HUD
 *   });
 *
 * Le shuttle est une PIÈCE : il ne prend aucune touche. Ses gestes sont ceux de la brique qui le
 * porte, déclarés par elle au registre (2026-12-08, « tout doit être déclaré ») — le transport
 * commun (`WamaAxis.bindKeys({shuttle})`), le lecteur du cam_analyzer (`cam_analyzer_player`).
 * L'ancien `bindKeys` du shuttle, qui inscrivait J/K/L sous un propriétaire non déclaré, est retiré.
 */
(function (global) {
    'use strict';

    // Le même maximum dans les deux sens (décision de Fabien, 2026-11-16 : ×32, pour parcourir
    // vite un long fichier). Le curseur de vitesse du transport LIT son maximum ici
    // (`WamaTransport.MAX_RATE`) : la vitesse la plus haute ne se déclare qu'à cet endroit.
    // Et des crans LENTS (Fabien, 2026-12-09 : « on doit aussi pouvoir ralentir l'audio et passer
    // par 0,75, 0,50 ») : J depuis ×1 ralentit (×0,75, ×0,5, ×0,25) avant l'arrêt. Depuis l'arrêt,
    // L et J partent à ×1 (`step`) — les crans lents se prennent en ralentissant. Le réglage FIN
    // d'une musique reste au tempo (U / O, ±1 BPM ; Maj ±5).
    var DEFAULT_LEVELS = [-32, -16, -8, -4, -2, -1.75, -1.5, -1.25, -1, -0.75, -0.5, -0.25,
                          0, 0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 4, 8, 16, 32];

    function create(config) {
        config = config || {};
        var levels = config.levels || DEFAULT_LEVELS;
        var stopIdx = levels.indexOf(0);
        if (stopIdx < 0) stopIdx = 0;
        var idx = stopIdx;
        // Le cran où l'on PART de l'arrêt : ×1 avec les crans par défaut (ils en ont de plus lents) ;
        // des crans DONNÉS (le lecteur du Lab) gardent le cran voisin, sauf `startAt` dit.
        var startAt = config.startAt !== undefined ? config.startAt : (config.levels ? null : 1);

        function applyCurrent() {
            var s = levels[idx];
            if (config.apply) config.apply(s);
            if (config.onChange) config.onChange(s);
        }
        function step(dir) {
            // Depuis l'arrêt, le premier cran est `startAt` dans le sens demandé : partir à ×0,25
            // n'est pas lire.
            var from = levels[idx], first = startAt ? levels.indexOf(dir > 0 ? startAt : -startAt) : -1;
            idx = from === 0 && first >= 0 ? first
                : Math.max(0, Math.min(levels.length - 1, idx + dir));
            applyCurrent();
        }

        var api = {
            forward: function () { step(1); },        // L
            reverse: function () { step(-1); },       // J
            stop: function () { idx = stopIdx; applyCurrent(); },  // K
            speed: function () { return levels[idx]; },
            reset: function () { idx = stopIdx; },
        };
        return api;
    }

    /** Le shuttle d'un AXE de temps (`wama-axis.js`) : un cran est `axis.shuttle(cran)`. Celui du
     *  transport commun et de la visionneuse (2026-11-05) — ils l'écrivaient chacun. */
    function forAxis(axis, config) {
        return create(Object.assign({ apply: function (level) { axis.shuttle(level); } }, config));
    }

    global.WamaShuttle = { create: create, forAxis: forAxis, DEFAULT_LEVELS: DEFAULT_LEVELS };
})(window);
