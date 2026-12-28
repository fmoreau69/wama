/**
 * wama-agreement.js — ce qu'il RESTE À REVOIR dans un résultat dont les morceaux portent un niveau
 * d'accord (2026-12-28, décisions de Fabien : guider la correction manuelle). Le pur : aucun DOM,
 * aucun réseau, et rien d'un texte — un morceau est ce qu'une piste colore (une phrase, un mot, une
 * détection), sa marque est `{level, exact}` :
 *   • `level` : un des trois repères de l'échelle de sévérité, du plus bénin au plus grave
 *     (`divergence.SEUILS` : accord, attention, divergence) ; absent : hors de l'échelle ;
 *   • `exact` : la NUANCE du premier repère. Faux, le morceau ne porte que de petits écarts (vert
 *     clair) ; vrai, les versions sont identiques (vert franc).
 *
 * LE FILTRE, trois crans : `errors` (les rouges), `doubts` (rouges et orange), `all` (les petits écarts
 * aussi). Sans choix de la personne, la FIDÉLITÉ que la card demande décide : un verbatim regarde tout,
 * un texte à lire laisse les petits écarts (`dataset.fidelity_of`, dont `fidelity` est le pendant sur
 * une page : le réglage s'y change sans la recharger).
 */
(function (global) {
    'use strict';

    var LEVELS = ['accord', 'attention', 'divergence'];
    var VERBATIM = 'verbatim', COHERENCE = 'coherence';
    /** Les crans du filtre : le repère le plus bénin qu'ils gardent. */
    var FILTERS = [['errors', 'Les rouges', 2], ['doubts', 'Rouges et orange', 1], ['all', 'Tout', 0]];
    /** Une piste d'accord telle que `WamaTimeline.colorOf` la lit : une seule échelle de couleurs. */
    var SCALE = { color_by: 'level', scale: 'severity', steps: LEVELS, shade_by: 'exact' };

    /** La fidélité que l'élément d'une page demande : son réglage, sinon celle que son usage propose. */
    function fidelity(ctx) {
        var values = ((ctx.settings && ctx.settings()) || {}).values || {};
        if (values.fidelity && values.fidelity !== 'auto') return values.fidelity;
        return ((ctx.context && ctx.context()) || {}).usage_fidelity || VERBATIM;
    }

    /** Le cran qu'une fidélité propose. */
    function filterFor(asked) { return asked === COHERENCE ? 'doubts' : 'all'; }

    /** Une marque passe-t-elle ce cran ? Des versions identiques n'ont jamais rien à revoir. */
    function wants(filter, mark) {
        var rank = mark ? LEVELS.indexOf(mark.level) : -1;
        if (rank < 0 || (rank === 0 && mark.exact)) return false;
        var kept = FILTERS.filter(function (f) { return f[0] === filter; })[0];
        return rank >= (kept ? kept[2] : 0);
    }

    /** Le rang du prochain morceau À REVOIR après `from` (`step` -1 : avant), -1 s'il n'en reste pas ;
     *  arrivé au bout, il reprend de l'autre côté. `marks` : une marque par morceau, `reviewed` dite
     *  par qui les tient. */
    function next(marks, from, filter, step) {
        var n = marks.length, way = step < 0 ? -1 : 1;
        for (var k = 1; k <= n; k++) {
            var at = (((from + way * k) % n) + n) % n;
            if (marks[at] && !marks[at].reviewed && wants(filter, marks[at])) return at;
        }
        return -1;
    }

    /** Combien il en reste. */
    function left(marks, filter) {
        return marks.filter(function (m) { return m && !m.reviewed && wants(filter, m); }).length;
    }

    function color(mark) { return global.WamaTimeline.colorOf(SCALE, mark || {}, 0); }

    /** Ce que dit une marque, au survol. */
    function said(mark) {
        if (!mark || !mark.level) return '';
        if (mark.level === LEVELS[0]) {
            return mark.exact ? 'Les versions sont identiques'
                : 'Petits écarts seulement (ponctuation, hésitation, répétition)';
        }
        return mark.level === LEVELS[1] ? 'Les versions diffèrent un peu : à vérifier'
            : 'Les versions divergent : à corriger d’abord';
    }

    global.WamaAgreement = { LEVELS: LEVELS, FILTERS: FILTERS, VERBATIM: VERBATIM, COHERENCE: COHERENCE,
                             fidelity: fidelity, filterFor: filterFor, wants: wants, next: next, left: left,
                             color: color, said: said };
})(window);
