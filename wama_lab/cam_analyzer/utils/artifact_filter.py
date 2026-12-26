"""
Détecteur d'ARTEFACTS collés à l'image (reflets de vitrage, salissures) — chantier 1
du plan anti-faux-positifs (discuté/validé 2026-07-19).

Principe CINÉMATIQUE (aucune analyse d'image) : un reflet sur le vitrage de la navette
est collé aux coordonnées IMAGE — sa bbox ne bouge quasiment pas pendant des secondes
ALORS QUE LA NAVETTE AVANCE. Aucun objet réel ne fait ça : un objet du monde défile
dans l'image quand l'observateur se déplace. Critère :

    track par-caméra dont le centre bbox dérive < `max_px_drift` (RMS) pendant
    ≥ `min_dur_s`, alors que la navette s'est déplacée ≥ `min_shuttle_move_m`
    sur l'intervalle → ARTEFACT.

Consommation : `annotate_global_tracks` marque `artifact: true` sur les détections de
ces tracks (jamais supprimées — bascule ⚑ `artifact_filter` pour les masquer à
l'affichage et les exclure du tracking). Statistique pure sur les détections
existantes → rétroactif sur toutes les sessions.
"""
import logging
import math

logger = logging.getLogger(__name__)


def _shuttle_positions(session):
    """[(t_vidéo, e, n)] depuis la piste GPS (conversion temps GPS → vidéo)."""
    from .ego_pose import effective_gps_track   # ⚑ shuttle_filter : filtrée si ON, sinon brute
    gt = effective_gps_track(session)
    if len(gt) < 2:
        return []
    from .prediction_adapter import make_local_frame, gps_time_mapping
    to_local = make_local_frame(gt)
    scale, off = gps_time_mapping(session)
    out = []
    for p in gt:
        try:
            e, n = to_local(p['lat'], p['lon'])
            out.append(((float(p['ts']) - off) / scale, e, n))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def is_giant_reflection(det, iw, ih, area_frac=0.5, max_conf=0.55, unusable_frac=0.9):
    """Reflet « fantôme géant » (vitrage) : bbox couvrant > area_frac de l'image AVEC
    confiance < max_conf. Un vrai véhicule aussi gros serait détecté avec forte
    confiance. Complément géométrique du critère cinématique (bbox fixe) pour les
    reflets fragmentés qui bougent trop pour être « statiques en image ».
    Au-delà de `unusable_frac` de l'image, écartée QUELLE QUE SOIT la confiance (2026-09-29) :
    une boîte qui touche les quatre bords n'a aucune géométrie exploitable (ni contact sol, ni
    hauteur, ni centre) — mesuré : un « bus » conf 0,66 sur TOUTE la vue arrière (reflet),
    devenu un fantôme de bus superposé à la navette."""
    if det.get('type') in ('sam3_marking', 'road_mask'):
        return False
    conf = det.get('confidence')
    bb = det.get('bbox')
    if conf is None or not (isinstance(bb, (list, tuple)) and len(bb) >= 4):
        return False
    if not iw or not ih:
        return False
    frac = ((bb[2] - bb[0]) * (bb[3] - bb[1])) / float(iw * ih)
    if frac > unusable_frac:
        return True
    return conf < max_conf and frac > area_frac


def is_weak_large_box(det, iw, ih, area_frac=0.25, max_conf=0.35):
    """Grande boîte FAIBLE : plus de `area_frac` de l'image avec une confiance sous `max_conf`, en
    dessous du seuil des reflets géants (2026-12-26, ⚑ `weak_large_boxes`, affichage seul).

    Mesuré sur `4da52df3` (200 boîtes tirées, 50 par caméra, jugées à l'œil sur la vidéo) : sans
    piste par caméra, 110 sur 111 sont fausses (reflet de vitre ou du capot, façade prise pour un
    train, trottoir ; 1 douteuse) ; portées par une piste, 18 sur 89 sont de VRAIS véhicules proches,
    coupés par le bord (et 4 douteuses) — d'où la règle d'affichage qui ne vise que les boîtes sans
    piste, que le tracking 360° n'associe déjà pas. Miroir JS : `isWeakLargeBox` (index.js)."""
    if det.get('type') in ('sam3_marking', 'road_mask'):
        return False
    conf = det.get('confidence')
    bb = det.get('bbox')
    if conf is None or not (isinstance(bb, (list, tuple)) and len(bb) >= 4) or not iw or not ih:
        return False
    frac = ((bb[2] - bb[0]) * (bb[3] - bb[1])) / float(iw * ih)
    return conf < max_conf and frac > area_frac


def is_hidden_by_weak_large_boxes(det, iw, ih):
    """Ce que ⚑ `weak_large_boxes` masque EN PLUS à l'écran : une grande boîte faible, sans piste, que le
    seuil des reflets géants ne masquait pas déjà (miroir de `hiddenAsArtifact`, index.js). C'est le
    compte dit en console : il a d'abord inclus les reflets géants et oublié les classes que le tracking ne
    suit pas (« train ») — 4 503 annoncées à l'arrière pour 393 (2026-12-26)."""
    return (det.get('track_id') is None and det.get('source') != 'segmentation' and not det.get('predicted')
            and is_weak_large_box(det, iw, ih) and not is_giant_reflection(det, iw, ih))


def detect_static_artifacts(session, min_dur_s=10.0, max_px_drift=4.0,
                            min_shuttle_move_m=8.0, min_obs=20):
    """Retourne {(position, track_id), ...} des tracks par-caméra jugés artefacts.

    ⚠ Groupé par NUMÉRO sur toute la session, VOLONTAIREMENT, alors qu'un numéro repris désigne un autre
    véhicule (`local_tracks`). Essayé par passage le 2026-12-26 sur `4da52df3`, à seuils égaux, jugé sur la
    vidéo : hors boîtes plein écran (déjà prises par `is_giant_reflection`), les 9 marques neuves sont TOUTES
    de vrais véhicules — un fourgon qui suit la navette, des garés lointains. Un véhicule qui nous suit à
    distance constante est aussi immobile dans l'image qu'un reflet : c'est le critère qu'il faut revoir
    avant de découper. Les 3 marques d'aujourd'hui (avant 666 et 721, droite 346) sont elles aussi de
    vraies voitures."""
    from ..models import DetectionFrame
    sh = _shuttle_positions(session)
    if not sh:
        return set()
    sh_t = [p[0] for p in sh]
    import bisect

    def _shuttle_at(t):
        i = min(max(bisect.bisect_left(sh_t, t), 1), len(sh) - 1)
        return sh[i][1], sh[i][2]

    artifacts = set()
    stats = []
    for cam in session.cameras.all():
        obs = {}   # tid -> [(t, bcx, bcy)]
        qs = (DetectionFrame.objects.filter(camera=cam)
              .order_by('frame_number').only('detections', 'timestamp'))
        for df in qs.iterator(chunk_size=1000):
            for d in (df.detections or []):
                tid = d.get('track_id')
                bb = d.get('bbox')
                if tid is None or not (isinstance(bb, (list, tuple)) and len(bb) >= 4):
                    continue
                obs.setdefault(tid, []).append(
                    (df.timestamp, (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0))
        for tid, pts in obs.items():
            if len(pts) < min_obs:
                continue
            t0, t1 = pts[0][0], pts[-1][0]
            if (t1 - t0) < min_dur_s:
                continue
            mx = sum(p[1] for p in pts) / len(pts)
            my = sum(p[2] for p in pts) / len(pts)
            rms = math.sqrt(sum((p[1] - mx) ** 2 + (p[2] - my) ** 2 for p in pts) / len(pts))
            if rms > max_px_drift:
                continue
            e0, n0 = _shuttle_at(t0)
            e1, n1 = _shuttle_at(t1)
            if math.hypot(e1 - e0, n1 - n0) < min_shuttle_move_m:
                continue   # navette quasi immobile : un vrai objet statique est aussi figé
            artifacts.add((cam.position, tid))
            stats.append((cam.position, tid, round(t0, 1), round(t1 - t0, 1), round(rms, 1)))
    if stats:
        logger.info("artefacts image-statiques : %d tracks — %s",
                    len(stats), stats[:10])
    return artifacts
