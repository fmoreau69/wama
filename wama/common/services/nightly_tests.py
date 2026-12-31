"""
Charpente des tests fonctionnels nocturnes de WAMA.
============================================================================

Idée (Fabien) : plutôt que des bêta-testeurs, automatiser le debug fonctionnel via
des SCÉNARIOS déclaratifs joués la nuit, sérialisés (un seul à la fois) pour ne pas
superposer des tâches gourmandes en VRAM, avec déchargement entre chaque.

Principes (cf. AGENTS.md §Philosophie) :
- **Déclaratif & métadonnée-driven** : un scénario = des métadonnées + un callable `run`.
  Les apps enregistrent leurs scénarios ; le runner est générique.
- **Sérialisé + VRAM-aware** : un scénario à la fois, téardown VRAM avant ET après.
- **Étapes** : `stage` cible = 'wired' (chaîne importable) | 'model_loaded' (backend chargé,
  test rapide) | 'output' (chaîne complète jusqu'au résultat). Le mode partiel ('wired'/
  'model_loaded') permet un smoke test rapide et peu coûteux.
- **Garde-fous** : tourne sous un UTILISATEUR DE TEST dédié (jamais le compte réel id=1) ;
  les sorties de test se nettoient par IDs précis (cf. règle « pas de tests destructifs »).

⚠️ CHARPENTE : le cadre (registre, runner, téardown, rapport, user de test) est réel et
exécutable ; les scénarios fournis ici sont des SMOKE TESTS 'wired' (imports). À compléter
par app avec de vrais scénarios 'model_loaded'/'output' (pilotés via tool_api / tasks).

Lancement : `python manage.py run_nightly_tests [--app X] [--dry-run]`.
Planification nocturne : via Celery beat (non activé ici — charpente à valider d'abord).
"""
from __future__ import annotations

import importlib
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, List, Optional

from django.conf import settings

from wama.common.file_cache import FileCache

logger = logging.getLogger(__name__)
_functional_grid_cache = FileCache()

TEST_USERNAME = "wama_nightly_test"
TEST_DEV_USERNAME = "wama_nightly_dev"   # surfaces dev-gated (jumelles) — cf. get_test_dev_user

# Étapes cibles d'un scénario, du plus léger au plus complet.
# `ui` est à part : ~2 s par app, aucun GPU — à ne pas noyer dans la série lourde à teardown
# VRAM (`python manage.py run_nightly_tests --stage ui` doit rester quasi instantané).
# `consistency` est à part aussi : contrôles DÉCLARATIFS (docs↔code, corpus de manifestes,
# faits générés, redondances) — CPU pur, aucun média. Le runner nocturne est le SEUL
# ordonnanceur de ces contrôles : ne pas leur créer de cron concurrent (§16.9).
# `suite` (2026-09-19) : la SUITE DJANGO elle-meme, un scenario par label d'app. CPU pur, mais
# LONG (~500 s pour `wama.common`) — d'ou un stage a part : `--stage ui` doit rester instantane,
# et `--stage suite` se lance quand on a le temps. Demande de Fabien : « c'est le resultat des
# tests qui importe » — il n'etait visible que dans un terminal (cf. `common/nightly_suite.py`).
STAGES = ("wired", "ui", "consistency", "suite", "model_loaded", "output")

# CADENCE d'un scénario (2026-10-13, demande de Fabien : « distinguer les tests qui doivent tourner
# chaque nuit et qui sont courts, des tests qui peuvent tourner moins souvent, de façon
# hebdomadaire, la nuit le week-end »). Mesuré sur la campagne complète du 13/10 (6 h 13) : les
# gestes des apps réelles et du substrat font 116 min ; le reste — suites Django (112 min), gestes
# des jumelles (96 min), traitements GPU réels (38 min), chargements de modèles (1 min) — tourne le
# week-end. Une campagne complète dépassait aussi le délai de redélivrance de Redis (6 h).
CADENCES = ("daily", "weekly")


class SkipScenario(Exception):
    """Levée par un `run` quand une dépendance est absente (modèle/lib non installé) :
    le scénario est SKIPPÉ (ni succès ni échec) — il ne pollue pas les compteurs d'échec."""


@dataclass
class Scenario:
    """Un test fonctionnel déclaratif. `run(ctx) -> (ok: bool, detail: str)` ; peut lever."""
    id: str
    app: str
    description: str
    stage: str                       # cible attendue : voir STAGES
    run: Callable                    # callable(ctx: dict) -> (bool, str)
    timeout_s: int = 300
    vram_gb: float = 0.0             # info de planification (sérialisation déjà garantie)
    enabled: bool = True
    #: `daily` | `weekly` ; `None` = DÉRIVÉE par `scenario_cadence` — ne la déclarer que pour
    #: s'écarter de la règle, avec la raison.
    cadence: Optional[str] = None
    #: `critical` | `high` | `normal` | `low` ; `None` = DÉRIVÉE par
    #: `nightly_plan.scenario_criticality` (2026-12-15, `WAMA_VERIFICATION §12.4`) — même règle :
    #: ne la déclarer que pour s'écarter, avec la raison.
    criticality: Optional[str] = None
    #: Joué APRÈS tous les autres (`NightPlan.ordered`) : il met en file un travail qui tient le worker
    #: GPU jusqu'à l'échéance de la campagne (le rattrapage des mesures et son banc du code, C8 —
    #: revérification du 2026-12-21) ; joué au milieu, il ferait attendre les gestes suivants.
    last: bool = False
    #: Le TRAVAIL que le scénario met en file, dit par celui qui le porte — un appelable sans
    #: argument qui rend des `nightly_plan.Work` : chacun sa durée MESURÉE, la nuit depuis laquelle
    #: il est dû, et s'il se reprend d'une nuit à l'autre. Le planificateur les place comme des tests
    #: (`nightly_plan.plan_nights` : même urgence, l'intervalle de la criticité du scénario, puis le
    #: temps qui reste) ; la campagne laisse leur temps libre aux scénarios joués avant et passe au
    #: scénario ceux qui ont été placés (`run_all(reserves=, work=)`, `ctx['work']`).
    #: 2026-12-22, Fabien : « la plage de temps des tests d'évaluation doit être gérée
    #: automatiquement par le gestionnaire/superviseur de l'ensemble des tests ». Remplace la part
    #: FIXE de plage (`reserved_minutes`, 20 min) posée le matin même : la nuit du 22, le rattrapage
    #: des mesures avait été reporté, plage de 50 min pleine.
    queued_work: Optional[Callable] = None


@dataclass
class ScenarioResult:
    scenario_id: str
    app: str
    ok: bool
    stage_target: str
    stage_reached: str               # ok→stage cible ; sinon 'skipped'/'failed'/'error'
    duration_s: float
    detail: str = ""
    error: Optional[str] = None
    skipped: bool = False            # dépendance absente → ni passed ni failed
    #: Secondes au-delà du délai DÉCLARÉ (`Scenario.timeout_s`), 0 dans le délai. Un dépassement
    #: se SIGNALE, il n'arrête rien (décision de Fabien, 2026-11-28) : le verdict reste celui du
    #: scénario, et le rapport dit qu'il a coûté plus que prévu.
    over_time_s: float = 0.0
    timeout_s: int = 0


# Registre global, REMPLI AU PREMIER USAGE (2026-10-20). Une app ne s'enregistre plus en
# exécutant ses `register(...)` dans son `ready()` : elle y DÉCLARE son enregistreur
# (`add_registrar`), et le premier lecteur du registre les joue tous. Mesuré ce jour-là sous WSL :
# un `django.setup()` prenait 58-63 s, parce que l'enregistrement des scénarios d'interface
# résout l'index de chaque app (`reverse`) — donc charge TOUTE la configuration d'URL, les vues,
# les tâches et les backends des apps (torch, ultralytics, cv2) —, et que celui du Studio importe
# `generic_runner`, qui dérive à l'import les ports de chaque app (7,5 s). Gunicorn, chaque worker,
# chaque commande et chaque série de tests payaient ce prix pour un registre que seuls le runner
# nocturne et la grille fonctionnelle lisent.
_REGISTRARS: List[Callable] = []
_loading = False


class _Registry(list):
    """La liste des scénarios, complétée par les enregistreurs à sa première LECTURE (itération,
    taille, indice, appartenance) : ses lecteurs — le runner, la grille, les tests — la lisent
    comme avant. Une liste ordinaire posée à sa place (un test qui isole son registre) ne charge
    rien."""

    def _ensure(self):
        load_scenarios()

    def __iter__(self):
        self._ensure()
        return super().__iter__()

    def __len__(self):
        self._ensure()
        return super().__len__()

    def __getitem__(self, index):
        self._ensure()
        return super().__getitem__(index)

    def __contains__(self, item):
        self._ensure()
        return super().__contains__(item)


REGISTRY: List[Scenario] = _Registry()


def register(**kwargs) -> Scenario:
    """Enregistre un scénario. Doublon d'id → remplace (réimport sûr). Écrit le registre SUR
    PLACE et sans le lire par ses méthodes, pour ne pas déclencher son chargement."""
    sc = Scenario(**kwargs)
    if sc.cadence is not None and sc.cadence not in CADENCES:
        raise ValueError(f"{sc.id} : cadence inconnue {sc.cadence!r} (attendu : {CADENCES})")
    from wama.common.services.nightly_plan import CRITICALITIES
    if sc.criticality is not None and sc.criticality not in CRITICALITIES:
        raise ValueError(f"{sc.id} : criticité inconnue {sc.criticality!r} "
                         f"(attendu : {CRITICALITIES})")
    kept = [s for s in list.__iter__(REGISTRY) if s.id != sc.id]
    list.__setitem__(REGISTRY, slice(None), kept + [sc])
    return sc


def add_registrar(registrar) -> None:
    """Déclare un ENREGISTREUR de scénarios — une fonction sans argument qui appelle `register`,
    ou son chemin `'module:fonction'`, importé seulement au chargement (ce qu'une app déclare dans
    son `ready()` : rien n'y est importé). Joué au premier usage du registre ; déclaré après le
    chargement, il est joué tout de suite."""
    if registrar in _REGISTRARS:
        return
    _REGISTRARS.append(registrar)
    if _loading is None:
        _run_registrar(registrar)


def _run_registrar(registrar) -> None:
    # Un enregistreur qui échoue — à l'import ou à l'appel — ne prive pas les autres de leurs
    # scénarios : la tolérance que chaque `ready()` portait autour de son appel (`try/except:
    # pass`), dite ici au journal ET au registre (`_registrar_failed`).
    name = registrar if isinstance(registrar, str) else getattr(registrar, '__qualname__', repr(registrar))
    try:
        if isinstance(registrar, str):
            module, _, function = registrar.partition(':')
            registrar = getattr(importlib.import_module(module), function)
        registrar()
    except Exception as error:
        _registrar_failed(name, error)


#: L'identifiant du scénario qui dit qu'un enregistreur a échoué : `common.registrar_failed.<son nom>`.
REGISTRAR_FAILED = 'common.registrar_failed.'


def _registrar_failed(name: str, error: Exception) -> None:
    """Des scénarios jamais inscrits ne sont pas rouges : ils MANQUENT, et rien ne le dit (2026-12-31 — une clé absente
    d'une déclaration de page retirait de la nuit 292 scénarios sur 1 188, au journal de mise au point seulement). L'échec
    prend donc leur place : un scénario ROUGE, au rapport et à la grille comme les autres."""
    logger.warning('[nightly] enregistreur %s en échec', name, exc_info=True)
    said = f"l'enregistreur {name} a échoué, ses scénarios manquent — {type(error).__name__} : {error}"
    register(id=REGISTRAR_FAILED + name.split(':')[-1], app='common', stage='wired',
             description="Des scénarios nocturnes n'ont pas pu être inscrits", run=lambda ctx: (False, said),
             timeout_s=10, vram_gb=0.0, criticality='critical')


def load_scenarios() -> None:
    """Joue une fois les enregistreurs déclarés. `_loading` : False avant, True pendant (un
    enregistreur qui relit le registre ne relance pas le chargement), None après."""
    global _loading
    if _loading is not False:
        return
    _loading = True
    try:
        i = 0
        while i < len(_REGISTRARS):      # un enregistreur déclaré PENDANT le chargement en est
            _run_registrar(_REGISTRARS[i])
            i += 1
    finally:
        _loading = None


def _sandbox_apps() -> set:
    from wama.common.app_registry import APP_CATALOG
    return {k for k, v in APP_CATALOG.items() if (v or {}).get('sandbox')}


def scenario_cadence(sc: Scenario, sandbox_apps=None) -> str:
    """`daily` ou `weekly`. La DÉCLARATION prime ; sinon la règle, tirée de ce que le scénario
    déclare déjà — rien n'est à recopier sur ses 600 entrées :

      * une suite Django (`suite`) : la plus longue famille (≈ 4 min par app) ;
      * un scénario qui déclare de la VRAM (traitements réels, chargements de modèles) ;
      * un scénario d'une JUMELLE de bac à sable : il mesure le GÉNÉRATEUR, pas une app servie
        (`WAMA_VERIFICATION §1bis`), et l'écart ne bouge qu'avec un chantier de convergence ;
    sont hebdomadaires. Tout le reste — gestes des apps réelles, du substrat, droits — est
    quotidien : court, et c'est ce qui casse quand on touche au code de la journée.
    """
    if sc.cadence:
        return sc.cadence
    if sc.stage == 'suite' or (sc.vram_gb or 0.0) > 0:
        return 'weekly'
    twins = _sandbox_apps() if sandbox_apps is None else sandbox_apps
    return 'weekly' if sc.app in twins else 'daily'


def select_scenarios(app=None, stage=None, cadence=None, scenarios=None) -> List[Scenario]:
    """Les scénarios ACTIFS d'une campagne lancée à la main (commande, tâche avec `app`/`stage`/
    `cadence`). Depuis le 2026-12-15 la campagne PLANIFIÉE ne passe plus par ici : elle joue le plan
    de la nuit (`nightly_plan.run_planned_night`), et les cadences ci-dessous ne valent plus que pour
    un lancement à la main.

    `cadence='weekly'` ne prend QUE les hebdomadaires : la nuit du week-end ne rejoue pas les
    quotidiens (ils ont leur propre entrée), sans quoi la campagne repasserait au-dessus des 6 h
    du délai de redélivrance. Les chargements de modèles (`model_loaded`) passent EN TÊTE : ils
    chargent dans le processus de la campagne, avant que ses traitements occupent la carte.
    Une campagne À CADENCE laisse la cohérence (`consistency`) à son entrée propre, chaque nuit à
    04:15 : la campagne complète la rejouait un quart d'heure plus tard (rapport du 13/10).
    """
    if cadence is not None and cadence not in CADENCES:
        raise ValueError(f"cadence inconnue {cadence!r} (attendu : {CADENCES})")
    pool = REGISTRY if scenarios is None else scenarios
    twins = _sandbox_apps() if cadence else set()
    chosen = [s for s in pool
              if s.enabled
              and (not app or s.app == app)
              and (not stage or s.stage == stage)
              and not (cadence and not stage and s.stage == 'consistency')
              and (not cadence or scenario_cadence(s, twins) == cadence)]
    return sorted(chosen, key=lambda s: s.stage != 'model_loaded')


# ── Garde-fous & utilitaires ────────────────────────────────────────────────

def get_test_user():
    """Utilisateur de test DÉDIÉ (jamais le compte réel). Créé si absent.

    Rôles métier accordés (décision Fabien 2026-08-18 — travail de lecture/vérification/
    confrontation) : `communication` + `recherche` ouvrent toutes les apps à triade au
    gating (§F7), SANS tier développeur (pas de bypass : model_manager et jumelles bac à
    sable restent fermés — les outils de catalogue utiles sont transverses). Accordé ICI,
    déclarativement, pour être reproductible sur toute base (jamais un coup de base à la main).
    """
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Group
    User = get_user_model()
    user, _ = User.objects.get_or_create(
        username=TEST_USERNAME,
        defaults={"email": "nightly-test@wama.local", "is_active": True, "is_staff": False},
    )
    from wama.accounts.permissions import GROUP_PREFIX
    for role in ("communication", "recherche"):
        group, _ = Group.objects.get_or_create(name=f"{GROUP_PREFIX}{role}")
        user.groups.add(group)                 # idempotent
    _set_test_model_level(user)
    return user


#: Le niveau minimal du modèle que tire l'assistant pour le compte de test (seuil
#: `assistant_rank_floor`, rang sur 100). Demande de Fabien, 2026-12-14 : « pour les tests, régler
#: un seuil de qualité pour avoir un meilleur modèle ». Mesuré ce jour-là : 50 garde gemma-4-31b
#: (78,7) et qwen3.8 (75,2), chez ILaaS ou en local, et écarte llama-3.1-8b (15,8), gemma4:12b et
#: gemma4:e4b (3,9) — ces deux-là échouaient aux appels d'outils (`expected 'call:' prefix`).
TEST_ASSISTANT_RANK_FLOOR = 50


def _set_test_model_level(user):
    """Le compte de test tire un modèle qui sait se servir des outils (Fabien, 2026-12-14).

    1. Il ouvre les distants que l'INSTANCE lui prête — la clé ILaaS d'application, sans clé
       personnelle : « cloud autorisé », plafond SOUVERAIN (ni OpenRouter ni un hébergeur
       commercial, que la même clé d'instance ou une autre pourrait ouvrir).
    2. Son seuil `assistant_rank_floor` (page « Seuils et limites ») vaut
       `TEST_ASSISTANT_RANK_FLOOR` s'il n'en a aucun : posé UNE fois, une valeur changée à la page
       est gardée ; 0 l'y lève (« sans seuil »), une case vidée le fait reposer ici."""
    from wama.accounts.limits import ASSISTANT_RANK_FLOOR
    from wama.accounts.models import UsageLimit, UserProfile
    try:
        profile = user.profile                 # celui que porte déjà le compte rendu à l'appelant
    except UserProfile.DoesNotExist:
        profile = UserProfile.objects.create(user=user)
    wanted = {'cloud_policy': 'cloud_allowed', 'cloud_hosting_max': 'sovereign'}
    if any(getattr(profile, name) != value for name, value in wanted.items()):
        for name, value in wanted.items():
            setattr(profile, name, value)
        profile.save(update_fields=list(wanted))
    UsageLimit.objects.get_or_create(subject_type='user', subject_id=user.pk,
                                     key=ASSISTANT_RANK_FLOOR,
                                     defaults={'value': TEST_ASSISTANT_RANK_FLOOR})


def get_test_dev_user():
    """Compte de test DÉVELOPPEUR, dédié aux surfaces dev-gated (jumelles de bac à sable).

    ⚠ SÉPARÉ de `get_test_user` À DESSEIN : le compte nocturne standard est SANS tier
    développeur par décision (2026-08-18, docstring ci-dessus) et la matrice de droits
    (`rights_matrix`, 68 couples) mesure SES droits — l'élargir fausserait la matrice.
    Les scénarios des jumelles (`converter_01.*` — gate déclaré `sandbox.py` : rôle
    `ingenierie` + tier `developpeur`) utilisent CE compte-ci. Mesuré le 2026-08-30 :
    sans lui, les 11 scénarios de la jumelle skippent (« Accès non autorisé ») et rien
    de la surface générée n'est éprouvé mécaniquement.
    Créé déclarativement (reproductible sur toute base, jamais un coup de base à la main).
    """
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Group
    User = get_user_model()
    user, _ = User.objects.get_or_create(
        username=TEST_DEV_USERNAME,
        defaults={"email": "nightly-dev@wama.local", "is_active": True, "is_staff": False},
    )
    from wama.accounts.permissions import GROUP_PREFIX
    group, _ = Group.objects.get_or_create(name=f"{GROUP_PREFIX}ingenierie")
    user.groups.add(group)                     # idempotent
    from wama.accounts.permissions import set_account_tier
    set_account_tier(user, 'developpeur')      # le seul écrivain du niveau (2026-10-21)
    # Depuis le 2026-11-02 un développeur ne voit que SES apps du bac à sable et celles qu'on lui
    # OUVRE (`accounts.app_access`) : ce compte reçoit, déclarativement comme ses rôles, l'accès
    # d'USAGE à chacune — sinon le filet ne mesure plus aucune jumelle. Une ligne `AccessGrant`
    # sans auteur (`granted_by` vide) : le système l'accorde, aucune personne.
    from django.utils import timezone
    from wama.accounts.app_access import KIND_APP, sandbox_owners
    from wama.accounts.models import AccessGrant
    mine = dict(subject_type=AccessGrant.SUBJECT_USER, subject_id=user.pk, kind=KIND_APP)
    opened = set(AccessGrant.in_force().filter(**mine).values_list('element_id', flat=True))
    for label in set(sandbox_owners()) - opened:
        AccessGrant.objects.create(**mine, element_id=label, state=AccessGrant.STATE_GRANTED,
                                   answered_at=timezone.now(),
                                   reason='compte de test nocturne (accordé par le système)')
    return user


# Un fichier témoin se RECONNAÎT à son nom : `wama_temoin_*` depuis le 28/08 (`_fichier_temoin`),
# `tmp` + 8 caractères pour tout ce que `tempfile` a produit AVANT ce nommage — c'est la forme
# exacte de `NamedTemporaryFile`, pas un `tmp` au sens large : un fichier que quelqu'un aurait
# nommé `tmp_export.csv` n'est pas à nous et ne doit pas disparaître.
_MOTIF_TEMOIN = re.compile(r'^(wama_temoin_|tmp[A-Za-z0-9_]{8})')
# Les comptes de test connus (même liste que `_test_session_key` dans ui_smoke). Tous portent le
# préfixe `wama_` (`accounts.permissions.TEST_ACCOUNT_PREFIX`, renommage du 2026-10-01 :
# `ui_smoke_v3` et `pw_smoke` l'ont reçu) — garde `accounts/tests/tests_account_kinds`. ⚠ Cette liste
# est l'EXCLUSION des statistiques apprises : `wama_evaluation` est un compte de test au sens de
# la page des utilisateurs mais n'y figure PAS (il nourrit l'ETA, décision de Fabien du 30/09).
TEST_USERNAMES = (TEST_USERNAME, TEST_DEV_USERNAME, 'wama_ui_smoke_v3', 'wama_pw_smoke',
                  'wama_rights_commun', 'wama_rights_communication', 'wama_rights_recherche',
                  'wama_rights_developpeur')


def is_test_account(user) -> bool:
    """Un compte de TEST déclaré (`TEST_USERNAMES`) : ce qu'il exécute ne MESURE pas la machine.

    Mesuré le 2026-09-29 : les images témoins des scénarios nocturnes (1×1 ou 8×8 px) avaient
    appris à l'ETA 828 338 s par mégapixel pour l'anonymizer et 672 705 pour l'enhancer — une
    photo réelle était annoncée à des jours, et la progression simulée s'y calait.
    """
    return getattr(user, 'username', None) in TEST_USERNAMES


def tester_ids() -> set:
    """Les clés des comptes de TEST déclarés (`TEST_USERNAMES`) — la borne de tout nettoyage automatique :
    les fichiers témoins (`sweep_test_witnesses`) et ce qu'un scénario navigateur compte et efface
    (`ui_smoke._born_since`, `_purge_created`)."""
    from django.contrib.auth import get_user_model
    return set(get_user_model().objects.filter(username__in=TEST_USERNAMES).values_list('pk', flat=True))


def sweep_test_witnesses() -> int:
    """Efface les FICHIERS témoins restés dans les dossiers média des comptes de TEST.

    ⚠ Les scénarios ont un filet ORM (la garde de montage retire ce qu'ils ont créé, en
    différence d'ids), et il est bon. Mais un filet ORM ne voit que ce qui a une LIGNE : un
    fichier que l'app a copié dans `media/<app>/<uid>/input/` sans qu'un élément survive — import
    refusé, scénario interrompu, `delete()` d'une vue qui ne débranche pas le FileField — ne lui
    apparaît jamais. Mesuré le 2026-08-28 : **146 témoins** accumulés sur 7 apps, tous sous le
    compte de test, invisibles de toute mesure. D'où ce second filet, qui travaille sur le
    DISQUE et non sur la base.

    Quatre bornes, cumulatives — c'est ce qui rend un balayage automatique acceptable :
      1. uniquement les dossiers média des comptes de TEST (`TEST_USERNAMES`) ;
      2. uniquement des fichiers dont le NOM est celui d'un témoin (`_MOTIF_TEMOIN`) ;
      3. jamais de dossier supprimé, et la récursion ne sort JAMAIS de `media/<app>/<uid>/` ;
      4. jamais un fichier qu'une LIGNE porte encore (2026-12-25) : le balayage laissait des cards
         pointant sur rien, et pouvait retirer le témoin d'un scénario joué au même moment par une
         autre session. Le fichier part avec sa ligne ; celles qui restent, `witness_leftovers` les dit.
    Un fichier du compte réel de Fabien ne peut donc pas être atteint, même par accident.

    ⚠ La récursion n'est pas du zèle : une profondeur FIXE (`*/<uid>/*/*`) laissait 16 témoins
    sur place — l'enhancer range les siens dans `input/media/`, un niveau plus bas. Supposer
    l'arborescence des apps identique, c'est laisser le balayage mentir sur ce qu'il balaie.
    """
    from pathlib import Path
    from django.conf import settings
    from wama.common.utils.file_references import referenced_paths

    ids = sorted(tester_ids())
    racine = Path(settings.MEDIA_ROOT)
    carried = referenced_paths(excluded=())
    n = 0
    for uid in ids:
        for dossier in racine.glob(f'*/{uid}'):
            if not dossier.is_dir():
                continue
            for chemin in dossier.rglob('*'):
                if not (chemin.is_file() and _MOTIF_TEMOIN.match(chemin.name)):
                    continue
                if chemin.relative_to(racine).as_posix() in carried:
                    continue
                try:
                    chemin.unlink()
                    n += 1
                except OSError as exc:                       # pragma: no cover
                    logger.debug("[nightly] témoin non effacé %s (%s)", chemin, exc)
    # 4. Le dossier TEMPORAIRE du système, où `_fichier_temoin` FABRIQUE ses témoins avant de
    #    les déposer : un scénario interrompu entre les deux les y laisse (mesuré 13/09 : 3 dans
    #    `/tmp`, datés des 01-02/09). Même borne de NOM — et uniquement notre préfixe explicite,
    #    jamais la forme `tmpXXXXXXXX` que d'autres programmes produisent aussi. Un témoin récent
    #    peut être celui d'un scénario EN COURS dans une autre session : il attend `LEFTOVER_MIN_AGE`.
    import tempfile
    import time
    oldest_in_use = time.time() - LEFTOVER_MIN_AGE.total_seconds()
    for chemin in Path(tempfile.gettempdir()).glob('wama_temoin_*'):
        try:
            if chemin.is_file() and chemin.stat().st_mtime < oldest_in_use:
                chemin.unlink()
                n += 1
        except OSError as exc:                               # pragma: no cover
            logger.debug("[nightly] témoin temporaire non effacé %s (%s)", chemin, exc)
    return n


#: En deçà, une ligne d'un compte de test peut être celle d'un scénario EN COURS (une autre session en
#: joue de jour) : elle n'est pas encore un reste.
LEFTOVER_MIN_AGE = timedelta(hours=24)


def _held_files(row) -> list:
    """TOUS les fichiers d'une ligne, chemins relatifs à `MEDIA_ROOT` : ses champs et ses listes
    (`card_files`), et ceux de ses ports sans colonne, dans la table commune des entrées."""
    from wama.common.utils.file_references import card_files
    from wama.common.utils.port_fields import input_rows
    return [rel for _field, rel in card_files(row)] + [r.file.name for r in input_rows(row) if r.file]


def _only_witness_files(files) -> bool:
    return all(rel.replace('\\', '/').rsplit('/', 1)[-1].startswith('wama_temoin_') for rel in files)


def _is_proven_witness(row, lots) -> bool:
    """La ligne `row` d'un compte de test est-elle un TÉMOIN — toutes les preuves réunies ? `lots` : les
    modèles de lot. Au moindre doute, non : la ligne reste, et une personne juge.

      1. elle porte au moins un fichier, et CHACUN est nommé `wama_temoin_…` ;
      2. ni elle ni son lot ne sont partagés, et elle n'est pas un lot ;
      3. ce que son effacement emporterait en CASCADE est à elle : aucun fichier d'un autre nom, aucune
         ligne d'un autre compte ;
      4. aucune ligne qui RESTERAIT ne la désigne (une card dérivée perdrait son origine)."""
    from django.contrib.admin.utils import NestedObjects
    from wama.common.models import owner_id_of
    from wama.common.services.sharing import is_shared
    from wama.common.utils.batch_common import batch_of
    files = _held_files(row)
    if not files or not _only_witness_files(files) or type(row) in lots or is_shared(row):
        return False
    lot = batch_of(row)
    if lot is not None and is_shared(lot):
        return False
    taken = NestedObjects(using=row._state.db or 'default')
    taken.collect([row])
    if taken.protected or any(True for groups in taken.field_updates.values()
                              for rows in groups for _row in rows):
        return False
    return all(owner_id_of(other) in (None, owner_id_of(row)) and _only_witness_files(_held_files(other))
               for others in taken.model_objs.values() for other in others)


def remove_proven_witnesses() -> list:
    """Efface les lignes que des scénarios INTERROMPUS ont laissées, quand TOUTES les preuves sont réunies
    (`_is_proven_witness`) — accord de Fabien, 2026-12-25 : « Ok pour l'effacement des témoins prouvés ».
    Ce que `witness_leftovers` range en `to_judge` n'est jamais touché.

    Chaque ligne est RELUE et rejugée au moment de partir (elle a pu être partagée, reprise, retirée), et
    part par la purge commune (`retention.purge_element` : jamais un fichier qu'elle ne fait que désigner,
    ni qu'une autre ligne porte) ; son lot, vide, la suit (`batch_sync`). Rend ce qui est parti, dans la
    forme du relevé : la trace, au rapport de la campagne."""
    from django.apps import apps as django_apps
    from wama.common.models import owner_id_of
    from wama.common.services.retention import purge_element
    from wama.common.utils.batch_common import batch_model_for
    from wama.common.utils.file_references import file_field_models
    ids, removed = tester_ids(), []
    lots = {batch_model_for(model) for model, _fields in file_field_models()}
    for entry in witness_leftovers()['witnesses']:
        try:
            row = django_apps.get_model(entry['model']).objects.filter(pk=entry['pk']).first()
            if row is None or owner_id_of(row) not in ids or not _is_proven_witness(row, lots):
                continue
            purge_element(row)
            removed.append(entry)
        except Exception as exc:
            logger.warning("[nightly] témoin %s #%s non effacé (%s)", entry['model'], entry['pk'], exc)
    return removed


def witness_leftovers(now=None) -> dict:
    """Ce que des scénarios INTERROMPUS ont laissé en base — un RELEVÉ, qui n'efface rien (2026-12-25,
    question de Fabien : « surtout ne pas prendre de risque de supprimer des médias involontairement ») ;
    `remove_proven_witnesses` n'efface que ses `witnesses`.

    Un scénario retire à sa fin ce qu'il a créé (`ui_smoke._garde_de_montage`, dans un `finally`) ; un
    processus TUÉ ne passe pas par là. Le balayage de fin de campagne ne voyait que les fichiers.

    `{'witnesses': [...], 'to_judge': [...]}`, pour les lignes à fichiers des comptes de test déclarés,
    plus vieilles que `LEFTOVER_MIN_AGE`. Est un TÉMOIN celle qui réunit TOUTES les preuves
    (`_is_proven_witness`). Tout le reste est `to_judge` (un lot resté VIDE compris) : appartenir au compte de test ne prouve rien — une copie de travail du
    Cam Analyzer et des copies de vrais médias y vivent (mesuré le 2026-12-25)."""
    from django.utils import timezone as dj_timezone
    from wama.common.models import owner_field_of
    from wama.common.utils.batch_common import batch_model_for
    from wama.common.utils.file_references import EXCLUDED_MODELS, file_field_models

    limit = (now or dj_timezone.now()) - LEFTOVER_MIN_AGE
    ids, found = tester_ids(), {'witnesses': [], 'to_judge': []}
    models = [model for model, _fields in file_field_models()]
    lots = {batch_model_for(model) for model in models}
    for model in models:
        names = {f.name: f for f in model._meta.concrete_fields}
        owner = owner_field_of(model)
        born = next((n for n, f in names.items() if getattr(f, 'auto_now_add', False)), '')
        if model._meta.label in EXCLUDED_MODELS or owner not in names or not born:
            continue
        try:
            rows = list(model.objects.filter(**{f'{owner}__in': ids, f'{born}__lt': limit}).order_by('pk'))
            for row in rows:
                if model in lots and row.items.exists():
                    continue                    # un lot part avec sa dernière card : elles le disent
                found['witnesses' if _is_proven_witness(row, lots) else 'to_judge'].append({
                    'model': model._meta.label, 'pk': str(row.pk),
                    'born': getattr(row, born).isoformat(), 'files': _held_files(row)})
        except Exception as exc:                # la table d'une jumelle peut manquer : elle se dit
            logger.warning("[nightly] restes de %s illisibles (%s)", model._meta.label, exc)
    return found


def free_vram() -> None:
    """Téardown VRAM best-effort entre scénarios (réutilise le cleaner du model_manager)."""
    try:
        from wama.model_manager.services.memory_cleaner import get_memory_cleaner
        get_memory_cleaner().aggressive_cleanup()
        return
    except Exception as exc:  # pragma: no cover
        logger.debug("cleaner indisponible (%s), fallback gc/torch", exc)
    try:
        import gc
        gc.collect()
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


# ── Runner sérialisé ────────────────────────────────────────────────────────

#: Le DOMAINE de la page que mesure le scénario en cours (`<app>.<domaine>.<geste>`, pages d'une app
#: à plusieurs domaines — `ui_smoke.discoverable_pages`), le premier compris ; '' pour une page à une
#: file. Posé par `run_one` (les scénarios se jouent l'un après l'autre, `scenario_domain`) et lu par
#: les instruments pour viser l'ÉLÉMENT de ce domaine (`ui_smoke._element_model`) et ce qui y arrive
#: — une variable de module, pas de contexte : leurs lectures de base passent par des fils ordinaires.
current_page_domain = ''


def scenario_domain(sc: Scenario) -> str:
    """Le domaine que nomme l'id d'un scénario (`enhancer.audio.preview` → `audio`,
    `enhancer.image_video.preview` → `image_video`), '' sinon."""
    rest = (sc.id or '')[len(sc.app or '') + 1:] if (sc.id or '').startswith(f'{sc.app}.') else ''
    first = rest.split('.', 1)[0] if '.' in rest else ''
    if not first:
        return ''
    from wama.common.utils.app_modes import get_domains
    return first if first in [d.get('id') for d in get_domains(sc.app)] else ''


def former_scenario_id(sc: Scenario) -> str:
    """L'id qu'un scénario portait avant l'étape ⑥ (`ROUTE §10.6 4.5` D4, 2026-12-15) : la page du
    PREMIER domaine d'une app à plusieurs domaines s'écrivait `<app>.<geste>`, elle s'écrit
    `<app>.<domaine>.<geste>`. '' pour tout autre id. C'est la CORRESPONDANCE par laquelle
    l'historique des rapports (écrits sous l'ancien id) suit le scénario (`functional_grid`)."""
    domain = scenario_domain(sc)
    if not domain:
        return ''
    from wama.common.utils.app_modes import get_domains
    domains = get_domains(sc.app)
    if not domains or domains[0].get('id') != domain:
        return ''
    return f"{sc.app}.{sc.id[len(sc.app) + len(domain) + 2:]}"


def run_one(sc: Scenario, ctx: dict) -> ScenarioResult:
    """Exécute UN scénario (timing + capture d'exception).

    Le délai déclaré (`timeout_s`) n'ARRÊTE pas un scénario joué dans le processus : son
    dépassement se SIGNALE (`over_time_s`, compté au rapport et sur la page « Exploitation »).
    Décision de Fabien, 2026-11-28 (`WAMA_VERIFICATION §11.4`) — un arrêt forcé coupe un
    navigateur ou une tâche au milieu de ses écritures, et ne dit pas plus qu'un signal. Le stage
    `suite`, lui, joue un SOUS-PROCESSUS borné par son propre délai (`nightly_suite.TIMEOUT_S`)."""
    global current_page_domain
    start = time.time()
    # Le domaine que nomme l'id, le PREMIER compris (2026-12-15) : de l'étape ⑥ à ce jour, le premier
    # se mesurait comme la page de l'app (`measured_domain`, retiré) — la lecture par domaine ne
    # savait pas qu'un fichier de consignes arrive au domaine qui prend une saisie
    # (`app_modes.sent_file_domain`), et la page image de l'enhancer montait un lot audio.
    current_page_domain = scenario_domain(sc)

    def result(**fields) -> ScenarioResult:
        duration = round(time.time() - start, 2)
        over = round(duration - sc.timeout_s, 2) if sc.timeout_s and duration > sc.timeout_s else 0.0
        if over:
            logger.warning("[nightly] %s a dépassé son délai de %s s (%s s déclarés)",
                           sc.id, over, sc.timeout_s)
        return ScenarioResult(scenario_id=sc.id, app=sc.app, stage_target=sc.stage,
                              duration_s=duration, over_time_s=over, timeout_s=sc.timeout_s,
                              **fields)

    try:
        ok, detail = sc.run(ctx)
        return result(ok=bool(ok), stage_reached=sc.stage if ok else "failed",
                      detail=str(detail or ""))
    except SkipScenario as skip:
        return result(ok=False, skipped=True, stage_reached="skipped", detail=str(skip))
    except Exception as exc:
        logger.warning("[nightly] %s a levé: %s", sc.id, exc, exc_info=True)
        return result(ok=False, stage_reached="error", error=f"{type(exc).__name__}: {exc}")
    finally:
        current_page_domain = ''


#: Entre deux regards sur ce qui retient la campagne (`run_all(held_by=)`).
HELD_POLL_S = 60


def run_all(scenarios: Optional[List[Scenario]] = None, write: bool = True,
            cadence: Optional[str] = None, deadline=None, costs: Optional[dict] = None,
            always=(), planned: Optional[dict] = None, reserves: Optional[dict] = None,
            work: Optional[dict] = None, held_by: Optional[Callable] = None,
            after_all=(), refill: Optional[Callable] = None) -> dict:
    """Joue les scénarios EN SÉRIE, téardown VRAM avant/après chacun. Retourne le rapport.
    `cadence` est inscrite au rapport (campagne lancée à la main par cadence).

    `deadline` (datetime) : un scénario ne PART que si sa durée prévue (`costs`, en minutes ; sinon
    son délai déclaré) finit avant elle — rien n'est tué en cours de route (`WAMA_VERIFICATION
    §12.6`), en laissant libre le temps que le plan a donné au travail que les scénarios suivants
    mettent en file (`reserves`, minutes par scénario). Ceux de `always` (les critiques) partent
    quand même, et un scénario qui ne leur laisserait plus le temps de finir passe après eux. Ce qui
    n'est pas parti est dit au rapport (`planned['deferred_at_run']`), avec le plan de la nuit (`planned`). `work` : par scénario, les identifiants du travail que le plan lui
    a donné (`Scenario.queued_work`), reçus dans son contexte (`ctx['work']`).

    `held_by(charge_un_modèle) -> raison ou ''` : ce à quoi un scénario cède la place AVANT de partir
    (`nightly_plan.held_by`, avec `deadline` seulement). Un scénario retenu laisse passer les
    suivants qui ne le sont pas ; tous retenus, la campagne attend et regarde à nouveau. Les
    critiques attendent aussi, jusqu'à la dernière heure qui leur permet de finir avant l'échéance.
    Le rapport dit combien de minutes, et pour quoi (`planned['held']`).

    `after_all` : les ids joués après TOUS les autres, même celui qui ferme la campagne
    (`Scenario.last`) — ceux où une campagne de cette nuit a été coupée.

    `refill(faits, fermants, minutes_gardées) -> NightPlan` : ce que la plage peut encore jouer quand
    les tests du plan sont finis avant elle — demandé avant ceux qui ferment la campagne (`fermants`,
    replacés avec leur travail), jusqu'à ce que plus rien n'entre ou que l'un d'eux soit parti. Ce qui
    s'ajoute est dit (`planned['added']`).

    Une campagne planifiée (`planned`) écrit son rapport AU FIL DE L'EAU (`unfinished` : le scénario
    en cours) : coupée, ses verdicts restent, et la reprise ne les rejoue pas."""
    from django.utils import timezone as dj_timezone

    scenarios = scenarios if scenarios is not None else [s for s in REGISTRY if s.enabled]
    user = get_test_user()
    # L'échéance de la campagne passe aux scénarios : celui qui MET EN FILE un travail (les passages
    # de banc du rattrapage des mesures) le borne à la plage de la nuit (`WAMA_QUALITE §10.13` C8).
    ctx = {"user": user, "deadline": deadline}
    results: List[ScenarioResult] = []
    costs, reserves, work = dict(costs or {}), dict(reserves or {}), dict(work or {})
    always, added, still_due = set(always), [], None
    deferred_at_run, held, waiting_for = [], {}, ''
    pending = list(scenarios)
    draft = None

    def cost(sc) -> float:
        return costs.get(sc.id, (sc.timeout_s or 300) / 60.0)

    def keep(running: str) -> None:
        """Le rapport tel qu'il est maintenant, avant ET après chaque scénario : la campagne peut
        mourir pendant l'un d'eux comme pendant une attente."""
        nonlocal draft
        if not write or planned is None:
            return
        try:
            draft = write_report(dict(build_report(results), cadence=cadence or '', planned=told(),
                                      unfinished=running), path=draft)
        except OSError:                     # un brouillon perdu n'arrête pas la nuit
            logger.warning("[nightly] rapport en cours non écrit", exc_info=True)

    def told() -> dict:
        """Le plan de la nuit, et ce que l'exécution y a changé jusqu'ici."""
        waits = {'held': {why: round(s / 60) for why, s in held.items()}} if held else {}
        more = {} if still_due is None else {
            'added': list(added), 'deferred': still_due, 'work': dict(work),
            'work_minutes': {k: round(v, 1) for k, v in reserves.items()}}
        return dict(planned or {}, deferred_at_run=list(deferred_at_run), **waits, **more)

    def rank(sc) -> int:
        return 2 if sc.id in after_all else int(bool(sc.last))

    def top_up() -> None:
        """Les tests du plan sont finis et la plage non : elle prend ceux qui attendaient encore, et
        le travail de ceux qui la ferment se replace avec eux."""
        nonlocal refill, still_due
        if refill is None or deadline is None or any(rank(s) == 0 for s in pending):
            return
        closing = {s.id for s in pending if rank(s) == 1}
        after = [s for s in pending if rank(s) == 2]
        try:
            more = refill({r.scenario_id for r in results} | set(deferred_at_run) | {s.id for s in after},
                          closing, sum(cost(s) for s in after))
        except Exception:                   # un plan illisible n'arrête pas la campagne en cours
            logger.warning("[nightly] complément de la nuit illisible", exc_info=True)
            more = None
        if more is None or not closing <= {row.scenario.id for row in more.placed}:
            refill = None
            return
        for ident in closing:
            reserves.pop(ident, None)
            work.pop(ident, None)
        reserves.update(more.reserves())
        work.update(more.work_ids())
        still_due = [row.id for row in more.deferred]
        fresh = [row for row in more.ordered() if row.scenario.id not in closing]
        costs.update({row.scenario.id: row.minutes for row in more.placed})
        always.update(row.scenario.id for row in fresh if row.criticality == 'critical')
        added.extend(row.scenario.id for row in fresh)
        pending.extend(row.scenario for row in fresh)
        pending.sort(key=rank)
        if not fresh:
            refill = None
        logger.info("[nightly] plage encore ouverte : %d scénario(s) de plus", len(fresh))

    def next_to_run():
        """`(scénario, '')`, ou `(None, raison)` quand tout ce qui reste est retenu. Reporte au
        passage ce qui ne finirait plus avant l'échéance."""
        now, reasons = dj_timezone.now(), {}
        critical_minutes = sum(cost(s) for s in pending if s.id in always)
        for sc in list(pending):
            # Le temps que le plan a donné au travail que des scénarios À VENIR mettent en file
            # n'est pris par personne d'autre (2026-12-22) — un scénario retenu est à venir lui aussi.
            later = [s for s in pending if s is not sc]
            if deadline is not None and sc.id not in always:
                minutes = cost(sc) + sum(float(reserves.get(s.id) or 0) for s in later)
                if now + timedelta(minutes=minutes) > deadline:
                    deferred_at_run.append(sc.id)
                    pending.remove(sc)
                    continue
                if critical_minutes and now + timedelta(minutes=cost(sc) + critical_minutes) > deadline:
                    continue              # les critiques d'abord ; il sera revu après eux
            if held_by is None or deadline is None:
                return sc, ''
            if sc.id in always and now + timedelta(minutes=critical_minutes) >= deadline:
                return sc, ''
            if any(rank(s) < rank(sc) for s in pending):
                continue                  # il ferme la campagne : jamais devant un scénario retenu
            needs_card = (sc.vram_gb or 0) > 0
            if needs_card not in reasons:
                reasons[needs_card] = held_by(needs_card)
            if not reasons[needs_card]:
                return sc, ''
        why = next((r for r in reasons.values() if r), '')
        if not why:                       # un critique joué en dernier, et plus de place pour les autres avant lui
            return next((s for s in pending if s.id in always), None), ''
        return None, why

    while True:
        top_up()
        if not pending:
            break
        sc, reason = next_to_run()
        if sc is None:
            if not pending:
                continue
            if reason != waiting_for:
                logger.info("[nightly] ⏸ %d scénario(s) attendent : %s", len(pending), reason)
                waiting_for = reason
            time.sleep(HELD_POLL_S)
            held[reason] = held.get(reason, 0) + HELD_POLL_S
            continue
        waiting_for = ''
        pending.remove(sc)
        if rank(sc):
            refill = None                 # la nuit se ferme : ce qui la ferme ne passe qu'une fois
        free_vram()                       # état propre AVANT
        logger.info("[nightly] ▶ %s (%s, cible=%s)", sc.id, sc.app, sc.stage)
        keep(sc.id)
        results.append(run_one(sc, dict(ctx, work=list(work.get(sc.id) or ()))))
        keep('entre deux tests')
        free_vram()                       # libère la VRAM APRÈS (pour le suivant)

    # Les LIGNES prouvées témoins d'abord : leurs fichiers, que plus rien ne porte, partent au balayage.
    try:
        removed = remove_proven_witnesses()
    except Exception as exc:                 # un nettoyage qui échoue ne perd jamais le rapport
        logger.warning("[nightly] témoins des comptes de test non effacés (%s)", exc)
        removed = []
    if removed:
        logger.info("[nightly] %d ligne(s) témoin effacée(s) : %s", len(removed),
                    ', '.join(f"{r['model']} #{r['pk']}" for r in removed))

    # Filet de SORTIE — le pendant fichiers du filet ORM des scénarios. Voir `sweep_test_witnesses`.
    balayes = sweep_test_witnesses()
    if balayes:
        logger.info("[nightly] %d fichier(s) témoin balayé(s) des comptes de test", balayes)

    report = build_report(results)
    report["witness_files_swept"] = balayes
    report["witness_rows_removed"] = removed
    # Ce qui RESTE en base après l'effacement des témoins prouvés : nommé au rapport, à juger.
    # Un relevé illisible se dit : il ne fait jamais perdre le rapport de la campagne.
    try:
        left = witness_leftovers()
    except Exception as exc:
        logger.warning("[nightly] restes des comptes de test illisibles (%s)", exc)
        left = {'witnesses': [], 'to_judge': [], 'error': f'{type(exc).__name__}: {exc}'}
    report["witness_leftovers"] = left
    if left['witnesses'] or left['to_judge']:
        logger.info("[nightly] restes des comptes de test : %d témoin(s), %d à juger par une personne",
                    len(left['witnesses']), len(left['to_judge']))
    if cadence:
        report["cadence"] = cadence
    if planned is not None or deferred_at_run:
        report["planned"] = told()
    if write:
        path = write_report(report)
        report["report_path"] = str(path)
        if draft is not None and draft != path:
            draft.unlink(missing_ok=True)            # le rapport complet le remplace
    return report


def build_report(results: List[ScenarioResult]) -> dict:
    passed = sum(1 for r in results if r.ok)
    skipped = sum(1 for r in results if r.skipped)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "total": len(results),
            "passed": passed,
            "skipped": skipped,
            "failed": len(results) - passed - skipped,
            "over_time": sum(1 for r in results if r.over_time_s),
        },
        "results": [asdict(r) for r in results],
    }


def reports_dir() -> Path:
    """Le dossier des rapports nocturnes — LE chemin, pour qui les écrit et qui les relit."""
    return Path(settings.BASE_DIR) / "logs" / "nightly_tests"


def write_report(report: dict, path: Optional[Path] = None) -> Path:
    """Écrit un rapport, daté de maintenant ; `path` : réécrit celui d'une campagne en cours."""
    if path is None:
        out_dir = reports_dir()
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"nightly_{datetime.now():%Y%m%d_%H%M%S}.json"
    # Posé d'un geste : un processus tué pendant l'écriture laisse le rapport d'avant, pas un fichier coupé.
    partial = path.with_suffix(".partial")
    partial.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(partial, path)
    return path


def recent_reports(limit: int = 6) -> list:
    """Les derniers rapports nocturnes, le plus récent d'abord : `[{'file', 'generated_at',
    'cadence', 'total', 'passed', 'skipped', 'failed', 'minutes', 'unanswered', 'over_time'}]` — ce
    que la page « Exploitation » en montre. `unanswered` : les scénarios dont le détail dit n'avoir
    PAS rendu de verdict (un rouge se voit, une mesure qui n'a pas eu lieu non —
    `WAMA_VERIFICATION §11`). `over_time` : ceux qui ont dépassé leur délai déclaré (`run_one`).
    `unfinished` : le scénario où en est une campagne qui tourne, ou qui a été coupée. Un fichier illisible est sauté."""
    from wama.common.nightly_suite import NO_VERDICT
    rows = []
    for path in sorted(reports_dir().glob("nightly_*.json"), reverse=True)[:max(1, int(limit))]:
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        results = report.get("results") or []
        summary = report.get("summary") or {}
        rows.append({
            "file": path.name, "generated_at": report.get("generated_at", ""),
            "cadence": report.get("cadence", ""),
            "total": summary.get("total", len(results)), "passed": summary.get("passed", 0),
            "skipped": summary.get("skipped", 0), "failed": summary.get("failed", 0),
            "minutes": round(sum(float(r.get("duration_s") or 0) for r in results) / 60),
            "unanswered": sum(1 for r in results if not r.get("ok") and not r.get("skipped")
                              and NO_VERDICT in str(r.get("detail") or "")),
            "over_time": sum(1 for r in results if r.get("over_time_s")),
            "unfinished": report.get("unfinished", ""),
        })
    return rows


def _compute_functional_grid(out_dir: Path) -> dict:
    """Corps du calcul de la grille — relit tous les rapports de `out_dir`."""
    derniers: dict = {}          # scenario_id -> (horodatage ISO du run, résultat)
    for chemin in sorted(out_dir.glob("nightly_*.json")):
        try:
            rapport = json.loads(chemin.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue             # un rapport illisible ne doit pas éteindre la grille
        quand = rapport.get("generated_at") or chemin.stem.replace("nightly_", "")
        for res in rapport.get("results") or []:
            sid = res.get("scenario_id")
            if not sid:
                continue
            if sid not in derniers or str(quand) >= str(derniers[sid][0]):
                derniers[sid] = (quand, res)

    grille: dict = {}
    for sc in REGISTRY:
        if not sc.enabled:
            continue
        app = grille.setdefault(sc.app, {"scenarios": [], "ok": 0, "ko": 0,
                                         "skip": 0, "never": 0, "last_at": ""})
        # Le plus récent des verdicts écrits sous son id et sous celui qu'il portait avant
        # (`former_scenario_id`) : l'historique suit le scénario renommé.
        quand, res = max((derniers.get(sid, ("", None)) for sid in (sc.id, former_scenario_id(sc))
                          if sid), key=lambda row: str(row[0]))
        ligne = {"id": sc.id, "description": sc.description, "at": str(quand)[:16]}
        if res is None:
            ligne.update(ok=False, skipped=False, never_run=True,
                         stage_reached="", detail="jamais exécuté")
            app["never"] += 1
        else:
            ligne.update(ok=bool(res.get("ok")), skipped=bool(res.get("skipped")),
                         never_run=False, stage_reached=res.get("stage_reached") or "",
                         detail=res.get("detail") or res.get("error") or "")
            app["skip" if ligne["skipped"] else ("ok" if ligne["ok"] else "ko")] += 1
            app["last_at"] = max(app["last_at"], ligne["at"])
        app["scenarios"].append(ligne)
    return dict(sorted(grille.items()))


def functional_grid() -> dict:
    """La grille FONCTIONNELLE (2ᵉ grille de `WAMA_VERIFICATION §2`, décidée le 22/08 et
    restée « à câbler » jusqu'au 01/09) : le DERNIER verdict de CHAQUE scénario, agrégé sur
    tous les rapports `nightly_*.json`, groupé par app.

    Par-SCÉNARIO et jamais par-run : un run est souvent PARTIEL (`--id`, `--app`, `--stage`),
    donc « le dernier fichier » n'est pas l'état du parc — il écraserait 60 verdicts par les
    2 qu'il vient de rejouer. Et les scénarios ENREGISTRÉS jamais exécutés apparaissent
    (`never_run`) : une grille qui ne montre que ce qui a tourné SURESTIME la couverture —
    c'est l'écart adoption/fonctionnement qui a motivé cette grille qui se rejouerait,
    au niveau au-dessus.

    Retour : {app: {scenarios: [{id, description, ok, skipped, never_run, stage_reached,
    detail, at}], ok/ko/skip/never: compteurs, last_at}} — apps triées, scénarios dans
    l'ordre du REGISTRE (celui des `register()` au ready des apps).
    """
    out_dir = Path(settings.BASE_DIR) / "logs" / "nightly_tests"
    # Mémorisée (2026-10-15, `/audit-lenteurs`) : la page `/common/apps/` relisait ici CHAQUE
    # rapport (749, 8,5 Mo) à chaque visite. Un rapport s'AJOUTE (la clé change) ou le dernier se
    # réécrit pendant une campagne (son empreinte change) ; les anciens ne bougent plus.
    reports = sorted(out_dir.glob("nightly_*.json"))
    if not reports:
        return _compute_functional_grid(out_dir)
    latest = reports[-1]
    return _functional_grid_cache.get(latest, lambda _path: _compute_functional_grid(out_dir),
                                      key=(len(reports), latest.name))


# ── Scénarios d'exemple (SMOKE 'wired' — imports sûrs, zéro effet de bord) ────
# À COMPLÉTER : ajouter par app des scénarios 'model_loaded' (charger le backend puis
# décharger) et 'output' (chaîne complète sur une fixture, assertion sur le résultat,
# nettoyage par IDs). Pilotage recommandé via tool_api (registre d'outils de l'assistant).

def _smoke_import(module_path: str) -> Callable:
    def run(ctx):
        importlib.import_module(module_path)
        return True, f"import {module_path} OK"
    return run


def register_examples() -> None:
    register(id="transcriber.wired", app="transcriber", stage="wired",
             description="Smoke : la chaîne du transcriber (views) est importable",
             run=_smoke_import("wama.transcriber.views"))
    register(id="synthesizer.wired", app="synthesizer", stage="wired",
             description="Smoke : la chaîne du synthesizer (views) est importable",
             run=_smoke_import("wama.synthesizer.views"))


def _register_builtin() -> None:
    """L'enregistreur du module lui-même : les exemples de la charpente et les gestes
    d'interface, joués au premier usage du registre comme ceux des apps (`add_registrar`)."""
    _run_registrar(register_examples)

    # Scénarios UI (un par app exposant une page d'index) — import TARDIF et tolérant : Playwright
    # ou le serveur peuvent manquer sur une machine de dev, ça ne doit pas casser le registre.
    try:
        from wama.common.services.ui_smoke import (register_batch_actions_scenarios,
                                                   register_batch_import_scenarios,
                                                   register_clear_all_scenarios,
                                                   register_queue_scopes_scenarios,
                                                   register_delete_from_batch_scenarios,
                                                   register_duplicate_delete_scenarios,
                                                   register_folder_import_scenarios,
                                                   register_attach_lot_scenarios,
                                                   register_card_inputs_scenarios,
                                                   register_import_scenarios,
                                                   register_add_scenarios,
                                                   register_inspector_actions_scenarios,
                                                   register_history_scenarios,
                                                   register_batch_processing_scenarios,
                                                   register_processing_scenarios,
                                                   register_queue_dnd_scenarios,
                                                   register_queue_search_scenarios,
                                                   register_batch_extract_scenarios,
                                                   register_send_to_scenarios,
                                                   register_settings_scenarios,
                                                   register_tree_drop_scenarios,
                                                   register_chat_drop_scenarios,
                                                   register_ui_scenarios,
                                                   register_url_import_scenarios,
                                                   register_volet_scenarios,
                                                   register_worker_death_scenarios)
        from wama.common.services.ui_smoke_matching import (register_media_library_scenarios,
                                                            register_vocals_scenarios,
                                                            register_voice_language_scenarios,
                                                            register_voice_library_scenarios)
        from wama.common.services.ui_smoke_menus import register_menu_scenarios
        from wama.common.services.ui_smoke_states import register_state_color_scenarios
        from wama.common.services.ui_smoke_panel import register_panel_reflect_scenarios, register_setting_history_scenarios
        from wama.common.services.ui_smoke_layout import register_layout_scenarios
        from wama.common.services.ui_smoke_editor import register_editor_scenarios
        from wama.common.services.ui_smoke_preview import register_preview_scenarios
        from wama.common.services.ui_smoke_accounts import register_account_scenarios
        from wama.common.services.ui_smoke_shares import register_share_scenarios
        from wama.common.services.ui_smoke_scenes import register_scene_scenarios
        from wama.common.services.ui_smoke_capture import register_capture_scenarios
        from wama.common.services.ui_smoke_proposals import register_proposals_scenarios
        from wama.common.services.ui_smoke_mcp import register_mcp_scenarios
        from wama.common.services.ui_smoke_connections import register_connection_scenarios
        from wama.common.services.ui_smoke_density import register_density_scenarios
        from wama.common.services.ui_smoke_demo import register_demo_scenarios
        _run_registrar(register_ui_scenarios)
        # 2026-12-24 — la file « Propositions à valider » : ce que valider fait ACCEPTER, rendu.
        _run_registrar(register_proposals_scenarios)
        # 2026-12-24 — « Serveurs MCP » : ajouter un serveur, valider ses lectures, le retirer.
        _run_registrar(register_mcp_scenarios)
        # 2026-12-24 — « Mes connexions » : clé posée et retirée sur place, dossiers, lien du QR.
        _run_registrar(register_connection_scenarios)
        # 2026-12-26 — les densités : la card touchée, celle qu'on garde, la place et l'étage.
        _run_registrar(register_density_scenarios)
        # 2026-12-27 — les démonstrations rejouées, une par scénario déclaré (`services/demo_replay.py`).
        _run_registrar(register_demo_scenarios)
        # 2026-10-20 — la CONSTELLATION des utilisateurs : une scène three.js dont rien ne se rend
        # côté serveur ; une importmap cassée laisserait une page 200 au fond noir.
        _run_registrar(register_account_scenarios)
        # 2026-12-30 — ce qu'un partage ouvre : une app, un pipeline, une app publiée.
        _run_registrar(register_share_scenarios)
        # 2026-10-21 — les scènes 3D des registres, une par scène déclarée (`common/scenes.py`).
        _run_registrar(register_scene_scenarios)
        # 2026-10-26 — la CAPTURE caméra / micro (`common/js/wama-capture.js`) : ses consommateurs,
        # sur les périphériques simulés de Chromium.
        _run_registrar(register_capture_scenarios)
        # Les briques d'APPARIEMENT s'exécutent SERVIES : aucun test Python ne voit un bloc gardé
        # par `if (window.WamaModelCaps)` qui se tait parce que la brique n'est pas chargée
        # (avatarizer, mesuré le 13/09). D'où ces gestes dans le navigateur, versés du bloc-notes.
        _run_registrar(register_voice_language_scenarios)
        # 2026-09-30 — un champ de voix ouvre la médiathèque : ajouter (fichier, micro) puis choisir.
        _run_registrar(register_voice_library_scenarios)
        _run_registrar(register_media_library_scenarios)
        # 2026-10-05 — la voix d'un morceau (composer) et le ✨ de la brique (imager).
        _run_registrar(register_vocals_scenarios)
        # 2026-09-14 — les MENUS (cascade, clavier, « Envoyer vers » serveur, état médiathèque) :
        # même raison, et versés de la sonde de session le jour même. Un menu refermé 7 ms après son
        # ouverture, ↓ détourné par Bootstrap : aucun des deux ne lève d'erreur.
        _run_registrar(register_menu_scenarios)
        # `<app>.ui` mesure la SANTÉ de la page (200, 0 erreur console) ; `<app>.import` mesure
        # son COMPORTEMENT. Les deux sont nécessaires : converter_01 satisfaisait le premier tout
        # en étant inerte — aucun script chargé, donc rien à planter (mesuré 2026-08-22).
        _run_registrar(register_import_scenarios)
        # 2026-10-01 — geste 7, CRÉER PAR LE BOUTON PRIMAIRE (la moitié que `.import` laisse aux
        # cards en mode attache). Écrit le jour où quatre apps sont passées sur la brique commune
        # `WamaApp.addToQueue` : un portage qu'aucun geste n'exerçait. Il vérifie aussi que rien
        # n'est LANCÉ à la création — c'est ce qui le laisse tourner chaque nuit.
        _run_registrar(register_add_scenarios)
        # Phase 1 de la grille FONCTIONNELLE (WAMA_VERIFICATION.md §6) : les gestes 3 et 4 de la
        # convention. Premier scénario à mesurer une convention que ​RIEN ne garantissait — les
        # boutons `.duplicate-btn`/`.delete-btn` sont réécrits par chaque app, pas hérités d'un
        # partial commun.
        _run_registrar(register_duplicate_delete_scenarios)
        # Geste 2 de la convention (2026-08-23), enregistré le jour où le ⚙ a obtenu sa brique et son
        # critère `settings_wiring`. Le critère est vert sur 10/10 ; ce scénario existe précisément
        # parce qu'un vert d'ADOPTION ne dit rien du FONCTIONNEMENT — il atteste deux présences dans
        # le code, pas qu'une modale s'ouvre ni qu'elle contient quoi que ce soit.
        _run_registrar(register_settings_scenarios)
        # Premier scénario portant sur le LOT et non sur l'ÉLÉMENT (2026-08-24). Il manquait, et le
        # trou était structurel : `<app>.duplicate_delete` vise `.wama-card[data-id]`, donc la card
        # FILLE — les boutons de la card MÈRE n'étaient exercés par AUCUN clic, alors qu'ils venaient
        # d'être portés à la brique commune sur 5 apps. Un portage non exercé est un portage supposé ;
        # celui-ci commence par dire si l'app est portée (URLs émises) avant de mesurer le geste.
        _run_registrar(register_batch_actions_scenarios)
        # 2026-09-15 — SUPPRIMER les cards d'un lot, sans rechargement de la page. Relevé par
        # Fabien le 14/09 (lot réduit à une card resté affiché en lot) et corrigé AU COMMUN : ni un
        # rechargement ni un lot figé ne lèvent d'erreur, seul le navigateur les voit.
        _run_registrar(register_delete_from_batch_scenarios)
        # 2026-11-27 — les gestes d'un lot RANGÉ sous sa source, et d'un lot rangé sous une de ses
        # cards (demande de Fabien, « imbrication multiple ») : aucun des gestes de lot ci-dessus
        # ne jouait sur un lot rangé (`.wama-derived`).
        from wama.common.services.ui_smoke_family import register_family_scenarios
        _run_registrar(register_family_scenarios)
        # Le VOLET DROIT est une troisième surface : ni la santé de la page ni la création d'un
        # élément ne voient un ✕ qui ne désélectionne pas (aucune erreur console — cf. WAMA_VOLETS §4).
        _run_registrar(register_volet_scenarios)
        # 2026-10-12 — la MISE EN PAGE à largeur de tablette : volets par contexte de largeur, barre
        # du haut et pied sans chevauchement. Un logo posé sur ses voisins ne lève aucune erreur — il
        # l'était dès 1 280 px volets ouverts, et personne ne l'a dit avant une mesure.
        _run_registrar(register_layout_scenarios)
        # 2026-10-20 — la PARITÉ de l'éditeur du transcriber, geste par geste : la règle du
        # chantier « transport commun » (ROUTE §F3b) veut chaque ligne de la matrice attestée
        # AVANT et APRÈS le portage sur l'axe commun, sur la même page.
        _run_registrar(register_editor_scenarios)
        # 2026-08-27 — le chemin que AUCUN des six précédents n'emprunte : la SÉLECTION.
        # `batch_actions` clique les boutons DE la card ; c'est `selectItem`/`selectBatch` qui
        # peuplent le volet Actions. D'où deux défauts MUETS passés au travers du nocturne :
        # le contrat inversé de `renderBatchActions` (TypeError, 4 apps, atteint sur un compte
        # réel) et l'imager sans aucun rappel (`fillActions` fait `if (renderFn)` → volet vide,
        # zéro erreur). La mesure n'est que des clics ; le chemin « card mère » exige en revanche
        # un lot multi-éléments, que le scénario MONTE quand il manque, sous une garde qui retire
        # en sortie ce qu'il a créé et rien d'autre (différence d'ids) — jamais un objet existant.
        _run_registrar(register_inspector_actions_scenarios)
        # 2026-09-06 — MANIPULATION DIRECTE (sélection multiple + seuils de dépôt), la moitié
        # NAVIGATEUR des gestes livrés le 04/09. `wama-queue-dnd.js` est monté globalement sur les
        # 13 files et rien ne le vérifiait : la grille d'adoption mesure qu'un fichier est inclus,
        # pas qu'il AGIT, et `tests_queue_dnd` couvre les endpoints, pas le navigateur. Or un
        # renommage JS ne casse que dans le navigateur — celui du 04/09 (226 occurrences) a dû être
        # re-mesuré à la main, faute de ce scénario. Aucun POST : on lit la DÉCISION de dépôt,
        # jamais le dépôt.
        _run_registrar(register_queue_dnd_scenarios)
        # 2026-09-09 — geste 18 : la RECHERCHE de la barre de file et la SORTIE DE LOT, les deux
        # gestes livrés le 08/09. Ils tombaient dans l'interstice EXACT que la session a nommé :
        # `queue_dnd` ci-dessus ne POSTE rien (par conception, il lit la décision de dépôt) et
        # `tests_queue_dnd` appelle les endpoints par `reverse()`, donc avec un pk déjà juste. La
        # substitution du pk — le PONT — n'était tenue par personne, et c'est là que le défaut de
        # l'imager a vécu : 404 sur pk=0, puis un rechargement identique, sans un mot.
        # Ces deux familles POSTENT pour de vrai, sur une file HABITÉE qu'elles sèment par la voie
        # de lot (la seule création dont le contrat garantit qu'elle ne démarre rien) et qu'elles
        # nettoient en sortie. `duplicate_delete` écrit déjà : ce n'est pas une première.
        _run_registrar(register_queue_search_scenarios)
        _run_registrar(register_batch_extract_scenarios)
        # 2026-09-06 — geste 17 : ANNULER / RÉTABLIR. `wama-history.js` a deux consommateurs
        # (correction transcriber, canvas studio) et n'avait AUCUN scénario. Un seul est jouable
        # sans écrire : la page de correction auto-enregistre (`markDirty` → save 800 ms), le
        # studio ne persiste qu'en localStorage. Le scénario mesure les DEUX moitiés — le câblage
        # du consommateur ET la sémantique de la brique — parce qu'aucune ne se déduit de l'autre.
        _run_registrar(register_history_scenarios)
        # 2026-09-18 — la COULEUR D'ÉTAT d'une card, telle que le navigateur la rend. La bascule du
        # jour a retiré la classe d'état de 11 gabarits, du générateur et de 4 sites JS : le CSS lit
        # désormais `data-status`, que la card portait déjà. Aucun test Python ne voit ce
        # changement — ils lisent des sources, pas un rendu —, et une règle qui ne gagne pas
        # (spécificité, `!important` de Bootstrap) ne lève AUCUNE erreur : c'est exactement ainsi
        # que le bord d'état était resté GRIS jusqu'au 02/09, trouvé au `getComputedStyle` seul.
        _run_registrar(register_state_color_scenarios)
        # 2026-10-11 — le VOLET de réglages : la card sélectionnée y montre ses réglages, le ✕ y remet
        # ceux de la file. Né du portage des volets générés (avatarizer, synthesizer, enhancer) : une
        # liste du catalogue liée deux fois y retombait sur « auto » sans la moindre erreur.
        _run_registrar(register_panel_reflect_scenarios)
        _run_registrar(register_setting_history_scenarios)
        # 2026-09-06 — gestes 8/9/10/12 : DÉMARRER → PROGRESSER → RÉUSSIR → TÉLÉCHARGER. Le
        # premier scénario du harnais qui va jusqu'au RÉSULTAT sur une app de file. Sa VRAM est
        # DÉRIVÉE du catalogue (`AIModel.source`), donc le mode sans GPU l'écarte partout où l'app
        # mobilise un modèle : seul le converter (aucun modèle, tâches routées sur `default`) le
        # joue chaque nuit. Les autres sont ÉCRITS et attendent `--with-gpu`.
        _run_registrar(register_processing_scenarios)
        # 2026-09-06 — gestes 13 et 10 : « Démarrer tout » / « Télécharger tout » sur un LOT, et
        # la PROGRESSION qui avance. Le lot est la seule surface où l'avancement s'échantillonne
        # sans fabriquer une entrée artificiellement lourde : il franchit des paliers (0 → 50 →
        # 100), là où un élément seul saute à 100 % en 0,2 s. Même régime GPU que `.processing`.
        _run_registrar(register_batch_processing_scenarios)
        # 2026-09-24 — un worker MEURT pendant un traitement : la card passe en échec relançable
        # sans rechargement (demande de Fabien). Aucun GPU : l'état de crash est posé en base, puis la
        # brique que le worker relancé appelle (`reconcile_dead_worker_tasks`) le solde.
        _run_registrar(register_worker_death_scenarios)
        # 2026-10-12 — gestes 11 et 11b, l'APERÇU d'une card : son entrée (le nom), puis sa sortie
        # (la vignette), sur un résultat POSÉ en base — aucun GPU. Le geste 11 de `processing` n'est
        # joué que sur le converter : « No media URL » (Describer) et l'entrée inerte (Reader) n'étaient
        # vus par aucun scénario.
        _run_registrar(register_preview_scenarios)
        # 2026-11-05 — la PRÉCISION de la lecture de l'aperçu (vidéos sur l'axe de temps) : mesurée
        # à l'image présentée, sur des vidéos témoins numérotées — page nue, aucun compte ni GPU.
        from wama.common.services.ui_smoke_preview_sync import register_preview_sync_scenarios
        _run_registrar(register_preview_sync_scenarios)
        # 2026-11-18 — le POSITIONNEMENT d'un audio, mesuré par format : la déclaration des formats
        # qui reçoivent une copie de lecture (`video_compat.SEEK_INEXACT_AUDIO`) contre la mesure.
        from wama.common.services.ui_smoke_audio_seek import register_audio_seek_scenarios
        _run_registrar(register_audio_seek_scenarios)
        # 2026-10-16 — le CONTRASTE (Fabien : « parfois le texte est écrit de la même couleur que le
        # fond »). Une couleur réelle ne se lit que dans le navigateur ; axe-core la tranche. Aucun GPU.
        from wama.common.services.ui_smoke_contrast import register_contrast_scenarios
        _run_registrar(register_contrast_scenarios)
        # 2026-10-18 — les SURFACES : aucune page d'édition n'était ouverte par le nocturne, et le
        # catalogue des briques UI veut une vignette par brique (Fabien). Chaque surface s'ouvre sur
        # l'élément témoin qu'elle déclare (`Surface.witness`), ses briques y sont capturées. Aucun GPU.
        from wama.common.services.ui_smoke_surfaces import register_surface_scenarios
        _run_registrar(register_surface_scenarios)
        # 2026-08-27 — geste 14 (moitié « fichier de lot »), enregistré À LA PLACE du geste 7 qui
        # devait suivre. Le geste 7 (« créer par le bouton primaire ») débloquait d'un coup
        # `inspector_actions` et `batch_actions` sur les trois apps dont la file reste vide — mais
        # il s'est révélé être un geste GPU sur deux d'entre elles : composer expédie la tâche DANS
        # sa vue de création (`composer/views.py:235`), avatarizer enchaîne `createJob()` puis
        # `startJob()` (`avatarizer/js/index.js:253-254`). Une session ne lance jamais de traitement.
        # ⚠ SOLDÉ le 2026-09-29 (règle des deux temps, CARD_DESIGN §11.11 Étape 3) : le bouton
        # primaire de composer ET d'avatarizer AJOUTE sans lancer — le geste 7 n'est plus un geste
        # GPU sur ces deux apps. ✅ ÉCRIT le 2026-10-01 (`register_add_scenarios`, plus haut) ; ce
        # commentaire garde l'historique.
        # Le fichier de lot atteint le même but par la seule voie dont le CONTRAT sépare « Ajouter »
        # de « Démarrer » — et le scénario vérifie que ce contrat est tenu, car c'est lui qui
        # l'autorise à tourner de jour sur un GPU partagé.
        _run_registrar(register_batch_import_scenarios)
        # 2026-08-28 — geste 5, le seul du catalogue dont l'effet VOULU est destructeur. Il ne
        # s'exerce donc que sous le compte de TEST, et la borne n'est pas la prudence de
        # l'instrument : les dix vues `clear_all` filtrent sur `user=` (10/10). Il mesure TROIS
        # vérités que rien n'obligeait à coïncider — la file vue par l'utilisateur juste après son
        # clic (les gestionnaires d'app retirent les cards à la main : ce que leur sélecteur ne vise
        # pas reste à l'écran), celle que le serveur a réellement vidée, et **la BASE, que nul écran
        # ne montre** : un lot vidé ne rend aucune card, donc rien ne le trahirait.
        _run_registrar(register_clear_all_scenarios)
        # 2026-10-30 — les menus ▾ de « Lancer la file » / « Effacer la file » : leur grisé est du
        # JS (`setScopes`), qu'aucun test Python ne voit. NON destructif : aucune entrée cliquée.
        _run_registrar(register_queue_scopes_scenarios)
        # 2026-08-28 — geste 14, moitié « ENVOYER VERS » : le seul import qui ne PART PAS de l'app.
        # Il traverse deux moitiés bâties sur des sources DIFFÉRENTES — le menu se construit chez le
        # client depuis `WAMA_APP_CATALOG.input_extensions` (la déclaration de l'app), la réception
        # se valide chez le serveur contre une liste écrite à la main dans `api_import_to_app`. Rien
        # n'oblige les deux à coïncider, et rien ne le signalait : une app OFFERTE puis REFUSÉE ne
        # produit qu'un toast d'erreur. Un test qui posterait sur l'endpoint ne le verrait jamais —
        # il faut passer par le menu, c'est-à-dire par le geste.
        _run_registrar(register_send_to_scenarios)
        # 2026-08-28 — geste 14, moitié « URL ». Le seul geste du catalogue qui fait SORTIR le
        # serveur, donc le seul dont la mesure rencontre la garde SSRF (`url_guard`). Le scénario
        # ne la contourne pas : il publie son témoin sous MEDIA_URL (bouclage), et lit ce que
        # l'app en fait. Une app qui le TÉLÉCHARGE quand même n'appelle pas la garde — c'est un
        # échec de sécurité, pas un succès du geste, et aucune autre mesure ne le verrait.
        _run_registrar(register_url_import_scenarios)
        # 2026-08-28 — geste 14, dernier quart : l'IMPORT DE DOSSIER. Le seul geste du catalogue
        # dont une partie est INATTEIGNABLE par un harnais — le sélecteur de dossier est une boîte
        # de dialogue du SYSTÈME. Il se mesure donc en deux moitiés SÉPARÉES, parce qu'elles
        # cassent séparément : la traversée récursive de la brique commune (exercée sur un arbre
        # synthétique — c'est le code de production qui tourne), puis le câblage de l'app (N
        # fichiers posés → N éléments EN BASE, car une app qui groupe rendrait UNE card pour deux).
        _run_registrar(register_folder_import_scenarios)
        # 2026-11-03 — geste 14, plusieurs fichiers d'un coup sur une card qui JOINT : un lot. De
        # plusieurs fichiers glissés, le composer ne gardait que le dernier, et aucun geste ne le
        # voyait (`.batch_actions` monte son lot par le fichier de lot sur ces cards).
        _run_registrar(register_attach_lot_scenarios)
        _run_registrar(register_card_inputs_scenarios)
        # 2026-09-30 — geste 14, part « glisser depuis l'ARBRE » sur la card v4 : chaque tuile
        # (travail, port, Lot) reçoit un fichier du dossier temporaire ET d'un dossier connecté
        # jetable. Né de la revérification du 30/09, qui a trouvé trois défauts qu'aucun geste
        # ne voyait (lot importé comme fichier de travail, port sans contrôle d'`accept`, tuile
        # masquée d'un onglet inactif prise pour une card repliée).
        _run_registrar(register_tree_drop_scenarios)
        # 2026-10-18 — le glisser-déposer sur le CHAT de l'assistant (poste, arbre, envoi) : le fichier
        # de l'arbre n'arrivait pas en mode normal, et aucun geste ne le mesurait (D36).
        _run_registrar(register_chat_drop_scenarios)
    except Exception as error:      # un import qui casse : les gestes d'interface manquent TOUS
        _registrar_failed('_register_builtin', error)


add_registrar(_register_builtin)

# Scénarios de DROITS — déclarés À PART, et pas par goût de la symétrie : ils ne dépendent pas de
# Playwright (HTTP nu), une panne des gestes d'interface ne doit pas les emporter. Demande de Fabien (28/08) :
# mesurer que les accès et restrictions appliqués correspondent à ce qui est octroyé à chaque utilisateur.
add_registrar('wama.common.services.rights_matrix:register_rights_scenarios')
