/**
 * Brique `source_view` — le fichier D'OÙ VIENT ce que la page édite, en lecture (2026-12-04 ; 1ʳᵉ
 * surface : « Corriger le texte » du Reader, la page lue à côté de son texte).
 *
 * Universelle : elle montre l'URL d'un rôle lu par la surface (option `role`, défaut `source`). Une
 * IMAGE tient d'abord dans la largeur ; elle se grossit (− / +, Ctrl + molette, autour du pointeur)
 * et se déplace à la souris. Un PDF s'ouvre dans la visionneuse du navigateur, qui a ses propres
 * gestes (`<embed>`, la forme de la visionneuse commune).
 */
(function (global) {
    'use strict';

    var STEP = 1.25, MIN = 1, MAX = 8;

    function mount(body, ctx, options) {
        var url = ctx.reads()[options.role || 'source'] || '';
        body.classList.add('wama-brick-source');
        if (!url) {
            body.innerHTML = '<div class="wama-preview-empty">Pas de fichier source à montrer.</div>';
            return {};
        }
        var tools = document.createElement('div');
        tools.className = 'wama-brick-tools';
        tools.addEventListener('mousedown', function (e) { e.stopPropagation(); });
        var open = '<a class="btn btn-xs" target="_blank" rel="noopener" title="Ouvrir dans un onglet">'
            + '<i class="fas fa-up-right-from-square"></i></a>';

        if (/\.pdf(?:[?#]|$)/i.test(url)) {
            var page = document.createElement('embed');
            page.type = 'application/pdf';
            page.src = url;
            body.appendChild(page);
            tools.innerHTML = open;
            tools.querySelector('a').href = url;
            return { tools: tools };
        }

        var image = document.createElement('img');
        image.alt = 'Page lue';
        image.draggable = false;
        image.src = url;
        body.appendChild(image);
        tools.innerHTML =
            '<button type="button" class="btn btn-xs" data-act="out" title="Réduire"><i class="fas fa-magnifying-glass-minus"></i></button>'
            + '<button type="button" class="btn btn-xs" data-act="fit" title="Toute la largeur"><i class="fas fa-arrows-left-right"></i></button>'
            + '<button type="button" class="btn btn-xs" data-act="in" title="Grossir (Ctrl + molette)"><i class="fas fa-magnifying-glass-plus"></i></button>'
            + open;
        tools.querySelector('a').href = url;

        var scale = 1;

        /** Grossir autour d'un point du cadre : ce qu'on regarde reste sous le pointeur. */
        function zoom(next, x, y) {
            next = Math.min(MAX, Math.max(MIN, next));
            var ratio = next / scale;
            if (ratio === 1) return;
            var left = (body.scrollLeft + x) * ratio - x, top = (body.scrollTop + y) * ratio - y;
            scale = next;
            image.style.width = (100 * scale) + '%';
            body.scrollLeft = left;
            body.scrollTop = top;
        }
        function center(next) { zoom(next, body.clientWidth / 2, body.clientHeight / 2); }

        tools.addEventListener('click', function (e) {
            var button = e.target.closest('[data-act]');
            if (!button) return;
            center({ out: scale / STEP, fit: 1, in: scale * STEP }[button.dataset.act]);
        });
        body.addEventListener('wheel', function (e) {
            if (!e.ctrlKey) return;                 // la molette seule fait défiler la page lue
            e.preventDefault();
            var box = body.getBoundingClientRect();
            zoom(e.deltaY < 0 ? scale * STEP : scale / STEP, e.clientX - box.left, e.clientY - box.top);
        }, { passive: false });

        var from = null;
        body.addEventListener('pointerdown', function (e) {
            if (e.button !== 0 || e.target !== image) return;
            from = { x: e.clientX, y: e.clientY, left: body.scrollLeft, top: body.scrollTop };
            body.setPointerCapture(e.pointerId);
            body.classList.add('is-dragging');
        });
        body.addEventListener('pointermove', function (e) {
            if (!from) return;
            body.scrollLeft = from.left - (e.clientX - from.x);
            body.scrollTop = from.top - (e.clientY - from.y);
        });
        ['pointerup', 'pointercancel'].forEach(function (name) {
            body.addEventListener(name, function () { from = null; body.classList.remove('is-dragging'); });
        });
        return { tools: tools };
    }

    global.WamaSurface.registerBrick('source_view', { title: 'Document source', mount: mount });
})(window);
