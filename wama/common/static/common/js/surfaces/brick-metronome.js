/**
 * Brique `metronome` — le MÉTRONOME d'une surface (2026-12-06, Fabien : « qu'il ait sa propre
 * brique UI si on veut pouvoir l'utiliser n'importe où dans wama, y compris pour des pulsations,
 * un rythme de signal dans le monde data »). Une ENVELOPPE du panneau commun
 * (`WamaMetronome.panel`, celui que le bouton du métronome de tout transport ouvre) sur l'axe de
 * la surface (`ctx.axis()`) : elle se pose sur toute page qui a une ligne de temps (`fits_axis`).
 */
(function (global) {
    'use strict';

    function mount(body, ctx) {
        var axis = ctx.axis();
        if (!axis || !global.WamaMetronome) {
            body.textContent = 'Cette page n\'a pas de ligne de temps.';
            return {};
        }
        body.classList.add('wama-brick-metronome');
        var panel = global.WamaMetronome.panel(body, axis);
        return { refresh: panel.refresh, destroy: panel.destroy };
    }

    global.WamaSurface.registerBrick('metronome', { title: 'Métronome', mount: mount });
})(window);
