"""LES RELEVÉS DE FOND d'un fichier — ce qu'on veut savoir de son contenu sans tenir une requête.

Fabien, 2026-12-20 (`WAMA_DATA_WORLD §11.8bis`, point 2) : connecter un dossier de bases doit être
presque instantané ; ce que chaque base contient (attributs, flux, effectifs, bornes) se relève EN TÂCHE
DE FOND et la card le porte. Mesuré sur la base réelle de 2019 : l'inventaire prend 0,1 s, compter ses
5,3 millions de lignes 11 s.

Un relevé est un FAIT DÉRIVÉ de plus : son cycle est celui des pics fins de l'onde et des pistes
automatiques (`derived_json.DerivedJson` — rangé au dossier caché, à jour tant qu'il est plus récent que
l'original, une tâche par version du fichier, « en file » et « échec » lus d'une marque de cache, balayé
avec son original). Ce module n'y ajoute que la DÉCLARATION : un monde inscrit ce qu'il sait relever des
fichiers de SA nature (`register_survey`, dans son `ready()`), et le commun n'en nomme aucun.

Ce n'est pas une piste (`media_marks`, des marques sur l'axe d'un média), ni la sonde (`media_probe`, une
ligne lue sur-le-champ) : un relevé est un document sur le fichier entier, trop long à lire à la requête.

Le fichier lui-même n'est jamais écrit. Celui d'un dossier connecté se relève à l'adresse de la card qui
le désigne (`light_inputs` : un lien) ; un chemin `mounts/…` sans card n'a pas d'adresse où ranger.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .derived_json import DerivedJson

logger = logging.getLogger(__name__)

#: Le temps d'une file, comprise l'attente : une tâche PERDUE se redemande ensuite (la règle des pics
#: fins, `waveform.DENSE_QUEUED_TTL`).
QUEUED_TTL = 3600


@dataclass(frozen=True)
class Survey:
    """Un relevé DÉCLARÉ : sa clé (un identifiant), les natures de fichier qu'il lit
    (`app_registry.MEDIA_CATEGORIES`), `measure` (`module:fonction`, un chemin → un dict JSON), `line`
    (`module:fonction`, ce dict → la ligne que la card montre). `version` monte quand la mesure change
    de forme : ce qui est rangé d'une autre version se relève à nouveau."""
    key: str
    label: str
    natures: Tuple[str, ...]
    measure: str
    line: str
    version: int = 1

    @property
    def derived(self) -> DerivedJson:
        from .video_compat import SURVEY_SUFFIX, keyed_suffix
        return DerivedJson(f'file_survey_{self.key}_v{self.version}',
                           keyed_suffix(self.key, SURVEY_SUFFIX),
                           'wama.common.tasks:make_file_survey_task', task_args=(self.key,),
                           required='data', queued_ttl=QUEUED_TTL)


_SURVEYS: Dict[str, Survey] = {}


def register_survey(survey: Survey) -> Survey:
    """Inscrit un relevé (idempotent : le dernier inscrit sous une clé la tient). Une déclaration
    incohérente est REFUSÉE ici, pas à la première lecture."""
    from wama.common.app_registry import MEDIA_CATEGORIES
    unknown = [n for n in survey.natures if n not in MEDIA_CATEGORIES]
    if unknown or not survey.natures:
        raise ValueError(f"relevé « {survey.key} » : nature(s) {', '.join(unknown) or 'absente(s)'} "
                         f"hors des natures de fichier")
    if ':' not in survey.measure or ':' not in survey.line:
        raise ValueError(f"relevé « {survey.key} » : `measure` et `line` se nomment par 'module:fonction'")
    survey.derived                                  # la clé est un identifiant, ou elle lève
    _SURVEYS[survey.key] = survey
    return survey


def surveys() -> Dict[str, Survey]:
    return dict(_SURVEYS)


def surveys_for(rel: str) -> List[Survey]:
    """Les relevés qui lisent un fichier de cette nature (l'extension seule : rien n'est ouvert)."""
    from wama.common.app_registry import category_of_path
    nature = category_of_path(rel) if rel else ''
    return [s for s in _SURVEYS.values() if nature in s.natures]


def _state(survey: Survey, rel: str, *, schedule: bool = True) -> dict:
    state = survey.derived.state(rel, schedule=schedule)
    if state['status'] == 'ready' and state['data'].get('version') != survey.version:
        # Rangé par une forme antérieure de la mesure : à relever, comme un fichier modifié.
        queued = schedule and survey.derived.schedule(rel)
        return {'status': 'pending' if queued else 'none'}
    return state


def survey_states(rel: str, *, schedule: bool = True) -> dict:
    """`{clé: {'label', 'status', 'data'?, 'line'?}}` des relevés d'un fichier (chemin relatif d'un champ
    fichier) — `status` : `ready`, `pending`, `failed`, `none`. Un relevé absent part (`schedule`) ; un
    échec se DIT, et se retente seul passé `DerivedJson.failed_ttl` ou quand le fichier change — le
    relancer à chaque lecture ne montrerait jamais que « en cours » (vu au navigateur, 2026-12-24).
    Ne lève jamais."""
    from wama.common.catalog.function_catalog import resolve_impl

    from .media_marks import stored_rel
    out: dict = {}
    try:
        rel = stored_rel(rel)
        for survey in surveys_for(rel):
            state = _state(survey, rel, schedule=schedule)
            entry = {'label': survey.label, 'status': state['status']}
            if state['status'] == 'ready':
                entry['data'] = state['data']['data']
                entry['line'] = resolve_impl(survey.line)(entry['data'])
            out[survey.key] = entry
    except Exception as exc:
        logger.debug(f"[relevé] état illisible pour {rel} : {exc}")
    return out


#: Ce qu'une card dit d'un relevé qui n'est pas prêt.
_WAITING = {'pending': 'contenu en cours de relevé', 'failed': 'contenu illisible'}


def survey_line(rel: str) -> str:
    """La ligne de propriétés d'un fichier que seul un relevé sait décrire (« trip • 28 flux • … »), ou ce
    qu'il en est ; '' quand aucun monde ne relève cette nature."""
    lines = [state.get('line') or _WAITING.get(state['status'], '')
             for state in survey_states(rel).values()]
    return ' • '.join(filter(None, lines))


def schedule_on_arrival(rel: str) -> List[str]:
    """Un fichier ARRIVE sur une card : ses relevés partent, une fois par version du fichier (le récepteur
    commun des fichiers d'une card, `video_compat`, quelle que soit la voie d'arrivée). Rend les clés mises
    en file. Ne lève jamais : un enregistrement ne casse pas pour lui."""
    try:
        from .media_marks import stored_rel
        rel = stored_rel(rel)
        return [s.key for s in surveys_for(rel)
                if _state(s, rel, schedule=False)['status'] in ('none', 'pending')
                and s.derived.schedule(rel)]
    except Exception as exc:
        logger.debug(f"[relevé] non mis en file pour {rel} : {exc}")
        return []


def make_survey(rel: str, key: str) -> bool:
    """Relève et range — idempotent. Rend True si le relevé est prêt. Un échec se marque
    (`survey_states` le dit) ; un relevé inconnu lève `ValueError`."""
    from wama.common.catalog.function_catalog import resolve_impl

    from .derived_json import original, version_of
    from .media_marks import media_rel
    survey: Optional[Survey] = _SURVEYS.get(key)
    if survey is None:
        raise ValueError(f"relevé inconnu : « {key} » ({', '.join(sorted(_SURVEYS)) or 'aucun inscrit'})")
    rel = media_rel(rel)
    if not rel or survey not in surveys_for(rel) or version_of(rel) is None:
        return False
    if _state(survey, rel, schedule=False)['status'] == 'ready':
        return True
    try:
        found = resolve_impl(survey.measure)(original(rel))
        return survey.derived.store(rel, {'version': survey.version, 'data': found} if found else None)
    except Exception as exc:                        # illisible, ou une mesure qui ne s'écrit pas en JSON
        logger.warning(f"[relevé] {key} de {rel} en échec : {exc}")
        return survey.derived.store(rel, None)
