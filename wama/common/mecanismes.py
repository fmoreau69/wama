"""
Registre DÉCLARATIF des mécanismes transversaux de WAMA.

POURQUOI ICI ET PAS DANS UN `.md`. WAMA génère déjà son UI depuis les métadonnées des éléments
plutôt que de l'écrire à la main ; la documentation obéit à la même règle. Le registre est donc
la SOURCE, et `WAMA_MECANISMES.md` n'en est que le rendu — régénéré par `doc_facts`, donc
incapable de dériver. L'inverse (une table tenue à la main dans un `.md`) est précisément ce qui
a produit `docs/PRECISION_MODE.md`, qui annonçait un seuil de 65 quand le code disait 50.

CE QU'ON DÉCLARE, ET CE QU'ON NE DÉCLARE PAS
  • ici : l'IDENTITÉ d'un mécanisme — à quoi il sert, où il habite, quel document porte son
    intention. Une ligne, stable, qui ne redit rien de ce que le document explique.
  • ailleurs : le POURQUOI, les décisions, les pièges. Ils restent dans le `.md` de référence.
    Recopier ici l'intention d'un mécanisme recréerait la redondance qu'on combat.

CE QUE LE CONTRÔLE SAIT DIRE (cf. `doc_facts --check`, fait `mecanismes`) :
  1. un mécanisme dont le DOMICILE a disparu — la carte pointe dans le vide ;
  2. un module d'un dossier BALAYÉ **non déclaré** — « tu as oublié de le tracer », la question
     posée par Fabien le 2026-08-13. ⚠ **La liste des dossiers n'est PAS recopiée ici** : elle vit
     dans `doc_facts.py` (`dossiers_balayes`), et la version qui était écrite à cette place avait
     déjà divergé — elle citait 5 dossiers quand le code en balayait 7, ignorant `common/memory/`
     et `common/static/common/js/` ajoutés depuis. *Une liste blanche recopiée à côté de la vraie
     ne se met jamais à jour deux fois.* Ce que ce point doit retenir, lui, est la LEÇON : un
     dossier hors balayage ne produit AUCUN signal — ni « non rattaché », ni rien — et elle s'est
     rejouée QUATRE fois (`common/backends/` 13/08, le front 19/08, `common/memory/` 21/08,
     `common/tts/` 28/08). D'où le geste : **ajouter le dossier au balayage dans le même commit
     que son premier fichier**, jamais après coup ;
  3. un mécanisme **sans consommateur** — brique morte. C'est exactement l'état où sont restés
     `model_coverage.couvrir_classes` (0 consommateur pendant 8 jours, alors qu'il avait été
     extrait pour ça) et `qc.py` (0 aujourd'hui). Ces deux-là ont été trouvés à la main ;
     ce contrôle les aurait signalés seul.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Mechanism:
    """Un mécanisme transversal : ce qu'il fait, où il vit, qui porte son intention."""

    key: str
    name: str
    #: Une ligne. Ce que le mécanisme FAIT, pas comment.
    role: str
    #: Chemin du module qui en est le domicile UNIQUE (relatif à BASE_DIR).
    home: str
    #: Document de référence portant l'intention. '' si elle n'est écrite nulle part — et
    #: c'est alors un trou que la carte doit rendre visible, pas masquer.
    doc: str = ''
    #: Modules supplémentaires qui font partie du mécanisme (le domicile reste le point d'entrée).
    annexes: tuple = field(default_factory=tuple)
    #: Symbole à compter quand le domicile est un module PARTAGÉ. Sans lui, un mécanisme logé
    #: dans `common/models.py` hérite du compte de tous les importateurs du module — 138 pour
    #: `ScopedVisibility` alors qu'ils importent surtout `Library` ou `BatchMixin` (mesuré le
    #: 2026-08-13). Le chiffre devenait décoratif ; renseigner le symbole le rend vrai.
    symbol: str = ''
    #: POURQUOI ce mécanisme n'a aucun consommateur qui l'IMPORTE — quand c'est voulu.
    #: ⚠ Ajouté le 2026-09-19 sur une remarque de Fabien : « ce sont des intentions, pas du code
    #: mort, et elles sont normalement consignées. Il ne faut pas les considérer comme mortes si
    #: elles ne le sont pas. » La carte listait quatre briques sous « brique morte ou pas encore
    #: adoptée » alors que TROIS natures s'y mélangeaient : un faux positif de mesure
    #: (`dev_tools`, importé sous une forme que le détecteur rate — corrigé à la source), des
    #: POINTS D'ENTRÉE dont le seul appelant est leur propre commande, déclarée en annexe donc
    #: exclue du comptage (`bench`, `mcp_server`), et une INTENTION consignée (`qc`, ROADMAP
    #: §16.5). Renseigner ce champ sort le mécanisme de la liste des morts et affiche sa raison.
    #: ⚠ Ce n'est PAS une trappe à silence : un mécanisme qui devrait être importé et ne l'est
    #: pas doit rester dans la liste — d'où une raison ÉCRITE, relue comme le reste du registre.
    standalone: str = ''
    #: Domaine de rendu de la carte (sous-table). Posé par `_domain()` — jamais entrée par entrée.
    domain: str = ''
    #: Clés des mécanismes sur lesquels celui-ci S'APPUIE — il les appelle pour faire son travail
    #: (l'inspecteur appelle le détail d'élément ; la modale générée, le schéma de paramètres).
    #: ⚠ DÉCISION Fabien du 2026-09-15 (option B) : un FICHIER appartient à UN seul mécanisme, comme
    #: domicile ou comme annexe ; la relation entre deux mécanismes se DÉCLARE ici, jamais en
    #: rangeant le domicile de l'un parmi les annexes de l'autre. Mesuré ce jour-là : 18 fichiers
    #: étaient portés par plusieurs mécanismes, dont `wama-inspector.js` à la fois domicile
    #: d'`inspector` et annexe de `detail_registry` — la relation existait, mais cachée dans un
    #: rangement de fichiers, et elle faisait compter les mêmes consommateurs deux fois.
    #: Même NIVEAU que le reste du registre (des mécanismes appelés par le développeur) : ce
    #: n'est pas le champ `resolu_par` retiré le 19/08, qui y mêlait les plugins chargés à chaud.
    depends_on: tuple = field(default_factory=tuple)
    # ⚠ CE REGISTRE NE DÉCRIT PAS LES PLUGINS DE VISUALISATION — arbitrage Fabien du
    # 2026-08-19, après une tentative (la mienne) d'ajouter ici un champ `resolu_par` :
    # c'était mélanger deux niveaux qui ne doivent pas cohabiter, et le champ a été RETIRÉ.
    #
    #   • un MÉCANISME est adressé par le DÉVELOPPEUR, au moment d'écrire le code : il
    #     s'importe, il s'appelle par son nom, et sa mesure est l'ADOPTION (grille de
    #     conformité). Une brique très visuelle en reste un (`card_gear`, `media_picker`).
    #   • un PLUGIN de visualisation est chargé par l'UTILISATEUR, À CHAUD, pendant une
    #     session d'analyse (« je veux aussi le cardiaque »). Sa mesure n'est pas l'adoption
    #     mais la COMPATIBILITÉ (types de données acceptés) et la SYNCHRONISATION sur un axe
    #     partagé avec les autres plugins chargés — une propriété de SESSION, pas de code.
    #     Sa finalité première est le monde DATA (modèle BIND) ; son registre vivra donc là,
    #     avec la taxonomie de types (`common/catalog/data_types.py`) et `FUNCTION_CATALOG`.
    #
    # Un plugin pourra RÉUTILISER des mécanismes ; il n'en est pas une espèce.
    #
    # ⭐ 2026-10-19 (décision de Fabien, `ROUTE §F3b` « trois niveaux ») : la BRIQUE UI
    # (`common/surfaces.py`) est l'héritière de ce plugin — un TOUT, posé par l'utilisateur ou le
    # Studio, mesuré par sa compatibilité. Elle est COMPOSÉE de mécanismes (ceux qui tiennent les
    # scripts qu'elle charge), elle n'en est pas un ; une page COMPOSE des briques. La page des
    # briques UI l'avait oublié le 18/10, en rangeant les mécanismes d'interface comme une famille
    # de briques (« Système ») — c'est la confusion que ce paragraphe interdisait déjà.


def _domain(name: str, mechanisms: tuple) -> tuple:
    """Pose le domaine sur un groupe d'entrées : le nom du domaine ne s'écrit qu'UNE fois."""
    from dataclasses import replace
    return tuple(replace(m, domain=name) for m in mechanisms)


#: Le domaine des MÉCANISMES DE L'INTERFACE — les pièces que l'on voit et manipule, partagées par
#: toutes les pages. Rangé le 2026-10-18 : les mécanismes d'interface égarés y sont entrés, les
#: pièces sans rien de visible (réponses par morceaux, cache-busting, grille des temps, notation
#: MIDI) en sont sorties. ⚠ La page des briques UI en avait fait une famille de briques
#: (« Système ») ; retiré le 2026-10-19 — un mécanisme est une PIÈCE, la page montre les briques
#: et, pour chacune, les mécanismes qui la composent (`ROUTE §F3b`, « trois niveaux »).
UI_DOMAIN = 'UI générée'


#: ⚠ ORDRE : par domaine (= ordre des sous-tables de la carte) ; alphabétique à la génération.
MECHANISMS = (
    *_domain('Ressources & exécution', (
    Mechanism('blender_host', 'Hôte Blender (extensions exécutées sans écran)',
              "Lance un script dans le Blender que WAMA installe pour lui (librairie `blender`, archive "
              "officielle à son empreinte), jamais dans celui d'une personne. Une EXTENSION est une "
              "librairie vendorisée qui requiert cet hôte : elle est extraite de son clone, au commit "
              "posé, dans un dossier de réglages JETABLE, donc deux passages ne partagent rien. Le "
              "script reçoit un JSON et rend un JSON ; un échec rend la fin de ce que Blender a dit. "
              "Un passage est CONFINÉ par le noyau (`confined_run.py`) : ses dossiers, ses processus et rien "
              "d'autre du serveur, ni réseau ; mémoire et disque bornés ; sans ces barrières, rien n'est lancé. "
              "1ᵉʳ consommateur : `mpfb_backend`, les personnages 3D (2026-12-26)",
              'wama/common/utils/blender_host.py',
              'docs/construction/suivi/ROADMAP.md §17ter',
              annexes=('wama/common/program_scripts/mpfb_character.py',
                       'wama/common/program_scripts/confined_run.py',
                       'wama/common/tests/tests_character_creation.py'),
              depends_on=('model_installer',)),
    Mechanism('object3d_prepare', "Mise en état d'un objet 3D",
              "Lit un objet 3D, le ramène au mètre, bouche ses trous, l'allège ou en refait un maillage "
              "propre (QuadriFlow, l'aspect reporté), le pose au sol, lui joint une forme de collision et "
              "l'écrit au format demandé, en un passage du Blender de WAMA ; rend ce qui a été MESURÉ "
              "(taille, faces, volume fermé). Refuse avant d'ouvrir Blender un glTF qui "
              "désigne d'autres fichiers et un objet sans surface. 1ᵉʳ consommateur : le Converter "
              "(2026-12-27)",
              'wama/common/utils/object3d.py',
              'docs/construction/suivi/ROADMAP.md §17ter.1',
              annexes=('wama/common/program_scripts/blender_prepare.py',
                       'wama/common/program_scripts/blender_surface.py',
                       'wama/common/program_scripts/blender_skeleton.py'),
              depends_on=('blender_host', 'media_probe')),
    Mechanism('runtime_side', "Côté d'exécution (qui met une tâche en file)",
              "Tout passe côté WSL, rien côté Windows, sauf les tests à la demande (règle de "
              "Fabien, 2026-09-29) : sous tests et hors WSL le broker est EN MÉMOIRE, l'envoi "
              "Windows est écrit au journal, la synchro de démarrage n'est pas dispatchée. Une "
              "décision, lue par `settings`, `wama/celery.py` et `model_manager`",
              'wama/common/services/runtime_side.py',
              'docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md',
              annexes=('wama/common/tests/tests_runtime_side.py',)),
    Mechanism('resource_governor', 'Gouverneur de ressources',
              "Arbitre la VRAM entre process : réservation, résidence, attente, libération ; "
              "priorités de file ; places CPU, bornées par la mémoire vive. Il choisit la PRÉCISION de "
              "chargement parmi celles qu'un moteur déclare (`chosen_precision`, 2026-11-05), "
              "juge sur ce que la carte peut libérer (`card_ceiling_gb`) et compte un modèle "
              "résident là où il est SERVI (`served_resident_gb`) ; il ne choisit ni le modèle "
              "(`model_selector`) ni le déchargement (`memory_manager`). Une ligne "
              "de réservation ou de tâche dont le process écrivain est MORT (même espace de pid) "
              "sort sans attendre son TTL (29/09 : 4 lignes sur 8 après une relance, ~24 Go "
              "fantômes retranchés du tirage). Une ligne « tâche en cours » vaut pour UN process "
              "GPU de la card depuis le 2026-10-14 ; `resident_here_gb` dit ce que CE process "
              "tient déjà d'un modèle (un rechargement idempotent n'est pas un besoin). Le libre "
              "d'une décision se lit à la CARTE (`card_free_gb`, 2026-11-04) : sous WSL2 "
              "`mem_get_info` ne voit que son process. Vider le cache de l'allocateur CUDA d'un "
              "process est UN geste, `release_cached_vram` (2026-12-16 ; le squelette l'appelle à la fin "
              "de chaque process GPU depuis le 2026-12-28 ; la libération après "
              "déchargement, le bouton « Clear GPU » et le nettoyeur du model manager y passent). "
              "FAIRE DE LA PLACE est `make_room` (2026-12-28) : les modèles que plus rien n'emploie "
              "partent un par un, le plus longtemps inutilisé d'abord, jamais la voix gardée chaude ni "
              "un modèle en service — le squelette avant d'attendre, un banc par "
              "`task_skeleton.wait_for_the_card`. "
              "PLACES CPU depuis le 2026-12-20 (`cpu_place`, décision de Fabien) : un calcul qui "
              "déclare `cost={'cpu_bound': True}` prend une place partagée (Redis) avant de "
              "tourner et attend sans place libre — par la porte des fonctions du catalogue "
              "(`function_process.run_pure_function`) ; places = `WAMA_CPU_PLACES`, sinon les "
              "cœurs moins `CPU_RESERVED_CORES`. Une place est un champ numéroté pris par `HSETNX` "
              "(deux candidats ne prennent jamais la même) ; un détenteur au pid mort la rend sans "
              "attendre le TTL (`_dead_in_space`, la règle du registre VRAM). Mémoire vive haute "
              "(`ram_is_high`, 2026-12-25) : un seul calcul à la fois, jamais zéro",
              'wama/common/services/resource_governor.py', 'docs/construction/suivi/journal/2026-07.md §0'),
    Mechanism('backend_contract', 'Contrat de backend',
              "Cycle de vie commun des porteurs de modèle — ALIMENTATION du gouverneur "
              "(enveloppe load/unload/process à toute profondeur d'héritage) et CAPACITÉS "
              "déclarées par le moteur (supports_*), lues par le catalogue",
              'wama/common/backends/base.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              annexes=('wama/common/backends/manager.py',
                       # Garde GÉNÉRIQUE du contrat de génération (29/09, défaut FLUX.2 Klein).
                       'wama/common/tests/tests_generation_params_contract.py'),
              # ⚠ `symbole` OBLIGATOIRE ici, et pour une raison différente de `scoped_visibility` :
              # le domicile n'est pas un module partagé, c'est son NOM DE FEUILLE qui est banal.
              # Le repli « import relatif » du compteur (`from …base import`) capturait alors
              # TOUS les `from .base import` du dépôt — 100 consommateurs annoncés au premier
              # rendu, mesuré le 2026-08-13, pour ~25 réels. Même piège pour l'annexe
              # `manager.py`. Règle : domicile au nom générique (base/manager/models/utils) ⇒
              # renseigner le symbole, sinon le chiffre est décoratif.
              symbol='BaseModelBackend'),
    Mechanism('task_skeleton', 'Squelette de tâche',
              "Enchaînement commun des tâches Celery d'item : gardes, progress, statuts, ETA. "
              "Depuis le 2026-10-14 le gouverneur y est au grain du PROCESS : avant chaque "
              "process GPU (`ProcessSpec.gpu`), attente de VRAM (besoin déclaré, sinon celui du "
              "modèle de la card, moins ce que le worker tient) et déclaration « en cours » ; "
              "chaque process se joue sur SA file (GPU ou par défaut), la tâche se re-livrant à "
              "l'autre entre deux process (`queue_of`, barre et durées du lancement reportées). "
              "2026-10-21 : la MÉMOIRE DU LANCEMENT (`ctx.remember`/`recall`, le modèle retenu "
              "gardé d'une livraison à l'autre) et la PLACE d'un fichier de sortie "
              "(`ctx.output_place` : dossier de sortie de l'app au domicile de l'utilisateur, nom "
              "commun) ; 2026-10-22 : adoptée par toutes les glues (sous-dossier par nature, série, "
              "famille FICHIER sans identifiant), l'arrêt COOPÉRATIF d'un lancement remplacé. "
              "2026-12-12 : le modèle d'un select se tire AVANT la file (`ctx.setting_model`, "
              "`auto_model.launch_key`, une fois par lancement) et un process dont tous les selects "
              "surveillés (`AppPipeline.model_settings`) désignent un distant quitte la file GPU "
              "(`_plays_remote`). 2026-12-13 : un tirage retenu par lancement (`launch_fact`), et "
              "la mémoire du lancement lue par `launch_facts`, modifiée par `change_launch` — une "
              "modification à la fois par card : l'ordonnanceur de lot y écrit aussi. "
              "2026-12-23 : la DURÉE MAX d'une étape est CALCULÉE (décision de Fabien du "
              "2026-12-22, un détecteur de tâche morte) — le travail MESURÉ de l'étape, modèle "
              "chargé, fois le facteur de la page « Seuils et limites » (`TaskTimeRule`), jamais "
              "sous le plancher, la durée de repli pour l'inconnu ; le chargement n'est pas "
              "compté : fait ICI (dans `load()`, ou PENDANT le travail sous `weights_loading`) il "
              "suspend l'horloge de son fil et se juge sur SA durée apprise, fait AILLEURS "
              "(Ollama, un service, un environnement) il recule l'échéance une fois mesuré ; "
              "chaque étape compte le chargement qu'elle a VÉCU (une fenêtre, `model_loads`), "
              "l'apprend à part et relit sa dernière durée sans lui (`last_duration(work_only)`)",
              'wama/common/utils/task_skeleton.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              annexes=('wama/common/tests/tests_process_governance.py',
                       'wama/common/utils/model_loads.py'),
              depends_on=('process_runs', 'resource_governor', 'model_readiness')),
    # Ajouté le 2026-10-02 (pipeline porté par la card, marche P3 — route §10.6 points 4.1 à 4.4).
    # Généralise le suivi de passes du cam_analyzer (`AnalysisPass`, `pass_tracking`) : c'est la
    # 1ʳᵉ pièce du moteur commun, écrite par le squelette pour son unique process.
    Mechanism('process_runs', "Lignes d'exécution des process",
              "UNE ligne par (élément, nœud du pipeline, clé d'instance) : état du process sur les "
              "six états communs, photo des réglages surveillés, modèle EMPLOYÉ (lisible pendant "
              "un « auto »), sortie, durée. Dit ce qui est périmé (`stale_nodes` : réglage "
              "surveillé changé, puis cascade) et déduit l'état d'une card de ses process "
              "(`aggregate`). L'élément reste la vérité lue par l'interface tant qu'il porte "
              "`status` ; l'arrêt et la réconciliation referment les lignes ouvertes. Le "
              "lancement y écrit son PLAN (`plan` : ses process `PENDING`, avec sa tâche) ; "
              "l'ETA d'un process (`step_eta_seconds`, règle des passes du cam_analyzer) et celle "
              "d'une card, la somme de ce que joue son lancement (`launch_eta`, 2026-10-05). "
              "2026-10-27 : une sortie PERDUE (fichier désigné, absent du disque, `output_lost`) "
              "ne périme pas son aval — seule une empreinte DIFFÉRENTE périme — : elle se dit "
              "(bande des process, résultats du studio) et se rejoue. 2026-10-28 : une ligne dont "
              "l'élément a disparu sans passer par son retrait (cascade, témoins du nocturne, "
              "jumelle retirée) se balaie chaque nuit (`forget_orphans`)",
              'wama/common/services/process_runs.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              annexes=('wama/common/tests/tests_process_runs.py',
                       'wama/common/tests/tests_process_eta.py'),
              depends_on=('item_revisions',)),
    # Ajouté le 2026-10-02 (P3 palier B, décision n°11) : le registre des passes du cam_analyzer
    # rendu indépendant de la session — 1er adopteur, le composer (`plan` → `render`).
    Mechanism('process_pipeline', "Pipeline déclaré d'une app (plusieurs process)",
              "Une app DÉCLARE les process de sa card (`ProcessSpec` : amonts, réglages "
              "surveillés, degré, condition d'application) comme le cam_analyzer déclare ses "
              "passes ; le registre devient un manifeste `pipeline` à nœuds `function` "
              "(`register_app_pipeline`). Dit ce qu'un lancement JOUE (`steps_to_run` : ce qui "
              "n'est plus à jour et son aval ; une card à jour relancée rejoue tout ; "
              "`keep_upstreams` : le ▶ d'une étape reprend ses amonts périmés déjà rendus, et "
              "`upstream_question` dit quand le DEMANDER avant — un amont coûteux), ce qui est "
              "PÉRIMÉ (`refresh` : réglage changé, sortie d'amont remplacée, cascade) et l'état "
              "déduit de la card (`card_state`). L'exécution reste au squelette de tâche "
              "(`run_item_task(pipeline=…, processes=…)`), une ligne d'exécution par process. "
              "Une VUE lit dans une fenêtre (`preload` … `release`) : lignes lues une fois, "
              "réponses de `applies` retenues par (process, modèle) — un `applies` peut résoudre "
              "le backend du modèle (0,56 s l'appel, mesuré le 2026-10-05). 2026-10-21 : une "
              "ligne ne COMPTE que tant que l'élément demande son process (`still_counts` — un "
              "amont qui n'a plus lieu ne laisse plus son aval périmé à jamais) ; un aval LIT la "
              "sortie de son amont par un geste (`output_of`, `upstream_output` : le plus proche "
              "amont qui rend ce type) ; un process DÉTACHÉ de son aval (`split_from`) garde "
              "valables les lignes rendues avant le détachement ; ce que les process ont ÉCRIT "
              "(`produced_fields`), dont une copie repart sans. 2026-10-22 : une relance COMPLÈTE "
              "libère ce qui ne compte plus (`release_absent`) ; un process peut ne pas LIRE ses "
              "amonts (`upstream_switch`, `read_upstreams`). 2026-11-05 : ce qu'un process EXIGE du "
              "modèle de la card est une DONNÉE (`needs`, grammaire `show_if` sur la fiche du "
              "catalogue, `model_serves`), posée dans `WAMA_APP_PROCESSES` : l'écran cache les "
              "réglages d'un process que le modèle choisi ne sert pas. 2026-11-18 : une étape peut "
              "être IMPOSÉE par une autre étape activée qui la lit (`required_by_steps`, "
              "`imposing_step`) comme par le modèle (`required_by`) — sa case cochée, verrouillée, "
              "et la raison dite (`imposed_by`). Même jour : la FORME de la face d'une sortie qui "
              "n'est pas un média (un fichier de DONNÉES) se déclare aussi (`result_format` lu dans "
              "le fichier, `FILE_FORMATS` : `timed_words`, des mots horodatés en lignes datées — "
              "les paroles du composer disaient « Preview not available »)",
              'wama/common/services/process_pipeline.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              annexes=('wama/common/tests/tests_process_pipeline.py',),
              depends_on=('process_runs', 'input_provenance')),
    Mechanism('model_readiness', 'Modèle installé par la route au moment du besoin',
              "DEPUIS LE 2026-10-16 (décision de Fabien : « la dérive arrive si l'installation n'est "
              "pas complète ; prévenir l'utilisateur ; la tâche attendra ») : un modèle du catalogue "
              "ABSENT qu'une tâche demande est installé PAR LA ROUTE (`ensure_installed` → "
              "`request_install` : garde d'espace, journal, jeton), l'utilisateur est prévenu, la "
              "tâche rend son worker et revient (`ServiceNotReady`) ; refus ou échec = la tâche "
              "échoue en le disant, une installation échouée n'est pas relancée en boucle. Appelée "
              "par le squelette (modèle de la card), par toute glu qui charge un modèle "
              "(`ctx.ensure_model`, 2026-10-18 : imager, reader, describer, synthesizer, "
              "avatarizer, anonymizer, diarisation et alignement du transcriber, glu générée ; "
              "2026-10-19 : process secondaires du composer, partition extraite et partition "
              "complète — dont le modèle se CHOISIT sur la card), "
              "par le studio et le cam_analyzer (re-livraison Celery, `redeliver_later`) ; "
              "`install_and_wait` pour une commande (le banc). Un adaptateur amène sa dorsale "
              "(2026-10-19) ; un modèle amène les modèles FACULTATIFS que le contrat de son backend "
              "déclare (`OPTIONAL_MODELS`, 2026-11-10 : le classifieur d'orientation de tout OCR — "
              "une jumelle générée le reçoit sans glu), un refus dit sans arrêter la tâche. "
              "L'annonce d'origine (`warn_if_weights_missing`) reste pour la seule ligne que la route "
              "ne sait pas installer — sauf un Ollama RETIRÉ, qui ne revient que par sa proposition "
              "(`model_installer.returns_by_proposal`, 2026-12-13) : la tâche échoue alors en disant "
              "le refus de la route, au lieu d'annoncer un téléchargement qui n'a pas lieu. "
              "— Historique : un modèle jamais utilisé télécharge ses poids "
              "À LA PREMIÈRE EXÉCUTION (37 appels "
              "`from_pretrained`/`snapshot_download` dans les backends) — et RIEN ne le disait : "
              "ni le squelette, ni les backends, ni la card. Mesuré le 2026-09-08, 4 modèles "
              "catalogués sont dans ce cas (mochi-1-preview, qwen-image-edit, flux2-klein-4b, "
              "musicgen-melody) : les lancer donnait une tâche figée, sans un mot, le temps de "
              "récupérer des dizaines de Go. *Une attente qu'on n'explique pas se lit comme une "
              "panne.* La brique ANNONCE et rien d'autre — elle ne télécharge pas (c'est le "
              "backend, au chargement), ne bloque pas, ne décide pas ; best-effort intégral. "
              "Adressée par la CLÉ DE CATALOGUE, la même qui résout le backend : l'annonce et "
              "l'exécution parlent du même modèle. Le squelette la déclare par `model_key` "
              "(OPTIONNEL, comme `vram_needed`). ⚠ Elle ne parle QUE si `is_downloaded=False`, et "
              "n'annonce la taille que si `disk_gb` la connaît : un avertissement permanent "
              "n'avertit plus de rien (celui de l'imager vidéo, en dur et à chaque lancement avec "
              "un volume inventé, a été retiré ce jour-là)",
              'wama/common/utils/model_readiness.py', 'docs/construction/suivi/PROJECT_STATUS.md',
              annexes=('wama/common/tests/tests_model_readiness.py',),
              depends_on=('model_installer',)),
    Mechanism('model_install_question', "Choisir un modèle non installé : l'installer ou en prendre un autre",
              "DEPUIS LE 2026-12-26 (décision de Fabien) : dans TOUT menu de modèles du catalogue, une "
              "option absente reste choisissable ; la choisir n'enregistre rien et pose la question — "
              "« Installer » (LA modale du model manager : variantes, taille, garde d'espace, suivi) ou "
              "« Choisir un autre modèle ». Le modèle d'avant reste pendant l'installation et si elle "
              "échoue. L'option porte ce que le serveur en sait (`data-install`, "
              "`model_selector.install_offer`), jamais lu dans un libellé ; seul un GESTE la pose, une "
              "card inspectée ne demande rien. Le choix en attente survit au rechargement de la page "
              "(retenu par l'onglet, par compte). Un menu de plus y entre sans une ligne ; "
              "`Param.options_install_first` dit qu'aucune tâche n'attend derrière le réglage",
              'wama/common/static/common/js/wama-model-install.js',
              'wama/model_manager/PROSPECTION_PIPELINE.md',
              annexes=('wama/common/tests/tests_model_options_catalog.py',),
              depends_on=('model_installer', 'model_readiness')),
    Mechanism('file_cache', 'Cache par empreinte de fichier',
              "Garde une valeur calculée depuis un fichier (lecture AST, rendu markdown, compte "
              "de lignes) tant que son empreinte — date de modification, taille — n'a pas "
              "changé : un fichier modifié est relu, jamais servi périmé. Extrait le 2026-09-14 : "
              "le catalogue des docs portait le geste en dur, et l'inventaire des backends "
              "relisait 6 237 fois des fichiers pour UNE extraction de manifeste (48 résolutions "
              "d'un même vivier). ⚠ Ne convient qu'à ce qui ne dépend QUE du fichier",
              'wama/common/file_cache.py', '',
              annexes=('wama/common/tests/tests_file_cache.py',)),
    Mechanism('task_progress', 'Progression de tâche longue',
              "Avancement d'une tâche Celery HORS file d'items publié dans le cache "
              "(F5-proof) + garde « déjà en cours » vérifiée auprès de Celery ; "
              "pendant navigateur = WamaApp.Poller",
              'wama/common/utils/task_progress.py',
              'wama/model_manager/PROSPECTION_PIPELINE.md'),
    Mechanism('process_control', 'Gardes de process',
              "Anti-boucle-de-crash (redélivrance) et réconciliation des tâches orphelines ; "
              "solde des tâches d'un worker MORT (preuve : processus disparu) au démarrage du "
              "worker relancé (`worker_ready`) et par la surveillance des workers "
              "(`scripts/worker_watchdog.sh` → `manage.py worker_died`) ; relance d'un élément "
              "EN COURS sur accord confirmé (`grant_replace`, `api/replace-grant/` — et, par la "
              "même route, l'accord « ne pas rejouer les amonts » du ▶ d'une étape, "
              "`grant_kept_upstreams`, que le lanceur d'étape consomme), la tâche "
              "remplacée ou arrêtée se retirant d'elle-même (`task_skeleton.LaunchSuperseded`) ; "
              "un SOUS-PROCESSUS de calcul que l'arrêt atteint (`run_child` : groupe de "
              "processus, battement par la progression de la glu, groupe entier arrêté sur ⏹, "
              "délai ou limite de durée — 2026-11-04). Un élément qui DÉCLARE sa clôture "
              "(`close_interrupted`) se clôt par elle — un journal daté, `InstallEvent` ; un "
              "modèle sans propriétaire se réconcilie en entier à l'ouverture de sa page "
              "(`reconcile_queue_of`, 2026-11-06)",
              'wama/common/utils/process_control.py', 'docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md',
              # Les scripts de surveillance appartiennent à `service_supervision`, qui les déclare
              # depuis le 2026-11-10 : la relation se dit par `depends_on` (un fichier, un
              # propriétaire — `tests_mecanismes_scan.OneFileOneOwnerTest`).
              annexes=('wama/celery.py', 'wama/common/management/commands/worker_died.py',
                       # CodeFormer l'emploie aussi ; il est rattaché à `work_dir` (un fichier,
                       # un propriétaire).
                       'wama/common/backends/musetalk_backend.py'),
              depends_on=('service_supervision',)),
    Mechanism('memory_manager', 'Mémoire GPU',
              "Choisit la stratégie de chargement (plein GPU, déchargement) sur la vue de SON "
              "process, garantit la VRAM avant un chargement, la reprend sur les autres modèles, "
              "et réessaie après libération sur erreur CUDA",
              'wama/model_manager/services/memory_manager.py', 'docs/construction/suivi/journal/2026-07.md §0',
              annexes=('wama/model_manager/services/memory_monitor.py',
                       'wama/model_manager/services/memory_cleaner.py',
                       'wama/model_manager/services/memory_diagnostics.py')),
    Mechanism('eta', 'ETA auto-apprenante',
              "Estimation de durée par a-priori puis moyenne mobile, rangée par LIEU DE CALCUL "
              "(le matériel, ou la source d'un modèle distant : `compute_place`, 2026-10-26) ; "
              "un modèle CHAUD — distant, ou résident selon le gouverneur (`is_warm`) — ne paie "
              "pas de chargement, et quand l'appelant ne sait pas, c'est le gouverneur qui tranche "
              "(`pays_load`, 2026-10-27 : il était supposé chargé) ; "
              "sous la clé de catalogue d'un modèle, c'est aussi sa VITESSE D'INFÉRENCE, que le "
              "banc calibre et que le curseur rapide/qualité de toutes les apps compare "
              "(`comparable_speeds` → `model_selector.intent_choice`, 2026-10-11)",
              'wama/model_manager/services/eta_estimator.py', 'docs/construction/suivi/journal/2026-07.md §10'),
    Mechanism('demo_replay', 'Démonstrations rejouées',
              "Un scénario DÉCLARÉ par une app (`<app>/demos.py` : cards, étapes), trois lecteurs : la "
              "page réelle (pointeur, légende, transport commun), la nuit par Playwright, la vidéo. Les "
              "cards, déjà traitées, sont au compte `wama_demo` (`prepare_demos`) ; tout compte connecté "
              "les LIT par leur adresse, aucune file ne les montre hors de la page de démonstration, et "
              "rien n'est écrit ni lancé depuis elle (verrou de la page et `DemoReplayMiddleware`)",
              'wama/common/services/demo_replay.py', 'docs/construction/suivi/ROADMAP.md §30.5',
              annexes=('wama/common/services/ui_smoke_demo.py',
                       'wama/common/management/commands/prepare_demos.py',
                       'wama/common/static/common/js/wama-demo.js',
                       'wama/common/static/common/css/wama-demo.css')),
    Mechanism('nightly_tests', 'Tests nocturnes',
              "Registre déclaratif de scénarios + runner sérialisé VRAM-aware "
              "(wired/ui/consistency/suite/model_loaded/output). Le stage `suite` (2026-09-19) fait "
              "entrer LA SUITE DJANGO dans la grille fonctionnelle : un scénario par app ayant des "
              "tests, DÉRIVÉ des apps installées ; verdict lu dans la SORTIE de `manage.py test` "
              "(jamais au code retour, qui sort en 0 sans rien lancer) et rouges NOMMÉS. "
              "DEUX comptes de test déclaratifs : le standard (rôles métier, SANS tier dev — c'est "
              "LUI que la matrice de droits mesure) et `get_test_dev_user` pour les surfaces "
              "dev-gated (jumelles de bac à sable), routé par `ui_smoke._test_session_key(app)` "
              "— sans lui les 11 scénarios d'une jumelle skippent (mesuré 2026-08-30). "
              "Le registre se REMPLIT AU PREMIER USAGE (2026-10-20) : une app déclare son "
              "enregistreur dans son `ready()` (`add_registrar`, chemin `module:fonction`) au lieu "
              "de l'exécuter — l'enregistrement chargeait toute la configuration d'URL (et torch) "
              "dans chaque processus Django",
              'wama/common/services/nightly_tests.py', 'docs/construction/suivi/journal/2026-06.md §Tests fonctionnels nocturnes',
              annexes=('wama/common/services/ui_smoke.py',
                       # Familles de scénarios sorties d'`ui_smoke.py` (5 300 lignes) : leurs
                       # registreurs sont appelés par `register_examples` (2026-09-13 / 09-14 /
                       # 09-18). ⚠ Une famille neuve se RATTACHE ici, jamais en `Mechanism` à
                       # elle : un fichier appartient à UN seul mécanisme (décision du 15/09),
                       # et un module de scénarios non rattaché ressort en « non rattaché » —
                       # c'est ainsi que `ui_smoke_states.py` a été repéré le jour même.
                       'wama/common/services/ui_smoke_matching.py',
                       'wama/common/services/ui_smoke_menus.py',
                       'wama/common/services/ui_smoke_states.py',
                       'wama/common/services/ui_smoke_panel.py',
                       'wama/common/services/ui_smoke_preview.py',
                       'wama/common/services/ui_smoke_surfaces.py',
                       'wama/common/services/rights_matrix.py',
                       'wama/common/nightly_scenarios.py',
                       'wama/common/nightly_suite.py')),
    Mechanism('filemanager_importers', "Import « Envoyer vers » (registre + dérivation jumelles)",
              "Le registre `IMPORTERS` EST le dispatch ET la source du résolveur SERVEUR "
              "« Envoyer vers » (`common/services/send_to.py` — cards ET arbre de fichiers depuis "
              "le 2026-09-14, qui calculait avant ses destinations chez le client ; une seule "
              "liste — plus d'app offerte-puis-refusée) ; une JUMELLE de bac à sable n'y écrit "
              "jamais sa ligne : son importeur est DÉRIVÉ de sa source (`importer_for`, via "
              "`generated_from` + paramètre `app_label` — re-ciblé sur SES tables, jamais celles "
              "de la source), et la CONSOLIDATION en lots de l'import groupé suit la même voie "
              "(2026-08-30/31, constats Fabien : jumelle absente du menu, puis cards unitaires). "
              "⏳ avatarizer/composer sans importeur : leur fichier est une RÉFÉRENCE — attend le "
              "contrat d'import PAR RÔLE (CARD_DESIGN §11.8)",
              'wama/filemanager/views.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §S2bis',
              symbol='importer_for',
              annexes=('wama/filemanager/tests.py',)),
    Mechanism('remote_mounts', 'Dossiers connectés distants (rclone)',
              "Monte un stockage distant comme un dossier du filemanager : nuage WebDAV, partage "
              "réseau SMB, Google Drive, OneDrive — chacun DÉCLARÉ comme type de stockage "
              "(champs saisis, connexion par le navigateur), la nature de ses options lue dans "
              "rclone. Secret chiffré passé par l'environnement, proxy de la source, accès "
              "vérifié avant montage, remontage au redémarrage, révocation au retrait "
              "(2026-10-10/11). Le montage du noyau (cifs) ne reste que le repli sans rclone",
              'wama/filemanager/remote_mounts.py', 'docs/construction/suivi/ROADMAP.md'),
    Mechanism('user_file_search', "Retrouver un fichier de l'utilisateur, dossiers connectés compris",
              "Recherche PAR NOM (casse et accents ignorés) dans ce que l'arbre du gestionnaire "
              "montre — temporaires, entrées et sorties de chaque app LUES à `_app_folders_config`, "
              "dossiers connectés résolus par `resolve_mount_path` : aucune liste de dossiers. "
              "Bornée par racine (temps, entrées) et une racine tronquée est DITE (`incomplete`). "
              "Porte aussi `mounted_file` : `designate` et les outils acceptent `mounts/…`, COPIÉ "
              "à l'entrée d'une app, jamais déplacé (2026-10-11, outil `find_user_files`). Le MÊME "
              "périmètre se LIT : `locations` nomme les dossiers de l'arbre, `list_folder` en lit "
              "un par le même parcours borné (2026-11-16, outil `list_user_files`). Depuis le 2026-12-28 "
              "la médiathèque du compte y est aussi, par le nom de ses assets. L'ancienne "
              "route de recherche du gestionnaire (`api_search`, 25 dossiers écrits à la main, sans "
              "les dossiers connectés), sans appelant — la page filtre son arbre —, est retirée le "
              "2026-12-16 (R306) ; le nom sert de nouveau depuis le 2026-12-25, sur ce "
              "mécanisme : la recherche du volet y demande ce que l'arbre n'a pas ouvert",
              'wama/common/services/user_files.py',
              'docs/construction/exploitation/MEDIA_STORAGE_TIERING.md',
              annexes=('wama/common/tests/tests_assistant_reach.py',)),
    Mechanism('request_memo', "Mémoire d'une page",
              "Une lecture répétée à l'identique pendant une requête GET n'est faite qu'une fois : "
              "`@memo_per_page` sur le LECTEUR, à son domicile, aucun appelant ne change ; "
              "`file_exists` pour un fichier vu. Ouverte et fermée avec la requête "
              "(`RequestMemoMiddleware`), jamais par une écriture ni une tâche : rien à invalider. "
              "Ce n'est PAS un cache (2026-12-25, une file repose les mêmes questions card par card)",
              'wama/common/utils/request_memo.py', 'docs/construction/ui/WAMA_VOLETS.md',
              annexes=('wama/common/tests/tests_request_memo.py',)),
    Mechanism('cache_entry_writer', "Une écriture à la fois d'une entrée de cache",
              "Une entrée de cache que plusieurs écrivains RELISENT puis RÉÉCRIVENT entière (la mémoire "
              "d'un lancement, les marques des tours d'une discussion) : `one_writer(clé)` les range "
              "— attente bornée (un verrou qui ne vient pas n'arrête jamais l'appelant : l'écriture "
              "se fait sans lui et le journal le dit), verrou à durée, retiré par celui qui le tient "
              "(jeton). Ce n'est PAS un « une seule fois » (`cache.add` d'un drapeau) : ici tous "
              "écrivent, l'un après l'autre (2026-12-26, la règle existait en deux copies)",
              'wama/common/utils/cache_entry.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md'),
    Mechanism('system_monitor', 'Moniteur système',
              "Mesure unifiée CPU/RAM/GPU/disque (WSL + hôte Windows) — barre de ressources, model manager",
              'wama/common/services/system_monitor.py', '',
              annexes=('wama/common/static/common/js/system-stats.js',)),
    Mechanism('tts_service_client', 'Client du service TTS',
              "L'appel POST /tts UNIQUE vers le microservice TTS (payload contractuel, 503 "
              "« loading » → TTSServiceLoadingError, WAV temporaire ou bytes) ; les POLITIQUES "
              "(retry Celery, chunking, replis) restent aux appelants — extrait 2026-08-28 : "
              "4 exemplaires vivaient dans le dépôt, un seul détectait le 503. Depuis le "
              "2026-10-10 le service ÉCOUTE aussi : `stt_via_service` (POST /stt, Whisper "
              "chaud, conversation vocale de l'assistant) partage le même appel et la même "
              "traduction d'erreurs (`_post`). Le service lui-même (uvicorn :8001) vit à côté "
              "du client depuis le 2026-10-28 (`service.py`, ex-`tts_service.py` à la racine). "
              "Et la voix AU FIL DE L'EAU (2026-10-28) : `tts_stream_via_service` → POST "
              "/tts/stream (PCM 16 bits, `TTSBackend.synthesize_stream`), joué par le canal "
              "commun (`WamaApp.Speech.stream`) ou l'avatar (`WamaAvatar.streamPlayer`) ; UNE "
              "réponse en flux vers le navigateur (`streaming.speech_stream_response`, 2026-12-01) "
              "pour la voix de l'assistant et « Écouter » d'une app de synthèse — vitesse et "
              "hauteur par la fréquence de lecture",
              'wama/common/tts/service_client.py', 'docs/construction/ui/MODES_QUEUE_UX.md §2bis',
              annexes=('wama/common/tts/service.py', 'wama/common/tts/streaming.py',
                       'wama/common/tests/tests_tts_stream.py'),
              depends_on=('service_skeleton',)),
    Mechanism('tts_vocabulary', 'Vocabulaire TTS partagé',
              "Le JEU DE CHOIX unique de la parole synthétique — moteurs, langues, presets de "
              "voix, cartes moteur↔langue — et sa résolution (voix pour une langue, langue "
              "d'une voix). Distinct du client de service : celui-ci TRANSPORTE, celui-là "
              "NOMME. Les deux apps TTS, `accounts` (langue de profil) et l'assistant y "
              "puisent les mêmes libellés",
              'wama/common/tts/constants.py', '',
              annexes=('wama/common/tts/voices.py',)),
    # ⚠ Pas de `symbole` : le repli « feuille » du compteur capturerait tout `from …constants
    # import` du dépôt — vérifié le 2026-08-28, il n'en existe AUCUN autre (`voices.py` est
    # une annexe, donc exclu). Le chiffre est donc honnête tel quel. À reconsidérer le jour où
    # un second `constants.py` apparaît : c'est exactement le piège documenté pour `base.py`.

    )),

    *_domain('Modèles', (
    Mechanism('model_selector', 'Sélection de modèle',
              "Choisit UN modèle : capacités, entrées, priorités, budget VRAM, qualité — parmi "
              "ceux que le compte voit (`user=`, `ROADMAP §29` : sans compte, le système seul)",
              'wama/model_manager/services/model_selector.py', 'docs/construction/ui/INPUT_MODEL_MATCHING.md'),
    Mechanism('auto_model', 'Auto-sélection (« auto » au select)',
              "Valeur « auto » d'un select de modèle : résolution AU LANCEMENT sur le "
              "domaine que le schéma déclare pour ses options (options_query), prévision "
              "affichée sous le select (options_auto) + curseur de QUALITÉ continu 0-100 "
              "(intent_param, poids dans le score de select_model) ; `candidates_with` = le "
              "BESOIN qui filtre avant le classement (capacité = valeur, ex. `scale`=4) ; "
              "`play_drawn_model` = quand le modèle TIRÉ échoue, WAMA joue le suivant et le dit "
              "(2026-12-04 ; jamais pour un modèle que l'utilisateur a choisi) ; "
              "`launch_family` = la famille du lancement, déclarée par l'élément ou trouvée par le "
              "détecteur que le schéma nomme (`detected_by`, 2026-12-07), et `field=` = le select "
              "NOMMÉ dont le tirage lit domaine, affinages et distants (la glu générée)",
              'wama/common/utils/auto_model.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md'),
    Mechanism('model_keys', 'Clé de catalogue ↔ identifiant',
              "UNE lecture de `<source>:<identifiant>` pour tout WAMA : seul le PREMIER segment "
              "est la source, reconnue au vocabulaire `ModelSource` (`ollama:qwen3:4b` → "
              "`qwen3:4b`, là où un `rsplit` rendait `4b`). `catalog_key` est la tolérance "
              "d'ENTRÉE d'une app passée aux clés entières (valeur nue → sa source, `auto` "
              "intact). Née au portage F4b de l'imager (2026-09-29) ; consommée par l'imager, "
              "l'ETA (`make_key`) et `declaration_for`. ⚠ Une douzaine de conversions à la main "
              "vivent encore dans le dépôt (relevé du 29/09) — elles s'y rallient au fil des "
              "portages, pas en passe aveugle. `backend_model_id` (2026-10-07) est l'AUTRE "
              "lecture : l'identifiant qu'un backend déclare dans `SUPPORTED_MODELS` (dernier "
              "segment, règle de `backend_for_model`, écrite quatre fois en ligne jusque-là) — "
              "elle seule sépare de `model_id` une clé à trois segments (`github:owner/repo:tag`). "
              "`resolve_catalog_key` (2026-11-02) ramène une PROVENANCE à la clé de sa ligne "
              "(`huggingface:black-forest-labs/FLUX.1-dev` → `imager:flux-1-dev`) : l'assistant "
              "avait écrit l'une pour l'autre (génération #1163, « aucun backend résolu »)",
              # Pas de `symbol` : `catalog_key` est aussi un nom de VARIABLE locale (composer,
              # enhancer, avatarizer) — compté par symbole, il leur attribuait une adoption fausse.
              # Le repli « feuille » compte l'import du module, qui est la vraie adoption.
              'wama/common/utils/model_keys.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F4b'),
    Mechanism('model_coverage', 'Couverture multi-modèles',
              "Choisit un ENSEMBLE de modèles couvrant des classes (couverture ou spécialisation) ; "
              "depuis le 10/10, `models_per_class` en ajoute plusieurs par classe (rappel d'abord) "
              "et les départage par leur taux manqué MESURÉ quand le lot entier l'est",
              'wama/common/services/model_coverage.py', ''),
    Mechanism('surfaces', 'Surfaces — pages d\'édition composées de briques',
              "Une page d'édition DÉCLARÉE par l'app (emplacements, champs lus, champ écrit et "
              "sa validation, process que l'écriture périme), servie par des vues COMMUNES et "
              "composée de briques UI universelles — déplaçables, redimensionnables (gridstack), "
              "historique commun. 1ʳᵉ surface : la correction des détections de l'anonymizer "
              "(2026-10-10). Registre `ui_bricks` = le catalogue des briques. 2ᵉ (2026-10-13) : "
              "le fond du Writer — un champ FICHIER s'édite comme texte (règles communes), la "
              "surface se déclare au manifeste (facette `surfaces`) et se génère ; refus 409 sur "
              "état périmé et verrou doux pour toutes les surfaces ; la VERSION écoutée d'un média lu "
              "gardée sur la card (`sources_setting`, 2026-10-22) ; brique « Versions » : reprendre "
              "le texte d'une révision GARDÉE, un geste d'édition annulable. 3ᵉ (2026-10-15) : la "
              "partition du composer — champs ALTERNATIFS (sortie de l'un de deux process), "
              "briques `score_view` (gravure abcjs, notes jouées colorées, glisser = transposer) "
              "et `media_transport`, sur l'AXE partagé de la surface (`ctx.axis()`). 2026-10-18 : "
              "chaque surface DÉCLARE son élément témoin (`witness`), sur lequel le nocturne "
              "l'ouvre et capture ses briques — les vignettes du catalogue (`thumbnail`), qui "
              "montre aussi les composants SYSTÈME (domaine `UI_DOMAIN`). 2026-10-21 : disposition "
              "par compte, FIGÉE par défaut pour tous ; deux ZONES (`BrickSlot.zone`) — la grille "
              "et la COLONNE du volet droit, une brique passant de l'une à l'autre. 2026-10-26 : "
              "des briques EMPILÉES en un panneau (affichage seul — le transport, la "
              "ligne de temps et l'écriture fixés ensemble ; depuis le 2026-12-21 une brique "
              "COMPOSÉE, `nests` : un arbre de briques l'une sous l'autre ou côte à côte, sans "
              "limite de niveaux, l'ancienne pile `stacks` relue) et un panneau ÉPINGLÉ à un bord de la "
              "fenêtre (haut, bas, gauche, droite : la page se referme derrière lui), gardés avec "
              "la disposition — `WAMA_VOLETS §3-ter`, scénario `common.surface_stack` ; depuis le "
              "2026-12-21, des briques SUPERPOSÉES en onglets (`tabs`, l'onglet ouvert gardé), un "
              "lâcher sur un titre les y range à la place que montre le trait. 2026-10-28 : "
              "la DISPOSITION sort du noyau en brique commune (`wama-brick-layout.js`), pour que "
              "les pages d'apps la montent sans le noyau d'édition ; tout panneau s'ouvre DANS UNE "
              "AUTRE FENÊTRE (déplacé, pas recréé ; gestes relayés à la page). 2026-11-10 : la "
              "facette `surfaces` d'une app EXISTANTE est EXTRAITE (`builtin/app._surfaces`), ses "
              "crochets `available`/`validate` par CHEMIN POINTÉ — le gabarit importe ceux du commun "
              "et pose un trou de glu pour ceux de l'app ; une disponibilité illisible ferme la page "
              "en le disant, jamais la card (`Surface.can_open`) ; une surface à glu EN ATTENTE "
              "(`Surface.glue_pending`, lu sur le marqueur du trou) est écartée des passages qui "
              "ouvrent les témoins, et dite (`ui_smoke_surfaces.witness_surfaces`). 2026-11-15 : la "
              "page d'édition suit la NATURE de l'élément — une surface se RÉSERVE aux éléments "
              "dont un champ a telle valeur (`Surface.only`, une donnée), la card ne montre que le "
              "✎ de la sienne (`surface_button`) ; l'anonymizer corrige ainsi les détections d'une "
              "VIDÉO (`review_video`) par la brique des zones posée sur l'axe partagé, qui montre "
              "les zones de l'image PRÉSENTÉE (`WamaPreviewOverlay.follow`, la règle de la "
              "visionneuse) — scénario `common.axis_follow` ; retirer ou rétablir un objet DÉTECTÉ "
              "y vaut d'office pour TOUTE LA SÉQUENCE : l'objet est demandé à la route commune "
              "`?only=chain` (`detections.object_chain`, les maillons de l'interpolation), un "
              "retrait par image dans la même couche de corrections, UN cran d'annulation. "
              "2026-11-16 : un objet NON détecté se DÉSIGNE d'un clic (brique `object_tracking` ; "
              "la brique des zones rend le point et dessine les zones proposées — bus `pick`, "
              "`overlay`) : suivi par la boucle `playhead_follow`, proposé, accepté en un cran ou "
              "refusé ; et la brique « Versions » reprend une correction enregistrée. Même jour : "
              "des briques se montent aussi HORS d'une page (`WamaSurface.view`, le contexte de "
              "LECTURE de la page et son montage protégé) — la face « Partition » de la visionneuse "
              "monte la partition et le transport de la page d'édition, plus une copie. "
              "2026-11-18 : dans la colonne du VOLET, une brique suit son contenu jusqu'à la moitié "
              "de la fenêtre, puis défile ; une hauteur réglée à la main y tient (`sized`, gardée "
              "par compte) — Fabien : « seules les briques succinctes s'auto-ajustent ». "
              "2026-11-19 (décision de Fabien du 18/11 : une brique Partition générique, deux "
              "gardées pour comparer) : des versions qui déclarent `origin` et `form` donnent à "
              "`score_view` les choix « Origine » puis « Forme » ; deux vues d'une page partagent "
              "sa valeur éditée — une version qui édite un champ se corrige quand la page l'édite "
              "et se lit sinon (`data/?field=`), la choisir le reprend ; la page sait quel champ "
              "PRINCIPAL l'élément remplit (`data.main`, `ctx.main()`) et ne le montre pas deux "
              "fois ; des outils trop larges passent à la ligne. 2026-12-05 (`WAMA_VOLETS §3-ter` "
              "marches ② et ③) : la PALETTE des briques, ouverte avec la disposition, tirée du "
              "registre — une brique retirée y revient, une brique que la page ne déclare pas s'y "
              "AJOUTE quand la page a ce qu'il lui faut (`Surface.fit` : la nature d'un média lu, "
              "`fits_reads`, ou une page qui édite, `fits_edits`), gardée par sa CLÉ avec la "
              "disposition (`added`), d'un clic ou d'un glisser aux repères de la page ; "
              "l'assistant fait le même geste (`add_page_brick`). 2026-12-15 (`WAMA_VOLETS "
              "§3-ter`, Fabien : « si on fait l'interface, on a les 2 librairies utilisables ») : "
              "l'INTERFACE des moteurs de disposition (`wama-layout.js`) — gridstack et dockview "
              "(maquette, `?layout=dock`) derrière le même contrat ; chacun se DÉCRIT dans le "
              "vocabulaire de WAMA (`describe` : côte à côte, l'un sous l'autre, superposé, imbriqué), "
              "qu'une garde lit au lieu de l'intérieur d'une librairie ; puis tout ce qui ne dépend "
              "pas de la grille y passe (15→16/12) — les bords d'épinglage (`edges`), le glisser et la "
              "brique imbriquée (`nests`), les autres fenêtres (`windows`, `popup`) — et la règle "
              "des gestes par brique (`GATES`, `allows`, `limitsOf` : `UIBrick.removable` / "
              "`movable`, `brick_limits`), ainsi que `resizable` et "
               "`dockable` depuis le 2026-12-24, et ce que la PAGE laisse faire (rien, "
               "redimensionner, déplacer, tout : `ARRANGE_LEVELS`, `NEEDS`, `may` ; cadenas fermé, on "
               "redimensionne, `wama-edge-grip.js` sur une page jamais disposée) : un moteur n'écrit plus que son placement. 2026-12-19→20 "
              "(`WAMA_VOLETS §3-ter`, marches ① et ②, décisions de Fabien) : la HAUTEUR par nature "
              "(`UIBrick.height` content / fill / scroll, `brick_height` ; `follows`, `fitLimit` : au "
              "centre, la hauteur que donne la page tient pour une `scroll` et sert de PLANCHER à une "
              "`content`, `floorOf`), le MAGNÉTISME des frontières jointes "
              "(`joints`, Maj décolle : `DETACH_KEY`), l'INSERTION d'une brique lâchée sur une "
              "frontière jointe (`seams`, `insertAt`, cible de dépôt `seam`), la RÉDUCTION EN BANDE "
              "sous la taille minimale (`reduces` / `bandsOf` en hauteur, `narrows` en largeur, titre "
              "à la verticale, la croix gardée), et la "
              "grille du centre en 48 colonnes : une place qui ne dit pas son unité est en douzièmes "
              "(`grid_factor`, `LEGACY_GRID_COLUMNS`, `inColumns`), en rangées de 11,5 px : une place "
              "qui ne dit pas sa rangée est en rangées de 46 px (`row_factor`, `ROW_HEIGHT`, `inRows`), "
              "le minimum de la bande en px (`MIN_SIZE`) ; un manifeste ne porte que ce que "
              "l'emplacement déclare (`SLOT_FIELDS`). 2026-12-23 : les gestes qui ne dépendent d'aucun "
              "moteur vivent dans l'interface (`WamaLayout.arranging`) ; l'assistant les joue sans ouvrir "
              "la page (`arrange_page_brick` → `volet.arrange_brick`), par un moteur sans écran lu sous "
              "V8 (`wama-layout-headless.js`, `common/utils/layout_engine.py`)",
              'wama/common/surfaces.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b',
              annexes=('wama/common/surface_views.py',
                       'wama/common/templates/common/surface.html',
                       'wama/common/static/common/js/surfaces/wama-surface.js',
                       'wama/common/static/common/js/wama-layout.js',
                       'wama/common/static/common/js/wama-brick-layout.js',
                       'wama/common/static/common/js/wama-edge-grip.js',
                       'wama/common/static/common/js/wama-layout-headless.js',
                       'wama/common/utils/layout_engine.py',
                       'wama/common/static/common/js/wama-dock-layout.js',
                       'wama/common/static/common/js/wama-brick-palette.js',
                       'wama/common/static/common/js/wama-detections.js',
                       'wama/common/static/common/js/wama-score.js',
                       # Graver, lire le temps, allumer les notes — la brique partition (que la
                       # face « Partition » de la visionneuse monte, 2026-11-16).
                       'wama/common/static/common/js/wama-score-player.js',
                       'wama/common/manifests/codegen/surfaces_gen.py',
                       'wama/common/tests/tests_surfaces.py'),
              depends_on=('media_axis',)),
    Mechanism('document_layout', 'Mise en forme AJUSTÉE d\'un document (fond en sections)',
              "Le fond Markdown découpé en sections (règle de la brique `text_sections`, tenue sous "
              "V8), un PLAN d'après la part de mots changés par section (`text_metrics`) : un bout "
              "de phrase se remplace dans la forme sans modèle, une section très modifiée se remet "
              "en forme seule, une structure qui change refait tout. Base = les fichiers de "
              "révision GARDÉS + la photo de ce que le process surveille (`ctx.previous_snapshot`) ; "
              "repères `data-wama-section` ; réponse de modèle sans « ```html », avec son charset. "
              "Montrée au rôle `codegen` pour le process qu'une surface rejoue (2026-10-13)",
              'wama/common/utils/document_sections.py', 'docs/construction/suivi/ROADMAP.md §21.5',
              annexes=('wama/common/tests/tests_document_sections.py',)),
    Mechanism('detection_ensemble', 'Détection par un ensemble de modèles',
              "L'UNION des documents `detections` de plusieurs détecteurs, quelle que soit leur "
              "famille (2026-10-10) : les modèles ultralytics ensemble par `Anonymize`, chacun des "
              "autres par SON backend (porte `backend_instance_for_key`). Un détecteur image par "
              "image n'écrit que `detect_frames` : la boucle sur le média est commune "
              "(`FrameDetectionBackend` — SAM3, EgoBlur, RT-DETR). Consommé par l'anonymizer et "
              "par le banc de rappel (`bench --task detect-recall`), qui mesure par le MÊME chemin. "
              "L'union (`union_of_versions`, suivi commun compris) est la sous-fonction de FUSION du "
              "type « détections » (2026-12-21, inscrite par `common/apps.py`) : l'ensemble la tire du "
              "registre, comme l'étape « Meilleure version » pour les variations d'un média",
              'wama/common/services/detection_ensemble.py', 'docs/construction/ia/WAMA_QUALITE.md',
              annexes=('wama/common/backends/detection_base.py',
                       'wama/common/tests/tests_detection_ensemble.py'),
              depends_on=('detections_document',)),
    Mechanism('pii_detection', 'Détection des DONNÉES PERSONNELLES d\'un texte (contrat)',
              "Le contrat de la tâche `pii-detection` (2026-10-28) — `detect_entities(text, "
              "language)` rend des passages {start, end, entity, score} au VOCABULAIRE COMMUN "
              "(`privacy.entities` : clés de Presidio + identifiants français, libellé "
              "d'occultation entre crochets dans la langue du texte). Écrit AVANT les détecteurs ; "
              "LIANT dans `TASK_CONTRACTS` ; essayé par le smoke `PIIDetectionBackend`. Chaque "
              "détecteur entre dans l'union que Presidio orchestre (`common/privacy`) par un "
              "adaptateur — ROADMAP §16.4bis",
              'wama/common/backends/pii_detection_base.py',
              'docs/construction/suivi/ROADMAP.md §16.4bis',
              annexes=('wama/common/privacy/__init__.py',
                       'wama/common/privacy/entities.py',
                       'wama/common/backends/bardsai_pii_backend.py',
                       'wama/common/backends/gliner2_pii_backend.py',
                       'wama/common/tests/tests_pii_detection_contract.py')),
    Mechanism('privacy', 'Confidentialité — détecter puis OCCULTER les données personnelles',
              "La brique commune (2026-10-28, ROADMAP §16.4bis) : Presidio ORCHESTRE une union de "
              "détecteurs — ses motifs à chiffre de contrôle, les identifiants français (NIR clé 97, "
              "SIREN/SIRET Luhn) et chaque modèle `pii-detection` INSTALLÉ qui couvre la langue du "
              "texte, par son backend (adaptateur `BackendRecognizer`, porte commune) ; moteur de "
              "langue SANS modèle (`spacy.blank`), adresses validées hors ligne. Rend un document "
              "`detections` en forme TEXTE (`span`), corrigeable par l'humain ; occulte par libellé "
              "entre crochets dans la langue du texte. Un détecteur qui ne se charge pas est NOMMÉ "
              "(`unavailable`). Service uvicorn 127.0.0.1:8003 dans le paquet, client qui retombe "
              "sur le moteur en process service éteint et REFUSE sur délai (jamais « rien trouvé »). "
              "PRÉCHAUFFÉ à son démarrage (2026-11-02 : 3 min à froid, au-delà du délai du client) — "
              "« loading » et 503 jusque-là (`PrivacyServiceLoading`) : une tâche ATTEND "
              "(`ServiceNotReady`), la porte refuse ; un détecteur se charge une fois "
              "(`PIIDetectionBackend.ensure_loaded`), `USE_TF=0` à l'amorce. "
              "LA PORTE avant un modèle distant (`gate`, 2026-10-28) : par niveau d'hébergement, le "
              "geste choisi au profil (`cloud_privacy`) — pseudonymiser de façon réversible par "
              "défaut chez un cloud commercial, valeurs remises dans la réponse et dans le flux ; "
              "détection impossible ⇒ rien ne part. Branchée sur `chat_with_source` et l'abonnement "
              "Claude Code. Domaine document de l'Anonymizer (2026-11-02) : `detect_file` / "
              "`occult_file` sur la couche texte, lignes de l'étape OCR comprises (`ocr=`, le même "
              "aux deux). Consommateur prévu : la mémoire",
              'wama/common/privacy/engine.py',
              'docs/construction/suivi/ROADMAP.md §16.4bis',
              annexes=('wama/common/privacy/recognizers.py',
                       'wama/common/privacy/service.py',
                       'wama/common/privacy/service_client.py',
                       'wama/common/privacy/gate.py',
                       'wama/common/tests/tests_privacy.py',
                       'wama/common/tests/tests_privacy_gate.py'),
              depends_on=('pii_detection', 'detections_document', 'external_sources',
                          'document_text', 'service_skeleton')),
    Mechanism('tensorflow_service', 'Service TensorFlow — les modèles TensorFlow, seuls sur la carte',
              "Délimité par son MOTEUR (2026-11-09, décisions de Fabien, `WAMA_MANIFEST_SPEC §7.1`) : "
              "TensorFlow ne rend sa mémoire de carte qu'à la fin de son processus et ne cohabite pas "
              "avec PyTorch. Service uvicorn 127.0.0.1:8004 (`--workers 1`), aucun PyTorch dedans, seul "
              "lieu où TensorFlow voit la carte (`runtime` : préchargement du nvJitLink de la roue, "
              "`use_the_card`). LIBÉRER, C'EST S'ARRÊTER : son `Tenant` rend ses lignes au registre et "
              "sort quand le gouverneur demande la carte ; la surveillance des workers, ÉTENDUE aux "
              "services (`worker_watchdog.sh`, `supervise_one`), le relance à la demande du premier "
              "appelant (`service_supervision`, drapeaux dans `logs/`) et hors budget. REPLI, service "
              "éteint, en démarrage ou sans place : le même moteur chez l'appelant, TensorFlow tenu "
              "HORS de la carte (`service_client`). Préchauffe l'expression seule. Premiers occupants, "
              "contrat `face-analysis` SANS ÉTAT : DeepFace (une classe par poids), FER (poids dans sa "
              "roue, `BUNDLED_WEIGHTS`) ; le lissage du flux reste à `EmotionRecognizer`. Mesure à la "
              "carte (`NO_TORCH_IN_PROCESS`), jamais par l'allocateur de torch. Frontière tenue par "
              "AST : seules trois portes importent une librairie TensorFlow",
              'wama/common/tensorflow_service/service.py',
              'docs/construction/architecture/WAMA_MANIFEST_SPEC.md §7.1',
              annexes=('wama/common/tensorflow_service/runtime.py',
                       'wama/common/tensorflow_service/engine.py',
                       'wama/common/tensorflow_service/service_client.py',
                       'wama/common/backends/face_analysis_base.py',
                       'wama/common/backends/tensorflow_base.py',
                       'wama/common/backends/deepface_backend.py',
                       'wama/common/backends/fer_backend.py',
                       'wama/common/tests/tests_tensorflow_service.py'),
              depends_on=('resource_governor', 'backend_contract', 'external_sources',
                          'service_supervision', 'service_skeleton')),
    Mechanism('service_supervision', 'Services uvicorn — voir, lancer, arrêter',
              "Le volet droit du model manager et l'outil `control_service` montrent l'état des services "
              "(leur `/health`, leurs drapeaux) et déposent un ORDRE dans `logs/` ; le serveur web ne "
              "touche à aucun processus. La surveillance (`supervise_one`) l'exécute avec les fonctions "
              "et l'environnement du démarrage, hors budget et sans rapport. Arrêté à la main, un "
              "service le reste jusqu'à un « Lancer » ou au prochain démarrage de WAMA. La section "
              "`WAMA_SERVICES_AT_START` des scripts `start_wama` décide (décision de Fabien, "
              "2026-11-10) : dans la liste, il démarre avec WAMA et il est relancé s'il tombe ; hors de "
              "la liste, il démarre au premier appelant qui le trouve éteint. Sans surveillance vivante "
              "(signe de vie dans `logs/`), aucun ordre n'est accepté. RELANCER (2026-11-11, "
              "administrateur seul) : un worker Celery à chaud, le serveur web (`HUP` à gunicorn), "
              "WAMA entier (`WAMA_START_SCRIPT`) — ce qui coupe un travail demande le mot de passe WAMA "
              "(`needs_password`, fenêtre de session), jamais le mot de passe système. Depuis le "
              "2026-11-14 ces relances (et celles de tous les workers, de la passerelle et des "
              "serveurs MCP, `WAMA_COMPANIONS`) se font à la page « Exploitation » (`operations`) ; "
              "la page des modèles ne garde que les services",
              'wama/common/utils/service_supervision.py',
              'docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md',
              annexes=('scripts/wama_services.sh', 'scripts/worker_watchdog.sh',
                       'wama/common/tests/tests_service_control.py'),
              depends_on=('external_sources',)),
    Mechanism('service_jobs', "Contrat LONG d'un service — soumettre, sonder, arrêter",
              "Multi-venv (2026-12-06, avis du concile du 2026-11-11) : un traitement de minutes dans "
              "le service d'un autre environnement n'est jamais une requête qui dure. Côté service, "
              "`JobBoard.mount` pose `POST /jobs`, `GET /jobs/<id>`, `DELETE /jobs/<id>` ; les "
              "travaux passent un à la fois, dans l'ordre, et `job.progress` lève `JobCancelled` "
              "après ⏹. Côté worker, `run_job` est `run_child` à travers le réseau : la sonde appelle "
              "la progression de la glu, et toute sortie anticipée (⏹, délai, limite de durée) arrête "
              "le travail côté service ; service éteint → demandé à la surveillance, la tâche attend "
              "(`ServiceNotReady`) ; service tombé pendant le travail → `JobLost`. Charge utile et "
              "résultat en JSON, les fichiers par leur chemin. Premier occupant : l'exécuteur "
              "multi-venv (`environment_runner`, 2026-12-07)",
              'wama/common/services/service_jobs.py',
              'docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md',
              annexes=('wama/common/tests/tests_service_jobs.py',),
              depends_on=('service_supervision', 'external_sources', 'process_control',
                          'service_skeleton')),
    Mechanism('service_skeleton', "Services — squelette serveur et appel client COMMUNS",
              "Demande de Fabien, 2026-12-19 : « que tous les services aient un fonctionnement le plus "
              "proche et commun possible ». Côté SERVICE, `ServiceState` porte ce que six services "
              "recopiaient : journal, amorce Django (`setup_django`), état prêt / en chargement / état "
              "propre (`stopping`, `misplaced`), `/health` de forme commune, 503 commun "
              "(`{status, message}`), « occupé » compté ET dit au gouverneur (`mark_busy`), "
              "démarrage (préchauffage en tâche de fond, puis tenant écouté et réservations gardées "
              "vivantes — confidentialité et TensorFlow, qui tiennent des poids, les laissaient "
              "expirer au bout d'une heure). Un service n'écrit plus que "
              "le sien : son préchauffage, son tenant (aucun pour des poids à l'Ollama hôte, que le "
              "gouverneur décharge lui-même ; celui du contrat ; ou le sien : la voix restaure, "
              "TensorFlow s'arrête). Côté CLIENT, `call_service` : adresse et proxy du registre des "
              "sources, service éteint DEMANDÉ à la surveillance, une famille d'issues "
              "(`ServiceAbsent`, `ServiceLoading`, `ServiceTimeout`, `ServiceFailed`), et AUCUN service "
              "atteint depuis un processus de tests (`simulated_services` pour un test qui les simule). "
              "La politique de chaque client reste la sienne, déclarée chez lui : moteur sur place, "
              "erreur, tâche qui attend. Tenu par `TheDeclarationsHoldTogetherTest`, dérivé des "
              "services déclarés",
              'wama/common/services/service_app.py',
              'docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md',
              annexes=('wama/common/services/service_calls.py',),
              depends_on=('service_supervision', 'external_sources', 'resource_governor',
                          'runtime_side')),
    Mechanism('environment_runner', "Exécuteur multi-venv — la glu dans le service de l'environnement de son modèle",
              "Multi-venv, marche 7 (2026-12-07). L'environnement d'un modèle se DÉRIVE "
              "(`model_environments` : le premier environnement d'exécution, la référence d'abord, "
              "qui porte les `REQUIRED_PACKAGES` de son backend et, quand son moteur est la "
              "librairie dont son snapshot nomme les classes, l'une d'elles — aligné sur les "
              "modèles, rien ne se déclare sur un backend) ; les modèles d'un environnement "
              "(`environment_models`) font sa pile et la sonde de sa construction ; un modèle que "
              "rien ne porte encore va dans l'environnement déclaré, pas encore construit, qui "
              "porte une librairie de son backend (`awaited_environment`) : il y attend la "
              "construction en cours, sinon échoue en le disant et les ADMINISTRATEURS sont "
              "prévenus, notification et e-mail (`_announce_unbuilt`, décision de Fabien du "
              "2026-12-08 : construire reste leur geste). Quand ce n'est pas celui du processus "
              "(`model_environment`), le squelette des tâches "
              "garde tout ce qui ORDONNANCE (file, attente de la carte, tâche déclarée au gouverneur, "
              "lignes, re-livraison, durée max — un chargement fait là-bas lui est relayé, "
              "`Job.load_s`) et envoie seulement la GLU du process qui emploie le "
              "modèle de la card au service de cet environnement (`run_glue`, par le contrat long), "
              "avec son contexte reconstruit (lancement, photo, mémoire) ; sa progression est "
              "rejouée par le worker (part de barre, écriture de l'app) ; ⏹ et la relance de "
              "l'élément l'arrêtent, une attente là-bas (ou un environnement en construction) est "
              "une attente ici. Conditions d'une app : passer `model_key` au squelette, ne rien "
              "garder du lancement dans la mémoire du processus (`ctx.remember`), ou l'oublier par "
              "`glue.forget(pk)`, que le service appelle après la glu, même en échec. Le service "
              "(`common/environment_service/service.py`, un module pour tous) fait `django.setup()` : "
              "même base, même cache, même gouverneur ; il est tenant de ses modèles et sert leur "
              "`SERVED_BY` dérivé. Sa clé, son port et sa source se dérivent de `WAMA_ENVIRONMENTS` "
              "(bash et Python, aucune liste de plus). La porte commune refuse d'instancier le "
              "backend d'un modèle hors d'un environnement qui le porte (`IsolatedElsewhere`)",
              'wama/common/services/environment_runner.py',
              'docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md',
              annexes=('wama/common/environment_service/service.py',
                       'wama/common/environment_service/__init__.py'),
              depends_on=('service_jobs', 'service_supervision', 'external_sources', 'task_skeleton',
                          'backend_contract', 'resource_governor', 'model_readiness')),
    Mechanism('operations', 'Exploitation — relancer, contrôler, depuis WAMA',
              "La page « Exploitation » (`common:operations`, administrateurs) rassemble ce qui fait "
              "TOURNER WAMA et ce qui le CONTRÔLE (2026-11-14, `ROADMAP §31.1`) : les processus à "
              "relancer (`service_supervision.processes_overview`, brique `wama-processes.js` — sortis "
              "de la page des modèles), les OPÉRATIONS déclarées (`OPERATIONS` : une commande de "
              "`manage.py` aux arguments FIGÉS, au plus un argument libre borné par une expression "
              "régulière — contrôles de la doc, des manifestes, de la conformité, test ciblé, et gestes "
              "d'exploitation comme le remontage des dossiers connectés de tous les comptes, "
              "`remount_shares`, 2026-12-16) et les "
              "derniers rapports nocturnes (`nightly_tests.recent_reports`). La page n'exécute rien : "
              "une opération est une tâche de fond du serveur de développement (`dev_run_operation`, "
              "que l'assistant appelle aussi), relayée par `mcp_client` — le serveur web n'importe "
              "jamais les outils de développement",
              'wama/common/operations.py', 'docs/construction/suivi/ROADMAP.md §31.1',
              annexes=('wama/common/static/common/js/wama-processes.js',
                       'wama/common/static/common/js/wama-operations.js',
                       'wama/common/templates/common/operations.html',
                       'wama/common/tests/tests_operations.py'),
              depends_on=('service_supervision', 'nightly_tests')),
    Mechanism('supervision', 'Supervision — ce qui attend une décision, lu en un endroit',
              "Registre DÉCLARATIF, sans table (décision de Fabien, 2026-12-02, `ROADMAP §29` 6c) : "
              "chaque domaine déclare une fois ce qui attend chez lui (`PendingKind` : comment le "
              "lire, à quelle VITESSE il se tranche, par quel geste EXISTANT) depuis son `ready()` — "
              "le substrat (`supervision_builtin` : promotion, demande d'accès, partage proposé, "
              "souvenirs, sorties de rôle), la gestion des modèles, les comptes ; le registre n'en "
              "nomme aucun. `waiting(user)` relit les magasins, `decide` délègue au geste du "
              "domaine. Quatre vitesses : d'un mot, après inspection (ligne non décidable sans lien "
              "d'inspection), sur sa page, au terminal (vue avec sa commande, jamais appliquée). "
              "Lu par la section « Supervision » de la page Exploitation (`_supervision.html`, "
              "`wama-supervision.js`) et par l'assistant (`list_pending_decisions`, "
              "`decide_pending`). À côté de `_proposals_queue.html`, la file d'UN registre avec son "
              "plan déplié. Depuis le 2026-12-10 (`ROUTE §10.8`, S1), l'ÉTAT DES LIEUX des process "
              "l'englobe (`process_supervision.overview`, sans magasin) : les fins en échec "
              "notifiées, CLASSÉES (passagère par la règle de `network_retry`, étape refusée, à "
              "lire) avec le geste proposé ; ce qui tourne (familles suivies qui déclarent "
              "`running`, lignes `ProcessRun`, tâches de développement) ; le CODE SERVI (chaque "
              "processus Django note son démarrage, un commit de code depuis le désigne à "
              "relancer). Lu par la même section et par l'outil `get_supervision_state`",
              'wama/common/supervision.py', 'docs/construction/suivi/ROADMAP.md §29',
              annexes=('wama/common/supervision_builtin.py',
                       'wama/common/services/process_supervision.py',
                       'wama/model_manager/supervision.py',
                       'wama/accounts/supervision.py',
                       'wama/common/templates/common/_supervision.html',
                       'wama/common/static/common/js/wama-supervision.js',
                       'wama/common/tests/tests_supervision.py'),
              depends_on=('operations',)),
    Mechanism('document_text', 'Couche TEXTE d\'un document — lire, réécrire sur place',
              "Lire les passages d'un document (segments : page d'un PDF natif, paragraphe `w:p` "
              "d'un DOCX — corps, tableaux, zones de texte, en-têtes, pieds, commentaires, notes —, "
              "TXT entier) puis les RÉÉCRIRE SUR PLACE en conservant tout le reste (2026-10-28) : "
              "PDF par caviardage réel (`apply_redactions`, texte supprimé, métadonnées effacées, "
              "fichier réécrit en entier), DOCX au niveau du XML (premier morceau touché, "
              "suppressions du suivi des modifications retirées), TXT dans son encodage. Commune à "
              "l'occultation de `privacy` (Anonymizer, domaine document) et au Translator (traduire "
              "en gardant la forme). Unité `block` (2026-10-29) : un PDF par blocs, chacun réécrit "
              "dans le style qui y domine (famille, gras, italique, taille, couleur, interlignage, "
              "alignement, sens d'écriture), agrandi dans la place libre avant d'être réduit ; un "
              "tableau, cellule par cellule ; une figure (zone `picture` de `pymupdf-layout`), "
              "étiquette par étiquette. `markup=True` : des balises `<tN>` rendent à chaque "
              "passage d'un paragraphe ou d'un bloc SA mise en forme. Page SANS couche texte "
              "(2026-10-29) : `pages_without_text` la dit (test commun, aussi celui du Reader), "
              "`read_pages_without_text` la fait lire par un OCR qui rend la place du texte "
              "(`OCRBackend.read_lines`, passé en argument) ; `ocr=` en fait des paragraphes "
              "réécrits comme les autres, pixels du scan effacés dessous. Images BITMAP d'une page "
              "native (2026-10-30) : `raster_figures`, `native_figures` (celles à lire, page par page "
              "— la lecture commune de la sonde et de l'étape OCR), `read_figure_text` (les pixels de l'image, "
              "étiquettes par leurs mots, le dessin écarté) → `figure_lines`, réécrites de même. "
              "Par PAGE aussi (2026-11-02, l'unité qui anonymise) : les lignes de l'OCR suivent le "
              "texte natif de leur page (`OCR_JOIN`), un passage qui s'y trouve est caviardé dans ses "
              "boîtes de MOTS, pixels effacés — le reste du scan intact. "
              "Deux passages balisés que la traduction inverse : un CLONE du morceau d'origine "
              "(DOCX). LECTURE ENTIÈRE (2026-12-01) : `read_text`, le SEUL lecteur du texte d'un "
              "document versé (synthesizer, avatarizer, describer, fichiers de lot, RAG et "
              "références, aperçu, charte du Profil, transcription externe — quatre lecteurs le "
              "faisaient, deux par PyPDF2 ; et depuis le 2026-12-15 le document déposé sur la "
              "cellule de SAISIE de toute card, consigne ou contenu pris en saisie seule, par "
              "`common:document_text` — ex-`avatarizer:extract_text`, R300) : formats "
              "`READABLE_EXTS` (la couche, CSV brut, HTML par `url_ingest`), DOCX = son CONTENU "
              "(corps, tableaux et zones de texte — lues une fois — compris, notes, tabulations et "
              "sauts de ligne ; ni en-têtes, ni pieds, ni commentaires), PDF = texte natif par page, "
              "titres en lettres espacées recollés (`_rejoin_spaced`, borné aux lignes qui portent "
              "leurs propres espaces), sans toucher aux segments ; `read_pdf_pages`, la même lecture "
              "page par page (extraction directe du reader, PDF → texte du converter). Le Writer "
              "reste le geste de qui veut REVOIR la mise en forme — ROADMAP §10.B, §16.4bis, "
              "vision §5.4, INPUT_MODEL_MATCHING §6.13",
              'wama/common/utils/document_text.py',
              'docs/construction/suivi/ROADMAP.md §16.4bis',
              annexes=('wama/common/tests/tests_document_text.py',)),
    Mechanism('model_quality', 'Indice de qualité a priori',
              "Ordonne les modèles autrement que par la taille (params totaux — un MoE vaut ses totaux, MESURÉ par "
              "le calibrage sur les notes sourcées, `characteristics_calibration`, 2026-12-23 —, contexte, quantif.) ; "
              "la FICHE STRUCTURELLE d'un modèle se lit par `structural_fiche`. "
              "DÉFAUTS MESURÉS (2026-10-28) : une mesure sans référence qui prend un modèle en défaut (même entrée, "
              "mêmes réglages qu'un autre modèle) le PROPOSE (`propose_defect`), un administrateur valide, le défaut vit "
              "sur la ligne du catalogue (manifeste `model`, `quality.defect`) — GRISÉ au select avec sa raison et sorti "
              "du tirage automatique, comme un modèle sans backend",
              'wama/model_manager/services/model_quality.py', ''),
    Mechanism('benchmark_sync', 'Benchmark tiers confronté',
              "Étage 2 qualité (a priori < benchmark < mesure) : AA + Elo Arena (texte, image, vidéo, VISION, document) + Open ASR (WER, sens 'bas') + MTEB (embeddings, jeu FRANÇAIS déclaré) appariés au catalogue, prospection incluse. "
              "Depuis le 10/10 : la MUSIQUE d'AA (chansons, instrumental) et les CLASSEMENTS des "
              "jeux de référence officiels du Hub (olmOCR-Bench, MDPBench, Real5-OmniDocBench, "
              "ParseBench — valeurs déclarées, `provenance` par entrée) ; appariement par DÉPÔT "
              "exact avant la famille + version ; `provenance` (indépendant / vérifié / "
              "auto-déclaré) et `matched_by` écrits avec chaque banc, rang centile réservé aux "
              "bancs indépendants ; banc mis en file À L'INSTALLATION (`queue_benchmarks`), "
              "synchro chaque nuit, cache disque des sources. Depuis le 2026-12-20 (M8) : la NATURE "
              "et l'UNITÉ déclarées par source, et l'INDICE UNIFIÉ (`unified_index` : notes brutes "
              "INDÉPENDANTES reliées par les modèles communs, capacité par modèle sur un ancrage "
              "figé et versionné, bancs qui ne collent pas signalés, familles instables écartées), "
              "écrit par la synchro dans chaque banc apparié et lu par l'étage `unified` du tirage",
              'wama/model_manager/services/benchmark_sync.py', 'docs/construction/ia/WAMA_QUALITE.md',
              annexes=('wama/model_manager/management/commands/sync_benchmarks.py',
                       'wama/model_manager/services/unified_index.py',
                       'wama/model_manager/management/commands/unified_index.py')),
    Mechanism('internal_quality', 'Mesure interne des modèles',
              "Étage 3 qualité : ce que WAMA a MESURÉ elle-même contre une référence humaine "
              "(`ResultEvaluation`), agrégé par modèle — taux de CORPUS, échelle nommée "
              "`internal_<métrique>_<protocole>`, sens, rang parmi les modèles mesurés sur les "
              "MÊMES références, accumulation dite. RABATTUE À LA LECTURE (jamais écrite au "
              "catalogue, `sync_benchmarks` ne peut pas l'effacer) ; premier étage du tri depuis "
              "Q3 (2026-10-14, `model_selector._internal_values`). Depuis le 2026-12-01, deux "
              "modèles se comparent ITEM par ITEM (`indistinguishable_pairs`, bootstrap apparié de "
              "`wama_data.functions.uncertainty`) : de deux modèles indiscernables, le moins "
              "coûteux est tiré (`model_selector._without_costlier_twins`). Une mesure dit la "
              "capacité qu'elle départage (`requirement`, 2026-12-01) : de plusieurs mesures d'un "
              "lot, celle de l'EXIGENCE du tirage compte (les mètres d'une profondeur, l'ordre sinon). "
              "Depuis le 2026-12-27, la note d'un modèle sert au MÊME modèle servi ailleurs "
              "(`_with_shared_notes`, `note_of`, `measured_on`), qui ne se remesure que par choix explicite "
              "(`model_evaluation.measured_elsewhere`, `--remeasure`) ; `distinct_models` compte les modèles, "
              "pas les clés",
              'wama/model_manager/services/internal_quality.py', 'docs/construction/ia/WAMA_QUALITE.md',
              annexes=('wama/model_manager/tests/tests_internal_quality.py',),
              depends_on=('result_evaluation',)),
    Mechanism('engine_tuning', "Réglages d'un moteur, trouvés seuls",
              "Un réglage NUMÉRIQUE et BORNÉ d'un moteur (la durée d'un passage d'audio) se DÉCLARE une fois, "
              "pour toute une tâche (`register_tuning` : ses échelons, son banc, comment on le mesure, ce qui le "
              "rend sans objet), et se trouve par modèle : point de départ déclaré, montée puis descente, abandon "
              "d'un essai perdu d'avance, changement seulement si le gain est sûr (intervalle apparié), le plus "
              "petit entre égaux. Un modèle neuf s'y mesure avant ses lots d'évaluation (`bench`, `enroll`) ; le "
              "relevé (`extra_info['tuning']`) sert au worker, à la place à réserver et à la vitesse apprise",
              'wama/model_manager/services/engine_tuning.py', 'docs/construction/ia/WAMA_QUALITE.md',
              annexes=('wama/transcriber/pass_length.py',
                       'wama/transcriber/management/commands/build_speech_passages.py',
                       'wama/model_manager/tests/tests_engine_tuning.py',
                       'wama/transcriber/tests/tests_pass_length.py'),
              depends_on=('bench', 'internal_quality')),
    Mechanism('bench', 'Banc de comparaison',
              "Mesures comparables par TÂCHE sur un échantillon (latence, sorties, saturation) ; "
              "`text-generation` mesure le DÉBIT d'un LLM Ollama (jetons/s, prefill, chargement) "
              "et nourrit la boucle d'ETA (`ModelRuntimeStat`, unité token) — des coûts, jamais "
              "une qualité. Sauf contre une RÉFÉRENCE sous la racine des jeux (`benchmarks/`, "
              "`dataset_formats`) : vraies boîtes (rappel, précision), agrandissement par "
              "construction (LPIPS), ordre en profondeur, et depuis le 2026-12-01 les MÈTRES contre "
              "une profondeur mesurée (`depth-metric`, lecteurs `DEPTH_READERS` : DIODE, KITTI, DDAD), "
              "et depuis le 2026-12-05 la LECTURE de documents contre les tests publiés d'un banc par "
              "page (`ocr`, lecteurs `OCR_READERS` : fr-bench-pdf2md ; correcteur publié vendorisé, "
              "modèles distants mesurés par compte), et depuis le 2026-12-20 la TRADUCTION contre "
              "les phrases publiées d'un jeu aligné (`translation`, lecteurs `TRANSLATION_READERS` : "
              "FLORES+ ; chrF par `sacrebleu`, le traducteur commun, paires déclarées par la "
              "référence), et depuis le 2026-12-21 le CODE (`code-fix`, `code_bench` : correctifs de "
              "l'historique rejoués dans un arbre jetable, le rôle `task` de wama-dev-ai propose et "
              "applique, la garde du correctif juge ; référence par `build_code_bench`) ; un passage "
              "que sa source interrompt garde ses réponses et reprend où il en était "
              "(`pending_passes`, 2026-12-26) — "
              "rangés (`--record`, items compris), ils sont la mesure interne que lit le tirage",
              'wama/model_manager/services/bench.py', 'docs/construction/suivi/ROADMAP.md §16.2',
              # Ses tests sont SON corps, pas des consommateurs (2026-10-12 : deux fichiers de
              # test l'importaient sans être annexés, et le compte « 0 » devenait faux).
              # `tests.py` et `tests_benchmark_chain.py` du model manager aussi (2026-10-17) : ils
              # importent le banc en RELATIF (`from ..services import bench`), forme que le
              # balayage ne résolvait pas avant.
              annexes=('wama/model_manager/management/commands/bench.py',
                       'wama/model_manager/services/code_bench.py',
                       'wama/model_manager/services/object_bench.py',
                       'wama/model_manager/services/pending_passes.py',
                       'wama/model_manager/management/commands/build_code_bench.py',
                       'wama/model_manager/tests/tests_bench_boxes.py',
                       'wama/model_manager/tests/tests_bench_upscale.py',
                       'wama/model_manager/tests/tests.py',
                       'wama/model_manager/tests/tests_benchmark_chain.py',
                       # Son instrument LPIPS, au contrat `quality-metric` depuis le 2026-11-07
                       # (le banc le chargeait lui-même) : le contrat et son backend sont son corps.
                       'wama/common/backends/quality_metric_base.py',
                       'wama/common/backends/lpips_backend.py'),
              # Plus « autonome » depuis le 2026-10-18 : la découverte du catalogue lit la
              # déclaration de son instrument LPIPS (`LPIPS_FILES`, ligne `quality-metric` que la
              # route installe) — un consommateur réel, que le compte doit montrer.
              ),
    Mechanism('provenance', 'Provenance de modèle',
              "Identité chez l'éditeur (licence, auteur, plateforme, publications arXiv de la "
              "carte), posée VIA le manifeste ; les publications s'affichent dans l'onglet "
              "« À propos » de chaque app (modèles de ses selects de catalogue, 2026-10-10)",
              'wama/model_manager/services/provenance.py', '',
              annexes=('wama/model_manager/services/weights_metadata.py',
                       'wama/common/services/model_publications.py')),
    Mechanism('prospection', 'Prospection de modèles',
              "Veille déterministe HuggingFace/Ollama + évaluation multi-agents (dry-run) ; "
              "versions GitHub lues sur `github_api` (fichiers, licence et facteur DÉCLARÉS, "
              "empreinte lue ou MESURÉE) pour le scout (`--github owner/repo:tag`, 2026-10-07) ; "
              "les CLASSEMENTS des bancs (tâche et rang, `seed_benchmark_candidates`) et les "
              "SUCCESSEURS déclarés par l'auteur (`new_version`, `seed_hf_successors`) sont des "
              "sources de candidats (2026-10-10) ; la FAMILLE que l'auteur relie (`family_members` : "
              "liens de sa fiche et ses collections) en est une aussi (`seed_hf_family_upgrades`), "
              "et des options d'installation jamais recommandées par le poids ; un reconditionnement "
              "remonte à son original (`repack_original`, 2026-11-10)",
              'wama/model_manager/services/prospector.py',
              'wama/model_manager/PROSPECTION_PIPELINE.md',
              annexes=('wama/model_manager/services/prospect_agents.py',
                       'wama/model_manager/services/prospect_ollama.py',
                       'wama/model_manager/services/ollama_registry.py',
                       'wama/model_manager/services/update_checker.py')),
    Mechanism('model_registry_discovery', 'Découverte de modèles',
              "Découverte unifiée des modèles (apps + sources externes), synchronisée vers le "
              "catalogue AIModel. Ollama (2026-10-12) : un manifeste INTERNE du démon (étiquette = "
              "empreinte sha256, `is_ollama_runner_alias`) n'est pas un modèle ; seul un relevé "
              "du DÉMON (`ollama_listed`) prouve un retrait fait hors de WAMA — la ligne reçoit "
              "alors la marque d'une désinstallation (`uninstalled_q`). Une DESCRIPTION que la "
              "découverte ne connaît pas (texte de remplissage marqué) n'efface jamais une vraie ; "
              "les lignes marquées se comblent depuis la fiche du modèle ou le web, résumées en "
              "français, la source tracée (`describe_models`, 2026-10-29)",
              'wama/model_manager/services/model_registry.py', '',
              annexes=('wama/model_manager/services/model_sync.py',
                       'wama/model_manager/services/file_watcher.py',
                       'wama/model_manager/services/model_descriptions.py')),
    Mechanism('model_installer', 'Installation de modèles',
              "Pipeline accept→download→register : télécharge au bon endroit puis enregistre au "
              "catalogue. UNE route depuis l'extérieur, `request_install` (bouton, assistant, "
              "`pull_model <clé|org/dépôt|nom Ollama>` — un nom se PROPOSE d'abord "
              "(`seed_hf_search`, `seed_ollama_candidate` ; la recherche par nom de la page et de "
              "l'assistant lit les deux, `seed_named_search`, 2026-12-04) —, marcheur d'app "
              "`install_requirements` ; garde "
              "d'espace disque, tâche Celery, journal — seule à appeler `dispatch_install`) ; "
              "`AIModel.is_installable` en dit la règle à la page. Un pilote INTERNE "
              "(`install_from_spec`), un par source : ollama, hf, yolo, github (poids d'une "
              "VERSION GitHub, tag exact + empreinte épinglée, disposition calquée sur HF, "
              "2026-10-07), files (les fichiers qu'une app DÉCLARE, chacun avec son ORIGINE "
              "parmi les sources déclarées — dépôt du Hub figé au commit, version GitHub, adresse "
              "fixe d'une source « poids » — taille et empreinte épinglées, 2026-10-11 : "
              "CodeFormer, MuseTalk, enhancer, Face Analyzer, DeepFace le 12/10, MuScriptor le "
              "16/10 — le jeton d'un dépôt du Hub à accès contrôlé n'est envoyé qu'aux origines "
              "`huggingface` ; la "
              "désinstallation retire ces fichiers-là seulement, `remove_declared_files`) ; "
              "`download_asset` = le "
              "téléchargement contrôlé commun aux pilotes à "
              "fichier (empreinte d'un fichier en place : `provenance.sha256_of`). L'EMPREINTE "
              "de ce qu'un pilote pose se vérifie QUELLE QUE SOIT LA SOURCE (2026-11-05) : "
              "épinglée (files, github), publiée par le Hub pour la révision tirée (hf, "
              "`verify_hf_snapshot` — sha256 d'un fichier LFS, blob git des autres ; la librairie "
              "ne contrôlait que la taille), publiée par l'API GitHub pour l'asset de la version "
              "(yolo, `prospector.published_asset`), vérifiée par le démon (ollama) — et le levier B "
              "d'`hf_weights` quand il télécharge ; le résultat le dit (`verified`), le journal "
              "des installations le garde et l'assistant le dit (`install_history.verified_text`). "
              "Dépôt à "
              "ACCÈS CONTRÔLÉ (`AIModel.gated`) : le jeton est celui du compte qui lance "
              "(`api_keys.download_token`), sinon celui de l'instance (`HF_TOKEN`, `.env`). "
              "Route `library` (`install_library`) : PyPI par nom, pin exact — refuse URL, "
              "`git+`, `file:`, `-e` et contrainte lâche, sauf ORIGINE FIGÉE déclarée "
              "(`install.origin`, 2026-12-08 : dépôt GitHub à un commit, roue d'une version GitHub "
              "à son empreinte, index d'une source déclarée — `library_origin_error`, vérifiée "
              "après pip par `origin_mismatch`) ; `constraints.pip` (pins passés par "
              "`-c`) et `constraints.no_deps` (installer SANS les dépendances quand leur "
              "résolution déplacerait le venv, 2026-10-01 ; pendant backend : `PIP_NO_DEPS`) ; "
              "voie VENDOR pour un dépôt épinglé au commit ; depuis la page des librairies et "
              "l'assistant, un seul corps (`request_library_action`, 2026-11-08) dispatche les "
              "mêmes pilotes en tâche — simuler, installer (la demande d'un administrateur pose "
              "l'allowlist), retirer. LE VENV NE SE DÉPLACE PAS PAR RICOCHET (2026-12-02) : "
              "l'exécuteur unique (`pip_install_packages`) SIMULE avant d'installer et refuse ce "
              "qui déplacerait un paquet déjà installé, en nommant le remède (`moved_refusal`), "
              "ou romprait une exigence qui tient (`rupture_refusal`, 2026-12-08) ; après pip, "
              "les modules COMPILÉS de la distribution s'importent dans l'environnement "
              "(`probe_compiled`, 2026-12-09) ; « réinstaller » réécrit la version déclarée, "
              "seule, reconstruite sans le cache de pip (`build_options`, et "
              "`constraints.build_isolation` pour une source construite contre l'environnement ; "
              "`library_build_env` : le compilateur qu'elle REQUIERT, posé par la voie VENDOR, "
              "2026-12-30) ; "
              "le rôle `librarian` pose `no_deps` ou les versions figées d'après la même "
              "simulation (`settle_library_constraints`) — et, pour une librairie qui APPORTE des "
              "paquets, les versions installées gardées avant tout environnement neuf "
              "(`settle_brought_first`, 2026-12-24) : ce qu'elle apporte au `requires` de son "
              "enveloppe, installé d'abord (`install_required_libraries`), sauf un paquet dont les "
              "modules sont déjà fournis sous un autre nom (`published_modules`, "
              "`library_index.module_present`). PAR ENVIRONNEMENT (2026-12-06) : "
              "chaque pilote nomme son venv (`environment=`, la référence par défaut, jamais celui "
              "du processus), agit avec SON Python et lit SES distributions "
              "(`library_index.environment_version`, sans lancer son Python — un venv Windows se "
              "lit, ne s'écrit jamais : `environment_action_refusal`) ; une librairie que la "
              "référence ne peut pas accueillir se déclare dans un environnement à part "
              "(`install.environments`, `environment_answer` MESURÉ), que « Valider » ajoute à "
              "`WAMA_ENVIRONMENTS` ; le registre garde une ligne et la version par environnement "
              "(`Library.environment_specs` / `installed_versions`, et l'environnement où elle vit, "
              "`home_environment`, que visent installer, retirer et la page) ; installer dans un "
              "environnement pas encore construit le CONSTRUIT (`environment_builder` : photo du "
              "principal par liens durs, scripts réécrits, pile figée `local_build_pins`, librairies "
              "déclarées avec leurs consignes `library_pip_options` et sous les verrous de la route, "
              "une construction à la fois, patches, sonde `probe_environment`). AUCUNE DÉRIVE (`AGENTS.md`, "
              "2026-10-16) : rien ne télécharge un poids ni ne lance pip à côté — contrôle "
              "`tests_install_route` (appels nommés, pip, et depuis le 2026-11-06 tout corps de "
              "réponse écrit dans un fichier), budget des dérives existantes qui ne peut que "
              "descendre. Une ligne de poids YOLO OFFICIEL (origine `github:ultralytics/assets`) "
              "se dérive au pilote `yolo` (`spec_for_catalog_row`, 2026-11-06 : les lignes de "
              "l'anonymizer n'avaient aucun geste « Installer »). "
              "L'ANATOMIE est complète ou refusée (2026-11-06) : chaque poids de ce que "
              "l'installation apporte est réclamé par un composant, reconnu comme variante, ou "
              "écarté avec sa raison (`composition.excluded`) — `anatomy_gaps`, joué avant de "
              "tirer, au « Valider » d'une proposition (`ManifestKind.confront`) et par "
              "`check_model_completeness`. "
              "Les options d'installation disent ce qui TOURNE ici et la recommandation (la plus "
              "précise qui tient sur la carte), pour la page et l'assistant ; une désinstallation "
              "retire des choix des apps (option cochée), une MISE À JOUR installée succède à "
              "l'ancienne version partout où elle était choisie (`succession.py`, 2026-10-29) ; "
              "le MÊME modèle sous une autre clé (un poids renommé, 2026-11-06) y emporte aussi "
              "ses mesures et ses faits déclarés (`rekey`). "
              "L'AVANCEMENT (2026-11-06) : une mesure pour tous les pilotes (`InstallMeter`) — "
              "octets comptés par `download_asset`, dossier `blobs/` mesuré pendant "
              "`snapshot_download`, `completed/total` d'Ollama —, rapportés au poids de la garde "
              "d'espace (`install_weight_gb`), publiés avec l'événement de l'installation. "
              "La REPRISE d'une panne passagère de la source (2026-11-17, `network_retry`) dans "
              "chaque pilote ; et la FIN d'une installation dit ce qui reste à faire pour que le "
              "modèle serve (`integration_steps` ← `tool_api.plan_model_integration`) — au journal, "
              "à la notification et au message de la page. LA ROUTE ENTIÈRE d'un modèle "
              "(2026-12-03, `tool_api.MODEL_ROUTE`) : poids, manifeste, librairie du moteur, "
              "backend, essai du backend, app — le plan rend chaque étape avec son état (`route`) "
              "et ce qui reste dû (`remaining`), dit AVANT le clic « Installer », à la fin d'une "
              "installation, après un « Valider », par le marcheur d'app (`not_usable`) et par la "
              "chaîne « dépôt → app » sur son brouillon (`requirements_left`) ; un rôle lancé sur "
              "un modèle reçoit sa clé exacte (`dev_tools.catalog_argument`). Les BESOINS d'une "
              "app (2026-12-04, `app_needs`) : chaque sélecteur de modèle qu'elle déclare, et le "
              "modèle EN PLACE qui y répond — un modèle ne s'installe pour une app que là où rien ne "
              "répond, un par sélecteur",
              'wama/model_manager/services/model_installer.py', '',
              # Route `library` (install_library) : voie pip ici, voie VENDOR (dépôt épinglé au
              # commit + correctif, ROADMAP D-a, 2026-09-30) dans son exécuteur délégué.
              annexes=('wama/model_manager/services/vendor_installer.py',
                       # La construction du venv d'un environnement déclaré (multi-venv, 2026-12-06).
                       'wama/model_manager/services/environment_builder.py',
                       'wama/model_manager/services/succession.py',
                       'wama/common/utils/disk_utils.py',
                       # Ce qui télécharge, lu par l'AST : le contrôle de la route ET la matière
                       # du rôle `backend` sur le code d'un moteur vendorisé (2026-11-08) ; ce
                       # qui écrit, et les chargeurs d'une entrée qui télécharge (2026-11-10). Une
                       # librairie pip n'est lue ainsi qu'après qu'un essai l'a vue déposer des
                       # fichiers (2026-12-16 : par les noms, transformers en donnait 7 784).
                       'wama/common/utils/download_calls.py',
                       'wama/common/tests/tests_install_route.py',
                       'wama/model_manager/tests/tests_anatomy.py',
                       # Les gestes d'une librairie depuis sa page et l'assistant (2026-11-08) :
                       # `request_library_action` → tâche → les pilotes de la ligne de commande.
                       'wama/model_manager/static/model_manager/js/library-catalog.js',
                       'wama/model_manager/tests/tests_library_actions.py')),
    Mechanism('model_route_run', "Route d'un modèle menée de bout en bout",
              "Une demande, et WAMA enchaîne les étapes machine de la route d'un modèle (rôle "
              "`model`, librairie du moteur, rôle `backend`) jusqu'à ce qu'il serve ; un « Valider », "
              "d'où qu'il vienne, fait partir la suivante (2026-12-04). Le plan rend le geste en "
              "donnée (`plan_model_integration` → `action`), ce module garde la demande et décide "
              "(`next_move` : lancer, attendre, s'arrêter, finir), la ronde du serveur de "
              "développement exécute (`dev_routes.advance_model_routes`). Jamais une validation, "
              "jamais une étape rejouée sans effet, une étape à la fois. L'installation d'une APP en "
              "hérite : le marcheur `install_requirements`, demandé par un compte, la demande pour "
              "chaque modèle requis qui ne sert pas encore",
              'wama/model_manager/services/route_run.py', 'wama/model_manager/PROSPECTION_PIPELINE.md',
              annexes=('wama/common/services/dev_routes.py',
                          'wama/model_manager/tests/tests_route_run.py')),
    Mechanism('install_history', 'Journal des installations',
              "Date chaque installation et désinstallation (modèle, librairie) avec son issue et "
              "sa VOIE (model manager, assistant, marcheur d'app, ligne de commande), aux points "
              "uniques de la route ; couche « Installations » du calendrier, inscrite par "
              "`register_instance_layer` — une installation en cours y a sa fin PRÉVUE par le "
              "débit observé. Depuis le 2026-11-06, l'événement est l'ÉLÉMENT suivi d'une "
              "installation : sa ligne (`progress_row` — la card du model manager, l'échange de "
              "l'assistant, famille `model_manager` de `job_families`) et sa fin notifiée à qui "
              "l'a demandée (`notify_end` → `notify_job_end`). L'événement porte sa tâche dès "
              "l'envoi (`set_task`) et DÉCLARE sa clôture (`InstallEvent.close_interrupted`) : une "
              "installation dont le worker meurt est soldée par la réconciliation commune, sa fin "
              "et son motif écrits par le journal. Best-effort : n'échoue jamais une "
              "installation",
              'wama/model_manager/services/install_history.py', 'docs/construction/ia/WAMA_MEMORY.md'),
    Mechanism('unused_models', 'Modèles inutilisés — proposés à la désinstallation',
              "Un modèle LOCAL installé que plus rien n'utilise (2026-12-06, demande de Fabien) : "
              "aucun choix stocké ne le nomme (`succession.choices_naming`), aucun modèle n'en a "
              "besoin (`rows_depending_on`), le tirage « auto » de chaque select d'app le compare sans "
              "jamais le retenir (curseurs × budgets simulés, `select_model_id`), aucun usage depuis "
              "60 jours (`AIModel.last_used_at`, relevé par le gouverneur — `seen_models` → "
              "`persist_model_usage`). Second motif (2026-12-19) : DOMINÉ — un autre modèle installé "
              "de sa tâche fait mieux sur chaque mesure interne partagée, intervalles disjoints "
              "(`internal_quality.dominance`), sans coûter plus ; sa raison est dite. Marqué la nuit, "
              "montré à la supervision, désinstallé par la route seulement si un administrateur le "
              "valide",
              'wama/model_manager/services/unused_models.py',
              'wama/model_manager/PROSPECTION_PIPELINE.md',
              annexes=('wama/model_manager/tests/tests_unused_models.py',),
              depends_on=('supervision', 'model_installer')),
    Mechanism('library_updates', 'Mises à jour des librairies — simulées chaque semaine, proposées',
              "La version que PyPI publie (`library_index.published_release`, la lecture que le rôle "
              "`librarian` partage) relevée chaque semaine (nuit du vendredi au samedi) pour chaque "
              "librairie installée à la version qu'elle déclare dans un environnement qui exécute (non "
              "vendorisée ; le SOCLE est simulé, jamais appliqué — `simulation_only`, 2026-12-08), "
              "installée depuis un index sous une version publique "
              "(`library_index.distribution_origin` : un commit git, un dossier, une archive ou une "
              "version locale `+cu128` ne sont pas la suite de ce que PyPI publie), puis "
              "SIMULÉE là, avec ses contraintes (`simuler_installation`) : elle entre seule, elle "
              "déplacerait des paquets, elle romprait une exigence sans rien déplacer "
              "(`library_index.new_ruptures` — sous `no_deps` ou par ce qu'une autre distribution "
              "exige d'elle, ce que pip ne relit pas), ou pip ne la résout pas (multi-venv, étape 4 — accord de "
              "Fabien du 2026-12-08). Marquée par environnement (`Library.extra_info['update']`), "
              "montrée à la supervision et sur la page de son registre — pastille de la tuile, "
              "facette « Mise à jour » (`state_label`), gestes de la fiche par la décision de la "
              "supervision (2026-12-09) ; « Chercher les contraintes "
              "(librarian) » (un administrateur, version qui déplacerait des paquets) y joue la mesure "
              "du rôle `librarian` (`settle_library_constraints`) et, si des contraintes la font "
              "entrer seule, la rend applicable ; « Mettre à jour » (un administrateur, version qui "
              "entre seule) écrit la version et ces contraintes au manifeste, le projette au registre "
              "(`ingest.write_back`), l'écrit au corpus (`corpus.write_library`) et l'installe par la "
              "route ; « Ignorer cette version » (toute version proposée) la tient hors des "
              "propositions jusqu'à la suivante. Une décision attend qu'un geste en cours sur la "
              "librairie finisse (`model_installer.busy_reason`). La ROUTE D'UN MODÈLE dont aucun "
              "environnement ne porte les classes relève la mise à jour sans attendre samedi "
              "(`update_for_classes`, 2026-12-09) : la roue publiée est MESURÉE (`model_installer."
              "release_defines`, `pip download`, gardé par version) dans une TÂCHE DE FOND "
              "(`measure_release_classes`, une à la fois par librairie — le plan de la route se lit "
              "dans une requête web, il ne fait que lire `classes_update_known` et attendre), et si "
              "elle définit une des classes, la même marque, la même ligne, la même décision — la "
              "route l'attend",
              'wama/model_manager/services/library_updates.py',
              'docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md',
              depends_on=('supervision', 'model_installer')),
    Mechanism('unused_libraries', 'Librairies inutilisées — proposées au retrait ; environnements '
              'sans modèle — signalés',
              "Le pendant des modèles inutilisés pour les librairies (multi-venv, étape 5 — accord de "
              "Fabien du 2026-12-08) : une librairie INSTALLÉE dans un environnement qui exécute "
              "(mesuré dans le venv ; un venv Windows est lu, jamais écrit), ni vendorisée ni du "
              "socle, installée depuis un index (une installation git, d'un dossier ou en version "
              "locale, la route ne saurait pas la remettre), qu'aucun fichier du code n'importe "
              "(`scan_imports`), qu'aucun modèle de cet environnement n'exige par son backend "
              "(`environment_models`) et dont aucune distribution installée ni aucun manifeste n'a "
              "besoin (`library_requirers`). Marquée chaque semaine (`Library.extra_info['unused']`, par "
              "environnement), montrée à la supervision, retirée par la route (`request_library_action` "
              "« uninstall ») seulement si un administrateur le valide ; « Garder » la tient hors des "
              "propositions 60 jours. Un environnement secondaire dont plus aucun modèle ne fait son "
              "premier environnement est SIGNALÉ, sans geste : son retrait toucherait la connaissance "
              "de ce qui a fait tourner un pipeline",
              'wama/model_manager/services/unused_libraries.py',
              'docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md',
              depends_on=('supervision', 'model_installer')),
    Mechanism('vision_probe', 'Sonde vision',
              "Décrit une image via un modèle multimodal — Ollama local, ou DISTANT par sa clé de "
              "catalogue (`describe_image`, 2026-12-24 : pour le compte, si son profil laisse partir "
              "l'image) — le SEUL client de vision "
              "depuis le 2026-10-20 : le Describer (images, images-clés de vidéo) y passe, avec "
              "le banc, le smoke UI, les fichiers de référence et les outils de l'assistant ; "
              "son chargement se mesure à la carte (`ollama_host.measured_load`). Par l'appel "
              "COMMUN `ollama_chat` depuis le 2026-10-21, à la TEMPÉRATURE de la card (vide = celle "
              "du modèle)",
              'wama/model_manager/services/vision_probe.py', ''),
    Mechanism('page_kind', "Type des pages d'un document",
              "Le TYPE des pages (manuscrit, tableau, graphique…) demandé page par page à un petit "
              "modèle de vision — LOCAL (la sonde vision, tier rapide), ou DISTANT quand la lecture "
              "le sera (2026-12-25, `auto_model.choice_before_detection`) —, celui du document par la "
              "majorité ; un long document sur un échantillon régulier. L'appelant donne ses types, "
              "la brique ne connaît aucune app. Né le 2026-12-06 (décision de Fabien : « adapter la "
              "sélection automatique du modèle en fonction de ce qu'il fait le mieux ») : le type "
              "est la FAMILLE sur laquelle le tirage classe (`select_model(benchmark_family=…)`, la "
              "mesure WAMA restreinte aux pages de ce type que le banc de lecture range). Depuis le "
              "2026-12-07, un DÉTECTEUR que le schéma nomme (`options_resolution.detected_by`, "
              "`auto_model.FAMILY_DETECTORS` → `card_kind`) : le tirage commun le joue au "
              "lancement quand le champ de famille est laissé à « auto » "
              "(`resolve_model_choice(ctx=…)`, `auto_model.launch_family`) — le Reader le déclare, "
              "aucune glu ne détecte elle-même",
              'wama/common/services/page_kind.py',
              'docs/construction/ia/WAMA_QUALITE.md',
              annexes=('wama/common/tests/tests_page_kind.py',),
              depends_on=('vision_probe', 'pdf_pages', 'work_dir', 'port_fields')),
    Mechanism('hf_cache', 'Cache HF scopé — dernier recours',
              "Bascule TEMPORAIRE du cache HuggingFace, restaurée en sortie : le levier D de "
              "`hf_weights`, réservé à une lib qui n'offre ni `cache_dir=`, ni chemin local, ni "
              "variable propre. ⚠ Restaure l'environnement, JAMAIS les fichiers. Aucun emploi "
              "aujourd'hui (`RECOURS_ASSUMES` vide, tenu par `tests_hf_cache_routing`)",
              'wama/common/utils/hf_cache.py', 'docs/construction/suivi/ROADMAP.md §5b'),

    )),

    *_domain('Qualité & auto-amélioration', (
    Mechanism('run_outcome', "Signaux d'exécution",
              "Journal append-only des FAITS observés sur un résultat (produit/corrigé/relancé…)",
              'wama/common/services/run_outcome.py', 'docs/construction/suivi/ROADMAP.md §16.7'),
    # `symbole` OBLIGATOIRE ici : un middleware n'est jamais IMPORTÉ, il est nommé par une chaîne
    # pointée dans `settings.MIDDLEWARE`. Sans lui, le scanner (qui compte les imports) le classe
    # « sans consommateur » alors qu'il est actif sur CHAQUE requête — un faux positif qui ferait
    # croire à une brique morte.
    Mechanism('run_outcome_capture', "Captation générique des gestes",
              "Middleware : telecharge/supprime/relance lus de resolver_match — zéro ligne par app",
              'wama/common/middleware.py', 'docs/construction/ia/WAMA_MEMORY.md §7bis',
              symbol='RunOutcomeCaptureMiddleware'),
    Mechanism('memory', 'Mémoire & RAG',
              "Souvenirs + fragments sur pgvector, scope hérité de ScopedVisibility ; 5 opérations. "
              "Un souvenir qui attend sa validation PRÉVIENT ceux qui peuvent le valider "
              "(`announce_review`, notification groupée) ; la portée qu'un administrateur lui donne "
              "en le validant passe par le partage commun (`sharing.moderate_scope`, 2026-12-02)",
              'wama/common/memory/store.py', 'docs/construction/ia/WAMA_MEMORY.md',
              # ANNEXES et non mécanismes séparés : `embed` (vecteurs), `index` (découpe RAG) et
              # `dev_ai` (reprise de memory.json) n'ont de sens QUE par le magasin — les déclarer
              # à part gonflerait la carte de trois entrées qu'on ne consulte jamais seules.
              # Le domicile reste `store.py`, point d'entrée des 5 opérations.
              # `thread_proposals` (2026-12-01, E2) : un PRODUCTEUR de propositions qui n'écrit que
              # par `remember` — même règle d'annexe.
              annexes=('wama/common/memory/embed.py',
                       'wama/common/memory/index.py',
                       'wama/common/memory/dev_ai.py',
                       'wama/common/memory/thread_proposals.py'),
              depends_on=('vector_service',)),
    Mechanism('vector_service', 'Service de vectorisation',
              "Un ESPACE de vecteurs par nature de média — `text` (qwen3-embedding, celui du RAG) "
              "et `media` (EmbeddingGemma-2, texte ET image : une requête écrite retrouve une "
              "image) —, un moteur UNIQUE (préparation des entrées, appel au fournisseur, "
              "contrôle des dimensions) exécuté par un service uvicorn 127.0.0.1:8002 "
              "(`service.py`, dans son paquet comme le service TTS depuis le 2026-10-28 — "
              "ex-`vector_service.py` à la racine) et son client ; "
              "service éteint, le même moteur tourne dans le process appelant. Deux "
              "espaces ne se comparent jamais ; un fournisseur distant n'entre que s'il sert le "
              "MÊME espace ; le modèle local manquant s'installe par la route (`model_key`) ; la "
              "VRAM se demande au gouverneur sur la ligne de RÉSIDENCE du modèle à l'Ollama hôte "
              "(`ollama_host_owner`, une par modèle), pour le besoin que porte sa ligne de "
              "catalogue — un chargement observé se MESURE à la carte et y est rendu "
              "(`ollama_host.measured_load`, 2026-10-20, qui mesure aussi les conversations)",
              'wama/common/vectors/service_client.py',
              'docs/construction/ia/WAMA_MEMORY.md §7sexies',
              # Le service est une annexe depuis qu'il vit dans son paquet (2026-10-28) : à la
              # racine (`vector_service.py`), il n'était que nommé dans le rôle.
              annexes=('wama/common/vectors/spaces.py',
                       'wama/common/vectors/engine.py',
                       'wama/common/vectors/service.py'),
              depends_on=('resource_governor', 'external_sources', 'service_skeleton')),
    Mechanism('media_index', 'Recherche de la file par contenu',
              "« voiture » retrouve l'élément dont l'IMAGE montre une voiture, sans que son nom le "
              "dise : les images de chaque élément de file (`file_references.card_files`, surfaces "
              "de `DetailRegistry`) vectorisées dans l'espace `media` (table `MediaVector`), par "
              "une tâche de la file GPU au palier bas (`common.index_media`) — lancée par le GESTE "
              "de chercher dans une file et par le lot de nuit, jamais par un battement. La barre "
              "de file commune demande au serveur les cards dont une image répond (écart à une "
              "requête neutre, mesuré), droits de lecture appliqués, et les montre en plus du "
              "filtre par le nom (2026-10-19)",
              'wama/common/vectors/media_index.py',
              'docs/construction/ia/WAMA_MEMORY.md §7sexies',
              annexes=('wama/common/vectors/views.py',),
              depends_on=('vector_service', 'detail_registry', 'file_references', 'filter_bar',
                          'preview', 'resource_governor', 'model_readiness')),
    Mechanism('memory_project', 'Projection des faits en souvenirs',
              "RunOutcome → MemoryItem par OBJET (mécanique, sans modèle, idempotente)",
              'wama/common/memory/project.py', 'docs/construction/ia/WAMA_MEMORY.md §7'),
    # Mécanisme À PART, et non annexe de `memory` : il a sa propre GARDE (le prédicat du lecteur
    # de docs) et sa propre porte d'écriture (projection déclarée, pas le geste d'un utilisateur).
    Mechanism('docs_corpus', "Corpus système — la doc de WAMA pour l'assistant",
              "Projette la doc DÉCLARÉE (`docs_catalog`) en fragments rappelables, découpés par "
              "section ; qui lit quoi = le prédicat du lecteur de docs ; hors du RAG des "
              "utilisateurs par construction ; outils `search_docs` / `read_doc`",
              'wama/common/memory/docs_corpus.py', 'docs/construction/ia/WAMA_MEMORY.md §7quinquies'),
    Mechanism('library_export', 'Sortie d’app → médiathèque',
              "Range le RÉSULTAT d'un élément comme asset, lu au schéma canonique du détail : "
              "toute app qui déclare son adapter a le geste sans une ligne. Le RÔLE est FOURNI "
              "(un .mp3 peut être voix/musique/bruitage) ; une seule route pour les 10 apps. "
              "⚠ NE CONSTRUIT AUCUN CHEMIN — `upload_to` décide du domicile, donc le geste suit "
              "la refonte des dossiers utilisateur (chiffrement) au lieu de la figer. Les 2 "
              "copies manuelles (composer + sa jumelle) DÉLÈGUENT depuis le 2026-09-12, et un "
              "gardien AST refuse qu'une vue d'app recopie le geste. Surfaces : le menu « … » / "
              "clic droit des cards, le MÊME menu dans l'arbre de fichiers sur un fichier de "
              "SORTIE (2026-09-18), l'outil d'assistant. Le bouton dédié du composer et sa "
              "route d'app (seconde porte du même geste) sont RETIRÉS le 2026-09-18 (R64, "
              "R65) : le RÔLE se DÉCLARE au commun par l'app (`result_role` du détail "
              "canonique) et `admissible_roles` filtre — extension, puis rôle déclaré, pour "
              "les 10 apps ; non déclaré = l'utilisateur choisit. DEUX archétypes (§6.4), un "
              "geste : early-binding = le fichier déjà rendu, le choix est le rôle ; "
              "late-binding (transcriber, describer, reader) = le master texte est RENDU au "
              "format choisi par le builder du ⬇ (`register_export_builder`), asset "
              "`document`, coche et retrait par format (`export_choices`). ⚠ `synthesizer` "
              "n'était PAS une copie : son écriture d'asset est l'UPLOAD d'une voix, un autre "
              "geste. ⭐ Depuis le 2026-09-27 le geste DÉPLACE au lieu de copier (décision de "
              "Fabien : « un fichier ajouté à la médiathèque doit aller dans la médiathèque ») et "
              "`file_references.repoint` fait SUIVRE tous ses porteurs — la card d'origine "
              "comprise, sinon ranger un résultat le ferait disparaître de sa card. Le RETRAIT est "
              "l'inverse exact : le fichier retourne à l'endroit noté par l'ajout "
              "(`attributes.moved_from`) tant qu'un porteur le désigne, et ne part avec l'asset "
              "que s'il n'en a plus. Même brique (`move_into_library`) pour la seconde porte, "
              "l'ajout d'un fichier du dossier temporaire (`tool_api.add_to_media_library`). Le "
              "PARTAGE n'a rien à suivre : il sert le chemin RÉEL de la ligne.",
              'wama/media_library/services.py', 'docs/construction/ui/CARD_DESIGN.md §2bis',
              symbol='export_item_to_library',
              depends_on=('asset_natures',)),
    Mechanism('item_revisions', "Révisions d'un élément (historique DANS la card)",
              "Chaque résultat produit donne à l'élément une révision numérotée — réglages dérivés "
              "du schéma, fichiers et leur empreinte, instruction — rattachée au fait `produit` de "
              "`RunOutcome` (un journal, pas deux) ; une VERSION est une révision dont le contenu est gardé. Capture "
              "posée une fois dans le squelette de tâche : zéro ligne par app, la file ne voit rien. "
              "⭐ 2026-12-03, règle ferme de Fabien : un passage ne laisse que sa TRACE ; garder le "
              "CONTENU est un choix EXPLICITE (`keep_version` : menu « … », case de la modale de "
              "réglages, outil `keep_item_version`), fichiers et sorties intermédiaires compris, pour "
              "toute card. `item_at` rend la card telle qu'elle était : l'aperçu, les infos et la "
              "mesure communs la lisent à `?version=N`, sans rendu à part ; section « Versions » du "
              "volet, absente quand la card n'en a pas (`version_views.py`). "
              "Une app qui le DÉCLARE (`keep_outputs`, le Writer d'abord, 2026-10-13) garde en plus la "
              "copie de travail de son DERNIER état. Les versions vivent autant que leur card "
              "(2026-12-02, décisions de Fabien) ; un contenu INCHANGÉ n'est pas recopié, la version pointe celui que la card "
              "garde déjà ; combien en garder est une limite du COMPTE (`account_limits`), au-delà la "
              "révision dit « fichier purgé » ; une card supprimée emporte ses versions "
              "(`forget`) (`KeptOutputsMixin`, liste "
              "déclarée à la rétention). Un champ de "
              "DONNÉE (la couche de corrections des détections) garde sa VALEUR dans la version "
              "elle-même (`keep_values`, `kept_value` ; sans déclaration d'app) : la brique « Versions » "
              "la reprend comme un fichier gardé. 2026-12-13 (Fabien, décision (a) et (b)) : un "
              "enregistrement de page n'est plus une révision mais un geste de l'historique de la card "
              "(les anciennes révisions « corrigé à la main » portées en lignes « état enregistré », "
              "`card_history.adopt_saved_states`, migration `common/0068`) ; les versions d'une card "
              "s'ACTIVENT et se désactivent (`versions_enabled`, `revisions.versions_on` / "
              "`set_versions`, « Versions ▸ Activer » du menu, outil `set_item_versions`) — "
              "désactivées, rien ne s'efface, le volet et la brique se taisent. La révision note le RÉSULTAT : les "
              "champs que la spec de détail nomme résultat, les champs CONTENU que la glu a "
              "écrits (jamais une date ni un nombre), et l'empreinte que chaque process déclare "
              "de sa sortie (`result_fields`, `fingerprint_references`). "
              "2026-12-04 : une version se REPREND en résultat présent (`restore_version`), se télécharge "
              "(`?version=N` de la route ⬇), se garde pour chaque card d'un lot (`keep_versions`) ; elle POINTE "
              "les fichiers que sa sortie désigne sans les posséder (`link_files` : les pistes séparées) ; "
              "chaque passage garde sa MESURE et ses conditions (`pass_conditions`), d'où la dispersion "
              "d'un modèle sur la ligne du lot ; une version dit ce qui change depuis la précédente et se "
              "COMPARE à une autre (`version_compare`, deux Sorties dans la visionneuse commune) ; un lot mesuré "
              "se répète (menu « … ») : depuis le 2026-12-14 le passage est une unité DU LOT "
              "(`batch_plan.repetition_issue`), chacun gardé en version sur demande, son compte écrit "
              "dans le fait `produit` auquel la révision se rattache",
              'wama/common/services/revisions.py',
              'docs/construction/exploitation/WAMA_COLLABORATION.md §7.1',
              annexes=('wama/common/tests/tests_kept_revision_outputs.py',
                       'wama/common/version_views.py',
                       'wama/common/services/pass_conditions.py',
                       'wama/common/services/version_compare.py',
                       'wama/common/utils/text_diff.py',
                       'wama/common/static/common/js/wama-card-versions.js')),
    Mechanism('element_protection', "Protection d'un élément (« Verrouillée », « Données sensibles »)",
              "UN réglage par élément, plus strict que celui du compte (`ROADMAP §16.4bis`, 2026-12-29). Verrouillé : ni "
              "partage sans geste qui le nomme, ni sortie de WAMA, ni lecture par Claude sans accord ; sensible : en plus, "
              "aucun modèle au-delà d'un hébergement souverain. Une marque par adresse (`ElementProtection`) ; ce qui VAUT "
              "se calcule à la lecture (`protection.level_of`), depuis ce qui contient l'élément et ce dont il est tiré. "
              "`protection_context` : un travail porte la protection de ce qu'il a lu et borne ses modèles ; "
              "`protected_reading.guarded` : la porte des outils de l'assistant ; `protected_files` : la liste que lit le "
              "crochet des sessions de développement. Une famille l'offre par `Registry.protection`. "
              "`protection_requests` : lever celle qu'un AUTRE a posée, avec son accord, ou par un administrateur si son "
              "compte n'existe plus.",
              'wama/common/services/protection.py',
              'docs/construction/suivi/ROADMAP.md §16.4bis',
              ('wama/common/services/protection_context.py',
               'wama/common/services/protected_reading.py',
               'wama/common/services/protected_files.py',
               'wama/common/utils/read_trace.py',
               'wama/common/services/protection_requests.py',
               'wama/common/protection_views.py',
               'wama/common/static/common/js/wama-protection.js')),
    Mechanism('item_sharing', "Partage d'un élément ou d'un lot (1ʳᵉ interface)",
              "LE GESTE qui manquait au mécanisme de visibilité : `PROFILES_PERMISSIONS §7.5` "
              "disait « il n'existe AUCUNE interface de partage » (il fallait l'admin Django). "
              "Écrit `visibility` + son scope sur l'élément ET son lot — ou sur le lot ET ses "
              "éléments : les DEUX sens sont exigés, le filtre de lecture s'appliquant aux deux "
              "niveaux (un lot partagé aux éléments privés s'affiche VIDE chez le destinataire). "
              "Portées OFFRABLES dérivées de l'utilisateur (unités qui le couvrent, projets dont "
              "il est membre) : une portée sans cible réelle n'est pas proposée. Lecture seule "
              "par construction — l'écriture est le jalon S3 `AccessGrant`, et la modale le DIT. "
              "Depuis le 2026-10-01 : « Dupliquer » une card reçue (`scoping.duplicable_or_404`) et "
              "« Transférer à… » (`card_transfer` : possédés déplacés, désignés copiés). "
              "Depuis le 2026-10-02 : le RANGEMENT chez le destinataire (`reception`, §3bis.2) — "
              "« Retirer de ma file » ≠ supprimer, « Réafficher », SON ordre manuel ; une ligne par "
              "destinataire et par ENTRÉE de file (`ReceivedEntry`), qui ne porte aucun droit. "
              "Depuis le 2026-10-03 : la card reçue en LECTURE SEULE (pastille des deux côtés, "
              "▶ 🗑 → encart, ⚙ en consultation), les MODES déclarés (`SHARE_MODES`, deux "
              "grisés) et les DEMANDES d'accès (`ObjectGrant` : la demande et le droit sont la "
              "même ligne ; la propriété s'accorde, elle cède la card). Puis la COLLABORATION "
              "(E1-E5) : `scoping.editable_or_404` / `can_edit` (lancement, réglages, arrêt, "
              "correction — jamais la suppression), fin notifiée aux deux, verrou doux "
              "(`edit_lock`), réglages tracés au journal, retrait depuis « Mes partages ». "
              "Depuis le 2026-10-06 : le partage À UNE PERSONNE (`share_with_person` — une ligne "
              "`ObjectGrant` accordée, lue par `scoped_visible_q(…, model=)` en extension des "
              "portées ; mode lecture ou collaboration) et le destinataire PRÉVENU (N1 : "
              "`share_received` ; membres d'un projet aussi, unité et public non) ; chaque partage "
              "par portée DATÉ par une ligne `ObjectGrant` sans bénéficiaire (mémoire, jamais "
              "lue pour décider qui voit). Depuis le 2026-10-07 : une fille partagée arrive SEULE "
              "(`batch_common.visible_members`) ; l'enregistrement préparé sur un état PÉRIMÉ est "
              "refusé (`edit_lock.state_token` / `stale_edit`, 409) et le verrou doux tient aussi "
              "la page de correction (`WamaCardMenu.holdEditLock`). Depuis le 2026-12-01 : une "
              "famille hors des files se partage par la même modale quand son REGISTRE le "
              "déclare (`share_modes`, `share_scopes` ; `sharing.instance_registries`) — le "
              "document du RAG (registre `rag`, ligne `RagDocument`), « Mes partages » compris. "
              "Depuis le 2026-12-05 : la portée d'une ligne sous ses DEUX formes, lue par "
              "`models.scope_ids` et écrite par `models.scope_values` — des clés sur une ligne "
              "`ScopedVisibility`, des CODES sur un manifeste (`Manifest`) ; et une famille portée "
              "par le magasin des manifestes n'en lit que son kind (`registries.family_rows`). "
              "Depuis le 2026-12-07 (D1, `WAMA_COLLABORATION §4.8`) : UN geste de partage — toute "
              "famille portée dont l'auteur partage se partage par la modale (skills, "
              "prononciations, jeux de données, agencements, mots-clés, thèmes), personne "
              "comprise ; le propriétaire `user` ou `owner` se lit au modèle "
              "(`models.owner_field_of` / `owner_id_of`), et le bouton « Partager… » d'une ligne "
              "est délégué (`[data-wama-share]`, qui émet `wama:share-closed` à la fermeture). "
              "Retirer une ligne ferme ce qui la visait (`access_requests.close_all` : partages "
              "révoqués, offres et demandes closes, personnes nommées prévenues). "
              "Depuis le 2026-12-28 : le mode MODIFICATION (`forks`) — au premier changement accepté, la "
              "personne obtient SA version, reliée à l'originale par la filiation, fichiers pointés ; le "
              "geste se juge sur `scoping.changeable_or_404`, s'écrit sur `forks.writable`, et la "
              "réponse dit où il est allé (`OwnVersionMiddleware`) ; ce qu'elle n'a pas changé continue de "
              "suivre l'originale (`fork_follow.changed`, après toute écriture d'une card), et qui peut changer "
              "l'originale regarde et compare les versions des autres, le propriétaire en reprend une (`fork_review`). "
              "Depuis le 2026-12-31 (`WAMA_COLLABORATION §6.4`) : QUI A CHANGÉ QUOI sur toute page d'édition — lu dans l'historique "
              "de la card (`edit_authors.told`), coloré par le noyau (`wama-edit-authors.js`), une brique ne dit que où elle "
              "montre chaque chemin (`authors`) ; deux enregistrements se réunissent, ce qui se touche se choisit "
              "(`edit_merge.merge`) ; chacun voit qui est là (`edit_lock.others`)",
              'wama/common/services/sharing.py', 'docs/construction/exploitation/PROFILES_PERMISSIONS.md',
              annexes=('wama/common/static/common/js/wama-share.js',
                       'wama/common/services/card_transfer.py',
                       'wama/common/services/reception.py',
                       'wama/common/services/forks.py',
                       'wama/common/services/fork_follow.py',
                       'wama/common/services/fork_review.py',
                       'wama/common/services/access_requests.py',
                       # « Demander la promotion » d'un élément d'auteur : la demande est une
                       # ligne `ObjectGrant` de niveau `system` (ROADMAP §29 6a, 20/10).
                       'wama/common/static/common/js/wama-promotion.js',
                       'wama/common/services/edit_lock.py',
                       'wama/common/services/edit_authors.py',
                       'wama/common/services/edit_merge.py',
                       'wama/common/static/common/js/surfaces/wama-edit-authors.js')),
    Mechanism('send_to', "Envoyer vers (chaînage progressif, hors studio)",
              "La SORTIE d'une card devient l'ENTRÉE d'une autre app, sans passer par le studio. "
              "RÉSOLVEUR en lecture seule : il rend les chemins de sortie (clé canonique "
              "`result_file`/`result_files` du schéma de détail), les apps ÉLIGIBLES et l'URL de "
              "l'endpoint. L'envoi lui-même passe par `filemanager:api_import` — celui qui sert "
              "déjà « Envoyer vers… » — donc aucun second dispatch et aucune garde de chemin "
              "recopiée. ⚠ Les destinations sont DÉRIVÉES de trois conditions (importeur, "
              "extension déclarée, accès) et jamais listées : c'est la leçon du Geste 14, où le "
              "menu offrait trois apps que le serveur refusait. Une app qui ne prendrait qu'une "
              "PARTIE des fichiers n'est pas offerte — un envoi partiel silencieux ferait croire "
              "le résultat entier transmis. Une app SANS PAGE qui déclare recevoir des fichiers "
              "DÉSIGNÉS (`register_pageless_tool(receives_designations=True)` — l'assistant, "
              "2026-11-17) est offerte par déclaration, accès et règle de la désignation "
              "(`check_designation`) : la page lui livre les chemins par l'événement du glisser "
              "(`filemanager:designate`), rien n'est importé. Une app qu'un fichier seul ne lance pas, "
              "mais dont la card le PREND (`attaching_apps`, 2026-12-26 — l'Avatarizer attend un son, le "
              "Composer une consigne), est offerte pour le JOINDRE : sa page s'ouvre, le fichier désigné "
              "sur le port de sa nature (`WamaImport.arrive`), rien n'est copié ni créé. "
              "Porte aussi l'INVERSE (2026-09-18) : "
              "`item_for_output_path` — de quel élément un chemin de `media/` est la SORTIE "
              "(candidats par requête, CONFIRMATION par l'adapter), route "
              "`api/element-pour-chemin/` — ce qui donne à l'arbre les gestes d'élément",
              'wama/common/services/send_to.py', 'docs/construction/architecture/WAMA_VERIFICATION.md',
              annexes=('wama/common/static/common/js/wama-send-to.js',)),
    Mechanism('input_provenance', "Provenance d'une entrée (source ⟷ copie de travail)",
              "D'OÙ vient le fichier qu'une card consomme. La frontière était déjà tracée par le "
              "code — la SOURCE de vérité (médiathèque, temp, montage, URL) reste où elle est, "
              "l'ENTRÉE d'une card est une copie de travail jetable — mais rien ne reliait les "
              "deux. Quatre gestes en dépendaient, tous demandés et tous impossibles : la DÉDUP "
              "par provenance (mesuré le 11/09 : chaîner describer → imager → enhancer par "
              "« Envoyer vers » produit TROIS copies des mêmes octets), le retour app → "
              "médiathèque sans re-copie, savoir qu'une source a BOUGÉ au lieu de le découvrir "
              "au lancement, et surtout l'INDEX INVERSE — « qui référence ce fichier ? », la "
              "question que le gestionnaire de fichiers doit poser AVANT de supprimer. C'est lui "
              "qui lève la seule objection restée debout contre le pointage : on ne bloque pas la "
              "suppression, on la rend INFORMÉE (la card survit, l'utilisateur sait que sa source "
              "a disparu). ⚠ PAS de `GenericForeignKey` malgré la lettre de la décision du 07/09 : "
              "`RunOutcome` avait déjà tranché l'inverse avec sa raison écrite, on suit SA "
              "convention (`app`+`object_type`+`object_id`, plus `field` — un élément peut avoir "
              "plusieurs entrées). ⚠ ÉCRITE PAR LES BRIQUES SEULES : `copy_into_app_input` "
              "enregistre quand on lui donne l'élément, `record_import` est sa moitié pour le "
              "motif « copier PUIS créer ». Aucune app n'écrit sa provenance. ⭐ CÂBLÉE le "
              "2026-09-22 (elle ne l'était qu'à UN site sur onze) : le répartiteur « Envoyer "
              "vers » enregistre pour tous les importeurs et leurs jumelles (`record_origin`, "
              "qui retrouve les cards par le chemin de leur copie), `ensure_local_input` pour "
              "une URL, les deux lots `-i` qui copient une ligne serveur ; nouveau `kind` `app` "
              "— « Envoyer vers » part aussi de l'entrée ou de la sortie d'une autre card. "
              "Depuis le 2026-12-15, un fichier du sas venu d'une ADRESSE la garde (`kind` `url`, "
              "écrit par `download_to_user`) et la card qui le désigne en hérite "
              "(`designated_origin`)",
              'wama/common/utils/provenance.py', 'docs/construction/exploitation/MEDIA_STORAGE_TIERING.md',
              annexes=(),
              depends_on=('file_references',)),
    Mechanism('output_placement', "Les résultats déposés à côté de leur source (dossier connecté)",
              "Une card née d'un fichier d'un dossier CONNECTÉ laisse une copie de ses résultats à côté "
              "de lui, et les fichiers de ses étapes dans `<source>_<app><id>/` (2026-12-02, demande de "
              "Fabien ; décision du 2026-08-25 : une copie, jamais un déplacement). Option du dossier "
              "(`MountedFolder.place_outputs`), demandée par le squelette commun pour toutes les apps, "
              "exécutée à part (`common.place_outputs`). La source se lit dans la provenance, les "
              "fichiers par l'écrivain du ⬇ ; le journal `RunOutcome` (`depose`) dit ce que la card a "
              "déposé : une relance remplace cela, jamais un fichier de l'utilisateur ; un échec le "
              "prévient, la card reste réussie",
              'wama/common/services/output_placement.py', 'docs/construction/ui/BATCH_FORMAT.md',
              depends_on=('input_provenance',)),
    Mechanism('light_inputs', "L'entrée d'une card déposée, relue dans le dossier connecté",
              "Les résultats déposés à côté de la source, WAMA efface SA copie de travail de l'entrée "
              "(2026-12-04, décision de Fabien) — si la source est là, identique octet pour octet, et "
              "qu'aucune autre card ni aucun traitement ne tient la copie. Le champ fichier ne change "
              "pas : `read_path` (et `media_paths.resolve_media_file`, qui sert `/media/`) lit le "
              "fichier du dossier connecté à cette adresse ; `restore` le recopie avant un traitement "
              "(squelette commun) ou un transfert ; `unreadable` dit pourquoi il ne se lit plus. Le "
              "fichier de l'utilisateur n'est jamais écrit. L'état vit en table (`LightenedInput`, tant que "
              "la copie n'est pas revenue) et garde son NOM pris, jusque dans le stockage des fichiers "
              "(`common/utils/media_storage.py`) ; rien n'est déclaré par app. Depuis le 2026-12-21 "
              "(décision de Fabien), un fichier de dossier connecté n'est même plus copié : POINTÉ par "
              "un lien enregistré à l'adresse de la card (`point`, appelé par "
              "`media_paths.reference_or_copy`), que seule la frontière de `media/` accepte "
              "(`registered_pointer`), que la sauvegarde ne suit pas et que son tirage garde "
              "(`mirror_sync` n'écrit jamais à travers un lien), qu'un retrait ou le gestionnaire de "
              "fichiers ôte seul (`drop_pointer`) et qu'un transfert matérialise (`materialize`) ; une card "
              "partagée n'est plus allégée (`sharing.is_shared`) ; un plafond réglable "
              "fait copier les petits (`accounts.limits`, `mount_copy_mb`). Au PARTAGE (2026-12-22), "
              "la modale (et l'outil `share_item` de l'assistant) propose de copier dans WAMA ce que "
              "l'élément ne lit que dans un dossier connecté (`held_in_folder`, `require_readable` "
              "avant de partager, puis `bring_into_wama` en tâche de fond `common.copy_connected_inputs`, "
              "lus par `sharing`) ; la médiathèque, qui garde ses fichiers en local, COPIE un tel "
              "fichier (`add_file_to_library`)",
              'wama/common/services/light_inputs.py',
              'docs/construction/exploitation/MEDIA_STORAGE_TIERING.md',
              annexes=('wama/common/utils/media_storage.py',),
              depends_on=('output_placement', 'input_provenance', 'file_references')),
    Mechanism('file_references', "Qui désigne ce fichier ? (déplacer, supprimer sans casser)",
              "L'index des cards qui DÉSIGNENT un chemin, et les deux gestes qui le tiennent à "
              "jour — `repoint` quand le fichier bouge, `detach` quand il disparaît. Décision de "
              "Fabien du 2026-09-22 (`MEDIA_STORAGE_TIERING §8.6` D20) : déplacer ou renommer met "
              "à jour le lien des cards SANS rien demander ; supprimer un fichier qu'une card "
              "utilise demande d'abord une confirmation qui dit COMBIEN de cards il touche, puis "
              "laisse les cards en place, détachées. Avant, le gestionnaire renommait, déplaçait "
              "et supprimait sans jamais regarder les cards : c'est ce geste qui fabrique les "
              "« référencés mais absents » comptés par `check_media_integrity`. ⚠ DEUX façons de "
              "désigner, une seule met la card en péril : par un `FileField` (elle perd son "
              "fichier) ou par sa PROVENANCE (elle a sa copie — information, jamais un blocage). "
              "Une entrée d'une LISTE DE CHEMINS déclarée (`path_list_fields`, les images d'une "
              "génération de l'imager) désigne au même titre qu'un `FileField` : chaque question et "
              "chaque geste lit les deux formes (D35, 2026-10-02). 2026-10-28 : un déplacement fait "
              "aussi suivre les LIGNES D'EXÉCUTION (`ProcessRun.output_ref`, tous les mondes), qui "
              "ne comptent pas comme des cards qui utilisent le fichier — et, depuis le 2026-12-15, "
              "les VERSIONS d'une card (`ItemRevision.outputs`), au même titre ; `referenced_paths` est LA "
              "lecture de tout ce que la base désigne (audit des médias, tirage borné). "
              "⚠ `filemanager.UserFile` est exclu : c'est l'index du gestionnaire lui-même",
              'wama/common/utils/file_references.py',
              'docs/construction/exploitation/MEDIA_STORAGE_TIERING.md',
              annexes=('wama/common/tests/tests_file_references.py',
                       'wama/common/tests/tests_card_listed_files.py')),
    Mechanism('lineage', "La filiation : ce qui est issu de quoi",
              "UNE table (`LineageLink`, décision de Fabien du 2026-12-26, `ROUTE §10.7.17`) : un lien "
              "va d'une SOURCE — un élément à l'adresse commune (`process_runs.address`), un fichier ou "
              "une adresse (`source_path`), ou les deux — vers ce qui en est ISSU, écrit au geste qui le "
              "produit (`record`) et lu par une brique (`issued_from`, `origins`, `still_issued` : un "
              "issu ne perd sa source qu'avec la DERNIÈRE origine vivante). Marche ① : les documents du "
              "RAG — l'élément versé, le fichier, la page, le texte saisi ou téléversé, le texte gardé "
              "au dépôt d'une card (`memory.index.kept_text_origin`) ; l'effacement RGPD, la "
              "confirmation d'une suppression (`others`) et « source disparue » le lisent, une cession "
              "ne le coupe plus. Marche ② : l'entrée d'une card (`provenance.sync_input_lineage`), l'asset "
              "rangé, le fichier libéré (issu-fichier, `derived_path`), ce qui est tiré d'un média pour son "
              "aperçu (`video_compat.note_derived`) ; `repoint` fait suivre les liens "
              "(`follow`) ; la vue « Vient de / En sont issus » de la fenêtre « Informations » "
              "(`of_file`). Marche ③ : les cards — copie ⧉, partie (UN parent, contrainte partielle), variation, "
              "extrait, écrits à la naissance (`card_born`, appelé par `duplicate_instance`) ; la card dont une "
              "entrée est le résultat (`card_of_output`), la card née d'un run du Studio ; la vue "
              "« Filiation » du menu d'une card et de `get_item_detail` (`of_card`). Marche ④ : une cession "
              "coupe la famille à la frontière des comptes (`derived_cards.cut_families`), un effacement "
              "retrouve par le lien les copies sans fichier, et ce que l'auteur garde se dit (`left_to`). "
              "Marche ⑤ : le lien seul fait foi (`complete`, `manage.py complete_lineage`)",
              'wama/common/services/lineage.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.7.17',
              depends_on=('file_references',)),
    Mechanism('journal', "Journal transversal de l'utilisateur",
              "Tout ce qu'il a lancé, toutes apps — DÉRIVÉ de detail_registry, aucune ligne par app",
              'wama/common/services/journal.py', 'docs/construction/ia/WAMA_MEMORY.md §9bis'),
    Mechanism('calendar', "Calendrier de l'utilisateur et plages réservées",
              "Le journal sur l'axe du TEMPS — mêmes sources (Médias, Lab, Studio), intervalle "
              "d'exécution reconstruit de RunOutcome + processing_seconds ou des champs de fin du "
              "modèle, création des lots ; PRÉVU : fin des traitements en cours (débit observé, "
              "début lu au gouverneur) et passages de purge ; plus la maintenance planifiée (beat) "
              "et ses plages RÉSERVÉES à durée mesurée (tests nocturnes). Projette, n'écrit rien",
              'wama/common/services/calendar.py', 'docs/construction/ia/WAMA_MEMORY.md §9bis.1',
              annexes=('wama/common/static/common/js/wama-calendar.js',
                       'wama/common/tests/tests_calendar.py')),
    Mechanism('beat_chain', "Enchaînement des étapes de la nuit",
              "Une étape planifiée part à la FIN d'une autre (`after('<entrée>')` dans "
              "CELERY_BEAT_SCHEDULE) : sauvegardes → purge → tests. La fin de l'étape lance la "
              "suivante, réussie ou non ; les sauvegardes incomplètes se refont avant la purge "
              "(`redo_incomplete`) ; un filet laisse passer une étape morte ou trop longue ; "
              "les durées prévues s'apprennent des passages réussis (moyenne mobile des ETA)",
              'wama/common/services/beat_chain.py',
              'docs/construction/architecture/WAMA_VERIFICATION.md §12.14',
              depends_on=('calendar',)),
    Mechanism('scheduled_actions', "Actions programmées (le QUAND)",
              "Programmer le lancement d'une card, d'une sélection ou d'un lot — menu commun, "
              "pastille sur la card, fichier batch (`--when`/`--at`) — depuis UN schéma "
              "(`schedule_params`). L'heure venue, `execute_tool` au nom de l'utilisateur (même "
              "porte que l'assistant) ; placement hors plages RÉSERVÉES ; le ▶ annule sans "
              "confirmation ; jamais de relance d'un élément lancé à la main entre-temps",
              'wama/common/services/scheduled_actions.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6',
              annexes=('wama/common/static/common/js/wama-schedule.js',
                       'wama/common/tests/tests_scheduled_actions.py')),
    Mechanism('global_queue', "File globale GPU (où en est chaque tâche)",
              "Lue, jamais devinée : ce qui tourne au gouverneur, ce que le worker GPU TIENT au "
              "broker (`unacked` : tâche en cours non déclarée, orphelin écarté, différé à son "
              "échéance), ce qui attend dans les listes dans l'ordre de consommation. Heures "
              "prévues = somme de durées MESURÉES (file sérielle) ; place et durée des traitements "
              "des autres, jamais leur titre (une tâche système se nomme). Nourrit le placement "
              "`auto`, la pastille « En file », le calendrier et l'API de l'assistant (`place_of`)",
              'wama/common/services/global_queue.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6',
              annexes=('wama/common/tests/tests_global_queue.py',)),
    Mechanism('rag_gesture', "Ajout au RAG (geste explicite)",
              "Entrée « Ajouter au RAG » du menu « … » (card, sélection, arbre de fichiers) + page "
              "« Mon RAG » ; texte pris au schéma canonique, aucune ligne par app. Pas de "
              "balayage : l'entrée au RAG est un geste, par décision. Surfaces : menu « … » des "
              "cards, arbre de fichiers et assistant (outils `add_item_to_rag` / "
              "`add_file_to_rag`) — le bouton de l'INSPECTEUR, doublon du menu, est retiré le "
              "2026-11-01 (décision de Fabien). UN endpoint, deux gestes de la "
              "brique (`memory.index.add_item_to_rag` / `add_file_to_rag`, 2026-10-14) : un "
              "élément par son texte canonique, un FICHIER remonté à l'élément dont il est la "
              "sortie, sinon lu s'il porte déjà du texte (`reference_comprehension.read_document_text`) "
              "et refusé, en le disant, s'il n'en porte pas. Depuis le 2026-11-26, une PAGE WEB par "
              "son adresse (`add_url_to_rag`, outil de l'assistant), lue par la lecture gardée de "
              "`web_search.read_web_page`. Depuis le 2026-12-02, « Mon RAG » s'alimente par la "
              "card d'entrée v4 COMMUNE, aux ports du nœud « Ajouter au RAG » "
              "(`BuiltinNode.card_ports`) : texte saisi, document du poste ou de la médiathèque "
              "(`add_upload_to_rag`, `add_file_to_rag`), adresse d'une page ; le résultat se dit "
              "dans la card. « Depuis mon RAG » (`wama-rag-pick.js`, route `rag_documents`, outil "
              "`read_rag_document`) joint le texte d'un document lisible au port de CONTEXTE "
              "d'une card, sans le retirer du RAG. Le NIVEAU "
              "d'un document se change après coup (`set_rag_level`, outil `set_rag_document_level`) ; "
              "depuis le 2026-12-01 il se PARTAGE par la modale des cards, sur son ancre "
              "`RagDocument` : unité principale, projet, personnes (ni le public ni une unité "
              "ancêtre, registre `rag`) — à une personne il est PROPOSÉ, et n'entre dans son "
              "rappel qu'après son accord (`ObjectGrant` `offered`, `access_requests.answer_offer`) "
              "; le rappel suit, un redécoupage ne perd rien, le destinataire le voit sur sa page "
              "et l'en retire (`reception.hide`). Depuis le 2026-12-01, le nœud de SORTIE "
              "« Ajouter au RAG » du Studio (`rag_output`, texte seul) : la sortie d'un élément "
              "entre comme l'élément, un texte par `add_text_to_rag`, un fichier par `add_file_to_rag` "
              "— par l'aiguillage UNIQUE des sources (`memory.index.add_sources_to_rag`, 2026-12-03 : "
              "la card et le nœud tenaient chacun le leur), où un refus n'arrête pas les autres",
              'wama/common/static/common/js/wama-card-menu.js', 'docs/construction/ia/WAMA_MEMORY.md §7ter',
              # Le domicile est le JS : c'est LUI qui rend le geste universel (menu « … » global).
              # Les vues sont l'annexe serveur — la seule porte d'écriture offerte à l'UI.
              annexes=('wama/common/templates/common/rag.html',
                       'wama/common/static/common/js/wama-rag-pick.js'),
              symbol='rag/ajouter',
              depends_on=('card_menu', 'memory')),
    Mechanism('qc', 'Contrôle qualité de sortie',
              "Note une sortie par un validateur LLM INDÉPENDANT ; signal relatif, escalade humaine",
              'wama/common/utils/qc.py', 'docs/construction/suivi/ROADMAP.md §16.5',
              standalone="INTENTION CONSIGNÉE, pas une brique morte (ROADMAP §16.5) : le 3ᵉ "
                         "étage de l'échelle des signaux — la MESURE INTERNE — est vide, et ce "
                         "juge l'attend. Mesuré le 2026-09-19 : 0 consommateur, bench compris"),
    Mechanism('text_proposals', "Propositions sur un texte, passage par passage",
              "Une proposition = un passage EXACT, ce qui le remplacerait (ou rien : un simple signalement) et "
              "pourquoi (2026-12-04). Cinq producteurs : le contrôle de cohérence (tout le texte, par "
              "tronçons), une seconde lecture indépendante (`changes`, ses désaccords triés par le modèle "
              "de langage de la card — `judged` sur `llm_utils.judge_readings`, juge indépendant du "
              "second lecteur, 2026-12-05), une consigne donnée dans la page (« raccourcis cette "
              "section »), la PROPAGATION d'une correction enregistrée là où le mot revient, dans le "
              "texte et dans les cards du lot que son auteur peut corriger (`propagate`, 2026-12-05), "
              "et ce que d'autres VARIATIONS d'un plan d'essais ont entendu là où la meilleure version "
              "garde autre chose (source `variation`, 2026-12-21). "
              "La brique `text_proposals` d'une page d'édition les montre "
              "à côté du texte : accepter est un geste d'édition — annulable, enregistré dans la version "
              "corrigée, jamais dans le texte d'origine. Retrouvée par son passage quand le texte bouge "
              "(jumelle JS tenue égale par les tests) ; texte simple ou segments datés. Trois outils pour "
              "l'assistant, par les routes de la page",
              'wama/common/services/text_proposals.py',
              'wama/transcriber/TRANSCRIBER_CORRECTION.md §8.6',
              annexes=('wama/common/static/common/js/wama-text-proposals.js',
                       'wama/common/static/common/js/surfaces/brick-text-proposals.js',
                       'wama/common/tests/tests_text_proposals.py'),
              depends_on=('item_revisions',)),
    # 2026-12-28 (Fabien : « guider la correction manuelle ») : ce qu'il reste à revoir, sans rien savoir d'un texte.
    Mechanism('agreement_review', "Ce qu'il reste à revoir (accord des versions)",
              "Le pur d'une revue guidée : une marque `{level, exact}` par morceau (une phrase, une "
              "proposition, demain une détection), trois crans de filtre (les rouges, rouges et orange, "
              "tout), le prochain morceau à revoir, combien il en reste, sa couleur (celle de l'échelle de "
              "sévérité, deux verts) et ce qu'elle dit. Le cran de départ suit la FIDÉLITÉ que la card "
              "demande (`dataset.fidelity_of`) : un verbatim montre tout, un texte à lire laisse les petits "
              "écarts. Lue par la liste des segments (liseré, mots soulignés, touche N) et par les "
              "propositions d'une page d'édition ; l'accord des segments du moment vient de "
              "`common:surface_agreement`. Deux listes côte à côte (2026-12-29) : chacune choisit sa source "
              "parmi les autres versions de la même entrée et la référence "
              "(`result_evaluation.compared_sources`, `common:surface_compared`), colorée de même",
              'wama/common/static/common/js/wama-agreement.js',
              'wama/transcriber/TRANSCRIBER_CORRECTION.md §8.5',
              annexes=('wama/common/static/common/js/surfaces/brick-segment-list.js',),
              depends_on=('fusion_process', 'marks', 'error_nature')),
    # 2026-12-28 (Fabien : « ce qui est général à tout process sont les vrais/faux positifs/négatifs »).
    Mechanism('outcomes', 'Vrais et faux, positifs et négatifs',
              "Les quatre mots communs de tout résultat comparé à une RÉFÉRENCE, lus des comptes que "
              "chaque mesure porte déjà, par son unité (mot, caractère, seconde, objet) : rien n'est "
              "recompté. Un vrai négatif ne se compte pas (None, jamais zéro) ; entre deux versions sans "
              "référence, on dit « accord », pas « vrai »",
              'wama/common/catalog/outcomes.py', 'docs/construction/ia/WAMA_QUALITE.md',
              depends_on=('text_metrics', 'diarization_metrics')),
    Mechanism('divergence', 'Divergence inter-systèmes',
              "Désaccord entre deux sorties du même travail — signal objectif, sans avis de modèle",
              'wama/common/services/divergence.py',
              'wama/transcriber/TRANSCRIBER_CORRECTION.md §8.3'),
    # 2026-09-23 : la mesure M3 (WAMA_QUALITE) — la première métrique à vérité terrain du dépôt.
    # Elle porte le découpage en mots que la divergence utilisait seule : UN découpage pour tous
    # les signaux de qualité, sinon deux signaux se contrediraient sur le même texte.
    Mechanism('text_metrics', 'Métriques à vérité terrain (WER / CER)',
              "Distance d'une sortie texte à sa RÉFÉRENCE (port `reference_result`) : "
              "substitutions, suppressions, insertions rapportées à la longueur de la référence. "
              "Ne normalise que la casse et la ponctuation — les hésitations restent des données "
              "(verbatim) ; une référence vide rend un taux INDÉFINI, jamais zéro",
              'wama/common/services/text_metrics.py', 'docs/construction/ia/WAMA_QUALITE.md',
              annexes=('wama/common/tests/tests_text_metrics.py',)),
    # 2026-12-28 (Fabien : « comment distinguer un vrai mot manquant d'un mot de liaison, une hésitation… ») :
    # le compte des erreurs ne bouge pas, chacune reçoit une nature.
    Mechanism('error_nature', "Nature d'une erreur de mot, et les taux « parole claire » et « cohérence »",
              "Range chaque erreur du WER sous UNE nature (hésitation, répétition, graphie admise, phrase "
              "écrite un peu plus loin, acquiescement, écrit autrement, liaison, passage manquant, boucle du "
              "moteur, mot porteur de sens) — le taux « verbatim » ne change pas — et rend les taux dérivés, "
              "chacun DÉCLARÉ par ce qu'il ne compte pas (`RATES`) et égal à la somme du reste ; « parole "
              "claire » ne garde que ce qu'une personne dit seule. `only_minor` : LA règle du petit écart, ce que « cohérence » "
              "ne voit pas (propositions de correction et accord des versions). "
              "Vocabulaire fr et en ; une autre langue rend None, rien n'est masqué. Gardée "
              "dans le détail de la mesure (`EvaluationSpec.spoken`), jamais une échelle de plus",
              'wama/common/services/error_nature.py', 'wama/transcriber/TRANSCRIBER_CORRECTION.md §8.4',
              annexes=('scripts/reports/build_transcription_natures.py',),
              depends_on=('text_metrics',)),
    # 2026-11-05 : la card 399 du Writer — une date de naissance écrite par l'assistant dans la
    # consigne d'un CV, absente du PDF. Même nature que les contrôles de sortie de l'assistant.
    Mechanism('source_facts', 'Faits vérifiables sans source (année, courriel, téléphone)',
              "Ce qu'un texte écrit par un modèle affirme de vérifiable sans modèle — une année, une "
              "adresse électronique, un numéro de téléphone — confronté aux SOURCES qu'il avait sous "
              "la main ; rend ce qu'aucune ne porte. La boucle de l'assistant refuse ainsi, AVANT "
              "l'outil, un appel qui ÉCRIT une donnée inventée (`assistant_engine."
              "_unsourced_write_facts`) : contrôle, pas consigne",
              'wama/common/utils/source_facts.py', 'docs/construction/ia/WAMA_LLM.md',
              annexes=('wama/common/tests/tests_unsourced_links.py',)),
    Mechanism('word_anchoring', 'Ancrage d\'un texte sans temps sur des mots horodatés',
              "Étage A de l'alignement forcé, SANS modèle : un texte fait ailleurs (export Sonal, "
              "texte) retrouve l'heure de chacun de ses mots parmi ceux d'une sortie ASR de la même "
              "audio — plus longue sous-suite commune des mots (RapidFuzz `Indel`, jamais "
              "Levenshtein, qui substitue aux ex-aequo et décale la suite). Chaque mot dit la "
              "qualité de son temps : `exact`, `estimated` (dans la durée réelle des mots corrigés), "
              "`interpolated` (rien en face). Étage B (`refine_turns`) : un aligneur ACOUSTIQUE "
              "(contrat `ForcedAlignmentBackend`, choisi au catalogue par sa tâche `alignment` et sa "
              "langue) reprend les seuls mots estimés, par fenêtres que tiennent leurs voisins sûrs, "
              "coupées entre deux mots au-delà de sa capacité ; ils deviennent `aligned`. Le module "
              "ne charge aucun modèle : il reçoit le geste d'alignement — le CHARGEMENT (choix au "
              "catalogue, installation par la route, fenêtres d'audio) est la brique "
              "`acoustic_alignment`, commune au transcriber et à l'avatar 3D, qui met aussi en "
              "doute un mot daté à cheval sur une pause de la voix (2026-11-03) et, dans une langue "
              "sans aligneur, prend les heures d'une seconde écoute (2026-12-04). Bornes "
              "(`move_boundary`, `split_turn`) : déplacer la jonction de deux tours ou couper un "
              "tour, toujours ENTRE deux mots et sans en perdre un — un texte corrigé se réancre "
              "d'abord sur la référence ASR. Plage (`replace_span`) : une plage retranscrite "
              "remplace les mots qui s'y disaient, ou remplit un blanc d'un tour neuf",
              'wama/common/services/word_anchoring.py', 'wama/transcriber/TRANSCRIBER_CORRECTION.md §10.5',
              annexes=('wama/common/tests/tests_word_anchoring.py',
                       'wama/common/services/acoustic_alignment.py',
                       'wama/common/tests/tests_acoustic_alignment.py',
                       'wama/common/backends/forced_alignment_base.py',
                       'wama/common/backends/wav2vec2_aligner_backend.py'),
              depends_on=('text_metrics',)),
    Mechanism('result_evaluation', 'Évaluation d\'un résultat contre sa référence',
              "Une app DÉCLARE son évaluation (`register_evaluation` : champ de la référence, "
              "lecture du résultat et de la référence, modèle, métriques) et la brique fait le "
              "reste : pose la référence sur un élément OU un lot (un seul fichier, partagé), "
              "mesure, conserve la mesure par élément (`ResultEvaluation` — modèle, échelle, "
              "sens, identité de la référence : ce que l'indice interne des modèles agrégera) et "
              "compare les modèles d'un lot (taux de CORPUS, et dit quand les références "
              "diffèrent). SANS référence, l'accord entre moteurs d'une même entrée (M1 deux à "
              "deux, médiane M6, jamais de « meilleur »). Va avec la capacité "
              "`has_reference_result` — un test refuse l'une sans l'autre. 2026-10-22 : les "
              "MESURES SANS RÉFÉRENCE d'une sortie (`register_check`), déclarées par process "
              "(`ProcessSpec.checks`), jouées par le squelette, gardées sur la ligne du process et "
              "montrées par la bande des process et la face « Évaluation » — la part de la parole "
              "qu'une transcription couvre, avec « Relancer avec » le modèle local. 2026-12-22 : le "
              "PLAN D'ESSAIS — une référence vaut pour toute la famille (`reference_family`), la "
              "meilleure version n'a aucun producteur (`best_versions` : clé vide, texte et "
              "locuteurs), se nomme « Meilleure version » et se compare à ses variations dans la "
              "ligne du lot (`with_family_source`)",
              'wama/common/services/result_evaluation.py', 'docs/construction/ia/WAMA_QUALITE.md',
              annexes=('wama/common/tests/tests_result_evaluation.py',
                       'wama/common/static/common/js/wama-evaluation.js',
                       'wama/common/templates/common/_batch_evaluation_line.html',
                       'wama/common/templates/common/_batch_agreement_line.html'),
              depends_on=('text_metrics', 'divergence')),
    # 2026-09-30 : « qui a dit quoi » et « qui parle quand » — mesures rangées sous le modèle qui
    # ATTRIBUE les locuteurs (le diariseur), jamais sous le moteur ASR.
    Mechanism('diarization_metrics', 'Métriques de diarisation à vérité terrain (cpWER / DER)',
              "cpWER : un WER où le mot prêté au mauvais locuteur compte (appariement optimal des "
              "locuteurs) ; DER : parole manquée + fausse alarme + confusion sur le temps "
              "(pyannote.metrics). Une mesure sans objet (sortie non diarisée, pas de temps) rend "
              "None, jamais zéro",
              'wama/common/services/diarization_metrics.py', 'docs/construction/ia/WAMA_QUALITE.md',
              annexes=('wama/common/tests/tests_diarization_metrics.py',),
              depends_on=('text_metrics',)),
    # Rattaché le 2026-08-27, en même temps que son extension aux skills : la brique existait
    # depuis longtemps sans figurer sur la carte — donc invisible à qui cherche « qu'est-ce qui
    # contrôle la doc ? ». C'est précisément le trou que ce mécanisme sert à fermer ailleurs.
    Mechanism('docs_integrity', 'Intégrité doc → code',
              "Vérifie que chaque chemin, ligne et renvoi .md cité par la doc ET par les skills "
              "existe encore ; gate nocturne sur les CIBLES distinctes, pas sur les références. "
              "`--closes <commit>` (ou une plage, ou un message) classe les lignes OUVERTES de toute la doc par "
              "ressemblance avec un livrable : celles qu'il vient peut-être de solder ; un hook git en "
              "montre cinq après chaque commit, sans jamais bloquer. Une décision qui attend porte un "
              "identifiant (`decision:<nom>`), déclaré à une seule ligne et cité par le commit qui la solde",
              'wama/common/management/commands/check_docs.py', 'AGENTS.md §Fichiers de référence',
              annexes=('wama/common/doc_open_items.py', 'scripts/closes_reminder.py',
                       'scripts/git-hooks/reference-transaction', 'wama/common/tests/tests_check_docs.py'),
              symbol='check_docs'),      # nommée par une CHAÎNE, jamais importée — cf. plus bas
    # 2026-09-11 : la liste des docs de référence vivait en double (table d'AGENTS.md +
    # `check_docs.DOCS`) ; le lecteur de doc en aurait fait une troisième. UNE déclaration.
    # 2026-09-19 (question de Fabien : « Encore des termes en français... Comment arrêter ça ? »).
    # La règle de langue existait depuis le 22/08, durcie le 14/09, et elle a dérivé quand même :
    # elle demandait de s'en SOUVENIR. Ce mécanisme la rend mesurable — et donc opposable.
    # Quatre briques livrées les 15-18/09 et restées HORS de la carte — relevé listé comme reste
    # depuis plusieurs sessions, fermé le 2026-09-19. Elles étaient invisibles à qui cherche
    # « qu'est-ce qui sert les modèles cloud ? » ou « où vit le chiffrement des clés ? », et c'est
    # exactement le trou que ce registre existe pour fermer (cf. l'entrée `docs_integrity`).
    Mechanism('cloud_models', 'Modèles DISTANTS au catalogue',
              "`served_elsewhere` dit quels modèles sont LE MÊME, servi ailleurs (dépôt du Hub déclaré). "
              "Un modèle servi par une clé d'API entre au catalogue comme les autres (ligne "
              "`<source>:<id>`, `execution='cloud'`, le modèle porte son moteur et le fournisseur "
              "s'en DÉRIVE) : découverte par la clé de CHAQUE utilisateur (`GET /models` à "
              "l'enregistrement), le catalogue porte l'UNION, et `retire_unlisted` MARQUE ce que la "
              "source ne liste plus au lieu de le supprimer — une clé qui ne voit plus un modèle ne "
              "prouve pas qu'il a disparu. Ces lignes n'entrent au tirage que par "
              "`select_model(cloud_keys=…)`. Depuis le 2026-12-02 : après une LECTURE de la liste "
              "du fournisseur, la ligne qu'aucune clé n'ouvre reçoit la marque `unlisted_at` et son "
              "manifeste SORT du corpus (`models.unlisted_q`, comme une désinstallation) — le "
              "retrait d'une clé par son compte ne marque rien ; et un fournisseur qui répond "
              "« modèle inconnu » (404) fait relire ses clés tout de suite (`note_unknown_model`, "
              "une fois par dix minutes, une fois par jour pour le même modèle) — sans attendre "
              "la sonde nocturne. Depuis le 2026-12-14, le niveau « cloud si WAMA est saturé » "
              "ouvre ses distants au tirage QUAND le modèle local tiré l'est (`local_is_saturated` : "
              "il ne tient pas en VRAM et la carte ne se libère pas dans le délai du compte) — la "
              "bascule vit dans le tirage commun (`auto_model.relieved_by_cloud`)",
              'wama/model_manager/services/cloud_models.py',
              'docs/construction/suivi/ROADMAP.md §8d',
              annexes=('wama/model_manager/tests/tests_cloud_models.py',)),
    # 2026-10-14 (ROADMAP §8d étape 3, décision de Fabien : « un fonctionnement unique, commun et
    # centralisé ») : cinq endroits géraient un refus de débit chacun à sa façon, aucun ne comptait.
    Mechanism('source_quota', 'Quotas des services externes',
              "UNE brique pour tout service externe qui limite son débit : la NOTE de saturation "
              "(un refus récent ou une panne écarte la source du tirage automatique), le COMPTE "
              "de chaque appel servi par (source, portée de la clé, modèle) sur une fenêtre "
              "glissante, et les PLAFONDS — déclarés au registre des sources "
              "(`ExternalSource.quotas`, par source ou par groupe de modèles) ou APPRIS (annoncés "
              "dans les en-têtes de réponse, sinon au premier refus réel). Un modèle dont le quota est atteint sort du tirage AVANT le "
              "refus. Portée = la CLÉ (personnelle, ou d'instance partagée par tous). Le "
              "RALENTISSEUR (2026-12-01, `wait_for_room`) : pour une source qui impose un rythme "
              "(arXiv, une requête toutes les trois secondes), chaque appel réserve son créneau "
              "dans le cache partagé, d'un processus à l'autre. La note vaut aussi pour l'Ollama "
              "LOCAL depuis le 2026-12-21 (`llm_utils.note_provider_failure`) : un modèle qui se "
              "tait sort du lot de l'assistant",
              'wama/common/services/source_quota.py',
              'docs/construction/suivi/ROADMAP.md §8d',
              annexes=('wama/common/tests/tests_source_quota.py',)),
    # 2026-11-17 (Fabien : « une nouvelle tentative automatique à l'installation […] avec une courte
    # pause pour ne pas surcharger les requêtes vers les sources ») : trois boucles de reprise
    # vivaient chacune à sa façon, aucune dans les pilotes d'installation.
    Mechanism('network_retry', 'Reprise après une panne passagère d\'une source',
              "UNE règle pour reprendre un appel à une source externe : ce qui se reprend (connexion "
              "impossible, coupée ou trop lente ; `LocalEntryNotFoundError` du Hub ; HTTP 408, 425, "
              "429, 5xx) et ce qui ne se reprend JAMAIS (401, 403, 404, une faute de la demande) ; "
              "des pauses courtes et croissantes (10 s puis 30 s) ou l'attente que la source "
              "demande (`Retry-After`, plafonnée) ; la dernière erreur remonte telle quelle. "
              "Adoptée par chaque pilote de la route d'installation (`model_installer.retrying`, "
              "qui dit l'attente à la mesure), la lecture du Hub de la prospection (une reprise) et "
              "la préparation des corpus d'évaluation. Depuis le 2026-12-25 (décision de Fabien) : "
              "la REPRISE D'UNE PASSE en fin de passe (`retry_rounds`, tours espacés, au plus le "
              "réglage « Échecs passagers : relances automatiques » de la page « Seuils et limites », "
              "défaut 3), adoptée par les bancs de traduction et de lecture (OCR) et par "
              "l'ordonnanceur de lot (`batch_plan.retake_failures`, échec lu par lancement) ; les "
              "échecs gardés se cumulent (`internal_quality.fold_failed_attempts`) ; et ce que le "
              "MODÈLE a répondu n'est jamais une panne, "
              "même en HTTP 500 (la boucle coupée par Ollama, `MODEL_ANSWER_SIGNATURES`)",
              'wama/common/utils/network_retry.py',
              'wama/model_manager/PROSPECTION_PIPELINE.md',
              annexes=('wama/common/tests/tests_network_retry.py',),
              depends_on=('model_installer',)),
    Mechanism('secret_crypto', "Chiffrement RÉVERSIBLE des secrets d'utilisateur",
              "Les clés d'API de fournisseurs cloud sont chiffrées en base, pas hachées : WAMA doit "
              "les RELIRE pour appeler le fournisseur à la place de l'utilisateur. Clé DÉRIVÉE de "
              "`SECRET_KEY` par HKDF avec une étiquette d'usage (décision Fabien : pas de clé de "
              "plus dans `.env`) — on ne chiffre pas avec la valeur qui signe les sessions. "
              "⚠ La rotation de `SECRET_KEY` est le piège : le déchiffrement essaie la courante "
              "puis les `SECRET_KEY_FALLBACKS`, dont `rotate_secrets` ne garde que TROIS. "
              "Depuis le 2026-11-25 la même clé chiffre aussi des DONNÉES PERSONNELLES du profil "
              "(`EncryptedPersonalField` : établissement, qualité — jamais un champ que WAMA "
              "cherche en SQL) ; une valeur d'avant le chiffrement se lit telle quelle",
              'wama/common/utils/secret_crypto.py',
              'docs/construction/suivi/ROADMAP.md §8d',
              annexes=('wama/accounts/tests/tests_api_keys.py',)),
    Mechanism('mcp_server', 'Serveur MCP (adaptateur mince sur tool_api)',
              "Un seul contrat d'outils pour TOUS les cerveaux (Ollama, Claude Code, Albert, un "
              "IDE) : `tools/list` = le registre filtré par `tool_accessible`, `tools/call` = "
              "`execute_tool` — LA porte unique. Adaptateur MINCE : aucun protocole maison, "
              "`tool_descriptions()` dérive déjà nom/description/schéma. DEUX surfaces, DEUX "
              "process : `wama` (prod) et `wama-dev`, jamais chargés ensemble. Client de la "
              "surface `wama` : l'abonnement Claude Code (2026-10-23) ; les deux process sont "
              "ARRÊTÉS à chaque relance (`start_wama_prod.sh`, ils survivaient avec du code "
              "périmé) ; la mesure d'accès : `llm_gateway_check --provider claude_code`",
              'wama/common/services/mcp_server.py',
              'docs/construction/suivi/ROADMAP.md §8d',
              annexes=('wama/common/management/commands/run_mcp_server.py',
                       'wama/common/tests/tests_mcp_server.py')),
              # Déclaré « autonome » (point d'entrée de process, importé par personne) jusqu'au
              # 2026-09-22 : depuis, `mcp_client` lui emprunte le chemin d'endpoint (`MCP_PATH`)
              # — un consommateur, donc plus autonome (garde `tests_catalogues`).
    Mechanism('dev_tools', 'Outils de DÉVELOPPEMENT (surface MCP « wama-dev »)',
              "Rôles wama-dev-ai (librarian, model, scout, integrator, codegen) et bac à sable "
              "d'apps, exposés à un client MCP. ⚠ JAMAIS chargé dans le process de PRODUCTION "
              "(ROADMAP §16 : défense en profondeur > scope de jeton) — ni dans `TOOL_REGISTRY` ni "
              "importé par `tool_api` ; seul `run_mcp_server --surface dev` l'importe, et "
              "`tests_mcp_dev_tools` le garde. Les rôles écrivent une PROPOSITION dans "
              "`wama-dev-ai/outputs/` et n'appliquent rien. Outils d'INSPECTION réservés aux "
              "administrateurs (`dev_inspect` : base en lecture, logs, code ; colonnes "
              "sensibles jamais rendues). Depuis le 2026-12-26 (palier 1), ce qu'une proposition du "
              "rôle `task` ÉCRIT se lit à la ZONE de son fichier (`dev_write_rules` : généré, route et "
              "dev profond refusés, jumelle du bac à sable et correctif écrits après l'explication et "
              "le « oui » d'un administrateur), se prouve par un test lancé après l'application, "
              "s'annule (`dev_undo_task`) ; git en lecture pour l'assistant et Claude Code lancé par WAMA",
              'wama/common/services/dev_tools.py',
              'docs/construction/suivi/ROADMAP.md §8d',
              annexes=('wama/common/services/dev_inspect.py',
                       'wama/common/services/dev_write_rules.py',
                       'wama/common/tests/tests_mcp_dev_tools.py',
                       'wama/common/tests/tests_dev_inspect.py')),
    Mechanism('development_models', 'Modèles de NIVEAU DÉVELOPPEMENT (bridage « qualité max »)',
              "UN domicile pour « quel modèle a le droit de travailler sur le code » : plancher "
              "sur le score coding du banc tiers (≥ 40) + déclaration explicite pour le seul "
              "distant non mesuré (albert:gpt-oss-120b), curseur imposé à 100 (réflexion), "
              "distants SOUVERAINS admis dès « cloud si saturé », et REFUS lisible plutôt qu'un "
              "petit modèle en repli. Lu par la surface de développement et par les rôles "
              "wama-dev-ai (`role_utils.resolve_model`) ; l'assistant ne BASCULE plus de modèle "
              "(bridage levé le 2026-10-12), mais un outil dev_* appelé sans la compétence dev la "
              "charge (2026-10-30, `assistant_engine._load_dev_competence`, par "
              "`is_development_step`), et le fil s'en souvient — décision Fabien 22/09 "
              "après un tour réel où qwen3.5:4b inventait des jumelles. SECOND PLANCHER au même "
              "domicile (29/09) : `AGENT_CODING_FLOOR` (30) borne le tirage AUTOMATIQUE de tout tour "
              "d'assistant OUTILLÉ, et `escalation_model` choisit le modèle qui REPREND un tour "
              "inventé (`assistant_engine._invented_turn`). Le lot de l'assistant RÉPOND sans "
              "attendre (`responsive_lot`, 2026-12-21) : distants admis et locaux déjà chargés "
              "d'abord, sinon les locaux qui tiennent seuls sur la carte (`fits_alone`)",
              'wama/common/services/development_models.py',
              'docs/construction/ia/WAMA_LLM.md',
              annexes=('wama/common/tests/tests_development_models.py',)),
    Mechanism('mcp_client', "L'assistant, CLIENT MCP de la surface de développement",
              "Le moteur de l'assistant RELAIE les outils `dev_*` (rôles wama-dev-ai, bac à "
              "sable) à la surface « wama-dev » par le protocole — process séparé, §16 tenu : "
              "rien n'est importé, la porte (droits à chaque appel, arguments admis) reste celle "
              "du serveur. Annoncés aux seuls développeurs/admins ; serveur absent = aucun outil, "
              "l'assistant répond quand même. Étape 5 de §8d, moitié dev (2026-09-22). Il "
              "porte l'adresse et le jeton de TOUTE surface (`surface_url`, `api_key`), lus aussi "
              "par l'abonnement Claude Code et la mesure (2026-10-23)",
              'wama/common/services/mcp_client.py',
              'docs/construction/suivi/ROADMAP.md §8d',
              annexes=('wama/common/tests/tests_mcp_client.py',)),
    Mechanism('mcp_external', "L'assistant, client MCP de programmes EXTERNES (Blender…)",
              "Un serveur MCP écrit par un tiers : DÉCLARÉ au registre des sources externes (famille "
              "`mcp`, commande stdio ou adresse) ou AJOUTÉ par un administrateur sur « Serveurs MCP », "
              "par son adresse. Une session par tour (`one_session_per_turn`), sa clé d'instance en "
              "en-tête, sa liste lue en entier. Réservé aux administrateurs ; tout outil dont on ne "
              "SAIT pas qu'il ne fait que lire attend l'accord, montré l'appel ENTIER et sa raison "
              "(`pending_actions`, relais « external ») — pour un serveur ajouté, seul ce qu'un "
              "administrateur a validé, tant que le serveur ne change pas l'outil ; aucune variable de "
              "WAMA ne part chez le tiers (2026-12-24). MODE AUTO des accords (réglage « Accords », "
              "2026-12-25) : un outil dont la source déclare l'argument de code (`mcp_code_args`) part "
              "seul quand `code_risks` — lecture AST par LISTE BLANCHE, comme `source_safety` — n'y "
              "relève rien : constructions et noms en liste blanche (types de nœuds, intégrées pures, "
              "aucune liaison d'une intégrée ni d'attribut d'introspection), modules et espaces d'appels "
              "déclarés (`mcp_code_gates`), aucun nom risqué hors d'un déplacement déclaré ou d'un retrait "
              "qu'une COPIE prise avant l'action rend réversible (`saved_before`, `mcp_backup`). LE REGARD "
              "(`mcp_inspect`, 2026-12-25) : un script de WAMA exécuté dans le programme, qui rend des vues "
              "et des défauts MESURÉS après chaque action, et à la demande (`mcp_<source>_inspect`)",
              'wama/common/services/mcp_external.py',
              'docs/construction/suivi/ROADMAP.md §8d',
              annexes=('wama/common/mcp_views.py', 'wama/common/services/ui_smoke_mcp.py',
                       'wama/common/program_scripts/blender_inspect.py')),
    Mechanism('identifier_language', 'Langue des identifiants (budget)',
              "Relève par AST les identifiants de code FRANÇAIS (classes, fonctions, arguments, "
              "variables, alias d'import ; accents = signal certain) et les borne par un BUDGET "
              "QUI NE PEUT QUE DESCENDRE : aucun chantier de renommage exigé, mais l'AJOUT "
              "devient impossible. Les méthodes `test_*` sont la seule exemption de doctrine ; "
              "les noms de classes de test le sont par défaut (zone grise, `--strict-classes` "
              "en donne le chiffre). Le test refuse aussi un budget qui garde de la MARGE — une "
              "marge est une autorisation d'en ajouter",
              'wama/common/management/commands/check_identifier_language.py',
              'AGENTS.md §Langue des identifiants',
              annexes=('wama/common/tests/tests_identifier_language.py',),
              symbol='check_identifier_language'),
    Mechanism('docs_catalog', 'Catalogue & lecteur de docs',
              "Déclare les docs de référence (famille, AUDIENCE, journal) et les rend lisibles "
              "depuis WAMA en lecture seule (page `docs`, admins) ; `check_docs` en dérive sa "
              "liste, et un test refuse que la table d'AGENTS.md cite un doc non déclaré. Sert "
              "aussi la doc DÉVELOPPEUR : ses faits (`dev_docs.py` : parcours, registres, API "
              "des briques lue par AST), écrits en `.md` par les plans. Le JOURNAL y entre seul, un "
              "fichier par mois : `manage.py roll_status` y range, mot pour mot, les blocs anciens du "
              "point d'étape",
              'wama/common/docs_catalog.py', 'AGENTS.md §Trois docs, trois publics',
              annexes=('wama/common/dev_docs.py', 'wama/common/doc_journal.py',
                       'wama/common/management/commands/roll_status.py',
                       'wama/common/tests/tests_docs_catalog.py')),
    # 2026-09-11 : 1ʳᵉ pièce de la mécanique des docs dérivées (ROADMAP §25) — les vérités
    # terrain des registres injectées dans les .md, au lieu d'y être recopiées.
    Mechanism('fact_tags', 'Faits en ligne (balises de registre)',
              "Une balise `WAMA:FAIT(registre/clé/champ)` dans un .md va chercher sa valeur dans "
              "le registre (`Registry.entries`) ; `doc_facts` la régénère, `--check` la "
              "confronte, et une balise qui ne se résout pas est CASSÉE. Généralise les blocs "
              "`WAMA:FAITS` (une fonction par fait) à n'importe quel champ de registre",
              'wama/common/fact_tags.py', 'docs/construction/suivi/ROADMAP.md §25',
              annexes=('wama/common/tests/tests_fact_tags.py',)),
    Mechanism('doc_sections', 'Marquage des sections de doc',
              "Une balise `WAMA:SECTION(audience=…; type=…; nature=…; etat=…)` sous un titre dit "
              "à qui la section parle (développeur, utilisateur), quel genre de texte elle est "
              "(tutoriel, guide, référence, explication) et si elle CONSTATE ou VISE ; une "
              "sous-section hérite. `check_docs` contrôle le vocabulaire et la double "
              "vérification (constat ⇒ ✅, intention ⇒ 🔄/⏳) ; `extract` sert les docs dérivées",
              'wama/common/doc_sections.py', 'docs/construction/suivi/ROADMAP.md §25',
              annexes=('wama/common/tests/tests_doc_sections.py',)),
    Mechanism('doc_plans', 'Docs dérivées par plan',
              "Un PLAN déclaré dans le catalogue des docs (extraits de sections marquées + faits "
              "de registre) produit un `.md` versionné, écrit par `doc_facts` ; `--check` refuse "
              "un fichier qui n'est plus ce que son plan produit — la confrontation doc → doc, "
              "gratuite parce que la dérivation est mécanique. Pour l'UTILISATEUR, une PORTE "
              "registre retient les intentions et ce que le registre ne confirme pas",
              'wama/common/doc_plans.py', 'docs/construction/suivi/ROADMAP.md §25',
              annexes=('wama/common/tests/tests_doc_plans.py',)),
    Mechanism('templates_integrity', 'Intégrité des gabarits',
              "Attrape la famille de fautes qui a récidivé SEPT fois : le commentaire `{# … #}` "
              "MULTI-LIGNE, que le lexer de Django (pas de re.DOTALL) rend en TEXTE littéral — "
              "et le nom de balise avaleuse écrit dans un commentaire. Un scan de 5 s contre des "
              "diagnostics qui ont coûté des sessions. Depuis le 01/09, signale AUSSI tout "
              "`{% load %}` vers une bibliothèque de balises absente (garde posée le jour où un "
              "retrait de templatetag a laissé son load — page reader en TemplateSyntaxError)",
              'wama/common/management/commands/check_templates.py', 'AGENTS.md',
              annexes=('wama/common/tests/tests_check_templates.py',),
              symbol='check_templates'),
    # Ces deux-là TOURNENT CHAQUE NUIT (`nightly_scenarios.py:137,145`) et étaient pourtant hors
    # carte — le pire cas : pas une brique morte, une garde active que personne ne trouve en
    # cherchant « qu'est-ce qui contrôle la sécurité ? ». Rattachées le 2026-08-27.
    Mechanism('dep_vulns', 'Vulnérabilités des dépendances',
              "CVE des paquets INSTALLÉS du venv courant via l'API OSV.dev (pas les requirements, "
              "qui sont des bornes basses). Contrat-cliquet : la dette connue vit dans une "
              "baseline versionnée par venv, toute vulnérabilité nouvelle est rouge",
              'wama/common/management/commands/check_dep_vulns.py', 'docs/construction/suivi/ROADMAP.md §16.10',
              symbol='check_dep_vulns'),
    Mechanism('secret_leaks', 'Fuites de secrets',
              "gitleaks sur l'historique git COMPLET, aucune ligne d'attribution dans les "
              "messages, et vérifie que les hooks git versionnés (pre-commit, commit-msg, "
              "pre-push — ce dernier voit aussi les commits faits par commit-tree) sont en "
              "place et non dérivés : un hook mort est une garde silencieusement absente, donc "
              "rouge et pas warning",
              'wama/common/management/commands/check_secret_leaks.py', 'docs/construction/suivi/ROADMAP.md §16.10',
              symbol='check_secret_leaks'),
    Mechanism('tls_certificate', 'Certificat https servi',
              "Lit le certificat présenté par une vraie poignée de main avec le frontal et rougit "
              "à moins de 30 jours de son expiration : le port 80 redirige vers https, il n'y a "
              "plus de voie de secours en clair",
              'wama/common/management/commands/check_tls_certificate.py',
              'docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md',
              symbol='check_tls_certificate'),

    )),

    *_domain('Contenu & prompts', (
    Mechanism('prompt_pipeline', 'Pipeline de prompts',
              "Traduction/enrichissement centralisés, déclarés par PROMPT_TARGETS ; fichiers de "
              "référence compris et repliés (`reference_field`), lus pour leur CONTENU ou leur "
              "FORME (`reference_reading`, 05/10 — le modèle de mise en page du Writer). Le "
              "CONTEXTE d'une card (port `context_document`, 2026-12-02 : fichiers joints ou "
              "choisis « Depuis mon RAG ») se lit par la même compréhension (`card_context`) et "
              "se donne aux process qui rédigent (`llm_utils.with_context` — images-clés, description, "
              "résumé et cohérence du Describer ; `CONTEXT_RULE`, la règle qu'une consigne suit aussi) ; `reference_field` nomme un champ, un PORT ou une liste des "
              "deux (2026-12-03 : le document de référence ET le contexte du Writer). Une section `[[when <connecteur>]]` d'un skill n'est envoyée qu'à la phrase "
              "qui dit ce mot logique (`prompt_skills.applicable`, `natural_logic.WORDS`, 2026-12-03). "
              "Un STYLE choisi sur la card (`style_field`, skill `style-<slug>`, 2026-12-25) s'ajoute "
              "au skill de l'app, enrichissement coupé compris (`prompt_enrichment.restyle`)",
              'wama/common/utils/prompt_enrichment.py', 'docs/construction/ia/WAMA_LLM.md',
              annexes=('wama/common/utils/app_metadata.py',
                       'wama/common/utils/prompt_pipeline.py',
                       'wama/common/utils/prompt_skills.py',
                       # Les mots des opérateurs logiques (« sauf… »), 2026-12-03.
                       'wama/common/utils/natural_logic.py',
                       # Les skills d'un COMPTE (`common.PromptSkill`, ROADMAP §29, 20/10).
                       'wama/common/services/user_skills.py',
                       # Les mots-clés d'un auteur (`PromptKeyword`, ROADMAP §29 4ter, 27/10).
                       'wama/media_library/keywords.py',
                       'wama/common/utils/reference_comprehension.py',
                       # Le contexte d'une card, lu par la même compréhension (2026-12-02).
                       'wama/common/utils/card_context.py',
                       'wama/common/static/common/js/wama-prompt-chips.js',
                       'wama/common/static/common/js/wama-prompt-enrich.js')),
    # Promu d'`ASSUMED_LOCAL` le 2026-10-16 (« un module assumé qui gagne des consommateurs
    # multi-apps doit repasser en `Mechanism` ») : il servait déjà le pipeline de prompts de TOUTES
    # les apps et l'assistant, sans figurer à la carte — l'assistant, à qui l'on demandait une app
    # de traduction, est parti d'un dépôt externe faute de la trouver. Il devient le moteur de
    # l'app Translator (décision de Fabien).
    Mechanism('translator', 'Traduction de texte',
              "Traduit un texte d'une langue à l'autre : passthrough si source = cible, cache "
              "(clé : modèle, langues, glossaire, texte), glossaire de termes à ne pas traduire, "
              "découpage par paragraphes, `on_chunk` pour l'aperçu « pendant ». Le modèle est "
              "une CLÉ DE CATALOGUE : distante par `chat_with_catalog_model` avec la clé de "
              "l'utilisateur, locale par la voie Ollama gouvernée. Sans modèle désigné (2026-12-20, "
              "décision de Fabien) : pour un compte connu, le TIRAGE COMMUN de la tâche "
              "`translation` (`drawn_translator` → `llm_utils.drawn_llm(task=…)` : notes FLORES+, "
              "distants que son profil ouvre au tirage automatique), `LOCAL_MODEL` (translategemma) "
              "sans compte, quand le tirage ne rend rien, et en REPLI d'un tiré refusé ou muet — "
              "jamais d'un modèle désigné. Le traducteur local passe par le SERVICE DE TRADUCTION (uvicorn "
              "127.0.0.1:8005, à la demande, dans la liste des services ; squelette commun des "
              "services, aucun tenant : le modèle est à l'Ollama hôte, que le gouverneur décharge "
              "lui-même) et, éteint, s'exécute chez l'appelant. `lang_routing` DÉCIDE quand traduire une consigne avant un modèle "
              "qui ne parle pas sa langue ; le service EXÉCUTE. API ÉTROITE d'une app (2026-10-28) : "
              "`translate_text` et `translate_document` — un document TRADUIT EN GARDANT SA FORME, "
              "bloc par bloc, réécrit à sa place par la couche texte commune (`document_text`, "
              "unité `block`) ; c'est elle que le rôle `codegen` reçoit quand le schéma d'une app "
              "déclare la tâche `translation` (`options_query.task` ; la spécialité "
              "`options_resolution` jusqu'au 2026-12-20)",
              'wama/common/utils/translator.py', 'docs/construction/suivi/ROADMAP.md §10',
              annexes=('wama/common/utils/lang_routing.py',
                       'wama/common/translation/service.py',
                       'wama/common/translation/service_client.py',
                       'wama/common/tests/tests_translator.py'),
              depends_on=('llm', 'document_text', 'service_supervision', 'resource_governor',
                          'service_skeleton')),
    Mechanism('llm', 'Accès LLM',
              "Route unique vers les LLM (tiers déclaratifs, sélection catalogue, Ollama local). "
              "`chat_with_catalog_model` (2026-09-30) : un appel désigné par une CLÉ DE CATALOGUE "
              "(`auto`, `ollama:…`, `albert:…`, `anthropic:…`), lue par `model_keys.split_key` — "
              "ce qu'appelle une app dont le réglage « Modèle » est tiré du catalogue (route F4b). "
              "`chat_with_source` (2026-10-01) : l'appel à un fournisseur DÉCLARÉ avec la clé de "
              "l'UTILISATEUR (garde commune `cloud_access`, refus levé avec son statut) — partagé "
              "par l'assistant et les apps, il vivait en privé dans l'assistant. "
              "`auto` y est REFUSÉ : il se tire AVANT l'appel — `auto_model.resolve_model_choice` "
              "dans une app (le chemin de la prévision « Prévu : … »), `modele_par_defaut` hors "
              "app (2026-10-01 : un repli interne faisait annoncer un modèle et en lancer un autre). "
              "La TEMPÉRATURE (2026-10-21) : `None` = celle du MODÈLE, rien n'est envoyé, en local "
              "comme en distant ; une tâche sans réglage passe `STEADY_TEMPERATURE` par son nom. "
              "La GRAINE et le TOP P (2026-10-22) : `seed`, `top_p` explicites, rien d'envoyé sans "
              "réglage, à une source distante compatible OpenAI seulement. "
              "POUR LE COMPTE d'une card (2026-12-10) : `drawn_llm` tire sous « auto » — sous un "
              "select déclaré, le tirage COMMUN du select, local ou distant (aligné le 2026-12-12, "
              "celui de la prévision et de la glu générée) ; sans select, le distant que le profil "
              "ouvre au tirage automatique ; `card_llm_key` / `card_llm` donnent la clé puis "
              "`(nom, fournisseur)` d'un select de modèle de langage, `card_llm_choice` "
              "(2026-12-13) les enchaîne pour une card — clé du LANCEMENT dans un process "
              "(`ctx.setting_model`), le modèle nommé à la route de la tâche — un Ollama sans attendre "
              "sa place sur la carte (`ensure_model(room=False)`) ; `chat_for_user` appelle "
              "les aides (résumé, cohérence, juge, mise en forme) — un distant par "
              "`chat_with_catalog_model` avec le compte, le reste par `llm_chat`",
              'wama/common/utils/llm_utils.py', ''),
    Mechanism('assistant_skills', "Skills de rôle de l'assistant",
              "Posture et domaine de l'assistant (science, design, dev) + rappel du "
              "contexte de laboratoire, déclarés par domaine — distinct de l'enrichissement",
              'wama/common/utils/assistant_skills.py', 'docs/construction/suivi/ROADMAP.md §19.7'),
    Mechanism('tool_trace', "La trace des outils de l'assistant, devenue une mesure",
              "Chaque étape d'outil porte son verdict (`ok`) et sa durée (`seconds`), écrits par "
              "UN constructeur (`step`) pour tous ses écrivains — la boucle, les relances de fin "
              "de tâche, les familles suivies — sous UNE règle d'échec (`result_error`, celle des "
              "refus du tour). Le lecteur (`usage`) agrège par outil : appels, échecs, durée "
              "médiane, erreurs les plus fréquentes, sous-agents compris ; lu par "
              "`manage.py tool_usage` (opération « Outils de l'assistant ») et par la page des "
              "apps (comptes seuls). L'AUTO-DIAGNOSTIC de l'assistant (2026-11-16, "
              "`WAMA_HARNESS §9` chantier 3)",
              'wama/common/services/tool_trace.py', 'docs/construction/ia/WAMA_HARNESS.md',
              annexes=('wama/common/management/commands/tool_usage.py',)),
    Mechanism('claude_code', "Claude Code sur abonnement",
              "Délègue une tâche de développement au CLI Claude Code en headless — "
              "lecture seule par défaut, environnement construit sans la clé API. Pour un "
              "compte, le CLI reçoit la surface MCP `wama` (`--mcp-config` seule lue, jeton "
              "d'API par l'environnement, outils `mcp__wama`) : il voit les outils de WAMA, par "
              "la porte `execute_tool` (2026-10-23). Binaire Windows : ses secrets passent par "
              "`WSLENV`, sans quoi l'interop les perdait — le jeton personnel compris",
              'wama/common/services/claude_code.py', 'docs/construction/suivi/ROADMAP.md §19.3'),
    Mechanism('gateway_identity', "Appariement d'identité de canal",
              "Relie une identité Matrix/Discord à un compte WAMA par code prouvé hors "
              "canal — la garde que tout adaptateur appelle avant d'agir",
              'wama/gateway/services.py', 'docs/construction/suivi/ROADMAP.md §19',
              annexes=('wama/gateway/models.py',)),
    # Un QR ENCODE, il ne PROUVE rien : celui d'appariement épargne la retape du code,
    # la preuve reste la session authentifiée (cf. docstring du module).
    Mechanism('qr', 'Générateur de QR codes',
              "Encode un texte/URL en PNG/SVG (segno, déterministe) — QR d'appariement "
              "de la passerelle aujourd'hui ; enrôlement TOTP et domaine Imager demain",
              'wama/common/utils/qr.py', 'docs/construction/suivi/ROADMAP.md §19'),
    # Ajouté le 2026-11-06 : trois copies privées `_fold` réunies (relevé à la revérification).
    Mechanism('text_fold', "Comparer ce qu'une personne tape",
              "Casse et accents repliés, bords retirés (`fold`) : la recherche de fichiers "
              "(`user_files`), celle des pages (`navigation`) et les commandes de l'assistant "
              "(`assistant_commands`) comparent ce qui est tapé par la même règle",
              'wama/common/utils/text_fold.py', 'docs/construction/ia/WAMA_LLM.md',
              symbol='fold'),
    Mechanism('search_engine', 'Moteur de recherche des listes',
              "UNE règle pour toute recherche de WAMA (2026-12-29, demande de Fabien), des deux côtés : ce qui "
              "est TAPÉ répond par morceaux, sans casse ni accents, mots dans n'importe quel ordre ; sa "
              "TRADUCTION par le service commun (français et anglais, langue du compte, `common:api_search_terms`) "
              "s'y ajoute, par mots entiers, et se DIT (« aussi : tree »). La brique qui porte la recherche tient "
              "une `WamaSearch.session` : barre de filtrage (client, `remote`, `server` par `?also=`), modèles, "
              "fonctions, explorateur et classeurs, listes de choix, sélecteur de médias, banques de la "
              "médiathèque (les résultats traduits s'ajoutent sans doublon), constellations, et les deux MENUS "
              "de l'en-tête (`wama-nav-search.js` : taper le nom d'une page l'ouvre). Ne part pas à la "
              "traduction : une liste de PERSONNES (`data-f-translate=\"0\"`)",
              'wama/common/utils/search_terms.py', 'docs/construction/ui/WAMA_VOLETS.md §10',
              annexes=('wama/common/static/common/js/wama-search.js',
                       'wama/common/static/common/js/wama-nav-search.js',
                       'wama/templates/includes/_nav_search.html',
                       'wama/common/tests/tests_search_engine.py'),
              depends_on=('text_fold', 'filter_bar')),
    Mechanism('assistant_engine', "Moteur de l'assistant IA",
              "Boucle agentique multi-surface (prompts, outils tool_api, local/cloud) — "
              "la vue web et /api/v1/assistant/chat/ en sont des clients. Porte aussi les "
              "SOUS-AGENTS et le COUNCIL (2026-10-29, `WAMA_HARNESS §7.4`) : bornes d'un tour, "
              "verbe `delegate` (vagues parallèles par serveur, agents du registre de 1 à n, "
              "vote / décideur / relecture croisée), réglage « Sous-agents » auto + curseur. Et "
              "ses COMMANDES (2026-11-06, `assistant_commands`) : `/concile`, `/competence`, "
              "`/effort`, `/modele`, `/oublier`, `/code`, `/aide` — déclarées une fois, jouées par "
              "`conversation_turn` pour toutes les surfaces, chacune un geste existant rendu "
              "explicite",
              'wama/common/services/assistant_engine.py', '',
              # wama-avatar.js = le RENDU de l'assistant vocal (avatar 3D navigateur,
              # three.js/TalkingHead, greffé sur WamaApp.Speech — zéro VRAM serveur) : brique
              # FRONT du même mécanisme, donc annexe et pas entrée séparée.
              # wama-avatar-panel.js + _assistant_avatar.html (2026-09-22) = sa PRÉSENCE : le
              # conteneur en tête du volet de TOUTE page (base.html), la préférence durable
              # (`avatar`/`avatar_collapsed` du schéma assistant/params.py), le repli.
              # + le 22/09 (soir) : la VOIX commune (`wama-assistant-voice.js` — phrases, bouton
              # 🔊/🔇/⏹ qui arrête une lecture) et le MINI-CHAT du volet (`wama-assistant-chat.js`,
              # même fil `web` que l'accueil, servi par `views.ai_chat_thread`) : l'assistant se
              # parle depuis toute page, dans l'accordéon « Assistant ».
              # + le 26/09 : UN SEUL RENDU DE CHAT. L'accueil portait le sien (282 lignes écrites
              # à la main) pour le même fil ; il DÉCLARE maintenant la brique (`data-density`
              # full / compact). Et le FLUX (levier 5, `WAMA_LLM §1bis`) : `ai_chat_stream` (SSE)
              # + le portier `_TokenGate` du moteur — la réflexion et les appels d'outils arrivent
              # par le même canal que la réponse, il faut trancher sans attendre la fin.
              # + le 2026-10-10 : l'ÉCOUTE (`wama-assistant-listen.js`) — dictée et CONVERSATION
              # vocale sur les deux densités du chat, transcription LOCALE (`views.speech_to_text`
              # → `/stt` du service vocal, Whisper), reprise de parole si le navigateur annule
              # l'écho. Remplace la dictée du navigateur, qui envoyait l'audio à Google.
              # + le 2026-10-11 : le MOTEUR d'écoute (`common/tts/speech_input.py`) — Albert
              # quand le profil ouvre un modèle de transcription distant au tirage automatique,
              # le local sinon et en repli ; filtre de parole au service vocal (`/speech-only`) ;
              # génériques de sous-titres inventés retirés.
              # + le 2026-10-12 : l'écoute SANS chat (`capture()` de la même brique) — le port
              # « en direct » (Speak) du transcriber s'y rallie et quitte la reconnaissance du
              # navigateur (Google).
              # + le 2026-10-28 : la FIN DE TOUR (`common/tts/end_of_turn.py`) — Smart Turn,
              # ligne du catalogue installée par la route, jugé au service vocal (`/end-of-turn`)
              # après 300 ms de pause : net, il avance ou retient la fin de phrase ; incertain,
              # le silence décide comme avant. + le 2026-11-08 : Smart Turn au contrat commun
              # (`end_of_turn_base`, `SmartTurnBackend`, tenu par le service vocal).
              # + le 2026-12-01 (`WAMA_HARNESS §9` T4) : ce que la page voit ÉCHOUER
              # (`wama-page-errors.js`, monté en tête par `base.html`) arrive à l'assistant — un
              # magasin de travail en cache (`page_errors`), l'outil `get_my_page_errors`, et la
              # ligne du prompt qui dit que la page courante en porte.
              # + le 2026-12-01 au soir (`WAMA_HARNESS §9` chantier 2) : l'ACCORD — une action
              # MARQUÉE (`tool_effect(approval=…)`) ou dite « à confirmer » par son outil est
              # GARDÉE par la boucle (`pending_actions`) jusqu'au « oui » de l'utilisateur.
              # + le 2026-12-06 : « Écouter » DÉCLARÉ par une page (`data-wama-listen`, la voix
              # commune pose les boutons) — la doc par section, l'aide et l'« À propos » des apps.
              annexes=('wama/common/services/assistant_commands.py',
                       'wama/common/services/pending_actions.py',
                       'wama/common/services/page_errors.py',
                       'wama/common/static/common/js/wama-page-errors.js',
                       'wama/common/tts/speech_input.py',
                       'wama/common/tts/end_of_turn.py',
                       'wama/common/backends/end_of_turn_base.py',
                       'wama/common/backends/smart_turn_backend.py',
                       'wama/common/static/common/js/wama-avatar.js',
                       'wama/common/static/common/js/wama-avatar-panel.js',
                       'wama/common/static/common/js/wama-assistant-voice.js',
                       'wama/common/static/common/js/wama-assistant-chat.js',
                       'wama/common/static/common/js/wama-assistant-listen.js',
                       'wama/common/static/common/css/wama-assistant-panel.css',
                       'wama/common/templates/common/_assistant_avatar.html'),
              symbol='run_assistant_turn'),
    Mechanism('page_navigation', "Pages qu'un utilisateur peut ouvrir (« emmène-moi sur… »)",
              "Les pages du menu Applications — apps du catalogue et surfaces déclarées, lues par "
              "`get_app_groups` — filtrées par le DROIT du menu (`accessible_apps`) mais pas par la "
              "préférence d'affichage, qui ne retire aucun droit. Sert l'outil `open_page` ; le chat "
              "web suit la page une fois la réponse dite (`applyActions`, 2026-10-11). Et depuis "
              "le 2026-10-14 les pages du COMPTE (profil, journal, calendrier, catalogues…), "
              "DÉCLARÉES par l'app qui les porte (`register_account_page`) : le menu du compte en "
              "est GÉNÉRÉ, et leur droit est celui de la requête réelle (`can_open_page` : "
              "fermeture au visiteur, politique du chemin, décorateur de la vue) — une garde de "
              "PARITÉ confronte chaque déclaration à la réponse de sa vue. L'INVERSE depuis le "
              "2026-11-28 : `page_at` rend la page où SE TROUVE le compte, lue de l'adresse que le "
              "chat poste avec un tour (mêmes pages, même droit, domaine courant compris) — "
              "l'assistant s'en sert pour préciser sa réponse, jamais pour la restreindre "
              "(`assistant_engine._page_line`, `WAMA_HARNESS §9` S). Depuis le 2026-12-15, les "
              "pages PUBLIÉES de l'accueil (présentations, rapports, archives — "
              "`common/reports.published_pages`, qui GÉNÈRE aussi le menu de l'accueil) y entrent "
              "au droit de leur chemin (`published_entries`), et `page_at` dit l'ÉLÉMENT que "
              "l'adresse désigne (`_element_at` : route déclarée + identifiant entier). Les pages "
              "À PARAMÈTRE depuis le 2026-12-16 : l'ONGLET montré d'une page d'app (« À propos », "
              "« Aide »… — `APP_PAGE_TABS`, la déclaration que la page rend), le DOCUMENT lu, la "
              "page d'ÉDITION d'une card (`/common/surface/…`, la page de l'app qu'elle nomme) ; "
              "`open_page` ouvre chacune (`tab`, un document par son nom, `item` par la règle du ✎ "
              "de la card — `element_pages`)",
              'wama/common/services/navigation.py', 'docs/construction/ia/WAMA_LLM.md',
              annexes=(),
              depends_on=('app_access', 'app_worlds')),
    Mechanism('conversation_store', "Historique de conversation (serveur)",
              "L'historique de l'assistant côté SERVEUR — remplace le localStorage web et le "
              "dict en mémoire de la passerelle (perdus au changement de navigateur / au "
              "redémarrage). COUCHE AU-DESSUS du moteur, jamais une dépendance : "
              "run_assistant_turn continue d'accepter un history explicite (moteur sans état, "
              "testable sans base). Consommé par la vue web ET la passerelle de canaux "
              "(gateway/core, discord_bot) — cf. ROADMAP §19.5. Depuis le 2026-12-04, PLUSIEURS "
              "discussions au web : le menu du chat (`ai_chat_threads`) et l'outil de l'assistant "
              "jouent `act_on_thread` ; le compte retient celle qui est ouverte (`open_key`). "
              "Depuis le 2026-12-06, le MÊME fil partout : un message privé Discord reprend un fil "
              "du web par son numéro (`find`, `key_in`), et l'inverse ; chaque tour garde OÙ il a "
              "été dit (`place_of`, `said_on`, `address_of`) ; un fil de salon (`shared`) ne se "
              "liste ni ne se reprend ; les commandes `/discussions`, `/nouvelle`, `/reprendre`. "
              "Depuis le 2026-12-23, une FAMILLE À AUTEUR (registre `discussions`, "
              "`user_discussions`) : la page « Mes discussions » sur les briques communes (tuiles, "
              "filtre, volet, menu « … »), le partage EN LECTURE par la modale commune "
              "(`ScopedVisibility`) — lue, jamais reprise par qui la reçoit (`read_discussion`). "
              "Depuis le 2026-12-25 : les tours qui COURENT dans une discussion se rangent, un par "
              "marque, et disent ce qu'ils font (`turn_running`, `note_running`, `other_turns`) ; "
              "une discussion s'EXPORTE entière en fichier, rapports des sous-agents compris "
              "(`user_discussions.export`, bouton ⬇ commun), et l'assistant rend un document de "
              "sortie dans les fichiers du compte (`write_document`, outil `make_document`). Depuis le "
              "2026-12-26 : ↑ / ↓ du chat rappelle les 100 derniers messages envoyés de la discussion "
              "(`sent_messages`), et la question d'un tour tué avec son serveur revient au fil "
              "(`record_lost_turns`)",
              'wama/common/services/conversation_store.py', 'docs/construction/suivi/ROADMAP.md §19.5',
              annexes=('wama/common/tests/tests_conversation.py',
                       'wama/common/services/user_discussions.py'),
              # `symbole` : ses clients l'importent par `from wama.common.services import
              # conversation_store` — le compteur d'imports ne voit pas cette graphie (même
              # faux positif que le middleware, cf. plus haut).
              symbol='conversation_store'),
    # Ajouté le 2026-10-18 (Fabien : « l'assistant ne semble pas recevoir de trigger quand un
    # travail est terminé, alors qu'une notification arrive »).
    Mechanism('text_cut', "Un texte coupé là où la place manque",
              "`cut_text(texte, borne, suite)` : le début du texte (au dernier saut de ligne ou au dernier "
              "espace, jamais moins de la moitié de la place), un bloc de code ouvert refermé, puis la "
              "phrase qui dit où lire la suite — une coupe n'est jamais muette. `open_fence` dit le bloc "
              "encore ouvert. Lue par la cloche, les canaux, l'historique resservi au modèle et les outils",
              'wama/common/utils/text_cut.py', 'docs/construction/ia/WAMA_LLM.md'),
    Mechanism('job_follow_ups', "Fin de tâche racontée dans le fil d'origine",
              "La fin d'un traitement (notification `job_done`/`job_failed`, qui DÉSIGNE l'élément) "
              "racontée dans le fil de l'assistant d'où la tâche a été demandée : origine LUE dans "
              "les étapes d'outils persistées (`tool_api.items_of_step`), geste « statut » "
              "RÉELLEMENT joué, sorties déclarées, enregistrement au fil — une fois, sous verrou, "
              "AVANT publication (`tell`). Commun aux surfaces : la passerelle la relève par un "
              "curseur de canal, joint les fichiers, et republie au retour du canal ce que le fil a "
              "raconté (`told_since`) et que le salon ne montre pas ; le "
              "fil WEB par la relève de la cloche (`wama:notifications`), le chat la DIT. Une fin "
              "arrivée PENDANT le tour qui l'a lancée part avec sa réponse (`notices_of_turn`, "
              "joint par `conversation_turn` ; `tell` raconte une seule fois). Et l'entre-deux "
              "(2026-10-20) : les éléments lancés suivis SOUS la réponse, dans l'état de "
              "leur card (`turn_jobs` → `tool_api.job_progress`, `api/ai-chat/jobs/`), leur fin "
              "demandant la relève ; depuis le 2026-11-04, déjà finis aussi (ouverts sur leur "
              "Sortie, au tour comme au rechargement du fil) ; depuis le 2026-11-05, un LOT lancé y "
              "est UNE ligne — l'état de sa card mère (`tool_api.batch_progress`), un seul aperçu "
              "qui suit la dernière fille finie — et UNE fin racontée quand plus rien n'y bouge "
              "(`_tell_batch`), au-delà de 20 éléments seuls « + N autres » vers leur file ; "
              "depuis le 2026-11-06, un élément qui n'est pas une card aussi (`job_families`)",
              'wama/common/services/job_follow_ups.py', 'docs/construction/suivi/ROADMAP.md §19.2',
              annexes=('wama/gateway/core.py', 'wama/common/static/common/js/wama-assistant-chat.js',
                       'wama/common/tests/tests_job_follow_ups_web.py'),
              depends_on=('conversation_store', 'notifications')),
    Mechanism('job_families', "Familles suivies hors des files",
              "Un élément qui n'est pas une card — une installation de modèle (`InstallEvent`), "
              "une exécution du Studio (`StudioRun`) — suivi comme une card par l'assistant et le "
              "calendrier (2026-11-06) : l'app qui POSSÈDE son modèle inscrit sa famille dans son "
              "`ready()` (modèle, outils qui le désignent par `item_id`, ligne de suivi au contrat "
              "de `job_progress`, geste « statut » rejoué à sa fin). Lu par `tool_api.job_progress` "
              "et `items_of_step`, `job_follow_ups` (origine, statut) et le calendrier (début et "
              "avancement d'un élément en cours). La ligne s'écrit UNE fois, card comprise "
              "(`line` : statut normalisé, terminal/ok, progression bornée, 100 à la réussite). "
              "Une famille déclare aussi, si elle le sait, ses éléments EN COURS (`running`, "
              "2026-12-10) : l'état des lieux de la supervision les lit (`ROUTE §10.8`)",
              'wama/common/services/job_families.py', 'docs/construction/suivi/ROADMAP.md §19.2',
              annexes=('wama/studio/services/run_progress.py',),
              depends_on=('job_follow_ups',)),
    Mechanism('source_ingest', 'Ingest de source',
              "Télécharge une source distante vers le FileField, déclaré par WAMA_INGEST. "
              "⭐ Depuis le 2026-10-13 (décision de Fabien) : DÈS LA CRÉATION, hors requête — "
              "récepteur `post_save` sur tout modèle à WAMA_INGEST → tâche `common.ingest_source` "
              "(file default) ; le lancement rattrape un échec et attend un téléchargement en "
              "cours (verrou partagé). `derive` (chemin pointé) DÉCLARÉ dans la spec ; une page "
              "web gardée en `.html` ; nature d'une URL AVANT téléchargement : "
              "`url_ingest.url_nature` (même table que la décision page/média). Depuis le "
              "2026-10-20 : `download_to_user`, l'URL d'une entrée qui n'est pas encore une card "
              "(card d'entrée du Studio) — mêmes primitives, déposée dans l'espace du compte "
              "comme un fichier du gestionnaire ; `declared_mode`, le mode que l'app destinataire "
              "DÉCLARE dans son `WAMA_INGEST` ; `domain_ingest` / `port_url_source` (2026-11-23), "
              "la déclaration du domaine d'une card et le port qui offre l'URL. Depuis le "
              "2026-12-15, une adresse se dépose au SAS sans card, hors requête "
              "(`queue_sas_download` → tâche `common.download_to_sas`, l'utilisateur prévenu) — "
              "même entrée pour le gestionnaire de fichiers et l'assistant",
              'wama/common/utils/source_ingest.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              annexes=('wama/common/utils/url_ingest.py',)),
    # La valeur d'un PORT, lue au lieu d'une colonne nommée (2026-11-24) : six endroits recopiaient
    # la liaison port → champ. Le lecteur d'abord ; le stockage peut changer derrière lui.
    Mechanism('port_fields', "Le champ qui garde la valeur d'un port",
              "Où se range la valeur d'un port d'entrée sur un élément : `register_port_fields` au "
              "`ready()` de l'app, rejoué dans celui des jumelles par `apps_gen` (les seuls écarts "
              "hérités, liste qui ne doit que baisser), sinon le champ "
              "HOMONYME du port (les apps nées d'un manifeste), sinon aucun. `port_value` : un champ "
              "partagé par deux ports (l'avatar, photo OU objet 3D) rend le fichier au port que sa "
              "nature désigne (`input_match.work_token_for`). Un consommateur ne nomme plus de "
              "colonne. Un port SANS colonne garde ses fichiers dans la table commune des entrées "
              "(`ElementInput`, 2026-11-25 : un rang par fichier, `store_port_inputs` / "
              "`port_files`), libérés au retrait, recopiés à la duplication, suivis au transfert ; "
              "une app y DÉCLARE ses ports (`table=`) et lit en repli l'ancienne colonne d'un port "
              "qui l'a quittée (`legacy=`, vidée à l'écriture) ; `store_by_nature` range une "
              "entrée que plusieurs ports se disputent sur celui de sa nature (l'avatar : photo OU "
              "objet 3D), les autres vidés. `element_value` : un NOM de "
              "déclaration (spec du volet, aperçu, réglages surveillés) désigne un champ OU un port "
              "(`watched_value` : d'un port à plusieurs fichiers, chacun compte). Une vue d'ajout, "
              "écrite à la main ou générée, range ce qu'elle reçoit par `store_received_ports`. "
              "Une ligne de la table est l'EMPLOI d'un port (2026-11-29, décision de Fabien du "
              "28/11) : son fichier et ce que la card en fait — `edits`, les gestes posés sur les "
              "pistes de ce fichier, chaque liste sous le nom de sa piste (`store_port_edits` / "
              "`port_edits`, périmés quand le fichier change) ; un port que garde une colonne a "
              "alors une ligne SANS fichier, que tout lecteur d'un fichier ignore, et le jour où "
              "sa colonne rejoint la table son fichier entre dans cette ligne (`adopt_file`). "
              "Le CONTENU texte SAISI (2026-11-29, décision de Fabien du 26/11 : la consigne reste "
              "une valeur, le contenu saisi devient un fichier) : `store_typed_content` en fait le "
              "`.txt` du port de contenu que l'app déclare (`media_paths.typed_content`), à l'ajout "
              "— la vue générée comprise ; `follow_typed_content` réécrit ce fichier quand le champ "
              "texte qui en est le cache est écrit (`source_text` de la spec, ou le cache DÉCLARÉ, "
              "`caches=`, d'une app qui a une consigne à côté — les paroles du composer). Deux "
              "écrivains : une SAISIE de l'utilisateur dans un réglage (`typed=True`, "
              "`batch_views.settings_saved`) prend le chemin d'un texte tapé à la card ou d'un "
              "fichier versé — elle devient TOUJOURS le fichier, celui qu'elle remplace est libéré "
              "(2026-12-02) ; un PROCESS (`task_skeleton._follow_written_content`) ne fait suivre "
              "le fichier que pour un contenu en saisie seule (`app_registry.typed_only`) ou un "
              "port encore sans fichier — un fichier présent se garde, le cache pouvant en être "
              "dérivé",
              'wama/common/utils/port_fields.py', 'docs/construction/ui/INPUT_MODEL_MATCHING.md',
              depends_on=('source_ingest',)),
    # Garde de SORTIE, distincte de l'ingest : l'ingest sait CHERCHER, celle-ci dit OÙ il a le
    # droit d'aller. Séparées parce que tout nouvel appelant réseau doit la traverser, même
    # s'il n'a rien à voir avec WAMA_INGEST.
    Mechanism('url_guard', 'Garde des URL sortantes',
              "Valide toute cible de téléchargement pilotée par une saisie : schéma, "
              "identifiants, et adresses privées/bouclage/lien-local — anti-SSRF ; chaque "
              "redirection jugée avant l'envoi, sans emporter les identifiants chez un autre "
              "hôte ; mode réseau privé admis (`allow_private`, `check_host`) pour une cible "
              "interne par nature — les dossiers distants du gestionnaire",
              'wama/common/utils/url_guard.py', 'docs/construction/exploitation/PROFILES_PERMISSIONS.md'),
    # Distincte d'url_ingest : l'ingest livre un FICHIER aux apps ; celle-ci livre du TEXTE
    # borné à un prompt (recherche sans clé + lecture plafonnée, chaque lecture via url_guard).
    Mechanism('web_search', 'Recherche & lecture web',
              "Recherche internet + page → texte plafonné (octets ET caractères) pour "
              "l'investigation de l'assistant (outils search_web/read_web_page). La lecture "
              "bornée en flux (`read_bounded`, 2026-12-01) est aussi celle d'une page enregistrée "
              "par une card (`url_ingest.fetch_html_page`) : une borne, une lecture",
              'wama/common/utils/web_search.py', 'docs/construction/ia/WAMA_LLM.md',
              symbol='search_web',
              depends_on=('search_engines',)),
    # L'index inverse « fichier → capacités » : cibles par PORT (travail/référence), jamais
    # par input_types à plat ; les mondes s'y déclarent par SONDE (wama_data pousse la sienne).
    Mechanism('intake', 'Intake universel de fichiers',
              "Que peut faire WAMA de ce fichier ? — ports d'app + lot + manifeste + "
              "médiathèque + sondes des mondes (outil assistant inspect_user_file)",
              'wama/common/utils/intake.py', 'docs/construction/ia/WAMA_LLM.md',
              symbol='capabilities_for_path'),
    Mechanism('document_export', 'Export document',
              "Génère PDF (fpdf2) / DOCX (python-docx) depuis les résultats d'app ; et le rendu de "
              "tout texte que WAMA assemble lui-même — titre, en-tête, sections — en Markdown, "
              "texte, PDF ou Word (`render_text_document` : une discussion exportée, le document "
              "de sortie de l'assistant)",
              'wama/common/utils/document_export.py', ''),

    )),

    *_domain('Manifestes & registres', (
    Mechanism('manifests', 'Manifestes',
              "Extraction/validation/projection des 7 kinds vers les registres. Le corpus "
              "versionné suit le registre À CHAUD par UNE porte (`corpus.follow` : installation, "
              "validation d'une proposition, désinstallation — 2026-10-12), que le runner de "
              "tests coupe ; un modèle suivi entraîne, en tâche de fond, les manifestes d'app qui "
              "le citent ou doivent le citer (`corpus.follow_apps`, 2026-11-02). Les DEUX sens "
              "sont gardés contre la perte (`manifests/losses.py`, 2026-11-08) : un export qui "
              "retirerait un fait du fichier actuel, ou une application qui le retirerait des "
              "registres, est refusé sans acceptation explicite (`--accept-losses`)",
              'wama/common/manifests/ingest.py', 'docs/construction/architecture/WAMA_MANIFEST_ARCHITECTURE.md',
              # Annexes complétées le 2026-08-31 (audit) : le dossier `manifests/` entrait au
              # balayage et ces modules — enveloppe, vocabulaire des kinds, table de projection,
              # les 7 kinds builtin — sont le CORPS du mécanisme, pas des voisins.
              annexes=('wama/common/services/library_index.py',
                       'wama/common/manifests/envelope.py',
                       'wama/common/manifests/kinds.py',
                       'wama/common/manifests/projection.py',
                       'wama/common/manifests/builtin/app.py',
                       'wama/common/manifests/builtin/dataset.py',
                       'wama/common/manifests/builtin/function.py',
                       'wama/common/manifests/builtin/library.py',
                       'wama/common/manifests/builtin/model.py',
                       'wama/common/manifests/builtin/pipeline.py',
                       'wama/common/manifests/builtin/project.py',
                       # La porte du corpus à chaud (2026-10-12) et sa garde « une seule porte » ;
                       # sa LECTURE aussi (`corpus_folder`, `corpus_manifests`, 2026-11-17).
                       'wama/common/manifests/corpus.py',
                       'wama/common/tests/tests_manifest_corpus.py',
                       # La garde des deux sens d'écriture (2026-11-08, Fabien).
                       'wama/common/manifests/losses.py',
                       'wama/common/tests/tests_manifest_losses.py',
                       # À QUI EST un élément, enveloppe ↔ ligne de registre, et « seul le
                       # système entre au corpus » (ROADMAP §29, étape 2 — 2026-10-18).
                       'wama/common/manifests/ownership.py',
                       'wama/common/tests/tests_manifest_ownership.py')),
    Mechanism('manifest_proposals', 'Propositions de manifestes (geste « Valider »)',
              "Le cycle sandbox → vérifié → promu (WAMA_MANIFEST_ARCHITECTURE §4) reçoit son "
              "premier appelant (29/09) : un rôle LLM DÉPOSE son manifeste au magasin (bac à "
              "sable), le model manager en montre le PLAN (champs comblés, divergences NON "
              "appliquées, erreurs), « Valider » SUPERPOSE à l'extraction en ne comblant que des "
              "vides (un manifeste brut effaçait la licence) — sauf les valeurs que le kind déclare "
              "REMPLAÇABLES (`ManifestKind.revise` : la version d'une librairie dans un environnement "
              "à part) —, projette, promeut, exporte au "
              "corpus ; « Rejeter » ne passe pas par un_ingest, qui déferait une projection "
              "jamais faite. Depuis le 18/10 (ROADMAP §29) la file lit la DEMANDE de promotion, "
              "plus le privé, et valider rend l'élément au SYSTÈME, plus à l'admin qui valide. "
              "Depuis le 08/11 la FILE est une brique commune (`_proposals_queue.html` + "
              "`wama-proposals.js`), montée sur la page du registre de ce qu'elle propose "
              "(librairies : `kind=library` ; model manager : `kind=model` + backends) — décision "
              "de Fabien du 07/11, WAMA_VOLETS §2 ; la fin d'une tâche qui a proposé ouvre la page "
              "du registre de sa famille (`dev_tools.proposals_page`)",
              'wama/common/manifests/proposals.py',
              'docs/construction/architecture/WAMA_MANIFEST_ARCHITECTURE.md',
              depends_on=('manifests',),
              annexes=('wama/common/tests/tests_manifest_proposals.py',
                       'wama/common/templates/common/_proposals_queue.html',
                       'wama/common/static/common/js/wama-proposals.js',
                       'wama/common/tests/tests_proposals_queue.py',
                       # 2026-12-24 — ce que valider fait ACCEPTER (`ManifestKind.accepts`), rendu.
                       'wama/common/services/ui_smoke_proposals.py')),
    # Entrée créée le 2026-08-31 (audit) : la chaîne était HORS carte — 5 gabarits sur 7 sans
    # domicile ni annexe, dossier hors balayage, donc AUCUN signal possible. 5ᵉ occurrence de
    # la leçon « un dossier hors balayage naît invisible » (cf. doc_facts.py, dossiers_balayes).
    Mechanism('codegen', "Gabarits de génération d'app (marches S2 + B1)",
              "Rend le code CONVENTIONNEL d'une app depuis son manifeste — une cible par "
              "fichier (apps/urls/models/params/tasks/views/templates), consommées par "
              "`app_sandbox substitute` et le write-back ; le hors-convention reste un TROU "
              "NOMMÉ (stubs 501, commentaires [manifest-gen]), jamais un manque silencieux. "
              "Depuis le 02/09 (marche B1 CLOSE), le corps des TÂCHES se COMPOSE aussi : "
              "`backends/__init__.ROUTES` de l'app (nature → callable au contrat commun) "
              "monte au manifeste (processing.backend_routes) et tasks_gen émet l'appel — "
              "import relatif au paquet, la jumelle a CONVERTI (SUCCESS mesuré). "
              "DEUX SAVEURS depuis le 03/09 (2ᵉ app routée, describer) : `RESULT` déclare "
              "ce que les backends produisent — 'file' (le backend écrit output_path) ou "
              "'text' (il REND le texte, la tâche le persiste dans la colonne déclarée et "
              "publie l'aperçu partiel) ; `NATURE_FIELD` nomme la colonne de nature. "
              "⚠ Un fichier substitué doit exposer TOUT ce que les fichiers COPIÉS lui "
              "importent : params_gen émet l'alias `<X> = <X>_JSON` (le models copié importe "
              "la graphie courte — ImportError au rendu de CHAQUE card sinon). "
              "PLUSIEURS PROCESS depuis le 05/10 (le Writer, patron composer, décision n°11) : "
              "le pipeline se lit par la CLÉ (`pipeline_decl` : corpus, sinon brouillons), "
              "`function_specs_gen` écrit FunctionSpec + register_app_pipeline (le process "
              "« Sortie » commun = output_spec), tasks_gen une glu par process (`process=`), "
              "models_gen une colonne par sortie et par port, views_gen `start_process`. "
              "PROCESS COMMUNS depuis le 30/10 (`pipeline_decl.COMMON_PROCESSES` : la Sortie, "
              "l'OCR des scans et des images) — une déclaration lue par les deux générateurs ; une "
              "glu dont la brique ne demande que des noms du manifeste est RENDUE (`renders`), "
              "plus laissée au rôle `codegen`",
              'wama/common/manifests/codegen/templates_gen.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              annexes=('wama/common/manifests/codegen/apps_gen.py',
                       'wama/common/manifests/codegen/urls_gen.py',
                       'wama/common/manifests/codegen/models_gen.py',
                       'wama/common/manifests/codegen/params_gen.py',
                       'wama/common/manifests/codegen/tasks_gen.py',
                       'wama/common/manifests/codegen/views_gen.py',
                       'wama/common/manifests/codegen/function_specs_gen.py',
                       'wama/common/manifests/codegen/pipeline_decl.py',
                       # Ce qu'un manifeste fait entrer dans le code de ces gabarits (2026-11-08,
                       # `WAMA_MANIFEST_SPEC §2.2`) — appelé par les validateurs des kinds.
                       'wama/common/manifests/codegen/source_safety.py')),
    Mechanism('backend_inventory', 'Vivier des backends (registre DÉRIVÉ)',
              "Inventaire des moteurs de WAMA, dérivé À CHAQUE AFFICHAGE des déclarations "
              "`wama/<app>/backends/` (ROUTES/RESULT/NATURE_FIELD + classes BaseModelBackend "
              "trouvées jusque dans les SOUS-MODULES) recoupées au catalogue AIModel. Deux "
              "usages : la vision d'ensemble (12ᵉ registre, page /common/backends/) et le "
              "VOISINAGE que le LLM de la marche B trie pour s'inspirer du backend le plus "
              "approchant (signature « natures → saveur », paquets, VRAM, modèles servis). "
              "Ne stocke RIEN et n'a pas de rafraîchisseur — une page qui DÉRIVE ne peut pas "
              "diverger de ses sources. Ne cite aucune app : il parcourt les apps installées "
              "(le registre ne connaît jamais ses producteurs). "
              "⚠ MISE À JOUR 2026-09-06/07 — le lien FIN EXISTE désormais et `backend_ref` "
              "n'absout plus : le modèle déclare son moteur (`composition.runtime.engine`), le "
              "backend déclare celui qu'il pilote (`ENGINE`) et ce qu'il sert "
              "(`SUPPORTED_MODELS`), et l'inventaire porte les COORDONNÉES D'IMPORT pour "
              "résoudre PARESSEUSEMENT. Mesuré : 108/116 modèles déclarent leur moteur "
              "(14 la veille), 97 résolvent leur backend réel. `backend_ref` ne sert plus "
              "qu'à la PROVENANCE du lien",
              'wama/common/services/backend_inventory.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              annexes=('wama/common/templates/common/backends.html',
                       'wama/common/tests/tests_backend_inventory.py')),
    Mechanism('backend_resolution', 'Résolution de backend par DÉCLARATION',
              "Une app ne demande plus un MODULE, elle demande « le backend qui sait exécuter "
              "ce modèle » : `backend_for_model()` va de `composition.runtime.engine` (moitié "
              "modèle) à `BaseModelBackend.ENGINE` (moitié backend), départagé par "
              "`SUPPORTED_MODELS` quand le moteur est PARTAGÉ — `diffusers` est piloté par 8 "
              "backends, `transformers` par 4. L'import de la classe est CIBLÉ et TARDIF : le "
              "registre reste statique. C'est ce qui rend l'EMPLACEMENT PHYSIQUE des backends "
              "indifférent, préalable à leur passage au substrat transversal. "
              "⚠ Rend None plutôt qu'un tirage quand rien ne tranche — une erreur silencieuse "
              "coûte plus cher qu'un refus ; et ne rend QUE des sous-classes du contrat (le "
              "porteur du démon Ollama n'en est pas un). Depuis le 29/09 la TÂCHE voyage : un "
              "contrat LIANT (`backend_inventory.TASK_CONTRACTS`) écarte un backend qui n'en "
              "dérive pas — un upscaler n'exécute pas un modèle texte→image, même seul sur "
              "`onnxruntime`. L'AUTRE moitié du routage depuis le 05/10 : `route_for_nature` "
              "suit la décision d'APP (`backends/__init__.ROUTES`, nature d'entrée → fonction "
              "au contrat commun), import relatif au paquet appelant — recopiée quatre fois "
              "avant (enhancer, describer, corps émis par tasks_gen, conversion inline) et "
              "contournée par la tâche du converter (`if/elif` à la main). LA PORTE DE "
              "LANCEMENT depuis le 07/10 : `backend_instance_for_key` (instance par clé, clé "
              "posée, clé d'accès d'un modèle DISTANT par `authorize()`) + `run_contract` "
              "(méthode de travail du contrat de tâche, réglages par leur nom de schéma, "
              "fichiers par le nom de leur PORT — la règle de `generic_runner.port_arguments` "
              "un cran plus bas) — une app ne connaît plus ses moteurs, et `tasks_gen` "
              "compose sur elle le corps d'une app qui choisit son modèle par tâche (08/10). "
              "`task=` (04/12) : la tâche DEMANDÉE quand ce n'est pas celle du modèle — un modèle "
              "de langage qui voit lit une page par le contrat de l'OCR",
              'wama/common/backends/manager.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              symbol='backend_for_model',
              annexes=('wama/common/management/commands/check_backend_links.py',
                       'wama/common/tests/tests_backend_inventory.py',
                       'wama/common/tests/tests_backend_contract_routing.py',
                       'wama/common/tests/tests_route_for_nature.py',
                       'wama/common/tests/tests_backend_by_key.py',
                       'wama/common/tests/tests_tasks_gen_model_route.py')),
    Mechanism('backend_proposals', 'Backends PROPOSÉS par un rôle LLM (marche B2)',
              "Le rôle `backend` (wama-dev-ai/run_backend.py) écrit le backend d'un modèle "
              "installé ; ce module le JUGE (forme : contrat, ENGINE, SUPPORTED_MODELS au niveau "
              "module, interdits cache HF / téléchargement ; résolution SIMULÉE par le vivier ; "
              "smoke CPU PAR CONTRAT, `SMOKES`) puis, sur « Valider » au model manager, l'ÉCRIT "
              "dans `wama/common/backends/` — contrôles REFAITS, jamais par-dessus un module écrit "
              "ou retouché à la main (un backend que la route a écrit se REMPLACE, `route_written`, "
              "2026-12-02), rien de commité. Levée ciblée de la règle « l'agent n'écrit pas dans "
              "wama/ » (Fabien, 29/09). Smoke image : deux images DISTINCTES ; smoke parole "
              "(2026-10-02) : un extrait réel des corpus d'évaluation, calé sur la référence, texte "
              "+ segments ordonnés + WER ≤ 75 % (garde-fou contre l'absurde, pas un critère de "
              "qualité) ; smoke restauration audio (2026-12-02) : fichier rendu, audible, de la "
              "durée de l'entrée, puis sous la COUPE du contrat (`restored_under_cut`), puis une "
              "minute par les fenêtres de la porte, mémoire du process bornée (`restored_long`, "
              "`bounded_memory`, 2026-12-16). L'essai tourne dans un dossier courant VIDE : un "
              "fichier qu'une librairie y dépose le fait échouer (`_in_an_empty_folder`, même jour "
              "— le code d'une librairie pip n'est pas lu par les noms appelés, seul le clone d'un "
              "moteur vendorisé l'est). Une erreur d'essai désigne la ligne du module proposé "
              "(`failure_text`), ou l'appel du backend d'où est née une erreur levée dans la "
              "librairie de calcul ; UNE proposition en attente par module, la plus récente "
              "(`pending`)",
              'wama/common/services/backend_proposals.py',
              'wama/model_manager/PROSPECTION_PIPELINE.md',
              depends_on=('backend_inventory', 'model_components', 'result_evaluation',
                          'audio_decode'),
              annexes=('wama/common/tests/tests_backend_proposals.py',)),
    Mechanism('model_components', 'Fichiers des composants DÉCLARÉS',
              "Une CLÉ de catalogue → `{rôle: Path}` des composants de `composition.components`, "
              "dans la révision que désigne `refs/main` ; un manque LÈVE avec son rôle. La moitié "
              "« exécution » de l'anatomie déclarée (l'installation en est l'autre) : un backend "
              "généré l'appelle au lieu de réécrire la recherche de snapshot "
              "(`kokoro_onnx_backend` la codait à la main)",
              'wama/common/utils/model_components.py',
              'wama/model_manager/PROSPECTION_PIPELINE.md'),
    Mechanism('onnx_providers', "Fournisseurs d'exécution ONNX",
              "`onnx_providers()` : CUDA, DirectML, CoreML puis CPU en repli ; `cpu_only` pour un "
              "smoke qui ne dispute pas la carte. Extrait d'`AIUpscaler` le 29/09 au moment où un "
              "second backend onnxruntime arrivait (texte→image) — le module porte aussi la "
              "conversion/inspection de poids ONNX, plomberie de la chaîne modèles",
              'wama/common/utils/onnx_utils.py', 'wama/model_manager/PROSPECTION_PIPELINE.md',
              symbol='onnx_providers'),
    Mechanism('model_declarations', "Passe-plat des déclarations de modèle",
              "Lire la déclaration d'un modèle SANS importer l'app qui la porte : applique la "
              "convention `<paquet de l'app>/utils/model_config.py::<APP>_MODELS` (le paquet que "
              "déclare l'app, dans tous les mondes — `wama_lab.face_analyzer` depuis le "
              "2026-11-08), ne connaît aucune app, et surtout ne touche AUCUNE BASE. "
              "⚠ Le catalogue `AIModel` porte la même information, mais le lire ajouterait une "
              "dépendance ORM à chaque backend — or c'est justement l'absence de Django qui les "
              "rend déplaçables. On lirait la bonne donnée en détruisant la propriété cherchée",
              'wama/common/utils/model_declarations.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              symbol='declaration',
              annexes=('wama/common/tests/tests_backend_inventory.py',
                       'wama/common/tests/tests_face_landmark_detection.py')),
    Mechanism('backend_isolation', "Environnements d'exécution — déclarés, mesurés, construits",
              "Les environnements où un modèle PEUT s'exécuter (`executing_environments` : la "
              "référence d'abord, puis chaque environnement secondaire construit qui a un "
              "service) ; ce que chacun PORTE se mesure (`library_index.environment_has_module`, "
              "`environment_exports` — le `dir()` d'une librairie lu par le Python de "
              "l'environnement, `run_in_environment`, gardé par l'empreinte de son installation), "
              "et l'environnement d'un MODÈLE s'en dérive (`environment_runner.model_environments`). "
              "Un backend n'est grisé que si aucun environnement ne porte tous ses paquets "
              "(`library_index.missing_modules`, la réponse unique du contrat, de l'inventaire et "
              "de son porteur). L'ancienne déclaration `ISOLATION` sur la classe est retirée "
              "(2026-12-07, `REMOVAL_LEDGER`). Un environnement ne naît que d'une librairie validée "
              "par un administrateur : son coût est la VRAM, chaque processus étant un détenteur de "
              "plus. Socle multi-venv (2026-11-11) : les ENVIRONNEMENTS se déclarent une fois "
              "(`WAMA_ENVIRONMENTS` / `WAMA_SERVICE_ENVIRONMENTS` de `scripts/wama_services.sh`, "
              "lus par `service_supervision.declared_environments`) ; un service est lancé avec le "
              "Python de SON environnement par le même lanceur, surveillé par la même surveillance ; "
              "les patches se rejouent dans le venv de l'interpréteur. Disposition d'un venv "
              "MESURÉE (2026-12-06 : `environment_platform` / `environment_site_packages` / "
              "`process_environment`) ; la route des librairies ajoute un environnement "
              "(`add_environment`, venv dans `venvs/<nom>`) et le CONSTRUIT "
              "(`environment_builder.build_environment`, marqueur `BUILDING_MARKER` pendant la "
              "construction) ; le service de l'environnement l'EXÉCUTE (`environment_runner`, "
              "2026-12-07)",
              'wama/common/utils/service_supervision.py',
              'docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md',
              symbol='executing_environments',
              annexes=('wama/common/tests/tests_backend_inventory.py',
                       'wama/common/tests/tests_service_control.py',
                       'wama/model_manager/tests/tests_library_install.py')),
    Mechanism('hf_weights', 'Routage des poids hors HuggingFace',
              "QUATRE leviers pour tenir la règle « modèle principal catégorisé, "
              "sous-dépendances au cache partagé » (ROADMAP §5b), et le choix est imposé par la "
              "LIB, pas par le goût : A `cache_dir=` — B un CHEMIN local (`poids_locaux`) — "
              "C la variable propre à la lib, posée dans settings (`DEEPFACE_HOME`, "
              "`TTS_HOME`, `DOCTR_CACHE_DIR` ; `USE_HUB_KERNELS` coupe le code que transformers "
              "tirerait du Hub à chaque chargement) — D `hf_cache_scope`, DERNIER RECOURS déclaré. "
              "⚠ B vaut pour CHAQUE fichier qu'une lib tire elle-même par son NOM, pas seulement "
              "pour le modèle : les voix de Kokoro partaient au cache partagé au premier usage "
              "(`kokoro_backend.local_voice`, 2026-11-03). "
              "⚠ D restaure l'environnement mais JAMAIS LES FICHIERS : ce que la lib télécharge "
              "pendant la fenêtre reste dans le dossier du modèle — c'est ainsi que "
              "`timm/resnet18` a atterri chez table-transformer. Zéro mutation d'environnement "
              "dans le code aujourd'hui",
              'wama/common/utils/hf_weights.py', 'docs/construction/suivi/ROADMAP.md',
              symbol='poids_locaux',
              annexes=('wama/common/utils/hf_cache.py',
                       'wama/common/tests/tests_hf_cache_routing.py')),
    Mechanism('apply_manifests', 'Application du corpus de manifestes',
              "Le sens ENTRANT du corpus : `manifest_export` écrit les manifestes DEPUIS les "
              "registres, rien ne les appliquait DANS l'autre sens. Sur une installation neuve, "
              "les 16 manifestes de librairies restaient lettre morte. "
              "⚠ Kind par kind, et le choix est de NATURE : `library` est une déclaration pure "
              "(aucune I/O) → appliquée à l'installation ; `model` NON, car le catalogue reflète "
              "le DISQUE et sa vérité est le balayage (déjà périodique) — l'appliquer créerait "
              "des lignes pour des poids absents. Dry-run par défaut",
              'wama/common/management/commands/apply_manifests.py',
              'docs/construction/architecture/WAMA_MANIFEST_ARCHITECTURE.md'),
    Mechanism('output_formats', 'Réglages de sortie (formats, agrandissement)',
              "Source commune des formats+qualités de fichier par domaine (réutilise le vocabulaire "
              "converter) ET leur APPLICATION : `apply_output_settings` enchaîne agrandissement "
              "(image) puis conversion après n'importe quel backend (2026-09-30). L'agrandissement "
              "(`output_upscale`, opt-in `include_upscale`) tire l'upscaler du catalogue — tâche "
              "`upscale`, capacité `scale` = facteur, curseur qualité de l'item — sans nommer ni "
              "modèle ni app ; il vivait dans UN backend (diffusers, LANCZOS ×2), ignoré des autres. "
              "`render_outputs` (2026-10-03) GARDE le fichier d'origine (`<nom>.native<ext>`, champ "
              "`native_outputs` du mixin `NativeOutputsMixin`, déclaré à la rétention) tant que ces "
              "réglages le transforment : le process « sortie » d'une app se rejoue SEUL, sans "
              "regénérer. « Original » = le format de l'ENTRÉE principale de la card "
              "(`input_format`, 2026-12-14), celui du moteur sans entrée de même nature. "
              "La QUALITÉ a sa fabrique (`output_quality_param`, 2026-11-19), lue aussi "
              "par l'export PDF des présentations (`page_pdf.export_params`) : vidéos réencodées et "
              "images des pages au préréglage du converter",
              'wama/common/utils/output_formats.py',
              'docs/construction/architecture/WAMA_APP_CONVENTIONS.md §6.4'),
    Mechanism('output_process', 'Process « Sortie » d\'une card',
              "Le second temps de toute app qui rend un fichier, en process À PART : "
              "`output_spec` (le `ProcessSpec`, qui surveille format / qualité / agrandissement) "
              "et `output_step` (la glu, au contrat du squelette). La glu du MOTEUR n'a que "
              "trois gestes : `drop_previous_outputs`, `generated(...)`, et l'enveloppe de tâche "
              "appelle `forget_lost_generation`. Changer de format ne rejoue plus le moteur "
              "(2026-10-03) — imager, composer, synthesizer, anonymizer, enhancer ×2. Un ancien "
              "rendu n'est retiré que sous les deux règles de `safe_delete_file` : il vit chez "
              "l'app de la card (`owns_file`) et aucune autre card ne le désigne. `output_step("
              "transform=, apply=)` : le même process pour une transformation PROPRE à l'app — "
              "l'amélioration faciale de l'avatarizer (process « Visage », 2026-10-04)",
              'wama/common/services/output_process.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6',
              annexes=(),
              depends_on=('output_formats',)),
    # Ajoutés le 2026-11-11 (ROUTE §10.6 3.2bis, marches 2-3, forme validée par Fabien le 10/11).
    Mechanism('card_pipelines', 'Pipeline étendu porté par la card',
              "Ce qu'une card AJOUTE au pipeline déclaré de son app — nœuds, réglages, liens, au "
              "format du body du kind `pipeline` — sur une table commune adressée comme "
              "`ProcessRun` (`PipelineExtension`), avec sa PROVENANCE (`source` `{type, ref}`, "
              "jamais une désignation d'un pipeline du Studio). Recomposé au pipeline déclaré DU "
              "MOMENT par `AppPipeline.extended` (ses deux règles, le méta-process `pipeline`) : "
              "`pipeline_of(item)` le rend, lu une fois par card (une requête pour une page), le "
              "squelette le joue (`strict` : un ajout devenu invalide fait échouer le lancement en "
              "le disant). Suit la duplication, part avec la card, balayé orphelin "
              "(`process_runs.forget_orphans`) ; promu dans un lot sous `@pipeline`",
              'wama/common/services/card_pipelines.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6',
              depends_on=('process_pipeline', 'batch_settings')),
    Mechanism('function_process', 'Process « fonction » ajouté à une card (glu commune)',
              "La glu commune d'un process que la card ajoute (`with_added_glues`), sur le patron "
              "d'`output_process` : la fonction PURE du catalogue jouée par la porte de l'exécuteur "
              "du Studio (`run_pure_function`, remontée ici), un méta-process par ses membres ; "
              "ses entrées TYPÉES lues dans ce que ses amonts ont rangé, sa sortie rangée dans le "
              "FICHIER DE TRAVAIL de la card (un par card, dossier temporaire du propriétaire) — la "
              "donnée TRANSITE, jamais dans la base de WAMA ; la ligne garde l'adresse et "
              "l'empreinte du contenu. Le FORMAT est celui du monde inscrit "
              "(`register_work_store` : le `.wdat` transitoire du monde Data, `wama_data/work_file.py`)",
              'wama/common/services/function_process.py',
              'docs/construction/mondes/WAMA_DATA_WORLD.md §11.8 ⑩',
              depends_on=('card_pipelines', 'output_process')),
    Mechanism('ocr_process', 'Process « OCR des scans et des images » d\'une card',
              "Le process OPTIONNEL d'une app qui réécrit un document en gardant sa forme "
              "(2026-10-29, le Translator ; le domaine document de l'Anonymizer ensuite), sur le "
              "patron d'`output_process` : `ocr_step` (la glu) tire un moteur qui rend la place du "
              "texte (`positioned_ocr_keys`, `supports_text_positions`), lit les pages sans "
              "couche texte et, depuis le 30/10, les images bitmap des pages natives "
              "(`document_text.read_figure_text` : étiquettes lues par leurs MOTS, le dessin pris "
              "pour du texte écarté) et range leurs lignes sur la card ; `read_ocr_file` les rend au process "
              "suivant (`ocr=` de la couche texte). Son interrupteur se PROPOSE d'après l'entrée "
              "(`Param.default_from`, `needs_ocr`) — ROADMAP §10.B",
              'wama/common/services/ocr_process.py',
              'docs/construction/suivi/ROADMAP.md §10.B',
              annexes=('wama/common/tests/tests_input_proposals.py',),
              depends_on=('document_text',)),
    Mechanism('translation_process', "Process « Traduction » d'une card",
              "Le process COMMUN d'une app qui rend un TEXTE dans une langue de sortie (2026-12-21, "
              "décision de Fabien : un process à part de la « Sortie », qui convertit des fichiers "
              "sans modèle ; le Describer d'abord), sur le patron d'`ocr_process` : `translate_step` "
              "(la glu) lit le texte RÉDIGÉ par l'amont, en DÉTECTE la langue "
              "(`text_language.detect_text_language`), le garde tel quel s'il est déjà dans la "
              "langue de sortie, sinon le traduit par le traducteur commun (`TranslatorService`) "
              "avec le modèle du select de la card — « auto » : celui que le lancement a tiré "
              "(curseur compris), à défaut le tirage de la tâche `translation` pour le compte. Le "
              "modèle est nommé à la route (`ctx.ensure_model`, sans attendre la carte) et à la "
              "ligne, où sa durée s'apprend (`translation_eta`) — WAMA_LLM §2bis",
              'wama/common/services/translation_process.py',
              'docs/construction/ia/WAMA_LLM.md §2bis',
              annexes=('wama/describer/tests_pipeline.py',),
              depends_on=('card_pipelines',)),
    Mechanism('instruction_process', "Process « Préparation de la consigne » d'une card",
              "Le process COMMUN AMONT d'une app dont un champ est une consigne déclarée "
              "(`PROMPT_TARGETS`, 2026-12-21, décision de Fabien ; l'Imager d'abord) : le HARNAIS "
              "de prompt appliqué à l'entrée (renommé le 2026-12-22 : la consigne est l'entrée, ce "
              "process son traitement). "
              "`instruction_step` (la glu, sans argument) passe chaque consigne de la card par la "
              "pipeline commune (`process_prompt_for`) pour le modèle de génération du LANCEMENT "
              "(`ctx.setting_model` du select que la cible nomme) — langue DÉTECTÉE, traduite par le "
              "traducteur du select de la card (`translator_param`, tiré seulement si une traduction "
              "est due, nommé à la route et à la ligne), enrichie, références jointes selon la "
              "déclaration. Ce qui part au modèle est gardé (`prompt_trace[<champ>]['sent']`) et "
              "montré sur la face du process (`instruction_result`, chaque étape appliquée) ; la "
              "génération le lit (`prompt_for_model`), et ne retraite que "
              "s'il n'est pas gardé pour son modèle — WAMA_LLM §2bis",
              'wama/common/services/instruction_process.py',
              'docs/construction/ia/WAMA_LLM.md §2bis',
              depends_on=('card_pipelines', 'translation_process')),
    Mechanism('fusion_process', "Process « Meilleure version » d'une card",
              "L'étape COMMUNE de fusion des VARIATIONS d'une card (2026-12-21, marche 7 palier 4 ; "
              "décisions de Fabien du 09/12 « combinaison et fusion ne font qu'UN » et du 21/12 « un "
              "mécanisme unifié qui tire les fonctions adaptées »), sur le patron d'`ocr_process` : "
              "`fusion_step(keep)` (la glu) prend les membres (`batch_plan.fusion_members`), lit leur "
              "résultat par ce que l'app déclare déjà (son évaluation pour un texte horodaté, le port de "
              "sortie de l'amont de la fusion pour un document typé — `process_runs.typed_output`), "
              "tire la sous-fonction du TYPE DE DONNÉE dans un registre que le monde qui sait fusionner "
              "remplit (`register_fusion` ; un texte horodaté : le vote de `wama_data/functions/fusion/"
              "versions`, accord MOT À MOT, niveaux de `divergence.SEUILS`, nuance `exact` ; des "
              "détections : l'UNION de `detection_ensemble`, inscrite par le substrat), fait des "
              "alternatives des propositions (source `variation`) et range l'analyse ; l'app ne dit que "
              "ce qu'elle GARDE (`keep`). Adoptée par le Transcriber et l'Anonymizer. L'analyse d'un texte "
              "nourrit les pistes COMMUNES « Accord des versions » (`agreement_tracks` : passages et mots, "
              "colorés par leur niveau sur l'échelle de sévérité, deux verts), relues sur le découpage que "
              "la personne corrige, sans refusionner (`versions.projected`, 2026-12-28). ⏳ la refusion des parties "
              "(`composes_derived`) sous la même étape — WAMA_QUALITE §10.12.1",
              'wama/common/services/fusion_process.py',
              'docs/construction/ia/WAMA_QUALITE.md §10.12.1',
              annexes=('wama_data/functions/fusion/versions.py',),
              depends_on=('card_pipelines', 'text_proposals', 'marks', 'detection_ensemble')),
    Mechanism('pdf_pages', "Les pages d'un PDF en images",
              "Une image par page, rendue à la résolution demandée dans un dossier FOURNI par "
              "l'appelant (son `work_dir`, qui le supprime quoi qu'il advienne) ; PyMuPDF, "
              "`pdf2image` en repli, la rotation de la page appliquée. Née le 2026-11-06 de deux "
              "copies privées, dans les moteurs d'OCR GLM-OCR et olmOCR (portés), quand la lecture "
              "de partition (copisteria, qui appelait poppler, absent de l'hôte) en demandait une "
              "troisième. Le 2026-11-10 (décision de Fabien), l'INVERSE : `pages_to_pdf`, des "
              "pages (images, PDF) en UN PDF — une image à 150 ppp (la règle du converter pour "
              "une image → PDF), un JPEG posé tel quel, l'EXIF appliqué — lue par le fichier "
              "fichier unique d'un lot de pages (`export_formats.combine_lot`), les fichiers réunis "
              "sur une card (`gathered_files`), et `ocr_base.upright_document` (les pages d'un PDF "
              "redressées et mises d'aplomb comme une photo, avant tout moteur — le contrat OCR "
              "l'applique à chaque `run`, jumelles générées comprises). Le 2026-11-19 (demande de "
              "Fabien), une VIDÉO JOUABLE dans une page (`embed_videos`) : le fichier embarqué à sa "
              "place, en annotation Screen + action Rendition (le multimédia normalisé du PDF), "
              "jouée à l'affichage de la page et au clic, l'image de la page restant dessous — lue "
              "par l'export PDF des présentations (`html_render.render_page_to_pdf`), qui y pose "
              "toute `<video>` qu'une étape contient, sans une ligne par vidéo. Le 2026-12-06, "
              "les seules pages demandées (`pages`, l'échantillon du type des pages) et le compte "
              "des pages (`pdf_page_count`, sorti du Reader)",
              'wama/common/utils/pdf_pages.py',
              'wama/model_manager/PROSPECTION_PIPELINE.md',
              # Le moteur de partition et ses gardes sont l'annexe de `musicxml_score` (un fichier,
              # un propriétaire) ; il emprunte aussi cette brique.
              annexes=('wama/common/backends/glm_ocr_backend.py',
                       'wama/common/backends/olmocr_backend.py'),
              depends_on=('work_dir',)),
    Mechanism('detections_document', "Document de détections (type `detections` sur disque)",
              "Les objets détectés d'un média, frame par frame (boîte, contour en polygones, piste) "
              "— le type de donnée commun `detections` écrit sur disque (2026-10-04, décision de "
              "Fabien : détection et floutage séparés dans l'anonymizer). Écrit par un process "
              "« Détection », relu par le floutage (`blur_utils.blur_detections` ; les formes "
              "segmentées toutes ensemble, `blur_shapes`, mêmes finitions qu'un rectangle ; "
              "réécriture image par image `rewrite_media`) et par l'aperçu (dessiné dans le "
              "navigateur, `WamaPreviewOverlay` — le dessin côté serveur est retiré, R253) ; "
              "interpolation des trous d'un objet à la lecture (`by_frame`, la forme suit la "
              "boîte déduite) — même objet par la piste OU par une position plausible, le "
              "réglage seul pour limite, le centre comblé en COURBE (2026-10-05, card #1026) ; "
              "et PROLONGÉ de quelques images avant sa première détection et après sa dernière "
              "(`max_extrapolation`, réglage séparé). Recouvrement, courbe et extrapolation sont "
              "les primitives communes de `wama_data/functions` (`box_iou`, `hermite_gap`, "
              "`extrapolate_speed_accel`), celles du cam_analyzer. Sans Django ni app : la Data "
              "et le Lab peuvent le lire. 2026-11-24 (`ROADMAP §17quater` B) : les ATTRIBUTS "
              "d'un objet — couleur majoritaire, taille, plan par la profondeur — rangés dans le "
              "document (`attrs`, `detection_attributes.qualify`), lus comme les libellés "
              "(`colors`, `sizes`, `planes`) et choisis sans redétecter (`without_attributes`). "
              "2026-11-25 : les mêmes attributs DEMANDÉS par une description (« red car » → "
              "`detection_attributes.read_concept`) ; le routeur commun cherche la classe nue et "
              "garde l'attribut dans son plan, la sélection le suit (`within_request`, un objet "
              "non qualifié reste flouté) ; et la RELATION (« face of red person » : le centre de "
              "l'objet dans la boîte de l'autre, `box_centre_inside`, la règle du banc de rappel) "
              "et le RANG (« nearest » "
              "par la profondeur, « largest » par la part de l'image), par OBJET sur une vidéo, "
              "jamais sans preuve — `detection_attributes.read_request` ; l'OBJET d'une vidéo, "
              "sa piste ou sans piste la chaîne de ses maillons (`object_keys`) ; le RENDU d'une "
              "zone — flou, pixellisation, masque plein, inversion (`blur_utils.cover`). "
              "2026-11-25 (`ROADMAP §17quater` étape 2a) : le SEUIL DE FLOUTAGE par classe "
              "(`confident`, `threshold_of`, porté du cam_analyzer, qui y délègue) ; la détection "
              "descend au PLANCHER commun (`DETECTION_FLOOR`, gardé `conf_floor`, l'union au plus "
              "haut de ses détecteurs) ; les objets trouvés comptés à leur meilleure confiance "
              "(`found_objects`, `found_confidences`, `found_above` : la bande et « Ce qu'on "
              "floute » ne comptent que ce qui sera flouté) ; les seuils servis au dessin "
              "(`threshold_payload`, jumeau navigateur `WamaPreviewOverlay.belowThreshold`). "
              "2026-11-26 (étapes 2b et 2c) : le plancher RÉGLABLE (0,05 par défaut) et les seuils "
              "MESURÉS d'une classe (`MEASURED_CLASS_THRESHOLDS`, lus par `Param.key_defaults`) ; "
              "le SUIVI COMMUN après détection, sur l'union des détecteurs, sans rien retirer "
              "(`detection_tracking.track_document`, le traceur et le réglage du cam_analyzer, "
              "ses pièces d'association au monde Data, `kinematics.track_association`) ; le seuil "
              "jugé par OBJET (`with_object_conf` : la meilleure confiance de l'objet, la règle "
              "« même objet » de `found_objects`, `_object_chains`). 2026-11-28 (étape 4) : la "
              "sélection d'une PLAGE de profondeur (`within_depth_span`, un objet sans "
              "profondeur jamais écarté) — à la place du choix premier plan / arrière-plan (R255) ; "
              "en MÈTRES depuis le 2026-12-01 (décision de Fabien) : la distance d'un objet, par "
              "objet (`depth_meters`, les repères d'un réglage `interval` à piste logarithmique et "
              "bouts ouverts, `DEPTH_SPAN_M`), une qualification d'un modèle métrique exigée "
              "(`depth_metric`) — les positions de 0 à 100 du 28/11 sont retirées (R265) puis "
              "reviennent comme seconde UNITÉ, celle d'un modèle non métrique (`depth_unit`, "
              "`depth_positions`), la plage traduite par les objets au changement de modèle "
              "(`convert_depth_span`). 2026-12-03 : l'EXCEPTION d'une description (« sauf… ») — un pas "
              "`except` du plan, épargné sur PREUVE seulement (`_spared`, `color_sure`), combiné par les "
              "connecteurs du monde Data (`wama_data.core.conditions.but_not`). 2026-12-05 : la PLACE "
              "dans l'image — la ZONE de deux plages (`within_zone`, le centre d'un objet : "
              "`wama_data.functions.geometry.shapes.shape_centre`) et les rangs de place (`leftmost`… "
              "avec `nth`/`count`, `_chosen_by_place`), jugés sur l'IMAGE DE RÉFÉRENCE où la "
              "sélection est définie (`reference_frame`, le temps d'une plage `Param.on_image`) puis "
              "suivis ; 2026-12-06 : la zone se DÉCLARE (`Param.image_axis`, lue par "
              "`process_pipeline.declared_zone` / `item_zone`), se dessine sur le lecteur et la page "
              "d'édition (`WamaPreviewOverlay.drawZone`, hors d'elle estompé) et s'y trace d'un "
              "rectangle (`WamaParams.placeInterval`) ; 2026-12-07 : la profondeur en 3ᵉ axe déclaré "
              "(`\"z\"`), la BOÎTE des trois au-dessus des curseurs, les objets en points "
              "(`object_places`, `Param.places_from`, `WamaParams.placeBoxSvg`)",
              'wama/common/utils/detections.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6',
              annexes=('wama/common/utils/blur_utils.py',
                       'wama/common/utils/detection_attributes.py',
                       'wama/common/utils/detection_tracking.py'),
              depends_on=('video_render',)),
    Mechanism('video_render', "Rendu vidéo image par image, à horodatages d'origine",
              "Réécrit une vidéo en passant chaque image par une transformation de l'app, en UN "
              "encodage dans le conteneur demandé (celui de l'entrée : le moins de conversions "
              "possible), les codecs étant ceux d'une conversion vers ce format "
              "(`converter.video_backend.rendering_encoding`) : chaque image à SON horodatage "
              "d'origine (PyAV — une cadence variable garde ses temps), l'audio de la source "
              "RECOPIÉ à ses propres temps, jamais étiré (décisions de Fabien, 2026-10-28). La "
              "taille de sortie est celle de l'image transformée. Né pour le floutage "
              "(`detections.rewrite_media` : anonymizer, cam_analyzer), sorti en brique le "
              "2026-10-29 pour l'agrandissement vidéo de l'enhancer, qui sortait MUET",
              'wama/common/utils/video_render.py',
              'docs/construction/architecture/WAMA_APP_CONVENTIONS.md',
              annexes=('wama/common/tests/tests_video_render.py',)),
    Mechanism('during_preview_variants', "Aperçu « pendant » à plusieurs vues",
              "Un worker publie plusieurs vues du même instant (`publish_partial(variant=, label=)`, "
              "publieur de partiels limité dans le temps `PartialFrames` — frames JPEG, et le SON "
              "déjà produit en WAV avec ses pics depuis le 2026-10-20) ; la face PENDANT de "
              "l'aperçu les liste et sert celle demandée (`?variant=`), le volet et la visionneuse "
              "affichent le bouton de bascule (`WamaMediaPreview.variantToggle`, brique d'aperçu "
              "`preview` — il vivait dans l'inspecteur jusqu'au 2026-10-13). Né le 2026-10-04 pour "
              "basculer entre détection et floutage de l'anonymizer — toute app peut publier ses vues",
              'wama/common/utils/preview_utils.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6',
              symbol='PartialFrames'),
    Mechanism('process_start_view', "▶ d'un process (fabrique commune)",
              "La vue `start/<pk>/<process>/` d'une app à pipeline — `make_process_start_view` "
              "(2026-10-04) : process connu, ayant lieu pour cette card (`AppPipeline.applicable`), "
              "anti-course (`begin_processing`), tâche lancée bornée à ce process. Écrite à la main "
              "dans six apps avec trois formes de refus ; mêmes crochets que `make_batch_views` "
              "(`task_for`, `reset_on_start`). Le pipeline se lit de l'app de l'élément "
              "(`pipeline_of`), il n'est pas un argument. Le geste est `start_one_process` : "
              "la vue et l'outil `start_<app>(…, process=…)` de l'assistant l'appellent tous deux "
              "(2026-10-14). 2026-11-18 (décision de Fabien : relancer un sous-process sur toutes "
              "les cards filles) : le MÊME ▶ joué sur chaque card d'un LOT (`start_on_batch`, "
              "route commune `api_process_on_batch`, outil `start_process_on_batch`), depuis la "
              "bande « Étapes du lot » de la card mère (`_batch_processes.html`, lignes lues sur "
              "celles des filles, `batch_process_rows`) ; une fille où l'étape n'a pas lieu ou déjà "
              "en cours est passée et dite. 2026-12-24 : rejouer un amont périmé et coûteux se "
              "DEMANDE avant, à toute porte — la bande d'une card (accord à usage unique), le lot "
              "(le serveur rend la question, `batch_upstream_question`, une réponse pour toutes "
              "les filles), l'assistant (demande d'accord tenue, `upstreams_gesture`) ; une étape "
              "rendue sur un amont GARDÉ reste à jour tant qu'il n'est pas rejoué "
              "(`process_pipeline.KEPT_KEY`)",
              'wama/common/utils/process_views.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6',
              depends_on=('process_pipeline',)),
    Mechanism('item_views', "▶ d'une card, ▶ et 🗑 de la file (fabrique commune)",
              "Les vues `start`, `start_all` et `clear_all` d'une app — `make_item_views` "
              "(2026-10-29, ROUTE §11 #39) : anti-course (`begin_processing`), remise à zéro de "
              "l'app sous le verrou, cache de progression purgé, tâche envoyée ; « tout lancer » "
              "selon la sélection DÉCLARÉE (`pending` / `pending_exclude`, noms de `TRIAD_SPECS`) "
              "et, s'il en porte, les réglages postés vérifiés sur toute la file avant le premier "
              "lancement ; « tout effacer » sans les éléments en vol, par le geste de retrait "
              "de `batch_delete` (`discard_element`). Le menu ▾ de la barre de file offre les "
              "PÉRIMÈTRES (`START_SCOPES` / `CLEAR_SCOPES`, `?scope=`), grisés quand ils sont "
              "vides d'après les compteurs de la file. Trente copies dans dix apps. La fabrique "
              "INSCRIT sa déclaration par modèle (`declaration_for`) : l'outil `start_<app>` de "
              "l'assistant la lit — un geste, deux portes, comme `start_one_process`. Et les "
              "autres gestes d'une card, ⏹ ⬇ 🗑 ⧉ ⚙ (2026-11-01, ROUTE §11 #42 ④), lus à la "
              "déclaration que l'app donne à sa fabrique de lot (`batch_views.element_declaration`) : "
              "la copie rangée par `batch_common.place_copy`, le résultat servi comme son ZIP "
              "l'écrit (`ResultArchive`) — les dix apps le 2026-11-02, leurs spécificités "
              "déclarées (`on_stop`, `item_settings`, `settings_file` ; le vide qui est une valeur "
              "se lit du type du réglage depuis le 2026-11-25, `param_schema.emptied_values`) ; "
              "et la card rendue seule (`make_card_view`), avec les clés que la file lui donne",
              'wama/common/utils/item_views.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §11',
              depends_on=('progress_views',)),
    Mechanism('card_creator', "L'outil d'ajout de toute app, dérivé du dépôt de sa card",
              "`add_to_<app>` de l'assistant, de l'API REST, du MCP et du nœud du Studio — DÉRIVÉ "
              "pour toute app qui déclare sa triade, réelle, jumelle ou née d'un manifeste "
              "(`tool_api._card_creator`, 2026-11-26, décision de Fabien : « s'appliquer "
              "automatiquement à toute nouvelle application ») : un argument par port de la card "
              "(`studio_node_ports`), `domain` quand l'app en a plusieurs, les réglages du schéma. "
              "Le corps (`_deposit_on_card`) choisit le domaine (nommé, sinon la nature du fichier), "
              "télécharge une adresse dans le mode du port (`source_ingest.port_mode`) — sauf celle "
              "que le port principal de la card garde (`_card_address`, 2026-12-15) : née comme sa "
              "source, téléchargée hors du tour —, résout le NOM "
              "d'un asset de la médiathèque sur un port fichier, juge les réglages au schéma du "
              "domaine (`_domain_settings`) et POSTE la vue de dépôt du domaine "
              "(`served_route(app, 'upload', prefix=…)`) ; les ports du résultat se posent ensuite "
              "par le geste de la card (`_RESULT_GESTURES`). La vue lit chaque port sous son id "
              "(`media_paths.received_work` / `received_port` / `posted_text`, avec repli sur ses "
              "noms historiques) ; un geste rejoué ne réécrit pas le volet de l'auteur "
              "(`user_settings.replayed_gesture`) et ne lance rien. Remplace dix créateurs écrits à "
              "la main, leurs quatre alias et les outils de jumelle re-ciblés (`REMOVAL_LEDGER R250`)",
              'wama/tool_api.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §11',
              # `tool_api.py` is the home of `tool_api` too : this one is counted by its SYMBOL, and
              # the bricks it reads are relations (`depends_on`), not annexes (one file, one owner).
              annexes=('wama/common/tests/tests_tool_item_contract.py',
                       'wama/common/tests/tests_birth_settings.py'),
              symbol='_card_creator',
              depends_on=('item_views', 'media_paths', 'user_settings')),
    Mechanism('license_audit', 'Audit des licences',
              "Vue dérivée : licences+auteurs des registres (modèles, services, librairies, jeux de "
              "données, médias), traversée par app. "
              "Un modèle SERVI relève des conditions d'usage de son service, une ligne par "
              "service (`external_sources.terms_url` ; la licence de ses poids n'y est qu'une "
              "information, 2026-11-15/16) ; les dépendances que le registre `Library` ne porte "
              "pas sont LUES dans l'environnement, exceptions seules, chacune avec la librairie "
              "qui la tire (`transitives`, sur `library_index.installed_distributions`, lecture "
              "que partage `check_dep_vulns`). "
              "Ne voit PAS le code vendorisé (`static/vendors/`, codeformer) — inventorié à "
              "la main dans LICENSING.md §3",
              'wama/common/services/license_audit.py', 'docs/construction/exploitation/LICENSING.md'),
    Mechanism('datasets', 'Registre des jeux de données',
              "Les jeux d'expérimentation, d'entraînement et d'évaluation, lus des manifestes "
              "`dataset` (WAMA les désigne, ne stocke rien) : la licence qui VAUT pour un jeu fait "
              "d'autres jeux (la plus contraignante), les modèles qui ont vu un jeu, la présence sur "
              "le partage (rapport daté de `check_datasets`, jamais lu pendant l'affichage). Page, "
              "licences, banc et outil `list_datasets` lisent ce module. MIXTE depuis le "
              "2026-12-05 : le jeu d'un COMPTE est un manifeste en base, à son auteur, sur la même "
              "page (`user_datasets` : déposer, partager, retirer, rendre système — un jeu promu "
              "entre au corpus, `corpus.follow_authored` ; outil `save_my_dataset`). Depuis le "
              "2026-12-20, l'ACQUISITION d'un jeu publié par son manifeste (`acquire`, commande "
              "`acquire_dataset`) : révision figée, fichier par fichier avec la reprise des corpus "
              "d'évaluation, chaque fichier confronté à l'empreinte que le Hub publie avant d'être "
              "rangé sous `sources/`, sa fiche de provenance (`CARD_FILE`) écrite depuis le manifeste",
              'wama/common/services/datasets.py', 'docs/construction/ia/WAMA_APPRENTISSAGE.md',
              annexes=('wama/common/management/commands/check_datasets.py',
                       'wama/common/management/commands/acquire_dataset.py',
                       'wama/common/utils/image_overlap.py',
                       'wama/common/services/user_datasets.py'),
              depends_on=('manifests', 'license_audit')),
    Mechanism('mechanisms_scan', 'Adoption des mécanismes',
              "Qui consomme quoi (imports + briques front), niveau APP vs infrastructure, et "
              "jonction registre↔grille : mécanisme adopté par des apps que rien ne vérifie",
              'wama/common/services/mecanismes_scan.py', 'docs/construction/architecture/WAMA_MECANISMES.md'),
    Mechanism('conformity', 'Grille de conformité',
              "Mesure les 8 facettes F1–F8 des apps par analyse du code réel",
              'wama/common/services/conformity_checker.py', 'docs/construction/architecture/WAMA_APP_CONVENTIONS.md'),
    # ⚠ Déclaré ICI et non entre deux groupes : hors d'un `_domain()` une entrée perd son
    # domaine, donc n'apparaît dans AUCUNE sous-table de la carte — invisible, pas fausse.
    # C'était son état jusqu'au 2026-08-22 (seul cas sur 88, trouvé par `tests_catalogues`).
    Mechanism('app_sandbox', "Bac à sable d'apps (jumelles exécutables)",
              "Jumelle <app>_NN coexistante pour comparaison Playwright + diff par témoins "
              "(route §10.3 marches S/S2) — registre sandbox_apps.json injecté au boot "
              "(INSTALLED_APPS/urls/gating/catalogue) ; create/drop symétriques + "
              "`substitute <label> <cible>` : remplace UN fichier copié par sa version "
              "GÉNÉRÉE (cibles = gabarits `codegen`), témoin `.temoin` préservé, re-mesure, "
              "auto-revert sur échec — verdicts journalisés au registre ; `revert <label> "
              "<cible>` ramène une cible au témoin à la demande. "
              "TROIS JUGES depuis le 03/09, chacun né d'un défaut qui RENDAIT (page 200) "
              "sans FONCTIONNER : ① cohérence de paquet par AST (tout `from .x import Y` "
              "intra-paquet, imports PARESSEUX compris, doit résoudre) ; ② couple "
              "views↔templates (substituer les templates seuls = boutons morts) ; ③ smoke "
              "« file HABITÉE » (témoin créé→page rendue→supprimé : une file vide ne rend "
              "AUCUNE card, donc ne teste rien du rendu de card). "
              "Le gate d'acceptation d'une jumelle reste sa BATTERIE UI auto-dérivée "
              "(11 scénarios `<label>.*` du registre nocturne) : describer_01 = 11/11. "
              "Depuis le 2026-10-20 : la chaîne en UNE commande (`substitute <label> "
              "a,b+c,…`, seconde passe des groupes revenus, puis leur union — `models` compris quand "
              "le modèle copié tient le nœud), et UN sous-processus de juge par "
              "substitution (`check`, page, file habitée) — un démarrage de Django coûte ≈ 60 s "
              "sous WSL. Une app NÉE D'UN MANIFESTE (`create --from-manifest`, sans source) : le "
              "registre retient ses facettes (`born_registry_facts` — modes, prompts, tool_api, "
              "studio) et sa fiche de catalogue, RELUES à chaque `substitute` réussi ; sa triade et "
              "son nœud du Studio viennent de SA déclaration (`inject_sandbox_registry(born=…)`, "
              "chemins écrits pour la clé et re-ciblés), son outil de création de la vue de dépôt "
              "de sa card (`tool_api._card_creator`, ex-`_born_creator`, 2026-11-01, ROUTE §11 "
              "#43) — l'outil de création de TOUTE app depuis le 2026-11-26, jumelles comprises "
              "(plus aucun outil de source re-ciblé)",
              'wama/common/sandbox.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              annexes=('wama/common/management/commands/app_sandbox.py',
                       'wama/common/tests/tests_sandbox_coherence.py',
                       'wama/common/utils/column_retirement.py',
                       'wama/common/tests/tests_born_app_tools.py')),

    )),

    *_domain("File d'attente & lots", (
    # Déclarés parce que AGENTS.md les nomme explicitement « ce qui existe déjà dans common/ —
    # à utiliser, ne pas recréer » : ne pas les tracer ici laisserait la carte en dessous des
    # instructions du dépôt.
    # Retirer une card LIBÈRE ses fichiers au lieu de les effacer (2026-09-30, MEDIA_STORAGE_TIERING
    # D34) : `release_card_file` décide, `released_files` prévient (annonce, notification, info en
    # rouge) et ne supprime que sur le geste de l'utilisateur. D35 (2026-10-01) : le retrait se
    # fait à l'échelle de la CARD (`release_card_files`), listes de chemins déclarées comprises.
    Mechanism('queue_duplication', 'Duplication et suppression sûres',
              "duplicate_instance(), release_card_files() (retirer une card libère TOUT ce qu'elle "
              "porte et prévient : ses champs fichier et ses listes de chemins déclarées, lus par "
              "`file_references.listed_paths` ; release_card_file() = le même geste pour un champ) et "
              "safe_delete_file() (relance) — fichiers partagés entre items ; la confirmation "
              "commune d'un retrait (`WamaApp.ask`) demande d'avance « supprimer aussi le "
              "fichier ? », case décochée (`released_files.freed_by`) — et « retirer aussi du "
              "RAG ? » quand des documents du RAG viennent de ce qui part (2026-12-25, `WAMA_MEMORY "
              "§7ter` : `memory.index.rag_documents_from`, `WamaApp.ragRemovalExtras` / "
              "`removeFromRag`) ; hors d'une file, le gestionnaire de fichiers et la médiathèque "
              "posent la même par `WamaApp.confirmRemoval` (`common:api_rag_from_files`, ce qui en a "
              "été tiré compris), une session du Lab aussi (`removal_parts` : les lignes à fichiers "
              "qu'elle emporte) ; une card effacée sans son geste emporte ses traces "
              "(`follow_deletions`)",
              'wama/common/utils/queue_duplication.py', 'docs/construction/architecture/WAMA_APP_CONVENTIONS.md',
              annexes=('wama/common/services/released_files.py',
                       'wama/common/static/common/js/released-files.js')),
    Mechanism('added_parts', "Parties ajoutées à ce que compose une card (une piste de plus dans un morceau)",
              "Un fichier que la personne apporte devient une card du lot des parties, sous la source (2026-12-31, accord de "
              "Fabien du 29/12) : mélange = original − parties séparées désactivées + parties ajoutées actives, chacune à son "
              "niveau et à son départ. Le process qui compose le DÉCLARE (`ProcessSpec.adds_parts`). Son fichier se remplace "
              "sur sa card, la corbeille la retire, refaire la séparation n'y touche pas ; son départ vit sur l'emploi de son "
              "fichier (`port_fields.port_start`, D-h) et se défait dans l'historique de la source. Elle entre dans la photo du "
              "process : changée, le mélange rendu est périmé",
              'wama/common/services/added_parts.py',
              'docs/construction/ui/CARD_DESIGN.md',
              depends_on=('derived_cards', 'stem_mix')),
    Mechanism('derived_cards', 'Cards dérivées — la FAMILLE d\'une card (une card → N cards sous elle)',
              "Les résultats d'un process deviennent des cards (2026-11-12, demande de Fabien : "
              "séparer l'audio d'une card du composer en pistes, chacune une card, pour transcrire "
              "un instrument seul). Depuis le 2026-11-23 (décision du 19/11) les cards dérivées "
              "d'une card vivent dans un lot à elles (`family_lot`), que la file range SOUS elle "
              "(`batch_common.nest_derived_lots`, `_queue_entry.html`) — un lot comme un autre, "
              "dont ▶, ⚙, réaligner, ZIP et étapes portent sur les seules dérivées ; nommées par "
              "ce qu'elles sont de leur source (`card_label_of`, `derived_label`). À TOUTE "
              "PROFONDEUR depuis le 2026-11-24 : la source peut être seule, la fille d'un lot, ou "
              "elle-même dérivée (un film, ses séquences, leurs plans) ; les scripts lisent les "
              "filles d'un lot par UN lecteur qui laisse les lots rangés dessous "
              "(`WamaQueueActions.ownCards`), et ouvrir un lot rangé ne referme pas celui qui le "
              "contient (`WamaQueue.pilesToClose`). Annoncées par le suivi de leur source pendant "
              "que la page est ouverte, elles se POSENT EN PLACE sous elle, sans recharger "
              "(✅ 2026-12-25, joué au navigateur : "
              "`queue-actions.js::showBornCards` prend leurs lots du rendu serveur de la page, "
              "`WamaQueue.initPiles` leur donne repli et accordéon ; le rechargement reste le "
              "repli — `ROUTE §10.6`). Réflexion d'ensemble sur le temps et "
              "l'imbrication : `ROUTE §10.7`. La card SOURCE porte toute la chaîne : les étapes que ses variations jouent y "
              "sont encadrées (`AppPipeline.lot_steps`), et ses réglages les suivent (`settings_follow`) (2026-12-29). "
              "Copie des réglages sans les résultats (`duplicate_instance`), lien card → "
              "card (`DerivedCardMixin` : `derived_from`, `derived_role`, qui fait l'identité — une "
              "relance REMPLACE l'entrée des cards existantes), provenance du fichier "
              "(`input_provenance`, kind `app`). Une card dérivée ne se lance pas seule. Les "
              "familles d'avant : `manage.py split_family_lots`. 1ᵉʳ consommateur : le process "
              "`separate` du composer",
              'wama/common/utils/derived_cards.py', 'docs/construction/ui/MODES_QUEUE_UX.md',
              annexes=('wama/common/management/commands/split_family_lots.py',)),
    Mechanism('batch', 'Import par lot',
              "Parsing des fichiers batch (txt/csv/pdf/docx) et cycle de vie du lot. Depuis le "
              "2026-10-20 : `parse_batch_lines` (les lignes normalisées, toutes familles) et "
              "`line_to_ports` (une ligne rangée dans les PORTS d'un nœud : colonne au nom d'un "
              "port, rôles `-i`/`-p`/`-r` en alias, refus nommé) — lus par le Studio. Depuis le "
              "2026-11-02 : le gabarit téléchargeable de chaque app servi par "
              "`batch_template_response` (formats lus à la déclaration), le rangement des "
              "orphelins et la file aux deux formes de rattachement (FK directe comprise), la "
              "file listée par `listable_by`. Depuis le 2026-11-06 : les FICHIERS d'une ligne "
              "(`-r`) reçus comme sur la card — `line_file_ports` (le port de leur nature), "
              "`line_file_inputs` (désignés, ou adresse vers la source `WAMA_INGEST`), "
              "`attach_line_inputs` ; imager, synthesizer, composer, avatarizer. Depuis le "
              "2026-12-04 : les RÉGLAGES d'une ligne (`line_settings`, `line_post`, `born_lines`), au "
              "schéma de l'app — six apps et le générateur les perdaient. Depuis le 2026-12-15 : "
              "les FORMATS d'un lot déclarés une fois (`SUPPORTED_BATCH_EXTENSIONS`), lus par toutes "
              "les voies (onglet « Fichier de lot », détection au dépôt par `WAMA_LOT_FORMATS`, "
              "« Envoyer vers », vues, catalogue) ; l'imager lit ses lignes par `parse_batch_lines` "
              "(son lecteur propre et sa syntaxe JSON/YAML retirés, R299)",
              'wama/common/utils/batch_parsers.py', 'docs/construction/ui/BATCH_FORMAT.md',
              annexes=('wama/common/utils/batch_common.py',
                       'wama/common/utils/batch_sync.py',
                       'wama/common/static/common/js/batch-import.js')),
    Mechanism('queue_view', 'Tri/filtrage de la file',
              "Tri + filtrage communs de la file unifiée, préférence persistée et PARTAGÉE entre apps",
              'wama/common/utils/queue_view.py', 'docs/construction/ui/CARD_DESIGN.md',
              depends_on=('queue_order',)),
    Mechanism('queue_manipulation', 'Manipulation directe de la file',
              "Endpoints génériques : sortir une card d'un batch, réordonner DANS un lot, "
              "ordonner la FILE (`reorder_queue`, 2026-09-04), déplacer, FUSIONNER (`merge`) et "
              "consolider. ⚠ `merge` ≠ `consolidate` : le premier fusionne en UN lot et REFUSE "
              "si les natures ne cohabitent pas (geste du drag&drop, on a visé une card) ; le "
              "second RANGE par nature en N lots. La nature est déclarée UNE fois (`group_key`) "
              "et la fabrique INSCRIT le regroupement à l'arrivée de son modèle : "
              "`consolidate_arrival`, appelé par tout chemin d'arrivée (dépôt de N fichiers, "
              "import du gestionnaire de fichiers, fichier de lot, lot du Studio, et depuis le "
              "2026-11-17 l'outil d'ajout de l'assistant qui reçoit N fichiers de travail — "
              "`tool_api.arrival_arguments`, lus au contrat port → argument du Studio ; un port "
              "y prend plusieurs fichiers quand son jeton déclare `multi`, comme l'`input` de "
              "la card, 2026-11-18) — aucune "
              "app ne le redéfinit depuis le 2026-10-16 (tests_arrival_consolidation)",
              'wama/common/utils/queue_manipulation.py', 'docs/construction/ui/CARD_DESIGN.md §3bis'),
    Mechanism('batch_views', 'Vues de lot (fabrique commune)',
              "Les six ACTIONS de lot en une fabrique — `make_batch_views` : batch_start, "
              "batch_update, batch_delete, batch_duplicate, batch_download, batch_status — "
              "et l'ÉCRIVAIN de ZIP partagé avec la file (`zip_elements`, 2026-10-17 : rendu "
              "late-binding, sinon les sorties DÉCLARÉES de la card ; nommage déclaré ici une fois ; "
              "`ResultArchive` depuis le 2026-10-20, qui range dans UN ZIP les cards de plusieurs "
              "apps — celui d'une exécution du Studio ; `lot_overview`, la règle d'état d'un lot "
              "de `batch_status`, extraite le même jour pour le run de lot du Studio) — "
              "paramétrée comme la fabrique de file "
              "(les deux formes de rattachement par "
              "`batch_elements`/`attach_to_batch`). EXTRAITE le 2026-09-22 des corps "
              "conventionnels du générateur d'apps (`views_gen`), qui la consomme ; les apps "
              "réelles les écrivaient chacune à la main (60 lectures de lot recopiées, "
              "`ROUTE §11 #36`) — ADOPTÉE 10/10 le 2026-09-23, spécificités en kwargs (jamais un "
              "`if app`), chaque élément lu portant `batch_link` (la ligne qui le porte). Plus aucune "
              "vue de lot locale depuis le 2026-10-02 : le ZIP multi-format lit les formats "
              "DÉCLARÉS et le rendu ENREGISTRÉ (`export_formats`), et `batch_update` appelle la "
              "fonction de réglage de l'APP, celle de sa route d'élément (`apply_settings` — le "
              "lot et l'élément ne peuvent plus diverger ; refus = 400, aucune fille écrite). "
              "Critère `batch_views_common` VRAI 10/10 ; garde générique "
              "`tests_item_settings_contract.BatchSettingsFollowTheItemRouteTest`. Le 2026-11-10 "
              "(décision de Fabien) : `batch_download?combine=1` sert UN fichier fait des résultats "
              "du lot entier et réussi, quand l'app en déclare le rendu "
              "(`export_formats.register_lot_builder`), ou pour toute app un PDF quand ces "
              "résultats sont des pages (`export_formats.combine_lot`) — même route, rien à "
              "écrire par app",
              'wama/common/utils/batch_views.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §11'),
    Mechanism('progress_views', 'Vues de progression (fabrique commune)',
              "Le suivi d'UNE card (`progress`), la barre de FILE (`global_progress`) et le ZIP "
              "de cette file (`download_all`, 2026-10-17 : la même déclaration `queryset` / "
              "`domains`, les entrées par `batch_views.zip_elements`) en une "
              "fabrique — `make_progress_views` (`ROUTE §11 #37`, 2026-10-03). Les dix apps les "
              "écrivaient à la main : trois formules de progression d'ensemble, quatre "
              "vocabulaires de clés que le JS commun absorbait. UNE formule, celle du contrat de "
              "la barre commune (réussi = 100, en cours = sa progression vivante, échec et attente "
              "= 0 : un échec n'est pas terminé), un vocabulaire COMPLET ; les spécificités en "
              "crochets (`eta_for` = le triplet d'ETA, déclaré UNE fois dans le module de tâches "
              "— `<app>_eta_key_size`, que la glu rend aussi à `record_run` — pour une app à un "
              "seul process ; une card à process est estimée par `process_runs.launch_eta`), "
              "`extra`, "
              "`progress_of` — même crochet que `batch_views` —, `pipeline_model` pour la bande "
              "des process, `domains` pour une barre par domaine ; utilisateur par défaut : "
              "connecté, sinon anonyme). Le générateur d'apps la consomme. Critère "
              "`progress_views_common` ; contrat générique "
              "`tests_item_lifecycle_contract` (clés d'une card et de la file, toutes les apps)",
              'wama/common/utils/progress_views.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §11',
              annexes=('wama/common/tests/tests_progress_views.py',
                       'wama/common/tests/tests_queue_zip.py'),
              depends_on=('task_skeleton', 'batch_views')),
    # Ajouté le 2026-10-03 (P5, 5.3) : la décision du 2026-08-25 (`MODES_QUEUE_UX §5ter`) enfin
    # construite — elle attendait une MÉMOIRE que les modèles de lot n'avaient pas.
    Mechanism('batch_settings', "Réglages de référence d'un lot (promotion fille ↔ mère)",
              "UNE ligne par lot (`BatchSettings`, adressée comme `ProcessRun`) : ce que la mère "
              "TIENT pour référence — posé par sa ⚙ (`batch_update` la retient désormais) ou PROMU "
              "d'une fille (`batch_promote`, POST `source=`) ; « ↓ réaligner » (`batch_realign`) la "
              "repose sur toutes les filles et efface les écarts individuels. La charge utile est "
              "DÉCLARÉE (`promote_payload`), par défaut les réglages du SCHÉMA lus par la règle de "
              "la révision ; le monde Data y mettra son protocole — même geste, deux charges. Les "
              "trois gestes écrivent par le chemin de la ⚙ de lot (deux temps, un refus n'écrit "
              "rien) ; la référence suit la duplication et part avec la suppression. 2026-11-05 : "
              "une fille garde ses VALEURS PROPRES (`own_settings` — liées à son entrée, tirées de "
              "son fichier ou entrée elle-même, ou réglées à la main), selon la PORTÉE du geste "
              "(`SCOPES`) et le choix « remplacer aussi » ligne par ligne ; la page les lit "
              "(`common:api_batch_own_settings`). Surfaces : la ⚙ et le volet de la mère "
              "(« Réaligner », avec sa portée) et d'une fille (« Faire de ses réglages la "
              "référence ») — `WamaParams.batchAlignment`, à côté des réglages (Fabien, 05/11 ; le "
              "menu « … » du 02 au 05/11) — et l'outil d'assistant `update_batch_settings`. "
              "9 apps câblées + le générateur ; le composer suit avec son câblage pipeline",
              'wama/common/services/batch_settings.py', 'docs/construction/ui/MODES_QUEUE_UX.md §5ter',
              annexes=('wama/common/tests/tests_batch_views.py',),
              depends_on=('batch_views', 'item_revisions')),
    # Ajouté le 2026-10-19 (demande de Fabien : « seul le numéro identifie un batch »).
    Mechanism('batch_identity', "Identité d'un lot (titre, ce qui varie, nom donné)",
              "Ce que la card mère, le volet, le menu « Ajouter à un lot », le calendrier, la page "
              "des partages et les notifications DISENT d'un lot — tout LU, rien déclaré : l'ENTRÉE "
              "de chaque élément (spec de la fiche Infos, son vrai nom par la provenance), "
              "l'ORIGINE (fichier de lot, sinon dossier commun des sources), ce qui VARIE (réglages "
              "`chip=True`, `card_chips.varying_chips_for_items`), et le NOM donné à la main "
              "(`BatchLabel`, adressé comme `BatchSettings`), qui prime. Titre : nom donné, titre "
              "LU dans le contenu (spec `content_title`, le plus lu des éléments — les pages d'une "
              "partition, 2026-11-08 ; le numéro de page lu, spec `content_page`, les RANGE : "
              "`order_by_read_pages`), entrée "
              "commune, fichier de lot, dossier, sinon plage des entrées. Deux requêtes par page, "
              "posées par `batch_common.attach_identities` dans les TROIS constructeurs de file "
              "(`build_batches_list`, le converter, l'index généré en FK directe). Geste « Renommer "
              "le lot… » du menu de la card mère → `common:api_batch_label` (`editable_or_404`). Rangé sous sa source, "
              "le lot en est le PIED, une ligne (`foot_of`, `_batch_foot.html`, 2026-12-29)",
              'wama/common/services/batch_identity.py', 'docs/construction/ui/CARD_DESIGN.md §3quater',
              annexes=('wama/common/tests/tests_batch_identity.py',
                       'wama/common/templates/common/_batch_card.html'),
              depends_on=('batch_settings', 'card_chips', 'detail_registry')),
    # Ajouté le 2026-12-10 (décision de Fabien), devenu l'ordonnanceur de lot le 2026-12-13
    # (ROUTE §10.6 4.5).
    Mechanism('batch_plan', "Plan d'exécution d'un lot et ordonnanceur (commun / varie, cycles de lot)",
              "Ce qu'un lot jouera, DÉDUIT des déclarations : une étape est COMMUNE aux cards quand "
              "aucun réglage qui diffère entre elles ne la périme (`watched_of`, son interrupteur, "
              "le modèle de la card qu'elle emploie), ni elle ni son amont, et qu'elle a lieu sur "
              "toutes ; sinon elle VARIE (`compute`, montré par étape sur la bande « Étapes du "
              "lot », `batch_process_rows`). Et dans quel ORDRE : par CYCLES DE LOT (`Round`, "
              "`optimized`) — un modèle joue toutes les étapes qui lui reviennent avant qu'un autre "
              "ne le remplace, les étapes consécutives d'une card d'un même modèle d'affilée —, à "
              "côté de l'ordre séquentiel (`sequential`) et du gain de l'un sur l'autre (`gain` : "
              "les changements de modèle, `eta_estimator.switch_seconds`). Le modèle d'une étape "
              "est celui que le lancement a retenu ou que la card désigne ; en mode optimisé, "
              "l'ordonnanceur TIRE celui d'une card ouverte avant de grouper, UNE fois pour son "
              "lancement (`task_skeleton.launch_fact`, `auto_model.launch_key`), et la card joue ce "
              "tirage ; un « auto » que seul l'appel tranche (détecteur, prévision qui se tait) "
              "reste à sa place. L'ORDONNANCEUR s'exécute DANS le squelette : avant chaque "
              "étape, une card CÈDE quand son cycle n'est pas venu (`must_yield`, `yield_card` : en "
              "attente, sans finir) ; à chaque issue, `card_issue` lance le passage suivant d'une "
              "répétition et réveille les cards dont le tour est venu, par le message d'une "
              "re-livraison. Aucun état à lui : il recalcule depuis les lignes du plan, l'état des "
              "cards et leur mémoire de lancement. Le MODE voyage avec le geste du ▶ du lot "
              "(`gesture`, `note_gesture`, `retain_gesture` : séquentiel, optimisé, AUTO) ; AUTO se "
              "tranche une fois pour le geste (`decide_auto`) contre deux SEUILS du registre des "
              "limites (`accounts.limits`, `batch_gain_share`, `batch_gain_minutes`) ; `set_mode` "
              "le défait ; une card qui quitte son lot hors de sa tâche (arrêt, réconciliation) le "
              "lui dit (`card_left`), une cession dont la mémoire est perdue se réconcilie "
              "(`wait_lost`). Le LOT RÉPÉTÉ : le passage est une unité du lot — à chaque issue "
              "(`repetition_issue`), une répétition dont plus aucune card n'est en vol lance le "
              "passage suivant de toutes ses cards d'un geste (`_next_pass`), chaque passage gardé "
              "en version sur demande (`_keep_pass`), son compte DURABLE écrit dans le fait `produit` "
              "auquel la révision se rattache (`pass_detail`, `_counted_passes` : il lit aussi les "
              "révisions) ; une répétition restée sans issue reprend au chargement de la file "
              "(`resume_repetitions`). Le PLAN D'ESSAIS (marche 7, 2026-12-21) : une card qui tient "
              "un réglage en plusieurs valeurs joue l'amont commun, dérive ses VARIATIONS, leur prête "
              "cet amont et les lance (`await_variations`), puis cède jusqu'à l'issue de la dernière "
              "(`_wake_source`) ; le process qui les FUSIONNE (`ProcessSpec.fuses_variations`) ferme "
              "ce qui varie — lui et son aval sont joués par la source (`variation_steps`), sur ses "
              "membres actifs et réussis, la variation trop isolée écartée à 2 écarts-types "
              "(`fusion_members`, `wama_data/functions/fusion/versions`). ✅ marches 2, 3a, 3b "
              "(2026-12-13), 4 et 5 (2026-12-14 : modes, AUTO, seuils, issues manquantes ; lot "
              "répété) ; 🔄 marche 7 (plan d'essais, paliers 1-4, 2026-12-21). CE QUE LE LOT DIT "
              "(marche 6, 2026-12-24) : `lot_progress` recalcule à chaque lecture, sans tirer de "
              "modèle ni rien écrire, son ordre et ce qu'AUTO a pesé, le cycle en cours, les cards "
              "qui attendent, le passage d'une répétition et les cards qui l'ont quittée ; une "
              "adresse commune du lot le sert et le bascule (`common:api_batch_order`, outil "
              "`set_batch_order`), la card mère l'écrit sous elle et offre le choix du mode accolé à "
              "son ▶ (`mode_choices`, `queue-actions.js`) ; AUTO est le défaut du ▶ d'un lot. Le "
              "VOLET du lot sélectionné redit cet ordre et sa bascule (2026-12-24) : un miroir de "
              "la ligne de la card mère, tenu par la brique qui la lit (`mirrorBatchOrder`) — une "
              "lecture, deux vues ; l'aperçu d'une card avance à chaque fin d'étape (mécanisme "
              "`preview`, face `latest`)",
              'wama/common/services/batch_plan.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6',
              annexes=('wama/common/templates/common/_batch_processes.html',),
              depends_on=('process_pipeline', 'card_activity', 'item_revisions', 'task_skeleton',
                          'process_runs', 'eta', 'auto_model', 'account_limits')),
    Mechanism('lot_alignment', "Un ancien lot « même fichier » rangé en source et variations",
              "Liste les lots dont toutes les cards portent la même entrée, et transforme CELUI qu'on nomme : une card "
              "source naît à sa place, qui tient les valeurs essayées ; ses cards en deviennent les variations. Seulement "
              "si le lot est déjà ce plan, une card par combinaison ; réversible, rien n'est déplacé ni effacé "
              "(2026-12-31, `WAMA_QUALITE §10.12` marche 3).",
              'wama/common/services/lot_alignment.py', 'docs/construction/ia/WAMA_QUALITE.md §10.12',
              annexes=('wama/common/management/commands/align_variation_lots.py',),
              depends_on=('derived_cards', 'batch')),
    Mechanism('queue_order', 'Ordre MANUEL de la file',
              "Position de l'entrée de file décidée par l'utilisateur (`QueueOrderMixin."
              "queue_index`, 13 modèles de batch) + 6ᵉ tri « Manuel » — le SEUL tri qui LIT une "
              "colonne au lieu de la calculer. `queue_index == 0` = jamais ordonné à la main, et "
              "passe EN TÊTE par récence : une file jamais manipulée s'affiche comme en tri "
              "`recent`, et un import arrivé après un classement manuel apparaît en haut au lieu "
              "de se noyer dans un ordre qu'il n'a pas connu. `reorder_queue` écrit 1..N. "
              "L'ordre des cards DANS un lot (2026-11-08) : `batch_common.set_batch_order`, lu par "
              "la vue `reorder` des deux fabriques de `queue_manipulation` et par "
              "`batch_identity.order_by_read_pages` (les pages d'une partition rangées seules par "
              "le numéro de page lu, spec `content_page`)",
              'wama/common/models.py', 'docs/construction/ui/CARD_DESIGN.md §3bis',
              annexes=(),
              symbol='QueueOrderMixin'),
    Mechanism('output_naming', 'Nom du fichier de sortie',
              "Une règle unique pour les 8 apps à liaison PRÉCOCE, en deux familles : entrée "
              "FICHIER → `<stem>_<process>_<modèle>[_<i>]<ext>` (l'utilisateur retrouve SON nom, "
              "augmenté de ce qu'on lui a fait et avec quoi) ; entrée PROMPT → "
              "`<process><id>_<modèle>[_<i>]<ext>` (l'identifiant de card remplace le nom absent "
              "et garantit l'unicité dans un `output/` PLAT). Le suffixe `_<i>` n'apparaît QUE "
              "si la card produit plusieurs fichiers — cas réel : `imager.num_images` va de 1 à "
              "4. ⚠ Le mot de process est DÉCLARÉ (`APP_CATALOG['output_tag']`), plus écrit en "
              "dur dans chaque tâche (`blurred`, `enhanced`, `gen`… étaient invisibles à tout "
              "relevé et impossibles à changer sans toucher chaque app). ⚠ `output/` reste PLAT : "
              "c'est le NOM qui porte l'unicité, pas un sous-dossier par card — ce dernier est "
              "précisément ce qui a été démonté le 2026-08-25 (`job_<id>/`, 1,7 Go)",
              'wama/common/utils/output_naming.py', 'docs/construction/exploitation/MEDIA_STORAGE_TIERING.md',
              annexes=('wama/common/backends/anonymize.py',)),
    Mechanism('media_integrity', 'Intégrité des médias',
              "Audit MESURÉ de `media/` en 4 états : RÉFÉRENCÉ (une ligne de base pointe "
              "dessus), orphelin, RÉSIDU DE TEST, et RÉFÉRENCÉ MAIS ABSENT — ce dernier étant "
              "celui que personne ne voyait : au 2026-08-25, **33 lignes de base pointent vers "
              "des fichiers inexistants**, et un téléchargement ou un aperçu y échoue sans rien "
              "dire. Signale aussi les fichiers ÉGARÉS hors des emplacements légitimes. "
              "⚠⚠ La méthode exige DEUX signaux indépendants, jamais le nom seul : « orphelin » "
              "seul désignait 3447 fichiers sur 3779 (les sorties de workers ne passent pas par "
              "un FileField), et le nom seul aurait emporté le dépôt manuel d'une utilisatrice. "
              "⚠ Un kind de manifeste `media` a été ÉCARTÉ : `manifests/` est versionné alors "
              "que `media/` porte des données personnelles, et un export serait périmé au "
              "moindre dépôt — un contrôle toujours rouge ne protège plus rien",
              'wama/common/management/commands/check_media_integrity.py',
              # `symbole` OBLIGATOIRE pour une management command, MÊME RAISON que le middleware
              # plus haut : elle n'est jamais IMPORTÉE, elle est nommée par une CHAÎNE
              # (`call_command('check_media_integrity')`, ligne de commande, cron). Le scanner
              # compte les imports, donc il l'annonçait « sans consommateur » — faux positif
              # corrigé le 2026-08-27, en même temps que celui de `docs_integrity`.
              'docs/construction/exploitation/MEDIA_STORAGE_TIERING.md', symbol='check_media_integrity'),
    Mechanism('work_dir', 'Dossier de travail jetable',
              "Les fichiers INTERMÉDIAIRES d'un traitement ne vivent pas dans `media/`. Mesuré le "
              "2026-08-25 : `media/avatarizer/` pesait 1,69 Go pour 2101 fichiers dont 99,6 % de "
              "PNG — les frames de CodeFormer, écrites dans le dossier de sortie du job et jamais "
              "nettoyées ; `job_11` portait 1715,7 Mo pour une vidéo de 0,70 Mo. `media/` ne "
              "contient que `<app>/<user>/input|output/` et `users/` (MEDIA_STORAGE_TIERING.md) : "
              "un fichier de travail y est sauvegardé par le miroir, compté par le tiering et "
              "servi par Apache pour rien. Le `with` rend le nettoyage STRUCTUREL au lieu d'être "
              "une convention qu'on oublie. ADOPTÉ par 5 sites (avatarizer/codeformer, "
              "describer/views, enhancer/views, reader/glm_ocr, describer/video_describer) ; "
              "le dernier site, la boucle vidéo de l'enhancer (ex-`tasks.py:534`), porté le 26/08, "
              "n'écrit plus d'intermédiaire depuis le 2026-10-29 (rendu commun `video_render`, qui "
              "agrandit et encode au fil de la lecture) ; la glu `enhancer/tasks.py` garde le sien "
              "pour ranger la sortie. ⚠⚠ L'audit AUTOMATIQUE "
              "des `mkdtemp` a mal classé 2 sites sur 6 — `glm_ocr` déléguait par contrat "
              "DOCUMENTÉ, `enhancer/tasks` nettoyait déjà — mais la lecture site par site a "
              "trouvé l'inverse, des fuites qu'aucun motif ne voyait : un `rmdir` conditionné à "
              "« si le dossier est vide » qui ne se déclenchait donc jamais, un nettoyage placé "
              "APRÈS l'appel qui sautait sur exception, et un `except ImportError` qui empêchait "
              "un repli d'exister. Un relevé par motif oriente ; il ne conclut pas. "
              "Porte aussi `purge_job_dir` : la suppression d'une card doit emporter le dossier du "
              "job — 13 dossiers `job_*` orphelins relevés contre 4 rattachés. Depuis le 2026-12-21 "
              "(Fabien : aucune copie dans WAMA sauf la copie de LECTURE d'un fichier qu'un moteur "
              "ne lit pas tel quel), c'est le domicile de toute copie de lecture du son — la zone "
              "d'une card coupée, un canal, une fenêtre (`audio_decode.write_kept`, "
              "`split_channels`, `per_channel`, `per_window`) ; garde `tests_media_marks`",
              'wama/common/utils/work_dir.py', 'docs/construction/exploitation/MEDIA_STORAGE_TIERING.md',
              annexes=('wama/common/backends/codeformer_backend.py',
                       'wama/avatarizer/views.py')),
    Mechanism('notifications', 'Notifications',
              "notify_job_end() — LA fin d'un traitement (squelette de tâche) : e-mail "
              "(notify_job) et notification DANS WAMA au propriétaire selon ses préférences, "
              "puis aux collaborateurs ; la notification DÉSIGNE son élément (app + type + id), "
              "ce que relève la passerelle pour poster la fin dans le fil d'origine (2026-10-06) ; "
              "notify_in_app() — DANS WAMA (badge de l'en-tête, page /common/notifications/, "
              "lu / non lu) ; notify_in_app_grouped() — UNE notification non lue par compte et par "
              "type, mise à jour tant qu'elle attend (une file qui grossit ou se vide : « 4 "
              "souvenirs à valider », close quand il n'en reste aucun, 2026-12-02) ; SOUND_BY_KIND — les types qui SONNENT dans la page (fin de "
              "traitement), selon le réglage « Son dans WAMA » du profil ; notify_admins() — "
              "les deux canaux vers les administrateurs (mort d'un worker)",
              'wama/common/utils/notifications.py', 'docs/construction/exploitation/WAMA_COLLABORATION.md',
              annexes=('wama/common/context_processors.py',
                       'wama/common/templates/common/notifications.html')),

    )),

    *_domain(UI_DOMAIN, (
    # Les briques FRONT d'un mécanisme (js/partials) sont ses ANNEXES : même identité, le
    # comptage voit alors aussi les gabarits qui les référencent (balise <script>, include).
    Mechanism('param_schema', 'Schéma de paramètres',
              "Source unique des réglages d'app : volet droit, modales (item ET lot, "
              "`context`) et DÉFAUTS APPLICABLES d'un élément naissant (applicable_defaults, "
              "filtre show_if au vocabulaire du moteur JS) sont dérivés de lui. Depuis le "
              "01/09 il porte AUSSI LA cascade des valeurs effectives (effective_settings : "
              "défauts du schéma ← preset ← réglages POSÉS — formulation Fabien, ROADMAP "
              "§23.2bis) : la base ne stocke que le POSÉ (vide = « le preset décide »), les "
              "défauts restent au schéma — c'est ce qui rend un preset POSSIBLE, et ce qui a "
              "remplacé resolve_options du converter + les défauts en dur des backends. Depuis le "
              "12/10 (ROUTE §10.6 3.3bis, R1) c'est LA forme de tous les mondes : le pont "
              "`param_from_spec` projette les `ParamSpec` d'une fonction sans perte (depuis le 15/12 un "
              "`ParamSpec.task` y devient le select de catalogue de sa tâche, « auto » compris — "
              "ROUTE §10.6 5.5, et un `ParamSpec.label` le nom lu au-dessus du champ, la clé à "
              "défaut ; un choix d'`enum` y porte son nom, `(valeur, nom)`), le Studio rend "
              "tous ses nœuds par WamaParams (renderer commun `media_picker`, `isGesture`), et la "
              "PORTE des refus (`schema_refusals`/`checked_values` : choix hors liste, nombre "
              "illisible ou hors grille) est lue par la porte des outils, le lancement d'un graphe, "
              "l'exécution d'une fonction et le moteur de vue Data — et depuis le 04/12 par toute voie "
              "d'un réglage de card (`refuse_unreadable` : ⚙ d'un élément et d'un lot, volet, naissance, "
              "400 par `SettingsRefusedMiddleware`), jamais sur une valeur déjà tenue (`held`). Depuis le 18/10 un PORTEUR "
              "peut valoir une LISTE, lue « l'une de » par les deux juges de `show_if` (la nature "
              "encore inconnue de ce que reçoit un nœud du Studio : les réglages de chaque nature "
              "possible se montrent), et la réduction de la ⚙ d'UN process a son jumeau serveur "
              "(`scoped_names` ⟷ `scopedSchema`), lu par le nœud d'étape et son exécuteur. La "
              "TEMPÉRATURE commune (2026-10-21) : `temperature_param(<champ modèle>)`, type "
              "`temperature` (vide = celle du modèle), lié à son modèle par une LISTE de `cap_from` "
              "(`cap_bindings` ⟷ `capBindings`) — grisé s'il ne tire pas, valeur de l'éditeur "
              "rappelée, borné au maximum et au minimum du moteur, une ligne qui dit si le "
              "résultat est REPRODUCTIBLE (2026-10-22). Et une condition `show_if` dont le champ "
              "n'est pas RENDU dans le conteneur ne cache rien (même date). Un réglage `advanced` "
              "sans groupe se range dans le groupe « Avancé » replié sur TOUTE surface, la "
              "température comprise (même date), avec ses deux voisins `seed_param` / "
              "`top_p_param` (types `seed`, `top_p`) ; vide = un CHOIX pour eux et une `model_range` "
              "(`EMPTY_IS_NONE_TYPES`), la graine de l'imager comprise. Un réglage posté HORS de la "
              "nature de l'élément — sa condition ne lit que des porteurs cachés — n'est pas écrit "
              "(`settings_outside_nature`, lu par `read_settings_payload`, 2026-11-19 : jumeau à "
              "l'écriture d'`applicable_defaults`). Le VIDE posté (2026-11-25, décision de Fabien) : "
              "une valeur là où le TYPE le dit — un texte vidé, un nombre sans défaut, un tirage ou "
              "le curseur rendus à la cascade, un choix qui propose le vide (`emptied_values`, lu "
              "par la ⚙ d'une card et d'un lot, le volet, la naissance) —, « non fourni » ailleurs ; "
              "un choix qui ne change rien a sa VRAIE valeur, `none` / `original` / `auto` "
              "(`neutral_choices`, `is_neutral`, `without_neutral` pour un moteur à options). Plus "
              "aucune liste par app (`empty_is_value`, R248). Un curseur qui ÉCRIT des réglages "
              "(`effect_source`, même jour — le converter) DIT ce que sa position pose, l'écrit "
              "dans les champs que l'« Avancé » surcharge ; la naissance commune et la mémoire du "
              "volet lisent la même déclinaison, que l'app inscrit au registre serveur "
              "(`effect_sources`, 2026-11-26 : `register_effect_source`, `schema_effects`, route "
              "`common:intent_effect` que lit `WamaParams.effectText`) — la jumelle générée en hérite. "
              "Une PLAGE entre deux bornes (type `interval`, 2026-11-28 : un curseur à deux poignées, "
              "valeur `{low, high}`, `_coerce_interval`, ses repères lus sur une sortie par "
              "`options_from`) et l'INVERSION d'un réglage d'un geste (`invertible` : les cases d'un "
              "`multiselect` échangées, « hors de la plage » pour un `interval`). Une LONGUE "
              "multi-sélection se montre compacte (étiquettes, recherche, liste groupée dépliable, "
              "2026-12-03 — les classes à flouter de l'anonymizer). La ⚙ de LOT en une brique "
              "(`WamaParams.batchSettingsModal`, 2026-12-04 : valeurs partagées, refus dit, lancement "
              "seulement si l'enregistrement a tenu) — `INPUT_MODEL_MATCHING §7ter`. UN SEUL MOYEN, "
              "AUCUN CHOIX PROPOSÉ (2026-12-14, `ROUTE §10.6` 5.5) : un menu à une seule option "
              "retenable montre le NOM de ce moyen à la place du menu — la seule différence, la "
              "valeur enregistrée inchangée — règle `sole_means`, tranchée pour le compte par "
              "l'endpoint des selects et par toute source d'options (`sole_payload` : `sole`, et "
              "`held` : les valeurs tenues qui y mènent), jumeau `soleMeans` pour les choix fixes ; "
              "l'aide de modèle (`wama-model-help.js`) décrit ce moyen, pas l'« auto » tenu",
              'wama/common/utils/param_schema.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              annexes=('wama/common/static/common/js/wama-params.js',
                       'wama/common/templates/common/_settings_modal_footer.html',
                       'wama/common/utils/effect_sources.py')),
    Mechanism('model_capabilities', 'Vocabulaire des capacités',
              "Canonicalise capabilities (tâche, modalités, entrées) — source du filtrage UI ; "
              "`category` (vocabulaire fermé `CATEGORY_LABELS`) range un select de modèle en "
              "optgroups (`options_group=\"category\"`, 2026-09-29) ; bornes de TAILLE "
              "(`native_resolution`/`min_resolution`/`max_resolution`, `resolution_bounds`) "
              "pour l'image comme la vidéo — les tailles proposées en dérivent (2026-09-30), règle "
              "COMMUNE depuis le 2026-11-29 (`IMAGE_SIZE_PRESETS`, `size_config`, "
              "`recommended_sizes`, route `common:api_model_sizes`) que lit le choix de taille "
              "d'un couple largeur × hauteur du schéma (`cap_from` de mode `sizes`) ; les pas et "
              "le guidage RECOMMANDÉS (`recommended_steps`/`_guidance`), que VIDE désigne dans une plage "
              "laissée au modèle (type `model_range`, `cap_from` de mode `recommended`) et que le "
              "lancement lit sur le modèle réellement tiré (`param_schema.model_owned_values`, "
              "2026-12-03) — la valeur appliquée reste sur la ligne du process "
              "(`process_pipeline.applied_settings`, 2026-12-04), dite au volet et gardée par une version ; la taille que l'écran montre (`size_choice`), préréglage de la naissance "
              "(`param_schema.model_presets`) ; les AUTRES réglages qu'un moteur dit lire (`reads_settings` → `params`, "
              "`_engine_settings`, 2026-12-01 — le dialogue de Higgs) ou qu'il dit régler par un "
              "booléen (`ENGINE_SETTING_FLAGS`, 2026-12-06 — la DURÉE, que YuE2 ne règle pas), que "
              "lit le mode `reads` ; la "
              "TEMPÉRATURE d'un modèle qui tire, quel que soit son type (2026-10-21) : `params` ∋ "
              "`temperature`, `recommended_temperature` (Ollama : son fichier de modèle), "
              "`max_temperature` ; la graine et le top_p (2026-10-22) : `params` ∋ `seed` / "
              "`top_p`, `recommended_top_p`, déclarés par le moteur (`reads_seed`, `default_top_p`)",
              'wama/common/utils/model_capabilities.py', 'docs/construction/ui/INPUT_MODEL_MATCHING.md',
              annexes=('wama/common/static/common/js/wama-model-caps.js',
                       'wama/common/static/common/js/wama-input-match.js',
                       # Côté SERVEUR de wama-input-match (meta catalogue + labels INPUT_TYPES),
                       # extrait de composer/imager le 2026-08-17 (adoption ×7) ; `card_match`
                       # (2026-10-21) : la card d'une app à côté de son volet généré (Studio).
                       'wama/common/utils/input_match.py',
                       # Spécialisation TTS du côté serveur : les DEUX apps à select de moteur
                       # TTS (synthesizer, avatarizer) lisent le même catalogue. Extrait de
                       # synthesizer/views.py au 2ᵉ consommateur, 2026-08-28.
                       'wama/common/tts/ui_meta.py',
                       'wama/common/static/common/js/wama-model-help.js')),
    Mechanism('detail_registry', 'Inspecteur — champs de détail',
              "Schéma canonique des infos d'item affichées au volet droit",
              'wama/common/utils/detail_registry.py', 'docs/construction/ui/INSPECTOR_DETAIL_FIELDS.md',
              annexes=('wama/common/static/common/js/wama-inspector-autofill.js',
                       'wama/common/templates/common/_inspector_banner.html')),
    Mechanism('preview', 'Preview unifiée',
              "Registre d'adaptateurs par modèle : la preview des cards vient du commun, pas des apps ; "
              "un MIME `model/…` ouvre la visionneuse 3D commune (`wama-3d-viewer.js`, three "
              "vendorisé), chargée À LA DEMANDE par l'importmap — sans importmap, téléchargement "
              "(2026-09-13, §17ter trou 2). Les faces entre Entrée et Sortie sont les PROCESS du "
              "pipeline de la card, DÉRIVÉES de ce qu'il déclare (`_process_faces`, 2026-10-12 — "
              "elles se déclaraient à la main, `register(faces=)`, R119) : libellé du process, "
              "résultat lisible (`ProcessSpec.result`, un texte) ou fichiers (`outputs`), rendu par "
              "le TYPE du port de sortie — des `detections` dessinées sur l'entrée par "
              "`WamaPreviewOverlay` (boîtes, libellés, confiance : des options d'AFFICHAGE de la "
              "surcouche, 2026-11-28 — les COUCHES déclarées au choix du compte depuis le "
              "2026-12-19, mécanisme `overlay_layers` ; la face PENDANT porte les détections de son "
              "image en donnée, `publish_partial(overlay=)`) ; une face "
              "qui montre ce que montre déjà une autre n'est pas une étape de plus. La dernière face "
              "qui montre l'entrée est la référence de Comparer, ouvert aux VIDÉOS synchronisées "
              "(2026-10-05). La modale "
              "porte les mêmes faces d'où qu'on l'ouvre (volet, vignette de card), suit la "
              "face PENDANT en direct avec ses vues — par le MÊME suiveur que le volet "
              "(`followDuring`) —, et son PLEIN ÉCRAN est elle-même agrandie "
              "(la surcouche image seule ne sert plus qu'aux galeries sans élément). Depuis le "
              "2026-10-12 : la face Entrée se lit, comme la Sortie, dans les clés canoniques du "
              "detail (`source_file`, sinon `source_text`) sous la règle des ports (travail, sinon "
              "prompt, jamais référence) ; UNE fabrique de face fichier (`file_face`, texte d'un "
              ".docx extrait) sert les cards ET le filemanager ; un texte inline voyage sous la "
              "seule clé `content` ; une card ouvre son entrée par le geste commun "
              "`.preview-media-link` (geste nocturne `<app>.preview`). Depuis le 2026-10-13, UNE "
              "brique front (`media-preview.js`, `WamaMediaPreview`) porte tout l'aperçu : rendu "
              "en ligne (cards, volet, fenêtre de sélection), bascule des faces COMMUNE au volet et "
              "à la visionneuse (`sidesBar`, Pendant compris — le volet en avait sa copie), "
              "Comparer (`compareFaces`, `compareView` ; fichier par fichier pour une sortie multiple, "
              "titré par ses deux fichiers), suiveur Pendant, visionneuse, et UNE "
              "navigation : une séquence (les cards de la file, les fichiers d'un dossier du "
              "gestionnaire, une galerie) puis les fichiers d'une sortie multiple — ←/→ fichier "
              "par fichier puis élément voisin, ↑/↓ d'élément en élément, face gardée, volet "
              "resynchronisé à la fermeture ; le volet et le gestionnaire de fichiers en sont "
              "consommateurs (geste nocturne `common.preview_navigation`). Depuis le soir du "
              "2026-10-13, la FORME d'un résultat de process se déclare "
              "(`ProcessSpec.result_format`) : markdown mis en forme, RAPPORT de cohérence "
              "(score coloré, version proposée en regard du texte vérifié), tours de PAROLE "
              "(`segments`, le locuteur dans sa couleur) ; la face « Évaluation » (mesure contre "
              "la référence, `result_evaluation`) vient APRÈS la Sortie (`sides.after`) ; la "
              "visionneuse offre les TÉLÉCHARGEMENTS que l'app déclare (`export_formats`) et "
              "compte les mots de toute face texte — ce que portaient les modales propres du "
              "describer et du transcriber, retirées (R125, R126). Depuis le 2026-10-20, la CARD "
              "suit la face PENDANT comme le volet et la visionneuse — le describer y écrivait "
              "seul son texte partiel, le transcriber le recopiait dans le panneau de Speak (R158, "
              "R162). Depuis le 2026-11-18, l'aperçu de CHAQUE card est l'AFFICHEUR DE FACES "
              "commun (`mountCardFaces`), posé par UN hôte (`common/_card_preview.html`, cards "
              "réelles et générateur) : l'Entrée dès qu'elle existe, la face Pendant suivie, la "
              "Sortie, les onglets des faces — l'hôte n'était posé qu'une fois la sortie produite, "
              "avec un hôte d'attente à part (`data-card-during`, retiré) ; une face PARTITION y est "
              "la face « Partition » de la visionneuse (`renderInline`, partout où une face se "
              "montre). Depuis le 2026-10-28, la VIGNETTE d'un fichier est une brique "
              "(`tileHtml` : l'image, la 1ʳᵉ image d'une vidéo, sinon l'icône de la famille du "
              "type), décidée par le type que le serveur résout — lue par la grille d'une sortie "
              "multiple, la fenêtre de sélection et la médiathèque, qui l'écrivaient chacune et "
              "dont la dernière décidait par la nature de l'onglet (R183). Le même jour, "
              "l'AFFICHEUR DE FACES d'un élément devient commun (`faceViewer` : face par défaut, "
              "Pendant suivi puis Sortie, onglets, Comparer, double-clic vers la visionneuse) — le "
              "volet le portait seul pour son hôte unique ; il l'emprunte, et chaque ligne de job "
              "de l'échange de l'assistant le monte sous sa barre (geste `common.preview_chat_job`). "
              "Depuis le 2026-11-05, une VIDÉO de l'aperçu suit l'AXE de temps commun (`playOnAxis` : "
              "la vidéo seule, les deux de Comparer sur le même axe — l'ancien `syncVideos` retiré), "
              "l'horloge passe d'une face à l'autre par l'axe, la visionneuse passe à l'axe les "
              "touches du magnéto (Espace, J/K/L, Début/Fin) et la surcouche dessine l'image "
              "PRÉSENTÉE (`requestVideoFrameCallback`) — précision mesurée par `common.preview_sync`. "
              "2026-11-19 (Fabien : « l'aperçu ouvert en modale ne garde pas les sélections de "
              "l'aperçu de la card ») : un aperçu EN LIGNE qui ouvre la visionneuse (double-clic sur "
              "la card, `faceViewer.open` du volet et de l'échange) lui passe ce qu'il tient — "
              "position, lecture en cours, audio écouté d'une partition (`_heldBy`, `_openHeld`) —, "
              "le passage que la visionneuse fait déjà d'une face à l'autre ; l'horloge d'un hôte "
              "se lit au lecteur audio COMMUN avant tout `<audio>` du DOM (`_hostMedia`). "
              "2026-12-24 (ordonnanceur de lot, `ROUTE §10.6` 4.5) : l'aperçu d'une card AVANCE à "
              "chaque fin d'étape — le côté réservé `latest` rend la face de la dernière étape "
              "finie et à jour de la chaîne (`_latest_side`, lue de `AppPipeline.up_to_date`), une "
              "card en cours la demande au lieu de son Entrée, et le point d'état d'une étape qui "
              "passe au vert (`data-s`) la fait redemander (`faceViewer.advance`) ; une face "
              "choisie à la main reste, ses onglets se complètent (geste `common.preview_step_end`)",
              'wama/common/utils/preview_registry.py', '',
              annexes=('wama/common/utils/preview_utils.py',
                       'wama/common/static/common/js/media-preview.js',
                       'wama/common/templates/common/_card_preview.html',
                       'wama/common/static/common/js/wama-preview-overlay.js',
                       'wama/common/services/ui_smoke_preview_sync.py',
                       'wama/common/static/common/js/wama-3d-viewer.js',
                       'wama/common/templates/common/_three_importmap.html')),
    Mechanism('card_gear', 'data-* du gear ⚙ des cards',
              "data-* du ⚙ DÉRIVÉS du schéma (contrat cardSettings de l'inspecteur, qui lit "
              "la RACINE de card PUIS le bouton) — schéma en objets Param OU en dicts "
              "(chemin des vues générées) ; booléens 'true'/'false', tous les params item "
              "émis (anti-résidus)",
              'wama/common/utils/card_gear.py', ''),
    Mechanism('card_chips', 'Chips méta des cards',
              "Chips des cards GÉNÉRÉS du schéma params (chip=True), groupés par section v3 "
              "(chips_by_section) ; `values` pour les réglages vivant en JSON (même assiette "
              "que card_gear), `extra` pour les chips d'app déjà formés. Porte aussi les "
              "réglages COMMUNS aux filles pour la card MÈRE (common_chips_for_items + "
              "partial _batch_meta_chips — slot meta_template, généralisation du pilote "
              "transcriber, porté aux 10 apps le 31/08), leur pendant, ce qui VARIE d'une fille "
              "à l'autre (varying_chips_for_items, identité du lot, 2026-10-19) et les propriétés d'ENTRÉE "
              "(input_props_for, extraite du pilote reader)",
              'wama/common/utils/card_chips.py', 'docs/construction/ui/CARD_DESIGN.md §10.3',
              annexes=('wama/common/templates/common/_card_chips.html',
                       'wama/common/templates/common/_batch_meta_chips.html')),
    # Entrées créées le 2026-08-31 (audit) — trois briques du périmètre UI sans identité :
    # l'inspecteur n'existait sur la carte que comme annexe/domicile d'autres entrées, la
    # 6ᵉ action de card (⬇) n'avait aucune entrée, la déclaration du volet non plus.
    Mechanism('inspector', 'Inspecteur contextuel (volet droit)',
              "Trois étages (card / lot / file) : sélection → Infos + preview + actions "
              "clonées (cloneActions) + PARAMÈTRES reflétés (initFromSchema : panel "
              "read/apply dérivés du schéma, cardSettings via card_gear) ; son aperçu (rendu, "
              "faces, visionneuse) vient de la brique `preview` (`media-preview.js`, 2026-10-13 — "
              "il l'hébergeait, et recopiait la bascule des faces). Depuis le 2026-12-26 les réglages "
              "seuls attendent les listes du volet (`WamaParams.afterOptions`), inertes jusque-là",
              'wama/common/static/common/js/wama-inspector.js', 'docs/construction/ui/WAMA_VOLETS.md',
              annexes=('wama/common/templates/common/_inspector_actions.html',),
              symbol='WamaInspector',
              depends_on=('detail_registry',)),      # global de base.html : compté par son symbole
    Mechanism('export_formats', 'Formats de téléchargement (⬇ late-binding)',
              "Vocabulaire commun des formats choisis AU TÉLÉCHARGEMENT (libellé, icône, "
              "groupe) + split-button dérivé de la déclaration export_binding — pendant "
              "late-binding d'output_formats ; 6ᵉ action de card. Depuis le 2026-09-18, porte "
              "aussi le REGISTRE des builders de rendu (`register_export_builder`, un par app "
              "late-binding, chemin pointé résolu à l'usage) : c'est ce qui permet au geste "
              "médiathèque de rendre le format choisi par LE MÊME code que le ⬇. Depuis le "
              "2026-10-02 le ZIP de LOT lit les deux mêmes déclarations (fabrique "
              "`make_batch_views`, format borné par `requested_format`, bouton de la card mère "
              "rendu par ce même ⬇) : les trois niveaux — card, lot, barre de file — parlent "
              "`?format=`. Depuis le 2026-10-13 la visionneuse commune offre les mêmes formats, "
              "et ce qu'un ÉLÉMENT ne peut pas rendre se déclare (`register_export_missing` : le "
              "`json` du reader sans résultat brut), lu par le ⬇ de la card (`item=`) et par elle. "
              "Depuis le 2026-11-10, le registre du rendu COMBINÉ d'un lot "
              "(`register_lot_builder`, `combined_formats` : les pages d'une partition en une "
              "partition), offert dans le menu du ⬇ unique de la card mère (tag `lot_combined`, `lot_menu`) "
              "; et, pour TOUTE app, le PDF d'un lot dont les résultats sont des pages "
              "(`combine_lot`) — le PDF étant la sortie déclarée de la nature image "
              "(`CONVERTER_OUTPUT_FORMATS`), non un format de téléchargement ; et, pour toute app "
              "qui rend ses éléments, leurs textes réunis en un document (`_joined_texts`). "
              "Depuis le 2026-11-27, le CONTENU de l'archive au choix (`lot_content_entries` : "
              "tout par dossier de card, les entrées, chaque sortie d'étape — servi par "
              "`ResultArchive.add_contents`). Depuis le 2026-12-02, « les entrées » sont ce que la "
              "card a REÇU — le fichier de chacun de ses ports et sa consigne en `.txt` "
              "(`port_fields.card_inputs`) —, le ⬇ d'UNE card offre les mêmes contenus "
              "(`card_content_entries`, `download?content=`), et une sortie d'étape JSON qu'une "
              "surface montre comme texte est offerte (`surfaces.text_fields` : paroles horodatées). "
              "`file_formats` dit en quoi se rend le fichier d'une étape : une partition "
              "(`score_export`), des mots horodatés (`subtitles`, 2026-12-04)",
              'wama/common/utils/export_formats.py', 'docs/construction/architecture/WAMA_APP_CONVENTIONS.md §6.3',
              annexes=('wama/common/templates/common/_download_button.html',
                       'wama/common/templatetags/wama_actions.py')),
    # Ajouté le 2026-11-02 (demande de Fabien : « les "À propos" et "Aide" de toutes les
    # applications sont à revérifier […] le corps pourrait aussi se mettre à jour en fonction des
    # déclarations des modèles utilisés »).
    Mechanism('app_about', "Onglets « À propos » et « Aide » d'une app",
              "Ce que l'app DÉCLARE (résumé, fonctionnalités, aide propre — jamais un nom de "
              "modèle) et ce qui se DÉRIVE : moteurs actuels (la lecture de « Modèles et "
              "publications »), RAPPORTS publiés qui la concernent (`common/reports.py`, avec la date "
              "écrite par leur générateur), entrées, sorties, capacités du catalogue, ORIGINE (WAMA et son monde, "
              "lu par `app_identity` et nommé par `world_label`, ou le bac à sable et TOUS ses "
              "développeurs). Rendus par le gabarit commun, chargés à "
              "l'ouverture de l'onglet (`/common/about|help/<app>/`) ; aucune app ne réécrit ces "
              "onglets. Une jumelle lit la déclaration de sa source ; `description_long` du "
              "catalogue en dérive",
              'wama/common/app_about.py', 'docs/construction/architecture/WAMA_APP_CONVENTIONS.md §4.3',
              annexes=('wama/common/templates/common/_app_about.html',
                       'wama/common/templates/common/_app_help.html',
                       'wama/common/tests/tests_app_about.py')),
    Mechanism('reports', 'Rapports publiés',
              "Les rapports servis à `/reports/<slug>/` (évaluations de modèles, analyses) se "
              "DÉCLARENT une fois — gabarit, titre, apps dont ils parlent (aucune pour un rapport "
              "TRANSVERSAL, que seul le menu porte). Le menu « Présentations "
              "& annexes » de l'accueil les liste, l'onglet « À propos » d'une app montre les siens ; "
              "leur date se LIT dans la page, où le générateur l'écrit (`scripts/reports/`). "
              "2026-12-21 : leurs SCHÉMAS explicatifs ont une grammaire commune (`schema_drawing.py` : "
              "vue de côté et perspective, symboles, cotes, légende, couleurs = jetons `--sch-*` de "
              "l'enveloppe) ; une app déclare les siens dans `<app>_schemas.SCHEMAS`, chacun avec ce "
              "qu'il explique (passes, familles de bascules, résultats). 2026-12-24 : un rapport "
              "qui lit une échelle de mesure DÉCLARE laquelle (`reads`) et son générateur "
              "(`builder`) ; le banc le régénère après chaque mesure rangée "
              "(`rebuild_reports_reading`) — il se complète au fil des mesures",
              'wama/common/reports.py',
              "docs/construction/ia/WAMA_QUALITE.md §Rapports d'évaluation GÉNÉRÉS",
              annexes=('scripts/reports/schema_drawing.py', 'scripts/reports/report_shell.html')),
    Mechanism('volet', 'Déclaration du volet par la page',
              "Une page DÉCLARE les sections du volet droit qu'elle garde, et les briques qui la GÈRENT (`panel=` de "
              "son entrée au menu, `PANEL_TOOLS`, `tool_slots`, 2026-12-31 : sous la fiche de l'élément, une brique par "
              "outil, réunies sous une brique mère quand elles en ont une) ; sans déclaration, l'état d'avant — les apps n'écrivent rien "
              "(context processor volet_defaut). 2026-10-28 : ses sections sont des panneaux de "
              "la disposition COMMUNE (`wama-brick-layout.js`, sans grille au centre) — "
              "réordonnées, retaillées, imbriquées, épinglées à un bord, gardées par compte et par "
              "page (`PANEL_SLOTS`, route `panel_layout`, validées par `clean_layout`) ; le volet "
              "reste celui d'avant tant que le compte n'a rien disposé, une section masquée retire "
              "son panneau (`setShown`) ; `arrangeable=False` pour une page qui a sa disposition "
              "(surface) ou la fera brique par brique (cam_analyzer) — scénario "
              "`common.panel_layout`. Même jour, étape ④ : la card d'entrée, la progression, la "
              "barre de la file et la file d'une page d'app sont les briques de la grille du "
              "centre, dans la même disposition (`centre_slots`, un jeu par domaine, marques "
              "`data-wama-brick` posées par les pièces communes ; à la hauteur de leur contenu "
              "sauf la file) — scénario `common.centre_layout`. 2026-12-01 (`WAMA_VOLETS §3-ter` "
              "marche ①) : une brique se RETIRE de la page par la croix de son titre, gardé avec "
              "la disposition (`removed`, `clean_layout`) et ramené par « Par défaut » — "
              "l'assistant aussi (`remove_brick`, une aiguille page ou surface : `layout_home`). "
              "2026-12-06 (`WAMA_VOLETS §3-ter`) : l'AGENCEMENT d'une page — ce qu'un compte y "
              "change, dit contre la page d'origine (`origin_changes`), écrit par UNE fonction "
              "(`keep_layout`) — se partage, s'adopte, et, proposé par tout compte puis validé par "
              "un administrateur, devient son défaut (`default_layout`, registre `page_layouts`, "
              "une page : Mon atelier › Agencements). 2026-12-30 : une clé PAR PAGE (`page_key_of`, "
              "l'espace de noms de la route la partageait entre trente pages) et un centre qui contient "
              "ce que la page DÉCLARE (`centre_kinds` : la file d'une app, `centre=` d'une entrée du menu, ou d'une "
              "page qu'aucun menu ne liste — un document, un classeur ouvert : `register_opened_page`)",
              'wama/common/utils/volet.py', 'docs/construction/ui/WAMA_VOLETS.md §8',
              annexes=('wama/common/panel_views.py',
                       'wama/common/services/page_layouts.py',
                       'wama/common/static/common/js/wama-panel-layout.js')),
    Mechanism('app_modes', 'Domaines → modes',
              "Schéma déclaratif des onglets-domaine et modes par app — scope la file ; un domaine "
              "NOMME son schéma de réglages (`params_schema`), sa surface est la clé de son modèle "
              "d'élément et le domaine d'un élément se dérive (`element_domain`), et se cherche en "
              "base par la même déclaration (`domain_filter`, 2026-11-01) ; un mode "
              "est un RÉGLAGE (`mode_param`) qui borne le menu de modèles (`options_mode`) ; une "
              "page à plusieurs domaines montre les volets de UN domaine (`_domain_tabs.html`, "
              "`WamaModes.domainTabs` : volets de file, réglages du volet, 2026-11-01) — celui que "
              "le SOCLE choisit depuis le 2026-11-12 : l'adresse (`?domain=`), sinon le compte "
              "(`navigation.page_domain`), le titre de la page en sélecteur (`_page_domain.html`), "
              "plus d'onglets ; chaque domaine déclare ce qu'il fait (`description`) et l'À propos, "
              "la Console et le compte de la file sont ceux du domaine de la page ; un fichier arrivé hors de sa card rejoint le domaine dont la CARD prend sa NATURE "
              "(`arrival_domain` sur `app_registry.card_work_natures`, 2026-12-15 — la lecture de la card, "
              "`card_input_ports`, que la card rend elle-même ; `file_nature`, `surface_file_nature` — la lecture propre d'un "
              "domaine déclarée par `extension_natures`), et « Envoyer vers » retient ce domaine "
              "pour la page de l'app (2026-11-01) ; un format de lot qu'aucune card ne prend en "
              "fichier est un LOT de saisies, qui va au premier domaine prenant une saisie "
              "(`sent_file_domain`, 2026-12-15 — la réponse de l'import, l'importeur de l'imager et "
              "les gestes nocturnes lisent cette règle) ; un fichier déjà reçu (URL, ligne de lot) se lit "
              "sans la porte (`domain_nature`), et une SOURCE pas encore arrivée dit sa nature par "
              "son adresse (`surface_source_nature`, 2026-11-10) ; les lots d'une page se rangent "
              "par domaine par `batch_common.batches_by_domain` (2026-11-15 : le premier élément "
              "du lot dit son domaine, la règle de la card — anonymizer, imager) ; l'outil d'ajout "
              "de l'assistant est UN par app et sert tous ses domaines (`tool_api.creator_domains` : "
              "ceux où arrive un fichier — `arrival_domains`, 2026-11-25, l'enhancer avait un second "
              "créateur pour l'audio — et ceux que l'appel nomme, 2026-12-24, la vidéo de l'imager), "
              "la réunion de leurs schémas annoncée (`param_schema.schema_union`), celui du domaine "
              "qui reçoit appliqué ; une jumelle reçoit les surfaces de domaine de sa source "
              "(`sandbox.surface_pairs`). Un domaine se NOMME `app.domaine` (2026-12-14, ROUTE "
              "§10.6 4.5 D1) ; ce que l'ancienne forme `<préfixe>_<app>` avait écrit se réaligne par "
              "`services/domain_realignment.realign` (migration locale `common/0069`)",
              'wama/common/utils/app_modes.py', 'docs/construction/ui/MODES_QUEUE_UX.md',
              annexes=('wama/common/static/common/js/wama-modes.js',
                       'wama/common/templates/common/_domain_tabs.html',
                       'wama/common/services/domain_realignment.py')),
    Mechanism('app_base_js', 'Socle JS des apps',
              "Plomberie commune file/cards : csrfFetch, urls et `Poller` — LA boucle "
              "d'interrogation du navigateur : jamais deux requêtes en vol, muette en onglet caché "
              "(2026-10-13 ; toute boucle des apps passe par lui, garde `tests_poller_js`) ; "
              "`loadScript` / `loadStyle` — LE chargement à la demande d'un module ou d'une feuille "
              "(2026-10-28 : trois copies privées réunies, garde `tests_script_loader`) ; `sendLine` — LA file "
              "des enregistrements : un envoi après l'autre, son rang, rien de perdu en quittant la page "
              "(2026-12-27 : quatre copies réunies)",
              'wama/common/static/common/js/wama-app-base.js', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              symbol='WamaApp'),            # global de base.html : compté par son symbole
    Mechanism('state_presentation', "Présentation des états",
              "L'APPARENCE d'un état (libellé, classe de badge, classe de texte, icône) déclarée "
              "UNE fois et poussée au client (`window.WAMA_STATES`, par le processeur de contexte "
              "global — le mécanisme qui sert déjà `WAMA_APP_CATALOG`) : gabarits, maps JS et "
              "inspecteur en DÉRIVENT au lieu de la recopier. Mesuré le 2026-09-18 : CINQ "
              "écritures du même fait, dont une DANS le commun (le ternaire de `wama-inspector.js`, "
              "qui ne connaissait que 4 états sur 7). ⚠ Le VOCABULAIRE (valeurs, libellés, alias) "
              "reste au domicile du modèle : ce module l'IMPORTE et n'ajoute que l'UI — la couche "
              "modèle n'a pas à connaître `bg-warning`. Les couleurs, elles, restent au CSS",
              'wama/common/utils/state_presentation.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6',
              annexes=('wama/common/tests/tests_status_ui.py',),
              depends_on=('app_base_js',)),
    # ── Briques d'INTERFACE communes (⚠ PAS des plugins — voir « rendu résolu » ci-dessus) ──
    # Déclarées le 2026-08-19 : elles vivaient dans `common/` sans être au registre — invisibles
    # de la carte, donc de la jonction avec la grille (le balayage ne regardait pas
    # `common/static/`). Elles sont toutes APPELÉES PAR LEUR NOM par leur hôte : ce sont donc
    # des mécanismes ordinaires, pas des rendus enfichables. `audio_player` est le seul
    # CANDIDAT au statut de rendu — il le deviendra le jour où l'aiguillage par mime de
    # `renderInline` (`media-preview.js`) sera un registre et non une cascade de `if`.
    Mechanism('audio_player', 'Lecteur audio (onde + transport)',
              "Widget autonome : onde canvas (pics serveur ou décodés), play/pause, exclusivité "
              "inter-lecteurs et inter-onglets ; monté par la preview dans le volet ET les cards",
              'wama/common/static/common/js/wama-audio-player.js', '',
              symbol='WamaAudioPlayer'),    # global de base.html : compté par son symbole
    Mechanism('shuttle', 'Shuttle J/K/L',
              "État de vitesse/direction de lecture (paliers éditeur) ; l'app fournit apply(speed) "
              "— la commande est commune ; depuis le 2026-10-15 elle peut s'appliquer à l'AXE "
              "commun (`axis.shuttle`) plutôt qu'à un lecteur — `forAxis(axis)`, le shuttle d'un "
              "axe, celui du transport et de la visionneuse (2026-11-05). Une PIÈCE qui ne prend "
              "aucune touche depuis le 2026-12-08 (`bindKeys` retiré) : J/K/L sont déclarés par la "
              "brique qui la porte (le transport, le lecteur du cam_analyzer)",
              'wama/common/static/common/js/wama-shuttle.js', ''),
    Mechanism('follow_playback', 'Suivre la lecture (verrou)',
              "Une brique garde en vue ce qui est joué — le cadre de la brique ou la PAGE, selon qui "
              "défile — et un verrou (cadenas, Alt+L, gardé par le navigateur du lecteur) l'y oblige "
              "même en édition. Extrait le 2026-11-12 de la liste des segments du transcriber quand "
              "la partition l'a demandé (#1516) : `segment_list` et `score_view` l'emploient. Sa "
              "variante HORIZONTALE et continue (`along`, 2026-12-05) : une vue sur une ligne garde la "
              "tête de lecture au tiers de sa largeur, le contenu glisse (la partition sur une ligne)",
              'wama/common/static/common/js/wama-follow.js', '',
              symbol='WamaFollow'),
    Mechanism('full_text_on_hover', 'Texte complet au survol',
              "Un texte que le CSS coupe — ellipse, limite de lignes, ou une ligne qui dépasse du "
              "volet qui la rogne (l'arbre des fichiers) — montre son texte entier au survol (et à "
              "l'appui long au doigt), l'indication que la page avait écrite gardée dessous ; un "
              "texte qui tient n'est pas touché. Monté par `base.html`, donc sur toute page : aucune "
              "page n'écrit son texte dans `title`, aucun gabarit ne coupe un nom côté serveur. Posé "
              "le 2026-11-13 (le nom d'une card ne s'affichait pas en entier) à la place de cinq "
              "variantes",
              'wama/common/static/common/js/wama-full-text.js', '',
              symbol='WamaFullText'),
    Mechanism('media_axis', 'Axe de temps partagé (transport commun)',
              "L'AXE auquel les vues s'abonnent et que le magnéto pilote — jamais une vue "
              "(`WAMA_DATA_WORLD §5bis`) : lecture, pause, aller, sauts, vitesse signée, shuttle ; "
              "l'axe est la SEULE horloge (2026-11-02, Fabien : le modèle de BIND, fin du « média "
              "maître ») — les médias attachés, autant qu'il en faut, le SUIVENT, recalés par une "
              "vitesse à peine corrigée puis un repositionnement (seuils réglables), muets en "
              "arrière — sauf un média qui DÉCLARE un lecteur à rebours (`attach(el, {reverse})`, "
              "`wama-reverse-audio.js` : le son décodé une fois, retourné, joué à la vitesse du "
              "recul ; 2026-11-18, Fabien : « je veux entendre le son à l'envers en lecture "
              "inversée […] tous les logiciels audiovisuels lisent l'audio à reculon ») : le lecteur "
              "audio commun et les lecteurs du mixage le déclarent ; un média qui joue et attend ses données retient l'axe le temps qu'elles "
              "arrivent (2026-11-08, `SYNC.hold`) ; un geste sur un média est une commande ; le pas va d'un TEMPS dès "
              "qu'une vue a posé ceux de ce qu'on joue (Alt : d'une mesure — 2026-12-06, Fabien), "
              "sinon de la cadence la plus fine déclarée ; sous charge les avis s'espacent, jamais le temps ; vitesse CHOISIE "
              "distincte du cran de shuttle ; une SÉLECTION de plages de son temps, posée par une "
              "vue (les segments choisis), et la lecture EN BOUCLE qui la parcourt, sinon tout "
              "l'axe (2026-11-26, Fabien : « ça servira partout » — bouton sur tout transport, "
              "Maj+L) ; ses TEMPS et le MÉTRONOME qui les fait entendre (2026-12-05, Fabien : « un "
              "métronome accessible partout où il y a de la lecture ») — la grille qu'une vue pose "
              "sous sa clé (`setBeats` : la partition, ses repères de mesure, `WamaScore.beatsOf`), "
              "sinon le tempo réglé au champ ou en tapant le rythme, une grille se lisant aussi "
              "par sa clé (`beats(de, à, clé)`, `grids()` — 2026-12-06) ; le métronome qui les bat "
              "est un mécanisme à part (`metronome`) ; les MESURES de ce qu'on entend (2026-12-05, « calé mesure par "
              "mesure » en lecture) — `measures` : les premiers temps, de rang écrit, d'une grille "
              "posée comme ENTENDUE par sa vue, sur lesquels une autre partition pose les siennes ; "
              "changer de lecture en garde la place musicale ; une mesure en ses temps par UNE règle "
              "(`barBeats`), que suivent les repères d'une partition et les MESURES d'un audio "
              "analysé — une piste que son producteur déclare telle (`Track.bars`, glu "
              "`common/catalog`), posée par la zone temporelle qui la montre (2026-12-06) ; la "
              "CONSIGNE DE TEMPO (2026-12-05, "
              "Fabien : « ajuster la vitesse de lecture à partir d'une consigne de tempo ») — la "
              "vitesse réglée en bpm (`nudgeTempo`, `tempoTarget`) sur le tempo LOCAL du morceau (la "
              "grille entendue, sinon le tempo réglé qu'on a donné), « vitesse fixe » ou « tempo fixe » "
              "— TENU à chaque mesure entendue (`TEMPO_MODES`), au clavier comme J/K/L la vitesse (U / O, Maj, I, Alt+I ; T "
              "tape le tempo par la suite du bouton « Tap ») ; la PISTE DE VITESSE (2026-12-07, "
              "`setSpeedTrack(keys, owner)` : UNE par axe, la vitesse jouée = la choisie × ses images "
              "clés au temps source — le réglage commun `playback_speed` d'une card, posé au montage "
              "de sa face comme la coupe ; le transport dit la vitesse jouée) ; clavier du "
              "magnéto. Né le 2026-10-15 avec la partition du composer ; l'éditeur du transcriber y "
              "est porté le 2026-10-20 (parité geste par geste, `transcriber.editor_parity`), "
              "les vidéos de l'APERÇU le 2026-11-05 (une vitesse choisie sur un média devient une "
              "commande, un média que l'axe n'a pas tu n'est jamais relancé, `keys` rend le magnéto "
              "sans l'inscrire — pour une couche du clavier comme la visionneuse) ; le "
              "cam_analyzer reste à porter (matrice de parité). Le 2026-10-21 : le TRANSPORT commun "
              "montable partout (`wama-transport.js`), les règles des SEGMENTS sans DOM "
              "(`wama-segments.js`) et les PICS FINS d'un média au commun (`waveform.dense_peaks`, "
              "fichier dérivé au dossier caché comme la copie de lecture). Le même jour, "
              "REDÉCOUPAGE décidé par Fabien — quatre niveaux, aucun ne connaît les autres : l'axe "
              "(le temps), le transport (ses COMMANDES seulement), les VUES qui le regardent (la "
              "ligne de temps `wama-timeline.js` : onde fenêtrée et couches, bande de qualité, "
              "minimap, zoom, outil Bornes) et les OUTILS DE DOMAINE (l'écriture à la lecture, "
              "brique `playback_writing`) ; un « aller à » se dit aux abonnés (`seek(t, 'goto')`)",
              'wama/common/static/common/js/wama-axis.js',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b',
              annexes=('wama/common/static/common/js/wama-transport.js',
                       'wama/common/static/common/css/wama-transport.css',
                       'wama/common/static/common/js/wama-reverse-audio.js',
                       'wama/common/static/common/js/wama-timeline.js',
                       'wama/common/utils/waveform.py',
                       'wama/common/services/ui_smoke_editor.py'),
              depends_on=('shuttle',)),
    Mechanism('metronome', 'Métronome (outil, et sa brique)',
              "Fait ENTENDRE les temps d'un axe — un outil à part entière, autonome, utilisable "
              "partout où il y a une ligne de temps (2026-12-06, Fabien : « une brique fonctionnelle "
              "autonome dans le commun […] des pulsations cardiaques […] un rythme de signal dans "
              "le monde data ») : clics programmés sur l'horloge du son (Web Audio) ; la SOURCE de "
              "ses temps (une grille posée sur l'axe, choisie par sa clé, ou le tempo réglé) ; le "
              "SON (clic, bois, bip, battement de cœur, fichier de la médiathèque) ; la DIVISION "
              "dans les deux sens (un temps sur n, ×2/×3/×4) ; le niveau ; son, division et niveau "
              "gardés d'une page à l'autre. UN panneau de réglage (`panel`), ouvert par trois portes : "
              "la flèche à côté du bouton de tout transport (`menu`), le menu de la zone temporelle, "
              "la brique de surface `metronome` (posable sur toute page qui a une ligne de temps — "
              "`UIBrick.fits_axis`). Il ne connaît aucun média : il lit l'axe",
              'wama/common/static/common/js/wama-metronome.js',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.7',
              annexes=('wama/common/static/common/js/surfaces/brick-metronome.js',),
              depends_on=('media_axis',)),
    Mechanism('time_zone', "Zone temporelle d'un média (pistes sous l'aperçu)",
              "La ligne de temps d'un média là où il est MONTRÉ (2026-11-28, `ROUTE §10.7.14` E1, "
              "E2, ㉑ — décisions de Fabien : une brique autonome, SOUS l'aperçu, repliée par "
              "défaut, le transport laissé à l'aperçu, la densité de l'aperçu) : sa ligne COMPLÈTE "
              "(l'axe lui-même : durée, tête de lecture, sélection, fenêtre du zoom — y cliquer "
              "lève la sélection), la ligne de sa piste PRINCIPALE, et ses autres pistes à déplier "
              "d'un geste. Repliée, elle n'est qu'un titre : aucun axe créé, aucune marque lue ; "
              "dépliée, elle monte la ligne de temps commune sans onde (`wama-timeline.js`, "
              "`cfg.tracks` : une ligne par piste, dessinée sur canevas ; la couleur de chaque "
              "marque est celle que sa piste DÉCLARE — `color_by`, `scale`, `steps` ; un clic "
              "choisit un segment et y place la lecture, Ctrl+clic ou la CASE du segment "
              "en ajoute, Maj+clic prend la plage — la sélection est celle de l'AXE, que la boucle "
              "parcourt ; sur une AUTRE piste, Ctrl+clic et Maj+clic s'ajoutent à ce qui est choisi "
              "(2026-12-07 : la boucle enchaîne des segments de plusieurs pistes, et les mesures "
              "choisies par Ctrl+clic sur la partition dessinée — `axis.editSelection`, "
              "`axis.barSpan`) ; Ctrl+molette, pincer et boutons zooment) et lit les lignes de chaque "
              "piste montrée par la route de marques de l'élément (`media_marks`, "
              "`common:unified_marks`), entière ou par la fenêtre montrée quand elle dépasse une "
              "page. Montée par l'afficheur de faces commun sous toute face qui nomme des pistes "
              "(card détaillée, volet, échange de l'assistant) ; le repli se retient par "
              "navigateur. Les GESTES de la card (2026-11-29) : là où l'index dit qu'elle peut en "
              "ranger (`editable`) et où l'aperçu a dit l'adresse d'action à qui peut modifier "
              "(`marks.edit_url`), la vue offre ce que la piste déclare et que la sélection permet "
              "(`WamaTimeline.offered` : masquer, scinder à la tête de lecture, fusionner, nommer, "
              "défaire — le geste du segment choisi, sinon le dernier de la piste —, tout "
              "retirer) ; la zone POSTE (`WamaApp.postSettings`) puis relit la ligne, le serveur "
              "seul calcule la piste. La COUPE (2026-11-29) : la zone pose sur l'axe du média ce "
              "que la card masque de ce fichier (`marks.cut`, `axis.setCut`), le dit sous ses "
              "lignes (`cutSaid` : le temps masqué, reçu ou non par le traitement) et le tient à "
              "jour à chaque ligne relue. Geste nocturne `common.preview_time_zone`. ⏳ la "
              "visionneuse, une surface, retailler / réordonner / extraire à l'écran",
              'wama/common/static/common/js/wama-time-zone.js',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              annexes=('wama/common/static/common/css/wama-timeline.css',),
              depends_on=('media_axis', 'media_marks', 'preview')),
    # Sorties des annexes de l'axe le 2026-10-31 (relais `WAMA_DATA_WORLD §8.4`) : elles n'en
    # dépendent pas, et la brique « Intervenants », qui les charge sans suivre l'axe, comptait parmi
    # ses consommateurs — « synchronisable » se lit aux briques qui chargent `wama-axis.js`.
    Mechanism('segment_rules', 'Règles des segments (portions de temps bornées)',
              "Les règles d'une suite de SEGMENTS (le type `segments`), sans DOM donc testées sous "
              "V8 : scinder et fusionner en gardant les mots horodatés, les silences, une borne "
              "qui n'avale jamais sa voisine, la sévérité d'un segment, le recalage demandé au "
              "serveur. Déplacées de la page de correction du transcriber le 2026-10-21 ; "
              "partagées par la liste des segments, la ligne de temps, l'écriture à la lecture et "
              "les intervenants",
              'wama/common/static/common/js/wama-segments.js',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b',
              annexes=()),
    Mechanism('brick_keys', 'Clavier des briques (une touche, un propriétaire)',
              "Le module unique qui reçoit les frappes et les distribue selon la règle décidée par "
              "Fabien le 2026-10-29 : une touche déjà prise plus près du focus n'est pas "
              "redistribuée ; sous une couche ouverte (modale, panneau), seule une couche INSCRITE "
              "la reçoit (la visionneuse, le menu de card) ; une saisie ne passe que les touches "
              "déclarées (Ctrl+Espace) ; la brique qui a la main d'abord, puis les PRIORITAIRES (le "
              "transport) ; un observateur suit sans prendre. TOUTES les briques y sont inscrites "
              "depuis le même jour (aucune n'écoute plus le clavier de la page elle-même, "
              "`tests_surfaces.PageKeyListenersTest`). Les touches de chaque brique se "
              "DÉCLARENT au registre des briques (`surfaces.UIBrick.shortcuts`), d'où la liste de "
              "l'aide de la page (contrôles de page) et du catalogue. Depuis le 2026-11-12, une "
              "brique lui demande l'ACTION d'une frappe d'après sa table (`WamaKeys.action`, "
              "surchargeable par le nom de l'action : `remap`) au lieu de tester une touche — le "
              "transport, l'outil Bornes, l'écriture à la lecture ; les autres suivent — et il "
              "donne le RELÂCHÉ d'une touche à celui qui a pris son appui (`up`). Depuis le "
              "2026-11-15 les touches se résolvent en trois étages — défaut de la brique, "
              "préréglage DÉCLARÉ d'une page (option d'emplacement `keys`), réglage d'un COMPTE "
              "(`utils/user_keys.py`, réglé sur la page des briques : `wama-key-settings.js`) — "
              "par une seule règle (`resolve_shortcuts` / `WamaKeys.resolve`), et un conflit entre "
              "deux briques d'une page se détecte (`surfaces.key_conflicts`). Depuis le 2026-12-08 "
              "(décision de Fabien : la cascade de proche en proche, « l'aperçu hérite de ce qu'il "
              "contient ») : de deux briques imbriquées qui ont la main, l'intérieure d'abord ; une "
              "brique qui en CONTIENT d'autres (`UIBrick.contains`, l'aperçu et la visionneuse "
              "contiennent le transport) en hérite les touches à la portée de la main "
              "(`surfaces.keys_of`), le réglage d'un compte allant à la brique fondamentale ; une "
              "touche que deux niveaux déclarent est une PRIORITÉ voulue, dite dans l'aide "
              "(`key_priorities`, « sinon … ») ; la racine qui a la main porte un repère visible "
              "(`data-wama-keys-hand`) ; tout propriétaire inscrit est déclaré "
              "(`EveryKeyOwnerIsDeclaredTest`, liste des écarts qui ne peut que baisser)",
              'wama/common/static/common/js/wama-keys.js',
              'docs/construction/ui/WAMA_VOLETS.md §3-ter',
              symbol='WamaKeys',            # global de base.html : compté par son symbole
              annexes=('wama/common/surfaces.py',
                       'wama/common/utils/user_keys.py',
                       'wama/common/static/common/js/wama-key-settings.js',
                       'wama/common/tests/tests_surfaces.py',
                       'wama/common/services/ui_smoke_layout.py')),
    Mechanism('overlay_layers', "Couches d'une surcouche (ce qu'un lecteur montre par-dessus un média)",
              "2026-12-19 (demande de Fabien : « universel, uniforme, schéma-driven et commun à "
              "tout WAMA, y compris le monde Data et le Lab ») — la recette du 2026-12-05 "
              "(`WAMA_VOLETS §3-ter`, « profil de surcouches ») construite : une COUCHE se déclare "
              "une fois (`OverlayLayer` : clé, libellé, icône, famille Détection / Mesures / Vue, "
              "champs qui la portent `needs`, défaut) — les communes (boîtes, contours, libellés, "
              "confiance, n° de piste, zone), puis celles d'une app depuis son module de briques "
              "(`register_layers` : le cam_analyzer y ajoute n° global, garé, voie de la navette, "
              "distance, vitesse relative, TTC) ; une brique qui dessine déclare celles qu'elle "
              "sait dessiner (`UIBrick.layers`, comme ses touches) ; le choix est celui du COMPTE "
              "(`{couche: bool}`, ce qui diffère du défaut), servi avec les contrôles de page "
              "(`page_controls_config`, clé `overlay`), réglé par la barre commune "
              "(`WamaOverlayLayers.bar` : une couche un bouton, « tout » / « rien », seulement "
              "celles que le document porte), par la route `common:overlay_layers` et par "
              "l'assistant (`set_overlay_layers`) ; tout dessin abonné se redessine. Remplace les "
              "trois bascules par navigateur de `WamaPreviewOverlay` (2026-11-28), dont le choix "
              "gardé est repris une fois au compte. Lu par l'aperçu, la page d'édition des "
              "détections (zone) et le lecteur des caméras (vidéos et bulle de la vue de dessus). "
              "Depuis le 2026-12-26 (Fabien : « les familles d'objets ont du sens pour tout ce qui "
              "touche à la computer vision ») : une FAMILLE d'objets (`model_coverage.OBJECT_FAMILIES` "
              "— véhicules, deux-roues, personnes, animaux, visages, plaques, marquages au sol —, d'où le tracking 360° "
              "tire aussi les siennes) peut montrer une couche autrement que tous les objets, au "
              "compte (`overlay_families`, seulement les écarts) ; le panneau commun « Affichage » "
              "(`WamaOverlayLayers.panel`) range les couches par famille en accordéon — une colonne "
              "par famille que le document porte, cases maîtresses DÉRIVÉES (ligne, colonne, "
              "section), un filtre de confiance que la page fournit — et les envois au compte partent "
              "un par un (deux envois simultanés s'écrasaient). Le lecteur des caméras le monte à la "
              "place de sa barre et de son curseur ; ailleurs (aperçu des cards, anonymizer) un bouton "
              "de la barre l'ouvre, quand le document porte une famille. "
              "⏳ le préréglage d'une page, le profil nommé (`WAMA_COLLABORATION §4.8`), le "
              "face_analyzer (à son portage), les courbes et la vue de monitoring",
              'wama/common/utils/overlay_layers.py',
              'docs/construction/ui/WAMA_VOLETS.md §3-ter',
              annexes=('wama/common/static/common/js/wama-overlay-layers.js',
                       'wama_lab/cam_analyzer/surfaces.py')),
    Mechanism('page_controls', 'Contrôles de page (disposition, aide)',
              "Ce qui vaut pour TOUTE la page vit dans l'en-tête, jamais dans une brique qu'une "
              "disposition peut déplacer (décision de Fabien, 2026-10-29) : le CADENAS, montré "
              "quand la page offre une disposition (le volet des pages d'apps, une surface), dont "
              "le bandeau prend la place du logo — « Disposition par défaut », « Figer » — et "
              "affiche les gestes sans prendre le pointeur ; l'AIDE de la page (touche « ? »), qui "
              "liste les raccourcis des briques de CETTE page, lus au registre des briques "
              "(`volet.page_controls_config` : chacune avec ce qui dit qu'elle est sur la page), la "
              "disposition et les gestes. Une page y DÉCLARE ce qu'elle apporte (`offerLayout`, "
              "`addShortcuts`, `addHelp`) ; le module ne nomme aucune page",
              'wama/common/static/common/js/wama-page-controls.js',
              'docs/construction/ui/WAMA_VOLETS.md §3-ter',
              symbol='WamaPageControls',    # global de base.html : compté par son symbole
              annexes=('wama/common/utils/volet.py',
                       'wama/common/static/common/css/wama-page-controls.css',
                       'wama/common/tests/tests_volet.py'),
              depends_on=('brick_keys',)),
    Mechanism('playhead_follow', 'Suivre la tête de lecture (traitement au fil de la lecture)',
              "Le navigateur pose un curseur, une tâche longue le suit tranche par tranche, modèle "
              "gardé chargé, et s'arrête d'elle-même (arrêt demandé, 90 s d'inactivité, traitement "
              "prioritaire à laisser passer). Verrou de lancement, verrou vivant, refroidissement : "
              "chacun a son cas vécu. L'app fournit le chargement, la tranche et la question « dois-je "
              "céder ? » — jamais la mécanique. Extrait du mode Live du cam_analyzer quand le "
              "transcriber en est devenu le 2ᵉ utilisateur ; première forme du curseur de session. "
              "3ᵉ boucle (2026-11-16) : le SUIVI d'un objet désigné sur la page de correction des "
              "détections (`anonymizer.tasks.live_track_task`, enchaînement des tranches par "
              "`services/object_tracking`, moteur `SAM3Processor.track_object`) ; les RÉSULTATS "
              "d'une boucle — déposés en cache, lus depuis un index, jamais écrits sur l'élément — "
              "sont au commun (`append_result`, `results_since`), le transcriber les lit de là",
              'wama/common/services/playhead_follow.py',
              'docs/construction/mondes/WAMA_DATA_WORLD.md §5',
              annexes=('wama/common/tests/tests_playhead_follow.py',
                       'wama_lab/cam_analyzer/tests/tests_live_follow.py',
                       'wama/common/services/object_tracking.py')),
    Mechanism('media_picker', 'Sélecteur de médiathèque',
              "Modale commune de choix d'un asset de la médiathèque (filtrée par type), rendue "
              "à l'appelant sous forme de File + méta (`onSelect`), ou de l'asset SEUL, sans "
              "téléchargement, pour qui le DÉSIGNE (`onPick`, 2026-09-28 — la tuile de card)",
              'wama/common/static/common/js/media-picker.js', '',
              symbol='MediaPicker'),        # global de base.html : compté par son symbole
    Mechanism('fm_notify', 'Signalement au gestionnaire de fichiers',
              "Noms d'événements centralisés (media:uploaded/processed/deleted) — l'arborescence "
              "du filemanager se rafraîchit sans que chaque app invente son event. Et "
              "`WamaFM.upload` (2026-10-18) : le DÉPÔT dans l'espace de l'utilisateur, geste "
              "partagé avec Discord et l'API (`enregistrer_fichier_utilisateur`) — le glisser-"
              "déposer sur le chat de l'assistant et la zone « Mes Fichiers » de l'accueil",
              'wama/common/static/common/js/wama-fm-notify.js', '',
              symbol='WamaFM'),             # global de base.html : compté par son symbole
    Mechanism('card_layout', "Agencement des cards d'une file",
              "La card, brique COMPOSÉE de sept parts (Entrée, Réglages, Sortie, État, Actions, Étapes, "
              "Aperçu — `CARD_PARTS`), arrangée par les gestes d'une page : une disposition gardée sous la clé "
              "de page `card` (`volet.layout_home`), donc partagée, proposée, validée et jouée par l'assistant "
              "comme les autres. Vaut pour TOUTES les cards d'une file : le serveur la rend en UNE feuille "
              "(`card_css`), jamais card par card. Une densité en est un préréglage (`DENSITY_HIDES`) ; celle "
              "que le compte choisit passe devant sans rien perdre (`save_density`). Les gestes : "
              "`wama-card-layout.js`, sur les fonctions de composition de `wama-layout.js`",
              'wama/common/utils/card_layout.py', 'docs/construction/ui/WAMA_VOLETS.md §3-ter',
              annexes=('wama/common/static/common/js/wama-card-layout.js',
                       'wama/accounts/tests/tests_card_designs.py')),
    Mechanism('card_system', 'Card v3',
              "Dimensionnement déclaratif des pistes de card — dépend de l'app, des actions, "
              "des libellés (l'autre moitié vécue de la v3 — densités, pile — vit au front "
              "de file : queue_front, qui appelle WamaCardV3.measure) ; et la RÈGLE des densités : la card "
              "touchée se montre entière, celle qu'on garde d'un bouton (`_card_unfold.html`), et « Adaptatif » "
              "selon la place de la file et l'étage (§11.6ter)",
              'wama/common/static/common/js/wama-card-v3.js', 'docs/construction/ui/CARD_DESIGN.md §11',
              annexes=('wama/common/templates/common/_card_state.html',
                       'wama/common/templates/common/_card_unfold.html'),
              symbol='WamaCardV3'),         # global de base.html : compté par son symbole
    # Ajouté le 2026-10-03 (ROUTE §11 #25) : le socle existait depuis le 2026-08-22, rattaché
    # en simple annexe d'`import_front` — donc ni compté ni vérifié pour lui-même, à 0/10 dans
    # le parc réel pendant six semaines.
    Mechanism('app_scripts', "Socle JS d'application",
              "La couche JS commune d'une page d'app — `_app_scripts.html` : formulaires du "
              "schéma (wama-params), ETA, lots, card d'entrée, voie d'import, barre de file ; "
              "options déclarées (appariement entrée ↔ modèle, capacités, modes, chips de "
              "prompt). Ce que `base.html` charge déjà n'y est PAS (une double exécution = deux "
              "écouteurs : le player audio muet du 18/08). Adopté par les 10 apps le 2026-10-03 "
              "(chaque gabarit recopiait ses balises ; l'anonymizer avait oublié la barre de "
              "file, sept scripts globaux étaient rechargés). Critère `app_scripts_common` ; "
              "garde `tests_item_lifecycle_contract` (socle présent, aucun script chargé deux "
              "fois sauf les idempotents déclarés)",
              'wama/common/templates/common/_app_scripts.html', 'docs/construction/architecture/WAMA_APP_CONVENTIONS.md'),
    Mechanism('new_item_card', 'Card « Nouvel élément »',
              "Card d'entrée dépliable commune — les 6 modalités du partial : dépôt, URL, "
              "médiathèque, lot, dossier, live + slot de référence typé (extra_zone) — "
              "auto-init. v4 : un onglet par PORT, ses tuiles dans un ordre CONSTANT sur tous les "
              "ports — Importer · Médiathèque · URL, du plus proche au plus distant (Fabien, "
              "2026-10-01, `CARD_DESIGN §11.11 B`). L'URL du port principal se DÉRIVE de "
              "`WAMA_INGEST` du modèle du domaine (`source_ingest.port_url_source`, 2026-11-23) ; "
              "la card qui crée câble son bouton (`wama-input-slots.js`, un lot d'une ligne)",
              'wama/common/static/common/js/wama-new-item-card.js', 'docs/construction/ui/MODES_QUEUE_UX.md',
              annexes=('wama/common/templates/common/_new_item_card.html',
                       'wama/common/templates/common/_new_item_card_v4.html')),
    # La page « DIRECT » (2026-11-28) : le premier onglet de toute app, où la card d'entrée est
    # PRÊTÉE par la file — la même brique, déplacée, jamais recopiée.
    Mechanism('direct_page', 'Page « Direct » (onglet d’arrivée)',
              "Premier onglet de toute page d'app (`app_modern_base.html`) : les briques DÉCLARÉES "
              "qu'il reçoit (`volet.DIRECT_BRICKS` — la card d'entrée, la MÊME brique que dans la "
              "file) le suivent (montré : posées dans Direct ; la file "
              "montrée : rendue à sa place), la card du domaine montré seule ; l'onglet de la "
              "session est retenu (un ajout recharge sur Direct) ; une page disposée garde sa card "
              "dans la grille. L'onglet d'ARRIVÉE : l'adresse (`?tab=`), sinon le réglage du "
              "compte, sinon la file d'attente tant que Direct n'est pas prête (2026-12-13, "
              "`navigation.LANDING_TAB_DEFAULT`). L'élément ajouté est sélectionné "
              "(`WamaQueue.focusCard` / `markFocus`, `WamaApp.addToQueue`). La card d'une app à "
              "résultat EN DIRECT (`instant_preview`, `has_live_input`) s'y DÉPLIE en deux volets, "
              "l'entrée et le résultat côte à côte (`is-unfolded`, 2026-12-01, « à la DeepL »)",
              'wama/common/static/common/js/wama-direct.js', 'docs/construction/ui/CARD_DESIGN.md',
              annexes=('wama/common/templates/common/app_modern_base.html',)),
    # Le geste d'AJOUT du mode attache : la card porte une consigne, le fichier est JOINT, un
    # bouton crée l'élément. Quatre apps l'écrivaient chacune, le générateur en émettait une 5ᵉ.
    Mechanism('add_to_queue', "Ajout à la file (mode attache)",
              "Bouton « Ajouter à la file » de la card d'entrée : consigne + réglages du volet + "
              "fichier joint ou désigné par port (`appendInput`), URL postée seulement si l'élément "
              "la garde (sinon refusée, motif dit), rien n'est lancé (règle des deux temps). Côté "
              "serveur : `received_inputs`. Forme d'entrée DÉDUITE de l'obligation des ports "
              "(`app_registry.entry_form`, 2026-10-19 — dépôt / attache / mixte), lue par la card v4, "
              "le générateur (`views_gen.card_entry`) et `WamaImport({attach: 'card'})`. Adoptée le jour même "
              "par imager, avatarizer, composer et synthesizer (leur formulaire maison retiré). "
              "`ports: 'card'` (05/10) : les ports relus sur la card v4 à chaque envoi, chacun "
              "posté sous son nom — le relevé que le composer et le générateur écrivaient chacun ; "
              "lus par la brique de la card (`WamaInputSlots.filePorts`, 2026-10-20), la seule "
              "lecture des onglets hors d'elle. GESTE EXPLICITE (Fabien, 2026-11-25) : un dépôt "
              "REMPLIT la card v4 de toute app, seuls « Ajouter à la file » et « Lancer » (crée "
              "puis ▶, `startCreated`, route `start` de la card) créent ; rendus par la card, actifs "
              "quand l'obligation est remplie (`entry_form.needs`, `WamaInputSlots.checkReady` ; "
              "2026-12-25 : jamais sur une card vide, et une matière dispense de la consigne ; la "
              "raison propre à une page passe par `hold`) ; "
              "câblés par la page (`data-entry-add=\"page\"`) ou par la voie d'import avec ses "
              "réglages d'envoi (`WamaImport`, `data-entry-add=\"import\"`) — progression d'envoi, "
              "identifiants tolérants et envoi groupé (`together`) partagés. Le port « En direct » "
              "(2026-11-29) : la capture arrêtée REMPLIT la card (`WamaInputSlots.holdLive`), une "
              "source à la place du fichier de travail (même groupe de `needs`), postée à SA route "
              "par l'ajout — le Speak ne crée plus rien à l'arrêt",
              'wama/common/static/common/js/wama-app-base.js', 'docs/construction/ui/CARD_DESIGN.md',
              annexes=('wama/common/manifests/codegen/templates_gen.py',
                       'wama/common/manifests/codegen/views_gen.py'),
              symbol='addToQueue'),
    # Décidé le 2026-12-08, construit le 2026-12-28 (Fabien : « universaliser ça à toutes les apps »).
    Mechanism('gathered_files', "Une seule card / une card par fichier",
              "Plusieurs fichiers déposés sur un port de travail : un LOT (une card chacun, le défaut) "
              "ou UNE card, au choix de l'utilisateur — l'interrupteur « Une seule card » de la zone, "
              "montré seulement quand CES fichiers vont ensemble (`gathering`, lu du port déclaré : "
              "aucune app n'est nommée). Deux façons : l'app les GARDE tous, à leur rang "
              "(`keeps_files` du domaine), ou ils sont RÉUNIS en un fichier dans l'ordre reçu — pages "
              "en PDF, textes à la suite, sons (recopiés, ou ré-encodés quand ils diffèrent), vidéos "
              "du même format recopiées ; des vidéos différentes sont refusées en renvoyant au "
              "Converter, jamais ré-encodées en silence. Lu à la réception (`media_paths.received_port`, "
              "`received_work`, `received_content`), donc par les vues, les jumelles et l'assistant "
              "(`one_card` des outils d'ajout). `one_card` du domaine en est le défaut",
              'wama/common/utils/gathered_files.py', 'docs/construction/ia/WAMA_QUALITE.md',
              annexes=('wama/common/templates/common/_one_card_switch.html',),
              depends_on=('new_item_card', 'pdf_pages')),
    # Ajouté le 2026-10-16 (le Translator « à la DeepL », décision de Fabien).
    Mechanism('instant_result', 'Résultat instantané de la saisie',
              "Dans la zone du résultat en direct de la card d'entrée (`[data-wama-live-result]`, "
              "seconde colonne dans « Direct » depuis le 2026-12-01, partagée avec le texte du micro "
              "— `WamaInputSlots.wakeResult`), ce que l'app rendrait — PENDANT la frappe, sans "
              "rien mettre en file. Capacité d'app DÉCLARÉE (`instant_preview`, lue par "
              "`instant_result_url`) ; une source, la route `instant` du manifeste, d'où dérivent "
              "la vue générée (la glu `tasks.instant_result` sur un élément NON enregistré, "
              "réglages par la cascade de l'ajout), sa route et le trou de glu. Délai de saisie, "
              "seule la dernière réponse s'affiche (`CARD_DESIGN §11.11 D bis`). Un résultat SONORE "
              "(nature de sortie déclarée, `ports.entry.result`, 2026-12-01) se demande au geste "
              "« Écouter » et se joue EN FLUX (mode `listen`) — le Synthesizer, qui y a perdu son "
              "aperçu de voix (R266)",
              'wama/common/static/common/js/wama-instant.js', 'docs/construction/ui/CARD_DESIGN.md',
              annexes=('wama/common/tests/tests_instant_result.py',),
              depends_on=('new_item_card',)),
    # La card d'entrée porte les MODALITÉS ; celle-ci porte le GESTE d'envoi. Elles se
    # complètent : `new_item_card` déplie/replie, `batch_import` traite les fichiers de LOT,
    # `WamaApp.initUrlImport` le champ URL — et personne ne prenait le fichier ORDINAIRE.
    # Chaque app réécrivait sa boucle `handleFiles` (converter.js, reader.js…), donc une app
    # GÉNÉRÉE n'en avait aucune et ne pouvait créer aucune card, sans erreur console.
    Mechanism('import_front', "Voie d'import (front)",
              "Envoi d'un fichier vers l'endpoint upload de l'app (dépôt, clic), délégation du "
              "LOT à batch_import, consolidation et rafraîchissement — agnostique du monde (ni "
              "MIME ni extension). ⭐ Depuis le 2026-09-28 elle DÉSIGNE aussi "
              "(`handleDesignations` : médiathèque, arbre — `<champ>__designated`, pointé par le "
              "serveur) et se retrouve par l'id de sa zone ou de son input (`forElement`). La case "
              "« un seul document » que le Reader y déclarait (`joinPages`, 2026-11-10) est devenue "
              "l'interrupteur de TOUTE card (`gathered_files`, 2026-12-28)",
              'wama/common/static/common/js/wama-import.js', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              annexes=('wama/common/templates/common/_app_scripts.html',),
              # ⚠ SYMBOLE, pas nom de fichier (2026-09-06) : une brique chargée GLOBALEMENT
              # n'est jamais citée par son fichier dans les apps, seulement par son global —
              # sans `symbole`, `folder_import` comptait 2 consommateurs pour 9 apps qui
              # appellent `WamaFolderImport.collect`. C'est la « maille trop grossière » de
              # `WAMA_VERIFICATION §5`, avec sa cause. Vaut pour toute brique de `base.html`.
              symbol='WamaImport'),
    Mechanism('cycle_button', 'Bouton de cycle',
              "Bouton commun ▶/⏹/↻ toujours vert — l'icône porte l'action, l'état vit sur la card",
              'wama/common/static/common/js/wama-cycle-button.js', '',
              annexes=('wama/common/templates/common/_cycle_button.html',),
              symbol='WamaCycleButton'),    # global de base.html : compté par son symbole
    Mechanism('progress_ui', 'Progression & ETA (front)',
              "Moteur ETA par débit observé + barres aux 3 niveaux : card, batch, globale — la "
              "globale lit son adresse de la déclaration (`queue_context`) et démarre seule, une "
              "par domaine (2026-11-01). Le bloc d'une card RENDU EN JS (`WamaApp.progressBlockHtml`"
              " / `paintProgress`, 2026-11-06) : la ligne d'un job dans l'échange de l'assistant et "
              "la card d'un modèle en cours d'installation",
              'wama/common/static/common/js/wama-eta.js', 'docs/construction/suivi/journal/2026-07.md §10',
              annexes=('wama/common/static/common/js/wama-global-progress.js',
                       'wama/common/templates/common/_global_progress.html',
                       'wama/common/templates/common/_card_progress.html',
                       'wama/common/templates/common/_processing_time.html')),
    Mechanism('folder_import', 'Import de dossier récursif',
              "Traversée récursive d'un drop/webkitdirectory — brique F2 montée globale (base.html)",
              'wama/common/static/common/js/wama-folder-import.js', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              symbol='WamaFolderImport'),   # global de base.html : compté par son symbole
    Mechanism('themes', "Thèmes et tokens de couleur",
              "Les thèmes DÉCLARÉS (`THEMES` : clé, libellé, mode natif de Bootstrap), passés à "
              "toute page par le contexte et posés par base.html sur `<html>` (`data-wama-theme`, "
              "`data-bs-theme`) ; leurs VALEURS dans `wama-theme.css`, un bloc par thème, chargé "
              "avant toute feuille. Un composant lit un token (`var(--wama-text-label)`), il "
              "n'écrit plus de couleur : la card commune est le 1ᵉʳ adopteur (2026-10-17). "
              "`common.contrast` joue chaque thème déclaré ; `tests_theme` exige que chaque thème "
              "définisse chaque token et tient le BUDGET des couleurs écrites en dur, qui ne peut "
              "que descendre. Le CLAIR (2026-10-18) est le miroir de luminance du sombre "
              "(`theme_mirror.mirror`, contrastes conservés), sauf les fixes et surfaces que "
              "`themes.py` déclare ; une région fixe son thème par `data-wama-theme` (îlot). "
              "Un thème DÉRIVÉ (`Theme.base`, 2026-10-19 : Université Gustave Eiffel, La Suite "
              "numérique) reçoit toutes les valeurs de sa base par la liste de sélecteurs de son "
              "bloc et ne redéfinit que son identité, chaque couleur venant de sa charte "
              "(`CHARTERS`) ; La Suite se décline aussi en sombre, dérivé du sombre. Un thème "
              "peut porter le logo de sa charte (`Theme.logo`, UGE) : la barre du haut les pose "
              "tous, la feuille ne montre que celui du thème actif ; une police sous licence "
              "commerciale est NOMMÉE, jamais servie (`LICENSED_FONTS`, TT Norms) ; une police "
              "libre est SERVIE, vendorisée par `update_vendors.sh` et déclarée par sa charte "
              "(`CHARTERS[…]['font']`, Roboto Flex pour La Suite, 2026-10-20). "
              "Le compte CHOISIT au Profil (2026-10-19) un thème déclaré — le SOMBRE par défaut — "
              "ou « Automatique », qui suit le mode du système (`wama-theme.js`, résolu avant le "
              "premier rendu) ; `theme_choice`, réglage durable `user_settings`. Un thème "
              "PERSONNALISÉ (2026-10-20, `Theme.generated` : clair ou sombre) naît d'une couleur "
              "d'accent cliquée au Profil (`PALETTES`, ou le sélecteur) : `theme_generator` en "
              "GÉNÈRE le bloc d'identité, chaque texte ajusté à 4,5:1 sur les fonds de sa base, "
              "posé par base.html dans `#wama-theme-generated`. Un thème de CHARTE (même jour) "
              "naît d'un PDF lu au Profil (`theme_charter` : les règles relèvent les couleurs "
              "écrites, le LLM local choisit parmi elles la principale, le nom, la police ; un "
              "humain valide) ; ses graines vivent sur une ligne `UserTheme` qui a une "
              "provenance — privée, partagée par la modale commune, système une fois promue "
              "par un admin ; ses gestes sont ceux de toute famille à auteur "
              "(`services/user_themes`, registre `themes`), sur la page « Thèmes » de Mon "
              "atelier (`common:themes_catalog`, 2026-12-07) comme au Profil",
              'wama/common/themes.py', 'docs/construction/suivi/ROADMAP.md §28',
              annexes=('wama/common/static/common/css/wama-theme.css',
                       'wama/common/services/user_themes.py',
                       'wama/common/templates/common/themes.html',
                       'wama/common/static/common/js/wama-theme.js',
                       'wama/common/theme_mirror.py',
                       'wama/common/theme_generator.py',
                       'wama/common/theme_charter.py',
                       'wama/common/tests/tests_theme.py')),

    Mechanism('filter_bar', 'Barre de filtrage',
              "Recherche + facettes EN DIRECT ; options dérivées du DOM (client) ou déclarées "
              "(server). Depuis le 2026-09-08 la recherche est un OUTIL du registre de barre "
              "(`toolbar_registry`), donc la même dans les registres et dans les 12 files. "
              "Masquage PAR CLASSE (`.wama-f-hors-filtre`) et non par `style.display` : une "
              "cible à `display` inline (l'entrée unitaire de file est en `display:contents`) "
              "ne survivait pas à la restauration. `data-cible-dans` BORNE la recherche — sans "
              "quoi deux files sur une même page se filtreraient l'une l'autre. `data-cible-vivante` "
              "(2026-09-28, calendrier) : une liste RE-RENDUE par un composant est relue à chaque "
              "application, et le composant appelle `WamaFilterBar.refresh(barre)` après rendu. "
              "Mode `remote` (2026-10-01, médiathèque) : la page charge sa liste elle-même, la "
              "barre émet `wama:filter-change` ({q, facets, sort}) ; outil de tri `sort_by` déclaré "
              "par la page. Facette à BOUTONS CUMULABLES (`toggles` sur la facette, 2026-12-16, "
              "résultats du cam_analyzer) : on active une valeur puis une autre, la liste les "
              "agrège, chaque bouton compte les éléments de sa valeur ; sur une cible vivante, une "
              "facette sans options déclarées se RE-DÉRIVE à chaque `refresh`. La règle de réponse et la "
              "traduction du mot tapé sont celles du mécanisme `search_engine` (2026-12-29)",
              'wama/common/static/common/js/wama-filter-bar.js', 'docs/construction/ui/CARD_DESIGN.md',
              annexes=('wama/common/templates/common/_filter_bar.html',),
              symbol='WamaFilterBar'),      # global de base.html : compté par son symbole
    Mechanism('panel_toggle', "Repli des volets latéraux par leur frontière",
              "Un clic sur la FRONTIÈRE d'un volet (explorateur, panneau) le replie ou le rouvre, "
              "sur toute page : au repos rien de plus que le liseré, au survol une ligne et une "
              "pastille à chevron qui suit le pointeur ; volet replié, sa BANDE de 28 px qui le nomme "
              "(2026-12-24), une trace fine sur écran étroit. État par NAVIGATEUR (localStorage), appliqué avant le premier rendu. La "
              "place des volets a une SOURCE UNIQUE : les marges `--wama-left-gutter` / "
              "`--wama-right-gutter` (la bande replié, 0 sur écran étroit ou sans volet) que lisent le "
              "corps, l'en-tête et les barres fixes des pages ; une règle qui se calerait sur la "
              "largeur brute d'un volet est refusée par `tests_panel_toggle`. Au doigt (tablette), "
              "la pastille reste visible. Après chaque bascule : `resize` + `wama:panels`. DEUX "
              "CONTEXTES DE LARGEUR (2026-10-12) : sous le point de rupture `lg` de Bootstrap "
              "(tablette en portrait, fenêtre étroite), volets repliés d'office, un seul ouvert à "
              "la fois, mémoire à part — le choix fait en grand n'est jamais écrasé "
              "(`WamaPanelsContext`, posé par base.html avant le premier rendu). La barre du haut "
              "et le pied sont des grilles `1fr auto 1fr` : rien ne s'y chevauche, les libellés "
              "s'effacent derrière leur icône quand la barre manque de place (requête de "
              "conteneur) ; mesuré chaque nuit par `common.layout.tablet`. LA LARGEUR (2026-12-23) : "
              "disposition déverrouillée, la frontière se TIRE (ou ← →), la largeur est gardée avec la "
              "disposition de la page (`follow`, `surfaces.SIDE_PANELS`) et posée avant le premier "
              "rendu (`_side_panels.html`). LA PLACE (`place`, 2026-12-25) : un volet se range comme une "
              "brique épinglée — à tout bord, contre l'autre volet (`inner`), en onglet de l'autre, dans une "
              "autre fenêtre (`sendAway`). L'OPACITÉ d'une brique (2026-12-31) : son agencement, sinon "
              "`UIBrick.opacity`, sinon le compte. Ses SECTIONS (`UIBrick.sections`, `data-wama-section`) se "
              "rangent, leur ordre gardé avec la page (`WamaLayout.sections`)",
              'wama/common/static/common/js/wama-panel-toggle.js', 'docs/construction/ui/WAMA_VOLETS.md',
              annexes=('wama/common/static/common/css/wama-panel-toggle.css',
                       # l'allure d'une brique cadenas fermé, montée ou non, et son réglage de compte
                       'wama/common/static/common/css/wama-brick-rest.css',
                       'wama/common/templates/common/_brick_opacity.html',
                       # ce que le titre d'une brique offre : son « + », sa page (`UIBrick.adds`, `.page`)
                       'wama/common/templatetags/wama_bricks.py',
                       'wama/common/templates/common/_brick_title_actions.html',
                       # la marque d'une pièce, sur une page du menu qui dit la contenir ; les parties d'un catalogue
                       'wama/common/templates/common/_brick_mark.html',
                       'wama/common/templates/common/_catalog_header.html',
                       'wama/common/templates/common/_catalog_intro.html',
                       'wama/common/templates/common/_catalog_stats.html',
                       'wama/common/templates/common/_catalog_addition.html',
                       'wama/common/templates/common/_catalog_grid.html',
                       'wama/common/services/ui_smoke_layout.py'),
              symbol='WamaPanels'),         # global de base.html : compté par son symbole
    Mechanism('additions', "Ce qui s'ajoute (les « + »)",
              "Un ajout se déclare UNE fois (`ADDITIONS` : nom, icône, page, groupe, condition). Un registre, une brique "
              "ou une page du compte n'en écrit que la clé (`adds`) ; le « + » de leur titre, le menu « + » de l'en-tête et "
              "`open_page` de l'assistant le lisent. Un seul geste l'ouvre (`WamaAdditions` : `on` pour un script, "
              "`data-addition-form` pour un formulaire), sur place ou par `#add=<clé>` sur sa page",
              'wama/common/additions.py', 'docs/construction/ui/WAMA_VOLETS.md',
              annexes=('wama/common/static/common/js/wama-additions.js', 'wama/common/templates/common/_title_adds.html'),
              symbol='WamaAdditions'),
    Mechanism('touch', "WAMA au doigt (écrans tactiles)",
              "Une règle commune, montée par base.html EN DERNIER, pour tout écran dont le "
              "pointeur principal est un doigt — critère UNIQUE `(pointer: coarse)` : commandes à "
              "44 px au moins (boutons, onglets, menus, titres repliables, `[role=button]`), cases, "
              "interrupteurs et curseurs à 24 px au moins — des PLANCHERS, jamais des tailles. Et "
              "la convention « révélé au survol » : `.wama-reveal-host` sur l'hôte, `.wama-reveal` "
              "sur l'action — montrée au survol, au clavier, et TOUJOURS au doigt ; son inverse "
              "`.wama-reveal-hide` pour ce qui lui cède la place. Une règle "
              "`:hover` locale qui révélerait un élément est refusée par `tests_touch`. Les "
              "briques affinent chez elles, sur le même critère (process des cards v3, lecteur "
              "audio, saisie de l'assistant, ports du studio, variante « large » de l'explorateur)",
              'wama/common/static/common/css/wama-touch.css',
              'docs/construction/architecture/WAMA_APP_CONVENTIONS.md',
              annexes=('wama/common/tests/tests_touch.py',),
              symbol='wama-reveal'),        # classe CSS : comptée par les gabarits/JS qui la posent
    Mechanism('gestures', "Gestes au pointeur (glisser, défiler, pincer, appui long)",
              "Montée par base.html, pour toute page des trois mondes (ROADMAP §27, étape 3, "
              "2026-10-16). Trois choses : (1) `WamaGestures.track(el, {start, move, end, pinch})` "
              "suit un pointeur sur une surface qui dessine elle-même — seuil entre clic et glisser, "
              "boutons de souris filtrés, PINCEMENT à deux doigts ; Pointer Events, donc souris, "
              "stylet et doigt par le même code (canvas du studio, onde de l'éditeur du "
              "transcriber) ; (2) le glisser HTML5 AU DOIGT, sur tout `[draggable=\"true\"]` : appui "
              "long puis le doigt bouge → `dragstart`/`dragover`/`drop`/`dragend` avec un "
              "`dataTransfer` réel, vignette qui suit, liste qui défile au bord — la file, la "
              "palette du studio et l'ordre des segments marchent au doigt sans une ligne chez eux, "
              "et la souris garde son glisser natif ; (3) l'APPUI LONG : l'infobulle (`title`) d'une "
              "commande sans la déclencher, sinon un `contextmenu` (menu de card, arbre — l'iPad "
              "n'en émet pas) ; sur ce qu'on glisse, il soulève : bouger glisse, relâcher ouvre le "
              "menu. Une page n'écrit ni `touchstart` pour un geste porté ici, ni "
              "mousedown/mousemove pour suivre un glisser ; mesuré chaque nuit sur de vrais "
              "événements tactiles par `common.gestures.touch`, et les mêmes pages à la souris "
              "par `common.gestures.mouse` (la garde du PC)",
              'wama/common/static/common/js/wama-gestures.js',
              'docs/construction/architecture/WAMA_APP_CONVENTIONS.md',
              annexes=('wama/common/tests/tests_gestures.py',
                       'wama/common/services/ui_smoke_layout.py'),
              symbol='WamaGestures'),       # global de base.html : compté par son symbole
    # Ajouté le 2026-10-26 (décision de Fabien : « la brique commune, méticuleusement, sans rien
    # casser, sans rien perdre ») : quatre sites ouvraient caméra ou micro chacun à sa façon.
    Mechanism('media_capture', "Capture caméra / micro / écran du navigateur",
              "Montée par base.html avant ses consommateurs : TOUTE ouverture de la caméra, du "
              "micro ou de l'écran passe par `WamaCapture` — contexte sécurisé vérifié avant de rien demander, "
              "refus EXPLIQUÉ par périphérique (autorisation, absence, occupé), périphérique choisi "
              "et repli sur celui par défaut, liste des périphériques AVEC leurs noms (la demande "
              "d'autorisation qu'elle exige est refermée aussitôt), réglages accordés et zoom "
              "matériel, enregistrement, PLUSIEURS sources à la fois (`session`, 2026-12-28 : un "
              "fichier par source, tous commençant au même instant), permission lue sans rien demander, pistes rendues à "
              "l'arrêt et au `pagehide`. Consommée par l'écoute de l'assistant (et le Speak du "
              "transcriber, par elle), l'enregistrement de la médiathèque, les mains et le temps "
              "réel du Face Analyzer ; aucune page n'appelle `getUserMedia` ni `getDisplayMedia` elle-même (garde "
              "`tests_capture`), et les consommateurs sont rejoués chaque nuit "
              "(`common.capture.ui`). Elle ouvre le périphérique, elle ne traite pas le flux",
              'wama/common/static/common/js/wama-capture.js',
              'docs/construction/architecture/WAMA_APP_CONVENTIONS.md',
              annexes=('wama/common/tests/tests_capture.py', 'wama/common/services/ui_smoke_capture.py'),
              symbol='WamaCapture'),        # global de base.html : compté par son symbole
    # Ajoutés le 2026-12-28 avec le Recorder (décision de Fabien : « l'acquisition doit être locale sur
    # le pc distant + streaming vers WAMA pour être sûr de ne rien perdre »).
    Mechanism('live_takes', "Prise de sources en direct (caméras, écran, micros)",
              "Une app DÉCLARE les sources qu'elle enregistre (`live_sources` d'`APP_CATALOG`, des sortes "
              "de `live_takes.KINDS`) et sa card d'entrée les offre, sans une ligne chez elle : sources "
              "ajoutées, nommées, vues avant la prise (`wama-live-sources.js`), enregistrées ensemble, un "
              "fichier par source. Rien n'attend la fin pour être à l'abri (`wama-live-take.js`) : un "
              "morceau par seconde, gardé sur le poste (OPFS) ET envoyé dans l'ordre ; le réseau tombe, "
              "l'enregistrement continue ; la page se ferme, la prise se reprend à la visite suivante. La "
              "prise finie est DÉSIGNÉE sur le port de travail de la card (`designateInto`) : une card, "
              "ses fichiers à leur rang (`gathered_files`, `keeps_files`). S'arrête en le disant sous "
              "`FREE_MIN` de disque libre. Un POSTE d'acquisition envoie de même, par son jeton (`/api/v1/takes/`, "
              "`wama_data/relay.py`) ; un monde déclare la sorte de source qu'il sait lire (`register_kind`). "
              "Chaque réponse donne l'heure de WAMA, l'axe commun : le départ d'une source est dans le nom de "
              "son fichier (`began_at`). Les instants d'une source ne sont jamais modifiés",
              'wama/common/services/live_takes.py', 'docs/construction/suivi/ROADMAP.md',
              annexes=('wama/common/take_views.py', 'wama/common/static/common/js/wama-live-take.js',
                       'wama/common/static/common/js/wama-live-sources.js',
                       'wama/common/tests/tests_live_takes.py'),
              depends_on=('media_capture', 'gathered_files', 'new_item_card')),
    # Ajoutés le 2026-12-30 (Fabien : « on accepte toutes sortes de contrôleurs et de périphériques d'acquisition. C'est incrémental »).
    Mechanism('devices', "Registre des périphériques et contrôleurs",
              "Un appareil n'est pas du code : c'est une LIGNE (`Device`), qui dit s'il s'enregistre, commande, ou les deux, "
              "et par quelles VOIES il arrive. Seule une voie (`Way`) est du code, écrite une fois : navigateur, LSL, RTMaps, "
              "petit programme sur le PC, fichier. Le pilote d'un appareil reste sur le PC où il est branché. Chaque monde "
              "inscrit les siens (`register_way`, `register_device`) ; la page, l'outil `list_devices` et le bouton "
              "« Appareil » de l'onglet « En direct » en dérivent",
              'wama/common/devices.py', 'docs/construction/suivi/ROADMAP.md',
              annexes=('wama_data/devices.py', 'wama/common/tests/tests_devices.py'),
              depends_on=('live_takes',)),
    Mechanism('sending_computers', "Postes qui envoient à WAMA : leur clé, où ils en sont, quoi faire",
              "Une clé par poste, qui ne sait QU'ENVOYER (ni lire, ni lancer, ni effacer) et se retire seule ; l'étape que le "
              "poste dit (`Progress`) s'affiche à l'onglet « En direct » avec le geste qui lève ce qui bloque (`ADVICE`). Le même "
              "suivi sert un relais copié sur un PC (`relay_start.py`, qui s'installe seul) et l'écoute que WAMA mène "
              "lui-même en se connectant à l'adresse du PC (`lsl_direct.py`)",
              'wama/common/services/sending_computers.py', 'docs/construction/suivi/ROADMAP.md',
              annexes=('wama/api/v1/authentication.py', 'wama/common/static/common/js/wama-sending-computers.js',
                       'wama_data/lsl_direct.py', 'wama_data/relay_start.py', 'wama_data/relay_kits.py'),
              depends_on=('live_takes', 'devices')),
    Mechanism('assembly_process', "Assemblage de pistes prises ensemble (process commun)",
              "Les fichiers qu'une card porte côte à côte deviennent UN fichier, sans réencodage, dans le "
              "conteneur le plus simple qui les porte : le média lui-même pour une source, une vidéo avec "
              "son pour une image et un son, un Matroska aux pistes NOMMÉES au-delà. Une app le reçoit en "
              "le nommant dans son pipeline (`codegen/pipeline_decl.COMMON_PROCESSES`) : la glu s'écrit "
              "seule. Chaque source est posée à son heure de départ quand toutes la disent. Des DONNÉES parmi "
              "elles : le monde qui sait les lire écrit son format (`register_data_assembly` : le `.wdat`, "
              "vidéos liées)",
              'wama/common/services/assembly_process.py', 'docs/construction/suivi/ROADMAP.md',
              annexes=('wama/common/tests/tests_assembly_process.py',)),
    Mechanism('montage_process', "Montage d'images et de vidéos à la suite (process commun)",
              "Les images et les vidéos d'une card deviennent UNE vidéo, dans son ordre : même cadre pour toutes, durée "
              "choisie pour une photo, passage d'un plan au suivant, ce que la card masque ou réordonne suivi "
              "(`media_cut.card_kept`), silence pour un plan muet. Une app le reçoit en le nommant dans son pipeline "
              "(`COMMON_PROCESSES`) et en déclarant ses réglages sous les noms `MONTAGE_PARAMS`. L'assemblage, lui, garde "
              "côte à côte des pistes prises ensemble",
              'wama/common/services/montage_process.py', 'docs/construction/suivi/ROADMAP.md',
              annexes=('wama/common/tests/tests_montage_process.py',), depends_on=('assembly_process',)),
    Mechanism('card_menu', "Menu contextuel de card/lot + débordement « … »",
              "Clic droit = la liste COMPLÈTE des actions (+ celles de la SÉLECTION MULTIPLE) ; "
              "le « … » de la rangée = le DÉBORDEMENT SEUL, au-delà des 6 actions nominales "
              "(bouton édition compris — décision Fabien 2026-09-08). Modèle HYBRIDE : les "
              "actions EXISTANTES sont LUES sur le `.btn-group-actions` de la card (contrat de "
              "`cloneActions`, donc zéro ligne par app et clic PROXIFIÉ vers le vrai bouton), "
              "les TRANSVERSES sont déclarées et leurs URLs viennent de `queue_dnd_attrs` — une "
              "route absente n'émet pas son attribut, donc l'entrée n'apparaît pas. Sous-menus en "
              "CASCADE, au survol et au clic, le parent restant ouvert (2026-09-14) et DIFFÉRÉS "
              "(« Recherche… » puis rempli : il n'attend pas le réseau). Se ferme sur un geste de "
              "l'UTILISATEUR hors du menu, jamais sur un `scroll` (un focus programmatique le "
              "refermait en 7 ms). 2ᵉ surface : l'arbre de fichiers (`ouvrir()` depuis "
              "`filemanager.js`, 2026-09-14), qui obtient depuis le 2026-09-18 les gestes "
              "d'ÉLÉMENT (Partager…, Ajouter à la médiathèque…, Ajouter au RAG) sur un fichier "
              "de SORTIE par `entreesPourChemin` — le serveur remonte à l'élément "
              "(`send_to.item_for_output_path`), les entrées sont CELLES de la card "
              "(`entreesPourElement`, une seule liste), posées en ENTRÉE DIFFÉRÉE à la racine "
              "du menu (`{chargement, charger}` : « Recherche… » puis remplacement, le menu "
              "n'attend pas le réseau). Depuis le 2026-10-14, un fichier qui n'est la sortie de "
              "RIEN (dépôt temporaire, entrée d'app, dossier connecté) a « Ajouter au RAG » sur "
              "le FICHIER, et une sélection de N fichiers « Ajouter N fichiers au RAG » "
              "(`entreesPourChemins`). ⚠ Le menu est posé sur `document.body` : une card "
              "vit dans un conteneur à `overflow` qui le rognerait. Le « … » suit les cards INSÉRÉES "
              "ou REMPLACÉES après le chargement (observation de la file, 2026-09-15). 3ᵉ surface "
              "(2026-12-08, `CARD_DESIGN §4bis`) : les tuiles de REGISTRE (`mountRegistry`), montées "
              "par la déclaration du volet (`data-wama-inspecte`), avec leurs seules actions de "
              "rangée — et le volet de registre les clone en tête (`cloneActions`)",
              'wama/common/static/common/js/wama-card-menu.js', 'docs/construction/ui/CARD_DESIGN.md',
              symbol='WamaCardMenu'),
    Mechanism('toolbar_registry', "Barre d'outils générale (registre + profils)",
              "UN registre d'outils (l'UNION de toutes les barres) et des PROFILS par nature de "
              "surface : `file` (12 files d'app) et `registre` (15 catalogues). Une surface tire "
              "des outils, elle ne les énumère pas — ajouter un outil à toutes les files est UNE "
              "clé, plus jamais douze gabarits (demande Fabien 2026-09-08 : « de façon globale, "
              "pas par app »). Les deux barres historiques SURVIVENT en façades vers "
              "`_toolbar.html`, ce qui laisse les 27 pages appelantes inchangées ; les deux "
              "ENVELOPPES sont conservées telles quelles (les fondre aurait changé les deux "
              "apparences). Chaque outil est un partial sous `common/toolbar/`. Un outil porte "
              "la préférence de SA surface (2026-12-08) : `disposition` bascule `card_layout` "
              "dans une file, `registry_layout` dans un registre (mosaïque par défaut, posée sur "
              "le `<body>`, montrée au-dessus de tuiles seulement)",
              'wama/common/toolbar.py', 'docs/construction/ui/CARD_DESIGN.md',
              annexes=('wama/common/templates/common/_toolbar.html',
                       'wama/common/templatetags/wama_toolbar.py')),
    Mechanism('queue_front', "File d'attente (front)",
              "Comportements communs des files : collapse de batch persisté, mode Solitaire "
              "(accordéon), toggle Ligne/Mosaïque, les 3 densités et le modificateur PILE "
              "(CARD_DESIGN §11.4/§11.9), focus card, clearCards, data-wama-*, et "
              "ENTRER dans un lot dérivé au-delà de deux étages (fil d'Ariane, D9). Et la FILE "
              "elle-même, pièce unique depuis le 2026-10-20 (`_queue.html` : barre, conteneur, "
              "entrées, état vide — routes lues sous leurs orthographes admises, état vide "
              "TOUJOURS rendu et basculé ici) : les dix apps et le générateur l'incluent",
              'wama/common/static/common/js/wama-queue.js', 'docs/construction/ui/CARD_DESIGN.md',
              symbol='WamaQueue',           # global de base.html : compté par son symbole
              annexes=('wama/common/static/common/js/queue-actions.js',
                       'wama/common/static/common/js/wama-queue-depth.js',
                       'wama/common/templates/common/_queue.html',
                       'wama/common/templates/common/_queue_toolbar.html',
                       'wama/common/templates/common/_queue_actions.html',
                       'wama/common/templates/common/_batch_card.html')),
    Mechanism('queue_entry', "Entrée de file (card seule OU lot)",
              "Décide, pour une entrée de file, si elle s'affiche en card unique ou en card MÈRE "
              "avec ses filles repliables — et rend l'un ou l'autre. Le bloc vivait recopié À "
              "L'IDENTIQUE dans les gabarits d'app (10 au dernier compte — le partial fait foi) ; "
              "il n'a pu être centralisé (2026-08-25) qu'une fois "
              "deux verrous levés : `is_unitary` adopté (la décision se lit sur le modèle) et "
              "`elem` (les cards filles reçoivent leur élément sous le MÊME nom — avant, 8 "
              "graphies). Signature à 3 paramètres : `card_template`, plus `collapse_prefix` et "
              "`batch_key` pour la seule app à deux files sur une page (enhancer audio). ⚠ Tout "
              "le reste TRAVERSE PAR LE CONTEXTE — les ~9 paramètres de `_batch_card.html` sont "
              "fournis par l'app et passent au travers, sinon la signature atteindrait la "
              "quinzaine. Apparence uniformisée sur le TRANSCRIBER (référence), conforme à "
              "`CARD_DESIGN §11.2` (famille de lot = cyan #0dcaf0) : les 3 couleurs et 2 "
              "habillages qui coexistaient étaient des séquelles d'implémentations successives. "
              "Depuis le 2026-09-15 l'entrée porte `data-card-url` : quand une suppression réduit "
              "un lot à une card, `queue-actions.js` la redemande au serveur et la file se met à "
              "jour sans rechargement de la page (la vue dit l'état du lot : "
              "`batch_common.batch_state` ; la position d'une card seule : `is_batch_child`). "
              "CHARGEMENT PROGRESSIF (2026-12-25, CARD_DESIGN §3bis-0) : une longue file part avec ses "
              "premières cards entières et le reste en coquilles (`queue_view.defer_cards`), complétées "
              "au navigateur par groupes (`wama-queue.js`, `card_html?also=…`)",
              'wama/common/templates/common/_queue_entry.html', 'docs/construction/ui/CARD_DESIGN.md §11.2',
              annexes=('wama/common/tests/tests_queue_delete_contract.py',
                       'wama/common/templates/common/_card_shell.html',
                       'wama/common/templates/common/_cards.html'),
              depends_on=('queue_order', 'batch', 'queue_front')),
    Mechanism('queue_dnd', 'Glisser-déposer et sélection multiple de la file',
              "Les QUATRE gestes de manipulation directe, hérités par les 12 apps sans qu'aucune "
              "n'écrive une ligne : déposer SUR une card change l'APPARTENANCE (entrer dans un "
              "lot / en former un), déposer ENTRE deux cards change l'ORDRE (file ou lot) ; "
              "sélection multiple clic/Ctrl/Maj, qui EST celle de l'inspecteur (une seule "
              "sélection dans WAMA — la brique ANNONCE `wama:selection-change`, l'inspecteur "
              "REND). Une CASE en tête de chaque card la dessine (2026-10-16) : la cocher AJOUTE "
              "à la sélection, comme Ctrl+clic — à la souris sans clavier comme au doigt ; "
              "visible au survol, cochée ou dès qu'une sélection est en cours. Le SURVOL d'une "
              "card de file est une règle commune (`wama-inspector.css`), aucune app n'écrit le "
              "sien. Auto-monté sur `[data-wama-dnd]`, posé par le templatetag "
              "`queue_dnd_attrs` : une app qui ne le pose pas garde une file strictement inerte. "
              "SortableJS écarté (multi-sélection + fusion sur une card + règle « pas de CDN »)",
              'wama/common/static/common/js/wama-queue-dnd.js', 'docs/construction/ui/CARD_DESIGN.md §3bis',
              symbol='WamaQueueDnd',        # global de base.html : compté par son symbole
              annexes=('wama/common/static/common/css/wama-queue-dnd.css',
                       'wama/common/templatetags/wama_actions.py',
                       'wama/common/tests/tests_queue_dnd.py')),
    Mechanism('history', 'Historique annuler / rétablir',
              "Deux piles + plafond + état des boutons + raccourcis Ctrl+Z / Ctrl+Maj+Z / Ctrl+Y. "
              "PORTABLE parce que la machinerie ne touche JAMAIS le modèle : elle ne le connaît "
              "que par `snapshot()` et `restore(state)`, que l'appelant fournit. La coalescence "
              "des rafales de frappe (`burstWindow`) est une OPTION, pas un acquis — elle n'a "
              "aucun sens sur un éditeur non textuel, où chaque mutation est déjà atomique. "
              "⚠⚠ La FILE D'ATTENTE ne peut PAS l'utiliser : ses gestes sont commis côté serveur "
              "à l'instant du dépôt, il n'y a pas de modèle client à photographier — son "
              "« annuler » est un REJEU D'OPÉRATION INVERSE, même mot, mécanisme différent. Les "
              "réunir ici donnerait une API qui MENT sur ce qu'elle garantit. "
              "DEUX consommateurs, et deux façons de marquer un cran — c'est l'ADOPTION qui l'a "
              "révélé : `push()` AVANT la mutation (transcriber, qui marque en tête de chaque "
              "opération) et `commit()` APRÈS (studio, dont les 9 opérations passent par UN "
              "entonnoir, `persistDraft`). La v1 n'offrait que `push()` : suffisant pour le "
              "consommateur dont elle sortait, insuffisant pour le suivant. `silence(fn)` couvre "
              "le chargement programmatique, et la garde de RÉ-ENTRANCE vit dans la brique — "
              "restaurer c'est muter (`loadGraph`→`clearCanvas`→`removeNode`→l'entonnoir), donc "
              "tout consommateur à entonnoir remplirait son historique de son propre travail",
              'wama/common/static/common/js/wama-history.js', 'docs/construction/ui/CARD_DESIGN.md',
              annexes=('wama/studio/static/studio/js/wama-studio.js',)),
    Mechanism('console', 'Console utilisateur',
              "Lignes de journal structurées par utilisateur et par app. ⚠ Annoncé « via Redis », "
              "mais le chemin Redis exige `django_redis` — ABSENT des deux venvs et des "
              "`requirements` (vérifié 2026-08-22) : la console tourne DEPUIS TOUJOURS sur son "
              "repli cache, qui fonctionne mais n'est pas atomique (lire/insérer/réécrire, donc "
              "des lignes perdues quand gunicorn et les workers Celery poussent en même temps). "
              "Le correctif n'est PAS d'ajouter la dépendance : le client `redis` brut est déjà "
              "installé et la brique d'accès existe (`resource_governor._redis`, via "
              "`CELERY_BROKER_URL`)",
              'wama/common/utils/console_utils.py', '',
              annexes=('wama/common/static/common/js/console.js',)),
    Mechanism('notification_panel', 'Panneau de la cloche',
              "Un clic sur la cloche ouvre ses notifications SANS quitter la page (2026-10-13) : "
              "ouvrir, lu / non lu, supprimer (avec « Annuler »), tout lire, et les gestes PROPRES "
              "à un type — déclarés par le serveur (STYLE_BY_KIND, ACTIONS_BY_KIND : « Accorder / "
              "Refuser » une demande d'accès), la page ne connaît aucun type. Ouvrir le panneau ne "
              "marque rien comme lu ; le lien de la cloche reste la page complète (Ctrl-clic)",
              'wama/common/services/notification_panel.py',
              'docs/construction/exploitation/WAMA_COLLABORATION.md',
              annexes=('wama/common/static/common/js/wama-notifications.js',
                       'wama/common/static/common/css/wama-notifications.css')),
    )),

    *_domain('Données & infrastructure', (
    Mechanism('external_sources', 'Sources externes',
              "Registre DÉCLARATIF de ce que WAMA joint au dehors : adresse, réglage qui la "
              "surcharge, variable portant la clé d'API, attribution exigée par la licence, et "
              "surtout la PORTÉE (service local ou Internet) — d'où le traitement du proxy est "
              "DÉRIVÉ au lieu d'être choisi à la main par chaque appelant. Ajouter une "
              "plateforme = une entrée. ⚠ Ne déclare JAMAIS le client : chaque source a sa "
              "forme (JSON authentifié, parquet, HTML scrapé), le parseur reste chez le "
              "consommateur. La CLÉ peut être celle de l'instance (`api_key_env`) ou celle de "
              "CHACUN, posée sur « Mes connexions » (`user_key`) : depuis le 2026-09-22 (décision de Fabien) "
              "les connecteurs de la médiathèque y sont déclarés (famille `media`) — adresse, "
              "proxy et sonde d'ici, clé de chaque utilisateur. Depuis le 2026-10-07 (décision "
              "de Fabien), la clé d'INSTANCE se pose par un admin sur la page « Sources "
              "externes » (`accounts.InstanceApiKey`, chiffrée) et prime sur le `.env`, qui "
              "reste le repli ; une source `shareable` (clés d'application : ILaaS) peut la "
              "PARTAGER avec les comptes sans clé — la clé personnelle prime toujours. Le champ "
              "de saisie est UNE brique (`WamaKeyField`) pour les deux pages. Une clé "
              "FACULTATIVE (`api_key_optional`, 2026-10-12 : le jeton de `github_api`) "
              "relève un quota sans rendre la source « non configurée » quand elle manque. La "
              "FORME des clés se déclare aussi (`api_key_prefix`, 2026-10-26, mesurée sur des "
              "clés réelles) : une clé tronquée est refusée au dépôt (`api_keys.key_shape_error`, "
              "dans `store_key`, le geste des deux écrans). Un service distant déclare la page "
              "de ses CONDITIONS D'USAGE (`terms_url`, 2026-11-15) : le service gère la licence "
              "des poids, WAMA tient ses conditions (audit des licences, page des sources). Une "
              "PLATEFORME de modèles déclare la fiche d'un modèle (`model_page`, 2026-10-22) : "
              "`model_platforms()` est le vocabulaire de `AIModel.platform_ref`, "
              "`model_page_url()` en rend la page (lien de card, validation du manifeste "
              "`model`), `hf_repo()` en tire le dépôt du Hub — la seule lecture du dépôt "
              "d'un modèle depuis le 2026-10-27 (`hf_id` ne se lit plus) ; un fournisseur "
              "distant se DIT par `remote_origin_label` — "
              "hébergement · fournisseur · coût — partout où il est nommé",
              'wama/common/external_sources.py', 'docs/construction/suivi/PROJECT_STATUS.md',
              annexes=('wama/common/utils/http_proxy.py',
                       'wama/common/utils/ollama_host.py',
                       'wama/media_library/providers/base.py',
                       'wama/accounts/api_keys.py',
                       'wama/common/static/common/js/wama-key-field.js')),
    Mechanism('connections', 'Mes connexions',
              "Tout ce à quoi un compte relie WAMA, une card par service (2026-12-24, demande de "
              "Fabien) : clés d'API de toute famille (la médiathèque comprise, un seul domicile : "
              "`accounts.UserApiKey`), dossiers distants, canaux de discussion. Une FAMILLE se "
              "DÉCLARE par l'app qui la porte (`register_family`, dans son `ready()`) : la page, son "
              "inspecteur et l'outil `list_my_connections` la montrent sans une ligne de plus. Une "
              "ligne ne porte jamais un secret, et lire la liste ne touche aucun service (un montage "
              "mort bloquerait la page). « Sources externes » reste la vue de l'INSTANCE",
              'wama/accounts/connections.py', 'docs/construction/exploitation/PROFILES_PERMISSIONS.md',
              annexes=('wama/filemanager/connections.py', 'wama/gateway/connections.py',
                       'wama/common/services/ui_smoke_connections.py'),
              depends_on=('external_sources',)),
    Mechanism('oauth_client', "Connexion d'un utilisateur par OAuth 2",
              "UNE mécanique pour tout service où l'utilisateur accorde un accès dans SON navigateur "
              "(sortie du gestionnaire de fichiers le 2026-12-24) : demande (code d'autorisation + "
              "PKCE), attente en session, RETOUR à une adresse unique pour tous les usages "
              "(`/common/oauth/callback/`), échange, renouvellement, révocation d'un accès dont l'app "
              "n'a rien fait. L'app déclare ce qu'elle demande (`OAuthAccess`) et ce qu'elle fait du "
              "jeton (`register_purpose`). Le client OAuth est celui de l'instance (page Sources "
              "externes, `identifiant:secret`). Premier usage : Google Drive et OneDrive",
              'wama/common/utils/oauth_client.py', 'docs/construction/suivi/ROADMAP.md',
              annexes=('wama/common/oauth_views.py',),
              depends_on=('external_sources', 'source_client')),
    Mechanism('search_engines', 'Moteurs de recherche web',
              "Un adaptateur par moteur (Exa, Staan, SearXNG, DuckDuckGo) derrière UN contrat : "
              "l'inventaire vient des sources `kind='recherche'` du registre, jamais d'une liste "
              "écrite dans le code appelant. Le choix a DEUX étages — défaut d'instance "
              "(`WAMA_SEARCH_ENGINE`) et préférence de chacun au profil qui le surcharge —, et un "
              "moteur à clé n'est proposé qu'à qui a posé la sienne. Né le 2026-09-26 (décision "
              "de Fabien) : la recherche de l'assistant était câblée sur UN moteur écrit en dur, "
              "et le jour où il a cessé de répondre autre chose qu'un défi anti-robot, la surface "
              "entière est tombée sans recours. ⚠ Un moteur qui répond autre chose que des "
              "résultats LÈVE (`SearchEngineUnavailable`) au lieu de rendre une liste vide : un "
              "échec qui emprunte la forme d'un succès se croit",
              'wama/common/search_engines/registry.py', 'docs/construction/ia/WAMA_LLM.md',
              annexes=('wama/common/search_engines/base.py',),
              depends_on=('external_sources', 'source_client')),
    # 2026-12-01 (ROADMAP §33, marche M1) : sortie de la base des moteurs de recherche quand les bases
    # de publications en ont eu besoin — deux familles de connecteurs, une lecture.
    Mechanism('source_client', "Lecture HTTP d'une source déclarée",
              "Le client d'une source du registre `external_sources` : adresse et proxy lus au "
              "registre, clé refusée dite en clair (401, 403), refus de débit (429) noté et appris, "
              "appel servi compté (`source_quota`), et pour un client `paced` le RALENTISSEUR — "
              "chaque appel attend le créneau que les plafonds déclarés lui laissent, réservé dans "
              "le cache partagé (`source_quota.wait_for_room`), au plus quelques secondes, sinon "
              "il est refusé en le disant au lieu d'être envoyé pour se faire refuser. Les moteurs "
              "de recherche et les bases de publications en héritent ; les connecteurs de la "
              "médiathèque n'en partagent que le transport (`guarded_request`, 2026-12-25)",
              'wama/common/utils/source_client.py', 'docs/construction/suivi/ROADMAP.md',
              depends_on=('external_sources', 'source_quota')),
    Mechanism('publication_sources', 'Bases de publications scientifiques',
              "Un connecteur par base (OpenAlex, Crossref, HAL, arXiv) derrière UN contrat : une "
              "notice normalisée (`Publication` : DOI en minuscules, auteurs et ORCID, année, "
              "revue, résumé, lien, PDF en accès ouvert, identifiants). L'inventaire vient des "
              "sources `kind='publications'` du registre ; seules celles qui ont un connecteur "
              "sont interrogées. La recherche part vers toutes les bases EN MÊME TEMPS, fusionne "
              "par DOI (le reste du dédoublonnage est la marche M2) et DIT chaque base en panne, "
              "en quota ou qui refuse la clé. Clé de chacun au profil (OpenAlex), adresse de "
              "contact de Crossref posée par la personne, jamais celle de son compte (décision "
              "D11). Outil de l'assistant `search_publications`, que le bibliographe du concile "
              "reçoit sans câblage (lecture)",
              'wama/common/publications/registry.py', 'docs/construction/suivi/ROADMAP.md',
              annexes=('wama/common/publications/base.py',
                       'wama/common/tests/tests_publication_sources.py'),
              depends_on=('external_sources', 'source_client', 'source_quota')),
    Mechanism('units_display', "Unités d'affichage",
              "Moteur UNIQUE de conversion d'unités pour la PRÉSENTATION (pint) : la donnée "
              "reste dans SON unité (`WamaVariables.unit`, `ParamSpec.unit`), la préférence "
              "utilisateur (métrique/impérial) ne convertit qu'à l'écran — résolution par "
              "DIMENSION, une unité inconnue reste affichable — et un export qui convertit "
              "doit le DIRE. Un trou de donnée traverse en trou (None), jamais en valeur",
              'wama/common/utils/units.py', 'docs/construction/mondes/WAMA_DATA_WORLD.md §10 D27'),
    Mechanism('temporal_referential', 'Référentiel temporel (WAMA Data)',
              "Aligne des flux à cadences INCOMMENSURABLES et répond aux questions temporelles : "
              "quel échantillon à t, quels segments le contiennent, quel événement suit, et la vue "
              "DÉCIMÉE (min/max par tranche) sans laquelle aucun tracé n'est viable. N'interpole "
              "jamais : la valeur rendue est toujours un échantillon existant",
              'wama_data/core/temporal.py', 'docs/construction/mondes/WAMA_DATA_WORLD.md §2-§3'),
    Mechanism('data_import', 'Importer universel (WAMA Data)',
              "REGISTRE de capacités de lecture — aucun format privilégié : ajouter un format = "
              "déposer un lecteur, jamais éditer le moteur. Porte aussi l'HORODATAGE par flux "
              "(dont le ré-horodatage par fréquence théorique, qui n'interpole rien et ne "
              "s'applique que sur demande). ⚠ La MÉCANIQUE SQLite (ouverture en lecture seule, "
              "décodage UTF-8→cp1252 du texte des bases MATLAB, valeurs triées, les trois niveaux "
              "d'agrégation) est un socle partagé — un lecteur de base concret n'écrit plus que "
              "`can_read`, `probe` et `read`, c'est-à-dire sa seule connaissance du schéma",
              'wama_data/sources/__init__.py', 'docs/construction/mondes/WAMA_DATA_WORLD.md §6.6, §9terdecies',
              annexes=('wama_data/sources/_sqlite.py',
                       'wama_data/sources/trip.py',
                       'wama_data/sources/wdat.py',
                       'wama_data/sources/rtmaps.py',
                       'wama_data/sources/tabular.py')),
    Mechanism('data_frames_bridge', 'Pont référentiel ↔ cadres typés (WAMA Data)',
              "SEULE frontière entre les deux vocabulaires du monde Data : le référentiel "
              "(paresseux, indexé, sans pandas) et le `TypedFrame` que mangent toutes les "
              "fonctions du catalogue. Sans lui le référentiel n'avait AUCUN consommateur — non "
              "parce qu'on ne s'en servait pas, mais parce qu'on ne POUVAIT pas. Traite quatre "
              "pièges mesurés : le temps de SESSION (± offset) vs le temps local du flux, la "
              "colonne temporelle brute PÉRIMÉE après ré-horodatage, le contrat `rows` réel mais "
              "non déclaré, et la PROVENANCE — ce qui revient d'un calcul ne peut pas se déclarer "
              "acquis (`is_base=False` sans échappatoire)",
              'wama_data/frames.py', 'docs/construction/mondes/WAMA_DATA_WORLD.md §9quater.7'),
    Mechanism('data_view', "View-model d'exploration (WAMA Data)",
              "Une VUE déclare ce qu'on regarde — flux, fenêtre, résolution, colonnes dérivées — "
              "et rien de plus : sérialisable en JSON, donc rejouable et diffable, et on persiste "
              "ELLE plutôt que les valeurs (une colonne matérialisée se périme sans le dire). "
              "Rend EXÉCUTABLE la règle « une nouvelle table SSI la clé temporelle change » en la "
              "DÉRIVANT de la `FunctionCategory` : ajouter une fonction au catalogue la range du "
              "bon côté sans toucher le view-model. La séparation tables/annexes rend la règle "
              "visible à l'écran au lieu d'avoir à l'expliquer. `plot` la rend TRAÇABLE (2026-12-25) : "
              "la fenêtre de chaque flux, échantillons réels s'ils tiennent, sinon minimum et "
              "maximum réels par tranche — jamais une moyenne ; servie par `/data/window/`, dessinée "
              "par la brique `timeseries_chart`",
              'wama_data/view.py', 'docs/construction/mondes/WAMA_DATA_WORLD.md §9quater.4, §9quater.7'),
    Mechanism('data_naming', 'Noms dérivés (WAMA Data)',
              "DOMICILE UNIQUE de la règle « le nom se DÉRIVE des paramètres, il ne se saisit "
              "pas » : deux productions de mêmes réglages portent le même nom, deux réglages "
              "différents ne peuvent pas le partager. Elle était appliquée par QUATRE règles dans "
              "TROIS lieux — dont une f-string écrite en dur — avant l'audit du 23/08. Les anciens "
              "emplacements réexportent ; un test vérifie l'IDENTITÉ des fonctions, donc une "
              "redéfinition locale même à l'identique échoue. Sans dépendance, par nécessité : "
              "c'est ce qui permet à `conditions.py` de l'importer sans cycle",
              'wama_data/core/naming.py', 'docs/construction/mondes/WAMA_DATA_WORLD.md §9ter.6 B7, §9sexies.4'),
    Mechanism('data_containers', 'Écrivain de conteneur (WAMA Data)',
              "UN MOTEUR, N SCHÉMAS — le pendant exact du registre de lecteurs, et le premier "
              "code du monde Data qui ÉCRIVE du SQLite (0 `INSERT` dans tout le monde avant lui). "
              "Le moteur tient la transaction, les tranches, l'indexation temporelle et la "
              "conversion des valeurs ; un schéma ne décide que des NOMS et du CATALOGUE — c'est "
              "ce qui garantit que `.wdat` (natif, D3) et `.trip` (compatibilité BIND) se "
              "comportent pareil là où ils le doivent. Écrit d'abord un `.partiel` puis renomme : "
              "un conteneur à moitié rempli s'ouvrirait normalement en mentant sur son contenu. "
              "⚠ CE QUE LE SCHÉMA CIBLE NE SAIT PAS PORTER EST COMPTÉ, pas tu (`Rapport.pertes`) "
              "— une conversion qui appauvrit en silence fait croire à un aller-retour fidèle. "
              "La compatibilité est attestée par CONTRE-ÉPREUVE : ce que WAMA écrit, le lecteur "
              "`.trip` — écrit contre le format de l'autre, sans rien savoir de l'écrivain — le "
              "relit",
              'wama_data/containers/__init__.py', 'docs/construction/mondes/WAMA_DATA_WORLD.md §9quater.2, §9duodecies',
              annexes=('wama_data/containers/wdat.py',
                       'wama_data/containers/trip.py')),
    Mechanism('catalog_refresh', 'Actualisation des catalogues',
              "REGISTRE des registres : une page catalogue déclare la CLÉ de son registre et "
              "hérite du bouton, de l'endpoint, de la permission et du compte-rendu. La NATURE "
              "déclarée (scan / mesure / re-déclaration / DÉRIVÉ) décide du rendu — un dérivé "
              "affiche « toujours à jour » au lieu d'un bouton qui ne ferait rien — ET le LIEU "
              "d'exécution : état partagé → tâche Celery non bloquante, registre en mémoire → "
              "sur place, avec propagation aux autres workers gunicorn. Depuis le 2026-10-13 : "
              "LIRE les registres (pages, model manager compris) relève du droit d'accès "
              "`registries`, tout compte sauf le visiteur ; les GÉRER — actualiser, et pour les "
              "modèles installer, supprimer, prospecter, libérer la carte — d'UNE règle, "
              "`can_manage_registries` (profil développeur ou administrateur). Depuis le "
              "2026-12-06, une famille à lignes d'AUTEUR déclare le module de ses gestes "
              "(`Registry.gestures` : partager, retirer, rendre système) — la vue de sa page "
              "appelle ce module, l'outil de l'assistant `manage_registry_entry` le lit à la "
              "déclaration, jugé par la politique de la même page ; la vue `registry_gestures` "
              "(`common:registry_gestures`) en est l'aiguille de page, LUE au registre ; depuis "
              "le 2026-12-07, toute vue de famille y passe ses gestes communs "
              "(`views.family_gestures`, ses gestes propres en plus : créer, modifier, copier). "
              "Retirer suit UNE règle (`ownership.removal_refusal` / `remove_row`) : son auteur, "
              "ou un administrateur, ligne système comprise, sauf ce qui VIT dans le dépôt "
              "(crochet facultatif `in_repo(row)` du module). Un crochet facultatif "
              "`after_promotion(row, by)` suit une validation (`ownership.promote_element`). "
              "Depuis le 2026-12-08, les gestes COMMUNS d'un module vivent UNE fois "
              "(`services/owned_gestures.OwnedGestures` : la ligne visible, partager, retirer, "
              "rendre système, le refus et son code HTTP) — un module n'écrit que sa lecture "
              "(`rows`), ses frontières de promotion et `as_dict` ; le propriétaire se lit au "
              "modèle (`owner` ou `user`, `owner_field_of` : un pipeline). Dans une page, "
              "« Supprimer » et « Rendre système » sont menés par `wama-owned-gestures.js` "
              "(posé par `_owned_row_gestures.html`, la question de la page en `data-confirm`)",
              'wama/common/registries.py', 'docs/construction/exploitation/PROFILES_PERMISSIONS.md',
              annexes=('wama/common/registries_builtin.py',
                       'wama/common/services/owned_gestures.py',
                       'wama/common/static/common/js/wama-owned-gestures.js',
                       'wama/common/templates/common/_owned_row_gestures.html',
                       'wama/common/static/common/js/wama-catalog-refresh.js',
                       'wama/common/templatetags/wama_catalog.py',
                       'wama/common/services/registry_pages.py',
                       'wama/common/templates/common/registry_entries.html')),
    Mechanism('catalog_page', "La page d'une liste ou d'un registre",
              "UNE forme pour toute page de liste (décision de Fabien, 2026-12-30) : en-tête, compteurs, présentation, ajout, "
              "relevés, barre, grille, chacun une brique marquée par sa pièce. La page donne ses tuiles, ses facettes et sa "
              "source (`list_mode` : tout dans la page, par pages du serveur, par un script) ; ce qui était section, "
              "onglet ou tableau est une facette. Des lignes seules ne demandent aucun gabarit (`registry_pages`)",
              'wama/common/templates/common/catalog_page.html', 'docs/construction/ui/WAMA_VOLETS.md §3-ter',
              annexes=('wama/common/templates/common/_catalog_reports.html',),
              depends_on=('catalog_refresh', 'additions')),
    Mechanism('data_types', 'Taxonomie des types de donnée',
              "Vocabulaire commun des sources et des fonctions : sous-typage + compatibilité de "
              "ports. `segments` y est LE type « portion de temps bornée » (situation, état, section)",
              'wama/common/catalog/data_types.py', 'docs/construction/mondes/WAMA_DATA_FUNCTION_CARDS.md §3',
              symbol='DataType'),
    Mechanism('marks', 'Marques temporelles (pistes de segments et d\'événements d\'une card)',
              "Les événements et les segments d'une card lus sous UN vocabulaire dans les trois "
              "mondes (2026-11-24, Fabien : « aligner tout le fonctionnement temporel de WAMA ») : "
              "une app DÉCLARE ses pistes (`register_tracks`, dans son `ready()`), un seul lecteur "
              "les rend (`read_tracks`) — `start`, `end` (absent = segment ouvert) ou `time`, "
              "`origin`, et `parent`, le rang de la marque parente : l'imbrication des marques, "
              "sans borne d'étages, écrite en document (`within`), par référence (`parent_ref`) ou "
              "retrouvée par contenance ; une piste peut être CALCULÉE (`runs_of` : les tours de "
              "parole, suites de phrases d'un locuteur). Aucun stockage ne change : le Transcriber "
              "garde `start_time`, le cam_analyzer `t_enter`. Ce qu'il rend a la forme que lisent "
              "les opérations du Segmenter (`within`, `overlapping`). Contraintes déclarées "
              "(inclusion, partition) vérifiables (`violations`). La déclaration est une facette "
              "du manifeste d'app (`inspector.tracks`), rejouée par `apps_gen`. 1ᵉʳˢ déclarants : "
              "transcriber (tours, phrases, mots) et cam_analyzer (fenêtres, conflits, situations). "
              "Un porteur qu'aucune app ne déclare se lit par le MÊME lecteur avec des pistes dites "
              "sur place (`read_tracks(porteur, pistes)`) : les flux d'événements et de segments "
              "d'un fichier de données (`.wdat`, `.trip`) sont dits par le fichier "
              "(`wama_data.frames.referential_tracks`). Les pistes déclarées se lisent au registre "
              "`tracks`. Une piste dit AUSSI ce que l'écran et les gestes ont à savoir (`§10.7.14`) : "
              "si elle est la piste PRINCIPALE de la card (`main`, celle de sa ligne segmentée), "
              "l'attribut qui colore ses marques et l'échelle (`color_by`, `scale`, `steps` : "
              "catégorie, sévérité — `shade_by`, la nuance de son premier repère —, intensité), les gestes qu'elle permet (`gestures`) et où ils "
              "vont (`edits` : une piste dérivée, ou elle-même) — une marque mesurée d'un fichier "
              "ne se déplace ni ne se supprime, ses gestes vont dans une piste dérivée. La PISTE "
              "DÉRIVÉE (marche 1ter) : une piste source + la liste ordonnée des gestes faits dessus "
              "(scinder, fusionner, masquer, étiqueter, ajouter ; retailler, déplacer, réordonner, "
              "supprimer là où la piste le permet), REJOUÉE par le lecteur (`read_derived`, "
              "`apply_edits`) — la source n'est jamais modifiée. Un geste désigne sa cible par sa "
              "PLACE (`was`, ses bornes au moment du geste), au seuil de recouvrement des "
              "corrections humaines de détections (`utils/detections.CORRECTION_MIN_IOU`, mesure "
              "`utils/intervals.overlap_ratio`) : il survit à une piste remesurée ; le rejeu rend "
              "un compte rendu des gestes SAUTÉS (cible disparue, geste non déclaré) et de ceux "
              "faits sur une marque qui a bougé. Un geste entre dans la liste par `extend_edits`, "
              "qui le refuse s'il ne peut pas se faire ; `effective_line` rend ce qui reste après "
              "les masques, chaque segment à sa place. Aucun attribut ne se lit sous un nom que "
              "le lecteur écrit (`RESERVED`). La PLAGE (marche 1quater) : la « plage active » "
              "d'une card côté serveur — `read_span` la pose par ses bornes ou par UNE marque "
              "et rend, pour chaque piste, les marques qui y sont ou la traversent (`bounded` : "
              "leur rang, la marque telle quelle, `inside`), jamais rognées ; une marque qui ne "
              "fait que toucher la plage n'y est pas ; posée par une marque, elle suit la PARENTÉ "
              "déclarée avant le temps (ses marques filles, sa marque parente). `outline` rend "
              "l'index des pistes d'une card (ce que chacune dit d'elle-même — `describe`, que "
              "lit aussi le registre `tracks` —, le nombre de ses marques, leur étendue). "
              "L'assistant les lit par `get_item_marks` (`tool_api`), pour toute app qui déclare "
              "des pistes",
              'wama/common/catalog/marks.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.7',
              symbol='register_tracks'),
    Mechanism('ffmpeg', 'Accès ffmpeg',
              "Résolution centralisée du binaire et des conversions (échappatoire FFMPEG_BINARY)",
              'wama/common/utils/ffmpeg_utils.py', ''),
    Mechanism('mirror_sync', 'Sauvegarde & tirage',
              "Moteur unique de miroir (modèles, base, médias, secrets) et restauration "
              "(`restore_backup`). 2026-10-27 : le tirage d'une perte PARTIELLE ne recopie que "
              "les fichiers absents (`keep_existing`, `--missing-only`) — un fichier modifié "
              "depuis la sauvegarde n'est plus remplacé par sa version ancienne ; 2026-10-28 : le "
              "tirage BORNÉ à ce que la base connaît encore (`keep`, `--known-only` : comptes réels, "
              "médiathèque, fichiers qu'une card hors compte de test référence) ; procédure : "
              "skill `restauration`",
              'wama/common/services/mirror_sync.py', '',
              annexes=('wama/common/services/config_backup.py',
                       'wama/common/services/media_backup.py',
                       'wama/model_manager/services/remote_backup.py')),
    Mechanism('account_limits', "Limites d'un compte, choisies ou imposées",
              "Durées de conservation, nombre de versions gardées, demain les quotas (2026-12-02, "
              "demande de Fabien) : une limite = une entrée de `LIMITS`, lue par la page « Seuils et "
              "limites » "
              "(gestion des utilisateurs), la carte du profil et l'assistant (`list_usage_limits`, "
              "`set_usage_limit`). L'administration impose une règle à tout le monde et la surcharge "
              "par rôle, entité, projet ou compte (la plus précise l'emporte, 0 lève celle du "
              "dessus ; `UsageLimit` ne garde que les exceptions) ; la personne peut choisir moins, "
              "jamais plus. Une règle plus stricte prévient et attend le préavis avant d'effacer : ce "
              "qui supprime lit `applied`, jamais `effective`. Une limite peut être un SEUIL "
              "(`Limit.threshold`, 2026-12-14 : à partir de quand WAMA agit de lui-même — les "
              "seuils du mode AUTO d'un lot, `batch_plan` ; le niveau minimal d'un modèle au tirage "
              "automatique, `development_models.rank_floor`) : au même niveau le plus bas l'emporte, "
              "0 = sans seuil",
              'wama/accounts/limits.py',
              'docs/construction/exploitation/PROFILES_PERMISSIONS.md §3ter',
              annexes=('wama/accounts/tests/tests_limits.py',), depends_on=('app_access',)),
    Mechanism('retention', 'Rétention des médias',
              "Purge automatique des cards et du dossier temporaire au-delà de la durée qui vaut pour le "
              "compte — la sienne ou une règle imposée, préavis écoulé (FileField découverts)",
              'wama/common/services/retention.py', 'docs/construction/exploitation/PROFILES_PERMISSIONS.md'),
    Mechanism('audio_decode', 'Décodage audio robuste',
              "Décode l'audio là où torchcodec/torchaudio sont cassés (WSL) : soundfile + repli ffmpeg. "
              "`decode_audio` laisse un WAV à sa fréquence NATIVE ; un modèle de parole passe par "
              "`decode_audio_at` (fréquence GARANTIE, `resample`) — 2026-10-01, cinq consommateurs. "
              "Annexe torchaudio_compat = l'autre forme du même problème : shims soundfile posés DANS "
              "torchaudio pour les libs tierces qui l'appellent en interne (Coqui, DeepFilterNet). "
              "Un son de plusieurs canaux traverse un modèle MONO canal par canal, de fichier à "
              "fichier (`per_channel`, `split_channels` / `merge_channels`, 2026-12-14 : la "
              "restauration audio et SAM Audio rendaient un son stéréo en mono — "
              "`audio_enhancement_base.restore_audio`, `sam_audio_backend`). La recomposition rend "
              "aussi la fréquence et la quantification de la source (`merge_channels(rate=, codec=)`, "
              "`pcm_codec_for` ; soxr, dither triangulaire — même jour). Le pendant pour le TEMPS : "
              "un modèle qui ne traite qu'une durée bornée d'un bloc la DÉCLARE "
              "(`AudioEnhancementBackend.WINDOW_SECONDS`) et la porte le lui donne par fenêtres "
              "recouvrantes et ÉGALES, recomposées en fondu enchaîné (`per_window`, "
              "`audio_enhancement_base.windowed`, 2026-12-16 : MossFormer2_SE_48K saturait la carte "
              "sur 90 s ; DeepFilterNet y a porté son propre fenêtrage le même jour)",
              'wama/common/utils/audio_decode.py', '',
              annexes=('wama/common/utils/torchaudio_compat.py',)),
    Mechanism('speech_activity', 'Activité vocale (le VAD garde-t-il la parole ?)',
              "Confronte, sur quelques fenêtres du média, ce que le filtre de parole Silero retient à "
              "ce que l'énergie du signal dit actif : un VAD qui garde bien moins que l'actif rejette "
              "une parole lointaine. L'appelant décide (le transcriber transcrit alors sans filtre, "
              "réglage `vad_mode` auto) ; mesuré sur deux entretiens le 2026-09-25. "
              "`pause_windows` (2026-10-02) : fenêtres bornées couvrant TOUT l'audio, coupées au "
              "creux d'énergie — pour un moteur à fenêtre fixe sans repères de temps (FrWhisper) ; "
              "`quietest_point` : la même coupe sur un extrait seul, qu'emploie le découpage des "
              "audios longs du transcriber (`workers._split_audio_chunks`, plus de coupe à "
              "intervalle fixe). `speech_coverage` (2026-10-22) : la part de la parole que les "
              "segments rendus couvrent — un texte perdu se voit, quel que soit le moteur",
              'wama/common/utils/speech_activity.py',
              'wama/transcriber/TRANSCRIBER_CORRECTION.md §8',
              annexes=('wama/common/tests/tests_speech_activity.py',)),
    # Rattachés le 2026-09-30 : deux traitements du SIGNAL de parole, sans modèle, qui n'étaient
    # pas sur la carte — le nivellement vivait depuis le 29/09 comme réglage du transcriber.
    Mechanism('speech_leveling', 'Nivellement de la parole',
              "Automation de niveau qui suit les mots : les passages sont égalisés (vers −20 dBFS), "
              "les silences gardent le gain des mots voisins (le bruit n'est pas pompé) ; le niveau "
              "de parole ne sort jamais plus bas qu'il n'est entré, puis le signal monte jusqu'à une "
              "crête de −0,2 dBFS (2026-10-21), crêtes limitées en douceur. Réglage optionnel du "
              "transcriber, MESURÉ dans les lots d'évaluation",
              'wama/common/utils/speech_leveling.py', 'docs/construction/ia/WAMA_QUALITE.md',
              annexes=('wama/common/tests/tests_speech_leveling.py',)),
    Mechanism('audio_degradation', 'Dégradation contrôlée d\'un enregistrement de parole',
              "Profils DÉCLARÉS (bruit rose à un rapport signal/bruit donné, champ lointain : "
              "réverbération, atténuation) appliqués de façon déterministe à un corpus propre, pour "
              "évaluer les prétraitements sur une qualité CONNUE — à confronter à un corpus réel de "
              "qualité moyenne avant d'en faire un test d'évaluation",
              'wama/common/utils/audio_degradation.py', 'docs/construction/ia/WAMA_QUALITE.md',
              annexes=('wama/common/tests/tests_audio_degradation.py',)),
    # Rattaché le 2026-08-29 après un défaut de MA part, pas du code : j'ai déclaré deux fois de
    # suite qu'« aucun détecteur commun de nature ne existait » et qu'« aucune déclaration ne dit
    # les types d'entrée d'une app » — les DEUX existaient ici depuis longtemps, et le générateur
    # de vues rouvrait donc un arbitrage déjà tranché. Le module portait `APP_CATALOG`, dont la
    # carte parle abondamment ; sa TAXONOMIE, elle, n'était sur aucune carte. Une brique dont la
    # carte ne parle pas se fait réinventer — c'est précisément ce que ce registre existe pour
    # empêcher.
    Mechanism('media_taxonomy', "Taxonomie des natures & vocabulaire d'entrée",
              "Source UNIQUE des natures de média (image/video/audio/document/archive/dataset/3d "
              "— `text` RETIRÉ le 2026-08-30, arbitrage §S2bis.6bis : les fichiers texte sont "
              "des documents, la saisie est le jeton de RÔLE `prompt`) : détecte la nature d'un "
              "nom de fichier (`category_of_path`, défaut 'document') et normalise un vocabulaire "
              "(`normalize_types`) ; un MONDE pousse ses extensions par "
              "`register_category_extensions` (dataset ← sonde wama_data), jamais en dur. "
              "Porte AUSSI la déclaration par app de ce qu'elle accepte — "
              "`input_types` (les natures) et `input_extensions` (les extensions) — d'où le "
              "manifeste tire `body.ports.inputs[].types` et `body.identity.input_extensions`, "
              "l'axe UX ses `accepts` de domaine, le gabarit généré son `accept=` de dropzone, "
              "et la vue générée sa dérivation de nature CONTRAINTE au vocabulaire déclaré",
              'wama/common/app_registry.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              # ⚠ `symbole` OBLIGATOIRE : le domicile est un module TRÈS partagé (APP_CATALOG s'y
              # importe depuis des dizaines de vues). Sans lui, ce mécanisme hériterait du compte
              # d'importateurs du catalogue d'apps — un chiffre décoratif, le défaut que le champ
              # `symbole` a été créé pour corriger (cf. `scoped_visibility`).
              symbol='category_of_path',
              annexes=('wama/common/manifests/builtin/app.py',
                       'wama/common/manifests/codegen/templates_gen.py',
                       'wama/common/manifests/codegen/views_gen.py')),
    Mechanism('media_probe', 'Sonde média',
              "Durée/codec/dimensions/pages d'un média pour les propriétés de card (via ffmpeg_utils) ; "
              "depuis le 2026-09-13, un OBJET 3D livre sa table des matières glTF sans décodage "
              "(`probe_object3d` : format, faces, rig, animations) sous la clé `attributes` — ce "
              "que la médiathèque pose à l'ingest sur la nature `object3d` (A′) ; un PDF, ses "
              "pages SANS couche texte (2026-10-29, `document_text.pages_without_text`, nature "
              "`document`). `INPUT_PROPERTIES` : ce qu'un réglage REPREND d'une entrée "
              "(`Param.default_from` — la durée, `needs_ocr`) avec la NOTE qui dit pourquoi ; lu "
              "à la naissance d'un élément (`user_settings.input_proposals`) et par la card "
              "(`common:api_media_probe`, fichier désigné OU téléversé ; `WamaApp.inputProposals`)",
              'wama/common/utils/media_probe.py', 'docs/construction/suivi/ROADMAP.md §17ter'),
    Mechanism('durations', 'Durées lisibles',
              "UNE écriture d'une durée, deux jumelles qui rendent le même texte : l'HORLOGE « 1:35 », "
              "« 1:02:30 » (une durée de média, une position ; dixième ou milliseconde en option), "
              "les UNITÉS « 1 min 05 s » (un temps de traitement, une attente) et l'horodatage SRT "
              "(arrondi à la milliseconde, la forme qui a produit les références de la médiathèque). "
              "La valeur est TRONQUÉE, comme le lecteur. Né le 2026-11-19 (demande de Fabien) : une "
              "dizaine de réécritures (la plupart sans les heures), deux jumelles qui n'arrondissaient "
              "pas pareil, une seconde famille sans brique — toutes portées ; `MediaDurationMixin` donne "
              "`duration_display` à un élément qui porte `duration`. Garde : `tests_display_format` "
              "(jumelles côte à côte, SRT à l'octet, aucune durée écrite à la main)",
              'wama/common/utils/durations.py', 'docs/construction/ui/INSPECTOR_DETAIL_FIELDS.md',
              annexes=('wama/common/static/common/js/wama-durations.js',)),
    Mechanism('content_language', "Langue d'un contenu (écrit, parlé)",
              "La langue d'un TEXTE (`langid`, balises de section retirées, verdict peu sûr = "
              "inconnue — les paroles du composer, 2026-10-05) et celle d'un AUDIO (Whisper sur "
              "plusieurs passages — la langue d'un fichier proposée, le transcriber). Deux faces, "
              "une question : en quelle langue est ce contenu ? — jamais une heuristique d'app "
              "(celle du describer, morte, est retirée le jour même). L'audio passe par le contrat "
              "`language-identification` (`LanguageIdentificationBackend`, Whisper tiny servi par "
              "`WhisperLanguageBackend`, obtenu à la porte commune — 2026-11-06 : la sonde le "
              "chargeait elle-même)",
              'wama/common/utils/text_language.py', 'docs/construction/ia/WAMA_LLM.md',
              annexes=('wama/common/utils/spoken_language.py',
                       'wama/common/backends/language_identification_base.py',
                       'wama/common/backends/whisper_language_backend.py',
                       'wama/common/tests/tests_spoken_language.py')),
    Mechanism('asset_natures', "Natures d'assets de la médiathèque (A′)",
              "UNE déclaration par nature (`ASSET_NATURES` : libellé, catégorie ∈ MEDIA_CATEGORIES, "
              "extensions, icône, pivot, schéma d'attributs, `data_type` inter-mondes) dont "
              "`ASSET_TYPES`/`ALLOWED_EXTENSIONS`/`ASSET_TYPE_CATEGORY`/`TYPE_GROUPS` et les trois "
              "tables JS de la page DÉRIVENT ; `attributes` JSON sur SystemAsset/UserAsset "
              "normalisé au `save()` (alias de catégorie REFUSÉ, `resolve_asset_type` pour les "
              "puits qui ne disent qu'une catégorie) ; UNE porte de compatibilité `asset_accepts` "
              "à trois états. Précédent copié : `AIModel.capabilities` + CANONICAL_CAPABILITIES. "
              "Décision Fabien 2026-09-13 — ni colonnes ni table par nature, ni `tags`",
              'wama/media_library/natures.py', 'docs/construction/exploitation/MEDIA_STORAGE_TIERING.md §9',
              annexes=('wama/media_library/models.py',
                       'wama/media_library/tests/tests_natures.py',
                       # Une nature dont le fichier se FABRIQUE à l'ajout : la matière 3D (2026-12-28).
                       'wama/common/utils/material3d.py')),
    Mechanism('voice_refs', 'Voix de référence (médiathèque) et voix de clonage',
              "LA brique TTS des voix : `speaker_wav_for` (décidée par la CAPACITÉ du moteur, "
              "jamais par un nom de moteur, et qui TRANSMET la langue depuis le 2026-09-27), "
              "`resolve_speaker_wav` (sa_/ua_/cv_/nom d'avant), `default_voice_for_language` "
              "(« Voix par défaut » = la voix de référence de la LANGUE choisie, dans l'ordre "
              "du menu ; sans elle c'était un clip anglophone quelle que soit la langue), "
              "`describe_voice`, `voice_reference_groups` (optgroups dérivés d'une REQUÊTE sur "
              "`SystemAsset(voice)` + `attributes`), `ingest_voice_file` (le seul point d'entrée, "
              "ingest initial ET téléchargements). Les voix VIVENT en médiathèque depuis le "
              "2026-09-13 (28 versées, dossier `voice_references/` retiré) ; le service TTS "
              "ne résout plus rien. Quatre consommateurs : synthesizer, avatarizer, "
              "`voice_options` (menus), assistant. Depuis le 2026-10-28, les voix PROPRES d'un "
              "moteur (Phonon, Kokoro, Bark — `TTSBackend.VOICES`, portées par le catalogue) : un "
              "groupe par jeu de modèles qui les nomment (`engine_voice_groups`, `data-models`), "
              "jugées dans les DEUX sens par une règle commune du navigateur "
              "(`WamaModelCaps.voiceFits` : sous un modèle, ses voix ; une voix choisie grise les "
              "autres modèles, `WamaInputMatch.voiceSlot`), et portées au tirage « auto » "
              "(`voice_draw_constraint`, clé `voice` d'`options_resolution` — lancement et "
              "prévision) ; et la voix de l'ASSISTANT — modèle choisi ou tiré « auto », le plus "
              "rapide en temps réel sauf voix choisie (`assistant_voice`)",
              'wama/common/tts/voice_refs.py', 'docs/construction/exploitation/MEDIA_STORAGE_TIERING.md §9.4',
              annexes=('wama/common/utils/voice_options.py',
                       'wama/common/tts/assistant_voice.py',
                       'wama/common/tests/tests_voice_choice.py',
                       'wama/media_library/management/commands/ingest_voice_refs.py',
                       'wama/common/tests/tests_voice_refs.py')),
    Mechanism('tts_text', 'Le texte À DIRE (préparation avant vocalisation)',
              "`text_for_speech` (la chaîne, dans un ordre dont chaque place se justifie) et "
              "`make_audible` (la mise en forme visuelle traduite en respirations : puce de tête, "
              "point en fin de ligne non ponctuée, tiret d'incise → virgule, `/` → « ou »). "
              "⚠ Le domaine était écrit DEUX FOIS, sous le MÊME NOM de fonction : la vue de "
              "vocalisation avait les emojis, le Markdown et les respirations, "
              "`synthesizer/utils/text_extractor.py` avait les URL et les e-mails — donc le "
              "synthesizer, dont le métier est de lire un document à voix haute, lisait les listes "
              "d'un trait. Unifié le 2026-09-26 (demande de Fabien) ; le nom du synthesizer "
              "DÉLÈGUE, ses six appelants sont intacts. Consommateurs : la vue `kokoro_tts` (donc "
              "toute surface qui vocalise — accueil, volet, canaux) et le synthesizer. Depuis le "
              "2026-10-18 (défauts entendus, mesurés par aller-retour voix → transcription) : "
              "parenthèses dites en incises (`say_incises`), emphase courte en majuscules "
              "(`say_emphasis`), code en ligne dit, et "
              "`pause_segments` — où la voix respire, et combien : les réglages de pauses "
              "(déclarés une fois, `common/tts/constants.VOICE_PAUSE_SETTINGS`) de l'assistant et "
              "du synthesizer, posés pour TOUT moteur par leur contrat commun "
              "(`tts_base.TTSBackend.synthesize`). Le second nettoyage du navigateur est RETIRÉ. "
              "Depuis le 2026-10-27, le LEXIQUE de prononciation (`lexicon`) : le fichier système "
              "`common/tts/pronunciations.json` et les lignes d'un compte (registre "
              "`pronunciations`), qu'un moteur dit par l'orthographe (`respell_with_lexicon`, au "
              "contrat commun) ou par les phonèmes (`phonemes_with_lexicon`, Kokoro) — joint à la "
              "demande par `tts_via_service(user=)`, le service vocal n'ayant pas Django ; une "
              "entrée `exact_case` ne vaut que dans sa casse (les unités, « 8 Go », 2026-10-28)",
              'wama/common/utils/tts_text.py', 'docs/construction/ia/WAMA_LLM.md §1bis',
              annexes=('wama/common/tests/tests_tts_text.py',
                       'wama/synthesizer/utils/text_extractor.py',
                       'wama/common/backends/tts_base.py',
                       'wama/common/tests/tests_tts_backend_pauses.py',
                       'wama/common/tts/pronunciations.json',
                       'wama/common/services/user_pronunciations.py',
                       'wama/common/tests/tests_pronunciations.py'),
              symbol='text_for_speech'),
    Mechanism('test_media_isolation', 'Médias de test isolés',
              "Le runner de tests redirige `MEDIA_ROOT` vers `media_tests/run-<id>/` — dossier "
              "SŒUR de `media/`, jamais dedans (servi, sauvegardé, miré) ; les exécutions "
              "orphelines (vides ou > 24 h, teardown jamais joué) se balaient à l'entrée de la "
              "suivante. Le nocturne, lui, écrit chez les COMPTES DE TEST dans `media/` (serveur "
              "vivant) et se balaie par NOM (`wama_temoin_*`, dossier temporaire compris). "
              "Question Fabien 2026-09-13 : « on ne change rien pour ça ». Même raison pour le "
              "CORPUS de manifestes, versionné (2026-10-12) : le runner pose "
              "`MANIFEST_CORPUS_SYNC = False`, qui coupe la porte `manifests.corpus.follow` — "
              "une installation, une validation ou une désinstallation jouée en base de test ne "
              "réécrit ni ne retire jamais un fichier réel",
              'wama/common/runners.py', 'docs/construction/exploitation/MEDIA_STORAGE_TIERING.md §①bis',
              annexes=('wama/common/tests/tests_media_tests_hygiene.py',)),
    Mechanism('media_guard', 'Garde-fou des médias (processus)',
              "Posé par `CommonConfig.ready()` dans TOUT processus Django (gunicorn, Celery, "
              "commandes, scripts `django.setup()`, tests) : `shutil.rmtree` refuse, par "
              "`PermissionError` que `ignore_errors` n'avale pas, d'effacer la racine des médias "
              "lue au démarrage, `users/`, `media_library/` ou un dossier qui les contient. Né de "
              "la perte TOTALE du 2026-10-27 (un `setUp` qui effaçait `settings.MEDIA_ROOT`, lancé "
              "hors du lanceur de tests). Et la CAUSE : un test de Django refuse de démarrer hors "
              "de `manage.py test` — sur les vrais médias, la vraie base, ou dans un processus "
              "dont le cache et le broker Celery sont les vrais (`runtime_side`). Les pendants AST, "
              "dans les tests d'hygiène, interdisent de passer `MEDIA_ROOT` à un `rmtree`, "
              "d'importer `rmtree` par son nom et de jouer une suite hors de `manage.py test`",
              'wama/common/utils/media_guard.py', 'docs/construction/exploitation/MEDIA_STORAGE_TIERING.md §10',
              annexes=('wama/common/tests/tests_media_guard.py',)),
    Mechanism('video_utils', 'Utilitaires vidéo',
              "Extraction audio des vidéos + téléchargement YouTube/yt-dlp",
              'wama/common/utils/video_utils.py', ''),
    Mechanism('playback_copy', 'Copie de lecture des vidéos et des audios',
              "Une vidéo qu'une card porte et que le navigateur ne lit pas (conteneur, profil "
              "H.264, pixels — pas le seul nom du codec) reçoit, DÈS SON IMPORT et quelle que soit "
              "la voie, une copie de lecture H.264 servie par l'aperçu SEULEMENT ; l'original "
              "reste intact pour les traitements (2026-10-06, décision de Fabien). Rangée dans le "
              "dossier CACHÉ de l'utilisateur (`users/<id>/.preview/`), jamais à côté de "
              "l'original ni dans un dossier connecté ; balayée quand l'original part ; ni "
              "orpheline pour l'intégrité, ni dédupliquée, ni sauvegardée. Récepteur générique sur "
              "les champs fichier, tâche `common.make_playback_copy` (CPU), rattrapage "
              "`manage.py playback_copies`. Le verdict lit la sonde COMMUNE "
              "(`media_probe.probe_video_format`) ; l'écriture partage le geste de `ensure_h264`. "
              "2026-11-16 : une PAGE D'ÉDITION lit aussi la copie (`surface_views._media_url`) et, "
              "la trouvant absente, la DIT et la remet en file (`playback_state`, une fois par "
              "quart d'heure) ; la vidéo se charge d'elle-même quand la copie est prête. "
              "2026-11-18 : un AUDIO que le navigateur ne POSITIONNE pas juste (MP3 : jusqu'à "
              "771 ms ; AAC brut et Vorbis : ~23 ms) reçoit la sienne, AAC en M4A, par la même "
              "voie — formats déclarés une fois (`SEEK_INEXACT_AUDIO`, verdict `seekability` sur "
              "`media_probe.probe_audio_format`), déclaration tenue par le banc nocturne "
              "`common.audio_seek` (mesure dans Chromium) ; servie à tout lecteur "
              "(`playback_url`) : aperçu, pages, mixage des pistes ; même cycle que les vidéos, "
              "une copie manquante remise en file par la page qui l'ouvre — UNE décision pour "
              "l'import, le rattrapage et la page (`copy_verdict`)",
              'wama/common/utils/video_compat.py',
              'docs/construction/exploitation/MEDIA_STORAGE_TIERING.md',
              annexes=('wama/common/management/commands/playback_copies.py',
                       'wama/common/services/ui_smoke_audio_seek.py'),
              depends_on=('media_probe', 'preview')),
    Mechanism('media_marks', "Pistes automatiques d'un média (producteurs de marques)",
              "Ce qui se segmente tout seul dans un fichier média, rangé UNE fois par fichier et "
              "rendu à toute card qui l'emploie (2026-11-25, `ROUTE §10.7.14 ⑲`). Un PRODUCTEUR "
              "reste propre à son app : elle déclare sa fonction au catalogue (réglages typés, "
              "nœud du Studio) et l'inscrit ici (`register_producer` : la piste qu'il remplit, les "
              "natures qu'il analyse, son analyse `'module:fonction'`) — ce module n'en nomme "
              "aucun. 1ᵉʳ producteur : les PLANS d'une vidéo (`converter.shots`, filtre `scdet` de "
              "ffmpeg, aucune librairie de plus) ; la même porte recevra les parties d'un morceau, "
              "les silences d'un audio. Le rangement est le cycle des pics fins, écrit une fois "
              "(`derived_json.DerivedJson` : fichier dérivé au dossier caché, à jour tant qu'il "
              "est plus récent que l'original, une tâche par version du fichier — "
              "`common.make_media_marks`, file CPU —, « en file » et « échec » lus d'une marque de "
              "cache) ; un fichier par producteur, `<média>.<clé>.marks.json`, famille reconnue à "
              "sa fin par le balayage et l'audit (`video_compat.KEYED_SUFFIX`). La lecture est "
              "celle des marques : les pistes d'un fichier dites sur place (`media_tracks`), lues "
              "par le lecteur commun (`marks.read_tracks`, `outline`, `read_span`). D'autres "
              "réglages que ceux qui ont produit la piste la REMPLACENT (une piste, un jeu de "
              "réglages, gardé avec elle). La piste appartient au FICHIER : la coupe qu'une card "
              "en fait est une piste dérivée portée par son entrée. Un producteur À MODÈLE "
              "(2026-11-25, `§10.7.14 ㉑` — la structure d'un morceau, `composer.music_marks` : "
              "parties, mesures, tonalité, accords d'un audio) déclare en plus `analysis` (UNE "
              "passe remplit plusieurs pistes : un fichier par piste, une seule mise en file, une "
              "piste laissée vide prête et vide), `task` (la tâche de son app, sur sa file, qui "
              "amène le modèle par la route) et `on_demand` (l'analyse ne part que si sa piste est "
              "demandée par son nom, jamais en listant les pistes d'un fichier) ; et ce qu'un "
              "process de card a déjà calculé sur ce fichier s'y DÉPOSE (`deposit`) au lieu "
              "d'être jeté. L'EMPLOI (2026-11-26) : une card lit, avec les pistes que son app "
              "déclare, celles des fichiers médias qu'elle porte (`card_tracks`) — clé "
              "`<place>.<piste>`, la place étant le PORT qui garde le fichier (`port_fields`, "
              "colonne ou table commune des entrées), sinon le champ d'un résultat "
              "(`audio_output`) : deux audios d'une card ne se confondent pas ; rien n'est copié "
              "sur la card. L'ARRIVÉE (2026-11-26) : un fichier qu'une card range (entrée ou "
              "résultat) met ses analyses en file par le récepteur des copies de lecture "
              "(`schedule_on_arrival`) — toute règle, et les analyses à modèle que l'app demande "
              "(`Producer.apps`). La PRINCIPALE d'un fichier (`Track.main`, une par nature) : la "
              "face de l'aperçu qui le montre porte ses pistes (`face_marks`). Outils de "
              "l'assistant : `get_file_marks`, `get_item_marks`. La PAGE (2026-11-28) : la face "
              "nomme ses pistes sous les clés de la CARD (`card_face_marks` — celles du fichier "
              "montré et, sur la face qui montre l'axe de la card, celles que son app déclare, "
              "dites sans être lues), et la route `common:unified_marks` "
              "(`/common/marks/<surface>/<clé>/`, adressée et gardée comme l'aperçu) rend leurs "
              "lignes ALLÉGÉES par pages ou par fenêtre — le corps de l'outil de l'assistant "
              "(`marks_answer`), lu par la zone temporelle d'une card (`time_zone`). Les GESTES "
              "(2026-11-29) : ce qu'une card fait de la piste d'un de ses fichiers d'entrée — "
              "masquer, scinder, fusionner, étiqueter ; défaire le dernier (ou le dernier qui a "
              "touché UNE marque), tout retirer — se pose "
              "par `edit_card_track` (la liste d'après : `revised_edits`, par la porte des gestes "
              "de `marks` ; daté et signé), se range "
              "dans l'emploi du port (`port_fields`), et la piste se lit alors DÉRIVÉE, telle que "
              "la card la montre (`card_edits`) ; la piste du fichier n'est jamais modifiée. "
              "Outil `edit_item_marks`, route d'action `common:api_marks_edit`. La COUPE "
              "(2026-11-29) : ce qu'une card masque d'un fichier, toutes pistes confondues, se LIT "
              "de ses gestes (`cuts_of`, `card_cuts`, `card_cut` — rien ne se range) ; la face de "
              "l'aperçu, la piste relue et l'assistant la disent (`cut` : les plages masquées, et "
              "`received` — un traitement de l'app la reçoit, `cut_receiver`). EXTRAIRE des segments "
              "(2026-12-10 pour un, 2026-12-14 pour une sélection ou les segments actifs, `ROUTE "
              "§10.7.14 ⑳`, geste `extract` d'une piste qui le déclare) : une card NÉE qui pointe le "
              "même fichier et ne garde qu'eux — les autres HORS DE LA CARD (`marks.OUTSIDE` : "
              "masqués, ni comptés ni montrés), son historique figé à la naissance — FILLE sous la "
              "card quand l'app range des cards sous une autre (`extract_children`, "
              "`derived_cards.derive_cards(field=None)`, identité = les bornes), sinon UNITAIRE, "
              "seule dans son lot (`extract_segments`)",
              'wama/common/utils/media_marks.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              annexes=('wama/common/utils/derived_json.py',),
              depends_on=('marks', 'playback_copy', 'port_fields')),
    Mechanism('file_surveys', "Relevés de fond d'un fichier (contenu d'une base de données)",
              "Ce qu'on veut savoir du contenu d'un fichier et qui serait trop long à lire à la requête "
              "(2026-12-24, `WAMA_DATA_WORLD §11.8bis` point 2) : un monde DÉCLARE sa mesure et la ligne "
              "qu'une card en montre pour les fichiers de sa nature (`register_survey`), le commun la "
              "met en file quand une card reçoit le fichier (le récepteur des copies de lecture), la "
              "range par le cycle des faits dérivés (`derived_json`, `<fichier>.<clé>.survey.json`), la "
              "refait quand le fichier ou la forme de la mesure change, dit son échec, et l'efface avec "
              "l'original. 1ᵉʳ relevé : le contenu d'une base (`wama_data/survey.py` — attributs, flux, "
              "effectifs, bornes ; 11 s sur la base réelle de 2019, 0,1 s pour son inventaire). Montré "
              "par le volet d'une card et la fenêtre « Informations » d'un fichier ; l'assistant n'en "
              "reçoit que la ligne, jamais un attribut. À distinguer de `media_probe` (lu sur-le-champ) "
              "et de `media_marks` (des marques sur un axe)",
              'wama/common/utils/file_surveys.py', 'docs/construction/mondes/WAMA_DATA_WORLD.md §11.8bis',
              annexes=('wama_data/survey.py',),
              depends_on=('media_marks', 'playback_copy', 'data_import')),
    # Ajouté le 2026-11-29 (`ROUTE §10.7.14 ⑱`, marche ②fonc) : l'étape commune qui fait recevoir
    # à un traitement l'entrée telle que la card l'a coupée — écrite une fois, jamais par app.
    Mechanism('media_cut', "Coupe d'une entrée (le média tel que la card l'emploie)",
              "Ce qu'une card MASQUE d'un média sur la zone temporelle de son aperçu sort de son "
              "entrée. L'APERÇU le saute : la coupe est posée sur l'axe (`wama-axis.js`, "
              "`setCut` — une lecture qui ARRIVE dans une plage masquée passe de l'autre côté ; "
              "posée dedans, elle joue cette plage-là : on écoute ce qu'on a masqué en s'y "
              "plaçant). Le TRAITEMENT la reçoit là où un process le DÉCLARE "
              "(`ProcessSpec.cut_inputs` : des ports) : sa glu lit les plages GARDÉES du port "
              "par `ctx.kept_ranges(port)` (`task_skeleton`, `card_kept` ici) et les passe à son "
              "moteur, qui les taille dans SA commande (`cut_graph` : une entrée ffmpeg par plage, "
              "`trim` + `concat`, image et son ensemble, ses filtres à la suite dans le même "
              "graphe) — la coupe "
              "reste virtuelle, un seul encodage, l'avancement suivi sur la durée gardée. La "
              "coupe entre dans la "
              "photo du process (`process_pipeline.CUT_KEY` : la changer le périme), et la page "
              "dit si elle est reçue (`receives_cut`) ou seulement sautée par l'aperçu. Le "
              "fichier source n'est jamais modifié. Premier process : la conversion du Converter "
              "(elle exporte le média réagencé). ✅ 2026-12-01 : un moteur qui lit image par "
              "image prend les images gardées (`kept_frames`, à leur rang dans la source : la "
              "détection de l'anonymizer, YOLO compris) et le rendu commun n'écrit qu'elles "
              "(`video_render.render_video(kept=)` : le floutage, l'agrandissement vidéo) ; un "
              "moteur qui lit un tableau de son décode les plages bout à bout "
              "(`audio_decode.decode_kept`, l'amélioration audio) ; `kept_time` / `source_time` "
              "passent un temps d'un axe à l'autre, `source_ranges` / `kept_spans` un "
              "intervalle (les tours des locuteurs, la couverture de la parole). Même jour : la "
              "transcription (chaque plage comme un morceau, ses sondes sur l'axe gardé — "
              "`audio_decode.kept_window_decoder`), la description (ses deux extractions ffmpeg) "
              "et l'avatar (le son gardé écrit une fois pour un moteur qui ne lit qu'un fichier, "
              "`audio_decode.write_kept` ; la fréquence et les canaux d'origine, ou le refus, "
              "une seule fois pour tous les moteurs : `native_audio`). ✅ 2026-12-14, la "
              "coupe ORDONNÉE : une piste réordonnée donne l'ordre du montage "
              "(`catalog/marks.cut_order`, `ordered_kept` y range ce qui est gardé) — l'axe "
              "enchaîne les morceaux dans cet ordre (`setCut(hidden, montage)`) et le transport "
              "dit le temps du montage (`editedTime`, bascule « fichier entier ») ; `cut_graph` "
              "concatène dans l'ordre reçu, le rendu image par image remet ses morceaux dans "
              "l'ordre (`video_render._in_montage_order`). ✅ même jour, la MÉMOIRE VIVE de "
              "`cut_graph` : une entrée par plage au lieu d'un flux taillé N fois (1080p, deux "
              "plages : 0,5 Go au lieu de 4,2 sur 60 s et de 13 sur 180 s — la mémoire suit le "
              "nombre de plages, ~20 Mo chacune, plus la durée ; même sortie, mesurée — ROUTE "
              "⑳) ; la règle d'ouverture d'une plage vit une fois (`range_input`), la fenêtre "
              "d'`audio_decode.decode_window` l'emprunte. ✅ 2026-12-24 : sous `kept_frames`, la "
              "LECTURE commune `read_frames(capture, pick)` (seules les images choisies sont "
              "converties), que prend aussi une passe qui choisit ses images autrement — la passe "
              "SAM3 du cam_analyzer : fenêtres d'intersection, puis zones de reprise par ligne. "
              "⏳ la ligne de temps en temps du montage ; le double encodage du rendu réordonné ; "
              "une borne du nombre de plages ; la visionneuse",
              'wama/common/utils/media_cut.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              depends_on=('media_marks', 'task_skeleton', 'media_axis')),
    Mechanism('sound_sync', 'Synchroniser deux sons',
              "Où un enregistrement tombe dans un autre du même moment (une caméra et son son témoin, un "
              "enregistreur à côté) : `match_sounds(référence, autre)` sur deux fichiers, sons ou vidéos "
              "sonores (2026-12-31, décidé par Fabien le 2026-12-01). Des morceaux du plus court se cherchent "
              "dans l'autre par la courbe de leurs ATTAQUES (la montée d'énergie par bande : ni le volume ni "
              "le timbre d'un micro ne la changent, un clap y est un pic), puis de courtes fenêtres se calent "
              "sur la forme d'onde. Rend l'écart, la DÉRIVE des deux horloges et les points mesurés dans la "
              "forme d'`align_pulses` (`map_time`, `retime`, `speed_keys` la lisent telle quelle) — ou aucun "
              "écart, avec la raison : pas de moment commun, un son qui se répète, trop court. N'applique "
              "rien et ne modifie aucun instant (D10). Les fichiers se lisent sur l'axe de leur MÉDIA "
              "(`decode_window(on_axis=True)` : un son de vidéo parti en retard garde son retard). Mesuré sur "
              "des sons fabriqués, deux micros simulés : moins de 0,1 ms, ±120 millionièmes de dérive lus au "
              "dixième ; sous un bruit aussi fort que le son, 30 ms, et `fine` le dit. ⏳ aucun "
              "consommateur encore : l'écart à ranger sur l'EMPLOI du fichier (`WAMA_QUALITE` D-h), puis le "
              "Montage et l'assemblage d'une prise ; un essai sur deux vrais appareils",
              'wama/common/utils/sound_sync.py',
              'docs/construction/suivi/ROADMAP.md'),
    Mechanism('setting_tracks', 'Réglages dans le temps (images clés)',
              "Un réglage d'une card peut VARIER dans le temps : sa piste d'IMAGES CLÉS (2026-12-06, "
              "idée de Fabien du 2026-12-05). Une image clé porte une valeur à un instant du média "
              "SOURCE, la FORME du passage vers la suivante — `hold` (tenu), `linear`, `ease`, "
              "`ease_in`, `ease_out`, `ease_in_out` (les Bézier nommées de CSS), `bezier` (poignées "
              "libres), `smooth` (lisse sans dépassement, PCHIP — l'« Auto Clamped » de Blender) — et "
              "son ORIGINE (`add` posée à la main — l'origine d'une marque ajoutée, `marks.ADDED` —, "
              "automatique, Touch / Latch / Write — `WRITE_PASS_MODES`, que le transcriber y lit —, "
              "contrôleur ; `with_auto` réécrit les seules automatiques) : une piste de MARQUES "
              "(`marks_tracks`, lue par `marks.read_tracks`). La valeur à l'instant t (`value_at`) ou par TRANCHES "
              "(`slices`), et son jumeau navigateur `WamaSettingTrack.valueAt` sur n'importe quel axe. "
              "Proposée seulement si les DEUX moitiés le déclarent : le schéma (`Param.over_time`) et "
              "le process qui l'honore (`ProcessSpec.over_time` : 'frame' ou 'slices') — "
              "`services/setting_tracks.trackable`, et pour une card les process de son DOMAINE ; "
              "chaque valeur passe la porte des réglages reçus (`refuse_unreadable`). Rangée dans la "
              "table commune `SettingTrack` "
              "(adressée comme les lignes d'exécution, lue pour une page en une requête, recopiée à "
              "la duplication, retirée avec la card et par le balayage des orphelins, gardée, montrée "
              "et rendue par les VERSIONS de la card), photographiée "
              "par le process (`process_pipeline.TRACKS_KEY`), lue par la glu (`ctx.setting_at`, "
              "`ctx.setting_slices`). Premier lecteur : l'intensité du flou de l'Anonymizer, image par "
              "image. Écrite par la route `common:api_setting_tracks` et les outils "
              "`list_setting_tracks` / `set_setting_track`. À L'ÉCRAN (marche 2, le même jour) : "
              "une piste par réglage qui peut varier, ses gestes (`KEY_GESTURES` : poser, retirer, "
              "amener, valeur et forme) rangés SUR PLACE par la route d'action des marques "
              "(`media_marks.edit_card_track` → `edit_track`, le moteur des marques sur les images "
              "clés) ; la zone temporelle de l'aperçu et la ligne de temps commune en dessinent la "
              "COURBE et en posent les gestes ; sur la page d'édition, la brique des réglages porte un "
              "chronomètre par réglage et son champ suit la courbe. ENREGISTRÉE pendant la lecture "
              "(marche 3, 2026-12-07) dans les modes Touch / Latch / Write de `WamaWriteModes` "
              "(`wama-write-modes.js`, la conduite sortie de l'écriture du transcriber, que les deux "
              "briques empruntent) : une passe remplace la courbe dans sa plage (`write_pass`, geste "
              "`write` de la même route) et `with_auto` ne la réécrit plus. L'AUTOMATION (2026-12-07, "
              "décisions de Fabien) : chaque piste a un MODE (`AUTOMATION_MODES` — `off` garde la "
              "courbe mais rien ne la lit, ni process ni axe ; `read`, Touch, Latch, Write) et un "
              "HISTORIQUE (une base, `SettingTrack.history['base']`, et des gestes REJOUÉS — `undo` / "
              "`redo`, le DÉCALAGE d'une plage ou de toute la piste, `offset` ; depuis le 2026-12-09 "
              "les gestes vivent dans l'historique de la CARD, `card_history`), et une nouvelle passe "
              "automatique remplace la base sous les gestes de la main (`set_auto`). La VITESSE DE "
              "LECTURE commune (`playback_param`, honorée par l'axe, `PLAYBACK`) s'offre à toute card "
              "dont un fichier d'ENTRÉE est une vidéo ou un son (`plays`) ; ses MODES sont pilotés par "
              "le TRANSPORT (2026-12-10, `WamaTimeZone.speedDriver`, `axis.setSpeedTrack(…, mode)`) : "
              "en Lecture la courbe MÈNE et toucher la vitesse du transport la passe en Off (la "
              "consigne s'applique, la courbe en transparence) ; `offset` (`PLAYBACK_MODES`, propre à "
              "la vitesse) la multiplie par la consigne ; Touch / Latch / Write y écrivent la vitesse "
              "du transport. COPIER / COLLER une automation (2026-12-13, décisions de Fabien) : "
              "`excerpt` (toute la piste ou la courbe exacte d'une plage), `paste` (remplace de "
              "l'instant à l'instant + la durée copiée), `rescaled` (« proportion des plages » d'un "
              "réglage à un autre) ; la copie par la route des marques (`clip=1`, `clip_of`), le "
              "collage par le geste `paste` de l'historique ; à l'écran, deux boutons par piste, un "
              "geste de la card et des raccourcis, la copie gardée par le presse-papier COMMUN "
              "(`wama-clipboard.js`, une copie par nature). ⏳ les contrôleurs, la piste d'un lot",
              'wama/common/utils/setting_tracks.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              annexes=('wama/common/services/setting_tracks.py',
                       'wama/common/static/common/js/wama-setting-track.js',
                       'wama/common/static/common/js/wama-clipboard.js',
                       'wama/common/static/common/js/wama-write-modes.js',
                       'wama/common/static/common/js/surfaces/brick-item-settings.js'),
              depends_on=('process_pipeline', 'process_runs', 'task_skeleton', 'marks',
                          'item_revisions', 'media_marks', 'time_zone', 'param_schema')),
    Mechanism('card_history', "Historique d'une card (ses gestes, défaire / rétablir)",
              "`card.version.historique` (`WAMA_COLLABORATION §7.0bis`, décisions de Fabien du "
              "2026-12-08/09) : UNE liste de gestes par card et par version (table `CardGesture`), "
              "dans l'ordre du temps, quel que soit le lieu du geste (aperçu, page d'édition, Direct, "
              "assistant) — chaque geste garde sa CIBLE (une piste) et son LIEU. Défaire ne retire rien "
              "(le geste passe à `undone`, rétablir le refait) ; seul un geste NEUF sur la même cible "
              "efface ce qu'on y avait défait. Défaire / rétablir sur toute la card (Ctrl+Z / Ctrl+Y) "
              "ou sur UNE piste (son dernier geste : les pistes sont indépendantes), par un, par N ou "
              "tous ; le geste d'un autre compte (collaboration) se confirme. L'état EFFECTIF reste où "
              "ses lecteurs le lisent, reconstruit depuis la base de la cible et ses gestes faits : "
              "pistes de réglage (`setting_tracks.rebuild`) et pistes des fichiers d'entrée "
              "(`media_marks.rebuild_card_track` ; les gestes rangés hors historique y entrent, "
              "`_adopt`). Suit la duplication, part avec la card et le balayage des orphelins. Route "
              "`common:api_card_history`, outils `get_item_history` / `undo_item_gestures`. Ce ne sont "
              "PAS les versions (`item_revisions`). L'historique GLISSE, il ne bloque jamais (Fabien, "
              "2026-12-09) : au-delà de `LIMIT` (1000) gestes faits sur une cible, les plus anciens se "
              "FIGENT (`frozen` : appliqués, listés, plus défaits — `freeze_oldest`) ; une piste de "
              "réglage les fond dans sa base (`drop_oldest`). À l'écran : ↶ ↷ ⋯ au bout de chaque ligne "
              "de la zone de temps, « Tout défaire / Tout rétablir » sur la card (icônes déclarées une "
              "fois, `wama-timeline.js` `HISTORY_ICONS`). Les PAGES D'ÉDITION y rangent chaque "
              "enregistrement (2026-12-10, cible `edit:<champ>`, sa DIFFÉRENCE — `text_patch` —, "
              "écrit et défait par la même écriture, `surface_views.write_edited`) ; leur pile ne "
              "garde que le non-enregistré, puis Ctrl+Z passe à la card (`WamaHistory` `beyond`). "
              "UNE LISTE PAR VERSION (2026-12-12) : garder une version en copie l'historique de ce "
              "qu'elle garde (`keep` — pistes de réglage et champs édités, `carried`), la reprendre "
              "le rend (`take`, sur la base gardée de chaque piste), la supprimer l'efface (`forget`). "
              "La RELANCE prévient (2026-12-12) : la page demande ce qu'elle régénère "
              "(`regenerated` — les sorties des process que le lanceur jouera, `steps_to_run`, et "
              "celles qu'un process relancé seul périme en aval) et un oui FIGE ces gestes (`settle`) "
              "avant de relancer (`queue-actions.js`) ; une relance passée sans la question laisse "
              "l'historique GLISSER : le pas suivant fige les gestes d'un champ réécrit depuis "
              "(`_settle_rewritten`). ⏳ l'interrupteur des versions, la migration des enregistrements "
              "« Versions » (étape 5), les champs de donnée qu'un process réécrit (non déclarés)",
              'wama/common/services/card_history.py',
              'docs/construction/exploitation/WAMA_COLLABORATION.md',
              # `surface_views.py` (surfaces), `wama-history.js` (history) et `queue-actions.js`
              # (queue_front) ont leur propriétaire : la relation se déclare (`OneFileOneOwnerTest`,
              # règle du 2026-09-15).
              annexes=('wama/common/history_views.py',),
              depends_on=('setting_tracks', 'media_marks', 'process_runs', 'surfaces', 'history',
                          'queue_front')),
    Mechanism('setting_changes', "Réglage changé : dit, daté, signé, défait",
              "Un réglage changé est un geste de l'historique de la card (`card_history`, cible `settings`) : avant → "
              "après, qui, quand, où — rangé par l'écrivain commun des réglages, quel que soit l'écran. Trois lectures : "
              "l'historique (`said`), l'étape périmée (`causes_of`), la page « Partages » (`changes_by_others`)",
              'wama/common/services/setting_changes.py',
              'docs/construction/exploitation/WAMA_COLLABORATION.md',
              depends_on=('card_history', 'process_pipeline', 'param_schema')),
    Mechanism('settings_order', "Réglages rangés dans l'ordre de leur envoi",
              "Chaque envoi d'un volet porte son rang dans la page (`WamaApp.sendLine`) ; `in_order` écarte celui qu'un "
              "plus récent a dépassé (page quittée derrière un serveur lent). Posé par les fabriques communes "
              "(élément, lot, compte) et sur les routes de la disposition, jamais par une app. Un pas d'historique passe derrière eux (`WamaApp.stepHistory`)",
              'wama/common/utils/settings_order.py', 'docs/construction/ui/CARD_DESIGN.md',
              depends_on=('cache_entry_writer', 'app_base_js')),
    Mechanism('card_activity', 'Card désactivée (active / inactive dans ce qui la contient)',
              "Une card DÉSACTIVÉE reste à sa place avec ses réglages et ses fichiers ; ce que sa "
              "card source COMPOSE se fait sans elle, la réactiver la rend (2026-12-01, décision "
              "de Fabien : « on a qu'à la désactiver »). UNE vérité (revue le 2026-12-02, « un "
              "alignement complet ») : le process qui compose les cards dérivées NOMME le réglage de "
              "la source qui dit les parties laissées de côté (`ProcessSpec.composes_derived`, "
              "« Pistes à retirer » pour la refusion du composer) — réglable d'avance comme tout "
              "réglage (volet, ⚙, lot, Studio, assistant), ÉCRIT par le geste « Désactiver / "
              "Réactiver » du menu « … » d'une card dérivée (`wama-card-menu.js`, route "
              "`common:api_card_active`, outil `set_card_active` — par l'écrivain de réglages "
              "déclaré, `write_element_settings`, et il faut pouvoir modifier la card source), LU "
              "sur la card ; il périme le process comme tout réglage surveillé. UNE découpe de la "
              "liste tapée et UNE règle de nom (`derived_cards.part_names`, `names_part` : le rôle "
              "ou le libellé, sans la casse), lues aussi par la glu qui compose. La première forme (une table `InactiveCard`, "
              "seconde vérité, née après les cards) est retirée. GÉNÉRALISÉ le 2026-12-20 (Fabien : "
              "« partout et pour toutes les cards, même imbriquées », l'activation PORTÉE PAR LE "
              "LOT) : une card qui n'est pas une partie composée a pour contenant son LOT, qui "
              "retient ses membres désactivés (`BatchActivity`, adressée comme `BatchSettings` — "
              "UNE vérité par card : la source si elle compose, sinon le lot) ; ce qui suit une "
              "source désactivée dépend de sa NATURE (Fabien, 2026-12-24, `role_kind`) : une "
              "variation et une partie la suivent, un EXTRAIT garde son état — et le geste dit "
              "combien restent actifs (`active_extracts`) ; un lancement dont toutes les cards "
              "sont désactivées ne lance rien et le dit (`nothing_to_launch`) ; « Tout lancer » et le ▶ du lot sautent les "
              "désactivées (`active_only`), comme le plan et les cycles du lot ; gestes de "
              "sélection « Désactiver (N) », « Réactiver (N) », « Activer seulement la sélection » "
              "(`set_many`, `keep_only` : les autres cards du MÊME contenant) — jamais l'effet de "
              "bord d'un autre geste. Revérification du 2026-12-20 : le ▶ d'une étape sur un lot "
              "et la répétition d'un lot sautent aussi les désactivées ; l'état d'un lot part avec "
              "lui quel que soit le déclencheur (`BatchMixin.delete`) ; la file le lit en masse "
              "(`batch_common.prefetch_batches`) ; l'assistant le LIT (`list_my_items`, `active`). "
              "⏳ les calques (la composition d'un lot), l'export d'un lot, une card hors de tout "
              "lot (refus nommé)",
              'wama/common/services/card_activity.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              depends_on=('derived_cards', 'process_pipeline', 'tool_api')),
    Mechanism('card_inputs', "Fichiers d'une card existante (voir, remplacer, ajouter, retirer)",
              "Changer le FICHIER d'une card sans en refaire une autre (2026-12-31, décisions de Fabien des "
              "26/11 et 29/12). Contrat : une card dont on remplace le fichier est, à ses réglages près, celle "
              "qui serait née avec lui — même porte (`media_paths.received_port`), même rangement "
              "(`port_fields`), même lecture (`source_ingest.learn_file_facts` et le `derive` de l'app). Jamais "
              "sous un traitement ; le résultat reste lisible et les étapes qui lisaient l'ancien fichier se "
              "périment (elles le SURVEILLENT) ; versions activées, il est d'abord gardé ; ce que les étapes en "
              "avaient tiré et ce qui le décrivait (sa référence) quittent la card, dits, libérés et jamais effacés, "
              "tenus par les versions et par la card dont on a fait un double ; l'ancien fichier est "
              "libéré ; les variations suivent leur source ; une card née d'une autre le tient d'elle ; un fichier "
              "d'une autre nature que son lot est refusé et proposé en nouvelle card. Dans la page : "
              "l'onglet « Éléments d'entrée » de la card. Un lot sans source montre un fichier par card "
              "(`lot_inputs`) : en ajouter fait une card du lot, en retirer supprime la sienne. Routes "
              "`common:api_card_inputs` et `common:api_lot_inputs`, outils `get_item_files`, `change_item_files` et `add_file_to_batch`",
              'wama/common/services/card_inputs.py', 'docs/construction/ui/CARD_DESIGN.md',
              annexes=('wama/common/input_views.py', 'wama/common/services/lot_inputs.py',
                       'wama/common/static/common/js/wama-card-inputs.js'),
              depends_on=('derived_cards', 'process_pipeline', 'item_revisions', 'tool_api')),
    Mechanism('binders', 'Classeurs (ranger des éléments sans les déplacer)',
              "Un classeur RANGE, un lot TRAITE (décisions de Fabien, 2026-12-21 et 2026-12-24). "
              "Classer n'écrit qu'un LIEN (`BinderEntry` : famille, nature, clé en texte) : un "
              "élément peut être dans plusieurs classeurs, l'en retirer ou supprimer le classeur ne "
              "le supprime pas. PARTAGER un classeur (`binder_sharing`, 2026-12-26) est le partage de tout "
              "WAMA appliqué à ce qu'il contient : même fenêtre, portées, modes, consentement et accord au "
              "retrait ; chaque droit donné par lui porte ce classeur (`ObjectGrant.through_binder`), ce "
              "qui y entre ensuite suit, ce qui en sort est repris. Un classeur se range dans un "
              "autre par la même table (jamais de cycle, `move`). Ce qui se classe se DÉRIVE "
              "(`filing_family`) : toute surface de file (card et lot) et tout registre qui "
              "déclare `share_modes` ; les médias ont déjà leurs dossiers. La lecture passe par la "
              "visibilité de chaque famille (`resolve`). Le FILTRE d'une file ne restreint que "
              "l'affichage, la page passe devant le compte (`current_filter`). Page « Mes "
              "classeurs », « Classer dans… » des cards, lots, sélections et lignes de registre, "
              "pastille, arbre du volet gauche (`wama-binders.js`) ; outils `list_my_binders`, `list_binder_kinds`, "
              "`read_binder`, `manage_my_binder`, `file_in_binder`, `filter_by_binder`, `launch_binder`. "
              "Son TYPE (`binder_kinds` : libre, projet, expérimentation) est déclaré une fois et ne "
              "change que la FICHE, relue à chaque affichage ; un projet naît de là, à son auteur "
              "(`services/projects.py`). « TOUT LANCER » (`binder_launch`, 2026-12-26) est un raccourci : chaque "
              "file lance SES cards par `item_views.start_queue`, borné à ce que le classeur contient ; le menu "
              "compte avant, refaire une card réussie se demande, ce qui ne part pas est dit.",
              'wama/common/services/binders.py',
              'docs/construction/exploitation/WAMA_COLLABORATION.md',
              annexes=('wama/common/binder_views.py',
                       'wama/common/services/binder_kinds.py',
                       'wama/common/services/binder_sharing.py',
                       'wama/common/services/binder_launch.py',
                       'wama/common/services/projects.py',
                       'wama/common/static/common/js/wama-binders.js'),
              depends_on=('tool_api',), symbol='binders'),
    Mechanism('media_paths', 'Chemins média',
              "Emplacements canoniques des entrées/sorties par app et par utilisateur "
              "(`app_media_dir` : `users/<uid>/<app>/input|output`). ⭐ Depuis le 2026-09-23 la "
              "brique décide aussi POINTER ou COPIER (`reference_or_copy`, décision de Fabien, "
              "cible annoncée le 12/09) : une source déjà sous `users/<uid>/` du MÊME utilisateur "
              "est désignée telle quelle — un `FileField` est déjà un pointeur, l'aperçu commun "
              "sert `/media/<chemin stocké>` — tandis qu'un dépôt depuis le poste, un dossier "
              "connecté (hors `MEDIA_ROOT`, et un traitement ne lit pas un disque réseau), une URL "
              "ou l'arbre d'AUTRUI se copient. ⚠ Une app qui lit ses entrées PAR DOSSIER "
              "(cam_analyzer, RTMaps) garde la copie, et son site le dit. ⭐ Depuis le "
              "2026-09-28 : un asset SYSTÈME actif se pointe aussi, `readable_by` est LA règle "
              "de ce qu'un utilisateur peut désigner, et `received_inputs` est ce qu'une vue "
              "d'upload REÇOIT — un fichier téléversé ou DÉSIGNÉ (`<champ>__designated` : "
              "médiathèque, arbre), par la même vue, avec l'état du volet ; `designate` est la "
              "même désignation pour les outils de l'assistant (`tool_api.add_to_*`). ⭐ Depuis "
              "le 2026-09-29 : un asset de médiathèque PARTAGÉ (labo, projet, public) est "
              "désignable et POINTÉ par les personnes concernées — même règle de visibilité que "
              "la liste (`scoping.listable_by`), le compte anonyme n'en hérite pas. Depuis le "
              "2026-10-20 : `check_designation`, les gardes de `designate` sans pointer ni copier "
              "— pour qui RETIENT une désignation avant qu'une app la reçoive (card d'entrée du "
              "Studio) ; depuis le 2026-10-22, `designated_file`, le fichier DISQUE de la "
              "désignation (dossier connecté compris) pour qui la LIT sans la recevoir (lot, « Jeu "
              "de données » et Sortie du Studio : `MEDIA_ROOT/<chemin>` manquait un montage)",
              'wama/common/utils/media_paths.py',
              'docs/construction/exploitation/MEDIA_STORAGE_TIERING.md'),
    Mechanism('scoped_visibility', 'Visibilité et portée',
              "Privé / unité / public : filtrage des lectures, mutations inchangées. Depuis le "
              "2026-10-18 (`ROADMAP §29` étape 3), les éléments d'un CATALOGUE aussi : "
              "`catalogue_visible_q` (système et publics pour tous, les siens, sa portée ; tout "
              "pour l'admin), dont le premier porteur est `AIModel` — la provenance naît au geste "
              "d'installation, et `accessible(user, 'model', clé)` la lit sur la ligne. Depuis le "
              "2026-10-19 (étape 4) : `UserFunction` par le même filtre, une fonction du CODE par "
              "l'app qui la porte (`Registry.element_app`, `function_catalog.accessible_specs`), "
              "et `StudioPipeline` porté comme une card (`listable_by`, `owned_or_404`). Depuis "
              "le 2026-12-08, leurs gestes d'auteur (partager, retirer) passent par le geste commun "
              "(`registry_gestures`) : `services/user_functions` et `studio/services/user_pipelines`",
              'wama/common/models.py', 'docs/construction/exploitation/PROFILES_PERMISSIONS.md',
              symbol='ScopedVisibility',
              annexes=('wama/common/services/user_functions.py',
                       'wama/studio/services/user_pipelines.py',
                       'wama/studio/services/designations.py',
                       'wama/model_manager/tests/tests_model_provenance.py',
                       'wama/common/tests/tests_function_provenance.py',
                       'wama/common/tests/tests_pipeline_provenance.py')),
    Mechanism('org_sync', "Arbre organisationnel depuis l'annuaire",
              "ou=structures (SUPANN) → OrgUnit + parents ; peuple ce dont dépend le partage "
              "par unité (RAG labo, médiathèque). Lecture seule côté LDAP, idempotente",
              'wama/accounts/management/commands/sync_org_units.py',
              # ⚠ Pointait sur un souvenir d'agent (`reference_ldap_supann_orgunit`) : un
              # pointeur que personne lisant le dépôt ne peut suivre. Le document du domaine
              # est celui-là — `scoped_visibility`, l'autre moitié du mécanisme, l'y désigne déjà.
              'docs/construction/exploitation/PROFILES_PERMISSIONS.md',
              # `annexes` : la remontée d'attributs au PROFIL est l'autre moitié — elle marchait
              # déjà (signaux au login) ; c'est l'ARBRE qui manquait, d'où le domicile ici.
              annexes=('wama/accounts/ldap.py',)),
    Mechanism('directory_accounts', "Annuaire lu par unité et comptes pré-inscrits",
              "Retrouve les personnes d'une unité de l'annuaire, avec l'état de leur compte "
              "(sans compte, ou l'état lu par `moderation.account_states` : actif, pré-inscrit, "
              "en attente, désactivé, fermé et qui demande à revenir), et PRÉ-INSCRIT celles qui n'en ont pas : compte inactif, "
              "sans mot de passe local ni rôle, créé par le moteur de connexion lui-même — un "
              "administrateur peut l'activer avant la première venue. Lecture seule côté "
              "annuaire, liste FERMÉE d'attributs, le minimum sur le compte (identité, unité "
              "principale), personne de prévenu ; la liaison est aussi celle de `org_sync`. "
              "Une lecture (`lookup`) et une borne par passage pour ses trois surfaces : la "
              "commande `preregister_accounts` (sans effet sans `--apply`), la page des "
              "utilisateurs (« Importer depuis l'annuaire », « Activer la sélection ») et "
              "l'assistant (`list_directory_accounts`, `preregister_accounts`, `activate_accounts`). "
              "`reconcile` et la tâche quotidienne `common.reconcile_directory_accounts` disent aux "
              "administrateurs les arrivées des unités suivies et les départs, sans rien créer",
              'wama/accounts/directory.py',
              'docs/construction/exploitation/PROFILES_PERMISSIONS.md',
              annexes=('wama/accounts/management/commands/preregister_accounts.py',
                       'wama/accounts/moderation.py',
                       'wama/accounts/tests/tests_directory.py'),
              depends_on=('org_sync',)),
    Mechanism('account_closure', "Suppression d'un compte, avec ses choix",
              "Vide un compte par les gestes d'un élément, jamais par la cascade de la base : ce qu'il a "
              "partagé change de propriétaire (la décision de `card_transfer`, celle de la purge), le reste "
              "est EXAMINÉ par un administrateur ou un responsable de l'unité (`closure_review` : une page, une "
              "card par élément à garder ou rejeter, rien ne bouge avant), transféré à une personne ou supprimé, ce que personne ne peut reprendre attend le choix "
              "exprès d'un administrateur, ses fichiers partent sauf ceux qu'un autre compte emploie. En deux "
              "temps : fermé aussitôt, supprimé quand plus rien n'attend de réponse (`advance`, rejouable, "
              "repris chaque nuit). `element_models` lit les déclarations : une app neuve y entre seule. "
              "Page des utilisateurs, et l'assistant (`get_account_contents`, `delete_account`, `list_account_review`, "
              "`decide_account_review`)",
              'wama/accounts/closure.py',
              'docs/construction/exploitation/WAMA_COLLABORATION.md',
              annexes=('wama/accounts/closure_review.py',
                       'wama/accounts/static/accounts/js/account-closure.js',
                       'wama/accounts/static/accounts/js/account-review.js',
                       'wama/accounts/tests/tests_closure.py')),
    Mechanism('directory_consent', "Données d'annuaire choisies par la personne, rôle demandé",
              "Ce que l'annuaire propose d'ajouter à un profil (unité — la principale, la seule "
              "appartenance que WAMA lise —, établissement, qualité : `DIRECTORY_DATA`) se "
              "choisit AVEC la personne : le minimum "
              "à la création du compte, puis une pastille par donnée au panneau d'accueil de la "
              "première connexion et sur le profil. `writable` est la règle que la connexion "
              "applique (ajoutée = rafraîchie, retirée = effacée et ne revient pas, sans choix = "
              "rien de neuf) ; une valeur vient toujours de l'annuaire, jamais du navigateur. "
              "Un rôle métier se DEMANDE (`role_requests`, ligne `AccessGrant` de famille "
              "`role`, page et réponse communes aux demandes d'accès) ; le droit reste le groupe "
              "`role:<clé>`. Outils : `get_my_directory_data`, `set_my_directory_data`, "
              "`request_role`, `list_role_requests`, `decide_pending`",
              'wama/accounts/directory_consent.py',
              'docs/construction/exploitation/PROFILES_PERMISSIONS.md',
              annexes=('wama/accounts/role_requests.py',
                       'wama/accounts/static/accounts/js/directory-consent.js',
                       'wama/accounts/tests/tests_directory_consent.py')),
    Mechanism('welcome', "Accueil d'un nouvel utilisateur",
              "La fenêtre à étapes de la première connexion : une étape = une entrée de `STEPS` et son "
              "gabarit (présentation, données d'annuaire, applications, préférences). Elle ne garde aucun "
              "réglage : chaque étape montre un contrôle existant (demande de métier, abonnement au menu, "
              "jumeaux des contrôles du profil par `data-mirror`). Deux états distincts — la présentation "
              "(`waiting`, posée par `greet` avant la toute première connexion d'une personne, levée par "
              "`dismiss`) et la question des données d'annuaire, à laquelle passer ne répond pas ; se "
              "rouvre depuis « Mon profil »",
              'wama/accounts/welcome.py',
              'docs/construction/exploitation/PROFILES_PERMISSIONS.md',
              annexes=('wama/accounts/static/accounts/js/welcome.js',),
              depends_on=('directory_consent',)),
    # Rattaché le 2026-08-27 : c'est le POINT UNIQUE DE DÉCISION de l'accès aux apps (tier ×
    # rôles), et il n'était sur aucune carte. Son absence s'est payée — la fermeture du compte de
    # service `anonymous` avait été faite à la main sur la base vivante, donc défaite par toute
    # réinstallation, faute d'un endroit où l'invariant soit déclaré.
    Mechanism('app_access', "Accès aux éléments (apps aujourd'hui)",
              "Décide seul qui voit quel élément, sur DEUX axes qui se cumulent : le TIER du compte "
              "(anonymous < utilisateur < developpeur < admin, tranche en premier) et les RÔLES "
              "métier (groupes `role:*`, intersection avec la politique de l'app). Le compte de "
              "service `anonymous` y est FERMÉ par code, pas par état de base. Signature GÉNÉRALE "
              "depuis S2 — accessible(user, kind, element_id) : chaque FAMILLE d'élément déclare "
              "dans KIND_DECISION qui décide pour elle, un kind inconnu LÈVE, et une décision "
              "unique ne garde que ce que ses POINTS D'APPLICATION lisent réellement (§8.9). "
              "Un outil gardé est une PAGE (card ou `register_surface`) ou, depuis le 2026-10-13, "
              "un OUTIL SANS PAGE (`register_pageless_tool` : gestionnaire de fichiers, "
              "assistant — routes résolues comme celles de toute app, l'assistant gardé aussi dans "
              "`conversation_turn`). `access_cases()` énumère tous les cas pour la présentation ; "
              "depuis le 2026-10-20, la CONSTELLATION des utilisateurs (`accounts/constellation.py`) "
              "montre ces décisions compte par compte, avec unités, projets, partages, apports et "
              "activité — page admin, intégrée à la présentation, jouée chaque nuit "
              "(`accounts.constellation.ui`) ; les deux vues montrent les mêmes outils "
              "(`presented_apps`). Depuis le 2026-11-02, le BAC À SABLE a UNE règle (un "
              "administrateur toutes ses apps, un développeur les siennes et celles qu'on lui "
              "OUVRE, un utilisateur simple aucune) et la 1ʳᵉ ligne d'`AccessGrant` (S3). Depuis le "
              "2026-12-30, une app se PARTAGE avec tout compte, dans les trois modes des cards : le "
              "partage surcharge les droits, pour cette app seule (`accounts/app_access.py`, "
              "`WAMA_COLLABORATION §3bis.5`) ; une app PUBLIÉE s'ouvre par le même chemin "
              "(`services/published_apps.py`). Ce qui reste à DEMANDER, métier ou app, se lit en un point "
              "(`accounts/access_options.py`) et se demande d'une fenêtre, où qu'on soit (`wama-access.js`, 2026-12-28)",
              'wama/accounts/permissions.py', 'docs/construction/exploitation/PROFILES_PERMISSIONS.md',
              annexes=('wama/accounts/tests/tests_anonymous_closure.py', 'wama/accounts/tests/tests_access_points.py',
                       'wama/accounts/constellation.py', 'wama/common/services/ui_smoke_accounts.py',
                       'wama/accounts/app_access.py', 'wama/accounts/tests/tests_app_access.py',
                       'wama/common/services/published_apps.py', 'wama/common/published_views.py',
                       'wama/common/tests/tests_published_apps.py', 'wama/common/services/ui_smoke_shares.py',
                       'wama/accounts/access_options.py', 'wama/common/static/common/js/wama-access.js'),
              symbol='accessible'),
    # Ajouté le 2026-10-21 (GO de Fabien : « une brique commune réutilisable pour différents
    # registres »). La constellation des utilisateurs en fut extraite, sans changement visible.
    Mechanism('proximity_scenes', "Scènes de proximité (constellations 3D)",
              "Une scène DÉCLARE ce qu'elle montre — couches, facteurs de distance pondérés "
              "(relationnel, catégoriel, numérique), sortes de groupes, mesures, textes — et UNE "
              "brique la monte : nœuds, sphères de verre qui enveloppent leurs membres, liens "
              "animés, volet de détail, curseurs, mode intégré. Déclarée par son domaine dans le "
              "`ready()` de son app ; une scène qui projette un registre (`registry`) donne à la "
              "page de ce registre son bouton « Constellation » (`scene_button`). Scènes : les "
              "utilisateurs (premier consommateur, son adresse gardée), les licences, les modèles, et au niveau "
              "MÉTA « Ce qui entre dans WAMA » (`entry_scene` : chaque famille, jusqu'à quel niveau elle se "
              "partage, ce qui la protège, ce qui lui manque ; offerte par la page de chaque registre) ; "
              "une scène de la page commune est jouée chaque nuit (`common.scene.<clé>.ui`). La "
              "légende filtre ; les MAINS pilotent toute scène à la webcam — interface GLOBALE de "
              "la barre du haut (pointeur et pincement universels, ce qu'une page déclare en cible), "
              "MediaPipe dans le navigateur, modèle des gestes installé par la route",
              'wama/common/scenes.py', 'docs/construction/ui/WAMA_SCENES_3D.md',
              annexes=('wama/common/static/common/js/wama-constellation.js',
                       'wama/common/static/common/css/wama-constellation.css',
                       'wama/common/templates/common/constellation.html',
                       'wama/common/scene_views.py', 'wama/common/services/license_scene.py',
                       'wama/model_manager/services/model_scene.py',
                       'wama/common/services/entry_scene.py',
                       'wama/common/services/ui_smoke_scenes.py', 'wama/common/tests/tests_scenes.py',
                       'wama/common/hand_gestures.py', 'wama/common/static/common/js/wama-hands.js',
                       'wama/common/static/common/js/wama-hands-ui.js',
                       'wama/common/static/common/css/wama-hands.css',
                       'wama/common/tests/tests_hands.py'),
              depends_on=('app_access',)),
    # Collé à `app_access`, qu'il complète : celui-là dit ce qu'un COMPTE ouvre, celui-ci ce qui s'ouvre sans
    # compte (2026-12-27 ; remplace l'identité de session du 2026-10-04).
    Mechanism('visitor_access', "Ce que WAMA ouvre SANS compte",
              "Tout est fermé à un visiteur, routes de demain comprises, sauf ce que l'intergiciel d'accès "
              "NOMME : l'accueil, la connexion, les présentations, et les "
              "démonstrations rejouées, en lecture seule (`demo_replay.demo_rows`, leurs seules cards et "
              "leurs seuls fichiers). Trois écritures : se connecter, s'inscrire, parler à l'assistant. Aucun "
              "fichier : au-delà de 16 Ko, l'envoi est refusé avant d'être lu (l'API : sauf jeton d'un compte). Une page fermée mène à la "
              "connexion, un appel reçoit 403 et sa raison. `is_visitor` = personne n'est connecté, ou ce "
              "compte n'est pas celui d'une personne",
              'wama/accounts/middleware.py', 'docs/construction/exploitation/PROFILES_PERMISSIONS.md',
              annexes=('wama/accounts/visitors.py', 'wama/accounts/tests/tests_visitors.py'),
              symbol='visitor_refusal'),
    Mechanism('visitor_assistant', "Assistant du visiteur sans compte",
              "Répond en TEXTE à qui veut savoir ce que fait WAMA : un simple appel au modèle LOCAL, sans "
              "outil, sans fichier, sans compte, sans fournisseur, donc rien qu'un message puisse déclencher. "
              "Bornes déclarées (longueur, durée, messages par adresse et au total, un tour à la fois) ; les "
              "derniers échanges vivent dans la session, rien en base. Il présente les apps et leurs "
              "démonstrations d'après leurs déclarations",
              'wama/common/services/visitor_assistant.py', 'docs/construction/ia/WAMA_LLM.md',
              annexes=('wama/accounts/tests/tests_visitors.py',), symbol='answer'),
    # Ajouté le 2026-08-27 avec le jalon S1 (PROFILES_PERMISSIONS §8). Il est le VOISIN de
    # `app_access` et son exact complément — d'où sa place ici, collé à lui : `app_access` répond
    # « ai-je le DROIT ? », celui-ci « est-ce que je VEUX m'en servir ? ». Les confondre est le
    # défaut que ce mécanisme existe pour empêcher : une préférence ne décide JAMAIS d'un accès,
    # et aucune décision d'accès ne lit sa table.
    Mechanism('subscription', "Abonnement aux éléments de catalogue",
              "PRÉFÉRENCE d'affichage, appliquée APRÈS le droit et seulement à l'affichage : elle "
              "ne peut que RESTREINDRE ce à quoi l'utilisateur a déjà accès. Seules les EXCEPTIONS "
              "sont stockées (se réabonner efface la ligne) ; une nature d'élément s'ajoute par "
              "une entrée dans KINDS, et la page de catalogue hérite du mécanisme par deux "
              "attributs (`data-abo`, `data-abo-toggle`). Son PÉRIMÈTRE est celui du DROIT, pas "
              "d'APP_CATALOG : les surfaces transversales et Lab (`register_surface`) se masquent par "
              "la même clé `gate` que celle dont accessible() décide (§8.8.1)",
              'wama/common/services/subscriptions.py', 'docs/construction/exploitation/PROFILES_PERMISSIONS.md',
              annexes=('wama/common/static/common/js/wama-subscription.js',
                       'wama/common/tests/tests_subscriptions.py')),
    # Ajouté le 2026-10-02 (pipeline porté par la card, marche P1 — route §10.6 point 6.1). Le
    # monde était DÉDUIT du groupe de la matrice d'accès, les surfaces hors catalogue écrites
    # dans le substrat (`extra_links`) et le journal recevait le monde par un second chemin.
    # Étendu le 2026-10-16 à l'IDENTITÉ (Fabien : « des infos des apps ne vivent pas dans le
    # calendrier ») : la lecture du nom, née dans `services/calendar.py`, avait six jumeaux.
    Mechanism('app_worlds', "Identité et monde déclarés d'une app",
              "Chaque app DÉCLARE son monde (media | data | lab | transverse) et son identité : dans "
              "son entrée d'APP_CATALOG, ou — hors catalogue — depuis son `ready()` "
              "(`register_app_world` ; `register_surface`, qui porte aussi l'identité de sa page ; "
              "`register_pageless_tool`, pour un outil gardé sans page). DEUX lectures, et seulement "
              "elles : `app_world()` (le manifeste d'app, le monde d'une fonction, le menu, `/apps/`, "
              "le journal, le calendrier) et `app_identity()` — libellé, couleur, icône complète, "
              "page, description, monde — pour tout ce qui NOMME une app (calendrier, journal, « Mon "
              "RAG », scène et page des droits, menu « Envoyer vers », phrases des outils de "
              "l'assistant, nom d'une source de modèle — `model_manager.models.source_identity`). "
              "Rien ne déduit un monde d'un libellé de navigation, et rien ne lit une "
              "déclaration hors du registre (garde `AppIdentityTest`)",
              'wama/common/app_registry.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              # Domicile très partagé (APP_CATALOG) : compté par son symbole, cf. `media_taxonomy`.
              symbol='app_world'),
    Mechanism('scoping', 'Accès scopé aux objets',
              "Deux chemins NOMMÉS pour lire un objet partageable depuis une vue (possédé / visible)",
              'wama/common/utils/scoping.py', 'docs/construction/exploitation/PROFILES_PERMISSIONS.md'),
    Mechanism('user_settings', 'Réglages utilisateur par app',
              "Réglages durables en base (UserAppSetting, cache devant) ; réglages du VOLET dérivés "
              "du schéma — lire, garder, remettre à zéro, faire naître un élément, deux routes JSON "
              "(`*_panel_settings`, `new_element_settings`, `make_panel_settings_views`)",
              'wama/common/utils/user_settings.py', ''),
    Mechanism('feature_flags', 'Bascules de fonctionnalités',
              "Registre de Feature par app + surcharges JSON de l'objet porteur — comparer AVEC/SANS. "
              "Depuis le 2026-12-19 (demande de Fabien : « regrouper par type de levier, une "
              "maîtresse et des sous-bascules ») : des FAMILLES déclarées à côté du registre "
              "(`FeatureFamily`, chaque bascule d'une seule, `family_problems`), le catalogue servi "
              "dans leur ordre (`describe(…, families)`), et le panneau COMMUN "
              "(`wama-feature-flags.js`, `WamaFeatureFlags.panel`) : un groupe par famille, sa "
              "bascule maîtresse DÉRIVÉE de ses sous-bascules (toutes, aucune, mixte) qui les règle "
              "toutes d'un geste, la portée (immédiat, en partie, au recalcul) en marque de ligne",
              'wama/common/utils/feature_flags.py', '',
              annexes=('wama/common/static/common/js/wama-feature-flags.js',)),

    Mechanism('ranged_response', 'Servir un fichier par morceaux (HTTP Range)',
              "Réponse 206 à une requête `Range` — ce qui rend un média seekable au-delà du "
              "déjà-téléchargé ; sert `/media/` (par `media_serving`) et la vidéo du "
              "cam_analyzer, dont la règle a été extraite (2026-10-15)",
              'wama/common/utils/ranged_response.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b',
              annexes=('wama/common/tests/tests_ranged_response.py',)),
    Mechanism('media_serving', 'Servir `/media/` sous la règle de lecture',
              "`/media/` servi par WAMA quel que soit `DEBUG` : session exigée, chemin confiné, "
              "fichier servi si `readable_by` l'accepte (son arbre, administrateur, partage — "
              "entrée comprise), dérivé jugé sur son original, par morceaux, bac à sable html/svg ; "
              "`/static/` routé de même (2026-11-08, audit de sécurité — l'Alias Apache retiré)",
              'wama/common/utils/media_serving.py',
              'docs/construction/exploitation/PROFILES_PERMISSIONS.md §1.5bis',
              annexes=('wama/common/tests/tests_media_serving.py',)),
    Mechanism('static_versioning', 'Cache-busting statique',
              "`{% static_v %}` = `{% static %}` + `?v=<mtime>` : le navigateur re-télécharge "
              "un fichier statique dès qu'il change, le garde en cache sinon",
              'wama/common/templatetags/wama_static.py', '',
              # Consommé par la balise de gabarit, jamais par import Python : sans symbole,
              # le compteur (imports du module) rendait 0 — brique « morte » à 100+ pages.
              symbol='static_v'),
    # Ni `|` (il couperait la colonne de la table générée) ni balise nue dans ces deux textes.
    Mechanism('script_json', 'JSON en ligne dans un script',
              "Le filtre de gabarit `script_json` pose un JSON en ligne dans un `<script>` avec "
              "l'échappement de `json_script` (`<`, `>`, `&`) — une donnée saisie par un "
              "utilisateur ne peut plus fermer le bloc (XSS stocké, audit du 2026-11-06). Un "
              "gabarit neuf préfère `json_script` ; le filtre `safe` n'entre plus dans un script "
              "(garde)",
              'wama/common/templatetags/wama_json.py',
              'docs/construction/exploitation/PROFILES_PERMISSIONS.md',
              annexes=('wama/common/tests/tests_script_json.py',),
              symbol='script_json'),
    Mechanism('audio_rhythm', 'Grille des temps d\'un audio',
              "L'instant de chaque temps joué d'un audio, sa première et sa dernière attaque, en "
              "cache par fichier et date — la grille sur laquelle la notation d'un MIDI place ses "
              "notes (né le 2026-10-16 : #754 écrit à 88, joué à 89,1). Leur RANG et leur tempo "
              "(`beat_ranks`, `beat_period`, 2026-11-15 : de proche en proche et ajusté — la médiane "
              "d'une grille arrondie à la trame donnait 89 pour 90,1 ; `robust_tempo` de MuScriptor "
              "les lit aussi). Ne connaît aucune partition ; la chroma qui servait à DEVINER le calage "
              "(`WamaScore.align`) est retirée avec lui",
              'wama/common/utils/audio_rhythm.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b',
              depends_on=('audio_decode',)),
    Mechanism('stem_mix', 'Refusion de pistes séparées',
              "Recompose un morceau depuis ses pistes séparées SANS dégrader ce qu'on garde : "
              "l'original + Σ (gain − 1) · piste — tout à 1, l'original exact ; une piste à 0 "
              "retranchée (2026-11-16, demande de Fabien : « refusionner en retirant seulement la "
              "batterie »). Lecture stéréo à fréquence donnée (`audio_decode.decode_stereo`, un mp3 "
              "garde ses deux canaux) ; jamais écrêté. Le process `remix` du composer la lit. Le "
              "MIXAGE EN TEMPS RÉEL (2026-11-17, page d'édition) joue la MÊME formule dans le "
              "navigateur (`wama-stem-mix.js`, WebAudio) : toutes les sources parties au même "
              "échantillon, une piste décodée seulement quand elle quitte 100 % (borne de 1,5 Go, "
              "dite), le mixage étant une version de plus que l'axe suit ; la brique `stem_mixer` "
              "écrit les niveaux sur la card (`remix_levels`), que la refusion relit. TROIS MODES "
              "(Fabien, 2026-11-17, `WamaStemMix.modeFor`) : rien touché → l'original en <audio> ; "
              "touché à ×1 → cette formule exacte ; touché à une autre vitesse → l'ADDITION "
              "Σ gain · piste, un <audio> par piste attaché à l'axe (hauteur gardée, ~10-20 ms "
              "entre lecteurs, accepté en édition) — chaque fichier téléchargé une fois et joué "
              "depuis la mémoire (`blob:`) : six lecteurs tenaient les six connexions de l'hôte. "
              "2026-11-18 : le SOLO (bouton S, Fabien) — une aide d'écoute, jamais écrite : les "
              "niveaux restent ce qui s'écrit et se rend. 2026-12-31 : une piste AJOUTÉE (`added_parts`) s'y additionne, à son "
              "niveau et à son départ, et peut dépasser la fin du morceau ; d'un morceau COUPÉ, chaque piste séparée dit les plages "
              "qu'elle tient (`laid`) et s'y remet en place, l'axe sautant ce qui est masqué",
              'wama/common/utils/stem_mix.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b',
              annexes=('wama/common/static/common/js/wama-stem-mix.js',
                       'wama/common/static/common/js/surfaces/brick-stem-mixer.js'),
              depends_on=('audio_decode', 'media_axis')),
    Mechanism('score_timing', 'Repères d\'une partition sur son audio',
              "Où tombe chaque mesure d'une partition dans l'audio dont elle est tirée : un couple "
              "(instant écrit, instant d'audio) par barre, écrit DANS l'ABC (ligne `% wama-sync:` de "
              "l'en-tête) par le moteur qui la note — `midi_score` (intro écrite en mesures de "
              "silence), SheetSage2 (ses temps datés, chaque mesure à sa longueur écrite) — et lu par "
              "la page (`WamaScore.syncOf`/`timeMap`) : la note colorée et la lecture MIDI "
              "(`WamaMidiPlayer.retimed`, un tempo par mesure) tombent où l'audio la joue. Né le "
              "2026-11-15 (cards de Fabien : le calage deviné se trompait de 6 à 16 s) ; une "
              "partition fournie, sans repères, se cale sur la 1re et la dernière attaque — celles "
              "de l'audio ÉCOUTÉ depuis le 2026-11-18 (`?only=rhythm&source=`, une version de "
              "`Surface.sources_of` : seul le Rendu les donnait, une reprise sans rendu n'avait rien "
              "à suivre). La face « Partition » de la visionneuse reçoit ce que lit la page "
              "(`preview_utils._score_page_reads` : adresse de données, versions, version de chaque "
              "face) — un seul calage, page et visionneuse. Même jour : la gravure JUSTIFIÉE à la "
              "largeur de sa zone (`WamaScorePlayer.engrave`, reflux `wrap` d'abcjs à espacement "
              "borné, regravée plus large plutôt que coupée)",
              'wama/common/utils/score_timing.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b',
              depends_on=('audio_rhythm',)),
    Mechanism('midi_score', 'Notation d\'un MIDI multi-instrument (MIDI → ABC)',
              "Un MIDI à une piste par instrument → une partition ABC lisible : une voix par "
              "instrument (libellé français), clavier sur deux portées, batterie en portée de "
              "percussion, accords, liaisons, altérations par mesure. Sur la métrique du MIDI quand "
              "le moteur en a trouvé une, sinon sur les temps JOUÉS de l'audio (`audio_rhythm`), "
              "anacrouse comprise. Né le 2026-10-16 pour la partition complète du composer "
              "(MuScriptor, tâche `audio-to-midi`) ; ne connaît aucun moteur. Porte aussi la "
              "LECTURE MIDI commune (`read_midi` : tempos, mesure, tonalité, marqueurs, une partie "
              "par piste et canal), que le moteur YuE2 consomme pour suivre une partition MIDI. "
              "Le 2026-11-09 : le lexique des noms de BATTERIE (`drum_sound` : un mot lu sur une "
              "légende, approché ou en français → son nom et son son General MIDI)",
              'wama/common/utils/midi_score.py',
              'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b',
              annexes=('wama/common/tests/tests_midi_score.py',)),
    Mechanism('musicxml_score', 'Partitions MusicXML (pages assemblées, MusicXML → ABC)',
              "Commune à tout moteur de la tâche `image-to-score` (contrat `ScoreReadingBackend` : "
              "une page imprimée → son MusicXML) et à tout MusicXML importé : `merge_pages` fait UNE "
              "partition des pages lues (partie par partie, mesures renumérotées), `read_musicxml` "
              "lit un `.musicxml` ou un `.mxl` compressé, `musicxml_to_abc` rend l'ABC que lisent la "
              "page d'édition et YuE2 (xml2abc de W. G. Vree, librairie `abc-xml-converter` par la "
              "route). Née le 2026-11-06 (lecture de partition scannée, demande de Fabien) : aucune "
              "conversion MusicXML → ABC n'existait, et YuE2 refusait le MusicXML que le composer "
              "accepte en partition de référence ; patron de `midi_score`, ne connaît aucun moteur. "
              "Le 2026-11-08 (partitions de batterie de Fabien) : `apply_repeat_counts` fait d'un "
              "« x3 » lu sur la page une reprise jouée trois fois (`<repeat times>`), et la "
              "conversion retire avant `xml2abc` une clé posée sur une portée sans note, qui le "
              "faisait lever. Le 2026-11-09 (légende de batterie) : `drop_leading_measures` retire "
              "une légende lue comme une mesure, `apply_drum_key` donne à chaque note sans hauteur "
              "l'instrument de sa ligne (`score-instrument`, `midi-unpitched`, tête en croix) — "
              "`xml2abc` en tire la table de percussion de l'ABC (`I:percmap`). Le 2026-11-10 : "
              "`merge_drum_pages` assemble les pages d'un lot, la légende relue sur l'une "
              "(`drum_key_entries`) nommant les notes de toutes. Le 2026-11-10 : `score_source.abc_view` "
              "montre sur la page d'édition une partition fournie en MIDI ou MusicXML, le "
              "fichier fourni jamais réécrit",
              'wama/common/utils/musicxml_score.py',
              'wama/model_manager/PROSPECTION_PIPELINE.md',
              annexes=('wama/common/tests/tests_score_reading.py',
                       'wama/common/utils/score_source.py',
                       'wama/common/backends/score_reading_base.py',
                       'wama/common/backends/copisteria_backend.py')),
    Mechanism('score_export', "Une partition au téléchargement : PDF, MusicXML, MIDI, ABC",
              "L'ABC est le format de TRAVAIL de WAMA ; ce qu'on emporte est un PDF à lire, un "
              "MusicXML pour un éditeur de partitions, un MIDI pour un séquenceur (2026-12-02, "
              "Fabien : « il faut aussi pouvoir télécharger le pdf lisible »). `is_score` le dit de "
              "l'extension, aucun nom d'app : sortie d'étape, contenu choisi d'un lot, résultat "
              "déclaré et outil de l'assistant passent par `render_score` / `render_abc`. Rien n'est "
              "stocké, la version corrigée est celle qu'on reçoit ; le PDF est la gravure de la page "
              "(`WamaScorePlayer.printable`) imprimée par `page_pdf.html_pdf`",
              'wama/common/utils/score_export.py',
              'docs/construction/architecture/WAMA_APP_CONVENTIONS.md',
              depends_on=('musicxml_score', 'midi_reading')),
    Mechanism('subtitles', "Des lignes datées en sous-titres : SRT, WebVTT",
              "UNE écriture des sous-titres (2026-12-04, décision de Fabien) : `render_subtitles` pour le "
              "Transcriber (téléchargement, fichier rangé, références des corpus) ET pour les paroles "
              "horodatées d'une étape (`ProcessSpec.result_format='timed_words'`, aucun nom d'app), que le "
              "⬇ d'une card, d'un lot, le dossier connecté et l'assistant offrent en SRT et VTT "
              "(`export_formats.file_formats`). `lyric_cues` y met les mots que l'utilisateur a corrigés, "
              "aux heures entendues, un refrain écrit une fois à chacun de ses passages ; le "
              "reste garde les mots de l'écoute",
              'wama/common/utils/subtitles.py',
              'docs/construction/architecture/WAMA_APP_CONVENTIONS.md',
              depends_on=('text_metrics',)),
    Mechanism('score_page', 'La page de partition : portées, aplomb, texte à rôles',
              "Compte les PORTÉES d'une page — cinq lignes horizontales longues et régulièrement "
              "espacées, mesurées par la part d'encre de chaque rangée de pixels — sur une image ou "
              "les premières pages d'un PDF ; aucun modèle. Lue par la propriété d'entrée "
              "`has_staves` de la sonde (`media_probe.INPUT_PROPERTIES`), calculée seulement quand "
              "un réglage la demande (`Param.default_from`) : la case « Lire une partition » du "
              "Reader se coche d'après le fichier, l'utilisateur la change. Née le 2026-11-08 "
              "(demande de Fabien : « une détection automatique […] qui peut rester un choix de "
              "l'utilisateur »). Ne voit pas un manuscrit sans portée. Le 2026-11-08 (six photos "
              "de partitions de batterie) : une PHOTO se met d'aplomb (EXIF, angle des lignes "
              "longues `page_angle`, feuille découpée du bureau `paper_box` ; `level_page` sert "
              "aussi la lecture), et le TEXTE d'une page lu par un OCR à positions reçoit ses rôles "
              "par sa place et sa taille (`text_roles` : titre, compositeur, numéro de page, "
              "« x3 ») ; `text_quality` départage les deux sens d'une page. Le 2026-11-09 "
              "(« lire la légende de la page », Fabien) : `drum_key` lit la LÉGENDE d'une page de "
              "batterie — la portée qu'un mot « Key » / « Légende » annonce à sa gauche, chaque note "
              "nommée par l'étiquette sous elle (une seconde rangée nomme la famille), une place "
              "donnée à deux instruments laissée sans nom",
              'wama/common/utils/score_page.py',
              'wama/model_manager/PROSPECTION_PIPELINE.md',
              # `tests_score_reading` (qui garde aussi `drum_key`) est l'annexe de `musicxml_score` :
              # un fichier, un propriétaire.
              annexes=('wama/reader/tests_score.py',)),
    Mechanism('midi_reading', "La lecture MIDI d'une partition : banques de sons, page et serveur",
              "Jouer une partition sans générer d'audio (2026-11-08, demande de Fabien). Les BANQUES "
              "DE SONS se déclarent une fois (`sound_banks` : GeneralUser GS et MuseScore General, "
              "vendorisées par `tools/update_vendors.sh`, origines au registre des sources). Dans la "
              "page, `wama-midi-player.js` rend la partition MONTRÉE en WAV (SpessaSynth hors temps "
              "réel, la banque en ligne d'abord puis sa copie locale ; abcjs et sa banque en ligne, "
              "repli sur SpessaSynth) — des versions de plus au transport commun (`ctx.addSource`, "
              "rendues à la demande, d'où vient le son DIT). Côté serveur, `midi_render` joue le "
              "même MIDI avec la même banque par FluidSynth (programme système, vérifié par "
              "`tools/install_wama.sh`) : l'export « Audio WAV » de la partition. `abc_to_midi` "
              "(2026-11-10) écrit le MIDI d'une partition côté serveur : LES scripts de la "
              "page sous V8, donc le même MIDI",
              'wama/common/utils/sound_banks.py',
              'wama/model_manager/PROSPECTION_PIPELINE.md',
              annexes=('wama/common/static/common/js/wama-midi-player.js',
                       'wama/common/utils/midi_render.py',
                       'wama/common/tests/tests_sound_banks.py')),
    )),

    *_domain("Studio & surface d'outils (API)", (
    Mechanism('generic_runner', 'Runner générique du studio',
              "Exécute une app par son CONTRAT (triade tool_api normalisée) — zéro logique par app ; "
              "une app à plusieurs domaines a UN NŒUD PAR DOMAINE, nommé `app.domaine` "
              "(`app_modes.domain_names`, 2026-12-24) : ports, sortie, réglages, nom et card d'entrée "
              "se lisent à la déclaration du domaine (`app_registry.node_ports`), l'outil reste celui "
              "de l'app, le domaine en argument",
              'wama/studio/services/generic_runner.py', 'docs/construction/mondes/STUDIO_VISION.md',
              annexes=('wama/studio/services/launch.py',
                       'wama/studio/services/runners.py',
                       # Les réglages d'un nœud sous la forme commune (R1) et les nœuds INTÉGRÉS
                       # que le Studio inscrit au registre commun (R2, ROUTE §10.6 3.3bis).
                       'wama/studio/services/node_params.py',
                       'wama/studio/services/builtin_nodes.py',
                       # Le GRAPHE porteur de valeurs (2026-10-18, ROUTE §10.6 3.3bis règle 5) :
                       # ce que fournit chaque nœud, ce que reçoit un nœud — LE parcours que lit
                       # aussi le diagnostic des liens.
                       'wama/studio/services/graph_flow.py',
                       # Les RÉSULTATS d'un run (le bout de chaque branche) et leur ZIP, écrit par
                       # l'écrivain du ⬇ de la file (2026-10-20).
                       'wama/studio/services/run_results.py',
                       # La PALETTE d'un compte, seule règle de ce qu'il peut poser et lancer, et
                       # la raison d'un nœud qu'elle n'offre pas (2026-10-19, ROADMAP §16.11).
                       'wama/studio/services/palette.py',
                       # Les cards d'entrée MÉDIAS et le LOT (2026-10-20, STUDIO_VISION §Entrées
                       # du Studio) : port « Entrée de card », lot déplié en runs enfants, URL
                       # téléchargée au lancement ; la modale reprend la card v4 de l'app.
                       'wama/studio/services/entries.py',
                       'wama/studio/static/studio/js/wama-studio-entry.js')),
    Mechanism('tool_api', "Surface d'outils",
              "Registre central TOOL_REGISTRY : triades add/start/status par app, gating F7 via execute_tool, descriptions dérivées des schémas. "
              "Chaque outil DÉCLARE son effet sur sa fonction (`tool_effect` : lecture / écriture / destruction, 2026-10-28) — "
              "les outils d'un sous-agent (`sub_agent_tools`) et les annotations MCP en DÉRIVENT. "
              "Tout ajout fonctionnel la complète (2026-11-02) : chaque app du catalogue a sa triade, "
              "chaque geste des fabriques de vues son outil (`tests_tool_api_coverage`, skill `/api-outils`). "
              "Un MONDE y apporte les siens depuis son `ready()` (`tool_declarations.register_tool`, "
              "2026-12-25 ; premier : `describe_databases` du monde Data) : `tool_api` n'en nomme aucun",
              'wama/tool_api.py', 'docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md',
              annexes=('wama/common/utils/tool_declarations.py',
                       'wama/common/tests/tests_tool_effects.py',
                       'wama/common/tests/tests_tool_api_coverage.py')),
    Mechanism('api_v1', 'API REST v1',
              "Passerelle générique (token+session) sur TOOL_REGISTRY : lister/exécuter, gating F7 à l'annonce ET à l'exécution",
              'wama/api/v1/views.py', '',
              annexes=('wama/api/v1/urls.py',),
              symbol='api_v1'),
    )),
)


#: Modules de `common/` ASSUMÉS utilitaires locaux — PAS des mécanismes transversaux, et pas des
#: oublis non plus : chaque entrée porte sa raison, datée du triage. Le fait `mecanismes` les
#: retire du backlog « non rattachés » ; ce qui y reste est donc VRAIMENT à trancher. Un module
#: assumé qui gagne des consommateurs multi-apps doit repasser en `Mechanism` (ou en annexe).
ASSUMED_LOCAL = {
    # `disk_utils.py` a QUITTÉ cette liste le 2026-11-06 : sa somme des tailles sous un dossier
    # (`tree_bytes`) sert la mesure d'une installation, la désinstallation, la découverte d'un
    # snapshot et la purge d'un dossier de travail — annexe du mécanisme `model_installer`.
    'wama/common/utils/format_policy.py': "politique de formats de POIDS de modèle — chaîne modèles",
    'wama/common/utils/html_render.py': ("rendu HTML→PDF par Chromium — converter, avatar 3D (lanceur), export "
                                         "PDF des pages de l'accueil (2026-10-07), vidéos d'une présentation "
                                         "jouables dans son PDF (2026-11-19, `pdf_pages.embed_videos`)"),
    'wama/common/services/page_pdf.py': ("export PDF des présentations et rapports de l'accueil, servis en "
                                         "processus (2026-10-07) — substrat seul, aucune app ; cache indexé "
                                         "par le HTML et la version du rendu"),
    # `http_proxy.py` et `ollama_host.py` ont QUITTÉ cette liste le 2026-09-01 : ils sont
    # devenus les annexes du mécanisme `external_sources`. Ils n'étaient pas mal classés — le
    # mécanisme qui les rassemble n'existait pas encore, et une plomberie sans mécanisme
    # au-dessus n'a effectivement rien de transversal à déclarer.
    'wama/common/utils/log_rotation.py': "décalage des journaux au démarrage (politique : on décale, on ne vide pas)",
    'wama/common/utils/mime_utils.py': "détection MIME — helper fin (filemanager/studio)",
    'wama/common/utils/model_locations.py': "chemins de modèles — plomberie model_manager",
    'wama/common/utils/safetensors_utils.py': "inspection de poids safetensors — plomberie chaîne modèles",
    'wama/common/utils/voice_options.py': "pendant VOIX d'output_formats (avatarizer) — promouvoir si adoption s'élargit",
    'wama/model_manager/services/format_converter.py': "conversion de formats de poids — plomberie chaîne modèles (avec format_policy)",
    # Triage du 2026-08-13 (les 3 dernières entrées du backlog) — aucun n'était mort, mes
    # « 0 apps » ne comptaient pas wama_lab :
    'wama/common/utils/intervals.py': "algèbre d'intervalles — cam_analyzer (couverture d'analyse) ; depuis le 2026-11-25 aussi le recouvrement de deux intervalles (`overlap_ratio`), par lequel une correction humaine désigne sa cible : passage de texte (`utils/detections`), segment d'une piste (`catalog/marks`)",
    'wama/common/utils/whisper_utils.py': "transcription d'un fichier pour les apps hors transcriber (describer, avatarizer) par le gestionnaire du transcriber — Whisper large-v3 sans clé, toute clé de catalogue de transcription sinon, découpage compris (13/10) ; plus de double chemin de chargement (13/08)",
    # 2026-08-27 : la page du registre `skills`. Le service ne porte AUCUN mécanisme propre — il
    # dérive `prompt_skills/*.md` × PROMPT_TARGETS × DOMAINES pour un seul gabarit. Les mécanismes
    # qu'il donne à VOIR sont déjà déclarés (`prompt_pipeline`, `assistant_skills`, `registres`).
    'wama/common/services/skills_catalog.py': "lecture des skills des six familles — consommée par la vue `skills_catalog`, les fiches du registre `skills` et l'outil `dev_read_skill`",
    # 2026-10-29 : la lecture de l'en-tête `---` … `---` que recopiaient le catalogue des skills et
    # `check_skills`, et dont la réponse d'olmOCR-2 avait besoin — plomberie de texte, pas un mécanisme.
    'wama/common/utils/front_matter.py': "en-tête `---` d'un texte (SKILL.md, réponse d'olmOCR-2) — trois lecteurs, une lecture",
}


def by_key() -> dict:
    return {m.key: m for m in MECHANISMS}
