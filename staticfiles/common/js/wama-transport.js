/**
 * wama-transport.js — le TRANSPORT commun : les COMMANDES du temps, et rien d'autre (2026-10-21,
 * ROUTE §F3b ; redécoupage décidé par Fabien le même jour).
 *
 * Quatre niveaux, chacun à sa place : l'AXE est le temps (`wama-axis.js`) ; le TRANSPORT lui
 * envoie des commandes — ce module, montable PARTOUT (`WamaTransport.mount(hôte, cfg)`) : la
 * surface (enveloppe `media_transport`) et le magnéto du monde Data (`WAMA_DATA_WORLD §5bis`) ;
 * l'aperçu a, depuis le 2026-11-05, l'axe et SES touches (`WamaAxis.keys`) sous les contrôles
 * natifs de ses vidéos, et depuis le 2026-11-16 la BANDE FINE d'ici à leur place dans la visionneuse
 * (`strip`, ses touches restant celles de la couche) ; les VUES regardent l'axe (ligne de temps
 * `wama-timeline.js`, vidéo, partition) ; les OUTILS DE DOMAINE agissent pendant la lecture (modes
 * d'écriture du transcriber). Le transport ne connaît ni média, ni vue, ni donnée : il pilote
 * l'axe, jamais une vue — c'est la vue qui s'abonne.
 *
 * Il ne réécrit rien de ce qui existe : J/K/L sont ceux de `WamaShuttle`, Espace, ←/→ et
 * Début/Fin le clavier de l'axe, l'arrière silencieux celui de l'axe.
 *
 * Options (toutes facultatives ; sans elles, le magnéto de la partition du composer) :
 *   jump    saut des boutons et de Maj+←/→ (5 s)
 *   speed   par défaut, la vitesse d'un lecteur vidéo (2026-12-14, Fabien : « un slider et des
 *           boutons comme dans youtube […] le choix fin + les états ») : un bouton qui la dit, et
 *           son panneau — curseur FIN logarithmique sur les bornes du réglage commun
 *           (`WamaAxis.SPEED_BOUNDS`, 1/100 à 100), − / + d'un cran fin, et les ÉTATS (`RATES`)
 *           | 'steps' (− / valeur / +, de 0,5 à 2 par 0,25)
 *           | 'slider' (vitesse CONTINUE : curseur logarithmique signé, de −32 à +32)
 *   goto    champ « aller à » (m:ss, h:mm:ss, virgule admise) — l'axe dit `goto` à ses abonnés :
 *           la ligne de temps recentre sa fenêtre, la liste choisit le segment
 * Les commandes que d'autres lecteurs avaient et que le commun n'avait pas (2026-11-15, marche ②
 * de la cartographie du 12/11 — `ROUTE §F3b` : « on complète le commun, par option, puis on
 * porte ») ; aucune n'est montrée sans son option, une page d'aujourd'hui ne change pas :
 *   step      boutons « pas précédent / suivant » (`axis.step`, la lecture arrêtée — touches , .)
 *   stop      bouton arrêt : pause ET retour au début (`axis.stop`)
 *   reverse   bouton lecture arrière, un cran de shuttle (J) — demande `WamaShuttle`
 *   position  curseur de POSITION : glisser = y aller (celui des contrôles natifs d'une vidéo)
 *   remaining l'horloge dit aussi le temps RESTANT
 *   volume    muet et curseur de volume, pour tous les médias que l'axe suit (`axis.setVolume`)
 *   remember  la position est GARDÉE (toutes les 2 s, au navigateur) et reprise à l'ouverture —
 *             sous la clé que donne qui monte le transport (`cfg.key` : la page et son élément)
 *   strip     la BANDE FINE : une ligne étroite sans retour à la ligne, sans bouton de début ni
 *             de saut (leurs touches restent) — celle qu'on glisse sous un média
 *   loop      ⚠ PRÉSENTE PAR DÉFAUT (2026-11-26, Fabien : « ça servira partout ») — la lecture en
 *             boucle de la SÉLECTION de l'axe (les segments choisis sur une vue), sinon de tout
 *             l'axe (`axis.toggleLoop`, Maj+L) ; `loop: false` la retire
 *   metronome ⚠ PRÉSENT PAR DÉFAUT (2026-12-05, Fabien : « un métronome accessible partout où il y a
 *             de la lecture ») — les temps de l'axe entendus (`wama-metronome.js`, Maj+M) : la
 *             grille qu'une vue y pose, sinon le tempo réglé, que le transport montre quand le
 *             métronome bat sans grille (battements par minute, temps par mesure, « Tap » : taper
 *             le rythme) ; `metronome: false` le retire — et avec lui la CONSIGNE DE TEMPO, qui en
 *             partage le tempo (2026-12-05) : la vitesse réglée en bpm au clavier (U / O ±1,
 *             Maj ±5, I le tempo d'origine, Alt+I la vitesse fixe ou le tempo fixe (tenu à chaque mesure),
 *             T taper le tempo), montrée dès que le tempo du morceau est connu
 * Et dans `cfg` (qui monte, pas ce qu'on montre) : `keys: false` — le transport n'inscrit pas ses
 * touches au clavier de la page, parce que son hôte les donne déjà à l'axe (une COUCHE du clavier
 * comme la visionneuse, `WamaAxis.keys`) ; sans lui, une bande par média montré inscrirait autant
 * de magnétos à la page.
 * Jusqu'à ce redécoupage, l'onde fenêtrée et ses couches, le zoom, la bande de qualité, la
 * minimap, l'outil Bornes et les modes d'écriture étaient aussi des options d'ici : les premiers
 * sont la VUE `wama-timeline.js`, les derniers la brique `playback_writing`.
 */
(function (global) {
    'use strict';

    var RATES = [0.5, 0.75, 1, 1.25, 1.5, 1.75, 2];
    var SPEED_MIN = 0.5, SPEED_MAX = 2, SPEED_STEP = 0.25;
    // La vitesse CONTINUE (`speed: 'slider'`) : un curseur logarithmique SIGNÉ, de −MAX_RATE à
    // +MAX_RATE — le même maximum dans les deux sens (décision de Fabien, 2026-11-16), celui des
    // crans du shuttle. Au milieu, la plus lente (±MIN_RATE) ; à droite l'avant, à gauche l'arrière.
    // Le maximum se LIT aux crans du shuttle (`WamaShuttle.DEFAULT_LEVELS`, requis par la brique) :
    // une seule déclaration de la vitesse la plus haute ; sans shuttle, celui de la liste.
    var MIN_RATE = 0.25, SLIDER_SPAN = 100;
    var MAX_RATE = global.WamaShuttle ? Math.max.apply(null, global.WamaShuttle.DEFAULT_LEVELS)
                                      : RATES[RATES.length - 1];

    // Le curseur FIN de la vitesse choisie (par défaut, 2026-12-14) : logarithmique sur les bornes du
    // réglage commun de vitesse (`WamaAxis.SPEED_BOUNDS` — celles de la courbe), au millième de leur
    // étendue (un cran ≈ 1 % de la vitesse) ; − / + avancent de 5 %, sur un nombre lisible.
    var FINE_SPAN = 1000, NUDGE = 1.05;
    function speedBounds() {
        var b = global.WamaAxis && global.WamaAxis.SPEED_BOUNDS;
        return b && b.length === 2 ? b : [MIN_RATE, MAX_RATE];
    }
    /** `r` à `digits` chiffres significatifs. */
    function significant(r, digits) {
        if (!(r > 0)) return r;
        var k = Math.pow(10, digits - 1 - Math.floor(Math.log(r) / Math.LN10));
        return Math.round(r * k) / k;
    }
    /** Position du curseur fin (0…FINE_SPAN) → vitesse, à trois chiffres significatifs. */
    function fineRateAt(p) {
        var b = speedBounds();
        p = Math.max(0, Math.min(FINE_SPAN, Number(p) || 0));
        return Math.max(b[0], Math.min(b[1], significant(b[0] * Math.pow(b[1] / b[0], p / FINE_SPAN), 3)));
    }
    /** Vitesse → position du curseur fin. */
    function finePositionOf(r) {
        var b = speedBounds();
        r = Math.max(b[0], Math.min(b[1], r > 0 ? r : 1));
        return FINE_SPAN * Math.log(r / b[0]) / Math.log(b[1] / b[0]);
    }
    /** Un cran fin depuis `r` (`dir` : −1 ou +1) : 5 %, sur deux chiffres significatifs — un nombre
     *  qui se lit (1 → 1,1 → 1,2…), qui avance toujours, dans les bornes. */
    function nudged(r, dir) {
        // Un cran de 5 % change toujours un nombre à deux chiffres significatifs (le pas d'arrondi
        // vaut au plus 10 % de la valeur, à 10 : l'arrondi ne la ramène jamais).
        var b = speedBounds(), out = significant((r > 0 ? r : 1) * Math.pow(NUDGE, dir), 2);
        return Math.max(b[0], Math.min(b[1], out));
    }

    /** Position du curseur (−SPAN…SPAN) → vitesse signée, arrondie à une valeur lisible. */
    function rateAt(p) {
        var m = MIN_RATE * Math.pow(MAX_RATE / MIN_RATE, Math.min(SLIDER_SPAN, Math.abs(p)) / SLIDER_SPAN);
        var grain = m < 2 ? 0.05 : (m < 8 ? 0.25 : 1);
        m = Math.max(MIN_RATE, Math.min(MAX_RATE, Math.round(m / grain) * grain));
        return (p < 0 ? -1 : 1) * Math.round(m * 100) / 100;
    }
    /** Vitesse signée → position du curseur. */
    function positionOf(r) {
        var m = Math.max(MIN_RATE, Math.min(MAX_RATE, Math.abs(r) || 1));
        var p = SLIDER_SPAN * Math.log(m / MIN_RATE) / Math.log(MAX_RATE / MIN_RATE);
        return r < 0 ? -Math.max(p, 1) : p;
    }

    /** Le libellé de la vitesse — UN pour tout WAMA : la vitesse choisie, ou le cran du shuttle
     *  (ou une vitesse arrière posée au curseur). Sous une PISTE DE VITESSE (2026-12-07,
     *  `axis.setSpeedTrack`), la vitesse JOUÉE suit la choisie : `1× → 1,4×` — l'écran ne dit plus
     *  « 1× » quand on joue à 1,4×. Sous une courbe qui MÈNE (`curveLeads`, 2026-12-10, Fabien : la
     *  vitesse que donne la ligne de temps, pas la consigne), la vitesse jouée seule. */
    function speedLabel(st) {
        if (st.shuttling || st.rate < 0) return (st.rate > 0 ? '▶▶ ' + st.rate : '◀◀ ' + (-st.rate)) + '×';
        if (st.curveLeads) return '∿ ' + speedText(st.rate) + '×';
        var chosen = speedText(st.speed) + '×';
        return drifts(st) ? chosen + ' → ' + speedText(st.rate) + '×' : chosen;
    }
    /** Une vitesse qui se lit : `1.0`, `1.25`, `0.05` (deux chiffres significatifs sous 0,1), `12.5`,
     *  `100` (au dixième à partir de 10). */
    function speedText(v) {
        if (v >= 10) return String(Math.round(v * 10) / 10);
        return v >= 0.1 ? v.toFixed(2).replace(/0$/, '') : String(significant(v, 2));
    }
    /** La vitesse jouée s'écarte-t-elle de la choisie (une piste de vitesse, en avant) ? */
    function drifts(st) {
        return !!st.speedTrack && !st.curveLeads && !st.shuttling && st.rate > 0 && Math.abs(st.rate - st.speed) > 0.005;
    }

    function el(tag, cls, attrs) {
        var e = document.createElement(tag);
        if (cls) e.className = cls;
        Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
        return e;
    }

    function button(name, icon, title, text) {
        var b = el('button', 'btn btn-sm btn-outline-emphasis', { type: 'button', 'data-transport': name, title: title });
        b.innerHTML = (icon ? '<i class="fas ' + icon + '"></i>' : '') + (text ? ' ' + text : '');
        return b;
    }

    function mount(host, cfg) {
        cfg = cfg || {};
        var o = cfg.options || {};
        var Axis = global.WamaAxis;
        var axis = cfg.axis;
        var jump = Number(o.jump) || 5;
        host.classList.add('wama-transport');

        // ── La rangée de commandes ──────────────────────────────────────────────────────────
        var bar = el('div', 'wama-transport-bar');
        var toStart = button('start', 'fa-backward-step', 'Début');
        var back = button('skip-back', o.speed === 'steps' ? 'fa-backward' : 'fa-rotate-left',
                          'Reculer ' + jump + ' s', o.speed === 'steps' ? jump + 's' : '');
        var play = button('play', 'fa-play', 'Lecture / pause');
        var fwd = button('skip-fwd', '', 'Avancer ' + jump + ' s',
                         o.speed === 'steps' ? jump + 's <i class="fas fa-forward"></i>' : '<i class="fas fa-rotate-right"></i>');
        var clock = el('span', 'wama-transport-clock', { 'data-transport': 'clock' });
        // Les commandes en option (marche ②) se rangent autour de la lecture, du plus large au plus
        // fin : début, saut, pas, [arrière, arrêt] lecture, pas, saut.
        var shuttle = global.WamaShuttle ? global.WamaShuttle.forAxis(axis) : null;
        var stepBack = o.step ? button('step-back', 'fa-caret-left', 'Pas précédent') : null;
        var stepFwd = o.step ? button('step-fwd', 'fa-caret-right', 'Pas suivant') : null;
        var reverse = (o.reverse && shuttle) ? button('reverse', 'fa-play fa-flip-horizontal', 'Lecture arrière') : null;
        var stop = o.stop ? button('stop', 'fa-stop', 'Arrêt : pause et retour au début') : null;
        // La lecture EN BOUCLE (2026-11-26, demande de Fabien : « ça servira partout ») : sur TOUT
        // transport, sauf `loop: false` — elle parcourt la sélection de l'axe (les segments choisis
        // sur une vue), sinon tout l'axe.
        var LOOP_TITLE = 'Lecture en boucle (Maj+L) : ';
        var loopBtn = o.loop === false ? null
            : button('loop', 'fa-repeat', LOOP_TITLE + 'toute la ligne de temps');
        if (loopBtn) loopBtn.setAttribute('aria-pressed', 'false');
        // Le MÉTRONOME (2026-12-05) : sur TOUT transport comme la boucle, sauf `metronome: false` ;
        // il demande sa vue (`WamaMetronome`), comme la lecture arrière demande le shuttle. MONTRÉ
        // pour la musique seulement (2026-12-09, `WamaMetronome.offered`, `showMetronome`).
        var METRONOME_TITLE = 'Métronome (Maj+M) : ';
        var metroBtn = (o.metronome === false || !global.WamaMetronome || !axis) ? null
            : button('metronome', '', METRONOME_TITLE + 'tempo réglé');
        // Le TEMPS DU MONTAGE (2026-12-14, Fabien : « monté par défaut + bascule ») : sous une coupe,
        // le compteur, la position et « aller à » disent le temps de ce qu'on regarde ; ce bouton
        // revient au temps du FICHIER entier (voir les trous). Montré sous une coupe seulement ; la
        // conversion est celle de l'axe (`axis.editedTime` / `sourceTime`).
        var WHOLE_TITLE = 'Temps du montage ou du fichier entier : ';
        var wholeBtn = axis && axis.setWholeFile ? button('whole-file', 'fa-film', WHOLE_TITLE) : null;
        if (wholeBtn) { wholeBtn.hidden = true; wholeBtn.setAttribute('aria-pressed', 'false'); }
        if (metroBtn) {
            metroBtn.setAttribute('aria-pressed', 'false');
            metroBtn.innerHTML = global.WamaMetronome.ICON || '';     // son icône, déclarée par sa brique
        }
        // Ses RÉGLAGES (2026-12-06, Fabien : « qu'il ait sa propre brique UI ») : le panneau du
        // métronome (`WamaMetronome.panel` — ce qu'il bat, son son, sa division, son volume), ouvert
        // à côté de son bouton ; construit au premier clic.
        var metroMenu = (metroBtn && global.WamaMetronome.menu)
            ? global.WamaMetronome.menu(axis, { attr: 'data-transport', name: 'metronome-settings', split: true })
            : null;
        // La CONSIGNE DE TEMPO (2026-12-05, décision de Fabien, `ROUTE §10.7`) : avec le métronome,
        // dont elle partage le tempo — montrée dès que celui du morceau est connu (une grille de
        // temps, un tempo réglé qu'on a donné). Elle se règle au clavier, comme J/K/L la vitesse.
        var TEMPO_TITLE = 'Consigne de tempo — U / O : −1 / +1 bpm, Maj : ±5, I : tempo d\'origine, '
                        + 'Alt+I : vitesse fixe ou tempo fixe, T : taper le tempo';
        // Le nom de chaque mode de la consigne (`WamaAxis` `TEMPO_MODES`), dit par le badge — choisis
        // par Fabien le 2026-12-06 (« proportion » était ambigu) : la vitesse reste celle qu'on a
        // réglée, ou le tempo reste celui qu'on a demandé, mesure après mesure.
        var TEMPO_MODE_NAMES = { ratio: 'vitesse fixe', bar: 'tempo fixe' };
        var tempoTarget = metroBtn ? el('span', 'badge text-bg-secondary wama-transport-tempo-target',
                                        { 'data-transport': 'tempo-target', title: TEMPO_TITLE }) : null;
        if (tempoTarget) tempoTarget.hidden = true;
        // La BANDE FINE (`strip`) : une ligne étroite, celle qu'on glisse sous un média. Début et
        // sauts n'y ont pas de bouton (leurs touches restent) ; le reste suit les options tirées.
        if (o.strip) host.classList.add('wama-transport-strip');
        (o.strip ? [stepBack, reverse, stop, play, stepFwd, loopBtn, metroBtn, metroMenu, tempoTarget, wholeBtn]
                 : [toStart, back, stepBack, reverse, stop, play, stepFwd, fwd, loopBtn, metroBtn, metroMenu, tempoTarget, wholeBtn]).forEach(function (b) {
            if (b) bar.appendChild(b);
        });
        // Le TEMPO RÉGLÉ : montré quand le métronome bat sans grille de temps (décision de Fabien,
        // « Tempo réglable » ; « avec un tap tempo pour simplifier le réglage ») — la construction
        // du métronome (`WamaMetronome.tempoControls`), celle de son panneau.
        var tempo = null, metro = null;
        if (metroBtn) {
            metro = global.WamaMetronome.forAxis(axis);
            tempo = global.WamaMetronome.tempoControls(axis, 'data-transport');
            bar.appendChild(tempo.node);
            metroBtn.addEventListener('click', function () { axis.toggleMetronome(); });
        }

        var rate = null, speedLabelEl = null, speedSlider = null, speedDragging = false;
        var ratePanel = null, rateValue = null, fine = null, fineDragging = false, lastState = null, presets = [];
        if (o.speed === 'slider') {
            speedSlider = el('input', 'form-range wama-transport-speed-slider',
                             { type: 'range', min: String(-SLIDER_SPAN), max: String(SLIDER_SPAN), step: '1',
                               value: String(positionOf(1)), 'data-transport': 'speed-slider',
                               title: 'Vitesse — à gauche l\'arrière, à droite l\'avant (jusqu\'à ×' + MAX_RATE
                                      + ') ; double-clic : ×1', 'aria-label': 'Vitesse' });
            speedLabelEl = el('span', 'badge bg-secondary wama-transport-speed', { 'data-transport': 'speed-label' });
            speedSlider.addEventListener('input', function () {
                speedDragging = true;
                if (shuttle) shuttle.reset();
                axis.setRate(rateAt(Number(speedSlider.value) || 0));
            });
            speedSlider.addEventListener('change', function () { speedDragging = false; });
            speedSlider.addEventListener('dblclick', function () {
                if (shuttle) shuttle.reset();
                axis.setRate(1);
            });
            bar.appendChild(el('span', 'text-body-secondary ms-2')).innerHTML = '<i class="fas fa-gauge-high"></i>';
            bar.appendChild(speedSlider);
            bar.appendChild(speedLabelEl);
        } else if (o.speed === 'steps') {
            var down = button('speed-down', 'fa-minus', 'Ralentir');
            speedLabelEl = el('span', 'badge bg-secondary wama-transport-speed', { 'data-transport': 'speed-label' });
            var up = button('speed-up', 'fa-plus', 'Accélérer');
            var bump = function (d) {
                // Sous une courbe qui MÈNE, le pas part de la vitesse qu'on entend (la consigne prise).
                var from = axis.curveLeads && axis.curveLeads() ? axis.playedSpeed() : axis.speed();
                axis.setSpeed(Math.max(SPEED_MIN, Math.min(SPEED_MAX, Math.round((from + d) * 100) / 100)));
            };
            down.addEventListener('click', function () { bump(-SPEED_STEP); });
            up.addEventListener('click', function () { bump(SPEED_STEP); });
            bar.appendChild(el('span', 'text-body-secondary ms-2')).innerHTML = '<i class="fas fa-gauge-high"></i>';
            [down, speedLabelEl, up].forEach(function (b) { bar.appendChild(b); });
        } else {
            // La vitesse d'un LECTEUR VIDÉO (2026-12-14) : le bouton la dit (`speedLabel`) ; son panneau,
            // construit à la première ouverture (celle du métronome, `WamaMetronome.menu`), porte le
            // curseur fin, − / + et les états. Ouvert par Bootstrap (`data-bs-toggle`).
            var rateWrap = el('span', 'dropdown wama-transport-rate-menu');
            rate = el('button', 'btn btn-sm btn-outline-emphasis dropdown-toggle wama-transport-rate',
                      { type: 'button', 'data-transport': 'rate', 'aria-expanded': 'false',
                        title: 'Vitesse de lecture — curseur fin, − / +, vitesses usuelles',
                        'data-bs-toggle': 'dropdown', 'data-bs-auto-close': 'outside',
                        'data-bs-popper-config': '{"strategy":"fixed"}' });
            rate.textContent = speedText(axis && axis.speed ? axis.speed() : 1) + '×';
            ratePanel = el('div', 'dropdown-menu p-2 wama-transport-rate-panel');
            rateWrap.appendChild(rate);
            rateWrap.appendChild(ratePanel);
            rate.addEventListener('show.bs.dropdown', buildRatePanel);
            rate.addEventListener('click', function (e) {
                buildRatePanel();
                if (e && e.stopPropagation) e.stopPropagation();
            });
            bar.appendChild(rateWrap);
        }
        /** Le panneau de la vitesse : − / valeur / +, le curseur fin, les états (`RATES`). */
        function buildRatePanel() {
            if (fine || !ratePanel) return;
            var row = el('div', 'wama-transport-rate-row');
            var slower = button('rate-down', 'fa-minus', 'Ralentir d\'un cran (5 %)');
            rateValue = el('span', 'wama-transport-rate-value', { 'data-transport': 'rate-value' });
            var faster = button('rate-up', 'fa-plus', 'Accélérer d\'un cran (5 %)');
            [slower, rateValue, faster].forEach(function (b) { row.appendChild(b); });
            var b = speedBounds();
            fine = el('input', 'form-range wama-transport-rate-fine',
                      { type: 'range', min: '0', max: String(FINE_SPAN), step: '1', 'data-transport': 'rate-fine',
                        value: String(Math.round(finePositionOf(1))), 'aria-label': 'Vitesse',
                        title: 'Vitesse, de ×' + speedText(b[0]) + ' à ×' + b[1] + ' — double-clic : ×1 ; '
                               + 'un son se tait hors de ×0,25 à ×4, la lecture continue' });
            // Les BORNES du curseur, dites sous lui.
            var ends = el('div', 'wama-transport-rate-ends');
            ends.appendChild(el('span')).textContent = '×' + speedText(b[0]);
            ends.appendChild(el('span')).textContent = '×' + speedText(b[1]);
            var states = el('div', 'wama-transport-rate-presets');
            RATES.forEach(function (r) {
                var preset = el('button', 'btn btn-sm btn-outline-secondary',
                                { type: 'button', 'data-transport': 'rate-preset', 'data-rate': String(r) });
                preset.textContent = '×' + r;
                preset.addEventListener('click', function () { choose(r); });
                states.appendChild(preset);
                presets.push(preset);
            });
            slower.addEventListener('click', function () { choose(nudged(shownRate(), -1)); });
            faster.addEventListener('click', function () { choose(nudged(shownRate(), 1)); });
            fine.addEventListener('input', function () { fineDragging = true; choose(fineRateAt(fine.value)); });
            fine.addEventListener('change', function () { fineDragging = false; });
            fine.addEventListener('dblclick', function () { choose(1); });
            [row, fine, ends, states].forEach(function (n) { ratePanel.appendChild(n); });
            if (lastState) showRate(lastState);
        }
        /** Poser la vitesse choisie — un geste du transport : le shuttle est rendu. */
        function choose(r) {
            if (shuttle) shuttle.reset();
            axis.setRate(r);
        }
        /** La vitesse que le panneau montre : la CHOISIE (ce que son geste pose) — la jouée sous une
         *  courbe qui mène, au shuttle ou en arrière (règle du curseur `slider`, plus bas). */
        function shownRate() {
            var st = lastState;
            if (!st) return 1;
            return st.shuttling || st.rate < 0 || st.curveLeads ? Math.abs(st.rate) || 1 : st.speed;
        }
        /** Le bouton et le panneau disent la vitesse. */
        function showRate(st) {
            var said = speedLabel(st);
            if (rate.textContent !== said) rate.textContent = said;
            if (rateValue) rateValue.textContent = said;
            if (fine && !fineDragging) {
                var at = String(Math.round(finePositionOf(shownRate())));
                if (fine.value !== at) fine.value = at;
            }
            // L'état choisi se voit — un état, pas une vitesse que la courbe ou le shuttle donne.
            var on = st.shuttling || st.rate < 0 || st.curveLeads ? null : st.speed;
            presets.forEach(function (b) { b.classList.toggle('active', Number(b.getAttribute('data-rate')) === on); });
        }
        // Le curseur de POSITION : dans la rangée, il prend la place qui reste.
        var position = null, dragging = false;
        if (o.position) {
            position = el('input', 'form-range wama-transport-position',
                          { type: 'range', min: '0', max: '0', step: '0.01', value: '0',
                            'data-transport': 'position', title: 'Position — glisser pour y aller',
                            'aria-label': 'Position' });
            position.addEventListener('input', function () {
                dragging = true;
                axis.seek(axis.sourceTime ? axis.sourceTime(Number(position.value) || 0) : Number(position.value) || 0);
            });
            position.addEventListener('change', function () { dragging = false; });
            bar.appendChild(position);
        }
        bar.appendChild(clock);

        var mute = null, volume = null;
        if (o.volume) {
            mute = button('mute', 'fa-volume-high', 'Couper / rétablir le son');
            volume = el('input', 'form-range wama-transport-volume',
                        { type: 'range', min: '0', max: '1', step: '0.05', value: '1',
                          'data-transport': 'volume', title: 'Volume', 'aria-label': 'Volume' });
            mute.addEventListener('click', function () { axis.setMuted(!axis.muted()); });
            volume.addEventListener('input', function () { axis.setVolume(Number(volume.value)); });
            bar.appendChild(mute);
            bar.appendChild(volume);
        }

        var gotoInp = null;
        if (o.goto) {
            gotoInp = el('input', 'form-control form-control-sm wama-transport-goto',
                         { type: 'text', 'data-transport': 'goto', placeholder: 'mm:ss',
                           title: 'Aller à un timecode (mm:ss ou hh:mm:ss) — Entrée' });
            var gotoBtn = button('goto-btn', 'fa-arrow-right-to-bracket', 'Aller au timecode');
            bar.appendChild(el('span', 'text-body-secondary ms-2')).innerHTML = '<i class="fas fa-clock"></i>';
            bar.appendChild(gotoInp);
            bar.appendChild(gotoBtn);
            gotoBtn.addEventListener('click', function () { gotoTimecode(); });
            gotoInp.addEventListener('keydown', function (e) {
                if (e.key === 'Enter') { e.preventDefault(); gotoTimecode(); }
            });
        }
        host.appendChild(bar);

        if (stepBack) stepBack.addEventListener('click', function () { axis.step(-1); });
        if (stepFwd) stepFwd.addEventListener('click', function () { axis.step(1); });
        if (reverse) reverse.addEventListener('click', function () { shuttle.reverse(); });
        // L'arrêt REND le shuttle d'abord (son K) : sinon l'axe gardait la vitesse arrière.
        if (stop) stop.addEventListener('click', function () { if (shuttle) shuttle.stop(); axis.stop(); });
        if (loopBtn) loopBtn.addEventListener('click', function () { axis.toggleLoop(); });
        if (wholeBtn) wholeBtn.addEventListener('click', function () { axis.setWholeFile(!axis.wholeFile()); });
        // (le métronome et son tempo réglé : plus haut, avec leurs contrôles)

        // La position GARDÉE : reprise une fois, quand la durée est connue ; gardée toutes les 2 s.
        var remember = (o.remember && cfg.key) ? 'wama.transport.position.' + cfg.key : null;
        var restored = !remember, keptAt = 0;
        function stored() {
            try { return Number(global.localStorage.getItem(remember)); } catch (e) { return NaN; }
        }
        function keep(t) {
            try { global.localStorage.setItem(remember, String(Math.round(t * 100) / 100)); } catch (e) { /* pas de stockage */ }
        }

        toStart.addEventListener('click', function () { axis.seek(axis.beginning ? axis.beginning() : 0); });
        back.addEventListener('click', function () { axis.jump(-jump); });
        fwd.addEventListener('click', function () { axis.jump(jump); });
        play.addEventListener('click', function () { axis.toggle(); });
        if (axis && cfg.keys !== false) axis.bindKeys({ jump: jump, shuttle: shuttle });

        /** Aller à un timecode — lecture COMMUNE du temps ; l'axe dit `goto` à ceux qui regardent. */
        function gotoTimecode() {
            var sec = Axis.parseTime(gotoInp && gotoInp.value);
            if (sec == null) {
                if (gotoInp) { gotoInp.classList.add('is-invalid'); setTimeout(function () { gotoInp.classList.remove('is-invalid'); }, 1200); }
                return;
            }
            var D = axis.duration();
            if (axis.edited && axis.edited()) { axis.seek(axis.sourceTime(sec), 'goto'); return; }
            axis.seek(D ? Math.min(sec, D) : sec, 'goto');
        }

        // Échap à une saisie du transport (« aller à ») rend le clavier — par le clavier commun
        // (`WamaKeys`) : la brique a la main quand le focus est chez elle.
        global.WamaKeys.register({ owner: 'media_transport', scope: 'brick', root: host, typing: ['Escape'],
                                   handle: function (e) {
            if (e.key !== 'Escape' || !global.WamaKeys.typing(e.target)) return false;
            e.target.blur();
            return true;
        } });

        // ── L'abonnement à l'axe ────────────────────────────────────────────────────────────
        // L'icône du bouton lecture change de CLASSE, et seulement quand l'état change (2026-10-28,
        // relevé par Fabien : un clic sur « pause » pendant la lecture était perdu). L'axe parle à
        // chaque image : réécrire le bouton remplaçait l'icône sous le pointeur entre l'appui et le
        // relâché, et le navigateur ne reconnaissait plus un clic.
        var playIcon = play.querySelector('i'), shownPlaying = null;
        var muteIcon = mute ? mute.querySelector('i') : null, shownSound = null;
        var shownLoop = null, shownMetronome = null, shownTempo = null, shownWhole = null;
        /** Le métronome dit s'il bat et sur quoi (sa source choisie, sinon la grille qui vaut) ; le
         *  tempo réglé ne se montre que quand c'est lui qu'il bat. */
        function showMetronome(st, force) {
            var b = metro.beating(), offered = global.WamaMetronome.offered(axis);
            var metroShown = [!!st.metronome, b.label, offered].join(':');
            if (!force && metroShown === shownMetronome && st.reason !== 'beats') return;
            shownMetronome = metroShown;
            // Montré pour la musique seulement, ou tant qu'il bat (`WamaMetronome.offered`) ; sa
            // flèche de réglages suit d'elle-même (`menu`).
            metroBtn.hidden = !offered;
            metroBtn.classList.toggle('active', !!st.metronome);
            metroBtn.setAttribute('aria-pressed', st.metronome ? 'true' : 'false');
            var t = axis.tempo();
            metroBtn.title = METRONOME_TITLE + (b.tempo
                ? 'tempo réglé, ' + t.bpm + ' bpm, ' + t.perBar + ' temps par mesure' : b.label);
            tempo.refresh(!!st.metronome && b.tempo);
        }
        if (metro) metro.onChange(function () { showMetronome({ metronome: axis.metronome(), reason: 'settings' }, true); });
        if (axis) axis.subscribe(function (st) {
            // La consigne de tempo : réécrite quand ce qu'elle dit change (le tempo d'un morceau joué
            // en direct bouge d'une mesure à l'autre : à vitesse fixe, la consigne le suit).
            if (tempoTarget && axis.tempoTarget) {
                var tt = axis.tempoTarget(), tempoShown = [tt.bpm, tt.source, tt.mode].join(':');
                if (tempoShown !== shownTempo) {
                    shownTempo = tempoShown;
                    tempoTarget.hidden = tt.bpm == null;
                    if (tt.bpm != null) {
                        tempoTarget.textContent = '♩ ' + tt.bpm + ' bpm · ' + (TEMPO_MODE_NAMES[tt.mode] || tt.mode);
                        tempoTarget.title = TEMPO_TITLE + ' — morceau ' + (tt.mode === 'bar' ? 'ici ' : '')
                            + '≈ ' + tt.source + ' bpm, consigne ' + (tt.mode === 'bar'
                                ? 'tenue à chaque mesure' : 'à vitesse fixe (×' + tt.speed + ')');
                    }
                }
            }
            // Le métronome dit s'il bat et sur quoi ; le tempo réglé ne se montre que sans grille.
            if (metroBtn) showMetronome(st);
            if (st.playing !== shownPlaying) {
                shownPlaying = st.playing;
                playIcon.className = 'fas ' + (st.playing ? 'fa-pause' : 'fa-play');
            }
            // Le bouton boucle dit s'il est engagé et ce qu'il parcourt — réécrit quand cela change.
            var loopShown = loopBtn ? [!!st.looping, st.selected || 0].join(':') : null;
            if (loopBtn && loopShown !== shownLoop) {
                shownLoop = loopShown;
                loopBtn.classList.toggle('active', !!st.looping);
                loopBtn.setAttribute('aria-pressed', st.looping ? 'true' : 'false');
                loopBtn.title = LOOP_TITLE + (st.selected
                    ? st.selected + (st.selected > 1 ? ' plages sélectionnées' : ' plage sélectionnée')
                    : 'toute la ligne de temps');
            }
            // Sous une coupe, le temps du montage (`st.edited`) ; sinon, ou à la bascule, celui du fichier.
            var cutShown = !!(st.cut || st.ordered);
            var wholeShown = wholeBtn ? [cutShown, !!st.wholeFile].join(':') : null;
            if (wholeBtn && wholeShown !== shownWhole) {
                shownWhole = wholeShown;
                wholeBtn.hidden = !cutShown;
                wholeBtn.classList.toggle('active', !!st.wholeFile);
                wholeBtn.setAttribute('aria-pressed', st.wholeFile ? 'true' : 'false');
                wholeBtn.title = WHOLE_TITLE + (st.wholeFile ? 'le fichier entier, trous compris'
                                                             : 'le montage, sans ce qui est masqué');
            }
            var shownT = st.edited ? st.edited.time : st.time, shownD = st.edited ? st.edited.duration : st.duration;
            clock.textContent = Axis.formatTime(shownT, true) + ' / ' + (shownD ? Axis.formatTime(shownD) : '--:--')
                + (o.remaining && shownD ? ' · −' + Axis.formatTime(Math.max(0, shownD - shownT)) : '');
            if (position) {
                if (Number(position.max) !== shownD) position.max = String(shownD || 0);
                if (!dragging) position.value = String(shownT);
            }
            if (mute) {
                var sound = (st.muted || !st.volume) ? 'fa-volume-xmark' : 'fa-volume-high';
                if (sound !== shownSound) { shownSound = sound; muteIcon.className = 'fas ' + sound; }
                if (Number(volume.value) !== st.volume) volume.value = String(st.volume);
            }
            if (remember) {
                if (!restored && st.duration > 0) {
                    restored = true;
                    var at = stored();
                    if (at > 0 && at < st.duration && !st.time) axis.seek(at);
                }
                var now = Date.now();
                if (restored && now - keptAt >= 2000) { keptAt = now; keep(st.time); }
            }
            if (speedLabelEl) speedLabelEl.textContent = speedLabel(st);
            // Le curseur et la liste disent la vitesse CHOISIE (ce que leur geste pose) — jamais la
            // jouée sous une piste qui la multiplie : le geste suivant la reprendrait pour choisie, et
            // la piste s'appliquerait une fois de plus à chaque geste. La jouée est dans le libellé.
            // Sous une courbe qui MÈNE, la choisie n'entre pas dans la vitesse : ils disent la jouée,
            // et y toucher prend la consigne à cette valeur (`axis.setRate`).
            if (speedSlider && !speedDragging) {
                var at = String(Math.round(positionOf(st.shuttling || st.rate < 0 || st.curveLeads ? st.rate : st.speed)));
                if (speedSlider.value !== at) speedSlider.value = at;
            }
            lastState = st;
            if (rate) showRate(st);
        });

        // Ses touches (Espace, J/K/L, ←/→, Début/Fin, Ctrl+Espace) sont DÉCLARÉES au registre des
        // briques (`surfaces.py`, `media_transport.shortcuts`) : la liste de la brique Actions les lit.
        return {};
    }

    global.WamaTransport = { mount: mount, speedLabel: speedLabel, RATES: RATES,
                             MIN_RATE: MIN_RATE, MAX_RATE: MAX_RATE, rateAt: rateAt, positionOf: positionOf,
                             FINE_SPAN: FINE_SPAN, fineRateAt: fineRateAt, finePositionOf: finePositionOf,
                             nudged: nudged };
})(window);
