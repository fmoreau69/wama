"""
Le RELEVÉ d'une base connectée — ce qu'elle contient, compté une fois, en tâche de fond.

Fabien, 2026-12-20 (`WAMA_DATA_WORLD §11.8bis`, point 2) : *connecter, pas importer* — la connexion d'un
dossier est presque instantanée, « les attributs et le contenu de chaque base se relèvent en tâche de
fond et sont portés par la card ». Le cycle (mise en file à l'arrivée du fichier, rangement, version,
échec dit) est celui du commun, `wama/common/utils/file_surveys.py` ; ce module ne dit que ce qui se
relève et la ligne qu'une card en montre.

Rien n'est interprété. Un relevé dit les attributs que la base DÉCLARE, ses flux avec leur type, leurs
colonnes, leur effectif et leurs bornes. Il ne dit pas qu'un flux est « cardiaque » : aucun compte ne
l'établit, et un nom n'est pas une nature (`§13.6` — la machine compte, l'humain nomme) ; une personne la
déclare au manifeste (`signals[].nature`, 2026-12-25), que `dataset.lots_with` lit. Ni le rôle d'un
attribut dans le plan d'expérience : le manifeste le dit, `dataset.locate` l'y retrouve.

⚠ Les attributs peuvent décrire une PERSONNE (âge, groupe). Le relevé est rangé chez l'utilisateur, à
côté des fichiers dérivés de ses médias, servi à qui peut lire la base et effacé avec elle ; ce qui sort
vers l'assistant est la ligne seule, sans aucun attribut (l'outil `assistant_tools.describe_databases` dit
le NOM des attributs et combien de valeurs ils prennent, jamais une valeur).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from wama.common.catalog.data_types import DataType
from wama.common.utils.file_surveys import Survey


def measure(path) -> Dict[str, Any]:
    """Le contenu d'une base, en JSON : `format`, `attributes`, `media` (combien de médias liés), `start`,
    `end` et `streams`, chacun `{name, data_type, rows?, start?, end?, columns?, fs?, rate?, …}`.

    `fs` est la cadence DÉCLARÉE (souvent absente) ; `rate`, la moyenne qu'on MESURE sur un flux
    échantillonné. Les attributs que WAMA écrit pour lui-même n'y sont pas."""
    from . import sources
    from .work_file import is_technical
    path = Path(path)
    reader = sources.reader_for(path)
    if reader is None or reader.nature != 'dataset':
        raise ValueError(f"« {path.name} » n'est pas une base que WAMA sait lire")
    info = reader.probe(path)
    facts = reader.stream_facts(path)
    streams = []
    for name in info.streams:
        kind, stream = info.data_types.get(name, ''), dict(facts.get(name) or {})
        rows, span = stream.get('rows') or 0, _span(stream)
        if kind == DataType.TIMESERIES and rows > 1 and span:
            stream['rate'] = round((rows - 1) / span, 3)
        streams.append({'name': name, 'data_type': kind,
                        **{k: v for k, v in stream.items() if v not in (None, {}, '')}})
    # Dans le temps de la SESSION : un flux décalé (`offset`) commence où le référentiel le place.
    bounds = [(s['start'] + s.get('offset', 0.0), s['end'] + s.get('offset', 0.0))
              for s in streams if _span(s) is not None]
    return {'format': info.format, 'media': len(info.media), 'streams': streams,
            'attributes': {str(k): v for k, v in info.attributes.items() if not is_technical(str(k))},
            'start': min((b[0] for b in bounds), default=None),
            'end': max((b[1] for b in bounds), default=None)}


def _span(stream: Dict[str, Any]):
    start, end = stream.get('start'), stream.get('end')
    numbers = isinstance(start, (int, float)) and isinstance(end, (int, float))
    return end - start if numbers else None


def line(survey: Dict[str, Any]) -> str:
    """Ce qu'une card montre d'une base : « trip • 28 flux • 5 298 118 lignes • 34:02 »."""
    from wama.common.utils.durations import format_duration
    streams = survey.get('streams') or []
    parts = [str(survey.get('format') or 'base'), f"{len(streams)} flux"]
    if any('rows' in s for s in streams):
        rows = sum(s.get('rows') or 0 for s in streams)
        parts.append(f"{rows:,}".replace(',', ' ') + (' lignes' if rows > 1 else ' ligne'))
    span = _span(survey)
    if span:
        parts.append(format_duration(span))
    if survey.get('media'):
        parts.append(f"{survey['media']} média{'s' if survey['media'] > 1 else ''} lié"
                     f"{'s' if survey['media'] > 1 else ''}")
    return ' • '.join(parts)


#: Inscrit par `wama_data/apps.py:ready()`. La clé nomme le fichier rangé (`<base>.contents.survey.json`).
SURVEY = Survey(key='contents', label='Contenu de la base', natures=('dataset',),
                measure='wama_data.survey:measure', line='wama_data.survey:line')
