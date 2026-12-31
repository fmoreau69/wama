"""ASSOCIER les pistes d'objets — recoller, fondre les doublons, voter la famille, refuser une boîte
d'un autre objet.

Domicile unique depuis le 2026-11-26 (`ROADMAP §17quater` étape 2c, demande de Fabien : « aligner
le cam analyzer et l'anonymizer pour ne pas traîner deux réécritures »). Nées au cam_analyzer, dans
son suivi global (`multicam_tracker.annotate_global_tracks`), DÉPLACÉES ici mot pour mot ; le
cam_analyzer les importe d'ici. Elles ne savent rien du repère : une position est en mètres là-bas,
en pixels ailleurs — les seuils sont des paramètres, leurs défauts ceux du cam_analyzer ; et le
vocabulaire des familles de classes est passé par l'appelant (`dominant_family(families=…)`).
"""
import math
import statistics
from collections import defaultdict

from wama_data.functions.geometry.shapes import box_iou


#: Au-delà de ce recouvrement, deux boîtes d'une même image sont UN objet détecté deux fois
#: (YOLO produit « truck » et « car » de même contour) : elles peuvent partager un gid.
DUPLICATE_BOX_IOU = 0.3


def claims_distinct_box(claimed_boxes, bbox):
    """⚑ same_camera_exclusion : ce gid porte-t-il déjà, dans cette image et cette caméra, une
    boîte d'un AUTRE objet (recouvrement < `DUPLICATE_BOX_IOU`) ? Deux boîtes distinctes d'une
    même image sont deux objets ; un doublon de détection, lui, reste le même objet."""
    return any(box_iou(b, bbox) < DUPLICATE_BOX_IOU for b in (claimed_boxes or []))


def dominant_family(votes, min_weight=2.0, min_share=0.7, *, families):
    """Famille DOMINANTE d'un track d'après ses votes de classe pondérés, ou None tant qu'elle
    n'est pas établie (poids total < `min_weight` ou part < `min_share`) — une image isolée mal
    classée ne suffit jamais à fermer une association. `families` : {classe: famille} — le
    vocabulaire de qui l'appelle (le cam_analyzer : ses familles de véhicules, `CLASS_FAMILY`)."""
    by_family = defaultdict(float)
    for cls, w in (votes or {}).items():
        fam = families.get(cls)
        if fam:
            by_family[fam] += w
    total = sum(by_family.values())
    if total < min_weight:
        return None
    fam, w = max(by_family.items(), key=lambda kv: kv[1])
    return fam if w / total >= min_share else None


def piece_continuations(pieces, families, fps, *, max_gap_s=3.0, adjacent_frames=2, adjacent_iou=0.3):
    """Ce qui PEUT être la suite de quoi, dans une caméra : [(écart, début, fin, jointif)] — `début` et `fin` sont
    des rangs de `pieces`, `écart` croît avec l'invraisemblance (à passer tel quel à `one_to_one_stitches`).

    `pieces` = [[(image, boîte)]] dans l'ordre du temps, `families` = la famille de chacune (deux familles ne se
    suivent jamais). JOINTIF : `adjacent_frames` images au plus, boîtes qui se recouvrent — le suivi a refusé une
    boîte peu sûre ; ce sont les premiers servis. Plus loin, jusqu'à `max_gap_s` : la boîte est là où la piste
    allait (vitesse médiane de ses six dernières vues) et de taille voisine — POSSIBLE seulement, à confirmer par
    ce que l'appelant sait d'autre : la moitié de ces suites sont fausses (82 cas jugés, 2026-12-31)."""
    ends, found = defaultdict(list), []
    for i, piece in enumerate(pieces):
        ends[piece[-1][0]].append(i)
    ahead = {}

    def predicted(i, frame):
        if i not in ahead:
            tail = pieces[i][-6:]
            steps = [((b[1][0] + b[1][2] - a[1][0] - a[1][2]) / 2 / (b[0] - a[0]),
                      (b[1][1] + b[1][3] - a[1][1] - a[1][3]) / 2 / (b[0] - a[0]))
                     for a, b in zip(tail, tail[1:]) if b[0] > a[0]]
            ahead[i] = tuple(statistics.median(axis) for axis in zip(*steps)) if len(steps) >= 2 else (0.0, 0.0)
        last, box = pieces[i][-1]
        dx, dy = (v * (frame - last) for v in ahead[i])
        return box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy
    for j, piece in enumerate(pieces):
        first, box = piece[0]
        for gap in range(1, int(round(max_gap_s * fps)) + 1):
            for i in ends.get(first - gap, ()):
                if families[i] != families[j]:
                    continue
                there = predicted(i, first)
                overlap = max(box_iou(there, box), box_iou(pieces[i][-1][1], box))
                if gap <= adjacent_frames and overlap >= adjacent_iou:
                    found.append((1.0 - overlap, j, i, True))
                    continue
                w, h = there[2] - there[0], there[3] - there[1]
                away = math.hypot(there[0] + there[2] - box[0] - box[2],
                                  there[1] + there[3] - box[1] - box[3]) / 2 / max(w, h, 8.0)
                size = w * h / max(1.0, (box[2] - box[0]) * (box[3] - box[1]))
                if away < 0.5 + 0.6 * gap / fps and 0.4 < size < 2.5:
                    found.append((1.0 + away, j, i, False))
    return found


def one_to_one_stitches(pairs, spans, overlap_tolerance_s=0.25):
    """Recollement UN POUR UN (⚑ stitch_one_to_one, 2026-10-03) : `pairs` = [(écart, début, fin)]
    candidats (début = tracklet qui commence, fin = tracklet qui finit avant lui, écart = distance
    normalisée à la position prédite), `spans` = {tracklet: (t_début, t_fin)}.

    Attribution au MEILLEUR AJUSTEMENT (couples triés par écart) : une fin ne se prolonge qu'une fois,
    un début ne prolonge qu'une fin, et jamais deux groupes dont des membres sont présents en même
    temps (au-delà de `overlap_tolerance_s`). Rend (liens [(début, fin)] acceptés dans l'ordre,
    nombre de refus pour présence simultanée)."""
    parent = {}

    def root(g):
        while g in parent:
            g = parent[g]
        return g
    members = {g: [s] for g, s in spans.items()}
    continued, stitched, links, refused = set(), set(), [], 0
    tol = overlap_tolerance_s
    for _ratio, start, end in sorted(pairs, key=lambda p: p[0]):
        if start in stitched or end in continued or root(start) == root(end):
            continue
        if any(a < d - tol and c + tol < b
               for a, b in members.get(root(end), ()) for c, d in members.get(root(start), ())):
            refused += 1
            continue
        members.setdefault(root(end), []).extend(members.pop(root(start), []))
        parent[root(start)] = root(end)
        continued.add(end)
        stitched.add(start)
        links.append((start, end))
    return links, refused


#: ⚑ duplicate_chain_merge : au-delà de cette distance monde, deux boîtes qui se recouvrent dans une
#: même image ne sont PAS le même véhicule (deux véhicules distincts ne tiennent pas à moins de 2 m
#: l'un de l'autre, centre à centre : deux garés voisins sont à ≈ 2,3 m).
DUPLICATE_MERGE_M = 2.0
#: …et seul un identifiant COURT (au plus ~1 s d'observations à 12 images/s) est fondu : le levier vise
#: la chaîne parasite de quelques images (G459 : 2). Fondre aussi les longs (A/B du 2026-10-04 : 64
#: fusions, jusqu'à 220 observations) a réuni une voiture et le passager d'une moto suivis par une même
#: chaîne instable du détecteur (G3174) — traces mêlées 248 → 259.
DUPLICATE_MERGE_MAX_OBS = 12


def duplicate_chain_merges(observations, *, iou_min=DUPLICATE_BOX_IOU, close_m=DUPLICATE_MERGE_M,
                           max_obs=DUPLICATE_MERGE_MAX_OBS):
    """⚑ duplicate_chain_merge (2026-10-04) : quels identifiants ne sont qu'un DOUBLON de détecteur
    d'un autre ? Rend {identifiant fondu: identifiant gardé}.

    `observations` : (image, caméra, chaîne, identifiant, e, n, boîte) — celles de la métrique de
    continuité. Deux identifiants sont un même véhicule quand, dans une même image d'une même
    caméra, leurs boîtes se RECOUVRENT (`iou_min`, la règle du doublon de `claims_distinct_box`) et
    leurs positions monde sont à moins de `close_m`. Garde-fous : deux identifiants qui portent, une
    seule fois, deux boîtes SÉPARÉES dans une même image sont deux objets — jamais fondus ; et seul un
    identifiant COURT (au plus `max_obs` observations) est fondu, dans le plus long des deux — un
    doublon long relève d'un autre défaut (chaîne du détecteur qui change d'objet), pas de ce levier.

    Constat de Fabien, 525,1 s (session 4da52df3) : « G459, un fantôme qui ne correspond à aucun
    véhicule ». G459 naissait d'une seconde chaîne de l'avant sur la voiture G449, deux images,
    boîtes superposées ; sa fin a ensuite été RECOLLÉE à une autre voiture vue 5,7 s plus tard à
    l'arrière, et le comblement a tracé une trajectoire inventée entre les deux."""
    from collections import Counter
    by_image = defaultdict(list)
    size = Counter()
    for fr, cam, _chain, gid, e, n, *rest in observations:
        if gid is None:
            continue
        size[gid] += 1
        box = rest[0] if rest else None
        if box is not None:
            by_image[(fr, cam)].append((gid, e, n, box))
    same, apart = Counter(), set()
    for rows in by_image.values():
        for i in range(len(rows)):
            gi, ei, ni, bi = rows[i]
            for j in range(i + 1, len(rows)):
                gj, ej, nj, bj = rows[j]
                if gi == gj:
                    continue
                key = (gi, gj) if gi < gj else (gj, gi)
                if box_iou(bi, bj) < iou_min:
                    apart.add(key)
                elif math.hypot(ei - ej, ni - nj) <= close_m:
                    same[key] += 1
    parent, members = {}, {}
    short = {g for g, n in size.items() if n <= max_obs}     # tailles d'ORIGINE, avant toute fusion

    def root(g):
        while g in parent:
            g = parent[g]
        return g
    for (a, b), _count in sorted(same.items(), key=lambda kv: (-kv[1], kv[0])):
        ra, rb = root(a), root(b)
        if ra == rb:
            continue
        # Le garde-fou vaut pour les GROUPES : A doublon de B et C doublon de B ne réunissent pas A et
        # C s'ils ont été vus séparés.
        ga, gb = members.get(ra, {ra}), members.get(rb, {rb})
        if any(((x, y) if x < y else (y, x)) in apart for x in ga for y in gb):
            continue
        keep, drop = (ra, rb) if size[ra] > size[rb] or (size[ra] == size[rb] and ra < rb) else (rb, ra)
        if drop not in short:
            continue
        parent[drop] = keep
        size[keep] += size[drop]
        members[keep] = ga | gb
        members.pop(drop, None)
    return {g: root(g) for g in parent}
