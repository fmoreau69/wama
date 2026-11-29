/**
 * wama-time-zone.js — la ZONE TEMPORELLE d'un média : sa ligne complète, la ligne de sa piste
 * PRINCIPALE, et ses autres pistes à déplier (2026-11-28, `ROUTE §10.7.14` E1, E2, ㉑).
 *
 * Une brique AUTONOME, montable partout où un média est montré sur un axe : sous chaque face de
 * l'aperçu d'un élément (card détaillée, volet, échange de l'assistant — `media-preview.js`), et
 * demain sur une surface. Elle se pose SOUS le média et n'y change rien : repliée (son état par
 * défaut) elle n'est qu'une ligne de titre, ne crée aucun axe et ne lit aucune marque ; le
 * transport reste celui du média. Dépliée, elle monte la LIGNE DE TEMPS commune
 * (`wama-timeline.js`, sans onde) : la vue, ses gestes et sa sélection sont les siens.
 *
 * Ce qu'elle reçoit (`cfg`) :
 *   marks     l'index des pistes de la face, dit par l'aperçu (`media_marks.card_face_marks`) :
 *             `{main, held, url, edit_url?, tracks: [{key, label, kind, count?, status?,
 *             on_demand?, color_by, scale, steps, gestures, editable?, edited?}]}` — `edit_url` :
 *             la route d'action des gestes, dite à qui peut MODIFIER l'élément ; `editable` : la
 *             card peut ranger des gestes sur cette piste. Les deux réunis, la vue offre les
 *             gestes que la piste déclare (`wama-timeline.js`, `cfg.act`) : la zone les POSTE
 *             (`WamaApp.postSettings`, qui dit un refus) puis relit la ligne — le serveur seul
 *             calcule la piste telle que la card la montre. `cut` : la COUPE de ce fichier dans
 *             la card (`{hidden: [[début, fin], …], received}`, `media_marks`) — la zone la pose
 *             sur l'axe du média (il la saute, `axis.setCut`), la dit sous ses lignes (`cutSaid`)
 *             et la tient à jour : chaque ligne relue d'une piste de fichier la redit
 *   url       la route de marques de l'élément (`common:unified_marks`, dite par le serveur
 *             avec l'index : `marks.url`) — les LIGNES d'une piste
 *             n'y sont lues qu'à l'ouverture de la zone, et celles d'une autre piste quand on la
 *             déplie ; une piste trop longue pour une page se lit par la fenêtre montrée
 *   axis()    l'axe du média montré, demandé à l'ouverture (un son n'est posé sur un axe qu'alors)
 *   duration  la durée connue du média, en secondes (l'axe d'un son non chargé n'en a pas encore)
 *
 * Le repli se retient par navigateur (`localStorage`, une préférence pour toutes les zones).
 * Rend `{open(), close(), destroy()}`. Le calcul sans page (`worth`, `headline`, `lanes`, `note`,
 * `extentOf`, `query`) est gardé sous V8 (`tests_surfaces`).
 */
(function (global) {
    'use strict';

    var PREFERENCE = 'wama.timeZone.open';
    var PENDING_POLL_MS = 3000, PENDING_TRIES = 40;
    var WINDOW_WAIT_MS = 250;

    function el(tag, cls, attrs) {
        var e = document.createElement(tag);
        if (cls) e.className = cls;
        Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
        return e;
    }

    // ══ Sans page ═══════════════════════════════════════════════════════════════════════════════

    /** Une piste a-t-elle des lignes à montrer, ou en aura-t-elle sans qu'on le demande ? Une
     *  piste DÉCLARÉE (sans état) oui ; celle d'un fichier quand son analyse est prête ou en file.
     *  Une analyse à la demande jamais lancée, ou en échec : non. */
    function readable(track) {
        return !track.status || track.status === 'ready' || track.status === 'pending';
    }

    /** La zone vaut-elle d'être montrée ? Il faut que la card lise les lignes (`held`) et qu'une
     *  piste au moins en ait : un son dont rien n'a été analysé n'a pas de ligne de temps à
     *  déplier. */
    function worth(marks) {
        return !!(marks && marks.held && (marks.tracks || []).some(readable));
    }

    /** La piste de la ligne segmentée : la principale que l'index nomme si elle a des lignes,
     *  sinon la première qui en a. */
    function mainOf(marks) {
        var tracks = (marks && marks.tracks) || [];
        var named = tracks.filter(function (t) { return t.key === marks.main && readable(t); })[0];
        return named || tracks.filter(readable)[0] || null;
    }

    /** Ce que dit d'elle une piste dont on n'a pas (ou pas encore) les lignes. */
    function note(track) {
        if (track.status === 'pending') return 'analyse en cours…';
        if (track.status === 'failed') return 'analyse en échec';
        if (track.status === 'none') return track.on_demand ? 'pas encore analysée' : 'en attente';
        return '';
    }

    /** Le titre de la zone repliée : la piste principale, son nombre de marques quand il est
     *  connu, et combien d'autres pistes se déplient. */
    function headline(marks) {
        var main = mainOf(marks);
        if (!main) return 'Ligne de temps';
        var others = (marks.tracks || []).filter(function (t) { return t.key !== main.key; }).length;
        return 'Ligne de temps — ' + main.label + (main.count != null ? ' · ' + main.count : '')
            + (others ? ' · + ' + others + (others > 1 ? ' pistes' : ' piste') : '');
    }

    /** La durée que disent les pistes elles-mêmes (la fin de la dernière marque connue), à défaut
     *  de celle du média. */
    function extentOf(marks, duration) {
        var known = Number(duration);
        if (isFinite(known) && known > 0) return known;
        return ((marks && marks.tracks) || []).reduce(function (far, t) {
            return t.end != null && Number(t.end) > far ? Number(t.end) : far;
        }, 0);
    }

    /** Les LIGNES montrées, dans l'ordre de l'index : la principale, puis les pistes dépliées
     *  (`shown` : `{clé: vrai}`) — chacune avec ses lignes lues (`rows[clé]` : `{entries, total,
     *  status, partial, edited}`) et ce qu'elle dit en attendant. `gestures` : ceux que la page
     *  peut y POSER — ceux que la piste déclare, quand la card peut en ranger sur elle
     *  (`editable`) et que l'aperçu a dit où (`edit_url`, à qui peut modifier) ; `edited` : ce
     *  qu'elle porte déjà de gestes (la ligne relue, sinon l'index). */
    function lanes(marks, shown, rows) {
        var writable = !!(marks && marks.edit_url);
        var main = mainOf(marks);
        return ((marks && marks.tracks) || []).filter(function (t) {
            return (main && t.key === main.key) || (shown && shown[t.key]);
        }).map(function (t) {
            var read = (rows && rows[t.key]) || {};
            var state = read.status ? { status: read.status, on_demand: t.on_demand } : (read.entries ? {} : t);
            return {
                key: t.key, label: t.label, kind: t.kind, color_by: t.color_by, scale: t.scale,
                steps: t.steps, entries: read.entries || [],
                gestures: writable && t.editable ? (t.gestures || []) : [],
                edited: (read.edited != null ? read.edited : t.edited) || 0,
                total: read.total != null ? read.total : (t.count != null ? t.count : null),
                note: read.error ? 'illisible' : (read.partial ? 'zoomer pour tout voir'
                                                  : (read.entries ? '' : (note(state) || 'lecture…'))),
            };
        });
    }

    /** Ce que la zone DIT de la COUPE de la face (`marks.cut` : `{hidden: [[début, fin], …],
     *  received}`, `ROUTE §10.7.14 ⑱`) : le temps que la card masque de ce fichier, et qui en
     *  tient compte — l'aperçu le saute toujours ; le traitement ne le reçoit pas quand l'app le
     *  déclare (`received`), sinon il lit encore le fichier entier, et c'est dit. '' sans masque. */
    function cutSaid(cut) {
        var hidden = (cut && cut.hidden) || [];
        if (!hidden.length) return '';
        var total = hidden.reduce(function (sum, r) { return sum + (Number(r[1]) - Number(r[0])); }, 0);
        var D = global.WamaDurations;
        return 'Coupe : ' + (D ? D.clock(total) : Math.floor(total) + ' s') + ' masqué — l\'aperçu le saute, '
            + (cut.received ? 'le traitement ne le reçoit pas.'
                            : 'le traitement de cette application lit encore le fichier entier.');
    }

    /** La demande des lignes d'une piste à la route de marques : la piste, la fenêtre montrée
     *  (`span` : `[début, fin]`), et `poll` quand la zone REDEMANDE — une piste en file qu'elle
     *  attend, une fenêtre qu'elle relit. Seule l'ouverture d'une piste relance une analyse en
     *  échec (la règle des pics fins de l'onde : un sondage ne relance rien). */
    function query(key, span, again) {
        return '?track=' + encodeURIComponent(key)
            + (span ? '&start=' + span[0] + '&end=' + span[1] : '') + (again ? '&poll=1' : '');
    }

    // ══ La brique ═══════════════════════════════════════════════════════════════════════════════

    function remembered() {
        try { return global.localStorage.getItem(PREFERENCE) === '1'; } catch (e) { return false; }
    }
    function remember(open) {
        try { global.localStorage.setItem(PREFERENCE, open ? '1' : '0'); } catch (e) { /* navigation privée */ }
    }

    function mount(host, cfg) {
        cfg = cfg || {};
        var marks = cfg.marks || {};
        if (!host || !worth(marks) || !cfg.url || !global.WamaTimeline) return null;
        var rows = {}, shown = {}, timeline = null, alive = true, windowTimer = null, span = null;
        var axis = null;

        var root = el('div', 'wama-time-zone', { 'data-time-zone': '' });
        var head = el('button', 'wama-time-zone-head', { type: 'button', 'aria-expanded': 'false',
            title: 'Déplier la ligne de temps : sa piste principale, ses autres pistes' });
        var body = el('div', 'wama-time-zone-body');
        body.hidden = true;
        var bar = el('div', 'wama-time-zone-bar');
        var chips = el('div', 'wama-time-zone-tracks');
        var view = el('div', 'wama-time-zone-view');
        var cutLine = el('div', 'wama-time-zone-cut', { 'data-time-zone-cut': '' });
        cutLine.hidden = true;
        body.appendChild(bar); body.appendChild(view); body.appendChild(cutLine);
        root.appendChild(head); root.appendChild(body);
        host.appendChild(root);
        // La zone garde ses gestes : ni le double-clic de l'aperçu (la visionneuse), ni le clic de
        // la card (sa sélection) ne les reçoivent.
        ['click', 'dblclick'].forEach(function (name) {
            root.addEventListener(name, function (e) { e.stopPropagation(); });
        });

        function title() {
            head.innerHTML = '';
            var caret = el('i', 'fas ' + (body.hidden ? 'fa-chevron-right' : 'fa-chevron-down'));
            var text = el('span');
            text.textContent = headline(marks);
            head.appendChild(caret); head.appendChild(text);
        }
        function redraw() { if (timeline) timeline.redraw(); }
        /** La COUPE de la face, telle que le serveur vient de la dire : l'axe du média la saute,
         *  et la zone dit ce qu'elle masque et qui en tient compte. */
        function applyCut() {
            if (axis && axis.setCut) axis.setCut((marks.cut && marks.cut.hidden) || []);
            cutLine.textContent = cutSaid(marks.cut);
            cutLine.hidden = !cutLine.textContent;
        }

        /** Lit les lignes d'une piste : entière si elle tient dans une page, sinon la fenêtre
         *  montrée ; une analyse en file se redemande. Rend la promesse de la lecture faite. */
        function read(key, span, tries) {
            // Une face remplacée emporte sa zone : plus rien ne se relit pour elle.
            if (!alive || root.isConnected === false) return Promise.resolve();
            return fetch(cfg.url + query(key, span, !!span || (tries || 0) > 0), { credentials: 'same-origin' })
                .then(function (r) { return r.json(); })
                .then(function (d) {
                    if (!alive) return;
                    var kept = rows[key] || {};
                    if (d.error) { rows[key] = { error: d.error }; redraw(); return; }
                    if (d.status && !d.marks) {
                        rows[key] = { status: d.status };
                        redraw();
                        if (d.status === 'pending' && (tries || 0) < PENDING_TRIES) {
                            setTimeout(function () { read(key, span, (tries || 0) + 1); }, PENDING_POLL_MS);
                        }
                        return;
                    }
                    // Plus de marques qu'une page n'en rend : la piste se lit par FENÊTRE, et dit
                    // qu'elle n'est pas entière tant que la fenêtre en tient davantage.
                    var windowed = kept.windowed || (!span && d.next_offset != null);
                    rows[key] = { entries: d.marks || [], windowed: windowed, edited: d.edited || 0,
                                  total: span ? kept.total : d.total, partial: d.next_offset != null };
                    marks.tracks.forEach(function (t) {
                        if (t.key === key && !span) { t.count = d.total; delete t.status; }
                    });
                    // La piste d'un fichier vient avec la coupe de ce fichier (après un geste :
                    // celle qu'il vient de faire).
                    if (d.cut) { marks.cut = d.cut; applyCut(); }
                    title();
                    redraw();
                })
                .catch(function () { if (alive) { rows[key] = { error: true }; redraw(); } });
        }

        /** POSE un geste de la card sur la piste `key` (`body` : ce que dit la vue, `offered`) :
         *  l'écriture commune d'un réglage (`WamaApp.postSettings` — le refus du serveur est dit),
         *  puis la ligne RELUE telle que la card la montre. Promesse de vrai, faux si refusé. */
        function act(key, body) {
            var App = global.WamaApp;
            if (!App || !App.postSettings) return Promise.resolve(false);
            return App.postSettings(marks.edit_url, JSON.stringify(Object.assign({ track: key }, body)))
                .then(function (done) {
                    if (!done) return false;
                    // Une piste lue par fenêtre se relit par la fenêtre montrée.
                    var kept = rows[key] || {};
                    return read(key, kept.windowed ? span : null).then(function () { return true; });
                });
        }

        function chip(track) {
            var b = el('button', 'btn btn-sm wama-time-zone-chip', { type: 'button', 'data-track': track.key });
            var said = note(track);
            b.textContent = track.label + (track.count != null ? ' ' + track.count : '');
            b.title = said ? track.label + ' — ' + said : 'Montrer ou retirer la ligne « ' + track.label + ' »';
            b.disabled = !readable(track);
            b.setAttribute('aria-pressed', 'false');
            b.addEventListener('click', function () {
                shown[track.key] = !shown[track.key];
                b.classList.toggle('active', !!shown[track.key]);
                b.setAttribute('aria-pressed', shown[track.key] ? 'true' : 'false');
                if (shown[track.key] && !rows[track.key]) read(track.key);
                redraw();
            });
            return b;
        }

        function build() {
            axis = cfg.axis ? cfg.axis() : null;
            if (!axis) return false;
            applyCut();
            var main = mainOf(marks);
            timeline = global.WamaTimeline.mount(view, {
                axis: axis,
                options: { wave: false, overview: true, zoom: true, loop: true, checks: true,
                           window: 'all', minView: 0.5, wheel: 'ctrl' },
                tracks: function () { return lanes(marks, shown, rows); },
                duration: function () { return extentOf(marks, cfg.duration); },
                // Les gestes ne s'offrent qu'à qui l'aperçu a dit où les poser.
                act: marks.edit_url ? act : null,
                windowed: function (start, end) {
                    span = [start, end];
                    clearTimeout(windowTimer);
                    windowTimer = setTimeout(function () {
                        Object.keys(rows).forEach(function (key) {
                            if (rows[key].windowed) read(key, [start, end]);
                        });
                    }, WINDOW_WAIT_MS);
                },
            });
            if (timeline.tools) bar.appendChild(timeline.tools);
            marks.tracks.filter(function (t) { return !main || t.key !== main.key; })
                .forEach(function (t) { chips.appendChild(chip(t)); });
            if (chips.childNodes.length) bar.appendChild(chips);
            if (main) read(main.key);
            return true;
        }

        function open(keep) {
            if (!timeline && !build()) return;
            body.hidden = false;
            head.setAttribute('aria-expanded', 'true');
            root.classList.add('open');
            title();
            redraw();                       // la zone vient de prendre sa largeur
            if (keep !== false) remember(true);
        }
        function close(keep) {
            body.hidden = true;
            head.setAttribute('aria-expanded', 'false');
            root.classList.remove('open');
            title();
            if (keep !== false) remember(false);
        }
        head.addEventListener('click', function () { if (body.hidden) open(); else close(); });

        title();
        if (remembered()) open(false);
        return {
            open: open, close: close,
            destroy: function () {
                alive = false;
                clearTimeout(windowTimer);
                if (root.parentNode) root.parentNode.removeChild(root);
            },
        };
    }

    global.WamaTimeZone = {
        mount: mount,
        worth: worth, mainOf: mainOf, headline: headline, lanes: lanes, note: note,
        extentOf: extentOf, readable: readable, query: query, cutSaid: cutSaid,
    };
})(window);
