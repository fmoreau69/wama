"""
Les registres catalogués de WAMA — DÉCLARATIONS.

Chaque entrée branche un rafraîchisseur qui **existait déjà** : ce fichier ne réécrit aucune
mécanique de synchronisation, il les rend uniformes et joignables par une clé. C'est le seul
travail qu'il restait à faire — les deux tiers du mécanisme étaient là, éparpillés.

Relevé du 2026-08-22 avant écriture :
  • 7 surfaces catalogues, **2 seulement** avaient un bouton (modèles, grille de conformité) ;
  • **1 seule** était actualisée périodiquement (modèles, via Celery Beat) ;
  • chaque bouton avait son endpoint, son script inline et ses libellés propres.
"""
from __future__ import annotations

from .registries import (AGGREGATE, ASKED, DERIVED, EXAMINED, FOLLOWS, HANDED, MEASURE, MIXED, OWNED, REDECLARATION, SCAN, SYSTEM,
                         TO_CARRY, Registry, RefreshResult, register)


# ──────────────────────────────────────────────────────────────────────────────────────────────
# MODÈLES — scan du disque vers le catalogue `AIModel`
# ──────────────────────────────────────────────────────────────────────────────────────────────

def _refresh_models() -> RefreshResult:
    from wama.model_manager.services.model_sync import get_sync_service
    r = get_sync_service().full_sync(remove_missing=False, delete_missing=True)
    return RefreshResult(ok=bool(r.success), added=r.added, updated=r.updated, removed=r.removed,
                    messages=tuple((r.errors or [])[:5]))


def _count_models() -> int:
    from wama.model_manager.models import AIModel
    return AIModel.objects.count()


register(Registry(
    key='models', label='Modèles IA', nature=SCAN,
    source="Fichiers de `AI-models/` + déclarations `model_config` des apps",
    refresh=_refresh_models, count=_count_models,
    url_name='model_manager:index', manifest_kind='model',
    periodic='model-manager-reconcile',
    # Système (déclarés par les apps, installés par un admin) ET modèles d'auteurs : la provenance
    # naît au geste d'installation et vit sur la ligne `AIModel` (ROADMAP §29, étape 3).
    provenance=MIXED, owner_model='model_manager.AIModel', owner_key='model_key',
    access_kind='model',
    decided=(('protection', "Un modèle ne se protège pas : il ne porte la donnée de personne (décision du 2026-12-28, "
                            "ROADMAP §16.4bis)."),),
    description="Réconcilie le catalogue avec ce qui est réellement présent sur le disque. "
                "Une entrée dont les fichiers ont disparu est supprimée — d'où la réserve staff.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# APPLICATIONS — la grille de conformité est la partie MESURÉE de la page
# ──────────────────────────────────────────────────────────────────────────────────────────────

def _refresh_apps() -> RefreshResult:
    from .app_registry import measure_and_write_conformity
    rapport = measure_and_write_conformity()
    apps = rapport.get('apps', {})
    return RefreshResult(ok=True, updated=len(apps), total=len(apps),
                    messages=(f"mesurée le {rapport.get('generated_at', '?')}",))


def _count_apps() -> int:
    from .app_registry import APP_CATALOG
    return len(APP_CATALOG)


def _entries_apps() -> dict:
    """Les fiches d'`APP_CATALOG`, adressables par une balise de doc (`fact_tags`)."""
    from .app_registry import APP_CATALOG
    return APP_CATALOG


register(Registry(
    key='apps', label='Applications', nature=MEASURE,
    adds=('access', 'sandbox_app'),
    source="`APP_CATALOG` (déclaré en code) + grille de conformité MESURÉE depuis le code réel",
    refresh=_refresh_apps, count=_count_apps, entries=_entries_apps,
    url_name='common:apps_catalog', manifest_kind='app',
    # Chacun y gère SES abonnements et y lit les pages de ses apps (décision de Fabien, 2026-11-16).
    account_page=True,
    periodic='nightly-tests',
    # Les jumelles ont un créateur (`created_by` de `sandbox.load_registry`, registre gitignoré), pas une portée
    # `ScopedVisibility` (ROADMAP §29, étape 5).
    provenance=TO_CARRY, access_kind='app', when_account_closes=HANDED,
    own_levels=(('private', "au bac à sable, à ses développeurs"), ('person', "un développeur à qui l'accès est ouvert")),
    planned_levels=(('system', "pas encore : sa promotion au dépôt est décidée, elle reste à construire"),),
    missing=("Une app du bac à sable ne se promeut pas encore : le geste est décidé, pas construit (ROADMAP §29, étape 5).",),
    doc='docs/construction/architecture/WAMA_APP_CONVENTIONS.md',
    # ⚠ Cette description disait « 72 critères » : la grille en compte 89 (relevé du 2026-09-11).
    # Trouvé par la 1ʳᵉ doc dérivée (`docs/dev/registres.md`), qui la publie telle quelle — un
    # chiffre figé dans une chaîne ne se confronte à rien. Il sort ; le compte vit dans la grille.
    description="Le catalogue lui-même est déclaré en code — rien à y actualiser. Ce qui "
                "s'actualise est la GRILLE : ses critères re-mesurés par analyse du code.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# FONCTIONS — registre en mémoire, peuplé par import au `ready()` de chaque monde
# ──────────────────────────────────────────────────────────────────────────────────────────────

def _forget_module(module_name: str) -> None:
    """Désimporte VRAIMENT un module — `sys.modules` **et** l'attribut du paquet parent.

    ⚠ Retirer de `sys.modules` seul ne suffit pas, et l'oublier produit un bug qui ne se voit qu'à
    la deuxième actualisation : `from . import X` interroge d'abord l'ATTRIBUT du paquet parent.
    Tant qu'il pointe sur l'ancien module, l'import est court-circuité — le fichier réécrit n'est
    jamais relu et ses fonctions n'apparaissent pas. Mesuré : le test « ajoutée à chaud » passait
    seul et échouait après le test « supprimée à chaud ».
    """
    import sys
    sys.modules.pop(module_name, None)
    parent, _, feuille = module_name.rpartition('.')
    mod_parent = sys.modules.get(parent) if parent else None
    if mod_parent is not None and hasattr(mod_parent, feuille):
        try:
            delattr(mod_parent, feuille)
        except AttributeError:
            pass


def _refresh_functions() -> RefreshResult:
    """Re-déclare le catalogue de fonctions en RECHARGEANT les modules déclarants.

    ⚠ `load_all()` ne suffit pas et c'est le piège : `importlib.import_module` rend le module
    DÉJÀ importé, donc une fonction ajoutée pendant que le serveur tourne reste invisible. Il faut
    `reload`. Mais `register()` lève sur clé dupliquée — recharger sans vider ferait donc échouer
    le premier module rechargé.

    D'où la séquence : instantané → purge → rechargement → restauration si quoi que ce soit casse.
    Un catalogue à moitié rechargé serait pire que pas de rechargement du tout.
    """
    import importlib
    import os
    import sys
    from django.apps import apps as django_apps
    from .catalog.function_catalog import FUNCTION_CATALOG, MODULES_DECLARANTS, load_all

    # ⚠ SANS ceci, un fichier CRÉÉ pendant que le serveur tourne reste invisible : le chercheur de
    # modules garde en cache le listing du répertoire, et `from . import nouveau` échoue ou ne fait
    # rien. C'est la condition documentée pour importer du code apparu après le démarrage — et le
    # cas exact que cette actualisation existe pour couvrir.
    importlib.invalidate_caches()

    avant = dict(FUNCTION_CATALOG)
    modules = [f'{c.name}.{m}' for c in django_apps.get_app_configs()
               for m in MODULES_DECLARANTS if f'{c.name}.{m}' in sys.modules]
    FUNCTION_CATALOG.clear()
    disparus = 0
    try:
        for module_name in modules:
            # Recharger le paquet déclarant ne recharge pas ses sous-modules : ce sont eux qui
            # portent les `register()`. On les recharge donc en profondeur, parents d'abord.
            for sous in sorted(m for m in list(sys.modules)
                               if m == module_name or m.startswith(module_name + '.')):
                mod = sys.modules.get(sous)
                if mod is None:
                    continue
                source = getattr(mod, '__file__', None)
                if source and not os.path.exists(source):
                    # ⚠ Fichier SUPPRIMÉ pendant que le serveur tourne. Le recharger lève, et une
                    # levée ici restaurerait l'instantané — donc les fonctions du fichier effacé
                    # survivraient à leur propre suppression.
                    _forget_module(sous)
                    disparus += 1
                    continue
                importlib.reload(mod)
        # `rescan` : le balayage est mémorisé depuis le 2026-10-18 ; sans lui, un module
        # déclarant créé à chaud ne serait plus cherché.
        load_all(rescan=True)
    except Exception:
        FUNCTION_CATALOG.clear()
        FUNCTION_CATALOG.update(avant)
        raise

    apres = dict(FUNCTION_CATALOG)
    added = len(set(apres) - set(avant))
    removed = len(set(avant) - set(apres))
    messages = [f"{len(modules)} module(s) déclarant(s) rechargé(s)"]
    if disparus:
        messages.append(f"{disparus} module(s) dont le fichier a disparu, retiré(s)")
    return RefreshResult(ok=True, added=added, removed=removed,
                    updated=len(set(apres) & set(avant)), total=len(apres),
                    messages=tuple(messages))


def _count_functions() -> int:
    from .catalog.function_catalog import FUNCTION_CATALOG
    return len(FUNCTION_CATALOG)


def _entries_functions() -> dict:
    """Les `FunctionSpec` par clé, adressables par une balise de doc (`fact_tags`)."""
    from .catalog.function_catalog import FUNCTION_CATALOG
    return FUNCTION_CATALOG


def _function_app(key: str) -> str:
    """L'app qui porte la fonction du code `key` (`function_catalog.spec_app`), '' si inconnue."""
    from .catalog.function_catalog import get, load_all, spec_app
    load_all()
    spec = get(key)
    return spec_app(spec) if spec is not None else ''


register(Registry(
    key='functions', label='Fonctions de traitement', nature=REDECLARATION,
    source="`apps.py:ready()` de chaque monde — `wama_data`, `wama_lab.cam_analyzer`…",
    refresh=_refresh_functions, count=_count_functions, entries=_entries_functions,
    url_name='model_manager:functions_catalog', manifest_kind='function',
    # Une fonction d'UTILISATEUR porte propriétaire et portée sur sa ligne ; une fonction du CODE
    # n'a pas d'auteur à elle, elle suit l'app qui la porte — système dans une app réelle, à son
    # créateur dans une jumelle (`ROADMAP §29` étape 4).
    provenance=MIXED, owner_model='common.UserFunction', owner_key='key',
    element_app=_function_app, access_kind='function',
    # Ses gestes (`services/user_functions`, 2026-12-08) : partagée par la MODALE commune, personne
    # comprise, retirée par son auteur ou un administrateur ; jamais promue (propriétaire obligatoire).
    gestures='wama.common.services.user_functions', share_modes=('read',),
    protection=('locked',),
    doc='docs/construction/mondes/WAMA_DATA_FUNCTION_CARDS.md',
    description="Recharge les modules qui déclarent des `FunctionSpec`. Rend visibles les "
                "fonctions ajoutées pendant que le serveur tourne, sans redémarrage.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# NŒUDS INTÉGRÉS DU PIPELINE — cards d'entrée et de sortie, déclarées par leur monde (R2)
# ──────────────────────────────────────────────────────────────────────────────────────────────

def _refresh_pipeline_nodes() -> RefreshResult:
    """Re-déclare les nœuds intégrés en RECHARGEANT les modules qui les ont inscrits (lus sur le
    registre lui-même : le module de l'exécuteur de chaque nœud), puis en rebalayant les modules
    déclarants — un monde qui inscrit un nœud depuis un module créé à chaud est ainsi trouvé.
    Même séquence que les fonctions : instantané, purge, rechargement, restauration sur échec."""
    import importlib
    import sys
    from .catalog.function_catalog import load_all
    from .manifests.builtin.pipeline import BUILTIN_NODES
    importlib.invalidate_caches()
    before = dict(BUILTIN_NODES)
    modules = sorted({node.run.__module__ for node in before.values()})
    BUILTIN_NODES.clear()
    try:
        for name in modules:
            if name in sys.modules:
                importlib.reload(sys.modules[name])
        load_all(rescan=True)
    except Exception:
        BUILTIN_NODES.clear()
        BUILTIN_NODES.update(before)
        raise
    after = dict(BUILTIN_NODES)
    return RefreshResult(ok=True, added=len(set(after) - set(before)),
                         removed=len(set(before) - set(after)),
                         updated=len(set(after) & set(before)), total=len(after),
                         messages=(f"{len(modules)} module(s) déclarant(s) rechargé(s)",))


def _entries_pipeline_nodes() -> dict:
    from .manifests.builtin.pipeline import builtin_nodes
    return builtin_nodes()


register(Registry(
    key='pipeline_nodes', label='Nœuds intégrés du pipeline', nature=REDECLARATION,
    source="le module déclarant de chaque monde — le Studio (texte, médiathèque, jeu de données, "
           "sortie), `wama_data` (base connectée, export)…",
    refresh=_refresh_pipeline_nodes, count=lambda: len(_entries_pipeline_nodes()),
    # Sa page (2026-12-30, `services/registry_pages`) ; la palette du Studio les pose.
    entries=_entries_pipeline_nodes, manifest_kind='pipeline', url_name='common:pipeline_nodes_catalog',
    # Déclarés par le code des mondes : système (ROADMAP §29). Un nœud créé par un utilisateur
    # serait `to_carry`, au budget du test de provenance.
    provenance=SYSTEM,
    doc='docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
    description="Les cards d'ENTRÉE et de SORTIE d'un pipeline (ni l'une ni l'autre n'est un "
                "process), chacune déclarée UNE fois par son monde : rôle, libellé, ports, réglages "
                "`Param` et exécuteur. La palette du Studio, son inspecteur, la validation au "
                "lancement et l'exécuteur les lisent ici (ROUTE §10.6 3.3bis, R2).",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# PIPELINES — ceux que les apps déclarent (système) et ceux qu'un compte enregistre au Studio
# (2026-12-08, étape 3 de l'ordre de travail de `WAMA_COLLABORATION §4.8`)
# ──────────────────────────────────────────────────────────────────────────────────────────────

def _entries_pipelines() -> dict:
    """Les pipelines DÉCLARÉS par les apps (`register_pipeline_source`), par clé — leur manifeste."""
    from .manifests.builtin.pipeline import PIPELINE_SOURCES, registered_pipeline_keys
    return {key: PIPELINE_SOURCES[key]() for key in registered_pipeline_keys()}


def _count_pipelines() -> int:
    """Les pipelines déclarés en code et ceux que les comptes ont enregistrés au Studio."""
    from django.apps import apps

    from .manifests.builtin.pipeline import registered_pipeline_keys
    return len(registered_pipeline_keys()) + apps.get_model('studio', 'StudioPipeline').objects.count()


register(Registry(
    key='pipelines', label='Pipelines', nature=DERIVED,
    source="les pipelines que chaque monde déclare en code (`register_pipeline_source` : système) et "
           "ceux qu'un compte enregistre au Studio (`studio.StudioPipeline` : un auteur et une portée)",
    count=_count_pipelines, entries=_entries_pipelines,
    # Sa page est au Studio : elle s'ouvre à qui ouvre le Studio (`refused_app`, par le chemin).
    url_name='studio:pipelines_catalog', permission='auth',
    # Un pipeline enregistré est un objet de TRAVAIL (`user`, comme une card — `ROADMAP §29` étape
    # 4) : partagé par la MODALE commune, personne comprise, retiré par son auteur ou un administrateur (D4) ; jamais promu,
    # un pipeline système est déclaré en code. Pas de `manifest_kind` : ses lignes ne sont pas la
    # projection d'un manifeste (le kind `pipeline` est celui des pipelines déclarés).
    provenance=MIXED, owner_model='studio.StudioPipeline', owner_key='name',
    # Les trois modes des cards (Fabien, 2026-12-30) : lire ses résultats, l'exécuter dans sa version, l'exécuter et le
    # changer ensemble (`user_pipelines`).
    gestures='wama.studio.services.user_pipelines', share_modes=('read', 'fork', 'collaborate'),
    protection=('locked',),
    doc='docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
    description="Les chaînes de traitement de WAMA, tous mondes confondus : celles que les apps "
                "déclarent (système, ouvertes au Studio pour être vues) et celles qu'un compte "
                "enregistre au Studio, privées à leur naissance, qu'il partage ou retire. Une app "
                "fermée au compte ferme le pipeline qui la fait tourner.",
))


def _count_discussions() -> int:
    from .services.conversation_store import discussion_rows, listed
    return listed(discussion_rows()).count()


register(Registry(
    key='discussions', label='Discussions', nature=DERIVED,
    source="Lignes `common.Conversation` nées au navigateur ou en message privé d'un canal (un "
           "auteur et une portée) — celles du menu du chat",
    count=_count_discussions,
    # Sa page est celle où CHAQUE compte gère les siennes : ouverte à tout compte connecté,
    # quelle que soit la politique d'accès des Registres (comme les touches d'une brique).
    url_name='common:discussions_catalog', permission='auth', account_page=True,
    # Une discussion est un objet de TRAVAIL (`user`, comme un pipeline enregistré) : elle se lit par
    # `listable_by` (l'administrateur n'y voit pas tout), se PARTAGE en lecture par la modale commune
    # (décision de Fabien du 2026-12-23), se retire par son auteur ou un administrateur (D4) ; jamais
    # promue. Clé : son titre (`pk` tranche entre deux du même nom, `manage_registry_entry`).
    provenance=OWNED, owner_model='common.Conversation', owner_key='title',
    gestures='wama.common.services.user_discussions', share_modes=('read',),
    protection=('locked', 'sensitive'),
    when_account_closes=ASKED,                 # une conversation : personne d'autre ne la lit sans qu'on le demande
    doc='docs/construction/suivi/ROADMAP.md',
    description="Vos discussions avec l'assistant, celles que le menu du chat reprend d'un lieu à "
                "l'autre : les renommer, les supprimer, les reprendre, et les partager en lecture — "
                "à une unité, un projet, tous, ou une personne, qui les lit sans y écrire.",
))


def _count_binders() -> int:
    from .models import Binder
    return Binder.objects.count()


# Partager un classeur partage ce qu'il CONTIENT (Fabien, 2026-12-24 ; `WAMA_COLLABORATION §4.9`, étape 3) :
# la modale commune et tous ses circuits visent la ligne du classeur, les crochets de contenu du module de
# gestes font suivre ses éléments.
register(Registry(
    key='binders', label='Classeurs', nature=DERIVED,
    adds=('binder', 'project'),
    source="Lignes `common.Binder` (un auteur) et leurs liens d'appartenance (`common.BinderEntry`)",
    count=_count_binders,
    url_name='common:binders', permission='auth', account_page=True,
    provenance=OWNED, owner_model='common.Binder', owner_key='name',
    when_account_closes=FOLLOWS,
    gestures='wama.common.services.binder_sharing', share_modes=('read', 'fork', 'collaborate'),
    protection=('locked', 'sensitive'),
    doc='docs/construction/exploitation/WAMA_COLLABORATION.md',
    description="Vos classeurs : ranger des cards, des lots et des éléments de toute famille — jeux de "
                "données, fonctions, discussions — sans les déplacer. Un élément peut être dans plusieurs "
                "classeurs ; l'en retirer, ou supprimer le classeur, ne le supprime jamais. Partager un "
                "classeur partage ce qu'il contient et qui est à vous.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# SKILLS DE PROMPT — fichiers `.md` sur disque, lus avec cache
# ──────────────────────────────────────────────────────────────────────────────────────────────

def _refresh_skills() -> RefreshResult:
    """⚠ `removed` compte les entrées perdues par le REGISTRE, jamais les lignes de cache vidées.

    Première version : elle rendait `removed = len(cache)`, donc « 10 retirés » à chaque passage
    alors qu'aucun skill ne disparaissait — un compte-rendu qui alarme sans raison. Trouvé par le
    contrôle générique d'idempotence, pas à la lecture : les deux passages rendaient le même
    chiffre, ce qui ressemblait à un résultat stable.
    """
    from .services import skills_catalog
    from .utils import prompt_skills
    avant = set(skills_catalog.entries())
    vidées = len(prompt_skills._cache)
    prompt_skills._cache.clear()
    apres = set(skills_catalog.entries())
    return RefreshResult(ok=True, added=len(apres - avant), removed=len(avant - apres),
                    updated=len(apres & avant), total=len(apres),
                    messages=(f"cache vidé ({vidées} entrée(s)) — fichiers relus à la demande",))


def _entries_skills() -> dict:
    from .services import skills_catalog
    return skills_catalog.entries()


def _count_skills() -> int:
    return len(_entries_skills())


def _file_skill_names() -> list:
    from .utils import prompt_skills
    return prompt_skills.file_skill_names()


register(Registry(
    # Les CINQ familles depuis le 2026-12-01 (décision de Fabien : « les skills de dev entrent
    # dans le registre des skills ») — il ne comptait que les skills de prompt, quand sa page
    # montrait les cinq. Les lignes d'auteur (`PromptSkill`) restent des skills de PROMPT : c'est
    # la seule famille qu'un compte écrit, d'où `in_code` lu sur leurs seuls fichiers.
    key='skills', label='Skills', nature=REDECLARATION,
    adds=('skill',),
    source="Fichiers `wama/common/prompt_skills/*.md` (skills de prompt et compétences de "
           "l'assistant, système) et lignes `common.PromptSkill` (un auteur et une portée ; "
           "système une fois promues), consignes des rôles `wama-dev-ai/prompts/*.txt`, skills "
           "de développement `.claude/skills/*/SKILL.md`",
    refresh=_refresh_skills, count=_count_skills, entries=_entries_skills,
    permission='auth', on_startup=False,
    # Sa page, enfin (27/08). Il était le seul registre de la carte à n'en désigner aucune :
    # le catalogue n'était lisible que par l'assistant et wama-dev-ai.
    url_name='common:skills_catalog',
    # Les fichiers du dépôt sont système ; un skill d'utilisateur a sa ligne `PromptSkill`
    # (`ROADMAP §29`, 2026-10-20). Une ligne peut porter le nom d'un fichier : `in_code` le dit.
    provenance=MIXED, owner_model='common.PromptSkill', owner_key='name',
    gestures='wama.common.services.user_skills',
    # Partagé par la MODALE commune, personne comprise (D1, 2026-12-07, `WAMA_COLLABORATION §4.8`).
    share_modes=('read',), protection=('locked',),
    in_code=lambda name: name in _file_skill_names(), access_kind='skill',
    doc='docs/construction/ia/WAMA_LLM.md',
    description="Les consignes données aux modèles, en cinq familles selon QUI les choisit : le "
                "code de WAMA (enrichissement d'un prompt, compétence de l'assistant, repli, rôle "
                "de wama-dev-ai) ou un agent sur leur description (skills de développement, que "
                "Claude Code et l'assistant d'un développeur lisent par leur nom). Actualiser "
                "vide le cache de lecture : un `.md` modifié à chaud est repris sans redémarrage. "
                "Sans effet de bord partagé, donc ouvert aux développeurs.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# PRONONCIATIONS et MOTS-CLÉS DE PROMPT — deux listes de TERMES à auteur (2026-10-27)
# ──────────────────────────────────────────────────────────────────────────────────────────────
# Fabien, le jour du lexique : « Est-ce que ce genre de liste a sa place parmi les registres ? […]
# dans l'idée de ce qu'on a fait pour les mots-clés ? » — puis « lance-le, et aligne aussi les
# mots-clés ». Les deux suivent la route des skills (`ROADMAP §29`) : système, et lignes d'auteur.

def _count_pronunciations() -> int:
    from .services.user_pronunciations import system_entries
    from .models import Pronunciation
    return len(system_entries()) + Pronunciation.objects.count()


def _entries_pronunciations() -> dict:
    """Les entrées SYSTÈME du fichier, par `langue:terme` — celles qu'une balise de doc peut citer."""
    from .services.user_pronunciations import system_entries
    return {f"{e['language']}:{e['term']}": e for e in system_entries()}


register(Registry(
    key='pronunciations', label='Prononciations', nature=DERIVED,
    adds=('pronunciation',),
    source="Fichier `wama/common/tts/pronunciations.json` (système) et lignes "
           "`common.Pronunciation` (un auteur et une portée ; système une fois promues)",
    count=_count_pronunciations, entries=_entries_pronunciations,
    permission='auth', url_name='common:pronunciations_catalog',
    # Le fichier est relu à chaque CHANGEMENT (`tts_text._file_lexicons`), par les processus web
    # comme par le service vocal : rien à actualiser, d'où DÉRIVÉ.
    provenance=MIXED, owner_model='common.Pronunciation', owner_key='term',
    gestures='wama.common.services.user_pronunciations',
    # Partagé par la MODALE commune, personne comprise (D1, 2026-12-07, `WAMA_COLLABORATION §4.8`).
    share_modes=('read',), protection=('locked',),
    in_code=lambda term: _pronunciation_in_file(term),
    doc='docs/construction/ia/WAMA_LLM.md',
    description="Comment la voix dit un terme : une orthographe à dire (tout moteur), ou des "
                "phonèmes (Kokoro). Le texte affiché n'est jamais touché. Le fichier du dépôt est "
                "le lexique système ; l'entrée d'un compte passe devant pour lui, se partage, se "
                "copie, et un administrateur la rend système.",
))


def _pronunciation_in_file(term: str) -> bool:
    from .services.user_pronunciations import in_file
    return in_file(term)


def _count_prompt_keywords() -> int:
    from wama.media_library.models import PromptKeyword
    return PromptKeyword.objects.count()


register(Registry(
    key='prompt_keywords', label='Mots-clés de prompt', nature=DERIVED,
    source="Lignes `media_library.PromptKeyword` : le tronc commun (système, `seed_prompt_keywords`) "
           "et les mots-clés d'auteur (une portée ; système une fois promus)",
    count=_count_prompt_keywords, permission='auth',
    # Sa page est l'onglet « Mots-clés » de la médiathèque, là où ils se gèrent depuis juin.
    url_name='media_library:index',
    # Ses gestes déclarés (écart 3 de `WAMA_COLLABORATION §4.8`, 2026-12-07) : l'assistant les
    # atteint (`manage_registry_entry`, le texte du mot-clé pour clé) et il se partage par la MODALE
    # commune, personne comprise (D1).
    provenance=MIXED, owner_model='media_library.PromptKeyword', owner_key='text',
    gestures='wama.media_library.keywords', share_modes=('read',),
    protection=('locked',),
    doc='docs/construction/ia/WAMA_LLM.md',
    description="Les mots-clés cliquables sous un champ-prompt (palette `WamaPromptChips`), "
                "gardés VERBATIM à l'enrichissement. Le tronc commun est système ; un mot-clé "
                "d'auteur naît privé, se partage, se copie, et un administrateur le rend système.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# SOURCES EXTERNES — la sonde est la valeur de la page (8ᵉ registre, 2026-09-01)
# ──────────────────────────────────────────────────────────────────────────────────────────────

def _refresh_external_sources() -> RefreshResult:
    """Sonde chaque source déclarée (clé posée ? joignable ?) et écrit le rapport.

    Nature `mesure`, PAS `derive` : la déclaration est bien dérivable à chaque requête, mais la
    valeur de la page est la SONDE — quatorze requêtes réseau qui n'ont rien à faire dans un
    rendu de page ni dans un worker web. D'où Celery, comme la grille de conformité.
    """
    from .external_sources import probe_all
    rapport = probe_all(write=True)
    c = rapport['counts']
    morceaux = [f"{c['reachable']} joignable(s)"]
    if c['unreachable']:
        morceaux.append(f"{c['unreachable']} injoignable(s)")
    if c['unconfigured']:
        morceaux.append(f"{c['unconfigured']} sans clé")
    return RefreshResult(ok=True, updated=c['total'], total=c['total'],
                    messages=(' · '.join(morceaux),))


def _count_external_sources() -> int:
    from .external_sources import all_sources
    return len(all_sources())


def _entries_external_sources() -> dict:
    """Les `ExternalSource` par clé — la DÉCLARATION seule, jamais le rapport de sonde (une
    balise de doc qui citerait « joignable » serait fausse le lendemain d'une coupure)."""
    from .external_sources import all_sources
    return {s.key: s for s in all_sources()}


register(Registry(
    key='external_sources', label='Sources externes', nature=MEASURE,
    source="Registre déclaratif `common/external_sources.py` + sonde réseau (clé, joignabilité)",
    refresh=_refresh_external_sources, count=_count_external_sources,
    entries=_entries_external_sources,
    url_name='common:sources_catalog',
    # La clé d'un utilisateur se pose à son profil : ce n'est pas un élément du registre.
    provenance=SYSTEM,
    doc='docs/construction/architecture/WAMA_MECANISMES.md',
    description="Sonde chaque source déclarée : clé d'API de l'instance posée ? adresse "
                "joignable (proxy UGE compris) ? Une clé de CHAQUE utilisateur (fournisseurs LLM, "
                "banques de médias) se pose sur « Mes connexions », pas ici. La déclaration, elle, ne "
                "s'actualise pas — elle vit en code, sauf un serveur MCP, qu'un administrateur "
                "peut ajouter sur la page. "
                "Réservé au staff : la sonde émet des requêtes sortantes et écrit un rapport.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# Les DÉRIVÉS — rien à actualiser, et c'est une PROPRIÉTÉ, pas un manque
# ──────────────────────────────────────────────────────────────────────────────────────────────

def _count_libraries() -> int:
    from .models import Library
    return Library.objects.count()


register(Registry(
    key='libraries', label='Librairies externes', nature=DERIVED,
    source="Registre `Library` (projeté par les manifestes) + mesure live `importlib.metadata`",
    count=_count_libraries,
    url_name='model_manager:libraries_catalog', manifest_kind='library',
    # `Library` n'a aucun propriétaire ; « privée » voudra dire « non proposée », jamais
    # « isolée » — le venv est partagé (§29).
    provenance=TO_CARRY, access_kind='library',
    missing=("Sa ligne ne garde pas qui l'a apportée.",),
    own_levels=(('system', "installée par la route, après la validation d'un administrateur"),),
    doc='docs/construction/exploitation/LICENSING.md',
    description="La page mesure l'installation réelle à CHAQUE affichage et compare au déclaré : "
                "l'écart affiché ne peut pas être périmé. Le registre lui-même s'alimente par la "
                "projection des manifestes, pas par un scan — le RÔLE d'une librairie (socle, "
                "moteur, app, brique) compris : déclaré au manifeste, jamais calculé.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# FORMATS MÉDIAS — la contrepartie qui manquait aux trois registres de formats du monde Data
# (demande de Fabien, 2026-09-17 : « ne faut-il pas une page pour consulter tous les formats
# médias pris en charge ? »).
#
# ⚠ CE N'EST PAS UN REVIREMENT SUR LA NATURE DU VOCABULAIRE. `WAMA_DATA_WORLD §9quinquies.2` a
# tranché que `MEDIA_CATEGORIES` reste une TAXONOMIE et non un registre extensible par dépôt de
# greffon — et c'est toujours vrai : côté Médias, ajouter un format, c'est ajouter la LIBRAIRIE
# qui sait le lire, puis son extension à la nature ; côté Data, c'est déposer un LECTEUR, donc du
# code qui sait faire. Ce qui change ici est la QUATRIÈME question du même critère (« l'utilisateur
# doit-il en voir l'état ? »), qui n'avait jamais été posée aux vocabulaires média. C'est la porte
# de sortie que `MEDIA_STORAGE_TIERING §9` avait elle-même écrite : « une entrée DÉRIVÉE suffira ».
#
# ⚠ PAS de distinction entrée/sortie (arbitrage Fabien) : un `.mp4` est un `.mp4` des deux côtés.
# Ce que le CONVERTER sait écrire est une facette de la nature, pas un second registre.
# ──────────────────────────────────────────────────────────────────────────────────────────────

def _count_media_formats() -> int:
    from .app_registry import media_extensions
    return sum(len(exts) for exts in media_extensions().values())


def _entries_media_formats() -> dict:
    """Une fiche par NATURE — adressable par une balise de doc (`fact_tags`)."""
    from .app_registry import CONVERTER_OUTPUT_FORMATS, media_extensions
    return {nature: {'extensions': exts,
                     'nombre': len(exts),
                     'sorties_converter': sorted(CONVERTER_OUTPUT_FORMATS.get(nature, []))}
            for nature, exts in media_extensions().items()}


register(Registry(
    key='media_formats', label='Formats médias', nature=DERIVED,
    source="`app_registry` — natures (`MEDIA_CATEGORIES`) et extensions, y compris celles qu'un "
           "MONDE pousse au démarrage (`register_category_extensions`)",
    count=_count_media_formats, entries=_entries_media_formats,
    url_name='common:media_formats_catalog', provenance=SYSTEM,
    doc='docs/construction/mondes/WAMA_DATA_WORLD.md §9quinquies',
    description="Ce que WAMA sait RECONNAÎTRE, en entrée comme en sortie — la distinction n'aurait "
                "pas de sens : un fichier a la même nature des deux côtés. La page dérive du code à "
                "chaque affichage, donc elle ne peut pas être périmée ; elle rend CONSULTABLE un "
                "vocabulaire qui reste une taxonomie, sans changer son domicile.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# PÉRIPHÉRIQUES ET CONTRÔLEURS (2026-12-30, `WAMA_VISION_COMPLET §11.4`) — UN registre pour les deux
# (Fabien, 2026-12-28 : « Oui un seul registre ») ; une fiche dit par quelle VOIE l'appareil arrive.

def _entries_devices() -> dict:
    from .devices import entries
    return entries()


register(Registry(
    key='devices', label='Périphériques et contrôleurs', nature=DERIVED,
    source="`common/devices.py` (ce qu'un navigateur tient) et les appareils qu'un MONDE pousse au démarrage "
           "(`register_way`, `register_device`)",
    count=lambda: len(_entries_devices()), entries=_entries_devices,
    permission='auth', provenance=SYSTEM, url_name='common:devices_catalog',
    doc='docs/construction/mondes/WAMA_VISION_COMPLET.md §11.4',
    description="Ce que WAMA enregistre ou laisse commander, et par quelle voie ses données arrivent. Le pilote "
                "d'un appareil s'installe sur le PC où il est branché, jamais dans WAMA : un appareil de plus est "
                "une ligne, une voie de plus est du code.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# ENTRÉES DES CARDS — le vocabulaire des ports rendu CONSULTABLE (décision de Fabien, 2026-12-02).
#
# Même geste que `media_formats`, pour la même raison : `INPUT_TYPES` est un VOCABULAIRE à domicile
# unique (`app_modes.py` ; critère de `WAMA_DATA_WORLD §9quinquies.2` — un jeton n'apporte que des
# mots, ses lecteurs sont génériques), que `MEDIA_STORAGE_TIERING §9` rangeait déjà dans cette
# famille en prévoyant « une entrée DÉRIVÉE » le jour où il mériterait une page. Rien ne s'y AJOUTE
# à la main : un jeton neuf se déclare dans le code, sur décision — un registre à ajout manuel
# serait un second domicile, et contournerait le refus d'un jeton inconnu (`builtin/model.py`).
# ──────────────────────────────────────────────────────────────────────────────────────────────

def _entries_input_ports() -> dict:
    """Une fiche par JETON — adressable par une balise de doc (`fact_tags`)."""
    from .utils.app_modes import INPUT_TYPES
    return {token: {'label': spec.get('label', ''), 'group': spec.get('port', ''),
                    'kind': spec.get('kind', ''), 'accept': spec.get('accept', ''),
                    'multi': bool(spec.get('multi')), 'description': spec.get('description', '')}
            for token, spec in INPUT_TYPES.items()}


register(Registry(
    key='input_ports', label='Entrées des cards', nature=DERIVED,
    source="`app_modes.INPUT_TYPES` — les jetons d'entrée (un RÔLE × une NATURE de média), et "
           "leurs rôles (`catalog/function_catalog.INPUT_GROUPS`)",
    count=lambda: len(_entries_input_ports()), entries=_entries_input_ports,
    url_name='common:input_ports_catalog', provenance=SYSTEM,
    doc='docs/construction/ui/INPUT_MODEL_MATCHING.md',
    description="Ce qu'une card peut RECEVOIR : chaque entrée dit son rôle (ce que le fichier FAIT "
                "— travail, référence, consigne) et sa nature (ce qu'il EST). Une app offre les "
                "entrées que ses modèles déclarent, plus celles qu'une de ses capacités ouvre. "
                "La page dérive du code à chaque affichage ; "
                "le vocabulaire reste fermé, à domicile unique — une entrée neuve se déclare dans "
                "le code, sur décision.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# JEUX DE DONNÉES (2026-12-04, décision de Fabien) — UNE page pour les jeux d'expérimentation,
# d'entraînement et d'évaluation, première pièce de la datathèque (`WAMA_DATA_WORLD` point G). La
# source est le manifeste `dataset`, autoré : ce registre le LIT, il ne tient aucune table. Le lien
# `manifest_kind='dataset'` est ici, et non plus aux lecteurs du monde Data : le registre d'un kind
# est celui qui en LISTE les éléments, un lecteur n'est pas un jeu.
# MIXTE depuis le 2026-12-05 (Fabien : « un registre commun avec distinction des niveaux comme les
# skills, la prononciation ») : le corpus du dépôt est le système, le jeu d'un compte est un
# manifeste EN BASE, à son auteur (`services/user_datasets`) — sur la même page, que tout compte lit.

def _entries_datasets() -> dict:
    """Les jeux SYSTÈME, par clé — ceux qu'une balise de doc peut citer."""
    from .services.datasets import cards
    return {c['key']: {k: c[k] for k in ('name', 'version', 'license', 'uses', 'location', 'description')}
            for c in cards(report={})}


def _count_datasets() -> int:
    from .models import Manifest
    from .services.datasets import manifests
    corpus = manifests()
    return len(corpus) + Manifest.objects.filter(manifest_kind='dataset').exclude(key__in=corpus).count()


register(Registry(
    key='datasets', label='Jeux de données', nature=DERIVED,
    adds=('dataset',),
    source="`manifests/datasets/` (système, un manifeste `dataset` par jeu, écrit à la main) et "
           "manifestes `dataset` en base (`common.Manifest` : un auteur et une portée ; au corpus une "
           "fois promus) ; les jeux eux-mêmes restent où ils sont (partage du labo, dépôts publics)",
    count=_count_datasets, entries=_entries_datasets,
    permission='auth', url_name='common:datasets_catalog', manifest_kind='dataset',
    # Un compte y dépose ses jeux : tout compte connecté lit la page, quelle que soit la politique
    # d'accès des Registres (8 comptes actifs sur 18 ne l'ont pas, mesuré le 2026-12-04).
    account_page=True,
    provenance=MIXED, owner_model='common.Manifest', owner_key='key',
    gestures='wama.common.services.user_datasets',
    # Partagé par la MODALE commune, personne comprise (D1, 2026-12-07, `WAMA_COLLABORATION §4.8`).
    share_modes=('read',), protection=('locked', 'sensitive'),
    doc='docs/construction/ia/WAMA_APPRENTISSAGE.md §8quater',
    description="Ce que WAMA sait NOMMER comme jeu de données : d'où il vient, sa licence, à quoi sert "
                "chaque découpage, ce dont il est fait, les modèles qui l'ont vu à l'entraînement. Les "
                "manifestes du dépôt sont le système ; un compte dépose les siens, privés à leur "
                "naissance, les partage, et un administrateur les rend système. WAMA n'en stocke "
                "aucune donnée.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# MESURES (2026-12-19, `WAMA_QUALITE §10.13`) — les ensembles d'évaluation DÉJÀ mesurés (lots du
# compte d'évaluation, bancs rangés), par TÂCHE, et ce qui y manque. Dérivé des mesures elles-mêmes
# (`ResultEvaluation`) : le catalogue `common/catalog/measures.py` les lit, il ne tient aucune table.
# ──────────────────────────────────────────────────────────────────────────────────────────────

def _entries_measures() -> dict:
    from .catalog.measures import entries
    return entries()


register(Registry(
    key='measures', label='Mesures internes', nature=DERIVED,
    source="Les mesures rangées (`ResultEvaluation`) : lots d'évaluation du compte d'évaluation et "
           "bancs du model manager, chacun relié à la tâche des modèles qu'il a mesurés",
    count=lambda: len(_entries_measures()), entries=_entries_measures,
    provenance=SYSTEM, url_name='common:measures_catalog',
    doc='docs/construction/ia/WAMA_QUALITE.md §10.13',
    description="Ce que WAMA mesure elle-même, par tâche : chaque lot d'évaluation et chaque banc "
                "déjà passés, et les modèles installés qui n'y sont pas encore. Un modèle installé "
                "y entre de lui-même : une card de plus dans les lots, un passage de plus des bancs.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# LANGUES (2026-12-21, décision de Fabien : « faut-il ajouter un registre des langues, sinon où
# suivre ça ? ») — la réunion, MESURÉE, des langues que déclarent les modèles (par tâche), qu'offrent
# les selects de langue des apps, et que le banc de traduction a notées par paire. Dérivé : aucune
# table, `common/catalog/languages.py` lit les trois sources à chaque affichage.
# ──────────────────────────────────────────────────────────────────────────────────────────────

def _entries_languages() -> dict:
    from .catalog.languages import entries
    return entries()


register(Registry(
    key='languages', label='Langues', nature=DERIVED,
    source="Le catalogue des modèles (`capabilities['languages']`, par tâche), les selects de langue "
           "des schémas d'app, et les paires notées par le banc de traduction (`ResultEvaluation`)",
    count=lambda: len(_entries_languages()), entries=_entries_languages,
    permission='auth', provenance=SYSTEM, url_name='common:languages_catalog',
    doc='docs/construction/ia/WAMA_QUALITE.md §10.13',
    description="Les langues que WAMA sert : pour chacune, son nom (en français et dans la langue "
                "elle-même), les modèles qui la déclarent et leurs tâches — ici ceux de tous "
                "(système et publics), la page et l'outil y ajoutant ceux du compte, jamais le "
                "modèle privé d'un autre —, les réglages des apps qui l'offrent, le choix "
                "offert au compte, et les paires de traduction déjà notées. Une "
                "langue qu'une app offre sans paire notée est à mesurer : c'est ce tableau qui dit "
                "où l'évaluation de la traduction doit aller. Les modèles qui lisent ou écrivent du "
                "texte sans déclarer de langue n'y paraissent pas : leur nombre, par tâche, se lit à "
                "part (`catalog.languages.undeclared`) — un modèle qui ne touche pas au texte "
                "(détection, agrandissement…) n'a pas de langue à déclarer.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# BRIQUES UI (2026-10-10, ouverture du chantier SURFACES) — décision de Fabien : un CATALOGUE des
# briques (« consulter ce qui existe »), pas une ressource de la médiathèque. Universelles :
# Médias, Data, Lab, Studio. Le Studio lira la même liste pour sa palette de diagramme.

def _ui_bricks():
    from wama.common.surfaces import BRICKS, load_all
    load_all()
    return BRICKS


register(Registry(
    key='ui_bricks', label='Briques UI', nature=DERIVED,
    source="`common/surfaces.py` — briques déclarées (ce qu'elles consomment, émettent, leur "
           "script) ; les surfaces des apps les composent, ou une page d'app les monte (card "
           "d'entrée, inspecteur, visionneuse)",
    count=lambda: len(_ui_bricks()),
    entries=lambda: {key: brick.to_dict() for key, brick in _ui_bricks().items()},
    url_name='common:ui_bricks_catalog',
    # Chacun y règle SES touches, brique par brique (`WAMA_VOLETS §3-ter`).
    account_page=True,
    # Les briques du code sont système ; une brique d'utilisateur (écrite dans sa jumelle) n'a
    # encore aucun lieu (§29, étape 5).
    provenance=TO_CARRY, own_levels=(('system', 'écrite dans le code de WAMA'),),
    missing=("Un compte n'en apporte pas encore : une brique écrite dans une app du bac à sable n'a aucun lieu "
             "(ROADMAP §29, étape 5).",),
    doc='docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b',
    description="Les briques dont une page se COMPOSE — une surface d'édition (déplaçables, "
                "redimensionnables) ou la page d'une app —, communes à tous les mondes. Déclarées "
                "par le code : la liste ne peut pas être périmée, il n'y a rien à actualiser.",
))


def _page_layouts():
    from wama.common.models import PageLayout
    return PageLayout.objects.filter(owner__isnull=True)


register(Registry(
    key='page_layouts', label='Agencements de page', nature=DERIVED,
    source="La disposition déclarée par le code de chaque page (`common/surfaces.py`, "
           "`utils/volet.py`) ; les agencements validés sur les lignes `PageLayout`",
    count=lambda: _page_layouts().count(),
    entries=lambda: {f'{i.page}#{i.pk}': {'page': i.page, 'name': i.name,
                                          'source': i.source} for i in _page_layouts()},
    url_name='common:page_layouts_catalog',
    # Les dispositions DÉCLARÉES sont système ; un agencement tiré d'une page qu'un compte a
    # disposée a un auteur et une portée, système une fois validé par un administrateur
    # (`WAMA_VOLETS §3-ter`, décision du 2026-12-06 ; `ROADMAP §29`).
    provenance=MIXED, owner_model='common.PageLayout', owner_key='page',
    gestures='wama.common.services.page_layouts',
    # Partagé par la MODALE commune, personne comprise (D1, 2026-12-07, `WAMA_COLLABORATION §4.8`).
    share_modes=('read',), permission='auth',
    # Tout compte dispose ses pages et propose (décision du 2026-12-06) : la page est aussi la
    # sienne, quelle que soit la politique des Registres de l'instance — comme « Mes souvenirs ».
    account_page=True,
    doc='docs/construction/ui/WAMA_VOLETS.md §3-ter',
    description="L'agencement d'une page — ses briques, leurs places et tailles. Le défaut est "
                "celui que le code déclare, sauf si un agencement proposé par un compte a été "
                "validé par un administrateur : il devient le défaut de la page pour tous ceux qui "
                "ne l'ont pas agencée eux-mêmes.",
))


def _published_apps():
    from wama.common.models import PublishedApp
    return PublishedApp.objects.all()


register(Registry(
    key='published_apps', label='Applications publiées', nature=DERIVED, adds=('published_app',),
    source="Lignes `PublishedApp` : l'app, l'adresse, les agencements et le thème relevés à la publication",
    count=lambda: _published_apps().count(),
    entries=lambda: {row.slug: {'name': row.name, 'app': row.app} for row in _published_apps()},
    url_name='common:published_apps_catalog', permission='auth', account_page=True,
    # À son auteur, jamais système (`published_apps.promote`) ; la partager ouvre l'app en lecture, donc un seul mode.
    provenance=OWNED, owner_model='common.PublishedApp', owner_key='slug',
    gestures='wama.common.services.published_apps', share_modes=('read',),
    when_account_closes=FOLLOWS,
    doc='docs/construction/ui/WAMA_VOLETS.md §3-ter',
    description="Une application finalisée, seule à sa propre adresse, sans les menus de WAMA : son agencement et son "
                "thème sont figés pour ses utilisateurs, son auteur les déverrouille. La partager donne le droit de "
                "l'utiliser, quel que soit le profil de qui la reçoit.",
))


def _themes():
    from wama.common.themes import THEMES
    return THEMES


register(Registry(
    key='themes', label='Thèmes', nature=DERIVED,
    adds=('theme',),
    source="`common/themes.py` — les thèmes déclarés ; leurs valeurs dans `common/css/wama-theme.css`",
    count=lambda: len(_themes()),
    entries=lambda: {t.key: t.to_dict() for t in _themes()},
    # Les thèmes DÉCLARÉS sont système ; un thème tiré d'une CHARTE a un auteur et une portée sur
    # sa ligne `UserTheme`, système une fois promu par un admin (`ROADMAP §28` étape 7, §29).
    provenance=MIXED, owner_model='common.UserTheme', owner_key='name',
    # Sa page et ses gestes déclarés (écart 3 de `WAMA_COLLABORATION §4.8`, 2026-12-07) : ils
    # vivaient dans la vue du Profil. Il se partage par la MODALE commune, personne comprise (D1).
    url_name='common:themes_catalog', permission='auth',
    gestures='wama.common.services.user_themes', share_modes=('read',),
    # Chacun choisit son thème et importe sa charte : la page est aussi la sienne.
    account_page=True,
    doc='docs/construction/suivi/ROADMAP.md §28',
    description="Les thèmes que WAMA sait poser sur une page. Un thème est un jeu de TOKENS (un "
                "composant lit `var(--wama-…)`, il n'écrit plus de couleur) et le mode de Bootstrap "
                "qu'il prend pour base. Le scénario de contraste mesure chaque thème de cette liste. "
                "Un thème de CHARTE (lue au Profil) n'en garde que les graines, sur sa ligne.",
))


register(Registry(
    key='licenses', label='Licences', nature=DERIVED,
    source="Agrégation de `AIModel`, `Library`, médias, des conditions d'usage des services "
           "distants (`external_sources`), des distributions installées hors registre et des "
           "`requires` des manifestes d'app",
    url_name='common:licenses_catalog', provenance=AGGREGATE,
    doc='docs/construction/exploitation/LICENSING.md',
    description="Vue transversale sans registre propre — « une page qui DÉRIVE ne peut pas "
                "diverger de ses sources ». Un bouton d'actualisation y serait un mensonge : "
                "actualiser les licences, c'est actualiser modèles et librairies.",
))


register(Registry(
    key='rag', label='Mon RAG', nature=DERIVED,
    adds=('rag',),
    source="Ce que l'utilisateur a confié au RAG (`common/memory/`, Postgres + pgvector)",
    url_name='common:rag', permission='auth',
    # Comme « Mes souvenirs » : ce que le compte a confié, et ce qu'on lui PARTAGE (la notification y
    # mène) — lu par tout compte connecté, quelle que soit la politique des Registres (décision de
    # Fabien, 2026-12-04).
    account_page=True,
    provenance=OWNED, owner_model='common.RagDocument', access_kind='rag_scope',
    when_account_closes=FOLLOWS,
    # Un document se partage par la modale des cards (2026-12-01) : en lecture, jusqu'au projet,
    # et à l'unité PRINCIPALE seule — décision de Fabien le jour même : « on peut les laisser
    # fermés tant qu'on n'a pas l'usage » (`WAMA_VISION_COMPLET §5.5`, §12 règle 2). Le PUBLIC
    # ouvrirait le rappel de tous les comptes au texte d'un seul ; une unité ancêtre, celui de
    # toute une université. À une PERSONNE, il est PROPOSÉ et n'entre dans son rappel qu'après
    # son accord (« une notification avec acceptation »).
    share_modes=('read',), share_scopes=('private', 'unit', 'project'), share_main_unit_only=True,
    share_needs_acceptance=True, protection=('locked', 'sensitive'),
    doc='docs/construction/ia/WAMA_MEMORY.md',
    description="Liste ce que CE compte a ajouté, lu en base à chaque affichage. L'entrée au RAG "
                "est un geste explicite : rien ne s'y ajoute par balayage, donc rien à réconcilier.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# SOUVENIRS — le JUMEAU manquant du RAG (13ᵉ registre, 2026-09-09)
#
# `MemoryItem` et `RagChunk` héritent des MÊMES `Embedded` + `ScopedVisibility` et partagent UN
# seul `recall()`. Le fragment avait sa page et son entrée ici ; le souvenir n'avait NI l'une NI
# l'autre — son seul accès était `memory_recall` (tool_api), c'est-à-dire l'assistant en langage
# naturel. Personne ne pouvait LISTER ses souvenirs.
#
# Deux jumeaux aux surfaces asymétriques finissent par se lire comme deux natures différentes,
# ce qui est faux. Et l'absence de surface a un coût mesuré : la gouvernance (`WAMA_MEMORY §6`)
# EXIGE une validation humaine, mais 25 souvenirs importés de `memory.json` attendaient sans
# qu'aucun écran ne les montre. Une file de revue illisible n'est pas une garde.
#
# ⚠ Pas de `count` : comme `rag`, la page est PAR UTILISATEUR — un total global ne voudrait rien
# dire sur la carte des registres.
# ──────────────────────────────────────────────────────────────────────────────────────────────

register(Registry(
    key='memories', label='Mes souvenirs', nature=DERIVED,
    source="`MemoryItem` (`common/memory/`, Postgres + pgvector) — le jumeau du fragment RAG",
    url_name='common:memories', permission='auth',
    # La page où un compte VALIDE son souvenir privé (`store.review_queue`, E1 — décision de
    # Fabien du 2026-11-25) : tout compte connecté la lit. Mesuré au navigateur le 2026-11-29 :
    # rangée sous le droit des Registres, que l'instance garde à un rôle, elle renvoyait à
    # l'accueil 8 comptes actifs sur 18 — ceux-là mêmes à qui l'assistant donne son adresse.
    account_page=True,
    provenance=OWNED, owner_model='common.MemoryItem', protection=('locked', 'sensitive'),
    # Un souvenir parle DE la personne : il ne se transfère pas. Mais une manière de faire peut servir à tous : ses faits et
    # ses procédures, validés ou non, s'examinent (Fabien, 2026-12-30 ; `MemoryItem.worth_examining`).
    when_account_closes=EXAMINED,
    # Son auteur ne le partage pas seul (`store.approve`, décision du 2026-11-25).
    own_levels=(('private', 'à son auteur seul'), ('unit', "porté par un administrateur, à sa validation"),
                ('public', "porté par un administrateur, à sa validation")),
    decided=(('share', "Son auteur ne le partage pas seul : un administrateur le porte à une unité ou à tous en le validant "
                       "(décision du 2026-11-25, WAMA_MEMORY)."),),
    doc='docs/construction/ia/WAMA_MEMORY.md',
    description="Ce que WAMA retient : faits, événements, procédures. Lu en base à chaque "
                "affichage — rien à actualiser. La liste ACTIVE est exactement ce que `recall()` "
                "peut rendre (même requête, jamais une seconde vérité) ; la FILE DE REVUE des "
                "souvenirs non approuvés est celle du compte (`store.review_queue`) : ses "
                "souvenirs privés, qu'il valide lui-même ; en plus, pour un administrateur, ce "
                "qui est partagé ou porté au commun — jamais le souvenir privé d'un autre compte.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# PROMPTS — la déclaration qui manquait à la carte (14ᵉ registre, 2026-09-09)
#
# `PROMPT_TARGETS` dit QUEL champ de QUELLE app est un prompt, son KIND, son modèle cible et son
# domaine. C'est le pivot métadonnée-driven de toute la couche LLM — et il était le seul
# mécanisme de ce genre SANS surface : ni entrée, ni compteur, ni page. Il n'était que LU, par la
# page des skills, pour calculer les liens.
#
# Le déclarer ici fait de la page `skills_catalog` ce qu'elle est déjà en pratique : la vue
# « Prompts & Skills » — les DÉCLARATIONS d'un côté, les CONSIGNES de l'autre, et le lien calculé
# entre les deux (avec ses deux écarts : skill orphelin, target sans skill).
#
# Nature DERIVED : c'est un dict figé dans le code, relu à chaque import. Il n'y a rien à
# actualiser, et un bouton le prétendant serait le « bouton qui ment » que ce module combat.
# ──────────────────────────────────────────────────────────────────────────────────────────────

def _count_prompt_targets() -> int:
    """Nombre de CHAMPS-prompt déclarés, toutes apps confondues — pas le nombre d'apps."""
    from .utils.app_metadata import PROMPT_TARGETS
    return sum(len(t) for t in PROMPT_TARGETS.values())


register(Registry(
    key='prompts', label='Prompts déclarés', nature=DERIVED,
    source="`PROMPT_TARGETS` (`common/utils/app_metadata.py`) — un champ-prompt déclaré par app, "
           "avec son KIND, son modèle cible et son domaine",
    count=_count_prompt_targets,
    url_name='common:skills_catalog', permission='auth', provenance=SYSTEM,
    doc='docs/construction/ia/WAMA_LLM.md',
    description="La DÉCLARATION que la pipeline de prompts consomme : quel champ est un prompt, "
                "de quel KIND, vers quel modèle. Figé dans le code, donc toujours à jour. Partage "
                "sa page avec les skills : c'est le même écran qui montre la déclaration, la "
                "consigne, et le lien calculé entre les deux.",
))


def _count_backends() -> int:
    from .services.backend_inventory import count
    return count()


# ⚠ LIBELLÉ CORRIGÉ le 2026-09-09 (relevé de Fabien) : il disait « Backends (moteurs) », et le
# parenthésage valait ÉQUIVALENCE. C'est faux depuis le 2026-09-07, où le sens du lien a été
# écrit partout (`PROJECT_STATUS §backends`, « rappelé trois fois par Fabien ») :
#
#     le MODÈLE porte son moteur (`composition.runtime.engine`)
#       → le BACKEND s'en DÉRIVE (`ENGINE`, départagé par `SUPPORTED_MODELS`)
#         → l'app appelle son MODÈLE et obtient son backend.
#
# Un backend est donc **la méthode qui APPELLE un moteur**, et un moteur est une **librairie**
# (`whisper`, `diffusers`, `pyannote`…). Les confondre efface le seul objet qui porte la
# décision — le modèle — et laisse croire qu'une app « a » des moteurs.
#
# ⚠⚠ Ce libellé était CITÉ COMME AUTORITÉ dans `AGENTS.md` (« un simple LIBELLÉ tranche parfois
# la question : le registre "Backends (moteurs)" dit que WAMA ne distingue pas le backend du
# moteur »). Un libellé périmé promu en source de vérité fait trancher une question dans le
# mauvais sens — corrigé là-bas dans le même commit.
register(Registry(
    key='backends', label='Backends', nature=DERIVED,
    source="Déclarations des paquets `wama/<app>/backends/` (ROUTES/RESULT/NATURE_FIELD + "
           "classes BaseModelBackend : ENGINE, REQUIRED_PACKAGES, VRAM) recoupées "
           "au catalogue `AIModel` (source, backend_ref, composition.runtime.engine)",
    count=_count_backends,
    url_name='common:backends_catalog', permission='auth',
    # Un backend proposé par un rôle n'entre qu'après validation humaine, écrit dans le code.
    provenance=SYSTEM,
    doc='docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
    description="Le VIVIER des BACKENDS — la méthode qui appelle un moteur, jamais le moteur "
                "lui-même : le MODÈLE porte son moteur, le backend s'en DÉRIVE, et un moteur "
                "est une LIBRAIRIE. On y lit ce que chaque app sait exécuter, la nature "
                "d'entrée qui y mène, la SAVEUR de sortie (fichier/texte), les paquets requis, "
                "la VRAM et les modèles servis. Les paquets se MESURENT dans chaque "
                "environnement d'exécution : l'environnement d'un modèle se dérive de ce qu'il "
                "exige, il ne se déclare pas sur un backend (2026-12-07). Deux usages : la vision d'ensemble, "
                "et le voisinage dont le LLM de la marche B a besoin pour s'inspirer du backend "
                "le plus approchant. Dérivé à chaque affichage — un backend ajouté y apparaît "
                "sans qu'on déclare rien ici.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# DOCUMENTATION — la doc de WAMA lisible depuis WAMA (15ᵉ registre, 2026-09-11)
#
# Demande de Fabien : un accès en lecture seule à la doc depuis le menu du profil. La liste des
# docs de référence existait déjà deux fois à la main (table d'AGENTS.md, `check_docs.DOCS`) :
# ce registre ne porte PAS la sienne, il lit `docs_catalog.py`, que `check_docs` lit aussi.
#
# Nature DERIVED : les fiches sont relues sur le disque à chaque affichage (cache sur l'empreinte
# du fichier). Permission 'staff' : réservé aux administrateurs pour l'instant (décision 11/09) —
# la VUE applique `admin_required`, le même prédicat que le menu.
# ──────────────────────────────────────────────────────────────────────────────────────────────

def _count_docs() -> int:
    from .docs_catalog import DOCS
    return len(DOCS)


def _entries_docs() -> dict:
    """Les docs déclarés par clé, adressables par une balise de doc (`fact_tags`)."""
    from .docs_catalog import BY_KEY
    return BY_KEY


register(Registry(
    key='docs', label='Documentation', nature=DERIVED,
    source="Déclaration `common/docs_catalog.py` (docs de référence d'AGENTS.md), lus sur le "
           "disque à chaque affichage",
    count=_count_docs, entries=_entries_docs,
    # 'auth' depuis le 2026-09-14 : la page s'ouvre à tout compte connecté (doc utilisateur), et
    # un registre DÉRIVÉ n'a aucune actualisation à réserver. Qui lit QUOI : `visible_to`.
    url_name='common:docs_catalog', permission='auth', provenance=SYSTEM,
    doc='AGENTS.md',
    description="La doc de WAMA en lecture seule. Chaque doc déclare son AUDIENCE : la doc de "
                "CONSTRUCTION (doctrine, décisions, vision, chantiers) est écrite à la main ; la "
                "doc DÉVELOPPEUR en DÉRIVE, avec les faits des registres, écrite en `.md` par "
                "`doc_facts` — jamais rédigée en parallèle. `check_docs` dérive sa liste de la même "
                "déclaration : un doc ajouté ici est contrôlé sans rien toucher d'autre.",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# OUTILS — l'API de l'assistant, NOMMÉE (2026-11-18, `WAMA_HARNESS §9` « Plan du 2026-11-18 », A)
#
# POURQUOI. Interrogé sur lui-même (fil Discord, tour 894), l'assistant a dit « ~90 outils » : il
# l'avait lu dans la doc (`search_docs`), qui recopiait une mesure du 2026-10-28. Le registre en
# comptait 168. Un chiffre recopié se périme ; un registre DÉRIVÉ ne le peut pas. Celui-ci lit
# `TOOL_REGISTRY` — dont dérivent l'API REST v1, le serveur MCP et l'exécuteur du Studio — et
# n'écrit rien : l'effet est celui que chaque outil DÉCLARE (`tool_effect`), la famille celle de la
# trace (`tool_trace.family` : l'app qui garde l'outil, ou `transverse`), l'origine celle de l'app
# au catalogue (`sandbox.app_origin`). Une famille qui n'est pas une app du catalogue (registres,
# Studio, médiathèque, model manager) est une page du SUBSTRAT.
# ──────────────────────────────────────────────────────────────────────────────────────────────

#: L'origine d'un outil dont la famille n'est pas une app du catalogue : transverse (aucune app ne
#: le garde), ou une SURFACE hors catalogue (Studio, médiathèque, registres… — `app_registry`,
#: « une surface transversale n'entre pas dans APP_CATALOG »).
TOOL_ORIGIN_TRANSVERSE, TOOL_ORIGIN_SURFACE = 'transverse', 'surface'
#: L'outil d'un programme EXTERNE piloté par MCP (Blender… — `services/mcp_external`) : il n'est pas au
#: `TOOL_REGISTRY`, il est ce que le serveur annonçait au dernier relevé de la page « Sources ».
TOOL_ORIGIN_EXTERNAL = 'external'

#: Le libellé de chaque origine d'outil — lu par le fait `outils` (`doc_facts`).
TOOL_ORIGIN_LABELS = {
    TOOL_ORIGIN_TRANSVERSE: 'transverses',
    'wama': 'apps de WAMA',
    TOOL_ORIGIN_SURFACE: 'surfaces hors catalogue',
    'twin': 'jumelles du bac à sable',
    'born': "apps nées d'un manifeste (en construction)",
    TOOL_ORIGIN_EXTERNAL: 'programmes externes (MCP)',
}


def tool_origin(family: str) -> str:
    """L'origine d'un outil de la famille `family` : `transverse`, celle de son app au catalogue
    (`sandbox.app_origin` : wama, twin, born), `surface` pour une app hors catalogue que
    l'identité DÉCLARE (`app_identity` : `register_surface`, `register_pageless_tool`), '' sinon —
    une famille que rien ne déclare est un défaut, que `tests_tool_api_coverage` refuse."""
    from .app_registry import APP_CATALOG, app_identity
    from .sandbox import app_origin
    if family == TOOL_ORIGIN_TRANSVERSE:
        return TOOL_ORIGIN_TRANSVERSE
    if family in APP_CATALOG:
        return app_origin(APP_CATALOG[family])
    return TOOL_ORIGIN_SURFACE if app_identity(family)['declared'] else ''


def _entries_tools() -> dict:
    """Les outils de `TOOL_REGISTRY`, par nom : effet, famille, origine — puis ceux des programmes
    externes (famille = la source, effet `write` tant que rien n'atteste une lecture)."""
    from wama.common.services.tool_trace import family
    from wama.tool_api import TOOL_REGISTRY, effect_of
    out = {}
    for name in sorted(TOOL_REGISTRY):
        fam = family(name)
        out[name] = {'effect': (effect_of(name) or {}).get('effect', ''), 'family': fam,
                     'origin': tool_origin(fam)}
    return {**out, **_external_tools()}


def _external_tools() -> dict:
    from .external_sources import last_report
    from .services.mcp_external import reported_tools, servers
    report = last_report()
    return {t['name']: {'effect': 'read' if t['read_only'] else 'write', 'family': source.key,
                        'origin': TOOL_ORIGIN_EXTERNAL}
            for source in servers() for t in reported_tools(source, report)}


def _count_tools() -> int:
    from wama.tool_api import TOOL_REGISTRY
    return len(TOOL_REGISTRY) + len(_external_tools())


register(Registry(
    key='tools', label="Outils de l'assistant", nature=DERIVED,
    source="`tool_api.TOOL_REGISTRY` (l'effet que chaque outil déclare) et `APP_CATALOG` (l'origine "
           "de l'app qui le garde)",
    count=_count_tools, entries=_entries_tools,
    permission='auth', provenance=SYSTEM, url_name='common:tools_catalog',
    doc='docs/construction/ia/WAMA_LLM.md',
    description="L'API de l'assistant — la même pour l'API REST, le serveur MCP et le Studio. Chaque "
                "outil dit son effet (lecture, écriture, destruction) et son origine : transverse, "
                "app de WAMA, jumelle du bac à sable, app née d'un manifeste (en construction), ou "
                "surface hors catalogue (Studio, médiathèque, registres…), programme externe piloté "
                "par MCP (Blender… — dans l'assistant d'un administrateur seulement, ni l'API REST ni "
                "le Studio). Les outils du bac à sable n'existent que là où il est installé. "
                "Hors de cette liste : les outils de développement (surface à part) et la "
                "délégation à des sous-agents (un verbe de la boucle).",
))


# ──────────────────────────────────────────────────────────────────────────────────────────────
# PISTES — les marques temporelles qu'une card porte, NOMMÉES (2026-11-24, `ROUTE §10.7`, marche 1)
#
# Une app DÉCLARE ses pistes (`catalog/marks.register_tracks`, dans son `ready()`), un seul lecteur
# les rend. Ce registre lit ces déclarations et n'écrit rien : c'est ce qui permet à une surface —
# la zone temporelle d'une card, l'assistant, un nœud du Studio — de demander « quelles pistes
# porte ce type de card, sur quel axe, sous quelle piste parente ? » sans connaître l'app.
#
# ⚠ Seules les pistes DÉCLARÉES y figurent. Celles d'un fichier de données (`.wdat`, `.trip`) sont
# dites par le fichier lui-même (`wama_data.frames.referential_tracks`) : elles appartiennent à un
# essai, pas à WAMA, et n'ont pas à entrer dans un registre du code.
# ──────────────────────────────────────────────────────────────────────────────────────────────

def _entries_tracks() -> dict:
    """Les pistes déclarées, par `app.modèle.piste` : ce que dit la déclaration (axe, famille,
    piste parente, contrainte, piste principale, couleur, gestes) et la façon dont ses lignes se
    trouvent (`rows` : `stored`, rangées par l'app ; `nested`, écrites dans la marque parente ;
    `computed`, calculées d'une autre piste — « dérivée » se dit d'une piste et de ses gestes)."""
    from .catalog.marks import describe, registered
    out = {}
    for label, tracks in sorted(registered().items()):
        for track in tracks:
            # Ce qu'une piste dit d'elle-même s'écrit UNE fois (`marks.describe`) : l'index des
            # pistes d'une card et l'outil de l'assistant rendent les mêmes champs.
            out[f'{label}.{track.key}'] = {
                'app': label.partition('.')[0], 'model': label, **describe(track)}
    # Les pistes AUTOMATIQUES d'un média : déclarées par l'app de leur producteur, portées par
    # un FICHIER (toute card qui l'emploie), pas par un modèle — `media` en tient la place.
    from .catalog import function_catalog as fc
    from .utils.media_marks import producers
    for key, producer in sorted(producers().items()):
        spec = fc.get(producer.function) if producer.function else None
        app = fc.spec_app(spec) if spec is not None else ''
        # `analysis` : la passe que plusieurs pistes partagent (un modèle) ; `on_demand` : elle ne
        # part que si sa piste est demandée — une règle, elle, tourne dès qu'on regarde le fichier.
        out[f'{app or "media"}.media.{key}'] = {
            'app': app, 'model': 'media', **describe(producer.track),
            'natures': list(producer.natures), 'function': producer.function,
            'analysis': producer.analysis, 'on_demand': producer.on_demand}
    return out


register(Registry(
    key='tracks', label='Pistes de marques', nature=DERIVED,
    source="Déclarations `register_tracks` des apps (`common/catalog/marks.py`), portées par la "
           "facette `inspector.tracks` de leur manifeste ; producteurs inscrits par les apps "
           "(`common/utils/media_marks.register_producer`)",
    count=lambda: len(_entries_tracks()), entries=_entries_tracks,
    permission='auth', provenance=SYSTEM, url_name='common:tracks_catalog',
    doc='docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.7',
    description="Les événements et les segments qu'une card porte sur son axe (les phrases et les "
                "mots d'une transcription, les fenêtres et les conflits d'une analyse), tous lus "
                "sous les mêmes noms par un seul lecteur. Une piste dit son axe, sa famille "
                "(segments ou événements), sa piste parente et ce que ses marques lui doivent ; "
                "et, pour l'écran, si elle est la piste principale de la card, ce qui colore ses "
                "marques et les gestes qu'elle permet. "
                "Les pistes d'un fichier de données sont dites par le fichier, pas ici. "
                "Une piste AUTOMATIQUE (les plans d'une vidéo, les parties d'un morceau) est "
                "remplie par un producteur et portée par un fichier média, quelle que soit la "
                "card qui l'emploie : elle dit les natures qu'elle analyse, sa fonction du "
                "catalogue, la passe qu'elle partage avec d'autres pistes et si elle n'est "
                "analysée que sur demande (un modèle).",
))
