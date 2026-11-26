"""Le SUIVI COMMUN d'un document `detections`, après la détection (2026-11-26, `ROADMAP §17quater`
étape 2c).

Pourquoi après, et sur le document : un détecteur qui suit PENDANT la détection (`model.track()`
d'ultralytics) ne rend que les boîtes qu'il a associées — une boîte non suivie est jetée, un objet
nouveau sous `new_track_thresh` (0,25) ne fonde jamais de piste, une boîte sous `track_low_thresh`
(0,1) n'entre jamais (`ultralytics/trackers/track.py:93-97`, `byte_tracker.py:292-294`, `:373`) :
le plancher de détection et le seuil de floutage d'une classe n'agissaient qu'à moitié sur une
vidéo. Et chaque modèle numérotait ses pistes à part. Ici, UN suivi sur l'UNION des détecteurs (tout
moteur, pas seulement YOLO), qui ne retire RIEN : une boîte suivie reçoit sa piste, les autres
restent telles quelles (la règle « même objet » de `detections._link_cost` les relie encore).

Le MÊME traceur que le cam_analyzer, même réglage (`cfg/trackers/botsort.yaml` d'ultralytics, son
défaut : `cam_analyzer/tasks.py`, `model.track` sans fichier de suivi), à deux différences près, qui
tiennent à l'absence d'image : pas de compensation du mouvement de caméra (`gmc_method: none`), pas
de ré-identification par l'apparence (`with_reid: False`, déjà le défaut). Une classe à la fois : un
visage ne devient jamais une plaque.

⚠ L'indice que le traceur rend pour une boîte est son rang dans le sous-ensemble FILTRÉ (fortes ou
faibles, `byte_tracker.py:405`), pas dans l'image : la boîte se retrouve ici par sa CLASSE, qui
porte son indice — le traceur ne s'en sert pas pour associer.
"""
from __future__ import annotations

import numpy as np


class _Boxes:
    """La forme que le traceur lit (`conf`, `xywh`, `xyxy`, `cls`, découpe par masque)."""

    def __init__(self, xyxy, conf, cls):
        self.xyxy = np.asarray(xyxy, dtype=np.float32).reshape(-1, 4)
        self.conf = np.asarray(conf, dtype=np.float32).reshape(-1)
        self.cls = np.asarray(cls, dtype=np.float32).reshape(-1)

    @property
    def xywh(self):
        x0, y0, x1, y1 = self.xyxy.T
        return np.stack([(x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0], axis=1)

    def __len__(self):
        return len(self.conf)

    def __getitem__(self, mask):
        return _Boxes(self.xyxy[mask], self.conf[mask], self.cls[mask])


def tracker_settings() -> dict:
    """Le réglage du traceur : celui de la librairie, comme le cam_analyzer, sans image."""
    from ultralytics.utils import YAML
    from ultralytics.utils.checks import check_yaml
    settings = dict(YAML.load(check_yaml('botsort.yaml')))
    settings.update(gmc_method='none', with_reid=False)
    return settings


def track_document(doc: dict) -> dict:
    """Le document, ses détections SUIVIES : une copie où chaque boîte que le traceur associe à
    une piste confirmée porte `track` = « o<n> » (numérotée dans l'ordre d'apparition, par
    document) et `object_conf`, la meilleure confiance de sa piste — l'OBJET se juge à elle au
    seuil de floutage (`detections.confident`) ; les autres sont gardées telles quelles. Une image, ou un document vide : rendu
    tel quel. Les images sautées par la décimation ne sont pas des images vides : le traceur ne
    voit que les images analysées, à leur cadence."""
    from types import SimpleNamespace

    from ultralytics.trackers.bot_sort import BOTSORT

    from wama.common.utils.detections import common_label, decimation_of
    frames = sorted(doc.get('frames') or [], key=lambda f: f['i'])
    if doc.get('media') != 'video' or len(frames) < 2:
        return doc
    step = decimation_of(doc)
    rate = max(1, int(round((float(doc.get('fps') or 25.0)) / step)))
    by_index = {f['i']: f for f in frames}
    last = max(int(doc.get('frame_count') or 0) - 1, frames[-1]['i'])
    out = {f['i']: [dict(d) for d in f.get('d') or []] for f in frames}
    labels = sorted({common_label(d.get('label') or '') for f in frames for d in f.get('d') or []})
    settings = SimpleNamespace(**tracker_settings())
    names, best = {}, {}
    for label in labels:
        tracker = BOTSORT(settings, frame_rate=rate)
        confirmed, owner = set(), []
        for index in range(frames[0]['i'], last + 1, step):
            entries = [(k, d) for k, d in enumerate(out.get(index, ()))
                       if common_label(d.get('label') or '') == label and d.get('box')]
            boxes = _Boxes([d['box'][:4] for _, d in entries] or np.zeros((0, 4)),
                           [float(d.get('conf', 1.0)) for _, d in entries],
                           [k for k, _ in entries])
            tracker.update(boxes, None)
            for track in tracker.tracked_stracks:
                if track.frame_id != tracker.frame_id:
                    continue
                if track.is_activated:
                    confirmed.add(track.track_id)
                owner.append((index, int(track.cls), track.track_id))
        for index, k, track_id in owner:
            if track_id in confirmed and index in by_index:
                key = (label, track_id)
                if key not in names:
                    names[key] = f"o{len(names) + 1}"
                out[index][k]['track'] = names[key]
                conf = float(out[index][k].get('conf', 1.0))
                best[names[key]] = max(best.get(names[key], 0.0), conf)
    for rows in out.values():
        for d in rows:
            if d.get('track') in best:
                d['object_conf'] = round(best[d['track']], 3)
    return dict(doc, frames=[dict(by_index[i], d=out[i]) for i in sorted(out)])
