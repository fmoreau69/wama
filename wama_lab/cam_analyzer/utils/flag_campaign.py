"""Essayer des combinaisons de bascules ⚑ sur une session, SANS RIEN Y ÉCRIRE, et les comparer sur la précision
(2026-12-29, demande de Fabien : « automatiser les combinaisons à tester […] et observer les gains en précision »).

Un ESSAI = les bascules de la session, quelques-unes changées, et le tracking 360° rejoué en mémoire. Il est jugé
contre l'état de la session sur un tableau FIXE (`JUDGES`), par morceaux de l'enregistrement, avec un intervalle :
choisi sur la première moitié, confirmé sur la seconde. Méthode et raisons : `CAM_ANALYZER_CHAINE_TRAITEMENT.md`,
« Le point sur les 68 bascules », 5.

Ce qui n'est PAS jugé, parce que des bascules essayées le règlent elles-mêmes : l'étalement des garés, le
résiduel de distance, l'écartement selon la caméra. Ils sont rapportés (`info`), ils ne décident pas.

⚠ PORTÉE D'UN ESSAI. Une bascule lue aussi par une passe d'AMONT (`stored_upstream`) n'est essayée ici que dans le
tracking : la mesure d'amont garde la valeur calculée avec l'ancienne. Un gain s'y confirme sur une vraie copie
(`session_copy.copy_session`), passes relancées.
"""
import copy
import hashlib
import json

from django.db.models import Count, Max

from wama_data.functions.uncertainty import BETTER, SAME, UNKNOWN, WORSE, change_verdict, paired_block_change

from .pass_tracking import TRACKING_SIDE_INPUTS

#: Tranche de temps d'un bloc (s) : assez longue pour que deux blocs ne voient guère les mêmes objets.
BLOCK_S = 120.0
#: Au-delà, ni l'emprise IGN ni la distance ne départagent plus deux réglages (`placement_metrics.OFF_ROAD_BINS`).
MAX_RANGE_M = 40.0
#: Hors de la chaussée au-delà de ce que l'imprécision de l'emprise explique (`off_road_by_range.far_margin_m`).
FAR_OFF_M = 3.0
#: Un passage piéton placé ne se juge que près (`placement_metrics.REFERENCE_GAP_BINS`).
CROSSING_RANGE_M = 12.0
#: Variation du nombre de positions au-delà de laquelle deux essais ne jugent plus la même population : perdre ses
#: objets difficiles ferait « gagner » toutes les autres mesures.
POPULATION_TOLERANCE = 0.05
#: Écart relatif sous lequel une différence, même sûre, ne change rien à l'usage (1 cm sur 1,46 m de passage piéton).
MIN_EFFECT = 0.03

#: Le tableau : {mesure: (libellé, unité)} — toutes, plus bas = mieux.
JUDGES = {
    'off_road': ('mobiles affichés à plus de 3 m de la chaussée', '%'),
    'ray_off_road': ('mobiles placés par chaque caméra à plus de 3 m de la chaussée, sur son rayon', '%'),
    'camera_gap': ('écart entre deux caméras qui placent le même objet', 'm'),
    'split_chains': ('objets coupés en plusieurs identités dans une caméra', '%'),
    'missed_relays': ('relais ratés', '%'),
    'double_objects': ('objets en double entre caméras', '%'),
    'mixed_objects': ('identités qui mêlent deux objets', '%'),
    'crossing_gap': ("écart des passages piétons à l'orthophoto", 'm'),
}

#: Familles dont une bascule change la GÉOMÉTRIE ou la POSE : les deux mesures apprises sur les garés compensent
#: celles d'avant, elles se réapprennent donc pour chaque essai (un tracking apprend, le suivant applique).
RELEARN_FAMILIES = ('shuttle_pose', 'camera_geometry', 'object_placement')
#: Le TÉMOIN de ces essais : aucune bascule changée, les deux mesures seulement réapprises. Sans lui, l'écart d'une
#: bascule de géométrie contre l'état de la session additionne le sien et celui du réapprentissage (2026-12-30).
WITNESS = 'relearn'
#: Passes dont le résultat RANGÉ sert au tracking : une bascule qu'elles lisent aussi n'est essayée qu'à moitié.
UPSTREAM_PASSES = TRACKING_SIDE_INPUTS + ('ortho_recalage', 'marking_control')
#: Condition de toute comparaison (elles empêchent un calcul de se régler sur le précédent) : jamais essayées.
FROZEN = ('stable_ground_calib', 'stable_learned_measures')
#: Lues APRÈS le tracker, par la passe (branches et marquages agrégés) : aucune mesure du tableau ne les voit.
AFTER_TRACKER = ('world_markings', 'learned_branches', 'marking_axis_snap')


def candidates():
    """Bascules qu'un essai peut juger, dans l'ordre du panneau : lues par le tracking, ni figées ni lues après."""
    from .features import FEATURES
    return [f.key for f in FEATURES
            if 'global_tracking' in f.processes and f.key not in FROZEN + AFTER_TRACKER]


def stored_upstream(changes):
    """Passes d'amont qui lisent une des bascules changées : leur résultat rangé date de l'ancienne valeur."""
    from .features import FEATURES
    read = {p for f in FEATURES if f.key in changes for p in f.processes}
    return [p for p in UPSTREAM_PASSES if p in read]


def relearns(changes):
    from .features import FEATURE_FAMILIES
    if WITNESS in changes:
        return True
    keys = {k for family in FEATURE_FAMILIES if family.key in RELEARN_FAMILIES for k in family.features}
    return bool(keys & set(changes))


def parse_changes(text):
    """'a=1,b=0' → {'a': True, 'b': False} ; une bascule inconnue ou une autre valeur est une erreur dite."""
    from .features import FEATURES
    known, out = {f.key for f in FEATURES} | {WITNESS}, {}
    for part in filter(None, (p.strip() for p in (text or '').split(','))):
        key, _, value = part.partition('=')
        if key not in known or value not in ('0', '1'):
            raise ValueError(f"« {part} » : attendu <bascule>=0 ou <bascule>=1, avec une bascule du panneau ⚑")
        out[key] = value == '1'
    return out


def case_name(changes):
    return '+'.join(f'{k}={int(v)}' for k, v in sorted(changes.items())) or 'base'


def one_at_a_time(session, keys=None):
    """Les essais d'une première passe : l'état de la session, le témoin, puis chaque bascule inversée, seule."""
    from .features import effective
    state = effective(session)
    return [{}, {WITNESS: True}] + [{k: not state[k]} for k in (keys or candidates())]


def inputs_signature(session):
    """Empreinte de ce que lisent tous les essais d'une même campagne. Deux essais d'empreintes différentes ne
    se comparent pas : entre eux, ce n'est pas la bascule seule qui a changé."""
    from ..models import DetectionFrame
    rs, profile = session.results_summary or {}, session.profile
    found = DetectionFrame.objects.filter(camera__session=session).aggregate(Count('id'), Max('id'))
    read = {'config': session.config, 'clock': [session.gps_time_offset, session.gps_time_scale],
            'tracks': [session.gps_track, session.imu_track], 'windows': session.intersection_windows,
            'profile': profile and {f.attname: getattr(profile, f.attname) for f in profile._meta.concrete_fields},
            'images': found, 'upstream': {k: rs.get(k) for k in (
        'camera_intrinsics', 'visual_yaw', 'lane_map_recalage', 'ortho_markings', 'ortho_correction',
        'marking_control', 'object_dimensions', 'calibration_reference_gids')}}
    # ajouté seulement s'il existe : les essais d'avant la passe gardent leur empreinte
    if rs.get('ground_relief'):
        from .ground_relief import grid_digest, relief_in_service
        stored = relief_in_service(session, {'ground_relief': True})
        read['ground_relief'] = grid_digest(session) if stored else rs['ground_relief'].get('digest')
    if rs.get('visual_track_links'):
        from .track_links import links_digest, links_in_service
        stored = links_in_service(session, {'visual_track_links': True})
        read['visual_track_links'] = links_digest(session) if stored else rs['visual_track_links'].get('digest')
    return hashlib.md5(json.dumps(read, sort_keys=True, default=str).encode()).hexdigest()


def _per_block(rows, block_of, value):
    """{bloc: (somme de `value`, nombre)} — `value` rend None pour une observation qui ne se juge pas."""
    out = {}
    for row in rows:
        v = value(row)
        if v is not None:
            n, d = out.get(block_of(row), (0.0, 0))
            out[block_of(row)] = (n + float(v), d + 1)
    return out


def _grouped(rows, block_of):
    out = {}
    for row in rows:
        out.setdefault(block_of(row), []).append(row)
    return out


def judge_blocks(evidence, crossings=()):
    """{mesure: {bloc: (numérateur, dénominateur)}} depuis les observations d'un essai
    (`annotate_global_tracks(evidence=…)`, `camera_marking_control(evidence=…)`)."""
    from wama_data.functions.geometry.placement_metrics import camera_pair_agreement, tracking_continuity
    block = lambda row: int(row[0] // BLOCK_S)
    out = {
        'off_road': _per_block(evidence.get('moving') or (), block,
                               lambda r: r[3] > FAR_OFF_M if r[2] < MAX_RANGE_M else None),
        'ray_off_road': _per_block(evidence.get('ray') or (), block, lambda r: (
            abs(r[3]) > FAR_OFF_M if r[3] is not None and r[2] < MAX_RANGE_M else None)),
        'camera_gap': {}, 'split_chains': {}, 'missed_relays': {}, 'double_objects': {}, 'mixed_objects': {}}
    for b, rows in _grouped(evidence.get('pairs') or (), block).items():
        pairs = camera_pair_agreement(rows, min_objects=1).values()
        seen = sum(p['objects'] for p in pairs)
        if seen:
            out['camera_gap'][b] = (sum(p['objects'] * p['gap_m'] for p in pairs), seen)
    for b, rows in _grouped(evidence.get('continuity') or (), block).items():
        c = tracking_continuity([ob for _t, ob in rows])
        for judge, count, among in (('split_chains', 'chain_splits', 'chains'), ('missed_relays', 'relay_breaks', 'tracks'),
                                    ('double_objects', 'cross_camera_close_pairs', 'tracks'),
                                    ('mixed_objects', 'tracks_mixing_objects', 'tracks')):
            out[judge][b] = (c[count], c[among])
    # les passages piétons se jugent par intersection, sous la pose recalée par la voie si elle existe
    track = 'lane' if any(r[0] == 'lane' for r in crossings) else 'gps'
    out['crossing_gap'] = _per_block(crossings, lambda r: r[1],
                                     lambda r: r[4] if r[0] == track and r[3] < CROSSING_RANGE_M else None)
    return out


def replay(session, changes, say=lambda message: None):
    """Joue le tracking de `session` sous `changes`, EN MÉMOIRE : ni détection, ni config, ni passe écrites.
    `session` est modifiée en mémoire (la charger pour cet essai seul). Rend le résultat à ranger."""
    set_aside = sorted(set(changes) & set(FROZEN))
    if set_aside:
        raise ValueError(f"{', '.join(set_aside)} : condition de toute comparaison, jamais essayée")
    from .ground_relief import relief_in_service
    if changes.get('ground_relief') and not relief_in_service(session, changes):
        raise ValueError("ground_relief : aucune altitude rangée, l'essai jouerait un sol plat — lancer la passe « Relief du sol »")
    from .track_links import links_in_service
    if changes.get('visual_track_links') and not links_in_service(session, changes):
        raise ValueError("visual_track_links : aucun raccord rangé, l'essai ne changerait rien — lancer la passe "
                         "« Raccords visuels des pistes »")
    from .features import compute_snapshot
    from .homography_estimator import LEARNED_MEASURES, with_learned_measures
    from .multicam_tracker import annotate_global_tracks
    from .ortho_markings import camera_marking_control
    from .tracking_inputs import prepare_tracking_inputs
    signature = inputs_signature(session)
    # les préparateurs rangent leur résultat dans la session et l'enregistrent : ici, seule la mémoire
    session.save = lambda *args, **kwargs: None
    config = copy.deepcopy(session.config or {})
    config['features'] = {**(config.get('features') or {}), **{k: v for k, v in changes.items() if k != WITNESS}}
    relearn = relearns(changes)
    if relearn:
        for key in LEARNED_MEASURES + ('learned_basis',):
            config.pop(key, None)
    session.config = config
    evidence, result = {}, None
    for last in ((False, True) if relearn else (True,)):
        seen = compute_snapshot(session)
        basis, states, _outdated = prepare_tracking_inputs(session, seen, say)
        result = annotate_global_tracks(session, persist=False, evidence=evidence if last else None)
        if not isinstance(result, dict):
            raise ValueError('prérequis manquants (GPS ou détections) : rien à rejouer')
        links = (result.get('continuity') or {}).get('links')
        if links and not links['recognised']:
            raise ValueError("visual_track_links : aucun raccord reconnu, la détection a été refaite depuis — relancer "
                             "la passe « Raccords visuels des pistes »")
        if not last:
            # au dernier, la config reste CELLE DU CALCUL JUGÉ : le contrôle des passages piétons, plus bas, lit
            # l'inclinaison dans `offset_pitch`
            session.config = with_learned_measures(session.config, basis, states, {
                'range_bias': {p: {k: v[k] for k in ('ground', 'box', 'objects', 'reference', 'pitch_deg') if k in v}
                               for p, v in (result.get('range_bias') or {}).items()},
                'offset_pitch': result.get('offset_pitch') or {}})
    crossings = []
    camera_marking_control(session, evidence=crossings)
    agreement, continuity = result.get('camera_agreement') or {}, result.get('continuity') or {}
    return {
        'case': case_name(changes), 'changes': changes, 'inputs': signature, 'relearned': relearn,
        'stored_upstream': stored_upstream(changes),
        'blocks': {judge: [[b, n, d] for b, (n, d) in sorted(blocks.items())]
                   for judge, blocks in judge_blocks(evidence, crossings).items()},
        'info': {'tracks': result['tracks'], 'parked': len(result['stationary_gids']),
                 'positions': len(evidence.get('moving') or ()),
                 'parked_spread_m': ((result.get('placement_spread') or {}).get('aggregate') or {}).get('rms_median_m'),
                 'parked_twins': (result.get('parked_twin_kinds') or {}).get('suspects'),
                 'relief': result.get('relief'), 'links': continuity.get('links'),
                 'camera_scales': {c: v['scale'] for c, v in (agreement.get('scales') or {}).items()},
                 'continuity': {k: v for k, v in continuity.items() if isinstance(v, int)},
                 'pitch_deg': {p: v.get('pitch_deg') for p, v in (session.config.get('ground_calib') or {}).items()}}}


def _judged(judge, base, case, min_blocks=8):
    """L'écart d'une mesure et son verdict. Deux écarts sûrs ne comptent pas : celui qui est trop petit pour servir
    (`MIN_EFFECT`), et le GAIN d'une part dont le nombre de défauts n'a pas baissé — de faux objets de plus la font
    baisser sans qu'aucun défaut ait disparu (`artifact_filter` éteinte, le jour de la règle). L'inverse compte :
    une part qui monte à défauts égaux, ce sont de bonnes positions perdues."""
    change = paired_block_change(base, case, min_blocks=min_blocks)
    verdict = change_verdict(change)
    if verdict in (BETTER, WORSE):
        small = abs(change['change']) < MIN_EFFECT * abs(change['before'])
        defects = sum(n for n, _d in case.values()) - sum(n for n, _d in base.values())
        diluted = JUDGES[judge][1] == '%' and verdict == BETTER and defects >= 0
        verdict = SAME if small or diluted else verdict
    return {**change, 'verdict': verdict}


def compare(base, case, same_inputs=True):
    """Le verdict d'un essai contre l'état de la session : chaque mesure du tableau sur toute la session et sur
    ses deux moitiés. `decision` :
    · 'gain'  — une mesure au moins s'améliore sur la session ET dans chaque moitié (choisir sur l'une,
      confirmer sur l'autre), aucune ne se dégrade ;
    · 'loss'  — une mesure au moins se dégrade, aucune ne gagne ainsi ;
    · 'mixed' — les deux à la fois : c'est un arbitrage, pas un résultat ;
    · 'population' — le nombre de positions jugées a trop changé pour que les parts se comparent ;
    · 'unmeasured' — aucune mesure n'a assez de morceaux pour un intervalle : rien n'est dit, ce n'est pas « égal » ;
    · 'even'  — rien au-delà du bruit d'échantillonnage : à égalité, une bascule reste comme elle est.

    `same_inputs=False` compare deux SESSIONS du même enregistrement (une copie contre son originale) : l'écart est
    alors celui de tout ce qui les sépare — amont refait compris —, jamais celui d'une bascule seule."""
    if same_inputs and base['inputs'] != case['inputs']:
        raise ValueError(f"{case['case']} n'a pas les mêmes entrées que la référence : à rejouer")
    judges = {}
    for judge in JUDGES:
        b, v = ({row[0]: (row[1], row[2]) for row in side['blocks'].get(judge) or ()} for side in (base, case))
        keys = sorted(set(b) | set(v))
        middle = keys[len(keys) // 2] if keys else None
        change = _judged(judge, b, v)
        halves = [_judged(judge, {k: x for k, x in b.items() if (k < middle) == first},
                          {k: x for k, x in v.items() if (k < middle) == first}, min_blocks=5)
                  for first in (True, False)]
        change['halves'] = [h['change'] for h in halves]
        change['confirmed'] = change['verdict'] in (BETTER, WORSE) and all(
            h['verdict'] == change['verdict'] for h in halves)
        judges[judge] = change
    before, after = base['info']['positions'], case['info']['positions']
    population = (after - before) / before if before else None
    gains = [k for k, c in judges.items() if c['verdict'] == BETTER and c['confirmed']]
    losses = [k for k, c in judges.items() if c['verdict'] == WORSE]
    if population is None or abs(population) > POPULATION_TOLERANCE:
        decision = 'population'
    elif all(c['verdict'] == UNKNOWN for c in judges.values()):
        decision = 'unmeasured'
    elif gains and losses:
        decision = 'mixed'
    else:
        decision = 'gain' if gains else 'loss' if losses else 'even'
    return {'case': case['case'], 'decision': decision, 'gains': gains, 'losses': losses,
            'unmeasured': [k for k, c in judges.items() if c['verdict'] == UNKNOWN], 'relearned': case.get('relearned', False),
            'population_change': population, 'judges': judges, 'stored_upstream': case['stored_upstream'],
            # une bascule de géométrie fait recalculer le plan de sol : l'écart mesure alors les deux
            'ground_recomputed': base['info'].get('pitch_deg') != case['info'].get('pitch_deg'),
            'info': case['info']}


__all__ = ['JUDGES', 'SAME', 'UNKNOWN', 'WITNESS', 'candidates', 'case_name', 'compare', 'inputs_signature', 'judge_blocks',
           'one_at_a_time', 'parse_changes', 'relearns', 'replay', 'stored_upstream']
