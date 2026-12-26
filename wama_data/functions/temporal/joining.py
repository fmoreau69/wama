"""
Déclaration au catalogue de la JOINTURE de segments non contigus (implémentation :
`wama_data/core/joining.py`) — 2026-12-25, `WAMA_DATA_WORLD §11.8bis` point 5. Aucune logique ici,
des adaptateurs de ports, comme le Calculator.

Trois fonctions plutôt qu'une à trois modes : elles ne rendent pas la même chose. Juxtaposer garde le
temps d'origine, concaténer en donne un autre (donc une autre TABLE, §9quater.4), raccorder ajoute une
colonne à la table concaténée. Chacune porte la suivante : le choix de la jointure se lit dans la
chaîne, il ne se cache pas dans un réglage.
"""
from __future__ import annotations

from wama.common.catalog.data_types import CANONICAL_FIELDS, DataType, TypedFrame
from wama.common.catalog.function_catalog import (FunctionCategory, FunctionSpec, ParamSpec,
                                                  PortSpec, register)
from ...core.joining import (JOINT_METHOD_NAMES, JOINT_METHODS, blend_joints, on_continuous_time, pieces,
                             take)
from ...core.naming import SOURCE_TIME, derived_name
from .segmentation import _colonne, _fin

#: Le segment d'où vient chaque ligne : son rang dans la table reçue (à partir de 1), et son nom.
FROM_SEGMENT = 'from_segment'
FROM_SEGMENT_NAME = 'from_segment_name'


def _joined(signal: TypedFrame, segments: TypedFrame, spacing_s: float = 0.0):
    """Les lignes du signal prises par les segments, chacune à son segment d'origine, et le compte
    rendu — ce que juxtaposer et concaténer ont en commun."""
    taken = [c for c in (FROM_SEGMENT, FROM_SEGMENT_NAME) if c in signal.df.columns]
    if taken:
        raise ValueError(f"ce signal est déjà issu d'une jointure (colonne « {taken[0]} ») : joindre "
                         f"depuis le signal de départ, sinon l'origine de ses lignes serait perdue")
    rows = [{'start': r.get('start'), 'end': _fin(r.get('end')), 'name': r.get('name')}
            for r in segments.df.to_dict('records')]
    if not rows:
        raise ValueError("aucun segment à joindre")
    parts = pieces(rows, spacing_s=spacing_s)
    spans = take(_colonne(signal, 'time'), parts)
    index = [i for lo, hi in spans for i in range(lo, hi)]
    df = signal.df.iloc[index].reset_index(drop=True)
    df[FROM_SEGMENT] = [p['rank'] for p, (lo, hi) in zip(parts, spans) for _ in range(lo, hi)]
    if any(p['name'] for p in parts):
        df[FROM_SEGMENT_NAME] = [p['name'] for p, (lo, hi) in zip(parts, spans) for _ in range(lo, hi)]
    report = {'segments': len(rows), 'kept': len(index), 'left_out': len(signal.df) - len(index),
              'covered': len(rows) - len(parts), 'empty': sum(1 for lo, hi in spans if hi == lo),
              'trimmed_s': sum(p['trimmed'] for p in parts)}
    return df, parts, spans, report


def segment_juxtapose(signal: TypedFrame, segments: TypedFrame) -> TypedFrame:
    """Les échantillons des segments, à leur temps d'origine, chacun à son segment."""
    df, _parts, _spans, report = _joined(signal, segments)
    return TypedFrame(df, signal.data_type,
                      meta={**(signal.meta or {}), 'joining': {'method': 'juxtapose', **report}})


def segment_concatenate(signal: TypedFrame, segments: TypedFrame, spacing_s: float = 0.0) -> TypedFrame:
    """Les échantillons des segments mis bout à bout sur un temps continu, celui d'origine gardé."""
    df, parts, spans, report = _joined(signal, segments, spacing_s)
    if any(p['end'] is None for p in parts):
        raise ValueError(f"le segment {parts[-1]['rank']} est encore ouvert (sa fin n'est pas connue) : "
                         f"le fermer avant de concaténer, sinon la durée du temps continu est inventée")
    origins = [p for p, (lo, hi) in zip(parts, spans) for _ in range(lo, hi)]
    if SOURCE_TIME not in df.columns:
        df[SOURCE_TIME] = df['time']
    df['time'] = [on_continuous_time(t, p) for t, p in zip(df['time'], origins)]
    return TypedFrame(df, signal.data_type, meta={**(signal.meta or {}), 'joining': {
        'method': 'concatenate', 'spacing_s': spacing_s, **report,
        # La correspondance entière : elle relit tout autre instant de l'enregistrement.
        'pieces': [{k: p[k] for k in ('rank', 'name', 'start', 'end', 'at')} for p in parts]}})


def joint_blending(signal: TypedFrame, column: str = 'value', window_s: float = 1.0,
                   method: str = 'blend') -> TypedFrame:
    """Le saut de chaque jonction effacé, dans une colonne de plus ; les lignes touchées le disent."""
    if FROM_SEGMENT not in signal.df.columns:
        raise ValueError(f"colonne « {FROM_SEGMENT} » absente : un raccord se fait sur des segments "
                         f"joints (« Concaténer des segments »)")
    values, touched, joints = blend_joints(_colonne(signal, 'time'), _colonne(signal, column),
                                           _colonne(signal, FROM_SEGMENT), window_s, method)
    df = signal.df.copy()
    name = derived_name(column, 'joined')
    df[name] = values
    df[derived_name(name, 'changed')] = touched
    meta = dict(signal.meta or {})
    meta['joints'] = {**meta.get('joints', {}), name: {
        'method': method, 'window_s': window_s, 'changed': sum(touched), 'joints': joints}}
    return TypedFrame(df, signal.data_type, meta=meta)


_SIGNAL = PortSpec('signal', DataType.TIMESERIES, required_fields=CANONICAL_FIELDS[DataType.TIMESERIES],
                   description="Le flux dont on garde des portions. Il n'est jamais réécrit.")
_SEGMENTS = PortSpec('segments', DataType.SEGMENTS, required_fields=CANONICAL_FIELDS[DataType.SEGMENTS],
                     description="Les portions à garder, contiguës ou non. Un échantillon que deux "
                                 "segments se partagent n'est pris qu'une fois, par le premier.")

register(FunctionSpec(
    key='segment_juxtapose',
    name="Juxtaposer des segments",
    description="Les échantillons des segments choisis, à leur temps d'ORIGINE, chacun portant son "
                "segment (« from_segment »). Le trou entre deux segments reste un trou : rien n'est "
                "perdu, déplacé ni changé — la jointure par défaut. Un calcul par segment se fait "
                "ensuite avec « Indicateurs par segment ».",
    category=FunctionCategory.JOIN,
    tags=['temporel', 'segmentation', 'jointure'],
    inputs=[_SIGNAL, _SEGMENTS],
    outputs=[PortSpec('signal', DataType.TIMESERIES, produced_fields=['time', FROM_SEGMENT],
                      description="Les lignes gardées, colonnes d'origine comprises.")],
    params=[],
    cost={'cpu_bound': True},
    fn=segment_juxtapose,
))

register(FunctionSpec(
    key='segment_concatenate',
    name="Concaténer des segments",
    description="Les segments choisis mis bout à bout sur un temps CONTINU qui part de 0 ; le temps "
                "d'origine reste dans « source_time ». Aucune valeur ne change, mais un calcul glissant "
                "ou une dérivée lit désormais les deux côtés d'une jonction comme voisins : à préférer "
                "quand la suite a besoin d'un signal d'un seul tenant. Le temps continu ne dépend que "
                "des segments : deux flux concaténés sur les mêmes segments restent alignés. Un "
                "segment encore ouvert est refusé.",
    category=FunctionCategory.JOIN,
    tags=['temporel', 'segmentation', 'jointure'],
    inputs=[_SIGNAL, _SEGMENTS],
    outputs=[PortSpec('signal', DataType.TIMESERIES, produced_fields=['time', SOURCE_TIME, FROM_SEGMENT],
                      description="Le signal d'un seul tenant ; la méta « joining » dit où est passé "
                                  "chaque segment.")],
    params=[ParamSpec('spacing_s', 'float', 0.0, min=0.0, unit='s',
                      description="Le temps laissé entre deux segments ; 0 : bout à bout.",
                      label='Espace entre deux segments')],
    cost={'cpu_bound': True},
    fn=segment_concatenate,
))

register(FunctionSpec(
    key='joint_blending',
    name="Raccorder les jonctions",
    description="Efface le SAUT qu'une concaténation laisse entre deux segments, sur une fenêtre à "
                "cheval sur chaque jonction. ⚠ Il CHANGE des valeurs : elles vont dans une colonne de "
                "plus (« <colonne>_joined »), la colonne d'origine reste, et chaque ligne dit si elle "
                "a été touchée (« <colonne>_joined_changed »). Une valeur absente le reste.",
    category=FunctionCategory.ENRICHER,
    tags=['temporel', 'jointure', 'lissage'],
    inputs=[PortSpec('signal', DataType.TIMESERIES, required_fields=['time', FROM_SEGMENT],
                     description="Des segments joints par « Concaténer des segments ».")],
    outputs=[PortSpec('signal', DataType.TIMESERIES,
                      description="Le signal, augmenté des colonnes « <colonne>_joined » et "
                                  "« <colonne>_joined_changed ».")],
    params=[
        ParamSpec('column', 'str', 'value', description="Colonne du signal à raccorder.", label='Colonne'),
        ParamSpec('window_s', 'float', 1.0, min=0.0, unit='s',
                  description="Largeur de la fenêtre, la moitié de chaque côté de la jonction. Elle ne "
                              "dépasse jamais les deux segments raccordés.", label='Largeur du raccord'),
        ParamSpec('method', 'enum', 'blend',
                  choices=[(v, JOINT_METHOD_NAMES.get(v, v)) for v in JOINT_METHODS],
                  description="Le fondu garde la forme du signal, le lissage l'adoucit, l'interpolation "
                              "la remplace par une droite.", label='Raccord'),
    ],
    cost={'cpu_bound': True},
    fn=joint_blending,
))
