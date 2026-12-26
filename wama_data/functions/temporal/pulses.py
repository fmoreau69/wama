"""
Déclaration au catalogue des IMPULSIONS (implémentation : `wama_data/core/pulses.py`) — la
détection des impulsions d'un signal et l'alignement de deux suites d'impulsions (2026-12-06,
décision de Fabien, `ROUTE §10.7`). Aucune logique ici, des adaptateurs de ports, comme le
Calculator : le cœur manipule des listes, le catalogue fait circuler des `TypedFrame`.

Domaine TRANSVERSE : battements cardiaques (ECG, pouls), temps d'une musique, pas d'une marche…
Le monde Médias et le Lab les emploient par le catalogue, la glu inter-mondes — jamais en
important ce module.
"""
from __future__ import annotations

from wama.common.catalog.data_types import CANONICAL_FIELDS, DataType, TypedFrame
from wama.common.catalog.function_catalog import (FunctionCategory, FunctionSpec, ParamSpec,
                                                  PortSpec, register)
from ...core.pulses import (POLARITIES, POLARITY_NAMES, RETIME_METHOD_NAMES, RETIME_METHODS, RETIMED,
                            RETIMED_NAMES, SPEED_MAP, TIME_MAP, align_pulses, detect_pulses, retime,
                            speed_keys)
from ...core.naming import SOURCE_TIME
from .segmentation import _colonne

#: Les colonnes d'une suite d'impulsions détectées.
PULSE_FIELDS = ['time', 'type', 'value', 'prominence', 'interval', 'rate', 'irregular', 'gap']
#: Les colonnes d'une correspondance : l'instant de la référence, celui de l'autre suite.
MATCH_FIELDS = ['time', 'type', 'other_time', 'offset', 'ratio']
#: Les colonnes d'une piste d'images clés — celles de la brique commune
#: (`wama/common/utils/setting_tracks.py`), plus le type d'événement.
KEY_FIELDS = ['time', 'type', 'value', 'shape', 'origin']


def _frame(rows: list, columns: list, meta: dict) -> TypedFrame:
    import pandas as pd
    return TypedFrame(pd.DataFrame(rows, columns=columns), DataType.EVENTS, meta=meta)


def pulse_detection(signal: TypedFrame, column: str = 'value', min_interval_s: float = 0.25,
                    prominence: float = 0.0, prominence_ratio: float = 0.5,
                    polarity: str = 'positive', irregularity: float = 0.25,
                    correction: float = 1.5) -> TypedFrame:
    """Les impulsions d'un signal → des événements `pulse` (un par pic)."""
    found = detect_pulses(_colonne(signal, 'time'), _colonne(signal, column),
                          min_interval_s=min_interval_s, prominence=prominence or None,
                          prominence_ratio=prominence_ratio, polarity=polarity,
                          irregularity=irregularity, correction=correction)
    rows = [{'type': 'pulse', **p} for p in found['pulses']]
    meta = dict(signal.meta or {})
    meta.update({'pulses': {'column': column, 'threshold': found['threshold'],
                            'irregular': found['irregular'], 'gaps': found['gaps'],
                            'min_interval_s': min_interval_s, 'polarity': polarity}})
    return _frame(rows, PULSE_FIELDS, meta)


def pulse_alignment(reference: TypedFrame, other: TypedFrame, max_shift_s: float = 0.0,
                    tolerance_ratio: float = 0.3) -> TypedFrame:
    """La correspondance de deux suites d'impulsions → un événement `match` par paire."""
    found = align_pulses(_colonne(reference, 'time'), _colonne(other, 'time'),
                         max_shift_s=max_shift_s or None, tolerance_ratio=tolerance_ratio)
    rows = [{'type': 'match', **p} for p in found['pairs']]
    meta = {'alignment': {key: found[key] for key in ('offset', 'ratio', 'unmatched_reference',
                                                      'unmatched_other', 'tolerance')},
            'time_map': TIME_MAP}
    return _frame(rows, MATCH_FIELDS, meta)


def pulse_retime(signal: TypedFrame, matches: TypedFrame, retimed: str = 'other',
                 method: str = 'piecewise') -> TypedFrame:
    """Un flux relu sur l'horloge d'en face, par une correspondance (`pulse_alignment`). Ses valeurs
    ne changent pas ; son temps d'origine reste, en colonne."""
    pairs = [{'time': a, 'other_time': b}
             for a, b in zip(_colonne(matches, 'time'), _colonne(matches, 'other_time'))]
    times = _colonne(signal, 'time')
    found = retime(times, pairs, retimed=retimed, method=method)
    df = signal.df.copy()
    if SOURCE_TIME not in df.columns:        # déjà recalé une fois : le temps d'origine est le premier
        df[SOURCE_TIME] = times
    df['time'] = found['times']
    meta = dict(signal.meta or {})
    meta['retime'] = {'method': method, 'retimed': retimed, 'pairs': len(pairs), 'offset': found['offset'],
                      'before': found['before'], 'after': found['after'],
                      **({'time_map': TIME_MAP} if method == 'piecewise' else {})}
    return TypedFrame(df, signal.data_type, meta=meta)


def pulse_speed_track(matches: TypedFrame, retimed: str = 'other') -> TypedFrame:
    """Une correspondance (`pulse_alignment`) → la piste de vitesse AUTOMATIQUE qui l'applique :
    un événement `keyframe` par marqueur de calage."""
    frame = matches.df
    pairs = [{'time': a, 'other_time': b}
             for a, b in zip(_colonne(matches, 'time'), _colonne(matches, 'other_time'))] \
        if 'other_time' in frame.columns else []
    keys = speed_keys(pairs, retimed=retimed)
    meta = {'speed_track': {'retimed': retimed, 'keys': len(keys), 'speed_map': SPEED_MAP,
                            # La place du média recalé sur l'axe : le décalage de la première paire.
                            'start_offset': (pairs[0]['other_time'] - pairs[0]['time']) if pairs else None}}
    return _frame([{'type': 'keyframe', **k} for k in keys], KEY_FIELDS, meta)


_PULSES_IN = PortSpec('pulses', DataType.EVENTS, required_fields=CANONICAL_FIELDS[DataType.EVENTS],
                      description="Une suite d'impulsions (leurs instants) : détectées, ou les temps "
                                  "d'une musique, les mesures d'une partition…")

register(FunctionSpec(
    key='pulse_detection',
    name="Détection d'impulsions",
    description="Les instants des pics d'un signal — battements d'un ECG ou d'un pouls, attaques "
                "d'une musique, pas d'une marche — avec l'intervalle qui précède chacun, la "
                "fréquence qui en découle (par minute) et sa QUALITÉ : un intervalle IRRÉGULIER "
                "(écart à la médiane des précédents) ou un battement probablement MANQUÉ (un "
                "intervalle au-delà de « correction » × l'attendu). Un battement manqué est "
                "signalé, jamais ajouté : aucune valeur n'est inventée (D6). Réglages repris du "
                "biofeedback cardiaque de BIND : distance minimale entre deux pics, proéminence.",
    category=FunctionCategory.DETECTOR,
    tags=['temporel', 'impulsions', 'rythme', 'cardiaque'],
    inputs=[PortSpec('signal', DataType.TIMESERIES, required_fields=CANONICAL_FIELDS[DataType.TIMESERIES],
                     description="Flux échantillonné ; la colonne lue se choisit dans les réglages.")],
    outputs=[PortSpec('pulses', DataType.EVENTS, produced_fields=PULSE_FIELDS,
                      description="Un événement « pulse » par impulsion.")],
    params=[
        ParamSpec('column', 'str', 'value', description="Colonne du signal où chercher les pics.",
                  label='Colonne du signal'),
        ParamSpec('min_interval_s', 'float', 0.25, min=0.0, unit='s',
                  description="Distance minimale entre deux impulsions (0,25 s : 240 par minute). Un signal "
                              "échantillonné plus lentement compare chaque mesure à ses deux voisines.",
                  label='Intervalle minimal'),
        ParamSpec('prominence', 'float', 0.0, min=0.0,
                  description="Proéminence minimale d'un pic, dans l'unité du signal ; 0 : déduite "
                              "des pics eux-mêmes (réglage suivant). À DONNER pour des impulsions rares "
                              "(plus de 10 s entre deux) : la déduction y prendrait le bruit pour "
                              "des impulsions.",
                  label='Proéminence'),
        ParamSpec('prominence_ratio', 'float', 0.5, min=0.0, max=1.0,
                  description="Sans proéminence donnée : la part de la proéminence d'une impulsion "
                              "typique du signal qu'un pic doit atteindre. Une ligne de base qui "
                              "dérive n'y change rien.",
                  label='Proéminence relative'),
        ParamSpec('polarity', 'enum', 'positive',
                  choices=[(v, POLARITY_NAMES.get(v, v)) for v in POLARITIES],
                  description="Pics vers le haut, ou vers le bas (une dérivation inversée).",
                  label='Polarité'),
        ParamSpec('irregularity', 'float', 0.25, min=0.0,
                  description="Écart toléré à l'intervalle attendu, en proportion, avant de dire "
                              "un intervalle irrégulier.", label='Irrégularité tolérée'),
        ParamSpec('correction', 'float', 1.5, min=1.0,
                  description="Au-delà de ce multiple de l'intervalle attendu, un battement est "
                              "dit manqué.", label='Seuil de battement manqué'),
    ],
    cost={'cpu_bound': True},
    fn=pulse_detection,
))

register(FunctionSpec(
    key='pulse_alignment',
    name="Alignement d'impulsions",
    description="La CORRESPONDANCE de deux suites d'impulsions : l'impulsion de l'autre suite en "
                "face de chaque impulsion de la référence, avec leur décalage et le rapport de "
                "durée depuis la paire précédente — deux tempos qui s'écartent peu à peu restent "
                "appariés ; une impulsion sans vis-à-vis est comptée, jamais inventée. Une DONNÉE, "
                "jamais appliquée d'office : « Recaler un flux » l'applique à des données, la "
                "piste de vitesse à un média joué au temps d'un autre. Entre deux paires, le temps se répartit en "
                "ligne droite — dit dans la méta de la sortie.",
    category=FunctionCategory.JOIN,
    tags=['temporel', 'impulsions', 'rythme', 'alignement'],
    inputs=[_PULSES_IN, PortSpec('other', DataType.EVENTS, required_fields=CANONICAL_FIELDS[DataType.EVENTS],
                                 description="La suite à mettre en face de la référence.")],
    outputs=[PortSpec('matches', DataType.EVENTS, produced_fields=MATCH_FIELDS,
                      description="Un événement « match » par paire, à l'instant de la référence.")],
    params=[
        ParamSpec('max_shift_s', 'float', 0.0, min=0.0, unit='s',
                  description="Décalage de départ le plus grand admis ; 0 : sans borne.",
                  label='Décalage maximal'),
        ParamSpec('tolerance_ratio', 'float', 0.3, min=0.0, max=1.0,
                  description="Écart admis entre l'instant attendu et l'impulsion trouvée, en part "
                              "de l'intervalle médian de la référence.",
                  label='Tolérance relative'),
    ],
    cost={'cpu_bound': True},
    fn=pulse_alignment,
))

register(FunctionSpec(
    key='pulse_retime',
    name="Recaler un flux par ses impulsions",
    description="Le flux relu sur l'horloge d'un autre, par la correspondance de deux suites "
                "d'impulsions : deux appareils qui ont chacun leur horloge, mis au même temps par ce "
                "qu'ils ont vu tous les deux (un déclencheur, un battement). Les VALEURS ne changent "
                "pas, seul le temps est relu ; le temps d'origine reste dans la colonne « source_time ». "
                "Par tranche entre deux paires quand les horloges dérivent, d'un bloc quand elles ont "
                "le même pas. Hors des paires, seul le décalage du bord est connu : le nombre "
                "d'échantillons concernés est dit dans la méta. Sans aucune paire, refusé.",
    category=FunctionCategory.RESAMPLER,
    tags=['temporel', 'impulsions', 'alignement', 'synchronisation'],
    inputs=[PortSpec('signal', DataType.TIMESERIES, required_fields=CANONICAL_FIELDS[DataType.TIMESERIES],
                     description="Le flux à recaler, daté par l'horloge de l'une des deux suites."),
            PortSpec('matches', DataType.EVENTS, required_fields=['time', 'other_time'],
                     description="Une correspondance (`pulse_alignment`) : `time` et `other_time`.")],
    outputs=[PortSpec('signal', DataType.TIMESERIES, produced_fields=['time', SOURCE_TIME],
                      description="Le même flux, au temps de l'autre horloge.")],
    params=[
        ParamSpec('retimed', 'enum', 'other',
                  choices=[(v, RETIMED_NAMES.get(v, v)) for v in RETIMED],
                  description="L'horloge du flux reçu : celle de l'autre suite (il passe au temps de "
                              "la référence), ou celle de la référence.", label='Flux recalé'),
        ParamSpec('method', 'enum', 'piecewise',
                  choices=[(v, RETIME_METHOD_NAMES.get(v, v)) for v in RETIME_METHODS],
                  description="Tranche par tranche entre deux paires (les horloges dérivent), ou d'un "
                              "bloc, du décalage médian (elles ont le même pas).", label='Recalage'),
    ],
    cost={'cpu_bound': True},
    fn=pulse_retime,
))

register(FunctionSpec(
    key='pulse_speed_track',
    name="Piste de vitesse d'un alignement",
    description="La piste de VITESSE automatique qui applique une correspondance d'impulsions : "
                "jouée à cette vitesse, la suite recalée fait tomber chacune de ses impulsions "
                "sur celle d'en face. Les paires sont des marqueurs de calage (ceux des stations "
                "audio : une vitesse par tranche entre deux marqueurs) ; une image clé par paire, "
                "au temps source du média recalé, vitesse TENUE jusqu'à la suivante, origine "
                "« auto » — des images clés posées à la main la surchargent. Au-delà des "
                "extrêmes, la vitesse 1.",
    category=FunctionCategory.TRANSFORM,
    tags=['temporel', 'impulsions', 'rythme', 'alignement', 'vitesse'],
    inputs=[PortSpec('matches', DataType.EVENTS, required_fields=CANONICAL_FIELDS[DataType.EVENTS],
                     description="Une correspondance (`pulse_alignment`) : `time` et `other_time`.")],
    outputs=[PortSpec('keys', DataType.EVENTS, produced_fields=KEY_FIELDS,
                      description="Un événement « keyframe » par marqueur : la vitesse de la tranche.")],
    params=[
        ParamSpec('retimed', 'enum', 'other',
                  choices=[(v, RETIMED_NAMES.get(v, v)) for v in RETIMED],
                  description="Le média qu'on fait jouer à vitesse variable : celui de l'autre "
                              "suite (il suit la référence), ou celui de la référence.",
                  label='Média à vitesse variable'),
    ],
    cost={'cpu_bound': True},
    fn=pulse_speed_track,
))
