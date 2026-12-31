"""RELIEF du sol — altitudes publiques, et ce qu'elles changent à une distance lue au sol par une caméra.

Une projection au sol suppose un sol PLAT, prolongement de celui qui porte le véhicule. Là où la chaussée monte,
le rayon la touche plus tôt : l'objet est placé trop loin ; là où elle descend, trop près. L'altitude du terrain
est publiée (IGN, LiDAR HD) : elle ne s'estime donc pas à l'image, elle se lit.

Trois temps :
  1. `elevation_grid()` — la grille d'altitudes d'une zone, téléchargée (mètres, nord en haut) ;
  2. `LocalRelief` — la même grille dans un repère local en mètres, interpolée, et le plan que porte le véhicule ;
  3. `LocalRelief.on_ground()` — le point au sol d'un rayon : l'ENTRÉE est le point que donne le sol plat, la
     sortie celui où ce même rayon rencontre le terrain. La direction ne change pas, seule la distance bouge.

La projection plate est juste sous le véhicule et sa pente constante y est déjà comprise (l'inclinaison des
caméras est mesurée par rapport à la chaussée qui le porte) : seul l'ÉCART du terrain à ce plan compte. Un sol
plat ou une pente constante ne changent donc rien (`tests_terrain`).

Limites : c'est le SOL NU. Sur un pont, l'altitude peut être celle du dessous (non vérifié) ; une bordure de
trottoir n'y est qu'à la résolution de la grille.

Couverture : France, là où le LiDAR HD est publié. Ailleurs `elevation_grid` lève `TerrainUnavailable` : une ZONE
sans altitude ne se lit jamais comme un sol plat. Un trou isolé (`MAX_EMPTY_SHARE` du rectangle au plus) laisse, lui,
les points qui le traversent où le sol plat les met : l'appelant les reconnaît (le même objet est rendu) et les compte.
"""
import math

import numpy as np

#: Modèle numérique de TERRAIN (sol nu, sans véhicules, arbres ni bâtiments) du LiDAR HD de l'IGN.
LAYER_TERRAIN = 'IGNF_LIDAR-HD_MNT_ELEVATION.ELEVATIONGRIDCOVERAGE.WGS84G'
#: Pas de la grille (m) : celui de la publication.
STEP_M = 0.5
#: Côté maximal (cellules) d'une requête au serveur d'images de l'IGN.
TILE_CELLS = 2000
#: Au-delà, le pas s'élargit : 40 millions de cellules tiennent en 160 Mo.
MAX_CELLS = 40_000_000
#: En dessous, le serveur dit « pas de donnée » (aucune terre émergée française n'est si basse).
NO_DATA_BELOW_M = -100.0
#: Part de cellules sans altitude au-delà de laquelle la zone n'est pas couverte.
MAX_EMPTY_SHARE = 0.05

#: Le plan que porte le véhicule : du pare-chocs arrière à l'avant (m, depuis le centre arrière), et sa demi-voie.
BODY_ALONG_M = (-1.0, 6.0)
BODY_HALF_TRACK_M = 1.5
#: Dévers au-delà duquel ce n'est plus une chaussée (bordure ou talus sous une roue) : borné.
MAX_CROSS_SLOPE = 0.04
#: Le rayon s'échantillonne au quart de mètre, jusqu'au bord d'un champ de 110° à 40 m devant ; un point que le
#: terrain REPOUSSE à plus de 40 m devant la caméra n'est plus une mesure.
RAY_STEP_M = 0.25
RAY_MAX_M = 80.0
MAX_FORWARD_M = 40.0

_M_PER_DEG = 111_320.0


class TerrainUnavailable(RuntimeError):
    """Pas d'altitude pour cette zone (réseau, réponse inattendue, ou zone non couverte)."""


def _fetch_tile(lat0, lon0, lat1, lon1, width, height, timeout_s=90):
    """Altitudes (m) d'un rectangle, `height` × `width`, nord en haut — ou `TerrainUnavailable`."""
    import requests
    from wama.common.external_sources import base_url
    from wama.common.utils.http_proxy import outbound_proxies
    try:
        r = requests.get(base_url('ign_geoplateforme') + '/wms-r/wms', params={
            'SERVICE': 'WMS', 'VERSION': '1.3.0', 'REQUEST': 'GetMap', 'LAYERS': LAYER_TERRAIN, 'STYLES': 'normal',
            # WMS 1.3.0 en EPSG:4326 : latitude d'abord (l'inverse du WFS, cf. `ign_vector`)
            'CRS': 'EPSG:4326', 'BBOX': f'{lat0},{lon0},{lat1},{lon1}',
            'WIDTH': width, 'HEIGHT': height, 'FORMAT': 'image/x-bil;bits=32',
        }, timeout=timeout_s, proxies=outbound_proxies('CAM_ANALYZER_ORTHO_PROXY'))
        r.raise_for_status()
    except requests.RequestException as exc:
        raise TerrainUnavailable(f'altitudes IGN injoignables ({type(exc).__name__})') from exc
    if len(r.content) != width * height * 4:       # une erreur du serveur arrive en XML, avec un code 200
        raise TerrainUnavailable('réponse inattendue du serveur IGN : ce ne sont pas des altitudes')
    return np.frombuffer(r.content, '<f4').reshape(height, width)


def grid_spans(lat_min, lon_min, lat_max, lon_max, step_m=STEP_M):
    """(largeur m, hauteur m, pas m) de la grille d'un rectangle : le pas s'élargit sur une très grande zone."""
    m_lon = _M_PER_DEG * math.cos(math.radians((lat_min + lat_max) / 2.0))
    span_x, span_y = (lon_max - lon_min) * m_lon, (lat_max - lat_min) * _M_PER_DEG
    if span_x <= 0 or span_y <= 0:
        raise ValueError('rectangle vide')
    return span_x, span_y, max(float(step_m), math.sqrt(span_x * span_y / MAX_CELLS))


def elevation_grid(lat_min, lon_min, lat_max, lon_max, step_m=STEP_M):
    """Grille d'altitudes d'un rectangle. Rend `{'z': tableau (nord en haut, mètres), 'box': (lat_min, lon_min,
    lat_max, lon_max), 'step_m', 'empty_share'}`. Zone non couverte ou serveur muet : `TerrainUnavailable`."""
    span_x, span_y, step = grid_spans(lat_min, lon_min, lat_max, lon_max, step_m)
    width, height = max(2, int(span_x / step)), max(2, int(span_y / step))
    z = np.empty((height, width), np.float32)
    for top in range(0, height, TILE_CELLS):
        rows = min(TILE_CELLS, height - top)
        for left in range(0, width, TILE_CELLS):
            cols = min(TILE_CELLS, width - left)
            z[top:top + rows, left:left + cols] = _fetch_tile(
                lat_max - (lat_max - lat_min) * (top + rows) / height, lon_min + (lon_max - lon_min) * left / width,
                lat_max - (lat_max - lat_min) * top / height, lon_min + (lon_max - lon_min) * (left + cols) / width,
                cols, rows)
    empty = ~np.isfinite(z) | (z < NO_DATA_BELOW_M)
    share = float(empty.mean())
    if share > MAX_EMPTY_SHARE:
        raise TerrainUnavailable(f'{100 * share:.0f} % de la zone est sans altitude (LiDAR HD non publié ici ?)')
    z[empty] = np.nan
    return {'z': z, 'box': (lat_min, lon_min, lat_max, lon_max), 'step_m': round(step, 3), 'empty_share': round(share, 4)}


class LocalRelief:
    """La grille d'altitudes dans un repère local en mètres (`to_local(lat, lon) → (est, nord)`)."""

    def __init__(self, z, box, to_local):
        self._z = np.asarray(z, np.float32)
        lat0, lon0, lat1, lon1 = (float(v) for v in box)
        self._e0, self._n0 = to_local(lat0, lon0)
        self._e1, self._n1 = to_local(lat1, lon1)
        self._along = np.arange(RAY_STEP_M * 2, RAY_MAX_M, RAY_STEP_M)
        self._body = (None, None)

    def altitude(self, east, north):
        """Altitude (m) interpolée entre les quatre cellules voisines ; NaN hors de la grille ou sans donnée."""
        h, w = self._z.shape
        x = (np.asarray(east, float) - self._e0) / (self._e1 - self._e0) * w - 0.5
        y = (self._n1 - np.asarray(north, float)) / (self._n1 - self._n0) * h - 0.5
        inside = (x >= -0.5) & (x <= w - 0.5) & (y >= -0.5) & (y <= h - 0.5)
        i = np.clip(np.floor(np.where(inside, y, 0)).astype(int), 0, h - 2)
        j = np.clip(np.floor(np.where(inside, x, 0)).astype(int), 0, w - 2)
        a, b, z = y - i, x - j, self._z
        out = (z[i, j] * (1 - a) * (1 - b) + z[i, j + 1] * (1 - a) * b
               + z[i + 1, j] * a * (1 - b) + z[i + 1, j + 1] * a * b)
        return np.where(inside, out, np.nan)

    def body_plane(self, east, north, heading_deg):
        """Le plan de chaussée qui PORTE le véhicule : (avant, droite, altitude à l'origine, pente, dévers)."""
        stance = (east, north, heading_deg)
        if self._body[0] == stance:                 # tous les objets d'une image partagent la même pose
            return self._body[1]
        h = math.radians(heading_deg)
        fwd, right = (math.sin(h), math.cos(h)), (math.cos(h), -math.sin(h))
        g = np.arange(BODY_ALONG_M[0], BODY_ALONG_M[1] + 0.01, 0.5)
        z = self.altitude(east + g * fwd[0], north + g * fwd[1])
        centred = g - g.mean()
        slope = float((z * centred).sum() / (centred ** 2).sum())
        z0 = float(z.mean() - slope * g.mean())
        mid = (BODY_ALONG_M[0] + BODY_ALONG_M[1]) / 2.0
        t = np.arange(-BODY_HALF_TRACK_M, BODY_HALF_TRACK_M + 0.01, 0.5)
        across = self.altitude(east + mid * fwd[0] + t * right[0], north + mid * fwd[1] + t * right[1])
        cross = float(np.clip((across * t).sum() / (t ** 2).sum(), -MAX_CROSS_SLOPE, MAX_CROSS_SLOPE))
        self._body = (stance, (fwd, right, z0, slope, cross))
        return self._body[1]

    def on_ground(self, point, yaw_deg, mount, height_m, east, north, heading_deg):
        """Où le rayon qui donne `point` sur un sol PLAT rencontre le terrain.

        `point` = (latéral, longitudinal) dans l'axe de la caméra, `yaw_deg` et `mount` (droite, avant) son montage
        sur le véhicule, `height_m` sa hauteur au-dessus de la chaussée, puis la pose du véhicule. Rend le point
        déplacé le long du même rayon ; None si le terrain le repousse au-delà de `MAX_FORWARD_M` devant la caméra
        ou si le rayon ne le touche plus (une pente qui fuit) ; `point` tel quel si l'altitude manque sur le rayon,
        ou s'il est plus loin que le rayon suivi. Sur un sol plat, `point` est rendu où qu'il soit."""
        reach = math.hypot(point[0], point[1])
        if not 0 < reach < self._along[-1] or height_m <= 0:
            return point
        fwd, right, z0, slope, cross = self.body_plane(east, north, heading_deg)
        yaw = math.radians(yaw_deg)
        ux = (point[1] * math.sin(yaw) + point[0] * math.cos(yaw)) / reach
        uy = (point[1] * math.cos(yaw) - point[0] * math.sin(yaw)) / reach
        x, y = mount[0] + self._along * ux, mount[1] + self._along * uy
        relief = (self.altitude(east + y * fwd[0] + x * right[0], north + y * fwd[1] + x * right[1])
                  - (z0 + slope * y + cross * x))
        clearance = height_m * (1.0 - self._along / reach) - relief       # hauteur du rayon au-dessus du terrain
        # les deux premiers points sont sous le véhicule : le rayon n'y touche rien
        hit = np.flatnonzero(clearance[2:] <= 0)
        end = int(hit[0]) + 2 if len(hit) else len(clearance) - 1
        if not np.isfinite(clearance[:end + 1]).all():
            return point
        if not len(hit):
            return None
        before, after = clearance[end - 1], clearance[end]
        found = (self._along[end - 1] + RAY_STEP_M * before / (before - after)) if before > 0 else self._along[end]
        if found > reach + RAY_STEP_M and point[1] * found / reach >= MAX_FORWARD_M:
            return None
        return point[0] * found / reach, point[1] * found / reach


# ── Manifeste ─────────────────────────────────────────────────────────────────────────
from wama.common.catalog.function_catalog import (  # noqa: E402
    FunctionCategory, FunctionSpec, ParamSpec, PortSpec, register)
from wama.common.catalog.data_types import DataType  # noqa: E402


def _corner(key, label, limit, what):
    return ParamSpec(key, 'float', None, -limit, limit, unit='°', description=what, label=label)


SPEC_ELEVATION_GRID = register(FunctionSpec(
    key='ign_elevation_grid',
    name="Altitudes du terrain IGN (LiDAR HD)",
    description="Grille d'altitudes du sol nu d'un rectangle, au pas de 0,5 m, depuis le LiDAR HD de l'IGN. Sert à "
                "placer au sol ce qu'une caméra embarquée voit quand la chaussée n'est pas plate. Une zone sans "
                "altitude est une ERREUR dite, jamais un sol plat.",
    category=FunctionCategory.TRANSFORM,
    tags=['geo', 'ign', 'reference', 'network', 'france', 'relief'],
    inputs=[],
    # `TABLE` faute d'un type « raster géoréférencé » : même écart que les autres sources IGN (`ign_vector`).
    outputs=[PortSpec('elevation', DataType.TABLE, produced_fields=['z', 'box', 'step_m', 'empty_share'],
                      description='Grille (lignes du nord au sud, mètres), son rectangle et son pas.')],
    params=[_corner('lat_min', 'Latitude sud', 90.0, 'Bord sud du rectangle (WGS84).'),
            _corner('lon_min', 'Longitude ouest', 180.0, 'Bord ouest du rectangle (WGS84).'),
            _corner('lat_max', 'Latitude nord', 90.0, 'Bord nord du rectangle (WGS84).'),
            _corner('lon_max', 'Longitude est', 180.0, 'Bord est du rectangle (WGS84).'),
            ParamSpec('step_m', 'float', STEP_M, 0.5, 25.0, unit='m', label='Pas',
                      description="Pas de la grille. 0,5 m = celui de la publication ; il s'élargit tout seul sur "
                                  "une très grande zone.")],
    cost={'network': True},
    projects=['ENA'],
    fn=elevation_grid,
))
