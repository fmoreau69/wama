/**
 * Cam Analyzer - Main JavaScript
 *
 * Session management, camera drag & drop, synchronized playback, profiles,
 * analysis polling, detection canvas overlay, proximity timeline.
 */

document.addEventListener('DOMContentLoaded', function () {
    const config = window.CAM_ANALYZER;
    if (!config) {
        console.error('CAM_ANALYZER config not found');
        return;
    }

    // =========================================================================
    // State
    // =========================================================================

    let currentSessionId = null;
    // Usagers de la route : seule cette famille est affichée (répartition) et
    // dessinée en overlay par défaut ; le reste (faux positifs COCO, masques) est écarté.
    const ROAD_USER_CLASSES = new Set(['person', 'bicycle', 'car', 'motorcycle', 'bus', 'truck']);
    // Classes visibles en overlay : usagers de la route dès le départ (filtre actif
    // avant même le chargement du rapport). La légende du camembert l'ajuste ensuite.
    let overlayVisibleClasses = new Set(ROAD_USER_CLASSES);
    let overlayMinConf = 0;          // filtre de confiance à l'AFFICHAGE (sans ré-analyse)
    let overlayMinConfChosen = false; // posé dans ce navigateur : sinon le seuil du profil (2026-12-26)
    let sessionFamilies = [];         // les familles d'objets de la session (`renderClassChart`)
    let overlayPanel = null;          // le panneau « Affichage » commun (`WamaOverlayLayers.panel`)
    let cameras = {};          // { position: { id, videoUrl, duration, fps, width, height, ... } }
    let isPlaying = false;
    let maxDuration = 0;

    // Persist the active session across page reloads. Per-user key so different
    // accounts on the same browser don't fight over each other's selection.
    const ACTIVE_SESSION_KEY = `camAnalyzer:activeSession:${(config && config.userId) || 'anon'}`;
    function saveActiveSession(id) {
        try {
            if (id) localStorage.setItem(ACTIVE_SESSION_KEY, id);
            else localStorage.removeItem(ACTIVE_SESSION_KEY);
        } catch (e) { /* localStorage may be disabled */ }
    }
    function loadActiveSessionId() {
        try { return localStorage.getItem(ACTIVE_SESSION_KEY); }
        catch (e) { return null; }
    }

    // Phase 2 state
    // Suivi du statut d'analyse — boucle COMMUNE `WamaApp.Poller` (2026-10-13 : c'était un
    // `setInterval`, qui relançait sans attendre la réponse et tournait en onglet caché).
    const statusPoller = new WamaApp.Poller({
        urlTemplate: (sessionId) => `${config.urls.sessionStatus}${sessionId}/status/`,
        interval: 2000,
        maxFails: Infinity,
        onError: (sessionId, e) => console.error('Error polling status:', e),
        onData: (sessionId, data) => onSessionStatus(sessionId, data),
    });
    let detectionData = {};    // { position: { fps, width, height, frames: [{frame_number, timestamp, detections}] } }
    let lastSam3TestOverlay = null;  // { time, res } — overlay du dernier 🔬 Test SAM3 (persistant)
    let lastRoadMask = {};           // position → derniers road_mask connus (overlay route persistant)
    let gpsTimeOffset = 0;           // recalage GPS↔vidéo (s) : ts_gps = t*scale + offset
    let gpsTimeScale = 1;            // échelle temps vidéo→réel (corrige fps AVI erroné)
    let gpsLatency = null;           // latence du GPS MESURÉE (passe « Cap visuel »), appliquée sous ⚑ gps_latency
    let laneWidthM = 3.5;            // largeur de voie (m) pour le gabarit vue de dessus
    let showLaneVideo = false;       // projeter le gabarit de voie SUR la vidéo (calibration)
    let laneCamHeightM = 2.4;        // hauteur caméra (m) — rig ENA : ~2 m au-dessus du plancher + châssis ≈ 0,4 m
    let miniMapLaneLayer = null;     // calque du gabarit de voie
    let zoneLayers = null;           // couches IGN chargées par zone (bâtiments, chaussée) — `zoneLayerList()`
    let topDown360 = false;          // fusion multi-caméra dans le repère véhicule (toggle)
    let usePrediction = false;         // coloration Prédiction (trajectoire) vs ttc_s naïf (toggle)
    let hideParked = false;            // masquer les véhicules stationnés/garés (toggle)
    let stationaryGids = new Set();    // global_track_id des véhicules stationnés (du serveur)
    let stationaryAnchors = {};        // gid -> [lat, lon] : position MONDE ancrée (médiane du track)
    // Le véhicule de la TUILE choisie dans les résultats (2026-12-17, Fabien : « identifier
    // directement le véhicule concerné en faisant défiler les cards ») : `{gid}` pour une ligne des
    // tableaux par véhicule, `{cam, track}` pour un segment (son id par caméra) — `seenGid` est alors
    // l'id global appris en le dessinant, pour le retrouver sur les autres vues. null : rien de choisi.
    let focusVehicle = null;
    let sessionAnalyzedRanges = {};    // position -> [[t0, t1], ...] : registre de couverture d'analyse
    // Orientation de montage de chaque caméra (deg, sens horaire depuis l'avant véhicule).
    // Rig 360° ~90° ; ajustable ensuite (les caméras ne sont pas exactement à 90°).
    const CAMERA_YAW = { front: 0, right: 75, rear: 180, left: -75 };   // défauts rig ENA (±75° latérales)
    // Yaw effectifs (défauts surchargés par session.config.camera_yaw au chargement,
    // éditables via le bouton Yaw de la vue de dessus) — mutable, contrairement à CAMERA_YAW.
    const camYaw = { ...CAMERA_YAW };
    // ── Géométrie RÉELLE du rig ENA (audit 2026-07-16, schéma claude/ENA_Installation) ──
    // FOV H réels : avant/arrière AXIS F4005-E 110°, latérales AXIS F1015 réglées ~55°.
    // FOV V réels : 61° / 31°. Les distances stockées ont été annotées avec un FOV V
    // SUPPOSÉ (fov_v_used, legacy 60°/90°) → distScale les ramène au réel (latérales :
    // 90° supposé vs 31° réel = distances ×3,6 trop courtes). mount = position de la
    // caméra dans le repère véhicule (droite, avant) en m, origine = ANTENNE GPS (à
    // l'ARRIÈRE du toit) : la caméra avant est ~4,5 m devant l'antenne — sans ce bras
    // de levier, tous les objets avant étaient dessinés ~4,5 m trop près de la navette.
    const CAMERA_FOV_H = { front: 110, right: 55, rear: 110, left: 55 };
    const CAMERA_FOV_V = { front: 61, right: 31, rear: 61, left: 31 };
    // FOV EFFECTIFS (mutables) — surchargés par session.config.camera_fov. Les F1015
    // latérales sont VARI-FOCALES (97-52°H) : le réglage terrain est incertain (55°
    // supposé, probablement resté au large ~97°). Un FOV réel plus grand que supposé
    // SURESTIME les distances (focale supposée trop longue) — éditable via le bouton
    // Yaw pour comparer 55↔97 à l'écran sans ré-annotation (dist_scale s'ajuste).
    const camFovH = { ...CAMERA_FOV_H };
    const camFovV = { ...CAMERA_FOV_V };
    // Champs MESURÉS (passe « Champ des caméras », results_summary.camera_intrinsics) — appliqués
    // seulement sous ⚑ measured_camera_fov (voir rebuildCamGeo).
    const measuredFov = {};
    // Orientations de montage MESURÉES et applicables (même passe, `mount_yaw.applicable` posé
    // côté serveur) — appliquées seulement sous ⚑ measured_camera_yaw (voir rebuildCamGeo).
    const measuredYaw = {};
    const LEGACY_FOV_V = { front: 60, right: 90, rear: 60, left: 90 };
    const CAMERA_MOUNT = { front: [0, 4.5], right: [1.0, 3.4], rear: [0, 0], left: [-1.0, 3.4] };
    const camGeo = {};        // géométrie effective par caméra — reconstruite par rebuildCamGeo()
    // Levier d'antenne GPS (droite, avant) : le point GPS = l'ANTENNE (coin arrière
    // droit du rig ENA), pas le centre — ramené au centre arrière (⚑ antenna_lever).
    let camAntenna = [1.0, 0.0];
    let camAntennaCfg = null;      // surcharge session (config.gps_antenna), lue au chargement
    let sessionBranches = {};      // branches d'intersection apprises du trafic (par index de fenêtre)
    let sessionMarkings = {};      // marquages SAM3 agrégés en monde (stop_line/crossing, par fenêtre)
    let orthoMarkings = {};        // passages piétons segmentés sur l'ortho IGN (recalage 2b)
    let orthoRecalage = null;      // offset de recalage mesuré (global + par fenêtre)
    let orthoCorrection = null;    // ancres de correction GPS (étape 2b appliquée, ⚑ ortho_correction)
    let shuttleFilter = null;      // trace navette FILTRÉE (Kalman+RTS serveur, ⚑ shuttle_filter)
    let laneMapRecalage = null;    // correction latérale + cap par voie + carte (⚑ lane_map_recalage)
    const camFovUsed = {};    // FOV V utilisé à l'annotation (config.fov_v_used, sinon legacy)
    // Bascules ⚑ Modes (miroir de utils/features.py) : comparer AVEC/SANS chaque
    // amélioration. Surchargées par le catalogue serveur au chargement de session.
    const camFeat = { fov_dist_correction: true, mount_lever_arm: true, heading_ratio: true,
                      artifact_filter: true, anchor_heading: true };
    // Les bascules géométriques s'appliquent ICI et nulle part ailleurs (même principe
    // que camera_geometry backend) : couper une bascule neutralise le levier partout.
    function rebuildCamGeo() {
        const _antCfg = camAntennaCfg;
        camAntenna = (camFeat.antenna_lever === false) ? [0, 0]
            : (Array.isArray(_antCfg) && _antCfg.length >= 2
                ? [parseFloat(_antCfg[0]) || 0, parseFloat(_antCfg[1]) || 0] : [1.0, 0.0]);
        Object.keys(CAMERA_YAW).forEach(p => {
            const used = (camFovUsed[p] != null && isFinite(camFovUsed[p])) ? camFovUsed[p] : LEGACY_FOV_V[p];
            // ⚑ measured_camera_fov — miroir de `camera_geometry` : le champ MESURÉ par la passe
            // « Champ des caméras » l'emporte sur la fiche technique et sur la saisie manuelle.
            const _m = camFeat.measured_camera_fov ? measuredFov[p] : null;
            const fovH = _m ? _m.h : camFovH[p];
            const fovV = _m ? _m.v : camFovV[p];
            camGeo[p] = {
                // ⚑ measured_camera_yaw — miroir de `camera_yaw_map` : l'orientation MESURÉE
                // l'emporte sur la saisie quand la mesure a été jugée applicable.
                yaw: (camFeat.measured_camera_yaw && measuredYaw[p] != null) ? measuredYaw[p] : camYaw[p],
                fovH: fovH,
                fovV: fovV,
                distScale: camFeat.fov_dist_correction !== false
                    ? Math.tan(used * Math.PI / 360) / Math.tan(fovV * Math.PI / 360)
                    : 1,
                mount: camFeat.mount_lever_arm !== false ? CAMERA_MOUNT[p] : [0, 0],
            };
        });
        markMeasuredCalibInputs();
    }
    // Saisies du panneau Calibration REMPLACÉES par une mesure (⚑ measured_camera_yaw /
    // measured_camera_fov, mêmes conditions que ci-dessus) : la valeur appliquée s'affiche à côté,
    // et la saisie est BARRÉE (jamais `disabled` : le thème la rendait blanc sur blanc, 2026-10-13)
    // quand elle ne sert plus à aucune caméra. Elle reste éditable et enregistrée : c'est elle qui
    // revient si la bascule est coupée ou la mesure jugée inapplicable.
    function markMeasuredCalibInputs() {
        const mark = (inp, note, unused) => {
            if (!inp) return;
            let s = inp.nextElementSibling;
            if (!s || !s.classList.contains('calib-measured-note')) {
                s = document.createElement('span');
                s.className = 'small text-info calib-measured-note';
                inp.after(s);
            }
            if (inp.dataset.titleTyped === undefined) inp.dataset.titleTyped = inp.title || '';
            s.textContent = note;
            s.classList.toggle('d-none', !note);
            inp.style.textDecoration = unused ? 'line-through' : '';
            inp.style.opacity = unused ? '0.6' : '';
            inp.title = note ? `Saisie remplacée par la mesure (${note.replace('→ ', '')}) — `
                               + 'elle revient si la bascule « MESURÉ » est coupée.'
                             : inp.dataset.titleTyped;
        };
        document.querySelectorAll('#camYawInputs .cam-yaw-input').forEach(inp => {
            const y = camFeat.measured_camera_yaw ? measuredYaw[inp.dataset.pos] : null;
            const on = y != null && isFinite(y);
            mark(inp, on ? `→ ${y.toFixed(1)}° mesuré` : '', on);
        });
        // Le champ latéral vaut pour la gauche ET la droite : grisé seulement si les deux sont mesurées.
        const lat = ['left', 'right'].map(p => (camFeat.measured_camera_fov && measuredFov[p]) ? measuredFov[p].v : null);
        const parts = lat.map((v, i) => (v != null ? `${i ? 'D' : 'G'} ${v.toFixed(1)}°` : null)).filter(Boolean);
        mark(document.getElementById('camFovLatInput'), parts.length ? `→ ${parts.join(' / ')} mesuré` : '',
             parts.length === 2);
    }
    rebuildCamGeo();
    let TOPDOWN_FOV_V_DEG = 60;      // FOV vertical caméra (deg) pour le cap pinhole (ajustable)
    let _lastTimeSave = 0;           // throttle de la persistance de position timeline
    let _restoreTargetTime = 0;      // position timeline à restaurer (capturée avant reset)
    let _savedMinimapZoom = null;    // zoom mini-carte sauvegardé (persistance)
    let _zoomRestored = false;       // zoom déjà restauré (une seule fois)
    let proximityByTime = [];  // [{time, proximity}] for timeline

    // Phase 3 state
    let proximityChart = null;  // Chart.js instance
    let classChart = null;      // Chart.js instance

    // DOM references
    const sessionSelect = document.getElementById('sessionSelect');
    const newSessionBtn = document.getElementById('newSessionBtn');
    const deleteSessionBtn = document.getElementById('deleteSessionBtn');
    const startAnalysisBtn = document.getElementById('startAnalysisBtn');
    const cancelAnalysisBtn = document.getElementById('cancelAnalysisBtn');
    const profileSelect = document.getElementById('profileSelect');
    const editProfileBtn = document.getElementById('editProfileBtn');
    const playbackControls = document.getElementById('playbackControls');
    const syncPlayPauseBtn = document.getElementById('syncPlayPauseBtn');
    const playPauseIcon = document.getElementById('playPauseIcon');
    const syncStopBtn = document.getElementById('syncStopBtn');
    const syncSeekBar = document.getElementById('syncSeekBar');
    // Position de lecture COURANTE (s) — SOURCE DE VÉRITÉ. ⚠ Il n'existe PAS de globale
    // `currentTime` dans ce fichier (c'est une locale de certaines fonctions) : les gardes
    // `typeof currentTime === 'number'` étaient silencieusement toujours FAUX (bug mode
    // Live 2026-07-19 : curseur envoyé à 0, merge jamais exécuté). Toujours passer par ici.
    const playheadT = () => parseFloat(syncSeekBar && syncSeekBar.value) || 0;
    const syncTimeDisplay = document.getElementById('syncTimeDisplay');
    const playbackSpeed = document.getElementById('playbackSpeed');
    const sessionsContainer = document.getElementById('sessionsContainer');
    const refreshSessionsBtn = document.getElementById('refreshSessionsBtn');

    // Progress & results
    const analysisProgress = document.getElementById('analysisProgress');
    const progressLabel = document.getElementById('progressLabel');
    const progressPercent = document.getElementById('progressPercent');
    const progressBar = document.getElementById('progressBar');
    const resultsPanel = document.getElementById('resultsPanel');
    const resultsContent = document.getElementById('resultsContent');
    const closeResultsBtn = document.getElementById('closeResultsBtn');

    // Timeline
    const proximityTimeline = document.getElementById('proximityTimeline');
    const timelineBar = document.getElementById('timelineBar');
    const timelineCursor = document.getElementById('timelineCursor');

    // Modals
    const newSessionModal = new bootstrap.Modal(document.getElementById('newSessionModal'));
    const profileModal = new bootstrap.Modal(document.getElementById('profileModal'));

    const positions = ['front', 'rear', 'left', 'right'];

    // Double-click any camera tile to toggle fullscreen on its drop-zone (so
    // the detection canvas overlay tags along). Wired once at boot — drop-zones
    // are static in the template.
    positions.forEach(pos => {
        const zone = document.getElementById(`dropzone-${pos}`);
        if (!zone) return;
        zone.addEventListener('dblclick', (e) => {
            // Ignore double-clicks on overlay buttons (remove camera, etc.)
            if (e.target.closest('button')) return;
            const fsEl = document.fullscreenElement || document.webkitFullscreenElement;
            if (fsEl) {
                (document.exitFullscreen || document.webkitExitFullscreen).call(document);
            } else {
                (zone.requestFullscreen || zone.webkitRequestFullscreen).call(zone);
            }
        });
    });

    // When entering fullscreen, move the playback controls bar inside the
    // fullscreen element so play/pause/seek/frame-step are reachable. On exit,
    // restore them to their original parent. We also flip a flag so the rAF
    // sync loop keeps the canvas overlays redrawing.
    let _playbackOriginalParent = null;
    let _playbackOriginalNextSibling = null;
    document.addEventListener('fullscreenchange', () => {
        const fsEl = document.fullscreenElement;
        const controls = document.getElementById('playbackControls');
        if (!controls) return;
        if (fsEl && fsEl.classList.contains('camera-drop-zone')) {
            _playbackOriginalParent = controls.parentElement;
            _playbackOriginalNextSibling = controls.nextElementSibling;
            controls.classList.add('playback-controls-fs');
            fsEl.appendChild(controls);
            controls.style.display = 'block';
        } else if (_playbackOriginalParent) {
            controls.classList.remove('playback-controls-fs');
            if (_playbackOriginalNextSibling) {
                _playbackOriginalParent.insertBefore(controls, _playbackOriginalNextSibling);
            } else {
                _playbackOriginalParent.appendChild(controls);
            }
            _playbackOriginalParent = null;
            _playbackOriginalNextSibling = null;
        }
    });

    // Detection class colors
    const classColors = {
        person: '#00ff88',
        bicycle: '#ffff00',
        car: '#4488ff',
        motorcycle: '#ff8800',
        bus: '#ff44ff',
        truck: '#00cccc',
        'traffic light': '#ff4444',
        'stop sign': '#ff0000',
        cat: '#88ff88',
        dog: '#8888ff',
    };
    const defaultColor = '#ffffff';

    // =========================================================================
    // Session Management
    // =========================================================================

    async function loadSessions() {
        try {
            const resp = await fetch(config.urls.listSessions);
            const data = await resp.json();

            // Update dropdown
            sessionSelect.innerHTML = '<option value="">-- Sélectionner une session --</option>';
            if (data.sessions) {
                data.sessions.forEach(s => {
                    const opt = document.createElement('option');
                    opt.value = s.id;
                    opt.textContent = `${s.name} (${s.camera_count} cam)`;
                    sessionSelect.appendChild(opt);
                });
            }

            // Render sessions table
            renderSessionsTable(data.sessions || []);

            // Restore selection
            if (currentSessionId) {
                sessionSelect.value = currentSessionId;
            }
        } catch (e) {
            console.error('Error loading sessions:', e);
            sessionsContainer.innerHTML = `
                <div class="text-center text-danger py-4">
                    <i class="fas fa-exclamation-triangle fa-2x mb-3"></i>
                    <p>Erreur lors du chargement</p>
                </div>`;
        }
    }

    function renderSessionsTable(sessions) {
        if (!sessions.length) {
            sessionsContainer.innerHTML = `
                <div class="text-center text-secondary py-4">
                    <i class="fas fa-folder-open fa-3x mb-3 opacity-50"></i>
                    <p>Aucune session</p>
                    <p class="small">Créez une nouvelle session pour commencer.</p>
                </div>`;
            return;
        }

        sessionsContainer.innerHTML = `
            <div class="table-responsive">
                <table class="table table-hover mb-0">
                    <thead><tr>
                        <th>Nom</th>
                        <th>Caméras</th>
                        <th>Statut</th>
                        <th>Date</th>
                        <th class="text-end">Actions</th>
                    </tr></thead>
                    <tbody>
                        ${sessions.map(s => `
                            <tr>
                                <td>${escapeHtml(s.name)}</td>
                                <td><span class="badge bg-secondary">${s.camera_count}</span></td>
                                <td>${getStatusBadge(s.status)}</td>
                                <td>${formatDate(s.created_at)}</td>
                                <td class="text-end">
                                    <div class="btn-group btn-group-sm">
                                        <button class="btn btn-outline-info load-session-btn" data-id="${s.id}" title="Charger">
                                            <i class="fas fa-folder-open"></i>
                                        </button>
                                        <button class="btn btn-outline-secondary rename-session-btn" data-id="${s.id}" data-name="${escapeHtml(s.name).replace(/"/g, '&quot;')}" title="Renommer">
                                            <i class="fas fa-pen"></i>
                                        </button>
                                        <button class="btn btn-outline-warning duplicate-session-btn" data-id="${s.id}" title="Dupliquer (copie de test — vidéos partagées, aucune ré-analyse)">
                                            <i class="fas fa-copy"></i>
                                        </button>
                                        <button class="btn btn-outline-danger delete-session-btn" data-id="${s.id}" title="Supprimer">
                                            <i class="fas fa-trash"></i>
                                        </button>
                                    </div>
                                </td>
                            </tr>
                        `).join('')}
                    </tbody>
                </table>
            </div>`;

        // Attach event listeners
        sessionsContainer.querySelectorAll('.load-session-btn').forEach(btn => {
            btn.addEventListener('click', () => loadSession(btn.dataset.id));
        });
        sessionsContainer.querySelectorAll('.delete-session-btn').forEach(btn => {
            btn.addEventListener('click', () => deleteSession(btn.dataset.id));
        });
        sessionsContainer.querySelectorAll('.rename-session-btn').forEach(btn => {
            btn.addEventListener('click', () => renameSession(btn.dataset.id, btn.dataset.name));
        });
        sessionsContainer.querySelectorAll('.duplicate-session-btn').forEach(btn => {
            btn.addEventListener('click', () => duplicateSession(btn.dataset.id));
        });
    }

    async function duplicateSession(sessionId) {
        if (!confirm('Dupliquer cette session à l\'identique ?\n\nLa copie partage les vidéos source (aucune ré-analyse) — idéale pour tester/debug sans risquer l\'original.')) return;
        try {
            const resp = await fetch(`${config.urls.deleteSession}${sessionId}/duplicate/`, {
                method: 'POST',
                headers: { 'X-CSRFToken': config.csrfToken },
            });
            const d = await resp.json();
            if (d.success) {
                loadSessions();
                alert(`Session dupliquée : « ${d.name} ».`);
            } else {
                alert('Échec de la duplication : ' + (d.error || '?'));
            }
        } catch (e) {
            alert('Échec de la duplication : ' + e.message);
        }
    }

    async function renameSession(sessionId, currentName) {
        const name = prompt('Nouveau nom de la session :', currentName || '');
        if (name === null) return;                 // annulé
        const trimmed = name.trim();
        if (!trimmed || trimmed === currentName) return;
        try {
            const form = new FormData();
            form.append('name', trimmed);
            const resp = await fetch(`${config.urls.updateSession}${sessionId}/update/`, {
                method: 'POST',
                headers: { 'X-CSRFToken': config.csrfToken },
                body: form,
            });
            const data = await resp.json();
            if (data.success) {
                loadSessions();   // rafraîchit le tableau ET le menu déroulant
            } else {
                alert('Échec du renommage : ' + (data.error || 'inconnu'));
            }
        } catch (e) {
            alert('Échec du renommage : ' + e.message);
        }
    }

    async function createSession() {
        const nameInput = document.getElementById('newSessionName');
        const name = nameInput.value.trim();

        try {
            const form = new FormData();
            form.append('name', name);

            const resp = await fetch(config.urls.createSession, {
                method: 'POST',
                headers: { 'X-CSRFToken': config.csrfToken },
                body: form,
            });
            const data = await resp.json();

            if (data.success) {
                currentSessionId = data.session_id;
                saveActiveSession(data.session_id);
                newSessionModal.hide();
                nameInput.value = '';
                clearCameraGrid();
                await loadSessions();
                sessionSelect.value = currentSessionId;
                deleteSessionBtn.disabled = false;
                startAnalysisBtn.disabled = false;
                refreshRightPanelActionState();
                loadPipelinePanel();
            } else {
                alert('Erreur: ' + (data.error || 'Inconnue'));
            }
        } catch (e) {
            console.error('Error creating session:', e);
            alert('Erreur lors de la création');
        }
    }

    async function loadSession(sessionId) {
        try {
            const resp = await fetch(`${config.urls.getSession}${sessionId}/`);
            if (!resp.ok) {
                // Session no longer exists (deleted, wrong user, …) — clear state
                saveActiveSession(null);
                return;
            }
            const data = await resp.json();

            currentSessionId = sessionId;
            // Capturer la position timeline sauvegardée TÔT : le setup appelle syncStop()
            // → syncSeek(0) → saveTime(0) qui écraserait la valeur avant le restore.
            try {
                _restoreTargetTime = parseFloat(localStorage.getItem('cam_analyzer_time_' + sessionId) || '0') || 0;
            } catch (e) { _restoreTargetTime = 0; }
            saveActiveSession(sessionId);
            sessionSelect.value = sessionId;
            deleteSessionBtn.disabled = false;
            startAnalysisBtn.disabled = false;
            updateRtmapsPanel();

            // Clear and restore cameras
            clearCameraGrid();
            cameras = {};
            lastRoadMask = {};   // reset overlay route persistant (nouvelle session)

            // Chaque étape non-critique est isolée : son échec ne doit JAMAIS empêcher
            // l'affichage du rapport (le vrai objectif). `_safe` avale + logue.
            const _safe = (label, fn) => { try { fn(); } catch (e) { console.error('[loadSession] ' + label, e); } };

            if (data.cameras) {
                data.cameras.forEach(cam => {
                    cameras[cam.position] = cam;
                    _safe('showCameraVideo:' + cam.position, () => showCameraVideo(cam.position, cam.video_url, cam));
                });
            }
            _safe('refreshAnonymizedBtn', refreshAnonymizedBtn);

            // Offset de synchro GPS↔vidéo (recalage manuel par session).
            gpsTimeOffset = data.gps_time_offset || 0;
            gpsTimeScale = data.gps_time_scale || 1;
            // Yaw réels des caméras (calibration de session) — les caméras terrain ne
            // sont pas toutes à 0/±90/180°. Surcharge les défauts CAMERA_YAW.
            try {
                const _cy = (data.config && data.config.camera_yaw) || {};
                Object.keys(CAMERA_YAW).forEach(p => {
                    if (_cy[p] != null && isFinite(_cy[p])) camYaw[p] = parseFloat(_cy[p]);
                });
                // FOV V réellement utilisé à l'annotation (écrit par l'analyse) → si la
                // session a été annotée avec le FOV réel, distScale redevient 1 (pas de
                // double correction). Sessions anciennes sans la clé : legacy 60°/90°.
                const _fu = (data.config && data.config.fov_v_used) || {};
                Object.keys(CAMERA_YAW).forEach(p => {
                    if (_fu[p] != null && isFinite(_fu[p])) camFovUsed[p] = parseFloat(_fu[p]);
                });
                // FOV réels surchargés par session (vari-focales latérales incertaines).
                const _cf = (data.config && data.config.camera_fov) || {};
                Object.keys(CAMERA_YAW).forEach(p => {
                    if (_cf[p] && isFinite(_cf[p].h)) camFovH[p] = parseFloat(_cf[p].h);
                    if (_cf[p] && isFinite(_cf[p].v)) camFovV[p] = parseFloat(_cf[p].v);
                });
                const _ci = (data.results_summary && data.results_summary.camera_intrinsics) || {};
                Object.keys(CAMERA_YAW).forEach(p => {
                    const m = _ci[p];
                    if (m && isFinite(m.fov_h) && isFinite(m.fov_v)) measuredFov[p] = { h: +m.fov_h, v: +m.fov_v };
                    const y = m && m.mount_yaw;
                    if (y && y.applicable && isFinite(y.yaw_deg)) measuredYaw[p] = +y.yaw_deg;
                    else delete measuredYaw[p];
                });
                // Levier d'antenne GPS surchargé par session (défaut : coin arrière droit ENA).
                camAntennaCfg = (data.config && data.config.gps_antenna) || null;
                // Bascules ⚑ Modes : état effectif servi par le serveur (registre + config).
                (data.features || []).forEach(f => { camFeat[f.key] = !!f.enabled; });
                rebuildCamGeo();
                renderFeatPanel(data.features || []);
            } catch (e) { /* défauts conservés */ }
            try {
                stationaryGids = new Set((data.results_summary && data.results_summary.stationary_global_tracks) || []);
                sessionBranches = (data.results_summary && data.results_summary.intersection_branches) || {};
                sessionMarkings = (data.results_summary && data.results_summary.intersection_markings) || {};
                orthoMarkings = (data.results_summary && data.results_summary.ortho_markings) || {};
                orthoRecalage = (data.results_summary && data.results_summary.ortho_recalage) || null;
                orthoCorrection = (data.results_summary && data.results_summary.ortho_correction) || null;
                shuttleFilter = (data.results_summary && data.results_summary.shuttle_filter) || null;
                laneMapRecalage = (data.results_summary && data.results_summary.lane_map_recalage) || null;
                gpsLatency = (data.results_summary && data.results_summary.visual_yaw
                              && data.results_summary.visual_yaw.gps_latency) || null;
                stationaryAnchors = (data.results_summary && data.results_summary.stationary_anchors) || {};
                sessionAnalyzedRanges = (data.config && data.config.analyzed_ranges) || {};
            } catch (e) { stationaryGids = new Set(); stationaryAnchors = {}; sessionAnalyzedRanges = {}; }
            // Largeur de voie : override manuel (par session) > auto-estimée > défaut 3,5m.
            let _lwManual = null;
            try { _lwManual = localStorage.getItem('cam_analyzer_lane_width_' + sessionId); } catch (e) { /* noop */ }
            laneWidthM = _lwManual ? (parseFloat(_lwManual) || 3.5)
                : (data.lane_width_m && data.lane_width_m > 0 ? data.lane_width_m : 3.5);
            const _lws = document.getElementById('laneWidthSlider');
            if (_lws) _lws.value = laneWidthM;
            const _lwv = document.getElementById('laneWidthVal');
            if (_lwv) _lwv.textContent = laneWidthM.toFixed(1) + 'm';
            const _goi = document.getElementById('gpsOffsetInput');
            if (_goi) _goi.value = gpsTimeOffset;
            const _gos = document.getElementById('gpsOffsetSlider');
            if (_gos) _gos.value = gpsTimeOffset;

            // Set profile + update report type badge + active-profile context
            _safe('profile', () => {
                if (data.profile_id) {
                    profileSelect.value = data.profile_id;
                    const selectedOpt = profileSelect.options[profileSelect.selectedIndex];
                    setReportTypeBadge(selectedOpt ? selectedOpt.dataset.reportType : null);
                    loadActiveProfile(data.profile_id);
                } else {
                    setReportTypeBadge(null);
                    loadActiveProfile(null);
                }
            });

            // Right-panel exports enabled only when analysis has finished
            _safe('exports', () => setRightPanelExportsEnabled(data.status === 'completed'));
            // Pipeline des passes (analyse incrémentale) : le montrer aussi au chargement.
            _safe('pipeline', () => loadPipelinePanel());
            _safe('playback', () => updatePlaybackControls());
            _safe('windows', () => renderIntersectionWindows(data.intersection_windows || []));
            // Mini-carte : trajectoire + intersections + navette (Leaflet, peut throw).
            _safe('minimap', () => renderMiniMap(data.gps_track || [], data.intersection_windows || []));

            // Check session status and react — s'exécute TOUJOURS (rapport garanti).
            if (data.status === 'processing' || data.status === 'pending') {
                setAnalysisUI(true);
                showResults(data.results_summary);  // dernier rapport généré, consultable pendant l'analyse
                startStatusPolling(sessionId);
            } else if (data.status === 'failed' && data.error_message) {
                showResults(null);
                alert('Dernière analyse échouée: ' + data.error_message);
            } else {
                // completed / paused / cancelled (+ completed sans résumé) : afficher
                // le rapport PARTIEL + détections depuis la BDD (données conservées).
                // showResults charge l'analytics même sans results_summary.
                showResults(data.results_summary);
                loadAllDetections(sessionId);
                setRightPanelExportsEnabled(data.status === 'completed' || data.status === 'paused');
            }
        } catch (e) {
            // Ne plus avaler silencieusement : un throw ici laissait l'UI en état
            // partiel (tuiles au placeholder « import ») + pas de rapport.
            console.error('Error loading session:', e);
            alert('Erreur au chargement de la session : ' + (e && e.message ? e.message : e)
                + '\n(détails dans la console F12)');
        }
    }

    async function deleteSession(sessionId) {
        // La fenêtre commune (2026-12-27) : ses vidéos sont libérées, jamais effacées sans le demander.
        const answer = await WamaApp.confirmRemoval('Supprimer cette session ? Cette action est définitive.',
                                                    { surface: 'cam_analyzer', pk: sessionId });
        if (!answer.ok) return;

        try {
            const resp = await fetch(`${config.urls.deleteSession}${sessionId}/delete/`, {
                method: 'POST',
                headers: { 'X-CSRFToken': config.csrfToken },
                body: new URLSearchParams(answer.drawn ? { drawn: '1' } : {}),
            });

            if (resp.ok) {
                await WamaApp.settleRemoval(answer, await resp.json());
                if (currentSessionId === sessionId) {
                    stopStatusPolling();
                    currentSessionId = null;
                    saveActiveSession(null);
                    clearCameraGrid();
                    deleteSessionBtn.disabled = true;
                    startAnalysisBtn.disabled = true;
                    playbackControls.style.display = 'none';
                    hideProgress();
                    hideResults();
                }
                await loadSessions();
            } else {
                alert('Erreur lors de la suppression de la session');
            }
        } catch (e) {
            console.error('Error deleting session:', e);
            alert('Erreur lors de la suppression de la session');
        }
    }

    // =========================================================================
    // Camera Drag & Drop
    // =========================================================================

    function initDropZones() {
        positions.forEach(pos => {
            const zone = document.getElementById(`dropzone-${pos}`);
            if (!zone) return;

            zone.addEventListener('dragover', e => {
                e.preventDefault();
                e.stopPropagation();
                zone.classList.add('drag-over');
            });

            zone.addEventListener('dragleave', e => {
                e.preventDefault();
                zone.classList.remove('drag-over');
            });

            zone.addEventListener('drop', e => {
                e.preventDefault();
                e.stopPropagation();
                zone.classList.remove('drag-over');

                const files = e.dataTransfer.files;
                if (files.length > 0 && currentSessionId) {
                    const file = files[0];
                    if (file.type.startsWith('video/')) {
                        uploadCamera(pos, file);
                    } else {
                        alert('Veuillez déposer un fichier vidéo');
                    }
                } else if (!currentSessionId) {
                    alert('Créez ou sélectionnez une session d\'abord');
                }
            });

            // Handle drop from FileManager sidebar (vakata DND — dispatches filemanager:filedrop)
            zone.addEventListener('filemanager:filedrop', async function (e) {
                if (!currentSessionId) {
                    alert('Créez ou sélectionnez une session d\'abord');
                    return;
                }
                const { path, name, mime } = e.detail;
                try {
                    const mediaUrl = (window.MEDIA_URL || '/media/') + path;
                    const response = await fetch(mediaUrl);
                    if (!response.ok) throw new Error(`HTTP ${response.status}`);
                    const blob = await response.blob();
                    const file = new File([blob], name || 'video', { type: blob.type || mime || 'video/mp4' });
                    if (!file.type.startsWith('video/')) {
                        alert('Le fichier déposé n\'est pas une vidéo');
                        return;
                    }
                    uploadCamera(pos, file);
                } catch (err) {
                    console.error('[cam_analyzer] FileManager drop failed:', err);
                    alert('Erreur lors de l\'import depuis le filemanager');
                }
            });

            // Also allow click to select file
            zone.addEventListener('click', e => {
                if (!currentSessionId) {
                    alert('Créez ou sélectionnez une session d\'abord');
                    return;
                }
                // Don't trigger if clicking on video or buttons
                if (e.target.closest('.camera-video') || e.target.closest('.remove-camera-btn')) return;

                const input = document.createElement('input');
                input.type = 'file';
                input.accept = 'video/*';
                input.onchange = () => {
                    if (input.files.length > 0) {
                        uploadCamera(pos, input.files[0]);
                    }
                };
                input.click();
            });
        });

        // Remove camera buttons
        document.querySelectorAll('.remove-camera-btn').forEach(btn => {
            btn.addEventListener('click', e => {
                e.stopPropagation();
                const pos = btn.dataset.position;
                if (cameras[pos]) {
                    removeCamera(cameras[pos].id, pos);
                }
            });
        });
    }

    async function uploadCamera(position, file) {
        if (!currentSessionId) return;

        const zone = document.getElementById(`dropzone-${position}`);
        const placeholder = zone.querySelector('.drop-placeholder');
        if (placeholder) {
            placeholder.innerHTML = `
                <i class="fas fa-spinner fa-spin fa-2x mb-2"></i>
                <div class="small">Upload en cours...</div>`;
        }

        try {
            const form = new FormData();
            form.append('position', position);
            form.append('video_file', file);

            const resp = await fetch(`${config.urls.uploadCamera}${currentSessionId}/cameras/upload/`, {
                method: 'POST',
                headers: { 'X-CSRFToken': config.csrfToken },
                body: form,
            });
            const data = await resp.json();

            if (data.success && data.camera) {
                cameras[position] = data.camera;
                showCameraVideo(position, data.camera.video_url, data.camera);
                updatePlaybackControls();
                loadSessions();  // refresh camera count
            } else {
                alert('Erreur: ' + (data.error || 'Upload échoué'));
                resetDropZone(position);
            }
        } catch (e) {
            console.error('Error uploading camera:', e);
            alert('Erreur lors de l\'upload');
            resetDropZone(position);
        }
    }

    async function removeCamera(cameraId, position) {
        if (!confirm('Retirer cette caméra et ses détections de la session ?')) return;
        try {
            const resp = await fetch(`${config.urls.deleteCamera}${cameraId}/delete/`, {
                method: 'POST',
                headers: { 'X-CSRFToken': config.csrfToken },
            });

            if (resp.ok) {
                delete cameras[position];
                resetDropZone(position);
                updatePlaybackControls();
                loadSessions();
                window.WamaFM?.deleted?.();        // sa vidéo, libérée, est annoncée (`released-files.js`)
            } else {
                alert('Erreur lors du retrait de la caméra');
            }
        } catch (e) {
            console.error('Error removing camera:', e);
            alert('Erreur lors du retrait de la caméra');
        }
    }

    // ── Vidéos ANONYMISÉES pour l'affichage (passes `anonymize_*`, 2026-10-12) ──────────────
    // Option du volet droit (« Anonymisé », groupe Vue) : le lecteur reste celui de toujours, il
    // reçoit seulement une autre source — la vidéo floutée de la caméra quand elle existe.
    // Préférence de CE navigateur (localStorage), jamais un réglage de session.
    const ANON_VIEW_KEY = 'camAnalyzer:anonymizedView';
    let anonymizedView = false;
    try { anonymizedView = localStorage.getItem(ANON_VIEW_KEY) === '1'; } catch (e) { /* noop */ }

    function cameraVideoUrl(camData, fallbackUrl) {
        if (anonymizedView && camData && camData.anonymized_video_url) return camData.anonymized_video_url;
        return (camData && camData.video_url) || fallbackUrl;
    }

    function refreshAnonymizedBtn() {
        const btn = document.getElementById('anonymizedViewBtn');
        if (!btn) return;
        const available = Object.values(cameras).some(c => c && c.anonymized_video_url);
        btn.disabled = !available;
        const on = anonymizedView && available;
        btn.classList.toggle('btn-success', on);
        btn.classList.toggle('btn-outline-success', !on);
        btn.title = available
            ? "Afficher les vidéos ANONYMISÉES (visages et plaques floutés aux intersections, image entière floutée ailleurs). Affichage seul : l'analyse lit toujours les vidéos d'origine."
            : "Aucune vidéo anonymisée pour cette session : lancer les passes « Anonymisation » du pipeline.";
        // Son ▾ : actif dès que la DÉTECTION a tourné (le seuil se règle avant tout floutage).
        const caret = document.getElementById('anonymizeSettingsBtn');
        if (caret) {
            const detected = anonDetectionsAvailable();
            caret.disabled = !detected;
            caret.title = detected
                ? "Réglages de « Anonymisé » : seuil du floutage, avec un aperçu sur les vidéos"
                : "Réglages de « Anonymisé » : aucune détection d'anonymisation pour cette session — lancer « Anonymisation — détection » du pipeline.";
        }
        // Autre session : l'aperçu repart de ses propres détections.
        if (anonPreview.session !== null && anonPreview.session !== currentSessionId) {
            anonPreview.session = null;
            anonPreview.loading = null;
            anonPreview.docs = {};
            anonPreview.dirty = false;
            if (anonPreview.active) openTdPanel(null);
        }
    }

    function applyAnonymizedView() {
        const t = playheadT();
        const wasPlaying = isPlaying;
        if (wasPlaying) syncPause();
        let pending = 0;
        positions.forEach(pos => {
            const cam = cameras[pos];
            const video = document.getElementById(`video-${pos}`);
            if (!cam || !video || !cam.video_url) return;
            const url = cameraVideoUrl(cam);
            if (video.getAttribute('src') === url) return;
            pending += 1;
            video.addEventListener('loadeddata', () => {
                pending -= 1;
                if (pending === 0) {
                    syncSeek(t);
                    if (wasPlaying) syncPlay();
                }
            }, { once: true });
            video.src = url;
            video.load();
        });
        if (pending === 0 && wasPlaying) syncPlay();
        refreshAnonymizedBtn();
    }

    // ── RÉGLAGES D'UN BOUTON (son ▾) et APERÇU du seuil de floutage (2026-10-26) ─────────────
    // Demande de Fabien : un réglage se règle À CÔTÉ du bouton qu'il sert, et dit QUAND il agit
    // (⚡ tout de suite, ⟳ au prochain calcul). Un seul panneau ouvert à la fois.
    // Le seuil du floutage ne refait que la passe `anonymize_blur` (processeur). Un seuil PAR
    // CLASSE depuis le 2026-10-28 (`anonymize_class_min_confidence`, profil ; une classe sans le
    // sien prend `anonymize_min_confidence`) : une plaque et un visage oubliés n'ont pas le même
    // coût. Pour le choisir sans relancer à l'aveugle, les boîtes de la DÉTECTION sont tracées sur
    // la vidéo tant que son panneau est ouvert : vertes, floutées au seuil de leur classe ; rouges
    // barrées, laissées nettes. Même règle que le serveur (`display_anonymization.confident`) ; le
    // comblement entre images n'est pas tracé.
    const anonPreview = { session: null, docs: {}, loading: null, active: false, floors: null, dirty: false };
    const _fmtConf = v => Number(v).toFixed(2).replace('.', ',');
    // Noms affichés des classes de l'Anonymizer [singulier, pluriel] — il ne les déclare nulle part (ses
    // gabarits les écrivent) : à porter avec ses réglages.
    const _ANON_CLASS_NAMES = { face: ['visage', 'visages'], plate: ['plaque', 'plaques'] };
    const _anonClassName = c => (_ANON_CLASS_NAMES[c] || [c, c])[1];
    // Libellé d'une détection : le nom de sa classe du profil, sinon son étiquette brute.
    const _anonLabel = l => { const c = _anonClassOf(l); return c ? (_ANON_CLASS_NAMES[c] || [c])[0] : String(l || '?'); };
    // Classe du profil d'une détection : les écritures équivalentes viennent du serveur
    // (`anonymize_class_forms`, table commune `model_coverage`) — jamais recopiées ici.
    function _anonClassOf(label) {
        const norm = String(label || '').trim().toLowerCase().replace(/[_-]+/g, ' ');
        const forms = (activeProfile && activeProfile.anonymize_class_forms) || {};
        return Object.keys(forms).find(c => (forms[c] || []).includes(norm)) || null;
    }
    function _anonDefaultFloor() {
        const p = activeProfile || {};
        return typeof p.anonymize_min_confidence === 'number' ? p.anonymize_min_confidence : 0.25;
    }
    // Les seuils ENREGISTRÉS, une entrée par classe floutée du profil.
    function _anonSavedFloors() {
        const p = activeProfile || {};
        const own = p.anonymize_class_min_confidence || {};
        const out = {};
        (p.anonymize_classes || ['face', 'plate']).forEach(c => {
            out[c] = typeof own[c] === 'number' ? own[c] : _anonDefaultFloor();
        });
        return out;
    }
    function _anonFloor(label) {
        const c = _anonClassOf(label);
        const f = c && anonPreview.floors ? anonPreview.floors[c] : undefined;
        return typeof f === 'number' ? f : _anonDefaultFloor();
    }
    const _anonFloorsText = floors => Object.entries(floors)
        .map(([c, v]) => `${_anonClassName(c)} ${_fmtConf(v)}`).join(' · ');

    function anonDetectionsAvailable() {
        return Object.values(cameras).some(c => c && c.anonymize_detections_url);
    }

    function loadAnonDocs() {
        if (anonPreview.session === currentSessionId && anonPreview.loading) return anonPreview.loading;
        const sid = currentSessionId;
        anonPreview.session = sid;
        anonPreview.docs = {};
        anonPreview.loaded = false;
        anonPreview.loading = Promise.all(positions.map(async pos => {
            const cam = cameras[pos];
            if (!cam || !cam.anonymize_detections_url) return;
            try {
                const r = await fetch(cam.anonymize_detections_url);
                if (!r.ok) return;
                const doc = await r.json();
                if (sid !== currentSessionId) return;
                const byIndex = new Map();
                (doc.frames || []).forEach(fr => byIndex.set(Number(fr.i), fr.d || []));
                anonPreview.docs[pos] = { fps: doc.fps || cam.fps || 12, width: doc.width, height: doc.height,
                                          scope: doc.scope || [], byIndex };
            } catch (e) { console.warn("[cam_analyzer] détections d'anonymisation", pos, e); }
        })).then(() => { if (sid === currentSessionId) anonPreview.loaded = true; });
        return anonPreview.loading;
    }

    // Trace l'aperçu PAR-DESSUS l'overlay déjà dessiné (jamais d'effacement ici).
    function drawAnonPreview(pos) {
        if (!anonPreview.active) return;
        const doc = anonPreview.docs[pos];
        const canvas = document.getElementById(`canvas-${pos}`);
        const video = document.getElementById(`video-${pos}`);
        if (!doc || !canvas || !video || !doc.width || !doc.height) return;
        const { offsetX, offsetY, scaleX, scaleY } = fitOverlay(canvas, video, doc.width, doc.height);
        const ctx = canvas.getContext('2d');
        const idx = Math.round(video.currentTime * doc.fps);
        ctx.save();
        ctx.font = '11px sans-serif';
        ctx.textBaseline = 'bottom';
        const tag = (text, x, y, color) => {
            const w = ctx.measureText(text).width + 6;
            ctx.fillStyle = 'rgba(0,0,0,.65)'; ctx.fillRect(x, y - 13, w, 13);
            ctx.fillStyle = color; ctx.fillText(text, x + 3, y);
        };
        if (!doc.scope.some(([s, e]) => idx >= s && idx <= e)) {
            tag("Hors fenêtre d'intersection : image entière floutée", offsetX + 4, offsetY + 16, '#ffd54f');
            ctx.restore();
            return;
        }
        const dets = doc.byIndex.get(idx) || doc.byIndex.get(idx - 1) || doc.byIndex.get(idx + 1) || [];
        dets.forEach(d => {
            if (!Array.isArray(d.box) || d.box.length < 4) return;
            const conf = typeof d.conf === 'number' ? d.conf : 1;
            const kept = conf >= _anonFloor(d.label);
            const x = offsetX + d.box[0] * scaleX, y = offsetY + d.box[1] * scaleY;
            const w = (d.box[2] - d.box[0]) * scaleX, h = (d.box[3] - d.box[1]) * scaleY;
            const color = kept ? '#2ecc71' : '#ff4d4f';
            ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.setLineDash(kept ? [] : [4, 3]);
            ctx.strokeRect(x, y, w, h);
            if (!kept) { ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + w, y + h); ctx.stroke(); }
            ctx.setLineDash([]);
            tag(`${_anonLabel(d.label)} ${_fmtConf(conf)}`, x, Math.max(13, y - 1), color);
        });
        ctx.restore();
    }

    // Combien de détections ces seuils floutent, sous le curseur de leur classe, toutes caméras
    // chargées. Une détection d'une classe sans curseur (hors du profil) se compte à part.
    function updateAnonCounts() {
        const per = {};
        Object.values(anonPreview.docs).forEach(doc => doc.byIndex.forEach(dets => dets.forEach(d => {
            const k = _anonClassOf(d.label) || `?${_anonLabel(d.label)}`;
            const c = per[k] || (per[k] = { all: 0, kept: 0 });
            c.all += 1;
            if ((typeof d.conf === 'number' ? d.conf : 1) >= _anonFloor(d.label)) c.kept += 1;
        })));
        const line = c => `<span class="text-success">${c.kept.toLocaleString('fr-FR')} floutées</span>, `
            + `<span class="text-danger">${(c.all - c.kept).toLocaleString('fr-FR')} laissées nettes</span>`;
        const empty = `<span class="text-secondary">${anonPreview.loaded ? 'Aucune détection chargée.' : 'Chargement des détections…'}</span>`;
        document.querySelectorAll('#tdAnonPanel [data-anon-counts]').forEach(el => {
            const c = per[el.dataset.anonCounts];
            el.innerHTML = c ? line(c) : (anonPreview.loaded ? '<span class="text-secondary">aucune détection</span>' : empty);
        });
        const other = document.getElementById('anonOtherCounts');
        if (other) {
            other.innerHTML = Object.entries(per).filter(([k]) => k.startsWith('?'))
                .map(([k, c]) => `${escapeHtml(k.slice(1))}s (seuil commun ${_fmtConf(_anonDefaultFloor())}) : ${line(c)}`)
                .join('<br>');
        }
    }

    function renderAnonPanel() {
        const panel = document.getElementById('tdAnonPanel');
        if (!panel) return;
        const p = activeProfile || {};
        const saved = _anonSavedFloors();
        if (anonPreview.floors === null || !anonPreview.dirty) anonPreview.floors = { ...saved };
        const classes = Object.keys(saved).map(_anonClassName).join(', ');
        const sliders = Object.keys(saved).map(c => `
            <div class="d-flex align-items-center gap-1 mt-1"
                 title="Une détection de cette classe plus faible que ce seuil reste nette. Agit au prochain floutage : « Refaire le floutage ».">
                <span class="td-when">⟳</span>
                <span class="small text-secondary" style="min-width:104px;">Confiance min. — ${escapeHtml(_anonClassName(c))}</span>
                <input type="range" class="anon-floor-slider" data-anon-class="${escapeHtml(c)}" min="0" max="0.9" step="0.01"
                       value="${anonPreview.floors[c]}" style="width:90px;">
                <span class="small text-body-emphasis fw-semibold anon-floor-val" style="min-width:34px;">${_fmtConf(anonPreview.floors[c])}</span>
            </div>
            <div class="small ms-4" data-anon-counts="${escapeHtml(c)}" style="font-size:.7rem;"></div>`).join('');
        panel.innerHTML = `
            <div class="td-settings-title"><i class="fas fa-user-secret me-1"></i>Anonymisé — réglages du floutage</div>
            <div class="small text-secondary mb-1" style="font-size:.7rem;"
                 title="Les classes et le cran choisissent les détecteurs : les changer refait la DÉTECTION (GPU), puis le floutage.">
                <span class="td-when d-inline-block">⟳</span>Détection : ${escapeHtml(classes)} · cran ${p.anonymize_quality != null ? p.anonymize_quality : 50}
                — <a href="#" id="anonEditProfileLink">modifier dans le profil</a> (refait la détection, GPU)
            </div>
            ${sliders}
            <div class="small ms-4" id="anonOtherCounts" style="font-size:.7rem;"></div>
            <div class="small text-secondary mt-1" style="font-size:.68rem;">
                Aperçu sur les vidéos tant que ce panneau est ouvert :
                <span style="color:#2ecc71;">▭ floutée</span> · <span style="color:#ff4d4f;">▭ laissée nette</span> au seuil de sa classe
                (boîtes de la détection, sans le comblement entre images). Pour bien juger, garder « Anonymisé » éteint.
                Une seule passe de floutage, quels que soient les seuils.
            </div>
            <div id="anonBlurState"></div>
            <div class="small text-secondary mt-1" style="font-size:.68rem;">
                Réglage du profil « ${escapeHtml(p.name || '—')} » : il vaut pour toutes ses sessions.
            </div>`;
        panel.querySelectorAll('.anon-floor-slider').forEach(slider => {
            slider.oninput = () => {
                anonPreview.floors[slider.dataset.anonClass] = parseFloat(slider.value) || 0;
                anonPreview.dirty = Object.keys(saved).some(c => Math.abs(anonPreview.floors[c] - saved[c]) > 1e-9);
                slider.parentElement.querySelector('.anon-floor-val').textContent = _fmtConf(slider.value);
                const save = document.getElementById('anonSaveBtn');
                if (save) save.disabled = !anonPreview.dirty;
                updateAnonCounts();
                updateDetectionOverlay(playheadT());
            };
        });
        document.getElementById('anonEditProfileLink').onclick = (e) => { e.preventDefault(); openProfileEditor(); };
        renderAnonState();
        updateAnonCounts();
    }

    // État du floutage et ses boutons — re-rendu à chaque relevé du pipeline (suivi d'un floutage
    // en cours) sans toucher au curseur. Le seuil employé est rangé dans le résumé de la passe.
    function renderAnonState() {
        const box = document.getElementById('anonBlurState');
        if (!box) return;
        const rows = (_lastPipelinePasses || []).filter(r => r.pass_type === 'anonymize_blur');
        const done = rows.filter(r => ['SUCCESS', 'STALE'].includes(passStatus(r)));
        // Les seuils EMPLOYÉS, rangés au résumé de la passe : par classe depuis le 28/10, un seul avant.
        const used = done.map(r => {
            const s = r.output_summary || {};
            if (s.min_confidence_by_class && Object.keys(s.min_confidence_by_class).length) {
                return _anonFloorsText(s.min_confidence_by_class);
            }
            return typeof s.min_confidence === 'number' ? `${_fmtConf(s.min_confidence)} pour toutes les classes` : null;
        });
        const floors = [...new Set(used)];
        let state = 'jamais fait';
        if (done.length) {
            state = floors.length === 1 && floors[0] !== null ? `aux seuils ${floors[0]}`
                : (floors.every(v => v == null) ? 'sans seuil (fait avant le 26/10)' : 'à des seuils différents selon les caméras');
            if (rows.some(r => passStatus(r) === 'STALE')) state += ' — <span class="text-warning">périmé</span>';
        }
        const running = rows.some(r => passStatus(r) === 'RUNNING');
        const eta = rows.reduce((s, r) => s + (r.eta_seconds || 0), 0);
        const etaTxt = eta && window.WamaEta ? ` (${WamaEta.format(eta, 'low')})` : '';
        box.innerHTML = `
            <div class="small mt-1">Floutage actuel : ${state}</div>
            <div class="d-flex flex-wrap gap-1 mt-2">
                <button type="button" class="btn btn-sm btn-outline-success" id="anonSaveBtn" ${anonPreview.dirty ? '' : 'disabled'}
                        title="Enregistre les seuils dans le profil — le floutage des sessions de ce profil devient périmé">Enregistrer les seuils</button>
                <button type="button" class="btn btn-sm btn-success" id="anonReblurBtn" ${running ? 'disabled' : ''}
                        title="Enregistre les seuils s'ils ont changé, puis réécrit les vidéos floutées de cette session en une passe (processeur, sans nouvelle détection)">
                    ${running ? 'Floutage en cours…' : 'Refaire le floutage' + etaTxt}</button>
            </div>`;
        document.getElementById('anonSaveBtn').onclick = () => saveAnonThreshold().then(renderAnonState);
        document.getElementById('anonReblurBtn').onclick = reblurAnonymized;
    }

    async function saveAnonThreshold() {
        if (!activeProfile || !anonPreview.dirty) return true;
        try {
            const r = await fetch(`${config.urls.anonymizeThreshold}${activeProfile.id}/anonymize-threshold/`, {
                method: 'POST',
                headers: { 'X-CSRFToken': config.csrfToken, 'Content-Type': 'application/json' },
                body: JSON.stringify({ anonymize_class_min_confidence: anonPreview.floors }),
            });
            const d = await r.json();
            if (!d.success) { alert('Seuils non enregistrés : ' + (d.error || '?')); return false; }
            ['anonymize_min_confidence', 'anonymize_class_min_confidence', 'anonymize_class_forms']
                .forEach(k => { if (k in d) activeProfile[k] = d[k]; });
            anonPreview.dirty = false;
            await loadPipelinePanel();   // le floutage passe « périmé »
            return true;
        } catch (e) {
            alert('Seuils non enregistrés : ' + e.message);
            return false;
        }
    }

    async function reblurAnonymized() {
        const rows = (_lastPipelinePasses || []).filter(r => r.pass_type === 'anonymize_blur');
        const eta = rows.reduce((s, r) => s + (r.eta_seconds || 0), 0);
        const etaTxt = eta && window.WamaEta ? `, ${WamaEta.format(eta, 'low')}` : '';
        if (!confirm(`Refaire le floutage de cette session aux seuils ${_anonFloorsText(anonPreview.floors || _anonSavedFloors())} ?\n`
                     + `Les vidéos floutées sont réécrites (processeur, sans nouvelle détection${etaTxt}).`)) return;
        if (!(await saveAnonThreshold())) return;
        await runPasses(['anonymize_blur'], false);
        renderAnonState();
    }

    // Ouvre le panneau d'un ▾ (et ferme les autres) ; `null` les ferme tous.
    function openTdPanel(panelId) {
        document.querySelectorAll('#camAnalyzerMapToolbar .td-settings-toggle').forEach(btn => {
            const open = btn.dataset.tdPanel === panelId;
            btn.setAttribute('aria-expanded', open ? 'true' : 'false');
            const panel = document.getElementById(btn.dataset.tdPanel);
            if (panel) panel.classList.toggle('d-none', !open);
        });
        const anonOpen = panelId === 'tdAnonPanel';
        if (anonOpen !== anonPreview.active) {
            anonPreview.active = anonOpen;
            if (anonOpen) {
                renderAnonPanel();
                loadAnonDocs().then(() => { updateAnonCounts(); updateDetectionOverlay(playheadT()); });
            } else {
                anonPreview.dirty = false;
                updateDetectionOverlay(playheadT());
            }
        }
    }

    function showCameraVideo(position, videoUrl, camData) {
        const zone = document.getElementById(`dropzone-${position}`);
        const video = document.getElementById(`video-${position}`);
        const info = document.getElementById(`info-${position}`);
        const placeholder = zone.querySelector('.drop-placeholder');

        if (placeholder) placeholder.style.display = 'none';
        video.src = cameraVideoUrl(camData, videoUrl);
        video.style.display = 'block';
        video.load();
        zone.classList.add('has-video');
        if (info) info.style.display = 'flex';
        updateAnalyzedBadge(position);
        // Restaurer la position timeline QUAND la vidéo front est réellement seekable
        // (le restore dans setup s'exécutait trop tôt → la timeline repartait à 0).
        if (position === 'front') {
            video.addEventListener('loadeddata', () => {
                try {
                    // Utiliser la valeur capturée TÔT (avant que syncStop→saveTime(0) l'écrase).
                    const t = _restoreTargetTime || 0;
                    if (t > 0) syncSeek(t);
                } catch (e) { /* noop */ }
            }, { once: true });
        }
    }

    // Active profile context — set by loadSession after fetching profile details.
    // Drives the per-tile "Analysée / Lecture seule" badges and the right-panel
    // profile summary.
    let activeProfile = null;

    function updateAnalyzedBadge(position) {
        const info = document.getElementById(`info-${position}`);
        if (!info) return;
        let badge = info.querySelector('.analyzed-badge');
        if (!badge) {
            badge = document.createElement('span');
            badge.className = 'badge analyzed-badge';
            badge.style.cssText = 'font-size:0.6rem; padding:0.2rem 0.45rem;';
            // Insert after the position label (first .badge child)
            const firstBadge = info.querySelector('.badge');
            if (firstBadge && firstBadge.nextSibling) {
                info.insertBefore(badge, firstBadge.nextSibling);
            } else {
                info.appendChild(badge);
            }
        }
        const analyzed = activeProfile
            ? (activeProfile.analyzed_positions || ['front', 'rear']).includes(position)
            : (position === 'front' || position === 'rear');
        if (analyzed) {
            badge.textContent = 'Analysée';
            badge.style.background = '#198754';
            badge.style.color = '#fff';
            badge.title = 'YOLO sera exécuté sur cette vue';
        } else {
            badge.textContent = 'Lecture seule';
            badge.style.background = '#495057';
            badge.style.color = '#dee2e6';
            badge.title = 'Vue extraite pour visualisation, pas d\'analyse YOLO';
        }
    }

    function refreshAllAnalyzedBadges() {
        positions.forEach(pos => {
            if (cameras[pos]) updateAnalyzedBadge(pos);
        });
    }

    const POSITION_LABELS = { front: 'Avant', rear: 'Arrière', left: 'Gauche', right: 'Droite' };

    // ── Pipeline panel ───────────────────────────────────────────────────
    // Renders the passes (their common execution lines) and 2 main CTAs.
    // Called after loadSession + after any pass-changing operation.
    // L'état d'une passe est celui de sa ligne d'exécution COMMUNE (`ProcessRun`), dans le
    // vocabulaire commun (`PENDING` / `RUNNING` / `SUCCESS` / `FAILURE` / `STALE`) depuis le
    // 2026-10-04 : point d'état et libellé viennent de la présentation commune
    // (`.wama-status-dot`, `WamaApp.statusLabel`, `window.WAMA_STATES`), comme dans la bande des
    // process d'une card — plus de table d'icônes ni de libellés propre au Lab. Une passe jamais
    // jouée est `PENDING` (l'ancien état d'affichage « Jamais »).
    const passStatus = (p) => (window.WamaApp ? WamaApp.normalizeStatus(p.status)
                                              : String(p.status || '').toUpperCase());
    const passStatusLabel = (p) => (window.WamaApp ? WamaApp.statusLabel(p.status) : p.status);

    function _formatPassTooltip(p) {
        const lines = [`État : ${passStatusLabel(p)}`];
        if (p.completed_at) lines.push(`Terminé : ${new Date(p.completed_at).toLocaleString()}`);
        if (p.duration_s != null) lines.push(`Durée : ${p.duration_s.toFixed(1)} s`);
        if (p.error_message) lines.push(`Erreur : ${p.error_message.slice(0, 200)}`);
        const summary = p.output_summary || {};
        // `cameras` : une LISTE de positions, ou un COMPTE (passe `depth`, depth_estimator) —
        // un `.join` sur le compte faisait tomber tout le panneau en « Erreur de chargement ».
        if (summary.cameras != null) lines.push(`Caméras : ${Array.isArray(summary.cameras) ? summary.cameras.join(', ') : summary.cameras}`);
        if (summary.detections_total != null) lines.push(`Détections : ${summary.detections_total}`);
        if (summary.count != null) lines.push(`Nombre : ${summary.count}`);
        if (summary.events_count != null) lines.push(`Évènements : ${summary.events_count}`);
        if (summary.scanned != null) lines.push(`Frames analysées : ${summary.scanned}`);
        // Le résumé LISIBLE qu'une passe range elle-même (`lines`, 2026-12-20 — le contrôle des
        // caméras y met ses écarts par portée) : montré tel quel, sans table par passe ici.
        if (Array.isArray(summary.lines)) summary.lines.forEach(l => lines.push(String(l)));
        const params = p.parameters || {};
        const watched = Object.keys(params);
        if (watched.length) {
            lines.push('Paramètres watch :');
            for (const k of watched) {
                const v = params[k];
                lines.push(`  ${k} = ${typeof v === 'object' ? JSON.stringify(v).slice(0, 60) : v}`);
            }
        }
        return lines.join('\n');
    }

    // Dernier état du pipeline servi par le serveur (registre des passes + statuts) : la
    // SOURCE des ▶ d'étage et du CTA « Analyser » — jamais une liste de passes écrite ici.
    let _lastPipelinePasses = [];

    // Passes qu'un ▶ d'étage ne lance pas : l'extraction se relance depuis le panneau RTMaps.
    const STAGE_LAUNCH_EXCLUDED = new Set(['extraction']);

    // ▶ d'ÉTAGE (2026-09-07) — remplace les deux paires de boutons de tête (« Analyser » /
    // « SAM3 seul », barre d'outils ET panneau) : UNE seule voie de lancement, `run_passes`,
    // qui force la détection quand elle est demandée explicitement et CHAÎNE les calculs
    // dans l'ordre des dépendances. L'ancien « Analyser » passait par `start_analysis`, qui
    // EFFAÇAIT toutes les DetectionFrame sans confirmation — voie retirée du front.
    async function runStage(stage) {
        if (!currentSessionId) return;
        let list = _lastPipelinePasses;
        if (!list.length) list = (await loadPipelinePanel()) || [];
        // Une passe `on_demand` (registre serveur) ne part que par son ▶ ou la sélection.
        const types = [...new Set(list.filter(p => (p.stage || 'analyse') === stage && !p.on_demand)
                                      .map(p => p.pass_type))]
            .filter(t => !STAGE_LAUNCH_EXCLUDED.has(t))
            // Profondeur : GPU lourd et optionnel — seulement si la bascule ⚑ la demande.
            .filter(t => t !== 'depth' || camFeat.depth_estimation === true);
        if (!types.length) { alert('Aucune passe à lancer pour cet étage.'); return; }
        if (stage === 'analyse') {
            const withSam3 = types.includes('sam3_markings');
            if (!confirm(`Lancer TOUTE l'analyse (détection YOLO + voies${withSam3 ? ' + SAM3' : ''}, GPU) ?\n`
                         + 'La détection existante est refaite ; relancer ensuite ▶ Calculs.')) return;
        }
        await runPasses(types, false);
    }

    async function loadPipelinePanel() {
        // Retourne la liste des passes (état frais) — null si indisponible. Utilisé par
        // startPassesPolling pour détecter la fin des passes légères.
        const panel = document.getElementById('camAnalyzerPipelinePanel');
        if (!panel) return null;
        if (!currentSessionId) {
            panel.innerHTML = '<div class="text-secondary">Sélectionnez une session.</div>';
            return null;
        }
        try {
            const resp = await fetch(`${config.urls.listPasses}${currentSessionId}/passes/`);
            const data = await resp.json();
            // Passes de calcul EN FILE derrière la chaîne en cours (elles s'empilent, 2026-09-30).
            const _queued = new Set(data.queued_passes || []);
            const _rowHtml = (p) => {
                const _status = passStatus(p);
                const icon = `<span class="wama-status-dot" data-s="${_status}"></span>`;
                const tip = _formatPassTooltip(p).replace(/"/g, '&quot;');
                // Per-camera passes get a "[front]" / "[rear]" suffix (Prop A)
                const camSuffix = p.camera ? ` <span class="text-secondary" style="font-size:0.7rem;">[${p.camera}]</span>` : '';
                // The button payload includes camera for per-camera passes
                const dataPayload = p.camera
                    ? `data-rp-run="${p.pass_type}" data-rp-camera="${p.camera}"`
                    : `data-rp-run="${p.pass_type}"`;
                // Bouton de CYCLE (décision 2026-06-30) : ▶ jamais lancée, ⏳ en cours (pas d'arrêt
                // par passe côté serveur, d'où un sablier désactivé plutôt qu'un ⏹), ↻ sinon.
                const _inQueue = _queued.has(p.pass_type);
                const _running = _status === 'RUNNING';
                const _busy = _running || _inQueue;
                const _cycle = _busy ? '⏳' : (_status === 'PENDING' ? '▶' : '↻');
                // ETA (2026-10-01) : restant d'une passe en cours, durée d'une passe en file — format
                // commun `WamaEta` (≈, arrondi grossier : une estimation apprise, pas une mesure).
                const _etaS = _running ? p.eta_remaining_s : (_inQueue ? p.eta_seconds : null);
                const _eta = (_etaS != null && window.WamaEta) ? WamaEta.format(_etaS, 'low') : null;
                const _cycleTip = _running ? 'En cours…'
                    : (_inQueue ? 'En file — démarrera après la chaîne en cours'
                        : (_status === 'PENDING' ? 'Lancer ce passage seul' : 'Relancer ce passage seul'));
                // Sélection multiple (Analyse ET Calculs, 2026-09-30) : la case survit aux re-rendus
                // du suivi. L'extraction n'a pas de tâche propre : rien à cocher.
                const _sel = (p.pass_type !== 'extraction')
                    ? `<input type="checkbox" class="form-check-input m-0" data-rp-sel="${p.pass_type}"
                              title="Sélectionner pour « ▶ sélection »" ${passSelection.has(p.pass_type) ? 'checked' : ''}>`
                    : '';
                return `
                    <div class="d-flex align-items-center gap-2 py-1" title="${tip}">
                        ${_sel}
                        <span style="width:16px;text-align:center">${icon}</span>
                        <span class="flex-grow-1 text-body-emphasis" style="font-size:0.78rem;">${escapeHtml(p.label)}${camSuffix}</span>
                        ${_eta ? `<span class="text-secondary" style="font-size:0.7rem;" title="Durée restante estimée (apprise des exécutions précédentes)">${_eta}</span>` : ''}
                        <button type="button" class="btn btn-sm btn-outline-success py-0 px-1"
                                ${dataPayload} title="${_cycleTip}" ${_busy ? 'disabled' : ''}
                                style="font-size:0.7rem;">${_cycle}</button>
                    </div>`;
            };
            // Scinde le pipeline en deux étages lisibles : perception (« Analyse ») puis
            // dérivations (« Calculs »). L'étage vient du backend (champ `stage` de chaque passe).
            const _passes = data.passes || [];
            const _stageDefs = [
                ['analyse', '📷 Analyse', 'Perception : regarde les images (extraction, YOLO, lanes, SAM3, profondeur)'],
                ['calcul',  '🧮 Calculs', 'Dérive des données déjà extraites (événements, distances, tracking 360°, indicateurs, conflits)'],
            ];
            _lastPipelinePasses = _passes;
            if (anonPreview.active) renderAnonState();   // panneau « Anonymisé » ouvert : son état suit
            // ▶ d'ÉTAGE (2026-09-07) : lancer TOUTE l'analyse, ou TOUS les calculs. Le gating
            // du ▶ Calculs dérive du graphe : un calcul dérive des détections → grisé tant
            // qu'aucune détection YOLO n'est terminée (le serveur refuse aussi, 409).
            const _analyseDone = _passes.some(p => p.pass_type === 'yolo_detect' && passStatus(p) === 'SUCCESS');
            const rows = _stageDefs.map(([key, title, sub]) => {
                const group = _passes.filter(p => (p.stage || 'analyse') === key);
                if (!group.length) return '';
                const _blocked = key === 'calcul' && !_analyseDone;
                const _stageTip = key === 'analyse'
                    ? "Lancer TOUTE l'analyse (perception, GPU) : détection + voies + SAM3 si activé"
                    : (_blocked ? "Aucune détection en base : lancer l'analyse d'abord"
                                : 'Lancer TOUS les calculs (CPU, rejouables), enchaînés dans l\'ordre des dépendances');
                return `
                    <div class="d-flex align-items-center gap-2 mt-2 mb-1">
                        <span class="text-uppercase text-secondary flex-grow-1"
                              style="font-size:0.62rem;letter-spacing:0.08em;" title="${sub}">${title}</span>
                        <button type="button" class="btn btn-sm ${key === 'analyse' ? 'btn-outline-success' : 'btn-outline-info'} py-0 px-1"
                                data-rp-run-selected="${key}" ${_blocked ? 'disabled' : ''}
                                title="Lancer les passes cochées de cet étage, enchaînées dans l'ordre des dépendances (en file si une chaîne tourne déjà)"
                                style="font-size:0.7rem;">▶ sélection</button>
                        <button type="button" class="btn btn-sm ${key === 'analyse' ? 'btn-outline-success' : 'btn-outline-info'} py-0 px-1"
                                data-rp-stage="${key}" ${_blocked ? 'disabled' : ''} title="${_stageTip}"
                                style="font-size:0.7rem;">▶ tout</button>
                    </div>
                    ${group.map(_rowHtml).join('')}`;
            }).join('');
            // Total restant de la chaîne en cours + des passes en file (somme serveur).
            const _chainEta = (data.eta_chain_s != null && window.WamaEta)
                ? WamaEta.format(data.eta_chain_s, 'low') : null;
            panel.innerHTML = `
                ${_chainEta ? `<div class="small text-info mb-1" title="Passe en cours + passes de la chaîne et de la file, estimées d'après les exécutions précédentes">⏱ Reste ${_chainEta}</div>` : ''}
                ${rows || '<div class="text-secondary">Aucun passage enregistré.</div>'}
                <div class="d-grid gap-1 mt-2">
                    <button type="button" class="btn btn-sm btn-success" id="rpRunMissingBtn"
                            title="Lance les PASSES manquantes ou périmées (pas les tranches de temps : voir « Étendre la couverture »)">
                        <i class="fas fa-play me-1"></i>Compléter les passes (manquantes + périmées)
                    </button>
                    <button type="button" class="btn btn-sm btn-outline-warning" id="rpRunAllBtn">
                        <i class="fas fa-redo me-1"></i>Tout relancer (force)
                    </button>
                    <button type="button" class="btn btn-sm btn-outline-info" id="rpLoadPartialBtn"
                            title="Charge les détections actuellement en DB (utile pendant une analyse en cours ou après annulation)">
                        <i class="fas fa-eye me-1"></i>Afficher détections actuelles
                    </button>
                </div>
                <div class="small text-secondary mt-2" id="rpCoverageLine"></div>
                <div class="d-grid gap-1 mt-1">
                    <button type="button" class="btn btn-sm btn-outline-success" id="rpCompleteFullBtn"
                            title="Analyse UNIQUEMENT les tranches du parcours jamais analysées (registre de couverture). Ne ré-analyse rien d'existant, pas de vidéo annotée. Relancer « Calculer les indicateurs » ensuite pour souder les tranches.">
                        <i class="fas fa-puzzle-piece me-1"></i>Étendre la couverture (parcours complet)
                    </button>
                    <button type="button" class="btn btn-sm btn-outline-success" id="rpCompleteWinBtn"
                            title="Étend la couverture aux seules tranches manquantes DANS les fenêtres d'intersection (utile après correction des fenêtres).">
                        <i class="fas fa-puzzle-piece me-1"></i>Étendre la couverture (fenêtres)
                    </button>
                </div>`;
            // ── Ligne de couverture (registre analyzed_ranges, % vs durée vidéo) ─────
            try {
                const _covEl = document.getElementById('rpCoverageLine');
                const _dur = (typeof maxDuration === 'number' && maxDuration > 0) ? maxDuration : 0;
                if (_covEl && _dur) {
                    const parts = Object.entries(sessionAnalyzedRanges).map(([pos, rs]) => {
                        const sec = (rs || []).reduce((s, r) => s + Math.max(0, r[1] - r[0]), 0);
                        return `${pos[0].toUpperCase()}${Math.min(100, Math.round(sec / _dur * 100))}%`;
                    });
                    _covEl.textContent = parts.length
                        ? 'Couverture d\'analyse : ' + parts.join(' · ')
                        : 'Couverture d\'analyse : inconnue (session antérieure au registre)';
                }
            } catch (e) { /* affichage optionnel */ }
            const _completeAnalysis = async (scope, label) => {
                if (!currentSessionId) return;
                if (!confirm(`Compléter l'analyse (${label}) ? Seules les tranches jamais analysées seront traitées.`)) return;
                // Le batch est PRIORITAIRE sur le Live (même slot GPU) : coupe le Live
                // par le même chemin que le clic (persistance localStorage incluse).
                const _lb0 = document.getElementById('liveAnalysisBtn');
                if (_lb0 && _lb0.classList.contains('active')) _lb0.click();
                try {
                    const r = await fetch(`${config.urls.deleteSession}${currentSessionId}/complete-analysis/`, {
                        method: 'POST',
                        headers: { 'X-CSRFToken': config.csrfToken, 'Content-Type': 'application/json' },
                        body: JSON.stringify({ scope }),
                    });
                    const d = await r.json();
                    if (!d.success) { alert('Erreur : ' + (d.error || '?')); return; }
                    setAnalysisUI(true);
                    startStatusPolling(currentSessionId);
                } catch (e) {
                    console.error('completeAnalysis:', e);
                    alert('Erreur réseau');
                }
            };
            document.getElementById('rpCompleteFullBtn')?.addEventListener('click',
                () => _completeAnalysis('full', 'parcours complet'));
            document.getElementById('rpCompleteWinBtn')?.addEventListener('click',
                () => _completeAnalysis('windows', 'fenêtres intersections'));
            document.getElementById('rpRunMissingBtn')?.addEventListener('click', () => runPasses([], false));
            document.getElementById('rpRunAllBtn')?.addEventListener('click', () => {
                if (confirm('Relancer toutes les passes en force ? Cela écrase les résultats existants.')) {
                    runPasses([], true);
                }
            });
            // Proposition E — load partial detections at any time (running, paused, completed)
            document.getElementById('rpLoadPartialBtn')?.addEventListener('click', () => {
                loadAllDetections(currentSessionId);
                setRightPanelExportsEnabled(true);
            });
            panel.querySelectorAll('[data-rp-run]').forEach(btn => {
                btn.addEventListener('click', () => runPasses([btn.dataset.rpRun], false));
            });
            panel.querySelectorAll('[data-rp-stage]').forEach(btn => {
                btn.addEventListener('click', () => runStage(btn.dataset.rpStage));
            });
            panel.querySelectorAll('[data-rp-sel]').forEach(cb => {
                cb.addEventListener('change', () => {
                    const key = cb.dataset.rpSel;
                    if (cb.checked) passSelection.add(key); else passSelection.delete(key);
                    // une passe par caméra a une ligne par vue : toutes ses cases suivent
                    panel.querySelectorAll(`[data-rp-sel="${key}"]`).forEach(o => { o.checked = cb.checked; });
                });
            });
            const _stageOf = Object.fromEntries(_passes.map(p => [p.pass_type, p.stage || 'analyse']));
            panel.querySelectorAll('[data-rp-run-selected]').forEach(btn => {
                btn.addEventListener('click', async () => {
                    const stage = btn.dataset.rpRunSelected;
                    const types = [...passSelection].filter(k => _stageOf[k] === stage);
                    if (!types.length) {
                        alert(stage === 'analyse' ? "Cocher au moins une passe d'analyse."
                                                  : 'Cocher au moins une passe de calcul.');
                        return;
                    }
                    types.forEach(k => passSelection.delete(k));
                    await runPasses(types, false);
                });
            });
            calcChainQueued = !!data.chain_queued;
            // Des passes tournent (ou une chaîne attend en file) sans que CETTE page les suive —
            // page rechargée en cours de chaîne, lancement depuis un autre onglet : suivre. Sans
            // cela le panneau restait sur l'instantané du chargement jusqu'au rafraîchissement.
            if (!passesPoller.has('passes') && (calcChainQueued || _passes.some(p => passStatus(p) === 'RUNNING'))) {
                startPassesPolling();
            }
            return data.passes || [];
        } catch (e) {
            console.error('loadPipelinePanel:', e);
            panel.innerHTML = '<div class="text-danger small">Erreur de chargement</div>';
            return null;
        }
    }

    // ── Polling des PASSES légères (distance, conflits, lane_events, segments) ──────
    // Ces passes découplées ne touchent PAS session.status (seule l'analyse lourde le
    // fait) : le poller de session s'arrêtait au 1er tick (status resté 'completed'),
    // rechargeait les ANCIENNES données puis ne rafraîchissait plus jamais — l'état
    // « en cours » du panneau semblait figé (constat utilisateur 2026-07-17). On
    // surveille donc les passes elles-mêmes jusqu'à ce qu'aucune ne soit 'running',
    // avec une période de grâce (la tâche Celery peut mettre quelques secondes à
    // démarrer et à poser son état running).
    // La boucle est la boucle COMMUNE `WamaApp.Poller` (2026-10-13 : c'était un `setInterval`,
    // qui relançait sans attendre la réponse et tournait en onglet caché) ; son tour est le
    // chargeur du panneau lui-même (`request`), qui re-rend et rend l'état frais des passes.
    let passesTrack = { seenRunning: false, ticks: 0, idleTicks: 0 };
    const passesPoller = new WamaApp.Poller({
        request: () => (currentSessionId ? loadPipelinePanel() : null),
        interval: 2500,
        maxFails: Infinity,
        onData: (_key, passes) => onPassesTick(passes),
    });
    function stopPassesPolling() { passesPoller.stopAll(); }
    let calcChainQueued = false;   // verrou serveur : une chaîne ▶ Calculs est en file ou en cours
    const passSelection = new Set();   // passes cochées (« ▶ sélection » de chaque étage), gardées entre re-rendus
    function startPassesPolling() {
        stopPassesPolling();
        passesTrack = { seenRunning: false, ticks: 0, idleTicks: 0 };
        passesPoller.start('passes');
    }
    async function onPassesTick(passes) {
        if (!currentSessionId) { stopPassesPolling(); return; }
        const tr = passesTrack;
        tr.ticks += 1;
        if (passes === null) return;                // erreur transitoire → on réessaie
        // Une chaîne encore EN FILE (derrière une autre tâche du worker GPU) n'a aucune passe
        // « running » : sans ce test, le suivi s'arrêtait au bout de ~10 s et le panneau
        // invitait à relancer — d'où deux chaînes entrelacées (2026-09-29).
        if (passes.some(p => passStatus(p) === 'RUNNING') || calcChainQueued) { tr.seenRunning = true; tr.idleTicks = 0; return; }
        // Entre deux passes d'une chaîne, AUCUNE n'est « running » le temps que la suivante
        // démarre : un seul relevé inactif arrêtait le suivi en pleine chaîne. On en exige 3
        // consécutifs (~7,5 s).
        tr.idleTicks += 1;
        if ((tr.seenRunning && tr.idleTicks >= 3) || (!tr.seenRunning && tr.ticks >= 4)) {   // fini (ou jamais démarré)
            stopPassesPolling();
            loadAllDetections(currentSessionId);    // données ré-annotées fraîches
            loadSessions();
            setRightPanelExportsEnabled(true);
            // Données DÉRIVÉES du tracking (ancres, stationnés, couverture) : re-fetch
            // léger du payload session — sans réinitialiser lecteurs/vidéos.
            try {
                const r = await fetch(`${config.urls.getSession}${currentSessionId}/`);
                const d = await r.json();
                stationaryGids = new Set((d.results_summary && d.results_summary.stationary_global_tracks) || []);
                sessionBranches = (d.results_summary && d.results_summary.intersection_branches) || {};
                sessionMarkings = (d.results_summary && d.results_summary.intersection_markings) || {};
                orthoMarkings = (d.results_summary && d.results_summary.ortho_markings) || {};
                orthoRecalage = (d.results_summary && d.results_summary.ortho_recalage) || null;
                orthoCorrection = (d.results_summary && d.results_summary.ortho_correction) || null;
                shuttleFilter = (d.results_summary && d.results_summary.shuttle_filter) || null;
                laneMapRecalage = (d.results_summary && d.results_summary.lane_map_recalage) || null;
                gpsLatency = (d.results_summary && d.results_summary.visual_yaw
                              && d.results_summary.visual_yaw.gps_latency) || null;
                stationaryAnchors = (d.results_summary && d.results_summary.stationary_anchors) || {};
                sessionAnalyzedRanges = (d.config && d.config.analyzed_ranges) || {};
                // Corrections de trajectoire fraîches → ré-ingérer la trace (sinon la carte gardait
                // l'ancienne jusqu'au rechargement de la page). Vue conservée.
                renderMiniMap(rawGpsTrack, lastMiniMapWindows, { keepView: true });
                topDownLastRender = -999; updateMiniMapShuttle(playheadT());
            } catch (e) { /* prochaine sélection de session fera foi */ }
        }
    }

    async function runPasses(types, force) {
        if (!currentSessionId) return;
        const _lbP = document.getElementById('liveAnalysisBtn');
        if (_lbP && _lbP.classList.contains('active')) _lbP.click();   // batch prioritaire sur Live
        try {
            const resp = await fetch(`${config.urls.runPasses}${currentSessionId}/passes/run/`, {
                method: 'POST',
                headers: {
                    'X-CSRFToken': config.csrfToken,
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({ types, force }),
            });
            const data = await resp.json();
            if (!data.success) {
                alert('Erreur: ' + (data.error || 'lancement échoué'));
                return;
            }
            const launched = data.launched || [];
            // Des calculs tournent déjà : les passes demandées sont EN FILE (elles s'empilent) —
            // suivre, elles démarreront à la fin de la chaîne en cours.
            if ((data.queued || []).length) startPassesPolling();
            if (launched.includes('process_session_task')) {
                // Analyse LOURDE : session.status pilote l'UI globale + polling session.
                setAnalysisUI(true);
                startStatusPolling(currentSessionId);
            } else if (launched.some(t => t.endsWith('_task'))) {
                // Passe LÉGÈRE : session.status ne bouge pas (resté 'completed') — le
                // polling session s'arrêtait au 1er tick sans jamais rafraîchir la fin.
                // → suivre l'état des passes elles-mêmes.
                startPassesPolling();
            }
            await loadPipelinePanel();
        } catch (e) {
            console.error('runPasses:', e);
            alert('Erreur réseau');
        }
    }

    async function loadActiveProfile(profileId) {
        const summary = document.getElementById('camAnalyzerProfileSummary');
        if (!profileId) {
            activeProfile = null;
            if (summary) summary.innerHTML = '<span class="text-secondary">Aucun profil sélectionné.</span>';
            refreshAllAnalyzedBadges();
            return;
        }
        try {
            const resp = await fetch(config.urls.listProfiles);
            const data = await resp.json();
            const p = (data.profiles || []).find(x => String(x.id) === String(profileId));
            activeProfile = p || null;
            applyProfileConfidence();
            if (anonPreview.active && !anonPreview.dirty) renderAnonPanel();   // seuil changé dans la modale
            renderProfileSummary();
            refreshAllAnalyzedBadges();
        } catch (e) {
            console.error('Error loading active profile:', e);
        }
    }

    // Le filtre de confiance à l'affichage part du SEUIL DE DÉTECTION du profil (2026-12-26, accord
    // de Fabien) tant que ce navigateur n'en a pas posé un : le suivi garde des détections plus
    // faibles que le seuil, qui ne se montraient qu'avec le curseur à 0.
    function applyProfileConfidence() {
        if (overlayMinConfChosen || !activeProfile || typeof activeProfile.confidence !== 'number') return;
        overlayMinConf = activeProfile.confidence;
        if (overlayPanel) overlayPanel.setConfidence(overlayMinConf);
        if (!currentSessionId) return;
        const _t = playheadT();
        updateDetectionOverlay(_t);
        topDownLastRender = -999; updateMiniMapShuttle(_t);
    }

    function renderProfileSummary() {
        const summary = document.getElementById('camAnalyzerProfileSummary');
        if (!summary) return;
        if (!activeProfile) {
            summary.innerHTML = '<span class="text-secondary">Aucun profil sélectionné.</span>';
            return;
        }
        const p = activeProfile;
        const analyzed = (p.analyzed_positions || ['front', 'rear'])
            .map(x => POSITION_LABELS[x] || x).join(', ');
        const reportLabel = p.report_type === 'intersection_insertion'
            ? 'Insertions intersections' : 'Proximité & dépassements';
        const intersectionsCount = (p.intersections || []).length;
        const modelName = (p.model_path || '').split(/[\\/]/).pop() || '—';
        const classes = (p.target_classes || []).join(', ') || '—';
        // Le filtre d'AFFICHAGE suit les classes cibles du profil (ID COCO → nom) : si
        // seul « car » est coché, l'overlay ne montre que les voitures — sans ré-analyse.
        if (Array.isArray(p.target_classes) && p.target_classes.length) {
            overlayVisibleClasses = new Set(p.target_classes.map(c => {
                const nm = (config.cocoClasses && config.cocoClasses[c]) || String(c);
                return String(nm).toLowerCase();
            }).filter(Boolean));
            updateDetectionOverlay(playheadT());
        }
        const isIntersection = p.report_type === 'intersection_insertion';
        const sam3Enabled = !!p.sam3_markings_enabled;
        summary.innerHTML = `
            <div class="d-flex flex-column gap-1" style="font-size: 0.78rem;">
                <div><span class="text-secondary">Nom :</span> <span class="text-body-emphasis fw-semibold">${escapeHtml(p.name)}</span></div>
                <div><span class="text-secondary">Type :</span> <span class="text-body-emphasis">${reportLabel}</span></div>
                <div><span class="text-secondary">Modèle :</span> <span class="text-body-emphasis">${escapeHtml(modelName)}</span></div>
                <div><span class="text-secondary">Classes :</span> <span class="text-body-emphasis">${escapeHtml(classes)}</span></div>
                <div><span class="text-secondary">Vues analysées :</span> <span class="text-warning">${escapeHtml(analyzed)}</span></div>
                ${isIntersection ? `
                    <div><span class="text-secondary">Intersections :</span> <span class="text-body-emphasis">${intersectionsCount}</span></div>
                    <div><span class="text-secondary">Restreint aux fenêtres :</span> <span class="text-body-emphasis">${p.restrict_to_intersection_windows !== false ? 'Oui' : 'Non'}</span></div>
                ` : ''}
            </div>
            <button class="btn btn-sm btn-outline-warning mt-2 w-100" id="rpEditProfileBtn">
                <i class="fas fa-cog me-1"></i>Modifier le profil
            </button>
            <hr class="my-2 border-secondary opacity-50">
            <div class="text-secondary text-uppercase mb-1" style="font-size:0.7rem; letter-spacing:0.5px;">
                Lancer une analyse
            </div>
            <button class="btn btn-sm btn-success w-100 mb-1" id="rpStartAnalysisBtn"
                    title="= ▶ tout de l'étage Analyse du pipeline : détection véhicules (YOLO) + voies${sam3Enabled ? ' + SAM3' : ''}">
                <i class="fas fa-play me-1"></i>Analyser${sam3Enabled ? ' (+ SAM3)' : ''}
            </button>
            ${isIntersection ? `
                <button class="btn btn-sm btn-outline-info w-100 mb-1" id="rpRecomputeWindowsBtn"
                        title="Recalcule les fenêtres d'intersection à partir du profil — sans refaire l'analyse">
                    <i class="fas fa-sync-alt me-1"></i>Recalculer fenêtres
                </button>
            ` : ''}
            <button class="btn btn-sm btn-danger w-100" id="rpCancelAnalysisBtn" style="display:none">
                <i class="fas fa-stop me-1"></i>Annuler l'analyse
            </button>
        `;
        const btn = document.getElementById('rpEditProfileBtn');
        if (btn) btn.addEventListener('click', () => {
            // Call the editor opener directly rather than synthetically clicking
            // the toolbar button — avoids any synthetic-event quirk and the
            // function is identical for both entry points.
            openProfileEditor();
        });
        const recomputeBtn = document.getElementById('rpRecomputeWindowsBtn');
        if (recomputeBtn) recomputeBtn.addEventListener('click', recomputeWindows);
        const rpStart = document.getElementById('rpStartAnalysisBtn');
        if (rpStart) rpStart.addEventListener('click', () => runStage('analyse'));   // même voie que ▶ tout
        const rpCancel = document.getElementById('rpCancelAnalysisBtn');
        if (rpCancel) rpCancel.addEventListener('click', cancelAnalysis);
        // Sync visibility/enabled state with the toolbar twin buttons.
        refreshRightPanelActionState();
    }

    async function recomputeWindows() {
        if (!currentSessionId) return;
        const btn = document.getElementById('rpRecomputeWindowsBtn');
        const oldHTML = btn ? btn.innerHTML : null;
        if (btn) {
            btn.disabled = true;
            btn.innerHTML = '<i class="fas fa-spinner fa-spin me-1"></i>Recalcul...';
        }
        try {
            const url = `${config.urls.recomputeWindows}${currentSessionId}/recompute-windows/`;
            const resp = await fetch(url, {
                method: 'POST',
                headers: { 'X-CSRFToken': config.csrfToken },
            });
            const data = await resp.json();
            if (!data.success) {
                alert('Erreur: ' + (data.error || 'Recalcul échoué'));
                return;
            }
            // Re-render windows everywhere — dropdown, seek-bar markers, mini-map.
            const windows = data.intersection_windows || [];
            renderIntersectionWindows(windows);
            renderMiniMap(rawGpsTrack, windows, { keepView: true });
        } catch (e) {
            console.error('recomputeWindows failed:', e);
            alert('Erreur réseau lors du recalcul');
        } finally {
            if (btn) {
                btn.disabled = false;
                if (oldHTML) btn.innerHTML = oldHTML;
            }
        }
    }

    // « SAM3 seul » (barre d'outils + panneau) RETIRÉ le 2026-09-07 : doublon strict du ▶ de la
    // ligne `sam3_markings` du pipeline (même tâche `analyze_sam3_only_task`, via run_passes).

    // Mirror toolbar state on the right-panel action buttons. « Analyser » existe en deux
    // endroits (barre d'outils + panneau) pour que l'utilisateur lance d'où est son attention ;
    // les deux appellent la MÊME voie (`runStage('analyse')`) et restent synchrones ici.
    function refreshRightPanelActionState() {
        const start = document.getElementById('rpStartAnalysisBtn');
        const recompute = document.getElementById('rpRecomputeWindowsBtn');
        const cancel = document.getElementById('rpCancelAnalysisBtn');
        if (!start) return;  // panel summary not rendered yet

        const running = startAnalysisBtn.style.display === 'none'
                        && cancelAnalysisBtn.style.display !== 'none';
        const sessionReady = !!currentSessionId;

        // Disable the launcher while a job is running, and the recompute button
        // (it'd touch the windows the running task reads).
        start.disabled = !sessionReady || running || startAnalysisBtn.disabled;
        if (recompute) recompute.disabled = !sessionReady || running;

        if (cancel) cancel.style.display = running ? '' : 'none';
        // Hide the launcher while running so the cancel CTA is unambiguous.
        start.style.display = running ? 'none' : '';
    }

    // (escapeHtml is defined later — same scope, no conflict at call time)

    // Right-panel quick exports — wired to the same URLs used by the main results panel
    function setupRightPanelExports() {
        const map = [
            ['rpExportCsvBtn', () => exportDetectionsCsv()],
            ['rpExportJsonBtn', () => exportSessionJson()],
            ['rpExportSegmentsBtn', () => exportSegmentsCsv()],
            ['rpExportConflictsBtn', () => exportConflictsCsv()],
            ['rpExportInsertionsBtn', () => exportVehicleTableCsv('insertions')],
            ['rpExportOvertakesBtn', () => exportVehicleTableCsv('overtakes')],
        ];
        map.forEach(([id, handler]) => {
            const btn = document.getElementById(id);
            if (btn) btn.addEventListener('click', handler);
        });
    }

    function setRightPanelExportsEnabled(enabled) {
        ['rpExportCsvBtn', 'rpExportJsonBtn', 'rpExportSegmentsBtn', 'rpExportConflictsBtn',
         'rpExportInsertionsBtn', 'rpExportOvertakesBtn'].forEach(id => {
            const btn = document.getElementById(id);
            if (btn) btn.disabled = !enabled;
        });
    }

    function exportConflictsCsv() {
        if (!currentSessionId) return;
        window.location.href = `${config.urls.exportConflicts}${currentSessionId}/export/conflicts/`;
    }

    // Tableaux par véhicule (2026-10-29) : la passe « Tableaux par véhicule » les écrit ; avant elle, la
    // route répond 404 — on le dit au lieu d'ouvrir une page d'erreur.
    async function exportVehicleTableCsv(kind) {
        if (!currentSessionId) return;
        const base = `${config.urls.exportConflicts}${currentSessionId}`;
        const probe = await fetch(`${base}/vehicle-tables/`).then(r => r.json()).catch(() => null);
        if (!probe || !probe.available) {
            window.WamaApp?.toast("Tableaux par véhicule absents : lancer la passe « Tableaux par véhicule » (Calculs).", 'warning');
            return;
        }
        window.location.href = `${base}/export/${kind}/`;
    }

    function resetDropZone(position) {
        const zone = document.getElementById(`dropzone-${position}`);
        const video = document.getElementById(`video-${position}`);
        const info = document.getElementById(`info-${position}`);
        const placeholder = zone.querySelector('.drop-placeholder');

        video.src = '';
        video.style.display = 'none';
        zone.classList.remove('has-video');
        if (info) info.style.display = 'none';

        // Clear canvas
        clearCanvas(position);

        if (placeholder) {
            placeholder.style.display = '';
            placeholder.innerHTML = `
                <i class="fas fa-video fa-2x mb-2"></i>
                <div class="small">${getPositionLabel(position)}</div>
                <div class="text-muted small">Glisser une vidéo ici</div>`;
        }
    }

    function clearCameraGrid() {
        positions.forEach(pos => resetDropZone(pos));
        cameras = {};
        detectionData = {};
        syncStop();
        playbackControls.style.display = 'none';
    }

    // =========================================================================
    // Synchronized Playback
    // =========================================================================

    function updatePlaybackControls() {
        const activePositions = Object.keys(cameras);
        const sticky = document.getElementById('stickyBottomBar');
        if (activePositions.length === 0) {
            playbackControls.style.display = 'none';
            if (sticky) updateStickyBarVisibility();
            return;
        }

        playbackControls.style.display = 'block';
        if (sticky) sticky.style.display = '';

        // Calculate max duration
        maxDuration = 0;
        activePositions.forEach(pos => {
            const cam = cameras[pos];
            if (cam.duration && cam.duration > maxDuration) {
                maxDuration = cam.duration;
            }
        });

        syncSeekBar.max = maxDuration || 100;
        updateTimeDisplay(0);
        // (Restauration de la position déplacée sur l'event 'loadeddata' de la vidéo
        // front — voir showCameraVideo — car ici la vidéo n'est pas encore seekable.)

        // Re-render intersection markers now that maxDuration is known
        renderIntersectionWindows(intersectionWindows);
    }

    // ── rAF sync loop ────────────────────────────────────────────────────────
    // Drives seekbar, overlays and drift correction at display framerate (~60 Hz)
    // instead of the coarse timeupdate event (~4 Hz).
    const SYNC_THRESHOLD = 0.3;   // seconds — re-sync if drift exceeds this
    let rafHandle = null;
    let isSeeking = false;         // true while the user drags the seekbar

    function getRefPosition() {
        for (const pos of positions) {
            if (cameras[pos]) return pos;
        }
        return null;
    }

    function rafLoop() {
        const refPos = getRefPosition();
        if (!refPos || !isPlaying) { rafHandle = null; return; }

        const refVideo = document.getElementById(`video-${refPos}`);
        if (!refVideo) { rafHandle = null; return; }

        const refOffset = (cameras[refPos] && cameras[refPos].time_offset) || 0;
        const refTime   = refVideo.currentTime - refOffset;

        // RÉSILIENCE : le rendu (overlays, mini-carte, marquages…) ne doit JAMAIS tuer
        // la boucle d'animation — une donnée malformée figeait tout le playback quand la
        // navette approchait d'une intersection (constat 2026-07-20). On loggue et on
        // re-planifie toujours (finally).
        try {
        // Update seekbar + time display (only when user is not dragging)
        if (!isSeeking) {
            syncSeekBar.value = refTime;
            updateTimeDisplay(refTime);
            updateTimelineCursor(refTime);
            // Persister la position en lecture (throttle ~2s) pour la restaurer au refresh.
            if (Math.abs(refTime - _lastTimeSave) >= 2) { _lastTimeSave = refTime; saveTime(); }
        }

        // Per-camera: drift correction + overlay
        const speed = parseFloat(playbackSpeed.value) || 1;
        positions.forEach(pos => {
            const video  = document.getElementById(`video-${pos}`);
            const camCfg = cameras[pos];
            if (!video || !camCfg || !video.src) return;

            // Drift correction for non-reference cameras
            if (pos !== refPos && !video.paused) {
                const offset  = camCfg.time_offset || 0;
                const camTime = video.currentTime - offset;
                const drift   = camTime - refTime;
                if (Math.abs(drift) > SYNC_THRESHOLD) {
                    video.currentTime = Math.max(0, refTime + offset);
                }
            }

            // Overlay: each camera uses its own currentTime
            const data = detectionData[pos];
            if (data && data.frames.length) {
                const offset  = camCfg.time_offset || 0;
                drawOverlayAt(pos, data, video.currentTime - offset);
            } else if (anonPreview.active) {
                clearCanvas(pos); drawAnonPreview(pos);   // aperçu du floutage sans détections YOLO
            }
        });
        } catch (e) {
            if (window.console) console.warn('[cam_analyzer] rafLoop render error (loop survives):', e);
        } finally {
            rafHandle = requestAnimationFrame(rafLoop);
        }
    }

    function startRafLoop() {
        if (!rafHandle) rafHandle = requestAnimationFrame(rafLoop);
    }

    function stopRafLoop() {
        if (rafHandle) { cancelAnimationFrame(rafHandle); rafHandle = null; }
    }
    // ── End rAF sync loop ────────────────────────────────────────────────────

    function syncPlay() {
        isPlaying = true;
        playPauseIcon.className = 'fas fa-pause';

        const speed = parseFloat(playbackSpeed.value);
        const currentTime = parseFloat(syncSeekBar.value) || 0;
        positions.forEach(pos => {
            const video = document.getElementById(`video-${pos}`);
            if (video && video.src && cameras[pos]) {
                const offset = cameras[pos].time_offset || 0;
                video.currentTime = Math.max(0, currentTime + offset);
                video.playbackRate = speed;
                video.play().catch(() => {});
            }
        });

        startRafLoop();
    }

    // Persiste la position timeline courante (restaurée au rafraîchissement / retour session).
    function saveTime() {
        if (!currentSessionId) return;
        try { localStorage.setItem('cam_analyzer_time_' + currentSessionId, String(parseFloat(syncSeekBar.value) || 0)); }
        catch (e) { /* noop */ }
    }

    function syncPause() {
        isPlaying = false;
        playPauseIcon.className = 'fas fa-play';
        stopRafLoop();

        positions.forEach(pos => {
            const video = document.getElementById(`video-${pos}`);
            if (video && video.src) video.pause();
        });
        saveTime();
    }

    function syncStop() {
        syncPause();
        syncSeek(0);
    }

    function syncSeek(time) {
        positions.forEach(pos => {
            const video = document.getElementById(`video-${pos}`);
            if (video && video.src && cameras[pos]) {
                const offset = cameras[pos].time_offset || 0;
                video.currentTime = Math.max(0, time + offset);
            }
        });
        syncSeekBar.value = time;
        updateTimeDisplay(time);
        updateTimelineCursor(time);

        // Update overlays immediately at new position (works paused or playing)
        updateDetectionOverlay(time);
        saveTime();
    }

    function updateTimeDisplay(currentTime) {
        syncTimeDisplay.textContent = `${formatTime(currentTime)} / ${formatTime(maxDuration)}`;
    }

    // setupTimeSync is kept for backward-compat but no longer attaches timeupdate
    function setupTimeSync() { /* overlays are driven by rafLoop */ }

    // ── Frame stepping + reverse playback ────────────────────────────────────
    // Browsers don't support negative HTMLVideoElement.playbackRate, so reverse
    // is emulated with a setInterval that decrements currentTime each tick.
    let reverseTimer = null;

    function _firstCamFps() {
        for (const pos of positions) {
            const v = document.getElementById(`video-${pos}`);
            if (v && v.src && cameras[pos] && cameras[pos].fps) return cameras[pos].fps;
        }
        return 30;
    }

    function frameStep(deltaFrames) {
        stopReverse();
        if (isPlaying) syncPause();
        const fps = _firstCamFps();
        const t = Math.max(0, Math.min(maxDuration || 0,
            (parseFloat(syncSeekBar.value) || 0) + deltaFrames / fps));
        syncSeek(t);
    }

    function startReverse() {
        if (reverseTimer) return;
        if (isPlaying) syncPause();
        const fps = _firstCamFps();
        const speed = parseFloat(playbackSpeed.value) || 1;
        const stepMs = 1000 / (fps * speed);
        const reverseBtn = document.getElementById('syncReverseBtn');
        if (reverseBtn) reverseBtn.classList.add('active', 'btn-warning');
        reverseTimer = setInterval(() => {
            const t = (parseFloat(syncSeekBar.value) || 0) - 1 / fps;
            if (t <= 0) { syncSeek(0); stopReverse(); return; }
            syncSeek(t);
        }, stepMs);
    }

    function stopReverse() {
        if (!reverseTimer) return;
        clearInterval(reverseTimer);
        reverseTimer = null;
        const reverseBtn = document.getElementById('syncReverseBtn');
        if (reverseBtn) reverseBtn.classList.remove('active', 'btn-warning');
    }

    function toggleReverse() {
        if (reverseTimer) stopReverse();
        else startReverse();
    }

    // Event listeners
    syncPlayPauseBtn.addEventListener('click', () => {
        stopReverse();
        if (isPlaying) syncPause();
        else syncPlay();
    });

    // Auto-download keremberke/yolov8m-bdd100k-seg from HuggingFace.
    document.getElementById('downloadRoadModelBtn')?.addEventListener('click', async (e) => {
        const btn = e.currentTarget;
        const orig = btn.innerHTML;
        btn.disabled = true;
        btn.innerHTML = '<i class="fas fa-spinner fa-spin me-1"></i>Téléchargement...';
        try {
            const resp = await fetch(config.urls.downloadRoadModel, {
                method: 'POST',
                headers: { 'X-CSRFToken': config.csrfToken },
            });
            const data = await resp.json();
            if (data.success) {
                document.getElementById('roadModelPath').value = data.path;
                alert(data.message + '\nChemin : ' + data.path);
            } else {
                alert('Échec : ' + (data.error || 'inconnu'));
            }
        } catch (err) {
            console.error('Download failed:', err);
            alert('Erreur réseau pendant le téléchargement.');
        } finally {
            btn.disabled = false;
            btn.innerHTML = orig;
        }
    });

    document.getElementById('syncPrevFrameBtn')?.addEventListener('click', () => frameStep(-1));
    document.getElementById('syncNextFrameBtn')?.addEventListener('click', () => frameStep(1));
    document.getElementById('syncReverseBtn')?.addEventListener('click', toggleReverse);

    syncStopBtn.addEventListener('click', () => { stopReverse(); syncStop(); });

    // Shuttle J/K/L : la pièce COMMUNE WamaShuttle (mutualisée avec le Transcriber) ; ses touches
    // sont celles du lecteur, ci-dessous — comme le transport commun déclare les siennes.
    const camShuttle = window.WamaShuttle ? WamaShuttle.create({
        levels: [-4, -2, -1, 0, 0.5, 1, 1.5, 2, 4],
        apply: (speed) => {
            if (speed === 0) { stopReverse(); syncPause(); return; }
            if (speed < 0) { syncPause(); startReverse(); return; }
            stopReverse();
            if (!isPlaying) syncPlay();
            ['front', 'rear', 'left', 'right'].forEach(p => {
                const v = document.getElementById('video-' + p);
                if (v) v.playbackRate = speed;
            });
        },
    }) : null;

    // Le clavier commun (`WamaKeys`, 2026-10-29) : une brique prioritaire de la page — jamais en
    // saisie ni sous une modale (règle du module). Ses touches sont DÉCLARÉES au registre (brique
    // `cam_analyzer_player`, `cam_analyzer/surfaces.py`, 2026-12-08) : touche → action, lue par
    // `WamaKeys.action` — Ctrl/Alt/Méta y font une autre touche (Ctrl+R recharge la page).
    const CAM_PLAYER_KEYS = {
        'Space': 'toggle', 'ArrowLeft': 'frame_back', 'ArrowRight': 'frame_forward',
        'Shift+ArrowLeft': 'frames_back', 'Shift+ArrowRight': 'frames_forward',
        'KeyR': 'toggle_reverse', 'KeyJ': 'reverse', 'KeyK': 'stop', 'KeyL': 'forward',
    };
    const FRAME_STEPS = { frame_back: -1, frame_forward: 1, frames_back: -10, frames_forward: 10 };
    window.WamaKeys.register({ owner: 'cam_analyzer_player', scope: 'page', handle: (e) => {
        if (playbackControls.style.display === 'none') return false;
        const act = window.WamaKeys.action(e, 'cam_analyzer_player', CAM_PLAYER_KEYS);
        if (act === 'toggle') {
            stopReverse();
            if (isPlaying) syncPause(); else syncPlay();
        } else if (FRAME_STEPS[act]) {
            frameStep(FRAME_STEPS[act]);
        } else if (act === 'toggle_reverse') {
            toggleReverse();
        } else if (camShuttle && (act === 'reverse' || act === 'stop' || act === 'forward')) {
            camShuttle[act]();
        } else {
            return false;
        }
        return true;
    } });

    // While dragging: seek all videos + update overlay without restarting play
    syncSeekBar.addEventListener('mousedown', () => { isSeeking = true; });
    syncSeekBar.addEventListener('touchstart', () => { isSeeking = true; }, { passive: true });

    syncSeekBar.addEventListener('input', () => {
        syncSeek(parseFloat(syncSeekBar.value));
    });

    syncSeekBar.addEventListener('mouseup', () => { isSeeking = false; });
    syncSeekBar.addEventListener('touchend', () => { isSeeking = false; });

    playbackSpeed.addEventListener('change', () => {
        const speed = parseFloat(playbackSpeed.value);
        positions.forEach(pos => {
            const video = document.getElementById(`video-${pos}`);
            if (video) video.playbackRate = speed;
        });
    });

    // Jump to an intersection window (small offset before t_enter for context)
    const intersectionJumpSelect = document.getElementById('intersectionJumpSelect');
    if (intersectionJumpSelect) {
        intersectionJumpSelect.addEventListener('change', () => {
            const t = parseFloat(intersectionJumpSelect.value);
            if (!isNaN(t) && maxDuration > 0) {
                const target = Math.max(0, t - 2);  // 2s lead-in for approach context
                syncSeek(target);
                syncSeekBar.value = String(target);
            }
            intersectionJumpSelect.value = '';  // reset to placeholder for repeat jumps
        });
    }

    // =========================================================================
    // Analysis: Start, Poll, Cancel
    // =========================================================================

    function setAnalysisUI(running) {
        if (running) {
            startAnalysisBtn.style.display = 'none';
            cancelAnalysisBtn.style.display = '';
            analysisProgress.style.display = '';
            progressBar.style.width = '0%';
            progressPercent.textContent = '0%';
            progressLabel.textContent = 'Analyse en cours...';
        } else {
            startAnalysisBtn.style.display = '';
            cancelAnalysisBtn.style.display = 'none';
            analysisProgress.style.display = 'none';
        }
        refreshRightPanelActionState();
        updateStickyBarVisibility();
    }

    function hideProgress() {
        analysisProgress.style.display = 'none';
        startAnalysisBtn.style.display = '';
        cancelAnalysisBtn.style.display = 'none';
        refreshRightPanelActionState();
        updateStickyBarVisibility();
    }

    // `startAnalysis()` (POST …/start/ → `start_analysis`, qui EFFAÇAIT toutes les DetectionFrame
    // et le results_summary sans confirmation) n'est plus appelée du front depuis le 2026-09-07 :
    // « Analyser » = `runStage('analyse')`, la voie du pipeline. La vue reste servie (API).

    async function cancelAnalysis() {
        if (!currentSessionId) return;
        try {
            const resp = await fetch(`${config.urls.cancelAnalysis}${currentSessionId}/cancel/`, {
                method: 'POST',
                headers: { 'X-CSRFToken': config.csrfToken },
            });
            const data = await resp.json();
            if (data.success) {
                if (data.immediate) {
                    // PENDING session: cancelled immediately by server
                    stopStatusPolling();
                    hideProgress();
                    loadSessions();
                } else {
                    // PROCESSING session: waiting for task to check cancellation flag
                    progressLabel.textContent = 'Annulation en cours...';
                }
            }
        } catch (e) {
            console.error('Error cancelling analysis:', e);
        }
    }

    function startStatusPolling(sessionId) {
        stopStatusPolling();
        statusPoller.start(sessionId);
    }

    function stopStatusPolling() { statusPoller.stopAll(); }

    function onSessionStatus(sessionId, data) {
        const pct = Math.round(data.progress || 0);
        progressBar.style.width = `${pct}%`;
        progressPercent.textContent = `${pct}%`;
        if (data.status_message) {
            progressLabel.textContent = data.status_message;
        }

        if (data.intersection_windows) {
            renderIntersectionWindows(data.intersection_windows);
        }

        if (data.status === 'completed') {
            stopStatusPolling();
            hideProgress();
            showResults(data.results_summary);
            loadAllDetections(sessionId);
            loadSessions(); // refresh table
            setRightPanelExportsEnabled(true);
            loadPipelinePanel();
        } else if (data.status === 'paused') {
            // Proposition C — cancel maps to PAUSED. Partial data is
            // viewable ; the user can resume or just inspect what's done.
            stopStatusPolling();
            hideProgress();
            showResults(data.results_summary);  // rapport partiel (données conservées)
            loadAllDetections(sessionId);
            loadSessions();
            setRightPanelExportsEnabled(true);
            loadPipelinePanel();
        } else if (data.status === 'failed') {
            stopStatusPolling();
            hideProgress();
            alert('Analyse échouée: ' + (data.error_message || 'Erreur inconnue'));
            loadSessions();
        }
        // En cours (processing/pending) : on ne touche PAS au rapport — le dernier
        // rapport généré (results_summary du run précédent) reste affiché tel quel.
    }

    // =========================================================================
    // Results Display
    // =========================================================================

    function showResults(summary) {
        if (!summary || !summary.detections_total) {
            // Résumé vide/absent (ex. analyse interrompue → detections_total=0) : NE PAS
            // masquer resultsPanel — analyticsSection est DEDANS. On montre le conteneur,
            // on vide juste le résumé, et on charge le rapport analytics (depuis la BDD).
            resultsPanel.style.display = '';
            const _rc = document.getElementById('resultsContent');
            if (_rc) _rc.innerHTML = '<div class="text-secondary small">'
                + '<i class="fas fa-info-circle me-1"></i>Résumé indisponible (analyse interrompue) — '
                + 'rapport détaillé ci-dessous.</div>';
            if (currentSessionId) loadAnalytics(currentSessionId);
            return;
        }

        const posLabels = { front: 'Avant', rear: 'Arrière', left: 'Gauche', right: 'Droite' };

        let classHtml = '';
        if (summary.by_class) {
            const entries = Object.entries(summary.by_class).sort((a, b) => b[1] - a[1]);
            // Usagers de la route = badges colorés ; le reste (faux positifs COCO,
            // masques) est replié dans une note discrète plutôt qu'affiché en vrac.
            const road = entries.filter(([cls]) => ROAD_USER_CLASSES.has(cls.toLowerCase()));
            const other = entries.filter(([cls]) => !ROAD_USER_CLASSES.has(cls.toLowerCase()));
            classHtml = road.map(([cls, count]) => {
                const color = classColors[cls] || defaultColor;
                return `<span class="badge me-1 mb-1" style="background:${color};color:#000">${cls}: ${count}</span>`;
            }).join('');
            if (other.length) {
                const otherTotal = other.reduce((s, [, n]) => s + n, 0);
                const names = other.map(([cls]) => cls).slice(0, 8).join(', ')
                    + (other.length > 8 ? '…' : '');
                classHtml += `<span class="badge me-1 mb-1 bg-body border border-secondary text-secondary"
                    title="${names}">+${otherTotal} hors-scope (${other.length} classes)</span>`;
            }
        }

        let cameraHtml = '';
        if (summary.by_camera) {
            cameraHtml = Object.entries(summary.by_camera).map(([pos, info]) => `
                <div class="col-md-3 col-6 mb-2">
                    <div class="p-2 rounded" style="background:rgba(255,255,255,0.05)">
                        <div class="fw-bold small">${posLabels[pos] || pos}</div>
                        <div class="small text-secondary">${info.detections} détections</div>
                        <div class="small text-secondary">Proximité max: ${(info.max_proximity * 100).toFixed(0)}%</div>
                    </div>
                </div>
            `).join('');
        }

        let videoHtml = '';
        if (summary.annotated_videos) {
            videoHtml = Object.entries(summary.annotated_videos).map(([pos, path]) =>
                `<a href="/media/${path}" target="_blank" class="btn btn-sm btn-outline-warning me-1 mb-1">
                    <i class="fas fa-film me-1"></i>${posLabels[pos] || pos}
                </a>`
            ).join('');
        }

        const timeStr = summary.processing_time_seconds
            ? `${Math.round(summary.processing_time_seconds)}s`
            : '';

        const segmentsStr = summary.segments_detected
            ? `${summary.segments_detected} segment${summary.segments_detected > 1 ? 's' : ''}`
            : '';

        resultsContent.innerHTML = `
            <div class="row mb-2">
                <div class="col-md-3">
                    <div class="text-warning fw-bold">${summary.detections_total}</div>
                    <div class="small text-secondary">détections totales</div>
                </div>
                <div class="col-md-3">
                    <div class="text-warning fw-bold">${summary.cameras_processed}</div>
                    <div class="small text-secondary">caméras traitées</div>
                </div>
                <div class="col-md-3">
                    <div class="text-warning fw-bold">${(summary.max_proximity * 100).toFixed(0)}%</div>
                    <div class="small text-secondary">proximité max</div>
                </div>
                <div class="col-md-3">
                    <div class="text-warning fw-bold">${segmentsStr || '—'}</div>
                    <div class="small text-secondary">segments temporels</div>
                </div>
            </div>
            ${classHtml ? `<div class="mb-2"><strong class="small text-body-emphasis">Classes:</strong><br>${classHtml}</div>` : ''}
            ${cameraHtml ? `<div class="row">${cameraHtml}</div>` : ''}
            ${videoHtml ? `<div class="mt-2"><strong class="small text-body-emphasis">Vidéos annotées:</strong><br>${videoHtml}</div>` : ''}
            ${timeStr ? `<div class="mt-2 small text-secondary">Temps de traitement: ${timeStr}</div>` : ''}
        `;
        resultsPanel.style.display = '';

        // Load analytics (Phase 3)
        if (currentSessionId) {
            loadAnalytics(currentSessionId);
        }
    }

    function hideResults() {
        resultsPanel.style.display = 'none';
        // Destroy Chart.js instances
        if (proximityChart) { proximityChart.destroy(); proximityChart = null; }
        if (classChart) { classChart.destroy(); classChart = null; }
        const analyticsSection = document.getElementById('analyticsSection');
        if (analyticsSection) analyticsSection.style.display = 'none';
    }

    // =========================================================================
    // Detection Canvas Overlay
    // =========================================================================

    function clearCanvas(position) {
        const canvas = document.getElementById(`canvas-${position}`);
        if (!canvas) return;
        const ctx = canvas.getContext('2d');
        ctx.clearRect(0, 0, canvas.width, canvas.height);
    }

    function clearAllCanvases() {
        positions.forEach(pos => clearCanvas(pos));
        detectionData = {};
    }

    async function loadAllDetections(sessionId) {
        detectionData = {};
        proximityByTime = [];

        // Les quatre caméras sont demandées EN PARALLÈLE (elles l'étaient l'une après l'autre :
        // l'attente était la somme des quatre), puis rangées dans l'ordre de `positions`, comme avant.
        const loaded = await Promise.all(positions.map(async pos => {
            const cam = cameras[pos];
            if (!cam) return null;
            try {
                const resp = await fetch(
                    `${config.urls.getDetections}${sessionId}/cameras/${cam.id}/detections/?start=0&end=999999`
                );
                return { pos, cam, data: await resp.json() };
            } catch (e) {
                console.error(`Error loading detections for ${pos}:`, e);
                return null;
            }
        }));
        // Une autre session ouverte pendant le chargement : ses détections ne sont pas celles-ci
        if (sessionId !== currentSessionId) return;
        loaded.forEach(item => {
            if (!item) return;
            const { pos, cam, data } = item;
            detectionData[pos] = {
                fps: data.fps || cam.fps || 30,
                width: data.width || cam.width || 1920,
                height: data.height || cam.height || 1080,
                frames: data.frames || [],
            };
        });

        refreshOverlayFamilies();
        // Build proximity timeline from all cameras
        buildProximityTimeline();

        // Show timeline if we have data
        if (proximityByTime.length > 0) {
            renderProximityTimeline();
            proximityTimeline.style.display = '';
            updateStickyBarVisibility();
        }

        // Draw detections at current time
        const currentTime = parseFloat(syncSeekBar.value) || 0;
        updateDetectionOverlay(currentTime);
    }

    function updateDetectionOverlay(currentTime) {
        // Used for immediate overlay update on seek (paused state).
        // During playback, the rAF loop handles per-camera overlay with individual currentTime.
        positions.forEach(pos => {
            const data   = detectionData[pos];
            const camCfg = cameras[pos];
            if (!data || !data.frames.length) { clearCanvas(pos); drawAnonPreview(pos); return; }

            // (offset déjà appliqué dans syncSeek : currentTime est le temps de la caméra)
            drawOverlayAt(pos, data, currentTime);
        });
        // Ré-afficher l'overlay du test SAM3 s'il correspond à la frame courante
        // (drawDetections vient d'effacer le canvas front).
        if (lastSam3TestOverlay && Math.abs(currentTime - lastSam3TestOverlay.time) < 0.35) {
            drawSam3TestMarkings(lastSam3TestOverlay.res);
        }
    }

    // Overlay d'UNE caméra à l'instant t — point unique pour la lecture (rafLoop) et le seek.
    // Une exception de rendu EFFACE le canvas au lieu de le laisser sur la dernière image
    // réussie : le try/finally de la boucle (2026-07-20) la faisait survivre, mais l'overlay
    // restait FIGÉ pendant que la vidéo avançait (2026-09-28 : sam3Interpolated levait dès
    // qu'on sortait des fenêtres SAM3). Un seul avertissement par caméra, pas 60 par seconde.
    const _overlayErrorWarned = {};
    function drawOverlayAt(pos, data, t) {
        try {
            const frame = findClosestFrame(data.frames, t);
            if (frame && frame.detections && frame.detections.length > 0) {
                drawDetections(pos, withSam3Interp(data.frames, t, frame.detections), data.width, data.height);
            } else {
                clearCanvas(pos);
            }
            drawAnonPreview(pos);
        } catch (e) {
            clearCanvas(pos);
            if (!_overlayErrorWarned[pos]) {
                _overlayErrorWarned[pos] = true;
                console.warn(`[cam_analyzer] overlay ${pos} : erreur de rendu, canvas effacé :`, e);
            }
        }
    }

    // Premier indice dont le timestamp est ≥ t (frames triées par timestamp croissant).
    function firstFrameAtOrAfter(frames, t) {
        let lo = 0, hi = frames.length;
        while (lo < hi) {
            const mid = (lo + hi) >> 1;
            if (frames[mid].timestamp < t) lo = mid + 1; else hi = mid;
        }
        return lo;
    }

    function findClosestFrame(frames, time) {
        if (!frames.length) return null;

        // Binary search for closest timestamp
        let low = 0, high = frames.length - 1;
        while (low < high) {
            const mid = Math.floor((low + high) / 2);
            if (frames[mid].timestamp < time) low = mid + 1;
            else high = mid;
        }

        // Check neighbors for closest
        if (low > 0 && Math.abs(frames[low - 1].timestamp - time) < Math.abs(frames[low].timestamp - time)) {
            low--;
        }

        const closest = frames[low];

        // Reject frames outside the analysis zone: only frames are stored for
        // analyzed windows, so when playback is between/outside windows the
        // nearest analyzed frame can be seconds away — drawing it freezes a
        // stale, incoherent overlay on screen. Guard with a tolerance derived
        // from the LOCAL sampling interval (robust to frame subsampling): if
        // the requested time is farther than ~1.5× the neighbour spacing, we
        // are in a gap → no overlay here. Callers treat null as "clear canvas".
        let localGap = Infinity;
        if (low > 0)                 localGap = Math.min(localGap, closest.timestamp - frames[low - 1].timestamp);
        if (low < frames.length - 1) localGap = Math.min(localGap, frames[low + 1].timestamp - closest.timestamp);
        if (!isFinite(localGap)) localGap = 0;              // single-frame dataset
        const tol = Math.max(localGap * 1.5, 0.04);         // floor absorbs fps jitter
        if (Math.abs(closest.timestamp - time) > tol) return null;

        return closest;
    }

    // ── Interpolation des marquages SAM3 entre keyframes (⚑ sam3_interp) ─────────
    // SAM3 ne segmente qu'aux keyframes (sam3_fps du profil, ~1 frame/6) : sans ceci,
    // les marquages clignotent 1 frame sur 6. Post-traitement → on connaît la keyframe
    // SUIVANTE : morphing translation+échelle entre kf1 et kf2 (exact aux extrémités,
    // pas d'appariement de sommets requis), fondu (_alpha) quand un marquage n'a pas
    // de correspondant (entrée/sortie de champ). Zéro inférence supplémentaire.
    function _sam3Of(fr) { return (fr.detections || []).filter(d => d.type === 'sam3_marking'); }
    function _sam3BBox(d) {
        if (Array.isArray(d.bbox) && d.bbox.length >= 4) return d.bbox;
        const pts = d.polygon || [];
        if (!pts.length) return null;
        let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
        pts.forEach(pt => { x0 = Math.min(x0, pt[0]); y0 = Math.min(y0, pt[1]);
                            x1 = Math.max(x1, pt[0]); y1 = Math.max(y1, pt[1]); });
        return [x0, y0, x1, y1];
    }
    function sam3Interpolated(frames, t) {
        // keyframes SAM3 encadrantes (fenêtre de recherche ±1.2 s). Le parcours part de
        // t − 1,2 s par dichotomie : il partait de la 1re image, à CHAQUE rafraîchissement —
        // négligeable tant que seules les fenêtres étaient analysées, coûteux sur un parcours
        // analysé en entier (~100 000 images par caméra). Une keyframe plus ancienne serait
        // écartée plus bas de toute façon : le résultat est le même.
        let kf1 = null, kf2 = null;
        for (let i = firstFrameAtOrAfter(frames, t - 1.2); i < frames.length; i++) {
            const fr = frames[i];
            if (fr.timestamp > t + 1.2) break;
            if (fr.timestamp <= t + 0.02 && _sam3Of(fr).length) kf1 = fr;
            else if (fr.timestamp > t + 0.02 && !kf2 && _sam3Of(fr).length &&
                     fr.timestamp <= t + 1.2) { kf2 = fr; break; }
        }
        if (kf1 && t - kf1.timestamp > 1.2) kf1 = null;
        // Ni keyframe récente, ni keyframe à venir (hors des fenêtres SAM3) : pas de marquage à
        // interpoler. Ce test était AVANT l'éviction ci-dessus, d'où `kf2.timestamp` sur null.
        if (!kf1 && !kf2) return null;
        if (!kf1) {   // fondu d'entrée sur la keyframe à venir
            const a = Math.max(0, 1 - (kf2.timestamp - t) / 0.6);
            return a <= 0 ? [] : _sam3Of(kf2).map(d => ({ ...d, _alpha: a }));
        }
        const m1 = _sam3Of(kf1);
        if (!kf2) {   // fondu de sortie sur la dernière keyframe connue
            const a = Math.max(0, 1 - (t - kf1.timestamp) / 0.6);
            return a <= 0 ? [] : m1.map(d => ({ ...d, _alpha: a }));
        }
        const m2 = _sam3Of(kf2);
        const f = (t - kf1.timestamp) / (kf2.timestamp - kf1.timestamp);
        const used2 = new Set();
        const out = [];
        m1.forEach(d1 => {
            const b1 = _sam3BBox(d1);
            if (!b1) return;
            const c1 = [(b1[0] + b1[2]) / 2, (b1[1] + b1[3]) / 2];
            let best = null, bd = 1e9, bi = -1;
            m2.forEach((d2, i2) => {
                if (used2.has(i2) || (d2.label || '') !== (d1.label || '')) return;
                const b2 = _sam3BBox(d2);
                if (!b2) return;
                const dd = Math.hypot((b2[0] + b2[2]) / 2 - c1[0], (b2[1] + b2[3]) / 2 - c1[1]);
                if (dd < bd) { bd = dd; best = b2; bi = i2; }
            });
            const diag = Math.hypot(b1[2] - b1[0], b1[3] - b1[1]);
            if (!best || bd > Math.max(80, diag)) {
                // pas de correspondant : fondu de sortie progressif
                const a = Math.max(0, 1 - f / 0.8);
                if (a > 0) out.push({ ...d1, _alpha: a });
                return;
            }
            used2.add(bi);
            // Même OBJET ? SAM3 ne segmente pas toujours la même chose d'une keyframe à l'autre
            // (mesuré frame 7164 → 7170 : les 3 bandes gauches d'un passage piéton, puis UNE bande
            // du milieu) : morpher l'un vers l'autre faisait GLISSER le polygone sur la route.
            // L'approche agrandit un marquage à peu près UNIFORMÉMENT ; une autre segmentation
            // change son rapport largeur/hauteur. Forme incohérente → pas de morphing : on montre
            // la keyframe la plus proche, telle quelle (exacte, sans glissement).
            const rw = (best[2] - best[0]) / Math.max(1, b1[2] - b1[0]);
            const rh = (best[3] - best[1]) / Math.max(1, b1[3] - b1[1]);
            if (Math.abs(Math.log(rw / rh)) > Math.log(1.5) || rw < 0.4 || rw > 2.5 || rh < 0.4 || rh > 2.5) {
                out.push(f < 0.5 ? d1 : m2[bi]);
                return;
            }
            const c2 = [(best[0] + best[2]) / 2, (best[1] + best[3]) / 2];
            const cx = c1[0] + (c2[0] - c1[0]) * f, cy = c1[1] + (c2[1] - c1[1]) * f;
            const sx = 1 + ((best[2] - best[0]) / Math.max(1, b1[2] - b1[0]) - 1) * f;
            const sy = 1 + ((best[3] - best[1]) / Math.max(1, b1[3] - b1[1]) - 1) * f;
            const tr = pt => [cx + (pt[0] - c1[0]) * sx, cy + (pt[1] - c1[1]) * sy];
            const nd = { ...d1 };
            if (Array.isArray(d1.polygon) && d1.polygon.length) nd.polygon = d1.polygon.map(tr);
            if (Array.isArray(d1.bbox) && d1.bbox.length >= 4) {
                const p0 = tr([d1.bbox[0], d1.bbox[1]]), p1 = tr([d1.bbox[2], d1.bbox[3]]);
                nd.bbox = [p0[0], p0[1], p1[0], p1[1]];
            }
            out.push(nd);
        });
        // marquages présents seulement dans kf2 : fondu d'entrée
        m2.forEach((d2, i2) => {
            if (used2.has(i2)) return;
            const a = Math.max(0, (f - 0.2) / 0.8);
            if (a > 0) out.push({ ...d2, _alpha: a });
        });
        return out;
    }
    // Couleur d'un marquage SAM3 par label — overlay caméra ET vue de dessus : passage piéton
    // cyan, rangée de triangles (ralentisseur) orange, ligne d'arrêt / autre jaune.
    function sam3MarkingRgb(label) {
        const l = String(label || '');
        if (/shark/i.test(l)) return '255, 145, 0';
        if (/cross/i.test(l)) return '0, 229, 255';
        return '255, 213, 0';
    }
    function withSam3Interp(frames, t, dets) {
        if (camFeat.sam3_interp === false) return dets;
        const interp = sam3Interpolated(frames, t);
        if (interp === null) return dets;
        return dets.filter(d => d.type !== 'sam3_marking').concat(interp);
    }

    // Toile calée sur la vidéo affichée, et zone réelle de l'image dans la toile — partagé par
    // l'overlay des détections et l'aperçu du seuil de floutage (2026-10-26).
    function fitOverlay(canvas, video, srcWidth, srcHeight) {
        // Match canvas to displayed video element size — only resize if changed
        // (resizing resets the canvas context and forces a DOM re-layout)
        const rect = video.getBoundingClientRect();
        const needResize = Math.round(rect.width)  !== canvas.width ||
                           Math.round(rect.height) !== canvas.height;
        if (needResize) {
            canvas.width  = Math.round(rect.width);
            canvas.height = Math.round(rect.height);
        }

        // Compute actual video display area (object-fit:contain creates letterbox)
        const containerAR = canvas.width / canvas.height;
        const videoAR = srcWidth / srcHeight;
        let drawW, drawH, offsetX, offsetY;

        if (videoAR > containerAR) {
            // Video wider than container → horizontal fit, vertical letterbox
            drawW = canvas.width;
            drawH = canvas.width / videoAR;
            offsetX = 0;
            offsetY = (canvas.height - drawH) / 2;
        } else {
            // Video taller than container → vertical fit, horizontal letterbox
            drawH = canvas.height;
            drawW = canvas.height * videoAR;
            offsetX = (canvas.width - drawW) / 2;
            offsetY = 0;
        }
        return { drawW, drawH, offsetX, offsetY, scaleX: drawW / srcWidth, scaleY: drawH / srcHeight };
    }

    // ── Les COUCHES de surcouche (2026-12-19) ────────────────────────────────────
    // Déclarées au serveur (`common/utils/overlay_layers.py`, les nôtres dans
    // `cam_analyzer/surfaces.py`), au choix du compte, communes à toute surcouche de WAMA
    // (`WamaOverlayLayers`). Sans le module commun, tout se montre, comme avant. `what` : la
    // détection (ou sa classe) — sa FAMILLE d'objets peut s'écarter du choix de la couche
    // (2026-12-26, panneau « Affichage »). Un marquage SAM3 porte l'étiquette de SA consigne (libre au
    // profil) : c'est son type qui dit sa famille, pas ce nom.
    const MARKING_FAMILY = 'road_marking';   // `model_coverage.OBJECT_FAMILIES`
    function layerOn(key, what) {
        const L = window.WamaOverlayLayers;
        if (!L) return true;
        if (what && what.type === 'sam3_marking') return L.on(key, MARKING_FAMILY);
        const cls = what && typeof what === 'object' ? (what.stable_class || what.class_name) : what;
        return L.on(key, cls && L.familyOf ? L.familyOf(cls) : null);
    }

    // L'étiquette d'un marquage SAM3 : son nom et sa confiance, deux couches de sa famille.
    function markingLabel(det) {
        return [layerOn('labels', det) ? (det.label || 'marquage') : '',
                layerOn('confidence', det) ? `${Math.round((det.confidence || 0) * 100)}%` : '']
            .filter(Boolean).join(' ');
    }

    // La première ligne d'une étiquette : ce qui DÉSIGNE l'objet.
    function detectionLabel(det, inShuttleLane) {
        const parts = [];
        // stable_class = classe majoritaire du track (anti-flapping car↔truck).
        if (layerOn('labels', det)) parts.push(det.stable_class || det.class_name);
        if (layerOn('confidence', det) && typeof det.confidence === 'number')
            parts.push(`${(det.confidence * 100).toFixed(0)}%`);
        if (det.track_id != null && layerOn('track', det)) parts.push(`#${det.track_id}`);
        // ID GLOBAL 360° (hand-off inter-caméras) : #N est l'ID par-caméra (YOLO,
        // indépendant par vue — le même véhicule a un #N différent sur chaque vue,
        // c'est attendu). G·N est l'ID unifié : s'il est identique d'une vue à
        // l'autre, le hand-off 360° fonctionne. Audit 2026-07-16.
        if (det.global_track_id != null && layerOn('global_id', det)) parts.push(`G${det.global_track_id}`);
        if (det.global_track_id != null && stationaryGids.has(det.global_track_id) && layerOn('parked', det))
            parts.push('🅿');
        if (inShuttleLane && layerOn('shuttle_lane', det)) parts.push('🚌');
        return parts.filter(Boolean).join(' ');
    }

    // ⚑ track_speed_unified (2026-12-19) : la distance, la vitesse relative et le TTC d'un objet suivi
    // en 360° tirés de SA position monde — celle de la vue de dessus (`world_en` lissé, ou l'ancre d'un
    // garé) — et de sa vitesse lissée (`world_vel`), face à la silhouette de la navette dessinée sur la
    // carte (`updateEgoShape`) : une seule valeur, quelle que soit la caméra qui le voit. `obj` et
    // `objVel` en repère monde (est, nord ; m et m/s), `shuttle` = {e, n, heading (°), ve, vn}.
    // Vitesse positive = rapprochement, comme la mesure par caméra (`distance_speed`).
    const UNIFIED_MIN_APPROACH_MPS = 0.5;   // le seuil du TTC par caméra (`distance_speed._MIN_APPROACH_MPS`)
    function trackMeasures(obj, objVel, shuttle) {
        const h = shuttle.heading * Math.PI / 180, c = Math.cos(h), s = Math.sin(h);
        const dE = obj[0] - shuttle.e, dN = obj[1] - shuttle.n;
        const X = dE * c - dN * s, Y = dE * s + dN * c;                // repère navette : droite+, avant+
        const hw = EGO_WIDTH_M / 2, y0 = -0.3, y1 = EGO_LENGTH_M - 0.3;
        const px = Math.min(Math.max(X, -hw), hw), py = Math.min(Math.max(Y, y0), y1);
        const range = Math.hypot(X - px, Y - py);
        const out = { distance_m: range, relative_speed_kmh: null, ttc_s: null };
        if (!(range > 0) || !objVel) return out;
        const rE = objVel[0] - shuttle.ve, rN = objVel[1] - shuttle.vn;
        const approach = -((rE * c - rN * s) * (X - px) + (rE * s + rN * c) * (Y - py)) / range;
        out.relative_speed_kmh = approach * 3.6;
        if (approach > UNIFIED_MIN_APPROACH_MPS) out.ttc_s = range / approach;
        return out;
    }

    // La navette à l'instant `t`, en repère monde : position et cap de la carte (`findGpsAtTime`),
    // vitesse par différence sur une seconde de vidéo (le GPS compte `gpsTimeScale` s par seconde de
    // vidéo, l'unité de `world_vel`). Retenue pour l'instant demandé : une image la calcule une fois.
    let shuttleStateMemo = { t: null, state: null };
    function shuttleStateAt(t) {
        if (shuttleStateMemo.t === t) return shuttleStateMemo.state;
        const p = findGpsAtTime(t), a = findGpsAtTime(t - 0.5), b = findGpsAtTime(t + 0.5);
        let state = null;
        if (p && a && b && p.heading != null) {
            const [e, n] = latLonToWorld(p.lat, p.lon), [ea, na] = latLonToWorld(a.lat, a.lon);
            const [eb, nb] = latLonToWorld(b.lat, b.lon), dt = gpsTimeScale || 1;
            state = { e, n, heading: p.heading, ve: (eb - ea) / dt, vn: (nb - na) / dt };
        }
        shuttleStateMemo = { t, state };
        return state;
    }

    function unifiedMeasuresOf(det) {
        if (!camFeat || !camFeat.track_speed_unified) return null;
        const gid = det.global_track_id;
        const anchor = gid != null ? stationaryAnchors[gid] : null;
        // Même priorité que la vue de dessus : l'ancre d'un garé, sinon la position lissée.
        let obj = null, vel = null;
        if (anchor) { obj = latLonToWorld(anchor[0], anchor[1]); vel = [0, 0]; }
        else if (Array.isArray(det.world_en)) {
            obj = det.world_en;
            vel = Array.isArray(det.world_vel) ? det.world_vel : null;
        }
        const sh = obj && cachedGpsTrack.length ? shuttleStateAt(playheadT()) : null;
        return sh ? trackMeasures(obj, vel, sh) : null;
    }

    // Les valeurs MESURÉES d'une détection : unifiées par le tracking 360° sous ⚑ track_speed_unified,
    // sinon celles de sa caméra (`ds` : sa correction d'échelle, distScale ; le TTC est un rapport,
    // insensible à l'échelle).
    function measureValues(det, ds) {
        const u = unifiedMeasuresOf(det);
        if (u) return u;
        return { distance_m: typeof det.distance_m === 'number' ? det.distance_m * ds : null,
                 relative_speed_kmh: typeof det.relative_speed_kmh === 'number' ? det.relative_speed_kmh * ds : null,
                 ttc_s: typeof det.ttc_s === 'number' ? det.ttc_s : null };
    }

    // La seconde ligne : ce qu'on MESURE de l'objet.
    function detectionMeasures(det, ds) {
        const extras = [], m = measureValues(det, ds);
        if (m.distance_m != null && layerOn('distance', det)) extras.push(`${m.distance_m.toFixed(0)}m`);
        // « rel. » : vitesse RELATIVE (dérivée de distance) — une voiture garée
        // affiche la vitesse de la navette qui s'en approche, PAS sa vitesse propre.
        if (m.relative_speed_kmh != null && layerOn('rel_speed', det)) {
            const rspeed = m.relative_speed_kmh;
            extras.push(`${rspeed > 0 ? '↑' : '↓'}${Math.abs(rspeed).toFixed(0)}km/h rel.`);
        }
        if (m.ttc_s != null && layerOn('ttc', det)) extras.push(`TTC ${m.ttc_s.toFixed(1)}s`);
        return extras.join(' · ');
    }

    function drawDetections(position, detections, srcWidth, srcHeight) {
        const canvas = document.getElementById(`canvas-${position}`);
        const video = document.getElementById(`video-${position}`);
        if (!canvas || !video) return;

        const { drawW, drawH, offsetX, offsetY, scaleX, scaleY } = fitOverlay(canvas, video, srcWidth, srcHeight);
        const ctx = canvas.getContext('2d');
        ctx.clearRect(0, 0, canvas.width, canvas.height);

        // Gabarit de voie NORMALISÉ projeté sur la vidéo (pinhole sol→image) → permet de
        // CALIBRER la largeur de voie visuellement contre la route réelle. Distinct de la
        // segmentation yolopv2 (qu'on garde). Bords pleins + ligne centrale pointillée.
        if (position === 'front' && showLaneVideo) {
            const _focal = srcHeight / (2 * Math.tan(TOPDOWN_FOV_V_DEG * Math.PI / 360));
            const _cx = srcWidth / 2, _cy = srcHeight / 2, _half = laneWidthM / 2;
            [{ x: _half, c: '#e0e0e0', d: [] }, { x: -_half, c: '#ffd54f', d: [7, 7] },
             { x: -_half * 3, c: '#e0e0e0', d: [] }].forEach(ln => {
                ctx.beginPath(); ctx.strokeStyle = ln.c; ctx.lineWidth = 2; ctx.setLineDash(ln.d);
                let started = false;
                for (let Y = 3; Y <= 45; Y += 1) {
                    const px = _cx + _focal * ln.x / Y, py = _cy + _focal * laneCamHeightM / Y;
                    if (px < 0 || px > srcWidth || py > srcHeight) continue;
                    const cxp = offsetX + px * scaleX, cyp = offsetY + py * scaleY;
                    if (!started) { ctx.moveTo(cxp, cyp); started = true; } else ctx.lineTo(cxp, cyp);
                }
                ctx.stroke();
            });
            ctx.setLineDash([]);
        }

        // Persistance de l'aire roulable : si la frame courante a un road_mask, on
        // mémorise ; sinon on redessine le dernier connu (atténué, pointillés) → pas de
        // clignotement (l'aire change lentement ; road_mask parfois épars/disjoint SAM3).
        const _roadHere = (detections || []).filter(d =>
            d && d.type === 'road_mask' && Array.isArray(d.polygon) && d.polygon.length >= 3);
        const _lr = lastRoadMask[position];
        // Timing basé sur le VRAI élément vidéo (fiable), pas la variable de sync.
        const _vidEl = document.getElementById('video-' + position);
        const _now = _vidEl ? _vidEl.currentTime : 0;
        if (_roadHere.length) {
            lastRoadMask[position] = { polys: _roadHere, t: _now };
        } else if (_lr && Math.abs(_now - _lr.t) < 0.5 && layerOn('contours')) {
            // Persister sur un gap COURT (<0.5 s) → lisse les trous à l'intérieur des
            // fenêtres d'analyse (road_mask dense, gap 1-2 frames) sans dériver ; au-delà
            // (ex. entre 2 fenêtres) on n'affiche rien (pas de donnée = pas d'overlay faux).
            _lr.polys.forEach(d => {
                ctx.beginPath();
                d.polygon.forEach(([px, py], i) => {
                    const x = px * scaleX + offsetX, y = py * scaleY + offsetY;
                    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
                });
                ctx.closePath();
                ctx.fillStyle = 'rgba(255, 64, 192, 0.10)';
                ctx.fill();
                ctx.setLineDash([6, 4]);
                ctx.strokeStyle = 'rgba(255, 64, 192, 0.5)';
                ctx.lineWidth = 1.2;
                ctx.stroke();
                ctx.setLineDash([]);
            });
        }

        detections.forEach(det => {
            // Segmentation en POLYGONE : road_mask (aire roulable) ET marquages SAM3
            // (qui ont aussi un bbox, mais on préfère afficher la FORME segmentée que
            // SAM3 a produite plutôt qu'une boîte). Couleur : road=magenta,
            // passage=cyan, ligne d'arrêt/autre=jaune.
            const _hasPoly = Array.isArray(det.polygon) && det.polygon.length >= 3;
            const _isRoad = det.type === 'road_mask';
            const _isSam3 = det.type === 'sam3_marking';
            if (_hasPoly && (_isRoad || _isSam3 || !Array.isArray(det.bbox))) {
                let rgb = '255, 64, 192';   // road_mask = magenta
                if (_isSam3) rgb = sam3MarkingRgb(det.label || det.class_name);
                // _alpha : fondu d'interpolation SAM3 (entrée/sortie de champ)
                const _fa = (typeof det._alpha === 'number') ? det._alpha : 1;
                // La forme segmentée est la couche « Contours » (2026-12-26) : celle des marquages
                // suit leur famille, l'aire roulable le choix de la couche.
                if (layerOn('contours', det)) {
                    ctx.beginPath();
                    det.polygon.forEach(([px, py], i) => {
                        const x = px * scaleX + offsetX;
                        const y = py * scaleY + offsetY;
                        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
                    });
                    ctx.closePath();
                    ctx.fillStyle = `rgba(${rgb}, ${0.18 * _fa})`;
                    ctx.fill();
                    ctx.strokeStyle = `rgba(${rgb}, ${0.9 * _fa})`;
                    ctx.lineWidth = 1.5;
                    ctx.stroke();
                }
                // Étiquette du marquage SAM3 (au 1er sommet du polygone).
                const txt = _isSam3 ? markingLabel(det) : '';
                if (txt && det.polygon[0] && _fa > 0.5) {
                    const lx = det.polygon[0][0] * scaleX + offsetX;
                    const ly = det.polygon[0][1] * scaleY + offsetY;
                    ctx.font = '11px sans-serif';
                    const tw = ctx.measureText(txt).width + 6;
                    ctx.fillStyle = `rgba(${rgb}, 0.95)`;
                    ctx.fillRect(lx, ly - 14, tw, 14);
                    ctx.fillStyle = '#000';
                    ctx.fillText(txt, lx + 3, ly - 3);
                }
                return;
            }
            if (!Array.isArray(det.bbox) || det.bbox.length < 4) return;

            // Filtre overlay par classe (défaut = usagers de la route). Les
            // marquages SAM3 en sont exemptés (gérés séparément).
            if (overlayVisibleClasses && det.type !== 'sam3_marking' && det.class_name &&
                !overlayVisibleClasses.has(det.class_name.toLowerCase())) return;

            // Filtre overlay par CONFIANCE (à l'affichage, sans ré-analyse) — exempte
            // road_mask/sam3 (rendus en polygone plus haut, pas ici).
            if (overlayMinConf > 0 && det.type !== 'sam3_marking' && det.type !== 'road_mask'
                && typeof det.confidence === 'number' && det.confidence < overlayMinConf) return;
            if (hiddenAsArtifact(det, srcWidth, srcHeight)) return;   // reflets/artefacts

            const [x1, y1, x2, y2] = det.bbox;
            const sx = x1 * scaleX + offsetX;
            const sy = y1 * scaleY + offsetY;
            const sw = (x2 - x1) * scaleX;
            const sh = (y2 - y1) * scaleY;
            // Une tuile choisie dans les résultats : son véhicule garde tout son éclat et prend un
            // halo, les autres s'estompent (rien de choisi : tout comme avant).
            const _focus = det.type === 'sam3_marking' ? null : focusMatch(det, position);
            ctx.globalAlpha = _focus === false ? 0.3 : 1;

            // SAM3 markings (sam3_marking) get distinct cyan/yellow colours so
            // they're visually separable from YOLO vehicle bboxes.
            const isSam3 = det.type === 'sam3_marking';
            const inShuttleLane = det.in_shuttle_lane === true;
            const color = isSam3
                ? `rgb(${sam3MarkingRgb(det.label || det.class_name)})`
                : (classColors[det.class_name] || defaultColor);

            // Draw bbox — thicker + filled-glow for objects in the shuttle lane
            ctx.strokeStyle = color;
            ctx.lineWidth = inShuttleLane ? 3 : (isSam3 ? 1.5 : 2);
            if (isSam3) ctx.setLineDash([4, 3]);
            if (layerOn('boxes', det)) ctx.strokeRect(sx, sy, sw, sh);
            if (isSam3) ctx.setLineDash([]);

            // Phase 4 — show distance / speed / TTC in the label when present
            // Phase 2 — flag in_shuttle_lane with a 🚌 marker
            // stable_class = classe majoritaire du track (anti-flapping car↔truck).
            // Chaque partie de l'étiquette est une COUCHE de surcouche (2026-12-19,
            // `common/utils/overlay_layers.py`, déclarées dans `cam_analyzer/surfaces.py`) : au
            // choix du compte, comme sur toute surcouche de WAMA — rien ou tout.
            const label = detectionLabel(det, inShuttleLane);
            // Correction FOV V (audit 2026-07-16) : distances annotées avec un FOV V
            // supposé (90° latérales) vs réel (31°) → ×3,6 trop courtes sur les vues
            // latérales. Le TTC est un RATIO distance/vitesse → insensible à l'échelle.
            const _ds = (camGeo[position] && camGeo[position].distScale) || 1;
            const extrasLabel = detectionMeasures(det, _ds);

            if (label || extrasLabel) {
                ctx.font = '11px sans-serif';
                const textWidth = label ? ctx.measureText(label).width : 0;
                const xtraWidth = extrasLabel ? ctx.measureText(extrasLabel).width : 0;
                const labelHeight = label && extrasLabel ? 30 : 16;
                ctx.fillStyle = color;
                ctx.fillRect(sx, sy - labelHeight, Math.max(textWidth, xtraWidth) + 6, labelHeight);
                ctx.fillStyle = '#000';
                if (label) ctx.fillText(label, sx + 3, sy - (extrasLabel ? 18 : 4));
                if (extrasLabel) ctx.fillText(extrasLabel, sx + 3, sy - 4);
            }
            if (_focus) drawFocusRing(ctx, sx, sy, sw, sh);
            ctx.globalAlpha = 1;
        });
        ctx.globalAlpha = 1;
    }

    // =========================================================================
    // Proximity Timeline
    // =========================================================================

    function buildProximityTimeline() {
        proximityByTime = [];
        if (maxDuration <= 0) return;

        // Build proximity values in 0.5s bins
        const binSize = 0.5;
        const numBins = Math.ceil(maxDuration / binSize);

        for (let i = 0; i < numBins; i++) {
            proximityByTime.push({ time: i * binSize, proximity: 0 });
        }

        // Fill from all cameras
        positions.forEach(pos => {
            const data = detectionData[pos];
            if (!data || !data.frames.length) return;

            data.frames.forEach(frame => {
                const binIdx = Math.min(numBins - 1, Math.floor(frame.timestamp / binSize));
                if (!frame.detections) return;

                frame.detections.forEach(det => {
                    if (det.proximity > proximityByTime[binIdx].proximity) {
                        proximityByTime[binIdx].proximity = det.proximity;
                    }
                });
            });
        });
    }

    function renderProximityTimeline() {
        if (!proximityByTime.length) return;

        // Build gradient from proximity values
        const stops = proximityByTime.map((bin, i) => {
            const pct = (i / proximityByTime.length) * 100;
            const color = getProximityColor(bin.proximity);
            return `${color} ${pct}%`;
        });

        timelineBar.style.background = `linear-gradient(to right, ${stops.join(', ')})`;
        timelineBar.style.opacity = '1';
    }

    function getProximityColor(proximity) {
        if (proximity < 0.15) return '#198754';     // green - safe
        if (proximity < 0.30) return '#20c997';     // teal
        if (proximity < 0.45) return '#ffc107';     // yellow - caution
        if (proximity < 0.60) return '#fd7e14';     // orange - warning
        return '#dc3545';                            // red - critical
    }

    function updateTimelineCursor(currentTime) {
        // Mini-map + pass info should always follow the playback, even before
        // an analysis has produced the proximity timeline.
        updateMiniMapShuttle(currentTime);
        updatePassInfo(currentTime);

        if (!proximityTimeline || proximityTimeline.style.display === 'none') return;
        if (maxDuration <= 0) return;

        const pct = Math.min(100, (currentTime / maxDuration) * 100);
        timelineCursor.style.left = `${pct}%`;
    }

    // =========================================================================
    // Right-panel mini-map (Leaflet)
    // =========================================================================

    let miniMap = null;
    let miniMapPolyline = null;
    let miniMapShuttleMarker = null;
    let miniMapIntersectionLayers = [];
    let miniMapClickMarker = null;
    let miniMapPassHighlight = null;   // polyline showing the current pass in its colour
    let miniMapHighlightedPassIdx = -1; // last rendered pass — avoids 60Hz polyline rebuilds
    let cachedGpsTrack = [];           // [{ts, lat, lon}, ...] downsampled — trace CORRIGÉE (⚑)
    // Trace telle que servie, AVANT les corrections ⚑ : c'est elle qu'on ré-ingère quand une
    // bascule de trajectoire change — ré-ingérer `cachedGpsTrack` empilerait les corrections.
    let rawGpsTrack = [];
    let lastMiniMapWindows = [];
    // (`gps_latency` ne change pas la trace mais l'instant lu dessus : la carte doit rester fixe,
    // elle aussi, pour que l'avance de la navette se voie)
    const TRACK_FEATURES = new Set(['shuttle_filter', 'lane_map_recalage', 'ortho_correction',
                                    'antenna_lever', 'gps_latency']);

    // ── Vue de dessus (couche objets sur la carte, zoom sémantique) ─────────
    let miniMapObjectLayer = null;     // marqueurs objets (X,Y → lat/lon)
    let miniMapTrailLayer = null;      // traces récentes (opacité décroissante)
    let miniMapHeadingLine = null;     // flèche de cap navette
    let miniMapEgoRect = null;         // rectangle navette à l'échelle (zoom tactique)
    const topDownTrails = new Map();   // track_id -> [[lat,lon], ...] réc
    const topDownHeadings = new Map(); // tkey -> [cosN, sinE] cap lissé (EMA), maintenu à l'arrêt
    const topDownDist = new Map();     // tkey -> distance lissée (EMA) : réduit le jitter radial du pinhole
    const topDownLat = new Map();      // tkey -> latéral lissé (EMA) : réduit le jitter du centre bbox
    const topDownCls = new Map();      // tkey -> {classe: Σ confiance} : vote live anti-flapping car↔truck
    const topDownAxial = new Map();    // tkey -> [cos2θ, sin2θ] : EMA AXIALE du cap ratio-bbox (mod 180°)

    // Dimensions physiques par classe (m) : [longueur, largeur, hauteur]. Hauteurs
    // IDENTIQUES à CLASS_REAL_HEIGHT_M backend (cohérence du calcul d'étendue).
    const CLASS_DIMS_JS = { car: [4.5, 1.8, 1.5], truck: [8, 2.5, 3.0], bus: [10, 2.8, 3.2],
                            motorcycle: [2, 0.8, 1.4], bicycle: [1.8, 0.6, 1.4] };

    // ── Cap par RATIO de bbox (étendue apparente) ────────────────────────────────────
    // Un véhicule vu de FACE expose sa largeur W, de PROFIL sa longueur L : l'étendue
    // horizontale apparente vaut E = L·|sinθ| + W·|cosθ| (θ = angle cap↔ligne de visée).
    // Comme la distance provient de la HAUTEUR bbox, E se déduit du seul ratio pixels :
    // E = H_classe · (f_y/f_x) · (largeur_px/hauteur_px) — indépendant de la distance.
    // On inverse pour |θ| (2 racines possibles quand E ≥ L : branche montante/descendante
    // de f(θ), départagées par la continuité temporelle). Retourne les 2 caps candidats
    // MONDE mod 180° (le gabarit est un rectangle : le sens n'importe pas), ou null si
    // le signal est inexploitable (bbox coupée/minuscule, classe sans dims, conf faible).
    function ratioHeadingCandidates(det, cls, camPos, iw, ih, losWorldDeg) {
        const dims = CLASS_DIMS_JS[(cls || '').toLowerCase()];
        const bb = det.bbox;
        if (!dims || !Array.isArray(bb) || bb.length < 4) return null;
        if ((det.confidence || 0) < 0.4) return null;
        const bw = bb[2] - bb[0], bh = bb[3] - bb[1];
        if (bh < 12 || bw < 4) return null;                     // trop petit → ratio bruité
        if (bb[0] <= 8 || bb[2] >= iw - 8) return null;         // coupé au bord → étendue fausse
        const [L, W, H] = dims;
        // champs EFFECTIFS (camGeo : ⚑ measured_camera_fov compris), pas les valeurs brutes
        const _g = camGeo[camPos] || {};
        const fovH = _g.fovH || camFovH[camPos] || 60, fovV = _g.fovV || camFovV[camPos] || 61;
        const fy = ih / (2 * Math.tan(fovV * Math.PI / 360));
        const fx = iw / (2 * Math.tan(fovH * Math.PI / 360));
        let E = H * (fy / fx) * (bw / bh);
        const diag = Math.hypot(L, W);
        if (E < W) E = W; if (E > diag) E = diag;               // clamp au domaine physique
        // L·s + W·√(1−s²) = E  →  s = [LE ± W·√(L²+W²−E²)] / (L²+W²)
        const disc = Math.max(0, L * L + W * W - E * E);
        const sqd = Math.sqrt(disc);
        const norm = (a) => ((a % 180) + 180) % 180;
        const cands = [];
        [+1, -1].forEach(sg => {
            const s = (L * E + sg * W * sqd) / (L * L + W * W);
            if (s >= -1e-9 && s <= 1 + 1e-9) {
                const th = Math.asin(Math.min(1, Math.max(0, s))) * 180 / Math.PI;
                cands.push(norm(losWorldDeg + th), norm(losWorldDeg - th));
            }
        });
        return cands.length ? cands : null;
    }

    // ── Panneau ⚑ Modes : le panneau COMMUN des bascules (`WamaFeatureFlags`, 2026-12-19) ───
    // Rendu du catalogue serveur (utils/features.py : libellé, description, portée, FAMILLE —
    // zéro HTML par bascule), rangé par famille de levier avec sa bascule maîtresse dérivée.
    // Ici seulement ce que la page refait au geste, et la route qui garde le choix.
    // La portée hybride, dans CETTE page : ce que la page recompose tout de suite.
    const FEAT_SCOPE_HINTS = {
        hybrid: ' — ◐ immédiat sur la navette et les objets non suivis ; objets suivis au prochain « Tracking 360° ».',
    };
    function featChanged(changes) {
        const keys = Object.keys(changes);
        keys.forEach((k) => { camFeat[k] = changes[k]; });
        rebuildCamGeo();
        topDownTrails.clear(); topDownHeadings.clear(); topDownDist.clear(); topDownLat.clear(); topDownCls.clear(); topDownAxial.clear();
        // Une bascule de TRAJECTOIRE change la trace elle-même : la ré-ingérer (sinon
        // la carte montrait l'ancienne jusqu'au rechargement de la page).
        if (keys.some(k => TRACK_FEATURES.has(k))) {
            renderMiniMap(rawGpsTrack, lastMiniMapWindows, { keepView: true });
            // Carte FIXE sur cette image : avec le suivi 🎯, le recentrage sur la navette
            // corrigée masquait le saut (c'est le fond qui bougeait, pas la navette).
            skipFollowPanOnce = true;
        }
        const _t = playheadT();
        topDownLastRender = -999;
        zoneLayerList().filter(z => keys.includes(z.feature))
            .forEach((z) => { z.reset(); z.update(findGpsAtTime(_t)); });
        updateMiniMapShuttle(_t);
        updateDetectionOverlay(_t);
    }
    function renderFeatPanel(catalog) {
        const panel = document.getElementById('featModesPanel');
        if (!panel || !window.WamaFeatureFlags) return;
        window.WamaFeatureFlags.panel(panel, catalog || [], {
            storageKey: 'cam_analyzer_feat_families_open',
            scopeHints: FEAT_SCOPE_HINTS,
            onChange: featChanged,
            save: (changes) => fetch(`${config.urls.deleteSession}${currentSessionId}/features/`, {
                method: 'POST',
                headers: { 'X-CSRFToken': config.csrfToken, 'Content-Type': 'application/json' },
                body: JSON.stringify({ features: changes }),
            }),
        });
    }

    let topDownLastTime = -999;        // détection de saut (reset traces)
    let topDownLastRender = -999;      // throttle ~10 Hz
    let topDownAutoFollow = true;      // recentrage auto en lecture (zoom tactique)
    let skipFollowPanOnce = false;     // une bascule ⚑ de trajectoire : la vue ne suit pas CETTE image
    const TOPDOWN_ZOOM_MIN = 17;       // seuil d'apparition des objets
    const TRAIL_LEN = 25;              // longueur de trace (frames)
    const EGO_LENGTH_M = 4.75, EGO_WIDTH_M = 2.11;   // Navya Autonom (défaut)

    // Fonds IGN d'une carte Leaflet : orthophoto (`preferOrtho`) ou Plan IGN v2, même fournisseur
    // (Géoplateforme, sans clé). Si l'ortho échoue à répétition (tuiles en erreur, aucune reçue),
    // on bascule SEUL sur le plan et on le dit une fois en console ; `onFallback` est prévenu.
    // Rend { show(ortho) } pour le bouton de bascule.
    function addIgnBase(map, preferOrtho, onFallback) {
        const wmts = (layer, fmt) => L.tileLayer(
            'https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0'
            + `&LAYER=${layer}&STYLE=normal&TILEMATRIXSET=PM&FORMAT=${fmt}`
            + '&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}', {
            attribution: '&copy; <a href="https://www.ign.fr/">IGN</a>',
            maxNativeZoom: 19,   // z20 non servi partout (404 → fond vide) ; au-delà, tuiles z19 étirées
            maxZoom: 24,
        });
        const ortho = wmts('ORTHOIMAGERY.ORTHOPHOTOS', 'image/jpeg');
        const plan = wmts('GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2', 'image/png');
        let errors = 0, loaded = 0, fellBack = false;
        ortho.on('tileload', () => { loaded += 1; });
        ortho.on('tileerror', () => {
            errors += 1;
            if (fellBack || errors < 6 || errors <= 2 * loaded || !map.hasLayer(ortho)) return;
            fellBack = true;
            map.removeLayer(ortho); plan.addTo(map);
            console.warn('[carte] orthophoto IGN indisponible — repli sur le Plan IGN');
            if (onFallback) onFallback();
        });
        const show = (wantOrtho) => {
            const on = wantOrtho ? ortho : plan, off = wantOrtho ? plan : ortho;
            if (map.hasLayer(off)) map.removeLayer(off);
            if (!map.hasLayer(on)) on.addTo(map);
            if (wantOrtho) { errors = 0; loaded = 0; fellBack = false; }
        };
        show(preferOrtho);
        return { show };
    }

    function initMiniMap() {
        const container = document.getElementById('camAnalyzerMiniMap');
        if (!container || miniMap) return;
        if (typeof L === 'undefined') {
            console.warn('Leaflet not loaded');
            return;
        }

        // rotate:true = plugin leaflet-rotate (vendorisé) — mode « cap navette en haut »
        // (bouton 🧭, comme un GPS) en plus du nord en haut classique.
        miniMap = L.map(container, { zoomControl: true, attributionControl: false, maxZoom: 24,
                                     rotate: true, rotateControl: false })
                   .setView([46.5, 2.3], 6);
        // Fonds IGN (Géoplateforme) : ORTHOPHOTO par défaut — la seule vérité métrique des voies
        // (discussion 2026-07-20) — et PLAN IGN en secours automatique si l'ortho ne se charge pas.
        // Le fond sombre CARTO a été RETIRÉ le 2026-09-29 : il ne sert plus que l'image « API KEY
        // REQUIRED », à tous les zooms (mesuré : 2 513 octets identiques à z15 et z19).
        // Bouton 🛰 = ortho ↔ plan, persisté.
        let _orthoOn = localStorage.getItem('cam_analyzer_td_ortho') !== '0';
        const _base = addIgnBase(miniMap, _orthoOn, () => { _orthoOn = false; _paintBaseBtn(); });
        let _baseBtn = null;
        const _paintBaseBtn = () => {
            if (!_baseBtn) return;
            _baseBtn.style.outline = _orthoOn ? '2px solid #ffb300' : 'none';
            _baseBtn.title = _orthoOn ? 'Fond : orthophoto IGN (clic → Plan IGN)'
                                      : 'Fond : Plan IGN (clic → orthophoto IGN)';
        };
        const _BaseSwitch = L.Control.extend({
            options: { position: 'topleft' },
            onAdd: () => {
                const b = L.DomUtil.create('a', 'leaflet-bar');
                b.href = '#'; b.textContent = '🛰';
                b.style.cssText = 'width:26px;height:26px;line-height:26px;text-align:center;'
                    + 'background:#222;display:block;font-size:14px;';
                _baseBtn = b; _paintBaseBtn();
                L.DomEvent.on(b, 'click', (ev) => {
                    L.DomEvent.stop(ev);
                    _orthoOn = !_orthoOn;
                    localStorage.setItem('cam_analyzer_td_ortho', _orthoOn ? '1' : '0');
                    _base.show(_orthoOn);
                    _paintBaseBtn();
                });
                return b;
            },
        });
        miniMap.addControl(new _BaseSwitch());
        let headingUpMode = localStorage.getItem('cam_analyzer_td_headup') === '1';
        const _HeadSwitch = L.Control.extend({
            options: { position: 'topleft' },
            onAdd: () => {
                const b = L.DomUtil.create('a', 'leaflet-bar');
                b.href = '#'; b.textContent = '🧭';
                b.title = "Orientation : cap navette en haut (mode GPS) / nord en haut";
                b.style.cssText = 'width:26px;height:26px;line-height:26px;text-align:center;'
                    + 'background:#222;display:block;font-size:14px;'
                    + (headingUpMode ? 'outline:2px solid #ffb300;' : '');
                L.DomEvent.on(b, 'click', (ev) => {
                    L.DomEvent.stop(ev);
                    headingUpMode = !headingUpMode;
                    localStorage.setItem('cam_analyzer_td_headup', headingUpMode ? '1' : '0');
                    b.style.outline = headingUpMode ? '2px solid #ffb300' : 'none';
                    if (!headingUpMode && miniMap.setBearing) miniMap.setBearing(0);
                });
                return b;
            },
        });
        miniMap.addControl(new _HeadSwitch());
        window._tdHeadingUp = () => headingUpMode;   // lu par la boucle de mise à jour

        // Barre d'échelle (mètres) — pour estimer les distances (ex. l'offset GPS/vidéo).
        L.control.scale({ metric: true, imperial: false, position: 'bottomright' }).addTo(miniMap);

        // Indicateur de niveau de zoom : dit si on a atteint le seuil de la vue de
        // dessus (≥ TOPDOWN_ZOOM_MIN). Répond à « le zoom atteint-il jamais 17 ? ».
        const zoomInfo = L.control({ position: 'bottomleft' });
        zoomInfo.onAdd = function () {
            const div = L.DomUtil.create('div', '');
            div.style.cssText = 'background:rgba(20,22,28,.85);color:#ddd;padding:2px 7px;'
                + 'border-radius:4px;font-size:.72rem;font-family:monospace;';
            const upd = () => {
                const z = miniMap.getZoom();
                const on = z >= TOPDOWN_ZOOM_MIN;
                div.innerHTML = 'zoom ' + z + (on ? ' · vue de dessus ✓' : ' (≥' + TOPDOWN_ZOOM_MIN + ' pour la vue de dessus)');
                div.style.color = on ? '#00e5ff' : '#ddd';
            };
            upd();
            miniMap.on('zoomend', upd);
            return div;
        };
        zoomInfo.addTo(miniMap);

        miniMap.on('click', (e) => handleMiniMapClick(e.latlng.lat, e.latlng.lng));
        // Semantic zoom : re-render la vue de dessus quand on zoome/dézoome, sinon la
        // couche objets (qui n'apparaît qu'au zoom ≥ TOPDOWN_ZOOM_MIN) ne se met à jour
        // qu'au prochain seek/lecture — l'utilisateur zoome et « rien ne se passe ».
        miniMap.on('zoomend', () => {
            try { localStorage.setItem('cam_analyzer_minimap_zoom', String(miniMap.getZoom())); } catch (e) { /* noop */ }
            { topDownLastRender = -999; updateMiniMapShuttle(playheadT()); }
        });
        // Zoom sauvegardé (capturé une fois, appliqué après le fitBounds initial).
        try {
            const _z = parseFloat(localStorage.getItem('cam_analyzer_minimap_zoom'));
            if (!isNaN(_z)) _savedMinimapZoom = _z;
        } catch (e) { /* noop */ }
    }

    // ⚑ shuttle_filter — remplace lat/lon/heading BRUTS de la trace par les valeurs FILTRÉES
    // (Kalman+RTS calculé côté serveur par `compute_shuttle_filter`, servi dans
    // `results_summary.shuttle_filter.track`), appariées par timestamp. Gardé par la bascule :
    // OFF ⇒ trace brute même si un calcul traîne en base — sinon l'A/B mentirait. Appliqué
    // AVANT la correction ortho (qui décale une trace, quelle qu'elle soit), au MÊME point
    // d'ingestion unique : trace, pose ego, projections et repli ③ en héritent sans autre code.
    // Miroir exact de `ego_pose.effective_gps_track` (serveur) : toute divergence rendrait un
    // affichage qui ne montre pas ce que le tracking a calculé.
    function _applyShuttleFilter(track) {
        const on = camFeat && camFeat['shuttle_filter'];
        const rows = shuttleFilter && shuttleFilter.track;
        if (!on || !rows || !rows.length) return track;
        const byTs = new Map();
        rows.forEach(r => { if (r.ts != null && r.lat_f != null) byTs.set(Math.round(r.ts * 1e4), r); });
        return track.map(p => {
            const f = (p.ts == null) ? null : byTs.get(Math.round(p.ts * 1e4));
            if (!f) return p;
            return Object.assign({}, p, {
                lat: f.lat_f, lon: f.lon_f,
                heading: (f.heading_f != null) ? f.heading_f : p.heading,
                heading_held: !!f.heading_f_held,
                lat_raw: p.lat, lon_raw: p.lon, heading_raw: p.heading,
            });
        });
    }

    // ⚑ lane_map_recalage — correction latérale + cap par la voie vue et l'axe IGN, calculée côté
    // serveur (`utils.lane_map_recalage`) et servie en `results_summary.lane_map_recalage.track`
    // ({ts, de_m, dn_m, dh_deg}). Une TRANSLATION + un décalage de cap, appariés par ts. Gardée
    // par la bascule (OFF ⇒ rien, même si un calcul traîne). Miroir EXACT de
    // `ego_pose.apply_lane_map_correction` : appliquée APRÈS le filtre navette, AVANT l'ortho.
    function _applyLaneMapRecalage(track) {
        const on = camFeat && camFeat['lane_map_recalage'];
        const rows = laneMapRecalage && laneMapRecalage.track;
        if (!on || !rows || !rows.length) return track;
        const byTs = new Map();
        rows.forEach(r => { if (r.ts != null) byTs.set(Math.round(r.ts * 1e4), r); });
        const M_LAT = 111320;
        return track.map(p => {
            const c = (p.ts == null) ? null : byTs.get(Math.round(p.ts * 1e4));
            if (!c || !(c.de_m || c.dn_m || c.dh_deg)) return p;
            const mLon = M_LAT * Math.max(Math.cos(p.lat * Math.PI / 180), 1e-6);
            return Object.assign({}, p, {
                lat: p.lat + (c.dn_m || 0) / M_LAT,
                lon: p.lon + (c.de_m || 0) / mLon,
                heading: (p.heading != null) ? (((p.heading + (c.dh_deg || 0)) % 360) + 360) % 360 : p.heading,
                lat_prelane: p.lat, lon_prelane: p.lon, heading_prelane: p.heading,
            });
        });
    }

    // ⚑ ortho_correction — offset (est, nord) au temps ts, interpolé entre ancres et pondéré
    // par la fiabilité (nombre d'appariements). Port fidèle de `offset_at()`
    // (wama_data/functions/driving/trajectory_offset.py) : PAS d'extrapolation hors bornes,
    // on maintient la valeur extrême. Toute divergence entre les deux implémentations
    // produirait un affichage qui ment sur la correction réellement calculée.
    function _orthoOffsetAt(anchors, ts) {
        if (!anchors || !anchors.length) return [0, 0];
        // Ancres À PORTÉE (`reach_s`, mesure par passage, 2026-10-01) : poids 1 en leur instant,
        // extinction linéaire à ±reach_s, mélange au prorata poids × fiabilité, atténuation par le
        // plus fort poids — loin de toute ancre, aucune correction. Miroir de `offset_at`.
        if (anchors.every(a => a.reach_s)) {
            let ne = 0, nn = 0, tot = 0, fade = 0;
            for (const a of anchors) {
                const w = Math.max(0, 1 - Math.abs(ts - a.ts) / a.reach_s);
                if (w <= 0) continue;
                const k = w * Math.max(a.n || 0, 1);
                ne += k * a.de_m; nn += k * a.dn_m; tot += k;
                fade = Math.max(fade, w);
            }
            return tot > 0 ? [fade * ne / tot, fade * nn / tot] : [0, 0];
        }
        if (anchors.length === 1 || ts <= anchors[0].ts) return [anchors[0].de_m, anchors[0].dn_m];
        const last = anchors[anchors.length - 1];
        if (ts >= last.ts) return [last.de_m, last.dn_m];
        for (let i = 0; i < anchors.length - 1; i++) {
            const a = anchors[i], b = anchors[i + 1];
            if (a.ts <= ts && ts <= b.ts) {
                const span = b.ts - a.ts;
                if (span <= 0) return [a.de_m, a.dn_m];
                const u = (ts - a.ts) / span;
                const wa = (a.n || 0) * (1 - u), wb = (b.n || 0) * u, tot = wa + wb;
                if (tot <= 0) return [a.de_m * (1 - u) + b.de_m * u, a.dn_m * (1 - u) + b.dn_m * u];
                return [(a.de_m * wa + b.de_m * wb) / tot, (a.dn_m * wa + b.dn_m * wb) / tot];
            }
        }
        return [0, 0];
    }

    // Applique la correction à la trace AFFICHÉE. Gardée par la bascule ⚑ : si elle est
    // repassée OFF, on doit revoir la trace BRUTE même si `ortho_correction` traîne encore
    // dans results_summary — sinon l'A/B mentirait.
    function _applyOrthoCorrection(track) {
        const on = camFeat && camFeat['ortho_correction'];
        const anchors = orthoCorrection && orthoCorrection.anchors;
        if (!on || !anchors || !anchors.length) return track;
        const M_LAT = 111320;
        return track.map(p => {
            if (p.ts === undefined || p.ts === null) return p;
            const [de, dn] = _orthoOffsetAt(anchors, p.ts);
            if (!de && !dn) return p;
            const mLon = M_LAT * Math.max(Math.cos(p.lat * Math.PI / 180), 1e-6);
            return Object.assign({}, p, {
                lat: p.lat + dn / M_LAT,        // + offset (dérivation du signe : cf. module Python)
                lon: p.lon + de / mLon,
                lat_raw: p.lat, lon_raw: p.lon,
                corr_de_m: de, corr_dn_m: dn,
            });
        });
    }

    function renderMiniMap(gpsTrack, intersectionWindows, opts) {
        initMiniMap();
        if (!miniMap) return;
        addMapControls();   // boutons Calibrer/Suivi sur la carte (pas sur le viewport)

        // Point d'ingestion UNIQUE de la trace : corriger ici propage à tout l'aval
        // (trace, pose ego, projections caméra) sans toucher aux consommateurs.
        // Ordre : filtre navette (⚑ shuttle_filter), recalage voie + carte (⚑ lane_map_recalage),
        // PUIS correction ortho (⚑ ortho_correction) — le même que `ego_pose.effective_gps_track`.
        // On corrige toujours la trace SERVIE (`rawGpsTrack`) : un appelant qui repasse la trace
        // déjà corrigée ne doit pas voir les corrections s'empiler.
        if (gpsTrack !== cachedGpsTrack) {
            const fresh = Array.isArray(gpsTrack) ? gpsTrack : [];
            if (fresh !== rawGpsTrack) {           // autre session / autre trace : zones à recharger
                zoneLayerList().forEach(z => z.reset());
            }
            rawGpsTrack = fresh;
        }
        lastMiniMapWindows = intersectionWindows || [];
        cachedGpsTrack = _applyOrthoCorrection(_applyLaneMapRecalage(_applyShuttleFilter(
            rawGpsTrack.filter(p => p.lat && p.lon))));

        // Clear previous layers
        if (miniMapPolyline) { miniMap.removeLayer(miniMapPolyline); miniMapPolyline = null; }
        miniMapIntersectionLayers.forEach(l => miniMap.removeLayer(l));
        miniMapIntersectionLayers = [];
        if (miniMapShuttleMarker) { miniMap.removeLayer(miniMapShuttleMarker); miniMapShuttleMarker = null; }
        if (miniMapClickMarker) { miniMap.removeLayer(miniMapClickMarker); miniMapClickMarker = null; }
        if (miniMapPassHighlight) { miniMap.removeLayer(miniMapPassHighlight); miniMapPassHighlight = null; }
        miniMapHighlightedPassIdx = -1;

        // Draw the shuttle trajectory polyline
        if (cachedGpsTrack.length >= 2) {
            const latlngs = cachedGpsTrack.map(p => { const c = antennaCorrect(p); return [c.lat, c.lon]; });
            miniMapPolyline = L.polyline(latlngs, {
                color: '#0dcaf0', weight: 3, opacity: 0.8,
            }).addTo(miniMap);
        }

        // Draw intersection centers (deduplicated by name) with their radius circles
        const seen = new Set();
        (intersectionWindows || []).forEach(w => {
            if (seen.has(w.name)) return;
            seen.add(w.name);
            if (w.lat == null || w.lon == null) return;

            const circle = L.circle([w.lat, w.lon], {
                radius: w.radius_m || 100,
                color: '#ffc107', weight: 2, fillColor: '#ffc107', fillOpacity: 0.12,
            }).addTo(miniMap);
            const center = L.circleMarker([w.lat, w.lon], {
                radius: 5, color: '#ffc107', weight: 2, fillColor: '#ffc107', fillOpacity: 1,
            }).addTo(miniMap)
              .bindTooltip(w.name, { permanent: false, direction: 'top' });
            miniMapIntersectionLayers.push(circle, center);
        });

        // Marqueur initial = position ANTENNE (GPS brut, coin arrière droit) ; il sera
        // recalé à chaque frame par antennaPoint(findGpsAtTime).
        if (cachedGpsTrack.length > 0) {
            miniMapShuttleMarker = L.circleMarker([cachedGpsTrack[0].lat, cachedGpsTrack[0].lon], {
                radius: 7, color: '#fff', weight: 2, fillColor: '#dc3545', fillOpacity: 1,
            }).addTo(miniMap);
        }

        // Fit map to data — sauf quand on ne fait que redessiner la trace (bascule ⚑) : la vue
        // de l'utilisateur ne doit pas sauter.
        if (opts && opts.keepView) {
            /* vue conservée */
        } else if (miniMapPolyline) {
            miniMap.fitBounds(miniMapPolyline.getBounds(), { padding: [12, 12] });
        } else if (miniMapIntersectionLayers.length > 0) {
            const grp = L.featureGroup(miniMapIntersectionLayers);
            miniMap.fitBounds(grp.getBounds(), { padding: [12, 12] });
        }
        // Restaurer le niveau de zoom sauvegardé (une seule fois, après le fitBounds).
        if (_savedMinimapZoom != null && !_zoomRestored) {
            _zoomRestored = true;
            try { miniMap.setZoom(_savedMinimapZoom); } catch (e) { /* noop */ }
        }

        // Force redraw (Leaflet sometimes mis-sizes when its container was hidden)
        setTimeout(() => miniMap && miniMap.invalidateSize(), 50);
    }

    // Find the GPS point whose timestamp is closest to a given time
    function antennaCorrect(pt) {
        // Point GPS (antenne) → centre arrière véhicule : retranche le levier tourné par le cap.
        const ax = camAntenna[0], ay = camAntenna[1];
        if ((!ax && !ay) || pt.heading == null) return pt;
        const hr = pt.heading * Math.PI / 180;
        const de = ay * Math.sin(hr) + ax * Math.cos(hr);   // m vers l'est
        const dn = ay * Math.cos(hr) - ax * Math.sin(hr);   // m vers le nord
        return { ...pt, lat: pt.lat - dn / 111320.0,
                 lon: pt.lon - de / (111320.0 * Math.cos(pt.lat * Math.PI / 180)) };
    }

    function isGiantReflection(det, iw, ih) {
        // Reflet « fantôme géant » (vitrage) : bbox couvrant une grande part de l'image
        // AVEC confiance basse — un vrai véhicule aussi gros serait détecté avec une
        // forte confiance. Complète le filtre cinématique (bbox fixe) pour les reflets
        // fragmentés qui bougent trop pour être « statiques en image ».
        if (det.type === 'sam3_marking' || det.type === 'road_mask') return false;
        if (typeof det.confidence !== 'number') return false;
        const b = det.bbox;
        if (!Array.isArray(b) || b.length < 4 || !iw || !ih) return false;
        const frac = ((b[2] - b[0]) * (b[3] - b[1])) / (iw * ih);
        // > 90 % de l'image : aucune géométrie exploitable, quelle que soit la confiance
        // (miroir de `artifact_filter.is_giant_reflection`, 2026-09-29)
        if (frac > 0.9) return true;
        return det.confidence < 0.55 && frac > 0.5;   // > 50 % + conf < 0.55 → reflet quasi certain
    }

    function isWeakLargeBox(det, iw, ih) {
        // Grande boîte FAIBLE (> 25 % de l'image, confiance < 0,35) — miroir de
        // `artifact_filter.is_weak_large_box` (2026-12-26). Seule, elle ne masque rien : `hiddenAsArtifact`.
        if (det.type === 'sam3_marking' || det.type === 'road_mask') return false;
        if (typeof det.confidence !== 'number') return false;
        const b = det.bbox;
        if (!Array.isArray(b) || b.length < 4 || !iw || !ih) return false;
        const frac = ((b[2] - b[0]) * (b[3] - b[1])) / (iw * ih);
        return det.confidence < 0.35 && frac > 0.25;
    }

    function hiddenAsArtifact(det, iw, ih) {
        // Ce que ⚑ artifact_filter masque, à l'overlay vidéo comme en vue de dessus : les reflets marqués
        // par le tracking, les fantômes géants, et sous ⚑ weak_large_boxes les grandes boîtes faibles SANS
        // piste — jamais celles qu'une piste porte : de vrais véhicules proches coupés par le bord en font
        // partie (18 sur 89 mesurés le 2026-12-26, contre 1 douteuse sur 111 sans piste).
        if (camFeat.artifact_filter === false) return false;
        if (det.artifact || isGiantReflection(det, iw, ih)) return true;
        return !!camFeat.weak_large_boxes && det.track_id == null && det.source !== 'segmentation'
            && !det.predicted && isWeakLargeBox(det, iw, ih);
    }

    function antennaPoint(pc) {
        // Inverse de antennaCorrect : centre véhicule → position réelle de l'ANTENNE
        // (coin arrière droit). Le marqueur rouge représente l'antenne GPS physique,
        // pas le centre — d'où sa position à l'arrière-droit et non arrière-centre.
        const ax = camAntenna[0], ay = camAntenna[1];
        if ((!ax && !ay) || pc.heading == null) return pc;
        const hr = pc.heading * Math.PI / 180;
        const de = ay * Math.sin(hr) + ax * Math.cos(hr);
        const dn = ay * Math.cos(hr) - ax * Math.sin(hr);
        return { ...pc, lat: pc.lat + dn / 111320.0,
                 lon: pc.lon + de / (111320.0 * Math.cos(pc.lat * Math.PI / 180)) };
    }

    // Offset EFFECTIF de la synchro vidéo → GPS : celui de la session PLUS la latence du GPS sous
    // ⚑ gps_latency (une position reçue en t décrit la navette en t − latence). Miroir de
    // `prediction_adapter.gps_time_mapping` : mêmes conditions (bascule ON, mesure applicable).
    function gpsOffset() {
        const lat = (camFeat && camFeat['gps_latency'] && gpsLatency && gpsLatency.applicable
                     && typeof gpsLatency.latency_s === 'number') ? gpsLatency.latency_s : 0;
        return gpsTimeOffset + lat;
    }

    // ts_gps = temps_vidéo * scale + offset (scale corrige un fps AVI erroné → la
    // désync ne grandit plus ; offset = recalage constant + latence GPS). Voir gps_time_scale.
    function gpsTimeAt(t) {
        return t * gpsTimeScale + gpsOffset();
    }

    function findGpsAtTime(t) {
        if (!cachedGpsTrack.length) return null;
        t = gpsTimeAt(t);
        let lo = 0, hi = cachedGpsTrack.length - 1;
        while (lo < hi - 1) {
            const mid = (lo + hi) >> 1;
            if (cachedGpsTrack[mid].ts <= t) lo = mid; else hi = mid;
        }
        const a = cachedGpsTrack[lo], b = cachedGpsTrack[hi];
        // Interpolation linéaire entre les 2 fixes encadrants : le GPS est à ~1 Hz,
        // renvoyer le fixe le plus proche fait « sauter » le marqueur de ±0,5 s.
        // On interpole lat/lon pour un déplacement fluide et calé sur le temps.
        if (a === b || b.ts <= a.ts || t <= a.ts) return antennaCorrect(a);
        if (t >= b.ts) return antennaCorrect(b);
        const f = (t - a.ts) / (b.ts - a.ts);
        return antennaCorrect({ ...a, ts: t, lat: a.lat + (b.lat - a.lat) * f,
                                lon: a.lon + (b.lon - a.lon) * f });
    }

    function updateMiniMapShuttle(currentTime) {
        if (!miniMap || !miniMapShuttleMarker || !cachedGpsTrack.length) return;
        const p = findGpsAtTime(currentTime);
        if (p) {
            const _ant = antennaPoint(p);   // point rouge = antenne (arrière-droit), pas le centre
            miniMapShuttleMarker.setLatLng([_ant.lat, _ant.lon]);
            // Suivi : recentrer la navette à TOUT zoom (avant, le panTo était dans
            // updateTopDown, APRÈS le return early zoom<17 → pas de suivi dézoomé).
            if (topDownAutoFollow && !skipFollowPanOnce) miniMap.panTo([p.lat, p.lon], { animate: false });
        }
        skipFollowPanOnce = false;
        updateZoneLayers(p);
        updateGpsErrorLayer(currentTime);
        updateMiniMapPassHighlight(currentTime);
        updateTopDown(currentTime);
    }

    // ── Couche « Erreur GPS » (2026-12-19, demande de Fabien) ────────────────────
    // Séparer l'erreur de la CAMÉRA de celle de la POSE : à l'instant lu, le fixe GPS brut (l'antenne)
    // et la position que le recalage par la voie lui donne (`results_summary.lane_map_recalage.track`,
    // {ts, de_m, dn_m, anchored}, appariée aux fixes par ts comme `_applyLaneMapRecalage`), et l'écart.
    // Une INFORMATION : montrée que la bascule ⚑ lane_map_recalage applique ou non la correction.
    let gpsErrorIndex = { rows: null, track: null, byTs: null, fixes: null };
    function gpsErrorAt(track, rows, tGps) {
        if (!Array.isArray(track) || !Array.isArray(rows) || !rows.length) return null;
        if (gpsErrorIndex.rows !== rows || gpsErrorIndex.track !== track) {
            const byTs = new Map();
            rows.forEach(r => { if (r.ts != null) byTs.set(Math.round(r.ts * 1e4), r); });
            gpsErrorIndex = { rows, track, byTs,
                              fixes: track.filter(p => p.lat && p.lon && p.ts != null) };
        }
        const fixes = gpsErrorIndex.fixes;
        if (!fixes.length) return null;
        let lo = 0, hi = fixes.length - 1;
        while (lo < hi - 1) {
            const mid = (lo + hi) >> 1;
            if (fixes[mid].ts <= tGps) lo = mid; else hi = mid;
        }
        const a = fixes[lo], b = fixes[hi];
        const f = (a === b || b.ts <= a.ts || tGps <= a.ts) ? 0 : (tGps >= b.ts ? 1 : (tGps - a.ts) / (b.ts - a.ts));
        const ca = gpsErrorIndex.byTs.get(Math.round(a.ts * 1e4)), cb = gpsErrorIndex.byTs.get(Math.round(b.ts * 1e4));
        if (!ca && !cb) return null;
        const A = ca || cb, B = cb || ca;
        const de = (A.de_m || 0) + ((B.de_m || 0) - (A.de_m || 0)) * f;
        const dn = (A.dn_m || 0) + ((B.dn_m || 0) - (A.dn_m || 0)) * f;
        const lat = a.lat + (b.lat - a.lat) * f, lon = a.lon + (b.lon - a.lon) * f;
        const mLon = 111320 * Math.max(Math.cos(lat * Math.PI / 180), 1e-6);
        return { raw: [lat, lon], corrected: [lat + dn / 111320, lon + de / mLon],
                 error_m: Math.hypot(de, dn), anchored: !!(f < 0.5 ? A.anchored : B.anchored) };
    }
    let gpsErrorShapes = null;
    function updateGpsErrorLayer(currentTime) {
        if (!miniMap || typeof L === 'undefined') return;
        const rows = laneMapRecalage && laneMapRecalage.track;
        const err = (layerOn('gps_error') && rows) ? gpsErrorAt(rawGpsTrack, rows, gpsTimeAt(currentTime)) : null;
        if (!err) {
            if (gpsErrorShapes) { gpsErrorShapes.forEach(s => miniMap.removeLayer(s)); gpsErrorShapes = null; }
            return;
        }
        const text = `GPS ↔ voie ${err.error_m.toFixed(1)} m` + (err.anchored ? '' : ' (interpolé)');
        if (!gpsErrorShapes) {
            const style = { color: '#e040fb', weight: 2, interactive: false };
            gpsErrorShapes = [
                L.polyline([err.raw, err.corrected], { ...style, dashArray: '4 4' }).addTo(miniMap),
                L.circleMarker(err.raw, { ...style, radius: 4, fillOpacity: 0 }).addTo(miniMap),
                L.circleMarker(err.corrected, { ...style, radius: 3, fillColor: '#e040fb', fillOpacity: 1 })
                    .bindTooltip(text, { permanent: true, direction: 'right', opacity: 0.85 }).addTo(miniMap),
            ];
        } else {
            gpsErrorShapes[0].setLatLngs([err.raw, err.corrected]);
            gpsErrorShapes[1].setLatLng(err.raw);
            gpsErrorShapes[2].setLatLng(err.corrected).setTooltipContent(text);
        }
    }

    // Couches de RÉFÉRENCE IGN autour de la navette, chargées par ZONE (rayon 250 m, nouvelle zone
    // quand la navette s'est éloignée de 120 m ; cache serveur 24 h), chacune derrière SA bascule ⚑.
    // Groupe PROPRE par couche (le gabarit de voie est effacé à chaque image), renvoyé au fond de
    // l'overlayPane — surtout pas de pane personnalisé : la mini-carte est pivotée.
    // (Une seule mécanique pour les deux couches : la couche bâtiments avait son chargeur à elle.)
    function makeZoneLayer(feature, endpoint, draw) {
        const z = { feature, layer: null, center: null, loading: false };
        z.reset = () => { z.center = null; if (z.layer) z.layer.clearLayers(); };
        z.update = pose => {
            if (!miniMap || typeof L === 'undefined') return;
            if (!(camFeat && camFeat[feature])) { z.reset(); return; }
            if (!pose || !currentSessionId || z.loading) return;
            if (z.center && Math.hypot((pose.lat - z.center[0]) * 111320,
                    (pose.lon - z.center[1]) * 111320 * Math.cos(pose.lat * Math.PI / 180)) < 120) return;
            // Le centre est posé AVANT la réponse : un échec ne relance pas une requête par image.
            const c = [pose.lat, pose.lon];
            z.center = c;
            z.loading = true;
            fetch(`${config.urls.deleteSession}${currentSessionId}/${endpoint}/?lat=${c[0]}&lon=${c[1]}&radius=250`)
                .then(r => r.json())
                .then(d => {
                    if (!d.success) { console.warn(`[${endpoint}]`, d.error); return; }
                    if (!(camFeat && camFeat[feature])) return;   // décochée pendant la requête
                    if (!z.layer) z.layer = L.layerGroup().addTo(miniMap);
                    z.layer.clearLayers();
                    draw(d, z.layer);
                    z.layer.eachLayer(l => { if (l.bringToBack) l.bringToBack(); });
                })
                .catch(e => console.warn(`[${endpoint}] chargement échoué`, e))
                .finally(() => { z.loading = false; });
        };
        return z;
    }
    function zoneLayerList() {
        if (!zoneLayers) zoneLayers = [
            // ⚑ map_buildings — emprises BD TOPO (`session_buildings`)
            makeZoneLayer('map_buildings', 'buildings', (d, layer) =>
                (d.buildings || []).forEach(b => (b.rings || []).forEach(ring => {
                    if (Array.isArray(ring) && ring.length >= 3) {
                        // Teinte BRIQUE (2026-10-01, demande de Fabien) : le gris d'origine se perdait
                        // sur l'orthophoto ; couleur absente des autres couches (objets vert/orange/
                        // rouge, voies cyan/violet, navette jaune).
                        L.polygon(ring, { color: '#ff8a65', weight: 1.2, opacity: 0.9,
                            fillColor: '#bf360c', fillOpacity: 0.35, interactive: false }).addTo(layer);
                    }
                }))),
            // ⚑ map_road_zones — emprise de CHAUSSÉE : axes IGN élargis de leur largeur puis UNIS
            // (`session_road_zones`, brique `geo.road_zones`) → bords de voie, carrefours ouverts.
            // Mêmes couleurs de bord que le gabarit de la voie navette.
            makeZoneLayer('map_road_zones', 'road-zones', (d, layer) =>
                (d.zones || []).forEach(zn => {
                    const rings = (zn.rings || []).filter(r => Array.isArray(r) && r.length >= 3);
                    if (rings.length) {
                        L.polygon(rings, { color: '#e0e0e0', weight: 1.5, opacity: 0.9,
                            fillColor: '#b0bec5', fillOpacity: 0.12, interactive: false }).addTo(layer);
                    }
                })),
        ];
        return zoneLayers;
    }
    function updateZoneLayers(pose) { zoneLayerList().forEach(z => z.update(pose)); }

    // ── Vue de dessus : objets (X,Y) égo → lat/lon sur la carte ──────────────
    // Position d'un objet dans le monde depuis sa position égo (X latéral droite+,
    // Y longitudinal avant+) et la pose navette (lat/lon + cap depuis le Nord, CW).
        // Repère MONDE (origine = 1er fixe GPS — même convention que le backend
    // make_local_frame/ancres) → lat/lon. Consommé par world_en (trajectoires lissées).
    function worldToLatLon(e, n) {
        const o = cachedGpsTrack && cachedGpsTrack[0];
        if (!o) return null;
        return [o.lat + n / 111320, o.lon + e / (111320 * Math.cos(o.lat * Math.PI / 180))];
    }
    // L'inverse : lat/lon → repère monde (est, nord), même origine et même approximation.
    function latLonToWorld(lat, lon) {
        const o = cachedGpsTrack && cachedGpsTrack[0];
        if (!o) return null;
        return [(lon - o.lon) * 111320 * Math.cos(o.lat * Math.PI / 180), (lat - o.lat) * 111320];
    }

    function egoToLatLon(lat, lon, headingDeg, X, Y) {
        const h = headingDeg * Math.PI / 180;
        const east = Y * Math.sin(h) + X * Math.cos(h);     // avant·sin + droite·cos
        const north = Y * Math.cos(h) - X * Math.sin(h);
        const dLat = north / 111320;
        const dLon = east / (111320 * Math.cos(lat * Math.PI / 180));
        return [lat + dLat, lon + dLon];
    }

    // Couleur en paliers selon TTC (sinon distance) : vert/orange/rouge.
    function ttcColor(det) {
        // Mode Prédiction (trajectoire) vs naïf (ttc_s par frame) — togglable pour comparer.
        const ttc = usePrediction ? det.prediction_ttc : det.ttc_s;
        if (ttc != null && ttc >= 0) return ttc < 2 ? '#dc3545' : (ttc < 4 ? '#fd7e14' : '#28a745');
        const d = det.dist_euclid_m;
        if (d != null) return d < 5 ? '#dc3545' : (d < 12 ? '#fd7e14' : '#28a745');
        return '#0dcaf0';
    }

    // Cap navette : flèche (tous zooms) + rectangle à l'échelle (zoom tactique).
    function updateEgoShape(pose) {
        if (miniMapHeadingLine) { miniMap.removeLayer(miniMapHeadingLine); miniMapHeadingLine = null; }
        if (miniMapEgoRect) { miniMap.removeLayer(miniMapEgoRect); miniMapEgoRect = null; }
        if (!pose || pose.heading == null) return;
        const tip = egoToLatLon(pose.lat, pose.lon, pose.heading, 0, 6);
        miniMapHeadingLine = L.polyline([[pose.lat, pose.lon], tip],
            { color: '#ffd400', weight: 3, opacity: 0.9 }).addTo(miniMap);
        if (miniMap.getZoom() >= TOPDOWN_ZOOM_MIN) {
            // L'ANTENNE GPS est à l'ARRIÈRE du toit (schéma ENA) : la silhouette s'étend
            // vers l'AVANT depuis la position GPS, elle n'est pas centrée dessus (sinon
            // la navette dessinée recule de ~2,4 m par rapport à la réalité).
            const hw = EGO_WIDTH_M / 2;
            const corners = [[-hw, -0.3], [hw, -0.3], [hw, EGO_LENGTH_M - 0.3], [-hw, EGO_LENGTH_M - 0.3]]
                .map(([x, y]) => egoToLatLon(pose.lat, pose.lon, pose.heading, x, y));
            miniMapEgoRect = L.polygon(corners,
                { color: '#ffd400', weight: 1.5, fillOpacity: 0.15 }).addTo(miniMap);
        }
    }

    function updateTopDown(currentTime) {
        if (!miniMap || typeof L === 'undefined') return;
        // Throttle ~10 Hz (le marqueur navette reste fluide à 60 Hz au-dessus).
        if (Math.abs(currentTime - topDownLastRender) < 0.09) return;
        topDownLastRender = currentTime;
        // Ordre d'empilement (2026-07-29) : la géométrie de voie/branche est du CONTEXTE
        // (emprise au sol) — elle doit passer SOUS la trace et les véhicules, sinon la bande
        // d'intersection masque les objets qu'on cherche justement à observer.
        // NB : surtout PAS de pane Leaflet personnalisé ici — la mini-carte est pivotée
        // (setBearing) et le plugin de rotation ne transforme que les panes standard : un pane
        // custom fait disparaître la géométrie (constaté 2026-07-29). On reste donc dans
        // l'overlayPane et on repousse les polygones de voie au fond après chaque dessin
        // (cf. bringToBack en fin de rendu).
        if (!miniMapLaneLayer) miniMapLaneLayer = L.layerGroup().addTo(miniMap);
        if (!miniMapTrailLayer) miniMapTrailLayer = L.layerGroup().addTo(miniMap);
        if (!miniMapObjectLayer) miniMapObjectLayer = L.layerGroup().addTo(miniMap);
        // Reset des traces sur saut temporel (seek).
        if (Math.abs(currentTime - topDownLastTime) > 1.0) { topDownTrails.clear(); topDownHeadings.clear(); topDownDist.clear(); topDownLat.clear(); topDownCls.clear(); topDownAxial.clear(); }
        topDownLastTime = currentTime;

        miniMapObjectLayer.clearLayers();
        miniMapTrailLayer.clearLayers();
        miniMapLaneLayer.clearLayers();

        const pose = findGpsAtTime(currentTime);
        // Mode « cap navette en haut » (🧭) : la carte tourne pour matcher la vue caméra.
        if (pose && miniMap && miniMap.setBearing && window._tdHeadingUp && window._tdHeadingUp()) {
            const _tgt = -(pose.heading || 0);
            if (Math.abs(((_tgt - (miniMap.getBearing ? miniMap.getBearing() : 0)) % 360 + 540) % 360 - 180) > 1.5) {
                miniMap.setBearing(_tgt);
            }
        }
        // ── Cap ego LISSÉ (moyenne circulaire sur ±2 fixes GPS) ─────────────────────
        // CAUSE RACINE de la rotation des objets (audit 2026-07-16) : le cap GPS brut
        // = bearing entre 2 fixes espacés de ~2,7 s. À faible vitesse le déplacement
        // entre fixes (~1-2 m) est du même ordre que le bruit GPS → cap faux de ±10-25°,
        // appliqué en marche d'escalier. Chaque erreur balaye TOUS les objets par bras
        // de levier (8 m × 15° ≈ 2 m d'arc) → trails en zigzag → les caps objets
        // (direction du trail) tournent sur eux-mêmes. Moyenne CIRCULAIRE (atan2 des
        // vecteurs unitaires) : pas de piège au wrap 359°→1° (navette plein nord).
        if (pose && pose.heading != null && cachedGpsTrack && cachedGpsTrack.length) {
            const ts = currentTime * gpsTimeScale + gpsOffset();
            let ci = cachedGpsTrack.findIndex(p => p.ts > ts);
            if (ci < 0) ci = cachedGpsTrack.length;
            let sx = 0, sy = 0;
            for (let k = Math.max(0, ci - 3); k < Math.min(cachedGpsTrack.length, ci + 2); k++) {
                const h = cachedGpsTrack[k].heading;
                if (h == null) continue;
                sx += Math.cos(h * Math.PI / 180); sy += Math.sin(h * Math.PI / 180);
            }
            if (sx !== 0 || sy !== 0)
                pose.heading = (Math.atan2(sy, sx) * 180 / Math.PI + 360) % 360;
        }
        updateEgoShape(pose);
        // Objets seulement en zoom tactique + pose+cap disponibles + détections front.
        const _zoomOk = miniMap.getZoom() >= TOPDOWN_ZOOM_MIN;
        const _camCounts = {};   // objets dessinés par caméra (badge d'état)
        const _setTopDownStatus = (txt) => {
            const el = document.getElementById('topDownStatus');
            if (el) el.textContent = txt;
        };
        if (!pose || pose.heading == null || !_zoomOk) {
            if (_zoomOk) console.warn('[topdown] rien : pose/heading GPS manquant à t=' + currentTime.toFixed(1),
                pose ? ('heading=' + pose.heading) : 'pas de fix GPS');
            _setTopDownStatus(_zoomOk ? 'pose GPS manquante' : 'zoomer pour voir les objets');
            return;
        }
        // Gabarit de voie. France : navette dans SA voie (droite) → ligne centrale à gauche
        // (pointillés jaunes), bords pleins. laneWidthM = largeur (auto/slider).
        const _half = laneWidthM / 2;
        const _edges = [{ x: _half, c: '#e0e0e0', d: null }, { x: -_half, c: '#ffd54f', d: '6,6' },
                        { x: -_half * 3, c: '#e0e0e0', d: null }];
        // Fenêtre de trajectoire GPS ±50 m autour de la position courante (le long du path).
        const _distM = (a, b) => {
            const dLa = (b.lat - a.lat) * 111320;
            const dLo = (b.lon - a.lon) * 111320 * Math.cos(a.lat * Math.PI / 180);
            return Math.hypot(dLa, dLo);
        };
        const _tsCur = currentTime * gpsTimeScale + gpsOffset();
        const _win = [];
        if (cachedGpsTrack.length) {
            let lo = 0, hi = cachedGpsTrack.length - 1;
            while (lo < hi - 1) { const m = (lo + hi) >> 1; if (cachedGpsTrack[m].ts <= _tsCur) lo = m; else hi = m; }
            _win.push(cachedGpsTrack[lo]);
            let acc = 0;
            for (let i = lo + 1; i < cachedGpsTrack.length && acc < 50; i++) { acc += _distM(cachedGpsTrack[i - 1], cachedGpsTrack[i]); _win.push(cachedGpsTrack[i]); }
            acc = 0;
            for (let i = lo - 1; i >= 0 && acc < 50; i--) { acc += _distM(cachedGpsTrack[i + 1], cachedGpsTrack[i]); _win.unshift(cachedGpsTrack[i]); }
        }
        // Gabarit aligné sur la trajectoire GPS → suit la courbe réelle de la route.
        // Cap lissé par petite fenêtre glissante (±2 pts, moyenne circulaire) pour absorber
        // le tremblement GPS sans perdre la courbe.
        if (_win.length >= 2) {
            const _sm = _win.map((p, i) => {
                let cx = 0, cy = 0;
                for (let k = Math.max(0, i - 2); k <= Math.min(_win.length - 1, i + 2); k++) {
                    const h = _win[k].heading;
                    if (h != null) { cx += Math.cos(h * Math.PI / 180); cy += Math.sin(h * Math.PI / 180); }
                }
                // Levier d'antenne GPS : le gabarit de voie doit être centré sur le CENTRE
                // du véhicule, comme le marqueur navette et les objets — pas sur l'antenne
                // brute (sinon la navette apparaît décalée d'~1 m sur la ligne centrale).
                const c = antennaCorrect(p);
                return { lat: c.lat, lon: c.lon, h: (cx || cy) ? Math.atan2(cy, cx) * 180 / Math.PI : p.heading };
            }).filter(p => p.h != null);
            // Bande de route PLEINE (surface normalisée, hérite de laneWidthM) : voie navette
            // + voie opposée. Dessinée SOUS les lignes de bord.
            const _band = (xL, xR, col) => {
                if (_sm.length < 2) return;
                const a = _sm.map(p => egoToLatLon(p.lat, p.lon, p.h, xL, 0));
                const b = _sm.map(p => egoToLatLon(p.lat, p.lon, p.h, xR, 0)).reverse();
                L.polygon(a.concat(b), { stroke: false, fillColor: col, fillOpacity: 0.12 }).addTo(miniMapLaneLayer);
            };
            _band(-_half, _half, '#4caf50');        // voie navette (droite)
            _band(-_half * 3, -_half, '#78909c');   // voie opposée
            _edges.forEach(e => {
                const pts = _sm.map(p => egoToLatLon(p.lat, p.lon, p.h, e.x, 0));
                if (pts.length >= 2) L.polyline(pts, { color: e.c, weight: 1.5, opacity: 0.85, dashArray: e.d }).addTo(miniMapLaneLayer);
            });

            // ── Routes PERPENDICULAIRES aux intersections (repère GPS, demande 2026-07-19) ──
            // Le fond de tuiles OSM flotte de quelques mètres par rapport au repère GPS
            // (géoréférencement + biais) : la route croisée n'était portée QUE par les
            // tuiles → balise perçue « décalée ». On dessine la route croisée DANS le
            // repère GPS : bande ancrée sur la balise (lat/lon du profil), orientée
            // perpendiculairement au cap d'entrée de la navette (bearing_deg de la
            // fenêtre), longueur = 2×rayon, largeur = 2 voies (gabarit).
            (intersectionWindows || []).forEach((w, _wi) => {
                if (w.lat == null || w.lon == null) return;
                const dKm = Math.hypot((w.lat - pose.lat) * 111320,
                                       (w.lon - pose.lon) * 111320 * Math.cos(pose.lat * Math.PI / 180));
                if (dKm > 200) return;                       // seulement à proximité
                // Branches APPRISES DU TRAFIC (trajectoires monde des croisants) : on ne
                // dessine que là où des véhicules ont réellement roulé — côté, azimut,
                // étendue et largeur observés. Fallback : bande symétrique aveugle.
                // Marquages SAM3 agrégés (⚑ world_markings) : stop_line = blanc,
                // crossing = cyan, lignes = jaune — les BORNES réelles de l'intersection.
                // Validateur de coordonnée [lat, lon] : rejette undefined/NaN/hors-plage —
                // une seule coord invalide faisait throw Leaflet et FIGEAIT le playback
                // (cause racine du blocage « en arrivant vers les marquages », 2026-07-20),
                // et les valeurs aberrantes = les marquages « n'importe comment ».
                const _okLL = ll => Array.isArray(ll) && ll.length >= 2
                    && isFinite(ll[0]) && isFinite(ll[1])
                    && Math.abs(ll[0]) <= 90 && Math.abs(ll[1]) <= 180;
                // Marquages : on ne montre que les BORNES utiles (stop_line + crossing) et
                // proches de la balise (≤ 18 m) — les « line » longitudinales bruitées
                // encombraient la carte (« n'importe comment ») et alourdissaient le rendu.
                const _mk = sessionMarkings[String(_wi)];
                if (Array.isArray(_mk) && w.lat != null) {
                    const _mLon = 111320 * Math.cos(w.lat * Math.PI / 180);
                    _mk.filter(mk => (mk.label === 'stop_line' || mk.label === 'crossing' || mk.label === 'shark_teeth')
                            && _okLL(mk.a) && _okLL(mk.b)
                            && Math.hypot(((mk.a[0] + mk.b[0]) / 2 - w.lat) * 111320,
                                          ((mk.a[1] + mk.b[1]) / 2 - w.lon) * _mLon) <= 18)
                        .forEach(mk => {
                            const col = mk.label === 'stop_line' ? '#ffffff'
                                      : `rgb(${sam3MarkingRgb(mk.label)})`;
                            L.polyline([mk.a, mk.b], {
                                color: col, weight: 3, opacity: mk.calibrated ? 0.9 : 0.55,
                                dashArray: mk.label === 'crossing' ? '3,3' : (mk.label === 'shark_teeth' ? '1,4' : null),
                            }).addTo(miniMapLaneLayer);
                        });
                }
                // Passages piétons de l'ORTHO IGN (recalage 2b) : contour orange plein —
                // vérité géoréférencée à comparer aux crossings caméra (cyan) sur le fond 🛰.
                const _ortho = orthoMarkings[String(_wi)];
                if (Array.isArray(_ortho)) {
                    _ortho.forEach(oc => {
                        const poly = Array.isArray(oc.poly_latlon)
                            ? oc.poly_latlon.filter(_okLL) : [];
                        if (poly.length >= 3) {
                            L.polygon(poly, { color: '#ff9800', weight: 2,
                                opacity: 0.9, fill: false }).addTo(miniMapLaneLayer);
                        } else if (_okLL([oc.lat, oc.lon])) {
                            L.circleMarker([oc.lat, oc.lon], { radius: 4, color: '#ff9800',
                                weight: 2, fill: false }).addTo(miniMapLaneLayer);
                        }
                    });
                }
                // ⚑ map_road_zones : la chaussée est dessinée par sa couche (bords de voie IGN) —
                // plus de bande violette, qui disait « il y a une croisante » sans dire OÙ.
                if (camFeat.map_road_zones) return;
                const _learned = sessionBranches[String(_wi)];
                if (Array.isArray(_learned) && _learned.length) {
                    _learned.forEach(br => {
                        if (!_okLL(br.a) || !_okLL(br.b) || !isFinite(br.bearing_deg)) return;
                        const th2 = br.bearing_deg * Math.PI / 180;
                        const vx2 = Math.sin(th2 + Math.PI / 2), vy2 = Math.cos(th2 + Math.PI / 2);
                        const hw = (br.width_m || 6) / 2;
                        const mLat2 = 111320, mLon2 = 111320 * Math.cos(br.a[0] * Math.PI / 180);
                        const _sh = (pt2, sgn) => [pt2[0] + sgn * hw * vy2 / mLat2,
                                                   pt2[1] + sgn * hw * vx2 / mLon2];
                        L.polygon([_sh(br.a, -1), _sh(br.b, -1), _sh(br.b, 1), _sh(br.a, 1)],
                            { stroke: false, fillColor: '#ab47bc', fillOpacity: 0.14 }).addTo(miniMapLaneLayer);
                        L.polyline([br.a, br.b],
                            { color: '#ab47bc', weight: 1.5, opacity: 0.85, dashArray: '6,6' }).addTo(miniMapLaneLayer);
                    });
                    return;
                }
                const brg = (w.bearing_deg != null ? w.bearing_deg : pose.heading) + 90;   // axe de la route croisée
                const th = brg * Math.PI / 180;
                const ux = Math.sin(th), uy = Math.cos(th);   // unitaire (est, nord) le long de la croisée
                const vx = Math.sin(th + Math.PI / 2), vy = Math.cos(th + Math.PI / 2);
                const halfL = Math.max(15, (w.radius_m || 20));
                const halfW = laneWidthM;                     // 2 voies (une par sens)
                const mLat = 111320, mLon = 111320 * Math.cos(w.lat * Math.PI / 180);
                const _pt = (du, dv) => [w.lat + (uy * du + vy * dv) / mLat,
                                         w.lon + (ux * du + vx * dv) / mLon];
                L.polygon([_pt(-halfL, -halfW), _pt(halfL, -halfW), _pt(halfL, halfW), _pt(-halfL, halfW)],
                    { stroke: false, fillColor: '#ab47bc', fillOpacity: 0.10 }).addTo(miniMapLaneLayer);
                L.polyline([_pt(-halfL, 0), _pt(halfL, 0)],
                    { color: '#ab47bc', weight: 1.5, opacity: 0.8, dashArray: '6,6' }).addTo(miniMapLaneLayer);
            });
        }

        // Toute la géométrie de voie/branche/marquage repart au FOND de l'overlayPane :
        // c'est du contexte au sol, il ne doit jamais masquer la trace ni les véhicules
        // (dessinés juste après, donc naturellement au-dessus une fois ceci fait).
        miniMapLaneLayer.eachLayer(l => { if (l.bringToBack) l.bringToBack(); });

        // Objets : mode "avant seul" (existant) OU "fusion 360°" (toutes les caméras
        // ramenées dans le repère VÉHICULE via l'orientation de chaque caméra). Togglable
        // (topDown360) à tout moment — le mode existant reste intact.
        const seen = new Set();
        const _drawnGlobal = new Set();   // dedupe : 1 objet global dessiné une seule fois (multi-cam)
        const _camToVeh = (cx, cy, yawDeg) => {   // cam(latéral droite, avant) → véhicule(droite, avant)
            const t = yawDeg * Math.PI / 180, s = Math.sin(t), c = Math.cos(t);
            return [cy * s + cx * c, cy * c - cx * s];
        };
        const _drawCam = (camPos, yawDeg) => {
            const dd = detectionData[camPos];
            if (!dd || !dd.frames || !dd.frames.length) return;
            const camOff = (cameras[camPos] && cameras[camPos].time_offset) || 0;
            const fr = findClosestFrame(dd.frames, currentTime + camOff);
            if (!fr || !fr.detections) return;
            const vid = document.getElementById('video-' + camPos);
            const iw = (vid && vid.videoWidth) || 384;
            const ih = (vid && vid.videoHeight) || 288;
            const focal = ih / (2 * Math.tan(TOPDOWN_FOV_V_DEG * Math.PI / 360));  // px (pixels carrés)
            fr.detections.forEach(det => {
                if (det.type === 'road_mask' || det.type === 'sam3_marking') return;
                // Cohérence avec l'overlay vidéo : mêmes filtres de classe + de confiance.
                if (overlayVisibleClasses && det.class_name
                    && !overlayVisibleClasses.has(det.class_name.toLowerCase())) return;
                if (!det.predicted && overlayMinConf > 0 && typeof det.confidence === 'number'
                    && det.confidence < overlayMinConf) return;
                // POSITION reconstruite depuis le PINHOLE (précis + centré), pas l'homographie
                // (qui COMPRIME la distance ×3-4 ET la biaise latéralement de ~1,5m → objets
                // de gauche projetés à droite). X = distance·(centre_bbox−centre_image)/focale ;
                // Y = distance. Centré (objet au centre image = latéral 0) et à la bonne distance.
                // Les détections FANTÔMES (comblement de trou prédit, `vehicle_xy` interpolé
                // monde) n'appartiennent qu'au mode Prédiction : hors de ce mode on ne dessine
                // QUE les détections réelles — cohérence avec l'overlay caméra, qui les ignore
                // (pas de bbox). Sans ce garde, elles apparaissaient toujours en vue de dessus
                // dès qu'un calcul de prédiction avait été lancé (elles sont persistées), d'où
                // l'impression de « prédiction activée par défaut » et l'incohérence caméra↔carte.
                if (det.predicted && !usePrediction) return;
                // Reflets/artefacts collés à l'image (marqués par le tracking) OU fantômes
                // géants (bbox énorme + conf basse) : masqués sauf bascule ⚑ désactivée.
                if (hiddenAsArtifact(det, iw, ih)) return;
                const _geoMount = (camGeo[camPos] || {}).mount;   // bras de levier caméra
                let g;
                const isGhost = det.predicted && Array.isArray(det.vehicle_xy);
                // Trajectoire LISSÉE serveur (Kalman+RTS, repère monde) : position de
                // référence des mobiles trackés — l'affichage la CONSOMME au lieu de
                // reconstruire par frame/caméra (fin des sauts inter-caméras et des
                // disparitions dues aux gardes par-frame). Audit dépassement 2026-07-19.
                const _worldEn = Array.isArray(det.world_en) ? det.world_en : null;
                if (isGhost) {
                    g = det.vehicle_xy;              // fantôme prédit : déjà en repère véhicule
                } else if (det.distance_m != null && Array.isArray(det.bbox)) {
                    // Point de contact au sol du MASQUE (segmentation) si présent → latéral
                    // plus précis que le centre du bbox ; sinon centre du bbox (détection).
                    const bcx = Array.isArray(det.seg_ground_px) ? det.seg_ground_px[0]
                                                                 : (det.bbox[0] + det.bbox[2]) / 2;
                    // Distance LISSÉE dans le temps par objet (EMA) : la distance pinhole
                    // brute saute de ~±20% (hauteur bbox) → positions incohérentes. On lisse
                    // pour stabiliser trails/orientation/fusion 360°.
                    // Correction FOV V : distances stockées annotées avec un FOV supposé
                    // (60°/90° legacy) ≠ réel (61°/31°) → latérales ×3,6 trop courtes.
                    const _geo = camGeo[camPos] || {};
                    let dm = det.distance_m * (_geo.distScale || 1);
                    const _dk = det.global_track_id != null ? 'g' + det.global_track_id
                              : (det.track_id != null ? camPos + ':' + det.track_id : null);
                    // ⚑ display_ema (live, défaut ON = historique) : OFF ⇒ distance brute par
                    // frame — jitter visible, mais AUCUN retard de phase. C'est le test D.3
                    // (§INVENTAIRE) : si les garés en repli ③ cessent de « suivre la navette »
                    // quand l'EMA est coupée, la cause est ce lissage, pas la pose.
                    if (_dk && camFeat.display_ema !== false) {
                        const _pv = topDownDist.get(_dk);
                        dm = _pv != null ? _pv * 0.7 + dm * 0.3 : dm;
                        topDownDist.set(_dk, dm);
                    }
                    // ── Latéral (X) : pinhole avec la VRAIE focale HORIZONTALE ──────────────
                    // L'homographie (ground_xy) est DÉBRANCHÉE — calibration prouvée cassée sur
                    // les données réelles (audit 2026-07-16) : latéral avec inversions de signe
                    // (#546 : centre bbox À GAUCHE de l'axe mais X homographie = +1,74 m) et
                    // profondeur non monotone (#537 : pinhole 23,5 m vs homographie 6,8 m).
                    // C'était LA cause du décalage DROIT systématique (garés à gauche ramenés
                    // dans la voie gauche, voie opposée ramenée dans la voie navette).
                    // Pinhole f_x = iw/(2·tan(FOV_H/2)) avec les FOV H RÉELS du rig (110°
                    // avant/arrière, 55° latérales) — l'ancienne focale verticale 60° supposée
                    // compressait le latéral ~1,6× sur la caméra avant. Latéral lissé (EMA) par
                    // objet contre le jitter du centre bbox (le bruit résiduel qui avait motivé
                    // l'essai homographie).
                    const _fx = iw / (2 * Math.tan((_geo.fovH || 60) * Math.PI / 360));
                    let gx = dm * (bcx - iw / 2) / _fx;
                    if (_dk && camFeat.display_ema !== false) {   // ⚑ display_ema (cf. ci-dessus)
                        const _pl = topDownLat.get(_dk);
                        gx = _pl != null ? _pl * 0.7 + gx * 0.3 : gx;
                        topDownLat.set(_dk, gx);
                    }
                    g = [gx, dm];
                } else {
                    g = det.ground_xy;
                    if (!Array.isArray(g) || g.length < 2) return;
                }
                if (!_worldEn && (g[1] <= 0 || g[1] > 60 || Math.abs(g[0]) > 25)) return;   // zone fiable (reconstruction seulement)
                if (!isGhost && !_worldEn) {
                    // Bord d'image : une détection coupée a un latéral biaisé — mais si
                    // elle est TRACKÉE (gid), on la dessine quand même (position lissée
                    // EMA) : c'était le « masque » qui faisait disparaître le véhicule
                    // au contact de la navette pendant un dépassement, puis ressauter
                    // plus loin (constat utilisateur 2026-07-17). Les détections coupées
                    // SANS track restent exclues (bruit).
                    const bb = det.bbox;
                    if (Array.isArray(bb) && (bb[0] <= 8 || bb[2] >= iw - 8)
                            && det.global_track_id == null) return;
                }
                // Dedupe multi-caméra : si l'objet a un global_track_id déjà dessiné cette
                // frame (vu par une autre caméra), on le saute → 1 seule empreinte.
                const gid = det.global_track_id;
                if (hideParked && gid != null && stationaryGids.has(gid)) return;   // véhicule garé masqué
                if (gid != null) {
                    if (_drawnGlobal.has(gid)) return;
                    _drawnGlobal.add(gid);
                }
                let ll;
                const _anchor = gid != null ? stationaryAnchors[gid] : null;
                if (!_anchor && _worldEn) {
                    // Mobile tracké : position lissée monde (caméra-indépendante).
                    ll = worldToLatLon(_worldEn[0], _worldEn[1]);
                }
                if (ll) { /* déjà positionné */ } else if (_anchor) {
                    // STATIONNÉ ANCRÉ : position MONDE fixe (médiane du track, serveur) —
                    // la reconstruction par frame faisait « bouger/tourner » les garés
                    // hors de l'axe caméra (erreur focale × gisement balayé au passage
                    // de la navette ; dans l'axe l'erreur latérale est ~nulle —
                    // diagnostic utilisateur 2026-07-18). Zéro jitter par construction.
                    ll = _anchor;
                } else {
                    let v = _camToVeh(g[0], g[1], yawDeg);        // → repère véhicule commun
                    // Bras de levier : position de MONTAGE de la caméra (origine = antenne GPS,
                    // à l'ARRIÈRE du toit — schéma ENA). La caméra avant est ~4,5 m devant
                    // l'antenne : sans cet offset les objets avant étaient ~4,5 m trop près.
                    // Pas pour les fantômes : vehicle_xy backend inclut déjà le montage.
                    if (!isGhost && _geoMount) v = [v[0] + _geoMount[0], v[1] + _geoMount[1]];
                    ll = egoToLatLon(pose.lat, pose.lon, pose.heading, v[0], v[1]);
                }
                const color = ttcColor(det);
                // Trail continu via l'ID GLOBAL (persiste au passage d'une caméra à l'autre).
                const tkey = gid != null ? 'g' + gid : camPos + ':' + det.track_id;
                let tr = null;
                if (det.track_id != null || gid != null) {   // ghosts inclus (ont un gid)
                    seen.add(tkey);
                    tr = topDownTrails.get(tkey) || [];
                    // Saut temporel (seek/scrub) : la trace accumulée n'a plus de continuité
                    // physique avec l'instant courant → repartir de zéro (sinon le segment
                    // de saut fabrique un cap aberrant).
                    if (tr.length && Math.abs((tr[tr.length - 1][2] ?? currentTime) - currentTime) > 2) tr = [];
                    // Chaque point est HORODATÉ (temps vidéo) : en lecture ARRIÈRE les points
                    // arrivent en ordre chronologique inverse — le cap est ensuite orienté par
                    // le SIGNE de Δt, pas par l'ordre d'arrivée (sens des flèches inversé sinon).
                    tr.push([ll[0], ll[1], currentTime]);
                    if (tr.length > TRAIL_LEN) tr.shift();
                    topDownTrails.set(tkey, tr);
                    for (let i = 1; i < tr.length; i++)
                        L.polyline([tr[i - 1], tr[i]],
                            { color, weight: 2, opacity: 0.1 + 0.7 * (i / tr.length) }).addTo(miniMapTrailLayer);
                }
                // Cap PROPRE de l'objet = direction de sa trace (son mouvement réel), pas le
                // cap navette → l'empreinte suit la vraie orientation du véhicule (un véhicule
                // perpendiculaire apparaît perpendiculaire). Repli sur le cap navette si trace
                // trop courte / objet quasi immobile.
                let objHeading = pose.heading;
                let sm = topDownHeadings.get(tkey);
                // Véhicules STATIONNÉS (détectés par le tracking 360°) : cap FIGÉ — leur
                // « mouvement » de trace n'est que du bruit (pinhole + cap ego), le cap
                // dérivé tournait sur lui-même. On garde le dernier cap appris, sinon le
                // cap navette (voitures garées ≈ parallèles à la rue). Audit 2026-07-16.
                const _isStationary = gid != null && stationaryGids.has(gid);
                if (!_isStationary && tr && tr.length >= 2) {
                    const a = tr[Math.max(0, tr.length - 5)], b = tr[tr.length - 1];
                    // Orientation CHRONOLOGIQUE : en lecture arrière b est antérieur à a
                    // (Δt<0) → on inverse le vecteur pour garder le cap PHYSIQUE du véhicule,
                    // identique quel que soit le sens de lecture. Audit 2026-07-16.
                    const _chron = (a[2] != null && b[2] != null && b[2] < a[2]) ? -1 : 1;
                    const dN = (b[0] - a[0]) * 111320 * _chron;
                    const dE = (b[1] - a[1]) * 111320 * Math.cos(b[0] * Math.PI / 180) * _chron;
                    const mv = Math.hypot(dN, dE);
                    // Seuil 0,8 m sur ~5 points (~0,4 s) : sous ce déplacement la direction
                    // de trace est dominée par le bruit résiduel — cap maintenu (0,4 m
                    // laissait passer le jitter → rotation des objets lents/garés).
                    if (mv > 0.8) {              // assez de mouvement → MAJ de l'EMA du cap
                        const iN = dN / mv, iE = dE / mv, al = 0.25;
                        sm = sm ? [sm[0] * (1 - al) + iN * al, sm[1] * (1 - al) + iE * al] : [iN, iE];
                        topDownHeadings.set(tkey, sm);
                    }
                }
                // Cap SERVEUR (⚑ server_heading, 2026-10-01) : vitesse LISSÉE Kalman+RTS de TOUTE la
                // trajectoire (`world_vel`, m/s est/nord), indépendante de l'historique de lecture.
                // La trace locale ci-dessus n'a que les dernières images AFFICHÉES : vidée à chaque
                // saut (le cap retombait sur celui de la navette — un véhicule qui traverse était
                // dessiné dans l'axe de la route) et bruitée sur 5 points (51° au lieu de ~100°
                // mesurés pour la camionnette de 2983 s).
                let _srvSpeed = null;
                if (!_isStationary && camFeat.server_heading !== false && Array.isArray(det.world_vel)) {
                    _srvSpeed = Math.hypot(det.world_vel[0], det.world_vel[1]);
                    if (_srvSpeed >= 0.5) sm = [det.world_vel[1] / _srvSpeed, det.world_vel[0] / _srvSpeed];
                }
                if (sm) objHeading = Math.atan2(sm[1], sm[0]) * 180 / Math.PI;   // maintenu si à l'arrêt
                // Classe STABLE du track : `stable_class` (vote majoritaire pondéré confiance,
                // écrit par le calcul des indicateurs) sinon vote LIVE local en fallback
                // (sessions pas encore recalculées) — YOLO fait flapper car↔truck d'une frame
                // à l'autre → le gabarit sautait entre voiture et camion.
                let effCls = det.stable_class;
                if (!effCls) {
                    if (tkey != null) {
                        const _cv = topDownCls.get(tkey) || {};
                        const _cn = det.class_name || '?';
                        _cv[_cn] = (_cv[_cn] || 0) + (det.confidence || 0.5);
                        topDownCls.set(tkey, _cv);
                        effCls = Object.keys(_cv).reduce((a, b) => (_cv[a] >= _cv[b] ? a : b));
                    } else effCls = det.class_name;
                }
                // ── FUSION cap trajectoire ↔ cap ratio-bbox ─────────────────────────────
                // La trajectoire observe le mouvement RÉEL → prioritaire quand l'objet
                // bouge franchement (aucune ambiguïté de sens). Pour les STATIONNÉS/lents,
                // elle est aveugle : le cap était figé = axe de la rue — faux pour un
                // stationnement perpendiculaire. Le ratio de bbox fournit l'orientation
                // mod 180° (gabarit = rectangle, le sens n'importe pas), départagée par la
                // continuité temporelle (candidat le plus proche du cap courant) puis
                // lissée AXIALEMENT (EMA du vecteur d'angle doublé — la statistique
                // correcte pour un axe). Confrontation demandée par l'utilisateur
                // 2026-07-16 — voir CAM_ANALYZER_CHAINE_TRAITEMENT.md §Cap.
                // Pondération CONTINUE par la vitesse (demande 2026-07-17) : ratio seul à
                // l'arrêt, trajectoire seule ≥ 2 m/s (~7 km/h), fondu AXIAL entre les deux
                // dans l'intervalle — le ratio h/l ne dit rien du SENS, seulement de l'axe,
                // donc le mélange se fait sur l'angle doublé (statistique axiale).
                let _vEst = _srvSpeed;   // vitesse (m/s) : lissée serveur si connue, sinon apparente
                if (_vEst == null && tr && tr.length >= 2) {
                    const _ta = tr[Math.max(0, tr.length - 5)], _tb = tr[tr.length - 1];
                    const _dtw = Math.abs((_tb[2] ?? 0) - (_ta[2] ?? 0));
                    if (_dtw > 0.15) {
                        const _dN2 = (_tb[0] - _ta[0]) * 111320;
                        const _dE2 = (_tb[1] - _ta[1]) * 111320 * Math.cos(_tb[0] * Math.PI / 180);
                        _vEst = Math.hypot(_dN2, _dE2) / _dtw;
                    }
                }
                const _wRatio = _isStationary ? 1
                    : (_vEst == null ? 1 : Math.min(1, Math.max(0, (2.0 - _vEst) / 2.0)));
                if (camFeat.heading_ratio !== false && _wRatio > 0 && !isGhost
                        && Array.isArray(det.bbox) && det.bbox.length >= 4) {
                    const _fx2 = iw / (2 * Math.tan(((camGeo[camPos] || {}).fovH || 60) * Math.PI / 360));
                    const _bcx2 = (det.bbox[0] + det.bbox[2]) / 2;
                    // Ligne de visée MONDE = cap navette + yaw caméra + gisement dans l'image.
                    const _los = pose.heading + yawDeg + Math.atan2(_bcx2 - iw / 2, _fx2) * 180 / Math.PI;
                    const _cands = ratioHeadingCandidates(det, effCls, camPos, iw, ih, _los);
                    if (_cands) {
                        const _axPrev = topDownAxial.get(tkey);
                        const _refDeg = _axPrev ? Math.atan2(_axPrev[1], _axPrev[0]) * 90 / Math.PI : objHeading;
                        let _best = _cands[0], _bd = Infinity;
                        _cands.forEach(c => {
                            const d = Math.abs((((c - _refDeg) % 180) + 270) % 180 - 90);   // écart axial [0..90]
                            if (d < _bd) { _bd = d; _best = c; }
                        });
                        const _a2 = _best * Math.PI / 90, _al = 0.2;   // angle doublé (rad)
                        const _v = _axPrev ? [_axPrev[0] * (1 - _al) + Math.cos(_a2) * _al,
                                              _axPrev[1] * (1 - _al) + Math.sin(_a2) * _al]
                                           : [Math.cos(_a2), Math.sin(_a2)];
                        topDownAxial.set(tkey, _v);
                        // Fondu axial ratio↔trajectoire pondéré par la vitesse.
                        const _rl = Math.hypot(_v[0], _v[1]) || 1;
                        let _bx = (_v[0] / _rl) * _wRatio, _by = (_v[1] / _rl) * _wRatio;
                        if (sm && _wRatio < 1) {
                            const _t2 = Math.atan2(sm[1], sm[0]) * 2;   // axe trajectoire (angle doublé)
                            _bx += Math.cos(_t2) * (1 - _wRatio);
                            _by += Math.sin(_t2) * (1 - _wRatio);
                        }
                        objHeading = Math.atan2(_by, _bx) * 90 / Math.PI;   // demi-angle → axe mod 180°
                    }
                }
                // CAP SERVEUR des stationnés (chantiers 2+3, 2026-07-19) : consensus axial
                // du ratio sur toute la vie du track (+ prior cluster), calculé par le
                // tracking 360° et porté par l'ancre — prime sur l'estimation par frame.
                if (_anchor && _anchor.length > 2 && _anchor[2] != null
                        && camFeat.anchor_heading !== false) {
                    objHeading = _anchor[2];
                }
                // Tooltip SYSTÉMATIQUE : basé sur les valeurs réellement affichées (pinhole
                // corrigé distScale). L'ancien affichait dist_euclid_m — un champ HOMOGRAPHIE,
                // absent quand elle n'est pas calibrée → tooltips tantôt vides tantôt partiels
                // (constat utilisateur 2026-07-17).
                const _dsT = (camGeo[camPos] || {}).distScale || 1;
                // Les mêmes COUCHES que l'étiquette des vidéos (2026-12-19) : la classe et la
                // caméra restent, elles nomment la bulle.
                const _lp = [`${effCls || 'objet'} [${camPos}]`];
                if (gid != null && layerOn('global_id', effCls)) _lp.push(`G${gid}`);
                // Les mêmes VALEURS que l'étiquette des vidéos (`measureValues`, ⚑ track_speed_unified).
                const _mv = measureValues(det, _dsT);
                if (layerOn('distance', effCls)) {
                    if (_mv.distance_m != null) _lp.push(_mv.distance_m.toFixed(1) + ' m');
                    else if (typeof det.dist_euclid_m === 'number') _lp.push(det.dist_euclid_m.toFixed(1) + ' m');   // fantômes : distance géométrique interpolée
                }
                if (_mv.relative_speed_kmh != null && layerOn('rel_speed', effCls))
                    _lp.push(`${_mv.relative_speed_kmh > 0 ? '↑' : '↓'}${Math.abs(_mv.relative_speed_kmh).toFixed(0)} km/h rel.`);
                if (_mv.ttc_s != null && layerOn('ttc', effCls)) _lp.push(`TTC ${_mv.ttc_s.toFixed(1)} s`);
                const label = _lp.join(' · ');
                const sz = ({ car: [4.5, 1.8], truck: [8, 2.5], bus: [10, 2.8], person: [0.6, 0.6],
                             bicycle: [1.8, 0.6], motorcycle: [2, 0.8] })[(effCls || '').toLowerCase()]
                           || [1.5, 1.5];
                const hl = sz[0] / 2, hw = sz[1] / 2;
                const corners = [[-hw, -hl], [hw, -hl], [hw, hl], [-hw, hl]]
                    .map(c => egoToLatLon(ll[0], ll[1], objHeading, c[0], c[1]));
                // Fantôme prédit (comble le trou au hand-off) : atténué + pointillés.
                // Le véhicule de la tuile choisie (même halo que dans les vues caméra : liseré blanc
                // bordé de sombre) passe devant ; les autres s'estompent.
                const _focus = focusMatch(det, camPos);
                const _dim = _focus === false ? 0.35 : 1;
                const _shape = L.polygon(corners, {
                    color: '#000', weight: 1, fillColor: color, opacity: _dim,
                    fillOpacity: (isGhost ? 0.3 : 0.75) * _dim,
                    dashArray: isGhost ? '3,3' : null,
                }).bindTooltip(isGhost ? label + ' (prédit)' : label, { direction: 'top' }).addTo(miniMapObjectLayer);
                if (_focus) {
                    L.circleMarker(ll, { radius: 16, color: 'rgba(0, 0, 0, 0.65)', weight: 5, fill: false,
                                         interactive: false }).addTo(miniMapObjectLayer);
                    L.circleMarker(ll, { radius: 16, color: '#ffffff', weight: 2, fill: false,
                                         interactive: false }).addTo(miniMapObjectLayer);
                    _shape.bringToFront();
                }
                _camCounts[camPos] = (_camCounts[camPos] || 0) + 1;
            });
        };
        // yaw EFFECTIF (camGeo : ⚑ measured_camera_yaw compris), pas la saisie brute
        if (topDown360) Object.keys(camYaw).forEach(cp => _drawCam(cp, camGeo[cp].yaw));
        else _drawCam('front', camGeo.front.yaw);
        // Badge d'état : rend VÉRIFIABLE l'effet réel des boutons (360°/Préd/garés) —
        // l'utilisateur doutait de boutons morts faute de retour visuel. Audit 2026-07-16.
        _setTopDownStatus(
            `360° ${topDown360 ? 'ON' : 'OFF'} · Préd ${usePrediction ? 'ON' : 'OFF'}`
            + (hideParked ? ' · garés masqués' : '')
            + ' · objets: ' + (Object.keys(_camCounts).map(c => `${c[0].toUpperCase()}${_camCounts[c]}`).join(' ') || '0'));
        // Purge des traces d'objets non vus cette frame (borne la mémoire).
        for (const k of topDownTrails.keys()) if (!seen.has(k)) topDownTrails.delete(k);
        // (Recentrage auto déplacé dans updateMiniMapShuttle → suivi à tout zoom.)
    }

    // Highlight the GPS segment corresponding to the pass that contains
    // currentTime. The segment is rendered ON TOP of the base polyline in the
    // pass's distinct colour, so the user can visually identify the active
    // passage even when several passages overlap geographically.
    //
    // Only rebuilds the polyline when the active pass *changes* — without this
    // throttling the rAF loop calls it 60×/sec which churns the DOM and steals
    // budget from the per-camera drift correction (the front video can fall
    // out of sync with rear/left/right).
    function updateMiniMapPassHighlight(currentTime) {
        if (!miniMap || !cachedGpsTrack.length) return;

        const w = (intersectionWindows || []).find(
            x => x.t_enter <= currentTime && currentTime <= x.t_exit
        );
        const newIdx = w ? (w._passIdx != null ? w._passIdx : -1) : -1;
        if (newIdx === miniMapHighlightedPassIdx) return;
        miniMapHighlightedPassIdx = newIdx;

        if (miniMapPassHighlight) {
            miniMap.removeLayer(miniMapPassHighlight);
            miniMapPassHighlight = null;
        }

        if (!w) return;

        // Fenêtres en temps VIDÉO (`window_recompute`), trace en temps GPS : convertir les bornes,
        // sinon on surligne un tronçon décalé d'environ 20 s de trajet.
        const g0 = w.t_enter * gpsTimeScale + gpsOffset(), g1 = w.t_exit * gpsTimeScale + gpsOffset();
        const segment = cachedGpsTrack
            .filter(p => p.ts >= g0 && p.ts <= g1)
            .map(p => { const c = antennaCorrect(p); return [c.lat, c.lon]; });

        if (segment.length >= 2) {
            miniMapPassHighlight = L.polyline(segment, {
                color: w._color || '#ffc107',
                weight: 5,
                opacity: 0.9,
            }).addTo(miniMap);
            if (miniMapShuttleMarker) miniMapShuttleMarker.bringToFront();
        }
    }

    // Click on map: snap to the spatially-closest GPS sample and seek there.
    // We do NOT prefer the temporal-closest among multiple matches: when the
    // shuttle drives the same road both ways, picking by time can land on the
    // OTHER direction's parallel-offset trace (apparent 50-80m miss). Spatial
    // closeness honours the click; the dropdown still lets the user pick a
    // specific passage when they want it.
    function handleMiniMapClick(lat, lng) {
        if (!cachedGpsTrack.length) return;

        const SNAP_THRESHOLD_M = 80;  // off-track clicks ignored
        const dToM = (a, b) => {
            const R = 6371000;
            const phi1 = a.lat * Math.PI / 180, phi2 = b.lat * Math.PI / 180;
            const dphi = (b.lat - a.lat) * Math.PI / 180;
            const dlam = (b.lon - a.lon) * Math.PI / 180;
            const x = Math.sin(dphi / 2) ** 2 +
                      Math.cos(phi1) * Math.cos(phi2) * Math.sin(dlam / 2) ** 2;
            return 2 * R * Math.asin(Math.sqrt(x));
        };

        // On s'accroche au tracé DESSINÉ (centre véhicule, `antennaCorrect`), pas au point GPS
        // brut (l'antenne, ~1 m à côté) : c'est sur le tracé que l'utilisateur clique.
        const click = { lat, lon: lng };
        let best = null, bestPt = null, bestD = Infinity;
        for (const p of cachedGpsTrack) {
            const c = antennaCorrect(p);
            const d = dToM(c, click);
            if (d < bestD) { bestD = d; best = p; bestPt = c; }
        }
        if (!best || bestD > SNAP_THRESHOLD_M) return;

        // Visual feedback
        if (miniMapClickMarker) miniMap.removeLayer(miniMapClickMarker);
        miniMapClickMarker = L.circleMarker([bestPt.lat, bestPt.lon], {
            radius: 9, color: '#0dcaf0', weight: 3, fillColor: 'transparent',
        }).addTo(miniMap);

        // `best.ts` est un temps GPS ; la lecture, la barre et la pose navette parlent en temps
        // VIDÉO (t_gps = t_vidéo × gpsTimeScale + gpsTimeOffset). Passer le temps GPS tel quel
        // décalait la navette d'environ 20 s de trajet (jusqu'à plusieurs minutes en fin de
        // session) : `findGpsAtTime` le reconvertissait une seconde fois.
        const tVideo = gpsToVideoTime(best.ts);
        syncSeek(tVideo);
        updateMiniMapShuttle(tVideo);
        updatePassInfo(tVideo);
    }

    // Inverse de `t_gps = t_vidéo × gpsTimeScale + gpsOffset()` (cf. `findGpsAtTime`).
    function gpsToVideoTime(tGps) {
        return (tGps - gpsOffset()) / (gpsTimeScale || 1);
    }

    // Update the right-panel info box to show details of the current pass
    function updatePassInfo(currentTime) {
        const box = document.getElementById('camAnalyzerPassInfo');
        if (!box || !intersectionWindows.length) {
            if (box) box.style.display = 'none';
            return;
        }
        // Find the pass whose [t_enter, t_exit] contains currentTime
        const w = intersectionWindows.find(x => x.t_enter <= currentTime && currentTime <= x.t_exit);
        if (!w) { box.style.display = 'none'; return; }

        box.style.display = '';
        // Border colour matches the pass colour for cross-reference with map +
        // seek bar markers
        if (w._color) box.style.borderLeft = `4px solid ${w._color}`;
        document.getElementById('passInfoTitle').textContent =
            `Passage #${(w._passIdx || 0) + 1} — ${w.name}`;
        document.getElementById('passInfoTime').textContent =
            `${formatTime(w.t_enter)} → ${formatTime(w.t_exit)} (closest @ ${formatTime(w.t_closest || (w.t_enter + w.t_exit) / 2)})`;
        document.getElementById('passInfoDistance').textContent =
            w.min_distance_m != null ? `Distance min : ${w.min_distance_m} m` : '';
        document.getElementById('passInfoBearing').textContent =
            w.bearing_deg != null ? `Cap entrée : ${Math.round(w.bearing_deg)}° ${bearingToCardinal(w.bearing_deg)}` : '';
    }

    // Toggle the sticky bottom bar based on whether any of its children are visible
    function updateStickyBarVisibility() {
        const sticky = document.getElementById('stickyBottomBar');
        if (!sticky) return;
        const childrenVisible = ['playbackControls', 'proximityTimeline', 'analysisProgress']
            .map(id => document.getElementById(id))
            .some(el => el && el.style.display !== 'none');
        sticky.style.display = childrenVisible ? '' : 'none';
    }

    // =========================================================================
    // Intersection windows — markers + jump dropdown
    // =========================================================================

    let intersectionWindows = [];

    function bearingToCardinal(deg) {
        if (deg === null || deg === undefined) return '';
        const dirs = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
        const idx = Math.round(((deg % 360) + 360) % 360 / 45) % 8;
        return dirs[idx];
    }

    // Distinct colour for each pass — golden-angle hue rotation gives perceptually
    // separated colours regardless of N. Saturation/lightness tuned for the dark
    // theme.
    function passColor(idx, total) {
        const hue = (idx * 137.508) % 360;  // golden angle
        return `hsl(${hue.toFixed(0)}, 70%, 58%)`;
    }

    function annotateWindowsWithDirection(windows) {
        // Sort by t_enter, then group by intersection name and label sens A / sens B / ...
        // Also assign a global _passIdx by t_enter (chronological order across all
        // intersections) for display in the right-panel info box, and a unique
        // _color used by the seek-bar markers, the dropdown chips, and the map
        // highlight overlay.
        const grouped = new Map();
        windows.forEach((w, i) => {
            const key = w.name || '?';
            if (!grouped.has(key)) grouped.set(key, []);
            grouped.get(key).push({ ...w, _origIdx: i });
        });
        const annotated = new Array(windows.length);
        const labels = ['A', 'B', 'C', 'D'];
        grouped.forEach(group => {
            group.sort((a, b) => a.t_enter - b.t_enter);
            group.forEach((w, i) => {
                annotated[w._origIdx] = { ...w, _sens: labels[i] || String(i + 1) };
            });
        });
        // Global chronological index + colour
        const sortedByTime = annotated
            .map((w, i) => ({ w, i }))
            .sort((a, b) => a.w.t_enter - b.w.t_enter);
        const total = sortedByTime.length;
        sortedByTime.forEach(({ w, i }, idx) => {
            annotated[i]._passIdx = idx;
            annotated[i]._color = passColor(idx, total);
        });
        return annotated;
    }

    function renderIntersectionWindows(windows) {
        intersectionWindows = Array.isArray(windows) ? annotateWindowsWithDirection(windows) : [];

        const seekOverlay = document.getElementById('seekIntersectionMarkers');
        const tlOverlay = document.getElementById('timelineIntersectionMarkers');
        const jumpSelect = document.getElementById('intersectionJumpSelect');

        if (seekOverlay) seekOverlay.innerHTML = '';
        if (tlOverlay) tlOverlay.innerHTML = '';
        if (jumpSelect) {
            // Remove all children except the placeholder option
            while (jumpSelect.lastChild && jumpSelect.lastChild !== jumpSelect.firstChild) {
                jumpSelect.removeChild(jumpSelect.lastChild);
            }
        }

        if (!intersectionWindows.length || maxDuration <= 0) {
            if (jumpSelect) jumpSelect.style.display = 'none';
            return;
        }

        // Render markers on both timelines, each pass coloured distinctly so
        // it can be cross-referenced with the map polyline highlight and the
        // dropdown chip.
        intersectionWindows.forEach((w) => {
            const startPct = Math.max(0, Math.min(100, (w.t_enter / maxDuration) * 100));
            const widthPct = Math.max(0.3, Math.min(100 - startPct, ((w.t_exit - w.t_enter) / maxDuration) * 100));
            const color = w._color || '#ffc107';

            if (seekOverlay) {
                const m = document.createElement('div');
                m.style.cssText = `position:absolute; top:0; bottom:0; left:${startPct}%; width:${widthPct}%;
                                   background:${color}; border-radius:2px;`;
                m.title = `#${(w._passIdx || 0) + 1} ${w.name} — sens ${w._sens} — ${formatTime(w.t_enter)} → ${formatTime(w.t_exit)}`;
                seekOverlay.appendChild(m);
            }

            if (tlOverlay) {
                const m = document.createElement('div');
                m.style.cssText = `position:absolute; top:0; bottom:0; left:${startPct}%; width:${widthPct}%;
                                   border:2px solid ${color}; border-radius:3px; box-sizing:border-box;
                                   background:${color}33;`;
                m.title = `#${(w._passIdx || 0) + 1} ${w.name} — sens ${w._sens}`;
                tlOverlay.appendChild(m);
            }
        });

        // Dropdown: group by intersection name with <optgroup> for navigability
        if (jumpSelect) {
            const byName = new Map();
            intersectionWindows.forEach((w) => {
                if (!byName.has(w.name)) byName.set(w.name, []);
                byName.get(w.name).push(w);
            });

            byName.forEach((group, name) => {
                group.sort((a, b) => a.t_enter - b.t_enter);
                const og = document.createElement('optgroup');
                og.label = `${name} — ${group.length} passage${group.length > 1 ? 's' : ''}`;
                group.forEach((w, i) => {
                    const opt = document.createElement('option');
                    // Use t_closest for the seek target — feels more natural
                    // than t_enter (jumps right to the moment of pass)
                    opt.value = String(w.t_closest != null ? w.t_closest : w.t_enter);
                    const cardinal = bearingToCardinal(w.bearing_deg);
                    const bearingTxt = w.bearing_deg !== null && w.bearing_deg !== undefined
                        ? `${Math.round(w.bearing_deg)}° ${cardinal}`
                        : `sens ${w._sens}`;
                    // Coloured Unicode square as a chip prefix — matches the
                    // pass colour on the seek bar and the map highlight.
                    opt.textContent = `■ #${(w._passIdx || 0) + 1} ${bearingTxt} @ ${formatTime(w.t_enter)}`;
                    if (w._color) opt.style.color = w._color;
                    og.appendChild(opt);
                });
                jumpSelect.appendChild(og);
            });

            jumpSelect.style.display = '';
        }
    }

    // =========================================================================
    // Export (Phase 3)
    // =========================================================================

    function exportDetectionsCsv() {
        if (!currentSessionId) return;
        window.location.href = `${config.urls.exportDetections}${currentSessionId}/export/detections/`;
    }

    function exportSessionJson() {
        if (!currentSessionId) return;
        window.location.href = `${config.urls.exportJson}${currentSessionId}/export/json/`;
    }

    function exportSegmentsCsv() {
        if (!currentSessionId) return;
        window.location.href = `${config.urls.exportSegments}${currentSessionId}/export/segments/`;
    }

    function initExportButtons() {
        const csvBtn = document.getElementById('exportCsvBtn');
        const jsonBtn = document.getElementById('exportJsonBtn');
        const segBtn = document.getElementById('exportSegmentsBtn');
        if (csvBtn) csvBtn.addEventListener('click', exportDetectionsCsv);
        if (jsonBtn) jsonBtn.addEventListener('click', exportSessionJson);
        if (segBtn) segBtn.addEventListener('click', exportSegmentsCsv);
    }

    // =========================================================================
    // Analytics & Charts (Phase 3)
    // =========================================================================

    const cameraColors = {
        front: '#4488ff',
        rear: '#ff4444',
        left: '#00cc88',
        right: '#ffaa00',
    };

    async function loadAnalytics(sessionId) {
        try {
            const resp = await fetch(`${config.urls.getAnalytics}${sessionId}/analytics/`);
            const data = await resp.json();

            if (data.proximity_timeline && data.proximity_timeline.timestamps && data.proximity_timeline.timestamps.length > 0) {
                renderProximityChart(data.proximity_timeline);
            }

            if (data.class_distribution && Object.keys(data.class_distribution).length > 0) {
                renderClassChart(data.class_distribution);
            }

            loadSegments(sessionId);

            const analyticsSection = document.getElementById('analyticsSection');
            if (analyticsSection) analyticsSection.style.display = '';
        } catch (e) {
            console.error('Error loading analytics:', e);
        }
    }

    function renderProximityChart(timelineData) {
        if (proximityChart) { proximityChart.destroy(); proximityChart = null; }

        const canvas = document.getElementById('proximityChart');
        if (!canvas) return;

        const datasets = [];
        for (const [pos, values] of Object.entries(timelineData.series || {})) {
            datasets.push({
                label: getPositionLabel(pos),
                data: values,
                borderColor: cameraColors[pos] || '#888',
                backgroundColor: (cameraColors[pos] || '#888') + '20',
                borderWidth: 1.5,
                pointRadius: 0,
                fill: true,
                tension: 0.3,
            });
        }

        proximityChart = new Chart(canvas, {
            type: 'line',
            data: {
                labels: timelineData.timestamps.map(t => formatTime(t)),
                datasets: datasets,
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: { mode: 'index', intersect: false },
                plugins: {
                    title: {
                        display: true,
                        text: 'Proximité temporelle',
                        color: '#ccc',
                        font: { size: 13 },
                    },
                    legend: {
                        labels: { color: '#aaa', boxWidth: 12, font: { size: 11 } },
                    },
                },
                scales: {
                    x: {
                        ticks: {
                            color: '#888',
                            maxTicksLimit: 20,
                            font: { size: 10 },
                        },
                        grid: { color: '#333' },
                    },
                    y: {
                        min: 0,
                        max: 1,
                        ticks: {
                            color: '#888',
                            font: { size: 10 },
                            callback: v => `${(v * 100).toFixed(0)}%`,
                        },
                        grid: { color: '#333' },
                        title: {
                            display: true,
                            text: 'Proximité',
                            color: '#aaa',
                            font: { size: 11 },
                        },
                    },
                },
                onClick: (evt, elements) => {
                    if (elements.length > 0) {
                        const idx = elements[0].index;
                        const time = timelineData.timestamps[idx];
                        if (time != null) syncSeek(time);
                    }
                },
            },
        });
    }

    // Les colonnes du panneau « Affichage » : les familles d'objets que la session porte — celles de sa
    // répartition par classe, et les marquages au sol, qu'elle ne compte pas (lus des détections).
    function refreshOverlayFamilies() {
        if (!overlayPanel) return;
        const marked = positions.some(pos => detectionData[pos] && detectionData[pos].frames.some(
            fr => (fr.detections || []).some(d => d.type === 'sam3_marking')));
        overlayPanel.setFamilies(marked ? sessionFamilies.concat(MARKING_FAMILY) : sessionFamilies);
    }

    function renderClassChart(classData) {
        if (classChart) { classChart.destroy(); classChart = null; }

        const canvas = document.getElementById('classChart');
        if (!canvas) return;

        // Ne garder que les usagers de la route (les faux positifs COCO et les
        // masques route `lane`/`drivable area` sont écartés de la répartition).
        const roadEntries = Object.entries(classData)
            .filter(([cls]) => ROAD_USER_CLASSES.has(cls.toLowerCase()))
            .sort((a, b) => b[1] - a[1]);
        const hiddenCount = Object.entries(classData)
            .filter(([cls]) => !ROAD_USER_CLASSES.has(cls.toLowerCase()))
            .reduce((s, [, n]) => s + n, 0);

        // Init des classes visibles en overlay = usagers présents (1re fois).
        if (overlayVisibleClasses === null) {
            overlayVisibleClasses = new Set(roadEntries.map(([cls]) => cls.toLowerCase()));
        }
        if (window.WamaOverlayLayers)
            sessionFamilies = window.WamaOverlayLayers.familiesIn(
                roadEntries.map(([cls]) => ({ class_name: cls })));
        refreshOverlayFamilies();

        const labels = roadEntries.map(([cls]) => cls);
        const values = roadEntries.map(([, n]) => n);
        const colors = labels.map(cls => classColors[cls] || defaultColor);

        classChart = new Chart(canvas, {
            type: 'doughnut',
            data: {
                labels: labels,
                datasets: [{
                    data: values,
                    backgroundColor: colors.map(c => c + 'cc'),
                    borderColor: colors,
                    borderWidth: 1,
                }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    title: {
                        display: true,
                        text: 'Usagers de la route' + (hiddenCount ? `  (+${hiddenCount} hors-scope masqués)` : ''),
                        color: '#ccc',
                        font: { size: 13 },
                    },
                    legend: {
                        position: 'bottom',
                        labels: {
                            color: '#aaa',
                            boxWidth: 10,
                            font: { size: 10 },
                            padding: 8,
                        },
                        // La légende EST le filtre overlay : cliquer une classe la
                        // masque à la fois dans le camembert ET dans l'overlay vidéo.
                        onClick: (e, legendItem, legend) => {
                            const ci = legend.chart;
                            ci.toggleDataVisibility(legendItem.index);
                            ci.update();
                            const cls = (legendItem.text || '').toLowerCase();
                            if (overlayVisibleClasses.has(cls)) overlayVisibleClasses.delete(cls);
                            else overlayVisibleClasses.add(cls);
                            const t = parseFloat(syncSeekBar.value) || 0;
                            updateDetectionOverlay(t);
                        },
                    },
                },
            },
        });
    }

    // RÉSULTATS EN TUILES (2026-12-16, demande de Fabien) : chaque ligne des trois exports CSV —
    // insertions par véhicule, dépassements, segments — est UNE tuile de registre (`.wama-cat-card`),
    // gouvernée par la barre commune déclarée dans `utils/result_list.py` (bascules « Fichier »
    // cumulables, facettes, tri, recherche, disposition, compteur). Plus rien n'est écarté à
    // l'affichage : ce qui l'était (présents sans insertion, segments hors intérêt) est une valeur de
    // facette, et chaque bouton de fichier compte exactement les lignes du fichier qu'il nomme. Le
    // contenu de chaque tuile est celui de l'ancienne ligne ; un clic va toujours à son instant.
    async function loadSegments(sessionId) {
        const segmentsList = document.getElementById('segmentsList');
        if (!segmentsList) return;
        segmentsList.classList.add('wama-cat-grid', 'cam-results-grid');

        try {
            const [resp, tables] = await Promise.all([
                fetch(`${config.urls.getSegments}${sessionId}/segments/`),
                fetch(`${config.urls.getSegments}${sessionId}/vehicle-tables/`).then(r => r.json()).catch(() => null),
            ]);
            const data = await resp.json();
            if (sessionId !== currentSessionId) return;     // une autre session a été ouverte entretemps
            const segments = data.segments || [];
            const tiles = renderVehicleTables(tables) + renderSegmentTiles(segments);
            focusVehicle = null;                            // la tuile choisie n'existe plus
            segmentsList.innerHTML = tiles || '<div class="text-secondary small">Aucun résultat</div>';
            bindSeekChips(segmentsList);
            bindResultKeys(segmentsList);
            const bar = document.querySelector('#camResultsBar [data-wama-filter-bar]');
            if (bar && window.WamaFilterBar) window.WamaFilterBar.refresh(bar);
        } catch (e) {
            console.error('Error loading segments:', e);
            segmentsList.innerHTML = '<div class="text-danger small">Erreur chargement segments</div>';
        }
    }

    // Le CLAVIER des résultats (2026-12-16, Fabien) : les flèches et leurs combinaisons balaient les
    // tuiles comme dans les registres — la brique commune `WamaInspector.bindCardKeys`, mêmes touches
    // que la sélection d'une file (réglables au même endroit). Choisir une tuile y place la vidéo.
    // Elles ont la main après un clic dans la liste ; un clic sur le lecteur rend ←/→ à l'image par
    // image et Espace à lecture/pause (Espace n'est pas pris par la liste). Monté une fois.
    let resultKeys = null;
    function bindResultKeys(list) {
        if (resultKeys || !window.WamaInspector || !WamaInspector.bindCardKeys) return;
        resultKeys = WamaInspector.bindCardKeys({
            container: list, cardSelector: '.cam-result',
            // La tuile choisie comme dans les registres (`.wama-cat-card` + `wama-cat-active`,
            // `common/_inspector_registre.html`) — revérification du 2026-12-17.
            highlightClass: 'wama-cat-active',
            onSelect: (el) => {
                setFocusFromTile(el);
                const t = parseFloat(el.dataset.start);
                if (!isNaN(t)) syncSeek(t);
            },
            // Échap : plus de tuile choisie, plus de véhicule mis en avant (l'image se redessine).
            onDeselect: () => { setFocusFromTile(null); syncSeek(parseFloat(syncSeekBar.value) || 0); },
            // Tab / Maj+Tab : les repères de la tuile choisie (t0, t1, t2… — leurs puces), comme un clic
            // sur la puce (2026-12-17, décision de Fabien : un combo pour les événements d'une card).
            marks: '.segment-tmark',
            onMark: (el, chip) => {
                setFocusFromTile(el);
                const t = parseFloat(chip.dataset.seek);
                if (!isNaN(t)) syncSeek(t);
            },
        });
    }

    /** Le véhicule mis en avant : celui de la tuile `el` (ses `data-gid` / `data-cam` + `data-track`),
     *  aucun pour `null` ou une tuile qui n'en désigne pas (un segment de proximité). */
    function setFocusFromTile(el) {
        const d = el ? el.dataset : {};
        const gid = d.gid != null ? Number(d.gid) : null;
        const track = d.track != null ? Number(d.track) : null;
        focusVehicle = gid != null ? { gid }
            : (track != null && d.cam ? { cam: d.cam, track, seenGid: null } : null);
    }

    /** Cette détection est-elle le véhicule mis en avant ? null quand rien n'est choisi (tout se
     *  dessine comme avant), sinon vrai / faux. Un segment désigne son véhicule par l'id de SA
     *  caméra ; l'id global appris là le fait reconnaître sur les autres vues et la vue de dessus. */
    function focusMatch(det, cam) {
        const f = focusVehicle;
        if (!f) return null;
        const g = det.global_track_id;
        if (f.gid != null) return g === f.gid;
        if (cam === f.cam && det.track_id === f.track) {
            if (g != null) f.seenGid = g;
            return true;
        }
        return f.seenGid != null && g === f.seenGid;
    }

    /** Le halo du véhicule mis en avant dans une vue caméra : un liseré blanc bordé de sombre, lisible
     *  sur toute image et distinct des couleurs de classe — rien à lire de plus que son étiquette. */
    function drawFocusRing(ctx, x, y, w, h) {
        ctx.save();
        ctx.globalAlpha = 1;
        ctx.setLineDash([]);
        ctx.lineWidth = 5; ctx.strokeStyle = 'rgba(0, 0, 0, 0.65)';
        ctx.strokeRect(x - 5, y - 5, w + 10, h + 10);
        ctx.lineWidth = 2; ctx.strokeStyle = '#ffffff';
        ctx.strokeRect(x - 5, y - 5, w + 10, h + 10);
        ctx.restore();
    }

    /** Une tuile de résultat : attributs de facette (`data-f-*`) et de tri (`data-s-*`) lus par la barre
     *  commune ; une valeur absente n'écrit pas d'attribut (la barre la range en dernier au tri). */
    function resultTile({ file, nature, cls, inter, pertinence, start, sort, body, gid, cam, track }) {
        const attr = (k, v) => (v == null || v === '') ? '' : ` ${k}="${escapeHtml(String(v)).replace(/"/g, '&quot;')}"`;
        const sorts = Object.entries(sort || {}).map(([k, v]) => attr(`data-s-${k}`, v)).join('');
        return `<div class="wama-cat-card segment-item cam-result" data-start="${start ?? 0}"`
            + attr('data-f-fichier', file) + attr('data-f-nature', nature) + attr('data-f-classe', cls)
            + attr('data-f-intersection', inter) + attr('data-f-pertinence', pertinence)
            + attr('data-gid', gid) + attr('data-cam', cam) + attr('data-track', track)
            + `${sorts}>${body}</div>`;
    }

    /** Les segments temporels (export « Segments (CSV) », une ligne par segment) — même contenu que
     *  l'ancienne liste ; « hors intérêt » est désormais une valeur de la facette Pertinence. */
    function renderSegmentTiles(segments) {
        // Chips t0/t1/t2 cliquables (repositionnent la timeline)
        const timeChip = (label, t, title) => (t == null) ? '' :
            `<span class="segment-tmark badge bg-body border border-secondary me-1"
                   data-seek="${t}" title="${title}" style="cursor:pointer;">
                ${label} ${formatTime(t)}</span>`;
        return segments.map(seg => {
            const meta = seg.metadata || {};
            return resultTile({
                file: 'segments', nature: seg.type_display,
                cls: meta.vehicle_class || meta.class_name || meta.dominant_class,
                inter: meta.intersection_name,
                pertinence: meta.of_interest === false ? 'hors intérêt' : 'pertinent',
                start: seg.start_time, cam: seg.camera_position, track: meta.track_id,
                sort: { t: seg.start_time, duree: seg.duration },
                body: segmentTileBody(seg, timeChip),
            });
        }).join('');
    }

    function segmentTileBody(seg, timeChip) {
                const meta = seg.metadata || {};
                const isIntersection = (seg.type === 'insertion_front' || seg.type === 'intersection_stop');
                let details = '';
                if (seg.type === 'close_following') {
                    details = `Proximité max: ${((meta.max_proximity || 0) * 100).toFixed(0)}%`;
                    if (meta.dominant_class) details += ` | Classe: ${meta.dominant_class}`;
                } else if (seg.type === 'overtaking') {
                    details = `Direction: ${meta.direction === 'left_to_right' ? '→' : '←'}`;
                    if (meta.class_name) details += ` | ${meta.class_name}`;
                } else if (seg.type === 'crossing') {
                    if (meta.class_name) details = `Classe: ${meta.class_name}`;
                } else if (isIntersection) {
                    const bits = [];
                    if (meta.vehicle_class) bits.push(meta.vehicle_class);
                    if (meta.event_type) bits.push(meta.event_type === 'insertion' ? 'insertion' : 'attente');
                    if (meta.intersection_name) bits.push(meta.intersection_name);
                    details = bits.join(' | ');
                }

                const camLabel = seg.camera_position ? getPositionLabel(seg.camera_position) : '';
                const tmarks = isIntersection ? `
                    <div class="mt-1">
                        ${timeChip('t0', meta.t0, "Entrée dans la zone")}
                        ${timeChip('t1', meta.t1, "Début de mouvement / insertion")}
                        ${timeChip('t2', meta.t2, "Insertion complète")}
                    </div>` : '';

                return `
                        <div class="d-flex align-items-center gap-2">
                            <span class="segment-badge ${seg.type}">${seg.type_display}</span>
                            ${camLabel ? `<span class="small text-secondary">${camLabel}</span>` : ''}
                            ${meta.of_interest === false ? '<span class="small text-secondary">hors intérêt</span>' : ''}
                            <span class="small text-body-emphasis ms-auto">
                                ${formatTime(seg.start_time)} → ${formatTime(seg.end_time)}
                                <span class="text-secondary">(${seg.duration.toFixed(1)}s)</span>
                            </span>
                        </div>
                        ${details ? `<div class="small text-secondary mt-1">${details}</div>` : ''}
                        ${tmarks}`;
    }

    // Clic ligne → seek au début ; clic chip t0/t1/t2 → seek au repère
    function bindSeekChips(root) {
        root.querySelectorAll('.segment-tmark').forEach(chip => {
            chip.addEventListener('click', (e) => {
                e.stopPropagation();
                setFocusFromTile(chip.closest('.cam-result'));
                const t = parseFloat(chip.dataset.seek);
                if (!isNaN(t)) syncSeek(t);
            });
        });
        root.querySelectorAll('.segment-item').forEach(item => {
            item.addEventListener('click', () => {
                setFocusFromTile(item);
                const startTime = parseFloat(item.dataset.start);
                if (!isNaN(startTime)) syncSeek(startTime);
            });
        });
    }

    // Tableaux PAR VÉHICULE (2026-10-29, passe « Tableaux par véhicule ») : insertions aux intersections
    // et dépassements — une tuile par ligne des exports CSV, TOUTES les lignes (2026-12-16 : les présents
    // sans insertion, qui n'étaient que comptés, sont des tuiles de nature « Présent sans insertion »).
    function renderVehicleTables(tables) {
        if (!tables || !tables.available) return '';
        const chip = (label, t, title) => (t == null) ? '' :
            `<span class="segment-tmark badge bg-body border border-secondary me-1"
                   data-seek="${t}" title="${title}" style="cursor:pointer;">${label} ${formatTime(t)}</span>`;
        const num = (v, unit, k = 1) => (v == null) ? '–' : `${Number(v).toFixed(k)} ${unit}`;
        const yes = v => v ? 'oui' : 'non';
        const span = (a, b) => (a == null || b == null) ? null : Math.round((b - a) * 100) / 100;
        const insTiles = (tables.insertions || []).map(r => {
            const nature = !r.inserted ? 'Présent sans insertion'
                : (r.before_shuttle ? 'Insertion avant la navette' : 'Insertion après la navette');
            const lanes = [r.shuttle_lane ? 'voie navette' : '', r.opposite_lane ? 'voie opposée' : '']
                .filter(Boolean).join(' + ');
            return resultTile({
                file: 'insertions', nature, cls: r.class_name, inter: r.intersection, pertinence: 'pertinent',
                start: r.t1_s ?? r.first_seen_s, gid: r.id,
                sort: { t: r.first_seen_s, vehicule: Number(r.id), dmin: r.dmin_m, ttc: r.ttc_min_s,
                        pet: r.pet_s, vmax: r.vmax_kmh, duree: span(r.first_seen_s, r.last_seen_s) },
                body: `
                <div class="d-flex align-items-center gap-2">
                    <span class="segment-badge insertion_front">G${r.id}</span>
                    <span class="small text-secondary">${escapeHtml(r.intersection || '')} · passage ${r.window_idx}</span>
                    <span class="small text-body-emphasis ms-auto">${r.inserted ? (r.before_shuttle ? 'avant' : 'après') + ' la navette' : 'sans insertion'}</span>
                </div>
                <div class="small text-secondary mt-1">
                    ${escapeHtml(r.class_name || '')}${lanes ? ' · ' + lanes : ''}
                    · dmin ${num(r.dmin_m, 'm')} · vmax ${num(r.vmax_kmh, 'km/h', 0)}
                    · TTC ${num(r.ttc_min_s, 's')} · PET ${num(r.pet_s, 's')}
                    · arrière ${yes(r.rear_present)}${r.rear_present ? ` (${num(r.rear_min_gap_m, 'm')})` : ''}
                </div>
                <div class="mt-1">
                    ${chip('t0', r.t0_s, 'Premier mouvement')}
                    ${chip('t1', r.t1_s, 'Entrée dans la voie')}
                    ${chip('t2', r.t2_s, 'Sortie de la voie (' + (r.t2_kind || '') + ')')}
                </div>`,
            });
        }).join('');
        const ovTiles = (tables.overtakes || []).map(r => resultTile({
            file: 'overtakes',
            nature: r.direction === 'vehicle_overtakes_shuttle' ? 'Le véhicule double la navette' : 'La navette double le véhicule',
            cls: r.class_name, inter: r.intersection, pertinence: 'pertinent',
            start: r.t_start_s, gid: r.id,
            sort: { t: r.t_alongside_s, vehicule: Number(r.id), ttc: r.ttc_min_s, vmax: r.vmax_kmh,
                    duree: r.duration_s },
            body: `
                <div class="d-flex align-items-center gap-2">
                    <span class="segment-badge overtaking">G${r.id}</span>
                    <span class="small text-secondary">${r.direction === 'vehicle_overtakes_shuttle' ? 'double la navette' : 'doublé par la navette'}
                        par la ${r.side === 'left' ? 'gauche' : 'droite'}${r.intersection ? ' · ' + escapeHtml(r.intersection) : ''}</span>
                    <span class="small text-body-emphasis ms-auto">${formatTime(r.t_alongside_s)}</span>
                </div>
                <div class="small text-secondary mt-1">
                    ${escapeHtml(r.class_name || '')} · écart latéral ${num(r.lateral_gap_min_m, 'm')} · ${num(r.vehicle_speed_kmh, 'km/h', 0)} contre
                    ${num(r.shuttle_speed_kmh, 'km/h', 0)} · TTC ${num(r.ttc_min_s, 's')}
                    ${r.cut_in ? `· rabattement à ${num(r.cut_in_gap_m, 'm')}` : ''}
                </div>
                <div class="mt-1">
                    ${chip('début', r.t_start_s, 'Derrière la navette')}
                    ${chip('à hauteur', r.t_alongside_s, 'À hauteur de la navette')}
                    ${r.cut_in ? chip('rabattement', r.cut_in_t_s, 'Entre dans la voie de la navette, devant elle') : ''}
                </div>`,
        })).join('');
        return insTiles + ovTiles;
    }

    // =========================================================================
    // Profiles
    // =========================================================================

    function populateModelDropdown() {
        const select = document.getElementById('profileModel');
        select.innerHTML = '<option value="">-- Sélectionner --</option>';

        config.availableModels.forEach(m => {
            const opt = document.createElement('option');
            opt.value = m.path;
            opt.textContent = `${m.name} (${m.task})`;
            select.appendChild(opt);
        });
    }

    function populateClassCheckboxes() {
        const container = document.getElementById('classCheckboxes');
        container.innerHTML = '';

        Object.entries(config.cocoClasses).forEach(([id, name]) => {
            const div = document.createElement('div');
            div.className = 'form-check form-check-inline';
            div.innerHTML = `
                <input class="form-check-input" type="checkbox" id="class_${id}" value="${id}" checked>
                <label class="form-check-label small text-body-emphasis" for="class_${id}">${name} (${id})</label>`;
            container.appendChild(div);
        });
        updateToggleAllBtn();
    }

    function updateToggleAllBtn() {
        const btn = document.getElementById('toggleAllClassesBtn');
        if (!btn) return;
        const checkboxes = document.querySelectorAll('#classCheckboxes input[type="checkbox"]');
        const allChecked = checkboxes.length > 0 && Array.from(checkboxes).every(cb => cb.checked);
        btn.innerHTML = allChecked
            ? '<i class="fas fa-square me-1"></i> Tout désélectionner'
            : '<i class="fas fa-check-square me-1"></i> Tout sélectionner';
    }

    document.getElementById('toggleAllClassesBtn')?.addEventListener('click', function () {
        const checkboxes = document.querySelectorAll('#classCheckboxes input[type="checkbox"]');
        const allChecked = Array.from(checkboxes).every(cb => cb.checked);
        checkboxes.forEach(cb => { cb.checked = !allChecked; });
        updateToggleAllBtn();
    });

    function getSelectedReportType() {
        const checked = document.querySelector('input[name="reportType"]:checked');
        return checked ? checked.value : 'proximity_overtaking';
    }

    function setReportTypeBadge(reportType) {
        const badge = document.getElementById('reportTypeBadge');
        if (!reportType || !profileSelect.value) {
            badge.classList.add('d-none');
            return;
        }
        const labels = {
            'proximity_overtaking': { text: 'Proximité & Dépassements', cls: 'bg-info text-dark' },
            'intersection_insertion': { text: 'Insertions', cls: 'bg-warning text-dark' },
        };
        const def = labels[reportType] || { text: reportType, cls: 'bg-secondary' };
        badge.className = `badge ${def.cls}`;
        badge.title = def.text;
        badge.textContent = def.text;
    }

    // =========================================================================
    // Intersection Management (profile modal)
    // =========================================================================

    let intersections = [];  // [{name, lat, lon, radius_m}, ...]
    let editingIntersectionIdx = null;
    let sam3Prompts = [];  // [{label, prompt, resample_step?, resample_zones?}, ...]

    // ── Mini-map state ────────────────────────────────────────────────────────
    let intersectionMap = null;
    let intersectionMarker = null;
    let intersectionCircle = null;
    let intersectionParkedCircle = null;   // rayon « jamais garé » (bleu), sous le rayon d'analyse
    const _parkedRadiusInput = () => document.getElementById('intParkedRadius');

    function _initIntersectionMap() {
        if (intersectionMap) return;  // already initialized
        intersectionMap = L.map('intersectionMap', { zoomControl: true }).setView([46.5, 2.3], 6);
        addIgnBase(intersectionMap, true);   // ortho IGN (placer une balise au mètre), plan en secours

        // Click on map → place marker + fill fields
        intersectionMap.on('click', (e) => {
            const { lat, lng } = e.latlng;
            _placeIntersectionMarker(lat, lng);
            document.getElementById('intLat').value = lat.toFixed(6);
            document.getElementById('intLon').value = lng.toFixed(6);
        });
    }

    function _placeIntersectionMarker(lat, lng) {
        const radius = parseInt(document.getElementById('intRadius').value) || 100;

        if (intersectionMarker) {
            intersectionMarker.setLatLng([lat, lng]);
        } else {
            intersectionMarker = L.marker([lat, lng], { draggable: true }).addTo(intersectionMap);
            intersectionMarker.on('dragend', (e) => {
                const pos = e.target.getLatLng();
                document.getElementById('intLat').value = pos.lat.toFixed(6);
                document.getElementById('intLon').value = pos.lng.toFixed(6);
                _updateIntersectionCircle(pos.lat, pos.lng);
            });
        }

        _updateIntersectionCircle(lat, lng);
        intersectionMap.setView([lat, lng], Math.max(intersectionMap.getZoom(), 15));
    }

    function _updateIntersectionCircle(lat, lng) {
        const radius = parseInt(document.getElementById('intRadius').value) || 100;
        const parked = parseFloat((_parkedRadiusInput() || {}).value);
        const parkedR = (isFinite(parked) && parked > 0) ? parked : radius;
        if (intersectionParkedCircle) {
            intersectionParkedCircle.setLatLng([lat, lng]);
            intersectionParkedCircle.setRadius(parkedR);
        } else {
            intersectionParkedCircle = L.circle([lat, lng], {
                radius: parkedR, color: '#0dcaf0', fillColor: '#0dcaf0', fillOpacity: 0.10,
                weight: 1.5, dashArray: '4 4', interactive: false,
            }).addTo(intersectionMap);
        }
        if (intersectionCircle) {
            intersectionCircle.setLatLng([lat, lng]);
            intersectionCircle.setRadius(radius);
        } else {
            intersectionCircle = L.circle([lat, lng], {
                radius,
                color: '#f0ad4e',
                fillColor: '#f0ad4e',
                fillOpacity: 0.12,
                weight: 2,
            }).addTo(intersectionMap);
        }
    }

    function _refreshIntersectionMap(lat, lng) {
        // Called after form is visible — initialize map if needed then place marker
        _initIntersectionMap();
        intersectionMap.invalidateSize();
        if (lat !== null && lng !== null && !isNaN(lat) && !isNaN(lng)) {
            _placeIntersectionMarker(lat, lng);
        }
    }

    function renderIntersectionsList() {
        const list = document.getElementById('intersectionsList');
        if (!list) return;
        if (!intersections.length) {
            list.innerHTML = '<div class="text-muted small py-1">Aucune intersection configurée</div>';
            return;
        }
        list.innerHTML = intersections.map((it, idx) => `
            <div class="d-flex align-items-center gap-2 py-1 border-bottom border-secondary">
                <span class="badge bg-warning text-dark">${escapeHtml(it.name)}</span>
                <small class="text-secondary flex-grow-1">${it.lat.toFixed(5)}, ${it.lon.toFixed(5)} &mdash; ${it.radius_m}m${it.parked_radius_m ? ` · garés ${it.parked_radius_m}m` : ''}</small>
                <button class="btn btn-sm btn-outline-secondary py-0 px-1 edit-int-btn" data-idx="${idx}" title="Modifier">
                    <i class="fas fa-pencil-alt"></i>
                </button>
                <button class="btn btn-sm btn-outline-danger py-0 px-1 del-int-btn" data-idx="${idx}" title="Supprimer">
                    <i class="fas fa-times"></i>
                </button>
            </div>
        `).join('');

        list.querySelectorAll('.edit-int-btn').forEach(btn => {
            btn.addEventListener('click', () => openIntersectionForm(parseInt(btn.dataset.idx)));
        });
        list.querySelectorAll('.del-int-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                intersections.splice(parseInt(btn.dataset.idx), 1);
                renderIntersectionsList();
            });
        });
    }

    function openIntersectionForm(idx = null) {
        editingIntersectionIdx = idx;
        const form = document.getElementById('intersectionForm');
        if (!form) return;

        let lat = null, lng = null;
        if (idx !== null && intersections[idx]) {
            const it = intersections[idx];
            document.getElementById('intName').value = it.name;
            document.getElementById('intLat').value = it.lat;
            document.getElementById('intLon').value = it.lon;
            document.getElementById('intRadius').value = it.radius_m;
            if (_parkedRadiusInput()) _parkedRadiusInput().value = it.parked_radius_m || '';
            lat = it.lat;
            lng = it.lon;
        } else {
            document.getElementById('intName').value = '';
            document.getElementById('intLat').value = '';
            document.getElementById('intLon').value = '';
            document.getElementById('intRadius').value = 100;
            if (_parkedRadiusInput()) _parkedRadiusInput().value = '';
            // Remove existing marker/circle for a fresh form
            if (intersectionMarker) { intersectionMarker.remove(); intersectionMarker = null; }
            if (intersectionCircle) { intersectionCircle.remove(); intersectionCircle = null; }
            if (intersectionParkedCircle) { intersectionParkedCircle.remove(); intersectionParkedCircle = null; }
        }
        form.style.display = '';

        // Let the DOM render before initializing/refreshing the map
        requestAnimationFrame(() => _refreshIntersectionMap(lat, lng));
    }

    function saveIntersection() {
        const name = document.getElementById('intName').value.trim();
        const lat = parseFloat(document.getElementById('intLat').value);
        const lon = parseFloat(document.getElementById('intLon').value);
        const radius = parseInt(document.getElementById('intRadius').value) || 100;

        if (!name || isNaN(lat) || isNaN(lon)) {
            alert('Nom, latitude et longitude requis');
            return;
        }
        // Les autres clés de l'intersection sont GARDÉES (le rayon d'intérêt `interest_radius_m`
        // était perdu à chaque édition, cette ligne ne connaissant que quatre clés).
        const prev = (editingIntersectionIdx !== null && intersections[editingIntersectionIdx]) || {};
        const entry = { ...prev, name, lat, lon, radius_m: radius };
        // Rayon « jamais garé » (2026-10-13) : vide = le rayon d'analyse (`parked_radius_m` absent)
        if (_parkedRadiusInput()) {
            const parked = parseFloat(_parkedRadiusInput().value);
            if (isFinite(parked) && parked > 0) entry.parked_radius_m = parked;
            else delete entry.parked_radius_m;
        }
        if (editingIntersectionIdx !== null) {
            intersections[editingIntersectionIdx] = entry;
        } else {
            intersections.push(entry);
        }
        editingIntersectionIdx = null;
        document.getElementById('intersectionForm').style.display = 'none';
        if (intersectionMarker) { intersectionMarker.remove(); intersectionMarker = null; }
        if (intersectionCircle) { intersectionCircle.remove(); intersectionCircle = null; }
        if (intersectionParkedCircle) { intersectionParkedCircle.remove(); intersectionParkedCircle = null; }
        renderIntersectionsList();
    }

    function toggleIntersectionSection(reportType) {
        const section = document.getElementById('intersectionsSection');
        if (section) {
            section.style.display = reportType === 'intersection_insertion' ? '' : 'none';
        }
    }

    // ── SAM3 Phase Avancée ────────────────────────────────────────────────────

    function renderSam3PromptsList() {
        const container = document.getElementById('sam3PromptsList');
        if (!container) return;
        if (!sam3Prompts.length) {
            container.innerHTML = '<div class="text-secondary small fst-italic">Aucun prompt — utilise les défauts (ligne de stop + passage piéton).</div>';
            return;
        }
        container.innerHTML = sam3Prompts.map((p, i) => `
            <div class="d-flex align-items-center gap-1 mb-1">
                <input type="text" class="form-control form-control-sm bg-body text-body-emphasis border-secondary flex-shrink-0"
                       style="width:90px;" value="${p.label}" placeholder="label"
                       onchange="(function(el){
                           const idx = ${i};
                           window._sam3LabelChange && window._sam3LabelChange(idx, el.value);
                       })(this)">
                <input type="text" class="form-control form-control-sm bg-body text-body-emphasis border-secondary"
                       value="${p.prompt}" placeholder="texte pour SAM3..."
                       onchange="(function(el){
                           const idx = ${i};
                           window._sam3PromptChange && window._sam3PromptChange(idx, el.value);
                       })(this)">
                <input type="number" min="1" step="1" class="form-control form-control-sm bg-body text-body-emphasis border-secondary flex-shrink-0"
                       style="width:62px;" value="${p.resample_step || ''}" placeholder="1/N"
                       title="Reprise dans ses zones : une image sur N de la vidéo source (1 = toutes). Vide = pas de reprise — la ligne n'est segmentée qu'à la cadence SAM3. Une image reprise interroge toutes les lignes."
                       onchange="window._sam3FieldChange && window._sam3FieldChange(${i}, 'resample_step', parseInt(this.value, 10) || null)">
                ${['detected', 'map'].map(z => `
                <div class="form-check form-check-inline mb-0 me-0 small" title="${z === 'detected'
                        ? 'Zones de reprise : là où la segmentation de base a trouvé cette ligne'
                        : 'Zones de reprise : là où un passage piéton de la carte (orthophoto) est dans le champ de la caméra'}">
                    <input class="form-check-input" type="checkbox" id="sam3Zone-${i}-${z}"
                           ${(p.resample_zones || ['detected']).includes(z) ? 'checked' : ''}
                           onchange="window._sam3ZoneToggle && window._sam3ZoneToggle(${i}, '${z}', this.checked)">
                    <label class="form-check-label" for="sam3Zone-${i}-${z}">${z === 'detected' ? 'détectée' : 'carte'}</label>
                </div>`).join('')}
                <button class="btn btn-sm btn-outline-danger py-0 px-1" onclick="window._sam3Remove && window._sam3Remove(${i})">
                    <i class="fas fa-times"></i>
                </button>
            </div>`).join('');
    }

    // SAM3 prompt mutation helpers exposed on window to avoid inline closure issues
    window._sam3LabelChange = (idx, val) => { if (sam3Prompts[idx]) sam3Prompts[idx].label = val; };
    window._sam3PromptChange = (idx, val) => { if (sam3Prompts[idx]) sam3Prompts[idx].prompt = val; };
    window._sam3Remove = (idx) => { sam3Prompts.splice(idx, 1); renderSam3PromptsList(); };
    // Reprise par ligne (2026-12-24) : une image sur N de la source dans les zones de la ligne.
    window._sam3FieldChange = (idx, key, val) => {
        if (!sam3Prompts[idx]) return;
        if (val === null || val === '') delete sam3Prompts[idx][key]; else sam3Prompts[idx][key] = val;
    };
    window._sam3ZoneToggle = (idx, zone, on) => {
        const row = sam3Prompts[idx];
        if (!row) return;
        const zones = new Set(row.resample_zones || ['detected']);
        if (on) zones.add(zone); else zones.delete(zone);
        // Au moins une zone : sans aucune, le serveur reprend « détectée » (resample_lines) — la case
        // décochée la dernière reste donc cochée, l'écran dit ce que la passe fera (revérification du 2026-12-26).
        if (!zones.size) {
            zones.add(zone);
            const box = document.getElementById(`sam3Zone-${idx}-${zone}`);
            if (box) box.checked = true;
        }
        row.resample_zones = ['detected', 'map'].filter(z => zones.has(z));
    };

    function toggleSam3Config() {
        const enabled = document.getElementById('sam3MarkingsEnabled').checked;
        const cfg = document.getElementById('sam3Config');
        if (cfg) cfg.style.display = enabled ? '' : 'none';
        // When master is off, mirror the fallback checkbox so the user sees a
        // consistent state — otherwise it's hidden but still ticked, which would
        // silently re-enable SAM3 on the next save.
        if (!enabled) {
            const fallback = document.getElementById('sam3AsRoadFallback');
            if (fallback) fallback.checked = false;
        }
    }

    document.getElementById('sam3MarkingsEnabled').addEventListener('change', toggleSam3Config);

    document.getElementById('addSam3PromptBtn').addEventListener('click', () => {
        sam3Prompts.push({ label: 'stop_line', prompt: '' });
        renderSam3PromptsList();
    });

    // Sync circle radius when user changes the radius field (rayon d'analyse OU rayon garés)
    // (le champ « garés » peut manquer si le gabarit servi est plus ancien que ce JS)
    ['intRadius', 'intParkedRadius'].forEach(id => (document.getElementById(id) || { addEventListener() {} }).addEventListener('input', () => {
        if (intersectionMarker) {
            const pos = intersectionMarker.getLatLng();
            _updateIntersectionCircle(pos.lat, pos.lng);
        }
    }));

    // Sync marker when user types lat/lon manually
    ['intLat', 'intLon'].forEach(id => {
        document.getElementById(id).addEventListener('change', () => {
            const lat = parseFloat(document.getElementById('intLat').value);
            const lon = parseFloat(document.getElementById('intLon').value);
            if (!isNaN(lat) && !isNaN(lon) && intersectionMap) {
                _placeIntersectionMarker(lat, lon);
            }
        });
    });

    // ── Map city search (Nominatim) ───────────────────────────────────────────
    async function _searchCity() {
        const input = document.getElementById('mapCitySearch');
        const errEl = document.getElementById('mapSearchError');
        const errMsg = document.getElementById('mapSearchErrorMsg');
        const query = input.value.trim();
        if (!query || !intersectionMap) return;

        errEl.style.display = 'none';
        input.disabled = true;
        document.getElementById('mapCitySearchBtn').disabled = true;

        try {
            const url = `https://nominatim.openstreetmap.org/search?q=${encodeURIComponent(query)}&format=json&limit=1&accept-language=fr`;
            const resp = await fetch(url, { headers: { 'Accept-Language': 'fr' } });
            const data = await resp.json();
            if (data && data.length > 0) {
                const lat = parseFloat(data[0].lat);
                const lon = parseFloat(data[0].lon);
                intersectionMap.setView([lat, lon], 14);
            } else {
                errMsg.textContent = `Ville introuvable : « ${query} »`;
                errEl.style.display = '';
                setTimeout(() => { errEl.style.display = 'none'; }, 3000);
            }
        } catch (e) {
            errMsg.textContent = 'Erreur de recherche';
            errEl.style.display = '';
            setTimeout(() => { errEl.style.display = 'none'; }, 3000);
        } finally {
            input.disabled = false;
            document.getElementById('mapCitySearchBtn').disabled = false;
        }
    }

    document.getElementById('mapCitySearchBtn').addEventListener('click', _searchCity);
    document.getElementById('mapCitySearch').addEventListener('keydown', e => {
        if (e.key === 'Enter') { e.preventDefault(); _searchCity(); }
    });

    // Wire up intersection form buttons
    document.getElementById('addIntersectionBtn').addEventListener('click', () => openIntersectionForm(null));
    document.getElementById('saveIntersectionBtn').addEventListener('click', saveIntersection);
    document.getElementById('cancelIntersectionBtn').addEventListener('click', () => {
        document.getElementById('intersectionForm').style.display = 'none';
        editingIntersectionIdx = null;
        if (intersectionMarker) { intersectionMarker.remove(); intersectionMarker = null; }
        if (intersectionCircle) { intersectionCircle.remove(); intersectionCircle = null; }
    });

    // Show/hide intersections section on report type change
    document.querySelectorAll('input[name="reportType"]').forEach(radio => {
        radio.addEventListener('change', () => toggleIntersectionSection(radio.value));
    });

    // =========================================================================
    // RTMaps Upload
    // =========================================================================

    // Suivi de l'extraction — boucle COMMUNE `WamaApp.Poller` (2026-10-13 : c'était un
    // `setInterval`, qui relançait sans attendre la réponse et tournait en onglet caché).
    const rtmapsPoller = new WamaApp.Poller({
        urlTemplate: () => (currentSessionId
            ? `${config.urls.rtmapsStatus}${currentSessionId}/rtmaps/status/` : null),
        interval: 2000,
        maxFails: Infinity,
        onError: (_key, e) => console.error('[RTMaps] polling error:', e),
        onData: (_key, data) => onRtmapsStatus(data),
    });
    function startRtmapsPolling() { rtmapsPoller.stopAll(); rtmapsPoller.start('rtmaps'); }
    function stopRtmapsPolling() { rtmapsPoller.stopAll(); }

    function updateRtmapsPanel() {
        const panel = document.getElementById('rtmapsPanel');
        const opt = profileSelect.options[profileSelect.selectedIndex];
        const reportType = opt ? opt.dataset.reportType : '';
        if (panel) {
            panel.style.display = (reportType === 'intersection_insertion' && currentSessionId) ? '' : 'none';
        }
    }

    async function uploadRtmaps() {
        if (!currentSessionId) return;
        const recFile = document.getElementById('rtmapsRecFile').files[0];
        const csvFile = document.getElementById('rtmapsCsvFile').files[0];
        if (!recFile) { alert('Sélectionnez un fichier .rec'); return; }

        const form = new FormData();
        form.append('rec_file', recFile);
        if (csvFile) form.append('csv_file', csvFile);

        const extractBtn = document.getElementById('rtmapsExtractBtn');
        const progressDiv = document.getElementById('rtmapsProgress');
        extractBtn.disabled = true;
        if (progressDiv) progressDiv.style.display = '';
        setRtmapsProgress(2, 'Envoi du fichier...');

        try {
            const resp = await fetch(`${config.urls.uploadRtmaps}${currentSessionId}/rtmaps/upload/`, {
                method: 'POST',
                headers: { 'X-CSRFToken': config.csrfToken },
                body: form,
            });
            const data = await resp.json();
            if (!data.success) {
                alert('Erreur: ' + (data.error || 'Inconnue'));
                extractBtn.disabled = false;
                return;
            }
            // Start polling extraction status
            startRtmapsPolling();
        } catch (e) {
            console.error('[RTMaps] upload error:', e);
            extractBtn.disabled = false;
        }
    }

    function onRtmapsStatus(data) {
        setRtmapsProgress(data.progress || 0, data.status_message || '');

        if (data.session_status === 'completed' || data.session_status === 'failed' ||
            data.progress >= 100) {
            stopRtmapsPolling();
            document.getElementById('rtmapsExtractBtn').disabled = false;
            document.getElementById('rtmapsAviImportBtn').disabled = false;
            if (data.session_status === 'failed') {
                setRtmapsProgress(0, 'Extraction echouee');
            } else if (data.progress >= 100) {
                setRtmapsProgress(100, 'Extraction terminee');
                // Reload session to show extracted cameras
                setTimeout(() => loadSession(currentSessionId), 1000);
            }
        }
        // If YOLO analysis started, switch to normal polling
        if (data.session_status === 'processing' || data.session_status === 'pending') {
            stopRtmapsPolling();
            startStatusPolling(currentSessionId);
        }
    }

    function setRtmapsProgress(pct, msg) {
        const label = document.getElementById('rtmapsProgressLabel');
        const pctEl = document.getElementById('rtmapsProgressPct');
        const bar = document.getElementById('rtmapsProgressBar');
        if (label) label.textContent = msg || 'Extraction en cours...';
        if (pctEl) pctEl.textContent = Math.round(pct) + '%';
        if (bar) bar.style.width = pct + '%';
    }

    // ── Mode toggle AVI / .rec ─────────────────────────────────────────────────
    document.querySelectorAll('input[name="rtmapsMode"]').forEach(radio => {
        radio.addEventListener('change', function () {
            const aviMode = document.getElementById('rtmapsAviMode');
            const recMode = document.getElementById('rtmapsRecMode');
            if (this.value === 'avi') {
                aviMode.style.display = '';
                recMode.style.display = 'none';
            } else {
                aviMode.style.display = 'none';
                recMode.style.display = '';
            }
        });
    });

    // ── Mode AVI: enable button when file selected ─────────────────────────────
    document.getElementById('rtmapsAviFile').addEventListener('change', () => {
        document.getElementById('rtmapsAviImportBtn').disabled =
            !document.getElementById('rtmapsAviFile').files.length;
    });

    document.getElementById('rtmapsAviImportBtn').addEventListener('click', async function () {
        if (!currentSessionId) return;
        const aviFile = document.getElementById('rtmapsAviFile').files[0];
        const gpsFile = document.getElementById('rtmapsAviGpsFile').files[0];
        if (!aviFile) { alert('Sélectionnez un fichier AVI quadrature'); return; }

        const form = new FormData();
        form.append('avi_file', aviFile);
        if (gpsFile) form.append('gps_csv_file', gpsFile);

        const btn = document.getElementById('rtmapsAviImportBtn');
        const progressDiv = document.getElementById('rtmapsProgress');
        btn.disabled = true;
        if (progressDiv) progressDiv.style.display = '';
        setRtmapsProgress(2, 'Envoi du fichier AVI...');

        try {
            const resp = await fetch(`${config.urls.uploadRtmaps}${currentSessionId}/rtmaps/upload-avi/`, {
                method: 'POST',
                headers: { 'X-CSRFToken': config.csrfToken },
                body: form,
            });
            const data = await resp.json();
            if (!data.success) {
                alert('Erreur: ' + (data.error || 'Inconnue'));
                btn.disabled = false;
                if (progressDiv) progressDiv.style.display = 'none';
                return;
            }
            startRtmapsPolling();
        } catch (e) {
            console.error('[QuadratureAVI] upload error:', e);
            btn.disabled = false;
        }
    });

    // ── Mode .rec: enable button when file selected ────────────────────────────
    document.getElementById('rtmapsRecFile').addEventListener('change', () => {
        document.getElementById('rtmapsExtractBtn').disabled = !document.getElementById('rtmapsRecFile').files.length;
    });
    document.getElementById('rtmapsExtractBtn').addEventListener('click', uploadRtmaps);

    async function saveProfile() {
        const name = document.getElementById('profileName').value.trim();
        const reportType = getSelectedReportType();
        const modelPath = document.getElementById('profileModel').value;
        const taskType = document.getElementById('profileTaskType').value;
        const confidence = parseFloat(document.getElementById('profileConfidence').value);
        const iou = parseFloat(document.getElementById('profileIou').value);
        const tracker = document.getElementById('profileTracker').value;

        const targetClasses = [];
        document.querySelectorAll('#classCheckboxes input:checked').forEach(cb => {
            targetClasses.push(parseInt(cb.value));
        });

        if (!name || !modelPath) {
            alert('Nom et modèle requis');
            return;
        }

        // Send existing profile id to update instead of creating a new one
        const editingId = profileSelect.value || null;

        try {
            const resp = await fetch(config.urls.saveProfile, {
                method: 'POST',
                headers: {
                    'X-CSRFToken': config.csrfToken,
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({
                    id: editingId,
                    name, report_type: reportType, intersections,
                    road_model_path: document.getElementById('roadModelPath').value.trim(),
                    sam3_markings_enabled: document.getElementById('sam3MarkingsEnabled').checked,
                    sam3_markings_prompts: sam3Prompts,
                    sam3_as_road_fallback: document.getElementById('sam3AsRoadFallback').checked,
                    sam3_fps: parseFloat((document.getElementById('sam3FpsInput') || {}).value) || 2.0,
                    // Caméras SAM3 (2026-12-19) : envoyées seulement quand les cases existent
                    ...(document.querySelector('.sam3-position')
                        ? { sam3_positions: [...document.querySelectorAll('.sam3-position')]
                            .filter(c => c.checked).map(c => c.value) }
                        : {}),
                    restrict_to_intersection_windows: document.getElementById('restrictToIntersectionWindows').checked,
                    yolopv2_all_views: document.getElementById('yolopv2AllViews')?.checked || false,
                    // Anonymisation pour l'affichage (passes anonymize_*) : classes + curseur.
                    anonymize_classes: Array.from(document.querySelectorAll('.anonymize-class'))
                        .filter(c => c.checked).map(c => c.value),
                    anonymize_quality: parseInt((document.getElementById('anonymizeQualitySlider') || {}).value, 10) || 50,
                    // Seuils du floutage, un par classe (2026-10-28) — aussi réglables depuis le ▾ du
                    // bouton « Anonymisé », avec l'aperçu.
                    ...(document.querySelector('.anonymize-class-floor')
                        ? { anonymize_class_min_confidence: Object.fromEntries(
                            [...document.querySelectorAll('.anonymize-class-floor')]
                                .map(i => [i.dataset.anonClass, parseFloat(i.value) || 0])) }
                        : {}),
                    analyzed_positions: ['front', 'rear', 'left', 'right'].filter(p =>
                        document.getElementById('analyze-' + p)?.checked
                    ),
                    model_path: modelPath, task_type: taskType,
                    target_classes: targetClasses, confidence, iou_threshold: iou, tracker,
                }),
            });
            const data = await resp.json();

            if (data.success) {
                profileModal.hide();
                // Add or update in dropdown
                let existing = profileSelect.querySelector(`option[value="${data.profile.id}"]`);
                if (existing) {
                    existing.textContent = data.profile.name;
                    existing.dataset.reportType = data.profile.report_type;
                } else {
                    const opt = document.createElement('option');
                    opt.value = data.profile.id;
                    opt.textContent = data.profile.name;
                    opt.dataset.reportType = data.profile.report_type;
                    profileSelect.appendChild(opt);
                }
                profileSelect.value = data.profile.id;
                setReportTypeBadge(data.profile.report_type);
                // Refresh the right-panel summary + camera badges with the
                // freshly-saved profile so they don't stay stale.
                loadActiveProfile(data.profile.id);
                loadPipelinePanel();
                // The server auto-recomputes intersection_windows for sessions
                // tied to this profile (Pass A). Re-pull the current session
                // so the mini-map circles + dropdown reflect the new radii
                // without forcing a full re-analysis.
                if (currentSessionId
                    && Array.isArray(data.recomputed_sessions)
                    && data.recomputed_sessions.includes(String(currentSessionId))) {
                    try {
                        const r = await fetch(`${config.urls.getSession}${currentSessionId}/`);
                        const sd = await r.json();
                        if (sd && sd.intersection_windows) {
                            renderIntersectionWindows(sd.intersection_windows);
                            renderMiniMap(sd.gps_track || rawGpsTrack, sd.intersection_windows, { keepView: true });
                        }
                    } catch (refreshErr) {
                        console.warn('Could not refresh session windows after profile save:', refreshErr);
                    }
                }
            } else {
                alert('Erreur: ' + (data.error || 'Inconnue'));
            }
        } catch (e) {
            console.error('Error saving profile:', e);
        }
    }

    // Profile sliders
    document.getElementById('profileConfidence').addEventListener('input', e => {
        document.getElementById('confidenceValue').textContent = e.target.value;
    });
    document.getElementById('profileIou').addEventListener('input', e => {
        document.getElementById('iouValue').textContent = e.target.value;
    });

    // =========================================================================
    // Event Listeners
    // =========================================================================

    newSessionBtn.addEventListener('click', () => {
        document.getElementById('newSessionName').value = '';
        newSessionModal.show();
    });

    document.getElementById('createSessionBtn').addEventListener('click', createSession);

    // Enter key in new session modal
    document.getElementById('newSessionName').addEventListener('keydown', e => {
        if (e.key === 'Enter') createSession();
    });

    sessionSelect.addEventListener('change', () => {
        const id = sessionSelect.value;
        if (id) {
            loadSession(id);
        } else {
            stopStatusPolling();
            currentSessionId = null;
            saveActiveSession(null);
            clearCameraGrid();
            deleteSessionBtn.disabled = true;
            startAnalysisBtn.disabled = true;
            hideProgress();
            hideResults();
        }
    });

    deleteSessionBtn.addEventListener('click', () => {
        if (currentSessionId) deleteSession(currentSessionId);
    });

    // CTA de la barre d'outils = la même voie que le ▶ tout de l'étage Analyse (une seule voie).
    startAnalysisBtn.addEventListener('click', () => runStage('analyse'));

    cancelAnalysisBtn.addEventListener('click', cancelAnalysis);

    async function openProfileEditor() {
        populateModelDropdown();
        populateClassCheckboxes();

        // Load selected profile data into the modal
        const selectedId = profileSelect.value;
        if (selectedId) {
            try {
                const resp = await fetch(config.urls.listProfiles);
                const data = await resp.json();
                const profile = (data.profiles || []).find(p => String(p.id) === String(selectedId));
                if (!profile) {
                    console.warn('[cam_analyzer] Profile not found in listProfiles:', selectedId);
                }
                if (profile) {
                    // Report type radio
                    const rtVal = profile.report_type || 'proximity_overtaking';
                    const rtRadio = document.querySelector(`input[name="reportType"][value="${rtVal}"]`);
                    if (rtRadio) rtRadio.checked = true;
                    toggleIntersectionSection(rtVal);

                    document.getElementById('profileName').value = profile.name || '';
                    // Set model dropdown — warn if the saved path doesn't match
                    // any current option (e.g. model_registry has changed paths)
                    const modelSel = document.getElementById('profileModel');
                    modelSel.value = profile.model_path || '';
                    if (profile.model_path && modelSel.value !== profile.model_path) {
                        console.warn('[cam_analyzer] saved model_path not in dropdown:',
                            profile.model_path, '— available:',
                            Array.from(modelSel.options).map(o => o.value));
                    }
                    document.getElementById('profileTaskType').value = profile.task_type || 'detect';
                    document.getElementById('profileConfidence').value = profile.confidence;
                    document.getElementById('confidenceValue').textContent = profile.confidence;
                    document.getElementById('profileIou').value = profile.iou_threshold;
                    document.getElementById('iouValue').textContent = profile.iou_threshold;
                    document.getElementById('profileTracker').value = profile.tracker || 'botsort';

                    // Uncheck all, then check target classes
                    document.querySelectorAll('#classCheckboxes input').forEach(cb => { cb.checked = false; });
                    const targetMissing = [];
                    (profile.target_classes || []).forEach(cls => {
                        const cb = document.getElementById(`class_${cls}`);
                        if (cb) cb.checked = true; else targetMissing.push(cls);
                    });
                    if (targetMissing.length) {
                        console.warn('[cam_analyzer] target classes without matching checkbox:', targetMissing);
                    }
                    updateToggleAllBtn();

                    // Load intersections + road model
                    intersections = profile.intersections || [];
                    renderIntersectionsList();
                    document.getElementById('intersectionForm').style.display = 'none';
                    document.getElementById('roadModelPath').value = profile.road_model_path || '';

                    // SAM3 Phase Avancée
                    document.getElementById('sam3MarkingsEnabled').checked = !!profile.sam3_markings_enabled;
                    sam3Prompts = Array.isArray(profile.sam3_markings_prompts) ? [...profile.sam3_markings_prompts] : [];
                    document.getElementById('sam3AsRoadFallback').checked = !!profile.sam3_as_road_fallback;
                    const _sfi = document.getElementById('sam3FpsInput');
                    if (_sfi) _sfi.value = profile.sam3_fps || 2.0;
                    const _sam3Pos = Array.isArray(profile.sam3_positions) && profile.sam3_positions.length
                        ? profile.sam3_positions : ['front'];
                    document.querySelectorAll('.sam3-position').forEach(c => {
                        c.checked = _sam3Pos.includes(c.value);
                    });
                    toggleSam3Config();
                    renderSam3PromptsList();

                    // Restrict analysis to intersection windows (default true)
                    document.getElementById('restrictToIntersectionWindows').checked =
                        profile.restrict_to_intersection_windows !== false;
                    const _yav = document.getElementById('yolopv2AllViews');
                    if (_yav) _yav.checked = !!profile.yolopv2_all_views;
                    // Anonymisation pour l'affichage : classes cochées + curseur (le libellé du
                    // curseur commun suit par l'événement `input`, lié par wama-params.js).
                    const _anonClasses = Array.isArray(profile.anonymize_classes)
                        ? profile.anonymize_classes : ['face', 'plate'];
                    document.querySelectorAll('.anonymize-class').forEach(c => {
                        c.checked = _anonClasses.includes(c.value);
                    });
                    const _aqs = document.getElementById('anonymizeQualitySlider');
                    if (_aqs) {
                        _aqs.value = profile.anonymize_quality != null ? profile.anonymize_quality : 50;
                        _aqs.dispatchEvent(new Event('input', { bubbles: true }));
                    }
                    document.querySelectorAll('.anonymize-class-floor').forEach(i => {
                        const own = (profile.anonymize_class_min_confidence || {})[i.dataset.anonClass];
                        i.value = typeof own === 'number' ? own
                            : (profile.anonymize_min_confidence != null ? profile.anonymize_min_confidence : 0.25);
                    });

                    // Analysed positions (default front + rear)
                    const analyzed = Array.isArray(profile.analyzed_positions) && profile.analyzed_positions.length
                        ? profile.analyzed_positions : ['front', 'rear'];
                    ['front', 'rear', 'left', 'right'].forEach(p => {
                        const cb = document.getElementById('analyze-' + p);
                        if (cb) cb.checked = analyzed.includes(p);
                    });
                }
            } catch (e) {
                console.error('Error loading profile:', e);
            }
        } else {
            // No profile selected: reset to defaults
            const defaultRadio = document.querySelector('input[name="reportType"][value="proximity_overtaking"]');
            if (defaultRadio) defaultRadio.checked = true;
            toggleIntersectionSection('proximity_overtaking');
            document.getElementById('profileName').value = '';
            document.getElementById('profileModel').value = '';
            document.getElementById('profileTaskType').value = 'detect';
            document.getElementById('profileConfidence').value = 0.25;
            document.getElementById('confidenceValue').textContent = '0.25';
            document.getElementById('profileIou').value = 0.45;
            document.getElementById('iouValue').textContent = '0.45';
            document.getElementById('profileTracker').value = 'botsort';
            intersections = [];
            renderIntersectionsList();
            document.getElementById('intersectionForm').style.display = 'none';
            document.getElementById('roadModelPath').value = '';

            // SAM3 Phase Avancée — reset
            document.getElementById('sam3MarkingsEnabled').checked = false;
            sam3Prompts = [];
            document.getElementById('sam3AsRoadFallback').checked = false;
            document.querySelectorAll('.sam3-position').forEach(c => { c.checked = c.value === 'front'; });
            toggleSam3Config();
            renderSam3PromptsList();

            // Restrict to intersection windows — default ON
            document.getElementById('restrictToIntersectionWindows').checked = true;
            const _yavD = document.getElementById('yolopv2AllViews');
            if (_yavD) _yavD.checked = false;
            document.querySelectorAll('.anonymize-class').forEach(c => { c.checked = true; });
            const _aqsD = document.getElementById('anonymizeQualitySlider');
            if (_aqsD) {
                _aqsD.value = 50;
                _aqsD.dispatchEvent(new Event('input', { bubbles: true }));
            }
            document.querySelectorAll('.anonymize-class-floor').forEach(i => { i.value = 0.25; });

            // Analysed positions — default front + rear
            ['front', 'rear', 'left', 'right'].forEach(p => {
                const cb = document.getElementById('analyze-' + p);
                if (cb) cb.checked = (p === 'front' || p === 'rear');
            });
        }

        profileModal.show();
    }

    editProfileBtn.addEventListener('click', openProfileEditor);

    document.getElementById('saveProfileBtn').addEventListener('click', saveProfile);

    refreshSessionsBtn.addEventListener('click', loadSessions);

    closeResultsBtn.addEventListener('click', hideResults);

    // Profile assignment: when profile changes, update session + refresh badge + RTMaps panel
    profileSelect.addEventListener('change', async () => {
        // Update badge immediately from option data-attribute
        const selectedOpt = profileSelect.options[profileSelect.selectedIndex];
        setReportTypeBadge(selectedOpt ? selectedOpt.dataset.reportType : null);
        updateRtmapsPanel();
        loadActiveProfile(profileSelect.value || null);

        if (!currentSessionId) return;
        try {
            const form = new FormData();
            form.append('profile_id', profileSelect.value || '');
            await fetch(`${config.urls.updateSession}${currentSessionId}/update/`, {
                method: 'POST',
                headers: { 'X-CSRFToken': config.csrfToken },
                body: form,
            });
        } catch (e) {
            console.error('Error updating profile:', e);
        }
    });

    // =========================================================================
    // Utilities
    // =========================================================================

    function getPositionLabel(pos) {
        const labels = { front: 'Avant', rear: 'Arrière', left: 'Gauche', right: 'Droite' };
        return labels[pos] || pos;
    }

    function getStatusBadge(status) {
        const badges = {
            draft: '<span class="badge bg-secondary">Brouillon</span>',
            pending: '<span class="badge bg-info">En attente</span>',
            processing: '<span class="badge bg-warning">En cours</span>',
            completed: '<span class="badge bg-success">Terminé</span>',
            failed: '<span class="badge bg-danger">Échec</span>',
        };
        return badges[status] || badges.draft;
    }

    function formatDate(dateStr) {
        const d = new Date(dateStr);
        return d.toLocaleDateString('fr-FR', {
            day: '2-digit', month: '2-digit', year: 'numeric',
            hour: '2-digit', minute: '2-digit',
        });
    }

    // L'horloge commune (`WamaDurations.clock`, 2026-11-19 : « h:mm:ss » toujours, écrit ici).
    function formatTime(seconds) {
        return window.WamaDurations.clock(Number(seconds) || 0);
    }

    // ===== Calibration homographie sol (4 coins d'un passage piéton) =========
    // Clique 4 coins d'un passage piéton sur la caméra avant → endpoint calibrate/
    // (DLT). Architecture prête pour SAM3 : seule la SOURCE des coins changerait.
    let calibMode = false;
    let calibPoints = [];   // [[frameX, frameY], ...] repère pixel caméra
    const CALIB_ORDER = ['proche-gauche', 'proche-droite', 'loin-droite', 'loin-gauche'];

    // Écran → pixel-caméra : inverse exact du letterbox « contain » de drawDetections.
    function screenToFrame(position, clientX, clientY) {
        const canvas = document.getElementById(`canvas-${position}`);
        const cam = cameras[position];
        if (!canvas || !cam) return null;
        // MÊME espace pixel que drawDetections/les bbox/l'homographie : on prend en
        // priorité detectionData[pos].width (l'espace où YOLO a tourné), sinon la caméra.
        const dd = (typeof detectionData !== 'undefined') ? detectionData[position] : null;
        const srcW = (dd && dd.width) || cam.width;
        const srcH = (dd && dd.height) || cam.height;
        if (!srcW || !srcH) return null;
        const rect = canvas.getBoundingClientRect();
        const cw = rect.width, ch = rect.height;
        const videoAR = srcW / srcH, containerAR = cw / ch;
        let drawW, drawH, offsetX, offsetY;
        if (videoAR > containerAR) { drawW = cw; drawH = cw / videoAR; offsetX = 0; offsetY = (ch - drawH) / 2; }
        else { drawH = ch; drawW = ch * videoAR; offsetX = (cw - drawW) / 2; offsetY = 0; }
        const fx = (clientX - rect.left - offsetX) / (drawW / srcW);
        const fy = (clientY - rect.top - offsetY) / (drawH / srcH);
        if (fx < 0 || fy < 0 || fx > srcW || fy > srcH) return null;   // clic dans la bande noire
        return [Math.round(fx * 10) / 10, Math.round(fy * 10) / 10];
    }

    function calibMarkerLayer() {
        const video = document.getElementById('video-front');
        if (!video || !video.parentElement) return null;
        const host = video.parentElement;
        if (getComputedStyle(host).position === 'static') host.style.position = 'relative';
        let layer = document.getElementById('calibMarkerLayer');
        if (!layer) {
            layer = document.createElement('div');
            layer.id = 'calibMarkerLayer';
            layer.style.cssText = 'position:absolute;inset:0;pointer-events:none;z-index:30;';
            host.appendChild(layer);
        }
        return layer;
    }

    function addCalibMarker(clientX, clientY, n) {
        const layer = calibMarkerLayer();
        if (!layer) return;
        const hostRect = layer.parentElement.getBoundingClientRect();
        const m = document.createElement('div');
        m.textContent = String(n);
        m.style.cssText = `position:absolute;left:${clientX - hostRect.left}px;top:${clientY - hostRect.top}px;`
            + 'transform:translate(-50%,-50%);width:18px;height:18px;border-radius:50%;background:#ffd400;'
            + 'color:#000;font:bold 11px sans-serif;display:flex;align-items:center;justify-content:center;'
            + 'border:1px solid #000;';
        layer.appendChild(m);
    }

    function clearCalibMarkers() {
        const layer = document.getElementById('calibMarkerLayer');
        if (layer) layer.innerHTML = '';
    }

    function onCalibClick(e) {
        if (!calibMode || calibPoints.length >= 4) return;
        e.preventDefault(); e.stopPropagation();
        const fp = screenToFrame('front', e.clientX, e.clientY);
        if (!fp) return;
        calibPoints.push(fp);
        addCalibMarker(e.clientX, e.clientY, calibPoints.length);
        updateCalibPanel();
    }

    function updateCalibPanel() {
        const step = document.getElementById('calibStep');
        if (step) step.textContent = calibPoints.length < 4
            ? `Clique le coin : ${CALIB_ORDER[calibPoints.length]} (${calibPoints.length}/4)`
            : '4 coins placés — saisis les dimensions puis Valider.';
        const btn = document.getElementById('calibSubmit');
        if (btn) btn.disabled = calibPoints.length !== 4;
    }

    function startCalibration() {
        if (!currentSessionId) { alert('Charge une session d\'abord.'); return; }
        if (!cameras['front']) { alert('Pas de caméra « front » dans cette session.'); return; }
        calibMode = true; calibPoints = [];
        Object.keys(cameras).forEach(p => { const v = document.getElementById(`video-${p}`); if (v) v.pause(); });
        clearCalibMarkers();
        ['canvas-front', 'video-front'].forEach(id => {
            const el = document.getElementById(id);
            if (el) { el.style.cursor = 'crosshair'; el.addEventListener('click', onCalibClick, true); }
        });
        showCalibPanel();
        updateCalibPanel();
        const b = document.getElementById('calibToggleBtn'); if (b) b.innerHTML = '<i class="fas fa-times me-1"></i>Fermer';
    }

    function stopCalibration() {
        calibMode = false; calibPoints = [];
        clearCalibMarkers();
        ['canvas-front', 'video-front'].forEach(id => {
            const el = document.getElementById(id);
            if (el) { el.style.cursor = ''; el.removeEventListener('click', onCalibClick, true); }
        });
        const panel = document.getElementById('groundCalibPanel'); if (panel) panel.remove();
        const b = document.getElementById('calibToggleBtn'); if (b) b.innerHTML = '<i class="fas fa-ruler-combined me-1"></i>Calibrer';
    }

    function showCalibPanel() {
        const old = document.getElementById('groundCalibPanel'); if (old) old.remove();
        const panel = document.createElement('div');
        panel.id = 'groundCalibPanel';
        panel.style.cssText = 'position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:3000;'
            + 'background:#1e1e24;color:#eee;border:1px solid #444;border-radius:8px;padding:12px 14px;'
            + 'font-size:13px;box-shadow:0 4px 16px rgba(0,0,0,.5);max-width:560px;';
        panel.innerHTML =
            '<div style="font-weight:600;margin-bottom:6px;">📐 Calibration sol — caméra avant</div>'
            + '<div id="calibStep" style="margin-bottom:8px;color:#ffd400;"></div>'
            + '<div style="display:flex;gap:10px;flex-wrap:wrap;align-items:end;">'
            + '<label>Largeur passage (m)<br><input id="calibW" type="number" step="0.1" value="4" style="width:80px"></label>'
            + '<label>Longueur (m)<br><input id="calibL" type="number" step="0.1" value="2.5" style="width:80px"></label>'
            + '<label>Dist. bord proche (m)<br><input id="calibY0" type="number" step="0.5" value="8" style="width:80px"></label>'
            + '</div>'
            + '<div style="margin-top:10px;display:flex;gap:8px;justify-content:flex-end;">'
            + '<button id="calibReset" class="btn btn-sm btn-outline-secondary">Recommencer</button>'
            + '<button id="calibCancel" class="btn btn-sm btn-outline-danger">Annuler</button>'
            + '<button id="calibSubmit" class="btn btn-sm btn-success" disabled>Valider</button>'
            + '</div>';
        document.body.appendChild(panel);
        document.getElementById('calibReset').onclick = () => { calibPoints = []; clearCalibMarkers(); updateCalibPanel(); };
        document.getElementById('calibCancel').onclick = stopCalibration;
        document.getElementById('calibSubmit').onclick = submitCalibration;
    }

    async function submitCalibration() {
        if (calibPoints.length !== 4) return;
        const body = {
            position: 'front',
            image_points: calibPoints,
            crossing_width_m: parseFloat(document.getElementById('calibW').value),
            crossing_length_m: parseFloat(document.getElementById('calibL').value),
            near_distance_m: parseFloat(document.getElementById('calibY0').value),
        };
        try {
            const resp = await fetch(`${config.urls.updateSession}${currentSessionId}/calibrate/`, {
                method: 'POST',
                headers: { 'X-CSRFToken': config.csrfToken, 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
            });
            const data = await resp.json();
            if (data.success) {
                const s = data.sample ? ` (bas d'image ≈ ${data.sample.ground_xy[1]} m devant)` : '';
                const rms = (data.rms_error_m != null) ? ` — erreur reprojection ${data.rms_error_m} m` : '';
                alert(`Calibration enregistrée${s}${rms}.\nRelance l'analyse pour peupler les distances géométriques.`);
                stopCalibration();
            } else {
                alert('Échec : ' + (data.error || 'inconnu'));
            }
        } catch (e) {
            alert('Échec : ' + e.message);
        }
    }

    // Boutons calibration + suivi = contrôle Leaflet SUR la mini-carte (dans le
    // corps du cam analyzer, PAS position:fixed sur le viewport — sinon ils
    // chevauchent en-tête/pied/volets de WAMA).
    function addMapControls() {
        if (!miniMap || typeof L === 'undefined') return;
        // Boutons d'ACTION (calibration, test SAM3, debug) = barre d'outils du volet
        // droit (statiques dans le template, HORS carte) → juste le câblage ici.
        const wire = (id, fn) => { const el = document.getElementById(id); if (el) el.onclick = fn; };
        wire('calibToggleBtn', () => calibMode ? stopCalibration() : startCalibration());
        wire('sam3TestBtn', () => runSam3Test(false));
        wire('sam3CalibBtn', () => runSam3Test(true));
        wire('copyDebugBtn', copyDebugInfo);
        // Bascule coloration Prédiction (trajectoire) ↔ naïf (ttc_s) pour comparer.
        const _pb = document.getElementById('predictionBtn');
        if (_pb) _pb.onclick = () => {
            usePrediction = !usePrediction;
            _pb.classList.toggle('btn-danger', usePrediction);
            _pb.classList.toggle('btn-outline-danger', !usePrediction);
            {
                const _t = playheadT();
                topDownLastRender = -999;
                updateMiniMapShuttle(_t);
                updateDetectionOverlay(_t);
            }
        };
        // Les « Indicateurs » (TTC/PET + tracking 360°) sont désormais la passe `indicators`
        // du pipeline (étage Calculs) — plus de bouton dédié dans la carte. Cf. volet droit § Analyser.
        // Bascule masquage des véhicules stationnés/garés.
        // Vidéos anonymisées à l'affichage (option du volet droit, cf. applyAnonymizedView).
        // ▾ des boutons de la section Vue : leurs réglages, un panneau à la fois (cf. openTdPanel).
        document.querySelectorAll('#camAnalyzerMapToolbar .td-settings-toggle').forEach(btn => {
            btn.addEventListener('click', () =>
                openTdPanel(btn.getAttribute('aria-expanded') === 'true' ? null : btn.dataset.tdPanel));
        });
        const _avb = document.getElementById('anonymizedViewBtn');
        if (_avb) {
            refreshAnonymizedBtn();
            _avb.onclick = () => {
                anonymizedView = !anonymizedView;
                try { localStorage.setItem(ANON_VIEW_KEY, anonymizedView ? '1' : '0'); } catch (e) { /* noop */ }
                applyAnonymizedView();
            };
        }
        const _hpb = document.getElementById('hideParkedBtn');
        if (_hpb) _hpb.onclick = () => {
            hideParked = !hideParked;
            _hpb.classList.toggle('btn-secondary', hideParked);
            _hpb.classList.toggle('btn-outline-secondary', !hideParked);
            { topDownLastRender = -999; updateMiniMapShuttle(playheadT()); }
        };
        // Bascule fusion multi-caméra 360° (repère véhicule) ↔ avant seul.
        const _tdb = document.getElementById('topDown360Btn');
        if (_tdb) _tdb.onclick = () => {
            topDown360 = !topDown360;
            _tdb.classList.toggle('active', topDown360);
            _tdb.classList.toggle('btn-warning', topDown360);
            _tdb.classList.toggle('btn-outline-warning', !topDown360);
            topDownTrails.clear(); topDownHeadings.clear(); topDownDist.clear(); topDownLat.clear(); topDownCls.clear(); topDownAxial.clear();
            { topDownLastRender = -999; updateMiniMapShuttle(playheadT()); }
        };
        // ── Mode LIVE : analyse au fil de la lecture (étape 3 analyse incrémentale) ──
        // ON : envoie le curseur (~1,2 s) → le backend analyse les tranches manquantes
        // du lookahead (modèles gardés chargés, zéro GPU si couvert) ; toutes les 3 s,
        // les détections fraîches de la zone visible sont fusionnées dans detectionData
        // (les trous se comblent visuellement pendant la lecture). Les gid/indicateurs
        // complets arrivent au prochain « Calculer les indicateurs ».
        let liveMode = false;
        const _liveSendCursor = async (enabled) => {
            if (!currentSessionId) return;
            try {
                const _r = await fetch(`${config.urls.deleteSession}${currentSessionId}/live-cursor/`, {
                    method: 'POST',
                    headers: { 'X-CSRFToken': config.csrfToken, 'Content-Type': 'application/json' },
                    body: JSON.stringify(enabled
                        ? { t: playheadT(), enabled: true, lookahead: 15 }
                        : { enabled: false }),
                });
                if (enabled && _r.status === 409 && liveMode) {
                    // Analyse batch en attente/en cours : le serveur refuse le Live —
                    // on coupe le bouton pour ne pas marteler.
                    const _lb1 = document.getElementById('liveAnalysisBtn');
                    if (_lb1 && _lb1.classList.contains('active')) _lb1.click();
                }
            } catch (e) { /* réseau : réessaiera au tick suivant */ }
        };
        const _liveMergeFresh = async () => {
            if (!liveMode || !currentSessionId) return;
            const _tNow = playheadT();
            for (const [pos, dd] of Object.entries(detectionData || {})) {
                const cam = cameras[pos];
                if (!cam || !cam.id || !dd) continue;
                const fps = dd.fps || 12;
                const f0 = Math.max(0, Math.floor((_tNow - 5) * fps));
                const f1 = Math.floor((_tNow + 30) * fps);
                try {
                    const r = await fetch(`${config.urls.getDetections}${currentSessionId}/cameras/${cam.id}/detections/?start=${f0}&end=${f1}`);
                    const d = await r.json();
                    const fresh = d.frames || [];
                    if (!fresh.length) continue;
                    const have = new Set(dd.frames.filter(f => f.frame_number >= f0 && f.frame_number <= f1)
                                                  .map(f => f.frame_number));
                    const add = fresh.filter(f => !have.has(f.frame_number));
                    if (add.length) {
                        dd.frames = dd.frames.concat(add).sort((a, b) => a.frame_number - b.frame_number);
                    }
                } catch (e) { /* tick suivant */ }
            }
        };
        // Les deux battements du Live — boucles COMMUNES `WamaApp.Poller` par leur tour (`request`)
        // (2026-10-13 : deux `setInterval`, qui relançaient sans attendre et tournaient en onglet
        // caché ; caché, le Live se tait — aucune analyse d'avance pour une vue que personne ne
        // regarde — et reprend d'un tour au retour).
        const liveCursorPoller = new WamaApp.Poller({
            request: () => _liveSendCursor(true), interval: 1200, maxFails: Infinity,
            onError: () => { /* réseau : réessaiera au tour suivant */ },
        });
        const liveMergePoller = new WamaApp.Poller({
            request: _liveMergeFresh, interval: 3000, maxFails: Infinity,
            onError: () => { /* tour suivant */ },
        });
        const _lab = document.getElementById('liveAnalysisBtn');
        if (_lab) _lab.onclick = () => {
            liveMode = !liveMode;
            _lab.classList.toggle('active', liveMode);
            _lab.classList.toggle('btn-warning', liveMode);
            _lab.classList.toggle('btn-outline-warning', !liveMode);
            if (liveMode) {
                _liveSendCursor(true);
                liveCursorPoller.start('live');
                liveMergePoller.start('live');
            } else {
                liveCursorPoller.stopAll();
                liveMergePoller.stopAll();
                _liveSendCursor(false);
                // L'arrêt explicite déclenche côté serveur l'ENCHAÎNEMENT AUTO du
                // tracking 360° (gids + trajectoires lissées, ~90 s) — le poller de
                // passes suit son état et recharge détections + données dérivées à la fin.
                startPassesPolling();
            }
        };

        // ── Éditeur de yaw caméras (calibration de session) ──────────────────────
        // Les caméras terrain ne sont pas toutes montées exactement à 0/±90/180° ;
        // une erreur de yaw décale latéralement tous les objets (sin(Δyaw)·distance).
        // Appliqué au rendu top-down immédiatement ; persisté côté serveur pour le
        // tracking 360°/prédiction (repasser « Calculer les indicateurs » ensuite).
        // Panneau ⚑ Modes (contenu auto-généré par renderFeatPanel au chargement session).
        const _fmb = document.getElementById('featModesBtn');
        const _fmp = document.getElementById('featModesPanel');
        if (_fmb && _fmp) _fmb.onclick = () => _fmp.classList.toggle('d-none');
        const _cyi = document.getElementById('camYawInputs');
        // Panneau CALIBRATION repliable (réorganisation barre 2026-07-17, option validée) :
        // regroupe synchro GPS, yaw/FOV, H cam et calibration sol — réglés 1× par session.
        // À l'ouverture, les champs yaw/FOV sont remplis avec l'état courant (l'ancien
        // bouton Yaw dédié, devenu redondant, a été retiré).
        const _cpb = document.getElementById('calibPanelBtn');
        const _cpp = document.getElementById('calibPanel');
        if (_cpb && _cpp) _cpb.onclick = () => {
            _cpp.classList.toggle('d-none');
            const _open = !_cpp.classList.contains('d-none');
            _cpb.classList.toggle('active', _open);
            if (_open && _cyi) {
                _cyi.querySelectorAll('.cam-yaw-input').forEach(inp => {
                    inp.value = camYaw[inp.dataset.pos];
                });
                const _fl = document.getElementById('camFovLatInput');
                if (_fl) _fl.value = camFovV.left;
                const _al = document.getElementById('antLatInput');
                const _ao = document.getElementById('antLonInput');
                const _antEff = camAntennaCfg || [1.0, 0.0];
                if (_al) _al.value = _antEff[0];
                if (_ao) _ao.value = _antEff[1];
            }
        };
        const _cys = document.getElementById('camYawSaveBtn');
        if (_cys && _cyi) _cys.onclick = async () => {
            if (!currentSessionId) return;
            const payload = {};
            _cyi.querySelectorAll('.cam-yaw-input').forEach(inp => {
                const v = parseFloat(inp.value);
                if (isFinite(v)) { camYaw[inp.dataset.pos] = v; payload[inp.dataset.pos] = v; }
            });
            // FOV latéral : le champ VERTICAL est saisi (c'est lui que les distances valident) ;
            // le serveur en dérive le champ HORIZONTAL de chaque latérale par les proportions de
            // SON image (sténopé à pixels carrés : une seule focale). Jusqu'au 2026-10-02 le H
            // était saisi et le V lu dans la table F1015 (97°H↔53°V) : deux focales différentes.
            let fovPayload = null;
            const _fl = document.getElementById('camFovLatInput');
            const _fv = _fl ? parseFloat(_fl.value) : NaN;
            if (isFinite(_fv) && _fv >= 20 && _fv <= 80) {
                fovPayload = { left: { v: _fv }, right: { v: _fv } };
            }
            // Levier d'antenne GPS (latéral, longitudinal) — appliqué immédiatement au
            // rendu (pose navette + parcours) et persisté pour le tracking.
            let antPayload = null;
            const _al = document.getElementById('antLatInput');
            const _ao = document.getElementById('antLonInput');
            const _av = [_al ? parseFloat(_al.value) : NaN, _ao ? parseFloat(_ao.value) : NaN];
            if (isFinite(_av[0]) && isFinite(_av[1])) {
                antPayload = _av;
                camAntennaCfg = _av;
            }
            rebuildCamGeo();
            if (miniMapPolyline && cachedGpsTrack.length >= 2) {
                // retrace le parcours avec le nouveau levier antenne
                miniMapPolyline.setLatLngs(cachedGpsTrack.map(pt => { const c = antennaCorrect(pt); return [c.lat, c.lon]; }));
            }
            topDownTrails.clear(); topDownHeadings.clear(); topDownDist.clear(); topDownLat.clear(); topDownCls.clear(); topDownAxial.clear();
            {
                const _t = playheadT();
                topDownLastRender = -999;
                updateMiniMapShuttle(_t);
                updateDetectionOverlay(_t);   // labels vidéo recalés (distScale)
            }
            try {
                const r = await fetch(`${config.urls.deleteSession}${currentSessionId}/camera-yaw/`, {
                    method: 'POST', headers: { 'X-CSRFToken': config.csrfToken, 'Content-Type': 'application/json' },
                    body: JSON.stringify(Object.assign({ camera_yaw: payload },
                        fovPayload ? { camera_fov: fovPayload } : {},
                        antPayload ? { gps_antenna: antPayload } : {})),
                });
                const d = await r.json();
                if (d.success) {
                    // champs EFFECTIFS rendus par le serveur (H dérivé des proportions de chaque image)
                    if (fovPayload && d.camera_fov) {
                        ['left', 'right'].forEach(p => {
                            const f = d.camera_fov[p];
                            if (f && isFinite(f.h)) camFovH[p] = +f.h;
                            if (f && isFinite(f.v)) camFovV[p] = +f.v;
                        });
                        rebuildCamGeo();
                        topDownLastRender = -999;
                        const _t = playheadT();
                        updateMiniMapShuttle(_t);
                        updateDetectionOverlay(_t);
                    }
                    _cys.textContent = '✓'; setTimeout(() => { _cys.textContent = '💾'; }, 1200);
                }
                else alert('Échec sauvegarde yaw : ' + (d.error || '?'));
            } catch (e) {
                console.error('[camYaw] sauvegarde échouée', e);
                alert('Échec sauvegarde yaw caméras');
            }
        };
        // Synchro auto depuis le .rec (scale+offset GPS + largeur de voie).
        const _srb = document.getElementById('syncRecBtn');
        if (_srb) _srb.onclick = async () => {
            if (!currentSessionId) return;
            const _t0 = _srb.innerHTML; _srb.disabled = true; _srb.innerHTML = '⏳';
            try {
                const r = await fetch(`${config.urls.deleteSession}${currentSessionId}/sync-rec/`, {
                    method: 'POST', headers: { 'X-CSRFToken': config.csrfToken },
                });
                const d = await r.json();
                if (d.success) {
                    try { localStorage.removeItem('cam_analyzer_lane_width_' + currentSessionId); } catch (e) { /* noop */ }
                    alert('Synchro .rec OK :\nscale=' + d.gps_time_scale + '  offset=' + d.gps_time_offset + 's'
                          + (d.lane_width_m ? '\nlargeur voie=' + d.lane_width_m + 'm' : '') + '\n(' + d.rec + ')');
                    loadSession(currentSessionId);
                } else { alert('Sync .rec : ' + (d.error || '?')); }
            } catch (e) { alert('Sync .rec échec : ' + e.message); }
            finally { _srb.disabled = false; _srb.innerHTML = _t0; }
        };
        // Largeur de voie (gabarit vue de dessus) : slider + persistance + re-render live.
        const _lw = document.getElementById('laneWidthSlider');
        if (_lw) {
            _lw.oninput = () => {
                laneWidthM = parseFloat(_lw.value) || 3.5;
                const _lwl = document.getElementById('laneWidthVal'); if (_lwl) _lwl.textContent = laneWidthM.toFixed(1) + 'm';
                // Override manuel PAR SESSION (gagne sur l'auto au rechargement).
                try { if (currentSessionId) localStorage.setItem('cam_analyzer_lane_width_' + currentSessionId, String(laneWidthM)); } catch (e) { /* noop */ }
                {
                    const _t = playheadT();
                    topDownLastRender = -999; updateMiniMapShuttle(_t);
                    if (showLaneVideo) updateDetectionOverlay(_t);   // gabarit vidéo suit le slider
                }
            };
        }
        // Toggle gabarit de voie SUR la vidéo (calibration visuelle de la largeur).
        const _lvb = document.getElementById('laneVideoBtn');
        if (_lvb) _lvb.onclick = () => {
            showLaneVideo = !showLaneVideo;
            _lvb.classList.toggle('btn-secondary', showLaneVideo);
            _lvb.classList.toggle('btn-outline-secondary', !showLaneVideo);
            updateDetectionOverlay(playheadT());
        };
        // Hauteur caméra (projection sol→image du gabarit vidéo) + persistance.
        const _chs = document.getElementById('camHeightSlider');
        if (_chs) {
            try { const sv = localStorage.getItem('cam_analyzer_cam_height'); if (sv) laneCamHeightM = parseFloat(sv) || 2.4; } catch (e) { /* noop */ }
            _chs.value = laneCamHeightM;
            const _ch0 = document.getElementById('camHeightVal'); if (_ch0) _ch0.textContent = laneCamHeightM.toFixed(1) + 'm';
            _chs.oninput = () => {
                laneCamHeightM = parseFloat(_chs.value) || 1.3;
                const _l = document.getElementById('camHeightVal'); if (_l) _l.textContent = laneCamHeightM.toFixed(1) + 'm';
                try { localStorage.setItem('cam_analyzer_cam_height', String(laneCamHeightM)); } catch (e) { /* noop */ }
                if (showLaneVideo) updateDetectionOverlay(playheadT());
            };
        }
        // ── Persistance des BASCULES vue de dessus (les sliders persistaient déjà) ──
        // Chaque bouton repartait OFF au rechargement de page. On restaure l'état
        // mémorisé en REJOUANT le handler du bouton (état + classes CSS + re-render
        // en un seul chemin), puis on enveloppe le handler pour mémoriser les clics.
        try {
            [['cam_analyzer_td_360', _tdb, () => topDown360],
             ['cam_analyzer_td_pred', _pb, () => usePrediction],
             ['cam_analyzer_td_parked', _hpb, () => hideParked],
             ['cam_analyzer_td_lanevid', _lvb, () => showLaneVideo],
             ['cam_analyzer_td_live', _lab, () => liveMode]].forEach(([key, btn, get]) => {
                if (!btn || !btn.onclick) return;
                if (localStorage.getItem(key) === '1' && !get()) btn.onclick();
                const _prev = btn.onclick;
                btn.onclick = () => {
                    _prev();
                    try { localStorage.setItem(key, get() ? '1' : '0'); } catch (e) { /* noop */ }
                };
            });
        } catch (e) { /* noop */ }
        // Offset GPS↔vidéo : ajustement en direct (re-aligne la navette/objets) + save.
        const _goInput = document.getElementById('gpsOffsetInput');
        const _goSlider = document.getElementById('gpsOffsetSlider');
        const _applyOffset = (v) => {
            gpsTimeOffset = parseFloat(v) || 0;
            if (_goInput) _goInput.value = gpsTimeOffset;
            if (_goSlider) _goSlider.value = gpsTimeOffset;
            // Forcer le re-render (le throttle de la vue de dessus skippe sinon car le
            // temps vidéo ne bouge pas pendant le drag) → recalage navette + objets live.
            topDownLastRender = -999;
            if (currentSessionId) updateMiniMapShuttle(playheadT());
        };
        if (_goInput) _goInput.oninput = () => _applyOffset(_goInput.value);
        if (_goSlider) _goSlider.oninput = () => _applyOffset(_goSlider.value);
        const _goSave = document.getElementById('gpsOffsetSaveBtn');
        if (_goSave) _goSave.onclick = async () => {
            if (!currentSessionId) return;
            try {
                const r = await fetch(`${config.urls.deleteSession}${currentSessionId}/gps-offset/`, {
                    method: 'POST', headers: { 'X-CSRFToken': config.csrfToken, 'Content-Type': 'application/json' },
                    body: JSON.stringify({ gps_time_offset: gpsTimeOffset }),
                });
                const d = await r.json();
                if (d.success) { _goSave.textContent = '✓'; setTimeout(() => { _goSave.textContent = '💾'; }, 1200); }
                else alert('Échec sauvegarde offset : ' + (d.error || '?'));
            } catch (e) { alert('Échec : ' + e.message); }
        };

        // Contrôles de VUE minimalistes superposés (icônes seules) : plein écran + suivi.
        if (document.getElementById('mapFullscreenBtn')) return;   // overlay ajouté 1×
        const ctrl = L.control({ position: 'topright' });
        ctrl.onAdd = function () {
            const div = L.DomUtil.create('div', 'leaflet-bar');
            div.style.cssText = 'background:#1e1e24;padding:3px;display:flex;flex-direction:column;gap:3px;';
            div.innerHTML =
                '<button id="mapFullscreenBtn" class="btn btn-sm btn-outline-emphasis" style="padding:1px 7px;" title="Plein écran de la carte">⛶</button>'
                + '<button id="followToggleBtn" class="btn btn-sm btn-outline-warning" style="padding:1px 7px;" title="Recentrage auto en lecture">🎯</button>';
            L.DomEvent.disableClickPropagation(div);   // clic bouton ≠ déplacement carte
            return div;
        };
        ctrl.addTo(miniMap);
        wire('mapFullscreenBtn', toggleMapFullscreen);
        const fb = document.getElementById('followToggleBtn');
        if (fb) {
            fb.style.opacity = topDownAutoFollow ? '1' : '0.45';
            fb.onclick = () => {
                topDownAutoFollow = !topDownAutoFollow;
                fb.style.opacity = topDownAutoFollow ? '1' : '0.45';
                fb.title = `Recentrage auto : ${topDownAutoFollow ? 'ON' : 'OFF'}`;
            };
        }
        // Recaler la carte Leaflet à chaque entrée/sortie de plein écran.
        document.addEventListener('fullscreenchange', () => {
            if (miniMap) setTimeout(() => miniMap.invalidateSize(), 60);
        });
    }

    // Plein écran de la carte (comme les tuiles vidéo) — sur le wrapper pour que
    // les contrôles superposés suivent ; invalidateSize géré par le listener ci-dessus.
    function toggleMapFullscreen() {
        const wrap = document.getElementById('camAnalyzerMapWrap');
        if (!wrap) return;
        const fsEl = document.fullscreenElement || document.webkitFullscreenElement;
        if (fsEl) {
            (document.exitFullscreen || document.webkitExitFullscreen).call(document);
        } else {
            (wrap.requestFullscreen || wrap.webkitRequestFullscreen).call(wrap);
        }
    }

    // Test SAM3 sur la frame front courante : lance la tâche gpu, poll le résultat,
    // affiche masks + scores et les dessine sur la vidéo front. Si calibrate=true,
    // calibre la vue de dessus depuis le meilleur passage détecté (chaîne 1 frame).
    async function runSam3Test(calibrate = false) {
        if (!currentSessionId || !cameras['front']) { alert('Charge une session avec caméra front.'); return; }
        const conf = parseFloat(prompt('Seuil de confiance min (0 = tout afficher) :', '0') || '0') || 0;
        const t = parseFloat(syncSeekBar.value) || 0;
        const fps = cameras['front'].fps || 12;
        const frameNumber = Math.round(t * fps);
        const btnId = calibrate ? 'sam3CalibBtn' : 'sam3TestBtn';
        const label = calibrate ? '📐 Calib. SAM3' : '🔬 Test SAM3';
        const btn = document.getElementById(btnId);
        if (btn) { btn.disabled = true; btn.textContent = calibrate ? '📐 …' : '🔬 …'; }
        try {
            const r = await fetch(`${config.urls.updateSession}${currentSessionId}/sam3-test/`, {
                method: 'POST', headers: { 'X-CSRFToken': config.csrfToken, 'Content-Type': 'application/json' },
                body: JSON.stringify({ position: 'front', frame_number: frameNumber, min_confidence: conf, calibrate }),
            });
            const d = await r.json();
            if (!d.success) { alert('Échec : ' + (d.error || '?')); return; }
            for (let i = 0; i < 60; i++) {
                await new Promise(res => setTimeout(res, 2000));
                const rr = await fetch(`${config.urls.updateSession}${currentSessionId}/sam3-test-result/`);
                const res = await rr.json();
                if (res.status === 'done') {
                    const scores = (res.markings || []).map(m => `${m.label}:${m.confidence}`).join(', ') || '(aucun mask)';
                    let msg = `SAM3 frame ${res.frame_number} : ${res.count} mask(s)\n${scores}\nPrompts: ${(res.prompts || []).join(' | ')}`;
                    const c = res.calibration;
                    if (c) {
                        msg += c.ok
                            ? `\n\n✅ Calibration [${c.position}] OK — RMS ${c.rms_error_m} m. Vue de dessus mise à jour.`
                            : `\n\n❌ Calibration : ${c.error || 'échec'}`;
                    }
                    alert(msg);
                    lastSam3TestOverlay = { time: t, res };
                    drawSam3TestMarkings(res);
                    // Calibration réussie → recharger la session (distances sol + vue de dessus).
                    if (c && c.ok) loadSession(currentSessionId);
                    return;
                }
                if (res.status === 'error') { alert('SAM3 : ' + (res.error || '?')); return; }
            }
            alert('Test SAM3 : délai dépassé (le modèle charge ~30 s, réessaie).');
        } catch (e) { alert('Échec : ' + e.message); }
        finally { if (btn) { btn.disabled = false; btn.textContent = label; } }
    }

    // Copie un instantané de synchro de l'instant courant (temps vidéo, frames &
    // offsets par caméra, fix GPS interpolé, détections front) dans le presse-papier
    // → l'utilisateur le colle pour un debug contextualisé (comparé à la BDD).
    function copyDebugInfo() {
        const t = parseFloat(syncSeekBar && syncSeekBar.value) || 0;
        const L = [];
        L.push('=== WAMA cam_analyzer debug ===');
        L.push('session: ' + currentSessionId);
        L.push('sync_time_s: ' + t.toFixed(3));
        let frontFrame = null;
        ['front', 'rear', 'left', 'right'].forEach(pos => {
            const c = cameras[pos];
            if (!c) return;
            const off = c.time_offset || 0;
            const fps = c.fps || 0;
            const vt = t + off;
            const fn = fps ? Math.round(vt * fps) : '?';
            let ndet = '?';
            const dd = detectionData[pos];
            if (dd && dd.frames && dd.frames.length) {
                let best = null, bd = Infinity;
                for (const fr of dd.frames) {
                    const ts = (fr.timestamp != null) ? fr.timestamp : (fps ? fr.frame_number / fps : 0);
                    const dv = Math.abs(ts - vt);
                    if (dv < bd) { bd = dv; best = fr; }
                }
                ndet = best ? (best.detections || []).length : 0;
                if (pos === 'front') frontFrame = best;
            }
            L.push(`cam ${pos}: video_time=${vt.toFixed(3)}s frame=${fn} fps=${fps} offset=${off} dets=${ndet}`);
        });
        const g = findGpsAtTime(t);
        if (g) {
            const f = (v, n) => (typeof v === 'number' ? v.toFixed(n) : '?');
            L.push(`gps@t: ts=${f(g.ts, 3)}s lat=${f(g.lat, 7)} lon=${f(g.lon, 7)} heading=${f(g.heading, 1)}deg speed=${f(g.speed, 2)}`);
        } else {
            L.push('gps@t: (aucun fix)');
        }
        if (cachedGpsTrack && cachedGpsTrack.length) {
            const a = cachedGpsTrack[0], b = cachedGpsTrack[cachedGpsTrack.length - 1];
            L.push(`gps_track: ${cachedGpsTrack.length} fixes span [${a.ts.toFixed(2)}..${b.ts.toFixed(2)}]s`);
        }
        if (frontFrame) {
            L.push(`front_frame: number=${frontFrame.frame_number} ts=${(frontFrame.timestamp != null ? frontFrame.timestamp : 0).toFixed(3)}s`);
            (frontFrame.detections || []).slice(0, 12).forEach(d => {
                L.push(`  - ${d.class_name || d.type || '?'} id=${d.track_id != null ? d.track_id : ''} conf=${d.confidence != null ? Number(d.confidence).toFixed(2) : ''}`
                    + ` bbox=${JSON.stringify(d.bbox || [])} dist_long=${d.dist_longitudinal_m != null ? d.dist_longitudinal_m : ''}`
                    + ` ground_xy=${d.ground_xy ? JSON.stringify(d.ground_xy) : ''}`);
            });
        }
        const txt = L.join('\n');
        const done = () => alert('Debug copié dans le presse-papier ✔\nColle-le dans le chat.');
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(txt).then(done, () => prompt('Copie manuelle :', txt));
        } else {
            prompt('Copie manuelle :', txt);
        }
    }

    function drawSam3TestMarkings(res) {
        const canvas = document.getElementById('canvas-front');
        const video = document.getElementById('video-front');
        if (!canvas || !video) return;
        const srcW = res.width || (cameras['front'] && cameras['front'].width);
        const srcH = res.height || (cameras['front'] && cameras['front'].height);
        if (!srcW || !srcH) return;
        // Synchro identique à drawDetections : recaler la taille interne du canvas
        // sur la vidéo affichée AVANT le letterbox (sinon overlay décalé).
        const rect = video.getBoundingClientRect();
        if (Math.round(rect.width) !== canvas.width || Math.round(rect.height) !== canvas.height) {
            canvas.width = Math.round(rect.width);
            canvas.height = Math.round(rect.height);
        }
        const ctx = canvas.getContext('2d');
        const cw = canvas.width, ch = canvas.height;
        const videoAR = srcW / srcH, containerAR = cw / ch;
        let drawW, drawH, ox, oy;
        if (videoAR > containerAR) { drawW = cw; drawH = cw / videoAR; ox = 0; oy = (ch - drawH) / 2; }
        else { drawH = ch; drawW = ch * videoAR; ox = (cw - drawW) / 2; oy = 0; }
        const sx = drawW / srcW, sy = drawH / srcH;
        (res.markings || []).forEach(m => {
            const poly = m.polygon;
            if (!Array.isArray(poly) || poly.length < 3) return;
            ctx.beginPath();
            poly.forEach(([px, py], i) => { const x = ox + px * sx, y = oy + py * sy; i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
            ctx.closePath();
            ctx.strokeStyle = '#00ff88'; ctx.lineWidth = 2; ctx.stroke();
            ctx.fillStyle = 'rgba(0,255,136,0.2)'; ctx.fill();
        });
    }

    function escapeHtml(str) {
        const div = document.createElement('div');
        div.textContent = str;
        return div.innerHTML;
    }

    // Le panneau « Affichage » (2026-12-26) : le panneau COMMUN (`WamaOverlayLayers.panel`) avec les
    // couches que le lecteur DÉCLARE (`cam_analyzer_player`), une colonne par famille d'objets de la
    // session (`renderClassChart`), et le filtre de confiance à l'affichage (sans ré-analyse) — gardé
    // par ce navigateur ; tant qu'on n'y a pas touché, il suit le seuil du profil
    // (`applyProfileConfidence`). Monté UNE fois, à l'ouverture de la page : il ne dépend pas de la
    // carte (il vivait dans `addMapControls`, d'où un bouton sans effet avant la première session,
    // vu par le geste nocturne). Un changement redessine vidéos et vue de dessus d'une session ouverte.
    function mountDisplayPanel() {
        try {
            const saved = localStorage.getItem('cam_analyzer_min_conf');
            if (saved !== null) { overlayMinConf = parseFloat(saved) || 0; overlayMinConfChosen = true; }
        } catch (e) { /* noop */ }
        const host = document.getElementById('overlayDisplayPanel');
        const button = document.getElementById('overlayDisplayBtn');
        const redraw = () => {
            if (!currentSessionId) return;
            const t = playheadT();
            updateDetectionOverlay(t);
            topDownLastRender = -999; updateMiniMapShuttle(t);   // top-down cohérent
        };
        if (host && window.WamaOverlayLayers) {
            overlayPanel = window.WamaOverlayLayers.panel(host,
                window.WamaOverlayLayers.forBrick('cam_analyzer_player'), {
                    storageKey: 'cam_analyzer_overlay_sections_open',
                    confidence: {
                        value: overlayMinConf, min: 0, max: 0.95, step: 0.05,
                        title: "Masque à l'affichage les détections (véhicules, piétons…) dont la confiance est plus faible — sur la vidéo et la vue de dessus, sans ré-analyse. Au départ : le seuil de détection du profil.",
                        onInput: (v) => {
                            overlayMinConf = v;
                            overlayMinConfChosen = true;
                            try { localStorage.setItem('cam_analyzer_min_conf', String(v)); } catch (e) { /* noop */ }
                            redraw();
                        },
                    },
                });
            window.WamaOverlayLayers.subscribe(redraw);
        }
        if (button && host) button.onclick = () => {
            host.classList.toggle('d-none');
            button.classList.toggle('active', !host.classList.contains('d-none'));
        };
    }

    // =========================================================================
    // Init
    // =========================================================================

    mountDisplayPanel();
    initDropZones();
    setupTimeSync();
    initExportButtons();
    setupRightPanelExports();

    // Restore the previously active session from localStorage (per user) so a
    // page refresh (F5) keeps the user where they were.
    (async () => {
        await loadSessions();
        const storedId = loadActiveSessionId();
        if (storedId) {
            // Only restore if the session still exists in the dropdown — handles
            // sessions deleted from another tab.
            const found = Array.from(sessionSelect.options).some(o => o.value === storedId);
            if (found) {
                loadSession(storedId);
            } else {
                saveActiveSession(null);
            }
        }
    })();
});
