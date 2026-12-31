/**
 * Brique `segment_list` — la LISTE ÉDITABLE d'une suite de segments (type `segments` :
 * début, fin, texte, locuteur, mots horodatés), abonnée à l'axe partagé de la surface.
 *
 * DÉPLACÉE de la page de correction du transcriber (`edit.js`, R166) le 2026-10-21, quand elle est
 * devenue une surface (ROUTE §F3b, étape 2) — mêmes gestes, mêmes raccourcis, parité attestée par
 * le scénario `transcriber.editor_parity` :
 *   • DEUX MODES. Navigation : ↑/↓ choisit un segment sans bouger la lecture, Tab / Maj+Tab
 *     amène la lecture au segment suivant / précédent, Entrée édite, Ctrl+Entrée coupe à la tête
 *     de lecture. Édition : on tape ; Tab / Alt+↑↓ changent de champ, Ctrl+Entrée scinde au
 *     curseur, Suppr en fin / ⌫ au début fusionnent, Échap revient en Navigation ;
 *   • le segment JOUÉ se surligne et la liste le suit (toujours en Navigation, en Édition si le
 *     verrou « suivre la lecture » est mis — Alt+L) ;
 *   • ▶ d'un segment le lit ; la poignée ⋮⋮ glissée sur un autre fusionne la plage ; Compacter
 *     fusionne un même locuteur, « Découpe d'origine » revient à la découpe de la transcription en
 *     gardant les corrections (`WamaSegments.restoreCut`, 2026-12-10) ; ✓ marque « revu » (aussi à l'édition) et la progression suit ;
 *   • les noms des intervenants (un RÉGLAGE de l'élément, `options.names`) s'affichent sous leur
 *     libellé ; « Charger la dernière transcription » reprend un rôle lu (`options.latest`).
 *   • ce qu'il reste À REVOIR (2026-12-28, `WamaAgreement`) : un liseré par segment, aux couleurs de la
 *     piste « Accord des versions », et les mots en désaccord soulignés — lus au serveur sur les segments
 *     du moment (`agreement_url`), sans toucher au texte édité (surlignages du navigateur). Une card
 *     sans versions comparées prend la cohérence ou la confiance, et le dit. « Passage suivant à
 *     revoir » (N, Maj+N ; Alt+N en édition) suit le cran du filtre des propositions.
 *   • DEUX LISTES CÔTE À CÔTE (2026-12-29, Fabien : « la brique existante où l'on choisit sa source ») :
 *     quand la card a d'autres versions ou une référence (`ctx.config.compared`), chaque liste choisit ce
 *     qu'elle montre. Seul le texte à corriger s'édite, et dans la première liste seulement ; la seconde
 *     (`options.compares`) n'a ni outils ni clavier. Le passage choisi dans l'une se montre dans l'autre
 *     (bus `passage`), et chacune porte les couleurs de l'accord sur SON découpage.
 * Chaque geste passe par `ctx.edit` : l'annuler/rétablir est celui de WAMA. Une frappe modifie la
 * valeur EN PLACE et ne fait qu'un cran par rafale ; « revu » ne fait pas de cran (la règle de la
 * page d'origine).
 */
(function (global) {
    'use strict';

    var FOLLOW_KEY = 'wama.segments.follow';
    /** Les touches de la Navigation PAR DÉFAUT, `{touche: action}` — celles que la brique déclare
     *  au registre (`surfaces.py`, `segment_list.shortcuts`, tenues égales par
     *  `BrickShortcutsTest`). Les touches de l'ÉDITION (scinder au curseur, fusionner en bout de
     *  texte) dépendent de la place du curseur : elles restent lues dans le champ. */
    var SEGMENT_KEYS = {
        'ArrowUp': 'select_previous', 'ArrowDown': 'select_next',
        'Ctrl+ArrowUp': 'select_previous', 'Ctrl+ArrowDown': 'select_next',
        'Tab': 'seek_next', 'Shift+Tab': 'seek_previous',
        'Enter': 'edit', 'Alt+Enter': 'edit', 'Ctrl+Enter': 'cut', 'Ctrl+Alt+Enter': 'cut',
        'Alt+ArrowUp': 'step_previous', 'Alt+ArrowDown': 'step_next',
        'Ctrl+Alt+ArrowUp': 'step_previous', 'Ctrl+Alt+ArrowDown': 'step_next',
        'Alt+KeyL': 'toggle_follow',
        'KeyN': 'review_next', 'Shift+KeyN': 'review_previous',
        'Alt+KeyN': 'review_next', 'Alt+Shift+KeyN': 'review_previous',
    };

    /** Les mots soulignés de CHAQUE liste de la page : un surlignage du navigateur porte un nom unique, la
     *  seconde liste effaçait sinon ceux de la première. */
    var UNDERLINES = { attention: 'wama-agreement-attention', divergence: 'wama-agreement-divergence',
                       minor: 'wama-agreement-minor' };
    var underlined = [];
    function underline(body, ranges) {
        // Sans surlignage du navigateur, le liseré suffit.
        if (!(global.CSS && CSS.highlights && global.Highlight)) return;
        underlined = underlined.filter(function (u) { return u.body !== body && document.contains(u.body); });
        underlined.push({ body: body, ranges: ranges });
        Object.keys(UNDERLINES).forEach(function (kind) {
            var marks = new Highlight();
            underlined.forEach(function (u) { u.ranges[kind].forEach(function (range) { marks.add(range); }); });
            CSS.highlights.set(UNDERLINES[kind], marks);
        });
    }

    function esc(t) {
        var d = document.createElement('div'); d.textContent = t == null ? '' : t;
        return d.innerHTML;
    }

    function mount(body, ctx, options) {
        options = options || {};
        var Seg = global.WamaSegments, Axis = global.WamaAxis, Agreement = global.WamaAgreement;
        var axis = ctx.axis();
        var routes = ctx.config.routes || {};
        body.classList.add('wama-brick-segments');
        // Ce que cette liste MONTRE : '' = le texte à corriger, sinon une autre version, lue une fois.
        var compares = !!options.compares, compared = ctx.config.compared || {};
        var sources = compared.sources || [], loaded = {};
        var source = compares && sources.length ? sources[0].key : '';
        var edited = function () { var v = ctx.value(); return Array.isArray(v) ? v : []; };
        var segsOf = function () { return source ? loaded[source] || [] : edited(); };
        var other = function () { return compares || !!source; };        // pas la liste où l'on corrige
        var editable = function () { return !!ctx.canEdit && !other(); };

        var banner = document.createElement('div');
        banner.className = 'alert alert-warning py-2 mb-2 small d-none';
        var list = document.createElement('div');
        list.className = 'wama-segments';
        body.appendChild(banner);
        body.appendChild(list);

        // ── Outils de l'en-tête : relecture, compacter, suivi de lecture ────────────────────
        var tools = document.createElement('span');
        tools.className = 'wama-segments-tools';
        tools.innerHTML =
            '<span class="wama-segments-review" title="Segments passés en revue">' +
            '<i class="fas fa-list-check"></i> <span data-segments="review-count">0 / 0</span>' +
            '<span class="review-bar"><span data-segments="review-fill"></span></span></span>' +
            '<button type="button" class="btn btn-sm btn-outline-emphasis py-0" data-segments="compact" ' +
            'title="Fusionner les segments consécutifs d\'un même locuteur"><i class="fas fa-compress"></i> Compacter</button>' +
            // L'inverse, sans rien perdre (Fabien, 2026-12-10) : la découpe de la transcription
            // (le rôle lu `options.latest`), le texte corrigé, les locuteurs et « revu » gardés.
            (options.latest ?
                '<button type="button" class="btn btn-sm btn-outline-emphasis py-0" data-segments="restore-cut" ' +
                'title="Revenir à la découpe de la transcription — vos corrections (texte, locuteurs, revu) sont gardées">' +
                '<i class="fas fa-expand"></i> Découpe d\'origine</button>' : '');
        // Le verrou « suivre la lecture » : la brique commune (`WamaFollow`, extraite d'ici le
        // 2026-11-12 quand la partition l'a demandé), gardé pour ce lecteur.
        var follow = global.WamaFollow.lock(FOLLOW_KEY, {
            on: 'Suivi de lecture ACTIVÉ — clic pour débrayer',
            off: 'Suivre la lecture (la liste suit l\'audio même en édition)' });
        follow.button.dataset.segments = 'follow';
        tools.appendChild(follow.button);

        var reviewBtn = document.createElement('button');
        reviewBtn.type = 'button';
        reviewBtn.className = 'btn btn-sm btn-outline-emphasis py-0';
        reviewBtn.dataset.segments = 'review-next';
        tools.insertBefore(reviewBtn, tools.querySelector('[data-segments="compact"]'));

        // Le choix de la SOURCE, dès qu'il y a quelque chose à comparer. La seconde liste n'a que lui.
        var pick = document.createElement('select');
        pick.className = 'form-select form-select-sm wama-segments-source';
        pick.dataset.segments = 'source';
        pick.title = 'Ce que montre cette liste';
        pick.setAttribute('aria-label', pick.title);
        [{ key: '', label: 'Texte à corriger' }].concat(sources).forEach(function (s) {
            pick.appendChild(new Option(s.label, s.key));
        });
        var head = tools;
        if (compares) {
            head = document.createElement('span');
            head.className = 'wama-segments-tools';
        }
        if (sources.length) head.insertBefore(pick, head.firstChild);

        var activeIndex = -1, selIndex = -1, quiet = false, renderedSig = null;

        function names() {
            // Les locuteurs d'une autre version ont LEURS étiquettes : ces noms ne les désignent pas.
            if (source && source !== 'output') return {};
            return ((ctx.settings() || {}).values || {})[options.names] || {};
        }
        function signature() {
            return JSON.stringify([names(), segsOf().map(function (s) {
                return [s.start_time, s.end_time, s.speaker_id, s.text, !!s.reviewed];
            })]);
        }

        // ── Rendu ───────────────────────────────────────────────────────────────────────────
        function render() {
            var map = names();
            list.innerHTML = segsOf().map(function (s, i) {
                var nm = Seg.speakerName(s.speaker_id, map);
                return (
                    '<div class="seg-row' + (s.reviewed ? ' seg-reviewed' : '') + '" data-i="' + i +
                        '" data-start="' + (s.start_time || 0) + '" data-end="' + (s.end_time || 0) + '">' +
                    (other() ? '' : '<span class="seg-drag" draggable="true" data-i="' + i +
                        '" title="Glisser sur un autre segment pour fusionner"><i class="fas fa-grip-vertical"></i></span>') +
                    // Une référence peut n'avoir aucun temps : rien à écouter, rien à placer.
                    '<span class="seg-time">' + (s.start_time == null ? '—' : Axis.formatTime(s.start_time)) + '</span>' +
                    '<div class="seg-speaker"><input type="text" value="' + esc(s.speaker_id || '') +
                        '" placeholder="Loc." data-i="' + i + '"' + (editable() ? '' : ' readonly') + '>' +
                        ((nm && nm !== (s.speaker_id || '')) ?
                            '<span class="seg-spk-name" title="' + esc(nm) + '">' + esc(nm) + '</span>' : '') +
                    '</div>' +
                    (s.start_time == null ? '' : '<button class="seg-play btn btn-sm btn-outline-info py-0 px-2" data-i="' + i +
                        '" title="Écouter ce segment"><i class="fas fa-play fa-xs"></i></button>') +
                    '<div class="seg-text-wrap"><div class="seg-text" contenteditable="' + (editable() ? 'true' : 'false') +
                        '" data-i="' + i + '" spellcheck="' + !other() + '">' + esc(s.text || '') + '</div></div>' +
                    (other() ? '' : '<button class="seg-review btn btn-sm py-0 px-1" data-i="' + i +
                        '" title="Marquer revu / non revu"><i class="fas fa-check"></i></button>') +
                    '</div>');
            }).join('') || (source ? '<div class="wama-segments-empty">Aucun segment dans cette version.</div>' : '');
            list.classList.toggle('is-other', other());
            // Ce qui ne vaut que pour le texte à corriger s'efface devant une autre version.
            ['.wama-segments-review', '[data-segments="compact"]', '[data-segments="restore-cut"]'].forEach(function (sel) {
                var tool = tools.querySelector(sel);
                if (tool) tool.classList.toggle('d-none', other());
            });
            renderedSig = signature();
            var a = activeIndex; activeIndex = -1; highlight(a, true);
            if (selIndex >= 0 && !editing()) markSelected(selIndex);
            updateReviewProgress();
            paint();
        }

        // ── Ce qu'il reste à revoir : l'accord des versions, segment par segment ──────────────
        // `known` garde la réponse par segment (sa place et son texte) : ce qui n'a pas changé garde sa
        // couleur pendant que la suivante se lit.
        var agreementUrl = ctx.config.agreement_url || '';
        var known = {}, asked = null, asking = null, round = 0, chosenFilter = null;
        var SEVERITY_RANK = { ok: 0, warn: 1, error: 2 };

        function identity(s) { return [s.start_time, s.end_time, s.text || ''].join('|'); }
        function filter() { return chosenFilter || Agreement.filterFor(Agreement.fidelity(ctx)); }
        /** La marque d'un segment sur l'échelle commune, `null` si rien n'en dit rien. */
        function markOf(s) {
            if (agreementUrl) return known[identity(s)] || null;
            var rank = SEVERITY_RANK[Seg.severity(s)];
            return rank == null ? null : { level: Agreement.LEVELS[rank], exact: true, places: [] };
        }
        function saidOf(s, i, mark) {
            return agreementUrl ? Agreement.said(mark)
                : Seg.tooltip(s, i) + '\n(une seule version : couleur de la ' +
                  (s.coh_severity ? 'cohérence' : 'confiance du modèle') + ', pas d’un accord)';
        }

        function paint() {
            var ranges = { attention: [], divergence: [], minor: [] }, small = filter() === 'all';
            segsOf().forEach(function (s, i) {
                var row = rowAt(i), mark = markOf(s);
                if (!row) return;
                if (!mark || !mark.level) { delete row.dataset.level; return; }
                row.dataset.level = mark.level;
                row.dataset.exact = String(!!mark.exact);
                row.style.setProperty('--seg-level', Agreement.color(mark));
                row.querySelector('.seg-time').title = saidOf(s, i, mark);
                var node = row.querySelector('.seg-text').firstChild;
                if (!node || node.nodeType !== 3) return;
                (mark.places || []).forEach(function (p) {
                    var kind = p[2] === Agreement.LEVELS[0] ? (p[3] || !small ? '' : 'minor') : p[2];
                    if (!ranges[kind] || p[1] > node.length) return;
                    var range = document.createRange();
                    range.setStart(node, p[0]); range.setEnd(node, p[1]);
                    ranges[kind].push(range);
                });
            });
            underline(body, ranges);             // ne change rien au texte édité
            showLeft();
        }

        function reviewMarks() {
            return segsOf().map(function (s) {
                var mark = markOf(s);
                return mark ? { level: mark.level, exact: mark.exact, reviewed: !!s.reviewed } : null;
            });
        }
        function showLeft() {
            var marks = reviewMarks(), left = Agreement.left(marks, filter());
            reviewBtn.classList.toggle('d-none', !marks.some(Boolean));
            reviewBtn.innerHTML = '<i class="fas fa-forward-step"></i> À revoir (' + left + ')';
            reviewBtn.disabled = !left;
            reviewBtn.title = left ? 'Passage suivant à revoir (N ; Maj+N : le précédent)'
                : 'Plus rien à revoir à ce niveau du filtre';
        }
        function goReview(way) {
            var from = selIndex >= 0 ? selIndex : activeIndex >= 0 ? activeIndex : (way > 0 ? -1 : 0);
            var at = Agreement.next(reviewMarks(), from, filter(), way);
            if (at < 0) {
                if (global.WamaApp) WamaApp.toast('Plus rien à revoir à ce niveau.', 'success');
                return;
            }
            if (document.activeElement && editing()) document.activeElement.blur();
            selectSeg(at);
            axis.seek(segsOf()[at].start_time || 0);
        }
        reviewBtn.addEventListener('click', function () { goReview(1); });

        /** Lire l'accord des segments du moment, une fois la frappe posée. */
        function askAgreement(wait) {
            if (!agreementUrl) return;
            var shown = segsOf().map(function (s) {
                return { start_time: s.start_time, end_time: s.end_time, text: s.text || '' };
            }), body = JSON.stringify({ segments: shown, version: !!source });
            clearTimeout(asking);               // une frappe annulée annule aussi la lecture qui l'attendait
            if (body === asked) return;
            asking = setTimeout(function () {
                var mine = ++round;
                asked = body;
                WamaApp.csrfFetch(agreementUrl, WamaApp.csrfToken(), {
                    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body,
                }).then(WamaApp.jsonOrExplain).then(function (res) {
                    if (mine !== round) return;                 // une lecture plus récente est partie
                    known = {};
                    shown.forEach(function (s, i) { known[identity(s)] = (res.segments || [])[i]; });
                    paint();
                }).catch(function () { if (mine === round) asked = null; });   // la prochaine reprend
            }, wait || 0);
        }

        function refresh() {
            if (source) return;                  // une autre version ne suit pas ce qu'on tape
            askAgreement(quiet ? 700 : 150);
            if (quiet) { renderedSig = signature(); return; }
            if (signature() !== renderedSig) render();
            else updateReviewProgress();
            showBanner();
        }

        function rowAt(i) { return list.querySelector('.seg-row[data-i="' + i + '"]'); }
        function texts() { return Array.prototype.slice.call(list.querySelectorAll('.seg-text')); }
        /** Le mode Édition : le clavier est à un champ (un locuteur, « aller à »…) ou à un texte. */
        function editing() {
            var a = document.activeElement;
            if (!a) return false;
            if (a.tagName === 'INPUT' || a.tagName === 'TEXTAREA') return true;
            return !!(a.classList && a.classList.contains('seg-text'));
        }
        function scrollIntoBody(row) { global.WamaFollow.into(body, row); }

        /** Le segment JOUÉ se surligne ; la liste le suit en Navigation, ou toujours sous verrou. */
        function highlight(idx, force) {
            if (idx === activeIndex && !force) return;
            var prev = list.querySelector('.seg-row.seg-active');
            if (prev) prev.classList.remove('seg-active');
            activeIndex = idx;
            if (idx < 0) return;
            var row = rowAt(idx);
            if (!row) return;
            row.classList.add('seg-active');
            // La seconde liste n'a pas de champ : elle suit même pendant qu'on tape dans la première.
            if (!force && (compares || follow.locked() || !editing())) scrollIntoBody(row);
        }

        function updateReviewProgress() {
            var all = segsOf(), done = 0;
            all.forEach(function (s) { if (s && s.reviewed) done++; });
            tools.querySelector('[data-segments="review-count"]').textContent = done + ' / ' + all.length;
            tools.querySelector('[data-segments="review-fill"]').style.width =
                (all.length ? done / all.length * 100 : 0) + '%';
            showLeft();
        }

        // ── Gestes d'édition ────────────────────────────────────────────────────────────────
        /** Un geste de FRAPPE : la valeur modifiée en place, une rafale = un cran, la liste ne se
         *  redessine pas (le champ édité garderait sinon son curseur perdu). */
        function typed(fn) {
            quiet = true;
            try { ctx.edit(function (v) { fn(v); return v; }, { burst: true, inPlace: true }); }
            finally { quiet = false; }
            updateReviewProgress();
        }
        function markReviewed(v, i) {
            if (v[i] && !v[i].reviewed) {
                v[i].reviewed = true;
                var row = rowAt(i);
                if (row) row.classList.add('seg-reviewed');
            }
        }
        list.addEventListener('input', function (e) {
            var t = e.target, i = parseInt(t.dataset.i, 10);
            if (isNaN(i)) return;
            if (t.classList.contains('seg-text')) {
                typed(function (v) { v[i].text = t.textContent; markReviewed(v, i); });
            } else if (t.tagName === 'INPUT') {
                typed(function (v) { v[i].speaker_id = t.value; markReviewed(v, i); });
            }
        });

        list.addEventListener('click', function (e) {
            var rev = e.target.closest('.seg-review');
            if (rev) {
                var i = parseInt(rev.dataset.i, 10);
                if (isNaN(i) || !segsOf()[i]) return;
                quiet = true;
                try {
                    ctx.edit(function (v) { v[i].reviewed = !v[i].reviewed; return v; },
                             { inPlace: true, untracked: true });
                } finally { quiet = false; }
                var row = rev.closest('.seg-row');
                if (row) row.classList.toggle('seg-reviewed', !!segsOf()[i].reviewed);
                updateReviewProgress();
                return;
            }
            var btn = e.target.closest('.seg-play');
            if (btn) {
                var k = parseInt(btn.dataset.i, 10);
                if (isNaN(k)) return;
                axis.playFrom(segsOf()[k].start_time || 0);       // le shuttle se rend d'abord
                highlight(k);
                return;
            }
            // Un clic dans une autre version y choisit le passage : la liste d'en face le montre.
            var hit = other() && e.target.closest('.seg-row');
            if (hit) {
                var at = parseInt(hit.dataset.i, 10), chosen = segsOf()[at];
                selectSeg(at);
                if (chosen && chosen.start_time != null) axis.seek(chosen.start_time);
            }
        });

        // Glisser la poignée ⋮⋮ d'un segment sur un autre : fusion de la plage.
        var dragIndex = -1;
        list.addEventListener('dragstart', function (e) {
            var h = e.target.closest('.seg-drag');
            if (!h) return;
            dragIndex = parseInt(h.dataset.i, 10);
            e.dataTransfer.effectAllowed = 'move';
            try { e.dataTransfer.setData('text/plain', String(dragIndex)); } catch (_) {}
            var row = h.closest('.seg-row');
            if (row) row.classList.add('seg-dragging');
        });
        list.addEventListener('dragover', function (e) {
            if (dragIndex < 0) return;
            var row = e.target.closest('.seg-row');
            if (!row) return;
            e.preventDefault();
            e.dataTransfer.dropEffect = 'move';
            list.querySelectorAll('.seg-drop-target').forEach(function (r) { r.classList.remove('seg-drop-target'); });
            if (parseInt(row.dataset.i, 10) !== dragIndex) row.classList.add('seg-drop-target');
        });
        list.addEventListener('drop', function (e) {
            if (dragIndex < 0) return;
            var row = e.target.closest('.seg-row');
            if (row) {
                e.preventDefault();
                var j = parseInt(row.dataset.i, 10), from = dragIndex;
                var merged = (!isNaN(j) && j !== from) ? Seg.mergeRange(segsOf(), from, j) : null;
                if (merged) { ctx.edit(function () { return merged; }); selectSeg(Math.min(from, j)); }
            }
            dragIndex = -1;
        });
        list.addEventListener('dragend', function () {
            dragIndex = -1;
            list.querySelectorAll('.seg-dragging, .seg-drop-target').forEach(function (r) {
                r.classList.remove('seg-dragging', 'seg-drop-target');
            });
        });

        // ── Sélection et édition ────────────────────────────────────────────────────────────
        function markSelected(i) {
            list.querySelectorAll('.seg-row.seg-selected').forEach(function (r) { r.classList.remove('seg-selected'); });
            var row = rowAt(i);
            if (row) { row.classList.add('seg-selected'); scrollIntoBody(row); }
        }
        /** Dire à l'autre liste le passage choisi ici ; et montrer ici celui qu'elle a choisi. */
        function tellPassage(seg) {
            if (sources.length && seg && seg.end_time != null) {
                ctx.emit('passage', { from: body, start: seg.start_time || 0, end: seg.end_time });
            }
        }
        function face(start, end) {
            list.querySelectorAll('.seg-row.seg-facing').forEach(function (r) { r.classList.remove('seg-facing'); });
            var row = rowAt(Seg.facing(segsOf(), start, end));
            if (row) { row.classList.add('seg-facing'); scrollIntoBody(row); }
        }
        ctx.on('passage', function (p) { if (p.from !== body) face(p.start, p.end); });
        function selectSeg(idx) {
            var segs = segsOf(), n = segs.length; if (!n) return;
            selIndex = Math.max(0, Math.min(n - 1, idx));
            markSelected(selIndex);
            // Le segment choisi est la SÉLECTION de l'axe (2026-11-26) : la lecture en boucle du
            // transport le parcourt. L'axe n'en connaît que le temps.
            var seg = segs[selIndex];
            // (Elle lisait `seg.start` / `seg.end`, que ces segments n'ont pas : la boucle ne prenait
            // jamais le segment choisi — vu le 2026-12-29.)
            if (axis && axis.setSelection && seg) axis.setSelection([[seg.start_time, seg.end_time]]);
            tellPassage(seg);
        }
        function caretAt(el, offset) {
            try {
                var node = (offset != null && el.firstChild && el.firstChild.nodeType === 3) ? el.firstChild : null;
                var rg = document.createRange();
                if (node) { rg.setStart(node, Math.max(0, Math.min(node.length, offset))); rg.collapse(true); }
                else { rg.selectNodeContents(el); rg.collapse(false); }
                var s = global.getSelection(); s.removeAllRanges(); s.addRange(rg);
            } catch (_) {}
        }
        /** Édite le segment `idx` — curseur en fin de texte, ou à `offset`. */
        function enterEdit(idx, offset) {
            var t = texts(); if (!t.length) return;
            var el = t[Math.max(0, Math.min(t.length - 1, idx < 0 ? 0 : idx))];
            el.focus();
            caretAt(el, offset);
        }
        function focusSeg(dir) {
            var t = texts(); if (!t.length) return;
            var idx = t.indexOf(document.activeElement);
            if (idx === -1) idx = dir > 0 ? -1 : 0;
            enterEdit(Math.max(0, Math.min(t.length - 1, idx + dir)));
        }
        function caretOffset(el) {
            var sel = global.getSelection();
            if (!sel.rangeCount) return (el.textContent || '').length;
            var r = sel.getRangeAt(0).cloneRange();
            r.selectNodeContents(el);
            r.setEnd(sel.getRangeAt(0).endContainer, sel.getRangeAt(0).endOffset);
            return r.toString().length;
        }
        /** Navigation : la lecture au début du segment suivant / précédent, sans la lancer. */
        function seekSegment(dir) {
            var all = segsOf(); if (!all.length) return;
            var t = axis.time(), cur = Seg.indexAt(all, t);
            if (cur < 0) {
                cur = 0;
                for (var k = 0; k < all.length; k++) { if ((all[k].start_time || 0) <= t) cur = k; }
            }
            var i = Math.max(0, Math.min(all.length - 1, cur + dir));
            selectSeg(i);
            axis.seek(all[i].start_time || 0);
        }
        list.addEventListener('focusin', function (e) {
            if (e.target.classList && e.target.classList.contains('seg-text')) {
                var i = texts().indexOf(e.target);
                if (i >= 0) { selIndex = i; tellPassage(segsOf()[i]); }
                list.querySelectorAll('.seg-row.seg-selected').forEach(function (r) { r.classList.remove('seg-selected'); });
            }
        });
        list.addEventListener('focusout', function (e) {
            ctx.history.endBurst();      // quitter un champ ferme la rafale : la frappe suivante = un cran neuf
            if (e.target.classList && e.target.classList.contains('seg-text')) {
                setTimeout(function () { if (!editing()) selectSeg(selIndex); }, 0);
            }
        });

        function splitHere(i, off) {
            ctx.edit(function (v) { return Seg.splitAt(v, i, off); });
            enterEdit(i + 1, 0);
        }
        function mergeHere(i, j) {
            var res = Seg.mergeAt(segsOf(), i, j);
            ctx.edit(function () { return res.segments; });
            enterEdit(i, res.join);
        }

        tools.querySelector('[data-segments="compact"]').addEventListener('click', function () {
            ctx.edit(function (v) { return Seg.compact(v); });
        });
        var restoreBtn = tools.querySelector('[data-segments="restore-cut"]');
        if (restoreBtn) restoreBtn.addEventListener('click', function () {
            var say = function (m, k) { if (global.WamaApp) WamaApp.toast(m, k); };
            var res = Seg.restoreCut(segsOf(), latest());
            if (!res.split) { say('La découpe est déjà celle de la transcription.', 'info'); return; }
            ctx.edit(function () { return res.segments; });        // un geste : Ctrl+Z le défait
            say(res.split + ' coupe' + (res.split > 1 ? 's' : '') + ' retrouvée' + (res.split > 1 ? 's' : '') +
                ' — vos corrections sont gardées, et ce geste s\'annule.', 'success');
        });

        // ── Verrou « suivre la lecture » (Alt+L) : mis, il ramène aussitôt le segment joué ────
        follow.onLock = function () {
            var row = activeIndex >= 0 ? rowAt(activeIndex) : null;
            if (row) row.scrollIntoView({ block: 'center', behavior: 'smooth' });
        };

        // ── « Charger la dernière transcription » (un rôle lu, `options.latest`) ────────────
        function latest() {
            var v = options.latest ? (ctx.reads() || {})[options.latest] : null;
            return Array.isArray(v) ? v : [];
        }
        var bannerClosed = false;
        function showBanner() {
            var shown = editable() && !bannerClosed && options.latest && (ctx.context() || {}).corrected && latest().length;
            banner.classList.toggle('d-none', !shown);
        }
        banner.innerHTML = 'Vous éditez <strong>votre correction</strong>. Si vous avez relancé la transcription, ' +
            'vous pouvez charger la dernière version générée (cela remplacera votre correction).' +
            '<button type="button" class="btn btn-sm btn-outline-warning mt-1 w-100" data-segments="load-latest">' +
            'Charger la dernière transcription</button>';
        banner.querySelector('[data-segments="load-latest"]').addEventListener('click', function () {
            var fresh = latest();
            if (!fresh.length) { if (global.WamaApp) WamaApp.toast('Aucune nouvelle transcription disponible.', 'info'); return; }
            if (!confirm('Charger la dernière transcription générée ?\nVotre correction actuelle sera remplacée (annulable avec Ctrl+Z).')) return;
            ctx.edit(function () { return JSON.parse(JSON.stringify(fresh)); });
            bannerClosed = true;
            showBanner();
        });

        // ── Clavier — par le clavier commun (`WamaKeys`, 2026-10-29) : une brique prioritaire de la
        // page. Elle écoutait en CAPTURE pour prendre Échap avant la ligne de temps (qui, sinon,
        // sortirait aussi de l'outil Bornes) : le module donne désormais une touche à UN seul. En
        // saisie (`typing`), la règle d'avant : dans un texte de segment toute touche lui arrive
        // (Tab, fusion, coupe…), dans un champ seulement Ctrl / Alt / Échap. Un contrôle atteint
        // au clavier garde Entrée et Espace, une liste ses flèches (règle du module). ───────────
        // Une seule des deux listes écoute : celle où l'on corrige.
        if (!compares) global.WamaKeys.register({ owner: 'segment_list', scope: 'page',
                                   typing: function (e) {
                                       return !!(e.target && e.target.isContentEditable) || e.key === 'Escape'
                                           || e.ctrlKey || e.metaKey || e.altKey;
                                   },
                                   handle: function (e) {
            var inField = editing();
            var tgt = e.target;
            // Frappe dans un champ (aller à, locuteur…) : ni transport ni navigation, sauf Ctrl/Alt/Échap.
            if (tgt && (tgt.tagName === 'INPUT' || tgt.tagName === 'TEXTAREA' || tgt.tagName === 'SELECT')
                && !e.ctrlKey && !e.metaKey && !e.altKey && e.key !== 'Escape') return false;
            // L'ACTION de la frappe, lue à la table de la brique (`WamaKeys.action`, 2026-11-12) —
            // la même action vaut dans les deux modes : en Édition elle change de champ, en
            // Navigation elle déplace la sélection ou la lecture.
            var act = global.WamaKeys.action(e, 'segment_list', SEGMENT_KEYS);
            if (act === 'toggle_follow') { follow.toggle(); return true; }
            if ((act === 'review_next' || act === 'review_previous') && (e.altKey || !inField)) {
                goReview(act === 'review_next' ? 1 : -1);
                return true;
            }
            if (e.key === 'Escape') {
                if (!inField) return false;
                document.activeElement.blur();
                return true;
            }
            if (act === 'step_previous' || act === 'step_next') {
                var d = act === 'step_next' ? 1 : -1;
                if (inField) focusSeg(d); else selectSeg(selIndex < 0 ? 0 : selIndex + d);
                return true;
            }
            if (act === 'seek_previous' || act === 'seek_next') {
                if (!segsOf().length) return false;
                var dir = act === 'seek_next' ? 1 : -1;
                if (inField) focusSeg(dir); else seekSegment(dir);
                return true;
            }
            var a = document.activeElement;
            if (inField && a.classList && a.classList.contains('seg-text')) {
                var i = parseInt(a.dataset.i, 10);
                if (!isNaN(i)) {
                    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { splitHere(i, caretOffset(a)); return true; }
                    var off = caretOffset(a), len = (a.textContent || '').length;
                    if (e.key === 'Delete' && off >= len && i < segsOf().length - 1) { mergeHere(i, i + 1); return true; }
                    if (e.key === 'Backspace' && off === 0 && i > 0) { mergeHere(i - 1, i); return true; }
                }
            }
            if (inField) return false;                             // en Édition, le reste sert à taper
            if (act === 'select_previous') { selectSeg(selIndex < 0 ? 0 : selIndex - 1); return true; }
            if (act === 'select_next') { selectSeg(selIndex < 0 ? 0 : selIndex + 1); return true; }
            if ((act === 'cut' || act === 'edit') && !editable()) return false;
            if (act === 'cut') {
                // Couper à la TÊTE DE LECTURE — les ciseaux de l'outil Bornes (`WamaSegments.cutAt`).
                Seg.cutAt({ url: routes.retime, segments: segsOf(), t: axis.time(), duration: axis.duration(),
                            edit: function (fn) { ctx.edit(fn); }, select: ctx.select,
                            toast: function (m, k) { if (global.WamaApp) WamaApp.toast(m, k); } });
                return true;
            }
            if (act === 'edit') { enterEdit(selIndex); return true; }
            return false;
        } });

        // La page choisit un segment (bande de qualité, borne, aller à) : le sélectionner, ou
        // l'éditer s'il vient d'être créé (`focus`).
        ctx.on('select', function (p) {
            if (p.id == null || p.id < 0) return;
            if (other()) {                       // le rang est celui du texte à corriger, pas d'ici
                var said = edited()[p.id];
                if (said) face(said.start_time || 0, said.end_time || 0);
                return;
            }
            if (p.focus) enterEdit(p.id); else selectSeg(p.id);
        });
        ctx.on('settings', function () { if (signature() !== renderedSig) render(); else paint(); });
        ctx.on('review_filter', function (p) { chosenFilter = p.value; paint(); });
        axis.subscribe(function (st) {
            var i = Seg.indexAt(segsOf(), st.time);
            highlight(i);
            // « Aller à » un temps nommé (`goto`, dit par l'axe) : le segment qui s'y trouve est choisi.
            if (st.reason === 'goto' && !compares) {
                var there = source ? Seg.indexAt(edited(), st.time) : i;
                if (there >= 0) ctx.select(there);
            }
        });

        // ── Montrer une source ────────────────────────────────────────────────────────────────
        function redraw() {
            render();
            askAgreement();
            showBanner();
            highlight(Seg.indexAt(segsOf(), axis.time()));
        }
        function show(key) {
            source = key;
            pick.value = key;
            selIndex = -1;
            activeIndex = -1;
            if (!key || loaded[key]) { redraw(); return; }
            var note = document.createElement('div');
            note.className = 'wama-segments-empty';
            note.textContent = 'Lecture de cette version…';
            list.innerHTML = '';
            list.appendChild(note);
            fetch(compared.url + '?source=' + encodeURIComponent(key), { credentials: 'same-origin' })
                .then(WamaApp.jsonOrExplain).then(function (res) {
                    loaded[key] = res.segments || [];
                    if (source === key) redraw();
                }).catch(function (e) {
                    if (source === key) note.textContent = (e && e.message) || 'Version illisible.';
                });
        }
        pick.addEventListener('change', function () { show(pick.value); });

        show(source);
        return {
            tools: head,
            refresh: refresh,
            /** Où chaque segment est montré (`wama-edit-authors.js`) — le texte à corriger seulement. */
            authors: function () {
                var out = [];
                if (other()) return out;
                segsOf().forEach(function (s, i) {
                    var row = rowAt(i);
                    if (!row) return;
                    out.push({ path: [i, 'text'], node: row.querySelector('.seg-text'), from: 0, to: (s.text || '').length },
                             { path: [i, 'speaker_id'], el: row.querySelector('.seg-speaker') },
                             { path: [i, 'start_time'], el: row.querySelector('.seg-time') },
                             { path: [i, 'end_time'], el: row.querySelector('.seg-time') },
                             { path: [i, 'reviewed'], el: row.querySelector('.seg-review') });
                });
                return out;
            },
            help: 'Segments : ⋮⋮ glissé = fusionner une plage · ✓ = revu · N = passage suivant à revoir (liseré et mots '
                + 'soulignés : là où les versions diffèrent) · « Compacter » = un segment par tour de parole'
                + (sources.length ? ' · la liste de droite montre une autre version, choisie en haut (un clic : le même passage à gauche)' : '')
                + (options.latest ? ' · « Découpe d\'origine » = revenir à la découpe de la transcription, corrections gardées' : ''),
        };
    }

    global.WamaSurface.registerBrick('segment_list', { title: 'Segments', mount: mount });
})(window);
