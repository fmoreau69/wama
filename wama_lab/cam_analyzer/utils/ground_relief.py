"""Passe « Relief du sol » et ⚑ ground_relief — la projection au sol suit le terrain au lieu d'un plan.

La projection au sol (`prediction_adapter.ground_ego`) suppose que la chaussée prolonge le plan qui porte la
navette. Une bosse, un creux ou une rue qui monte déplacent alors l'objet le long de son rayon. L'altitude est
publiée par l'IGN (LiDAR HD, 0,5 m) : la passe la télécharge une fois pour la zone du parcours, et la bascule fait
rencontrer chaque rayon au terrain. Le calcul est la brique pure `wama_data.functions.geo.terrain` ; ce module en
est l'adaptateur : où est la grille d'une session, quelle caméra, quelle hauteur, combien de points déplacés.

Mesuré le 2026-12-31 sur la copie de `4da52df3` : pas de gain établi. Mobiles affichés à plus de 3 m de la chaussée
11,5 → 10,7 %, dans la marge d'erreur ; l'essai du 30/12, fait par un script et non par ce module, annonçait 9,6 %
(chiffres et contreparties : `CHAINE`, levier 2).

UN SEUL point de correction pour tous ceux qui projettent (`SessionRelief.place`) : le tracking 360°, ses deux
mesures apprises (portée, inclinaison par l'écartement des garés), les dimensions des objets et le TTC/PET.
Restent sur sol plat : les marquages au sol (donc l'écart aux passages piétons et ⚑ marking_pitch), les lignes de
voie du recalage, les distances écrites à l'analyse (`tasks`, profil `geometry_enabled`), le plan de sol de la
profondeur (juste sous la navette) et la recherche homographique de l'inclinaison
(`homography_estimator._eval_params`, garés de 2 à 15 m). Celle-ci est le point de départ de la recherche de
⚑ offset_pitch_calib, faite, elle, sur le terrain ; mais elle sert TELLE QUELLE à la caméra de référence, et à toutes
quand cette bascule est éteinte. Mesuré le 2026-12-31 (même recherche, points ramenés sur le terrain) : avant et arrière
0°, gauche −1,5°, droite +2°, ces deux-là sur 13 et 14 garés seulement.
"""
import logging
import os

import numpy as np

logger = logging.getLogger(__name__)

#: Débord de la grille autour du parcours (m) : au-delà des 80 m où un rayon est suivi.
MARGIN_M = 100.0
#: Pas (m) au-delà duquel la grille ne décrit plus une chaussée : une trace GPS aberrante a étiré la zone.
MAX_STEP_M = 2.0
#: Le rapport de la passe : un point de parcours tous les 5 m, et la chaussée à ces distances devant et derrière.
REPORT_EVERY_M = 5.0
REPORT_RANGES_M = (10.0, 20.0, 30.0)
#: La vue fictive du rapport (à l'avant du véhicule), et sa hauteur (m) quand aucune caméra n'est calibrée.
REPORT_VIEW = 'report'
CAMERA_HEIGHT_M = 2.4


def grid_path(session) -> str:
    from django.conf import settings
    from wama.common.utils.media_paths import app_media_dir
    return os.path.join(settings.MEDIA_ROOT, app_media_dir('cam_analyzer', session.user_id, 'output'),
                        'terrain', str(session.id), 'terrain.npz')


def grid_digest(session):
    """L'empreinte de la grille SERVIE, lue dans la grille : le rapport de la passe s'écrit après elle, et un arrêt
    entre les deux ferait garder des mesures apprises sur l'ancienne."""
    with np.load(grid_path(session)) as grid:
        return str(grid['digest'])


def flat_reach_m(relief):
    """Jusqu'où (m, devant la caméra) lire un point de sol PLAT : plus loin quand un relief suit, car une rue qui
    monte peut le ramener à portée. `SessionRelief.place` applique ensuite la portée ordinaire."""
    from wama_data.functions.geo.terrain import RAY_MAX_M
    from .prediction_adapter import GROUND_REACH_M
    return GROUND_REACH_M if relief is None else RAY_MAX_M


def relief_in_service(session, features=None) -> bool:
    """⚑ ground_relief est allumée ET la passe a rangé une grille."""
    from .features import effective
    on = (effective(session) if features is None else features).get('ground_relief', False)
    return bool(on) and os.path.isfile(grid_path(session))


class SessionRelief:
    """Le terrain d'une session, vu par ses caméras. Compte ce qu'il déplace : un A/B se chiffre."""

    def __init__(self, local, geo, heights):
        self._local, self._geo, self._heights = local, geo, heights
        self._shifts, self.unreached, self.flat = [], 0, 0

    def place(self, ego, position, east, north, heading_deg):
        """Le point au sol `ego` (latéral, longitudinal, axe de la caméra), ramené sur le terrain. None si le rayon
        n'y touche pas à portée utile : l'appelant prend son repli, comme pour un point hors de portée. Un point que
        le sol plat mettait déjà hors de portée (`flat_reach_m`) n'est rendu que si le terrain l'y ramène."""
        from .prediction_adapter import GROUND_REACH_M
        height = self._heights.get(position)
        if ego is None or not height:
            return ego if ego is None or ego[1] < GROUND_REACH_M else None
        g = self._geo[position]
        found = self._local.on_ground(ego, g['yaw'], g['mount'], height, east, north, heading_deg)
        if ego[1] >= GROUND_REACH_M and (found is None or found[1] >= GROUND_REACH_M):
            return None                                   # hors de portée sur sol plat, et sur le terrain aussi
        if found is None:
            self.unreached += 1
            return None
        if found is ego:                                  # altitude manquante sur le rayon : resté à plat, et compté
            self.flat += 1
            return ego
        self._shifts.append(float(np.hypot(*found) - np.hypot(*ego)))
        return found

    def at(self, position, east, north, heading_deg):
        """`place` pour une image donnée : une fonction du seul point (`multicam_tracker.range_fix`)."""
        return lambda ego: self.place(ego, position, east, north, heading_deg)

    def report(self):
        moved = np.abs(self._shifts) if self._shifts else np.zeros(1)
        return {'placed': len(self._shifts), 'unreached': self.unreached, 'flat': self.flat,
                'shift_p50_m': round(float(np.median(moved)), 2), 'shift_p90_m': round(float(np.percentile(moved, 90)), 2)}


def _heights(session):
    calib = (session.config or {}).get('ground_calib') or {}
    return {p: v.get('height_m') for p, v in calib.items() if isinstance(v, dict)}


def session_relief(session, to_local, geo, features):
    """Le relief à appliquer, ou None : bascule éteinte, ou grille absente (dit au journal — l'écran le dit par la
    ligne de la passe, et le résumé du tracking par `relief: None`)."""
    if not features.get('ground_relief', False):
        return None
    if not relief_in_service(session, features):
        logger.warning('⚑ ground_relief sans altitudes : passe « Relief du sol » à lancer, le sol reste plat')
        return None
    from wama_data.functions.geo.terrain import LocalRelief
    with np.load(grid_path(session)) as grid:
        return SessionRelief(LocalRelief(grid['z'], grid['box'], to_local), geo, _heights(session))


def relief_by_image(session, geo, features):
    """`f(point, caméra, image, cadence)` pour une passe qui ne suit pas la navette elle-même (« Dimensions des
    objets ») ; None quand il n'y a rien à appliquer."""
    if not relief_in_service(session, features):
        return None
    from .ego_pose import effective_gps_track
    from .prediction_adapter import (_shuttle_pose_at, antenna_offset, gps_time_mapping, make_local_frame,
                                     shuttle_trajectory)
    track = effective_gps_track(session)              # la pose que lit le tracking 360°
    if len(track) < 5:
        return None
    to_local = make_local_frame(track)
    path = shuttle_trajectory(track, to_local, antenna=antenna_offset(session))
    if len(path) < 5:
        return None
    relief, (scale, offset) = session_relief(session, to_local, geo, features), gps_time_mapping(session)
    return lambda point, position, image, fps: relief.place(
        point, position, *_shuttle_pose_at(path, image / fps * scale + offset))


def _relief_effect(relief, path):
    """De combien le terrain déplace un point de la CHAUSSÉE, devant et derrière la navette : à chaque portée, les
    points visés sont ceux où elle passe elle-même. Droit devant une caméra latérale, ce serait un talus ou un jardin."""
    where = np.array([[e, n] for _t, e, n, _h in path], float)
    travelled = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(where, axis=0).T))])
    stops = np.unique(np.searchsorted(travelled, np.arange(0.0, travelled[-1], REPORT_EVERY_M)))
    out = {}
    for reach in REPORT_RANGES_M:
        moved, unreached = [], 0
        for k in stops:
            east, north, heading = path[k][1:4]
            h = np.radians(heading)
            for ahead in (travelled[k] + reach, travelled[k] - reach):
                if not 0.0 <= ahead <= travelled[-1]:
                    continue
                de, dn = where[np.searchsorted(travelled, ahead)] - where[k]
                point = (de * np.cos(h) - dn * np.sin(h), de * np.sin(h) + dn * np.cos(h))
                found = relief.place(point, REPORT_VIEW, east, north, heading)
                if found is None:
                    unreached += 1
                else:
                    moved.append(np.hypot(*found) - np.hypot(*point))
        out[f'{reach:.0f}m'] = {'p50_m': round(float(np.median(np.abs(moved))), 2),
                                'p90_m': round(float(np.percentile(np.abs(moved), 90)), 2),
                                'unreached': unreached} if moved else None
    return out


def fetch_session_relief(session):
    """Le corps de la passe : altitudes de la zone du parcours, rangées, et leur effet attendu. Rend le rapport ;
    lève `TerrainUnavailable` quand l'IGN n'a pas d'altitude ici."""
    import hashlib
    from wama_data.functions.geo.terrain import LocalRelief, TerrainUnavailable, elevation_grid, grid_spans
    from .prediction_adapter import make_local_frame, shuttle_trajectory
    # la trace BRUTE : une grille ne dépend d'aucune bascule
    points = [p for p in (session.gps_track or []) if p.get('lat') and p.get('lon')]
    if len(points) < 5:
        raise TerrainUnavailable('pas de trace GPS : la zone à télécharger est inconnue')
    lat, lon = [p['lat'] for p in points], [p['lon'] for p in points]
    dlat = MARGIN_M / 111_320.0
    dlon = dlat / np.cos(np.radians((min(lat) + max(lat)) / 2.0))
    box = (min(lat) - dlat, float(min(lon) - dlon), max(lat) + dlat, float(max(lon) + dlon))
    step = grid_spans(*box)[2]
    if step > MAX_STEP_M:                                  # avant de télécharger
        raise TerrainUnavailable(f"zone trop étendue ({step:.1f} m par cellule) : parcours trop long, ou trace GPS aberrante")
    grid = elevation_grid(*box)
    to_local, heights = make_local_frame(points), _heights(session)
    path = shuttle_trajectory(points, to_local)
    if len(path) < 5:
        raise TerrainUnavailable('trace GPS sans cap : la navette ne peut pas être posée sur le terrain')
    known = [h for h in heights.values() if h]
    relief = SessionRelief(LocalRelief(grid['z'], grid['box'], to_local), {REPORT_VIEW: {'yaw': 0.0, 'mount': (0.0, 0.0)}},
                           {REPORT_VIEW: float(np.median(known)) if known else CAMERA_HEIGHT_M})
    report = {'rows': int(grid['z'].shape[0]), 'cols': int(grid['z'].shape[1]), 'step_m': grid['step_m'],
              'empty_share': grid['empty_share'], 'digest': hashlib.md5(grid['z'].tobytes()).hexdigest()[:12],
              'altitude_m': [round(float(np.nanmin(grid['z'])), 1), round(float(np.nanmax(grid['z'])), 1)],
              'effect': _relief_effect(relief, path)}
    # rangée en DERNIER : une passe en échec ne laisse pas une grille que le tracking servirait
    target = grid_path(session)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    partial = f'{target}.{os.getpid()}.part.npz'       # une grille à moitié écrite ne se lit jamais
    try:
        np.savez(partial, z=grid['z'], box=np.array(grid['box']), digest=np.array(report['digest']))
        os.replace(partial, target)
    finally:
        if os.path.exists(partial):
            os.remove(partial)
    return report
