# -*- coding: utf-8 -*-
"""
Confronte la LANGUE des identifiants de code a la doctrine (AGENTS.md : « tout identifiant de
code en ANGLAIS — les tests COMPRIS depuis le 2026-09-19 ; commentaires, docstrings et textes
affiches restent en francais »).

RAISON D'ETRE (question de Fabien, 2026-09-19 : « Encore des termes en francais... Comment
arreter ca ? »). La regle existait depuis le 2026-08-22, elle a ete durcie le 14/09 — et elle a
DERIVE quand meme : releve du 19/09, **2653 identifiants francais dans 358 fichiers**, plus
133 noms de classes de test et 1298 noms de methodes de test — **4084 en tout**. Le defaut
n'est pas la regle, c'est qu'AUCUN CONTROLE ne la tenait : elle demandait de s'en souvenir.
*Une regle qui demande de se souvenir n'est pas un controle.*

Le meme jour, deux occurrences ont ete introduites dans du code NEUF puis relevees a l'oeil par
Fabien (`declarees`/`fusion`/`ouvertes`, puis `banc`/`lus`) : la relecture humaine est la seule
garde aujourd'hui, et elle passe apres l'ecriture.

CE QUE CE CONTROLE FAIT — un BUDGET QUI NE PEUT QUE DESCENDRE, motif deja eprouve ici
(`tests_hf_cache_routing` pour les mutations de cache HF) : il ne demande AUCUN grand chantier de
renommage, il rend seulement l'AJOUT impossible. Un renommage fait baisser le budget ; un oubli le
fait monter et le test echoue en nommant le fichier et la ligne.

PERIMETRE (ce que la doctrine appelle « identifiant de code ») : classes, fonctions, arguments,
variables assignees, alias d'import. EXCLUS : les chaines, les commentaires, les docstrings, les
cles de DONNEES (frontiere des donnees, regle 3 du 29/08) et les migrations (generees).

PLUS AUCUNE EXEMPTION depuis le 2026-09-19 (decision de Fabien : « on bascule tout le code y
compris les tests en anglais »). L'exemption des noms de tests, ecrite le 22/08 (« il se lit dans
un rapport d'echec, et nulle part ailleurs »), est LEVEE : elle defendait en realite le STYLE
— une phrase qui enonce un COMPORTEMENT plutot qu'un nom de cible — et ce style se garde en
anglais (`test_refreshing_twice_changes_nothing_the_second_time`).

TROIS COMPTES SEPARES, tous appliques, parce qu'ils se soldent differemment :
  * le CODE (2653) a des consommateurs : un renommage y rend FAUX (jumeaux par chaine, cles de
    payload, docs) — il se fait par passes tokenisees, radical par radical (`--by-root`) ;
  * les noms de CLASSES de test (133) et de METHODES de test (1298) n'ont aucun appelant : sans
    risque, mais 1431 renommages qui noieraient tout autre diff — donc app par app, en dernier.

Ne modifie RIEN. Sort en code 1 si le budget est depasse, pour servir en CI.
"""
import ast
import json
import re
from collections import Counter
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

#: Racines de code WAMA. `wama-dev-ai` en fait partie : ses roles sont du code lu en revue.
ROOTS = ('wama', 'wama_data', 'wama_lab', 'wama-dev-ai')
#: Chemins hors perimetre : venvs, dependances, fichiers generes, poids.
SKIPPED = ('venv_linux', 'venv_win', 'venvs', 'node_modules', 'staticfiles', 'vendor',
           'migrations', '__pycache__', 'AI-models')

#: Radicaux FRANCAIS releves dans ce depot. Liste NOIRE (jamais blanche) : un mot inconnu passe,
#: donc le controle ne bloque jamais un nom anglais legitime qu'il ne connaitrait pas. Les mots
#: AMBIGUS anglais/francais sont volontairement absents (source, type, mode, page, total, format,
#: image, instance, table, note, charge, sens) : les compter ferait un budget bruyant, et un
#: budget bruyant se contourne.
FRENCH_WORDS = frozenset({
    'banc', 'bancs', 'cle', 'cles', 'tache', 'taches', 'modele', 'modeles', 'fichier', 'fichiers',
    'chemin', 'chemins', 'donnee', 'donnees', 'taille', 'tailles', 'sortie', 'sorties', 'entree',
    'entrees', 'essai', 'essais', 'declare', 'declares', 'declaree', 'declarees', 'perime',
    'perimes', 'manquant', 'manquants', 'manquante', 'manquantes', 'cible', 'cibles', 'liste',
    'listes', 'valeur', 'valeurs', 'resultat', 'resultats', 'erreur', 'erreurs', 'etat', 'etats',
    'garde', 'gardes', 'seuil', 'seuils', 'ligne', 'lignes', 'dossier', 'dossiers', 'choix',
    'poids', 'langue', 'langues', 'compte', 'comptes', 'verifie', 'trouve', 'trouves', 'ecrit',
    'ecrits', 'reste', 'restes', 'ancien', 'anciens', 'nouveau', 'nouveaux', 'premier', 'dernier',
    'autre', 'autres', 'meme', 'memes', 'chaque', 'avant', 'apres', 'debut', 'nombre', 'ensemble',
    'exemple', 'exemples', 'libelle', 'libelles', 'motif', 'motifs', 'releve', 'releves',
    'mesure', 'mesures', 'sonde', 'sondes', 'jumeau', 'jumeaux', 'attendu', 'attendus',
    'obtenu', 'obtenus', 'lus', 'lue', 'lues', 'vus', 'vue', 'vues', 'faits', 'refus', 'refuses',
    'inchange', 'inchanges', 'supprime', 'supprimes', 'cree', 'crees', 'ajoute', 'ajoutes',
    'retire', 'retires', 'pose', 'poses', 'posee', 'posees', 'chargeur', 'lecteur', 'lecteurs',
    'ecriture', 'lecture', 'appel', 'appels', 'reponse', 'reponses', 'requete', 'requetes',
    'brut', 'bruts', 'brute', 'brutes', 'propre', 'propres', 'categorie', 'categories',
    'famille', 'familles', 'echelle', 'echelles', 'rang', 'rangs', 'indice', 'indices',
    'niveau', 'niveaux', 'utilisateur', 'utilisateurs', 'alerte', 'alertes', 'journal',
    'volet', 'volets',
    # AJOUTS du 2026-09-21 (« je vois des mots en francais », Fabien) : le controle est une liste
    # NOIRE, donc un mot qu'elle ignore PASSE — et j'en ai introduit quatre le jour meme
    # (`dorsale`, `saut`, `remplacement`, `_rendu`) sans qu'il les voie. Une liste noire ne se
    # contente pas d'exister : elle s'ETEND de ce qu'on trouve, sinon les memes mots reviennent.
    # Puis, le meme jour, SIX autres mots evidents (`texte`, `courant`, `frais`, `perimee`,
    # `ouvrant`, `fermant`) — DECISION DE FABIEN : « si le budget augmente car on ameliore la
    # detection des mots en francais, je ne vois pas le souci ». La regle « un budget ne remonte
    # jamais » vise l'AJOUT d'identifiants francais, pas l'AFFUTAGE de l'instrument : une dette
    # qui existait deja devient VISIBLE, elle ne nait pas. Le budget se recale donc a la mesure
    # DANS LE MEME GESTE que l'extension de la liste, et seulement la.
    'dorsale', 'dorsales', 'saut', 'sauts', 'remplacement', 'remplacements',
    'texte', 'textes', 'courant', 'courants', 'courante', 'frais', 'perimee', 'perimees',
    'ouvrant', 'ouvrants', 'fermant', 'fermants',
    # 2026-11-10 : `Traduction (translator)`, le libelle d'un role de la prospection Ollama, passait
    # la garde des textes d'attente (aucun accent) — trouve par sa contre-epreuve. Mesure : aucun
    # identifiant du depot ne le porte, les budgets ne bougent pas.
    'traduction', 'traductions',
    # 2026-11-10 (suite) : la garde du corpus de manifestes (`TheCorpusSpeaksEnglishTest`) laissait
    # passer « wav2vec2-… (alignement) » et « Qwen3-ASR 0.6B — rapide, … » — trouve par sa
    # contre-epreuve ; les mots des noms d'affichage traduits la veille, absents de la liste.
    # `plaque(s)`, `visage(s)` et `diarisation` (graphie britannique) restent dehors : anglais aussi
    # (homographes, cf. plus haut).
    'multilingue', 'multilingues', 'alignement', 'alignements', 'rapide', 'rapides',
    'francais', 'defaut', 'defauts',
})
#: Identifiants ACCEPTES malgre un mot de la liste : homonymes anglais, ou API tierce imposee.
#: ⚠ `declare`/`declares` ne se retirent PAS de la liste bien qu'anglais aussi : mesuré le
#: 19/09, ils portent seuls 105 identifiants français (participe sans accent, `modele_declare`).
#: Un nom anglais qu'ils attrapent se met ICI, en entier.
ALLOWED = frozenset({
    'liste_id',
    'test_an_adapter_declares_nothing_rather_than_a_misleading_weight',   # verbe anglais
    'test_the_home_page_declares_the_common_chat_in_full_density',        # verbe anglais
})
#: Un accent est un signal CERTAIN (Python 3 les accepte dans les identifiants).
ACCENTED = re.compile(r'[àâäéèêëîïôöùûüÿçÀÂÄÉÈÊËÎÏÔÖÙÛÜŸÇ]')

#: TROIS BUDGETS ADDITIFS, mesures EXACTEMENT le 2026-09-19, TOUS APPLIQUES.
#: Cales au releve, sans marge : une marge est une autorisation d'en ajouter.
#: ⚠ ILS NE PEUVENT QUE DESCENDRE. Ne JAMAIS en relever un pour faire passer un ajout : le
#: remede est de nommer l'identifiant en anglais. Les baisser apres une passe de renommage est
#: le geste normal — c'est ainsi que la dette se solde sans chantier dedie.
#:
#: DECISION DE FABIEN, 2026-09-19 : « on bascule tout le code y compris les tests en anglais ».
#: Les noms de tests etaient la derniere exemption de la doctrine (AGENTS.md, 22/08) ; elle est
#: LEVEE. Ils restent comptes A PART parce qu'ils se soldent autrement : aucun appelant, donc
#: aucun risque de rendre FAUX — mais 1298 renommages qui noieraient tout autre diff.
BUDGET_CODE = 2513          # 2514 → 2513 le 30/12 (soir) : `facettes` du RAG et des souvenirs partent avec leurs vues écrites sur la page commune des listes, mesuré fichier par fichier contre HEAD ; 2518 → 2517 le 30/12 : le lecteur RTMaps compte par `core/numbering.py` ; 2519 → 2518 le 29/12 : le filtre du journal lit la règle commune de recherche (`search_terms.matches`), mesuré contre l'arbre principal ; 2520 → 2519 le 28/12 : `bc_nom_fichier` part de la vue d'ajout générée (`views_gen.py`), la réception d'un port gardé par la card passe par `store_port_inputs`, mesuré fichier par fichier contre HEAD ; 2522 → 2520 le 27/12 (soir) : `retires` ×2, le retrait d'un asset passe par la règle commune (`media_library.services`), mesuré fichier par fichier contre HEAD ; 2523 → 2522 le 27/12 : l'essai du converter sans compte retiré ; 2526 → 2523 le 25/12 (soir) : le vocabulaire d'une vue du monde Data (`wama_data/view.py`) passé en anglais avec la fenêtre d'un flux, mesuré fichier par fichier contre HEAD ; 2530 → 2526 le 25/12 (styles) : la famille d'un skill sortie en `skills_catalog._family` (`famille` ×3) et `attendu` de sa garde ; 2535 → 2531 le 24/12 : la bascule de contexte propre au tour local de l'assistant retirée (`_route_model_by_context`, `_safe_char_limit`, R321) — `cible`, `etiquette`, `meilleur`, `nom_modele` partent avec elle, mesuré dans le diff contre HEAD ; 2536 → 2535 le 21/12 : la variable `specialisation` d'`abilities_of` part avec la spécialité (`model_selector.py`, REMOVAL_LEDGER) ; 2537 → 2536 le 15/12 (soir) : `_vue_outil` part avec les dix vues HTTP « pour les tests manuels » des outils (`tool_api.py`, R298), mesuré fichier par fichier contre HEAD ; 2538 → 2537 le 15/12 (le pas de la projection de mémoire extrait en `memory.project.project_object`, que le réalignement des domaines emprunte : `saillance` n'y est plus affecté, mesuré fichier par fichier contre HEAD — `project.py` 17 → 16) ; 2539 → 2538 le 13/12 (le chargement d'un modèle s'apprend par la voie commune d'Ollama, `ollama_host.learn_load` : le banc ne le repasse plus à `record_run`, et `appels` disparaît d'un de ses tests) ; 2540 → 2539 le 08/12 (`rag_niveau_defaut`, le champ du profil retiré, premier temps de sa colonne, R292) ; 2541 → 2540 le 08/12 (`niveau` de `rag_preference`, parti avec le réglage du niveau des ajouts, R292) ; 2545 → 2542 le 29/11 (`_chemin` ×2, `valeur` : les effacements à la main du harnais `ui_smoke`, remplacés par la purge commune) ; 2546 → 2545 le 26/11 (`_champs`, retiré avec `convert_file`, R250) ; 2547 → 2546 le 25/11, mesuré contre HEAD : la lecture d'une fiche d'unité de `sync_org_units` passe par la brique d'annuaire (`accounts/directory.unit_record`), `cle` disparaît ; 2550 → 2547 le 24/11, mesuré fichier par fichier contre HEAD : les lignes d'un flux en temps de session sorties de `frames.frame_from_signal` en `_session_rows`, que lisent aussi les pistes de marques, écrites en anglais (`brute`, `garde`, `ligne` disparaissent) ; 2553 → 2552 le 15/11 (`check_dep_vulns.inventaire` lit la lecture commune des distributions installées, `library_index.installed_distributions` — `vus` disparaît avec sa boucle) ; 2555 → 2553 le 14/11 (le vocabulaire recopié de la vue générée retiré, `ROUTE §11 #42` ⑦ c) ; 2556 → 2555 le 12/11 (bascule des clés de réglages retenus, `ROUTE §11 #42` ⑤), calé à la MESURE : le générateur n'émet plus de règle de clé (`params_gen` perd une affectation de `lignes`) ; 2523 → 2556 le 10/11 : AFFÛTAGE, pas ajout — cinq radicaux inscrits à la liste noire (`multilingue`, `alignement`, `rapide`, `francais`, `defaut`, avec leurs pluriels ; cf. FRENCH_WORDS), dette ancienne rendue visible, mesurée avant/après sur le même arbre (aucune occurrence dans un fichier non commité) ; 2526 → 2525 le 08/11 (soir) : `taille` sorti de la découverte du Face Analyzer (une boucle sur la déclaration, Face Landmarker au contrat commun) ; 2530 → 2526 le 08/11 (soir), mesuré sur un worktree de HEAD : le résolveur du fichier de poids sorti de `model_manager/views.py` vers `format_converter.resolve_weight_file`, écrit en anglais (`_fichier`, `poids`, `chemin`, `resolu` disparaissent) — les −4 que la ligne suivante attribuait à « une autre session » ; 2532 → 2530 le 08/11, calé à la MESURE DE HEAD (fichier par fichier : l'arbre mesure 2526, dont −4 dans `model_manager/views.py`, travail NON COMMITÉ d'une autre session — à baisser à 2526 dans SON commit) : −2 acquis par des commits du jour que le budget n'avait pas suivi ; 2537 → 2532 le 07/11 (audit de sécurité, suite), mesuré fichier par fichier contre HEAD : `verifier_redirections` retirée de `url_guard.py` (−2 : `reponse`, `cible`) et ses tests réécrits pour `guarded_request` (`tests_url_guard.py` −3) ; 2541 → 2537 le 06/11 (dérivation unique modèle → librairies), mesuré fichier par fichier contre HEAD : `cle`, `fichier`, `modules_vus` et un `dossier` de `library_index.librairies_des_backends` partent avec sa lecture en ligne, remplacée par `model_libraries` ; 2542 → 2541 le 06/11 (revérification du harnais nocturne), mesuré fichier par fichier contre HEAD : `FAMILLES` de `ui_smoke._fichier_temoin` disparaît, la nature d'une famille MIME se lit au registre (`media_extensions`) ; 2543 → 2542 le 06/11 (commandes de l'assistant), mesuré fichier par fichier contre HEAD : −1 `gateway/core.py` (les gestes `!code`/`!modele` déplacés dans `assistant_commands`, écrite en anglais — `cout`, `pied` disparaissent) et −1 `wama/views.py` (`ligne`, le reste du 30/10 emporté par ce commit, celui que la ligne suivante attribuait à une autre session) ; +1 déjà sur HEAD, non attribué ; 2544 → 2543 le 06/11, mesuré fichier par fichier contre HEAD : la lecture du snapshot de la dérivation du moteur sortie en `snapshot_engine_verdict`, écrite en anglais (`racine`, `donnees` disparaissent) — le −1 restant de la mesure (2542) est le travail non commité d'une autre session ; 2549 → 2544 le 05/11 : la dédup par famille du balayage générique retirée (`_familles_model_paths`, `familles_declarees`, `declares`, `valeur`) et deux variables d'un test réécrit ; 2551 → 2549 le 03/11, mesuré fichier par fichier contre HEAD : le constructeur du pipeline Kokoro mis en commun (`kokoro_backend.local_pipeline`) — `modele` (moteur) et `_modele` (copie de `wama/views.py`) disparaissent avec la copie ; 2555 → 2553 le 02/11 (soir), calé à la MESURE DE HEAD (worktree de 91b5b00cc) : −2 acquis par des commits d'autres sessions du jour, que le budget n'avait pas suivi — la passe « À propos / Aide, outils de lot » n'en ajoute ni n'en retire (mesuré fichier par fichier contre HEAD) ; 2561 → 2555 le 02/11, mesuré fichier par fichier contre HEAD : les gestes d'une card de l'assistant (🗑 ⧉ ⏹ ⚙) passent par UNE porte, `tool_api._card_gesture` — `refus` (×2) et `nouveau` disparaissent (`tool_api.py` : 29 → 26) ; la visibilité des jumelles réécrite pour la règle unique du bac à sable (`tests_anonymous_closure` : −3, `_utilisateur`, `_politique_jumelle_posee`, `createur`…) ; 2623 → 2561 le 31/10 (soir), calé à la MESURE DE HEAD (worktree, 2561 ; l'arbre de travail mesure 2560 : le −1 est le travail NON COMMITÉ d'une autre session dans `wama/views.py` — à baisser à 2560 dans SON commit) : sept modules de `wama_data` soldés en passe TOKENISÉE (`core/coding`, `core/export`, `core/conditions`, `core/segmentation`, `core/naming`, `dataset`, `containers/__init__`) — −52 dans leurs définitions, −10 chez leurs consommateurs (les surcharges `entrees` du contrat d'écriture de `containers/trip.py` et `wdat.py`, l'alias `_AXES_BRUTS` de `frames.py`) ; les clés SÉRIALISÉES `entete`/`colonnes`/`identite` d'une déclaration d'export restent (données stockées) ; 2626 → 2623 le 31/10 (Portage Apps) : `save_media_settings` de l'anonymizer remplacé par la route commune `update_settings` — `cle`, `valeur`, `valeurs` disparaissent avec son corps, mesuré fichier par fichier contre HEAD ; le −1 restant de la mesure (2622) est dans `wama/views.py`, d'une autre session, non attribué ici ; 2627 → 2626 le 29/10 (revérification, Portage Apps) : `intake._ports_for_category` lit LA lecture commune `app_registry.file_ports_for` — `cibles` disparaît avec sa boucle ; 2634 → 2627 le 29/10, calé à la MESURE : −7 mesuré fichier par fichier contre HEAD — l'en-tête `---` lu par LA brique `front_matter` (les deux lecteurs de skills perdent `cle`, `valeur`, `ligne`) et le filtre de nom des variantes extrait de `prospector.quantized_variants` (`cible`) ; 2635 → 2634 le 28/10 (nuit), calé à la MESURE : aucun fichier modifié de l'arbre ne change son compte contre HEAD (relevé fichier par fichier) — le −1 est déjà sur HEAD, non attribué ; 2645 → 2635 le 28/10 (soir) : la liste de voix Kokoro de l'accueil (`voices.choix_voix`) retirée et la vue de vocalisation récrite, −10, mesuré fichier par fichier contre HEAD ; 2647 → 2645 le 28/10 : `check_media_integrity._references_vives` emprunte LA lecture commune `file_references.referenced_paths` — `modele` et `ligne` disparaissent avec son corps. 2650 → 2647 le 27/10 : après la perte de `media/`, le nocturne de WAMA Data passe par `manage.py test` (`premier` disparaît de `_run_wama_data`), et deux tests n'écrivent plus dans le dépôt (`nouveau` de `tests_sources`, `SONDE` de `tests_registries`). 2651 → 2650 le 22/10 : `backfill_platform_refs` lit LA règle de dérivation de `AIModel.platform_refs` au lieu de la recopier — `famille` disparaît avec elle. 2653 → 2651 le 20/10 : la FILE commune (`common/_queue.html`) : le générateur n'émet plus le câblage de la barre de file (`urls_file`, `bits_file` — deux `cle`), et sa garde se lit en RENDANT la pièce (`posees` disparaît). 2654 → 2653 le 20/10 : la passe de vision de `look_at_image` sortie en `tool_api._vision_of`, partagée avec les faces d'aperçu regardées par l'assistant — `rendu` disparaît. 2655 → 2654 le 19/10 (soir) : `memory/embed.py` rallié au service de vectorisation commun (`WAMA_MEMORY §7sexies`) — `textes` disparaît avec l'appel à Ollama qu'il portait, les variables réécrites le sont en anglais. 2656 → 2655 le 19/10 : le réindex de la mémoire lit « ce qui reste à faire » de `embed.vectorized_q` (bascule vers qwen3-embedding) — `manquant` n'y est plus affecté qu'une fois. 2662 → 2656 le 18/10, calé à la MESURE : −3 par R2bis (les trois `avant` de `launch.diagnostiquer_chainage`, qui lit désormais les champs du parcours commun `studio/services/graph_flow`) et −3 déjà acquis sur HEAD (2659 mesuré sur un worktree d'`af75e010`) que le budget n'avait pas suivi ; les noms de tests restent dépassés par d'autres sessions. 2668 → 2662 le 17/10 : la garde `tests_queue_dnd.JumelageNatureGroupKeyTest`, devenue sans objet, réécrite en anglais (`manquants`, `incoherents`, `natures`, `cles` disparaissent avec son ancien corps) ; l'alias `_ids_de_la_requete` et `brut` d'`ids_from_request` retirés (R135). 2670 → 2668 le 12/10 : la fabrique des triades de l'assistant réécrite en portant les sept dernières apps (`cle`/`champ`/`valeur` → `key`/`field`/`value`). 2678 le 02/10 : `LIBELLES_MONDES` retiré de `journal.py` (les libellés des mondes viennent d'`app_registry.WORLD_SECTIONS`) ; calé à la MESURE — deux identifiants écrits le jour même (`declare_app_world`, `categories`) ont été renommés avant commit (`register_app_world`, `by_category`). 2679 le 01/10 (soir) : `app_sandbox` — option `--proprietaire` → `--owner`, argument `cible` → `target`, et leurs variables (`cible_path`, `candidats`, `restaures`, `retires`, `etat`) dans `_substitute`/`_revert` ; 2685 le 01/10 : les 8 occurrences écrites par la route de génération d'app (ab0e063d, fe46a773 — `lignes`, `chemin`, `declares`) retirées ou renommées, et −1 déjà acquis par 2455615c (`lignes` d'`audiocpp_backend.py`, autre instance) que le budget n'avait pas suivi ; 2686 le 30/09 : `libelles`, `groupes_vus`, `autres`, `_declare_talkinghead` (écrits le jour même) renommés ; 2687 le 29/09 : `pose` retiré de `wama-dev-ai/run_codegen.py` avec son contrôle inversé (mutation HF_HUB_CACHE, cf. AGENTS.md). 2688 le 28/09 (soir) : l'alias `_utilisateur` de `tests_import_contract.py` renommé `_user_for` (1d99581) — la descente annoncée ci-après. 2689 le 28/09, calé à la MESURE : −2 par la désinstallation des modèles d'app (`racine`/`verrous` de `uninstall_model` renommés) et +1 `_utilisateur` écrit le jour même dans `tests_import_contract.py:230` (commit 2d2f4e26, autre instance) — à renommer, le budget descendra à 2688. Historique : production + fichiers de tests hors noms (2750 → 2744 le 22/09, 2737 le 23/09 : les dix apps sur la fabrique des vues de lot ; 2736 le 24/09, modale ⚙ du reader au cycle commun ; 2735 le 26/09, le nettoyage du texte à dire porté en brique commune — `_rendre_audible`/`_FIN_PONCTUEE`/`lignes`/`nue` disparaissent avec leur domicile ; 2690 le 27/09 : +34 occurrences écrites le jour même par d'autres instances — gateway, voix, médiathèque, sondes — renommées en passe TOKENISÉE avec les anciennes du même nom dans ces fichiers, d'où −45 net ; 2551 le 2026-11-02 : `requete`/`reponse` de `tool_api._poster_vue` partent avec la requête synthétique mise en commun, `_call_view` ; 2523 le 08/11, deux noms français retirés avec la seconde table des familles distantes)
#: +142 le 2026-09-21 (et +1 classe, +28 noms de tests) : AFFUTAGE, pas ajout — six mots
#: evidents inscrits a la liste noire sur decision de Fabien (cf. FRENCH_WORDS). Dette ANCIENNE
#: rendue visible ; 2608 avant.
#: -6 le 2026-09-20 : les HUIT axes de `check_model_completeness` traduits EN BLOC (decision de
#: Fabien : « on n'introduit pas de francais, on traduit l'ensemble »). Traduire mes deux axes
#: neufs seuls aurait laisse un demi-vocabulaire — pire que l'ancien, cf. la regle du JS.
#: 2653 au 1er releve du 19/09 ; -6 par la 1re passe de renommage du meme jour
#: (`annoncer_telechargement` -> `warn_if_weights_missing`, `SEUIL_ANNONCE_GO` ->
#: `SIZE_MENTION_THRESHOLD_GB`, `cle_catalogue` -> `catalog_key` : 39 occurrences) ; -3 par la
#: regle des jumeaux ; -30 le soir meme, quand les jumelles bac a sable (code GENERE, gitignore)
#: sont sorties du perimetre — le compte doit etre le MEME sur un clone que sur ce disque.
BUDGET_TEST_CLASSES = 135   # noms de classes `*Test` (137 le 07/12 : les classes d'`ISOLATION` retirées ; 132 → 138 le 10/11 : le même affûtage que BUDGET_CODE ; 133 avant la 1re bascule ; 132 le 27/09 : deux classes françaises du jour renommées, une anglaise « …Declares… » renommée hors du radical `declar` ; le 12/10, le dépassement à 138 soldé de la même façon : six classes anglaises sur `declares`, `retires`, `journal`, `ensemble`)
BUDGET_TEST_NAMES = 1300    # 1302 → 1300 le 25/12 (styles) : deux gardes des familles de skills réécrites pour la sixième et nommées en anglais (`tests_skills_catalog`) ; 1305 → 1304 le 21/12 : `test_une_specialite_declaree_s_affiche_aussi` (`tests_taxonomie_ollama`) part avec l'affichage de la spécialité retirée ; 1306 → 1305 le 15/12 : `test_un_server_path_qui_remonte_hors_de_media_est_refuse_403` (`synthesizer/tests.py`) part avec la route qu'il gardait, `import_individual_from_path` (R297), mesuré fichier par fichier contre HEAD ; 1307 → 1306 le 08/12 : `test_niveau_par_defaut_du_profil_est_applique` (`tests_memory`) réécrit pour la décision inverse — un geste sans niveau va au RAG privé, R292 ; 1311 → 1310 le 04/12 : le registre d'un kind est celui qui liste ses éléments (`wama_data/tests_registres`), test réécrit en anglais avec la règle ; 1312 → 1311 le 01/12 (soir) : `test_publier_vers_un_ancetre_est_refuse` (`tests_memory`) réécrit pour sa décision inverse — un document du RAG se partage par le geste commun, toute unité qui couvre le compte — et nommé en anglais, mesuré fichier par fichier contre HEAD (l'arbre mesure 1312 : +1 net dans `tests_assistant_surfaces.py`, travail NON COMMITÉ d'une autre session — trois noms neufs en « refused », racine `refus`) ; 1313 → 1312 le 01/12 : la garde « le registre publie les skills de PROMPT » (`tests_skills_catalog`) remplacée par sa décision inverse, nommée en anglais ; 1315 → 1313 le 25/11 : quatre tests de l'appartenance à plusieurs unités (`tests_memory`) réécrits pour l'unité principale seule et nommés en anglais ; 1317 → 1315 le 14/11 (ses tests remplacés par ceux de la porte commune) ; 1286 → 1317 le 10/11 : le même affûtage que BUDGET_CODE ; 1288 → 1286 le 05/11 : deux tests de la dédup par famille réécrits en anglais (règle par emplacement) ; 1289 → 1288 le 04/11 : `test_le_budget_interroge_la_sonde_PAR_PROCESS` remplacé par `test_the_budget_asks_what_the_card_does_not_see_yet` ; 1290 → 1289 le 29/10 : `test_apply_refuses_…` (homographe `refuses`, de ma main le 21/10) renommé hors du radical ; 1291 → 1290 le 28/10 (soir) : `test_choix_voix_…` remplacé par deux tests anglais ; noms de methodes `test_*` — 1291 le 18/10 (`test_accueil_garde_son_volet_pour_le_seul_avatar`, devenu faux par la décision du jour — le volet de l'accueil porte aussi les réglages de l'assistant — renommé en anglais ; le dépassement mesuré à 1293 vient d'ailleurs : aucun nom relevé dans les fichiers de test de la session) ; 1292 le 17/10 (la même garde : `test_toute_app_qui_groupe_par_nature…` → `test_an_app_that_sets_a_nature_on_the_batch_groups_by_it`) ; 1293 le 15/10 (les 28 noms de `tests_cloud_models` renommés par le rôle `task` de wama-dev-ai, supervisés : le dépassement à 1309 soldé) ; sur 2872 (44 %) ; 1294 avec les jumelles ; 1314 avant le 22/09 ; 1311 le 27/09 (calé à la MESURE) ; 1310 le 29/09 (`test_l_absence_de_moteur_declare_reste_NON_condamnee` réécrit en anglais avec la règle qu'il gardait) ; 1301 le 12/10 (le dépassement à 1336 soldé : 35 phrases ANGLAISES nées depuis le 29/09 heurtaient un homographe de la liste noire — `declares`, `refuses`, `retires`, `journal`, `poses`, `categories` — renommées hors du radical ; 9 de mieux que le budget, d'autres sessions en avaient soldé)
#: -1 le 2026-09-20, cale a la MESURE. ⚠ Je n'attribue pas ce -1 : plusieurs instances renomment
#: en parallele ce soir, et mes propres tests neufs sont nommes en anglais (donc ils n'ajoutent
#: rien). Le budget se cale sur ce qu'on MESURE, pas sur ce qu'on croit avoir fait.
#: Ce que coute l'uniformisation complete, pour memoire : 4033 (4084 au 1er releve —
#: le premier fichier de tests ecrit APRES la bascule a deja rendu 3 noms).
#: -8 code le 2026-10-04 (2678 -> 2670, MESURE sur un worktree de HEAD apres `82a82606`) : le
#: moteur de l'anonymizer reecrit en detecteur a perdu ses identifiants francais (passe de
#: floutage retiree). Les deux budgets de noms de tests restent DEPASSES par d'autres sessions.
BUDGET_TOTAL = BUDGET_CODE + BUDGET_TEST_CLASSES + BUDGET_TEST_NAMES


def _words(name: str):
    """Les mots d'un identifiant (snake_case, camelCase, SCREAMING_CASE), en minuscules."""
    spaced = re.sub(r'(?<!^)(?=[A-Z][a-z])', '_', name)
    return [w for w in spaced.lower().split('_') if w]


def is_french(name: str) -> bool:
    if not name or name in ALLOWED:
        return False
    if ACCENTED.search(name):
        return True
    return any(w in FRENCH_WORDS for w in _words(name))


def is_test_class(kind: str, name: str) -> bool:
    return kind == 'class' and (name.endswith('Test') or name.endswith('Tests'))


class _Collector(ast.NodeVisitor):
    """Les identifiants DEFINIS par un fichier — jamais ceux qu'il consomme (une API tierce
    francaise ne doit pas etre comptee contre nous a chaque appel)."""

    def __init__(self):
        self.found = []          # (kind, name, line)

    def _see(self, kind, name, line):
        if is_french(name):
            self.found.append((kind, name, line))

    def visit_FunctionDef(self, node):
        if not node.name.startswith('test_'):        # seule exception de la doctrine
            self._see('function', node.name, node.lineno)
        args = node.args
        for a in (*args.posonlyargs, *args.args, *args.kwonlyargs):
            self._see('argument', a.arg, a.lineno)
        self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        self._see('class', node.name, node.lineno)
        self.generic_visit(node)

    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Store):
            self._see('variable', node.id, node.lineno)
        self.generic_visit(node)

    def visit_alias(self, node):
        if node.asname:
            self._see('import', node.asname, getattr(node, 'lineno', 0))
        self.generic_visit(node)


def python_files(base: Path):
    """Les `.py` du périmètre. Les jumelles bac à sable (`wama/<app>_NN/`, forme
    `sandbox.LABEL_RE`, gitignorées) en sont EXCLUES comme partout ailleurs (grille, export,
    `doc_facts`) : du code GÉNÉRÉ, copie d'une app déjà comptée — et absent d'un clone. Mesuré
    le 19/09 : 4 jumelles sur ce disque pesaient 7 noms de tests dans le budget, qu'un worktree
    de HEAD ne retrouvait pas (1287 contre 1294) — un budget doit se mesurer pareil partout."""
    from wama.common.sandbox import LABEL_RE
    for root in ROOTS:
        folder = base / root
        if not folder.is_dir():
            continue
        for path in sorted(folder.rglob('*.py')):
            if any(part in SKIPPED for part in path.parts):
                continue
            if LABEL_RE.match(path.relative_to(folder).parts[0]):
                continue
            yield path


def scan_test_names(base: Path):
    """(francais, total) parmi les methodes `test_*` — la dette que le budget n'attrape PAS.

    Les noms de tests sont la seule exemption de la doctrine (« il se lit dans un rapport
    d'echec ») : ils ne sont donc pas dans `scan`. Mais ils EXISTENT, en nombre, et Fabien veut
    savoir ce que couterait de les uniformiser : ce releve le dit sans rien bloquer.
    """
    french, total = [], 0
    for path in python_files(base):
        try:
            tree = ast.parse(path.read_text(encoding='utf-8'))
        except (SyntaxError, UnicodeDecodeError):
            continue
        rel = path.relative_to(base).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name.startswith('test_'):
                total += 1
                if is_french(node.name):
                    french.append((rel, node.name, node.lineno))
    return french, total


def roots_of(by_file):
    """Radical francais -> nombre d'identifiants qui le portent. C'est l'outil de PILOTAGE :
    20 radicaux couvrent 56 % des 2653 (mesure du 2026-09-19, 605 noms distincts), donc une
    passe PAR RADICAL solde la dette par tranches nettes au lieu de fichier par fichier."""
    counter = Counter()
    for found in by_file.values():
        for _, name, _ in found:
            for word in _words(name):
                if word in FRENCH_WORDS:
                    counter[word] += 1
    return counter


def scan(base: Path, with_test_classes: bool = False):
    """(total, par fichier, compteur de noms) — le relevé complet, sans rien écrire."""
    by_file, names, total = {}, Counter(), 0
    for path in python_files(base):
        try:
            tree = ast.parse(path.read_text(encoding='utf-8'))
        except (SyntaxError, UnicodeDecodeError):
            continue                      # un fichier illisible se signale ailleurs (py_compile)
        collector = _Collector()
        collector.visit(tree)
        kept = [f for f in collector.found
                if with_test_classes or not is_test_class(f[0], f[1])]
        if kept:
            rel = path.relative_to(base).as_posix()
            by_file[rel] = kept
            total += len(kept)
            for _, name, _ in kept:
                names[name] += 1
    return total, by_file, names


def counts(base: Path) -> dict:
    """Les TROIS comptes, additifs — c'est la seule lecture dont la commande et le test ont
    besoin, et elle evite de rescanner trois fois dans trois endroits differents."""
    code, by_file, names = scan(base, with_test_classes=False)
    with_classes, _, _ = scan(base, with_test_classes=True)
    test_names, test_methods = scan_test_names(base)
    return {'code': code, 'test_classes': with_classes - code,
            'test_names': len(test_names), 'test_methods': test_methods,
            'total': with_classes + len(test_names),
            'by_file': by_file, 'names': names, 'test_name_hits': test_names}


class Command(BaseCommand):
    help = ("Compte les identifiants de code en francais — TROIS budgets qui ne peuvent que "
            "DESCENDRE (code, classes de test, noms de tests). Sort en 1 si l'un est depasse.")

    def add_arguments(self, parser):
        parser.add_argument('--detail', action='store_true',
                            help='Liste fichier:ligne de chaque identifiant releve.')
        parser.add_argument('--json', action='store_true', help='Sortie machine.')
        parser.add_argument('--top', type=int, default=15,
                            help='Nombre de fichiers les plus charges a afficher (defaut 15).')
        parser.add_argument('--by-root', action='store_true',
                            help="Classement des RADICAUX francais (outil de pilotage : une "
                                 "passe de renommage par radical, la plus rentable d'abord).")
        parser.add_argument('--test-names', action='store_true',
                            help='Liste les noms de methodes `test_*` en francais (fichier:ligne).')

    def handle(self, *args, **options):
        base = Path(settings.BASE_DIR)
        measured = counts(base)
        by_file, names = measured['by_file'], measured['names']
        #: (libelle, mesure, budget) — les trois s'additionnent, et chacun se solde a son rythme.
        lines = (('code (production + tests hors noms)', measured['code'], BUDGET_CODE),
                 ('noms de classes `*Test`', measured['test_classes'], BUDGET_TEST_CLASSES),
                 ('noms de methodes `test_*`', measured['test_names'], BUDGET_TEST_NAMES))

        if options['json']:
            self.stdout.write(json.dumps(
                {'code': measured['code'], 'test_classes': measured['test_classes'],
                 'test_names': measured['test_names'], 'total': measured['total'],
                 'budgets': {'code': BUDGET_CODE, 'test_classes': BUDGET_TEST_CLASSES,
                             'test_names': BUDGET_TEST_NAMES, 'total': BUDGET_TOTAL},
                 'test_methods': measured['test_methods'], 'files': len(by_file),
                 'by_file': {f: len(v) for f, v in by_file.items()},
                 'names': names.most_common(40)}, ensure_ascii=False, indent=2))
        else:
            self.stdout.write(f"{measured['total']} identifiant(s) de code en francais "
                              f"(budget {BUDGET_TOTAL}) :")
            for label, seen, budget in lines:
                verdict = '✓' if seen <= budget else '✗'
                self.stdout.write(f"  {verdict} {label:38} {seen:5} / {budget}")
            share = 100 * measured['test_names'] // max(measured['test_methods'], 1)
            self.stdout.write(f"    ({measured['test_methods']} methodes de test au total, "
                              f"{share} % nommees en francais)")
            self.stdout.write(f"\n  {len(by_file)} fichier(s) portent du code francais :")
            for rel, found in sorted(by_file.items(), key=lambda kv: -len(kv[1]))[:options['top']]:
                sample = ', '.join(sorted({n for _, n, _ in found})[:5])
                self.stdout.write(f"  {len(found):4}  {rel:58} {sample}")
            if options['by_root']:
                roots = roots_of(by_file)
                self.stdout.write("\n  radical         porte par   cumul")
                seen_total = 0
                for word, n in roots.most_common(25):
                    seen_total += n
                    self.stdout.write(
                        f"  {word:14} {n:9}   {100 * seen_total // max(measured['code'], 1):4} %")
                self.stdout.write(f"  ({len(roots)} radicaux pour {len(names)} noms distincts — "
                                  f"une passe PAR RADICAL solde par tranches nettes)")
            if options['detail']:
                for rel, found in sorted(by_file.items()):
                    for kind, name, line in found:
                        self.stdout.write(f"{rel}:{line}: {kind} {name}")
            if options['test_names']:
                for rel, name, line in measured['test_name_hits']:
                    self.stdout.write(f"{rel}:{line}: test {name}")

        over = [(label, seen, budget) for label, seen, budget in lines if seen > budget]
        if over:
            for label, seen, budget in over:
                self.stderr.write(f"\n✗ BUDGET DEPASSE — {label} : {seen} > {budget}")
            self.stderr.write(
                "Un identifiant de code se nomme en ANGLAIS (AGENTS.md, decision du 2026-09-19 : "
                "les tests aussi) — le remede est de renommer, JAMAIS de relever un budget. "
                "`--detail` / `--test-names` disent lesquels ; `git diff` dit lesquels sont de vous.")
            raise SystemExit(1)

        slack = [(label, budget - seen) for label, seen, budget in lines if seen < budget]
        if slack:
            for label, gain in slack:
                self.stdout.write(self.style.SUCCESS(
                    f"✓ {label} : {gain} sous le budget — le descendre verrouille ce gain "
                    f"({Path(__file__).name})"))
        else:
            self.stdout.write(self.style.SUCCESS("✓ les trois budgets sont tenus, sans marge"))
