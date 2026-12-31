"""La PHOTO DES TIRAGES — qui le sélecteur commun retient, pour chaque tirage DÉCLARÉ de WAMA.

Demande de Fabien (2026-12-16) : *« il faut bien mesurer les tirages automatiques pour être sûr
qu'on n'introduit pas de régression. Un des principes dans WAMA, ce sont les essais/erreurs : on
tente des ajustements d'indices et on vérifie que les tirages suivent correctement. »* Jusque-là,
`sync_benchmarks --dry-run` disait les NOTES qui changeraient, rien ne disait quels TIRAGES
changeraient (`PROSPECTION_PIPELINE`, « Cartographie des notes — 2026-12-16 » §4.5 et §5 (i)). La
mesure du 2026-11-12 (`WAMA_QUALITE §0`, MARCHE 1 : 1 365 tirages) avait été faite par un script
jetable : cet instrument la rend rejouable.

CE QUI EST PHOTOGRAPHIÉ — les tirages tels que WAMA les fait, par leurs points d'entrée, jamais
par une copie de leur logique :
  • `app` : chaque select de modèle déclaré au schéma d'une app (`options_source='catalog'`, de
    tous ses schémas), et chaque tâche d'un select qui en réunit plusieurs (le groupe
    `auto:<tâche>`) — `auto_model.resolve_model_choice`, comme le lancement et la prévision ;
  • `task` : le modèle d'un process qui tire par sa seule tâche (`model_for_task`), pour chaque
    tâche que le catalogue déclare — le même `resolve_model_choice(spec={'task': …})` ;
  • `assistant` : le tour de l'assistant, une fois par famille d'épreuves que ses domaines
    déclarent (`assistant_engine.resolve_turn_model`) ;
  • `development` : le modèle des rôles de développement (`development_models.development_model`),
    sans curseur (il est fixé) ;
  • `service` (2026-12-20, demande de Fabien : « ajoute le traducteur à la photo des tirages ») : le
    modèle qu'une BRIQUE commune tire pour un compte hors de tout select — le traducteur commun
    (`translator.drawn_translator` : prompts des apps, recherche de la médiathèque, descriptions du
    Describer, outil de l'assistant), sans curseur (aucune card ne porte le sien : 50). Il n'est NI
    `task|translation` (local seul : un tirage par la tâche n'ouvre aucun distant), NI le select de
    l'app Translator (son curseur, son `options_cloud`) — trois tirages de la même tâche.

LA MACHINE EST UNE ENTRÉE DE LA PHOTO, pas un bruit : la VRAM libre, les modèles résidents, la
saturation et les sources en panne changent d'une minute à l'autre et changent le tirage. Deux
photos ne se comparent que sur la même machine : chacune est prise dans des ÉTATS déclarés
(`MACHINE_STATES` : VRAM libre posée, aucun résident, rien de saturé, aucune source en panne ;
depuis le 2026-12-24 la carte aussi — `CARD_TOTAL_GB`, `CARD_CEILING_GB` — et aucun modèle gardé
par l'assistant).
Ce qui reste lu tel quel, et qui peut donc faire bouger un tirage entre deux photos sans qu'aucune
note n'ait changé : le catalogue (installations, comptes), les vitesses apprises
(`eta_estimator.comparable_speeds`) et l'inventaire des backends.

Lecture seule : rien n'est écrit en base ; la photo s'enregistre dans `logs/draw_snapshots/`.

CE QU'ELLE NE VOIT PAS (revérification du 2026-12-16, relecteur à contexte neuf) — à lire avant de
conclure d'une photo :
  • un select `silent` (sa règle PROPRE, dans l'app : voix de l'assistant, avatarizer, describer,
    reader) est tiré ici par la règle COMMUNE — ce n'est pas le modèle que l'app retiendrait ;
  • un affinage qui dépend de l'ÉLÉMENT (voix, besoin, famille d'un mode du Reader) est tiré VIDE ;
  • la photo découpe toute liste de tâches, alors que le lancement ne le fait que pour un groupe
    (`options_auto == 'group'`) : quelques tirages qu'aucun lancement ne fait ;
  • « en erreur » ne compte que ce qui LÈVE : les sélecteurs rattrapent leurs erreurs et rendent un
    repli — un tirage en échec se lit « sans modèle » ou comme un modèle ordinaire.
L'énumération des selects est la SECONDE de WAMA (`unused_models._draw_domains`, qui marque ce qui
dépend de l'élément) : leur réunion est consignée (`PROSPECTION_PIPELINE`, même section, §6).
"""
from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger(__name__)

#: États de la machine où chaque tirage est photographié : la VRAM LIBRE posée (Go). La carte au
#: repos (24 Go, la RTX 4090), à moitié prise, presque pleine — les trois budgets de la mesure du
#: 2026-11-12. Un tirage d'app retranche la marge d'activations (`full_gpu_budget_gb`, 4 Go).
MACHINE_STATES = {'rest': 24.0, 'half': 12.0, 'busy': 6.0}

#: La CARTE posée elle aussi (2026-12-24, question de Fabien sur l'assistant) : son total, et ce
#: qu'elle peut libérer au mieux (`resource_governor.card_ceiling_gb` — la carte moins ce qu'aucune
#: ligne ne nomme : contextes CUDA, bureau), que lisent `fits_alone` et le lot de l'assistant
#: (`development_models.responsive_lot`). Lu tel quel, il faisait entrer ou sortir qwen3.8
#: (20,02 Go) du lot de l'assistant d'une photo à l'autre ; mesuré ce jour-là : 22,03 Go.
CARD_TOTAL_GB = 24.0
CARD_CEILING_GB = 22.0

#: Positions du curseur photographiées : les deux bouts, les trois crans nommés
#: (`model_selector.QUALITY_PRESETS` : 15, 50, 85).
CURSOR_POSITIONS = (0, 15, 50, 85, 100)

#: Dossier des photos enregistrées (`logs/` n'est pas versionné).
SNAPSHOT_DIR = Path('logs') / 'draw_snapshots'


@dataclass(frozen=True)
class Draw:
    """Un tirage déclaré : sa famille, son nom, et l'appel qui le fait —
    `call(user, quality_intent, report) -> clé tirée`."""
    family: str
    name: str
    call: Callable
    uses_cursor: bool = True


def _app_draws() -> list:
    from wama.common.app_registry import APP_CATALOG
    from wama.common.sandbox import declaring_app
    from wama.common.utils.auto_model import AUTO, resolve_model_choice
    from wama.common.utils.param_schema import declared_param_schemas, schema_for_app

    draws = []
    for app_id in sorted(APP_CATALOG):
        if declaring_app(app_id) != app_id:   # une jumelle tire dans la source de son app
            continue
        schemas = (declared_param_schemas(app_id) or {}).get('schemas') or {
            '': schema_for_app(app_id) or []}
        several = len(schemas) > 1
        seen = set()
        for attr, schema in sorted(schemas.items()):
            for field in schema or []:
                if not isinstance(field, dict) or field.get('options_source') != 'catalog':
                    continue
                query = dict(field.get('options_query') or {})
                signature = (field.get('name'), json.dumps(query, sort_keys=True, default=str))
                if signature in seen:
                    continue
                seen.add(signature)
                label = f"{app_id}.{attr}.{field.get('name')}" if several \
                    else f"{app_id}.{field.get('name')}"
                tasks = query.get('task')
                if isinstance(tasks, str):
                    tasks = [t.strip() for t in tasks.split(',') if t.strip()]
                variants = [(label, query)]
                if isinstance(tasks, (list, tuple)) and len(tasks) > 1:
                    # Le groupe « auto:<tâche> » du select : borné à SA tâche.
                    variants += [(f'{label}[{task}]', {**query, 'task': task}) for task in tasks]
                for name, spec in variants:
                    def call(user, intent, report, _app=app_id, _spec=spec,
                             _field=field.get('name')):
                        return resolve_model_choice(AUTO, app_id=_app, spec=_spec, field=_field,
                                                    user=user, quality_intent=intent,
                                                    report=report)
                    draws.append(Draw('app', name, call))
    return draws


def _task_draws() -> list:
    from wama.common.utils.auto_model import AUTO, resolve_model_choice
    from wama.model_manager.models import AIModel

    tasks = {t for t in AIModel.objects.filter(is_available=True)
             .values_list('capabilities__task', flat=True) if isinstance(t, str) and t}
    draws = []
    for task in sorted(tasks):
        def call(user, intent, report, _task=task):
            return resolve_model_choice(AUTO, spec={'task': _task}, fallback='', user=user,
                                        quality_intent=intent, report=report)
        draws.append(Draw('task', task, call))
    return draws


def _assistant_draws() -> list:
    from wama.common.services.assistant_engine import resolve_turn_model
    from wama.common.services.development_models import development_model
    from wama.common.utils.assistant_skills import DOMAINES

    draws, families = [], {}
    for domain in DOMAINES:   # un tirage par FAMILLE d'épreuves : les domaines d'une même famille
        families.setdefault(domain.benchmark_family or '', domain.key)   # tirent pareil

    for family, domain_key in sorted(families.items()):
        def call(user, intent, report, _domain=domain_key):
            provider, model = resolve_turn_model(user, model='auto', domain=_domain,
                                                 quality_intent=intent, report=report)
            return f'{provider}/{model}' if model else ''
        draws.append(Draw('assistant', family or 'general', call))

    def dev_call(user, intent, report):
        return development_model(user, report=report) or ''
    draws.append(Draw('development', 'roles', dev_call, uses_cursor=False))
    return draws


def _service_draws() -> list:
    from wama.common.catalog.measures import TASK_FAMILIES
    from wama.common.utils.translator import TRANSLATION_TASK, drawn_translator
    from wama.model_manager.services.internal_quality import measured_groups

    def translator_call(user, intent, report):
        return drawn_translator(user, report=report)
    draws = [Draw('service', 'translator', translator_call, uses_cursor=False)]
    # Un tirage PAR PAIRE de langues mesurée (2026-12-25, décision de Fabien : « la comparaison
    # devrait se faire par couple de langues ») : celles que deux traducteurs au moins portent —
    # une paire que rien ne départage tire comme le tirage sans paire.
    for pair in measured_groups(TASK_FAMILIES[TRANSLATION_TASK]):
        def pair_call(user, intent, report, _pair=pair):
            return drawn_translator(user, report=report, pair=_pair)
        draws.append(Draw('service', f'translator:{pair}', pair_call, uses_cursor=False))
    return draws


#: Les familles de tirages, dans l'ordre de la photo (`development` naît avec `assistant`).
FAMILIES = ('app', 'task', 'assistant', 'development', 'service')


def all_draws(families=None) -> list:
    """Tous les tirages déclarés de WAMA (cf. docstring du module), bornés à `families`."""
    builders = {'app': _app_draws, 'task': _task_draws, 'assistant': _assistant_draws,
                'service': _service_draws}
    draws = []
    for name, build in builders.items():
        if families and name not in families and not (name == 'assistant'
                                                      and 'development' in families):
            continue
        draws.extend(d for d in build() if not families or d.family in families)
    return draws


@contextmanager
def machine_at(free_vram_gb: float):
    """La machine POSÉE pour la photo : `free_vram_gb` de VRAM libre, aucun modèle résident, rien
    de saturé, aucune source en panne. La VRAM libre et la résidence se lisent par le gouverneur à
    chaque tirage (`model_selector.get_free_vram_gb`, `resource_governor.resident_models`), la
    saturation par `cloud_models.local_is_saturated`, les pannes par `cloud_models.drop_unavailable`
    — c'est là, et seulement là, que l'état est posé.
    La résidence a DEUX lectures (`model_selector.select_model`, `m.is_loaded or m.model_key in
    residents`) : la colonne `AIModel.is_loaded`, qu'Ollama tient (`/api/ps`), est donc remise à
    faux sur chaque ligne lue pendant la photo (`from_db`, par où passe aussi le rechargement d'un
    champ différé) — sans quoi le modèle Ollama chargé à la dernière synchro gagnait sous le curseur
    de déchargement et masquait un changement de note (revérification du 2026-12-16).
    La CARTE aussi (2026-12-24) : son total et ce qu'elle peut libérer (`CARD_TOTAL_GB`,
    `CARD_CEILING_GB`) ; et aucun modèle GARDÉ par l'assistant (`assistant_engine.kept_turn_model`) :
    chaque tirage de la photo est un premier tirage, rien de ce qu'il tire n'est retenu. Et aucun
    modèle LOCAL noté en panne (`source_quota.unavailable_keys`, que lit le lot de l'assistant) :
    les distants l'étaient déjà par `drop_unavailable`.
    ⚠ Des remplacements à l'échelle du PROCESSUS : à n'appeler que d'une commande, jamais d'un
    service qui tire pour de vrai en même temps (gunicorn, Celery)."""
    from unittest import mock

    from wama.common.services import assistant_engine, resource_governor, source_quota
    from wama.model_manager.models import AIModel
    from wama.model_manager.services import cloud_models, model_selector

    read_row = AIModel.from_db

    def row_at_rest(cls, db, field_names, values):
        row = read_row(db, field_names, values)
        row.is_loaded = False
        return row

    with mock.patch.object(model_selector, 'get_free_vram_gb', return_value=free_vram_gb), \
            mock.patch.object(AIModel, 'from_db', classmethod(row_at_rest)), \
            mock.patch.object(resource_governor, 'resident_models', return_value={}), \
            mock.patch.object(resource_governor, 'total_vram_gb', return_value=CARD_TOTAL_GB), \
            mock.patch.object(resource_governor, 'card_ceiling_gb', return_value=CARD_CEILING_GB), \
            mock.patch.object(assistant_engine, 'kept_turn_model', return_value=''), \
            mock.patch.object(assistant_engine, 'keep_turn_model'), \
            mock.patch.object(source_quota, 'unavailable_keys', return_value={}), \
            mock.patch.object(cloud_models, 'local_is_saturated', return_value=False), \
            mock.patch.object(cloud_models, 'drop_unavailable',
                              side_effect=lambda user, keys, personal_sources=None: set(keys)):
        yield


def account_label(user) -> str:
    return getattr(user, 'username', None) or 'system'


def default_accounts() -> list:
    """Le tirage du SYSTÈME (aucun compte : modèles système et publics, rien de distant) et celui
    de chaque administrateur actif (il voit tout le catalogue ; ses distants sont ceux de SON
    profil). D'autres comptes se photographient en les nommant (`take(accounts=…)`)."""
    from django.contrib.auth import get_user_model
    from wama.accounts.permissions import is_admin_tier
    active = get_user_model().objects.filter(is_active=True).select_related('profile').order_by('pk')
    return [None, *(account for account in active if is_admin_tier(account))]


def take(accounts=None, families=None, states=None, cursors=CURSOR_POSITIONS) -> dict:
    """La photo : `{'draws': {étiquette: résultat}, …}`. Étiquette :
    `famille|tirage|compte|état|curseur` ; résultat : le modèle tiré (`chosen`, '' si rien), l'étage
    qui a classé (`stage`), la phrase qui le dit (`basis`) et les modèles CONSIDÉRÉS (`considered` :
    comparés, sans note, écartés comme jumeaux plus coûteux ou sous le seuil de qualité). Ne lève
    jamais : un tirage qui lève est noté `error`."""
    accounts = default_accounts() if accounts is None else list(accounts)
    states = states or list(MACHINE_STATES)
    draws = all_draws(families)
    shots = {}
    for state in states:
        with machine_at(MACHINE_STATES[state]):
            for user in accounts:
                for draw in draws:
                    for cursor in (cursors if draw.uses_cursor else ('-',)):
                        label = '|'.join((draw.family, draw.name, account_label(user), state,
                                          str(cursor)))
                        report: dict = {}
                        try:
                            chosen = draw.call(user, None if cursor == '-' else cursor, report)
                        except Exception as exc:  # noqa: BLE001 — une photo ne s'interrompt pas
                            logger.debug('[draw_snapshot] %s', label, exc_info=True)
                            shots[label] = {'chosen': '', 'error': f'{type(exc).__name__}: {exc}'}
                            continue
                        considered = sorted({*(report.get('compared') or ()),
                                             *(report.get('verdicts') or {}),
                                             *(report.get('set_aside') or ()),
                                             *(report.get('below_floor') or ())})
                        shots[label] = {'chosen': chosen or '', 'stage': report.get('stage', ''),
                                        'basis': report.get('basis', ''),
                                        'considered': considered}
                        if report.get('remote_over_local'):
                            # Le local que le classement retenait, et qui a cédé à un distant admis.
                            shots[label]['remote_over_local'] = report['remote_over_local']
                        if report.get('error'):
                            # Un tirage qui lève SOUS une brique qui retombe sur son repli (le
                            # traducteur commun) : le repli est noté, et l'erreur avec lui.
                            shots[label]['error'] = report['error']
    return {'taken_at': datetime.now().isoformat(timespec='seconds'),
            'states': {s: MACHINE_STATES[s] for s in states},
            'cursors': list(cursors), 'accounts': [account_label(u) for u in accounts],
            'draws': shots}


def compare(before: dict, after: dict) -> dict:
    """Les tirages qui CHANGENT entre deux photos, nommément : `changed` (modèle tiré ou étage),
    `appeared` / `vanished` (un tirage déclaré, un compte ou un état de plus ou de moins), et le
    nombre de tirages communs inchangés."""
    old, new = before.get('draws') or {}, after.get('draws') or {}
    changed = []
    for label in sorted(set(old) & set(new)):
        a, b = old[label], new[label]
        if (a.get('chosen'), a.get('stage'), a.get('error')) != \
                (b.get('chosen'), b.get('stage'), b.get('error')):
            changed.append((label, a, b))
    return {'changed': changed,
            'appeared': sorted(set(new) - set(old)),
            'vanished': sorted(set(old) - set(new)),
            'unchanged': len(set(old) & set(new)) - len(changed)}


def snapshot_path(name: str, root: Optional[Path] = None) -> Path:
    from django.conf import settings
    return Path(root or settings.BASE_DIR) / SNAPSHOT_DIR / f'{name}.json'


def save(snapshot: dict, name: str) -> Path:
    path = snapshot_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=1), encoding='utf-8')
    return path


def load(name: str) -> dict:
    return json.loads(snapshot_path(name).read_text(encoding='utf-8'))
