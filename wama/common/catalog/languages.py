"""Les LANGUES que WAMA sert — mesurées, jamais saisies (2026-12-21, décision de Fabien : « faut-il
ajouter un registre des langues, sinon où suivre ça ? »).

Jusque-là, aucune lecture ne réunissait les langues de WAMA : chaque modèle déclare les siennes au
catalogue (`capabilities['languages']`), chaque app offre les siennes dans ses selects de langue,
et le banc de traduction range ses notes par paire de langues — trois sources, aucun tableau. Ce
module les LIT et rend, par langue :

  • `tasks`    — `{tâche: nombre de modèles disponibles qui déclarent la langue}` ;
  • `settings` — les selects de langue des apps qui l'offrent (`<app>.<réglage>`) ;
  • `translation_measured` — les paires de traduction déjà notées par le banc (chrF sur
    FLORES+, `WAMA_QUALITE §10.13`) qui la touchent ;
  • `to_measure` — vrai quand une app l'offre et qu'aucune paire mesurée ne la touche : ce que
    l'évaluation de la traduction doit couvrir (« une évaluation sur toutes les langues gérées »).

Et `undeclared()` : par tâche, les modèles disponibles dont la langue COMPTE — ils lisent ou
écrivent du texte — et qui ne déclarent AUCUNE langue : le trou que le tableau ne montre pas de
lui-même (mesuré le jour de l'écriture : 431 modèles de génération de texte). Un modèle qui ne
touche pas au texte (détection, segmentation, agrandissement…) n'a pas de langue à déclarer — il
n'y est pas compté (2026-12-21, Fabien : « tous les modèles ne fonctionnent pas forcément avec du
texte et n'ont donc pas besoin de traduction »). Ce qu'il LIT se prend de sa déclaration d'entrées
(`modalities`, `inputs_required`, `inputs_optional`), que celle de sa tâche comble
(`model_manager.models.default_inputs_for`) — la lecture de l'appariement entrée ↔ modèle ; ce
qu'il ÉCRIT, du tag de pipeline de sa tâche (`writes_text`). Jamais une liste de tâches. Lecture
seule ; aucune table.
"""
from __future__ import annotations

from collections import Counter, defaultdict


def _codes(value) -> list:
    """Les LANGUES d'une déclaration (liste, ou texte séparé par des virgules), par leur code de base
    (`model_capabilities.language_base` : `zh-cn` → `zh`, 2026-12-23) — `*` (toutes) est gardé tel
    quel."""
    from wama.common.utils.model_capabilities import language_base
    if isinstance(value, str):
        value = value.split(',')
    return list(dict.fromkeys(language_base(code) for code in value or () if str(code).strip()))


#: Les entrées qui portent du TEXTE : une consigne, un contenu à dire ou à traduire
#: (`model_manager.models.TASK_DEFAULT_INPUTS`) ; la modalité `text` dit le reste.
TEXT_INPUTS = frozenset({'prompt', 'work_text'})


def reads_text(caps: dict, task: str) -> bool:
    """Le modèle LIT-il du texte ? Sa déclaration d'entrées, comblée clé par clé par celle de sa
    tâche (`default_inputs_for`, la règle de `TASK_DEFAULT_INPUTS`)."""
    from wama.model_manager.models import default_inputs_for
    implied = default_inputs_for(task)
    read = {key: (caps or {}).get(key) or implied.get(key) or []
            for key in ('modalities', 'inputs_required', 'inputs_optional')}
    return ('text' in read['modalities']
            or bool(TEXT_INPUTS & set(read['inputs_required']) | TEXT_INPUTS & set(read['inputs_optional'])))


#: Les tags de PIPELINE Hugging Face dont le RÉSULTAT est un texte (en plus de `<x>-to-text`).
TEXT_RESULT_TAGS = frozenset({'automatic-speech-recognition', 'translation', 'text-generation'})


def writes_text(task: str) -> bool:
    """Le RÉSULTAT de la tâche est-il un texte (transcription, OCR, légende, traduction) ? Lu au
    tag de pipeline Hugging Face de la tâche (`model_manager.models.TASK_TO_PLATFORM_TAGS`), la
    déclaration de ce que la tâche fait (revérification du 2026-12-21 : ne compter que la lecture
    sortait la transcription et l'OCR, dont la langue est le cœur)."""
    from wama.model_manager.models import TASK_TO_PLATFORM_TAGS, canonical_task
    value = canonical_task(task)
    tag = next((tags[0] for known, tags in TASK_TO_PLATFORM_TAGS.items()
                if known.value == value), None) or ''
    return tag.endswith('-to-text') or tag in TEXT_RESULT_TAGS


def handles_language(caps: dict, task: str) -> bool:
    """La langue compte-t-elle pour ce modèle ? Il lit du texte, ou il en écrit."""
    return reads_text(caps, task) or writes_text(task)


def _catalog() -> tuple:
    """(`{langue: Counter(tâche)}`, `Counter(tâche)` des modèles dont la langue compte — ils lisent
    ou écrivent du texte — sans langue déclarée) — les modèles DISPONIBLES du catalogue."""
    from wama.model_manager.models import AIModel
    declared, missing = defaultdict(Counter), Counter()
    for caps, model_type in AIModel.objects.filter(is_available=True).values_list(
            'capabilities', 'model_type'):
        caps = caps or {}
        task = str(caps.get('task') or model_type or '?')
        codes = _codes(caps.get('languages') or caps.get('language'))
        if not codes and handles_language(caps, task):
            missing[task] += 1
        for code in set(codes):
            declared[code][task] += 1
    return declared, missing


def _choice_value(choice) -> str:
    if isinstance(choice, (list, tuple)):
        choice = choice[0] if choice else ''
    elif isinstance(choice, dict):
        choice = choice.get('value', '')
    return str(choice or '').strip().lower()


def _settings() -> dict:
    """`{langue: [<app>.<réglage>]}` : les selects de LANGUE des schémas d'app (un réglage dont le
    nom finit par `language`, à choix fixes) — « auto » n'est pas une langue. Rangés par LANGUE de
    base (`model_capabilities.language_base`, 2026-12-23, accord de Fabien) : le `zh-cn` des selects
    et le `zh` des cartes sont la même langue, comme `lang_routing` les compare désormais — ils
    étaient deux fiches, et la seconde passait « à mesurer » quand la première était notée."""
    from wama.common.app_registry import APP_CATALOG
    from wama.common.utils.model_capabilities import language_base
    from wama.common.utils.param_schema import schema_for_app
    out = defaultdict(list)
    for app in APP_CATALOG:
        try:
            params = schema_for_app(app) or []
        except Exception:
            continue
        for param in params:
            name = param.get('name', '') if isinstance(param, dict) else ''
            # `language`, `output_language`, `source_language`… — pas un `language_mode`, dont les
            # choix (« multi », « single », mesuré le jour de l'écriture) ne sont pas des langues.
            if not name.endswith('language') or not param.get('choices'):
                continue
            for code in {language_base(_choice_value(c)) for c in param['choices']} - {'', 'auto'}:
                out[code].append(f'{app}.{name}')
    return {code: sorted(set(where)) for code, where in out.items()}


def measured_pairs() -> dict:
    """`{'<source>-<cible>': nombre de modèles notés}` — les paires que le banc de traduction a
    rangées (`ResultEvaluation`, détail `scores` par paire)."""
    from wama.common.models import ResultEvaluation
    from wama.model_manager.services.bench import TRANSLATION_METRIC, TRANSLATION_OBJECT
    out = Counter()
    for detail in ResultEvaluation.objects.filter(
            object_type=TRANSLATION_OBJECT, metric=TRANSLATION_METRIC).values_list('detail', flat=True):
        for pair in ((detail or {}).get('scores') or {}):
            out[pair] += 1
    return dict(out)


def undeclared() -> dict:
    """`{tâche: nombre de modèles disponibles qui lisent du texte et ne déclarent aucune langue}`."""
    return dict(_catalog()[1].most_common())


def entries() -> dict:
    """Une fiche par LANGUE — celles que le catalogue, les selects des apps ou le banc nomment."""
    declared, _missing = _catalog()
    settings = _settings()
    pairs = measured_pairs()
    out = {}
    for code in sorted(set(declared) | set(settings) | {lang for p in pairs for lang in p.split('-')}):
        touching = sorted(p for p in pairs if code in p.split('-'))
        offered = settings.get(code, [])
        out[code] = {'tasks': dict(declared.get(code, Counter()).most_common()),
                     'models': sum(declared.get(code, Counter()).values()),
                     'settings': offered,
                     'translation_measured': touching,
                     'to_measure': bool(offered) and not touching}
    return out
