"""
Le VIEW-MODEL de l'Explorer — une DÉCLARATION de ce qu'on regarde.

Seconde moitié du cœur de l'Explorer (`WAMA_DATA_WORLD.md §9quater.7`), la première étant le pont
(`frames.py`). Elle répond à : **quels flux, quelle fenêtre, quelle résolution, quelles colonnes
dérivées** — et elle y répond par un objet SÉRIALISABLE, donc rejouable, diffable, et entrant dans
un manifeste. Même geste que la déclaration d'export (§9quater.5) : *on persiste la déclaration,
pas les valeurs.*

CE QUE CE MODULE APPORTE, ET QUI N'EXISTAIT PAS

    La règle de §9quater.4 — « une colonne calculée reste dans SA table tant que la CLÉ TEMPORELLE
    ne change pas » — était jusqu'ici une DOCTRINE écrite et une propriété émergente du Calculator.
    Ici elle devient **exécutable**, et surtout **dérivée du catalogue** : c'est la
    `FunctionCategory` déclarée par chaque fonction qui décide, pas une liste de noms tenue à jour
    à la main.

        adjointes à la table      TRANSFORM  ENRICHER
        nouvelle table            DETECTOR  INDICATOR  RESAMPLER  AGGREGATE  JOIN

    Ce découpage n'est pas une invention : il se lit dans les définitions mêmes des catégories
    (`function_catalog.py`) — « ajoute des champs/colonnes à l'entrée » et « même type en sortie »
    d'un côté ; « produit des events », « produit un scalaire », « change l'échantillonnage »,
    « agrège par groupe », « combine plusieurs entrées » de l'autre. **Ajouter une fonction au
    catalogue la range donc automatiquement du bon côté, sans toucher ce fichier.**

⚠ POURQUOI LA FENÊTRE EST DANS LA DÉCLARATION, et pas un paramètre d'appel. Une vue sans fenêtre
n'est pas rejouable : rouvrir « la même vue » sur un autre corpus doit montrer la même chose. Et
`buckets` y est parce que la RÉSOLUTION fait partie de ce qu'on regarde — sur 5 M points, le tracé
à 2000 tranches et le tracé à 200 ne disent pas la même chose du signal.

⚠ CE MODULE NE MATÉRIALISE RIEN DE DURABLE. `apply()` calcule à la demande et rend des cadres ;
il n'écrit pas. C'est la conséquence directe de §9quater.5 — une colonne matérialisée devient
périmée vis-à-vis de sa source sans que rien ne le signale, et l'enregistrement réel fait 1,28 Go.

⭐ VOCABULAIRE PASSÉ À L'ANGLAIS le 2026-12-25 (`tracks`, `fields`, `window`, `derived`), clés sérialisées
comprises : aucune vue n'était encore écrite nulle part, et la première route qui en lit une
(`wama_data/views.py`) aurait figé l'ancien.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from wama.common.catalog.data_types import DataType, TypedFrame
from wama.common.catalog.function_catalog import get
from wama.common.services.function_process import compute_place

from .core.naming import annex_name
from .core.temporal import TemporalReferential
from .frames import frame_from_referential

# ══════════════════════════════════════════════════════════════════════════════════════════════
# 1. LA RÈGLE, dérivée du catalogue — RÉ-EXPORTÉE depuis le commun
# ══════════════════════════════════════════════════════════════════════════════════════════════
#
# ⚠ Elle est NÉE ici et a DÉMÉNAGÉ le 2026-09-09 dans `common/catalog/function_catalog.py`,
# à côté de la `FunctionCategory` sur laquelle elle porte et de `can_connect` qui la
# consomme. Motif : le STUDIO (substrat) doit la lire pour valider un graphe, et le faire
# depuis `wama_data` aurait fait dépendre le substrat du monde Data — le défaut même que
# le AGENTS.md interdit (« un monde n'est pas un sous-dossier du substrat »).
#
# Ré-exportée telle quelle : `from .view import changes_time_key` continue de fonctionner,
# et `tests_view.py` — qui importe les deux ensembles — n'a pas une ligne à changer.
from wama.common.catalog.function_catalog import (       # noqa: F401 (ré-export délibéré)
    CATEGORIES_ADJOINTES, CATEGORIES_NOUVELLE_TABLE, changes_time_key)


# ══════════════════════════════════════════════════════════════════════════════════════════════
# 2. La DÉCLARATION
# ══════════════════════════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class Track:
    """Un flux regardé, et les CHAMPS qu'on en montre. `fields` vide = tous."""
    stream: str
    fields: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.stream or not isinstance(self.stream, str):
            raise ValueError("une piste doit nommer son flux")
        if not isinstance(self.fields, tuple) or not all(isinstance(name, str) for name in self.fields):
            raise ValueError(f"« {self.stream} » : les champs d'une piste sont une liste de noms de colonnes")


@dataclass(frozen=True)
class Window:
    """Ce qu'on regarde du temps, ET à quelle résolution.

    `buckets = 0` : pas de décimation — c'est la TABLE, qui montre les échantillons réels.
    `buckets > 0` : le TRACÉ, décimé en autant de tranches (en pratique : la largeur en pixels).
    Les deux sortent du même référentiel, mais ne répondent pas à la même question.
    """
    t0: Optional[float] = None
    t1: Optional[float] = None
    buckets: int = 0

    def __post_init__(self) -> None:
        for bound in (self.t0, self.t1):
            if bound is not None and (isinstance(bound, bool) or not isinstance(bound, (int, float))
                                      or not abs(bound) <= sys.float_info.max):      # NaN compris
                raise ValueError(f"une borne de fenêtre est un nombre de secondes, pas {bound!r}")
        if isinstance(self.buckets, bool) or not isinstance(self.buckets, int):
            raise ValueError(f"buckets est un nombre ENTIER de tranches, pas {self.buckets!r}")
        if self.buckets < 0:
            raise ValueError("buckets est un nombre de tranches (≥ 0), pas un indicateur")
        if self.t0 is not None and self.t1 is not None and self.t1 < self.t0:
            raise ValueError(f"fenêtre inversée : t1={self.t1} < t0={self.t0}")

    @property
    def bounded(self) -> bool:
        return self.t0 is not None and self.t1 is not None


@dataclass(frozen=True)
class DerivedColumn:
    """Un calcul DÉCLARÉ sur un flux — pas son résultat.

    C'est le cœur de « on persiste la déclaration, pas les valeurs » (§9quater.5) : cet objet est
    ce qu'on garde, et les valeurs se recalculent. `name` vide laisse la fonction nommer sa sortie
    par sa propre règle (`derived_name()`, `chain_name()`) — une saisie libre ferait perdre le lien
    entre le nom lu dans le tableau et le réglage qui l'a produit.
    """
    function: str
    stream: str
    params: Mapping[str, Any] = field(default_factory=dict)
    name: str = ''

    def __post_init__(self) -> None:
        if not self.function or not self.stream:
            raise ValueError("une colonne dérivée doit nommer sa fonction ET son flux d'entrée")

    @property
    def leaves_table(self) -> bool:
        return changes_time_key(self.function)


@dataclass(frozen=True)
class View:
    """CE QU'ON REGARDE — sérialisable, donc rejouable, diffable, et entrant dans un manifeste."""
    name: str
    tracks: Tuple[Track, ...]
    window: Window = field(default_factory=Window)
    derived: Tuple[DerivedColumn, ...] = ()

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("une vue doit porter un nom")
        if not self.tracks:
            raise ValueError(f"« {self.name} » : aucune piste — il n'y a rien à regarder")
        twice = sorted({s for s in self.streams if self.streams.count(s) > 1})
        if twice:
            raise ValueError(f"« {self.name} » : flux en double ({', '.join(twice)}) — "
                             "une piste par flux, les colonnes se déclarent dans la piste")

    @property
    def streams(self) -> List[str]:
        return [t.stream for t in self.tracks]

    # ── Sérialisation : c'est une DÉCLARATION, elle doit faire l'aller-retour ─────────────────
    def to_dict(self) -> Dict[str, Any]:
        return {
            'name': self.name,
            'tracks': [{'stream': t.stream, 'fields': list(t.fields)} for t in self.tracks],
            'window': {'t0': self.window.t0, 't1': self.window.t1, 'buckets': self.window.buckets},
            'derived': [{'function': d.function, 'stream': d.stream,
                         'params': dict(d.params), 'name': d.name} for d in self.derived],
        }


def from_dict(raw: Mapping[str, Any]) -> View:
    """Reconstruit une vue depuis sa forme sérialisée. Valide comme à la construction."""
    if not isinstance(raw, Mapping):
        raise ValueError(f"déclaration de vue attendue sous forme d'objet, reçu {type(raw).__name__}")
    w = raw.get('window') or {}
    return View(
        name=raw.get('name', ''),
        # Un texte est une suite de lettres : `tuple('value')` en ferait cinq colonnes.
        tracks=tuple(Track(stream=t.get('stream', ''),
                           fields=t['fields'] if isinstance(t.get('fields'), str) else tuple(t.get('fields') or ()))
                     for t in (raw.get('tracks') or ())),
        window=Window(t0=w.get('t0'), t1=w.get('t1'), buckets=w.get('buckets') or 0),
        derived=tuple(DerivedColumn(function=d.get('function', ''), stream=d.get('stream', ''),
                                    params=dict(d.get('params') or {}), name=d.get('name', ''))
                      for d in (raw.get('derived') or ())),
    )


# ══════════════════════════════════════════════════════════════════════════════════════════════
# 3. Application à un référentiel
# ══════════════════════════════════════════════════════════════════════════════════════════════

def validate(view: View, ref: TemporalReferential) -> None:
    """Refuse une vue qui ne s'appliquera pas, EN LE DISANT — avant tout calcul.

    Une vue est une déclaration : ses fautes doivent se voir à la déclaration, comme celles de
    l'arbre de conditions (§9ter.6 B2). Trouver « flux inconnu » après avoir décimé 5 M points
    serait la même faute de conception que le `uialert` unique de l'outil d'origine.
    """
    known = set(ref.names)
    for name in view.streams:
        if name not in known:
            raise ValueError(f"« {view.name} » : flux '{name}' inconnu du référentiel "
                             f"(présents : {', '.join(sorted(known)) or '—'})")
    for d in view.derived:
        if d.stream not in known:
            raise ValueError(f"« {view.name} » : la colonne dérivée '{d.function}' porte sur un flux "
                             f"inconnu '{d.stream}'")
        d.leaves_table          # lève si la fonction ou sa catégorie est inconnue


@dataclass
class Result:
    """Ce qu'une vue produit : les tables regardées, et celles que les calculs ont fait naître.

    ⚠ LES DEUX SONT SÉPARÉES À DESSEIN, et c'est la règle de §9quater.4 rendue VISIBLE : ce qui
    est resté dans `tables` a gardé la clé temporelle de son flux ; ce qui est dans `annexes` en a
    changé. L'interface n'a rien à décider — une colonne qui s'ajoute à la table qu'on regarde, ou
    un onglet qui s'ouvre.
    """
    tables: Dict[str, TypedFrame] = field(default_factory=dict)
    annexes: Dict[str, TypedFrame] = field(default_factory=dict)


def apply(view: View, ref: TemporalReferential) -> Result:
    """Calcule ce que la vue déclare. **Ne persiste RIEN** (§9quater.5).

    Les colonnes dérivées sont appliquées dans l'ordre déclaré : une dérivée peut donc s'appuyer
    sur une colonne produite par la précédente, ce qui est le geste ordinaire d'un tableur.
    """
    validate(view, ref)
    out = Result()
    for t in view.tracks:
        out.tables[t.stream] = frame_from_referential(
            ref, t.stream, t0=view.window.t0, t1=view.window.t1, champs=t.fields or None)

    for d in view.derived:
        spec = get(d.function)
        source = out.tables.get(d.stream)
        if source is None:
            # Le flux porte une dérivée sans être regardé : on le charge quand même, sinon la
            # déclaration serait à moitié honorée sans que rien ne le dise.
            source = frame_from_referential(ref, d.stream, t0=view.window.t0, t1=view.window.t1)
        # Les réglages DÉCLARÉS passent par la porte de la fonction (types, bornes, refus nommés —
        # `FunctionSpec.call_params`, la même qu'au lancement d'un nœud du Studio) ; un réglage que
        # la fonction ne déclare pas reste tel quel, c'est sa signature qui le juge.
        params = dict(d.params)
        with compute_place(spec):
            result = spec.fn(source, **{**params, **spec.call_params(params)})
        if d.leaves_table:
            out.annexes[d.name or annex_name(d.stream, d.function)] = result
        else:
            out.tables[d.stream] = result      # la fonction a adjoint sa colonne à l'entrée
    return out


#: Colonnes tracées d'un flux dont on n'a pas choisi les colonnes — la palette du graphe en a autant
#: (`brick-timeseries-chart.js`) ; au-delà, deux courbes auraient la même couleur.
DEFAULT_COLUMNS = 10


def plot(view: View, path) -> Dict[str, Any]:
    """Ce que la vue montre d'un fichier, en COURBES : `{tracks: {flux: donnée}, span, window}`.

    Une donnée est celle que toute brique de courbes lit (`TypedFrame.to_payload`), à la cadence de SON
    flux : rien n'est rééchantillonné sur une grille commune. Trop dense pour la résolution, un flux
    rend deux colonnes par mesure, son minimum et son maximum par tranche, et `meta.bands` les apparie
    (`{colonne: [minimum, maximum]}`). `span` est l'étendue des flux regardés, ce qui borne un zoom.

    ⚠ N'utilise ni `apply()` ni le référentiel : charger les instants d'un flux de deux millions
    d'échantillons coûte 2,6 s (`sources/_window.py`). Exige `buckets > 0` — 0 veut dire « la table,
    les échantillons réels » (`Window`), et un défaut implicite tracerait autre chose que la vue."""
    from .sources import read_window

    if view.window.buckets <= 0:
        raise ValueError(f"« {view.name} » : buckets doit être > 0 pour un tracé "
                         "(0 signifie « table, échantillons réels »)")
    if view.derived:
        raise ValueError(f"« {view.name} » : une colonne calculée ne se trace pas encore — elle se lit en table")
    tracks, spans = {}, []
    for track in view.tracks:
        read = read_window(path, track.stream, view.window.t0, view.window.t1, view.window.buckets,
                           track.fields or None)
        tracks[track.stream] = _payload(read, chosen=bool(track.fields))
        if read.span:
            spans.append(read.span)
    span = [min(s[0] for s in spans), max(s[1] for s in spans)] if spans else None
    return {'tracks': tracks, 'span': span, 'window': {'t0': view.window.t0, 't1': view.window.t1}}


def _payload(read, chosen: bool) -> Dict[str, Any]:
    import pandas as pd

    names = list(read.columns)
    drawn = names if chosen else names[:DEFAULT_COLUMNS]
    columns, bands, labels = {'time': read.times}, {}, {}
    for name in drawn:
        declared = {'label': name, **({'unit': read.units[name]} if read.units.get(name) else {})}
        if read.raw:
            columns[name], labels[name] = read.columns[name], declared
            continue
        # `:` ne se trouve pas dans un nom de colonne saisi : la paire ne recouvre aucune mesure.
        bands[name] = [f'{name}:min', f'{name}:max']
        labels[name] = declared
        for key, values in zip(bands[name], read.columns[name]):
            columns[key], labels[key] = values, declared
    meta = {'columns': labels, 'bands': bands, 'cadence': read.cadence,
            'not_drawn': read.not_drawn, 'not_shown': names[len(drawn):]}
    return TypedFrame(pd.DataFrame(columns), DataType.TIMESERIES, meta=meta).to_payload()
