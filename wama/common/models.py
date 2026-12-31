"""
Briques de modèles COMMUNES (cf. BATCH_MODEL_AUDIT.md).

`BatchMixin` : comportement partagé des modèles « Batch » unifiés des apps de file.
C'est un **mixin Python sans champ** → aucune migration. Le modèle concret doit fournir :
  - `items`      : related_name des `BatchItem` (membres).
  - `total`      : entier maintenu par les signaux `batch_sync` (= nombre de membres).
  - `batch_file` : fichier batch partagé (optionnel).

Usage :  class BatchTranscript(BatchMixin, models.Model): ...

`ProcessingTimeMixin` : durée RÉELLE de traitement (mesurée par le worker, persistée) — modèle
ABSTRAIT (une migration additive par app concrète).
"""

from django.db import models
from django.db.models.functions import Lower
from pgvector.django import VectorField

from wama.common.utils.read_trace import loaded_rows, saved_rows


# ─────────────────────────────────────────────────────────────────────────────
# Vocabulaire de STATUT des files d'items — domicile UNIQUE
# ─────────────────────────────────────────────────────────────────────────────
#
# Les 13 modèles de file du monde MÉDIAS déclaraient chacun leur `STATUS_CHOICES`. Mesuré le
# 2026-09-01 avant de centraliser : les 13 disaient **exactement la même chose** — il n'y avait
# donc rien à réparer, seulement 13 copies à remplacer par une source. (Le critère de grille
# `status_vocab` est ce qui a tenu cette unanimité ; il atteste l'adoption, il ne signale pas
# une dérive — je l'avais lu à l'envers.)
#
# ⚠ Ce vocabulaire est celui d'une FILE D'ITEMS, pas celui de tout ce qui a un `status` :
#   • `model_manager.ModelSyncLog` (`started/completed/failed`) est un JOURNAL, pas une file ;
#   • le monde LAB (`cam_analyzer`, `face_analyzer`) a son propre cycle de vie, avec `draft`,
#     `paused`, `stale` — des états qui n'ont aucun sens pour un traitement de média.
# Les rapatrier ici écraserait des différences LÉGITIMES : une centralisation qui uniformise ce
# qui n'est pas pareil est une perte d'information, pas un gain.
#
# Valeurs INCHANGÉES (ce sont celles en base sur ~300 lignes réelles) : centraliser ne
# renomme rien et n'exige aucune migration de données.

#: États d'un item de file. `PENDING` = son tour n'est pas venu ; `RUNNING` = ça tourne.
JOB_PENDING = 'PENDING'
JOB_RUNNING = 'RUNNING'
JOB_SUCCESS = 'SUCCESS'
JOB_FAILURE = 'FAILURE'

#: Son tour EST venu, mais la VRAM libre ne suffit pas — l'item attend que des ressources se
#: libèrent (décision Fabien, 2026-09-01). État DISTINCT de `PENDING` : « ton tour n'est pas
#: venu » et « ça ne rentre pas » appellent des gestes différents de la part de l'utilisateur —
#: le second se règle en baissant l'exigence de qualité, le premier en patientant.
#: ⚠ Et distinct de `RUNNING`, qui doit continuer de vouloir dire « ça tourne » : une card
#: annonçant « En cours » à 0 % pendant vingt minutes remplacerait un mensonge par un autre.
JOB_AWAITING_RESOURCES = 'AWAITING_RESOURCES'

#: Le couple (valeur, libellé) tel que les 13 apps le déclaraient. À passer en `choices=`.
JOB_STATUS_CHOICES = [
    (JOB_PENDING, 'En attente'),
    (JOB_AWAITING_RESOURCES, 'En attente de ressources'),
    (JOB_RUNNING, 'En cours'),
    (JOB_SUCCESS, 'Terminé'),
    (JOB_FAILURE, 'Échec'),
]

#: États où l'item N'A PAS COMMENCÉ — ni fini, ni en cours. Les compteurs de file et les
#: garde-fous doivent les traiter ensemble : `AWAITING_RESOURCES` n'est PAS un échec.
#: ⚠ Renommés en ANGLAIS le 2026-09-17 (règle du 14/09, relevé de Fabien : ces deux noms étaient
#: restés en français). Aucun consommateur hors ce module et ses gardes — vérifié avant renommage.
#: ⚠⚠ Et NOT_STARTED, pas `WAITING` (2ᵉ relevé de Fabien le même jour) : un ensemble nommé
#: « waiting » qui CONTIENT l'état `AWAITING_RESOURCES` fait deux noms de la même racine pour deux
#: choses différentes — l'ensemble dit « pas commencé », l'état dit « ça ne rentre pas en VRAM ».
JOB_STATUS_NOT_STARTED = frozenset({JOB_PENDING, JOB_AWAITING_RESOURCES})

#: États où l'item n'est plus en mouvement — utile aux compteurs de file et aux garde-fous.
JOB_STATUS_TERMINAL = frozenset({JOB_SUCCESS, JOB_FAILURE})


# ── STALE — le 6ᵉ état, celui d'un PROCESS (2026-09-17, marche P2 de `ROUTE §10.6`) ───────────
#
# Le vocabulaire de §10.6 4.2 est ACTÉ depuis le 15/09 et compte SIX états ; les cinq ci-dessus
# existaient, `STALE` manquait au commun alors que le monde Lab l'avait déjà (`AnalysisPass.Status`,
# dont la docstring porte la consigne d'alignement). Trois écritures du même fait, c'est ce que
# P2 vient fermer — P3 (le moteur commun) en dépend.
#
# CE QUE `STALE` VEUT DIRE (§10.6 4.3) : le process a RÉUSSI, mais une de ses conditions a changé —
# un réglage surveillé, un amont redevenu invalide (la péremption se propage en cascade), ou une
# entrée remplacée. **Ce n'est PAS un échec** : le résultat reste lisible et téléchargeable ; l'UI
# dit « ce résultat ne correspond plus à tes réglages » et propose de ne relancer QUE le périmé.
#
# ⚠ POURQUOI IL N'ENTRE PAS DANS `JOB_STATUS_CHOICES` aujourd'hui : ces `choices` sont ceux des
# FILES (13 modèles les déclarent). Y ajouter une valeur qu'aucune file ne sait encore produire
# ferait naître 13 migrations pour rien. `STALE` est d'abord l'état d'un PROCESS ; les files le
# recevront quand le moteur commun les portera (marche P6).
#
# ⚠ ET IL N'EST NI « EN ATTENTE » NI « FINAL » : il a produit un résultat (donc il n'attend pas)
# mais il appelle une relance (donc le compter comme terminé dirait « tout est à jour », ce qui est
# faux). La règle d'agrégation le traite à part : « au moins un STALE → card STALE » (§10.6 4.4,
# décision ouverte n°4 — à valider à l'implémentation du moteur).
JOB_STALE = 'STALE'

#: Le vocabulaire d'états d'un PROCESS : les cinq états de file + `STALE`. C'est lui que le moteur
#: commun, le studio et le Lab doivent parler (§10.6 4.2). Les files gardent `JOB_STATUS_CHOICES`.
PROCESS_STATUS_CHOICES = JOB_STATUS_CHOICES + [(JOB_STALE, 'Périmé')]


def job_status_values() -> list:
    """Les VALEURS des cinq états de FILE, dans l'ordre du vocabulaire.

    Pour les couches qui manipulent des états SANS leurs libellés — au premier rang la chaîne
    de GÉNÉRATION, qui en portait deux copies à elle (ex-`STATUS_VOCAB`, retirée de
    `manifests/builtin/app.py` le 2026-09-17 au profit de cet accesseur — elle servait AUSSI
    qui sert AUSSI de vocabulaire au validateur de manifeste, et le repli de
    `codegen/views_gen.py`). Mesuré le 2026-09-17 : toutes deux figées à QUATRE états, écrites
    avant l'arrivée d'`AWAITING_RESOURCES` (2026-09-02) et jamais suivies — si bien qu'une app
    RÉGÉNÉRÉE déclarait moins d'états que son propre modèle réel, et qu'un manifeste énonçant
    la vérité aurait été rejeté « hors vocabulaire canonique ».

    Un accesseur plutôt qu'une constante : ces modules sont volontairement légers (`pathlib`
    seul pour la codegen) et ne doivent pas dépendre du cycle de chargement des apps Django.
    """
    return [v for v, _ in JOB_STATUS_CHOICES]


# ── LA TABLE D'ALIAS, AU DOMICILE DU VOCABULAIRE (2026-09-17, suite de P2) ────────────────────
#
# ⚠ ELLE N'EST PAS NEUVE : le dépôt en portait DÉJÀ TROIS, et elles DIVERGEAIENT (c'est la dette
# nommée par `ROUTE §10.3` — « 3 tables d'alias dupliquées ») :
#   • `detail_registry._STATUS_ALIAS` — 2 entrées (DONE, ERROR) : elle ignorait `COMPLETED` et
#     `FAILED`, donc un état du monde LAB lu par le journal ressortait BRUT à l'écran ;
#   • `batch_common.STATUS_ALIASES` — 6 entrées, mais appliquée à des OBJETS (`w.status`), donc
#     inutilisable pour un état lu dans un JSON (`StudioRun.node_states`) ;
#   • `wama-cycle-button.js::stateFor` + son jumeau `_cycle_button.html` — côté FRONT.
# Aucune ne connaissait `stale`. Aucune n'était couverte par un test (grep : zéro).
#
# 🔴 POURQUOI TRADUIRE ET NON RENOMMER — c'est la frontière des DONNÉES, et elle est MESURÉE :
# le Lab a **72 lignes** en base (`completed` 57, `stale` 13, `pending` 2) et le studio **13 runs**
# dont les états vivent aussi dans un JSON persisté. Renommer ces valeurs serait une MIGRATION de
# données, pas un alignement de code. Le dépôt a déjà tranché ce type de cas deux fois
# (`data_types.LEGACY_TYPE_ALIASES`, `content_analyzer.LEGACY_DETECTED_TYPE_ALIASES`) : on
# normalise À LA LECTURE, et la base ne bouge pas.
JOB_STATUS_ALIASES = {
    # monde LAB (minuscules) — `stale` est celui d'où vient `STALE` ; l'ex-`AnalysisPass.Status`
    # est retiré le 2026-10-04 (passes → `ProcessRun`), les états de session du Lab parlent encore
    # `completed` / `failed`
    'COMPLETED': JOB_SUCCESS, 'FAILED': JOB_FAILURE, 'STALE': JOB_STALE,
    # ⚠ `DONE`/`ERROR` RETIRÉS le 2026-09-18 (décision de Fabien : « ils dupliquent sans raison »).
    # Mesuré AVANT de retirer : **zéro ligne** en base sur les 18 modèles portant un `status`, les
    # deux apps qui les employaient ayant déjà migré (`converter/0005`, `reader/0008`). Ils ne
    # survivaient plus que dans du code défensif — et un alias qui ne traduit rien fait croire à
    # une compatibilité qu'il n'y a plus à tenir.
    # ⚠ NE PAS les réintroduire au motif du `filemanager`. ~~Il emploie ces deux mots pour SES
    # opérations de fichiers, jamais pour un état de file~~ — FAUX, corrigé le 2026-11-19 : sa
    # conversion rapide comparait à `DONE`/`ERROR` l'état de l'élément du converter, et ne se
    # terminait plus à l'écran depuis le retrait ; elle lit désormais l'état commun
    # (`WamaApp.normalizeStatus` → SUCCESS / FAILURE). Plus aucun lecteur de ces deux mots.
    'PROCESSING': JOB_RUNNING, 'STARTED': JOB_RUNNING,   # Celery — un vocabulaire qu'on ne POSSÈDE pas
}


def normalize_job_status(value) -> str:
    """Un état QUELCONQUE (base, JSON, littéral d'app) → le vocabulaire commun.

    Prend une CHAÎNE, pas un objet : c'est ce qui la rend utilisable sur un état lu dans un
    JSON de nœud autant que sur un `item.status`. Une valeur inconnue revient en majuscules,
    inchangée — le comportement des tables qu'elle remplace, pour ne rien régresser.
    """
    s = str(value or '').upper()
    return JOB_STATUS_ALIASES.get(s, s)


class ProcessingTimeMixin(models.Model):
    """Durée RÉELLE de traitement, en secondes. Le worker la CALCULE déjà (il la passe au learner
    ETA via record_run) ; on la PERSISTE ici pour qu'elle reste affichée après rechargement
    (CARD_DESIGN §10.6 : le réel, en regard de la prédiction ETA). Généralise le
    processing_seconds/processing_display de transcriber = source unique.

    Modèle ABSTRAIT → chaque app concrète hérite le champ. Champ identique à celui de transcriber
    (default=0) → transcriber converge sans altération de colonne."""

    processing_seconds = models.FloatField(default=0)

    class Meta:
        abstract = True

    @property
    def processing_display(self) -> str:
        """Durée de traitement en unités (« 12 min 30 s », « 45 s », « 1 h 02 min ») — la brique
        commune des durées (`durations.format_elapsed`, 2026-11-19) ; '' si non mesurée."""
        from wama.common.utils.durations import format_elapsed
        return format_elapsed(self.processing_seconds)


class MediaDurationMixin:
    """`duration_display` d'un élément qui porte la durée de son média en secondes (`duration`) :
    l'horloge commune (« 1:35 », `durations.format_duration`, 2026-11-19) — celle des chips, que le
    volet lit (`detail_registry`) et que la card écrit. Sans champ : rien à ajouter en base."""

    @property
    def duration_display(self) -> str:
        from wama.common.utils.durations import format_duration
        return format_duration(getattr(self, 'duration', 0))


class NativeOutputsMixin(models.Model):
    """Les fichiers D'ORIGINE d'une card dont les réglages de sortie transforment le rendu
    (agrandissement, format) — gardés par la brique `output_formats.render_outputs` pour que la
    sortie se rejoue SEULE, sans regénérer (2026-10-03, décision de Fabien).

    Liste de chemins relatifs à MEDIA_ROOT ; vide (ou nulle) quand rien n'est transformé : le
    rendu EST alors l'original. ⚠ Une app qui hérite ce champ le DÉCLARE à la rétention
    (`RETENTION_MODELS[…]['path_lists']`) : c'est par là que le retrait d'une card, la purge et
    l'index des références le voient. Nullable : une colonne ajoutée ne doit pas faire échouer
    les insertions du code encore en service."""

    native_outputs = models.JSONField(null=True, blank=True, default=list)

    class Meta:
        abstract = True


class KeptOutputsMixin(models.Model):
    """Les fichiers des VERSIONS d'une card — ses sorties telles qu'une version les a gardées, pour
    qu'elle désigne un fichier qui ne s'écrase plus (`WAMA_COLLABORATION §7.2`). Hérité par TOUTE card
    de file (2026-12-03) : garder une version est un geste commun, pas la spécificité d'une app. Le
    champ reste vide tant que personne ne le demande.

    Entrées `{path, field, revision, sha256}` (chemin relatif à MEDIA_ROOT), plus `source` et
    `working` (`revisions._point_outputs`), écrites par `revisions.keep_version` et `keep_files`. Une entrée
    POINTE le fichier, rien n'est copié (2026-12-21) ; le passage suivant le met de côté avant d'écrire
    (`queue_duplication.set_aside_shared`). Un fichier que la card DÉSIGNE sans le posséder (une piste
    séparée) y est pointé aussi (`link_files`). Même
    forme que `NativeOutputsMixin` ; hériter ce mixin le déclare (`file_references.path_list_fields`),
    et c'est par là que le retrait d'une card, la purge, l'index des références et le déplacement
    d'un fichier le voient — sans qu'aucun d'eux n'apprenne les versions. Nullable, pour la même
    raison que `native_outputs`."""

    kept_outputs = models.JSONField(null=True, blank=True, default=list)
    #: Les versions de la card sont-elles ACTIVÉES (`WAMA_COLLABORATION §7.0bis`, décision 3 du 2026-12-08,
    #: forme tranchée par Fabien le 2026-12-13) ? Activées par un geste (« Versions ▸ Activer ») ou par une
    #: contrainte (un lot répété qui garde chaque passage) ; désactivées, elles ne s'effacent pas, on cesse
    #: seulement de les montrer et d'en garder. `None` : jamais réglé — la card suit ce qu'elle a déjà
    #: (activées si elle garde des versions). Lu et écrit par `revisions.versions_on` / `set_versions`.
    versions_enabled = models.BooleanField(null=True, blank=True)

    class Meta:
        abstract = True


class DerivedCardMixin(models.Model):
    """Une card NÉE d'une autre — un résultat d'une card devenu l'entrée d'une card sœur, dans le
    même lot (2026-11-12, demande de Fabien : séparer l'audio d'une card du composer en pistes,
    chaque piste devenant une card pour être transcrite seule). Écrit par la brique
    `common/utils/derived_cards.py`, jamais par une app.

    `derived_from` : la card source ; `derived_role` : ce que cette card en reçoit (`vocals`,
    `drums`…), qui fait l'IDENTITÉ de la card dérivée — relancer le process de la source remplace
    l'entrée des cards existantes au lieu d'en créer de nouvelles. Le FICHIER, lui, garde sa
    provenance par la brique commune (`InputProvenance`, kind `app`) : ce lien-ci relie les CARDS.

    `SET_NULL` : retirer la source ne retire pas ses pistes, qui possèdent leurs fichiers. Modèle
    ABSTRAIT → une migration additive par app concrète ; `db_default` pour le code en service."""

    derived_from = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name='derived_cards')
    derived_role = models.CharField(max_length=64, blank=True, default='', db_default='')

    #: Ce que sont les PARTIES qu'un process tire d'une card de ce modèle (singulier, pluriel) — dit par le pied
    #: de leur lot (`batch_identity.foot_of`) ; le composer : des pistes.
    PART_NOUNS = ('partie', 'parties')

    class Meta:
        abstract = True

    @property
    def derived_label(self) -> str:
        """Ce qui NOMME cette card sous sa source — son rôle, lisible (2026-11-23, Fabien : « ça
        simplifie le nommage des pistes séparées pour les identifier par instrument »). Rangée sous
        la card dont elle dérive (`batch_common.nest_derived_lots`), elle n'a plus à redire le nom
        du morceau : la file lit ce libellé. Le rôle tel quel ici ; l'app qui a un vocabulaire le
        traduit (le composer : « Piano », « Batterie »). '' pour une card qui ne dérive de rien. Une
        card EXTRAITE d'un segment dit ses bornes (`derived_cards.role_label`)."""
        from wama.common.utils.derived_cards import role_label
        return role_label(self.derived_role)


class QueueOrderMixin(models.Model):
    """Position MANUELLE de l'entrée dans la file (CARD_DESIGN §3bis — manipulation directe).

    L'entrée de file est le BATCH (unitaire = batch-of-1), donc l'ordre se porte ici et non
    sur l'objet métier : c'est la seule granularité où « déplacer une card au-dessus d'un lot »
    a un sens.

    ⚠ Ce champ MANQUAIT, et son absence rendait le drag&drop de niveau supérieur impossible à
    persister : `apply_queue_sort_filter` n'offrait que cinq tris CALCULÉS (récent / ancien /
    nom / lots d'abord / cards d'abord). Le backend de manipulation de lot, lui, était complet
    depuis le 2026-06-29 — d'où la roadmap qui annonçait « UI seule » alors qu'il manquait aussi
    une colonne. *Un backend complet pour le geste A ne dit rien du geste B.*

    SÉMANTIQUE DU 0 (et pourquoi ce n'est pas « premier »). `0` = **jamais ordonné à la main** ;
    le tri manuel place ces entrées EN TÊTE, par récence — c'est-à-dire exactement le tri
    `recent`, qui est le défaut. Un `reorder_queue` écrit `1..N` sur toutes les entrées qu'il
    voit. Conséquence VOULUE : un import qui arrive après un classement manuel apparaît en haut,
    au lieu de se noyer à une position arbitraire au milieu d'un ordre qu'il n'a pas connu.

    Modèle ABSTRAIT → une migration additive par app concrète (même forme que
    `ProcessingTimeMixin`). `db_index` parce que le tri manuel lit cette colonne à chaque
    affichage de file."""

    queue_index = models.IntegerField(default=0, db_index=True)

    class Meta:
        abstract = True


class BatchMixin:
    """Sémantique + cycle de fichiers communs aux modèles Batch (tout est batch ; unitaire = card unique)."""

    @property
    def is_unitary(self) -> bool:
        """True si le batch n'a qu'un seul membre → s'affiche en card unique.
        S'appuie sur `total` (maintenu exact par le signal batch_sync) → pas de requête."""
        return self.total == 1

    def cleanup_files(self) -> None:
        """Supprime le fichier batch partagé s'il n'est plus référencé. Défensif.
        Appelable aussi explicitement sur les chemins bulk (queryset.delete ne passe pas par delete())."""
        try:
            from wama.common.utils.queue_duplication import release_card_file
            if hasattr(self, 'batch_file'):
                release_card_file(self, 'batch_file')
        except Exception:
            pass

    def delete(self, *args, **kwargs):
        # Un batch nettoie son fichier partagé quand il est supprimé (quel que soit le déclencheur :
        # vue, signal de batch vidé, cascade). Centralise un nettoyage jusque-là éparpillé.
        self.cleanup_files()
        self.forget_states()
        return super().delete(*args, **kwargs)

    def forget_states(self) -> None:
        """Ce que WAMA retient d'un lot hors de sa ligne — sa référence de réglages, son nom, les
        cards qu'il laisse de côté — part avec lui, quel que soit le déclencheur (revérification du
        2026-12-20 : les lots vidés par « tout effacer » partaient par le signal du lot sans eux) —
        et ses PARTAGES (2026-12-23, `sharing.forget` : un partage vise l'entrée de file, le lot)."""
        from wama.common.services import batch_identity, batch_settings, card_activity, sharing
        self._states_forgotten = True             # la ligne effacée ensuite ne le refait pas (`queue_duplication`)
        for state in (batch_settings, batch_identity, card_activity, sharing):
            try:
                state.forget(self)
            except Exception:
                import logging
                logging.getLogger(__name__).debug(
                    "[BatchMixin] état du lot %s non oublié", self.pk, exc_info=True)


# ─────────────────────────────────────────────────────────────────────────────
# Appartenance organisationnelle + visibilité par scope (MONDES / partage / RAG)
# Voir docs/construction/mondes/WAMA_VISION_COMPLET.md §Les quatre mondes, memory/project_wama_mondes.md.
# ─────────────────────────────────────────────────────────────────────────────

# Autorité « maison » — celle de l'établissement qui héberge cette instance. Volontairement la
# chaîne VIDE : c'est la valeur qu'ont déjà toutes les lignes en base, donc la migration ne
# renomme rien et ne peut pas entrer en collision.
LOCAL_AUTHORITY = ''


class OrgUnit(models.Model):
    """Unité organisationnelle = nœud de l'arbre institut/université → département →
    labo/service → équipe. COLONNE VERTÉBRALE unique : sert l'héritage RAG, les portées
    de partage (toute famille `ScopedVisibility`) et les limites d'usage (`UsageLimit`) ; l'accès
    aux apps, lui, ne lit que niveaux et rôles (corrigé le 2026-12-07). Synchronisée depuis
    l'annuaire LDAP/SUPANN (`ou=structures`, `supannCodeEntiteParent`) ou saisie manuelle."""
    TYPE_CHOICES = [
        ('institut', 'Institut'), ('universite', 'Université'), ('etablissement', 'Établissement'),
        ('departement', 'Département'), ('labo', 'Laboratoire'), ('service', 'Service'),
        ('equipe', 'Équipe'), ('autre', 'Autre'),
    ]
    # ⚠ `code` N'EST PAS unique globalement (correctif S2 du 27/08, §8.6). `supannCodeEntite` est
    # unique PAR ÉTABLISSEMENT, pas entre établissements : deux universités ont chacune leur
    # « DSI », et avec `unique=True` la seconde était simplement impossible à créer. C'était le
    # SEUL point non évolutif de tout le modèle d'accès — audité comme tel, et refermé ici plutôt
    # que plus tard, parce que le code voyage (cf. `authority` ci-dessous).
    code = models.CharField(max_length=64, db_index=True,
                            help_text='supannCodeEntite (identifiant annuaire).')
    # L'AUTORITÉ qui émet ce code — l'établissement / l'annuaire d'origine (ex. un domaine).
    # Vide = « l'établissement de cette instance », ce qui préserve exactement l'unicité d'avant
    # pour toutes les lignes existantes : la migration est donc sans risque de collision.
    #
    # Pourquoi un CHAMP plutôt qu'un préfixe dans `code` (les deux options du §8.6) : le code doit
    # rester le code de l'annuaire TEL QUEL, sinon chaque synchro LDAP devient de la chirurgie de
    # chaîne (`OrgUnit.objects.filter(code=supannCodeEntite)` cesserait de fonctionner) et une
    # donnée déjà en base — `{IFSTTAR}LESCOT` — deviendrait illisible. La forme préfixée existe,
    # mais comme forme EXPORTÉE (`qualified_code`), là où le code cesse d'être interne.
    authority = models.CharField(max_length=64, blank=True, default='', db_index=True,
                                 help_text="Établissement/annuaire émetteur du code "
                                           "(vide = celui de cette instance).")
    name = models.CharField(max_length=192)
    unit_type = models.CharField(max_length=16, choices=TYPE_CHOICES, default='autre')
    parent = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL,
                               related_name='children')
    source = models.CharField(max_length=16, default='ldap')   # 'ldap' | 'manual'

    class Meta:
        ordering = ['name']
        verbose_name = 'Unité organisationnelle'
        constraints = [
            models.UniqueConstraint(fields=['authority', 'code'],
                                    name='orgunit_authority_code_unique'),
        ]

    def __str__(self):
        return f'{self.name} ({self.get_unit_type_display()})'

    @classmethod
    def local(cls):
        """Les unités de l'établissement de CETTE instance (`authority=''`).

        🔴 Tout `filter(code=…)` interne passe par ici. Rendre `code` non unique sans refermer les
        résolutions internes déplacerait simplement le défaut : le jour où une unité étrangère
        porterait le même code, `filter(code=…).first()` en choisirait une AU HASARD (ordering par
        `name`), sans rien signaler. C'est exactement la panne muette de `/model-manager/` —
        connue, documentée, jamais refermée. On la referme ici en même temps qu'on l'ouvre."""
        return cls.objects.filter(authority=LOCAL_AUTHORITY)

    @property
    def qualified_code(self):
        """Identifiant **globalement** unique — la forme sous laquelle le code SORT de WAMA.

        Un manifeste porte `scope_org_unit` en clair (str, pas une FK) et voyage : c'est le seul
        endroit où le code devient un identifiant PUBLIC, donc le seul qui doive être qualifié.
        Sans autorité, la forme est le code nu — les manifestes déjà écrits restent lisibles."""
        return f'{self.authority}:{self.code}' if self.authority else self.code

    @classmethod
    def split_qualified(cls, value):
        """`'univ:DSI'` → `('univ', 'DSI')` ; `'DSI'` → `('', 'DSI')`.

        Accepte les DEUX formes exprès : les manifestes antérieurs au 27/08 portent le code nu, et
        les rejeter reviendrait à casser la portabilité qu'on cherche justement à protéger."""
        value = (value or '').strip()
        autorite, sep, code = value.partition(':')
        return (autorite, code) if sep else ('', value)

    @classmethod
    def resolve_qualified(cls, value):
        """L'unité désignée par un code qualifié OU nu, ou None. Point d'entrée UNIQUE : c'est
        ici qu'on saura quoi faire le jour où un manifeste arrivera d'un autre établissement."""
        autorite, code = cls.split_qualified(value)
        if not code:
            return None
        return cls.objects.filter(authority=autorite, code=code).first()

    def ancestors(self, include_self=True):
        """Chaîne racine→…→self (liste d'OrgUnit), garde anti-cycle."""
        chain, node, guard = [], self, 0
        while node and guard < 20:
            chain.append(node)
            node = node.parent
            guard += 1
        chain.reverse()
        return chain if include_self else chain[:-1]

    def self_and_ancestor_ids(self):
        return [u.id for u in self.ancestors(include_self=True)]


class TracedRow(models.Model):
    """Mixin ABSTRAIT de tout modèle qui peut porter une protection : ses lignes chargées et enregistrées
    s'inscrivent au relevé ouvert, s'il y en a un (`utils/read_trace`)."""

    class Meta:
        abstract = True

    @classmethod
    def from_db(cls, *args, **kwargs):
        row, rows = super().from_db(*args, **kwargs), loaded_rows.get()
        if rows is not None:
            rows.append(row)
        return row

    def save(self, *args, **kwargs):
        born, rows = self._state.adding, saved_rows.get()
        super().save(*args, **kwargs)
        if rows is not None:
            rows.append((self, born))


class Project(TracedRow):
    """Projet de recherche = groupe de collaboration EXPLICITE qui peut TRAVERSER l'arbre
    org : org propriétaire (labo) MAIS membres pouvant venir d'autres orgs (partenaires :
    autre labo/institut/université). Le partage par unité (`OrgUnit`) ne couvre PAS un projet
    inter-établissements → un `Project` est le 4e scope de partage. Voir §MONDES/Projets."""
    code = models.CharField(max_length=64, unique=True, db_index=True)
    name = models.CharField(max_length=192)
    description = models.TextField(blank=True, default='')
    owner_org = models.ForeignKey(OrgUnit, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name='projects',
                                  help_text='Unité propriétaire (labo porteur).')
    lead = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.SET_NULL,
                             related_name='led_projects', help_text='Responsable du projet.')
    #: À QUI il est (D4 du 2026-12-17 : tout compte crée un projet, qui lui appartient) — `lead` est le
    #: responsable, pas l'auteur. Vide : créé dans l'administration.
    owner = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.SET_NULL,
                              related_name='owned_projects', help_text='Compte qui a créé le projet.')
    members = models.ManyToManyField('auth.User', through='ProjectMembership',
                                     related_name='projects', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Projet'

    def __str__(self):
        return f'{self.name} ({self.code})'


class ProjectMembership(models.Model):
    """Adhésion d'un utilisateur à un projet, avec son rôle et son org (traçabilité
    cross-org : de quel labo/établissement vient chaque partenaire)."""
    ROLE_CHOICES = [('lead', 'Responsable'), ('member', 'Membre'), ('partner', 'Partenaire'),
                    ('viewer', 'Lecture seule')]
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='memberships')
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, related_name='project_memberships')
    role = models.CharField(max_length=16, choices=ROLE_CHOICES, default='member')
    org = models.ForeignKey(OrgUnit, null=True, blank=True, on_delete=models.SET_NULL,
                            related_name='+', help_text='Org d\'origine du membre (partenaire).')
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('project', 'user')
        verbose_name = 'Adhésion projet'

    def __str__(self):
        return f'{self.user_id} @ {self.project_id} ({self.role})'


def user_projects(user):
    """Ids des projets dont l'utilisateur est membre (tous rôles)."""
    if not getattr(user, 'is_authenticated', False):
        return set()
    return set(ProjectMembership.objects.filter(user=user).values_list('project_id', flat=True))


def user_scope_org_ids(user):
    """Ensemble des OrgUnit ids « couvrant » l'utilisateur : ses unités de rattachement
    ET tous leurs ancêtres. Un item partagé au LABO est visible pour un membre d'une
    ÉQUIPE du labo (l'équipe a le labo pour ancêtre)."""
    if not getattr(user, 'is_authenticated', False):
        return set()
    prof = getattr(user, 'profile', None)
    if prof is None:
        return set()
    ids = set()
    for u in OrgUnit.local().filter(code__in=set(profile_org_codes(prof))):
        ids.update(u.self_and_ancestor_ids())
    return ids


def profile_org_codes(prof):
    """Le code d'annuaire qui RATTACHE un profil : son unité PRINCIPALE, et elle seule — la règle
    UNE fois, pour les portées de partage, le RAG d'unité (`memory.index._resolve_unit`), « Mon
    RAG », le profil et la constellation des utilisateurs. Rend une liste d'au plus un code.

    Décision de Fabien, 2026-11-25 : *« une seule appartenance affichée et utilisée dans tout ce
    qui est partage, RAG, etc. […] la principale/officielle »*. L'annuaire porte, pour une même
    unité, ses codes hérités à côté du code en vigueur : les lire tous donnait à choisir entre
    trois « unités » qui n'en sont qu'une. Mesuré ce jour-là sur la base : rien n'était rangé
    dans une unité, aucun profil ne nommait d'unité cible — la règle ne retire rien à personne."""
    code = getattr(prof, 'org_entity_code', '') if prof is not None else ''
    return [code] if code else []


class ElementPreference(models.Model):
    """ABONNEMENT d'un utilisateur à un élément de catalogue (app, modèle, fonction, skill…).

    🔴 C'est une PRÉFÉRENCE, PAS UN DROIT (PROFILES_PERMISSIONS §8.1). Elle ne peut que
    RESTREINDRE ce que l'utilisateur voit à l'intérieur de ce à quoi il a DÉJÀ droit, jamais
    l'élargir. Aucune décision d'accès ne consulte cette table — c'est ce qui la rend sûre par
    construction, et livrable avant la couche de droits (`AccessGrant`, §8.2, pas encore écrite).

    ⚠ SEULES LES EXCEPTIONS SONT STOCKÉES. Le défaut est « abonné à tout ce que mon rôle
    autorise » : un compte neuf n'a aucune ligne ici et voit tout ce à quoi il a droit. Se
    désabonner écrit une ligne, se réabonner l'EFFACE. Stocker l'état complet aurait exigé de
    semer une ligne par (utilisateur × élément) à la création du compte, puis à chaque nouvel
    élément installé — un invariant à maintenir, donc un invariant qui dérive.

    `element_id` est une CLÉ TEXTUELLE, pas une FK : les éléments ne sont pas tous des lignes en
    base (un skill est un fichier `.md`). Un élément qui disparaît laisse une ligne orpheline
    inoffensive — elle ne masque plus rien puisque l'élément n'est plus listé.
    """
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE,
                             related_name='element_preferences')
    kind = models.CharField(max_length=16, db_index=True)      # cf. services/subscriptions.KINDS
    element_id = models.CharField(max_length=128)
    subscribed = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('user', 'kind', 'element_id')]
        verbose_name = "Préférence d'abonnement"
        verbose_name_plural = "Préférences d'abonnement"

    def __str__(self):
        etat = 'abonné' if self.subscribed else 'masqué'
        return f'{self.user} · {self.kind}:{self.element_id} ({etat})'


class UserAppSetting(models.Model):
    """RÉGLAGE GLOBAL d'un utilisateur pour une app — DURABLE (brique `utils/user_settings.py`).

    Décision de Fabien du 2026-09-15 (`ROADMAP §23.3bis`) : « les réglages de cards sont bien
    persistés en base par utilisateur, mais les réglages globaux utilisateur ne le sont pas ».
    Ils vivaient dans le cache Redis, expirés au bout de 30 jours et perdus à un redémarrage sans
    instantané. Déclenché par le modèle choisi de l'assistant, qui doit être une préférence
    persistante lue par toutes les surfaces.

    Ce n'est PAS l'endroit des réglages d'un élément (colonnes de la table de l'app), ni des
    préférences d'interface (`accounts.UserProfile`), ni des profils nommés : c'est le
    pré-remplissage et les choix globaux par app. Forme reprise d'`ElementPreference`.
    """
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE,
                             related_name='app_settings')
    app = models.CharField(max_length=64, db_index=True)
    name = models.CharField(max_length=128)
    value = models.JSONField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('user', 'app', 'name')]
        verbose_name = "Réglage utilisateur d'app"
        verbose_name_plural = "Réglages utilisateur d'app"

    def __str__(self):
        return f'{self.user} · {self.app}.{self.name}'


class Notification(models.Model):
    """Notification DANS WAMA — la brique de `WAMA_COLLABORATION.md §2.3` : destinataire, type
    d'événement, lien vers l'élément, lu / non lu ; un badge dans l'en-tête et une page.

    Premier morceau posé le 2026-09-24, pour un premier type d'événement : la mort d'un worker
    Celery (demande de Fabien : « il me faudrait aussi une notification dans wama lui-même »).
    Les préférences type × canal (§5.2) restent la marche 5 : aujourd'hui l'appelant choisit
    ses canaux (`utils/notifications.py`).
    """
    recipient = models.ForeignKey('auth.User', on_delete=models.CASCADE,
                                  related_name='notifications')
    kind = models.CharField(max_length=64, db_index=True)
    title = models.CharField(max_length=255)
    body = models.TextField(blank=True, default='')
    url = models.CharField(max_length=500, blank=True, default='')
    #: L'ÉLÉMENT dont elle parle — le « lien vers l'élément » de §2.3, que seule une URL de page
    #: portait. Même convention que `RunOutcome` / `ScheduledAction` (app + type + id, pas de FK
    #: générique) ; vide pour une notification sans élément (mort d'un worker). Posé par la fin
    #: de tâche (`notify_job_end`, 2026-10-06) : c'est ce qui permet à une surface — la passerelle
    #: de canaux — de retrouver l'élément, son fil d'origine et sa sortie.
    #: `db_default` : la base remplit seule ces colonnes, donc le code EN SERVICE (pas encore
    #: rechargé, qui les ignore) crée encore ses notifications — la mort d'un worker comprise.
    app = models.CharField(max_length=32, blank=True, default='', db_default='', db_index=True)
    object_type = models.CharField(max_length=64, blank=True, default='', db_default='')
    object_id = models.CharField(max_length=64, blank=True, default='', db_default='',
                                 db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    #: Partie dans un RÉSUMÉ DU JOUR (2026-12-24, `utils/notifications.send_daily_digests`) : marquée
    #: APRÈS l'envoi réussi — un envoi en échec la garde pour le suivant, et un changement d'heure du
    #: résumé ne la renvoie pas. Vide pour le code en service avant sa relance (colonne nullable).
    emailed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['recipient', 'read_at'])]
        verbose_name = "Notification"
        verbose_name_plural = "Notifications"

    def __str__(self):
        return f'{self.recipient} · {self.kind} · {self.title}'


class ScopedVisibility(TracedRow):
    """Mixin ABSTRAIT : visibilité par scope (privé / PROJET / unité org / public).
    - `unit` + `scope_org_unit` : partagé avec l'unité ET ses sous-unités (labo→équipes) ;
    - `project` + `scope_project` : partagé avec les MEMBRES d'un projet (peut TRAVERSER
      les orgs : partenaires d'un autre labo/université). Utilisé par médiathèque + fonctions."""
    VIS_PRIVATE, VIS_PROJECT, VIS_UNIT, VIS_PUBLIC = 'private', 'project', 'unit', 'public'
    VIS_CHOICES = [(VIS_PRIVATE, 'Privé'), (VIS_PROJECT, 'Projet (membres, cross-org)'),
                   (VIS_UNIT, 'Unité (labo/dépt/univ…)'), (VIS_PUBLIC, 'Public')]
    visibility = models.CharField(max_length=12, choices=VIS_CHOICES, default=VIS_PRIVATE,
                                  db_index=True)
    scope_org_unit = models.ForeignKey(OrgUnit, null=True, blank=True,
                                       on_delete=models.SET_NULL, related_name='+',
                                       help_text="Unité de partage si visibility='unit'.")
    scope_project = models.ForeignKey('common.Project', null=True, blank=True,
                                      on_delete=models.SET_NULL, related_name='+',
                                      help_text="Projet de partage si visibility='project'.")

    class Meta:
        abstract = True

def owner_field_of(model) -> str:
    """Le champ qui nomme le PROPRIÉTAIRE d'un élément partageable : `user` pour un élément de travail
    (card, lot, média, document du RAG, pipeline), `owner` pour un élément de catalogue, vide quand il
    est système (`ROADMAP §29`). LA règle, dérivée du modèle, que lisent le filtre commun, la modale de
    partage, le partage à une personne et le retrait d'un droit (cartographie du 2026-12-07,
    `WAMA_COLLABORATION §4.8` D1 : ces chemins supposaient `user`, et une ligne à `owner` ne s'y
    partageait jamais à une personne)."""
    from django.core.exceptions import FieldDoesNotExist
    try:
        model._meta.get_field('user')
        return 'user'
    except FieldDoesNotExist:
        return 'owner'


def owner_id_of(obj):
    """L'identifiant du propriétaire de `obj` (`owner_field_of`), None pour un élément système."""
    return getattr(obj, f'{owner_field_of(type(obj))}_id', None)


def scoped_visible_q(user, owner_field='user', model=None):
    """`Q` filtrant les objets ScopedVisibility visibles pour `user` : les siens + les
    publics + ceux partagés à une unité qui le couvre + ceux partagés à un projet dont
    il est membre (le scope PROJET traverse les orgs → partenaires externes).

    `model` (2026-10-06) : + ceux partagés à `user` EN PERSONNE — une ligne `ObjectGrant`
    accordée (`WAMA_COLLABORATION §2.1` : « les partages à une personne vivent dans les
    lignes » ; §4.5 : en EXTENSION de ce filtre, jamais un second chemin). Sans `model` (appel
    direct sur une table sans partage nominatif : mémoire, RAG, fonctions), rien ne change.

    Portées en CODES (2026-10-18, `ROADMAP §29` étape 2) : `Manifest` porte ses portées en codes,
    pas en clés étrangères, parce qu'un manifeste voyage. Le filtre le lit sur le `model` : un
    champ de portée qui n'est pas une relation se compare aux codes des unités et des projets de
    `user`. Même filtre, aucune seconde lecture des portées."""
    branches = scope_branches(user, owner_field=owner_field, model=model)
    q = branches['public']
    for level in ('owner', 'unit', 'project', 'person'):
        if level in branches:
            q |= branches[level]
    return q


def scope_branches(user, owner_field='user', model=None) -> dict:
    """Les BRANCHES du filtre commun, une par niveau — `public`, `owner` (les siens), `unit`,
    `project`, `person` (partagés à lui en personne, avec `model`) ; un niveau qui ne couvre rien
    pour `user` est absent. `scoped_visible_q` les réunit ; un lecteur qui CHOISIT ses niveaux (le
    rappel du RAG, `memory.store._q_levels`) les prend une à une — jamais une seconde écriture des
    portées, qui ne suivrait pas celle-ci (écart 7 de `WAMA_COLLABORATION §4.8`, 2026-12-07)."""
    from django.db.models import Q
    branches = {'public': Q(visibility=ScopedVisibility.VIS_PUBLIC)}
    if getattr(user, 'is_authenticated', False):
        branches['owner'] = Q(**{owner_field: user})
        if model is not None:     # ce dont il se dessaisit n'est plus à lui (`relinquished_ids`)
            branches['owner'] &= ~Q(pk__in=ObjectGrant.relinquished_ids(user, model))
        ids = user_scope_org_ids(user)
        if ids:
            branches['unit'] = Q(visibility=ScopedVisibility.VIS_UNIT,
                                 **_scope_lookup(model, 'scope_org_unit', ids, _unit_codes))
        pids = user_projects(user)
        if pids:
            branches['project'] = Q(visibility=ScopedVisibility.VIS_PROJECT,
                                    **_scope_lookup(model, 'scope_project', pids, _project_codes))
        if model is not None:
            branches['person'] = Q(pk__in=ObjectGrant.visible_ids_for(user, model))
    return branches


def catalogue_visible_q(user, owner_field='owner', model=None):
    """`Q` des éléments d'un CATALOGUE (modèles, puis librairies, fonctions…) que `user` voit
    (`ROADMAP §29`, étape 3).

    Même filtre que les instances (`scoped_visible_q`), avec deux différences voulues :
    - le propriétaire s'appelle `owner` : un élément SYSTÈME n'en a pas, et il est public — il
      passe donc par la branche publique, pour tout compte et sans compte ;
    - **l'administrateur voit tout** (décision c du 2026-10-18 : « pour le moment »), éléments
      privés d'autrui compris. C'est ici, et seulement ici, que cette décision s'ajuste.
    Sans compte (`user=None` : une tâche de fond, un tirage sans appelant), seul le public passe :
    un élément privé n'est jamais choisi pour quelqu'un qu'on ne connaît pas."""
    from django.db.models import Q
    from wama.accounts.permissions import is_admin_tier
    if is_admin_tier(user):
        return Q()
    return scoped_visible_q(user, owner_field=owner_field, model=model)


def _scope_lookup(model, field, ids, codes_of):
    """La condition d'une portée : `<champ>_id__in` sur une clé étrangère, `<champ>__in` sur
    les codes quand le modèle porte la portée en clair (`Manifest`)."""
    if model is not None and not model._meta.get_field(field).is_relation:
        return {f'{field}__in': codes_of(ids)}
    return {f'{field}_id__in': ids}


def _unit_codes(ids):
    """Les codes sous lesquels un manifeste nomme ces unités : `qualified_code`, la forme que
    l'extraction écrit — le code nu pour une unité de cette instance, `autorité:code` sinon."""
    return sorted({unit.qualified_code for unit in OrgUnit.objects.filter(id__in=ids)})


def _project_codes(ids):
    return list(Project.objects.filter(id__in=ids).values_list('code', flat=True))


# La portée d'UNE ligne, sous ses deux formes (2026-12-05, `WAMA_DATA_WORLD` point G, verrou 0) :
# les clés étrangères des modèles `ScopedVisibility`, les CODES d'un manifeste (`Manifest`). Le
# filtre lisait déjà les deux (`_scope_lookup`) ; le geste de partage, la pastille et les pages
# n'écrivaient et ne lisaient que les clés — un manifeste partagé à un projet aurait perdu son projet.

def _scope_in_codes(model) -> bool:
    from django.core.exceptions import FieldDoesNotExist
    try:
        return not model._meta.get_field('scope_org_unit').is_relation
    except FieldDoesNotExist:
        return False


def scope_ids(obj) -> tuple:
    """`(id d'unité, id de projet)` de la portée d'une ligne, `None` pour l'absent — un code qu'aucune
    unité ni aucun projet de cette instance ne porte compte comme absent."""
    if not _scope_in_codes(type(obj)):
        return getattr(obj, 'scope_org_unit_id', None), getattr(obj, 'scope_project_id', None)
    unit = OrgUnit.resolve_qualified(obj.scope_org_unit) if obj.scope_org_unit else None
    project = Project.objects.filter(code=obj.scope_project).first() if obj.scope_project else None
    return (unit.pk if unit else None), (project.pk if project else None)


def scope_values(model, unit_id=None, project_id=None) -> dict:
    """Les champs à ÉCRIRE pour poser la portée `(unit_id, project_id)` sur une ligne de `model` :
    les clés sur une ligne `ScopedVisibility`, les codes (vides pour l'absent) sur un manifeste."""
    if not _scope_in_codes(model):
        return {'scope_org_unit_id': unit_id, 'scope_project_id': project_id}
    return {'scope_org_unit': (_unit_codes([unit_id]) or [''])[0] if unit_id else '',
            'scope_project': (_project_codes([project_id]) or [''])[0] if project_id else ''}


def scope_relations(model) -> list:
    """Les champs de portée d'un modèle qu'un `select_related` peut suivre (aucun sur un manifeste)."""
    return [] if _scope_in_codes(model) else ['scope_org_unit', 'scope_project']


class ShareConsent(models.Model):
    """Le CONSENTEMENT donné en partageant un élément qui porte une PERSONNE — et son retrait.

    Décision de Fabien (2026-09-30) : partager une voix, c'est la rendre employable par d'autres ;
    il faut PRÉVENIR celui qui partage et lui faire VALIDER son consentement (sinon il annule), et
    il peut retirer le partage à tout moment. Ce qu'un élément porte d'une personne se DÉCLARE
    (`share_consent_subject()` du modèle ; pour la médiathèque, `natures.Nature.personal`) — le
    service de partage commun (`common/services/sharing`) ne connaît aucune app.

    En AJOUT SEUL, une ligne par geste : partage consenti (`statement` = le texte exact validé) ou
    retrait (`visibility='private'`, `statement` vide). C'est la preuve qu'un registre de
    traitement demande (qui, quand, quoi, jusqu'où). ⚠ Ce n'est PAS encore la « ligne de partage »
    `ObjectGrant` (`WAMA_COLLABORATION §4.3`, cible avec l'écriture partagée) : c'en est la
    MÉMOIRE pour les éléments personnels, qui s'y versera le jour où elle existera.
    Cible par chaîne + pk (convention de `RunOutcome` ci-dessous) : aucune FK générique.
    """
    object_type = models.CharField(max_length=64)            # `app_label.ModelName`
    object_id = models.PositiveBigIntegerField(db_index=True)
    user = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True,
                             related_name='share_consents')
    username = models.CharField(max_length=150, blank=True, default='')   # gardé si le compte part
    visibility = models.CharField(max_length=12)
    scope_org_unit = models.ForeignKey('common.OrgUnit', null=True, blank=True,
                                       on_delete=models.SET_NULL, related_name='+')
    scope_project = models.ForeignKey('common.Project', null=True, blank=True,
                                      on_delete=models.SET_NULL, related_name='+')
    subject = models.CharField(max_length=200)               # « la voix d'une personne »
    statement = models.TextField(blank=True, default='')     # le texte validé ; vide = retrait
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['object_type', 'object_id'])]
        verbose_name = 'Consentement de partage'
        verbose_name_plural = 'Consentements de partage'

    @property
    def is_withdrawal(self) -> bool:
        return self.visibility == ScopedVisibility.VIS_PRIVATE

    def __str__(self):
        what = 'retrait' if self.is_withdrawal else self.visibility
        return f'{self.username or self.user_id} · {self.object_type}#{self.object_id} · {what}'


class ReceivedEntry(models.Model):
    """Le RANGEMENT, chez le destinataire, d'une entrée de file qu'on lui a partagée (2026-10-02).

    `WAMA_COLLABORATION §3bis.2` — *une card reçue est indépendante dans SA file* : il la retire
    (« retirer de ma file » ≠ supprimer : l'originale n'est jamais touchée) et il l'ordonne, sans
    que rien ne change chez le propriétaire. La ligne ne porte AUCUN droit : c'est la visibilité de
    l'élément (`ScopedVisibility`) qui dit s'il peut le voir. Elle n'existe qu'à partir du premier
    geste de rangement — une card reçue sans ligne est simplement affichée.

    La cible est l'ENTRÉE de file : le LOT (une file se construit à partir des lots, et partager
    une card partage son lot), ou la card elle-même quand elle n'a pas de lot (converter, avant le
    rangement paresseux de son propriétaire). Cible par chaîne + pk, comme `ShareConsent`.
    """
    recipient = models.ForeignKey('auth.User', on_delete=models.CASCADE,
                                  related_name='received_entries')
    object_type = models.CharField(max_length=64)            # `app_label.ModelName`
    object_id = models.PositiveBigIntegerField()
    hidden_at = models.DateTimeField(null=True, blank=True)  # retirée de SA file
    queue_index = models.PositiveIntegerField(default=0)     # SON ordre manuel (0 = jamais ordonné)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['recipient', 'object_type', 'object_id'],
                                               name='unique_received_entry')]
        verbose_name = 'Entrée reçue (rangement)'
        verbose_name_plural = 'Entrées reçues (rangement)'

    def __str__(self):
        return f'{self.recipient} · {self.object_type}#{self.object_id}'


class ObjectGrant(models.Model):
    """Un DROIT sur une instance — et la DEMANDE de ce droit : la même ligne (2026-10-03).

    La table dessinée au `WAMA_COLLABORATION §4.3` : *« la demande ET le droit sont la même ligne :
    demander = une ligne `requested` que le propriétaire passe à `granted` »*. ⚠ Pas `AccessGrant`
    (`PROFILES_PERMISSIONS §8.7`), qui porte les droits sur une APP ; celle-ci, sur un ÉLÉMENT.

    Premier usage (décision de Fabien, 2026-10-03) : le destinataire d'une card reçue DEMANDE un
    niveau — la PROPRIÉTÉ, seule honorable aujourd'hui (l'accepter déclenche « Transférer à… ») ;
    modification et collaboration sont affichées grisées tant que leur mode n'existe pas. Les
    niveaux suivent la proposition M4 (`read | fork | collaborate`), plus `own`.
    Cible par chaîne + pk, comme `ShareConsent` et `ReceivedEntry` (le §4.3 dessinait une clé
    générique : la convention du code a prévalu).

    Bénéficiaire (2026-10-06) : une PERSONNE (`beneficiary`) — demande, ou partage nominatif, que
    `scoped_visible_q` lit —, OU une PORTÉE (`visibility` + son unité ou son projet, comme
    `ShareConsent`), `beneficiary` vide. La ligne de portée est la MÉMOIRE DATÉE d'un partage par
    portée (`WAMA_COLLABORATION §2.1` : *« chaque geste de partage écrit une ligne, qu'il vise une
    branche ou une personne ; la colonne `visibility` reste le filtre rapide »*) : elle n'est
    jamais lue pour décider qui voit — c'est la colonne de l'élément qui le dit.
    """
    LEVEL_READ, LEVEL_FORK, LEVEL_COLLABORATE, LEVEL_OWN = 'read', 'fork', 'collaborate', 'own'
    #: La PROMOTION au système d'un élément d'auteur (`ROADMAP §29`, 2026-10-20) : l'auteur la
    #: demande (`beneficiary`), un ADMINISTRATEUR la tranche — pas le propriétaire, à la
    #: différence des autres niveaux (`access_requests.request_promotion`). Accordée, elle ne fait
    #: rien voir à personne : l'élément devient système.
    LEVEL_SYSTEM = 'system'
    #: Le RETRAIT POUR TOUS d'un élément partagé (2026-12-23, marche M2 de `WAMA_COLLABORATION
    #: §4.8`) : son propriétaire (`granted_by`) DEMANDE à chaque partage d'y consentir — une ligne
    #: par personne hors du niveau (`beneficiary`), et pour un partage à un NIVEAU une ligne par
    #: administrateur, la portée recopiée (`visibility`). Proposée (`offered`) : son destinataire
    #: répond ; refusée ou sans réponse, elle passe `requested` et un ADMINISTRATEUR tranche
    #: (`share_removal`). Accordée, elle ne fait rien voir : elle retire.
    LEVEL_REMOVE = 'remove'
    #: Le RETRAIT D'UN PARTAGE (2026-12-23, décision de Fabien : « l'accord aussi pour Retirer le
    #: partage ») : les mêmes lignes et la même règle de consentement que `remove`, pour UN partage —
    #: accordée, elle retire ce partage-là ; l'élément reste à son propriétaire.
    LEVEL_UNSHARE = 'unshare'
    #: L'EFFACEMENT RGPD (art. 17) d'un élément partagé (2026-12-24, décision de Fabien) : son
    #: propriétaire (`granted_by`) le demande, UN administrateur le valide — ni consentement des
    #: destinataires, ni héritier, ni délai de partage. UNE ligne, sans `beneficiary`, posée d'emblée
    #: `requested` (en arbitrage) ; accordée, l'élément est effacé partout (`share_removal.erase`).
    LEVEL_ERASE = 'erase'
    #: La LEVÉE D'UNE PROTECTION posée par un autre (2026-12-29, décision de Fabien) : `granted_by` la
    #: demande, `beneficiary` la tient et répond ; sans bénéficiaire, un administrateur
    #: (`services/protection_requests`). Accordée, elle ne fait rien voir à personne.
    LEVEL_UNPROTECT = 'unprotect'
    LEVEL_CHOICES = [(LEVEL_READ, 'Lecture seule'), (LEVEL_FORK, 'Modification'),
                     (LEVEL_COLLABORATE, 'Collaboration'), (LEVEL_OWN, 'Propriété'),
                     (LEVEL_SYSTEM, 'Système'), (LEVEL_REMOVE, 'Retrait'),
                     (LEVEL_UNSHARE, 'Retrait du partage'), (LEVEL_ERASE, 'Effacement (RGPD)'),
                     (LEVEL_UNPROTECT, "Levée d'une protection")]
    #: Les demandes de retrait qui attendent un ACCORD (`share_removal`) — l'effacement compris, que
    #: tranche un administrateur.
    REMOVAL_LEVELS = (LEVEL_REMOVE, LEVEL_UNSHARE, LEVEL_ERASE)
    STATE_REQUESTED, STATE_GRANTED, STATE_REFUSED = 'requested', 'granted', 'refused'
    #: Un droit ACCORDÉ puis retiré par le propriétaire (E5, 2026-10-03) — effet immédiat sur les
    #: gestes suivants ; distinct d'un refus, qui répond à une demande.
    STATE_REVOKED = 'revoked'
    #: Un partage PROPOSÉ à une personne, qui attend SA réponse (2026-12-01, décision de Fabien :
    #: « une notification avec acceptation […] s'aligne avec le reste ») — le miroir d'une
    #: demande : là, le bénéficiaire demande et le propriétaire répond ; ici, le propriétaire
    #: propose (`granted_by`) et le bénéficiaire répond. Rien n'est vu avant l'accord : seule une
    #: ligne `granted` est en vigueur (`in_force`). Pour une famille qui le DÉCLARE
    #: (`Registry.share_needs_acceptance`).
    STATE_OFFERED = 'offered'
    STATE_CHOICES = [(STATE_REQUESTED, 'Demandé'), (STATE_GRANTED, 'Accordé'),
                     (STATE_REFUSED, 'Refusé'), (STATE_REVOKED, 'Retiré'),
                     (STATE_OFFERED, 'Proposé')]
    #: Les niveaux qui font VOIR l'élément à leur bénéficiaire (partage à une personne,
    #: 2026-10-06). La propriété n'en est pas : accordée, elle cède l'élément (« Transférer à… »).
    VISIBLE_LEVELS = (LEVEL_READ, LEVEL_FORK, LEVEL_COLLABORATE)

    object_type = models.CharField(max_length=64)            # `app_label.ModelName`
    object_id = models.PositiveBigIntegerField()
    surface = models.CharField(max_length=64, blank=True, default='')   # coordonnées du partage
    beneficiary = models.ForeignKey('auth.User', on_delete=models.CASCADE, null=True, blank=True,
                                    related_name='object_grants')
    # La PORTÉE d'une ligne sans bénéficiaire (2026-10-06) — mêmes champs que `ShareConsent`.
    # `db_default` : le code en service avant sa relance insère sans cette colonne.
    visibility = models.CharField(max_length=12, blank=True, default='', db_default='')
    scope_org_unit = models.ForeignKey('common.OrgUnit', null=True, blank=True,
                                       on_delete=models.SET_NULL, related_name='+')
    scope_project = models.ForeignKey('common.Project', null=True, blank=True,
                                      on_delete=models.SET_NULL, related_name='+')
    level = models.CharField(max_length=16, choices=LEVEL_CHOICES)
    state = models.CharField(max_length=12, choices=STATE_CHOICES, default=STATE_REQUESTED,
                             db_index=True)
    #: La ligne est une PROPOSITION de son auteur (`granted_by`) à son bénéficiaire, pas une
    #: demande — et le reste une fois répondue : la page de la demande le dit (2026-12-01).
    #: `db_default` : le code en service avant sa relance insère sans cette colonne.
    offered = models.BooleanField(default=False, db_default=False)
    granted_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    #: Le MOTIF de la réponse (2026-12-24) — le mot d'`accounts.AccessGrant.reason`. Un administrateur
    #: qui REFUSE un effacement RGPD le donne, et son auteur le reçoit (art. 12.4 : un refus se motive).
    #: `db_default` : le code en service avant sa relance insère sans cette colonne.
    reason = models.TextField(blank=True, default='', db_default='')
    #: Un effacement RGPD (`LEVEL_ERASE`) qui emporte aussi les COPIES faites par d'autres à partir de
    #: l'élément (2026-12-24, décision de Fabien : une case au geste, cochée par défaut) — gardé sur la
    #: demande jusqu'à la décision (`share_removal.erase`).
    with_copies = models.BooleanField(default=False, db_default=False)
    #: …et ce que SON AUTEUR en a tiré — pistes, extraits, copies, assets (2026-12-27, décision de
    #: Fabien : une case au geste, décochée par défaut ; `share_removal._erase_drawn`).
    with_drawn = models.BooleanField(default=False, db_default=False)
    #: Le CLASSEUR par lequel ce droit a été donné (2026-12-26, `services/binder_sharing`) : partager un
    #: classeur partage ce qu'il contient, et retirer ce partage ne reprend que ces lignes-là. Vide : un
    #: partage donné sur l'élément lui-même.
    through_binder = models.ForeignKey('common.Binder', on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name='+')

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['object_type', 'object_id'])]
        verbose_name = "Droit sur un élément (ou sa demande)"
        verbose_name_plural = "Droits sur des éléments (et demandes)"

    def __str__(self):
        who = self.beneficiary if self.beneficiary_id else self.visibility
        return f'{who} · {self.level} · {self.object_type}#{self.object_id} · {self.state}'

    @classmethod
    def in_force(cls):
        """Les droits EN VIGUEUR : accordés et non expirés — la seule lecture qui vaille (E5)."""
        from django.db.models import Q
        from django.utils import timezone
        return cls.objects.filter(state=cls.STATE_GRANTED).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()))

    @classmethod
    def visible_ids_for(cls, user, model):
        """Les pk des `model` partagés à `user` en personne (sous-requête, pas de liste) — la
        branche que `scoped_visible_q` ajoute à ses portées."""
        return (cls.in_force().filter(object_type=model._meta.label, beneficiary=user,
                                      level__in=cls.VISIBLE_LEVELS)
                .values('object_id'))

    @classmethod
    def relinquished_ids(cls, user, model):
        """Les pk des `model` dont `user` se DESSAISIT (2026-12-23, marche M1 de
        `WAMA_COLLABORATION §4.8`) : une proposition de PROPRIÉTÉ qu'il a faite attend la réponse
        d'un héritier (`card_transfer.relinquish`). Supprimer un élément partagé ne retire que SON
        accès : la branche du propriétaire de `scoped_visible_q` les écarte, jusqu'à ce qu'un
        héritier le reprenne — ou que personne ne le reprenne, et il lui revient. De même pendant
        qu'il en demande le RETRAIT POUR TOUS (marche M2, `share_removal`), arbitrage compris, ou
        l'EFFACEMENT RGPD (2026-12-24)."""
        from django.db.models import Q
        return cls.objects.filter(
            Q(level=cls.LEVEL_OWN, state=cls.STATE_OFFERED)
            | Q(level__in=(cls.LEVEL_REMOVE, cls.LEVEL_ERASE),
                state__in=(cls.STATE_OFFERED, cls.STATE_REQUESTED)),
            object_type=model._meta.label, granted_by=user, offered=True).values('object_id')


class ReleasedFile(models.Model):
    """Un fichier que plus aucune card n'appelle — GARDÉ, l'utilisateur prévenu (2026-09-30).

    Décision de Fabien : retirer une card ne supprime plus son fichier ; on le note ici, on
    l'annonce, on le signale s'il reste inutilisé, et la suppression reste un GESTE EXPLICITE
    (`common/services/released_files.py`, qui porte le pourquoi). La ligne n'est pas crue sur
    parole : chaque lecture revérifie qu'aucune card n'a repris le fichier.
    """
    path = models.CharField(max_length=1000, unique=True)          # relatif à MEDIA_ROOT
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, null=True, blank=True,
                             related_name='released_files')
    origin = models.CharField(max_length=200, blank=True, default='')  # la card qui l'a libéré
    released_at = models.DateTimeField(db_index=True)
    announced_at = models.DateTimeField(null=True, blank=True)     # annoncé à l'écran
    notified_at = models.DateTimeField(null=True, blank=True)      # notification « inutilisé »

    class Meta:
        ordering = ['-released_at']
        verbose_name = 'Fichier libéré'
        verbose_name_plural = 'Fichiers libérés'

    def __str__(self):
        return f'{self.path} (libéré le {self.released_at:%Y-%m-%d})'


class LightenedInput(models.Model):
    """Une ENTRÉE de card dont la copie n'est plus dans WAMA, mais dans le dossier connecté (2026-12-04) —
    ou qui n'y a jamais été copiée : POINTÉE, un lien enregistré à son adresse (`pointed`, 2026-12-21).

    La ligne existe TANT QUE c'est vrai : écrite juste avant d'effacer la copie, retirée quand une relance
    ou un transfert la ramène (`common/services/light_inputs.py`, qui porte le pourquoi et les conditions).
    Un état, donc une table, comme `ReleasedFile` — pas une ligne du journal des faits."""
    path = models.CharField(max_length=1000, unique=True)          # l'adresse de la copie, relative à MEDIA_ROOT
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, related_name='lightened_inputs')
    ref = models.CharField(max_length=1000)                        # `mounts/<id>/…`, le fichier de l'utilisateur
    folder = models.CharField(max_length=1000)                     # l'adresse du dossier : il peut être reconnecté
    size = models.BigIntegerField()
    sha256 = models.CharField(max_length=64)
    written_at = models.BigIntegerField()                          # la date du fichier source, en secondes
    lightened_at = models.DateTimeField(auto_now_add=True)
    # 2026-12-21 : l'entrée n'a JAMAIS été copiée — à son adresse, un lien que WAMA a posé vers le fichier
    # du dossier connecté (`light_inputs.point`). Il suit la vie du fichier : ni empreinte ni date gardées
    # pour juger d'un changement. Défaut en BASE : le code en service, qui ne connaît pas la colonne, écrit.
    pointed = models.BooleanField(default=False, db_default=False)

    class Meta:
        ordering = ['-lightened_at']
        verbose_name = 'Entrée gardée dans un dossier connecté'
        verbose_name_plural = 'Entrées gardées dans un dossier connecté'

    def __str__(self):
        return f'{self.path} (dans {self.ref})'


class PromptScoped(models.Model):
    """
    Modèle portant un prompt utilisateur TRAITÉ par la PromptPipeline (enrichissement).

    Convention commune (cf. `common/utils/app_metadata.py`, WAMA_LLM.md) :
    - `prompt` (déclaré par l'app) reste **ce que l'utilisateur a tapé** — jamais écrasé ;
    - `prompt_processed` = ce qui part réellement au modèle (vide → on envoie `prompt`) ;
    - `prompt_trace` = ce que la pipeline a fait, pour pouvoir le montrer et l'annuler ;
    - `prompt_keywords` = les mots-clés cliqués, conservés comme DONNÉE (glossaire verbatim).

    Hériter de ce mixin suffit : l'enrichissement à l'ingestion, le champ à deux états et le
    retour au prompt d'origine viennent avec, sans une ligne de code par app.
    """

    prompt_processed = models.TextField(
        blank=True, default="",
        help_text="Prompt traité effectivement envoyé au modèle (vide = utiliser `prompt`)")
    prompt_trace = models.JSONField(
        default=dict, blank=True,
        help_text="Trace PromptPipeline par champ : {enriched, source, language, keywords}")
    prompt_keywords = models.JSONField(default=list, blank=True)

    class Meta:
        abstract = True


class ScopedQuerySet(models.QuerySet):
    """QuerySet des modèles `ScopedVisibility` : expose `visible_to(user)`."""

    def visible_to(self, user, owner_field=None):
        """Objets que `user` a le droit de VOIR : les siens + publics + unité + projet + ceux
        qu'on lui a partagés en personne (`ObjectGrant`). Le propriétaire se lit au modèle
        (`owner_field_of`) quand l'appelant ne le nomme pas."""
        return self.filter(scoped_visible_q(user, owner_field=owner_field or owner_field_of(self.model),
                                            model=self.model))

    def catalogue_visible_to(self, user, owner_field='owner'):
        """Éléments d'un CATALOGUE que `user` voit : système, publics, les siens, sa portée ;
        tout pour l'administrateur (`catalogue_visible_q`)."""
        return self.filter(catalogue_visible_q(user, owner_field=owner_field, model=self.model))

    def owned_by(self, user, owner_field=None):
        """Objets que `user` a le droit de MODIFIER — aujourd'hui : les siens, point.

        Le partage est en LECTURE SEULE par construction : les vues mutantes (start, delete,
        enregistrement des paramètres) passent par ici, les vues de liste par `visible_to`.
        L'écriture sur objet partagé viendra avec `ObjectGrant` (PROFILES_PERMISSIONS §7.3) ;
        d'ici là, aucune vue ne peut accorder l'écriture par inadvertance. Ce dont il se DESSAISIT
        n'en est plus (`ObjectGrant.relinquished_ids`, 2026-12-23).
        """
        return (self.filter(**{owner_field or owner_field_of(self.model): user})
                .exclude(pk__in=ObjectGrant.relinquished_ids(user, self.model)))


class ScopedManager(models.Manager.from_queryset(ScopedQuerySet)):
    """
    Manager par défaut des modèles partageables.

    Pourquoi un manager et pas un helper : les droits par objet **fuient dans toutes les
    requêtes** — il suffit d'une vue qui oublie le filtre pour tout ouvrir. En faisant de
    `Model.objects.visible_to(user)` le chemin nommé, l'oubli devient visible à la relecture et
    **mesurable** par la grille de conformité (PROFILES_PERMISSIONS §7.4).
    """


class UserFunction(ScopedVisibility):
    """Fonction de traitement CRÉÉE PAR UN UTILISATEUR (WAMA Data), stockée en BDD, avec
    confidentialité par scope (privée / partagée à une unité / publique). Distincte des
    fonctions du CODE (FUNCTION_CATALOG), qui n'ont pas d'auteur et suivent l'app qui les porte
    (`function_catalog.spec_app`). Décrite par ses capacités E/S comme un FunctionSpec →
    fusionnée au catalogue par le filtre des catalogues (`catalogue_visible_to`, `ROADMAP §29`
    étape 4 : l'administrateur voit tout, décision c)."""
    key = models.CharField(max_length=128, unique=True, db_index=True)
    name = models.CharField(max_length=192)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=32, default='transform')
    owner = models.ForeignKey('auth.User', on_delete=models.CASCADE, related_name='wama_functions')
    tags = models.JSONField(default=list, blank=True)
    projects = models.JSONField(default=list, blank=True)
    inputs = models.JSONField(default=list, blank=True)     # [PortSpec dict]
    outputs = models.JSONField(default=list, blank=True)    # [PortSpec dict]
    params = models.JSONField(default=list, blank=True)     # [ParamSpec dict]
    impl = models.TextField(blank=True)                     # référence/code (à venir)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ScopedManager()

    class Meta:
        ordering = ['name']
        verbose_name = 'Fonction utilisateur'

    def __str__(self):
        return f'{self.name} ({self.owner_id})'

    def to_dict(self):
        """Même forme qu'un FunctionSpec.to_dict() pour fusion dans le catalogue."""
        return {
            'key': self.key, 'name': self.name, 'description': self.description,
            'category': self.category, 'binding': 'user', 'app': '', 'impl': self.impl,
            'tags': self.tags or [], 'projects': self.projects or [],
            'visibility': self.visibility,
            'owner': self.owner.get_username() if self.owner_id else '',
            # La cible de la portée (« LESCOT », « Projet X », « Public ») par le partage commun —
            # l'unité seule était dite, un projet tu (écart 8 de `WAMA_COLLABORATION §4.8`).
            'scope': _shared_scope_label(self) or None,
            'inputs': self.inputs or [], 'outputs': self.outputs or [],
            'params': self.params or [], 'cost': {},
        }


def _shared_scope_label(element) -> str:
    from wama.common.services.sharing import scope_label
    return scope_label(element)


class UserTheme(ScopedVisibility):
    """Un thème tiré d'une CHARTE graphique (PDF) — pour un labo, une équipe, un établissement
    (`ROADMAP §28` étape 7, voie 2, 2026-10-20). Ses GRAINES seules sont gardées (base, accent,
    police nommée) : le bloc se génère comme celui d'un thème personnalisé (`theme_generator`),
    jamais des tokens écrits à la main.

    Provenance (`ROADMAP §29`) : il naît PRIVÉ à son auteur, se partage par une portée
    (`services/sharing.partager`) ; un administrateur seul le rend SYSTÈME — `owner` vide,
    l'auteur gardé dans `source` pour l'attribution."""
    BASES = [('light', 'Clair'), ('dark', 'Sombre')]
    name = models.CharField(max_length=96)
    base = models.CharField(max_length=8, choices=BASES, default='light')
    accent = models.CharField(max_length=7)
    #: Police de la charte, NOMMÉE : elle ne s'affiche que sur un poste qui l'a (jamais servie).
    font = models.CharField(max_length=64, blank=True)
    owner = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.CASCADE,
                              related_name='wama_themes')
    #: Ce que la lecture de la charte a trouvé (couleurs, rôles, lecteur) et qui l'a fait naître
    #: ou promu — la trace, jamais relue pour générer.
    source = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ScopedManager()

    class Meta:
        ordering = ['name']
        verbose_name = 'Thème de charte'

    def __str__(self):
        return f'{self.name} ({self.owner_id or "système"})'


class PageLayout(ScopedVisibility):
    """L'AGENCEMENT d'une page (`WAMA_VOLETS §3-ter`, décidé le 2026-12-06 par Fabien : le niveau
    PAGE, tout compte propose, un administrateur valide ; le nom le même jour, après le concile —
    `PageInterface` jusque-là) : une disposition de briques — places, tailles, épinglages, piles,
    briques retirées et ajoutées, la forme de `surfaces.clean_layout` — qui peut devenir la
    disposition PAR DÉFAUT de la page pour tous.

    Provenance (`ROADMAP §29`) : comme le thème d'une charte, il naît PRIVÉ à son auteur, tiré de
    la disposition qu'il a donnée à la page quand il la partage ou la propose
    (`page_layouts._publish`) ; sa promotion passe par la route commune
    (`access_requests.request_promotion`, un administrateur valide) et le rend SYSTÈME — `owner`
    vide, l'auteur gardé dans `source`. Le plus récemment validé d'une page est son défaut
    (`volet.default_layout`) ; une page qu'un compte a disposée n'est jamais écrasée."""
    #: La page : la clé de son volet (`volet.page_key_of`) ou d'une surface (`<app>.<clé>`).
    page = models.CharField(max_length=96, db_index=True)
    #: Le nom dit dans une demande et une notification (« Agencement de … »).
    name = models.CharField(max_length=160)
    layout = models.JSONField(default=dict)
    owner = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.CASCADE,
                              related_name='wama_page_layouts')
    #: Qui l'a proposée et validée (`ownership.promote_owned_row`) — la trace, jamais relue.
    source = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ScopedManager()

    class Meta:
        ordering = ['page', '-updated_at']
        verbose_name = "Agencement d'une page"

    def __str__(self):
        return f'{self.name} ({self.owner_id or "système"})'


class PublishedApp(ScopedVisibility):
    """Une app PUBLIÉE (`services/published_apps`, 2026-12-30) : sa page seule, à l'adresse `/app/<slug>/`, l'agencement
    et le thème qu'elle avait à la publication FIGÉS pour ses utilisateurs. Privée à sa naissance ; la partager ouvre
    l'app, comme un partage en lecture. Rien n'y est recopié de l'app elle-même."""
    #: L'app du catalogue, ou du bac à sable (`APP_CATALOG`, `sandbox`).
    app = models.CharField(max_length=64, db_index=True)
    slug = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=96)
    #: `{clé de page: disposition}` (`surfaces.clean_layout`), les cards sous `card_layout.CARD_PAGE`.
    layouts = models.JSONField(default=dict, blank=True)
    #: Le thème résolu (`themes.frozen_theme`) : retirer la charte dont il vient ne le change pas.
    theme = models.JSONField(default=dict, blank=True)
    owner = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.CASCADE,
                              related_name='wama_published_apps')
    source = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ScopedManager()

    class Meta:
        ordering = ['name', 'pk']
        verbose_name = 'Application publiée'
        verbose_name_plural = 'Applications publiées'

    def __str__(self):
        return self.name


class Binder(ScopedVisibility):
    """Un CLASSEUR (`WAMA_COLLABORATION §4.9`, décisions de Fabien des 2026-12-21 et 2026-12-24) : il
    RANGE et ne traite rien, là où un lot traite et ne range rien. Ce qu'il contient reste où il vit :
    seule l'appartenance s'écrit (`BinderEntry`), un même élément peut être dans plusieurs classeurs,
    et supprimer un classeur ne supprime jamais son contenu.

    Un classeur rangé dans un autre passe par la MÊME table d'appartenance (famille `binders`) : aucun
    lien du modèle vers lui-même (`tests_marks.DatabaseDoesNotDriftTest`). Objet de TRAVAIL (`user`),
    privé à sa naissance ; le partager partage ce qu'il contient (`services/binder_sharing`)."""
    #: Les teintes de la pastille — des jetons du thème (`wama-binders.css`), jamais une couleur écrite.
    TONES = [('blue', 'Bleu'), ('orchid', 'Orchidée'), ('amber', 'Ambre'), ('green', 'Vert'),
             ('coral', 'Corail'), ('grey', 'Gris')]
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, related_name='binders')
    name = models.CharField(max_length=120)
    tone = models.CharField(max_length=16, choices=TONES, default='blue')
    #: Le TYPE (`services/binder_kinds`, étape 2) : il change la FICHE, jamais ce qui se classe. `subject`
    #: est la clé du manifeste qu'il désigne (le code d'un projet, la clé d'un jeu), vide pour un libre.
    kind = models.CharField(max_length=16, default='free', db_default='free')
    subject = models.CharField(max_length=128, blank=True, default='', db_default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ScopedManager()

    class Meta:
        ordering = ['name', 'pk']
        verbose_name = 'Classeur'

    def __str__(self):
        return self.name


class BinderEntry(models.Model):
    """L'APPARTENANCE d'un élément à un classeur — un lien, jamais un stockage ni un droit : classer
    une card reçue n'accorde rien à personne, et aucune décision d'accès ne lit cette table — un
    classeur PARTAGÉ donne ses droits en lignes `ObjectGrant` (`services/binder_sharing`).

    `element_id` est une clé en TEXTE, comme `ElementPreference` : une card a un numéro ou un UUID, une
    fonction système n'a pas de ligne. Un élément disparu laisse un lien que plus rien ne montre
    (`services/binders.resolve` ne rend que ce que le compte voit)."""
    NATURE_ELEMENT, NATURE_BATCH = 'element', 'lot'      # le vocabulaire des adresses de partage
    NATURES = [(NATURE_ELEMENT, 'Élément'), (NATURE_BATCH, 'Lot')]
    binder = models.ForeignKey(Binder, on_delete=models.CASCADE, related_name='entries')
    #: La surface d'une file (`composer`, `enhancer.audio`) ou la clé d'un registre (`functions`).
    family = models.CharField(max_length=64)
    nature = models.CharField(max_length=8, choices=NATURES, default=NATURE_ELEMENT)
    element_id = models.CharField(max_length=128)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['family', '-added_at']
        unique_together = [('binder', 'family', 'nature', 'element_id')]
        indexes = [models.Index(fields=['family', 'nature', 'element_id'], name='binder_entry_element')]
        verbose_name = "Appartenance à un classeur"
        verbose_name_plural = "Appartenances à un classeur"

    def __str__(self):
        return f'{self.binder_id} · {self.family}:{self.nature}:{self.element_id}'


class PromptSkill(ScopedVisibility):
    """Un SKILL de prompt qui a un AUTEUR (`ROADMAP §29`, décision de Fabien du 2026-10-20 :
    « tout ce qui entre dans WAMA suit la logique de l'organisation, des rôles, des droits et du
    partage »). Les skills SYSTÈME restent les fichiers du dépôt (`common/prompt_skills/*.md`).

    Même contrat que le fichier (`prompt_skills/README.md`) : le texte EST le system prompt, et
    le NOM suit la même grammaire (`<app>-<domaine>`, `<app>`, `default-<kind>`). Il naît PRIVÉ ;
    pour son auteur, `prompt_skills.resolve_skill(…, user=)` le préfère au skill système du même
    nom. Il se partage par une portée (`services/sharing.partager`) : un compte qui le voit peut
    le COPIER dans les siens, il ne s'impose à personne. Un administrateur seul le rend SYSTÈME
    (`ownership.promote_owned_row` : `owner` vide, l'auteur gardé dans `source`)."""
    name = models.CharField(max_length=64, db_index=True)
    text = models.TextField()
    owner = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.CASCADE,
                              related_name='wama_prompt_skills')
    #: Qui l'a écrit, copié de qui, promu par qui — la trace, jamais relue pour résoudre.
    source = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ScopedManager()

    class Meta:
        ordering = ['name']
        verbose_name = 'Skill de prompt'
        constraints = [
            models.UniqueConstraint(fields=['owner', 'name'], name='prompt_skill_one_per_owner'),
            models.UniqueConstraint(fields=['name'], condition=models.Q(owner__isnull=True),
                                    name='prompt_skill_one_system'),
        ]

    def __str__(self):
        return f'{self.name} ({self.owner_id or "système"})'


class Pronunciation(ScopedVisibility):
    """Comment la VOIX dit un terme — une entrée du lexique de prononciation qui a un AUTEUR
    (registre `pronunciations`, `ROADMAP §29`, 2026-10-27 ; Fabien : « Ok pour ta recommandation »).
    Le lexique SYSTÈME reste le fichier du dépôt (`common/tts/pronunciations.json`).

    Deux formes, au moins une : une ORTHOGRAPHE à dire (`spelling`, « guite ») — tout moteur la
    lit, Kokoro la phonémise —, ou des PHONÈMES (`phonemes`, `ɡˈit`) — seul un moteur qui reçoit
    des phonèmes (Kokoro) s'en sert. Le texte AFFICHÉ n'est jamais touché. Même route que le skill :
    il naît PRIVÉ, se partage par une portée et se COPIE (il ne s'impose à personne), un
    administrateur seul le rend système (`services/user_pronunciations`)."""
    term = models.CharField(max_length=80)
    #: Langue de la VOIX (code WAMA, `fr`) : git ne se dit pas pareil d'une voix à l'autre.
    language = models.CharField(max_length=8, default='fr', db_index=True)
    spelling = models.CharField(max_length=120, blank=True, default='')
    phonemes = models.CharField(max_length=200, blank=True, default='')
    owner = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.CASCADE,
                              related_name='wama_pronunciations')
    #: Qui l'a écrit, copié de qui, promu par qui — la trace, jamais relue pour dire.
    source = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ScopedManager()

    class Meta:
        ordering = ['language', 'term']
        verbose_name = 'Prononciation'
        constraints = [
            models.UniqueConstraint(Lower('term'), models.F('language'), models.F('owner'),
                                    name='pronunciation_one_per_owner'),
            models.UniqueConstraint(Lower('term'), models.F('language'),
                                    condition=models.Q(owner__isnull=True),
                                    name='pronunciation_one_system'),
        ]

    def __str__(self):
        # Le libellé de la ligne dans « Mes partages » (`sharing._catalogue_shares`).
        return f'{self.term} ({self.language})'

    def as_entry(self) -> dict:
        """L'entrée telle que la lit la voix (`tts_text.lexicon`) : seules les formes posées."""
        return {k: v for k, v in (('spelling', self.spelling), ('phonemes', self.phonemes)) if v}


class Manifest(TracedRow):
    """Store des MANIFESTES (union discriminée par `manifest_kind`) — cf. WAMA_MANIFEST_SPEC.md.

    Source AUTORITAIRE re-synchronisable. L'enveloppe (identité/monde/confidentialité) est en colonnes ;
    le `body` spécifique au kind est un JSON. `scope_project`/`scope_org_unit` sont des CODES (str), pas
    des FK : un manifeste peut référencer un projet/une unité pas encore créés (portabilité). SANDBOX =
    `visibility='private'` ; `promote()` publie au commun. Idempotent sur (manifest_kind, key).

    Deux axes distincts depuis le 2026-10-18 (`ROADMAP §29`, étape 2) :
      - À QUI C'EST : `owner` vide = SYSTÈME (`manifests/ownership.py`), sinon l'élément est à son
        auteur, quelle que soit sa portée ;
      - LA PROMOTION DEMANDÉE : `promotion_requested_at`. Privé est une PORTÉE, pas une demande :
        avant cette date, tout manifeste privé était listé comme une proposition à valider, et le
        modèle privé d'un utilisateur serait tombé dans la file de l'admin.
    Lire les manifestes d'un compte passe par `Manifest.objects.visible_to(user, owner_field='owner')`
    — le filtre commun, qui lit les portées en codes (`scoped_visible_q`)."""

    manifest_kind = models.CharField(max_length=32, db_index=True)   # app|function|dataset|model|pipeline|project
    key = models.CharField(max_length=128, db_index=True)            # unique DANS le kind
    schema_version = models.CharField(max_length=16, default='1.0')

    name = models.CharField(max_length=200)                          # anglais canonique
    description = models.TextField(blank=True, default='')           # anglais canonique
    world = models.CharField(max_length=16, default='transverse')    # media|data|lab|transverse

    owner = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.SET_NULL,
                              related_name='wama_manifests')
    visibility = models.CharField(max_length=12, default='private')  # private(=sandbox)|project|unit|public
    scope_project = models.CharField(max_length=64, blank=True, default='')   # code Project
    scope_org_unit = models.CharField(max_length=64, blank=True, default='')  # code OrgUnit

    projects = models.JSONField(default=list, blank=True)            # traçabilité qualité
    source = models.JSONField(default=dict, blank=True)              # {type, ref}
    body = models.JSONField(default=dict, blank=True)                # spécifique au kind
    #: Le `requires` de l'enveloppe (`[{kind, key}]`, SPEC §7.3), gardé tel que proposé
    #: (2026-11-13) : celui d'une app se RÉ-EXTRAIT de son code, celui d'une librairie vendorisée
    #: ne s'extrait de rien — sans cette colonne, il se perdait au dépôt de la proposition (SAM
    #: Audio). `db_default` : le code en service insère sans connaître la colonne.
    requires = models.JSONField(default=list, blank=True,
                                db_default=models.Value([], output_field=models.JSONField()))
    errors = models.JSONField(default=list, blank=True)             # dernières erreurs de validation
    #: La DEMANDE de promotion au système (rôle qui propose, auteur qui demande) ; vide = aucune.
    #: Nullable : le code en service avant sa relance insère sans cette colonne.
    promotion_requested_at = models.DateTimeField(null=True, blank=True, db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ScopedManager()

    class Meta:
        unique_together = (('manifest_kind', 'key'),)
        ordering = ('manifest_kind', 'key')
        indexes = [models.Index(fields=['manifest_kind', 'visibility'])]

    def __str__(self):
        return f"{self.manifest_kind}:{self.key} ({self.visibility})"

    @property
    def is_sandbox(self) -> bool:
        """Privé — une PORTÉE. Ne dit pas si une promotion est demandée (`is_pending`)."""
        return self.visibility == 'private'

    @property
    def is_pending(self) -> bool:
        """Une promotion au système est demandée et n'a pas encore été tranchée."""
        return self.promotion_requested_at is not None

    @property
    def is_system(self) -> bool:
        """Sans propriétaire : l'élément est au système (`manifests/ownership.py`)."""
        return self.owner_id is None

    @property
    def is_valid(self) -> bool:
        return not self.errors

    def as_manifest(self) -> dict:
        """Reconstruit le dict manifeste complet (enveloppe + body)."""
        # `requires` seulement s'il y en a un : un manifeste qui n'en porte pas reste tel qu'avant
        # la colonne (2026-11-13).
        requires = list(getattr(self, 'requires', None) or [])
        return {
            **({'requires': requires} if requires else {}),
            'manifest_kind': self.manifest_kind,
            'key': self.key,
            'schema_version': self.schema_version,
            'name': self.name,
            'description': self.description,
            'world': self.world,
            'owner': self.owner.get_username() if self.owner_id else None,
            'visibility': self.visibility,
            'scope_project': self.scope_project or None,
            'scope_org_unit': self.scope_org_unit or None,
            'projects': self.projects or [],
            'source': self.source or {},
            'body': self.body or {},
        }


class Library(models.Model):
    """
    Registre des librairies externes — **NÉ de la projection** du manifeste `library`.

    Pourquoi ici et pas ailleurs : ROADMAP §16.7 désigne `library` comme le kind PILOTE du
    manifeste-first, précisément parce qu'il n'a **aucun registre historique à réconcilier**
    (contrairement aux modèles, qui avaient `AIModel` bien avant les manifestes). Ce registre
    naît donc propre : sa seule source d'écriture déclarative est `write_back_library()`.

    Frontière (SPEC §7.1) : on stocke ce que la librairie EST — dépôt, licence, version, install,
    points d'entrée, contraintes. **JAMAIS l'usage qu'une app en fait** : ça, c'est le `requires`
    du manifeste d'app, et le dupliquer ici recréerait la divergence qu'on cherche à éliminer.
    """

    # ── Identité ────────────────────────────────────────────────────────────────
    #: Nom de distribution PyPI (= `key` du manifeste, p.ex. 'faster-whisper').
    key = models.CharField(max_length=128, unique=True, db_index=True)
    name = models.CharField(max_length=200)
    summary = models.TextField(blank=True, default='')

    # ── Facettes DÉCLARATIVES (miroir du body du manifeste, écrites par la projection) ──
    version = models.CharField(max_length=64, blank=True, default='')
    license = models.CharField(max_length=128, blank=True, default='')
    # Auteur/éditeur — pendant de `license`, et pour les mêmes raisons : une licence à
    # attribution (CC-BY, BSD, MIT…) est INAPPLICABLE sans le nom à citer. Le couple
    # licence+auteur existait déjà dans `media_library/providers/base.Asset` ; on en reprend
    # le vocabulaire au lieu d'en inventer un second (2026-08-12).
    author = models.CharField(max_length=200, blank=True, default='',
                              help_text="Auteur/éditeur déclaré en amont (métadonnée PyPI `Author`).")
    repository = models.CharField(max_length=300, blank=True, default='')
    # RÔLE dans WAMA (socle, moteur, app, brique — `builtin.library.LIBRARY_ROLES`) : une étiquette
    # de lecture DÉCLARÉE au manifeste (`identity.role`) et projetée ici ; '' = pas encore classée.
    role = models.CharField(max_length=16, blank=True, default='', db_index=True)
    # MONDE du code qui l'importe (`media | data | lab | transverse`), MESURÉ à l'extraction
    # (`library_index.measured_world`) et projeté ici depuis l'enveloppe du manifeste.
    world = models.CharField(max_length=16, blank=True, default='transverse', db_index=True)
    pip_spec = models.CharField(
        max_length=200, blank=True, default='',
        help_text="Spécificateur d'installation épinglé, p.ex. 'faster-whisper==1.2.1'")
    requires_python = models.CharField(max_length=64, blank=True, default='')
    entry_points = models.JSONField(default=dict, blank=True)
    dependencies = models.JSONField(default=list, blank=True)
    constraints = models.JSONField(
        default=dict, blank=True,
        help_text="Contraintes GPU/OS non extractibles mécaniquement (remplies par le rôle "
                  "wama-dev-ai « librarian », jamais inventées)")
    # Route VENDOR (ROADMAP D-a, 2026-09-30) : une librairie que pip ne sait pas installer
    # (dépôt sans `setup.py`, code lancé par chemin) se déclare par son dépôt GitHub ÉPINGLÉ À UN
    # COMMIT, plus un correctif local versionné sous `patches/`. Exclusif de `pip_spec` : une
    # librairie s'installe par pip OU se vendorise, jamais les deux.
    vendor = models.JSONField(
        default=dict, blank=True,
        help_text="{repo: 'owner/name', commit: <40 hex>, engine, patch?, ignore?} — "
                  "vide pour une librairie pip")
    # ORIGINE FIGÉE d'une librairie pip qui ne vient pas de PyPI par son nom (2026-12-08, accord de
    # Fabien sur la voie (a)) — projetée d'`install.origin`, même vocabulaire que les fichiers
    # déclarés d'un modèle : un dépôt GitHub à un commit, un fichier d'une version GitHub à son
    # empreinte, un index de paquets d'une source déclarée (`model_installer.library_origin_error`).
    # Vide = PyPI par nom, pin exact.
    origin = models.JSONField(default=dict, blank=True, db_default={})
    # MULTI-VENV (2026-12-06, décision de Fabien : « une ligne par librairie, la version relevée par
    # environnement ») : `{environnement: spécificateur épinglé}`, projeté d'`install.environments`.
    # Vide = la librairie vit dans l'environnement de RÉFÉRENCE, à `pip_spec` (tout le corpus d'avant).
    # Les environnements sont déclarés par `scripts/wama_services.sh` (`WAMA_ENVIRONMENTS`).
    environment_specs = models.JSONField(default=dict, blank=True, db_default={})

    # ── VERROU D'INSTALLATION (ROADMAP §16.7, transposé d'Hermes) ───────────────
    # Verrou n°2 d'Hermes : l'allowlist vit DANS l'arbre, et la config utilisateur ne peut pas
    # élargir le périmètre. Transposé ici : `is_allowed` est une décision HUMAINE explicite et
    # n'est **JAMAIS** écrit par `write_back_library()`. Sans cette exclusion, ingérer un manifeste
    # suffirait à s'auto-autoriser à installer — le verrou ne vaudrait plus rien.
    is_allowed = models.BooleanField(
        default=False, db_index=True,
        help_text="Autorisée à l'installation (allowlist). Décision humaine — jamais projetée "
                  "depuis un manifeste.")

    # ── État RUNTIME (mesuré, jamais projeté — un manifeste est portable, l'install ne l'est pas) ──
    # Les deux champs ci-dessous sont l'état de l'environnement de RÉFÉRENCE ; celui des autres
    # environnements vit dans `installed_versions` — une seule place par (librairie, environnement).
    is_installed = models.BooleanField(default=False, db_index=True)
    installed_version = models.CharField(max_length=64, blank=True, default='')
    #: `{environnement secondaire: version}` que la route y a constatée après son installation.
    installed_versions = models.JSONField(default=dict, blank=True, db_default={})
    #: Les ÉTATS de suivi, mesurés ou décidés — jamais projetés d'un manifeste (2026-12-08, accord de
    #: Fabien) : le pendant d'`AIModel.extra_info`. Clés, par environnement : la proposition au
    #: retrait d'une librairie que plus rien n'exige et le « Garder » d'un administrateur
    #: (`unused_libraries` : `unused`, `kept_installed`) ; la mise à jour relevée et la version
    #: ignorée (`library_updates` : `update`, `update_ignored`). Écrites relues sous verrou
    #: (`unused_libraries.update_info`).
    extra_info = models.JSONField(default=dict, blank=True, db_default={})

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Librairie"
        verbose_name_plural = "Librairies"
        ordering = ['key']

    def __str__(self):
        return f"{self.key} ({self.version or 'version inconnue'})"

    #: Champs que la projection a le droit d'écrire. Tout le reste (`is_allowed`, état runtime,
    #: timestamps) est HORS projection — cf. les deux blocs ci-dessus.
    PROJECTABLE_FIELDS = (
        'name', 'summary', 'version', 'license', 'author', 'repository',
        'pip_spec', 'requires_python', 'entry_points', 'dependencies', 'constraints',
        'vendor', 'environment_specs',
    )

    def targets(self) -> dict:
        """`{environnement: spécificateur}` où la librairie DOIT être installée : ses environnements
        déclarés, et celui de référence à `pip_spec`. Une librairie déclarée À PART vit encore dans la
        référence quand `pip_spec` n'est la version d'aucun environnement déclaré : `install.pip` ne
        peut alors parler que d'elle (2026-12-29 : transformers, diffusers et six autres, portés par les
        deux venvs, n'étaient plus suivis dans le principal). Une librairie qui ne vit QU'ailleurs y a
        la version de son `pip_spec`."""
        from wama.common.utils.service_supervision import reference_environment
        declared, reference = dict(self.environment_specs or {}), reference_environment()
        elsewhere = {spec.partition('==')[2] for spec in declared.values()}
        if (self.pip_spec and reference not in declared
                and self.pip_spec.partition('==')[2] not in elsewhere):
            return {reference: self.pip_spec, **declared}
        return declared

    def home_environment(self) -> str:
        """L'environnement où la librairie vit quand rien n'en nomme un autre — celui de référence
        si elle s'y déclare (ou ne déclare rien), sinon le premier qu'elle déclare. Lu par
        l'installation, le retrait et la page des librairies : le même geste vise le même venv,
        et une librairie qui ne vit qu'ailleurs s'y montre installée, comme en mono-venv."""
        from wama.common.utils.service_supervision import reference_environment
        targets, reference = self.targets(), reference_environment()
        return reference if reference in targets or not targets else next(iter(targets))

    def installed_in(self, environment: str) -> str:
        """La version que la route a relevée dans `environment` ('' si rien) — la référence dans
        `installed_version`, un environnement secondaire dans `installed_versions`."""
        from wama.common.utils.service_supervision import reference_environment
        if environment == reference_environment():
            return self.installed_version if self.is_installed else ''
        return str((self.installed_versions or {}).get(environment) or '')

    def record_installed(self, environment: str, version: str) -> None:
        """Relève (ou efface, `version=''`) ce que la route a constaté dans `environment`."""
        from wama.common.utils.service_supervision import reference_environment
        if environment == reference_environment():
            self.is_installed, self.installed_version = bool(version), version or ''
            self.save(update_fields=['is_installed', 'installed_version'])
            return
        versions = dict(self.installed_versions or {})
        if version:
            versions[environment] = version
        else:
            versions.pop(environment, None)
        self.installed_versions = versions
        self.save(update_fields=['installed_versions'])

    def to_dict(self):
        return {
            'key': self.key,
            'name': self.name,
            'summary': self.summary,
            'version': self.version,
            'license': self.license,
            'author': self.author,
            'repository': self.repository,
            'pip_spec': self.pip_spec,
            'requires_python': self.requires_python,
            'entry_points': self.entry_points or {},
            'dependencies': self.dependencies or [],
            'constraints': self.constraints or {},
            'vendor': self.vendor or {},
            'environment_specs': self.environment_specs or {},
            'is_allowed': self.is_allowed,
            'is_installed': self.is_installed,
            'installed_version': self.installed_version,
            'installed_versions': self.installed_versions or {},
        }


class RunOutcome(models.Model):
    """
    Journal des FAITS observés sur un résultat produit — préalable de toute auto-amélioration
    (ROADMAP §16.7). Append-only : chaque ligne est un événement, jamais un état mis à jour.

    POURQUOI CETTE BRIQUE. Les boucles visées (qualité des modèles, enrichissement de prompt,
    prospection) sont TOUTES bloquées sur l'absence de ce signal, et **aucun framework ne le
    récupérera rétroactivement** : ce qui n'est pas capté aujourd'hui est perdu. WAMA jette
    déjà des labels humains de grande valeur — corrections manuelles du Transcriber (paires
    ASR→vérité), entités démasquées/ajoutées de l'Anonymizer (FP/FN), générations de l'Imager
    gardées vs supprimées, prompts enrichis acceptés vs réécrits.

    ⚠ CAPTURE IMPLICITE, JAMAIS UN FORMULAIRE DE NOTATION. Règle posée en §16.7 et transposée
    d'un SI de labo réel : les chaînes qui vivent sont celles où le contributeur obtient quelque
    chose AU MOMENT où il agit ; celles qui reposent sur la bonne volonté (« notez ce résultat
    pour améliorer le système ») meurent, même bien conçues. On ne se nourrit donc QUE de gestes
    que l'utilisateur fait déjà : télécharger, corriger, relancer, supprimer.

    ⚠ ON ENREGISTRE UN FAIT, PAS UN JUGEMENT. Il n'y a volontairement **aucun champ score** ici.
    « Supprimé » ne veut pas dire « mauvais » — ce peut être un simple ménage ; « téléchargé » ne
    veut pas dire « parfait ». L'interprétation appartient à l'AGRÉGATION, qui a le nombre pour
    elle, et elle reste un signal RELATIF à escalader vers l'humain — jamais un gate absolu
    (garde-fous §16.5). Mélanger le fait et son interprétation ici rendrait le journal
    ininterprétable le jour où l'on changera d'avis sur la lecture.
    """

    #: Les signaux sont des GESTES, nommés par ce qui a été fait — pas par ce qu'on en conclut.
    SIGNAL_CHOICES = [
        ('produit',    'Résultat produit'),          # posé par le squelette de tâche
        ('echec',      'Échec de production'),
        ('telecharge', 'Résultat téléchargé'),       # l'utilisateur l'emporte
        ('corrige',    'Résultat corrigé à la main'),  # il ne convenait pas tel quel
        ('relance',    'Relancé sur le même item'),  # le précédent n'a pas suffi
        ('supprime',   'Résultat supprimé'),
        # Les réglages enregistrés par un COLLABORATEUR (2026-10-03, E4 de WAMA_COLLABORATION :
        # « le dernier enregistrement gagne, tracé au journal »).
        ('regle',      'Réglages modifiés'),
        # Les sorties copiées auprès du fichier d'entrée (2026-12-02, `output_placement`).
        ('depose',     'Sorties déposées dans un dossier connecté'),
    ]

    app = models.CharField(max_length=32, db_index=True)
    #: Cible : nom du modèle Django + clé primaire. Pas de FK générique — les items vivent dans
    #: 10 apps et une ContentType ne servirait qu'à joindre ce qu'on ne joint jamais.
    object_type = models.CharField(max_length=64)
    object_id = models.IntegerField(db_index=True)
    # Référence par chaîne (`settings.AUTH_USER_MODEL`) : ce module n'importe aucun modèle
    # d'auth, et l'importer ici créerait un cycle avec les apps qui en dépendent.
    user = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True,
                             related_name='run_outcomes')

    signal = models.CharField(max_length=16, choices=SIGNAL_CHOICES, db_index=True)

    #: Clés catalogue des modèles ayant produit le résultat. LISTE, parce qu'une exécution peut
    #: en mobiliser plusieurs (anonymizer : un détecteur de visages + un de plaques).
    #: ⚠ L'attribution devient alors ambiguë — un signal sur un résultat à 2 modèles ne dit pas
    #: LEQUEL a démérité. L'agrégation doit donc pondérer, ou ne retenir que les exécutions à
    #: modèle unique. Écrit ici pour que le choix reste possible plus tard, pas pour le trancher.
    model_keys = models.JSONField(default=list, blank=True)

    #: Ce que le fait porte de mesurable : ampleur d'une correction, format téléchargé, réglages
    #: modifiés à la relance… Jamais une note.
    detail = models.JSONField(default=dict, blank=True)

    occurred_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Signal d'exécution"
        verbose_name_plural = "Signaux d'exécution"
        ordering = ['-occurred_at']
        indexes = [
            models.Index(fields=['app', 'signal']),
            models.Index(fields=['object_type', 'object_id']),
            models.Index(fields=['occurred_at']),
        ]

    def __str__(self):
        return f"{self.app}:{self.object_type}#{self.object_id} → {self.signal}"


class ItemRevision(models.Model):
    """
    Une RÉVISION d'un élément : la trace de l'état que lui a donné un résultat produit — marche 8a
    de `WAMA_COLLABORATION.md §7.1`.

    LE TROU. Dans un assistant conversationnel, on demande un document puis des modifications,
    et le document porte des numéros de version. Dans WAMA, le seul geste était ⧉, une copie
    SANS lien : chaque itération ajoutait une card à la file. Une révision garde l'historique
    DANS la card — la file n'en voit rien.

    ⚠ CE N'EST PAS UN SECOND JOURNAL. Le journal des faits existe : `RunOutcome` (ci-dessus),
    dont la ligne `produit` est posée par le squelette de tâche à chaque résultat. Une révision
    s'y RATTACHE (`outcome`) et n'ajoute que ce qu'un fait ne porte pas — l'instantané des
    réglages, les sorties et leur empreinte, l'instruction, la publication. Deux journaux
    auraient été le doublon que `WAMA_COLLABORATION §7.1` écarte.

    ⚠ LA TRACE EST AUTOMATIQUE, GARDER LE CONTENU EST UN CHOIX (règle ferme de Fabien, 2026-12-03).
    Chaque résultat produit laisse une révision (même capture implicite que `RunOutcome`), sans
    contenu. Elle devient une VERSION quand l'utilisateur la GARDE (`revisions.keep_version`) ; une version
    se PUBLIE ensuite (`published_at`) pour un hébergement. Une correction enregistrée dans une page
    d'édition garde son contenu dans l'historique de CETTE page, sans être une version de la card.

    Adressage : la convention de `RunOutcome` (`app` + nom du modèle + pk), sans FK générique,
    pour la même raison écrite là-bas. Le numéro est propre à chaque élément et ne se réutilise
    jamais — une révision n'est ni renumérotée ni effacée tant que vit sa card ; celle-ci supprimée,
    elle l'emporte (`revisions.forget`, 2026-12-02).
    """

    ORIGIN_PROCESS = 'process'
    ORIGIN_MANUAL = 'manual'
    ORIGIN_SUPPLIED = 'supplied'
    ORIGIN_RESTORED = 'restored'
    #: D'où vient l'état — un FAIT, pas un auteur présumé : un traitement (modèle d'IA ou outil,
    #: `model_keys` le dit), une correction à la main (plus écrite depuis le 2026-12-13 : un
    #: enregistrement de page est un geste de `card_history` ; les anciennes sont portées en lignes
    #: « état enregistré » par `common/0068`), ou le fichier que l'utilisateur a fourni
    #: (2026-11-10 : la partition importée, gardée avant sa première correction), ou une version
    #: remise en résultat présent (2026-12-04, `revisions.restore_version`).
    ORIGIN_CHOICES = [
        (ORIGIN_PROCESS, 'Produit par un traitement'),
        (ORIGIN_MANUAL, 'Corrigé à la main'),
        (ORIGIN_SUPPLIED, 'Fichier fourni'),
        (ORIGIN_RESTORED, 'Version reprise'),
    ]

    app = models.CharField(max_length=32, db_index=True)
    object_type = models.CharField(max_length=64)
    object_id = models.IntegerField(db_index=True)
    number = models.PositiveIntegerField()

    origin = models.CharField(max_length=8, choices=ORIGIN_CHOICES, default=ORIGIN_PROCESS)
    user = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True,
                             related_name='item_revisions')
    #: Le fait `produit` qui a donné cet état — le lien vers le journal, jamais une copie de lui.
    outcome = models.ForeignKey('common.RunOutcome', on_delete=models.SET_NULL, null=True,
                                blank=True, related_name='revisions')
    model_keys = models.JSONField(default=list, blank=True)
    #: Ce qui a été demandé pour obtenir cet état (prompt de modification, note) — vide si rien.
    instruction = models.TextField(blank=True, default='')
    #: Réglages de l'élément À CET INSTANT, dérivés de son schéma de paramètres. `None` garde
    #: son sens « non réglé » (le converter distingue « absent » de « posé »).
    settings = models.JSONField(default=dict, blank=True)
    #: `[{field, path, sha256}]` — les fichiers que l'élément désignait. ⚠ Une référence, pas une
    #: copie : tant qu'une relance réécrit au même chemin, seul `sha256` permet de dire que le
    #: fichier a changé depuis (`sha256` vide = non calculé, trop gros ou absent).
    outputs = models.JSONField(default=list, blank=True)
    #: La MESURE de ce passage contre la référence d'alors (2026-12-04, `result_evaluation`) :
    #: `{métrique: {value, errors, reference_length, protocol, reference_sha256, model_key}}`.
    #: `ResultEvaluation` ne décrit que le résultat présent ; celle-ci survit à la relance et dit la
    #: dispersion d'un passage à l'autre. Nullable : les lignes d'avant n'en ont pas.
    measures = models.JSONField(null=True, blank=True)
    #: Les CONDITIONS du passage (`pass_conditions.conditions_of`) : machine, librairies, quantification.
    conditions = models.JSONField(null=True, blank=True)
    #: Ce que l'utilisateur a GARDÉ (`revisions.keep_version`) — non nul : cette révision est une VERSION.
    #: `{contents, fields, facts, runs, inputs, linked}` : les champs du résultat, ceux que ce geste a gardés,
    #: les faits de la card, les lignes de ses process, de ses entrées et de ses tables liées. Une correction
    #: de la page d'édition garde un contenu sans être une version.
    kept = models.JSONField(null=True, blank=True)

    published_at = models.DateTimeField(null=True, blank=True, db_index=True)
    published_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True,
                                     blank=True, related_name='published_revisions')
    publish_note = models.TextField(blank=True, default='')

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Révision d'élément"
        verbose_name_plural = "Révisions d'éléments"
        ordering = ['app', 'object_type', 'object_id', '-number']
        constraints = [
            models.UniqueConstraint(fields=['app', 'object_type', 'object_id', 'number'],
                                    name='item_revision_unique_number'),
        ]
        indexes = [models.Index(fields=['app', 'object_type', 'object_id'])]

    @property
    def is_published(self) -> bool:
        return self.published_at is not None

    def __str__(self):
        return f"{self.app}:{self.object_type}#{self.object_id} v{self.number}"


class ProcessRun(models.Model):
    """
    La LIGNE D'EXÉCUTION d'un process : « tel process, pour telle card, dans tel état » —
    `WAMA_APP_GENERATION_ROUTE.md §10.6` point 4.1, marche P3 (nom tranché par Fabien le
    2026-10-02, décision n°1).

    Généralise `AnalysisPass` du cam_analyzer (`wama_lab/cam_analyzer/models.py`), d'où viennent
    la photo des réglages surveillés et l'état `STALE`. Une card porte un pipeline de 0..N
    process ; chaque process exécuté a ICI sa ligne.

    ⚠ UN ÉTAT, PAS UN JOURNAL. `RunOutcome` (plus haut) est le journal des FAITS, append-only ;
    `ItemRevision` garde l'état que chaque résultat a donné à l'élément. Cette table n'ajoute ni
    l'un ni l'autre : elle a UNE ligne par (élément, nœud, clé d'instance), RÉÉCRITE à chaque
    lancement — ce qu'il faut pour dire « ce process est à jour, périmé, en échec » et pour ne
    relancer que lui.

    ⚠ L'ÉLÉMENT RESTE LA VÉRITÉ LUE PAR L'INTERFACE tant que ses colonnes `status` / `progress`
    existent (jusqu'à la marche P6) : cette ligne dit l'état d'UN process — sa dernière
    exécution —, l'état de la CARD se lit sur l'élément. Pour une card à plusieurs process, le
    moteur y écrit l'état AGRÉGÉ (`process_runs.aggregate`).

    Adressage : la convention de `RunOutcome` et d'`ItemRevision` — sans clé étrangère générique
    —, avec deux précisions : `app` est le LABEL Django du modèle de l'élément (`_meta.app_label`,
    que tout écrivain sait dériver de l'élément seul), et `object_id` est un TEXTE (une session
    du Lab a une clé UUID).
    """

    KIND_APP = 'app'
    KIND_FUNCTION = 'function'
    KIND_PIPELINE = 'pipeline'
    #: Nature du process référencé — les types de nœud exécutables du manifeste `pipeline`.
    KIND_CHOICES = [
        (KIND_APP, "Process d'app"),
        (KIND_FUNCTION, 'Fonction du catalogue'),
        (KIND_PIPELINE, 'Pipeline (sous-pipeline)'),
    ]

    app = models.CharField(max_length=32, db_index=True)
    object_type = models.CharField(max_length=64)
    object_id = models.CharField(max_length=64)

    #: Le nœud du pipeline de la card. Une app à UN process n'en a qu'un (`process_runs.MAIN_NODE`).
    node_id = models.CharField(max_length=64)
    process_kind = models.CharField(max_length=10, choices=KIND_CHOICES, default=KIND_APP)
    process_key = models.CharField(max_length=128)
    process_version = models.CharField(max_length=32, blank=True, default='')
    #: Clé d'INSTANCE (décision n°3) : distingue les exécutions d'un MÊME process pour une même
    #: card — le cam_analyzer lance la détection une fois par caméra. Vide quand le process ne
    #: tourne qu'une fois par card (toutes les apps Médias).
    instance_key = models.CharField(max_length=64, blank=True, default='')

    status = models.CharField(max_length=20, choices=PROCESS_STATUS_CHOICES, default=JOB_PENDING)
    #: PHOTO des réglages que le process SURVEILLE, prise au lancement : c'est sa comparaison aux
    #: réglages courants qui dit « périmé ». Un réglage non surveillé n'y figure pas, à dessein.
    settings_snapshot = models.JSONField(default=dict, blank=True)
    #: Clé de catalogue du modèle EMPLOYÉ par cette exécution — le modèle TIRÉ quand le réglage
    #: de l'élément est resté « auto ». Lisible pendant le traitement (l'ETA s'y réfère), et repris
    #: par un process aval relancé seul.
    model_key = models.CharField(max_length=255, blank=True, default='')

    #: Sortie du process (décision n°2 : persistée pour un process d'app) — un chemin relatif à
    #: MEDIA_ROOT, ou vide ; `output_summary` porte ce qui se lit sans ouvrir la sortie.
    output_ref = models.CharField(max_length=512, blank=True, default='')
    output_summary = models.JSONField(default=dict, blank=True)

    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    duration_s = models.FloatField(null=True, blank=True)
    error_message = models.TextField(blank=True, default='')
    task_id = models.CharField(max_length=255, blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Exécution de process"
        verbose_name_plural = "Exécutions de process"
        ordering = ['app', 'object_type', 'object_id', 'node_id', 'instance_key']
        constraints = [
            models.UniqueConstraint(
                fields=['app', 'object_type', 'object_id', 'node_id', 'instance_key'],
                name='process_run_unique_line'),
        ]
        indexes = [models.Index(fields=['app', 'object_type', 'object_id'])]

    def __str__(self):
        suffix = f"[{self.instance_key}]" if self.instance_key else ''
        return (f"{self.app}:{self.object_type}#{self.object_id} · {self.node_id}{suffix} "
                f"→ {self.status}")


class BatchSettings(models.Model):
    """Les réglages de RÉFÉRENCE d'un lot — ce que la card mère tient (`MODES_QUEUE_UX §5ter`,
    `ROUTE §10.6` 5.3 ; 2026-10-03). UNE ligne par lot, réécrite par chaque geste de la mère (sa
    ⚙, une promotion ↑) ; c'est elle que « ↓ réaligner » réapplique aux filles.

    Adressage : comme `ProcessRun` — `app` = label Django du modèle de LOT, `batch_id` en texte —
    une table commune plutôt qu'une colonne sur les dix modèles de lot. Service :
    `common/services/batch_settings.py`.
    """

    app = models.CharField(max_length=32, db_index=True)
    batch_type = models.CharField(max_length=64)
    batch_id = models.CharField(max_length=64)
    #: La charge utile promue — pour une app Médias ses réglages (noms du schéma → valeurs),
    #: pour le monde Data son protocole : deux cas du même objet, le PIPELINE de la card.
    settings = models.JSONField(default=dict, blank=True)
    #: La fille promue, s'il y en a une ('' pour la ⚙ de la mère) — qui a servi de référence.
    source_object_id = models.CharField(max_length=64, blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Réglages de lot'
        verbose_name_plural = 'Réglages de lot'
        constraints = [
            models.UniqueConstraint(fields=['app', 'batch_type', 'batch_id'],
                                    name='batch_settings_unique_lot'),
        ]

    def __str__(self):
        return f"{self.app}:{self.batch_type}#{self.batch_id} · {len(self.settings or {})} réglage(s)"


class BatchLabel(models.Model):
    """Le NOM qu'un utilisateur donne à un lot (2026-10-19, demande de Fabien) — il prime sur le
    titre que WAMA en dérive (entrée commune, origine, ce qui varie :
    `common/services/batch_identity.py`). UNE ligne par lot, supprimée quand le nom est effacé.

    Même adressage que `BatchSettings` (`app` = label Django du modèle de LOT, `batch_id` en
    texte) : une table commune plutôt qu'une colonne sur les dix modèles de lot. Table SŒUR et
    non colonne de `BatchSettings` : une ligne de celle-ci veut dire « le lot a une référence »
    (`references_for`, le bouton ↓) — un lot nommé n'en a pas pour autant.
    """

    app = models.CharField(max_length=32, db_index=True)
    batch_type = models.CharField(max_length=64)
    batch_id = models.CharField(max_length=64)
    label = models.CharField(max_length=120)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Nom de lot'
        verbose_name_plural = 'Noms de lot'
        constraints = [
            models.UniqueConstraint(fields=['app', 'batch_type', 'batch_id'],
                                    name='batch_label_unique_lot'),
        ]

    def __str__(self):
        return f"{self.app}:{self.batch_type}#{self.batch_id} · {self.label}"


class BatchActivity(models.Model):
    """Les cards qu'un LOT laisse de côté — ses membres DÉSACTIVÉS (2026-12-20, décision de Fabien :
    « un fonctionnement général et commun dans tout WAMA, pour toutes les cards, même imbriquées »).
    La règle de `card_activity` : ce qui CONTIENT une card dit si elle en fait partie — la card
    source pour ce qu'elle compose (son réglage déclaré), le lot pour ses membres (cette ligne).
    UNE ligne par lot qui a des membres désactivés, retirée quand il n'en a plus.

    Même adressage que `BatchSettings` et `BatchLabel` (`app` = label Django du modèle de LOT,
    `batch_id` en texte) : une table commune plutôt qu'une colonne sur les modèles de lot.
    """

    app = models.CharField(max_length=32, db_index=True)
    batch_type = models.CharField(max_length=64)
    batch_id = models.CharField(max_length=64)
    #: Les identifiants (texte) des cards du lot désactivées.
    inactive = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Cards désactivées d’un lot'
        verbose_name_plural = 'Cards désactivées des lots'
        constraints = [
            models.UniqueConstraint(fields=['app', 'batch_type', 'batch_id'],
                                    name='batch_activity_unique_lot'),
        ]

    def __str__(self):
        return f"{self.app}:{self.batch_type}#{self.batch_id} · {len(self.inactive or [])} désactivée(s)"


class PipelineExtension(models.Model):
    """Ce qu'une CARD AJOUTE à son pipeline déclaré — `WAMA_APP_GENERATION_ROUTE §10.6` 3.2bis,
    marche 2 (forme validée par Fabien le 2026-11-10). UNE ligne par card qui ajoute quelque chose ;
    aucune ligne = la card joue le pipeline de son app, tel que le code le déclare.

    Elle ne garde QUE l'ajout — les nœuds ajoutés, leurs réglages, leurs liens, au format du body du
    kind `pipeline` —, jamais le graphe entier : recomposé au pipeline déclaré DU MOMENT
    (`AppPipeline.extended`), il suit les évolutions de l'app (un process ajouté en code n'en rend
    aucune illisible). `source` dit d'où vient l'ajout (`{type, ref}` de l'enveloppe des manifestes,
    p. ex. un pipeline enregistré du Studio) : une PROVENANCE, jamais une désignation — un
    `StudioPipeline` reste l'objet de travail de son auteur.

    Adressage : celui de `ProcessRun` (`app` = label Django du modèle de l'élément, `object_id` en
    texte) — l'instance de pipeline reste l'élément (décision n°1). Service :
    `common/services/card_pipelines.py`.
    """

    app = models.CharField(max_length=32, db_index=True)
    object_type = models.CharField(max_length=64)
    object_id = models.CharField(max_length=64)
    #: L'AJOUT : `{nodes, links}` au format du body du kind `pipeline` (`graph_to_body`).
    body = models.JSONField(default=dict, blank=True)
    #: D'où vient l'ajout — `{type, ref}`, vide pour un ajout fait sur la card.
    source = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Pipeline étendu d’une card'
        verbose_name_plural = 'Pipelines étendus des cards'
        constraints = [
            models.UniqueConstraint(fields=['app', 'object_type', 'object_id'],
                                    name='pipeline_extension_unique_card'),
        ]

    def __str__(self):
        added = len((self.body or {}).get('nodes') or [])
        return f"{self.app}:{self.object_type}#{self.object_id} · {added} process ajouté(s)"


class SettingTrack(models.Model):
    """La PISTE d'un réglage d'une card : ses IMAGES CLÉS (`WAMA_APP_GENERATION_ROUTE §10.7.15` ①,
    2026-12-06). UNE ligne par (card, réglage) qui varie dans le temps ; aucune ligne : le réglage
    est sa valeur unique, celle du champ de la card — rien ne change pour l'existant.

    La valeur du champ reste celle d'AVANT la première image clé ; les images clés (`keys`, la forme
    gardée de `common/utils/setting_tracks.normalize_keys` : `[{time, value, shape, origin}]`, temps
    du média source) disent comment elle change ensuite. Seul un réglage que le schéma laisse varier
    (`Param.over_time`) ET qu'un process honore (`ProcessSpec.over_time`) en reçoit une.

    Adressage : celui de `ProcessRun` et de `PipelineExtension` (`process_runs.address`) — une table
    commune plutôt qu'une colonne par réglage et par app. Service : `common/services/setting_tracks.py`
    ; la ligne suit la DUPLICATION et part avec la card (balayage des orphelins compris).
    """

    app = models.CharField(max_length=32, db_index=True)
    object_type = models.CharField(max_length=64)
    object_id = models.CharField(max_length=64)
    #: Le nom du réglage dans le schéma de l'app.
    name = models.CharField(max_length=128)
    #: Les images clés, triées par temps — la courbe EFFECTIVE, celle que lisent le process, l'axe et
    #: les versions (la base de `history` rejouée par ses gestes).
    keys = models.JSONField(default=list, blank=True)
    #: Le MODE d'automation de la piste (2026-12-07, décision de Fabien : « Automation » et ses modes
    #: par piste, ceux de Pro Tools) : `off` = les images clés gardées mais IGNORÉES (le réglage
    #: reprend sa valeur de la card), `read` = la courbe est suivie, `touch` / `latch` / `write` =
    #: la passe s'écrit pendant la lecture (`utils/setting_tracks.AUTOMATION_MODES`). `db_default` :
    #: le code en service avant la relance insère sans cette colonne.
    mode = models.CharField(max_length=8, default='read', db_default='read', blank=True)
    #: L'HISTORIQUE des gestes (2026-12-07, Fabien : « une piste + son historique ») — `{base,
    #: done, undone}` : la piste d'avant le premier geste gardé (automatique ou posée), les gestes
    #: faits depuis, REJOUÉS dans l'ordre (le principe de la piste dérivée, `catalog/marks.py`), et
    #: ceux qu'on a défaits (rétablir). Vide (NULL) : la piste n'a pas d'historique — `keys` est sa base.
    history = models.JSONField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Piste d'un réglage"
        verbose_name_plural = 'Pistes des réglages'
        constraints = [
            models.UniqueConstraint(fields=['app', 'object_type', 'object_id', 'name'],
                                    name='setting_track_unique_setting'),
        ]
        indexes = [models.Index(fields=['app', 'object_type', 'object_id'],
                                name='setting_track_card')]

    def __str__(self):
        return (f"{self.app}:{self.object_type}#{self.object_id}.{self.name} · "
                f"{len(self.keys or [])} image(s) clé(s)")


class CardGesture(models.Model):
    """Un GESTE de l'HISTORIQUE d'une card (`WAMA_COLLABORATION §7.0bis`, décisions de Fabien du
    2026-12-08/09 : `card.version.historique`). UNE liste par card et par version, dans l'ordre du
    temps, quel que soit le lieu du geste (aperçu, page d'édition, Direct, assistant) ; chaque geste
    garde sa CIBLE (la piste ou le champ qu'il touche) et son LIEU.

    Défaire ne retire rien : le geste passe à `undone`, et rétablir le refait. Seul un geste NEUF sur
    la même cible efface ce qui y avait été défait. Défaire et rétablir se font sur toute la card (le
    dernier geste dans le temps) ou sur UNE cible (le dernier geste de cette cible : les cibles sont
    indépendantes, aucun geste fait après ne porte sur la même).

    L'état EFFECTIF de chaque cible reste là où ses lecteurs le lisent (la courbe d'une piste de
    réglage dans `SettingTrack.keys`, les gestes d'une piste d'un fichier dans la ligne d'emploi de
    son port) : il est la base de la cible, puis ses gestes `done` rejoués. Service :
    `common/services/card_history.py`.

    Adressage : celui de `ProcessRun` et de `SettingTrack` (`process_runs.address`).
    """

    DONE = 'done'
    UNDONE = 'undone'
    #: FIGÉ (Fabien, 2026-12-09) : au-delà de `card_history.LIMIT` gestes faits sur une cible, le plus
    #: ancien reste dans l'état de la card mais quitte ce qu'on peut défaire — l'historique glisse, il
    #: ne se bloque jamais. Une valeur de plus de la même colonne : aucune migration.
    FROZEN = 'frozen'

    app = models.CharField(max_length=32)
    object_type = models.CharField(max_length=64)
    object_id = models.CharField(max_length=64)
    #: La VERSION de la card que ce geste touche — 0 : la card telle qu'elle est (les versions
    #: gardées auront chacune la leur, `WAMA_COLLABORATION §7.0bis`, étape 4).
    version = models.PositiveIntegerField(default=0)
    #: Le rang du geste dans l'historique de la card (l'ordre où il a été fait).
    seq = models.PositiveIntegerField()
    #: Le rang de la DERNIÈRE action sur ce geste — fait, défait ou rétabli : défaire (toute la card)
    #: prend le geste fait au plus grand `acted`, rétablir le geste défait au plus grand `acted`.
    acted = models.PositiveIntegerField()
    #: La cible : `setting:<réglage>`, `<place>.<piste>` d'un fichier d'entrée…
    target = models.CharField(max_length=200)
    #: Le lieu du geste (`card_history.PLACES`).
    place = models.CharField(max_length=32, blank=True, default='')
    user = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.SET_NULL,
                             related_name='+')
    #: Quand le geste a été fait (le nom que lit le balayage des orphelins, `process_runs`).
    created_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=8, default=DONE)
    #: Le geste, tel que sa cible le rejoue.
    gesture = models.JSONField(default=dict)

    class Meta:
        verbose_name = "Geste de l'historique d'une card"
        verbose_name_plural = "Gestes de l'historique des cards"
        ordering = ['seq']
        indexes = [models.Index(fields=['app', 'object_type', 'object_id', 'version', 'seq'],
                                name='card_gesture_history')]

    def __str__(self):
        return (f"{self.app}:{self.object_type}#{self.object_id} v{self.version} #{self.seq} "
                f"{self.target} ({self.state})")


class ResultEvaluation(models.Model):
    """
    La MESURE d'un résultat contre sa référence — chaînon ⑥ de `WAMA_QUALITE.md §5`, et la matière
    première de l'indice interne des modèles (chaînon ⑧, `benchmark_meta` source `internal`).

    ⚠ CE N'EST PAS `RunOutcome`. Celui-ci journalise des GESTES et s'interdit toute note ; une
    évaluation EST un nombre, mais un nombre MESURÉ contre une vérité (le port `reference_result`),
    jamais une opinion. Les deux tables restent séparées pour que le journal des faits ne se
    remplisse pas de scores, et que la mesure ne se lise pas comme un geste.

    UNE LIGNE PAR (élément, métrique) : l'évaluation décrit le résultat COURANT de l'élément. Un
    élément relancé avec un autre modèle est remesuré, sa ligne change de `model_key` — l'agrégation
    par modèle lit donc toujours ce que chaque modèle a réellement produit.

    Ce que l'agrégation en indice exige, et qui est donc posé ici (règles de `benchmark_sync`,
    `WAMA_QUALITE §4.1`) : le MODÈLE mesuré, l'ÉCHELLE (métrique + version de protocole), son SENS,
    et l'IDENTITÉ de la référence — deux éléments ne se comparent que sur la même référence, c'est
    elle qui définit la population.
    """

    DIRECTION_CHOICES = [('lower', 'Plus bas est mieux'), ('higher', 'Plus haut est mieux')]

    app = models.CharField(max_length=32, db_index=True)
    #: Même convention que `RunOutcome` : nom du modèle Django + clé primaire, pas de FK générique.
    object_type = models.CharField(max_length=64)
    object_id = models.IntegerField(db_index=True)
    user = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True,
                             related_name='result_evaluations')

    #: Clé catalogue du modèle mesuré (`transcriber:whisper`), ou `external:<nom>` pour un résultat
    #: produit hors de WAMA (port `work_result`) : mesurable, jamais agrégé comme un modèle du parc.
    model_key = models.CharField(max_length=128, blank=True, default='', db_index=True)

    metric = models.CharField(max_length=32)                 # 'wer', 'cer'…
    #: Taux mesuré ; NULL = indéfini (référence vide) — jamais un zéro inventé.
    value = models.FloatField(null=True, blank=True)
    direction = models.CharField(max_length=8, choices=DIRECTION_CHOICES, default='lower')
    #: Version du protocole de mesure : la changer change l'échelle, les anciennes valeurs ne se
    #: comparent plus (leçon `rubric_version`, `WAMA_QUALITE §4.1`).
    protocol = models.CharField(max_length=32)

    reference_sha256 = models.CharField(max_length=64, db_index=True)
    reference_name = models.CharField(max_length=255, blank=True, default='')

    #: Les comptes qui fondent le taux (substitutions, suppressions, insertions, longueurs) et ce
    #: que la lecture de la référence a écarté — jamais une interprétation.
    detail = models.JSONField(default=dict, blank=True)

    measured_at = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        verbose_name = "Évaluation de résultat"
        verbose_name_plural = "Évaluations de résultats"
        ordering = ['-measured_at']
        constraints = [
            models.UniqueConstraint(fields=['app', 'object_type', 'object_id', 'metric'],
                                    name='result_evaluation_one_per_item_metric'),
        ]
        indexes = [
            models.Index(fields=['model_key', 'metric', 'protocol']),
            models.Index(fields=['reference_sha256', 'metric']),
        ]

    def __str__(self):
        return (f"{self.app}:{self.object_type}#{self.object_id} {self.metric}="
                f"{self.value} ({self.model_key or '?'})")


class TextProposal(models.Model):
    """
    Une PROPOSITION de modification d'un texte : un passage, ce qui le remplacerait, pourquoi — la
    brique `common/services/text_proposals.py` (2026-12-04) les fabrique, les retrouve et les écrit.

    Une ligne par proposition, pour que chacune s'accepte ou s'écarte seule. Elle ne contient pas le
    texte : il reste à la card (sa version corrigée), et l'accepter est un geste d'édition. L'état dit
    ce que l'utilisateur en a fait — un FAIT, constaté à l'enregistrement.

    Adressage : celui de `ProcessRun` (label Django du modèle, son nom, sa clé).
    """

    OPEN, ACCEPTED, REJECTED = 'open', 'accepted', 'rejected'
    STATE_CHOICES = [(OPEN, 'À décider'), (ACCEPTED, 'Acceptée'), (REJECTED, 'Écartée')]
    SEVERITY_CHOICES = [('warn', 'À vérifier'), ('error', 'À corriger')]

    app = models.CharField(max_length=32)
    object_type = models.CharField(max_length=64)
    object_id = models.IntegerField()
    #: Qui propose (`text_proposals.SOURCES`).
    source = models.CharField(max_length=32)
    model_key = models.CharField(max_length=128, blank=True, default='')

    #: Où était le passage : la place du caractère dans un texte, le début du segment (secondes) sinon.
    at = models.FloatField(default=0)
    passage = models.TextField()
    #: Vide : la proposition ne fait que SIGNALER le passage.
    replacement = models.TextField(blank=True, default='')
    reason = models.TextField(blank=True, default='')
    severity = models.CharField(max_length=8, choices=SEVERITY_CHOICES, default='warn')

    state = models.CharField(max_length=8, choices=STATE_CHOICES, default=OPEN)
    decided_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Proposition sur un texte"
        verbose_name_plural = "Propositions sur un texte"
        ordering = ['app', 'object_type', 'object_id', 'at', 'pk']
        indexes = [models.Index(fields=['app', 'object_type', 'object_id'])]

    def __str__(self):
        return f"{self.app}:{self.object_type}#{self.object_id} {self.source} ({self.state})"


class ScheduledAction(models.Model):
    """
    Une action PROGRAMMÉE — le QUAND du calendrier, la seule table neuve de son plan
    (`WAMA_APP_GENERATION_ROUTE.md §10.6` point 13, étape 3, 2026-09-28).

    ⚠ QUI LA VOIT, CE SONT LES DROITS SUR SA CARD (`calendar.declared_events`) ; une action sans
    card est à son auteur. Elle héritait de `ScopedVisibility` sans jamais en lire ni écrire les
    colonnes : retirées en deux temps (`WAMA_COLLABORATION §4.8`, 2026-12-08) — `DetachField` ici,
    `DropRetiredColumns` après la relance.

    ⚠ LE QUOI N'EST PAS DU CODE : c'est le nom d'un outil `tool_api` et ses arguments. L'heure
    venue, le distributeur appelle `execute_tool` au nom de l'utilisateur — la MÊME porte que
    l'assistant, l'API et le studio (droits, nettoyage des arguments, bornes du schéma). Une
    programmation n'embarque donc aucun code de lancement, et un futur outil (`send_mail`…) est
    programmable le jour où il existe.

    ⚠ LES RÉGLAGES SE LISENT AU LANCEMENT (décision de Fabien) : on programme un GESTE sur une
    card, pas une photo de ses réglages — la card reste modifiable jusque-là.

    ⚠ PAS UN ÉTAT DE TRAITEMENT : la card programmée reste « En attente ». `state` est le cycle de
    la PROGRAMMATION, pas du process.
    """

    STATE_SCHEDULED, STATE_DISPATCHED = 'scheduled', 'dispatched'
    STATE_CANCELLED, STATE_SKIPPED, STATE_FAILED = 'cancelled', 'skipped', 'failed'
    STATE_CHOICES = [
        (STATE_SCHEDULED, 'Programmée'),
        (STATE_DISPATCHED, 'Lancée'),
        (STATE_CANCELLED, 'Annulée'),
        (STATE_SKIPPED, 'Sans objet'),        # l'élément a été lancé à la main entre-temps
        (STATE_FAILED, 'Échec du lancement'),
    ]
    PLACEMENT_MANUAL, PLACEMENT_ASAP, PLACEMENT_OFF_PEAK = 'manual', 'asap', 'off_peak'
    #: Étape 4 (2026-09-28) : WAMA choisit d'après la file globale et l'activité MESURÉE.
    PLACEMENT_AUTO = 'auto'
    PLACEMENT_CHOICES = [
        (PLACEMENT_AUTO, 'Automatique'),
        (PLACEMENT_ASAP, 'Dès que possible'),
        (PLACEMENT_OFF_PEAK, 'En heures creuses'),
        (PLACEMENT_MANUAL, 'À une date'),
    ]

    user = models.ForeignKey('auth.User', on_delete=models.CASCADE,
                             related_name='scheduled_actions')
    tool = models.CharField(max_length=64)
    args = models.JSONField(default=dict, blank=True)
    #: Cible — même convention que `RunOutcome` (app + type + id, pas de FK générique). Vide
    #: pour une action sans élément (un envoi de mail, plus tard).
    app = models.CharField(max_length=32, blank=True, default='', db_index=True)
    object_type = models.CharField(max_length=64, blank=True, default='')
    object_id = models.CharField(max_length=64, blank=True, default='', db_index=True)
    title = models.CharField(max_length=255, blank=True, default='')

    placement = models.CharField(max_length=12, choices=PLACEMENT_CHOICES,
                                 default=PLACEMENT_MANUAL)
    run_at = models.DateTimeField(db_index=True)
    #: Récurrence RFC 5545 (`FREQ=WEEKLY;BYDAY=MO`) ; vide = une seule fois.
    rrule = models.CharField(max_length=255, blank=True, default='')

    state = models.CharField(max_length=12, choices=STATE_CHOICES, default=STATE_SCHEDULED,
                             db_index=True)
    dispatched_at = models.DateTimeField(null=True, blank=True)
    last_result = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['run_at']
        indexes = [models.Index(fields=['state', 'run_at']),
                   models.Index(fields=['app', 'object_id', 'state'])]
        verbose_name = 'Action programmée'
        verbose_name_plural = 'Actions programmées'

    def __str__(self):
        return f'{self.tool}({self.object_id or "-"}) @ {self.run_at:%Y-%m-%d %H:%M} [{self.state}]'


class CalendarFeed(models.Model):
    """Jeton d'ABONNEMENT au calendrier `.ics` d'un utilisateur (`WAMA_MEMORY §9bis.1`).

    Un client de calendrier (Outlook, Thunderbird) ne porte pas de cookie de session : il lui faut
    une URL à jeton. Elle se RÉGÉNÈRE (l'ancien jeton meurt aussitôt) — c'est la révocation.
    """
    user = models.OneToOneField('auth.User', on_delete=models.CASCADE,
                                related_name='calendar_feed')
    token = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'calendar feed of {self.user_id}'


# ─────────────────────────────────────────────────────────────────────────────
# Mémoire & RAG — doc de référence : WAMA_MEMORY.md
#
# Les modèles vivent ICI (et non dans `common/memory/`) par le même précédent que `RunOutcome` :
# le modèle est dans `models.py`, la logique dans une brique dédiée (`common/memory/`). Les y
# déplacer imposerait un import circulaire avec `ScopedVisibility`, sans rien gagner.
#
# ⚠ AUCUN APPELANT à ce jour — jalon 3 de WAMA_MEMORY.md §10. Rien ne change pour un utilisateur
# tant que le Hook B de `prompt_pipeline` n'est pas branché (jalon 6).
# ─────────────────────────────────────────────────────────────────────────────

#: Dimension des vecteurs de l'embedder (`memory.embed`, tronqués à la source). Figée ici parce qu'un changement impose une MIGRATION (la
#: colonne pgvector est typée `vector(N)`), pas un simple réindex — contrairement au changement
#: de modèle à dimension égale, qui n'exige que de recalculer les embeddings.
EMBEDDING_DIMS = 1024


class Embedded(models.Model):
    """
    Socle vectoriel commun au souvenir et au fragment. ABSTRAIT — aucune table.

    RÈGLE : `content` est conservé VERBATIM. On n'y résume ni ne paraphrase à l'écriture, parce
    que la perte serait irréversible et qu'on ne saurait jamais ce qu'on a jeté. La condensation
    est un choix de LECTURE (ce qu'on injecte dans un prompt), jamais d'écriture.
    """

    content = models.TextField(help_text="Texte VERBATIM. Jamais résumé à l'écriture.")

    #: SHA-256 du contenu normalisé — dédup EXACTE, réglée avant tout appel LLM ou embedding.
    #: L'écrasante majorité des doublons sont des re-projections à l'identique : les traiter ici
    #: coûte un index, alors que les traiter par similarité coûterait un embedding par candidat.
    content_hash = models.CharField(max_length=64, db_index=True, blank=True, default='')

    #: NULL tant que l'embedder n'a pas tourné. C'est un état NORMAL, pas une anomalie : une
    #: écriture ne doit jamais être perdue parce qu'Ollama était éteint (cf. `embed.py`).
    embedding = VectorField(dimensions=EMBEDDING_DIMS, null=True, blank=True)

    #: Le modèle qui a produit le vecteur. Sans ce champ, une bascule d'embedder mélangerait deux
    #: espaces vectoriels dans la même colonne — les distances deviendraient du bruit SANS AUCUNE
    #: erreur visible. Avec lui, une bascule est un réindex explicite et mesurable.
    embedding_model = models.CharField(max_length=64, blank=True, default='')

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class MemoryItem(Embedded, ScopedVisibility):
    """
    LE SOUVENIR — un fait, un événement ou une procédure. NON re-dérivable.

    ⚠ JAMAIS PURGÉ AUTOMATIQUEMENT. C'est la raison d'être de la séparation d'avec `RagChunk` :
    le 2026-08-19, une purge ciblée a détruit 13 évaluations LLM parce que deux natures de
    données cohabitaient dans la même table (GPU dépensé pour rien). Deux tables rendent
    l'accident IMPOSSIBLE, pas seulement improbable.

    Le scope (privé / projet / unité / public) vient de `ScopedVisibility` : un rappel est une
    queryset filtrée par `scoped_visible_q(user)`. La hiérarchie RAG université → labo → équipe →
    utilisateur de la vision §11 est donc HÉRITÉE, pas ré-implémentée.
    """

    KIND_SEMANTIC = 'semantic'      # un fait stable      : « Fabien exporte en PDF »
    KIND_EPISODIC = 'episodic'      # un événement daté   : « transcription 142 corrigée le 12/08 »
    KIND_PROCEDURAL = 'procedural'  # une manière de faire : « pour un m4a, décoder avant Whisper »
    # ⚠ 'emotional' (4e type de memorywire) est RÉSERVÉ, PAS implémenté — décision 2026-08-20,
    # raisonnement complet dans WAMA_MEMORY.md §8. En résumé : seul type sans producteur
    # mécanique (il INFÈRE au lieu de constater), inférence fausse indétectable, et profiler
    # l'humeur d'un agent public dans un magasin de scope `unit` n'est pas neutre. Le bénéfice
    # visé (pondération du rappel) est obtenu par `salience`, dérivée de gestes RÉELS.
    KIND_CHOICES = [
        (KIND_SEMANTIC, 'Fait'), (KIND_EPISODIC, 'Événement'), (KIND_PROCEDURAL, 'Procédure'),
    ]

    #: Provenance — OBLIGATOIRE. C'est le levier le plus efficace pour dépoisonner un magasin :
    #: on invalide par provenance en une requête, au lieu d'auditer item par item.
    PROV_PROJECTION = 'projection'  # dérivé mécaniquement d'un fait déjà en base (RunOutcome…)
    PROV_ASSISTANT = 'assistant'    # produit par l'assistant IA au fil d'une conversation
    PROV_DEV_AI = 'dev-ai'          # produit par wama-dev-ai
    PROV_HUMAN = 'human'            # saisi ou validé explicitement par un humain
    PROVENANCE_CHOICES = [
        (PROV_PROJECTION, 'Projection'), (PROV_ASSISTANT, 'Assistant IA'),
        (PROV_DEV_AI, 'wama-dev-ai'), (PROV_HUMAN, 'Humain'),
    ]

    kind = models.CharField(max_length=12, choices=KIND_CHOICES, db_index=True)
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, null=True, blank=True,
                             related_name='memory_items',
                             help_text='À qui appartient le souvenir (None = souvenir système).')
    subject = models.CharField(max_length=128, blank=True, default='', db_index=True,
                               help_text='De quoi ça parle : app, model_key, thème.')

    #: D'où vient le souvenir. Même convention que `RunOutcome` (chaîne + pk, pas de ContentType) :
    #: les items vivent dans 10 apps et une FK générique ne servirait qu'à joindre ce qu'on ne
    #: joint jamais. Vide pour un souvenir qui ne pointe aucun objet (une préférence, une règle).
    source_app = models.CharField(max_length=32, blank=True, default='', db_index=True)
    source_object_type = models.CharField(max_length=64, blank=True, default='')
    source_object_id = models.IntegerField(null=True, blank=True, db_index=True)

    provenance = models.CharField(max_length=12, choices=PROVENANCE_CHOICES, db_index=True)

    #: None pour un fait MÉCANIQUE. Mettre 1.0 sur une projection inventerait un chiffre là où il
    #: n'y a pas de mesure — et rendrait incomparables les confiances qui, elles, en sont une.
    confidence = models.FloatField(null=True, blank=True)

    #: Fenêtre de validité (l'apport réel du graphe temporel de Graphiti, pour deux colonnes au
    #: lieu d'un serveur). Un souvenir périmé est INVALIDÉ (`valid_to`), jamais écrasé : l'écraser
    #: détruirait la trace de ce qui était tenu pour vrai, et donc toute possibilité d'audit.
    valid_from = models.DateTimeField(null=True, blank=True, db_index=True)
    valid_to = models.DateTimeField(null=True, blank=True, db_index=True)

    #: `merge()` CHAÎNE les souvenirs fusionnés au lieu de les supprimer.
    superseded_by = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True,
                                      related_name='supersedes')

    #: HITL. `approved_at IS NULL` ⇒ INVISIBLE au rappel. Tout écrit issu d'un LLM naît ainsi :
    #: mesure du 2026-07-17 sur 6 audits wama-dev-ai — affirmations d'absence fausses 4 fois sur 6.
    #: Une mémoire qui gobe ces sorties se corrompt en une nuit, et le poison est indiscernable
    #: d'un fait une fois écrit.
    approved_at = models.DateTimeField(null=True, blank=True, db_index=True)
    approved_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='approved_memory_items')

    #: Saillance — pondère le rappel. DÉRIVÉE de `RunOutcome` (corrigé/relancé/supprimé = friction ;
    #: téléchargé = emporté), donc RECALCULABLE et jamais saisie. C'est ce qui donne le bénéfice
    #: de la « mémoire émotionnelle » sans inférer quoi que ce soit sur l'utilisateur.
    salience = models.FloatField(default=0.0, db_index=True)

    class Meta:
        verbose_name = 'Souvenir'
        verbose_name_plural = 'Souvenirs'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'kind']),
            models.Index(fields=['subject', 'kind']),
            models.Index(fields=['source_app', 'source_object_type', 'source_object_id']),
            models.Index(fields=['provenance', 'approved_at']),
            models.Index(fields=['content_hash']),
        ]

    def __str__(self):
        return f"[{self.kind}/{self.provenance}] {self.content[:60]}"

    @classmethod
    def worth_examining(cls, rows):
        """Ce que la suppression d'un compte donne à examiner de ses souvenirs (`accounts/closure`, Fabien, 2026-12-30) :
        ses faits et ses procédures en vigueur, validés ou non — une manière de faire peut servir à tous. Un
        événement ne fait que tracer une card : il part avec le compte."""
        return rows.exclude(kind=cls.KIND_EPISODIC).filter(valid_to__isnull=True, superseded_by__isnull=True)

    def review_label(self) -> str:
        """Comment le nommer à qui examine ce que laisse un compte supprimé : son genre ; son texte se lit dessous."""
        return self.get_kind_display()

    def review_text(self) -> str:
        return self.content

    def settle_kept(self, person, scope: str = '') -> None:
        """Il vient d'être gardé par `person`, qui l'examinait (`accounts/closure_review`)."""
        from .memory.store import settle_kept
        settle_kept(self, par=person, scope=scope)

    @property
    def is_active(self):
        """Approuvé ET non invalidé. Le rappel n'expose QUE des souvenirs actifs."""
        from django.utils import timezone
        if self.approved_at is None:
            return False
        return self.valid_to is None or self.valid_to > timezone.now()


class RagChunk(Embedded, ScopedVisibility):
    """
    LE FRAGMENT — un morceau d'un document source. RE-DÉRIVABLE : la source fait foi, donc une
    réindexation peut le détruire et le reconstruire sans perte. C'est exactement ce qu'un
    `MemoryItem` ne supporte pas — d'où deux tables.

    ⚠ PIÈGE — la visibilité est DÉNORMALISÉE depuis la source. Les sources sont hétérogènes
    (média, manifeste, corpus, document) : joindre à la volée est impossible, on copie donc le
    scope au moment de l'indexation. Cette copie DOIT être rafraîchie quand la source change de
    visibilité, sans quoi un fragment resterait partagé au labo après que le média a été repassé
    en privé. Le rafraîchissement est une obligation, pas une optimisation (jalon 5).
    """

    SOURCE_CHOICES = [
        ('media', 'Média (médiathèque)'), ('manifest', 'Manifeste'),
        ('corpus', 'Corpus externe'), ('doc', 'Document'),
    ]

    source_kind = models.CharField(max_length=12, choices=SOURCE_CHOICES, db_index=True)
    source_id = models.CharField(max_length=64, db_index=True)
    source_ref = models.TextField(blank=True, default='',
                                  help_text='Chemin/URL + offset — pour citer et rouvrir.')
    #: Position dans la source : permet de restituer le voisinage d'un fragment retrouvé, ce
    #: qu'un fragment isolé ne peut pas faire (une phrase sans son paragraphe induit en erreur).
    ordinal = models.IntegerField(default=0)
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, null=True, blank=True,
                             related_name='rag_chunks')
    indexed_at = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        verbose_name = 'Fragment RAG'
        verbose_name_plural = 'Fragments RAG'
        ordering = ['source_kind', 'source_id', 'ordinal']
        indexes = [
            models.Index(fields=['source_kind', 'source_id', 'ordinal']),
            models.Index(fields=['content_hash']),
        ]
        constraints = [
            models.UniqueConstraint(fields=['source_kind', 'source_id', 'ordinal'],
                                    name='ragchunk_unique_source_position'),
        ]

    def __str__(self):
        return f"{self.source_kind}:{self.source_id}#{self.ordinal}"


class RagDocument(ScopedVisibility):
    """UN document du RAG de son auteur — l'ANCRE de son partage (2026-12-01).

    Décision de Fabien : « le même geste de partage pour le RAG », c'est-à-dire la même modale que
    les cards (`wama-share.js`), le niveau projet compris (« un niveau parmi les niveaux ») et le
    partage à une personne. Un document n'avait pas d'identité : N fragments (`RagChunk`) sous un
    `source_id`, re-créés à chaque nouveau découpage. Or une portée se pose sur UNE ligne
    (`sharing.partager`), et un partage à une personne vit dans une ligne `ObjectGrant` qui vise un
    pk : ni l'un ni l'autre ne survivrait à un redécoupage s'il visait un fragment.

    La portée DESCEND aux fragments à chaque enregistrement (`save`) : c'est la copie dénormalisée
    que `RagChunk` exige de rafraîchir, faite ici une fois pour tous les gestes — l'ajout, le
    changement de niveau, la modale. Le rappel lit toujours la portée des FRAGMENTS ; le partage à
    une personne, lui, se lit sur le document (`memory.store._visible_rag`). Le partage de la
    famille — surface, page, modes, portées — se DÉCLARE à son registre (`rag`,
    `registries_builtin`), jamais ici."""

    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, related_name='rag_documents')
    source_id = models.CharField(max_length=64, db_index=True)
    source_ref = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    objects = ScopedManager()

    class Meta:
        verbose_name = 'Document RAG'
        verbose_name_plural = 'Documents RAG'
        constraints = [models.UniqueConstraint(fields=['user', 'source_id'],
                                               name='ragdocument_unique_owner_source')]

    def __str__(self):
        return self.name

    @property
    def name(self) -> str:
        """Ce que disent la modale, une notification, « Mes partages » et « Partagés avec moi » :
        la référence citée — pour un FICHIER, son seul nom : son chemin (`users/<id>/…`) dirait à
        qui le reçoit où l'auteur range ses fichiers."""
        from wama.common.memory.index import citable_ref
        return citable_ref(self.source_id, self.source_ref)

    def chunks(self):
        return RagChunk.objects.filter(user_id=self.user_id, source_id=self.source_id)

    #: Dit à qui examine ce que laisse un compte supprimé (`accounts/closure_review`), avant qu'il ne le garde.
    KEPT_NOTE = ("Gardé, il entre dans vos documents : votre assistant s'en servira pour vous répondre. Pour le retirer "
                 "ensuite, « Mon RAG ».")

    def review_text(self) -> str:
        """Son début, pour qui examine ce que laisse un compte supprimé."""
        return '\n'.join(self.chunks().order_by('ordinal').values_list('content', flat=True)[:2])

    def change_hands(self, new_owner):
        """Il change de propriétaire (`card_transfer._make_theirs`) : ses fragments le suivent, sinon le
        document arriverait vide."""
        self.chunks().update(user=new_owner)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.chunks().update(visibility=self.visibility, scope_org_unit_id=self.scope_org_unit_id,
                             scope_project_id=self.scope_project_id)


#: Dimension de l'espace `media` (`common/vectors/spaces.py`, EmbeddingGemma-2 non tronqué). Comme
#: `EMBEDDING_DIMS` : un changement impose une migration de la colonne, pas un simple réindex.
MEDIA_EMBEDDING_DIMS = 768


class MediaVector(models.Model):
    """Le vecteur d'UNE image portée par un élément de file — la recherche de la file par CONTENU
    (2026-10-19, demande de Fabien : « voiture » retrouve l'image d'une voiture sans que son nom
    le dise). `WAMA_MEMORY.md §7sexies`, service `common/vectors/media_index.py`.

    Adressage par la SURFACE de détail (`DetailRegistry` : `imager`, `enhancer.audio`…) et le pk
    de l'élément — la même adresse que l'aperçu commun (`/common/preview/<surface>/<pk>/`), que la
    card porte déjà. Une table commune plutôt qu'une colonne sur les dix modèles d'élément.

    Ce n'est PAS un `Embedded` : aucun texte verbatim à garder, une autre dimension, et la ligne
    se RE-DÉRIVE du fichier à tout moment (supprimée avec l'élément, recalculée si le fichier
    change — `content_sig`).
    """

    surface = models.CharField(max_length=48)
    object_id = models.PositiveIntegerField()
    #: Le champ qui porte le fichier (champ fichier, ou liste de chemins déclarée).
    field = models.CharField(max_length=64)
    #: Chemin relatif à MEDIA_ROOT — la forme de `file_references`.
    path = models.CharField(max_length=500)
    #: Taille et date du fichier vectorisé : un résultat relancé au même chemin se revectorise.
    content_sig = models.CharField(max_length=64)
    space = models.CharField(max_length=16, default='media')
    embedding_model = models.CharField(max_length=64)
    embedding = VectorField(dimensions=MEDIA_EMBEDDING_DIMS)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Vecteur de média'
        verbose_name_plural = 'Vecteurs de médias'
        indexes = [models.Index(fields=['surface', 'object_id'], name='media_vector_element')]
        constraints = [
            models.UniqueConstraint(fields=['surface', 'object_id', 'path', 'space'],
                                    name='media_vector_unique_file'),
        ]

    def __str__(self):
        return f"{self.surface}#{self.object_id} · {self.path}"


# ─────────────────────────────────────────────────────────────────────────────
# CONVERSATION — le fil de dialogue avec l'assistant  (ROADMAP §19.5)
# ─────────────────────────────────────────────────────────────────────────────
# POURQUOI UNE TROISIÈME TABLE, et surtout pas `MemoryItem`. La règle de ce module vaut ici
# plus qu'ailleurs : deux natures de données ⇒ deux tables. Un tour de conversation est
# RE-JOUABLE, PURGEABLE et VOLUMINEUX ; un `MemoryItem` n'est pas re-dérivable et n'est
# JAMAIS purgé automatiquement. Les faire cohabiter reproduirait l'accident du 2026-08-19,
# où une purge ciblée a détruit 13 évaluations LLM parce que deux natures partageaient une
# table.
#
# La jonction avec la mémoire n'est donc PAS le stockage, c'est la PROJECTION : un fil clos
# pourra produire un `MemoryItem` de provenance `assistant`, non approuvé par défaut
# (`WAMA_MEMORY.md §6`). Elle n'est pas faite ici — elle viendra quand elle aura un usage.
#
# CE QUE ÇA REMPLACE : l'historique vivait CHEZ LE CLIENT — `localStorage` côté web (perdu
# en changeant de navigateur, invisible depuis un autre appareil) et un dict EN MÉMOIRE DU
# PROCESS côté passerelle (perdu à chaque redémarrage, non partagé entre process).


class Conversation(ScopedVisibility):
    """
    Un fil de dialogue avec l'assistant, quelle que soit la surface qui le porte.

    L'IDENTITÉ D'UN FIL est `(user, surface, thread_key)` : c'est ce qui permet à un DM
    Discord, un salon Matrix et un onglet de navigateur d'être trois conversations
    distinctes sans que le moteur ait à le savoir. La passerelle a déjà cette clé
    (`gateway/core.py::_thread_key`) ; au web, une clé par DISCUSSION (`conversation_store`).

    Une discussion se PARTAGE en lecture, comme tout élément d'une famille à auteur (registre
    `discussions`, décision de Fabien du 2026-12-23) : la portée commune (`ScopedVisibility`), la
    modale « Partager… », personne comprise. Celui qui la reçoit la LIT ; il ne la reprend pas — seul
    son auteur y parle (`conversation_store._discussions`). Ne pas confondre avec `shared`, le LIEU
    où elle est née (un salon que d'autres lisent).
    """

    #: Redéclarée pour sa valeur EN BASE (`db_default`) : la colonne s'ajoute à une table que le code
    #: en service écrit à chaque message — sans elle, chaque nouveau fil échouerait sur NOT NULL
    #: jusqu'à la relance.
    visibility = models.CharField(max_length=12, choices=ScopedVisibility.VIS_CHOICES,
                                  default=ScopedVisibility.VIS_PRIVATE,
                                  db_default=ScopedVisibility.VIS_PRIVATE, db_index=True)

    SURFACES = [
        ('web', 'Navigateur'),
        ('api', 'API'),
        ('discord', 'Discord'),
        ('matrix', 'Tchap / Matrix'),
    ]

    def change_hands(self, new_owner):
        """Elle change de propriétaire (`card_transfer._make_theirs`) : sa clé ne désignait qu'un fil de l'ancien — son
        premier au web, son message privé d'un canal. Elle devient une discussion du web, à une clé neuve."""
        import uuid
        self.surface, self.thread_key = 'web', uuid.uuid4().hex[:12]

    def review_url(self) -> str:
        """Où la lire, pour qui examine ce que laisse un compte supprimé."""
        from django.urls import reverse
        return reverse('common:discussion_read', args=[self.pk])

    user = models.ForeignKey('auth.User', on_delete=models.CASCADE,
                             related_name='conversations')
    surface = models.CharField(max_length=16, choices=SURFACES, default='web',
                               verbose_name='Surface')
    #: Identifiant du fil DANS sa surface (id de salon Discord, discussion du web…).
    #: Vide = le premier fil de cette surface pour cet utilisateur.
    thread_key = models.CharField(max_length=255, blank=True, default='',
                                  verbose_name='Clé de fil')
    #: Titre lisible — dérivé du premier message si personne ne le fixe.
    title = models.CharField(max_length=200, blank=True, default='', verbose_name='Titre')
    #: Né dans un lieu que d'AUTRES lisent (un salon Discord, 2026-12-06, `ROADMAP §19.5` décision
    #: b) : il ne se liste ni ne se reprend ailleurs — y écrire depuis le web ou un message privé
    #: ferait lire au salon ce qui y a été dit en privé.
    shared = models.BooleanField(default=False, db_default=False, verbose_name='Lieu partagé')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ScopedManager()

    class Meta:
        verbose_name = 'Conversation'
        verbose_name_plural = 'Conversations'
        ordering = ['-updated_at']
        constraints = [
            # Un fil par (utilisateur, surface, clé). Sans cette contrainte, deux messages
            # simultanés du même salon créeraient deux fils et l'historique se scinderait
            # EN SILENCE — le genre de défaut qui ne se voit qu'au bout de trois semaines.
            models.UniqueConstraint(fields=['user', 'surface', 'thread_key'],
                                    name='conversation_unique_fil'),
        ]
        indexes = [models.Index(fields=['user', 'surface', 'thread_key'])]

    def __str__(self):
        return self.title or f"{self.get_surface_display()} #{self.pk}"

    def titre_auto(self, message: str) -> str:
        """Pose un titre depuis le premier message, si le fil n'en a pas encore."""
        if self.title or not message:
            return self.title
        propre = ' '.join(message.split())[:80]
        self.title = propre + ('…' if len(propre) == 80 else '')
        self.save(update_fields=['title'])
        return self.title


class ConversationTurn(models.Model):
    """
    Un tour de conversation — ce que l'utilisateur a dit, ou ce que l'assistant a répondu.

    `tool_steps` porte les outils réellement exécutés pendant le tour : c'est la trace qui
    rend une conversation VÉRIFIABLE après coup (« qu'a-t-il lancé, avec quels arguments ? »),
    et elle ne se reconstitue pas depuis le texte de la réponse.
    """

    ROLES = [('user', 'Utilisateur'), ('assistant', 'Assistant')]

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE,
                                     related_name='turns')
    role = models.CharField(max_length=16, choices=ROLES)
    content = models.TextField()
    #: Étapes d'outil du tour (liste de {tool, args, result}) — vide pour un tour utilisateur.
    tool_steps = models.JSONField(default=list, blank=True)
    #: Modèle ayant produit la réponse — permet de comparer deux moteurs a posteriori.
    model = models.CharField(max_length=120, blank=True, default='')
    #: Ce que l'utilisateur a ATTENDU (2026-10-04) : jusqu'au premier texte visible, puis
    #: jusqu'à la fin du tour. Avant, question et réponse portaient le même horodatage — on
    #: ne pouvait pas dire si un tour avait duré une seconde ou trente. NULL = non mesuré
    #: (tour utilisateur, tours antérieurs).
    seconds_to_first_text = models.FloatField(null=True, blank=True)
    seconds_total = models.FloatField(null=True, blank=True)
    #: OÙ le tour a été dit (2026-12-06, `ROADMAP §19.5` marche 2) : la surface, et pour un canal
    #: l'adresse où poster (`discord:<id du salon>`) — un même fil se reprend d'un lieu à l'autre,
    #: et la fin d'une tâche revient là où elle a été demandée. Vide : la surface et la clé du fil
    #: (tours d'avant, nés là où leur fil est né). Lu par `conversation_store.said_on`/`address_of`.
    place = models.CharField(max_length=300, blank=True, default='', db_default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Tour de conversation'
        verbose_name_plural = 'Tours de conversation'
        ordering = ['created_at', 'pk']
        indexes = [models.Index(fields=['conversation', 'created_at'])]

    def __str__(self):
        return f"{self.role}: {self.content[:60]}"


class InputProvenance(models.Model):
    """D'OÙ vient le fichier d'entrée d'un élément — le LIEN qui manquait.

    POURQUOI (décision Fabien du 2026-09-07, `MEDIA_STORAGE_TIERING §8.7`)
        La frontière que le code trace déjà : *la SOURCE de vérité — médiathèque, montage,
        temp — reste où elle est ; l'ENTRÉE D'UNE CARD est une copie de travail*. Ce qui
        manquait n'était pas d'abolir la copie, c'était **le lien** entre les deux. Sans lui,
        quatre gestes sont impossibles, et ils ont tous été demandés :
          • la DÉDUPLICATION par provenance — même source, même copie. Mesuré le 2026-09-11 :
            « Envoyer vers » une autre app passe par `copy_into_app_input`, donc chaîner
            describer → imager → enhancer produit TROIS copies des mêmes octets, sans aucun
            lien entre elles ;
          • le retour app → médiathèque sans re-copier ;
          • la RÉPARATION d'une entrée dont la source a bougé — et surtout le fait de SAVOIR
            qu'elle a bougé, au lieu de le découvrir au lancement ;
          • la « proposition de retrait » : le gestionnaire de fichiers ne sait pas aujourd'hui
            qu'un fichier est référencé par une card. C'est l'INDEX INVERSE que cette table
            porte, et c'est la seule objection qui tenait encore contre le pointage
            (`§8.7` (a) : « supprimer l'original casse la card »).

    ⚠ PAS DE `GenericForeignKey`, et ce n'est pas un raccourci. La décision du 07/09 annonçait
    « la PREMIÈRE relation générique de WAMA » — mais `RunOutcome` a déjà tranché l'inverse,
    avec sa raison écrite : « les items vivent dans 10 apps et une ContentType ne servirait
    qu'à joindre ce qu'on ne joint jamais ». On adopte donc SA convention (`app` +
    `object_type` + `object_id`), à laquelle s'ajoute `field` — parce qu'un élément peut avoir
    PLUSIEURS entrées (l'avatarizer a un visage et une voix) et que chacune a sa provenance.
    Le triplet `(object_type, object_id, field)` est exactement l'adresse que
    `safe_delete_file` manipule déjà.

    ⚠ ÉCRITE PAR LES BRIQUES SEULES, jamais par une app. Trois sites : l'upload direct,
    `copy_into_app_input` (import) et `ensure_local_input` (URL matérialisée). Une app qui
    l'écrirait elle-même rouvrirait la porte aux 13 graphies que ce dépôt vient de fermer.
    """

    #: D'où vient la source — le vocabulaire décidé le 2026-09-07. `upload` = l'utilisateur a
    #: déposé depuis son poste (aucune source antérieure dans WAMA) ; les autres DÉSIGNENT
    #: quelque chose qui existe ailleurs et qui peut bouger.
    #: `app` ajouté le 2026-09-22 : « Envoyer vers » part aussi de l'entrée ou de la sortie d'une
    #: autre card (le chaînage describer → imager → enhancer, mesuré le 11/09) ; l'étiqueter
    #: `temp` aurait été faux.
    KIND_CHOICES = [
        ('upload', 'Dépôt direct depuis le poste'),
        ('asset',  'Asset de la médiathèque'),
        ('temp',   "Dossier temporaire de l'utilisateur"),
        ('app',    "Fichier d'une app (entrée ou sortie d'une autre card)"),
        ('mount',  'Dossier connecté (montage local ou distant)'),
        ('url',    'Ressource distante matérialisée'),
    ]

    #: Cible : même adressage que `RunOutcome`, plus le CHAMP — un élément peut avoir
    #: plusieurs entrées de provenances différentes. `field` : le nom du FileField, ou, pour une
    #: entrée de la TABLE des ports, le jeton du port (`<jeton>:<rang>` au-delà de la première —
    #: `port_fields.port_provenance_field`, 2026-12-24) : un lecteur qui lit le fichier par
    #: `getattr` ne le trouve pas sur la card.
    app = models.CharField(max_length=64, db_index=True)
    object_type = models.CharField(max_length=64)
    object_id = models.IntegerField(db_index=True)
    field = models.CharField(
        max_length=64,
        help_text="Nom du FileField porteur de l'entrée, ou jeton du port de la table commune "
                  "(<jeton>:<rang> au-delà de la première entrée)")

    kind = models.CharField(max_length=8, choices=KIND_CHOICES, db_index=True)

    #: Adresse de la SOURCE, dans le vocabulaire de son `kind` : id d'asset, chemin relatif à
    #: `MEDIA_ROOT` (`users/<u>/temp/…`), `mounts/<id>/…`, ou URL. Chaîne et non FK : les cinq
    #: natures ne partagent aucune table, et une FK par nature rendrait la lecture conditionnelle.
    ref = models.TextField(blank=True, default='')

    #: Empreinte AU MOMENT DE LA COPIE. C'est elle qui permet « même source, même copie » — et
    #: elle seule qui distingue « la source a bougé » de « la source a changé ». Vide quand le
    #: calcul est trop coûteux (gros fichier de montage) : l'absence est un fait, pas un échec.
    sha256 = models.CharField(max_length=64, blank=True, default='', db_index=True)
    size = models.BigIntegerField(default=0)

    #: Nom d'ORIGINE, tel que l'utilisateur le connaît — la copie de travail porte souvent un
    #: nom dé-collisionné, et c'est celui-ci qu'il faut lui montrer.
    original_name = models.CharField(max_length=255, blank=True, default='')

    user = models.ForeignKey('auth.User', on_delete=models.CASCADE,
                             related_name='input_provenances')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Provenance d'entrée"
        verbose_name_plural = "Provenances d'entrée"
        ordering = ['-created_at']
        constraints = [
            # UNE provenance par champ d'entrée : la réécrire remplace, elle ne s'empile pas.
            # L'APP en fait partie (2026-12-02) : une jumelle a les mêmes noms de modèles, sa card de
            # même numéro écrasait la provenance de la vraie.
            models.UniqueConstraint(fields=['app', 'object_type', 'object_id', 'field'],
                                    name='une_provenance_par_entree'),
        ]
        indexes = [
            # L'INDEX INVERSE : « qui référence cette source ? » — la question que le
            # gestionnaire de fichiers doit poser avant de supprimer.
            models.Index(fields=['kind', 'ref']),
            models.Index(fields=['user', 'kind']),
        ]

    def __str__(self):
        return f"{self.object_type}#{self.object_id}.{self.field} ← {self.kind}:{self.ref[:60]}"


class LineageLink(models.Model):
    """La FILIATION : « ceci est issu de cela », écrit au geste qui le produit (`ROUTE §10.7.17`,
    décision de Fabien du 2026-12-26 : une seule table, à la convention de D12).

    Un lien va d'une SOURCE — un élément (`source_app`, `source_object_type`, `source_object_id`,
    l'adresse de `process_runs.address`), un fichier ou une adresse (`source_path`), ou les deux (le
    fichier d'entrée d'une card) — vers ce qui en est ISSU, un élément à la même adresse ou un fichier
    (`derived_path` : un fichier libéré par une card, la copie de lecture d'un média, marche ②). Un issu
    peut avoir plusieurs sources
    (un texte du RAG versé par deux gestes) : c'est un graphe, que lit UNE brique
    (`services/lineage.py`). Marche ① : les documents du RAG ; marche ② : les entrées des cards, les
    assets de la médiathèque, les fichiers libérés ; marche ③ : les cards — la copie ⧉, la partie, la
    variation et l'extrait d'une card, celle qu'un « Envoyer vers » a remplie, celle qu'un run du
    Studio a produite.

    `relation` dit la nature du lien (une liste fermée, `RELATIONS`), `gesture` le geste qui l'a posé,
    `user` le compte qui l'a fait."""

    RELATION_RAG = 'rag'
    RELATION_KEPT_TEXT = 'kept_text'
    RELATION_INPUT = 'input'
    RELATION_ASSET = 'asset'
    RELATION_RELEASED = 'released'
    RELATION_PREVIEW = 'preview'
    RELATION_COPY = 'copy'
    RELATION_PART = 'part'
    RELATION_VARIATION = 'variation'
    RELATION_EXTRACT = 'extract'
    RELATION_OUTPUT = 'output'
    #: La version d'une personne en mode « Modification » (`services/forks.py`, 2026-12-28).
    RELATION_FORK = 'fork'
    #: Une discussion a LU cet élément : sa protection la suit (`services/protection.py`, 2026-12-29).
    RELATION_READ = 'read'
    #: Un souvenir tiré d'une discussion (`services/thread_proposals.py`).
    RELATION_MEMORY = 'memory'
    RELATIONS = (
        (RELATION_RAG, 'Versé au RAG'),
        (RELATION_KEPT_TEXT, "Texte gardé au RAG au dépôt d'une card"),
        (RELATION_INPUT, "Entrée d'une card"),
        (RELATION_ASSET, 'Rangé dans la médiathèque'),
        (RELATION_RELEASED, 'Libéré par une card'),
        (RELATION_PREVIEW, "Tiré d'un média pour son aperçu"),
        (RELATION_COPY, "Copie d'une card"),
        (RELATION_PART, "Partie d'une card"),
        (RELATION_VARIATION, "Variation d'une card"),
        (RELATION_EXTRACT, "Extrait d'une card"),
        (RELATION_OUTPUT, "Sortie d'une card ou d'une exécution du Studio"),
        (RELATION_FORK, "Version d'une personne, d'une card partagée en modification"),
        (RELATION_READ, 'Lu dans une discussion'),
        (RELATION_MEMORY, "Souvenir tiré d'une discussion"),
    )

    source_app = models.CharField(max_length=50, blank=True, default='')
    source_object_type = models.CharField(max_length=100, blank=True, default='')
    source_object_id = models.CharField(max_length=64, blank=True, default='')
    #: Un fichier (relatif à `media/`, ou `mounts/<id>/…`), une adresse web, ou le NOM d'un fichier
    #: téléversé qui n'est pas gardé — vide quand la source n'est qu'un élément.
    source_path = models.TextField(blank=True, default='')

    # `db_default` : le code servi avant la marche ② écrit encore sans ces valeurs (2026-12-26).
    derived_app = models.CharField(max_length=50, blank=True, default='', db_default='')
    derived_object_type = models.CharField(max_length=100, blank=True, default='', db_default='')
    derived_object_id = models.CharField(max_length=64, blank=True, default='', db_default='')
    #: Un FICHIER issu (relatif à `media/`) — vide quand l'issu est un élément.
    derived_path = models.TextField(blank=True, default='', db_default='')

    relation = models.CharField(max_length=32, choices=RELATIONS)
    gesture = models.CharField(max_length=64, blank=True, default='')
    user = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.SET_NULL,
                             related_name='lineage_links')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    #: Pour une VERSION seulement : ce qu'elle a reçu de l'originale en dernier — ce qui en diffère chez elle est à la
    #: personne, le reste suit (`services/fork_follow.py`, 2026-12-28).
    received = models.JSONField(null=True, blank=True)

    class Meta:
        verbose_name = 'Lien de filiation'
        verbose_name_plural = 'Liens de filiation'
        constraints = [
            # Le même geste refait ne pose pas un second lien.
            models.UniqueConstraint(
                fields=['source_app', 'source_object_type', 'source_object_id', 'source_path',
                        'derived_app', 'derived_object_type', 'derived_object_id', 'derived_path',
                        'relation'],
                name='un_lien_de_filiation_2'),
            # La COMPOSITION de D12 (`ROUTE §10.7.11`, pièce 1) : une partie a UN parent.
            models.UniqueConstraint(
                fields=['derived_app', 'derived_object_type', 'derived_object_id'],
                condition=models.Q(relation='part'), name='une_partie_a_un_parent'),
        ]
        indexes = [
            models.Index(fields=['source_app', 'source_object_type', 'source_object_id'],
                         name='lineage_source'),
            models.Index(fields=['derived_app', 'derived_object_type', 'derived_object_id'],
                         name='lineage_derived'),
        ]

    def __str__(self):
        source = (f'{self.source_object_type}#{self.source_object_id}' if self.source_object_id
                  else '') + (f' {self.source_path[:60]}' if self.source_path else '')
        derived = (f'{self.derived_object_type}#{self.derived_object_id}' if self.derived_object_id
                   else self.derived_path[:60])
        return f'{source.strip()} → {derived} ({self.relation})'


class ElementProtection(models.Model):
    """La PROTECTION posée sur un élément — `ROADMAP §16.4bis`, décisions de Fabien du 2026-12-28.

    Deux niveaux : « Verrouillée » (ni partage, ni sortie de WAMA, ni lecture par Claude sans demande
    explicite) et « Données sensibles » (tout cela, et aucun modèle au-delà d'un hébergement souverain).
    UNE ligne par élément marqué, à l'adresse commune (`process_runs.address`), comme `LineageLink` ou
    `BatchActivity` : une colonne sur `ScopedVisibility` aurait touché une trentaine de tables et laissé
    dehors les projets, qui n'en héritent pas. Ce qui VAUT pour un élément ne se lit jamais ici : c'est
    `services/protection.py` qui le calcule, avec ce qui le contient et ce dont il est tiré.

    La ligne SURVIT à son élément : ce qui en a été tiré reste protégé."""

    LOCKED, SENSITIVE = 'locked', 'sensitive'
    LEVELS = [(LOCKED, 'Verrouillée'), (SENSITIVE, 'Données sensibles')]

    app = models.CharField(max_length=50)
    object_type = models.CharField(max_length=100)
    object_id = models.CharField(max_length=64)
    #: Vide : l'élément n'est pas marqué lui-même, la ligne ne porte que ses levées.
    level = models.CharField(max_length=16, choices=LEVELS, blank=True, default='')
    #: Les protections HÉRITÉES que leur propriétaire a levées pour cet élément (un visage flouté n'est
    #: plus une donnée sensible) : `{app:type:id de la source: niveau levé}`. Une source marquée PLUS haut
    #: ensuite compte de nouveau.
    lifted = models.JSONField(default=dict, blank=True)
    set_by = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.SET_NULL,
                               related_name='protections_set')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Protection d'un élément"
        verbose_name_plural = 'Protections des éléments'
        constraints = [models.UniqueConstraint(fields=['app', 'object_type', 'object_id'],
                                               name='one_protection_per_element')]

    def __str__(self):
        return f'{self.app}:{self.object_type}#{self.object_id} · {self.level or "levée"}'


def element_input_upload_to(instance, filename):
    """Où se range un fichier TÉLÉVERSÉ sur un port sans colonne : le dossier d'entrée de l'app de
    la card, comme ses colonnes d'entrée (`UploadToUserPath`)."""
    from wama.common.utils.media_paths import UploadToUserPath
    return UploadToUserPath(instance.app, 'input')(instance, filename)


class ElementInput(models.Model):
    """La VALEUR d'un port d'entrée d'une card, quand aucune colonne ne la garde — la table commune
    des entrées (`INPUT_MODEL_MATCHING §6.13`, décision de Fabien du 2026-11-25).

    POURQUOI une table : une colonne par port bloque toute évolution — un modèle qui apporte une
    nature de plus ouvre un port de plus (`app_registry.app_input_ports`), et son fichier n'avait
    nulle part où aller sans une migration du modèle, de sa jumelle et du générateur. Ici, un port
    de plus = des lignes de plus ; N fichiers sur un port = N rangs.

    POURQUOI une table À PART d'`InputProvenance` (et non elle agrandie, comme proposé d'abord) : la
    règle de ce module, « deux natures de données ⇒ deux tables ». La provenance est une TRACE au
    mieux — un échec d'enregistrement ne fait jamais échouer un import (`utils/provenance.py`) ;
    la valeur d'un port FAIT FOI : la perdre, c'est perdre l'entrée de l'utilisateur.

    UNE SEULE VÉRITÉ PAR PORT : le FICHIER d'un port que garde une colonne (déclarée, `port_fields`,
    ou homonyme) ne s'écrit JAMAIS ici ; la table ne porte que les fichiers des ports sans colonne.
    Une app rejoindra la table en déplaçant ses colonnes, une à une, derrière le lecteur
    (`port_fields`) — rien n'est urgent (`ROUTE §10.7.11`, D12).

    L'EMPLOI (2026-11-29, `ROUTE §10.7.14 ㉑`, décision de Fabien du 28/11) : une ligne est l'emploi
    d'un port par une card — son fichier ET ce que la card en fait (`edits` : les GESTES posés sur
    les pistes de ce fichier, masquer, scinder, étiqueter ; la coupe). La piste appartient au
    fichier, les gestes à l'emploi : deux cards coupent différemment la même vidéo. Un port que
    garde une colonne a donc, dès qu'on y pose un geste, une ligne SANS fichier (`file` vide) qui
    ne porte que ses gestes ; elle disparaît avec le dernier geste, et le jour où la colonne
    rejoint la table son fichier entre dans CETTE ligne (`port_fields.adopt_file`). Tout lecteur
    d'un fichier ignore une ligne sans fichier.

    Adressage : celui des lignes d'exécution (`process_runs.address` : `app` = label Django du
    modèle de la card, `object_type`, `object_id` en texte) — le même que `PipelineExtension` ;
    l'app EST dans la clé (`InputProvenance` ne l'y met pas, et une jumelle partage le nom de classe
    de sa source). Le fichier est un vrai `FileField` : l'index des fichiers (`file_references`) le
    voit donc sans une ligne de plus — déplacer, détacher, compter les porteurs, l'intégrité.
    ÉCRITE et LUE par `common/utils/port_fields.py` seule ; oubliée au retrait de la card,
    recopiée à sa duplication (`queue_duplication`), comme `PipelineExtension`.
    """

    app = models.CharField(max_length=32, db_index=True)
    object_type = models.CharField(max_length=64)
    object_id = models.CharField(max_length=64)
    #: L'id du port (`app_modes.INPUT_TYPES`) — jamais un nom de colonne.
    port = models.CharField(max_length=64)
    #: Le rang du fichier sur ce port (0 pour le premier) : N fichiers, N lignes.
    rank = models.PositiveIntegerField(default=0, db_default=0)
    #: Vide : la ligne d'emploi d'un port que garde une COLONNE — elle ne porte que ses gestes.
    file = models.FileField(upload_to=element_input_upload_to, max_length=500, blank=True)
    #: Ce que la card FAIT de ce fichier : `{'file': <le fichier sur lequel les gestes ont été
    #: posés>, 'tracks': {<clé de piste du fichier>: [geste, …]}}` — chaque liste nomme SA piste
    #: (un fichier en porte plusieurs), les gestes sont ceux de `catalog/marks` (rejoués, la piste
    #: du fichier intacte). `file` : un fichier remplacé rend ses gestes sans objet, ils ne se
    #: lisent plus (`port_fields.port_edits`). Défaut EN BASE : le code en service crée des lignes
    #: sans connaître la colonne.
    edits = models.JSONField(default=dict, db_default={}, blank=True)
    #: Le nom d'origine, tel que l'utilisateur le connaît.
    original_name = models.CharField(max_length=255, blank=True, default='', db_default='')
    #: Le propriétaire de la card — le dossier d'un téléversement, la propriété d'un fichier.
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, related_name='element_inputs')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Entrée d'une card"
        verbose_name_plural = 'Entrées des cards'
        ordering = ['app', 'object_type', 'object_id', 'port', 'rank']
        constraints = [
            models.UniqueConstraint(fields=['app', 'object_type', 'object_id', 'port', 'rank'],
                                    name='element_input_unique_rank'),
        ]
        indexes = [models.Index(fields=['app', 'object_type', 'object_id'],
                                name='element_input_card')]

    def __str__(self):
        return f"{self.app}:{self.object_type}#{self.object_id}.{self.port}[{self.rank}] ← {self.file.name}"
