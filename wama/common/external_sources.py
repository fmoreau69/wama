"""external_sources — registre DÉCLARATIF des sources externes joignables par WAMA.

Ajouter une plateforme = **une entrée ici**. Avant le 2026-09-01, chaque source vivait dans le
fichier qui la consommait ; personne ne pouvait répondre à « à quoi WAMA se connecte-t-il ? »
autrement qu'en fouillant le dépôt. Idée de Fabien (01/09), les trois étapes livrées le jour même
(déclaration commune, migration des consommateurs, registre catalogué + page).

⚠ CE QUI SE DÉCLARE ICI : l'identité, l'adresse de base, le réglage qui la surcharge, la
variable portant la clé d'API, la PORTÉE (service local ou Internet — donc le traitement du
proxy), l'attribution quand une licence l'oblige.

⚠ CE QUI NE SE DÉCLARE PAS : le CLIENT. Chaque plateforme a sa forme — Artificial Analysis rend
du JSON authentifié, l'Arena un parquet HuggingFace, Ollama du HTML scrapé. Un « chargeur
générique paramétré depuis l'écran » serait à la fois fragile et une surface de requête
arbitraire côté serveur. Le parseur reste chez le consommateur ; seule son ADRESSE vient d'ici.
C'est la ligne écrite dans `benchmark_sync.SOURCES` (registre SŒUR, cf. plus bas) — elle vaut ici.

L'étape 3 (le registre catalogué `sources_externes`, nature `mesure`) vit en bas de ce module :
`probe_all()` SONDE chaque source — clé posée ? service joignable ? — et écrit son rapport dans
`logs/external_sources_report.json`. La valeur de la page est dans la sonde : un inventaire pur
n'aurait aucun bouton, la doctrine des registres le refuse.

── Ce que la mesure du 2026-09-01 a trouvé, et qui motive la brique ────────────────────────

Le handoff annonçait « 9 sources dans 7 fichiers ». Le relevé exhaustif en donne **une
vingtaine**, et surtout le défaut n'était pas seulement la dispersion, c'était la DUPLICATION :

  • `http://127.0.0.1:11434` écrit **10 fois**, dont 8 sous la forme
    `getattr(settings, 'OLLAMA_HOST', 'http://127.0.0.1:11434')` — or `settings.py` pose
    TOUJOURS cet attribut : ces 8 replis sont MORTS. Un repli qui ne se déclenche jamais est
    une fausse sécurité, et le jour où il se déclencherait il divergerait du réglage.
  • `_LJ_BASE` (échantillons ljspeech) recopié **3 fois** à l'identique.
  • `TTS_SERVICE_URL` et `WAMA_UI_SMOKE_BASE` : défaut redéclaré chez chaque appelant.

── PÉRIMÈTRE : toute source que WAMA appelle — la CLÉ peut être de l'instance OU de chacun ─────

✅ **DÉCISION de Fabien, 2026-09-22 : les connecteurs de la médiathèque (wikimedia, pixabay,
pexels, openverse, jamendo, freesound) sont des SOURCES COMMUNES de ce registre — mais chacun y
pose SA propre clé, exactement comme pour les fournisseurs LLM distants.** Ils y sont déclarés
en famille `media`, avec `user_key=True` : l'adresse, la portée (donc le proxy) et la sonde
viennent d'ici ; la clé reste celle de l'utilisateur, saisie sur « Mes connexions ».

L'historique, gardé parce qu'il dit pourquoi la frontière a bougé :
  • 2026-09-01 — exclusion écrite ici : « ce registre couvre les sources dont la configuration
    appartient à l'installation » ; la clé d'un connecteur étant « une donnée par utilisateur,
    stockée en base », les y rapatrier aurait été « uniformiser ce qui n'est pas pareil ».
  • 2026-09-15 — le CONSTAT qui fondait l'exclusion cesse d'être vrai : les fournisseurs `llm`
    (Albert, API Anthropic, abonnement Claude Code) entrent ici alors que leur clé est PAR
    UTILISATEUR, stockée en base (`accounts/api_keys.py`), et rendue à la même page par le MÊME code
    que les clés de la médiathèque (`api_keys.listing`). Le registre porte donc déjà des sources à
    clé d'utilisateur — relevé le 2026-09-21, décision rouverte, tranchée le 22/09.
  ⭐ Ce qui sépare vraiment les deux cas n'est pas la SOURCE mais le DÉTENTEUR DE LA CLÉ : c'est
    ce que dit `user_key`, pas une frontière entre registres.

⚠ Décision OUVERTE, nommée (non faite) : les clés d'utilisateur vivent dans DEUX tables —
`accounts.UserApiKey` (fournisseurs `llm`) et `media_library.UserProviderConfig` (connecteurs,
chiffrée). Les unifier, c'est migrer des secrets : une décision à part, pas un effet de bord.

── Registres VOISINS, volontairement distincts ──────────────────────────────────────────────

  • `benchmark_sync.SOURCES` déclare comment LIRE un banc (priorité, échelle, méta). Il parle
    de mesure, pas de connectivité — il devient CONSOMMATEUR d'ici pour ses adresses.
  • `http_proxy` reste la plomberie du proxy ; `proxies_for()` ci-dessous ne fait que choisir
    entre ses deux gestes d'après la portée déclarée, au lieu de laisser chaque appelant deviner.
  • `ollama_host.ollama_base()` reste le résolveur SPÉCIALISÉ d'Ollama : il porte en plus la
    réécriture WSL2 → passerelle Windows, que rien de générique ne saurait faire.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

#: Hébergement d'un fournisseur LLM (champ `hosting`) → libellé court affiché aux utilisateurs.
HOSTING = {'private': 'privé', 'sovereign': 'souverain', 'third_party': 'hébergeur tiers'}

#: L'ÉCHELLE des hébergements distants, du plus proche au plus lointain — les anneaux de la
#: présentation de WAMA (`includes/wama_presentation.html`, « La souveraineté, à plusieurs
#: niveaux ») : Local · Cloud privé · Clouds souverains · Clouds commerciaux. « Local » n'y
#: figure PAS : ce n'est pas l'hébergement d'une source distante, c'est l'exécution sur site
#: (`AIModel.execution == 'local'`), réglée par `UserProfile.cloud_policy`.
#:   • `private`     — infrastructure de l'ÉTABLISSEMENT (un serveur de l'université) : la
#:                     donnée quitte le poste, pas l'institution. ⏳ Aucune source ne le déclare
#:                     encore (2026-10-03) : la valeur existe pour que le plafond du profil et
#:                     la présentation disent la même chose le jour où une source arrive ;
#:   • `sovereign`   — hébergement public ou qualifié en France (Albert de la DINUM, ILaaS de
#:                     l'ESR, SecNumCloud) ;
#:   • `third_party` — hébergeur commercial, qui ne garde pas les requêtes et n'entraîne pas
#:                     dessus quand le fournisseur sait le demander (OpenRouter :
#:                     `no_reuse_request_body`) ;
#:   • `third_party_all` — le même, y COMPRIS les hébergeurs qui conservent les requêtes ou
#:                     s'en servent pour entraîner leurs modèles : souvent la condition des
#:                     modèles GRATUITS (servis par leur seul éditeur). Cran de PLAFOND seulement —
#:                     aucune source ne le déclare comme hébergement. Décision de Fabien,
#:                     2026-10-12 : la règle de collecte suit le choix de l'utilisateur.
#: C'est l'ORDRE qui fait la règle : un profil plafonné à un niveau admet ce niveau et tous
#: ceux qui le précèdent (`hosting_within`). Décision de Fabien, 2026-10-03.
HOSTING_SCALE = ('private', 'sovereign', 'third_party', 'third_party_all')

#: Le cran du plafond à partir duquel l'utilisateur accepte que ses requêtes soient gardées ou
#: servent à entraîner un modèle (`data_reuse_accepted`).
DATA_REUSE_CEILING = 'third_party_all'

#: Comment on DIT à l'utilisateur où tourne un modèle distant (aide sous un sélecteur de modèle,
#: `AIModel.origin_label`) — un libellé par niveau de l'échelle.
CLOUD_ORIGIN_LABELS = {
    'private': 'Cloud privé',
    'sovereign': 'Cloud souverain',
    'third_party': 'Cloud commercial',
}

#: Comment on dit qu'un modèle tourne SUR SITE (poids sur cette machine, Ollama compris) — le
#: premier anneau de la présentation, celui dont rien ne sort.
LOCAL_ORIGIN_LABEL = 'WAMA local'

#: Clé de l'origine locale dans un regroupement d'options (les distantes portent leur source).
LOCAL_ORIGIN_KEY = 'local'

#: Ce que COÛTE un modèle distant — vocabulaire UNIQUE (2026-10-10) : les choix du champ
#: `AIModel.cost_tier` en dérivent (`model_manager.models.COST_TIER_CHOICES`), et les libellés
#: d'origine ci-dessous le lisent. Une source déclare son coût (`ExternalSource.cost_tier`) ; un
#: modèle peut s'en écarter (les modèles gratuits d'OpenRouter, fournisseur facturé).
COST_TIERS = (('free', 'Gratuit (quota)'), ('metered', "Facturé à l'usage"),
              ('subscription', 'Abonnement'))


def cost_label(tier: str) -> str:
    """« gratuit (quota) », « facturé à l'usage », « abonnement » — '' pour un coût inconnu."""
    label = dict(COST_TIERS).get(tier or '', '')
    return label[:1].lower() + label[1:]


def remote_origin_label(source: str, cost_tier: str = '') -> str:
    """LE libellé d'un modèle distant, calculé de ce qui est DÉCLARÉ : hébergement · fournisseur ·
    coût — « Cloud souverain · Albert API (DINUM) · gratuit (quota) ».

    Demande de Fabien (2026-10-10) : on distinguait local / distant / souverain, jamais gratuit /
    payant, sauf par accident (« Claude Code (abonnement) » le disait dans son NOM). Un mot écrit à
    la main dans un nom vieillit ; ici chaque partie vient d'un champ — `hosting` et `label` de la
    source, le coût du MODÈLE s'il en déclare un, sinon celui de la source. Lu par les intitulés de
    groupe des sélecteurs (`model_origin`), l'aide sous le sélecteur (`AIModel.origin_label`) et le
    profil (`source_origin_label`).
    """
    declared = by_key().get(source)
    if declared is None:
        return 'Cloud'
    parts = [CLOUD_ORIGIN_LABELS.get(declared.hosting, 'Cloud'), declared.label]
    cost = cost_label(cost_tier or declared.cost_tier)
    if cost:
        parts.append(cost)
    return ' · '.join(parts)


def source_origin_label(source: str) -> str:
    """Où partent les données d'un FOURNISSEUR et ce qu'il coûte, sans son nom (que l'écran
    affiche déjà) — « Cloud souverain · gratuit (quota) ». '' pour une source qui n'est pas un
    fournisseur distant."""
    declared = by_key().get(source)
    if declared is None or declared.kind != 'llm':
        return ''
    parts = [CLOUD_ORIGIN_LABELS.get(declared.hosting, 'Cloud'), cost_label(declared.cost_tier)]
    return ' · '.join(p for p in parts if p)


def model_origin(model_key: str, execution: str = '', cost_tier: str = '') -> tuple:
    """`(clé, libellé, rang)` de l'ORIGINE d'un modèle — où son inférence a lieu.

    Un modèle exécuté sur site rend `('local', 'WAMA local', 0)`. Un modèle distant rend la
    clé de sa SOURCE déclarée et le libellé calculé `remote_origin_label` — « Cloud souverain ·
    Albert API (DINUM) · gratuit (quota) » ; `cost_tier` est celui du MODÈLE (un fournisseur
    facturé peut servir des modèles gratuits). Son rang suit l'échelle des hébergements — privé,
    souverain, commercial — pour que le plus proche soit proposé d'abord.
    C'est ce que les sélecteurs de modèle affichent en INTITULÉ de groupe (demande de Fabien,
    2026-10-05 : « on ne sait pas si on choisit un modèle local ou distant » ; le coût s'y ajoute
    le 2026-10-10).
    """
    if execution != 'cloud':
        return LOCAL_ORIGIN_KEY, LOCAL_ORIGIN_LABEL, 0
    source = (model_key or '').partition(':')[0]
    declared = by_key().get(source)
    if declared is None:
        return source or 'cloud', 'Cloud', len(HOSTING_SCALE) + 1
    rank = (HOSTING_SCALE.index(declared.hosting) + 1 if declared.hosting in HOSTING_SCALE
            else len(HOSTING_SCALE) + 1)
    return declared.key, remote_origin_label(source, cost_tier), rank


#: Plafond par défaut d'un profil : les clouds commerciaux « seulement si on les choisit,
#: jamais par défaut » (même diapositive).
HOSTING_CEILING_DEFAULT = 'sovereign'

#: Libellés du PLAFOND au profil (une formulation par niveau, dans l'ordre de l'échelle).
HOSTING_CEILING_LABELS = {
    'private': "Cloud privé seulement (serveurs de l'établissement)",
    # Ce que le niveau EST, jamais un fournisseur nommé (2026-10-13, Fabien : « Albert en dur…
    # pas homogène avec les autres choix ») — ILaaS est souverain lui aussi, et la liste s'allonge.
    'sovereign': "Jusqu'aux clouds souverains (hébergés et opérés en France)",
    'third_party': "Jusqu'aux clouds commerciaux, sans conservation de mes données",
    'third_party_all': "Jusqu'aux clouds commerciaux, même s'ils gardent ou réutilisent mes données",
}

#: Ce que l'utilisateur doit SAVOIR avant de choisir le dernier cran — affiché sous le plafond, au
#: profil (2026-10-12).
DATA_REUSE_WARNING = (
    "Au dernier niveau, un hébergeur commercial peut conserver vos requêtes (textes, documents "
    "envoyés) et s'en servir pour entraîner ses modèles. C'est souvent la condition des modèles "
    "gratuits. N'y envoyez rien de confidentiel ni de personnel.")


def hosting_within(hosting: str, ceiling: str) -> bool:
    """`hosting` est-il admis par un profil plafonné à `ceiling` ?

    Un hébergement INCONNU ou vide n'est admis par aucun plafond : une source qui ne dit pas où
    partent les données ne passe pas au bénéfice du doute. Un plafond inconnu vaut le défaut.
    """
    if hosting not in HOSTING_SCALE:
        return False
    if ceiling not in HOSTING_SCALE:
        ceiling = HOSTING_CEILING_DEFAULT
    return HOSTING_SCALE.index(hosting) <= HOSTING_SCALE.index(ceiling)


def data_reuse_accepted(ceiling: str) -> bool:
    """Un profil plafonné à `ceiling` accepte-t-il qu'un hébergeur garde ou réutilise ses
    requêtes ? Seulement au dernier cran ; un plafond inconnu vaut le défaut, donc non."""
    return ceiling == DATA_REUSE_CEILING

#: Portées. `LOCAL` = service tournant sur la machine (ou l'hôte) : le proxy doit être
#: NEUTRALISÉ, sans quoi il répond sa page d'erreur HTML à la place du service (incident
#: mesuré le 2026-08-31 sur le TTS : 90 s de repli en-process et de la VRAM prise côté web,
#: alors que le service répondait parfaitement). `OUTBOUND` = Internet, à travers le proxy UGE.
LOCAL = 'local'
OUTBOUND = 'outbound'

#: TYPES de source — ce à quoi elle SERT. Jusqu'au 2026-09-02 cette famille n'existait que
#: dans les commentaires de séparation de `SOURCES` (« Services locaux », « Bancs de
#: performance »…) : la page ne pouvait donc filtrer que par PORTÉE (locale/sortante), un axe
#: technique qui ne dit rien de l'usage. Une famille lisible uniquement dans le code est une
#: facette perdue pour l'écran. Clé = valeur de `data-f-type` ; libellé = option du select.
KINDS = {
    'service':   'Service local',
    'llm':       'Fournisseur LLM',
    'catalogue': 'Catalogue de modèles',
    'banc':      'Banc de performance',
    'poids':     'Outillage et poids',
    'audit':     'Audit de sécurité',
    'recherche': 'Recherche web',
    'media':     'Banque de médias',
    #: Jeux de données dont WAMA tire de la MATIÈRE (voix de référence, corpus) — distinct de
    #: `catalogue`, qui référence des MODÈLES. Ouvert le 2026-09-27 avec Mozilla Data
    #: Collective : y ranger un corpus de voix sous « Catalogue de modèles » aurait fait mentir
    #: la facette de la page des sources, que cette table remplit.
    'corpus':    'Corpus de données',
    #: Référentiels CARTOGRAPHIQUES publics (2026-12-31) : routes, bâtiments, orthophotos, altitudes. Ils
    #: rendent la géométrie d'un lieu, pas un corpus.
    'geo':       'Référentiel géographique',
    #: Nuages de FICHIERS montés au filemanager comme un dossier (Nextcloud, WebDAV — rclone,
    #: 2026-10-10, `filemanager/remote_mounts.py`). L'adresse et les identifiants sont ceux que
    #: l'utilisateur saisit en connectant le dossier, et le secret vit sur le MONTAGE (chiffré),
    #: pas au profil : un même compte peut connecter plusieurs nuages.
    'stockage':  'Stockage de fichiers',
    #: Bases de PUBLICATIONS scientifiques (2026-12-01, décisions de Fabien D2/D4/D11 du ROADMAP
    #: §33) : ce qu'interroge le Bibliographer, et l'outil de recherche de publications de
    #: l'assistant. Une famille à part de `recherche` : ces sources rendent des NOTICES (DOI,
    #: auteurs, références), pas des pages web.
    'publications': 'Publications scientifiques',
    #: Service d'embeddings et de RAG DISTANT dont la clé se pose AVANT que WAMA ne s'en serve
    #: (2026-10-13, ILaaS) : famille à part de `llm` exprès — une source `llm` fait lire ses
    #: modèles dès que sa clé est posée (`api_keys.store_key`) et ses modèles de chat entrent au
    #: tirage de l'assistant. L'usage (embeddings de la mémoire, fournisseur cloud) se tranche
    #: avec le routage des modèles cloud (`ROADMAP §8d`, sélection automatique, étape 7).
    'rag':       'Embeddings et RAG',
    #: Serveurs d'outils MCP écrits par des TIERS, dont l'assistant est le client (2026-12-24,
    #: `common/services/mcp_external.py`) — ceux de WAMA (`wama_mcp`, `wama_mcp_dev`) sont des services.
    'mcp':       'Programme piloté (MCP)',
}


@dataclass(frozen=True)
class Quota:
    """Une limite de débit DÉCLARÉE sur une source (`ExternalSource.quotas`) — lue par la brique
    commune `common/services/source_quota.py`, qui compte et apprend le reste (2026-10-14).

    `count` par `window_s` secondes, en `unit` ('requests' ou 'tokens'). `models` : préfixe ou
    suffixe des modèles visés ('' = tous ; ':free' = ceux qui finissent ainsi). `per_model` :
    chaque modèle a son propre compteur ; sinon les modèles visés en partagent UN — c'est ce qui
    distingue la limite par modèle (Albert, Claude) du quota d'un groupe (les gratuits
    d'OpenRouter). Ne déclarer qu'une limite DOCUMENTÉE ou MESURÉE : celle qu'on ignore
    s'apprend au premier refus réel.
    """
    count: int
    window_s: int
    unit: str = 'requests'
    models: str = ''
    per_model: bool = False

    def applies_to(self, model: str) -> bool:
        if not self.models:
            return True
        model = model or ''
        return model.startswith(self.models) or model.endswith(self.models)

    def bucket(self, model: str) -> str:
        """Le compteur que ce plafond lit : celui du modèle, ou celui du groupe qu'il vise."""
        if self.per_model:
            return f'm:{model or ""}'
        return f'g:{self.models or "*"}'


@dataclass(frozen=True)
class ExternalSource:
    """Une source externe : ce qu'elle est et comment on l'adresse — jamais comment on la lit."""

    key: str
    #: Nom lisible — sert aux écrans et aux attributions.
    label: str
    #: Adresse de base par DÉFAUT. Surchargée par `setting` puis `env` (cf. `base_url`).
    base: str
    #: Une ligne : à quoi elle sert dans WAMA.
    usage: str
    #: Clé de `KINDS` — la famille d'USAGE (facette « Type » de la page).
    kind: str = 'poids'
    #: `LOCAL` ou `OUTBOUND` — décide du traitement du proxy, jamais laissé à l'appelant.
    scope: str = OUTBOUND
    #: Réglage Django qui surcharge `base` (prioritaire sur `env`).
    setting: str = ''
    #: Variable d'environnement qui surcharge `base` quand aucun réglage Django ne la porte.
    env: str = ''
    #: Variable d'environnement portant la clé d'API. '' = source anonyme.
    api_key_env: str = ''
    #: Page où l'on obtient une clé — affichée à côté du champ de saisie du profil.
    api_key_help_url: str = ''
    #: La clé de l'instance est FACULTATIVE (2026-10-12, décision de Fabien) : la source répond
    #: sans elle, la clé ne fait que relever un quota (API GitHub : 60 appels/h anonymes, 5000
    #: avec un jeton). Sans ce drapeau, déclarer `api_key_env` rendait la source « non
    #: configurée » tant que personne ne posait de clé — ce qui la gardait hors du registre.
    api_key_optional: bool = False
    #: Fournisseur LLM : où partent les données — une valeur de `HOSTING_SCALE` ('private',
    #: 'sovereign' — hébergement de l'État —, 'third_party'). Une clé d'API suffit à faire d'une
    #: source un service DISTANT (Fabien, 15/09).
    hosting: str = ''
    #: Fournisseur LLM : coût de ses modèles (valeurs de `AIModel.cost_tier`).
    cost_tier: str = ''
    #: Fournisseur LLM : protocole de sa liste de modèles — 'openai' (Albert), 'anthropic' (API
    #: Anthropic, clé `x-api-key`), 'claude_cli' (jeton OAuth d'abonnement).
    protocol: str = ''
    #: Type des modèles quand le fournisseur ne le dit pas (tag de tâche HuggingFace).
    default_remote_type: str = ''
    #: PLATEFORME de modèles (2026-10-22) : chemin de la FICHE publique d'un modèle, relatif à
    #: l'adresse de la source — `{id}` = l'identifiant que porte `AIModel.platform_ref`
    #: (`huggingface:org/repo` → `org/repo`). '' = la source ne publie pas de fiches de modèles.
    #: C'est ce qui fait d'une source une plateforme au sens de `platform_ref` (`model_platforms`) :
    #: la table plateforme → gabarit d'adresse et les noms des plateformes vivaient en double dans
    #: `AIModel` (`_URL_PAR_PLATEFORME`, `platform_label`), sous d'autres libellés.
    model_page: str = ''
    #: Le préfixe de `platform_ref` qui désigne cette source quand il n'est pas sa clé : une fiche
    #: `ollama:<famille>` est celle du SITE (`ollama_site`), pas du moteur local (`ollama`).
    platform_ref_prefix: str = ''
    #: Fournisseur LLM : modèle appelé quand l'appelant n'en nomme aucun (`llm_utils.
    #: default_cloud_model`, 2026-10-07 — ex-entrée de `CLOUD_DEFAULT_MODELS`, chantier 5 de
    #: `WAMA_HARNESS.md`). ⚠ Un nom de modèle vieillit : le fournisseur le retire.
    default_model: str = ''
    #: Libellé du champ de saisie sur « Mes connexions » ('' = « Clé d'API »).
    api_key_label: str = ''
    #: Début de toute clé que délivre ce fournisseur ('' = forme inconnue, rien n'est contrôlé).
    #: Une clé saisie qui ne commence pas ainsi est refusée au dépôt (`api_keys.key_shape_error`) :
    #: c'est une copie TRONQUÉE. Vécu le 2026-10-26 : le jeton d'abonnement Claude d'un profil,
    #: collé le 15/09, n'avait pas son début (92 caractères, sans `sk-ant-oat01-`) — refusé par
    #: l'API (401) dès qu'il a enfin atteint le CLI. N'y écrire qu'un préfixe MESURÉ sur des clés
    #: réelles, et le plus court qui les distingue (la version qui suit peut changer).
    api_key_prefix: str = ''
    #: La clé est posée par CHAQUE UTILISATEUR, sur « Mes connexions » (2026-09-22). Indépendant de
    #: `api_key_env`, qui dit la clé de l'INSTANCE : une source `llm` porte les deux (l'instance
    #: ne sert qu'aux usages sans utilisateur), un connecteur de la médiathèque seulement la
    #: sienne. Sans ce champ, une source sans `api_key_env` passait pour ANONYME — donc
    #: « configurée » — alors qu'elle attend la clé de chacun.
    user_key: bool = False
    #: La clé d'INSTANCE peut être PARTAGÉE avec tous les comptes (2026-10-07) : l'admin la pose
    #: sur la page « Sources externes » et coche « partager » (`accounts.InstanceApiKey.shared`) ;
    #: un compte qui a posé SA clé garde la sienne. Réservé aux fournisseurs qui délivrent des
    #: clés d'APPLICATION (ILaaS) — jamais à ceux dont le quota est par personne (Albert, 15/09).
    shareable: bool = False
    #: L'ADRESSE se pose sur la page « Sources externes » par un admin (2026-10-10, demande de
    #: Fabien), et y prime sur le réglage et le `.env` (`accounts.InstanceApiKey.base_url`).
    #: ⚠ Ne le déclarer que pour une source dont TOUS les consommateurs passent par `base_url()`
    #: et dont l'adresse est un CHOIX (quel fournisseur, quelle instance) : relevé du jour —
    #: Ollama est lu par l'environnement d'abord (`assistant_engine`) et réécrit pour WSL2
    #: (`ollama_host`), et l'adresse d'un service local (TTS, MCP) est celle où le script de
    #: démarrage le LANCE. La page y afficherait une adresse que rien n'emploierait.
    address_editable: bool = False
    #: Le défaut déclaré n'est qu'un EXEMPLE (adresse propre à chaque établissement, absente d'un
    #: dépôt public) : tant qu'aucune adresse n'est posée, la source n'est pas configurée.
    address_required: bool = False
    #: Réservé aux développeurs (abonnement Claude Code : accès au dépôt ; une médiathèque à l'essai,
    #: `providers/registry.usable_by`).
    developer_only: bool = False
    #: La source SERT des modèles de PLUSIEURS tâches sous un même moteur, hors du processus WAMA
    #: (2026-10-07) : Ollama héberge chat, embeddings et OCR (`glm-ocr`) comme Albert héberge
    #: chat, embeddings, OCR et parole. Lu par la résolution des backends
    #: (`backend_inventory.resolve_entry`) : un backend lié au contrat d'UNE tâche n'y exécute
    #: que celle-là — sans quoi il deviendrait « le seul backend du moteur » pour les modèles de
    #: TOUTES ses tâches. Un fournisseur LLM (`kind='llm'`) l'est par nature (`serves_many_tasks`).
    multi_task: bool = False
    #: Fournisseur LLM SANS liste de modèles (protocole `claude_cli`) : les modèles qu'il sert,
    #: DÉCLARÉS ici — `(id, nom, description)`. `cloud_models.declared_listing` en fait les
    #: lignes du catalogue (2026-09-16 : « l'abonnement = ligne DÉCLARÉE »). Vide = une seule
    #: ligne `default`. ⚠ N'y écrire que des identifiants que le fournisseur ACCEPTE, vérifiés
    #: sur lui : ils partent tels quels dans son appel.
    declared_models: tuple = ()
    #: Fournisseur LLM : champs AJOUTÉS au corps d'une requête de conversation pour qu'aucun
    #: hébergeur ne garde ni n'entraîne sur les données (OpenRouter, 2026-10-10), lus par
    #: `llm_utils.llm_chat`. Envoyés SAUF si l'utilisateur a accepté cette réutilisation au
    #: plafond de son profil (`data_reuse_accepted`, 2026-10-12) ; toujours envoyés sans
    #: utilisateur (clé d'instance). Chaîne JSON (et non dict) : la source est figée, donc hachable.
    no_reuse_request_body: str = ''
    #: Fournisseur LLM : ses modèles GRATUITS ne sont servis qu'à qui accepte que ses requêtes
    #: servent à entraîner (OpenRouter, mesuré le 2026-10-12 : sous `no_reuse_request_body`, un
    #: modèle `:free` répond 404 « No endpoints found matching your data policy (Free model
    #: training) »). Le tirage automatique ne les retient donc qu'au dernier cran du plafond
    #: (`cloud_models.allowed_cloud_keys`) — sinon il tirerait un modèle voué à l'échec.
    free_models_need_data_reuse: bool = False
    #: Serveur MCP externe : variable d'environnement portant la COMMANDE qui le lance (stdio). C'est
    #: une ligne exécutée par WAMA : elle ne se saisit nulle part dans l'interface.
    mcp_command_env: str = ''
    #: Serveur MCP externe : outils qui demandent l'accord de l'utilisateur alors que le serveur les
    #: annonce en lecture seule — relevés en LISANT ce qu'ils font.
    mcp_ask_first: tuple = ()
    #: Serveur MCP externe : l'outil de LECTURE qui montre l'état du programme en image, et ses arguments —
    #: `(nom, ((argument, valeur), …))`. WAMA l'appelle après une action accordée (`mcp_external.look_after`).
    mcp_view: tuple = ()
    #: Serveur MCP externe : le REGARD de WAMA sur l'état du programme (2026-12-25) — `(outil qui exécute du
    #: code, son argument, script, ce qu'il montre et mesure)`, le script étant un fichier de
    #: `common/program_scripts/` qui ne change rien. Offert à l'assistant comme un outil de LECTURE
    #: (`mcp_<source>_inspect`) et pris après chaque action, `mcp_view` ne servant plus que s'il échoue.
    mcp_inspect: tuple = ()
    #: Serveur MCP externe : ce que le modèle doit savoir du programme et que ses outils ne disent pas
    #: (une phrase, en anglais comme le prompt) — chaque ligne vient d'un échec constaté.
    mcp_note: str = ''
    #: Serveur MCP externe, MODE AUTO des accords (`mcp_external.approval_reasons`, 2026-12-25) : les outils
    #: qui exécutent du CODE PYTHON et l'argument qui le porte — `((outil, argument), …)`. Leur appel part
    #: sans accord quand la lecture du code n'y relève aucun risque ; tout autre outil qui écrit demande
    #: l'accord, comme avant.
    mcp_code_args: tuple = ()
    #: … les modules que ce code peut importer sans demander (ceux du programme : `bpy`…).
    mcp_code_modules: tuple = ()
    #: … les NOMS d'attribut ou d'argument nommé qui, dans ce programme, touchent aux fichiers, au réseau,
    #: au code chargé ou retirent ce que l'utilisateur a construit — un nom finissant par `*` est un préfixe.
    #: Relevés en lisant l'API du programme ; un nom de trop fait demander l'accord. Un nom qui commence par
    #: `*` est un suffixe ; encadré (`*delete*`), un nom contenu.
    mcp_code_risky_names: tuple = ()
    #: … les ESPACES D'APPELS dont seuls quelques membres partent sans accord — `((chemin, (membres, …)),
    #: …)` : `('bpy.ops', ('mesh', …))` laisse partir `bpy.ops.mesh.…`, jamais `bpy.ops.render.…`. La LISTE
    #: BLANCHE de ce qui agit (2026-12-25, relecture à neuf : une liste de noms risqués en laisse toujours
    #: passer un) ; le module qui porte l'espace ne se manie qu'en accès direct (`bpy.x`), jamais en alias.
    mcp_code_gates: tuple = ()
    #: … les DÉPLACEMENTS : `((retrait, ajout), …)` — un appel `.<retrait>(x)` n'est pas un retrait quand
    #: le même code appelle `.<ajout>(x)` sur la même valeur, en instruction sans condition, APRÈS le retrait
    #: et sur une collection nommée sans appel (Blender : `unlink` puis `link`, l'objet change de collection ;
    #: resserré à la seconde relecture à neuf). Mesuré le 2026-12-25 : quatre des douze codes de la veille.
    mcp_code_moves: tuple = ()
    #: … la COPIE du travail ouvert, prise par WAMA une fois par demande avant la première action qui écrit :
    #: `(outil, ((argument, valeur), …))`, qui rend `{'saved': <nom du fichier>}` — le nom seul : le chemin
    #: porte le nom du compte, et le résultat va au modèle, parfois distant (2026-12-25, accord de Fabien).
    mcp_backup: tuple = ()
    #: … ceux des noms risqués qu'une copie rend RÉVERSIBLES (retirer un objet) : la copie faite, ils
    #: n'attendent plus l'accord en mode auto ; sans elle, ils l'attendent.
    mcp_code_restorable: tuple = ()
    #: … les espaces de CLASSES du programme (Blender : `bpy.types`) : y écrire un membre (`VIEW3D_HT_header.draw
    #: = …`, `bpy.types.Scene.x = …`) ou y accrocher une fonction (`VIEW3D_MT_add.append(f)`) change le
    #: programme lui-même, HORS du fichier — aucune copie ne le rend : l'accord est demandé (reste de la
    #: quatrième relecture à neuf, soldé le 2026-12-25). Une classe rangée sous un autre nom ne se lit plus.
    mcp_code_classes: tuple = ()
    #: Serveur MCP AJOUTÉ par un administrateur (`added_mcp_servers`) : les outils qu'il a validés comme
    #: de simples lectures — `((nom, empreinte), …)`. Tout autre demande l'accord, quoi que le serveur
    #: annonce. None = serveur déclaré ici, lu dans sa source : son annonce vaut, sauf `mcp_ask_first`.
    mcp_reads: tuple | None = None
    #: Service WAMA : ce que l'arrêter change pour l'utilisateur, montré avant de le faire (model manager).
    when_off: str = ''
    #: Fournisseur LLM : attente, en secondes, après un refus de débit (HTTP 429) qui ne dit pas
    #: quand recommencer (`Retry-After`) — MESURÉE sur le fournisseur ; 0 = l'attente commune
    #: (`llm_utils.RATE_LIMIT_WAIT_S`). Chantier 5 ③ de `WAMA_HARNESS.md` (2026-10-11) : la
    #: reprise est le seul profil qui diffère d'un fournisseur à l'autre ; le DÉLAI, lui, reste
    #: celui de l'appelant (un tour interactif n'attend pas comme une tâche).
    rate_limit_wait_s: float = 0.0
    #: Fournisseur LLM : la plus grosse requête qu'il ait ACCEPTÉE, en octets — MESURÉE ; 0 = non mesuré,
    #: rien n'est allégé. Au-delà, les images d'un appel s'allègent (`llm_utils.with_image_parts`).
    max_request_bytes: int = 0
    #: Limites de débit DOCUMENTÉES ou MESURÉES (`Quota`) — la source les porte par défaut, un
    #: `Quota` peut ne viser que certains modèles. Vide = rien d'annoncé : le compte commun
    #: (`source_quota`) n'écarte alors la source qu'après un premier refus réel, dont il apprend
    #: le plafond (`ROADMAP §8d` étape 3, 2026-10-14).
    quotas: tuple = ()
    #: Fournisseur LLM : les outils de l'assistant lui sont DÉCLARÉS au format standard
    #: (`tools=`, appels rendus nommés dans `tool_calls`) en plus de la liste du prompt
    #: (2026-10-11). Mesuré sur Albert/gpt-oss : sans déclaration, son appel d'outil natif
    #: arrivait sans nom, rangé dans le raisonnement — réponse vide environ 2 fois sur 3 ; déclarés,
    #: 81 outils acceptés et l'appel rendu nommé. Ne le poser que MESURÉ sur le fournisseur.
    #: ⚠ PAR MODÈLE, jamais pour toute la source (2026-10-11, le soir même) : posé pour Albert
    #: entier, il a rendu l'assistant MUET sur les deux autres modèles mesurés — deepseek-v4-flash
    #: (tiré en « auto ») annonçait « je vais chercher le fichier » puis s'arrêtait sans appel,
    #: gemma-4-31b rendait vide ; 0 appel sur 3 chacun, contre 3 sur 3 par la liste du prompt.
    #: D'où un tuple d'identifiants de modèles MESURÉS (sans préfixe de protocole).
    #: La mesure a son outil depuis le 2026-10-23 : `manage.py llm_gateway_check --provider <source>
    #: --model <id> --tools --user <compte> --repeat 3` (la liste même que l'assistant envoie, la clé
    #: et le profil du compte) — elle rejoue le cas deepseek (muet) et gpt-oss (nommé).
    native_tools: tuple = ()
    #: …et ceux d'entre eux MESURÉS aussi sûrs par l'index du prompt SEUL, sans rien déclarer (2026-12-25 :
    #: 18 tours réels rejoués, mêmes choix d'outils) : ils reçoivent un quart de jetons de moins et
    #: répondent plus vite. Les autres de `native_tools` reçoivent en plus les NOMS déclarés, sans quoi
    #: gpt-oss perd son appel, deepseek rend vide et mistral-small écrit des arguments faux.
    tools_from_index: tuple = ()
    #: Fournisseur LLM : l'effort de raisonnement (`reasoning_effort`, protocole OpenAI) qui coupe
    #: le plus la réflexion d'un modèle qui raisonne par défaut — `((identifiant, effort), …)`,
    #: lu par `llm_utils.llm_chat` quand l'appelant demande `think=False` (une sortie JSON, que la
    #: réflexion vidait en épuisant le budget ; l'assistant sous le cran Qualité de son curseur,
    #: depuis le 2026-11-02). PAR MODÈLE et MESURÉ, comme `native_tools` :
    #: mesuré le 2026-11-02, gemma-4-31b chez ILaaS ne raisonne pas sans effort et SE MET à
    #: raisonner quand il en reçoit un (194 jetons de réflexion sur une extraction JSON). Un modèle
    #: déclaré ici raisonne : sa fiche porte la capacité `thinking` (`cloud_models.model_info_for`).
    lowest_reasoning_effort: tuple = ()
    #: Attribution EXIGÉE par la licence de la source. Une obligation, pas une politesse.
    attribution: str = ''
    #: Service DISTANT : la page de ses conditions d'usage. Un modèle servi n'a pas de licence de
    #: poids à tenir ici — le service la gère ; WAMA tient les conditions du SERVICE (décision de
    #: Fabien, 2026-11-15), lues par l'audit des licences (`license_audit.service_terms`). N'y
    #: écrire qu'une adresse VÉRIFIÉE sur le site du service ; '' = conditions non établies.
    terms_url: str = ''
    #: Un PROGRAMME que la personne installe sur son poste : la page de téléchargement de son éditeur
    #: (Fabien, 2026-12-28 : « on propose juste le lien, l'utilisateur installe et WAMA se connecte »).
    #: WAMA ne télécharge ni n'installe rien. À déclarer seulement pour un programme que WAMA sait relier.
    download_page: str = ''
    #: Document portant l'intention, quand elle est écrite quelque part.
    doc: str = ''

    def catalogue_model_id(self, model: str) -> str:
        """L'identifiant d'un modèle de cette source tel que le CATALOGUE le porte — `model` sans
        le préfixe de PROTOCOLE que LiteLLM lui ajoute (`openai/gpt-oss-120b` → `gpt-oss-120b`,
        l'inverse exact de `llm_chat`). Jamais tout ce qui précède un « / » : il fait partie d'un
        identifiant OpenRouter (`qwen/qwen3…`) — la coupe au dernier « / » ne reconnaissait aucun
        d'eux dans `native_tools` (2026-10-23)."""
        prefix = f'{self.protocol}/'
        model = model or ''
        return model[len(prefix):] if self.protocol and model.startswith(prefix) else model

    def reasoning_effort_off(self, model: str) -> str:
        """L'effort qui coupe le plus la réflexion de `model` (`lowest_reasoning_effort`), ou ''
        quand rien n'est mesuré pour lui — rien n'est alors envoyé."""
        model_id = self.catalogue_model_id(model)
        return dict(self.lowest_reasoning_effort).get(model_id, '') if model_id else ''


#: ⚠ ORDRE : par famille, pour la lecture. Aucun code ne dépend de l'ordre.
#: La copie de la scène de Blender (`mcp_backup`) : à part, le fichier ouvert ne change pas ; les vingt
#: dernières sont gardées dans le dossier de données de Blender, la PREMIÈRE du jour de chaque fichier, et
#: toutes celles des trois dernières heures (quatrième et cinquième relectures à neuf, 2026-12-25 : une copie
#: est prise avant chaque retrait qui suit une écriture — une longue demande en prenait plus de vingt, et la
#: rotation effaçait le point de retour d'avant son premier retrait ; une copie qu'on ne peut effacer ne fait
#: pas échouer la nouvelle). Une image peinte et non enregistrée n'est pas dans le `.blend` : ses PIXELS sont
#: copiés à côté (`Image.save(save_copy=True)` — éprouvé le 2026-12-25 sur Blender 5.3 séparé : image
#: générée et image lue d'un fichier, `is_dirty`, `filepath` et `source` inchangés, pixels relus égaux),
#: et partent avec leur copie à la rotation. Seule une image dont la copie ÉCHOUE est nommée
#: (`images_not_saved`) : un code qui retire en pouvant l'atteindre (`.image`, `images`, `batch_remove`,
#: `user_…`) attend alors l'accord. Éprouvé sur Blender 5.3 (2026-12-25), 0,1 s.
BLENDER_BACKUP = '''\
import bpy, datetime, pathlib, time
folder = pathlib.Path(bpy.utils.user_resource('DATAFILES', path='wama_backups', create=True))
stem = pathlib.Path(bpy.data.filepath).stem or 'untitled'
path = folder / f'wama_{datetime.datetime.now():%Y%m%d_%H%M%S_%f}_{stem}.blend'
bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True, compress=True)
if not path.is_file() or not path.stat().st_size:
    raise RuntimeError('the copy was not written')
result = {'saved': path.name, 'images_beside': [], 'images_not_saved': []}
for index, image in enumerate(i for i in bpy.data.images if i.is_dirty):
    # Sans perte : OpenEXR pour une image flottante, PNG sinon (le format de l'image, un JPEG, perdrait) ;
    # un numéro dans le nom (`Tex.001` et `Tex 001` y donnent le même).
    kept, fmt = image.file_format, ('OPEN_EXR' if image.is_float else 'PNG')
    beside = folder / f"{path.stem}__{index:02d}_{bpy.path.clean_name(image.name)}.{'exr' if image.is_float else 'png'}"
    try:
        image.file_format = fmt
        image.save(filepath=str(beside), save_copy=True)
        result['images_beside'].append(beside.name)
    except Exception:
        result['images_not_saved'].append(image.name)
    finally:
        image.file_format = kept
copies = sorted(folder.glob('wama_*.blend'))
today, first, recent = f'wama_{datetime.datetime.now():%Y%m%d}_', {}, time.time() - 3 * 3600
for copy in copies:
    if copy.name.startswith(today):
        first.setdefault(copy.name.split('_', 4)[-1], copy)
for old in set(copies[:-20]) - set(first.values()):
    try:
        if old.is_file() and old.stat().st_mtime < recent:
            for beside in [b for b in folder.iterdir() if b.name.startswith(old.stem + '__')]:
                beside.unlink()
            old.unlink()
    except OSError:
        pass
'''

SOURCES: tuple[ExternalSource, ...] = (
    # ── Services LOCAUX ─────────────────────────────────────────────────────────────────
    ExternalSource(
        'ollama', 'Ollama (hôte)', 'http://127.0.0.1:11434',
        "Moteur LLM local — assistant, describer, reader, prospection de modèles",
        kind='service', scope=LOCAL, setting='OLLAMA_HOST', env='OLLAMA_HOST', multi_task=True,
        doc='docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md'),
    ExternalSource(
        'tts_service', 'Service TTS WAMA', 'http://localhost:8001',
        "Vocalisation hors du process web (évite de charger un modèle dans gunicorn)",
        kind='service', scope=LOCAL, setting='TTS_SERVICE_URL', env='TTS_SERVICE_URL',
        when_off="L'assistant et les apps de synthèse vocale n'ont plus de voix."),
    ExternalSource(
        'vector_service', 'Service de vectorisation WAMA', 'http://127.0.0.1:8002',
        "Embeddings texte et médias hors des process web et workers (RAG, recherche par contenu)",
        kind='service', scope=LOCAL, setting='VECTOR_SERVICE_URL', env='VECTOR_SERVICE_URL',
        doc='docs/construction/ia/WAMA_MEMORY.md',
        when_off="Le RAG et la recherche par contenu passent par le processus appelant."),
    ExternalSource(
        'privacy_service', 'Service de confidentialité WAMA', 'http://127.0.0.1:8003',
        "Détection des données personnelles d'un texte hors des process web et workers (union "
        "de détecteurs orchestrée par Presidio, modèles gardés chargés)",
        kind='service', scope=LOCAL, setting='PRIVACY_SERVICE_URL', env='PRIVACY_SERVICE_URL',
        doc='docs/construction/suivi/ROADMAP.md',
        when_off="La détection des données personnelles charge ses modèles dans le processus appelant."),
    ExternalSource(
        'tensorflow_service', 'Service TensorFlow WAMA', 'http://127.0.0.1:8004',
        "Les modèles TensorFlow sur la carte, seuls dans leur processus (DeepFace, FER) : "
        "TensorFlow ne rend sa mémoire qu'en s'arrêtant, et ne cohabite pas avec PyTorch",
        kind='service', scope=LOCAL, setting='TENSORFLOW_SERVICE_URL',
        env='TENSORFLOW_SERVICE_URL',
        doc='docs/construction/architecture/WAMA_MANIFEST_SPEC.md',
        when_off="Le Face Analyzer tourne sur le processeur, plus lentement."),
    # 2026-12-19 (demande de Fabien : le service de traduction dans la liste, « un alignement
    # parfait entre tous les services ») : le traducteur LOCAL dans son processus, à la demande.
    ExternalSource(
        'translation_service', 'Service de traduction WAMA', 'http://127.0.0.1:8005',
        "Le traducteur local (translategemma, Ollama hôte) hors des process web et workers — repli "
        "du traducteur souverain par défaut, et choix d'une card qui le désigne",
        kind='service', scope=LOCAL, setting='TRANSLATION_SERVICE_URL',
        env='TRANSLATION_SERVICE_URL', doc='docs/construction/ia/WAMA_LLM.md',
        when_off="La traduction locale passe par le processus appelant."),
    ExternalSource(
        'wama_self', 'WAMA (cette instance)', 'http://127.0.0.1:8000',
        "WAMA s'interroge lui-même : smoke navigateur, matrice de droits",
        kind='service', scope=LOCAL, env='WAMA_UI_SMOKE_BASE'),
    # 2026-09-15 : WAMA SERVEUR d'outils MCP (ROADMAP §8d Phase 3). Process à part
    # (`manage.py run_mcp_server`), comme le service TTS : son adresse vit ici, pas chez ses
    # clients (Claude Code, IDE, moteur de l'assistant).
    ExternalSource(
        'wama_mcp', 'Serveur MCP WAMA', 'http://127.0.0.1:8770',
        "Les outils tool_api exposés en MCP — même contrat pour tout client (Claude Code, IDE, "
        "assistant)", kind='service', scope=LOCAL, env='WAMA_MCP_URL',
        when_off="Les clients MCP externes (Claude Code, IDE) n'ont plus les outils de WAMA.",
        doc='docs/construction/suivi/ROADMAP.md'),
    # Serveur des outils de DÉVELOPPEMENT : un AUTRE process (ROADMAP §16 — jamais chargé dans
    # le process de prod), donc une autre adresse.
    ExternalSource(
        'wama_mcp_dev', 'Serveur MCP WAMA — développement', 'http://127.0.0.1:8771',
        "Outils de développement (rôles wama-dev-ai, bac à sable d'apps) — process séparé, "
        "réservé aux développeurs", kind='service', scope=LOCAL, env='WAMA_MCP_DEV_URL',
        when_off="L'assistant répond normalement, mais sans outil de développement ; les tâches "
                 "de fond déjà lancées continuent.",
        doc='docs/construction/suivi/ROADMAP.md'),

    # ── Programmes pilotés par l'assistant (MCP) ────────────────────────────────────────
    # 2026-12-24 (demande de Fabien) : le serveur OFFICIEL de Blender (Blender Lab,
    # projects.blender.org/lab/blender_mcp). ⚠ Le paquet `blender-mcp` de PyPI est un AUTRE
    # projet, communautaire. `render_viewport_to_path` s'annonce en lecture seule et ÉCRIT un fichier
    # au chemin qu'on lui donne (lu dans sa source, commit dbbf836a).
    ExternalSource(
        'blender', 'Blender', 'http://127.0.0.1:9877',
        "Piloter Blender depuis l'assistant : lire la scène, exécuter du Python (en mode auto, le code "
        "que sa lecture voit toucher aux fichiers, au réseau ou à la configuration attend l'accord ; un "
        "retrait part seul une fois la scène copiée) — réservé aux administrateurs", kind='mcp', scope=LOCAL,
        env='WAMA_BLENDER_MCP_URL', mcp_command_env='WAMA_BLENDER_MCP_COMMAND',
        address_required=True, mcp_ask_first=('render_viewport_to_path',),
        # Le MODE AUTO (2026-12-25, Fabien : « à chaque nouvelle proposition, je dois valider ») : les 12
        # appels de son fil du 2026-12-24 n'importaient que `bpy` et `mathutils`, n'appelaient que
        # `bpy.ops.mesh` et `bpy.ops.view3d` et ajoutaient des primitives — ils partent sans accord. Les
        # opérateurs : ceux qui construisent la scène (`mcp_code_gates`) ; `render` (écrit au chemin de
        # sortie), `image`, `sound`, `text`, `wm`, `ed`, `extensions`, `script`… attendent l'accord. Les
        # noms : l'API de Blender qui lit ou écrit un fichier (`filepath*`, `base_path`, `load`, `save*`,
        # `export_*`…), charge ou programme du code (`as_module`, `handlers`, `driver_add`, `expression`,
        # `utils`…), atteint le presse-papiers ou les préférences, ou retire (`*remove*`, `*delete*`,
        # `*clear*`, `*dissolve*`, `join`…). Seconde relecture à neuf (même jour) : un membre admis porte
        # aussi des opérateurs qui retirent ou écrivent sans les anciens suffixes (`objects_remove_all`,
        # `delete_loose`, `keyframe_clear_v3d`, `ocean_bake`, `text_paste`, `copybuffer`) — d'où les noms
        # CONTENUS (`*x*`) ; et ce qui programme sans nom risqué (`texts` + `use_module`, `props` et son
        # rappel `update`, `bpy.path` qui liste un dossier). Troisième relecture (même jour) : `bpy.ops.node`
        # sort des membres admis (`add_node(settings=…)` ÉVALUE une chaîne Python — les codes réels
        # construisent leurs nœuds par `node_tree.nodes.new`), et `exporter_export`, `cache_directory`,
        # les préréglages (`*_preset_add` écrit un `.py` dans la configuration) demandent l'accord.
        # Quatrième relecture (même jour) : `*cache*` (`simulation_nodes_cache_delete` efface les dossiers
        # de calcul sur le disque, qu'une copie du `.blend` ne contient pas — il n'est donc pas
        # « restaurable ») et les pistes de montage lues d'un chemin passé en position, construit ou non
        # (`new_movie`, `new_sound`, `new_image`). Cinquième relecture (même jour) : `path_resolve` lit ou
        # atteint n'importe quel attribut par une CHAÎNE (`bpy.context.path_resolve('preferences.filepaths')`,
        # le presse-papiers) — demandé ; `functools` sort des modules admis (`update_wrapper` lit et écrit un
        # attribut nommé par une chaîne, `mcp_external._NEEDLESS_MODULES`).
        mcp_code_args=(('execute_blender_code', 'code'),),
        # (Les modules purs admis n'exposent aucun autre module par un nom public, ni n'atteignent un attribut
        # par une chaîne ; `json`, si : `json.codecs` ; `functools` aussi : `update_wrapper(updated=…)`.)
        mcp_code_modules=('bpy', 'bmesh', 'mathutils', 'math', 'random', 'colorsys', 'itertools', 'time'),
        mcp_code_risky_names=(
            'wm', 'window_manager*', 'clipboard', 'file', 'filepath*', 'base_path', '*directory*',
            'filename', 'write_still', 'export*', 'import_*', 'load', 'save*', 'pack', '*unpack*',
            'reload', 'libraries', 'handlers', 'timers', 'msgbus', 'draw_handler_add', 'driver_add',
            'driver_namespace', 'expression', 'script', 'run_script', 'as_module', 'utils',
            'preferences', 'addon_*', '*remove*', '*delete*', '*clear*', '*dissolve*', 'unlink', 'join',
            'orphans_purge', 'user_remap', 'pop', '*bake*', '*paste*', 'copybuffer', 'texts',
            'use_module', 'props', 'path', '*preset*', 'ptcache', 'simulation_nodes_cache_*', 'free_*',
            'cachefile_*', 'use_disk_cache', 'use_external', 'new_movie', 'new_sound', 'new_image',
            'path_resolve', 'translations'),
        mcp_code_gates=(('bpy.ops', (
            'mesh', 'object', 'transform', 'material', 'curve', 'surface', 'mball', 'font', 'lattice',
            'armature', 'pose', 'constraint', 'uv', 'texture', 'world', 'scene', 'collection',
            'anim', 'view3d', 'rigidbody', 'geometry')),),
        mcp_code_moves=(('unlink', 'link'),),
        mcp_view=('get_screenshot_of_area_as_image', (('area_ui_type', 'VIEW_3D'),)),
        # Suite acceptée le 2026-12-25 (`ROADMAP §8d`) : une seule vue, sous l'angle de l'utilisateur, cachait
        # une pièce plate ou décollée, et le modèle récrivait ses mesures à chaque fois.
        mcp_inspect=('execute_blender_code', 'code', 'blender_inspect.py',
                     "WAMA's own look at the scene, which changes nothing: one picture with four views (front, "
                     "right side, three-quarter in plain grey, the same in colour), the size and place of each "
                     "subject, and the defects a script MEASURES (a part detached, in the air, sunk in the "
                     "ground, faces turned inwards, no material, two objects at the same place). `names`: the "
                     "objects or subjects to look at; without it, what changed since the last look, else the "
                     "whole scene. It already comes with the result of every action: call it to look closer "
                     "at one subject"),
        # Fabien, 2026-12-25 : « Wama me demande sans arrêt mon accord. Ce n'est pas gérable » — trois
        # demandes sur trois pour un `.remove` de ce que l'assistant venait de créer.
        mcp_backup=('execute_blender_code', (('code', BLENDER_BACKUP),)),
        mcp_code_restorable=('*remove*', '*delete*', '*clear*', '*dissolve*', 'unlink', 'join', 'pop'),
        mcp_code_classes=('bpy.types',),
        mcp_note="its interface may be in French or any other language, and node names are translated "
                 "with it: find a shader node by its `type` ('BSDF_PRINCIPLED'), never by its name, and "
                 "raise an error when something is missing instead of skipping it",
        when_off="L'assistant répond normalement, sans pouvoir piloter Blender.",
        download_page='https://www.blender.org/download/',
        doc='docs/construction/suivi/ROADMAP.md'),

    # ── Fournisseurs LLM distants ───────────────────────────────────────────────────────
    # 2026-09-15 : Albert API (DINUM) parle le protocole OpenAI depuis sa propre adresse.
    # `llm_utils.llm_chat(provider='albert')` lit ICI son adresse et sa clé. Hébergement
    # SecNumCloud sans conservation des conversations (doc DINUM) — ce qui n'en fait PAS un
    # service local : le traitement des données sensibles reste à trancher (ROADMAP §8d ③).
    ExternalSource(
        'albert', 'Albert API (DINUM)', 'https://albert.api.etalab.gouv.fr/v1',
        "LLM de l'État compatible OpenAI — assistant et rôles wama-dev-ai (manifestes, "
        "codegen) via llm_chat", kind='llm', env='ALBERT_API_BASE', address_editable=True,
        api_key_env='ALBERT_API_KEY', user_key=True,
        api_key_help_url='https://ia.numerique.gouv.fr/outils-ia/albert-api/',
        hosting='sovereign', cost_tier='free', protocol='openai',
        default_model='openai/gpt-oss-120b',
        # Mesuré le 2026-12-14 (`llm_gateway_check --tools --repeat 3`, compte de Fabien — avec son
        # accord —, aller-retour COMPLET : l'appel nommé, puis la réponse au résultat de l'outil) :
        # gpt-oss-120b, deepseek-v4-flash-0731 et gemma-4-31b-it 3/3. Les deux derniers, entrés au
        # catalogue d'Albert le 2026-12-01, n'y étaient pas : la liste du prompt était leur voie, et
        # deepseek y rendait des réponses vides au concile (2026-12-12). `ministral-3-8b-instruct-
        # 2512` : 2/3 (une réponse inventée sans appel) — la liste du prompt reste la sienne.
        native_tools=('gpt-oss-120b', 'deepseek-v4-flash-0731', 'gemma-4-31b-it'),
        tools_from_index=('gemma-4-31b-it',),
        # gpt-oss raisonne toujours ; « low » est son plus bas (« minimal » : HTTP 400, « Input
        # should be 'low', 'medium' or 'high' ») — 539 → 398 caractères de réflexion sur un
        # problème d'horaires, mesuré le 2026-11-02.
        lowest_reasoning_effort=(('gpt-oss-120b', 'low'),),
        # L'attente quand le refus ne dit rien : une fenêtre ENTIÈRE (mesuré le 2026-10-10 — trois
        # essais à 20 s d'écart tous refusés). Depuis, Albert ANNONCE ses limites dans ses en-têtes, PAR
        # MODÈLE, en requêtes et en jetons (mesuré le 2026-12-25 : gpt-oss 10/min et 1 000/jour, gemma
        # 25/min et 128 000 jetons/min, deepseek 50/min et 246 000) : `source_quota.announced_limits` les
        # lit, rien ne se recopie ici.
        rate_limit_wait_s=60.0,
        doc='docs/construction/ia/WAMA_LLM.md'),
    # 2026-10-07 : ILaaS, fédération d'inférence de l'ESR (MESRE, CINES ; datacenters labellisés
    # ESR), protocole OpenAI. Il délivre des clés d'APPLICATION (une par service, validée par
    # un admin ILaaS) : d'où `shareable` — l'admin WAMA la pose sur la page Sources externes et
    # la partage ; un compte qui a sa clé individuelle ILaaS la pose sur « Mes connexions », elle prime.
    # ⚠ `default_remote_type` : MESURÉ le 2026-10-12 avec la vraie clé, leur `/models` ne porte
    # que `id`, `object`, `owned_by` — aucune tâche. `text-generation` vaut donc pour les 6
    # modèles : il sous-déclare la vision éventuelle de certains plutôt que de la prêter à ceux
    # qui ne l'ont pas. La même liste répond VIDE à ~1 lecture sur 2 (`cloud_models.LISTING_ATTEMPTS`).
    # Embeddings : service à part, `ilaas_rag` ci-dessous. Transcription (adresse remise avec la
    # clé) : non branchée.
    ExternalSource(
        'ilaas', 'ILaaS (ESR)', 'https://llm.ilaas.fr/v1',
        "Inférence LLM mutualisée de l'enseignement supérieur et de la recherche, compatible "
        "OpenAI — assistant, apps et rôles wama-dev-ai via llm_chat", kind='llm',
        env='ILAAS_API_BASE', api_key_env='ILAAS_API_KEY', user_key=True, shareable=True,
        address_editable=True,
        api_key_help_url='https://www.ilaas.fr/demande-de-cles-ilaas/',
        hosting='sovereign', cost_tier='free', protocol='openai',
        default_remote_type='text-generation',
        # Plusieurs serveurs d'entrée, dont un plus strict : 1 881 Ko refusés 2 fois sur 10 (« 413 Request
        # Entity Too Large »), 942 Ko acceptés 19 fois sur 19, le 2026-12-25 ; Albert accepte 3 929 Ko.
        max_request_bytes=960_000,
        # Identifiant SERVI, mesuré le 2026-10-12 (`llm_gateway_check --provider ilaas`).
        default_model='mistral-small-4-119b',
        # Outils déclarés nativement (décision de Fabien, 2026-10-26) : les CINQ modèles qui ont
        # nommé l'outil 3 fois sur 3 à la sortie de maintenance (`llm_gateway_check --provider
        # ilaas --model <id> --tools --user … --repeat 3`, les 90 outils du serveur MCP). La
        # mesure du 2026-10-23, faite PENDANT la maintenance, ne valait pas preuve.
        # `mistral-medium-latest` n'y est PAS : 503 « busy » à 6 essais sur 7, donc non mesuré —
        # la liste du prompt reste sa voie jusqu'à une série complète.
        # Remesuré le 2026-12-14, aller-retour complet : les quatre servis 3/3 ;
        # `mistral-medium-latest` toujours indisponible (3 erreurs sur 3, rien de mesuré) ;
        # `qwen-3.6-35b-instruct` RETIRÉ de la déclaration : ILaaS ne le sert plus (absent de sa
        # liste ce jour-là).
        native_tools=('gemma-4-31b', 'llama-3.1-8b', 'mistral-small-4-119b', 'qwen-3.8-27b'),
        tools_from_index=('gemma-4-31b', 'qwen-3.8-27b'),
        # qwen-3.8 raisonne par défaut (« xhigh ») ; « low » ne réduit RIEN (372 jetons de
        # réflexion contre 316 sans effort, 507 contre 361 le 2026-10-31), « none » la coupe
        # (0 jeton, 0,8 s contre 1,8 s) — accepté bien que son message d'erreur ne cite que
        # « xhigh (default), medium, and low ». Mesuré le 2026-11-02.
        lowest_reasoning_effort=(('qwen-3.8-27b', 'none'),),
        doc='docs/construction/ia/WAMA_LLM.md'),
    # 2026-10-13 (demande de Fabien : « que je puisse poser la clé ») : le service RAG d'ILaaS,
    # jeton À PART de celui du chat. Lu sans clé le même jour sur son `/openapi.json` public :
    # c'est OpenGateLLM, la passerelle d'Albert — `/v1/embeddings`, `/v1/rerank`, `/v1/ocr`,
    # `/v1/audio/transcriptions`, `/v1/chat/completions`, collections et `/v1/search` ;
    # `/v1/models` rend 401 sans jeton. Famille `rag` et non `llm` (décision de Fabien) : poser la
    # clé n'ouvre aucun modèle et RIEN ne la lit encore — son usage se tranche avec le routage des
    # modèles cloud. Une fois tranché, la déclarer comme Albert (`kind='llm'`, `protocol`).
    ExternalSource(
        'ilaas_rag', 'ILaaS RAG (ESR)', 'https://rag-api.ilaas.fr/v1',
        "Embeddings, reclassement et RAG mutualisés de l'ESR (OpenGateLLM) — clé posée, pas encore "
        "utilisée par WAMA", kind='rag', env='ILAAS_RAG_API_BASE',
        api_key_env='ILAAS_RAG_API_KEY',
        api_key_help_url='https://www.ilaas.fr/demande-de-cles-ilaas/',
        hosting='sovereign', cost_tier='free', doc='docs/construction/ia/WAMA_LLM.md'),
    # 2026-10-10 (décision de Fabien) : OpenRouter, AGRÉGATEUR — une clé, plusieurs centaines de
    # modèles de nombreux éditeurs, protocole OpenAI. Sa liste (`GET /models`, lisible sans clé)
    # ne porte pas de `type` mais les MODALITÉS d'entrée et de sortie (`architecture`) et, pour
    # les modèles ouverts, le dépôt servi (`hugging_face_id`) — lus par
    # `cloud_models.list_remote_models`. Mesuré ce jour : 458 modèles, dont 19 gratuits et 170 qui
    # nomment leur dépôt. Hébergement TIERS (l'éditeur du modèle ou son hébergeur) : le plafond
    # d'hébergement du profil s'applique comme pour Anthropic. Clé PERSONNELLE (crédits par
    # compte), donc non partageable. Modèle par défaut : le routeur automatique d'OpenRouter.
    ExternalSource(
        'openrouter', 'OpenRouter', 'https://openrouter.ai/api/v1',
        "Agrégateur de modèles distants (nombreux éditeurs), compatible OpenAI — assistant, apps "
        "et rôles wama-dev-ai via llm_chat", kind='llm', env='OPENROUTER_API_BASE',
        address_editable=True,
        api_key_env='OPENROUTER_API_KEY', user_key=True,
        api_key_help_url='https://openrouter.ai/settings/keys',
        hosting='third_party', cost_tier='metered', protocol='openai',
        default_model='openrouter/auto',
        # Décision de Fabien (2026-10-10) : une requête n'est routée que vers des hébergeurs qui
        # ne conservent pas les données et n'entraînent pas dessus (`data_collection: deny`, doc
        # « provider routing » ; défaut d'OpenRouter : `allow`). `zdr` (aucune conservation, plus
        # strict) n'est pas imposé : il réduit fortement les hébergeurs possibles.
        # Assoupli le 2026-10-12 (Fabien) : la règle suit le plafond du profil — au dernier cran
        # (`third_party_all`), rien n'est ajouté. Mesuré ce jour sur deux modèles `:free` : un
        # seul hébergeur chacun, leur éditeur (Google AI Studio, NVIDIA) — s'il garde les
        # requêtes, `deny` les rend injoignables. VÉRIFIÉ le soir même avec la clé posée :
        # Nemotron 3 Super `:free` → 404 sous `deny` (« Free model training »), réponse en 1,1 s
        # sans ; les deux Gemma 4 `:free` → 429 de l'hébergeur dans les deux cas (file gratuite
        # saturée, rien à conclure).
        no_reuse_request_body='{"provider": {"data_collection": "deny"}}',
        free_models_need_data_reuse=True,
        # Doc d'OpenRouter (« rate limits ») : les modèles `:free` partagent 20 requêtes par
        # minute et par compte. Leur plafond du JOUR dépend des crédits achetés (50 sans, 1000
        # avec 10 $) : non déclaré, il s'apprend au premier refus plutôt que de bloquer à tort.
        quotas=(Quota(20, 60, models=':free'),),
        # Lue le 2026-11-15 (« Terms of Service », mise à jour du 31/08/2026). Agrégateur : s'y
        # ajoutent les conditions de l'hébergeur vers lequel la requête est routée.
        terms_url='https://openrouter.ai/terms',
        doc='docs/construction/ia/WAMA_LLM.md'),
    # 2026-09-15 : l'API Anthropic (fournisseur « claude » de l'assistant) et l'ABONNEMENT Claude
    # Code — deux canaux de facturation opposés vers les mêmes modèles (cf. `claude_code.py`).
    # Chacun porte la clé PERSONNELLE de l'utilisateur, au profil ; le `.env` ne sert qu'aux usages
    # sans utilisateur. Type par défaut : tous les modèles Claude lisent texte ET image, et leur
    # liste (`GET /v1/models`) ne porte pas de tâche.
    ExternalSource(
        'anthropic', 'API Anthropic (Claude)', 'https://api.anthropic.com/v1',
        "Modèles Claude facturés à la requête — fournisseur « claude » de l'assistant, via llm_chat",
        kind='llm', api_key_env='ANTHROPIC_API_KEY', user_key=True,
        api_key_help_url='https://console.anthropic.com/settings/keys',
        # Mesuré le 2026-10-26 sur la clé d'instance et sur une clé de profil : `sk-ant-api03-…`.
        api_key_prefix='sk-ant-api',
        hosting='third_party', cost_tier='metered', protocol='anthropic',
        default_remote_type='image-text-to-text', default_model='claude-sonnet-4-6',
        # Lue le 2026-11-15 : « Commercial Terms of Service » — elles régissent l'usage des clés d'API.
        terms_url='https://www.anthropic.com/legal/commercial-terms',
        doc='docs/construction/ia/WAMA_LLM.md'),
    ExternalSource(
        # Libellé SANS « (abonnement) » depuis le 2026-10-10 : le coût se lit dans `cost_tier`
        # et se dit par `remote_origin_label` — l'écrire aussi dans le nom le doublait.
        'claude_code', 'Claude Code', 'https://api.anthropic.com/v1',
        "Abonnement Claude PERSONNEL — CLI headless (outil ask_claude_code, fournisseur "
        "« claude-abo », geste !code) ; réservé aux développeurs", kind='llm',
        api_key_env='CLAUDE_CODE_OAUTH_TOKEN', api_key_label='Jeton « claude setup-token »',
        user_key=True,
        # `claude setup-token` rend un jeton `sk-ant-oat01-…` (OAuth longue durée) : une copie
        # depuis le terminal qui en perd le début se voit donc au dépôt.
        api_key_prefix='sk-ant-oat',
        hosting='third_party', cost_tier='subscription', protocol='claude_cli',
        default_remote_type='image-text-to-text', developer_only=True,
        # Lue le 2026-11-15 : « Consumer Terms of Service », celles des abonnements individuels
        # (la page nomme Claude.ai et Claude Pro, pas Claude Code).
        terms_url='https://www.anthropic.com/legal/consumer-terms',
        # Les modèles de l'abonnement (2026-10-04, question de Fabien : « je n'ai accès qu'à un
        # seul modèle et je ne sais même pas lequel »). Ce sont les ALIAS du CLI, pas des
        # versions : `claude --help` (2.1.286, lu le jour même) — « --model : Provide an alias
        # for the latest model (e.g. 'fable', 'opus', or 'sonnet') ». Un alias suit la dernière
        # version tout seul : rien à remettre à jour ici quand un modèle sort. Le modèle
        # RÉELLEMENT servi est lu dans la réponse du CLI et affiché (`claude_code.demander`).
        declared_models=(
            ('default', 'Claude Code — default model',
             "The model Claude Code chooses itself for your subscription."),
            ('fable', 'Claude Code — Fable',
             "The latest Claude Fable, through Claude Code's “fable” alias."),
            ('opus', 'Claude Code — Opus',
             "The latest Claude Opus, through Claude Code's “opus” alias."),
            ('sonnet', 'Claude Code — Sonnet',
             "The latest Claude Sonnet, through Claude Code's “sonnet” alias."),
        ),
        doc='docs/construction/suivi/ROADMAP.md'),

    # ── Catalogues de modèles ───────────────────────────────────────────────────────────
    ExternalSource(
        'ollama_site', 'ollama.com', 'https://ollama.com',
        "Pages publiques du catalogue Ollama — prospection (HTML scrapé)", kind='catalogue',
        # `gemma4:12b` → la page de la FAMILLE (`ollama:gemma4`) : un tag n'a pas de page propre.
        model_page='library/{id}', platform_ref_prefix='ollama'),
    ExternalSource(
        'ollama_registry', "Registre d'images Ollama", 'https://registry.ollama.ai',
        "Manifestes et digests des tags Ollama — désambiguïse une variante par son ARTEFACT",
        kind='catalogue'),
    # `api_key_env` posé le 2026-09-02 : le jeton vivait dans un fichier que personne ne
    # localisait ; `settings.py` le promeut en `HF_TOKEN`, la page peut donc le DIRE.
    # `user_key` (2026-09-27, décision de Fabien) : un jeton ne sert qu'à TÉLÉCHARGER (un modèle
    # installé se charge par chemin local, sans jeton). Le téléchargement qu'une personne lance
    # se fait avec SON jeton — c'est son compte qui a obtenu l'accès aux dépôts `gated`, et
    # c'est la règle commune des clés (`accounts/api_keys.py`) : pas de repli sur celui de
    # l'instance, qui reste aux usages sans utilisateur (synchronisation, tâches planifiées).
    ExternalSource(
        'huggingface', 'HuggingFace Hub', 'https://huggingface.co',
        "Poids, datasets et fiches de modèles — source principale du parc ; jeton = dépôts "
        "gated + quota d'API relevé", kind='catalogue', api_key_env='HF_TOKEN', user_key=True,
        api_key_label='Jeton HuggingFace (lecture)',
        api_key_help_url='https://huggingface.co/settings/tokens', model_page='{id}'),
    ExternalSource(
        'roboflow', 'Roboflow Universe', 'https://universe.roboflow.com',
        "Fiches de modèles de vision (référence de plateforme, pas de téléchargement)",
        kind='catalogue', model_page='{id}'),
    # ── Corpus de voix : Mozilla Data Collective (décision de Fabien, 2026-09-27) ────────────
    # Pourquoi cette source EXISTE, alors que les corpus arrivaient jusqu'ici par le Hub :
    # depuis **octobre 2025, Common Voice n'est PLUS distribué que par cette plateforme**. Le
    # dépôt `mozilla-foundation/common_voice_17_0` du Hub ne porte plus que `.gitattributes`
    # et `README.md` (mesuré le 27/09) — un `load_dataset` y échoue sur « aucun fichier de
    # données », et la version de `datasets` du venv refuse en plus les scripts de chargement
    # que ce jeu employait. Ce n'est donc pas une panne : c'est une migration.
    #
    # ⚠ DEUX limites MESURÉES à la documentation de l'API, qui décident de ce qu'on peut en
    # faire — et qu'il vaut mieux lire ici qu'à l'usage :
    #   • **chaque utilisateur doit accepter les conditions du jeu de données SUR LE SITE**
    #     avant que sa clé n'ouvre quoi que ce soit ; l'acceptation par l'API seule n'est pas
    #     prévue. Une clé posée ne suffit donc pas : ce prérequis se dit à l'écran.
    #     ✅ VÉRIFIÉ sur l'API réelle le 2026-09-27 : sans clé, `POST /api/datasets/<id>/download`
    #     rend `401 Authentication required` ; avec la clé de Fabien, `403 Terms must be accepted
    #     before downloading: <url du jeu>`. L'API nomme elle-même la page où cliquer — c'est ce
    #     message qu'il faut relayer à l'utilisateur, pas un échec générique ;
    #   • le téléchargement se fait par ARCHIVE (`POST /api/datasets/<id>/download` → URL
    #     présignée), jamais au clip.
    #     ⚠⚠ **Ce commentaire a dit « l'exemple de la doc pèse 268 Go, donc en tirer quatre voix
    #     demanderait de rapatrier tout un corpus » — c'était FAUX**, et la mesure sur le
    #     catalogue RÉEL (2026-09-27, clé de Fabien) l'a renversé : les jeux sont découpés par
    #     LANGUE et par version, et les tailles vont de **51 Mo** (Common Voice Spontaneous 5.0
    #     — French) à **175 Mo** (Scripted 26.0 — French of France, qui porte le **TSV** des
    #     métadonnées, donc `age` et `gender`) et 30,65 Go pour la Scripted 27.0 complète. Tous
    #     en CC0-1.0, `isPaid: false`. Le créneau « âgé » est donc PRATICABLE.
    #     *J'avais pris le chiffre d'un EXEMPLE de documentation pour une propriété de l'API —
    #     un ordre de grandeur lu au lieu d'être mesuré.*
    #
    # `user_key` ET `api_key_env` : la clé de CHACUN pour ce qu'un utilisateur demande, celle
    # de l'instance pour les tâches SANS utilisateur — le téléchargement des voix SYSTÈME en
    # est une (règle des clés personnelles, Fabien 2026-09-15).
    ExternalSource(
        'mozilla_data_collective', 'Mozilla Data Collective (Common Voice)',
        'https://mozilladatacollective.com',
        "Corpus de voix Common Voice — seule distribution depuis octobre 2025 ; métadonnées "
        "d'âge et de genre DÉCLARÉES par le locuteur (ce que VoxPopuli n'a pas)",
        kind='corpus', user_key=True,
        api_key_env='MOZILLA_DATA_COLLECTIVE_API_KEY',
        api_key_label='Clé API Mozilla Data Collective',
        api_key_help_url='https://mozilladatacollective.com/profile/credentials',
        attribution='Mozilla Common Voice (CC0)',
        doc='docs/construction/exploitation/MEDIA_STORAGE_TIERING.md'),

    # ── Bancs de performance (cf. `benchmark_sync`) ──────────────────────────────────────
    ExternalSource(
        'artificial_analysis', 'Artificial Analysis', 'https://artificialanalysis.ai/api/v2',
        "Indices de performance tiers par modalité — API JSON authentifiée",
        kind='banc', api_key_env='ARTIFICIAL_ANALYSIS_API_KEY',
        attribution='Artificial Analysis',
        doc='wama/model_manager/PROSPECTION_PIPELINE.md'),
    ExternalSource(
        'arena', 'LMArena (leaderboard-dataset)', 'https://huggingface.co',
        "Scores Elo par préférence humaine — parquet publié sur le Hub",
        kind='banc', attribution='Arena (leaderboard-dataset, CC-BY-4.0)',
        doc='wama/model_manager/PROSPECTION_PIPELINE.md'),
    # 2026-09-02 : 3ᵉ banc, le premier hors génération — la TRANSCRIPTION (WER, plus bas =
    # mieux). Choisi parce que ses résultats sont des CSV publics sur le Hub, avec un fichier
    # PAR LANGUE (dont le français — le seul banc tiers qui mesure ce que le transcriber fait
    # ici). ⚠ La licence des CSV de résultats n'est pas énoncée par le dépôt (les corpus
    # sous-jacents vont de CC0 à CC-BY-NC-ND) : on cite la source, on ne redistribue rien.
    ExternalSource(
        'open_asr', 'Open ASR Leaderboard (Hugging Face)', 'https://huggingface.co',
        "WER par modèle de transcription (anglais + français) — CSV publiés sur le Hub",
        kind='banc', attribution='Open ASR Leaderboard (Hugging Face, hf-audio)',
        doc='wama/model_manager/PROSPECTION_PIPELINE.md'),

    # 2026-09-02 : 4ᵉ banc — les EMBEDDINGS (le RAG tourne sur bge-m3 sans aucune mesure
    # tierce). Résultats bruts du dépôt `embeddings-benchmark/results` (CC0-1.0) : un JSON par
    # modèle et par tâche, lu sur raw.githubusercontent.com ; l'INDEX des dossiers passe par
    # l'API GitHub (`github_api`, déjà déclarée) parce que `paths.json` du dépôt est périmé
    # (333 modèles sur 685 le 02/09, sans Qwen3-Embedding). Pas de clé : quota anonyme.
    ExternalSource(
        'mteb', 'MTEB — résultats bruts (embeddings-benchmark)', 'https://raw.githubusercontent.com',
        "nDCG@10 par tâche de recherche (jeu FRANÇAIS déclaré) — JSON CC0 lus sur GitHub",
        kind='banc', attribution='MTEB results (embeddings-benchmark/results, CC0-1.0)',
        doc='wama/model_manager/PROSPECTION_PIPELINE.md'),
    # 2026-10-10 : 5ᵉ banc — les CLASSEMENTS des jeux de référence OFFICIELS du Hub
    # (`/api/datasets/<jeu>/leaderboard`), lus par `benchmark_sync.load_hf_benchmarks` à l'adresse
    # de `huggingface`. Valeurs DÉCLARÉES par les auteurs (rarement vérifiées) : dernière priorité,
    # jamais de rang centile. Ils nourrissent aussi la DÉCOUVERTE (`seed_benchmark_candidates`).
    ExternalSource(
        'hf_bench', 'Classements officiels (Hugging Face)', 'https://huggingface.co',
        "Classements des jeux de référence officiels du Hub (OCR documentaire…) — dépôt exact, "
        "valeur et provenance par modèle", kind='banc',
        attribution='Hugging Face — classements des jeux de référence officiels',
        doc='docs/construction/ia/WAMA_QUALITE.md'),
    # 2026-10-29 (Fabien : « pour 2, les tableaux officiels ») — 6ᵉ banc : la transcription
    # FRANÇAISE de Linagora, un harnais unique pour 34 modèles sur sept jeux français, publié en
    # JSON dans `linagora-labs/asr_benchmark` (AGPL-3.0 : on cite, on ne redistribue rien).
    ExternalSource(
        'linagora_asr', 'Classement français de transcription (Linagora)',
        'https://raw.githubusercontent.com',
        "WER français sans casse ni ponctuation, sept jeux, un harnais — JSON lus sur GitHub",
        kind='banc', attribution='Linagora — French ASR Leaderboard (linagora-labs/asr_benchmark)',
        doc='wama/model_manager/PROSPECTION_PIPELINE.md'),
    # 2026-12-23 (Fabien : « tu pourras faire entrer les nouvelles sources de benchmark dans
    # wama ») — 8ᵉ banc : la DÉTECTION DE DONNÉES PERSONNELLES, une tâche du catalogue sans aucune
    # note. Un harnais unique (`piimb_version`) passe 36 modèles sur six jeux ; un JSON par modèle
    # et par jeu, dans un jeu de données du Hub sous licence MIT.
    ExternalSource(
        'piimb', 'PII Masking Benchmark (piimb)', 'https://huggingface.co',
        "F2 de détection de données personnelles, six jeux, un harnais — JSON publiés sur le Hub",
        kind='banc', attribution='PII Masking Benchmark (piimb/pii-masking-benchmark-results, MIT)',
        doc='wama/model_manager/PROSPECTION_PIPELINE.md'),
    # 2026-12-23 (Fabien : « oui, branche MVSep », la licence des données n'étant écrite nulle
    # part) — 9ᵉ banc : la SÉPARATION DE PISTES. Le site calcule lui-même le SDR des pistes qu'on lui
    # soumet, sur ses jeux fixes (mélange en quatre pistes, batterie pièce par pièce…) ; une API
    # JSON sans clé, paginée par vingt. Il nomme les algorithmes librement, sans dépôt : une ligne
    # ne note un de nos modèles que si `benchmark_sync.MVSEP_ROWS` la déclare.
    ExternalSource(
        'mvsep', 'MVSep — classement de qualité', 'https://mvsep.com',
        "SDR par piste, calculé par le site sur ses jeux fixes — API JSON sans clé",
        kind='banc', attribution='MVSep.com, Quality Checker (licence des données non écrite)',
        doc='wama/model_manager/PROSPECTION_PIPELINE.md'),
    # 7ᵉ banc : les TABLEAUX publiés par l'auteur d'un modèle ou le mainteneur d'un banc
    # (`benchmark_sync.PUBLISHED_TABLES` : docs d'Ultralytics, fiche d'olmOCR-2…), chacun figé à
    # un commit. Valeurs d'auteur : jamais de rang centile.
    ExternalSource(
        'published_tables', 'Tableaux publiés par les auteurs', 'https://raw.githubusercontent.com',
        "Tableaux de résultats des docs et fiches officielles, figés à un commit — Markdown/HTML",
        kind='banc', attribution="Tableaux officiels des auteurs (Ultralytics, Allen AI…)",
        doc='wama/model_manager/PROSPECTION_PIPELINE.md'),

    # ── Outillage et poids ──────────────────────────────────────────────────────────────
    ExternalSource(
        'github', 'GitHub', 'https://github.com',
        "Poids et échantillons publiés en releases (ultralytics, coqui, "
        "serengil/deepface_models…) — TOUT poids qui n'est pas sur HuggingFace passe par ici",
        # `github:owner/repo` ou `github:owner/repo/releases/tag/<tag>` (pilote `github`) : le
        # chemin EST l'identifiant.
        kind='poids', model_page='{id}'),
    # Jeton FACULTATIF (2026-10-12) : deux lecteurs le prenaient dans l'environnement, hors du
    # registre (`prospector.github_release`, `benchmark_sync._mteb_index`) — la page ne pouvait
    # ni le dire ni le poser. Il ne sert qu'à l'API ; le téléchargement d'un poids publié
    # (`github`) n'en a pas besoin.
    ExternalSource(
        'github_api', 'API GitHub', 'https://api.github.com',
        "Versions publiées (fichiers, licence) et index du banc MTEB — jeton facultatif : quota "
        "relevé de 60 à 5000 appels/h", kind='poids',
        api_key_env='GITHUB_TOKEN', api_key_optional=True,
        api_key_label='Jeton GitHub (lecture des dépôts publics, aucune permission)',
        api_key_help_url='https://github.com/settings/personal-access-tokens/new'),
    # 2026-09-30 : le rôle librarian doit savoir si un dépôt est PUBLIÉ sur PyPI — un
    # `pyproject.toml` ne suffit pas (YuE, ACE-Step en ont un et sont absents de PyPI) : sans
    # publication, la route `library` refuse pip, et la voie est vendor.
    ExternalSource(
        'pypi', 'PyPI', 'https://pypi.org',
        "Index des paquets Python — un paquet est-il publié, sous quel nom (API JSON, lecture seule)",
        kind='poids'),
    ExternalSource(
        'pytorch_download', 'download.pytorch.org', 'https://download.pytorch.org',
        "Roues PyTorch/CUDA — installation de dépendances de modèles ; poids officiels de "
        "torchvision (`/models/…`, fichiers DÉCLARÉS : la dorsale resnet18 de MuseTalk)",
        kind='poids'),
    # 2026-10-11 (décision de Fabien : « une version officielle quand elle existe ») — deux
    # serveurs de poids OFFICIELS, chacun pour des fichiers qu'une app DÉCLARE (pilote `files` de
    # la route d'installation, empreinte épinglée). Ils n'ont pas d'autre usage.
    ExternalSource(
        'mediapipe_models', 'Modèles MediaPipe (Google)',
        'https://storage.googleapis.com/mediapipe-models',
        "Modèles des tâches MediaPipe publiés par Google — `face_landmarker.task` du Face Analyzer",
        kind='poids'),
    ExternalSource(
        'face_alignment', 'face-alignment (site de son auteur)',
        'https://www.adrianbulat.com/downloads/python-fan',
        "Poids publiés par l'auteur de la librairie face-alignment — le détecteur de visages S3FD "
        "que MuseTalk charge (l'empreinte du fichier est dans son nom, convention torch.hub)",
        kind='poids'),
    ExternalSource(
        'beat_this', 'Beat This! (JKU Linz, serveur de ses auteurs)',
        'https://cloud.cp.jku.at/public.php/dav/files/7ik4RrBKTS273gp',
        "Points de contrôle publiés par les auteurs du suivi de temps Beat This! (CPJKU) — "
        "`final0.ckpt`, que MuScriptor charge pour trouver tempo, métrique et barres de mesure ; "
        "aucun dépôt officiel sur HuggingFace (2026-10-16)",
        kind='poids'),
    ExternalSource(
        'encodec', 'EnCodec (Meta, serveur de ses auteurs)',
        'https://dl.fbaipublicfiles.com/encodec/v0',
        "Points de contrôle publiés par les auteurs du codec audio EnCodec — "
        "`encodec_24khz-d7cc33bc.th`, que Bark charge pour rendre le son ; la version du Hub "
        "(`facebook/encodec_24khz`) est au format transformers, pas celui que lit la librairie "
        "(2026-10-19)",
        kind='poids'),
    ExternalSource(
        'demucs', 'Demucs (Meta, serveur de ses auteurs)',
        'https://dl.fbaipublicfiles.com/demucs',
        "Points de contrôle publiés par les auteurs de Demucs v4 — `hybrid_transformer/<sig>-"
        "<empreinte>.th` (l'empreinte du fichier est dans son nom, convention torch.hub), que la "
        "séparation de sources du composer charge ; aucun dépôt officiel sur le Hub (2026-11-12)",
        kind='poids'),
    # ── Ressources front et banques de sons (2026-11-08, décision de Fabien : « on ajoute bien les
    # sources dans le registre des sources ») — la lecture MIDI des partitions (SpessaSynth).
    ExternalSource(
        'jsdelivr', 'jsDelivr (paquets npm)', 'https://cdn.jsdelivr.net/npm',
        "Ressources front VENDORISÉES par `tools/update_vendors.sh` (Bootstrap, three, abcjs, "
        "SpessaSynth…), versions épinglées — jamais chargées au runtime : la page sert ses copies",
        kind='poids'),
    ExternalSource(
        'generaluser_gs', 'GeneralUser GS (dépôt de son auteur)',
        'https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS',
        "Banque de sons General MIDI que joue la lecture MIDI d'une partition (SpessaSynth, "
        "FluidSynth) — épinglée à un commit ; la page la charge EN LIGNE (le serveur sert l'en-tête "
        "CORS), sa copie vendorisée en secours si l'accès extérieur est coupé",
        kind='poids'),
    ExternalSource(
        'musescore_soundfonts', 'Banques de sons MuseScore (miroir OSUOSL)',
        'https://ftp.osuosl.org/pub/musescore/soundfont',
        "MuseScore_General (SF3, MIT) — seconde banque de la lecture MIDI, à comparer à l'écoute ; "
        "vendorisée seulement : le miroir ne sert pas l'en-tête CORS qu'un chargement en ligne exige",
        kind='poids'),
    ExternalSource(
        'midi_js_soundfonts', 'Banques MIDI.js d’abcjs (FluidR3_GM, en ligne)',
        'https://paulrosen.github.io/midi-js-soundfonts',
        "La banque par défaut du synthétiseur d'abcjs (FluidR3_GM, CC-BY 3.0), chargée EN LIGNE par "
        "la page — la version « abcjs » de la lecture MIDI, à comparer à SpessaSynth, qui la "
        "remplace quand l'accès extérieur est coupé",
        kind='poids'),
    # ── Création de personnages 3D (2026-12-26, demande de Fabien : la route des extensions Blender).
    ExternalSource(
        'blender_download', 'Blender (serveur de la Blender Foundation)', 'https://download.blender.org/release',
        "Archives officielles de Blender — le programme que WAMA s'installe à lui pour exécuter des "
        "extensions sans écran (`common/utils/blender_host`), jamais celui d'une personne "
        "(lequel est la source `blender`, un serveur MCP)",
        kind='poids'),
    ExternalSource(
        'makehuman', 'MakeHuman Community (éléments)', 'https://files.makehumancommunity.org',
        "Paquets d'éléments de MPFB publiés par la communauté MakeHuman (CC0) — peaux, vêtements, "
        "coiffures, formes du visage du moteur `mpfb`",
        kind='poids'),
    ExternalSource(
        'nvidia_redist', 'NVIDIA (composants CUDA)', 'https://developer.download.nvidia.com/compute/cuda/redist',
        "Composants publiés de CUDA (compilateur, en-têtes) — de quoi construire les librairies que leurs "
        "auteurs ne publient qu'en source, à la version de CUDA du torch de WAMA",
        kind='poids'),
    ExternalSource(
        'osv', 'OSV (Open Source Vulnerabilities)', 'https://api.osv.dev/v1',
        "Audit de vulnérabilités des dépendances (contrôle nocturne)",
        kind='audit', doc='docs/construction/suivi/PROJECT_STATUS.md'),
    ExternalSource(
        'duckduckgo', 'DuckDuckGo (HTML)', 'https://html.duckduckgo.com/html/',
        "Recherche web de l'assistant, sans clé — ⚠ HORS SERVICE depuis le 2026-09-26 : le "
        "moteur répond un défi anti-robot au lieu de résultats", kind='recherche'),
    # ── Moteurs de recherche à CLÉ (décision de Fabien, 2026-09-26) ──────────────────────────
    # Même forme que les connecteurs de la médiathèque : sources COMMUNES, clé de CHACUN au
    # profil. Le choix du moteur est une PRÉFÉRENCE (profil) sur un défaut d'instance ; les
    # options de ce choix se dérivent d'ICI, jamais d'une liste écrite ailleurs.
    ExternalSource(
        'exa', 'Exa', 'https://api.exa.ai',
        "Recherche NEURONALE (par le sens) pour l'assistant — 20 000 requêtes/mois offertes, "
        "sans carte bancaire ; le plus généreux des moteurs à clé mesurés le 26/09",
        kind='recherche', user_key=True, api_key_env='EXA_API_KEY',
        api_key_help_url='https://dashboard.exa.ai/api-keys', api_key_label='Clé API Exa'),
    ExternalSource(
        'staan', 'Staan (Qwant + Ecosia)', 'https://api.staan.ai/v2',
        "Index de recherche EUROPÉEN (coentreprise Qwant + Ecosia, Paris) — données sous "
        "juridiction UE, 1 000 requêtes/mois offertes puis 2 €/1 000 ; API ouverte en "
        "libre-service depuis 2026",
        kind='recherche', user_key=True, api_key_env='STAAN_API_KEY',
        api_key_help_url='https://staan.ai/', api_key_label='Clé API Staan'),
    ExternalSource(
        'searxng', 'SearXNG (instance du labo)', 'http://127.0.0.1:8888',
        "Méta-moteur AUTO-HÉBERGÉ, sans clé — n'a PAS d'index propre : il interroge les mêmes "
        "moteurs, depuis l'IP du labo (mesuré en juillet 2026 : Google et Brave y opposent un "
        "défi, seul DuckDuckGo répond). Vie privée, pas fiabilité",
        kind='recherche', scope=LOCAL, setting='SEARXNG_URL', env='SEARXNG_URL',
        address_editable=True),

    # ── Bases de publications scientifiques (2026-12-01, ROADMAP §33, marche M1) ────────────
    # Les sept sources du premier jet (décision D4 de Fabien). Chaque limite déclarée a été LUE sur
    # la page officielle le 2026-12-01 ; celle qu'on n'a pas pu lire n'est pas déclarée et
    # s'apprend au premier refus (`source_quota`). Les autres bases (Scopus, Web of Science, IEEE,
    # CORE, Lens, DOAJ, PubMed…) se déclarent avec leur connecteur — §33.3 les liste.
    # ⚠ Une limite comptée PAR ADRESSE IP (arXiv, OpenAlex sans clé, OpenCitations) vaut pour
    # toute l'instance : la portée `instance` du compte commun la tient pour tous ceux qui n'ont
    # pas de clé. Une clé personnelle n'y change rien quand la limite n'est pas attachée à la clé.
    # D11 (décision de Fabien) : le pool « poli » de Crossref s'ouvre par une ADRESSE DE CONTACT
    # (`mailto`), que chacun pose lui-même au profil — jamais l'adresse de son compte d'office. Elle
    # se range comme une clé (chiffrée, au profil, `user_key`) : depuis le 2026-07-21 Crossref
    # compte ses limites PAR adresse, la portée du compte commun suit donc la personne. Sans
    # adresse, le pool public.
    ExternalSource(
        'crossref', 'Crossref', 'https://api.crossref.org',
        "Autorité des DOI : notice d'un DOI, recherche bibliographique, titre → DOI, références "
        "déposées, financeurs — Bibliographer et recherche de publications de l'assistant",
        kind='publications', user_key=True,
        api_key_env='CROSSREF_MAILTO', api_key_optional=True,
        api_key_label='Adresse e-mail de contact (pool « poli » de Crossref)',
        api_key_help_url='https://www.crossref.org/documentation/retrieve-metadata/rest-api/'
                         'access-and-authentication/',
        # Page « Access and authentication » : recherches et filtres, 1 requête/s au pool public
        # (3 au pool poli), concurrence 1 ; une notice par DOI, 5/s. On déclare la plus stricte.
        quotas=(Quota(1, 1),),
        doc='docs/construction/suivi/ROADMAP.md'),
    ExternalSource(
        'openalex', 'OpenAlex', 'https://api.openalex.org',
        "Index ouvert le plus large (CC0) : identifiants croisés, auteurs ORCID, institutions ROR, "
        "thèmes, accès ouvert, références et citations — Bibliographer et recherche de "
        "publications de l'assistant",
        kind='publications', user_key=True,
        api_key_env='OPENALEX_API_KEY', api_key_optional=True,
        api_key_label="Clé d'API OpenAlex (gratuite)",
        api_key_help_url='https://openalex.org/settings/api-key',
        # Page « Rate limits and authentication » : 10 requêtes/s sans clé (par adresse IP), 30 avec
        # une clé gratuite ; budget de 1 $ par jour et par clé (un dixième sans clé), remis à zéro à
        # minuit UTC. Le budget est en DOLLARS (une recherche coûte plus qu'une notice) : il n'est
        # pas déclaré ici, son refus s'apprend.
        quotas=(Quota(10, 1),),
        doc='docs/construction/suivi/ROADMAP.md'),
    ExternalSource(
        'hal', 'HAL (archive ouverte)', 'https://api.archives-ouvertes.fr',
        "Archive ouverte française : publications, thèses, littérature grise, sciences humaines et "
        "sociales, dépôts sans DOI — Bibliographer et recherche de publications de l'assistant",
        kind='publications',
        # Aucune limite publiée sur la page de l'API (lue le 2026-12-01). Conditions : pas d'usage
        # commercial des données extraites, et citer la source.
        attribution='HAL (hal.science), archive ouverte pluridisciplinaire',
        terms_url='https://doc.hal.science/en/legal-aspects/',
        doc='docs/construction/suivi/ROADMAP.md'),
    ExternalSource(
        'arxiv', 'arXiv', 'https://export.arxiv.org/api',
        "Prépublications (physique, mathématiques, informatique…) : résumé et PDF, sans citations — "
        "Bibliographer et recherche de publications de l'assistant",
        kind='publications',
        # Conditions de l'API : une requête toutes les trois secondes, une seule connexion, pour
        # TOUTES les machines qu'on contrôle. Métadonnées en CC0 ; ne pas se dire soutenu par arXiv.
        quotas=(Quota(1, 3),),
        terms_url='https://info.arxiv.org/help/api/tou.html',
        doc='docs/construction/suivi/ROADMAP.md'),
    ExternalSource(
        'semantic_scholar', 'Semantic Scholar', 'https://api.semanticscholar.org',
        "Citations avec leur contexte et leur intention, recommandations, vecteurs SPECTER2 — "
        "Bibliographer (connecteur à venir)",
        kind='publications', user_key=True,
        api_key_env='SEMANTIC_SCHOLAR_API_KEY', api_key_optional=True,
        api_key_label="Clé d'API Semantic Scholar",
        api_key_help_url='https://www.semanticscholar.org/product/api#api-key-form',
        # Sans clé, un pool commun à tous les utilisateurs anonymes du monde ; avec une clé,
        # 1 requête/s pour commencer (page du produit, lue le 2026-12-01).
        quotas=(Quota(1, 1),),
        # Licence de l'API, lue le 2026-11-26 : attribution exigée, pas de redistribution de l'API.
        attribution='Semantic Scholar (Allen Institute for AI)',
        terms_url='https://www.semanticscholar.org/product/api/license',
        doc='docs/construction/suivi/ROADMAP.md'),
    ExternalSource(
        'europe_pmc', 'Europe PMC', 'https://www.ebi.ac.uk/europepmc/webservices/rest',
        "Biomédical et sciences de la vie, prépublications comprises : résumés, références et "
        "citations — Bibliographer (connecteur à venir)",
        # Documentation officielle inaccessible le 2026-12-01 (403) : aucune limite déclarée.
        kind='publications', doc='docs/construction/suivi/ROADMAP.md'),
    ExternalSource(
        'opencitations', 'OpenCitations', 'https://api.opencitations.net',
        "Liens de citation ouverts (références et citants d'un DOI) — Bibliographer (connecteur à "
        "venir)",
        kind='publications',
        # 180 requêtes/minute par adresse IP (pages Index v2 et Meta v1). Leur jeton d'accès,
        # « encouragé », ne relève pas cette limite : il n'est pas déclaré.
        quotas=(Quota(180, 60),),
        doc='docs/construction/suivi/ROADMAP.md'),

    # ── Banques de médias — les connecteurs de la médiathèque (décision de Fabien, 22/09) ────
    # Sources COMMUNES, clé de CHACUN (`user_key`) : aucune clé d'instance, donc pas
    # d'`api_key_env`. L'adresse est la BASE que chaque connecteur complète de son chemin ;
    # `media_library/providers/*` la lit ici (`base_url`), et son proxy suit la portée déclarée
    # (`proxies_for`). Libellé et page de la clé repris des lignes `MediaProvider` (migrations
    # 0005 et 0007) — la saisie, elle, est sur « Mes connexions ».
    ExternalSource(
        'wikimedia', 'Wikimedia Commons', 'https://commons.wikimedia.org/w/api.php',
        "Images et médias libres (CC, domaine public) — recherche de la médiathèque, sans clé",
        kind='media'),
    ExternalSource(
        'pixabay', 'Pixabay', 'https://pixabay.com/api',
        "Photos et vidéos libres de droits — recherche de la médiathèque",
        kind='media', user_key=True, api_key_help_url='https://pixabay.com/api/docs/',
        api_key_label='Clé API Pixabay'),
    ExternalSource(
        'pexels', 'Pexels', 'https://api.pexels.com',
        "Photos et vidéos libres de droits (Pexels License) — recherche de la médiathèque",
        kind='media', user_key=True, api_key_help_url='https://www.pexels.com/api/',
        api_key_label='Clé API Pexels'),
    ExternalSource(
        'openverse', 'Openverse', 'https://api.openverse.org/v1',
        # Son jeton facultatif expire en quelques heures : aucun écran ne l'a jamais proposé, et la
        # recherche s'en passe — la source ne se dit donc pas « à clé » (2026-12-24).
        "Moteur Creative Commons (images, musiques) — recherche de la médiathèque, sans clé",
        kind='media'),
    ExternalSource(
        'jamendo', 'Jamendo', 'https://api.jamendo.com/v3.0',
        "Musiques Creative Commons — recherche de la médiathèque",
        kind='media', user_key=True, api_key_help_url='https://devportal.jamendo.com/',
        api_key_label='Client ID Jamendo'),
    ExternalSource(
        'freesound', 'Freesound', 'https://freesound.org/apiv2',
        "Voix et bruitages — recherche de la médiathèque",
        kind='media', user_key=True, api_key_help_url='https://freesound.org/apiv2/apply/',
        api_key_label='Clé API Freesound'),
    # Avatars 3D (2026-09-30) : l'API GitHub publique LISTE les dossiers d'avatars déclarés
    # (`media_library/providers/avatars3d.py`, une ligne par dépôt) ; sans clé. Même adresse que
    # `github_api`, source distincte : c'est un CONNECTEUR de la médiathèque (clé = son slug).
    ExternalSource(
        'avatars3d', 'Avatars 3D (dépôts GitHub)', 'https://api.github.com',
        "Avatars GLB riggés publiés dans des dépôts déclarés (TalkingHead…) — recherche de la "
        "médiathèque, pour le moteur d'avatar 3D de l'avatarizer ; sans clé",
        kind='media'),
    # La médiathèque 3D de l'ÉTABLISSEMENT (2026-12-29, demande de Fabien) : WAMA y cherche, il n'en recopie pas la
    # base. À l'ESSAI, donc réservée aux développeurs : une partie de ses objets est achetée, et ce que leurs contrats
    # permettent n'est pas encore lu (`decision:virtualib-licences`). Adresse à poser, comme le Nextcloud.
    ExternalSource(
        'virtualib', 'Virtualib', 'https://virtualib.example.org',
        "Médiathèque 3D de l'établissement — recherche de la médiathèque, à l'essai (développeurs)",
        kind='media', env='WAMA_VIRTUALIB_URL', hosting='private', address_editable=True,
        address_required=True, developer_only=True, doc='docs/construction/suivi/ROADMAP.md'),

    # ── Stockage de fichiers (décision de Fabien, 2026-10-10) ─────────────────────────────────
    # Le Nextcloud de l'ÉTABLISSEMENT, monté au filemanager par rclone : la PREMIÈRE source
    # d'hébergement `private` (la donnée quitte le poste, pas l'institution). Son adresse se POSE
    # sur la page « Sources externes » par un admin (repli : `WAMA_NEXTCLOUD_URL` de `.env`) : le
    # dépôt est public, l'adresse d'un établissement n'y a pas sa place ; le défaut ci-dessous
    # n'est qu'un exemple, que la sonde dira injoignable. Posée, le filemanager la PROPOSE dans
    # la fenêtre « Connecter un dossier » (`filemanager.views.api_mounts`).
    # Joint par l'EXTÉRIEUR : portée sortante, donc le proxy sortant passé à rclone
    # (`remote_mounts._env`). Ni `api_key_env` ni `user_key` : le mot de passe d'application
    # est saisi en connectant le dossier et gardé chiffré sur le montage.
    ExternalSource(
        'nextcloud', "Nextcloud de l'établissement", 'https://nextcloud.example.org',
        "Nuage de fichiers monté comme un dossier connecté du filemanager (rclone, WebDAV) — "
        "parcourir, prévisualiser, envoyer vers une app", kind='stockage',
        env='WAMA_NEXTCLOUD_URL', hosting='private', address_editable=True, address_required=True,
        doc='docs/construction/suivi/ROADMAP.md'),
    # Stockages à connexion OAUTH (2026-10-11, demande de Fabien : « si on veut ajouter Google
    # Drive, etc. ») — montés par rclone comme le nuage (`remote_mounts.STORAGE_TYPES`). La clé
    # d'instance est le CLIENT OAuth que l'établissement déclare chez le fournisseur, posé sur la
    # page sous la forme `identifiant:secret` ; l'adresse de retour à y déclarer est
    # `<adresse de WAMA>/common/oauth/callback/`. Le jeton de CHAQUE utilisateur
    # est gardé chiffré sur son montage. Sans client posé, le stockage n'est pas proposé.
    ExternalSource(
        'google_drive', 'Google Drive', 'https://www.googleapis.com',
        "Stockage Google monté comme un dossier connecté du filemanager (rclone, OAuth) — "
        "l'utilisateur accorde l'accès dans son navigateur", kind='stockage',
        api_key_env='WAMA_GOOGLE_DRIVE_OAUTH_CLIENT', hosting='third_party',
        api_key_label='Client OAuth (identifiant:secret)',
        api_key_help_url='https://console.cloud.google.com/apis/credentials',
        doc='docs/construction/suivi/ROADMAP.md'),
    # L'adresse est celle de l'ANNUAIRE Microsoft : `common` (tout compte) par défaut ; un
    # établissement y pose la sienne (`https://login.microsoftonline.com/<tenant>`).
    ExternalSource(
        'onedrive', 'OneDrive / SharePoint', 'https://login.microsoftonline.com/common',
        "Stockage Microsoft monté comme un dossier connecté du filemanager (rclone, OAuth) — "
        "l'utilisateur accorde l'accès dans son navigateur", kind='stockage',
        api_key_env='WAMA_ONEDRIVE_OAUTH_CLIENT', hosting='third_party', address_editable=True,
        api_key_label='Client OAuth (identifiant:secret)',
        api_key_help_url='https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps',
        doc='docs/construction/suivi/ROADMAP.md'),
    # ── Référentiels géographiques ────────────────────────────────────────────────────────────
    ExternalSource(
        'ign_geoplateforme', 'IGN Géoplateforme', 'https://data.geopf.fr',
        "Données publiques du territoire français : routes et bâtiments (BD TOPO), orthophotos, altitudes du sol "
        "(LiDAR HD) — le Cam Analyzer y cale la navette et le sol", kind='geo',
        attribution='IGN — Géoplateforme (Licence Ouverte Etalab 2.0)',
        doc='wama_lab/cam_analyzer/CAM_ANALYZER_CHAINE_TRAITEMENT.md'),
)

#: Le dataset Arena, nommé une fois (ce n'est pas une URL : un identifiant de dataset du Hub).
ARENA_DATASET = 'lmarena-ai/leaderboard-dataset'

#: Les datasets de RÉSULTATS de l'Open ASR Leaderboard, nommés une fois — même nature que
#: `ARENA_DATASET`. Le Space lit ces CSV par `snapshot_download` (vérifié dans son `init.py`
#: le 2026-09-02) ; les noms de fichier sont ceux qu'il consomme. Clé = jeu (celle que
#: `benchmark_sync.CATEGORIES` cite), valeur = (dépôt, fichier).
OPEN_ASR_DATASETS = {
    'english_short': ('hf-audio/open-asr-leaderboard-results', 'english_short_latest.csv'),
    'multilingual_fr': ('hf-audio/multilingual_evals', 'multilingual_fr.csv'),
}

#: Le dépôt GitHub des résultats MTEB, nommé une fois (identifiant `owner/repo`, pas une URL).
MTEB_RESULTS_REPO = 'embeddings-benchmark/results'

#: Le dépôt GitHub du classement français de Linagora (2026-10-29), même nature que
#: `MTEB_RESULTS_REPO` — le commit lu, lui, est figé par `benchmark_sync.LINAGORA_COMMIT`.
LINAGORA_RESULTS_REPO = 'linagora-labs/asr_benchmark'

#: Le jeu de résultats du PII Masking Benchmark sur le Hub (2026-12-23), même nature — la révision
#: lue est figée par `benchmark_sync.PIIMB_REVISION`.
PIIMB_RESULTS_REPO = 'piimb/pii-masking-benchmark-results'


def by_key() -> dict[str, ExternalSource]:
    return {s.key: s for s in SOURCES}


def model_platforms() -> dict[str, ExternalSource]:
    """Les PLATEFORMES de modèles, par préfixe de `AIModel.platform_ref` — les sources qui déclarent
    la fiche d'un modèle (`model_page`). C'est le vocabulaire des plateformes : la validation du
    manifeste `model`, `backfill_platform_refs` et le lien de la card le lisent (2026-10-22).
    Ajouter une plateforme = déclarer sa fiche sur sa source, ici."""
    return {(s.platform_ref_prefix or s.key): s for s in SOURCES if s.model_page}


def model_page_url(platform_ref: str) -> str | None:
    """L'adresse de la fiche publique d'un modèle, DÉRIVÉE de son `platform_ref`
    (`huggingface:org/repo` → `https://huggingface.co/org/repo`), ou None pour une plateforme que
    rien ne déclare. L'adresse de base est celle de la source (`base_url`), jamais recopiée."""
    platform, _, ident = (platform_ref or '').partition(':')
    source = model_platforms().get(platform)
    if source is None or not ident:
        return None
    return f"{base_url(source.key)}/{source.model_page.format(id=ident)}"


#: La plateforme du Hub Hugging Face dans `platform_ref` — la clé de sa source ci-dessus.
HUGGINGFACE = 'huggingface'


def hf_repo(platform_ref) -> str:
    """Le dépôt du Hub (`org/nom`) qu'un `platform_ref` désigne, '' pour une autre plateforme.

    LA lecture du dépôt d'un modèle (2026-10-27, décision de Fabien : « ne garder que
    `platform_ref` »). `AIModel.hf_id` était le même fait écrit à part, né avant les autres
    plateformes : mesuré ce jour, 397 lignes sur 398 portaient la même valeur des deux côtés. Une
    déclaration d'app ou de moteur dit `platform_ref`, et qui doit appeler le Hub lit ceci."""
    platform, _, ident = str(platform_ref or '').strip().partition(':')
    return ident.strip() if platform == HUGGINGFACE else ''


def hf_platform_ref(repo) -> str:
    """Le `platform_ref` d'un dépôt du Hub (`org/nom` → `huggingface:org/nom`), '' sans dépôt."""
    repo = str(repo or '').strip()
    return f'{HUGGINGFACE}:{repo}' if repo else ''


#: La plateforme GitHub dans `platform_ref` — la clé de sa source ci-dessus. Même paire que celle
#: du Hub (2026-10-27 : elle vivait dans `model_installer`, à part de sa jumelle).
GITHUB = 'github'

#: `platform_ref` d'une version : la page de la version, que la fiche déclarée de la plateforme
#: `github` (`model_page_url`) rend telle quelle.
_GITHUB_RELEASE_PAGE = '{repo}/releases/tag/{tag}'


def github_release_of(ref) -> tuple:
    """`owner/repo:tag` → (`owner/repo`, `tag`) ; ('', '') si la forme n'y est pas."""
    repo, sep, tag = str(ref or '').strip().partition(':')
    return (repo, tag) if sep else ('', '')


def github_platform_ref(ref) -> str:
    """`owner/repo:tag` → `github:owner/repo/releases/tag/<tag>` ('' si la forme n'y est pas)."""
    repo, tag = github_release_of(ref)
    return f"{GITHUB}:{_GITHUB_RELEASE_PAGE.format(repo=repo, tag=tag)}" if repo and tag else ''


def github_repo(platform_ref) -> str:
    """Le dépôt GitHub (`owner/repo`) qu'un `platform_ref` désigne — le dépôt seul
    (`github:ultralytics/assets`) ou une version (`…/releases/tag/<tag>`) —, '' pour une autre
    plateforme. Sœur de `hf_repo` (2026-10-29 : le banc identifie un poids publié sur GitHub par son
    dépôt et son fichier, `benchmark_sync._local_repos`)."""
    platform, _, ident = str(platform_ref or '').strip().partition(':')
    if platform != GITHUB:
        return ''
    parts = ident.strip().split('/')
    return '/'.join(parts[:2]) if len(parts) >= 2 and all(parts[:2]) else ''


def github_ref_of_platform(platform_ref) -> str:
    """L'inverse : `github:owner/repo/releases/tag/<tag>` → `owner/repo:tag`, sinon ''."""
    platform, _, ident = str(platform_ref or '').partition(':')
    repo, sep, tag = ident.partition('/releases/tag/')
    return f"{repo}:{tag}" if platform == GITHUB and sep and repo and tag else ''


class _RemoteEngine:
    """Porteur d'inventaire d'un fournisseur DISTANT — pas un backend Python (patron
    `ollama_host._MoteurOllama` : un moteur qui n'est pas du code qu'on charge).

    `missing_packages()` rend toujours [] : ce qui manque vraiment pour appeler un modèle distant
    — une clé ouverte à CET utilisateur — est une disponibilité PAR UTILISATEUR, que l'inventaire
    (global) ne sait pas dire ; la sélection la reçoit à part (`select_model(cloud_keys=…)`).
    """

    __slots__ = ()

    @classmethod
    def missing_packages(cls):
        return []

    def __repr__(self):
        return '<moteur distant>'


def serves_many_tasks(key: str) -> bool:
    """La source `key` sert-elle des modèles de plusieurs tâches sous un même moteur, hors du
    processus WAMA ? Déclaré (`multi_task`), ou par nature pour un fournisseur LLM. False pour un
    moteur qui n'est pas une source (une bibliothèque : `transformers`, `onnxruntime`…)."""
    source = by_key().get(key or '')
    return source is not None and (source.multi_task or source.kind == 'llm')


def is_remote_provider(key: str) -> bool:
    """La source `key` sert-elle hors de cette machine ? Un fournisseur LLM DÉCLARÉ (`kind='llm'`) ;
    Ollama est un service de l'hôte. Jamais un nom de source écrit chez qui le demande."""
    return getattr(by_key().get(key or ''), 'kind', '') == 'llm'


def llm_engine_inventory() -> dict:
    """{moteur: porteur} des fournisseurs LLM distants — un par source `llm` (2026-09-15)."""
    return {s.key: _RemoteEngine for s in SOURCES if s.kind == 'llm'}


_BY_KEY = by_key()


def environment_source(key: str):
    """La source du SERVICE d'un environnement secondaire (multi-venv, marche 7), DÉRIVÉE de
    `WAMA_ENVIRONMENTS` comme le service lui-même (`service_supervision.environment_services`) :
    une boucle locale, sur le port de son rang. None pour une autre clé. Hors de `SOURCES` : la
    route ajoute un environnement à l'exécution, et rien ne s'écrit ici pour lui."""
    from wama.common.utils import service_supervision as supervision
    if not (key or '').startswith(supervision.ENVIRONMENT_SERVICE_PREFIX):
        return None
    environment = supervision.environment_services().get(key)
    if not environment:
        return None
    return ExternalSource(
        key, f"Service de l'environnement « {environment} »",
        f'http://127.0.0.1:{supervision.environment_service_port(environment)}',
        f"Les modèles qui s'exécutent dans l'environnement « {environment} » (dérivé de ce qu'ils "
        "exigent) : la glu de leur process s'y exécute, sur la même base et le même gouverneur",
        kind='service', scope=LOCAL, doc='docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md',
        when_off="Ses modèles attendent qu'il démarre : la surveillance le relance à la demande.")


def _on_local_network(address: str) -> bool:
    """L'hôte est-il sur cette machine ou son réseau, d'après son ÉCRITURE seule (adresse littérale
    privée, nom sans point) ? Sans résolution : la déclaration se lit à chaque affichage."""
    import ipaddress
    from urllib.parse import urlsplit
    host = urlsplit(address).hostname or ''
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return '.' not in host or host.endswith('.local')


def _mcp_source(row) -> ExternalSource:
    address = stored_instance_address(row.key)
    return ExternalSource(
        row.key, row.label, address, 'Programme piloté par l\'assistant, ajouté sur cette page — '
        'réservé aux administrateurs', kind='mcp',
        scope=LOCAL if _on_local_network(address) else OUTBOUND,
        address_editable=True, address_required=True,
        # La clé suit la route des clés d'instance : page d'abord, `.env` en repli, sous ce nom.
        api_key_env=f"WAMA_MCP_{row.key.replace('-', '_').upper()}_API_KEY", api_key_optional=True,
        mcp_reads=tuple(sorted((row.reads or {}).items())),
        when_off=f"L'assistant répond normalement, sans les outils de {row.label}.")


def added_mcp_servers() -> tuple:
    """Les serveurs MCP qu'un administrateur a ajoutés sur la page (2026-12-24, décision de Fabien) —
    seule famille où l'écran suffit : le protocole a UNE forme, donc un seul client à écrire. Hors de
    `SOURCES` (la liste du code) ; adresse et clé vivent sur la ligne d'instance, comme les autres."""
    try:
        from wama.accounts.models import McpServer
        return tuple(_mcp_source(row) for row in McpServer.objects.order_by('label'))
    except Exception:
        return ()


def added_mcp_server(key: str) -> ExternalSource | None:
    try:
        from wama.accounts.models import McpServer
        row = McpServer.objects.filter(key=key).first()
        return _mcp_source(row) if row else None
    except Exception:
        return None


def all_sources() -> tuple:
    """Ce à quoi CETTE instance se connecte : les sources déclarées et les serveurs MCP ajoutés."""
    return SOURCES + added_mcp_servers()


def find(key: str) -> ExternalSource | None:
    """`get`, ou None pour une clé inconnue — pour une clé qui vient d'une requête."""
    try:
        return get(key)
    except KeyError:
        return None


def get(key: str) -> ExternalSource:
    """La source déclarée, ou celle qui se DÉRIVE : le service d'un environnement
    (`environment_source`), un serveur MCP ajouté (`added_mcp_server`). `KeyError` explicite : une clé
    inconnue est un défaut de code."""
    try:
        return _BY_KEY[key]
    except KeyError:
        derived = environment_source(key) or added_mcp_server(key)
        if derived is not None:
            return derived
        raise KeyError(
            f"source externe inconnue : {key!r}. Déclarées : {', '.join(sorted(_BY_KEY))}"
        ) from None


def base_url(key: str) -> str:
    """Adresse EFFECTIVE : celle posée sur la page « Sources externes » (source déclarée
    `address_editable`, 2026-10-10), puis réglage Django, puis variable d'environnement, puis
    défaut déclaré.

    Sans barre finale — les appelants concatènent leur chemin.

    ⚠ Le défaut déclaré ne vit QU'ICI. C'est tout l'objet de la brique : un `getattr(settings,
    'OLLAMA_HOST', 'http://127.0.0.1:11434')` recopié chez huit appelants promet un repli qui
    ne se déclenche jamais, et qui divergerait le jour où il se déclencherait.
    """
    return (_address_override(key)[1] or get(key).base).rstrip('/')


def _address_override(key: str) -> tuple[str, str]:
    """`(origine, adresse)` qui surcharge le défaut déclaré : 'stored' (page), 'setting',
    'env', ou `('', '')` quand seul le défaut déclaré vaut."""
    src = get(key)
    if src.address_editable:
        stored = stored_instance_address(key)
        if stored:
            return 'stored', stored
    if src.setting:
        try:
            from django.conf import settings
            val = getattr(settings, src.setting, '') or ''
        except Exception:
            val = ''
        if val:
            return 'setting', val
    if src.env and os.environ.get(src.env, ''):
        return 'env', os.environ[src.env]
    return '', ''


def address_origin(key: str) -> str:
    """D'où vient l'adresse : 'stored', 'setting', 'env', ou '' (défaut déclaré)."""
    return _address_override(key)[0]


def stored_instance_address(key: str) -> str:
    """L'adresse posée en base pour `key` (`InstanceApiKey.base_url`), ou ''. Même lecture
    paresseuse et même repli silencieux que `stored_instance_key`."""
    try:
        from wama.accounts.models import InstanceApiKey
        row = InstanceApiKey.objects.filter(source=key).exclude(base_url='').first()
        return row.base_url if row else ''
    except Exception:
        return ''


def valid_address(text: str) -> str:
    """L'adresse saisie, normalisée (sans barre finale), ou '' si ce n'en est pas une :
    schéma http(s), hôte présent, aucun espace — elle part telle quelle dans des requêtes."""
    from urllib.parse import urlsplit
    text = (text or '').strip()
    if not text or any(c.isspace() for c in text):
        return ''
    parts = urlsplit(text)
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        return ''
    return text.rstrip('/')


def mcp_address_error(address: str) -> str:
    """Pourquoi `address` ne peut pas être celle d'un serveur MCP ajouté — '' si elle convient. Elle
    s'AFFICHE à tous les comptes et reçoit la clé : aucun secret dedans, et chiffrée hors du réseau
    local."""
    from urllib.parse import urlsplit
    if not valid_address(address):
        return 'Adresse invalide : attendue sous la forme https://serveur.exemple.fr/mcp'
    parts = urlsplit(address)
    if parts.username or parts.password or parts.query or parts.fragment:
        return "L'adresse ne doit contenir ni identifiant ni paramètre : la clé a son propre champ."
    if parts.scheme != 'https' and not _on_local_network(address):
        return 'Hors du réseau local, l\'adresse doit commencer par https://'
    return ''


def proxies_for(key: str):
    """`proxies` à passer à `requests`, choisis d'après la PORTÉE déclarée.

    L'appelant n'a plus à savoir si sa source est locale : c'est une propriété de la source.
    Neutralise le proxy pour un service local, l'emprunte pour une source Internet.
    """
    from wama.common.utils.http_proxy import local_proxies, outbound_proxies
    return local_proxies() if get(key).scope == LOCAL else outbound_proxies()


def api_key(key: str) -> str:
    """Clé d'API de l'INSTANCE, ou '' — jamais une exception : une source sans clé se SKIPPE
    avec un motif, elle ne fait pas tomber l'appelant.

    Celle posée par un admin sur la page « Sources externes » d'abord (`accounts.InstanceApiKey`,
    2026-10-07), la variable `.env` ensuite — repli du démarrage et de la ligne de commande."""
    src = get(key)
    if not src.api_key_env:
        return ''
    return stored_instance_key(key) or os.environ.get(src.api_key_env, '')


def stored_instance_key(key: str) -> str:
    """La clé d'instance ENREGISTRÉE en base pour `key`, ou ''. Lue paresseusement : ce module
    ne dépend pas de Django, et une base pas encore prête (démarrage, migration en attente)
    ou une clé illisible (secret changé) se replient sur le `.env` au lieu de lever."""
    try:
        from wama.accounts.models import InstanceApiKey
        row = InstanceApiKey.objects.filter(source=key).exclude(api_key='').first()
        return row.api_key if row else ''
    except Exception:
        return ''


def api_key_origin(key: str) -> str:
    """D'où vient la clé d'instance : 'stored' (page Sources externes), 'env' (`.env`) ou ''."""
    src = get(key)
    if not src.api_key_env:
        return ''
    if stored_instance_key(key):
        return 'stored'
    return 'env' if os.environ.get(src.api_key_env, '') else ''


def mcp_command(key: str) -> str:
    """La commande qui lance un serveur MCP externe (stdio), '' s'il n'en a pas de posée."""
    name = get(key).mcp_command_env
    return os.environ.get(name, '').strip() if name else ''


def is_configured(key: str) -> bool:
    """La source est-elle utilisable en l'état ? (clé posée si elle en exige une)

    ⚠ Ne dit RIEN de sa joignabilité — sonder appartient à l'étape 3 (page en nature `mesure`).
    Une source anonyme est toujours « configurée » ; cela ne veut pas dire qu'elle répond.
    ⚠ Ne dit RIEN non plus de la clé d'UN utilisateur (`user_key`) : c'est la configuration de
    l'INSTANCE. Un connecteur de la médiathèque n'a rien à configurer ici — sa clé se pose au
    profil de chacun, et c'est son connecteur qui refuse, avec un motif, quand elle manque. La
    page le dit en toutes lettres (« clé par utilisateur ») au lieu d'un « configurée » trompeur.
    Une source dont l'adresse est EXIGÉE (`address_required`) ne l'est pas tant qu'aucune
    adresse n'est posée : son défaut déclaré n'est qu'un exemple. Une clé FACULTATIVE
    (`api_key_optional`) absente ne la rend pas « non configurée » : la source répond sans elle.
    """
    src = get(key)
    if mcp_command(key):
        return True
    if src.address_required and not address_origin(key):
        return False
    return bool(api_key(key)) if src.api_key_env and not src.api_key_optional else True


def attributions() -> tuple[str, ...]:
    """Attributions exigées par les licences des sources qui en portent une.

    DÉRIVÉE du registre, jamais écrite en dur : une source ajoutée se cite d'elle-même. L'Arena
    est sous CC-BY-4.0 — l'attribution est une obligation, pas une politesse, et une chaîne
    figée quelque part est une chaîne qu'on oubliera de mettre à jour.
    """
    return tuple(s.attribution for s in SOURCES if s.attribution)


# ── La SONDE (étape 3) — ce que le bouton « Actualiser » de la page mesure ──────────────────

#: Court à dessein : la sonde répond « joignable ? », pas « performant ? ». Un service local qui
#: met 5 s à répondre est déjà une information — la latence est relevée à part.
PROBE_TIMEOUT_S = 5.0


def effective_url(key: str) -> str:
    """Adresse EFFECTIVE d'une source — celle qu'on sonde et qu'on appelle. Pour Ollama, le
    résolveur spécialisé : sonder `127.0.0.1` depuis WSL2 dirait « injoignable » d'un service qui
    tourne — le mensonge exact que la réécriture vers la passerelle Windows existe pour empêcher.

    Publique depuis le 2026-10-20 : le moteur de vectorisation (`common/vectors/engine.py`) en
    écrivait une copie pour ses fournisseurs."""
    if key == 'ollama':
        from wama.common.utils.ollama_host import ollama_base
        return ollama_base()
    return base_url(key)


def probe(key: str, timeout: float = PROBE_TIMEOUT_S) -> dict:
    """Sonde UNE source : clé posée ? adresse joignable ? en combien de temps ?

    « Joignable » = le serveur a RÉPONDU en HTTP, quel que soit le statut : un 403 (tier d'API),
    un 404 (pas de page à la racine) ou un 405 prouvent autant la joignabilité qu'un 200 — seul
    un échec de connexion ou un délai expiré dit le contraire. Exiger `200` ferait accuser de
    panne des sources en parfaite santé dont la racine n'est simplement pas une page.

    ⚠ La sonde ne suit PAS les redirections et ne lit PAS le corps (`stream=True`, fermé
    aussitôt) : elle prouve la connectivité, elle ne télécharge rien.
    """
    import time as _time

    import requests

    out = {'key': key, 'url': effective_url(key), 'configured': is_configured(key),
           'reachable': None, 'status': None, 'latency_ms': None, 'error': ''}
    if get(key).kind == 'mcp' and out['configured']:
        # Un serveur MCP se sonde dans SON protocole : on l'ouvre et on lit ses outils. Lancé par
        # commande, il n'a pas d'adresse.
        from wama.common.services.mcp_external import probe as probe_server
        t0 = _time.monotonic()
        out.update(probe_server(key), latency_ms=round((_time.monotonic() - t0) * 1000))
        if mcp_command(key):
            out['url'] = ''
        return out
    if get(key).mcp_command_env and not address_origin(key):
        out['error'] = f"à configurer : {get(key).mcp_command_env} dans le .env de l'instance"
        return out
    if get(key).address_required and not address_origin(key):
        # Le défaut déclaré n'est qu'un exemple : le sonder dirait « en panne » une source
        # simplement pas encore configurée.
        out['error'] = 'adresse à poser (page Sources externes)'
        return out
    t0 = _time.monotonic()
    try:
        r = requests.get(out['url'], timeout=timeout, proxies=proxies_for(key),
                         stream=True, allow_redirects=False)
        out['reachable'] = True
        out['status'] = r.status_code
        r.close()
    except requests.RequestException as e:
        out['reachable'] = False
        out['error'] = f"{type(e).__name__}: {str(e)[:160]}"
    out['latency_ms'] = round((_time.monotonic() - t0) * 1000)
    return out


def report_path():
    from django.conf import settings
    from pathlib import Path
    return Path(settings.BASE_DIR) / 'logs' / 'external_sources_report.json'


def probe_all(write: bool = False) -> dict:
    """Sonde TOUTES les sources déclarées, et écrit le rapport si demandé.

    Tourne en Celery (nature `mesure` du registre `sources_externes`) : une quinzaine de
    requêtes réseau, même courtes, n'ont rien à faire dans un worker web.
    """
    import datetime

    results = [probe(s.key) for s in all_sources()]
    rapport = {'generated_at': datetime.datetime.now().isoformat(timespec='seconds'),
               'counts': _counts(results), 'results': results}
    if write:
        _write_report(rapport)
    return rapport


def _counts(results: list) -> dict:
    return {
        'total': len(results),
        'reachable': sum(1 for r in results if r['reachable']),
        'unreachable': sum(1 for r in results if r['reachable'] is False),
        'unconfigured': sum(1 for r in results if not r['configured']),
    }


def _write_report(rapport: dict) -> None:
    """Écrit à côté puis renommé : un lecteur ne voit jamais un rapport à moitié écrit."""
    import json
    import os as _os
    p = report_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    draft = p.with_name(f'{p.name}.{_os.getpid()}')
    draft.write_text(json.dumps(rapport, ensure_ascii=False, indent=2), encoding='utf-8')
    draft.replace(p)


def probe_into_report(key: str) -> dict:
    """Sonde UNE source et range le relevé à sa place dans le dernier rapport (un serveur MCP qu'on
    vient d'ajouter, ou dont on relit les outils). La date du rapport reste celle de la sonde
    complète."""
    found = probe(key)
    rapport = last_report() or {'generated_at': '', 'results': []}
    rapport['results'] = [r for r in rapport['results'] if r['key'] != key] + [found]
    rapport['counts'] = _counts(rapport['results'])
    _write_report(rapport)
    return found


def drop_from_report(key: str) -> None:
    """Une source retirée ne se compte plus dans le dernier rapport."""
    if rapport := last_report():
        rapport['results'] = [r for r in rapport['results'] if r['key'] != key]
        rapport['counts'] = _counts(rapport['results'])
        _write_report(rapport)


def last_report() -> dict | None:
    """Le dernier rapport ÉCRIT, ou None — la page l'affiche sans jamais sonder elle-même."""
    import json
    try:
        return json.loads(report_path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
