/**
 * WAMA Audio Waveform Player
 * Implémentation pure Canvas + Web Audio API — aucune dépendance externe.
 *
 * Fonctionnalités :
 *   - Décodage audio → waveform sur Canvas
 *   - Lecture via <audio> natif (seek, pause, events)
 *   - Lecture exclusive (pause des autres players)
 *   - Init lazy au premier clic
 *   - Hauteur configurable via data-waveform-height
 *
 * API publique : window.WamaAudioPlayer
 *   .create(url, id, options)      → HTMLElement prêt à insérer
 *   .inject(url, id, parent, opts) → insère dans parent
 *   .init(container, autoplay)     → initialise un container existant
 *   .destroy(id)                   → stoppe + supprime du DOM
 *   .play(id)                      → démarre EN EXCLUSIVITÉ (players + DOM + voix)
 *   .follow(id, axis, offset)      → pose l'audio sur un axe de temps (wama-axis.js)
 *   .followLive(id, media, axis, offset, sync) → idem pour un média SANS fichier (mixage)
 *   .waveSaid(id, état)            → où en est l'onde que le serveur calcule (`WAVE_SAID`)
 *   .pauseAll()                    → met en pause tous les players
 *   .isPlaying()                   → un player joue-t-il ? (son de notification, 2026-10-06)
 */
(function(global) {
    'use strict';

    /** Map playerId → { audio, canvas, channelData, height } */
    var registry = new Map();

    /* ── Utilitaires ─────────────────────────────────────────────────── */

    /** L'horloge commune (`WamaDurations.clock`, 2026-11-19) : les heures au-delà de 59:59 — la
     *  copie locale d'ici écrivait « 62:00 ». */
    function formatTime(s) {
        return global.WamaDurations.clock(Number(s) || 0);
    }

    /** Ce que dit la place de l'ONDE tant qu'elle n'est pas dessinée. Au repos, une ligne plate : le
     *  lecteur n'attend rien (il ne prépare le son qu'à la première lecture) — un tourniquet y
     *  tournait sans fin et disait le contraire (2026-12-03). `pending` / `failed` : l'onde d'un long
     *  fichier, que le SERVEUR calcule (`data.peaks_status` de l'aperçu) ; le son se lit sans elle. */
    var WAVE_SAID = {
        '': '<span class="wama-waveform-flat"></span>',
        loading: '<i class="fas fa-spinner fa-spin"></i>',
        pending: '<i class="fas fa-spinner fa-spin"></i> Calcul de la forme d’onde… (le son se lit déjà)',
        failed: 'Forme d’onde indisponible — le son se lit',
    };

    function sayWave(container, wave) {
        var box = container && container.querySelector('.wama-waveform-loading');
        if (!box) return;
        container.dataset.wave = wave;
        box.innerHTML = WAVE_SAID[wave] || '';
        box.style.display = '';
    }

    function getContainer(playerId) {
        return document.getElementById('audioPlayer_' + playerId);
    }

    function pauseOthers(currentId) {
        registry.forEach(function(state, id) {
            if (id !== currentId && state.audio && !state.audio.paused) {
                state.audio.pause();
            }
        });
        // Lecture exclusive globale : nos Audio() sont HORS DOM, le listener 'play'
        // de wama-app-base ne les voit pas — on coupe donc nous-mêmes les <audio>/<video>
        // de la page (cards, aperçus). Réciproque assurée par WamaApp (pauseAll).
        if (window.WamaApp && WamaApp.pauseDomMedia) WamaApp.pauseDomMedia(null);
        // La voix de synthèse est elle aussi un Audio() hors DOM (WamaApp.Speech) :
        // invisible au listener 'play', il faut la couper explicitement.
        if (window.WamaApp && WamaApp.Speech) WamaApp.Speech.stop();
        // Hors DOM ⇒ pas d'événement 'play' ⇒ l'annonce inter-onglets ne partirait pas.
        if (window.WamaApp && WamaApp.claimAudioChannel) WamaApp.claimAudioChannel();
    }

    /* ── Dessin waveform ─────────────────────────────────────────────── */

    /* La SÉLECTION de l'axe sur lequel joue le lecteur (`follow`, 2026-12-09, Fabien : « voir la
       sélection sur la forme d'onde, pas seulement la tête de lecture, mais aussi la position de fin
       de la sélection ») : un voile sur chaque plage choisie, un trait à son début et à sa fin. Le
       jaune des bornes de la ligne de temps. `marks` : des plages en fractions du fichier. */
    function drawMarks(ctx, W, H, marks) {
        (marks || []).forEach(function (m) {
            var x0 = Math.max(0, Math.floor(W * m[0])), x1 = Math.min(W - 1, Math.floor(W * m[1]));
            if (x1 < 0 || x0 > W - 1) return;
            ctx.fillStyle = 'rgba(255,193,7,0.16)';
            ctx.fillRect(x0, 0, Math.max(1, x1 - x0), H);
            ctx.fillStyle = 'rgba(255,193,7,0.95)';
            ctx.fillRect(x0, 0, 1, H);
            ctx.fillRect(x1, 0, 1, H);
        });
    }

    function drawWaveform(canvas, channelData, progress, marks) {
        var ctx = canvas.getContext('2d');
        var W = canvas.width;
        var H = canvas.height;
        if (!W || !H) return;

        ctx.clearRect(0, 0, W, H);

        // Chaque colonne lit SA part proportionnelle des données (comme l'éditeur du transcriber).
        // Jusqu'au 2026-10-04 : un pas `ceil(longueur / W)` — négligeable sur un PCM décodé (des
        // millions d'échantillons), faux sur 800 PICS serveur : à 500 px le pas valait 2, les pics
        // tenaient sur 400 px et l'onde s'arrêtait avant la fin (constat de Fabien, composer).
        var len = channelData.length;
        for (var i = 0; i < W; i++) {
            var max = 0;
            var start = Math.floor(i * len / W);
            var end = Math.min(len, Math.max(start + 1, Math.floor((i + 1) * len / W)));
            for (var j = start; j < end; j++) {
                var v = Math.abs(channelData[j]);
                if (v > max) max = v;
            }
            var barH = Math.max(2, max * H * 0.9);
            var y    = (H - barH) / 2;
            ctx.fillStyle = (i / W) <= progress ? '#0dcaf0' : '#2c3e50';
            ctx.fillRect(i, y, 1, barH);
        }
        drawMarks(ctx, W, H, marks);

        // Cursor
        var cx = Math.min(Math.floor(W * progress), W - 1);
        ctx.fillStyle = '#20c997';
        ctx.fillRect(cx, 0, 1, H);
    }

    /* Timeline de repli (fichiers longs/non décodables) : pas de pics, mais
       lecture + seek fonctionnels avec une tête de lecture mobile. */
    function drawTimeline(canvas, progress, marks) {
        var ctx = canvas.getContext('2d');
        var W = canvas.width, H = canvas.height;
        if (!W || !H) return;
        ctx.clearRect(0, 0, W, H);
        ctx.fillStyle = '#2c3e50';
        ctx.fillRect(0, H / 2 - 1, W, 2);                 // ligne de base
        ctx.fillStyle = '#0dcaf0';
        ctx.fillRect(0, H / 2 - 1, Math.floor(W * progress), 2);  // portion lue
        drawMarks(ctx, W, H, marks);
        var cx = Math.min(Math.floor(W * progress), W - 1);
        ctx.fillStyle = '#20c997';
        ctx.fillRect(cx, 2, 1, H - 4);                    // tête de lecture
    }

    /* Pics serveur → amplitudes 0-1. Transport CANONIQUE = uint8 (0-255, cf.
       common/utils/waveform.compute_peaks, format du transcriber) ; accepte aussi des floats
       0-1 (max <= 1 → inchangé), donc robuste aux deux échelles. */
    function normalizePeaks(peaks) {
        var mx = 0, i;
        for (i = 0; i < peaks.length; i++) { if (peaks[i] > mx) mx = peaks[i]; }
        return mx > 1 ? peaks.map(function (v) { return v / 255; }) : peaks;
    }

    /* L'ONDE qu'un lecteur décode lui-même (fichier sous la borne des pics serveur,
       `preview_utils.needs_server_peaks`) — 2026-12-21. Une file en montre une par card, et
       l'affichage initialise chaque lecteur (`media-preview.js`, `_soundOnAxis`) : chacun
       téléchargeait son fichier entier à la fois. Mesuré sur la file du composer : une vingtaine
       d'audios, dont le même cinq fois ; les connexions du navigateur vers le serveur prises, le
       détail d'une card cliquée arrivait au bout de 16 s et les briques du volet (Historique,
       Versions) de 20 à 50 s — Fabien ne les voyait pas. Désormais : DEUX téléchargements à la
       fois au plus, UN par adresse (gardé pour la page), et l'onde réduite à `WAVE_BINS` pics —
       le signal entier (des millions d'échantillons) était gardé par lecteur et reparcouru à
       chaque mise à jour de la lecture. Rend une promesse de pics 0-1, null au-delà de la borne
       (le corps n'est pas lu : la connexion se libère). */
    var MAX_DECODE_BYTES = 30 * 1024 * 1024;  // au-delà → pas de décodage onde
    var WAVE_BINS = 4096;
    var WAVES_AT_ONCE = 2;
    var waves = new Map(), wavesRunning = 0, wavesWaiting = [];

    function nextWave() {
        while (wavesRunning < WAVES_AT_ONCE && wavesWaiting.length) {
            wavesRunning++;
            wavesWaiting.shift()();
        }
    }

    /** Les pics (max absolu par tranche) d'un signal décodé — pure. */
    function binPeaks(data, bins) {
        var n = Math.min(bins, data.length), out = new Float32Array(n);
        for (var i = 0; i < n; i++) {
            var start = Math.floor(i * data.length / n), end = Math.floor((i + 1) * data.length / n);
            var max = 0;
            for (var j = start; j < end; j++) { var v = Math.abs(data[j]); if (v > max) max = v; }
            out[i] = max;
        }
        return out;
    }

    function waveOf(url) {
        if (waves.has(url)) return waves.get(url);
        var found = new Promise(function (resolve) { wavesWaiting.push(resolve); nextWave(); })
            .then(function () {
                return fetch(url).then(function (r) {
                    if (!r.ok) throw new Error('HTTP ' + r.status);
                    var len = parseInt(r.headers.get('content-length') || '0', 10);
                    if (len > MAX_DECODE_BYTES) {
                        if (r.body && r.body.cancel) r.body.cancel();
                        return null;
                    }
                    return r.arrayBuffer();
                }).then(function (buf) {
                    if (!buf) return null;
                    var ActxClass = global.AudioContext || global.webkitAudioContext;
                    if (!ActxClass) throw new Error('AudioContext non disponible');
                    var actx = new ActxClass();
                    return actx.decodeAudioData(buf).then(function (audioBuf) {
                        actx.close();
                        return binPeaks(audioBuf.getChannelData(0), WAVE_BINS);
                    });
                });
            });
        var release = function () { wavesRunning--; nextWave(); };
        found.then(release, function () { release(); waves.delete(url); });
        waves.set(url, found);
        return found;
    }

    /* Oublie l'état d'un player SANS toucher au DOM (≠ destroy, qui retire l'élément portant
       cet id — ce serait ici le NOUVEAU conteneur). */
    function forget(playerId) {
        var s = registry.get(playerId);
        if (s && s.audio) { s.audio.pause(); s.audio.src = ''; }
        registry.delete(playerId);
    }

    /* ── Initialisation d'un player ─────────────────────────────────── */

    // `peaks` (option) : pics serveur — l'onde est dessinée tout de suite, SANS télécharger ni
    // décoder le fichier, et l'audio n'est chargé qu'à la lecture (preload 'none').
    function initPlayer(container, autoplay, peaks) {
        var playerId = container.id.replace('audioPlayer_', '');
        var audioUrl = container.dataset.audioUrl;
        if (!audioUrl) return;

        if (registry.has(playerId)) {
            var existing = registry.get(playerId);
            // ⚠ Un conteneur RECONSTRUIT sous le même id (inspecteur : un seul id `insp` pour
            // toute card ; card rafraîchie par refreshCard) n'est PAS le player enregistré.
            // Mesuré au navigateur le 2026-09-28 : le 2ᵉ rendu rejouait l'audio du 1ᵉʳ, et son
            // onde était dessinée sur un canvas sorti du DOM. On repart de zéro.
            if (existing.container !== container) {
                forget(playerId);
            } else {
                // Déjà initialisé → play/pause direct
                if (autoplay) {
                    if (existing.audio.paused) {
                        pauseOthers(playerId);
                        existing.audio.play().catch(function() {});
                    } else {
                        existing.audio.pause();
                    }
                }
                return;
            }
        }

        var height      = parseInt(container.dataset.waveformHeight, 10) || 48;
        var waveformEl  = container.querySelector('.wama-waveform');
        var loadingEl   = container.querySelector('.wama-waveform-loading');
        var playBtnIcon = container.querySelector('.wama-play-btn i');
        var currentEl   = container.querySelector('.wama-current-time');
        var totalEl     = container.querySelector('.wama-total-time');

        /* Canvas -------------------------------------------------------- */
        var canvas = document.createElement('canvas');
        canvas.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;cursor:pointer;display:block;';
        if (waveformEl) {
            waveformEl.style.position = 'relative';
            waveformEl.style.height   = height + 'px';
            waveformEl.appendChild(canvas);
        }

        /* Audio natif --------------------------------------------------- */
        var havePeaks = Array.isArray(peaks) && peaks.length > 0;
        var audio = new Audio();
        audio.preload = (havePeaks && !autoplay) ? 'none' : 'metadata';

        var state = { audio: audio, canvas: canvas, channelData: null, height: height,
                      container: container };
        registry.set(playerId, state);

        function sizeCanvas() {
            canvas.width  = waveformEl ? (waveformEl.offsetWidth || 400) : 400;
            canvas.height = height;
        }
        // Repli timeline : l'<audio> reste lisible/seekable même sans onde décodée
        // (fichiers longs/volumineux : décoder tout le PCM en mémoire échouerait).
        function fallbackTimeline() {
            state.fallback = true;
            sizeCanvas();
            drawTimeline(canvas, 0, state.marks);
            if (loadingEl) loadingEl.style.display = 'none';
        }

        /* Décodage waveform (`waveOf`, fetch séparé pour ne pas bloquer la lecture) — sauf si les
           pics sont déjà là : les dessiner suffit, retélécharger le fichier pour les recalculer non. */
        if (havePeaks) {
            state.channelData = normalizePeaks(peaks);
            sizeCanvas();
            drawWaveform(canvas, state.channelData, 0, state.marks);
            if (loadingEl) loadingEl.style.display = 'none';
        } else if (container.dataset.wave === 'pending' || container.dataset.wave === 'failed') {
            // L'onde vient du serveur (`setPeaks`, quand elle sera prête) : le fichier, trop lourd
            // pour être décodé ici, ne se télécharge pas pour elle.
            fallbackTimeline();
            if (container.dataset.wave === 'pending') sayWave(container, 'pending');
        } else {
            sayWave(container, 'loading');
            waveOf(audioUrl)
            .then(function(wave) {
                if (!wave) { fallbackTimeline(); return; }   // trop gros → repli
                state.channelData = wave;
                sizeCanvas();
                drawWaveform(canvas, state.channelData, 0, state.marks);
                if (loadingEl) loadingEl.style.display = 'none';
            })
            .catch(function(err) {
                // Échec décodage (codec/mémoire/long) → repli timeline, PAS une erreur
                // bloquante : la lecture <audio> peut très bien fonctionner.
                console.warn('WamaAudioPlayer waveform [' + playerId + '] → timeline:', err);
                fallbackTimeline();
            });
        }

        /* Évènements audio ---------------------------------------------- */
        audio.addEventListener('loadedmetadata', function() {
            if (totalEl) totalEl.textContent = formatTime(audio.duration);
            if (audio.currentTime) showProgress();
        });

        function showProgress() {
            if (currentEl) currentEl.textContent = formatTime(audio.currentTime);
            if (!audio.duration) return;
            var progress = audio.currentTime / audio.duration;
            // Redimensionner si besoin (e.g. après redimensionnement fenêtre)
            var w = waveformEl ? (waveformEl.offsetWidth || canvas.width) : canvas.width;
            if (Math.abs(canvas.width - w) > 2) { canvas.width = w; canvas.height = height; }
            if (state.channelData) drawWaveform(canvas, state.channelData, progress, state.marks);
            else if (state.fallback) drawTimeline(canvas, progress, state.marks);
        }
        // Redessiner à l'arrêt (la sélection a changé sans que la lecture bouge).
        state.redraw = function () {
            var progress = audio.duration ? audio.currentTime / audio.duration : 0;
            if (state.channelData) drawWaveform(canvas, state.channelData, progress, state.marks);
            else if (state.fallback) drawTimeline(canvas, progress, state.marks);
        };
        audio.addEventListener('timeupdate', showProgress);
        // Une position posée À L'ARRÊT (la lecture qui suit le changement de face, 2026-10-15) :
        // l'onde montre la tête de lecture là où elle est, pas au début.
        audio.addEventListener('seeked', showProgress);

        audio.addEventListener('play', function() {
            pauseOthers(playerId);
            if (playBtnIcon) playBtnIcon.className = 'fas fa-pause fa-xs';
        });

        // Le PREMIER départ d'un lecteur que personne n'a posé sur un axe de temps (`follow`) :
        // la page l'apprend, et peut l'y poser (l'aperçu : le son d'une card ou du volet —
        // `media-preview.js`, 2026-11-16). Au départ seulement : monter une file ne crée rien.
        audio.addEventListener('play', function() {
            if (state.onAxis || registry.get(playerId) !== state) return;
            container.dispatchEvent(new CustomEvent('wama:audio-started',
                                                    { bubbles: true, detail: { id: playerId } }));
        }, { once: true });

        audio.addEventListener('pause', function() {
            if (playBtnIcon) playBtnIcon.className = 'fas fa-play fa-xs';
        });

        audio.addEventListener('ended', function() {
            if (playBtnIcon) playBtnIcon.className = 'fas fa-play fa-xs';
            if (state.channelData) drawWaveform(canvas, state.channelData, 0, state.marks);
            else if (state.fallback) drawTimeline(canvas, 0, state.marks);
        });

        audio.addEventListener('error', function() {
            console.warn('WamaAudioPlayer erreur audio [' + playerId + ']');
            if (loadingEl) {
                loadingEl.innerHTML =
                    '<small class="text-danger" style="font-size:0.7rem;">' +
                    '<i class="fas fa-exclamation-triangle me-1"></i>Erreur audio</small>';
                loadingEl.style.display = 'flex';
            }
        });

        /* Click sur le canvas → seek ------------------------------------ */
        canvas.addEventListener('click', function(e) {
            if (!audio.duration) return;
            var rect  = canvas.getBoundingClientRect();
            var ratio = (e.clientX - rect.left) / rect.width;
            audio.currentTime = Math.max(0, Math.min(1, ratio)) * audio.duration;
        });

        audio.src = audioUrl;
        if (autoplay) {
            pauseOthers(playerId);
            audio.play().catch(function() {});
        }
    }

    /* ── Création d'élément DOM ─────────────────────────────────────── */

    function createElement(audioUrl, playerId, options) {
        var height = (options && options.height) ? options.height : 48;
        var wave   = (options && WAVE_SAID[options.wave]) ? options.wave : '';
        var esc    = String(audioUrl).replace(/"/g, '&quot;');
        var div    = document.createElement('div');
        div.innerHTML =
            '<div class="wama-audio-player"' +
                ' data-audio-url="' + esc + '"' +
                ' data-waveform-height="' + height + '"' +
                ' data-wave="' + wave + '"' +
                ' id="audioPlayer_' + playerId + '">' +
                '<div class="wama-waveform-wrap">' +
                    '<div class="wama-waveform" id="waveform_' + playerId + '"></div>' +
                    '<div class="wama-waveform-loading" id="waveformLoading_' + playerId + '">' +
                        WAVE_SAID[wave] +
                    '</div>' +
                '</div>' +
                '<div class="d-flex align-items-center gap-2 px-1 pt-1">' +
                    '<button class="wama-play-btn" data-player-id="' + playerId + '" title="Lecture / Pause">' +
                        '<i class="fas fa-play fa-xs"></i>' +
                    '</button>' +
                    '<div class="wama-audio-time">' +
                        '<span class="wama-current-time">0:00</span>' +
                        '<span class="text-secondary"> / </span>' +
                        '<span class="wama-total-time">--:--</span>' +
                    '</div>' +
                '</div>' +
            '</div>';
        return div.firstElementChild;
    }

    /* ── Délégation de clic globale ──────────────────────────────────── */

    document.addEventListener('click', function(e) {
        var btn = e.target.closest('.wama-play-btn');
        if (!btn) return;
        var playerId  = btn.dataset.playerId;
        var container = getContainer(playerId);
        if (!container) return;
        initPlayer(container, true);
    });

    /* ── API publique ────────────────────────────────────────────────── */

    global.WamaAudioPlayer = {

        /** Dessine des amplitudes [0..1] sur un canvas, la tête de lecture à `progress` (0..1). */
        draw: drawWaveform,

        /** Crée un élément DOM player (non encore initialisé). */
        create: function(audioUrl, playerId, options) {
            return createElement(audioUrl, String(playerId), options);
        },

        /** Initialise manuellement un container existant. */
        init: function(container, autoplay) {
            if (container) initPlayer(container, !!autoplay);
        },

        /** Insère un player dans parentEl (remplace l'existant si besoin). */
        inject: function(audioUrl, playerId, parentEl, options) {
            if (!parentEl || !audioUrl) return;
            var id = String(playerId);
            this.destroy(id);
            parentEl.appendChild(createElement(audioUrl, id, options));
        },

        /** Détruit un player et le retire du DOM. */
        destroy: function(playerId) {
            var id = String(playerId);
            if (registry.has(id)) {
                var s = registry.get(id);
                if (s.audio) { s.audio.pause(); s.audio.src = ''; }
                registry.delete(id);
            }
            var el = document.getElementById('audioPlayer_' + id);
            if (el) el.remove();
        },

        /** Dessine l'onde à partir de PICS pré-calculés serveur (common/utils/waveform.compute_peaks)
         *  au lieu de décoder le PCM. ADDITIF — n'affecte pas le décodage client existant. Usages :
         *  - fichiers longs (>30 Mo) : onde dessinable sans décoder en mémoire (au lieu du repli timeline) ;
         *  - streaming « pendant » : appeler à répétition avec des pics qui grandissent → onde qui se
         *    construit (effet « Suno »). Les pics [0..1] SONT des amplitudes → drawWaveform les gère tel quel. */
        setPeaks: function(playerId, peaks) {
            var id = String(playerId);
            if (!Array.isArray(peaks) || !peaks.length) return;
            // Player pas encore initialisé (l'init est paresseuse, au 1er clic) ou conteneur
            // reconstruit : on l'initialise AVEC ces pics. Avant le 2026-09-28 l'appel ne
            // faisait rien dans ce cas — donc jamais, juste après `create` : les pics envoyés
            // par le serveur à l'inspecteur et aux cards n'étaient pas dessinés (mesuré).
            var c = getContainer(id);
            var s = registry.get(id);
            if (c && (!s || s.container !== c)) { initPlayer(c, false, peaks); return; }
            if (!s || !s.canvas) return;
            var data = normalizePeaks(peaks);
            s.fallback = false;                 // on a une onde → plus de repli timeline
            var waiting = c && c.querySelector('.wama-waveform-loading');
            if (waiting) waiting.style.display = 'none';
            s.channelData = data;
            if (!s.canvas.width)  s.canvas.width  = s.canvas.offsetWidth || 400;
            if (!s.canvas.height) s.canvas.height = s.height || 64;
            var dur = s.audio && s.audio.duration;
            drawWaveform(s.canvas, data, (dur ? s.audio.currentTime / dur : 0) || 0, s.marks);
        },

        /** Dit où en est l'onde que le SERVEUR calcule (`WAVE_SAID` : `pending`, `failed`). */
        waveSaid: function(playerId, wave) { sayWave(getContainer(String(playerId)), wave); },

        /** Met en pause tous les players actifs. */
        pauseAll: function() {
            registry.forEach(function(state) {
                if (state.audio && !state.audio.paused) state.audio.pause();
            });
        },

        /** Un player joue-t-il ? — la question inverse de `pauseAll` (2026-10-06) : nos Audio()
         *  sont HORS DOM, `WamaApp.isAudioPlaying` ne les verrait pas sans elle. */
        isPlaying: function() {
            var playing = false;
            registry.forEach(function(state) {
                if (state.audio && !state.audio.paused && !state.audio.ended) playing = true;
            });
            return playing;
        },

        /** Force l'initialisation d'un player par id (sans lecture auto). */
        ensureInit: function(playerId) {
            var c = getContainer(String(playerId));
            if (c) initPlayer(c, false);
            return registry.has(String(playerId));
        },

        /** Retourne l'élément <audio> d'un player (init si nécessaire), ou null.
         *  Permet aux apps (ex. éditeur transcriber) d'écouter timeupdate / seek. */
        getAudio: function(playerId) {
            var id = String(playerId);
            // Un conteneur RECONSTRUIT sous le même id (le volet : `insp` pour toute face) n'est pas
            // le player enregistré : on initialise le nouveau. Jusqu'au 2026-10-15 l'appel rendait
            // l'ANCIEN audio, qui jouait encore hors du DOM — revenir sur l'entrée audio du volet
            // montrait un lecteur sans onde ni lecture pendant que l'autre continuait (Fabien).
            var s = registry.get(id), c = getContainer(id);
            if (!s || (c && s.container !== c)) this.ensureInit(id);
            s = registry.get(id);
            return s ? s.audio : null;
        },

        /** L'audio du player AFFICHÉ sous cet id, s'il a été initialisé — sans rien initialiser ;
         *  null sinon (lecteur jamais lancé, ou enregistré pour un conteneur remplacé). */
        current: function(playerId) {
            var id = String(playerId);
            var s = registry.get(id), c = getContainer(id);
            return (s && c && s.container === c) ? s.audio : null;
        },

        /** Arrête et oublie le player `playerId` SANS toucher au DOM — à appeler avant de remplacer
         *  le contenu qui le porte, sinon son audio (hors DOM) continue de jouer, invisible. */
        release: function(playerId) {
            forget(String(playerId));
        },

        /** Démarre un player EN EXCLUSIVITÉ : coupe les autres players, les
         *  <audio>/<video> du DOM et la voix de synthèse.
         *
         *  À utiliser au lieu de `getAudio(id).play()` : nos Audio() vivent HORS du
         *  DOM, donc l'événement 'play' n'atteint jamais le listener commun et la
         *  lecture directe contourne l'exclusivité. Les apps compensaient à la main
         *  par un `pauseAll()` — incomplet, car il ne coupait QUE les autres players
         *  (ni les médias du DOM, ni la vocalisation). */
        play: function(playerId) {
            var a = this.getAudio(playerId);
            if (!a) return null;
            pauseOthers(String(playerId));
            a.play().catch(function() {});
            return a;
        },

        /** Pose l'audio du player sur l'axe de temps `axis` (`wama-axis.js`), décalé de `offset` :
         *  il y joue et s'y positionne PAR le lecteur — sa lecture exclusive (`play`) et sa
         *  position reposée quand le fichier devient positionnable (`seek`), que l'axe ne refait
         *  pas. `sync` (option) : le recalage que CE média demande à l'axe (`axis.attach`). Rend la
         *  fonction qui l'en détache ; null sans lecteur ou sans axe. */
        follow: function(playerId, axis, offset, sync) {
            var id = String(playerId), self = this, a = this.getAudio(id);
            if (!a || !axis) return null;
            var s = registry.get(id);
            // À rebours, le son s'entend à l'envers (2026-11-18, décision de Fabien : « tous les
            // logiciels audiovisuels lisent l'audio à reculon ») : le lecteur à rebours commun
            // (`wama-reverse-audio.js`) — un média SANS fichier (le mixage) n'en a pas : ses
            // lecteurs propres le déclarent (`wama-stem-mix.js`).
            var Rev = global.WamaReverseAudio;
            var drop = axis.attach(a, {
                offset: Number(offset) || 0,
                play: function() { return self.play(id); },
                seek: function(t) { self.seek(id, t, false); },
                sync: sync,
                reverse: (Rev && (a.currentSrc || a.src)) ? Rev.forMedia(a) : null,
            });
            s.onAxis = true;
            // La sélection de l'axe se voit sur l'onde, en fractions de CE fichier (décalé de
            // `offset` sur l'axe).
            var shift = Number(offset) || 0;
            function mark() {
                // Un fichier jamais joué (pics du serveur, `preload='none'`) n'a pas encore sa durée :
                // celle de l'axe, moins le décalage, en attendant la sienne.
                var dur = a.duration || (axis.duration ? (axis.duration() || 0) - shift : 0);
                if (!(dur > 0)) dur = 0;
                var marks = !dur ? [] : axis.selection()
                    .map(function(r) { return [(r[0] - shift) / dur, (r[1] - shift) / dur]; })
                    .filter(function(m) { return m[1] > 0 && m[0] < 1; });
                s.marks = marks.length ? marks : null;
                if (s.redraw) s.redraw();
            }
            var quit = axis.selection ? axis.subscribe(function(st) {
                if (st.reason === 'selection' || st.reason === 'subscribe') mark();
            }) : null;
            // La durée arrive après : les plages se posent alors en fractions du fichier. Un média
            // sans fichier (`followLive`) n'a pas forcément d'écouteurs.
            var listens = !!(quit && a.addEventListener && a.removeEventListener);
            if (listens) a.addEventListener('loadedmetadata', mark);
            return function() {
                s.onAxis = false; s.marks = null;
                if (quit) quit();
                if (listens) a.removeEventListener('loadedmetadata', mark);
                if (s.redraw) s.redraw();
                drop();
            };
        },

        /** Pose sur l'axe un média SANS FICHIER, fait dans la page (le mixage des pistes,
         *  `wama-stem-mix.js`, 2026-11-17) : il prend la place du lecteur `playerId` — donc sa lecture
         *  EXCLUSIVE dans les deux sens (il coupe les autres sons en partant ; un autre son, `pauseAll`
         *  ou un `destroy` le coupent) et `isPlaying` —, puis il est suivi par `follow`, avec le
         *  recalage qu'il demande. Pas d'onde ni de conteneur : le lecteur n'en dessine aucun.
         *  Un média FAIT DE PLUSIEURS (le mixage hors ×1 : un <audio> par piste) reçoit l'axe et son
         *  décalage (`media.joinAxis(axis, offset)`, `null` au départ) pour y attacher les siens —
         *  lui seul porte la lecture exclusive, ses lecteurs jouent ensemble. */
        followLive: function(playerId, media, axis, offset, sync) {
            var id = String(playerId);
            if (!media || !axis) return null;
            this.destroy(id);
            registry.set(id, { audio: media, canvas: null, channelData: null, container: null });
            var drop = this.follow(id, axis, offset, sync);
            if (!drop || typeof media.joinAxis !== 'function') return drop;
            media.joinAxis(axis, Number(offset) || 0);
            return function() { media.joinAxis(null); drop(); };
        },

        /** Positionne la lecture à `seconds` (init si nécessaire) + joue optionnellement. */
        seek: function(playerId, seconds, play) {
            var a = this.getAudio(playerId);
            if (!a || !isFinite(seconds)) return;
            // Pas encore de métadonnées : la position se REPOSE dès que le fichier permet d'y aller
            // (2026-10-15, la lecture qui suit le changement de face). Mesuré au navigateur : posée
            // avant, elle était ramenée à 0 quand le fichier n'était pas encore « positionnable ».
            // Un player à pics serveur (`preload='none'`) ne chargerait rien seul : on lui demande
            // ses métadonnées ; un chargement déjà en cours n'est jamais relancé.
            if (a.readyState < 1) {
                var target = Math.max(0, seconds);
                var settle = function () {
                    var n = a.seekable ? a.seekable.length : 0;
                    if (!n || a.seekable.end(n - 1) < Math.min(target, a.duration || target)) return;
                    ['loadedmetadata', 'canplay', 'progress'].forEach(function (ev) { a.removeEventListener(ev, settle); });
                    if (Math.abs((a.currentTime || 0) - target) > 0.05) {
                        try { a.currentTime = Math.min(target, a.duration || target); } catch (e) {}
                    }
                };
                ['loadedmetadata', 'canplay', 'progress'].forEach(function (ev) { a.addEventListener(ev, settle); });
                if (a.preload === 'none') { a.preload = 'metadata'; if (!play) { try { a.load(); } catch (e) {} } }
            }
            try { a.currentTime = Math.max(0, seconds); } catch (e) {}
            // pauseOthers (et non pauseAll) : exclusivité COMPLÈTE — players + DOM + voix.
            if (play) { pauseOthers(String(playerId)); a.play().catch(function() {}); }
        },
    };

})(window);
