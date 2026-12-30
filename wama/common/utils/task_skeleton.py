"""
Squelette COMMUN des tâches Celery d'item (brique F5 — marche A2 de la route §10.3).

Extrait de la convention MESURÉE sur les 10 apps (cadrage A0) : le même enchaînement vivait en
10 exemplaires avec dérive (tâches secondaires sans gardes chez anonymizer/reader/transcriber).
L'app ne fournit plus que sa GLU (`process`) ; tout le reste — gardes, progress, chrono,
statuts canoniques, seeding ETA, console, notifications — est ici, UNE fois.

    @shared_task(bind=True)
    def convert_media_task(self, job_id: int):
        run_item_task(self, app_id='converter', model=ConversionJob, item_id=job_id,
                      process=_convert, notify_label='Converter')

Contrat de la glu `process(item, ctx) -> dict | None` :
  - `ctx.progress(pct, msg=None)` : progression 0-100 (défaut : cache `<app>_progress_<pk>`
                                    entier + champ `progress` du modèle s'il existe ; `msg`
                                    ignoré). Une app dont le front attend un AUTRE format
                                    (ex. reader : dict {'pct','msg'}) DÉCLARE
                                    `progress_fn(item, pct, msg)` — la brique ne code aucun cas.
  - `ctx.console(msg, level=None)` : ligne console utilisateur (niveau auto si None), best-effort
  - `ctx.app_id` : le label de l'app qui EXÉCUTE — à passer aux briques qui prennent une app
                   (`process_prompt_for`, `app_media_dir`, `clear_partial`…), jamais écrit en
                   dur : une jumelle de bac à sable (`writer_01`) n'a pas le label de son
                   manifeste (`writer`). Ajouté le 2026-10-01 : la glu du Writer passait
                   `'writer'` à la pipeline de prompts, qui ne trouvait aucune cible et rendait
                   la consigne intacte — document de référence ignoré, sans un message.
  - `ctx.output_place(ext, nature='', model='', source_name='')` : (chemin relatif, chemin
                   absolu) du fichier d'une SORTIE de la card — dossier de sortie de l'app au
                   domicile de l'utilisateur, nom par la règle commune (2026-10-21) ; le chemin
                   relatif va dans `fields` et `output_ref`.
  - `ctx.ensure_model(clé)` : AVANT de charger un modèle, au moment où la glu connaît sa clé de
                   catalogue — absent, la ROUTE l'installe, la card le dit, la tâche attend
                   (`ServiceNotReady`) ; rend la clé. Le modèle de la CARD, déclaré
                   (`model_key=`), est demandé par le squelette lui-même (2026-10-18).
  - retour : {'fields': {champs modèle à persister au succès — des RÉSULTATS, jamais un RÉGLAGE :
                         écrire le modèle tiré dans le champ `model` remplacerait le choix
                         « auto » de l'utilisateur (relance figée, curseur masqué). Le modèle
                         EMPLOYÉ va dans `models`, ci-dessous ; 2026-10-01},
              'eta':    (clé, taille, unité) pour `record_run` — optionnel,
              'label':  nom lisible du résultat (console ✓ + notification) — optionnel,
              'instruction': ce qui a été demandé pour obtenir ce résultat (prompt de
                             modification) — gardé dans la RÉVISION de l'élément ; optionnel,
              'models': [clés de catalogue des modèles employés] — attribuent le résultat
                        (signal `produit` de RunOutcome, révision) ; une clé `auto` se rend
                        RÉSOLUE. Ajouté au contrat le 2026-10-01 : la 1ʳᵉ génération réelle de
                        l'Editor avait une révision SANS modèle — la clé n'était écrite nulle part
                        dans ce contrat, donc dans la matière du rôle `codegen` ; optionnel,
              'console_success': ligne ✓ personnalisée (remplace « ✓ Terminé : <label> ») — optionnel,
              'output_ref': chemin (relatif à MEDIA_ROOT) de CE QUE LE PROCESS A RENDU — gardé sur
                            sa ligne d'exécution ; c'est ce qui permet à un aval de se savoir
                            périmé quand cette sortie est remplacée (2026-10-02) ; optionnel,
              'output_fingerprint': empreinte d'une sortie qui n'est PAS un fichier (texte, lignes
                            en base) — même rôle qu'`output_ref` pour la péremption de l'aval
                            (2026-10-03, transcriber) ; optionnel,
              'notices': ce que la glu SIGNALE de son résultat, `[{key, label, icon, title}]` (une
                         lecture d'OCR coupée au premier passage — `ocr_base.loop_cut_notice`) —
                         gardé sur sa ligne (`output_summary['notices']`), montré en pastille près
                         de la sortie (`process_pipeline.decorate`) ; une liste VIDE efface celles
                         d'un rendu précédent (2026-10-29) ; optionnel,
              'launch_settings': les réglages de ce seul lancement que la glu a EMPLOYÉS
                         (`ctx.launch_settings`) — gardés sur sa ligne ; optionnel}
  - Un process `optional` qui LÈVE ne fait pas échouer la card : sa ligne passe en échec, la
    console le dit, les process suivants sont joués (règle d'agrégation 4.4). Une ATTENTE
    (`ServiceNotReady`) n'est pas un échec, optionnel ou non : la tâche revient.
  - `ctx.step` : clé du process en cours quand la card en porte plusieurs (None sinon) ;
    `ctx.reset_progress()` : barre de la card à zéro, hors de la part du process en cours.
  - `ctx.snapshot` / `ctx.previous_snapshot` (pipeline, 2026-10-13) : la photo de ce que le process
    SURVEILLE maintenant (réglages, fichiers, empreinte de sortie de ses amonts sous `@upstream`)
    et celle de son dernier RENDU — None s'il n'avait jamais réussi. Ce qui permet à une glu de
    savoir si seul son amont a changé (la forme demandée, non) et d'AJUSTER son résultat au lieu de
    le refaire (`document_sections.adjustment_basis`, la mise en forme du Writer).
    La glu peut retourner À TOUT MOMENT (ex. chemin court PDF natif du reader) : le retour
    déclenche le flux de succès standard.
  - une exception = FAILURE (message tronqué dans `error_field`, console ✗, notification
    d'échec). Le nettoyage spécifique d'échec (fichiers temporaires…) reste DANS la glu
    (try/finally ou except-reraise) — le squelette ne connaît pas ses artefacts.
  Hors contrat (volontaire) : les tâches d'ENRICHISSEMENT à la demande (transcriber `enrich`)
  — elles ne pilotent PAS le cycle de vie de l'item (ni statut ni progress) ; les faire passer
  ici corromprait l'état (FAILURE sur un item déjà SUCCESS).
  ⏳ Précisé le 2026-09-15 (WAMA_APP_GENERATION_ROUTE.md §10.6 4.7) : ces enrichissements
  deviendront des process `optional` avec leur propre ligne d'exécution — l'état de la card
  étant DÉDUIT de ses process, ils ne corrompront plus rien. ✅ L'`analyze` du reader l'est
  devenu le 2026-10-13 (process `analyze` de son pipeline).

Le gouverneur au grain du PROCESS (2026-10-14, `ROUTE §10.6` 4.5) : avant chaque process qui
sollicite la carte (`ProcessSpec.gpu`), le squelette le joue sur la file GPU (re-livraison
`task.retry(queue=…)` si la tâche est ailleurs — un process sans GPU, lui, part sur la file par
défaut), attend sa VRAM (`_vram_need`, `_differer_faute_de_vram`) et le déclare « en cours » au
gouverneur le temps de sa glu. Une glu sans déclaration (`process=`, sans pipeline) garde la règle
d'avant : comptée GPU, sur la file de sa tâche.
Un process qui emploie LE modèle de la card (`ProcessSpec.card_model`, et toute glu sans
déclaration) ne tient pas la carte quand ce modèle est tiré DISTANT (`ROADMAP §8d` étape 4,
2026-10-14) : ni file GPU, ni attente de VRAM, ni déclaration au gouverneur.

Le squelette pose, dans l'ordre de la convention : `close_old_connections`, chargement de
l'item (`select_related('user')`), `refuse_crash_redelivery` (garde anti-boucle-de-crash),
progress 0, `ensure_local_input` (no-op sans `WAMA_INGEST`), chrono, puis au succès
SUCCESS + progress 100 + `processing_seconds` (si le modèle les porte), `record_run` et
`notify_job` en best-effort. Vocabulaire de statuts canonique : SUCCESS / FAILURE.
(Précisé le 2026-09-15 → WAMA_APP_GENERATION_ROUTE.md §10.6 4.2 : vocabulaire commun = les 5 états
JOB_* de `wama.common.models`, AWAITING_RESOURCES compris, + STALE ; ce squelette devient une pièce
du moteur commun de pipeline, 4.5.)
"""
import functools
import logging
import time

from django.core.cache import cache
from django.db import close_old_connections

from wama.common.utils import model_loads

logger = logging.getLogger(__name__)


def _has_field(model, name: str) -> bool:
    return any(getattr(f, 'name', None) == name for f in model._meta.get_fields())


def _follow_written_content(item, fields: dict) -> None:
    """Un process a ÉCRIT le cache texte d'un contenu (les paroles écrites ou écoutées du composer,
    2026-12-01) : le fichier de son port le SUIT (`port_fields.follow_typed_content`), comme après un
    réglage enregistré (`batch_views.settings_saved`) — la règle « le fichier fait foi » ne connaît
    pas d'écrivain de plus. Ne lève jamais : le résultat du process est déjà écrit."""
    try:
        from wama.common.utils.port_fields import follow_typed_content
        follow_typed_content(item, touched=set(fields))
    except Exception:
        logger.warning('[task_skeleton] fichier du contenu de %s non suivi', item, exc_info=True)


class LaunchSuperseded(BaseException):
    """Le lancement n'est plus celui de l'élément : l'utilisateur l'a ARRÊTÉ (⏹ — l'élément n'est
    plus en cours) ou l'a RELANCÉ (l'élément porte une autre tâche — `process_control.
    grant_replace`, 2026-10-22). La tâche se retire sans rien écrire : ni statut, ni ligne, ni
    notification, qui seraient ceux d'un traitement que l'utilisateur a remplacé.
    `BaseException` et non `Exception` : une glu qui attrape `Exception` (un process optionnel, un
    repli) ne doit pas l'avaler. L'arrêt est COOPÉRATIF parce qu'un worker `--pool=solo` (la file
    GPU) ne peut pas être tué en cours de tâche : `revoke(terminate=True)` n'y fait rien."""


#: Intervalle minimal entre deux vérifications « suis-je toujours le lancement ? » faites depuis
#: la progression — une lecture en base, pas à chaque pourcent d'une longue transcription.
CURRENT_CHECK_S = 2.0


_ACTIVE = ('RUNNING', 'AWAITING_RESOURCES')


def _superseded(model, item_id, launch: str, seen: dict) -> bool:
    """L'élément a-t-il quitté ce lancement ? Vrai s'il n'existe plus, si la tâche qu'il portait
    — la nôtre, vue une fois — a été effacée ou remplacée (⏹ et `begin_processing` l'effacent, la
    relance en pose une autre), ou s'il est sorti de « en cours » alors qu'il y était au début du
    lancement. Tant que notre tâche n'a pas été vue, une autre ne prouve rien : la vue de
    lancement pose la nôtre juste APRÈS `.delay()`, et une vue qui ne l'efface pas avant laisse
    lire l'ancienne (un lancement encore EN FILE que l'on remplace est révoqué, lui). Un statut
    qui n'était pas « en cours » au départ ne prouve rien non plus. Faux hors worker (aucun
    identifiant de lancement) et en cas de doute.
    `seen` garde, d'une vérification à l'autre : `ours` (notre tâche vue sur l'élément) et
    `started_active` (l'élément était en cours au départ)."""
    if not launch:
        return False
    fields = ['status'] + (['task_id'] if _has_field(model, 'task_id') else [])
    try:
        row = model.objects.filter(pk=item_id).values(*fields).first()
    except Exception:
        return False
    if row is None:
        return True
    current = row.get('task_id') or ''
    if current == launch:
        seen['ours'] = True
    elif seen.get('ours'):
        return True
    if 'started_active' not in seen:
        seen['started_active'] = row.get('status') in _ACTIVE
        return False
    return seen['started_active'] and row.get('status') not in _ACTIVE


def set_console_domain(app_id: str, item) -> None:
    """Les lignes de console de la tâche en cours portent le domaine de son élément ('' pour une app
    d'un seul domaine ou un élément hors registre) — posé à chaque tâche, donc jamais hérité ; et
    par le service d'un environnement pour la glu qu'il exécute (`environment_runner`)."""
    try:
        from wama.common.utils.console_utils import line_address, set_line_domain
        set_line_domain(line_address(app_id, item)[1])
    except Exception:
        logger.debug("[task_skeleton] domaine des lignes de console non posé", exc_info=True)


class TaskContext:
    """Poignées offertes à la glu : progress + console. `progress_fn` permet à une app de
    substituer son écriture de progression (ex. throttle du transcriber) sans réécrire le
    squelette — la spécificité se DÉCLARE, elle ne se code pas dans la brique."""

    def __init__(self, app_id: str, model, item, progress_fn=None):
        self.app_id = app_id
        self._model = model
        self.item = item
        self.user_id = getattr(item, 'user_id', None)
        self._progress_fn = progress_fn
        #: Process en cours quand la card en porte plusieurs (clé du `ProcessSpec`) ; None pour
        #: une app à un seul process.
        self.step = None
        #: Photo de ce que le process en cours surveille maintenant, et celle de son dernier rendu
        #: réussi (None s'il n'en a jamais eu) — cf. le contrat en tête de module.
        self.snapshot = None
        self.previous_snapshot = None
        #: Les réglages de CE lancement seul, sans toucher à ceux de la card (une sélection de cards,
        #: `ProcessSpec.from_selection`, 2026-12-24), et ceux qu'avait pris le dernier rendu du
        #: process ; {} sans. La glu qui les emploie les rend (`launch_settings`).
        self.launch_settings = {}
        self.previous_launch_settings = {}
        self._window = (0.0, 100.0)
        #: La tâche revient-elle d'une attente (re-livraison) ? Posé par le squelette ; lu par
        #: `ensure_model`.
        self.redelivered = False
        #: L'identité du LANCEMENT (l'id de la tâche, que `task.retry` garde) et le modèle qu'il a
        #: retenu — posés par le squelette, gardés d'une livraison à l'autre (`remember`).
        self.launch = ''
        self.model_key = None
        #: Les modèles que la glu du process EN COURS a nommés (`ensure_model`) — ceux de SA ligne
        #: d'exécution (2026-12-01 : chaque ligne portait le modèle de la card, nivellement compris).
        self.step_models = []
        #: Le process EN COURS a travaillé à une allure qui n'est pas celle de son modèle (une écoute coupée
        #: phrase par phrase, 2026-12-30) : sa durée ne s'apprend pas (`learnable`). Posé par la brique.
        self.unusual_pace = False
        #: Le process EN COURS emploie-t-il le modèle de la card ? Posé par le squelette, lu par
        #: `_failure` : un échec nomme les modèles du process qui a échoué, par la règle de sa ligne.
        self.step_uses_card_model = True
        #: Les modèles des process DÉJÀ rendus de ce lancement (`_executed_models`) — un échec en aval
        #: les garde en `servis` : ils ont servi sans faute, leurs exécutions comptent.
        self.served = []
        #: `(Go) -> None` : attendre la place du modèle que la glu va charger — posé par le
        #: squelette pour un process GPU qui n'emploie PAS le modèle de la card (lu par
        #: `ensure_model`, 2026-12-10). None : rien à attendre ici (le squelette a déjà attendu la
        #: place du modèle de la card, ou le process ne tient pas la carte).
        self.await_vram = None
        #: Re-livre l'étape en cours sur l'autre file quand les modèles retenus pour elle ont changé
        #: la file qu'elle demande (`place_model`) — posé par le squelette autour de chaque étape.
        self.change_queue = None
        #: Ce que la vérification « suis-je toujours le lancement ? » a déjà vu (`_superseded`).
        self._seen = {}
        self._checked_at = 0.0
        #: Les ports que le process en cours reçoit tels que la card les a COUPÉS
        #: (`ProcessSpec.cut_inputs`, posé par le squelette) — lus par `kept_ranges`.
        self.cut_inputs = ()
        #: La dernière position donnée à `progress` (avant la fenêtre du process) : une brique
        #: COMMUNE qui dit son étape sans connaître la barre de l'app la reprend (2026-12-07, la
        #: détection du type des pages, `auto_model.detected_family`).
        self.last_pct = 0

    # ── L'ENTRÉE telle que la card l'EMPLOIE (2026-11-29, `ROUTE §10.7.14 ⑱`) ───────────────
    def kept_ranges(self, port: str, rank: int = 0) -> list:
        """Les plages `[[début, fin], …]` (secondes de la source, dans son ordre) que le process
        GARDE de l'entrée du port `port` (rang `rank`) — pour un process qui déclare ce port dans
        `cut_inputs`, quand la card en MASQUE une partie (`media_cut.card_kept`), dites dans la
        console. [] : le fichier se traite entier (rien de masqué, ou un port que le process ne
        reçoit pas coupé). La coupe reste VIRTUELLE : aucun fichier n'est fabriqué, la glu passe
        ces plages à son moteur, qui les taille dans sa propre commande. À lire une fois par
        process. Lève `ValueError` quand la coupe ne peut pas se recevoir (tout est masqué, durée
        illisible) : l'échec du process, en le disant."""
        from wama.common.utils.port_fields import canonical_port
        port = canonical_port(self.item, port)
        if port not in self.cut_inputs:
            return []
        from wama.common.utils import media_cut
        from wama.common.utils.durations import format_duration
        said = media_cut.card_kept(self.item, port, rank)
        if not said:
            return []
        self.console(f"Entrée coupée : {len(said['kept'])} plage(s) gardée(s), "
                     f"{format_duration(said['kept_duration'])} sur "
                     f"{format_duration(said['duration'])}.")
        return said['kept']

    # ── Les RÉGLAGES DANS LE TEMPS (2026-12-06, `ROUTE §10.7.15` ①) ─────────────────────────
    def setting_track(self, name: str) -> list:
        """Les images clés du réglage `name` — celles de la PHOTO du process en cours
        (`process_pipeline.TRACKS_KEY`), donc d'un réglage qu'il honore dans le temps
        (`ProcessSpec.over_time`) : le process joue exactement la piste qu'il a photographiée. []
        sans piste ; la première lecture le dit dans la console."""
        from wama.common.services.process_pipeline import TRACKS_KEY
        keys = list(((self.snapshot or {}).get(TRACKS_KEY) or {}).get(name) or [])
        said = self.__dict__.setdefault('_tracks_said', set())
        if keys and name not in said:
            said.add(name)
            from wama.common.services.setting_tracks import param_of
            from wama.common.utils.param_schema import _pget
            label = _pget(param_of(self.item._meta.app_label, name), 'label') or name
            self.console(f"« {label} » varie dans le temps : {len(keys)} image(s) clé(s).")
        return keys

    def tracked_settings(self) -> list:
        """Les réglages que le process en cours joue DANS LE TEMPS : ceux dont sa photo porte une
        piste (`process_pipeline.TRACKS_KEY`, seulement des réglages qu'il honore). [] sans piste."""
        from wama.common.services.process_pipeline import TRACKS_KEY
        return [name for name, keys in ((self.snapshot or {}).get(TRACKS_KEY) or {}).items() if keys]

    def _setting_base(self, name: str):
        """La valeur du réglage `name` sur la card (le lecteur commun des déclarations,
        `port_fields.element_value`) et la règle de sa forme : un champ ENTIER du modèle reçoit
        l'entier le plus proche (`setting_tracks.rounded`, la règle de `Math.round`) — un passage
        progressif rend des nombres à virgule."""
        from wama.common.services.setting_tracks import whole
        from wama.common.utils.port_fields import element_value
        from wama.common.utils.setting_tracks import rounded
        return element_value(self.item, name), (
            rounded if whole(self.item, name) else (lambda value: value))

    def setting_at(self, name: str, time: float):
        """La valeur du réglage `name` à l'instant `time` (secondes du MÉDIA SOURCE) : celle de sa
        piste d'images clés (`setting_tracks.value_at`), sinon celle de la card (`_setting_base` :
        un champ entier reçoit un entier)."""
        from wama.common.utils.setting_tracks import value_at
        base, shaped = self._setting_base(name)
        keys = self.setting_track(name)
        if not keys:
            return base
        return shaped(value_at(keys, time, base))

    def setting_slices(self, name: str, start: float, end: float, step: float = None) -> list:
        """Le réglage `name` en TRANCHES `[[début, fin, valeur], …]` sur `[start, end)` — pour un
        process qui l'honore par plages (`setting_tracks.slices`) ; une seule tranche, la valeur de
        la card, sans piste. Un champ entier reçoit des entiers, comme `setting_at`."""
        from wama.common.utils.setting_tracks import SLICE_STEP_S, slices
        base, shaped = self._setting_base(name)
        keys = self.setting_track(name)
        if not keys:
            return [[start, end, base]] if end > start else []
        return [[low, high, shaped(value)]
                for low, high, value in slices(keys, start, end, base, step or SLICE_STEP_S)]

    # ── La MÉMOIRE DU LANCEMENT (2026-10-21, transcriber #2522) ─────────────────────────────
    # Le squelette RE-LIVRE la tâche quand un process change de file (`_hand_over_to`) ou attend
    # une ressource : le process suivant se joue dans un AUTRE worker, dont la mémoire est vide.
    # Mesuré : une transcription distante (Albert, file par défaut) suivie des locuteurs (file
    # GPU) nivelait l'audio DEUX fois (~110 s chacune sur 141 min), et un modèle « auto » se
    # retirait à chaque livraison. Ce qu'un lancement décide pour ses process suivants se garde
    # ici — au cache, sous l'id du lancement — et s'oublie à sa fin RÉELLE (succès, échec, durée
    # max), jamais à une re-livraison. Un FICHIER qu'un process prépare pour le suivant n'y a pas
    # sa place : c'est une sortie de process, déclarée (`ProcessSpec.outputs`) et gardée sur la
    # card — l'audio nivelé du transcriber, qui vivait ici le matin du 2026-10-21 (`keep_file`,
    # retiré le jour même : `REMOVAL_LEDGER`).

    def recall(self, name: str, default=None):
        """Ce qu'une livraison précédente de CE lancement a gardé sous `name`."""
        return launch_facts(self.app_id, self.item.pk, self.launch).get(name, default)

    def remember(self, name: str, value) -> None:
        if not self.launch:
            return                       # hors worker (appel direct) : rien à reprendre
        change_launch(self.app_id, self.item.pk, self.launch,
                      lambda facts: facts.__setitem__(name, value))

    def setting_model(self, field: str) -> str:
        """La clé que le select de modèle `field` de la card vaut pour CE lancement
        (`auto_model.launch_key`) — tirée UNE fois, retenue d'un process à l'autre et d'une
        livraison à l'autre (2026-12-12 : le résumé et la cohérence du transcriber tiraient chacun
        le leur, et pouvaient en tirer deux différents). Lue par le squelette avant de choisir la
        file d'un process, puis par sa glu."""
        memo = self.__dict__.setdefault('_setting_models', {})
        from wama.common.utils.detail_registry import DetailRegistry
        if field not in memo and self.model_key and field == DetailRegistry.engine_field(self.app_id):
            # Le select du modèle de LA CARD : la clé que le squelette a déjà retenue pour le
            # lancement (`model_key=`, le résolveur de l'app) — jamais un second tirage.
            memo[field] = self.model_key
        if field not in memo:
            from wama.common.utils.auto_model import launch_key
            memo[field] = launch_fact(self.app_id, self.item, f'setting_model:{field}',
                                      lambda: launch_key(self.item, self.app_id, field),
                                      launch=self.launch)
        return memo[field]

    def replace_setting_model(self, field: str, key: str) -> None:
        """Le modèle tiré pour le select `field` a ÉCHOUÉ et `key` l'a remplacé
        (`auto_model.play_drawn_model`) : le lancement retient le remplaçant — les étapes suivantes
        le jouent, et l'ordonnanceur de lot regroupe désormais la card sous lui (`ROUTE §10.6` 4.5,
        marche 4 : un repli sort la card de son cycle de lot, et le dit)."""
        from wama.common.utils.detail_registry import DetailRegistry
        self.__dict__.setdefault('_setting_models', {})[field] = key
        if self.model_key and field == DetailRegistry.engine_field(self.app_id):
            self.model_key = key
            self.remember('model_key', key)
        self.remember(f'setting_model:{field}', key)

    def place_model(self, field: str, key: str) -> str:
        """La glu va JOUER `key` pour le select `field` : le lancement le retient, et l'étape passe la
        main si ce modèle change la file qu'elle demande (2026-12-25) — un distant tiré une fois
        l'étape commencée (le type des pages du Reader a changé le tirage) quitte la file GPU ;
        un modèle LOCAL qui remplace un distant en échec y revient, au lieu de charger la carte
        depuis la file par défaut. À appeler juste avant de jouer ; rend la clé.

        Un modèle que ce lancement a déjà REMPLACÉ ne fait plus quitter la carte : une re-livraison
        oublie ce qui vient d'échouer, et un distant et un local en échec se renverraient l'étape sans
        fin. Il se rejoue là où elle est."""
        from wama.common.utils.auto_model import is_auto
        name = f'replaced_models:{field}'
        replaced = self.__dict__.setdefault('_replaced', {}).setdefault(
            field, list(self.recall(name) or []))
        known = key in replaced
        kept = self.setting_model(field)
        if key and kept != key:
            if kept and not is_auto(kept) and kept not in replaced:
                replaced.append(kept)
                self.remember(name, list(replaced))
            self.replace_setting_model(field, key)
        if self.change_queue is not None:
            self.change_queue(may_leave=not known)
        return key

    def output_place(self, ext: str, *, nature: str = '', model: str = '',
                     source_name: str = '', folder: str = 'output', index: int = None,
                     total: int = 1, card_id: bool = True) -> tuple:
        """(chemin relatif à MEDIA_ROOT, chemin absolu) d'une SORTIE de cette card — le geste d'un
        process qui écrit un fichier déclaré dans ses `outputs` : le dossier de sortie de l'app au
        domicile de l'utilisateur (`app_media_dir`, créé), le nom par la règle commune
        (`compose_output_name` : `nature` quand la sortie n'est pas celle de l'app — `score`,
        `audio` —, `model` le nom du modèle qui l'a rendue). Le chemin relatif est ce que la glu
        rend dans `fields` et `output_ref`. `ext` vide : celle de `source_name`.

        Les variantes que les glues écrivaient à la main (relevé du 2026-10-22, en les portant) :
        `folder` — le sous-dossier de la sortie quand l'app en range plusieurs natures
        (`output/media` et `output/audio` de l'enhancer, `output/image` et `output/video` de
        l'imager) ; `index`/`total` — une série de fichiers pour une card (les images de l'imager) ;
        `card_id=False` — la famille FICHIER sans l'identifiant de la card, quand la souche d'une
        entrée déposée suffit à l'unicité (l'enhancer : ses noms ne changent pas au portage).

        Écrit dans le composer (`_output_place`, 2026-10-02) et recopié par chaque glu qui range
        un fichier ; porté ici le 2026-10-21, quand la préparation audio du transcriber en devenait
        une de plus. `ctx.app_id`, jamais un label en dur : une jumelle a le sien."""
        import os
        from django.conf import settings
        from wama.common.utils.app_modes import surface_app
        from wama.common.utils.media_paths import app_media_dir
        from wama.common.utils.output_naming import compose_output_name
        # Le dossier et le nom sont ceux de l'APP : la sortie d'un domaine à modèle propre
        # (`enhancer.audio`) se range à côté de son entrée (`enhancer/output/audio/`, D1 du 2026-12-14).
        app = surface_app(self.app_id)
        rel_dir = app_media_dir(app, self.user_id, folder)
        abs_dir = os.path.join(settings.MEDIA_ROOT, rel_dir)
        os.makedirs(abs_dir, exist_ok=True)
        name = compose_output_name(app=app, model=model, ext=ext, nature=nature,
                                   source_name=source_name,
                                   item_id=self.item.pk if card_id else None,
                                   index=index, total=total)
        # Une version POINTE ce fichier (`revisions.link_files`) : la relance prend un autre nom, au lieu de
        # le réécrire sous elle.
        from wama.common.services.revisions import points_at
        if points_at(self.item, f'{rel_dir}/{name}'):
            from django.core.files.storage import default_storage
            name = os.path.basename(default_storage.get_available_name(f'{rel_dir}/{name}'))
        return f'{rel_dir}/{name}', os.path.join(abs_dir, name)

    def ensure_model(self, model_key: str, room: bool = True, named: bool = True) -> str:
        """Le modèle que la glu va employer est-il installé ? Sinon la ROUTE l'installe, la card
        le dit et la tâche attend (`model_readiness.ensure_installed`, décision de Fabien du
        2026-10-16) — le geste de la glu qui tire un modèle autre que celui de la card (un
        process d'un pipeline, un modèle secondaire), au moment où elle connaît sa clé. Rend la
        clé, pour s'écrire en ligne : `key = ctx.ensure_model(asr_key(item))`.

        `room=False` (2026-12-13) : installé et nommé à la ligne du process, sans attendre sa place
        sur la carte — un modèle de langage local, servi par Ollama hors du worker (`ROUTE §10.6`,
        bloc du 2026-12-12, point 6 ; `llm_utils.card_llm_choice`).

        `named=False` (2026-12-30) : installé, sans être nommé parmi les modèles de l'étape — la sonde
        qui écoute les langues avant une transcription n'est ni ce qui la joue, ni ce qu'on accuse
        quand elle échoue (`_failure`), ni ce pour quoi on refait de la place (`_retry_with_room`)."""
        from wama.common.utils.model_readiness import ensure_installed
        ensure_installed(model_key, user=getattr(self.item, 'user', None), console=self.console,
                         redelivered=self.redelivered)
        if named and model_key and model_key not in self.step_models:
            self.step_models.append(model_key)
        # La place de CE modèle, pour un process qui n'emploie pas celui de la card (2026-12-10,
        # lot #3871) : il attendait la place du modèle de la card — la cohérence attendait 11,6 Go
        # pour Whisper, que le LLM qu'elle emploie tenait lui-même. Un modèle distant n'en demande pas.
        if room and self.await_vram is not None and model_key:
            from wama.model_manager.services.cloud_models import is_cloud_key
            if not is_cloud_key(model_key):
                self.await_vram(_vram_need(self.item, None, model_key, self) or 0.0, model_key)
        return model_key

    def enter_step(self, step, start_pct: float, end_pct: float) -> None:
        """Le squelette entre dans un process d'un pipeline : la glu continue d'annoncer 0-100
        pour SON travail, la card reçoit la part de barre qui lui revient."""
        self.step = step
        self._window = (float(start_pct), float(end_pct))
        self.step_models = []
        self.unusual_pace = False

    def learnable(self, res) -> dict:
        """Le retour d'une glu, sans son ETA quand sa durée ne s'apprend pas (`unusual_pace`) — ici comme
        dans le service d'un environnement."""
        res = res or {}
        return {**res, 'eta': None} if self.unusual_pace and res.get('eta') else res

    def reset_progress(self) -> None:
        """Barre de la CARD remise à zéro (un échec relançable) — hors de toute part de process :
        `progress(0)` dans un pipeline ne ramène qu'au début du process en cours."""
        self._window = (0.0, 100.0)
        self.progress(0)

    def check_current(self, force: bool = False) -> None:
        """Lève `LaunchSuperseded` si l'élément a quitté ce lancement (arrêté, relancé) — au plus
        toutes les `CURRENT_CHECK_S` secondes, sauf `force`. Appelé par la progression, donc au
        rythme de chaque glu, et par le squelette avant chaque process et avant le succès."""
        now = time.monotonic()
        if not force and self._checked_at and now - self._checked_at < CURRENT_CHECK_S:
            return
        self._checked_at = now
        if not self._seen and self.launch:
            # Une RE-LIVRAISON reprend ce que la livraison précédente avait vu : sans cela, la
            # tâche d'une relance, posée pendant l'attente, ne prouverait rien au worker suivant.
            self._seen = dict(self.recall('current_seen') or {})
        before = dict(self._seen)
        superseded = _superseded(self._model, self.item.pk, self.launch, self._seen)
        if self._seen != before:
            self.remember('current_seen', dict(self._seen))
        if superseded:
            raise LaunchSuperseded()

    def compute_wait(self):
        """Le `on_wait` du process en cours, pour un calcul qui attend une place sur le processeur
        (`resource_governor.cpu_place`) : sa ligne le dit (`process_runs.follow_wait`), la console
        aussi, et un lancement arrêté ou remplacé cesse d'attendre (`check_current`)."""
        from wama.common.services import process_runs

        def said(waiting: bool) -> None:
            self.console("Le serveur ne peut pas prendre un calcul de plus (processeur ou mémoire) : "
                         "le traitement attend son tour."
                         if waiting else "Une place de calcul s'est libérée : le traitement reprend.",
                         level='info')

        follow = process_runs.follow_wait(self.item, self.step or process_runs.MAIN_NODE,
                                          task_id=self.launch, on_change=said)

        def on_wait(waiting: bool) -> None:
            self.check_current()
            follow(waiting)

        return on_wait

    def progress(self, pct: int, msg: str = None) -> None:
        self.check_current()
        self.last_pct = pct
        if self._window != (0.0, 100.0):
            low, high = self._window
            pct = low + (high - low) * max(0.0, min(100.0, float(pct))) / 100.0
        if self._progress_fn is not None:
            self._progress_fn(self.item, pct, msg or '')
            return
        pct = max(0, min(100, int(pct)))
        cache.set(f"{self.app_id}_progress_{self.item.pk}", pct, timeout=3600)
        if _has_field(self._model, 'progress'):
            self._model.objects.filter(pk=self.item.pk).update(progress=pct)

    def console(self, message: str, level: str = None) -> None:
        try:
            if level is None:
                bas = message.lower()
                if any(w in bas for w in ('error', 'failed', 'erreur', '✗')):
                    level = 'error'
                elif any(w in bas for w in ('warning', 'attention')):
                    level = 'warning'
                else:
                    level = 'info'
            from wama.common.utils.console_utils import line_address, push_console_line
            push_console_line(self.user_id, message, level=level,
                              app=line_address(self.app_id)[0])
        except Exception:
            pass


def _signal(item, app_id: str, signal: str, model_keys=None, detail=None):
    """Signal d'exécution, best-effort — comme `_notify`, il ne doit jamais faire échouer une
    tâche qui a par ailleurs abouti. Rend la ligne écrite (ou None) : la révision s'y rattache."""
    try:
        from wama.common.services.run_outcome import record
        return record(app_id, item, signal, model_keys=model_keys, detail=detail)
    except Exception:
        return None


def _executed_models(res: dict, ctx, spec, pipeline, card_model) -> list:
    """Les modèles qu'un process JOUÉ a employés, par la règle de sa LIGNE (`_line_models`) — et, pour
    une app sans pipeline, ceux que sa glu renvoie, sinon le modèle de la card ; aucun pour une passe
    SANS modèle (`no_model`). Le signal d'une card en dérive des deux côtés (seconde relecture à neuf
    du 2026-12-25) : une réussite nomme l'UNION des modèles de ses process joués, un échec ceux du
    process qui a échoué — le taux d'échec d'un modèle (`run_outcome.failure_counts`) compte ainsi
    chaque exécution où il a servi, et ne lui impute que l'échec de SON process. Avant, une réussite
    sans déclaration nommait le modèle de la card même quand la passe l'avait évité (le texte natif
    d'un PDF), et un échec nommait aussi les modèles des process déjà rendus."""
    if res.get('no_model'):
        return []
    if spec is None or pipeline is None:
        # Sans modèle de card donné au squelette, ce que la glu a chargé (`ensure_model`) — la règle
        # de l'échec (`_failure`), des deux côtés (troisième relecture à neuf).
        return list(res.get('models') or []) or ([card_model] if card_model else
                                                 [k for k in (getattr(ctx, 'step_models', None) or []) if k][:1])
    return _line_models(res, ctx, spec, pipeline, card_model)


def _failure(ctx, kind: str, message: str) -> tuple:
    """`(modèles, détail)` du signal `echec` d'une card : les modèles du process EN ÉCHEC, par la
    règle d'une ligne (`_executed_models`) — ceux que sa glu a chargés s'il n'emploie PAS le modèle de
    la card, sinon le modèle de la card (un modèle secondaire chargé par un process qui l'emploie ne
    le remplace pas, `_step_models`) — et la CLASSE de l'échec (`process_supervision.failure_class` :
    passagère, défaut de route, indéterminée). Décision 2 de Fabien (2026-12-25) : « conserver la
    connaissance des échecs pour ajouter une mesure de nombre d'échecs des modèles ».

    Une app qui ne donne pas le modèle de sa card au squelette (le Reader : sa glu le nomme par
    `ensure_model`) : celui que le process a chargé, comme sa réussite le nomme. Les modèles des
    process DÉJÀ rendus vont en `servis` : ils ont servi sans faute — le taux d'échec compte leur
    exécution, pas cet échec (troisième relecture à neuf, 2026-12-26)."""
    card_model = getattr(ctx, 'model_key', '') or ''
    loaded = [k for k in (getattr(ctx, 'step_models', None) or []) if k]
    if getattr(ctx, 'step_uses_card_model', True):
        models = [card_model] if card_model else loaded[:1]
    else:
        models = loaded
    served = [k for k in (getattr(ctx, 'served', None) or []) if k and k not in models]
    try:
        from wama.common.services.process_supervision import failure_class
        cause = failure_class(message)
    except Exception:
        cause = ''
    # Le LANCEMENT en échec : la reprise d'un lot ne relance que l'échec du lancement EN COURS de la
    # card (`batch_plan._failure_class_of`) — jamais un échec ancien d'une card arrêtée depuis.
    return models or None, {'erreur': kind or (message or '')[:200], 'classe': cause,
                            'lancement': getattr(ctx, 'launch', '') or '',
                            **({'servis': served} if served else {})}


def _revision(model, item_id: int, app_id: str, outcome, res: dict, measures=None) -> None:
    """Révision de l'élément au succès (marche 8a, `WAMA_COLLABORATION §7.1`), best-effort.
    L'élément est RELU : les champs de résultat viennent d'être écrits par `update()` — ou par la
    glu elle-même —, que l'instance chargée au départ ne voit pas."""
    try:
        from wama.common.services.revisions import record_revision, result_fields
        fresh = model.objects.filter(pk=item_id).first()
        if fresh is not None:
            # Les sorties = le RÉSULTAT (reste 1, 2026-12-01) : ce que l'app déclare comme tel et
            # ce que la glu a écrit qui porte un contenu — jamais une date (`finished_at`) ni une
            # entrée ; plus l'empreinte que chaque process a déclarée de sa sortie. Une TRACE : le
            # contenu ne se garde que si l'utilisateur le demande (`keep_version`, 2026-12-03).
            outputs = result_fields(app_id, fresh, res.get('fields'))
            record_revision(app_id, fresh, outcome=outcome, model_keys=res.get('models'),
                            instruction=res.get('instruction') or '',
                            output_fields=outputs, fingerprints=res.get('fingerprints'),
                            measures=measures, working=True)
    except Exception:
        pass


def _set_aside_outputs(app_id: str, item, spec) -> None:
    """Les sorties que l'étape `spec` déclare (`ProcessSpec.outputs`) — toutes celles de la card pour une
    app sans pipeline — mises de côté quand autre chose les pointe (`set_aside_shared`). Best-effort :
    ne fait jamais échouer l'étape ; l'instance chargée suit les chemins déplacés."""
    try:
        from wama.common.services.revisions import KEPT_FIELD, _result_names
        from wama.common.utils.queue_duplication import set_aside_shared
        # Tout champ où la card peut porter un résultat (déclaré, produit par un process, noté par une
        # version) : une glu peut en réécrire un que l'app ne NOMME pas résultat (`result_fields` ne
        # garde que ceux-là, et remplis). Seul ce qu'une autre ligne désigne bouge.
        fields = (tuple(spec.outputs) if spec is not None else _result_names(app_id, item))
        if set_aside_shared(item, fields):
            # Les liens ont suivi EN BASE (`repoint`) : le champ de la card, et ses versions gardées
            # (`kept_outputs`), qu'une instance restée périmée écraserait au prochain `save()`.
            columns = {f.name for f in item._meta.concrete_fields}
            item.refresh_from_db(fields=[n for n in (*fields, KEPT_FIELD) if n in columns])
    except Exception:
        logger.warning("[%s] item #%s : sorties pointées non mises de côté", app_id,
                       getattr(item, 'pk', '?'), exc_info=True)


def _bring_outputs_home(item, spec) -> None:
    """La version d'une personne désigne les résultats de l'originale (`services/forks.py`) : ceux que l'étape `spec` va
    réécrire sont d'abord copiés chez elle (la « Sortie » le fait elle-même, `output_process.own_sources`). Un échec ARRÊTE l'étape : elle écrirait sur le fichier d'un autre."""
    from wama.common.services.revisions import _result_names
    from wama.common.utils.queue_duplication import bring_home
    names = set(spec.outputs if spec is not None else _result_names(item._meta.app_label, item))
    fields = [f.name for f in item._meta.concrete_fields if f.name in names]
    if bring_home(item, fields):
        item.refresh_from_db(fields=fields)


def _place_outputs(model, item_id: int) -> None:
    """Demande le dépôt des sorties auprès du fichier d'entrée, quand la card vient d'un dossier
    connecté qui le demande (`output_placement`, 2026-12-02) — toutes les apps du squelette.
    Best-effort : la card est déjà réussie."""
    try:
        from wama.common.services.output_placement import request_placement
        fresh = model.objects.filter(pk=item_id).first()
        if fresh is not None:
            request_placement(fresh)
    except Exception:
        pass


def _notify(item, label: str, nom: str, ok: bool, detail: str = None, *, app_id: str = '') -> None:
    # La fin de tâche COMMUNE (propriétaire : e-mail + dans WAMA ; collaborateurs, E3) — `app_id`
    # fait désigner l'élément par la notification, que relève la passerelle de canaux.
    try:
        from wama.common.utils.notifications import notify_job_end
        notify_job_end(item, app_id, label, nom, ok, detail=detail or '')
    except Exception:
        pass


def _item_label(item, item_id: int) -> str:
    """Nom lisible de l'item pour console/notification — conventions de nommage du spine
    (converter: input_filename, reader: filename, composer/synthesizer: title), repli #id."""
    for attr in ('input_filename', 'filename', 'title', 'name'):
        v = getattr(item, attr, None)
        if v:
            return str(v)
    return f"#{item_id}"


#: Délai entre deux re-livraisons d'un item qui attend des ressources. L'attente elle-même est
#: ILLIMITÉE depuis le 2026-09-20 (décision Fabien : la tâche se lancera quand les ressources
#: seront là ; ce qui ne tiendra JAMAIS est refusé d'emblée, ce n'est pas une attente). Le
#: plafond « 40 × 45 s ≈ 30 min puis échec » d'avant est retiré : il rendait un échec pour une
#: charge durable légitime, alors que la durée max porte sur UN traitement, pas sur l'attente.
DIFFEREMENT_DELAI_S = 45
#: ⚠ « Sans plafond » ne s'écrit PAS `max_retries=None` dans `task.retry()` : pour Celery, `None`
#: en argument veut dire « le défaut de la tâche » — 3 (`celery/app/task.py:720`, `max_retries = 3`
#: à la classe). Mesuré le 2026-10-02 sur la 1ʳᵉ vraie attente (composer #282) : à la 3ᵉ
#: re-livraison, `MaxRetriesExceededError`, et l'élément est resté « en attente de ressources »
#: sans tâche, pour toujours. L'attente illimitée se dit par un plafond que personne n'atteint.
WAIT_RETRIES_UNLIMITED = 10 ** 9


class TaskTimeLimitExceeded(BaseException):
    """Une étape a dépassé sa durée max (`resource_governor.TaskTimeRule`) : elle semble bloquée.
    `limit_s` : le temps qu'on lui a laissé (chargements de modèle non comptés) ; `expected_s` : ce
    qu'elle devait durer, ou None quand sa durée n'avait encore jamais été mesurée ; `loading` : c'est
    un CHARGEMENT de modèle qui ne finissait pas (jugé sur la durée apprise de ce chargement).

    Une `BaseException` (revérification du 2026-12-23) : c'est un ARRÊT, comme une interruption — un
    `except Exception` de passage (une glu, une écriture protégée, un relais) l'aurait avalé, et
    l'étape aurait continué sans garde jusqu'à la suivante. Le squelette l'attrape par son nom."""

    def __init__(self, limit_s: float, expected_s: float | None = None, loading: bool = False):
        super().__init__(limit_s)
        self.limit_s = float(limit_s or 0)
        self.expected_s = float(expected_s) if expected_s else None
        self.loading = bool(loading)

    def message(self) -> str:
        """Ce que la card dit de l'arrêt : pourquoi on l'a jugée bloquée, et quoi faire."""
        from wama.common.utils.durations import format_elapsed
        waited = format_elapsed(self.limit_s)
        expected = format_elapsed(self.expected_s) or '1 s' if self.expected_s else None
        if self.loading:
            why = (f"le chargement du modèle durait encore après {waited}, pour {expected} d'habitude"
                   if expected else
                   f"le chargement du modèle durait encore après {waited} (jamais mesuré)")
            return (f"Traitement arrêté, il semblait bloqué : {why}. "
                    f"Relancer ; la règle se règle sur la page « Seuils et limites ».")
        if expected:
            why = f"toujours en cours après {waited} de travail, pour {expected} prévues"
        else:
            why = (f"toujours en cours après {waited} de travail (durée de ce traitement encore "
                   f"jamais mesurée)")
        return (f"Traitement arrêté, il semblait bloqué : {why}, chargement du modèle non compté. "
                f"Relancer ; la règle se règle sur la page « Seuils et limites ».")


class ServiceNotReady(Exception):
    """Ce dont le traitement DÉPEND n'est pas encore prêt — un service qui charge (le service TTS
    à son démarrage) : ce n'est pas un échec. La glue la lève, le squelette rend le worker et
    RE-LIVRE la tâche après `countdown` secondes, `max_attempts` fois au plus ; la card reste
    « en cours » et dit qu'elle attend. Au-delà : échec DIT (`gave_up`).

    Extrait le 2026-10-03 (P6) : synthesizer et avatarizer tenaient chacun cette politique
    (60 × 10 s) à la main autour de `self.retry()` — et avec `exc=` passé à `retry`, Celery
    relève l'exception d'ORIGINE à l'épuisement, pas `MaxRetriesExceededError` : la branche
    « abandon » n'était jamais prise, l'élément restait « en cours » pour toujours.

    `room_gb` : ce qui a manqué est de la PLACE sur la carte, autant de Go en plus du besoin connu — le
    lancement la retient (`OOM_ROOM`) et la tâche ne repart qu'avec elle, UNE fois par process, comme
    après une carte épuisée (`_retry_with_room`)."""

    def __init__(self, message: str, *, countdown: int = 10, max_attempts: int = 60,
                 gave_up: str = '', room_gb: float = 0.0):
        super().__init__(message)
        self.countdown = int(countdown)
        self.max_attempts = int(max_attempts)
        self.gave_up = gave_up
        self.room_gb = float(room_gb or 0.0)

    def abandon_message(self) -> str:
        """Ce que dit l'échec quand l'attente s'épuise — le squelette et `redeliver_later`."""
        return self.gave_up or f"{self} : abandon après {self.max_attempts} tentatives."


def redeliver_later(task, wait: ServiceNotReady):
    """HORS squelette (une tâche Celery qui n'est pas celle d'une card : nœud du studio, analyse du
    cam_analyzer) : la politique du squelette — la tâche est re-livrée après `wait.countdown`, et
    l'attente épuisée échoue en DISANT pourquoi (`abandon_message`).

    Extrait le 2026-10-18 (revérification) : studio et cam_analyzer recopiaient
    `raise task.retry(...)` autour de `ServiceNotReady`, sans la branche d'abandon — l'échec disait
    alors « Can't retry <tâche>[…] » (`MaxRetriesExceededError`), jamais le motif."""
    from celery.exceptions import MaxRetriesExceededError
    try:
        raise task.retry(countdown=wait.countdown, max_retries=wait.max_attempts)
    except MaxRetriesExceededError:
        raise RuntimeError(wait.abandon_message()) from None


def _grant_honoured(grant, item) -> bool:
    """Un accord de libération vaut s'il vient du PROPRIÉTAIRE de l'item ou d'un admin — le
    gouverneur enregistre qui a accordé, le squelette (qui connaît l'item) tranche."""
    uid = (grant or {}).get('user')
    if uid is None:
        return False
    if uid == getattr(item, 'user_id', None):
        return True
    try:
        from django.contrib.auth import get_user_model
        from wama.accounts.permissions import is_admin_tier
        # « un admin » = le NIVEAU du profil (2026-10-21) — il lisait le drapeau `is_staff`.
        user = get_user_model().objects.filter(pk=uid).first()
        return user is not None and is_admin_tier(user)
    except Exception:
        return False


#: Durée de vie de la mémoire d'un lancement au cache — elle se retire à sa fin réelle ; la durée
#: ne sert qu'au lancement interrompu sans fin (worker tué), que le suivant nettoie aussi.
LAUNCH_TTL_S = 24 * 3600
#: Ce que la mémoire d'un lancement compte des ATTENTES d'un service (`ServiceNotReady`) : la borne
#: `max_attempts` se lit sur elles seules.
SERVICE_WAITS = 'service_waits'


def _launch_key(app_id: str, item_id) -> str:
    return f"wama:launch:{app_id}:{item_id}"


#: Une modification de la mémoire d'un lancement se fait SEULE (`change_launch`) : son verrou vit
#: au plus `LAUNCH_LOCK_S`, et l'attendre au plus `LAUNCH_LOCK_WAIT_S`.
LAUNCH_LOCK_S = 5
LAUNCH_LOCK_WAIT_S = 2.0


def launch_facts(app_id: str, item_id, launch: str) -> dict:
    """Les faits que le lancement `launch` (l'id de sa tâche) d'un élément a gardés — {} sans
    lancement, ou quand la mémoire est celle d'un AUTRE lancement. LA lecture de la mémoire d'un
    lancement : le squelette (`TaskContext.recall`), le tirage retenu (`launch_fact`) et
    l'ordonnanceur de lot la lisent ici."""
    entry = cache.get(_launch_key(app_id, item_id)) or {}
    return dict(entry.get('facts') or {}) if launch and entry.get('task') == launch else {}


def open_launch(app_id: str, item_id) -> tuple:
    """`(lancement, faits)` de la mémoire OUVERTE d'un élément, quel que soit ce lancement —
    `('', {})` sans mémoire. Pour qui ne connaît pas le lancement de la card (l'ordonnanceur qui
    réveille une card qui a cédé : sa cession est gardée sous le lancement qui l'a écrite)."""
    entry = cache.get(_launch_key(app_id, item_id)) or {}
    return (entry.get('task') or '', dict(entry.get('facts') or {})) if entry else ('', {})


def prolong_launch(app_id: str, item_id) -> None:
    """La mémoire du lancement d'un élément vit `LAUNCH_TTL_S` de plus — l'ordonnanceur la
    prolonge à chaque issue du lot : un lot plus long que ce délai ne la perd pas."""
    cache.touch(_launch_key(app_id, item_id), LAUNCH_TTL_S)


def change_launch(app_id: str, item_id, launch: str, change):
    """Modifie les faits du lancement `launch` d'un élément : `change(faits)` les change EN PLACE
    et rend ce que l'appelant doit en savoir ; la mémoire d'un autre lancement est remplacée. Une
    modification à la fois par élément (2026-12-13, revérification de la marche 3b) : la card, sa
    glu et l'ordonnanceur de lot qui pré-tire son modèle écrivent la MÊME entrée depuis plusieurs
    workers — relire puis réécrire l'entrée entière laissait le second écrivain effacer le fait du
    premier. Un verrou qui ne vient pas à temps (Redis bloqué, verrou orphelin) n'arrête pas la
    tâche : la modification se fait alors sans lui, et le journal le dit. Sans lancement, rien."""
    if not launch:
        return None
    from wama.common.utils.cache_entry import one_writer
    key = _launch_key(app_id, item_id)
    # Le verrou commun d'une entrée relue puis réécrite ; sa clé reste `<clé>:lock` (celle que
    # tiennent les workers en service).
    with one_writer(key, lock=f'{key}:lock', wait_s=LAUNCH_LOCK_WAIT_S, hold_s=LAUNCH_LOCK_S,
                    what=f'[{app_id}] mémoire du lancement #{item_id}'):
        entry = cache.get(key) or {}
        facts = dict(entry.get('facts') or {}) if entry.get('task') == launch else {}
        said = change(facts)
        cache.set(key, {'task': launch, 'facts': facts}, timeout=LAUNCH_TTL_S)
        return said


def _close_launch(app_id: str, item_id, launch: str = None) -> None:
    """Fin d'un lancement : sa mémoire s'oublie. `launch` : ne fermer que CE lancement (une tâche
    finissante ne ferme jamais celle d'un lancement plus récent) ; None : quel qu'il soit (le
    reste d'un lancement interrompu)."""
    key = _launch_key(app_id, item_id)
    entry = cache.get(key) or {}
    if not entry or (launch is not None and entry.get('task') != launch):
        return
    cache.delete(key)


def launch_model_key(model_key, card, app_id: str = ''):
    """La clé que le résolveur DÉCLARÉ par l'app (`run_item_task(model_key=…)` : une chaîne, ou un
    callable qui la tire de la card) rend pour `card` — None quand il ne sait pas la lire."""
    try:
        return model_key(card) if callable(model_key) else str(model_key)
    except Exception as exc:
        logger.debug('[%s] clé de modèle illisible : %s', app_id, exc)
        return None


def launch_fact(app_id: str, card, name: str, draw, launch: str = None):
    """Ce que le lancement OUVERT de `card` a retenu sous `name` ; sinon `draw()`, retenu pour lui
    — UN tirage par lancement, quel que soit celui qui le demande le premier : la card elle-même
    (le squelette, sa glu) ou l'ordonnanceur de lot, qui doit connaître le modèle de chaque card
    AVANT de grouper leurs étapes (`ROUTE §10.6` 4.5, marche 3b). `launch` : l'identité du
    lancement (la tâche) ; par défaut celle que la card porte (`task_id`). Sans lancement, rien
    n'est retenu. Le premier qui écrit gagne (`change_launch`, une modification à la fois) : un
    tirage concurrent rend le retenu. None, ou une valeur vide, ne se retient pas."""
    launch = (getattr(card, 'task_id', '') or '') if launch is None else launch
    facts = launch_facts(app_id, card.pk, launch)
    if name in facts:
        return facts[name]
    value = draw()
    if launch and value:
        return change_launch(app_id, card.pk, launch, lambda kept: kept.setdefault(name, value))
    return value


class _StepRefused(Exception):
    """Le modèle qu'une glu va charger ne tiendra JAMAIS sur la carte : le refus est déjà écrit et
    dit (`_differer_faute_de_vram`, cas (a)) — la tâche s'arrête sans autre trace."""


class _HandOver(Exception):
    """La tâche se RE-LIVRE (`task.retry`) : attente de VRAM, ou process suivant sur une autre file.
    Porte le signal de Celery jusqu'à la sortie du squelette — sans quoi le filet « une exception
    = FAILURE » le prendrait pour un échec du process."""

    def __init__(self, signal):
        super().__init__(str(signal))
        self.signal = signal


#: Ce qui sort d'une glu sans être un ÉCHEC du modèle qu'elle jouait : une attente (un service, la
#: place sur la carte, le passage sur l'autre file), un refus déjà écrit, la durée max.
WAITS = (ServiceNotReady, TaskTimeLimitExceeded, _HandOver, _StepRefused)


def _retry(task, **options):
    """`task.retry(...)`, levé ENVELOPPÉ (`_HandOver`) — le signal de Celery traverse la boucle
    des process sans être compté comme un échec."""
    try:
        raise task.retry(**options)
    except _HandOver:
        raise
    except Exception as signal:
        raise _HandOver(signal) from None


def queue_of(spec, gpu: bool = None) -> str | None:
    """La FILE Celery où se joue ce process : la file GPU pour un process qui sollicite la carte
    (`ProcessSpec.gpu`), la file par défaut sinon (2026-10-14, décision de Fabien : une conversion
    CPU ne réserve pas la file GPU, un post-traitement IA ne la contourne pas). None pour une glu
    sans déclaration (`spec` None, app à un seul process sans pipeline) : rien ne se déplace.
    `gpu` : ce que le squelette a décidé pour CE lancement (`_holds_the_card`) — le drapeau
    déclaré sinon."""
    if spec is None:
        return None
    from django.conf import settings
    from wama.common.services.global_queue import GPU_QUEUE
    gpu = spec.gpu if gpu is None else gpu
    return GPU_QUEUE if gpu else getattr(settings, 'CELERY_TASK_DEFAULT_QUEUE', 'default')


def _holds_the_card(spec, card_remote: bool) -> bool:
    """CE process tient-il la carte, pour CE lancement ? Le drapeau déclaré (`ProcessSpec.gpu` ;
    une glu sans déclaration compte GPU), sauf quand il emploie le modèle de la card
    (`card_model` — une glu sans déclaration l'emploie par définition) et que ce modèle a été
    tiré DISTANT (`ROADMAP §8d` étape 4, décision de Fabien du 2026-10-14 : « si la tâche est
    prévue en distant, il ne faut pas réserver de créneau »)."""
    declared = spec is None or spec.gpu
    uses_card_model = spec is None or spec.card_model
    return declared and not (uses_card_model and card_remote)


def _plays_remote(pipeline, spec, ctx) -> bool:
    """Une étape qui n'emploie PAS le modèle de la card ne tient pas la carte quand chaque select de
    modèle DISTANT qu'elle lit (`_remote_selects`) désigne, pour CE lancement, un modèle DISTANT
    (`ctx.setting_model` : une clé posée, ou le distant tiré pour le compte) — la règle de
    `card_model` (« si la tâche est prévue en distant, il ne faut pas réserver de créneau »,
    Fabien, 2026-10-14) étendue aux autres selects le 2026-12-12 : un résumé confié à un modèle
    distant occupait encore la file GPU. L'étape qui DÉCLARE ses modèles (`ProcessSpec.launch_models`,
    2026-12-25) les donne elle-même, tirés pour ce lancement : ceux dont « auto » ne se tranche
    qu'avec elle. Sans select lu, ou un « auto » que rien ne tire avant l'appel : la règle d'avant
    (le drapeau déclaré)."""
    try:
        from wama.model_manager.services.cloud_models import is_cloud_key
        if spec.launch_models:
            from wama.common.catalog.function_catalog import resolve_impl
            declared = (resolve_impl(spec.launch_models) if isinstance(spec.launch_models, str)
                        else spec.launch_models)
            keys = list(declared(ctx.item, ctx))
        else:
            keys = [_model_before_the_step(pipeline.app, field, ctx)
                    for field in _remote_selects(pipeline, spec)]
        return bool(keys) and all(is_cloud_key(key) for key in keys)
    except Exception:
        logger.debug('[%s] modèle de l\'étape %s illisible avant l\'appel', ctx.app_id, spec.key,
                     exc_info=True)
        return False


def _model_before_the_step(app_id: str, field: str, ctx) -> str:
    """Ce que le select `field` vaut quand on choisit la file : le modèle retenu pour ce lancement — ou,
    s'il attend un DÉTECTEUR (`detected_by`, le type des pages), le tirage sans lui (2026-12-25)."""
    from wama.common.utils import auto_model
    key = ctx.setting_model(field)
    if auto_model.is_auto(key) and auto_model.awaits_detection(app_id, field, ctx.item):
        return auto_model.choice_before_detection(app_id, field, ctx.item, ctx)
    return key


def _remote_selects(pipeline, spec) -> list:
    """Les selects de modèle d'une étape qui peuvent désigner un DISTANT (`options_cloud`). Les autres
    — le classifieur de pages du Reader, le modèle de langue du transcriber — sont des aides locales
    qui tournent sur le processeur : ils ne disent pas où l'étape se joue."""
    from wama.common.utils.auto_model import catalog_fields
    opened = {f.get('name') for f in catalog_fields(pipeline.app) if f.get('options_cloud')}
    return [name for name in pipeline.model_settings(spec) if name in opened]


def _step_needs_the_card(pipeline, spec, ctx, card_remote: bool) -> bool:
    """CETTE étape tient-elle la carte, pour CE lancement ? Le modèle de la card que le squelette a
    retenu tranche pour l'étape qui l'emploie (`_holds_the_card`) ; pour toute autre — et pour une
    app qui ne le nomme pas au squelette (Describer, Reader : chaque étape lit le sien) — ce sont les
    selects qu'elle lit (`_plays_remote`). Jusqu'au 2026-12-25 cette seconde règle ne valait que hors
    du modèle de la card : un document décrit par un distant occupait la file GPU."""
    if not _holds_the_card(spec, card_remote):
        return False
    if spec is None or pipeline is None:
        return True
    if ctx.model_key and pipeline.employs_card_model(spec):
        return True
    return not _plays_remote(pipeline, spec, ctx)


def _may_play_remote(pipeline, spec, item) -> bool:
    """L'étape POURRAIT-elle se jouer à distance — sans rien tirer : un select qu'elle lit désigne un
    distant, ou reste « auto » quand le compte de la card ouvre des distants à ce tirage (d'emblée,
    ou quand WAMA est saturé). Un « auto » qui attend un DÉTECTEUR aussi (2026-12-25) : le détecteur
    regarde à distance quand la lecture s'y fera (`auto_model.choice_before_detection`)."""
    from wama.common.utils import auto_model
    from wama.model_manager.services.cloud_models import is_cloud_key
    owner = getattr(item, 'user', None)
    for field in _remote_selects(pipeline, spec):
        value = getattr(item, field, '') or auto_model.AUTO
        if not auto_model.is_auto(value):
            if is_cloud_key(value):
                return True
            continue
        if auto_model.opens_remote(pipeline.app, owner, field):
            return True
    return False


def send_options(item, process: str = '') -> dict:
    """Les options d'ENVOI de la tâche d'une card (▶, lot, étape) : le palier de son compte
    (`resource_governor.requester_options`), et sa FILE quand elle n'a pas à attendre la carte.

    2026-12-25 (Fabien : « l'auto sur du distant, ça ne doit pas attendre en file ») : la route d'une
    app envoie TOUT sur la file GPU, et le squelette n'y découvrait un modèle distant qu'une fois son
    tour venu. Une tâche dont une étape pourrait se jouer à distance part donc sur la file par
    défaut : le squelette y TIRE le modèle — jamais dans la requête du clic, un tirage a pris de 0,1 à
    25 s — et ne la passe à la file GPU que si le modèle est local (`_hand_over_to`). Rien ne change
    pour un compte sans distant. Une première étape locale part sur la file GPU, comme avant."""
    from wama.common.services.process_pipeline import pipeline_of
    from wama.common.services.resource_governor import requester_options
    options = requester_options(item)
    try:
        pipeline = pipeline_of(item)
        if pipeline is None:
            return options
        steps = pipeline.steps_to_run(item, pipeline.requested_model(item), only=process or None)
        remote = [spec for spec in steps if spec.gpu and _may_play_remote(pipeline, spec, item)]
        if remote and (not steps[0].gpu or steps[0] in remote):
            options = {**options, 'queue': queue_of(steps[0], gpu=False)}
    except Exception:            # une file n'est jamais une raison de refuser un lancement
        logger.warning('[%s] file de départ de #%s illisible : celle de la route',
                       getattr(getattr(item, '_meta', None), 'app_label', '?'),
                       getattr(item, 'pk', '?'), exc_info=True)
    return options


def _delivered_on(task) -> str:
    """La file d'où vient CETTE livraison ('' hors worker : appel direct, test)."""
    info = getattr(getattr(task, 'request', None), 'delivery_info', None) or {}
    return str(info.get('routing_key') or '')


def _hand_over_to(task, app_id: str, queue: str, ctx) -> None:
    """Re-livre la tâche sur `queue`, tout de suite : le process suivant se joue là-bas. Même
    geste que l'attente de VRAM (`task.retry`, même identifiant de tâche) — les process déjà
    rendus ne se rejouent pas (`steps_to_run`), leurs lignes portent la tâche (`plan`).

    La PRIORITÉ est celle que le gouverneur donne à l'app — la source même des routes Celery
    (`settings.CELERY_TASK_ROUTES`, `_prio(<app>)`), lue sur le label de l'app du modèle
    (l'audio de l'enhancer y est `enhancer`, comme sa route). Jamais celle de la livraison :
    MESURÉ sur un worker jetable (2026-10-14, celery 5.5.3), un message envoyé SANS priorité se
    relit `priority: 0` — le palier le plus prioritaire. La reprendre ferait entrer un message
    du converter (file par défaut, sans priorité) devant toute la file GPU. Une option passée
    l'emporte sur celle de la livraison (`app/task.py:629-651`, `canvas.py:341`, mesuré aussi)."""
    from wama.common.services.resource_governor import celery_priority_for
    # Et le palier du DEMANDEUR (T3 (a)) : la card d'un compte de test ou d'évaluation reste derrière.
    priority = celery_priority_for(ctx.item._meta.app_label, getattr(ctx.item, 'user', None))
    ctx.console(f"Étape suivante sur la file « {queue} ».", level='info')
    logger.info("[%s] item #%s : re-livré sur la file %s", app_id, ctx.item.pk, queue)
    _retry(task, queue=queue, priority=priority, countdown=0,
           max_retries=WAIT_RETRIES_UNLIMITED)


def _follow_the_model(task, ctx, pipeline, spec, holding: bool, may_leave: bool = True) -> None:
    """L'étape EN COURS passe sur l'autre file quand les modèles que le lancement retient désormais
    pour elle ne demandent plus celle où elle tourne (`TaskContext.place_model`) ; `holding` : ce que
    le squelette avait décidé en l'ouvrant ; `may_leave` : faux, elle ne quitte plus la carte. Une
    re-livraison : l'étape y reprend du début, avec le modèle retenu."""
    from wama.model_manager.services.cloud_models import is_cloud_key
    needs = _step_needs_the_card(pipeline, spec, ctx, is_cloud_key(ctx.model_key))
    if holding and not may_leave:
        return
    queue, delivered = queue_of(spec, needs), _delivered_on(task)
    if needs != holding and queue and delivered and delivered != queue:
        _hand_over_to(task, ctx.app_id, queue, ctx)


def _step_models(res: dict, ctx, spec, pipeline) -> list:
    """Les modèles qu'une étape a EMPLOYÉS — la lecture de sa ligne (`_line_models`), d'où dérive ce
    que la card a produit, version et signal compris (`_executed_models`) : ceux que la glu RENVOIE
    (`res['models']`), sinon, pour une étape qui n'emploie pas le modèle de la card
    (`AppPipeline.employs_card_model`), ceux qu'elle a chargés (`ctx.ensure_model`). Une étape qui
    l'emploie garde le modèle de la card posé à l'ouverture de sa ligne : un modèle secondaire
    qu'elle charge (l'identification de la langue avant une transcription) ne le remplace pas.
    `res['no_model']` : la passe a pris un chemin SANS modèle (le texte natif d'un PDF) — elle n'en
    nomme aucun, et sa durée ne s'apprend pas comme la vitesse du modèle de la card
    (revérification du 2026-12-19)."""
    if res.get('no_model'):
        return []
    if res.get('models'):
        return list(res['models'])
    if spec is not None and pipeline is not None and not pipeline.employs_card_model(spec):
        return list(ctx.step_models)
    return []


def _line_models(res: dict, ctx, spec, pipeline, card_model) -> list:
    """Les modèles que la LIGNE d'une étape nomme : ceux qu'elle a employés (`_step_models`), sinon celui
    de la card posé à son ouverture."""
    if spec is None or pipeline is None or res.get('no_model'):
        return []
    return _step_models(res, ctx, spec, pipeline) or (
        [card_model] if card_model and pipeline.employs_card_model(spec) else [])


def model_vram_need(model_key):
    """Le besoin VRAM que le squelette retiendra pour `model_key` (`_vram_need`, sans élément ni
    déclaration d'app) — lu aussi par la saturation du « cloud si WAMA est saturé »
    (`cloud_models.local_is_saturated`, 2026-12-14) : un seul calcul de « ce qu'il faut à ce modèle »."""
    return _vram_need(None, None, model_key)


def _vram_need(item, vram_needed, model_key, ctx=None):
    """Besoin VRAM du process GPU qui va partir : celui que l'app DÉCLARE (`vram_needed`), sinon
    celui de son modèle — dans la PRÉCISION que le gouverneur retient quand son moteur en déclare
    (`resource_governor.chosen_precision`, dite à la card par `ctx`), sinon au catalogue
    (`auto_model.vram_needed_gb`, la cascade commune — mesurée, source, déclarée, preset) —, MOINS ce
    que le process qui le SERVIRA en tient déjà (`served_resident_gb`) : ce worker pour un moteur
    chargé ici, le service de voix, de confidentialité ou l'Ollama hôte pour un moteur qu'ils
    chargent pour tous (`BaseModelBackend.SERVED_BY`). None : rien à attendre.

    Le besoin DÉRIVÉ de `model_key` est du 2026-10-14 : le composer et l'enhancer le déclaraient
    à la main, à l'identique (`vram_needed_gb(model_key(élément))`) ; les autres apps qui disent
    leur modèle (transcriber, imager) n'attendaient rien. ⚠ C'est le modèle de la CARD : un
    process qui en charge un autre (la diarisation après la transcription) se le voit appliquer
    — le décompte de ce que le worker tient en retire l'essentiel.

    Le pic dérivé est celui de la stratégie que le moteur SAIT appliquer (2026-11-01) : le pic en
    déchargement si son backend le déclare (`BaseModelBackend.OFFLOADS`), la somme sinon. Sans
    cela, FLUX.1-dev (31,4 Go de somme, 22,2 au plus gros composant) était refusé « il ne tiendra
    jamais » par la garde d'un moteur qui le charge déchargé ou en 8 bits.

    La précision et le service sont du 2026-11-05 : FLUX.1-dev attendait sans fin 22,17 Go que la
    carte ne libère jamais (20,3 au mieux), et une synthèse attendait le Higgs que le service de voix
    tenait déjà."""
    from wama.common.backends.manager import backend_for_key, served_by_for_key
    from wama.common.services import resource_governor as gov
    need, backend = None, None
    if vram_needed is not None:
        try:
            need = vram_needed(item) if callable(vram_needed) else float(vram_needed)
        except Exception as exc:
            logger.warning("besoin VRAM illisible (%s) — on tente sans différer", exc)
            return None
    elif model_key:
        from wama.common.utils.auto_model import vram_needed_gb
        backend = backend_for_key(model_key)
        choice = gov.chosen_precision(model_key, backend)
        if choice is not None:
            need = choice.peak_gb
            if choice.reduced and ctx is not None:
                room = f"{choice.room_gb:.1f}" if choice.room_gb is not None else "?"
                ctx.console(f"{model_key} se chargera en {choice.precision.label} "
                            f"({choice.peak_gb:.1f} Go) : dans sa précision la plus fidèle il "
                            f"demanderait {choice.faithful_gb:.1f} Go, et la carte peut en libérer "
                            f"au mieux {room}.", level='info')
        else:
            need = vram_needed_gb(model_key, offload=bool(getattr(backend, 'OFFLOADS', False)))
    if not need:
        return None
    if model_key:
        need = float(need) - gov.served_resident_gb(model_key, served_by_for_key(model_key, backend))
    return float(need) if need > 0 else None


def _launch_done(pipeline, item, task_ref: str, steps) -> tuple[int, float, list]:
    """Ce que CE lancement a déjà rendu lors d'une livraison PRÉCÉDENTE (re-livraison vers une
    autre file, attente de VRAM au milieu du pipeline) : `(parts de barre, secondes mesurées,
    modèles employés)`. Les lignes le disent — un process rendu porte la tâche du lancement
    (`plan`), et Celery garde l'identifiant d'une tâche à travers ses re-livraisons. Sans ce
    report, la barre repartirait de zéro à chaque changement de file, `processing_seconds` (les
    durées que lit la file globale) ne compterait que la dernière livraison, et le signal
    `produit` perdrait les modèles des process déjà joués."""
    from wama.common.models import JOB_SUCCESS
    if pipeline is None or not task_ref:
        return 0, 0.0, []
    playing = {spec.key for *_x, spec in steps if spec is not None}
    shares, seconds, models = 0, 0.0, []
    rows = pipeline.rows(item)
    for spec in pipeline.ordered():
        row = rows.get(spec.key)
        if (spec.key not in playing and row is not None and row.task_id == task_ref
                and row.status == JOB_SUCCESS):
            shares += spec.share
            seconds += float(row.duration_s or 0.0)
            if row.model_key and row.model_key not in models:
                models.append(row.model_key)
    return shares, seconds, models


#: Un relevé de la carte qui dit « jamais » se CONFIRME sur cette durée avant de refuser (2026-12-28) :
#: seize cards de 15,5 Go refusées pour de bon à 14:07 tenaient à 15:00.
NEVER_FITS_CONFIRM_S = 300
#: Pour une MESURE de modèle, que personne n'attend : elle part dès que la carte se dégage, fût-ce des
#: heures après (Fabien, 2026-12-28 : « pourquoi ne pas les faire passer dès que le GPU est disponible »).
#: Moins que la mémoire du lancement, qui garde le début du constat (`LAUNCH_TTL_S`).
MEASURE_CONFIRM_S = 12 * 3600
#: Depuis quand (mémoire du lancement) la carte dit ne pas pouvoir faire la place : `{process: constat}`
#: (`_still_refused`).
NEVER_FITS_SINCE = 'never_fits_since'


def _never_fits(ctx, need_gb, process_key='') -> bool:
    """Le cas (a) est-il ÉTABLI ? Plus que la carte entière : oui, aussitôt. Sinon ce que la carte peut
    libérer est un relevé de l'INSTANT (un autre programme, de la mémoire pas encore rendue) : il doit le
    dire `NEVER_FITS_CONFIRM_S` de suite (`MEASURE_CONFIRM_S` pour une mesure de modèle), l'élément attend
    entre-temps. « De suite » se vérifie (`_still_refused`, 2026-12-29) : au moins `NEVER_FITS_READINGS` relevés,
    sans trou entre deux. Chaque process a son constat. Hors d'un lancement, rien ne garde ce temps : le relevé
    tranche."""
    from wama.common.catalog.measures import is_evaluation_account
    from wama.common.services import resource_governor as gov
    if gov.fits_alone(need_gb) is not False:
        _the_card_can(ctx, process_key)
        return False
    if need_gb > gov.total_vram_gb() or not ctx.launch:
        return True
    measure = is_evaluation_account(getattr(ctx.item, 'user', None))
    known = dict(ctx.recall(NEVER_FITS_SINCE) or {})
    known[process_key], refused = _still_refused(known.get(process_key),
                                                 MEASURE_CONFIRM_S if measure else NEVER_FITS_CONFIRM_S)
    ctx.remember(NEVER_FITS_SINCE, known)
    return refused


#: Un refus de la carte se constate au moins ce nombre de fois…
NEVER_FITS_READINGS = 3
#: … sans trou plus long que la moitié du temps demandé, et jamais moins que ceci : le worker qui le relit
#: peut être pris une demi-heure par la tâche d'un autre.
NEVER_FITS_GAP_S = 1800
#: Deux lectures d'une même livraison n'en font qu'une.
NEVER_FITS_APART_S = 5


def _still_refused(memo, confirm_s: float) -> tuple:
    """`(constat, est-il établi ?)` : la carte ne peut pas, relevé après relevé, depuis `confirm_s`. Un trou
    entre deux relevés recommence le constat — ce que la carte pouvait entre-temps, personne ne l'a lu. Le
    constat est `{since, last, readings}` ; un autre format (un lancement d'avant) recommence aussi."""
    now = time.time()
    if not isinstance(memo, dict) or now - (memo.get('last') or 0) > max(confirm_s / 2, NEVER_FITS_GAP_S):
        memo = {'since': now, 'last': 0, 'readings': 0}
    fresh = now - memo['last'] >= NEVER_FITS_APART_S
    memo = {**memo, 'last': now, 'readings': memo['readings'] + fresh}
    return memo, now - memo['since'] >= confirm_s and memo['readings'] >= NEVER_FITS_READINGS


def _the_card_can(ctx, process_key='') -> None:
    """La carte fait la place, ou le pourrait : le constat contraire repart de zéro."""
    known = dict(ctx.recall(NEVER_FITS_SINCE) or {})
    if known.pop(process_key, None):
        ctx.remember(NEVER_FITS_SINCE, known)


#: Ce que la mémoire du lancement garde d'une carte épuisée EN COURS de calcul : `{process: Go refusés}`.
OOM_ROOM = 'oom_room'
#: Au moins cette place en plus : une petite allocation refusée ne dit pas ce qui manquait en tout.
OOM_ROOM_GB = 4.0


def oom_room_gb(error) -> float:
    """La place (Go) qu'un calcul a demandée en vain, lue de son erreur « out of memory » ; 0 sinon."""
    import re
    text = str(error or '')
    if 'out of memory' not in text.lower():
        return 0.0
    found = re.search(r'Tried to allocate ([\d.]+) (GiB|MiB)', text)
    asked = float(found.group(1)) / (1 if found.group(2) == 'GiB' else 1024) if found else 0.0
    return max(asked, OOM_ROOM_GB)


def _missing_room_gb(ctx, process_key) -> float:
    """La place qui a manqué à ce process plus tôt dans ce lancement : elle s'ajoute à son besoin."""
    return float((ctx.recall(OOM_ROOM) or {}).get(process_key) or 0.0)


def _fits_with(model_key, asked_gb) -> tuple:
    """`(ce modèle et la place refusée tiendraient seuls sur la carte, Go tenus par d'autres modèles)`."""
    from wama.common.backends.manager import served_by_for_key
    from wama.common.services import resource_governor as gov
    own = gov.served_resident_gb(model_key, served_by_for_key(model_key)) if model_key else 0.0
    whole = (model_vram_need(model_key) or 0.0 if model_key else 0.0) + own + asked_gb
    return gov.fits_alone(whole) is not False, sum(gov.reservations().values()) - own


def _room_would_help(model_key, asked_gb) -> bool:
    """D'autres modèles occupent la carte, et sans eux ce modèle et la place refusée y tiendraient."""
    fits, others = _fits_with(model_key, asked_gb)
    return others > 0.5 and fits


def _retry_with_room(task, ctx, item, model, item_id, app_id, error_field, exc, *, node, process_key,
                     model_key) -> None:
    """La carte s'est épuisée PENDANT un calcul alors que d'autres modèles l'occupaient : le besoin connu
    était trop court, le modèle n'y est pour rien (2026-12-28 : 12,5 Go refusés à une longue
    transcription qui en annonçait 2,5, derrière 20 Go de modèles inutilisés). Le lancement retient la place
    qui a manqué et la tâche repart en l'attendant (`_differer_faute_de_vram`) — UNE fois par process : le
    second échec est celui du calcul. Rend la main quand ce n'est pas le cas."""
    from wama.common.services import resource_governor as gov
    asked = oom_room_gb(exc)
    known = dict(ctx.recall(OOM_ROOM) or {})
    if not asked or not ctx.launch or process_key in known:
        return
    try:
        if not _room_would_help(model_key, asked):
            return
    except Exception:
        logger.warning("[%s] item #%s : place après une carte épuisée illisible", app_id, item_id, exc_info=True)
        return
    ctx.remember(OOM_ROOM, {**known, process_key: asked})
    gov.release_cached_vram(exc)          # l'erreur retient les tenseurs du calcul, que les autres attendent
    try:
        _wait_for_room(task, ctx, item, model, item_id, app_id, error_field, node=node, process_key=process_key,
                       msg=(f"La carte était trop pleine pour ce calcul ({asked:.1f} Go de plus demandés) : il "
                            f"reprend dans {DIFFEREMENT_DELAI_S} s, quand la place sera faite."))
    except _HandOver:
        raise
    except Exception as signal:           # le report : `task.retry`
        raise _HandOver(signal) from None
    raise _StepRefused()


#: Une mesure a laissé essayer les cards des personnes qui attendent la carte : son tour est le prochain.
TURN_GIVEN_KEY = 'wama:turn_given:{}'


def _turn_to_give(task, queue) -> int | None:
    """Dans combien de secondes une mesure revient, si elle doit céder son tour à une personne ; None : elle
    peut partir. Derrière la FILE, tout de suite : elle y rentre, sans échéance, et le worker l'y reprend dans
    l'ordre. Une card qui attend la PLACE de son modèle réessaie toutes les `DIFFEREMENT_DELAI_S` : la mesure
    lui laisse un essai avant chacun des siens, puis ne prend que ce qu'elle n'a pas pu prendre — sans quoi une
    card qui attend un accord bloquerait toutes les mesures."""
    from wama.common.services.global_queue import someone_waits
    key, who = TURN_GIVEN_KEY.format(task.request.id), someone_waits(queue)
    if who == 'queue':
        return 0
    if who == 'card' and not cache.get(key):
        cache.set(key, True, 3600)
        return DIFFEREMENT_DELAI_S + 5
    cache.delete(key)
    return None


def _give_way(task, ctx, item, model, item_id, app_id, error_field, *, node, process_key) -> None:
    """La card d'une MESURE (ou de test) cède son tour au traitement d'une personne (`_turn_to_give`), avant
    chacune de ses étapes sur la carte. Rien pour une card ordinaire."""
    from wama.common.services.resource_governor import celery_priority_for, requester_tier
    account, delivered = getattr(item, 'user', None), _delivered_on(task)
    if not delivered or not requester_tier(account):
        return
    delay = _turn_to_give(task, delivered)
    if delay is None:
        return
    try:
        _wait_for_room(task, ctx, item, model, item_id, app_id, error_field, node=node, process_key=process_key,
                       msg="Cette mesure laisse passer les traitements qui attendent.", countdown=delay,
                       priority=celery_priority_for(item._meta.app_label, account))
    except _HandOver:
        raise
    except Exception as signal:           # le report : `task.retry`
        raise _HandOver(signal) from None
    raise _StepRefused()


#: Ce qu'une attente HORS squelette garde de la carte qui ne peut pas, par tâche : le constat (`_still_refused`) et
#: son `message`.
CARD_WAIT_KEY = 'wama:card_wait:{}'


def card_refusal(task) -> str:
    """Ce que la carte répondait encore à la tâche hors squelette qui l'attendait (`wait_for_the_card`), ou
    '' : son échéance passée, elle le DIT au lieu de recommencer chaque nuit sans un mot."""
    return (cache.get(CARD_WAIT_KEY.format(task.request.id)) or {}).get('message', '')


def wait_for_the_card(task, model_key, extra_gb: float = 0.0) -> None:
    """HORS squelette, la place d'un modèle que CE worker va charger (un passage de banc,
    2026-12-28) : ce qui ne sert plus lui laisse la place (`resource_governor.make_room`), sinon la tâche
    est re-livrée jusqu'à ce qu'elle vienne. Elle laisse passer les traitements des personnes
    (`_turn_to_give`). Rien pour un modèle distant ou servi hors du worker, sans carte lisible, ni pour un besoin
    plus grand que la carte : l'essai le dira.
    `extra_gb` : la place qui a manqué à un premier essai (`oom_room_gb`)."""
    from wama.common.backends.manager import served_by_for_key
    from wama.common.services import resource_governor as gov
    from wama.common.services.global_queue import GPU_QUEUE
    from wama.model_manager.services.cloud_models import is_cloud_key
    if task.request.called_directly or not model_key or is_cloud_key(model_key):
        return
    memo = CARD_WAIT_KEY.format(task.request.id)
    delay = _turn_to_give(task, GPU_QUEUE)
    if delay is not None:
        cache.delete(memo)                # c'est une personne qu'elle attend, plus la carte
        raise task.retry(countdown=delay, max_retries=WAIT_RETRIES_UNLIMITED,
                         priority=gov.celery_priority_for('_measure_replay'))
    try:
        need = None if served_by_for_key(model_key) else (model_vram_need(model_key) or 0.0) + extra_gb
        if not need or gov.make_room(need, keep=(model_key,))[0]:
            cache.delete(memo)
            return
        fits = gov.fits_alone(need)
        if fits is None or need > gov.total_vram_gb():
            return
        if fits:
            cache.delete(memo)
        else:
            seen, refused = _still_refused(cache.get(memo), MEASURE_CONFIRM_S)
            if refused:
                return
            cache.set(memo, {**seen, 'message': _never_fits_message(need)}, LAUNCH_TTL_S)
    except Exception:
        logger.warning("place de %s illisible — on tente", model_key, exc_info=True)
        return
    raise task.retry(countdown=DIFFEREMENT_DELAI_S, max_retries=WAIT_RETRIES_UNLIMITED)


#: Un passage de banc en cours demande si une personne attend, au plus toutes les … secondes.
PEOPLE_CHECK_S = 20
#: Une card qui attend la PLACE de son modèle a eu un essai avant lui (`_turn_to_give`) : elle en a un autre
#: après ce temps de calcul — moins, le passage passerait son temps à recharger son modèle.
CARD_TURN_S = 600


class TurnToGive:
    """L'échéance d'un passage de banc (2026-12-29) : le moment où il s'arrête, entre deux éléments
    (`network_retry.ends_after`) — à la fin de sa nuit (`until`), ou dès qu'une PERSONNE attend sur la file de
    la carte. Un passage commencé la gardait jusqu'à sa fin, des heures parfois. `given` dit qu'il a cédé :
    ce qu'il a lu est gardé (`pending_passes`), il se remet en file derrière elle et reprend où il en était."""

    def __init__(self, until=None):
        self.until, self.given = until, ''
        self._started = self._asked = time.monotonic()

    def __call__(self, seconds: float = 0) -> bool:
        from wama.common.services.global_queue import someone_waits
        from wama.common.utils.network_retry import ends_after
        now = time.monotonic()
        if not self.given and now - self._asked >= PEOPLE_CHECK_S:
            self._asked, who = now, someone_waits()
            if who == 'queue' or (who == 'card' and now - self._started >= CARD_TURN_S):
                self.given = who
        return bool(self.given) or ends_after(self.until, seconds)


def _await_vram_for_step(task, ctx, item, model, item_id, app_id, error_field, need_gb,
                         model_key='', *, node=None, process_key='', since=None):
    """`ctx.await_vram` d'un process qui n'emploie pas le modèle de la card : la même attente que
    celle du squelette (`_differer_faute_de_vram`), pour le modèle que sa glu va charger. Elle sort
    de la glu par un signal que la boucle des process laisse passer — une attente n'est jamais
    l'échec d'un process, même optionnel.

    Un modèle qui ne tiendra JAMAIS, même seul (cas (a)), est l'ÉCHEC de ce process, levé comme
    tout échec de glu (revérification du 2026-12-11) : la boucle des process décide — un process
    requis fait échouer la card, un optionnel (locuteurs, cohérence) échoue seul et le reste
    continue (règle 4.4). Le cas (a) de `_differer_faute_de_vram` écrit l'échec de la CARD : il
    reste celui du modèle de la card.

    `since` : le début de l'étape. Ce qu'elle a chargé ou employé depuis, le modèle de la card et ceux
    qu'elle a déjà demandés ne partent pas pour faire de la place au suivant (`resource_governor.make_room`) :
    la glu les tient, même résidents d'avant."""
    from wama.common.services import resource_governor as gov
    need_gb += _missing_room_gb(ctx, process_key)
    if not need_gb:
        return
    try:
        gov.release_cached_vram()
        never_fits = _never_fits(ctx, need_gb, process_key)
    except Exception:
        never_fits = False                 # sonde indisponible → on tente, comme avant
    if never_fits:
        raise RuntimeError(_never_fits_message(need_gb))
    try:
        refused = _differer_faute_de_vram(task, ctx, item, model, item_id, app_id, need_gb,
                                          error_field, node=node, process_key=process_key,
                                          keep=(model_key, ctx.model_key, *ctx.step_models), since=since)
    except _HandOver:
        raise
    except Exception as signal:           # le report : `task.retry`
        raise _HandOver(signal) from None
    if refused:
        raise _StepRefused()


def _never_fits_message(need_gb) -> str:
    """Ce que dit un besoin de VRAM que la carte ne couvre pas, même vidée de WAMA : jamais, s'il passe
    son total ; sinon pas tant que ce que WAMA ne sait pas libérer la tient — le modèle n'y est pour
    rien, et l'échec est passager (`process_supervision.GPU_BUSY`)."""
    from wama.common.services import resource_governor as gov
    from wama.common.services.process_supervision import CARD_HELD_TEXT
    total = gov.total_vram_gb()
    room = gov.card_ceiling_gb()
    if room is not None and need_gb <= total:
        return (f"Ce traitement demande {need_gb:.1f} Go de VRAM et la carte peut en libérer au "
                f"mieux {room:.1f} (sur {total:.1f}, le reste est tenu par {CARD_HELD_TEXT} : "
                f"contextes des processus, bureau, autre programme) — choisir un modèle plus léger, "
                f"ou relancer quand la carte sera dégagée.")
    return (f"Ce traitement demande {need_gb:.1f} Go de VRAM et la carte entière en a "
            f"{total:.1f} : il ne tiendra jamais, même seul — choisir un modèle plus léger ou "
            f"baisser l'exigence de qualité.")


def _differer_faute_de_vram(task, ctx, item, model, item_id, app_id, besoin_gb,
                            error_field, *, node=None, process_key='', keep=(), since=None):
    """Trois cas (Fabien, 20/09), jamais un échec muet. Rend True si l'item ne part pas.

    (a) `besoin_gb` ne tient pas sur la carte VIDE → REFUS dit, aussitôt s'il dépasse la carte
        entière, confirmé sur `NEVER_FITS_CONFIRM_S` s'il tient à ce qui l'occupe (`_never_fits`) — le
        filtre du tirage l'écarte en amont ; ici c'est la garde d'un choix manuel.
    (b) tient seul, pas maintenant → les modèles que plus rien n'emploie partent et l'item suit
        aussitôt (`resource_governor.make_room` ; `keep`, `since` : ce qui ne part pas) ; sinon
        `AWAITING_RESOURCES`, re-livraison dans `DIFFEREMENT_DELAI_S`, SANS plafond ; la card dit qui
        tient quoi (`holders_summary`).
    (c) l'utilisateur a ACCORDÉ la libération de toute la carte (`grant_release`, bouton de la
        card) → une fois les tâches des autres process finies (`gpu_is_busy`), demande aux tenants
        (`obtain_vram`), et l'item part dès que la sonde le permet ; l'accord vaut jusqu'au départ
        de l'item, à travers ses tentatives (2026-12-22), puis se retire — un refus (a) le retire
        aussi. Jamais d'office : la voix gardée chaude et les modèles en service ne partent qu'ainsi.

    ⚠ Pourquoi pas `wait_for_free_vram()` ici : elle DORT dans la tâche, donc elle immobilise
    un worker Celery — N items en attente = N workers bloqués. On rend le worker : l'attente
    devient VISIBLE sur la card et annulable.
    ⚠ Un `retry` Celery publie un NOUVEAU message : il ne porte pas le drapeau `redelivered`,
    la garde anti-boucle-de-crash (`refuse_crash_redelivery`) ne s'en émeut pas (vérifié). Mais
    le worker TIENT ce message jusqu'à l'échéance : arrêté entre-temps, il le rend marqué
    `redelivered` — d'où, dans la garde, l'exception d'une card en `AWAITING_RESOURCES` (2026-12-15).
    Depuis le 2026-10-14 l'attente se décide AU PROCESS (le squelette l'appelle avant chaque
    process GPU) : `node` / `process_key` désignent sa ligne, qui dit l'attente. Jusque-là elle
    se décidait avant le premier process, et une card à pipeline n'écrivait aucune ligne — « on
    ne sait pas quel process partira le premier ».
    """
    from wama.common.services import process_runs
    from wama.common.services import resource_governor as gov
    from wama.common.utils.process_control import end_passes

    node = node or process_runs.MAIN_NODE
    process_key = process_key or app_id
    try:
        libre = gov.effective_free_gb()
        if libre < besoin_gb:
            _made, libre = gov.make_room(besoin_gb, keep=keep, since=since, console=ctx.console)
    except Exception:                     # on tente, comme avant — en le disant
        logger.warning("[%s] item #%s : place sur la carte illisible — on tente", app_id, item_id, exc_info=True)
        return False
    if libre >= besoin_gb:
        # L'item part sans l'accord : il ne survit pas à ce lancement (« l'accord sert une fois »).
        # Il restait valable 24 h (`GRANT_TTL_S`) et aurait vidé la carte, sans nouvel accord, à
        # une relance du même item (constat du 2026-11-02, accord de la génération #1261).
        gov.revoke_grant(app_id, item_id)
        _the_card_can(ctx, process_key)
        return False

    if _never_fits(ctx, besoin_gb, process_key):
        gov.revoke_grant(app_id, item_id)     # l'item ne partira pas : son accord non plus
        msg = _never_fits_message(besoin_gb)
        champs = {'status': 'FAILURE'}
        if _has_field(model, error_field):
            champs[error_field] = msg
        model.objects.filter(pk=item_id).update(**champs)
        process_runs.safely(process_runs.fail, item, node, msg, process_key=process_key)
        ctx.console(f"✗ {msg}", level='error')
        _signal_the_card(item, app_id, ctx, msg)
        end_passes(item)
        _notify(item, app_id.title(), _item_label(item, item_id), False, detail=msg, app_id=app_id)
        return True

    grant = gov.release_granted(app_id, item_id)
    if grant and _grant_honoured(grant, item):
        # L'accord attend la fin des tâches en cours (2026-12-22, Fabien : « l'utilisateur accepte
        # d'attendre la fin des tâches précédentes pour un déchargement complet ») : tant qu'un autre
        # process travaille (`gpu_is_busy`), l'item attend SANS demander — une demande à chaque
        # tentative déchargerait puis rechargerait le service de voix toutes les 45 s, garderait le
        # worker endormi et l'assistant muet (relu à contexte neuf). Puis UNE demande, close dès que
        # chacun a répondu (`stop_once_answered`). L'accord reste jusqu'au départ de l'item.
        if gov.gpu_is_busy(exclude_tenant=gov.tenant_id()):
            ctx.console("Libération de la carte accordée : elle partira quand les tâches en cours "
                        "auront fini.", level='info')
        else:
            ctx.console(f"Libération de la carte accordée : {besoin_gb:.1f} Go requis, "
                        f"{libre:.1f} libres — demande envoyée aux services…", level='info')
            ok, libre = gov.obtain_vram(besoin_gb, requester=gov.tenant_id(),
                                        reason=f"{app_id} #{item_id}", console=ctx.console,
                                        stop_once_answered=True)
            if ok:
                gov.revoke_grant(app_id, item_id)
                return False

    who = gov.holders_summary()
    msg = (f"En attente de ressources : {libre:.1f} Go libres, {besoin_gb:.1f} Go requis"
           + (f" — {who}" if who else '')
           + f" (nouvelle tentative dans {DIFFEREMENT_DELAI_S} s)")
    return _wait_for_room(task, ctx, item, model, item_id, app_id, error_field, msg=msg, node=node,
                          process_key=process_key)


def _wait_for_room(task, ctx, item, model, item_id, app_id, error_field, *, msg, node, process_key,
                   countdown=DIFFEREMENT_DELAI_S, **options) -> bool:
    """L'élément attend la carte, dit pourquoi (`msg`), et la tâche se re-livre (`task.retry`, `options`). Rend
    True quand elle ne peut plus l'être : l'attente est alors un échec DIT."""
    from celery.exceptions import MaxRetriesExceededError
    from wama.common.models import JOB_AWAITING_RESOURCES
    from wama.common.services import process_runs
    from wama.common.services.process_supervision import WAIT_CUT_TEXT
    from wama.common.utils.process_control import end_passes
    champs = {'status': JOB_AWAITING_RESOURCES}
    if _has_field(model, error_field):
        champs[error_field] = ''          # ce n'est pas une erreur : on n'en laisse pas la trace
    model.objects.filter(pk=item_id).update(**champs)
    process_runs.safely(process_runs.await_resources, item, node, process_key=process_key,
                        task_id=getattr(getattr(task, 'request', None), 'id', '') or '')
    ctx.console(msg, level='info')
    logger.info("[%s] item #%s différé — %s", app_id, item_id, msg)
    try:
        raise task.retry(countdown=countdown, max_retries=WAIT_RETRIES_UNLIMITED, **options)
    except MaxRetriesExceededError:
        # Filet : une attente qui ne peut plus être re-livrée est un ÉCHEC DIT, jamais un élément
        # abandonné « en attente de ressources » sans tâche derrière lui.
        msg = (f"{WAIT_CUT_TEXT} après {_deliveries_so_far(task)} re-livraisons : "
               f"relancer quand la carte sera libre.")
        champs = {'status': 'FAILURE'}
        if _has_field(model, error_field):
            champs[error_field] = msg
        model.objects.filter(pk=item_id).update(**champs)
        process_runs.safely(process_runs.fail, item, node, msg, process_key=process_key)
        ctx.console(f"✗ {msg}", level='error')
        _signal_the_card(item, app_id, ctx, msg)
        end_passes(item)
        _notify(item, app_id.title(), _item_label(item, item_id), False, detail=msg, app_id=app_id)
        return True


def _signal_the_card(item, app_id, ctx, msg) -> None:
    """Le signal `echec` d'une card que la CARTE a empêchée (échec passager) : la fin de passe de son
    lot la relance (`batch_plan.retake_failures`), une mesure se reprend sans délai. Un modèle plus
    gros que la carte n'en laisse pas : ce n'est ni un échec de son calcul, ni une panne qui passe."""
    models, detail = _failure(ctx, '', msg)
    if detail['classe'] == 'transient':
        _signal(item, app_id, 'echec', models, detail)


def _deliveries_so_far(task) -> int:
    return int(getattr(getattr(task, 'request', None), 'retries', 0) or 0)


class _time_guard:
    """Garde-temps des étapes d'un lancement — un DÉTECTEUR de tâche morte, pas un quota
    (décision de Fabien du 2026-12-22 : « une durée max calculée et non fixe, proportionnelle à
    l'ETA et hors temps de chargement du modèle ; une génération de vidéo peut prendre des heures »).
    Chaque étape le RÉARME avec sa propre durée max (`rearm`, `resource_governor.TaskTimeRule`), et
    il revient au plancher entre deux étapes. C'est une horloge de `model_loads` :
      • un chargement fait ICI la SUSPEND (`pause` / `resume`, l'enveloppe des backends) — pendant
        ce temps, c'est le chargement qui est jugé, sur SA durée apprise (`load_expected_s`) : un
        chargement qui ne finit pas est une tâche morte aussi ;
      • un chargement fait AILLEURS (Ollama, un service) la RECULE de sa durée, une fois mesurée
        (`extend`).
    La ligne « tâche en cours » du gouverneur suit (`on_extend`) : elle expire avec l'échéance.

    Mesuré le 20/09 : `--pool=solo` n'honore AUCUNE limite Celery (`concurrency/solo.py:29`). La
    tâche du worker gpu tourne dans le THREAD PRINCIPAL du process : un `SIGALRM` y lève
    `TaskTimeLimitExceeded` au prochain pas Python — le même geste que prefork dans ses enfants.
    Hors thread principal ou sans `SIGALRM` (Windows, pool prefork où Celery garde la main) : sans
    effet, à dessein. Arrêt PROPRE : l'exception remonte dans le squelette, qui pose l'échec
    relançable, rend la ligne « tâche en cours » et notifie. Une durée max de 0 : rien n'est armé."""

    def __init__(self, limit_s: float, expected_s: float | None = None, rule=None):
        self.limit_s = float(limit_s or 0)
        self.expected_s = expected_s
        #: La règle en vigueur : elle borne aussi un chargement (`pause`).
        self.rule = rule
        #: La durée APPRISE d'un chargement du modèle de l'étape, ou None (jamais mesurée).
        self.load_expected_s = None
        #: Appelé avec les secondes d'un chargement qui a reculé l'échéance (le squelette y prolonge
        #: la ligne « tâche en cours » de l'étape).
        self.on_extend = None
        self._previous = None
        self._capable = False
        self._clock = None
        self._paused_depth = 0
        self._remaining = 0.0
        self._judging_load = False

    def __enter__(self):
        import signal
        import threading
        if not hasattr(signal, 'SIGALRM') or threading.current_thread() is not threading.main_thread():
            return self

        def _expire(signum, frame):
            if self._judging_load:
                raise TaskTimeLimitExceeded(self._load_limit(), self.load_expected_s, loading=True)
            raise TaskTimeLimitExceeded(self.limit_s, self.expected_s)

        self._previous = signal.signal(signal.SIGALRM, _expire)
        self._capable = True
        signal.setitimer(signal.ITIMER_REAL, max(self.limit_s, 0.0))
        from wama.common.utils import model_loads
        self._clock = model_loads.clock(self)
        self._clock.__enter__()
        return self

    @property
    def _armed(self) -> bool:
        return self._capable and self.limit_s > 0

    def _load_limit(self) -> float:
        return self.rule.limit_s(self.load_expected_s) if self.rule is not None else 0.0

    def rearm(self, limit_s: float, expected_s: float | None = None,
              load_expected_s: float | None = None) -> None:
        """Une étape commence (ou deux étapes se suivent) : SA durée max court désormais, depuis
        maintenant ; `load_expected_s` borne un chargement de son modèle."""
        self.limit_s = float(limit_s or 0)
        self.expected_s = expected_s
        self.load_expected_s = load_expected_s
        if self._capable and not self._paused_depth:
            import signal
            signal.setitimer(signal.ITIMER_REAL, max(self.limit_s, 0.0))

    def pause(self) -> None:
        """Un modèle se charge ICI : le temps du travail s'arrête, celui du chargement court."""
        if not self._armed:
            return
        self._paused_depth += 1
        if self._paused_depth > 1:
            return
        import signal
        self._remaining = signal.getitimer(signal.ITIMER_REAL)[0]
        self._judging_load = True
        signal.setitimer(signal.ITIMER_REAL, max(self._load_limit(), 0.0))

    def resume(self, elapsed: float, aborted: bool = False) -> None:
        """Le chargement est fini : le travail reprend avec le temps qui lui restait."""
        if not self._paused_depth:
            return
        self._paused_depth -= 1
        if self._paused_depth:
            return
        import signal
        self._judging_load = False
        if aborted:
            signal.setitimer(signal.ITIMER_REAL, 0)
            return
        signal.setitimer(signal.ITIMER_REAL, max(self._remaining, 0.001))
        from wama.common.utils import model_loads
        if self.on_extend is not None and model_loads.is_load(elapsed):
            self.on_extend(float(elapsed))

    def extend(self, seconds: float) -> None:
        """Un modèle s'est chargé AILLEURS en `seconds` pendant l'étape : l'échéance recule d'autant."""
        if not self._armed:
            return
        if self._paused_depth:
            self._remaining += float(seconds)
        else:
            import signal
            remaining = signal.getitimer(signal.ITIMER_REAL)[0]
            if remaining <= 0:
                return                # l'échéance est déjà tombée : le chargement n'y change rien
            signal.setitimer(signal.ITIMER_REAL, remaining + float(seconds))
        if self.on_extend is not None:
            self.on_extend(float(seconds))

    def __exit__(self, *exc):
        if self._capable:
            import signal
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, self._previous or signal.SIG_DFL)
            if self._clock is not None:
                self._clock.__exit__(None, None, None)
        return False



def _measure_against_reference(app_id: str, model, item_id: int, ctx) -> dict:
    """Mesure l'item contre sa RÉFÉRENCE s'il en porte une (`result_evaluation`) — APRÈS le
    SUCCESS, jamais dans la glu.

    ⚠ Déplacé ici le 2026-09-29 : le transcriber mesurait À LA FIN DE SA GLU, donc AVANT que ce
    squelette ne pose SUCCESS — et sa lecture du résultat refuse, à raison, un item non terminé.
    Depuis son passage au squelette (25/09), aucune transcription ne se mesurait plus en fin de
    tâche, SANS le moindre signal (la mesure est best-effort). Vu sur le lot SUMM-RE : card
    réussie, référence posée, zéro ligne `ResultEvaluation`. Ici, l'ordre est garanti pour toute
    app qui déclare une évaluation, et l'item est RELU (la glu a écrit en base, pas dans `item`).
    Rend la mesure que garde la révision de ce passage (`result_evaluation.measured`), `{}` sans mesure.
    """
    try:
        from wama.common.services.result_evaluation import evaluate, evaluation_spec, measured
        spec = evaluation_spec(app_id)
        if spec is None:
            return {}
        fresh = model.objects.get(pk=item_id)
        if not getattr(fresh, spec.reference_field, None):
            return {}
        rows = evaluate(app_id, fresh)
        if rows:
            ctx.console("Évaluation contre la référence enregistrée ✓", level='info')
        return measured(rows)
    except Exception as exc:          # une mesure manquée ne fait jamais échouer un succès
        logger.warning("[%s] mesure contre la référence de #%s impossible : %s",
                       app_id, item_id, exc)
        return {}


def _measure_without_reference(app_id: str, model, item_id: int, ctx, task_ref: str) -> None:
    """Les mesures SANS référence que les process de ce lancement DÉCLARENT (`ProcessSpec.checks`,
    `result_evaluation.run_checks`, 2026-10-22) — au même instant que la mesure contre la
    référence, sur l'élément RELU. Une sortie jugée incomplète est dite à la console ; la bande des
    process et la face « Évaluation » la montrent. Ne fait jamais échouer un succès."""
    try:
        from wama.common.services.result_evaluation import run_checks
        for check in run_checks(app_id, model.objects.get(pk=item_id), task_ref):
            if check.get('short'):
                ctx.console(f"⚠ {check['process_label']} : {check['message']}.", level='warning')
    except Exception as exc:
        logger.warning("[%s] mesures sans référence de #%s impossibles : %s", app_id, item_id, exc)


def _work_seconds(started: float, lived) -> float:
    """Le TRAVAIL d'une étape commencée à `started` (`time.time()`) : sa durée moins le chargement
    de modèle qu'elle a vécu (`model_loads.window`) — ce que `record_run` attend (« hors
    chargement ») ; le chargement s'apprend à part, sous les clés du modèle (`_learn_switch_time`)."""
    return max(0.0, time.time() - started - float(getattr(lived, 'seconds', 0.0) or 0.0))


def _with_load(summary: dict, lived) -> dict:
    """Le résumé de ligne d'une étape, avec le chargement qu'elle a vécu (`process_runs.LOAD_KEY`)
    quand il y en a eu : la durée max de la prochaine fois relit le TRAVAIL de cette étape
    (`process_runs.step_eta_seconds(..., model_loaded=True)`), sans ce chargement."""
    from wama.common.services import process_runs
    seconds = round(float(getattr(lived, 'seconds', 0.0) or 0.0), 2)
    if seconds > 0:
        summary = dict(summary or {}, **{process_runs.LOAD_KEY: seconds})
    return summary


def _record_eta(eta, seconds: float, item, model_key: str = None) -> None:
    """ETA d'UN process (`(clé, taille, unité[, modèle chargé])` rendu par sa glu — la forme que
    lit aussi la vue de progression), best-effort. `model_key` : le modèle du catalogue qui a
    calculé — sa vitesse s'apprend aussi sous sa clé, celle que le tirage lit (`record_run`).
    `seconds` : le TRAVAIL de l'étape, chargement retiré (`_work_seconds`)."""
    if not eta:
        return
    try:
        from wama.model_manager.services.eta_estimator import record_run
        key, size, unit = eta[:3]
        record_run(key, size=size, unit=unit, process_seconds=seconds, load_seconds=None,
                   user=getattr(item, 'user', None), catalogue_key=model_key)
    except Exception:
        pass


def _line_summary(res: dict, spec=None, item=None, pipeline=None, models=()):
    """Ce que la ligne d'exécution retient du retour d'une glu : son nom lisible, et l'EMPREINTE
    de sa sortie quand ce n'est pas un fichier (`output_fingerprint` — le texte d'une
    transcription : c'est ce qui périme l'aval quand cette sortie est remplacée)."""
    summary = {}
    if res.get('label'):
        summary['label'] = res['label']
    # Ce qu'un process qui rend des DÉTECTIONS a trouvé, par libellé (2026-11-19) — lu de son type
    # de sortie déclaré, pour toute app : la bande de la card l'écrit à côté de l'étape.
    if spec is not None and pipeline is not None and res.get('output_ref'):
        from wama.common.services import process_runs
        found = process_runs.found_summary(pipeline.output_type(spec), res['output_ref'])
        if found is not None:
            summary.update(found)
    if res.get('output_fingerprint'):
        summary['fingerprint'] = str(res['output_fingerprint'])
    # La TABLE où la sortie est rangée quand `output_ref` désigne un conteneur de plusieurs tables
    # (le `.wdat` de travail d'une card, `function_process`, 2026-11-11).
    if res.get('output_table'):
        summary['table'] = str(res['output_table'])
    # Les REMARQUES sur le résultat (2026-10-29) : la ligne garde son résumé d'un rendu à l'autre
    # (`process_runs.succeed` le complète), donc la clé s'écrit dès que la glu la rend, vide comprise.
    if 'notices' in res:
        summary['notices'] = [dict(n) for n in (res.get('notices') or ()) if isinstance(n, dict)]
    # Les réglages de ce seul lancement que la glu a employés (une sélection de cards, 2026-12-24).
    if res.get('launch_settings'):
        from wama.common.services.process_pipeline import LAUNCH_KEY
        summary[LAUNCH_KEY] = dict(res['launch_settings'])
    # Ce qui a été APPLIQUÉ là où la card laisse le choix au modèle (2026-12-04) : pas, température…
    if spec is not None and item is not None and pipeline is not None:
        from wama.common.services import process_runs
        from wama.common.services.process_pipeline import applied_settings
        applied = process_runs.safely(applied_settings, spec, item, pipeline, models, res.get('employed'))
        if applied:
            summary[process_runs.EMPLOYED_KEY] = applied
    # La TAILLE sur laquelle la durée de la ligne est mesurée (2026-10-05) — celle de l'ETA que la
    # glu apprend, sinon celle que DÉCLARE le process (`ProcessSpec.eta`, lue sur l'élément tel que
    # la glu le laisse : une glu qui apprend elle-même, chargement à part, ne rend pas d'`eta`).
    # C'est ce qui met cette durée à l'échelle quand le process est relancé sur une taille
    # différente (`process_runs.row_eta_seconds`, règle des passes du cam_analyzer).
    from wama.common.services import process_runs
    eta = res.get('eta')
    if not eta and spec is not None and item is not None:
        eta = process_runs.process_eta(spec, item)
    if eta and len(eta) >= 2 and eta[1]:
        summary[process_runs.ETA_SIZE_KEY] = round(float(eta[1]), 3)
    return summary or None


def _line_kind(spec) -> str:
    """La nature de la ligne d'un process de pipeline : un MÉTA-PROCESS (nœud `pipeline` ajouté
    par la card) est `pipeline`, tout autre process une `function` (`ProcessRun.KIND_*`)."""
    return 'pipeline' if getattr(spec, 'pipeline', '') else 'function'


def _models_varied(pipeline, item) -> bool:
    """Le sélecteur de modèle de la card (`DetailRegistry.engine_field`) tient-il PLUSIEURS valeurs —
    la source d'un plan d'essais dont les variations jouent chacune un modèle ?"""
    if pipeline is None:
        return False
    try:
        from wama.common.utils.derived_cards import several_settings
        from wama.common.utils.detail_registry import DetailRegistry
        return DetailRegistry.engine_field(pipeline.app) in several_settings(item)
    except Exception:
        logger.exception("modèle de la source #%s", getattr(item, 'pk', None))
        return False


def _await_variations(task, ctx, item, app_id, pipeline, error_field, model_key) -> bool:
    """La source d'un plan d'essais lance ses variations (au premier appel du lancement) et CÈDE
    comme une card de lot tant que l'une d'elles est en cours, sans worker tenu ; l'issue de la
    dernière la réveille (`batch_plan._wake_source`) et elle reprend son plan. Rend vrai quand elle
    a cédé — l'appelant rend la main."""
    from wama.common.services import batch_plan
    ctx.check_current(force=True)
    waiting = batch_plan.await_variations(item, app_id, pipeline, ctx.launch)
    if waiting and batch_plan.yield_card(task, ctx, item, error_field=error_field,
                                         message=waiting, queue=_delivered_on(task)):
        batch_plan.card_issue(item, app_id, 'yielded', model_key)
        return True
    return False


def _say_kept_upstreams(ctx, pipeline, item, resolved_key, only, steps) -> None:
    """Dit, dans la console de la card, les amonts périmés que ce lancement REPREND au lieu de les
    rejouer (`AppPipeline.steps_to_run(keep_upstreams=)`) — une reprise ne se fait pas en silence :
    l'utilisateur sait que l'étape part de ce qui existe, et quelle étape relancer pour le refaire."""
    played = {node for node, *_rest in steps}
    try:
        left = [spec.label or spec.key for spec in pipeline.steps_to_run(item, resolved_key, only=only)
                if spec.key not in played]
    except ValueError:
        return
    for label in left:
        ctx.console(f"[{ctx.app_id}] « {label} » n'est plus à jour : étape NON relancée — les "
                    f"éléments choisis sont repris tels qu'ils sont. Pour les refaire, relancer "
                    f"« {label} ».")


def _selected_steps(app_id, item, process, pipeline, processes, resolved_key, only=None,
                    again=False, resuming=False, keep_upstreams=False) -> list:
    """Les process que CE lancement joue : `[(nœud, clé de process, glu, spec|None)]`.

    Une app à un seul process : sa glu, sur le nœud `main`. Une app qui DÉCLARE un pipeline
    (`process_pipeline.AppPipeline`) : les process qui ne sont pas à jour et leur aval, dans
    l'ordre du graphe — un résultat encore valable n'est pas rejoué ; `only` borne le lancement
    à UN process et ses amonts périmés (▶ par process, P5) ; `again` les refait tous.
    `resuming` : le lancement reprend son plan — rien à jouer veut dire qu'il est TERMINÉ (liste
    vide), pas une erreur."""
    from wama.common.services import process_runs
    if pipeline is None:
        return [(process_runs.MAIN_NODE, app_id, process, None)]
    specs = pipeline.steps_to_run(item, resolved_key, only=only, again=again, resuming=resuming,
                                  **({'keep_upstreams': True} if keep_upstreams else {}))
    if not specs:
        # La source d'un plan d'essais dont tout varie : ses variations jouent tout, elle les attend.
        if resuming or pipeline.played_by_variations(item):
            return []
        raise RuntimeError("aucun process à jouer pour cet élément")
    missing = [spec.key for spec in specs if spec.key not in (processes or {})]
    if missing:
        raise RuntimeError(f"process sans glu : {', '.join(missing)}")
    return [(spec.key, pipeline.function_key(spec), processes[spec.key], spec) for spec in specs]


def run_item_task(task, *, app_id: str, model, item_id: int, process=None,
                  vram_needed=None, model_key=None,
                  error_field: str = 'error_message',
                  notify_label: str = None, progress_fn=None,
                  pipeline=None, processes=None, only: str = None):
    """Exécute la glu `process` dans le squelette conventionnel. Voir le contrat en tête de
    module. `task` = la tâche Celery liée (bind=True) — requis par la garde de redélivrance.

    PLUSIEURS PROCESS (ROUTE §10.6, marche P3 palier B — 2026-10-02) : une app qui déclare un
    pipeline passe `pipeline=` (son `AppPipeline`) et `processes={clé: glu}` à la place de
    `process`. Chaque glu garde le MÊME contrat ; le squelette joue celles que le lancement
    retient (`pipeline.steps_to_run`), l'une après l'autre dans cette tâche, et tient une ligne
    d'exécution par process. Les `fields` d'un process sont écrits dès qu'il a rendu — la glu
    suivante les lit sur `item` — et sa sortie se nomme par la clé `output_ref` du retour.
    `only` (▶ par process) borne le lancement à ce process et à ses amonts périmés."""
    close_old_connections()
    logger.info(f"=== {app_id} task START | item={item_id} task={task.request.id} ===")
    try:
        item = model.objects.select_related('user').get(pk=item_id)
    except model.DoesNotExist:
        logger.error(f"[{app_id}] item #{item_id} introuvable")
        return

    from wama.common.services import batch_plan, protection_context
    protection_context.note(item)              # ce qui la protège borne tout modèle de cette tâche
    from wama.common.services.process_pipeline import LAUNCH_KEY
    from wama.common.utils.process_control import (end_passes, hold_between_passes, keeps_upstreams,
                                                   launch_settings_of, passes_of,
                                                   refuse_crash_redelivery)
    if refuse_crash_redelivery(task, item, error_field=error_field):
        logger.warning(f"[{app_id}] item #{item_id} : reprise après crash refusée — "
                       f"relancer manuellement.")
        # Une fin AVANT le premier process est une issue aussi : une card du lot qui a cédé
        # attendait peut-être celle-ci (`ROUTE §10.6` 4.5, marche 4).
        batch_plan.card_issue(item, app_id, 'ended', model_key)
        from wama.common.services import fork_follow, process_runs
        process_runs.safely(fork_follow.ended, item)
        return

    # RELANCE (RunOutcome, §16.7) — un item DÉJÀ en SUCCESS qu'on relance est le signal négatif
    # le plus net que WAMA produise : l'utilisateur avait un résultat et il en redemande un.
    # Détecté ici, avant que le statut ne repasse à RUNNING : c'est le seul instant où
    # l'information existe encore, et le détecter dans le squelette la capte pour TOUTES les
    # apps sans une ligne par app. Capture implicite au sens strict — aucun geste ajouté.
    if getattr(item, 'status', None) == 'SUCCESS':
        _signal(item, app_id, 'relance', None, {})

    ctx = TaskContext(app_id, model, item, progress_fn=progress_fn)
    set_console_domain(app_id, item)

    # ── Ressources : AU GRAIN DU PROCESS (2026-10-14) ────────────────────────────────────
    # L'attente de VRAM, la déclaration « tâche GPU en cours » et la FILE se décident désormais
    # avant chaque process, selon ce qu'il est (`ProcessSpec.gpu`) — plus avant la card entière.
    # Décision de Fabien : une conversion CPU ne réserve pas la carte, un post-traitement IA ne
    # la contourne pas ; « contrôler chaque process individuellement ». C'est la route écrite
    # (`ROUTE §10.6` 4.5 : « attente de ressources (gouverneur), ETA par process » ; nuance du
    # 15/09 : `vram_needed` « à déclarer au grain du process »), dont seule l'ETA était livrée.
    # ⚠ Corrigé le 2026-09-14 : un commentaire disait « avant `ctx.progress(0)` qui bascule
    # l'item en RUNNING » — faux, `TaskContext.progress` n'écrit que le cache et `progress`.
    # RUNNING est posé par les VUES de lancement, avant `.delay()`.
    from wama.common.models import JOB_AWAITING_RESOURCES, JOB_RUNNING
    essais = int(getattr(getattr(task, 'request', None), 'retries', 0) or 0)
    if essais and getattr(item, 'status', None) not in (JOB_AWAITING_RESOURCES, JOB_RUNNING):
        # RE-LIVRAISON (`task.retry` : attente de VRAM, ou process suivant sur une autre file)
        # alors que l'item n'attend plus et ne tourne plus : l'utilisateur l'a annulé, supprimé
        # de la file ou relancé autrement entre-temps. Le traiter quand même ferait tourner ce
        # qu'il a arrêté.
        logger.info("[%s] item #%s : report abandonné (statut %s, plus en attente de ressources)",
                    app_id, item_id, getattr(item, 'status', None))
        batch_plan.card_issue(item, app_id, 'ended', model_key)
        return

    # Un item RE-LIVRÉ après un report ne repasse par aucune vue de lancement : sans ce geste,
    # il resterait affiché « En attente de ressources » pendant tout son traitement. Seul ce
    # cas bascule — un item PENDING n'est jamais mis en cours ici.
    if getattr(item, 'status', None) == JOB_AWAITING_RESOURCES:
        model.objects.filter(pk=item_id, status=JOB_AWAITING_RESOURCES).update(status=JOB_RUNNING)
        item.status = JOB_RUNNING

    ctx.launch = getattr(getattr(task, 'request', None), 'id', '') or ''
    try:
        # Un élément SUPPRIMÉ ou déjà quitté par ce lancement (re-livraison) ne redémarre pas.
        ctx.check_current(force=True)
    except LaunchSuperseded:
        logger.info("[%s] item #%s : lancement %s remplacé ou arrêté avant de démarrer",
                    app_id, item_id, ctx.launch)
        batch_plan.card_issue(item, app_id, 'ended', model_key)
        return
    if not essais:
        # Une RE-LIVRAISON garde sa barre : ce que le lancement a déjà rendu y est compté
        # (`_launch_done`), elle ne repart pas de zéro à chaque changement de file.
        ctx.progress(0)
        # Un NOUVEAU lancement : le reste d'un lancement interrompu sans fin (worker tué) part.
        stale = cache.get(_launch_key(app_id, item_id)) or {}
        if stale and stale.get('task') != ctx.launch:
            _close_launch(app_id, item_id)
        # Le MODE du lot que le geste a choisi (séquentiel, optimisé, auto — `ROUTE §10.6` 4.5,
        # marche 4) voyage avec le lancement : noté par la vue qui lance, retenu ici dans la
        # mémoire de CE lancement, où l'ordonnanceur le lit.
        batch_plan.retain_gesture(app_id, item, ctx.launch)
    else:
        # Une re-livraison (attente, file suivante, réveil) garde la mémoire de son lancement en
        # vie : une attente longue ne la perd pas, et la réconciliation ne la croit pas perdue.
        prolong_launch(app_id, item_id)

    # L'entrée d'une card déposée n'est plus que dans le dossier connecté de l'utilisateur
    # (`light_inputs`, 2026-12-04) : elle revient ici, avant que quoi que ce soit la lise — le modèle
    # « auto » se choisit sur elle. Injoignable ou changée : le lancement échoue en le DISANT, dans le
    # `try` ci-dessous.
    from wama.common.services import light_inputs
    lost_input = None
    try:
        if light_inputs.restore(item):
            ctx.console("Entrée relue dans le dossier connecté")
    except light_inputs.InputUnreachable as exc:
        lost_input = exc
    except Exception as exc:
        logger.warning('[%s] entrée allégée de #%s : %s', app_id, item_id, exc)

    # ── Le MODÈLE de la card : installé PAR LA ROUTE avant de servir (2026-10-16) ────────────
    # `model_key` est OPTIONNEL et se déclare comme `vram_needed` : une chaîne, ou un callable
    # qui la tire de l'item (le champ varie — `model`, `ai_model`, `backend`, `tts_model` : la
    # convention n'existe pas, on ne la devine donc pas). L'installation elle-même se joue dans
    # le `try` ci-dessous (`model_readiness.ensure_installed`) : son attente et son refus y ont
    # leur traitement commun. Ici, on ne fait que lire la clé.
    # Re-livrée, la tâche garde le modèle que SON lancement a retenu : un « auto » retiré à chaque
    # livraison pourrait en tirer un autre — et en décider autrement des process qui en dépendent.
    # Dès la PREMIÈRE livraison aussi (2026-12-13, marche 3b) : l'ordonnanceur d'un lot optimisé
    # a pu tirer le modèle de cette card pour grouper ses étapes (`launch_fact`) — c'est celui-là
    # qu'elle joue. La mémoire d'un AUTRE lancement a été fermée ci-dessus.
    # La SOURCE d'un plan d'essais dont le sélecteur de modèle tient PLUSIEURS valeurs ne joue aucun
    # modèle : ses variations, chacune le sien (`WAMA_QUALITE §10.12.1` point 5) — rien n'est tiré.
    resolved_key = (launch_fact(app_id, item, 'model_key',
                                lambda: launch_model_key(model_key, item, app_id),
                                launch=ctx.launch)
                    if model_key is not None and not _models_varied(pipeline, item)
                    else None) or None
    ctx.model_key = resolved_key
    #: Une glu qui tire un modèle SECONDAIRE (celui d'un process) appelle la même brique avec ce
    #: drapeau : une installation échouée se dit au retour d'une attente au lieu d'être relancée.
    ctx.redelivered = bool(essais)

    # L'entrée d'une card créée avec une URL est téléchargée DÈS LA CRÉATION (`source_ingest`,
    # 2026-10-13) ; ici, le rattrapage : un téléchargement échoué est retenté, un téléchargement
    # en cours est ATTENDU. Les champs propres à l'app viennent du `derive` déclaré par la spec.
    try:
        from wama.common.utils.source_ingest import ensure_local_input
        ensure_local_input(item, console=ctx.console)
    except Exception as exc:
        logger.warning(f"[{app_id}] ensure_local_input({item_id}) : {exc}")

    t0 = time.time()
    label_app = notify_label or app_id.title()
    # La TÂCHE EN COURS se déclare au gouverneur (B1, 2026-09-20) : jusque-là « une tâche GPU
    # tourne » ne se lisait que dans les statuts RUNNING des tables d'app — invisible du
    # gouverneur, donc de l'attente des autres. La ligne expire avec la durée max du traitement.
    # Depuis le 2026-10-14 elle se pose autour de chaque process GPU (`token`, dans la boucle).
    from wama.common.services import resource_governor as gov
    # La DURÉE MAX de chaque étape, calculée sur ce qu'elle doit durer (décision de Fabien du
    # 2026-12-22) : la règle se lit une fois par lancement, sur la page « Seuils et limites ».
    time_rule = gov.task_time_rule()
    token = None
    # LIGNE D'EXÉCUTION du process (ROUTE §10.6 4.1, marche P3 — 2026-10-02) : une app du
    # squelette a UN process, donc une ligne. Elle porte ce que l'élément ne disait pas pendant
    # le traitement : le modèle EMPLOYÉ quand le réglage est resté « auto ». L'élément reste la
    # vérité lue par l'interface ; la ligne est écrite aux mêmes instants que lui.
    # Avec PLUSIEURS process (palier B), la boucle ci-dessous tient une ligne par process joué ;
    # `node` est le process EN COURS — c'est sa ligne qu'un échec referme.
    from wama.common.services import environment_runner, process_runs
    task_ref = getattr(getattr(task, 'request', None), 'id', '') or ''
    node = process_runs.MAIN_NODE if pipeline is None else None
    process_key = app_id
    #: Le lancement CONTINUE ailleurs (re-livraison) : sa mémoire et ses fichiers restent.
    continues = False
    #: L'ordonnanceur de lot a-t-il reçu l'ISSUE de cette livraison (`batch_plan.card_issue`) ? Une
    #: fois par livraison : à la réussite et à la cession ici, toute autre issue dans le `finally`.
    issued = False
    #: La livraison a ÉCHOUÉ : le `finally` rend à la carte ce que le calcul interrompu retenait.
    failed = False
    try:
        if lost_input is not None:
            raise lost_input
        # Le pipeline de CETTE card (ROUTE §10.6 3.2bis, marches 2-3, 2026-11-11) : l'app passe le
        # pipeline qu'elle DÉCLARE (`pipeline=PIPELINE`, aux dix apps et au générateur) ; une card
        # qui lui AJOUTE des process joue le sien (`card_pipelines`), et chaque process ajouté reçoit
        # la glu commune (`function_process`). Un ajout que le pipeline d'aujourd'hui refuse fait
        # échouer le lancement EN LE DISANT, jamais jouer le déclaré en silence.
        if pipeline is not None:
            from wama.common.services import card_pipelines, function_process
            pipeline = card_pipelines.card_pipeline(item, pipeline, strict=True)
            processes = function_process.with_added_glues(pipeline, processes)
        # Le modèle de la card absent : la ROUTE l'installe (garde d'espace, journal, jeton), la
        # card le dit, la tâche rend son worker et revient (`ServiceNotReady`) — décision de Fabien
        # du 2026-10-16, `model_readiness`. HORS du garde de durée : un téléchargement de 20 Go
        # n'est pas du temps de traitement.
        ctx.ensure_model(resolved_key)
        # Avant la première étape et entre deux étapes, le plancher ; chaque étape réarme le garde
        # avec SA durée max (ci-dessous). Un chargement de modèle recule l'échéance, et la ligne
        # « tâche en cours » de l'étape avec elle.
        with _time_guard(time_rule.between_s, rule=time_rule) as guard:
            guard.on_extend = lambda seconds: token and gov.task_extend(token, seconds)
            # Un PASSAGE d'une répétition refait TOUT : ne rejouer que ce qui n'était plus à jour (un
            # résumé échoué) mesurerait deux fois le même résultat. Re-livrée, la tâche poursuit SON plan.
            # Le lancement REPREND-il ? Il est RE-LIVRÉ (`ctx.redelivered` : attente, changement de
            # file) et ses lignes portent déjà sa tâche (le plan de la première livraison) — Celery
            # garde l'identifiant à travers une re-livraison.
            def planned_by_this_task():
                return (pipeline is not None
                        and any(row.task_id == task_ref for row in pipeline.rows(item).values()))
            planned_here = planned_by_this_task()
            resuming = only is None and ctx.redelivered and planned_here
            if pipeline is not None and only is None and not resuming:
                # Relance COMPLÈTE : ce qu'un process désactivé avait rendu quitte la card, libéré
                # et annoncé (`AppPipeline.release_absent`, décision de Fabien du 2026-10-22).
                # Jugé au modèle de CE lancement, celui que `steps_to_run` lit — et jamais à une
                # REPRISE, qui n'est pas une relance (card #3199, 2026-12-20) : sous « auto » le
                # modèle demandé est inconnu (None), la partition réduite que le YuE2 tiré IMPOSE ne
                # comptait plus — ligne effacée et fichier libéré à chaque changement de file, la
                # reprise la rejouait, et la card bouclait gpu → default → gpu sans fin.
                process_runs.safely(pipeline.release_absent, item, resolved_key)
                planned_here = planned_by_this_task()
            again = (pipeline is not None and only is None and bool(passes_of(item, app_id))
                     and not planned_here)
            # Parti d'une SÉLECTION de cards (`process_views.start_on_selection`), le ▶ d'une étape
            # reprend ce que ses amonts ont rendu, même périmés — et le DIT (2026-12-24).
            kept = pipeline is not None and only is not None and keeps_upstreams(item, only)
            steps = _selected_steps(app_id, item, process, pipeline, processes, resolved_key,
                                    only=only, again=again, resuming=resuming, keep_upstreams=kept)
            if kept:
                _say_kept_upstreams(ctx, pipeline, item, resolved_key, only, steps)
            # La SOURCE d'un plan d'essais (`WAMA_QUALITE §10.12.1` point 5) : ses variations jouent
            # les étapes qui varient ; elle, son amont commun, puis elle les attend (après la boucle).
            awaiting = (pipeline is not None and only is None
                        and bool(pipeline.played_by_variations(item)))
            # Une reprise sans plus rien à jouer s'achève comme un lancement terminé (ci-dessous) :
            # ni étape, ni ligne à refermer.
            res, spec, t_step, lived = {}, None, time.time(), None
            # Ce que chaque process avait RENDU, lu AVANT que le plan ne repasse ses lignes en
            # attente : la photo de son dernier succès (ou d'un succès devenu périmé), offerte à
            # sa glu (`ctx.previous_snapshot`) pour qu'elle sache ce qui a changé depuis. Après une
            # re-livraison, le plan de la 1ʳᵉ livraison est déjà posé : `rendered_before` reconnaît
            # les lignes que CE lancement a annoncées (2026-10-14, mesuré sur le live).
            rows_before = pipeline.rows(item) if pipeline is not None else {}
            prior = {key: row for key, row in rows_before.items()
                     if process_runs.rendered_before(row, task_ref)}
            if pipeline is not None:
                # Le PLAN du lancement sur les lignes (2026-10-05) : chaque process retenu passe
                # `PENDING` (« son tour n'est pas venu ») et porte cette tâche. C'est ce qui dit,
                # pendant le traitement, ce que joue CE lancement — un ▶ borné n'en joue qu'une
                # partie — et donc ce que la vue de progression additionne (ETA par process).
                process_runs.safely(process_runs.plan, item,
                                    [(node_, key_, _line_kind(spec_))
                                     for node_, key_, _glue, spec_ in steps],
                                    task_id=task_ref)
            # Ce que le lancement a déjà rendu lors d'une livraison précédente : sa part de barre
            # et ses secondes restent comptées (`_launch_done`).
            done_share, done_seconds, used = _launch_done(pipeline, item, task_ref, steps)
            # Les modèles que le signal `produit` nommera : ceux des process joués, par la règle de
            # leur ligne (`_executed_models`) — les lignes déjà rendues les portent (`_launch_done`).
            named = list(used)
            ctx.served = named          # la MÊME liste : un échec en aval lit ce qui a déjà servi
            total_share = (done_share
                           + sum(spec.share if spec is not None else 1 for *_x, spec in steps)) or 1
            written, carried_label = {}, None
            # L'empreinte que chaque process DÉCLARE de sa sortie (`output_fingerprint`), par clé
            # de process : la révision de la card la garde (reste 1 de 8a, 2026-12-01).
            fingerprints = {}
            # Le modèle de la card a-t-il été tiré DISTANT ? (étape 4 de `ROADMAP §8d`)
            from wama.model_manager.services.cloud_models import is_cloud_key
            card_remote = is_cloud_key(resolved_key)
            for index, (node, process_key, glue, spec) in enumerate(steps):
                # La durée max de CETTE étape : ce que son TRAVAIL doit durer, modèle supposé
                # chargé, MESURÉ seulement (`step_eta_seconds(model_loaded=True, measured_only=True)`
                # — sa dernière durée sur cette card, sinon l'appris), multiplié par le facteur de
                # la règle, jamais sous le plancher ; jamais mesurée, la durée de repli : un a priori
                # n'a pas l'ordre de grandeur d'une vidéo (revérification du 2026-12-23). Un
                # chargement de son modèle se juge sur SA durée apprise (`step_load_seconds`).
                try:
                    expected = load_expected = None
                    if spec is not None:
                        expected = process_runs.step_eta_seconds(
                            spec, item, rows_before.get(spec.key), model_loaded=True,
                            measured_only=True)
                        load_expected = process_runs.step_load_seconds(spec, item)
                except Exception:             # une estimation ne casse pas un traitement
                    logger.warning("[%s] durée prévue de « %s » illisible", app_id, process_key,
                                   exc_info=True)
                guard.rearm(time_rule.limit_s(expected), expected, load_expected)
                ctx.check_current(force=True)     # arrêté ou relancé entre deux process
                # À la FRONTIÈRE de deux étapes — et avant la première, à la première livraison —,
                # la card CÈDE quand cette étape appartient à un cycle de lot dont le tour n'est pas
                # venu (`ROUTE §10.6` 4.5) : en attente, sans finir ; l'ordonnanceur la réveillera,
                # et elle reprendra son plan par la re-livraison commune. Réveillée (re-livrée), elle
                # ne se redemande rien avant sa première étape : le réveil a tranché.
                if index or not ctx.redelivered:
                    waiting = batch_plan.must_yield(item, app_id, node, model_key)
                    if waiting and batch_plan.yield_card(task, ctx, item, error_field=error_field,
                                                         message=waiting, queue=_delivered_on(task)):
                        continues = issued = True
                        batch_plan.card_issue(item, app_id, 'yielded', model_key)
                        return
                # La source d'un plan d'essais arrive à la FUSION (`ProcessSpec.fuses_variations`) :
                # ses variations doivent avoir rendu avant qu'elle fusionne, puis joue l'aval sur la
                # meilleure version (`ROUTE §10.6` 4.5). Même attente qu'après un plan sans fusion.
                if awaiting and spec is not None and spec.key in pipeline.from_fusion():
                    awaiting = False
                    if _await_variations(task, ctx, item, app_id, pipeline, error_field, model_key):
                        continues = issued = True
                        return
                share = spec.share if spec is not None else 1
                # ── Le process sur SA file, avec SA VRAM, déclaré s'il tient la carte ────────
                # Une glu sans déclaration (`spec` None) garde la règle d'avant : elle est
                # comptée GPU, et ne change pas de file.
                foreign = spec is not None and not pipeline.employs_card_model(spec)
                gpu = _step_needs_the_card(pipeline, spec, ctx, card_remote)
                queue = queue_of(spec, gpu)
                delivered = _delivered_on(task)
                if queue and delivered and delivered != queue:
                    _hand_over_to(task, app_id, queue, ctx)
                if gpu:
                    _give_way(task, ctx, item, model, item_id, app_id, error_field, node=node,
                              process_key=process_key)
                ctx.change_queue = functools.partial(
                    _follow_the_model, task, ctx, pipeline, spec, gpu)
                # Le besoin VRAM d'un process qui emploie le modèle de la card est celui de ce
                # modèle, attendu ICI. Un process qui en emploie un AUTRE n'en hérite pas (2026-12-10,
                # lot #3871 : la cohérence attendait 11,6 Go pour Whisper, que son propre LLM
                # occupait) : il attend la place du modèle qu'il charge, au moment où sa glu le
                # nomme (`ctx.ensure_model` → `ctx.await_vram`). Un besoin que l'app DÉCLARE
                # (`vram_needed`) vaut pour tous ses process GPU, comme avant.
                need = (_vram_need(item, vram_needed, None if foreign else resolved_key, ctx)
                        if gpu else None)
                if gpu and not foreign:
                    need = (need or 0.0) + _missing_room_gb(ctx, process_key) or None
                ctx.await_vram = (functools.partial(
                    _await_vram_for_step, task, ctx, item, model, item_id, app_id, error_field,
                    node=node, process_key=process_key, since=time.time()) if gpu and foreign else None)
                if need:
                    try:
                        refused = _differer_faute_de_vram(
                            task, ctx, item, model, item_id, app_id, need, error_field,
                            node=node, process_key=process_key,
                            keep=() if foreign else (resolved_key,))
                    except Exception as signal:       # le report : `task.retry`
                        raise _HandOver(signal) from None
                    if refused:
                        return
                if gpu:
                    # La ligne expire avec la durée max de l'étape (prolongée à chaque chargement,
                    # `guard.on_extend`) ; sans durée max (facteur 0), elle vit autant que son worker.
                    token = gov.task_started(app_id, item_id, need or 0.0,
                                             max_s=guard.limit_s,
                                             process=spec.key if spec is not None else '')
                if spec is not None:
                    ctx.enter_step(spec.key, 100.0 * done_share / total_share,
                                   100.0 * (done_share + share) / total_share)
                    ctx.snapshot = pipeline.snapshot(spec, item)
                    ctx.previous_snapshot = (dict(prior[spec.key].settings_snapshot or {})
                                             if spec.key in prior else None)
                    ctx.launch_settings = launch_settings_of(item, spec.key) if only == spec.key else {}
                    ctx.previous_launch_settings = dict(
                        (prior[spec.key].output_summary or {}).get(LAUNCH_KEY) or {}
                        if spec.key in prior else {})
                    ctx.cut_inputs = tuple(spec.cut_inputs)
                # Ce qu'un échec de ce process nommera (`_failure`) : la règle de sa ligne.
                ctx.step_uses_card_model = spec is None or pipeline.employs_card_model(spec)
                process_runs.safely(
                    process_runs.start, item, node, process_key=process_key,
                    kind='app' if spec is None else _line_kind(spec),
                    settings_snapshot=ctx.snapshot if spec is not None else None,
                    # Le modèle de la CARD n'est celui de la ligne que pour une étape qui l'EMPLOIE
                    # (`AppPipeline.employs_card_model`) — les autres nomment le leur (`ensure_model`).
                    model_key=(resolved_key if spec is None or pipeline.employs_card_model(spec)
                               else '') or '',
                    task_id=task_ref)
                # Ce que l'étape va réécrire et qu'autre chose POINTE (une version, une card qui l'a
                # reçu) est mis de côté, ses liens le suivent : le passage écrit un nouveau fichier,
                # jamais par-dessus un fichier pointé (`queue_duplication.set_aside_shared`, 2026-12-21).
                _bring_outputs_home(item, spec)
                _set_aside_outputs(app_id, item, spec)
                t_step = time.time()
                # Le chargement de modèle VÉCU par l'étape (ici, dans un service, par Ollama) : sa
                # durée de TRAVAIL ne le compte pas — ni la durée apprise, ni celle que garde la ligne,
                # que relit la durée max de la prochaine fois (revérification du 2026-12-23).
                try:
                    # Le modèle de la card s'exécute dans un AUTRE environnement (dérivé de ce qu'il
                    # exige, multi-venv) : la glu de ce process s'exécute dans le service de cet
                    # environnement ; tout le reste (file, carte, lignes, re-livraison) reste ici.
                    elsewhere = (environment_runner.model_environment(resolved_key)
                                 if spec is None or pipeline.employs_card_model(spec) else '')
                    with model_loads.window() as lived:
                        res = ctx.learnable(environment_runner.run_glue(elsewhere, glue, item, ctx)
                                            if elsewhere else glue(item, ctx))
                except WAITS:
                    # Une ATTENTE n'est pas un échec, même d'un process optionnel : la tâche
                    # revient (2026-10-18 — un modèle qu'un résumé tire s'installait, et la card
                    # l'aurait lu comme un résumé en échec).
                    raise
                except Exception as exc:
                    if gpu:
                        _retry_with_room(
                            task, ctx, item, model, item_id, app_id, error_field, exc, node=node,
                            process_key=process_key,
                            model_key=(ctx.step_models[-1] if ctx.step_models else '') if foreign else resolved_key)
                    # Le degré EFFECTIF : un optionnel que le modèle de ce lancement IMPOSE
                    # (`required_by`) est requis — la partition réduite que YuE2 doit suivre.
                    if spec is None or pipeline.degree_of(spec, resolved_key) != process_runs.OPTIONAL:
                        raise
                    # Un process OPTIONNEL en échec ne fait pas échouer la card (règle 4.4) : sa
                    # ligne le dit, la console aussi, et la suite continue. C'est ce que le
                    # transcriber avalait (résumé en échec, élément en succès, aucune trace sur
                    # la card) — la card « reste à compléter », ▶ ne rejouera que lui.
                    logger.warning("[%s] item #%s : process optionnel « %s » en échec : %s",
                                   app_id, item_id, spec.key, exc)
                    process_runs.safely(process_runs.fail, item, node, str(exc)[:500],
                                        process_key=process_key)
                    ctx.console(f"Avertissement : « {spec.label or spec.key} » a échoué ({exc}) — "
                                f"le reste du traitement continue.", level='warning')
                    done_share += share
                    res, node = {}, None      # rien à refermer en succès pour ce process
                    continue
                finally:
                    # Le process a rendu (ou levé) : il ne tient plus la carte.
                    if token:
                        gov.task_finished(token)
                        token = None
                        # Ce que son calcul garde sans s'en servir est à la carte (2026-12-28).
                        gov.release_cached_vram()
                # Entre deux étapes, le plancher : ce qui suit (écritures, ligne, ETA) ne court pas
                # sur le reste de l'étape finie (revérification du 2026-12-23).
                guard.rearm(time_rule.between_s)
                named += [k for k in _executed_models(res, ctx, spec, pipeline, ctx.model_key)
                          if k and k not in named]
                written.update(res.get('fields') or {})
                if res.get('output_fingerprint'):
                    fingerprints[process_key or ''] = str(res['output_fingerprint'])
                if res.get('label'):
                    carried_label = res['label']
                if index == len(steps) - 1 and not awaiting:
                    break             # le DERNIER process rend la card : flux de succès ci-dessous
                # Ce que rend un lancement remplacé n'est plus celui de la card : rien ne s'écrit.
                ctx.check_current(force=True)
                # Un process INTERMÉDIAIRE a rendu : ses champs sont écrits tout de suite (la glu
                # suivante les lit sur `item`, et ils survivent à l'échec d'un aval), sa ligne
                # passe en succès, son ETA s'apprend — sans attendre la fin de la card.
                if res.get('fields'):
                    model.objects.filter(pk=item_id).update(**res['fields'])
                    for name, value in res['fields'].items():
                        setattr(item, name, value)
                    _follow_written_content(item, res['fields'])
                process_runs.safely(
                    process_runs.succeed, item, node, process_key=process_key,
                    output_ref=res.get('output_ref') or '',
                    model_key=(_step_models(res, ctx, spec, pipeline) or [None])[0],
                    output_summary=_with_load(
                        _line_summary(res, spec, item, pipeline,
                                      _line_models(res, ctx, spec, pipeline, resolved_key)), lived),
                    # La photo des réglages telle que la glu les LAISSE (elle a pu en ajuster un).
                    settings_snapshot=pipeline.snapshot(spec, item) if spec is not None else None)
                _record_eta(res.get('eta'), _work_seconds(t_step, lived), item,
                            next(iter(_line_models(res, ctx, spec, pipeline, resolved_key)), None))
                if res.get('label'):
                    ctx.console(res.get('console_success') or f"✓ {res['label']}", level='info')
                done_share += share
            if awaiting:
                # L'amont commun est rendu (sa dernière ligne refermée ci-dessus) et le pipeline ne
                # fusionne rien : la source attend ses variations ici, à la fin de son plan.
                node = None
                if _await_variations(task, ctx, item, app_id, pipeline, error_field, model_key):
                    continues = issued = True
                    return
        last_model = next((k for k in _step_models(res, ctx, spec, pipeline) if k), None)
        last_line_models = _line_models(res, ctx, spec, pipeline, resolved_key)
        last_summary = _with_load(_line_summary(res, spec, item, pipeline, last_line_models), lived)
        if kept and spec is not None and spec.key == only:
            # L'étape a été rendue sur des amonts périmés REPRIS avec l'accord de l'utilisateur :
            # sa ligne le retient, et reste à jour tant qu'ils ne sont pas rejoués (2026-12-24).
            from wama.common.services.process_pipeline import KEPT_KEY
            held_upstreams = process_runs.safely(pipeline.kept_upstreams, spec, item)
            if held_upstreams:
                last_summary = {**(last_summary or {}), KEPT_KEY: held_upstreams}
        last_fields = dict(res.get('fields') or {})
        # Ce que la CARD a produit = ce que tous ses process joués ont écrit et employé — les modèles
        # par la MÊME règle que le signal `produit` (`named`, troisième relecture à neuf) ; son nom
        # lisible est le dernier qu'un process a donné (le dernier process peut ne rien nommer).
        res = dict(res, fields=written, models=named or res.get('models'), fingerprints=fingerprints)
        if not res.get('label') and carried_label:
            res['label'] = carried_label
        ctx.check_current(force=True)         # le succès d'un lancement remplacé ne s'écrit pas
        fields = dict(written)
        fields['status'] = 'SUCCESS'
        if _has_field(model, error_field) and error_field not in written:
            # Le message d'une ATTENTE (installation, service — `ServiceNotReady`) n'est pas une
            # erreur : une card réussie le gardait (« Installation … en cours », 2026-11-11).
            fields[error_field] = ''
        if _has_field(model, 'progress'):
            fields['progress'] = 100
        if _has_field(model, 'processing_seconds'):
            fields['processing_seconds'] = round(done_seconds + time.time() - t0, 1)
        hold_between_passes(item)
        model.objects.filter(pk=item_id).update(**fields)
        if last_fields:
            for name, value in last_fields.items():
                setattr(item, name, value)
            _follow_written_content(item, last_fields)
        if node is not None:          # None : le dernier process, optionnel, a échoué (ligne déjà dite)
            final_snapshot = None
            if spec is not None:
                for name, value in (last_fields or {}).items():
                    setattr(item, name, value)
                final_snapshot = pipeline.snapshot(spec, item)
            process_runs.safely(process_runs.succeed, item, node, process_key=process_key,
                                output_ref=res.get('output_ref') or '',
                                model_key=last_model, output_summary=last_summary,
                                settings_snapshot=final_snapshot)
        ctx.enter_step(None, 0, 100)
        ctx.progress(100)
        measures = _measure_against_reference(app_id, model, item_id, ctx)
        if pipeline is not None and not any(
                row.task_id == task_ref and pipeline.employs_card_model(pipeline.spec(key))
                for key, row in pipeline.rows(item).items()):
            # Le modèle de la card n'a pas rejoué (un résumé refait) : la même mesure, reconduite — pas un
            # passage de plus pour la dispersion (`result_evaluation._measured_passes`).
            measures = {metric: {**measure, 'carried': True} for metric, measure in measures.items()}
        if pipeline is not None:
            _measure_without_reference(app_id, model, item_id, ctx, task_ref)
        nom = res.get('label') or _item_label(item, item_id)
        ctx.console(res.get('console_success') or f"✓ Terminé : {nom}", level='info')
        logger.info(f"=== {app_id} task DONE | item={item_id} ===")
        # Le modèle que la LIGNE nomme (celui de la card pour une étape qui l'emploie) : `last_model`
        # ne le dit que si la glu le renvoie, et la vitesse du modèle principal ne s'apprenait pas.
        _record_eta(res.get('eta'), _work_seconds(t_step, lived), item,
                    next(iter(last_line_models), None) or last_model)
        # Signal d'exécution (RunOutcome, §16.7) : la LIGNE DE BASE de toute boucle
        # d'auto-amélioration — sans elle, un « corrigé » ou un « supprimé » plus tard ne se
        # rattache à aucune production. Posée ici, dans le squelette commun, elle couvre d'un
        # coup toutes les apps qui l'ont adopté. La glu DÉCLARE les modèles qu'elle a employés
        # via `models` (même motif que `eta`) ; sans déclaration, le fait nomme le modèle de la card
        # (depuis le 2026-12-25 — il restait vide), et une passe SANS modèle (`no_model`) n'en nomme aucun.
        # Le PASSAGE d'une répétition entre dans ce fait (marche 5 de l'ordonnanceur, 2026-12-14) : la
        # révision s'y rattache, c'est le compte durable que l'ordonnanceur relit (`batch_plan._counted_passes`).
        # Les modèles se nomment par la règle de la ligne de chaque process joué (`_executed_models`) :
        # le taux d'échec d'un modèle compte ses réussites et ses échecs de la même façon.
        outcome = _signal(item, app_id, 'produit', named,
                          {'secondes': round(done_seconds + time.time() - t0, 1),
                           **batch_plan.pass_detail(app_id, item, ctx.launch)})
        # RÉVISION (marche 8a) : l'état que ce résultat donne à l'élément, rattaché au fait
        # `produit` — posée ici, elle vaut pour toutes les apps du squelette sans une ligne par app.
        _revision(model, item_id, app_id, outcome, res, measures)
        # Une RÉPÉTITION (2026-12-04) : ce passage est tracé et mesuré. Le dépôt des sorties et la
        # notification attendent le dernier. L'issue va à l'ordonnanceur de lot, qui garde le passage
        # en version, lance le suivant quand toutes les cards du lot ont fini celui-ci (marche 5,
        # 2026-12-14) et réveille les cards dont le tour est venu (2026-12-13).
        following = batch_plan.card_issue(item, app_id, 'success', model_key)
        issued = True
        if following:
            ctx.console(following)
            return
        _place_outputs(model, item_id)
        from wama.common.services import fork_follow
        process_runs.safely(fork_follow.ended, item)         # les versions qui la suivent reçoivent ce résultat
        # La notification nomme la CARD, pas le dernier process (2026-12-04 : « Reader — « Markdown »
        # terminé », deux fois, pour deux images) ; sans nom à elle, ce que le process a rendu.
        from wama.common.utils.batch_views import element_label
        _notify(item, label_app, element_label(item) or nom, True, app_id=app_id)
    except LaunchSuperseded:
        # L'utilisateur a ARRÊTÉ ou RELANCÉ l'élément (`process_control.begin_processing`, après
        # confirmation) : ce lancement se retire sans rien écrire — le statut, les lignes et la
        # barre appartiennent désormais à celui qui l'a remplacé, ou à l'arrêt qui les a posés.
        logger.info("[%s] item #%s : lancement %s remplacé ou arrêté — retiré sans rien écrire",
                    app_id, item_id, ctx.launch)
        ctx.console("Traitement précédent arrêté : il a été remplacé ou interrompu.", level='info')
    except _StepRefused:
        pass                          # le refus est déjà écrit et dit (`_await_vram_for_step`)
    except _HandOver as handover:
        # La tâche est RE-LIVRÉE (attente de VRAM, ou process suivant sur l'autre file) : rien
        # n'a échoué. Le signal de Celery sort tel quel — c'est lui qui dit au worker « réessayé ».
        continues = True
        raise handover.signal from None
    except TaskTimeLimitExceeded as stop:
        # Arrêt PROPRE d'une étape jugée bloquée : échec RELANÇABLE, dit avec ce qui était prévu
        # et ce qui a été laissé, rien de classé comme une erreur du modèle. Le calcul a été
        # interrompu en cours : ce qu'il tenait sur la carte se rend aussi (`finally`).
        failed = True
        msg = stop.message()
        logger.warning(f"{app_id} task TIME LIMIT | item={item_id}: {round(stop.limit_s)} s "
                       f"laissées, {round(stop.expected_s or 0)} s prévues")
        fields = {'status': 'FAILURE'}
        if _has_field(model, error_field):
            fields[error_field] = msg
        model.objects.filter(pk=item_id).update(**fields)
        if node is not None:
            process_runs.safely(process_runs.fail, item, node, msg, process_key=process_key)
        nom = _item_label(item, item_id)
        ctx.console(f"✗ {msg}", level='error')
        _signal(item, app_id, 'echec', *_failure(ctx, 'duree_max', msg))
        end_passes(item)
        _notify(item, label_app, nom, False, detail=msg, app_id=app_id)
    except ServiceNotReady as wait:
        # Pas un échec : on rend le worker et on reviendra. La card reste « en cours » (le
        # lanceur l'y a mise) et son message dit l'attente ; la ligne du process, elle, attend.
        from celery.exceptions import MaxRetriesExceededError
        # Les ATTENTES se comptent dans la mémoire du lancement, pas sur le compteur de
        # re-livraisons de Celery : celui-ci compte aussi les changements de file, les attentes de
        # VRAM et les réveils de l'ordonnanceur de lot — qui auraient raccourci la borne de
        # l'attente d'un service (revérification de la marche 3, 2026-12-13 ; marche 4).
        attempt = (int(ctx.recall(SERVICE_WAITS, 0) or 0) + 1 if ctx.launch
                   else _deliveries_so_far(task) + 1)
        if ctx.launch:
            ctx.remember(SERVICE_WAITS, attempt)
            if wait.room_gb:
                missed = dict(ctx.recall(OOM_ROOM) or {})
                if process_key in missed:          # reparti avec cette place, il en a manqué encore
                    attempt = wait.max_attempts + 1
                # Demander plus que la carte ne peut faire serait un refus : la reprise tente alors sa chance.
                fits, _others = _fits_with(ctx.step_models[-1] if ctx.step_models else resolved_key, wait.room_gb)
                ctx.remember(OOM_ROOM, {**missed, process_key: wait.room_gb if fits else 0.0})
        msg = (f"{wait} — nouvelle tentative dans {wait.countdown} s "
               f"({attempt}/{wait.max_attempts})")
        if _has_field(model, error_field):
            model.objects.filter(pk=item_id).update(**{error_field: msg})
        if node is not None:
            process_runs.safely(process_runs.await_resources, item, node,
                                process_key=process_key, task_id=task_ref)
        ctx.console(msg, level='warning')
        logger.info("[%s] item #%s : %s", app_id, item_id, msg)
        try:
            continues = True
            if attempt > wait.max_attempts:
                raise MaxRetriesExceededError()
            raise task.retry(countdown=wait.countdown, max_retries=WAIT_RETRIES_UNLIMITED)
        except MaxRetriesExceededError:
            continues = False
            msg = wait.abandon_message()
            fields = {'status': 'FAILURE'}
            if _has_field(model, error_field):
                fields[error_field] = msg
            model.objects.filter(pk=item_id).update(**fields)
            if node is not None:
                process_runs.safely(process_runs.fail, item, node, msg, process_key=process_key)
            ctx.console(f"✗ {msg}", level='error')
            _signal(item, app_id, 'echec', *_failure(ctx, 'service_indisponible', msg))
            end_passes(item)
            _notify(item, label_app, _item_label(item, item_id), False, detail=msg, app_id=app_id)
    except Exception as exc:
        failed = True
        msg = str(exc)[:500]
        logger.exception(f"{app_id} task ERROR | item={item_id}: {exc}")
        fields = {'status': 'FAILURE'}
        if _has_field(model, error_field):
            fields[error_field] = msg
        model.objects.filter(pk=item_id).update(**fields)
        if node is not None:
            process_runs.safely(process_runs.fail, item, node, msg, process_key=process_key)
        nom = _item_label(item, item_id)
        ctx.console(f"✗ Erreur ({nom}) : {msg}", level='error')
        # Un échec est un fait aussi informatif qu'un succès : un modèle qui échoue souvent sur
        # un type d'entrée doit finir par se voir. Le message reste tel quel ; le modèle en cause et
        # la classe de l'échec s'y ajoutent (2026-12-25, `_failure`) : sans modèle, il ne comptait pour
        # aucun modèle.
        _signal(item, app_id, 'echec', *_failure(ctx, '', msg))
        end_passes(item)
        _notify(item, label_app, nom, False, detail=msg, app_id=app_id)
    finally:
        if token:                     # un process GPU interrompu hors de sa glu (durée max)
            gov.task_finished(token)
        if failed:
            # L'erreur est relâchée ici (fin de l'`except`) : ce que son calcul retenait sur la
            # carte peut repartir — sans quoi le worker la garde pleine pour tous (2026-12-16).
            gov.release_cached_vram()
        if not continues:
            _close_launch(app_id, item_id, ctx.launch)
        if not issued:
            # Toute autre issue — échec, arrêt, durée max, refus, re-livraison — va aussi à
            # l'ordonnanceur : une card qui s'arrête ou attend libère le tour des autres.
            batch_plan.card_issue(item, app_id, 'continues' if continues else 'ended', model_key)
            if not continues:
                from wama.common.services import fork_follow
                process_runs.safely(fork_follow.ended, item)     # une version reçoit ce qui attendait son passage
