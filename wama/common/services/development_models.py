"""
Modèles de NIVEAU DÉVELOPPEMENT — le bridage « qualité max » du travail sur le code (2026-09-22).

DEMANDE DE FABIEN, le jour même, après un test réel : l'assistant, en domaine dev sur le curseur
par défaut (55 → sans réflexion), avait tiré `qwen3.5:4b` et INVENTÉ trois jumelles sur un résultat
d'outil vide. « Il faut le brider en qualité max pour éviter de retomber sur un modèle peu
performant, donc limiter les modèles possibles pour le dev — de façon GLOBALE à wama-dev-ai, pas
seulement l'assistant ; et peut-être autoriser Albert avec le plus gros modèle, gpt-oss. »

UN SEUL DOMICILE pour « qu'est-ce qu'un modèle de niveau développement ? », lu par :
  • la surface de développement (`dev_tools.dev_run_role`, 2026-10-13) — elle TIRE le modèle d'un
    rôle pour le compte qui le lance, et le lui passe ; le rôle ne retire pas ;
  • les rôles wama-dev-ai lancés hors surface (`role_utils.resolve_model`, ligne de commande) — les
    chaînes de repli de `config.py` finissaient sur `fast`/`ultra_fast`, c'est-à-dire précisément
    sur un petit modèle quand la VRAM manque.
⚠ L'ASSISTANT n'est plus lecteur du bridage depuis le 2026-10-12 (levé pour la conversation,
décision de Fabien : `assistant_engine.resolve_turn_model`) ; il garde le plancher de l'assistant
OUTILLÉ, plus bas (section du bas).

LA RÈGLE, SUR UNE MESURE ET PAS AU GOÛT : le sous-indice **coding** du banc tiers
(`AIModel.benchmark_meta['family_scores']['coding']`, `sync_benchmarks`) doit atteindre
`DEV_CODING_FLOOR`. Relevé le 22/09 sur le parc : qwen3.8 58,2 · albert gemma-4-31b 43,4 ·
qwen3.6:35b 41,9 · gemma4:12b 31 · qwen3.5:4b 22,6 · gemma4:e4b 9,4 — le plancher 40 sépare
exactement ce que le banc du 13/08 a confirmé (codegen 8/8, zéro import inventé) de ce qui
fabule. Un modèle SANS score coding est exclu, sauf déclaration explicite
(`DEV_UNSCORED_ALLOWED` : `albert:gpt-oss-120b`, décision de Fabien — à retirer le jour où le
banc lui donne un score, la mesure primant alors la déclaration).

⚠ COMPLÉTÉ LE 2026-11-08 (question de Fabien : « pourquoi ce n'est pas qwen3.8 ou gemma 31b qui
sont appelés ? Il faut utiliser les meilleurs modèles disponibles »). Artificial Analysis est passé
à l'Intelligence Index v5, qui ne publie PLUS de sous-indice `coding` (mesuré dans
`logs/benchmarks/source_aa.json` : 94 entrées, familles legal/engineering/economics… et aucune
`coding`). Le plancher ne lisait donc plus que des notes v4 PÉRIMÉES (`STALE_KEY`) : sur le compte
de Fabien, deux candidats — `ilaas:qwen-3.6-35b-instruct` (41,9, périmée depuis le 02/11) et
gpt-oss par déclaration —, quand qwen3.8 27B (Arena 1438) et gemma-4-31b (Arena 1443), notés
frais, restaient dehors. La règle lit désormais la mesure qui EXISTE :
  1. un score coding FRAIS décide, au même plancher ;
  2. sans lui, le RANG CENTILE de l'échelle la plus partagée du lot
     (`benchmark_sync.shared_percentile_values`, l'étage inter-échelles du sélecteur — lu dans la
     population la plus large depuis le 2026-12-06, cf. plus bas) doit atteindre le seuil
     `development_rank_floor` (une constante, `DEV_RANK_FLOOR`, jusqu'au 2026-12-14) ;
  3. puis la déclaration, comme avant.
⚠ COMPLÉTÉ LE 2026-12-06 : le rang d'admission se lit dans la population la plus LARGE des
échelles ACTUELLES de chaque modèle (`benchmark_sync.admission_percentile_values`), plus dans
l'échelle la plus partagée du lot. AA v5 notait 7 modèles du parc contre 6 pour l'Arena : le rang
se lisait dans ses 138 modèles frontière, et qwen3.8 comme gemma-4-31b étaient sortis — 15 comptes
sans distant n'avaient AUCUN modèle de niveau dev. Une note RETIRÉE du classement n'y compte plus
que par son pont (décision de Fabien, la règle du tirage). Le plancher OUTILLÉ, lui, garde la note
retirée (`coding_score` sans `fresh`) : il EXCLUT ce qu'une mesure condamne, et une mesure ne
devient pas bonne parce que son site l'a retirée (sinon qwen3.5:4b revenait aux tours outillés).
Et le tirage classe sur l'échelle des signaux du sélecteur, où un sous-indice périmé ne classe plus
seul (`model_selector._quality_scalars`) : mesuré ce jour, le tirage passe de qwen-3.6 à
gemma-4-31b (79,5ᵉ centile), devant qwen3.8 (75,5ᵉ) et DeepSeek V4 Flash (72,2ᵉ).

CE QUE LE BRIDAGE CHANGE, ET RIEN D'AUTRE :
  1. le curseur vaut 100 (« Qualité ») : réflexion demandée (`assistant_engine.thinking_wanted`),
     et le budget VRAM cesse de borner le tirage — l'attente ou l'offload est le prix assumé ;
  2. le lot est RESTREINT aux modèles de niveau dev ; un choix MANUEL sous le plancher est
     REFUSÉ en le disant (`development_refusal(requested=…)` ; il était remplacé par le tirage
     jusqu'au 2026-12-24, décision de Fabien : un modèle choisi reste le même) ;
  3. les distants SOUVERAINS (`external_sources.hosting == 'sovereign'`, Albert) entrent dans le
     tirage AUTOMATIQUE dès le niveau de profil « cloud si WAMA est saturé » — un travail sur le
     code n'est pas une tâche sensible et Albert est l'hébergement de l'État ; « 100 % local »
     reste 100 % local, et les hébergeurs TIERS gardent la règle commune (`allowed_cloud_keys`) ;
  4. aucun repli : sans modèle de niveau dev, on REFUSE avec la raison (`development_refusal`),
     jamais un petit modèle en silence — c'est le défaut vécu.

Ne touche PAS aux autres domaines de l'assistant ni aux apps : `resolve_model_choice` et le
curseur commun restent ce qu'ils sont.

SECOND PLANCHER, MÊME DOMICILE (2026-09-29) : `AGENT_CODING_FLOOR`, plus bas, borne le tirage
automatique de TOUT tour d'assistant outillé — cf. la section « Plancher de l'assistant OUTILLÉ »
plus bas. Une seule mesure, deux seuils, un seul fichier qui dit ce qu'un modèle « vaut ».
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: Score coding minimal au banc tiers (`family_scores['coding']`) pour compter comme modèle de dev.
DEV_CODING_FLOOR = 40.0
#: Le rang centile minimal (`admission_percentile_values`) d'un modèle SANS score coding frais n'est
#: plus une constante depuis le 2026-12-14 (demande de Fabien) : c'est un SEUIL du registre des
#: limites, réglable à la page « Seuils et limites » pour tous, un rôle, une entité, un projet ou un
#: compte — `accounts.limits.DEVELOPMENT_RANK_FLOOR`, règle générale `WAMA_DEVELOPMENT_RANK_FLOOR`
#: = 55. Étalonné le 2026-11-08 sur les modèles que le plancher coding jugeait : admis qwen3.8
#: (75,5), gemma-4-31b (79,5), qwen-3.6-35b (58,1) ; exclus gemma4:12b (50,2), qwen3.5:4b (47,0),
#: gemma4:e4b (33,3), ministral-3-8b (7,7) — 55 est au milieu. **74 depuis le 2026-12-25** (Fabien :
#: « imposer la qualité max du curseur — gemma-4-31b ou qwen3.8 minimum ») : mesuré ce jour-là,
#: gemma-4-31B 78,7 et qwen3.8 74,8 admis, DeepSeek V4 Flash 71,7 écarté. ⚠ Un rang est ordinal et dépend de la
#: population de son banc (`percentile_rank`) : c'est un seuil d'admission, pas une mesure de qualité.
#: Modèles SANS score coding admis par DÉCLARATION (Fabien, 22/09). Vide dès qu'ils sont mesurés.
#: ⚠ Pour gpt-oss-120b ce n'est PAS une resynchronisation qui manque (mesuré le 22/09 en
#: dry-run) : le lecteur d'identité du banc exige « famille + version » et ce nom n'a pas de
#: numéro de version (identité None → « sans identité lisible »), et aucune des deux sources
#: chargées (882 entrées AA, 670 Arena) ne porte d'entrée gpt-oss. Il faudrait un ALIAS de
#: `benchmark_sync` ET une source qui le liste — d'ici là, la déclaration fait foi.
DEV_UNSCORED_ALLOWED = ('albert:gpt-oss-120b',)
#: Modèles admis au niveau développement par DÉCISION, quel que soit leur rang — décision de Fabien du
#: 2026-12-25 : « gemma-4-31b ou qwen3.8 minimum + qwen4 en local ». La seule note qu'on lit à qwen4
#: (Artificial Analysis v5.1, dans sa population « frontière » de 93 modèles) le classe au rang 15,1,
#: quand l'indice unifié des bancs (`unified_index`, famille `text-generation/capacity`) le place EN TÊTE
#: du lot de développement (−0,94, contre −1,54 pour qwen3.8 d'ILaaS) — mesuré le jour même. Le rang
#: d'admission ne compare pas encore à travers les échelles ; la déclaration se retire le jour où il
#: lit l'indice unifié. Gardé par `tests_development_models`.
DEV_DECLARED_ALLOWED = ('ollama:qwen4:latest',)
#: Curseur imposé au travail sur le code : « Qualité », réflexion comprise.
DEV_QUALITY_INTENT = 100
#: Les distants SOUVERAINS entrent au tirage automatique dès « cloud si WAMA est saturé ».
DEV_SOVEREIGN_AUTOMATIC = True
#: Préfixe des outils de la surface de développement (`mcp_client.DEV_TOOL_PREFIX`, redit ici pour
#: ne pas faire dépendre le store de conversation du client MCP).
DEV_TOOL_PREFIX = 'dev_'
#: Variable d'environnement qui porte, du lanceur au process d'un rôle, le COMPTE pour lequel il
#: travaille (`dev_tools.dev_run_role` la pose, `role_utils` la lit) : c'est elle qui fait arriver
#: sa clé et sa garde cloud jusqu'à l'appel du modèle. Absente = rôle lancé à la main, sans compte.
ROLE_USER_ENV = 'WAMA_DEV_AI_USER_ID'


# Le rôle est lancé pour MESURER le modèle nommé, pas pour développer avec lui (le banc de code,
# `code_bench.attempt_task`) : le plancher ne s'applique pas — il interdirait de mesurer ce qui n'a
# pas encore de score, donc de jamais l'atteindre. Posé par l'appelant dans l'environnement du
# process, comme le compte.
ROLE_MEASURES_ENV = 'WAMA_DEV_AI_MEASURES'


def role_measures() -> bool:
    """Ce process de rôle mesure-t-il le modèle nommé (`ROLE_MEASURES_ENV`) ?"""
    import os

    return os.environ.get(ROLE_MEASURES_ENV, '').strip() == '1'


def role_user():
    """Le compte pour lequel ce process de rôle travaille (`ROLE_USER_ENV`), ou None."""
    import os

    user_id = os.environ.get(ROLE_USER_ENV, '').strip()
    if not user_id.isdigit():
        return None
    from django.contrib.auth import get_user_model
    return get_user_model().objects.filter(pk=int(user_id), is_active=True).first()


def coding_score(model, fresh: bool = False) -> float | None:
    """Sous-indice coding du banc tiers, ou None s'il n'est pas mesuré. `fresh` : None aussi
    quand plus aucune source ne le confirme (`benchmark_sync.STALE_KEY`)."""
    from wama.model_manager.services.benchmark_sync import STALE_KEY

    meta = getattr(model, 'benchmark_meta', None) or {}
    if fresh and meta.get(STALE_KEY):
        return None
    value = (meta.get('family_scores') or {}).get('coding')
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def rank_floor(user, key: str) -> float:
    """Le seuil de niveau `key` (`accounts.limits` : `ASSISTANT_RANK_FLOOR`,
    `DEVELOPMENT_RANK_FLOOR`) qui vaut pour `user` — sa règle la plus précise ; sans compte (rôle
    lancé à la main), la règle générale. 0 = sans seuil."""
    from wama.accounts import limits
    if user is not None and getattr(user, 'pk', None) and getattr(user, 'is_authenticated', False):
        return float(limits.effective(user, key))
    return float(limits.general_rule(key))


def is_development_grade(model, rank: float | None = None, floor: float | None = None) -> bool:
    """Ce modèle a-t-il le niveau développement ? Un score coding FRAIS d'abord, sinon son rang
    centile (`rank`, cf. `development_candidates`) au seuil `floor` (défaut : la règle générale de
    `DEVELOPMENT_RANK_FLOOR`), et sans l'un ni l'autre la liste des admis sans mesure
    (`DEV_UNSCORED_ALLOWED`). ⚠ Un score coding frais au plancher (`DEV_CODING_FLOOR`) admet seul, quel
    que soit le rang : aucun modèle n'en porte au 2026-12-25 (mesuré, troisième relecture à neuf), la
    question de son niveau face aux références du développement est portée à Fabien. Un modèle admis par décision
    (`DEV_DECLARED_ALLOWED`) l'est avant toute mesure — décision écrite de Fabien (« qwen4 en local »).
    ⚠ Deux relectures à neuf du 2026-12-25 se contredisent ici : la première voulait qu'un score coding
    frais sous le plancher passe devant la décision, la seconde qu'on ne change pas la portée d'une
    décision sans la sienne. La décision est gardée telle qu'écrite ; la question lui est portée
    (`WAMA_LLM.md`, tirage du développement)."""
    if getattr(model, 'model_key', '') in DEV_DECLARED_ALLOWED:
        return True
    score = coding_score(model, fresh=True)
    if score is not None:
        return score >= DEV_CODING_FLOOR
    if rank is not None:
        if floor is None:
            from wama.accounts.limits import DEVELOPMENT_RANK_FLOOR
            floor = rank_floor(None, DEVELOPMENT_RANK_FLOOR)
        return rank >= floor
    return getattr(model, 'model_key', '') in DEV_UNSCORED_ALLOWED


def dev_cloud_keys(user, available_only: bool = True) -> set:
    """Modèles distants admis au tirage de DÉVELOPPEMENT pour `user` : la règle commune
    (`allowed_cloud_keys`, automatique), plus les SOUVERAINS ouverts par ses clés dès le niveau
    « cloud si WAMA est saturé ». `available_only=False` : sources notées en panne comprises — la
    population du rang (`development_candidates`).

    SANS COMPTE (`user=None` : WAMA qui travaille pour lui-même — un rôle lancé en ligne de
    commande, une tâche planifiée), la même règle : ce que les clés d'instance PARTAGÉES ouvrent
    (`allowed_cloud_keys(None)`, ILaaS), jamais une clé personnelle — décision de Fabien du
    2026-12-25 (« aligne aussi les rôles de développement »), à la suite de celle du 2026-12-24 pour
    le tirage du système. Un rôle sans compte tirait jusque-là le seul local. Un VISITEUR (compte
    non identifié) n'a rien, ni un rôle lancé POUR un compte qui n'est plus actif (`ROLE_USER_ENV`
    posé, `role_user()` None : relecture à neuf du 2026-12-25) — jamais les clés du système à sa place."""
    import os

    if user is not None and not getattr(user, 'is_authenticated', False):
        return set()
    if user is None and os.environ.get(ROLE_USER_ENV, '').strip():
        return set()
    from wama.model_manager.services.cloud_models import allowed_cloud_keys, drop_unavailable
    keys = set(allowed_cloud_keys(user, automatic=True, available_only=available_only))
    if not DEV_SOVEREIGN_AUTOMATIC:
        return keys
    from wama.common import external_sources
    sovereign = {s.key for s in external_sources.SOURCES if getattr(s, 'hosting', '') == 'sovereign'}
    # Repris du choix MANUEL, qui n'écarte pas les sources saturées : le tirage les écarte, comme
    # le tirage automatique (`drop_unavailable`, 2026-10-20 — un ILaaS ou un Albert saturé restait
    # tirable par un rôle de développement).
    opened = {key for key in allowed_cloud_keys(user, automatic=False)
              if key.partition(':')[0] in sovereign} - keys
    return keys | (drop_unavailable(user, opened) if available_only else opened)


#: La catégorie du catalogue où se rangent les modèles de CONVERSATION — celle que le schéma de
#: l'assistant déclare pour son select (`assistant/params.py` : un modèle qui lit aussi des images
#: est `llm` + `vision`). Gardé égal à cette déclaration (`gateway.tests`, porte et liste).
CHAT_MODEL_TYPE = 'llm'


def launchable(cloud: set, user=None, key: str = '') -> list:
    """Les modèles de conversation lançables (locaux installés, distants de `cloud`) — le lot
    commun aux deux planchers. `user` : seuls les modèles qu'il voit (`ROADMAP §29` étape 3).
    `key` : ce seul modèle (une liste d'un élément, ou vide) — la question « celui-ci est-il
    lançable ? » se pose par la règle de la liste, jamais par une seconde
    (`assistant_engine.check_chat_model`)."""
    from django.db.models import Q
    from wama.model_manager.models import AIModel, EXECUTION_LOCAL

    qs = AIModel.objects.catalogue_visible_to(user).filter(is_available=True, is_proposed=False,
                                                           model_type=CHAT_MODEL_TYPE)
    if key:
        qs = qs.filter(model_key=key)
    qs = qs.filter(Q(execution=EXECUTION_LOCAL, is_downloaded=True) | Q(model_key__in=list(cloud)))
    # `is_cloud` plutôt que la comparaison de champ : depuis le 2026-09-26 le sélecteur pose la
    # MÊME question (l'axe VRAM ne s'applique pas à un distant), et deux comparaisons de champ
    # pour un même prédicat sont deux occasions de diverger — la leçon de `subscription_allowed`.
    from wama.model_manager.services.model_selector import is_cloud
    return [m for m in qs if not is_cloud(m) or m.model_key in cloud]


def development_candidates(user, source: str = '') -> list:
    """`model_key` des modèles de conversation de niveau dev que `user` peut lancer : locaux
    installés, distants qu'il autorise (`dev_cloud_keys`). `source` borne le lot à UN
    fournisseur (`ollama`, `albert`…) — quand la demande le nomme (« fais-le avec Albert »).
    Le rang d'un modèle sans score coding frais se lit dans le lot ENTIER, avant de le borner au
    fournisseur : la population d'une échelle ne dépend pas de ce que l'on demande — ni de ce qui
    est en panne (2026-11-09). Mesuré ce jour-là, Albert injoignable : le lot sans lui partageait
    une autre échelle, et il ne restait qu'UN candidat, qwen-3.6 — le qwen3.8 LOCAL compris était
    sorti. Le rang se lit donc sur tout ce que le compte peut lancer, et la panne n'écarte qu'au
    tirage."""
    from wama.accounts.limits import DEVELOPMENT_RANK_FLOOR
    from wama.common.utils.model_keys import split_key
    from wama.model_manager.services.benchmark_sync import admission_percentile_values

    possible = dev_cloud_keys(user, available_only=False)
    population = launchable(possible, user)
    ranks = admission_percentile_values(population)
    floor = rank_floor(user, DEVELOPMENT_RANK_FLOOR)
    available = dev_cloud_keys(user) if possible else set()
    lot = [m for m in population if m.model_key not in possible or m.model_key in available]
    candidates = [m.model_key for m in lot if is_development_grade(m, ranks.get(id(m)), floor)]
    if source:
        candidates = [k for k in candidates if split_key(k)[0] == source]
    return candidates


def development_model(user, requested: str = None, source: str = '',
                      report: dict = None) -> str | None:
    """Le modèle de niveau dev pour ce travail — `model_key` complet (`ollama:…`, `albert:…`), ou
    None s'il n'y en a aucun (l'appelant REFUSE, cf. `development_refusal`).

    `requested` : un choix explicite (réglage durable, ligne de commande, surface) est respecté
    s'il a le niveau ; sinon None — l'appelant REFUSE en le disant (`development_refusal(…,
    requested=…)`). Décision de Fabien, 2026-12-24 : « un modèle choisi reste le même » vaut aussi
    ici ; le choix sous le plancher était REMPLACÉ par le tirage, et seul le journal du serveur le
    disait.
    `source` : le tirage ne regarde que ce fournisseur (cf. `development_candidates`).
    `report` : rempli par le tirage (`select_model(report=…)`) — lu par la photo des tirages
    (`draw_snapshot`, 2026-12-16)."""
    from wama.common.utils.auto_model import is_auto

    candidates = development_candidates(user, source=source)
    if not candidates:
        return None
    if requested and not is_auto(requested):
        return requested if requested in candidates else None
    try:
        from wama.model_manager.services.model_selector import select_model
        chosen = select_model(None, model_type='llm', requires=['completion'],
                              candidates=candidates, quality_intent=DEV_QUALITY_INTENT,
                              benchmark_family='coding', prefer_loaded=False,
                              cloud_keys=dev_cloud_keys(user) or None, user=user, report=report)
        if chosen is not None:
            return chosen.model_key
    except Exception:
        logger.debug("[development_models] tirage indisponible", exc_info=True)
    # Sélecteur muet (VRAM inconnue, catalogue partiel) : le premier candidat par score, jamais
    # un modèle hors lot.
    return candidates[0]


def development_refusal(user=None, source: str = '', requested: str = '') -> str:
    """La raison, lisible, quand aucun modèle de niveau dev n'est disponible — ou quand le modèle
    CHOISI (`requested`) ne l'a pas : il est refusé, jamais remplacé, et la raison nomme ceux qui
    l'ont."""
    from wama.accounts.limits import DEVELOPMENT_RANK_FLOOR
    floor = rank_floor(user, DEVELOPMENT_RANK_FLOOR)
    rule = (f"score coding ≥ {DEV_CODING_FLOOR:g} au banc, sinon rang ≥ {floor:g} sur 100, "
            f"ou {', '.join(DEV_UNSCORED_ALLOWED + DEV_DECLARED_ALLOWED)}")
    if requested:
        candidates = development_candidates(user, source=source)
        offer = (f" Modèles de ce niveau ouverts à ce compte : {', '.join(candidates)} — ou laisser "
                 "le tirage choisir.") if candidates else ''
        # La raison VRAIE : un choix hors du lot n'est pas forcément sous le plancher — il peut
        # n'être pas lançable pour ce compte, ou venir d'une source notée en panne (mêmes lectures
        # que `development_candidates`).
        possible = dev_cloud_keys(user, available_only=False)
        open_keys = {m.model_key for m in launchable(possible, user)}
        if requested not in open_keys:
            why = ("n'est pas lançable pour ce compte (absent du catalogue, non installé, ou "
                   "distant non admis à ce compte)")
        elif requested in possible and requested not in dev_cloud_keys(user):
            why = "vient d'une source notée en panne"
        else:
            why = f"n'a pas le niveau développement ({rule})"
        return f"« {requested} » {why}.{offer}"
    if source:
        return (f"Aucun modèle de niveau développement chez « {source} » pour ce compte ({rule}) "
                ": choisir un autre fournisseur, ou laisser le tirage choisir.")
    return (f"Aucun modèle de niveau développement disponible ({rule}) : installez un modèle "
            "local qui l'atteint, ou posez votre clé "
            "Albert dans « Mes connexions » (au profil, le niveau « cloud si WAMA est saturé » "
            "suffit pour le développement).")


# ── Plancher de l'assistant OUTILLÉ (2026-09-29) ─────────────────────────────────────────────
#
# LE DÉFAUT MESURÉ (Discord, 27/09, fil 11, tours 88-92). Tirage « auto », curseur 50 →
# `qwen3.5:4b`. Trois tours, ZÉRO appel d'outil, et pourtant : « je lance l'anonymisation »,
# « la tâche 648 est terminée », un lien de résultat. Aucune tâche n'existait ; « 648 » venait
# d'une erreur du 23/09 restée dans l'historique. Même modèle, même fabulation les 22 et 23/09 ;
# `qwen3.8` (26/09) a appelé l'outil de statut et joint l'image.
#
# UN TOUR CONNECTÉ EST UN TOUR OUTILLÉ, et on ne sait pas d'avance s'il lancera une tâche : le
# plancher vaut donc pour le TIRAGE AUTOMATIQUE de tout tour qui a des outils. Même mesure que le
# niveau dev (sous-indice coding du banc AA, qui inclut Terminal-Bench, épreuve agentique), seuil
# plus bas — décision de Fabien le 29/09 : 30 admet gemma4:12b (31, jamais éprouvé comme
# assistant) et exclut qwen3.5:4b (22,6) et gemma4:e4b (9,4).
#
# CE QUI DIFFÈRE DU NIVEAU DEV, À DESSEIN :
#   • un modèle NON MESURÉ n'est pas écarté — le plancher exclut ce qu'une mesure CONDAMNE ; les
#     distants frontière (Claude…) ne portent pas de sous-indice coding et ne sont pas le défaut ;
#   • le choix MANUEL est respecté (règle commune du sélecteur) ; c'est le contrôle de sortie
#     (`assistant_engine`, reprise d'un tour inventé) qui rattrape un modèle faible choisi à la main ;
#   • lot vide → le tirage commun reprend, avec un avertissement au journal : le repli dev
#     (refuser) laisserait sans assistant une installation qui n'a qu'un petit modèle.

#
# ⚠ COMPLÉTÉ LE 2026-12-14 (demande de Fabien : « régler un seuil de qualité pour avoir un meilleur
# modèle », pour les tests d'abord). Mesuré ce jour : depuis qu'AA v5 ne publie plus `coding`,
# aucun modèle n'a de note coding FRAÎCHE et seules 16 lignes gardent une note retirée — le
# plancher n'écartait plus que celles-là (qwen3.5:4b, ministral-3-8b) ; gemma4:e4b et
# translategemma:12b entraient au lot outillé. Le plancher lit désormais AUSSI le rang d'admission,
# comme le niveau dev, à un SEUIL du registre des limites (`accounts.limits.ASSISTANT_RANK_FLOOR`,
# page « Seuils et limites ») : 0 par défaut (`WAMA_ASSISTANT_RANK_FLOOR`), soit le comportement
# d'avant ; posé, un modèle sous ce rang n'entre plus, et un modèle SANS rang seulement s'il est
# déclaré (`DEV_UNSCORED_ALLOWED`). ⚠ Le rang ne sépare pas gemma4:12b de gemma4:e4b (3,9 l'un et
# l'autre ce jour, lus chez AA v5) : un seuil qui écarte l'un écarte l'autre.

#: Score coding minimal pour le tirage automatique d'un tour d'assistant outillé.
AGENT_CODING_FLOOR = 30.0


def is_agent_grade(model, rank: float | None = None, floor: float = 0.0) -> bool:
    """Ce modèle peut-il servir un tour outillé ? Une note coding SOUS `AGENT_CODING_FLOOR`
    l'exclut toujours, retirée ou non. Sans seuil de rang (`floor` = 0), rien d'autre ; avec lui,
    une note coding fraîche au plancher l'admet, sinon son rang (`rank`) doit l'atteindre, sinon la
    déclaration (`DEV_UNSCORED_ALLOWED`)."""
    score = coding_score(model)
    if score is not None and score < AGENT_CODING_FLOOR:
        return False
    if not floor:
        return True
    if coding_score(model, fresh=True) is not None:
        return True
    if rank is not None:
        return rank >= floor
    return getattr(model, 'model_key', '') in DEV_UNSCORED_ALLOWED


def agent_candidates(user, cloud_keys=None) -> list:
    """`model_key` des modèles au plancher de l'assistant outillé que `user` peut lancer, à SON
    seuil (`rank_floor(user, ASSISTANT_RANK_FLOOR)`).
    `cloud_keys` : les distants autorisés au tirage (défaut : `allowed_cloud_keys(user)`)."""
    from wama.accounts.limits import ASSISTANT_RANK_FLOOR
    from wama.model_manager.services.benchmark_sync import admission_percentile_values

    if cloud_keys is None:
        from wama.model_manager.services.cloud_models import allowed_cloud_keys
        cloud_keys = allowed_cloud_keys(user)
    population = launchable(set(cloud_keys or ()), user)
    floor = rank_floor(user, ASSISTANT_RANK_FLOOR)
    ranks = admission_percentile_values(population) if floor else {}
    return [m.model_key for m in population if is_agent_grade(m, ranks.get(id(m)), floor)]


def agent_draw(user) -> tuple:
    """(lot, distants admis, distants « si saturé ») d'un tirage de l'assistant outillé — UNE
    lecture pour le tour, ses sous-agents, le relais de fenêtre et la reprise d'un tour inventé.

    Les distants que le niveau « cloud si WAMA est saturé » ouvre (`saturation_cloud_keys`) entrent
    au LOT, comme ce que le compte peut lancer (`development_candidates` y range aussi les
    souverains que ce niveau ouvre) ; le tirage ne les retient que si le modèle local tiré est
    saturé (`auto_model.relieved_by_cloud`). Revérification du 2026-12-15 : le relais de fenêtre et
    la reprise tiraient sans eux, le tour et ses couloirs avec."""
    from wama.model_manager.services.cloud_models import (allowed_cloud_keys,
                                                          saturation_cloud_keys)
    cloud = set(allowed_cloud_keys(user))
    saturation = set(saturation_cloud_keys(user)) if user is not None else set()
    lot = agent_candidates(user, cloud_keys=cloud | saturation)
    return responsive_lot(lot, cloud, saturation), cloud, saturation


def responsive_lot(lot, cloud, saturation=()) -> list:
    """Le lot de l'assistant borné à ce qui RÉPOND sans attendre — décision de Fabien du 2026-10-14
    (`ROADMAP §8d` étape 4 : « l'ASSISTANT n'est pas une tâche : il doit être toujours disponible —
    un distant admis passe avant tout chargement local, le local ne sert que si aucun distant n'est
    admis »), précisée le 2026-12-21 : « on doit lui préférer un modèle distant rapide ou un modèle
    local pré-chargé ».

    Mesuré ce jour-là : au curseur 100, le budget de VRAM ne bornait plus le tirage
    (`model_selector.QUALITY_OFFLOAD_THRESHOLD`, voulu pour une TÂCHE qui peut attendre) ; l'indice
    unifié classait `ollama:qwen4:latest` (36 Go, sur une carte de 24) devant les distants, et deux
    tours sont morts sur 180 s de silence, le premier mot n'étant jamais venu.

    Dans l'ordre :
    1. un modèle LOCAL noté en panne (`source_quota`, posé quand Ollama ne répond pas — la même note
       que pour un distant) sort du lot le temps de la note ;
    2. IMMÉDIAT = les distants admis (`cloud`) et les locaux déjà CHARGÉS (`model_selector.is_loaded`,
       la règle de `prefer_loaded` : registre VRAM partagé, Ollama compris, ou `is_loaded`) ; s'il y
       en a, le lot s'y borne — les distants « si saturé » y restent, la bascule
       (`auto_model.relieved_by_cloud`) ne les retient que sous saturation ;
    3. sinon (profil « 100 % local », rien de chargé) : les locaux qui TIENNENT SEULS sur la carte
       vidée de WAMA (`resource_governor.fits_alone` du besoin `task_skeleton.model_vram_need`, la
       lecture du squelette) — un modèle qui déborde ne rend pas son premier mot à temps ; un besoin
       INCONNU ne tient pas (la règle du sélecteur : l'inconnu n'est pas gratuit) ;
    4. rien de tout cela : le lot reçu, modèles en panne compris — un lot vide ferait un tirage non
       borné (relecture du 2026-12-21 : un lot dont tous les locaux étaient notés en panne revenait
       vide).

    Ce qui en découle pour les autres lecteurs d'`agent_draw` : un COULOIR de sous-agent et la
    REPRISE d'un tour inventé ne tirent plus un local à charger quand un distant est admis.
    Le niveau DÉVELOPPEMENT (rôles de wama-dev-ai, en tâche de fond) n'est pas concerné : il peut
    attendre un gros modèle local (`development_model`)."""
    received = list(lot or ())
    if not received:
        return received
    lot = list(received)
    cloud, saturation = set(cloud or ()), set(saturation or ())
    try:
        from wama.model_manager.models import AIModel
        from wama.model_manager.services.model_selector import is_cloud, is_loaded, resident_keys
        rows = {m.model_key: m for m in AIModel.objects.filter(model_key__in=lot)}
        local = {k for k, m in rows.items() if not is_cloud(m)}
        if local:
            from wama.common.services.source_quota import ALL_KEYS, unavailable_keys
            down = unavailable_keys(sorted(local), lambda _source: ALL_KEYS)
            if down:
                logger.info('[development_models] écartés du tirage de l\'assistant : %s',
                            ', '.join(f'{k} ({r})' for k, r in sorted(down.items())))
                lot = [k for k in lot if k not in down]
                local -= set(down)
        residents = resident_keys()
        immediate = [k for k in lot if k in cloud or (k in local and is_loaded(rows[k], residents))]
        if immediate:
            return immediate + [k for k in lot if k in saturation and k not in immediate]
        from wama.common.services.resource_governor import fits_alone
        from wama.common.utils.auto_model import vram_needed_gb
        from wama.common.utils.task_skeleton import model_vram_need

        def fits(key):
            need = model_vram_need(key)
            if need is None:
                # « Rien à attendre » : le process qui le sert le tient déjà — sauf si le catalogue
                # n'en connaît aucun besoin (la cascade commune), et l'inconnu ne tient pas.
                return vram_needed_gb(key) is not None
            return fits_alone(need) is not False

        fitting = [k for k in lot if k not in local or fits(k)]
        return fitting or lot or received
    except Exception:
        logger.debug('[development_models] lot de l\'assistant non borné', exc_info=True)
        return received


def escalation_model(user, current_key: str = None) -> str | None:
    """Le modèle vers lequel REPRENDRE un tour inventé : au plancher, plus fort au banc que
    `current_key` quand celui-ci est classé — par son rang d'admission, sinon par sa note coding
    (2026-12-14 : depuis AA v5, presque aucun modèle n'a plus de note coding, la reprise ne
    comparait plus rien) —, tiré au curseur « Qualité ». None s'il n'y en a pas — l'appelant dit
    alors qu'il n'a rien exécuté, il ne rejoue pas avec un modèle équivalent. Le lot est celui du
    tour (`agent_draw`, borné par `responsive_lot` depuis le 2026-12-21) : un local plus fort mais à
    charger n'est plus une cible de reprise quand un distant est admis."""
    from wama.model_manager.models import AIModel
    from wama.model_manager.services.benchmark_sync import admission_percentile_values

    lot, cloud, saturation = agent_draw(user)
    lot = [k for k in lot if k != current_key]
    current = AIModel.objects.filter(model_key=current_key).first() if current_key else None
    if current is not None:
        rows = {m.model_key: m for m in AIModel.objects.filter(model_key__in=lot)}
        ranks = admission_percentile_values([current, *rows.values()])
        bar, score = ranks.get(id(current)), coding_score(current)
        if bar is not None:
            lot = [k for k in lot if k in rows and (ranks.get(id(rows[k])) or 0) > bar]
        elif score is not None:
            lot = [k for k in lot if k in rows and (coding_score(rows[k]) or 0) > score]
    # Un distant « si saturé » ne se tire QUE par la bascule : sans modèle admis à reprendre, rien.
    admitted = [k for k in lot if k not in saturation]
    if not admitted:
        return None
    try:
        from wama.model_manager.services.model_selector import select_model
        domain = dict(model_type='llm', requires=['completion'], candidates=lot,
                      quality_intent=DEV_QUALITY_INTENT, benchmark_family='coding',
                      prefer_loaded=False, user=user)
        chosen = select_model(None, cloud_keys=cloud or None, **domain)
        if chosen is not None:
            if not saturation:
                return chosen.model_key
            # La même bascule que le tour (`relieved_by_cloud`) : un local tiré saturé cède sa place
            # à un distant que le niveau ouvre, plus fort que le modèle repris (le lot l'est déjà).
            from wama.common.utils.auto_model import relieved_by_cloud
            return relieved_by_cloud(chosen.model_key, saturation, domain)
    except Exception:
        logger.debug("[development_models] tirage de reprise indisponible", exc_info=True)
    return admitted[0]


def is_development_step(step: dict) -> bool:
    """Une étape d'outil qui fait ENTRER la conversation dans le travail sur le code : la
    compétence d'un domaine de développement chargée, ou un outil de la surface dev appelé."""
    tool = str((step or {}).get('tool') or '')
    if tool.startswith(DEV_TOOL_PREFIX):
        return True
    if tool == 'charger_competence':
        from wama.common.utils.assistant_skills import resolve_domain
        return resolve_domain(((step or {}).get('args') or {}).get('domaine')).development
    return False
