/**
 * wama-timeline.js — la LIGNE DE TEMPS commune : une VUE du temps, abonnée à l'axe (2026-10-21,
 * ROUTE §F3b, redécoupage décidé par Fabien le même jour).
 *
 * Quatre niveaux, chacun à sa place : l'AXE est le temps (`wama-axis.js`), le TRANSPORT ses
 * commandes (`wama-transport.js`), les VUES le regardent — celle-ci, la vidéo, la partition —, et
 * les OUTILS DE DOMAINE agissent sur une donnée pendant la lecture. La ligne de temps ne pilote
 * l'axe que par les gestes d'une vue (un clic y amène la lecture) ; elle ne connaît aucun
 * transport, et le transport ne la connaît pas (`WAMA_DATA_WORLD §5bis`).
 *
 * Elle était, jusqu'à ce redécoupage, un ensemble d'options du transport : même calcul, même rendu
 * — les gestes ont été DÉPLACÉS de la page de correction du transcriber (`edit.js`, R166) puis du
 * transport ; parité attestée par le scénario `transcriber.editor_parity`.
 *
 * Ce qu'elle montre : l'onde FENÊTRÉE sur pics fins (zoom de 4 s à la durée, molette, glisser,
 * pincer) ; le zoom et la fenêtre visible sont un réglage de la VUE, pas du temps. Options :
 *   segments    couches des segments sur l'onde : repères, silences hachurés
 *   quality     bande de qualité des segments (clic = écouter)    minimap  vue d'ensemble
 *   zoom        boutons de zoom
 *   boundaries  'retime' : outil Bornes (glisser une borne, couper, créer dans un silence ; C) — un
 *               outil de la vue sur les segments, le calcul est serveur (`WamaSegments.retime`)
 * Ce qui vient de la page (`cfg`) : `axis`, `segments()` (la suite montrée), `edit(fn)` (un geste
 * de structure), `select(i, {focus})`, `routes` (`retime`), `densePeaks(poll)` (promesse des pics
 * fins), `bands()` — des plages que d'autres MARQUENT (`[{start, end, color}]`, `end` nul = jusqu'à
 * la tête de lecture : la plage qu'un mode d'écriture enregistre).
 * Rend `{load, redraw, splitAtTime, tools, help}` ; `tools` (zoom, Bornes) se place où la page
 * veut — le titre de la brique, sur une surface.
 *
 * Les PISTES (2026-11-28, `ROUTE §10.7.14` — la zone temporelle d'une card, E1 et E2) : avec
 * `cfg.tracks()` la vue dessine UNE LIGNE PAR PISTE de marques sous les noms communs (`start`,
 * `end` — nul = ouvert —, ou `time` ; `catalog/marks`), colorées selon ce que la piste DÉCLARE
 * (`color_by`, `scale`, `steps`, `shade_by` : catégorie, sévérité et sa nuance, intensité — `colorOf`), sur la même fenêtre
 * que l'onde. Un clic sur un segment le CHOISIT et y place la lecture ; Ctrl+clic (ou sa CASE,
 * `checks`) l'ajoute ou le retire, Maj+clic prend la plage depuis le précédent ; la sélection
 * est celle de l'AXE (`axis.setSelection`), que la boucle parcourt. Sur une AUTRE piste, Ctrl+clic
 * et Maj+clic s'AJOUTENT à ce qui est choisi (2026-12-07) : la boucle enchaîne des segments de
 * plusieurs pistes, et les mesures choisies sur la partition (`axis.editSelection`). Options de plus :
 *   wave: false   pas d'onde (un aperçu la montre déjà)
 *   overview      la LIGNE COMPLÈTE : toute la durée, la tête de lecture, la sélection, la fenêtre
 *                 du zoom — y cliquer place la lecture et LÈVE la sélection, y glisser promène la
 *                 fenêtre
 *   window: 'all' ouvrir sur toute la durée (défaut : 240 s)      minView  fenêtre la plus étroite
 *   wheel: 'ctrl' la molette ne zoome qu'avec Ctrl (une file de cards défile sous le pointeur)
 *   loop          le bouton « boucle » dans les outils
 *   checks        une petite CASE sur chaque segment assez large : y cliquer l'ajoute à la
 *                 sélection ou l'en retire (le Ctrl+clic de qui n'a pas de clavier)
 * `cfg.tracks()` rend `[{key, label, kind, entries: [{rank, mark}], total, color_by, scale, steps,
 * note, gestures, edited}]` (les lignes montrées, dans l'ordre) ; `cfg.duration()` la durée connue
 * avant que l'axe ait la sienne ; `cfg.windowed(début, fin)` est appelé quand la fenêtre change
 * (une piste trop longue se lit par fenêtre).
 *
 * Les GESTES (2026-11-29, `ROUTE §10.7.14 ㉑`) : avec `cfg.act(clé, corps)` la vue offre, dans ses
 * outils, ce que la piste de la ligne choisie PERMET (`gestures` : ceux que la card peut y poser)
 * parmi ceux que l'écran sait poser — masquer, scinder à la tête de lecture, fusionner, nommer —,
 * défaire (le dernier geste du segment choisi s'il a été retouché, sinon le dernier de la piste)
 * et tout retirer. La vue dit QUOI (`offered` : les corps à envoyer) ; la page POSE (`cfg.act`
 * rend la promesse de vrai une fois le geste rangé et la ligne relue, faux s'il est refusé) —
 * le calcul est au serveur (`media_marks.edit_card_track`), la vue ne rejoue rien.
 *
 * COPIER / COLLER une automation (2026-12-13, décisions de Fabien : deux boutons par piste, un geste
 * global par brique, des raccourcis ; « proportion des plages » ; au même instant par défaut) : avec
 * `cfg.copy(clé, plage)` (la promesse de la COPIE de la piste, dite par le serveur —
 * `setting_tracks.clip_of`), une piste qui dit la nature de copie qu'elle prend
 * (`setting.clip_kind`) porte « Copier » et, si la page sait poser ses gestes, « Coller » ; la barre
 * porte les mêmes pour toutes les automations de la card. La copie va au presse-papier commun
 * (`WamaClipboard`) ; coller est un geste `paste` (`cfg.act`), au même instant que la copie, ou à la
 * tête de lecture (Maj). Ctrl+C / Ctrl+V : la card ; Alt+C / Alt+V : la piste en main.
 */
(function (global) {
    'use strict';

    var MIN_VIEW = 4;                 // zoom max : une fenêtre de 4 s
    var DEFAULT_VIEW = 240;           // fenêtre d'ouverture : l'onde se voit d'emblée
    var LEGIBLE_PXPS = 1.5;           // en dessous, l'onde se tait (la minimap fait la vue d'ensemble)
    var HANDLE_PX = 6, HANDLE_PX_TOUCH = 16;
    /** La NATURE de copie que prend une piste (`setting.clip_kind`, dite par le serveur —
     *  `setting_tracks.CLIP_KIND`) ; '' : elle ne se copie pas. */
    function clipKindOf(track) {
        return (track && track.setting && track.setting.clip_kind) || '';
    }
    /** La plage qu'une copie prend : du début de la sélection de l'axe à sa fin (`[[début, fin], …]`),
     *  null sans sélection (toute la piste). */
    function selectionHull(ranges) {
        var spans = (ranges || []).filter(function (r) { return r && r[1] > r[0]; });
        if (!spans.length) return null;
        return [Math.min.apply(null, spans.map(function (r) { return r[0]; })),
                Math.max.apply(null, spans.map(function (r) { return r[1]; }))];
    }
    /** Ce que dit une copie faite (`clips` : ce que le serveur a rendu, `span` : la plage copiée). */
    function copiedSaid(clips, span, clock) {
        var said = clips.length === 1 ? 'Automation « ' + (clips[0].label || clips[0].name) + ' » copiée'
                                      : clips.length + ' automations copiées';
        return said + (span ? ' — de ' + clock(span[0]) + ' à ' + clock(span[1]) : ' — pistes entières');
    }
    /** Où va chaque copie d'un collage : `clips` (le presse-papier), `lanes` (`[{key, name}]`, les
     *  pistes où l'on colle). Une copie va sur la piste du MÊME réglage ; une copie SEULE sans elle,
     *  sur `fallback` (la piste en main). Rend `{pairs: [[clé, copie]], missing: [libellés]}`. */
    function pastePlan(clips, lanes, fallback) {
        var pairs = [], missing = [];
        (clips || []).forEach(function (clip) {
            var lane = (lanes || []).filter(function (l) { return l.name === clip.name; })[0];
            var key = lane ? lane.key : (clips.length === 1 ? fallback : '');
            if (key) pairs.push([key, clip]);
            else missing.push(clip.label || clip.name);
        });
        return { pairs: pairs, missing: missing };
    }

    /** Le PAS de « défaire / rétablir plusieurs » d'une piste (Fabien, 2026-12-09 : « par 5 »). */
    var STEP_MANY = 5;
    /** Comment se lit la vitesse de LECTURE commune : par l'axe (`setting_tracks.PLAYBACK`) — sa
     *  consigne est la vitesse choisie au transport (`axis.speed()`). */
    var PLAYBACK_HONOURED = 'playback';
    var PEAKS_POLL_MS = 2500;
    /** Les touches de la vue PAR DÉFAUT, `{touche: action}` — celles que la brique déclare au
     *  registre (`surfaces.py`, `media_timeline.shortcuts`, tenues égales par `BrickShortcutsTest`). */
    var TIMELINE_KEYS = { 'KeyC': 'boundaries',
                          // L'HISTORIQUE de la card (`WAMA_COLLABORATION §7.0bis`, 2026-12-09) : Ctrl+Z /
                          // Ctrl+Y défont et rétablissent le dernier geste de la card, quelle que soit sa
                          // piste ; Alt+Z / Alt+Y, celui de la piste en main. Dites par leur CARACTÈRE (en
                          // azerty, Z n'est pas à la place de `KeyZ`, `wama-history.js`).
                          'Ctrl+z': 'card_undo', 'Ctrl+Shift+z': 'card_redo', 'Ctrl+y': 'card_redo',
                          'Alt+z': 'lane_undo', 'Alt+Shift+z': 'lane_redo', 'Alt+y': 'lane_redo',
                          // COPIER / COLLER les automations (2026-12-13), sur la même règle : Ctrl pour
                          // la card (toutes ses automations), Alt pour la piste en main ; Maj colle à
                          // la tête de lecture, sans Maj au même instant que la copie.
                          'Ctrl+c': 'card_copy', 'Ctrl+v': 'card_paste', 'Ctrl+Shift+v': 'card_paste_head',
                          'Alt+c': 'lane_copy', 'Alt+v': 'lane_paste', 'Alt+Shift+v': 'lane_paste_head' };

    function el(tag, cls, attrs) {
        var e = document.createElement(tag);
        if (cls) e.className = cls;
        Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
        return e;
    }

    function button(name, icon, title, text) {
        var b = el('button', 'btn btn-sm btn-outline-emphasis', { type: 'button', 'data-timeline': name, title: title });
        b.innerHTML = (icon ? '<i class="fas ' + icon + '"></i>' : '') + (text ? ' ' + text : '');
        return b;
    }

    // ══ Les PISTES : ce qui se calcule sans page (gardé sous V8, `tests_surfaces`) ══════════════
    //
    // Le vocabulaire de couleurs des zones temporelles (`ROUTE §10.7.13 ⑭`) : une piste DÉCLARE
    // l'attribut coloré et l'échelle, l'écran n'en invente aucune. Les teintes sont celles que
    // WAMA montre déjà — la CATÉGORIE, la palette des locuteurs de l'aperçu (`media-preview.js`,
    // `SPEAKER_COLORS`) ; la SÉVÉRITÉ, celle de la bande de qualité (`wama-segments.js`,
    // `SEV_COLOR`) — tenues égales par `tests_surfaces`.
    var CATEGORY_COLORS = ['#4e79a7', '#f28e2b', '#e15759', '#76b7b2', '#59a14f',
                           '#edc948', '#b07aa1', '#ff9da7', '#9c755f', '#bab0ac'];
    var SEVERITY_COLORS = ['#22c55e', '#f59e0b', '#ef4444'];
    /** La NUANCE du premier repère (`shade_by` de la piste, 2026-12-28) : des écarts sans conséquence. */
    var SEVERITY_PALE = '#a3e9bd';
    var UNKNOWN_COLOR = '#3a3a42';
    /** Une piste sans attribut coloré (des plans) : deux tons alternés, pour voir où l'un finit. */
    var PLAIN_COLORS = ['#4e79a7', '#6f93bb'];
    var MAX_VIEW_ALL = Infinity;
    var DENSE_PX = 3;                 // en deçà, un segment ne porte ni contour ni texte
    var EVENT_REACH_PX = 5;           // un événement se clique à ±5 px

    /** La couleur d'une marque d'après ce que SA PISTE déclare. `seen` : les valeurs d'une
     *  catégorie déjà rencontrées (`{valeur: rang}`), complété ici — l'ordre d'apparition. */
    function colorOf(track, mark, rank, seen) {
        var by = track && track.color_by;
        if (!by) return PLAIN_COLORS[(rank || 0) % 2];
        var value = mark ? mark[by] : null;
        if (value == null || value === '') return UNKNOWN_COLOR;
        var steps = track.steps || [];
        if (track.scale === 'severity') {
            var level = steps.map(String).indexOf(String(value));
            if (level === 0 && track.shade_by && mark[track.shade_by] === false) return SEVERITY_PALE;
            return level < 0 || level > 2 ? UNKNOWN_COLOR : SEVERITY_COLORS[level];
        }
        if (track.scale === 'intensity') {
            var calm = Number(steps[0]), critical = Number(steps[1]), v = Number(value);
            if (!isFinite(calm) || !isFinite(critical) || !isFinite(v) || calm === critical) return UNKNOWN_COLOR;
            // Dans l'échelle du réglage (`setting.scale`, 2026-12-14) : en log, ×1 au milieu.
            var at = heightOf([calm, critical, logScaled(track, calm, critical)], v);
            return 'hsl(' + Math.round(120 * (1 - at)) + ', 70%, 42%)';
        }
        var key = String(value);
        if (seen && !(key in seen)) seen[key] = Object.keys(seen).length;
        return CATEGORY_COLORS[(seen ? seen[key] : 0) % CATEGORY_COLORS.length];
    }

    /** Les bornes d'une marque sur l'axe : `[début, fin]` — un événement n'a pas de durée, un
     *  segment OUVERT court jusqu'à `duration`. null sans temps. */
    function boundsOf(mark, duration) {
        if (!mark) return null;
        if (mark.time != null) return [Number(mark.time), Number(mark.time)];
        if (mark.start == null) return null;
        var end = mark.end == null ? duration : Number(mark.end);
        return [Number(mark.start), end == null || !isFinite(end) ? Number(mark.start) : end];
    }

    /** Où dessiner une marque dans la fenêtre `[viewStart, viewStart + viewDur]` : `{left, width}`
     *  en fractions de sa largeur (0 à 1), rognée à ses bords ; null hors d'elle. Un segment qui
     *  ne fait que toucher la fenêtre n'y est pas ; un événement posé sur son bord, si. */
    function placeOf(mark, viewStart, viewDur, duration) {
        var b = boundsOf(mark, duration);
        if (!b || !(viewDur > 0)) return null;
        var until = viewStart + viewDur, instant = b[0] === b[1];
        if (instant ? (b[0] < viewStart || b[0] > until) : (b[1] <= viewStart || b[0] >= until)) return null;
        var left = Math.max(0, (b[0] - viewStart) / viewDur), right = Math.min(1, (b[1] - viewStart) / viewDur);
        return { left: left, width: Math.max(0, right - left) };
    }

    /** La marque sous le temps `t` d'une ligne (`entries` : `[{rank, mark}]`) : son INDICE dans
     *  `entries`, -1 sans elle. Un segment contient `t` ; un événement se prend à `reach` près. */
    function entryAt(entries, t, duration, reach) {
        var best = -1, nearest = (reach || 0) + 1e-9;
        for (var i = 0; i < (entries || []).length; i++) {
            var b = boundsOf(entries[i].mark, duration);
            if (!b) continue;
            if (b[0] === b[1]) {
                var d = Math.abs(b[0] - t);
                if (d <= nearest) { nearest = d; best = i; }
            } else if (t >= b[0] && t < b[1]) {
                return i;
            }
        }
        return best;
    }

    // ── La FENÊTRE du zoom, prise sur une vue d'ensemble (2026-12-03, Fabien : « en plus de
    // déplacer la sélection temporelle, aussi de pouvoir la redimensionner aux limites ») ──────────

    /** Ce que le pointeur (au temps `t`) tient de la fenêtre `[start, start + dur]` : son bord
     *  `'start'` ou `'end'` (à `reach` secondes près ; en dedans, jamais plus du tiers de la
     *  fenêtre, pour que son corps reste prenable), son `'body'`, ou `''` hors d'elle. */
    function windowGrip(t, start, dur, reach) {
        var end = start + dur, inner = Math.min(reach, dur / 3);
        if (t >= start - reach && t <= start + inner) return 'start';
        if (t >= end - inner && t <= end + reach) return 'end';
        return t > start && t < end ? 'body' : '';
    }

    /** La fenêtre `{start, dur}` après un glissé du pointeur jusqu'au temps `t`. `held` : ce qu'il
     *  tenait au départ (`{grip, t, start, dur}`). Un bord tiré laisse l'autre en place, la fenêtre
     *  gardant au moins `min` secondes ; le corps la déplace sans saut ; hors d'elle, elle se centre
     *  sous le pointeur. Toujours dans `[0, duration]`. */
    function draggedWindow(held, t, min, duration) {
        var end = held.start + held.dur, least = Math.min(min, duration);
        if (held.grip === 'start') {
            var from = Math.max(0, Math.min(end - least, held.start + t - held.t));
            return { start: from, dur: end - from };
        }
        if (held.grip === 'end') {
            var to = Math.min(duration, Math.max(held.start + least, end + t - held.t));
            return { start: held.start, dur: to - held.start };
        }
        var at = held.grip === 'body' ? held.start + t - held.t : t - held.dur / 2;
        return { start: Math.max(0, Math.min(duration - held.dur, at)), dur: held.dur };
    }

    /** La SÉLECTION d'une ligne après un clic sur la marque de rang `rank` (`current` : les rangs
     *  choisis) : `'single'` — elle seule, ou plus rien si elle l'était déjà seule ; `'toggle'`
     *  (Ctrl+clic, la case du segment) — ajoutée ou retirée ; `'range'` (Maj+clic) — de
     *  l'ancre `anchor` (le dernier clic) jusqu'à elle. Rend les rangs, triés. */
    function picked(current, rank, how, anchor) {
        current = current || [];
        if (how === 'range' && anchor != null) {
            var out = [];
            for (var i = Math.min(anchor, rank); i <= Math.max(anchor, rank); i++) out.push(i);
            return out;
        }
        if (how === 'toggle') {
            var kept = current.filter(function (r) { return r !== rank; });
            if (kept.length === current.length) kept.push(rank);
            return kept.sort(function (a, b) { return a - b; });
        }
        return (current.length === 1 && current[0] === rank) ? [] : [rank];
    }

    /** Les PLAGES de l'axe que couvrent les marques choisies (`ranks`) d'une ligne : ce que reçoit
     *  `axis.setSelection`. Un événement, une marque pas (encore) lue ou masquée n'en donnent pas. */
    function rangesOf(entries, ranks, duration) {
        var chosen = {};
        (ranks || []).forEach(function (r) { chosen[r] = true; });
        return (entries || []).filter(function (e) { return chosen[e.rank] && !e.mark.masked; })
            .map(function (e) { return boundsOf(e.mark, duration); })
            .filter(function (b) { return b && b[1] > b[0]; });
    }

    /** Les rangs, triés, des segments qu'une EXTRACTION peut garder (`media_marks.extract_segments`)
     *  parmi `ranks` — null : parmi tous, les segments ACTIFS de la ligne. Un segment fermé et non
     *  masqué ; un événement, un segment ouvert ou masqué n'en est pas. */
    function extractable(entries, ranks, duration) {
        var chosen = null;
        if (ranks) { chosen = {}; ranks.forEach(function (r) { chosen[r] = true; }); }
        return (entries || []).filter(function (e) {
            var b = boundsOf(e.mark, duration);
            return (!chosen || chosen[e.rank]) && e.mark.time == null && e.mark.end != null
                && !e.mark.masked && b && b[1] > b[0];
        }).map(function (e) { return e.rank; }).sort(function (a, b) { return a - b; });
    }

    /** Ce qu'une marque porte pour le DESSIN, et non pour être lu : ses bornes, et ce qu'une piste
     *  dérivée y écrit (masquée, retouchée par un geste). */
    var DRAWN = ['start', 'end', 'time', 'masked', 'touched'];

    /** Ce qu'on LIT d'une marque au survol (jamais la couleur seule) : ses bornes et ce que sa
     *  piste lui fait porter. `clock(secondes)` : l'horloge de l'axe. */
    function titleOf(mark, clock) {
        var b = boundsOf(mark, null) || [0, 0];
        var when = mark.time != null ? clock(b[0])
            : clock(b[0]) + ' – ' + (mark.end == null ? '…' : clock(b[1]));
        var said = Object.keys(mark).filter(function (k) {
            return DRAWN.indexOf(k) < 0 && mark[k] != null && mark[k] !== '';
        }).map(function (k) { return String(mark[k]); });
        return when + (said.length ? ' · ' + said.join(' · ') : '')
            + (mark.masked ? ' (masqué)' : (mark.touched ? ' (retouché)' : ''));
    }

    /** Le texte qu'un segment assez large porte : la valeur de l'attribut que sa piste DÉCLARE
     *  colorer (`color_by` : le nom d'une partie, un locuteur), sinon l'ÉTIQUETTE qu'un geste y a
     *  posée (`label`, le nom commun d'une étiquette — `catalog/marks.LABEL`) — rien d'autre. Les
     *  autres valeurs d'une marque (la force d'une coupe, une confiance) se lisent au survol,
     *  elles ne nomment pas le segment. */
    function captionOf(track, mark) {
        var by = track && track.color_by;
        if (by && mark[by] != null && mark[by] !== '') return String(mark[by]);
        return mark.label != null && mark.label !== '' ? String(mark.label) : '';
    }

    /** La CASE d'un segment (2026-11-29, Fabien : « une petite case directement sur chaque
     *  segment ») : son côté, la portée du clic depuis le bord du segment, et la largeur en deçà
     *  de laquelle un segment n'en porte pas. */
    var CHECK_PX = 9, CHECK_REACH_PX = 15, CHECK_MIN_PX = 24;

    /** Le pointeur (au temps `t`) est-il sur la CASE d'un segment ? Elle tient au bord gauche de
     *  ce qu'on VOIT du segment dans la fenêtre ; un segment trop étroit, un événement n'en ont
     *  pas (Ctrl+clic, ou zoomer). `width` : la largeur de la ligne, en pixels. */
    function onCheck(mark, t, viewStart, viewDur, width, duration) {
        var at = placeOf(mark, viewStart, viewDur, duration);
        if (!at || mark.time != null || at.width * width < CHECK_MIN_PX) return false;
        var px = ((t - viewStart) / viewDur - at.left) * width;
        return px >= 0 && px <= CHECK_REACH_PX;
    }

    /** Un point de coupe se tient à plus que la tolérance des marques (`catalog/marks.TOLERANCE`,
     *  0,05 s) des bornes du segment : en deçà le serveur le refuse. */
    var SPLIT_MARGIN = 0.06;

    /** Ce que la vue OFFRE de faire sur une ligne : pour chaque geste que l'écran sait poser, les
     *  CORPS à envoyer à la route d'action, dans l'ordre — liste vide : rien à faire. D'après les
     *  gestes que la card peut poser sur la piste (`track.gestures`), les segments choisis
     *  (`ranks`), la tête de lecture (`time`) et ce que la piste porte déjà de gestes
     *  (`track.edited`). Masquer et nommer prennent chaque segment choisi (aucun ne déplace le
     *  rang des suivants) ; fusionner, des segments qui se SUIVENT ; scinder, le segment sous la
     *  tête de lecture. Masquer des segments DÉJÀ tous masqués lève leur masque — un geste à lui
     *  (`set` = {masked: false}). Défaire et rétablir ne sont plus des outils de la barre : ils sont
     *  au bout de la ligne de chaque piste, dans l'historique de la card (`WAMA_COLLABORATION
     *  §7.0bis`, 2026-12-09 — `laneTools`). */
    function offered(track, ranks, time, duration) {
        var can = {}, byRank = {};
        var entries = (track && track.entries) || [];
        ((track && track.gestures) || []).forEach(function (g) { can[g] = true; });
        entries.forEach(function (e) { byRank[e.rank] = e.mark; });
        var sel = (ranks || []).filter(function (r) { return byRank[r] && byRank[r].time == null; })
            .sort(function (a, b) { return a - b; });
        // Les ÉVÉNEMENTS choisis (2026-12-06, `ROUTE §10.7.15` ② : les images clés d'un réglage) :
        // poser à la tête de lecture, retirer, y amener, changer la valeur ou la forme.
        var events = !!track && track.kind === 'events';
        var picks = events ? (ranks || []).filter(function (r) { return byRank[r] && byRank[r].time != null; })
            .sort(function (a, b) { return a - b; }) : [];
        var out = { mask: [], split: [], merge: [], label: [],
                    add: [], move: [], 'delete': [], shape: [], earlier: [], later: [] };
        if (can.mask) {
            var bare = sel.filter(function (r) { return !byRank[r].masked; });
            out.mask = bare.length
                ? bare.map(function (r) { return { gesture: 'mask', mark: r }; })
                // Tous déjà masqués : lever leur masque (aucun rang ne bouge).
                : sel.map(function (r) { return { gesture: 'mask', mark: r, set: { masked: false } }; });
        }
        if (can.label) out.label = (events ? picks : sel).map(function (r) { return { gesture: 'label', mark: r }; });
        if (events && time != null) {
            var at = Math.round(time * 1000) / 1000;
            var taken = entries.some(function (e) { return e.mark.time != null && Math.abs(Number(e.mark.time) - at) < KEY_GAP; });
            if (can.add && !taken) out.add = [{ gesture: 'add', time: at }];
            if (can.move && !taken && picks.length === 1) out.move = [{ gesture: 'move', mark: picks[0], to: at }];
        }
        // Du dernier au premier : retirer une marque ne déplace pas le rang des précédentes.
        if (can['delete']) out['delete'] = picks.slice().reverse().map(function (r) { return { gesture: 'delete', mark: r }; });
        // La FORME du passage, pour une piste de réglage : le geste `label` qui la pose.
        if (can.label && track.setting) out.shape = picks.map(function (r) { return { gesture: 'label', mark: r }; });
        // Une piste de RÉGLAGE n'a ni segments à fusionner ni segment à scinder.
        if (track && track.setting) return out;
        var follow = sel.length >= 2 && sel.every(function (r, i) { return i === 0 || r === sel[i - 1] + 1; });
        if (can.merge && follow) out.merge = [{ gesture: 'merge', mark: sel[0], count: sel.length }];
        // RÉORDONNER (2026-12-14, `ROUTE §10.7.14 ⑳`) : UN segment choisi passe avant le précédent ou
        // après le suivant de la ligne (le geste `reorder` ; le rang d'un VOISIN MONTRÉ, un segment hors
        // de la card n'y étant pas). La lecture, l'export et chaque traitement suivent cet ordre.
        if (can.reorder && sel.length === 1) {
            var ranks = entries.filter(function (e) { return e.mark.time == null; })
                .map(function (e) { return e.rank; }).sort(function (a, b) { return a - b; });
            var place = ranks.indexOf(sel[0]);
            if (place > 0) out.earlier = [{ gesture: 'reorder', mark: sel[0], to: ranks[place - 1] }];
            if (place >= 0 && place < ranks.length - 1) {
                out.later = [{ gesture: 'reorder', mark: sel[0], to: ranks[place + 1] }];
            }
        }
        if (can.split && time != null) {
            var i = entryAt(entries, time, duration, 0);
            var b = i < 0 ? null : boundsOf(entries[i].mark, duration);
            if (b && time > b[0] + SPLIT_MARGIN && time < b[1] - SPLIT_MARGIN) {
                out.split = [{ gesture: 'split', mark: entries[i].rank, at: Math.round(time * 1000) / 1000 }];
            }
        }
        return out;
    }

    /** Les outils de geste, dans l'ordre des boutons : `[nom, icône, ce qu'il fait]`. */
    var EDIT_TOOLS = [
        ['mask', 'fa-eye-slash', 'Masquer les segments choisis — l’élément les passera (déjà masqués : lever le masque)'],
        ['split', 'fa-scissors', 'Scinder le segment à la tête de lecture'],
        ['merge', 'fa-object-group', 'Fusionner les segments choisis (ils se suivent)'],
        ['label', 'fa-tag', 'Nommer les segments choisis'],
        ['add', 'fa-plus', 'Poser une marque à la tête de lecture — une image clé, sur la piste d’un réglage'],
        ['move', 'fa-arrows-left-right', 'Amener la marque choisie à la tête de lecture'],
        ['shape', 'fa-bezier-curve', 'Forme du passage vers l’image clé suivante'],
        ['delete', 'fa-trash-can', 'Retirer les marques choisies'],
        ['earlier', 'fa-arrow-left', 'Avancer le segment choisi dans le montage — il se jouera avant le précédent'],
        ['later', 'fa-arrow-right', 'Reculer le segment choisi dans le montage — il se jouera après le suivant'],
    ];

    /** Les icônes de l'HISTORIQUE, déclarées ICI seulement (2026-12-09, Fabien : « les icônes de Tout
     *  défaire et Tout refaire ne vont pas du tout, elles reprennent les sauts de passages ») : les
     *  flèches tournantes sont celles du transport (reculer / avancer de 5 s, `wama-transport.js`) et
     *  `fa-undo` / `fa-redo` disent « Réinitialiser » / « Recommencer » dans les apps. La flèche en
     *  crochet ↶ (retournée pour rétablir) n'a pas d'autre emploi ; double, elle dit « tout ». */
    var HISTORY_ICONS = {
        undo: 'fa-reply', redo: 'fa-reply fa-flip-horizontal',
        undoAll: 'fa-reply-all', redoAll: 'fa-reply-all fa-flip-horizontal',
    };

    /** Les pas qu'offre le « ⋯ » d'un historique d'après ses comptes (`{undo, redo}`) : par
     *  `STEP_MANY` quand il y en a plus, puis tout quand il y en a plus d'un. LA règle, lue par le
     *  « ⋯ » d'une piste (`moreMenu`) et par celui de la card entière (brique « Historique »,
     *  2026-12-21). Pure : `[{action, count | every, icon, label}]`. */
    function historySteps(said) {
        var out = [];
        said = said || {};
        [['undo', said.undo || 0, HISTORY_ICONS.undo, HISTORY_ICONS.undoAll, 'Défaire', 'Tout défaire'],
         ['redo', said.redo || 0, HISTORY_ICONS.redo, HISTORY_ICONS.redoAll, 'Rétablir', 'Tout rétablir']]
            .forEach(function (one) {
                if (one[1] > STEP_MANY) {
                    out.push({ action: one[0], count: STEP_MANY, icon: one[2], label: one[4] + ' ' + STEP_MANY + ' gestes' });
                }
                if (one[1] > 1) out.push({ action: one[0], every: true, icon: one[3], label: one[5] + ' (' + one[1] + ')' });
            });
        return out;
    }

    /** Deux marques d'une ligne plus proches que cela sont au même instant (`setting_tracks.SAME_TIME_S`
     *  côté serveur, arrondi au millième que la vue envoie). */
    var KEY_GAP = 0.001;
    /** Les gestes qui se font à la TÊTE DE LECTURE. */
    var AT_HEAD = ['split', 'add', 'move'];

    /** Un outil de geste a-t-il sens sur cette piste ? Ce que ses `gestures` déclarent, lu par la
     *  famille de ses marques : poser, amener, retirer sont des gestes d'ÉVÉNEMENTS ; la forme, celui
     *  d'une piste de réglage. */
    function stated(track, name) {
        var gestures = (track && track.gestures) || [];
        if (!gestures.length) return false;
        if (name === 'shape') return !!track.setting && gestures.indexOf('label') >= 0;
        if (name === 'add' || name === 'move' || name === 'delete') {
            return track.kind === 'events' && gestures.indexOf(name) >= 0;
        }
        // Avancer et reculer dans le montage : le geste `reorder`, sur des segments.
        if (name === 'earlier' || name === 'later') {
            return track.kind !== 'events' && !track.setting && gestures.indexOf('reorder') >= 0;
        }
        return gestures.indexOf(name) >= 0;
    }

    /** Le réglage de la piste se dit-il en échelle LOGARITHMIQUE (`setting.scale`, 2026-12-14 — la
     *  vitesse de lecture, de 1/100 à 100) sur des bornes positives ? */
    function logScaled(track, low, high) {
        return !!(track && track.setting && track.setting.scale === 'log') && low > 0 && high > 0;
    }
    /** La HAUTEUR de `v` dans `range` (`valueRange`), de 0 (borne basse) à 1 (borne haute) — en
     *  log quand la plage le dit (`range[2]`) : ×1 au milieu de 1/100–100. */
    function heightOf(range, v) {
        var lo = range[0], hi = range[1];
        if (range[2]) {
            if (!(v > 0)) return 0;
            v = Math.log(v); lo = Math.log(lo); hi = Math.log(hi);
        }
        return Math.max(0, Math.min(1, (v - lo) / (hi - lo)));
    }

    /** Les bornes de la VALEUR d'une piste de réglage, pour la dessiner en courbe : celles que le
     *  schéma déclare (`setting.min`, `setting.max`, et son échelle en 3ᵉ — `logScaled`), sinon
     *  l'étendue des valeurs connues (images clés et valeur de la card), en linéaire. null quand rien
     *  n'est un nombre (un choix, une plage). */
    function valueRange(track) {
        var s = (track && track.setting) || {}, low = Number(s.min), high = Number(s.max);
        if (s.min != null && s.max != null && isFinite(low) && isFinite(high) && low !== high) {
            return [low, high, logScaled(track, low, high)];
        }
        var known = (track.entries || []).map(function (e) { return e.mark.value; }).concat([s.base])
            .filter(function (v) { return typeof v === 'number' && isFinite(v); });
        if (!known.length) return null;
        low = Math.min.apply(null, known); high = Math.max.apply(null, known);
        return low === high ? [low - 1, high + 1] : [low, high];
    }

    /** La COURBE d'une piste de réglage dans la fenêtre : `[[x, y], …]`, x en pixels sur `width`, y
     *  de 0 (borne basse) à 1 (borne haute) — la valeur que le réglage prend à chaque instant, par
     *  le calcul commun (`WamaSettingTrack.valueAt`, le jumeau de celui des process). null quand la
     *  piste n'en a pas (pas un réglage, une valeur qui n'est pas un nombre). `opts` : `times`, la
     *  courbe multipliée (la consigne d'une piste en Offset) ; `flat`, une valeur constante (celle
     *  qui s'applique à une piste en Off), dessinée aux mêmes bornes. */
    function curveOf(track, viewStart, viewDur, width, opts) {
        opts = opts || {};
        var Tracks = global.WamaSettingTrack;
        var range = track && track.setting ? valueRange(track) : null;
        if (!Tracks || !range || !(viewDur > 0) || !(width > 0)) return null;
        var keys = (track.entries || []).map(function (e) { return e.mark; })
            .filter(function (m) { return m.time != null; })
            .sort(function (a, b) { return Number(a.time) - Number(b.time); });
        var base = track.setting.base, out = [], times = opts.times != null ? Number(opts.times) : 1;
        for (var x = 0; x <= width; x += 2) {
            var v = opts.flat != null ? Number(opts.flat)
                : Number(Tracks.valueAt(keys, viewStart + x / width * viewDur, base)) * times;
            if (!isFinite(v)) return null;
            out.push([x, heightOf(range, v)]);
        }
        return out;
    }

    /** Noir ou blanc, selon la teinte qui le porte (une teinte `#rrggbb` ; blanc sinon). */
    function inkOn(color) {
        var m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(color || '');
        if (!m) return '#fff';
        var l = 0.299 * parseInt(m[1], 16) + 0.587 * parseInt(m[2], 16) + 0.114 * parseInt(m[3], 16);
        return l > 150 ? '#111' : '#fff';
    }

    function mount(host, cfg) {
        cfg = cfg || {};
        var o = cfg.options || {};
        var Seg = global.WamaSegments;
        var axis = cfg.axis;
        var routes = cfg.routes || {};
        var segs = function () { var s = cfg.segments ? cfg.segments() : null; return Array.isArray(s) ? s : []; };
        var bands = function () { var b = cfg.bands ? cfg.bands() : null; return Array.isArray(b) ? b : []; };
        var edit = cfg.edit || function () {};
        var select = cfg.select || function () {};
        var toast = function (m, k) { if (global.WamaApp && WamaApp.toast) WamaApp.toast(m, k); };
        host.classList.add('wama-timeline');
        var minView = o.minView || MIN_VIEW;
        var openView = o.window === 'all' ? MAX_VIEW_ALL : DEFAULT_VIEW;

        // ── Onde fenêtrée, bande de qualité, minimap ────────────────────────────────────────
        var cv = el('canvas', 'zoom-wave', { 'data-timeline': 'wave',
            title: "Forme d'onde — clic : placer · glisser : déplacer · molette : zoom" });
        if (o.wave !== false) host.appendChild(cv);     // sans onde : le canevas reste hors de la page
        var heat = null, mini = null;
        if (o.quality) {
            heat = el('div', 'seg-heatmap', { 'data-timeline': 'heat', title: 'Qualité par segment — cliquez pour écouter' });
            host.appendChild(heat);
        }
        // La LIGNE COMPLÈTE (l'axe lui-même : durée, tête de lecture, sélection, fenêtre du zoom)
        // et les LIGNES DE PISTES — `ROUTE §10.7.14 ⑯`.
        var axisLine = null, axisSel = null, axisWin = null, axisHead = null, lanesHost = null;
        if (o.overview) {
            axisLine = el('div', 'wama-timeline-axis', { 'data-timeline': 'axis',
                title: 'Toute la durée — clic : y aller et lever la sélection · glisser : déplacer la fenêtre · tirer un de ses bords : la redimensionner' });
            axisSel = el('div', 'wama-timeline-axis-ranges');
            axisWin = el('div', 'wama-timeline-axis-window');
            axisHead = el('div', 'wama-timeline-head');
            [axisSel, axisWin, axisHead].forEach(function (n) { axisLine.appendChild(n); });
            host.appendChild(axisLine);
        }
        if (cfg.tracks) {
            lanesHost = el('div', 'wama-timeline-lanes', { 'data-timeline': 'lanes' });
            host.appendChild(lanesHost);
        }
        if (o.minimap) {
            mini = el('canvas', 'zoom-mini', { 'data-timeline': 'mini', title: "Vue d'ensemble — cliquez/glissez pour vous déplacer" });
            host.appendChild(mini);
        }

        // ── Les outils de la vue : zoom, Bornes ─────────────────────────────────────────────
        var tools = el('div', 'wama-timeline-tools');
        var zoomLabel = null;
        if (o.zoom) {
            var zout = button('zoom-out', 'fa-minus', 'Dézoomer');
            zoomLabel = el('span', 'badge bg-secondary wama-timeline-zoom', { 'data-timeline': 'zoom-label' });
            var zin = button('zoom-in', 'fa-plus', 'Zoomer');
            tools.appendChild(el('span', 'text-body-secondary')).innerHTML = '<i class="fas fa-magnifying-glass"></i>';
            [zout, zoomLabel, zin].forEach(function (b) { tools.appendChild(b); });
            zin.addEventListener('click', function () { setZoom(viewDur * 0.6); });
            zout.addEventListener('click', function () { setZoom(viewDur * 1.7); });
        }
        var toolBtn = null;
        if (o.boundaries) {
            toolBtn = button('boundaries', 'fa-scissors',
                'Outil Bornes — glisser une borne pour la déplacer · cliquer dans une section pour la couper',
                'Bornes');
            toolBtn.setAttribute('aria-pressed', 'false');
            toolBtn.classList.add('ms-2');
            tools.appendChild(toolBtn);
            toolBtn.addEventListener('click', function () { setBoundaryTool(!boundaryTool); });
        }
        // La BOUCLE de l'axe (la sélection, sinon tout l'axe), quand la vue porte des pistes.
        var loopBtn = null;
        if (o.loop) {
            loopBtn = button('loop', 'fa-repeat', 'Lecture en boucle — les segments choisis, sinon toute la ligne de temps');
            loopBtn.setAttribute('aria-pressed', 'false');
            tools.appendChild(loopBtn);
            loopBtn.addEventListener('click', function () { axis.toggleLoop(); });
        }
        // Les GESTES de la card sur la piste de la ligne choisie, quand la page sait les poser
        // (`cfg.act`) : un bouton par geste que l'écran connaît, montré si la piste le permet.
        var editBtns = {}, busy = false, LABEL_TITLE = EDIT_TOOLS[3][2];
        if (cfg.act) {
            EDIT_TOOLS.forEach(function (tool, i) {
                var b = editBtns[tool[0]] = button(tool[0], tool[1], tool[2]);
                b.hidden = true;
                if (!i) b.classList.add('ms-2');
                tools.appendChild(b);
                b.addEventListener('click', function () { act(tool[0]); });
            });
        }
        // TOUT DÉFAIRE / TOUT RÉTABLIR sur la CARD entière (Fabien, 2026-12-09) — toutes pistes
        // confondues, par l'historique de la card (`cfg.step`, cible vide). Tout défaire ramène la card
        // à son état d'avant les gestes : la courbe d'un calcul automatique s'il y en a eu un, sinon
        // le réglage à plat ; tout rétablir les remet. Les comptes : `cfg.cardHistory`.
        var cardBtns = {};
        if (cfg.step) {
            // Le double crochet de l'historique (`HISTORY_ICONS`), et le mot « Tout ».
            [['undo', HISTORY_ICONS.undoAll, 'Tout défaire sur la card'],
             ['redo', HISTORY_ICONS.redoAll, 'Tout rétablir sur la card']].forEach(function (one, i) {
                var b = cardBtns[one[0]] = button('card-' + one[0], one[1], one[2], 'Tout');
                if (!i) b.classList.add('ms-2');
                tools.appendChild(b);
                b.addEventListener('click', function () { cardStep(one[0]); });
            });
        }
        // COPIER / COLLER LES AUTOMATIONS de la card (2026-12-13, décision de Fabien : « deux boutons
        // par piste, un global par brique ») — toutes les pistes de réglage montrées qui portent une
        // courbe ; coller pose chaque copie sur la piste du MÊME réglage (une seule copie : sur la
        // piste en main). Le presse-papier est le commun (`WamaClipboard`).
        var Clip = global.WamaClipboard, clipBtns = {};
        if (cfg.copy && Clip && cfg.tracks) {
            [['copy', 'fa-copy', 'Copier les automations de la card — la plage choisie, sinon toutes les '
              + 'pistes entières (Ctrl+C)'],
             ['paste', 'fa-paste', 'Coller les automations copiées sur les pistes des mêmes réglages, au même '
              + 'instant (Ctrl+V) — Maj+clic : à la tête de lecture (Ctrl+Maj+V)']].forEach(function (one, i) {
                if (one[0] === 'paste' && !cfg.act) return;
                var b = clipBtns[one[0]] = button('card-' + one[0], one[1], one[2], 'Tout');
                b.hidden = true;
                if (!i) b.classList.add('ms-2');
                tools.appendChild(b);
                b.addEventListener('click', function (e) {
                    if (b.getAttribute('aria-disabled') === 'true') return;
                    if (one[0] === 'copy') copyLanes(clipLanes(true));
                    else pasteOn(clipLanes(false), e.shiftKey, true);
                });
            });
        }
        function pressed(btn, on) {
            if (!btn) return;
            btn.classList.toggle('active', !!on);
            btn.setAttribute('aria-pressed', on ? 'true' : 'false');
        }
        function syncTools() { pressed(loopBtn, axis && axis.looping()); syncEdit(); syncCard(); }

        // ── Fenêtre de l'onde ───────────────────────────────────────────────────────────────
        var peaks = null, peaksDur = 0, peaksReady = false;
        var viewStart = 0, viewDur = 0, boundTo = 0;
        function fullDur() { return axis.duration() || peaksDur || (cfg.duration ? cfg.duration() : 0) || 0; }
        function clampView() {
            var D = fullDur(); if (!D) return;
            // Une vue qui montrait TOUT suit une durée qui s'allonge : des marques lues page après page,
            // puis le média enfin chargé. Sinon elle resterait sur le premier morceau connu.
            var grew = o.window === 'all' && boundTo && D > boundTo && viewDur >= boundTo - 1e-6;
            boundTo = D;
            if (!viewDur || viewDur > D || grew) viewDur = D;
            viewDur = Math.max(minView, Math.min(D, viewDur));
            viewStart = Math.max(0, Math.min(D - viewDur, viewStart));
        }
        function updateZoomLabel() {
            if (!zoomLabel) return;
            var D = fullDur();
            zoomLabel.textContent = (D && viewDur) ? ('×' + (D / viewDur).toFixed(1)) : '×1';
        }

        function fetchPeaks(poll) {
            if (!cfg.densePeaks) { peaksReady = true; return; }
            cfg.densePeaks(poll).then(function (d) {
                if (d.status === 'ready' && d.peaks) {
                    peaks = d.peaks; peaksDur = d.duration || 0; peaksReady = true; redrawWindow();
                } else if (d.status === 'pending') {
                    setTimeout(function () { fetchPeaks(true); }, PEAKS_POLL_MS);
                } else { peaksReady = true; redrawWindow(); }   // échec : ni onde ni attente, les couches restent
            }).catch(function () { peaksReady = true; });
        }
        /** (Re)lit les pics fins du média montré — à l'ouverture, et quand le média est refait. */
        function load() { fetchPeaks(false); }

        // ── Outil « Bornes » (décisions de Fabien du 2026-09-23 : une borne par jonction, deux
        // gestes, jamais un mot coupé ni perdu ; le calcul est serveur, `WamaSegments.retime`) ──
        var boundaryTool = false, boundaryDrag = null, hoverT = null, hoverHandle = -1, retiming = false;
        var dragging = false, hatches = {};
        function hatchPattern(ctx, color) {
            color = color || 'rgba(255,255,255,0.16)';
            if (hatches[color]) return hatches[color];
            var c = document.createElement('canvas'); c.width = c.height = 6;
            var g = c.getContext('2d');
            g.strokeStyle = color; g.lineWidth = 1;
            g.beginPath(); g.moveTo(0, 6); g.lineTo(6, 0); g.stroke();
            hatches[color] = ctx.createPattern(c, 'repeat');
            return hatches[color];
        }
        function handleAt(px, W, reach) {
            var s = segs(), best = -1, bestD = (reach || HANDLE_PX) + 1;
            for (var i = 1; i < s.length; i++) {
                var d = Math.abs(((s[i].start_time || 0) - viewStart) / viewDur * W - px);
                if (d < bestD) { bestD = d; best = i; }
            }
            return best;
        }
        function setBoundaryTool(on) {
            boundaryTool = !!on; boundaryDrag = null; hoverT = null; hoverHandle = -1;
            if (toolBtn) {
                toolBtn.classList.toggle('btn-warning', boundaryTool);
                toolBtn.classList.toggle('btn-outline-emphasis', !boundaryTool);
                toolBtn.setAttribute('aria-pressed', boundaryTool ? 'true' : 'false');
            }
            cv.style.cursor = boundaryTool ? 'crosshair' : '';
            drawZoom();
        }
        /** Un geste de borne, un à la fois : remplacé par ce que rend le serveur, après confirmation. */
        function settle(promise) {
            retiming = true;
            return promise.then(function () { retiming = false; boundaryDrag = null; drawZoom(); });
        }
        /** Déplace la jonction `i` (entre `i - 1` et `i`) à `t`. */
        function moveBoundary(i, t) {
            if (retiming || !routes.retime) return;
            settle(Seg.applyRetime({ url: routes.retime, segments: segs(), first: i - 1, count: 2,
                                     body: { op: 'move', time: t }, edit: edit, select: select,
                                     selectAt: i - 1, toast: toast }));
        }
        /** Ciseaux : coupe le segment qui contient `t` ; dans un silence, y crée un segment vide. */
        function splitAtTime(t) {
            if (retiming) return;
            settle(Seg.cutAt({ url: routes.retime, segments: segs(), t: t, duration: fullDur(),
                               edit: edit, select: select, toast: toast }));
        }

        // ── Dessin ──────────────────────────────────────────────────────────────────────────
        function drawZoom() {
            if (o.wave === false) return;
            var D = fullDur(); if (!D) return;
            clampView();
            var W = cv.clientWidth || 600, H = cv.clientHeight || 54;
            if (cv.width !== W) cv.width = W;
            if (cv.height !== H) cv.height = H;
            var ctx = cv.getContext('2d');
            ctx.clearRect(0, 0, W, H);
            var pxps = W / viewDur, mid = H / 2, s = segs();
            if (peaksReady && peaks && peaks.length && pxps >= LEGIBLE_PXPS) {
                var N = peaks.length;
                ctx.fillStyle = '#3b82f6';
                for (var x = 0; x < W; x++) {
                    var t0 = viewStart + (x / W) * viewDur, t1 = viewStart + ((x + 1) / W) * viewDur;
                    var i0 = Math.max(0, Math.min(N - 1, Math.floor(t0 / D * N)));
                    var i1 = Math.max(i0 + 1, Math.min(N, Math.ceil(t1 / D * N)));
                    var m = 0;
                    for (var k = i0; k < i1; k++) { if (peaks[k] > m) m = peaks[k]; }
                    var h = (m / 255) * (H - 4);
                    ctx.fillRect(x, mid - h / 2, 1, Math.max(1, h));
                }
            } else {
                ctx.fillStyle = '#5a5f68'; ctx.font = '11px sans-serif'; ctx.textAlign = 'center';
                ctx.fillText(!peaksReady ? 'Calcul de la forme d’onde…'
                                         : 'Zoomez pour afficher la forme d’onde', W / 2, mid + 4);
            }
            if (o.segments) {
                // Silences hachurés : l'audio qu'AUCUN segment ne couvre.
                ctx.fillStyle = hatchPattern(ctx);
                Seg.gaps(s, D).forEach(function (g) {
                    if (g[1] < viewStart || g[0] > viewStart + viewDur) return;
                    var x0 = Math.max(0, (g[0] - viewStart) / viewDur * W);
                    var x1 = Math.min(W, (g[1] - viewStart) / viewDur * W);
                    ctx.fillRect(x0, 0, Math.max(1, x1 - x0), H);
                });
            }
            // Les plages MARQUÉES par d'autres (propositions et enregistrement d'un mode d'écriture).
            bands().forEach(function (b) {
                var a = b.start, z = b.end == null ? axis.time() : b.end;
                if (z < viewStart || a > viewStart + viewDur) return;
                var x0 = Math.max(0, (a - viewStart) / viewDur * W);
                var x1 = Math.min(W, (z - viewStart) / viewDur * W);
                ctx.fillStyle = b.color; ctx.fillRect(x0, 0, Math.max(1, x1 - x0), H);
            });
            if (o.segments) {
                // Repères = les jonctions ; poignées quand l'outil Bornes est actif.
                ctx.strokeStyle = boundaryTool ? 'rgba(255,193,7,0.85)' : 'rgba(255,255,255,0.22)';
                ctx.lineWidth = 1;
                for (var j = 1; j < s.length; j++) {
                    var t = (boundaryDrag && boundaryDrag.i === j) ? boundaryDrag.t : (s[j].start_time || 0);
                    if (t < viewStart || t > viewStart + viewDur) continue;
                    var bx = (t - viewStart) / viewDur * W;
                    ctx.beginPath(); ctx.moveTo(bx, 0); ctx.lineTo(bx, H); ctx.stroke();
                    if (boundaryTool) {
                        ctx.fillStyle = 'rgba(255,193,7,0.95)';
                        ctx.beginPath(); ctx.moveTo(bx - 4, 0); ctx.lineTo(bx + 4, 0); ctx.lineTo(bx, 6); ctx.fill();
                    }
                }
            }
            if (boundaryTool && !boundaryDrag && hoverT != null && hoverHandle < 0) {
                var hx = (hoverT - viewStart) / viewDur * W;
                ctx.save(); ctx.setLineDash([3, 3]); ctx.strokeStyle = 'rgba(255,193,7,0.7)';
                ctx.beginPath(); ctx.moveTo(hx, 0); ctx.lineTo(hx, H); ctx.stroke(); ctx.restore();
            }
            var px = (axis.time() - viewStart) / viewDur * W;
            if (px >= 0 && px <= W) {
                ctx.strokeStyle = '#0dcaf0'; ctx.lineWidth = 2;
                ctx.beginPath(); ctx.moveTo(px, 0); ctx.lineTo(px, H); ctx.stroke(); ctx.lineWidth = 1;
            }
        }

        function renderHeatmap() {
            if (!heat) return;
            var D = fullDur(); if (!D) return;
            clampView();
            heat.innerHTML = '';
            var frag = document.createDocumentFragment();
            segs().forEach(function (s, i) {
                var st = s.start_time || 0, en = s.end_time || st;
                if (en < viewStart || st > viewStart + viewDur) return;
                var L = Math.max(0, (st - viewStart) / viewDur * 100), R = Math.min(100, (en - viewStart) / viewDur * 100);
                var z = document.createElement('div');
                z.className = 'hz';
                z.style.left = L + '%';
                z.style.width = Math.max(0.4, R - L) + '%';
                z.style.background = Seg.severityColor(s);
                z.title = Seg.tooltip(s, i);
                z.addEventListener('click', function () { axis.playFrom(st); select(i); });
                frag.appendChild(z);
            });
            heat.appendChild(frag);
        }

        function drawMini() {
            if (!mini) return;
            var D = fullDur(); if (!D) return;
            var W = mini.clientWidth || 600, H = mini.clientHeight || 14;
            if (mini.width !== W) mini.width = W;
            if (mini.height !== H) mini.height = H;
            var ctx = mini.getContext('2d'); ctx.clearRect(0, 0, W, H);
            segs().forEach(function (s) {
                var st = s.start_time || 0, en = s.end_time || st;
                ctx.fillStyle = Seg.severityColor(s);
                ctx.fillRect(st / D * W, 0, Math.max(1, (en - st) / D * W), H);
            });
            var vx = viewStart / D * W, vw = Math.max(2, viewDur / D * W);
            ctx.fillStyle = 'rgba(13,202,240,0.18)'; ctx.fillRect(vx, 0, vw, H);
            ctx.strokeStyle = '#0dcaf0'; ctx.lineWidth = 1.5;
            ctx.strokeRect(vx + 0.5, 0.5, Math.max(1, vw - 1), H - 1);
        }

        // ── Les LIGNES DE PISTES et la LIGNE COMPLÈTE (2026-11-28) ──────────────────────────────
        // Une ligne = un canevas (une transcription porte des milliers de phrases : aucun élément
        // par segment), la marque sous le pointeur se retrouve par le temps (`entryAt`). La tête
        // de lecture est un élément par ligne : elle bouge à chaque battement sans rien redessiner.
        var laneRows = {};                            // clé → {box, label, bar, canvas, head, seen, track}
        var chosen = { track: '', ranks: [], anchor: null };
        // Ce qui reste choisi sur les AUTRES lignes (`{clé: rangs}`, 2026-12-07) : un Ctrl+clic ou un
        // Maj+clic sur une autre piste AJOUTE à la boucle — le refrain et les mesures difficiles d'une
        // autre piste se jouent à la suite. Les gestes visent la ligne de `chosen`, la dernière cliquée.
        // Chaque ligne y garde aussi son ANCRE (`{clé: {ranks, anchor}}`), d'où part son Maj+clic.
        var others = {};
        // La ligne que les outils VISENT quand rien n'y est choisi : la dernière ligne à gestes
        // cliquée — une piste VIDE (la première image clé d'un réglage) n'a rien à choisir.
        var aimed = '';
        var clock = function (t) { return global.WamaAxis.formatTime(t, true); };
        function shownTracks() { var t = cfg.tracks ? cfg.tracks() : null; return Array.isArray(t) ? t : []; }

        function syncLanes() {
            var tracks = shownTracks(), kept = {};
            tracks.forEach(function (track, i) {
                kept[track.key] = true;
                var row = laneRows[track.key];
                if (!row) {
                    row = laneRows[track.key] = { seen: {} };
                    row.box = el('div', 'wama-timeline-lane', { 'data-lane': track.key });
                    // La ligne du NOM : le nom à gauche, les outils de la piste au bout (`laneTools`),
                    // sans hauteur ajoutée.
                    row.top = el('div', 'wama-timeline-lane-top');
                    row.label = el('div', 'wama-timeline-lane-label');
                    row.tools = el('span', 'wama-timeline-lane-tools');
                    row.top.appendChild(row.label); row.top.appendChild(row.tools);
                    row.bar = el('div', 'wama-timeline-lane-bar');
                    row.canvas = el('canvas', 'wama-timeline-lane-marks');
                    row.head = el('div', 'wama-timeline-head');
                    row.bar.appendChild(row.canvas); row.bar.appendChild(row.head);
                    row.box.appendChild(row.top); row.box.appendChild(row.bar);
                    row.bar.addEventListener('mousemove', function (e) { hoverLane(row, e); });
                }
                if (lanesHost.children[i] !== row.box) lanesHost.insertBefore(row.box, lanesHost.children[i] || null);
                row.track = track;
                row.box.classList.toggle('curve', !!track.setting);
                row.label.textContent = track.label + (track.total != null ? ' · ' + track.total : '')
                    + (track.edited ? ' · retouchée' : '') + (track.note ? ' — ' + track.note : '');
                laneTools(row);
            });
            Object.keys(laneRows).forEach(function (key) {
                if (kept[key]) return;
                if (laneRows[key].box.parentNode) laneRows[key].box.parentNode.removeChild(laneRows[key].box);
                delete laneRows[key];
            });
            syncClip();
        }

        /** Les OUTILS d'une piste, au bout de la ligne de son nom (`WAMA_COLLABORATION §7.0bis`,
         *  décision de Fabien du 2026-12-09) : son MODE — l'activation d'une piste de réglage —,
         *  ↶ ↷ quand ils servent, et « ⋯ » (par 5, tout). Lus de ce que la piste dit d'elle
         *  (`history` : ce qu'elle peut défaire et rétablir dans l'historique de la card ;
         *  `setting.modes`, `setting.mode`), posés par la page (`cfg.step`, `cfg.act`) ; le menu est
         *  le menu commun (`WamaCardMenu`). Créés UNE fois, puis montrés, cachés, grisés : un bouton
         *  qui quitterait la page sous le clic ferait perdre la main à la vue (`WamaKeys`), et
         *  Ctrl+Z ne lui arriverait plus. */
        function laneTools(row) {
            var track = row.track, said = (cfg.step && track.history) || null;
            var setting = cfg.act && track.setting && (track.gestures || []).length ? track.setting : null;
            var made = row.made;
            if (!made) {
                made = row.made = {};
                var key = track.key;
                if (setting && (setting.modes || []).length) {
                    var hint = 'Mode de la piste « ' + track.label + ' » — ' + (setting.honoured === PLAYBACK_HONOURED
                        ? 'Off : la vitesse du transport s’applique, la courbe gardée en transparence ; Lecture : la '
                          + 'courbe mène (toucher la vitesse du transport la passe en Off) ; Offset : la vitesse du '
                          + 'transport décale la courbe entière ; Touch, Latch, Write : la vitesse du transport '
                          + 's’écrit dans la courbe pendant la lecture'
                        : 'Off : sa courbe est gardée, mais ignorée');
                    var pick = made.mode = el('select', 'form-select form-select-sm wama-timeline-lane-mode',
                                              { 'data-lane-tool': 'mode', title: hint, 'aria-label': hint });
                    setting.modes.forEach(function (m) {
                        var opt = el('option', '', { value: m[0] });
                        opt.textContent = m[1];
                        pick.appendChild(opt);
                    });
                    pick.addEventListener('change', function () {
                        var wanted = pick.value, before = (row.track.setting || {}).mode || '';
                        if (busy) { pick.value = before; return; }
                        aim(key);
                        busy = true; syncEdit(); syncCard();
                        Promise.resolve(cfg.act(key, { gesture: 'mode', set: { mode: wanted } })).then(function (done) {
                            busy = false;
                            if (!done) pick.value = before;
                            redrawWindow();
                        }, function () { busy = false; pick.value = before; redrawWindow(); });
                    });
                    row.tools.appendChild(pick);
                }
                var tool = function (name, icon, title, run) {
                    var b = made[name] = el('button', 'btn btn-xs wama-timeline-lane-tool',
                                            { type: 'button', 'data-lane-tool': name, title: title, 'aria-label': title });
                    b.innerHTML = '<i class="fas ' + icon + '"></i>';
                    b.hidden = true;
                    b.addEventListener('click', function (e) { e.stopPropagation(); if (!busy) run(b, e); });
                    row.tools.appendChild(b);
                };
                // COPIER / COLLER l'automation de la piste (2026-12-13) : la piste dit la NATURE de
                // copie qu'elle prend (`setting.clip_kind`) ; copier demande la copie à la page
                // (`cfg.copy`), coller la pose comme un geste (`cfg.act`, `paste`).
                if (clipKindOf(track) && cfg.copy) {
                    tool('copy', 'fa-copy', 'Copier l’automation de « ' + track.label + ' » — la plage choisie, '
                         + 'sinon toute la piste (Alt+C)', function () { copyLanes([row]); });
                    if (cfg.act) {
                        tool('paste', 'fa-paste', 'Coller sur « ' + track.label + ' » au même instant que la copie, '
                             + 'les valeurs ramenées à la plage de ce réglage (Alt+V) — Maj+clic : à la tête de '
                             + 'lecture (Alt+Maj+V)', function (b, e) { pasteOn([row], !!(e && e.shiftKey)); });
                    }
                }
                tool('undo', HISTORY_ICONS.undo, 'Défaire le dernier geste de « ' + track.label + ' »',
                     function () { stepHistory(key, 'undo'); });
                tool('redo', HISTORY_ICONS.redo, 'Rétablir le dernier geste défait de « ' + track.label + ' »',
                     function () { stepHistory(key, 'redo'); });
                tool('more', 'fa-ellipsis', 'Défaire ou rétablir plusieurs gestes de « ' + track.label + ' »',
                     function (b) { moreMenu(row, b); });
            }
            if (made.mode) {
                made.mode.hidden = !setting;
                if (setting && document.activeElement !== made.mode) made.mode.value = setting.mode || '';
            }
            var undo = (said && said.undo) || 0, redo = (said && said.redo) || 0;
            made.undo.hidden = !undo; made.redo.hidden = !redo; made.more.hidden = undo < 2 && redo < 2;
            if (made.copy) made.copy.hidden = false;
            // « Coller » ne se montre que sur une piste où l'on peut poser un geste, quand le
            // presse-papier porte une copie de sa nature.
            if (made.paste) made.paste.hidden = !(track.gestures || []).length || !clipboardHas(track);
            // Pendant un geste en cours : INACTIFS sans `disabled` — un contrôle désactivé perd le
            // focus, et la zone sa main avec lui (Ctrl+Z ne lui arrivait plus après « ⋯ », vu au
            // navigateur le 2026-12-09) ; le clic et le changement attendent la fin (`busy`).
            ['mode', 'copy', 'paste', 'undo', 'redo', 'more'].forEach(function (name) {
                if (made[name]) made[name].setAttribute('aria-disabled', busy ? 'true' : 'false');
            });
        }

        /** Le menu « ⋯ » d'une piste : défaire ou rétablir par pas (`STEP_MANY`), ou tout — lu au
         *  moment du clic dans ce que la piste dit d'elle (`history`). */
        function moreMenu(row, button) {
            var key = row.track.key;
            var entries = historySteps(row.track.history).map(function (one) {
                return { icone: 'fas ' + one.icon, libelle: one.label,
                         agir: function () { stepHistory(key, one.action, one.every ? 0 : one.count, !!one.every); } };
            });
            var r = button.getBoundingClientRect();
            if (global.WamaCardMenu && entries.length) global.WamaCardMenu.ouvrir(r.left, r.bottom + 4, entries, row.track.label);
        }

        // ── COPIER / COLLER une automation (2026-12-13) ─────────────────────────────────────────
        /** Le presse-papier porte-t-il une copie qui se COLLE sur cette piste — de sa nature, et du
         *  même réglage, ou seule (`pastePlan`) ? */
        function clipboardHas(track) {
            var kind = clipKindOf(track), held = kind && Clip ? Clip.get(kind) : null;
            var lane = [{ key: track.key, name: (track.setting || {}).name }];
            return !!(held && pastePlan(held.tracks || [], lane, track.key).pairs.length);
        }
        /** Les lignes montrées qui se copient (`clipKindOf`), dans l'ordre — `filled` : seules celles
         *  qui portent une courbe (le geste global de la card copie ses automations, pas ses
         *  réglages à plat) ; sinon celles où l'on peut COLLER (une piste à gestes). */
        function clipLanes(filled) {
            return shownTracks().map(function (t) { return laneRows[t.key]; }).filter(function (row) {
                if (!row || !clipKindOf(row.track)) return false;
                return filled ? (row.track.entries || []).length > 0 : (row.track.gestures || []).length > 0;
            });
        }
        /** La piste en main (`editRow`) parmi celles qui se copient — `paste` : où l'on peut coller. */
        function clipRow(paste) {
            return editRow(function (t) {
                return !!clipKindOf(t) && (!paste || (t.gestures || []).length > 0);
            });
        }
        /** COPIE les lignes `rows` — la plage choisie sur l'axe (de son début à sa fin), sinon chaque
         *  piste entière : la page demande la copie au serveur (`cfg.copy`), le presse-papier la garde,
         *  une par nature. */
        function copyLanes(rows) {
            if (!cfg.copy || !Clip) return;
            if (!rows.length) { toast('Aucune automation à copier : aucune piste de réglage ne porte de courbe', 'warning'); return; }
            var span = selectionHull(axis ? axis.selection() : []);
            Promise.all(rows.map(function (row) { return Promise.resolve(cfg.copy(row.track.key, span)); }))
                .then(function (clips) {
                    var byKind = {};
                    clips.forEach(function (clip, i) {
                        var kind = clipKindOf(rows[i].track);
                        (byKind[kind] = byKind[kind] || []).push(clip);
                    });
                    Object.keys(byKind).forEach(function (kind) { Clip.put(kind, { tracks: byKind[kind] }); });
                    toast(copiedSaid(clips, span, clock), 'success');
                }, function (err) {
                    toast('Copie impossible — ' + ((err && err.message) || err), 'danger');
                });
        }
        /** COLLE la copie du presse-papier sur les lignes `rows` (`pastePlan` : la piste du même
         *  réglage ; une seule copie va sur la piste en main), à la tête de lecture (`atHead`) ou au
         *  même instant que la copie — un geste `paste` par piste, posé par la page (`cfg.act`), dans
         *  l'ordre. `whole` : le geste de la card (ce qui reste sans piste se dit). */
        function pasteOn(rows, atHead, whole) {
            if (!cfg.act || !Clip || busy) return;
            rows = rows.filter(function (row) { return row && (row.track.gestures || []).length; });
            var pairs = [], missing = [];
            var hand = whole ? clipRow(true) : rows[0];
            var kinds = {};
            rows.forEach(function (row) { kinds[clipKindOf(row.track)] = true; });
            Object.keys(kinds).forEach(function (kind) {
                var held = Clip.get(kind) || {};
                var lanes = rows.filter(function (row) { return clipKindOf(row.track) === kind; })
                    .map(function (row) { return { key: row.track.key, name: row.track.setting.name }; });
                var fallback = hand && clipKindOf(hand.track) === kind ? hand.track.key : '';
                var plan = pastePlan(held.tracks || [], lanes, fallback);
                pairs = pairs.concat(plan.pairs);
                missing = missing.concat(plan.missing);
            });
            if (!pairs.length) {
                toast(missing.length ? 'Rien à coller ici : aucune piste du même réglage que « ' + missing.join(' », « ') + ' »'
                                     : 'Le presse-papier ne porte aucune automation', 'warning');
                return;
            }
            var at = atHead && axis ? axis.time() : null;
            busy = true; syncEdit(); syncCard();
            Object.keys(laneRows).forEach(function (k) { laneTools(laneRows[k]); });
            pairs.reduce(function (done, pair) {
                return done.then(function (count) {
                    var body = { gesture: 'paste', set: { clip: pair[1] } };
                    if (at != null) body.start = Math.round(at * 1000) / 1000;
                    return Promise.resolve(cfg.act(pair[0], body)).then(function (ok) { return count + (ok ? 1 : 0); });
                });
            }, Promise.resolve(0)).then(function (count) {
                busy = false;
                redrawWindow();
                if (whole && count && missing.length) {
                    toast('Collé sur ' + count + ' piste' + (count > 1 ? 's' : '') + ' — sans piste du même réglage ici : « '
                          + missing.join(' », « ') + ' »', 'warning');
                }
            }, function () { busy = false; redrawWindow(); });
        }
        function syncClip() {
            if (!laneRows || !Object.keys(clipBtns).length) return;
            var copied = clipLanes(true).length, pasted = clipLanes(false).some(function (row) { return clipboardHas(row.track); });
            if (clipBtns.copy) clipBtns.copy.hidden = !copied;
            if (clipBtns.paste) clipBtns.paste.hidden = !pasted;
            Object.keys(clipBtns).forEach(function (name) {
                clipBtns[name].setAttribute('aria-disabled', busy ? 'true' : 'false');
            });
        }
        // Une copie faite ailleurs (une autre card, un autre onglet) : « Coller » se montre.
        var offClip = Clip && cfg.copy ? Clip.subscribe(function () {
            if (host.isConnected === false) { offClip(); return; }
            Object.keys(laneRows).forEach(function (k) { laneTools(laneRows[k]); });
            syncClip();
        }) : null;

        /** Défait ou rétablit dans l'historique de la card (`cfg.step`) : le dernier geste de la piste
         *  `key` — de la card entière quand `key` est vide —, `count` gestes, ou tous (`every`). */
        function stepHistory(key, action, count, every) {
            if (!cfg.step || busy) return;
            if (key) aim(key);
            // Ce que le pas peut changer : la ligne nommée, ou toutes (pas de la card).
            var reaches = !key || ranksOf(key).length > 0;
            busy = true; syncEdit(); syncCard();
            Object.keys(laneRows).forEach(function (k) { laneTools(laneRows[k]); });
            Promise.resolve(cfg.step(key, { action: action, count: count || 1, every: !!every }))
                .then(function (done) {
                    busy = false;
                    redrawWindow();
                    // Le pas a pu défaire une scission ou une fusion : les rangs choisis ne désignent
                    // plus les mêmes segments — la sélection se lève, comme après un geste qui les
                    // change (`act`). Refusé, rien n'a bougé : elle reste ; et le pas d'une AUTRE
                    // ligne (une courbe de réglage) laisse les segments choisis ailleurs.
                    if (done !== false && reaches) { choose('', []); redrawWindow(); }
                }, function () { busy = false; redrawWindow(); });
        }

        function drawLane(row) {
            var track = row.track, cvs = row.canvas, D = fullDur();
            var W = cvs.clientWidth || 300, H = cvs.clientHeight || 18, ratio = global.devicePixelRatio || 1;
            if (cvs.width !== Math.round(W * ratio)) cvs.width = Math.round(W * ratio);
            if (cvs.height !== Math.round(H * ratio)) cvs.height = Math.round(H * ratio);
            var ctx = cvs.getContext('2d');
            ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
            ctx.clearRect(0, 0, W, H);
            if (!D) return;
            var isChosen = {};
            ranksOf(track.key)
                .forEach(function (r) { isChosen[r] = true; });
            // Le CONTOUR d'un segment choisi prend la couleur du texte du thème (clair sur sombre,
            // sombre sur clair) : il tranche sur toute teinte de marque.
            var worn = global.getComputedStyle ? global.getComputedStyle(row.bar) : {};
            var outline = worn.color || '#fff';
            // Le FILET d'une marque de niveau : la teinte la plus claire se perd sur un thème clair.
            var edge = track.scale === 'severity' && worn.getPropertyValue
                ? worn.getPropertyValue('--wama-tx-level-edge').trim() : '';
            ctx.font = '10px sans-serif'; ctx.textBaseline = 'middle'; ctx.textAlign = 'left';
            // La COURBE d'une piste de réglage (`curveOf`) : la valeur dans le temps, dans la teinte
            // de la tête de lecture ; ses images clés y sont des losanges, à leur valeur.
            var curve = curveOf(track, viewStart, viewDur, W), range = curve ? valueRange(track) : null;
            var pad = 4, ySpan = H - 2 * pad;
            if (curve) {
                // Le MODE de la piste (2026-12-10, Fabien) : en Off, la courbe écrite reste en
                // TRANSPARENCE et la valeur qui s'applique se dessine par-dessus — la consigne du
                // transport pour la vitesse de lecture, la valeur de la card pour un autre réglage ;
                // en Offset, la courbe que la consigne décale, en tirets à côté de la courbe écrite.
                var setting = track.setting, mode = setting.mode || 'read';
                var chosen = setting.honoured === PLAYBACK_HONOURED && axis && axis.speed ? axis.speed() : null;
                var line = function (points, alpha, dash) {
                    ctx.globalAlpha = alpha;
                    if (ctx.setLineDash) ctx.setLineDash(dash || []);
                    ctx.beginPath();
                    points.forEach(function (p, k) {
                        var y = pad + (1 - p[1]) * ySpan;
                        if (k) ctx.lineTo(p[0], y); else ctx.moveTo(p[0], y);
                    });
                    ctx.stroke();
                };
                ctx.strokeStyle = (global.getComputedStyle && global.getComputedStyle(row.head).backgroundColor) || outline;
                ctx.lineWidth = 1.5;
                line(curve, mode === 'off' ? 0.3 : 0.85);
                var applied = mode === 'off' ? curveOf(track, viewStart, viewDur, W,
                                                       { flat: chosen != null ? chosen : setting.base })
                    : mode === 'offset' && chosen != null && Math.abs(chosen - 1) > 0.005
                        ? curveOf(track, viewStart, viewDur, W, { times: chosen }) : null;
                if (applied) line(applied, 0.9, mode === 'offset' ? [4, 3] : null);
                if (ctx.setLineDash) ctx.setLineDash([]);
                ctx.globalAlpha = 1;
            }
            (track.entries || []).forEach(function (entry) {
                // La teinte se lit pour TOUTE marque, montrée ou non : l'ordre des catégories est
                // celui de la piste, pas celui de la fenêtre.
                var color = colorOf(track, entry.mark, entry.rank, row.seen);
                var at = placeOf(entry.mark, viewStart, viewDur, D);
                if (!at) return;
                var x = at.left * W, w = at.width * W;
                ctx.globalAlpha = entry.mark.masked ? 0.3 : 1;
                ctx.fillStyle = color;
                if (entry.mark.time != null) {
                    var v = Number(entry.mark.value), cx = Math.round(x);
                    if (range && isFinite(v)) {
                        var cy = pad + (1 - heightOf(range, v)) * ySpan;
                        ctx.beginPath(); ctx.moveTo(cx, cy - 5); ctx.lineTo(cx + 5, cy);
                        ctx.lineTo(cx, cy + 5); ctx.lineTo(cx - 5, cy); ctx.closePath(); ctx.fill();
                        if (isChosen[entry.rank]) { ctx.strokeStyle = outline; ctx.lineWidth = 2; ctx.stroke(); }
                    } else {
                        ctx.fillRect(cx - 1, 0, 2, H);
                        if (isChosen[entry.rank]) { ctx.strokeStyle = outline; ctx.lineWidth = 2; ctx.strokeRect(cx - 3, 1, 6, H - 2); }
                    }
                    ctx.globalAlpha = 1;
                    return;
                }
                var body = Math.max(1, w - (w >= DENSE_PX ? 1 : 0));    // un filet entre deux voisins
                ctx.fillRect(x, 1, body, H - 2);
                if (entry.mark.masked) { ctx.fillStyle = hatchPattern(ctx); ctx.fillRect(x, 1, body, H - 2); }
                if (edge && edge !== 'transparent' && w >= DENSE_PX) {
                    ctx.strokeStyle = edge; ctx.lineWidth = 1;
                    ctx.strokeRect(x + 0.5, 1.5, Math.max(1, body - 1), H - 3);
                }
                ctx.globalAlpha = 1;
                // La CASE du segment (`checks`) : vide, ou pleine et cochée quand il est choisi.
                var boxed = o.checks && w >= CHECK_MIN_PX, ink = inkOn(color);
                if (boxed) {
                    var top = Math.round((H - CHECK_PX) / 2);
                    ctx.globalAlpha = entry.mark.masked ? 0.55 : 0.9;
                    ctx.strokeStyle = ink; ctx.lineWidth = 1;
                    ctx.strokeRect(x + 3.5, top + 0.5, CHECK_PX - 1, CHECK_PX - 1);
                    if (isChosen[entry.rank]) {
                        ctx.fillStyle = ink; ctx.fillRect(x + 3, top, CHECK_PX, CHECK_PX);
                        ctx.strokeStyle = color; ctx.lineWidth = 1.5;
                        ctx.beginPath(); ctx.moveTo(x + 5, top + 4.5); ctx.lineTo(x + 7, top + 6.5);
                        ctx.lineTo(x + 10.5, top + 2.5); ctx.stroke();
                    }
                    ctx.globalAlpha = 1;
                }
                var inset = boxed ? CHECK_PX + 7 : 4;
                var caption = w >= 22 + inset ? captionOf(track, entry.mark) : '';
                if (caption) {
                    ctx.save();
                    ctx.beginPath(); ctx.rect(x + inset - 1, 0, body - inset - 1, H); ctx.clip();
                    ctx.fillStyle = ink;
                    ctx.fillText(caption, x + inset, H / 2 + 0.5);
                    ctx.restore();
                }
                if (isChosen[entry.rank]) {
                    ctx.strokeStyle = outline; ctx.lineWidth = 2;
                    ctx.strokeRect(x + 1, 2, Math.max(1, body - 2), H - 4);
                }
            });
            // Ce qui n'est pas (encore) LU se voit : des hachures, jamais le fond d'une piste vide.
            if (track.until != null && track.until < viewStart + viewDur) {
                var unread = Math.max(0, (track.until - viewStart) / viewDur) * W;
                ctx.globalAlpha = 0.3;
                ctx.fillStyle = hatchPattern(ctx, outline);
                ctx.fillRect(unread, 0, W - unread, H);
                ctx.globalAlpha = 1;
            }
        }

        function moveHeads() {
            var D = fullDur(), t = axis ? axis.time() : 0;
            if (axisHead) axisHead.style.left = (D ? Math.max(0, Math.min(1, t / D)) * 100 : 0) + '%';
            var inside = viewDur > 0 && t >= viewStart && t <= viewStart + viewDur;
            Object.keys(laneRows).forEach(function (key) {
                var head = laneRows[key].head;
                head.style.display = inside ? '' : 'none';
                if (inside) head.style.left = ((t - viewStart) / viewDur * 100) + '%';
            });
        }

        function drawOverview() {
            if (!axisLine) return;
            var D = fullDur();
            // Montrée même quand elle couvre tout : c'est par ses bords qu'on l'ouvre au zoom.
            axisWin.style.display = D ? '' : 'none';
            axisWin.classList.toggle('whole', viewDur >= D - 1e-6);
            if (D) {
                axisWin.style.left = (viewStart / D * 100) + '%';
                axisWin.style.width = (viewDur / D * 100) + '%';
            }
            axisSel.innerHTML = '';
            (D && axis ? axis.selection() : []).forEach(function (r) {
                var range = el('div', 'wama-timeline-axis-range');
                range.style.left = (r[0] / D * 100) + '%';
                range.style.width = (Math.max(0, r[1] - r[0]) / D * 100) + '%';
                axisSel.appendChild(range);
            });
        }

        function drawLanes() {
            if (lanesHost) {
                syncLanes();
                adopt();
                Object.keys(laneRows).forEach(function (key) { drawLane(laneRows[key]); });
            }
            drawOverview();
            moveHeads();
            syncTools();
        }

        /** Les plages des rangs `ranks` de la ligne `key` ([] sans elle). */
        function rowRanges(key, ranks) {
            var row = laneRows[key];
            return row ? rangesOf(row.track.entries, ranks, fullDur()) : [];
        }
        /** Les rangs choisis de la ligne `key` : ceux de la ligne visée, ou ceux qu'elle garde. */
        function ranksOf(key) { return chosen.track === key ? chosen.ranks : ((others[key] || {}).ranks || []); }
        /** L'ancre de la ligne `key` : son dernier clic, d'où part un Maj+clic (null sans elle). */
        function anchorOf(key) {
            var a = chosen.track === key ? chosen.anchor : (others[key] || {}).anchor;
            return a == null ? null : a;
        }
        /** Pose la sélection d'une ligne — et celle de l'AXE, que la boucle parcourt. `combine` : elle
         *  s'AJOUTE à ce qui est choisi ailleurs (les autres lignes, les mesures de la partition) au
         *  lieu de le remplacer — seules les plages de CETTE ligne changent. */
        function choose(key, ranks, anchor, combine) {
            var had = combine ? rowRanges(key, ranksOf(key)) : null;
            if (!combine) others = {};
            else if (chosen.track && chosen.track !== key && chosen.ranks.length) others[chosen.track] = { ranks: chosen.ranks, anchor: chosen.anchor };
            delete others[key];
            chosen = { track: ranks.length ? key : '', ranks: ranks, anchor: anchor == null ? null : anchor };
            var said = adopted = picksNow();
            // La sélection que l'axe reçoit vient d'ICI : ce qui n'y pose aucune plage — un segment
            // masqué, une image clé — reste choisi (`keepCovered`) : on le nomme, on lève son
            // masque, on change la valeur d'une image clé, on l'amène, on la retire.
            choosing = true;
            try {
                if (!combine) { axis.setSelection(rowRanges(key, ranks), said); return; }
                // Les autres lignes reposent leurs plages : un segment retiré ici ne retire pas le
                // même temps choisi sur une autre piste.
                var kept = [];
                Object.keys(others).forEach(function (k) { kept = kept.concat(rowRanges(k, others[k].ranks)); });
                axis.editSelection(had, rowRanges(key, ranks).concat(kept), said);
            } finally { choosing = false; }
        }
        var choosing = false;
        /** Ce que cette vue a choisi, dit à l'axe (`setSelection(ranges, picks)`). */
        function picksNow() {
            var rest = {};
            Object.keys(others).forEach(function (k) { rest[k] = { ranks: others[k].ranks.slice(), anchor: others[k].anchor }; });
            return { track: chosen.track, ranks: chosen.ranks.slice(), anchor: chosen.anchor, others: rest };
        }
        /** La sélection REÇUE (2026-12-09, Fabien : « la sélection ne suit pas entre la preview de la
         *  card, la modale et le plein écran, et elle est perdue à la réouverture ») : l'axe de la
         *  visionneuse, ou de la card qu'on retrouve, reçoit la sélection de l'autre (`takeClock` /
         *  `giveClock`) avec ce qui l'a produite (`axis.selectionPicks`) ; cette vue en reprend les
         *  segments — ceux que l'axe couvre encore —, une fois ses lignes chargées. */
        var adopted = null;
        function adopt() {
            var p = axis && axis.selectionPicks ? axis.selectionPicks() : null;
            if (!p || p === adopted || choosing) return;
            var keys = [p.track].concat(Object.keys(p.others || {})).filter(Boolean);
            var here = keys.filter(function (k) { return !!laneRows[k]; });
            if (!here.length) return;                                   // aucune de ses lignes encore
            // Les lignes montrées la prennent ; une ligne pas encore chargée (ou repliée) la prendra
            // à son arrivée : la reprise n'est close que quand toutes sont là.
            if (here.length === keys.length) adopted = p;
            var held = function (key, ranks) {
                if (!laneRows[key]) return [];
                return (ranks || []).filter(function (r) {
                    var spans = rowRanges(key, [r]);
                    return !spans.length || spans.every(function (s) { return axis.covers(s); });
                });
            };
            others = {};
            Object.keys(p.others || {}).forEach(function (k) {
                var ranks = held(k, p.others[k].ranks);
                if (ranks.length) others[k] = { ranks: ranks, anchor: p.others[k].anchor };
            });
            var ranks = p.track ? held(p.track, p.ranks) : [];
            chosen = { track: ranks.length ? p.track : '', ranks: ranks, anchor: p.anchor == null ? null : p.anchor };
            if (chosen.track) aimed = chosen.track;
        }
        function laneTime(bar, clientX) {
            var rect = bar.getBoundingClientRect();
            return { t: viewStart + (clientX - rect.left) / (rect.width || 1) * viewDur, width: rect.width || 1 };
        }
        function clickLane(key, bar, e) {
            var D = fullDur(), row = laneRows[key];
            if (!D || !row) return;
            var at = laneTime(bar, e.clientX), entries = row.track.entries || [];
            if (cfg.act && (row.track.gestures || []).length) aim(key);
            var i = entryAt(entries, at.t, D, EVENT_REACH_PX / at.width * viewDur);
            if (i < 0) { axis.seek(Math.max(0, at.t)); return; }      // entre deux marques : y aller
            var entry = entries[i], b = boundsOf(entry.mark, D);
            if (b[0] === b[1]) {                                      // un événement : s'y placer —
                // et, sur une piste où des gestes se posent (des images clés), le CHOISIR : Ctrl+clic
                // en ajoute un, un second clic le lâche.
                if (cfg.act && (row.track.gestures || []).length) {
                    var mine = chosen.track === key;
                    choose(key, picked(mine ? chosen.ranks : [], entry.rank,
                                       (e.ctrlKey || e.metaKey) ? 'toggle' : 'single', null), entry.rank);
                    redrawWindow();
                }
                axis.seek(b[0]);
                return;
            }
            var boxed = o.checks && onCheck(entry.mark, at.t, viewStart, viewDur, at.width, D);
            var how = e.shiftKey ? 'range' : (e.ctrlKey || e.metaKey || boxed) ? 'toggle' : 'single';
            var same = chosen.track === key;
            // Ctrl+clic, Maj+clic ou la case : on COMBINE (une autre piste s'ajoute à la boucle) ; un
            // clic simple remplace tout : il ne lâche le segment que s'il était SEUL choisi, toutes
            // pistes confondues — sinon il le garde seul (« remplacer », pas « tout lever »).
            var alone = same && !Object.keys(others).length;
            var ranks = picked(how === 'single' ? (alone ? chosen.ranks : []) : ranksOf(key),
                               entry.rank, how, anchorOf(key));
            choose(key, ranks, entry.rank, how !== 'single');
            // Un clic simple PLACE la lecture au début du segment — sauf boucle qui tourne : l'axe
            // y repart de lui-même quand la lecture en est sortie (`setSelection`).
            if (how === 'single' && ranks.length && !(axis.looping() && axis.playing())) axis.seek(b[0]);
        }
        // ── Les gestes de la card sur une piste (`cfg.act`) ─────────────────────────────────────
        /** La ligne que les gestes visent : celle de la sélection si sa piste en permet, sinon la
         *  ligne VISÉE (`aim`), sinon la première ligne montrée qui en permet. */
        function aim(key) {
            aimed = key;
            syncEdit();
        }
        /** La PISTE EN MAIN : celle de la sélection, la ligne visée, sinon la première montrée —
         *  parmi celles que `accepts(piste)` retient (par défaut : une piste à gestes). Défaire,
         *  copier et coller la lisent tous ici (2026-12-13). */
        function editRow(accepts) {
            accepts = accepts || function (t) { return (t.gestures || []).length > 0; };
            var own = laneRows[chosen.track];
            if (own && accepts(own.track)) return own;
            var mine = laneRows[aimed];
            if (mine && accepts(mine.track)) return mine;
            var first = shownTracks().filter(accepts)[0];
            return (first && laneRows[first.key]) || null;
        }
        function offer(row) {
            return offered(row.track, chosen.track === row.track.key ? chosen.ranks : [],
                           axis ? axis.time() : null, fullDur());
        }
        function syncEdit() {
            if (!cfg.act) return;
            var row = editRow(), can = row ? offer(row) : null;
            // La ligne que la barre SERT se voit, même quand personne ne l'a cliquée (la première
            // ligne à gestes) — c'est aussi celle d'Alt+Z / Alt+Y.
            Object.keys(laneRows).forEach(function (k) { laneRows[k].box.classList.toggle('aimed', laneRows[k] === row); });
            Object.keys(editBtns).forEach(function (name) {
                var b = editBtns[name];
                var said = !!row && stated(row.track, name);
                b.hidden = !said;
                if (name === 'label') {
                    b.title = row && row.track.setting ? 'Valeur des images clés choisies' : LABEL_TITLE;
                }
                // Scinder, poser et amener dépendent de la tête de lecture, qui bouge sans que les
                // outils soient revus : le bouton reste offert, et dit au clic ce qui manque.
                b.disabled = busy || !said || (AT_HEAD.indexOf(name) < 0 && !can[name].length);
            });
        }
        /** Ce que la card ENTIÈRE peut défaire et rétablir (`cfg.cardHistory`). Éteint par
         *  `aria-disabled`, pas `disabled` : un bouton désactivé perd le focus, et les touches de
         *  la zone avec lui (vu au navigateur, 2026-12-09) — le clic est gardé dans `cardStep`. */
        function cardCount(name) {
            var card = (cfg.cardHistory && cfg.cardHistory()) || {};
            return card[name] || 0;
        }
        function syncCard() {
            syncClip();
            Object.keys(cardBtns).forEach(function (name) {
                var n = cardCount(name), b = cardBtns[name];
                b.setAttribute('aria-disabled', busy || !n ? 'true' : 'false');
                b.title = (name === 'undo'
                    ? 'Tout défaire sur la card — toutes pistes : elle revient à son état d’avant les gestes'
                      + ' (la courbe d’un calcul automatique, sinon le réglage à plat)'
                    : 'Tout rétablir sur la card — toutes pistes') + (n ? ' (' + n + ' geste' + (n > 1 ? 's' : '') + ')' : '');
            });
        }
        function cardStep(name) {
            if (busy || !cardCount(name)) return;
            stepHistory('', name, 0, true);
        }
        /** Les formes proposées au champ de saisie (`[[clé, libellé], …]`, dites par le serveur) :
         *  une liste de complétion, la clé à saisir, le libellé à côté. */
        function listShapes(field, shapes) {
            var list = el('datalist', '', { id: 'wama-timeline-shapes-' + Date.now() });
            shapes.forEach(function (s) {
                var opt = el('option', '', { value: s[0] });
                opt.textContent = s[1];
                list.appendChild(opt);
            });
            field.parentNode.appendChild(list);
            field.setAttribute('list', list.id);
        }
        function ask(opts) {
            var App = global.WamaApp;
            return App && App.ask ? App.ask(opts)
                : Promise.resolve({ ok: global.confirm(opts.text), value: '' });
        }
        /** Pose le geste `name` : la vue dit quoi (`offered`), la page le range (`cfg.act`). */
        function act(name) {
            var row = editRow();
            if (!row || busy) return;
            var key = row.track.key, bodies = offer(row)[name];
            var events = row.track.kind === 'events';
            if (!bodies.length) {
                toast(name === 'split' ? 'Placer la tête de lecture à l’intérieur d’un segment pour le scinder'
                      : name === 'add' ? 'Une marque est déjà à cet instant : la choisir pour la changer'
                      : name === 'move' ? 'Choisir UNE marque, puis placer la tête de lecture là où l’amener'
                      : events ? 'Choisir d’abord une marque de la piste (un clic dessus)'
                               : 'Choisir d’abord un segment de la piste', 'warning');
                return;
            }
            var ready = Promise.resolve(true);
            var setting = row.track.setting;
            /** La marque de rang `rank` de la ligne. */
            /** Une valeur dite dans le champ : un nombre ou un texte tels quels, une plage (un objet,
             *  une liste) en JSON — relue de même (`readValue`) ; la porte des réglages juge. */
            function shownValue(v) { return v == null ? '' : (typeof v === 'object' ? JSON.stringify(v) : String(v)); }
            function readValue(text) {
                var t = (text || '').trim();
                if (/^[\[{]/.test(t)) { try { return JSON.parse(t); } catch (e) { return t; } }
                return t;
            }
            function markOf(rank) {
                var found = (row.track.entries || []).filter(function (e) { return e.rank === rank; })[0];
                return found ? found.mark : {};
            }
            if (name === 'label' && setting) {
                // La VALEUR d'une image clé : celle du réglage, que la porte des réglages relit.
                ready = ask({ text: bodies.length > 1 ? 'Valeur des ' + bodies.length + ' images clés choisies'
                                                      : 'Valeur de l’image clé — « ' + row.track.label + ' »',
                              okLabel: 'Poser', danger: false,
                              input: { label: 'Valeur' + (setting.min != null && setting.max != null
                                                         ? ' (' + setting.min + ' à ' + setting.max + ')' : ''),
                                       value: shownValue(markOf(bodies[0].mark).value) } })
                    .then(function (said) {
                        var typed = readValue(said.value);
                        bodies.forEach(function (body) { body.set = { value: typed }; });
                        return said.ok && said.value !== '';
                    });
            } else if (name === 'shape') {
                // La FORME du passage vers l'image clé suivante, parmi celles que dit le serveur.
                var shapes = setting.shapes || [];
                ready = ask({ text: 'Forme du passage vers l’image clé suivante', okLabel: 'Poser', danger: false,
                              input: { label: shapes.map(function (s) { return s[0] + ' — ' + s[1]; }).join(' · '),
                                       value: markOf(bodies[0].mark).shape || 'hold',
                                       attach: function (field) { listShapes(field, shapes); } } })
                    .then(function (said) {
                        var typed = (said.value || '').trim().toLowerCase();
                        var shape = shapes.filter(function (s) {
                            return s[0] === typed || String(s[1]).toLowerCase() === typed;
                        })[0];
                        if (said.ok && !shape) toast('Forme inconnue : « ' + said.value + ' »', 'warning');
                        bodies.forEach(function (body) { body.set = { shape: shape ? shape[0] : '' }; });
                        return said.ok && !!shape;
                    });
            } else if (name === 'delete' && bodies.length > 1) {
                ready = ask({ text: 'Retirer les ' + bodies.length + ' marques choisies ?', okLabel: 'Retirer' })
                    .then(function (said) { return said.ok; });
            } else if (name === 'label') {
                var named = (row.track.entries || []).filter(function (e) { return e.rank === bodies[0].mark; })[0];
                ready = ask({ text: bodies.length > 1 ? 'Nommer les ' + bodies.length + ' segments choisis'
                                                      : 'Nommer le segment', okLabel: 'Nommer', danger: false,
                              input: { label: 'Nom (vide : le retirer)',
                                       value: (named && named.mark.label) || '' } })
                    .then(function (said) {
                        bodies.forEach(function (body) { body.set = { label: said.value || '' }; });
                        return said.ok;
                    });
            }
            ready.then(function (go) {
                if (!go) return null;
                busy = true; syncEdit(); syncCard();
                // Un à un, dans l'ordre ; un refus arrête la suite.
                return bodies.reduce(function (done, body) {
                    return done.then(function (ok) { return ok === false ? false : cfg.act(key, body); });
                }, Promise.resolve(true)).then(function () {
                    busy = false;
                    redrawWindow();                 // la ligne relue
                    // Masquer et nommer gardent les rangs : la sélection reste (ses plages sont
                    // relues, un segment masqué ne se joue plus) ; sinon elle ne désigne plus rien.
                    var keep = (name === 'mask' || name === 'label' || name === 'shape') && chosen.track === key;
                    // Réordonné : la sélection SUIT le segment, à son nouveau rang.
                    var moved = (name === 'earlier' || name === 'later') && chosen.track === key;
                    choose(keep || moved ? key : '', keep ? chosen.ranks : (moved ? [bodies[0].to] : []),
                           keep ? chosen.anchor : (moved ? bodies[0].to : null));
                    redrawWindow();
                });
            }).catch(function () { busy = false; redrawWindow(); });
        }

        /** EXTRAIT des segments de la piste `key` en une card qui ne garde qu'eux (`child` : fille,
         *  sinon unitaire ; `ranks` : les segments choisis, null : les segments ACTIFS) — un geste
         *  comme les autres, par la page (`cfg.act`), qui dit la card née. */
        function extract(key, ranks, child) {
            if (busy) return;
            busy = true; syncEdit(); syncCard();
            var set = ranks ? { child: !!child, ranks: ranks } : { child: !!child, active: true };
            Promise.resolve(cfg.act(key, { gesture: 'extract', mark: ranks ? ranks[0] : null, set: set }))
                .then(function () { busy = false; syncEdit(); syncCard(); },
                      function () { busy = false; syncEdit(); syncCard(); });
        }

        function hoverLane(row, e) {
            var D = fullDur(); if (!D) return;
            var at = laneTime(row.bar, e.clientX), entries = row.track.entries || [];
            var i = entryAt(entries, at.t, D, EVENT_REACH_PX / at.width * viewDur);
            row.bar.title = i < 0 ? '' : titleOf(entries[i].mark, clock);
            row.bar.style.cursor = i < 0 ? '' : 'pointer';
        }

        if (lanesHost) {
            global.WamaGestures.track(lanesHost, {
                touchAction: 'pan-y', threshold: 3,
                start: function (e) {
                    var bar = e.target && e.target.closest ? e.target.closest('.wama-timeline-lane-bar') : null;
                    return bar ? { bar: bar, key: bar.parentNode.getAttribute('data-lane') } : false;
                },
                move: function (e, ctx, d) {
                    viewStart -= (d.mx / (ctx.bar.clientWidth || 300)) * viewDur; clampView(); redrawWindow();
                },
                end: function (e, ctx, info) { if (!info.moved && !info.cancelled) clickLane(ctx.key, ctx.bar, e); },
                pinch: function (p) {
                    var D = fullDur(); if (!D) return;
                    var rect = lanesHost.getBoundingClientRect(), W = rect.width || 300;
                    var at = (p.cx - rect.left) / W, ct = viewStart + at * viewDur;
                    viewDur = Math.max(minView, Math.min(D, viewDur / p.scale));
                    viewStart = ct - at * viewDur - (p.dx / W) * viewDur;
                    redrawWindow();
                },
            });
            // CLIC DROIT sur un segment (2026-12-09, Fabien : « le clic droit sur les segments affiche
            // le menu contextuel de la card et non celui des segments ») : le menu COMMUN
            // (`WamaCardMenu.ouvrir`), sur ce segment — choisi s'il ne l'était pas, comme dans un
            // éditeur —, avec les gestes que la barre offre à sa piste : les mêmes, par le même
            // chemin (`act`). Hors d'un segment, la card garde son menu.
            lanesHost.addEventListener('contextmenu', function (e) {
                var menu = global.WamaCardMenu;
                var bar = e.target && e.target.closest ? e.target.closest('.wama-timeline-lane-bar') : null;
                var key = bar && bar.parentNode.getAttribute('data-lane'), row = key ? laneRows[key] : null;
                var D = fullDur();
                if (!menu || !menu.ouvrir || !row || !D) return;
                var at = laneTime(bar, e.clientX), entries = row.track.entries || [];
                var i = entryAt(entries, at.t, D, EVENT_REACH_PX / at.width * viewDur);
                if (i < 0) return;
                e.preventDefault();
                e.stopPropagation();
                var entry = entries[i], b = boundsOf(entry.mark, D);
                if (!(chosen.track === key && chosen.ranks.indexOf(entry.rank) >= 0)) {
                    if (cfg.act && (row.track.gestures || []).length) aimed = key;
                    choose(key, [entry.rank], entry.rank, false);
                    redrawWindow();
                }
                syncEdit();
                var items = [{ libelle: 'Lire depuis ce segment', icone: 'fas fa-play',
                               agir: function () { axis.playFrom(b[0]); } }];
                var gestures = EDIT_TOOLS.filter(function (t) { return editBtns[t[0]] && !editBtns[t[0]].hidden; })
                    .map(function (t) {
                        // Le titre du BOUTON (la barre le rend propre à la piste : la valeur d'une
                        // image clé, sur un réglage), pas celui de la table.
                        return { libelle: (editBtns[t[0]].title || t[2]).split(' — ')[0], icone: 'fas ' + t[1],
                                 desactive: editBtns[t[0]].disabled, agir: function () { act(t[0]); } };
                    });
                if (gestures.length) items = items.concat([{ separateur: true }], gestures);
                // EXTRAIRE en une card qui ne garde que des segments (`ROUTE §10.7.14 ⑳` — un
                // segment le 2026-12-10, plusieurs le 2026-12-14) : les segments CHOISIS (ce
                // segment, ou la sélection où il est), ou les segments ACTIFS de la piste. Une card
                // FILLE rangée sous la card quand son app la range (`extractChildren`), ou une card
                // UNITAIRE, seule. Le geste ne change pas la piste.
                if (cfg.act && stated(row.track, 'extract')) {
                    var picks = extractable(entries, chosen.track === key ? chosen.ranks : [], D);
                    var active = extractable(entries, null, D);
                    var children = !!(cfg.extractChildren && cfg.extractChildren());
                    var offer = function (label, ranks) {
                        var take = function (child) { return function () { extract(key, ranks, child); }; };
                        return children
                            ? { libelle: label, icone: 'fas fa-up-right-from-square', sous: [
                                { libelle: 'Card fille (sous cette card)', icone: 'fas fa-turn-down', agir: take(true) },
                                { libelle: 'Card unitaire (seule)', icone: 'far fa-square', agir: take(false) }] }
                            : { libelle: label + ' (card unitaire)', icone: 'fas fa-up-right-from-square', agir: take(false) };
                    };
                    var extracts = [];
                    if (picks.length) {
                        extracts.push(offer(picks.length > 1 ? 'Extraire les ' + picks.length + ' segments choisis en card'
                                                             : 'Extraire ce segment en card', picks));
                    }
                    // Les segments actifs, quand ce ne sont pas déjà les segments choisis.
                    if (active.length && active.join() !== picks.join()) {
                        extracts.push(offer('Extraire les ' + active.length + ' segments actifs en card', null));
                    }
                    if (extracts.length) items = items.concat([{ separateur: true }], extracts);
                }
                var name = (row.track.label || key) + ' · ' + clock(b[0]) + (b[1] > b[0] ? ' – ' + clock(b[1]) : '');
                menu.ouvrir(e.clientX, e.clientY, items, name);
            });
            lanesHost.addEventListener('wheel', function (e) {
                // Dans une file de cards la molette fait défiler la page : le zoom demande Ctrl.
                if (o.wheel === 'ctrl' && !e.ctrlKey) return;
                e.preventDefault();
                var rect = lanesHost.getBoundingClientRect();
                setZoom(viewDur * (e.deltaY > 0 ? 1.25 : 0.8),
                        viewStart + ((e.clientX - rect.left) / (rect.width || 300)) * viewDur);
            }, { passive: false });
        }
        /** Prend la FENÊTRE du zoom sur une vue d'ensemble `node` (la ligne complète, la minimap) :
         *  son corps la déplace, ses bords la redimensionnent (`windowGrip`, `draggedWindow`) et le
         *  curseur dit lequel. `opts.jump` : appuyer hors d'elle l'y centre ; `opts.click(temps)` :
         *  un clic sans glisser. */
        var gripping = false;
        function holdWindow(node, opts) {
            function at(e) {
                var rect = node.getBoundingClientRect();
                return Math.max(0, Math.min(1, (e.clientX - rect.left) / (rect.width || 1))) * fullDur();
            }
            function gripOf(e) {
                var reach = global.WamaGestures.isTouch(e) ? HANDLE_PX_TOUCH : HANDLE_PX;
                return windowGrip(at(e), viewStart, viewDur,
                                  reach / (node.getBoundingClientRect().width || 1) * fullDur());
            }
            function drag(e, held) {
                var D = fullDur(); if (!D) return;
                var next = draggedWindow(held, at(e), minView, D);
                viewStart = next.start; viewDur = next.dur;
                redrawWindow();
            }
            global.WamaGestures.track(node, {
                touchAction: 'pan-y', threshold: opts.threshold,
                start: function (e) {
                    clampView();
                    var held = { grip: fullDur() ? gripOf(e) : '', t: at(e), start: viewStart, dur: viewDur };
                    gripping = true;
                    if (opts.jump && !held.grip) drag(e, held);
                    return held;
                },
                move: drag,
                end: function (e, held, info) {
                    gripping = false;
                    if (opts.click && !info.moved && !info.cancelled && fullDur()) opts.click(at(e));
                },
            });
            node.addEventListener('mousemove', function (e) {
                if (gripping) return;
                var grip = fullDur() ? gripOf(e) : '';
                node.style.cursor = grip === 'start' || grip === 'end' ? 'ew-resize'
                    : (grip === 'body' && viewDur < fullDur() - 1e-6 ? 'grab' : 'pointer');
            });
        }
        if (axisLine) holdWindow(axisLine, { threshold: 3, click: function (t) {
            choose('', []);                 // y cliquer LÈVE la sélection (E1)
            axis.seek(t);
        } });

        var lastWindow = '';
        function redrawWindow() {
            clampView(); drawZoom(); renderHeatmap(); drawMini(); updateZoomLabel(); drawLanes();
            // La fenêtre a changé : qui lit une piste par fenêtre le sait (`cfg.windowed`).
            var shown = viewStart + '|' + viewDur;
            if (cfg.windowed && viewDur && shown !== lastWindow) { lastWindow = shown; cfg.windowed(viewStart, viewStart + viewDur); }
        }

        function setZoom(newViewDur, centerT) {
            var D = fullDur(); if (!D) return;
            var c = (centerT != null) ? centerT : axis.time();
            viewDur = Math.max(minView, Math.min(D, newViewDur));
            viewStart = c - viewDur / 2;
            redrawWindow();
        }
        /** Recentre la fenêtre quand la tête de lecture en sort — toute cause confondue (lecture,
         *  segment suivant, saut) : la vue suit le temps, personne ne la pilote. */
        function followWindow(t) {
            if (t < viewStart || t > viewStart + viewDur) { viewStart = t - viewDur / 2; clampView(); return true; }
            return false;
        }

        // ── Gestes sur l'onde et la minimap (`WamaGestures.track` : souris, stylet et doigt) ──
        cv.addEventListener('wheel', function (e) {                // molette = zoom autour du curseur
            e.preventDefault();
            var W = cv.clientWidth || 600;
            setZoom(viewDur * (e.deltaY > 0 ? 1.25 : 0.8), viewStart + (e.offsetX / W) * viewDur);
        }, { passive: false });
        var timeAt = function (clientX) {
            var rect = cv.getBoundingClientRect();
            return viewStart + ((clientX - rect.left) / (cv.clientWidth || 600)) * viewDur;
        };
        global.WamaGestures.track(cv, {
            touchAction: 'pan-y',
            threshold: 2,                                             // un tremblement d'1 px reste un clic
            start: function (e) {
                if (boundaryTool && !retiming) {
                    var reach = global.WamaGestures.isTouch(e) ? HANDLE_PX_TOUCH : HANDLE_PX;
                    var i = handleAt(e.offsetX, cv.clientWidth || 600, reach);
                    if (i > 0) { boundaryDrag = { i: i, t: segs()[i].start_time || 0 }; return { boundary: true }; }
                }
                dragging = true;
                return { boundary: false };
            },
            move: function (e, ctx, d) {
                if (ctx.boundary) {                                   // la borne suit le pointeur,
                    var s = segs(), i = boundaryDrag.i;               // bornée par ses deux voisines
                    var lo = (s[i - 1].start_time || 0) + Seg.MIN_SECTION;
                    var hi = (s[i].end_time || 0) - Seg.MIN_SECTION;
                    boundaryDrag.t = Math.max(lo, Math.min(hi, timeAt(e.clientX)));
                    drawZoom();
                    return;
                }
                viewStart -= (d.mx / (cv.clientWidth || 600)) * viewDur; clampView(); redrawWindow();
            },
            end: function (e, ctx, info) {
                if (ctx.boundary) {
                    var b = boundaryDrag;
                    if (info.cancelled || Math.abs(b.t - (segs()[b.i].start_time || 0)) < 0.001) {
                        boundaryDrag = null; drawZoom(); return;
                    }
                    moveBoundary(b.i, b.t);
                    return;
                }
                dragging = false;
                if (!info.moved && !info.cancelled) {
                    var t = Math.max(0, timeAt(e.clientX));
                    if (boundaryTool) { splitAtTime(t); return; }
                    axis.seek(t);
                    redrawWindow();
                }
            },
            pinch: function (p) {
                var D = fullDur(); if (!D) return;
                var W = cv.clientWidth || 600;
                // Le temps sous les doigts RESTE sous les doigts ; la fenêtre suit les doigts.
                var at = (p.cx - cv.getBoundingClientRect().left) / W;
                var ct = viewStart + at * viewDur;
                viewDur = Math.max(minView, Math.min(D, viewDur / p.scale));
                viewStart = ct - at * viewDur - (p.dx / W) * viewDur;
                redrawWindow();
            },
        });
        cv.addEventListener('mousemove', function (e) {           // survol : poignée ou ciseaux
            if (!boundaryTool || boundaryDrag || dragging) return;
            hoverHandle = handleAt(e.offsetX, cv.clientWidth || 600);
            hoverT = timeAt(e.clientX);
            cv.style.cursor = hoverHandle > 0 ? 'ew-resize' : 'crosshair';
            drawZoom();
        });
        cv.addEventListener('mouseleave', function () {
            if (!boundaryTool || boundaryDrag) return;
            hoverT = null; hoverHandle = -1; drawZoom();
        });
        // Appuyer place la fenêtre, glisser la promène ou tire son bord.
        if (mini) holdWindow(mini, { threshold: 0, jump: true });

        // ── Clavier PROPRE à la vue : C (Bornes), Échap — par le clavier commun (`WamaKeys`) ─────
        // Une brique prioritaire de la page. Jamais pendant une saisie ; Échap déjà traité (sortir
        // d'une saisie) ne sort pas en plus de l'outil — une touche, un geste : la règle du module.
        if (toolBtn) global.WamaKeys.register({ owner: 'media_timeline', scope: 'page', handle: function (e) {
            if (e.key === 'Escape') {
                if (!boundaryTool) return false;
                setBoundaryTool(false);
                return true;
            }
            // L'ACTION de la frappe, lue à la table de la vue (`WamaKeys.action`, 2026-11-12) —
            // surchargeable par son nom ; Échap, lui, ne se redonne pas.
            if (global.WamaKeys.action(e, 'media_timeline', TIMELINE_KEYS) !== 'boundaries') return false;
            setBoundaryTool(!boundaryTool);
            return true;
        } });
        // ── L'HISTORIQUE de la card au clavier (2026-12-09) — quand la vue a la main : Ctrl+Z / Ctrl+Y
        // défont et rétablissent le dernier geste de la card, Alt+Z / Alt+Y celui de la piste que la
        // barre sert. Une vue partie avec sa face se désinscrit à la première frappe.
        // La main est dans la vue quand elle est dans son HÔTE — ou dans l'étendue que la page lui
        // dit (`cfg.keyRoot`, élément ou fonction) quand elle range la barre d'outils hors de l'hôte
        // (la zone temporelle) : un clic sur « Masquer » ne doit pas faire perdre Ctrl+Z.
        if (cfg.step && lanesHost) {
            var offHistoryKeys = global.WamaKeys.register({ owner: 'media_timeline', scope: 'brick',
                                                            root: cfg.keyRoot || host,
                                                            handle: function (e) {
                if (host.isConnected === false) { offHistoryKeys(); return false; }
                var said = global.WamaKeys.action(e, 'media_timeline', TIMELINE_KEYS);
                var redo = said === 'card_redo' || said === 'lane_redo';
                if (said === 'card_undo' || said === 'card_redo') { stepHistory('', redo ? 'redo' : 'undo'); return true; }
                if (said !== 'lane_undo' && said !== 'lane_redo') return false;
                var row = editRow();
                if (!row || !row.track.history) return false;
                stepHistory(row.track.key, redo ? 'redo' : 'undo');
                return true;
            } });
        }
        // ── COPIER / COLLER au clavier (2026-12-13) — quand la vue a la main : Ctrl+C / Ctrl+V les
        // automations de la card, Alt+C / Alt+V celle de la piste en main ; Maj colle à la tête de
        // lecture. Un texte SÉLECTIONNÉ dans la page se copie comme un texte : la vue laisse Ctrl+C.
        if (cfg.copy && Clip && lanesHost) {
            var offClipKeys = global.WamaKeys.register({ owner: 'media_timeline', scope: 'brick',
                                                         root: cfg.keyRoot || host,
                                                         handle: function (e) {
                if (host.isConnected === false) { offClipKeys(); return false; }
                var said = global.WamaKeys.action(e, 'media_timeline', TIMELINE_KEYS) || '';
                var lane = said.indexOf('lane_') === 0, verb = said.replace(/^(lane|card)_/, '');
                if (!lane && said.indexOf('card_') !== 0) return false;
                // Sans automation à copier ou à coller ici, la touche reste à qui d'autre la prend
                // (un texte sélectionné se copie, une page colle ailleurs).
                if (verb === 'copy') {
                    var picked = global.getSelection ? String(global.getSelection() || '') : '';
                    var copied = lane ? [clipRow(false)].filter(Boolean) : clipLanes(true);
                    if (picked || !copied.length) return false;
                    copyLanes(copied);
                    return true;
                }
                if (verb !== 'paste' && verb !== 'paste_head') return false;
                var pasted = lane ? [clipRow(true)].filter(Boolean) : clipLanes(false);
                if (!pasted.some(function (row) { return clipboardHas(row.track); })) return false;
                pasteOn(pasted, verb === 'paste_head', !lane);
                return true;
            } });
        }
        // Une vue montée sous une face d'aperçu part avec elle : elle n'écoute plus la fenêtre.
        var onResize = function () {
            if (host.isConnected === false) { global.removeEventListener('resize', onResize); return; }
            redrawWindow();
        };
        global.addEventListener('resize', onResize);

        // ── L'abonnement à l'axe ────────────────────────────────────────────────────────────
        /** La sélection de l'axe a changé — ici ou AILLEURS (une mesure retirée sur la partition, la
         *  ligne complète qui la lève) : chaque ligne ne garde comme choisis que les segments que
         *  l'axe couvre encore, sinon un Ctrl+clic suivant les remettrait dans la boucle (relevé par
         *  la revérification du 2026-12-07). Ce qui n'a pas de plage sur l'axe — un segment MASQUÉ,
         *  une IMAGE CLÉ (un instant) — reste choisi quand la sélection vient de cette vue
         *  (`choose`) : sans quoi aucun geste ne s'offrait sur eux, ni lever un masque ni retoucher
         *  une image clé (vu au navigateur le 2026-12-09) ; une sélection levée ailleurs les lâche. */
        function keepCovered() {
            var held = function (key, ranks) {
                return (ranks || []).filter(function (r) {
                    var spans = rowRanges(key, [r]);
                    if (!spans.length) return choosing;
                    return spans.every(function (s) { return axis.covers(s); });
                });
            };
            Object.keys(others).forEach(function (k) {
                others[k].ranks = held(k, others[k].ranks);
                if (!others[k].ranks.length) delete others[k];
            });
            if (chosen.track) {
                var ranks = held(chosen.track, chosen.ranks);
                if (ranks.length !== chosen.ranks.length) chosen = { track: ranks.length ? chosen.track : '',
                                                                      ranks: ranks, anchor: chosen.anchor };
            }
        }
        if (axis) axis.subscribe(function (st) {
            if (st.reason === 'selection' && axis.covers) keepCovered();
            if (st.duration && !viewDur) viewDur = Math.min(st.duration, openView);
            // « Aller à » un temps nommé (`goto`) : la fenêtre le montre au centre.
            if (st.reason === 'goto') { viewStart = st.time - viewDur / 2; clampView(); }
            // Une fenêtre qu'on tient ne s'échappe pas sous la main parce que la lecture en sort.
            if ((!gripping && followWindow(st.time)) || st.reason !== 'tick') redrawWindow();
            else { drawZoom(); moveHeads(); }
        });

        var help = 'Ligne de temps : clic = y aller, glisser = défiler, molette = zoom' +
                   (toolBtn ? ' · outil Bornes : glisser une borne, cliquer pour couper ou créer dans un blanc' : '') +
                   (lanesHost ? ' · pistes : clic = choisir un segment et s’y placer, sa case ou Ctrl+clic = '
                                + 'en choisir plusieurs, Maj+clic = une plage ; la boucle joue les segments choisis' : '') +
                   (axisLine || mini ? ' · vue d’ensemble : glisser la fenêtre la déplace, tirer un de ses bords la redimensionne' : '') +
                   (Object.keys(clipBtns).length ? ' · automations : copier (Ctrl+C la card, Alt+C la piste — la plage '
                                                   + 'choisie, sinon tout), coller (Ctrl+V, Alt+V — Maj : à la tête de lecture)' : '');

        return {
            load: load,
            redraw: redrawWindow,
            /** Coupe à `t` (les ciseaux de l'outil Bornes). */
            splitAtTime: splitAtTime,
            tools: tools.childNodes.length ? tools : null,
            help: help,
            /** La sélection de la vue : `{track, ranks}` (la ligne et les rangs choisis). */
            chosen: function () { return { track: chosen.track, ranks: chosen.ranks.slice() }; },
        };
    }

    global.WamaTimeline = {
        mount: mount,
        // Les icônes de l'HISTORIQUE, déclarées ici une fois, et le pas de « plusieurs » : la brique
        // « Historique » (`card_history`) les reprend (2026-12-10, 2026-12-21).
        HISTORY_ICONS: HISTORY_ICONS, STEP_MANY: STEP_MANY, historySteps: historySteps,
        // Le calcul des pistes, sans page (`tests_surfaces`) :
        colorOf: colorOf, boundsOf: boundsOf, placeOf: placeOf, entryAt: entryAt, picked: picked,
        windowGrip: windowGrip, draggedWindow: draggedWindow,
        rangesOf: rangesOf, extractable: extractable, titleOf: titleOf, captionOf: captionOf, onCheck: onCheck, offered: offered,
        stated: stated, KEY_GAP: KEY_GAP, valueRange: valueRange, heightOf: heightOf, curveOf: curveOf, EDIT_TOOLS: EDIT_TOOLS,
        clipKindOf: clipKindOf, selectionHull: selectionHull, copiedSaid: copiedSaid, pastePlan: pastePlan,
        CATEGORY_COLORS: CATEGORY_COLORS, SEVERITY_COLORS: SEVERITY_COLORS,
    };
})(window);
