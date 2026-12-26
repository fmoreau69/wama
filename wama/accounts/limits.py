"""Les LIMITES d'un compte — durées de conservation, nombre de versions, demain les quotas — et les
règles qu'un administrateur IMPOSE (décision de Fabien, 2026-12-02 : « fixer les durées de
rétention, les quotas, les limites globalement ou par entité (y compris projet) ou par utilisateur
[…] si je fixe la règle globalement, pouvoir surcharger avec une règle par entité puis par
utilisateur »). Domaine : `PROFILES_PERMISSIONS.md §3`.

RIEN DE NEUF DANS LE MODÈLE. Le sujet d'une règle et sa précédence — du moins au plus spécifique —
sont ceux décidés au §8.2 et portés par `AccessGrant` : rôle, unité, projet, personne ; s'y ajoute
« tout le monde ». SEULES LES EXCEPTIONS sont stockées (`UsageLimit`) : pas de ligne = la règle du
niveau au-dessus.

TROIS VALEURS À NE PAS CONFONDRE, toutes lues ici :
  • le CHOIX de la personne : son champ de profil, du même nom que la limite (0 = sans limite) ;
  • la RÈGLE imposée (`rule_for`) : la plus spécifique qui la concerne ;
  • la valeur EFFECTIVE (`effective`) : la plus stricte des deux. Une personne peut donc se limiter
    davantage, jamais dépasser ce qui lui est imposé ; une règle à 0 LÈVE celle du niveau au-dessus.

⚠ UNE RÈGLE PLUS STRICTE NE S'APPLIQUE PAS TOUT DE SUITE — pour une limite qui EFFACE (`ERASING` ;
la longueur d'une réponse du concile, elle, n'efface rien et vaut aussitôt). Ces limites EFFACENT, chaque nuit
(`common.services.retention`). Le choix de la personne vaut accord ; une règle imposée, non. Elle
prévient d'abord chaque compte touché et ne prend effet qu'après le préavis
(`WAMA_RETENTION_NOTICE_DAYS`) — quelle qu'en soit la cause : règle posée, resserrée, RETIRÉE
(la générale, plus stricte, reprend), changement d'unité. `settle` tient ce passage, chaque nuit ;
tout ce qui efface lit `applied`, jamais `effective`. Une règle plus large vaut aussitôt.

UN SEUIL n'est pas un plafond (`Limit.threshold`, 2026-12-14) : c'est à partir de quand WAMA fait
quelque chose de lui-même — l'ordre optimisé d'un lot en mode AUTO (`common.services.batch_plan`,
`ROUTE §10.6` 4.5) quand son gain estimé atteint la part du lot ET les minutes ; le niveau minimal
d'un modèle sous lequel un tirage automatique l'écarte (`common/services/development_models.py`).
Même registre, même précédence (général → rôle → entité → projet → compte) ; au même niveau, le
plus BAS l'emporte (il laisse faire), 0 = « sans seuil ». Un seuil n'efface rien et ne se choisit
pas au profil.

UN RÉGLAGE D'INSTANCE (`Limit.instance`, 2026-12-15) ne vaut que pour « tout le monde » : la plage des
tests automatiques, l'intervalle maximal de chaque criticité (`common/services/nightly_plan.py`,
`WAMA_VERIFICATION §12`). Décision de Fabien : « tous les réglages passent par la page seuils et
limites, uniquement accessible aux admins ». Même stockage (une règle posée sur `everyone`), même
repli (le réglage d'instance de `settings.py`), même page — dans son bloc, sans colonne par sujet.

AJOUTER UNE LIMITE (un quota) = une entrée de `LIMITS`, et son champ de profil si la personne peut
la choisir : la page « Seuils et limites » (ex-« Limites », renommée le 2026-12-14 à la demande de
Fabien), la carte du profil et l'assistant la lisent d'ici. Chaque limite DÉCLARE sa section
(`SECTIONS`, 2026-12-23, Fabien : « des sections claires sur cette page ») : la page les rend dans
cet ordre, repliables.

LES FAMILLES DE NOTIFICATIONS (2026-12-23) : un réglage d'instance par famille déclarée
(`common.utils.notifications.NOTIFICATION_FAMILIES`) — l'envoie-t-elle AUSSI par e-mail ? — dérivé
ici, jamais recopié : pas d'e-mail, aussitôt, ou dans le résumé du jour (`Limit.choices`,
2026-12-24).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cached_property

from wama.common.utils.notifications import NOTIFICATION_FAMILIES

logger = logging.getLogger(__name__)

MEDIA_DAYS, TEMP_DAYS, KEPT_VERSIONS = 'media_retention_days', 'temp_retention_days', 'kept_versions'
COUNCIL_REPLY_TOKENS = 'council_reply_tokens'
BATCH_GAIN_SHARE, BATCH_GAIN_MINUTES = 'batch_gain_share', 'batch_gain_minutes'
ASSISTANT_RANK_FLOOR, DEVELOPMENT_RANK_FLOOR = 'assistant_rank_floor', 'development_rank_floor'
MOUNT_COPY_MB = 'mount_copy_mb'
TESTS_START_HOUR = 'tests_window_start_hour'
TESTS_END_HOUR_WEEKDAY, TESTS_END_HOUR_WEEKEND = 'tests_window_end_hour', 'tests_window_end_hour_weekend'
#: L'intervalle maximal d'un test, par criticité (`nightly_plan.CRITICALITIES`) : la clé de chacun.
TESTS_INTERVAL = {'critical': 'tests_interval_critical', 'high': 'tests_interval_high',
                  'normal': 'tests_interval_normal', 'low': 'tests_interval_low'}
TESTS_CALM_MINUTES = 'tests_calm_minutes'
DEVELOPMENT_CARD_WAIT = 'development_card_wait_minutes'
TASK_ETA_PERCENT, TASK_FLOOR_MINUTES = 'task_eta_percent', 'task_floor_minutes'
TASK_FALLBACK_MINUTES = 'task_fallback_minutes'
UPSTREAM_ASK_SECONDS = 'upstream_ask_seconds'
#: Les relances automatiques d'un échec passager, en fin de passe (2026-12-25, `network_retry`).
FAILED_RETRIES = 'failed_retries'
SHARE_ANSWER_DAYS, SHARE_REMINDER_DAYS = 'share_answer_days', 'share_reminder_days'
SHARE_ARBITRATION_DAYS = 'share_arbitration_days'
#: L'effacement RGPD d'un élément partagé (2026-12-24) : le délai d'un administrateur pour le valider.
ERASURE_ANSWER_DAYS = 'erasure_answer_days'
#: L'heure du résumé quotidien des notifications (2026-12-24).
NOTIFY_DIGEST_HOUR = 'notify_digest_hour'
#: La clé du réglage « e-mail » d'une famille de notifications : ce préfixe + la clé de la famille.
NOTIFY_EMAIL_PREFIX = 'notify_email_'

#: Les SECTIONS de la page « Seuils et limites », dans leur ordre (2026-12-23, décision de Fabien :
#: « par domaine »). Chaque limite déclare la sienne (`Limit.section`).
SECTIONS = (
    ('conservation', 'Conservation', 'fa-box-archive'),
    ('models', 'Modèles et concile', 'fa-brain'),
    ('processing', 'Lots et traitements', 'fa-layer-group'),
    ('tests', 'Tests automatiques', 'fa-vial'),
    ('development', 'Développement', 'fa-code'),
    ('sharing', 'Partage', 'fa-share-nodes'),
    ('notifications', 'Notifications', 'fa-bell'),
)


@dataclass(frozen=True)
class Limit:
    """Une limite : sa clé (le nom de son champ de profil), ce qu'elle borne, son unité.
    `setting` : le réglage d'instance qui vaut règle générale tant qu'aucune n'est posée ici.
    `erases` : la limite EFFACE (une durée, un nombre de versions) — une règle plus stricte attend
    alors son préavis (`settle`). Une limite qui n'efface rien (la longueur d'une réponse) vaut
    aussitôt, sans annonce : il n'y a rien à mettre à l'abri.
    `threshold` : un SEUIL, pas un plafond — au même niveau, le plus bas l'emporte ; 0 = sans seuil.
    `maximum` : la plus grande valeur qu'on puisse poser (100 pour une part en %) ; `minimum`, la
    plus petite (1 pour un intervalle : 0 n'y voudrait rien dire). `zero_off` : 0 reste permis
    SOUS ce minimum, et veut dire « sans limite » (la durée max d'un traitement : 0 = aucune, et
    moins de 100 % arrêterait une étape avant la durée qu'elle devait avoir — 2026-12-23).
    `instance` : un réglage d'INSTANCE — seule la règle de tout le monde existe, rien ne se pose par
    sujet ni ne se choisit au profil. `clock` : la valeur est une HEURE (0 = minuit, pas « sans »).
    `section` : sa section de la page (`SECTIONS`). `choices` : des valeurs NOMMÉES (`((valeur,
    libellé), …)`), rendues en liste de choix — l'envoi d'une famille de notifications (2026-12-24 ;
    elles remplacent l'interrupteur oui/non du 23)."""
    key: str
    label: str
    unit: str
    help: str
    setting: str = ''
    erases: bool = True
    threshold: bool = False
    maximum: int = 2_000_000_000
    minimum: int = 0
    zero_off: bool = False
    instance: bool = False
    clock: bool = False
    section: str = ''
    choices: tuple = ()


LIMITS = {limit.key: limit for limit in (
    Limit(MEDIA_DAYS, 'Cards des applications et leurs fichiers', 'jours',
          "Au-delà, la card et ses fichiers sont supprimés.", setting='WAMA_MAX_RETENTION_DAYS',
          section='conservation'),
    Limit(TEMP_DAYS, 'Dossier temporaire', 'jours',
          "Au-delà, les fichiers du dossier temporaire qu'aucune card n'utilise sont supprimés.",
          setting='WAMA_MAX_RETENTION_DAYS', section='conservation'),
    Limit(KEPT_VERSIONS, "Versions gardées d'une card", 'versions',
          "Au-delà, le contenu des versions les plus anciennes est supprimé à la version suivante ; "
          "les versions publiées sont toujours gardées.", section='conservation'),
    # 2026-12-14, demande de Fabien : les avis du concile s'arrêtaient au plafond d'un tour
    # ordinaire (4 096 jetons, réflexion comprise — `assistant_engine.REPLY_TOKENS`).
    Limit(COUNCIL_REPLY_TOKENS, "Longueur d'une réponse du concile", 'jetons',
          "Chaque avis et la conclusion de l'arbitre, réflexion du modèle comprise ; au-delà, la "
          "réponse est coupée (elle demande d'abord sa suite).",
          setting='WAMA_COUNCIL_REPLY_TOKENS', erases=False, section='models'),
    # 2026-12-14, ordonnanceur de lot (`ROUTE §10.6` 4.5, marche 4) : les deux seuils du mode AUTO.
    Limit(BATCH_GAIN_SHARE, "Lot automatique : gain minimal (part du lot)", '%',
          "En mode « auto », un lot ne joue dans l'ordre optimisé (un modèle sert toutes ses étapes "
          "du lot avant d'en charger un autre) que si le temps gagné atteint cette part de sa durée "
          "estimée — et les minutes ci-contre.", setting='WAMA_BATCH_GAIN_SHARE', erases=False,
          threshold=True, maximum=100, section='processing'),
    Limit(BATCH_GAIN_MINUTES, "Lot automatique : gain minimal (minutes)", 'minutes',
          "En mode « auto », un lot ne joue dans l'ordre optimisé que si le temps gagné atteint "
          "ces minutes — et la part ci-contre.", setting='WAMA_BATCH_GAIN_MINUTES', erases=False,
          threshold=True, maximum=24 * 60, section='processing'),
    # 2026-12-14, demande de Fabien (« régler un seuil de qualité pour avoir un meilleur modèle ») :
    # les PLANCHERS DE MODÈLE, jusque-là des constantes de `common/services/development_models.py`.
    # Le rang d'admission d'un modèle (`benchmark_sync.admission_percentile_values`, 0 à 100) sous
    # lequel le tirage AUTOMATIQUE l'écarte ; un choix manuel n'est pas concerné.
    Limit(ASSISTANT_RANK_FLOOR, "Assistant avec outils : niveau minimal du modèle", 'sur 100',
          "Le tirage automatique d'un tour de l'assistant ne retient qu'un modèle classé au moins à ce "
          "rang par les bancs publics ; un modèle sans rang n'entre que s'il est déclaré. 0 = sans "
          "seuil : seul un modèle que sa note condamne est écarté.",
          setting='WAMA_ASSISTANT_RANK_FLOOR', erases=False, threshold=True, maximum=100,
          section='models'),
    Limit(DEVELOPMENT_RANK_FLOOR, "Développement et concile : niveau minimal du modèle", 'sur 100',
          "Travail sur le code, avis et arbitre du concile : seul un modèle classé au moins à ce rang "
          "par les bancs publics est tiré (une note « coding » récente, quand elle existe, décide à sa "
          "place). 0 = sans seuil.",
          setting='WAMA_DEVELOPMENT_RANK_FLOOR', erases=False, threshold=True, maximum=100,
          section='models'),
    # 2026-12-21, décision de Fabien (`MEDIA_STORAGE_TIERING §8.8.1`) : un fichier de dossier connecté
    # se POINTE par défaut (`light_inputs.point`) ; un plafond réglable fait copier les petits — un
    # seuil : au même niveau le plus bas l'emporte, et 0 pointe tout.
    Limit(MOUNT_COPY_MB, "Dossiers connectés : copier les fichiers jusqu'à", 'Mo',
          "Un fichier de dossier connecté jusqu'à cette taille est COPIÉ dans WAMA quand une card le "
          "reçoit ; au-delà, la card le lit dans le dossier, sans copie (le dossier doit rester "
          "connecté). 0 = ne rien copier.",
          setting='WAMA_MOUNT_COPY_MB', erases=False, threshold=True, section='conservation'),
    # 2026-12-15, décision de Fabien (`WAMA_VERIFICATION §12.9`) : la plage MAXIMALE des tests
    # automatiques, « 2h-8h par nuit », « le week-end plus large, 2 à 10h » — une borne, pas une
    # réservation : le planificateur n'en prend que ce que les tests dus demandent.
    Limit(TESTS_START_HOUR, "Tests automatiques : début de la plage", 'heure',
          "Les tests automatiques ne commencent pas avant cette heure, ni avant la fin de la "
          "maintenance de la nuit (sauvegardes, purge) qui tombe dans la plage.",
          setting='WAMA_TESTS_WINDOW_START_HOUR', erases=False, maximum=23, instance=True, clock=True,
          section='tests'),
    Limit(TESTS_END_HOUR_WEEKDAY, "Tests automatiques : fin de la plage en semaine", 'heure',
          "Du lundi au vendredi, aucun test ne part s'il ne peut finir avant cette heure ; ce qui "
          "n'entre pas passe une nuit suivante.",
          setting='WAMA_TESTS_WINDOW_END_HOUR', erases=False, maximum=23, instance=True, clock=True,
          section='tests'),
    Limit(TESTS_END_HOUR_WEEKEND, "Tests automatiques : fin de la plage le week-end", 'heure',
          "Le samedi et le dimanche matin, la même règle avec cette heure de fin.",
          setting='WAMA_TESTS_WINDOW_END_HOUR_WEEKEND', erases=False, maximum=23, instance=True,
          clock=True, section='tests'),
    # 2026-12-26, Fabien : « si je poursuis les tâches de dev la nuit […] je bloque le dev » — la
    # plage reste celle réglée, les tests attendent qu'on ait fini (`nightly_plan.held_by`).
    Limit(TESTS_CALM_MINUTES, "Tests automatiques : calme attendu après un commit", 'minutes',
          "Dans leur plage, les tests attendent que le dépôt n'ait reçu aucun commit depuis ce temps "
          "et qu'aucune tâche de développement ne tourne, puis ils partent. Les tests critiques "
          "passent de toute façon avant la fin de la plage. 0 = ne pas attendre.",
          setting='WAMA_TESTS_CALM_MINUTES', erases=False, maximum=6 * 60, instance=True,
          section='tests'),
    # L'intervalle maximal sans verdict, par criticité (`nightly_plan.scenario_criticality`) : un
    # test critique passe chaque nuit, un test bas une fois par mois — la périodicité en découle.
    *(Limit(key, f"Tests automatiques {label} : intervalle maximal", 'nuits',
            f"{detail} Un test qui dépasse son intervalle faute de place dans la plage est signalé.",
            setting=f'WAMA_TESTS_INTERVAL_{criticality.upper()}', erases=False, minimum=1,
            maximum=365, instance=True, section='tests')
      for criticality, key, label, detail in (
          ('critical', TESTS_INTERVAL['critical'], 'critiques',
           "Sécurité, droits, garde des médias, cohérence."),
          ('high', TESTS_INTERVAL['high'], 'de haute criticité', "Les gestes des apps servies."),
          ('normal', TESTS_INTERVAL['normal'], 'de criticité normale',
           "Les gestes du substrat, le rendu, les suites de tests, les traitements réels."),
          ('low', TESTS_INTERVAL['low'], 'de basse criticité', "Les jumelles du bac à sable."))),
    # 2026-12-22, Fabien : « le délai doit suivre les règles décidées et suivre les seuils et
    # limites de la page dédiée ». Une CARD attend sans plafond (B1, 2026-09-20) ; une tâche de
    # développement a un plafond — 300 s écrits dans la garde des rôles, 1800 au banc du code, et
    # rien au relais (`wama-dev-ai/role_utils.local_llm_guard`).
    Limit(DEVELOPMENT_CARD_WAIT, "Tâches de développement : attente maximale de la carte", 'minutes',
          "Un rôle de développement dont le modèle local ne tient pas dans la carte libre attend au "
          "plus ce temps que les tâches en cours finissent, puis demande la libération de la carte "
          "(l'accord que porte une tâche de développement) ; en mode dépannage, il renonce au-delà. "
          "Une card attend sans plafond. 0 = n'attend pas.",
          setting='WAMA_DEVELOPMENT_CARD_WAIT_MINUTES', erases=False, maximum=24 * 60,
          instance=True, section='development'),
    # 2026-12-22, décision de Fabien : la durée max d'un traitement est un DÉTECTEUR de tâche morte,
    # « calculée et non fixe, proportionnelle à l'ETA, hors temps de chargement du modèle »
    # (`resource_governor.TaskTimeRule`, gardée étape par étape par `task_skeleton._time_guard`).
    # En POURCENTAGE (2026-12-23) : une règle se stocke en entier, et un multiple entier n'offrait
    # pas 2,5 fois. 400 % = 4 fois la durée prévue.
    Limit(TASK_ETA_PERCENT, "Traitements : durée max, en % de la durée prévue", '%',
          "Une étape d'un traitement est arrêtée comme bloquée quand son travail dépasse cette part "
          "de ce qu'elle devait durer (400 % = 4 fois, 250 % = 2,5 fois) — sa dernière durée de "
          "travail sur la card, sinon ce que WAMA a mesuré du modèle. Le chargement du modèle n'est "
          "pas compté : il est jugé à part, sur la même règle appliquée à sa durée de chargement "
          "mesurée. 0 = aucune durée max ; sinon au moins 100 %.",
          setting='WAMA_TASK_ETA_PERCENT', erases=False, minimum=100, zero_off=True,
          maximum=10_000, instance=True, section='processing'),
    Limit(TASK_FLOOR_MINUTES, "Traitements : durée max, jamais moins de", 'minutes',
          "Une étape courte a au moins ce temps avant d'être jugée bloquée.",
          setting='WAMA_TASK_FLOOR_MINUTES', erases=False, minimum=1, maximum=24 * 60,
          instance=True, section='processing'),
    Limit(TASK_FALLBACK_MINUTES, "Traitements : durée max quand la durée prévue est inconnue",
          'minutes',
          "Une étape dont la durée n'a encore jamais été mesurée (premier passage d'un modèle) est "
          "jugée bloquée au-delà de ce temps de travail — un chargement jamais mesuré aussi.",
          setting='WAMA_TASK_FALLBACK_MINUTES', erases=False, minimum=1, maximum=7 * 24 * 60,
          instance=True, section='processing'),
    # 2026-12-24, décision de Fabien du 2026-11-19 (`ROUTE §10.6`, (b)) : « un amont COÛTEUX n'est
    # jamais rejoué en silence ». Coûteux = sa durée prévue, mesurée (`process_runs.
    # step_eta_seconds`), contre ce seuil (`AppPipeline.upstream_question`).
    Limit(UPSTREAM_ASK_SECONDS, "Relance d'une étape : demander avant de rejouer une étape "
          "précédente d'au moins", 'secondes',
          "Le ▶ d'une étape rejoue d'abord les étapes dont elle dépend et qui ne sont plus à jour. "
          "Quand rejouer l'une d'elles durerait au moins ce temps (sa dernière durée sur la card, "
          "sinon ce que WAMA a mesuré ; jamais mesurée, elle compte), WAMA le demande avant : la "
          "rejouer, ou reprendre ce qu'elle a déjà rendu. "
          "0 = toujours demander.",
          setting='WAMA_UPSTREAM_ASK_SECONDS', erases=False, maximum=24 * 3600,
          instance=True, section='processing'),
    # 2026-12-25, décision de Fabien : « les échecs sont relancés automatiquement avec réglage du
    # nombre de relances sur la page des réglages, seuils et limites […] par défaut 3 relances
    # maximum par échec » — pour toute évaluation et pour les lots (`network_retry.retry_rounds`).
    Limit(FAILED_RETRIES, "Échecs passagers : relances automatiques en fin de passe", 'relances',
          "Un élément tombé sur une panne passagère — fournisseur saturé ou injoignable, délai "
          "dépassé — est relancé à la fin de la passe (bancs d'évaluation, cards d'un lot), au plus "
          "ce nombre de fois (un banc attend quelques minutes entre deux tours ; une card de lot "
          "repart à son tour dans la file). Ce que le modèle a rendu (un refus, une boucle) et une "
          "card arrêtée ne sont jamais relancés. Ce qui échoue encore, et ce que les relances ont "
          "rattrapé, est dit à la fin de la passe. 0 = aucune relance.",
          setting='WAMA_FAILED_RETRIES', erases=False, maximum=10, instance=True,
          section='processing'),
    # 2026-12-23, décision de Fabien (`WAMA_COLLABORATION §4.8`, règle 3) : le délai de réponse à
    # une proposition qui ne se tranche pas d'elle-même — reprendre un élément dont le propriétaire
    # se dessaisit (`card_transfer.answer_deadlines`). 30 jours et une relance à 15 : le mois que le
    # RGPD donne pour répondre à une demande (art. 12.3). Jamais « le silence vaut accord ».
    Limit(SHARE_ANSWER_DAYS, "Partage : délai de réponse à une proposition", 'jours',
          "Une proposition qui attend sa réponse — reprendre un élément partagé dont le propriétaire "
          "se dessaisit — passe à la personne suivante au-delà de ce délai ; le silence ne vaut "
          "jamais accord.", setting='WAMA_SHARE_ANSWER_DAYS', erases=False, minimum=1,
          maximum=365, instance=True, section='sharing'),
    Limit(SHARE_REMINDER_DAYS, "Partage : relance d'une proposition sans réponse", 'jours',
          "Après ce délai, la personne qui n'a pas encore répondu est relancée, une fois.",
          setting='WAMA_SHARE_REMINDER_DAYS', erases=False, minimum=1, maximum=365,
          instance=True, section='sharing'),
    # 2026-12-23, décision de Fabien : un ARBITRAGE (`share_removal`) a lui aussi son délai.
    Limit(SHARE_ARBITRATION_DAYS, "Partage : délai d'un arbitrage", 'jours',
          "Un retrait qu'une personne a refusé, ou laissé sans réponse, attend qu'un administrateur le "
          "tranche ; au-delà de ce délai sans décision, il est refusé et l'accès reste. Les "
          "administrateurs sont relancés une fois, au délai de relance.",
          setting='WAMA_SHARE_ARBITRATION_DAYS', erases=False, minimum=1, maximum=365,
          instance=True, section='sharing'),
    # 2026-12-24, décision de Fabien : l'EFFACEMENT RGPD d'un élément partagé, demandé par son
    # propriétaire, est validé par un administrateur — le mois que le RGPD donne pour répondre
    # (art. 12.3). Passé ce délai sans décision, l'effacement se fait : c'est le droit de la
    # personne qui l'a demandé, pas l'accord d'un tiers.
    Limit(ERASURE_ANSWER_DAYS, "Partage : délai de validation d'un effacement RGPD", 'jours',
          "Un effacement demandé par le propriétaire d'un élément partagé attend qu'un administrateur "
          "le valide ; les administrateurs sont relancés une fois, au délai de relance, et au-delà de "
          "ce délai l'effacement se fait (le RGPD donne un mois pour répondre).",
          setting='WAMA_ERASURE_ANSWER_DAYS', erases=False, minimum=1, maximum=365,
          instance=True, section='sharing'),
    # 2026-12-23, décision de Fabien (« un gestionnaire des cas d'envoi de notifications », par
    # famille) : une ligne par famille déclarée, jamais recopiée — pas d'e-mail, aussitôt, ou dans
    # le résumé du jour (2026-12-24).
    *(Limit(NOTIFY_EMAIL_PREFIX + family.key, f"« {family.label} » : par e-mail", '',
            f"{family.help} La notification dans WAMA part toujours ; l'e-mail, si la "
            "personne en reçoit (son profil, qui peut aussi tout mettre au résumé).",
            setting=family.setting, erases=False, maximum=max(dict(family.modes)),
            instance=True, section='notifications', choices=family.modes)
      for family in NOTIFICATION_FAMILIES),
    Limit(NOTIFY_DIGEST_HOUR, "Résumé du jour : heure d'envoi", 'heure',
          "Chaque jour à cette heure, chacun reçoit un e-mail qui reprend ses notifications des 24 "
          "dernières heures restées non lues et mises au résumé (par leur famille, ou par son profil).",
          setting='WAMA_NOTIFY_DIGEST_HOUR', erases=False, maximum=23, instance=True, clock=True,
          section='notifications'),
)}
#: Les limites qui EFFACENT : elles seules s'annoncent et attendent leur préavis.
ERASING = tuple(key for key, limit in LIMITS.items() if limit.erases)
_SECTION_ORDER = {key: rank for rank, (key, _label, _icon) in enumerate(SECTIONS)}
#: Celles qui se posent PAR SUJET (rôle, entité, projet, compte), et les réglages d'INSTANCE —
#: rangées par section (l'ordre de `SECTIONS`), puis dans l'ordre de leur déclaration.
PER_SUBJECT = tuple(sorted((key for key, limit in LIMITS.items() if not limit.instance),
                           key=lambda key: _SECTION_ORDER.get(LIMITS[key].section, len(SECTIONS))))
INSTANCE = tuple(sorted((key for key, limit in LIMITS.items() if limit.instance),
                        key=lambda key: _SECTION_ORDER.get(LIMITS[key].section, len(SECTIONS))))

#: Le sujet « tout le monde » — les quatre autres sont ceux d'`AccessGrant`.
EVERYONE = 'everyone'
#: Le préfixe, chez `UserAppSetting`, de ce qui est EN VIGUEUR pour un compte (`settle`).
STATE_APP, STATE_PREFIX = 'accounts', 'limit:'
NOTICE_KIND = 'limit_imposed'


class LimitRefused(Exception):
    """Une règle refusée, avec sa raison lisible."""


# ── Comparer : 0 = sans limite ──────────────────────────────────────────────────────────────────

def strictest(*values) -> int:
    """La plus stricte de ces valeurs (0 = sans limite)."""
    return min((int(v) for v in values if v), default=0)


def widest(values) -> int:
    """La plus large de ces valeurs (0 = sans limite)."""
    values = [int(v or 0) for v in values]
    return 0 if not values or 0 in values else max(values)


def is_stricter(value, than) -> bool:
    return bool(value) and (not than or value < than)


# ── Les règles imposées ─────────────────────────────────────────────────────────────────────────

class Rules(dict):
    """`{(sujet, id): {clé: valeur}}` de toutes les règles, lues une fois par passe — avec ce qui dit
    qui elles couvrent : l'arbre des unités et les adhésions aux projets, lus au premier besoin, une
    fois pour tous les comptes."""

    @cached_property
    def unit_chains(self) -> dict:
        """`{code d'unité: [ids de l'unité puis de ses parents]}`."""
        return {unit.code: [u.pk for u in reversed(unit.ancestors())] for unit in _units()}

    @cached_property
    def projects(self) -> dict:
        """`{id du compte: [ids de ses projets]}`."""
        from wama.common.models import ProjectMembership
        found = {}
        for user_id, project_id in ProjectMembership.objects.values_list('user_id', 'project_id'):
            found.setdefault(user_id, []).append(project_id)
        return found


def _units() -> list:
    """Les unités de l'établissement, parents DÉJÀ liés : `ancestors()` ne coûte plus de requête."""
    from wama.common.models import OrgUnit
    units = {unit.pk: unit for unit in OrgUnit.local()}
    for unit in units.values():
        if unit.parent_id in units:
            unit.parent = units[unit.parent_id]
    return list(units.values())


def load_rules() -> Rules:
    from .models import UsageLimit
    rules = Rules()
    for kind, pk, key, value in UsageLimit.objects.values_list('subject_type', 'subject_id', 'key',
                                                               'value'):
        rules.setdefault((kind, pk), {})[key] = value
    return rules


def _levels(user, rules: Rules):
    """`(sujet, ids)` qui couvrent `user`, du plus au moins spécifique : lui, ses projets, son unité
    puis ses parents, ses rôles métier. Un niveau qu'aucune règle ne vise ne coûte pas de requête."""
    from wama.common.models import profile_org_codes

    from .models import AccessGrant
    from .permissions import GROUP_PREFIX
    kinds = {kind for kind, _pk in rules}
    yield AccessGrant.SUBJECT_USER, [user.pk]
    if AccessGrant.SUBJECT_PROJECT in kinds:
        yield AccessGrant.SUBJECT_PROJECT, rules.projects.get(user.pk, [])
    if AccessGrant.SUBJECT_ORGUNIT in kinds:
        for code in profile_org_codes(getattr(user, 'profile', None)):
            for pk in rules.unit_chains.get(code, ()):
                yield AccessGrant.SUBJECT_ORGUNIT, [pk]
    if AccessGrant.SUBJECT_ROLE in kinds:
        yield AccessGrant.SUBJECT_ROLE, [g.pk for g in user.groups.all()
                                         if g.name.startswith(GROUP_PREFIX)]


def general_rule(key: str, rules=None) -> int:
    """La règle qui vaut pour tout le monde : celle posée ici, sinon le réglage d'instance."""
    from django.conf import settings
    rules = load_rules() if rules is None else rules
    posed = rules.get((EVERYONE, 0), {}).get(key)
    if posed is not None:
        return posed
    return int(getattr(settings, LIMITS[key].setting, 0) or 0) if LIMITS[key].setting else 0


def rule_for(user, key: str, rules=None, *, inherited: bool = False) -> int:
    """La règle IMPOSÉE à `user` : la plus spécifique qui le concerne, sinon la générale. Plusieurs
    au même niveau (deux projets, deux rôles) : la plus large, comme les droits se cumulent.
    `inherited` : sans celle posée sur son compte. Un réglage d'instance : la règle générale."""
    from .models import AccessGrant
    rules = load_rules() if rules is None else rules
    if LIMITS[key].instance:
        return general_rule(key, rules)
    for kind, ids in _levels(user, rules):
        if inherited and kind == AccessGrant.SUBJECT_USER:
            continue
        posed = [rules[(kind, pk)][key] for pk in ids if key in rules.get((kind, pk), {})]
        if posed:
            return min(int(v or 0) for v in posed) if LIMITS[key].threshold else widest(posed)
    return general_rule(key, rules)


# ── Ce qui vaut pour un compte ──────────────────────────────────────────────────────────────────

def own_choice(user, key: str) -> int:
    """Ce que la personne a choisi dans son profil ; 0 si cette limite ne se choisit pas (un réglage
    d'instance ne se choisit jamais)."""
    if LIMITS[key].instance:
        return 0
    return int(getattr(getattr(user, 'profile', None), key, 0) or 0)


def _is_account(user) -> bool:
    return bool(getattr(user, 'pk', None)) and bool(getattr(user, 'is_authenticated', False))


def effective(user, key: str, rules=None) -> int:
    """La limite de `user` : la plus stricte de son choix et de la règle imposée (0 = aucune)."""
    if not _is_account(user):
        return 0
    return strictest(own_choice(user, key), rule_for(user, key, rules))


def _state(user, key: str) -> dict:
    from wama.common.utils.user_settings import get_user_app_setting
    return get_user_app_setting(user, STATE_APP, STATE_PREFIX + key) or {}


def applied(user, key: str, rules=None) -> int:
    """La limite qui EFFACE aujourd'hui : le choix de la personne, et la règle imposée SI son préavis
    est écoulé — sinon celle qui valait avant. Tout ce qui supprime lit cette valeur."""
    if not _is_account(user):
        return 0
    if not LIMITS[key].erases:
        return effective(user, key, rules)
    rule = rule_for(user, key, rules)
    if not rule:
        return own_choice(user, key)
    in_force = int(_state(user, key).get('applied') or 0)
    return strictest(own_choice(user, key), in_force if is_stricter(rule, in_force) else rule)


def starts(user, key: str):
    """Quand la règle ANNONCÉE à `user` s'appliquera, ou None (déjà en vigueur, ou pas encore dite)."""
    state = _state(user, key)
    if not state.get('pending') or not state.get('since'):
        return None
    return datetime.fromisoformat(state['since']) + timedelta(days=notice_days())


def raise_hint(user, key: str) -> str:
    """« , ou augmentez la limite dans votre profil » — dit seulement à qui elle n'est pas IMPOSÉE."""
    rule = rule_for(user, key)
    return ('' if rule and effective(user, key) == rule
            else ", ou augmentez la limite dans votre profil")


def _accounts():
    """Les comptes qui ont un profil, avec ce que `rule_for` et `own_choice` en lisent."""
    from django.contrib.auth import get_user_model
    return (get_user_model().objects.filter(profile__isnull=False).select_related('profile')
            .prefetch_related('groups').order_by('username'))


def by_user(key: str, reader=None, only=None) -> dict:
    """`{id du compte: valeur}` des comptes à limite FINIE, règles lues une fois. `reader` :
    `applied` (défaut, ce qui efface) ou `effective` (ce qui vaudra). `only` : ce seul compte, relu
    en base — l'instance de l'appelant peut porter un profil plus vieux que le dernier réglage."""
    rules = load_rules()
    accounts = _accounts() if only is None else _accounts().filter(pk=getattr(only, 'pk', None))
    found = {user.pk: (reader or applied)(user, key, rules) for user in accounts}
    return {pk: value for pk, value in found.items() if value}


def notice_days() -> int:
    from django.conf import settings
    return max(0, int(getattr(settings, 'WAMA_RETENTION_NOTICE_DAYS', 3) or 0))


def settle(now=None) -> int:
    """Fait avancer les préavis, une fois par nuit AVANT toute purge. Une règle plus stricte que celle
    en vigueur s'ANNONCE, et son préavis part de cette annonce : si elle n'a pas pu être écrite, rien
    n'est retenu et la nuit suivante recommence. Le préavis écoulé, la règle s'applique. Un compte
    INACTIF ne lit pas ses messages : ce qui valait pour lui ne bouge pas, il sera prévenu à son
    retour. Rend le nombre de comptes prévenus."""
    from django.utils import timezone

    from wama.common.utils.user_settings import save_user_app_settings
    now = now or timezone.now()
    rules, told = load_rules(), 0

    def waiting(rule, in_force, since):
        return ({'applied': rule} if now - since >= timedelta(days=notice_days())
                else {'applied': in_force, 'pending': rule, 'since': since.isoformat()})

    for user in _accounts():
        states, fresh = {}, {}
        for key in ERASING:
            state, rule = _state(user, key), rule_for(user, key, rules)
            in_force, pending = int(state.get('applied') or 0), int(state.get('pending') or 0)
            if not is_stricter(rule, in_force):
                new = {'applied': rule}
            elif not user.is_active:
                new = {'applied': in_force}
            elif pending and state.get('since') and not is_stricter(rule, pending):
                new = waiting(rule, in_force, datetime.fromisoformat(state['since']))
            else:                     # jamais dite, ou resserrée depuis : la personne n'a pas lu ce chiffre
                fresh[key] = (rule, in_force)
                continue
            if new != (state or {'applied': 0}):
                states[key] = new
        if fresh and _announce(user, {key: rule for key, (rule, _before) in fresh.items()}, now):
            told += 1
            states.update({key: waiting(rule, before, now) for key, (rule, before) in fresh.items()})
        if states:
            save_user_app_settings(user, STATE_APP,
                                   {STATE_PREFIX + key: state for key, state in states.items()})
    return told


def _announce(user, fresh: dict, now) -> bool:
    """Prévient `user` des règles qui vont s'appliquer à lui : dans WAMA toujours (elle précède une
    suppression), par e-mail s'il en reçoit. Rend vrai si la notification est ÉCRITE dans WAMA."""
    from django.urls import reverse
    from django.utils import timezone

    from wama.common.utils.notifications import notify_in_app, notify_user
    starts = timezone.localtime(now + timedelta(days=notice_days())).strftime('%d/%m/%Y')
    lines = '\n'.join(f"- {LIMITS[key].label} : {describe(key, value)}. {LIMITS[key].help}"
                      for key, value in fresh.items())
    body = (f"À partir du {starts}, l'administration de WAMA applique à votre compte :\n{lines}\n"
            "Téléchargez ou rangez dans la médiathèque (elle n'est jamais purgée) ce que vous "
            "souhaitez garder.")
    title = f"De nouvelles limites s'appliqueront à votre compte à partir du {starts}"
    if not notify_in_app([user], NOTICE_KIND, title, body, url=reverse('accounts:profile'),
                         app='accounts'):
        return False
    if (getattr(user.profile, 'notify_email', False)
            and notify_user(user, f"[WAMA] {title}", f"Bonjour {user.username},\n\n{body}\n\n— WAMA")):
        # Marquée comme tout e-mail parti (`Notification.emailed_at`, 2026-12-24) : la notification
        # dit qu'elle a été envoyée, et aucun résumé ne la reprendra.
        from wama.common.models import Notification
        Notification.objects.filter(recipient=user, kind=NOTICE_KIND, title=title[:255],
                                    emailed_at__isnull=True).update(emailed_at=timezone.now())
    return True


# ── Lire et poser (page des seuils et limites, profil, assistant)────────────────────────────────────────

def describe(key: str, value) -> str:
    """« 30 jours », « sans limite » — « sans seuil » pour un seuil, « 02:00 » pour une heure,
    le libellé d'un choix nommé (`Limit.choices`)."""
    if LIMITS[key].choices:
        return dict(LIMITS[key].choices).get(int(value or 0), str(value))
    if LIMITS[key].clock:
        return f"{int(value or 0):02d}:00"
    if not value:
        return 'sans seuil' if LIMITS[key].threshold else 'sans limite'
    return f"{int(value)} {LIMITS[key].unit}"


def profile_rows(user) -> list:
    """Les limites telles que la carte « Conservation » du profil les montre : le choix de la
    personne, et ce qu'un administrateur lui impose. Seules celles qui EFFACENT — la carte dit ce qui
    sera supprimé."""
    from .models import UserProfile
    rules = load_rules()
    names = {f.name for f in UserProfile._meta.concrete_fields}
    rows = []
    for limit in (LIMITS[key] for key in ERASING):
        rule = rule_for(user, limit.key, rules)
        rows.append({'key': limit.key, 'label': limit.label, 'unit': limit.unit, 'help': limit.help,
                     'choice': own_choice(user, limit.key), 'choosable': limit.key in names,
                     'rule': rule, 'rule_text': describe(limit.key, rule) if rule else '',
                     'starts': starts(user, limit.key) if rule else None})
    return rows


def _subjects() -> list:
    """`[(sujet, libellé, [(id, libellé, détail, chaîne des sujets au-dessus)])]` de tout ce qu'une
    règle peut viser, du moins au plus spécifique."""
    from django.contrib.auth.models import Group

    from wama.common.models import Project

    from .models import AccessGrant
    from .permissions import GROUP_PREFIX, ROLES
    roles = [(g.pk, ROLES.get(g.name[len(GROUP_PREFIX):], g.name), '', ())
             for g in Group.objects.filter(name__startswith=GROUP_PREFIX).order_by('name')]
    units = []
    for unit in _units():
        above = unit.ancestors(include_self=False)
        units.append((unit.pk, unit.name, ' → '.join(u.name for u in above),
                      tuple((AccessGrant.SUBJECT_ORGUNIT, u.pk) for u in reversed(above))))
    units.sort(key=lambda row: (row[2] + ' → ' + row[1]).lower())
    projects = [(p.pk, p.name, p.code, ()) for p in Project.objects.all()]
    people = [(u.pk, u.username, u.profile.org_entity_label(), None)
              for u in _accounts()]
    return [(EVERYONE, 'Tout le monde', [(0, 'Tout le monde', '', ())]),
            (AccessGrant.SUBJECT_ROLE, 'Rôles métier', roles),
            (AccessGrant.SUBJECT_ORGUNIT, 'Entités', units),
            (AccessGrant.SUBJECT_PROJECT, 'Projets', projects),
            (AccessGrant.SUBJECT_USER, 'Comptes', people)]


def table(keys=None) -> list:
    """Toutes les règles, section par section : pour chaque sujet et chaque limite, la valeur POSÉE
    (None = aucune) et celle dont il HÉRITE. Un rôle ou un projet hérite de la générale ; une entité,
    de ses parents ; un compte, de tout ce qui le couvre. `keys` : ces seules limites (les colonnes
    d'une section de la page), sinon toutes celles qui se posent par sujet."""
    keys = PER_SUBJECT if keys is None else tuple(keys)
    from .models import AccessGrant
    rules = load_rules()
    accounts = {u.pk: u for u in _accounts()}

    def inherited(kind, pk, above, key):
        if kind == AccessGrant.SUBJECT_USER:
            return rule_for(accounts[pk], key, rules, inherited=True)
        if kind == EVERYONE:
            return general_rule(key, Rules())
        posed = next((rules[s][key] for s in above if key in rules.get(s, {})), None)
        return general_rule(key, rules) if posed is None else posed

    return [{'kind': kind, 'label': label, 'rows': [
        {'id': pk, 'label': name, 'detail': detail, 'cells': [
            {'key': key, 'value': rules.get((kind, pk), {}).get(key), 'max': LIMITS[key].maximum,
             'min': _lowest(key),
             'inherited': describe(key, inherited(kind, pk, above, key))} for key in keys]}
        for pk, name, detail, above in rows]} for kind, label, rows in _subjects()]


def instance_rows() -> list:
    """Les réglages d'INSTANCE, une ligne chacun : la valeur posée (None = aucune) et celle du
    réglage de `settings.py`, qui vaut tant qu'aucune n'est posée ; leur section, et pour une liste
    de choix ses choix et la valeur qui vaut (`current`)."""
    rules = load_rules()
    posed = rules.get((EVERYONE, 0), {})
    return [{'key': key, 'label': LIMITS[key].label, 'unit': LIMITS[key].unit,
             'help': LIMITS[key].help, 'value': posed.get(key), 'max': LIMITS[key].maximum,
             'min': _lowest(key), 'inherited': describe(key, general_rule(key, Rules())),
             'section': LIMITS[key].section, 'choices': LIMITS[key].choices,
             'current': general_rule(key, rules)}
            for key in INSTANCE]


def page_sections() -> list:
    """La page « Seuils et limites », section par section (`SECTIONS`) : ses réglages d'instance
    (`instance_rows`) et ses limites PAR SUJET (des colonnes du tableau). Une section sans rien est
    omise."""
    rows = instance_rows()
    found = []
    for key, label, icon in SECTIONS:
        mine = [row for row in rows if row['section'] == key]
        columns = [LIMITS[k] for k in PER_SUBJECT if LIMITS[k].section == key]
        if mine or columns:
            found.append({'key': key, 'label': label, 'icon': icon, 'instance_rows': mine,
                          'columns': columns,
                          'subjects': table([c.key for c in columns]) if columns else [],
                          'ncols': len(columns) + 1})
    return found


def _lowest(key: str) -> int:
    """La plus petite valeur que la case accepte (son `min`) : 0 quand 0 veut dire « sans limite »
    sous le minimum (`Limit.zero_off`) — le serveur refuse l'entre-deux en le disant."""
    return 0 if LIMITS[key].zero_off else LIMITS[key].minimum


def inherited_values() -> dict:
    """`{"<sujet>:<id>:<clé>": texte hérité}` de chaque case de la page — ce que la page remet à jour
    après chaque règle posée (une règle générale change ce que montrent toutes les autres)."""
    found = {f"{section['kind']}:{row['id']}:{cell['key']}": cell['inherited']
             for section in table() for row in section['rows'] for cell in row['cells']}
    found.update({f"{EVERYONE}:0:{row['key']}": row['inherited'] for row in instance_rows()})
    return found


def _number(value, maximum: int = 2_000_000_000, minimum: int = 0, zero_off: bool = False) -> int:
    """Une valeur de limite saisie, 0 = sans limite ; entre `minimum` et `maximum` (`Limit`) — 0
    permis sous le minimum quand il veut dire « sans limite » (`zero_off`). Lève `LimitRefused`."""
    try:
        value = int(value or 0)
    except (TypeError, ValueError):
        raise LimitRefused("Un nombre entier est attendu (0 = sans limite).") from None
    if not 0 <= value <= 2_000_000_000:
        raise LimitRefused("Un nombre positif est attendu (0 = sans limite).")
    if value > maximum:
        raise LimitRefused(f"Au plus {maximum}.")
    if value < minimum and not (zero_off and value == 0):
        raise LimitRefused(f"Au moins {minimum}" + (" (ou 0 : sans limite)." if zero_off else "."))
    return value


def choose(user, values: dict) -> dict:
    """La personne CHOISIT ses limites (`{clé: nombre}`, 0 = sans limite) ; une clé absente garde sa
    valeur. Rend `{clé: valeur effective}` — la règle imposée reste appliquée. Lève `LimitRefused`."""
    from .models import UserProfile
    profile, _created = UserProfile.objects.get_or_create(user=user)
    names = {f.name for f in UserProfile._meta.concrete_fields} & set(LIMITS)
    if unknown := set(values) - names:
        raise LimitRefused(f"Limite inconnue ou fixée par l'administration : {', '.join(sorted(unknown))}")
    chosen = {key: _number(value, LIMITS[key].maximum) for key, value in values.items()}
    for key, value in chosen.items():
        setattr(profile, key, value)
    if chosen:
        profile.save(update_fields=list(chosen))
    user.profile = profile
    return {key: effective(user, key) for key in LIMITS if key in names}


def _subject_exists(subject_type: str, subject_id: int) -> bool:
    from django.contrib.auth.models import Group

    from wama.common.models import OrgUnit, Project

    from .models import AccessGrant
    from .permissions import GROUP_PREFIX
    if subject_type == EVERYONE:
        return subject_id == 0
    found = {AccessGrant.SUBJECT_ROLE: lambda: Group.objects.filter(name__startswith=GROUP_PREFIX),
             AccessGrant.SUBJECT_ORGUNIT: OrgUnit.local, AccessGrant.SUBJECT_PROJECT: Project.objects.all,
             AccessGrant.SUBJECT_USER: _accounts}.get(subject_type)
    return bool(found) and found().filter(pk=subject_id).exists()


def set_rule(admin, subject_type: str, subject_id, key: str, value) -> dict:
    """Pose (nombre, 0 = sans limite) ou RETIRE (None ou '') la règle `key` d'un sujet. Rend
    `{'value', 'notice_days'}`. Lève `LimitRefused` — le droit d'écrire est à l'appelant (admin)."""
    from .models import UsageLimit
    if key not in LIMITS:
        raise LimitRefused(f"Limite inconnue : {key}")
    subject_id = _number(subject_id)
    if not _subject_exists(subject_type, subject_id):
        raise LimitRefused("Sujet inconnu.")
    if LIMITS[key].instance and subject_type != EVERYONE:
        raise LimitRefused("Un réglage de l'instance vaut pour tout le monde : il ne se pose pas "
                           "par rôle, entité, projet ou compte.")
    value = (None if value is None or value == ''
             else _number(value, LIMITS[key].maximum, LIMITS[key].minimum, LIMITS[key].zero_off))
    target = {'subject_type': subject_type, 'subject_id': subject_id, 'key': key}
    if value is None:
        UsageLimit.objects.filter(**target).delete()
    else:
        UsageLimit.objects.update_or_create(**target, defaults={'value': value, 'set_by': admin})
    logger.info("[limits] %s : %s sur %s #%s = %s", admin, key, subject_type, subject_id, value)
    return {'value': value, 'notice_days': notice_days()}
