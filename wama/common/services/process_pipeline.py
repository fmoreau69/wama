"""
Pipeline DÉCLARÉ d'une app — la pièce du moteur commun qui dit « cette card porte PLUSIEURS
process, dans cet ordre, et voici lesquels sont à (re)jouer ». Doc :
`WAMA_APP_GENERATION_ROUTE.md §10.6` points 3.2, 4.3 à 4.5 (marche P3, palier B) et décision n°11.

D'OÙ ÇA VIENT. Rien n'est inventé ici : c'est le registre des passes du cam_analyzer
(`wama_lab/cam_analyzer/utils/pass_tracking.py` — `Pass`, `pipeline_graph`, `pipeline_manifest`,
`recompute_stale`, le lancement ciblé) rendu indépendant de la session et de la caméra. Une app
déclare ses process comme le cam_analyzer déclare ses passes :

    PIPELINE = register_app_pipeline('composer', (
        ProcessSpec('plan', watched=('prompt', 'model'), applies=_plans_a_score),
        ProcessSpec('render', depends_on=('plan',), watched=('prompt', 'model', 'duration')),
    ), label='Composer — partition puis rendu')

  • chaque process est un nœud `function` du catalogue (`FunctionSpec binding: app`, clé
    `<app>.<clé>` — déclaré par l'app dans son `function_specs.py`) ;
  • le registre S'EXPORTE en manifeste `pipeline` (`register_pipeline_source`) : il s'ouvre au
    studio comme tout pipeline (« UNE représentation, DEUX éditeurs ») ;
  • l'exécution reste au squelette de tâche (`task_skeleton.run_item_task(pipeline=…,
    processes={clé: glu})`), qui joue les process retenus dans UNE tâche Celery — chacun sur la
    file que dit son drapeau `gpu` : la tâche se re-livre à l'autre file entre deux process
    (2026-10-14, cf. `gpu` ci-dessous) ;
  • l'état de chaque process vit sur sa ligne (`process_runs`), l'état de la card s'en DÉDUIT.

CE QUE CE MODULE DÉCIDE
  • l'ORDRE : celui du graphe (`manifests/builtin/pipeline.topo_order` — le tri du canvas) ;
  • ce qui est PÉRIMÉ (`refresh`) : un réglage surveillé a changé, la sortie d'un amont a été
    remplacée, un amont est lui-même périmé — `process_runs.stale_nodes` ;
  • ce qu'un lancement JOUE (`steps_to_run`) : les process qui ne sont pas à jour et tout leur
    aval ; une card entièrement à jour qu'on relance rejoue tout.

⚠ FRONTIÈRE (gardée par `tests_process_states`) : `STALE` est l'état d'une LIGNE. L'élément
garde ses cinq états tant que l'interface le lit (marche P6) — `card_state()` rend l'état
déduit à qui veut l'afficher, ce module ne l'écrit pas dans `status`.
"""
from __future__ import annotations

import itertools
import os
from functools import lru_cache
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Callable

from wama.common.models import (JOB_AWAITING_RESOURCES, JOB_PENDING, JOB_RUNNING, JOB_STALE,
                                JOB_SUCCESS)
from wama.common.services import process_runs
from wama.common.services.process_runs import OPTIONAL, REQUIRED
from wama.common.utils.durations import format_clock, format_elapsed

#: Clé de la photo qui porte l'empreinte des sorties d'amont (« entrée remplacée », point 4.3).
#: Le `@` l'écarte de tout nom de réglage.
UPSTREAM_KEY = '@upstream'
#: Clé de `output_summary` : les amonts PÉRIMÉS que le lancement de la ligne a REPRIS tels quels,
#: avec l'accord de l'utilisateur (« ne pas rejouer », `steps_to_run(keep_upstreams=)`) —
#: `{amont: l'exécution reprise}` (`_run_mark`). La ligne reste à jour tant qu'ils ne sont pas
#: rejoués (`AppPipeline.refresh`, décision de Fabien du 2026-12-24). Elle s'efface au lancement
#: suivant de la ligne (`process_runs.start`).
KEPT_KEY = 'kept_upstreams'
#: Clé de `output_summary` : les réglages que la ligne a pris pour CE rendu seul, sans ceux de la card
#: (`ctx.launch_settings` — une sélection de cards, `process_views.start_on_selection`) ; la glu qui
#: les a employés les rend (`launch_settings`). Ils ne sont pas dans la PHOTO : elle dit les réglages
#: de la card, et le rendu reste à jour tant que ceux-là ne changent pas.
LAUNCH_KEY = 'launch_settings'
#: Clé de la photo d'un process AJOUTÉ par la card qui porte les réglages de son NŒUD (ROUTE §10.6
#: 3.2bis marche 4) : ils ne sont pas des champs de l'élément, ils vivent dans l'ajout de la card.
NODE_KEY = '@node'
#: Clé de la photo qui porte la COUPE des entrées qu'un process reçoit coupées (`cut_inputs`,
#: `ROUTE §10.7.14 ⑱`) : `{port: plages masquées}` — les gestes de la card vivent dans l'emploi de
#: son fichier (la table des entrées), pas dans un de ses champs.
CUT_KEY = '@cut'
#: Clé de la photo qui porte les PISTES des réglages qui varient dans le temps et que le process
#: honore (`ProcessSpec.over_time`, `ROUTE §10.7.15` ①) : `{réglage: images clés}` — elles vivent
#: dans la table commune des pistes (`services/setting_tracks`), pas dans un champ de l'élément.
TRACKS_KEY = '@tracks'
#: Clé de la photo d'un process qui FUSIONNE les variations de la card (`ProcessSpec.fuses_variations`,
#: `WAMA_QUALITE §10.12.1` point 7) : `{variation: {amont: empreinte}}` — ses MEMBRES (les variations
#: actives) et ce qu'ils ont rendu. Une variation relancée, corrigée ou désactivée PÉRIME la fusion.
MEMBERS_KEY = '@members'

#: Clé de la photo d'un process qui COMPOSE les parties de la card (`ProcessSpec.composes_derived`) : `{rôle: {file,
#: start, cut}}` des parties AJOUTÉES qui comptent (`services/added_parts`, 2026-12-31) — les parties séparées sont déjà
#: dans la photo, par l'amont qui les rend.
PARTS_KEY = '@parts'

#: Les formes du résultat lisible d'un process (`ProcessSpec.result_format`) : '' = texte brut.
RESULT_FORMATS = ('', 'markdown', 'coherence', 'segments', 'timed_words')
#: Les formes lues dans un FICHIER DE DONNÉES des `outputs` du process, quand il ne déclare pas de
#: `result` (2026-11-18 — Fabien : les faces « Paroles de l'entrée » et « Pistes séparées »
#: disaient « Preview not available ») : `{forme: (fichier JSON) -> résultat}`. Une forme y entre
#: une fois, toute étape qui la déclare en profite.
FILE_FORMATS = ('timed_words',)


def _clock(seconds) -> str:
    """« 0:05.120 » — la plage des tours de parole, l'horloge commune à la milliseconde
    (`durations.format_clock`, 2026-11-19 : écrite ici sans les heures)."""
    return format_clock(float(seconds or 0), 3)


def words_segments(words, gap: float = 1.2, longest: int = 14) -> list:
    """Des MOTS HORODATÉS (`[{word, start, end}]`, les paroles d'une chanson, un alignement) en
    LIGNES lisibles (`subtitles.word_lines`, la coupe des sous-titres), à la forme des tours de parole
    (`[{speaker, time_range, text}]`). Pure."""
    from wama.common.utils.subtitles import word_lines
    return [{'speaker': '', 'text': ' '.join(w['word'] for w in line),
             'time_range': f"{_clock(line[0]['start'])} - {_clock(line[-1]['end'])}"}
            for line in word_lines(words, gap, longest)]


def segments_text(segments) -> str:
    """Des SEGMENTS de parole (`result_format='segments'` : `[{speaker, time_range, text}]`) en
    texte — un tour par bloc, son locuteur et sa plage, puis ses mots. La forme de l'export TXT
    du transcriber, qui la lit d'ici. Un tour sans locuteur (des paroles, `timed_words`) ne montre
    pas de crochets vides."""
    return '\n\n'.join((f"[{s.get('speaker')}]  " if s.get('speaker') else '')
                       + f"{s.get('time_range') or ''}\n  {s.get('text') or ''}"
                       for s in segments or ())

#: Attribut posé sur un élément par `preload` : ses lignes d'exécution, lues une fois.
PRELOADED = '_process_rows'
#: … et, dans la même fenêtre, les réponses de `applies` par (process, modèle).
APPLIES_MEMO = '_process_applies'
#: … et la COUPE de ses entrées (`AppPipeline.cut_of`), `{port: plages masquées}` — ou
#: `{port: {'hidden', 'order'}}` quand une piste est réordonnée (2026-12-14, `ROUTE §10.7.14 ⑳`).
CUTS_MEMO = '_process_cuts'
#: … et les PISTES de ses réglages qui varient dans le temps (`AppPipeline.tracks_of`).
TRACKS_MEMO = '_process_tracks'


def preload(items) -> None:
    """Lit en UNE requête les lignes d'exécution de tous ces éléments (même modèle) et les pose
    sur chacun — ce que `AppPipeline.rows` lit ensuite sans retourner en base.

    Pour les VUES seulement (une page de file : N cards, une requête) ; la tâche, elle, lit la
    base à chaque question. Mesuré le 2026-10-03 : sans cela la bande des process coûtait six
    requêtes par card (lignes relues par `refresh`, `card_rows` et `shown_state`).

    La même fenêtre retient les réponses de `applies` (2026-10-05) : celui du composer et du
    transcriber résout le backend du modèle — 0,56 s l'appel sur ce poste —, et la bande des
    process, l'ETA du lancement et la card posaient chacune la question.

    Et ce que chaque card AJOUTE à son pipeline (`card_pipelines`, 2026-11-11) : une seconde
    requête pour toute la page — chaque card a SON pipeline (`pipeline_of`)."""
    from wama.common.services import card_pipelines
    items = [item for item in items if item is not None]
    grouped = process_runs.lines_by_item(items)
    if items and app_pipeline(items[0]._meta.app_label) is not None:
        card_pipelines.preload(items)
    # Le NOM du modèle de chaque étape (2026-11-17, la bande l'écrit) : une requête pour la page.
    from wama.common.utils import card_chips
    names_of = getattr(card_chips, 'catalog_names', None)      # service d'avant : absente
    if names_of:
        names_of({row.model_key for rows in grouped.values() for row in rows if row.model_key})
    # La COUPE (2026-11-29) : une app dont un process reçoit une entrée coupée (`cut_inputs`) la
    # photographie pour chaque card — UNE requête dit les cards qui ont posé des gestes, les
    # autres n'ont rien à lire.
    edited = _edited_ids(items)
    # Les PISTES des réglages (2026-12-06) : une requête pour la page, seulement pour une app dont
    # un process honore un réglage qui varie dans le temps.
    tracked = _tracked_items(items)
    # Les parties AJOUTÉES (2026-12-31) : une requête pour la page, pour une app qui en reçoit.
    from wama.common.services import added_parts
    added_parts.preload(items)
    # Pourquoi une étape est PÉRIMÉE (2026-12-27) : les réglages changés, en une requête pour la page, à la
    # première qui l'est.
    from wama.common.services import setting_changes
    setting_changes.preload(items)
    for item in items:
        setattr(item, PRELOADED, grouped.get(str(item.pk), []))
        item.__dict__.setdefault(APPLIES_MEMO, {})
        if edited is not None and str(item.pk) not in edited:
            item.__dict__[CUTS_MEMO] = {}
        if tracked is not None:
            item.__dict__[TRACKS_MEMO] = tracked.get(str(item.pk), {})
        pipeline = pipeline_of(item)
        if pipeline is not None and pipeline.backfill_prior_runs(item):
            setattr(item, PRELOADED, list(process_runs.lines(item)))


def _edited_ids(items):
    """Les éléments (pk en texte) de cette page qui ont posé des GESTES sur une de leurs entrées
    — une requête ; None quand l'app n'a aucun process à entrée coupée (rien à lire), ou si la
    lecture échoue (chaque card lira alors la sienne)."""
    if not items:
        return None
    pipeline = app_pipeline(items[0]._meta.app_label)
    if pipeline is None or not any(spec.cut_inputs for spec in pipeline.specs):
        return None
    try:
        from wama.common.models import ElementInput
        meta = items[0]._meta
        return set(ElementInput.objects.filter(
            app=meta.app_label, object_type=meta.object_name,
            object_id__in=[str(item.pk) for item in items]).exclude(edits={})
            .values_list('object_id', flat=True))
    except Exception:
        return None


def _tracked_items(items):
    """`{pk (texte): {réglage: images clés}}` des éléments de cette page — une requête ; None quand
    aucun process de l'app n'honore de réglage qui varie (rien à lire), ou si la lecture échoue."""
    if not items:
        return None
    pipeline = app_pipeline(items[0]._meta.app_label)
    if pipeline is None or not any(spec.over_time for spec in pipeline.specs):
        return None
    from wama.common.services import setting_tracks
    return setting_tracks.tracks_by_item(items)


def receives_cut(item, port: str) -> bool:
    """Un process du pipeline de cet élément reçoit-il l'entrée du port `port` telle que la card
    l'a COUPÉE (`ProcessSpec.cut_inputs`) ? Ce que la page dit sous une coupe : reçue par le
    traitement, ou seulement sautée par l'aperçu. Ne lève jamais."""
    try:
        pipeline = pipeline_of(item)
        return pipeline is not None and any(port in spec.cut_inputs for spec in pipeline.specs)
    except Exception:
        return False


def release(item) -> None:
    """Referme la fenêtre de `preload` sur cet élément : une instance gardée par l'appelant (un
    test, une vue qui écrit ensuite) ne relira ni des lignes, ni des réponses, ni un pipeline de
    card périmés."""
    from wama.common.services import card_pipelines, setting_changes
    item.__dict__.pop(PRELOADED, None)
    item.__dict__.pop(setting_changes.MEMO, None)
    item.__dict__.pop(APPLIES_MEMO, None)
    item.__dict__.pop(CUTS_MEMO, None)
    item.__dict__.pop(TRACKS_MEMO, None)
    from wama.common.services import added_parts
    item.__dict__.pop(added_parts.MEMO, None)
    card_pipelines.release(item)


@dataclass(frozen=True)
class ProcessSpec:
    """Un process d'un pipeline d'app — les champs de `pass_tracking.Pass` qui ne sont pas
    propres au cam_analyzer, plus le degré de liberté du point 3.2.

      key         identifiant du process dans SON pipeline = le nœud de sa ligne d'exécution ;
      label       libellé COURT pour la card (« Partition », « Rendu ») — le nom long est celui
                  du `FunctionSpec` au catalogue ; vide = la clé ;
      depends_on  amonts : ordre de lancement, et propagation de la péremption ;
      watched     champs de l'ÉLÉMENT HORS schéma dont le changement rend le process périmé
                  (fichiers d'entrée, `prompt_processed`…). Les RÉGLAGES du schéma déclarent
                  eux-mêmes les process qu'ils périment (`Param.stales`, 2026-10-05) ; ce que le
                  process surveille vraiment est `AppPipeline.watched_of(spec)` — l'union, dans
                  l'ordre du schéma puis de cette liste ;
      degree      `required` (son échec fait échouer la card) | `optional` ;
      function    clé du catalogue de fonctions quand elle diffère de `<app>.<key>` ;
      gpu         le process SOLLICITE LA CARTE GRAPHIQUE : un modèle chargé dans le worker, ou
                  un service local qui en charge un (Ollama hôte, service TTS). C'est une GARDE
                  depuis le 2026-10-14 (décision de Fabien : le gouverneur au grain du process,
                  pas de la card) — le squelette le joue sur la file GPU, le déclare au
                  gouverneur pendant qu'il tourne, et lui fait attendre sa VRAM ; un process sans
                  GPU (conversion, floutage, sortie, import) se joue sur la file par défaut et ne
                  tient pas la carte. Un appel LLM compte comme GPU tant que son modèle n'est
                  connu qu'à l'appel : le relâcher sur la file par défaut ferait charger l'Ollama
                  hôte EN CONCURRENCE des traitements — ce qui a fait tomber l'hôte le
                  2026-08-19 (`settings.py`, route de `model_manager.assess_proposed`). Jusque-là :
                  « dit à l'utilisateur, jamais une garde ». L'exception est `card_model` ;
      card_model  le process emploie LE modèle de la card — celui que le squelette tire avant la
                  boucle des process (`run_item_task(model_key=…)`, « auto » résolu). Si ce
                  tirage est DISTANT, le process ne tient pas la carte : ni file GPU, ni
                  déclaration au gouverneur, ni attente de VRAM (`ROADMAP §8d` étape 4, décision
                  de Fabien du 2026-10-14 : « si la tâche est prévue en distant, il ne faut pas
                  réserver de créneau »). Les AUTRES process GPU de la card (un résumé par Ollama
                  après une transcription distante) restent GPU, mais n'héritent plus du besoin
                  VRAM d'un modèle qu'ils n'emploient pas. Avec le réglage du sélecteur de modèle
                  surveillé, il dit aussi quel modèle la LIGNE d'une étape retient
                  (`AppPipeline.employs_card_model`, 2026-12-01) ;
      launch_models  chemin `module:attribut` (forme d'`eta`) vers `(élément, ctx) -> [clés]` : les
                  modèles que CETTE étape jouera pour ce lancement, tirés et retenus
                  (`ctx.place_model` les reprend), lus par le squelette AVANT de choisir la file
                  (`task_skeleton._plays_remote`, 2026-12-25). À déclarer quand les selects qu'elle
                  lit ne suffisent pas à le dire : un « auto » que seule l'app sait tirer (le modèle
                  de vision du Describer), ou un select sur deux selon l'élément (sa description :
                  vision pour une image, langage sinon). Une clé '' = encore inconnue, l'étape garde
                  la carte. Vide : les selects de l'étape, tirés par leur déclaration ;
      share       part de la barre de progression de la card (poids relatif) ;
      applies     `(item, model_key) -> bool` : le process a-t-il lieu pour CET élément ? Absent =
                  toujours. C'est ce qui laisse un pipeline à deux process n'en jouer qu'un pour
                  un modèle qui ne sait pas faire le premier ;
      domains     les DOMAINES de l'app pour lesquels le process a lieu, en DONNÉE — des ids de
                  ses domaines déclarés (`app_modes`) ; vide = tous. Le domaine d'un élément est
                  celui que sa déclaration désigne (`app_modes.element_domain_or_first`). Une app
                  à plusieurs domaines garde UN pipeline : les process d'un document et ceux
                  d'une image y cohabitent, chacun réservé au sien (2026-11-14 ; l'anonymizer
                  l'écrivait en deux fonctions `applies`, que le générateur ne pouvait pas
                  rendre). Exporté au manifeste, rendu par `function_specs_gen` ;
      needs       ce que le process exige des CAPACITÉS du modèle de la card, en DONNÉE — une
                  condition de la grammaire `show_if` jugée sur la fiche du catalogue
                  (`param_schema.condition_met`) : `'supports_vocals'` (le modèle chante),
                  `{'field': 'task', 'in': ['text-to-music']}`. Lue par `applies` (le serveur)
                  ET posée dans `WAMA_APP_PROCESSES` (la page cache la SECTION des réglages d'un
                  process que le modèle choisi ne sert pas — décision de Fabien, 2026-11-05).
                  Une capacité absente ne satisfait pas : le catalogue des modèles se veut
                  EXHAUSTIF. Sous un modèle inconnu (« auto »), rien n'est jugé. `applies` garde
                  ce qui juge l'ÉLÉMENT (une entrée fournie, un champ vide) ;
      outputs     champs FICHIER de l'élément que le process ÉCRIT (`planned_score`,
                  `audio_output`) — ce qu'un lancement borné à ce process remplace, et rien
                  d'autre (`reset_outputs`). Déclaré : le lanceur ne lit pas la glu ;
      toggle      champ BOOLÉEN de l'élément qui ACTIVE un process `optional` (`ROUTE §10.6`
                  3.2 : « l'utilisateur l'active ou non — c'est une option d'aujourd'hui » :
                  `enable_diarization`, `generate_summary`…). Désactivé, le process n'a pas lieu
                  et ne pèse plus sur l'état de la card (règle 4.4 : « les optional désactivés
                  sont ignorés ») ; la bande en fait une case à cocher. Distinct d'`applies`,
                  qui dit ce que le MODÈLE sait faire, pas ce que l'utilisateur veut. Un process
                  REQUIS peut en porter un (2026-11-07, le rendu du composer) : requis quand il
                  est activé, ignoré coupé — ce qui ne lit que lui n'a plus lieu (`starved`).
      available   `() -> bool` : le process PEUT-il avoir lieu ICI — typiquement, un modèle de sa
                  tâche est installé (2026-10-03, `composer.extract_score`). Absent = toujours.
                  Distinct d'`applies`, qui juge un élément : `available` juge l'installation, et
                  c'est lui que lisent les ENTRÉES ÉTENDUES (`covering_inputs`).
      eta         chemin `module:attribut` (forme de `FunctionSpec.impl`, résolu paresseusement
                  par `function_catalog.resolve_impl`) vers `(élément) -> (clé, taille, unité[,
                  modèle chargé[, a priori]])` — l'ETA PAR PROCESS (`ROUTE §10.6` 4.5), celle que
                  sa glu apprend ; lue par `process_runs.launch_eta`. Absent = le process ne vaut
                  que sa dernière durée sur la card.
      result      chemin `module:attribut` (même forme qu'`eta`) vers `(élément) -> texte | None` :
                  le RÉSULTAT LISIBLE du process quand ce n'est pas un fichier — le texte d'une
                  transcription, ses tours par locuteur, un résumé, un rapport de cohérence
                  (décision de Fabien, 2026-10-12 : « le process porte sa sortie », comme il porte
                  ses fichiers dans `outputs`). C'est ce que l'aperçu commun montre en FACE du
                  process (`preview_utils`, `ROUTE §F3b`). Absent = le process n'a de résultat
                  lisible que par ses `outputs`.
      result_format  la FORME de ce résultat : '' (texte brut) ; 'markdown' — un résumé rédigé
                  par un LLM a des titres et des listes, que l'aperçu met alors en forme
                  (2026-10-13 : la modale propre du describer le faisait, la face commune
                  montrait les `##` bruts) ; 'coherence' — `result` rend alors le RAPPORT de la
                  brique commune `verify_text_coherence` (`llm_utils.build_coherence_report`),
                  que la face montre comme le faisaient les modales du describer et du
                  transcriber : score coloré, remarques, version proposée EN REGARD du texte
                  vérifié (2026-10-13, Fabien : « on ne doit rien perdre, on complète le
                  commun ») ; 'segments' — `result` rend des tours de parole
                  `[{speaker, time_range, text}]`, que la face montre un par un, le locuteur
                  dans sa couleur (la diarisation de la modale du transcriber, même jour) ;
                  'timed_words' (2026-11-18) — SANS `result` : le premier fichier JSON de ses
                  `outputs` porte des mots horodatés (`{words: [{word, start, end}]}`, des
                  paroles), que la face montre en LIGNES datées, comme des tours de parole
                  (`FILE_FORMATS` : une forme lue dans un fichier de données — la face d'une
                  sortie qui n'est pas un média disait « Preview not available »).
      split_from  le process dont celui-ci a été DÉTACHÉ, en amont (2026-10-21 : la préparation
                  audio du transcriber, qui se faisait DANS `transcribe`). Une ligne de ce process
                  rendue AVANT le détachement — sa photo porte encore tous les réglages que
                  celui-ci surveille et son interrupteur, puisqu'elle les surveillait alors —
                  a fait son travail en
                  elle-même : elle VAUT pour lui tant que ces réglages n'ont pas changé
                  (`_held_within`). Sans cela, la card ancienne n'ayant aucune ligne du process
                  détaché, toute relance l'aurait joué et aurait rejoué son aval avec lui — une
                  transcription entière refaite pour un type de résumé changé. Inerte dès que
                  l'aval a été rendu de nouveau (sa photo ne porte plus ces réglages).
      upstream_switch  champ BOOLÉEN de l'élément qui dit si ce process LIT la sortie de ses
                  amonts du type qu'il consomme (les ports d'entrée de son `FunctionSpec`) ; à
                  faux, il lit l'entrée de la card, et ces amonts ne le concernent plus — ni sa
                  photo, ni sa péremption, ni sa relance (`read_upstreams`). Leur sortie reste
                  produite et ÉCOUTABLE. 2026-10-22, demande de Fabien : l'audio préparé sert
                  aussi l'intelligibilité pour la correction humaine — on doit pouvoir le
                  produire sans que la transcription l'écoute.
      switched_types  les TYPES de port que cet interrupteur aiguille — vide : tous ceux que le
                  process consomme (le transcriber, qui ne consomme que de l'audio). 2026-11-18,
                  décision de Fabien (« le cover reprend l'audio d'entrée ou la refusion ») : le
                  rendu du composer consomme aussi une partition et des paroles, que l'aiguillage
                  de son AUDIO ne doit pas couper.
      required_by ce que le MODÈLE de la card doit satisfaire pour qu'un `optional` à interrupteur
                  ait lieu QUEL QUE SOIT son interrupteur — la grammaire de `needs`, jugée sur la
                  même fiche (2026-11-07, décision de Fabien : « partition réduite autonome »). La
                  partition réduite du composer est un choix de l'utilisateur pour tout cover, et
                  IMPOSÉE quand le modèle reprend le cover par sa partition (YuE2) : sans elle, il
                  n'aurait rien à suivre. L'écran coche et verrouille l'interrupteur sous un tel
                  modèle, en le disant. Sous « auto », rien n'est imposé : on ne devine pas le tirage.
      required_by_steps  les process du pipeline qui IMPOSENT celui-ci quand ils sont activés,
                  quel que soit son interrupteur — le jumeau de `required_by`, jugé sur l'ÉLÉMENT
                  (l'interrupteur d'une autre étape) au lieu du modèle, au même effet : la case
                  cochée et verrouillée, en le disant (`imposing_step`). 2026-11-18, décision de
                  Fabien (« le nivellement a un toggle, mais il est dans l'accordéon […] on
                  aligne ») : le débruitage du transcriber n'écoute jamais un audio non nivelé
                  (banc du 2026-10-01, `WAMA_QUALITE §9bis`) ; cette règle vivait dans l'`applies`
                  du nivellement, qui jugeait alors un choix de l'utilisateur — d'où un
                  interrupteur rangé dans le corps de la section au lieu de son en-tête. Le pendant
                  de `starved` dans l'autre sens : couper un amont PRIVE son aval ; activer un aval
                  qui ne peut pas s'en passer MAINTIENT l'amont. Chacun porte un interrupteur et
                  dépend de celui-ci (sinon il n'y aurait rien à imposer, ou l'imposition tournerait
                  en rond). Une étape n'impose que ce qu'elle LIT (`read_upstreams`, 2026-11-18) :
                  le cover qui reprend l'audio d'entrée n'impose pas la refusion, celui qui la
                  reprend l'impose ; et privée de son entrée, l'étape imposée prive celle qui
                  l'impose (`starved`) — jamais un retour silencieux à l'entrée de la card.
      checks     les MESURES SANS RÉFÉRENCE de la sortie de ce process — des clés du registre
                  commun (`result_evaluation.register_check`), jouées par le squelette quand la
                  card a réussi, gardées sur la LIGNE du process (`output_summary['checks']`) : la
                  bande des process les montre sur sa ligne, la face « Évaluation » de l'aperçu
                  avec les mesures contre une référence. 2026-10-22, décision de Fabien : la part
                  de la parole que couvre une transcription (`speech_coverage`) — un texte perdu
                  se voit, quel que soit le moteur.
      writes      RÉGLAGES du schéma que le process ÉCRIT (les `fields` que rend sa glu) quand ce
                  réglage est son produit : les paroles qu'écrit `composer.write_lyrics`. Sa ⚙ les
                  montre (`step_settings`) — on y relit et corrige ce qu'il a produit, et le geste
                  qui le refait s'y trouve (le bouton du réglage) —, SANS qu'un changement le périme :
                  ce n'est pas ce qu'il lit (2026-11-08, décision de Fabien : « la modale d'écrire les
                  paroles devrait contenir le champ paroles et le bouton de génération »).
      from_selection  chemin `module:attribut` (forme d'`eta`) vers `(élément, rôles) -> {réglage:
                  valeur}` : le process se lance AUSSI depuis une SÉLECTION de cards DÉRIVÉES de
                  l'élément (`derived_cards` : ses pistes séparées), clic droit sur ces cards
                  (2026-11-16, demande de Fabien : « sélectionner les pistes à refusionner »). La
                  fonction dit ce que le process prend des `rôles` choisis (`derived_role`), en
                  réglages de CE lancement (`ctx.launch_settings`) — jamais écrits sur l'élément
                  (décision de Fabien du 2026-12-24 : une sélection n'active ni ne désactive) ;
                  seule la case du process se coche (`process_views.start_on_selection`). Elle lève
                  `ValueError` pour refuser une sélection, en le disant. Le menu de card et
                  l'assistant le lisent d'ici.
      pipeline    la clé du pipeline ENREGISTRÉ qu'un MÉTA-PROCESS référence (un nœud `pipeline`
                  ajouté par la card, ROUTE §10.6 3.2bis, 2026-11-11) — '' pour un process qui est
                  une fonction. Jamais déclaré en code : seul `extended` le pose.
      cut_inputs  les PORTS d'entrée dont le process reçoit le fichier TEL QUE LA CARD L'A COUPÉ
                  (`ROUTE §10.7.14 ⑱`, 2026-11-29) : ce que la card masque d'un média sur la zone
                  temporelle de son aperçu n'arrive pas à ce process. Sa glu lit alors les plages
                  GARDÉES du port par `ctx.kept_ranges(port)` (`common/utils/media_cut` ; [] quand
                  rien n'est masqué) et les passe à son moteur, qui les taille dans sa propre
                  commande — aucun fichier coupé n'est fabriqué —, la coupe entre dans sa photo (`CUT_KEY` : la changer le périme), et la
                  page dit qu'elle est reçue (`receives_cut`). Vide : le process lit le fichier
                  entier, et la page le dit sous une coupe. Depuis le 2026-12-01, la règle de tout
                  WAMA : un résultat DATÉ reçoit les plages et garde les temps de la source (il
                  tombe sous l'aperçu), un MÉDIA rendu ne garde que les plages, bout à bout.
      composes_derived  le process COMPOSE les cards dérivées de la card (le mélange des pistes
                  séparées) ; la valeur NOMME le réglage de la card qui dit les parties laissées
                  de côté (« Pistes à retirer » : `remix_without`). Ce réglage est l'ÉTAT de ses
                  cards dérivées (`card_activity`, décisions de Fabien des 2026-12-01 et 02) :
                  réglable d'avance comme tout réglage (Studio, assistant, lot), écrit par la
                  désactivation d'une card, lu par la glu ; il périme le process comme tout
                  réglage qu'il surveille. '' : le process ne compose rien.
      adds_parts  le process compose AUSSI des parties que la personne AJOUTE (2026-12-31, `CARD_DESIGN` « La card
                  d'entrée imbriquée » : joindre une piste à celles d'un morceau) ; la valeur est le chemin
                  `module:attribut` vers `(élément, [(rôle, fichier)]) -> [cards]`, qui les fait naître comme celles
                  qu'il compose déjà. Le geste, la photo (`PARTS_KEY`) et le menu sont communs (`services/added_parts`) ;
                  la glu les lit par `added_parts.parts_of`. Une card qui en a n'est pas privée de son entrée par une
                  séparation coupée (`starved`). '' : il ne compose que ce que la card produit.
      fuses_variations  le process FUSIONNE les résultats des VARIATIONS de la card — la source
                  d'un plan d'essais (`WAMA_QUALITE §10.12.1` points 6-7, 2026-12-21) : sa meilleure
                  version. Il FERME ce qui varie : lui et son aval sont joués par la source, sur la
                  meilleure version, jamais par une variation (`batch_plan.variation_steps`,
                  `ROUTE §10.6` 4.5 : « la fusion se place après le dernier process qui varie ; ce
                  qui la suit tourne une fois, sur la source »). Il n'a lieu que sur une card dont
                  des variations jouent une part du plan ; ses membres sont les variations ACTIVES
                  de son lot (`card_activity` : l'activation portée par le lot), et leurs sorties
                  entrent dans sa photo (`MEMBERS_KEY`) — une variation relancée ou désactivée le
                  périme. Ce qu'il fusionne, et comment (vote horodaté d'un texte, union de
                  détections), est la glu de l'app, sur les fonctions communes de
                  `wama_data/functions/fusion`. Distinct de `composes_derived`, qui mêle des PARTIES
                  (les pistes d'un morceau, tout joue ensemble) : ici des ALTERNATIVES, une seule
                  retenue par passage (`WAMA_QUALITE §10.12.1`, « juxtaposer ou empiler »).
      over_time   les réglages QUI VARIENT DANS LE TEMPS que le process honore, et comment —
                  `{nom du réglage: 'frame' | 'slices'}` (`setting_tracks.HONOURS`, 2026-12-06,
                  `ROUTE §10.7.15` ①) : image par image, ou par TRANCHES jouées chacune avec sa
                  valeur. La moitié du process ; l'autre est le schéma (`Param.over_time`), et une
                  piste n'est proposée que si les deux le disent — jamais une piste qu'un moteur
                  ignorerait sans un mot. Sa glu lit la valeur par `ctx.setting_at` (ou les
                  tranches par `ctx.setting_slices`) ; la piste entre dans sa photo (`TRACKS_KEY` :
                  changer une image clé le périme). None : la valeur de la card vaut pour tout le
                  fichier.
    """
    key: str
    label: str = ''
    depends_on: tuple = ()
    watched: tuple = ()
    degree: str = REQUIRED
    function: str = ''
    gpu: bool = False
    card_model: bool = False
    share: int = 1
    applies: Callable = None
    domains: tuple = ()
    needs: object = None
    outputs: tuple = ()
    toggle: str = ''
    available: Callable = None
    eta: object = None
    result: object = None
    result_format: str = ''
    split_from: str = ''
    upstream_switch: str = ''
    switched_types: tuple = ()
    checks: tuple = ()
    writes: tuple = ()
    required_by: object = None
    required_by_steps: tuple = ()
    from_selection: object = None
    pipeline: str = ''
    cut_inputs: tuple = ()
    composes_derived: str = ''
    adds_parts: str = ''
    over_time: object = None
    fuses_variations: bool = False
    launch_models: object = None


def output_fingerprint(ref: str) -> str:
    """Empreinte de la sortie d'un process (chemin relatif à MEDIA_ROOT) : celle de la brique
    commune `provenance.sha256_of` — la même que la RÉVISION garde de chaque sortie
    (`revisions.output_references`). Un fichier trop gros pour être lu est suivi par sa taille ;
    une sortie disparue n'a pas d'empreinte (`missing:`) — elle ne périme pas son aval
    (`process_runs._fingerprints_changed`), elle se dit et se rejoue (`process_runs.output_lost`)."""
    if not ref:
        return ''
    from django.conf import settings
    from wama.common.utils.provenance import sha256_of
    path = os.path.join(settings.MEDIA_ROOT, ref)
    digest = sha256_of(path)
    if digest:
        return digest
    try:
        return f'size:{os.path.getsize(path)}'
    except OSError:
        return f'{process_runs.MISSING_FINGERPRINT}{ref}'


def _fingerprint_of(row) -> str:
    """Empreinte de ce qu'un process a RENDU : celle que sa glu a déclarée (`output_fingerprint`
    du retour — une sortie qui n'est pas un fichier : le texte d'une transcription, des segments
    en base), sinon celle du fichier de `output_ref`."""
    declared = (row.output_summary or {}).get('fingerprint')
    return str(declared) if declared else output_fingerprint(row.output_ref)


def declared_stales(app: str) -> dict:
    """`{process: [réglages]}` — ce que chaque réglage du schéma de `app` déclare périmer
    (`Param.stales`), dans l'ordre du schéma, TOUS les schémas déclarés réunis (une app à
    plusieurs domaines — imager image + vidéo — en a plusieurs ; un nom n'y compte qu'une fois).
    Lu par `AppPipeline.watched_of` et par sa garde. `{}` pour une app sans schéma."""
    from wama.common.utils.param_schema import _pget, declared_param_schemas
    out, seen = {}, set()
    for schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).values():
        for param in schema:
            name = _pget(param, 'name')
            if name in seen:
                continue
            seen.add(name)
            for process in (_pget(param, 'stales') or ()):
                out.setdefault(process, []).append(name)
    return out


@lru_cache(maxsize=None)
def declared_thresholds(app: str):
    """`(réglage des seuils par classe, réglage du seuil commun, seuils mesurés)` que le schéma de
    `app` DÉCLARE (2026-11-25) — une correspondance de nombres (`numeric_values`) dont
    `options_from` porte `role: threshold`, son seuil commun étant son `default_field`, ses seuils
    MESURÉS par classe ses `key_defaults` (2026-11-26) ; None sans elle. Lu une fois par app : le
    schéma ne change pas pendant la vie du processus."""
    from wama.common.utils.param_schema import _pget, declared_param_schemas
    for schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).values():
        for param in schema:
            source = _pget(param, 'options_from') or {}
            if _pget(param, 'numeric_values') and source.get('role') == 'threshold':
                return (_pget(param, 'name'), _pget(param, 'default_field') or '',
                        dict(_pget(param, 'key_defaults') or {}))
    return None


def item_thresholds(app: str, item):
    """`(seuil commun, {classe: seuil})` de l'élément, d'après `declared_thresholds` : ses seuils
    PROPRES par-dessus les seuils MESURÉS d'une classe (`key_defaults`) ; None sans déclaration."""
    declared = declared_thresholds(app)
    if declared is None:
        return None
    own_name, common_name, measured = declared
    try:
        common = float(getattr(item, common_name, None) or 0.0) if common_name else 0.0
    except (TypeError, ValueError):
        common = 0.0
    own = {}
    raw = getattr(item, own_name, None)
    for key, value in [*measured.items(), *(raw.items() if isinstance(raw, dict) else ())]:
        try:
            own[str(key)] = float(value)
        except (TypeError, ValueError):
            continue                # une valeur illisible : sa classe suit le seuil commun
    return common, own


def declared_zone(app: str) -> dict:
    """`{axe: nom du réglage}` des plages d'une ZONE de l'image que le schéma de `app` DÉCLARE
    (2026-12-06) — les `interval` qui portent `image_axis` (`param_schema.IMAGE_AXES`) ; `{}` sans
    elles. La largeur et la hauteur (`x`, `y`), et depuis le 2026-12-07 la profondeur (`z`) : la
    zone est alors une BOÎTE. Lu par le floutage (`detections.within_zone`, `within_depth_span`), la
    surcouche de l'aperçu et la page d'édition : aucun nom de réglage écrit ailleurs."""
    from wama.common.utils.param_schema import IMAGE_AXES, _pget, declared_param_schemas
    out = {}
    for schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).values():
        for param in schema:
            axis = _pget(param, 'image_axis')
            if axis in IMAGE_AXES and _pget(param, 'type') == 'interval':
                out.setdefault(axis, _pget(param, 'name'))
    return out


def item_zone(app: str, item) -> dict:
    """La ZONE de l'élément telle que la surcouche la dessine (`WamaPreviewOverlay.drawZone`) :
    `{axe: {'low', 'high', 'outside', 'min', 'max'}}`, les seules plages qui bornent quelque chose
    (la valeur lue comme le floutage la lit, `detections._zone_reading`) ; `{}` sans zone. Les axes du
    PLAN de l'image seuls (`PLANE_AXES`) : la profondeur ne se dessine pas en rectangle."""
    from wama.common.utils.param_schema import PLANE_AXES, _pget, declared_param_schemas
    names = {axis: name for axis, name in declared_zone(app).items() if axis in PLANE_AXES}
    if not names:
        return {}
    bounds = {}
    for schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).values():
        for param in schema:
            bounds.setdefault(_pget(param, 'name'), (_pget(param, 'min'), _pget(param, 'max')))
    out = {}
    for axis, name in names.items():
        span = getattr(item, name, None)
        if not isinstance(span, dict) or not span:
            continue
        low, high = bounds.get(name, (None, None))
        try:
            low, high = float(low if low is not None else 0), float(high if high is not None else 100)
            entry = {'low': float(span.get('low', low)), 'high': float(span.get('high', high)),
                     'outside': bool(span.get('outside')), 'min': low, 'max': high}
        except (TypeError, ValueError):
            continue
        out[axis] = entry
    return out


#: Ce que la déclaration d'un process AJOUTÉ par une card ne peut pas porter (`AppPipeline.extended`) :
#: des champs de l'élément — la card n'en a pas pour lui — et des chemins de code.
_NOT_ADDABLE = ('watched', 'outputs', 'toggle', 'upstream_switch', 'switched_types', 'card_model',
                'eta', 'result',
                'result_format', 'writes', 'from_selection', 'required_by_steps', 'cut_inputs',
                'composes_derived', 'adds_parts', 'over_time', 'fuses_variations', 'launch_models')


class AppPipeline:
    """Le pipeline déclaré d'une app : ses `ProcessSpec`, et ce qui s'en dérive."""

    #: Le pipeline DÉCLARÉ que celui-ci étend (`extended`) — None pour le déclaré.
    base = None
    #: Les clés des process que la card AJOUTE au pipeline déclaré.
    added = frozenset()
    #: `{clé ajoutée: réglages de son nœud}` — ce que la glu commune passe à la fonction.
    added_params = {}
    #: `{clé d'un méta-process: son sous-graphe DÉPLOYÉ}` (`expand_pipeline_nodes`).
    metas = {}

    def __init__(self, app: str, specs, *, label: str, description: str = '',
                 source_ref: str = '', model_of=None):
        self.app = app
        self.model_of = model_of
        self.specs = tuple(specs)
        self.label = label
        self.description = description
        self.source_ref = source_ref or f'{app}.function_specs:PIPELINE'
        self._by_key = {spec.key: spec for spec in self.specs}
        if len(self._by_key) != len(self.specs):
            raise ValueError(f"pipeline de {app} : clé de process dupliquée")
        for spec in self.specs:
            unknown = [d for d in spec.depends_on if d not in self._by_key]
            if unknown:
                raise ValueError(f"pipeline de {app} : « {spec.key} » dépend de "
                                 f"{', '.join(unknown)}, qui n'y est pas déclaré")
            if spec.degree not in (REQUIRED, OPTIONAL):
                raise ValueError(f"pipeline de {app} : degré « {spec.degree} » inconnu")
            # Un process REQUIS peut porter un interrupteur depuis le 2026-11-07 (décision de
            # Fabien : « rendu facultatif ») : requis quand il est activé — son échec fait échouer
            # la card —, ignoré quand il est coupé (`aggregate` ne voit que les process activés).
            # Le rendu du composer : rendu `optional`, son échec aurait laissé la card « à
            # compléter » au lieu de dire qu'elle a échoué.
            if spec.required_by and not spec.toggle:
                raise ValueError(f"pipeline de {app} : « {spec.key} » est imposé par le modèle "
                                 f"(`required_by`) sans interrupteur à imposer (`toggle`)")
            if spec.domains:
                from wama.common.utils.app_modes import get_domains
                declared = [d['id'] for d in get_domains(app)]
                unknown = [d for d in spec.domains if d not in declared]
                if unknown:
                    raise ValueError(f"pipeline de {app} : « {spec.key} » se réserve à un domaine "
                                     f"que l'app ne déclare pas ({', '.join(unknown)} ; déclarés : "
                                     f"{', '.join(declared) or 'aucun'})")
            if spec.split_from and spec.key not in getattr(
                    self._by_key.get(spec.split_from), 'depends_on', ()):
                raise ValueError(f"pipeline de {app} : « {spec.key} » se dit détaché de "
                                 f"« {spec.split_from} » (`split_from`), qui doit en dépendre")
            if spec.switched_types and not spec.upstream_switch:
                raise ValueError(f"pipeline de {app} : « {spec.key} » nomme des types aiguillés "
                                 f"(`switched_types`) sans interrupteur de lecture (`upstream_switch`)")
            if spec.result_format not in RESULT_FORMATS:
                raise ValueError(f"pipeline de {app} : forme de résultat « {spec.result_format} » "
                                 f"inconnue ({', '.join(f or '(texte)' for f in RESULT_FORMATS)})")
            if spec.checks:
                from wama.common.services.result_evaluation import CHECKS
                unknown = [c for c in spec.checks if c not in CHECKS]
                if unknown:
                    raise ValueError(f"pipeline de {app} : « {spec.key} » déclare des mesures "
                                     f"inconnues ({', '.join(unknown)}) — `register_check`")
        self.ordered()                      # un cycle se refuse à la DÉCLARATION, pas au lancement
        for spec in self.specs:
            if not spec.required_by_steps:
                continue
            if not spec.toggle:
                raise ValueError(f"pipeline de {app} : « {spec.key} » est imposé par d'autres "
                                 f"étapes (`required_by_steps`) sans interrupteur à imposer (`toggle`)")
            for key in spec.required_by_steps:
                imposer = self._by_key.get(key)
                if imposer is None or not imposer.toggle or spec.key not in self.upstream_of(imposer):
                    raise ValueError(f"pipeline de {app} : « {spec.key} » se dit imposé par « {key} » "
                                     f"(`required_by_steps`), qui doit être une étape du pipeline, "
                                     f"porter un interrupteur et en dépendre")

    def upstream_of(self, spec: ProcessSpec) -> set:
        """Les clés de TOUS les amonts de `spec` — ses dépendances, et les leurs."""
        seen, stack = set(), list(spec.depends_on)
        while stack:
            key = stack.pop()
            if key not in seen:
                seen.add(key)
                stack.extend(self._by_key[key].depends_on)
        return seen

    # ── Déclaration ─────────────────────────────────────────────────────────────────────────
    def spec(self, key: str) -> ProcessSpec:
        return self._by_key[key]

    def requested_model(self, item):
        """Le modèle que la card DEMANDE (`model_of`, déclaré une fois par l'app) — ce que
        lisent la bande des process, la vue de progression et le ▶ d'un process. `None` : le
        modèle n'est connu qu'au lancement (composer sous « auto »), ou l'app ne déclare rien."""
        if self.model_of is None:
            return None
        try:
            return self.model_of(item)
        except Exception:
            return None

    def function_key(self, spec: ProcessSpec) -> str:
        """Clé `FUNCTION_CATALOG` du process — le nœud `function` qu'il devient au manifeste. Un
        méta-process n'est pas au catalogue : sa clé est sa référence, `pipeline:<clé>` (la forme
        canvas du nœud), ce que sa ligne d'exécution retient comme process."""
        if spec.pipeline:
            from wama.common.manifests.builtin.pipeline import PIPELINE_NODE_PREFIX
            return f'{PIPELINE_NODE_PREFIX}{spec.pipeline}'
        return spec.function or f'{self.app}.{spec.key}'

    def employs_card_model(self, spec: ProcessSpec) -> bool:
        """L'étape emploie-t-elle LE modèle de la card ? Oui si elle le déclare (`card_model`), ou
        si elle SURVEILLE le réglage du sélecteur de modèle — le champ `engine` de la spec de
        détail de l'app, la lecture même d'`employed_models` ; sans sélecteur déclaré, oui (la
        règle d'avant). Ce que la ligne d'exécution d'une étape retient comme modèle
        (`task_skeleton`, 2026-12-01 : chaque ligne portait celui de la card, nivellement compris)."""
        if spec.card_model:
            return True
        from wama.common.utils.detail_registry import DetailRegistry
        field = DetailRegistry.engine_field(self.app)
        return field is None or field in self.watched_of(spec)

    def model_settings(self, spec: ProcessSpec) -> tuple:
        """Les selects de MODÈLE que l'étape lit (`watched_of` ∩ selects de catalogue de l'app) —
        ce qui dit, AVANT qu'elle joue, quel modèle elle appellera (`TaskContext.setting_model`).
        Le sélecteur du modèle de la card en fait partie pour une étape qui l'emploie."""
        from wama.common.utils.auto_model import catalog_fields
        selects = {f.get('name') for f in catalog_fields(self.app)}
        return tuple(name for name in self.watched_of(spec) if name in selects)

    def watched_of(self, spec: ProcessSpec) -> tuple:
        """Ce que le process SURVEILLE : les réglages du schéma de l'app qui le nomment dans leur
        `stales` (ordre du schéma, tous domaines confondus — imager image + vidéo), puis les
        champs hors schéma de `spec.watched`. Ce que lisent la photo, l'export et la bande.

        Avant le 2026-10-05, la liste était écrite à la main dans chaque `function_specs.py` :
        `check_redundancy` la relevait dans les SIX pipelines comme des noms recopiés du schéma.
        Calculé une fois par process : le schéma ne change pas pendant la vie du processus."""
        cache = self.__dict__.setdefault('_watched_cache', {})
        if spec.key not in cache:
            names = list(declared_stales(self.app).get(spec.key, ()))
            cache[spec.key] = tuple(dict.fromkeys(names + list(spec.watched)))
        return cache[spec.key]

    # ── Entrées ÉTENDUES par le pipeline (2026-10-03) ───────────────────────────────────────
    # Un modèle déclare ce qu'IL consomme (catalogue). Au sein d'un pipeline, un process AMONT
    # peut lui fabriquer l'une de ses entrées depuis une autre : `composer.extract_score` tire la
    # partition (que YuE2 suit) de l'audio d'un cover (que YuE2 ne prend pas). La card, la
    # création, l'outil de l'assistant et le tirage « auto » doivent alors savoir que ce modèle
    # accepte l'audio. Écrit d'abord dans le composer (`accepts_input`), DÉRIVÉ ici des
    # déclarations : les types des ports viennent des `FunctionSpec`, la disponibilité
    # d'`available` — aucune app ne réécrit la règle.

    def _ports(self, spec: ProcessSpec):
        """(entrées, sorties) du `FunctionSpec` du process — listes de `PortSpec`, vides s'il
        n'est pas déclaré au catalogue."""
        from wama.common.catalog import function_catalog as fc
        declared = fc.get(self.function_key(spec))
        if declared is None:
            return [], []
        return list(declared.inputs or []), list(declared.outputs or [])

    def output_type(self, spec: ProcessSpec) -> str:
        """Le TYPE de ce que le process rend — celui du premier port de sortie de son
        `FunctionSpec` (une nature média ou un type de donnée, `app_registry.known_port_types`),
        '' s'il n'est pas déclaré. C'est lui qui choisit le rendu d'une face d'aperçu."""
        outputs = self._ports(spec)[1]
        return outputs[0].data_type if outputs else ''

    def output_property(self, item, port: str, prop: str) -> list:
        """Ce que la PROPRIÉTÉ `prop` de la sortie `port` (un port de sortie déclaré au
        `FunctionSpec`) vaut sur cet élément — les libellés de son document de détections, par
        exemple (`Param.options_from`, 2026-11-19). Lue sur le fichier que le process a posé sur
        l'élément (son premier champ de sortie) ; `[]` tant qu'il n'a rien rendu. Le premier
        process qui rend ce port et dont le fichier existe répond (le domaine image / vidéo et le
        domaine document de l'anonymizer écrivent le même champ)."""
        for spec in self.ordered():
            match = next((o for o in self._ports(spec)[1] if o.key == port), None)
            if match is None or not spec.outputs:
                continue
            name = getattr(getattr(item, spec.outputs[0], None), 'name', '') or ''
            values = process_runs.output_property(match.data_type, name, prop)
            if values:
                return values
        return []

    def renders_many(self, spec: ProcessSpec) -> bool:
        """Le process rend-il PLUSIEURS objets de son type (`PortSpec.cardinality == 'many'` : les
        pistes séparées du composer) ? Une telle sortie ne se lit jamais comme UN fichier de ce
        type par un aval (`upstream_output`, 2026-11-18) : son champ de sortie en est l'index."""
        outputs = self._ports(spec)[1]
        return bool(outputs) and outputs[0].cardinality == 'many'

    @staticmethod
    def declared_result(spec: ProcessSpec, item):
        """Ce que rend la déclaration `ProcessSpec.result` pour cet élément, TEL QUEL : un texte,
        un rapport (`result_format='coherence'`), ou None — sans déclaration, ou déclaration
        illisible (dite au journal, jamais levée : un aperçu ne casse pas pour un lecteur, comme
        `process_runs.process_eta`). Sans `result`, une forme lue dans un FICHIER
        (`FILE_FORMATS`) lit le premier fichier JSON de ses `outputs` que l'élément porte."""
        declared = spec.result
        if not declared:
            return AppPipeline._file_result(spec, item) if spec.result_format in FILE_FORMATS else None
        try:
            if isinstance(declared, str):
                from wama.common.catalog.function_catalog import resolve_impl
                declared = resolve_impl(declared)
            return declared(item) or None
        except Exception:
            import logging
            logging.getLogger(__name__).warning(
                "[process_pipeline] résultat du process « %s » illisible", spec.key, exc_info=True)
            return None

    @staticmethod
    def _file_result(spec: ProcessSpec, item):
        """Le résultat lisible d'un process lu dans son FICHIER de données (`FILE_FORMATS`) : des
        mots horodatés (`timed_words` : `{words: [...]}` ou la liste) en lignes. None sans fichier
        lisible — un aperçu ne casse pas pour un lecteur."""
        import json
        for field in spec.outputs:
            value = getattr(item, field, None)
            path = getattr(value, 'path', '') if getattr(value, 'name', '') else ''
            if not path:
                continue
            try:
                with open(path, encoding='utf-8') as handle:
                    data = json.load(handle)
            except (OSError, ValueError):
                continue
            if spec.result_format == 'timed_words':
                words = data.get('words') if isinstance(data, dict) else data
                return words_segments(words) or None
        return None

    @staticmethod
    def result_text(spec: ProcessSpec, value):
        """Le TEXTE d'un résultat déclaré : un rapport de cohérence s'écrit par la brique commune
        (`llm_utils.coherence_report_text`), des segments par `segments_text` ; tout autre
        résultat est déjà son texte."""
        if not value:
            return None
        if spec.result_format == 'coherence' and isinstance(value, dict):
            from wama.common.utils.llm_utils import coherence_report_text
            return coherence_report_text(value)
        if spec.result_format in ('segments', 'timed_words') and isinstance(value, (list, tuple)):
            return segments_text(value)
        return str(value)

    @classmethod
    def readable_result(cls, spec: ProcessSpec, item):
        """Le résultat LISIBLE déclaré du process pour cet élément : un texte, ou None."""
        return cls.result_text(spec, cls.declared_result(spec, item))

    def _bridges(self):
        """`[(ports que l'amont PREND, ports de l'aval qu'il ALIMENTE)]` des process disponibles
        ICI : un process alimente, chez ses process DIRECTEMENT en aval (`depends_on`), les
        entrées du TYPE de l'une de ses sorties.

        Aucune notion de process « terminal » : elle désignait le dernier process comme celui du
        modèle, ce qu'un process de SORTIE en aval du rendu (format, qualité) aurait faussé —
        relevé le jour même, avant qu'il n'arrive. Seule la structure DÉCLARÉE compte.

        Seules les entrées OPTIONNELLES de l'aval sont alimentées au sens de l'appariement : une
        entrée requise (la consigne du rendu) est prise par TOUS les modèles du process, un pont
        vers elle ne distingue donc aucun modèle d'un autre. Défaut vécu le 2026-11-07 : les
        paroles de l'entrée (`extract_lyrics`, audio du cover → paroles de type `prompt`, 2026-11-04)
        faisaient de chaque modèle qui lit une consigne un modèle qui « accepte l'audio du cover » —
        le filtre bidirectionnel ne filtrait plus rien : le tirage « auto » d'un cover a pris
        MiniMax Music 3, qui n'écoute pas l'audio, et aucune partition n'a eu lieu."""
        out = []
        for spec in self.specs:
            if not self.can_run(spec):
                continue
            inputs, outputs = self._ports(spec)
            gives = {p.data_type for p in outputs}
            fed = set()
            for downstream in self.specs:
                if spec.key in downstream.depends_on:
                    fed |= {p.key for p in self._ports(downstream)[0]
                            if p.data_type in gives and p.optional}
            if fed:
                out.append(({p.key for p in inputs}, fed))
        return out

    def covering_inputs(self, port: str) -> set:
        """Les ports par lesquels un modèle accepte `port` au sein du pipeline : `port` lui-même,
        plus toute entrée qu'alimente un amont disponible qui PREND `port`. Un modèle qui
        consomme l'un d'eux accepte `port`."""
        covering = {port}
        for takes, fed in self._bridges():
            if port in takes:
                covering |= fed
        return covering

    def producing_inputs(self, field: str) -> set:
        """Les ports par lesquels le pipeline PRODUIT le champ `field` de l'élément : les entrées de
        tout process disponible qui l'ÉCRIT (`ProcessSpec.outputs`). Lu par l'obligation de la card
        (`app_registry`, 2026-12-16, Fabien : « on dépose soit un audio, soit un texte, jamais les
        2 ») : un port requis que le pipeline sait produire peut venir de ces entrées-là — la Voix
        de l'avatarizer écrit l'audio que l'Animation lit, à partir du texte.

        Le lien est le CHAMP écrit, jamais le type de donnée : un type partagé ne dit pas qu'une
        entrée remplace l'autre (les paroles tirées du cover du composer sont un texte, pas sa
        consigne — le défaut que `_bridges` écarte pour l'appariement)."""
        produced = set()
        for spec in self.specs:
            # Le champ d'abord : `can_run` interroge l'installation des modèles (une requête par
            # process), et l'union des ports se lit à chaque rendu de card.
            if field and field in (spec.outputs or ()) and self.can_run(spec):
                produced |= {p.key for p in self._ports(spec)[0]}
        return produced

    def extended_inputs(self, ports) -> set:
        """Ce qu'accepte, au sein du pipeline, un modèle qui consomme `ports` : ses ports, plus
        ce que PREND tout amont disponible qui alimente l'un d'eux."""
        consumed = set(ports or ())
        accepted = set(consumed)
        for takes, fed in self._bridges():
            if fed & consumed:
                accepted |= takes
        return accepted

    def graph(self) -> dict:
        """Le registre sous la forme CANVAS du studio (`{nodes, links}`) — même forme que
        `pass_tracking.pipeline_graph` : un process = un nœud `function`, une dépendance = un
        lien. Le `process` du nœud porte ce qui est propre au process et absent du `FunctionSpec`
        — sa DÉCLARATION ; ses `params` restent ses VALEURS de réglage (vides ici : un registre
        ne décide rien pour l'utilisateur). Séparés le 2026-10-18 (ROUTE §10.6 3.2, D1) : la
        déclaration vivait dans `params`, que l'inspecteur du Studio écrit."""
        from wama.common.manifests.builtin.pipeline import FUNCTION_NODE_PREFIX
        # `label`, `outputs`, `share` exportés depuis le 2026-10-05 (session Writer) : le
        # GÉNÉRATEUR relit ce manifeste pour écrire `function_specs.py`, les colonnes de sortie et
        # la remise à zéro d'un ▶ borné — sans eux, un pipeline exporté puis régénéré perdait
        # ce que `reset_outputs` remplace. Ajout pur : un champ vide n'est pas écrit.
        # Un process AJOUTÉ par la card garde ses réglages (`added_params`), et un méta-process
        # reste le nœud `pipeline` qu'il est (2026-11-11) : `extended(graph())` rend le même.
        nodes = [{'id': spec.key,
                  'app': (self.function_key(spec) if spec.pipeline
                          else f'{FUNCTION_NODE_PREFIX}{self.function_key(spec)}'),
                  'params': dict(self.added_params.get(spec.key) or {}),
                  'process': {'degree': spec.degree, 'gpu': spec.gpu,
                             'watched': list(self.watched_of(spec)),
                             **({'toggle': spec.toggle} if spec.toggle else {}),
                             # 2026-11-18 : écrit seulement quand il est posé (ajout pur).
                             **({'required_by_steps': list(spec.required_by_steps)}
                                if spec.required_by_steps else {}),
                             # 2026-11-14 : écrit seulement quand il est posé (ajout pur).
                             **({'domains': list(spec.domains)} if spec.domains else {}),
                             # 2026-10-14 (ROADMAP §8d étape 4) : écrit seulement quand il est
                             # vrai — ajout pur, les autres pipelines exportés ne bougent pas.
                             **({'card_model': True} if spec.card_model else {}),
                             # 2026-10-22 : écrit seulement quand il est posé (ajout pur).
                             **({'upstream_switch': spec.upstream_switch}
                                if spec.upstream_switch else {}),
                             # 2026-11-18 : écrit seulement quand il est posé (ajout pur).
                             **({'switched_types': list(spec.switched_types)}
                                if spec.switched_types else {}),
                             **({'label': spec.label} if spec.label else {}),
                             **({'outputs': list(spec.outputs)} if spec.outputs else {}),
                             **({'share': spec.share} if spec.share != 1 else {}),
                             **({'eta': spec.eta} if isinstance(spec.eta, str) and spec.eta
                                else {}),
                             **({'result': spec.result}
                                if isinstance(spec.result, str) and spec.result else {}),
                             **({'result_format': spec.result_format}
                                if spec.result_format else {}),
                             # 2026-10-22 : écrit seulement quand il est posé (ajout pur).
                             **({'checks': list(spec.checks)} if spec.checks else {}),
                             # 2026-11-08 : écrit seulement quand il est posé (ajout pur).
                             **({'writes': list(spec.writes)} if spec.writes else {}),
                             # 2026-11-16 : écrit seulement quand il est posé (ajout pur).
                             **({'from_selection': spec.from_selection}
                                if isinstance(spec.from_selection, str) and spec.from_selection
                                else {}),
                             # 2026-11-29 : écrit seulement quand il est posé (ajout pur).
                             **({'cut_inputs': list(spec.cut_inputs)} if spec.cut_inputs else {}),
                             # 2026-12-01 : écrit seulement quand il est posé (ajout pur).
                             **({'composes_derived': spec.composes_derived}
                                if spec.composes_derived else {}),
                             # 2026-12-31 : écrit seulement quand il est posé (ajout pur).
                             **({'adds_parts': spec.adds_parts} if spec.adds_parts else {}),
                             # 2026-12-06 : écrit seulement quand il est posé (ajout pur).
                             **({'over_time': dict(spec.over_time)} if spec.over_time else {}),
                             # 2026-12-21 : écrit seulement quand il est posé (ajout pur).
                             **({'fuses_variations': True} if spec.fuses_variations else {}),
                             # 2026-12-25 : écrit seulement quand il est posé (ajout pur).
                             **({'launch_models': spec.launch_models}
                                if isinstance(spec.launch_models, str) and spec.launch_models
                                else {}),
                             # 2026-12-21 : le process détaché d'un aval (« Consigne » de l'imager,
                             # réglages du transcriber) — écrit seulement quand il est posé.
                             **({'split_from': spec.split_from} if spec.split_from else {})}}
                 for spec in self.specs]
        links = [{'from': upstream, 'to': spec.key, 'to_port': None}
                 for spec in self.specs for upstream in spec.depends_on]
        return {'nodes': nodes, 'links': links}

    def manifest(self) -> dict:
        """Manifeste `pipeline` du registre — exporté par `manifest_export --kind pipeline`."""
        from wama.common.app_registry import app_world
        from wama.common.manifests.builtin.pipeline import graph_to_body
        body = graph_to_body(self.graph())
        return {
            'manifest_kind': 'pipeline',
            'key': self.app,
            'schema_version': '1.0',
            'name': f"{self.label} ({len(body['nodes'])} process)",
            'description': self.description or (
                "Pipeline déclaré en code : chaque process est un nœud `function` du catalogue, "
                "chaque dépendance un lien."),
            'world': app_world(self.app),
            'owner': None,
            'visibility': 'public',
            'projects': [],
            'source': {'type': 'extract', 'ref': self.source_ref},
            'body': body,
        }

    # ── Le pipeline ÉTENDU d'une card (ROUTE §10.6 3.2bis, 2026-10-29) ───────────────────────
    def extended(self, graph: dict, resolve=None) -> 'AppPipeline':
        """Le pipeline d'une card AJUSTÉ par l'utilisateur : ce pipeline déclaré, plus les process
        que le graphe `graph` (forme canvas du Studio, celle de `graph()`) lui AJOUTE. Rend `self`
        quand le graphe n'ajoute rien : une card dont le pipeline est ouvert au Studio puis
        enregistré tel quel reçoit le MÊME objet que les autres.

        Les process déclarés gardent LEUR `ProcessSpec`, retrouvé par sa clé : leurs conditions
        (`applies`, `available`, `eta`…) sont du code, qu'un graphe ne porte pas — on ne les
        reconstruit jamais de lui. Deux règles (décisions de Fabien, 2026-10-29) :
          1. aucun process déclaré ne se retire — un `optional` se décoche (son interrupteur) ;
          2. un process s'ajoute EN AVAL ou EN DÉRIVATION des déclarés, jamais avant ni entre
             eux : les amonts d'un process déclaré restent ceux qu'il déclare. Sa glu lit son
             entrée par le pipeline DÉCLARÉ ou par le champ de la card : un amont ajouté serait
             joué puis ignoré sans un mot.
        Un process ajouté est une fonction du catalogue qui n'est l'étape d'aucune app ; il ne
        porte aucun champ de l'élément (`_NOT_ADDABLE`). Un refus lève `ValueError` en nommant
        le nœud.

        Un MÉTA-PROCESS (validé par Fabien le 2026-11-10 : un module du monde Data — Segmenter,
        Calculator — = un nœud `pipeline`, une ligne sur la card, sa ⚙ une section par
        sous-process) s'ajoute aussi : le nœud RÉFÉRENCE un pipeline enregistré, déployé par
        `expand_pipeline_nodes` avec `resolve` (ce que le compte de la card peut référencer,
        `card_pipelines.resolver_for`) ; ses membres sont des fonctions du catalogue sous les
        mêmes règles qu'un process ajouté, et il ne porte ni entrée ni sortie propre — ses
        données viennent de la card et vont à sa ligne. Sa surcharge des réglages internes est
        celle du nœud (`{<id interne>: {réglage: valeur}}`).

        Les RÉGLAGES d'un process ajouté (les `params` de son nœud) sont gardés
        (`added_params`) : `graph()` les rend, la glu commune les passe à la fonction.

        « Étendu » est le mot de la route (3.2 : seule la SOURCE des process d'une card s'étend) ;
        une « variante » est autre chose — une card dupliquée liée à sa source
        (`WAMA_COLLABORATION §7`)."""
        if self.base is not None:
            return self.base.extended(graph, resolve)
        from wama.common.manifests.builtin.pipeline import (expand_pipeline_nodes, node_kind,
                                                            pipeline_key, validate_pipeline_body)
        from wama.common.manifests.codegen.pipeline_decl import process_specs
        nodes = (graph or {}).get('nodes') or []
        others = [str(node.get('id')) for node in nodes
                  if node_kind(node) not in ('function', 'pipeline')]
        if others:
            raise ValueError(f"pipeline de {self.app} : seuls des process (nœuds fonction ou "
                             f"pipeline) composent une card — {', '.join(others)}")
        errors = validate_pipeline_body(graph or {})
        if errors:
            raise ValueError(f"pipeline de {self.app} : {' ; '.join(errors)}")
        read = {spec['key']: spec for spec in process_specs({'body': graph or {}})}
        missing = [key for key in self._by_key if key not in read]
        if missing:
            raise ValueError(f"pipeline de {self.app} : un process déclaré ne se retire pas (un "
                             f"optionnel se décoche) — {', '.join(missing)}")
        for key, spec in self._by_key.items():
            if read[key]['function'] != self.function_key(spec):
                raise ValueError(f"pipeline de {self.app} : « {key} » est un process déclaré, sa "
                                 f"fonction ne se remplace pas")
            if set(read[key]['depends_on']) != set(spec.depends_on):
                raise ValueError(f"pipeline de {self.app} : « {key} » est un process déclaré, ses "
                                 f"amonts restent ceux qu'il déclare — un process s'ajoute en aval "
                                 f"ou en dérivation, jamais avant ni entre deux process déclarés")
        params = {str(node.get('id')): dict(node.get('params') or {}) for node in nodes}
        added, metas = [], {}
        for key, node in read.items():
            if key in self._by_key:
                continue
            self._check_addable(key, node['function'], node)
            added.append(ProcessSpec(key, label=node['label'], depends_on=tuple(node['depends_on']),
                                     degree=node['degree'], function=node['function'],
                                     gpu=node['gpu'], share=node['share'],
                                     checks=tuple(node['checks'])))
        links = (graph or {}).get('links') or []
        for node in nodes:
            if node_kind(node) != 'pipeline':
                continue
            key, ref = str(node.get('id')), pipeline_key(node)
            if key in self._by_key:
                raise ValueError(f"pipeline de {self.app} : « {key} » est un process déclaré, sa "
                                 f"fonction ne se remplace pas")
            if resolve is None:
                raise ValueError(f"pipeline de {self.app} : « {key} » référence le pipeline {ref}, "
                                 f"qui se lit pour le compte de la card — aucun compte ici")
            deployed = expand_pipeline_nodes({'nodes': [node], 'links': []}, resolve)
            members = deployed['nodes']
            if not members:
                raise ValueError(f"pipeline de {self.app} : « {key} » — le pipeline {ref} est vide")
            loose = [str(m['id']) for m in members if node_kind(m) != 'function']
            if loose:
                raise ValueError(f"pipeline de {self.app} : « {key} » est un méta-process, il ne "
                                 f"compose que des fonctions (ses données viennent de la card et vont "
                                 f"à sa ligne) — {', '.join(loose)}")
            from wama.common.manifests.builtin.pipeline import function_key as node_function
            for member in members:
                self._check_addable(f"{key} › {member['id']}", node_function(member),
                                    member.get('process') or {})
            declared = node.get('process') or {}
            carried = [name for name in _NOT_ADDABLE if declared.get(name)]
            if carried:
                raise ValueError(f"pipeline de {self.app} : « {key} » est un process ajouté, il ne "
                                 f"porte aucun champ de la card ni chemin de code — "
                                 f"{', '.join(carried)}")
            added.append(ProcessSpec(
                key, label=declared.get('label', ''), pipeline=ref,
                depends_on=tuple(l['from'] for l in links if l.get('to') == key and l.get('from')),
                degree=declared.get('degree', REQUIRED), share=int(declared.get('share') or 1),
                gpu=bool(declared.get('gpu'))))
            metas[key] = deployed
        if not added:
            return self
        pipeline = AppPipeline(self.app, self.specs + tuple(added), label=self.label,
                               description=self.description, source_ref=self.source_ref,
                               model_of=self.model_of)
        pipeline.base = self
        pipeline.added = frozenset(spec.key for spec in added)
        pipeline.added_params = {spec.key: params.get(spec.key, {}) for spec in added}
        pipeline.metas = metas
        return pipeline

    def _check_addable(self, key: str, function: str, declared: dict) -> None:
        """Les règles d'un process AJOUTÉ (ou d'un membre de méta-process) : une fonction du
        catalogue, étape d'aucune app, sans champ de la card ni chemin de code (`_NOT_ADDABLE`).
        Lève `ValueError` en nommant le nœud."""
        from wama.common.catalog import function_catalog as fc
        if fc.get(function) is None:
            raise ValueError(f"pipeline de {self.app} : « {key} » — la fonction "
                             f"« {function} » n'est pas au catalogue")
        owner, step = process_of_function(function)
        if step is not None:
            raise ValueError(f"pipeline de {self.app} : « {key} » est une étape de card de "
                             f"{owner.app} — elle se lance sur une card de {owner.app}")
        carried = [name for name in _NOT_ADDABLE if declared.get(name)]
        if carried:
            raise ValueError(f"pipeline de {self.app} : « {key} » est un process ajouté, il ne "
                             f"porte aucun champ de la card ni chemin de code — "
                             f"{', '.join(carried)}")

    def ordered(self, keys=None) -> list:
        """Les process (tous, ou ceux de `keys`) dans l'ordre topologique du graphe."""
        from wama.common.manifests.builtin.pipeline import topo_order
        wanted = None if keys is None else set(keys)
        return [self._by_key[node['id']] for node in topo_order(self.graph())
                if wanted is None or node['id'] in wanted]

    # ── Lecture des lignes ──────────────────────────────────────────────────────────────────
    def rows(self, item) -> dict:
        """`{clé de process: ligne}` pour les process de CE pipeline qui ont déjà tourné — lues
        de ce que `preload` a posé sur l'élément (une requête pour toute une page), sinon de la
        base."""
        loaded = getattr(item, PRELOADED, None)
        if loaded is not None:
            return {row.node_id: row for row in loaded
                    if row.instance_key == '' and row.node_id in self._by_key}
        return {row.node_id: row
                for row in process_runs.lines(item).filter(instance_key='',
                                                           node_id__in=list(self._by_key))}

    def read_upstreams(self, spec: ProcessSpec, item) -> tuple:
        """Les amonts que le process LIT pour cet élément : tous (`depends_on`), sauf — quand son
        interrupteur `upstream_switch` est à faux — ceux qui rendent un type qu'il consomme (ses
        ports d'entrée) : il lit alors l'entrée de la card, et leur sortie ne le concerne plus. Ce
        que lisent la photo, la péremption, la relance et `upstream_output`."""
        if not spec.upstream_switch or getattr(item, spec.upstream_switch, True):
            return tuple(spec.depends_on)
        switched = self.switched_types(spec)
        return tuple(key for key in spec.depends_on
                     if self.output_type(self._by_key[key]) not in switched)

    def switched_types(self, spec: ProcessSpec) -> set:
        """Les types de port que l'interrupteur de lecture du process aiguille
        (`ProcessSpec.switched_types`) — à défaut, tous ceux qu'il consomme (ses ports d'entrée)."""
        return set(spec.switched_types) or {port.data_type for port in self._ports(spec)[0]}

    def read_closure(self, spec: ProcessSpec, item) -> set:
        """Les clés de TOUS les amonts que le process LIT pour cet élément — ceux qu'il lit
        (`read_upstreams`), et ceux qu'ils lisent, de proche en proche."""
        seen, pending = set(), list(self.read_upstreams(spec, item))
        while pending:
            upstream = pending.pop()
            if upstream not in seen:
                seen.add(upstream)
                pending.extend(self.read_upstreams(self._by_key[upstream], item))
        return seen

    def reading_switches(self, spec: ProcessSpec, upstream: str) -> tuple:
        """Les interrupteurs de lecture (`upstream_switch`) qui doivent être COCHÉS pour que le process
        lise cet amont, de près ou de loin — () : il le lit toujours. Ce que la page doit savoir pour
        verrouiller une étape comme `imposing_step` la juge (2026-12-04 : la refusion du composer se
        montrait imposée par tout rendu, cover ou non). La règle reste `read_closure`, rejouée ici
        sur les positions des interrupteurs ; la plus petite combinaison l'emporte."""
        switches = sorted({s.upstream_switch for s in self.specs if s.upstream_switch})
        for size in range(len(switches) + 1):
            for on in itertools.combinations(switches, size):
                if upstream in self.read_closure(spec, SimpleNamespace(**{s: s in on for s in switches})):
                    return on
        return tuple(switches)

    def switch_upstreams(self, spec: ProcessSpec) -> tuple:
        """Les amonts DIRECTS entre lesquels l'interrupteur de lecture du process aiguille — ceux qui
        rendent un type qu'il aiguille ; () sans interrupteur."""
        if not spec.upstream_switch:
            return ()
        switched = self.switched_types(spec)
        return tuple(key for key in spec.depends_on
                     if self.output_type(self._by_key[key]) in switched)

    def snapshot(self, spec: ProcessSpec, item, rows: dict | None = None) -> dict:
        """Photo de ce que le process SURVEILLE aujourd'hui : ses réglages, et l'empreinte de la
        sortie de chacun des amonts qu'il LIT (`read_upstreams`) qui a tourné ET compte encore
        (`_live_rows` : un amont sans ligne, ou qui n'a plus lieu, n'y figure pas) ; pour un
        process que la card AJOUTE, les réglages de son nœud (`node_settings`, sous `NODE_KEY`)."""
        rows = self._live_rows(item) if rows is None else rows
        taken = process_runs.snapshot(item, self.watched_of(spec))
        upstream = {key: _fingerprint_of(rows[key])
                    for key in self.read_upstreams(spec, item) if key in rows}
        if upstream:
            taken[UPSTREAM_KEY] = upstream
        if spec.key in self.added:
            taken[NODE_KEY] = self.node_settings(spec)
        # La COUPE des entrées que le process reçoit coupées (`cut_inputs`) : la changer le périme.
        # Écrite seulement quand la card masque quelque chose — la photo d'une card sans coupe est
        # celle d'avant, et retirer la coupe la retrouve.
        cut = self.cut_of(spec, item)
        if cut:
            taken[CUT_KEY] = cut
        # Les PISTES des réglages qu'il honore dans le temps (2026-12-06) : changer une image clé le
        # périme. Écrites seulement quand une piste existe — la photo d'une card sans piste est celle
        # d'avant, et retirer la piste la retrouve.
        tracks = self.tracks_of(spec, item)
        if tracks:
            taken[TRACKS_KEY] = tracks
        # Les MEMBRES d'une fusion (2026-12-21) : ses variations actives et ce qu'elles ont rendu.
        members = self.members_of(spec, item)
        if members:
            taken[MEMBERS_KEY] = members
        # Les parties AJOUTÉES (2026-12-31) : écrites seulement quand il y en a — la photo des autres cards est celle d'avant.
        if spec.adds_parts:
            from wama.common.services import added_parts
            parts = added_parts.photo(item)
            if parts:
                taken[PARTS_KEY] = parts
        return taken

    def members_of(self, spec: ProcessSpec, item) -> dict:
        """`{variation: {amont: empreinte}}` des variations ACTIVES de la card (`batch_plan.
        variations_of`) pour un process qui les fusionne (`fuses_variations`) — l'empreinte de ce que
        chacune a rendu pour les amonts que le process lit (`read_upstreams`). {} pour un autre
        process, ou une card sans variations (rien n'est lu)."""
        if not spec.fuses_variations or not self.played_by_variations(item):
            return {}
        from wama.common.services.batch_plan import variations_of
        out = {}
        for card in variations_of(item):
            rows = self.rows(card)
            out[str(card.pk)] = {key: _fingerprint_of(rows[key])
                                 for key in self.read_upstreams(spec, card)
                                 if key in rows and rows[key].status == JOB_SUCCESS}
        return out

    def tracks_of(self, spec: ProcessSpec, item) -> dict:
        """`{réglage: images clés}` des réglages que le process honore dans le temps
        (`ProcessSpec.over_time`) et pour lesquels la card a posé une piste. {} pour un process qui
        n'en honore aucun (rien n'est lu)."""
        if not spec.over_time:
            return {}
        tracks = item.__dict__.get(TRACKS_MEMO)
        if tracks is None:
            from wama.common.services import setting_tracks
            tracks = setting_tracks.tracks_of(item)
            if PRELOADED in item.__dict__:
                item.__dict__[TRACKS_MEMO] = tracks
        return {name: tracks[name] for name in spec.over_time if name in tracks}

    def cut_of(self, spec: ProcessSpec, item) -> dict:
        """`{port: plages masquées}` des entrées que le process reçoit telles que la card les a
        COUPÉES (`ProcessSpec.cut_inputs`, `media_marks.port_cuts`) — les seuls ports où la card
        masque quelque chose ; `{port: {'hidden', 'order'}}` quand elle en a aussi RÉORDONNÉ une
        piste (2026-12-14) : changer l'ordre périme. {} pour un process qui n'en déclare aucun
        (rien n'est lu)."""
        if not spec.cut_inputs:
            return {}
        # Dans la fenêtre d'une page (`preload`), la coupe d'une card se lit une fois — et pas du
        # tout pour une card sans geste (`CUTS_MEMO` posé vide par la lecture groupée).
        cuts = item.__dict__.get(CUTS_MEMO)
        if cuts is None:
            cuts = cuts_said(item)
            if PRELOADED in item.__dict__:
                item.__dict__[CUTS_MEMO] = cuts
        from wama.common.utils.media_marks import PLACE_SEP
        return {key: said for key, said in cuts.items() if key.partition(PLACE_SEP)[0] in spec.cut_inputs}

    def node_settings(self, spec: ProcessSpec) -> dict:
        """Ce que règle le NŒUD d'un process ajouté par la card (ROUTE §10.6 3.2bis marche 4) :
        les réglages de son nœud tels que la fonction les reçoit — passés par sa porte
        (`FunctionSpec.call_params`, qui type : « 3 » et 3 sont le même réglage). Pour un
        méta-process, chaque membre de son sous-graphe DÉPLOYÉ avec sa fonction : sa surcharge par
        la card comme ce que l'auteur du pipeline référencé y a changé (il est lu à chaque
        lancement, décision du 2026-11-06) rendent sa ligne périmée."""
        from wama.common.catalog import function_catalog as fc
        from wama.common.manifests.builtin.pipeline import function_key

        def effective(key, raw):
            function = fc.get(key)
            try:
                values = function.call_params(raw) if function is not None else dict(raw or {})
            except ValueError:
                # Refusé au lancement, en le nommant : la photo garde ce qui est écrit.
                values = dict(raw or {})
            return process_runs.snapshot(values, list(values))

        if spec.pipeline:
            return {member['id']: {'function': function_key(member),
                                   'params': effective(function_key(member), member.get('params'))}
                    for member in (self.metas.get(spec.key) or {}).get('nodes') or []}
        return effective(self.function_key(spec), self.added_params.get(spec.key))

    @staticmethod
    def enabled(spec: ProcessSpec, item) -> bool:
        """Le process est-il ACTIVÉ pour cet élément ? Toujours, sauf un `optional` dont
        l'interrupteur (`toggle`) est à faux."""
        return not spec.toggle or bool(getattr(item, spec.toggle, False))

    @staticmethod
    def can_run(spec: ProcessSpec) -> bool:
        """Le process PEUT-il avoir lieu ici (`available`) ? Une disponibilité illisible vaut NON :
        un process qui ne peut pas tourner ne doit pas être retenu au lancement."""
        if spec.available is None:
            return True
        try:
            return bool(spec.available())
        except Exception:
            return False

    @classmethod
    def imposed(cls, spec: ProcessSpec, model_key) -> bool:
        """Le modèle de la card IMPOSE-t-il ce process, quel que soit son interrupteur
        (`ProcessSpec.required_by`) ? Jamais sous un modèle inconnu (« auto » non tiré)."""
        if not spec.required_by or not model_key:
            return False
        from wama.common.utils.auto_model import is_auto
        if is_auto(model_key):
            return False
        from wama.common.utils.model_capabilities import catalog_capabilities
        from wama.common.utils.param_schema import condition_met
        return condition_met(spec.required_by, catalog_capabilities(model_key))

    @classmethod
    def degree_of(cls, spec: ProcessSpec, model_key=None) -> str:
        """Le degré EFFECTIF du process : requis quand le modèle de la card l'IMPOSE
        (`required_by`) — son échec fait alors échouer la card, comme celui de tout requis : le
        rendu n'aurait rien à suivre. Sous un modèle inconnu (« auto » vu de la page), un process
        qui PEUT être imposé compte comme requis : un échec ne se tait pas faute de savoir."""
        if spec.required_by and (cls.imposed(spec, model_key) or not model_key):
            return REQUIRED
        return spec.degree

    def imposing_step(self, spec: ProcessSpec, item, model_key=None):
        """L'étape ACTIVÉE qui impose celle-ci à cet élément (`ProcessSpec.required_by_steps`),
        ou None. Activée au sens de `switched_on` — l'intention de l'utilisateur, celle que lit
        l'écran (`wama-params.js`) : le débruitage coché impose le nivellement, qu'il ait lieu ou
        non sur cette card (un document repris ne transcrit pas : aucun des deux n'y a lieu)."""
        for key in spec.required_by_steps:
            imposer = self._by_key[key]
            # Seulement une étape qui LIT celle-ci (2026-11-18) : le cover qui reprend l'audio
            # d'entrée (`upstream_switch` coupé) ne dépend plus de la refusion.
            if (self.switched_on(imposer, item, model_key)
                    and spec.key in self.read_closure(imposer, item)):
                return imposer
        return None

    def switched_on(self, spec: ProcessSpec, item, model_key=None) -> bool:
        """Activé pour cet élément : son interrupteur (`enabled`), ou imposé — par le modèle de la
        card (`imposed`) ou par une autre étape activée (`imposing_step`)."""
        return (self.enabled(spec, item) or self.imposed(spec, model_key)
                or self.imposing_step(spec, item, model_key) is not None)

    #: Ce que l'écran DIT d'une étape imposée — sur la bande (`card_rows`, `imposed_by`) et dans
    #: les réglages (`wama-params.js`, `IMPOSED_NOTE` / `IMPOSED_BY_STEP_NOTE` : garde V8).
    IMPOSED_BY_MODEL = "Imposée par le modèle choisi"
    IMPOSED_BY_STEP = "Imposée par l'étape « {label} »"

    def imposed_by(self, spec: ProcessSpec, item, model_key=None) -> str:
        """Pourquoi l'étape est imposée à cet élément — '' si elle ne l'est pas."""
        if self.imposed(spec, model_key):
            return self.IMPOSED_BY_MODEL
        imposer = self.imposing_step(spec, item, model_key)
        return self.IMPOSED_BY_STEP.format(label=imposer.label or imposer.key) if imposer else ''

    def starved(self, spec: ProcessSpec, item, model_key=None) -> bool:
        """Le process est-il PRIVÉ de son entrée par l'utilisateur ? Une de ses entrées REQUISES
        (les ports de son `FunctionSpec`) n'est rendue que par des amonts qu'il LIT et que
        l'utilisateur a COUPÉS — leur interrupteur à faux, ou eux-mêmes privés de la leur.
        2026-11-07, décision de Fabien (« rendu facultatif ») : le rendu du composer coupé, la
        sortie et les partition et paroles de sortie, qui ne lisent que lui, n'ont plus lieu.
        Un amont qui n'a pas lieu pour une autre raison (`applies` : les amonts ALTERNATIFS du
        rendu, la synthèse d'un avatar fourni en audio) ne prive de rien — l'aval lit alors
        l'entrée de la card, comme avant ; une entrée OPTIONNELLE non plus.

        Une entrée de la CARD n'est jamais privée : quand l'amont qui la rend PREND lui-même un
        port du même nom, il TRANSFORME cette entrée-là (la lecture des pages scannées de
        l'anonymizer prend et rend le `work_file`, la préparation audio du transcriber son
        `work_audio`) — coupé, l'aval lit l'original, la règle d'`upstream_output`. Mesuré le
        jour même sur les dix apps : sans cette précision, couper la lecture des pages scannées
        aurait retiré la détection et l'occultation du texte. Seul un LIEN entre étapes (la
        `native` que lit la sortie, l'`audio` rendu que lit la partition de sortie) prive.

        Et un port qui EST une entrée de la card (son nom au vocabulaire commun des entrées,
        `app_modes.INPUT_TYPES` : `prompt`, `work_audio`…) n'est jamais privé non plus : la card le
        fournit. Vécu le 2026-11-08 : les paroles de l'entrée, une case, alimentent la consigne de
        « Écrire les paroles » — décochées, l'étape se serait crue sans consigne."""
        from wama.common.utils.app_modes import INPUT_TYPES
        # Une étape qu'il IMPOSE et qu'il lit (`required_by_steps` : il ne peut pas s'en passer),
        # privée de son entrée, le prive aussi (2026-11-18) : le cover qui reprend la refusion,
        # sans pistes séparées, n'a pas lieu — il ne retombe pas sur l'entrée de la card en silence.
        for key in self.read_closure(spec, item):
            upstream = self._by_key[key]
            if spec.key in upstream.required_by_steps and self.starved(upstream, item, model_key):
                return True
        required = [port for port in self._ports(spec)[0]
                    if not port.optional and port.key not in INPUT_TYPES]
        if not required:
            return False
        if spec.adds_parts:
            from wama.common.services import added_parts
            if added_parts.photo(item):        # des parties ajoutées à composer : il n'a pas besoin de l'amont coupé
                return False
        upstreams = [self._by_key[key] for key in self.read_upstreams(spec, item)]
        for port in required:
            providers = [up for up in upstreams if self.output_type(up) == port.data_type]
            if not providers or any(port.key in {p.key for p in self._ports(up)[0]}
                                    for up in providers):
                continue                       # pas d'amont, ou une entrée de la card transformée
            if all(self._cut(up, item, model_key) for up in providers):
                return True
        return False

    def _cut(self, spec: ProcessSpec, item, model_key=None) -> bool:
        """L'utilisateur a-t-il coupé ce process — son interrupteur, ou son entrée (`starved`) ?"""
        return ((bool(spec.toggle) and not self.switched_on(spec, item, model_key))
                or self.starved(spec, item, model_key))

    def takes_place(self, spec: ProcessSpec, item, model_key=None) -> bool:
        """LE lieu où l'on décide qu'un process a lieu pour un élément : activé (`toggle`, ou
        imposé par le modèle — `required_by`), disponible ici (`available`), servi par le modèle
        (`applies`) et nourri (`starved`). Un process ALTERNATIF (le `plan` du composer face à
        `extract_score`) pose la question de son rival ICI, pour qu'elle n'ait qu'une réponse."""
        return (self.switched_on(spec, item, model_key) and self.can_run(spec)
                and self.applies(spec, item, model_key)
                and not self.starved(spec, item, model_key)
                and self.fuses_here(spec, item))

    def from_fusion(self) -> set:
        """Les process qu'une source de plan d'essais joue sur sa MEILLEURE VERSION : chaque process
        qui fusionne ses variations (`ProcessSpec.fuses_variations`) et tout son aval, de proche en
        proche (`depends_on`). Vide pour un pipeline qui ne fusionne rien."""
        reach = {spec.key for spec in self.specs if spec.fuses_variations}
        grown = bool(reach)
        while grown:
            grown = False
            for spec in self.specs:
                if spec.key not in reach and reach.intersection(spec.depends_on):
                    reach.add(spec.key)
                    grown = True
        return reach

    def fusion_stands(self, rows, states) -> bool:
        """La card porte-t-elle ENCORE le résultat de sa fusion ? Une ligne de fusion rendue dans un de ces
        `states` (`still_rendered` : une relance annoncée n'a encore rien effacé), qu'aucune étape rendant LA
        MÊME CHOSE (`fusion_rivals`) n'a remplacée depuis. Ce qui compte est qu'elle soit PARTIE après la
        fusion, pas son état : relancée, arrêtée ou en échec ensuite, elle a écrit ou effacé le résultat ;
        annoncée ou en attente sans être partie, elle n'a touché à rien (2026-12-29). Le doute — un import
        illisible, parti sans rien écrire — se tranche contre la fusion : plus de guidage, jamais un faux. La
        seule règle : la mesure (`result_evaluation.best_versions`) et l'accord des versions
        (`fusion_process.fusion_analysis`)."""
        from wama.common.services.process_runs import still_rendered
        rows = [row for row in rows if row.instance_key == '']
        fusing, rivals = {spec.key for spec in self.specs if spec.fuses_variations}, self.fusion_rivals()
        fused_at = max((row.finished_at for row in rows if row.node_id in fusing and row.finished_at is not None
                        and still_rendered(row, states)), default=None)
        return fused_at is not None and not any(
            row.node_id in rivals and row.started_at is not None and row.started_at > fused_at for row in rows)

    def fusion_rivals(self) -> set:
        """Les étapes qui rendent la MÊME CHOSE qu'une fusion (même `result` ou même sortie déclarés : la
        transcription, l'import, la détection) — jamais une préparation : un nivellement rejoué seul ne
        réécrit pas le texte."""
        beyond, fusing = self.from_fusion(), [spec for spec in self.specs if spec.fuses_variations]
        return {spec.key for spec in self.specs if spec.key not in beyond and any(
            (spec.result and spec.result == fused.result) or set(spec.outputs) & set(fused.outputs)
            for fused in fusing)}

    def fuses_here(self, spec: ProcessSpec, item) -> bool:
        """La règle de la FUSION sur le lieu d'un process (`ROUTE §10.6` 4.5 : « ce qui la suit tourne
        une fois, sur la source, sur la meilleure version ») : une VARIATION ne joue ni la fusion ni son
        aval (`from_fusion`) ; une étape qui fusionne (`fuses_variations`) n'a lieu que sur une card dont
        des variations jouent une part du plan (`played_by_variations`). Toute autre étape, oui."""
        if spec.fuses_variations and not self.played_by_variations(item):
            return False
        if spec.key in self.from_fusion():
            from wama.common.utils.derived_cards import VARIATION, role_kind
            return role_kind(getattr(item, 'derived_role', '')) != VARIATION
        return True

    @staticmethod
    def model_serves(spec: ProcessSpec, model_key) -> bool:
        """Le modèle a-t-il ce que le process exige (`ProcessSpec.needs`) ? Oui sans exigence ou
        sous un modèle inconnu (« auto » non tiré) : on ne devine pas le tirage."""
        if not spec.needs or not model_key:
            return True
        from wama.common.utils.auto_model import is_auto
        if is_auto(model_key):
            return True
        from wama.common.utils.model_capabilities import catalog_capabilities
        from wama.common.utils.param_schema import condition_met
        return condition_met(spec.needs, catalog_capabilities(model_key))

    @staticmethod
    def in_domain(spec: ProcessSpec, item) -> bool:
        """L'élément est-il d'un domaine auquel le process se réserve (`ProcessSpec.domains`) ?
        Oui sans réserve déclarée."""
        if not spec.domains:
            return True
        from wama.common.utils.app_modes import element_domain_or_first
        return element_domain_or_first(item) in spec.domains

    @classmethod
    def applies(cls, spec: ProcessSpec, item, model_key=None) -> bool:
        """Le process a-t-il lieu pour cet élément ? Son DOMAINE d'abord (`ProcessSpec.domains`,
        une donnée), puis les CAPACITÉS du modèle (`ProcessSpec.needs`, une donnée), puis ce qui
        juge l'élément (`ProcessSpec.applies`). Dans une fenêtre de `preload`, la réponse est
        retenue par (process, modèle) : hors d'elle (la tâche), elle est reposée à chaque fois."""
        if spec.applies is None and not spec.needs and not spec.domains:
            return True

        def judge():
            return cls.in_domain(spec, item) and cls.model_serves(spec, model_key) and (
                spec.applies is None or bool(spec.applies(item, model_key)))
        memo = getattr(item, '__dict__', {}).get(APPLIES_MEMO)
        if memo is None:
            return judge()
        key = (spec.key, model_key)
        if key not in memo:
            memo[key] = judge()
        return memo[key]

    def applicable(self, item, model_key=None) -> list:
        """Les process qui ont lieu pour cet élément, dans l'ordre de lancement (`takes_place`)."""
        return [spec for spec in self.ordered() if self.takes_place(spec, item, model_key)]

    def still_counts(self, spec: ProcessSpec, item, model_key=None) -> bool:
        """La ligne de ce process COMPTE-t-elle encore pour l'élément — pour la péremption, l'état
        de la card, la photo de son aval ? Oui tant que l'ÉLÉMENT le demande : un `optional`
        désactivé ne compte plus (règle 4.4), ni un process que le modèle ne sert plus pour lui
        (`applies` : un nivellement décoché, un audio de cover retiré). Sous un modèle encore
        inconnu (« auto » non tiré, `requested_model` → None), seul l'interrupteur juge : on ne
        devine pas le tirage (`card_rows`). La DISPONIBILITÉ (`available`, ce qui est installé
        ici) ne juge pas : désinstaller un modèle ne change pas la card, ses résultats valent.

        Avant le 2026-10-21, seul l'interrupteur jugeait : la ligne d'un amont qui n'avait plus
        lieu restait, périmée par le réglage qui l'écartait — et son aval, rejoué sans lui,
        redevenait périmé à chaque relecture (mesuré : `refresh` → {'render'} après la relance,
        card à jamais « périmée »). Le composer y était exposé (cover retiré après extraction),
        la préparation audio du transcriber l'aurait été à chaque nivellement décoché."""
        if (not self.switched_on(spec, item, model_key) or self.starved(spec, item, model_key)
                or not self.fuses_here(spec, item)):
            return False
        return model_key is None or self.applies(spec, item, model_key)

    def output_of(self, item, key: str, model_key=None) -> str:
        """Le fichier (relatif à MEDIA_ROOT) que le process `key` a rendu à cet élément et que son
        aval doit LIRE — le premier de ses `outputs` que l'élément porte ; '' quand le process n'a
        pas lieu pour lui (`takes_place`, le même lieu que le lancement), ou qu'il n'a rien rendu.
        Un aval lit donc la sortie de son amont par CE geste, jamais par le champ seul : une card
        dont le nivellement est décoché garde son ancien audio préparé, que la transcription ne
        doit plus écouter (2026-10-21 ; le composer le disait à la main pour ses partitions)."""
        spec = self.spec(key)
        if not self.takes_place(spec, item, model_key):
            return ''
        for field in spec.outputs:
            value = getattr(item, field, None)
            name = getattr(value, 'name', value) if value else ''
            if isinstance(name, str) and name:
                return name
        return ''

    def produced_fields(self, item) -> list:
        """Les champs FICHIER de l'élément que ses process ont ÉCRITS — ce dont une copie repart
        sans (`duplicate_instance`, 2026-10-21) : le champ déclaré d'un process (`outputs`) quand ce
        process a lieu pour l'élément (au modèle qu'il demande), ou qu'une de ses lignes
        d'exécution a rendu ce fichier (un ancien résultat). Un champ déclaré qui n'est ni l'un ni
        l'autre a été DONNÉ par l'utilisateur : l'audio d'un avatarizer « standalone » est la sortie
        déclarée de `speak`, qui n'a lieu qu'en mode « pipeline » — la copie le garde. Rien n'est
        nommé par app : les vues recopiaient ces listes à la main, en deux exemplaires (vue de la
        card, fabrique des lots), et elles avaient dérivé (`parts_score` du composer)."""
        model_key = self.requested_model(item)
        rows = self.rows(item)
        produced = []
        for spec in self.specs:
            row = rows.get(spec.key)
            # Sous « auto » non tiré, `applies` juge sans modèle ; une ligne passée tranche alors.
            takes_place = self.takes_place(spec, item, model_key)
            for field in spec.outputs:
                value = getattr(item, field, None)
                name = getattr(value, 'name', value) if value else ''
                if not name or field in produced:
                    continue
                if takes_place or (row is not None and row.output_ref == name):
                    produced.append(field)
        return produced

    def upstream_output(self, item, key: str, data_type: str, model_key=None) -> str:
        """Le fichier de type `data_type` (une nature de PORT : `audio`, `score`…) que le process
        `key` LIT de son amont — la sortie (`output_of`) du plus PROCHE de ses amonts, de proche
        en proche par `depends_on` et le plus en aval d'abord, qui rend ce type (le port de sortie
        de son `FunctionSpec`), a lieu pour l'élément ET a rendu son fichier. '' quand aucun : le
        process lit alors l'entrée de la card. Un amont qui a lieu sans avoir rendu (son process
        a échoué — sa ligne le dit, et l'aval s'en trouve périmé) laisse la place au précédent :
        une transformation de plus qui manque ne fait pas écouter l'original.

        La donnée suit les liens que le pipeline DÉCLARE (2026-10-21) : la transcription écoute
        l'audio débruité, sinon nivelé, sinon l'original ; les locuteurs, en aval d'elle, le même
        — sans que la glu nomme ses amonts. Le rendu du composer suit la partition extraite ou
        écrite, deux amonts exclusifs (`applies`). Seuls les amonts LUS comptent
        (`read_upstreams`) : un process dont l'interrupteur `upstream_switch` est coupé lit
        l'entrée de la card pour le type qu'il consomme (2026-10-22)."""
        spec = self.spec(key)
        if (spec.upstream_switch and not getattr(item, spec.upstream_switch, True)
                and data_type in self.switched_types(spec)):
            return ''
        order = {s.key: index for index, s in enumerate(self.ordered())}
        for upstream in sorted(self.read_closure(spec, item), key=lambda name: -order[name]):
            # Une sortie MULTIPLE (des pistes) n'est pas UN fichier de ce type (`renders_many`).
            if (self.output_type(self.spec(upstream)) == data_type
                    and not self.renders_many(self.spec(upstream))):
                found = self.output_of(item, upstream, model_key)
                if found:
                    return found
        return ''

    def input_of(self, item, key: str, data_type: str, model_key=None) -> str:
        """Le CHEMIN du fichier de type `data_type` que le process `key` lit : la sortie de son
        amont (`upstream_output`), sinon l'entrée PRINCIPALE de la card (le champ que l'app
        déclare à l'aperçu, `PreviewRegistry.register(file_field=…)`, sans en juger le type : une
        vidéo porte le son qu'un process transcrit). '' sans fichier. Le geste de toute
        lecture de « ce que ce process a écouté » : la glu du transcriber, et les mesures sans
        référence de sa sortie (2026-10-22)."""
        from django.conf import settings
        from wama.common.utils.preview_registry import PreviewRegistry
        upstream = self.upstream_output(item, key, data_type, model_key)
        if upstream:
            return os.path.join(settings.MEDIA_ROOT, upstream)
        field = (PreviewRegistry.get(self.app) or {}).get('file_field') or ''
        # Lu comme l'aperçu le lit (`detail_registry.spec_value`, 2026-11-25) : un champ, un PORT
        # (lecteur commun des entrées), ou une liste dont le premier non vide.
        from wama.common.utils.detail_registry import spec_value
        value = spec_value(item, field) if field else None
        from wama.common.services.light_inputs import read_path
        return read_path(value.name) if value and getattr(value, 'name', '') else ''

    def backfill_prior_runs(self, item) -> dict:
        """BACKFILL (le mot de `backfill_platform_refs` : poser après coup ce qu'un enregistrement
        antérieur n'a pas reçu). Le même pour toutes les apps à pipeline — rien n'y dépend de
        l'app ; « adoption », son premier nom (13/10), se lisait comme l'adoption d'une BRIQUE par
        une app et a fait croire le transcriber à part (relevé par Fabien, 2026-10-14).

        Un élément RÉUSSI avant que son app ne déclare ce pipeline n'a aucune ligne : rien n'y
        était « à jour », donc toute relance rejouait TOUT — le ▶ « Locuteurs » d'une transcription
        du 28/09 (pipeline du 03/10) réécoutait l'audio entier (constat de Fabien, 2026-10-13 ;
        65 transcriptions seulement avaient une ligne).

        Son succès PROUVE que ses process `required` ont rendu (règle 4.4 : l'échec d'un required
        fait échouer la card) : ils reçoivent une ligne `SUCCESS`, photo des réglages d'aujourd'hui
        — ceux qui ont produit le résultat, l'élément n'ayant pas été relancé depuis. Un `optional`
        n'en reçoit pas : on ne sait pas s'il a tourné, il reste à jouer. Rien pour un élément qui
        a déjà une ligne de ce pipeline, ou qui n'est pas réussi. Rend `{clé: ligne}` posées.

        Appelé par `preload` (toute page de file, toute card relue) et par `begin_processing`
        (tout lancement, avant le passage à RUNNING) : un ▶ venu de l'assistant ou d'une action
        programmée, sur une card qu'aucune page n'a relue, rejouait sinon tout (mesuré le
        2026-10-14 : 372 transcriptions réussies encore sans ligne). La photo est celle de la
        première de ces lectures, donc AVANT qu'un réglage n'y change."""
        if getattr(item, 'status', None) != JOB_SUCCESS or self.rows(item):
            return {}
        model_key = self.requested_model(item)
        backfilled = {}
        for spec in self.applicable(item, model_key):
            if spec.degree != REQUIRED:
                continue
            output_ref = next((getattr(item, f).name for f in spec.outputs
                               if getattr(getattr(item, f, None), 'name', '')), '')
            row = process_runs.safely(
                process_runs.succeed, item, spec.key, process_key=self.function_key(spec),
                output_ref=output_ref, model_key=model_key or '',
                output_summary={'backfilled': True},
                settings_snapshot=self.snapshot(spec, item, backfilled))
            if row is not None:
                backfilled[spec.key] = row
        return backfilled

    # ── Péremption, sélection, état ─────────────────────────────────────────────────────────
    def refresh(self, item) -> set:
        """Passe `STALE` les lignes en succès qui ne sont plus à jour ; rend leurs clés.

        Ne regarde que les process qui ONT une ligne : seul un résultat rendu peut être périmé,
        et un amont jamais lancé (un process qui n'avait pas lieu) ne périme personne. Une ligne
        qui ne compte plus (`still_counts` : `optional` désactivé, process qui n'a plus lieu) est
        ignorée : ni périmée, ni cause de péremption (règle 4.4) — c'est son ABSENCE de la photo
        de l'aval qui périme celui-ci, une fois, s'il avait été rendu avec elle.
        """
        rows = self._live_rows(item)
        # Une VERSION qu'on regarde (`revisions.item_at`) porte les lignes de son passage : les juger
        # périmées écrirait dans celles de la card.
        if not rows or getattr(item, 'version_shown', None):
            return set()
        known = [spec for spec in self.specs if spec.key in rows]
        current = self._current_photos(item, known, rows)
        self._settle_same_values(item, [spec for spec in known if rows[spec.key].status == JOB_SUCCESS], rows, current)
        stale = process_runs.stale_nodes(
            states={spec.key: rows[spec.key].status for spec in known},
            depends_on={spec.key: [d for d in self.read_upstreams(spec, item) if d in rows]
                        for spec in known},
            snapshots={spec.key: rows[spec.key].settings_snapshot or {} for spec in known},
            current=current, kept=self._kept(rows))
        if stale:
            process_runs.mark_stale(item, stale)
            for key in stale:             # les lignes déjà lues (préchargées) disent la même chose
                rows[key].status = JOB_STALE
        return stale

    def settle_back(self, item) -> set:
        """L'inverse de `refresh`, APRÈS un réglage enregistré, défait ou rétabli (2026-12-27) : une ligne
        périmée que la même règle (`process_runs.stale_nodes`) dirait à jour aujourd'hui — le réglage est
        revenu à sa valeur du lancement, ses amonts sont à jour — redevient `SUCCESS`. Rend ses clés.
        Restent périmées celles dont un fichier d'entrée surveillé a été écrit par une page d'édition :
        réécrit en place, il garde son chemin, la photo ne dit pas s'il a changé (`surface_views.write_edited`).
        Et celles dont une FUSION a remplacé le résultat (2026-12-29) : revenue au modèle d'avant, la card porte
        encore la meilleure version — la dire à jour ferait résumer ce texte-là au nom de ce modèle."""
        if (getattr(item, 'version_shown', None) or getattr(item, 'status', None) in process_runs.OPEN_STATES
                or not process_runs.lines(item).filter(status=JOB_STALE).exists()):
            return set()
        from wama.common.services import card_history
        rows = self._live_rows(item)
        known = [spec for spec in self.specs if spec.key in rows]
        written = card_history.edited_fields(item)
        held = {spec.key for spec in known if rows[spec.key].status == JOB_STALE
                and not written & set(self.watched_of(spec))
                # Sa sortie a quitté la card (`release_intermediates`) : elle se refait, elle ne se retrouve pas.
                and not (rows[spec.key].output_ref and spec.outputs
                         and not any(getattr(item, field, None) for field in spec.outputs))}
        if self.from_fusion() and self.fusion_stands(self.rows(item).values(), process_runs.RENDERED_STATES):
            held -= self.fusion_rivals()
        current = self._current_photos(item, known, rows)
        self._settle_same_values(item, [spec for spec in known if spec.key in held], rows, current)
        still = process_runs.stale_nodes(
            states={spec.key: JOB_SUCCESS if spec.key in held else rows[spec.key].status for spec in known},
            depends_on={spec.key: [d for d in self.read_upstreams(spec, item) if d in rows] for spec in known},
            snapshots={spec.key: rows[spec.key].settings_snapshot or {} for spec in known},
            current=current, kept=self._kept(rows))
        back = held - still
        process_runs.mark_settled(item, back)
        return back

    #: Ce qui, hors d'un réglage de la card, a périmé une étape (les clés en `@` de sa photo).
    OTHER_CAUSES = ((CUT_KEY, 'coupe changée'), (TRACKS_KEY, 'images clés changées'), (NODE_KEY, 'réglages de l’étape changés'),
                    (MEMBERS_KEY, 'variations changées'), (PARTS_KEY, 'pistes ajoutées changées'))

    def stale_reasons(self, item, rows: dict) -> dict:
        """`{étape périmée: {short, detail, title}}` — le petit texte qui dit POURQUOI (2026-12-27, demande de
        Fabien) : les réglages changés depuis son lancement, de quelle valeur à quelle autre, quand et par qui
        (`setting_changes`) ; sinon l'amont en cause. Une étape dont rien n'explique l'état n'en a pas."""
        from wama.common.services import setting_changes
        if not any(row.status == JOB_STALE for row in rows.values()):
            return {}
        rows = self._live_rows(item)            # comme `refresh` : une étape qui ne compte plus n'explique rien
        specs = [spec for spec in self.specs if spec.key in rows and rows[spec.key].status == JOB_STALE]
        photos, out, schema = self._current_photos(item, specs, rows), {}, setting_changes._schema(item)
        for spec in specs:
            row = rows[spec.key]
            taken, now = row.settings_snapshot or {}, photos.get(spec.key) or {}
            found = setting_changes.explained(
                setting_changes.causes_of(item, taken, now, row.started_at or row.finished_at,
                                          schema)) if taken else {}
            if not found:
                late = [self._by_key[up].label or up for up in self.read_upstreams(spec, item)
                        if up in rows and rows[up].status == JOB_STALE]
                was, new = taken.get(UPSTREAM_KEY) or {}, now.get(UPSTREAM_KEY) or {}
                moved = [up for up in self._by_key if process_runs._fingerprints_changed(
                    {k: v for k, v in was.items() if k == up}, {k: v for k, v in new.items() if k == up})] if taken else []
                redone = [f"« {self._by_key[up].label or up} » " + ('a changé' if up in new else 'n’en fait plus partie')
                          for up in moved]
                other = next((said for key, said in self.OTHER_CAUSES if taken and taken.get(key) != now.get(key)), '')
                text = (f"à cause de « {late[0]} »" if late else redone[0] if redone else other)
                found = {'short': text, 'detail': '', 'title': f'Périmé : {text}'} if text else {}
            if found:
                out[spec.key] = found
        return out

    @staticmethod
    def _run_mark(row) -> str:
        """Ce qui désigne UNE exécution rendue d'une ligne : l'heure de sa fin. La péremption ne
        la touche pas (`mark_stale` ne change que l'état) ; rejouée, la ligne en prend une autre."""
        return row.finished_at.isoformat() if row.finished_at else ''

    def kept_upstreams(self, spec: ProcessSpec, item) -> dict:
        """`{amont: l'exécution reprise}` — les amonts que `spec` LIT, périmés, dont la sortie est
        encore là : ceux qu'un lancement « ne pas rejouer » de `spec` reprend tels quels
        (`steps_to_run(keep_upstreams=)`). Le squelette les inscrit sur la ligne rendue
        (`KEPT_KEY`)."""
        rows = self._live_rows(item)
        return {key: self._run_mark(rows[key]) for key in self.read_upstreams(spec, item)
                if key in rows and rows[key].status == JOB_STALE
                and not process_runs.output_lost(rows[key])}

    @classmethod
    def _kept(cls, rows: dict) -> dict:
        """`{process: {amonts}}` — pour chaque ligne rendue sur des amonts GARDÉS (`KEPT_KEY`),
        ceux dont l'exécution reprise est toujours LA MÊME, périmée : leur péremption ne se propage
        pas à elle (`process_runs.stale_nodes`). Un amont REJOUÉ est une autre exécution : l'accord
        ne vaut plus pour lui, même s'il se périme de nouveau ensuite — la règle commune reprend."""
        held = {}
        for key, row in rows.items():
            named = (row.output_summary or {}).get(KEPT_KEY)
            if not isinstance(named, dict):
                continue
            still = {up for up, run in named.items()
                     if up in rows and rows[up].status == JOB_STALE and cls._run_mark(rows[up]) == run}
            if still:
                held[key] = still
        return held

    def _settle_same_values(self, item, known, rows, current) -> None:
        """Un select de MODÈLE dont la valeur ÉCRITE a changé sans que le modèle change ne périme
        pas son étape (décision de Fabien du 2026-11-19, « un réglage repassé sur "auto" qui tire le
        même modèle ne périme pas l'étape » — vécu sur le lot 904 : sa ⚙ a écrit
        `separation_model = auto` sur sept cards et périmé leur séparation). La comparaison porte
        sur le modèle RÉSOLU (`_same_model`). Quand c'est le même, la PHOTO de la ligne prend la
        valeur d'aujourd'hui (la forme de `process_runs.settle_setting`) : un seul tirage, et la
        ligne se lit ensuite comme rendue sous cette valeur — ce qu'elle serait si elle avait été
        lancée ainsi. Les selects de modèle ne sont cherchés que pour une ligne dont un réglage a
        bougé : la lecture d'une card à jour ne paie rien. De même un curseur rapide/qualité laissé
        VIDE, écrit à la valeur qu'il valait déjà (`auto_model.same_intent`, 2026-12-27), et un usage
        changé quand le modèle est nommé (`auto_model.usage_unread`, 2026-12-28)."""
        from wama.common.utils.auto_model import same_intent, usage_unread
        for spec in known:
            row = rows[spec.key]
            taken, now = row.settings_snapshot or {}, current.get(spec.key) or {}
            moved = [name for name in taken
                     if not name.startswith('@') and name in now and taken[name] != now[name]]
            if not moved:
                continue
            selects = self.model_settings(spec)
            settled = {name: now[name] for name in moved
                       if (self._same_model(item, row, name, taken[name], now[name], alone=len(selects) == 1)
                           if name in selects else same_intent(self.app, item, name, taken[name], now[name])
                           or usage_unread(self.app, item, name))}
            if settled:
                row.settings_snapshot = {**taken, **settled}
                process_runs.safely(row.save, update_fields=['settings_snapshot'])

    def _same_model(self, item, row, name: str, before, after, alone: bool) -> bool:
        """Le select de modèle `name`, passé de `before` à `after`, désigne-t-il le MÊME modèle ?
        Repassé sur « auto » : ce que le tirage rend AUJOURD'HUI pour la card (`auto_model.
        launch_key`, la clé d'un lancement — curseur, compte et catalogue du moment —, sans le
        relais « cloud si saturé » : il dépend de la carte à l'instant et s'annonce à la console,
        ce qu'une lecture ne fait pas). D'« auto »
        vers un modèle nommé : celui que la ligne a employé, quand l'étape ne lit que ce select
        (`alone` — sa ligne ne retient qu'un modèle). Un tirage muet (il rend « auto ») ou en échec
        ne dit rien : le réglage a changé, comme avant."""
        from wama.common.utils.auto_model import is_auto, launch_key
        from wama.common.utils.model_keys import split_key

        def same(first, second) -> bool:
            first, second = str(first or ''), str(second or '')
            if not first or not second or is_auto(first) or is_auto(second):
                return False
            # Une clé NUE (l'espace de clés d'un select à `source` — `model_keys.split_key` : pas
            # de source connue en tête, une étiquette « nom:tag » en est une) vaut la clé entière
            # du même identifiant ; deux clés entières ne valent que si elles sont la même. Un
            # modèle servi par deux sources (`auto_model.same_model_keys`, sa quantification
            # comprise) n'est PAS « le même » ici : ce qui l'appelle n'a pas rendu la même sortie.
            (source_a, id_a), (source_b, id_b) = split_key(first), split_key(second)
            return first == second or (not (source_a and source_b) and id_a == id_b)
        try:
            if is_auto(after) and not is_auto(before):
                return same(launch_key(item, self.app, name, relieve=False), before)
            if is_auto(before) and not is_auto(after):
                return alone and same(row.model_key, after)
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                "modèle résolu de « %s » (#%s) illisible", name, getattr(item, 'pk', None))
        return False

    def _current_photos(self, item, known, rows) -> dict:
        """La photo d'AUJOURD'HUI de chaque ligne connue — celle qu'elle prendrait maintenant
        (`snapshot`), plus, pour une ligne qui vaut pour un process détaché d'elle
        (`_held_within`), les réglages que celui-ci surveille : elle les a photographiés quand
        elle faisait son travail, leur changement la périme."""
        current = {spec.key: self.snapshot(spec, item, rows) for spec in known}
        for split, host in self._held(rows).items():
            if host in current:
                current[host] = {**current[host], **process_runs.snapshot(
                    item, self._split_settings(self._by_key[split]))}
        return current

    def step_settings(self, spec: ProcessSpec) -> tuple:
        """Ce que montre la ⚙ de l'étape `spec` — sur la card (`card_rows`) et au nœud du Studio
        (`node_params.step_schema`) : ce qu'elle surveille (`watched_of`), puis ce qu'elle produit
        dans le schéma (`ProcessSpec.writes`), qu'on y relit sans que cela la périme."""
        return tuple(dict.fromkeys(self.watched_of(spec) + tuple(spec.writes)))

    def gear_settings(self, spec: ProcessSpec) -> tuple:
        """La PORTÉE de la ⚙ de l'étape `spec` — ses réglages (`step_settings`) et son interrupteur
        (`ProcessSpec.toggle`) : ce que sa ⚙ MONTRE, sur la card (`data-only`) comme au nœud du
        Studio (`node_params.step_schema`). Tout autre champ qu'une condition d'un réglage montré lit
        y est PORTÉ, caché (`param_schema.carried_names`), jamais montré ni écrit (2026-12-20,
        Fabien : « les modales de réglage des sous-process ne sont censées porter que les réglages
        relatifs au sous-process sélectionné. Celle du rendu comporte tous les réglages » — la
        condition du curseur de qualité nomme l'interrupteur et le modèle de CHAQUE étape, et la
        portée les montrait tous). `step_settings` seul décide qu'une étape A une ⚙ : un
        interrupteur seul est déjà la case de la bande."""
        return tuple(dict.fromkeys(self.step_settings(spec) + ((spec.toggle,) if spec.toggle else ())))

    def _split_settings(self, spec: ProcessSpec) -> tuple:
        """Les réglages qui décident du travail d'un process détaché : ceux qu'il surveille, et
        son interrupteur — que son aval d'origine surveillait quand il faisait ce travail."""
        return tuple(dict.fromkeys(self.watched_of(spec) + ((spec.toggle,) if spec.toggle else ())))

    def _held_within(self, spec: ProcessSpec, rows: dict):
        """La ligne qui VAUT pour le process `spec` détaché d'elle (`ProcessSpec.split_from`) :
        celle de son aval d'origine, rendue avant le détachement — sa photo porte tous les
        réglages que `spec` surveille. None : rien de détaché, `spec` a sa propre ligne, ou la
        ligne de l'aval a été rendue depuis le détachement."""
        if not spec.split_from or spec.key in rows:
            return None
        row = rows.get(spec.split_from)
        photo = (row.settings_snapshot or {}) if row is not None else {}
        # Un réglage que le process détaché surveille, que l'aval d'origine ne surveille pas et que sa
        # photo ne porte pas, est une surveillance AJOUTÉE avec le détachement (le traducteur et
        # l'enrichi de la Consigne de l'imager, 2026-12-21) : il n'a pas changé, il ne retire rien à
        # la ligne — la règle de la péremption (`process_runs._watched_changed`). Un réglage DÉPLACÉ
        # de l'aval vers le process détaché est dans la photo d'avant le détachement ; son
        # interrupteur, lui, est toujours exigé : c'est lui qui rend la ligne inerte une fois l'aval
        # rendu de nouveau.
        origin = set(self.watched_of(self._by_key[spec.split_from])) \
            if spec.split_from in self._by_key else set()
        settings = tuple(name for name in self._split_settings(spec)
                         if name in photo or name in origin or name == spec.toggle)
        if not settings or any(name not in photo for name in settings):
            return None
        return row

    def _held(self, rows: dict) -> dict:
        """`{process détaché: process dont la ligne vaut pour lui}` (`_held_within`)."""
        return {spec.key: spec.split_from for spec in self.specs
                if self._held_within(spec, rows) is not None}

    def _live_rows(self, item) -> dict:
        """Les lignes qui COMPTENT encore (`still_counts`, au modèle que la card demande) — ce
        que lisent la péremption, l'état de la card et la photo d'un aval."""
        rows = self.rows(item)
        model_key = self.requested_model(item)
        return {key: row for key, row in rows.items()
                if self.still_counts(self._by_key[key], item, model_key)}

    def up_to_date(self, item) -> dict:
        """`{clé: ligne}` des process en succès après `refresh` — ceux que rien n'a périmés."""
        self.refresh(item)
        return {key: row for key, row in self.rows(item).items() if row.status == JOB_SUCCESS}

    def upstream_question(self, item, process: str, model_key=None) -> dict:
        """Ce que le ▶ de l'étape `process` doit DEMANDER avant de partir (décision de Fabien du
        2026-11-19 : « un amont COÛTEUX n'est jamais rejoué en silence […] le geste le DEMANDE
        avant, jamais après ») : ses amonts PÉRIMÉS qui ont rendu, dont la sortie est encore là —
        ceux qu'il pourrait reprendre tels quels (`steps_to_run(keep_upstreams=True)`) et qu'il
        rejouerait (`steps_to_run(only=)`) — quand rejouer l'un d'eux durerait au moins le seuil
        (`accounts.limits.UPSTREAM_ASK_SECONDS`, page « Seuils et limites »). Ce qu'il durerait est
        la durée prévue de l'étape, MESURÉE seulement (`process_runs.step_eta_seconds` : sa dernière
        durée sur la card, mise à l'échelle, sinon l'appris) ; jamais mesurée, elle compte comme
        coûteuse — on ne sait pas ce qu'on relance.

        `{}` : rien à demander. Sinon `{process, label, upstreams: [{key, label, duration_s,
        duration_text}], text, keep_label}` — tous les amonts que le lancement rejouerait et
        pourrait reprendre, pas seulement les coûteux : la réponse vaut pour tous
        (`keep_upstreams`). `text` et `keep_label` sont LA formulation, pour la page comme pour
        l'assistant. Un amont jamais joué, en échec ou à la sortie perdue n'y est pas : il se
        joue toujours."""
        try:
            replayed = self.steps_to_run(item, model_key, only=process)
            kept = {spec.key for spec in self.steps_to_run(item, model_key, only=process,
                                                           keep_upstreams=True)}
        except (KeyError, ValueError):
            return {}
        again = [spec for spec in replayed if spec.key != process and spec.key not in kept]
        if not again:
            return {}
        from wama.accounts import limits
        floor = max(0, limits.general_rule(limits.UPSTREAM_ASK_SECONDS))
        rows = self.rows(item)
        durations = {}
        for spec in again:
            row = rows.get(spec.key)
            seconds = process_runs.step_eta_seconds(spec, item, row, measured_only=True)
            # Une étape sans durée prévue qui a rendu en moins d'une seconde est MESURÉE (0 s).
            durations[spec.key] = (seconds if seconds is not None
                                   else getattr(row, 'duration_s', None))
        if not any(seconds is None or seconds >= floor for seconds in durations.values()):
            return {}
        upstreams = [{'key': spec.key, 'label': spec.label or spec.key,
                      'duration_s': durations[spec.key],
                      'duration_text': (format_elapsed(durations[spec.key])
                                        if durations[spec.key] is not None else '')}
                     for spec in again]
        named = ', '.join(f"« {one['label']} »"
                          + (' (durée jamais mesurée)' if one['duration_s'] is None
                             else f" (environ {one['duration_text']})"
                             if one['duration_text'] else '') for one in upstreams)
        label = self.spec(process).label or process
        several = len(upstreams) > 1
        return {
            'process': process, 'label': label, 'upstreams': upstreams,
            'text': (f"« {label} » dépend de {named}, qui "
                     + ("ne sont plus à jour : les lancer les rejoue d'abord."
                        if several else "n'est plus à jour : la lancer la rejoue d'abord.")),
            'keep_label': ("Ne pas les rejouer : reprendre ce qu'elles ont déjà rendu" if several
                           else "Ne pas la rejouer : reprendre ce qu'elle a déjà rendu"),
        }

    def resumes_from(self, item, key: str, model_key=None) -> bool:
        """Ce lancement REPREND-il le résultat du process `key` sans le rejouer ? Vrai quand le
        process a lieu pour cet élément et que `steps_to_run` ne le retient pas. C'est la
        question qu'une app pose avant un tirage « auto » : un rendu relancé seul doit employer
        le modèle qui a produit ce qu'il reprend."""
        if key not in {spec.key for spec in self.applicable(item, model_key)}:
            return False
        return key not in {spec.key for spec in self.steps_to_run(item, model_key)}

    def played_by_variations(self, item) -> set:
        """Les process que les VARIATIONS de `item` jouent à sa place (`batch_plan.variation_steps`) —
        vide pour une card dont chaque réglage n'a qu'une valeur. Ne lève jamais."""
        try:
            from wama.common.services.batch_plan import variation_steps
            return variation_steps(self, item)
        except Exception:
            import logging
            logging.getLogger(__name__).exception("étapes des variations de #%s",
                                                  getattr(item, 'pk', None))
            return set()

    def lot_steps(self, item) -> dict:
        """Les étapes que le LOT des variations de `item` joue à sa place (`played_by_variations`), telles
        que la bande de la SOURCE les montre (décisions de Fabien du 2026-12-23 et du 2026-12-29 : « la
        card source porte le pipeline entier, y compris les sous-process traités par les lots »).

        `{clé: {active, done, status, cards, lot, url, confirm, title, text}}` : les cards ACTIVES où l'étape a
        lieu, celles où elle est à jour, leur état commun (`process_runs.batch_step_status`) ; `cards`, toutes les
        variations, désactivées et copiées (⧉) comprises ; le ▶ de l'étape sur ELLES, quel que soit leur lot
        (`common:api_process_on_batch`, `?of=` cette card ; '' tant qu'aucune n'est née) et sa question ;
        `text`, le même pour toutes : « sur le lot, 2 cards sur 3 », celles où TOUT ce que le lot joue
        est à jour. {} pour une card qui ne tient rien en plusieurs valeurs. La page recompte par la même règle
        (`queue-actions.js`, `lotStepsSaid`)."""
        aside = self.played_by_variations(item)
        if not aside:
            return {}
        from wama.common.services.batch_plan import variations_of
        from wama.common.services.card_activity import active_only
        born = variations_of(item, active=False, light=True)
        cards = item._lot_cards = active_only(born)             # relues par `lot_step_plan`, au même rendu
        bands = [{row['key']: row for row in band} for band in self._bands_of(item, cards)]
        steps = {spec.key: [band[spec.key] for band in bands
                            if (band.get(spec.key) or {}).get('state') == 'active']
                 for spec in self.ordered() if spec.key in aside}
        whole = sum(1 for band in bands if all(
            band[key]['status'] == JOB_SUCCESS for key in steps
            if (band.get(key) or {}).get('state') == 'active'))
        text = 'sur le lot'
        if cards:
            text += f", {whole} card{'s' if whole > 1 else ''} sur {len(cards)}"
        elif born:
            text += ', aucune card active'
        lot, url_of = self._lot_urls(item, born)
        out = {}
        for key, here in steps.items():
            statuses = [row['status'] for row in here]
            done = statuses.count(JOB_SUCCESS)
            out[key] = {
                'active': len(here), 'done': done,
                'status': process_runs.batch_step_status(statuses) if here else JOB_PENDING,
                'cards': [card.pk for card in born], 'lot': lot, 'url': url_of(key), 'text': text,
                'confirm': (f"Lancer « {self.spec(key).label or key} » sur "
                            + (f'les {len(here)} cards' if len(here) > 1 else 'la seule card')
                            + " du lot où l'étape a lieu ?"),
                'title': (f"à jour sur {done} card{'s' if done > 1 else ''} du lot sur {len(here)}" if here
                          else 'jouée par les cards du lot, une fois la card lancée' if not born
                          else "n'a lieu sur aucune card active du lot")}
        return out

    def _bands_of(self, source, cards) -> list:
        """La bande de chacune de ces cards dérivées : celle que la page a déjà posée
        (`decorate_cards`, par `source.derived_elements`), sinon lue ici, en une fois."""
        shown = {card.pk: getattr(card, 'processes', None)
                 for card in getattr(source, 'derived_elements', None) or ()}
        missing = [card for card in cards if shown.get(card.pk) is None]
        if missing:
            preload(missing)
            try:
                for card in missing:
                    shown[card.pk] = card_view(card, preloaded=True)[0]
            finally:
                for card in missing:
                    release(card)
        return [shown[card.pk] for card in cards]

    @staticmethod
    def _lot_urls(source, cards):
        """Le premier lot de ces variations, et `clé d'étape -> URL` de son ▶ sur TOUTES les variations de
        `source` (⧉ en fait un second lot, une card se range ailleurs) ; `(None, '')` sans lot."""
        from django.urls import NoReverseMatch, reverse
        from wama.common.utils.batch_common import batch_of
        from wama.common.utils.detail_registry import DetailRegistry
        lot = batch_of(cards[0]) if cards else None
        if lot is None:
            return None, lambda key: ''
        surface = DetailRegistry.surface_or_label(type(cards[0]))

        def url_of(key):
            try:
                return reverse('common:api_process_on_batch', args=[surface, lot.pk, key]) + f'?of={source.pk}'
            except NoReverseMatch:
                return ''
        return lot.pk, url_of

    def elsewhere(self, spec: ProcessSpec, item, summary: dict, model_key=None) -> str:
        """Où se joue une étape que cette card-ci ne joue PAS, quand elle est une VARIATION :
        `upstream` — la source l'a jouée et lui en a prêté la sortie (`lend_outputs`, `lent_by`) ;
        `downstream` — la source la jouera sur la meilleure version (`from_fusion`). '' sinon. La bande
        les replie, en lecture seule (Fabien, 2026-12-29 : « sur chaque card, il faut indiquer les
        sous-process amont et aval »)."""
        from wama.common.utils.derived_cards import VARIATION, role_kind
        if role_kind(getattr(item, 'derived_role', '') or '') != VARIATION:
            return ''
        if summary.get('lent_by'):
            return 'upstream'
        if (spec.key in self.from_fusion() and self.applies(spec, item, model_key)
                and self.model_serves(spec, model_key) and self.switched_on(spec, item, model_key)):
            return 'downstream'
        return ''

    def steps_to_run(self, item, model_key=None, only: str | None = None, again: bool = False,
                     resuming: bool = False, keep_upstreams: bool = False) -> list:
        """Les process qu'un lancement joue, dans l'ordre : ceux qui ne sont pas à jour, et tout
        leur aval. Tous à jour → tous (l'utilisateur redemande un résultat) ; `again` : tous, à jour ou
        non (le passage d'une répétition).

        `resuming` : le lancement REPREND (re-livré après une attente de ressources, ou passé sur
        une autre file) — il poursuit SON plan. Tous à jour veut alors dire « plus rien à jouer »,
        jamais « tout refaire » : un process qui attendait et qui ne compte plus (son réglage décoché
        pendant l'attente) faisait retranscrire l'audio entier, trois fois de suite (lot #3871,
        2026-12-10).

        `only` (P5, ▶ par process) : CE process, qu'il soit à jour ou non, précédé des seuls
        amonts qui ne le sont plus (de proche en proche) — jamais son aval, qui se périmera de
        lui-même à la relecture (sa sortie d'amont aura changé). Un process inconnu ou sans objet
        pour cet élément est refusé en le disant.

        `keep_upstreams` (avec `only`, 2026-12-24) : le lancement part d'une SÉLECTION de cards que
        ses amonts ont rendues (`process_views.start_on_selection`) — un amont PÉRIMÉ qui a rendu,
        et dont la sortie est encore là, est REPRIS tel quel. Vécu sur la card #1632 (2026-11-19) :
        deux pistes choisies, clic droit, « Refusion » — la séparation, périmée par un réglage de
        lot, a été rejouée avec un autre modèle (7 min 36), a rendu d'autres pistes que celles
        choisies, et la refusion a échoué sur une piste qui n'existait plus. Choisir des cards,
        c'est désigner CE qui existe (Fabien : « ce n'est pas pour relancer la séparation »). Un
        amont jamais joué, en échec ou à la sortie perdue se joue toujours.

        ⚠ « Tous à jour » se lit sur les ÉTATS, avant de regarder les fichiers : le lanceur a
        déjà retiré l'ancienne sortie de la card quand la tâche pose cette question (`reset` de
        `begin_processing`) — la lire d'abord ferait d'une relance complète une reprise du
        dernier process. Une sortie disparue ne compte que pour ce qu'on s'apprête à REPRENDRE.

        Une card qui tient des réglages en PLUSIEURS valeurs (la source d'un plan d'essais,
        `WAMA_QUALITE §10.12.1` point 5) ne joue pas les process qui varient : ses VARIATIONS les
        jouent (`batch_plan.variation_steps`) — c'est une règle du pipeline, que tout lanceur hérite.
        """
        steps = self.applicable(item, model_key)
        aside = self.played_by_variations(item)
        if aside:
            if only is not None and only in aside:
                raise ValueError(f"process « {only} » : joué par les variations de la card")
            steps = [spec for spec in steps if spec.key not in aside]
        fresh = self.up_to_date(item)
        # Un process DÉTACHÉ dont la ligne d'origine vaut encore (`_held_within`, et elle est à
        # jour : ses réglages n'ont pas changé) est REPRIS comme un process à jour — sans ligne.
        held = {key for key, host in self._held(self._live_rows(item)).items() if host in fresh}
        # …sauf pour une étape à rejouer qui LIT sa sortie : la ligne d'origine l'a faite en elle-même,
        # sans la garder. Vécu le 2026-12-30 (cards débruitées d'avant le détachement du nivellement) :
        # le nivellement « repris » n'avait aucun fichier, le débruitage échouait, et la transcription
        # écoutait l'original sous une card dite prétraitée.
        unkept = {key for key in held if self.spec(key).outputs
                  and not any(getattr(item, field, None) for field in self.spec(key).outputs)}
        if only is not None:
            by_key = {spec.key: spec for spec in steps}
            if only not in by_key:
                raise ValueError(f"process « {only} » : inconnu, ou sans objet pour cet élément")
            needed, pending = {only}, list(self.read_upstreams(by_key[only], item))
            rendered = ({key: row for key, row in self.rows(item).items()
                         if row.status in process_runs.RENDERED_STATES
                         and not process_runs.output_lost(row)} if keep_upstreams else {})
            while pending:
                key = pending.pop()
                if key in needed or key not in by_key:
                    continue
                if ((key in fresh and not process_runs.output_lost(fresh[key]))
                        or key in held - unkept):
                    continue                      # un amont encore valable est REPRIS
                if key in rendered:
                    continue                      # périmé, mais c'est LUI que la sélection désigne
                needed.add(key)
                pending.extend(self.read_upstreams(by_key[key], item))
            return [spec for spec in steps if spec.key in needed]
        if again or all(spec.key in fresh or spec.key in held for spec in steps):
            return [] if resuming and not again else steps
        todo = {spec.key for spec in steps if spec.key not in held
                and (spec.key not in fresh or process_runs.output_lost(fresh[spec.key]))}
        grown = True
        while grown:
            grown = False
            for spec in steps:
                reads = set(self.read_upstreams(spec, item))
                if spec.key not in todo and reads & todo:
                    todo.add(spec.key)
                    grown = True
                if spec.key in todo and (reads & unkept) - todo:
                    todo |= reads & unkept
                    grown = True
        return [spec for spec in steps if spec.key in todo]

    def reset_outputs(self, item, keys) -> list:
        """Remise à zéro AVANT un lancement borné : les sorties des seuls process `keys` sont
        remplacées (`safe_delete_file`, la règle d'une relance), les autres restent — relancer la
        partition seule ne doit pas emporter l'audio. Rend les champs vidés ; l'appelant SAUVE."""
        from wama.common.utils.queue_duplication import safe_delete_file
        cleared = []
        for key in keys:
            for field in self.spec(key).outputs:
                safe_delete_file(item, field)
                setattr(item, field, None)
                cleared.append(field)
        return cleared

    def lend_outputs(self, source, target, keys) -> list:
        """La card `target` REPREND ce que `source` a rendu pour les process `keys` — une variation
        reçoit les amonts communs que sa source a joués (`WAMA_QUALITE §10.12.1` point 5) : leurs
        lignes, recopiées à son adresse (photo, sortie, empreinte, notées reçues de la source,
        `output_summary['lent_by']`), et leurs champs de sortie, qui POINTENT les fichiers de la
        source — aucun fichier recopié, un fichier partagé survit jusqu'à sa dernière card
        (`safe_delete_file`). Sa photo étant la même, le process est à jour pour elle et ne se rejoue
        pas. Rend les process prêtés ; l'appelant n'a rien à sauver."""
        from wama.common.models import ProcessRun
        rows, lent, fields = self.rows(source), [], {}
        target_address = process_runs.address(target)
        for key in keys:
            row = rows.get(key)
            if row is None or row.status != JOB_SUCCESS:
                continue
            data = {f.name: getattr(row, f.name) for f in ProcessRun._meta.concrete_fields
                    if not f.primary_key and f.name not in target_address
                    and f.name not in ('node_id', 'instance_key', 'updated_at')}
            data['output_summary'] = {**(row.output_summary or {}), 'lent_by': source.pk}
            ProcessRun.objects.update_or_create(**target_address, node_id=row.node_id,
                                                instance_key=row.instance_key, defaults=data)
            for name in self.spec(key).outputs:
                fields[name] = getattr(source, name, None)
            lent.append(key)
        if fields:
            type(target).objects.filter(pk=target.pk).update(**fields)
            for name, value in fields.items():
                setattr(target, name, value)
        return lent

    def made_again(self, item, since) -> bool:
        """Le RÉSULTAT de la card a-t-il été refait depuis `since` ? Ce sont ses étapes REQUISES encore en jeu qui le
        rendent (sans aucune, toutes ses étapes en jeu) : l'une a rendu depuis, et aucune ne reste périmée d'avant. Un
        résumé pas encore refait n'y change rien, ni une étape que le changement ne touchait pas. Lu en base : la fin
        d'un passage vient d'écrire, et la mesure la demande AVANT que la révision de ce passage existe."""
        from wama.common.services.process_runs import RENDERED_STATES
        live = self._live_rows(type(item)._base_manager.get(pk=item.pk))
        rows = [row for key, row in live.items() if self.spec(key).degree == REQUIRED] or list(live.values())
        later = [row for row in rows if row.finished_at is not None and row.finished_at > since]
        return (any(row.status in RENDERED_STATES for row in later)
                and not any(row.status == JOB_STALE and row not in later for row in rows))

    def release_intermediates(self, item, *, source: bool = True) -> list:
        """La card a changé de FICHIER (`services/card_inputs`, décision de Fabien du 2026-12-31) : ce que ses étapes
        périmées avaient TIRÉ de l'ancien — audio préparé, détections, partition extraite, pistes séparées — la quitte.
        Son RÉSULTAT reste lisible, périmé : les sorties de l'étape qui rend ce que l'app nomme son résultat
        (`revisions._named_result_fields`) et de celles qui le suivent. LIBÉRÉS, jamais effacés, comme
        `release_absent` : une version, un double ou une variation qui les tient les garde. `source` : c'est le fichier
        de TRAVAIL qui a changé — une étape coupée depuis lisait l'ancien, elle aussi ; pour toute autre entrée (des
        paroles, un contexte), seules les étapes qui la lisent sont touchées. Rend les champs vidés."""
        from wama.common.services.revisions import _named_result_fields
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.common.utils.queue_duplication import release_card_file
        rows = self._live_rows(item) if source else self.rows(item)
        named = set(_named_result_fields(DetailRegistry.surface_or_label(type(item)), item))
        if not named or not any(row.status == JOB_STALE for row in rows.values()):
            return []
        giving = {spec.key for spec in self.specs if set(spec.outputs) & named}
        produced, cleared = set(self.produced_fields(item)), []
        for spec in self.specs:
            row = rows.get(spec.key)
            if spec.key in giving or giving & self.upstream_of(spec) or (row is not None and row.status != JOB_STALE):
                continue
            for field in spec.outputs:
                if field in produced and field not in cleared:
                    release_card_file(item, field)
                    setattr(item, field, None)
                    cleared.append(field)
        if cleared:
            item.save(update_fields=cleared)
        return cleared

    def release_absent(self, item, model_key=None) -> list:
        """Relance COMPLÈTE de la card (son ▶, pas celui d'un process) : un process qui ne compte
        plus pour l'élément (`still_counts` — désactivé, ou que l'élément ne demande plus) perd sa
        ligne et sa sortie. La sortie est LIBÉRÉE (`release_card_file` : elle reste sur le disque,
        l'utilisateur est prévenu, c'est lui qui la supprime), jamais effacée : une partition
        corrigée à la main ne disparaît pas sans retour. Rend les champs vidés.

        Décision de Fabien (2026-10-22) : *« on devrait retirer l'audio pré-traité si on désactive
        le pré-traitement dans les réglages et que l'on relance la tâche complète »* — et seulement
        alors : un ▶ borné (« le prétraitement seul ») garde tout, l'audio produit sert ensuite aux
        étapes qu'on relance. Jusque-là le fichier restait sur la card, montré par l'aperçu alors
        que la page de correction ne le proposait plus.

        `model_key` : le modèle du LANCEMENT (le squelette passe celui qu'il a retenu, que
        `steps_to_run` lit aussi) ; None : celui que la card demande (`requested_model`). Sous
        « auto », la card ne demande aucun modèle : une étape que le modèle tiré IMPOSE (la
        partition réduite d'un cover YuE2) ne comptait plus et perdait sa sortie (card #3199,
        2026-12-20)."""
        from wama.common.utils.queue_duplication import release_card_file
        rows = self.rows(item)
        model_key = model_key or self.requested_model(item)
        gone = [spec for spec in self.specs
                if spec.key in rows and not self.still_counts(spec, item, model_key)]
        cleared = []
        for spec in gone:
            for field in spec.outputs:
                if getattr(getattr(item, field, None), 'name', ''):
                    release_card_file(item, field)
                    setattr(item, field, None)
                    cleared.append(field)
        if cleared:
            item.save(update_fields=cleared)
        if gone:
            process_runs.lines(item).filter(instance_key='',
                                            node_id__in=[s.key for s in gone]).delete()
        return cleared

    def card_state(self, item) -> str:
        """État de la card DÉDUIT des lignes qui comptent encore (`still_counts`, règle 4.4) — lu,
        jamais écrit dans l'élément."""
        self.refresh(item)
        rows = self._live_rows(item)
        model_key = self.requested_model(item)
        return process_runs.aggregate(
            (rows[spec.key].status, self.degree_of(spec, model_key))
            for spec in self.specs if spec.key in rows)

    # ── Ce que la CARD affiche (P5) ─────────────────────────────────────────────────────────
    def shown_state(self, item, rows: dict | None = None) -> str:
        """L'état que la card MONTRE — l'adaptateur unique de `§10.6` 5.1 (le bouton de cycle,
        le point d'état et la bordure le lisent, jamais `item.status` en dur).

        L'élément reste la vérité de ce qui est EN VOL : `RUNNING` / `AWAITING_RESOURCES` sont
        posés par le lanceur avant qu'aucune ligne n'existe. Hors de ces deux états, les lignes
        disent plus que lui (un rendu périmé sous un élément « réussi ») : on montre l'état
        déduit dès qu'un process a tourné. Sans ligne, l'élément seul."""
        status = getattr(item, 'status', None)
        if status in (JOB_RUNNING, JOB_AWAITING_RESOURCES):
            return status
        if rows is None:
            self.refresh(item)
            rows = self._live_rows(item)
        if not rows:
            return status or JOB_PENDING
        model_key = self.requested_model(item)
        return process_runs.aggregate(
            (rows[spec.key].status, self.degree_of(spec, model_key))
            for spec in self.specs if spec.key in rows)

    def card_rows(self, item, model_key=None) -> list:
        """Une ligne d'affichage par process de la card, dans l'ordre du graphe : ceux qui ont
        tourné, plus ceux qui ont lieu pour le modèle donné (`model_key` : le réglage quand il
        est désigné ; sous « auto », None — on ne devine pas le tirage : ce qui a tourné, et ce
        qui ne dépend d'aucun modèle).
        `{key, label, degree, status, duration_s, model_key, output_label, error, lost}`, plus
        la colonne de chacun dans le graphe (`_columns`) — d'où les branches de la bande."""
        from wama.common.utils import card_chips
        catalog_name = getattr(card_chips, 'catalog_name', None) or (lambda key: '')
        self.refresh(item)
        rows = self.rows(item)
        held = self._held(self._live_rows(item))
        thresholds = item_thresholds(self.app, item)
        reasons = self.stale_reasons(item, rows)
        on_lot = self.lot_steps(item)
        several = set()
        if on_lot:
            from wama.common.utils.derived_cards import several_settings
            several = set(several_settings(item))
        out = []
        for spec in self.ordered():
            row = rows.get(spec.key)
            imposed_by = self.imposed_by(spec, item, model_key)
            # TOUTES les étapes, toujours (2026-11-07, décision de Fabien : « toujours afficher
            # toutes les étapes de sous-process sur la card […] trouver un moyen d'indiquer les
            # sous-process actifs de ceux qui ne le sont pas » ; « grisée » — la règle de
            # l'appariement, « ne jamais cacher, désactiver + expliquer »). Chacune porte son
            # ÉTAT : `active` (elle a lieu, ou peut avoir lieu sous un modèle à tirer), `off`
            # (l'utilisateur l'a coupée — sa case) ou `na` (sans objet ici, avec sa raison).
            # Avant, une étape sans objet disparaissait — et sous « auto », toute étape qui
            # dépendait de l'élément aussi : la partition complète activée n'apparaissait pas.
            state, reason = self.step_state(spec, item, model_key)
            summary = (row.output_summary or {}) if row is not None else {}
            host = rows.get(held.get(spec.key, ''))
            # Une étape INUTILE n'apparaît pas (2026-11-08, Fabien précise sa décision du 07/11 :
            # « une étape inutile n'a pas lieu d'apparaître et il faut gérer ça dynamiquement en
            # fonction des entrées/modèles ») : sans objet À CAUSE DE L'ÉLÉMENT ou du MODÈLE
            # DÉSIGNÉ — le filtrage entrée/modèle —, et sans rien avoir produit. Restent montrées
            # celle que l'utilisateur a coupée (il la recoche), celle qui dépend du tirage, celle
            # qu'aucun modèle installé ne sert (on peut installer) et celle que prive une case
            # coupée en amont. Repliées en fin de bande (« + n sans objet »), jamais perdues.
            hidden = (state == 'na' and self.CAUSE_OF.get(reason) in self.HIDDEN_CAUSES
                      and row is None and host is None)
            if row is None and host is not None:
                # Un process DÉTACHÉ, fait dans la ligne d'origine (`_held_within`) : son état est
                # celui de cette ligne, et la bande le dit.
                summary = {'label': f"fait dans « {self._by_key[host.node_id].label or host.node_id} »"}
            elsewhere = self.elsewhere(spec, item, summary, model_key)
            out.append({
                'key': spec.key,
                'label': spec.label or spec.key,
                'degree': spec.degree,
                'status': (row.status if row is not None
                           else host.status if host is not None else JOB_PENDING),
                'duration_s': row.duration_s if row is not None else None,
                # Sa durée telle que la bande l'écrit (2026-11-19, la brique commune des durées :
                # « 2 min 39 s ») — UNE écriture, pour le gabarit et pour le JS qui le rafraîchit.
                'duration_text': format_elapsed(row.duration_s) if row is not None else '',
                'model_key': row.model_key if row is not None else '',
                # Le modèle EMPLOYÉ, par son nom (2026-11-17, Fabien : « je devrais connaître le
                # modèle utilisé par chaque sous-process ») — la bande l'écrit à côté de l'étape.
                'model_name': (catalog_name(row.model_key) or row.model_key)
                              if row is not None and row.model_key else '',
                'output_label': summary.get('label') or '',
                'error': (row.error_message or '') if row is not None else '',
                # Périmée : pourquoi (`stale_reasons`) — `{}` sinon.
                'why': reasons.get(spec.key, {}),
                # Les réglages que CE process surveille : ce que son ⚙ montre (P5, 5.1).
                'watched': list(self.watched_of(spec)),
                # Ce que sa ⚙ montre : ce qu'il surveille, puis ce qu'il écrit (`step_settings`).
                'settings': list(self.step_settings(spec)),
                # La portée de cette ⚙ : ses réglages et son interrupteur (`gear_settings`).
                'gear': list(self.gear_settings(spec)),
                # L'interrupteur d'un `optional` (case à cocher de la bande) et son état.
                'toggle': spec.toggle,
                'enabled': self.switched_on(spec, item, model_key),
                # Imposé par le modèle de la card (`required_by`) ou par une autre étape activée
                # (`required_by_steps`, 2026-11-18) : la case est cochée, verrouillée, et
                # `imposed_by` dit pourquoi.
                'imposed': bool(imposed_by),
                'imposed_by': imposed_by,
                # Ce que la bande en DIT (2026-11-07) : `active` / `off` / `na`, et pourquoi.
                'state': state,
                'reason': 'jouée par la card source, après le lot' if elsewhere == 'downstream' else reason,
                'hidden': hidden,
                # Repliée hors de la chaîne : `idle` (sans objet), ou jouée par la card source, en
                # amont ou en aval de cette variation (`elsewhere`) ; '' dans la chaîne.
                'fold': elsewhere or ('idle' if hidden else ''),
                # Jouée par les cards du lot, à la place de cette source (`lot_steps`) ; None sinon.
                'on_lot': on_lot.get(spec.key),
                # Sans objet À CAUSE DE L'ÉLÉMENT, sur une card DÉRIVÉE (2026-11-17 : sa nature est
                # fixée) : ses réglages n'en ont aucun ici — sa ⚙ ne se montre pas, ni eux dans
                # celle de la card (`inapplicable_settings`).
                'excluded': (state == 'na' and self.CAUSE_OF.get(reason) == 'element'
                             and bool(getattr(item, 'derived_role', ''))),
                # Les mesures sans référence de sa sortie (`ProcessSpec.checks`, 2026-10-22).
                'checks': list(summary.get('checks') or []) if row is not None else [],
                # Ce qu'une étape de DÉTECTION a trouvé, par libellé (2026-11-19) : la bande
                # l'écrit à côté d'elle — les classes d'un modèle comme les concepts d'un prompt.
                # Au SEUIL de floutage que la card déclare (2026-11-25) : ce qui sera flouté.
                'found': (process_runs.found_rows(summary, thresholds)
                          if row is not None and row.status == JOB_SUCCESS else []),
                # Rendu, mais son fichier n'est plus sur le disque (`process_runs.output_lost`,
                # 2026-10-27) : la bande le dit — il ne périme rien, son ▶ le refait.
                'lost': row is not None and row.status == JOB_SUCCESS
                        and process_runs.output_lost(row),
            })
        for r in out:
            if r['on_lot']:
                self._told_by_the_lot(r, several)
        # Les colonnes se calculent sur les étapes MONTRÉES (une colonne sans étape montrée ne se
        # dessine pas) ; les repliées sont hors colonne : l'amont avant la chaîne, le reste après.
        def folded(kind):
            return [{**r, 'column': None, 'after': [], 'branch_end': False}
                    for r in out if r['fold'] == kind]
        shown = self._framed(self._columns(item, [r for r in out if not r['fold']]))
        return folded('upstream') + shown + folded('downstream') + folded('idle')

    @staticmethod
    def _told_by_the_lot(row: dict, several) -> None:
        """La ligne d'une étape que le LOT joue dit l'état du lot, pas le rendu que la source en garde
        d'un lancement d'avant (un seul modèle) : ni sa durée, ni son modèle, ni son échec."""
        lot = row['on_lot']
        row.update(status=lot['status'], duration_s=None, duration_text='', model_key='', model_name='',
                   output_label='', error='', why={}, checks=[], found=[], lost=False)
        if lot['active']:
            row.update(state='active', reason='', hidden=False, fold='')
        if row['toggle'] in several:
            # « avec ET sans » : la case n'a pas une valeur à écrire, l'essai porte les deux.
            row.update(enabled=True, imposed=True, imposed_by='essayée avec et sans par les cards du lot')

    @staticmethod
    def _framed(shown: list) -> list:
        """Pose le CADRE des étapes du lot dans la chaîne : `lot_opens` / `lot_closes` valent `columns`
        sur la première et la dernière ligne d'une suite de colonnes que le lot joue en entier ; dans
        une colonne partagée avec une branche de la source, ses étapes se rangent côte à côte et le
        cadre les entoure elles seules (`rows`)."""
        columns = {}
        for row in shown:
            row.update(lot_opens='', lot_closes='')
            columns.setdefault(row['column'], []).append(row)
        out, run = [], None
        for column in sorted(columns):
            rows = sorted(columns[column], key=lambda r: not r['on_lot'])
            mine = [r for r in rows if r['on_lot']]
            if mine and len(mine) == len(rows):
                if run is None:
                    rows[0]['lot_opens'] = 'columns'
                run = rows[0]
            else:
                if run is not None:
                    run['lot_closes'] = 'columns'
                run = None
                if mine:
                    mine[0]['lot_opens'], mine[-1]['lot_closes'] = 'rows', 'rows'
            out.extend(rows)
        if run is not None:
            run['lot_closes'] = 'columns'
        return out

    #: Ce que la bande dit d'une étape qui n'a pas lieu — une raison par cause, dans l'ordre où
    #: on les cherche. Formulées pour l'utilisateur ; aucune app n'en écrit.
    REASONS = {
        'unavailable': "Aucun modèle installé pour cette étape",
        'starved': "Son entrée n'est plus produite : une étape en amont est désactivée",
        # La MÊME phrase que les réglages grisés (`wama-params.js`, `UNSERVED_NOTE`).
        'model': "Le modèle choisi ne fait pas cette étape",
        'draw': "Dépend du modèle tiré au lancement",
        'element': "Sans objet pour cette card",
    }
    #: La cause d'une raison (sa clé dans `REASONS`) — lue par la bande, qui replie ce qui est
    #: sans objet par le filtrage entrée/modèle (`HIDDEN_CAUSES`).
    CAUSE_OF = {text: cause for cause, text in REASONS.items()}
    #: Les causes d'une étape INUTILE pour cette card, que la bande replie (2026-11-08) : l'élément
    #: (ses entrées) et le modèle DÉSIGNÉ — jugés avant sa case (`step_state`). Sous « auto », le
    #: modèle n'est jamais une cause : on ne devine pas le tirage.
    HIDDEN_CAUSES = ('element', 'model')

    def step_state(self, spec: ProcessSpec, item, model_key=None) -> tuple:
        """`(état, raison)` d'une étape : `off` si l'utilisateur l'a coupée (son interrupteur),
        `na` si elle n'a pas lieu pour une autre cause — dite par `REASONS` —, sinon `active`.
        Sous « auto », ce qui dépend du tirage (`needs`) reste `active` quand l'élément le permet :
        on ne devine pas le tirage, dans un sens comme dans l'autre — la raison le dit. Lu par la
        bande (`card_rows`) ET par le refus du ▶ d'une étape (`process_views.start_one_process`) :
        une décision, une formulation.

        ORDRE (2026-11-08, « une étape inutile n'a pas lieu d'apparaître ») : le filtrage
        entrée/modèle D'ABORD — une étape que le modèle désigné ne fait pas, ou que l'élément exclut
        (une card sans audio repris n'a pas de lecture du cover, quel que soit le modèle tiré), est
        sans objet, que sa case soit cochée ou non : la bande la replie. Puis le choix de
        l'utilisateur (sa case), ce qui manque ici, l'amont coupé, et le tirage. `applies` juge
        l'élément, une capacité du modèle est un `needs` : mesuré le jour même, les trois `applies`
        qui lisent le modèle répondent oui sous « auto » (locuteurs, lecture du texte, partition
        composée) — rien n'est replié à tort avant le tirage."""
        if spec.needs and model_key and not self.model_serves(spec, model_key):
            return 'na', self.REASONS['model']
        if not self.applies(spec, item, model_key) or not self.fuses_here(spec, item):
            # `fuses_here` (2026-12-21) : la fusion hors d'une source de plan d'essais, et ce qui la
            # suit sur une variation, sont sans objet pour la card.
            return 'na', self.REASONS['element']
        if spec.toggle and not self.switched_on(spec, item, model_key):
            return 'off', ''
        if not self.can_run(spec):
            return 'na', self.REASONS['unavailable']
        if self.starved(spec, item, model_key):
            return 'na', self.REASONS['starved']
        if not model_key and spec.needs:
            return 'active', self.REASONS['draw']
        return 'active', ''

    def _columns(self, item, out: list) -> list:
        """Range les lignes de la bande en COLONNES, comme le studio dispose le graphe (une colonne
        par profondeur, `node_depths`) : les process d'une même profondeur s'empilent, et une
        BRANCHE (deux process qui lisent le même amont, ou deux racines) se voit à côté de sa
        sœur au lieu de s'aligner à la suite de la chaîne (2026-10-26, demande de Fabien : « la
        dérivation comme c'est natif dans le studio »). Aucune déclaration de plus : le graphe
        est celui des `depends_on` que l'élément LIT (`read_upstreams`).

        Chaque ligne gagne `column` (rang parmi les colonnes montrées, sans trou), `after` (les
        libellés des amonts MONTRÉS les plus proches, à travers ceux qui ne le sont pas) et
        `branch_end` (ne nourrit aucun process montré alors qu'une colonne suit : une sortie de
        côté). Ordre rendu : par colonne, puis dans l'ordre du graphe — un ordre topologique, la
        profondeur croissant strictement le long d'un lien."""
        from wama.common.manifests.builtin.pipeline import node_depths
        upstreams = {spec.key: self.read_upstreams(spec, item) for spec in self.specs}
        depth = node_depths(list(upstreams), [{'from': up, 'to': key}
                                              for key, ups in upstreams.items() for up in ups])
        shown = {row['key']: row['label'] for row in out}
        rank = {d: i for i, d in enumerate(sorted({depth[key] for key in shown}))}

        def nearest(key, seen=frozenset()):
            found = []
            for up in upstreams.get(key, ()):
                if up not in seen:
                    found += [up] if up in shown else nearest(up, seen | {up})
            return found

        fed = set()
        for row in out:
            ups = list(dict.fromkeys(nearest(row['key'])))
            fed.update(ups)
            row['column'] = rank[depth[row['key']]]
            row['after'] = [shown[up] for up in ups]
        last = max((row['column'] for row in out), default=0)
        for row in out:
            row['branch_end'] = row['key'] not in fed and row['column'] < last
        order = {row['key']: index for index, row in enumerate(out)}
        return sorted(out, key=lambda row: (row['column'], order[row['key']]))


#: Pipelines déclarés, par app — inscrits depuis le `function_specs.py` de chaque app. Lu par
#: la garde générique (`tests_process_pipeline.EveryAppPipelineTest`) : ce qu'une app déclare
#: ici est tenu pour toutes, sans un test par app.
APP_PIPELINES: dict = {}


def register_app_pipeline(app: str, specs, *, label: str, description: str = '',
                          source_ref: str = '', model_of=None) -> AppPipeline:
    """Déclare le pipeline d'une app et l'inscrit comme source de manifeste `pipeline` sous la
    clé de l'app (idempotent : une seconde déclaration remplace la première).

    `model_of` : `callable(élément) -> clé de modèle` — « le modèle que la card demande », dit
    UNE fois (`AppPipeline.requested_model`). Chaque app le redisait à la bande des process, à
    la vue de progression et au ▶ d'un process (2026-10-04)."""
    from wama.common.manifests.builtin.pipeline import register_pipeline_source
    pipeline = AppPipeline(app, specs, label=label, description=description,
                           source_ref=source_ref, model_of=model_of)
    APP_PIPELINES[app] = pipeline
    register_pipeline_source(app, pipeline.manifest)
    return pipeline


_declarations_loaded = False


def _load_declarations() -> None:
    """Importe les modules déclarants des apps installées (`function_specs` / `functions`) —
    c'est LEUR import qui inscrit un pipeline. Une fois par processus.

    ⚠ Défaut vécu le 2026-10-03, 500 sur la page du composer EN SERVICE : dans un processus web
    qui n'a encore importé aucun `function_specs` (gunicorn frais), `APP_PIPELINES` est vide et
    « pas de pipeline » était lu comme une réponse. Le serveur de dev et les tests l'importaient
    par d'autres chemins — le défaut ne se voyait que sur le live."""
    global _declarations_loaded
    if _declarations_loaded:
        return
    _declarations_loaded = True
    try:
        from wama.common.catalog import function_catalog
        function_catalog.load_all()
    except Exception:
        import logging
        logging.getLogger(__name__).warning(
            "[process_pipeline] déclarations des apps non chargées", exc_info=True)


def process_of_function(function_key: str):
    """`(pipeline, ProcessSpec)` de l'ÉTAPE de card qu'est la fonction `function_key` — le process
    d'un pipeline d'app que le catalogue expose comme nœud `function:<clé>` —, ou `(None, None)`
    (fonction pure, passe du Lab, fonction d'une app à un seul process).

    Une lecture, deux usages au Studio (ROUTE §10.6 3.3bis, D2, 2026-10-18) : le nœud montre les
    réglages de la ⚙ de CETTE étape (`watched_of`), et l'exécuteur la lance comme le ▶ de l'étape
    sur la card. Avant, le nœud montrait l'identifiant que réclame la tâche et lançait la tâche
    ENTIÈRE de l'app."""
    _load_declarations()
    for pipeline in APP_PIPELINES.values():
        for spec in pipeline.specs:
            if pipeline.function_key(spec) == function_key:
                return pipeline, spec
    return None, None


def cuts_said(item) -> dict:
    """La coupe de chaque port de la card (`media_marks.port_cuts`), telle qu'une photo la garde."""
    from wama.common.utils.media_marks import port_cuts
    return {port: ({'hidden': [list(one) for one in said['hidden']], 'order': [list(one) for one in said['order']]}
                   if isinstance(said, dict) else [list(one) for one in said])
            for port, said in port_cuts(item).items()}


def settle_card(item) -> None:
    """Une card dont un réglage, une coupe, une image clé vient d'être enregistré, défait ou rétabli : ses étapes
    revenues à l'état de leur lancement ne sont plus périmées (`AppPipeline.settle_back`). Ne lève jamais."""
    pipeline = process_runs.safely(pipeline_of, item)
    if pipeline is not None:
        process_runs.safely(pipeline.settle_back, item)
    # Une partie AJOUTÉE au mélange de sa source : sa coupe est dans la photo de ce mélange (2026-12-31).
    from wama.common.utils.derived_cards import ADDED, role_kind
    if getattr(item, 'derived_from_id', None) and role_kind(getattr(item, 'derived_role', '')) == ADDED:
        settle_card(item.derived_from)


def pipeline_of(item) -> AppPipeline | None:
    """Le pipeline de CETTE card : celui que son app déclare, ÉTENDU de ce que la card lui ajoute
    (`card_pipelines`, ROUTE §10.6 3.2bis marche 2) — ou None (app à un seul process). Une card
    qui n'ajoute rien reçoit le pipeline déclaré lui-même. Charge les déclarations des apps si ce
    processus ne l'a pas encore fait ; l'ajout est lu une fois par instance."""
    try:
        label = item._meta.app_label
    except AttributeError:
        return None
    declared = app_pipeline(label)
    if declared is None:
        return None
    from wama.common.services import card_pipelines
    return card_pipelines.card_pipeline(item, declared)


def inapplicable_settings(item, rows=None, pipeline=None) -> tuple:
    """Les réglages SANS OBJET pour cette card (2026-11-17, Fabien : « une card de piste séparée
    propose encore la séparation et la fusion alors qu'elle n'a plus qu'une piste […] on retire les
    réglages qui sont impossibles pour elle ») : ceux des étapes que l'ÉLÉMENT exclut — la cause
    `element` de `step_state`, celle que la bande replie en « sans objet » —, et seulement eux : un
    réglage qu'une autre étape lit encore (l'entrée, le modèle) reste. Une étape coupée, privée de
    son entrée ou que le modèle choisi ne fait pas garde les siens : l'utilisateur peut y revenir.
    Lu par la ⚙ et le volet (`card_gear` → `data-inapplicable`, qui les retirent) et par les gestes
    de lot, qui ne les écrivent pas sur elle (`batch_views`). `rows` : les lignes de la bande quand
    la card les porte déjà (`decorate` pose `processes`) — sans elles, chaque étape est jugée ici,
    sur `pipeline` (par défaut celui de la card, `pipeline_of`). () sans pipeline.

    ⚠ Seulement sur une card DÉRIVÉE (`DerivedCardMixin.derived_role` : une piste, une refusion) :
    sa NATURE est fixée, ce que l'élément exclut l'est pour toujours. Ailleurs, l'exclusion suit le
    CONTENU de la card — une entrée pas encore téléchargée, un type de média — qui peut changer :
    retirer ces réglages, et ne plus les écrire par le lot, aurait été faux (mesuré le jour même :
    le contrat « le lot écrit ce qu'écrit la route d'un élément » rougissait chez le converter, le
    describer et le transcriber).

    ⚠ Pas sur une VARIATION (2026-12-21, `WAMA_QUALITE §10.12.1` point 4) : elle traite la MÊME entrée
    que sa source, sa nature n'est pas fixée — ce qui la distingue de ses sœurs est protégé autrement
    (`derived_cards.varied_settings`)."""
    from wama.common.utils.derived_cards import VARIATION, role_kind
    if not getattr(item, 'derived_role', '') or role_kind(item.derived_role) == VARIATION:
        return ()
    if rows is None:
        rows = getattr(item, 'processes', None)
    if rows is None:
        pipeline = pipeline or pipeline_of(item)
        if pipeline is None:
            return ()
        model = pipeline.requested_model(item)
        rows = []
        for spec in pipeline.ordered():
            state, reason = pipeline.step_state(spec, item, model)
            rows.append({'key': spec.key, 'toggle': spec.toggle,
                         'settings': pipeline.step_settings(spec),
                         'excluded': state == 'na' and AppPipeline.CAUSE_OF.get(reason) == 'element'})
    idle, used = [], set()
    for row in rows:
        names = list(row.get('settings') or ()) + ([row['toggle']] if row.get('toggle') else [])
        if row.get('excluded'):
            idle.extend(names)
        else:
            used.update(names)
    # L'interrupteur qui fait LIRE à une étape la sortie de ses amonts (`upstream_switch`) est sans
    # objet quand ces amonts-là le sont tous (2026-11-18, Fabien : « la refusion n'est à proposer
    # que sur la card qui permet la refusion. Pas les cards de stems ») — même lu par son étape.
    moot = set()
    excluded = {row.get('key') for row in rows if row.get('excluded')}
    if excluded and pipeline is None:
        pipeline = pipeline_of(item)        # seulement quand une étape est exclue : rien à payer sinon
    if pipeline is not None and excluded:
        for spec in pipeline.specs:
            between = pipeline.switch_upstreams(spec)
            if between and all(key in excluded for key in between):
                moot.add(spec.upstream_switch)
                idle.append(spec.upstream_switch)
    return tuple(dict.fromkeys(name for name in idle if name not in used or name in moot))


def unread_settings(item, pipeline=None) -> tuple:
    """Les réglages que RIEN ne lit sur cette card telle qu'elle est réglée : ceux que ne lisent
    que des étapes qui n'ont pas lieu — coupées par leur case, ou sans objet (2026-11-23, le volet :
    Fabien, « parfaitement aligné, universel, uniforme et schéma-driven »). La règle de la card
    (« pas de puce pour un réglage d'un process éteint ») dite UNE fois, pour le volet qui liste
    TOUS les réglages posés du schéma : le modèle de séparation d'une card qui ne sépare rien ne s'y
    lit pas. Un réglage lu par une étape active, ou par aucune étape, reste. Plus large
    qu'`inapplicable_settings`, qui RETIRE des réglages d'une ⚙ (une étape coupée y garde les
    siens : on y revient) — ici on ne fait que ne pas les MONTRER. () sans pipeline."""
    pipeline = pipeline or pipeline_of(item)
    if pipeline is None:
        return ()
    model = pipeline.requested_model(item)
    readers = {}
    for spec in pipeline.specs:
        active = pipeline.step_state(spec, item, model)[0] == 'active'
        for name in pipeline.gear_settings(spec):
            readers[name] = readers.get(name, False) or active
    return tuple(name for name, read in readers.items() if not read)


def employed_models(item, setting: str, pipeline=None) -> list:
    """Les modèles EMPLOYÉS sous le réglage `setting` (le sélecteur de modèle de la card) : ceux
    des lignes des étapes qui le lisent (`watched_of`), dans l'ordre du graphe, sans doublon — ce
    que la bande écrit à côté de chaque étape (`card_rows`, `model_name`), lu pour le volet
    (2026-11-23, Fabien : « j'ai toujours auto:text-to-music, ce qui n'est pas le modèle mais la
    tâche. Il faut peut-être donner les 2 infos »). Une ligne qui ne retient qu'« auto » ne nomme
    aucun modèle. [] sans pipeline, ou avant le premier lancement."""
    from wama.common.utils.auto_model import is_auto
    pipeline = pipeline or pipeline_of(item)
    if pipeline is None or not getattr(item, 'pk', None):
        return []
    rows = pipeline.rows(item)
    out = []
    for spec in pipeline.ordered():
        row = rows.get(spec.key)
        if (row is not None and row.model_key and not is_auto(row.model_key)
                and setting in pipeline.watched_of(spec) and row.model_key not in out):
            out.append(row.model_key)
    return out


def applied_settings(spec, item, pipeline, models=(), said=None) -> dict:
    """`{réglage: valeur}` de ce que l'étape `spec` a APPLIQUÉ là où la card laisse le choix au modèle
    (`param_schema.EMPTY_IS_NONE_TYPES` : pas, guidage, température, top_p ; une graine tirée) —
    2026-12-04, décision de Fabien : « vide » est le choix de l'utilisateur, il reste sur la card ; sans
    cette trace, la valeur employée serait perdue dès que la recommandation du modèle change.

    `said` : ce que la glu a réellement passé au moteur (`res['employed']`) ; à défaut, la valeur que le
    catalogue dit du modèle EMPLOYÉ (`param_schema.own_value`) — celle que tout moteur applique quand
    rien ne lui est envoyé. Une étape qui lit deux sélecteurs (la description : vision et langage) ne
    tient pour chacun que le modèle qu'il DÉSIGNE. Rien d'établi : rien de dit."""
    from wama.common.utils.auto_model import is_auto
    from wama.common.utils.model_capabilities import catalog_capabilities
    from wama.common.utils.model_keys import resolve_catalog_key
    from wama.common.utils.param_schema import (EMPTY_IS_NONE_TYPES, _pget, cap_bindings,
                                                declared_param_schemas, own_value)
    params = {}
    for schema in ((declared_param_schemas(pipeline.app) or {}).get('schemas') or {}).values():
        for param in schema:
            params.setdefault(_pget(param, 'name'), param)
    watched = [n for n in pipeline.watched_of(spec)
               if n in params and _pget(params[n], 'type') in EMPTY_IS_NONE_TYPES]
    if not watched:
        return {}
    models = [key for key in models or () if key and not is_auto(key)]
    selector = {n: next((cf['field'] for cf in cap_bindings(params[n]) if cf.get('field')), '')
                for n in watched}
    out = {}
    for name, value in process_runs.snapshot(item, watched).items():
        if value not in (None, ''):
            continue
        applied = (said or {}).get(name)
        if applied is None:
            field, key = selector[name], None
            if len(set(selector.values())) == 1:
                key = models[0] if models else None
            elif field in params:
                asked = str(getattr(item, field, None) or '')
                asked = '' if not asked or is_auto(asked) else resolve_catalog_key(
                    asked, _pget(params[field], 'help_source') or '')
                key = asked if asked in models else None
            applied = own_value(params[name], catalog_capabilities(key)) if key else None
        if applied is not None:
            out[name] = applied
    return out


def employed_settings(item, pipeline=None) -> dict:
    """`{réglage: valeur}` que les étapes de `item` ont retenu avoir appliqué (`applied_settings`), dans
    l'ordre du graphe — la lecture d'`employed_models`, pour les réglages. {} avant le premier lancement."""
    pipeline = pipeline or pipeline_of(item)
    if pipeline is None or not getattr(item, 'pk', None):
        return {}
    rows, out = pipeline.rows(item), {}
    for spec in pipeline.ordered():
        if spec.key in rows:
            out.update((rows[spec.key].output_summary or {}).get(process_runs.EMPLOYED_KEY) or {})
    return out


def app_pipeline(app: str) -> AppPipeline | None:
    """Le pipeline déclaré par l'app `app`, ou None — même lecture que `pipeline_of`, quand on
    n'a qu'un NOM d'app (la page de base, qui range les réglages par process, 2026-10-26). Lire
    `APP_PIPELINES` sans elle, c'est le défaut du 2026-10-03 (`_load_declarations`)."""
    if app not in APP_PIPELINES:
        _load_declarations()
    return APP_PIPELINES.get(app)


#: Valeur par défaut de `model_key` : le modèle DÉCLARÉ par le pipeline (`requested_model`).
DECLARED = object()


def card_view(item, model_key=DECLARED, preloaded: bool = False):
    """Ce que la card et la vue de progression montrent du PIPELINE d'un élément (`§10.6` 5.1) :
    `(lignes de process, état montré, libellé de cet état)` — par l'adaptateur unique
    (`AppPipeline.shown_state`), jamais `status` en dur. `model_key` : le réglage quand il est
    désigné ; sous « auto » None (on montre ce qui a tourné). `None` si l'app n'a pas de
    pipeline : la card lit alors `status`, la bande ne se rend pas.

    Les lignes sont lues UNE fois : ici pour un élément seul, ou par la page pour toutes ses
    cards (`preload(items)` puis `preloaded=True`) — jamais relues à chaque question."""
    pipeline = pipeline_of(item)
    if pipeline is None:
        return None
    if model_key is DECLARED:
        model_key = pipeline.requested_model(item)
    from wama.common.models import PROCESS_STATUS_CHOICES
    if not preloaded:
        preload([item])
    try:
        rows = pipeline.card_rows(item, model_key)
        state = pipeline.shown_state(item)
    finally:
        if not preloaded:
            # Les lignes lues pour CETTE question ne restent pas sur l'élément : une instance
            # gardée par l'appelant (un test, une vue qui écrit ensuite) relirait du périmé.
            release(item)
    return rows, state, dict(PROCESS_STATUS_CHOICES).get(state, state)


def item_schema_choices(schema, item) -> list:
    """Le schéma servi pour UN élément, ses `options_from` RÉSOLUS (2026-11-19) : un réglage qui
    lit ses choix sur la sortie d'un process de la card (« ce qu'on floute » : les libellés que la
    détection a trouvés) reçoit les `choices` de cet élément — une copie, le schéma déclaré
    intact. Sans pipeline, ou sans réglage à résoudre : le schéma tel quel.
    Une VARIANTE (`Param.variants_from`, 2026-12-01) se résout d'abord, sur la même sortie : la
    valeur lue choisit les attributs qui remplacent ceux de la déclaration (l'unité de la profondeur
    floutée suit le modèle qui l'a mesurée) — ses choix en suivent, ils peuvent changer de source."""
    def attr_of(p, name):
        return p.get(name) if isinstance(p, dict) else getattr(p, name, None)

    def source_of(p):
        return attr_of(p, 'options_from')
    if not any(source_of(p) or attr_of(p, 'variants_from') or attr_of(p, 'places_from') for p in schema or ()):
        return schema
    pipeline = pipeline_of(item)
    thresholds = item_thresholds(pipeline.app, item) if pipeline is not None else None
    out = []
    for p in schema:
        varying = attr_of(p, 'variants_from')
        if varying and pipeline is not None:
            read = pipeline.output_property(item, varying.get('port') or '', varying.get('property') or '')
            variant = (attr_of(p, 'variants') or {}).get(read[0]) if read else None
            if variant:
                base = p if isinstance(p, dict) else p.to_dict()
                # L'unité de la DÉCLARATION voyage avec la variante : une valeur sans unité se lit
                # dans celle-là, au navigateur comme au serveur (`_coerce_interval`, `_span_unit`).
                p = {**base, **variant, 'base_unit': base.get('unit') or ''}
        source = source_of(p)
        if source and pipeline is not None:
            port = source.get('port') or ''
            values = pipeline.output_property(item, port, source.get('property') or '')
            # Un LIBELLÉ de détection se montre en français (`class_label`, 2026-12-03), sa valeur reste.
            from wama.common.services.model_coverage import class_label
            shown = class_label if source.get('property') == 'labels' else (lambda v: v)
            choices = [[v, shown(v)] for v in values]
            # Les LIBELLÉS d'une case à cocher comptent ce qui sera flouté (2026-11-25) : les
            # objets au-dessus du seuil de leur classe — « face · 0 » dit qu'il faut le baisser.
            if (thresholds is not None and source.get('property') == 'labels'
                    and (p.get('type') if isinstance(p, dict) else getattr(p, 'type', '')) == 'multiselect'):
                from wama.common.utils import detections
                steps = pipeline.output_property(item, port, 'found_confidences') or {}
                above = detections.found_above(steps, *thresholds)
                choices = [[v, f"{shown(v)} · {above.get(v, 0)}"] for v in values]
            p = dict(p if isinstance(p, dict) else p.to_dict(), choices=choices)
        # Les OBJETS à leur place dans la boîte des axes de l'image (`Param.places_from`, 2026-12-07).
        placed = attr_of(p, 'places_from')
        if placed and pipeline is not None:
            places = pipeline.output_property(item, placed.get('port') or '', placed.get('property') or '')
            p = dict(p if isinstance(p, dict) else p.to_dict(), places=list(places or ()))
        out.append(p)
    return out


def decorate(item, model_key=DECLARED, preloaded: bool = False):
    """Pose `processes`, `shown_state`, `shown_state_label` sur l'élément — ce que lisent les
    gabarits (`_card_processes.html`, `_cycle_button.html` via `elem.shown_state|default:
    elem.status`). Point d'attache des apps GÉNÉRÉES (`views_gen._decorer`) ; une app réelle
    l'appelle de sa propre décoration. Sans pipeline : ne pose rien, rend None.

    Pose aussi `notice_chips` (2026-10-29) : les REMARQUES que les process ont rendues sur leur
    résultat (`output_summary['notices']`, contrat du squelette), en pastilles — lues sur les MÊMES
    lignes, sans requête de plus pour une page."""
    if pipeline_of(item) is None:
        return None
    if not preloaded:
        preload([item])
    try:
        view = card_view(item, model_key, preloaded=True)
        item.processes, item.shown_state, item.shown_state_label = view
        from wama.common.utils.card_chips import notice_chips
        item.notice_chips = notice_chips(getattr(item, PRELOADED, None) or ())
    finally:
        if not preloaded:
            release(item)
    return view


def decorate_cards(items, each=None) -> list:
    """Les cards d'une PAGE : leurs lignes d'exécution lues en UNE requête (`preload`), puis
    chacune décorée — par `each(item, preloaded=True)` (la décoration de l'app : chips +
    process) ou, sans elle, par `decorate`. Rend la liste des éléments.

    Les cards DÉRIVÉES rangées sous leur source (`batch_common.nest_derived_lots`, qui les pose
    sur la source en `derived_elements`) sont décorées avec elle, à toute profondeur — corrigé le
    2026-12-09 (Fabien : « le lot des pistes séparées ne porte pas de pipeline ») : chaque vue
    décore les lignes du niveau supérieur que rend `build_batches_list`, d'où les lots dérivés
    sortaient sans bande d'étapes ni chips."""
    pending, items, depths = [(item, 0) for item in items or ()], [], {}
    while pending:
        item, depth = pending.pop(0)
        if item is None or id(item) in depths:
            continue
        depths[id(item)] = depth
        items.append(item)
        pending.extend((card, depth + 1) for card in getattr(item, 'derived_elements', None) or ())
    preload(items)
    # Les dérivées AVANT leur source, la bande d'une source lit celles de ses variations (`lot_steps`) ;
    # à profondeur égale, l'ordre de la page.
    for item in sorted(items, key=lambda card: depths[id(card)], reverse=True):
        if each is not None:
            each(item, preloaded=True)
        else:
            decorate(item, preloaded=True)
    return items
