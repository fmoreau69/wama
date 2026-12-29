"""
Auto-sélection de modèle — brique COMMUNE (valeur « auto » d'un select de modèle).

Généralise ce que `composer/utils/auto_model.py` (1er adopteur, 2026-07-21) et
`imager/utils/auto_model.py` (2026-08-06) portaient chacun en propre — structurellement
identiques, constat du handoff 2026-09-01 : (1) une valeur explicite se respecte telle
quelle ; (2) « auto » se résout par CAPACITÉ via `select_model_id()` (model_manager) ;
(3) un repli déclaré si le catalogue ne propose rien ; (4) ne lève jamais — refuser un
traitement pour un problème de tirage serait pire que le faire avec un modèle correct
mais non optimal.

Ce que la brique ajoute aux deux jumelles : le DOMAINE du tirage n'est plus écrit dans
l'app — c'est CELUI que le schéma déclare déjà pour ses OPTIONS (`options_query` du
paramètre `options_source='catalog'`, route F4b). Un seul domaine, deux usages : ce que
le select PROPOSE et ce que « auto » TIRE parlent du même inventaire, ils ne peuvent pas
diverger. Une app qui a porté ses options au catalogue a donc l'auto-sélection GRATUITE.

⚠ MOMENT DE LA RÉSOLUTION (règle des deux jumelles, conservée) : AU LANCEMENT de la
tâche, jamais à la création de l'item — la VRAM libre du moment fait foi ; un batch
résout chaque élément avec l'état GPU de son tour. La PRÉVISION affichée sous le select
(`predict_model_choice`) est une photo au moment du rendu, réévaluée au lancement.

⚠ SPEC DE RÉSOLUTION ≠ DOMAINE D'OPTIONS. `options_query` ne borne que le DOMAINE
(task / model_type / modality / source — lister n'est pas pouvoir choisir,
`INPUT_MODEL_MATCHING §2`). La RÉSOLUTION, elle, peut affiner par `consumes` /
`available_inputs` (surcharges au point d'appel — ex. imager img2vid) : sélectionner
n'est pas lister, le grisage expliqué ne s'applique qu'à l'UI.
"""

import logging

from wama.common.utils.request_memo import memo_per_page

logger = logging.getLogger(__name__)

AUTO = 'auto'
#: Libellé de l'option « auto » servie en 1ʳᵉ position par le catalogue (décision
#: Fabien, handoff 2026-09-01). Un seul domicile — l'endpoint et les tests le citent.
AUTO_LABEL = 'Automatique — choisi au lancement'
#: Le même choix, dit COURT : ce qu'on lit d'un réglage déjà posé (la puce d'une card, le volet —
#: `card_chips.auto_choice_label`, 2026-11-23). Le début du libellé ci-dessus, jamais réécrit.
AUTO_SHORT_LABEL = AUTO_LABEL.split(' — ')[0]

#: Curseur de QUALITÉ — échelle CONTINUE 0-100 (décision Fabien 02/09 : « l'intention
#: n'est pas un branchement, c'est un poids dans le score » — les 3 politiques discrètes
#: de la 1ʳᵉ implémentation ne savaient désigner que 3 candidats sur N). Le barème, les
#: positions nommées (Rapide/Équilibré/Qualité) et le seuil d'offload vivent chez le
#: sélecteur (`QUALITY_PRESETS`, `QUALITY_OFFLOAD_THRESHOLD`) ; les libellés rendus et le
#: tricolore vivent dans le renderer commun `type='intent'` (wama-params.js) et le partial
#: `common/_intent_slider.html` — MÊME contrat de classes, un seul listener délégué.
#: La MÊME forme utilisateur partout ; chaque usage DÉCLINE la valeur selon ses capacités
#: (ici : choix de modèle ; converter : presets de lot ↔ slider unitaire ; anonymizer :
#: sa règle locale de floutage) — la couche d'adaptation reste locale et déclarée.
INTENT_DEFAULT = 50


def read_quality_intent(value) -> int:
    """Valeur 0-100 SÛRE depuis un POST/JSON : bornée, défaut équilibré, ne lève jamais.

    Le helper des VUES adoptantes (synthesizer, avatarizer, demain converter…) — sans lui
    chaque app réécrivait le même try/int/clamp, et un POST malformé faisait un 500.
    """
    try:
        return max(0, min(100, int(float(value))))
    except (TypeError, ValueError):
        return INTENT_DEFAULT


def posted_quality_intent(source):
    """Curseur POSTÉ (POST ou dict JSON) → entier borné, ou **None** s'il n'est pas posté ou
    posté vide — la colonne de l'item reste vide et la cascade `quality_intent_of` retombe sur
    le réglage d'app de l'utilisateur, puis 50. Différent de `read_quality_intent`, qui rend 50
    quand la valeur manque : ici « absent » et « équilibré » ne se confondent pas.

    Revérification du 2026-09-21 : imager, composer et enhancer portaient chacun cette même
    fonction sous le nom `_intent_posted` — trois copies d'un helper de vue, remontées ici.
    """
    raw = source.get('quality_intent') if hasattr(source, 'get') else None
    if raw is None or str(raw).strip() == '':
        return None
    return read_quality_intent(raw)


def preset_key_for_intent(intent) -> str:
    """La POSITION NOMMÉE la plus proche d'une valeur de curseur (`QUALITY_PRESETS` du sélecteur :
    fast 15 / balanced 50 / quality 85) — à égalité, la position la plus haute. C'est la règle
    de toute DÉCLINAISON locale à paliers (converter : preset d'encodage ; enhancer : NFE de
    Resemble) ; elle vivait chez le converter seul jusqu'au 2026-09-21."""
    from wama.model_manager.services.model_selector import QUALITY_PRESETS
    v = read_quality_intent(intent)
    return min(QUALITY_PRESETS, key=lambda p: (abs(p[2] - v), -p[2]))[0]


def intent_param(**overrides) -> dict:
    """Surcouche STANDARD du curseur de qualité pour un schéma d'app (`derive_from_model`).

    L'app déclare le champ modèle (`quality_intent`, IntegerField défaut 50) et passe
    `intent_param(dom_id=…, show_if=…)` en override. Le rendu, la liaison, le tricolore
    et les graduations de presets sont le renderer commun — rien à écrire par app.
    """
    base = dict(
        type='intent', label='Rapide ↔ Qualité', icon='fa-gauge-high',
        default=INTENT_DEFAULT, min=0, max=100, step=1,
        help="Guide le choix automatique : à gauche un modèle léger et rapide, à droite "
             "le meilleur modèle même s'il faut attendre des ressources.",
    )
    base.update(overrides)
    return base


def is_auto(value) -> bool:
    """Cette valeur demande-t-elle le tirage automatique ? (vide compris, et l'« auto » borné à
    une tâche — `auto:text-to-music`, l'« auto » d'un groupe de select)."""
    from wama.common.utils.model_keys import auto_task
    return not value or str(value).strip().lower() == AUTO or bool(auto_task(str(value)))


def candidates_with(capability: str, value, q=None, **filters) -> list:
    """Clés catalogue des modèles du domaine `filters` (champs d'`AIModel` ou `capabilities__…`,
    ou un `Q` — celui d'un domaine déclaré, `model_selector.domain_q`) dont la capacité
    `capability` vaut `value` — [] si la valeur est vide ou le catalogue muet.

    C'est le BESOIN qui filtre avant le classement : ×2 et ×4 ne sont pas deux qualités, ce
    sont deux résultats (`scale`). Remonté de l'enhancer (`media_candidates`, 2026-09-21) au
    2ᵉ consommateur — le post-traitement de sortie commun (`output_formats`, 2026-09-30).
    Les nombres se comparent en nombres (`2` == `2.0` == `'2'`), le reste en texte."""
    if value in (None, ''):
        return []

    def _same(a, b):
        try:
            return float(a) == float(b)
        except (TypeError, ValueError):
            return str(a) == str(b)

    try:
        from wama.model_manager.models import AIModel
        rows = AIModel.objects.filter(*([q] if q is not None else []), **filters)
        rows = rows.only('model_key', 'capabilities')
        return [m.model_key for m in rows
                if _same((m.capabilities or {}).get(capability), value)]
    except Exception as exc:                          # catalogue absent : on ne filtre pas
        logger.debug('[auto_model] candidats %s=%s indisponibles : %s', capability, value, exc)
        return []


def catalog_domain(app_id: str):
    """DOMAINE déclaré au schéma de l'app pour son select de modèle, ou None.

    Lit le paramètre `options_source='catalog'` de `params.py` (le premier — une app
    n'a qu'un select de modèle) et rend son `options_query` tel quel. C'est la même
    déclaration qui peuple le select : zéro second lieu de vérité.
    """
    field = catalog_field(app_id)
    return dict(field.get('options_query') or {}) if field is not None else None


def catalog_field(app_id: str, domain: str = None):
    """Le paramètre `options_source='catalog'` du schéma de l'app (le premier), ou None — le
    domaine ET ses drapeaux d'UI (`options_cloud`…), lus au même endroit.

    `domain` : le schéma de CE domaine de l'app (`app_modes.domain_schema`, 2026-11-15) — deux
    domaines nomment leur select du même nom sur deux tâches (l'imager : image / vidéo)."""
    from wama.common.utils.param_schema import schema_for_app
    if domain:
        from wama.common.utils.app_modes import domain_schema
        schema = domain_schema(app_id, domain)
    else:
        schema = schema_for_app(app_id) or []
    for field in schema:
        if field.get('options_source') == 'catalog':
            return field
    return None


def catalog_fields(app_id: str) -> list:
    """TOUS les paramètres `options_source='catalog'` de l'app — ceux de chacun de ses schémas
    (`declared_param_schemas` : l'imager IMAGE+VIDÉO, l'enhancer MÉDIA+AUDIO), le principal à défaut.
    Pour qui doit savoir quels réglages CHOISISSENT un modèle, pas seulement le premier (2026-10-28 :
    comparer deux lignes d'exécution « le modèle seul changé », `model_quality.defect_evidence`)."""
    from wama.common.utils.param_schema import declared_param_schemas, schema_for_app
    declared = declared_param_schemas(app_id)
    schemas = list((declared or {}).get('schemas', {}).values()) or [schema_for_app(app_id) or []]
    seen, fields = set(), []
    for schema in schemas:
        for field in schema or []:
            if (isinstance(field, dict) and field.get('options_source') == 'catalog'
                    and field.get('name') not in seen):
                seen.add(field.get('name'))
                fields.append(field)
    return fields


#: `options_cloud` d'un select de l'ASSISTANT : il a sa boucle pour l'abonnement Claude Code
#: (`claude_cli`), que l'appel commun des apps refuse (`llm_utils.chat_with_catalog_model`).
ASSISTANT_OPENING = 'assistant'


def executed_task(opening, task: str = '') -> str:
    """La tâche sous laquelle un distant s'exécute : celle qu'`options_cloud` NOMME, sinon celle du select.
    '' pour un select de l'assistant, dont l'appel n'envoie que du texte."""
    if opening == ASSISTANT_OPENING:
        return ''
    return opening if isinstance(opening, str) else (task or '')


def cloud_keys_for(opening, user, *, automatic: bool, when_saturated: bool = False, task: str = ''):
    """Les modèles DISTANTS qu'un select de modèle ouvre à `user`, ou None — `opening` est son
    `options_cloud`. LA lecture de ce drapeau, pour la liste du select (`automatic=False`) comme
    pour le tirage « auto » (`automatic=True`) : le PROFIL borne (`allowed_cloud_keys`).

    `options_cloud` vaut une TÂCHE (2026-12-05) quand le modèle choisi s'exécute sous le CONTRAT de
    cette tâche plutôt que sous le sien : le second lecteur du Reader propose des modèles de langage
    qui voient, et les fait LIRE par un backend OCR. Seuls restent les distants dont la source a un
    backend de ce contrat (`backend_inventory.contract_engines`) — sans ce tri, le select proposait
    l'abonnement Claude Code (aucun appel d'image), et « auto » pouvait le tirer.
    Une tâche SANS contrat de backend (`captioning`, 2026-12-24 : son client est l'appel commun,
    `vision_probe.describe_image`) garde les sources que cet appel sert
    (`llm_utils.declared_llm_source`) : toutes, sauf l'abonnement Claude Code, qui a sa propre boucle.
    Vrai (2026-12-25) : la même règle — sept menus d'apps proposaient l'abonnement, que leur appel
    refusait une fois la tâche lancée. Seul un select de l'assistant (`ASSISTANT_OPENING`) l'ouvre.

    `when_saturated` (2026-12-14) : ce que le niveau « cloud si WAMA est saturé » ouvre au tirage
    quand le local est saturé (`cloud_models.saturation_cloud_keys`) — vide à tout autre niveau.
    Sans compte (`user=None`, 2026-12-24 — décision de Fabien : « ILaaS pour une utilisation par le
    système ») : ce que le SYSTÈME ouvre, les clés d'instance partagées (`allowed_cloud_keys(None)`),
    comme hors select — une card sans propriétaire, un service ; jusque-là, rien.

    `task` : la tâche du domaine du select (`options_query`), quand `opening` n'en nomme pas une. Un
    modèle qui reçoit un FICHIER ENTIER (une image, un son : `gate.whole_file_of`) n'est pas TIRÉ chez un
    fournisseur à qui le profil n'envoie rien tel quel (`gate.refusing_keys`, 2026-12-29) : il refuserait.
    Le choix MANUEL le montre GRISÉ, en disant pourquoi et quoi régler (`api_model_options`)."""
    if not opening:
        return None
    try:
        from wama.model_manager.services.cloud_models import (allowed_cloud_keys,
                                                              saturation_cloud_keys)
        keys = ((saturation_cloud_keys(user) if when_saturated
                 else allowed_cloud_keys(user, automatic=automatic)) or [])
        if opening != ASSISTANT_OPENING:
            from wama.common.services.backend_inventory import TASK_CONTRACTS, contract_engines
            from wama.common.utils.model_keys import split_key
            if opening in TASK_CONTRACTS:
                engines = contract_engines(opening)
            else:
                from wama.common.utils.llm_utils import declared_llm_source
                engines = {source for source in {split_key(key)[0] for key in keys}
                           if declared_llm_source(source) is not None}
            keys = [key for key in keys if split_key(key)[0] in engines]
            if automatic and keys:
                from wama.common.privacy.gate import refusing_keys
                refused = refusing_keys(user, keys, executed_task(opening, task))
                keys = [key for key in keys if key not in refused]
        return keys or None
    except Exception:
        logger.debug('[auto_model] modèles distants autorisés illisibles', exc_info=True)
        return None


def declared_cloud_keys(app_id: str, user, name: str = None, when_saturated: bool = False):
    """Les modèles DISTANTS que le tirage AUTOMATIQUE de `app_id` peut retenir pour `user`, ou
    None (aucun : le tirage reste local, comme avant le 2026-09-30).

    Le schéma DÉCLARE l'ouverture (`options_cloud`, le drapeau qui ajoute déjà les distants aux
    OPTIONS du select) : un seul lieu de vérité pour « ce que le select propose » et « ce que
    auto tire ». Le PROFIL borne (`allowed_cloud_keys(automatic=True)`) : « cloud autorisé » ouvre
    le tirage automatique, « cloud si saturé » le choix manuel, et au tirage ses distants
    seulement quand le local tiré est saturé (`when_saturated`, `relieved_by_cloud`, 2026-12-14),
    « 100 % local » rien — décision de Fabien du 15/09, portée au commun
    le 30/09 (jusque-là seul l'assistant passait `cloud_keys`, à la main).
    `name` : le select à lire, quand ce n'est pas le premier de l'app (le second lecteur du Reader).
    `when_saturated` : ceux que « cloud si WAMA est saturé » ouvre quand le local l'est (2026-12-14)."""
    field = named_catalog_field(app_id, name) or {}
    return cloud_keys_for(field.get('options_cloud'), user, automatic=True, when_saturated=when_saturated,
                          task=(field.get('options_query') or {}).get('task') or '')


def opens_remote(app_id: str, user, name: str = None) -> bool:
    """« auto » peut-il retenir un DISTANT pour `user` à ce select — d'emblée, ou quand WAMA est saturé ?
    Sans rien tirer."""
    return any(declared_cloud_keys(app_id, user, name, when_saturated=saturated)
               for saturated in (False, True))


def named_catalog_field(app_id: str, name: str = None):
    """Le select de catalogue `name` de l'app (`catalog_fields`), ou son premier sans nom
    (`catalog_field`) ; None s'il n'existe pas. Lu par le tirage d'un select NOMMÉ
    (`resolve_model_choice(field=…)`, 2026-12-07 — la glu générée) et par ses distants."""
    if not app_id:
        return None
    if name:
        return next((f for f in catalog_fields(app_id) if f.get('name') == name), None)
    return catalog_field(app_id)


def launch_key(item, app_id: str, field: str, relieve: bool = True) -> str:
    """La clé que le select de catalogue `field` d'un élément vaut AU LANCEMENT, avant qu'un process
    ne l'appelle (2026-12-12, décision de Fabien : « choisir le modèle avant d'entrer dans la
    file ») : une clé désignée telle quelle ; sous « auto », le tirage commun POUR le compte de
    l'élément — d'un select de modèle de LANGAGE par `llm_utils.card_llm_key` (local, ou distant
    quand son profil l'ouvre), de tout autre par son DÉCLARÉ (`resolve_model_choice(field=…)` :
    domaine, affinages, distants, curseur et compte de l'élément).

    2026-12-13 (`ROUTE §10.6` 4.5, marche 3b : le tirage fait pour toutes les cards avant de
    grouper) : jusque-là, seul un select de langage se tirait ici. Reste « auto », tiré à l'appel
    par sa glu, un select dont la déclaration ne dit PAS ce que « auto » tire — la règle de sa
    prévision, qui dit vrai ou se tait (`forecast_is_silent` : la règle propre de l'app, une liste
    de tâches qu'elle tranche sur l'élément ; un « auto » de GROUPE, `auto:<tâche>`, nomme la
    sienne) — et un select qui attend son DÉTECTEUR (`awaits_detection`, le type de page du Reader : un
    modèle le détecte, qu'on ne paie pas pour choisir une file). Un tirage vide (catalogue muet)
    reste « auto » : la glu tranche par son repli.

    Le squelette le lit pour décider la file d'une étape et le retient pour le lancement
    (`TaskContext.setting_model`) ; l'ordonnanceur de lot, pour grouper les étapes par modèle ; la
    glu, pour employer la même clé.

    `relieve=False` (2026-12-24) : le tirage SANS le relais « cloud si WAMA est saturé »
    (`relieved_by_cloud`) — ce que demande une LECTURE (`AppPipeline._same_model` : un réglage
    repassé sur « auto » désigne-t-il le même modèle ?). Le relais est la décision d'un lancement,
    qui dépend de la carte à cet instant et se DIT à la console de la card : une lecture ne
    l'annonce pas, et ne périme pas une étape parce que la carte était occupée quand on a regardé."""
    value = str(getattr(item, field, '') or '') or AUTO
    if not is_auto(value):
        return value
    declared = named_catalog_field(app_id, field) or {}
    query = declared.get('options_query') or {}
    if query.get('model_type') == 'llm':
        from wama.common.utils.llm_utils import card_llm_key
        return card_llm_key(value, app_id=app_id, item=item, field=field, relieve=relieve)
    resolution = declared.get('options_resolution') or {}
    from wama.common.utils.model_keys import auto_task
    if (not declared or awaits_detection(app_id, field, item)
            or forecast_is_silent(declared.get('options_auto'),
                                  auto_task(value) or query.get('task'), resolution.get('needs'))):
        return value
    relief = {} if relieve else {'saturation_keys': ()}
    return resolve_model_choice(value, app_id=app_id, field=field, item=item, **relief) or value


#: Affinages du tirage qu'un schéma peut déclarer (`options_resolution`) — les autres clés sont
#: ignorées : une borne de DOMAINE n'a rien à faire là (elle vit dans `options_query`).
#: `needs` (2026-10-14) : le BESOIN de l'élément, `{capacité: champ}` — le modèle tiré doit porter
#: la capacité à la valeur du champ (enhancer : `scale` = `upscale_factor`). Les deux autres sont
#: des constantes du schéma ; celui-ci se LIT sur l'élément au lancement, dans le formulaire pour
#: la prévision (le navigateur transmet `needs=<capacité>:<valeur>,…`).
#: `voice` (2026-10-28) : le CHAMP de voix de l'élément — la voix choisie borne le tirage aux
#: modèles qui savent la dire (`voice_refs.voice_draw_constraint`), au lancement comme pour la
#: prévision (le navigateur transmet `voice=<valeur>`).
#: (`specialization`, la spécialité exigée au tirage — 2026-10-28, le Translator — est RETIRÉE le
#: 2026-12-21 : la TÂCHE `translation` la remplace depuis le 2026-12-20, plus rien ne la déclarait.)
#: `requires` (2026-12-01, l'anonymizer : une profondeur en mètres) : les CAPACITÉS que le modèle
#: tiré doit porter (clés vraies de `capabilities`, la règle de `select_model(requires=…)`) — une
#: constante du schéma, comme `priority`.
#: `benchmark_family` (2026-12-06, le Reader : le type de ses pages) : le CHAMP de l'élément dont la
#: valeur nomme la famille d'épreuves sur laquelle classer (`select_model(benchmark_family=…)`) — le
#: modèle qui lit le mieux CE type de page, mesuré par WAMA ; « auto » ou vide : aucune famille.
#: `usage` (2026-12-19, `WAMA_QUALITE §10.13` M5 marche 2) : le CHAMP de l'élément dont la valeur
#: nomme son USAGE (`manifests.builtin.dataset.USAGE_PROFILES` — réunion, entretien…) ; le tirage
#: classe sur la mesure WAMA des jeux qui le servent (`select_model(usage=…)`), à défaut sur toute
#: la mesure ; « auto » ou vide : aucun usage.
#: `language` (2026-12-20, décision de Fabien : « c'est le modèle qui porte ses langues […] la card
#: n'a qu'à tirer les infos ») : le CHAMP de l'élément qui porte sa langue ; le tirage classe sur la
#: capacité de l'indice unifié de CETTE langue (`select_model(language=…)`) ; « auto » ou vide :
#: aucune langue.
RESOLUTION_KEYS = ('priority', 'available_inputs', 'needs', 'voice', 'requires',
                   'benchmark_family', 'usage', 'language')
#: Les affinages à valeur UNIQUE (les autres sont des listes).
SCALAR_RESOLUTION_KEYS = ('voice', 'benchmark_family', 'usage', 'language')
#: Les affinages qui nomment un CHAMP de l'élément : leur valeur se lit sur lui, jamais au schéma.
FIELD_RESOLUTION_KEYS = ('needs', 'voice', 'benchmark_family', 'usage', 'language')
#: Parmi eux, ceux qui ne font que CLASSER (revérification du 2026-12-20) : aucun modèle n'en sort
#: inéligible, et à « auto » (la valeur par défaut) le tirage est celui de toute la mesure — il se
#: reproduit sans l'élément. `needs` et `voice` RESTREIGNENT l'éligibilité : eux seuls rendent un
#: tirage dépendant de l'élément (`unused_models._draw_domains`).
RANKING_RESOLUTION_KEYS = ('benchmark_family', 'usage', 'language')
#: Le DÉTECTEUR qui tranche au lancement une famille laissée à « auto » (`options_resolution`,
#: 2026-12-07, décision de Fabien) : un nom de `FAMILY_DETECTORS`. Hors de `RESOLUTION_KEYS` — ce
#: n'est pas un affinage passé au sélecteur, c'est ce qui DONNE sa valeur à `benchmark_family`.
DETECTION_KEY = 'detected_by'
#: Les détecteurs qu'un schéma peut nommer : `nom: 'module.fonction'`, la fonction recevant
#: `(élément, {valeur: libellé}, ctx)` et rendant une valeur, '' sans réponse. Des briques
#: COMMUNES : un monde n'est jamais cité ici, il déclare le nom dans son schéma.
FAMILY_DETECTORS = {'page_kind': 'wama.common.services.page_kind.card_kind'}
#: Le fait du lancement (`ctx.remember`) sous lequel la famille détectée se garde : une
#: re-livraison du même lancement ne repose pas ses questions.
DETECTED_FAMILY_FACT = 'detected_family'


def declared_detector(app_id: str, name: str = None) -> str:
    """Le détecteur de famille DÉCLARÉ au schéma de `app_id` (`options_resolution.detected_by`) — du
    select `name`, le premier sinon —, '' sans déclaration ou pour un nom que `FAMILY_DETECTORS` ne
    connaît pas."""
    field = named_catalog_field(app_id, name)
    name = str(((field or {}).get('options_resolution') or {}).get(DETECTION_KEY) or '')
    return name if name in FAMILY_DETECTORS else ''


def detected_family(app_id: str, item, ctx, name: str = None) -> str:
    """La famille que le DÉTECTEUR déclaré reconnaît sur l'élément — à distance quand le modèle qui suivra
    est distant (`choice_before_detection`), sur la machine sinon —, quand son champ de famille est
    laissé à « auto » (2026-12-07 : la détection du Reader passe au commun, déclarée au schéma,
    donc héritée par le générateur et la jumelle). '' sans détecteur, sans lancement (`ctx`), sans
    famille que deux modèles au moins portent dans leur mesure (`internal_quality.measured_families` :
    le type ne changerait pas le tirage) — et alors rien n'est demandé. Les familles proposées sont
    les choix du champ (« auto » excepté), leurs libellés ceux que l'utilisateur voit. Gardée pour
    le lancement (`ctx.remember`)."""
    detector = declared_detector(app_id, name)
    field = declared_resolution(app_id, name).get('benchmark_family')
    if not detector or not field or item is None or ctx is None:
        return ''
    known = _known_family(ctx)
    if known is not None:
        return known
    try:
        choices = item._meta.get_field(field).choices or []
    except Exception:
        choices = []
    kinds = {str(value): str(label) for value, label in choices if value and not is_auto(value)}
    from wama.model_manager.services.internal_quality import measured_families
    if not set(kinds) & measured_families():
        return ''
    import importlib
    module, function = FAMILY_DETECTORS[detector].rsplit('.', 1)
    from wama.model_manager.services.cloud_models import is_cloud_key
    remote = is_cloud_key(choice_before_detection(app_id, name, item, ctx))
    found = getattr(importlib.import_module(module), function)(item, kinds, ctx, remote=remote) or ''
    ctx.remember(DETECTED_FAMILY_FACT, found)
    ctx.__dict__[DETECTED_FAMILY_FACT] = found     # hors worker, `remember` ne garde rien
    return found


def choice_before_detection(app_id: str, name: str, item, ctx) -> str:
    """Le modèle que « auto » vaut pour le select `name` TANT QUE son détecteur n'a rien dit : le tirage
    déclaré, sans famille — un par lancement (`ctx.remember`). Il ne se joue pas : il dit OÙ l'étape se
    jouera, donc où le détecteur regarde l'élément et quelle file l'étape demande.

    2026-12-25 (Fabien : « pour l'auto sur du distant, ça ne doit pas attendre en file ») : une lecture
    qu'un distant ferait attendait la carte pour le seul tri de ses pages. Si le type trouvé rend
    finalement un modèle local, l'étape repasse sur la file de la carte (`TaskContext.place_model`).
    '' quand aucun distant ne s'ouvre au compte : l'étape est locale, rien n'est tiré pour le savoir."""
    if not opens_remote(app_id, getattr(item, 'user', None), name):
        return ''
    field = (named_catalog_field(app_id, name) or {}).get('name') or ''
    fact = f'choice_before_detection:{field}'
    known = ctx.__dict__.get(fact) or ctx.recall(fact)
    if not known:
        known = resolve_model_choice(AUTO, app_id=app_id, field=field, item=item, ctx=ctx, fallback='',
                                     benchmark_family='') or ''
        ctx.remember(fact, known)
    ctx.__dict__[fact] = known                 # hors worker, `remember` ne garde rien
    return known


def _known_family(ctx):
    """La famille déjà détectée pour ce lancement — par ce contexte, ou par une livraison
    précédente (`ctx.recall`) ; None si rien n'a encore été demandé."""
    if DETECTED_FAMILY_FACT in ctx.__dict__:
        return ctx.__dict__[DETECTED_FAMILY_FACT]
    return ctx.recall(DETECTED_FAMILY_FACT)


def launch_family(app_id: str, item, ctx, detect: bool = True, name: str = None) -> str:
    """La famille de CE lancement : celle que l'élément déclare (le champ de `benchmark_family`),
    sinon celle que le détecteur reconnaît (`detected_family`) — ou, `detect=False`, celle qu'il a
    déjà reconnue pour ce lancement, sans rien redemander (un process suivant). '' sinon. C'est la
    valeur que le tirage reçoit (`resolve_model_choice`) ; une glu la lit aussi quand son moteur
    reçoit le type comme indice (le mode de lecture du Reader). `name` : le select dont la
    déclaration compte, le premier sinon."""
    field = declared_resolution(app_id, name).get('benchmark_family')
    declared = field_family(getattr(item, field, None)) if field and item is not None else ''
    if declared or ctx is None:
        return declared
    if detect:
        return detected_family(app_id, item, ctx, name)
    return _known_family(ctx) or ''


def awaits_detection(app_id: str, name: str, item) -> bool:
    """« auto » attend-il un DÉTECTEUR (`detected_by`) pour ce select — la famille de l'élément est
    laissée à « auto » : ce qu'il porte la dira, une fois l'étape commencée. Une famille que l'élément
    DÉCLARE (« Manuscrit ») n'attend rien (2026-12-25 : elle attendait quand même)."""
    if not declared_detector(app_id, name):
        return False
    field = declared_resolution(app_id, name).get('benchmark_family')
    return not field or not field_family(getattr(item, field, None))


def declared_resolution(app_id: str, name: str = None) -> dict:
    """Les affinages du tirage « auto » DÉCLARÉS au schéma de `app_id` (`options_resolution`),
    {} sinon. Le lancement les lit ici ; la prévision les reçoit du navigateur, qui les tient du
    même schéma — c'est ce qui fait dire la même chose aux deux (2026-10-01). `needs` garde sa
    forme `{capacité: champ}`. `name` : le select à lire (`named_catalog_field`), le premier sinon."""
    field = named_catalog_field(app_id, name)
    declared = (field or {}).get('options_resolution') or {}
    return {k: (dict(v) if isinstance(v, dict) else v if isinstance(v, str) else list(v))
            for k, v in declared.items() if k in RESOLUTION_KEYS and v}


def forecast_is_silent(auto, task, needs=None, family=None) -> bool:
    """La prévision sous le select se TAIT-elle ? Elle doit dire vrai ou se taire : elle se tait pour
    un « auto » `silent` (le schéma déclare que le tirage dépend des entrées de chaque élément) et
    pour une liste qui réunit plusieurs tâches sans les besoins de l'élément — l'app y tranche
    « auto » au lancement avec ce que le domaine ne dit pas (l'anonymizer : la couverture des
    classes ou le routage de la description ; l'imager : la tâche de l'élément). Extraite le
    2026-12-06 au 2ᵉ lecteur : la prévision (`api_model_options`) et la simulation des tirages des
    modèles inutilisés (`unused_models`), qui ne doit pas prétendre reproduire un tirage que la
    prévision elle-même ne sait pas dire.

    `family` (relecture du 2026-12-07) : la valeur BRUTE du champ que `benchmark_family` nomme, passée
    quand un DÉTECTEUR est déclaré (`DETECTION_KEY`) — None sinon. Laissée à « auto », la famille se
    tranche alors au lancement, sur ce que porte l'élément (le Reader regarde ses pages) : la
    prévision, qui classait sur la mesure entière, annonçait un autre lecteur que celui du lancement
    (mesuré au curseur 85 : chandra annoncé, LightOnOCR tiré pour un manuscrit)."""
    return (auto == 'silent' or (',' in str(task or '') and not needs)
            or (family is not None and is_auto(family)))


def read_needs(text: str) -> dict:
    """`needs` tel que le navigateur le transmet (`scale:4,autre:x`) → `{capacité: valeur}`."""
    pairs = (part.split(':', 1) for part in str(text or '').split(',') if ':' in part)
    return {cap.strip(): value.strip() for cap, value in pairs if cap.strip() and value.strip()}


def read_refinement(key: str, text: str):
    """Un affinage du tirage tel que le navigateur le transmet à la prévision : `needs` en paires,
    les affinages à valeur unique (`SCALAR_RESOLUTION_KEYS`) en valeur, les autres en liste (`a,b`)."""
    if key == 'needs':
        return read_needs(text)
    if key in RANKING_RESOLUTION_KEYS:
        return field_family(text)
    if key in SCALAR_RESOLUTION_KEYS:
        return str(text or '').strip()
    return [v for v in str(text or '').split(',') if v]


def field_family(value) -> str:
    """La famille que la valeur d'un champ demande au tirage (`benchmark_family`) : '' pour « auto »
    ou vide — le tirage classe alors sur la mesure entière."""
    value = str(value or '').strip()
    return '' if not value or is_auto(value) else value


def narrow_by_voice(domain: dict, voice: str, fallback=None):
    """Applique au domaine du tirage ce que la voix choisie impose (`voice_draw_constraint`) et rend
    le repli à employer. Les capacités s'AJOUTENT, les candidats se CROISENT avec ceux de l'appelant
    (l'assistant borne au temps réel) — un croisement vide garde ceux de la voix : la voix choisie
    l'emporte sur la vitesse. Clés dans l'espace du domaine (id nu quand une source le borne)."""
    if not voice:
        return fallback
    from wama.common.tts.voice_refs import voice_draw_constraint
    constraint = voice_draw_constraint(voice)
    if constraint.get('requires'):
        domain['requires'] = list(dict.fromkeys(list(domain.get('requires') or [])
                                                + constraint['requires']))
    keys = constraint.get('candidates')
    if keys:
        prefix = f"{domain['source']}:" if domain.get('source') else ''
        keys = [k[len(prefix):] if prefix and k.startswith(prefix) else k for k in keys]
        mine = domain.get('candidates')
        domain['candidates'] = ([k for k in mine if k in keys] or keys) if mine else keys
        # Repli : un modèle qui DIT la voix. Si aucun ne tient au budget ou n'est installé, la tâche
        # le prend quand même et la route l'installe (`ensure_model`), au lieu de tirer un moteur
        # qui dirait une autre voix sans le dire.
        fallback = keys[0]
    return fallback


def need_candidates(needs: dict, domain: dict):
    """Les clés du DOMAINE qui satisfont TOUS les besoins `{capacité: valeur}` — None quand aucun
    besoin n'est posé, ou qu'aucun modèle du domaine n'y répond : le domaine entier reste alors au
    tirage (facteur inconnu, catalogue muet — la règle de l'enhancer depuis le 2026-09-21)."""
    wanted = {cap: v for cap, v in (needs or {}).items() if v not in (None, '')}
    if not wanted:
        return None
    from wama.model_manager.services.model_selector import domain_q
    q = domain_q(domain)
    keys = None
    for cap, value in wanted.items():
        found = set(candidates_with(cap, value, q=q))
        keys = found if keys is None else keys & found
    # L'espace de clés du DOMAINE (règle `select_model_id`) : id nu quand une source le borne.
    prefix = f"{domain['source']}:" if domain.get('source') else ''
    return sorted(k[len(prefix):] if prefix and k.startswith(prefix) else k
                  for k in keys) or None


def intent_field_for(app_id: str):
    """Nom du champ « curseur » déclaré au schéma de l'app (`type='intent'`), ou None.

    Le nom n'est pas imposé : `quality_intent` chez synthesizer/avatarizer/assistant,
    `precision_level` chez l'anonymizer (frontière des DONNÉES — tasks et sélecteur d'app le
    lisent). C'est le schéma qui dit lequel, comme il dit le domaine (`catalog_domain`)."""
    if not app_id:
        return None
    from wama.common.utils.param_schema import schema_for_app
    for field in schema_for_app(app_id) or []:
        if field.get('type') == 'intent':
            return field.get('name')
    return None


def quality_intent_of(item=None, app_id=None, user=None) -> int:
    """La valeur du curseur qui vaut pour CE lancement, en UN endroit (chantier C, 2026-09-20).

    Cascade : le champ de l'item déclaré au schéma (`intent_field_for`) → le réglage d'app
    de l'utilisateur (brique durable `user_settings`, même nom : une card dont le champ est VIDE —
    une card d'avant sa colonne au reader et au transcriber, 2026-12-10) → `INTENT_DEFAULT`.
    Bornée, ne lève jamais.
    """
    name = intent_field_for(app_id) or 'quality_intent'
    if item is not None:
        value = getattr(item, name, None)
        if value is not None and str(value).strip() != '':
            return read_quality_intent(value)
    if user is None and item is not None:
        user = getattr(item, 'user', None)
    if user is not None and getattr(user, 'pk', None) and app_id:
        try:
            # Le réglage retenu du volet, sous la clé commune `<domaine>.<nom>` : le domaine de
            # l'élément quand il y en a un, sinon le premier domaine où l'utilisateur l'a posé.
            from wama.common.utils.app_modes import element_domain
            from wama.common.utils.user_settings import remembered_setting
            domain = element_domain(item) if item is not None else None
            value = remembered_setting(user, app_id, name, domain=domain)
            if value is not None and str(value).strip() != '':
                return read_quality_intent(value)
        except Exception:
            pass
    return INTENT_DEFAULT


def same_intent(app_id: str, item, name: str, before, after) -> bool:
    """Le curseur `name` de la card, passé de `before` à `after`, vaut-il la MÊME chose ? VIDE (une card d'avant sa
    colonne — 535 des 538 du transcriber, mesuré le 2026-12-27), il valait déjà `quality_intent_of` ; un volet, qui poste
    tout ce qu'il montre, y écrit cette valeur sans que personne n'y ait touché. Ni un changement, ni une péremption."""
    empty = [value is None or str(value).strip() == '' for value in (before, after)]
    if empty[0] == empty[1] or name != intent_field_for(app_id):
        return False
    import copy
    blank = copy.copy(item)
    setattr(blank, name, None)
    return read_quality_intent(after if empty[0] else before) == quality_intent_of(blank, app_id)


def usage_unread(app_id: str, item, name: str) -> bool:
    """Le réglage `name` de la card est-il un USAGE que rien ne lit au lancement ? Il ne fait que CLASSER les
    modèles d'un tirage « auto » (`options_resolution.usage`) : quand chaque select qui le nomme désigne un
    modèle, le changer ne change aucun résultat (2026-12-28 — l'usage reste réglable alors, il propose la
    fidélité). Faux pour tout autre réglage."""
    selects = [f.get('name') for f in catalog_fields(app_id)
               if (f.get('options_resolution') or {}).get('usage') == name]
    named = [value for select in selects
             for value in several_values(getattr(item, select, None)) or [getattr(item, select, None)]]
    return bool(named) and not any(is_auto(value) for value in named)


def resolve_model_choice(requested, *, app_id=None, spec=None, fallback=None, item=None,
                         user=None, ctx=None, field=None, **overrides):
    """Valeur finale du modèle pour un lancement : `requested` explicite, sinon tirage.

    Args:
        requested: valeur portée par l'item ('' / 'auto' → tirage ; sinon telle quelle,
                   même si elle impose un offload — choix assumé de l'utilisateur).
        app_id:    app dont le schéma déclare le domaine (`catalog_domain`).
        spec:      domaine EXPLICITE (dict) — prime sur `app_id` ; pour les apps dont la
                   correspondance item→domaine est une spécificité déclarée chez elles
                   (imager `_BY_MODE`, composer musique/ambiance).
        fallback:  rendu si le catalogue ne propose rien (première install, catalogue
                   injoignable) — typiquement le défaut du champ de modèle.
        item, user: (chantier C) d'où lire le CURSEUR quand l'appelant ne passe pas
                   `quality_intent` lui-même — `quality_intent_of(item, app_id, user)` ; sans
                   eux ni `quality_intent`, le tirage reste équilibré (50), comme avant.
        field:     (2026-12-07) le NOM du select de catalogue à tirer — son domaine, ses affinages et
                   ses distants ; le premier de l'app sans lui. La glu générée le nomme.
        ctx:       (2026-12-07) le contexte du LANCEMENT (`task_skeleton.TaskContext`) — un champ de
                   famille laissé à « auto » s'y tranche par le détecteur déclaré au schéma
                   (`detected_family`) ; sans lui (prévision, appel hors tâche), rien n'est détecté.
        overrides: affinages de RÉSOLUTION (`consumes`, `available_inputs`…), permis ici
                   et interdits dans `options_query` (cf. docstring de module).

    L'espace de clés du retour suit celui de la requête (règle `select_model_id`) :
    domaine avec `source` → id nu ; sans → clé catalogue entière. Ne lève jamais.
    """
    if requested and not is_auto(requested):
        return requested
    # Ce qui PROTÈGE l'élément borne le tirage, comme le profil (`services/protection_context`, 2026-12-29).
    from wama.common.services.protection_context import scope
    with scope(item):
        return _draw_choice(requested, app_id=app_id, spec=spec, fallback=fallback, item=item, user=user,
                            ctx=ctx, field=field, **overrides)


def _draw_choice(requested, *, app_id, spec, fallback, item, user, ctx, field, **overrides):
    """Le tirage de `resolve_model_choice`, dans la portée de l'élément."""
    if spec is not None:
        domain = dict(spec)
    else:
        named = named_catalog_field(app_id, field)
        domain = dict((named or {}).get('options_query') or {})
    # « auto » d'un GROUPE (`auto:<tâche>`) : il borne le tirage à SA tâche — le domaine du select
    # en réunit plusieurs (composer : musique / ambiances, 2026-10-01).
    from wama.common.utils.model_keys import auto_task
    if auto_task(requested):
        domain['task'] = auto_task(requested)
    if 'quality_intent' not in overrides and (item is not None or user is not None):
        overrides['quality_intent'] = quality_intent_of(item, app_id, user)
    # Affinages DÉCLARÉS au schéma (`options_resolution`) ; un appelant qui en passe garde la main
    # (l'imager pose `available_inputs` selon l'élément). Un select NOMMÉ (`field`) les apporte même
    # avec un domaine explicite : la glu générée passe les deux.
    if spec is None or field:
        for key, value in declared_resolution(app_id, field).items():
            if key == 'needs':
                # Le besoin déclaré nomme des CHAMPS : au lancement, leurs valeurs sont l'élément.
                value = ({cap: getattr(item, name, None) for cap, name in value.items()}
                         if item is not None else {})
            elif key == 'voice':
                # La voix aussi : le champ déclaré, lu sur l'élément.
                value = getattr(item, value, None) if item is not None else None
            elif key == 'benchmark_family':
                # Le type déclaré par l'élément (le mode de lecture du Reader) ; « auto » : celui que
                # le détecteur déclaré reconnaît au lancement (`detected_family`), sinon aucun.
                if key in overrides:
                    continue
                value = (launch_family(app_id, item, ctx, name=field) if item is not None else '')
            elif key in ('usage', 'language'):
                # L'usage, la langue que l'élément déclare ; « auto » ou vide : aucun.
                value = field_family(getattr(item, value, None)) if item is not None else ''
            overrides.setdefault(key, value)
    # Distants DÉCLARÉS au schéma et autorisés par le profil (`declared_cloud_keys`) ; un
    # appelant qui passe lui-même `cloud_keys` (l'assistant) garde la main.
    owner = user if user is not None else getattr(item, 'user', None)
    # « Cloud si WAMA est saturé » (2026-12-14) : les distants que ce niveau ouvre QUAND le local
    # tiré l'est — passés par l'appelant (`saturation_keys`) ou déclarés au select.
    saturation = overrides.pop('saturation_keys', None)
    if 'cloud_keys' not in overrides and (spec is None or field):
        cloud = declared_cloud_keys(app_id, owner, name=field)
        if cloud:
            overrides['cloud_keys'] = cloud
        elif saturation is None:
            saturation = declared_cloud_keys(app_id, owner, name=field, when_saturated=True)
    # Le tirage se fait POUR ce compte : ses modèles privés y entrent, ceux d'autrui jamais
    # (`ROADMAP §29` étape 3). Sans compte, le système seul.
    if owner is not None:
        overrides.setdefault('user', owner)
    domain.update(overrides)
    # Besoins de l'élément (`needs`) : le lot se restreint aux modèles qui y répondent, AVANT le
    # classement — le même geste au lancement et pour la prévision.
    narrowed = need_candidates(domain.pop('needs', None), domain)
    if narrowed:
        domain['candidates'] = ([k for k in domain['candidates'] if k in narrowed]
                                if domain.get('candidates') else narrowed)
    # La VOIX choisie (2026-10-28) : un moteur qui clone pour un enregistrement, un modèle qui la
    # nomme pour une voix propre — même geste au lancement et pour la prévision.
    fallback = narrow_by_voice(domain, domain.pop('voice', None), fallback)
    source = domain.pop('source', None)
    # Un tirage par GROUPE d'items (la paire d'une traduction) qui se rabat sur un groupe plus large
    # se DIT à la console de la card (décision 5 de Fabien, 2026-12-25 : « pas en silence ») — le
    # sélecteur le consigne au journal, le rapport du tirage dit lequel a classé.
    console = getattr(ctx, 'console', None) if domain.get('item_group') else None
    heard = {} if callable(console) and 'report' not in domain else None
    if heard is not None:
        domain['report'] = heard
    from wama.model_manager.services import select_model_id
    key = select_model_id(source, requested=AUTO, fallback=fallback, **domain)
    if heard:
        said = group_fallback_said(domain['item_group'], heard)
        if said:
            console(said, level='info')
    return (relieved_by_cloud(key, saturation, domain, ctx=ctx, item=item, app_id=app_id)
            if saturation and not source else key)


def group_fallback_said(group: str, report: dict) -> str:
    """La phrase qui dit qu'un tirage demandé sur le groupe `group` (la paire `en-pl`) a été classé
    sur un groupe PLUS LARGE (son repli `*-pl`, ou la note entière) — '' quand la paire elle-même a
    classé, ou quand aucune mesure interne n'a classé (rien à dire de plus que la prévision)."""
    from wama.common.catalog.measures import group_label
    restriction = str(report.get('restriction') or '')
    if report.get('stage') != 'internal' or not group:
        return ''
    measured = restriction.rpartition('/')[2] if '/' in restriction else ''
    if measured == group:
        return ''
    on = (f"les phrases {group_label(measured)}" if measured else 'toutes les paires mesurées')
    return (f"Trop peu de modèles sont notés sur la paire {group} : le modèle a été choisi sur "
            f"{on} ({report.get('chosen') or '?'}).")


def relieved_by_cloud(key, saturation, domain: dict, ctx=None, item=None, app_id=None):
    """Le niveau « cloud si WAMA est saturé » (décision de Fabien du 2026-10-14, `ROADMAP §8d`
    étape 4 — branché le 2026-12-14) : le LOCAL d'abord, le distant quand le local est saturé. Le
    tirage a retenu `key` sans distant ; si c'est un modèle local saturé
    (`cloud_models.local_is_saturated` : il ne tient pas tout de suite en VRAM et la file ne se vide
    pas dans le délai que le compte accepte, `saturation_wait_s`), le MÊME tirage se rejoue parmi les seuls distants que le niveau ouvre alors
    (`saturation`, bornés au lot de l'appelant s'il en a un) — domaine, curseur et affinages
    compris. Aucun distant ne convient : `key`, qui attendra la carte. La bascule se DIT (journal,
    console de la card).

    `item`, `app_id` (revérification du 2026-12-15) : l'élément qui tire — sa propre tâche ne compte
    pas dans la file qu'il attendrait (`local_is_saturated(own=)`), et sa console reçoit la bascule
    même quand le tirage se fait au LANCEMENT (`launch_key`, l'ordonnanceur de lot), sans contexte
    de tâche : seule la ligne de journal le disait alors."""
    if not key or is_auto(key) or key in set(saturation):
        return key
    from wama.model_manager.services.cloud_models import local_is_saturated, saturation_wait_s
    if not local_is_saturated(key, saturation_wait_s(domain.get('user')),
                              own=item if item is not None else getattr(ctx, 'item', None)):
        return key
    remote = [k for k in (domain.get('candidates') or saturation) if k in set(saturation)]
    if not remote:
        return key
    from wama.model_manager.services import select_model_id
    alt = select_model_id(None, requested=AUTO, fallback=None,
                          **{**domain, 'cloud_keys': remote, 'candidates': remote})
    if not alt or is_auto(alt) or alt not in set(remote):
        return key
    logger.info('[auto_model] %s saturé : %s (distant) — profil « cloud si WAMA est saturé »',
                key, alt)
    said = (f"La carte est occupée et « {key} » ne tiendrait pas tout de suite : « {alt} » "
            "(distant) le remplace — votre profil l'autorise quand WAMA est saturé.")
    if ctx is not None and callable(getattr(ctx, 'console', None)):
        ctx.console(said, level='info')
    elif item is not None and app_id:
        # La même ligne que `TaskContext.console` : la console du compte, à l'adresse de l'app.
        try:
            from wama.common.utils.console_utils import line_address, push_console_line
            push_console_line(getattr(item, 'user_id', None), said, level='info',
                              app=line_address(app_id)[0])
        except Exception:
            logger.debug('[auto_model] bascule non dite à la console', exc_info=True)
    return alt


# ── PLUSIEURS VALEURS d'un réglage à valeur unique (2026-12-21, `WAMA_QUALITE §10.12.1`) ─────────
# Décision de Fabien du 2026-12-09 (nuit), Q2 : « la sélection de PLUSIEURS valeurs, modèles comme
# réglages, au commun pour toutes les apps » — gardées AU MÊME ENDROIT que la valeur unique,
# ENCAPSULÉES (une liste à la place de la valeur) ; la card mère garde cette connaissance. Au
# lancement, chaque valeur devient une VARIATION de la card (`services/variations`). « auto » dans la
# liste est l'auto à PLUSIEURS modèles (Q1) : le tirage en retient un nombre qui SUIT le curseur.


def several_values(value):
    """Les valeurs d'un réglage qui en tient PLUSIEURS (une liste à la place de la valeur unique),
    dans l'ordre, sans doublon ni vide — None pour une valeur unique (texte, nombre, None).
    Un booléen ou un nombre y GARDE son type (2026-12-26 : `[True, False]`, « avec ET sans » — rendu
    en texte, `'False'` se lirait « vrai ») ; toute autre valeur est son texte, sans ses blancs."""
    if not isinstance(value, (list, tuple)):
        return None
    kept = (v if isinstance(v, (bool, int, float)) else str(v).strip()
            for v in value if str(v if v is not None else '').strip())
    return list(dict.fromkeys(kept)) or None


def single_value(value):
    """La valeur UNIQUE d'un réglage — None quand il en tient plusieurs (`several_values`) : un
    lecteur qui attend une valeur ne prend jamais une liste pour un nom de modèle."""
    return None if several_values(value) is not None else value


def several_count(found: int, quality_intent) -> int:
    """Combien de modèles l'auto à plusieurs modèles retient parmi `found` éligibles (Q1, décision de
    Fabien du 2026-12-09 nuit : « aucun nombre fixé ») : DEUX tout à gauche du curseur, TOUS tout à
    droite, et entre les deux de plus en plus, continûment."""
    if found <= 2:
        return found
    weight = read_quality_intent(quality_intent if quality_intent is not None else INTENT_DEFAULT) / 100.0
    return max(2, min(found, 2 + round((found - 2) * weight)))


def draw_several(values, *, app_id=None, field=None, item=None, user=None, **overrides) -> list:
    """Les clés de modèle des VARIATIONS que `values` demande (`several_values`), dans l'ordre : les
    clés désignées telles quelles, et pour « auto » le tirage commun REJOUÉ (`resolve_model_choice`,
    son domaine, ses affinages, ses distants, le curseur et le compte de l'élément) en écartant à
    chaque tour ce qu'il a déjà retenu, les autres modèles du même MOTEUR (des erreurs corrélées :
    leur accord ne dirait rien — avis du concile du 2026-12-09, `backends.manager.engine_of`) et ce
    que chaque tour a écarté sous le seuil de qualité ou comme jumeau plus coûteux
    (`select_model(report=…)`). Le nombre retenu suit le curseur (`several_count`). Ne lève jamais."""
    from wama.common.backends.manager import engine_of
    from wama.common.utils.model_keys import catalog_key
    asked = several_values(values) or []
    keys = [v for v in asked if not is_auto(v)]
    if not any(is_auto(v) for v in asked):
        return keys
    intent = overrides.pop('quality_intent', None)
    if intent is None:
        intent = quality_intent_of(item, app_id, user) if (item is not None or user is not None) else None
    # Un domaine qui nomme sa SOURCE rend des identifiants nus (`select_model_id`) ; l'écart se fait
    # sur les clés entières du catalogue.
    source = ((named_catalog_field(app_id, field) or {}).get('options_query') or {}).get('source')

    def full(key):
        return catalog_key(key, source) if source else key
    drawn, excluded = [], {full(k) for k in keys}
    engines = {engine_of(k) for k in excluded} - {''}
    for _turn in range(64):
        report = {}
        try:
            key = resolve_model_choice(AUTO, app_id=app_id, field=field, item=item, user=user,
                                       exclude=sorted(excluded), report=report,
                                       quality_intent=intent, **overrides)
        except Exception:
            logger.exception('[auto_model] tirage de plusieurs modèles (%s)', app_id)
            break
        if not key or is_auto(key) or full(key) in excluded:
            break
        excluded.update([full(key), *(report.get('below_floor') or ()), *(report.get('set_aside') or ())])
        engine = engine_of(full(key))
        if engine and engine in engines:
            continue
        engines.add(engine)
        drawn.append(key)
    drawn = drawn[:several_count(len(drawn), intent)]
    return keys + [k for k in drawn if k not in keys]


#: Moteurs essayés au plus pour un élément en « auto » : le premier tiré et deux suivants.
MAX_DRAWN_MODELS = 3


def play_drawn_model(draw, play, console=None, missing=''):
    """Joue un process dont le modèle est TIRÉ, et passe au modèle SUIVANT quand il échoue.

    `draw(failed)` → la clé tirée en écartant `failed` (`resolve_model_choice(exclude=failed)`), ou
    vide ; `play(key)` → le résultat du process. Rend ce que `play` rend.

    2026-12-04 : « auto » tirait glm-ocr, qui échouait sur une note manuscrite, et la card s'arrêtait
    là — pendant que trois autres moteurs installés la lisaient. L'utilisateur avait laissé WAMA
    choisir : c'est à WAMA d'essayer le suivant, et de le DIRE. ⚠ Jamais un AUTRE modèle pour un
    modèle que l'utilisateur a choisi lui-même : celui-là ne passe qu'au même modèle servi ailleurs
    (`play_chosen_model`, 2026-12-23), puis échoue en le disant.

    Une attente (`ServiceNotReady`, la place sur la carte, le passage sur l'autre file), la durée
    maximale et un arrêt demandé ne sont pas des échecs du modèle : ils remontent (2026-12-25 : un
    second lecteur qui attendait sa VRAM était compté en échec, et le suivant essayé à sa place).
    Quand tous échouent, l'erreur rendue est celle du PREMIER — le modèle que
    WAMA tenait pour le meilleur —, suivie du nom des autres."""
    from wama.common.utils.task_skeleton import WAITS
    failed, first = [], None
    while True:
        key = draw(list(failed)) if len(failed) < MAX_DRAWN_MODELS else None
        if not key or key in failed:
            if first is None:
                raise RuntimeError(missing or "Aucun modèle installé ne convient à cet élément.")
            if len(failed) > 1:
                raise RuntimeError(f"{first} (essayés aussi, en échec : "
                                   f"{', '.join(failed[1:])})") from first
            raise first
        try:
            return play(key)
        except WAITS:
            raise
        except Exception as exc:
            first = first or exc
            failed.append(key)
            logger.warning("[auto_model] %s en échec, modèle suivant : %s", key, exc)
            if console:
                console(f"« {key} » a échoué ({exc}) — essai du modèle suivant.", level='warning')


def play_model_choice(requested, play, *, console=None, missing='', **draw):
    """Joue un process avec le modèle de son select : un modèle CHOISI se joue tel quel (il échoue en
    le disant), « auto » se tire (`resolve_model_choice(**draw)`) et passe au suivant en cas d'échec
    (`play_drawn_model`). `play(key)` → le résultat du process. La saveur MODÈLE du générateur
    (`codegen/tasks_gen`) compose sur elle.

    Dans un process (`ctx`) dont le select est nommé (`field`), le PREMIER modèle joué est celui que
    le lancement a retenu (`TaskContext.setting_model`, 2026-12-13, marche 3b de `ROUTE §10.6`
    4.5) : celui sur lequel le squelette a choisi la file de l'étape et l'ordonnanceur l'a
    groupée — jamais un second tirage. Les suivants, après un échec, se tirent en l'écartant ; celui
    qui réussit REMPLACE le tirage du lancement (`TaskContext.replace_setting_model`, marche 4) :
    les étapes suivantes le jouent, et l'ordonnanceur de lot le sait.

    Un modèle CHOISI qui échoue passe au MÊME modèle servi ailleurs (`play_chosen_model`,
    2026-12-23), jamais à un autre."""
    if not is_auto(requested):
        owner = draw.get('user') or getattr(draw.get('item'), 'user', None)
        return play_chosen_model(requested, play, user=owner, console=console)
    ctx, field, played = draw.get('ctx'), draw.get('field'), []

    def play_and_keep(key):
        played.append(key)
        if field and callable(getattr(ctx, 'place_model', None)):
            ctx.place_model(field, key)         # l'étape suit son modèle sur la file qu'il demande
        result = play(key)
        if len(played) > 1 and field and callable(getattr(ctx, 'replace_setting_model', None)):
            ctx.replace_setting_model(field, key)
            if console:
                console(f"« {key} » remplace « {played[0]} » pour la suite du lancement.",
                        level='info')
        return result
    return play_drawn_model(lambda failed: (resolve_model_choice(requested, exclude=failed, **draw)
                                            if failed else launch_model_choice(requested, **draw)),
                            play_and_keep, console=console, missing=missing)


def task_played(model_key: str, tasks) -> str:
    """Celle de `tasks` que `model_key` exerce — sa tâche principale d'abord ; '' pour un modèle inconnu du
    catalogue ou d'une autre tâche. Pour un select qui en réunit plusieurs (« Modélisation » : créer un
    personnage, ou l'objet d'une photo), chacune avec son contrat."""
    from wama.common.utils.model_capabilities import catalog_capabilities
    from wama.model_manager.models import canonical_task, does_task
    caps = catalog_capabilities(model_key) or {}
    wanted = [canonical_task(t) for t in tasks or ()]
    own = canonical_task(caps.get('task') or '')
    return own if own in wanted else next((t for t in wanted if does_task(caps, t)), '')


def entry_refusal(model_key: str, given, ports: dict, task: str = '') -> str:
    """Pourquoi `model_key` ne peut pas jouer un élément qui donne les entrées `given` (ids de port) — '' s'il
    le peut. Le jugement est celui du sélecteur (`task_inputs`, la lecture de `matches_inputs`) ; la phrase
    nomme les ports de l'app (`ports` : `{id: libellé}`) et l'issue.

    2026-12-28 : « auto » ne tire qu'un modèle qui convient (`available_inputs`, `consumes`), mais un modèle
    NOMMÉ est rendu sans être jugé (`resolve_model_choice`) — la photo d'un objet donnée à un modèle qui
    part de réglages seuls était ignorée en silence. À dire AVANT tout calcul et toute installation."""
    from wama.model_manager.models import AIModel, task_inputs
    row = AIModel.objects.filter(model_key=model_key).only('name', 'capabilities').first()
    if row is None:
        return ''
    required, optional = (set(names) for names in task_inputs(row.capabilities, task))
    given = set(given or ())

    def said(names):
        return ', '.join(f'« {ports.get(n) or n} »' for n in sorted(names))
    unread, missing = given - required - optional, required - given
    if unread:
        return (f"{row.name} ne lit pas l'entrée {said(unread)} : la retirer, ou choisir « auto » "
                "ou un modèle qui la lit.")
    if missing:
        return (f"{row.name} part de l'entrée {said(missing)}, qui n'est pas donnée : la joindre, ou choisir "
                "« auto » ou un modèle qui s'en passe.")
    return ''


def launch_model_choice(requested, **draw):
    """Le modèle d'un select DANS un process : sous « auto », celui que le lancement a retenu pour ce
    select (`ctx.setting_model(field)` — tiré une fois, celui sur lequel le squelette a choisi la
    file de l'étape et l'ordonnanceur de lot l'a groupée) ; sinon, ou quand le lancement ne le
    tranche pas (`launch_key` : « auto » qui ne se dit qu'à l'appel), `resolve_model_choice(**draw)`.
    `draw` : les arguments de `resolve_model_choice`, dont `ctx` et `field`. Né le 2026-12-13
    (marche 3b de `ROUTE §10.6` 4.5) pour le préambule généré et `play_model_choice`."""
    ctx, field = draw.get('ctx'), draw.get('field')
    if is_auto(requested) and field and callable(getattr(ctx, 'setting_model', None)):
        kept = ctx.setting_model(field)
        if kept and not is_auto(kept):
            return kept
    return resolve_model_choice(requested, **draw)


def same_model_keys(model_key: str) -> list:
    """Les clés de catalogue qui SONT le modèle de `model_key` servi ailleurs — même dépôt du Hub,
    ou sa quantification (`AIModel.hub_repos`, l'identité déclarée) —, la sienne comprise.

    Pour qui demande un AUTRE modèle (le second lecteur du Reader, 2026-12-05) : LightOnOCR en GGUF
    chez Ollama et `albert:lightonocr-3-4b` sont le même lecteur, et relire la page par l'un après
    l'autre ne croise rien. Sans identité déclarée, la clé seule."""
    if not model_key:
        return []
    try:
        from wama.model_manager.models import AIModel
        row = AIModel.objects.filter(model_key=model_key).first()
        repos = row.hub_repos() if row is not None else set()
        if not repos:
            return [model_key]
        rows = AIModel.objects.filter(is_available=True).exclude(platform_ref='')
        return [model_key] + [m.model_key for m in rows
                              if m.model_key != model_key and m.hub_repos() & repos]
    except Exception:
        logger.debug('[auto_model] identité de %s illisible', model_key, exc_info=True)
        return [model_key]


def chosen_model_relays(model_key: str, user=None) -> list:
    """Les clés par lesquelles un modèle CHOISI se joue, dans l'ordre : `model_key`, puis le MÊME
    modèle servi ailleurs (`same_model_keys`) que `user` peut employer — un distant que son profil
    ouvre au choix manuel (`allowed_cloud_keys(automatic=False)` : nommer un modèle est un
    consentement, et son jumeau est ce modèle), un local installé.

    La bascule d'un modèle choisi (décision de Fabien, 2026-12-23 : « la bascule ne doit chercher
    qu'à utiliser le modèle sélectionné en switchant de cloud distant et/ou local ») : jusque-là il
    échouait en le disant, quand ILaaS épuisait son quota pendant qu'Albert servait le même Gemma 4.
    Jamais un AUTRE modèle — ce choix-là reste celui de l'utilisateur. Les distants passent avant les
    locaux (un local est souvent une quantification), et ceux qu'une note de saturation écarte en
    dernier (`source_quota.saturation_reason`). Sans compte (le système, 2026-12-24), les distants
    que ses clés d'instance partagées ouvrent (`allowed_cloud_keys(None)`) ; un visiteur, aucun.
    Le consentement porte sur le COÛT du modèle choisi : un jumeau d'un autre coût que le choix et
    non gratuit — facturé, sur abonnement, ou de coût inconnu (le pire, `model_selector`) — n'entre
    que si l'admission AUTOMATIQUE l'ouvrirait (Fabien : « OpenRouter si gratuit ») : c'est elle qui
    arbitre le coût (`allowed_cloud_keys` : `cloud_metered_auto`, jamais l'abonnement), aucune
    règle de plus ici (relevé par la revérification du 2026-12-24)."""
    twins = [key for key in same_model_keys(model_key) if key != model_key]
    if not twins:
        return [model_key] if model_key else []
    try:
        from wama.common.services.source_quota import saturation_reason
        from wama.model_manager.models import EXECUTION_CLOUD, AIModel
        from wama.model_manager.services.cloud_models import allowed_cloud_keys
        allowed = allowed_cloud_keys(user, automatic=False)
        rows = {m.model_key: m for m in AIModel.objects.filter(model_key__in=[model_key, *twins])}
        chosen_cost = getattr(rows.get(model_key), 'cost_tier', '')
        automatic = []

        def admitted(key):
            row = rows.get(key)
            if row is None:
                return False
            if row.execution != EXECUTION_CLOUD:
                return bool(row.is_downloaded)
            if key not in allowed:
                return False
            if row.cost_tier == 'free' or row.cost_tier == chosen_cost:
                return True
            if not automatic:   # lue une fois, au premier jumeau d'un autre coût
                automatic.append(allowed_cloud_keys(user, automatic=True, available_only=False))
            return key in automatic[0]
        usable = [k for k in twins if admitted(k)]

        def order(key):
            source, _, model = key.partition(':')
            cloud = rows[key].execution == EXECUTION_CLOUD
            saturated = bool(cloud and saturation_reason(user, source, model))
            return (saturated, not cloud)
        return [model_key] + sorted(usable, key=order)
    except Exception:
        logger.debug('[auto_model] jumeaux de %s illisibles', model_key, exc_info=True)
        return [model_key]


def play_chosen_model(model_key: str, play, *, user=None, console=None):
    """Joue un modèle CHOISI, et le MÊME modèle servi ailleurs quand il échoue
    (`chosen_model_relays`) — la boucle et ses règles sont celles d'un modèle tiré
    (`play_drawn_model`) : une attente, la durée maximale ou un arrêt remontent ; quand tous
    échouent, l'erreur rendue est celle du modèle choisi. Sans jumeau utilisable, le modèle choisi
    échoue en le disant, comme avant le 2026-12-23."""
    relays = chosen_model_relays(model_key, user)
    return play_drawn_model(lambda failed: next((k for k in relays if k not in failed), ''),
                            play, console=console)


def model_for_task(task: str, requested=None, item=None, ctx=None, field=None,
                   **refinements) -> str:
    """Clé de catalogue du modèle d'un process qui n'emploie PAS le modèle de la card : celui que
    la card DÉSIGNE pour ce process (`requested`, son réglage de modèle), sinon le tirage du
    sélecteur commun parmi les modèles INSTALLÉS de `task` (VRAM du moment comprise) — '' s'il
    n'y en a aucun. `item` : la card, dont le tirage lit le curseur et le compte, comme la
    prévision de son select (`resolve_model_choice`). Jamais un nom de modèle ici.
    Né dans le composer (2026-10-16, ses process de partition et de paroles) ; commun depuis le
    2026-11-08, quand la lecture de partition du Reader en a été le second consommateur.

    `ctx` et `field` (2026-12-13, marche 3b de `ROUTE §10.6` 4.5) : dans un process, le select de la
    card qui DÉSIGNE ce modèle — sous « auto », celui que le lancement a retenu pour lui
    (`launch_model_choice`), sur lequel le squelette a choisi la file et l'ordonnanceur de lot a
    groupé l'étape ; jamais un second tirage."""
    return launch_model_choice(requested, spec={'task': task}, fallback='', item=item, ctx=ctx,
                               field=field, **refinements) or ''


@memo_per_page
def task_installed(task: str) -> bool:
    """Un modèle de `task` est-il INSTALLÉ ? Requête simple, sans tirage : la disponibilité
    (`ProcessSpec.available`) d'un process, lue pour chaque card. Commun depuis le 2026-11-08
    (composer, puis Reader)."""
    try:
        from wama.model_manager.models import AIModel
        return AIModel.objects.filter(capabilities__task=task, is_downloaded=True,
                                      is_available=True).exists()
    except Exception:
        return False


def predict_model_choice(spec):
    """PRÉVISION : le modèle qui serait retenu MAINTENANT pour ce domaine, ou None.

    Sert l'affichage sous le select (décision Fabien, handoff 2026-09-01) : même chemin
    que le tirage réel — VRAM libre, résidence, classement — pour que la prévision dise
    la vérité du lancement. Photo du moment : le lancement réévalue.

    Retour : {'id', 'name', 'vram_gb', 'origin', 'quantization'} — `id` dans l'espace de clés du
    domaine ; `origin` dit OÙ le modèle tourne (`AIModel.origin_label`, la phrase des intitulés de
    groupe du menu). Fabien, 2026-10-13 : « Prévu : qwen-3.8-27b » ne disait pas que c'était ILaaS.
    `quantization` (2026-10-29) : la PRÉCISION des poids — une quantification hérite la note de son
    modèle d'origine, et la prévision le dit (`AIModel.quantization`).
    `basis` / `unranked` (2026-11-12, Q10 marche 2, `WAMA_QUALITE §0`) : sur quoi le choix repose
    et les modèles SANS note que le tirage n'a pas pu départager (verdict « indéterminé » : ils
    auraient pu faire mieux) — dits seulement quand il y a quelque chose à dire (un modèle non
    comparé, un choix sans note, un lot qu'aucune note ne classe) ; sinon vides, et la phrase
    reste celle d'avant. Rempli par le tirage lui-même (`select_model(report=…)`).
    `same_quality` (2026-12-01) : les modèles que la mesure ne distingue pas du modèle prévu et
    qui coûtent plus — écartés pour lui (`model_selector._without_costlier_twins`) ; les dire est
    ce qui explique qu'un modèle « plus gros » ne soit pas pris.
    `below_floor` (2026-12-07) : les modèles que le seuil de qualité a écartés malgré leur vitesse
    (`model_selector._below_quality_floor`) — ce qui explique qu'un modèle plus rapide ne soit pas pris.
    `unclocked` (2026-12-19) : les modèles locaux sans vitesse apprise qui font lire le coût à la VRAM.
    """
    report = {}
    key = resolve_model_choice(AUTO, spec={**dict(spec or {}), 'report': report})
    if not key:
        return None
    source = (spec or {}).get('source')
    model_key = f'{source}:{key}' if source and ':' not in str(key) else key
    from wama.model_manager.models import AIModel
    from wama.model_manager.services.model_selector import VERDICT_UNDETERMINED
    m = AIModel.objects.filter(model_key=model_key).first()
    verdicts = report.get('verdicts') or {}
    undetermined = [k for k, verdict in verdicts.items() if verdict == VERDICT_UNDETERMINED]
    set_aside = list(report.get('set_aside') or [])
    below_floor = list(report.get('below_floor') or [])
    unclocked = list(report.get('unclocked') or [])
    names = dict(AIModel.objects.filter(
        model_key__in=undetermined + set_aside + below_floor + unclocked).values_list('model_key', 'name'))
    # Un lot d'UN modèle n'a rien comparé : rien à dire (AudioGen, seul des ambiances aujourd'hui).
    compared_lot = (len(report.get('compared') or []) + len(verdicts) + len(set_aside)
                    + len(below_floor))
    worth_saying = compared_lot >= 2 and (bool(undetermined) or bool(set_aside) or bool(below_floor)
                                          or report.get('chosen') in verdicts
                                          or report.get('stage') in ('vram', 'none'))
    return {
        'id': key,
        'name': (m.name if m else str(key)),
        'vram_gb': (m.vram_gb if m else None),
        'origin': (m.origin_label if m else ''),
        'quantization': (m.quantization if m else ''),
        'basis': report.get('basis', '') if worth_saying else '',
        'unranked': [names.get(k) or k for k in undetermined],
        'same_quality': [names.get(k) or k for k in set_aside],
        'below_floor': [names.get(k) or k for k in below_floor],
        # Lot NON CHRONOMÉTRÉ (2026-12-19, `WAMA_QUALITE §10.13` M4) : le curseur rapide/qualité a lu
        # le coût à la VRAM ; ces modèles n'ont pas encore de vitesse apprise ici.
        'unclocked': [names.get(k) or k for k in unclocked],
    }


def vram_needed_gb(model_key: str, *, offload: bool = False):
    """Besoin VRAM du modèle RÉSOLU, pour la garde du squelette de tâche
    (`run_item_task(vram_needed=…)`) : LA cascade commune `memory_manager.model_footprint_gb`
    (mesurée → source → déclarée → preset), lue sur la ligne de catalogue. None si la ligne
    manque ou si personne ne sait — pas de garde, jamais un chiffre recopié dans une app.

    `offload=False` (défaut) : le pic SANS déchargement, la borne prudente pour décider
    d'attendre. Écrite dans l'enhancer le 2026-09-21, remontée ici le 2026-10-02 avec son 2ᵉ
    consommateur : le composer, dont la 1ʳᵉ génération YuE2 réelle est partie sans rien
    déclarer sur une carte pleine — elle a échoué faute de mémoire au lieu d'attendre.
    Le squelette passe `offload=True` quand le backend du modèle déclare `OFFLOADS` (2026-11-01).
    """
    try:
        from wama.model_manager.models import AIModel
        from wama.model_manager.services.memory_manager import model_footprint_gb
        row = AIModel.objects.filter(model_key=model_key).first()
        if row is None:
            return None
        gb, _provenance = model_footprint_gb(row, offload=offload)
        return float(gb) if gb else None
    except Exception as exc:
        logger.debug('besoin VRAM de %s illisible : %s', model_key, exc)
        return None
