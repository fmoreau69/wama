/**
 * Brique `item_settings` — des RÉGLAGES de l'élément, sur la page (2026-10-21, décision de
 * Fabien : la correction du transcriber devenue surface — `ROUTE §F3b`, étape 2).
 *
 * Universelle : elle rend, par le moteur COMMUN des réglages (`WamaParams.render`, contexte
 * `surface`), les champs que l'emplacement nomme (`options.fields`) parmi ceux que la surface
 * déclare (`Surface.settings`), et les écrit par la route commune des réglages de l'app
 * (`ctx.saveSettings` → `update_settings`) après une courte pause de frappe — la même route que
 * la modale ⚙ : un réglage écrit ici se relit partout. Le titre et la date du document du
 * transcriber ; demain les paroles du composer, que sa surface ne savait pas éditer.
 * `options.facts` : le nom d'une valeur de contexte `[[icône, texte], …]` montrée en lecture seule.
 *
 * LA ZONE DE L'IMAGE (2026-12-06, `Param.image_axis`) : les plages qui bornent la place dans l'image
 * se disent aux autres briques par le bus (`zone` `{zone, axes, editable}`, à chaque mouvement d'une
 * poignée, et redite sur `zone-request`), et une zone TRACÉE sur l'image (`zone-set`
 * `{x: [début, fin], y: [début, fin]}`, en FRACTIONS de l'image) s'y pose comme si l'on avait bougé
 * les poignées (`WamaParams.placeInterval`) — l'image montrée retenue, l'enregistrement commun.
 */
(function (global) {
    'use strict';

    var SAVE_AFTER_MS = 700;           // la pause de l'enregistrement de l'avant-propos de l'éditeur

    function esc(t) {
        var d = document.createElement('div'); d.textContent = t == null ? '' : t;
        return d.innerHTML;
    }

    function mount(body, ctx, options) {
        options = options || {};
        var wanted = options.fields || [];
        var settings = ctx.settings() || { schema: [], values: {} };
        // Les réglages que la SURFACE déclare sont ceux d'un élément : ce que le schéma réserve à
        // un contexte de saisie (`contexts`, la ⚙ d'une card seule) vaut ici aussi — la
        // déclaration de la surface fait foi (2026-11-29, « ce qu'on floute » de l'anonymizer).
        var schema = (settings.schema || []).filter(function (p) {
            return !wanted.length || wanted.indexOf(p.name) >= 0;
        }).map(function (p) {
            return p.contexts ? Object.assign({}, p, { contexts: null }) : p;
        });
        body.classList.add('wama-brick-settings');
        var form = document.createElement('div');
        form.className = 'wama-params';
        form.setAttribute('data-settings', '');
        body.appendChild(form);
        // L'IMAGE MONTRÉE (2026-12-05, `Param.on_image`) : une plage qui se juge sur une image prend le
        // temps de celle que la page montre quand on la règle — l'axe partagé, s'il porte un média.
        // Le temps du MÉDIA montré (celui que le serveur traduit en image, `i / fps`), pas celui de l'axe :
        // un média suivi peut y être décalé.
        function imageTime() {
            var axis = ctx.axis ? ctx.axis() : null;
            var media = axis ? axis.media() : null;
            var time = media ? Number(media.currentTime) : NaN;
            return isFinite(time) ? time : null;
        }
        global.WamaParams.render(form, schema, { context: 'surface', values: settings.values || {},
                                                 imageTime: imageTime });
        if (!ctx.canEdit) form.querySelectorAll('input, select, textarea').forEach(function (e) { e.disabled = true; });

        var timer = null;
        function save() {
            var read = global.WamaParams.read(form), out = {};
            schema.forEach(function (p) { if (p.name in read) out[p.name] = read[p.name]; });
            ctx.saveSettings(out);
        }
        function later() { clearTimeout(timer); timer = setTimeout(save, SAVE_AFTER_MS); }
        form.addEventListener('input', later);
        form.addEventListener('change', later);

        // La ZONE : les plages DÉCLARÉES sur un axe de l'image, parmi celles que la brique rend.
        var overlay = global.WamaPreviewOverlay;
        var axes = {}, bounds = {};
        schema.forEach(function (p) {
            if (p.type === 'interval' && (p.image_axis === 'x' || p.image_axis === 'y') && !axes[p.image_axis]) {
                axes[p.image_axis] = p.name;
                bounds[p.image_axis] = [Number(p.min != null ? p.min : 0), Number(p.max != null ? p.max : 100)];
            }
        });
        function sayZone() {
            if (!Object.keys(axes).length || !overlay) return;
            ctx.emit('zone', { zone: overlay.zoneOf(schema, global.WamaParams.read(form)), axes: axes,
                               editable: !!ctx.canEdit });
        }
        if (Object.keys(axes).length) {
            form.addEventListener('input', sayZone);
            form.addEventListener('change', sayZone);
            ctx.on('zone-request', sayZone);
            ctx.on('zone-set', function (z) {
                if (!z || !ctx.canEdit) return;
                Object.keys(axes).forEach(function (axis) {
                    var span = z[axis], b = bounds[axis];
                    if (!span || span.length !== 2) return;
                    global.WamaParams.placeInterval(form, axes[axis], b[0] + span[0] * (b[1] - b[0]),
                                                    b[0] + span[1] * (b[1] - b[0]), false);
                });
            });
            sayZone();
        }

        var facts = options.facts ? ((ctx.context() || {})[options.facts] || []) : [];
        if (facts.length) {
            var ro = document.createElement('div');
            ro.className = 'meta-ro';
            ro.innerHTML = facts.map(function (f) {
                return '<div><i class="fas ' + esc(f[0]) + '"></i> ' + esc(f[1]) + '</div>';
            }).join('');
            body.appendChild(ro);
        }
        return {};
    }

    global.WamaSurface.registerBrick('item_settings', { title: "Réglages de l'élément", mount: mount });
})(window);
