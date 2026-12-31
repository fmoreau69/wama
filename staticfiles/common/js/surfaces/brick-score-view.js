/**
 * Brique `score_view` — une partition ABC gravée, ABONNÉE à l'axe partagé (2026-10-15, 3ᵉ
 * surface : la partition du composer ; déclaration : `common/surfaces.py`).
 *
 * Universelle : elle lit la valeur éditée de la surface quand c'est un texte ABC (le contenu d'un
 * champ fichier, `surfaces.text_value`) et la réécrit telle quelle. La gravure est celle d'abcjs
 * (vendorisé, `tools/update_vendors.sh`) ; les règles sans DOM sont dans `wama-score.js`.
 *
 * Ce qu'elle fait :
 *   • les notes JOUÉES se colorent, voix par voix (`WamaScore.playingAt`), à chaque battement de
 *     l'axe — elle ne lit jamais un lecteur : elle observe le temps (`WAMA_DATA_WORLD §5bis`) ;
 *   • elle défile pour garder la note jouée visible ;
 *   • un clic sur une note y amène la lecture (`axis.seek`) ;
 *   • glisser une note vers le haut ou le bas la transpose d'un degré par cran (le glisser
 *     d'abcjs) : UN geste d'édition, `ctx.edit` — Ctrl+Z l'annule.
 *
 * CALÉE SUR L'AUDIO PAR SES REPÈRES (2026-11-15, mesuré sur les cards de Fabien : le calage DEVINÉ
 * du 16/10 se trompait de 6 à 16 s dès qu'une piste séparée commençait par une longue intro) : la
 * partition porte l'instant d'audio de chacune de ses mesures, noté par le moteur qui l'a écrite
 * (`WamaScore.syncOf`, `common/utils/score_timing.py`) — la note colorée est celle qu'on entend, de
 * la première à la dernière. Une partition FOURNIE n'en a pas : sa première et sa dernière note se
 * calent sur la première et la dernière attaque de l'audio (`options.media`, le rôle lu ; servies
 * par `data/?only=rhythm`, `common/utils/audio_rhythm.py`). Décocher « Calée… » : le tempo écrit.
 * La LECTURE MIDI suit les mêmes repères (`WamaMidiPlayer.render`) : passer de l'audio au MIDI ne
 * déplace rien.
 *
 * LECTURE SEULE (2026-10-16, la partition complète du composer) : `options.role` montre un rôle LU
 * en texte (`Surface.texts`) au lieu de la valeur éditée — même gravure, même axe, mêmes notes
 * colorées, aucun geste d'édition ; `options.empty` dit pourquoi il n'y a encore rien.
 *
 * PLUSIEURS PARTITIONS, UNE SEULE VUE (2026-10-22, demande de Fabien : « une seule UI, qui affiche
 * soit la partition réduite, soit la partition complète ») : `options.versions` = `[{label, role?,
 * empty?}]` — la valeur éditée (sans `role`) et des rôles lus en texte. Un choix « Partition » dans
 * la poignée passe de l'une à l'autre, sur la même largeur, le même axe ; une version lue (`role`)
 * se montre en lecture seule. Le geste de la version écoutée du transport (`ctx.sources()`), pour
 * une partition. Une version qui nomme un `field` (un `also_edits` de la surface) se CORRIGE comme
 * la principale : choisie, elle devient la valeur éditée (`ctx.retarget`).
 *
 * ORIGINE ET FORME (2026-11-19, décision de Fabien du 18/11 : « une brique partition générique […]
 * choisir l'origine de la partition », deux briques gardées pour comparer) : des versions qui
 * déclarent `origin` et `form` donnent deux choix, « Origine » puis « Forme » (règles pures
 * `VERSIONS`, exposées sur la déclaration de la brique). Les deux vues d'une page partagent sa valeur
 * éditée : une version qui ÉDITE un champ se corrige quand la page l'édite et se LIT sinon
 * (`data/?field=`) ; la choisir le reprend (`ctx.retarget`), l'autre vue passe alors en lecture.
 *
 * LE CLAVIER (2026-10-22, demande de Fabien : « hauteur et rythme, l'essentiel de l'édition ») : un
 * clic CHOISIT une note (et y amène la lecture) ; puis ↑ ↓ la montent ou la descendent d'un degré,
 * ← → la décalent d'un pas dans le temps, + − l'allongent ou la raccourcissent d'un pas — la
 * mesure garde sa durée (`WamaScore.retime`), Échap la quitte. Chaque touche est UN geste
 * (`ctx.edit`, Ctrl+Z l'annule). Le PAS est automatique (la plus petite durée écrite de la
 * mesure) tant qu'on n'en FORCE pas un — choix « Pas », ou les chiffres 2 à 7 comme MuseScore
 * (5 = noire), 0 = automatique ; gardé par le navigateur du lecteur.
 *
 * LES PAROLES (2026-11-08) : `options.lyrics` nomme un rôle lu — les paroles horodatées que
 * l'écoute a rangées — posées sous les notes de la voix chantée (`WamaScore.withLyrics`), sur la
 * réduite, la complète et la piste de chant. Le texte ÉDITÉ n'en porte pas : les positions d'abcjs
 * (texte gravé) sont ramenées à lui (`sourceAt` / `shownAt`) ; l'export prend la partition gravée.
 *
 * SUR UNE LIGNE (2026-12-05, demande de Fabien : deux partitions « l'une au-dessus de l'autre, qui
 * défilent en continu dans la largeur », utile aussi au Prompteur, au Teacher et au Composer —
 * `WAMA_VISION_COMPLET §6.4`, `§6.6`) : un interrupteur de la poignée (deux états, pas un menu) grave
 * toute la partition sur une seule portée (`WamaScorePlayer.engrave`, `line`) ; un trait marque la
 * tête de lecture, que la partition garde au tiers de la largeur en glissant sous elle
 * (`WamaFollow.along`). Tout le reste est inchangé : notes colorées, clic, édition, calage, export.
 * `options.line` : la disposition que l'emplacement choisit (la comparaison de deux versions), sinon
 * le dernier choix du lecteur.
 *
 * CALÉE MESURE PAR MESURE (même soir, Fabien : « synchroniser les partitions ensemble […] l'appliquer
 * aussi aux différents audios comparables » — `ROUTE §10.7`) : calée sur ce qu'on entend par ses
 * repères ou ses attaques, la vue pose ses temps comme ENTENDUS sur l'axe, chaque mesure avec son
 * rang ; une vue que rien ne cale sur ce qu'on entend pose sa mesure n où tombe la n-ième de cette
 * grille (`axis.measures`, `WamaScore.timingFor` : `peer`). Changer de lecture (« Écouter ») garde
 * la place musicale : la mesure qu'on entendait (relevée par `setSource` avant le changement), où
 * la remet la vue calée sur ses REPÈRES après lui (`rankAt`, `writtenAtRank`) ; sa grille, une vue
 * calée sur une autre la retire — le métronome bat celle qu'on entend.
 *
 * EXPORTER (même jour) : la partition MONTRÉE, telle qu'elle est à l'écran (modifications non
 * enregistrées comprises), en ABC, en MIDI (abcjs, `synth.getMidiFile`) — le format que lisent
 * MuseScore, Guitar Pro et les séquenceurs — ou en PDF (la gravure imprimée, « Enregistrer en
 * PDF » du navigateur).
 */
(function (global) {
    'use strict';

    var RENDER_DELAY_MS = 250;
    /** Le PAS des gestes rythmiques (2026-10-22, Fabien : « forcer une rythmique précise ») : le
     *  dénominateur de la figure (4 = la noire) ; '' = automatique, le défaut. */
    var STEPS = [['', 'Pas : auto'], ['1', 'Pas : ronde'], ['2', 'Pas : blanche'], ['4', 'Pas : noire'],
                 ['8', 'Pas : croche'], ['16', 'Pas : double croche'], ['32', 'Pas : triple croche']];
    /** Les touches PAR DÉFAUT de la partition, `{touche: action}` — celles que la brique déclare au
     *  registre (`surfaces.py`, `score_view.shortcuts`, tenues égales par `BrickShortcutsTest`) ;
     *  le clavier commun rend l'ACTION d'une frappe (`WamaKeys.action`, 2026-11-13), qu'une
     *  surcharge peut redonner à d'autres touches. Une touche se dit par sa POSITION ; le
     *  caractère seulement pour `+`, `-` et les chiffres (règle du clavier commun) : les chiffres
     *  suivent la convention de MuseScore (vers qui on exporte), le chiffre monte avec la durée,
     *  0 rend l'automatique ; `Equal` est la touche du `=` (le + sans Maj d'un clavier français).
     *  Échap ne se nomme pas (il ne se redonne pas) : il se lit à part. */
    var SCORE_KEYS = {
        'ArrowUp': 'note_up', 'ArrowDown': 'note_down',
        'ArrowLeft': 'note_earlier', 'ArrowRight': 'note_later',
        '+': 'note_longer', 'Equal': 'note_longer', '-': 'note_shorter',
        '2': 'step_32', '3': 'step_16', '4': 'step_8', '5': 'step_4', '6': 'step_2', '7': 'step_1',
        '0': 'step_auto', 'Alt+KeyL': 'toggle_follow',
    };
    /** Action → geste rythmique (`WamaScore.retime`) et action → pas (dénominateur, '' = auto). */
    var RETIME_ACTIONS = { note_earlier: 'left', note_later: 'right', note_longer: 'longer',
                           note_shorter: 'shorter' };
    var STEP_ACTIONS = { step_32: '32', step_16: '16', step_8: '8', step_4: '4', step_2: '2',
                         step_1: '1', step_auto: '' };
    var STEP_STORE = 'wama.score.step';           // un confort du lecteur : son dernier pas
    var LINE_STORE = 'wama.score.line';           // … et sa dernière disposition (sur une ligne)

    function readFlag(key) {
        try { return localStorage.getItem(key) === '1'; } catch (e) { return false; }
    }
    function writeFlag(key, on) { try { localStorage.setItem(key, on ? '1' : '0'); } catch (e) { /* sans stockage */ } }

    function readStep() {
        var v = '';
        try { v = localStorage.getItem(STEP_STORE) || ''; } catch (e) { v = ''; }
        return STEPS.some(function (s) { return s[0] === v; }) ? v : '';
    }
    function writeStep(v) { try { localStorage.setItem(STEP_STORE, v); } catch (e) { /* sans stockage */ } }

    /** Télécharge `data` sous `name` — un lien jetable, sans aller-retour serveur. */
    function download(data, type, name) {
        var url = URL.createObjectURL(new Blob([data], { type: type }));
        var a = document.createElement('a');
        a.href = url;
        a.download = name;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
    }

    /** Les VERSIONS d'une vue, règles pures (2026-11-19, décision de Fabien du 18/11 : « une brique
     *  partition générique […] choisir l'origine de la partition », deux briques gardées pour
     *  comparer). Une version `{origin, form?, edits?, role?, same_as?, follows?, lyrics?, empty?}` :
     *  `edits` ('' = le champ principal, ou un `also_edits`) se CORRIGE quand la page l'édite et se
     *  LIT sinon ; `role` : lue en texte ; `same_as` : cachée quand elle EST la principale. L'ancienne
     *  forme `{label, role?, field?}` reste lue : sans `role`, elle édite `field` ('' = principal). */
    var VERSIONS = {
        normalize: function (list) {
            return (list || []).map(function (v) {
                var copy = {};
                Object.keys(v).forEach(function (k) { copy[k] = v[k]; });
                copy.edits = Object.prototype.hasOwnProperty.call(v, 'edits') ? v.edits
                    : (v.role ? null : (v.field || ''));
                return copy;
            });
        },
        /** Celles qu'on OFFRE, le champ principal connu (`main` : '' = aucun, null = inconnu) : pas
         *  de « principale » sans partition principale, pas deux fois la même. */
        offered: function (list, main) {
            if (main == null) return list.slice();
            return list.filter(function (v) {
                if (v.origin && v.edits === '' && !main) return false;
                return !(v.same_as && v.same_as === main);
            });
        },
        /** Le libellé d'une version : son origine (et ce qu'est la principale), sa forme. */
        label: function (v, kinds, main) {
            if (!v.origin) return v.label || '';
            var kind = (v.edits === '' && kinds && main) ? (kinds[main] || '') : '';
            return v.origin + (kind ? ' (' + kind + ')' : '') + (v.form ? ' · ' + v.form : '');
        },
        origins: function (list) {
            var seen = [];
            list.forEach(function (v) { if (v.origin && seen.indexOf(v.origin) < 0) seen.push(v.origin); });
            return seen;
        },
        /** L'index à montrer en passant à `origin` : la même forme si elle y est, sinon sa première. */
        switchTo: function (list, origin, form) {
            var same = list.findIndex(function (v) { return v.origin === origin && (v.form || '') === (form || ''); });
            return same >= 0 ? same : list.findIndex(function (v) { return v.origin === origin; });
        },
        /** La version montrée D'ABORD : l'origine que l'emplacement demande, sinon celle que la page
         *  édite (`target`, 2026-11-13 : le serveur ouvre sur un `also_edits` rempli). */
        first: function (list, origin, target) {
            var i = origin ? list.findIndex(function (v) { return v.origin === origin; }) : -1;
            if (i < 0) i = list.findIndex(function (v) { return v.edits === (target || ''); });
            return Math.max(0, i);
        },
    };

    function mount(body, ctx, options) {
        options = options || {};
        var ABCJS = global.ABCJS, Score = global.WamaScore, Axis = global.WamaAxis;
        var App = global.WamaApp || {};
        var axis = ctx.axis();
        body.classList.add('wama-brick-score');
        var paper = document.createElement('div');
        paper.className = 'wama-score-paper';
        body.appendChild(paper);

        var tools = document.createElement('span');
        tools.className = 'wama-brick-tools';
        var warn = document.createElement('span');
        warn.className = 'badge text-bg-warning d-none';
        var syncLabel = document.createElement('label');
        syncLabel.className = 'wama-score-fit';
        var sync = document.createElement('input');
        sync.type = 'checkbox';
        sync.checked = true;
        sync.disabled = true;
        var syncText = document.createElement('span');
        syncText.textContent = ' Temps joués : calcul…';
        syncLabel.appendChild(sync);
        syncLabel.appendChild(syncText);
        tools.appendChild(warn);
        tools.appendChild(syncLabel);
        // SUIVRE LA LECTURE (2026-11-12, #1516, demande de Fabien) : le verrou de la liste des
        // segments, brique commune (`WamaFollow`). La partition suit la note jouée pendant la
        // lecture — sauf quand une note est CHOISIE pour l'éditer, à moins que le verrou soit mis.
        var follow = global.WamaFollow.lock('wama.score.follow', {
            on: 'Suivi de lecture ACTIVÉ — la partition suit la note jouée, même en édition (Alt+L)',
            off: 'Suivre la lecture, même avec une note choisie (Alt+L)' });
        follow.button.dataset.score = 'follow';
        // SUR UNE LIGNE (2026-12-05) : la vue grave sa partition sur une seule portée qui défile
        // dans la largeur, la tête de lecture au tiers. Un interrupteur, deux états : l'emplacement
        // en choisit un (`options.line`), sinon le dernier choix du lecteur (son navigateur).
        var line = options.line != null ? !!options.line : readFlag(LINE_STORE);
        var lineButton = document.createElement('button');
        lineButton.type = 'button';
        lineButton.className = 'btn btn-sm py-0';
        lineButton.dataset.score = 'line';
        lineButton.innerHTML = '<i class="fas fa-arrows-left-right" aria-hidden="true"></i>';
        function paintLineButton() {
            lineButton.classList.toggle('btn-info', line);
            lineButton.classList.toggle('btn-outline-emphasis', !line);
            lineButton.setAttribute('aria-pressed', line ? 'true' : 'false');
            lineButton.title = line ? 'Sur une ligne : la partition défile dans la largeur — clic : en pages'
                                    : 'En pages — clic : sur une ligne, la partition défile dans la largeur';
        }
        paintLineButton();
        lineButton.addEventListener('click', function () {
            line = !line;
            writeFlag(LINE_STORE, line);
            paintLineButton();
            rendered = null;
            render();
        });
        // Sur une ligne, le suivi est horizontal (`placeCursor`) : jamais le défilement vertical.
        var lights = global.WamaScorePlayer.lighter(body, function () {
            return !line && (follow.locked() || !selection);
        });
        tools.appendChild(lineButton);
        tools.appendChild(follow.button);
        // Les outils vivent dans la poignée de la brique : un clic ne doit pas la déplacer.
        tools.addEventListener('mousedown', function (e) { e.stopPropagation(); });

        var timings = [], tl = null, rendered = null, pending = null, tune = null;
        /** Sur une ligne : le chemin de la lecture (temps écrit → abscisse gravée, `timeMap`) et
         *  le trait de la tête de lecture. */
        var path = null, cursor = null;
        /** `grid` : les attaques de l'audio ÉCOUTÉ (null : demandées, false : aucune), celui de la
         *  version `gridKey` ('' = le champ du rôle), gardées par version (`grids`) ; `span` : la 1re
         *  et la dernière note écrites (ms) ; `timing` : le temps calé (`WamaScore.timeMap`), ou null. */
        var grid = null, gridKey = null, grids = {}, span = null, timing = null, timingPairs = null, midiPairs = null;
        var timingHow = '';
        /** Les mesures d'une autre vue sur lesquelles celle-ci s'est calée (`axis.measures`), telles
         *  qu'elle les a vues : une grille de l'axe qui bouge ne la recale que si ELLES ont changé. */
        var peerSeen = '';
        function peerKey(peer) {
            return peer ? peer.from + ':' + peer.times.join(',') + ':' + (peer.bars || []).join(',') : '';
        }
        /** La clé sous laquelle CETTE vue pose ses temps sur l'axe : deux partitions comparées sur un
         *  même axe gardent chacune la sienne (`axis.setBeats`). */
        var beatsOwner = 'score_view:' + Math.random().toString(36).slice(2);
        /** Les lectures MIDI proposées (`WamaMidiPlayer.choices`), null tant qu'elles ne sont pas
         *  posées — `render` passe avant leur mise en place, en fin de brique. */
        var midiChoices = null;
        var main = ctx.main ? ctx.main() : null;
        var versions = VERSIONS.offered(VERSIONS.normalize(
            (options.versions && options.versions.length) ? options.versions
                : [{ role: options.role || '', empty: options.empty }]), main);
        if (!versions.length) versions = [{ edits: null, role: '', empty: options.empty }];
        var chosen = VERSIONS.first(versions, options.origin, ctx.target ? ctx.target() : '');
        /** La note CHOISIE (`[start, end)` dans le texte) : ce que le clavier modifie. */
        var selection = null;

        function current() { return versions[chosen]; }
        function labelOf(v) { return VERSIONS.label(v, options.kinds, main); }
        /** Lue seulement : une version qui n'édite rien, ou qui édite un AUTRE champ que celui de la
         *  page — l'autre vue a pu le prendre (`ctx.retarget`) ; la choisir le reprend. */
        function readOnly() {
            var v = current();
            return v.edits == null || v.edits !== (ctx.target ? ctx.target() : '');
        }
        function editable() { return !readOnly() && !!ctx.canEdit && !!text().trim(); }

        /** Un champ édité par la page, LU sans le prendre : sa valeur servie par `data/?field=`, la
         *  lecture de `ctx.retarget` (le fichier fourni ouvert par sa vue ABC compris). */
        var peeks = {};
        function peeked(field) {
            if (Object.prototype.hasOwnProperty.call(peeks, field)) return peeks[field] || '';
            peeks[field] = null;
            var url = (ctx.config || {}).data_url;
            if (!url) return '';
            fetch(url + (field ? '?field=' + encodeURIComponent(field) : ''), { credentials: 'same-origin' })
                .then(App.jsonOrExplain)
                .then(function (d) { peeks[field] = (d && typeof d.value === 'string') ? d.value : ''; })
                .catch(function () { peeks[field] = ''; })
                .then(function () { rendered = null; schedule(); });
            return '';
        }

        /** La partition ENTIÈRE de la version montrée. */
        function wholeText() {
            if (!readOnly()) {
                var value = ctx.value();
                return typeof value === 'string' ? value : '';
            }
            var v = current();
            if (v.role) return String((ctx.reads() || {})[v.role] || '');
            return v.edits != null ? peeked(v.edits) : '';
        }
        /** La PISTE montrée (`null` = toutes, 2026-11-07) : ce que la vue grave, exporte, imprime. */
        var track = null;
        function text() {
            var whole = wholeText();
            return track ? Score.trackOnly(whole, track.ids) : whole;
        }
        /** Les PAROLES horodatées de CE côté (`options.lyrics`, un rôle lu : le JSON que l'écoute a
         *  rangé, 2026-11-08), ou null. Posées sous les notes de la voix chantée à la gravure
         *  (`WamaScore.withLyrics`) — le texte édité, lui, n'en porte pas : `inserts` ramène une
         *  position gravée à sa place dans le texte édité, et l'inverse. */
        var inserts = [], shown = '';
        function lyricsRole() { return current().lyrics || options.lyrics || ''; }
        function lyricsData() {
            var raw = lyricsRole() ? (ctx.reads() || {})[lyricsRole()] : '';
            if (!raw) return null;
            try { return typeof raw === 'string' ? JSON.parse(raw) : raw; } catch (e) { return null; }
        }
        function toSource(pos) { return Score.sourceAt(inserts, pos); }
        function toShown(pos) { return pos < 0 ? pos : Score.shownAt(inserts, pos); }
        /** Un geste d'édition : sur une seule piste, il est fait sur elle puis RAPPORTÉ dans la
         *  partition entière (`WamaScore.mergeTrack`) — un seul geste, Ctrl+Z l'annule. */
        function edit(fn) {
            ctx.edit(function (v) {
                if (!track) return fn(v);
                return Score.mergeTrack(v, track.ids, fn(Score.trackOnly(v, track.ids)));
            });
        }

        // ── Ce que la vue montre : « Origine » puis « Forme » quand les versions les déclarent
        // (2026-11-19), sinon un seul choix « Partition » (2026-10-22). ─────────────────────────
        var picks = [];
        function newPick(label, title) {
            var select = document.createElement('select');
            select.className = 'form-select form-select-sm py-0 w-auto';
            select.title = title;
            select.setAttribute('aria-label', label);
            select.dataset.score = label === 'Origine' ? 'origin' : (label === 'Forme' ? 'form' : 'version');
            tools.insertBefore(select, warn);
            picks.push(select);
            return select;
        }
        function fill(select, entries) {
            select.innerHTML = '';
            entries.forEach(function (e) {
                var option = document.createElement('option');
                option.value = e[0];
                option.textContent = e[1];
                if (e[2]) option.title = e[2];
                select.appendChild(option);
            });
        }
        /** Montre la version `next` : une version qui ÉDITE devient la valeur de la page — ce qui
         *  est en cours s'enregistre d'abord (`ctx.retarget`) ; une version lue n'y touche pas. */
        function choose(next) {
            var version = versions[next];
            if (!version) { syncPicks(); return; }
            var ready = (version.edits == null || !ctx.retarget
                         || version.edits === (ctx.target ? ctx.target() : ''))
                ? Promise.resolve(true) : ctx.retarget(version.edits);
            picks.forEach(function (p) { p.disabled = true; });
            ready.then(function (ok) {
                picks.forEach(function (p) { p.disabled = false; });
                if (ok) {
                    chosen = next;
                    selection = null;
                    rendered = null;
                    render();
                }
                syncPicks();
            });
        }
        var originPick = null, formPick = null, versionPick = null;
        var origins = VERSIONS.origins(versions);
        if (origins.length) {
            originPick = newPick('Origine', 'Origine : d’où vient la partition montrée');
            formPick = newPick('Forme', 'Forme : réduite (mélodie et accords) ou complète (toutes les parties)');
            fill(originPick, origins.map(function (o) {
                var of = versions.filter(function (w) { return w.origin === o; });
                // Une seule forme pour cette origine : elle se dit dans l'origine, le choix « Forme »
                // est caché.
                var shown = of.length === 1 ? of[0] : { origin: o, edits: of[0].edits };
                return [o, labelOf(shown), of[0].help || ''];
            }));
            originPick.addEventListener('change', function () {
                choose(VERSIONS.switchTo(versions, originPick.value, current().form));
            });
            formPick.addEventListener('change', function () {
                choose(VERSIONS.switchTo(versions, current().origin, formPick.value));
            });
        } else if (versions.length > 1) {
            versionPick = newPick('Partition', 'Partition : celle que la vue montre');
            fill(versionPick, versions.map(function (v, i) { return [String(i), v.label || ('Partition ' + (i + 1))]; }));
            versionPick.addEventListener('change', function () { choose(Number(versionPick.value) || 0); });
        }
        /** Les choix suivent la version montrée — et la FORME, les formes de son origine. */
        function syncPicks() {
            var v = current();
            if (versionPick) versionPick.value = String(chosen);
            if (!originPick) return;
            originPick.value = v.origin || '';
            var forms = versions.filter(function (w) { return w.origin === v.origin && w.form; });
            fill(formPick, forms.map(function (w) { return [w.form, w.form]; }));
            formPick.value = v.form || '';
            formPick.classList.toggle('d-none', forms.length < 2);
        }
        syncPicks();

        // ── La PISTE montrée (2026-11-07, demande de Fabien : « sélectionner les pistes
        // individuelles pour afficher la partition d'un seul instrument à la fois et pouvoir
        // l'enregistrer, l'exporter ») : « Toutes » par défaut ; une piste choisie se grave seule,
        // s'édite (ses gestes rapportés dans la partition entière), s'exporte et s'imprime seule.
        // Le choix n'apparaît qu'à deux pistes ou plus, et suit la version montrée. ──────────
        var trackPick = document.createElement('select');
        trackPick.className = 'form-select form-select-sm py-0 w-auto d-none';
        trackPick.title = 'Piste : un seul instrument, ou toute la partition';
        trackPick.setAttribute('aria-label', 'Piste');
        var trackList = [], trackListKey = null;
        function syncTracks() {
            var list = Score.tracksOf(wholeText());
            var key = list.map(function (t) { return t.key + '=' + t.label; }).join('|');
            if (key === trackListKey) return;
            trackListKey = key;
            trackList = list;
            trackPick.innerHTML = '';
            var all = document.createElement('option');
            all.value = '';
            all.textContent = 'Toutes les pistes';
            trackPick.appendChild(all);
            list.forEach(function (t) {
                var option = document.createElement('option');
                option.value = t.key;
                option.textContent = t.label;
                trackPick.appendChild(option);
            });
            if (track && !list.some(function (t) { return t.key === track.key; })) track = null;
            trackPick.value = track ? track.key : '';
            trackPick.classList.toggle('d-none', list.length < 2);
        }
        trackPick.addEventListener('change', function () {
            track = trackList.filter(function (t) { return t.key === trackPick.value; })[0] || null;
            selection = null;
            rendered = null;
            render();
        });
        tools.insertBefore(trackPick, warn);

        // ── Le pas des gestes rythmiques ────────────────────────────────────────────────────
        var step = readStep();
        var stepPick = document.createElement('select');
        stepPick.className = 'form-select form-select-sm py-0 w-auto';
        stepPick.title = 'Pas des gestes ← → + − : automatique (la plus petite durée écrite de la ' +
            'mesure) ou une figure — chiffres 2 à 7 (comme MuseScore), 0 = automatique';
        stepPick.setAttribute('aria-label', 'Pas');
        STEPS.forEach(function (s) {
            var option = document.createElement('option');
            option.value = s[0];
            option.textContent = s[1];
            stepPick.appendChild(option);
        });
        stepPick.value = step;
        function setStep(v) {
            step = v;
            stepPick.value = v;
            writeStep(v);
            ctx.status(STEPS.filter(function (s) { return s[0] === v; })[0][1], '');
        }
        stepPick.addEventListener('change', function () { setStep(stepPick.value); });
        tools.insertBefore(stepPick, warn);

        // ── Exporter la partition montrée ───────────────────────────────────────────────────
        var exporter = document.createElement('select');
        exporter.className = 'form-select form-select-sm py-0 w-auto';
        exporter.title = 'Exporter la partition montrée (modifications non enregistrées comprises)';
        exporter.setAttribute('aria-label', 'Exporter');
        // L'AUDIO de la partition, rendu par le serveur (FluidSynth, 2026-11-08) avec l'une des
        // banques de la lecture MIDI — le même son que dans la page.
        var exportBanks = (((ctx.config || {}).sound_banks || {}).audio_url
                           ? ((ctx.config.sound_banks.banks) || []).filter(function (b) { return b.local; }) : []);
        [['', 'Exporter…'], ['mid', 'MIDI'], ['pdf', 'PDF (impression)'], ['abc', 'ABC']]
            .concat(exportBanks.map(function (b) { return ['wav:' + b.key, 'Audio WAV — ' + b.label]; }))
            .forEach(function (o) {
            var option = document.createElement('option');
            option.value = o[0];
            option.textContent = o[1];
            exporter.appendChild(option);
        });
        exporter.addEventListener('change', function () {
            var kind = exporter.value;
            exporter.value = '';
            if (kind) exportAs(kind);
        });
        tools.insertBefore(exporter, warn);

        function baseName() {
            var slug = function (s) {
                return String(s || '').toLowerCase()
                    .normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9]+/g, '-');
            };
            return 'partition-' + (ctx.config.pk || '') + '-' + slug(labelOf(current()) || 'partition') +
                (track ? '-' + slug(track.label) : '');
        }

        function exportAs(kind) {
            // La partition MONTRÉE : la piste choisie, ses paroles sous les notes (2026-11-08,
            // Fabien : « pouvoir l'exporter avec la chanson »).
            var abc = shown || text();
            if (!abc.trim()) { ctx.status('Rien à exporter : la partition est vide.', 'error'); return; }
            if (kind === 'abc') { download(abc, 'text/vnd.abc;charset=utf-8', baseName() + '.abc'); return; }
            if (kind === 'mid' || kind.indexOf('wav:') === 0) {
                var midi = null;
                try { midi = global.WamaMidiPlayer.midiBytes(tune || abc, kind === 'mid'); }
                catch (e) { midi = null; }
                if (!midi) { ctx.status('Export MIDI impossible pour cette partition.', 'error'); return; }
                if (kind === 'mid') { download(midi, 'audio/midi', baseName() + '.mid'); return; }
                exportAudio(midi, kind.slice(4));
                return;
            }
            if (kind === 'pdf') printScore(abc);
        }

        /** Le MIDI de la partition montrée, rendu en WAV par le SERVEUR (`…/audio/`, FluidSynth). */
        function exportAudio(midi, bankKey) {
            var form = new FormData();
            form.append('midi', new Blob([midi], { type: 'audio/midi' }), 'partition.mid');
            form.append('bank', bankKey);
            ctx.status('Rendu audio de la partition…', 'busy');
            App.csrfFetch(ctx.config.sound_banks.audio_url, App.csrfToken(), { method: 'POST', body: form })
                .then(function (r) {
                    if (!r.ok) {
                        return r.json().then(function (e) { throw new Error(e.error || ('HTTP ' + r.status)); },
                                             function () { throw new Error('HTTP ' + r.status); });
                    }
                    return r.blob();
                })
                .then(function (wav) {
                    download(wav, 'audio/wav', baseName() + '-' + bankKey + '.wav');
                    ctx.status('Audio de la partition exporté.', 'ok');
                })
                .catch(function (e) { ctx.status('Rendu audio impossible : ' + e.message, 'error'); });
        }

        /** La gravure, sans couleurs de lecture ni de choix, dans une fenêtre d'impression : le
         *  navigateur propose « Enregistrer en PDF ». */
        function printScore(abc) {
            var svg = global.WamaScorePlayer.printable(abc);
            var w = global.open('', '_blank');
            if (!w) { ctx.status('Fenêtre d’impression bloquée par le navigateur.', 'error'); return; }
            w.document.write('<!doctype html><html><head><meta charset="utf-8"><title>' +
                baseName() + '</title><style>body{margin:12mm;background:#fff;color:#000}' +
                'svg{width:100%;height:auto;page-break-inside:avoid}</style></head><body>' +
                svg + '</body></html>');
            w.document.close();
            w.focus();
            setTimeout(function () { w.print(); }, 300);
        }

        /** Le temps ÉCRIT (ms au tempo de la partition) qui sonne à l'instant `seconds` de l'axe. */
        function scoreMs(seconds) {
            if (timing && sync.checked) return timing.toScore(seconds);
            return seconds * 1000;
        }
        /** L'instant de l'axe (s) où sonne le temps écrit `ms`. */
        function axisSeconds(ms) {
            if (timing && sync.checked) return timing.toAudio(ms);
            return ms / 1000;
        }

        /** La version du transport dont la partition est TIRÉE (`follows` de la version, sinon de
         *  la vue ; '' = l'audio du rôle lu) : ses repères ne valent que pour cet audio-là — la
         *  partition de référence d'un cover vient de l'Entrée, le Rendu suit son temps écrit. */
        function follows() {
            var v = current();
            return v.follows != null ? v.follows : (options.follows || '');
        }
        function listened() { return (ctx.source(options.media || 'audio') || {}).key || ''; }
        /** La version dont ce qu'on écoute tient l'AXE de temps (`axis_of`, 2026-12-24 : la card
         *  d'origine d'une piste séparée, à l'échantillon près) — les repères d'une partition tirée
         *  de l'une valent sur l'autre ; sinon la version écoutée elle-même. */
        function heardAxis() {
            var heard = ctx.source(options.media || 'audio') || {};
            return heard.axis_of != null ? heard.axis_of : (heard.key || '');
        }
        function ownMidi(key) { return key.indexOf('midi:' + heading + ':') === 0; }

        /** Le calage : les REPÈRES de la partition sur l'audio dont elle est tirée (et sur sa propre
         *  lecture MIDI, qui les suit) ; sur l'audio du rôle lu, ses notes extrêmes calées sur ses
         *  attaques ; sur un autre audio, le tempo écrit. La lecture MIDI suit les repères, ou à
         *  défaut les attaques (`syncMidi`). */
        function realign() {
            var marks = Score.syncOf(wholeText());
            var anchors = (grid && span) ? Score.anchorPairs(span[0], span[1], grid.first_onset, grid.last_onset) : null;
            var key = listened();
            // La règle commune (`WamaScore.timingFor`) : les attaques sont lues sur l'audio ÉCOUTÉ
            // (`gridKey`, la grille de `data/?only=rhythm&source=`) — la visionneuse monte cette
            // brique-ci. Une lecture MIDI garde la grille de l'audio écouté avant elle.
            // Rien qui la cale sur ce qu'on entend : les mesures qu'une AUTRE vue de l'axe entend (deux
            // versions comparées) lui donnent les siennes (2026-12-05, `ROUTE §10.7`).
            var peer = axis && axis.measures ? axis.measures(beatsOwner) : null;
            peerSeen = peerKey(peer);
            var chosen = Score.timingFor({ marks: marks, anchors: anchors, listened: key, axis: heardAxis(),
                                           follows: follows(), anchorsOf: gridKey, ownMidi: ownMidi(key),
                                           peer: peer, starts: Score.barStarts(marks, timings) });
            timingPairs = chosen.pairs;
            midiPairs = chosen.midi;
            var how = chosen.how;
            timingHow = how;
            timing = Score.timeMap(timingPairs);
            sync.disabled = !timing;
            if (timing && span) {
                var first = Axis.formatTime(timing.toAudio(span[0]), true);
                syncText.textContent = how === 'marks' ? ' Calée sur ses repères'
                    : (how === 'bars' ? ' Calée mesure par mesure sur ' + peer.from : ' Calée sur les attaques');
                syncLabel.title = (how === 'marks'
                    ? 'Chaque mesure tombe où l’extraction l’a entendue dans l’audio'
                    : (how === 'bars'
                       ? 'Chaque mesure tombe où tombe la même mesure de ' + peer.from + ', calée sur ce qu’on écoute'
                       : 'La 1re et la dernière note sur la 1re et la dernière attaque de l’audio (partition sans repères)'))
                    + ' — 1re note à ' + first + '. Décocher : le tempo écrit seul.';
            } else {
                syncText.textContent = (marks && heardAxis() !== follows()) ? ' Tempo écrit (un autre audio que le sien)'
                    : (grid === false ? ' Tempo écrit (pas d’audio à suivre)'
                       : (grid ? ' Tempo écrit (calage impossible)' : ' Attaques de l’audio : calcul…'));
                syncLabel.title = 'Le temps suit le tempo écrit de la partition (Q:).';
            }
            syncMidi();
            poseBeats();
        }
        /** Les TEMPS de la partition posés sur l'axe (2026-12-05) : le métronome les fait entendre
         *  (`wama-metronome.js`) — ses repères de mesure sur l'audio dont elle est tirée, sinon son
         *  tempo écrit, calé comme la lecture (`axisSeconds`). Une partition vide les retire. */
        function poseBeats() {
            if (!axis || !axis.setBeats) return;
            var text = wholeText(), aligned = !!(timing && sync.checked);
            // Calée mesure par mesure (`bars`) : ses mesures SONT celles de la vue entendue, dont la
            // grille vaut pour le métronome — elle retire la sienne (une grille déduite n'est jamais
            // une source, `measures`).
            var beats = (text.trim() && !(aligned && timingHow === 'bars'))
                ? Score.beatsOf(text, { pairs: aligned ? timingPairs : null,
                                        marks: aligned && timingHow === 'marks',
                                        endMs: span ? span[1] : 0 }) : [];
            axis.setBeats(beats, options.title ? 'la partition « ' + options.title + ' »' : 'la partition', beatsOwner,
                          aligned && (timingHow === 'marks' || timingHow === 'anchors'));
        }

        function render() {
            pending = null;
            syncTracks();
            var base = text();
            var sung = lyricsData();
            var placed = sung ? Score.withLyrics(base, sung) : { abc: base, inserts: [] };
            var abc = placed.abc;
            if (abc === rendered) return;
            rendered = abc;
            shown = abc;
            syncMidi();
            inserts = placed.inserts;
            var top = body.scrollTop;
            lights.reset();
            timings = [];
            span = null;
            tl = null;
            tune = null;
            path = null;
            cursor = null;
            if (!abc.trim() || !ABCJS) {
                paper.textContent = ABCJS ? (current().empty || options.empty || 'Partition vide.')
                    : 'Moteur de partition non chargé.';
                realign();
                return;
            }
            // La gravure, son temps et ses notes : le module commun (`WamaScorePlayer`), celui de la
            // visionneuse aussi.
            paper.classList.toggle('is-line', line);
            var engraved = global.WamaScorePlayer.engrave(paper, abc,
                { dragging: editable(), clickListener: onNote, line: line });
            laidOut = paper.clientWidth;
            tune = engraved.tune;
            timings = engraved.timings;
            tl = engraved.tl;
            span = engraved.span;
            path = engraved.path ? Score.timeMap(engraved.path) : null;
            cursor = null;
            if (line) {
                // La tête de lecture : un trait dans la gravure, que le défilement amène au tiers.
                cursor = document.createElement('div');
                cursor.className = 'wama-score-cursor';
                paper.appendChild(cursor);
            }
            highlight();
            markLooped();
            var warnings = engraved.warnings;
            warn.classList.toggle('d-none', !warnings.length);
            warn.textContent = warnings.length + ' avert.';
            warn.title = warnings.map(function (w) { return String(w).replace(/<[^>]*>/g, ''); }).join('\n');
            realign();
            body.scrollTop = top;
            if (axis) paint(axis.time(), line);
            ctx.emit('authors-repaint', {});             // des notes neuves : leurs auteurs avec
        }

        /** Le clavier s'adresse à la BRIQUE, jamais à une note gravée : chaque geste regrave la
         *  partition et REMPLACE ses notes — celle qui avait le focus disparaissait, le focus tombait
         *  sur la page et les touches suivantes n'arrivaient plus (relevé par Fabien le 29/10 : « je
         *  devais resélectionner la note à chaque appui ») ; et une note qui a le focus reçoit aussi
         *  le clavier d'abcjs (↑ ↓ au relâché). */
        function focusBrick() {
            try { body.focus({ preventScroll: true }); } catch (e) { body.focus(); }
        }

        function schedule() {
            if (pending) clearTimeout(pending);
            pending = setTimeout(render, RENDER_DELAY_MS);
        }

        /** Les notes jouées (le module commun) : le défilement suit, sauf quand une note est CHOISIE
         *  pour l'éditer — à moins que le verrou « suivre la lecture » soit mis. */
        function paint(seconds, following) {
            var ms = scoreMs(seconds);
            lights.paint(tl, ms, following);
            if (line) placeCursor(ms, following);
        }

        /** Sur une ligne : la tête de lecture à l'abscisse du temps écrit `ms` (entre deux attaques,
         *  au prorata), et — pendant la lecture, ou à un saut — la partition glisse pour la garder
         *  au tiers (`WamaFollow.along`) ; pas pendant qu'une note est choisie, à moins du verrou. */
        function placeCursor(ms, following) {
            var svg = paper.querySelector('svg');
            if (!cursor || !path || !svg) return;
            // ⚠ Un `<svg>` n'a pas d'`offsetLeft` (ce n'est pas un élément HTML) : sa place dans la
            // zone se lit sur les rectangles, défilement compris (mesuré au navigateur le 2026-12-05).
            var drawn = svg.getBoundingClientRect(), zone = paper.getBoundingClientRect();
            var box = svg.viewBox && svg.viewBox.baseVal;
            var scale = (box && box.width) ? drawn.width / box.width : 1;
            var last = path.pairs[path.pairs.length - 1][1];
            var x = drawn.left - zone.left + paper.scrollLeft
                + Math.max(0, Math.min(path.toAudio(ms), last)) * scale;
            if (!isFinite(x)) return;
            cursor.style.left = Math.round(x) + 'px';
            cursor.style.top = Math.round(drawn.top - zone.top + paper.scrollTop) + 'px';
            cursor.style.height = drawn.height + 'px';
            if (following && (follow.locked() || !selection)) global.WamaFollow.along(paper, x);
        }
        // ⚠ La brique ne faisait défiler QU'ELLE-MÊME (`body.scrollTop`, « jamais la page ») : sous un
        // transport épinglé, la partition est assez haute pour tout contenir et c'est la PAGE qui
        // défile — rien ne bougeait (#1516). `WamaFollow.into` défile le cadre ou la page.
        follow.onLock = function () {
            if (line) { if (axis) paint(axis.time(), true); return; }
            var lit = lights.lit();
            if (lit.length && lit[0][0]) global.WamaFollow.into(body, lit[0][0]);
        };

        /** Le RANG, du grave à l'aigu, de la tête d'accord cliquée (`event` : le 6ᵉ argument d'abcjs),
         *  ou null : un clic hors d'une tête, ou un élément d'une seule note. Le plus bas à l'écran est
         *  le plus grave ; un clic à côté des têtes prend la plus proche en hauteur. */
        function headRank(event) {
            var target = event && event.target;
            var group = target && target.closest ? target.closest('.abcjs-note') : null;
            var heads = group ? Array.prototype.slice.call(group.querySelectorAll('.abcjs-notehead')) : [];
            if (heads.length < 2) return null;
            var y = function (h) { var r = h.getBoundingClientRect(); return r.top + r.height / 2; };
            var clicked = target.closest('.abcjs-notehead');
            if (!clicked && event.clientY != null) {
                clicked = heads.reduce(function (best, h) {
                    return Math.abs(y(h) - event.clientY) < Math.abs(y(best) - event.clientY) ? h : best;
                }, heads[0]);
            }
            if (!clicked) return null;
            var lowFirst = heads.slice().sort(function (a, b) { return y(b) - y(a); });
            return lowFirst.indexOf(clicked);
        }

        /** Ce qu'un clic CHOISIT : la note d'un accord sous la tête cliquée (2026-11-19, Fabien : « on
         *  ne sélectionne qu'un accord entier ») — son accord gardé à côté, pour les gestes de temps,
         *  qui valent pour l'accord —, sinon tout l'élément. */
        function pick(start, end, event) {
            var rank = headRank(event);
            var notes = rank == null ? [] : Score.chordNotes(text(), start, end);
            if (rank == null || rank >= notes.length) return { start: start, end: end };
            return { start: notes[rank].start, end: notes[rank].end, rank: rank,
                     chord: { start: start, end: end } };
        }

        function onNote(abcelem, tuneNumber, classes, analysis, drag, event) {
            if (!abcelem || abcelem.startChar == null) return;
            // abcjs donne le focus à la note APRÈS nous avoir prévenus : on le reprend ensuite.
            setTimeout(focusBrick, 0);
            // Les positions d'abcjs sont celles du texte GRAVÉ (paroles comprises) : ramenées au
            // texte édité, que les gestes réécrivent.
            var start = toSource(abcelem.startChar), end = toSource(abcelem.endChar);
            if (start < 0) return;
            if (event && (event.ctrlKey || event.metaKey || event.shiftKey) && loopBar(abcelem, event.shiftKey)) return;
            var picked = pick(start, end, event);
            if (drag && drag.step && editable()) {
                transpose(picked.start, picked.end, drag.step);
                return;
            }
            selection = picked;
            highlight();
            var ms = Score.eventTime(timings, abcelem.startChar);
            if (ms != null && axis) axis.seek(axisSeconds(ms));
        }

        /** Les MESURES de la boucle choisies sur la partition (2026-12-07, Fabien : « ok pour les ajouts
         *  de la boucle ») : Ctrl+clic sur une note ajoute sa mesure à la sélection de l'axe, ou l'en
         *  retire ; Maj+clic prend les mesures depuis la dernière choisie. Elles s'ajoutent à ce que la
         *  frise a choisi (`axis.editSelection`) : la boucle les enchaîne avec les segments des pistes.
         *  La mesure est celle de la grille que la partition a posée (`axis.barSpan`) ; calée mesure par
         *  mesure sur ce qu'on entend, elle a retiré la sienne : c'est alors la dernière grille posée
         *  sur l'axe (celle de l'audio entendu). Rend false sans mesure à prendre. */
        var barAnchor = null;
        function loopBar(abcelem, range) {
            var ms = Score.eventTime(timings, abcelem.startChar);
            var bar = ms != null && axis && axis.barSpan ? axis.barSpan(axisSeconds(ms), beatsOwner) : null;
            if (!bar) return false;
            if (range && barAnchor) {
                axis.editSelection([], [[Math.min(barAnchor[0], bar[0]), Math.max(barAnchor[1], bar[1])]]);
            } else if (axis.covers(bar)) {
                axis.editSelection([bar], []);
            } else {
                axis.editSelection([], [bar]);
            }
            barAnchor = bar;
            return true;
        }
        /** Les notes que la boucle parcourt (la sélection de l'axe), marquées sur la gravure. */
        var LOOPED = 'wama-score-looped';
        function markLooped() {
            paper.querySelectorAll('.' + LOOPED).forEach(function (n) { n.classList.remove(LOOPED); });
            var ranges = axis && axis.selection ? axis.selection() : [];
            if (!ranges.length) return;
            (timings || []).forEach(function (ev) {
                if (ev.type !== 'event') return;
                var t = axisSeconds(ev.milliseconds);
                if (!ranges.some(function (r) { return t >= r[0] - 1e-3 && t < r[1] - 1e-3; })) return;
                (ev.elements || []).forEach(function (els) {
                    (els || []).forEach(function (n) { if (n.classList) n.classList.add(LOOPED); });
                });
            });
        }

        /** La note choisie, surlignée par abcjs (`rangeHighlight`) — refait après chaque gravure. Une
         *  note d'accord : abcjs surligne l'accord, sa tête est marquée en plus. */
        function highlight() {
            if (!tune || !tune.engraver || !tune.engraver.rangeHighlight) return;
            try { tune.engraver.rangeHighlight(selection ? toShown(selection.start) : -1,
                                               selection ? toShown(selection.end) : -1); }
            catch (e) { /* gravure en cours de remplacement */ }
            paper.querySelectorAll('.wama-score-picked').forEach(function (h) { h.classList.remove('wama-score-picked'); });
            if (!selection || selection.rank == null) return;
            var head = chordHead(toShown(selection.chord.start), selection.rank);
            if (head) head.classList.add('wama-score-picked');
        }

        /** La tête de rang `rank` (du grave à l'aigu) de l'élément gravé qui commence à `shownStart`. */
        function chordHead(shownStart, rank) {
            try {
                var found = null;
                (tune.engraver.staffgroups || []).forEach(function (group) {
                    (group.voices || []).forEach(function (voice) {
                        (voice.children || []).forEach(function (child) {
                            if (!found && child.abcelem && child.abcelem.startChar === shownStart) found = child;
                        });
                    });
                });
                var el = found && found.elemset && found.elemset[0];
                var heads = el ? Array.prototype.slice.call(el.querySelectorAll('.abcjs-notehead')) : [];
                var y = function (h) { var r = h.getBoundingClientRect(); return r.top + r.height / 2; };
                return heads.sort(function (a, b) { return y(b) - y(a); })[rank] || null;
            } catch (e) { return null; }
        }

        /** Où une place du texte MONTRÉ (une piste seule) est dans la partition entière : ses lignes en sont tirées
         *  telles quelles, dans l'ordre. -1 pour une ligne que la vue a écrite elle-même. */
        function toWhole(shownText, whole) {
            if (shownText === whole) return function (pos) { return pos; };
            var rows = [], at = 0, from = 0, lines = [];
            whole.split('\n').forEach(function (line) { rows.push([line, at]); at += line.length + 1; });
            at = 0;
            shownText.split('\n').forEach(function (line) {
                var k = from;
                while (k < rows.length && rows[k][0] !== line) k++;
                lines.push([at, line.length, k < rows.length ? rows[k][1] : -1]);
                if (k < rows.length) from = k + 1;
                at += line.length + 1;
            });
            return function (pos) {
                for (var i = lines.length - 1; i >= 0; i--) if (pos >= lines[i][0]) return lines[i][2] < 0 ? -1 : lines[i][2] + pos - lines[i][0];
                return -1;
            };
        }
        /** Chaque note gravée et sa place dans le texte édité (`wama-edit-authors.js`). */
        function authored() {
            if (readOnly() || !tune || !tune.engraver) return [];
            var out = [], place = toWhole(text(), wholeText());
            (tune.engraver.staffgroups || []).forEach(function (group) {
                (group.voices || []).forEach(function (voice) {
                    (voice.children || []).forEach(function (child) {
                        var el = child.elemset && child.elemset[0], said = child.abcelem || {};
                        if (!el || !(said.endChar > said.startChar)) return;
                        var from = place(toSource(said.startChar)), to = place(toSource(said.endChar - 1)) + 1;
                        if (from >= 0 && to > from) out.push({ path: [], el: el, from: from, to: to });
                    });
                });
            });
            return out;
        }

        /** ↑ ↓ (ou le glisser d'abcjs) : `step` degrés VERS LE BAS — la note garde sa place choisie,
         *  et une note d'accord la sienne dans l'accord. */
        function transpose(start, end, step) {
            edit(function (v) {
                var out = Score.transposeAt(v, start, end, step);
                var delta = out.length - v.length;
                if (selection && selection.start === start) {
                    selection.end = end + delta;
                    if (selection.chord) selection.chord.end += delta;
                    // Transposée, une note peut changer de rang dans l'accord : elle reste la même note.
                    if (selection.chord) {
                        var notes = Score.chordNotes(out, selection.chord.start, selection.chord.end);
                        var same = notes.findIndex(function (n) { return n.start === start; });
                        if (same >= 0) selection.rank = same;
                    }
                }
                return out;
            });
        }

        /** ← → + − : un geste refusé (la mesure ne le permet pas) ne fait pas de cran, il se dit. Une
         *  note d'accord : le geste de temps vaut pour son accord, qui tient un seul temps. */
        function retime(op) {
            var at = selection.chord ? selection.chord.start : selection.start;
            var r = Score.retime(text(), at, op, step ? 1 / Number(step) : undefined);
            if (r.error) { ctx.status(r.error, 'error'); return; }
            selection = { start: r.start, end: r.end };
            edit(function () { return r.abc; });
        }

        // Le clavier commun (`WamaKeys`, 2026-10-29) : la partition est une brique QUI A LA MAIN —
        // ses touches ne valent que quand le focus (ou le dernier clic) est dans la brique, et
        // passent alors avant le transport (← → n'y déplacent pas la lecture). Une saisie (la
        // source ABC, un choix de la poignée) garde ses touches : c'est la règle du module. Le
        // focus est sur la brique, pas sur une note gravée (`focusBrick`) : le clavier d'abcjs,
        // propre à la note, n'est donc pas sur le chemin de la frappe.
        body.tabIndex = 0;
        global.WamaKeys.register({ owner: 'score_view', scope: 'brick', root: body, handle: function (e) {
            if (e.key === 'Escape' && !e.ctrlKey && !e.metaKey && !e.altKey) {
                if (!selection) return false;
                selection = null; highlight(); return true;
            }
            var act = global.WamaKeys.action(e, 'score_view', SCORE_KEYS);
            if (!act) return false;
            if (act === 'toggle_follow') { follow.toggle(); return true; }
            if (STEP_ACTIONS.hasOwnProperty(act)) { setStep(STEP_ACTIONS[act]); return true; }
            if (!selection || !editable()) return false;
            if (act === 'note_up' || act === 'note_down') {
                transpose(selection.start, selection.end, act === 'note_up' ? -1 : 1);
            } else if (RETIME_ACTIONS[act]) {
                retime(RETIME_ACTIONS[act]);
            } else {
                return false;
            }
            return true;
        } });

        /** La grille des temps de l'audio ÉCOUTÉ — sa version (`listened`, '' = le champ du rôle),
         *  demandée à part : quelques secondes la 1re fois, gardée ensuite. 2026-11-18 (Fabien : « la
         *  synchro en preview n'est pas du tout gérée ») : elle n'était demandée que pour le champ du
         *  rôle (le Rendu du composer) — une reprise sans rendu, qu'on écoute par son Entrée, n'avait
         *  aucune attaque à suivre, page comme visionneuse. Une lecture MIDI n'a pas de grille : elle
         *  suit le calage de l'audio écouté avant elle (`syncMidi`). */
        function loadGrid() {
            var role = options.media || 'audio';
            var key = listened();
            if (key.indexOf('midi:') === 0) { realign(); return; }
            gridKey = key;
            if (grids.hasOwnProperty(key)) { grid = grids[key]; realign(); return; }
            var known = key ? ((ctx.sources() || {})[role] || []).some(function (v) { return v.key === key && v.url; })
                : !!(ctx.reads() || {})[role];
            if (!known || !(ctx.config || {}).data_url) { grids[key] = grid = false; realign(); return; }
            grid = null;
            realign();
            fetch(ctx.config.data_url + '?only=rhythm&role=' + encodeURIComponent(role)
                  + (key ? '&source=' + encodeURIComponent(key) : ''), { credentials: 'same-origin' })
                .then(App.jsonOrExplain)
                .then(function (res) { grids[key] = (res && res.rhythm && res.rhythm.beats && res.rhythm.beats.length) ? res.rhythm : false; })
                .catch(function () { grids[key] = false; })
                .then(function () {
                    if (gridKey !== key) return;          // une autre version écoutée entre-temps
                    grid = grids[key];
                    realign();
                    if (axis) paint(axis.time(), false);
                });
        }

        sync.addEventListener('change', function () { poseBeats(); if (axis) paint(axis.time(), true); });
        // La gravure est JUSTIFIÉE à la largeur de la zone (`WamaScorePlayer.engrave`, 2026-11-18) :
        // une zone élargie ou rétrécie (fenêtre, disposition, plein écran) la fait regraver, une
        // fois la largeur stable — pas pour un pixel.
        var laidOut = 0;
        if (global.ResizeObserver) {
            new global.ResizeObserver(function () {
                var w = paper.clientWidth;
                // Sur une ligne, la gravure a SA largeur : la zone défile, rien à regraver.
                if (line || !w || Math.abs(w - laidOut) < 24) return;
                laidOut = w;
                rendered = null;
                schedule();
            }).observe(paper);
        }
        // Une AUTRE version écoutée (Entrée, Rendu, une lecture MIDI) : le calage est le sien.
        // La PLACE MUSICALE se garde (2026-12-05, « calé mesure par mesure », `ROUTE §10.7`) : la mesure
        // qu'on entendait (`p.measures` à `p.at`, relevés AVANT le changement par `setSource`, une fois
        // pour toutes les vues) ; une vue calée sur ses REPÈRES dans la lecture choisie pose l'axe où
        // sonne cette mesure — la 12e de l'un mène à la 12e de l'autre, pas à la même seconde. Une vue
        // calée sur les attaques (calcul à la demande) ou sur une autre vue ne déplace rien.
        ctx.on('source', function (p) {
            if (!p || p.role !== (options.media || 'audio')) return;
            loadGrid();
            var rank = (axis && p.measures) ? Score.rankAt(p.measures, p.at) : null;
            if (rank != null && timing && sync.checked && timingHow === 'marks') {
                var ms = Score.writtenAtRank(Score.barStarts(Score.syncOf(wholeText()), timings), rank);
                var at = ms == null ? NaN : axisSeconds(ms);
                if (isFinite(at) && at >= 0 && Math.abs(at - axis.time()) > 0.05) axis.seek(at);
            }
            if (axis) paint(axis.time(), false);
        });
        // Une grille posée ou retirée par une AUTRE vue : ses mesures ont pu changer. Le recalage
        // attend la fin de l'événement en cours (un changement de lecture recale toutes les vues l'une
        // après l'autre).
        var peerCheck = false;
        function followPeers() {
            peerCheck = false;
            if (timingHow === 'marks' || timingHow === 'anchors' || !axis.measures) return;
            var peer = axis.measures(beatsOwner);
            if (peerKey(peer) === peerSeen) return;
            realign();
            paint(axis.time(), false);
        }
        if (axis) axis.subscribe(function (snap) {
            if (snap.reason === 'beats' && !peerCheck) { peerCheck = true; setTimeout(followPeers, 0); }
            if (snap.reason === 'selection') markLooped();
            paint(snap.time, snap.playing || snap.reason === 'seek');
        });
        // Un rendu refait (« Appliquer ») est un autre audio : sa grille se redemande — et une
        // partition LUE (lecture seule) a pu être réécrite par son process.
        ctx.on('redone', function () { grids = {}; grid = null; peeks = {}; realign(); loadGrid(); if (readOnly()) schedule(); });
        // Une écoute qui finit apporte ses paroles (`lyrics` de la version) : la vue se regrave avec elles.
        ctx.on('processes', function () { if (readOnly() || lyricsRole()) schedule(); });
        // L'AUTRE vue a pris un autre champ à éditer (2026-11-19, deux vues « Partition ») : celle-ci
        // se relit — en lecture seule si sa version n'est plus le champ édité, lue fraîche (le
        // champ quitté vient d'être enregistré).
        ctx.on('target', function () { peeks = {}; selection = null; rendered = null; schedule(); });
        // Annuler / rétablir peut rendre un texte où la note choisie n'est plus à sa place.
        ctx.on('change', function () { if (selection && selection.end > text().length) selection = null; });

        render();
        loadGrid();

        // ── La LECTURE MIDI de la partition (2026-11-08, demande de Fabien) ──────────────────
        // Des versions de plus pour le transport du média lu (`options.media`), une par lecture
        // proposée (`WamaMidiPlayer.choices` : les banques de sons, et abcjs) : la partition
        // MONTRÉE (la piste choisie, ses paroles) rendue en audio à la demande, sans rien générer.
        // Une partition modifiée se rend de nouveau : chaque gravure neuve repose ses versions,
        // rendu oublié (`syncMidi`, appelée par `render`).
        // ⚠ 2026-11-12 (#1516, relevé par Fabien : six lectures, dont trois d'une partition jouée
        // qui n'existait pas) : une vue ne propose ses lectures QUE si la partition montrée a des
        // notes, les retire quand elle n'en a plus (`ctx.removeSource`), et le libellé nomme la
        // version montrée (« Réduite », « Complète ») — la lecture rend celle-là.
        var midiConfig = (ctx.config || {}).sound_banks;
        var heading = options.title || 'Partition';
        if (options.media && midiConfig && global.WamaMidiPlayer && ctx.addSource && ctx.removeSource) {
            midiChoices = global.WamaMidiPlayer.choices(midiConfig);
            syncMidi();
        }
        // ⚠ 2026-11-15 : la lecture suit le CALAGE de la vue (`timingPairs` : ses repères, ou ses
        // notes extrêmes sur les attaques) — le MIDI tombe où tombe l'audio, la note colorée est celle
        // qu'on entend des deux côtés. Une lecture qui ne sait pas le suivre (abcjs) n'est pas
        // proposée pour une partition calée : elle partirait à 0 et dériverait.
        function syncMidi() {
            if (!midiChoices) return;                 // pas encore posées : la mise en place l'appelle
            var playable = !!String(shown || '').trim();
            var which = versions.length > 1 ? labelOf(current()) : '';
            var pairs = midiPairs;
            midiChoices.forEach(function (choice) {
                var key = 'midi:' + heading + ':' + choice.key;
                if (!playable || (pairs && !global.WamaMidiPlayer.syncable(choice.key))) {
                    ctx.removeSource(options.media, key);
                    return;
                }
                ctx.addSource(options.media, {
                    key: key,
                    label: choice.label + ' · ' + heading + (which ? ' (' + which + ')' : ''),
                    url: '',
                    render: function () {
                        return global.WamaMidiPlayer.render(shown || text(), choice.key, midiConfig, pairs);
                    },
                });
            });
        }
        var anyEdited = versions.some(function (version) { return version.edits != null; });
        return {
            refresh: function () { if (text() !== rendered) schedule(); },
            authors: authored,
            tools: tools,
            // Ses touches sont déclarées au registre (`score_view.shortcuts`) ; une partition
            // seulement LUE les tait (rien à y modifier).
            keys: anyEdited,
            // Les gestes de la BOUCLE valent aussi sur une partition seulement lue (`loopBar`) :
            // ils se disent toujours (2026-12-08, Fabien : l'aide ne citait pas le Ctrl+clic).
            help: (anyEdited
                    ? 'Partition : clic sur une note = la choisir et y aller · la glisser = la monter / descendre · le pas : choix « Pas » · « Piste » : un seul instrument · ⇆ : sur une ligne, la partition défile dans la largeur · « Exporter » : MIDI, PDF, ABC (de la piste montrée)'
                    : 'Partition : clic sur une note = y aller')
                  + ' · Ctrl+clic sur une note = ajouter ou retirer SA MESURE à la boucle · Maj+clic = les mesures depuis la dernière choisie'
                  + (anyEdited && originPick ? ' · « Origine » et « Forme » : la partition montrée — une seule se corrige à la fois, la choisir dans une vue la reprend à l’autre' : '')
                  + (anyEdited && versions.some(function (v) { return v.edits == null; }) ? ' · une partition LUE ne se modifie pas ici' : ''),
        };
    }

    global.WamaSurface.registerBrick('score_view', { title: 'Partition', mount: mount, versions: VERSIONS });
})(window);
