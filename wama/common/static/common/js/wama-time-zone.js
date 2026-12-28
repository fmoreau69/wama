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
 *             on_demand?, color_by, scale, steps, shade_by, gestures, bars, editable?, edited?}]}` — `bars` :
 *             la piste porte les MESURES du média, que la zone pose sur son axe une fois lues
 *             (`poseBars`, 2026-12-06) ; `setting` : la piste est celle d'un RÉGLAGE qui peut
 *             varier (ses images clés, `setting_tracks.face_entries`, 2026-12-06) — la vue la
 *             dessine en courbe, et la zone la montre d'emblée quand elle en porte ; `edit_url` :
 *             la route d'action des gestes, dite à qui peut MODIFIER l'élément ; `editable` : la
 *             card peut ranger des gestes sur cette piste. Les deux réunis, la vue offre les
 *             gestes que la piste déclare (`wama-timeline.js`, `cfg.act`) : la zone les POSTE
 *             (`WamaApp.postSettings`, qui dit un refus) puis relit la ligne — le serveur seul
 *             calcule la piste telle que la card la montre. `cut` : la COUPE de ce fichier dans
 *             la card (`{hidden: [[début, fin], …], received}`, `media_marks`) — la zone la pose
 *             sur l'axe du média (il la saute, `axis.setCut`), la dit sous ses lignes (`cutSaid`)
 *             et la tient à jour : chaque ligne relue d'une piste de fichier la redit. La piste
 *             de VITESSE de lecture (`setting.honoured` = 'playback', 2026-12-07) se pose de même
 *             sur l'axe (`axis.setSpeedTrack`, `speedKeysOf`), et se relit après chaque geste.
 *             `history_url` (2026-12-09, `WAMA_COLLABORATION §7.0bis`) : l'HISTORIQUE de la card,
 *             dit avec `edit_url` ; chaque piste où elle range des gestes dit ce qu'elle peut y
 *             défaire et rétablir (`history`) — la vue en tire les outils du bout de sa ligne et
 *             Ctrl+Z / Ctrl+Y (`cfg.step`) ; la zone recompte après chaque geste (`recount`)
 *   url      la route de marques de l'élément (`common:unified_marks`, dite par le serveur
 *             avec l'index : `marks.url`) — les LIGNES d'une piste
 *             n'y sont lues qu'à l'ouverture de la zone, et celles d'une autre piste quand on la
 *             déplie ; une piste trop longue pour une page se lit de page en page jusqu'au bout
 *             (2026-12-03 : seule la première l'était, et la fin de la ligne restait noire — 15 %
 *             d'une réunion de 2 400 phrases, 85 % de ses mots), par la fenêtre montrée au-delà de
 *             `WHOLE_LIMIT` marques. Ce qui n'est pas encore lu se voit HACHURÉ, jamais vide
 *   axis()    l'axe du média montré, demandé à l'ouverture (un son n'est posé sur un axe qu'alors)
 *   duration  la durée connue du média, en secondes (l'axe d'un son non chargé n'en a pas encore)
 *   transport le média a-t-il déjà son transport (vrai, ou une fonction lue à l'ouverture — la bande
 *             de l'aperçu, 2026-12-08) : la zone ne répète alors ni la boucle ni le métronome, qui
 *             y sont ; sans lui (une zone montée seule), elle les porte
 *
 * Chaque piste a sa pastille, celle montrée par défaut comprise (2026-12-03, Fabien : « on ne peut pas
 * masquer cette piste »). PAR DÉFAUT, la zone montre le plus haut niveau de la piste principale
 * (Fabien, le même jour : « les tours de parole s'ils ont été calculés, sinon les phrases ») — de la
 * racine de ses pistes parentes vers elle, la première qui DÉCOUPE (`levelOf`). Une principale sans
 * piste parente est son propre niveau : la règle vaut pour toute app, sans rien déclarer de plus.
 * Le repli et les pistes choisies se retiennent par navigateur (`localStorage`, une préférence pour
 * toutes les zones).
 * Rend `{open(), close(), destroy()}`. Le calcul sans page (`worth`, `headline`, `lanes`, `note`,
 * `extentOf`, `query`) est gardé sous V8 (`tests_surfaces`).
 */
(function (global) {
    'use strict';

    var PREFERENCE = 'wama.timeZone.open', TRACKS_PREFERENCE = 'wama.timeZone.tracks';
    var PENDING_POLL_MS = 3000, PENDING_TRIES = 40;
    var WINDOW_WAIT_MS = 250;
    /** Les pages SUIVANTES d'une piste (la borne de la route, `preview_utils.MARKS_PAGE_MAX`), et le
     *  nombre de marques au-delà duquel une piste ne se garde plus entière dans la page. */
    var NEXT_PAGE = 5000, WHOLE_LIMIT = 40000;
    /** Comment se lit la vitesse de lecture commune : par l'axe (`setting_tracks.PLAYBACK`). */
    var PLAYBACK = 'playback';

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
        // Une piste de RÉGLAGE (`setting`) ne découpe pas le média : elle n'est la principale que
        // d'une face qui n'en a pas d'autre.
        return named || tracks.filter(function (t) { return readable(t) && !t.setting; })[0]
            || tracks.filter(readable)[0] || null;
    }

    /** Le nombre de marques d'une piste, s'il est connu : ses lignes lues, sinon l'index. */
    function countOf(track, rows) {
        var read = (rows && rows[track.key]) || {};
        return read.total != null ? read.total : (track.count != null ? track.count : null);
    }

    /** La piste montrée PAR DÉFAUT : le plus haut niveau de la principale. On descend de la racine de
     *  ses pistes parentes vers elle, jusqu'à la première qui DÉCOUPE — deux marques au moins : des
     *  tours de parole jamais calculés (une seule suite) n'en disent pas plus que l'axe. Un niveau
     *  pas encore compté est tenu pour bon, le temps de le lire ; `sure` : seulement ce qu'on sait
     *  (le titre de la zone repliée, qui ne lit rien). */
    function levelOf(marks, rows, sure) {
        var main = mainOf(marks), path = [], seen = {}, track = main;
        while (track && !seen[track.key]) {
            seen[track.key] = true;
            path.unshift(track);
            track = marks.tracks.filter(function (t) { return t.key === track.parent; })[0];
        }
        return path.filter(function (t) {
            var read = (rows && rows[t.key]) || {}, count = countOf(t, rows);
            if (!readable(t) || read.error || read.status === 'failed') return false;
            return count != null ? count > 1 : !sure;
        })[0] || main;
    }

    /** Ce que dit d'elle une piste dont on n'a pas (ou pas encore) les lignes. */
    function note(track) {
        if (track.status === 'pending') return 'analyse en cours…';
        if (track.status === 'failed') return 'analyse en échec';
        if (track.status === 'none') return track.on_demand ? 'pas encore analysée' : 'en attente';
        return '';
    }

    /** Le titre de la zone : la piste montrée par défaut (la principale tant que rien n'est lu), son
     *  nombre de marques quand il est connu, et combien d'autres pistes se déplient. */
    function headline(marks, rows) {
        var main = levelOf(marks, rows, true);
        if (!main) return 'Ligne de temps';
        var others = (marks.tracks || []).filter(function (t) { return t.key !== main.key; }).length;
        var count = countOf(main, rows);
        return 'Ligne de temps — ' + main.label + (count != null ? ' · ' + count : '')
            + (others ? ' · + ' + others + (others > 1 ? ' pistes' : ' piste') : '');
    }

    /** La durée que disent les pistes elles-mêmes (la fin de la dernière marque connue : l'index, les
     *  lignes lues), à défaut de celle du média — un son pas encore chargé n'en a pas, et ses lignes
     *  resteraient vides. */
    function extentOf(marks, duration, rows) {
        var known = Number(duration);
        if (isFinite(known) && known > 0) return known;
        return ((marks && marks.tracks) || []).reduce(function (far, t) {
            var read = (rows && rows[t.key]) || {};
            return Math.max(far, Number(t.end) || 0, readUntil(read.entries, true));
        }, 0);
    }

    /** La piste est-elle montrée ? Ce que l'utilisateur a choisi (`shown` : `{clé: vrai|faux}`) ;
     *  sans choix, celle du plus haut niveau seule (`levelOf`) — et chaque réglage qui VARIE (une
     *  piste de réglage qui porte des images clés : ce qui change le traitement se voit). Une piste
     *  sans ligne à lire ne se montre pas. */
    function isShown(marks, shown, track, rows) {
        if (!readable(track)) return false;
        var chosen = shown ? shown[track.key] : null;
        if (chosen != null) return !!chosen;
        if (track.setting && countOf(track, rows) > 0) return true;
        var level = levelOf(marks, rows);
        return !!level && level.key === track.key;
    }

    /** Les choix avec lesquels une zone s'OUVRE : ceux que l'utilisateur a retenus (`kept`), sauf s'ils
     *  n'y laissent aucune ligne — une piste retirée d'une card ne vide pas les suivantes : les
     *  retraits tombent, les pistes demandées restent. */
    function opening(marks, kept) {
        var any = ((marks && marks.tracks) || []).some(function (t) { return isShown(marks, kept, t); });
        if (any) return Object.assign({}, kept);
        return Object.keys(kept || {}).reduce(function (out, key) {
            if (kept[key]) out[key] = true;
            return out;
        }, {});
    }

    /** Jusqu'où une lecture PARTIELLE (`entries`, triées) a lu la piste, en secondes — null quand
     *  elle est entière. Ce qui suit n'est pas vide : il n'est pas lu. */
    function readUntil(entries, partial) {
        if (!partial) return null;
        var last = entries && entries.length ? entries[entries.length - 1].mark : null;
        if (!last) return 0;
        return Number(last.time != null ? last.time : (last.end != null ? last.end : last.start)) || 0;
    }

    /** Les LIGNES montrées (`isShown`), dans l'ordre de l'index — chacune avec ses lignes lues
     *  (`rows[clé]` : `{entries, total, status, partial, progress, edited}`), ce qu'elle dit en
     *  attendant et jusqu'où elle est lue (`until`, `readUntil`). `gestures` : ceux que la page
     *  peut y POSER — ceux que la piste déclare, quand la card peut en ranger sur elle
     *  (`editable`) et que l'aperçu a dit où (`edit_url`, à qui peut modifier) ; `edited` : ce
     *  qu'elle porte déjà de gestes (la ligne relue, sinon l'index). */
    function lanes(marks, shown, rows) {
        var writable = !!(marks && marks.edit_url);
        return ((marks && marks.tracks) || []).filter(function (t) {
            return isShown(marks, shown, t, rows);
        }).map(function (t) {
            var read = (rows && rows[t.key]) || {};
            var state = read.status ? { status: read.status, on_demand: t.on_demand } : (read.entries ? {} : t);
            return {
                key: t.key, label: t.label, kind: t.kind, color_by: t.color_by, scale: t.scale, shade_by: t.shade_by,
                steps: t.steps, entries: read.entries || [],
                gestures: writable && t.editable ? (t.gestures || []) : [],
                // Où vont ses gestes (`in_place` : rangés sur la card ; défaire et rétablir passent
                // par l'historique de la card, `history`), et, pour une piste de réglage, ce
                // que la vue lit pour la dessiner en courbe et en poser (`setting_tracks.face_entries`).
                edits: t.edits || '', setting: t.setting || null,
                edited: (read.edited != null ? read.edited : t.edited) || 0,
                // Ce qu'elle peut défaire et rétablir dans l'historique de la card (2026-12-09), pour
                // qui sait où le faire (`history_url`) : les outils du bout de sa ligne.
                history: marks && marks.history_url && t.editable && t.history ? t.history : null,
                total: countOf(t, rows),
                until: readUntil(read.entries, read.partial),
                note: read.error ? 'illisible' : (read.partial ? partSaid(read)
                                                  : (read.entries ? (read.entries.length || read.windowed ? '' : 'rien à montrer')
                                                                  : (note(state) || 'lecture…'))),
            };
        });
    }

    /** Les MESURES qu'une piste de mesures (`bars`, `marks.py` `BAR_*`) donne à l'axe (2026-12-06,
     *  « calé mesure par mesure ») : `[{start, end, count, bar}]` pour `WamaAxis.barBeats` — de ses
     *  marques `{rank, mark}` lues, chacune avec son numéro (`number`, depuis 1 : son rang `bar` en
     *  vaut un de moins, comme une partition compte ses mesures) et son nombre de temps : ceux que
     *  l'analyse a ENTENDUS (`beats`) ; sinon, pour une mesure ENTIÈRE (son tempo mesuré), le haut de
     *  son chiffrage (`meter`) ; sinon (une levée, la dernière, d'une analyse qui ne les comptait
     *  pas) sa durée sur le temps de la mesure entière la plus proche — la règle d'une partition
     *  (`WamaScore.beatsOf` : sa longueur sur la durée d'un temps). Une marque masquée n'en donne pas. */
    function barsOf(entries) {
        var marks = (entries || []).filter(function (e) { return e && e.mark && !e.mark.masked; })
            .map(function (e) { return e.mark; });
        function measured(m) { return Number(m.tempo) > 0; }
        function beatOf(i) {                // la durée d'un temps de la mesure entière la plus proche
            for (var d = 1; d < marks.length; d++) {
                var near = [marks[i - d], marks[i + d]].filter(function (m) { return m && measured(m); })[0];
                if (near) return 60 / Number(near.tempo);
            }
            return null;
        }
        return marks.map(function (m, i) {
            var number = Number(m.number), heard = parseInt(m.beats, 10), count;
            if (heard > 0) count = heard;
            else if (measured(m)) count = parseInt(String(m.meter || ''), 10) || 1;
            else {
                var beat = beatOf(i), span = Number(m.end) - Number(m.start);
                count = beat && span > 0 ? Math.max(1, Math.round(span / beat)) : 1;
            }
            return { start: m.start, end: m.end, count: count,
                     bar: isFinite(number) && m.number != null ? number - 1 : null };
        });
    }

    /** La PISTE DE VITESSE de lecture parmi les pistes `lanes` (la vitesse commune,
     *  `setting_tracks.playback_param` : celle que lit l'AXE, `setting.honoured` = 'playback') — ses
     *  images clés pour `axis.setSpeedTrack` : les lignes RELUES après un geste quand elles sont
     *  entières (`rows[clé]`), sinon celles que l'index a dites (`setting.keys`). null sans elle. */
    /** Le nom sous lequel la zone (et l'aperçu qui la monte) pose la piste de vitesse sur l'axe. */
    var SPEED_OWNER = 'time-zone';
    function speedKeysOf(lanes, rows) {
        var lane = speedLaneOf(lanes);
        if (!lane) return null;
        // En mode Off, la courbe est gardée mais ignorée — RELUE ou non (l'index ne dit alors
        // aucune image clé, `setting_tracks` ; une ligne relue après un geste les portait encore).
        if (lane.setting.mode === 'off') return [];
        var read = (rows && rows[lane.key]) || {};
        if (read.entries && !read.partial && !read.windowed) {
            return read.entries.map(function (e) { return e && e.mark; })
                .filter(function (m) { return m && !m.masked; })
                .map(function (m) {
                    var key = { time: m.time, value: m.value, shape: m.shape };
                    if (m.handles) key.handles = m.handles;
                    return key;
                });
        }
        return (lane.setting.keys || []).slice();
    }

    /** Le MODE de la piste de vitesse `lane` ('read' par défaut). */
    function speedModeOf(lane) { return (lane && lane.setting && lane.setting.mode) || 'read'; }

    /** Une passe plus brève que cela est une valeur réglée à son instant (comme hors lecture). */
    var MIN_PASS_S = 0.1;

    /** Le PILOTE de la piste de vitesse sur un axe (2026-12-10, décision de Fabien : les modes de la
     *  courbe de vitesse, pilotés par le transport). UN pour la zone temporelle de l'aperçu et pour
     *  la page d'édition (`brick-item-settings`), qui ont chacune leur `act(clé, geste)` :
     *    • Off — la courbe est gardée mais ignorée : la CONSIGNE du transport s'applique seule ;
     *    • Lecture — la courbe MÈNE (`axis.setSpeedTrack(…, 'read')`) ; toucher la vitesse du
     *      transport prend la consigne, et la piste passe en Off (geste `mode`), sa courbe gardée ;
     *    • Offset — la courbe multiplie la consigne : la vitesse du transport décale la courbe
     *      ENTIÈRE, sans rien écrire ;
     *    • Touch, Latch, Write — la courbe mène hors d'une passe ; une passe (`WamaWriteModes`)
     *      ÉCRIT la vitesse du transport dans la courbe (geste `write`, ou une image clé pour une
     *      passe trop brève).
     *  `update(lane, keys)` : la ligne de la piste de vitesse (null sans elle) et ses images clés
     *  (`speedKeysOf`) — reposées sur l'axe quand elles ou le mode ont changé. Ses gestes passent par
     *  `cfg.act(clé, geste)` (celui de la page, qui relit ses pistes ; `useAct` le change), sinon par
     *  l'écriture commune à `cfg.editUrl`. `destroy()` les retire de l'axe. */
    function speedDriver(cfg) {
        var axis = cfg.axis, owner = cfg.owner || SPEED_OWNER, lane = null, keys = [], posed = null;
        var act = cfg.act || null;
        var Modes = global.WamaWriteModes, writer = null, samples = null, origin = '', pressed = false;
        function mode() { return speedModeOf(lane); }
        function post(key, body) {
            if (act) return Promise.resolve(act(key, body));
            var App = global.WamaApp;
            if (!cfg.editUrl || !App || !App.postSettings) return Promise.resolve(false);
            return App.postSettings(cfg.editUrl, JSON.stringify(Object.assign({ track: key }, body)));
        }
        function sample() {
            if (!samples) return;
            var v = Math.round(axis.playedSpeed() * 1000) / 1000, last = samples[samples.length - 1];
            if (!last || last[1] !== v) samples.push([Math.round(axis.time() * 1000) / 1000, v]);
        }
        function send(start, end, read) {
            if (!lane || !read.length) return;
            var body = end - start >= MIN_PASS_S
                ? { gesture: 'write', start: start, end: end, set: { origin: origin, samples: read } }
                : { gesture: 'add', time: start, set: { value: read[read.length - 1][1] } };
            post(lane.key, body);
        }
        if (Modes && axis) {
            writer = Modes.writer({
                axis: axis,
                // La passe prend la consigne : la vitesse jouée est celle du transport, pas la courbe
                // qu'elle remplace.
                onArm: function () {
                    origin = writer.mode();
                    samples = [];
                    axis.takeSetpoint();
                    sample();
                },
                onDisarm: function (start, end) {
                    var read = samples || [];
                    samples = null;
                    axis.releaseSetpoint();
                    send(start, end, read);
                },
            });
        }
        function release() { pressed = false; if (writer) writer.release(); }
        function press() { pressed = true; }
        global.addEventListener('pointerdown', press, true);
        global.addEventListener('pointerup', release, true);
        global.addEventListener('pointercancel', release, true);
        if (axis && axis.subscribe) axis.subscribe(function (st) {
            if (st.reason === 'rate' || st.reason === 'setpoint') sample();
            if (st.reason !== 'setpoint' || !lane) return;
            if (mode() === 'read') {
                // La consigne du transport prend la main : la piste passe en Off, sa courbe gardée.
                var held = lane;
                post(held.key, { gesture: 'mode', set: { mode: 'off' } }).then(function (done) {
                    if (!done || held !== lane) return;
                    held.setting.mode = 'off';
                    driver.update(held, keys);
                });
                if (global.WamaApp && global.WamaApp.toast) {
                    global.WamaApp.toast('Vitesse : la consigne du transport prend la main — la courbe passe en Off', 'info');
                }
            } else if (writer && writer.mode()) {
                writer.touch();
                // Une commande d'un instant (une liste, un pas) : une valeur à cet instant en Touch.
                if (!pressed) writer.release();
                // À l'arrêt, rien ne s'écrit : la courbe garde la main.
                if (writer.armedAt() == null) axis.releaseSetpoint();
            }
        });
        var driver = {
            update: function (next, given) {
                lane = next || null;
                keys = given || [];
                var m = mode(), out = m === 'off' ? [] : keys;
                if (writer) writer.setMode(Modes.MODES.indexOf(m) >= 0 ? m : '');
                var said = out.length ? JSON.stringify([out, m]) : null;
                if (said === posed || !axis || !axis.setSpeedTrack) return;
                posed = said;
                axis.setSpeedTrack(out, owner, m);
            },
            useAct: function (fn) { act = fn || null; },
            destroy: function () {
                if (writer) writer.cancel();
                global.removeEventListener('pointerdown', press, true);
                global.removeEventListener('pointerup', release, true);
                global.removeEventListener('pointercancel', release, true);
                if (posed && axis && axis.setSpeedTrack) axis.setSpeedTrack([], owner);
                posed = null;
            },
        };
        return driver;
    }

    /** La ligne de la PISTE DE VITESSE parmi les pistes `lanes` (null sans elle). */
    function speedLaneOf(lanes) {
        return (lanes || []).filter(function (t) { return t && t.setting && t.setting.honoured === PLAYBACK; })[0] || null;
    }

    /** Ce que dit une piste lue EN PARTIE : où en est sa lecture, qu'elle s'est interrompue, ou
     *  qu'elle est trop longue pour tenir entière. */
    function partSaid(read) {
        if (read.progress != null) return 'lecture… ' + Math.round(read.progress * 100) + ' %';
        return read.windowed ? 'zoomer pour tout voir' : 'lecture interrompue';
    }

    /** Ce que la zone DIT de la COUPE de la face (`marks.cut` : `{hidden: [[début, fin], …],
     *  received}`, `ROUTE §10.7.14 ⑱`) : le temps que la card masque de ce fichier, et qui en
     *  tient compte — l'aperçu le saute toujours ; le traitement ne le reçoit pas quand l'app le
     *  déclare (`received`), sinon il lit encore le fichier entier, et c'est dit. '' sans masque. */
    function cutSaid(cut) {
        var hidden = (cut && cut.hidden) || [];
        // Réordonnée (`montage`, 2026-12-14) : l'aperçu enchaîne ce qui est gardé dans cet ordre.
        var ordered = !!(cut && cut.montage && cut.montage.length);
        if (!hidden.length && !ordered) return '';
        var total = hidden.reduce(function (sum, r) { return sum + (Number(r[1]) - Number(r[0])); }, 0);
        var head = hidden.length ? global.WamaDurations.duration(total) + ' masqué' : '';
        if (ordered) head += (head ? ', ' : '') + 'segments réordonnés';
        return 'Coupe : ' + head + ' — l\'aperçu '
            + (ordered ? (hidden.length ? 'le saute et ' : '') + 'enchaîne les segments dans cet ordre, '
                       : 'le saute, ')
            + (cut.received ? (ordered ? 'le traitement les reçoit ainsi.' : 'le traitement ne le reçoit pas.')
                            : 'le traitement de cette application lit encore le fichier entier.');
    }

    /** La demande des lignes d'une piste à la route de marques : la piste, la fenêtre montrée
     *  (`span` : `[début, fin]`), et `poll` quand la zone REDEMANDE — une piste en file qu'elle
     *  attend, une fenêtre qu'elle relit. Seule l'ouverture d'une piste relance une analyse en
     *  échec (la règle des pics fins de l'onde : un sondage ne relance rien). `offset` : la page
     *  SUIVANTE d'une piste, à partir de cette marque. */
    function query(key, span, again, offset) {
        return '?track=' + encodeURIComponent(key)
            + (span ? '&start=' + span[0] + '&end=' + span[1] : '') + (again ? '&poll=1' : '')
            + (offset ? '&offset=' + offset + '&limit=' + NEXT_PAGE : '');
    }

    /** La demande de la COPIE d'une piste de réglage (2026-12-13) : la route de marques, `clip=1`,
     *  la plage copiée quand il y en a une. */
    function clipQuery(key, span) {
        return '?track=' + encodeURIComponent(key) + '&clip=1'
            + (span ? '&start=' + span[0] + '&end=' + span[1] : '');
    }

    // ══ La brique ═══════════════════════════════════════════════════════════════════════════════

    function remembered() {
        try { return global.localStorage.getItem(PREFERENCE) === '1'; } catch (e) { return false; }
    }
    function remember(open) {
        try { global.localStorage.setItem(PREFERENCE, open ? '1' : '0'); } catch (e) { /* navigation privée */ }
    }

    /** Les pistes que l'utilisateur a choisi de montrer ou de retirer, par clé. */
    function chosenTracks() {
        try { return JSON.parse(global.localStorage.getItem(TRACKS_PREFERENCE)) || {}; } catch (e) { return {}; }
    }
    function rememberTrack(key, on) {
        try {
            var kept = chosenTracks();
            kept[key] = !!on;
            global.localStorage.setItem(TRACKS_PREFERENCE, JSON.stringify(kept));
        } catch (e) { /* navigation privée */ }
    }

    function mount(host, cfg) {
        cfg = cfg || {};
        var marks = cfg.marks || {};
        if (!host || !worth(marks) || !cfg.url || !global.WamaTimeline) return null;
        var rows = {}, reads = {}, shown = opening(marks, chosenTracks()), timeline = null, alive = true, windowTimer = null, span = null;
        var axis = null, chipSyncs = [];

        var root = el('div', 'wama-time-zone', { 'data-time-zone': '' });
        var head = el('button', 'wama-time-zone-head', { type: 'button', 'aria-expanded': 'false',
            title: 'Déplier la ligne de temps et choisir ses pistes' });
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
            text.textContent = headline(marks, rows);
            head.appendChild(caret); head.appendChild(text);
        }
        function redraw() { poseBars(); applySpeed(); if (timeline) timeline.redraw(); }
        /** Les MESURES de ce média, quand une piste qui les porte (`bars`) est montrée et lue
         *  entière : posées sur son axe comme ce qu'on y ENTEND (`setBeats(…, heard)`) — ce qui
         *  lit ses temps et ses mesures les suit (le métronome, la consigne de tempo) ; retirées
         *  quand la piste ne l'est plus, et quand la zone est détruite (la visionneuse) — sous
         *  l'aperçu, elles partent avec l'axe que la face lâche. Reposées seulement quand leur
         *  lecture a changé ; repliée, la zone les laisse. */
        var barsPosed = {};
        function poseBars() {
            if (!axis || !axis.setBeats || !global.WamaAxis.barBeats) return;
            marks.tracks.forEach(function (t) {
                if (!t.bars) return;
                var read = rows[t.key] || {}, owner = 'time-zone:' + t.key;
                // Entière seulement : une piste lue par FENÊTRE n'en tient qu'une partie.
                var entries = isShown(marks, shown, t, rows) && !read.partial && !read.windowed
                    && read.entries && read.entries.length
                    ? read.entries : null;
                if (barsPosed[owner] === entries || (!entries && !barsPosed[owner])) return;
                barsPosed[owner] = entries;
                axis.setBeats(entries ? global.WamaAxis.barBeats(barsOf(entries)) : null,
                              'les mesures « ' + t.label + ' »', owner, true);
            });
        }
        /** Les pistes montrées et pas encore demandées se lisent ; les pastilles le disent. Rappelé
         *  quand une lecture a changé le niveau montré par défaut (`levelOf`). */
        function readShown() {
            marks.tracks.forEach(function (t) {
                if (!reads[t.key] && isShown(marks, shown, t, rows)) read(t.key);
            });
            chipSyncs.forEach(function (sync) { sync(); });
        }
        /** La COUPE de la face, telle que le serveur vient de la dire : l'axe du média la saute,
         *  et la zone dit ce qu'elle masque et qui en tient compte. */
        /** La PISTE DE VITESSE de la card sur l'axe du média, par son PILOTE (`speedDriver` : le mode
         *  de la piste, la consigne du transport) — celui que l'aperçu a créé avant la zone
         *  (`cfg.speedDriver`, sous le même nom, 'time-zone'), sinon le sien ; ses gestes passent par
         *  la zone, qui relit la ligne. Reposée quand ses images clés ou son mode ont changé, retirée
         *  avec la zone. */
        var speed = null;
        function applySpeed() {
            if (!axis || !axis.setSpeedTrack) return;
            if (!speed) {
                speed = cfg.speedDriver || speedDriver({ axis: axis });
                speed.useAct(marks.edit_url ? act : null);
            }
            speed.update(speedLaneOf(marks.tracks), speedKeysOf(marks.tracks, rows));
        }
        function applyCut() {
            // La coupe et, quand une piste a été réordonnée, l'ORDRE où l'axe enchaîne ce qu'elle
            // garde (`montage`, 2026-12-14).
            if (axis && axis.setCut) axis.setCut((marks.cut && marks.cut.hidden) || [], marks.cut && marks.cut.montage);
            cutLine.textContent = cutSaid(marks.cut);
            cutLine.hidden = !cutLine.textContent;
        }

        function ask(path) {
            return fetch(cfg.url + path, { credentials: 'same-origin' }).then(function (r) { return r.json(); });
        }
        /** La lecture n'est plus attendue : la face est partie, ou la piste a été relue depuis. */
        function stale(key, turn) { return !alive || root.isConnected === false || reads[key] !== turn; }

        /** Les pages SUIVANTES d'une piste, jusqu'à la dernière (`entries` : ce qui est lu). La ligne
         *  se complète au fil des pages — sauf une ligne RELUE (après un geste), gardée telle
         *  quelle jusqu'à ce que sa remplaçante soit entière (`quiet`). */
        function readOn(key, turn, entries, offset, row, quiet) {
            function put(more) { rows[key] = Object.assign({}, row, { entries: entries }, more); redraw(); }
            if (!quiet) put({ partial: true, progress: row.total ? entries.length / row.total : 0 });
            return ask(query(key, null, true, offset)).then(function (d) {
                if (stale(key, turn)) return null;
                if (!d.marks || !d.marks.length) throw new Error(d.error || 'page vide');
                entries = entries.concat(d.marks);
                if (d.next_offset != null) return readOn(key, turn, entries, d.next_offset, row, quiet);
                put({ partial: false });
                return null;
            }).catch(function () { if (!stale(key, turn)) put({ partial: true }); });
        }

        /** Lit les lignes d'une piste : entière, de page en page ; par la fenêtre montrée (`span`)
         *  quand elle est trop longue. Une analyse en file se redemande. Rend la promesse de la
         *  lecture faite. */
        function read(key, span, tries) {
            // Une face remplacée emporte sa zone : plus rien ne se relit pour elle.
            if (!alive || root.isConnected === false) return Promise.resolve();
            var turn = reads[key] = (reads[key] || 0) + 1;
            return ask(query(key, span, !!span || (tries || 0) > 0))
                .then(function (d) {
                    if (stale(key, turn)) return null;
                    var kept = rows[key] || {};
                    if (d.error) { rows[key] = { error: d.error }; readShown(); redraw(); return null; }
                    if (d.status && !d.marks) {
                        rows[key] = { status: d.status };
                        readShown();
                        redraw();
                        if (d.status === 'pending' && (tries || 0) < PENDING_TRIES) {
                            setTimeout(function () { read(key, span, (tries || 0) + 1); }, PENDING_POLL_MS);
                        }
                        return null;
                    }
                    // Trop de marques pour la page entière : la piste se lit par FENÊTRE, et dit
                    // qu'elle n'est pas entière tant que la fenêtre en tient davantage.
                    var more = d.next_offset != null;
                    var windowed = kept.windowed || (!span && more && d.total > WHOLE_LIMIT);
                    var row = { windowed: windowed, edited: d.edited || 0, total: span ? kept.total : d.total };
                    var rest = more && !windowed;
                    if (!rest) rows[key] = Object.assign({ entries: d.marks || [], partial: more }, row);
                    marks.tracks.forEach(function (t) {
                        if (t.key === key && !span) { t.count = d.total; delete t.status; }
                    });
                    // La piste d'un fichier vient avec la coupe de ce fichier (après un geste :
                    // celle qu'il vient de faire).
                    if (d.cut) { marks.cut = d.cut; applyCut(); }
                    title();
                    readShown();
                    redraw();
                    return rest ? readOn(key, turn, d.marks, d.next_offset, row, !!kept.entries) : null;
                })
                .catch(function () {
                    if (!stale(key, turn)) { rows[key] = { error: true }; readShown(); redraw(); }
                });
        }

        /** POSE un geste de la card sur la piste `key` (`body` : ce que dit la vue, `offered`) :
         *  l'écriture commune d'un réglage (`WamaApp.postSettings` — le refus du serveur est dit),
         *  puis la ligne RELUE telle que la card la montre. Promesse de vrai, faux si refusé. */
        function act(key, body) {
            var App = global.WamaApp;
            if (!App || !App.postSettings) return Promise.resolve(false);
            return App.postSettings(marks.edit_url, JSON.stringify(Object.assign({ track: key }, body)),
                                    body.gesture === 'extract' ? extracted : null)
                .then(function (done) {
                    if (!done) return false;
                    // Une extraction ne change pas la piste : la card née est dite (`extracted`).
                    if (body.gesture === 'extract') return true;
                    // Le MODE d'une piste de réglage est dans l'index de la face : il y suit le geste.
                    if (body.gesture === 'mode' && body.set) {
                        marks.tracks.forEach(function (t) {
                            if (t.key === key && t.setting) t.setting.mode = body.set.mode;
                        });
                    }
                    return Promise.all([reread(key), recount()]).then(function () { return true; });
                });
        }

        /** La card NÉE d'une extraction de segments (`media_marks.extract_segments`) : la file la
         *  montre et la met en avant, comme la copie d'une card (⧉, `queue-actions.js`) ; hors d'une
         *  file, la page le dit. Le temps que la piste ne couvre pas reste dans la card : dit aussi. */
        function extracted(data) {
            var D = global.WamaDurations, gaps = (data && data.uncovered) || [];
            var many = ((data && data.segments) || []).length;
            var said = (data.existing ? 'Card déjà extraite de ' + (many > 1 ? 'ces segments' : 'ce segment')
                                      : 'Card créée' + (many > 1 ? ', ' + many + ' segments gardés' : ''))
                + ' (n° ' + data.card + ')'
                + (gaps.length && D ? ' — ' + gaps.length + ' passage(s) hors des segments restent dans la card' : '');
            if (global.WamaApp && global.WamaApp.toast) global.WamaApp.toast(said, gaps.length ? 'warning' : 'success');
            if (global.WamaQueue && global.WamaQueue.markFocus && document.querySelector('.wama-card[data-id]')) {
                global.WamaQueue.markFocus(data.card, false);
                global.location.reload();
            }
        }

        /** La COPIE de la piste de réglage `key` (`setting_tracks.clip_of`) — toute la piste, ou de
         *  `span[0]` à `span[1]` : la promesse de la copie, rejetée avec la raison du serveur. */
        function copyOf(key, span) {
            return ask(clipQuery(key, span)).then(function (d) {
                if (!d || !d.clip) throw new Error((d && d.error) || 'copie vide');
                return d.clip;
            });
        }

        /** Relit la ligne d'une piste — une piste lue par fenêtre, par la fenêtre montrée. */
        function reread(key) {
            var kept = rows[key] || {};
            return read(key, kept.windowed ? span : null);
        }

        /** RECOMPTE ce que chaque piste peut défaire et rétablir (`history`), lu à l'historique de la
         *  card (`history_url`, `targets`). Rend la promesse des clés dont le compte a changé. */
        function recount() {
            if (!marks.history_url) return Promise.resolve([]);
            return fetch(marks.history_url + '?limit=1', { credentials: 'same-origin' })
                .then(function (r) { return r.json(); })
                .then(function (d) {
                    var targets = (d && d.targets) || {}, changed = [];
                    // …et la card ENTIÈRE (« Tout défaire » / « Tout rétablir » de la barre).
                    var before = marks.history_card;
                    marks.history_card = { undo: (d && d.undo) || 0, redo: (d && d.redo) || 0, total: (d && d.total) || 0 };
                    // L'historique de la card a bougé ICI (un geste, un pas) : les autres vues de la
                    // même card le relisent — la liste des gestes du volet (`brick-card-history.js`).
                    if (before && JSON.stringify(before) !== JSON.stringify(marks.history_card)) {
                        document.dispatchEvent(new CustomEvent('wama:card-history',
                            { detail: { url: marks.history_url, from: root } }));
                    }
                    marks.tracks.forEach(function (t) {
                        if (!t.history) return;
                        var line = targets[t.key] || {}, now = { undo: line.undo || 0, redo: line.redo || 0 };
                        if (now.undo !== t.history.undo || now.redo !== t.history.redo) changed.push(t.key);
                        t.history = now;
                    });
                    redraw();
                    return changed;
                })
                .catch(function () { return []; });
        }

        /** DÉFAIT ou RÉTABLIT dans l'historique de la card (`body` : `{action, count, every}`) — le
         *  dernier geste de la piste `key`, de la card entière quand `key` est vide (Ctrl+Z) — par
         *  l'écriture commune (`WamaApp.postSettings` : un refus se dit, le geste d'un autre compte se
         *  confirme), puis relit les pistes dont le compte a changé. Promesse de vrai, faux si refusé. */
        function step(key, body) {
            var App = global.WamaApp;
            if (!App || !App.stepHistory || !marks.history_url) return Promise.resolve(false);
            return App.stepHistory(marks.history_url, Object.assign({ target: key || '' }, body))
                .then(function (done) {
                    if (!done) return false;
                    return recount().then(function (changed) {
                        return Promise.all(changed.filter(function (k) { return rows[k]; }).map(reread));
                    }).then(function () { return true; });
                });
        }

        function chip(track) {
            var b = el('button', 'btn btn-sm wama-time-zone-chip', { type: 'button', 'data-track': track.key });
            var said = note(track);
            b.textContent = track.label + (track.count != null ? ' ' + track.count : '');
            b.title = said ? track.label + ' — ' + said : 'Montrer ou retirer la ligne « ' + track.label + ' »';
            b.disabled = !readable(track);
            function sync() {
                var on = isShown(marks, shown, track, rows);
                b.classList.toggle('active', on);
                b.setAttribute('aria-pressed', on ? 'true' : 'false');
                return on;
            }
            sync();
            chipSyncs.push(sync);
            b.addEventListener('click', function () {
                shown[track.key] = !isShown(marks, shown, track, rows);
                rememberTrack(track.key, shown[track.key]);
                readShown();
                redraw();
            });
            return b;
        }

        function build() {
            axis = cfg.axis ? cfg.axis() : null;
            if (!axis) return false;
            applyCut();
            applySpeed();
            // Le média a DÉJÀ son transport (`cfg.transport`) : sa boucle et son métronome sont là,
            // la zone ne les répète pas (2026-12-08) ; sans transport, elle les porte.
            var transported = typeof cfg.transport === 'function' ? !!cfg.transport() : !!cfg.transport;
            timeline = global.WamaTimeline.mount(view, {
                axis: axis,
                options: { wave: false, overview: true, zoom: true, loop: !transported, checks: true,
                           window: 'all', minView: 0.5, wheel: 'ctrl' },
                tracks: function () { return lanes(marks, shown, rows); },
                duration: function () { return extentOf(marks, cfg.duration, rows); },
                // Les gestes ne s'offrent qu'à qui l'aperçu a dit où les poser.
                act: marks.edit_url ? act : null,
                // COPIER une piste de réglage (2026-12-13) : la voir suffit — sa copie, dite par la
                // route de marques (`clip=1`), toute la piste ou la plage `span`.
                copy: copyOf,
                // …et défaire / rétablir, à qui l'aperçu a dit où est l'historique de la card.
                step: marks.history_url ? step : null,
                // Ce que la card ENTIÈRE peut défaire et rétablir (relu par `recount`).
                cardHistory: function () { return marks.history_card || null; },
                // Une card extraite d'un segment peut-elle être FILLE de celle-ci (`media_marks`) ?
                extractChildren: function () { return !!marks.extract_children; },
                // La barre d'outils de la vue est rangée dans la barre de la zone, hors de son hôte :
                // les touches de la vue valent dans tout le corps de la zone.
                keyRoot: body,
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
            // Le MÉTRONOME de ce média (2026-12-06, Fabien : « une brique à part […] synchronisée via
            // la ligne de temps ») : son panneau, sur l'axe de la face — pour un média SANS transport
            // (`cfg.transport`) ; il bat les mesures que la zone y pose, quel que soit qui le montre.
            if (!transported && global.WamaMetronome && global.WamaMetronome.menu) {
                bar.appendChild(global.WamaMetronome.menu(axis, { attr: 'data-time-zone-metronome', name: '' }));
            }
            marks.tracks.forEach(function (t) { chips.appendChild(chip(t)); });
            bar.appendChild(chips);
            readShown();
            // Les comptes de la card entière : une lecture à l'ouverture, puis après chaque pas.
            if (marks.history_url) {
                recount();
                // Un pas fait AILLEURS sur la même card (la brique de l'historique du volet, une page
                // d'édition) : la zone recompte et relit les pistes qu'il a touchées.
                document.addEventListener('wama:card-history', function (e) {
                    if (!e.detail || e.detail.url !== marks.history_url || e.detail.from === root || !root.isConnected) return;
                    recount().then(function (changed) {
                        return Promise.all(changed.filter(function (k) { return rows[k]; }).map(reread));
                    });
                });
            }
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
                // La face part : ses mesures quittent l'axe (`poseBars`).
                Object.keys(barsPosed).forEach(function (owner) {
                    if (barsPosed[owner] && axis) axis.setBeats(null, '', owner);
                });
                barsPosed = {};
                // … et sa vitesse : l'axe reprend la vitesse choisie.
                if (speed) speed.destroy();
                else if (cfg.speedDriver) cfg.speedDriver.destroy();
                speed = null;
                if (root.parentNode) root.parentNode.removeChild(root);
            },
        };
    }

    global.WamaTimeZone = {
        mount: mount,
        worth: worth, mainOf: mainOf, levelOf: levelOf, headline: headline, lanes: lanes, note: note,
        extentOf: extentOf, readable: readable, query: query, clipQuery: clipQuery, cutSaid: cutSaid,
        isShown: isShown, opening: opening, readUntil: readUntil, barsOf: barsOf,
        speedKeysOf: speedKeysOf, speedLaneOf: speedLaneOf, speedModeOf: speedModeOf, speedDriver: speedDriver,
        PLAYBACK: PLAYBACK, SPEED_OWNER: SPEED_OWNER,
    };
})(window);
