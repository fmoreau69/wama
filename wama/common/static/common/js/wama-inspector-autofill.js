/*
 * WAMA — WamaDetails  (ex-WamaAutofill, renommé 2026-06-29 pour la lisibilité)
 * =========================================================================
 * RÔLE : AFFICHAGE READ-ONLY de DONNÉES d'un élément dans le volet droit
 * (badges, lignes clé/valeur, code) — des FAITS sur une card / un modèle / un nœud.
 * ⚠️ NE PAS confondre avec WamaParams (= champs ÉDITABLES de réglages).
 *
 * Famille inspecteur (3 briques distinctes) :
 *   • WamaInspector (wama-inspector.js)  = le PANNEAU (sélection card/batch/file → volet droit)
 *   • WamaParams    (wama-params.js)     = champs ÉDITABLES (réglages) générés depuis un schéma
 *   • WamaDetails   (CE FICHIER)         = AFFICHAGE READ-ONLY de données
 *
 * Génère le contenu depuis les MÉTADONNÉES d'un élément + un SCHÉMA d'affichage
 * déclaratif ; seule la *spécificité* (quels champs, quelles actions) est déclarée
 * — a minima — par l'app.
 * (Nom de FICHIER laissé `wama-inspector-autofill.js` ; rename optionnel plus tard.)
 *
 * Couplé à wama-inspector.js (sélection/clic/highlight/banner) :
 *   WamaInspector.init({ ..., renderItemActions: function (host, card) {
 *       const data = lookup(card.dataset.id);
 *       host.innerHTML = WamaDetails.renderSections(data, DETAIL_SCHEMA);
 *       const a = WamaDetails.renderActions(data, ACTION_SCHEMA);
 *       actionsHost.innerHTML = a.html; a.wire(actionsHost);
 *   }});
 *
 * Charger AVANT le script de l'app, et inclure wama-inspector-autofill.css.
 * -------------------------------------------------------------------------
 *
 * SCHÉMA DE SECTIONS (renderSections) — tableau ordonné de descripteurs :
 *   { badges: d => ['<span class="badge ...">…</span>', …] }
 *   { description: 'field' | d => 'texte' }
 *   { section: 'Titre', rows: [
 *        { k: 'Libellé', field: 'vram_gb', suffix: ' Go' },
 *        { k: 'Clé', field: 'model_key', code: true },
 *        { k: 'Téléchargé', field: 'is_downloaded', badge: true },
 *        { k: 'Calculé', get: d => d.a + d.b },
 *        { k: 'Statique', value: 'foo' },
 *     ], hideIfEmpty: true }            // section masquée si toutes lignes vides
 *   { section: 'Capacités', kv: 'capabilities' }   // dict -> lignes clé/valeur
 *   { section: 'Qualité', facts: 'quality_facts' }  // liste SERVIE de faits -> lignes (2026-12-20)
 *        // un fait : { label, text, links: [{ label, url, date }] } — tout est échappé ici ;
 *        // la page ne déclare que la clé, le serveur déclare les lignes (ex. la fiche de qualité
 *        // d'un modèle, `model_manager/services/quality_facts.py`).
 *   { section: 'Chemin local', code: 'local_path' }
 *
 * Toute valeur null/undefined/'' fait disparaître la ligne (et la section si
 * toutes ses lignes sont vides). Les sections badges/description/kv/code se
 * masquent d'elles-mêmes quand la donnée est absente.
 *
 * SCHÉMA D'ACTIONS (renderActions) — tableau de boutons/liens :
 *   { label, icon, cls, when: d => bool,
 *     href: d => 'https://…',        // -> rendu <a target=_blank>
 *     onClick: (d, ev) => { … } }     // -> rendu <button>, handler câblé par wire()
 *   { expand: d => [descripteurs…] }  // N boutons dynamiques (ex. 1 par format)
 *
 * Une ligne peut aussi porter render: (raw, data) => 'HTML' pour combiner
 * plusieurs champs (ex. « format actuel → préféré »).
 */
(function (global) {
    'use strict';

    function esc(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function isEmpty(v) {
        return v === null || v === undefined || v === '' ||
            (Array.isArray(v) && v.length === 0);
    }

    // Résout la valeur brute d'un descripteur de ligne/champ.
    function resolve(data, spec) {
        if (typeof spec.get === 'function') return spec.get(data);
        if (spec.field !== undefined) return data ? data[spec.field] : undefined;
        if (spec.value !== undefined) return spec.value;
        return undefined;
    }

    function boolBadge(v) {
        return v
            ? '<span class="badge bg-success">oui</span>'
            : '<span class="badge bg-secondary">non</span>';
    }

    // Formate une valeur brute en HTML selon le descripteur. '' si vide.
    function formatValue(raw, spec, data) {
        if (spec.badge) return boolBadge(!!raw);
        if (isEmpty(raw)) return '';
        let v = raw;
        if (Array.isArray(v)) v = v.join(', ');
        if (typeof spec.render === 'function') return spec.render(raw, data);  // HTML libre (échappement à la charge de l'app)
        if (spec.code) return '<code>' + esc(v) + '</code>';
        return esc(v) + (spec.suffix ? esc(spec.suffix) : '');
    }

    function rowHtml(k, vHtml) {
        return '<div class="wai-row"><span class="wai-k">' + esc(k) +
            '</span><span class="wai-v">' + vHtml + '</span></div>';
    }

    // Rend un dict en lignes clé/valeur (valeurs objet -> JSON compact).
    function kvRows(obj) {
        if (!obj || typeof obj !== 'object') return '';
        return Object.keys(obj).map(function (k) {
            let val = obj[k];
            if (val && typeof val === 'object') val = JSON.stringify(val);
            if (isEmpty(val)) return '';
            return rowHtml(k, esc(val));
        }).join('');
    }

    // Une liste de faits servis `[{label, text, links}]` en lignes ; un lien s'ouvre à côté (un
    // rapport). Un fait sans texte ne fait pas de ligne.
    function factRows(facts) {
        if (!Array.isArray(facts)) return '';
        return facts.map(function (f) {
            if (!f || isEmpty(f.text)) return '';
            const links = (f.links || []).map(function (l) {
                return ' <a href="' + esc(l.url) + '" target="_blank" rel="noopener">'
                    + '<i class="fas fa-chart-column me-1"></i>' + esc(l.label) + '</a>'
                    + (l.date ? ' (' + esc(l.date) + ')' : '');
            }).join('');
            return rowHtml(f.label, esc(f.text) + links);
        }).join('');
    }

    // ── UNE SECTION d'une fiche (2026-12-31) : son titre la replie d'un clic, et elle se range avec l'agencement de la
    // page (`data-wama-section`, `WamaLayout.sections`). Repliée, elle le reste pour l'élément suivant et à la visite
    // d'après (ce navigateur, cette page) : une préférence de lecture, comme le repli d'un lot.
    const FOLDED = 'wama.sections.folded';
    function foldedHere() {
        try { return JSON.parse(localStorage.getItem(FOLDED) || '{}')[location.pathname] || []; } catch (e) { return []; }
    }
    function keepFolded(keys) {
        try {
            const all = JSON.parse(localStorage.getItem(FOLDED) || '{}');
            if (keys.length) all[location.pathname] = keys; else delete all[location.pathname];
            localStorage.setItem(FOLDED, JSON.stringify(all));
        } catch (e) { /* navigation privée : le repli vaut pour cette visite de l'élément */ }
    }
    if (global.document && document.addEventListener) {
        document.addEventListener('toggle', function (e) {
            const box = e.target;
            if (!box.matches || !box.matches('details.wai-section')) return;
            const key = box.dataset.wamaSection, folded = foldedHere(), was = folded.indexOf(key) !== -1;
            if (box.open === was) keepFolded(was ? folded.filter(function (k) { return k !== key; }) : folded.concat(key));
        }, true);
    }
    function sectionKey(title) {
        return String(title).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
            .replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 80) || 'section';
    }
    /** La section `title` d'une fiche et son contenu `inner` (du HTML) ; sans titre, le contenu seul. `opts` : `key`
     *  (celle du titre par défaut), `icon`. */
    function section(title, inner, opts) {
        if (!title) return inner;
        const key = (opts && opts.key) || sectionKey(title);
        const icon = opts && opts.icon ? '<i class="fas ' + esc(opts.icon) + ' me-1"></i>' : '';
        return '<details class="wai-section" data-wama-section="' + esc(key) + '"'
            + (foldedHere().indexOf(key) === -1 ? ' open' : '') + '><summary class="wai-section-title">' + icon + esc(title)
            + '</summary>' + inner + '</details>';
    }

    function renderSections(data, sections) {
        if (!Array.isArray(sections)) return '';
        let html = '';
        sections.forEach(function (sec) {
            // Badges
            if (sec.badges) {
                const arr = sec.badges(data) || [];
                if (arr.length) html += '<div class="wai-badges">' + arr.join('') + '</div>';
                return;
            }
            // Description
            if (sec.description !== undefined) {
                const d = typeof sec.description === 'function'
                    ? sec.description(data) : (data ? data[sec.description] : '');
                // « Écouter » déclaré (2026-12-06) : la voix commune pose le bouton à la fin du
                // texte (`WamaAssistantVoice.bindDeclaredListening`) — dans tout volet qui déclare une
                // description (un modèle, une app, une source, un souvenir…).
                if (!isEmpty(d)) html += '<p class="wai-desc" data-wama-listen="text">' + esc(d) + '</p>';
                return;
            }
            // Dict clé/valeur
            if (sec.kv !== undefined) {
                const rows = kvRows(data ? data[sec.kv] : null);
                if (rows) html += section(sec.section, rows, sec);
                return;
            }
            // Faits SERVIS (2026-12-20) : la déclaration vit côté serveur, la page n'en nomme que la clé.
            if (sec.facts !== undefined) {
                const rows = factRows(data ? data[sec.facts] : null);
                if (rows) html += section(sec.section, rows, sec);
                return;
            }
            // Bloc code
            if (sec.code !== undefined) {
                const val = data ? data[sec.code] : '';
                if (!isEmpty(val)) {
                    html += section(sec.section, '<code class="wai-code">' + esc(val) + '</code>', sec);
                }
                return;
            }
            // Lignes CALCULÉES des données (2026-11-15) : `rowsFrom(data)` rend `[{k, v}]` — une
            // ligne par élément d'une liste que la donnée porte (les pages d'une app).
            if (typeof sec.rowsFrom === 'function') {
                const rows = (sec.rowsFrom(data) || []).map(function (r) {
                    return isEmpty(r.v) ? '' : rowHtml(r.k, esc(Array.isArray(r.v) ? r.v.join(', ') : r.v));
                }).join('');
                if (rows) html += section(sec.section, rows, sec);
                return;
            }
            // Lignes
            if (Array.isArray(sec.rows)) {
                const rows = sec.rows.map(function (r) {
                    const vHtml = formatValue(resolve(data, r), r, data);
                    return vHtml === '' ? '' : rowHtml(r.k, vHtml);
                }).join('');
                const hideIfEmpty = sec.hideIfEmpty !== false;
                if (!rows && hideIfEmpty) return;
                html += section(sec.section, rows, sec);
            }
        });
        return html;
    }

    function actionId(i) { return 'wai-act-' + i; }

    // Construit le HTML des actions + un câbleur de handlers (onClick).
    // Un descripteur peut être statique, ou { expand: d => [descripteurs…] }
    // pour produire N boutons dynamiques (ex. une conversion par format cible).
    function renderActions(data, actions, opts) {
        opts = opts || {};
        let flat = [];
        (actions || []).forEach(function (a) {
            if (typeof a.expand === 'function') flat = flat.concat(a.expand(data) || []);
            else flat.push(a);
        });
        const items = flat.filter(function (a) {
            return !a.when || a.when(data);
        });
        if (!items.length) {
            return { html: '<span class="wai-empty">' + esc(opts.emptyText || 'Aucune action disponible') + '</span>', wire: function () {} };
        }
        const html = '<div class="wai-actions">' + items.map(function (a, i) {
            const icon = a.icon ? '<i class="' + esc(a.icon) + ' me-1"></i>' : '';
            const cls = a.cls || 'btn btn-sm btn-outline-secondary';
            if (a.href) {
                return '<a href="' + esc(a.href(data)) + '" target="_blank" rel="noopener" class="' +
                    esc(cls) + '">' + icon + esc(a.label) + '</a>';
            }
            return '<button type="button" class="' + esc(cls) + '" data-wai="' + actionId(i) + '">' +
                icon + esc(a.label) + '</button>';
        }).join('') + '</div>';

        function wire(scope) {
            if (!scope) return;
            items.forEach(function (a, i) {
                if (!a.onClick) return;
                const el = scope.querySelector('[data-wai="' + actionId(i) + '"]');
                if (el) el.addEventListener('click', function (ev) { a.onClick(data, ev); });
            });
        }
        return { html: html, wire: wire };
    }

    global.WamaDetails = {
        renderSections: renderSections,
        section: section,
        renderActions: renderActions,
        esc: esc,
        boolBadge: boolBadge,
    };
})(window);
