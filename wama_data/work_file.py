"""
LE FICHIER DE TRAVAIL d'une card — le `.wdat` TRANSITOIRE, bac à sable de ses traitements.

Décision de Fabien du 2026-11-11 (`WAMA_DATA_WORLD §11.8 ⑩.2`) : *« De la même manière qu'on
construit une application en bac à sable dans WAMA, il faut passer par un `.wdat` transitoire qui
sert lui-même de bac à sable aux traitements, permettant de faire des tests à volonté, sans risque
de corruption de la bdd source, et c'est l'utilisateur qui décide de l'écriture du résultat dans la
bdd source. »* Quelle que soit la source, un process n'écrit QUE dans le fichier de travail de sa
card ; les données de l'utilisateur y TRANSITENT, elles n'entrent jamais dans la base de WAMA.

CE MODULE EST LE RANGEMENT que le monde Data inscrit au substrat
(`common/services/function_process.register_work_store`, depuis `apps.py`) : le substrat décide de
l'EMPLACEMENT du fichier (un par card, dans le dossier temporaire de son propriétaire), le monde
Data de son FORMAT. Il ne réécrit rien de ce qui existe : l'écrivain de conteneur
(`containers.write`, écriture atomique), le lecteur natif (`sources/wdat.py`), le pont
(`frames.signal_from_frame` / `frame_from_referential`).

  • une sortie à CLÉ DE TEMPS (`time`, ou `start`/`end`) devient un FLUX ; sinon une table NON
    temporelle (`Context.tables`, forme provisoire du même jour) ;
  • rejouer un process REMPLACE sa table — on teste à volonté ; les autres tables du fichier,
    ses attributs (coordonnées d'axes) et ses médias liés sont gardés tels quels ;
  • l'EMPREINTE rendue est celle du CONTENU de la table, pas du fichier, qui porte les sorties de
    tous les process de la card.

LA CLÉ ET LES COLONNES CALCULÉES — jamais la table d'entrée recopiée (décision de Fabien du
2026-11-11 sur l'avis du concile, `§11.8 ⑩.2` point 3 ; appliquée le 2026-12-19). Un process qui
GARDE la clé (catégorie `TRANSFORM` / `ENRICHER`, `function_catalog.CATEGORIES_ADJOINTES`) rend sa
table d'entrée entière plus ses colonnes : sur un flux de 2 M de lignes, une colonne calculée
recopiait tout le flux. Le substrat passe la table d'entrée (`base`) ; si elle est elle-même une
table de CE fichier, dont l'empreinte enregistrée est celle qu'on a lue, et si la sortie a
exactement ses lignes (même clé, ligne à ligne), seules la clé et les colonnes NOUVELLES ou
CHANGÉES sont rangées. La provenance (table de base, son empreinte, l'ordre des colonnes) va dans
`WamaMeta` sous `work.base.<table>` ; la relecture recompose le cadre À L'IDENTIQUE, par la clé, et
REFUSE en le nommant une base qui a changé depuis (son empreinte, `work.fingerprint.<table>`) —
jamais un alignement deviné. Dans tout autre cas (table sans clé de temps, lignes différentes, base
inconnue), la sortie est rangée entière : rien ne se perd.

⏳ Ce qu'il ne fait pas encore (même décision, points 3-4) : lire une table de la SOURCE connectée
de la card (aucune card n'a encore de source connectée — c'est la card du Data Analyzer), et le
geste de REPORT vers la source par comparaison.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from wama.common.catalog.data_types import DataType, TypedFrame

#: Les clés de `WamaMeta` que l'écrivain pose lui-même : relire un fichier ne les reprend pas comme
#: attributs (`created_at` serait figé, `streams` faux).
_WRITER_KEYS = frozenset({'format', 'schema_version', 'created_at', 'created_by', 'streams'})

#: Les clés de `WamaMeta` propres au FICHIER DE TRAVAIL, par table : sa provenance quand elle ne
#: porte que la clé et ses colonnes calculées (`work.base.<table>`, JSON : table de base, empreinte
#: de la base au calcul, ordre des colonnes), et l'empreinte de son contenu (`work.fingerprint.<table>`)
#: — ce qu'une table qui en dépend compare pour savoir que sa base n'a pas changé.
BASE_PREFIX = 'work.base.'
FINGERPRINT_PREFIX = 'work.fingerprint.'


def is_technical(attribute: str) -> bool:
    """Un attribut que WAMA écrit pour lui-même (format, provenance, empreinte), pas un fait du corpus."""
    return attribute in _WRITER_KEYS or attribute.startswith((BASE_PREFIX, FINGERPRINT_PREFIX))

#: Ce que la relecture pose dans la méta du cadre rendu : son nom de table dans CE fichier — c'est
#: ainsi qu'un cadre relu se PROPOSE comme base d'une table qui garde sa clé. Une proposition, pas une
#: preuve : une fonction qui recopie la méta de son entrée la transmet à sa sortie. Ce qui prouve que
#: le cadre EST la table nommée, c'est son contenu (`canonical_fingerprint`), comparé à l'écriture.
TABLE_META = 'work_table'


def beside_the_streams(path, info):
    """Ce qu'un enregistrement porte à côté de ses flux (`info` : son `probe`), prêt pour un autre fichier :
    attributs — sauf ceux que l'écrivain repose —, médias liés, et d'un `.wdat` ses manifestes et ses tables."""
    from .containers import Context
    from .sources.wdat import WdatReader
    held = Context(attributes={k: v for k, v in (info.attributes or {}).items() if k not in _WRITER_KEYS},
                   media=list(info.media or []))
    if info.format == WdatReader.format:
        reader = WdatReader()
        held.manifests = [p['body'] for p in reader.protocoles(path) if p.get('body')]
        held.tables = [{'name': name, **table} for name, table in reader.tables(path).items()]
    return held


def _time_key(frame: TypedFrame) -> str:
    """La clé de temps du cadre : `start` (segments), `time`, ou '' (table non temporelle)."""
    fields = set(frame.fields)
    if frame.data_type == DataType.SEGMENTS or 'start' in fields:
        return 'start' if 'start' in fields else ''
    return 'time' if 'time' in fields else ''


def _key_columns(frame: TypedFrame) -> list:
    """Les colonnes qui forment la CLÉ d'une ligne : `time`, ou `start` (+ `end` d'un segment)."""
    key = _time_key(frame)
    if not key:
        return []
    return [key, 'end'] if key == 'start' and 'end' in frame.fields else [key]


def fingerprint(frame: TypedFrame) -> str:
    """Empreinte du CONTENU d'un cadre (type, colonnes, valeurs) — ce qui périme l'aval quand la
    sortie change, et seulement alors."""
    digest = hashlib.sha256(str(frame.data_type).encode('utf-8'))
    digest.update(frame.df.to_csv(index=False).encode('utf-8'))
    return digest.hexdigest()


def canonical_fingerprint(frame: TypedFrame) -> str:
    """Empreinte du contenu sous sa forme RANGÉE (lignes triées par la clé, colonnes par nom) : la
    même pour le cadre rendu par une fonction et pour celui que la relecture en rend. C'est celle
    que le fichier garde par table (`work.fingerprint.<table>`)."""
    key = _time_key(frame)
    df = _sorted(frame, key) if key else frame.df.reset_index(drop=True)
    df = df[sorted(df.columns, key=str)]
    digest = hashlib.sha256(str(frame.data_type).encode('utf-8'))
    digest.update(df.to_csv(index=False).encode('utf-8'))
    return digest.hexdigest()


def _sorted(frame: TypedFrame, key: str):
    """Le contenu dans l'ordre où le fichier le range (tri STABLE par la clé, `write`)."""
    return frame.df.sort_values(key, kind='stable').reset_index(drop=True)


def _same(left, right) -> bool:
    """Deux colonnes portent-elles les mêmes valeurs, trou pour trou ?"""
    return len(left) == len(right) and left.reset_index(drop=True).equals(right.reset_index(drop=True))


class WorkStore:
    """Le rangement inscrit au substrat (`function_process.register_work_store`)."""

    extension = '.wdat'

    # ── Lecture ───────────────────────────────────────────────────────────────────────────────
    def read(self, path, table: str) -> TypedFrame:
        """La table `table` du fichier de travail, en cadre typé — un flux par le pont (temps de
        session, famille portée par le catalogue), une table non temporelle telle quelle. Une table
        qui ne porte que sa clé et ses colonnes calculées est RECOMPOSÉE avec sa base, à l'identique ;
        une base qui a changé depuis le calcul est un refus nommé."""
        from .sources import probe
        path = Path(path)
        attributes = probe(path).attributes or {}
        return self._read(path, table, attributes)

    def _read(self, path: Path, table: str, attributes: dict) -> TypedFrame:
        frame = self._stored(path, table)
        provenance = attributes.get(BASE_PREFIX + table)
        if provenance:
            frame = self._recomposed(path, table, frame, json.loads(provenance), attributes)
        frame.meta[TABLE_META] = table
        return frame

    @staticmethod
    def _stored(path: Path, table: str) -> TypedFrame:
        """La table telle qu'elle est RANGÉE dans le fichier."""
        import pandas as pd

        from .frames import frame_from_referential
        from .sources import load
        from .sources.wdat import WdatReader
        tables = WdatReader().tables(path)
        if table in tables:
            t = tables[table]
            return TypedFrame(pd.DataFrame(t['rows'], columns=t['columns']),
                              t['data_type'] or DataType.TABLE,
                              meta={'columns': {c: {'unit': u} for c, u in t['units'].items()}})
        ref = load(path, streams=[table])
        signal = ref.get(table)
        return frame_from_referential(ref, table, data_type=signal.meta.data_type or None)

    def _recomposed(self, path: Path, table: str, stored: TypedFrame, provenance: dict,
                    attributes: dict) -> TypedFrame:
        """`stored` (la clé et les colonnes calculées) recomposé avec sa base, ligne à ligne par la
        clé. Refuse en le nommant ce qui ne se recompose pas exactement."""
        import pandas as pd
        base_name = provenance.get('base') or ''
        now = attributes.get(FINGERPRINT_PREFIX + base_name)
        if not now or now != provenance.get('base_fingerprint'):
            raise ValueError(
                f"la table de travail « {table} » ne porte que ses colonnes calculées, et sa base "
                f"« {base_name} » a changé depuis son calcul (ou n'est plus dans le fichier) : "
                f"rejouez le process qui l'a produite")
        base = self._read(path, base_name, attributes)
        keys = _key_columns(stored)
        if len(base.df) != len(stored.df) or not all(
                k in base.fields and _same(base.df[k], stored.df[k]) for k in keys):
            raise ValueError(f"la table de travail « {table} » ne s'aligne plus sur sa base "
                             f"« {base_name} » (clé différente) : rejouez le process qui l'a produite")
        own = set(stored.fields)
        merged = pd.concat([base.df[[c for c in base.fields if c not in own]].reset_index(drop=True),
                            stored.df.reset_index(drop=True)], axis=1)
        columns = list(provenance.get('columns') or merged.columns)
        lost = [c for c in columns if c not in merged.columns]
        if lost:
            raise ValueError(f"la table de travail « {table} » : colonne(s) introuvable(s) dans sa "
                             f"base « {base_name} » — {', '.join(lost)}")
        units = {**((base.meta or {}).get('columns') or {}), **((stored.meta or {}).get('columns') or {})}
        return TypedFrame(merged[columns], stored.data_type,
                          meta={'columns': {c: units[c] for c in columns if c in units}})

    # ── Écriture ──────────────────────────────────────────────────────────────────────────────
    def write(self, path, name: str, frame: TypedFrame, base: TypedFrame | None = None) -> dict:
        """Range `frame` sous le nom `name` dans le fichier de travail `path` (créé s'il n'existe
        pas), en REMPLAÇANT une table du même nom. `base` : la table d'entrée d'un process qui garde
        la clé (le substrat la passe) — seules la clé et les colonnes calculées sont alors rangées,
        quand la base est une table de ce fichier et que les lignes sont les siennes. Rend
        `{'table', 'fingerprint'}` ; l'empreinte est celle du contenu ENTIER, réduit ou non."""
        from .containers import Context, write
        from .core.temporal import TemporalReferential
        from .frames import signal_from_frame
        path = Path(path)
        referential = TemporalReferential(name=path.stem)
        context = Context()
        if path.exists():
            self._keep(path, name, referential, context)
        content = fingerprint(frame)
        stored, provenance = self._reduced(name, frame, base, context.attributes)
        key = _time_key(stored)
        if key:
            ordered = TypedFrame(_sorted(stored, key), stored.data_type, meta=stored.meta)
            signal = signal_from_frame(ordered, name,
                                       units={c: (d or {}).get('unit') for c, d in
                                              ((stored.meta or {}).get('columns') or {}).items()
                                              if (d or {}).get('unit') and c in stored.fields})
            # La famille portée comme DONNÉE (§9nonies) : celle que la fonction a rendue.
            signal.meta.data_type = stored.data_type
            referential.add(signal)
        else:
            context.tables.append({
                'name': name, 'data_type': stored.data_type, 'columns': list(stored.fields),
                'rows': stored.df.astype(object).where(stored.df.notna(), None).values.tolist(),
                'units': {c: (d or {}).get('unit') for c, d in
                          ((stored.meta or {}).get('columns') or {}).items()
                          if (d or {}).get('unit') and c in stored.fields}})
        context.attributes[FINGERPRINT_PREFIX + name] = canonical_fingerprint(frame)
        if provenance:
            context.attributes[BASE_PREFIX + name] = json.dumps(provenance, ensure_ascii=False)
        write(referential, path, context=context, overwrite=True)
        return {'table': name, 'fingerprint': content}

    @staticmethod
    def _reduced(name: str, frame: TypedFrame, base, attributes: dict):
        """`(cadre à ranger, provenance)` — la clé et les colonnes NOUVELLES ou CHANGÉES quand
        `base` EST une table de ce fichier (son contenu a l'empreinte que le fichier garde pour la
        table qu'elle nomme) et que `frame` a exactement ses lignes ; sinon `(frame, None)`, rangé
        entier."""
        if base is None:
            return frame, None
        base_name = (base.meta or {}).get(TABLE_META) or ''
        key = _time_key(frame)
        if (not base_name or base_name == name or not key or _time_key(base) != key
                or len(base.df) != len(frame.df)):
            return frame, None
        base_fingerprint = attributes.get(FINGERPRINT_PREFIX + base_name) or ''
        if not base_fingerprint or canonical_fingerprint(base) != base_fingerprint:
            return frame, None
        keys = _key_columns(frame)
        if keys != _key_columns(base):
            return frame, None
        mine, theirs = _sorted(frame, key), _sorted(base, key)
        if not all(_same(mine[k], theirs[k]) for k in keys):
            return frame, None
        computed = [c for c in frame.fields if c not in keys
                    and (c not in base.fields or not _same(mine[c], theirs[c]))]
        kept = TypedFrame(frame.df[keys + computed], frame.data_type, meta=frame.meta)
        return kept, {'base': base_name, 'base_fingerprint': base_fingerprint,
                      'columns': list(frame.fields)}

    @staticmethod
    def _keep(path: Path, replaced: str, referential, context) -> None:
        """Ce que le fichier porte déjà et qui RESTE : ses flux et ses tables sauf `replaced`, ses
        attributs (sauf la provenance et l'empreinte de `replaced`), ses médias liés, ses copies
        projetées. Les flux sont relus PARESSEUSEMENT : leurs valeurs ne sont tirées qu'à l'écriture
        du nouveau fichier, avant qu'il ne remplace l'ancien."""
        from .sources import load, probe
        info = probe(path)
        held = beside_the_streams(path, info)
        own = {BASE_PREFIX + replaced, FINGERPRINT_PREFIX + replaced}
        context.attributes.update({k: v for k, v in held.attributes.items() if k not in own})
        context.media.extend(held.media)
        context.manifests.extend(held.manifests)
        kept = [s for s in info.streams if s != replaced]
        if kept:
            existing = load(path, streams=kept)
            for stream in existing.names:
                referential.add(existing.get(stream), offset=existing.offset(stream))
        context.tables.extend(table for table in held.tables if table['name'] != replaced)


#: Le rangement inscrit au substrat par `apps.py`.
STORE = WorkStore()
