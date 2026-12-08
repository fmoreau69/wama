/*
 * Les touches du lecteur vidéo du Face Analyzer — DÉCLARÉES au registre (brique
 * `face_analyzer_player`, `face_analyzer/surfaces.py`, 2026-12-08, « tout doit être déclaré ») et
 * lues par le clavier commun (`WamaKeys.action`) : un compte peut les régler, l'aide de la page
 * les dit. Ctrl/Alt/Méta y font une autre touche (Ctrl+F cherche dans la page).
 *
 *   FaceAnalyzerPlayerKeys.bind({ fullscreen: fn, toggle: fn })   // rend la fonction qui délie
 */
(function (global) {
    'use strict';

    var FACE_PLAYER_KEYS = { 'KeyF': 'fullscreen', 'Space': 'toggle' };

    function bind(actions) {
        // Une brique prioritaire de la page — jamais en saisie ni sous une modale (règle du module).
        return global.WamaKeys.register({ owner: 'face_analyzer_player', scope: 'page', handle: function (e) {
            var act = global.WamaKeys.action(e, 'face_analyzer_player', FACE_PLAYER_KEYS);
            if (!act || !actions[act]) return false;
            actions[act]();
            return true;
        } });
    }

    global.FaceAnalyzerPlayerKeys = { bind: bind };
})(window);
