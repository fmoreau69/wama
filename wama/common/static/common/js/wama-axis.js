/**
 * wama-axis.js — L'AXE DE TEMPS PARTAGÉ (chantier « preview globale + transport commun »,
 * `WAMA_APP_GENERATION_ROUTE.md §F3b`, né le 2026-10-15 avec la page d'édition de la partition
 * du composer ; spécification cible : `WAMA_DATA_WORLD.md §2` et §5, le magnéto de BIND, et §5bis).
 *
 * Le constat de la cartographie du 2026-10-01 : aucun transport de WAMA n'avait d'objet AXE —
 * chacun prenait un élément média pour source de vérité et appelait ses vues lui-même. Ici
 * l'axe EST la vérité : le magnéto (`wama-transport.js`, le clavier) lui envoie des
 * COMMANDES, les vues s'y ABONNENT et ne se parlent jamais. La synchronisation est une
 * conséquence du graphe d'observateurs, comme dans `Magneto.m`.
 *
 * L'AXE EST LA SEULE HORLOGE (décision de Fabien, 2026-11-02 — le modèle de BIND, où `TimerTrip`
 * avance seul et où le lecteur vidéo n'est qu'un observateur). Il avance en secondes réelles,
 * `temps + écoulé × vitesse` (`TimerTrip.m:354`), sans rien connaître des cadences de ce qui s'y
 * synchronise, et ne dépend de rien : ni d'un média, ni d'une donnée. Jusqu'à cette date, un média
 * qui jouait en avant DEVENAIT l'horloge — « média maître » : une session sans média, plusieurs
 * médias sur un axe ou une durée propre à l'axe étaient impossibles.
 *
 * Un MÉDIA est un SUIVEUR (`attach`, autant qu'il en faut, un `offset` chacun) : il joue lui-même
 * (la lecture reste audible) à la vitesse de l'axe, et l'axe le RECALE en deux niveaux — un petit
 * écart se rattrape par une vitesse à peine corrigée (le navigateur garde la hauteur du son), un
 * grand par un repositionnement. Les deux seuils sont des RÉGLAGES (`SYNC`, `create({sync})`,
 * `attach(el, {sync})`). En arrière, en deçà de `MEDIA_MIN_RATE` ou au-delà de `MEDIA_MAX_RATE`, il se tait et l'axe le recale
 * à intervalles — la lecture arrière silencieuse de l'éditeur du transcriber. EN ARRIÈRE, un média
 * qui DÉCLARE un lecteur à rebours (`attach(el, {reverse})`, `wama-reverse-audio.js`) se fait
 * ENTENDRE à l'envers (2026-11-18, décision de Fabien : « je veux entendre le son à l'envers en
 * lecture inversée. C'est un moyen de se repérer dans l'audio de la même façon qu'en avant en plus
 * de voir la forme d'onde […] tous les logiciels audiovisuels lisent l'audio à reculon ») ; les
 * autres restent muets. Un geste fait sur le
 * média lui-même (son bouton, un clic dans son onde) est une COMMANDE à l'axe, jamais une horloge.
 * Un média qui JOUE et attend ses données (tampon vide, positionnement en cours) RETIENT l'axe :
 * l'axe s'arrête avec lui, les autres suiveurs se taisent là où ils sont, et tout repart quand
 * il peut jouer (décision de Fabien, 2026-11-08). L'axe courait avant : sur un lien plus lent que
 * la vidéo, il la repositionnait plus loin, elle repartait en chargement — image figée 73 % du
 * temps à 8 Mbit/s pour une vidéo de 9,6 Mbit/s, contre 9 % au lecteur natif (banc de l'aperçu,
 * débit bridé). Il ne dépend toujours de rien : un média qui refuse de jouer, n'a pas encore ses
 * métadonnées, est fini, ou ne reçoit plus rien depuis `SYNC.hold` secondes ne le retient pas.
 * ⚠ Une surcouche dessinée SUR un média suit l'image que ce média affiche (`el.currentTime`), pas
 * l'axe : un cadre de détection doit tomber sur l'image montrée.
 *
 * Une VUE de donnée montre l'échantillon le plus PROCHE du temps de l'axe (BIND n'interpole jamais,
 * `WAMA_DATA_WORLD §3`). L'axe bat au rythme de l'écran, quelle que soit la cadence des données
 * (2 000 Hz ne demandent pas 2 000 battements) ; ce qui s'y pose DÉCLARE sa cadence (`cadence(hz)`,
 * `attach(el, {fps})`), et le PAS (`step`) est celui de la plus fine. Sous charge, il espace ses
 * avis aux abonnés, jamais la justesse du temps (`TimerTrip.m:369-376` : au-delà de 80 % du temps
 * d'une image, un avis sur deux, puis sur trois… ; sous 20 %, il revient).
 *
 *   var axis = WamaAxis.create({duration: 0});
 *   var off  = axis.subscribe(function (s) { … s.time, s.duration, s.playing, s.rate, s.reason });
 *   var drop = axis.attach(audioElement, {offset: 0});   // un suiveur ; `drop()` le détache
 *   axis.attach(video, {toggle: true});            // + un clic sur l'image = lecture/pause
 *   axis.play(); axis.pause(); axis.toggle(); axis.seek(12.5); axis.jump(-5);
 *   axis.seek(83, 'goto');                         // un temps NOMMÉ : les vues le montrent
 *   axis.playFrom(20);                             // écouter depuis : le shuttle se rend
 *   axis.setSpeed(1.5);                            // la vitesse CHOISIE (avant), celle de la lecture
 *   axis.setSpeedTrack(images_clés);               // la PISTE DE VITESSE : × la valeur au temps source
 *   axis.shuttle(-2);                              // un cran de shuttle : 0 = arrêt, < 0 = arrière
 *   var gone = axis.cadence(2000); axis.step(1);   // un échantillon plus loin (0,5 ms)
 *   axis.setSelection([[12, 18], [40, 52]]);       // les plages choisies sur une vue (des segments)
 *   axis.editSelection([[12, 18]], [[60, 64]]);    // en RETIRER, en AJOUTER (plusieurs pistes, des mesures)
 *   axis.barSpan(41.2, 'vue-a');                   // la MESURE où tombe un temps : [début, fin]
 *   axis.setLoop(true); axis.toggleLoop();         // EN BOUCLE : la sélection, sinon tout l'axe (Maj+L)
 *   axis.setCut([[20, 31]]);                       // la COUPE : des plages que la lecture saute
 *   axis.setBeats([{t: 0.8, down: true}, …], 'partition'); axis.beats(10, 12);   // les TEMPS
 *   axis.setTempo({bpm: 96, perBar: 3}); axis.toggleMetronome();   // MÉTRONOME (Maj+M)
 *   axis.nudgeTempo(+1); axis.tempoTarget();       // CONSIGNE DE TEMPO (U/O, Maj ±5, I, Alt+I : mesure)
 *   axis.setBeats(grille, 'A', 'vue-a', true); axis.measures('vue-b');   // les MESURES de ce qu'on entend
 *   axis.step(1); axis.stepBar(-1);                // temps posés : un TEMPS plus loin, une MESURE avant (, . ; Alt)
 *   axis.bindKeys({jump: 5});                      // Espace, ←/→, Début/Fin (+ J/K/L par WamaShuttle)
 *   var keys = axis.keys({shuttle: WamaShuttle.forAxis(axis)});   // les mêmes, SANS inscription :
 *   keys.handle(e); keys.release();                // une couche du clavier les passe (la visionneuse)
 *
 * L'APERÇU (2026-11-05) : chaque vidéo qu'il montre suit un axe (`WamaMediaPreview.playOnAxis`),
 * les deux de Comparer le même ; leurs contrôles NATIFS restent — lecture, pause, position et
 * VITESSE choisies dessus sont des commandes à l'axe. (Une vidéo seule a depuis le 2026-11-16 la
 * bande fine du transport, et le clic sur l'image par son attache, `toggle`.)
 *
 * VITESSE ET SHUTTLE (2026-10-20, portage de l'éditeur du transcriber) : la vitesse choisie et le
 * cran du shuttle sont deux choses. Le shuttle l'emporte tant qu'il est engagé (`shuttling`) ;
 * l'arrêter (K), ou Espace pendant qu'il tourne, ou la lecture arrière qui touche le début, le
 * DÉSENGAGE et rend la vitesse choisie — l'axe repassait à ×1, et le sélecteur de vitesse du
 * cam_analyzer avait le défaut inverse (matrice de parité, `§F3b`).
 *
 * Ce qu'il ne fait PAS encore (la matrice de parité de `§F3b` le dit, ligne par ligne) : la
 * position persistée. Le cam_analyzer n'est pas porté : contrainte de Fabien (19/08), « ne rien
 * casser ».
 */
(function (global) {
    'use strict';

    /** Au-delà, un <audio> coupe le son (Chrome) : le média se tait, l'axe le recale. */
    var MEDIA_MAX_RATE = 4;
    /** En deçà, un son ne s'écoute plus (on l'épelle) : le média se tait, l'axe le recale
     *  (2026-12-14, Fabien : « une vitesse trop basse pour de l'audio ne rend rien »). */
    var MEDIA_MIN_RATE = 0.25;
    /** Les vitesses qu'une PISTE DE VITESSE peut donner — celles du réglage commun
     *  (`setting_tracks.playback_param`, gardées égales par `tests_surfaces`) : 1/100 à 100
     *  (2026-12-14, Fabien : « les pas fins et les limites larges » — un signal du monde Data se lit
     *  à n'importe quelle vitesse). L'axe les suit toutes ; un média ne joue lui-même qu'entre
     *  `MEDIA_MIN_RATE` et `MEDIA_MAX_RATE` (`mediaPlaysAt`), ailleurs il se tait et l'axe le recale. */
    var SPEED_BOUNDS = [0.01, 100];
    /** Un média joue-t-il lui-même à la vitesse `r` (son audible) ? */
    function mediaPlaysAt(r) { return r >= MEDIA_MIN_RATE && r <= MEDIA_MAX_RATE; }
    /** Un média qui se tait n'est recalé qu'à cet intervalle (pas une tempête de seeks). */
    var SEEK_EVERY_MS = 90;
    /** Le recalage d'un suiveur, en secondes (des RÉGLAGES — Fabien, 2026-11-02) : sous
     *  `tolerance`, rien ; jusqu'à `reseek`, un RATTRAPAGE à vitesse FIXE (± `maxNudge`, 5 %) tenu
     *  jusqu'à ce que l'écart s'annule ; au-delà, un repositionnement. L'écart est LISSÉ (`smoothing`) :
     *  `currentTime` avance par paliers. ⚠ Mesuré sur une card réelle (composer #880, 2026-11-02) :
     *  une vitesse corrigée en proportion de l'écart changeait à chaque battement, chaque changement
     *  coûtait au lecteur, et l'audio restait ~30 ms derrière en jouant à ×1,03 en permanence ; à
     *  vitesse fixe, la vitesse ne change que deux fois par rattrapage. `hold` : un média qui attend
     *  ses données retient l'axe tant qu'il en reçoit, au plus `hold` secondes sans rien recevoir. */
    var SYNC = { tolerance: 0.02, reseek: 0.15, maxNudge: 0.05, smoothing: 0.3, hold: 5 };
    /** `readyState` : les métadonnées sont là (le média existe) ; l'image À VENIR est là (il joue). */
    var HAVE_METADATA = 1, HAVE_FUTURE_DATA = 3;
    /** Un `play` / `pause` du média dans ce délai après que l'axe l'a demandé est le sien (les
     *  événements du média arrivent après coup ; une lecture refusée n'en envoie aucun). */
    var OWN_EVENT_MS = 500;
    /** Le pas quand rien n'a déclaré sa cadence. */
    var DEFAULT_STEP = 1 / 30;
    /** Les avis aux abonnés s'espacent au plus jusqu'à un sur `MAX_SKIP` images. */
    var MAX_SKIP = 6;
    /** Les touches du magnéto PAR DÉFAUT, `{touche: action}` — celles que la brique déclare au
     *  registre (`surfaces.py`, `media_transport.shortcuts`, tenues égales par `BrickShortcutsTest`).
     *  Une touche se dit par sa position (`KeyJ`) ou par son caractère (`,`). Une page ou un compte
     *  les SURCHARGE par le nom de l'action (`WamaKeys.remap`, `WAMA_VOLETS §3-ter`). */
    var TRANSPORT_KEYS = {
        'Ctrl+Space': 'toggle_always', 'Space': 'toggle',
        // Les flèches sont en TEMPS, du plus fin au plus large (défauts validés par Fabien le
        // 2026-11-12, posés le 15) : seules un pas de l'axe, Ctrl 1 s, Maj un saut, Alt six sauts.
        'ArrowLeft': 'nudge_back', 'ArrowRight': 'nudge_forward',
        'Ctrl+ArrowLeft': 'jump_back_short', 'Ctrl+ArrowRight': 'jump_forward_short',
        'Shift+ArrowLeft': 'jump_back', 'Shift+ArrowRight': 'jump_forward',
        'Alt+ArrowLeft': 'jump_back_far', 'Alt+ArrowRight': 'jump_forward_far',
        'Home': 'start', 'End': 'end',
        'KeyJ': 'reverse', 'KeyK': 'stop', 'KeyL': 'forward',
        // Le PAS : deux TOUCHES voisines, sans Maj (2026-12-06, Fabien : « je parle des touches, pas
        // des symboles ») — `,` et `.` en QWERTY, `,` et `;` en AZERTY, où le point demande Maj+;.
        // Dites par le caractère produit, `;` avance donc aussi en QWERTY, où rien d'autre ne le lit.
        ',': 'step_back', '.': 'step_forward', ';': 'step_forward',
        // Le pas en MUSIQUE (2026-12-06, décision de Fabien : « on reste sur ta recommandation ») :
        // ces touches vont d'un TEMPS dès qu'une vue a posé ceux de ce qu'on joue (`step`), avec Alt
        // d'une MESURE ; les PARTIES restent à Alt+↑/↓ de la liste de segments. Alt et non Maj :
        // Maj+, donne `?` et Maj+; le point (la touche se lit au caractère produit).
        'Alt+,': 'bar_back', 'Alt+.': 'bar_forward', 'Alt+;': 'bar_forward',
        // La lecture EN BOUCLE (2026-11-26) : Maj+L, à côté du L de la lecture avant.
        'Shift+KeyL': 'loop',
        // Le MÉTRONOME (2026-12-05) : Maj+M, dit par son CARACTÈRE — la place de M change entre
        // AZERTY et QWERTY, et `KeyM` est la virgule d'un clavier AZERTY.
        'Shift+m': 'metronome',
        // La CONSIGNE DE TEMPO (2026-12-05, Fabien : « l'équivalent [de J/K/L] pour le contrôle du
        // tempo », proposition A) : U / O un bpm (1 % sans tempo connu), Maj cinq, I le tempo
        // d'origine, Alt+I la vitesse fixe ou le tempo fixe, T taper le tempo. Dites
        // par leur POSITION : U, I, O et T sont à la même place en AZERTY et en QWERTY.
        'KeyU': 'tempo_down', 'KeyO': 'tempo_up',
        'Shift+KeyU': 'tempo_down_more', 'Shift+KeyO': 'tempo_up_more',
        'KeyI': 'tempo_reset', 'Alt+KeyI': 'tempo_mode',
        'KeyT': 'tap_tempo',
    };
    /** Le tempo d'un axe sans grille de temps (2026-12-05, décision de Fabien : « Tempo réglable »)
     *  et ses bornes : celles d'un métronome mécanique, et les mesures qu'on écrit. */
    var DEFAULT_TEMPO = { bpm: 120, perBar: 4 };
    var TEMPO_BOUNDS = { bpm: [20, 300], perBar: [1, 12] };
    /** Les vitesses qu'une CONSIGNE DE TEMPO peut demander : celles où un morceau s'entend
     *  (`mediaPlaysAt`) — au-delà, les médias se taisent ; en deçà d'un quart, on l'épelle. */
    var TEMPO_SPEED = [MEDIA_MIN_RATE, MEDIA_MAX_RATE];
    /** Les modes d'une piste de vitesse où la COURBE MÈNE (`setSpeedTrack(…, mode)`) : la lecture et
     *  les modes d'écriture — ceux de `WamaWriteModes.MODES`, lus à l'appel (chargé après l'axe), qui
     *  sont ceux du serveur (`utils/setting_tracks.AUTOMATION_MODES`) ; les autres la multiplient. */
    var CURVE_READS = 'read';
    function curveMode(mode) {
        var writes = global.WamaWriteModes && global.WamaWriteModes.MODES;
        return mode === CURVE_READS || !!(writes && writes.indexOf(mode) >= 0);
    }
    /** Les deux façons de tenir une consigne (2026-12-05, décision de Fabien : « a par défaut et b
     *  en option ») : `ratio`, une vitesse fixe (consigne = tempo d'origine × vitesse — un morceau
     *  joué en direct garde ses respirations) ; `bar`, le tempo de la consigne à CHAQUE mesure (la
     *  vitesse change à chaque barre pour que toutes durent ce que la consigne demande). */
    var TEMPO_MODES = ['ratio', 'bar'];
    /** La source « tempo réglé » d'un métronome qui la CHOISIT même quand une grille est posée
     *  (`axis.beats(from, to, TEMPO_SOURCE)`, 2026-12-06) — une clé de grille ne commence jamais
     *  par `#` (celles des vues sont des noms). */
    var TEMPO_SOURCE = '#tempo';
    /** Le temps d'une image (ms) : le budget d'un avis. Pas l'écart mesuré entre deux battements,
     *  qui contient déjà le temps passé chez les abonnés — un abonné lent n'y paraîtrait jamais lent. */
    var FRAME_MS = 1000 / 60;

    function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

    /** `m:ss` (`h:mm:ss` au-delà d'une heure), `.d` en option — l'horloge commune
     *  (`WamaDurations.clock`, 2026-11-19 : elle était réécrite ici). */
    function formatTime(seconds, tenths) {
        return global.WamaDurations.clock(Number(seconds) || 0, 's', tenths ? 1 : 0);
    }

    /** `1:23.4`, `1:23,4`, `83.4`, `1:02:03` → secondes ; null si illisible. */
    function parseTime(text) {
        var parts = String(text || '').trim().replace(/,/g, '.').split(':');
        if (!parts[0] && parts.length === 1) return null;
        var total = 0;
        for (var i = 0; i < parts.length; i++) {
            var n = Number(parts[i]);
            if (!isFinite(n) || n < 0 || parts[i] === '') return null;
            total = total * 60 + n;
        }
        return total;
    }

    function create(opts) {
        opts = opts || {};
        var now = opts.now || function () {
            return (global.performance && global.performance.now) ? global.performance.now() : Date.now();
        };
        var frame = opts.frame || function (fn) {
            return global.requestAnimationFrame ? global.requestAnimationFrame(fn)
                : setTimeout(function () { fn(now()); }, 16);
        };
        var cancelFrame = opts.cancelFrame || function (id) {
            if (global.cancelAnimationFrame) global.cancelAnimationFrame(id); else clearTimeout(id);
        };
        var sync = Object.assign({}, SYNC, opts.sync || {});

        var s = { time: 0, duration: Number(opts.duration) || 0, playing: false, rate: 1,
                  speed: 1, shuttling: false, volume: 1, muted: false };
        /** La PISTE DE VITESSE (2026-12-07, `ROUTE §10.7` « appliquer ») : des images clés au format
         *  de la brique commune (`WamaSettingTrack`, jumeau de `utils/setting_tracks.py`), en temps
         *  SOURCE — celui de l'axe. La vitesse jouée vaut la vitesse choisie × la valeur de la piste
         *  au temps où l'on est (le « playrate envelope » de REAPER, la courbe de vitesse de Resolve),
         *  bornée aux vitesses du réglage commun (`SPEED_BOUNDS`). Vide : rien ne change.
         *  UNE piste par axe (2026-12-07, Fabien : « il n'y a qu'un temps de lecture ») : la dernière
         *  posée vaut, et seul celui qui l'a posée (`owner`) la retire — la règle de `setBeats`.
         *  `announced` : la vitesse jouée dite aux abonnés par la dernière raison `rate` — une rampe
         *  lente se compare à elle, pas à l'image précédente (elle ne bougerait jamais de 1 %).
         *  Le MODE de la piste (2026-12-10, décision de Fabien, `speedMode`) : posée en `read` (ou en
         *  écriture, `touch`/`latch`/`write`), la courbe MÈNE — la vitesse jouée est sa valeur, et la
         *  vitesse choisie n'y entre pas ; un geste sur la vitesse choisie prend alors la CONSIGNE
         *  (`setpointHeld`) : la courbe ne mène plus, la vitesse jouée est la choisie, et les abonnés
         *  reçoivent `setpoint` (qui a posé la piste décide de la suite : passer la piste en Off,
         *  écrire la passe). Posée sans mode (ou en `offset`), la courbe MULTIPLIE la vitesse choisie,
         *  comme avant — la vitesse choisie décale la courbe entière. */
        var speedKeys = [], speedOwner = '', speedWarned = false, announced = null;
        var speedMode = '', setpointHeld = false;
        var observers = [];
        var followers = [];
        var cadences = [];
        var loop = null, last = 0;
        var skip = 1, skipped = 0;
        /** La SÉLECTION de l'axe : des plages `[début, fin]` de SON temps, triées et sans
         *  chevauchement — posées par une vue (les segments choisis d'une piste), jamais lues dans
         *  une donnée. Et la lecture EN BOUCLE : elle parcourt la sélection, sinon tout l'axe. */
        var selection = [], looping = false;
        // CE QUI a produit la sélection, tel que la vue l'a dit (`setSelection(ranges, picks)`) :
        // opaque pour l'axe. Une autre vue montée sur un AUTRE axe du même média (la card, la
        // visionneuse, tout l'écran) reprend ainsi les segments choisis, pas seulement le temps.
        var picks = null;
        /** La COUPE de l'axe (2026-11-29) : des plages MASQUÉES `[début, fin]`, triées et sans
         *  chevauchement, que la lecture SAUTE quand elle y arrive. `within` : la plage masquée où
         *  le temps a été POSÉ (un clic sur un segment masqué, puis lecture) — celle-là se joue,
         *  jusqu'à ce que la lecture en sorte : on écoute ce qu'on a masqué en s'y plaçant. */
        var cut = [], within = -1;
        /** L'ORDRE DU MONTAGE (2026-12-14, `ROUTE §10.7.14 ⑳`) : ce que la coupe GARDE, en
         *  morceaux `[début, fin]` (une fin null : la fin du média) dans l'ordre où la lecture les
         *  ENCHAÎNE — posé par une vue quand une piste a été réordonnée (`setCut(…, montage)` : le
         *  serveur le calcule, `media_marks.montage_of`), vide sinon (l'ordre du temps). `piece` :
         *  le morceau où est le temps, -1 hors d'eux (posé dans une plage masquée). */
        var montage = [], piece = -1;
        /** Le TEMPS DU MONTAGE (2026-12-14, décision de Fabien : « monté par défaut + bascule ») :
         *  sous une coupe, le temps qu'on DIT (compteur, durée, curseur de position, « aller à ») est
         *  celui de ce qu'on regarde — les morceaux gardés, bout à bout, dans l'ordre joué ; l'axe,
         *  lui, reste au temps du fichier. `wholeFile` : la bascule qui revient au temps du fichier
         *  (voir les trous). La lecture saute ce qui est masqué dans les deux cas. */
        var wholeFile = false;
        /** Les TEMPS de l'axe (2026-12-05, le métronome — `ROUTE §10.7`) : une GRILLE `[{t, down}]`
         *  posée par une vue qui les connaît, sous SA clé et sous un nom (`setBeats` : la partition et
         *  ses repères de mesure, les temps joués d'un audio), sinon le TEMPO réglé, compté depuis 0 ; `down` est
         *  le premier temps d'une mesure. Et le métronome : allumé ou non — le son est une VUE
         *  (`wama-metronome.js`), l'axe ne joue rien. */
        var grids = [], tempo = Object.assign({}, DEFAULT_TEMPO), metronomeOn = false;
        /** La grille qui vaut : la DERNIÈRE posée de celles qui restent — chaque vue pose la sienne
         *  sous sa clé (deux partitions comparées sur un même axe), en retirer une rend la précédente. */
        function activeGrid() { return grids.length ? grids[grids.length - 1] : null; }
        /** La CONSIGNE DE TEMPO (2026-12-05, `ROUTE §10.7`) : le mode (`TEMPO_MODES`), la consigne
         *  tenue en mode `bar` (`heldTempo`, bpm ; null : aucune), la mesure où elle a été posée la
         *  dernière fois (`heldBar`), et le tempo réglé DONNÉ (`tempoGiven` : au champ, en tapant — les 120 bpm
         *  d'un axe neuf ne disent rien du morceau). `bars` : les mesures entendues, relues quand
         *  une grille change. */
        var tempoMode = 'ratio', heldTempo = null, heldBar = null, tempoGiven = false, bars;
        /** Le premier rang de `list` (`{t}` dans l'ordre) dont le temps dépasse `t`. */
        function after(list, t) {
            var a = 0, b = list.length;
            while (a < b) { var m = (a + b) >> 1; if ((list[m].t != null ? list[m].t : list[m]) <= t) a = m + 1; else b = m; }
            return a;
        }
        /** Le tempo LOCAL du média autour de `t` (bpm) : l'écart médian des temps de la grille qui
         *  l'entourent, quatre de chaque côté — un morceau joué en direct bouge, la médiane ne suit
         *  pas un temps manqué ; sans grille, le tempo réglé s'il a été donné ; null sinon. La grille
         *  ENTENDUE d'abord, sinon la dernière posée (2026-12-06, Fabien : « aligne le tempo affiché
         *  sur la grille entendue » — une partition au tempo écrit posée par-dessus l'audio prêtait
         *  le sien à la consigne) ; le métronome, lui, bat la dernière posée. */
        function localTempo(t) {
            var h = heard(), grid = h.beats ? h.beats.beats : (grids.length ? activeGrid().beats : null);
            if (grid && grid.length > 1) {
                var k = after(grid, t), gaps = [];
                for (var i = Math.max(1, k - 4); i <= Math.min(grid.length - 1, k + 4); i++) {
                    var gap = grid[i].t - grid[i - 1].t;
                    if (gap > 0) gaps.push(gap);
                }
                if (gaps.length) {
                    gaps.sort(function (x, y) { return x - y; });
                    return 60 / gaps[gaps.length >> 1];
                }
            }
            return tempoGiven ? tempo.bpm : null;
        }
        /** La dernière grille posée comme ENTENDUE (`setBeats(…, heard)`) qui a au moins deux
         *  mesures — ou, `beatsOnly`, deux temps : le tempo n'a besoin que de temps, une grille
         *  entendue sans barres de mesure le donne aussi (revérification du 2026-12-06) —, hors
         *  celle de `except` ; null sans elle. */
        function heardGrid(except, beatsOnly) {
            for (var i = grids.length - 1; i >= 0; i--) {
                var g = grids[i];
                if (!g.heard || g.owner === String(except || '')) continue;
                if (g.beats.filter(function (b) { return beatsOnly || b.down; }).length >= 2) return g;
            }
            return null;
        }
        /** Les mesures entendues, relues quand une grille change : leurs débuts (`times`) et le
         *  nombre de leurs temps (`counts`), comptés dans la MÊME grille — revérification du
         *  2026-12-06 : ils l'étaient dans la grille posée en dernier, qui peut en être une autre
         *  (une partition au tempo écrit posée par-dessus), et la mesure prenait le tempo d'un autre. */
        function heardBars() {
            var g = heardGrid(), times = [], counts = [], lasts = [];
            if (g) g.beats.forEach(function (b) {
                if (b.down) { times.push(b.t); counts.push(0); lasts.push(b.t); }
                if (counts.length) { counts[counts.length - 1]++; lasts[lasts.length - 1] = b.t; }
            });
            return { beats: heardGrid(null, true), times: times, counts: counts, lasts: lasts };
        }
        /** La grille entendue dont se lit le tempo (`beats`, null sans elle) et ses mesures
         *  (`heardBars`), relues une fois par changement de grille (`setBeats` remet `bars` à
         *  `undefined`). */
        function heard() {
            if (bars === undefined) bars = heardBars();
            return bars;
        }
        /** La mesure entendue où tombe `t` : `{rank, bpm}` — son rang et son tempo, lu sur SES temps,
         *  du premier au dernier (2026-12-06, Fabien : « corrige la mesure masquée » — lu jusqu'à la
         *  barre suivante, une mesure masquée, absente de la grille, doublait la durée de la
         *  précédente et divisait son tempo par deux ; la dernière mesure a désormais le sien) ; une
         *  mesure d'un seul temps prend le tempo local. La dernière s'arrête un temps après son
         *  dernier ; avant la première barre ou au-delà, le tempo local et le rang -1. */
        function barAt(t) {
            var h = heard(), times = h.times, k = after(times, t) - 1;
            if (k < 0) return { rank: -1, bpm: localTempo(t) };
            var n = h.counts[k], own = h.lasts[k] - times[k];
            var bpm = n > 1 && own > 0 ? 60 * (n - 1) / own : null;
            if (k === times.length - 1) {
                var beat = bpm ? 60 / bpm : 0;
                if (t >= h.lasts[k] + beat) return { rank: -1, bpm: localTempo(t) };
            }
            return { rank: k, bpm: bpm || localTempo(t) };
        }
        /** Une vitesse demandée par la consigne : au dix-millième, dans `TEMPO_SPEED`. */
        function tempoSpeed(r) { return clamp(Math.round(r * 10000) / 10000, TEMPO_SPEED[0], TEMPO_SPEED[1]); }
        /** La consigne que la mesure `bar` PEUT jouer : `bpm` dans les bornes d'un tempo
         *  (`TEMPO_BOUNDS`) ET dans les vitesses de `TEMPO_SPEED` appliquées au tempo de la mesure —
         *  revérification du 2026-12-06 : la consigne n'était bornée que par les premières, et le
         *  badge pouvait dire un tempo que la lecture, bornée par les secondes, ne jouait pas. */
        function playableTempo(bpm, bar) {
            bpm = clamp(bpm, TEMPO_BOUNDS.bpm[0], TEMPO_BOUNDS.bpm[1]);
            if (!bar || !bar.bpm) return bpm;
            return clamp(bpm, Math.round(bar.bpm * TEMPO_SPEED[0] * 10) / 10,
                         Math.round(bar.bpm * TEMPO_SPEED[1] * 10) / 10);
        }
        /** Le mode `bar` TIENT sa consigne : entrée dans une autre mesure (ou `force` : la consigne,
         *  le mode, le temps ou la grille viennent de changer), la vitesse devient celle qui la joue
         *  au tempo demandé. Une vitesse réglée à la main vaut jusqu'à la barre suivante. */
        function holdBar(force) {
            if (tempoMode !== 'bar' || heldTempo == null || s.shuttling) return;
            var bar = barAt(s.time);
            if (!force && bar.rank === heldBar) return;
            heldBar = bar.rank;
            if (!bar.bpm) return;
            // La consigne est le tempo ENTENDU : la piste de vitesse le multiplie déjà, la vitesse
            // choisie n'en fait que le reste (sans quoi la piste s'appliquait deux fois).
            // Sous une courbe qui mène, le multiplicateur vaut 1 avant comme après la consigne prise :
            // la vitesse se calcule d'abord, la consigne est annoncée à CETTE vitesse.
            var r = tempoSpeed(heldTempo / (bar.bpm * multiplier(s.time)));
            var took = takeSetpoint(r);         // tenir un tempo est une consigne
            if (!took && Math.abs(r - s.speed) < 1e-4) return;
            s.speed = r;
            if (s.rate > 0) { s.rate = played(); rateToFollowers(); }
            notify('rate');
        }
        /** La valeur de la piste de vitesse au temps `t` (1 sans piste). */
        function trackFactor(t) {
            if (!speedKeys.length) return 1;
            var Tracks = global.WamaSettingTrack;
            if (!Tracks) {
                if (!speedWarned && global.console) console.warn('[axis] piste de vitesse sans WamaSettingTrack : ignorée');
                speedWarned = true;
                return 1;
            }
            // 1 avant la première image clé : le neutre d'un multiple, et le défaut déclaré du réglage
            // commun (`setting_tracks.playback_param`, gardé égal par `tests_surfaces`).
            var v = Number(Tracks.valueAt(speedKeys, t, 1));
            if (!isFinite(v)) return 1;
            return v > 0 ? v : SPEED_BOUNDS[0];
        }
        /** La courbe MÈNE-t-elle la vitesse (une piste posée en lecture ou en écriture, consigne non
         *  prise) ? */
        function curveLeads() { return speedKeys.length > 0 && curveMode(speedMode) && !setpointHeld; }
        /** Ce par quoi la vitesse CHOISIE est multipliée au temps `t` : la piste quand elle multiplie,
         *  1 quand elle ne compte pas (aucune piste, consigne prise). */
        function multiplier(t) { return speedKeys.length && !setpointHeld && !curveLeads() ? trackFactor(t) : 1; }
        /** La CONSIGNE prise : la vitesse choisie devient `next` — la vitesse que la commande pose —,
         *  sinon celle qu'on entend (rien ne saute) ; la courbe ne mène plus, et qui a posé la piste
         *  l'apprend (`setpoint`) À LA VITESSE QUI SERA JOUÉE : une passe d'écriture qui s'arme sur
         *  cette annonce lit la nouvelle vitesse, pas celle de la courbe (vu au navigateur le
         *  2026-12-12 : une passe Touch écrivait la valeur de la courbe). Sans effet quand la courbe
         *  ne mène pas. */
        function takeSetpoint(next) {
            if (!curveLeads()) return false;
            s.speed = next > 0 ? next : played();
            setpointHeld = true;
            notify('setpoint');
            return true;
        }
        /** La vitesse JOUÉE en avant : la vitesse choisie, × la piste de vitesse s'il y en a une — ou
         *  la valeur de la piste seule quand elle MÈNE (`curveLeads`). La piste ne mène jamais hors des
         *  vitesses du réglage commun (`SPEED_BOUNDS`), et ne RAMÈNE pas dans ces bornes
         *  une vitesse choisie qui en sort (le curseur va jusqu'au maximum du shuttle) : sans piste,
         *  ou à 1, la vitesse choisie telle quelle. */
        function played() {
            if (curveLeads()) return clamp(trackFactor(s.time), SPEED_BOUNDS[0], SPEED_BOUNDS[1]);
            var f = multiplier(s.time);
            if (f === 1) return s.speed;
            return clamp(s.speed * f, Math.min(SPEED_BOUNDS[0], s.speed), Math.max(SPEED_BOUNDS[1], s.speed));
        }
        /** La vitesse jouée recalculée au temps où l'on est (un saut, une lecture qui part, une piste
         *  posée) : les médias la suivent tout de suite. Rend vrai quand elle a changé — à l'appelant
         *  de le dire (`notify('rate')`). Le shuttle et l'arrière ne suivent pas la piste. */
        function retime() {
            if (s.shuttling || !(s.rate > 0)) return false;
            var r = played();
            if (r === s.rate) return false;
            s.rate = r;
            rateToFollowers();
            return true;
        }

        function snapshot(reason) {
            return { time: s.time, duration: s.duration, playing: s.playing, rate: s.rate,
                     speed: s.speed, shuttling: s.shuttling, volume: s.volume, muted: s.muted,
                     looping: looping, selected: selection.length, cut: cut.length,
                     ordered: montage.length, wholeFile: wholeFile, edited: editedSaid(),
                     metronome: metronomeOn, beatsFrom: grids.length ? activeGrid().from : '',
                     speedTrack: speedKeys.length, speedMode: speedKeys.length ? speedMode : '',
                     curveLeads: curveLeads(), setpoint: setpointHeld, reason: reason };
        }
        /** Les temps de `[from, to]`, dans l'ordre : ceux de la grille, sinon ceux du tempo.
         *  `source` (2026-12-06, le métronome choisit ce qu'il bat) : la clé d'une grille posée,
         *  `TEMPO_SOURCE` le tempo réglé même sous une grille ; vide ou inconnue : la règle d'avant. */
        function beatsBetween(from, to, source) {
            var lo = Math.min(from, to), hi = Math.max(from, to), out = [], eps = 1e-6;
            var chosen = source ? grids.filter(function (g) { return g.owner === String(source); })[0] : null;
            var grid = source === TEMPO_SOURCE ? null
                : (chosen ? chosen.beats : (grids.length ? activeGrid().beats : null));
            if (grid) {
                var a = 0, b = grid.length;
                while (a < b) { var m = (a + b) >> 1; if (grid[m].t < lo - eps) a = m + 1; else b = m; }
                for (; a < grid.length && grid[a].t <= hi + eps; a++) out.push({ t: grid[a].t, down: grid[a].down });
                return out;
            }
            var p = 60 / tempo.bpm, stop = s.duration > 0 ? Math.min(hi, s.duration) : hi;
            for (var k = Math.max(0, Math.ceil(lo / p - eps)); k * p <= stop + eps; k++) {
                out.push({ t: k * p, down: k % tempo.perBar === 0 });
            }
            return out;
        }
        /** Le temps posé `n` TEMPS après `t` (avant si `n` est négatif) — `bars` : `n` premiers temps
         *  de MESURE — dans la grille posée par une vue ; le dernier trouvé s'il en manque ; null sans
         *  grille ou sans temps dans ce sens. Jamais le tempo réglé : compté depuis 0, il ne tombe
         *  pas sur les temps du morceau. */
        function beatAway(t, n, bars) {
            var grid = grids.length ? activeGrid().beats : null;
            if (!grid) return null;
            var forward = !(n < 0), count = Math.max(1, Math.round(Math.abs(Number(n) || 1)));
            var eps = 1e-3, found = null, seen = 0;
            // `after` : le premier rang au-delà — en avant depuis `t`, en arrière juste avant `t`.
            for (var i = forward ? after(grid, t + eps) : after(grid, t - eps) - 1;
                 i >= 0 && i < grid.length && seen < count; i += forward ? 1 : -1) {
                if (bars && !grid[i].down) continue;
                found = grid[i].t; seen++;
            }
            return found;
        }
        /** Le rang de la plage masquée où tombe `t` dans le SENS de la lecture (début compris et
         *  fin exclue en avant, l'inverse en arrière), ou -1. */
        function hiddenAt(t, forward) {
            for (var i = 0; i < cut.length; i++) {
                if (forward ? (t >= cut[i][0] && t < cut[i][1]) : (t > cut[i][0] && t <= cut[i][1])) return i;
            }
            return -1;
        }
        /** Le temps vient d'être POSÉ (un saut, un départ) : la plage masquée où il tombe se joue. */
        function placed() {
            within = cut.length ? hiddenAt(s.time, s.rate > 0) : -1;
            piece = pieceAt(s.time, s.rate > 0);
        }
        /** Les morceaux JOUÉS, dans l'ordre : le montage, sinon ce que la coupe garde. */
        function playedPieces() {
            if (montage.length) return montage.map(function (r, i) { return [r[0], pieceEnd(i)]; });
            return without([[0, s.duration]], cut);
        }
        /** Le DÉBUT et la FIN de ce qui se joue — le premier et le dernier morceau joué (le montage,
         *  sinon ce que la coupe garde ; sans coupe, le média entier) : « Début », l'arrêt, la touche
         *  Fin et la reprise après la fin y vont, en temps du fichier comme en temps du montage. */
        function firstPlayed() { var p = playedPieces(); return p.length ? p[0][0] : 0; }
        function lastPlayed() { var p = playedPieces(); return p.length ? p[p.length - 1][1] : s.duration; }
        /** La lecture est-elle au bout de ce qui se joue ? La fin du média ; sous un montage, celle du
         *  dernier morceau où elle s'est arrêtée (`stepMontage`) ; sous une coupe, la fin du dernier
         *  morceau gardé (au-delà, tout est masqué). */
        function atPlayedEnd() {
            if (s.time >= s.duration) return true;
            if (montage.length) return piece === montage.length - 1 && s.time >= pieceEnd(piece);
            return cut.length > 0 && s.time >= lastPlayed();
        }
        /** Le temps se dit-il en temps du montage ? Sous une coupe, durée connue, hors bascule. */
        function edited() { return !wholeFile && s.duration > 0 && !!(cut.length || montage.length); }
        /** Le temps du montage à l'instant `t` du fichier — dans une plage masquée, celui du morceau
         *  qui la suit dans le fichier (là où la lecture reprendra) ; le morceau où est la lecture
         *  d'abord (deux morceaux réordonnés peuvent se toucher). */
        function editedAt(t) {
            var pieces = playedPieces(), sum = 0, i;
            if (montage.length && piece >= 0 && t >= pieces[piece][0] && t <= pieces[piece][1]) {
                for (i = 0; i < piece; i++) sum += pieces[i][1] - pieces[i][0];
                return sum + (t - pieces[piece][0]);
            }
            for (i = 0; i < pieces.length; i++) {
                if (t >= pieces[i][0] && t <= pieces[i][1]) return sum + (t - pieces[i][0]);
                sum += pieces[i][1] - pieces[i][0];
            }
            var next = null, acc = 0;
            for (i = 0; i < pieces.length; i++) {
                if (pieces[i][0] >= t && (!next || pieces[i][0] < next[0])) next = [pieces[i][0], acc];
                acc += pieces[i][1] - pieces[i][0];
            }
            return next ? next[1] : acc;
        }
        /** L'instant du fichier où tombe `m` secondes du montage (au-delà : la fin du dernier). */
        function sourceAt(m) {
            var pieces = playedPieces(), left = Math.max(0, Number(m) || 0);
            if (!pieces.length) return left;
            for (var i = 0; i < pieces.length; i++) {
                var len = pieces[i][1] - pieces[i][0];
                if (left < len || i === pieces.length - 1) return pieces[i][0] + Math.min(left, len);
                left -= len;
            }
            return left;
        }
        /** Ce que l'instantané dit du temps du montage : `{time, duration}`, ou null (temps du fichier). */
        function editedSaid() {
            if (!edited()) return null;
            var total = playedPieces().reduce(function (sum, r) { return sum + (r[1] - r[0]); }, 0);
            return { time: Math.min(editedAt(s.time), total), duration: total };
        }
        /** La fin du morceau `i` du montage (une fin ouverte : celle du média). */
        function pieceEnd(i) { return montage[i][1] == null ? end() : montage[i][1]; }
        /** Le rang du morceau du montage où tombe `t` dans le SENS de la lecture (la règle de
         *  `hiddenAt`), ou -1 — sans montage, toujours -1. */
        function pieceAt(t, forward) {
            for (var i = 0; i < montage.length; i++) {
                var a = montage[i][0], b = pieceEnd(i);
                if (forward ? (t >= a && t < b) : (t > a && t <= b)) return i;
            }
            return -1;
        }
        /** Le temps vient d'AVANCER sous un montage : sorti de son morceau dans le sens de la
         *  lecture, il passe au SUIVANT de l'ordre (au précédent en arrière), là où il en est — même
         *  plus tôt dans le média. Après le dernier : la lecture s'arrête, ou repart au premier en
         *  boucle (sans sélection : la sélection a sa boucle). Rend vrai quand le montage a mené le
         *  temps ; faux hors d'un morceau (la coupe, puis le temps, le mènent). */
        function stepMontage() {
            if (!montage.length) return false;
            var forward = s.rate > 0;
            if (piece === -1) piece = pieceAt(s.time, forward);
            if (piece === -1) return false;
            var over = forward ? s.time - pieceEnd(piece) : montage[piece][0] - s.time;
            while (piece !== -1 && over >= 0) {
                var next = piece + (forward ? 1 : -1);
                if (next < 0 || next >= montage.length) {
                    if (looping && !selection.length) {
                        next = forward ? 0 : montage.length - 1;
                    } else {
                        s.time = forward ? pieceEnd(piece) : montage[piece][0];
                        s.playing = false;
                        return true;
                    }
                }
                piece = next;
                s.time = forward ? montage[piece][0] + over : pieceEnd(piece) - over;
                over = forward ? s.time - pieceEnd(piece) : montage[piece][0] - s.time;
            }
            return true;
        }
        /** Le temps vient d'AVANCER : entré dans une plage masquée où il n'a pas été posé, il en
         *  sort par l'autre bord ; sorti de celle où il avait été posé, elle se sautera. */
        function skipHidden() {
            if (!cut.length) return;
            var forward = s.rate > 0, at = hiddenAt(s.time, forward);
            if (at !== -1 && at !== within) {
                s.time = forward ? cut[at][1] : cut[at][0];
                at = -1;
            }
            if (at !== within) within = -1;
        }
        /** Les plages que la boucle parcourt : la sélection, sinon l'axe entier (s'il a une durée). */
        function loopRanges() {
            if (selection.length) return selection;
            return s.duration > 0 ? [[0, s.duration]] : [];
        }
        /** Où la boucle amène le temps `t` dans le SENS de la lecture — null s'il est déjà dans une
         *  plage. En avant : au début de la plage suivante, et après la dernière, au début de la
         *  première ; en arrière : à la fin de la précédente, et avant la première, à la fin de la
         *  dernière. Une borne de fin n'appartient pas à sa plage en avant, ni un début en arrière :
         *  arrivée au bout, la lecture repart (le pas d'un battement ne la fait pas déborder). */
        function looped(t, forward) {
            var ranges = loopRanges(), eps = 1e-3, i;
            if (!ranges.length) return null;
            if (forward) {
                for (i = 0; i < ranges.length; i++) {
                    if (t >= ranges[i][0] - eps && t < ranges[i][1] - eps) return null;
                    if (t < ranges[i][0]) return ranges[i][0];
                }
                return ranges[0][0];
            }
            for (i = ranges.length - 1; i >= 0; i--) {
                if (t > ranges[i][0] + eps && t <= ranges[i][1] + eps) return null;
                if (t > ranges[i][1]) return ranges[i][1];
            }
            return ranges[ranges.length - 1][1];
        }
        /** Des plages reçues → triées, valides (début < fin, nombres finis), fusionnées quand elles
         *  se touchent ou se chevauchent : deux segments voisins choisis font une seule plage. */
        function normalized(ranges) {
            var out = [];
            (ranges || []).map(function (r) { return [Number(r && r[0]), Number(r && r[1])]; })
                .filter(function (r) { return isFinite(r[0]) && isFinite(r[1]) && r[1] > r[0]; })
                .sort(function (a, b) { return a[0] - b[0]; })
                .forEach(function (r) {
                    var prev = out[out.length - 1];
                    if (prev && r[0] <= prev[1] + 1e-3) prev[1] = Math.max(prev[1], r[1]);
                    else out.push([Math.max(0, r[0]), r[1]]);
                });
            return out;
        }
        /** Les plages `ranges` (normalisées) privées de `drop` (normalisées) : ce qui en reste. */
        function without(ranges, drop) {
            var out = [];
            ranges.forEach(function (r) {
                var parts = [[r[0], r[1]]];
                drop.forEach(function (d) {
                    parts = parts.reduce(function (kept, p) {
                        if (d[1] <= p[0] || d[0] >= p[1]) { kept.push(p); return kept; }
                        if (d[0] > p[0]) kept.push([p[0], d[0]]);
                        if (d[1] < p[1]) kept.push([d[1], p[1]]);
                        return kept;
                    }, []);
                });
                out = out.concat(parts);
            });
            return out;
        }
        /** Le SON d'un suiveur (2026-11-15) : le volume de l'axe, multiplié par celui que le média
         *  avait en arrivant ; muet si l'axe l'est, ou si le média l'était (la seconde vidéo de
         *  Comparer le reste). Rien n'est posé tant que personne n'a réglé le son de l'axe. */
        var soundSet = false;
        function soundOf(f) {
            if (!soundSet) return;
            f.ownSound = [clamp(s.volume * f.volume0, 0, 1), s.muted || f.muted0];
            try { f.el.volume = f.ownSound[0]; f.el.muted = f.ownSound[1]; } catch (e) { /* média sans son */ }
        }
        /** Le shuttle rendu : la vitesse redevient celle qu'on a choisie. */
        function disengage() {
            s.shuttling = false;
            s.rate = played();
        }
        function notify(reason) {
            if (reason === 'rate') announced = s.rate;
            var snap = snapshot(reason);
            observers.slice().forEach(function (fn) {
                try { fn(snap); } catch (e) { if (global.console) console.error('[axis]', e); }
            });
        }
        function end() { return s.duration > 0 ? s.duration : Infinity; }

        // ── Les suiveurs ────────────────────────────────────────────────────────────────────
        /** Les médias joueraient-ils eux-mêmes (lecture audible) ? */
        function audible() { return s.playing && mediaPlaysAt(s.rate); }
        /** L'axe RECULE à une vitesse qu'un lecteur à rebours tient (`attach(el, {reverse})`). */
        function backward() { return s.playing && s.rate < 0 && -s.rate <= MEDIA_MAX_RATE; }
        /** Le SON À REBOURS d'un suiveur qui le déclare (2026-11-18, Fabien : « je veux entendre le
         *  son à l'envers en lecture inversée […] tous les logiciels audiovisuels lisent l'audio à
         *  reculon ») : son lecteur à rebours (`WamaReverseAudio.forMedia`) joue pendant que l'axe
         *  recule — reparti quand la vitesse change ou qu'il s'écarte de l'axe au-delà de `reseek` —,
         *  et se tait dès que l'axe ne recule plus. Le média lui-même reste muet et recalé à
         *  intervalles (l'image, la tête de lecture), comme avant. */
        function reverseFollow(f) {
            if (!f.reverse) return;
            if (backward() && covers(f)) {
                var t = target(f), heard = f.reverse.time();
                if (f.reverseRate !== -s.rate || (heard != null && Math.abs(heard - t) > f.sync.reseek)) {
                    f.reverseRate = -s.rate;
                    f.reverse.play(t, -s.rate);
                }
                if (f.reverse.level) f.reverse.level();
                return;
            }
            reverseStop(f);
        }
        function reverseStop(f) {
            if (!f.reverse || f.reverseRate == null) return;
            f.reverseRate = null;
            f.reverse.stop();
        }
        /** Le temps du média qui correspond au temps de l'axe. */
        function target(f) { return s.time + f.offset; }
        /** L'axe est-il dans ce que le média couvre ? (un média décalé commence plus tard) */
        function covers(f) {
            var t = target(f), d = f.el.duration;
            return t >= 0 && !(isFinite(d) && d > 0 && t >= d);
        }
        function place(f) {
            var t = Math.max(0, target(f));
            f.placedTo = t;
            f.drift = null;                  // un écart d'avant le positionnement ne dit plus rien
            f.catching = 0;
            f.sounding = false;              // reposé (au-delà de sa fin, par exemple) : relançable
            // Le crochet du lecteur qui possède le média (`WamaAudioPlayer.seek` : il repose une
            // position demandée avant que le fichier ne soit positionnable, et réclame ses
            // métadonnées à un player à pics serveur) — l'axe ne le refait pas.
            if (f.seek) { f.seek(t); return; }
            // Le média vient de s'y poser LUI-MÊME (un geste sur ses contrôles, dont l'axe fait une
            // commande, `here`) : le reposer referait un décodage pour rien (mesuré sur le banc de
            // l'aperçu, deux positionnements par geste). Partout ailleurs on repose, même à
            // `currentTime` égal : à la pause, une vidéo peut déjà MONTRER l'image suivante (mesuré :
            // deux vidéos de Comparer arrêtées sur deux images, sans ce repositionnement).
            var here = f.here;
            f.here = null;
            if (here != null && Math.abs(here - t) < 1e-3) return;
            try { f.el.currentTime = t; } catch (e) { /* métadonnées pas encore là */ }
        }
        function rateOf(f, r) {
            f.ownRate = r;
            try { if (f.el.playbackRate !== r) f.el.playbackRate = r; } catch (e) { /* vitesse refusée */ }
        }
        function hush(f) {
            f.sounding = false;
            if (f.el.paused) return;
            f.pausedAt = now();
            f.el.pause();
        }
        function sound(f) {
            if (!f.el.paused) { f.sounding = true; return; }
            // Arrêté sans que l'axe l'ait tu : un geste sur le média (son bouton, Espace sur ses
            // contrôles natifs) dont l'événement n'est pas encore arrivé, ou une lecture refusée.
            // L'axe ne le relance pas — son `pause` dira le geste. Mesuré au navigateur sur la
            // visionneuse (2026-11-05) : la relance passait AVANT l'événement, d'où une lecture et
            // une pause parasites à chaque pause au clavier. Un positionnement (`place`) ou un
            // silence de l'axe (`hush`) le rend de nouveau relançable.
            if (f.sounding) return;
            f.sounding = true;
            f.playedAt = now();
            // Le crochet du lecteur qui possède le média (la lecture EXCLUSIVE de
            // `WamaAudioPlayer.play`, qui coupe les autres lecteurs de la page).
            var p = f.play ? f.play() : f.el.play();
            // Lecture refusée (navigateur) : le média se tait, l'axe continue — il ne dépend de rien.
            if (p && p.catch) p.catch(function () { /* rien à défaire */ });
        }
        /** Le suiveur JOUE et attend ses données : il retient l'axe. Pas un média arrêté (lecture
         *  refusée, geste en route), sans métadonnées, en erreur, à sa fin, ni muet (arrière, hors
         *  de `mediaPlaysAt`) ; et plus après `hold` secondes sans rien recevoir. */
        function starved(f, at) {
            var el = f.el, d = el.duration;
            var waiting = audible() && covers(f) && !el.paused && !el.ended && !el.error
                && el.readyState >= HAVE_METADATA && (el.seeking || el.readyState < HAVE_FUTURE_DATA)
                && !(isFinite(d) && d > 0 && el.currentTime >= d - 0.05);
            if (!waiting) { f.starvedAt = null; return false; }
            if (f.starvedAt == null) f.starvedAt = at;
            return at - Math.max(f.starvedAt, f.dataAt || 0) < f.sync.hold * 1000;
        }
        /** L'axe retenu : le média qui attend charge, les autres se taisent là où ils sont — à une
         *  image de l'axe, que le rattrapage reprend. Les reposer les renvoyait charger à leur tour,
         *  et deux vidéos de Comparer se retenaient l'une l'autre (banc à 1,5 Mbit/s : plus rien ne
         *  jouait). */
        function waitAll(held) {
            followers.forEach(function (f) { if (held.indexOf(f) < 0) hush(f); });
        }
        function ours(at) { return at != null && now() - at < OWN_EVENT_MS; }
        /** Recale UN suiveur sur l'axe. `at` : l'instant (ms) du battement, pour espacer les seeks. */
        function follow(f, at) {
            reverseFollow(f);
            if (!audible() || !covers(f)) {
                hush(f);
                if (at == null || !s.playing || at - f.lastSeek >= SEEK_EVERY_MS) {
                    f.lastSeek = at == null ? now() : at;
                    place(f);
                }
                return;
            }
            if (f.el.readyState === 0 || f.el.seeking) { sound(f); return; }
            var raw = (f.el.currentTime - f.offset) - s.time;        // > 0 : le média est en avance
            var c = f.sync;
            if (Math.abs(raw) > c.reseek) {                          // un décrochage : on repose
                rateOf(f, s.rate);
                place(f);
                sound(f);
                return;
            }
            f.drift = f.drift == null ? raw : f.drift + c.smoothing * (raw - f.drift);
            // Un rattrapage commence au-delà de la tolérance et se TIENT jusqu'à ce que l'écart
            // s'annule (en retard : +maxNudge ; en avance : −maxNudge) — deux changements de vitesse.
            if (!f.catching && Math.abs(f.drift) > c.tolerance) f.catching = f.drift < 0 ? 1 : -1;
            else if (f.catching * f.drift >= 0) f.catching = 0;
            rateOf(f, s.rate * (1 + f.catching * c.maxNudge));
            sound(f);
        }
        function followAll(at) { followers.forEach(function (f) { follow(f, at); }); }
        /** L'axe arrêté : chaque média se tait, posé au temps de l'axe — l'image dit l'instant. */
        function settleAll() {
            followers.forEach(function (f) { reverseStop(f); hush(f); place(f); });
        }
        /** Une vitesse que le média sait tenir lui est posée TOUT DE SUITE, même à l'arrêt : une
         *  lecture lancée depuis le média lui-même (son bouton) part à la vitesse choisie. */
        function rateToFollowers() {
            if (!mediaPlaysAt(s.rate)) return;
            followers.forEach(function (f) { rateOf(f, s.rate); });
        }

        function tick(ts) {
            loop = null;
            if (!s.playing) return;
            var t = typeof ts === 'number' ? ts : now();
            var dt = Math.max(0, (t - last) / 1000);
            last = t;
            var held = followers.filter(function (f) { return starved(f, t); });
            if (held.length) {                                // un média attend ses données
                waitAll(held);
                loop = frame(tick);
                return;
            }
            s.time += dt * s.rate;
            // Le MONTAGE : sorti d'un morceau, le temps passe au suivant de l'ordre — sinon la
            // COUPE : arrivé dans une plage masquée, le temps passe de l'autre côté.
            if (!stepMontage()) skipHidden();
            // EN BOUCLE : sorti d'une plage dans le sens de la lecture, le temps va à la suivante
            // (ou revient à la première) — les médias se recalent au battement, comme après un saut.
            if (looping) {
                var to = looped(s.time, s.rate > 0);
                if (to != null) { s.time = to; skipHidden(); piece = pieceAt(s.time, s.rate > 0); }
            }
            // La consigne de tempo, tenue à chaque mesure (mode `bar`) : à la barre, la vitesse change.
            holdBar(false);
            // La piste de vitesse, lue au temps où l'on est : les médias suivent au battement
            // (`followAll`) ; les abonnés n'en sont avertis qu'à un changement audible (1 %) depuis
            // ce qui leur a été dit (`announced`) — une rampe lente les avertit donc aussi.
            if (speedKeys.length && !s.shuttling && s.rate > 0) {
                var r = played();
                if (r !== s.rate) {
                    s.rate = r;
                    var told = announced > 0 ? announced : r;
                    if (Math.abs(r - told) / told > 0.01) notify('rate');
                }
            }
            // Le bord se juge dans le SENS de la lecture : le premier battement peut arriver avec un
            // écart nul (l'instant d'une image précède parfois celui du lancement), et une lecture
            // partie de 0 s'arrêtait — tant qu'un média jouait, il le cachait en donnant son temps.
            if (s.rate < 0 && s.time <= 0) { s.time = 0; s.playing = false; }
            else if (s.rate > 0 && s.time >= end()) { s.time = end(); s.playing = false; }
            if (!s.playing && s.shuttling) disengage();      // arrivé au bord : shuttle rendu
            if (s.playing) followAll(t); else settleAll();
            if (!s.playing) {
                notify('state');
                return;
            }
            // Sous charge, les avis s'espacent — le temps, lui, reste juste (`TimerTrip.m:369-376`).
            if (++skipped >= skip) {
                skipped = 0;
                var started = now();
                notify('tick');
                var cost = now() - started;
                if (cost > 0.8 * FRAME_MS && skip < MAX_SKIP) skip++;
                else if (cost < 0.2 * FRAME_MS && skip > 1) skip--;
            }
            loop = frame(tick);
        }
        function run() {
            if (loop) return;
            last = now();
            skipped = 0;
            loop = frame(tick);
        }
        function halt() {
            if (loop) { cancelFrame(loop); loop = null; }
        }
        function applyRate(r) {
            s.rate = r;
            rateToFollowers();
            if (s.playing) { followAll(null); last = now(); run(); }
            notify('rate');
        }
        /** Plusieurs suiveurs jouent ENSEMBLE : la lecture exclusive de la page (`WamaApp`, un
         *  média qui joue coupe les autres) les couperait l'un l'autre, et l'axe prendrait cette
         *  pause pour un geste. Ils portent alors l'échappatoire déclarée de cette exclusivité,
         *  `data-wama-multiplay` — posée par l'axe, retirée par lui seul. Un suiveur SEUL reste
         *  exclusif, comme avant. ⚠ Un lecteur commun (`WamaAudioPlayer`, hors DOM) n'a pas
         *  d'échappatoire : deux suiveurs de ce lecteur sur un même axe se couperaient encore. */
        function markTogether() {
            var together = followers.length > 1;
            followers.forEach(function (f) {
                var el = f.el;
                if (!el.setAttribute) return;
                if (together && !el.hasAttribute('data-wama-multiplay')) el.setAttribute('data-wama-multiplay', 'axis');
                else if (!together && el.getAttribute('data-wama-multiplay') === 'axis') el.removeAttribute('data-wama-multiplay');
            });
        }
        /** La durée de l'axe couvre ce qui s'y pose : un média plus long l'étend. */
        function cover(span) {
            if (isFinite(span) && span > s.duration) axis.setDuration(span);
        }

        var axis = {
            time: function () { return s.time; },
            duration: function () { return s.duration; },
            playing: function () { return s.playing; },
            rate: function () { return s.rate; },
            /** Le premier média suivi (null sans média) ; `medias()` les rend tous. */
            media: function () { return followers.length ? followers[0].el : null; },
            medias: function () { return followers.map(function (f) { return f.el; }); },
            /** Le recalage en vigueur (les seuils de l'axe). */
            sync: function () { return Object.assign({}, sync); },

            /** S'abonner : `fn(état)` à chaque changement — et tout de suite, avec l'état présent.
             *  Rend la fonction qui désabonne. */
            subscribe: function (fn) {
                observers.push(fn);
                try { fn(snapshot('subscribe')); } catch (e) { if (global.console) console.error('[axis]', e); }
                return function () { observers = observers.filter(function (o) { return o !== fn; }); };
            },

            setDuration: function (d) {
                d = Number(d) || 0;
                if (d === s.duration) return;
                s.duration = d;
                if (d > 0 && s.time > d) s.time = d;
                notify('duration');
            },

            play: function () {
                if (s.playing) return;
                // En boucle hors de la sélection : la lecture part de la plage qui vient.
                var into = looping ? looped(s.time, s.rate > 0) : null;
                if (into != null) axis.seek(into);
                if (s.rate > 0 && s.duration > 0 && atPlayedEnd()) axis.seek(firstPlayed());
                if (s.rate < 0 && s.time <= 0) return;
                placed();                 // lancée DANS une plage masquée, la lecture la joue
                var changed = retime();   // la vitesse de la piste à l'instant d'où l'on part
                s.playing = true;
                followAll(null);
                run();
                notify('state');
                if (changed) notify('rate');
            },
            pause: function () {
                if (!s.playing) return;
                s.playing = false;
                halt();
                settleAll();
                notify('state');
            },
            speed: function () { return s.speed; },
            shuttling: function () { return s.shuttling; },

            /** Espace : pendant le shuttle, il le REND et s'arrête (le geste de l'éditeur) ;
             *  sinon lecture / pause à la vitesse choisie. */
            toggle: function () {
                if (s.shuttling) {
                    var was = s.playing;
                    disengage();
                    if (was) axis.pause(); else notify('rate');
                    return;
                }
                if (s.playing) axis.pause(); else axis.play();
            },
            stop: function () { axis.pause(); axis.seek(firstPlayed()); },
            /** Le début de ce qui se joue (`firstPlayed`) : où vont « Début » et l'arrêt. */
            beginning: function () { return firstPlayed(); },

            /** La SÉLECTION de l'axe (2026-11-26) : les plages `[début, fin]` choisies sur une vue —
             *  un ou plusieurs segments d'une piste. Vide = rien de choisi. L'axe ne sait pas ce
             *  qu'elles sont (des segments, des mesures, des plans) : il en connaît le temps. */
            selection: function () { return selection.map(function (r) { return [r[0], r[1]]; }); },
            /** Ce que la vue qui a choisi a dit de son choix (`{track, ranks, others}` pour une ligne
             *  de temps) ; null sans sélection. L'axe le garde sans le lire (2026-12-09, Fabien :
             *  « tout ce qui se passe dans la preview doit se suivre d'où qu'on y accède »). */
            selectionPicks: function () { return selection.length ? picks : null; },
            setSelection: function (ranges, chosen) {
                selection = normalized(ranges);
                // Sans `chosen`, ce que la vue avait dit reste : une mesure cliquée sur la partition
                // ne défait pas les segments choisis ailleurs (la vue les filtre par ce que l'axe
                // couvre encore).
                if (chosen !== undefined) picks = chosen || null;
                if (!selection.length) picks = null;
                // La boucle S'AJUSTE tout de suite (décision de Fabien, 2026-11-28) : un segment
                // ajouté plus loin sera parcouru à son tour, la lecture reste où elle est tant
                // qu'elle est dans une plage choisie ; sortie de la sélection — on vient de
                // choisir un segment ailleurs, ou de désélectionner celui qu'on écoutait —, elle
                // repart au début de la PREMIÈRE plage choisie (à la fin de la dernière, en
                // arrière). Sélection levée : la boucle parcourt tout l'axe, sans saut.
                if (looping && s.playing && selection.length && looped(s.time, s.rate > 0) != null) {
                    s.time = s.rate > 0 ? selection[0][0] : selection[selection.length - 1][1];
                    last = now();
                    followers.forEach(function (f) { place(f); follow(f, null); });
                }
                notify('selection');
            },
            /** RETIRE puis AJOUTE des plages à la sélection, en un seul changement (2026-12-07,
             *  Fabien : « ok pour les ajouts de la boucle ») : une vue COMBINE ce qu'elle choisit à ce
             *  que d'autres ont choisi — des segments de pistes différentes, des mesures cliquées sur
             *  la partition — au lieu de le remplacer. */
            editSelection: function (drop, add, chosen) {
                axis.setSelection(without(selection, normalized(drop)).concat(normalized(add)), chosen);
            },
            /** La plage `[début, fin]` est-elle entièrement choisie ? */
            covers: function (range) {
                var a = Number(range && range[0]), b = Number(range && range[1]);
                return selection.some(function (r) { return r[0] <= a + 1e-3 && r[1] >= b - 1e-3; });
            },
            /** La MESURE où tombe `t` : `[début, fin]`, du premier temps au premier temps suivant, dans
             *  la grille `source` (la clé de la vue qui l'a posée) ou, sans elle, la dernière posée ; la
             *  dernière mesure finit un temps après son dernier temps. null sans grille à barres, avant
             *  la première ou après la dernière. Ce qu'une vue choisit quand on clique une mesure. */
            barSpan: function (t, source) {
                var own = source ? grids.filter(function (g) { return g.owner === String(source); })[0] : null;
                var grid = (own || activeGrid() || {}).beats;
                if (!grid || !grid.length) return null;
                var downs = grid.filter(function (b) { return b.down; }), k = after(downs, t) - 1;
                if (k < 0) return null;
                if (k + 1 < downs.length) return [downs[k].t, downs[k + 1].t];
                var n = grid.length - 1, end = grid[n].t + (n > 0 ? grid[n].t - grid[n - 1].t : 0);
                return t < end && end > downs[k].t ? [downs[k].t, end] : null;
            },
            /** La lecture EN BOUCLE : la sélection, sinon tout l'axe ; la lecture qui tourne
             *  rejoint la boucle au battement suivant. */
            looping: function () { return looping; },
            setLoop: function (on) {
                if (looping === !!on) return;
                looping = !!on;
                notify('loop');
            },
            toggleLoop: function () { axis.setLoop(!looping); },

            /** Les TEMPS de `[from, to]` (`{t, down}`, dans l'ordre) — la grille posée, sinon le
             *  tempo réglé. `beatsFrom()` : le nom de la grille, '' quand c'est le tempo. */
            beats: function (from, to, source) { return beatsBetween(Number(from) || 0, Number(to) || 0, source); },
            beatsFrom: function () { return grids.length ? activeGrid().from : ''; },
            /** Les grilles posées, de la première à la dernière (celle qui vaut) : `[{owner, from,
             *  heard, count}]` — ce qu'un métronome peut choisir de battre (2026-12-06). */
            grids: function () {
                return grids.map(function (g) { return { owner: g.owner, from: g.from, heard: g.heard, count: g.beats.length }; });
            },
            /** Une vue pose la grille qu'elle CONNAÎT (`[{t, down}]`, s), la NOMME (`from`, dit au
             *  bouton) sous SA clé (`owner`, défaut `from`) ; une liste vide ou null retire la sienne.
             *  La dernière posée vaut ; sans aucune, le tempo réglé. `heard` : la grille est calée
             *  sur le média ÉCOUTÉ par ce que la vue en sait elle-même (`measures`). */
            setBeats: function (list, from, owner, heard) {
                var kept = (list || []).map(function (b) {
                    if (typeof b === 'number') return { t: b, down: false };
                    var beat = { t: Number(b && b.t), down: !!(b && b.down) };
                    if (beat.down && isFinite(b.bar) && b.bar !== null) beat.bar = Number(b.bar);
                    return beat;
                }).filter(function (b) { return isFinite(b.t) && b.t >= 0; })
                  .sort(function (x, y) { return x.t - y.t; });
                var label = String(from || 'grille'), key = String(owner || label);
                grids = grids.filter(function (g) { return g.owner !== key; });
                if (kept.length) grids.push({ owner: key, from: label, beats: kept, heard: !!heard });
                bars = undefined;
                notify('beats');
                holdBar(true);
            },
            /** Les MESURES de ce qu'on ENTEND (2026-12-05, « calé mesure par mesure » en lecture,
             *  `ROUTE §10.7`) : les premiers temps de la dernière grille posée comme CALÉE sur le
             *  média écouté (`setBeats(…, heard)` : une partition sur ses repères, sur les attaques de
             *  cet audio) — jamais une grille au tempo écrit, ni une grille elle-même déduite d'une
             *  autre. `{from, times, bars}` (s dans l'ordre, et le RANG écrit de chaque mesure quand la
             *  grille le porte, sinon null), hors la grille de `except` ; null sans elle. */
            measures: function (except) {
                var g = heardGrid(except);
                if (!g) return null;
                var downs = g.beats.filter(function (b) { return b.down; });
                var ranked = downs.every(function (b) { return b.bar != null; });
                return { from: g.from, times: downs.map(function (b) { return b.t; }),
                         bars: ranked ? downs.map(function (b) { return b.bar; }) : null };
            },
            tempo: function () { return { bpm: tempo.bpm, perBar: tempo.perBar }; },
            setTempo: function (t) {
                t = t || {};
                var bpm = Number(t.bpm), per = Math.round(Number(t.perBar));
                if (isFinite(bpm) && bpm > 0) {
                    tempo.bpm = clamp(bpm, TEMPO_BOUNDS.bpm[0], TEMPO_BOUNDS.bpm[1]);
                    tempoGiven = true;            // le tempo du morceau, désormais CONNU
                }
                if (isFinite(per) && per > 0) tempo.perBar = clamp(per, TEMPO_BOUNDS.perBar[0], TEMPO_BOUNDS.perBar[1]);
                notify('beats');
                holdBar(true);
            },

            /** La CONSIGNE DE TEMPO (2026-12-05, décision de Fabien, `ROUTE §10.7`) : la vitesse de
             *  lecture réglée par un tempo, quand on connaît celui du morceau (une grille de temps, ou
             *  le tempo réglé qu'on a donné). `{bpm, source, mode, speed}` : la consigne entendue
             *  (bpm, au dixième ; null sans tempo connu), le tempo d'origine LOCAL (au temps de
             *  l'axe), le mode (`TEMPO_MODES`) et la vitesse choisie. En `ratio`, la consigne est le
             *  tempo d'origine × la vitesse ; en `bar`, celle qu'on a posée. */
            tempoTarget: function () {
                var source = localTempo(s.time), round = function (v) { return Math.round(v * 10) / 10; };
                var bpm = (tempoMode === 'bar' && heldTempo != null) ? playableTempo(heldTempo, barAt(s.time))
                    : (source ? round(source * played()) : null);
                return { bpm: bpm, source: source ? round(source) : null, mode: tempoMode, speed: s.speed };
            },
            /** U / O (±1) et Maj (±5) : la consigne bouge de `d` bpm — en `ratio` par la vitesse
             *  (qui garde le choix de chacun : la lecture en cours, le shuttle retenu) ; en `bar`, la
             *  consigne tenue. Sans tempo connu, `d` POUR CENT de vitesse. */
            nudgeTempo: function (d) {
                d = Number(d) || 0;
                if (!d) return;
                var source = localTempo(s.time);
                if (tempoMode === 'bar' && source) {
                    // Depuis ce qu'on ENTEND, jusqu'à ce que cette mesure peut jouer — et jamais à
                    // rebours de la touche : une consigne hors de portée de CETTE mesure (tenue
                    // ailleurs) n'y est ni relevée par U ni baissée par O (revérification du 2026-12-06).
                    var bar = barAt(s.time), held = heldTempo != null ? heldTempo : source * played();
                    var to = playableTempo(Math.round((playableTempo(held, bar) + d) * 10) / 10, bar);
                    heldTempo = d < 0 ? Math.min(held, to) : Math.max(held, to);
                    holdBar(true);
                    notify('tempo');
                    return;
                }
                // Le tempo ENTENDU bouge de `d` : la piste de vitesse le multiplie, la vitesse choisie
                // en porte le reste — sous une courbe qui MÈNE, la consigne est prise d'abord.
                // Sous une courbe qui mène, la vitesse entendue est la sienne et le multiplicateur 1 :
                // la vitesse se calcule d'abord, la consigne est annoncée à cette vitesse.
                var next = tempoSpeed(source ? (source * played() + d) / (source * multiplier(s.time))
                                             : (curveLeads() ? played() : s.speed) + d / 100);
                takeSetpoint(next);
                axis.setSpeed(next);
            },
            /** I : le tempo d'origine — la vitesse ×1, plus aucune consigne tenue, et la vitesse fixe,
             *  le mode par défaut (revérification du 2026-12-06 : le mode `bar` restait, sans rien
             *  tenir, et le badge disait encore « · mesure »). */
            resetTempo: function () {
                heldTempo = null; heldBar = null; tempoMode = TEMPO_MODES[0];
                axis.setSpeed(1);
                notify('tempo');
            },
            /** Alt+I : la vitesse fixe ↔ le tempo fixe (tenu à chaque mesure). Passer en `bar` garde la
             *  consigne qu'on entend ; revenir en `ratio` garde la vitesse du moment. */
            tempoMode: function () { return tempoMode; },
            setTempoMode: function (m) {
                m = TEMPO_MODES.indexOf(m) >= 0 ? m : TEMPO_MODES[0];
                if (m === tempoMode) return;
                heldTempo = m === 'bar' ? axis.tempoTarget().bpm : null;
                tempoMode = m; heldBar = null;
                holdBar(true);
                notify('tempo');
            },
            toggleTempoMode: function () {
                axis.setTempoMode(TEMPO_MODES[(TEMPO_MODES.indexOf(tempoMode) + 1) % TEMPO_MODES.length]);
            },
            metronome: function () { return metronomeOn; },
            setMetronome: function (on) {
                if (metronomeOn === !!on) return;
                metronomeOn = !!on;
                notify('metronome');
            },
            toggleMetronome: function () { axis.setMetronome(!metronomeOn); },

            /** La COUPE de l'axe (2026-11-29, `ROUTE §10.7.14 ⑱`) : les plages `[début, fin]` de
             *  SON temps que la lecture SAUTE — ce qu'une card masque du média qu'elle montre.
             *  L'axe ne sait pas ce qu'elles sont (des plans, des parties) : il en connaît le
             *  temps. Elles restent sur l'axe (sa durée, ses positions ne changent pas) : on s'y
             *  place, on les voit ; une lecture qui y ARRIVE passe de l'autre côté, une lecture
             *  qu'on y POSE (un saut dedans, un départ dedans) joue cette plage-là jusqu'à son
             *  bord. Vide = rien n'est masqué. */
            cut: function () { return cut.map(function (r) { return [r[0], r[1]]; }); },
            /** L'ORDRE où la lecture enchaîne ce que la coupe garde (`montage` de `setCut`) : une
             *  copie, vide quand c'est celui du temps. */
            montage: function () { return montage.map(function (r) { return [r[0], r[1]]; }); },
            /** Le temps se dit-il en temps du MONTAGE (sous une coupe, hors bascule) ? Et la
             *  conversion, dans les deux sens — le transport ne recalcule rien. */
            edited: function () { return edited(); },
            editedTime: function (t) { return edited() ? editedAt(t == null ? s.time : Number(t)) : (t == null ? s.time : Number(t)); },
            sourceTime: function (m) { return edited() ? sourceAt(m) : Number(m) || 0; },
            /** La bascule « fichier entier » : le temps se dit en temps du fichier, trous compris. */
            wholeFile: function () { return wholeFile; },
            setWholeFile: function (on) { wholeFile = !!on; notify('view'); },
            setCut: function (ranges, ordered) {
                cut = normalized(ranges);
                montage = (ordered || []).map(function (r) {
                    return [Number(r && r[0]), r && r[1] != null ? Number(r[1]) : null];
                }).filter(function (r) { return isFinite(r[0]) && (r[1] == null || r[1] > r[0]); });
                placed();                 // là où est le temps : on ne saute pas ce qu'on écoute
                notify('cut');
            },

            /** Le SON de l'axe (2026-11-15, le curseur de volume du transport) : il vaut pour TOUS
             *  les médias suivis — chacun garde sa part (`soundOf`). Un réglage fait sur le média
             *  lui-même (ses contrôles natifs) est une commande, comme sa vitesse. */
            volume: function () { return s.volume; },
            muted: function () { return s.muted; },
            setVolume: function (v) {
                v = clamp(Number(v), 0, 1);
                if (!isFinite(v)) return;
                soundSet = true; s.volume = v;
                if (v > 0) s.muted = false;
                followers.forEach(soundOf);
                notify('sound');
            },
            setMuted: function (m) {
                soundSet = true; s.muted = !!m;
                followers.forEach(soundOf);
                notify('sound');
            },

            /** Aller à `t`. `reason` dit aux abonnés POURQUOI (défaut `seek`) : `goto`, un temps
             *  nommé (« aller à ») — une vue fenêtrée le montre au centre, une liste choisit ce
             *  qui s'y trouve. L'axe ne connaît aucune vue : il le dit, elles décident. */
            seek: function (t, reason) {
                s.time = clamp(Number(t) || 0, 0, end());
                placed();
                holdBar(true);            // posé dans une autre mesure : sa vitesse, tout de suite
                var changed = retime();   // posé ailleurs sur la piste de vitesse : la sienne
                last = now();
                if (s.playing) followers.forEach(function (f) { place(f); follow(f, null); });
                else settleAll();
                notify(reason || 'seek');
                if (changed) notify('rate');
            },
            jump: function (dt) { axis.seek(s.time + (Number(dt) || 0)); },
            /** Écouter depuis `t` (un segment, une proposition) : le shuttle se rend d'abord. */
            playFrom: function (t) {
                if (s.shuttling) axis.shuttle(0);
                axis.seek(t);
                axis.play();
            },

            /** Vitesse signée : < 0 = arrière (silencieux). 0 n'est pas une vitesse : c'est `pause`.
             *  Une vitesse positive devient la vitesse CHOISIE, et rend le shuttle. */
            setRate: function (r) {
                r = Number(r) || 0;
                if (!r) { axis.pause(); return; }
                s.shuttling = false;
                if (r > 0) { takeSetpoint(r); s.speed = r; }
                applyRate(r > 0 ? played() : r);
            },
            /** La vitesse choisie (avant) : celle de la lecture, à laquelle le shuttle revient.
             *  Pendant le shuttle, elle est retenue sans interrompre le cran en cours. */
            setSpeed: function (r) {
                r = Number(r) || 0;
                if (r <= 0) return;
                takeSetpoint(r);
                s.speed = r;
                if (s.shuttling) { notify('rate'); return; }
                applyRate(played());
            },
            /** La PISTE DE VITESSE (2026-12-07) : `keys` au format des images clés communes
             *  (`{time, value, shape, origin}`, temps SOURCE), la vitesse jouée = la vitesse choisie ×
             *  sa valeur au temps où l'on est ; vide = plus de piste. Une piste automatique d'un
             *  alignement (`pulse_speed_track`) fait tomber chaque impulsion du média sur sa paire.
             *  `owner` (facultatif) : qui la pose — UNE piste par axe, la dernière posée vaut, et une
             *  piste VIDE ne retire que celle de son propriétaire (une zone détruite ne retire pas celle
             *  qu'une autre vue a posée). Les abonnés reçoivent `speedTrack` (la courbe a changé), et
             *  `rate` quand la vitesse jouée change avec elle. */
            speedTrack: function () { return speedKeys.map(function (k) { return Object.assign({}, k); }); },
            /** `mode` (2026-12-10) : celui de la piste — `read` et les modes d'écriture, la courbe MÈNE ;
             *  sans mode ou `offset`, elle multiplie la vitesse choisie. Reposer la piste rend la main
             *  à la courbe (la consigne prise est levée). */
            setSpeedTrack: function (keys, owner, mode) {
                owner = owner == null ? '' : String(owner);
                var clean = (keys || []).filter(function (k) {
                    return k && isFinite(Number(k.time)) && k.value != null;
                }).map(function (k) { return Object.assign({}, k, { time: Number(k.time) }); })
                  .sort(function (a, b) { return a.time - b.time; });
                if (!clean.length && speedKeys.length && owner !== speedOwner) return;
                speedKeys = clean;
                speedOwner = clean.length ? owner : '';
                speedMode = clean.length && mode ? String(mode) : '';
                setpointHeld = false;
                if (retime()) { if (s.playing) { followAll(null); last = now(); } notify('rate'); }
                notify('speedTrack');
            },
            /** La courbe MÈNE-t-elle la vitesse (`setSpeedTrack(…, 'read')`, consigne non prise) ? */
            curveLeads: function () { return curveLeads(); },
            /** Prend la CONSIGNE (la courbe ne mène plus : la vitesse jouée est la choisie, partie de
             *  celle qu'on entend) — une passe d'écriture armée ; `releaseSetpoint` la rend à la courbe. */
            takeSetpoint: function () { return takeSetpoint(); },
            releaseSetpoint: function () {
                if (!setpointHeld) return;
                setpointHeld = false;
                if (retime()) { if (s.playing) { followAll(null); last = now(); } notify('rate'); }
                notify('speedTrack');
            },
            /** Qui a posé la piste de vitesse ('' sans piste, ou posée sans nom). */
            speedTrackOwner: function () { return speedOwner; },
            /** La vitesse que la piste donne au temps `t` (1 sans piste) — ce qu'un écran en dit. */
            speedAt: function (t) { return trackFactor(Number(t)); },
            /** La vitesse JOUÉE à l'instant : le cran du shuttle (ou la vitesse arrière) s'il est
             *  engagé, sinon la vitesse choisie × la piste — celle que le transport affiche. */
            playedSpeed: function () { return s.shuttling || s.rate < 0 ? s.rate : played(); },
            /** Le geste du shuttle (J/K/L) : un cran ET la lecture ; 0 = arrêt, vitesse choisie rendue. */
            shuttle: function (level) {
                level = Number(level) || 0;
                if (!level) { axis.pause(); disengage(); notify('rate'); return; }
                s.shuttling = true;
                applyRate(level);
                axis.play();
            },

            /** Ce qui se pose sur l'axe DÉCLARE sa cadence (Hz) : le pas est celui de la plus fine.
             *  Rend la fonction qui la retire. */
            cadence: function (hz) {
                hz = Number(hz);
                if (!(hz > 0) || !isFinite(hz)) return function () {};
                var entry = { hz: hz };
                cadences.push(entry);
                return function () { cadences = cadences.filter(function (c) { return c !== entry; }); };
            },
            /** Le pas : une période de la cadence la plus fine déclarée (`DEFAULT_STEP` sinon). */
            stepSize: function () {
                var finest = 0;
                cadences.forEach(function (c) { if (c.hz > finest) finest = c.hz; });
                return finest ? 1 / finest : DEFAULT_STEP;
            },
            /** `n` pas plus loin (arrière si négatif), l'axe arrêté — le STEP de `TimerTrip`. Le pas
             *  PROPRE au média (`WAMA_VOLETS §3-ter`) : un TEMPS dès qu'une vue a posé ceux de ce
             *  qu'on joue (une partition, les mesures d'un audio analysé — 2026-12-06, décision de
             *  Fabien), sinon une période de la cadence la plus fine (`stepSize`) — et ce pas-là
             *  aussi au-delà du dernier temps posé. */
            step: function (n) {
                axis.pause();
                var beat = beatAway(s.time, Number(n) || 1, false);
                axis.seek(beat != null ? beat : s.time + (Number(n) || 1) * axis.stepSize());
            },
            /** `n` MESURES plus loin (arrière si négatif), l'axe arrêté : au premier temps de la
             *  mesure, dans la grille posée par une vue — en arrière, d'abord au début de celle
             *  où l'on est, comme « piste précédente » d'un lecteur. Rend false sans elle (rien ne bouge : le
             *  tempo réglé ne dit pas où tombent les barres du morceau). */
            stepBar: function (n) {
                var beat = beatAway(s.time, Number(n) || 1, true);
                if (beat == null) return false;
                axis.pause();
                axis.seek(beat);
                return true;
            },

            /** Attache un <audio>/<video> comme SUIVEUR de l'axe — autant qu'il en faut. Un geste
             *  sur le média lui-même (son bouton, un clic dans son onde) est suivi par l'axe, comme
             *  une commande. `o.offset` le décale ; `o.play` et `o.seek(t)` le font jouer et le
             *  positionnent à la place de `el.play()` / `el.currentTime` — le lecteur qui le
             *  possède garde ainsi SES règles (lecture exclusive, position reposée quand le fichier
             *  devient positionnable) ; `o.sync` règle SON recalage ; `o.fps` déclare sa cadence ;
             *  `o.toggle` : un clic sur l'image lance ou arrête l'axe — le geste d'une vidéo dont
             *  les commandes sont ailleurs (bande du transport, surface) ; tant qu'elle montre ses
             *  contrôles natifs, c'est eux qui le font. `o.reverse` : son lecteur À REBOURS
             *  (`{play(t, rate), stop(), time(), level?()}`, `WamaReverseAudio.forMedia`) — il se fait
             *  entendre quand l'axe recule ; sans lui, le média reste muet en arrière. Rend la
             *  fonction qui le détache, lui seul. */
            attach: function (el, o) {
                if (!el) return function () {};
                axis.detach(el);
                o = o || {};
                var f = { el: el, offset: Number(o.offset) || 0,
                          play: typeof o.play === 'function' ? o.play : null,
                          seek: typeof o.seek === 'function' ? o.seek : null,
                          reverse: o.reverse && typeof o.reverse.play === 'function' ? o.reverse : null,
                          reverseRate: null,
                          sync: Object.assign({}, sync, o.sync || {}),
                          lastSeek: 0, pausedAt: null, playedAt: null, placedTo: null,
                          drift: null, catching: 0, ownRate: null, sounding: false, here: null,
                          starvedAt: null, dataAt: null,
                          // Le son que le média avait en arrivant : sa part du volume de l'axe.
                          volume0: isFinite(el.volume) ? el.volume : 1, muted0: !!el.muted,
                          ownSound: null };
                var dropCadence = o.fps ? axis.cadence(o.fps) : null;
                /** Le média EST-il censé jouer ? Sinon une pause qui arrive est la nôtre. */
                function expected() { return audible() && covers(f); }
                var handlers = {
                    loadedmetadata: function () {
                        if (isFinite(el.duration) && el.duration > 0) cover(el.duration - f.offset);
                        if (!s.playing) place(f);
                    },
                    play: function () {
                        if (ours(f.playedAt)) { f.playedAt = null; return; }
                        if (s.playing) return;
                        // Le bouton du média : une COMMANDE à l'axe, à une vitesse que le média tient.
                        if (!mediaPlaysAt(s.rate)) disengage();
                        axis.play();
                    },
                    pause: function () {
                        if (ours(f.pausedAt)) { f.pausedAt = null; return; }
                        // La fin du média n'arrête pas l'axe : un autre suiveur, ou une donnée, peut
                        // continuer (la fin de l'axe est la sienne).
                        if (el.ended || !expected()) return;
                        axis.pause();
                    },
                    // Un positionnement fait sur le média PENDANT la lecture (un clic dans l'onde du
                    // lecteur commun) : une commande — sinon l'axe le recalerait là où il était. Les
                    // siens, l'axe les reconnaît à la POSITION qu'il a demandée (`place`), jamais à
                    // leur instant : il en fait un au départ de la lecture, et un clic juste après
                    // passait pour le sien (mesuré au navigateur, partition du composer).
                    seeking: function () {
                        if (!s.playing) return;
                        if (f.placedTo != null && Math.abs(el.currentTime - f.placedTo) < 0.05) return;
                        var t = clamp(el.currentTime - f.offset, 0, end());
                        if (Math.abs(t - s.time) > f.sync.reseek) { f.here = el.currentTime; axis.seek(t); }
                    },
                    seeked: function () {
                        if (s.playing) return;           // pendant la lecture, `seeking` l'a dit
                        var t = clamp(el.currentTime - f.offset, 0, end());
                        if (Math.abs(t - s.time) > 0.01) { f.here = el.currentTime; axis.seek(t); }
                    },
                    // Une vitesse choisie sur le média (le menu d'une vidéo à contrôles natifs) : une
                    // commande — sinon le prochain recalage la défaisait. Les siennes, l'axe les
                    // reconnaît à la VALEUR qu'il a posée (`rateOf`) : l'événement arrive après coup,
                    // et le média porte alors la dernière vitesse demandée.
                    ratechange: function () {
                        var r = el.playbackRate;
                        if (!(r > 0) || f.ownRate == null || Math.abs(r - f.ownRate) < 1e-3) return;
                        axis.setRate(r);
                    },
                    // Des données arrivent : un média qui attend retient encore l'axe (`starved`).
                    progress: function () { f.dataAt = now(); },
                    // Le son réglé sur le média (ses contrôles natifs) : une commande à l'axe. Les
                    // siens, l'axe les reconnaît à la VALEUR qu'il a posée (`soundOf`).
                    volumechange: function () {
                        var own = f.ownSound;
                        if (own && Math.abs(el.volume - own[0]) < 1e-3 && !!el.muted === own[1]) return;
                        if (!own && el.volume === f.volume0 && !!el.muted === f.muted0) return;
                        f.volume0 = 1; f.muted0 = false;      // le geste parle pour ce média entier
                        soundSet = true; s.volume = clamp(el.volume, 0, 1); s.muted = !!el.muted;
                        followers.forEach(soundOf);
                        notify('sound');
                    },
                };
                if (o.toggle) handlers.click = function () { if (!el.controls) axis.toggle(); };
                Object.keys(handlers).forEach(function (k) { el.addEventListener(k, handlers[k]); });
                f.drop = function () {
                    Object.keys(handlers).forEach(function (k) { el.removeEventListener(k, handlers[k]); });
                    if (dropCadence) dropCadence();
                };
                followers.push(f);
                markTogether();
                if (isFinite(el.duration) && el.duration > 0) cover(el.duration - f.offset);
                if (s.playing) follow(f, null); else place(f);
                rateToFollowers();
                soundOf(f);
                notify('media');
                return function () { axis.detach(el); };
            },
            /** Détache le média `el` — ou TOUS les médias, sans argument. Un média détaché se tait. */
            detach: function (el) {
                var gone = followers.filter(function (f) { return !el || f.el === el; });
                if (!gone.length) return;
                followers = followers.filter(function (f) { return gone.indexOf(f) < 0; });
                gone.forEach(function (f) {
                    f.drop();
                    reverseStop(f);
                    hush(f);
                    if (f.el.getAttribute && f.el.getAttribute('data-wama-multiplay') === 'axis') {
                        f.el.removeAttribute('data-wama-multiplay');
                    }
                });
                markTogether();
                notify('media');
            },

            /** Le clavier du magnéto (`WAMA_DATA_WORLD §5`) : Espace, les flèches (un pas, Ctrl 1 s, Maj ±`jump` s, Alt six), Début/Fin,
             *  et J/K/L si un shuttle est donné (`WamaShuttle.create`). Le transport est une brique
             *  PRIORITAIRE du clavier commun (`wama-keys.js`, qui décide à qui revient une frappe :
             *  jamais pendant une saisie, ni à travers une modale, ni à la place d'un contrôle
             *  atteint au clavier) ; sans Ctrl/Alt/Méta (Ctrl+Z est à l'historique commun), sauf
             *  Ctrl+Espace, lecture/pause MÊME en saisie. Rend la fonction qui délie. */
            bindKeys: function (o) {
                o = o || {};
                var keys = axis.keys(o);
                var off = global.WamaKeys.register({ owner: 'media_transport', scope: 'page',
                                                     typing: ['Ctrl+Space'], handle: keys.handle,
                                                     up: keys.up });
                return function () { off(); keys.release(); };
            },
            /** Les touches du magnéto SANS inscription au clavier commun : `{handle(e) → prise ?,
             *  release()}`. Pour une couche qui garde le clavier (la visionneuse, `scope: 'layer'`)
             *  et lui passe ce qu'elle ne prend pas — le même magnéto que celui d'une surface. */
            keys: function (o) {
                o = o || {};
                var jump = Number(o.jump) || 5;
                var spaceTarget = null;
                /** Un média à CONTRÔLES NATIFS qui a le focus garde Espace : il le traite lui-même,
                 *  et sa lecture est une commande à l'axe. Le prendre aussi le basculait deux fois
                 *  (mesuré au navigateur sur la visionneuse : le lecteur natif l'écoute même quand la
                 *  frappe est prise). */
                function ownSpace(t) {
                    return !!(t && (t.tagName === 'VIDEO' || t.tagName === 'AUDIO') && t.controls);
                }
                // Toujours sous le nom du TRANSPORT (2026-12-08 : la visionneuse le contient, le réglage
                // d'un compte le suit) — l'option `owner`, que plus rien ne passait, est retirée.
                var owner = 'media_transport';
                /** Les défauts de CE magnéto : ceux du transport, ou — `o.preset`, `{action:
                 *  [touches]}` — ceux qu'en fait la brique qui le porte (la visionneuse garde un
                 *  saut sur ←/→), par la règle même d'une surcharge (`WamaKeys.resolve`). Résolus
                 *  une fois : la surcharge d'une page ou d'un compte s'y applique ensuite. */
                var defaults = (o.preset && global.WamaKeys && global.WamaKeys.resolve)
                    ? global.WamaKeys.resolve(TRANSPORT_KEYS, o.preset) : TRANSPORT_KEYS;
                /** L'ACTION d'une frappe (2026-11-12) : lue à la table du magnéto par le clavier
                 *  commun (`WamaKeys.action` — défauts `TRANSPORT_KEYS`, surcharges d'une page ou
                 *  d'un compte), plus jamais à la touche. Méta n'est à personne. */
                function actionOf(e) {
                    if (e.metaKey) return null;
                    var Keys = global.WamaKeys;
                    // Sans le clavier commun (un banc qui ne charge que l'axe) : la touche nue.
                    if (!Keys || !Keys.action) return TRANSPORT_KEYS[e.code] || null;
                    return Keys.action(e, owner, defaults);
                }
                /** Un pas de l'AXE (`DEFAULT_STEP`), la lecture arrêtée — le même temps partout,
                 *  quelles que soient les cadences posées (`step` va, lui, d'un temps posé, sinon
                 *  de la plus fine). */
                function nudge(n) { axis.pause(); axis.seek(s.time + n * DEFAULT_STEP); }
                function handle(e) {
                    if (o.enabled && !o.enabled()) return false;
                    switch (actionOf(e)) {
                        // Ctrl+Maj+Espace n'a jamais été au magnéto : Maj ne s'y ignore pas.
                        case 'toggle_always': if (e.shiftKey) return false; axis.toggle(); return true;
                        case 'toggle':
                            if (ownSpace(e.target)) return false;
                            axis.toggle(); spaceTarget = e.target; return true;
                        case 'nudge_back': nudge(-1); return true;
                        case 'nudge_forward': nudge(1); return true;
                        case 'jump_back_short': axis.jump(-1); return true;
                        case 'jump_forward_short': axis.jump(1); return true;
                        case 'jump_back': axis.jump(-jump); return true;
                        case 'jump_forward': axis.jump(jump); return true;
                        case 'jump_back_far': axis.jump(-jump * 6); return true;
                        case 'jump_forward_far': axis.jump(jump * 6); return true;
                        case 'step_back': axis.step(-1); return true;
                        case 'step_forward': axis.step(1); return true;
                        // Sans temps posés, Alt+, / Alt+. ne sont à personne.
                        case 'bar_back': return axis.stepBar(-1);
                        case 'bar_forward': return axis.stepBar(1);
                        case 'start': axis.seek(firstPlayed()); return true;
                        case 'end': if (s.duration) axis.seek(lastPlayed()); return true;
                        case 'forward': if (o.shuttle) { o.shuttle.forward(); return true; } return false;
                        case 'reverse': if (o.shuttle) { o.shuttle.reverse(); return true; } return false;
                        case 'stop': if (o.shuttle) { o.shuttle.stop(); return true; } return false;
                        case 'loop': axis.toggleLoop(); return true;
                        case 'metronome': axis.toggleMetronome(); return true;
                        case 'tempo_down': axis.nudgeTempo(-1); return true;
                        case 'tempo_up': axis.nudgeTempo(1); return true;
                        case 'tempo_down_more': axis.nudgeTempo(-5); return true;
                        case 'tempo_up_more': axis.nudgeTempo(5); return true;
                        case 'tempo_reset': axis.resetTempo(); return true;
                        case 'tempo_mode': axis.toggleTempoMode(); return true;
                        // Taper le tempo : la MÊME suite de frappes que le bouton « Tap », celle du
                        // métronome de CET axe (une par axe) — trouvée ici, pour tout magnéto, la
                        // visionneuse comprise (revérification du 2026-12-06 : elle n'avait pas T).
                        // `o.tap` la remplace ; sans métronome chargé, la touche n'est à personne.
                        case 'tap_tempo':
                            var tap = o.tap || (global.WamaMetronome && global.WamaMetronome.forAxis(axis).tap);
                            if (tap) { tap(); return true; }
                            return false;
                        default: return false;
                    }
                }
                // Espace pris au transport sur un contrôle cliqué : son relâché ne l'active pas
                // (un bouton s'active au relâché d'Espace). Le relâché vient du clavier commun, à
                // celui qui a pris l'appui (`up` d'une inscription) — la couche qui garde le
                // clavier (la visionneuse) le passe comme elle passe l'appui.
                function up(e) {
                    if (e.code === 'Space' && spaceTarget && e.target === spaceTarget) e.preventDefault();
                    if (e.code === 'Space') spaceTarget = null;
                }
                // Le shuttle RENDU par l'axe (Espace, arrivée au bord, lecture sur le média) : son
                // échelle repart du stop, sinon le prochain L reprendrait au cran d'avant.
                var unsubscribe = o.shuttle && o.shuttle.reset ? axis.subscribe(function (st) {
                    if (!st.shuttling && o.shuttle.speed && o.shuttle.speed() !== 0) o.shuttle.reset();
                }) : null;
                return {
                    handle: handle,
                    up: up,
                    release: function () { if (unsubscribe) unsubscribe(); },
                };
            },
        };
        return axis;
    }

    /** Les TEMPS de mesures connues (2026-12-06) : `bars` = `[{start, end, count, bar}]` (s ; `count`
     *  temps par mesure, `bar` son rang écrit) — chaque mesure partagée en `count` temps égaux, le
     *  premier `down` et porteur du rang (`measures`) ; une mesure sans fin ne donne que son premier
     *  temps. La grille que pose une vue qui connaît des mesures (`setBeats`) : une partition sur ses
     *  repères (`WamaScore.beatsOf`), les mesures d'un audio analysé (`wama-time-zone.js`). */
    function barBeats(bars) {
        var out = [];
        (bars || []).forEach(function (m) {
            var from = Number(m.start), to = Number(m.end), count = Math.max(1, Math.round(Number(m.count)) || 1);
            if (!isFinite(from)) return;
            var whole = isFinite(to) && to > from;
            for (var k = 0; k < (whole ? count : 1); k++) {
                var beat = { t: whole ? from + (to - from) * k / count : from, down: k === 0 };
                if (k === 0 && m.bar != null && isFinite(m.bar)) beat.bar = Number(m.bar);
                out.push(beat);
            }
        });
        return out;
    }

    global.WamaAxis = {
        create: create, formatTime: formatTime, parseTime: parseTime, barBeats: barBeats,
        MEDIA_MAX_RATE: MEDIA_MAX_RATE, MEDIA_MIN_RATE: MEDIA_MIN_RATE, SPEED_BOUNDS: SPEED_BOUNDS, SYNC: SYNC, DEFAULT_STEP: DEFAULT_STEP,
        TRANSPORT_KEYS: TRANSPORT_KEYS, DEFAULT_TEMPO: DEFAULT_TEMPO, TEMPO_BOUNDS: TEMPO_BOUNDS,
        TEMPO_SPEED: TEMPO_SPEED, TEMPO_MODES: TEMPO_MODES, TEMPO_SOURCE: TEMPO_SOURCE,
    };
})(window);
