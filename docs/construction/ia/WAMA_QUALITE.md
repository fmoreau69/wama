# WAMA_QUALITE.md — la boucle qualité des modèles : confrontation, mesure interne, auto-amélioration

> **Référence unique du domaine « qualité des modèles et des résultats »** — créée le 2026-09-16 à la
> demande de Fabien : *« ce qu'il manque avant de lancer quoi que ce soit, c'est une cartographie
> complète des méthodes de confrontation des modèles par types de tâches/modèles, la définition
> précise des méthodes, et comment les utiliser à la fois pour la mesure interne (évaluer les
> modèles) et pour l'auto-amélioration quand c'est possible. La voie complémentaire est le
> réentraînement ou le finetuning hors de WAMA, contrôlé et exécuté depuis WAMA. »*
>
> Jusqu'ici ce domaine n'avait pas de fichier : le plan acté vivait dans
> `WAMA_APP_GENERATION_ROUTE.md §F4b` (« la donnée de qualité reste le maillon faible »), les
> garde-fous dans `ROADMAP.md §16.5`, l'ordre de construction dans `ROADMAP.md §16.7`, la
> divergence dans `wama/transcriber/TRANSCRIBER_CORRECTION.md §8`, et le récit dans les `§REPRISE`
> de `PROJECT_STATUS.md`. Ce fichier les **relie** ; il ne les recopie pas : chaque section renvoie
> à la source qui fait autorité sur son point, et ne porte que ce qui n'était écrit nulle part —
> la carte des méthodes, la matrice tâche × méthode, la chaîne fonctionnelle complète et ses
> décisions ouvertes.
>
> ⚠ **Rien de ce document n'est un chantier lancé.** Il précise la démarche pour y voir clair
> (état ✅/🔄/⏳ mesuré au code le 2026-09-16). Ce qui a été **retiré** en l'écrivant : « l'idée 3 »
> du 14/09 (une rubrique de tests par rôle pour les seuls LLM, reprise de llmfit) — trop étroite,
> et à côté de la route actée : elle survit ici comme UNE métrique objective possible (§2, M3),
> pas comme un chantier.
>
> Langue : ce document est en français (doc de construction). Les identifiants, les clés d'échelle
> et les prompts internes sont en **anglais** (`AGENTS.md §nommage` ; l'anglais est le pivot
> interne des consignes, `ROADMAP.md §10.B`). Les **données** du labo sont en français : c'est un
> fait sur les jeux d'échantillons, pas sur la langue des outils.

---

## 0. Où ça se place — trois boucles, une échelle, trois garde-fous, un ordre

**Trois boucles distinctes, à ne pas confondre** (elles partagent des méthodes, pas des verdicts) :

| boucle | question | ce qu'elle produit | consommateur |
|---|---|---|---|
| **A — qualité du MODÈLE** | ce modèle est-il meilleur que cet autre, sur cette tâche ? | un **indice par tâche et par modèle** (échelle nommée, population, version du protocole) | la **sélection** (`model_selector._quality_scalars`, 3ᵉ étage) et les cards du model_manager |
| **B — qualité du RÉSULTAT** | cette sortie-là répond-elle à la demande ? | un **signal d'attention** sur un item (à revoir / probablement juste) | l'utilisateur (heatmap, inspecteur), jamais un rejet automatique |
| **C — amélioration** | qu'est-ce qui, hors le modèle, ferait mieux ? | une **variante d'un levier** (skill, contrat, paramètre, contenu RAG, glossaire) ou un **déclenchement** d'apprentissage hors WAMA | l'humain qui valide ; WAMA qui déclare, déclenche, réingère |

**L'échelle des signaux** (déjà câblée pour A, `wama/model_manager/services/model_selector.py`
`_quality_scalars`) : *a priori structurel* (`model_quality.py`) < *banc tiers confronté*
(`benchmark_sync.py`, échelles AA / Arena / Open ASR / MTEB) < **mesure interne** (~~vide aujourd'hui~~
branchée le 2026-10-14 : `model_selector._internal_values`, `model_selector.py:195`, lu en tête de
`_quality_scalars` `:283` — §4.1 / §5 ⑨ ; corrigé le 2026-10-31).
Règle intangible : **on ne compare que des valeurs qui partagent la même échelle** ; jamais
deux échelles mélangées, jamais de min-max qui inventerait une équivalence
(`benchmark_sync.percentile_rank` : le rang, pas le score).

⚠⚠ **PRÉCISION DU 2026-09-26 (demande de Fabien) — « la même échelle » ne veut pas dire
« tout le lot ».** Cette règle s'appliquait jusque-là en TOUT OU RIEN : un seul modèle non
mesuré faisait tomber l'étage pour tout le monde, et le dernier repli est la **VRAM**,
c'est-à-dire la TAILLE. Mesuré sur le tirage de développement : `albert:gpt-oss-120b`, sans
score coding, suffisait à faire préférer `qwen3.6:35b` (coding 41,9 — 23 Go) à
`qwen3.8:latest` (coding **58,2** — 17 Go), meilleur *et* plus léger. Un étage se juge
désormais sur le **sous-ensemble qu'il couvre** : le modèle non mesuré perd sa place au
classement, il ne la fait plus perdre aux autres. La règle des deux échelles est intacte —
l'étage banc tiers exige toujours une échelle UNIQUE sur le sous-ensemble mesuré.
⭐ *Un lot ne se juge pas au modèle qu'on n'a pas mesuré.*

⭐⭐ **BANCS FIABLES DÈS LA SOURCE (2026-10-10, demande de Fabien : « compléter les sources de
benchmark et régler les problèmes dès la prospection/installation, de façon universelle et
centralisée — ensuite l'évaluation interne »).** Mesuré ce jour-là par une synchronisation à
blanc du catalogue : **27 modèles sur ~160 installés ou distants avaient un banc**. Trois trous
STRUCTURELS, tous dans `benchmark_sync` (aucun chiffre ne manquait d'abord) :
1. **la chaîne** — la synchro ne tournait qu'au bouton ou après une prospection : un modèle
   installé n'avait pas de banc. ✅ Mis en file à l'INSTALLATION (`model_installer.queue_benchmarks`,
   dans le corps unique des deux chemins d'installation), synchro chaque nuit (`benchmarks-refresh`),
   cache disque des sources (`logs/benchmarks/source_*.json`, 24 h — le quota gratuit d'AA est de
   100 requêtes par jour) ;
2. **l'identité** — l'appariement exigeait « famille + version », règle née pour les LLM : 21
   modèles média (`kokoro`, `canary-1b-v2`, `vibevoice-asr`…) étaient innommables alors que des
   sources publient le dépôt exact. ✅ Appariement par **DÉPÔT exact** (`platform_ref`, modèle canonique
   d'une quantification — `quantized_base` depuis le 2026-10-27, `hf_id` avant —, clé `huggingface:` / `proposed:hf:`) avant la famille + version, source par source — inchangée
   par ailleurs. Mesuré avant/après : **0 appariement déplacé ou perdu**, 3 gagnés (Canary,
   Parakeet sur Open ASR français ; bge-m3 d'Albert sur MTEB), innommables 21 → 8 ;
3. **les sources** — ✅ les **classements des jeux de référence OFFICIELS du Hub**
   (`/api/datasets?filter=benchmark:official`, 49 jeux ; `/api/datasets/<jeu>/leaderboard` rend
   dépôt, valeur, sens, `verified`, source) : olmOCR-Bench, MDPBench, Real5-OmniDocBench,
   ParseBench pour l'OCR ; ✅ la musique d'AA (chansons, instrumental). Total mesuré : **31**
   installés appariés (LightOnOCR-2 d'Albert, 83,2 sur olmOCR-Bench), et parmi les candidats
   GLM-OCR (75,2).
4. **la fiabilité** — ✅ chaque banc porte `provenance` (`independent` : même protocole pour tous —
   AA, Arena, Open ASR, MTEB ; `verified` ; `self_declared` : ce qu'un auteur publie) et
   `matched_by` (`alias` / `repo` / `identity`), affichés au détail du model manager. Une valeur
   auto-déclarée porte l'index seulement si aucun banc indépendant n'apparie le modèle (dernière
   priorité), et **n'a pas de rang centile** : le rang est l'étage qui compare des échelles
   différentes, il ne met pas la parole d'un auteur au niveau d'une mesure tierce.

Ce qui reste, et pourquoi :
- **aucune source tierce neutre** pour la détection, la segmentation, l'agrandissement, le
  débruitage, la synchronisation labiale, la voix (hors Elo AA) — c'est l'évaluation INTERNE
  (§3, matrice), qui reprendra le patron du transcriber (lot d'évaluation avec référence) ;
- ⚠ AA `speech-to-text` (gratuit) **non branché, mesuré** : `aa_wer_index` n'y prend que 4
  valeurs (Whisper Large v2 et v3 y valent tous deux 0) — une note qui ne distingue rien ;
- des **équivalences à confirmer par un humain** (`ALIAS`) : `ollama:glm-ocr:latest` ↔
  `zai-org/GLM-OCR` (la page Ollama ne nomme pas le dépôt d'origine), `composer:minimax-music3`
  ↔ « MiniMax Music 3.0 » ; « MusicGen » chez AA ne dit pas sa taille — jamais apparié ;
- ⚠ **identité fausse à la source** : `reader:olmocr` déclare `allenai/olmOCR-7B-0225-preview`
  (olmOCR v1, février 2025) sous le nom « olmOCR-2 7B » — le 82,4 d'olmOCR-Bench est celui de
  `allenai/olmOCR-2-7B-1025`. La mise à niveau passe par l'assistant (prospection, installation).
  ✅ *(2026-10-29, décision de Fabien)* olmOCR-2 installé par l'outil de l'assistant depuis sa
  proposition de successeur (`huggingface:allenai/olmOCR-2-7B-1025`, poids pleins BF16), servi par
  le backend olmOCR comme sa fiche le prescrit (1288 px, consigne v4 de la boîte à outils, en-tête
  YAML retiré) ; la ligne `reader:olmocr` dit désormais ce qu'elle est (v1 « preview »).
  ⚠ *Même jour, plus tard (ajouté le 2026-10-31)* : la v1 est RETIRÉE (`REMOVAL_LEDGER R190`,
  succession `supersede_model`) — `reader:olmocr` n'est plus une ligne active, son identifiant est
  redirigé vers olmOCR-2 (`reader/utils/model_config.py:69-71`, `RETIRED_IDS`).
  ⚠ Il n'a AUCUNE note : le classement officiel d'olmOCR-Bench sur le Hub ne liste aucun olmOCR, son
  82,3 n'est que sur sa fiche — le tirage ne le retient donc pas (choix manuel possible). Le remède
  est la mesure interne ; une note déclarée depuis une fiche serait un mécanisme neuf (décision).
- ⚠ **couverture partielle d'un lot** : un étage se juge sur le sous-ensemble couvert (règle du
  26/09), donc un SEUL modèle noté passe devant les autres à tout curseur — c'est ce qui fait
  tirer GLM-OCR (seul porteur d'un a priori structurel) au reader, qualité max comprise.
  Compléter les sources réduit ce cas ; il ne l'annule pas.
  📏 **Mesuré le 2026-10-29** (question de Fabien : « olm-ocr n'est jamais prévu, toujours
  glm-ocr »), tirage réel du compte de Fabien, budget fixé, curseur 0 / 50 / 100 — le curseur est
  INERTE dans cinq apps, un seul modèle du lot portant un banc tiers :
  reader → glm-ocr (75,2 sur olmOCR-Bench, seul noté ; chandra-ocr-2 installé n'a pas hérité du
  85,8 de son modèle d'origine — sa ligne n'a pas de `quantized_base`, alors que la carte du dépôt
  GGUF déclare `base_model:quantized:datalab-to/chandra-ocr-2` ; olmOCR n'a aucune note et sa
  fiche est encore la v1 « preview » — *v1 retirée le même jour, R190, cf. ci-dessus*) ; transcriber et describer → whisper (seul noté, et c'est
  aussi le meilleur MESURÉ sur entretiens) ; composer → minimax-music3 (banc AA par `ALIAS` depuis
  le 10/10 : il écrase les a priori déclarés — **régression** du constat du 03/10 plus bas,
  « rapide → MusicGen Small, qualité → YuE2 ») ; enhancer → 4xNomosUni. Vivant : synthesizer,
  avatarizer, imager, anonymizer.
  ⚠ Écrire « un étage ne classe que s'il compare au moins deux modèles » a été ESSAYÉ ce jour et
  retiré sans commit : le tirage retombait sur la TAILLE (FrWhisper, 7,4 Go et aucune note, devant
  Whisper). Le remède est la **mesure interne sur corpus** (§4.1, catégorisée §4.4 — l'OCR
  imprimé et manuscrit ne se comparent pas ensemble), Fabien le rappelle : *« une mesure réelle
  sur un corpus est nécessaire pour un tirage automatique de qualité »*.
  ✅ **Le même jour, l'héritage des versions QUANTISÉES** (décision de Fabien : *« il faut bien
  faire hériter la note aux versions quantisées, mais garder la précision qu'ils sont quantisés
  au tirage »*). L'héritage existait (`quantized_base`, appariement par dépôt depuis le 27/10) ;
  le LIEN n'était posé que si l'installation le recevait de la prospection. Désormais
  `provenance.huggingface_identity` le lit sur la carte (étiquette `base_model:quantized:`), avec
  la reprise sur 429 de la prospection, et ne le retient que si le dépôt porte le NOM COMPLET du
  modèle d'origine (`prospector.names_the_same_model`, le filtre strict des variantes) — le Hub
  déduit `quantized` des fichiers et nommait le socle d'un affinage (`Qwen3-Embedding-4B-GGUF` →
  `Qwen3-4B-Base`, `olmOCR-2-7B-1025-FP8` → `Qwen2.5-VL-7B-Instruct`). 17 lignes reliées par
  `set_identity` (passage à blanc relu avant), `sync_benchmarks` : chandra-ocr-2 Q6_K hérite du
  85,8. La PRÉCISION (`AIModel.quantization`, relevée par la synchronisation d'Ollama qui la lisait
  déjà pour l'a priori) est dite dans la prévision : « Prévu : … · Q6_K (4.8 Go) ». Remesuré :
  reader → glm-ocr (F16) au curseur 0, chandra-ocr-2 (Q6_K) à 50 et 100. Composer, transcriber
  inchangés.
  ✅ **Le même jour, les TABLEAUX OFFICIELS comme sources de bancs** (décision de Fabien : *« pour 2,
  les tableaux officiels »*) — `benchmark_sync` lit le classement français de Linagora et des
  tableaux d'auteurs déclarés et figés à un commit (`PROSPECTION_PIPELINE §Session du 2026-10-29`
  point 5). 30 notes neuves : olmOCR-2 a son 82,3 sur l'échelle d'olmOCR-Bench (le « mécanisme
  neuf » attendu plus haut est celui-là), Kyutai et LinTO un WER français, 27 YOLO leurs scores
  COCO/ImageNet/DOTA. olmOCR v1 est RETIRÉ, olmOCR-2 lui succède (`succession.py`, R190).
  Remesuré : reader → glm-ocr à 0 et 25, chandra-ocr-2 de 50 à 100 (olmOCR-2 classé derrière,
  82,3 contre 85,8, et plus lourd). Transcriber → whisper à tous les crans : ce n'est plus « le
  seul noté », c'est sa PRIORITÉ déclarée (`options_resolution`, whisper → vibevoice → qwen), tirée
  de la mesure sur entretiens — les notes ne la remplacent pas, et c'est voulu.

⚠ **Et LOCAL ≠ DISTANT sur l'axe de la VRAM** (même demande). Un modèle distant a
`vram_gb = 0` : le repli en faisait mécaniquement le **pire** du lot, et le terme de coût du
curseur le pénalisait comme s'il était le plus lourd. Ce sont deux absences différentes —
« pas mesuré » (inconnu, prudence — garde du 02/09) et « n'en consomme pas ici » (hors
sujet). La distinction se lit maintenant sur le champ DÉCLARÉ `AIModel.execution`
(`model_selector.is_cloud`), jamais devinée d'un `vram_gb`.

⭐⭐ **ET LE SÉLECTEUR N'ARBITRE PAS local/distant — l'UTILISATEUR le définit** (recadrage de
Fabien, 26/09). `UserProfile.cloud_policy` a trois niveaux (100 % local / cloud si WAMA est
saturé / cloud autorisé), appliqués **à l'ADMISSION** par `allowed_cloud_keys` →
`select_model(cloud_keys=…)`, et `dev_cloud_keys` y ajoute la souveraineté
(`external_sources.hosting == 'sovereign'`). Un distant qui atteint le classement a donc
**déjà** été autorisé : lui opposer là une préférence pour le local trancherait une seconde
fois, ailleurs, une question déjà tranchée. *(Écrit puis retiré le même jour : j'avais encodé
exactement cette préférence cachée.)* Son coût sur la carte est donc **0** — une mesure, pas
une faveur.
✅ **Complété le 2026-12-24, décision de Fabien : « Dans tous les cas, un distant gagne sur un
local. »** L'utilisateur admet toujours (`cloud_policy`) ; le lot ENTIER est classé d'abord, et
un local retenu cède au meilleur des distants admis (`model_selector._remote_first`, appliquée par
`select_model._pick` ; gardes `tests_cloud_models.NonRegressionTest.test_an_admitted_remote_wins_over_a_better_local`
et `test_a_remote_that_wins_the_whole_lot_is_kept`). ⚠ Première écriture du jour : les locaux
retirés AVANT le classement — la photo, règle seule neutralisée, a montré 84 tirages d'OCR du Reader
passés de LightOnOCR (gagnant de la mesure WAMA) à Gemma 4 31B (rang centile des bancs tiers) : les
locaux retirés emportaient les modèles mesurés qui faisaient comparer l'étage interne. Corrigé le
soir même ; remesuré : seuls les 42 tirages local → distant changent — la règle
que l'assistant suivait déjà (`development_models.responsive_lot`). Le local reste le recours sans
distant admis (100 % local, « cloud si saturé » tant que rien ne sature) et la relève d'un distant
qui tombe. Mesuré le jour même avant la règle : 42 tirages sur les 402 où un distant était admis
retenaient un local (qwen4, qwen3.8 aux curseurs 85 et 100 — describer, reader, transcriber, writer).
Revérification à neuf du soir (2026-12-24) : le tirage DIT désormais quel local a cédé
(`report['remote_over_local']`, porté à la photo des tirages) ; et le modèle que l'assistant GARDE
(`assistant_engine.kept_turn_model`) n'est plus repris quand c'est un local et qu'un distant admis est
au lot (garde `tests_assistant_surfaces.ChoixDuModeleTest.test_the_kept_model_stays_unless_an_admitted_remote_waits_for_a_kept_local`).
⚠ Un palier de PRIORITÉ explicite d'une app (`priority`) passe avant la règle : un palier qui ne
porte que des locaux ne voit pas de distant — une préférence DÉCLARÉE, laissée telle quelle.

⭐ **LE RANG CENTILE EST BRANCHÉ (2026-09-26, demande de Fabien)** — c'est l'étage qui
permet de comparer un modèle local et un distant sans rien inventer. `percentile_rank` était
écrit depuis le **2026-09-01** pour exactement cette question, calculé et **stocké** à chaque
synchro… et la sélection ne le lisait pas : mesuré le 26/09, **55 modèles mesurés sur 55** en
portent un, sur 11 échelles. Un lot mixte (Albert en `aa_intelligence_index`, Anthropic en
`arena_elo_text`, Ollama en `aa_intelligence_index`) tombait donc d'un cran — et le cran
d'après est la TAILLE. Ordre des étages : sous-indice de domaine → **valeur brute à échelle
unique** → **valeur sur une échelle COMMUNE** (ajouté le 2026-10-30, décision de Fabien : des
porteurs différents, mais une échelle que tout le lot mesuré porte aussi — l'Arena derrière un
porteur AA ; la synchro écrit toutes les échelles d'un modèle, `benchmark_meta['scales']`, lues par
`benchmark_sync.common_scale_values`) → **rang centile (inter-échelles)** → a priori → VRAM (local
seulement). → *Depuis le 2026-12-20 (M8 marche 2, §10.13) : l'**indice unifié** s'insère après le
sous-indice — la capacité tirée des notes brutes de tous les bancs d'une famille servie, sur un
ancrage figé (`unified_index.lot_capacities`, étage `unified`) ; les étages ci-dessus restent pour
les familles qu'il ne sert pas (`PROSPECTION_PIPELINE`, « Indice unifié »).* Le rang vient
APRÈS la valeur brute, jamais avant : à échelle unique, le score exact dit plus que le rang. Il
ne perd personne au passage (il est écrit en même temps que `benchmark_index`, donc il couvre
le même sous-ensemble). ⚠ Ses deux réserves restent entières et se redisent partout où il
sert : il est **ordinal**, et il dépend de la **population de son banc**.
⭐ **Et chaque modèle s'y lit dans la population la PLUS PARTAGÉE du lot (2026-11-06, demande de
Fabien)** — l'étage lisait le seul rang du PORTEUR. Mesuré ce jour sur le tirage de l'assistant :
douze modèles notés comparaient trois populations, AA v5 (93 modèles, surtout frontière : Gemma 4
31B au 2,2ᵉ centile), AA v4 périmé (570) et l'Arena (302 : DeepSeek V4 Flash au 72,2ᵉ), alors que
l'Arena en notait huit et classait Gemma (1 443) devant DeepSeek (1 432) — le tirage retenait
DeepSeek. La synchro écrit désormais le rang de CHAQUE échelle indépendante (`scales[*]
.percentile_rank`, dans la population de sa source) ; `benchmark_sync.shared_percentile_values`
lit pour chacun le rang de l'échelle qui note le plus de modèles du lot (à égalité, la priorité des
sources), le rang du porteur pour une ligne synchronisée avant. C'est la règle de l'échelle
commune prolongée au sous-ensemble qu'une échelle couvre : deux modèles notés sur une même échelle
s'y comparent dans la même population, donc dans l'ordre de leurs valeurs ; le rang ne fait le
pont qu'avec ceux qu'elle ne note pas. Après la synchro réelle : Gemma 79,5 (Arena), DeepSeek 72,2,
le tirage revient à `albert:gemma-4-31b-it`. Gardes : `tests_signal_scale_subset.SharedPopulationRankTest`.
⏳ Reste vu au passage : le sous-indice `coding` (tirage de développement) n'est plus porté que
par des notes AA v4 PÉRIMÉES — AA v5 ne publie pas cette famille (`legal`, `engineering`…), donc
`ilaas:qwen-3.6-35b-instruct` (v4, 41,9) l'emporte sur une note qu'aucune source ne confirme plus.
✅ **Soldé pour le sous-indice le 2026-11-08** (question de Fabien : « pourquoi ce n'est pas qwen3.8
ou gemma 31b qui sont appelés ? Il faut utiliser les meilleurs modèles disponibles pour le codegen
et l'écriture des backends »). Mesuré sur son compte : deux candidats au niveau développement
(qwen-3.6, périmée depuis le 02/11, et gpt-oss par déclaration), qwen3.8 27B et gemma-4-31b dehors
faute de `coding` — AA v5 ne publie plus cette famille (`logs/benchmarks/source_aa.json` : 94
entrées, aucune `coding`). Deux corrections : l'étage du sous-indice ne lit plus une note PÉRIMÉE
(`model_selector._quality_scalars`) — il ne classe que ceux qu'il couvre, donc une note périmée
seule y excluait toutes les mesures fraîches ; et le plancher de développement lit, sans score
coding frais, le rang centile de l'échelle la plus partagée du lot (`development_models.
DEV_RANK_FLOOR` = 55, étalonné sur les modèles que le plancher coding jugeait : même verdict sur
chacun). Le tirage passe de qwen-3.6 à gemma-4-31b (79,5ᵉ centile Arena), devant qwen3.8 (75,5ᵉ)
et DeepSeek V4 Flash (72,2ᵉ). Gardes : `tests_development_models.DevelopmentLevelReadsALivingMeasureTest`.
⚠ Une note périmée garde sa place aux étages inter-échelles (décision du 02/11) : la question du
2026-11-07 ci-dessous reste ouverte pour eux. *(Tranchée le 2026-12-05, voir plus bas : B.)*
📏 **Remesuré le 2026-11-08 au soir** (revérification demandée par Fabien) : sur les lots INSTALLÉS
de chaque type, plus aucune note périmée ne passe devant une note fraîche — `llm` : qwen3.8 (75,5ᵉ,
Arena) puis les trois notes v4 périmées (50,2 / 47,0 / 33,3) ; `diffusion` : SDXL et SD 1.5,
périmés, derniers. La question du 07/11 n'a donc plus de cas ; la décision du 02/11 (gardée,
marquée, comparée) tient telle quelle.
⚠ **Défaut du 08/11 vu le 2026-11-09, corrigé** (rôle `backend` d'ACE-Step, Albert injoignable) :
le relais a tiré `ilaas:qwen-3.6-35b-instruct`, et non gemma-4-31b chez ILaaS. Deux causes, mesurées
sur le compte de Fabien : ① le RANG d'admission se lisait sur le lot DISPONIBLE — sans Albert,
l'échelle la plus partagée basculait de l'Arena vers AA v5 et il ne restait qu'UN candidat
(qwen-3.6), le qwen3.8 LOCAL compris était sorti ; ② à couverture ÉGALE (lot ILaaS : AA v5 et
l'Arena notent chacune gemma et qwen-3.8), la priorité des sources donnait AA v5 — 94 modèles,
surtout frontière : gemma au 2,1ᵉ centile, qwen-3.8 au 23,4ᵉ — et le 58,1ᵉ d'une note AA v4
périmée (570) passait devant. Corrigé : le rang se lit sur tout ce que le compte PEUT lancer, la
panne n'écartant qu'au tirage (`development_models.development_candidates`,
`allowed_cloud_keys(available_only=False)`) ; à couverture égale, la population la plus LARGE
départage (`benchmark_sync.shared_percentile_values`). Remesuré : Albert en panne, quatre candidats
(gemma, qwen-3.6, qwen-3.8 chez ILaaS, qwen3.8 local), tirage `ilaas:gemma-4-31b` ; Albert là,
`albert:gemma-4-31b-it`. Gardes : `tests_development_models.AnOutageDoesNotChangeTheRankTest`,
`tests_signal_scale_subset.SharedPopulationRankTest.test_at_equal_coverage_the_larger_population_wins`.
✅ **2026-11-07** — `AIModel.best_installed` (le référentiel « concurrence » de la prospection) se
disait « même règle d'étage que la sélection » et n'en recopiait que trois étages : ni rang centile
(absent depuis son branchement du 26/09), ni mesure interne, ni repli VRAM. Il LIT désormais
`_quality_scalars` (gardes `tests_signal_scale_subset.BestInstalledReadsTheSelectorLadderTest`).
Mesuré sur le catalogue : `llm` passe de qwen3.8, gemma4:12b, translategemma à gemma4:12b,
qwen3.5:4b, gemma4:e4b — le même défaut que le tirage local, désormais vu aussi par la prospection
(une note v4 PÉRIMÉE au 50ᵉ centile de 570 modèles passe devant une note v5 fraîche au 17ᵉ de 93) :
⏳ décision de Fabien en attente (les notes périmées dans les tirages, 2026-11-07). `diffusion`,
`speech`, `vision`, `ocr` changent aussi d'ordre ; `vlm`, `embedding`, `audio` non.
📏 **Ce ⏳ n'a plus de cas — remesuré le 2026-11-10** (demande de Fabien : « vérifie si 51de73718
couvre D1 »). D1, posée le 07/11, demandait si une note périmée peut décider d'un tirage ; deux
réponses proposées : **A** lire les catégories de l'Arena (`coding`, `french`, `math`… — le parquet
les porte, la synchro ne lit que `overall`) comme sous-indices frais ; **B** une note périmée ne
passe jamais devant une note fraîche. Ce qui l'a soldée, sans A ni B : `51de73718` (08/11, l'étage
du sous-indice ignore une note périmée — le tirage de développement) et `018dfc734` (09/11, à
couverture égale la population la plus large départage — qwen3.8 se lit sur l'Arena, 302 modèles,
et non plus sur AA v5, 94). Mesuré en lecture seule sur le catalogue : `llm` installés locaux —
qwen3.8 75,2 (Arena, frais) puis gemma4:12b 50,2, qwen3.5:4b 47,0, gemma4:e4b 33,3 (AA v4,
périmés), translategemma sans note ; `best_installed('llm')` dans le même ordre ; `select_model
(model_type='llm')` → qwen3.8 au curseur qualité (100), qwen3.5:4b à 15 et à 50 (le curseur
arbitre la taille, pas la note). ⏳ **Ce qui reste, sans urgence et à Fabien** : B n'est pas une
RÈGLE — aucune note périmée ne passe devant une fraîche aujourd'hui parce que les valeurs le
donnent, pas parce que l'étage l'interdit (décision du 02/11 : gardée, marquée, comparée) ; et A
rendrait au sous-indice `coding` une mesure fraîche, ce qui demande d'abord que l'étage du
sous-indice vérifie l'échelle de CHAQUE note (il ne regarde que l'échelle du porteur).
Le rang du porteur, lui, n'est plus écrit qu'une fois : c'est l'entrée de sa propre échelle.
✅ **B est devenue une RÈGLE le 2026-12-05** (décision de Fabien : « on les garde à côté et on les
écarte »). Cas qui l'a relancée : sans modèle chargé, « Auto » rendait qwen3.5:4b (v4 retirée, 47ᵉ
centile sur 570) devant qwen3.8 (v5, 17ᵉ sur 138). Dès qu'un lot porte une note actuelle, les étages
inter-échelles ne lisent plus une note retirée que par son PONT (estimation sur une version actuelle
du même classement, ≥ 8 modèles notés des deux côtés) — `benchmark_sync.current_notes`, lu par
`_quality_ladder`, donc aussi par `best_installed`. Le niveau développement garde sa règle du 08/11
(un rang au-dessus d'un plancher, pas une comparaison). Avec : l'historique court des notes et le
pont. Mesure (648 tirages, 8 différences, toutes sur `qwen3.5:4b`) et détail :
`PROSPECTION_PIPELINE.md §Session du 2026-12-05`. A reste ouvert.
✅ **Le niveau développement suit le 2026-12-06** (accord de Fabien) — et un trou plus grave, vu en
le mesurant : AA v5 notait 7 modèles du parc contre 6 pour l'Arena, le rang d'admission se lisait
donc dans ses 138 modèles frontière (gemma-4-31b 2ᵉ centile, qwen3.8 17ᵉ) ; seuls deepseek-v4-flash
et gpt-oss (déclaré) restaient de niveau dev, et les 15 comptes sans distant n'en avaient AUCUN. Un
seuil ne compare pas deux modèles : chacun se lit désormais dans la population la plus LARGE de ses
échelles actuelles, une note retirée par son pont seulement (`benchmark_sync.admission_percentile_values`).
Mesuré : 15 comptes `[]` → `qwen3.8` ; 3 comptes : + gemma-4-31b (Albert, ILaaS), qwen-3.8, qwen3.8,
tirage deepseek → `albert:gemma-4-31b-it`. Le plancher des tours OUTILLÉS garde la note retirée qui
EXCLUT (une mesure ne devient pas bonne parce que son site l'a retirée) : inchangé sur les 18 comptes.
Gardes : `tests_development_models.AdmissionReadsTheWidestPopulationTest`,
`…AgentFloorTest.test_a_retired_measure_still_excludes`.
🔄 **2026-12-24 — plancher STRICT, et le même trou revenu avec Qwen4** (Fabien : *« utiliser les
quelques meilleurs modèles pour les tâches de dev avec un plancher strict. Le minimum est du niveau
de qwen 3.8, qwen 4, gemma-4-31b […] je ne veux pas perdre du temps à générer du code si c'est pour
qu'il soit à revoir systématiquement »* ; option (a) : *« un modèle choisi reste le même »*).
✅ Livré (`2aaee70bb`, revérifié le jour même) : un modèle CHOISI sous le niveau est REFUSÉ en le
disant (il était remplacé par le tirage) — à la surface (`dev_tools.role_model`) et en ligne de
commande (`role_utils.resolve_model`, qui ne contrôlait pas un modèle nommé) ; la raison dit la
VRAIE cause (sous le plancher, non lançable pour ce compte, source en panne) et nomme les modèles du
niveau. Un rôle lancé pour MESURER le modèle nommé (le banc de code, `code_bench.attempt_task`,
`development_models.ROLE_MEASURES_ENV`) n'y est pas soumis : sinon un modèle sans score ne serait
jamais mesuré — trouvé par le relecteur neuf de la revérification.
✅ *(relevé du 2026-12-26 : tranché le 25/12 (`5859882e6`, `development_models.py`), seuil à 74 et Qwen4
admis par déclaration ; reste l'admission lue sur l'indice unifié, qui retirera cette déclaration.)*
**Mesuré le 24/12 (fmoreau et `system`, 7 modèles lançables, tous locaux)** : seuls gemma-4-31B
QAT (rang 78,7, Arena texte, population 314) et qwen3.8 (74,8, Arena) passent ; **Qwen4 est EXCLU**
(rang 15,1 : noté par AA v5.1 seul, population de 93 modèles frontière, valeur 24,0), alors que
l'indice unifié le place DEVANT qwen3.8 (−0,945 contre −2,168). C'est la comparaison de rangs de
deux populations que le correctif du 06/12 croyait close : elle tenait tant que chaque modèle avait
une échelle large ; Qwen4 n'en a qu'une étroite. Proposition à trancher : l'admission lit l'échelle
COMMUNE (l'indice unifié, étage `unified` de la cascade), le seuil calibré pour que qwen3.8, Qwen4 et
gemma-4-31b passent — un nombre à mesurer avant d'être proposé. Restent hors du plancher strict,
signalés par le relecteur : un catalogue injoignable laisse passer le modèle nommé
(`role_utils.resolve_model`, repli assumé depuis le 22/09), et un fournisseur distant nommé à la main
sans modèle prend son modèle par défaut (décision du 2026-10-13, `WAMA_LLM.md`).
🗳 **Avis du concile du 2026-12-15 sur A, et sur « quelle tâche exige un meilleur modèle »** (Fabien :
*« comment régler le sous-indice coding ? […] Comment définir qu'une tâche nécessite un modèle
supérieur ? »*). Six chapeaux, cinq agents distants (faits : Albert deepseek-v4-flash ; ressenti :
ILaaS qwen-3.8-27b ; bénéfices : Albert gemma-4-31b-it ; contradicteur : ILaaS gemma-4-31b ; idées :
Albert gpt-oss-120b), tous ont parlé. ⚠ **L'arbitre a échoué** (local qwen3.8, Ollama muet 3 min) :
il n'y a pas de conclusion du concile, la synthèse qui suit est celle de la session, faite des avis.
- **La mesure** : les cinq retiennent **A** — chaque catégorie de l'Arena devient sa propre échelle,
  convertie en rang comme l'admission ; repli sur le rang général, puis sur la déclaration. B
  (OpenRouter) ne couvre que ce qu'OpenRouter sert ; C (Epoch) n'a pas de sous-indice ; D ne sépare
  pas gemma4:12b de gemma4:e4b. Réserves : la GRANDEUR change (une préférence par votes, plus
  Terminal-Bench), donc à dire là où le seuil se règle ; les Gemma 4 et les petits locaux manquent à
  la catégorie `coding`, donc repli fréquent. Preuve demandée par le contradicteur : comparer, sur les
  modèles qui gardent une note coding AA retirée, leur rang dans la catégorie `coding`. S'y ajoute la
  condition de ce paragraphe (2026-11-10) : l'étage du sous-indice ne lit que l'échelle du porteur.
- **Le niveau exigé** : quatre avis sur cinq retiennent **(a)**, deux niveaux DÉCLARÉS — « outillé »
  et « approfondi » (l'actuel niveau développement) —, par domaine ET par tâche qui tire un modèle
  (un domaine peut être mixte), réglés à la page « Seuils et limites » ; et **(d)**, la reprise d'un
  tour inventé, gardée comme filet et non comme règle. (b), un seuil par domaine, multiplie les
  réglages. (c), le curseur « Qualité » qui relève le plancher, est rejeté par les faits et le
  contradicteur — le curseur choisit DANS le lot admis, il ne doit pas contourner le seuil de
  l'administrateur —, retenu par le seul chapeau jaune.
- Relu au code : le chapeau des idées craignait une escalade en boucle, qui créerait des tâches
  GPU. C'est faux : la reprise est un tour rejoué, une seule fois (`assistant_engine.py:1596`,
  `escalated_from is None`).
✅ *(relevé du 2026-12-26 : rendue le 16/12 (ligne suivante).)* **Décision de Fabien attendue** sur A et
sur (a) + (d).
→ *2026-12-16, Fabien* : **(a) + (d) validés sur le principe** ; **A mis en doute** — *« les votes
humains ne me semblent pas une bonne voie »* —, avec la demande d'une cartographie complète des notes
et d'un réalignement entre bancs. Cartographie MESURÉE le jour même : `PROSPECTION_PIPELINE.md`,
« Cartographie des notes — 2026-12-16 » (sur 100 modèles de langage notés par AA v5 et l'Arena, r =
0,41 : la préférence et les épreuves ne rangent pas pareil ; aucune source vivante ne publie plus de
note de code). ⏳ La mesure qui remplace `coding` reste à trancher, après la photo des tirages.
→ *2026-12-16, soir* : ✅ **la photo des tirages est livrée** (`manage.py draw_snapshot`, même doc §6)
et dit le défaut en clair — les rôles de développement d'un compte qui ouvre les distants tirent
`gemma-4-31b-it` par l'Elo TEXTE de l'Arena, l'étage `family` ne classe jamais. Veille des bancs de
code et place de l'ECI d'Epoch : même doc §7. 🔄 *(relevé du 2026-12-26 : tranché le 16/12, aucune source
payante, banc interne livré le 21/12 (`60622bbbc`) ; reste la place de l'ECI.)* Décision de Fabien sur
la source du code.

**L'étage a priori a désormais des valeurs DÉCLARÉES, avec leur source** (2026-10-03, décision de
Fabien) : `model_quality.DECLARED_PRIORS`, lu par la synchro quand la découverte ne dit rien.
Né de la musique : aucun des six modèles de `text-to-music` ne portait de signal, le tirage
classait par VRAM (MiniMax-Music3, 13 Go, devant YuE2). Sources : la table WildSongBench de la
fiche de YuE2 (AUTO-ÉVALUATION des auteurs) pour YuE2, MiniMax Music 3 et ACE-Step 1.5 ; les
votes humains de Music Arena pour les MusicGen, instrumentaux et absents de SongBench — **peu
de duels** (22 contre ACE-Step, 51 small contre medium), donc des RANGS, et l'écart de small est
un choix écrit comme tel. ⚠ **Une table couvre une tâche ENTIÈRE ou rien** : la sélection ne
classe que les notés, et une synchro d'une autre instance a appliqué la table à moitié écrite —
pendant une heure, YuE2 a gagné même au curseur rapide. Mesuré après : rapide → MusicGen Small,
équilibré et qualité → YuE2, cover → YuE2. ⏳ Un banc tiers qui couvre YuE2 et MusicGen, ou une
mesure interne, PRIME dès qu'il existe.
**Recherché le 2026-10-05 — il n'existe pas** (sous forme lisible par machine) :
- l'API v2 d'Artificial Analysis (source `artificial_analysis`, déjà branchée) n'expose AUCUNE
  catégorie musique : elle documente cinq familles média (image, édition, image→vidéo, voix,
  vidéo) ; les chemins musicaux sondés rendent 404 ;
  ⚠ **Corrigé le 2026-10-07** : vrai de l'ancien contrat `data/*`, faux du contrat V2 (lu dans
  sa spécification OpenAPI, `artificialanalysis.ai/api/v2/openapi`, lors de la migration de
  `benchmark_sync`) — il publie en accès GRATUIT `media/music/instrumental/models/free`,
  `media/music/with-vocals/models/free` et `media/speech-to-text/models/free` (`aa_wer_index`).
  Non branchés, non appelés : reste à voir si YuE2/MusicGen y figurent ;
  ✅ **Branchés le 2026-10-10** (musique seulement — `speech-to-text` mesuré non discriminant,
  cf. §0) : 13 modèles en chanté, 19 en instrumental ; YuE2 et ACE-Step n'y sont pas,
  « MusicGen » sans taille ne s'apparie à aucune variante, MiniMax Music 3.0 attend un `ALIAS`
  confirmé — les valeurs déclarées ci-dessous restent donc l'étage qui classe la musique ;
  ⚠ **faux le jour même, corrigé le 2026-11-10** : l'`ALIAS` confirmé (`966bd5f0b`, 10/10) a donné
  à MiniMax Music 3 une note AA (1 000, `aa_elo_music_with_vocals`) ; seul noté du lot, il prenait
  l'étage benchmark et les valeurs déclarées n'étaient plus lues — « Un étage classe s'il
  COMPARE », plus bas ;
- ses classements musique n'existent que sur la PAGE web (votes humains) : en **instrumental**,
  MiniMax Music 3.0 = 1000 (ancre), **MusicGen = 881** (−119 Elo) ; en **chanté**, aucun modèle
  ouvert (ni YuE, ni ACE-Step, ni MusicGen) ;
- WildSongBench (fiche de YuE2) couvre YuE2, MiniMax Music 3 et ACE-Step — pas MusicGen.
MiniMax Music 3 est l'unique modèle commun aux deux échelles : il CORROBORE l'ordre déclaré
(MusicGen sous MiniMax Music 3, qui est sous YuE2) sans permettre de le MESURER (deux échelles,
deux protocoles — les raccorder serait un choix, pas une mesure). Les valeurs déclarées restent
donc telles quelles ; la corroboration est portée dans leur source (`DECLARED_PRIORS`).
⇒ La voie qui reste est la **mesure interne** (étage 3) : un évaluateur automatique de qualité
musicale tourné sur les sorties du composer — chantier à décider, pas un reste d'intégration.

🔧 **Un étage classe s'il COMPARE — régression du Composer réparée le 2026-11-10** (vue en
mesurant les trous de notation ; Fabien : *« Il ne faut rien casser du tirage des modèles du
composer. Ou si quelque chose est cassé, il faut le réparer. On ne laisse pas un tel piège en
suspens »*). Du 10/10 au 10/11, le tirage `text-to-music` rendait MiniMax Music 3 (13 Go) dès que
le curseur passait 80 (le budget cesse de borner) et à TOUTES les positions quand 13 Go étaient
libres : seul porteur d'une note de banc, il était seul classé, et le curseur ne choisit que parmi
les classés (`_best_by_vram`, `rankable`). Règle posée, celle de la mesure interne — « au moins
DEUX, sinon le seul mesuré gagnerait par défaut » (`model_selector._internal_values`) —, étendue à
chaque étage de qualité de `_quality_scalars` : un étage qui ne note qu'un modèle cède la place au
premier étage inférieur qui compare ; si aucun ne compare, il la garde (un modèle noté passe encore
devant un modèle que rien ne note) ; la VRAM n'est pas un étage de qualité. Mesuré avant/après sur
le catalogue, en lecture seule (1 395 tirages : chaque tâche, local / distant / les deux, cinq
positions, trois budgets, `coding` pour `llm` et `vlm`) : **24 changent, tous `text-to-music`** —
rapide → MusicGen Small, équilibré et qualité → YuE2, le comportement mesuré le 03/10. Tirage réel
du Composer (`resolve_auto_model`, VRAM libre du moment) : qualité 85 et 100 → YuE2 au lieu de
MiniMax, chanté compris ; 0 à 50 inchangés. Gardes : `tests_signal_scale_subset.
AStageRanksOnlyIfItComparesTest` ; le test qui disait « le sous-indice gagne dès qu'il couvre
quelqu'un » dit désormais « dès qu'il compare ».

🔄 *(relevé du 2026-12-26 : trou de SÉLECTION traité les 12 et 13/11 (`4dd832acb`, `709088f22`) ; reste
la NOTATION, 323 modèles tirables sur 596 sans note au 24/12.)* **TROUS DE NOTATION, TROUS DE SÉLECTION
— question ouverte de Fabien (2026-11-10), pour une
session neuve et le concile** (Q10, §8). *« Peut-on compléter les notes des modèles ? Mais le souci
de modèles sans notation reviendra forcément à mon avis. Donc il faut à la fois gérer les trous de
sélection et les trous de notation pour que le curseur ait une réponse honnête et alignée sur la
demande de l'utilisateur, sans omettre de modèle. »*
- **Ce que fait le code** (lu le 2026-11-10) : le curseur ne choisit que parmi les modèles qu'un
  étage note (`_best_by_vram` : `rankable = [m for m in pool if id(m) in values] or pool`) ; le tri
  les met derniers (`_rank_key`, `-inf`) ; rien ne dit à l'utilisateur qu'un modèle a été écarté
  faute de note. Un modèle sans note n'est donc jamais tiré quand un autre en a une — même au
  curseur rapide, où il serait le plus léger.
- **Relevé du catalogue** (lecture seule, par catégorie — un tirage réel filtre encore par tâche) :
  `llm` distants, 353 sans valeur sur 508 ; `llm` locaux installés, 1 sur 5 (translategemma) ;
  `diffusion` 9 sur 13 ; `speech` 15 sur 23 ; `upscaling` 4 sur 10 ; `vision` 30 sur 73 (lot classé à
  la VRAM). Lot `transcription` installé : 9 candidats, 6 classés — `linto_stt_fr_fastconformer_pc`
  porte une note Linagora (WER 12,96, meilleure que les 19,03 de kyutai, classé) mais aucun rang
  centile, et n'entre pas au classement (cause à établir : la valeur de l'auteur du banc,
  `LINAGORA_OWN_PREFIX`, ne reçoit pas de rang).
- **Deux trous, deux réponses à construire** : la **notation** — compléter (lignes OpenRouter à
  l'identité collée, ~69 gagnables, `PROSPECTION_PIPELINE` ; tableaux officiels des auteurs,
  `benchmark_sync` du 2026-10-29 ; a priori déclarés par tâche, `DECLARED_PRIORS` ; mesure interne),
  sachant que chaque prospection amène des modèles neufs sans note : le trou reviendra ; la
  **sélection** — ce que le curseur fait d'un modèle sans note : l'écarter (aujourd'hui), le placer
  à une valeur neutre, l'essayer pour le mesurer, et dans tous les cas le DIRE (l'étage qui a classé
  et les modèles écartés, rendus avec le choix).
- **Ce qui borne toute réponse** : on ne mélange jamais deux échelles, et « inconnu » n'est pas
  « mauvais » (`model_selector._rank_key`, docstring) ; un étage classe s'il compare (ci-dessus).
  Rien d'implémenté.

📜 **AVIS DU 2026-11-12 ET DÉCISIONS DE FABIEN** (session neuve, Opus 5.5 ; avis du concile à la
suite). Rien d'implémenté. Tout passe par le COMMUN — le sélecteur (`_quality_scalars`,
`intent_choice`, lus par toutes les apps et par `best_installed`), les méthodes M4/M8/M9, les
déclarations par tâche — et rien par une app : *« Ce que je ne veux pas, c'est un désalignement,
des pansements, ou des spécificités dans une app »* (Fabien). Une spécificité de modèle qui
apparaît en l'évaluant entre dans le commun.
- **Cas de départ : les effets sonores du Composer** (`text-to-audio`, `composer/utils/auto_model.py:46`).
  Aujourd'hui le lot n'a qu'un modèle (`composer:audiogen-medium`), sans banc ni a priori
  (`DECLARED_PRIORS` ne couvre que la musique) : curseur inerte par construction — un trou du
  catalogue, pas encore Q10. Avec les candidats de la veille du 11/11 (Stable Audio 3 Small-SFX
  et Medium, MOSS-SoundEffect v2, `PROSPECTION_PIPELINE §Veille 2026-11-11`), la seule note
  serait la table AUTO-DÉCLARÉE du rapport de Stable Audio 3 (FAD et CLAP sur des clips BBC de
  5 s : deux échelles) ; si elle note les deux Stable Audio 3, l'étage compare, et
  `rankable = [m for m in pool if id(m) in values] or pool` (`model_selector.py:491`) écarte
  AudioGen et MOSS à TOUTES les positions, curseur 0 compris — où la qualité ne pèse rien.
- **① SÉLECTION — borner l'inconnu, jamais lui inventer une valeur.** Hypothèse unique, dite
  telle quelle : un modèle sans note n'est ni meilleur que le meilleur mesuré du lot, ni pire que
  le pire. Avec `S = w·q + (1−w)(1−c)`, son score est l'intervalle `[(1−w)(1−c), w + (1−w)(1−c)]`,
  de largeur exactement `w` : *l'ignorance pèse le poids que l'utilisateur donne à la qualité.*
  Trois verdicts, aucun ne mélange deux échelles : **battu même au mieux** → écarté, dit ;
  **gagnant même au pire** → tiré, dit (c'est ce qui rend « rapide » honnête) ; **indéterminé** →
  PRUDENCE. Les relations d'ordre sans valeur resserrent les bornes sans placer le modèle :
  une quantisation ≤ son modèle d'origine (déjà écrit pour MiniMax, « borne haute »,
  `model_quality.py:122-123`), « Small ≤ Medium » déclaré par un auteur. Les modèles d'un étage
  INFÉRIEUR sont « inconnus » sur l'échelle de l'étage retenu, même règle. Chaque choix rend
  l'étage qui a classé, son échelle, sa population, les modèles non comparés et pourquoi.
  ✅ **Fabien : d'accord sur l'hypothèse** (le concile la confirme ou la borne autrement).
- **② Indéterminé → PRUDENCE, sans interface de plus** (décision de Fabien) : le meilleur modèle
  noté ; le modèle prévu est affiché, l'utilisateur choisit lui-même un modèle non noté s'il le
  veut. Les descriptions courtes et longues portent les notes pertinentes pour ce choix manuel —
  **CALCULÉES à l'affichage** depuis `benchmark_meta` et les mesures internes, avec échelle et
  population, dans l'aide commune des modèles (`WamaModelHelp`, `common/js/wama-model-help.js` :
  court sous le sélecteur, long en ⓘ) ; jamais recopiées dans `description_long` (un
  chiffre ne vit qu'à un endroit ; `describe_model`, `model_selector.py:1077-1085`, ne rend
  aujourd'hui que le texte).
- **③ NOTATION — le trou ne se supprime pas, il se borne dans le temps** : un modèle sans note est
  un ÉTAT daté (« à mesurer depuis… »). Ordre, du gratuit au coûteux : identité et héritage
  (`quantized_base`, alias) ; bancs tiers et tableaux officiels dès l'installation
  (`queue_benchmarks`) ; table d'auteur dans sa seule population ; **mesure d'entrée** — qui n'est
  pas un mécanisme neuf : c'est **P4 précisé** (§9, 2026-09-30 : tableau corpus × modèles ×
  réglages, cases PÉRIMÉES à l'arrivée d'un modèle, la nuit ne recalcule qu'elles), freiné par la
  décision du 28/09 (« à la demande seulement »). **Priorité de mesure** = les modèles en verdict
  « indéterminé » sur des tirages réels : ceux dont la mesure changerait une décision — le trou de
  sélection ordonne le comblement du trou de notation.
  ✅ **2026-12-24, la carte du trou** (décision de Fabien : *« tous les modèles qui rentrent dans
  WAMA doivent avoir un minimum d'informations tirées pour pouvoir les comparer, et si possible la
  note unifiée »*) : `check_model_completeness`, axe `quality_unknown` — tout modèle TIRABLE (local
  installé, distant ouvert) qu'aucun étage ne note (`quality_facts.strongest_signal` = `none`).
  Mesuré ce jour : **323 sur 596** — 272 LLM (surtout des distants d'OpenRouter), 51 spécialisés,
  souvent seuls dans leur tâche (BLIP pour la légende, DeepFace, MuseTalk, les vidéos de l'imager…).
  ⏳ Le comblement, dans l'ordre de ③ : l'a priori structurel là où les paramètres sont connus (il
  n'est calculé aujourd'hui que pour une partie des LLM d'Ollama) ; l'appariement des bancs par une
  identité DÉCLARÉE (cf. §10.13, « même modèle ») ; la mesure d'entrée pour la vision et le reste
  (décision de Fabien : *« pas forcément possible pour la computer vision, mais on le fera en
  évaluation interne »* — la légende d'image n'a encore aucun jeu de données).
  ⚠ **Inquiétude de Fabien : la pertinence des corpus** (*« on risque d'introduire des notations
  imprécises »*). Bornes proposées : (a) une note ne vaut que dans sa population, jamais mélangée ;
  (b) un corpus n'est admis que DÉCLARÉ (`dataset`, Q1), avec sa catégorie (§4.4) et sa source de
  vérité (§1), et si possible confronté une fois à un verdict humain ; (c) le corpus le plus
  pertinent est l'USAGE de WAMA — corrections des utilisateurs comme références (déjà captées par
  le transcriber), jeu FIGÉ de prompts tirés de demandes réelles pour la génération ; (d) une
  tâche sans corpus admis n'a pas de mesure d'entrée, et le sélecteur le dit.
- ✅ (2026-12-20, `measures.PRINCIPAL_METRICS`, cf. M5 marche 2 plus bas) **④ DEUX ÉCHELLES D'UNE TÂCHE — dissociées, jamais additionnées** (Fabien : *« on fait les 2 avec
  des scores dissociés qui rentrent dans le calcul s'ils existent »*). Aujourd'hui
  `_internal_values` s'abstient devant deux échelles comparables (`model_selector.py:225-226`) ;
  il faut donc une DÉCLARATION PAR TÂCHE, dans le commun, de l'échelle PRINCIPALE ; la seconde ne
  joue que par dominance (meilleur sur les deux → devant ; sinon la principale tranche). Effets
  sonores : **CLAP** principal (modèle entraîné sur des sons et leurs descriptions — le score dit
  si le son correspond au prompt, sans référence ; par fenêtres glissantes pour « l'instant où
  c'est demandé » ; M4, à calibrer contre l'humain), **FAD** seulement là où existe une référence
  réelle de la catégorie (compare un ENSEMBLE de sons générés à un ensemble de vrais sons ; ne juge
  pas un clip ; plus bas = mieux). ⚠ Une M4 « n'entre jamais dans `ResultEvaluation` » (M4 plus
  bas) : pour classer des modèles, CLAP doit tourner sur un jeu de prompts FIGÉ qui fait la
  population (`reference_set`) — décision.
- **⑤ Étoiles des utilisateurs → M8**, **répétabilité et reproductibilité → M9** (détail en §2).
- ⏳ **Question consignée pour plus tard, rien à faire — musique et paysages sonores** (Fabien) :
  plus la composition musicale se spécialise (partitions, paroles, covers), plus ses réglages
  divergent de ceux des ambiances ; *« en faire 2 domaines n'est pas envisageable, il s'agirait
  plutôt de 2 modes »* — peut-être un faux problème. ⚠ À rapprocher le jour venu de la décision
  écrite `composer/utils/model_choice.py:13-14` (« un auto par groupe, groupé côté serveur, pas de
  2 modes ») : le type musique/bruitage s'y DÉRIVE de la tâche du modèle ; ce « pas de 2 modes »
  visait un sélecteur de type à l'écran, pas le sens de « mode » de la doctrine domaines/modes.
- ⏳ **Publication, à terme** (Fabien) : quand la notation sera éprouvée sur assez de modèles,
  publier résultats et rapports d'évaluation — site web de WAMA qui présente la plateforme et
  compile ce qu'elle a appris. Intention portée par `WAMA_VISION_COMPLET §10.4` et
  `ROADMAP §30` ; les rapports générés existent déjà (§9bis, « Rapports d'évaluation GÉNÉRÉS »).

📜 **AVIS DU CONCILE DE WAMA (2026-11-12) — et sa lecture.** Dossier autonome (le problème, les
règles, A à E ci-dessus, sept questions), lancé par la délégation de l'assistant
(`assistant_engine._delegate_wave`, quatre agents `methodology` / `critique` / `dev` /
`methodology`, `decide: review`) : 366 s, parent Albert `gemma-4-31b-it`, avis d'Albert
gemma-4-31b, ILaaS gemma-4-31b, ILaaS qwen-3.8-27b (seul à avoir utilisé ses outils), Albert
deepseek-v4-flash, arbitre ILaaS qwen-3.6-35b. Verdict unanime : **« proposition correcte avec
corrections »**. ⚠ Un avis, pas une mesure : les agents n'ont pas lu le code — chaque point est
confronté ci-dessous. Rien d'implémenté ; les ✅ sont des corrections RETENUES dans la proposition,
pas des décisions de Fabien.

| point du concile | lecture |
|---|---|
| borner l'inconnu par l'étendue du LOT crée un biais local : un lot faible plafonne un excellent inconnu ; borner par la POPULATION du banc ne mélange pas les échelles (c'est elle qui DÉFINIT l'échelle) | ✅ **retenu** : la borne est l'étendue de la population de l'échelle retenue quand elle est connue (bancs tiers : cache des sources ; rang centile : 0-100 par construction), celle du lot sinon (a priori déclarés, mesure interne). L'intervalle s'élargit, donc plus d'« indéterminés » et plus de prudence — conforme au choix de Fabien. Pire cas restant, dit : un modèle hors de toute étendue connue |
| exiger ≥ 2 modèles notés pour appliquer l'hypothèse (correction « prioritaire » de l'arbitre) | ✅ déjà la règle « un étage classe s'il COMPARE » (`model_selector.py:308-314`) ; avec un seul noté l'étendue est un point, tout inconnu est indéterminé → prudence, le comportement d'aujourd'hui |
| ⭐ verdict « gagnant même au pire » seulement si le COÛT est MESURÉ (vitesse apprise sur cette machine, VRAM mesurée), sinon indéterminé | ✅ **retenu, point le plus utile** : le verdict repose ENTIÈREMENT sur le coût, et la provenance de la VRAM est déjà portée (`vram_provenance` : `declared` / `estimated` / `heuristic`…, `model_registry.py:350`) ; la vitesse apprise ne joue que si tout le lot en a une (`eta_estimator.comparable_speeds`). C'est la garde « pas mesuré n'est pas gratuit » (02/09) appliquée à la borne basse |
| un seuil de qualité minimal `q_min` contre les modèles « gratuits mais inutilisables » | ❌ **écarté** : une valeur inventée sur l'échelle. Le « cassé » se juge à l'ADMISSION — sans backend (`backend_missing`), défaut mesuré (`quality.defect`, `model_quality.py:150-160`) —, pas par la qualité. ⚠ **Rouvert le 2026-12-07, décision de Fabien (« seuil de qualité »)** — sous une autre forme qu'un `q_min` absolu : un seuil RELATIF au meilleur du lot, sur la mesure interne seule (un taux d'erreurs), cf. le Reader au §0 (`model_selector._below_quality_floor`) |
| le verdict (2) tire SYSTÉMATIQUEMENT l'inconnu au curseur 0 et perpétue le trou | ❌ **faux**, corrigé par l'arbitre lui-même : à w = 0 l'intervalle est un point, l'inconnu n'est tiré que s'il est réellement le moins coûteux |
| boucle de rétroaction : un modèle jamais tiré n'est jamais « indéterminé », donc jamais mesuré → tirage forcé d'un inconnu 1 fois sur 10 | ❌ **le constat est faux et le remède écarté** : le verdict se calcule sur CHAQUE tirage, pour tout le lot, quel que soit le modèle retenu ; au curseur haut l'intervalle est large, c'est là que les inconnus sont indéterminés. Un tirage forcé serait une exploration sur le travail d'un utilisateur, à son insu (refusée : prudence) |
| ⭐ mesure d'entrée : un EFFECTIF minimal et une INCERTITUDE déclarée, sinon l'étage interne est plus bruité que le banc qu'il supplante | ✅ **retenu, sans N figé** (le concile proposait ≥ 30 items) : chaque note interne porte son intervalle de confiance (bootstrap sur les items), et la même logique d'intervalles s'y applique — deux modèles dont les intervalles se chevauchent sont INDÉTERMINÉS l'un par rapport à l'autre. C'est le « N passes non fixé » de Q3 enfin chiffré par la mesure elle-même, et « accumulation avant confiance » (§4.1) rendu mécanique |
| péremption du CORPUS lui-même (l'usage dérive) | ✅ retenu : un corpus porte sa date et sa catégorie, se revalide ; P4 rend déjà ses cases PÉRIMÉES quand le corpus change (§9) — ce qui manquait est la date de revalidation |
| la seconde échelle en FILTRE d'exclusion (seuil déclaré par tâche) plutôt que par dominance, trop rarement décisive | ✅ **tranché par Fabien le 2026-11-12 : dominance par défaut**, un seuil (EXIGENCE déclarée par tâche, comme une capacité) seulement quand il se justifie. La dominance ne demande aucun nombre |
| étoiles : randomiser l'ordre de présentation des deux sorties ; effectif minimal par paire ; plafonner le poids d'une personne très active ; agréger les duels de personnes DIFFÉRENTES (un avis voulait l'interdire, l'arbitre l'a contredit) | ✅ retenu (le duel est intra-personne, l'agrégat inter-personnes, c'est ce que propose M8) ; l'effectif se lit à l'intervalle, comme ci-dessus |
| répétabilité / reproductibilité : terminologie exacte, dispersions bien séparées ; mesurer AUSSI leur rapport (la sensibilité de la métrique : un CLAP stable sur des sorties qui varient, et l'inverse) ; pilote sur trois modèles avant de généraliser | ✅ retenu (M9). Références citées par les agents, **non vérifiées ici** : « Quantifying Variance in Evaluation Benchmarks » (arXiv 2406.10229), « The Silent Hyperparameter » (CISPA, 2026, effet du moteur d'inférence), la sensibilité du FID à la taille d'échantillon (attribuée à Heusel et al. 2017 — à confirmer, Chong & Forsyth 2020 la traite) |
| ⭐ la mesure d'entrée peut saturer la carte de 24 Go la nuit et retarder les tâches du matin : budget GPU dédié, priorité basse, créneau | ✅ juste, et déjà borné en partie : priorités nommées du worker `gpu`, gouverneur de ressources, Q7 (la nocturne comparative visait le R760xa), décision du 28/09 « à la demande seulement ». À dire dans P4 : la mesure d'entrée est la priorité la plus BASSE, dans un créneau déclaré |
| une quantisation peut casser une capacité précise sans baisser le score global | ✅ noté : « quantisée ≤ origine » reste une borne HAUTE valide, elle ne dit rien d'une capacité ; la population (catégorie) s'applique aussi aux variantes |
| à curseur 0 et coûts égaux, aucun départage défini | ✅ existe : epsilon de qualité, puis ordre du catalogue (`intent_choice`, `model_selector.py:547`) |

**Précisions du 2026-11-12 (questions de Fabien, après le concile).**
- **Pas deux échelles : N, en trois familles.** QUALITÉ — bancs tiers (Elo, indices AA, WER
  Open ASR, MTEB, olmOCR-Bench…), a priori, mesures internes par tâche (CLAP, FAD, WER, LPIPS…),
  plus tard la note des utilisateurs (M8) : elles CLASSENT, chacune dans sa population, jamais
  additionnées ; COÛT — VRAM, vitesse apprise : l'autre axe du curseur ; CARACTÉRISATION —
  répétabilité, reproductibilité (M9) : elles ne classent JAMAIS. La règle « principale +
  dominance » vaut pour N échelles de qualité d'une tâche : une PRINCIPALE déclarée ; un modèle
  passe devant s'il est au moins aussi bon sur toutes les autres et meilleur sur l'une ; sinon la
  principale tranche. La note des utilisateurs est une échelle de qualité de plus — sa place
  (avec les mesures internes ; principale d'une tâche subjective une fois remplie ?) reste
  ouverte jusqu'à M8. La RÉPLICABILITÉ (ACM : une autre équipe, ses propres moyens) n'est pas une
  note de modèle : elle vaudra pour nos mesures PUBLIÉES (`WAMA_VISION_COMPLET §10.4`).
- **L'intervalle de confiance n'est pas l'écart-type.** L'écart-type dit à quel point les items
  diffèrent, il ne baisse pas avec leur nombre ; l'incertitude de la note baisse avec lui
  (erreur type σ/√n, ≈ note ± 1,96·σ/√n à 95 %, Student si n est petit). **Méthode proposée : le
  BOOTSTRAP** (rééchantillonner les items avec remise ~1 000 fois, recalculer la métrique,
  percentiles 2,5 / 97,5), parce que plusieurs métriques ne sont pas des moyennes d'items (WER de
  corpus = erreurs totales / mots totaux ; FAD = statistique d'ensemble, sans valeur par item).
  Pour COMPARER deux modèles mesurés sur les mêmes références (la règle de population le
  garantit) : bootstrap APPARIÉ de la différence item par item — plus sensible que « intervalles
  disjoints », trop conservateur. Étoiles : bootstrap sur les duels. Bancs tiers : l'intervalle
  publié quand il existe (l'Arena en donne), sinon une valeur ponctuelle dite telle.
- **Deux incertitudes à ne pas confondre** : celle du CORPUS (intervalle sur les items) et celle
  du MODÈLE (dispersion entre passes = répétabilité). Pour un modèle stochastique elles se
  cumulent : la répétabilité dit combien de passes, l'intervalle combien d'items.
- ✅ **2026-12-01 — le bootstrap APPARIÉ est codé, et le tirage le lit** (décision de Fabien, à
  propos de la profondeur : *« un modèle plus léger et plus rapide de même qualité devrait être
  choisi à la place du plus lent »*). `wama_data.functions.uncertainty.paired_rate_difference`
  (taux de corpus recalculé sur chaque tirage d'items, graine fixe) ;
  `internal_quality.item_measures` / `indistinguishable_pairs` (l'item = la référence d'une ligne,
  ou chaque entrée de `detail['per_item']` d'une ligne de banc) ; au sélecteur, un modèle
  indiscernable d'un modèle MOINS COÛTEUX sort du lot avant le curseur
  (`model_selector._without_costlier_twins` — une égalité ne se transmet pas). Ce que la règle
  ne fait PAS encore : les étages tiers (aucun intervalle lu, même là où l'Arena en publie un —
  *✅ 2026-12-24 : l'Arena, oui, §10.13 « l'égalité dans le bruit »*),
  une ligne sans items (un seul item : l'intervalle est un point, rien n'est dit égal), le
  verdict d'un modèle SANS note (inchangé). Avant/après sur 1 890 tirages réels : 22 différences,
  toutes dans le lot de la profondeur, mesuré au banc `depth-order` le même jour
  (`ROADMAP §17quater`, étape 4).
  ✅ **2026-12-24 — deux POPULATIONS d'un même jeu se comparent sur leurs items communs** (décision
  de Fabien, banc FLORES+ complété paire par paire) : au tirage
  (`internal_scores(common=True)`, `indistinguishable_pairs(common=True)`), pour les lignes de banc
  qui DÉCLARENT le même espace d'items — leur jeu et leur juge (`internal_quality.ITEM_SPACE_KEY`,
  écrit par le banc ; corrigé le 2026-12-25 : l'espace était déduit du jeu pour toute référence).
  Détail et mesure : §10.13, bloc « Le banc FLORES+ au-delà de fr↔en ».
- ✅ **2026-12-01 — un SECOND banc pour la même tâche : les mètres** (`bench --task depth-metric`,
  vérité terrain laser DIODE, δ1 manqué en taux par image). Rangé à côté de `depth-order`, il
  aurait fait s'abstenir l'étage interne pour la profondeur (« une échelle ou aucune »,
  `_internal_values`). **Règle décidée par Fabien le jour même : la mesure qui compte suit
  l'EXIGENCE du tirage.** Une mesure rangée dit la capacité qu'elle départage
  (`detail['requirement']`, lu par `internal_quality.internal_scores`) ; quand un lot a plusieurs
  mesures comparables, un tirage qui exige cette capacité (`select_model(requires=…)`, jusqu'à
  `_quality_ladder` et `_internal_values`) lit celle-là, un tirage libre lit celle qui n'en
  départage aucune ; s'il en reste plusieurs, l'étage s'abstient comme avant. Le nom de la
  capacité vit au moteur (`depth_engine.METRIC_CAPABILITY`). Tirages réels (66 lots, 1 932
  tirages, budget de mémoire graphique égal) : aucune différence entre l'ancien et le nouveau code
  avant le rangement, aucune entre avant et après le rangement des deux lignes (Depth Pro δ1 manqué
  0,564, ZoeDepth 0,909). Sur ces données, l'ancien code (étage interne abstenu) tire lui aussi
  Depth Pro : la règle ne se voit que là où deux mesures rangées divergent — gardée par
  `tests_internal_quality` et sa contre-épreuve. ✅ *(relevé du 2026-12-26 : depuis le 23/12 la classe
  est la famille de la mesure, visages et plaques se classent séparément (`56ea3d1db`).)* La détection
  (visages et plaques,
  deux bancs déjà) n'a pas encore d'exigence qui les départage : elle s'abstient toujours.
- ✅ **2026-12-05 — un banc pour la LECTURE de documents** (`bench --task ocr`, demande de Fabien :
  comparer ce que WAMA a, ce que Claude ferait et ce que d'autres modèles distants feraient).
  Jeu fr-bench-pdf2md (pages françaises difficiles, tests unitaires par page, `WAMA_APPRENTISSAGE
  §8ter`), correcteur PUBLIÉ vendorisé tel quel (`benchpdf2md` + `vlmparse`) pour que nos notes se
  lisent à côté du classement du jeu. Le banc mesure le MODÈLE (le raccourci du Reader pour un PDF
  numérique n'y joue pas) ; les modèles distants se mesurent POUR UN COMPTE (`--user`, sa clé et
  son profil). **Rien n'est rangé** (`--record` non joué : le tirage est intact).
  Mesuré sur la sous-partie manuscrits + formulaires (77 pages, 439 tests ; taux de tests passés,
  la page illisible compte en échec) :

  | modèle | manuscrit | formulaires | ensemble | s/page | publié (manuscrit) |
  |---|---|---|---|---|---|
  | LightOnOCR-3-4B Q8_0 (Ollama, local) | 0,388 | 0,526 | **0,474** | 10,9 | — |
  | LightOnOCR-3-4B (Albert) | **0,412** | 0,500 | 0,467 | 9,9 | — |
  | chandra-ocr-2 Q6_K (Ollama) | 0,200 | 0,471 | 0,369 | 15,6 | chandra 0,212 |
  | olmOCR-2-7B (transformers) | 0,115 | 0,372 | 0,276 | 152 ⚠ | olmOCR-2 FP8 0,127 |
  | gemma-4-31b-it (Albert) | 0,091 | 0,307 | 0,226 ⚠ | 41,6 | — |
  | ministral-3-8b (Albert) | 0,103 | 0,241 | 0,189 | 8,9 | — |
  | GLM-OCR (Ollama) | 0,024 | 0,266 | 0,175 | 7,6 | — |
  | PaddleOCR-VL-1.6 (Ollama) | 0,012 | 0,153 | 0,100 | 6,8 | PaddleOCR-VL-1.5 0,012 |
  | docTR (Reader) | 0,000 | 0,077 | 0,048 | 5,2 | — |

  Les trois modèles que le jeu publie retombent sur SA note (0,200/0,212, 0,115/0,127, 0,012/0,012) :
  la chaîne mesure ce que le jeu mesure. Gemini 3 Pro y fait 0,60 en manuscrit (publié ; peut avoir
  vu les documents). ⚠ gemma-4-31b : 12 pages sur 77 en panne réseau d'Albert, comptées en échec —
  sous-estimé. ⚠ olmOCR : ses poids rechargés six fois pendant la série (non instruit).
  **Deux lecteurs** (`text_proposals.changes` du second appliqué au premier) : LightOnOCR puis
  chandra, un relecteur PARFAIT qui n'accepte que les propositions qui font passer un test monte à
  **0,529** (+5,5 points, 22 propositions acceptées) ; tout accepter fait **0,371** (pire que seul).
  LightOnOCR local + LightOnOCR Albert : 0,492 au mieux (mêmes erreurs). La seconde lecture vaut
  donc en PROPOSITIONS relues, jamais fusionnée d'office.
  **Nature des tests manqués** (même jour, ressemblance `rapidfuzz.partial_ratio` entre le texte
  attendu et le texte lu ; ≥ 85 « presque lu », 50-85 « en partie », < 50 « pas lu ») : LightOnOCR
  local 231 manqués = **61 % presque lus**, 29 % en partie, 10 % pas lus (manuscrit continu : 66 sur
  81 presque lus) ; LightOnOCR Albert 59/32/9 ; chandra 60/29/12. Un sigle ou une abréviation à
  point dans le texte attendu : 49 des 142 presque lus de LightOnOCR. ⚠ Approximation, pas une
  annotation humaine : « presque lu » dit quelques lettres fausses, pas qu'un contexte les corrige
  (un nom propre, un nombre ne se devinent pas).
  **Fusion des lectures par un modèle de vision** (2026-12-08, demande de Fabien : des lectures
  parallèles qui ne se connaissent pas, puis un modèle qui compare et assemble). Mêmes 77 pages,
  439 tests ; lectures DÉJÀ faites (LightOnOCR local, chandra, olmOCR), données dans un ordre tiré
  par page ; le fusionneur reçoit la page (1600 px au plus grand côté) et les lectures, consigne :
  choisir ce qui est écrit, ne pas reformuler, `[?]` pour l'illisible ; température 0, sans
  réflexion, une seule passe. Deux bornes : le meilleur lecteur CHOISI page par page (0,522), et un
  test compté réussi dès qu'un lecteur le réussit (0,565, k = 3).

  | fusionneur | page vue | lecteurs | ensemble | manuscrit continu | petit manuscrit | formulaires |
  |---|---|---|---|---|---|---|
  | meilleur lecteur seul (LightOnOCR local) | — | 1 | 0,474 | — | — | — |
  | qwen3.8 (Ollama, local) | oui | 3 | **0,533** | **0,342** | **0,647** | **0,591** |
  | qwen3.8 | oui | 2 (sans olmOCR) | 0,508 | 0,351 | 0,628 | 0,551 |
  | gemma4:12b (Ollama, local) | oui | 3 | 0,497 | 0,307 | 0,569 | 0,562 |
  | qwen3.8 | **non** | 3 | 0,481 | 0,290 | 0,608 | 0,537 |
  | *borne : meilleur lecteur par page* | | 3 | *0,522* | *0,298* | *0,608* | *0,599* |

  Lu : (1) la fusion par qwen3.8 qui VOIT la page gagne **+5,9 points** sur le meilleur lecteur
  (26 tests), DÉPASSE le choix parfait d'un lecteur par page et va chercher plus de la moitié de
  l'écart vers la borne « un lecteur l'a lu » — elle assemble DANS la page, pas seulement entre
  pages ; (2) **sans la page, la fusion ne vaut presque rien** (+0,7 point) : le texte seul ne dit
  pas laquelle des lectures est juste — ce qui nuance le « jamais fusionnée d'office » ci-dessus,
  qui mesurait l'application aveugle des propositions d'un second lecteur ; (3) le troisième lecteur
  (olmOCR, le plus faible) apporte 2,5 points ; (4) un fusionneur plus petit (gemma4:12b) garde
  2,3 points. ⚠ Une passe, un tirage de l'ordre : aucun intervalle ; le temps n'est pas
  comparable entre configurations (94 min pour la première, GPU partagé ; 18 min pour gemma,
  10 et 11 min pour les deux dernières à qwen3.8 — 8 s par page environ). ⏳ À mesurer : un fusionneur distant plus fort sur ces pages publiques, Qwen4 une fois
  installé par la route, une référence de manuscrit MODERNE (ces pages sont du XIXᵉ siècle).
  **Le banc ENTIER, échantillonné** (2026-12-05 → 06, `--limit 144` : un échantillon régulier et
  reproductible, `bench._sampled` ; 475 tests hors « page non vide », toutes catégories) :

  | modèle | ensemble | manuscrit | tableaux longs | petit texte | graphiques | s/page |
  |---|---|---|---|---|---|---|
  | chandra-ocr-2 Q6_K (Ollama, local) | **0,590** | 0,143 | **0,792** | 0,621 | 0,493 | 22,8 |
  | LightOnOCR-3-4B (Albert) | 0,566 | **0,429** | 0,708 | **0,680** | 0,211 | 11,2 |
  | LightOnOCR-3-4B Q8_0 (Ollama, local) | 0,554 | **0,429** | 0,725 | 0,647 | 0,169 | 14,8 |
  | ministral-3-8b (Albert) | 0,318 | 0,071 | 0,275 | 0,373 | 0,352 | 9,1 |
  | gemma-4-31b-it (Albert) ⚠ | 0,280 | 0,000 | 0,425 | 0,013 | **0,676** | 69,7 |
  | GLM-OCR (Ollama) | 0,291 | 0,000 | 0,142 | 0,418 | 0,183 | 9,0 |
  | PaddleOCR-VL-1.6 (Ollama) | 0,179 | 0,000 | 0,000 | 0,261 | 0,352 | 6,3 |
  | docTR (Reader) | 0,112 | 0,000 | 0,000 | 0,092 | **0,380** | 12,5 |

  **Aucun lecteur ne gagne partout** : chandra mène sur l'ensemble par les tableaux longs, LightOnOCR
  sur le manuscrit (trois fois chandra) et le petit texte, gemma sur les graphiques (ligne ⚠
  ci-dessous). La sous-partie manuscrits + formulaires, seule mesurée jusque-là, plaçait chandra loin
  derrière : elle ne disait rien des autres catégories. Pages en échec, comptées en échec : ministral
  1 (boucle), GLM 1, Paddle 7, LightOnOCR local 1, chandra 1. ⚠ Le premier passage de chandra avait été
  perdu en entier sur UNE page dont le texte contenait des octets que le correcteur publié refuse —
  la page échoue désormais ses tests sans emporter les autres (`bench.score_page`, 2026-12-06) ;
  chiffres ci-dessus = second passage. ⚠ gemma-4-31b (Albert) :
  **53 pages sur 144 en panne réseau d'Albert** (« Connection error »), comptées en échec — très
  sous-estimé ; il est pourtant de loin le meilleur sur les graphiques (0,676), là où les lecteurs
  OCR dédiés échouent : à remesurer quand Albert tient, avant d'en tirer une règle.
  **Le TYPE des pages choisit le lecteur** (2026-12-06, décision de Fabien : *« adapter la sélection
  automatique du modèle en fonction de ce qu'il fait le mieux »*, par document pour commencer, le
  manuscrit demandé à un petit modèle à chaque page). Trois pièces, aucune voie neuve :
  (1) le banc RANGE, avec sa mesure (`--record`), les pages de chaque type que la RÉFÉRENCE déclare
  (`families` : type → catégories publiées du jeu — `handwritten` ← `handwritten_text`,
  `handwritten_small` ; `form` ← `forms` ; `table` ← `long_table`, `long_table2` ; `chart` ←
  `charts` ; `small_text` ← `tiny_text1/2/5` ; `printed` ← `multi_column3`), détail
  `internal_quality.FAMILIES_KEY` ; (2) l'étage « mesure WAMA » du tirage lit, quand on lui demande
  une famille (`select_model(benchmark_family=…)`, le paramètre de l'étage des bancs tiers), la
  mesure restreinte à ces pages — appariée item par item comme l'entière — si deux modèles au moins
  la portent, sinon la mesure entière ; (3) le Reader déclare que son tirage se classe sur son champ
  `mode`, devenu « Type des pages » (auto, imprimé, manuscrit, formulaire, tableaux, graphiques,
  petit texte — `options_resolution.benchmark_family`, lu au lancement sur la card et par la
  prévision sous le select) ; en « Auto », un petit modèle de vision LOCAL regarde chaque page (30 au
  plus, échantillon régulier au-delà) et la majorité fait le type du document
  (`common/services/page_kind.py`), passé aussi au moteur comme indice de lecture. Une image est un
  document d'une page. ✅ Les mesures rangées (`--record` du 2026-12-06, 144 pages, 475 tests,
  taux de tests réussis, entier puis manuscrit / formulaire / tableaux / graphiques / petit texte) :
  chandra-ocr-2 Q6_K local 0,59 (0,14 / 0,47 / 0,79 / 0,49 / 0,62), LightOnOCR-3-4B par Albert
  0,58 (0,45 / 0,46 / 0,73 / 0,18 / 0,69), LightOnOCR-3-4B Q8_0 local 0,57 (0,43 / 0,39 / 0,73 /
  0,25 / 0,67), GLM-OCR 0,29, PaddleOCR-VL 1.6 0,18 (7 pages en échec), docTR 0,11 ; ministral et
  gemma d'Albert hors mesure (tâche `text-generation`, hors du tirage OCR — le banc le dit
  désormais au lieu de les taire). Le bootstrap apparié ne distingue pas les trois premiers sur
  l'entier. **Ce que le tirage en fait, mesuré sur la base le même jour** (sans compte, donc sans
  Albert ; sans préférence au résident) : curseur 85 → chandra (entier, formulaire, tableaux, petit
  texte), LightOnOCR local (manuscrit), PaddleOCR-VL (graphiques : indiscernable de chandra sur 24
  pages, et moins coûteux) ; curseur 50, le défaut → **PaddleOCR-VL sur l'entier et le petit
  texte**, trois fois moins bon mais le plus rapide : la normalisation min-max ÉTIRE l'écart de
  vitesse (5,3 contre 13,9 s/page), comme elle étirait les écarts de qualité avant la règle des
  jumeaux du 2026-12-01 — décision de Fabien attendue (borne de qualité sous laquelle la vitesse
  ne rachète pas, ou défaut du curseur du Reader). ✅ **Tranché le 2026-12-07 (Fabien : « seuil de
  qualité »)** : sur l'étage de la mesure WAMA d'un taux d'erreurs (direction `lower`, la seule
  qu'elle range aujourd'hui), un modèle qui fait plus de DEUX FOIS les erreurs du meilleur du lot,
  ou moins de la MOITIÉ de ses réussites, sort du lot avant le compromis coût/qualité
  (`model_selector._below_quality_floor`, `QUALITY_FLOOR_FACTOR = 2.0`) — les deux faces, parce
  qu'un taux bas se compare en erreurs (1 % contre 3 %) et un taux haut en réussites (41 % d'échecs
  contre 82 %). Un modèle INDISCERNABLE du meilleur (bootstrap apparié) ne sort jamais ; les autres
  étages (bancs tiers, a priori) n'ont pas de seuil, leur échelle n'est pas un taux. Ceux qui sortent
  se DISENT (`report['below_floor']`, la prévision sous le select : « trop peu fiables, écartés
  malgré leur vitesse »). Mesuré sur la base le même jour, page entière : chandra 0,41 d'échecs,
  LightOnOCR 0,43, GLM-OCR 0,71, PaddleOCR-VL 0,82, docTR 0,89 — PaddleOCR-VL (2,0026 fois les
  échecs, 18 % de réussites contre 59 %) et GLM (29 % contre 29,5 %) sortent. **Tirage remesuré
  après le seuil** (sans compte, sans préférence au résident, curseurs 0 / 50 / 85) : entier et
  tableaux → chandra aux trois (GLM, PaddleOCR-VL, docTR écartés) ; manuscrit → LightOnOCR local
  aux trois (chandra lui-même écarté : 14 % de réussites contre 43 %) ; formulaire et petit texte →
  GLM au curseur 0, chandra à 50 et 85 (GLM y reste au-dessus du seuil) ; imprimé → GLM aux trois ;
  graphiques → PaddleOCR-VL aux trois. ⚠ Sur `chart` (24 pages), PaddleOCR-VL reste indiscernable
  de chandra, donc gardé et tiré par sa vitesse : c'est la taille de l'échantillon, pas le seuil, qui
  décide — à mesurer sur plus de pages. Que GLM l'emporte sur `printed` n'est pas encore expliqué
  (non relu : mesure de la famille ou jumeau indiscernable). Un moteur RÉSIDENT l'emporte d'abord
  (`prefer_loaded`). ✅ **La détection, mesurée le même soir sur les 721 pages du jeu dont la
  catégorie est publiée** (gemma4:12b, le modèle de vision du tier rapide) : la première passe
  rendait **0 page reconnue** — le modèle réfléchissait d'abord et épuisait ses 12 jetons, réponse
  vide (`vision_probe.describe_image_ollama` n'exposait pas `think`, `ollama_chat` réfléchit par
  défaut) ; question posée sans réflexion depuis : **532/721 (74 %)**, manuscrit 41/45, formulaire
  31/32, tableaux 129/159, petit texte 217/269, graphiques 63/118 (lus « petit texte » ou
  « imprimé »), imprimé 51/98 (lu « petit texte ») ; 1,2 s par page en médiane, le premier
  chargement en plus. Relecture du même jour : un modèle sans vision n'est plus tiré en dernier
  recours (`llm_utils._dernier_recours` lit les capacités que liste `/api/tags`), le modèle se
  résout à la sonde (`vision_probe.vision_model(tier)`), un libellé français se lit comme son code,
  et rien n'est demandé quand aucun type n'est mesuré par deux lecteurs
  (`internal_quality.measured_families`). **Seconde relecture, le 2026-12-07, WAMA relancé** — essai
  du code servi sur deux pages du jeu public : manuscrit et tableau reconnus, le tirage avec le type
  rend LightOnOCR (par Albert), sans lui PaddleOCR-VL ; la PREMIÈRE question a pris 140 s (chargement
  du modèle de vision), les suivantes 10 s. Ramenés : la prévision sous le select se TAIT quand le
  type est laissé à « auto » (`auto_model.forecast_is_silent`, `family`) — elle classait sur la
  mesure entière et annonçait chandra là où le lancement tirait LightOnOCR pour un manuscrit ; la
  barre ne recule plus (3 natif, 4 type des pages, page à page — l'annulation se voit entre deux
  questions —, 5 moteur) ; une re-livraison du même lancement reprend le type trouvé
  (`ctx.recall`) au lieu de reposer trente questions ; le modèle de vision est déchargé après la
  dernière page (le lecteur se charge ensuite), sauté en mode dépannage GPU comme le triage du
  smoke, abandonné après deux pages sans réponse ; le second lecteur se tire sur le même type.
  Le modèle de vision n'entre pas dans les `models` du résultat : il n'a pas produit le texte (le
  signal `produit` et la révision le lui attribueraient). ⏳ Le choix PAGE par PAGE (changer de
  lecteur local coûte un chargement) ; ~~la détection DÉCLARÉE au schéma et reprise par le
  générateur~~ ✅ 2026-12-07 (décision de Fabien) : le schéma NOMME son détecteur
  (`options_resolution.detected_by`, `auto_model.FAMILY_DETECTORS` — `page_kind` →
  `page_kind.card_kind`, qui lit le premier fichier de la card par `port_fields.card_inputs`) et
  le tirage commun le joue quand le champ de famille est laissé à « auto » et que le lancement lui
  passe son contexte (`resolve_model_choice(ctx=…)`, `auto_model.launch_family`, gardé pour le
  lancement et ses re-livraisons) ; la glu du Reader ne détecte plus rien elle-même, la glu générée
  nomme son select (`field=`) et passe `ctx` (`tasks_gen.settings_and_draw_lines`), et la
  prévision ne se tait que si un détecteur est déclaré (sans lui, « auto » classe sur la mesure
  entière, qu'elle dit) ; le type détecté rangé sur la card (la console seule le
  dit) ; ~~le modèle de vision résolu à UN endroit~~ ✅ 2026-12-07 : le Describer
  (`image_backend._best_ollama_vision_model`), `llm_utils.get_describer_model('image')` et la
  compréhension des références passent par `vision_probe.vision_model` — plus de cascade de noms,
  plus de repli sur un modèle sans vision ; `measured_families` compte la base entière, pas le lot tirable du compte
  (au pire trente questions pour rien) ; la correspondance famille → catégories ne vit que dans le
  `reference.json` du jeu, pas dans son manifeste.
  ✅ **Le tri à distance d'une lecture distante (2026-12-25, `ROUTE §10.6`)** — le « modèle de vision LOCAL »
  ci-dessus ne vaut plus que pour une lecture locale. Mesuré le même jour sur 30 pages du jeu (5 par type),
  par ILaaS : `qwen-3.8-27b`, celui que le tirage retient, 21/30 (manuscrit, formulaire, imprimé 5/5,
  tableaux 4/5, graphiques 2/5, petit texte 0/5, lu « imprimé ») ; `gemma-4-31b` 16/30 ; 0,7 s par page en
  médiane. Même ordre que le modèle local (74 % sur 721 pages), sur un échantillon bien plus petit. Pour le
  compte mesuré, six types sur sept (« auto » compris) donnent le même lecteur (LightOnOCR par Albert), les
  graphiques Gemma par Albert : une erreur de tri y change rarement le lecteur.
  **Avis du concile du 2026-12-05** (six chapeaux, puis le chapeau vert relancé ; Albert et ILaaS :
  deepseek-v4-flash, gemma-4-31b, qwen-3.8-27b, mistral-small-4 en arbitre ; question de Fabien :
  améliorer le Reader sur les notes manuscrites abrégées, pistes A incohérences + RAG/web sourcés,
  B lexique du compte appris des corrections acceptées, C juge qui trie les propositions de la
  seconde lecture, D lecture par morceaux). Positions : blanc (faits) C → B → A → D ; noir
  (critique) C → B → D → A, et exige de trier les erreurs par nature avant A et B ; jaune et
  « design » A et B d'abord ; vert C, puis **une idée neuve : propager une correction acceptée à
  toutes ses occurrences du lot** (sans lexique persistant), puis B, A réduit au RAG tant que le web
  n'a pas d'accord, D en paratonnerre des boucles. Réserves partagées : correction fausse mais
  plausible, une erreur acceptée qui se propage par le lexique (révocable par entrée), extraits de
  notes envoyés au web (mots isolés seulement, avec accord), le banc juge le VERBATIM alors que
  l'utilisateur voudrait peut-être le texte déplié. **Défauts du concile** : le premier chapeau vert
  (llama-3.1-8b) n'a fait que recopier les pistes ; les deux arbitres et plusieurs avis tiennent les
  +5,5 points pour la borne de TOUTE correction aval — c'est celle des seules propositions de la
  seconde lecture ; le noir tient la perception pour le défaut dominant — la mesure ci-dessus dit
  l'inverse sur ce banc (10 % pas lus). Aucune piste n'est décidée : **décision de Fabien attendue**.
  ✅ **Décidé le soir même** (Fabien : « Ok pour C puis la propagation au lot ») et livré :
  **C, le juge** — `llm_utils.judge_readings` : le modèle de langage de la card lit chaque désaccord
  dans son contexte (220 caractères de part et d'autre), SANS la page, et dit laquelle des deux
  lectures est plausible ; l'ordre des deux versions alterne d'une proposition à l'autre (aucun côté
  favorisé). Le process `second_read` du Reader ne propose plus ce que le juge garde de la PREMIÈRE
  lecture ; un juge en panne propose tout et le dit (`judge_failed`). Mesuré sur les 77 pages
  manuscrites (LightOnOCR puis chandra, gemma-4-31b par Albert, 2 008 désaccords) : retenus 203 dont
  9 utiles, indécis 95 dont 0, écartés 1 710 dont 15 — tout accepter de ce que le juge retient fait
  **0,494** (seul 0,474, tout 0,371, relecteur parfait 0,529) : 37 % du gain possible, et dix fois
  moins de propositions à lire. ⚠ « Utile » = fait passer un test du banc : une borne basse, les tests
  ne couvrent pas chaque mot. Les indécis restent proposés : `judge_readings` rend aussi « indécis »
  pour un lot de désaccords auquel le modèle n'a pas répondu, et les écarter cacherait tout en
  silence (coût mesuré : 0,492 au lieu de 0,494). **deepseek-v4-flash en juge** (même dossier, par
  Albert, 82 min) : 32 appels sans réponse, **1 642 désaccords sur 2 008 restés sans avis** ; ses seuls
  « oui » font 0,476, et avec les indécis 0,406 — sous la première lecture seule. Le juge n'est donc
  pas interchangeable : gemma-4-31b tranche, deepseek se tait.
  Revérifié le 2026-12-06 : le juge vit au commun (`text_proposals.judged`, le Reader n'en donne que
  ses mots et son modèle), reçoit le contexte de la card (`card_context`), et n'est pas consulté
  quand le modèle de langage désigné EST le second lecteur (`judge_is_reader` — le garde-fou de
  `qc.py`) ; un désaccord resté SANS réponse se dit comme tel, et la relecture porte une note
  (`judge_partial`) — c'est ce que la mesure de deepseek a montré : sans elle, 80 % des désaccords
  passaient en silence pour « indécis ». ⚠ Ces chiffres viennent de scripts de session (les deux lectures gardées, puis jugées) :
  le banc du dépôt ne sait pas encore rejouer « deux lecteurs + juge » (`bench.keep_texts` n'a pas
  d'appelant) — ⏳ à lui donner avant de remesurer.
  **La propagation au lot** — `text_proposals.propagate`, `TRANSCRIBER_CORRECTION §8.6`.

✅ **MARCHE 1 LIVRÉE (2026-11-12, feu vert de Fabien) — le sélecteur borne l'inconnu.**
- **Code** : `model_selector._quality_ladder` (l'échelle des signaux dit désormais l'ÉTAGE qui a
  classé et les BORNES de sa population — `QualityLadder` ; `_quality_scalars` en reste la lecture
  courte, ses appelants inchangés), `unrated_verdicts` (les trois verdicts, coût le plus favorable
  « au mieux », le plus défavorable « au pire », gain seulement sur coût MESURÉ :
  `_cost_is_measured`, `_known_costs`), branché en fin de `_best_by_vram`. Bornes : rang centile
  0-100 par construction ; échelle de banc par l'étendue que la synchro écrit désormais
  (`benchmark_sync.value_range` → `population_range`, par échelle et pour le porteur ;
  `scale_population_bounds`, sens « plus bas = mieux » retourné ; `common_scale` dit l'échelle
  commune retenue) ; a priori et mesure interne : le lot. ⚠ Les lignes synchronisées AVANT ce jour
  n'ont pas d'étendue : bornes du lot jusqu'à la prochaine synchro (nuit, `benchmarks-refresh`).
- **Mesuré avant/après** (lecture seule, tous les lots réels du catalogue — tâche × local /
  distant / les deux × 3 budgets × 5 positions, `coding` pour `llm`/`vlm`, distants autorisés) :
  **1 365 tirages, 18 changent, tous au curseur 0 ou 15, deux tâches** — `text-to-speech` :
  coqui-xtts → Kokoro-82M ONNX (non noté, VRAM MESURÉE 1,04 Go sur 40 chargements, contre 2,0) ;
  `transcription` : qwen3-asr-0.6b → LinTO FR (non noté au rang, VRAM mesurée 0,88 Go sur 16 — et
  12,96 % de WER chez Linagora). Rien d'autre ne bouge. ⚠ Le Transcriber réel tire dans ses paliers
  `priority` (whisper d'abord) : la bascule y est sans effet ; le Synthesizer en « Rapide » rend
  désormais Kokoro ONNX.
- **Trouvé à la mesure, corrigé** : un local à `vram_gb = 0` (Phonon) sortait « battu même au
  mieux » — un coût INCONNU peut être le plus bas : il est indéterminé.
- **Gardes** : `tests_signal_scale_subset.UnknownQualityIsBoundedTest` (9) + l'étendue écrite par
  la synchro (`tests.TroisiemeBancEtSensTest.test_every_source_that_rates_the_model_is_recorded_in_priority_order`) ;
  contre-épreuve en processus (`mutate_in_process`), 7 mutations, 7 rouges distincts.
- ✅ **Vérifié en service le 2026-11-13** (après la relance de Fabien : web 00:20, workers 00:28,
  commit 22:25) : la route de la prévision du gunicorn servi rend, au compte de test, LinTO pour la
  transcription aux curseurs 0 et 15 (qwen3-asr-0.6b avec le sélecteur d'avant, rejoué au même
  instant) ; rien d'autre ne change sur ce chemin.

✅ **MARCHE 2 LIVRÉE (2026-11-13) — la prévision le DIT.** Le tirage remplit un rapport
(`select_model(report=…)`, rempli dans `_best_by_vram` : étage, bornes, modèles comparés, verdict de
chaque modèle sans note, `basis`) ; `auto_model.predict_model_choice` en tire `basis` (la phrase de
l'étage, `model_selector.STAGE_LABELS`, ou `UNRATED_WIN_LABEL` quand le choix est un modèle sans
note) et `unranked` (les noms des modèles « indéterminés ») ; `wama-params.js` (`_autoPreviewText`)
écrit « Prévu : … — selon : … ; sans note, non comparés : A, B, C (+n) — réévalué au lancement ».
Rien de plus quand il n'y a rien à dire (lot entièrement noté, ou lot d'UN modèle : AudioGen seul
des ambiances) — décision de Fabien, aucune interface de plus. Relevé sur le catalogue réel (compte
de test, curseurs 15 et 85) : **25 prévisions sur 39 tâches en disent plus** ; sept tâches n'ont
AUCUNE note (« taille seule, aucune note » : débruitage audio, profondeur, analyse de visage, mise
en page, synchronisation labiale, détection de données personnelles, texte vers vidéo) — c'est
l'inventaire du trou de notation, désormais visible. Gardes : `tests_auto_model.
PreviewSaysWhatItCouldNotCompareTest` (4, V8 sur le fichier servi), contre-épreuve 4 mutations, 4
rouges. 🔴 Le serveur web à relancer pour qu'elle serve. ✅ *(relevé du 2026-12-26 : relance faite et
trois points livrés (14/11, `6ba059de8` le 19/12, `1a46012ec` le 20/12) ; seules les cases périmées
restent.)* Reste du §30.1 : les notes calculées
dans `WamaModelHelp` (point 2), l'échelle principale par tâche (point 3), la mesure d'entrée (P4).
🔧 **Revérification (2026-11-13) — un second chemin de ma main, ramené** : « coût mesuré » et « coût
au pire » relisaient `extra_info['vram_measured']` à côté de la CASCADE commune
(`memory_manager.model_footprint_gb`, mesurée sans jamais descendre sous le poids des fichiers — la
mesure n'est qu'un plancher). L'accesseur `memory_manager.measured_vram_gb` est désormais le seul
lecteur de cette clé (la cascade, le sélecteur et `check_model_completeness` l'empruntent) ; le coût
au pire est l'empreinte de la cascade. Remesuré : mêmes 18 changements sur 1 395 tirages ; 532
tests des modules de la cascade et du sélecteur verts ; accesseur neutralisé → garde rouge.
✅ **Vérifiée en service le 2026-11-14** (relance de 09:35) : la route de prévision du gunicorn rend
`basis` / `unranked` (transcription au curseur 50 : « rang centile des bancs ; non comparés :
FrWhisper, linto… »). ⚠ La voix aux curseurs bas : Kokoro ONNX sans phrase — le chemin « déjà
chargé » (`prefer_loaded`) ne compare que les résidents, ici un seul ; la prévision pourrait dire
« déjà chargé » (noté, non fait).

✅ **POINT 2 LIVRÉ (2026-11-14) — les notes sous le select.** `WamaModelHelp.qualityNote` (brique
globale `wama-model-help.js`) dit la note la plus forte d'un modèle, avec son échelle : mesure WAMA
(`internal_quality`), sinon banc tiers (échelle, sens, rang dans SA population, « déclaré par
l'auteur », « périmée »), sinon a priori ; lue sur `/model-manager/api/models/db/`, qui portait déjà
ces champs — rien n'est recopié dans une description. « sans note » ne se dit que si un autre modèle
de la liste en a une (la règle de l'origine). La valeur d'un banc et celle d'une mesure WAMA se lisent
désormais par `WamaModelHelp.benchValue` / `internalValueText`, que la page du model manager emprunte
(ses deux écritures locales retirées). Gardes : `tests_cap_from_js.SortAndFactsTest` (2 tests neufs,
V8 — formes, règle « sans note », rendu sous le select) ; contre-épreuve 4 mutations, 4 rouges ; page
du model manager rendue (200) et ses 10 scripts inline analysés par V8 sans erreur.

⏳ **`AIModel.cost_tier` reste NON LU, et c'est délibéré** (question tranchée le 26/09,
demande initiale de Fabien de « brancher l'arbitrage honnête », retirée après mesure). Le
champ est bien renseigné par source (`external_sources` : albert `free` + souverain,
anthropic `metered`, claude_code `subscription`) mais **aucun consommateur ne l'ordonne**.
Le brancher dans le score du curseur demanderait d'inventer l'ordre ET des poids, et de
mettre des euros et des gigaoctets dans un même min-max — l'équivalence que cette même
section interdit. Or WAMA arbitre déjà « où partent mes données, à quel prix » **à
l'admission**. C'est là qu'un arbitrage de coût a son domicile : un niveau de `cloud_policy`
ou un ordre de sources, pas un second lieu qui divergerait du premier.

**Trois garde-fous non négociables** (`ROADMAP.md §16.5`, repris dans `wama/common/utils/qc.py`) :
1. **validateur indépendant du générateur** — autre famille de modèle, **ou contrôle
   déterministe** ; un modèle ne corrige jamais sa propre copie ;
2. **score relatif** — régression N vs N+1, détection d'écarts, escalade vers l'humain ; jamais une
   porte d'acceptation automatique ;
3. **jamais le seul filet RGPD** — pour l'anonymisation, le déterministe et l'audit humain sont le
   filet principal ; un juge automatique n'est qu'une alerte secondaire.

**L'ordre de construction** (`ROADMAP.md §16.7-4`, confirmé par Fabien le 2026-08-12 : *« si on le
fait mal, on risque d'introduire plus d'erreurs que de correction »*) : **des FAITS vers les
INFÉRENCES** — ① les gestes de l'utilisateur (`RunOutcome`), ② le désaccord entre systèmes
(divergence), ③ les métriques à vérité terrain, ④ le juge automatique **en dernier, et calibré
d'abord** là où une vérité humaine existe. *Métrique d'abord, boucle ensuite, autonomie en
dernier.* Un juge qui ne retrouve pas le verdict humain là où la vérité existe n'a pas à juger
là où elle n'existe pas (`run_outcome.correction_magnitude`).

---

## 1. Vocabulaire — cinq mots qu'on ne substitue pas l'un à l'autre

| mot | définition dans ce document | exemple |
|---|---|---|
| **confrontation** | mettre en regard deux sorties du **même travail** (deux modèles, deux réglages, une sortie et une référence) et rendre un **désaccord chiffré**, sans dire qui a raison | divergence de deux transcriptions du même passage |
| **vérité terrain** | une référence que l'on tient pour juste **indépendamment des modèles évalués** : humaine (correction), par construction (simulateur, dégradation synthétique d'un original), ou tierce (jeu publié) | la transcription corrigée à la main ; l'image haute résolution dont on dérive l'entrée basse résolution |
| **métrique** | une fonction déterministe **(sortie, référence) → nombre** au sens déclaré (plus haut / plus bas = mieux) | WER, IoU, PSNR |
| **juge** | un modèle (LLM, VLM) qui prononce un avis sur une sortie ; utile seulement **indépendant** et **calibré** | `qc.assess_output_quality`, `vision_probe.describe_image_ollama` |
| **indice** | l'agrégat par tâche et par modèle qui entre dans l'échelle des signaux : valeur, échelle, sens, population, version du protocole, date | `benchmark_meta` d'un `AIModel` |

**Les quatre sources de vérité, par ordre de confiance décroissante** :

1. **humaine** — corrections (`RunOutcome` signal `corrige`, `Transcript.corrected_segments_json`),
   choix explicites ; la seule qui vaille pour CALIBRER un juge ;
2. **par construction** — le simulateur émet ses étiquettes (`WAMA_APPRENTISSAGE.md §6.4`) ; une
   dégradation contrôlée d'un original (sous-échantillonner une image nette, bruiter un audio propre)
   fournit une référence exacte ET gratuite ;
3. **tierce** — bancs publiés (`benchmark_sync`), jeux étiquetés déclarés comme `dataset` ;
4. **consensus** — l'accord de N systèmes indépendants. ⚠ Ce n'est PAS une vérité : une majorité
   peut se tromper, et des modèles de même lignée se trompent pareil. C'est un **signal
   d'attention** (`wama/common/services/divergence.py`, en-tête), et au mieux un départage.

---

## 2. Les méthodes de confrontation — catalogue, définitions précises, état

Chaque méthode est définie par : ce qu'elle mesure, ce qu'elle **ne dit pas**, son ancrage à la
source (sans lequel elle mesure la fluidité et pas la fidélité, cf. `TRANSCRIBER_CORRECTION.md
§8.2`), son coût GPU, et son état dans le code. Les identifiants `M<n>` servent à la matrice §3.

### M1 — Divergence textuelle alignée ✅ (brique livrée)
- **Mesure** : sur deux sorties textuelles **segmentées et horodatées** du même média, alignement des
  segments par recouvrement temporel (≥ 30 %), puis désaccord par zone et global sur les **mots**
  (minuscules, ponctuation ignorée, apostrophe = séparateur). Un passage sans vis-à-vis compte
  comme divergence totale ; si un côté est plus de 2× plus fin, les rôles s'échangent.
- **Ne dit pas** : laquelle des deux a raison. Convergence sur un texte « incohérent » = la personne
  l'a probablement dit (deux systèmes n'hallucinent pas la même hésitation).
- **Ancrage** : sur l'audio, sans réécoute — deux systèmes ont entendu la même chose.
- **Coût** : nul (calcul pur) ; les deux passes ASR, elles, coûtent une inférence chacune.
- **Code** : `wama/common/services/divergence.py` (`divergence_texte`, alignement, seuils
  indicatifs `SEUILS`), `manage.py divergence_asr`. Trois pièges mesurés et corrigés :
  `TRANSCRIBER_CORRECTION.md §8.3`. Alignement rendu linéaire en pratique le 2026-09-23 (index des
  segments en face, résultat identique attesté par `tests_divergence`) : 1 h d'audio en 0,03 s —
  la condition pour l'utiliser à l'affichage (M6).
- **Extension due** : texte **non horodaté** (OCR par page ou par boîte ; description, résumé,
  génération : alignement par document entier, similarité de séquence de mots). 🔄 Première moitié le
  2026-12-04 : deux lectures d'une page se comparent mot à mot sur le document entier
  (`text_proposals.changes`) et leurs désaccords se PROPOSENT à l'utilisateur (« Seconde lecture » du
  Reader). Le score de désaccord par zone, lui, reste à écrire.

### M2 — Accord géométrique 🔄 (support par objet livré le 2026-10-16, `detections.support` ; F1 symétrique ⏳ — titre corrigé le 2026-10-31, il disait « ⏳ … jamais écrit »)
- **Mesure** : pour des boîtes, masques, points-clés ou boîtes orientées produits par deux modèles
  sur la même image : appariement par IoU (seuil déclaré, 0,5 par défaut, affectation optimale),
  puis **F1 symétrique** (chaque sortie tour à tour référence). Segmentation : IoU de masques ;
  pose : similarité de points-clés (OKS) ; profondeur : erreur RMSE invariante d'échelle entre deux
  cartes + corrélation de rang.
- **Consensus à N** (voir M6) : pour chaque objet, le **support** = combien de modèles l'ont trouvé.
- **Ne dit pas** : si l'objet existe. Deux détecteurs de même lignée (YOLO v8 / v9) partagent leurs
  biais ; un support de 2/2 y vaut moins qu'un support de 2/2 entre familles différentes.
- **Ancrage** : sur l'image ; les sorties portent leurs coordonnées.
- **Coût** : nul pour la confrontation.
- **Code** : rien ; `bench._bench_detection` rend déjà les comptes et confiances mais **jette les
  boîtes** — première chose à changer (§5, chaînon ③).
  🔄 **Premier morceau, 2026-10-16** : le SUPPORT de chaque objet pour des boîtes —
  `common/utils/detections.py::support` (regroupement par IoU ≥ `AGREEMENT_IOU` = 0,3), avec
  `boxes_at` qui ramène des documents pris à des tailles différentes à une même largeur. Son premier
  consommateur est le rapport des détecteurs de l'Anonymizer (`scripts/reports/build_anonymizer_report.py`,
  section « Agrandir une photo de foule avant de la détecter ? ») : une photo de foule et ses deux
  versions agrandies ×4 (SPAN, RealESR_G), passées à quatre détecteurs de visages et à SAM3. Mesuré :
  aucun agrandissement ne fait mieux que l'originale (88 % des visages confirmés au mieux, 85 % sur la
  version SPAN), mais réunir les trois images monte un détecteur à 97-99 %. L'accord n'est **rangé
  nulle part** : une mesure en `ResultEvaluation` donnerait aux détecteurs de visages une seconde
  échelle, et l'étage de mesure interne du sélecteur s'abstiendrait (« une échelle ou aucune »). Le F1
  symétrique deux à deux reste à écrire.

### M3 — Métrique à vérité terrain 🔄 (WER/CER `text_metrics`, cpWER/DER `diarization_metrics`, rappel/précision sur vraies boîtes `bench._bench_boxes`, LPIPS `bench._bench_upscale` livrés, rangés en `ResultEvaluation` ; mAP, PSNR/SSIM ⏳ — titre corrigé le 2026-10-31, il disait « ⏳ une seule vivante : la magnitude de correction »)
- **Mesure** : (sortie, référence) → nombre, sens déclaré. Par famille :
  transcription **WER/CER** ; OCR **CER** par page ; détection **mAP@0,5** ; classification
  exactitude / F1 ; recherche par embeddings **nDCG@10** sur un jeu déclaré ; agrandissement
  **PSNR / SSIM / LPIPS** ; débruitage audio **SNR gagné** ; profondeur **AbsRel / δ1** ;
  synchronisation labiale : métriques SyncNet (lib externe) ; **génération de texte contrainte** :
  rubrique déterministe (présence/absence, format, valeur exacte — ce que llmfit appelle
  `evaluate_response`) — valable UNIQUEMENT sur des consignes à réponse vérifiable, écrites par
  nous, en anglais, versionnées ; ce n'est pas une note de qualité de prose.
- **Ne dit pas** : rien au-delà du jeu de référence. Un modèle excellent sur le jeu et mauvais sur
  les données du labo est un jeu mal choisi (leçon MTEB du 02/09 : *un jeu se choisit sur ce que le
  catalogue a, pas sur ce que le banc propose*).
- **Ancrage** : total, par définition.
- **Coût** : nul pour la métrique ; la référence coûte (humaine) ou est gratuite (par construction).
- **Code** : `run_outcome.correction_magnitude` (distance sortie IA → correction humaine, sans
  interprétation) ; `divergence_asr` confronte déjà ASR et correction. ~~Aucune WER~~ — **WER et
  CER livrés le 2026-09-23** (`common/services/text_metrics.py`, mécanisme `text_metrics` ; même
  découpage en mots que M1). Aucune mAP, aucun PSNR dans le dépôt.
  **La porte d'entrée (Q6) est ouverte** au même moment : ports du RÉSULTAT
  (`INPUT_MODEL_MATCHING §6.7`), lecture des transcriptions externes, Sonal compris
  (`TRANSCRIBER_CORRECTION §10`). Reste l'adoption par le transcriber (stockage, surfaces, lot).
- ⚠ **Le corpus de vérité humaine du transcriber tenait en UN cas exploitable au 2026-08-13**
  (6 corrigés : 3 identiques à l'ASR, 1 cassé, 1 re-segmenté sans changement de texte). Et le jeu
  de Fabien (audio + transcription auto + transcription manuelle) **n'est pas dans WAMA** — ce sont
  des fichiers (§5, chaînon ⑤).

### M4 — Métrique sans référence 🔄 (mécanique commune + 1ʳᵉ mesure, 2026-10-22)
- **Mesure** : une propriété de la sortie seule. Image : qualité perceptive (NIQE, MUSIQ),
  similarité prompt ↔ image (CLIPScore) ; audio : DNSMOS pour un débruitage, intelligibilité pour
  une voix ; vidéo : constance temporelle (similarité entre trames successives) ; ASR : **confiance**
  du modèle (déjà lue par la heatmap du transcriber, en 2ᵉ priorité derrière la divergence).
- **Ne dit pas** : si la sortie répond à la demande. Une image nette hors sujet score haut.
- **Ancrage** : partiel (la sortie seule, parfois le prompt).
- **Coût** : un modèle léger par métrique (CLIP, DNSMOS) — donc du GPU, ou du CPU lent.
- **Code** : la confiance ASR ; et depuis le 2026-10-22 la **mécanique commune** d'une mesure
  sans référence — un process la DÉCLARE (`ProcessSpec.checks`), le registre la porte
  (`result_evaluation.register_check`), le squelette la joue après un lancement réussi, la ligne
  du process la garde, la bande des process et la face « Évaluation » la montrent. 1ʳᵉ mesure :
  la part de la PAROLE qu'une transcription couvre (`speech_activity.speech_coverage`, garde (b)
  du bloc « pourquoi Albert ne rend pas tout le texte », plus bas). Elle n'entre JAMAIS dans
  `ResultEvaluation` (mesure contre une référence, matière de l'indice ⑧).
  Gestes joués au navigateur depuis le 2026-10-27 : le scénario nocturne
  `transcriber.process_check_relaunch` (bande de la card + « Relancer avec » qui écrit le réglage
  proposé puis joue le ▶ du seul process, lancement intercepté) ; la face « Évaluation » d'un
  élément mesuré sans référence est gardée sur la route d'aperçu servie
  (`test_the_viewer_offers_the_evaluation_face_for_a_measure_alone`).

**Le texte confronté à SON audio — deux pistes (2026-11-18, proposition de Fabien).** *« Pour
vérifier la qualité verbatim d'une transcription, faire lire la retranscription par le service de
vocalisation et comparer par analyse phonétique l'audio original et l'audio synthétisé ; et ajouter
dans la preview commune une lecture par le service de vocalisation, un bouton à côté de Copier. »*

1. ✅ **L'écoute humaine — le bouton « Écouter » de toute face texte** (livré le jour même) : le
   panneau texte de l'aperçu commun (`media-preview.js`, `_textPane`) lit le texte que Copier
   copie par LA voix commune (`WamaAssistantVoice.speak`, forcée : geste explicite, même en muet ;
   voix et modèle du compte, texte préparé par le serveur, `text_for_speech`) ; pendant sa lecture
   il l'arrête. Toutes les apps en profitent sans rien déclarer (transcription, résumé,
   description, document lu, traduction). Garde : `tests_cap_from_js.TheTextFaceListensThrough…`
   (contre-épreuves : bouton retiré, lecture non forcée → rouges).
   ⏳ **Lire dans la langue du TEXTE** : `/api/tts-kokoro/` dit tout dans la voix et la langue du
   PROFIL (`assistant_voice`) — une transcription anglaise est lue par une voix française. La langue
   est souvent connue (`Transcript.language`, celle que la transcription a entendue) ; manquent une
   langue par demande à la route de voix et sa transmission par la face (la voix de cette langue :
   `voices.kokoro_voice`).
   ✅ **Décidé par Fabien le 2026-11-25** (« ok pour utiliser la langue détectée par défaut, mais
   laisser le choix de langue avec traduction instantanée ») — l'ORDRE des langues proposées à la
   lecture : (1) la langue du TEXTE, par défaut — l'original, jamais déformé ; (2) la langue du
   PROFIL, traduite (« tout automatiquement traduit selon sa langue préférée ») ; (3) toute autre
   langue choisie, traduite à la volée. La traduction est LA brique de la chaîne LLM
   (`common/utils/translator.translate_text`, source « auto » détectée, cache, glossaire), la langue
   d'un texte sans langue connue se lit par `common/utils/text_language.detect_text_language`. C'est
   le PRÉALABLE de la transcription traduite et de la lecture d'une traduction (`ROADMAP §8`
   phase 4). ⚠ **L'assistant a le même défaut, mesuré le même jour** : il ÉCRIT dans la langue du
   profil (consigne système, `assistant_engine._language_instruction`) et PARLE dans la voix du
   profil (`assistant_voice.py:70`), quelle que soit la langue du message reçu ou du texte qu'il
   dit (une citation anglaise est lue par une voix française). Même règle, même route de voix :
   la voix suit la langue du texte DIT. Rien de codé.
   **La mesure (point 2 ci-dessous) : décidée, APRÈS la page d'arrivée** (`CARD_DESIGN §11.8`
   exigence 6, 2026-11-25).
   ⚠ Ce n'est pas un outil de VÉRIFICATION : réécouter le texte sans l'original ne dit pas ce qui
   a été mal entendu. La page de correction le fait déjà (segment rejoué sur l'original, mot lu en
   surbrillance).
2. ⏳ **La mesure automatique — pas par synthèse, par le texte posé sur l'audio d'origine.**
   Comparer l'audio d'origine à un audio SYNTHÉTISÉ du texte mesurerait d'abord ce qui les sépare
   légitimement — voix, timbre, débit, pauses, bruit de fond, prise de son —, que ni les MFCC ni un
   alignement DTW n'effacent entre deux locuteurs ; et la synthèse ajoute SES erreurs (noms propres,
   nombres, sigles : la normalisation de M10). C'est l'écart de domaine déjà relevé pour M10
   (analyse du 2026-09-25, ci-dessous), sans même un ASR qualifié pour lire le résultat.
   ✅ **La forme qui ne quitte pas l'audio d'origine** : poser le TEXTE sur l'audio et lire ce que
   l'acoustique en dit, mot par mot —
   - **alignement forcé avec score** : l'aligneur acoustique du catalogue (étape « Alignement »,
     `common/services/acoustic_alignment.py`) place déjà chaque mot ; sa probabilité d'alignement
     (CTC) n'est pas encore exposée. Un mot que l'audio ne porte pas s'aligne mal. Précédent dans le
     même module : `doubt_words_over_silence` marque déjà un mot posé sur du silence ;
   - **phonèmes contre phonèmes** : reconnaître les phonèmes de l'original (modèle CTC de phonèmes),
     les comparer à ceux du texte (graphème → phonème) — un taux d'erreur phonétique par segment,
     qui voit l'homophone et la syllabe avalée là où un texte « corrigé » par un LLM les masque.
   **Où ça se range, sans chemin neuf** : une mesure SANS RÉFÉRENCE de la ligne Transcription, comme
   `speech_coverage` (`ProcessSpec.checks`, `result_evaluation.register_check`) — score sur la bande
   et la face « Évaluation » — et, par segment, une couche de plus de la heatmap de la page de
   correction (à côté de la divergence M1 et de la confiance du moteur). **Avant de s'y fier** : le
   CALIBRER contre M3 sur le corpus corrigé (le score bas doit tomber là où le WER est haut —
   corrélation par segment), comme toute mesure sans référence (§4.1). Modèle de phonèmes : par la
   route d'installation (ligne de catalogue), jamais tiré au premier usage.

### M5 — Juge modèle indépendant 🔄 (briques présentes, zéro consommateur)
- **Mesure** : un LLM ou un VLM d'une **autre famille** que le générateur note la sortie par rapport
  à la demande, en JSON strict, avec un drapeau « à revoir ». Pour le visuel : le VLM décrit la
  sortie, et la description est confrontée au prompt (présence des éléments demandés).
- **Ne dit pas** : rien de fiable **tant qu'il n'est pas calibré** : précision et rappel du juge se
  mesurent contre la vérité humaine (protocole `TRANSCRIBER_CORRECTION.md §8.5`), et l'hypothèse à
  réfuter y est écrite : le juge de cohérence signale des disfluences authentiques et rate les vrais
  mots mal reconnus. **Fidélité et fluidité sont anticorrélées sur de l'entretien.**
- **Ancrage** : aucun sur la source (le juge ne reçoit que du texte, jamais l'audio) — c'est le
  défaut structurel du §8.2, et la raison de son rang : dernier.
- **Coût** : une inférence LLM/VLM par item — sur cet hôte, une charge interdite (§7).
- **Code** : `wama/common/utils/qc.py` (`assess_output_quality`, garde-fous en tête) — 0 appelant,
  `bench` compris (re-vérifié le 27/08, `WAMA_LLM.md §5` ligne 12) ;
  `wama/model_manager/services/vision_probe.py` (description d'image par VLM local, consommée par
  le banc de légendage et le triage du smoke). *(Corrigé le 2026-10-31, mesuré : `describe_image_ollama`
  est devenu le client de vision COMMUN — describer `describer/backends/image_backend.py`,
  compréhension des références `common/utils/reference_comprehension.py`, outil de l'assistant
  `tool_api.py`, triage du smoke `common/services/ui_smoke.py:270`, banc de légendage `bench.py` —
  aucun usage comme JUGE.)*

### M6 — Accord multi-modèles (consensus) 🔄 (transcription livrée le 2026-09-23)
- ✅ **Transcription** : `result_evaluation.batch_agreement` — cards d'une même entrée d'un lot,
  M1 deux à deux (moyenné dans les deux sens), médiane par moteur, le plus isolé SIGNALÉ à partir
  de trois, jamais un tri ; ligne « Accord entre moteurs » de la card mère quand le lot n'a pas de
  référence. L'app déclare `input_identity` + `disagreement` (`TRANSCRIBER_CORRECTION §10.3`).
  Calibration contre M3 : possible dès qu'un même lot porte une référence (les deux se lisent).
- **Mesure** : sur N ≥ 3 sorties du même travail, la **médiane des divergences deux à deux** par
  modèle (M1 ou M2 selon la tâche) → un **taux d'isolement** : à quelle fréquence ce modèle diverge
  du groupe. Par item : le support de chaque élément produit.
- **Ne dit pas** : qui a raison. Un modèle isolé peut être le seul bon (un spécialiste visage face à
  trois généralistes, cas mesuré le 2026-08-12 : le meilleur modèle était le plus petit).
- **Règle** : signal d'attention et départage **à égalité** seulement ; **jamais un tri seul** ; se
  calibre contre M3 là où une vérité existe (le transcriber, dès que le corpus le permet).
- **Code** : ~~rien ; `bench.run_bench` produit la matière (une sortie par modèle) sans la confronter.~~
  `result_evaluation.batch_agreement` (`result_evaluation.py:625`, transcription, 2026-09-23 — cf.
  ci-dessus) ; rien pour les boîtes (M2 n'est rangé nulle part) ni hors lot *(corrigé le 2026-10-31)*.

### M7 — Signaux d'usage ✅ (captation générique livrée, gisement encore mince)
- **Mesure** : des **gestes** — `produit`, `echec`, `telecharge`, `corrige`, `relance`, `supprime` —
  captés par middleware sur les routes de file des 10 apps (`wama/common/middleware.py`,
  `WAMA_MEMORY.md §7bis`) et par le squelette de tâche (`task_skeleton`, `produit`/`echec`/`relance`),
  plus la correction du transcriber à la finalisation. Agrégés **par modèle** sur les exécutions à
  **un seul** modèle (`run_outcome.by_model` — ex-`par_modele`, renommé ; sur du multi-modèles, un geste ne dit pas lequel a
  démérité).
- **Ne dit pas** : pourquoi. « Supprimé » ne veut pas dire « mauvais » (en-tête de
  `run_outcome.py`). Un taux de relance ou de correction **par modèle, sur assez d'exécutions, avec
  accord stable** est le seul usage légitime (garde-fou 2).
- **Ancrage** : sur l'humain — c'est la meilleure source, et la plus lente à remplir.
- **Code** : `wama/common/services/run_outcome.py`, `common/models.py::RunOutcome`.

### M8 — A/B humain explicite ⏳ (et une contradiction à trancher)
- **Mesure** : deux sorties côte à côte (cards), l'utilisateur choisit ; le choix, agrégé, est une
  préférence humaine directe — la méthode des arènes (Elo), chez nous, sur nos données.
- **Ne dit pas** : grand-chose à petit effectif ; utile sur les tâches à sortie subjective
  (image, musique, voix) où aucune métrique ne tranche.
- ⚠ `ROADMAP.md §16.7` a posé : *`RunOutcome` se nourrit de ce que l'utilisateur fait DÉJÀ, jamais
  d'un geste ajouté* (« les boucles qui demandent à l'utilisateur de noter le système meurent »).
  Un vote A/B est un geste ajouté. → **décision Q4** (§8).
- 📜 **Forme proposée le 2026-11-12 : des ÉTOILES, lues comme des DUELS** (Fabien : 1 à 5 étoiles
  sur une échelle continue, fractions d'étoile comprises — *« explicite et précis »* ; laissé pour
  plus tard, après le travail en cours et si c'est vraiment pertinent). Une note absolue est la plus
  fragile qui soit (chacun son échelle ; le MOS d'écoute, note absolue sur 5, est critiqué pour sa
  faible fiabilité face aux tests par comparaison, MUSHRA/CMOS) : ne compter que l'écart d'étoiles
  d'une MÊME personne entre deux modèles sur une MÊME demande — un duel —, agrégé à la manière des
  arènes. Le cadre s'y prête : un lot « même prompt, une card par modèle » (motif du transcriber,
  §9bis). **Accord de Fabien** : une évaluation isolée ne fait pas foi, trop peu faussent un tirage
  (déjà la règle M7 et « accumulation avant confiance », §4.1). **Nuance retenue** : une échelle À
  PART (préférence humaine, population = les demandes réelles de WAMA) qui entre comme un étage aux
  mêmes règles, avec un écart SIGNIFICATIF (intervalles de confiance disjoints) plutôt qu'un seuil
  N — « seulement départager des modèles déjà notés » priverait de note les tâches qui en ont le
  plus besoin (musique, effets sonores : vérité nulle, matrice §3). Second usage : calibrer M4
  (CLAP) et M5 contre l'humain (§1).

### M9 — Auto-consistance 🔄
- **Mesure** : le **même** modèle, rejoué avec d'autres graines, températures ou paramètres ; la
  variance des sorties (M1/M2 entre les passes) est une **instabilité**, indépendante de toute
  référence. Pour l'ASR, deux passes à paramètres différents suffisent à alimenter M1
  (`TRANSCRIBER_CORRECTION.md §8.3` : « même modèle à paramètres différents »).
- **Ne dit pas** : si la sortie est bonne — un modèle peut être stablement faux.
- **Coût** : k inférences par item.
- **Code** : ✅ 2026-12-04, la dispersion du SCORE dans un lot d'évaluation : chaque passage garde sa mesure
  et ses conditions (`ItemRevision.measures`, `conditions`), la ligne du lot dit l'étendue dès deux passages
  comparables — même référence, même protocole, mêmes réglages, même consigne — et l'écart type dès trois,
  en nommant répétabilité ou reproductibilité selon que les conditions ont changé
  (`result_evaluation._spread`). Les passages se lancent d'un geste : « Lancer plusieurs passages… », menu « … »
  d'un lot mesuré, ou `launch_batch(passes=N)` (2 à 10). Depuis le 2026-12-14 le passage est une unité DU
  LOT (`batch_plan.repetition_issue`, qui remplace `process_control.launch_next_pass` : le suivant part quand
  toutes les cards ont fini celui-ci), chacun gardé en version sur demande — `ROUTE §10.6` 4.5, marche 5.
  Corrigé le 2026-12-05 : un passage refait TOUS les process (il ne rejouait que ce qui n'était plus à jour),
  et une mesure dont le modèle de la card n'a pas rejoué est dite reconduite (`carried`) et n'est pas un
  passage — sans quoi un résumé refait comptait la même transcription deux fois (`WAMA_COLLABORATION §7.0`).
  ⏳ La dispersion des SORTIES, la courbe par modèle, la fiche du modèle.
  `bench` accepte `runs` pour la génération de texte (le débit, pas la variance des sorties).
- 📜 **Précisé le 2026-11-12 (idée de Fabien) : DEUX notes, RÉPÉTABILITÉ et REPRODUCTIBILITÉ**, au
  sens de la métrologie (VIM, ISO 5725 : mêmes conditions / conditions changées ; l'ACM, en 2020,
  dit repeatability / reproducibility / replicability selon l'équipe et les artefacts) :
  - **répétabilité** — même modèle, même entrée, mêmes réglages, même machine. Graine FIXÉE : le
    DÉTERMINISME (identique ou non — pas garanti même à température 0 : Atil et al., arXiv
    2408.04667 ; Blackwell et al., 2410.03492) ; graine LIBRE : la DISPERSION à température donnée ;
  - **reproductibilité** — une condition change : quantification (GGUF Q8 / BF16), moteur
    (Ollama / transformers), version de librairie ou d'environnement (multi-venv), GPU, local /
    distant ;
  - **la courbe par modèle** (Fabien) : dispersion en fonction de la température (de la guidance,
    du nombre de pas…), linéaire ou à seuil — un PLAN D'EXPÉRIENCE (`axes[]` : température ×
    graine × répétition, A1/A5 livrées), sur les réglages de tirage déjà déclarés par moteur
    (température, graine, top_p — 2026-10-22, `WAMA_VISION_COMPLET §1.5`) ;
  - **deux dispersions à ne pas confondre** : celle des SORTIES (distance entre deux passes, par la
    méthode de la tâche — M1, M2, distance CLAP, LPIPS) et celle du SCORE (écart-type d'un WER) ;
  - **ce ne sont PAS des notes de qualité** (un modèle peut être stablement faux ; en génération la
    variété est souvent voulue) : jamais dans l'échelle des signaux ; affichées sur la fiche du
    modèle, EXIGENCE possible à l'admission (stimuli reproductibles d'une expérience), et mesure
    du nombre de passes qu'une autre note exige (condition déjà posée par Q5) ;
  - **où elles se mesureront** (2026-12-01, décision de Fabien) : dans le LOT d'évaluation, par les
    révisions de ses cards — la mesure se rattache à la révision au lieu d'écraser la précédente,
    le catalogue ne compte que la dernière. Détail, avis du concile et questions ouvertes (passe
    du lot, conditions de la passe) : `WAMA_COLLABORATION §7.2`, bloc du 2026-12-01 ;
  - **l'existant externe** : surtout des LLM, peu de modèles, rien de lisible par machine — Atil et
    al. (TARr@N / TARa@N sur 10 passes), τ-bench (pass^k : réussir k fois sur k), balayages de
    température (Renze & Guven, EMNLP Findings 2024 : pas d'effet significatif sur la justesse
    entre 0 et 1 ; « Hot or Cold? », arXiv 2506.07295 : le seuil de dégradation monte avec la
    taille). Aucun banc de répétabilité trouvé pour l'audio ou l'image : mesure INTERNE.

### M10 — Aller-retour (round-trip) ⏳
- **Mesure** : chaîner deux modèles **indépendants** et mesurer la perte au retour : voix →
  ASR → WER contre le texte d'entrée (intelligibilité d'un moteur TTS, jugée par un ASR d'une autre
  famille) ; traduction aller puis retour → similarité ; image générée → légende par VLM → présence
  des éléments du prompt.
- **Ne dit pas** : lequel des deux maillons a perdu. Il faut un second maillon **déjà qualifié**
  (l'ASR par M3) pour attribuer la perte au premier.
- **Ancrage** : sur l'entrée (le texte, le prompt) — réel mais indirect.
- **Coût** : deux inférences par item.
- **Code** : rien de dédié. ✅ **Le transport existe** (vérifié le 2026-09-25) : le studio enchaîne
  les apps (`studio/tasks.py::run_pipeline_task`, ordre topologique ; `generic_runner`, triade
  create/start/poll), et `texte → synthesizer (audio) → transcriber (audio)` s'y câble — joué en
  réel ce jour-là, il a révélé un défaut du runner commun (chemin passé en URL encodée, un nom
  accentué perdu entre deux nœuds — corrigé `822d991f`). ⏳ Manquent : la RÉFÉRENCE propagée
  (l'entrée du nœud amont devient le `reference_result` du nœud aval, que `result_evaluation`
  mesure déjà), et les jeux déclarés (chaînon ①).

**M10 appliqué à la parole — analyse critique (2026-09-25, proposition de Fabien, orientation actée).**
Deux boucles distinctes, qui n'ont PAS la même solidité :

1. **Texte → synthèse → ASR, pour classer les ASR** (vérité = le texte source, exacte et gratuite).
   ⚠ **Écart de domaine** : une voix de synthèse est propre, régulière, sans bruit, sans
   hésitation ni chevauchement — l'inverse d'un entretien. Les ASR y saturent (Whisper rend une
   phrase Kokoro mot pour mot, mesuré le 2026-09-24) : le classement discrimine peu et ne se
   transpose pas à l'oral spontané. ⚠ Biais de FAMILLE (un ASR peut mieux reconnaître les artefacts
   de son cousin TTS : Qwen3-ASR/Qwen3-TTS, VibeVoice). ⚠ Normalisation : un TTS lit « 12 » en
   « douze » — textes sans chiffres ni abréviations, ou normalisation des deux côtés
   (`comparable_words` ne traite pas les nombres).
   **Son vrai rôle : banc de NON-RÉGRESSION et de tests CIBLÉS** — pannes grossières (bascule de
   langue, hallucination sur silence, boucle de jetons, découpage des longs fichiers), **diarisation
   à vérité exacte** (chaque tour lu par une voix différente), termes du labo (mots-clés), fichiers
   longs, horodatage ; rapproché du terrain par **dégradation** (bruit, réverbération, chevauchements
   ajoutés). Il ne devient JUGE de classement qu'après **calibration** : même classement sur le
   corpus réel corrigé et sur le banc synthétique (corrélation de rangs) — sinon il reste un
   détecteur de pannes.
2. **Texte → TTS → ASR qualifié, pour juger les TTS** (le M10 de la matrice §3).
   🔴 **Règle anti-circularité** : l'ASR juge se QUALIFIE SUR DE LA PAROLE HUMAINE (corpus corrigé,
   M3), jamais sur de l'audio de synthèse — sinon il est choisi pour les voix qu'il jugera, et les
   favorise. C'est le « second maillon déjà qualifié » ci-dessus. Au mieux, **deux ASR de familles
   différentes**, et jamais de la famille du TTS jugé. Lecture **relative** (les erreurs propres de
   l'ASR pèsent à peu près pareil sur tous les TTS — à peu près seulement).
   ⚠ Le WER ne mesure que l'**intelligibilité** : une voix robotique bien articulée sort première,
   et le modèle de langue de l'ASR RÉPARE une synthèse pâteuse (le CER est plus sévère). À compléter :
   ressemblance de voix (clonage : empreinte vocale — le modèle d'empreinte de pyannote est déjà sur
   le disque), naturel (M4, prédicteur de note sans référence), prosodie (M8).

**Généralisation en pipelines d'évaluation** — même mécanique (deux nœuds + une évaluation dont la
référence est l'entrée du premier), valeur très inégale : vérité EXACTE d'abord — `upscale` /
`denoise` (dégrader un original → PSNR/SSIM), `ocr` (rendu → image → CER) ; puis TTS→ASR ; puis
**imager → describer**, le plus fragile : le WER n'y a aucun sens (décomposer le prompt en
questions vérifiables posées à un VLM), le juge hallucine (famille différente, calibré), et la
référence est la demande de l'UTILISATEUR, pas le prompt enrichi par l'imager ; l'esthétique reste
aux Elo tiers et à l'humain. Traduction aller-retour : faible (un aller-retour parfait n'atteste pas
l'aller). Composer, avatarizer : quasi rien.

**Ordre acté** : (1) qualifier les ASR sur le corpus réel corrigé ; (2) banc synthétique ASR en
non-régression et tests ciblés, calibré avant d'être juge ; (3) TTS jugés par l'ASR qualifié (+ un
second ASR, + ressemblance de voix) ; (4) boucles à vérité exacte (upscale, denoise, OCR) avant
imager→describer. **Garde-fous** : jeux synthétiques DÉCLARÉS comme tels (A2) ; **interdiction
d'entraîner** sur des sorties des modèles évalués (§4.3) ; textes du domaine du labo plutôt que
génériques.

---

## 3. La matrice tâche × méthode — ce qui s'applique, avec quelle vérité, et quel levier

Lignes = le vocabulaire `ModelTask` (`wama/model_manager/models.py`) plus deux familles hors
vocabulaire (attributs de visage, spécialisation traduction). Colonnes : la vérité terrain
**accessible** (source, §1), la confrontation **sans** vérité, le juge, le banc **tiers** déjà
apparié (`benchmark_sync.CATEGORIES`), le **levier** d'auto-amélioration hors modèle (§4.2), et
l'état de la mesure interne aujourd'hui.

| tâche (`ModelTask`) — apps | vérité terrain accessible | confrontation sans vérité | juge | banc tiers | levier hors modèle | état |
|---|---|---|---|---|---|---|
| `transcription` — transcriber | **humaine** : corrections finalisées (`corrected_segments_json`) ; corpus externe de Fabien (audio + auto + manuel, hors WAMA) | **M1** deux ASR (ou M9 deux réglages), heatmap 1ʳᵉ priorité | M5 cohérence LLM, **cantonnée** (bascule de langue, boucle de jeton, segment tronqué — jamais « incohérence sémantique ») | Open ASR **fr** (WER, sens bas) | profils de correction (`§8.4`), paramètres d'écoute, glossaire ; **finetuning ASR** sur les paires corrigées (§4.3) | M1 ✅ · M3 WER ✅ · corpus ✅ (chaînons ⑤ ⑥, 2026-09-23 — cette case disait ⏳ jusqu'au 2026-10-26) · M4 parole couverte ✅ (2026-10-22) |
| `captioning` — describer, banc, triage smoke | rare ; corrections de description (non captées : le describer n'appelle pas `corrige`) | M6 accord entre VLM (M1 non horodaté), **M10** légende ↔ éléments attendus | M5 VLM d'une autre famille | Arena **vision** (Elo) | consigne au modèle multilingue (langue de sortie), skill de domaine (aucun `PROMPT_TARGET` describer aujourd'hui), contenu RAG (vocabulaire du labo), traduction de sortie (`WAMA_LLM.md §2bis`, non branchée) | 🔄 *(relevé du 2026-12-26 : traduction de sortie branchée au Describer le 21/12 (`eb29e6d27`) ; reste toute mesure de la légende, aucun jeu.)* |
| `ocr` — reader | **humaine** : texte corrigé ; par construction : rendu d'un document numérique → image → OCR (référence exacte, gratuite) | M1 non horodaté entre moteurs (docTR / olmOCR / glm-ocr) | M5 LLM (correction post-OCR — même risque de réécriture qu'en §8.2) | Arena **document** (LLM frontière ; nos moteurs n'y sont pas) ; **classements officiels du Hub** (olmOCR-Bench, MDPBench, Real5-OmniDocBench, ParseBench — valeurs DÉCLARÉES, 2026-10-10) | prétraitement, moteur par type de document, correction LLM bornée | ⏳ |
| `text-generation` — assistant, enrichissement, résumé/cohérence du transcriber, rôles wama-dev-ai | **par construction** : consignes à réponse vérifiable (rubrique M3, anglais, versionnée) ; humaine : corrections de résumé (non captées) | M6 entre LLM ; **M9** (température) ; M7 (relance, correction) | M5 LLM d'une autre famille (`qc.py`) | AA Intelligence Index, scores par famille d'épreuves (`benchmark_meta['family_scores']`, lus par `select_model(benchmark_family=…)`), Arena text | **skills** de rôle (`assistant-*.md`) et d'enrichissement (`<app>-<domaine>.md`), `prompt_contract` par modèle, contenu RAG, tier de modèle | 🔄 (débit ✅ depuis le 14/09, coût seulement) *(relevé du 2026-12-26 : le CODE a son banc depuis le 21/12 (`60622bbbc`) ; restent résumé, consignes et assistant.)* |
| `feature-extraction` — embeddings du RAG | **tierce** : jeu français déclaré (MTEB, 4 tâches) ; **interne** : paires question → passage attendues sur le corpus du labo | rappel croisé (deux modèles, mêmes requêtes : recouvrement des k premiers) | — | MTEB `mteb_fr_retrieval` | découpage (`chunking`), niveau de rappel, modèle | banc tiers ✅ · interne ⏳ |
| `translation` — translategemma (tâche principale), tout modèle de conversation (secondaire), `TranslatorService` *(tâche depuis le 2026-12-20, ex-spécialisation)* | **par construction : FLORES+** (traductions publiées, alignées) | **chrF** contre la référence (`bench --task translation`, 2026-12-20) ; M10 aller-retour ; M6 entre modèles multilingues | M5 LLM d'une autre famille | — (AA n'expose pas la traduction) | **glossaire** ne-pas-traduire, découpage, modèle | 🔄 |
| `text-to-speech` — synthesizer, service TTS | par construction : le texte d'entrée | **M10** voix → ASR qualifié → WER ; M4 intelligibilité | M5 (faible : un juge ne « voit » pas la prosodie) | AA Elo TTS, Arena TTS (XTTS : 919, seul du lot) | voix, moteur, paramètres ; M8 (subjectif) | ⏳ |
| `audio-enhance` — enhancer | **par construction** : bruiter un audio propre → SNR gagné, ou ASR-après vs ASR-avant | M4 DNSMOS | — | — | moteur, paramètres | ⏳ (gratuit à construire) |
| `denoise` (image) — enhancer, converter | **par construction** : bruiter une image nette → LPIPS contre l'original | — | — | — | moteur, curseur | ✅ **LPIPS (2026-12-04)** : `bench --task denoise --benchmark upscale_div2k_val_v1 --record` — mêmes 100 images que l'agrandissement, bruit gaussien σ = 25 reproductible ; LUE au tri. GaterV3 0,112 · IRCNN moyen 0,215 · IRCNN fort 0,279 (`PROSPECTION_PIPELINE`, session du 2026-12-04) |
| `detect`, `segment`, `obb`, `pose`, `classify` — anonymizer, cam_analyzer, face_analyzer, banc | **tierce/humaine** : jeux annotés déclarés (`dataset`) ; ⚠ aucune vérité sur les collisions de cam_analyzer (mesuré 13/09) ; **par construction** : le simulateur (`WAMA_APPRENTISSAGE.md §6.4`) | **M2** + **M6** support par objet ; M9 (seuils) | M5 VLM (« y a-t-il un visage ici ? ») — filet RGPD **secondaire** seulement | aucun flux tiers neutre (PwC mort, Roboflow = éditeur) — **mesure interne seule** | couverture de classes (`model_coverage`), seuils de confiance, concepts SAM3 (KIND `concept`, skill `anonymizer-detection.md`), **finetuning** détecteur sur données du labo (§4.3) | ~~M2 ⏳~~ rappel/précision sur WIDER FACE val ✅ (`bench --task detect-boxes`, 2026-10-10/11, lu au tri `model_coverage.py:315-320`) · rappel par contenant ✅ (`detect-recall`) · M2 support 🔄 (`detections.support`) · saturation ✅ (`bench`) *(corrigé le 2026-10-31)* |
| `depth-estimation` — cam_analyzer, banc | **par construction** : simulateur ; **aval** : `placement_spread` du re-calage du plan de sol (métrique de tâche déjà utilisée par l'app) | **M2** cartes (RMSE invariante d'échelle) | — | — | modèle, résolution d'entrée | banc ✅ (couverture, médiane, focale) · confrontation 🔄 *(relevé du 2026-12-26 : mesurée contre une vérité terrain depuis le 01/12 (`6c1ad194f`, ordre et mètres) ; reste la comparaison de cartes entre modèles.)* |
| `text-to-image`, `image-to-image` — imager | quasi nulle (subjectif) | **M10** légende VLM ↔ prompt ; M4 CLIPScore, qualité perceptive ; M9 graines | M5 VLM d'une autre famille | AA Elo / Arena Elo (t2i, image edit) | **skill** `imager-image.md`, `prompt_contract` du modèle, prompt négatif, pas/guidance ; M8 | ⏳ |
| `text-to-video`, `image-to-video` — imager | quasi nulle | M10 sur trames-clés ; M4 constance temporelle | M5 VLM | AA / Arena Elo (t2v, i2v) | skill `imager-video.md`, contrat, paramètres ; M8 | ⏳ |
| `image-to-3d` — modeler, studio | **par construction** : photographier un objet 3D connu, le refaire d'après la photo, comparer | — | — | — | moteur, finesse, cadrage | ✅ **ressemblance vue de 8 angles, LPIPS (2026-12-30)** : `bench --task image-to-3d --benchmark object_shape_gltf_v2 --record` — quinze objets de Khronos aux proportions déformées (ces modèles ont pu les apprendre par cœur), deux angles, lue au tri ; dix photos ne départageaient pas les trois moteurs (résultats : `ROADMAP §17ter.1`). La FORME seule (écart entre surfaces) ne départageait pas les moteurs ; elle reste gardée au détail de la mesure |
| `rigging`, `place-reconstruction` — studio | par construction : retrouver le squelette d'un personnage fabriqué ; confronter le parcours de l'appareil à sa trajectoire réelle | — | — | — | moteur, nombre d'images | ⏳ — le second mesuré à la main une fois (`ROADMAP §17ter.1`) |
| `upscale` — enhancer, converter→enhancer | **par construction** : sous-échantillonner un original net → PSNR/SSIM/LPIPS exacts | M2-like (différence entre sorties) | — | — | moteur, échelle, paramètres | ✅ **LPIPS (2026-10-14)** : `bench --task upscale --benchmark upscale_div2k_val_v1 --record` — DIV2K val (100 PNG 2K), réduction bicubique du facteur du modèle, LPIPS AlexNet contre l'original ; échelle `internal_lpips_bicubic_x<N>_v1` (le facteur fait la population), vitesse en s/Mpx d'entrée dans la boucle d'ETA ; LUE au tri (Q3). PSNR/SSIM ⏳ (décision de Fabien : LPIPS d'abord). Mesuré en ×4 : SPAN 0,173 · RealESRGAN 0,244 · BSRGAN 0,255 · RealESR_G 0,300 · Swin2SR 0,326 · Animex 0,348 (×2 : BSRGAN 0,155). ⚠ Swin2SR ne passait qu'après la correction du jour : son `preprocessor_config.json` déclare `do_pad`/`pad_size: 8`, lu par `AIUpscaler` ; sa fidélité (PSNR, banc tiers du 06/10) ne se voit pas en LPIPS, qui pénalise le rendu doux |
| `text-to-music`, `text-to-audio` — composer | nulle | M4 similarité prompt ↔ audio (CLAP-like) ; M9 | M5 LLM sur étiquettes (faible) | — (AA : pas d'API musique) | skill `composer-music.md`, **`prompt_contract`** (MusicGen 30-80 mots vs MiniMax 250-450 : le contrat prime), paramètres ; M8 | ⏳ |
| `lip-sync` — avatarizer | par construction : l'audio d'entrée | métriques SyncNet (lib externe) ; M10 (lecture labiale, hors de portée) | M5 VLM (faible) | — | modèle, paramètres | ⏳ |
| attributs de visage — face_analyzer (DeepFace : âge, genre, expression) | **tierce** : jeux étiquetés déclarés | M6 entre moteurs | — | — | moteur par attribut | ⏳ |

Lecture de la matrice :
- **quatre tâches ont une vérité terrain GRATUITE, par construction** — `upscale`, `denoise`,
  `ocr` (rendu → image), `text-to-speech` (aller-retour) : c'est là que M3 se construit d'abord,
  sans corpus humain ;
- **une tâche a la seule vérité HUMAINE du dépôt** — `transcription` : c'est le banc de
  calibration de tout juge (§0) ; tout dépend du chaînon ⑤ (faire entrer le corpus) ;
- **les tâches génératives visuelles et sonores n'auront jamais de vérité** : elles vivent de
  M10, M4, M5 calibré et M8 — et de leurs bancs tiers (Elo), déjà appariés ;
- **la vision de détection n'a AUCUN banc tiers** : la mesure interne (M2, M6, jeux annotés) est
  sa seule source, ce qui en fait le deuxième chantier après le transcriber.

---

## 4. Les deux consommateurs des confrontations — et la voie complémentaire

### 4.1 Mesure interne : de la confrontation à l'indice

Un indice interne entre dans l'échelle des signaux **comme les bancs tiers y entrent**, avec les
mêmes règles, écrites dans `benchmark_sync.py` :
- une **échelle nommée** par (tâche, méthode, version de protocole) — `internal_wer_fr_v1`,
  `internal_iou_consensus_v1`… — avec sa **direction** (`'higher'`/`'lower'` = plus haut / plus bas est
  mieux ; clés `benchmark_meta` passées en anglais le 2026-09-19) ; jamais une valeur nue ;
- une **population** (les modèles mesurés sur le même jeu, dans la même passe) : l'indice n'est
  comparable qu'à l'intérieur d'elle ; le rang centile s'y lit ;
- une **version de protocole** : changer le jeu, le seuil d'IoU ou la rubrique change l'échelle —
  les anciennes valeurs ne se comparent plus (leçon `rubric_version` de llmfit) ;
- **règle de lot** : le tri par indice interne ne s'applique qu'à un lot **entièrement** mesuré ;
  sinon on redescend d'un étage (banc tiers, a priori, VRAM) ;
  ⚠ **corrigé le 2026-10-14 à la mesure du code** : depuis le 2026-09-26 (demande de Fabien),
  TOUT étage se juge sur le SOUS-ENSEMBLE qu'il couvre (`_quality_scalars`) — un modèle non
  mesuré ne gagne pas par défaut et ne fait plus tomber les autres. L'étage interne suit la même
  règle, avec deux bornes de plus : au moins DEUX modèles du lot sur la même échelle ET le même
  jeu de références, et UNE seule telle échelle (deux — WER et CER, visages et plaques — et
  l'étage s'abstient : laquelle compte n'est pas à deviner) ;
- **en lecture d'abord** (cards, page du model_manager, volet droit), **dans le tri ensuite**
  (décision Q3), et **accumulation avant confiance** : un indice issu d'une passe sur trois
  échantillons est une anecdote. ✅ **Dans le tri depuis le 2026-10-14** (Q3 tranchée :
  générique) — `model_selector._internal_values`, EN TÊTE de l'échelle des signaux.

Domicile proposé : `benchmark_meta` porte déjà source, échelle, sens, rang, population — un indice
interne y trouve sa place sous une source `internal` ; `sync_benchmarks` n'y touche pas (il ne
réécrit que les sources tierces qu'il connaît). ⚠ À vérifier au code avant d'écrire : ce que
`synchronize` fait d'une clé de source inconnue (décision Q8).
✅ **Tranché par le code (2026-09-23 puis 2026-10-14)** : aucun domicile écrit — `synchronize`
remplace `benchmark_meta` entier ; la sélection LIT la note calculée (`internal_scores`, qui porte
désormais l'empreinte de son jeu de références, `reference_set`).

### 4.2 Auto-amélioration : quand le levier n'est pas le modèle

Le mot d'ordre de Fabien : *« l'idée dans WAMA est l'auto-amélioration, pas seulement la
confrontation de modèles »*. Une confrontation qui dit « le modèle B fait mieux que A » ne dit pas
**pourquoi** ; or dans la chaîne réelle (`WAMA_LLM.md §2`), la sortie dépend d'au moins six leviers
qui ne sont pas le modèle. **Les leviers, tels qu'ils existent dans le code** :

| levier | où il se déclare | tâches qu'il touche | comment on le confronte |
|---|---|---|---|
| **skill d'enrichissement** `<app>-<domaine>.md` | `wama/common/prompt_skills/`, résolution `PROMPT_TARGETS` (`app_metadata.py`) | génération image / vidéo / musique / audio, concepts SAM3 | **même modèle, même entrée, deux versions du skill** → M10 / M4 / M5 / M8 ; le skill est le facteur, le modèle est fixé |
| **rôle** de l'assistant `assistant-*.md` | `common/utils/assistant_skills.py` | génération de texte (assistant) | idem, avec M3 (consignes vérifiables) et M7 (relances) |
| **contrat de prompt** du modèle `prompt_contract` | manifeste `model` → `AIModel.prompt_contract` (`WAMA_LLM.md` § skills, doctrine du 26/08) | tout ce qui passe par `process_prompt` | deux contrats → mêmes méthodes ; **le contrat prime sur le skill**, on le mesure en premier |
| **glossaire** ne-pas-traduire, **routage** de langue | `translator.py`, `lang_routing.py` | tout prompt traduit | M10 aller-retour, M5 |
| **contenu RAG** (niveau `user` / `unit`) | geste explicite (`WAMA_MEMORY.md §7ter`) ; hook B fermé pour les apps (`WAMA_LLM.md §5` ligne 4) | assistant ; apps quand le hook sera ouvert | **avec / sans** rappel sur la même consigne → M3 / M5 / M7 |
| **paramètres** d'app et **curseur** `quality_intent` | schémas de paramètres, `read_quality_intent` | toutes | M9 (balayage), puis M3/M2 selon la tâche ; c'est un A/B **objectif**, jamais visuel (règle du transcriber) |
| **profil** de correction (verbatim / CR / cours / sous-titrage) | `TRANSCRIBER_CORRECTION.md §8.4` (politique déclarée, pas variante de prompt) | transcription | M3 contre la correction humaine, par profil |
| **sélection** de modèle (échelle des signaux) | `model_selector` | toutes | c'est la boucle A elle-même |

**La boucle d'amélioration, chaînon par chaînon** (elle réutilise §5) :

```
mesure (indice interne, M7) ──▶ écart constaté (régression N vs N+1, modèle isolé, taux de relance)
   ──▶ DIAGNOSTIC : lequel des leviers explique l'écart ?  (modèle fixé, un facteur à la fois)
   ──▶ VARIANTE du levier (nouvelle version du skill / du contrat / du paramètre / du contenu RAG)
   ──▶ A/B OBJECTIF sur le même jeu (M3 si vérité, sinon M10/M4/M6, M8 si subjectif)
   ──▶ ADOPTION GOUVERNÉE ──▶ SURVEILLANCE (M7, régression) ──▶ retour à la mesure
```

**Qui décide de l'adoption — la règle proposée, à trancher (Q5)** :
- une variante de **skill, de rôle, de contrat** est du **texte de consigne** : elle se propose
  (diff), elle se mesure, elle se **valide par un humain** — jamais d'auto-application. C'est le
  contrat déjà posé pour wama-dev-ai (`PENDING_HUMAN_VALIDATION`, `AGENTS.md §Collaboration`) ;
  un LLM peut **rédiger** la variante, il ne l'installe pas ;
- une variante de **paramètre numérique** (seuil, pas, guidance) peut s'auto-ajuster **dans des
  bornes déclarées** par le schéma de paramètres, sur A/B objectif répété, avec journal — c'est le
  seul cas où l'autonomie est envisageable, et en dernier (`§16.7-4`). ✅ Premier cas le 2026-12-31, sur un réglage de
  MOTEUR : la longueur des passages (`engine_tuning`, §9bis) ;
- le **contenu RAG** ne s'auto-alimente jamais : l'entrée est un geste (`WAMA_MEMORY.md §7ter`).

### 4.3 La voie complémentaire : réentraînement / finetuning, hors WAMA, depuis WAMA

Cadre déjà tranché (`WAMA_APPRENTISSAGE.md §2`) : **WAMA n'entraîne pas ; il DÉCLARE, DÉCLENCHE
et RÉINGÈRE.** Un entraînement est un `pipeline` dont la sortie est un `model` ; pas de kind
nouveau. Ce que la boucle qualité y apporte, et rien d'autre :
- **la donnée d'entraînement est la vérité terrain de §1** — les paires (sortie IA → correction
  humaine) du transcriber sont le seul corpus du dépôt ; les jeux annotés de détection du labo, le
  simulateur, en sont les suivants. La boucle qualité **produit** ces paires (M7 `corrige`,
  chaînon ⑤) ; sans elle, il n'y a rien à finetuner ;
- **le déclencheur est un indice** : un modèle dont l'indice interne stagne sous les autres alors
  que ses corrections s'accumulent est le candidat ; la décision reste humaine ;
- **ce que WAMA déclare** : A2 provenance réel / synthétique propagée (interdiction d'entraîner sur
  du synthétique produit par le modèle évalué — barrière, pas consigne), A3 `trained_from`
  {dataset, pipeline, metrics, split}, A4 régime exécuté par WAMA / exporté ; **réingestion** par
  manifeste `model` + `ingest()` (connecteur MLflow, `§4` du même doc) ;
- **où ça a du sens**, par tâche : **ASR** (adaptation au français d'entretien, aux termes du labo)
  et **détection** (objets et scènes du labo) — les deux tâches qui ont, ou auront, une vérité ; pas
  les génératifs, qui n'en ont pas et dont le levier est le prompt ;
- **la mesure après réingestion** est la même qu'avant : le modèle finetuné entre dans le lot et se
  confronte (M3 sur un **split** tenu à l'écart de l'entraînement — c'est le champ `split` d'A3).

### 4.4 🔄 La CATÉGORIE de l'entrée fait la population — chantier à part (Fabien, 2026-10-28)

*(relevé du 2026-12-26 : construit pour la transcription (`586137c3d`, `1a46012ec`, usage déclaré sur la
card et tirage par usage) ; restent la condition acoustique mesurée, le lien avec les profils, le défaut
par catégorie et les autres tâches.)*

> *« La qualité du résultat des modèles est dépendante du contenu de l'audio d'entrée : un livre
> audio, une réunion, une conférence, un entretien, une interview, ne donneront pas le même résultat
> pour un même modèle. On ne peut pas généraliser la qualité de la transcription audio quel que soit
> le contenu de l'audio d'entrée. Il faut catégoriser l'audio d'entrée pour pouvoir comparer les
> modèles correctement. C'est un chantier à part. »*

C'est la règle de population du §4.1 (« l'indice n'est comparable qu'à l'intérieur d'elle »)
appliquée à l'ENTRÉE : deux modèles ne se comparent que sur des entrées de la même catégorie, et le
modèle à tirer pour une card dépend de la catégorie de SON entrée.

**Déjà mesuré — le classement s'inverse d'une catégorie à l'autre, sur les mêmes modèles :**
- **registre** — campagne du 2026-10-02 (plus bas) : sur les réunions SUMM-RE, Whisper est 1ᵉʳ
  (28,8 %) et Kyutai 4ᵉ (45,4 %) ; sur l'audio multilingue FLEURS-CS nivelé, Qwen3-ASR est 1ᵉʳ
  (21,1 %), Kyutai 2ᵉ (27,5 %), Whisper 4ᵉ (37,4 %) ;
- **condition acoustique** — banc des prétraitements (§9bis) : le meilleur prétraitement n'est pas
  le même en champ lointain (nivellement 36,5 %), sous bruit (rien, 33,2 %) et sur l'audio propre
  (rien, 28,9 %) ; et l'amélioration Resemble est neutre sur l'audio propre mais détruit le champ
  lointain (87 %) ;
- **un défaut n'est pas universel** — Albert couvre 92 à 99 % de la parole d'une réunion proche du
  micro (SUMM-RE) et 56 % d'un entretien lointain (#2522) : « omet la parole lointaine » est un
  défaut de CETTE catégorie ;
- **une mesure sans catégorie compare mal** — le 2026-10-28, la couverture de la parole mesurée
  sur 462 transcriptions passées (`manage.py measure_checks`) aurait proposé de griser Whisper,
  Canary, Parakeet, Kyutai et LinTO, et pas Albert (bloc « pourquoi Albert ne rend pas tout le
  texte ») ; elle compare des entretiens à des réunions et à des livres, en plus de ses biais de
  moteur (filtre de parole propre à Whisper et Albert, segments NeMo plus courts).

**Deux dimensions, pas une** : le **registre** (entretien, interview, réunion, conférence/cours,
livre audio, sous-titrage… — ce que nomment les profils de `TRANSCRIBER_CORRECTION §8.4`) et la
**condition acoustique** (proche ou lointain, niveau, bruit, plusieurs langues). Le registre se
DÉCLARE (l'utilisateur sait ce qu'il dépose) ; la condition se MESURE en grande partie (la sonde
d'activité `speech_activity`, la sonde du VAD « auto » qui détecte une parole lointaine
— `workers._vad_filter_for` —, le niveau en dBFS du nivellement).

**Ce qui existe et se reprend — rien à réinventer** :
- la **population** de l'indice interne : `internal_quality.reference_set`, et
  `model_selector._internal_values`, qui s'ABSTIENT dès que le lot se compare sur plus d'un groupe
  — c'est ce qui arrivera quand le corpus d'évaluation mêlera les catégories, faute de savoir
  laquelle vaut pour la card ;
- les **corpus déclarés** en manifestes `dataset` (`manifests/datasets/`, SUMM-RE, CFPP,
  FLEURS-CS) avec leurs AXES (plan d'expérience, `WAMA_APPRENTISSAGE` A1/A5) — la dégradation
  acoustique y est déjà un axe ; le registre n'y est déclaré nulle part ;
- les **profils de réglages** (`ROADMAP §22.5`, `TRANSCRIBER_CORRECTION §8.4`) : un profil nomme
  déjà un registre (« Entretien (verbatim) », « Réunion (compte rendu) », « Sous-titrage ») ;
- le **défaut mesuré** (`quality.defect` du manifeste `model`, 2026-10-28) et sa chaîne
  proposer → valider : un défaut devra porter la catégorie où il a été mesuré ;
- la garde « une mesure doit se DÉCLARER comparable d'un modèle à l'autre »
  (`Check.compares_models`) : une mesure comparable l'est à catégorie égale.

**Ce qui manque — le chantier** :
1. un **vocabulaire** de catégories par tâche (registre déclaré, condition mesurée), dans un
   registre commun — la transcription d'abord ;
2. la catégorie **d'une card** : déclarée (choisie avec le profil, ou à part) et complétée par les
   sondes ; son domicile sur l'élément ;
3. les **corpus d'évaluation catégorisés** (un axe ou un champ du manifeste `dataset`), pour que
   la population d'un indice soit (échelle, références, CATÉGORIE) ;
4. le **tirage par catégorie** : `_internal_values` prend le groupe de la catégorie de la card au
   lieu de s'abstenir ;
5. le **défaut par catégorie** : `quality.defect` porte ses catégories ; grisé seulement pour elles
   (Albert : parole lointaine) ;
6. l'**universel** : toute tâche a des catégories d'entrée (OCR imprimé / manuscrit ; détection
   caméra 360° / embarquée ; agrandissement photo / scan). Le mécanisme est commun — une propriété
   DÉCLARÉE de l'entrée, par famille de tâches —, le vocabulaire est propre à chaque tâche.

**Décisions ouvertes (Fabien)** : le vocabulaire des registres ; catégorie déclarée seule, ou
complétée par les sondes ; son lien avec les profils (§22.5 : un profil POSE la catégorie, ou la
catégorie est un réglage à part) ; où la catégorie vit sur la card.

---

## 5. La chaîne fonctionnelle complète — douze chaînons, et l'état de chacun

| # | chaînon | ce qu'il fait | existe ? | où / ce qui manque |
|---|---|---|---|---|
| ① | **jeux d'échantillons déclarés** par tâche | un jeu = des entrées + éventuellement des références, **déclaré** (kind `dataset`, provenance réel / synthétique A2), versionné, en français quand ce sont des données du labo | ~~⏳~~ 🔄 | ~~rien de déclaré ; le banc prend un fichier à la main (`--media`)~~ *(corrigé le 2026-10-31)* : références de banc DÉSIGNÉES sous la racine des jeux (`bench --benchmark <nom>` → `<DATASETS>/benchmarks/<nom>/reference.json`, `bench.benchmark_reference` `bench.py:470` ; WIDER FACE val, DIV2K val) ; corpus ASR déclarés en manifestes `dataset` (`manifests/datasets/{summ-re,cfpp,fleurs-cs,madison-simulateur}.json`) ; pas encore « un jeu par tâche ». ⚠ Un jeu se choisit sur ce que le catalogue sait faire (leçon MTEB) |
| ② | **exécution comparative** | le même jeu sur **tous** les modèles capables de la tâche | ✅ partiel | `bench.run_bench` (~~7 tâches : detect/segment/obb/pose/classify, captioning, depth, text-generation. Un échantillon à la fois ; pas de lot~~ — *corrigé le 2026-10-31 : 12 protocoles, `bench.py:831-849`, dont 4 de qualité sur jeu annoté ou par construction : `detect-recall`, `detect-boxes`, `detect-speed`, `upscale` ; `detect-boxes`/`upscale` parcourent un JEU entier, `--limit` échantillonne, `SAMPLING` `:857`*) ; pas de nocturne (`nightly_scenarios` n'appelle pas `bench`) *(relevé du 2026-12-26 : la nuit rattrape les mesures manquantes depuis le 21/12 (`02f70d9dc`, `common.measures.catch_up`).)* |
| ③ | **collecte des SORTIES** | persister ce que chaque modèle a produit (texte, boîtes, carte, fichier), pas seulement les mesures | ⏳ | le banc **jette** les sorties (boîtes) ou les garde en mémoire (texte) ; rien en base. Sans sorties conservées : ni confrontation différée, ni A/B humain, ni calibration |
| ④ | **confrontation** (M1-M2-M6-M9-M10) | désaccord chiffré entre sorties | 🔄 | M1 ✅ (texte horodaté) ; ~~M2, M6, M9, M10 ⏳~~ M6 ✅ transcription (`result_evaluation.batch_agreement`) ; M2 🔄 (`detections.support`) ; M9, M10 ⏳ *(corrigé le 2026-10-31)* — **calcul pur, constructible sans GPU** |
| ⑤ | **vérité terrain** — entrée et appariement | faire entrer les références (corrections, corpus externes, dégradations par construction) et les apparier aux entrées | 🔄 | corrections du transcriber ✅ (captées, `correction_magnitude`) ; **corpus externe ✅ (2026-09-23)** : la porte est le port `reference_result` de la CARD (appariement = la card elle-même : son audio + sa référence), posé sur un élément ou un lot — Q6 tranchée ; transcriptions externes lues (SRT, VTT, TXT, DOCX, Sonal) ; résultat d'un AUTRE outil comparable par le port `work_result` ; références par construction (upscale, denoise, OCR, TTS) ⏳ |
| ⑥ | **métriques** (M3, M4) | (sortie, référence) → nombre au sens déclaré | 🔄 | **WER/CER ✅** (`text_metrics`), mesure CONSERVÉE par élément (`ResultEvaluation` : modèle, échelle + protocole, sens, identité de la référence) par la brique `result_evaluation`, adoptée par le transcriber ; **rappel par CONTENANT ✅ (2026-10-10)** : `bench --task detect-recall --record` — une détection de la classe doit tomber dans un contenant connu (plaque ⊂ véhicule suivi), taux MANQUÉ rangé en `ResultEvaluation` (métrique `miss_<classe>`, protocole `containment_v1`, une ligne par modèle) ; mesure par le MÊME chemin que l'anonymizer (`detection_ensemble`) ; **rappel et précision sur VRAIES boîtes ✅ (2026-10-10)** : `bench --task detect-boxes --benchmark <nom> --record` — la référence DÉSIGNE l'annotation publiée et son format (`common/utils/dataset_formats`, lecteur WIDER FACE) en chemins relatifs sous la racine des jeux (`resolve_remote_root('DATASETS')`, déplaçable), appariement glouton à IoU 0,5, objets `invalid` du jeu ignorés, rappel par TAILLE d'objet ; ligne `ResultEvaluation` (protocole `boxes_iou50_v1`) ; 1er banc : WIDER FACE val (`faces_wider_val_v1`), 19 détecteurs mesurés le 2026-10-11 (meilleur rappel 82,4 %, `yolov9e-face-lindevs` ; `PROSPECTION_PIPELINE §Session du 2026-10-10`, blocs du 11/10) ; le choix automatique de l'anonymizer classe désormais les visages sur cette mesure ; **rapport GÉNÉRÉ** `/reports/anonymizer/` (`scripts/reports/build_anonymizer_report.py`) ; ⚠ comparer des détecteurs de PLAQUES en les DÉSIGNANT sur des cards n'était pas possible avant le 2026-11-07 (`REMOVAL_LEDGER R223`) : la tâche jugeait tout détecteur de plaques désigné incapable (`plate` ≠ `license_plate`, EgoBlur et RT-DETR illisibles par YOLO) et faisait tourner la couverture à sa place — le banc, qui passe par `detection_ensemble`, n'était pas touché, et aucune card n'en avait désigné un (mesuré le 2026-11-07) ; ⚠ l'IoU 0,5 pénalise un détecteur qui encadre la tête au lieu du visage — un critère de FLOUTAGE (couverture, union avec l'IoU) a été **écarté** le 2026-10-11 (Fabien : le gain vient de meilleurs modèles, pas d'un autre critère) ; **VITESSE ✅ (2026-10-11)** : le temps PROPRE d'un détecteur (copie locale, modèle chargé, chauffe écartée — `bench --task detect-speed`, et chaque passe `detect-boxes`/`detect-recall`) n'est PAS une métrique de qualité et n'entre pas en `ResultEvaluation` : il va dans la boucle d'ETA commune (`eta_estimator.record_run`, secondes par `image`, clé de catalogue, empreinte matérielle), comme les jetons du banc LLM. Le curseur rapide/qualité de TOUTES les apps la compare quand tout le lot est chronométré dans une seule unité (`comparable_speeds` → `model_selector.intent_choice`, sinon la VRAM comme avant) ; pour une classe mesurée de `couvrir_classes`, le premier modèle se choisit par la même règle entre rappel et vitesse, au-dessus d'un PLANCHER de rappel que l'app déclare (anonymizer `RECALL_FLOOR` = 90 % du meilleur : sans lui, « Rapide » retenait pour les visages un 2-en-1 qui en trouve 2,6 %). Mesuré le 11/10 : visages 43 à 174 ms par photo, plaques 38 à 431 ms par image de vidéo ; « Rapide » = `yolov9c-face-lindevs` (80 ms, 82,0 %) + EgoBlur plaques (79 ms). ⚠ La vitesse a d'abord été rangée dans `ResultEvaluation.detail` — un magasin parallèle à l'ETA, retiré le jour même (Fabien : *« on ne réinvente rien, on complète et on aligne »*). ⏳ l'ETA du mode auto reste apprise sous une clé unique (`anonymizer:img:auto`) quel que soit l'ensemble retenu ; **LPIPS ✅ (2026-10-14)** : `bench --task upscale --record` (agrandissement par construction, cf. la ligne `upscale` de la matrice §3) — métrique `lpips`, sens `lower`, protocole `bicubic_x<N>_v1`, détail `errors`/`reference_length` en images (le taux de corpus d'`internal_scores` est alors la moyenne) ; poids AlexNet aiguillés sous `MODEL_PATHS['vision']['lpips']` (pas le $HOME) ; mAP, PSNR ⏳ |
| ⑦ | **juge** (M5) | avis d'un modèle indépendant, **calibré** contre ⑤ | 🔄 | ~~`qc.py` et `vision_probe` présents, 0 consommateur ; calibration impossible tant que ⑤ est vide~~ *(corrigé le 2026-10-31)* `qc.py` : 0 consommateur (`assess_output_quality`, `common/utils/qc.py:27`, aucun appelant) ; aucun JUGE branché — `vision_probe` sert de client de vision commun, pas de juge ; calibration possible depuis que ⑤ porte des références (SUMM-RE, CFPP, Bonneuil, §9bis) |
| ⑧ | **agrégation → indice** | par (tâche, modèle) : valeur, échelle, sens, population, version, date → `benchmark_meta` source `internal` | 🔄 | ✅ **LECTURE livrée (2026-09-23)** : `model_manager/services/internal_quality.py` (étage 3, à côté de `model_quality` et `benchmark_sync`) agrège par modèle — taux de corpus, échelle `internal_<métrique>_<protocole>`, sens, rang parmi les modèles mesurés sur les MÊMES références, accumulation dite ; affichée dans la section « Qualité » du détail de modèle. **Rabattue à la lecture, pas écrite** : Q8 vérifiée au code, `sync_benchmarks` REMPLACE `benchmark_meta` entier (`benchmark_sync.synchronize`) — une clé `internal` y serait effacée ; et ne rien écrire garantit Q3 (hors du tri) par construction. Reste : la PROJECTION dans le tri, le jour où Q3 est tranchée. ✅ **Projection LUE (2026-10-14)** : Q3 tranchée, le tri lit `internal_scores` (étage ⑨) ; chaque échelle porte l'empreinte de son jeu de références (`reference_set`) pour que la sélection ne compare que des mesures d'une même population. Historique de cette ligne : la MATIÈRE existe (`ResultEvaluation`, 2026-09-23 : chaque ligne porte déjà modèle, métrique + protocole, sens, référence = population) ; l'agrégation par modèle d'UN lot existe (`batch_evaluation`, taux de corpus) ; reste l'agrégat INTER-lots vers `benchmark_meta` (Q8) — demande explicite de Fabien : « réutiliser cette évaluation comme note de chaque modèle » ; règle de lot déjà écrite dans `_quality_scalars` |
| ⑨ | **consommation** par la sélection et l'UI | 3ᵉ étage de l'échelle ; cards du model_manager ; heatmap (boucle B) | 🔄 | ✅ **l'étage est BRANCHÉ (2026-10-14, Q3 tranchée par Fabien : générique)** — `model_selector._internal_values`, EN TÊTE de `_quality_scalars` : au moins deux modèles du lot mesurés sur la même échelle ET le même jeu de références, une seule telle échelle (sinon l'étage s'abstient), le sens de l'échelle respecté. Effet mesuré ce jour sur les mesures en base : agrandisseurs ×4 (LPIPS, 1ᵉʳ adoptant — le curseur de l'enhancer était inerte), diarisation (DER, 2 modèles) ; transcription ABSTENUE (WER et CER sur les mêmes références : la métrique principale d'une tâche n'est pas déclarée), détecteurs abstenus dès qu'un lot couvre visages ET plaques. Historique : l'étage était **nommé** dans `_quality_scalars`, vide ; heatmap : divergence prévue en 1ʳᵉ priorité, **rien de branché** (§8.3). **1ʳᵉ projection dans un tri (2026-10-10, à confirmer par Fabien — Q3)** : `model_coverage.couvrir_classes` départage les détecteurs d'une classe par leur taux manqué mesuré, AVANT le proxy de spécialisation, et seulement quand le lot ENTIER de la classe est mesuré sur la même référence (règle de lot) ; rien n'est écrit au catalogue, la note reste calculée (`internal_scores`) |
| ⑩ | **diagnostic → levier** | attribuer un écart à un levier (modèle fixé, un facteur à la fois) | ⏳ | aucun outillage ; la table §4.2 est la carte |
| ⑪ | **variante + A/B objectif + adoption gouvernée** | proposer, mesurer sur le même jeu, valider (humain), journaliser | ⏳ | rien ; le contrat `PENDING_HUMAN_VALIDATION` de wama-dev-ai est le modèle |
| ⑫ | **surveillance et déclenchement** | M7 par modèle, régression N vs N+1 ; candidat au finetuning (A3/A4) | 🔄 | M7 ✅ captation ; agrégation `by_model` (ex-`par_modele`) ✅ ; rien ne lit ces agrégats ; A2/A3/A4 🔄 *(relevé du 2026-12-26 : les échecs par modèle sont lus par la fiche de qualité depuis le 25/12 (`4989579f0`) ; restent les autres signaux et A2/A3/A4.)* |

**Ce que la chaîne impose, et qu'aucun chaînon ne peut ignorer** :
- **③ avant ④** : sans sorties conservées, chaque confrontation exige de rejouer les modèles, donc
  du GPU — c'est précisément ce qui est interdit ici ;
- **⑤ avant ⑦** : un juge non calibré est une opinion (§0) ;
- **⑧ avant ⑨** : un indice sans échelle nommée ni population ni version est un nombre qu'on
  triera à l'envers un jour (leçon WER du 02/09 : *un nombre ne se trie pas sans son sens*) ;
- **⑪ toujours gouverné** : une variante de consigne ne s'installe pas seule.

---

## 6. Ce qui existe déjà — inventaire mesuré (2026-09-16), à réutiliser, jamais à recréer

| brique | fichier | rôle dans la chaîne |
|---|---|---|
| banc par tâche | `wama/model_manager/services/bench.py`, commande `bench` | ② ; protocoles detect/segment/obb/pose/classify (comptes, confiance, saturation), captioning (texte), depth (couverture, médiane, focale), text-generation (débit, prefill, chargement → ETA) |
| divergence | `wama/common/services/divergence.py`, `manage.py divergence_asr` | ④ M1 (texte horodaté) ; confronte aussi ASR ↔ correction humaine |
| gestes d'usage | `wama/common/services/run_outcome.py`, `wama/common/middleware.py`, `wama/common/utils/task_skeleton.py` | ⑫ M7 ; `correction_magnitude` (⑥ minimal) ; `by_model` (ex-`par_modele`) |
| juge LLM | `wama/common/utils/qc.py` | ⑦ M5 (0 consommateur) |
| sonde vision | `wama/model_manager/services/vision_probe.py` | ⑦ M5 visuel ; banc de légendage ; triage du smoke (gardé par `WAMA_GPU_SAFE_MODE`) |
| bancs tiers | `wama/model_manager/services/benchmark_sync.py`, `sync_benchmarks` | l'étage 2 ; **le modèle du schéma d'indice** (échelle, sens, rang, population, alias déclarés) |
| a priori | `wama/model_manager/services/model_quality.py` | l'étage 1 |
| échelle des signaux, curseur | `wama/model_manager/services/model_selector.py` (`_quality_scalars`, `_best_by_vram`) | ⑨ |
| couverture de classes | `wama/common/services/model_coverage.py` | levier « quelle combinaison couvre les classes » (anonymizer, cam_analyzer) |
| durées apprises | `wama/model_manager/services/eta_estimator.py`, `ModelRuntimeStat` | le COÛT, par matériel (jamais une qualité) |
| skills et contrats | `wama/common/prompt_skills/` (+ `README.md`), `common/utils/app_metadata.py` (`PROMPT_TARGETS`), `AIModel.prompt_contract`, `common/services/skills_catalog.py` | les leviers de §4.2 |
| nocturne | `wama/common/nightly_scenarios.py`, `run_nightly_tests` | le cadre d'exécution de ② — sans scénario de banc aujourd'hui |
| apprentissage | `WAMA_APPRENTISSAGE.md §2-§4`, `common/manifests/builtin/dataset.py` (axes), kind `model` | §4.3 ; A2/A3/A4 à déclarer |

---

## 7. Contraintes de terrain — ce qui borne la démarche aujourd'hui

- **Aucune tâche GPU sur l'hôte de développement**, ni par Claude ni par Fabien (15/09 : *« sinon
  on crash systématiquement »*, série de crashs documentée dans `INFRA_WSL_VS_WINDOWS.md`). Donc :
  ② et ⑦ ne se **jouent** pas ici ; ③, ④, ⑥, ⑧ se **construisent** ici (calcul pur, schéma,
  tests contre des sorties synthétiques ou un faux service — comme le débit du 15/09). Les chiffres
  réels viendront d'une machine où le GPU ne tue pas l'hôte (R760xa).
  *(Règle du 15/09 — levée DE FAIT depuis la stabilisation de l'hôte, 2026-09-28/30, cf. Q7 : les
  bancs WIDER (11/10), LPIPS (14/10) et les campagnes ASR (§9bis) ont été joués sur la RTX 4090 de
  l'hôte. Daté le 2026-10-31 ; aucune décision écrite ne lève la règle, à confirmer par Fabien.)*
- ~~**Le corpus de vérité humaine est quasi vide** (§2 M3) et le corpus externe n'a pas de porte.~~
  *(Corrigé le 2026-10-31 : le corpus de vérité humaine du labo reste MINCE — 2 audios de Fabien —,
  mais la porte existe, port `reference_result`, Q6 tranchée le 2026-09-23,
  `result_evaluation.attach_reference` `result_evaluation.py:712` ; et des corpus open data la
  complètent, SUMM-RE / CFPP / FLEURS-CS / Bonneuil, §9bis.)*
  Rien de ce qui dépend d'une calibration (⑦, M6 pondéré) n'est mûr.
- **Les bancs tiers ne couvriront jamais la détection** ni les tâches audio/vidéo de l'enhancer : la
  mesure interne y est la seule source.
- **Le vocabulaire de `RunOutcome` est fermé aux gestes existants** : toute méthode qui demanderait
  un geste nouveau (M8) est une décision, pas une extension.
- **Langue** : jeux d'échantillons en français (données), prompts et rubriques en anglais (outils),
  sortie vers la langue de l'utilisateur quand le mécanisme existera (`ROADMAP.md §10.B`, sortie non
  branchée).

---

## 8. Décisions ouvertes — à trancher avant d'écrire une ligne

| # | décision | ce qui en dépend | proposition |
|---|---|---|---|
| **Q1** | ⏳ `decision:qualite-jeux-echantillons` **où vivent les jeux d'échantillons** : manifestes `dataset` (provenance A2) pointant vers la médiathèque ? un dossier de référence sous `AI-models` ? | ① | manifeste `dataset` + fichiers en médiathèque (déjà la voie d'entrée des médias, copie et dédup) ; un jeu par tâche, petit, français, versionné. 🔄 **Appliqué de fait (constaté le 2026-10-31)** : manifestes `dataset` + médiathèque SYSTÈME (`media_library/system_files.py`, `ingest_system_file`) pour les corpus ASR (2026-09-29) ; racine déplaçable des jeux pour les bancs (`mirror_sync.resolve_remote_root('DATASETS', 'WAMA_DATASETS_ROOT')`, lue par `bench.benchmark_reference`, 2026-10-10) — décision générale à confirmer par Fabien |
| **Q2** | **persistance des sorties du banc** : une table (`BenchRun` : tâche, jeu, modèle, version, sortie sérialisée ou chemin, mesures) ou des fichiers seuls | ③ ④ ⑧ | une table — c'est ce que confrontent ④ et ce que lit ⑧ ; les fichiers lourds (images, audio) en médiathèque, la ligne pointe. ✅ **Tranché pour les MESURES (Fabien, 2026-09-23)** : table COMMUNE `ResultEvaluation` (une ligne par élément et métrique, le résultat COURANT — la sortie, elle, reste dans l'élément de l'app). La persistance des sorties d'un banc HORS des apps (③) reste ouverte |
| **Q3** | **l'indice interne entre-t-il dans le TRI**, ou reste-t-il en lecture (phase 1) | ⑨ | lecture d'abord, tri quand une tâche a ≥ N passes sur le même jeu (N à fixer) — même règle que le rang centile. 🔄 **Appliquée à UN cas le 2026-10-10, à confirmer** : le choix des détecteurs d'une classe par l'anonymizer (lot entier mesuré sur la même référence, une passe) — sans elle, le curseur « Équilibré » retenait un YOLO plaques au rappel mesuré de 13 % devant EgoBlur (59,5 %). Revenir en arrière = retirer le terme ~~`_mesure`~~ `measured` (`measured_miss_rates`, `model_coverage.py:193`, `:315-320` — relocalisé le 2026-10-31 ; remplacé le 2026-12-23 par `measured_recalls`, l'étage interne de la cascade, `REMOVAL_LEDGER R319`) de `couvrir_classes`. ✅ **TRANCHÉ par Fabien le 2026-10-14 : « étage 3 générique »** — la mesure interne entre dans le tri de TOUTES les sélections (`model_selector._internal_values`, en tête de l'échelle), avec la règle de population (même échelle, même jeu de références, ≥ 2 modèles) et une seule échelle comparable par lot. Le cas de l'anonymizer (`couvrir_classes`) reste le sien. Le « N passes » n'a pas été fixé : une passe complète sur un jeu figé suffit (le jeu EST la population). Déclencheur : le curseur de l'enhancer, inerte faute de toute note de qualité au catalogue |
| **Q4** | ⏳ `decision:qualite-vote-humain` **M8 (vote A/B humain)** : geste ajouté, contraire au principe de `§16.7` — l'admettre pour les tâches subjectives seulement ? | M8, génératifs | admettre, **opt-in**, cantonné aux tâches sans vérité (image, musique, voix), jamais dans le flux normal. ⏳ *Forme proposée le 2026-11-12* : des étoiles (1 à 5, continues) lues comme des duels d'une même personne sur une même demande, échelle à part, écart significatif exigé (M8) — reportée par Fabien après le travail en cours |
| **Q5** | **gouvernance de l'auto-amélioration** : humain toujours pour les consignes ; auto-ajustement borné pour les paramètres numériques ? | ⑪ | oui à la séparation. ✅ **Tranché pour les paramètres numériques (Fabien, 2026-12-31)** : *« il faudrait idéalement trouver un mécanisme universel et uniforme pour le déterminer automatiquement, sans avoir à le faire à la main »* — un réglage chiffré d'un moteur s'ajuste seul, dans des bornes déclarées, sur un banc fixe et seulement si le gain est sûr (`engine_tuning`, premier réglage : la longueur des passages, §9bis). Une consigne (skill, rôle, contrat) reste validée par un humain, comme proposé |
| **Q6** | **porte d'entrée des corpus externes** (audio + transcription tierce + correction manuelle de Fabien) : médiathèque ? commande d'import ? formats acceptés (SRT, VTT, TXT, DOCX ?) | ⑤, calibration de tout juge | ✅ **Tranché (Fabien, 2026-09-23)** : les jeux vivent comme n'importe quel média d'app ; la porte est la CARD — ses ports du RÉSULTAT `reference_result` (comparer la sortie) et `work_result` (reprendre un résultat fait ailleurs), `INPUT_MODEL_MATCHING §6.7` ; l'appariement audio ↔ texte EST la card (plus de convention de nom) ; formats SRT, VTT, TXT, MD, DOCX, PDF, exports Sonal compris (`TRANSCRIBER_CORRECTION §10`) |
| **Q7** | **où tourne la nocturne comparative** | ② | R760xa ; l'hôte de dev ne joue plus aucun banc GPU. ⚠ **Précision de Fabien (2026-09-30)** : *« aujourd'hui la machine est stable »* — l'instabilité de l'hôte est résolue (`INFRA_WSL_VS_WINDOWS`), la condition « machine stable » de P4 ne bloque plus sur l'hôte actuel |
| **Q8** | **domicile de l'indice interne** : `benchmark_meta` source `internal` (vérifier ce que `synchronize` fait d'une source inconnue) ou champ dédié | ⑧ | `benchmark_meta`, après vérification ; un champ de plus serait une 3ᵉ échelle de plus à ne pas mélanger. ✅ **Vérifié (2026-09-23)** : `synchronize` REMPLACE `benchmark_meta` des modèles appariés — `benchmark_meta` n'est PAS un domicile sûr sans le modifier. En phase lecture, aucun domicile : la note est calculée à la lecture (`internal_quality`). La question renaît avec Q3. ✅ **Close avec Q3 (2026-10-14)** : le tri LIT la note calculée, rien n'est écrit — aucun domicile n'est nécessaire |
| **Q9** | ⏳ `decision:qualite-accord-entre-familles` **la consistance de lignée** dans M6 : pondérer l'accord par la diversité des familles (deux YOLO ≠ un YOLO + un DETR) — déclarer la famille où ? | M6 | `AIModel.extra_info['family']` existe pour les snapshots HF ; à généraliser, ou ignorer en phase 1 |
| **Q10** | **trous de notation et trous de sélection** (Fabien, 2026-11-10) : comment le curseur répond honnêtement, sans omettre de modèle, quand une partie du lot n'a aucune note — et comment compléter les notes, sachant que des modèles neufs en arriveront toujours sans | le curseur de toutes les apps, `best_installed` | 🔄 **avis du 2026-11-12 et décisions de Fabien** au §0 (« AVIS DU 2026-11-12 ») : bornes de l'inconnu et trois verdicts (hypothèse acceptée) ; indéterminé → prudence, notes calculées dans les descriptions ; mesure d'entrée = P4 ; échelle principale par tâche + dominance ; étoiles → M8, répétabilité / reproductibilité → M9. Avis du concile (« correcte avec corrections ») lu au §0, à la suite : bornes par la POPULATION de l'échelle, verdict « gagnant même au pire » sur coût MESURÉ seulement, intervalle de confiance sur toute note interne, date de revalidation du corpus, mesure d'entrée en priorité la plus basse. ✅ Fabien : dominance par défaut pour les autres échelles de qualité d'une tâche (N, pas deux), seuil seulement justifié ; intervalle par bootstrap (apparié pour comparer) |

---

## 9. Ordre de construction recommandé — paliers, du gratuit vers le coûteux

Chaque palier est **attestable sans GPU** jusqu'au P4 ; chacun livre une brique commune et sa garde.

| palier | contenu | méthodes | sans GPU ? | état (ajouté le 2026-10-31, d'après les §2, §5, §8 de ce document) |
|---|---|---|---|---|
| **P0** | trancher Q1, Q2, Q6, Q8 ; déclarer un premier jeu par tâche (transcription, détection, upscale, OCR) | — | oui | 🔄 Q6 ✅ (2026-09-23), Q8 ✅ close (2026-10-14), Q2 ✅ pour les mesures ; Q1 appliquée de fait ; jeux déclarés pour la transcription, la détection de visages et l'upscale — OCR 🔄 *(relevé du 2026-12-26 : jeu et banc de lecture en place depuis le 05/12 (`75bdbcdbe`, fr-bench-pdf2md) ; reste l'accord entre moteurs sans référence.)* |
| **P1** | ③ persistance des sorties du banc ; ④ **M2** (appariement IoU, F1 symétrique, support), **M6** (isolement), M1 non horodaté, **M9** ; tests sur sorties synthétiques | M1 M2 M6 M9 | oui | 🔄 M6 ✅ (transcription), M2 support 🔄 ; ③, F1 symétrique, M1 non horodaté, M9 ⏳ |
| **P2** | ⑤ vérités **par construction** : upscale (sous-échantillonnage → PSNR/SSIM), denoise (bruitage → SNR), OCR (rendu → image) ; ⑥ métriques ; ⑧ schéma d'indice interne + affichage sur les cards (lecture seule) | M3 | oui (les métriques ; les modèles se jouent ailleurs) | 🔄 upscale par construction ✅ (LPIPS, 2026-10-14, au lieu de PSNR/SSIM) ; ⑧ en lecture ✅ (2026-09-23) ; denoise, OCR 🔄 *(relevé du 2026-12-26 : débruitage d'image livré le 04/12 (`77fb6f8fa`) ; restent OCR par rendu et TTS.)* |
| **P3** | ⑤ **porte d'entrée du corpus externe** (Q6) ; WER transcriber ; **calibration** de M1 et du juge de cohérence contre la correction humaine (`§8.5` : précision / rappel de chaque signal) ; branchement de la divergence dans la heatmap (boucle B) | M3 M5 | oui pour l'import et la WER ; la calibration du juge rejoue le LLM | 🔄 porte ✅ et WER ✅ (2026-09-23) ; calibration et heatmap ⏳ |
| **P4** | ② **nocturne comparative** sur machine stable : scénario `bench` par tâche, tous les modèles capables, jeu déclaré → ③ → ④ → ⑧ ; M10 pour TTS et génératifs | toutes | **non** | 🔄 un modèle installé entre aussitôt dans les ensembles déjà mesurés de sa tâche, la nuit rattrape ce qui manque encore (§10.13 M3, 2026-12-19), dans le temps qu'elle laisse (2026-12-21) ; cases PÉRIMÉES (nouvelle version, corpus qui grandit) ⏳ |
| **P5** | ⑩ ⑪ boucle d'amélioration : A/B objectif d'un levier (skill, contrat, paramètre) sur le même jeu ; adoption gouvernée (Q5) ; journal | selon tâche | partiellement | ⏳ |
| **P6** | ⑨ l'indice entre dans le tri (Q3) ; ⑫ agrégats M7 lus par le model_manager ; A2/A3/A4 déclarés, déclencheur de finetuning ASR / détection (§4.3) | — | oui | 🔄 ⑨ ✅ (2026-10-14, `model_selector._internal_values`) ; ⑫ lecture des agrégats et A2/A3/A4 ⏳ |

**P4 précisé (Fabien, 2026-09-30) — réévaluer ce qui a CHANGÉ, jamais rejouer le même test.** On
ne refait pas deux fois une évaluation identique : on change le corpus, on intègre des modèles.
Une évaluation déclarée est un TABLEAU **corpus × modèles × réglages** (c'est déjà ce que posent les
lots d'`asr_eval_corpus`), chaque case porte son résultat, et une case devient **PÉRIMÉE** quand son
modèle (nouveau, nouvelle version) ou son corpus change — l'état `STALE` du modèle pipeline
(`WAMA_APP_GENERATION_ROUTE §10.6`). La rythmique existe déjà — la campagne nocturne (`beat`) — et
elle ne recalcule que les cases périmées : un modèle intégré ajoute sa colonne, un corpus sa ligne,
le reste ne se rejoue pas. *On ne s'occupe que de tenir les modèles et les corpus à jour.* C'est ce
qui tranche la question de la « répétition » (`ROUTE §13.9`) : pas d'interface de récurrence pour ça.
~~⏳ Le lancement reste soumis à la décision du 28/09 (*à la demande seulement*, §9bis), à lever.~~
✅ *Levée (constat corrigé le 2026-12-21)* : les décisions de Fabien du 2026-12-19 (§10.13) posent
trois déclencheurs — installation, nuit, bouton et outil de l'assistant ; celle du 2026-12-21
précise que seuls les modèles qui ENTRENT dans WAMA sont évalués systématiquement — à
l'installation, aussitôt —, et que la nuit ne rattrape que ce qui manque, dans le temps qu'elle
laisse (§10.13, « Évaluer dans la durée »). ⏳ restent les cases PÉRIMÉES.

**Le premier geste rentable, si un seul** : **Q6, la porte d'entrée du corpus de Fabien** *(✅ fait le
2026-09-23 — noté le 2026-10-31)*. C'est le
seul jeu de vérité humaine disponible, il débloque M3 (WER), la calibration de M1 et de M5, et le
finetuning ASR — quatre chaînons pour un import.

### 9bis — LES CORPUS OPEN DATA S'AJOUTENT À CELUI DE FABIEN (décision, 2026-09-27)

🔴 **Décision de Fabien** : *« pour le corpus, c'est plus simple de partir d'open data que d'en
constituer un […] Je n'ai que 2 audios + transcription corrigée manuellement, sans certitude que
la transcription soit exacte. Il vaut mieux partir de données certifiées depuis des datasets. Ça
pourrait rentrer dans les tests nocturnes et ne pas encombrer les tâches utilisateur. »*

⚠⚠ **Ça COMPLÈTE la source de vérité, ça ne la remplace pas** — et c'est le mécanisme du §4.1 qui
le dit : un indice porte une **échelle nommée** ET une **population**, « l'indice n'est comparable
qu'à l'intérieur d'elle ». Le corpus de Fabien et un jeu open data sont **deux populations**, donc
deux échelles qui **s'ajoutent**. Rien ne se substitue à rien — comme les bancs tiers et la mesure
interne coexistent au lieu de se remplacer.
**Deux surfaces, un seul mécanisme de mesure** : les audios de Fabien par le port
`reference_result` de la CARD (Q6, déjà tranchée) ; les jeux open data par les **tests nocturnes**,
pour ne pas encombrer les tâches utilisateur. *(Révisé le 2026-09-28 par Fabien : **à la demande
seulement** pour l'instant, par les LOTS du transcriber — voir « SUMM-RE évalué à la demande »
plus bas. Le nocturne reste une piste.)*
*J'avais écrit « ça change la source de vérité annoncée » — faux, et corrigé par Fabien.*

#### Ce qu'il faut d'un corpus pour COMPARER des moteurs : du LONG

Constat de Fabien : *« il faut des audios suffisamment longs. Pas 5 secondes. Plus le texte est
long, plus un modèle risque de faire des erreurs et c'est là qu'on peut réellement établir une
comparaison. »* Le seuil qui compte est **30 s** — la fenêtre de Whisper : au-delà, on teste le
fenêtrage, la dérive, les boucles de répétition et l'hallucination sur silence, c'est-à-dire ce
qui SÉPARE les moteurs. En deçà, tous se valent à peu près.

**Mozilla Data Collective ne répond PAS à ce besoin** (mesuré, 24 requêtes : réunion, entretien,
conférence, parlement, livre audio, téléphone…). Ce qui y est long est dans une autre langue
(portugais brésilien 140 h d'entretiens spontanés, manipuri/gujarati 25 h conversationnels,
arménien 20 h), d'un registre particulier (*English Stuttered Speech*), ou sous licence
commerciale avec des SOUS-TITRES — qui ne sont pas des transcriptions verbatim. Common Voice reste
à ~5 s l'énoncé.

**La route HuggingFace n'est pas à construire** : `common/tts/voice_refs.py` (`_try_voxpopuli`)
streame déjà `facebook/voxpopuli` par `datasets`, **sans authentification**, à travers le proxy.

**Candidats VÉRIFIÉS par l'API** (existence, accès, volumes — jamais cités de mémoire) :

| jeu | langue | ce que c'est | accès |
|---|---|---|---|
| **`distil-whisper/earnings22`** config `full` | EN | **125 appels d'actionnaires ENTIERS** (colonne `file_length`), 1,92 Go — le jeu long-form de référence | non *gated* ; ⚠ **licence non déclarée** en `cardData`, à vérifier avant usage |
| `distil-whisper/meanwhile` | EN | 64 monologues, 0,06 Go | non *gated* |
| `edinburghcstr/ami` | EN | **réunions réelles multi-locuteurs** — le registre du transcriber ; 22,1 Go, mais **découpé en énoncés** (12 643 au test) : `meeting_id` + `begin_time`/`end_time` permettent de RECONSTITUER la session | **CC-BY-4.0** |
| `BrunoHays/ESLO` | **FR** | corpus d'Orléans, entretiens sociolinguistiques spontanés — proche de l'usage SHS | ⚠ **CC-BY-NC-4.0** (à confronter à `LICENSING.md`) ; viewer en échec, script de chargement custom |
| `datasets-CNRS/ESLO-MD` | FR | idem | ⚠ CC-BY-NC-SA-4.0, viewer désactivé |

*Écartés* : `speechcolab/gigaspeech` et `kensho/spgispeech` sont *gated* ; `LIUM/tedlium` rend
**401**.

**VoxPopuli `fr` — MESURÉ, et il ne suffit pas** (12 lignes streamées du split `test`) : le texte
est bien là (`raw_text` ET `normalized_text`, plus `is_gold_transcript`, `gender`, `speaker_id`,
`accent`), mais **médiane 7,4 s, max 20,1 s, 0/12 au-dessus de 30 s**. C'est un corpus ASR
SEGMENTÉ. Il reste précieux (CC0, route câblée, texte de référence) pour le registre court ; il ne
répond pas à la question du long format. Une piste non tranchée : **recoudre** des segments
consécutifs d'une même session pour fabriquer du long — mais un long RECOUSU n'est pas un long
RÉEL, et il faudrait le déclarer comme tel (garde-fou A2 : « jeux synthétiques DÉCLARÉS »).

#### ⭐ Le français long format est RÉGLÉ — et c'est la recherche web qui l'a trouvé

Le paragraphe ci-dessus concluait « le point dur est le FRANÇAIS : les deux ESLO sont **NC** ».
**Périmé le jour même** : la clé Exa posée au profil, la toute PREMIÈRE requête réelle passée par
`engine_for(user)` a sorti trois candidats que ni mes requêtes Mozilla ni mes identifiants de
mémoire n'avaient atteints. Vérifiés ensuite par l'API HF, un par un :

| jeu | ce que c'est | licence | volumes |
|---|---|---|---|
| **`linagora/SUMM-RE`** | **conversations de RÉUNION en français** (corpus Linagora, article HAL/Inria) — le registre exact du transcriber | ✅ **CC-BY-SA-4.0**, non *gated* | 15,5 Go · **45 PISTES au split `test`** (+ 45 train, 50 dev) — ⚠ *corrigé le 2026-09-29 : une ligne est une piste de LOCUTEUR (micro-cravate, 48 kHz, ~21 min), pas une réunion ; 3-4 pistes par réunion, soit une douzaine de réunions au test* · colonnes `meeting_id`, `speaker_id`, `audio`, `segments`, `transcript` |
| `ggfox00000/stt-summre-fr-test` | miroir du split test de SUMM-RE, prêt pour l'ASR | CC-BY-SA-4.0 | 13,8 Go · 124 items |
| `ggfox00000/stt-cefc-fr-test` | miroir long format de **CEFC-Orfeo** (français parlé) | ⚠ `other` — à lire avant usage | 19,8 Go · 901 items · porte `duration_sec`, `n_segments`, `n_speakers` |

⇒ **SUMM-RE remplace ESLO** pour le français : même registre (parole spontanée, plusieurs
locuteurs, sessions entières), et une licence **CC-BY-SA** au lieu de **NC** — donc plus rien à
arbitrer contre `LICENSING.md`. Les ESLO restent une piste, plus une nécessité.

⭐ **Ce que cet épisode démontre, et qui vaut plus que le corpus** : l'outil de recherche web a
payé son intégration **à sa première requête réelle**, en atteignant ce qu'une session entière de
requêtes par mots-clés sur un seul catalogue n'avait pas trouvé. *Un catalogue interrogé de
l'intérieur ne rend que ce qu'il contient ; c'est la recherche qui dit ce qui existe ailleurs.*
⚠ Et la discipline tient quand même : un moteur rend des **pages**, pas des faits — les trois
lignes ci-dessus sont vérifiées à l'API (licence, accès, splits, colonnes), pas recopiées du
résultat de recherche.

🔚 **Reste ouvert** : l'anglais est réglé par `earnings22` (1,92 Go) ⚠ **licence non déclarée en
`cardData`**, à lire avant usage ; et la licence `other` du miroir CEFC-Orfeo.

#### ✅ SUMM-RE ÉVALUÉ À LA DEMANDE, PAR LES LOTS DU TRANSCRIBER (construit le 2026-09-29)

**Quatre décisions de Fabien (2026-09-28)** : *l'unité est la RÉUNION MIXÉE* (le cas d'usage réel
est un enregistrement de salle, pas une piste de micro-cravate) ; *à la demande SEULEMENT* — la
cadence nocturne écrite plus haut n'est pas retenue pour l'instant ; *normaliser les marques du
corpus ET les nombres* ; *stocker en médiathèque SYSTÈME*. Et une consigne : *« tout existe dans
le Transcriber pour évaluer les modèles. Il faut réutiliser l'existant. Ça fonctionne par
batch. »*

**Rien d'inventé en aval** — la commande `manage.py asr_eval_corpus summ-re` ne fait que préparer
des ENTRÉES et poser des cards ; le reste est la chaîne existante :

| étape | brique RÉUTILISÉE |
|---|---|
| plan : quelles pistes dans quels parquets, **sans télécharger l'audio** | lecture par plages HTTP (`HfFileSystem`) des seules colonnes `meeting_id`/`speaker_id` |
| mixage : pistes → 16 kHz, sommées, normalisées en crête ; référence = segments de toutes les pistes triés par début, SRT `[Locuteur NNN]` | le lecteur de référence du transcriber (`transcript_documents.parse_cues`) retire l'étiquette du texte mesuré |
| stockage : audio = nature **`speech`** (neuve : langue, locuteurs, corpus, partition, enregistrement), référence = nature `document` (`srt`/`vtt` admis) | `media_library/system_files.ingest_system_file` — **extrait** de `voice_refs.ingest_voice_file` (remplacement, retrait de l'ancien fichier, nom propre), la voix y délègue |
| comparaison : **un LOT par réunion**, une card par moteur, toutes DÉSIGNANT le même audio système (pas de copie) | `tool_api.add_to_transcriber` (→ `designate`), `batch_common.attach_to_batch`, `tool_api.start_transcriber` |
| mesure : référence posée sur le lot, mesurée à la fin de chaque card | `result_evaluation.attach_reference` → `evaluate` → `ResultEvaluation` → `internal_quality` (section « Qualité » du model_manager) |
| description du corpus | manifeste `dataset` écrit à la main, `manifests/datasets/summ-re.json` (source, révision épinglée, licence, langue, axes, signaux dérivés) |

**Protocole de mesure `text_v2`** (`common/services/text_metrics.py`) : le `_` du corpus lie des
mots (`du_coup`, `vingt_quatre`) sans en être un ; les nombres sont écrits en chiffres des DEUX
côtés dans la langue ENTENDUE (`text2num`, MIT) ; les hésitations restent COMPTÉES (verbatim).
Les lignes `text_v1` restent sur leur échelle — `§4.1` : un indice n'est comparable qu'à
l'intérieur de son protocole.

⚠ **Biais connu, commun à tous les moteurs d'un lot** : sur la parole SUPERPOSÉE, la référence
ordonne les mots par début de segment ; un moteur qui les rend autrement y perd des mots. Il
déplace le NIVEAU, pas le classement.
⚠ **Diarisation coupée** sur ces cards : elle ne change pas le texte mesuré, seulement le temps.
⚠ **Le Hub limite les appels** (429 vécu au 2ᵉ fichier, jeton compris) : la commande attend et
reprend ; la préparation est idempotente (une réunion déjà en médiathèque n'est pas retéléchargée,
une CONFIGURATION — moteur × prétraitement × filtre de parole — déjà posée sur un audio ne
l'est pas deux fois ; `--preprocess` / `--vad` en AJOUTENT au lot de la réunion). Les parquets sont
téléchargés un par un dans un dossier temporaire et supprimés après usage.

**Mesures complètes du 2026-09-29 (lots #498-500, 30 cards, `text_v2`)** — erreur par mot sur les
DEUX réunions valides (`007a_ECRH` 20 min, `012c_EBPZ` 19 min) :

| configuration | 007a | 012c | moyenne |
|---|---|---|---|
| Whisper | 28,5 % | 27,4 % | **28,0 %** |
| Whisper + débruitage IA, filtre de parole coupé | 28,1 % | 28,5 % | 28,3 % |
| Qwen3-ASR 1.7B | 30,2 % | 27,1 % | 28,7 % |
| Whisper + débruitage IA | 27,9 % | 29,7 % | 28,8 % |
| Qwen3-ASR 1.7B + débruitage IA | 31,6 % | 28,3 % | 30,0 % |
| Canary 1B v2 + débruitage IA | 38,4 % | 32,3 % | 35,4 % |
| Canary 1B v2 | 34,8 % | 42,5 % | 38,7 % |
| Whisper, filtre de parole coupé | 34,0 % | **95,5 %** | — (effondrement) |
| Parakeet TDT 0.6B v3 (± débruitage) | 98 % | 62-79 % | inutilisable |

- **Whisper et Qwen3-ASR se valent** (28-29 %) ; Canary est derrière ; le **débruitage IA ne change
  rien** pour Whisper et Qwen (±1 point), aide Canary sur une réunion et le dessert sur l'autre.
- ⚠ **Couper le filtre de parole de Whisper est dangereux** : sur `012c`, 95,5 % — Whisper s'est
  effondré (2 min de traitement au lieu de 14, texte inventé ou en boucle). Le mode « auto » du
  filtre ne le coupe que sur une parole lointaine détectée : c'est le bon réglage par défaut.
- **Complété le 2026-09-29 soir — 3 réunions valides (013c ajoutée) et NIVELLEMENT** (erreur par
  mot, moyenne 007a / 012c / 013c) : Whisper **28,8 %** · Whisper nivelé 29,6 % · Qwen3-ASR nivelé
  29,6 % · Qwen3-ASR 30,8 % · Canary nivelé 33,0 % · Canary 37,0 % · Parakeet 83-91 %. Le
  **nivellement** : neutre pour Whisper (+0,8), léger gain pour Qwen (−1,2), net gain pour Canary
  (−4,0). Sur FLEURS-CS (locuteurs différents, sauts de niveau entre phrases), il fait baisser
  l'erreur par CARACTÈRE de 3-4 points pour les trois moteurs et remonte la part de parole
  transcrite de Whisper (65 → 71 %) ; l'erreur par mot baisse pour Qwen (42,1 → 39,5 %) et
  Canary, pas pour Whisper. ⇒ Il reste une OPTION (coupée par défaut) : utile aux moteurs autres
  que Whisper et aux enregistrements à grands écarts de niveau. Détail FLEURS-CS (réglage des
  langues) : `TRANSCRIBER_CORRECTION §5quater`.
- **Pourquoi ~28 % — décomposé** (question de Fabien, 29/09 ; Whisper, Qwen, Canary sur 007a et
  012c) : les **omissions font l'essentiel** (17-24 % des mots de la référence), les mots
  réellement mal entendus seulement **6-9 %**, les ajouts 1-3 % (Canary 11 % sur 012c). Retirer
  des DEUX côtés hésitations et acquiescements (`euh`, `ben`, `ouais`, `mh`…) ne rend que 4-6
  points. Le reste : des passages **non transcrits du tout** — 7 à 15 % du temps de parole de
  chaque locuteur n'est recouvert par aucun segment produit (tours courts, parole superposée :
  17 % du temps sur 007a) — et le style normalisé des moteurs (`ne` ajouté). ⚠ **Ce n'est PAS le
  niveau** : sur 007a, le locuteur le plus FORT du mixage (−23,7 dBFS) a la plus forte erreur
  locale (60 %), un locuteur 6 dB plus faible la plus basse (31 %). ⇒ Le chiffre mesure l'écart
  entre une transcription VERBATIM de parole spontanée et ce que rendent les moteurs ; les 5 %
  annoncés pour ces modèles (`nemo_asr_backend.py:5`) sont mesurés sur de la parole LUE.
- **Un modèle DISTANT dans les mêmes lots — Albert (DINUM) `whisper-large-v3`, 2026-09-30** (cards
  #1072-1074, `asr_eval_corpus --engines albert:whisper-large-v3`, même chaîne, même référence ;
  1ᵉʳ moteur d'app distant, `ROADMAP §8d 4b`) — configuration identique à la ligne « Whisper »
  (sans prétraitement ni nivellement, filtre de parole « auto ») :

  | réunion | Whisper local | Albert | écart |
  |---|---|---|---|
  | 007a | 28,5 % | 32,6 % | +4,1 |
  | 012c | 27,4 % | 31,3 % | +3,9 |
  | 013c | 30,5 % | 30,9 % | +0,4 |
  | **moyenne** | **28,8 %** | **31,6 %** | **+2,8** |

  Le MÊME modèle rend donc environ 3 points de plus chez Albert : ce qui diffère est la CHAÎNE —
  le Whisper local passe par notre filtre de parole et nos réglages de décodage, Albert par les
  siens (inconnus). Albert fait MIEUX que le Whisper local SANS filtre (34,0 % · 95,5 % · 36,1 %) :
  il se place entre les deux réglages locaux. **D'où vient l'écart — décomposé** (détail de
  `ResultEvaluation`, substitués / omis / ajoutés, réunion par réunion) :

  | réunion | local + filtre | Albert | local sans filtre |
  |---|---|---|---|
  | 007a | S350 · D1255 · I142 | S368 · D1508 · I120 | S309 · D1682 · I90 |
  | 012c | S257 · D581 · I73 | S201 · D808 · I30 | S206 · D2965 · I1 |
  | 013c | S226 · D955 · I82 | S208 · D1022 · I49 | S234 · D1206 · I55 |

  Albert reconnaît aussi bien (substitués du même ordre) mais **omet 70 à 250 mots de plus** par
  réunion. Ses segments durent 22 à 25 s et couvrent 92 à 97 % de l'audio (ceux du local : 1 à
  2 s) : il ne découpe visiblement PAS la parole en amont comme notre filtre. ⚠ Cause DÉDUITE, pas
  mesurée — puis **RÉFUTÉE par la mesure le 2026-10-01** (GO de Fabien) : le worker ne passait le
  filtre qu'au moteur NOMMÉ `whisper` ; il passe désormais par la capacité `supports_vad_filter`,
  qu'Albert déclare (même VAD Silero, réglages par défaut, temps replacés sur l'audio d'origine).
  Cards #1232-1242 (compte `evaluation`, mêmes lots, « filtre = auto ») ; les anciennes #1072-1082,
  qui avaient tourné SANS filtre malgré leur `vad_mode='auto'`, sont réétiquetées `off` (ce
  qu'elles ont exécuté). Variante ≤ 30 s par envoi mesurée sans écrire en base (même lecture de
  référence, même fonction d'erreur ; étalonnage : les 11 valeurs stockées retrouvées à 0,1 près) :

  | | Albert sans filtre | Albert filtre (un envoi) | Albert filtre (≤ 30 s / envoi) | Whisper local |
  |---|---|---|---|---|
  | SUMM-RE (3) | 31,6 % | 31,7 % | 32,2 % | 28,8 % |
  | FLEURS-CS (8) | 44,5 % | **39,8 %** | 40,3 % | 45,1 % |

  Omis en réunion, filtre compris : 1535 · 803 · 1094 (sans : 1508 · 808 · 1022) — le découpage ne
  les réduit pas, et les segments restent de 22 à 27 s sur une parole déjà condensée. ⇒ L'écart
  est dans le DÉCODAGE d'Albert (faisceau, conditionnement : non exposés par son API), pas dans
  notre chaîne. Le filtre reste actif pour Albert (il aide l'audio multilingue, ne coûte rien en
  réunion) ; l'envoi par morceaux, sans gain, a été retiré du code. ⚠ FLEURS reste très dispersé
  (seed353 : 25,4 sans filtre, 30,7 avec, 42,9 par morceaux) : huit enregistrements ne tranchent
  pas un écart de quelques points. ⚠ Le compte `evaluation` est « 100 % local » : il ne peut pas
  rejouer Albert (refus voulu de `cloud_access`) — profil et clé à décider par Fabien.
  En regard : **0 Go de VRAM locale** et 5 à 8 s pour
  19-26 min d'audio (mesuré à l'appel direct). ⚠ Trois réunions : un ordre de grandeur, pas un
  verdict ; et, pour de vrais entretiens, l'audio QUITTE la machine — sans objection
  (`ROADMAP §8d` ③, TRANCHÉ par Fabien le 2026-10-02 : le cloud est un choix de l'utilisateur, et
  Albert est l'hébergement souverain de la DINUM).
  **FLEURS-CS, même soir** (8 enregistrements fr/en, cards #1075-1082, comparées aux cards Whisper
  « langues = auto » des mêmes lots, mesures en base) : erreur par mot **44,5 %** (Albert) contre
  **45,1 %** (Whisper local) — un match nul EN MOYENNE, mais très dispersé d'un enregistrement à
  l'autre (Albert −25,7 points sur seed266, +25,7 sur seed397). Remesuré le 30/09 : ce sont les
  valeurs d'APRÈS les correctifs de langue du 29/09 (sur les 15 lots, Whisper « auto » = 41,9 %,
  comme au rapport) — le 45,1 % égal au « avant » des 15 lots est une coïncidence. Sur ces 8 lots,
  Qwen3-ASR « auto » + nivellement fait **21,1 %** : Albert est loin de la meilleure configuration
  locale ; accord de langue par segment 48 %
  contre 46 %. Albert n'annonce qu'UNE langue par fichier (il transcrit d'un seul tenant, et son
  `language` TRADUIRAIT : il ne lui est jamais imposé). ⇒ Sur la parole spontanée (réunions),
  Albert est ~3 points derrière ; sur la parole lue qui change de langue, à égalité sans filtre et
  devant avec (39,8 %, 2026-10-01) — gratuit en GPU, pas un remplaçant de qualité supérieure.
- ⚠ **`008a_EARH` ÉCARTÉE** : la piste du locuteur 028 n'est « transcrite » que par des jetons
  (`sil`, `w_1 w_2 … w_14`, 1 768 jetons) alors que sa parole est dans l'audio — tous les moteurs
  y faisaient 66-69 %. `asr_eval_corpus` écarte désormais toute réunion dont une piste est masquée
  (`is_masked_transcript`) et prend la suivante (`013c_EAPD`).
- ⚠ **Card #741** marquée « crash machine » à tort : un message RE-LIVRÉ périmé (1ʳᵉ exécution
  tombée pendant une relance de WAMA) a écrasé la relance réussie. Corrigé dans
  `process_control.refuse_crash_redelivery` (`d5a5e471`), card rétablie.

**Premières mesures (2026-09-29, réunion `007a_ECRH`, 20 min, 4 locuteurs, `text_v2`)** — partielles,
une réunion, sans prétraitement : Whisper **28,5 %** · Qwen3-ASR 1.7B **30,2 %** · Canary 1B v2
**34,8 %** · Parakeet TDT 0.6B v3 **98,7 %**.
- **Ce que contient l'erreur de Whisper** (décomposée, #740) : 1 747 erreurs sur 6 121 mots, dont
  **72 % de SUPPRESSIONS** ; les substitutions — les mots réellement mal entendus — ne font que
  **5,7 %** des mots. Les mots perdus sont d'abord des acquiescements et hésitations (`ouais` 82,
  `euh` 78, `ben` 38, `mh` 27, `ah` 24, `quoi` 23, `hein` 16) : la référence en porte 262
  hésitations, Whisper 50. Les retirer des DEUX côtés ne ramène qu'à 25,8 % (diagnostic, pas un
  protocole) : le reste tient à la **parole superposée — 17 % du temps de parole** (2,9 min sur
  17,2), où un moteur ne rend qu'une voix — et au style « propre » de Whisper (il AJOUTE le `ne` de
  négation que le locuteur n'a pas dit, 14 fois). ⇒ Le chiffre est juste au sens VERBATIM
  (doctrine du transcriber) ; il mesure surtout l'écart entre une transcription verbatim et le
  style normalisé des moteurs, beaucoup moins des erreurs d'audition.
- **Parakeet v3 décroche sur ce registre** — ce n'est PAS le découpage de WAMA : mesuré sur CPU, même
  extrait de 120 s, **99,7 % en une passe, 97,8 % en passes de 30 s** ; il glisse en ANGLAIS (*« For
  the bibliothek municipality… »*) et perd l'essentiel. Sa langue est DÉTECTÉE, sans consigne
  possible (seul Canary reçoit la sienne, `nemo_asr_backend.py:234`). Ses 5,38 % annoncés sont
  mesurés sur de la parole LUE ; sur de la réunion spontanée mixée, il n'est pas utilisable en l'état.
  ⚠ *2026-12-16 — la conclusion « ce n'est pas WAMA » n'est PAS établie* : Fabien, « c'est normalement
  un bon modèle […] c'est à mon avis un problème d'intégration et de fonctionnement dans wama qui sera à
  corriger, de même pour kyutai ». ✅ *Il avait raison pour Parakeet (2026-12-30)* : c'était la longueur des
  passages que WAMA lui donnait — bloc « Longueur des passages » ci-dessous. Kyutai reste ⏳.

**2026-12-16 — Parakeet et Kyutai : ce qui est MESURÉ, la cause n'est pas établie (⏳ chantier
Transcriber).** Relevé des cards SUMM-RE (texte rendu contre la référence, trous de plus d'une minute
entre segments), puis chaque suspect rejoué par la découpe réelle du worker
(`transcriber/workers.py::_transcribe_maybe_chunked`), rien écrit en base (scripts du scratchpad de la
session, non versionnés) :

| moteur | passe | 007a (référence 29 474 car.) | 013c (20 322 car.) |
|---|---|---|---|
| Parakeet TDT 0.6B v3 | 600 s (déclarée jusque-là) | 2 301 car., WER 0,982, six trous | — |
| Parakeet TDT 0.6B v3 | 30 s (déclarée depuis `a5f4c296f`, PROVISOIRE) | 8 051 car., WER 0,870, aucun trou | — |
| Fluid Speech Pro (Parakeet v3 + un bloc) | 600 s | 25 641 car., WER 0,298, aucun trou | — |
| Fluid Speech Pro | 30 s | 24 472 car., WER 0,313 | — |
| Kyutai STT 1B | 300 s (déclarée) | 25 551 car., WER 0,349, aucun trou | 11 788 car., WER 0,583, trous 295→449, 596→695 |
| Kyutai STT 1B | 75 s | 25 353 car., WER 0,371, aucun trou | 13 585 car., WER 0,514, trous 797→866, 945→1014 |

- **Parakeet** : en passes de 30 s, sur les 3 premières minutes de 007a, 301 mots pour 761 dans la
  référence, des passages rendus en ANGLAIS au milieu d'une phrase et une fenêtre vide. (La langue
  n'atteint jamais Parakeet : seul un modèle `multitask`, Canary, reçoit `source_lang` —
  `nemo_asr_backend.py:350-352` ; un essai « langue imposée » ne change donc rien à son entrée.)
  ⚠ Fluid Speech, qui garde l'encodeur et l'attention de Parakeet
  v3 et passe par la MÊME méthode `transcribe` du backend, rend un texte complet : ce contraste est la
  première piste à instruire (son chargement diffère : `_restore_fluid_speech`, `nemo_asr_backend.py`).
- **Kyutai** : la même parole sort entière ou pas du tout selon le DÉPART de la fenêtre (013c, tranche
  transcrite seule : [800→875] 0 mot ; [810→870] 146 mots ; [825→900] 198 mots). Sur la fenêtre muette,
  `generate` rend 956 jetons `pad` (id 3) sur 957 ; 1 s de silence en tête en fait 136 mots, 2 s de
  nouveau 0. Aucun échantillonnage déclaré (`generation_config.json`), aucun `max_new_tokens` passé
  (`stt_1b_en_fr_trfs_backend.py:243`). Ce qui fait basculer le modèle n'est pas identifié — le décodage,
  le taux et la forme de l'audio remis au processeur, ou un réglage de diffusion en flux propre à Kyutai,
  sont à confronter à l'usage publié.
- Sains au même relevé (textes complets, segments jusqu'à la fin, aucun trou) : Whisper local, Qwen3-ASR
  1.7B, Canary 1B v2, `albert:whisper-large-v3` ; LinTO et FrWhisper couvrent toute la durée, textes plus
  courts (WER 0,40-0,43 et 0,46-0,65 sur 012c/013c) — rien n'a été rejoué HORS de WAMA pour dire si c'est
  le modèle. Une card Whisper SANS VAD ni prétraitement (#766) répète 41 fois « Sous-titrage Société
  Radio-Canada » sur le silence.
- ⚠ Les rejeux ont lu l'audio ORIGINAL de la card (`t.audio.path`) ; une card en service peut transcrire
  le fichier PRÉTRAITÉ (16 kHz, débruité, nivelé — `workers.py:756`, `audio_preprocessor.py`).

✅ **2026-12-30 — Longueur des passages et silence : ce que WAMA imposait à Parakeet** (question de Fabien : « il
ne faudrait pas que Wama dégrade la qualité des modèles par des mécanismes propres à WAMA »). Quatre premières
minutes de 6 enregistrements français (cards 740, 748, 938 : réunions SUMM-RE ; 1134 à 1136 : entretiens CFPP ; la
réunion 008a, écartée plus haut, mesurée mais pas comptée), découpe réelle du worker, WER
moyen `text_v2` :

| moteur | 30 s | 30 s + silence | 15 s | 10 s | 10 s + silence | déclaré |
|---|---|---|---|---|---|---|
| Parakeet TDT 0.6B v3 | 0,717 | 0,581 | 0,576 | 0,492 | **0,438** | 30 s → **10 s, silence de 0,25 s** |
| LinTO FastConformer | 0,533 | 0,522 | — | **0,492** | 0,514 | 30 s → **10 s** |
| Fluid Speech Pro | 0,428 | 0,432 | 0,436 | 0,445 | 0,448 | 600 s, inchangé (**0,423**) |
| Qwen3-ASR 1.7B | **0,427** | — | — | 0,438 | 0,431 | 30 s, inchangé |
| Canary 1B v2 | **0,453** | 0,463 | — | 0,467 | 0,477 | 30 s, inchangé |

- 🔴 **Les valeurs ABSOLUES de ce tableau sont FAUSSES, trop hautes** (relevé par Fabien le 2026-12-30 : « il y a un gros
  souci »). Le script d'essai laissait dans la référence les étiquettes « [Locuteur 024] » de chaque réplique, comptées en
  mots oubliés ; l'évaluation de WAMA, elle, les retire (`transcript_documents.parse_cues`). La faute est la même dans
  chaque colonne : seuls les écarts se lisent. Remesuré par le lecteur de WAMA, enregistrements ENTIERS, réglages déclarés :
  Parakeet 36,1 % sur les 3 réunions (86,1 % avant, cards 941, 751, 755) et 31,0 % sur les 3 entretiens ; LinTO 42,1 % (43,6 %
  avant : gain faible) et 37,5 %.
- **L'appel au modèle n'est pas en cause** : NeMo lancé seul, hors de tout code WAMA, rend sur les mêmes passages de
  30 s la même erreur que le backend, au dixième (88,5 et 73,6 %). L'horodatage, le niveau sonore remonté,
  l'attention locale ne changent rien (P2 à P4 ci-dessous sont donc closes). C'est la LONGUEUR du passage.
- **Le silence n'aide pas tout le monde** : il est donc DÉCLARÉ par modèle (`passage_silence_seconds`, contrat des
  moteurs de parole), posé par le découpage commun et retiré des temps rendus. 0,5 s fait moins bien que 0,25 s
  (0,448) ; à silence égal, 6 s (0,459) et 8 s (0,443) aussi. Entre 10 et 30 s avec silence : non mesuré.
- **Un modèle neuf se mesure à plusieurs longueurs avant d'être jugé** : aucun réglage ne vaut pour tous, et une
  valeur recopiée d'un modèle voisin a trompé deux fois (LinTO le 01/10, Parakeet ici).
- ✅ Les notes de Parakeet et de LinTO d'avant ce jour (82,6 et 42,8 % sur les réunions) étaient prises à l'ancienne
  longueur, et le tirage « auto » les lisait. **Rejouées le 2026-12-30**, mêmes cards, moyenne des WER `text_v2` :

  | moteur | corpus | cards | avant | après | mieux / moins bien |
  |---|---|---|---|---|---|
  | Parakeet v3 | SUMM-RE, 3 réunions | 3 | 82,9 % | **35,0 %** | 3 / 0 |
  | Parakeet v3 | FLEURS-CS, phrases lues | 15 | 8,5 % | **8,0 %** | 10 / 4 |
  | LinTO | SUMM-RE, 3 réunions | 3 | 43,6 % | **41,0 %** | 3 / 0 |
  | LinTO | FLEURS-CS, phrases lues | 15 | 51,6 % | 51,6 % | 0 / 0 |

  La perte de Parakeet sur les phrases lues, crainte plus bas (« coupé à 10 s »), n'est donc pas générale.
  ⚠ *Corrigé dans la nuit du 2026-12-30 au 31 : ce tableau disait « 4 réunions » (86,9 → 43,9 % et 50,3 → 48,5 %). Il comptait `008a`,
  écartée de toute moyenne parce que sa référence a perdu la parole d'une personne (chaque moteur y fait environ 70 %).*
- ✅ **2026-12-31 — La longueur des passages se mesure toute seule** (Fabien : *« il faudrait idéalement trouver un mécanisme universel
  et uniforme pour le déterminer automatiquement, sans avoir à le faire à la main »*). `model_manager/services/engine_tuning.py` mène,
  pour un réglage chiffré qu'une app déclare ; le Transcriber déclare le sien dans `transcriber/pass_length.py`.
  - **Peut-on s'en passer ?** En partie. Se déduit : un moteur qui fait lui-même ses fenêtres (Whisper, FrWhisper), un moteur qui
    reconnaît les locuteurs (il les numéroterait à neuf à chaque passage), un modèle distant. Le reste, non : Parakeet v3 et Parakeet
    Ultra publient la même configuration, au bit près, et l'un veut 10 s, l'autre 60.
  - **Sur quoi ?** Six extraits de cinq minutes au plus (banc `speech_passages_v1`) : trois réunions, trois entretiens de terrain, coupés entre
    deux phrases. Le chemin est celui d'une card (même porte, même découpage).
  - **Quelles valeurs ?** 10, 30, 60, 120, 300 s, avec ou sans 0,25 s de silence, jamais toutes : on part de la valeur déclarée, on
    avance tant que l'erreur baisse, et un essai qui perd sur ses trois premiers extraits s'arrête.
  - **Quand change-t-on ?** Seulement si l'autre valeur est SÛREMENT meilleure (intervalle apparié à 95 %) ; à égalité, la plus courte
    des gagnantes. La mémoire que le passage prend en plus est réservée avec lui.
  - **Quand cela tourne-t-il ?** À l'installation, avant les lots d'évaluation du modèle ; la nuit pour ceux déjà là ; derrière les
    personnes, et repris là où il s'est arrêté. Un moteur dont la valeur change voit ses cards d'évaluation rejouées et sa vitesse
    apprise déplacée de l'écart mesuré.

  | moteur | déclaré | essais (erreur sur les extraits lus) | servi | durée |
  |---|---|---|---|---|
  | Parakeet Ultra | 30 s + 0,25 | 30,8 % ; 60 s + 0,25 : 29,8 ; 120 s : 29,8 ; 300 s : 314 (il boucle) ; 60 s : 29,8 | **60 s, sans silence** | 6 min |
  | Cohere 2.0 | 30 min | 300 s : 25,8 % ; 120 s : 25,1 ; 60 s : 25,8 ; 120 s + 0,25 : 25,1 | **120 s** | 5 min |
  | Fluid Speech Pro | 10 min | 300 s : 30,1 % ; 120 s : 30,8 ; 300 s + 0,25 : 30,0 | **300 s** (le plus long mesuré) | 3 min |
  | Nemotron 3.5 | 300 s | 38,5 % ; 120 s : 38,7 ; 300 s + 0,25 : 38,3 | 300 s | 4 min |
  | LinTO | 10 s | 39,0 % ; 30 s : arrêté ; 10 s + 0,25 : 41,6 | 10 s | 3 min |
  | Parakeet v3 | 10 s + 0,25 | 34,1 % ; 30 s : arrêté ; 10 s : arrêté | 10 s + 0,25 | 2 min |
  | Canary 1B v2 | 30 s | 32,8 % ; 60 s : arrêté ; 10 s : arrêté ; 30 s + 0,25 : 34,5 | 30 s | 14 min |
  | Qwen3-ASR 0.6B | 30 s | 33,7 % ; 60 s : arrêté ; 10 s : 32,8 (pas sûr) ; 30 s + 0,25 : arrêté | 30 s | 18 min |
  | Qwen3-ASR 1.7B | 30 s | 30,9 % ; 60 s : 31,7 ; 10 s : 31,7 ; 30 s + 0,25 : 30,9 | 30 s | 31 min |
  | Kyutai 1B | 300 s | 60,3 % ; 120 s : 60,3 ; 60 s : 52,2 ; 30 s : 51,9 ; 10 s : 52,1 ; 300 s + 0,25 : 60,5 | 300 s | 91 min |
  Un essai arrêté n'a lu que trois extraits : son taux ne se compare pas aux autres. Les durées sont celles d'une carte partagée avec
  d'autres calculs ; elles suivent la lenteur du moteur. Kyutai garde 300 s : des passages courts font 8 points d'erreurs de moins au
  total, mais ce gain vient surtout de deux extraits et deux autres y perdent — il n'est pas sûr, donc pas appliqué. Le relevé complet de chaque modèle vit sur sa ligne
  du catalogue (`extra_info['tuning']`) et se lit sur sa fiche.
- ✅ **Vitesses apprises réparées** (2026-12-31, accord de Fabien) : un moteur entendu phrase par phrase, sur les audios qui mêlent les langues, y
  avait appris jusqu'à cinq fois sa vraie durée. Réapprises de ses passages réels à une seule langue, en secondes par seconde d'audio :
  VibeVoice 2,42 → 0,51 ; LinTO 0,35 → 0,16 ; Fluid 0,50 → 0,03 ; Cohere 0,14 → 0,06 ; Parakeet v3 0,14 → 0,08 ; Qwen 0.6B 0,26 → 0,21.
  Canary (0,22 → 0,10) et Qwen 1.7B (0,26 → 0,19) n'avaient aucun passage de ce genre : ils prennent celle de leurs essais, un peu
  courte, que leurs prochaines cards corrigeront. Aucun des 300 tirages de parole ne change (`draw_snapshot`, avant et après).
- ✅ **Débruiter ou remettre au même niveau avant de transcrire n'apporte rien ici** (quinze cards rejouées le 2026-12-30, le
  traitement entendu pour de vrai cette fois : `222cc6812`) — mêmes enregistrements, même moteur, moyenne des WER `text_v2` :

  | moteur | traitement | corpus | son d'origine | son traité |
  |---|---|---|---|---|
  | Parakeet v3 | débruité | SUMM-RE, 3 réunions | **35,0 %** | 38,3 % (moins bien sur les trois) |
  | LinTO | même niveau | SUMM-RE, 3 réunions | 41,0 % | 40,8 % |
  | LinTO | même niveau | FLEURS-CS, 8 audios | **45,6 %** | 46,2 % |

  Un traitement reste utile quand le son est réellement abîmé ; il ne se met pas d'office.

**2026-12-30 — Pourquoi 28 % d'erreur sur un texte qui se lit bien** (question de Fabien : « je vois un texte quasiment
parfaitement retranscrit et tu me présentes des taux autour de 30 % »). Chaque erreur comptée, rangée par cause ; points de
WER `text_v2`, 3 réunions SUMM-RE (13 584 mots) et 3 entretiens CFPP (34 034 mots), enregistrements entiers :

| cause | Cohere 2.0, réunions | Whisper, réunions | Whisper, entretiens | Parakeet v3, réunions |
|---|---|---|---|---|
| « euh », « mh », mots répétés | 4,8 | 5,8 | 5,4 | 5,6 |
| « oui », « ouais », « ok », « bon » | 3,9 | 3,9 | 3,5 | 4,3 |
| même phrase, écrite un peu plus loin (comptée deux fois) | 1,3 | 1,2 | 1,5 | 0,7 |
| même mot, autre graphie (« 3ème » / « 3e », accords) | 1,0 | 0,9 | 1,3 | 1,1 |
| deux personnes parlent en même temps | 9,0 | 9,4 | 4,4 | 13,8 |
| **mot oublié, remplacé ou ajouté, une seule personne parle** | **5,3** | **7,1** | **12,8** | **10,7** |
| WER affiché | 25,3 | 28,4 | 29,0 | 36,1 |
| **parole claire** : la ligne en gras, rapportée aux seuls mots de cette parole | **8,6 %** | **11,7 %** | **16,3 %** | **17,4 %** |

- **Chiffres en service depuis** (`error_nature` `speech_v3`, 3 réunions, verbatim / cohérence / parole claire) : VibeVoice-ASR-HF
  26,6 / 23,2 / 12,0 ; Whisper 28,9 / 23,9 / 13,4 ; Qwen3-ASR 1.7B 31,0 / 27,1 / 15,6 ; Parakeet v3 36,1 / 32,6 / 20,9 ;
  Canary 1B v2 36,4 / 32,5 / 21,4 ; LinTO 42,1 / 39,6 / 27,6 ; Cohere 2.0 25,3 / 21,0 / 10,0 ; Whisper sur les entretiens
  29,0 / 24,3 / 18,7. La « parole claire » y est PLUS HAUTE que dans la ligne en gras ci-dessus, prise par un script
  d'essai : le recouvrement s'y lit mot par mot, et les accords y comptent. Ce sont ces chiffres-ci qui font foi.
- **Nemotron 3.5 ASR et Parakeet Ultra, entrés le 2026-12-31** (19 cards chacun, moyenne simple des trois réunions ; les voisins relus de la même façon,
  d'où des dixièmes d'écart avec la ligne ci-dessus) :

  | moteur | verbatim | cohérence | parole claire | FLEURS-CS, 15 audios (verbatim) |
  |---|---|---|---|---|
  | Cohere 2.0 | 25,3 | 20,7 | **10,2** | 7,7 |
  | VibeVoice-ASR-HF | 26,6 | 23,2 | 12,1 | 11,6 |
  | Whisper large v3 | 28,6 | 23,4 | 13,5 | 7,2 |
  | Fluid Speech Pro | 29,2 | 24,3 | 12,9 | 7,2 |
  | **Parakeet Ultra** | 29,6 | 24,7 | 13,1 | **6,6** |
  | Parakeet v3 | 35,1 | 31,0 | 20,0 | 8,0 |
  | **Nemotron 3.5 ASR** | 34,8 | 31,4 | 20,3 | 11,3 |

  **Parakeet Ultra** : le meilleur des moteurs mesurés sur les phrases lues ; en réunion, au niveau de Whisper et de Fluid
  Speech, cinq points devant Parakeet v3 dont il est dérivé, pour 1,35 Go de carte. Cohere et VibeVoice restent devant en réunion.
  **Nemotron** : au niveau de Parakeet v3 sur les réunions, moins bon sur les phrases lues : rien ne le met devant un moteur en place. Son
  intérêt serait le direct, que WAMA ne lui demande pas.
- Le calcul est juste, c'est ce qu'il COMPTE qui trompe : le verbatim compte un « mh » comme un nom propre, et un tiers des
  mots de ces réunions (33 %) sont dits pendant qu'un autre parle. Le taux « cohérence » n'en retire qu'une petite part (24,1 %).
- **Témoin** : 149 phrases françaises lues (cues françaises des 15 audios FLEURS-CS, chacune seule, 3 969 mots) : Fluid 4,4 %,
  Canary 4,6 %, Parakeet 6,2 %, LinTO 7,8 %. L'éditeur de Parakeet Ultra annonce 4,81 % pour Parakeet v3 sur FLEURS français : la
  chaîne ne dégrade pas la parole propre, sauf un reste à voir pour Parakeet, coupé à 10 s même quand la phrase est plus longue.
- **Repère extérieur** : Linagora publie sur SUMM-RE 19,0 % (Whisper turbo), 19,8 % (LinTO) et jusqu'à 31,2 %, en ne gardant que
  les segments de plus de 4 s (fiche de `linto_stt_fr_fastconformer_pc`). Ce corpus est difficile pour tous.
- Les entretiens CFPP portent de VRAIES erreurs (1147 : noms propres, passages inventés) : 16,3 % en parole claire.
- ✅ **« Parole claire » en premier, un taux par type d'erreur** (décision de Fabien, 2026-12-30 : « Ok pour tout […] il faut
  différents taux d'erreurs en fonction de ce que l'on sait reconnaître comme types d'erreurs ») : `error_nature.RATES`, détail
  dans `TRANSCRIBER_CORRECTION §8.4`. Les deux défauts de compte sont corrigés dans les taux dérivés, sous deux natures à eux ;
  le verbatim (`text_v2`) ne bouge PAS, donc ni son protocole, ni le tirage « auto » qui le lit. Les notes gardées reçoivent
  leurs natures sans être refaites (`measure_checks --natures`).

**Pistes d'intégration** (relecteur neuf du 2026-12-16) — Parakeet ✅ closes le 2026-12-30, Kyutai ⏳ ouvertes :
- Parakeet ✅ — (P2) l'usage publié pour l'audio long (attention locale `rel_pos_local_attn`, découpage de
  la convolution de sous-échantillonnage) n'est jamais appliqué : le chargement prend la configuration de
  l'archive telle quelle (`nemo_asr_backend.py:219`) ; les configurations de Parakeet et de Fluid Speech
  sont pourtant identiques sur ces points, la différence est dans les poids et le CHARGEMENT
  (`restore_from` contre `_restore_fluid_speech`) ; (P3) la stratégie de décodage est retouchée après le
  chargement (`_disable_cuda_graph_decoding`, l.236-256) puis par `transcribe(timestamps=True)` ; (P4)
  quand des horodatages de segment existent, seuls les mots qui tombent DANS un segment sont gardés
  (`_segments_of`, l.311-321).
- Kyutai — (K1) aucun silence en tête (`audio_silence_prefix_seconds` 0,0 dans `preprocessor_config.json`)
  alors qu'1 s de silence change la sortie : confronter à la configuration STT de Kyutai (moshi) ; (K2) un
  modèle de diffusion en flux (`sliding_window`, `audio_window_size` 1, écrit pour transformers 4.53.0.dev0)
  appelé en UN `generate` par fenêtre indépendante ; (K3) chaque fenêtre commence dans une pause (coupe
  au creux le plus calme des 5 s avant la limite, `workers.py:193-201`) ; (K4) l'audio prétraité à 16 kHz
  remonté à 24 kHz n'a rien au-dessus de 8 kHz.

**2026-12-29 — Murmure cartographié (demande de Fabien), et trois modèles confrontés au catalogue.** Rien
n'est implémenté. Source : `github.com/Kieirra/murmure`, version 2.1.0, AGPL-3.0, code lu par un
sous-agent (fichiers cités par lui, non relus ligne à ligne ici).
- *Ce que c'est* : une dictée au micro, sur le poste, en Rust, processeur seul ; « Parakeet ultra » (un
  réglage fin de Parakeet v3) en ONNX int8.
- *Pourquoi c'est rapide* : un petit modèle (0,6 milliard de paramètres) dont le décodeur saute des trames,
  allégé en int8, gardé chargé ; et surtout les morceaux sont transcrits PENDANT l'enregistrement, donc à la
  fin il ne reste que le dernier. Aucun chiffre de vitesse ni de qualité n'est publié : « sans perte » n'est
  pas établi, et l'usage est une voix proche du micro, pas une réunion.
- *À reprendre, par ordre d'intérêt* :
  1. ✅ 0,25 s de silence ajoutée aux deux bouts de chaque morceau (leur correctif d'un morceau « que le
     modèle ne décodait pas ») : mesuré et posé le 2026-12-30 pour Parakeet, déclaré par modèle (bloc
     « Longueur des passages » ci-dessus) ; ✅ essayé sur Kyutai (K1, K3) le 2026-12-31, avec cinq durées : aucun gain sûr
     (« La longueur des passages se mesure toute seule ») ;
  2. ⏳ transcrire en LOTS les morceaux d'un audio long : `_transcribe_passes` les joue l'un après l'autre,
     et Whisper n'emploie pas le mode par lots de faster-whisper (aucune mention au backend). D'autant plus utile que la
     découpe à 10 s d'un audio bilingue coûte 1,5 à 6 fois le temps ;
  3. ⏳ un recouvrement de 1 s, dédoublonné, quand aucune pause ne permet la coupe (la nôtre tombe au point
     le plus calme, sans recouvrement) ;
  4. ⏳ un vocabulaire de l'utilisateur : poussé au décodage (`supports_hotwords` est faux pour les moteurs
     NeMo), puis rapproché des mots peu sûrs — chez nous en PROPOSITIONS, jamais en correction d'office ;
  5. ⏳ transcrire pendant la prise (« Speak », Recorder) ; un modèle ONNX int8 quand la carte est prise.
- *À ne pas reprendre* : son filtre de parole par énergie (nous avons Silero), le retrait des hésitations et
  la mise en chiffres d'office (fidélité du verbatim), la reprise par un LLM (déjà là).
- *Les modèles* : **Parakeet TDT 0.6B v3** installé, le même. **Whisper** : nous avons `large-v3` entier,
  pas `large-v3-turbo` (décodeur réduit de 32 à 4 couches, « minor quality degradation » dit sa fiche) :
  proposé au catalogue. **Nemotron 3.5 ASR streaming 0.6B** : proposé, jamais installé ; fait pour le flux
  (80 à 1 120 ms), français 9,0 à 11,0 % sur FLEURS contre 5,2 % annoncés pour Parakeet v3 (protocoles
  différents) ; un candidat pour « Speak », pas pour les fichiers. `parakeet-ultra` : proposé aussi.
  → *Les deux sont installés et mesurés depuis le 2026-12-31 (« Chiffres en service » ci-dessus).*
- *Nos mesures* (protocole `text_v2`, meilleur passage de chaque moteur ; réglages et nombre de passages
  différents, donc un ordre de grandeur). Les deux corpus se lisent À PART, leur moyenne ne dit rien :

  | moteur | 3 réunions françaises (SUMM-RE, sans 008a) | 15 lectures qui changent de langue (fleurs-cs) |
  |---|---|---|
  | VibeVoice-ASR-HF | 26,6 % | 11,6 % |
  | Whisper large-v3 | 28,3 % | 36,0 % |
  | Fluid Speech Pro (base Parakeet v3) | 29,2 % | 49,0 % |
  | Qwen3-ASR 1.7B | 29,3 % | 28,9 % |
  | Canary 1B v2 | 33,0 % | 42,4 % |
  | Parakeet TDT 0.6B v3 | 82,6 % | 31,7 % |

  ⚠ La seconde colonne est prise à l'ANCIENNE découpe : depuis le soir du 2026-12-29, un audio qui mêle les
  langues se transcrit par phrases de 10 s, et l'erreur tombe vers 10 % pour la plupart des moteurs
  (`TRANSCRIBER_CORRECTION §5quater`). Parakeet s'effondre sur les réunions, pas son dérivé Fluid Speech : `parakeet-ultra`, autre dérivé, mérite
  l'essai par la route avant de chercher plus loin dans l'intégration de Parakeet v3.
  → *2026-12-30 : Parakeet v3 rejoué avec des passages de 10 s rend 35,1 % sur ces trois réunions et 8,0 % sur les lectures
  (bloc « Longueur des passages et silence ») — c'était bien son intégration.*
- Commun — (W2) les morceaux ne se chevauchent pas : un mot coupé à la frontière peut se perdre.

**Diarisation mesurée (2026-09-30, SUMM-RE 007a/012c/013c, 53 min de parole, Whisper, cards
#1009-#1014)** — mesure `diar_v1` (`common/services/diarization_metrics.py`), rangée sous le
DIARISEUR, pas sous l'ASR : **cpWER** (le WER où un mot prêté au mauvais locuteur compte comme
erreur, locuteurs appariés au mieux) et **DER** (sur le temps, par `pyannote.metrics`, collier 0,
chevauchements comptés).

| pipeline | WER | cpWER | dû aux locuteurs | DER | = manquée | + fausse alarme | + confusion |
|---|---|---|---|---|---|---|---|
| pyannote 3.1 | 28,9 % | **36,8 %** | 7,8 pts | **39,7 %** | 24,3 | 10,2 | **5,1** |
| pyannote community-1 | 28,7 % | 37,1 % | 8,5 pts | 40,0 % | 24,5 | 9,8 | 5,6 |

- **Aucun écart significatif** entre les deux pipelines sur ce corpus (3 réunions : un écart de
  0,3 point n'est pas un classement). Le défaut reste **3.1** ; community-1 ne se justifie pas ici.
  Le nombre de locuteurs est retrouvé partout (4/4, 3/3, 4/4). Vitesse équivalente : 13-17 s par
  réunion de 20 min une fois chargé (community-1 se charge en 2 s).
- ⭐ **La diarisation n'est pas le problème** : la CONFUSION de locuteur ne fait que ~5 % du temps de
  parole. L'essentiel du DER est de la **parole MANQUÉE (24 %)** — des passages que l'ASR n'a pas
  segmentés, déjà vus dans le WER (omissions, parole superposée). Le DER d'une card mesure la
  CHAÎNE (segments ASR étiquetés par le diariseur), pas le diariseur seul — d'où ses trois parts.
- Pour « qui a dit quoi », ~8 points de cpWER s'ajoutent au WER : c'est le coût réel des
  attributions de locuteur pour un compte rendu.
- Relancer : `manage.py asr_eval_corpus summ-re --meetings 3 --user <login> --engines whisper
  --diarization speaker-diarization-3.1 speaker-diarization-community-1 [--start|--report]`.

**Prétraitement × filtre de voix sur un entretien LONG enregistré à distance (2026-09-30, lot
#489, 2 h 22, Whisper, référence Sonal nettoyée de Fabien)** — question de Fabien : le
prétraitement rendait le DÉBUT plus fidèle, couper le VAD améliorerait-il ?

| card | prétraitement | VAD | WER | mots produits (réf. 17 594) | suppressions |
|---|---|---|---|---|---|
| #724 | non | auto | 44,5 % | 21 177 | 858 |
| #1048 | non | coupé | **42,8 %** | 20 905 | 902 |
| #725 | oui | auto | 81,0 % | 5 383 | 12 375 |
| #1049 | oui | coupé | 82,6 % | 5 719 | 11 985 |

- ⭐ **Le DÉBRUITAGE efface la parole de cet enregistrement, pas le filtre de voix** : VAD coupé ou
  non, le prétraitement perd ~70 % des mots, sur tout l'entretien (trous de 60 à 104 s). L'hypothèse
  « débruitage puis VAD qui saute les passages » est RÉFUTÉE par #1049. Ce qu'a vu Fabien est
  exact mais LOCAL : sans prétraitement, Whisper invente au tout début (*« je danse, j'enregistre,
  je mange »* pour *« je lance l'enregistrement »*). Même sens que le lot #443 (entretien propre,
  32 → 37 %) et que SUMM-RE (013c : 30,5 → 39,2 %) : **le prétraitement reste à réserver aux fonds
  très bruyants**, ce que dit déjà son aide (`transcriber/params.py`).
- Couper le VAD sans prétraitement gagne 1,7 point ici, alors qu'il avait effondré Whisper sur
  SUMM-RE 012c (95,5 %) : pas de réglage universel, c'est le rôle du mode « auto ».
- ⚠ **Les ~4 400 ajouts restants viennent surtout du STYLE de la référence** : elle est nettoyée,
  pas verbatim — 0 « euh » (Whisper 11), 60 « oui » (305), 14 « ok » (98), répétitions retirées
  (`est` +168, `on` +140). Le WER de ~43 % surestime donc l'erreur réelle face à une référence
  verbatim ; il se compare entre moteurs, pas dans l'absolu.
- **Mesure corrigée le même jour** : 4 extraits Sonal sur 21 étaient VIDES dans la référence
  (~8 min) ; ce que Whisper y entendait comptait en ajouts (1 128 mots). La lecture déclare
  désormais les plages transcrites (`covered_spans`) et l'évaluation commune ne compare que
  celles-là (`result_evaluation._restricted`, commit `17eea90b`) — #724 : 51,3 → 44,5 %.
- ⚠ #1048 a été interrompue par une relance de WAMA (14:25) : tâche perdue, card restée
  « en cours » jusqu'à sa relance à la main. Ce qui a relancé WAMA n'est pas identifié.

**Suite, même jour — l'ORDRE « nivellement → débruitage → VAD » (hypothèse de Fabien).** Sans
toucher au worker : l'audio est nivelé par la brique commune (`speech_leveling.level_file`), puis
confié à des cards du même lot (mêmes réglages, même référence).

| card | traitements (dans l'ordre) | VAD | WER | cpWER | audio retiré par le VAD |
|---|---|---|---|---|---|
| #1048 | aucun | coupé | 42,8 % | 58,3 % | 0 |
| **#1070** | **nivellement** | **coupé** | **39,6 %** | **55,6 %** | 0 |
| #1051 | nivellement | auto → resté ACTIF | 78,6 % | 85,3 % | **75 %** |
| #1050 | nivellement → débruitage | auto → resté actif | 80,7 % | 89,6 % | 62 % |

- ⭐ **Le nivellement AIDE Whisper (−3,2 points) quand le VAD ne s'en mêle pas** — les ajouts
  baissent (4 213 → 3 291). Même sens que le gain mesuré pour Qwen et Canary sur SUMM-RE.
- **Le débruitage reste destructeur même sur audio nivelé** (#1050 ≈ #725) : l'ordre ne le sauve pas.
- ⚠⚠ **Le VAD placé après le nivellement ne se comporte PAS mieux** : il retire 75 % de l'audio.
  Et le garde-fou du mode « auto » (`speech_activity.vad_rejects_speech`) l'a laissé actif, parce
  qu'il n'écoute que **3 fenêtres de 2 min** : rejoué, il donne 0,413 gardé contre un seuil de
  0,6 × 0,618 = 0,371 (non rejeté, de justesse) ; sur **12 fenêtres**, 0,371 contre 0,405 → rejeté.
  Sur l'audio d'origine il rejette nettement (0,354 contre 0,697 × 0,6). **La décision « auto »
  dépend de l'endroit où tombent 3 fenêtres** — et elle n'est écrite dans la console que quand
  elle COUPE le VAD (`workers._vad_filter_for`), jamais quand elle le garde.
- ✅ **Fait le même jour** : sonde échantillonnée selon la durée (`782fcb48`), décision « auto »
  écrite dans les deux cas (`da7a9a0b`). Corpus du banc tranché par Fabien : **les deux**.
- Ordre dans le worker (`workers.py:486-498`) aujourd'hui : débruitage → nivellement → VAD (dans
  le moteur). Ne pas l'inverser avant le banc : sur cet entretien, c'est le VAD, pas l'ordre, qui
  décide du résultat. → voir le banc ci-dessous. *(État du 30/09 — l'ordre est aujourd'hui
  nivellement → débruitage, déclaré par les process : `transcriber/function_specs.py:212-218`
  (`denoise` dépend de `level`), glu `workers.py:441-447` ; noté le 2026-10-31.)*

**BANC DES PRÉTRAITEMENTS (2026-09-30 → 10-01, 72 cards Whisper, commande `asr_eval_corpus`)** —
demande de Fabien : fixer l'ordre sur des audios de qualité MOYENNE, et vérifier si une
dégradation CONTRÔLÉE (`audio_degradation`, déterministe) prédit ce que donne un corpus RÉEL
(CFPP2000, 3 entretiens à domicile de 47-70 min, `manifests/datasets/cfpp.json`). Configurations :
1 rien · 2 nivellement · 3 débruitage · 4 débruitage → nivellement (ordre actuel du worker) ·
5 rien, VAD coupé · 6 nivellement, VAD coupé · 7 nivellement → débruitage (audio nivelé
d'avance, `--leveled-input`). VAD « auto » sauf 5 et 6. WER de corpus (Σ erreurs / Σ mots) :

| condition (3 enregistrements chacune) | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|
| **CFPP réel** | 34,4 | 30,4 | 88,7 | 87,3 | **29,3** | 29,8 | 34,8 |
| SUMM-RE champ lointain | 40,3 | **36,5** | 56,0 | 57,3 | 41,5 | 38,0 | 43,4 |
| SUMM-RE bruit 15 dB | **33,2** | 37,4 | 41,1 | 41,1 | 35,6 | 35,6 | 38,6 |
| SUMM-RE propre | **28,9** | 29,4 | 31,8 | 30,3 | 49,7 | 29,4 | 31,3 |

- ⭐⭐ **Le débruitage (DeepFilterNet) EFFACE une parole enregistrée BAS** : deux entretiens CFPP
  sont à −53/−55 dBFS de parole active (crêtes −28/−26 dBFS) ; débruités, il ne reste que 0-3 %
  de signal actif (console : « gardé 10/3 % », « 3/0 % ») → **100 % d'erreur**. Nivelés
  D'ABORD, les mêmes entretiens débruités font 32,7 et 27,0 %. L'entretien CFPP à niveau normal
  (−29 dBFS) perd moins (63 %). Le champ lointain synthétique (−45 dBFS) montre le même
  mécanisme en plus doux (56 %).
- ⭐ **Ordre** : nivellement → débruitage bat débruitage → nivellement sur **8 des 12
  enregistrements**, massivement sur les audios bas ou dégradés (CFPP 34,8 contre 87,3 ; champ
  lointain 43,4 contre 57,3), un peu moins bien sur l'audio propre (31,3 contre 30,3). L'ordre
  proposé par Fabien est donc le bon QUAND on débruite. Mais **aucune configuration avec
  débruitage ne bat le nivellement seul** : sur ces corpus, le débruitage DeepFilterNet n'apporte
  rien. ⚠ « Débruitage » = ce que fait le prétraitement du transcriber, et RIEN D'AUTRE
  (`transcriber/utils/audio_preprocessor.py:52-82` : DeepFilterNet + normalisation de crête). Ce
  n'est pas l'AMÉLIORATION de l'enhancer (remarque de Fabien, 2026-10-01) → mesurée ci-dessous.
- ⭐ **Le nivellement aide sur le réel** : CFPP 34,4 → 30,4, et sur les **3 entretiens** (−4,6 ;
  −6,0 ; −2,1). Même sens sur le champ lointain (3/3). Avec un bruit stationnaire à 15 dB il est
  mitigé (1 réunion +10,6, les 2 autres −0,2 et −1,8) ; neutre sur l'audio propre.
- **VAD coupé** : aide CFPP sur les 3 entretiens (−3,5 ; −9,6 ; −2,9) alors que la sonde « auto »
  a GARDÉ le filtre partout (il retirait 2 à 14 % de l'audio). Sur SUMM-RE, effet mitigé, et
  catastrophique sur une réunion propre (012c, 95,5 %) : le « auto » reste le bon défaut, son
  seuil ne voit que les rejets massifs.
- ⭐ **Validation de la dégradation contrôlée** : le profil `far_field` reproduit CFPP pour le
  nivellement (aide, 3/3), le débruitage (nuit) et l'ordre (nivellement d'abord sauve le
  débruiteur) ; il ne reproduit PAS l'effet du VAD. Le profil `noise_snr15` ne ressemble pas à ces
  enregistrements réels (qui sont bas et distants, pas bruités). ⇒ `far_field` peut entrer dans les
  tests d'évaluation pour les questions de niveau et de débruitage ; le VAD se juge sur du réel.
  Trois enregistrements par condition : des tendances, pas des lois.
- 🔜 **Décisions proposées à Fabien** : (a) passer l'ordre du worker à nivellement → débruitage
  quand les deux sont demandés ; (b) ne jamais débruiter un audio non nivelé (le débruitage seul
  sur un enregistrement bas rend un texte vide sans prévenir) ; (c) garder le débruitage en
  option, réservée aux fonds très bruyants — rien ne le justifie sur ces corpus.
  ✅ *(constaté le 2026-10-31)* **(a) et (b) appliquées** : process déclarés `level` → `denoise`
  (`denoise` `depends_on=('level',)`, `transcriber/function_specs.py:215`), et la glu le dit — « on
  ne débruite jamais un audio non nivelé » (`workers.py:516-521`, `_level_step`). (c) reste un
  réglage par défaut (débruitage OPTIONNEL).
- ⚠ Deux relances de WAMA pendant les traitements (30/09 14:25 et 20:51) ont coupé une tâche
  GPU chacune (#1048, #1118, relancées à la main) ; la file elle-même a survécu (sauvegarde
  RDB de Redis : 35 messages retrouvés).

**Suite (2026-10-01) — l'AMÉLIORATION de l'enhancer, Resemble Enhance.** Remarque de Fabien : *« À
la base c'est amélioration ou amélioration + débruitage ; le débruitage n'est qu'une option. »*
Le banc ci-dessus n'avait mesuré que le débruitage DeepFilterNet. 36 cards de plus (Whisper,
VAD auto) sur des audios améliorés d'avance par la brique de l'enhancer (`run_audio_enhancement`,
réglages par défaut de l'app : force 0,5, 64 évaluations ; `asr_eval_corpus --enhance-input`).
Sonde préalable : Resemble CONSERVE le niveau d'une parole enregistrée bas (−49 dBFS en entrée
comme en sortie), ≈ 14 × le temps réel. WER de corpus :

| condition | rien | nivellement | DFN | nivel. → DFN | **amélioration** | nivel. → amélioration | amélioration + débruitage | nivel. → amélioration + débruitage |
|---|---|---|---|---|---|---|---|---|
| CFPP réel | 34,4 | **30,4** | 88,7 | 34,8 | 51,7 | 51,4 | 73,3 | 58,7 |
| SUMM-RE champ lointain | 40,3 | **36,5** | 56,0 | 43,4 | 87,2 | 89,3 | 92,7 | 95,3 |
| SUMM-RE propre | **28,9** | 29,4 | 31,8 | 31,3 | 30,8 | 31,6 | 35,9 | 35,6 |

- ⚠⚠ **L'amélioration Resemble NUIT à l'ASR dès que l'audio est dégradé** — et plus encore avec son
  débruitage. Deux mécanismes, lus dans les sorties : (1) **DÉRIVE DE LANGUE** — sur l'audio
  amélioré, Whisper n'entend plus du français : 11 des 12 cards champ lointain sortent en tout ou
  partie en anglais, gallois, breton, danois (*« I'm Jane, you're Lester… »* sur une réunion
  française), 3 cards CFPP aussi (mode amélioration + débruitage) ; (2) **CONTENU ALTÉRÉ** — même
  détecté français, le texte boucle ou se substitue (CFPP 5 : 67,8 %, boucles *« C'est mon frère.
  C'est mon frère. »*). Le modèle GÉNÉRATIF restaure une parole qu'il ne comprend pas, et en
  change les sons. Sur l'audio PROPRE, il est à peu près neutre.
- Le nivellement préalable ne le sauve pas (contrairement au débruitage DeepFilterNet, que le
  nivellement sauvait : son défaut était le NIVEAU, celui de Resemble est le CONTENU).
- ⇒ **Le meilleur prétraitement mesuré reste le nivellement seul** (VAD « auto ») ; sur le réel,
  nivellement + VAD coupé fait aussi bien. L'amélioration de l'enhancer sert l'ÉCOUTE humaine,
  pas la transcription — à ne pas brancher en prétraitement de l'ASR.
- Non mesuré : Resemble avec la langue IMPOSÉE (isolerait l'effet acoustique de la dérive de
  langue) ; d'autres réglages de Resemble (force, évaluations).
- 🔜 Décisions (a)-(c) ci-dessus inchangées ; s'y ajoute (d) : ne pas proposer l'amélioration
  de l'enhancer comme prétraitement du transcriber. *((a) et (b) appliquées depuis, cf. ci-dessus —
  noté le 2026-10-31.)*

**Suite (2026-10-21) — « sans nivellement 44,5 %, avec 65,2 % » sur le lot #489 : ce n'est PAS le
nivellement.** Question de Fabien, sur l'entretien de Bonneuil (141 min, même référence). Les deux
cards diffèrent de QUATRE choses à la fois :

| card | moteur | nivellement | filtre de parole | langues | WER | mots rendus (réf. 17 594) |
|---|---|---|---|---|---|---|
| #724 | Whisper large-v3 LOCAL | non | auto | auto | 44,5 % | 21 177 |
| #2522 | whisper-large-v3 ALBERT | oui | coupé | une seule | 65,2 % | 9 055 (9 036 suppressions) |

- La seule paire contrôlée sur cet audio reste #1048 / #1070 ci-dessus (Whisper local, filtre
  coupé) : **le nivellement y gagne 3,2 points** (42,8 → 39,6 %). Aucune card n'a nivelé cet
  audio avec Albert seul changé — la mesure « Albert sans nivellement » reste à faire (gratuite en
  GPU : le moteur est distant).
- L'écart de #2522 est dominé par les **mots manquants** : Albert rend la moitié du texte (216
  segments contre 4 296 en local), passage par passage (6 envois de 1 500 s, 30 à 42 segments chacun,
  `celery-default.log` 15:55:50 → 15:56:29). C'est le défaut d'omission déjà mesuré sur SUMM-RE
  (`albert_asr_backend.py`, en-tête : « Albert OMETTAIT 70 à 250 mots… l'écart est dans le décodage
  d'Albert »), ici beaucoup plus fort sur un entretien de 25 min par envoi.
- ✅ **MESURÉ le 2026-10-22 — pourquoi Albert ne rend pas tout le texte** (demande de Fabien : « on
  mesure d'abord »). Mêmes 10 premières minutes de Bonneuil, envoyées directement à l'API :

  | envoi | mots | temps couvert |
  |---|---|---|
  | 10 min en une requête (comme la card) | 484 | 43 % |
  | les mêmes, NIVELÉES | **262** | 21 % |
  | morceaux de 2 min | 492 | 45 % |
  | morceaux de 30 s | 552 | 45 % |
  | Whisper large-v3 LOCAL, filtre coupé (#1048) | **1 287** | — |

  - **Ce n'est PAS le quota** : toutes les requêtes ont répondu 200 ; un refus (429 persistant,
    HTTP ≠ 200) fait ÉCHOUER la transcription en le disant (`workers._transcribe_maybe_chunked` :
    `if not r.success: return r`), il ne laisse jamais tomber un morceau en silence. Les trous sont
    DANS des réponses réussies.
  - **Ce n'est pas la découpe** (10 min, 2 min, 30 s : même résultat), **ni un filtre de parole**
    côté serveur : le VAD Silero ne garde que 2 s de ces 10 min (parole lointaine), Albert en couvre
    258 s.
  - **C'est le décodage par fenêtres de 30 s** : au plus UN segment par fenêtre, qui commence près de
    son début (0, 28, 60, 93, 132, 163… s) et s'arrête avant sa fin ; des fenêtres entières ne rendent
    RIEN (270-300 s : 0 mot chez Albert, 55 en local). **56 % des mots** du Whisper local (722 sur
    1 287) tombent dans ces trous. Les entretiens proches du micro (SUMM-RE, 20 min) n'ont pas ce
    défaut : Albert y couvre 92 à 99 % du temps (#1072-#1234).
  - **Aucun réglage de l'API ne l'atteint** : `temperature=0.4` et un `prompt` de contexte rendent les
    mêmes mots, au mot près, sur trois fenêtres — le serveur décode à sa façon (sans le repli en
    température ni la recherche en faisceau du local), et ses segments ne portent ni `avg_logprob` ni
    `no_speech_prob` (champs `id, start, end, text, type, speaker`) : on ne peut même pas dire
    lesquels il juge douteux.
  - **Le nivellement aggrave chez Albert** (484 → 262 mots), alors qu'il aide le local (−3,2 points) :
    à ne pas proposer devant Albert.
  - **ILaaS n'offre pas de remplaçant** : ni sa passerelle LLM (6 modèles de conversation) ni sa
    passerelle RAG (OpenGateLLM, la même qu'Albert : bge-m3, reranker, gpt-oss-120b) ne sert de
    modèle de parole, bien que la route `/audio/transcriptions` existe — listes lues avec nos clés
    le 2026-10-22.
  - Le local lui-même tombe à ~5 000 mots sur cet audio dès que le filtre de parole est gardé ou que
    DeepFilterNet débruite (#173, #176, #1049-#1051) : l'omission sur parole lointaine n'est pas
    propre à Albert — elle l'est seulement quand rien de NOTRE côté ne l'explique.
  **Décision de Fabien, éléments** : rien à corriger côté WAMA dans l'appel ; trois voies — (a)
  écarter Albert du tirage automatique pour la parole lointaine ou longue ; (b) une GARDE mesurée
  et commune à tout moteur : comparer le temps COUVERT par les segments rendus au temps ACTIF du
  signal (la sonde `speech_activity` mesure déjà l'énergie) et, sous un seuil, le dire sur la card
  et proposer le moteur local ; (c) signaler le défaut à la DINUM (mesures ci-dessus, données de
  la session dans le dossier jetable, jamais versionnées : c'est l'entretien de Fabien).
  ✅ **(b) LIVRÉE le 2026-10-22** (Fabien : « on peut faire b ») — et montrée à DEUX endroits, la
  bande des process et la face « Évaluation » (« pourquoi pas les deux ? »). Précision demandée :
  le découpage en 30 s de WAMA ne concerne que Qwen3-ASR et Canary (`max_audio_seconds`) ; Albert
  reçoit des envois de 25 min, et les fenêtres de 30 s sont celles du décodage Whisper, chez lui
  comme chez nous. Calibrage, part de la PAROLE couverte par les segments (15 cards) :

  | cards | moteur | part couverte |
  |---|---|---|
  | #724, #1048, #1070 | Whisper local sans filtre | 0,87-0,92 |
  | #1072-1075, #1233-1234 | Albert, parole proche | 0,95-1,00 |
  | #2522 | Albert, parole lointaine | 0,56 |
  | #173, #176, #1049-1051 | Whisper local avec filtre de parole ou débruitage | 0,29-0,60 |

  Seuil `COVERAGE_FLOOR = 0,75`. Le Whisper local PERD lui aussi du texte (filtre, débruitage) :
  c'est pourquoi la garde est commune plutôt qu'un sort fait à Albert — (a) devient inutile. Chaîne :
  `speech_activity.speech_coverage` (mesure) → `result_evaluation.register_check('speech_coverage')`
  → déclarée sur le process `transcribe` (`ProcessSpec.checks`) → jouée par le squelette à la fin
  du lancement (`_measure_without_reference`), sur l'audio que le process a ÉCOUTÉ
  (`AppPipeline.input_of`) → gardée sur SA ligne, jamais dans `ResultEvaluation` (mesure contre une
  vérité, matière de l'indice) → montrée par la bande (taux + « Relancer avec » le modèle LOCAL que
  tirerait l'auto, `cloud_keys=[]`, quand la sortie venait d'un distant) et par la face
  « Évaluation », même sans référence. Mesurée en lecture seule sur les cards réelles : #2522
  0,558 (signalée, Whisper Large-v3 proposé), #724 0,90, #1072 1,00. ⏳ (c) reste à faire ;
  les cards transcrites avant le 2026-10-22 ne sont mesurées qu'à leur prochaine transcription.
  ✅ **GRISÉ le 2026-10-28** (Fabien : « griser avec la vraie raison, dans le commun, et bien sûr
  ne peut plus être sélectionné automatiquement ») — au-delà de (a) : `albert:whisper-large-v3`
  reste listé au select du Transcriber, grisé « omet la parole lointaine », l'explication au
  survol, et ne sort plus du tirage automatique ; lu aux deux endroits où `backend_missing` grise
  et exclut déjà (`select_model`, `get_registry_models` → `api_model_options`), donc pour TOUT
  modèle et toute app. Vu au navigateur sur le serveur en service le même jour (compte
  `wama_evaluation`) : option grisée sous « Cloud souverain · Albert API (DINUM) », la prévision
  « Automatique » sur un Whisper local. Une card qui porte déjà Albert n'est pas refusée au lancement.
  Hypothèse de Fabien à poser à la DINUM : le saut de fenêtre de Whisper (`no_speech_threshold`)
  plutôt qu'un filtre Silero — mesuré, Silero ne garderait que 2 s des 10 min, Albert en couvre 258 s.
  ✅ **Version SYSTÈME le soir même** (Fabien : « fais la version système », puis « la mesure
  propose, l'admin valide ») : le défaut ne vit plus dans le code (`DECLARED_DEFECTS`, retiré) mais
  sur la ligne du catalogue, porté par le manifeste `model` (`quality.defect` : libellé, raison,
  source datée → `extra_info['quality_defect']`, collant au sync ; dégrisé par la révocation) — celui
  d'Albert y a été projeté par la route (`write_back_model`), corpus régénéré. Une mesure sans
  référence qui se DÉCLARE comparable d'un modèle à l'autre (`Check.compares_models`) PROPOSE le
  défaut (« Propositions à valider », `model_quality.propose_defect`) quand, sur la même entrée et
  avec les mêmes réglages, un autre modèle passe le seuil ; un administrateur valide. Gardes :
  `model_manager/tests/tests_measured_defects.py` (15 tests, contre-épreuves rouges).
  ⚠⚠ **Mesuré le jour même : aucune mesure n'est encore comparable.** Les 462 transcriptions
  passées mesurées (`manage.py measure_checks`) ont déposé six propositions FAUSSES — Whisper,
  Canary, Parakeet, Kyutai, LinTO, VibeVoice — et aucune pour Albert ; un seuil plus strict n'y
  change rien (écart de 30 points : Whisper 12 cards, Canary 36). Causes : la couverture compare
  des CATÉGORIES d'audio différentes (§4.4) et porte des biais de moteur (filtre propre à Whisper et
  Albert, segments NeMo courts, un modèle qui couvre tout l'audio vaut 100 %), et des lignes
  anciennes portent « auto » au lieu du modèle tiré. Les six propositions ont été défaites (quatre
  rejetées, Kyutai et LinTO rétablis depuis le dump de 03:30) ; `speech_coverage` ne se déclare
  pas comparable ; le mécanisme attend la catégorisation de l'entrée (**§4.4, chantier à part**).
  Le défaut d'Albert reste, validé par Fabien.
- **Niveau mesuré avant / après nivellement** (hypothèse de Fabien : « le nivellement baisse peut-être
  le niveau global, faut-il normaliser vers 0 dB ? ») : parole active −25,8 → **−20,1 dBFS**, RMS
  −27,3 → −21,8 dBFS, crête +0,4 (l'original écrête déjà) → −0,2 dBFS. Le nivellement RELÈVE le
  niveau ; une normalisation de crête n'y ajouterait que 0,2 dB. Et Whisper (local comme chez
  Albert) est peu sensible au gain global : son spectrogramme log-mel est borné à 80 dB SOUS SON
  MAXIMUM — c'est le niveau RELATIF des passages qui compte, ce que fait le nivellement. ⚠ Ce qui
  bouge en revanche : le **plancher des silences monte de 14 dB** (−50,6 → −36,6 dBFS), les silences
  gardant le gain des mots voisins. Sur #1070 les ajouts ont pourtant BAISSÉ (4 213 → 3 291) ; à
  surveiller sur un audio au fond plus bruyant.
- ✅ **Garantie posée le jour même** (demande de Fabien : « être sûr qu'on n'abaisse jamais le
  niveau global ») : le niveau de parole ne sort jamais plus bas qu'il n'est entré — une parole
  déjà forte (−12 dBFS) sortait à −20 —, puis le signal monte jusqu'à une crête de 0,98
  (`speech_leveling.level_speech`, gardes `tests_speech_leveling`, rouges sur la brique d'avant).
  Sur Bonneuil, rien ne change (aucune baisse, crête déjà à −0,2 dBFS). ⚠ Les mesures du banc
  ci-dessus ont été faites AVANT : sur un audio fort, la brique d'aujourd'hui n'est plus celle
  mesurée — Whisper étant peu sensible au gain global, l'effet attendu est nul, NON remesuré.
- ✅ **L'écoute, posée le même soir** (demande de Fabien : « se rendre compte à l'oreille ») : le
  nivellement et le débruitage sont deux PROCESS déclarés du transcriber, qui gardent leur audio
  sur la card (`ROUTE §10.6` 4.6) — l'aperçu en a une face chacun, la page de correction propose
  « Écouter : Original / Nivellement / Débruitage ». Un débruiteur absent fait échouer SA ligne au
  lieu de rendre l'audio non débruité en silence. ⚠ Pour un banc, chaque version est désormais un
  fichier de la card : les comparer à l'oreille ne demande plus de les refaire.

**Suite (2026-10-01, soir) — trois moteurs de plus, exécutables, PAS encore évalués.** LinTO FR
(NeMo), FrWhisper et Kyutai STT 1B fr/en sont intégrés par les rôles (chaîne et trous :
`PROSPECTION_PIPELINE.md §Session du 2026-10-01 (soir)`), essayés sur GPU, sélectionnables
dans une card du transcriber. Trois points qui CONDITIONNENT leur lecture, à poser avant la
campagne :
- ⚠ **Biais d'entraînement de LinTO** : sa fiche cite CFPP2000 et FLEURS parmi ses données ;
  seul SUMM-RE (déclaré « exclusivement pour l'évaluation ») le mesure sans biais. Son score CFPP
  ne se compare pas aux autres ; FLEURS-CS est bâti sur la partie TEST de FLEURS — à vérifier
  avant de retenir son score multilingue.
- **FrWhisper** : horodatage grossier (souvent un segment par fenêtre de 30 s) → son WER se lit,
  son cpWER/DER pénalise d'abord ses repères de temps.
- **Kyutai** : 345 s pour 5 min d'audio (plus lent que le temps réel), une passe ≤ 300 s.
- ⚠ Une première mesure de Kyutai avait tourné sur un audio à 16 kHz pris pour du 24 kHz
  (`decode_audio` garde la fréquence native d'un WAV) — texte lisible mais faux ; corrigé par
  `decode_audio_at`, avant toute campagne.

**Campagne (2026-10-02) — MESURÉE : aucun des trois ne bat Whisper sur les réunions.** 66 cards
du compte `wama_evaluation`, dans les lots existants (même référence que les autres moteurs),
langue « Auto », VAD auto, sans débruitage ; WER moyen par enregistrement :

| moteur | SUMM-RE (3) | SUMM-RE nivelé | FLEURS-CS fr+en (8) | FLEURS-CS nivelé |
|---|---|---|---|---|
| *rappel* Whisper large-v3 | 28,8 | 29,6 | 45,1 | 37,4 |
| *rappel* Qwen3-ASR 1.7B | 30,8 | 29,6 | 35,7 | **21,1** |
| Kyutai STT 1B fr/en | 45,4 | 49,8 | 40,2 | **27,5** |
| LinTO FR | 43,7 | 43,4 | 48,3 | 47,5 |
| FrWhisper | 58,0 | 60,7 | 63,1 | 59,0 |

- **L'écart est d'OMISSION** (réunions, sans prétraitement, rapporté aux mots de la référence) :
  omis 33,8 % LinTO / 32,8 % Kyutai / 39,8 % FrWhisper, contre 20,6 % Whisper ; mal reconnus
  9,5 / 9,2 / 16,8 %, contre 6,1 %. ⚠ Agréger en filtrant le NOM de la référence emporte aussi
  les variantes dégradées (même référence) et la réunion écartée 008a — filtrer sur l'AUDIO de
  la card (`'__' not in audio`).
- **Kyutai, nivelé, est le 2ᵉ sur l'audio multilingue** (27,5 %, derrière Qwen3-ASR 21,1 %) —
  le nivellement l'aide là comme il aide Qwen3-ASR ; sur les réunions il le dessert (45 → 50 %).
- **LinTO** : mesuré d'abord à 61 % (passes de 600 s recopiées de Parakeet le 01/10) ; il est
  entraîné sur des énoncés ≤ 30 s et OMETTAIT la moitié des mots en passe longue. Passes de 30 s
  coupées dans une pause (`39203f4`) → 43,7 %. Score SUMM-RE seul valable (CFPP/FLEURS vus).
- **Trois défauts d'INTÉGRATION trouvés par la campagne, pas par les essais** — une card isolée
  passait, la FILE tombait : (1) Kyutai après LinTO dans le même worker, « Inplace update to
  inference tensor » → génération en `inference_mode` (`8d86ae0`) ; (2) LinTO réutilisé après
  Kyutai, « illegal memory access » qui corrompt le contexte CUDA et fait tomber TOUTE la file —
  passait avec `CUDA_LAUNCH_BLOCKING=1` (course entre flux) → décodage NeMo sans graphes CUDA
  (`345ca40`) ; (3) le worker ne décharge pas en fin de card : les modèles de moteurs différents
  COHABITENT, ce que ni un smoke ni une card seule ne montrent — et FrWhisper comme Kyutai
  RECHARGEAIENT leur modèle à chaque card sans libérer le précédent : la mémoire s'empilait
  jusqu'au manque (19:53 et 20:18, ~19 Go alloués par PyTorch ; relevé par une autre instance,
  vérifié au journal) → `load()` réutilise un modèle déjà chargé, comme NeMo. ⭐ *Un essai par modèle ne dit
  rien d'une file de modèles différents : seule une campagne mélangée l'éprouve.*
- Non mesuré : CFPP (LinTO biaisé, et les entretiens longs coûtent ~1 h de GPU par card Kyutai).

#### 🔄 Rapports d'évaluation GÉNÉRÉS — à construire sur l'exemple de la transcription (demande de Fabien, 2026-10-03) — *celui des détecteurs de l'Anonymizer est généré depuis `ResultEvaluation` (`scripts/reports/build_anonymizer_report.py`, 2026-10-11) ; celui de la transcription reste une graine recopiée (`build_transcription_report.py:10-12`) — statut corrigé le 2026-10-31, il disait ⏳*

Le rapport « Évaluation des moteurs de transcription » a été fait À LA MAIN du 29/09 au 02/10 :
rédigé dans Claude Docs, chiffres relevés en base par des scripts de session, puis figé en page
WAMA (`/reports/transcription/`, menu « Présentations & annexes » › Rapports). La demande : que
WAMA le **génère** à chaque campagne. C'est la SORTIE LISIBLE du tableau corpus × modèles × réglages
de P4 (ci-dessus) : une case recalculée la nuit → le rapport se régénère.

**Schémas explicatifs (2026-12-21, demande de Fabien)** — tout rapport généré dessine avec UNE grammaire,
`scripts/reports/schema_drawing.py` (vue de côté et perspective, symboles COMMUNS — une app ajoute les siens —, cotes, légende ; couleurs = jetons
`--sch-*` de `report_shell.html`, clair et sombre ; un schéma n'écrit aucune couleur). Une app déclare ses
schémas dans `scripts/reports/<app>_schemas.py` (`SCHEMAS`, chacun avec ce qu'il explique) ; leurs nombres
se calculent. Premier adopteur : le rapport du cam_analyzer (`CAM_ANALYZER_CHAINE_TRAITEMENT.md`, « Les
schémas explicatifs ») ; garde `wama/common/tests/tests_app_about.ReportSchemasTest`.

**Ce qui existe et se réutilise (ne pas réécrire)** :
| brique | ce qu'elle apporte |
|---|---|
| `result_evaluation` (`ResultEvaluation`, `batch_evaluation`, configurations `config_params`) | les mesures par card, rangées par modèle et par configuration, à l'échelle d'UN lot |
| `asr_eval_corpus` (`--user wama_evaluation`, un lot par enregistrement) | la campagne elle-même ; son `--report` donne déjà un tableau texte |
| `docs_catalog.render_markdown` | Markdown → HTML neutralisé |
| `fact_tags` (`WAMA:FAIT`) | le principe : un CHIFFRE s'injecte depuis la source, il ne se recopie pas |
| `common/reports.py::REPORTS` + `/reports/<slug>/` | le lieu de publication : un rapport s'ajoute par sa déclaration (dont les `apps` dont il parle — aucune pour un rapport TRANSVERSAL, comme le document de travail `licensing` du 2026-11-25, que seul le menu porte), le menu le liste et l'onglet « À propos » de chaque app concernée le lie avec sa date (lue dans la page) — déplacé de `wama.views` le 2026-11-03 |
| `scripts/reports/` (générateur + enveloppe de la page) | la GRAINE : rendu, graphiques HTML/CSS, enveloppe |

**Ce qui a été fait à la main, et qu'il faut transformer en briques** :
0. 🔄 **Première part GÉNÉRÉE du rapport de transcription (2026-12-28, demande de Fabien : le tableau de nature
   des erreurs)** — `scripts/reports/build_transcription_natures.py` écrit de la base deux blocs repérés de la
   page (le tableau et ses deux taux ; une mise à jour en tête : VibeVoice-ASR-HF, 26,6 % en moyenne, passe
   devant Whisper, 28,8 %) et sa date ; la graine le relance après elle. Il choisit la PREMIÈRE card aux réglages
   d'origine par moteur et par réunion, et retombe sur les chiffres publiés en octobre (28,8 / 30,8 / 37,0 %).
   Depuis le 2026-12-30 : TROIS taux (« parole claire » en plus), et Parakeet v3 dans le tableau (35,1 % en moyenne, contre
   83 à 91 % en octobre), dit en tête de page.
   ⏳ Les graphiques et les classements de la page restent ceux d'octobre.
1. **Agrégat d'une CAMPAGNE** (plusieurs lots) : moyenne par enregistrement, par corpus × modèle ×
   configuration, et décomposition omis / mal reconnus / ajoutés (`detail` des mesures). N'existe
   qu'à l'échelle d'un lot (`batch_evaluation`) → `campaign_evaluation(surface, lots)` dans
   `result_evaluation`, mêmes configurations. ⚠ Piège vécu : filtrer par NOM de référence emporte les
   variantes dégradées (même référence) et l'enregistrement écarté (008a) — filtrer par l'AUDIO.
2. **Rapport sans réseau** : `asr_eval_corpus --report` replanifie le corpus sur Hugging Face avant
   de lire la base (échec le 02/10, proxy en 503) → le rapport ne lit QUE la base.
3. **Graphiques** : aucune bibliothèque de graphiques n'est vendorisée ; ceux du rapport sont dessinés
   en HTML/CSS (étendue + moyenne, barres groupées, barres par condition, lisibles sur téléphone et en
   thème sombre) → une brique COMMUNE de graphiques (gabarits partiels), pas un dessin par rapport.
4. **Texte** : résumé, « quel réglage choisir », limites — écrit par Claude. Génération : par la
   chaîne LLM de WAMA, chiffres injectés mécaniquement (jamais écrits par le modèle), relecture
   humaine avant publication — même geste que « Valider » des propositions de modèle.
5. **Publication** : aujourd'hui `REPORTS` est un dict dans le code ; un rapport GÉNÉRÉ doit se déclarer
   sans éditer le code (enregistrement en base ou manifeste), daté, versionné, l'ancien gardé.
6. **Déclenchement** : à la fin d'une campagne, puis par la nocturne de P4 (cases périmées seules).
   🔄 *Premier rapport qui se COMPLÈTE au fil des mesures, le 2026-12-24 (Fabien : « un rapport du
   même type qui se complète au fur et à mesure des traductions »)* : « Évaluation des modèles de
   traduction » (`REPORTS['translation']`, `scripts/reports/build_translation_report.py`), généré
   depuis les notes rangées comme celui de l'Anonymizer. Un rapport DÉCLARE l'échelle qu'il lit
   (`reads`) et son générateur (`builder`) ; le banc le régénère après chaque mesure rangée de cette
   échelle (`reports.rebuild_reports_reading`), jamais sous le lanceur de tests (la page vit dans
   l'arbre du code). La note de traduction se range PAIRE PAR PAIRE (`bench._merged_translation_line`) :
   le rapport montre « en attente » pour ce qui reste. Gardes : `tests_app_about.ReportsStateWhatTheyEvaluateTest`
   (`test_a_report_that_reads_a_scale_is_rebuilt_by_its_declared_builder`),
   `tests_bench_boxes.TranslationBenchTest.test_a_recorded_note_is_completed_pair_by_pair`.
   ⏳ Les autres rapports générés (Anonymizer) ne déclarent pas encore `reads`.

**Où vivent les rapports** : pour l'instant une catégorie « Rapports » dans le menu « Présentations &
annexes » de l'accueil (2026-10-03), et depuis le 2026-11-03 (demande de Fabien) une ligne
« Rapports » dans l'onglet « À propos » de l'app dont ils parlent — c'est là que se pose la question
« pourquoi ce moteur ? ». ✅ Et depuis le 2026-11-05 (demande de Fabien : « le modèle, de même
qu'il porte une note d'évaluation interne, devrait faire le lien avec le rapport d'évaluation qui
le contient ») depuis CHAQUE modèle évalué : un rapport DIT dans sa page ce qu'il évalue, comme il
y dit sa date — `{clé de modèle: [échelle interne]}`, écrit par son générateur
(`shell_page.fill_shell(evaluations=)` ; celui de l'Anonymizer le tire de ses mesures, la graine de
la transcription le recopie comme ses graphiques) et lu par `common/reports.reports_evaluating`.
Chaque échelle de la « Mesure interne » du model manager mène au rapport qui la présente, la ligne
du modèle dans « Modèles et publications » aussi, et l'assistant le lit (`get_ai_model`,
`internal_quality[].reports`). Gardes : `tests_app_about.ReportsStateWhatTheyEvaluateTest` (ce que
le générateur écrit est ce que WAMA lit ; les modèles cités sont au catalogue, les échelles
internes), `ModelsAndPublicationsLinkTheirReportTest`, `tests_internal_quality.EachScaleLeadsToItsReportTest`
(une échelle que le rapport ne présente pas n'est pas liée). Quand ils seront générés et nombreux, une page dédiée qui les
liste depuis la même déclaration (filtre par domaine, date, modèle), le menu ne gardant que les
derniers — décision à prendre à ce moment-là, pas avant.

---

## 10. LE SYSTÈME DE MESURE DE WAMA — inventaire de TOUT l'existant, cible, préparation (exploration du 2026-11-18, rien d'implémenté)

*(relevé du 2026-12-26 : construit depuis le 19/12 (§10.13, M1 à M9, `6ba059de8`) ; ce titre date
l'exploration.)*

> **Recadrage de Fabien (2026-11-18)** : *« on est en train de créer un outil de mesure STANDARD dans
> WAMA, par adoption progressive par les applications, pas juste un outil de mesure dans le
> Transcriber. […] Tant que l'évaluation / la mesure interne n'est pas éprouvée, on ne change rien au
> tirage des modèles via le curseur rapide/qualité. On ne réinvente rien, on ne casse rien, on ne
> perd rien. […] On identifie clairement les différentes mesures d'évaluation que l'on peut intégrer
> dans WAMA à travers tous les mondes et toutes les apps. On ne met pas en place un pansement. Le
> transcriber n'est qu'un cas particulier. […] On déclare au manifeste les mesures que l'on souhaite
> dans les apps dès leur création, on planifie les mesures dans le planifieur déjà existant, on
> ajoute simplement les mesures dans les tests nocturnes/week-end. Mais on va aussi devoir tenir
> compte de la charge et de l'occupation. Les tests sont déjà extrêmement longs. Pour le moment, on
> prépare le terrain, on mesure ce qui est fiable, stable, intégrable sans faire déborder les tests.
> […] On ne va rien implémenter. Ce n'est pas mature. »*
>
> Ce paragraphe est l'ÉTAT DES LIEUX qui précède toute conception. Il a été établi en lisant le code
> des trois mondes (`wama/`, `wama_lab/`, `wama_data/`), chaque affirmation sondée à sa ligne le
> jour même. ⚠ Il corrige une proposition de la même session (une « marche 1 » qui touchait au
> tirage et partait du transcriber) : voir 10.6.

> **État d'ENSEMBLE au 2026-12-24** (relevé à la demande de Fabien : *« où en est-on des lots
> d'évaluation ? […] un système d'évaluation complet, universel, uniforme et aligné dans tout WAMA,
> qui serait aussi une base pour de l'entraînement ou du finetuning de modèles plus tard, voire de
> machine learning dans le monde Data. […] Est-ce que le plan prévu est complet et parfaitement
> identifié ? »*). Ce tableau RÉSUME les blocs cités, qui font foi, et ne les recopie pas.
>
> | pièce | où elle est écrite | état | ce qui en reste |
> |---|---|---|---|
> | la MESURE par tâche (contrat, entrée d'un modèle, installation / nuit / bouton / assistant, ETA, usage, dominé → retrait, indice des notes tierces) | §10.13, M1 à M9 | ✅ M1-M6, M8, M9 ; 🔄 M7 (code : une note rangée) — relu au §10.14 le 2026-12-27 | cases périmées, la supervision (④ T4), les restes de M5 et de M8 |
> | le PLAN D'ESSAIS d'une card (plusieurs valeurs → variations → fusion → meilleure version mesurée) | §10.12 et §10.12.1, bloc « Construit le 2026-12-21 » ; exécution : `ROUTE §10.6` 4.5, marche 7 | ✅ Transcriber et Anonymizer | forme d'une card selon son rôle (livrable 5, partie 2) ; générateur, jumelles, outil de l'assistant (livrable 6) ; le script de conversion des lots existants (`align_variation_lots`, non écrit) ; le Reader (la Seconde lecture y est toujours, `reader/params.py:238`) ; la refusion du Composer ; l'accord MOT À MOT et les alternatives au clic ; le tirage d'un lot de comparaison (« Mise en concurrence ») |
> | l'ORDONNANCEUR de lot | `ROUTE §10.6` 4.5, « Où en est l'ordonnanceur » | ✅ marches 1-5, 🔄 7 | préalable ⑦ (⑧ fait le 2026-12-24), marches 6, 8, 9 |
> | la mesure portée par le PRODUCTEUR, réunie par l'app (décision du 2026-11-19, §10.8) | §10.8 ; construite en §10.13, M1 à M3 (2026-12-19) | ✅ par la TÂCHE | `common/catalog/measures.py:5-8` : une mesure est attachée à une tâche, jamais à une app. Un ensemble de mesure prend la tâche de son protocole ou de ses modèles (`:226-232`, `:312-314`) ; un modèle y entre par toute tâche qu'il exerce (`entry_task`, `:175-184`) ; l'app ne déclare rien, son menu de modèle qui propose la tâche suffit (`field_for_task`, `:347-353`). Le tirage lit ces notes par modèle, quelle que soit l'app (`model_selector._internal_values`). Mesuré le 2026-12-24, en lecture seule : 29 ensembles pour 8 tâches — transcription 19 lots (12 modèles), détection 2 bancs (26), agrandissement 2 (7), profondeur 2 (2), lecture de documents 1 (6), débruitage 1 (3), traduction 1 (2), code 1 (1). ⏳ Restes : la voie LOT (la card porte sa référence) n'a qu'une surface (`evaluable_surfaces()` rend le seul Transcriber) et sa lecture de référence reste une déclaration d'app (`EvaluationSpec`, table du §10.8) ; les capacités plus fines que la tâche (locuteurs, horodatage) n'ouvrent pas encore une mesure ; les autres tâches n'ont aucun ensemble |
> | les mondes Lab et Data | §10.2 (inventaire) ; §10.11 (décision du 2026-11-29 : le contrat commun absorbe l'`INDICATOR`) | 🔄 | leurs mesures SONT déclarées, au catalogue des fonctions : catégorie `INDICATOR` et facette estimateur (`wama_lab/cam_analyzer/function_specs.py`, 9 mentions ; `wama_data/functions/`, 16 dans 6 fichiers — placement, géométrie, accord de deux codages). ⏳ Reste, d'après §10.2 et §10.9 Q3 bis (non remesuré ce jour) : leurs valeurs restent dans le résumé de session, sans être rangées comme les mesures de modèles ; le raccord décidé le 29/11 n'est pas construit |
> | la base pour l'ENTRAÎNEMENT et le finetuning | `WAMA_APPRENTISSAGE.md` §2-§3 (cadre : WAMA déclare, déclenche, réingère) ; §8bis à §8quater (les jeux) | 🔄 côté jeux | ✅ le registre des jeux (kind `dataset`, §8quater) : rôle de chaque découpage (entraînement ou évaluation), modèles qui ont vu le jeu (`trained_models`), fuites entre découpages et entre jeux contrôlées chaque nuit, avertissement du banc ; ✅ un ensemble de mesure nomme son jeu (`measures.dataset_of_reference`, `:115-128`). ⏳ A2, A3, A4 tels que §3 les écrit (non relus au code ce jour) ; le déclenchement d'un entraînement et « un lot d'évaluation devient un jeu d'entraînement » n'ont pas de marche écrite |
> | l'apprentissage du monde Data | `WAMA_DATA_WORLD §13` (plan d'expérience `axes[]`, ✅) ; `WAMA_APPRENTISSAGE §5` | 🔄 | le plan d'essais d'une card et le plan d'expérience sont le MÊME type par décision (D-a du 2026-12-08, le mot `factor`, §10.12.1) ; les calculs communs vivent déjà dans `wama_data/functions` et sont lus par le tirage et par la fusion (`uncertainty.paired_rate_difference`, `fusion/versions`). ⏳ Non relu au code ce jour : le plan d'essais d'une card rangé comme les `axes[]` d'un jeu |
>
> **Lecture** : chaque pièce a son domicile. Les trois plans (mesure par tâche, plan d'essais,
> ordonnanceur) ont été écrits à trois dates ; ce qui les relie existe déjà en partie — la mesure
> suit la tâche du modèle et le tirage la lit dans toute app. ⏳ Ce qui manque pour que le plan soit
> UN : (1) qu'un lot avec référence soit le même objet dans toute app (aujourd'hui le Transcriber
> seul, les autres tâches passent par le banc) ; (2) le raccord des mesures du Lab et de Data ;
> (3) les marches qui mènent d'une évaluation à un entraînement. Ordre à décider par Fabien.
>
> ⚠ *Corrigé le 2026-12-24 au soir (Fabien : « tu as juste survolé les consignations […] c'est
> construit depuis longtemps et la cascade l'utilise »)* : la première version de ce tableau, écrite
> le matin, disait « non construit » pour la règle du producteur, « aucune mesure déclarée » pour le
> Lab et Data, et « `trained_from` absent du code » pour l'entraînement. Les trois étaient conclus de
> recherches par motif trop étroites (`register_evaluation(`, un nom de champ), sans ouvrir
> `common/catalog/measures.py`, le catalogue des fonctions ni le registre des jeux.

### 10.1 Garde de la démarche — ce qui ne bouge PAS

- **Le tirage** (`model_selector._quality_ladder`, curseur rapide/qualité) reste tel qu'il est tant
  que la mesure n'est pas éprouvée. En particulier la règle « une échelle interne comparable ou
  l'étage s'abstient » (`model_selector.py:225`) n'est PAS remplacée par l'échelle principale et la
  dominance décidées le 2026-11-12 (§0) : ce remplacement viendra quand la mesure le justifiera.
- **Rien n'est retiré** de ce qui mesure déjà (10.2) ; tout ce qui sera construit l'adoptera.
- **Pas de plateforme d'évaluation tierce** — `ROADMAP §16.5` (« Outils d'éval… sur-dimensionnés.
  WAMA a déjà l'équivalent. NE PAS bâtir de plateforme d'éval ») : le système se compose des briques
  existantes, il ne les double pas.

### 10.2 Ce qui MESURE déjà, dans les trois mondes (relevé du 2026-11-18)

Le transcriber n'est qu'UN adoptant. Le relevé, par famille de mesure (où la valeur vit, qui la lit) :

| famille | mécanisme existant | monde / adoptants | où vit la valeur · qui la lit |
|---|---|---|---|
| **qualité contre une référence** | `result_evaluation` (`EvaluationSpec`, `evaluate`, `batch_evaluation`) + table `ResultEvaluation` ; métriques `text_metrics` (WER, CER), `diarization_metrics` (cpWER, DER) | Médias : transcriber seul | `ResultEvaluation` → `internal_quality.internal_scores` (calculé à la lecture) → sélecteur, model manager, rapports |
| | `bench --record` : taux manqué par contenant, rappel/précision sur vraies boîtes (WIDER FACE), LPIPS par construction (DIV2K) — `bench.py:369`, `:594`, `:771` | substrat (model_manager) ; anonymizer en tire son ensemble (`model_coverage.measured_recalls` depuis le 2026-12-23, par la cascade commune, la classe comme famille ; avant : `measured_miss_rates`, R319) | `ResultEvaluation` (app `model_manager`, objets `DetectionBench*`/`UpscaleBench`) |
| | `cam_analyzer/utils/calibration.py::evaluate_homography` (erreur de reprojection sur points de contrôle) ; `placement_metrics.static_range_ratios` / `range_bias_curve` (distance mesurée ÷ distance vraie) | Lab, Data | retour de fonction ; `results_summary['range_bias']` |
| | `wama_data/functions/temporal/coding.py::coding_agreement` (deux codages : humain/humain ou humain/modèle) ; `ego_rotation.yaw_disagreement` (lacet visuel ↔ cap GPS) | Data | trame typée, fonction du catalogue |
| **sans référence** (la sortie seule) | registre `Check` + `ProcessSpec.checks` (`process_pipeline.py:342`), `run_checks`, rejoué sur l'existant par `manage.py measure_checks` ; une mesure : `speech_coverage` | Médias : transcriber (et sa jumelle) | ligne du process (`output_summary['checks']`) → `propose_defect` |
| | cohérence par LLM (`llm_utils.verify_text_coherence` — tout le texte, propositions passage par passage depuis le 2026-12-04) | transcriber, describer | `coherence_score` (`transcriber/models.py:147`, `describer/models.py:160`), gravité par segment → heatmap |
| | sondes de garde : VAD qui rejette la parole (`speech_activity.vad_rejects_speech`), mots posés sur du silence (`acoustic_alignment.doubt_words_over_silence`), boucle d'OCR (`ocr_base.trim_repetition`), paroles mal entendues (`composer/utils/lyrics.enough_heard`), faits sans source de l'assistant (`source_facts.unsourced_facts`) | transcriber, avatarizer, reader, composer, assistant | décision immédiate (rien de gardé) ou notice de card |
| | indicateurs de placement du Cam Analyzer (`placement_metrics` : dispersion des objets fixes, cohérence de caméra, continuité des pistes, écarts par caméra) et rapports A/B (`lane_map_matching`, `shuttle_filter`, profondeur, résidus) — fonctions de catégorie `INDICATOR` (`cam_analyzer/function_specs.py:217`, étiquettes `ab-metric`, `no-ground-truth`) | Lab, Data | `AnalysisSession.results_summary` ; console ; aucune interface |
| | qualité de signal du Face Analyzer (SNR → confiance, `rppg.py`, `respiration.py`) | Lab | JSON par trame |
| **accord entre modèles / sources (convergence)** | `divergence` (M1) ; `batch_agreement` (M6, médiane des désaccords deux à deux) ; `detections.support` (M2) | transcriber (accord à l'affichage de la file, `batch_common.py:498`) ; support : un rapport seul (`build_anonymizer_report.py:283`) | cache / rien |
| | `placement_metrics.camera_pair_agreement` (accord des caméras) ; désaccord profondeur ↔ sténopé ↔ homographie (`depth_estimator`) | Lab, Data | `results_summary['camera_agreement']` → `offset_pitch_search` |
| | verdict multi-agents sur un candidat de la prospection (`assess_models`, consensus et taux d'accord) | substrat | `AIModel.confidence` |
| **stabilité sur passes répétées** (M9) | `llm_gateway_check --repeat` (taux d'appels d'outils sur N essais, « instable ») — **seul** mécanisme | substrat (fournisseurs LLM) | console |
| | fait DÉCLARÉ `reproducible` d'un moteur (`backends/base.py:824` ; Kokoro, YuE) ; réglages de tirage communs (`param_schema.sampling_of`) | Médias | fiche du modèle ; rien ne le mesure |
| **coût** | `ModelRuntimeStat` (durées apprises, `eta_estimator.record_run`, écrit par le squelette de toutes les apps, le banc, l'imager, le Cam Analyzer, l'assistant) ; VRAM mesurée (`extra_info['vram_measured']`) ; `ProcessRun.duration_s` ; usage des outils de l'assistant (`tool_trace`) | tous les mondes | ETA, sélecteur, page des apps |
| **usage humain** | `RunOutcome` (gestes) ; corrections du transcriber (`corrected_segments_json`) | toutes les apps (squelette, middleware) | journal, mémoire, calendrier ; agrégat par modèle non lu |
| **confiance du moteur** (par élément) | ASR (`avg_logprob`, probabilité par mot), détection (`conf`), OCR docTR (`conf`), segmentation de route, langue parlée, fin de tour | transcriber, anonymizer, reader, Cam Analyzer, assistant | champs d'élément, heatmap, portes |
| juge LLM (M5) | `qc.assess_output_quality` — **aucun appelant** | — | — |

**Ce que le relevé dit de l'ensemble** :
1. La mesure est ÉPARPILLÉE : quatre lieux de valeur (`ResultEvaluation`, ligne de process,
   `results_summary` du Lab, champs d'élément), sans forme commune. Seule `ResultEvaluation` alimente
   un indice de modèle.
2. **Deux formes de déclaration d'une mesure qui s'ignorent** : celle des Médias (`EvaluationSpec`,
   `ProcessSpec.checks`) et celle du catalogue des fonctions (`FunctionCategory.INDICATOR` + la
   facette estimateur de `PortSpec` — `estimates`, `uncertainty`, `derived_from`,
   `function_catalog.py:70-121` —, adoptée par le Lab et le monde Data). La règle des mondes
   (`AGENTS.md`) veut qu'un mécanisme commun ne dépende d'aucun monde : la mesure standard devra
   couvrir les deux sans en faire dépendre un de l'autre.
3. **Rien ne mesure la stabilité d'un modèle sur un même élément** (M9) ; la seule répétition mesurée
   est celle des appels d'outils des LLM.
4. **La convergence n'est rangée nulle part** hors d'un affichage (M6) ou d'un résumé de session (Lab).
5. Nombre d'apps sans aucune mesure de qualité de leur résultat : synthesizer, enhancer (hors banc),
   converter, imager (coût seul).

### 10.3 Où une mesure se DÉCLARE aujourd'hui — et ce qui manque pour « déclarer au manifeste dès la création »

- **Manifeste `app`** : AUCUN champ de mesure (ni dans `builtin/app.py`, ni dans
  `WAMA_MANIFEST_SPEC §3`, ni réservé dans `WAMA_APP_CONVENTIONS`). Seules les capacités de RÉSULTAT
  existent (`has_reference_result`, `has_result_import` → ports `reference_result` / `work_result`,
  `app_registry.py:588-589`), déclarées par le seul transcriber.
- **`EvaluationSpec` est du CODE** (`register_evaluation` dans `apps.py:ready()`), avec un vocabulaire
  de métriques fermé (`wer|cer|cpwer|der`) ; le générateur d'apps ne l'émet pas. Mesuré : la jumelle
  `transcriber_01` a perdu sa déclaration d'évaluation (elle ne vit plus que dans son témoin
  `apps.py.temoin`) tout en gardant `checks=('speech_coverage',)`, que le générateur émet
  (`function_specs_gen`, depuis le nœud `process.checks` du manifeste `pipeline`). **Trou du
  générateur**, la preuve que « déclaré dès la création » n'est vrai aujourd'hui que pour les
  mesures sans référence.
- **Manifeste `pipeline`** : `process.checks` sur un nœud — la seule déclaration de mesure qui passe
  déjà par un manifeste.
- **Manifeste `function`** : `INDICATOR` + facette estimateur (Lab, Data).
- **Manifeste `dataset`** : plan d'expérience `axes[]` validé ; `task`, `splits`, provenance
  réel/synthétique (A2), catégorie : non validés — l'intention de les porter est écrite
  (`WAMA_APPRENTISSAGE.md` §8bis, proposition DATASETS, point 2 : « identité, licence, tâche,
  classes, splits, comptes, format, provenance »). Les références du banc (WIDER FACE, DIV2K) ne sont
  que des `reference.json` sous la racine des jeux, sans manifeste.
- **Manifeste `model`** : `quality.defect` seulement ; les faits mesurés en sont exclus exprès.
- **Registres** : aucun registre de mesures dans `registries_builtin` (dix-neuf clés ; vingt au
  2026-11-26, `tracks` ajouté le 24/11 — toujours aucun de mesures ni de jeux) ; trois
  dictionnaires hors registre (`result_evaluation._REGISTRY`, `CHECKS`, contrat `quality-metric`).
- **Intention de la vision** (`WAMA_VISION_COMPLET §10.3`) : *« chaque capacité déclarée référence
  son jeu de test interne et ses métriques ; la veille ne propose un remplacement qu'avec un delta
  mesuré ; les tests nocturnes tirent ces jeux »* — c'est exactement la cible énoncée par Fabien.

### 10.4 Où une mesure se PLANIFIE — le planifieur et les campagnes existants, et leur charge

- **Deux planifieurs, aucun à créer** : le battement fixe de l'instance (`CELERY_BEAT_SCHEDULE`,
  `settings.py`, avec la réservation de créneau `calendar.BEAT_WINDOWS`, `calendar.py:78`, gardée par
  `tests_calendar`) ; et le planifieur des utilisateurs, « Programmer… » (`ScheduledAction`,
  `common/models.py:1719`, placement `auto | asap | off_peak | manual` par `scheduled_actions.place`,
  `:270`, qui refuse un créneau réservé et envoie aux heures creuses mesurées toute tâche de 30 min ou
  plus ; distribué chaque minute par `dispatch-scheduled-actions`, `settings.py:997`). Il n'admet
  aujourd'hui que les outils `start_*` d'une card.
- **Les campagnes de tests** : registre de scénarios (`nightly_tests.register`, `:145`, inscrits par
  `add_registrar` depuis le `apps.py` de chaque app), étapes `wired | ui | consistency | suite |
  model_loaded | output`, cadence quotidienne (lun.–sam. 04:30) ou hebdomadaire (dim. 04:30,
  `settings.py:1144`, `:1150`) ; **un scénario qui déclare de la VRAM devient hebdomadaire de lui-même**
  (`scenario_cadence`, `:216`). **Aucun scénario ne mesure un modèle aujourd'hui** (le banc,
  `asr_eval_corpus`, `divergence_asr` ne sont que des commandes à la main).
- **La charge, mesurée** (`WAMA_VERIFICATION §11`, 2026-11-10) : campagne quotidienne 147 min (99 %
  d'interface) ; hebdomadaire 247 min ; la suite du commun dépasse son plafond (`nightly_suite.TIMEOUT_S`
  = 2400 s) et ne rend plus de verdict depuis le 26/10 (quatre dimanches au 15/11) ; le `timeout_s`
  d'un scénario n'est pas appliqué (`nightly_tests`, TODO). Les créneaux réservés se mesurent (médiane
  des campagnes complètes × 1,25) ; seul 05:00–08:00 est sans activité d'utilisateur. Le délai de
  visibilité du courtier est de 6 h. **Ajouter une mesure GPU au dimanche aujourd'hui rallonge une
  campagne qui déborde déjà.**
- **La priorité** existe : `resource_governor.TIER_VALUES` (« basse » = 9), déjà donnée aux
  campagnes nocturnes et aux passes de fond ; elle réordonne la file, elle ne préempte pas.

### 10.5 La cible, telle qu'elle se dessine — À EXPLORER, rien de décidé

1. **Une mesure STANDARD de WAMA**, commune aux trois mondes, adoptée app par app : une mesure se
   déclare (famille, sens, unité, agrégation, ce qu'elle lit, sur quoi elle se compare), une app ou
   une fonction l'adopte par sa déclaration, la valeur se range au même endroit selon sa famille.
   Familles déjà nommées au §0 (qualité, coût, caractérisation) et au §2 (M1–M10) : **qualité contre
   référence**, **sans référence**, **accord / convergence**, **caractérisation** (répétabilité,
   reproductibilité), **coût**, **usage**, **confiance du moteur**.
2. ~~**Déclarée au manifeste dès la création** : un champ du manifeste `app` (et du nœud de
   `pipeline`, où `checks` existe déjà), émis par le générateur — ce qui ferme le trou de la jumelle.~~
   *Remplacé le 2026-11-19 par la décision de Fabien (10.8) : la capacité de mesure est portée par
   le PRODUCTEUR — modèle, fonction ou process —, l'app en fait l'union, son manifeste n'en porte
   rien.* Le vocabulaire du catalogue des fonctions (`INDICATOR`, facette estimateur) est la forme
   existante côté Lab et Data : la forme standard doit l'absorber ou s'y raccorder, pas le doubler.
3. **Planifiée par l'existant** : un scénario de campagne inscrit par l'app (cadence dérivée, VRAM
   déclarée), créneau mesuré par le calendrier, priorité « basse » ; les corpus en manifestes
   `dataset`. La « mesure d'entrée » d'un modèle neuf (P4) en est un cas, pas un mécanisme à part.
4. **Bornée par la charge** : chaque mesure déclare son coût, et une campagne ne l'admet que si son
   créneau le permet. On commence par ce qui ne coûte presque rien.
5. **Le tirage ne lit une mesure qu'une fois ÉPROUVÉE** (stable sur ses répétitions, intervalle de
   confiance, calibrée là où une référence existe).

**Premier tri de ce qui est « fiable, stable, intégrable » sans faire déborder les campagnes** (à
confirmer par une mesure de durée, rien n'est lancé) :
- *sans GPU, sur des résultats déjà produits* : rejouer les `checks` (`measure_checks`), l'accord des
  moteurs des lots existants (`batch_agreement`), `coding_agreement`, les indicateurs de placement
  déjà calculés dans les sessions du Cam Analyzer, l'agrégat des `RunOutcome` par modèle ;
- *GPU, coûteux, hebdomadaire au mieux et seulement après que la suite du commun a retrouvé son
  verdict* : `asr_eval_corpus`, `bench` (vraies boîtes, LPIPS), et toute répétition (M9).

### 10.6 Ce que la session a corrigé dans sa propre proposition, et l'avis du concile

⚠ *Précision du 2026-11-19* : cet avis porte sur la proposition corrigée du MATIN, soumise AVANT le
recadrage de Fabien et avant les trois inventaires de 10.2–10.4. Il n'a vu ni le Lab et le monde
Data, ni le planificateur, ni la charge, ni la règle du producteur (10.8). Le concile est relancé sur
le §10 complet (10.9).
Proposition du matin (même session), revérifiée au code puis soumise au concile de WAMA (quatre avis :
Albert gemma-4-31b, ILaaS gemma-4-31b, ILaaS qwen-3.8-27b, Albert deepseek-v4-flash coupé ; relecture
croisée ; décideur Albert qwen3-coder-30b ; 897 s). Ses défauts, trouvés à la revérification :
- elle partait du transcriber et voulait changer le tirage d'abord (« marche 2 : principale et
  dominance dans le sélecteur ») — contraire au 10.1 ;
- un registre « tâche → échelles » à côté de `TASK_CONTRACTS` (le contrat des backends) alors que la
  déclaration « tâche → échelles ordonnées » existe pour les bancs tiers
  (`benchmark_sync.TASK_TO_BENCH_CATEGORY`) ;
- un « registre commun des mesures » neuf, alors que trois lieux les définissent déjà ;
- un bloc `evaluation` inventé dans le manifeste `dataset`, à côté de l'intention écrite (10.3) ;
- un « tableau corpus × modèles × réglages » neuf : c'est déjà des LOTS d'évaluation et l'état
  `STALE` d'une ligne de process (`process_runs.mark_stale`) ;
- « des intervalles qui se chevauchent ne classent pas » : la règle décidée est le bootstrap APPARIÉ
  de la différence (§0) ;
- la répétabilité « proposée comme un défaut » : une mesure qui contredit le fait déclaré
  `reproducible` le RÉFUTE, elle ne note pas le modèle.
Le concile (avis, pas mesure ; les agents n'ont pas lu le code) : une seule déclaration
« tâche → échelles », typée par étage ; un seul registre des métriques, qui DÉCLARE son type
d'agrégation (le bootstrap par items vaut pour un WER de corpus, pas pour une statistique d'ensemble
comme le FAD) ; la **catégorie de l'entrée** en tête (§4.4), sans laquelle la population mêle des
classements qui s'inversent ; la convergence calculée à la lecture, jamais une note ; la mesure
d'entrée seulement là où un corpus est déclaré pour la tâche. Partagés : le banc hors des apps
(absorbé par des lots ou gardé), le domicile d'une mesure de répétabilité (gardée ou recalculée).
Écartés à la lecture : un registre `ModelCharacteristic` (invention) ; « le WER interne et le WER
tiers se comparent » (faux : ni même corpus, ni même protocole) ; « le banc n'a pas de population »
(faux : ses lignes portent l'empreinte de leur référence, `bench.py:373`, `:598`, `:775`).

### 10.7 Questions ouvertes — à instruire avant toute ligne de code

1. **La forme commune d'une mesure** : quelle déclaration unique couvre la mesure d'une app média
   (`EvaluationSpec`, `checks`) ET l'indicateur d'une fonction (Lab, Data), sans faire dépendre un
   monde d'un autre (`common/catalog/`, glu inter-mondes, est le candidat naturel — à vérifier).
2. **Le champ du manifeste `app`** qui déclare les mesures voulues, et ce que le générateur en émet.
3. **Le domicile des valeurs** par famille : `ResultEvaluation` reste « contre une référence » (règle
   écrite) ; où vivent l'accord, la caractérisation, et les indicateurs du Lab qui ne sortent pas
   aujourd'hui de `results_summary` ?
4. **La charge** : comment une mesure déclare son coût, et comment une campagne l'admet sans déborder
   — sachant que la suite du commun a d'abord à retrouver son verdict (`WAMA_VERIFICATION §11`).
5. **La catégorie de l'entrée** (§4.4) : vocabulaire, domicile, lien aux corpus.
6. **Ce qui fait qu'une mesure est « éprouvée »** et peut entrer au tirage (répétabilité de la mesure
   elle-même, intervalle, calibration contre une référence).
7. **Le banc hors des apps** (détection, agrandissement) : lots d'app ou banc doté d'un état périmé.

*(2026-11-19 : les questions 1 à 3 sont reprises par 10.8, qui en tranche le principe.)*

### 10.8 Décision de Fabien (2026-11-19) — LE PRODUCTEUR PORTE SA CAPACITÉ DE MESURE, l'app en fait l'union

> *« L'autre façon de voir les choses, c'est de faire porter les mesures possibles par les modèles
> eux-mêmes. De la même façon que les cards d'entrée font l'union des capacités d'entrée des
> modèles, la mesure d'une app ferait simplement l'union des capacités de mesure de l'ensemble des
> modèles tirés par l'application. Comme ça, on ne touche pas aux manifestes des apps et c'est plus
> cohérent. La card de lot d'évaluation portera l'union des capacités de mesure des modèles mis en
> jeu dans son lot, et saura si l'évaluation est faisable ou si un modèle du lot n'accepte pas
> l'évaluation que porte le lot. »* Puis : *« le producteur porte sa capacité de mesure, qu'il soit
> un modèle, une fonction ou un process »* ; et *« le manifeste d'une app ne porte en principe que
> la surcharge »*.

**La règle, et le patron qu'elle reprend.** C'est celui des entrées (`INPUT_MODEL_MATCHING §6.3`) :
- les entrées d'une app sont l'union des entrées de ses modèles (`app_registry.app_input_ports`,
  `:422`) ;
- les entrées d'un modèle se DÉRIVENT de sa tâche (`model_manager/models.py::TASK_DEFAULT_INPUTS`,
  `:415`), complétées de ce qu'il déclare en plus ;
- l'union dit ce qui EXISTE ; le modèle choisi dit ce qui est requis ou refusé, avec sa raison,
  jamais caché (`matches_inputs`).

Transposée à la mesure :
- **une MESURE déclare ce qu'elle lit** ; **un producteur** (modèle, fonction, process) déclare
  **ce qu'il produit**, ce qu'il fait DÉJÀ : `task`, `supports_timestamps`, `timestamp_languages`,
  `supports_diarization`, `supports_text_positions`, `classes`, `scale`, `reproducible`, `params`
  (graine, température) — `model_capabilities.CANONICAL_CAPABILITIES`, `:68-217` ; ports de sortie
  et facette estimateur d'une fonction (`function_catalog.PortSpec`) ;
- **la capacité de mesure d'un producteur se dérive** de ce croisement, par la même forme qu'une
  tâche implique ses entrées. On ne liste pas les mesures modèle par modèle, ce qui ferait des
  centaines de déclarations recopiées. Exemples :
  - WER : une transcription ;
  - cpWER, DER : une sortie qui nomme ses locuteurs ;
  - LPIPS : un agrandisseur (`scale`) ;
  - rappel sur vraies boîtes : `classes` couvre celle du jeu (`classes_couvertes`, déjà la règle du
    banc) ;
  - répétabilité à graine fixée : `seed` dans `params`, et une mesure qui contredit `reproducible`
    le RÉFUTE ;
  - accord : des producteurs de même tâche sur la même entrée ;
- **l'app mesure l'union** de ce que ses producteurs savent mesurer ; son manifeste n'en porte rien,
  sauf une SURCHARGE (la règle de ses entrées : `app_own_input_ports`, `:617`) ;
- **la card de lot d'évaluation** porte l'union pour proposer, et dit, mesure par mesure, quel
  producteur du lot ne la porte pas. ⚠ « Mesurable » n'est pas « comparable » : la comparaison exige
  toujours la même référence et la même catégorie (§4.1, §4.4).

**Point 1, vérifié au code : le port de référence N'EST PAS dérivé aujourd'hui.** Fabien s'attendait
à l'inverse (« je suis quasiment sûr que c'est déjà le cas »). Le code :
- il est ouvert par une CAPACITÉ D'APP (`app_registry.app_result_ports`, `:771-810`, docstring :
  « entrées que l'APP consomme elle-même — jamais un modèle ») ;
- cette capacité est déclarée dans `APP_CATALOG` (transcriber, `has_reference_result`, `:1849` — `:1868` au 2026-11-26) et
  exportée au manifeste (`manifests/apps/transcriber.json:17-18`) ;
- c'est la décision écrite le 2026-09-23 (`INPUT_MODEL_MATCHING §6.7` : « la seule famille
  d'entrées qu'aucun modèle ne peut déclarer »).

Sous la règle du producteur, cette raison tombe : c'est la MESURE que porte un producteur qui
consomme la référence. Le port s'ouvre donc de lui-même quand l'union contient une mesure qui en
exige une. Décision de Fabien : *« le port de référence doit être aligné et je ne vois pas de
raison qu'il ne suive pas la règle de l'union des modèles »*. ⏳ À appliquer quand la mesure se
construira. `INPUT_MODEL_MATCHING §6.7` et la docstring d'`app_result_ports` sont alors à corriger ;
ce sont des constats exacts AUJOURD'HUI.
↳ *(relevé du 2026-12-26 : la condition est remplie depuis le 19/12, la mesure est construite, mais le
port n'est toujours pas dérivé (`app_registry.py`), à faire.)*

Même lecture pour `has_result_import` (« Résultat existant ») : ce n'est pas une mesure, mais son
port est DÉJÀ déclaré ailleurs, deux fois.
- Le process `import` du transcriber l'écoute (`transcriber/function_specs.py:224`,
  `watched=('work_result',)`), et sa fonction déclare ce port d'entrée (`:129`).
- L'aligneur l'exige par sa tâche (`TASK_DEFAULT_INPUTS[ALIGNMENT]`,
  `model_manager/models.py:433` : `('work_audio', 'work_result')`).
- La capacité d'app double donc des déclarations de producteurs. À vérifier quand on y touchera,
  dans la même passe.

**Point 3, exploré au code : `EvaluationSpec` redéclare presque tout ce que le pipeline déclare
déjà.** Champ par champ (déclaration du transcriber, `transcriber/apps.py:65-172`) :

| champ d'`EvaluationSpec` | ce qui le porte DÉJÀ | verdict |
|---|---|---|
| `reference_field` (`reference_result`) | le jeton du port (`app_modes.INPUT_TYPES`), même nom que le champ de l'élément | dérivable |
| `model_key` | la ligne du process mesuré : `ProcessRun.model_key` (`common/models.py:1523` — `:1543` au 2026-11-26) — c'est déjà ce que lisent les mesures sans référence (`result_evaluation.py:456`) | dérivable |
| `segment_model_key` (le diariseur) | la ligne du process `diarize` (`function_specs.py:228`) : son `model_key` | dérivable — la mesure se range sous le process qui l'a produite |
| `config_params` (réglages qui changent le résultat) | ce que chaque réglage PÉRIME (`Param.stales`, `transcriber/params.py`) et les interrupteurs des process amont (`ProcessSpec.toggle`, `depends_on`) — réunis par `AppPipeline.watched_of` (`process_pipeline.py:513` — `:550` au 2026-11-26). La liste de l'`EvaluationSpec` en est la recopie, marquée `wama:redondance-ok` (`apps.py:165`) | doublon |
| `input_identity` (l'audio) | `AppPipeline.input_of` (`process_pipeline.py:1263` — `:1300` au 2026-11-26), déjà lu par `speech_coverage` | dérivable |
| `result_text`, `result_segments` | le résultat lisible de chaque process (`ProcessSpec.result`, `result_format`, `function_specs.py:222`, `:231`) | **PAS dérivable tel quel**, vérifié : `transcription_text` rend `transcript.text` (`transcript_documents.py:244-245`, `:311-313`), que la correction humaine ÉCRASE — `_asr_text` lit exprès les segments PRODUITS. La mesure doit lire ce que le PRODUCTEUR a rendu, pas l'état courant de l'élément. La révision fait déjà cette distinction (origine `process` / `manual`), mais elle ne garde pas un texte qui n'est pas un fichier. Question ouverte : où lire la sortie d'un producteur |
| `result_field`, `import_result` | le process `import` et son port (ci-dessus) | doublon |
| `disagreement` (M1) | c'est une MESURE (`divergence`), pas une propriété d'app | va au registre des mesures |
| `metrics`, `protocol` | la mesure elle-même | registre des mesures |
| `read_reference`, `reference_extensions`, `language` | le lecteur de documents de l'app (`transcript_documents`, le même que lit l'import) ; la langue de l'élément | reste à l'app : lire SON format est propre à elle — forme à trouver |

⇒ **La mesure s'attache au PROCESS qui produit**, c'est la règle 2. Une étape de pipeline connaît
déjà son modèle (sa ligne), ses réglages (ce qu'elle surveille), son entrée et son résultat. Il ne
reste propre à l'app que la lecture d'une référence dans son format. Le trou du générateur (la
jumelle qui a perdu `register_evaluation`) disparaît : il n'y a plus de déclaration d'app à émettre.

**Un gisement gratuit pour la répétabilité, relevé au passage.**
- Chaque résultat produit crée une révision de l'élément (`ItemRevision`, `common/models.py:1381` — `:1401` au 2026-11-26 ;
  `revisions.record_revision`, posée une fois dans le squelette de tâche). Elle garde l'origine
  (traitement, correction à la main, fichier fourni), les modèles, la photo des réglages et
  l'empreinte de chaque fichier de sortie.
- La ligne de process garde elle aussi sa photo de réglages (`process_runs.snapshot`).
- Deux révisions d'un même élément, aux mêmes réglages et au même modèle, sont donc deux passes
  RÉPÉTÉES déjà faites. Leur empreinte, identique ou non, dit le déterminisme sans aucun calcul GPU
  de plus.
- ⏳ À mesurer : combien de telles paires existent en base, et pour quelles apps. Le contenu des
  sorties n'est gardé que pour les apps qui le déclarent (`keep_outputs`, le Writer d'abord) ; la
  dispersion au-delà de « identique ou non » demande donc de les rejouer.
- ⚠ *Corrigé le 2026-11-30, mesuré en base (lecture seule)* : ce gisement est en partie FAUX. Les
  sorties d'une révision sont les champs que la glu rend dans `fields`, pas forcément le résultat.
  Le transcriber écrit son texte directement (`workers.py:764`) et ne rend que
  `{'finished_at': …}` (`workers.py:797`) : ses 204 révisions portent l'empreinte d'une DATE
  (112), plus celles de l'audio et de la référence, qui sont des entrées (84 chacune). Elles ne
  disent donc rien du déterminisme. L'empreinte réelle de la transcription va à la ligne de
  process (`output_fingerprint`, `workers.py:801`). Même défaut ailleurs, au moins pour
  `completed_at` (imager) et `output_file_size` (enhancer).

### 10.9 Concile relancé sur le §10 complet (2026-11-19)

**Le dossier.** Il est autonome : le cadre de Fabien, la règle du producteur, les relevés de 10.2 à
10.4 et de 10.8, et sept questions.

**Les agents.** Quatre avis : Albert gemma-4-31b ; ILaaS gemma-4-31b ; Albert qwen3-coder-30b ;
Albert deepseek-v4-flash, dont la réponse a été coupée. Puis une relecture croisée et un décideur,
Albert mistral-small-3.2-24b. Durée : 1 238 s.

⚠ C'est un AVIS, pas une mesure. Trois agents ont lu la doc (§10, `briques.md`, `ROADMAP §30`) ;
aucun n'a lu le code. Chaque point est confronté ci-dessous. Les ✅ sont retenus dans la proposition,
ce ne sont pas des décisions de Fabien.

| point du concile | lecture |
|---|---|
| **Q1** — la règle du producteur est juste, unanime. Elle a trois bords : une mesure de RELATION (l'accord) lit plusieurs producteurs ; une étape sans modèle produit aussi ; la VALEUR dépend du corpus | ✅ Tout est retenu. La mesure doit pouvoir déclarer qu'elle lit PLUSIEURS lignes d'étapes. L'étape sans modèle est déjà la règle 2 (le producteur peut être un process). La capacité est au producteur, la valeur au couple (producteur, population) : c'est la règle de population du §4.1, inchangée |
| **Q2** — la RÉVISION est le support de « ce que le producteur a rendu », unanime. Condition : en garder le CONTENU pour toute étape mesurable ; puis surveiller le volume | ✅ C'est la condition de faisabilité, et elle n'est pas remplie aujourd'hui : le contenu n'est gardé que pour les apps qui déclarent `keep_outputs`, et seulement s'il est un FICHIER. ~~Le texte d'une transcription n'en est pas un.~~ *(Corrigé le 2026-11-30 : exemple mal choisi. La sortie du modèle et la correction à la main du transcriber sont gardées toutes les deux, voir 10.11.)* La purge existe déjà (les `keep` dernières révisions et les publiées gardent leurs fichiers, `revisions.py:9-13`) |
| **Q3** — stocker la mesure PRIMAIRE (`ResultEvaluation` contre référence, la ligne d'étape sans référence), CALCULER à la lecture ce qui se dérive (accord, agrégats, caractérisation). Trois avis contre un | ✅ C'est le patron d'`internal_scores` (calculé à la lecture, rien d'écrit au catalogue). L'avis isolé qui voulait tout stocker n'est pas retenu |
| **Q3 bis** — les indicateurs du Lab sont des mesures SANS référence ; pas de magasin à part pour eux | ✅ Ils iraient sur la ligne de leur étape, comme les `checks` ; aujourd'hui ils restent dans `results_summary`. Aucun magasin à part n'avait été proposé : le décideur prête cette idée à tort |
| **Q4** — unir les mondes par un CONTRAT commun dans le substrat (famille, sens, unité, incertitude, agrégation, lecture, population, coût, protocole versionné). La facette estimateur (Lab, Data) et la déclaration des Médias en deviennent des adoptants. « On n'unit pas les mondes, on unit le contrat » ; les calculs ne s'unifient pas | ✅ Juste. Le domicile reste à vérifier : `common/catalog/` (la glu inter-mondes) ou un registre de plus dans `registries_builtin`, qui en compte dix-neuf sans aucun de mesures (10.3). C'est une décision de Fabien. ⚠ *Corrigé le 2026-11-26* : ce n'est pas une alternative, le patron existant fait les deux. Le catalogue des fonctions se déclare dans `common/catalog/function_catalog.py` et se montre comme registre `functions` (`registries_builtin.py:202`, nature redéclaration). Voir 10.11 |
| **Q5** — le COÛT est déclaré par la MESURE (nul, CPU ou GPU, et un temps estimé). Une campagne refuse ce qui dépasse son créneau. On commence à coût GPU nul. **D'abord, appliquer le délai des scénarios**, qui ne l'est pas (`nightly_tests`, TODO) | ✅ Le coût est sur la mesure, au registre, pas sur l'app. Le créneau mesuré et le refus existent pour la planification (`BEAT_WINDOWS`, `scheduled_actions.place`) ; l'admission scénario par scénario n'existe pas. Le délai non appliqué et la suite du commun sans verdict sont des PRÉALABLES (`WAMA_VERIFICATION §11`), pas des à-côtés |
| **Q5 bis** — ce qui est gratuit d'abord : le déterminisme par les révisions, le rejeu des `checks`, l'accord sur les lots existants, la confiance des moteurs déjà écrite, la conformité d'une sortie à sa forme déclarée | ✅ Cela recoupe le premier tri de 10.5. « Conformité de forme » est une idée de mesure sans référence de plus, à instruire |
| **Q6** — une mesure est « éprouvée » si elle est stable sur ses répétitions, CORRÉLÉE au jugement humain là où il existe, et **SENSIBLE** : elle bouge dans le bon sens quand on dégrade la sortie (deepseek) | ✅ Les trois sont retenus. Le dernier est la contre-épreuve appliquée à une métrique : il prolonge le « rapport de sensibilité » du concile du 12/11 (§0). ❌ « Sur trois jeux distincts » est un seuil inventé ; « documentée et au manifeste » n'est pas un critère d'épreuve |
| Une mesure qui RÉFUTE un fait déclaré (`reproducible`) : qui gagne ? (deepseek) | ✅ La mesure gagne, et les deux restent visibles. C'est la forme de la dérivation du moteur (un moteur déclaré, réfuté, garde sa trace) |
| MANQUE : le sort des mesures quand un élément est supprimé, ou qu'un modèle est retiré ou remplacé | ✅ C'est une vraie question, non vérifiée au code : la ligne `ResultEvaluation` vit avec son élément ; on ignore ce que la succession (`succession.py`) fait des notes d'un modèle remplacé. À instruire. *Instruit et tranché le 2026-11-26 : 10.11* |
| ❌ « Le manifeste de l'app doit porter sa capacité à lire une référence » ; et le décideur, en résumé : « commencer par déclarer les mesures dans les manifestes » | Contraire à la décision de Fabien (10.8) dans sa forme ; juste sur le fond, sur UN point : lire une référence dans SON format reste propre à l'app (10.8, dernière ligne de la table). Ce n'est pas un champ de mesure, c'est un lecteur du format de sortie de l'app. ⏳ À vérifier : il pourrait se ranger à côté de l'écrivain d'export qu'elle déclare déjà (`register_export_builder`, `transcriber/apps.py:63`), qui en est l'inverse |
| ❌ « Le port de référence par capacité d'app est une anomalie confirmée par le responsable » (un avis) | Faux. C'était une décision écrite (23/09, `INPUT_MODEL_MATCHING §6.7`), que la règle du producteur RÉVISE (10.8) |

**Ce que l'avis change à l'ordre** (proposition, à valider) :
- **Préalables**, hors du système de mesure : appliquer le délai des scénarios ; rendre son verdict à
  la suite du commun (`WAMA_VERIFICATION §11`).
- **Puis, sans GPU** :
  - le contrat commun et ses familles ;
  - le croisement lecture × production ;
  - la rétention du contenu pour les étapes mesurables ;
  - les premières mesures gratuites : déterminisme par les révisions, `checks` rejoués, accord des
    lots existants.
- **Ensuite** : le coût et l'admission dans les campagnes, et l'épreuve des mesures (stabilité,
  sensibilité, calibration).
- **En dernier** : le GPU.
- Le tirage ne bouge pas.

### 10.10 Adoptants en attente — besoins déjà exprimés, que la forme commune devra couvrir

Personne ne construit de mesure à côté de la conception (décision de Fabien : un système
universel). Les besoins se consignent ici à mesure qu'ils arrivent.

- **Composer, partitions (session du 2026-11-19, question de Fabien)** : une partition tirée des
  pistes SÉPARÉES (Demucs, puis MuScriptor par piste, puis fusion) vaut-elle mieux que celle tirée
  du MÉLANGE ? Trois besoins :
  1. **Une métrique « notes justes »** : F1 sur l'attaque et la hauteur, par instrument et globale.
     La librairie `mir_eval` est déjà déclarée par la route (`manifests/libraries/mir_eval.json`).
     Selon 10.8, elle est PORTÉE par les producteurs d'une partition : les process `parts`,
     `extract_score`, `rendered_parts` et `rendered_score` du composer.
  2. **Une RÉFÉRENCE** : un MIDI ou une partition dont on connaît les notes. C'est une médiathèque
     de sources ouvertes, préparée par la route (sources externes, manifestes `dataset`).
  3. **Deux CONFIGURATIONS d'une même entrée** comparées sur la même référence : le mélange contre
     les pistes séparées puis fusionnées. C'est le cas que `batch_evaluation` couvre déjà par ses
     configurations ; sous 10.8, la configuration se dérivera de ce que le pipeline déclare.

  Ce cas exerce trois bords à la fois : une mesure lue sur plusieurs étapes (les parties fusionnées),
  une référence d'une autre nature que le texte, et une comparaison de configurations plutôt que de
  modèles.

### 10.11 Le catalogue des jeux de test et des mesures, et le sort des mesures d'une card supprimée (2026-11-26)

> Fabien, 2026-11-26 : *« Concernant les tests, il me semble que c'était déjà prévu de les ajouter
> dans un catalogue. Peux-tu vérifier tout ce qui est déjà consigné à ce sujet ? Je pense que la
> mesure d'une card supprimée peut continuer à compter tant que c'est rattaché correctement au bon
> modèle. »* Relevé en lecture seule. Rien d'implémenté.

**Ce qui est déjà consigné.** Le mot « tests » recouvre trois objets, et chacun a déjà sa trace :

| objet | ce qui est écrit | état mesuré le 2026-11-26 |
|---|---|---|
| les **jeux de test** d'une capacité (corpus, références) | la vision : *« chaque capacité déclarée référence son jeu de test interne et ses métriques ; […] les tests nocturnes tirent ces jeux »* (`WAMA_VISION_COMPLET §10.3`) ; `ROADMAP` H2, point 5 (« jeux de test par capacité ») ; un jeu se déclare en manifeste `dataset` (`WAMA_APPRENTISSAGE §8bis`, points 2 et 4 ; ici 10.5 point 3) ; ses sources vont au registre `external_sources`, famille `corpus` (§8bis, décision du 2026-10-10) | ⏳ quatre manifestes `dataset` (`manifests/datasets/` : cfpp, fleurs-cs, summ-re, madison-simulateur). Les références du banc (WIDER FACE val) se lisent par leur NOM (`bench.benchmark_reference`, `bench.py:471`), sans manifeste. Aucune capacité ne nomme son jeu. Aucun registre de jeux dans `registries_builtin` |
| les **mesures** elles-mêmes | 10.3 (trois dictionnaires hors registre) ; 10.8, table : `disagreement`, `metrics` et `protocol` « vont au registre des mesures » ; 10.9 Q4 : un contrat commun dans le substrat | côté Lab et Data, les mesures sont DÉJÀ au catalogue des fonctions (`FunctionCategory.INDICATOR`, `function_catalog.py:22`, et la facette estimateur). Côté Médias, elles vivent hors catalogue : `result_evaluation._REGISTRY` (`:158`), `CHECKS` (`:426`), la tâche `quality-metric` du catalogue des modèles (`model_manager/models.py:166`), les protocoles du banc (`bench.PROTOCOLS`, `:827`) |
| les **tests de WAMA** (suite Django, scénarios nocturnes) | Fabien, 2026-09-19 : ni registre ni page des tests, *« c'est le résultat des tests qui importe »* (`WAMA_VERIFICATION §2`) ; les scénarios ont leur registre (`nightly_tests.register`) ; `WAMA_VERIFICATION §11.3` point 5 : les gardes « exige son absence » pourraient vivre dans UN registre | inchangé |

**Ce que cela dit du domicile (10.9 Q4).** Le catalogue est bien la route déjà écrite, et la
question « catalogue OU registre » était fausse : le patron existant fait les deux. Le catalogue
des fonctions se déclare dans `common/catalog/function_catalog.py` et se montre comme registre
(`functions`, `registries_builtin.py:202`, nature redéclaration). Proposition qui en découle :
- le contrat commun des mesures suit ce patron ;
- il absorbe l'`INDICATOR` du Lab et de Data plutôt que de le doubler (10.5 point 2) ;
- les jeux de test restent des manifestes `dataset` : une mesure ne les recopie pas, elle nomme sa
  population (règle du §4.1) ;
- le lien « capacité → son jeu de test » de la vision devient, sous la règle du producteur (10.8),
  « mesure portée par le producteur → population sur laquelle elle a été prise ».

✅ **Le registre de jeux existe depuis le 2026-12-04** (`datasets`, lu des manifestes ; `WAMA_APPRENTISSAGE.md
§8quater`) : un jeu y nomme ses bancs, et le banc avertit quand un modèle mesuré l'a vu à l'entraînement. ⏳ Une
capacité ne nomme toujours pas son jeu. Constat du 2026-11-26, gardé pour mémoire : « Rien n'est construit. Le
registre de jeux (que lit le banc, que tirent les campagnes) n'a pas de domicile décidé. » Avant d'en proposer un, relire `WAMA_DATA_WORLD §9decies` : `DATASET_SOURCES`
(`manifests/builtin/dataset.py`) est un vocabulaire de PROVENANCE gardé exprès, pas un registre de
jeux. Le rapprocher des lecteurs de données était une glose fausse de G1.

**Le sort des mesures — décision de Fabien (2026-11-26) : la mesure d'une card supprimée continue
de compter, tant qu'elle reste rattachée au bon modèle.** Vérifié au code, c'est déjà le
comportement. Il n'y a rien à changer :
- une ligne `ResultEvaluation` nomme son modèle par sa CLÉ (`model_key`, `common/models.py:1705`)
  et son élément par son nom et son identifiant (`object_type`, `object_id`, `:1698-1699`), sans
  lien de base. Supprimer la card ne la touche pas : `release_card_files` n'oublie que les lignes
  de process et les pipelines de la card (`queue_duplication.py:198`) ;
- l'indice interne la lit sans repasser par la card (`internal_quality.internal_scores`,
  `:60-78`) : elle compte ;
- « le bon modèle » est tenu par la succession. Un changement de clé (mêmes poids) emporte les
  évaluations (`succession.rekey`, `:209`, `:220`). Un remplacement par d'autres poids les laisse
  à l'ancien modèle (`supersede`, `:231`, qui n'y touche pas), et c'est juste ;
- une ligne décrit le résultat COURANT de son élément (une par élément et par métrique, `:1729`).
  Une card supprimée garde donc la mesure du dernier modèle qui l'a produite.

Deux conséquences à garder pour la construction (⏳, rien de changé) :
1. **Les mesures SANS référence partent avec la card.** Elles sont rangées sur la ligne du
   process (`run_checks` → `process_runs.annotate`, `result_evaluation.py:462`), et cette ligne
   est oubliée à la suppression (`process_runs.forget`, `process_runs.py:405-408`). Aujourd'hui,
   aucune note de modèle ne les lit : rien ne se perd pour l'indice. Le jour où elles compteront
   (Q3 : la mesure primaire sur la ligne d'étape), la même règle devra valoir pour elles :
   supprimer la card n'emporte pas la mesure.
2. **Les révisions d'une card supprimée restent en base** (`ItemRevision`) ; seule la jumelle les
   purge (`app_sandbox.py:1664`). Ce ne sont pas des mesures. Mais si leur contenu devient le
   support de la répétabilité (décision 3, Q2), il faudra dire si une révision orpheline se garde
   comme une mesure ou part avec sa card. Question ouverte, liée à la décision 3.

**Décisions encore ouvertes au 2026-11-26** : l'ordre de 10.9 (décision 1 — ses deux préalables
sont toujours ouverts : le délai d'un scénario n'est pas appliqué, `nightly_tests.py:430`, et la
suite du commun n'a rendu aucun verdict les 1ᵉʳ, 8, 15 et 22 novembre) ; la rétention du contenu
pour les étapes mesurables (décision 3) et, avec elle, les révisions orphelines.

**Au 2026-11-29, les deux préalables de la décision 1 sont levés** (revérification du jour,
`WAMA_VERIFICATION §11.3` point 1 et `§11.4`) : un scénario hors délai est SIGNALÉ, sans être
arrêté (décision de Fabien du 28/11, `e8bf73348`) ; la suite du commun se joue en cinq tranches,
et l'hebdomadaire du 29/11 a rendu les cinq verdicts (7 400 tests, au plus 1 104 s par tranche).
Restent à Fabien : valider l'ordre de 10.9 lui-même (sans GPU d'abord, puis coût et épreuve, le
GPU en dernier, le tirage intouché) ; confirmer le domicile du contrat de mesure (décision 2 :
catalogue `common/catalog/` + vue au registre, proposée en 10.11) ; la décision 3. Rien n'est
implémenté du système de mesure.

**✅ Tranché le 2026-11-29 par Fabien : décisions 1 et 2.** L'ordre de 10.9 est validé, et le
contrat de mesure vivra dans `common/catalog/`, montré comme un registre (patron du catalogue des
fonctions). Rien n'est encore implémenté.

**La décision 3, revue le 2026-11-30 contre le code et la base** (question de Fabien : « les
transcriptions sont conservées » ; « on n'a pas encore mis en place les versions de cards »).
La version du 29/11 de ce paragraphe était fausse sur trois points :
1. **Les versions de cards n'existent pas.** Seule la capture automatique existe (`ItemRevision`,
   marche 8a, depuis le 2026-09-30) : 799 lignes en base, **0 publiée**, ni historique affiché ni
   restauration (`revisions.py:7-8`). Une révision est une trace invisible, pas une version.
2. **Le transcriber garde déjà la sortie du modèle ET la correction** : `segments_json` reste
   intact, la correction vit à part (`corrected_segments_json`, `transcriber/models.py:151-155`).
   La comparaison modèle contre correction est déjà mesurée (`run_outcome.is_real_correction`,
   signal `corrige` ; `manage.py divergence_asr`). Rien n'y manque.
3. **Les révisions ne disent pas le déterminisme** (correction de 10.8 ci-dessus) : celles du
   transcriber portent l'empreinte de `finished_at`, pas du texte.

Ce qui se perd vraiment : une RELANCE réécrit `segments_json` (`workers.py:764`), donc la passe
d'avant du même modèle. Cela ne compte que pour mesurer la répétabilité, et l'empreinte gardée
à la ligne de process suffit à dire « identique ou non ». **La décision 3 est donc retirée telle
qu'elle était posée** ; il reste un défaut de construction, pas une décision : la révision doit
noter l'empreinte du RÉSULTAT (celle que la glu déclare déjà en `output_fingerprint`), pas une
date. Rangé par Fabien dans le chantier des versions de cards : `WAMA_COLLABORATION §7.2`, reste 1,
note du 2026-11-30. Les révisions d'une card supprimée en relèvent aussi, pas de la mesure.

### 10.12 🔄 Le PLAN D'ESSAIS d'une card, et l'ANALYSE de ses sorties (vision de Fabien, 2026-12-08)

*(relevé du 2026-12-26 : construit depuis le 21/12 pour le Transcriber et l'Anonymizer (`63ff644fd`,
`b27eabee1`, `076c56089`, `9a5a4b56a`), « rien de construit » ci-dessous est l'état du 08/12 ; restent
le Reader, les réglages autres que le modèle, la forme d'une card selon son rôle et la conversion des
lots.)*

> Née de la fusion des lectures du Reader (mesurée plus haut, §M6 et « Fusion des lectures par un
> modèle de vision »). Fabien : *« une card unitaire qui porte son ou ses fichiers d'entrée. Dans
> les sous-process du pipeline qui l'accepteraient, on permet à l'utilisateur de sélectionner
> différentes possibilités […]. Au lancement, le lot de tous les cas de figures sélectionnés se crée
> en sous-card de la card qui porte les fichiers d'entrée. Et un sous-process optionnel est
> déclenché pour l'analyse […] de l'ensemble des sorties des cards du lot »* ; *« seul le
> sous-process d'analyse devra être adapté à chaque application »*. Intention, rien de construit.

**Deux lots, deux natures** : le lot de REGROUPEMENT (des cards aux entrées différentes, composé par
l'utilisateur) et le PLAN D'ESSAIS (les variantes d'UNE card, mêmes entrées, nées de ses réglages).
Aujourd'hui le second se fabrique à la main sous la forme du premier (lot d'évaluation : la même
entrée dupliquée, une card par configuration — `WAMA_COLLABORATION §7.2`).

**La forme visée** :
1. un réglage d'un process DÉCLARE qu'il peut prendre PLUSIEURS valeurs dans un plan (avec ou sans
   prétraitement, ses modalités, plusieurs modèles jusqu'à tous ceux de la tâche qui acceptent
   l'entrée) — déclaré des deux côtés comme `over_time` (le réglage le permet, le process l'honore) ;
2. au lancement, le PRODUIT des valeurs choisies devient les cards DÉRIVÉES de la card source, dans
   leur lot rangé sous elle ;
3. quand toutes ont fini, un process d'ANALYSE de la source lit toutes leurs sorties et rend la
   meilleure version : l'accord établi, le trop discordant rejeté, les ALTERNATIVES plausibles
   gardées (choisies d'un clic dans l'aperçu et la page d'édition), et l'incertitude par passage —
   **vert** (accord), **orange** (désaccord tranché par le plus cohérent), **rouge** (incohérence),
   **noir** (contenu présent que rien n'a transcrit : pas faux, non transcrit) ;
4. les étapes en aval (analyse, résumé) lisent cette meilleure version ;
5. une référence posée (une version validée) MESURE chaque card du plan (M3), à côté de l'accord
   (M6) : le tirage apprend quel producteur réussit sur ce genre d'entrée.
L'analyse est la seule pièce propre à l'app : le Reader assemble par un modèle de vision qui voit la
page ; le Transcriber aligne les mots horodatés des transcriptions (vote par mot aligné sur l'audio,
méthode connue sous le nom de ROVER) — c'est la voie du VERBATIM, que la cohérence par LLM ne
servait pas (`TRANSCRIBER_CORRECTION §8.2-8.3`). Les modèles ouverts qui progressent font monter la
qualité d'autant plus que leurs progrès se combinent.

**Ce qui existe déjà, à réutiliser** (relevé le 2026-12-08) : la card source et le lot de ses
dérivées (`common/utils/derived_cards.py` : `derive_cards`, `family_lot` ; `DerivedCardMixin`) ; le
process qui compose les dérivées et la card désactivée qui en sort (`ProcessSpec.composes_derived`,
`card_activity` — la refusion du Composer) ; l'accord sans référence et la configuration par
réglages déclarés (`result_evaluation.batch_agreement`, `input_identity`, `disagreement`,
`config_params`) ; la divergence alignée (`common/services/divergence.py`, M1) ; les propositions
passage par passage, acceptées d'une frappe (`common/services/text_proposals.py`) ; le vocabulaire du
plan d'expérience (`WAMA_DATA_WORLD §13` : facteurs croisés) ; la mesure rattachée à la révision.
**Ce qui manque** : (a) le réglage à plusieurs valeurs d'un plan (`multiselect` existe comme TYPE,
pas comme plan) ; (b) dériver par CONFIGURATION, sur la même entrée (`derive_cards` dérive par
fichier produit) ; (c) un process de la source qui ATTEND la fin de ses dérivées (aujourd'hui une
dérivée ne se lance jamais seule et rien ne l'attend) ; (d) la forme commune d'un résultat d'analyse
(meilleure version + statut par passage + alternatives), lue par l'aperçu, la page d'édition et la
piste d'incertitude ; (e) l'analyse de chaque app.
✅ **Décisions de Fabien du 2026-12-08 (soir)** : (1) la « Seconde lecture » se retire — les
lectures multiples vont dans le plan ; (2) la card source porte les process UNIQUES, seuls les
process à plusieurs valeurs passent par les cards du plan ; (3) les lots d'évaluation existants se
TRANSFORMENT dans la nouvelle forme, par un script d'alignement (Transcriber compris). Et un rappel :
le lot des pistes séparées du Composer est le MÊME type de famille (la source porte l'entrée
commune), pour des PARTIES et non pour une évaluation — *« il ne faut surtout rien casser à
l'existant. On ne devine rien, on ne suppose rien, on confronte la doc au code »*.

#### 10.12.1 Plan d'implémentation — revérifié le 2026-12-08 (`/reverif`, relecteur au contexte neuf), ✅ décisions de Fabien avant toute ligne de code

*(relevé du 2026-12-26 : décisions rendues les 08 et 09/12, code livré depuis le 21/12 (`63ff644fd`).)*

> → **L'EXÉCUTION d'un lot de variations** (l'ordre, le commun joué une fois sur la source, les cycles
> de lot par modèle, la fusion, l'aval) est l'affaire de l'ORDONNANCEUR DE LOT, décidé le 2026-12-13 :
> `WAMA_APP_GENERATION_ROUTE §10.6` 4.5. ⚠ « Commun » n'y veut dire « joué une fois sur la source »
> que si les cards ont la MÊME entrée. La répétabilité (N passages du lot, gardés en versions, le
> meilleur fixé) y est décrite aussi — ✅ livrée le 2026-12-14 (marche 5).

> ⚠ **REVU le 2026-12-09** (revérification par trois lecteurs au contexte neuf, puis décision de
> Fabien : *« toute l'information est déjà contenue dans les cards elles-mêmes, donc aucun intérêt de
> stocker quoi que ce soit. Le lot porte l'information que l'on récupère simplement par relation »*).
> La marche 1 écrite plus bas recréait des chemins PARALLÈLES ; ce bloc la remplace là où ils se
> contredisent.
> - **Le plan n'a ni déclaration ni table propres.** Une variation est une card d'un LOT
>   (`WAMA_CONCEPTS:58`, `MODES_QUEUE_UX §5quater` l.715, décidé le 2026-11-23), sa valeur dans ses
>   propres champs. Le lot porte ce que ses cards partagent (`BatchSettings` — `batch_settings.py:8-9` :
>   *« régler plusieurs filles en parallèle, écouter, promouvoir la gagnante »*, décidé le 2026-08-25).
>   Ce qui varie se LIT sur les cards (`card_chips.varying_chips_for_items`, `batch_identity._varying`).
>   Les gestes iront à l'historique unique de la card (`WAMA_COLLABORATION`, décisions des 08 et
>   09/12, l.1520-1613), qui se rejoue sur l'état gardé — les cards.
> - **Retirés** (commit `91fd7b9d1` annulé) : `Param.factor`, `ProcessSpec.factors`,
>   `services/variation_plan`. Les réglages qui peuvent prendre plusieurs valeurs se DÉDUISENT : ceux
>   qui périment un process (`Param.stales`, lu par `AppPipeline.watched_of` — la source unique de
>   « ce réglage change ce résultat ») ou en sont l'interrupteur (`ProcessSpec.toggle`, que
>   `watched_of` ne compte pas), moins ceux que le modèle choisi ne lit pas (`cap_from`, mode
>   `reads`). `EvaluationSpec.config_params` (doublon, §10.8 l.2494) s'y ramènera.
> - **Abandonnés** : la table des niveaux (D-b, migration `common/0064`) et `derived_relation`
>   (migration `composer/0038`) — la relation existe : le lot pour la variation, `derived_from` pour
>   la composition.
> - ~~⏳ À trancher (1) à (4)~~ → **tranchés par Fabien le 2026-12-09 (soir)** :
>   1. la card SOURCE, celle qui porte les fichiers, joue les process d'amont communs (D-d) ;
>   2. **promouvoir** dans un lot d'essais = les réglages de la gagnante REMONTENT à la source, son
>      résultat aussi, et le lot est RETIRÉ après confirmation (aujourd'hui `batch_promote` ne fait que
>      reposer ses réglages sur le lot — à construire avec l'existant). Le réalignement d'un lot de
>      variations n'a pas de sens sur la valeur qui les distingue ; il reste offert pour le reste — la
>      valeur qui distingue une variation de sa source se traiterait comme une valeur « calculée »
>      (`batch_settings.own_settings`, l.141), que les gestes de la mère gardent par défaut ;
>   3. la meilleure version (accord, écart de k écarts-types, fusion) : rien à décider, à CONSTRUIRE
>      sur l'existant (`result_evaluation.batch_agreement` l.735, `divergence.py`, `text_proposals`) ;
>      sa péremption = la photo du process de recomposition compte les membres et leurs sorties
>      (`output_fingerprint`) ;
>   4. ~~créer les cards dès l'enregistrement~~ refusé : le lot naît au LANCEMENT ; une fille se règle
>      en l'arrêtant, puis se relance. Le volet droit continue d'appliquer à chaque changement.
> - **Deux « auto » (Fabien, 2026-12-09)** : *auto (un modèle)* = le comportement actuel ;
>   *auto (plusieurs modèles)* tire les meilleurs modèles pour l'usage (entrées, réglages) et forme au
>   lancement un lot comparatif, lu par l'accord des modèles et l'évaluation. ✅ *(relevé du 2026-12-26 :
> construit le 21/12 (`b27eabee1`, `auto_model.draw_several`), choisi au menu depuis le 23/12
> (`9a5a4b56a`).)* à construire.
> - **Le réalignement par sous-process EXISTE** (correction du même soir) : la ⚙ d'une étape est la
>   modale commune réduite à ses réglages (`wama-params.js` `scopedConfig` l.3833, `build` l.3894-3907),
>   avec le bloc « Alignement du lot » ; adopté 10/10 (`settings_modal_cycle`, `batch_views_common`,
>   conformité du 2026-12-09 03:17). ⚠ Le geste ne poste que sa portée, pas l'étape : depuis la ⚙
>   d'une étape, il repose TOUS les réglages du lot (`batch_views.batch_realign` l.1127-1143). Laissé
>   tel quel pour le moment (Fabien).
> - **Avis du concile du 2026-12-09** (forme review, 3 agents — ILaaS gemma-4-31b en remplaçant du
>   couloir Albert deepseek, ILaaS qwen-3.8-27b, Albert gemma-4-31b-it ; arbitre Albert
>   deepseek-v4-flash ; 525 s ; dossier : les décisions ci-dessus et six faits mesurés) :
>   - *Q1, combien et quels modèles pour l'auto plusieurs* : unanimes pour la DIVERSITÉ (des modèles
>     d'une même famille font des erreurs corrélées, l'accord ne dit alors rien) ; le mieux classé
>     (qwen-3.8) propose un plafond modulé par le curseur (rapide 2, qualité 4), un modèle par famille,
>     par `select_model` appelé N fois avec `exclude` (l.881, 907 — vérifié). ⚠ Son « manque » est
>     FAUX : la famille n'a pas à être ajoutée au catalogue, le MOTEUR y est déclaré
>     (`composition.runtime.engine`, lu par `backends/manager.engine_of` l.265-277) — « un par moteur »
>     se lit tel quel.
>   - *Q2, plusieurs valeurs choisies à la main* : unanimes pour **A** — d'abord l'auto plusieurs
>     modèles ; le choix manuel = dupliquer et régler, puis grouper (existe : `place_copy`,
>     `move_to_batch`). Rien à stocker entre l'enregistrement et le lancement.
>   - *Q3, relancer la source quand son lot existe* : unanimes pour RÉUTILISER les cards du lot
>     (relancer les périmées). Divergence sur la valeur de la source après le lancement : garder
>     « auto plusieurs » (2 avis : la source reste la recette du lot) ou prendre le modèle qu'elle a
>     joué (1 avis, retenu par l'arbitre : son résultat doit se rattacher à un modèle, et la promotion
>     y fait remonter un réglage défini). ⏳ **décision de Fabien attendue sur Q1 (plafond) et Q3.**
> - ✅ **Décisions de Fabien, 2026-12-09 (nuit), après l'avis** :
>   - *Q1* : aucun nombre fixé. Le nombre de modèles SUIT le curseur, continûment : à droite, tous
>     ceux dont le score passe le seuil de qualité de ce réglage (sur 20, 10 écartés → 10) ; en
>     descendant, de moins en moins (« 5 » à mi-course n'était qu'un exemple) ; 2 à gauche. Les
>     modèles identiques ou proches sont exclus (`_below_quality_floor` l.704,
>     `_without_costlier_twins` l.733, le moteur déclaré — à lire en détail avant de construire) ;
>     le distant d'abord selon les réglages du compte (aucun STT distant ne marche aujourd'hui :
>     aucun ne doit être tiré — à vérifier) ; les cards d'un même modèle jouées à la suite, pour ne
>     pas recharger un modèle à chaque réglage de pré- ou post-traitement testé.
>   - *Q2* : la sélection de PLUSIEURS valeurs, modèles comme réglages, au commun pour toutes les
>     apps — et non l'option A du concile. Les valeurs se gardent **au même endroit que la valeur
>     unique, encapsulées** (une liste à la place de la valeur) ; la card mère garde cette
>     connaissance, même si le lot la porte aussi. Le geste existe pour les réglages à choix
>     multiples (`type='multiselect'`, colonne `JSONField` — `anonymizer/models.py:90`,
>     `param_schema._coerce_list` l.1605) ; un réglage à valeur unique en colonne texte
>     (`transcriber/models.py:60`, `backend = CharField(128)`) ne la tient pas encore — c'est là
>     que se construit l'encapsulation, sans rien réinventer.
> ↳ *(relevé du 2026-12-26 : fait le 21/12 (`ff8141366`), `backend` est en JSON et garde une liste ;
> restent les réglages autres que le modèle.)*
>   - *Q3* : la question tombe. Un modèle choisi, ou l'auto à un modèle, ne crée pas de lot — sauf
>     réglages de pré- ou post-traitement testés ; l'auto à plusieurs modèles en crée un. La source
>     porte les réglages du lot, chaque fille son modèle ; rien ne change après le lancement.
>   - *Combinaison et fusion ne font qu'UN* : la meilleure version du Transcriber (les meilleurs de
>     l'accord fusionnés) et la combinaison des détecteurs de l'Anonymizer sont le même
>     fonctionnement. **Aucun cas particulier** : une étape commune de fusion à partir des résultats
>     de plusieurs modèles, que chaque app décline par option (vote horodaté pour un texte, union de
>     détections pour l'Anonymizer) ; la désactivation d'une card (`CUT_KEY`, cards dérivées) choisit à
>     la main les résultats combinés. L'« auto » de l'Anonymizer garde sa combinaison actuelle
>     (mesures préalables, curseur) : c'est sa spécificité, à ranger en option du fonctionnement
>     commun. ⚠ À vérifier avant de construire : sa combinaison se fait aujourd'hui DANS une tâche,
>     avant le floutage qui en dépend.
>   - *Le lot sous sa card source* (rangement des pistes du Composer) est une décision COMMUNE de
>     l'imbrication des lots (`ROUTE §10.7`), pas une particularité du Composer : le lot d'essais du
>     Transcriber doit la suivre. ⏳ Elle passe aujourd'hui par `DerivedCardMixin.derived_from`, que
>     seul le Composer porte (migration ; et la garde « la base n'empire pas » attend le lien de
>     composition commun avant tout nouveau lien d'une card vers elle-même).
>     *Constat corrigé le 2026-12-21, mesuré : la garde compte le mixin UNE fois
>     (`tests_marks.DatabaseDoesNotDriftTest`), elle n'empêche donc pas une app de l'adopter — le
>     Transcriber le porte depuis `63ff644fd` (`transcriber/0041`), sans rougir la garde.*
>   - *Principe* (Fabien) : *« Dans wama, on aligne tout, pas de cas particulier, pas de pansement. Les
>     cas particuliers doivent aller au commun en spécificité d'un fonctionnement commun, un peu comme
>     une option »* — comme les briques d'interface, communes, dont on tire des parties par option.
> - **Le pipeline personnalisé** (questions de Fabien du 2026-12-09) : le principe est consigné — un
>   pipeline peut être un nœud (`ROUTE` l.8171-8173), l'arête `uses` insère le process ou le pipeline
>   d'une autre app (l.8157-8159), toutes les places sur la card sont demandées (l.10657-10659). La
>   card d'aujourd'hui ne joue que des fonctions PURES (`function_process.py:128-139`) et refuse les
>   nœuds d'app et l'étape d'une autre app (`process_pipeline.py:1005-1009, 1091-1094`) : des marches
>   à construire, rien de définitif. « Jamais entre deux process déclarés » reste le défaut, mesuré sur
>   l'Anonymizer : les détections sont en pixels de la source et le floutage relit le fichier de la
>   card (`anonymizer/tasks.py:1229`) — un agrandissement inséré entre eux décalerait les zones.
> - **Écarts doc ↔ code à reporter dans `ROUTE`** (indexé par une autre instance) : §10.7.15 ② dit
>   « dès maintenant » à la fin ou en dérivation pour un effet, alors que seule une fonction pure a une
>   glu sur une card ; l.5464 liste les nœuds sans `pipeline` (`pipeline.py:46` l'a depuis le 02/11) ;
>   l.5643-5644 citent des lignes qui ont bougé (`transcriber/workers.py:581, 637`).

**Ce que le code dit aujourd'hui** (relu le 2026-12-08, chaque ligne ouverte) :
- `DerivedCardMixin` (`common/models.py:240-268`) : `derived_from` (lien vers soi, `SET_NULL`),
  `derived_role` (64 car., l'IDENTITÉ de la dérivée) ; `derived_label` est une PROPRIÉTÉ qui rend le
  rôle — aucun libellé n'est rangé. Seul `composer.ComposerGeneration` l'adopte ; le générateur ne
  l'émet pas (`codegen/models_gen.py:495`). Un lien posé par une brique commune abstraite est UNE
  écriture, un second adoptant n'en ajoute pas (`tests_marks.py:1161-1178` ; la liste
  `SELF_LINKS_TO_REALIGN`, `:1021-1026`, porte déjà `common.DerivedCardMixin.derived_from`).
- `derive_cards` (`utils/derived_cards.py:171-242`) : une dérivée par `(rôle, FICHIER)`, copie de la
  source (`duplicate_instance`, sorties vidées), lot de famille unique (`family_lot`). Les dérivées
  existantes s'indexent PAR RÔLE (`{card.derived_role: card}`, `:203-204`) : deux cards de même rôle
  se confondent sans le dire. ⧉ d'une dérivée recopie `derived_from` et `derived_role` —
  `queue_duplication.py` ne remet rien de « dérivé » à zéro (aucune occurrence) : latent pour les
  pistes du Composer, NON corrigé ici sans décision.
- `nest_derived_lots` (`utils/batch_common.py:525-581`) ; `inapplicable_settings` fige toute card qui a
  un `derived_role` (`services/process_pipeline.py:2060-2067`) et c'est la SEULE protection des
  réglages d'une dérivée contre la ⚙ du lot, « réaligner » et « promouvoir » (`batch_views.py:997-1008`) ;
  `start_on_selection` exige une source unique et des rôles (`utils/process_views.py:146-150`).
- `composes_derived` (`process_pipeline.py:388-394, 433` ; refusion, `composer/function_specs.py:352-361`) ;
  désactiver une dérivée écrit `label or role` dans ce réglage, relu en le découpant sur `,` `;` et
  retour à la ligne (`card_activity.py:87-103`, `derived_cards.part_names:45-57`). La refusion relit
  l'index des pistes de la source, pas les sorties des dérivées (`composer/tasks.py:555-569, 666-712`).
- Lanceurs : une card entière passe par `item_views.start_one_item` (`:212` — le ▶, l'outil de
  l'assistant `tool_api.py:8778` que le Studio emprunte, les répétitions `process_control.py:133`) ;
  un process seul par `process_views.start_one_process` (`:44`). `steps_to_run(only=…)` joue CE
  process et ses amonts périmés, **jamais son aval** (`process_pipeline.py:1665-1693`) ; sans `only`,
  ce qui n'est pas à jour et tout son aval (`:1694-1705`).
- Le squelette (`utils/task_skeleton.py:1052`, succès `:1384-1446`) : mesure, signal, révision, puis
  `launch_next_pass` qui SORT avant le dépôt et la notification s'il reste un passage (`:1438-1441`) ;
  `LaunchSuperseded` (`:1447`) quand l'utilisateur arrête ou relance. Aucun signal ni tâche chaînée en
  fin de card, rien n'attend d'autres cards (seul précédent : le Studio interroge `AsyncResult`,
  `studio/tasks.py:275-282`). Une relance qui garde le demandeur : `launch_next_pass`
  (`process_control.py:116-136`).
  → *Relevé du 2026-12-08, périmé le 2026-12-14 (marche 5 de l'ordonnanceur de lot, `REMOVAL_LEDGER
  R295`) : `launch_next_pass` est retiré ; à l'issue de chaque card, le squelette appelle
  `batch_plan.card_issue` → `repetition_issue`, qui lance le passage suivant de TOUTES les cards d'une
  répétition (`_next_pass`, au nom du demandeur) quand plus aucune n'est en vol — un précédent d'« attendre
  les autres cards », par l'issue de chacune et jamais par une tâche qui interroge.*
- Réglages : `over_time` déclaré deux fois (`param_schema.py:118` ; `process_pipeline.py:395-403, 434` ;
  `_honoured`, `services/setting_tracks.py:178-200` ; générateur `pipeline_decl.py:157-158`,
  `function_specs_gen.py:241-242`) ; `multiselect` (`wama-params.js:969-999`, `param_schema.py:1605-1625`) ;
  `get_registry_models` retombe sur la liste NON filtrée quand rien ne correspond (`model_selector.py:1380-1387`).
- Évaluation : `batch_agreement` par `input_identity` (`result_evaluation.py:735-813`) ; `config_params`
  nomme les réglages qui font deux configurations (`:141-147`) ; DEUX règles de libellé d'une
  configuration coexistent — `_configurations` (`:350-377`) et les puces de la card
  (`batch_identity._varying:268`, `card_chips.varying_chips_for_items:392`) ; une référence « de lot »
  est posée sur CHAQUE card (`attach_reference`, `:822-863`). Seul le Transcriber déclare une
  `EvaluationSpec` — le Reader n'en a pas.
- Recensement en base (lecture seule, 2026-12-08, entrée comparée par NOM de fichier — ⚠ insuffisant,
  marche 3) : transcriber 36 lots / 410 cards (jusqu'à 25 configurations), anonymizer 5 / 20,
  reader 3 / 7, enhancer 2 / 5, describer 1 / 2 ; quelques lots mélangés. Composer : 43 pistes sous 6
  sources.

**Ce que le plan RÉVISE, à écrire comme tel** :
- `WAMA_COLLABORATION §7.2` (décision du 2026-12-01, `:1738`) : *« le lot d'évaluation ne change
  pas »* — la décision 3 du 2026-12-08 le transforme en famille sous une source. ⚠ Ce qui ne change
  pas : *« les cards filles ne deviennent pas des VARIANTES »* (`:1746`) — une **variante** est une
  VERSION d'une card (`§8b`), une **variation** une configuration de plus sur la même entrée ; le plan
  garde les deux mots distincts.
- `WAMA_CONCEPTS:58` et `ROUTE §10.7.1` (`:8725`) : « la variation est le LOT, la composition est le
  lien `derived_from` » → les deux passent par le lien, distinguées par leur RELATION.
- `ROUTE §10.7.11` pièce 1 (le lien de composition commun : parent, enfant, rôle, rang, plage) doit
  gagner la relation, sinon le réalignement la perdra. (ROUTE est indexé par une autre instance :
  renvoi posé après son commit.)
- Aucune teinte par relation : D10 est remplacée par `ROUTE §10.7.12 ⑥` (`:9403`, pas de code couleur
  pour le temps). Le vert / orange / rouge / noir d'une analyse est le SENS d'un passage (comme une
  sévérité) : une PISTE déclarée (`catalog/marks.register_tracks`) sur son axe — le temps pour le
  Transcriber, le texte pour le Reader (D13).

**Noms** — libres, vérifiés au `grep` du code et de `docs/construction/` : `trial` est pris (l'« essai
du backend » de la route d'un modèle, `tool_api.py:3552-3657`), « essai » est un mot du monde Data
(`WAMA_CONCEPTS:90`), `merge` / `consolidate` sont des vues de file (`urls_gen.py:51-54`) et `merge` un
geste de segment (`catalog/marks.py:73`), `reconcile` / `converge` sont pris. Proposés : `varies`
(réglage et process), `derived_relation` ∈ {`part`, `variation`}, process `best_version`
(« Meilleure version »). **Revu le 2026-12-08 (nuit)** : `varies` → **`factor`** (réglage) /
**`factors`** (process), décision de Fabien ; la relation prend le vocabulaire des familles validé
le même soir — `variation`, `parallel` (les pistes du Composer, d'où `db_default='parallel'` et non
`part`), `series`, `layer`.

**Marche 1 — le commun, sans adoptant (aucun comportement existant ne change)**
1. **La relation, déclarée** : `DerivedCardMixin.derived_relation`, `db_default='part'` — les 43 pistes
   du Composer restent des parties sans réécriture (migration additive, jouée par Fabien). La déduire
   de « même fichier que la source » serait deviner.
2. **Le réglage qui varie** : `Param.varies: bool` + `ProcessSpec.varies: tuple`, intersection par une
   fonction commune (motif `_honoured`). ✅ **Déclaration livrée le 2026-12-08** sous les noms
   `Param.factor` / `ProcessSpec.factors`, lue par `services/variation_plan.factors` (app, ou card
   de son domaine, ordre du schéma) ; exportée au manifeste seulement posée, lue par `pipeline_decl`,
   rendue par `function_specs_gen`, refusée à un process ajouté (`_NOT_ADDABLE`) ; gardes
   `tests_variation_plan` (deux moitiés, domaine, facteur ⊆ `config_params` ∪ select du catalogue,
   facteur = puce de la card) et `tests_codegen_agreement.test_the_factors_a_process_accepts_are_rendered`
   (déclaration posée EN MÉMOIRE sur un vrai pipeline tant qu'aucune app n'en déclare — `factors`
   rejoint la liste commune à la marche 2). Aucune app ne déclare encore de facteur : rien ne change.
   ⏳ le libellé unique de configuration (`_configurations` ramené aux puces). UNE seule déclaration avec l'évaluation : les réglages d'un
   plan ⊆ `EvaluationSpec.config_params` ∪ le réglage de modèle, tenu par une garde générique ; UN
   libellé de configuration — les puces de la card (`varying_chips_for_items`), `_configurations` s'y
   ramène (sortie comparée avant/après sur les lots réels). Portée partout où `over_time` passe :
   `pipeline_decl`, `function_specs_gen`, la projection du manifeste (`process_pipeline.py:926-929`),
   `_NOT_ADDABLE` (`:568-571`), la liste d'accord du générateur (`tests_codegen_agreement.py:457`).
   Les valeurs se gardent : ✅ *(relevé du 2026-12-26 : ni (a) ni (b), la liste vit dans la colonne du
   réglage (décision du 09/12, `ff8141366`) ; fait pour le modèle.)* **(a)** un champ JSON au mixin, ou
   **(b)** une table commune adressée par
   card, comme `SettingTrack` / `PipelineExtension` (`common/models.py:1863, 1902`), oubliée par
   `forget_traces` — **avis : (b)**, avec ce que ⧉, la rétention et le retrait en font. Écrites par le
   SEUL écrivain `write_element_settings` (⚙, ⚙ du lot, Studio, assistant).
   ↳ *(relevé du 2026-12-26 : `Param.factor` et `ProcessSpec.factors`, dits livrés juste au-dessus, ont
   été retirés le 09/12 ; le libellé unique reste à faire.)*
3. **Dériver par configuration** : `derive_cards` gagne une forme `(rôle, valeurs)` — même entrée que
   la source, `derived_relation='variation'` ; ses appelants actuels (`composer/tasks.py:588`, scénario
   `ui_smoke_family.py:88-89`) ne changent pas. Rôle = un nom LISIBLE de la configuration (le modèle,
   puis ce qui diffère), ≤ 64 car., **sans `,` `;` ni retour à la ligne** (la désactivation l'écrit dans
   une liste tapée), UNIQUE sous la source (collision → suffixe), garde générique. `derived_label`
   calculé par relation, aucun champ de plus.
4. **Les réglages d'une variation sont à elle** : la ⚙ du lot, « réaligner » et « promouvoir » n'écrivent
   pas ses réglages qui varient — par le MÊME filtre que `inapplicable_settings` (une fonction commune
   rend, pour une `part`, ses réglages sans objet, pour une `variation`, ses réglages du plan).
   `inapplicable_settings` lui-même ne fige plus que les `part`.
5. **Le lancement d'une source qui porte un plan** — une règle du PIPELINE, donc héritée par tous les
   lanceurs (`start_one_item`, `start_one_process`, répétitions, Studio, assistant) : sur la source, les
   process qui varient sont joués PAR LES VARIATIONS. Quand la tâche de la source atteint le premier
   d'entre eux, elle a joué ses process uniques d'amont (décision 2), dérive les variations manquantes
   (3), leur fait POINTER les sorties d'amont de la source (lignes notées reçues, aucun fichier recopié)
   et les lance, puis s'arrête en **attente de ses variations** (état visible, sans worker tenu).
6. **La fin d'une famille** : un appel commun du squelette, sur chaque issue d'une variation — succès
   APRÈS le dernier passage (pas avant `launch_next_pass` — depuis le 2026-12-14, l'appel de
   l'ordonnanceur de lot `batch_plan.repetition_issue`), échec, arrêt (`LaunchSuperseded`). Sous
   verrou de la ligne de la source, quand toutes les variations ACTIVES et toujours au plan sont
   terminales (succès ou échec ; une variation sortie du plan, jamais effacée, n'y compte pas), la
   source REPREND par `start_one_item` — ses process qui ne sont pas à jour et leur aval
   (`best_version`, puis `format`, `analyze`), ce que `start_one_process(only=)` ne ferait pas — au nom
   du DEMANDEUR gardé au lancement (précédent `launch_next_pass`, devenu `batch_plan._next_pass`). Seul un lancement DE LA SOURCE arme
   cette reprise : relancer une variation seule ne réécrit pas un texte que l'utilisateur a corrigé.
   Source arrêtée → variations arrêtées ; source supprimée → variations orphelines (`SET_NULL`), lisibles.
7. **La forme commune d'un résultat d'analyse** : la meilleure version ; par passage son statut
   (`agree`, `resolved`, `conflict`, `untranscribed`) et ses alternatives (texte + rôles qui le
   soutiennent). Les alternatives deviennent des propositions (`text_proposals`, source `variation`) ; les
   statuts, une piste déclarée. L'empreinte de `best_version` inclut celle des sorties des variations :
   une variation relancée ou corrigée PÉRIME le résultat de la source (état commun `STALE`, §10.6), sans
   le réécrire.
8. **Bornes** : « tous les modèles » = ceux INSTALLÉS qui acceptent l'entrée — pas de repli non filtré,
   aucune installation en masse sans confirmation ; limites du compte (`revisions.apply_limit`, temps
   de tâche) ; les variations appartiennent au propriétaire de la source, partagées avec elle.
9. **Tests, au commun, sur les déclarations** : les deux moitiés de `varies` (contre-épreuve de chaque
   côté) ; rôle sans séparateur et unique ; relance = mêmes cards ; réglages d'une variation protégés
   des gestes de lot ; la reprise de la source part UNE fois (deux dernières variations simultanées) et
   jamais sur la relance d'une variation seule ; pistes du Composer inchangées (`derived_cards`,
   `card_activity`, refusion, `nest_derived_lots`, scénario `ui_smoke_family` rejoués) ;
   `DatabaseDoesNotDriftTest` ; `tests_tool_api_coverage` (`/api-outils`).

> **🔄 Construit le 2026-12-21** (marche 7 de l'ordonnanceur, `ROUTE §10.6` 4.5 ; décisions de Fabien du
> 2026-12-21 : « Ok pour le rôle variation: », « Pour A, ok pour a ») — le Transcriber premier adoptant,
> à la place du Reader prévu ci-dessous :
> - **Livrable 1 (`63ff644fd`)** — point 1 REMPLACÉ : pas de `derived_relation` ; la sorte d'une card dérivée
>   se lit sur son RÔLE (`derived_cards.role_kind` : extrait `segment:`, variation `variation:`, partie),
>   le rôle `variation:<modèle>&<réglage>=<valeur>` fait l'identité d'une variation (`variation_role` :
>   ≤ 64 car., sans `,` `;` ni retour, coupé avec une empreinte) ; `Transcript` adopte `DerivedCardMixin`
>   (`transcriber/0041`, additive). ⚠ Effet de bord : l'extraction de segments du Transcriber rend
>   désormais des cards FILLES (`media_marks.extract_children`).
> - **Palier 1 — plusieurs valeurs ENCAPSULÉES** (Q2 du 2026-12-09 nuit) : `Param.several`, DÉDUIT (un
>   `select` gardé dans une colonne JSON, `derive_from_model`), jamais déclaré ; la porte (`schema_refusals`)
>   juge chaque valeur et refuse une liste là où le réglage n'en garde qu'une ; coercition
>   (`posted_several`), lecture du POST (`read_settings_payload`), écriture (`apply_item_settings._holds`),
>   puce et volet (`card_chips.display_value` : « A + B »), succession d'un modèle élément par élément
>   (`succession._followed`), mesures (`measures._lot_sets`). `Transcript.backend` passe en JSON
>   (`transcriber/0042`, `to_jsonb` — ⚠ NON additive : le code d'avant écrit du texte, relancer avec).
>   « auto » dans la liste = l'auto à PLUSIEURS modèles (Q1) : `auto_model.draw_several` rejoue le tirage
>   commun en écartant ce qu'il a retenu, le même MOTEUR (`backends.manager.engine_of`) et ce que chaque
>   tour écarte sous le plancher ou comme jumeau ; le nombre suit le curseur (`several_count` : 2 à gauche,
>   tous à droite). ⚠ Les paliers de `priority` (Whisper d'abord) donnent leur ordre aux tirages successifs,
>   pas leur exclusivité : la clause qui gagne le 1ᵉʳ tirage s'épuise, la suivante prend le relais.
>   ✅ *(relevé du 2026-12-26 : livré le 23/12 (`9a5a4b56a`).)* le select à choix multiple de `wama-params.js`.
> - **Palier 2 — les variations naissent des valeurs (`b27eabee1`)**, points 3-4 et D-c : une par COMBINAISON
>   des valeurs multiples (`derived_cards.variation_parts`, « auto » tiré en plusieurs modèles ; le premier
>   réglage de catalogue nomme le modèle du rôle), copies de la source qui en partagent l'entrée, rangées
>   dans le lot de sa famille par `derive_cards` — qui reçoit désormais des parts `(rôle, fichier, valeurs)`,
>   pose les valeurs à la naissance et les repose sur une card réutilisée. Les réglages qui distinguent une
>   variation (`varied_settings`) ne sont pas écrits par la ⚙ du lot (`batch_views._apply_to_elements`, le
>   même filtre que `inapplicable_settings`, qui ne fige plus que les parties et les extraits). ⧉ d'une
>   variation = une variation de plus de la famille, rôle marqué ` #n` (`copy_role`, câblé dans
>   `item_views.duplicate` — l'outil `duplicate_item` de l'assistant passe par la même vue). ⚠ Restent hors
>   de cette règle, non traités : ⧉ d'une PARTIE ou d'un EXTRAIT garde le rôle de l'original
>   (`duplicate_instance` ne le remet pas à zéro) — deux cards de même rôle sous une source, constat ouvert.
> - **Palier 3 — la source joue le commun, ses variations le reste**, points 5-6 : une règle du PIPELINE
>   (`AppPipeline.steps_to_run`, donc tout lanceur) — les étapes qui varient (`batch_plan.variation_steps`,
>   LA règle du lot `varies_because`, extraite de `compute` sans en changer le calcul) sont jouées par les
>   variations ; mesuré sur le Transcriber au modèle multiple : la source joue `level` et `denoise`, ses
>   variations `transcribe`, `diarize`, `summarize`, `coherence`. Le sélecteur de modèle multiple ne tire
>   aucun modèle pour la source (`task_skeleton._models_varied`). Son amont rendu, le squelette appelle
>   `batch_plan.await_variations` : dérive, PRÊTE l'amont commun (`AppPipeline.lend_outputs` : lignes
>   recopiées, notées `lent_by`, champs de sortie qui pointent les fichiers de la source — aucun fichier
>   recopié), lance les variations ACTIVES par le ▶ commun (`start_one_item`, au nom du propriétaire, geste
>   AUTO : l'ordonnanceur groupe celles d'un même modèle), les retient dans la mémoire du lancement
>   (`VARIATIONS`) et la source CÈDE comme une card de lot (« En attente dans le lot de ses variations : k
>   sur n terminée(s) », `yield_card` — sans worker tenu, `wait_lost` la reconnaît). L'issue de la dernière
>   variation retenue et active (réussie ou en échec) la réveille, une fois (`card_issue` → `_wake_source`,
>   `_send_wake` extrait de `_wake_ready`) : elle reprend SON plan, rien n'est rejoué. Source arrêtée →
>   variations en cours arrêtées (`stop_variations`, appelé par `process_control.stop_instance`).
>   ⚠ Écarts assumés de ce palier, ⏳ : la reprise passe par la re-livraison de la même tâche (le motif de
>   l'ordonnanceur) et non par un `start_one_item` neuf comme l'écrivait le point 6 — même effet, une
>   seule mécanique ; rien encore ne joue APRÈS les variations sur la source (la fusion, palier 4) : elle
>   finit en succès sur son seul amont ; la bande des process de la source montre encore les étapes de
>   ses variations sans ligne ; une coupe ou une piste posée sur la source et que la copie ne porterait
>   pas changerait la photo — l'amont se rejouerait alors sur la variation (correct, mais pas prêté).
> ↳ *(relevé du 2026-12-26 : la fusion puis l'aval sur la meilleure version sont livrés le 21/12
> (`076c56089`, `fusion_process.py`).)*
> - **Palier 4 — la fusion, puis l'aval sur la meilleure version**, points 6-7 (« on enchaîne le palier 4,
>   la fusion », Fabien, 2026-12-21) :
>   - **Une règle du PIPELINE** : `ProcessSpec.fuses_variations` (un booléen, porté par le manifeste et
>     le générateur — `pipeline_decl.process_specs`, `function_specs_gen`) déclare le process qui FUSIONNE
>     les variations. Il FERME ce qui varie (`ROUTE §10.6` 4.5, l. 7058) : lui et son aval
>     (`AppPipeline.from_fusion`) sont joués par la source, jamais par une variation, même quand ils
>     dépendent d'un process qui varie (`batch_plan.variation_steps` les retire, `fuses_here` les écarte
>     de `takes_place`, `still_counts` et `step_state` — une variation n'a plus de résumé ni de
>     cohérence, sa bande les replie) ; il n'a lieu que sur une card dont des variations jouent une part
>     du plan. La source attend ses variations à la FRONTIÈRE de la fusion (squelette :
>     `_await_variations`, la même cession qu'au palier 3), et non plus après tout son plan ; réveillée,
>     elle fusionne puis joue l'aval. Sans process de fusion, rien ne change (le palier 3 tient).
>   - **Ses membres** : les variations ACTIVES de son lot (`batch_plan.variations_of`, l'activation du lot,
>     `card_activity` — décision Q1 du 21/12) et RÉUSSIES ; la moins isolée d'abord
>     (`result_evaluation.batch_agreement`, M6) ; celle qui diverge trop est ÉCARTÉE, pas désactivée
>     (`batch_plan.fusion_members` → `wama_data/functions/fusion/versions.set_aside`, à **2 écarts-types**
>     — MESURÉ sur les 34 lots réels du Transcriber dont au moins trois cards lisent la même entrée, contre
>     le WER de leur référence : 2,0 est le plus petit seuil qui n'écarte aucune version de la meilleure
>     moitié — 22 écartées dans 19 lots, toutes de la moins bonne moitié, 14 la pire de leur lot ; 1,5 en
>     écartait une, 1,0 quatre ; écart-type de population, donc rien ne s'écarte sous six versions). Ses
>     membres et ce qu'ils ont rendu entrent dans sa photo (`process_pipeline.MEMBERS_KEY`, comparé comme
>     toute clé en `@`, `process_runs._watched_changed`) : une variation relancée ou désactivée PÉRIME la
>     fusion, sans la réécrire.
>   - **Le vote, commun et pur** (`wama_data/functions/fusion/versions.vote_timed_text`, à côté de
>     `estimates`) : le découpage de la moins isolée fait les passages, ce qu'elle n'a pas entendu et que
>     d'autres ont entendu en fait d'autres ; en face de chaque passage, le texte de chaque version
>     (`divergence._facing_index`), groupé par accord (`divergence_texte` sous 0,15, le seuil « accord » de
>     la bande). Statuts du point 7 : `agree`, `resolved` (majorité stricte), `conflict` (pas de majorité :
>     la moins isolée est gardée), `untranscribed` (la majorité n'a rien transcrit là ; rien n'est gardé).
>     Les champs propres au texte d'un segment (`words`, `confidence`) ne suivent pas un texte venu
>     d'ailleurs. ⚠ Au grain du SEGMENT, pas du mot (mot à mot ✅ le 2026-12-28, `cb1855b59`, ci-dessous).
>     *(Le jour même, plus bas : l'ACCORD est établi mot à mot ; le VOTE reste au grain du segment, et
>     les champs du texte viennent désormais de la version qui l'a dit.)*
>     ✅ **Le vote se fait MOT À MOT depuis le 2026-12-28** — le vote par segment était faux sur de vraies
>     sorties : un segment long était rendu à chaque passage qu'il recouvrait, donc répété (jusqu'à
>     32 fois ; WER de la meilleure version 0,717 sur 18 audios, contre 0,345 pour le meilleur moteur
>     seul). Règle en tête de `fusion/versions.py` : chaque version alignée au pivot sur TOUT
>     l'enregistrement, vote à chaque place, un silence pesant 0,7 (`SILENCE_WEIGHT`, mesuré). Un passage
>     `composed` est une phrase qu'aucune version n'a dite telle quelle ; `agree` = exactement les mêmes
>     mots. Et l'ISOLEMENT était faux pour une sortie tronquée (`divergence_segments`, rôles échangés : ce
>     que le côté fin avait entendu seul ne comptait pas) : 11 s transcrites sur 1 210 devenaient le
>     pivot de la réunion 007a. Corrigé ; sur 19 lots réels, 3 changent : 007a, WER de la fusion
>     0,796 → 0,277 ; 012c, 0,280 → 0,279 ; « Bonneuil » 0,623 → 0,802, où trois des quatre
>     transcriptions n'ont que le quart du texte (la quatrième, à 0,404, reste minoritaire : un vote
>     ne rattrape pas une majorité qui se tait). Le seuil d'écart 2,0 tient : 9 écartées, aucune de la
>     meilleure moitié.
>     **Mesure finale (18 audios à référence, sans 008a)** : trois moteurs, **0,3215** contre 0,3451
>     (Whisper) et 0,3453 (Qwen3-ASR) seuls, soit 7 % d'erreurs en moins ; tous les moteurs (6 à 9),
>     **0,3083**. À DEUX versions, rien ne départage : le résultat est celui du pivot —
>     mais le GUIDAGE y vaut autant qu'à trois, pour moins de propositions (`TRANSCRIBER_CORRECTION §8.5`,
>     qui porte aussi le défaut de « Tout accepter »). Limite : 5 655 des
>     7 789 erreurs restantes sont des mots absents de la version retenue (« euh », « ouais »…).
>     ✅ **Joué de bout en bout en service le 2026-12-28** (75 s, Whisper + Qwen3-ASR + Canary : trois
>     variations, puis la meilleure version et ses propositions). Le texte voté est le bon (« Caroline »
>     contre « Carignan », « remis à jour » contre « remis un jour »), et l'essai a montré deux défauts que
>     les mesures hors service ne voyaient pas, corrigés le jour même :
>     - *un seul segment pour tout l'enregistrement* : Qwen3-ASR écrit par fenêtres de 30 s et, pivot,
>       donnait son découpage à la meilleure version (7 des 18 audios ; réunion 007a en 41 blocs). Un
>       passage de plus de 15 s se recoupe là où une version mieux découpée change de segment
>       (`versions._recut`) : 41 → 223 passages, 5,5 s en médiane, MÊMES MOTS sur les 18 audios, WER
>       inchangé. Prendre pour pivot la version la mieux découpée coûtait (0,3215 → 0,329) ;
>     - *les versions s'appelaient toutes « transcriber »* : `app_about.short_name` rendait la SOURCE d'une
>       clé de catalogue, dans l'étiquette des variations, les propositions et le plan du lot.
>     Limites relevées : une part recoupée garde l'orateur du segment de 30 s, même si un autre parle ; un
>     passage reste long quand aucune version n'y change de segment (39 s sur le témoin) ; la ponctuation
>     de deux versions peut se heurter (« de l'est. de l'État. »).
>     ✅ **Les deux corrections rejouées en service le 2026-12-29** (même extrait, mêmes moteurs) : la fusion
>     de la card du 28/12, pivot Qwen3-ASR en un bloc de 75 s, rend 6 segments au lieu d'un ; une card neuve
>     rend 7 passages (pivot Canary, déjà découpé : rien à recouper) et ses propositions nomment les modèles.
>     La file GPU ne s'est pas arrêtée ce jour-là.
>     ✅ **La file GPU s'est arrêtée pendant l'essai** (28/12, de 14:33 à la relance de 14:55) : mesuré à
>     14:50, 22,6 Go pris, environ 10 Go de modèles déclarés, aucune tâche en cours, et chaque card
>     redemandait sa place toutes les 45 s. Cause PROBABLE, non prouvée : le worker garde le cache CUDA
>     d'un calcul réussi (`task_skeleton`, `release_cached_vram` n'est appelé qu'après un échec), puis
>     attend la place qu'il tient lui-même. À faire : mesurer mémoire réservée et allouée du worker après
>     une réussite, puis vider ce cache avant de différer une card (`_differer_faute_de_vram`).
>     ✅ *Fait le même jour (§10.14, « La carte occupée n'est pas un échec du modèle ») : 13,4 Go de mémoire vide mesurés au worker
>     sans tâche ; vidée à la fin de chaque process GPU et avant toute attente, et les modèles inutilisés laissent la place.*
>     Vérifié le 2026-12-29 : 2 Go relâchés par un calcul restent réservés par le process, 0 après `release_cached_vram`.
>     ⚠ D'anciennes cards de `008a_EARH`, réunion ÉCARTÉE (§ ci-dessus), portent encore des mesures.
>   - **Le Transcriber, premier adoptant** : process `best_version` (« Meilleure version »), après les
>     locuteurs ; résumé et cohérence en dépendent. Glu `workers._best_version_step` *(remplacée le jour
>     même par l'étape commune, plus bas — l'app n'y garde que `_keep_best_version`)* : la card porte la
>     meilleure version (texte, segments, fichiers de sortie), `model_key` vide (la version d'aucun modèle) ;
>     les alternatives deviennent des propositions (`text_proposals`, source `variation`, « Autre version » ;
>     un passage non transcrit s'accroche au précédent) ; l'analyse entière (statut par passage, membres,
>     écartées, isolements) est le fichier JSON de sa ligne (`output_ref`). Fonction déclarée
>     `transcriber.best_version`, manifestes `pipeline` et `function` exportés. Aucune migration.
>   - **Écart à la doc du 2026-12-08, assumé** : la marche du Reader y plaçait `composes_derived` sur
>     `best_version` (« sa liste des lectures laissées de côté »). Non retenu : `card_activity.
>     composing_setting` donnerait ce réglage à TOUTE card dérivée de la source — les extraits de segments
>     du Transcriber compris —, et `composes_derived` dit des PARTIES qui jouent ensemble (la refusion des
>     pistes), quand une fusion choisit entre des ALTERNATIVES (« juxtaposer ou empiler », plus bas).
>     L'activation des variations reste celle du lot, sans réglage ni migration.
>   - 🔄 *(relevé du 2026-12-26 : faits, la piste d'accord (`69c840cc0`), la meilleure version mesurée
>     (`92c6fd782`), l'union de détections (`32c0c3b5f`) et le choix multiple (`9a5a4b56a`) ; restent la
>     jumelle `transcriber_01`, le manifeste `app`, la bande de la source et l'empreinte `missing:`.)*
>     Restes : la piste déclarée des statuts (`register_tracks`) et son dessin dans l'éditeur ; la
>     meilleure version mesurée comme telle contre une référence (son `model_key` est vide — ✅ le
>     2026-12-22, plus bas) ; l'union de
>     détections de l'Anonymizer (son option de la même étape) ; le select à choix multiple de
>     `wama-params.js` ; la régénération de la jumelle `transcriber_01` et le manifeste `app` du Transcriber
>     (bloqué par la décision sur `translategemma`) ; la bande de la source montre encore les étapes de ses
>     variations ; une empreinte de membre disparue (`missing:`) périme la fusion, alors qu'elle ne périme
>     pas un amont ordinaire.
> - **Palier 4 bis — UNE étape commune de fusion, qui tire la sous-fonction adaptée** (2026-12-21, même
>   jour). Fabien : *« un sous-process (fonction) unique qui appelle ces sous-fonctions de comparaison,
>   d'union, etc en fonction du type de lot et du cas de figure déclaré… Je ne veux pas des fonctions
>   dispatchées à droite, à gauche »* — puis *« Ok pour les deux choix… On suit la route, on aligne, on
>   complète, on ne réinvente rien »*. Ce qui est décidé et livré :
>   - **La règle de dispatch, lue dans ce qui est déjà déclaré** : la RELATION de la famille dit
>     l'opération (variation → fusionner — ICI ; parallèle → mixer ; série → monter ; calque → appliquer,
>     « Les familles de cards » plus bas) ; pour une fusion, le TYPE DE DONNÉE du résultat
>     (`catalog/data_types.DataType`) tire la sous-fonction ; une option d'app choisit quand plusieurs
>     conviennent (l'Anonymizer : union ou vote). Ni une fonction monolithe, ni une fonction par app.
>   - **La brique** `wama/common/services/fusion_process.py`, sur le patron des process COMMUNS
>     (`output_process`, `ocr_process`, entrée `best_version` de `pipeline_decl.COMMON_PROCESSES` — le trou
>     d'une jumelle nomme la brique) : `fusion_step(keep, kind=…, method=…)` est la glu ; elle prend les
>     membres, lit leur résultat par la déclaration d'ÉVALUATION de l'app (`EvaluationSpec.result_segments`
>     — aucune seconde déclaration de lecture), tire la sous-fonction du registre `register_fusion` (que le
>     monde qui sait fusionner remplit depuis son `apps.py` : `wama_data` y inscrit le vote d'un texte
>     horodaté — le substrat ne cite aucun monde), fait des alternatives des propositions, range l'analyse
>     (`output_ref`), dit le libellé et l'empreinte. L'app ne dit que ce qu'elle GARDE sur sa card
>     (`keep` ; le Transcriber : `workers._keep_best_version`). Garde générique dans
>     `tests_process_pipeline` (`test_the_fusion_is_one_common_step_that_draws_the_function_of_the_data_type`) :
>     tout pipeline déclaré qui fusionne a sa lecture déclarée et une fonction à tirer.
>   - **L'ACCORD, mot à mot ET par passage, le passage dérivé des mots** (`versions.agreement`) : chaque mot
>     du texte retenu compte les versions qui l'ont aussi (alignement `difflib` sur `comparable_words`) —
>     vert si toutes, orange si une majorité, rouge sinon ; le passage est VERT seulement si toutes disent les
>     mêmes mots, sinon orange ou rouge par le désaccord moyen et les seuils de `divergence.SEUILS`, dont il
>     reprend les noms (`accord`, `attention`, `divergence` — l'échelle de sévérité à trois repères des
>     pistes). Ce qui n'est pas transcrit est HORS de l'échelle (aucun niveau, jamais une couleur seule).
>     Le STATUT du vote (majorité, conflit) reste à part : il va à l'infobulle et aux propositions, pas à la
>     couleur. ⚠ Ce choix précise le point 3 de §10.12 (« vert accord, orange désaccord tranché, rouge
>     incohérence ») : la couleur dit à quel point les versions DIFFÈRENT, plus comment le vote a tranché.
>   - **Deux verts** (proposition de Fabien) : « identique » = mêmes mots, casse et ponctuation ignorées
>     (la règle du WER) ; la nuance `exact` dit l'identité stricte, casse et ponctuation comprises — utile au
>     seul verbatim exact, un micro-écart n'étant pas un désaccord d'écoute. Calculée dès maintenant (une
>     donnée, coût nul) ; ~~son RENDU dans le vocabulaire de couleur commun attend le concile des formes
>     d'onde (session « Rendu infini du composer », fichiers d'affichage non touchés d'ici là)~~ ✅ rendu le
>     2026-12-29 (`dc3903f6d`) : la nuance d'une piste, `marks.Track.shade_by` (`TRANSCRIBER_CORRECTION §8.5`).
>   - Les champs du texte d'un segment (`words`, `confidence`) viennent de la version qui l'a dit
>     (`_from_version`), au lieu d'être perdus : les mots de l'accord gardent leur temps.
>   - ✅ **La piste DÉCLARÉE « Accord des versions »**, même jour (décision de Fabien : une piste DÉDIÉE —
>     une piste n'a qu'un `color_by`, ses phrases ont déjà leur sévérité, elle n'existe que sur une card
>     fusionnée) : `fusion_process.agreement_tracks()` rend les deux pistes COMMUNES — les passages
>     (`agreement`) et leurs mots en piste fille (`agreement_words`, `within='words'`), colorées par
>     `level` sur l'échelle `severity` aux repères de `divergence.SEUILS` ; un mot sans temps n'est pas
>     une marque. Leur source est l'analyse de la dernière fusion réussie (`fusion_analysis`, le fichier
>     de la ligne). Le Transcriber les ajoute à ses pistes (`apps.py`). Le GUIDAGE de la page d'édition
>     est celui des propositions (source `variation`, « Autre version ») : tout passage qui n'est pas vert
>     a des alternatives. ⚠ Une piste déclarée s'annonce sans être lue : sur une card sans fusion, la
>     puce « Accord des versions » paraît, vide — comme les « Tours de parole » d'une card sans
>     locuteurs. ⚠ Le manifeste `app` du Transcriber ne la porte pas encore : il était déjà périmé
>     (3 pertes, dont deux de la décision `translategemma`), sa régénération reste au reste ci-dessus.
>   - ✅ **L'union de détections, sous la même étape — et l'Anonymizer porté au plan d'essais** (même
>     jour ; Fabien : *« Ok pour les étapes (a) et (b) pour aligner le fonctionnement de l'Anonymizer.
>     Dans tous les cas, il faudra le faire pour aligner sur le fonctionnement par lots »*). Mesuré
>     d'abord : la combinaison ne se faisait PAS entre cards mais DANS le process « Détection » d'une
>     card — `DetectorSet.detect` réunissait les documents de ses détecteurs
>     (`with_object_conf(track_document(merge(docs)))`), écrite là et nulle part ailleurs.
>     **(a)** Cette union est LA sous-fonction du type « détections » : `detection_ensemble.
>     union_of_versions`, inscrite par le substrat (`common/apps.py` — il porte ce type ; la méthode
>     `union`), et `DetectorSet` la TIRE du registre (`fusion_method(DETECTIONS, UNION)`) : une seule
>     union, celle d'un ensemble de détecteurs et celle des variations d'une card. L'étape commune
>     lit désormais un résultat TYPÉ autrement qu'un texte : la sortie de ce type que la fusion lit de
>     son amont dans le pipeline déclaré (`AppPipeline.upstream_output`, le port du `FunctionSpec`), par
>     le lecteur commun du type (`process_runs.typed_output`, `TYPED_OUTPUTS`) — encore aucune
>     seconde déclaration ; libellé (`summary`), fichier d'analyse (sans le résultat, `_RESULT_KEYS`)
>     et empreinte valent pour tout type.
>     **(b)** L'Anonymizer suit la route du Transcriber, rien d'inventé : `Media` adopte
>     `DerivedCardMixin` (migration 0055, additive) ; `model_to_use` passe en colonne JSON (0056,
>     `to_jsonb` — ⚠ le code d'avant y écrit un texte : appliquer avec la relance), d'où `Param.several`
>     déduit ; l'étape `best_version` est DÉCLARÉE après la détection (`fuses_variations`, sortie
>     `detections_file`), la qualification et le floutage la lisent comme le plus proche amont qui
>     rend des détections. Seule la détection varie (`stales=("detect",)`) ; la fusion et son aval
>     restent sur la source. La glu est l'étape commune (`tasks.PROCESSES`, sorti de l'appel du
>     squelette comme dans les autres apps) ; l'app ne dit que ce qu'elle garde (`_keep_union`). Les
>     lecteurs de `model_to_use` lisent une liste : écrivain de la ⚙ (`posted_several`), modale (la
>     liste revient entière), pipeline (`single_value` → « auto »), prévision de « auto » (se tait),
>     rapport des détecteurs (la source n'est pas un détecteur). Relevé en portant, et corrigé pour
>     tous : le lancement des variations leur prêtait TOUTE ligne de la source encore à jour hors de ce
>     qui varie — une fusion d'un lancement précédent comprise, qui aurait écrit ses sorties sur une
>     variation (l'Anonymizer : son `detections_file` pointé sur l'union). Le prêt s'arrête à l'amont
>     commun : ni ce qui varie, ni la fusion et son aval (`batch_plan._launch_variations`, garde
>     `VariationsOfACardTest`, Transcriber compris).
>     ⚠ **Rien n'est écarté** d'une union : l'isolement se mesure sur un TEXTE (`batch_agreement`) —
>     l'Anonymizer n'en déclare pas, et une union qui écarterait le détecteur qui voit ce que les autres
>     ratent irait contre « anonymiser, c'est ne rien rater ». 🔄 *(relevé du 2026-12-26 : « Auto
> (plusieurs modèles) » de l'Anonymizer livré le 23/12 (`56ea3d1db`, un modèle par classe) ; restent le
> vote de détections, s'il est demandé, et la conversion des lots d'évaluation.)* Restent : le vote de
> détections comme
>     seconde méthode (option d'app) s'il est demandé ; l'auto à plusieurs modèles (`["auto"]`) pour
>     l'Anonymizer, dont le tirage passe par la couverture des classes et non par `resolve_model_choice`
>     — à mesurer avant de l'offrir ; la jumelle `anonymizer_01` à régénérer avec `transcriber_01`
>     (livrable 6) ; le sélecteur à plusieurs valeurs de la ⚙ (`wama-params.js`, livrable 5 — ✅
>     2026-12-23, ci-dessous).
>     ⚠ **Constat du 2026-12-21 au soir (session Consigne)** : les `function_specs` de `transcriber_01`
>     ont été régénérées pour un autre motif (`split_from`), et portent donc désormais l'étape de
>     fusion. `tests_process_pipeline.…test_the_fusion_is_one_common_step…` rougit pour
>     `transcriber_01` : une jumelle n'a pas d'`EvaluationSpec` (`evaluation_spec('transcriber_01')`
>     → None), donc pas de lecteur de texte horodaté pour sa fusion. Le remède n'est PAS de lui prêter
>     celle de sa source tel quel : son champ `surface` rangerait ses évaluations sous `transcriber`
>     avec des identifiants d'éléments de la jumelle. À trancher dans le livrable 6.
>   - ✅ **La meilleure version MESURÉE, à côté de ses variations — le point 5 de §10.12** (2026-12-22 ;
>     Fabien : *« aligné avec les lots d'évaluation (fichier audio + verbatim injecté en entrée) ? Donc
>     pas seulement pour l'accord entre moteurs mais aussi pour l'évaluation des modèles »*). Une
>     variation EST une card de lot d'évaluation (même entrée, une configuration) : le même squelette la
>     mesure contre la référence (`task_skeleton._measure_against_reference`), ses lignes nourrissent la
>     même qualité apprise (`internal_quality`) et se comparent dans la même ligne « Évaluation » du lot
>     (`_batch_evaluation_line.html`). Ce qui manquait, ajouté dans `result_evaluation`, pour TOUTE app :
>     (1) **une même vérité pour la famille** — une référence posée ou retirée sur la source, une
>     variation ou le lot de la famille va à la source ET à toutes ses variations (`reference_family`,
>     lu par `attach_reference`/`detach_reference`, donc par la route, l'outil de l'assistant
>     `set_item_result_file` et `asr_eval_corpus`) ; une PARTIE de la source (piste séparée) et un lot de
>     doubles restent tels quels ; (2) **la meilleure version n'a aucun producteur** — mesuré : ses
>     lignes cpWER/DER partaient sous la clé du pipeline pyannote de la card
>     (`transcriber/apps.py::_speaker_model_key`), alors que ses locuteurs viennent du vote des
>     variations ; la règle commune `best_versions` (dernière fusion réussie qu'aucune étape EN AMONT
>     n'a rejouée depuis ; une version lit les lignes de son passage) range texte ET locuteurs sous la
>     clé vide, que l'indice écarte ; (3) **nommée « Meilleure version »** (`FUSION_LABEL`) dans la
>     face « Évaluation » et dans la ligne du lot — et non plus « Modèle inconnu » ; (4) **comparée à
>     ses variations** : la ligne d'évaluation du lot des variations d'UNE source y ajoute la source
>     (`with_family_source`, lu par `batch_evaluation`, donc par la card mère et l'API) — aucun gabarit
>     neuf. Gardes : `tests_result_evaluation` (famille, lot des variations, clé vide et libellé, avec
>     contre-épreuve) et `VariationsOfACardTest` (`best_versions` sur tout pipeline réel qui fusionne).
>     Même jour, corrigé : le menu ⬇ d'un lot offrait les FORMATS de l'archive (txt, srt…) sans aucun
>     résultat — ils suivent désormais la règle de l'archive (`export_formats.lot_menu`).
>     ✅ *(relevé du 2026-12-26 : livré le 23/12 (`56ea3d1db`), la classe est la famille du tirage.)*
> L'Anonymizer (« auto » dans une liste, mesuré : le tirage commun ignore les classes demandées)
>     est laissé tel quel sur décision de Fabien (« on y revient après ») ; la conversion des lots
>     d'évaluation existants dans la forme du plan (décision (3) du 2026-12-08) : ✅ *2026-12-31*, un par un, sur accord
>     (`align_variation_lots`, `72c4f1852`) ; les deux lots prêts sont transformés, les autres restent tels quels (§10.12, marche 3).
>   - ⏳ La refusion des parties (`composes_derived`, le Composer) ramenée sous la même étape, sans
>     rien casser.
>   - ✅ **Le menu à plusieurs valeurs de la ⚙ — livrable 5, partie (1)** (2026-12-23 ; décision de
>     Fabien du même jour : *un* menu, sa version et non un lien à part). Un choix qui garde une liste
>     (`Param.several`) se règle dans la ⚙ de la source, dans la section de son étape : menu fermé =
>     ses étiquettes ; ouvert = « Auto (un modèle) » (exclusif, le comportement d'avant et sa
>     prévision), « Auto (plusieurs modèles) », puis les modèles à COCHER (recherche, ▾ — la forme
>     compacte de la multi-sélection, `_bindCompact`/`_paintPicked`, réutilisée). Un modèle : pas de
>     lot ; plusieurs, ou l'auto à plusieurs : le plan, dit sous le menu (« une variation par modèle,
>     puis la Meilleure version » ; le nombre suit le curseur — Q1-Q3 du 2026-12-09). Le `<select>`
>     reste l'UNIQUE porteur de la valeur (nom, `read`, `heldMeans`) ; une liste s'y tient par une
>     option cachée qui vaut son JSON, que `posted_several` relit. Ce que la règle lit d'une liste,
>     aligné sur le serveur : une condition (`show_if`) demande « l'une de » (`condition_met`) ; une
>     borne de capacité `reads` ne grise que si AUCUN modèle choisi ne lit le réglage, chacun connu —
>     toute autre borne se pose par variation au lancement (`severalCaps`).
>     **Défaut de perte corrigé** (mesuré à la lecture puis au navigateur) : la liste arrivée par
>     l'endpoint du catalogue se réduisait à « auto » (`String(["a","b"])` = « a,b », introuvable)
>     et l'enregistrement suivant l'écrasait en silence (`_bindOptionSources.fill`, `apply`).
>     **Défaut trouvé par le geste** : la page du Transcriber répondait 500 dès qu'une card tenait une
>     liste — sa méta de lot mettait les valeurs dans un `set` (`transcriber/views.py::_common`) ;
>     atteignable depuis le 2026-12-21 par l'API et l'assistant.
>     **L'Anonymizer** : on y COCHE plusieurs détecteurs (l'union, rien d'écarté) ; « Auto (plusieurs
>     modèles) » n'y est pas offert — `Param.several_auto=False`, une DÉCLARATION, refusée aussi à la
>     porte serveur (`schema_refusals`) pour l'API, l'assistant et le Studio : le tirage commun ignore
>     les classes, et l'« auto » de l'app est déjà sa couverture mesurée (« on y revient après »).
>     → *Remplacé le soir même (2026-12-23) : « Auto (plusieurs modèles) » y est offert et COMBINE dans
>     la card (`Param.auto_combines`) — voir « Anonymizer — DÉCIDÉ » plus bas, ✅ livré.
>     `several_auto`, resté sans déclarant, est retiré du schéma, de la porte et du menu le même soir
>     (accord de Fabien, `REMOVAL_LEDGER R320`).*
>     Gardes : `tests_cap_from_js.SeveralValuesMenuTest` (V8 : valeur ↔ choix, clic, note, condition
>     et borne à parité serveur), `tests_item_settings_contract` (la porte ; la page rend une card qui
>     tient une liste), le geste navigateur dans `<app>.settings` (`ui_smoke._several_values_gesture` :
>     cocher deux modèles, enregistrer, recharger, ROUVRIR, « Auto (un modèle) ») ; contre-épreuves
>     rouges (règles neutralisées ; le JS de HEAD ; le seul correctif de réouverture retiré).
>     ⏳ Partie (2) — les étapes jouées par le lot et la forme d'une card selon son rôle : la
>     cartographie des lots est faite, la décision est à Fabien (forme universelle d'une card).
>   - 📋 **L'Anonymizer : ce qui compare déjà, mesuré le 2026-12-23** (relu pour la demande de Fabien :
>     *« reproduire par lot de comparaison automatisé ce qu'on a fait à travers des tests de
>     combinaison de modèles »*). (a) Les combinaisons par classe viennent du BANC, détecteur SEUL :
>     `bench --task detect-recall --record` (plaques, 320 images de 4 caméras, 2026-10-10 : EgoBlur
>     59,7 %, SAM3 41,7 %, RT-DETR 40,1 %, YOLO plaques 9,8-17,7 %), `detect-boxes` (visages, WIDER
>     FACE, 19 détecteurs, 2026-10-11) ; lues par `measured_miss_rates` (→ `measured_recalls` le soir même) → `couvrir_classes`, avec les
>     arbitrages déclarés de l'app (`MODELS_PER_CLASS_STEPS`, `RECALL_FLOOR`, la spécialisation) et les
>     seuils mesurés (visages 0,15, plancher 0,05, échelle propre d'EgoBlur, plaques non étalonnées sur
>     LPR v11). L'union EgoBlur + RT-DETR (65,0 %) a été mesurée hors du banc rangé. (b) Les « 5 lots /
>     20 cards » de ce document (l. 3028, comptés par nom de fichier) : **6 lots** à entrée commune en
>     base, tous du compte 1, créés à la main du 2026-06-05 au 2026-10-06 (`SEQ08-01.mp4` ×8,
>     `biovam.mp4` ×4, une capture ×4 — YOLO visage contre auto —, `IMG-20251123-WA0008.jpg` auto contre
>     SAM3…) : des comparaisons faites à l'œil, sans référence ni mesure — l'Anonymizer n'a pas
>     d'`EvaluationSpec`. ⏳ Pour qu'un lot de comparaison REPRODUISE ces campagnes : une
>     `EvaluationSpec` de détection (rappel par contenant contre une référence portée par la source,
>     le protocole du banc) — ses comptes se diront dans les termes communs, unité `object`, déjà lue par
>     `catalog/outcomes` (2026-12-28 : vrais et faux, positifs et négatifs) ; la meilleure version (l'union)
>     mesurée comme une variation ; la référence
>     plaques des caméras du labo rangée par sa recette ; puis la conversion de ces lots (décision (3)
>     du 2026-12-08). Rien n'est changé au tirage tant que la mesure par lot ne retrouve pas celle du
>     banc.
>   - 🧭 **Décisions de Fabien du 2026-12-23, puis avis du concile du même jour** (six chapeaux, sous
>     son compte, 412 s : blanc Albert gemma-4-31b, rouge ILaaS gemma-4-31b, jaune Albert
>     deepseek-v4-flash, noir Albert gpt-oss-120b, vert local qwen3.8 ; arbitre ILaaS qwen-3.8-27b, qui
>     n'a pas siégé ; dossier et sortie au scratchpad de la session, rien d'autre de rangé).
>     - **Anonymizer — DÉCIDÉ** : aligné sur la cascade commune, la classe comme famille ; défaut
>       « Auto (un modèle) » par classe, « Auto (plusieurs modèles) » sur demande, à condition de ne
>       rien régresser ailleurs (photo `draw_snapshot` avant/après). Un seul chemin, confirmé par la
>       session de notation : la mesure de l'Anonymizer range ses items par classe dans
>       `detail['families']` avec les comptes par item (`internal_quality.py:47`, écrivains à imiter
>       `bench.py:1300` et `code_bench.py:652-666`), au lieu de coder la classe dans le NOM de la
>       métrique (`miss_metric(cls)`) ; l'étage des notes tierces par famille
>       (`model_selector._family_score`) ne note personne pour une classe, sans effet. Concile :
>       alignement soutenu par quatre chapeaux sur cinq ; le noir voulait garder l'existant en défaut
>       par crainte qu'aucun modèle ne soit tiré — infondé, la cascade finit par la taille ;
>       vérification proposée : rappel par classe non décroissant et nombre de modèles par classe à
>       curseur max non décroissant (l'auto actuel monte à 3 par classe sans qu'on le demande, ⚠ c'est
>       la différence que la photo dira).
>       ✅ **Livré le 2026-12-23** (accord de Fabien : « Pour l'Anonymizer, oui c'est ok. Tant qu'un
>       réglage (qualité élevée + auto multi-modèle) revient au comportement actuel »).
>       (1) La mesure rangée par classe : les bancs de rappel écrivent `per_item` et `families`
>       (`model_coverage.class_measure_detail`, la classe par son nom commun `class_family`) ; les
>       35 lignes d'avant (19 `miss_face` de `boxes_iou50_v1`, 16 `miss_license_plate` de
>       `containment_v1`) les reçoivent par la migration `model_manager/0038`, à jouer.
>       (2) `couvrir_classes` lit le rappel par l'étage « mesure interne » de la cascade, la classe
>       comme famille (`measured_recalls` → `model_selector._quality_ladder(family=…)`) ;
>       `measured_miss_rates` est retiré (`REMOVAL_LEDGER R319`). Une règle change, celle de la
>       cascade : une classe mesurée EN PARTIE classe ses mesurés d'abord (avant : seulement si
>       TOUS ses candidats l'étaient). Et un détecteur mesuré sur plusieurs classes se classe enfin
>       par classe : lue par le seul nom de la métrique, la cascade voyait deux échelles et
>       s'abstenait. Le curseur, le plancher de rappel et la spécialisation sont inchangés.
>       (3) « auto » = UN détecteur par classe ; `["auto"]` (« Auto (plusieurs modèles) ») = le
>       nombre du curseur (`models_per_class_for`), COMBINÉ dans la card — l'option commune
>       `Param.auto_combines` (la décision du 2026-12-09) : `["auto"]` seul ne fait pas de lot ;
>       avec des modèles cochés, c'est une variation de plus, qui combine. La note sous le menu le
>       dit. Ce que la card combinera est prévu sous le menu dans les deux cas
>       (`tasks.classes_forecast`). Un modèle DÉSIGNÉ que la couverture complète prend un modèle
>       par classe manquante.
>       *Corrigé le 2026-12-24 au soir — la dernière phrase ci-dessus était inexacte, et une première
>       correction du matin l'était encore (Fabien : « on a toujours eu le choix du modèle
>       indépendamment des classes sélectionnées […] ce qui a changé récemment, c'est la combinaison
>       de modèles […] c'est exactement ce qu'il ne faut pas perdre »). Relu en entier
>       (`tasks._detection_kwargs`, l. 584-770 ; `utils/model_selector.py:101` ;
>       `model_coverage.couvrir_classes`). Ce qui tourne selon le menu « Modèle », en mode Classes :*
>       - *un modèle CHOISI tourne seul, quels que soient les objets cochés (`:734-741`). La page grise
>         les objets qu'il ne voit pas (`views._class_coverage_meta`), et le lancement le refuse s'il
>         n'en voit aucun (`_refuse_blind_model`). Un seul cas le remplace par la couverture : un
>         visage ou une plaque coché qu'il ne voit pas (`:669-670`, garde ancienne, resserrée le
>         2026-10-15, dite à la console) — 0 card sur 53 dans ce cas, mesuré le 2026-12-24.
>         ✅ **Ce cas est RETIRÉ le 2026-12-24 au soir** (Fabien : « Ok pour 2 ») : un modèle choisi
>         tourne toujours seul, et la console NOMME les objets cochés qu'il ne cherchera pas
>         (`REMOVAL_LEDGER R322`, garde `tests_model_keys.DesignatedModelAgainstCoverageTest`) ;*
>       - *« Auto (un modèle) », le défaut : le meilleur détecteur par objet coché. Des objets qui
>         demandent des détecteurs différents (visage, plaque, voiture) tournent ENSEMBLE dans la
>         même tâche, zones unies image par image (`:689-705`) — cette combinaison n'a pas bougé ;*
>       - *« Auto (plusieurs modèles) » : en plus, PLUSIEURS détecteurs par objet selon le curseur
>         (1 jusqu'à 33, 2 jusqu'à 66, 3 au-delà — `model_config.MODELS_PER_CLASS_STEPS`). C'est ce
>         que « auto » faisait avant le 23/12, à l'identique (photo ci-dessous) ;*
>       - *plusieurs modèles COCHÉS : une variation par modèle, puis la fusion (plan d'essais).*
>
>       *En mode Description, « auto » passe par le routeur (`_routed_description`) : un concept
>       qu'un détecteur dédié couvre suit la même règle (un ou plusieurs par objet), le reste va à
>       SAM3 ; un modèle à description choisi cherche tout, seul.*
>       ⚠ *Ce que le 23/12 a changé pour l'EXISTANT, mesuré le 2026-12-24 (lecture seule) : les 38
>       cards restées sur « auto » (17 en Classes, 21 en Description) ont toutes un curseur ≥ 50 ;
>       relancées, elles passent de 2 ou 3 détecteurs par objet à 1. La capacité n'est pas perdue,
>       mais ces cards ne la retrouvent qu'en passant à « Auto (plusieurs modèles) ».*
>       ✅ **Converties le 2026-12-24 au soir** (Fabien : « Il faut mettre les cards en auto
>       multi-modèles pour que le réglage respecte ce qui a été lancé »). Mesuré avant : les 38 ont
>       tourné avant le 23/12 (la dernière le 03/11) ou n'ont jamais été lancées (4). 36 passent à
>       `["auto"]` ; 2 cards de DOCUMENT sont laissées (#2297, #2336 : leur détection est celle du
>       texte, ce réglage ne les concerne pas). La photo de l'étape de détection prend la même
>       valeur (`process_runs.settle_setting`, 32 lignes) : aucune étape ne passe « périmée », aucun
>       état de card ne change (relu après). Les versions gardées ne sont pas réécrites — elles
>       disent « auto », au sens de leur date. Copie de l'avant :
>       `logs/anonymizer_auto_several_2026-12-24.json`.
>       Hors de la card, la couverture garde la combinaison : le floutage d'AFFICHAGE du
>       cam_analyzer (`display_anonymization.detectors_for`, son profil n'a pas le réglage) et le
>       tableau des crans du rapport (`build_anonymizer_report.selection_rows`) passent `several=True`
>       — trouvé par la revérification du soir, ils étaient tombés à un détecteur par classe.
>       Seule la mesure RANGÉE sous la classe la classe (`ladder.restriction`, même revérification) :
>       faute de famille, la cascade retombe sur la mesure entière, qui pouvait être celle d'une autre
>       classe (lignes non rangées, avant la migration).
>       ⚠ Limite connue, non tranchée : deux protocoles de banc sur UNE classe (`containment_v1` et
>       `boxes_iou50_v1` écrivent la même métrique et la même famille) font deux échelles, et la
>       cascade s'abstient (« UNE échelle ou aucune ») là où l'ancienne lecture prenait le groupe le
>       plus peuplé. Aucune classe n'est dans ce cas aujourd'hui (visages en boîtes, plaques en
>       contenant) ; le jour où une plaque passe au banc des boîtes, la classe perd son classement.
>       *Remesuré le 2026-12-24 au soir (lecture seule) : le cas n'existe pas dans les données. Les 19
>       détecteurs de visages installés sont tous mesurés sur UNE population (`boxes_iou50_v1`), les
>       16 de plaques sur UNE autre (`containment_v1`) ; `measured_recalls` les classe tous. Une
>       précision du matin (« un jeu ajouté fait deux populations ») décrivait un risque à venir.*
>       **L'alignement sur la cascade, demandé par Fabien le 2026-12-24** (*« Au lieu de laisser
>       changer de niveau de cascade, on prend les modèles qui sont au niveau le plus élevé de la
>       cascade et on complète si d'autres modèles ont des notes de comparaison a priori sur de
>       nouveaux modèles qui n'ont pas d'évaluation interne […] C'est ce principe qui règle le
>       problème. Vérifie bien que c'est aligné »*). Relu au code et mesuré :
>       - la couverture a déjà cette FORME : les mesurés d'abord, les autres à leur suite
>         (`couvrir_classes._measured_recall`, `model_coverage.py:435-441`) ;
>       - ⏳ mais « les autres » n'y sont pas rangés par la cascade. Pour un objet sans mesure WAMA
>         (personne, voiture : 13 candidats, 0 mesuré), la couverture départage par la préférence du
>         curseur (segmentation, lettre de taille) puis par l'a priori ou la mémoire (`_departage`,
>         `:404-411`). Elle ne lit pas les notes tierces que la cascade lit : 6 des 13 portent une
>         note COCO en boîtes (l'étage « échelle la plus partagée » les classe), 5 une note en
>         masques (autre échelle), 2 aucune. Écart à ramener : ranger les non mesurés par les étages
>         suivants de la cascade ;
>       - ⏳ dans le sélecteur commun, le principe n'est pas construit sous cette forme. Un seul étage
>         classe (`model_selector._quality_ladder`, « un étage classe s'il compare ») ; un modèle
>         qu'il ne note pas est seulement BORNÉ (`unrated_verdicts`), tiré s'il gagne même au pire.
>         Le complément — ce que les étages inférieurs disent de lui et des modèles classés — est
>         consigné « proposé, non construit » depuis le 2026-12-20 (`PROSPECTION_PIPELINE`, « La
>         CASCADE »). Mesuré sur la photo des tirages du 2026-12-24 (5 604 tirages) : Gemma 4 31B
>         est tiré en légende d'image par sa note tierce (règle des tâches secondaires du 18/12 ;
>         aucune mesure WAMA de cette tâche), en traduction par sa mesure WAMA (FLORES+, 20/12), pour
>         la seconde lecture du Reader par l'indice unifié ou le rang centile, pour les rôles de
>         développement par un banc tiers — jamais « en complément » de modèles mesurés. À
>         construire au sélecteur commun, photo avant/après ; la couverture le lira ensuite.
>         ✅ **Sens confirmé par Fabien le 2026-12-24 au soir** (« oui c'est bien ça ») : un modèle
>         sans mesure se place parmi les mesurés par l'étage inférieur où lui et eux sont notés
>         ensemble. Le complément du 20/12 passe de proposition à DÉCISION ; il est confié à la
>         session de notation (sélecteur commun), aucune variante propre à l'Anonymizer.
>       ⚠ Le manifeste de l'app et la jumelle `anonymizer_01` ne portent ni `several` ni
>       `auto_combines` : la projection manifeste → générateur → jumelle reste au livrable 6.
>       **Photo avant/après** (transaction annulée, base inchangée à l'empreinte près) : sur 45
>       tirages (9 jeux de classes × 5 crans), « Auto (plusieurs modèles) » = l'avant, **0
>       différence** ; « auto » : 27 différences, toutes des RETRAITS (3 → 1, 6 → 2, 9 → 3 aux crans
>       50 à 100), jamais un autre premier modèle ; crans 0 et 25 inchangés. `draw_snapshot` : 4
>       tirages de l'assistant sur 5 604 ont changé pendant les 20 min de la photo, sans rapport
>       (mesuré : la même valeur sans la reprise des lignes).
>       ⏳ La spécialisation (`_departage`) n'est pas encore une étape de la cascade : une seconde
>       marche possible.
>     - **Précision de Fabien du 2026-12-23 sur le modèle neuf** : *« Le lot d'évaluation sert déjà
>       de mesure au modèle neuf, à condition d'avoir un dataset d'évaluation et non seulement un
>       lot d'accord des modèles. C'est le lot d'évaluation qui tourne la nuit pour un nouveau
>       modèle entré dans WAMA. »* La concordance a priori ↔ mesure ne vaut donc que pour une tâche
>       SANS jeu d'évaluation. ⏳ Plus tard : dire à l'utilisateur quels modèles sont les meilleurs
>       pour son usage, sans surcharger l'interface (présentation non décidée).
>     - ⏳ `decision:modele-neuf-face-aux-mesures` **Modèle neuf face aux modèles mesurés — piste de Fabien, ⏳ à discuter** : sur les modèles
>       qui ont À LA FOIS une mesure interne et des notes a priori, vérifier que les étages a priori
>       les classent dans le même ordre que la mesure ; là seulement, placer le neuf par ses notes a
>       priori et l'admettre au banc d'un lot. Des rangs, jamais des valeurs : pas de mélange
>       d'échelles (§0). Rappel du constat : dès que deux modèles sont mesurés, le neuf ne gagne l'auto
>       que par le coût (`model_selector.py:671`, `unrated_verdicts`), le temps de sa mesure. Concile
>       (arbitre) : cette piste, « sans inversion » sur au moins 3 modèles portant les deux notes, PAR
>       TÂCHE (famille en repli) et PAR ÉTAGE, admission au BANC d'un lot d'évaluation seulement, pas
>       au tirage auto, chaque admission journalisée ; le noir préférait ne rien ajouter, le vert
>       proposait que le lot d'évaluation SOIT la mesure du neuf (aucun seuil). Manque : des données
>       de concordance réelles — à mesurer avant de fixer le seuil.
>     - **Tirage universel d'un lot de comparaison/évaluation — ⏳** (règles de Fabien : évaluation
>       manuelle sans mesure → les meilleurs a priori ; nuit → tous ; tout mesuré → auto sur la
>       qualité ; l'utilisateur choisit toujours ; même forme qu'un lot multi-modèles). Concile : une
>       seule fonction, `draw_several` étendue d'un mode « les N meilleurs a priori parmi les
>       non-mesurés » (`missing_cells`) ; le message « Mise en concurrence des modèles : nombre et
>       liste » quand la composition n'est pas triviale ; le sous-menu du nombre, défaut « selon le
>       curseur ». Manque : la répartition de N quand mesurés et non-mesurés cohabitent.

**Marche 2 — le Reader, premier adoptant**
- `ReadingItem` adopte le mixin (migration additive) ; `backend` déclaré `varies`, `read` aussi.
- `best_version` sur la source, `composes_derived` (sa liste des lectures laissées de côté) : la page
  et les lectures ACTIVES assemblées par un modèle de vision (protocole mesuré, +5,9 points) ; écrit
  `result_text` et les propositions ; `format` et `analyze` lisent ce texte (`function_specs.py:186-189`)
  et passent en aval de `best_version`.
- Une `EvaluationSpec` du Reader (absente) : la référence portée par la source mesure chaque variation
  ET la meilleure version, comparées dans la même vue d'accord.
- **Retrait de la Seconde lecture, APRÈS** que le banc rejoué par le pipeline retrouve ≈ 0,53 :
  champs `second_reading` / `second_model` / `second_text` par le retrait en DEUX TEMPS
  (`column_retirement.DetachField` puis `DropRetiredColumns`, `:42, 81` — un `RemoveField` simple a mis
  `/anonymizer_01/` en 500 en service, `ROUTE §S:3556`), `SECOND_READER_SPEC` / `VISION_SPEC`, process
  et fonction `second_read`, `_second_read` / `_judged` / `_draw_second_reader`, `reader.js:246`
  (+ `staticfiles`), `manifests/functions/reader.second_read.json`, `SecondReadingTest`,
  `judge_readings` et `text_proposals.judged` et leurs tests (`tests_text_proposals.py:141-170`) s'ils
  n'ont plus d'appelant, la source `second_reading` (les propositions déjà rangées sous elle restent
  lisibles : décision au moment du retrait, comptées d'abord), `tests_text_proposals.py:303` (qui
  l'emprunte comme « autre producteur ») ; la jumelle `reader_01` ; `REMOVAL_LEDGER` ; docs.

**Marche 3 — le script d'alignement** (`manage.py align_variation_lots`, à blanc par défaut, `--apply`
sur décision ; toutes les apps recensées, seules les ADOPTANTES transformées) :
- **Même entrée** = l'entrée DÉCLARÉE (`batch_identity.element_entry:89`, texte compris — sinon les
  lots des apps à prompt sont invisibles), sa COUPE (`media_cut.card_kept:156`), ses ports en plus
  (`ElementInput`) et l'empreinte du contenu — jamais le seul nom de fichier.
- **Listés, pas transformés** : lots mélangés ; cards à résultat IMPORTÉ (`attach_result`, rien à
  rejouer) ; références qui diffèrent d'une card à l'autre ; deux cards de même configuration
  (copies faites à la main ; la répétabilité passe désormais par « répéter N fois », les K cards
  identiques étant écartées, `WAMA_COLLABORATION:1756-1758`) ou d'un réglage hors plan (les `config_params` du
  Transcriber comptent `hotwords`, `clean_mode`…, `transcriber/apps.py:169-170`).
- **Transformés** : une source neuve (copie d'une card, sorties vidées) qui porte l'entrée, la référence,
  le plan REMPLI et prend la place du lot dans la file ; les cards existantes en `variation` sous elle,
  rôles calculés par la fonction de (3) — un ▶ ne redérive rien ; rien n'est effacé, mesures et
  révisions restent sur leurs cards.
- ✅ **Écrit le 2026-12-31** (`common/services/lot_alignment.py`, commande `align_variation_lots`) : la liste par défaut ; un
  lot ne se transforme que NOMMÉ (`--apply transcriber:442`), et se rend (`--revert <compte rendu>`). *Une seule règle* : les
  variations que la source ferait naître sont exactement les cards du lot, une pour une — la combinaison jamais jouée,
  « à trancher au moment du script », fait donc rester le lot. *Rien ne bouge* : le lot garde son numéro, son nom et ses
  cards ; UNE card naît, la source, à sa place dans la file ; les cards disent qu'elles en viennent. *Mesuré ce jour-là, en
  lecture seule* : 53 lots portent une même entrée, **2 sont prêts** (Transcriber 442 et 443) ; 51 restent : réglage qu'une
  card ne tient pas en plusieurs valeurs (11), combinaisons jamais jouées (16), cards équivalentes (9), copies (5), app sans
  lien de famille (7), autres fichiers reçus (2), modèle « Auto » (1).
- ✅ **Les deux lots prêts sont transformés le 2026-12-31**, sur l'accord de Fabien : 442 → source 7081, 443 → source 7082 (comptes rendus
  dans `logs/lot_alignment/`). *La première fusion prend les variations qui ont déjà rendu* (`batch_plan._already_rendered`) : le ▶
  de la source relançait tout, puisque « tous à jour → tous ». Une variation dont il manque une étape la joue ; une fois la fusion
  rendue, un ▶ redemande tout. Et le ▶ de la seule étape « Meilleure version » fusionne ce qui existe, sans rien rejouer.

> ⚠ **Mesuré le 2026-12-24 sur la base réelle, AVANT d'écrire le script (lecture seule) — ⏳ décision de
> Fabien.** Le plan d'essais ne porte aujourd'hui que le réglage de MODÈLE : `Param.several` est déduit
> d'un `select` gardé en colonne JSON (`param_schema.py:536`), et seuls `Transcript.backend` et
> `Media.model_to_use` le sont ; `Param.factor` (D-a) n'existe plus dans le code. Or les lots
> d'évaluation existants varient d'AUTRES réglages : sur les 109 lots du Transcriber, 35 portent
> plusieurs cards d'une même entrée, et AUCUN ne tient dans un plan « modèle seul » — 28 diffèrent par
> `level_speech`, `vad_mode`, `preprocess_audio` ou `language_mode` (colonnes à une valeur,
> `transcriber/models.py:43, 57, 116, 122`), dont 11 où le modèle ne varie même pas ; 5 par un réglage
> hors de `config_params` (`enable_diarization`, `generate_summary`, `verify_coherence`) ; 1 est fait de
> copies. 28 des 35 sont au compte du corpus d'évaluation (`asr_eval_corpus`, qui crée un lot par
> fichier). Anonymizer : 4 lots d'une même entrée sur 27, tous différents hors plan. Le script, écrit
> tel que spécifié ci-dessus (« d'un réglage hors plan : listés, pas transformés »), ne transformerait
> donc RIEN. Trois voies : (a) élargir d'abord le plan aux réglages de `config_params` (plusieurs valeurs
> pour un booléen ou un choix : colonnes, lecteurs, ⚙), puis le script et `asr_eval_corpus` — 28 lots
> deviennent transformables, s'ils forment bien le PRODUIT de leurs valeurs (non mesuré) ; (b) écrire le
> script tel quel, qui liste sans transformer ; (c) laisser les lots existants dans leur forme — ils sont
> déjà mesurés et comparés par la même ligne « Évaluation » — et ne faire naître en plan que les lots
> neufs où seul le modèle varie. Rien n'est écrit en attendant.
>
> → **Décision de Fabien du 2026-12-25 : la voie (a).** *« C'était prévu qu'un lot d'évaluation permette
> aussi d'évaluer des pré-traitements différents et/ou post-traitements différents. La card source
> permet dans ce cas, pour les exemples du nivellement, de l'enhancement, du VAD, d'activer/désactiver
> (avec/sans), voire d'appliquer des valeurs différentes de certains réglages, ce qui pourra être
> sûrement très utile dans le monde Lab. »* — universel, aligné, schéma-driven.
>
> **Mesuré le même jour, en lecture seule, avant d'écrire** :
> - **La règle écrite le 2026-12-09 couvre le réel.** « Les réglages qui peuvent prendre plusieurs
>   valeurs se DÉDUISENT : ceux qui périment un process (`Param.stales`) ou en sont l'interrupteur
>   (`ProcessSpec.toggle`) » : sur les 39 lots « même entrée » du Transcriber et de l'Anonymizer, AUCUN
>   réglage qui diffère n'échappe à cette règle (`AppPipeline.watched_of` + `spec.toggle`, rejoués sur
>   chaque lot).
> - **Ce que la règle désigne, sur les dix apps réelles** : 15 à 36 réglages par app — 39 interrupteurs
>   ou cases (colonne booléenne), 39 choix fixes et 28 choix de catalogue (colonne texte), une
>   soixantaine de nombres (entier, décimal), des textes ; seuls deux gardent déjà une liste
>   (`Transcript.backend`, `Media.model_to_use`, colonne JSON). `Param.several` ne se déduit aujourd'hui
>   que d'un `select` en colonne JSON (`param_schema.py:538`).
> - **Les lots existants ne sont PAS des produits.** Le plan fait naître le PRODUIT des valeurs
>   (`derived_cards.variation_parts`) ; sur les 35 lots « même entrée » du Transcriber, 2 seulement le
>   sont (un seul réglage, deux valeurs). Les autres en sont une partie : 6 combinaisons sur 8
>   (`level_speech` × `preprocess_audio` × `vad_mode`, 9 lots — ~~le nivellement n'a lieu que sous le
>   prétraitement~~ *corrigé le soir même : c'est l'inverse, le débruitage IMPOSE le nivellement,
>   `ProcessSpec.required_by_steps`, `transcriber/function_specs.py:222` ; voir la seconde mesure plus
>   bas*), 14 sur 30, 22 sur 108, 28 sur 352… Cause lue au
>   code : `asr_eval_corpus` AJOUTE au lot d'un fichier, à chaque appel, une configuration croisée avec
>   les moteurs demandés (`post_batches`, l.738-790) — un lot est l'accumulation de plusieurs appels.
>   Anonymizer : 4 lots, de 2 sur 32 à 7 sur 27 648. ⇒ Le script d'alignement ne pourra pas rendre ces
>   lots par un plan « produit » sans faire naître les combinaisons jamais jouées : à trancher au
>   moment du script, pas avant.
> - **Le coût de « la liste à la place de la valeur »** (Q2 du 2026-12-09, nuit) : la colonne d'un
>   interrupteur ou d'un nombre ne garde pas une liste. La rendre capable, comme `backend`, c'est une
>   migration NON additive par réglage (`to_jsonb` : le code en service n'écrit plus tant qu'il n'est
>   pas relancé) et chaque lecteur du champ à reprendre — 16 à 26 lignes par réglage pour les quatre
>   du Transcriber (`level_speech`, `preprocess_audio`, `vad_mode`, `language_mode`), et un lecteur
>   oublié lit `[True, False]` comme « vrai » sans rien dire. ⏳ **Décision de Fabien demandée le
>   2026-12-25 sur l'ENDROIT où la source garde ses listes** (colonne du réglage, réglage par réglage,
>   ou une colonne commune de la card source) — rien n'est écrit avant.
>
> **Seconde mesure, le 2026-12-25 au soir** (Fabien : *« Je ne suis pas sûr de ce que tu indiques. Sois
> encore plus explicite et demande son avis au concile pour étayer. Vérifies le fonctionnement en
> profondeur pour ne rien réinventer d'inutile. »*) — code relu en entier (`derived_cards.py`, la porte
> et la déduction de `param_schema.py`, `batch_plan.py` l.60-160 et 862-972, `batch_settings.py`,
> `revisions.settings_snapshot`, `batch_views.py` l.60-300), base comptée en lecture seule :
> - **Deux affirmations du matin étaient FAUSSES, corrigées ici.** ① « Une colonne commune vaut pour
>   toutes les apps d'un coup, Lab compris » : le lien card → card (`DerivedCardMixin`) n'est que sur
>   3 des 10 apps média (transcriber, anonymizer, composer), l'étape de fusion sur 2, et le Lab
>   (cam_analyzer, face_analyzer) comme le monde Data n'ont ni ce lien, ni pipeline de cette sorte
>   (`APP_PIPELINES` : aucune entrée), ni les briques de card, de lot et de schéma. Toute autre app a
>   besoin d'abord du lien (migration additive), quel que soit l'endroit des listes ; le Lab, de son
>   portage. ② « Aucun lecteur à reprendre » : les lecteurs qui AGISSENT restent intacts, mais tout ce
>   qui MONTRE ou TRANSPORTE la valeur d'un réglage devrait connaître le second endroit (voir plus bas).
> - **Ce qui est déjà général, donc à ne pas refaire** : tout ce qui suit `several_settings`
>   (`derived_cards.py:386`, l'accesseur unique). `batch_plan.varies_because` (l.85) fait déjà varier
>   une étape par un réglage surveillé, par son INTERRUPTEUR (l.102) et par héritage de l'amont ;
>   `variation_parts` fait le produit, `derive_cards` pose les valeurs de chaque variation dans ses
>   propres colonnes ; le rôle, le prêt des sorties d'amont, l'attente et la fusion ne lisent pas le
>   type du réglage. Seule l'ENTRÉE est limitée aux choix : la déduction (`param_schema.py:538`), la
>   porte (`posted_several`, l.1876 et 2091 : `select` seul), `several_values` (`auto_model.py:769` :
>   rend des textes, `True` → 'True') et le menu ⚙ (deux lignes « Auto » dès qu'une option `auto`
>   existe — celle du VAD veut dire autre chose).
> - **Le chemin construit n'a pas encore servi en vrai** : sur 531 transcriptions, aucune ne tient une
>   liste et aucune variation n'existe en base ; 36 des 60 cards de l'Anonymizer tiennent `["auto"]`
>   (la combinaison dans la card, sans variation). Tests et gestes navigateur seulement.
> - **Les lots existants, comptés sur leur configuration EFFECTIVE** (un interrupteur par ce que le
>   pipeline en fait — `switched_on`, donc imposé compris —, un réglage lu par aucune étape qui a lieu
>   compté « sans objet » ; cards fantômes en mémoire, jamais sauvées) : 2 lots sur 34 sont le produit
>   complet ; les 9 lots `level_speech` × `preprocess_audio` × `vad_mode` tiennent 5 combinaisons
>   effectives sur 6 (6 cards dont deux équivalentes : nivellement décoché ou coché sous le débruitage) ;
>   puis 14 sur 30, 22 sur 108, 23 sur 120, 27 sur 186. Aucune configuration hors du produit.
> - **Le coût réel du côté de l'APP, pour la colonne du réglage** (la voie de `backend`) : le commit qui
>   l'a construite (`ff8141366`) a touché 8 fichiers communs et 3 du Transcriber (43 lignes). Pour
>   `preprocess_audio` : `views.py:107` (le choix de la tâche), l.389 et 436 (transport), le gabarit de
>   card l.54, `workers.py:454` et 679 ; pour `vad_mode` : `workers.py:477`. Une valeur seule se lit
>   comme avant (`to_jsonb` garde `true`, une clé, un nombre) ; seule une LISTE demande un lecteur
>   repris. La colonne perd son type au modèle : le schéma ne déduit plus « interrupteur » d'un
>   `BooleanField` (`_django_field_to_param`, l.461), il faut le déclarer.
> - **Les autres rangements existants, relus** : `BatchSettings` (`common/models.py:1958`, une ligne
>   par LOT, la référence que la mère pose sur ses filles) ne convient pas — le lot des variations
>   naît au lancement (décision du 09/12), et une ligne y veut dire « le lot a une référence »
>   (`references_for`, le bouton ↓) ; le conteneur `options` (`revisions.OPTIONS_CONTAINER`) garde les
>   réglages SANS colonne (converter, apps générées), pas une seconde valeur d'un réglage qui en a une.
>
> **Avis du concile du 2026-12-25** (six chapeaux, 505 s ; dossier : les cinq décisions écrites et douze
> faits mesurés ; quatre avis sur cinq — faits et critique par Albert gemma-4-31b-it, intuition et idées
> par ILaaS gemma-4-31b ; le chapeau jaune en échec, le modèle local n'a pas répondu en 3 min ; arbitre
> ILaaS qwen-3.8-27b, qui a demandé un outil refusé) :
> - *Q1, où la source garde ses listes* : unanimes pour une colonne JSON additive sur la card source
>   (`{réglage: [valeurs]}`), la colonne du réglage gardant une valeur simple, `several_settings` lisant
>   d'abord la nouvelle colonne. Raisons : pas de migration non additive, aucun lecteur qui prendrait
>   `[True, False]` pour « vrai ». Ils le disent eux-mêmes : écart à la lettre de la décision du 09/12,
>   à accepter par Fabien ; risque de désaccord entre la valeur simple et la liste.
> - *Q2, produit ou configurations choisies* : garder le PRODUIT, et permettre d'en écarter des
>   combinaisons avant le lancement ; le script d'alignement ne crée pas les combinaisons jamais jouées
>   (arbitre) — deux avis préféraient les créer désactivées (`card_activity`).
> - *Q3* : commencer par le VAD (son « auto » est le cas ambigu), puis nivellement et débruitage ;
>   « universel » = le moteur commun accepte tout réglage, chaque app l'active par son lien additif.
> - ⚠ **Limites, confrontées au code** : les quatre avis viennent du MÊME modèle servi par deux
>   fournisseurs — leur accord n'est pas quatre voix. « Convertir la colonne casserait immédiatement
>   tous les lecteurs » est faux tel quel (une valeur seule se lit comme avant ; c'est l'ÉCRITURE du
>   code d'avant la relance qui casse, et la lecture d'une LISTE). « Il suffit de rediriger
>   l'accesseur » est faux aussi : la porte (`held`), l'ouverture et l'enregistrement de la ⚙ (les vues
>   de l'app écrivent leurs valeurs à la main, `transcriber/views.py:389`), les pastilles
>   (`card_chips.display_value`), la photo d'une version (`settings_snapshot`), la ⚙ de lot
>   (`held_settings`), la mesure (`measures.py:322`) et la relève d'un modèle (`succession.py:89`)
>   lisent aujourd'hui la liste DANS la colonne. Le concile n'a pas pesé que `backend` et
>   `model_to_use` resteraient alors sur l'autre chemin, ni que Fabien avait choisi « (a) convertir la
>   colonne en JSON » le 2026-12-21.
> - ✅ **Décision de Fabien du 2026-12-26 : la voie 1** — *« Ok pour la voie 1. C'est l'alignement avec ce
>   qu'on a fait pour les modèles en modifiant le type de colonne des réglages pour porter plusieurs
>   valeurs […] On ne prend pas de risque, on vérifie systématiquement avant/après pour n'introduire
>   aucune régression, ne rien casser, ne rien perdre, ne rien oublier »*. Les listes vivent DANS la
>   colonne du réglage, convertie en JSON, comme `backend` le 21/12 : un seul chemin, celui des modèles.
>
> **Ce que la voie 1 exige, et l'ordre retenu (2026-12-26).** Une colonne dont le TYPE change ne se lit
> pas des deux côtés d'une relance : Django relit une colonne JSON par `json.loads`
> (`JSONField.from_db_value`), qui lève `TypeError` sur le booléen d'une colonne pas encore migrée ; et
> le code d'avant écrit un booléen dans une colonne devenue JSON. Le changement de type d'une colonne se
> pose donc WAMA ARRÊTÉ (modèle et migration ensemble, puis `migrate`, puis relance), jamais dans
> l'arbre d'un WAMA en service. D'où trois livrables :
> 1. 🔄 **l'entrée commune élargie, sans effet sur la base** (2026-12-26, écrit et gardé ; les gestes
>    navigateur attendent un réglage réel, livrable 3) :
>    - *la déduction* — `Param.several` vaut pour tout réglage à UNE valeur (`param_schema.SEVERAL_TYPES` :
>      choix, bouton radio, interrupteur, nombre, curseur) dont la colonne garde une liste (`JSONField`) ;
>      les réglages qui tiennent déjà une liste ou un dictionnaire (`multiselect`, `mapping`, `interval`)
>      n'en sont pas. Mesuré avant d'écrire : des 13 réglages déjà en colonne JSON, seuls
>      `model_to_use` et `backend` sont des choix — aucun autre ne bascule ;
>    - *la porte* — chaque valeur d'une liste est lue dans le TYPE de son réglage (`posted_several`,
>      `_typed_value` : « avec et sans » est `[true, false]`, jamais le texte `'false'`, qui vaudrait
>      vrai), jugée une à une (`schema_refusals` : la valeur refusée est nommée ; `_within_choices`) ;
>      une liste d'une valeur est cette valeur ; `["auto"]` ne veut dire « plusieurs modèles » que pour
>      un choix du CATALOGUE (`options_source`), l'« auto » d'un choix fixe est une valeur comme une
>      autre ; `several_values` garde le type ;
>    - *le plan* — le produit des listes est lu par les règles du pipeline
>      (`derived_cards.effective_combination`, sur une copie jamais enregistrée) : un interrupteur vaut ce
>      que son étape fera (imposée : allumée), un réglage que seules des étapes éteintes lisent ne
>      distingue rien et ne se dit pas dans le rôle ; deux combinaisons qui font la même chose font UNE
>      variation (elles auraient compté deux fois dans la meilleure version). Le réglage qui nomme le
>      modèle n'est jamais fusionné ; une erreur de lecture laisse la combinaison telle quelle ;
>    - *qui joue quoi* — une étape imposée par une autre dont l'interrupteur tient plusieurs valeurs
>      (`required_by_steps`) est jouée par les VARIATIONS quand son propre interrupteur ne l'allume pas
>      partout (`batch_plan.variation_steps`) : jouée par la source, sa sortie aurait été prêtée aux
>      variations « sans » ;
>    - *l'affichage* — une case qui tient ses deux états se lit « avec et sans » au volet et
>      « <réglage> : avec et sans » sur la card (`card_chips.SWITCH_WORDS`), jamais « True + False » ;
>    - *la ⚙* — un choix FIXE à plusieurs valeurs prend la vue des modèles en version sobre (pas de
>      ligne « Auto », « une variation par valeur cochée ») ; un interrupteur reçoit une seconde case
>      « Essayer avec et sans », dans le rendu simple comme en tête de la section de son étape
>      (`wama-params.js`, `_bindBoth` — l'interrupteur reste le seul porteur du réglage).
>    Photo avant/après sur la base réelle (24 modèles de card, la porte sur cinq formes postées de
>    chaque réglage tenu, les plans de tous les lots) : **0 différence**.
>    ⚠ **Phasage, réversible** : la ⚙ ne sait pas encore cocher plusieurs valeurs d'un NOMBRE, d'un
>    curseur, de boutons radio ni d'un interrupteur en deux pastilles (`pills`) — le serveur les
>    accepte (assistant, API, fichier de lot). Les réglages d'échantillonnage (`sampling_*`) et le
>    curseur d'intention restent hors de la déduction : leur vide est une valeur.
> 2. ✅ **les lecteurs du Transcriber devant une liste** (2026-12-26, sans effet sur la base) — mesuré
>    avant d'écrire, sur le pipeline déclaré : quel que soit celui des cinq réglages que la source
>    tient en liste, TOUTE étape qui le lit (son interrupteur, ses réglages surveillés, ce qu'elle
>    impose) est jouée par les variations, qui tiennent une valeur chacune — la glu d'une étape
>    (`_vad_filter_for`, `denoiser`, `_level_step`, `_language_plan`) ne reçoit donc jamais de liste,
>    et n'est pas touchée. `_task_for` rend bien la tâche `transcribe` devant une liste (jamais celle
>    qui remet d'abord le réglage à faux) ; la mesure par configuration passait déjà par `_hashable`
>    (`measures.py:351`) ; les transports JSON de la ⚙ portent une liste telle quelle. Deux lecteurs
>    seulement auraient cassé, corrigés : le libellé d'une configuration dans la table d'évaluation
>    (`result_evaluation._configurations` cherchait la liste comme clé des choix — « oui + non »
>    désormais) et le bilan de `asr_eval_corpus` (une liste mise en colonne). Gardes :
>    `transcriber.tests_pipeline` (chaque étape qui lit un réglage tenu en liste est laissée aux
>    variations) et `transcriber.tests_evaluation`. Restes relevés, sans gravité : le badge
>    « Prétraité » de la card s'affiche pour une source qui tient « avec et sans » ; un réglage tenu
>    en liste qu'AUCUNE étape allumée ne lit (le modèle d'un débruitage éteint) ne fait qu'une
>    variation — comme `["auto"]` quand un seul moteur est disponible ; et un réglage `several`
>    qu'aucune étape ne lit ne ferait rien varier : à garder par un contrat générique au livrable 3.
> 3. 🔄 **le changement de type** de `preprocess_audio`, `denoise_model`, `level_speech`, `vad_mode`,
>    `language_mode` — **préparé et prouvé hors de l'arbre en service le 2026-12-26, PAS encore
>    appliqué** (il se pose au signal de Fabien, WAMA arrêté). Branche `m7-l3-columns` dans un arbre à
>    part (deux commits sur `dev`, cinq fichiers), migration `0043_transcript_settings_several`
>    (`to_jsonb`, réversible). Mesuré :
>    - *le schéma* — photo avant/après des 23 réglages du Transcriber : cinq différences, `several`
>      faux → vrai pour les cinq ; type, défaut, choix et libellés inchangés. Le type et le défaut se
>      DÉCLARENT dans `params.py` : une colonne JSON sans choix se dérive en texte, un défaut
>      appelable en vide (`_django_field_to_param`) ;
>    - *les données* — la migration jouée dans les deux sens sur une copie des 532 cards réelles,
>      dans une base à part : empreinte ligne à ligne identique, valeurs identiques ; au retour,
>      types et défauts d'avant, une liste rendue à sa première valeur ;
>    - *les tests* — 29 modules (1 488 tests) joués des deux côtés et comparés par NOM : aucun rouge
>      propre au changement (deux rouges de `tests_tool_api_coverage` ne tiennent qu'à l'arbre à
>      part : les douze jumelles n'y existent pas, 11 créateurs contre 23) ;
>    - *les gardes* — le geste entier par la route de la ⚙ (`tests_pipeline`,
>      `ThePreparationIsDeclaredTest` : liste écrite, relue, quatre variations typées, filtre ORM,
>      retour à une valeur) ; le contrat des réglages élargi à tout réglage qui tient plusieurs
>      valeurs, dans son type (`tests_item_settings_contract._held_values`, `4d447de13`) ; trois
>      contre-épreuves rouges. Le geste navigateur « Essayer avec et sans » est ÉCRIT au scénario
>      nocturne de la ⚙ (`ui_smoke._both_states_gesture`, `5b2fae045`) ; ✅ JOUÉ en service le
>      2026-12-28 (`transcriber.settings` vert : `[true, false]` en base, relu, valeur remise ;
>      `6e13abab8` corrige l'instrument, qui visait la card en cours d'une autre session) ;
>    - *trouvé en chemin* — un créateur de l'assistant qui recevait une liste de modèles levait une
>      erreur depuis le 21/12 (`tool_api._domain_settings` lisait la liste comme une clé ; corrigé,
>      `4d447de13`) ; et `default=bool` sur une colonne JSON est refusé par le manifeste de l'app
>      (`source_safety.EXPRESSION_ROOTS` n'admet que `dict`, `list` ou un chemin `wama.…`) : le
>      défaut « éteint » est une fonction nommée, `model_keys.off_default`, sœur d'`auto_default`
>      — le filtre n'est pas déplacé. La garde ne lisait que les fichiers du corpus : elle lit
>      désormais les modèles de chaque app tels qu'ils sont (`tests_manifest_source_safety`,
>      `637513698`).
>    ⚠ **À savoir** : les défauts de BASE de quatre colonnes tombent avec le type (comme pour
>    `backend` le 21/12 ; le défaut du modèle reste) ; `choices` reste déclaré sur les champs JSON.
>    ✅ **Le manifeste de l'app au corpus** (`manifests/apps/transcriber.json`), régénéré le 2026-12-30, était
>    périmé sur `dev` depuis le 21/12 (mesuré : 64 écarts, dont `backend` encore `CharField`, les clés `several` /
>    `auto_combines`, deux pistes, un outil). Le régénérer retire aussi `ollama:translategemma:12b`
>    des modèles que le Transcriber propose — un retrait qui n'est pas de ce chantier : l'export
>    garde cette perte tant qu'elle n'est pas acceptée.
>    ✅ `decision:transcriber-manifeste-translategemma` (Fabien, 2026-12-29 : « ok on le retire ») : retiré des
>    manifestes du Transcriber, du Reader et du Composer le 2026-12-30, la liste ENTIÈRE des pertes lue avant.
>    Deux autres retraits s'y cachaient derrière « … et N autre(s) », voulus eux aussi : l'usage toujours
>    visible (`show_if` retiré le 28/12) et `torchaudio` au Composer (son moteur lit la mélodie par la brique
>    commune depuis `1aa207410`). Les huit retraits voulus du
>    changement de type, eux, sont levés un à un (`--lifted`).
>    ↳ *Vérifié le 2026-12-29, à la demande de Fabien.* Le Transcriber n'a jamais traduit : aucune
>    étape de traduction dans son code ni dans l'historique git. TranslateGemma n'y était qu'un CHOIX
>    possible du « Modèle de langage » (`llm_model`, qui sert le résumé et la cohérence), parce que le
>    catalogue le rangeait parmi les modèles de langage ; il en est sorti le 2026-12-20, sa tâche
>    étant devenue `translation` (`ec08e42b8`). En base : 602 cards, toutes en « auto », et aucun
>    process d'aucune app ne l'a jamais tiré pour cette place. La traduction passe par le service
>    commun (`common/utils/translator.py`), que le Describer et l'Imager adoptent. Le Reader et le
>    Composer portent le même reste au corpus. Retrait recommandé pour les trois. Une transcription
>    traduite reste une INTENTION (`ROADMAP`, « Phase 4 — Vidéo sous-titrée ») : un produit de plus,
>    par le service commun, jamais le verbatim.
>    ✅ `reste:transcriber-colonnes-plusieurs-valeurs` APPLIQUÉ le 2026-12-28, WAMA arrêté par Fabien
>    (`6236797c6`, migration `transcriber/0043`) : 602 lignes, 3 010 valeurs relues, aucune
>    différence ; servi depuis la relance de 13:24.
>    Ensuite : ~~outil de l'assistant~~ (✅ 2026-12-29, `WAMA_HARNESS §9`, « les lots
>    d'évaluation »), générateur et jumelles, `align_variation_lots`,
>    `asr_eval_corpus` sur le plan, `EvaluationSpec.config_params` ramené à la déduction, le libellé
>    d'une variation (`role_label` dit encore `level_speech=True`), l'interrupteur de la bande de
>    la card devant une liste, et le contrat « un réglage `several` qu'aucune étape ne lit ne fait
>    rien varier ».

**Marches suivantes** : 4 — l'aperçu et la page d'édition (piste d'accord, alternatives au clic) ;
5 — le Transcriber (vote mot à mot horodaté ; ⚠ un verbatim ne reçoit que des SIGNAUX,
`text_proposals.py:27-28`, `TRANSCRIBER_CORRECTION §8.4` : à trancher) ; 6 — la version lisible.
↳ *(relevé du 2026-12-26 : livré le 21/12 en vote par PASSAGE, accord établi mot à mot et alternatives
en propositions (`7306c29a0`, `fusion/versions.py`) ; reste le vote mot à mot.)* ✅ *(fait le
2026-12-28 : §10.12.1, « Le vote se fait MOT À MOT ».)*

**À la livraison** : `WAMA_CONCEPTS`, `WAMA_COLLABORATION §7.2`, `ROUTE §10.7.1 / §10.7.11`,
`MODES_QUEUE_UX §5quater`, `mecanismes.py`, jumelles régénérées (`reader_01`, puis `transcriber_01`).

**Décisions de Fabien du 2026-12-08 (nuit)** — réponses aux décisions D-a à D-h :
- D-a ✅ `derived_relation`, `best_version` ; ✅ le réglage à plusieurs valeurs se marque **`factor`**
  (`varies` refusé, « peu explicite » ; `factor` accepté par Fabien la même nuit) — le mot du plan
  d'expérience du monde Data (`WAMA_DATA_WORLD §13.3` : un facteur `manipulated: true`, ses valeurs =
  ses niveaux), parce qu'un essai de labo où un ou plusieurs paramètres changent d'un essai à l'autre
  est le MÊME type (Fabien). Les cards nées d'un plan : relation `variation`. L'écran dit « plusieurs
  valeurs », jamais le mot.
- D-b ✅ (b) : une table commune adressée par card — le plan est individuel et ACCOMPAGNE la card.
- D-c 🔄 **revue par Fabien la même nuit** (la version « ⧉ d'une variation la sort de la famille » est
  RETIRÉE) : ⧉ d'une variation donne une NOUVELLE variation de la même famille (rang neuf, son plan
  propre, D-b). L'utilisateur y règle ce qu'il veut essayer de neuf (un sous-process qu'il n'avait pas
  appliqué, pour une comparaison de plus) et la lance ; les process de recomposition de la source
  (fusion, analyse…) passent alors PÉRIMÉS et se relancent. La péremption existe, process par process
  (`process_pipeline.refresh:1569`, photo de l'amont) ; ⏳ à construire : que la photo d'un process de
  recomposition compte les MEMBRES de la famille et leurs résultats. Conséquence sur la révision B3 du
  plan : ⧉ ne remet plus les champs dérivés à zéro, il garde la famille et prend un rang neuf.
- D-d ✅ la source joue ses process uniques, lance ses variations, attend, puis reprend.
- D-e ✅ les propositions `second_reading` restent LISIBLES jusqu'à la fin du chantier ; on refait
  les passes, puis on décide de leur retrait.
- D-f ✅ verbatim = accord multi-modèles, passages surlignés par sévérité du désaccord ; les options
  cohérence, évaluation… restent. La REFORMULATION est un sous-process FINAL optionnel, demandé par
  un geste explicite, comme au Reader — hors de l'édition (marche 6, commune Reader + Transcriber).
- D-g ✅ une card porte autant de médias et de documents que voulu ; seul son manifeste la borne
  (sinon les ressources et le stockage) ; chaque process déclare comment il en consomme plusieurs ;
  déposer N fichiers dans l'app reste « N cards ». Fabien redemande le dépôt de fichiers SUR une card
  existante, pour lui en ajouter (✅ 2026-12-31 : l'onglet « Éléments d'entrée » de la card, `services/card_inputs` ;
  remplacer la source détache la référence, `CARD_DESIGN` « Remplacer la SOURCE »).
  **Précisé par Fabien la même nuit** : un onglet est un PORT, pas un type de média. Des vidéos et des
  audios glissés d'UN seul geste rejoignent chacun le port de sa nature, par la détection qui existe
  (`app_registry.file_ports_for:455` ; `batch_parsers.line_to_ports`, gardé par
  `tests_batch_line_files:33`). « Une card » ou « une card par fichier » reste au CHOIX de
  l'utilisateur au dépôt (✅ 2026-12-28, toute app : `gathered_files`) — le défaut
  actuel ne change pas. Le dépôt sur une card de la FILE est déjà consigné (`ROUTE §10.7`, l. 10711),
  mais comme un REMPLACEMENT (« il remplace l'entrée, donc il périme ») : ⏳ y ajouter l'AJOUT (un port
  qui en tient plusieurs), le remplacement restant celui d'un port à un seul fichier.
- D-h ✅ le décalage d'un flux se range sur l'EMPLOI du fichier (à côté de sa coupe), calculé par
  corrélation des sons, ajustable à la main. 🔄 Le calcul est écrit (2026-12-31, `common/utils/sound_sync`) ; ✅ le rangement et le
  réglage à la main aussi, pour une piste ajoutée à un morceau (`port_fields.port_start`, `added_parts.set_start`) ; ⏳ les
  employer avec le calcul : `ROADMAP §34`.

**Les familles de cards — la lecture validée par Fabien le 2026-12-08** (⚠ domicile : `ROUTE §10.7`,
indexé par une autre instance ce soir — ce bloc y sera DÉPLACÉ, pas recopié) :
- Deux regroupements : le **lot de rangement** (entrées distinctes, inchangé) et la **famille** (une
  source et ses cards dérivées). Ils s'IMBRIQUENT : un lot de rangement range des cards qui portent
  elles-mêmes des familles d'évaluation, de pistes ou de segments (déjà livré à toute profondeur,
  `ROUTE §10.7.8`).
- Une famille déclare sa RELATION, et la relation dit comment les filles naissent, ce qu'elles
  prennent à la source, comment elles se recomposent : **variation** (un plan de réglages ; la même
  entrée pointée ; une analyse → la meilleure version), **parallèle** (les fichiers qu'un process
  produit ; un mixage), **série** (les segments de l'axe de la source ; une plage pointée + coupe, des
  cards VIRTUELLES ; un montage), **calque** (ajoutées à la main ; leurs seuls réglages ; appliqués à ce
  qui est dessous). Un cas nouveau = une relation déclarée de plus, pas un mécanisme.
- **L'ORDRE est commun à toutes les relations** (Fabien) : l'ordre des pistes du Composer s'applique à
  la partition et au mixeur ; c'est le rang du lien commun (`§10.7.11`, pièce 1). En série, le rang ET
  la place sur l'axe sont UN fait, deux gestes : déplacer la card dans la file, ou déplacer son
  segment sur la piste, avec MAGNÉTISME — l'un recalcule l'autre. Les deux gestes depuis la source (la
  ligne des placements de ses filles, `§10.7.14 ⑯`) et depuis la card de segment, qui montre sa piste,
  son segment repéré et ceux des autres pistes pour se situer.
- **Fichiers lourds** : un dossier local ou distant porte les médias, la card les POINTE, les sorties
  se déposent dans ce dossier — au choix de l'utilisateur (le dépôt auprès de l'entrée d'un dossier
  connecté existe, `task_skeleton._place_outputs:481`, `services/output_placement`).
- **Placer dans le temps : juxtaposer ou empiler** (proposé par Fabien la même nuit, ⏳ à valider sur
  les points ouverts) — une règle commune, celle d'une timeline de montage :
  - plusieurs médias déposés sur UNE card se placent l'un APRÈS l'autre, dans l'ordre d'import ;
    Maj au dépôt les EMPILE sur la même plage ;
  - un segment lâché SUR un autre ouvre une piste de plus et s'y superpose ; lâché À CÔTÉ, il se colle
    (magnétisme). Juxtaposer et empiler sont les deux seuls placements : avec l'imbrication (déjà
    livrée), ils couvrent l'Editor, le Movie Maker, le Composer et les évaluations ;
  - ce qu'EMPILER veut dire, la relation le dit : un MIXAGE (parallèle, calque — tout joue ensemble :
    pistes du Composer, plans du Movie Maker) ou des ALTERNATIVES (variation — une seule retenue par
    passage) ;
  - évaluations : les pistes des variations s'empilent sur la card source ; au survol d'un passage,
    ses versions se comparent. Une **piste de référence** : la fusion par défaut (`best_version`),
    l'utilisateur peut en choisir une autre, ou, par clic droit sur un passage, en prendre la version
    d'une autre piste ; la page d'édition lit la piste de référence.
  - ⏳ ouverts : des modèles différents ne coupent pas leurs segments aux mêmes instants — comparer
    « par passage » suppose l'alignement des transcriptions (celui de la fusion, analyse ROVER à
    construire) ; un passage corrigé à la main puis remplacé par une autre version se garde en
    VERSION de card (`revisions`, déjà là) ; Maj au dépôt se DÉCLARE au clavier commun (décision du
    2026-12-08, « tout doit être déclaré »).
  - ✅ (Fabien) : « une card / une card par fichier » se choisit par un INTERRUPTEUR sur la zone de
    dépôt, défaut de chaque app ; l'ordre est celui REÇU (✅ livré le 2026-12-28 dans toute app :
    `common/utils/gathered_files.py`, clés de domaine `one_card` et `keeps_files`) ; ⏳ option « ordonner par date de prise de
    vue » (métadonnées). ⚠ Le tri de la file (`queue_view.apply_queue_sort_filter:26`, récent /
    ancien / nom…) est une VUE ; en série, le rang EST le montage : une vue triée ne le réécrit jamais,
    seul un geste explicite (« ordonner par date de prise de vue ») l'écrit, une fois, annulable.
- **Rogner, avec ou sans décalage** (Fabien, même nuit, ⏳ à affiner) : rogner un plan est un geste
  COMMUN à toute card temporelle (il déplace ses bornes de coupe, `ROUTE §10.7` ⑥, l. 8874 ; la coupe
  existe pour toutes les apps à média, `media_cut.card_kept:156`). Un interrupteur de MODE, comme les
  logiciels de montage : **décaler** (les plans juxtaposés suivent, le rang ne bouge pas) ou
  **recouvrir** (ils ne bougent pas ; un plan qu'on allonge sur son voisin ROGNE ce voisin ; un plan
  raccourci laisse un vide). Le même choix existe déjà à l'intérieur d'un plan (⑥ : « retirer, le
  reste se resserre » ou « remplacer par un vide de même durée ») — un seul interrupteur pour les deux.
  Repris des logiciels de montage, proposé : à la JONCTION de deux plans, déplacer la coupe allonge
  l'un et raccourcit l'autre (montage « roulé »), dans les deux modes ; faire glisser le contenu dans
  un plan sans bouger ses bornes ; le décalage emporte la piste ET ce qui lui est synchronisé (une
  vidéo et son audio, D-h) ; un voisin entièrement recouvert n'est pas effacé, il passe DÉSACTIVÉ
  (un seul fait, R271), réversible ; magnétisme et mode se déclarent au clavier commun ; tout passe
  par annuler/rétablir.
- **Effets sur toute card** (Fabien, même nuit) : n'importe quelle card porte un effet — un process
  AJOUTÉ (déjà consigné, `ROUTE §10.7`, l. 10701-10710), qui ne s'applique qu'à ELLE. Une card
  d'EFFET applique ses process aux cards INFÉRIEURES du lot : c'est la relation **calque** (« appliqués
  à ce qui est dessous »). ⏳ « inférieures » : sur l'axe, les pistes du dessous pendant sa plage (le
  calque d'effet des logiciels de montage) ; hors du temps, les cards qui la suivent dans l'ordre.
  `ROUTE` l. 10710 dit aujourd'hui « posé sur la card MÈRE d'un lot va à ses filles » — à réécrire.
  ✅ **Précisé par Fabien la même nuit** : « inférieures » validé tel quel. La règle de la card mère
  RESTE (« un effet posé sur la card mère d'un lot va à ses filles ») : complémentaire, pas
  contradictoire — trois portées, la card seule, les filles de la mère, ce qui est sous la card
  d'effet. Une card de segment n'est qu'un REPÈRE temporel : son effet s'applique à ce que porte la
  card source, sur sa plage. Une card d'effet ne couvre pas forcément toute la ligne de temps : sa
  plage se choisit par un geste sur SA piste de segments. Une card d'effet reproduit le calque d'effet
  des logiciels de montage.

### 10.13 🔄 Le système de mesure COMPLET : par TÂCHE, automatique, et l'ETA avec (décisions de Fabien, 2026-12-19)

> Fabien, 2026-12-19 : *« On a déjà plusieurs systèmes de mesures. Ce qui manque, c'est d'en faire un
> système complet, universel, unifié, parfaitement aligné, schéma-driven et automatisé via les tests
> nocturnes et lancement manuel depuis wama, notamment à l'installation d'un nouveau modèle que l'on
> sait mesurer. Un banc d'évaluation déjà en place pourrait simplement faire entrer le nouveau modèle
> dans le(s) lot(s) d'évaluation déjà existant(s). »* Puis : *« Les mesures ne doivent pas être liées
> aux apps mais aux tâches comme on a fait pour les modèles. »* Et : *« il doit faire profiter des
> mesures d'ETA à WAMA pour améliorer la précision de l'estimation de l'ETA et servir la sélection
> auto par le curseur rapide/qualité (c'est déjà en place, mais il faut vérifier que tout est en place
> de bout en bout et compléter). »* Les recommandations de la session tranchent ; pas de concile.

**Ce qui MESURE déjà (relevé du 2026-12-19, en base et au code — la session avait d'abord écrit
« aucune mesure interne », c'était faux) :**
- **les lots d'évaluation** du compte `wama_evaluation` : `asr_eval_corpus` pose, par
  enregistrement d'un jeu déclaré (`CORPORA` → manifeste `dataset` : SUMM-RE, FLEURS-CS, CFPP), UN
  lot de N cards sur le même audio, la référence attachée au lot (`post_batches`,
  `asr_eval_corpus.py:738-814`) ; le squelette mesure à la fin (`result_evaluation.evaluate`).
  En base : 442 cards, 77 lots, 10 modèles, WER/CER `text_v2`, cpWER/DER `diar_v1` ;
- **le banc** `manage.py bench --record`, un protocole par TÂCHE (`bench.PROTOCOLS`,
  `bench.py:1446-1472` ; rangés : `RECORDING`, `:1480`) sur une référence nommée
  (`benchmarks/<nom>_v1`), que le manifeste `dataset` déclare (`body.benchmarks`, ex.
  `wider_face.json`) : détection (visages, plaques, calibration), OCR, agrandissement, débruitage,
  profondeur — environ 70 lignes ;
- les deux écrivent `ResultEvaluation`, lu par `internal_quality.internal_scores` → l'étage
  « mesure WAMA » du tirage (`model_selector._internal_values`), intervalles compris ;
- **l'ETA** : chaque passe apprend sa durée par modèle ET par lieu de calcul (`eta_estimator.record_run`
  → `ModelRuntimeStat`) ; le tirage la lit comme COÛT du curseur rapide/qualité quand TOUT le lot est
  chronométré (`model_selector.py:644-650`, `eta_estimator.comparable_speeds:305-325`), la VRAM
  sinon ; le compte d'évaluation nourrit l'ETA (`accounts/tests/tests_account_kinds.py`).

**Ce qui manque (constat du 2026-12-19) :**
1. **la mesure n'est déclarée nulle part PAR TÂCHE** : les lots sont posés par une commande du
   transcriber, le banc a sa liste à lui, l'évaluation se déclare dans l'`apps.py` d'une app
   (`register_evaluation`). Contraire à la règle du producteur (10.8) et au domicile décidé (10.11 :
   `common/catalog/`, montré comme registre) ;
2. **rien ne lance une mesure tout seul** : ni à l'installation (`model_installer.queue_benchmarks`,
   `:3133`, ne lance que les bancs TIERS), ni la nuit (aucun scénario du planificateur T1/T2,
   `WAMA_VERIFICATION §12`, ne rejoue un lot ou le banc — motifs `bench|evaluation|asr_eval|dataset`
   cherchés dans `nightly_plan.py` et les six fichiers de scénarios), ni depuis WAMA (aucun bouton,
   aucun outil de l'assistant) ;
3. **un modèle non chronométré annule la vitesse de TOUT son lot** (`comparable_speeds:323` → la
   VRAM pour tous) : faire passer le nouveau modèle par les lots d'évaluation comble les DEUX trous,
   sa note et sa vitesse, d'un seul passage ;
4. **aucun protocole de QUALITÉ pour la génération de texte** (`_bench_generation` ne mesure que
   le débit) ;
5. **l'usage n'est pas un axe** : seul le Reader restreint sa mesure au type de pages
   (`benchmark_family`).

**Décisions (2026-12-19) :**
1. **Une mesure est attachée à une TÂCHE** (`ModelTask`), jamais à une app — comme un modèle :
   l'app tire ses modèles par leurs capacités, et ses mesures par la tâche de ce qu'elle tire.
   Contrat au catalogue `common/catalog/` (décision du 29/11), montré comme registre.
2. **Trois axes pour ranger une note** :
   - la **tâche** ;
   - la **nature** : *capacité* (une épreuve à bonne réponse : WER contre référence, tests de page,
     correctif dont la garde repasse au vert) ou *préférence* (des humains choisissent : Elo d'arène).
     Elles ne se mélangent jamais (corrélation mesurée 0,41 entre l'indice d'Artificial Analysis et
     l'Elo texte de l'Arena sur 100 LLM ; deux préférences d'image s'accordent à 0,93) ;
   - l'**usage**, décrit par des CONTRAINTES générales déclarées sur le jeu ou son découpage (pour le
     Transcriber : qualité du son, nombre de voix et chevauchement, et la FIDÉLITÉ attendue,
     **verbatim** ou **cohérence** — qui est le type de la référence, donc de la métrique). Podcast,
     réunion, conférence, entretien, téléphone sont des combinaisons de ces contraintes. Une card
     tire sur la mesure de son usage, à défaut sur le jeu entier, à défaut sur le banc publié le plus
     proche ; jamais sur une préférence pour une capacité. Le patron existe : `benchmark_family`
     (Reader, types de pages).
3. **Un modèle INSTALLÉ d'une tâche mesurée ENTRE dans les mesures existantes** : une card de plus
   dans chaque lot d'évaluation de sa tâche (la configuration de référence du lot, son modèle
   changé), ou un passage du banc sur ses seules références. Seul son passage se paie ; il gagne sa
   note ET sa vitesse apprise.
4. **Trois déclencheurs, une seule brique** : l'installation (à côté de `queue_benchmarks`), la
   campagne nocturne (les cases manquantes ou périmées, placées par le planificateur T1/T2), le
   lancement manuel depuis WAMA (bouton du model manager + outil de l'assistant).
5. **L'ETA est une sortie de la mesure** : chaque passage d'évaluation apprend la durée (`record_run`
   y passe déjà, par le squelette) ; la complétude « tout le lot chronométré » se vérifie et se
   comble par le point 3.
6. **Un modèle DOMINÉ est proposé au retrait, avec sa raison** : un autre modèle installé fait
   mieux sur CHAQUE usage où les deux sont mesurés, intervalles disjoints, sans coûter plus (règle de
   dominance du 12/11, §0). Un motif de plus dans la proposition existante (`unused_models` : marque,
   supervision, un administrateur valide) — jamais une seconde file.
7. **Mesure interne des LLM** par la même route : un manifeste `dataset` des tâches de développement
   (correctifs de WAMA rejoués, verdict = la garde), un protocole de plus, des lots sur
   `wama_evaluation` — pas une campagne à part.
8. **L'indice unifié des notes TIERCES** : domicile `PROSPECTION_PIPELINE.md`, « Indice unifié
   (décisions du 2026-12-19) ».

**Plan (ordre de 10.9 : sans GPU d'abord, le GPU en dernier) :**

| marche | quoi | GPU |
|---|---|---|
| M1 | le contrat `common/catalog/measures.py` : une mesure = tâche, nature, métrique, sens, protocole, exécutant (`lots` / `bench`), population (manifeste `dataset` + référence), contraintes d'usage, coût. Déclarations DÉRIVÉES de l'existant (`result_evaluation`, `bench.RECORDING`, `body.benchmarks`/`tasks` des jeux). Registre `measures`. La COUVERTURE : modèle × mesure, mesurée / manquante | non |
| M2 | l'ENTRÉE d'un modèle (`enroll`) : lots d'évaluation (card de référence dupliquée, modèle changé, lancée) et banc (passage sur ses seules références), en tâche de fond | oui (le passage) |
| M3 | les déclencheurs : installation, campagne nocturne (cases manquantes, budget), bouton + outil de l'assistant | — |
| M4 | ETA de bout en bout : vérifier que chaque passage d'évaluation apprend sa durée, que le lot d'un select devient comparable, le dire quand il ne l'est pas | non |
| M5 | l'usage : contraintes déclarées sur les jeux, lecture restreinte (patron `benchmark_family`) | non |
| M6 | le motif « dominé » des propositions de retrait | non |
| M7 | la mesure interne des LLM (jeu des tâches de développement) | oui |
| M8 | l'indice unifié des notes tierces (`PROSPECTION_PIPELINE`) | non |
| M9 | l'assistant : un modèle NOMMÉ dans la demande est honoré ou le refus est dit (le 19/12, « Qwen4 orchestrateur et arbitre » a été ignoré sans le dire : le modèle du tour est tiré avant de lire la demande, l'arbitre se tire au plancher de développement, `assistant_engine._decider_lane:2045` — seul le réglage `council_decider` le désigne) | non |

**Où en est le plan (2026-12-19, soir — mesuré) :**

- ✅ **M1** (`6ba059de8`) — `common/catalog/measures.py` DÉRIVE les ensembles de ce qui est rangé
  (`ResultEvaluation`) : les lots du compte `wama_evaluation` qui comparent déjà ≥ 2 modèles d'une
  tâche (`MIN_COMPARED`), les bancs que `bench` sait rejouer (`bench.REPLAY`, `replay_options` :
  même échantillon, même seuil ; `CANDIDATES` ; `recorded_protocol` pour le facteur
  d'agrandissement). La tâche d'un ensemble est celle des modèles qu'il a mesurés : aucune liste
  par app. Registre `measures` (dérivé, système). Base réelle : **27 ensembles** (19 lots de
  transcription, 8 bancs). 🔄 *(relevé du 2026-12-26 : usage livré avec M5 le 20/12 (`1a46012ec`) ; reste
  le coût déclaré d'une mesure.)* les contraintes d'usage et le coût déclarés passent à M5.
- ✅ **M2** (`6ba059de8`) — `enroll(clé)` : dans un lot, la card de référence dupliquée par le geste
  commun (`tool_api.duplicate_item`), son select de modèle changé (`update_item_settings`), lancée
  (`start_<surface>`) ; dans un banc, un passage pour ce seul modèle (`model_manager.replay_bench`,
  file gpu, palier bas `_measure_replay`). `qwen3-asr-0.6b` entrerait dans les 19 lots (essai à blanc).
- ✅ **M3** — ✅ l'installation (`model_installer`, à côté de `queue_benchmarks`) — le modèle
  ENTRE aussitôt (`model_evaluation.queue_enrollment` ; l'écart du 2026-12-21, qui le laissait à la
  nuit, est retiré : « Évaluer dans la durée », plus bas) ; ✅ la nuit
  (`b8e7a0d7f`, scénario `common.measures.catch_up`, au plus `NIGHTLY_ENTRIES` = 20 entrées) ;
  ✅ l'outil `measure_model` de l'assistant et la commande `measure_models` ; ✅ le bouton
  « Mesurer… » de la card du model manager (`a3e77a26c`, route `api_model_measure` : aperçu à
  blanc puis mise en file ; l'outil passe désormais par cette vue). L'installation met en file
  sur les clés qu'elle a ATTEINTES (`installed_keys`), plus sur celles du banc tiers.
- ✅ **M4** — ✅ la transcription apprenait sa vitesse sous le NOM DU MOTEUR : 1 modèle installé
  sur 11 chronométré, Canary et Parakeet partageaient `transcriber:nemo` ; elle apprend sous la
  clé de catalogue (`4f041d711`). ✅ imager, reader, anonymizer, enhancer apprennent sous une clé
  d'opération plus fine (facteur, débruitage, image/vidéo), qui reste : `record_run(catalogue_key=)`
  apprend dans le même geste la ligne du MODÈLE, même unité seulement (`889963858`), passée par le
  squelette (le modèle de chaque process) et par l'imager. ✅ la couverture dit par tâche les
  modèles installés SANS vitesse apprise (`measure_models`). ✅ (`77f2ab7d6`) la glu n'a plus à
  nommer son modèle : le squelette lit la ligne d'exécution (`_line_models`, le modèle de la card
  pour une étape qui l'emploie) au lieu de `_step_models`, qui ne rendait rien pour elle ;
  ✅ sous le select, la prévision dit les modèles locaux SANS vitesse apprise (`model_selector.
  _unclocked` → `predict_model_choice` → « coût lu à la mémoire, sans vitesse apprise : … »).
  Aucun tirage ne change aujourd'hui ; ils changeront à mesure que les vitesses s'apprennent.
- ✅ **M5** — marche 1 : les CONTRAINTES d'usage se déclarent sur le jeu (`body.usage` du
  manifeste `dataset`, vocabulaire fermé `manifests.builtin.dataset.USAGE_CONSTRAINTS` : son,
  voix, chevauchement, fidélité verbatim / cohérence), posées sur SUMM-RE, CFPP et FLEURS-CS ; une
  note se rattache à son jeu par le nom de sa référence (`measures.dataset_of_reference`, la clé
  du jeu en tête — `asr_eval_corpus.asset_name`), l'usage s'en lit (`measures.usage_of`) ; la
  dominance (M6) se juge USAGE PAR USAGE, et un usage partagé sur trop peu d'éléments la BLOQUE.
  Remesuré : FrWhisper, Canary 1B v2 (et Whisper Large-v3, qui sortait dominé sur le seul FLEURS
  pendant l'écriture) ne le sont plus — il ne reste que `reader:doctr`. ✅ marche 2 (2026-12-20) :
  les USAGES d'une card se déclarent comme COMBINAISONS de ces contraintes, jamais un vocabulaire de
  plus (`dataset.USAGE_PROFILES` — réunion, entretien, conférence, podcast, téléphone ; la fidélité
  n'y entrait pas, c'est le type de la référence — depuis le 2026-12-28, un usage la PROPOSE à la card,
  `dataset.usage_fidelity`, sans qu'elle serve à choisir un jeu ni un modèle) ; un jeu sert un usage quand il déclare, pour chaque
  contrainte posée, une valeur admise (`measures.serves_usage` / `usage_datasets`). La card du
  Transcriber porte le réglage `usage` (choix lus de `dataset.usage_choices`, migration additive
  `transcriber/0040`, jouée le jour même), visible quand le modèle est « auto » (toujours, depuis le 2026-12-28), nommé par le select
  (`options_resolution.usage`) ; l'affinage `usage` rejoint `auto_model.RESOLUTION_KEYS` (lu sur
  l'élément au lancement, envoyé par le navigateur pour la prévision — `FIELD_REFINEMENTS`). Le
  tirage le passe jusqu'à `_internal_values`, où la part de mesure de l'usage
  (`internal_quality.usage_tag`, lignes entières dont la référence vient d'un jeu qui le sert) passe
  après la famille et devant la mesure entière, à deux modèles au moins ; la prévision le dit
  (« mesure WAMA, usage Réunion »). Et la décision ④ (plus haut) est construite :
  `measures.PRINCIPAL_METRICS` (transcription → WER, diarisation → DER) tranche quand plusieurs
  échelles d'une tâche restent comparables — avant, `_internal_values` s'abstenait TOUJOURS devant
  le couple WER/CER de la transcription. Photo des tirages avant/après (`draw_snapshot`, HEAD en
  worktree — ⚠ y relier `venvs/` et `venv_linux/`, sans quoi tout moteur s'y dit non importable et
  la photo ne tire rien) : **0 tirage changé sur 5 292**. Mesuré pourquoi : jeux servant
  réunion/entretien = CFPP + SUMM-RE, podcast = SUMM-RE, conférence et téléphone = aucun ; la part
  « réunion » porte 9 modèles mais sur deux jeux de références distincts (5 et 3 modèles), donc
  deux échelles — l'étage s'abstient encore, à raison (« on ne compare pas sur des bancs
  différents »). Ce qui débloque : les **112 cases manquantes** des 19 lots de transcription, toutes
  rejouables, que le rattrapage de M4 comble (nuit, bouton « Mesurer »). Les enregistrements du labo
  (Bonneuil, COASALIM) n'ont toujours pas de jeu déclaré. ⚠ La jumelle `transcriber_01` garde une
  COPIE du modèle et du schéma (`models:revert`, `params:revert` — `app_sandbox list`) d'avant le
  2026-12-10 : elle n'a ni `quality_intent` ni `usage` ; à régénérer à part.
  **Revérification du 2026-12-20** (relecteur au contexte neuf, écarts confirmés au code) :
  ✅ corrigé — déclarer `usage` rendait le select du Transcriber « dépendant de l'élément » pour les
  propositions de retrait (`unused_models._draw_domains`) : **10 modèles de transcription** avaient
  perdu tout verdict (« usage non mesurable »), ce qu'aucune photo de tirage ne voyait. Un affinage
  qui ne fait que CLASSER laisse « auto » reproductible (`auto_model.RANKING_RESOLUTION_KEYS` :
  `usage`, `benchmark_family`) ; mesuré avant/après sur les 156 modèles locaux : 10 retrouvent leur
  vraie raison (utilisé, tiré automatiquement, historique trop court), aucun ne devient
  proposable, rien d'autre ne bouge. ✅ le test de contrat ne nomme plus d'app ; la requête de
  prévision de `tests_model_select` envoie la VALEUR du champ, comme le navigateur. ⏳ restent :
  ① l'affichage des résultats tient sa métrique principale par SURFACE (`result_evaluation`,
  `spec.metrics[0]` = WER) quand le tirage la tient par TÂCHE (`PRINCIPAL_METRICS`) — une ligne de
  diarisation y affiche le WER ; l'affichage devrait lire la tâche ; ② ④ n'est qu'en partie
  construit : la seconde échelle ne départage pas deux modèles INDISCERNABLES sur la principale
  (la règle « par dominance » de la décision) ; ③ deux lectures de l'usage pour une même mesure — la dominance
  regroupe par signature de contraintes (`usage_label`), le tirage par profil servi
  (`usage_datasets`) ; ④ les profils ne sont pas rattachés à une tâche et discriminent peu
  aujourd'hui (réunion, entretien, podcast servis par SUMM-RE) ; ⑤ le Transcriber porte déjà
  `summary_type = meeting` (la FORME du résumé, `document_export`) : deux réglages diront
  « réunion », natures différentes — à présenter ensemble ; ⑥ le select ASR du Describer
  (`priority` whisper) ne déclare pas l'usage.
- ✅ **M6** (`538efe9`) — `internal_quality.dominance` + motif `dominated` d'`unused_models` :
  dominé = un autre modèle installé de sa tâche meilleur sur CHAQUE échelle partagée sur au moins
  `MIN_PAIRED_ITEMS` (5) éléments, intervalle apparié disjoint de 0, sans coûter plus (vitesse
  apprise comparable — `comparable_speeds`, la règle du tirage —, sinon empreinte mémoire ; coût
  inconnu → pas de dominance). Le seuil
  vient de la base : 247 des 278 paires « moins bonnes » reposaient sur UN élément, dont
  l'intervalle est un point. Blocages durs seuls (refus récent, poids nécessaires) ; l'usage et
  les choix sont DITS dans la raison. Base réelle au commit : 3 dominés ; depuis le découpage par
  usage (M5), un seul — `reader:doctr` (par PaddleOCR-VL 1.6, 144 pages). Proposé à la prochaine
  nuit (`flag`), après relance des workers.
- ✅ **Revérification du 2026-12-19 (relecteur au contexte neuf, écarts confirmés au code,
  corrigés)** : ① un passage de banc ne comptait qu'une fois sa note rangée — en file ou en
  échec, il était REMIS en file chaque nuit, à chaque installation, à chaque clic, et son échec
  n'était lu par personne. L'entrée est TRACÉE (`measures.note_entry`, `extra_info
  ['measure_entries']`), pas reposée pendant `ENTRY_RETRY_DAYS` (7) ; `replay_bench_task` y écrit
  son échec, que la nuit DIT en rouge (`catch_up` → `failed`). ② `_lot_sets` relisait le schéma
  par card (l'essentiel des ~1 000 requêtes d'un relevé) : lu une fois par surface. ③ la vitesse
  sous la clé du modèle (M4) recopiait `record_run` avec une garde d'unité en plus : UNE règle,
  `eta_estimator._learn(keep_unit=)`. ④ la dominance découpait par JEU, l'usage déclaré n'avait
  aucun lecteur : elle découpe par USAGE (`measures.usage_label` — deux jeux de même usage se
  comparent ensemble, un jeu sans usage déclaré reste à part sous son nom). ⑤ un banc se rattache
  d'abord au jeu qui le DÉCLARE (`body.benchmarks`, la lecture de `datasets.seen_in_training`) :
  les 6 bancs réels trouvent leur jeu, sauf `reference.json` (plaques, sans manifeste). ⑥ les
  cases manquantes relisaient « les modèles installés » sans `execution` ni `is_proposed` :
  `unused_models.installed_local_models`. ⑦ « sans vitesse apprise » taisait le distant qui bloque
  la comparaison (`comparable_speeds` l'exige de tout le lot) : nommé. ⑧ la raison d'un dominé
  omettait le tirage qui le retient : dite. ⑨ « ne coûte pas plus » relisait la vitesse par paire
  à côté de la règle du tirage : `comparable_speeds`. ⑩ le chemin natif du reader (texte d'un PDF,
  aucun modèle) aurait appris son temps comme la vitesse de l'OCR de la card : la glu le DIT
  (`res['no_model']`, `ROUTE §10.6`). ⑪ `LotEntryTest` nommait le transcriber : il boucle sur les
  surfaces évaluables déclarées. Base réelle remesurée : toujours un seul dominé, `reader:doctr`.
  ⚠ Discipline git : `af7dc5ee3` (M9) a emporté `set_overlay_layers` de `wama/tool_api.py`, travail
  d'une autre instance (commité par elle une minute après dans `4a191c099` pour le reste) —
  historique non réécrit (le push est à Fabien), signalé.
- ✅ **M8** (marches 1 et 2 ; restes ⏳ — ⚠ la marche M8 de ce chantier, l'indice unifié, n'est
  PAS la méthode « M8 — A/B humain » du §2, relevé par la revérification du 2026-12-20) — marche 1 (2026-12-20, lecture seule) : la nature déclarée par source
  (`benchmark_sync.NATURES`, `source_nature`) et la langue par catégorie (bancs de transcription) ;
  l'ajustement `unified_index` (notes brutes à l'échelle logit, capacité par modèle, difficulté et
  pente par banc, intervalles), les bancs qui ne collent pas SIGNALÉS, la stabilité mesurée ; relevé
  `manage.py unified_index`. Marche 2 (2026-12-20) : l'indice SERT le tirage — ancrage figé et
  versionné, seuil de stabilité, unité et provenance déclarées, capacité écrite par la synchro des
  bancs, étage `unified` de `model_selector._quality_ladder` avant les étages des bancs tiers.
  Chiffres, photo des tirages, cas déclencheur (non résolu : l'indice d'AA des LLM est une capacité,
  l'Arena une préférence) et restes ⏳ au domicile, `PROSPECTION_PIPELINE`, « Indice unifié ».
  Complété le 2026-12-20 sur les décisions de Fabien (avis du concile) : stabilité à trois
  conditions, ancrage figé entier, égalités (k = 1, le jumeau coûteux s'efface), langue de la card
  au tirage (`select_model(language=)`, affinage `language`) ; fiche de qualité déclarée une fois
  (`quality_facts`) et lue par la liste, l'assistant et la constellation — même domicile.
- 🔄 **M7** (mesure interne des LLM, GPU) — **lancé le 2026-12-21** (Fabien : « ok pour M7 en copie
  jetable, lance la mesure du code »). ✅ le banc `code-fix` (`model_manager/services/code_bench.py`,
  câblé à `bench` comme les autres : `PROTOCOLS`, `RECORDING`, `SAMPLING`, `ACCOUNT_BOUND`, `REPLAY`)
  — une tâche = un correctif de l'historique rejoué dans un arbre JETABLE (`git worktree` détaché, base
  de test à part bâtie des modèles du commit sans migrations, `.env` sans les clés des fournisseurs,
  tâches et cache EN MÉMOIRE quel que soit l'âge du commit) ; le rôle `task` propose et APPLIQUE dans
  cet arbre seul (`run_task.py --root`, refusé hors d'un worktree enregistré ; une proposition faite
  pour un arbre ne s'applique qu'à lui et la supervision ne l'offre pas) ; le verdict est la garde du
  correctif (`passed` / `failed` / `no_edit` / `window` ; `error` quand le harnais ou le fournisseur a échoué —
  jamais gardé, jamais rangé). Rangé (`--record`) : la part de tâches ÉCHOUÉES, par tâche, famille
  `coding`, dates des tâches et date de sortie du modèle (lue au banc d'AA, qui la publie) pour lire à
  part les tâches d'avant (contamination, recommandation acceptée par Fabien le même jour). Aucune
  vitesse apprise (la durée d'une tâche est celle du harnais). ✅ `manage.py build_code_bench` : relève
  et valide à blanc (garde rouge au parent, verte avec le vrai correctif ; périmètre accepté par le
  rôle, lu par son `--dry-run`) ; reprend où il s'est arrêté ; ne RÉÉCRIT pas une référence dont les
  tâches changent (`--rewrite`). État du soir : 18 tâches validées, 12 jouables, référence partielle
  `code_wama_fixes_v1`. Premier passage NON rangé arrêté : 19 tentatives sur 20 des deux modèles
  locaux en `error` — la fenêtre des rôles (16 384 jetons) tronquait le contexte montré (refus
  d'Ollama, ou réponse vide : le défaut que `role_utils` décrit le 2026-11-10), un défaut du HARNAIS,
  pas des modèles, et aucune erreur n'a été rangée. Corrigé : la fenêtre d'appel d'un modèle local
  suit le contexte (`code_bench.window_for`), bornée par celle du catalogue ; un contexte que la
  fenêtre du modèle ne lit pas est un échec du modèle (verdict `window`).
  ✅ **Décisions de Fabien du 2026-12-21, construites le jour même** (*« ok pour B1, ta
  recommandation ; C8 : file de nuit. Mais attention, on a déjà des évaluations intégrées aux tests.
  Il faut aligner et compléter la route de l'évaluation des modèles »*) :
  - **(B1) une ligne mono-famille ne compte que pour sa famille** — `internal_quality.sole_family` :
    la famille qui range TOUS les items d'une ligne quand elle est seule ; `internal_scores` ne rend
    alors que sa part de famille, demandée ou non (la fiche de qualité la dit « famille coding »),
    jamais la ligne entière ; `item_measures` sans famille l'écarte, donc la dominance ne juge pas un
    modèle sur son seul code. Mesuré avant : aucune ligne rangée n'est mono-famille (seul le banc OCR
    range des familles, six par ligne) — aucun tirage ne change aujourd'hui.
  - **(C8) la file de nuit, par la route d'évaluation existante** — aucune file à côté : le banc du
    code entre par le RATTRAPAGE des mesures (`measures.catch_up`, scénario `common.measures.catch_up`
    de la campagne planifiée, `WAMA_VERIFICATION §12`). L'échéance de la campagne
    (`nightly_plan.campaign_deadline`) passe aux scénarios (`ctx['deadline']`, `nightly_tests.run_all`),
    puis à chaque passage de banc mis en file (`replay_bench_task(deadline=)`) : un passage parti
    après elle ne joue pas ; un banc joué la nuit seulement (`bench.NIGHT_REPLAY`, qui remplace
    `MANUAL_REPLAY` ; `EvaluationSet.night_only`) n'entame une tentative que si sa durée prévue
    (`code_bench.expected_seconds`, médiane des tentatives jouées — la règle de la campagne) finit
    avant elle. Ce qui reste (`unfinished`) n'est pas rangé, l'entrée est oubliée
    (`measures.forget_entry`) et la nuit suivante reprend au cache des tentatives. L'installation et le
    bouton « Mesurer… » laissent ce banc à la nuit et le disent (`at_night`). Le scénario passe de
    « basse » (un rattrapage tous les 30 jours sous le planificateur) à « haute » (tous les deux
    jours) : un passage du code s'étale sur plusieurs nuits. ⚠ Le banc du code n'a d'ensemble
    qu'après son premier passage RANGÉ (règle M1 : un ensemble dérive de ce qui est rangé) — le
    premier `--record` reste un geste à la main.
    → *Constat du 2026-12-22 : « haute » ne suffisait pas.* La nuit du 22 n'a rien mesuré : plage de
    50 min (04:10-05:00), le scénario REPORTÉ (`planned.deferred` du rapport `nightly_20261222_050004`),
    Muse Glimmer 1.5, installé la veille, sans aucune entrée ; le plan des quatre nuits suivantes le
    reportait encore une nuit sur deux. Et placé, il passait en dernier dans une plage pleine : son
    `EntryBudget` n'avait plus rien à admettre. Corrigé (« oui, fais les trois corrections ») : il est
    **critique** (joué chaque nuit tant que le réglage d'instance `TESTS_INTERVAL['critical']` vaut 1)
    et RÉSERVE une part de la plage (`Scenario.reserved_minutes`, compté
    par `plan_nights` et laissé libre par `run_all` aux scénarios d'avant —
    `nightly_scenarios.MEASURES_NIGHT_MINUTES` = **20 min, valeur à confirmer par Fabien**). Gardes :
    `tests_nightly_modes.PlacementTest` (déclaration, réserve au plan et à la campagne ; contre-épreuves
    rouges). ⏳ Relu à neuf le même jour : la réserve est FIXE, même un soir où il ne reste rien à
    mesurer (40 % de la plage de semaine) — la rendre conditionnelle est à décider ; et seuls les
    scénarios NON critiques la respectent, un critique joué avant le rattrapage peut la consommer
    (le plan le signale, `over_budget`).
    → *Remplacé le soir du 2026-12-22* (Fabien : « la plage de temps des tests d'évaluation doit être
    gérée automatiquement par le gestionnaire/superviseur de l'ensemble des tests — universel,
    uniforme, parfaitement aligné »). Part fixe, `MEASURES_NIGHT_MINUTES` et `EntryBudget` retirés :
    chaque entrée due est une unité de travail (`model_evaluation.queued_work`, déclarée au scénario
    par `Scenario.queued_work`) que le planificateur des tests place comme un test — sa durée mesurée,
    la date depuis laquelle elle est due, la criticité du scénario (**haute**, rendue à son sens :
    la note des modèles servis) ; le banc du code, qui reprend d'une nuit à l'autre, prend ce qui
    reste, en dernier. La campagne passe au rattrapage les seules entrées placées (`catch_up(work=…)`).
    Détail et mesure du plan réel : `WAMA_VERIFICATION §12.6` et §12.9.
  - **Ce que l'alignement laisse, consigné** : les ENTRÉES DE LOT (cards du transcriber) mises en file
    par la nuit partent dans la file de leur app, sans échéance — rien ne les arrête au matin ; le
    palier du demandeur et « céder la place » (`WAMA_VERIFICATION §12.7`, T3) ne sont pas construits,
    donc une tentative du code en cours (jusqu'à 40 min de rôle et 20 de garde) n'est pas préemptée
    par une tâche d'utilisateur arrivée après ; et des ÉVALUATIONS de modèle déjà jouées par les tests
    ne rangent aucune mesure — `common.prompt_understanding` (le vrai modèle de langue comprend-il les
    exemples déclarés ? réussi/échoué), le chargement de `transcriber.asr_load`, l'essai de parole
    d'un backend proposé (`backend_proposals._smoke_speech`, un WER contre référence, garde-fou) :
    ce sont des contrôles, pas des mesures comparables ; en faire des ensembles reste à décider.
  - **Le premier passage RANGÉ, le même jour** (Fabien : « lance le premier passage rangé du code ») —
    référence validée : **37 tâches jouables sur 48** (`build_code_bench --limit 30`), puis **36 sur
    49** après la relecture du périmètre (⑦ ci-dessous ; `58fb8763704e` écartée au même motif :
    `batch_views.py` > 60 000 caractères). Le passage non
    rangé de l'après-midi a montré pourquoi rien n'aurait jamais été rangé : gemma4:12b en `error` sur
    37 tâches sur 37, qwen3.8 sur 7. Sonde d'un appel réel (gemma4:12b, tâche `5060491b2d3f`) :
    `done_reason: length`, 15 306 jetons lus + 12 342 de RAISONNEMENT = la fenêtre d'appel (27 648),
    0 caractère de réponse ; qwen3.8 atteignait le délai d'un appel du rôle (`run_task`, 900 s). Une
    erreur n'étant jamais gardée, ces tâches se rejouaient à chaque passage. ✅ **Répondu SANS texte
    est un échec du modèle, quel que soit le fournisseur** (`code_bench.spent_budget`, verdict
    `no_answer`, gardé et rangé comme `window`) — la règle de l'assistant (`assistant_engine._llm_call`)
    et de `llm_gateway_check.probe_outcome`. ✅ **Un DÉLAI local se rejoue une fois** (verdict
    `timeout`, gardé, rejoué au passage suivant ; le second délai donne `no_answer`) : les 900 s d'un
    appel couvrent aussi le chargement et la file d'Ollama, une seule occurrence ne juge pas le modèle.
    Un délai DISTANT reste une `error` (une coupure du fournisseur), comme le délai d'un relais.
    ✅ **Une réponse écrite par un RELAIS n'est pas celle du modèle mesuré** (`code_bench.relayed`, la
    clé `relayed` de `role_utils.write_output`) : le rôle relaie un fournisseur saturé vers un autre
    modèle (`role_utils._relay`) — le banc l'aurait crédité au modèle demandé ; c'est une `error`.
    ⚠ Ces deux lectures reposent sur le TEXTE du journal du rôle (`<fournisseur> : <erreur>`,
    `role_utils.call_llm`) : un changement de ce format les rend muettes — la garde le dirait.
    Le budget lui-même (`ANSWER_TOKENS` = 8 192 jetons pour le raisonnement ET la réponse, délai de
    900 s) est une CONDITION DE MESURE : le changer change ce que la note mesure, les tentatives
    gardées ont été jouées sous lui. Le passage manuel est borné par le DÉBUT de la plage des tests
    (`night_window`) : la nuit reprend ensuite par le rattrapage.
    **Résultat du passage (fini le 2026-12-21 à 23:33, avant l'échéance de 02:00)**, part de tâches
    échouées sur 36, mesuré dans le journal du passage et en base :
    | modèle | échouées | réussies | échecs du modèle (`failed` / `no_edit` / `no_answer`) | à rejouer | rangé |
    |---|---|---|---|---|---|
    | `ilaas:gemma-4-31b` | **0,778** | 8 | 22 / 6 / 0 | 0 | ✅ la seule note |
    | `ollama:qwen3.8:latest` | 0,444 | 20 | 10 / 3 / 2 | 1 délai | ⏳ |
    | `ollama:qwen4:latest` | 0,500 | 18 | 4 / 3 / 7 | 4 délais | ⏳ |
    | `ilaas:qwen-3.8-27b` | 0,528 | 17 | 10 / 4 / 0 | 5 erreurs | ⏳ |
    | `ollama:gemma4:12b` | 1,000 | 0 | 0 / 0 / 35 | 1 erreur | ⏳ |

    Une part à rejouer empêche de ranger (`bench_code_fix`, `not unfinished`) : les taux ⏳ ne sont
    pas des notes, et ils changeront (un délai rejoué peut réussir). L'ensemble du code est NÉ de la
    note de gemma-4-31b : la nuit fait entrer les six modèles LOCAUX qui y manquent (qwen3.8, qwen4,
    gemma4:12b, et gemma4:e4b, qwen3.5:4b, Muse-Glimmer 30B, jamais passés), dans la plage des tests ;
    les tentatives déjà jouées ne se rejouent pas. ⚠ `ilaas:qwen-3.8-27b` n'y entre pas : le
    rattrapage ne fait entrer que les modèles locaux (`model_evaluation.catch_up`) — ses 5 erreurs
    se rejouent par « Mesurer… » ou `measure_model`. gemma4:12b : 35 réponses vides sur 36, le budget
    de 8 192 jetons épuisé en raisonnement (sonde ci-dessus) — sous cette condition de mesure, il ne
    répond pas à la tâche.
    **Revérification du même jour (relecteur neuf), corrigé** : ① le rattrapage tenait le worker GPU
    jusqu'à l'échéance AU MILIEU de la nuit — il la ferme désormais (`Scenario.last`, lu par
    `NightPlan.ordered`), et les ensembles joués la nuit seulement y entrent APRÈS les autres
    (`measures.catch_up`) ; ② un passage fini avec des erreurs n'était pas « inachevé » : l'entrée
    attendait 7 jours — une erreur, comme un délai en attente, compte désormais à jouer ; ③ la trace
    d'entrée s'écrivait APRÈS l'envoi et recouvrait l'oubli d'un passage aussitôt fini
    (`_enter_bench`) ; ④ un seul message pour « répondu sans texte » : Ollama rend désormais
    `EMPTY_RESPONSE_ERROR` (il rendait son propre texte, que l'assistant ne reconnaissait pas — une
    réponse vide d'un modèle LOCAL y finissait en 502 au lieu d'un nouvel essai sans raisonnement, et
    `llm_gateway_check` la comptait en panne) ; ⑤ B1 manquait au tirage d'une tâche SECONDAIRE
    (`model_selector._measured_alongside` comparait toutes les parts de famille : un modèle mesuré sur
    le seul code entrait dans tout tirage de génération de texte) — avant/après sur le catalogue réel :
    168 tirages, 0 différence (aucune ligne mono-famille rangée à ce jour) ; ⑥ une tentative `window`
    ne compte plus dans la durée prévue (`expected_seconds`) ; ⑦ la tâche `e417d16565dc` avait été
    validée avant le contrôle du périmètre du rôle : refusée pour TOUT modèle
    (`assistant_engine.py` > 60 000 caractères numérotés), elle aurait bloqué tout rangement —
    `code_bench.recheck_scope`, rejoué par `build_code_bench` sur toute tâche jouable non relue.
    Gardes : `CodeFixBenchTest` (budget, relais, délai rejoué, périmètre relu), `tests_measures`
    (nuit en dernier, trace avant l'envoi), `tests_nightly_modes` (`last`), `tests_task_declared` (B1
    au secondaire), `tests_seed_top_p` (réponse vide d'Ollama) — contre-épreuves rouges.
    ⚠ **Consigné, non corrigé** : une tâche Celery au-delà du délai de visibilité (6 h) peut être
    RE-LIVRÉE (`reference_tache_longue_redelivree`) — un second passage du même modèle jouerait alors
    en parallèle, et `_save_attempt` n'a pas de verrou ; la borne de la nuit (≤ 6 h) l'évite
    aujourd'hui, un passage manuel sans échéance non.
  ✅ **Évaluer dans la DURÉE — décision de Fabien du 2026-12-21 (soir), construite le jour même** (*« on
  ne va pas pouvoir rendre les évaluations des modèles systématiques et redondantes, sinon on va
  remplir tout le calendrier des tâches de WAMA […] mener les évaluations petit à petit dans la durée
  et ne systématiser les évaluations que pour les nouveaux modèles qui rentrent dans WAMA […] Un
  modèle déjà évalué qui a correctement terminé son évaluation n'a pas à la refaire de façon
  récurrente […] les modèles devenus moins bons ou obsolètes seront proposés au retrait
  automatiquement. On a déjà construit quelque chose pour cela. C'est à unifier »* ; accord sur le
  découpage par `/implementation`) :
  - **Le partage des domiciles.** Tout ce qui tient à l'ÉVALUATION des modèles — la politique : qui
    entre, dans quel ordre, ce qui est périmé, qui est dominé, qui est proposé au retrait
    (`unused_models`) — relève du model manager ; le CONTRAT des mesures reste dans `common/catalog/`
    (décision du 2026-11-29, §10.11 : le Lab et Data en déclarent aussi). Le PLANIFICATEUR des tests
    relève de la supervision (`WAMA_VERIFICATION §12.8`). **Un seul planificateur place tout le travail
    de la nuit** : l'évaluation dit ce qui est dû et ce que ça coûte, la campagne décide quand.
    ~~⚠ *Intention, pas encore l'état* (relecteur neuf du 2026-12-21) : la règle « une entrée ne part
    que si sa durée tient avant l'échéance » vit aujourd'hui en DEUX endroits — pour un scénario dans
    `nightly_tests.run_all` (repli : son délai déclaré), pour une entrée dans
    `model_evaluation.EntryBudget` (repli : une par nuit), donc hors de la supervision. À réunir avec
    ④ T4, quand la campagne portera ses évaluations.~~ ✅ **Réunie le 2026-12-22** : la règle ne vit
    plus qu'au planificateur (`nightly_plan.plan_nights`, unités `Work`) ; `EntryBudget` est retiré.
    Reste de ④ T4 : la campagne et ce qui reste à mesurer, lus par la supervision.
  - **Ce que l'existant faisait déjà** (relu, ne pas refaire) : un modèle évalué ne se réévalue jamais
    — il est dans l'ensemble, plus aucune case ne manque (`missing_cells`) ; une entrée en file ou en
    échec n'est pas reposée avant 7 jours (`ENTRY_RETRY_DAYS`) ; la dominance propose au retrait
    (`unused_models.DOMINATED`, supervision) ; le banc du code est borné par l'échéance (C8).
  - **Ce qui ne tenait pas, mesuré avant** : la nuit comptait des ENTRÉES (20) et non du temps, et
    ses cards de lot n'avaient aucune échéance. Cases dues le 21/12 : **93 rejouables** (8 modèles,
    19 lots de transcription et un banc OCR), durées de lot mesurées **40 s à 327 s** par entrée
    (médiane des cards du lot).
  - ✅ **L'installation fait entrer le modèle AUSSITÔT** (décision du 2026-12-19, n° 4 —
    `model_evaluation.queue_enrollment`), comme le bouton « Mesurer… » et l'outil `measure_model`.
    Fabien, le 2026-12-21 au soir : *« l'installation doit faire entrer le modèle tout de suite, mais
    seulement en tirage manuel. De plus, on a prévu qu'un modèle puisse être tiré par sa note à
    priori avec la cascade. […] On a déjà mis en place le fait qu'une tâche utilisateur passe avant
    les tests et évaluations. »* Ce que le code porte de « tirage manuel » : dans un lot, la card
    d'entrée reçoit le modèle posé à la main (`model_evaluation._enter_lot`, `update_item_settings`),
    jamais « auto ». **Précisé par Fabien le 2026-12-22** : *« seulement en tirage manuel signifie en
    tirage manuel. Le modèle est proposé en tirage manuel, seul l'auto ne le prend pas car il n'a pas
    de note »*. En attendant sa note interne, le modèle sert : choisi à la main, ou tiré par la
    cascade s'il porte une note sur l'un de ses étages (`model_selector._quality_ladder` : mesure
    WAMA, famille, indice unifié, bancs tiers et leurs lectures inter-échelles, a priori déclaré).
    *Reformulé le 2026-12-23 (Fabien : « un nouveau modèle ajouté ou tout modèle est tiré en auto
    en suivant la cascade […] La question est au-delà de la cascade ») — la version de la veille
    traitait le nouveau modèle comme un cas à part ; il n'y en a pas.* Tout modèle, nouveau compris,
    passe par la même cascade (`model_selector._quality_ladder`, l.389-540) : mesure WAMA → sous-
    indice de famille → indice unifié → banc tiers → échelle commune → rang centile → échelle la
    plus partagée → a priori → (un seul noté) → TAILLE (`vram`, VRAM déclarée, locaux seuls,
    l.534-536) → aucune note ; un étage classe s'il compare au moins deux modèles. Deux faits
    mesurés le même jour : ① le nombre de PARAMÈTRES est déjà un étage, l'a priori structurel
    (`model_quality.apriori_quality_index`, log₂ des paramètres effectifs + contexte +
    quantification) — mais calculé pour les seuls LLM Ollama (`model_registry.py:3685`) ; hors
    d'eux, l'a priori n'existe que pour la musique (`DECLARED_PRIORS`). ② « Au-delà de la
    cascade » se mesure (`draw_snapshot.take`, compte système, machine au repos, 95 lots) : 35
    classés à la taille, 7 sans rien ; sur les 35, 21 n'ont qu'un modèle (pas de choix) et 14
    départagent plusieurs modèles par leur VRAM déclarée (détection de l'anonymizer, synchro
    labiale, séparation de pistes, amélioration audio, agrandissement, vidéo, analyse de visage,
    mise en page, PII). Leurs paramètres sont rarement relevés (9 modèles sur 33 ; 170 locaux sur
    415 en tout) et la VRAM y départage mal (six agrandisseurs à 0,1 Go ; talkinghead 0,2 contre
    MuseTalk 4). À côté, la règle Q10 (`unrated_verdicts`, ce n'est pas un étage) fait tirer un
    modèle que l'étage retenu ne note pas quand il gagne même au pire, coût MESURÉ : 34 tirages ce
    jour-là (`ollama:qwen3.5:4b` 22, `describer:blip` 8, Kokoro ONNX 3, LinTO 1). ⏳ La question
    posée à Fabien : que fait « auto » dans un lot où rien n'est noté — garder la taille en
    dernier recours, étendre l'a priori structurel (paramètres) à tout modèle local dont les
    paramètres sont relevés, ou ne lire taille et paramètres qu'entre variantes d'un même modèle
    (`base_model` + `base_model_relation`, déjà déclarés). Le remède de fond reste une NOTE sur ces
    tâches (mesure par tâche, bancs tiers), comme pour Qwen4. Sur la priorité : voir ③ ci-dessous.
    **Décidé par Fabien le 2026-12-23** : *« variantes d'un même modèle et notes […] Pour la vram,
    ok ça départage mal, mais c'est le curseur rapide/qualité qui tranche. Donc les 2 ensemble »* —
    la taille reste le dernier recours (le curseur arbitre, avec l'ETA mesurée quand elle existe),
    et la taille / les paramètres se lisent entre variantes d'un même modèle. Et le VOCABULAIRE :
    *« ce que j'appelle note à priori est tout ce qui donne une indication via les benchmarks,
    indices, positions, notations, centiles, caractéristiques […] tout ce qui vient d'informations
    sourcées avant la mesure interne dans wama. Ce n'est pas qu'un niveau de la cascade »* — la
    « note a priori » couvre donc les étages 2 à 8 et la taille ; l'« a priori structurel » du §0
    (paramètres, contexte, quantification, MoE) n'en est qu'une part. Amélioration voulue : d'autres
    sources de notes sur le web, et la mesure interne. Mesuré le même jour (lecture seule, compte
    système, 95 lots) : ① variantes DÉCLARÉES côte à côte dans un lot : Kokoro / Kokoro ONNX
    (`quantized`), LTX bf16 / fp8 et les cinq tailles YOLO de plaques (même `platform_ref`), ACE-Step
    1.5 / sft / xl-sft (`finetune` : un dérivé, pas le même modèle), FLUX / sa LoRA de logo (dorsale,
    pas une variante) — dans AUCUN de ces lots une variante n'est notée et l'autre non, donc la règle
    des variantes ne changerait aucun tirage aujourd'hui ; les notes de banc passent déjà d'un modèle
    à sa quantification (`benchmark_sync.py:646`). ② l'a priori structurel ne classe aucun lot de LLM
    (l'étage `prior` ne classe que la musique, par `DECLARED_PRIORS`, et la traduction, un seul
    modèle). ③ la réduction MoE : paramètres effectifs √(totaux × actifs), les actifs ESTIMÉS par
    totaux × experts actifs / experts totaux (`model_quality.active_params_b`, qui se dit « borne
    basse » : les couches partagées, toujours actives, n'y sont pas) — double réduction ; sur
    l'exemple de l'en-tête (`qwen3.6:35b`, 8/256), 1,1 Md d'actifs estimés pour ~3 annoncés, l'indice
    d'un dense de 6 Md. La fiche (experts, actifs) n'est pas gardée au catalogue : aucune clé
    `expert` dans `extra_info`, la réduction ne se vérifie plus après la découverte. ⏳ Proposé à
    Fabien : garder la fiche structurelle de chaque modèle local ; CALIBRER les caractéristiques sur
    les notes sourcées (le poids des paramètres, de la quantification, du MoE mesuré sur les modèles
    qui ont les deux) au lieu de poids posés à la main ; les sources de notes des tâches sans note.
    **Décidé par Fabien le 2026-12-23 (suite)** : *« oui, garde la fiche structurelle et calibre sur
    les notes sourcées […] on ne restreint pas les comparaisons des caractéristiques par variantes
    […] On conserve donc la comparaison plus générale »*, et *« tu pourras faire entrer les nouvelles
    sources de benchmark dans wama »*. ✅ Livré le même jour :
    ① **la fiche structurelle** — la découverte Ollama garde ce qu'elle lisait puis perdait : experts
    (`experts_total`, `experts_active`), architecture, et les actifs que le TAG publie (« 35b-a3b »,
    `params_active_declared`), qui passent devant le ratio d'experts ; clés déclarées au vocabulaire
    (`model_capabilities`, avec `params_total_b` / `params_active_b`, écrits depuis le 2026-08-19 sans
    y figurer). Une lecture, `model_quality.structural_fiche`, qui prend aussi les paramètres relevés
    dans les en-têtes des poids du Hub (`extra_info['weights']`) : rien n'est recopié.
    ② **le calibrage** — `model_quality.characteristics_calibration`, relevé par
    `manage.py unified_index --characteristics` : par ÉCHELLE (jamais deux mélangées), la note brute
    (logit) sur log2 des paramètres que le nom publie (`benchmark_sync.name_params`). Mesuré :
    | échelle | modèles (MoE) | R² totaux | R² √ | R² actifs |
    |---|---|---|---|---|
    | `arena_elo_text` | 92 (21) | 0,40 | 0,23 | 0,05 |
    | `arena_elo_vision` | 26 (6) | 0,21 | 0,07 | 0,01 |
    | `aa_intelligence_index_v5` | 11 (3) | 0,08 | 0,01 | 0,02 |
    | `linagora_wer_fr_7_datasets` | 19 (2) | 0,23 | 0,21 | 0,17 |
    **Le MoE vaut ses paramètres TOTAUX** : partout les totaux prédisent le mieux, la √ moins bien, les
    actifs le moins bien ; l'exposant libre sort négatif (−1,4 sur l'Arena texte), la génération récente
    des MoE s'y mêlant — d'où zéro et non un bonus. `MOE_ACTIVE_EXPONENT = 0` révise la √ du 2026-08-19
    (son cas, qwen3.6:35b contre qwen3.8, est classé par les notes sourcées). Mesuré avant : un seul MoE
    local (`ollama:qwen4:latest`, a priori 44,17 → 69,18 à la prochaine synchro), considéré par 24
    tirages, tous classés plus haut (indice unifié 22, mesure WAMA 2) — **aucun tirage ne change**.
    Les paramètres, eux, prédisent FAIBLEMENT la note dans une échelle (R² de 0 à 0,46, pente positive
    partout sauf AMI-Cleaned) : un signal réel mais faible, ce qui fonde « la taille en dernier recours,
    arbitrée par le curseur ». ⏳ la quantification et le contexte ne se calibrent pas sur ces notes (les
    bancs notent le modèle d'origine, sans contexte publié) : leurs poids restent déclarés. 🔄 les
    sources de bancs des tâches sans note (③ de la proposition ; « tu pourras faire entrer les
    nouvelles sources de benchmark dans wama ») : ✅ le PII Masking Benchmark, 8ᵉ source
    (`benchmark_sync.load_piimb`, détail `PROSPECTION_PIPELINE`, session du 2026-12-23) ; ✅ MVSep,
    9ᵉ source (séparation de pistes, `benchmark_sync.load_mvsep` — « oui, branche MVSep », Fabien le
    2026-12-23, licence des données non écrite : le mélange en quatre pistes et la batterie pièce par
    pièce, chaque ligne rattachée à un modèle par `MVSEP_ROWS`, jamais par ressemblance) ; rien de
    lisible pour la synchro labiale, l'agrandissement, l'analyse et la détection de visages ou de
    plaques.
    ⏳ **Dire à l'utilisateur quels modèles sont les meilleurs pour SON usage, sans surcharger
    l'interface** (besoin noté par Fabien le 2026-12-23, transmis par la session « Lots d'évaluation
    du Transcriber » ; « consigne le besoin en ⏳ »). Rien n'est décidé : ni la surface (volet du
    modèle, réglages d'une card, assistant), ni la forme. Ce qui existe déjà et qu'une réponse
    lirait sans rien recalculer : la fiche de qualité d'un modèle (`quality_facts`), les notes par
    famille (`detail['families']`, `benchmark_meta['family_scores']` — par piste pour MVSep, par
    domaine pour AA), l'usage d'un compte (`USAGE_PROFILES`) et le tirage lui-même
    (`select_model(report=…)`, qui dit déjà ce qu'il a écarté et pourquoi).
    ⚠ **Écart de session retiré le soir
    même** : `0f9c4327f` avait remplacé l'entrée par une MARQUE que la nuit plaçait en tête
    (`request_measure`, `entry_order`) — une variante de la décision du 19/12, relevée par Fabien
    (« tu n'as pas suivi ce qui est en place et décidé »). Marque, ordre et clé
    `extra_info['measure_requested']` sont retirés ; la nuit reprend l'ordre stable (clé de modèle).
    Aucune ligne en base ne portait la marque (le code n'avait pas été relancé).
  - ✅ **Le TEMPS de la nuit** (`model_evaluation.EntryBudget`) : le rattrapage ferme la campagne, et une entrée
    n'est posée que si sa durée MESURÉE tient encore avant l'échéance de la campagne — la règle d'un
    test (§12.6 de `WAMA_VERIFICATION`). La durée d'une entrée : pour un lot, la médiane des cards
    RÉUSSIES du lot (même entrée, autres modèles ; une copie qui échoue garde la durée de sa card
    d'origine — mesuré : lots 498 et 499) ; pour un banc, la durée des passages finis, tracée par
    `replay_bench_task` (`entry_durations`). Une durée que rien ne mesure : une entrée par nuit
    (`UNMEASURED_PER_NIGHT`). `NIGHTLY_ENTRIES` (20) reste un plafond de sûreté. Le scénario dit ce
    qu'il laisse à la nuit suivante. Simulation sur la base réelle
    (lecture seule) : 20 entrées posées, **28 min** estimées, 73 cases pour les nuits suivantes ;
    remesuré après le retour à l'ordre stable (même soir) : 20 entrées, **26 min**, 79 cases restantes
    — c'est le plafond de 20 qui arrête la nuit, pas son temps.
    → *Depuis le 2026-12-22 au soir* : ces durées sont celles que chaque unité déclare au
    planificateur des tests (`model_evaluation.queued_work`) ; une entrée sans durée mesurée prend la
    médiane des mesurées (sinon le plafond du scénario) au lieu d'« une par nuit », et `EntryBudget`
    est retiré. `NIGHTLY_ENTRIES` reste le plafond du rattrapage lancé à la main (sans plan).
    Gardes : `tests_measures` (durée mesurée qui tient, une entrée de durée inconnue par nuit,
    l'installation qui fait entrer aussitôt, durée d'un lot sur ses cards réussies) —
    contre-épreuves rouges. *(Les deux premières sont retirées avec `EntryBudget` le 2026-12-22 au
    soir ; c'est `test_each_due_entry_is_declared_to_the_planner_with_its_measured_duration` qui
    garde la durée déclarée — relu le même jour.)*
  - ✅ **① La POLITIQUE au model manager** (le même jour) : `enroll`, `catch_up`,
    `EntryBudget`, les traces d'entrée et `queue_enrollment` déplacés MOT POUR MOT
    dans `model_manager/services/model_evaluation.py` ; le catalogue (`common/catalog/measures.py`)
    garde le contrat — ensembles, tâche, éligibilité, cases manquantes, durée d'une entrée — et lit
    les traces par import paresseux. L'identifiant du scénario (`common.measures.catch_up`) ne change
    pas : ses durées mesurées y sont rangées.
  - ⏳ **Le reste du chantier unifié, dans l'ordre** : ② les cases PÉRIMÉES (nouvelle version d'un modèle, corpus qui grandit : P4 précisé, §9) —
    mesuré le 2026-12-21 : un corpus qui grandit est déjà une ligne de plus (un lot ou une référence
    neuve = un ensemble neuf, où tout modèle manque), et un modèle d'une autre version a déjà sa clé
    de catalogue (une colonne de plus) ; reste la MÊME clé à des poids nouveaux, que rien ne voit :
    27 modèles installés gardent `extra_info['hf_snapshot']`, mais aucune note rangée ne garde la
    révision sous laquelle elle a été mesurée. Et une référence qui change sous le même nom :
    **0** des 177 séries rangées ne portent deux empreintes (`reference_sha256`). Piste : la
    révision du modèle dans le `detail` de chaque note, une case périmée quand elle diffère ;
    ③ la priorité : ce qui est EN PLACE — la campagne des tests (`_nightly_tests`) et les passages de
    banc (`_measure_replay`) partent au palier `basse` (`resource_governor.APP_TIERS`), toute tâche
    d'utilisateur passe devant eux dans la file GPU ; ✅ depuis le 2026-12-22, les cards d'entrée de
    LOT aussi : elles appartiennent au compte d'évaluation, qui part au palier `basse` quelle que soit
    l'app (T3 (a) de `WAMA_VERIFICATION §12.7`, construit ce jour-là, précisé par Fabien : *« uniquement
    les évaluations de modèles hors tâches »* — le lot de comparaison d'une personne reste une tâche,
    au palier de son app). L'entrée immédiate à l'installation ne passe donc plus devant personne ;
    elle n'a toujours ni plafond ni échéance (`enroll_models_task` → `enroll`), et une card d'entrée
    déjà EN COURS n'est pas interrompue (la priorité réordonne, elle ne préempte pas). ✅ (b) « céder
    la place » : construit le 2026-12-26 (`nightly_plan.held_by`, `WAMA_VERIFICATION §12.12`). ④ T4 (la campagne
    et ses évaluations dans la supervision : reports, retards, ce qui reste à mesurer ; la règle
    d'admission réunie, ci-dessus ; une entrée `Mechanism` pour les mesures, absente de
    `common/mecanismes.py` — `model_evaluation.py` y est « non rattaché »). Remarques du relecteur
    gardées : la durée d'un lot refait la règle de `global_queue.typical_seconds` sur une autre
    population (les cards du lot, compte d'évaluation compris) ; `UNMEASURED_PER_NIGHT`,
    `NIGHTLY_ENTRIES`, `ENTRY_RETRY_DAYS` ne passent pas par « Seuils et limites » (décision 6 du
    2026-12-15).
  ⏳ le manifeste `dataset` des
  tâches (①, la lecture `datasets.seen_in_training`) : la référence porte ses dates, pas encore de
  manifeste. Cadrage d'origine (2026-12-20) : **Mesuré** sur
  l'historique (120 jours, 4 097 commits) : **381** correctifs touchent UN fichier de tests et un ou
  deux fichiers de code, sans autre fichier que `.py`/`.md` — par lignes de code changées : 67 de
  1 à 10, 158 de 11 à 40, 117 de 41 à 120, 39 au-delà — la matière du jeu existe. **Tracé, par l'existant** : chaque tâche = l'état du
  parent, le fichier de garde du correctif posé, la garde ROUGE constatée (sinon la tâche sort) ;
  l'exécutant = le rôle `task` de wama-dev-ai en écriture (`run_task.py`, édits proposés et contrôlés,
  `--apply`), le modèle tiré pour le compte ; le verdict = la garde verte ET le reste de son module
  vert. **Ce qui manque, et pourquoi ce n'est pas une marche de fin de session** : un arbre ISOLÉ
  par tâche (`git worktree`, `.env`, migrations recopiées, venvs reliés, base de test à part —
  recette d'`AGENTS.md`, discipline git), joué dans la file de nuit sans tenir le GPU des
  utilisateurs. Ordre proposé : ① manifeste `dataset` des tâches dérivé de l'historique (sans GPU) ;
  ② le passage d'une tâche en arbre isolé, à blanc (garde rouge puis verte avec le VRAI correctif :
  la tâche est jouable) ; ③ les modèles, file de nuit, lots sur `wama_evaluation`. Relevé par la
  revérification du 2026-12-20 : la **contamination** — un correctif public du dépôt a pu être vu à
  l'entraînement ; le manifeste de ① déclare la date de chaque tâche et ne garde pour un modèle que
  celles d'après sa coupure (la lecture `datasets.seen_in_training`) ; l'**application** des édits
  du rôle `task` sans geste humain est le palier « application directe » qu'`AGENTS.md` réserve à
  une décision de Fabien (ici dans un arbre jetable, jamais le dépôt — à lui faire trancher) ; la
  **sortie** : des lignes `ResultEvaluation` par un protocole de banc (le patron de `bench.REPLAY`),
  pour que M1-M3 la prennent sans rien de plus.
- ✅ **M9** — un modèle NOMMÉ est honoré ou le refus est dit, par la porte commune
  `check_chat_model` (catalogue, clés, profil) : l'ARBITRE par le paramètre `decider` de la
  délégation (cette vague seulement, il ne siège pas ; refusé → `decider_refused` dans le
  résultat, arbitre tiré) ; le modèle du TOUR par l'outil `set_my_assistant_model` (le réglage
  durable du sélecteur web, de `!modele` et de l'API v1), qui dit qu'il vaut à partir du message
  suivant — le modèle d'un tour est tiré avant la lecture de la demande.
- 🔄 **La TRADUCTION, tâche mesurée (2026-12-20, décision de Fabien : « oui pour la tâche
  translation et FLORES+ »)** — ✅ la tâche `translation` (`ModelTask.TRANSLATION`, tag Hugging Face,
  catégorie `nlp`) : tâche PRINCIPALE de translategemma (qui portait jusque-là la spécialité
  `translation`, écrite désormais vide par la découverte — la synchronisation fusionne clé par clé),
  tâche SECONDAIRE de tout modèle de conversation (`MODALITY_TASKS` : le TEXTE ouvre la traduction,
  `add_flagged_modalities` lit aussi les modalités de la tâche). Le Translator tire PAR LA TÂCHE
  (`options_query: {"task": "translation"}`, brouillon et jumelle régénérée) : un généraliste n'y entre
  au tirage automatique qu'avec une note pour elle (`_secondary_task_readings`, règle du 18/12) ; le
  générateur de glu reconnaît le métier par la tâche du select (`run_codegen.BRICKS_BY_TRIGGER`).
  ✅ le protocole `translation` du banc (`bench._bench_translation`, `sentence_chrf_v1`) : chaque
  phrase par le traducteur COMMUN (`TranslatorService`, modèle désigné, sans cache, compte pour un
  distant — `ACCOUNT_BOUND`), jugée par chrF (`sacrebleu`) ; l'item est la phrase (`100 − chrF`), le
  chrF du corpus par paire voyage au détail ; rangé (`TranslationBench`, `REPLAY`), donc M1–M3 le
  reprennent — pour un modèle LOCAL : un distant n'est pas rejoué (⚠ plus bas). Les PAIRES et les langues sont des données de la référence (`pairs`,
  `files`) : le multilingue (au-delà de fr↔en, demandé par Fabien pour plus tard) n'est pas du code.
  ✅ le lecteur `flores_jsonl` (`dataset_formats.TRANSLATION_READERS`), le sujet `text` des jeux.
  ✅ FLORES+ entré par la ROUTE des jeux (`datasets.acquire`, `manage.py acquire_dataset` —
  `WAMA_APPRENTISSAGE §8ter`, « Le patron devient un GESTE », éprouvée et corrigée ce jour-là :
  le Hub limite ses appels, d'où un tirage fichier par fichier) : `sources/flores_plus/678db6d4/`,
  528 fichiers vérifiés contre l'empreinte publiée, comptes de la fiche relus (997 / 1012 phrases),
  empreinte recomptée par `check_datasets --fingerprint` (0 écart) ; manifeste
  `manifests/datasets/flores_plus.json` ; référence `benchmarks/translation_flores_plus_fr_en_v1`
  (devtest, fr→en et en→fr, 2 024 phrases). Essai NON rangé (10 phrases, `ilaas:gemma-4-31b`,
  compte de Fabien) : chrF du corpus 81,3 en→fr et 76,1 fr→en, chrF moyen par phrase 77,2,
  0 échec, ~3 s par phrase. L'essai a corrigé l'affichage de `bench` (la traduction s'imprimait
  comme un banc de rappel, puis l'écart — une FRACTION — était lu comme des points de chrF).
  ✅ le premier passage RANGÉ (2026-12-20, `manage.py bench --task translation --benchmark
  translation_flores_plus_fr_en_v1 --record`) sur `ollama:translategemma:12b`, seul candidat par sa
  tâche principale (Q4_K_M, 8,1 Go en VRAM mesurés par Ollama — et non ~12,7 Go comme écrit la veille) :
  les 2 024 phrases, 0 échec, chrF du corpus **69,9 en→fr** et **68,92 fr→en**, chrF moyen par phrase
  69,47 (écart rangé 0,3053), 0,48 s par phrase (`ResultEvaluation` n° 2743). L'ensemble de mesure
  existe (`measures.evaluation_sets()` : `bench:TranslationBench:sentence_chrf_v1:…`, relié au jeu
  `flores_plus`, rejeu sur 2 024 phrases), `missing_cells` n'y relève aucune case. Tirages (photo
  avant à 12:12, `draw_snapshot --compare`) : AUCUN tirage de traduction ne change — seul candidat, il
  était déjà tiré partout (base `prior`) ; les 48 changements relevés sont des tirages de
  transcription (bases `percentile` → `unified`, chantier M8 d'une session sœur).
  ✅ Un généraliste n'y entre qu'en le NOMMANT (`--models`), et sa note rangée l'ouvre au tirage
  automatique de la traduction — décision de Fabien le 2026-12-20 (« Oui, lance le passage de
  gemma-4-31b sur FLORES+ ») : `ilaas:gemma-4-31b`, même population (2 024 phrases), 0 échec, chrF
  du corpus **72,63 en→fr** et **70,73 fr→en**, chrF moyen par phrase 71,86, 0,51 s par phrase par
  ILaaS (compte de Fabien). Il dépasse translategemma:12b de **~2,5 points** sur la même population
  (et non ~11 : l'essai de 10 phrases surestimait). Tirages (photo `before_g31_translation_2026-12-20`
  prise avant que la note ne soit écrite) : **30 changent, tous `app|translator_01.model`**, pour les
  deux comptes que le profil ouvre au distant (Fabien, Démo_IATOU) — `ilaas:gemma-4-31b` partout sauf
  au repos aux curseurs 0 et 15, qui gardent translategemma:12b (vu désormais par la mesure interne
  au lieu de l'a priori). `system` et `fmoreau` ne bougent pas, et `task|translation` non plus :
  un tirage par la seule tâche n'a pas l'ouverture DÉCLARÉE d'un select (`options_cloud`,
  `auto_model.resolve_model_choice`, `declared_cloud_keys` seulement avec un champ) — il reste local,
  par construction, pas par un écart.
  ✅ `translator.DEFAULT_MODEL` (`ilaas:gemma-4-31b`, figé) a cédé au tirage commun de la tâche pour
  le compte, le même jour (décision de Fabien) — détail et mesure avant/après : `WAMA_LLM.md §2bis`,
  bloc « la traduction est une TÂCHE ».
  ⚠ Le rejeu par la mesure (`replay_bench_task`) ne passe pas de compte : un modèle DISTANT n'y entre
  pas plus que pour l'OCR (écart d'avant, non élargi ici).
  **Revérification du 2026-12-20 (relecteur à contexte neuf, chaque écart confronté au code)** —
  ✅ ramenés : la règle « le banc peut faire tourner ce modèle » écrite trois fois (`bench.py`, OCR,
  traduction, modèles nommés en secondaire) → `bench.runnable_for_task` ; le banc de traduction ne
  lisait pas `WAMA_GPU_SAFE_MODE` (seul banc local dans ce cas) ; le tirage de la tâche n'honorait
  pas le niveau « cloud si WAMA est saturé » (`drawn_llm(task=…)` passe désormais
  `saturation_cloud_keys`) ; la garde « une seule voie de traduction » avait son propre parcours du
  code (→ `library_index.code_files`), et celle du Describer ne jouait pas le worker (→
  `describer/tests_pipeline`) ; `datasets.acquire` rangeait un dépôt qui ne publie AUCUN fichier, et
  recopiait l'adresse du Hub (→ `hub_datasets()`, l'adresse déclarée de la source) ; un tirage qui
  lève sous le repli du traducteur ressemblait, à la photo, à un translategemma voulu (→ `error`
  porté par le rapport du tirage et noté par `draw_snapshot`).
  ⏳ restent, nommés :
  1. ~~**`sacrebleu` n'est pas déclaré par la route**~~ — ✅ **Soldé le 2026-12-21** (Fabien :
     « déclare sacrebleu par la route ») : la garde `EveryImportedLibraryIsSeededTest` le relevait
     (`library_index.unseeded()`), rouge depuis `5e38d3b70` sans que la revérification la lance.
     Semé (`manifest_export --kind library sacrebleu`, rôle `tooling` comme les autres librairies
     de banc), projeté par `write_back` sur sa clé, autorisé et relevé par `install_library
     sacrebleu --allow --apply` (simulation : rien à installer, 2.6.0 déjà dans les trois venvs).
  2. **Le modèle du traducteur n'est ni nommé à la ligne du process ni passé à la route**
     (`ctx.ensure_model`) par ses glus — 🔄 **le Describer aligné le 2026-12-21** (Fabien : « il faut
     aligner, c'est un reste de portage ») : un select `translation_model` (tâche `translation`,
     distants ouverts, montré quand la sortie est en français) surveillé par `describe` — donc le
     menu dans son ⚙ (`ROUTE §F4b`, `sole_means`), le tirage du lancement pour le compte
     (`workers.translation_key` → `launch_model_choice`), la route (`ctx.ensure_model`, sans attendre
     la carte) et le service (`translate_to_french(model=…)`) ; attribué au résultat (`models`)
     DERRIÈRE le rédacteur, jamais devant : le premier modèle d'une ligne est celui sous lequel sa
     durée s'apprend (`task_skeleton._record_eta`). Une ligne de process ne nomme qu'UN modèle
     (`ProcessRun.model_key`) : le traducteur n'y est pas affiché. Jumelle `describer_01`
     régénérée (params, models, backends). → **Le même jour, le traducteur a SA ligne** (Fabien :
     deux process séparés) : le process commun « Traduction » (`translation_process`, `WAMA_LLM
     §2bis` bloc du 2026-12-21) ; `translation_model` est surveillé par `translate`, plus par
     `describe`, la ligne nomme le traducteur et sa durée s'apprend sous lui ; `translation_key` et
     `translate_to_french` sont retirés (`REMOVAL_LEDGER R311`). ⏳ le pipeline de prompts (imager, composer,
     anonymizer, assistant, `music_generation_base`) : le traducteur y est tiré par le service sans
     select ni `ctx` (`prompt_pipeline.process_prompt`, `WAMA_LLM §2bis`).
     → 🔄 **Le soir même, l'imager** : process commun « Consigne » (`instruction_process`), select
     `translation_model` de la card, langue de la consigne DÉTECTÉE (52 consignes sur 146 partaient
     au traducteur pour rien) — `WAMA_LLM §2bis`, bloc « l'ENTRÉE est un process de card ». ⏳
     anonymizer, composer, assistant.
  3. **Condition mesurée ≠ condition servie** : le banc traduit avec la langue SOURCE déclarée
     (`fr`/`en`), le Describer et la recherche de la médiathèque appellent avec `auto`, sous une
     autre consigne (`translator.py`, branche de détection) — la note FLORES+ ne la mesure pas.
     **Décision de Fabien (2026-12-21)** : « il faudra faire une évaluation sur toutes les langues
     gérées par WAMA ». ⏳ Cette union n'a jamais été établie, et aucun registre ne la porte
     (`registries.py` : aucune entrée de langue). Mesuré le même jour, en lecture seule, sur les
     modèles disponibles du catalogue (`capabilities.languages`) : 105 langues déclarées, presque
     toutes par la transcription (103) ; la synthèse vocale 17, la détection de données personnelles
     24, la génération de texte 11 — et **431 modèles de génération de texte n'en déclarent aucune**,
     translategemma compris. Les autres déclarants, hors catalogue : les selects de langue des schémas
     d'app (Describer, Synthesizer, Avatarizer, `tts/constants.py`), des constantes de backends
     (`NEMO_LANGUAGES`, PII bardsai/gliner2, audio8), le socle de confidentialité
     (`privacy/engine.BASE_LANGUAGES`).
     ✅ **Le registre des langues, le même jour** (Fabien : « oui pour […] le registre des langues ») :
     `registries.get('languages')`, DÉRIVÉ (`common/catalog/languages.py`, `registries_builtin.py`) —
     par langue, les tâches dont des modèles disponibles la déclarent, les selects de langue des apps
     qui l'offrent (un réglage dont le nom finit par `language` : le `language_mode` du transcriber
     offrait « multi » / « single »), les paires notées par le banc de traduction, et `to_measure`
     (offerte par une app, aucune paire notée) ; à part, `undeclared()` par tâche. Mesuré à
     l'écriture : **105 langues** ; paires notées `fr-en` et `en-fr` (2 modèles chacune) ; **13
     langues à mesurer** (ar, cs, de, es, it, ja, ko, nl, pl, pt, ru, tr, zh-cn) ; sans langue
     déclarée : 431 modèles de génération de texte, 27 détecteurs… ⚠ `zh-cn` (un select) et `zh`
     (le catalogue) restent deux codes : l'écart de déclaration se montre, il ne s'interprète pas.
     Garde : `tests_measures.LanguagesRegistryTest`. ⏳ Les constantes de backends et le socle de
     confidentialité ne sont pas lus (pas de déclaration commune) ; le pivot des paires à ajouter au
     banc (fr↔L ? en↔L ?) est une décision.
     ✅ **Le soir même, `undeclared()` ne compte plus que les modèles dont la langue compte** (Fabien :
     « tous les modèles ne fonctionnent pas forcément avec du texte […] comme les modèles de
     l'anonymizer ») : ce qu'un modèle lit se prend de sa déclaration d'entrées, comblée par celle de
     sa tâche (`languages.reads_text`, `default_inputs_for` — consigne `prompt`, contenu `work_text`,
     modalité `text`). Mesuré sur la base : **538 → 443** ; sortis, 95 modèles qui ne lisent pas de
     texte (détection 27, segmentation 8, agrandissement 7, OCR 6…). Garde :
     `LanguagesRegistryTest.test_a_model_that_neither_reads_nor_writes_text_needs_no_language`.
     → **Corrigé à la revérification du même soir** : ne compter que la LECTURE sortait l'OCR, la
     transcription et la légende, dont la langue est le cœur (relecteur neuf). Ce qu'un modèle ÉCRIT
     se lit au tag de pipeline Hugging Face de sa tâche (`languages.writes_text`,
     `TASK_TO_PLATFORM_TAGS` : `*-to-text`, `automatic-speech-recognition`, `translation`,
     `text-generation`) ; `handles_language` = lit OU écrit du texte. Remesuré : **452** (dont
     génération de texte 432, OCR 6, plongements 4, texte → image 3 ; aucune transcription sans
     langue). ⚠ L'identification de langue n'a pas de tag de pipeline : elle n'est pas comptée.
     🔎 **D'où viendraient les langues des modèles distants** (question de Fabien, même jour) — mesuré
     sur les 431 modèles de conversation sans langue : aucun fournisseur ne les publie par son API
     (OpenRouter, Anthropic, Albert, ILaaS : identité, contexte, prix ; jamais les langues). La seule
     source est la CARTE du dépôt du Hub que le fournisseur nomme — **197 le nomment** (OpenRouter
     194 par `hugging_face_id`, Albert 3), mais `provenance.cloud_identity` pose l'identité SANS
     requête (`provenance.py:170`) : la carte, que `huggingface_identity` lit pour une installation
     (`declared` → `capabilities['languages']`, `provenance.py:79-97`), n'est jamais lue pour eux.
     Les 234 autres (Anthropic et Claude Code 18, ILaaS 5, les 5 Ollama locaux, 206 d'OpenRouter) ne nomment aucun
     dépôt : sans déclaration, `lang_routing` les tient pour multilingues (`'*'`). ✅ *(relevé du
     2026-12-26 : fait le 22/12 (lignes suivantes).)* Décision :
     lire la carte des 197 à la synchro des fournisseurs (une requête par modèle, mise en cache).
     ✅ **Fait le 2026-12-22** (Fabien : « il faut aligner pour que chaque card de modèle qui accepte
     des langues en ait la connaissance […] il n'y a pas que Hugging Face ») — une seule règle de
     lecture, `prospector.declared_languages` (codes ramenés à leur langue, « multilingual » →
     `'*'`), par source :
     - **un fournisseur qui nomme un dépôt** (OpenRouter, Albert…) : la carte de ce dépôt, lue à la
       synchro de la clé (`cloud_models.served_card_capabilities` → `provenance.card_languages`,
       cache 7 jours, 1 h si le Hub ne répond pas) et seulement pour une ligne qui n'a pas encore
       de langues ; `backfill_platform_refs --licenses` la pose aussi sur les lignes existantes ;
     - **une famille dont l'éditeur DÉCLARE ses langues** : `FAMILLES_DISTANTES` (`languages`), la
       même déclaration humaine que la tâche ou la vue — Claude (API et Claude Code) `['*']`, la doc
       d'Anthropic, lue le jour même (« Multilingual support is available on every model ») ;
     - **un modèle Ollama** : ce que son GGUF dit (`general.languages`, lu par `/api/show` à la
       découverte), sinon la carte du dépôt dont il dit dériver (`general.base_model.N.repo_url`),
       sinon, pour un `hf.co/<org>/<dépôt>`, la carte de son propre dépôt
       (`model_registry.ollama_languages`) ; mesuré : gemma4:12b et qwen3-embedding:4b nomment
       leur base, PaddleOCR-VL et embeddinggemma déclarent leurs langues.
     Gardes : `tests_cloud_models` (carte lue une fois, famille déclarée), `tests_ollama_hub_gguf`
     (`OllamaLanguagesTest`, et la synchro qui pose les langues). ⏳ Écrit en base à la prochaine
     synchro de chaque source (après relance) ; reste sans source lisible par la machine : ILaaS
     (5) et les modèles d'OpenRouter qui ne nomment aucun dépôt (≈ 209 : OpenAI, Gemini, x.ai…) —
     une déclaration par famille, d'après la doc de l'éditeur, à décider.
     ✅ **Rattrapage joué le 2026-12-22, après la relance** (`backfill_platform_refs --licenses` et la
     synchro des sources) : modèles qui lisent ou écrivent du texte sans langue, **440 → 364**
     (`languages.undeclared()`). Restent sans source lisible par la machine : les mêmes familles
     (ILaaS, ≈ 333 d'OpenRouter sans dépôt nommé) et, mesuré ce jour-là, les gemma4 / qwen d'Ollama
     installés, dont ni le GGUF ni le dépôt de base ne déclarent de langues — une déclaration par
     famille, d'après la doc de l'éditeur, est la décision attendue.
     ✅ **Complété le 2026-12-23, OpenRouter laissé de côté** (Fabien : « on complète en laissant de
     côté OpenRouter pour le moment »). Mesuré d'abord, en lecture seule : **357** modèles sans
     langue, dont 326 d'OpenRouter ; hors OpenRouter, Ollama 11, ILaaS 5, Albert 5, locaux 10. Les
     API souveraines relues ce jour : ILaaS ne rend que `id`, `object`, `owned_by` (sa fiche
     `/models/<id>` aussi) ; Albert nomme le dépôt du Hub de ses 8 modèles, mais 5 cartes se taisent
     sur les langues. Les déclarations des ÉDITEURS relevées une à une (citation et adresse), puis,
     par décision de Fabien :
     - **une famille se déclare UNE fois**, tous fournisseurs confondus, avec sa source datée —
       `provenance.PUBLISHED_LANGUAGES` (désignée par la clé de catalogue ou le dépôt), l'étage le
       plus bas comme `model_quality.DECLARED_PRIORS` : la carte d'abord, la famille là où elle se
       tait (`identity_languages` — installation, dépôt servi, GGUF, rattrapage), et la
       synchronisation (`model_sync._sync_model`) la pose sur une ligne SANS langue qui ne nomme
       aucun dépôt du Hub (ILaaS, Claude, Ollama). Claude y a quitté `FAMILLES_DISTANTES` ;
     - la règle : une LISTE publiée → la liste (Llama 3.1 : 8 ; Mistral Small 4 : 24 ; GLM-OCR : 8 ;
       Qwen3-TTS : 10 ; TranslateGemma : les 55 paires évaluées ; SD 1.5 : anglais) ; « plus de N
       langues » sans liste → `['*']` (Gemma 4, bge-m3, Qwen3.5, Qwen3-Embedding) ; RIEN de publié →
       rien (DeepSeek V4, Qwen3.8, Qwen4, SDXL, LightOnOCR-3, Muse-Glimmer ; gpt-oss, « surtout
       anglais » ; docTR, un jeu de caractères ; ACE-Step 1.5, liste des PAROLES et non de la
       consigne de style) ;
     - **une carte muette qui nomme UN modèle de base** prend les langues de sa carte
       (`provenance.identity_languages`, la règle des GGUF d'Ollama étendue au Hub : le LoRA logo →
       FLUX.1-dev, FastWan → Wan 2.2 quand sa carte le nomme) ; la clé `languages` (au pluriel) d'une
       carte se lit aussi (BLIP) ;
     - **deux codes d'une même langue se comparent par leur base** (`model_capabilities.language_base`,
       `speaks_language`) : le `zh-cn` des selects et le `zh` des cartes ne font plus traduire à
       tort, et le registre les range sous une seule fiche. Les codes enregistrés ne changent pas.
     ⚠ La même déclaration de famille couvre les lignes d'OpenRouter qui nomment un de ces dépôts
     (Gemma 4) : c'est le même modèle. ⏳ ILaaS `mistral-medium-latest` et `qwen-3.8-27b` restent sans
     langue (version servie inconnue ; Qwen3.8 sans déclaration) ; `huggingface:depth-anything/…`
     compté « sans langue » parce que rangé en tâche `vision` — une erreur de taxonomie, pas un
     manque de langue. Gardes : `tests_cloud_models` (famille déclarée une fois, carte lue d'abord,
     source datée), `FaitsDeLaCarteTest` (base nommée, clé au pluriel), `PivotLanguageTest` (code de
     base), `LanguagesRegistryTest`.
     ✅ **Appliqué le 2026-12-23** (`sync_models` puis `backfill_platform_refs --licenses --ecrire`,
     photo AVANT/APRÈS des 602 modèles disponibles) : **357 → 324** sans langue ; hors OpenRouter,
     **31 → 15**, exactement ceux dont l'éditeur ne publie rien (plus Depth-Anything, mal rangé, et
     FastWan, dont la carte ne nomme pas sa base). 78 décisions de traduction changent : ~60 par la
     comparaison des codes de base (un modèle qui déclare `zh` ne fait plus traduire `zh-cn`, et
     l'inverse pour les voix), les autres là où une liste remplace l'ancien « toutes » implicite. Les
     mécanismes communs ont aussi touché 5 lignes d'OpenRouter qui nomment un dépôt (famille Llama 3.1,
     carte de base pour dolphin-mistral, UI-TARS, Command R, GLM-5.4). La même passe a montré un
     défaut, corrigé avant commit : la marche vers la base donnait à deux DÉTECTEURS les langues de la
     documentation d'Ultralytics et de RT-DETR — rien ne s'hérite plus pour une tâche où la langue ne
     compte pas (`handles_language`), et ces deux lignes ont été remises à leur état d'avant.
     ⚠ Restent périmés au corpus, sans être à cette passe : `ollama:qwen3-embedding:4b` (le régénérer
     perdrait une mesure de VRAM, `vram_measured.recent`) et une centaine d'autres manifestes.
     🔄 *(relevé du 2026-12-26 : lancé le 24/12 ; des vagues distantes restent à finir.)* **Le banc
     FLORES+ au-delà de fr↔en** (accord de Fabien le 2026-12-23 : l'anglais en pivot,
     L→en et en→L pour les 13 langues à mesurer — ar, cs, de, es, it, ja, ko, nl, pl, pt, ru, tr,
     zh, soit 26 paires) : les 13 fichiers sont présents dans la révision acquise
     (`sources/flores_plus/678db6d4/devtest/`, mesuré ce jour — `arb_Arab`, `cmn_Hans`…) ; c'est
     une référence de plus (`pairs`, `files`), pas du code. Son passage coûte du GPU ou des appels
     distants : lancé sur décision.
     🔄 **Lancé le 2026-12-24** (Fabien : *« lance FLORES+ sur translategemma:12b et
     ilaas:gemma-4-31b »*, petit échantillon d'abord, la bascule vers « le même modèle ailleurs »
     acceptée, vagues ILaaS complétées par Albert et OpenRouter gratuit, découpage par langue) :
     ✅ `translategemma:12b` fini — chrF **58,56** sur 26 312 phrases, 1 échec (en-pl).
     ✅ `ilaas:gemma-4-31b` fini le soir même (Fabien : « tu peux lancer ILaaS, c'est du distant pas
     sur GPU local ») — chrF **61,06** sur les mêmes 26 312 phrases, 0 échec. Les paires en échec du
     matin ne venaient pas d'ILaaS : une colonne de la base (`notify_digest`) manquait pendant une
     relance ; rejouées seules (le script saute une paire déjà mesurée sans échec). Le plus faible :
     en→ko 40,2, en→zh 41,3, en→ja 45,2 ; le plus fort : pt→en 73,8, en→pt 71,2. Mesure « sans
     ranger » : aucune note écrite au catalogue. ✅ **Ranger : accord de Fabien le soir même** (« Oui
     on écrit les notes au catalogue »). Mais ces mesures par paire n'avaient pas gardé leurs phrases
     (journaux seuls) : elles se REFONT rangées, paire par paire (`bench --record --pairs`, la note
     se complète, le rapport « Évaluation des modèles de traduction » aussi). La référence pivot
     accueille le français (28 paires, copie de l'ancienne gardée au scratchpad de la session) : la
     note fr↔en déjà rangée de chaque modèle y est REPRISE, rien ne se perd
     (`bench._translation_line_kept`). Revérification à neuf du soir : l'empreinte de la population
     suit l'ORDRE DÉCLARÉ des phrases (la première écriture les triait, ce qui rompait la comparaison
     avec les notes d'avant — mesuré : gemma-4-31b, fr↔en, retrouve l'empreinte `2a3b061a` de
     translategemma) ; une note rangée est faite de paires ENTIÈRES (`--record --limit` refusé) ; le
     total d'échecs d'une note d'avant le détail par paire est gardé. ✅ **Comparaison sur les
     phrases communes — décision de Fabien le soir même** (« Oui, comparaison sur les phrases
     communes, avec photos avant/après ») : au TIRAGE, deux lignes de banc d'une même échelle dont
     les références viennent du même jeu déclaré (`body.benchmarks` du manifeste `dataset`,
     `internal_quality.item_space`) se comparent sur les items que tous ont mesurés
     (`internal_scores(common=True)`, `common_items`) — au moins `MIN_PAIRED_ITEMS` ; sinon le
     modèle qui en a mesuré le moins sort de la comparaison et garde son échelle entière. Les paires
     indiscernables se jugent sur les items communs de chaque paire. Seules les échelles à plusieurs
     populations sont touchées (mesuré ce jour : la traduction seule ; la transcription, une ligne
     par enregistrement, n'est pas concernée) ; les pages gardent chaque note sur toute sa
     population. ✅ **Et la note de traduction est d'UNE famille, sa tâche** (règle B1 du banc du
     code, appliquée le même soir ; confirmée par Fabien le 2026-12-25 : « les notes sont par
     tâche, pas globales à un modèle. Sinon, on ne peut plus rien comparer ») : sans elle, deux
     modèles de conversation mesurés sur les mêmes phrases auraient été classés à l'ASSISTANT par
     leur traduction. Le banc l'écrit (`bench.TRANSLATION_FAMILY`).
     ✅ **Revérification à neuf du 2026-12-25** (relecteur au contexte neuf sur `c74cb01d2`, chaque
     écart confronté au code) — cinq corrections :
     (1) **le select d'une app ne demandait pas la famille** : seul `drawn_llm(task=…)` la passait,
     le select « Moteur de traduction » (`translator_param` → `resolve_model_choice` →
     `select_model(task=…)`) non. La famille d'une tâche se DÉCLARE désormais une fois
     (`measures.TASK_FAMILIES`), et `select_model` la tire lui-même de la tâche demandée : un seul
     chemin pour le select et le tirage (`llm_utils.task_family` retiré) ;
     (2) **le retrait de la comparaison commune** sortait le modèle qui avait mesuré le MOINS
     d'items, fût-il le traducteur spécialisé : sort désormais celui dont le départ laisse le PLUS
     d'items communs, et les modèles de la tâche principale ne sortent qu'en dernier
     (`common_items(anchors=…)`) ;
     (3) **l'espace des items était déduit du jeu** (`body.benchmarks`) sans le JUGE : deux notes du
     même jeu sous deux versions de sacrebleu se seraient comparées. La note DÉCLARE son espace,
     jeu et juge (`internal_quality.ITEM_SPACE_KEY`, `bench.translation_item_space` :
     `<jeu>|<format>:sacrebleu:<signature chrF>`) ; une ligne qui n'en déclare pas garde l'ancienne
     règle (toute sa population) — l'OCR et la profondeur ne sont pas touchés ;
     (4) **le rang et l'égalité se lisaient sur deux ensembles d'items** (commun au lot / commun à
     la paire) : l'égalité se juge maintenant sur les items du rang ;
     (5) la clé de famille posée à la main sur les notes d'avant entre dans une migration
     (`model_manager 0039`, locale comme les autres : migrations ignorées du dépôt), pour qu'une
     restauration ne la perde pas ; l'espace d'items des quatre notes existantes a été posé par la
     même lecture que le banc (copie au scratchpad de la session).
     ⚠ **Ce que la famille ne touche PAS** : la note globale d'un modèle (`AIModel`, « concurrence »
     de la fiche, `_quality_scalars`) et les pages (`dominance`, `item_measures` sans famille) ne
     lisent pas une ligne d'une seule famille (`sole_family`) — la traduction n'y range rien, c'est
     voulu. Et le tirage de traduction a coûté 51 s à la mesure : le bootstrap apparié de dizaines
     de milliers de phrases, refait pour chaque paire de modèles à chaque tirage. Un écart de plus
     de huit erreurs types (approximation linéaire du taux) se dit désormais sans tirer, à partir de
     30 items (`resampling.SCREEN_SIGMAS`, `SCREEN_MIN_ITEMS`), et le verdict d'égalité se garde au
     cache sous l'empreinte des items comparés ET des réglages du juge
     (`internal_quality._remembered_verdict`, `resampling.judge_signature`) : 0,4 s une fois gardé.
     ✅ **Seconde relecture à neuf, le même matin** (sur `2379713d9`) — quatre écarts confirmés et
     corrigés : (a) le filtre se trompait sur PEU d'items de longueurs très inégales (deux items,
     1 et 1 000 caractères : « distincts » à 45 erreurs types, égaux pour le bootstrap) — d'où le
     seuil de 30 items, et une garde tirée au hasard, longueurs inégales comprises ; (b) deux modèles
     de MÊME population, dans un lot comparé sur ses items communs, se jugeaient encore sur toute
     leur population — ils se jugent sur les items du rang ; (c) les `anchors` n'étaient passées
     qu'à l'admission (`_measured_alongside`) : le classement (`_internal_values`) les tire aussi,
     de la tâche qui porte la famille demandée (`model_selector._family_anchors`) ; (d) une note
     complétée de phrases jugées par un AUTRE juge (autre version de sacrebleu) déclarait le juge du
     jour pour toutes : elle ne déclare plus d'espace (règle des populations identiques, rien perdu).
     ⚠ **L'espace d'items n'est PAS migré** (la famille l'est, `0039`) : il se lit du juge INSTALLÉ,
     ce qu'une migration ne doit pas faire. Une note restaurée sans lui retombe sur la règle des
     populations identiques — rien de faux, seulement moins comparé — et le prochain passage du
     banc le réécrit.
     ✅ **Tranché par Fabien le 2026-12-25** (« Oui, phrases communes à tout le lot ») : la
     comparaison se fait sur l'intersection prise sur TOUT le lot. Elle réduit la comparaison aux
     paires que tous ont mesurées (tant qu'un modèle n'a mesuré qu'une partie des paires, les
     autres se comparent sur cette partie seule) ; la comparaison par paire de modèles, qui
     garderait plus d'items, est ÉCARTÉE parce qu'elle rendrait le classement non transitif.
     Remarques laissées : le nombre d'items communs retenus n'apparaît pas au rapport du tirage ;
     le coût de `common_items` n'est pas mesuré.
     Gardes : `InternalStageInSelectionTest` (`…compare_on_their_common_items`,
     `…judged_differently_do_not_compare`, `…leaves_the_common_items_is_the_one_that_empties_them`,
     `…tie_is_judged_on_the_items_the_rank_was_computed_on`,
     `…specialist_stays_in_the_common_items_when_the_lot_is_ranked`), `RememberedVerdictTest`,
     `ScreenBeforeTheBootstrapTest`,
     `SecondaryTaskSelectAndDrawTest.test_a_translation_draw_keeps_the_translator_and_a_chat_model_measured_beside_it`
     (par `select_model`, sans famille passée),
     `TranslationBenchTest.test_a_recorded_note_is_completed_pair_by_pair` (famille et espace écrits),
     `tests_llm_adoption` (le service ne passe plus de famille).
     ✅ **Par couple de langues — décision de Fabien le 2026-12-25** (« La comparaison devrait se
     faire par couple de langues, comme tu me donnais les résultats ») : chaque phrase gardait déjà
     sa paire (`per_item` `<paire>/<id>`), mais le tirage ne lisait que la note entière, et
     l'intersection sur tout le lot la réduisait à fr-en seul — mesuré : `albert:gpt-oss-120b`, rangé
     sur fr-en seulement, ramenait les sept traducteurs à 1 012 phrases communes. Le tirage d'une
     traduction classe désormais sur les phrases de SA paire : la part `translation/<paire>` se
     DÉRIVE du nom des items (`internal_quality.group_family`, `_family_items`) — rien de neuf n'est
     écrit dans une note, aucune migration ; elle passe devant la famille entière quand deux modèles
     au moins la portent (`model_selector._internal_values`, `select_model(item_group=)`), sinon la
     famille entière décide, comme avant (repli retenu faute de réponse : passer d'abord par les
     paires de même langue cible reste une question ouverte). La paire se nomme une fois
     (`measures.translation_group`, que le banc emprunte aussi) et suit chaque chemin :
     `drawn_llm(item_group=)` ← `drawn_translator(pair=)` ← `TranslatorService.translate` (le tirage
     se fait À LA TRADUCTION, une fois par paire, la bascule garde la paire ; une langue inconnue,
     « auto », tire sans paire comme avant) ; le process « Traduction » (`translate_step` →
     `translator_for(pair=)`, langue détectée) ; la consigne d'une app (`prompt_pipeline` → la
     fonction d'`instruction_process`). Le résumé du tirage nomme la paire (« mesure WAMA, en-zh »).
     Photo avant/après (levier neutralisé sur l'arbre ; `draw_snapshot` porte désormais un tirage par
     paire que deux traducteurs mesurent, `internal_quality.measured_groups` : 28) : 435 tirages des
     deux côtés, aucun vide, aucune erreur ; le tirage sans paire ne bouge pas ; 72 tirages par paire
     changent — au repos, Qwen 3.8 passe devant pour en-zh et es-en, Mistral Medium pour en-cs, Gemma
     4 31B garde les 25 autres paires ; sous charge, Qwen 3.8 prend aussi zh-en, it-en et nl-en.
     ⚠ Limites : (a) sous « auto », le modèle qu'un LANCEMENT de card a déjà retenu pour son select
     (`ctx.setting_model`, celui de l'ordonnanceur de lot) prime, et il est tiré sans la paire ; la
     paire ne sert qu'au tirage fait à la traduction. ✅ **(a) levée le 2026-12-25** (Fabien : « tout
     ça est appliqué par cards ? ») par la déclaration qui existait pour ce cas : le select commun du
     traducteur (`translation_process.translator_param`, Describer et Imager) est `options_auto
     = "silent"` — un tirage qui dépend de ce que porte chaque élément, ici la langue que l'étape lit
     dans le texte. `launch_key` le laisse donc à « auto » (`auto_model.py:315-318`), l'étape le tire
     pour SA paire. Photo sur les 15 dernières cards de chaque app, « auto » : avant, le lancement
     retenait Gemma 4 31B (20) ou translategemma (9) quelle que soit la langue ; après, « auto »
     (29/29), tiré à l'étape. La prévision sous le select se tait (elle ne sait pas la langue d'un
     texte encore à rédiger) ; l'aide le dit. Manifestes d'app (Describer, Imager) : ces seules lignes.
     Jumelles : `describer_01` régénérée (`app_sandbox substitute … params`, seules ces lignes
     changent) ; ⏳ `imager_01` NON régénérée — sa régénération emporterait le réglage « Style » en
     cours dans l'Imager réel, que le modèle de la jumelle ne porte pas : à faire après son commit.
     Garde : `DefaultTranslatorTest.test_the_translator_of_a_card_waits_for_the_step_that_knows_its_pair`
     (contre-épreuve rouge : la déclaration remise à `True`), avec la générique
     `OneDrawPerLaunchTest.test_every_declared_select_is_drawn_at_launch_unless_only_the_call_can_say`.
     ⚠ **Deux lectures, relevées par la relecture à neuf du même jour — à trancher par Fabien.**
     (i) `silent` (retenue) : la paire n'est connue qu'à l'étape (le Describer traduit un texte qu'il
     vient de rédiger ; l'Imager détecte la langue de la consigne), donc le tirage dépend de ce que
     porte l'élément ; effets mesurés : la prévision se tait, l'ordonnanceur de lot laisse l'étape
     à sa place (`batch_plan.py:36-39`, au lieu de la grouper sous un tirage faux), et
     `unused_models` range les traducteurs parmi les modèles « dont le tirage dépend de
     l'élément » (protégés d'une proposition de retrait, libellé complété). (ii) une clé de
     CLASSEMENT déclarée, de même nature que `language`/`usage` (`auto_model.RANKING_RESOLUTION_KEYS`)
     : elle reproduit le tirage au lancement, mais seulement quand la card PORTE ses deux langues.
     ⏳ **Le trou de route qui en découle** : aucune clé d'`options_resolution` ne dit « classer par
     la paire lue sur ces deux champs ». L'app Translator née d'un manifeste au bac à sable
     (`translator_01`, champs `source_language` / `target_language`) tire donc son modèle SANS la
     paire : sa glu appelle `resolve_model_choice` sans `item_group`, et aucune glu générée ne peut
     faire autrement. Proposition : une clé `language_pair: [champ source, champ cible]` (lue comme
     `language`, `auto_model.py:674-676`, rendant `item_group = translation_group(…)` ; « auto » ou
     vide : aucune paire), plus la prévision du navigateur, qui lit aujourd'hui UN champ par clé
     (`wama-params.js:2324`, `FIELD_REFINEMENTS`).
     **Où se lit la mesure** : FLORES+ est un BANC (`measures.py:14-15`), comme l'OCR, la détection,
     l'agrandissement et le code — pas un lot de cards du compte `wama_evaluation`, que seule la
     transcription déclare (`transcriber/apps.py:148`, `register_evaluation`). Ses notes sont
     rattachées au MODÈLE (`ResultEvaluation`, `object_id` = sa ligne au catalogue), lues par le
     tirage, la fiche du modèle et le rapport `/reports/translation/` (`reports.py:54-61`), régénéré
     après chaque paire. Les distants sont mesurés avec le compte qui porte leurs clés
     (`ACCOUNT_BOUND`). (b) une phrase en échec chez le fournisseur
     (503, délai) reste dans la note avec 100 % d'erreur (texte vide, chrF 0 — la boucle de jugement
     de `bench._bench_translation`, constat d'avant la reprise) :
     une panne compte comme une traduction ratée — à trancher (refaire les phrases en échec avant de
     ranger, ou les sortir de la note).
     ✅ **(b) tranché le 2026-12-25 par Fabien : « refais les phrases en échec avant de ranger la
     note »**. `bench._bench_translation` refait, une fois TOUTES les phrases du passage traduites
     (une ou plusieurs paires, selon `--pairs`) et AVANT le calcul de la note, les phrases tombées
     sur une PANNE du fournisseur — reconnue par la règle commune
     (`network_retry.transient_text_reason` : HTTP 408/425/429/5xx, « indisponible », « limite de
     débit ») — par tours espacés (`network_retry.RATE_LIMIT_WAITS_S`, 60 → 240 s : une panne
     dure des minutes, 168 phrases de suite pour gemma-4-31b en-zh). Ce que le MODÈLE a rendu reste
     un résultat, jamais refait : un refus, la réponse vide de gpt-oss-120b, la boucle qu'Ollama
     coupe (« token repeat limit », translategemma en-pl — ⚠ elle arrive en HTTP 500, donc reconnue
     comme une panne et refaite, sans effet attendu à température fixe). Une panne qui dure tous les
     tours reste un échec, compté et dit (« phrases reprises … rendues … » à la sortie de `bench`).
     Les notes déjà rangées avec des pannes se refont paire par paire (le script des vagues refait
     toute paire dont le journal ne dit pas « phrases en echec 0 ») : la note ne garde pas le texte
     des traductions, donc le chrF du corpus d'une paire ne se recalcule pas en ne refaisant que ses
     phrases en échec. Garde : `TranslationBenchTest.test_a_sentence_lost_to_a_provider_outage…`
     (cinq contre-épreuves rouges : aucun tour, tout refaire, sans pause, ancienne réponse gardée,
     un seul tour).
     **Relecture à neuf du 2026-12-25 (trois commits du jour), ce qui en a été corrigé** : (1) le
     temps compté (`inference_s`, `record_run`, `ms_per_sentence` — l'axe rapide/qualité du tirage)
     additionnait chaque tentative, pannes comprises : il ne compte plus que la réponse RETENUE de
     chaque phrase (même garde, horloge simulée) ; (2) le nom d'une paire du banc avait deux
     graphies — normalisée pour les phrases, brute pour l'échantillon, les paires déclarées et le
     filtre `--pairs` (vides en silence pour une clé `zh-cn`) : un seul, `bench.pair_group` ;
     (3) « quelles paires sont mesurées, par qui » se lisait trois fois — le tirage
     (`measured_groups`), qui recopiait la requête de `measured_families`, et le registre des
     langues (`languages.measured_pairs`, par les clés `scores`) : une lecture,
     `internal_quality.group_carriers` (photo avant/après identique : 28 paires, 9 familles, 108
     fiches de langue). Les clés `scores` d'une note restent lues là où elles portent le chrF d'une
     paire — `translation_pairs_in_common`, le rapport, `_merged_translation_line` —, toutes sous le
     nom normalisé ; (4) le test du traducteur des cards ne nomme plus d'app. **Ouverts, à
     trancher par Fabien** : ✅ *(relevé du 2026-12-26 : (A), (B) et (C) tranchés le 25/12 (`4989579f0`)
     ; reste le banc de code, hors de la reprise commune.)* (A) une panne qui DURE tous les tours entre
     encore dans la note
     (`[100, 100]`), avec la durée de son dernier échec dans la vitesse apprise (un délai entier) —
     l'autre branche du (b), « les sortir de la note », n'est pas prise ; si elle l'est, leur durée
     et leurs caractères en sortent avec elles (`ms_per_sentence` les compte au dénominateur) ; ⏳ (B) la
     reprise par tours est propre au banc de traduction : les bancs OCR et code passent aussi des
     distants (`ACCOUNT_BOUND`) sans reprise — candidate à une brique de `network_retry` (la reprise
     d'un CORPUS, à côté de `with_retries`, appel par appel) ; ⏳ (C) la boucle coupée par Ollama est
     refaite à chaque tour (jusqu'à 10 min d'attente pour translategemma), la règle commune lisant
     son « HTTP 500 » comme une panne.
     ✅ **Tranchés par Fabien le 2026-12-25 au soir** (cinq réponses, une par question de la clôture) :
     **(1) `silent` gardé** pour le traducteur des cards : les langues d'entrée et de sortie se
     choisissent à la main, la détection n'est qu'un confort. Rien à coder.
     **(2) = (A) : l'échec se GARDE, se rejoue, et se COMPTE** — « conserver la connaissance des échecs
     pour ajouter une mesure de nombre d'échecs des modèles ». La note garde, par paire, les phrases
     tombées au moins une fois, leurs tentatives en échec et celles qu'une relance a rattrapées
     (`internal_quality.FAILED_ATTEMPTS_KEY`, fusionnée comme `scores` dans `_merged_translation_line`) ;
     le fait `echec` d'une card nomme désormais les modèles en cause et la classe de l'échec
     (`task_skeleton._failure` : ceux de l'étape, sinon celui de la card ; jusque-là il n'en nommait
     aucun et ne comptait pour personne). Une ligne « Échecs » de la fiche de qualité
     (`quality_facts.QUALITY_FACTS`, donc la gestion des modèles, la constellation et l'assistant)
     dit les deux : échecs sur exécutions de cards (`run_outcome.failure_counts`, part des passagers)
     et éléments d'évaluation tombés / rattrapés / restés (`internal_quality.evaluation_failures`).
     Les échecs écrits avant ce jour ne nomment aucun modèle : ils ne comptent pas.
     **(3) = (B) : la reprise est UNE brique commune** — « un mécanisme universel, commun servi partout
     et réutilisable dans les lots de tâches d'un utilisateur aussi […] 3 relances maximum par défaut ».
     `network_retry.retry_rounds` reprend, en fin de passe, les échecs PASSAGERS d'un corpus par tours
     espacés, au plus `failed_retries()` tours — le réglage d'instance « Échecs passagers : relances
     automatiques en fin de passe » de la page « Seuils et limites » (`accounts.limits.FAILED_RETRIES`,
     défaut `WAMA_FAILED_RETRIES = 3`, 0 = aucune) — et rend ce qui a été repris, rattrapé, tenté et
     ce qui reste. Adoptée par le banc de traduction (la boucle d'avant, quatre tours fixes, retirée) ;
     servie aux lots de cards par l'ordonnanceur (`batch_plan.retake_failures`, appelé par
     `card_issue`) : quand plus aucune card du lot n'est en cours, chaque card en échec passager
     repart par le ▶ commun (`item_views.start_one_item`), au plus le même nombre de fois ; ce qui
     reste en échec est dit au propriétaire du lot (sa console), avec la raison. Le banc OCR l'adopte
     depuis la relecture du lendemain (ci-dessous) ; ⏳ le banc de code garde sa propre règle.
     **(4) = (C) corrigé** : la boucle qu'Ollama coupe est une RÉPONSE du modèle, plus une panne
     (`network_retry.MODEL_ANSWER_SIGNATURES`, « token repeat limit », lue par `transient_reason` sur
     l'exception et par `transient_text_reason` sur le texte) — jamais refaite. Effet de bord voulu :
     la supervision la classe « indéterminée », non plus « passagère » (`failure_class`).
     **(5) repli par la langue cible, DIT et CONSIGNÉ** : une paire que moins de deux modèles portent
     se classe d'abord sur les phrases de la même langue cible (`measures.group_fallbacks` : `*-pl`
     pour `en-pl`, un groupe MOTIF que `internal_quality._family_items` lit), puis sur la note entière.
     Le repli se dit dans le résumé du tirage (« mesure WAMA, vers pl, même langue cible »,
     `measures.group_label`), dans la console de la card (`auto_model.group_fallback_said`, quand le
     tirage se fait au lancement d'une card), et s'écrit au journal (`model_selector`, « repli sur… »).
     Gardes : `RetryRoundsTest`, `WhatIsRetriedTest.test_a_loop_ollama_cut…`,
     `TranslationBenchTest` (`…provider_outage…`, `…note_keeps_the_failures…`),
     `InternalStageInSelectionTest.test_a_pair_too_few_models_carry_falls_back…`,
     `EachScaleLeadsToItsReportTest.test_the_sheet_says_how_often_the_model_failed`,
     `TaskSkeletonOutcomeContractTest.test_a_failure_names_the_models_at_fault_and_its_class`,
     `ALotTakesUpItsFailuresAtTheEndOfItsPassTest` ; treize contre-épreuves rouges. Photo des tirages
     avant/après le repli (levier neutralisé, famille `service`, 435 tirages des deux côtés, aucun vide
     ni erreur) : aucune différence due au repli — les 28 paires mesurées sont toutes portées par deux
     modèles au moins ; les 6 écarts relevés touchent fr-en et le tirage sans paire, que le levier ne
     lit pas, et viennent des notes que les vagues ILaaS et Albert écrivaient entre les deux photos.
     **(6) Page des langues** demandée le même jour (inventaire de toutes les langues de WAMA, tri,
     filtre, recherche ; langue ↔ modèles, process, apps, paires mesurées, future traduction de WAMA)
     : `/common/languages/` (`views.languages_view`, menu « WAMA » → Langues), la page du registre
     `languages` existant — une fiche par langue, lue à chaque affichage de `catalog.languages.entries()`
     : son nom en français et dans la langue elle-même (table CLDR de Babel, `language_names` — Babel
     était déjà dans les deux venvs comme dépendance de csvw et gruut, DÉCLARÉ ce jour : requirements
     et manifeste `library`, car la table de Django ne nommait pas 35 des 108 langues), les modèles
     qui la déclarent par tâche (`model_keys`), les réglages de langue des apps et de leurs process,
     le choix offert au compte (`tts.constants.LANGUAGE_CHOICES`), les paires notées et le nombre de
     modèles de chacune ; facettes (servie par, évaluation, tâche), tri (nom, modèles, paires, code),
     recherche, détail au clic (inspecteur de registre). L'assistant lit la même liste
     (`tool_api.list_languages`, `code=` pour une langue entière). ⏳ La langue de l'INTERFACE n'y
     est pas : rien ne la déclare encore (`ROADMAP §10.A`) — la page le dit. Gardes :
     `LanguagesRegistryTest` (`…names_itself_and_the_models_that_carry_it`,
     `…page_and_the_assistant_read_the_same_list`, trois contre-épreuves rouges), la page dans
     `tests_inspecteur_registre.PAGES`, l'outil dans les lectures de `tests_tool_api_lectures` et du
     scénario nocturne des lectures ; geste navigateur `common.languages.ui` (au moins une fiche
     rendue, zéro erreur JS) — 🔄 écrit, pas joué : la page ne sert qu'après la relance de WAMA.
     **Relecture à neuf de `4989579f0` (2026-12-25 au soir → 26), écarts ramenés** :
     *(a) un échec se lit par LANCEMENT* — le fait `echec` porte son `lancement` (`task_id`) ; la reprise
     d'un lot ne lit que l'échec du lancement EN COURS (`batch_plan._failure_class_of`) : une card que
     l'utilisateur a ARRÊTÉE, ou refusée après un crash, garde son ancien échec et ne repart jamais (dit
     « arrêtée ou interrompue, non relancée ») ; la fin de passe se dit UNE fois par lancement
     (`_said_key`) et une décision par fin de passe (clé du lot + lancements) ; la relance garde le MODE
     du geste qui avait lancé la card (séquentiel, optimisé) ; ce qu'une relance a RATTRAPÉ se dit aussi
     (« rattrapée après N relances »). *(b) une seule règle d'attribution* — l'échec nomme les modèles
     comme la réussite (`task_skeleton._run_models` : ceux de l'étape, sinon celui de la card ; la
     réussite qui ne déclarait rien nomme désormais le modèle de la card) ; un fait à plusieurs modèles
     ne compte pour personne dans le taux (`failure_counts`, la règle de `by_model`). *(c) les échecs
     d'évaluation se CUMULENT* (`internal_quality.fold_failed_attempts`) : une paire remesurée ajoute à
     ce qu'elle gardait au lieu de le remplacer, chaque groupe compte ses items mesurés (`measured`),
     dénominateur du taux — une note d'avant le cumul garde pour dénominateur ses phrases d'alors.
     *(d) le banc OCR adopte la reprise* (`_bench_ocr` : une page tombée sur une panne passagère se relit
     avant la note ; une page illisible est un résultat). *(e) le repli de paire se dit sur tous les
     chemins* — console de la card quand la glu tire hors du select (`translation_process.translator_for`),
     `notice` du `TranslatorService` (outil `translate` de l'assistant, pipeline de prompts), journal
     (`translator.pair_fallback_said`). *(f) la page des langues ne nomme que les modèles que le compte
     VOIT* (`catalogue_visible_to` ; le registre lit ceux d'un visiteur) — elle nommait les modèles
     privés d'autrui ; la recherche lit tous les porteurs, plus seulement les douze affichés ; le banc
     nommé est celui des notes rangées, plus « FLORES+ » écrit au gabarit ; les deux noms prennent une
     majuscule comme les choix du compte ; `*` se lit par `model_capabilities.ANY_LANGUAGE` (le doublon
     `ALL_LANGUAGES` retiré). Gardes étendues : `…failure_names_the_models_at_fault…`,
     `ALotTakesUpItsFailuresAtTheEndOfItsPassTest` (arrêtée, une seule annonce, rattrapée),
     `…note_keeps_the_failures…` (cumul, dénominateur d'une note ancienne), `…page_lost_to_an_outage…`
     (OCR), `…sheet_says_how_often…` (fait à deux modèles), `…private_model_of_another_account…`,
     `…translation_process_names_on_its_line…` (repli dit).
     ⏳ **Restes, nommés** : le banc de CODE garde sa propre règle de rejeu (`REPLAYED`, la nuit
     suivante) — à porter sur `retry_rounds` ou à déclarer ; la notification d'échec d'une card de lot
     propose encore « retenter » alors que la reprise le fera (à aligner) ; un quota épuisé « pour la
     journée » est repris pour rien par `retry_rounds` (`on_round` n'est branché nulle part) ; une
     traduction à source « auto » n'a pas de paire, donc pas de repli ; quatre tables de noms de
     langues coexistent (`tts.constants.LANGUAGE_CHOICES` et `LANGUAGE_NAMES_EN`,
     `media_library.natures._LANGUAGE_LABELS`, Babel ici) — à réunir, décision à prendre.
     **Seconde relecture à neuf (de `bcd77696f`, 2026-12-26), écarts confirmés à la ligne et ramenés** :
     *(g)* la reprise d'un lot lisait le fait sous la SURFACE (`enhancer.audio`) quand `run_outcome.record`
     le range sous son APP (`surface_app`) : une card de domaine n'était jamais relancée et se disait
     « arrêtée » — lu désormais sous `surface_app`, et la garde écrit le fait par `record` sur TOUTES les
     surfaces de lot. *(h)* le mode du geste était lu dans la mémoire du lancement, que le squelette
     referme AVANT la fin de passe (`_close_launch` puis `card_issue`) : toute relance partait
     séquentielle — lu désormais dans la NOTE du geste (`_note_key`, trois jours). *(i)* l'attribution
     n'était pas symétrique : un échec nommait aussi les étapes déjà rendues, une réussite sans
     déclaration nommait le modèle de la card même quand la passe l'avait évité (texte natif d'un PDF) —
     UNE règle, celle de la LIGNE d'une étape (`task_skeleton._executed_models`) : une réussite nomme
     l'union de ses étapes jouées, un échec son étape seule, et `failure_counts` compte chaque modèle
     nommé (le filtre « un seul modèle » de `by_model` est écarté : il ordonne par signal, ce taux
     impute). *(j)* une relance refusée par le ▶ se disait « échec non passager » : elle se dit avec sa
     raison ; le compteur est posé avant l'envoi ; un « Tout arrêter » ne se dit plus en erreur ; la
     branche « card sans champ de tâche » est retirée (toute card lancée par le ▶ commun en porte un).
     *(k)* l'avis de repli d'une paire ne se rend que si le modèle tiré a répondu (il le nomme). Le
     registre `languages` dit qu'il lit les modèles de tous (système, publics).
     ⏳ **Remarques consignées, non tranchées** : le repli de paire n'est « consigné » qu'au journal
     applicatif (`logger.info`) — un fait durable lisible par l'utilisateur (le `produit` de la card, sa
     ligne) serait à décider ; `measured_pairs` compte aussi les modèles privés d'autrui (des nombres,
     jamais des noms) ; la note OCR est unique par (app, jeu, métrique) quand `mode`/`language` n'entrent
     que dans l'empreinte, donc le cumul d'échecs mêle ces configurations ; la clé stockée `lancement`
     est française comme ses voisines `erreur`/`classe` (données, hors du contrôle de langue) ;
     `FAILED_ATTEMPTS_KEY` (« …_by_pair ») range aussi des catégories de pages OCR ; un lot à plusieurs
     propriétaires relance chaque card sous son propriétaire.
     **Troisième relecture à neuf (de `7c9c8e9d2`, 2026-12-26), écarts confirmés à la ligne et ramenés** :
     *(l)* l'avis de repli était rendu par le modèle qui SERT la paire, que le relais remplace : dès le
     2ᵉ texte il nommait le modèle d'abord tiré, et le tirage de relais n'avait pas d'avis — l'avis est
     attaché au modèle qu'il nomme (`TranslatorService._note_draw`), le tirage de relais a le sien.
     *(m)* un échec en aval effaçait l'exécution réussie des modèles d'amont (taux gonflé) : l'échec les
     garde en `servis`, `failure_counts` leur compte l'exécution sans l'échec. *(n)* une app qui ne donne
     pas le modèle de sa card au squelette (le Reader, `ensure_model`) avait des échecs sans modèle —
     repli sur ce que l'étape a chargé, comme sa réussite. *(o)* la VERSION nommait ses modèles par une
     autre règle que le signal `produit` : une seule, `named`. *(p)* `set_mode` ne changeait pas la note
     que lit la reprise : il la réécrit pour toutes les cards du lot. *(q)* « Tout arrêter » relançait
     dans la foulée les échecs passagers du lot : la passe close par un arrêt (`card_left(stopped=True)`,
     issue `STOPPED`) ne relance rien et le dit. *(r)* une card ARRÊTÉE (sans tâche) et une card
     INTERROMPUE (tâche finie sans échec écrit : place refusée pour de bon, worker tué) se disent
     différemment. Gardes intégrées par le vrai squelette (succès, version, échec et `servis`).
     ⏳ **Remarques non tranchées** : la reprise d'un lancement (`_launch_done`) ne relit que le premier
     modèle d'une ligne ; un échec levé entre deux étapes (avant `step_uses_card_model`) est imputé à
     l'étape précédente ; un échec étranger au modèle (entrée perdue, pipeline refusé) compte dans son
     taux ; les échecs absorbés par un relais (`play_drawn_model`, traducteur) n'atteignent jamais
     `RunOutcome` — un modèle toujours relayé paraît sans faute (à rattacher à la décision 2) ; les
     `produit` d'avant le 2026-12-25 nomment des modèles, les `echec` de la même période non, et rien ne
     borne la période lue ; une relance qui échoue avant que la vue n'écrive sa tâche se lit
     « interrompue ».
     ⚠ **Vécu dans la nuit du 25 au 26/12 (vague Albert, Ministral)** : de 23 h 17 à 00 h 23, chaque
     phrase de dix paires (ar, cs, de, es, it ↔ en) a échoué en quelques millisecondes ; la reprise a
     joué ses tours, la panne a duré, et la règle (b) ci-dessus (« une panne qui dure tous les tours
     reste un échec ») a RANGÉ dix notes à chrF 0 — 1 012 échecs sur 1 012. Un appel isolé répondait
     de nouveau à 00 h 30 : c'était le fournisseur, pas le modèle. Relancée sur les paires en échec,
     la vague a refait en-fr à 00 h 26 : 1 012 échecs en 0,01 s par phrase, « Albert API (DINUM)
     (ministral-3-8b-instruct-2512) a atteint sa limite de débit » — le PLAFOND PAR MODÈLE qu'Albert
     annonce (lu par `source_quota` depuis `46a6b254e`), refusé sur place, que la reprise par tours
     (minutes) ne peut pas lever. ⚠ **Et elle a REMPLACÉ une mesure réelle** : en-fr portait 53 échecs
     sur 1 012, il en porte 1 012 (`_merged_translation_line` remplace toute paire remesurée). Mesuré à
     00 h 45 (lecture seule) : la note de Ministral (`ResultEvaluation` 2758) a 11 paires, fr-en seule
     réelle (chrF 66,84), dix à chrF 0. La suite de la vague est morte au démarrage (WSL ne lisait
     plus `/mnt/d`), sans rien écrire. ⏳ **À trancher par Fabien** : (1) une paire dont AUCUNE phrase
     n'a reçu de réponse pour une raison passagère (panne, plafond) mesure le fournisseur — la ranger
     (règle actuelle), ou ne pas la ranger, garder la mesure d'avant et le dire ? (2) ces échecs
     comptent-ils dans le taux d'échec du modèle (ils s'y cumulent aujourd'hui) ? (3) les dix paires
     à zéro de la note 2758 : les retirer de la note (fr-en gardée) en attendant la remesure ?
     Ministral n'est pas relancé d'ici là.
     ✅ **Tranchés par Fabien le 2026-12-26** : *« Pour 1, si fournisseur en cause, on ne range pas la
     note […] on réessaye comme discuté précédemment. Au-delà des 3 échecs, on signale simplement et on
     soumet à la relance. Pour 2 […] un échec du fournisseur doit être classé à part, plutôt dans une
     note de disponibilité pour les distants »* ; (3) « retire les dix paires à zéro ».
     **(1) Non rangé.** `network_retry.retry_rounds` rend aussi `provider` (les tentatives tombées sur
     une panne passagère) et `unavailable` (les éléments dont l'échec RESTANT est une panne). Une paire
     de traduction dont une phrase est dans `unavailable` ne se range pas : sa mesure d'avant reste, ni
     sa durée ni ses caractères n'entrent dans la vitesse apprise, et `bench` le dit (« NON RANGE <paire> :
     N phrase(s) en panne du fournisseur après K relance(s) — la paire rangée avant reste, à relancer ») ;
     le journal ne dit donc pas « phrases en echec 0 », et le script des vagues la refait. Une page d'OCR
     dans `unavailable` : la note entière ne se remplace pas (elle n'est pas complétée par groupe). Dans
     les deux cas les échecs du jour s'ajoutent aux échecs gardés de la note en place. Un lot de cards dit,
     après ses relances : « toujours en échec après N relances automatiques (panne passagère) : à
     relancer » (`batch_plan.retake_failures`). « La note est alors 0 ? » : non — la paire n'est pas
     rangée, rien n'est écrit pour elle que ses échecs.
     **(2) La part du modèle et celle de sa source.** Chaque groupe des échecs gardés
     (`internal_quality.FAILED_ATTEMPTS_KEY`) sépare `model` (éléments dont l'échec restant est une
     réponse du modèle : refus, réponse vide, boucle), `provider` (tentatives tombées sur une panne) et
     `provider_lasting` (éléments laissés sans résultat) — `fold_failed_attempts` ; un groupe gardé avant
     se lit par `failure_split` (ses éléments rattrapés étaient des pannes : seules elles se reprennent ;
     les autres comptés au modèle, comme avant). La fiche de qualité (`quality_facts`) a deux lignes :
     « Échecs » ne compte plus que ceux du modèle — dans les cards, échecs non passagers sur exécutions
     non empêchées ; dans les évaluations, éléments en échec du modèle sur éléments répondus — et
     « Disponibilité » (nouvelle), les échecs passagers des cards et les appels d'évaluation refusés ou
     sans réponse sur appels faits (`evaluation_failures` : `calls`), « chez sa source » pour un distant,
     « sur cette machine » pour un local, comme la vitesse apprise. ⚠ **« Ce n'est pas ce que j'avais
     déjà dit ? »** : aucune trace écrite d'une « note de disponibilité » avant ce message (docs et
     échanges relus ; le mot n'y apparaît pas). **Agrégat par fournisseur** : les faits restent par
     (source, modèle) — Albert annonce ses plafonds MODÈLE par modèle (`source_quota`, `46a6b254e`), un
     agrégat stocké perdrait cette distinction ; la vue par fournisseur, si elle est voulue, se DÉRIVE
     de ces faits à la lecture (somme par source déclarée, `external_sources.model_origin`). ✅ décidée
     et construite le soir même (`source_availability`, bloc « Évaluations interrompues » plus bas).
     **(3) Fait** : la note 2758 ne porte plus que fr-en (copie de sauvegarde prise avant, au
     scratchpad de la session) — valeur 0,9394 → 0,3329, 11 132 → 1 012 phrases, empreinte recalculée
     sur fr-en par la règle du banc (prouvée d'abord en reproduisant l'empreinte d'avant), 262,9 →
     1 626,3 ms par phrase (temps de fr-en lu au journal de la vague) ; ses dix paires gardent leurs
     échecs, toutes rangées à la source (`provider` 4 048 par paire, 4 260 pour en-fr dont les 53 échecs
     de sa mesure d'avant, de même nature) ; rapport de traduction régénéré. → *Nettoyée le soir même
     (accord de Fabien) : ces échecs étaient des refus de WAMA, bloc « Évaluations interrompues ».*
     Gardes : `RetryRoundsTest`, `TranslationBenchTest` (`…provider_outage…` étendue : paire non rangée,
     mesure d'avant gardée, rien de rangé du tout ; `…note_keeps_the_failures…`),
     `OcrTestsBenchTest.test_a_page_lost_to_an_outage…`, `EachScaleLeadsToItsReportTest
     .test_the_sheet_says_how_often_the_model_failed`, `ALotTakesUpItsFailuresAtTheEndOfItsPassTest` ;
     quatorze contre-épreuves rouges.
     **Relecture à neuf du même jour (2026-12-26), sept écarts, corrigés ou mesurés :**
     ✅ *Un refus de WAMA n'est pas une panne de la source.* Mesuré sur la vague Ministral de 05:13 :
     1 012 refus en dix secondes, sans appel — Albert annonce 1 000 requêtes par jour et par modèle
     (`source_quota`, plafond appris), 1 611 étaient comptées, et `background_room` garde le reste aux
     échanges. Le refus est dit comme une limite de débit : il était compté à la disponibilité d'Albert.
     `network_retry.held_back` le reconnaît ; `retry_rounds` le rend en `held` — ni tentative, ni panne
     de la source, aucune reprise dans la minute (le plafond est celui du jour) ; la paire ou la note ne
     se range pas, ses phrases ou pages ne sont pas mesurées, `bench` le dit.
     ✅ *Une clé refusée, un modèle inconnu chez le fournisseur* (`network_retry.source_refused`, textes
     `llm_utils.PROVIDER_KEY_REFUSED_TEXT` / `PROVIDER_UNKNOWN_MODEL_TEXT`) : à la source, non rangés, non
     repris — ils rangeaient la paire à chrF 0 au compte du modèle.
     ✅ *OCR* : une page non lue n'est plus notée comme un texte vide ni chronométrée dans ce que `bench`
     affiche (la règle de la traduction), et ses échecs se gardent même quand plus aucune page n'est lue.
     ✅ *Un modèle jamais rangé* : rien ne se range ni ne se garde d'une passe sans résultat (aucune note
     à compléter) — « dans les deux cas les échecs s'ajoutent » ci-dessus ne vaut que pour une note en
     place ; le message dit « la mesure rangée avant, s'il y en a une, reste ».
     ✅ *Lots* : « (panne passagère) » seulement si le dernier échec l'est ; sinon « en échec non passager
     après N relances, non relancé ».
     ✅ *« De quel taux d'échec du modèle parles-tu ? »* : les échecs de cards qui tiennent à WAMA — un
     défaut de sa route (classe `route`), une étape arrêtée à sa durée maximale, l'abandon d'une attente
     de service (`run_outcome.NOT_MODEL_CLASSES`, `NOT_MODEL_FAILURES`) — ne comptent plus contre le modèle ;
     la fiche les dit à part (« hors N échecs qui ne tiennent pas au modèle »).
     📏 *Notes d'avant la séparation* (un élément relancé puis resté en échec compté au modèle par
     `failure_split`) : mesuré, aucune note ne porte un tel groupe (deux notes gardent des échecs, deux
     groupes à l'ancien format, tous rattrapés) — la règle reste, sans effet aujourd'hui.
     ⏳ **À trancher par Fabien** — (i) **le plafond du jour d'Albert** : 800 appels par modèle pour un
     banc (1 000 moins la part des échanges), une paire FLORES+ en demande 1 012 — aucune paire d'un
     modèle Albert ne finit dans la journée, et, non rangée, elle se refait entière le lendemain. Trois
     voies : garder d'un jour à l'autre les phrases déjà traduites et ne refaire que les manquantes ; un
     échantillon plus petit pour les sources à plafond ; plusieurs phrases par appel. ✅ **Tranché le
     soir même : la première** (bloc « Évaluations interrompues »). (ii) **un modèle
     LOCAL qui dépasse son délai** — ✅ *tranché le 2026-12-27, « Décisions du 2026-12-27 » ci-dessous* — (`ReadTimeout`) : compté « sur cette machine » et sa paire jamais rangée
     — un local n'a pas de fournisseur ; un délai peut être le modèle (une boucle), un refus de connexion la
     machine (Ollama arrêté). (iii) remarques : un ⏹ sur une card arrête les relances de tout son lot
     (`STOPPED`) ; deux lectures du « passager » coexistent (`failure_class` pour les lots,
     `transient_text_reason` pour les bancs) ; la description de `retake_failures` dans le registre des
     mécanismes ne dit ni `held` ni la disponibilité ; avec 0 relance réglée, un seul 429 laisse la paire
     non rangée (conforme à la lettre de la décision).
     Gardes étendues : `RetryRoundsTest` (refus de WAMA, clé refusée, panne puis refus),
     `TranslationBenchTest` (paire retenue par WAMA, clé refusée), `OcrTestsBenchTest` (page non notée,
     page retenue, modèle jamais rangé), `test_the_sheet_says_how_often_the_model_failed` (défaut de
     route, durée maximale, et le genre d'échec lu ici est celui que le squelette écrit),
     `ALotTakesUpItsFailuresAtTheEndOfItsPassTest` (relance qui échoue autrement).
     **Évaluations interrompues, disponibilité par fournisseur (2026-12-26, soir)** — Fabien : *« il faut
     garder un lot d'évaluation tant qu'il n'a pas été au bout quand la raison est clairement un problème
     de disponibilité du fournisseur (quota). La suppression ne serait faite qu'au succès du lot
     d'évaluation, en gardant bien toutes les infos de mesures prévues »* ; *« ok pour les chiffres par
     modèle et calcul de la vue par fournisseur à l'affichage »*.
     ✅ *Un banc interrompu reprend* (`model_manager/services/pending_passes.py`, traduction et OCR ; le
     banc du code le faisait déjà, `code_bench.attempts_path`) : chaque réponse obtenue — un refus du
     modèle compris (`network_retry.replied`), jamais une panne ni une erreur de la machine (mémoire de la
     carte, moteur), qui se redemandent — s'écrit dès qu'elle arrive dans un
     journal sous `logs/bench_passes/`, avec sa durée, sa date et l'empreinte de ce qui a été demandé
     (phrase, langues, version de la consigne ; contenu de la page). Le passage suivant ne demande que le
     reste ; ce qui a changé se redemande, comme une réponse de plus de 30 jours ; rien ne se compte deux
     fois. Un modèle jamais rangé garde aussi ses échecs jusqu'à sa première note (l'écart « ne se
     garde » ci-dessus est refermé), et sa source les montre déjà. Les réponses s'effacent une fois la
     note écrite, pas avant ; la note finie sur plusieurs jours dit de quand date sa première réponse
     (`answered_from`). Le banc rend `unfinished` : WAMA oublie l'entrée et la reprend, au lieu de la
     croire finie. Un passage sans `--record` ne reprend ni ne garde rien. Les LOTS de cards n'en ont pas
     besoin : la card garde son résultat, la relance ne prend que celles en échec.
     ✅ *Disponibilité d'un fournisseur* (`quality_facts.source_availability`) : la somme, faite à la
     lecture, de celle de ses modèles, sur sa carte de `/common/sources/` ; l'inspecteur la donne modèle
     par modèle, le plus touché d'abord. Rien n'est rangé par source. Une card qui emploie deux modèles
     de la même source y compte une fois (`failure_counts(group_of=…)`).
     ✅ *Deux relectures à neuf, le même soir.* La première, dix-huit points, quatorze corrigés : le passage
     tracé « fini » ; rien d'écrit avant la fin ; la note écrite après l'attente ; consigne et page absentes
     de l'empreinte ; deux passages à la fois qui s'effaçaient ; un fichier illisible écrasé ; crédit épuisé
     (HTTP 402) compté au modèle ; pannes d'un modèle sans note tues ; double compte par source ; appel en
     panne puis retenu absent du dénominateur ; âge. La seconde, sur ces corrections : un refus de WAMA en
     cours de vague (profil, modèle que la clé n'ouvre plus, clé absente, image protégée) rangeait encore la
     paire à zéro et vidait le journal — son texte dit maintenant « aucun appel n'est parti »
     (`llm_utils.CALL_NOT_SENT_TEXT`), lu comme le plafond (`held_back`) : ni compté, ni rangé ; une erreur
     de la machine gardée trente jours comme une réponse ; la note relue des heures trop tôt (deux passages
     à la fois) ; un caractère Unicode qui coupait une ligne du journal.
     ⏳ Laissés, sans effet sur une note rangée : rien ne liste ce qui attend une relance ; un modèle LOCAL
     qui a déjà une note n'est pas remis en file pour une paire interrompue (`model_evaluation.enroll` saute
     un modèle déjà noté), la commande `bench` la finit ; un modèle local dont Ollama rend toujours une
     erreur 500 se rejoue chaque nuit ; un modèle sorti du catalogue quitte la somme de sa source ; l'attente
     de la minute pleine (`source_quota.background_room`) compte dans la vitesse apprise. Et, avec effet, la
     question (ii) ci-dessus : Ollama LOCAL arrêté (« connection refused ») est encore compté au modèle
     (✅ *fait le 2026-12-27, « Décisions du 2026-12-27 »*).
     ✅ *Note 2758* : ses échecs gardés étaient des refus de WAMA, prouvé aux journaux des deux vagues
     avant d'y toucher. **11 185** retirés sur **neuf paires et en-fr** (et non « 11 210 », « dix
     paires », écrits le matin) ; valeur, empreinte et reste du détail identiques, copie prise avant.
     📏 *Ce qui part et ce qui reste quand on supprime un lot d'évaluation* (mesuré ; rien n'est
     supprimé automatiquement) — RESTENT : la note `ResultEvaluation` (items compris), la durée apprise
     (`ModelRuntimeStat`, une moyenne), le journal `RunOutcome`. PARTENT avec la card : le résultat, ses
     réglages, ses passages (`ItemRevision` : mesure, conditions machine et librairies de chacun), sa
     place dans le lot. La note ne dit pas les réglages qui l'ont produite, et une nouvelle mesure la
     REMPLACE (celle d'un banc garde la précédente depuis le même soir, ci-dessous). Un modèle neuf entre
     dans un lot en dupliquant sa card de référence (`model_evaluation._enter_lot`) : sans card, le lot
     ne s'agrandit plus. L'audio : UN fichier par enregistrement dans la médiathèque (76, 3,7 Go), que
     jusqu'à 29 cards POINTENT ; il est fabriqué depuis l'archive du corpus (`asr_eval_corpus.ingest`), il
     n'y a donc pas de fichier du jeu à pointer. *(Corrigé le soir même : cette ligne disait « copié, pas
     pointé », et le dossier du concile avec elle.)*
     **Avis du concile du 2026-12-26** (six chapeaux, 466 s, ILaaS et Albert, dossier neutre de neuf
     faits mesurés ; le chapeau noir a été tenu par un remplaçant, Ollama muet, donc trois chapeaux sur
     cinq viennent du même modèle) — quatre avis sur cinq et la conclusion : NE PAS supprimer les cards
     des lots terminés. Sans la card, plus de texte à renoter si le protocole change, plus de réglages,
     plus d'entrée pour un modèle neuf. Le chapeau jaune était pour une suppression partielle, mais en
     supposant que l'historique des passages survit à la card : le dossier disait l'inverse. Tous :
     AJOUTER une mesure à chaque rejeu au lieu de remplacer la note, bancs compris. Confronté au code :
     les lots l'ont déjà (`ItemRevision` garde la mesure de chaque passage, tant que la card vit) ; ce
     sont les BANCS qui n'avaient aucun historique (fait le soir même, ci-dessous). Rien dans les avis ne chiffre la croissance à un an ni
     le rythme des changements de protocole.
     ✅ *Les bancs gardent les mesures qu'ils remplacent* (`internal_quality.write_bench_note`, la seule
     écriture d'une note de banc, tenue par une garde) : `earlier_measures`, dans la note elle-même — date,
     valeur, protocole, empreinte de la référence, comptes, et les CONDITIONS du passage (`conditions_of` :
     machine, librairies, quantification, comme une card). Une traduction, complétée paire par paire, garde
     la mesure des seules paires REFAITES — écart, chrF, échecs, jeu et juge —, chaque paire ayant SA date et
     SES conditions (`group_marks` ; relecture à neuf du soir : celles de la note, réécrites à chaque
     passage, étaient dites d'une paire mesurée des jours avant). Un passage du banc du code qui ne rejoue
     rien ne remplace rien. Une clé trop longue est écartée et nommée (`left_out`). La fiche du modèle
     montre les trois dernières (« Historique des notes »). Les listes par phrase ou par page n'y vont pas (1,2 Mo pour 28 paires) : on relit les scores
     d'avant, on ne recompare pas phrase à phrase avec une mesure remplacée. Rien d'avant le 2026-12-26 :
     ces mesures-là étaient déjà écrasées. ⏳ Limites : la garde AST ne voit ni un `.save()` ni un
     `.update(value=…)`, ni un banc hors de `wama/model_manager` ; le banc du code garde son propre journal
     de reprise (`attempts_path`) à côté de `pending_passes` ; l'empreinte d'une page d'OCR ne porte pas de
     version de la consigne du lecteur (une traduction, si) : la changer entre deux passages mêlerait deux
     lectures. Un arrêt net entre l'écriture d'une note et le ménage de son journal la ferait ranger deux
     fois à la relance, la seconde comme une remesure (fenêtre d'un instant, laissée).
     ✅ Tranché par Fabien le 2026-12-27 : on GARDE les cards des lots d'évaluation terminés (rien
     n'est supprimé aujourd'hui). Sans elles : plus de texte à renoter, plus d'entrée pour un modèle neuf.
     📏 *En service le soir même* : Ministral (Albert) arrêté au plafond du jour avec 641 réponses gardées
     sur 1 012 (en-fr) ; llama-3.1-8b (ILaaS) avec 1 011 sur 1 012 (en-cs), une seule phrase redemandée.
     ✅ **Un modèle DISTANT qui tourne en boucle était compté à sa SOURCE, et sa paire jamais rangée**
     (trouvé par cette reprise ; corrigé le 2026-12-27, « Décisions du 2026-12-27 ») : `en-cs/734`, llama-3.1-8b écrit « Les les les… » sans fin.
     ILaaS coupe une réponse non diffusée vers 50 s, le client relance deux fois : « Connection error » en
     150 s, lu comme une panne et rejoué à chaque passage. Mesuré sur cette phrase : 1 500 jetons au plus
     → réponse en boucle rendue en 54 s ; 2 000, 2 500, 3 000, 4 096 ou sans plafond → coupée ; EN FLUX
     → arrêtée en 23 à 34 s par `litellm`, qui sait reconnaître la répétition (`streaming_handler`, « The model
     is repeating the same chunk »). Le traducteur plafonne un modèle local (1 500), jamais un distant
     (`TranslatorService._translate_chunk`). Piste : demander la traduction distante EN FLUX et compter cette
     erreur au modèle (`network_retry.MODEL_ANSWER_SIGNATURES`), comme la boucle qu'Ollama coupe — à faire à
     part, toute traduction distante de WAMA y passe. Un plafond fixe a été essayé et retiré : assez court
     pour la passerelle, il tronquerait un long passage de document.
     ⏳ Le graphique du rapport de traduction ne compare que les paires mesurées par TOUS les modèles : il
     n'en reste qu'une depuis que Ministral et gpt-oss y entrent avec une seule paire chacun. Le rapport
     régénéré le 26/12 n'est pas commité pour cette raison. → ✅ 2026-12-28, un graphique par étendue (plus bas).
     **Décisions du 2026-12-27** (Fabien : *« ok pour tes conseils et pour les traductions en flux avec relance
     automatique »*) :
     ✅ *Toute traduction distante se demande EN FLUX* (`TranslatorService._remote_answer`), bornée à un jeton
     par caractère plus une marge (`translator.answer_bound` : 16 000, 3 000 pour un modèle déclaré sans
     raisonnement, jamais plus de la moitié de sa fenêtre). Une boucle,
     reconnue par `litellm` ou arrêtée à la borne, est un échec du MODÈLE (`network_retry.MODEL_ENDLESS_TEXT`) :
     elle ne se relance pas sur lui ; un traducteur tiré passe au suivant, un modèle choisi au même modèle
     servi ailleurs, un banc la compte. D'un bloc, elle écartait en plus TOUT le fournisseur du tirage quelques
     minutes (`_UNREACHABLE_TYPES`) ; en flux, le seul modèle. En service : en-cs de llama-3.1-8b rangée en
     75 s (1 échec sur 1 012), Llama a ses 28 paires.
     ✅ *Un modèle LOCAL en délai* se relance, puis compte au modèle si le délai est encore dépassé au dernier
     tour ; Ollama arrêté se relance aussi, et la mesure reste non rangée. `llm_utils.local_error_text` écrit
     les deux ; jusque-là « timed out » et « Connection refused » n'étaient reconnus par personne, donc
     jamais relancés. Le banc du code lit la même constante.
     ✅ *Ministral et gpt-oss (Albert) : les seules paires avec le français* (fr-en, puis en-fr le 2026-12-28 : 66,81 et 71,69) — les
     28 demanderaient environ 35 jours chacun.
     ✅ *Un même modèle ne s'évalue pas chez plusieurs fournisseurs* (Fabien, puis le même jour : *« un refus
     automatique, mais la possibilité de le faire par décision et choix explicite »* —
     `note-partagee-entre-fournisseurs`, tranchée). **La note sert ailleurs** : un distant qui n'a RIEN
     à lui sur une échelle (métrique, protocole) LIT celle du même modèle servi ailleurs
     (`internal_quality._with_shared_notes`, par `cloud_models.served_elsewhere`), au tirage comme sur sa
     fiche, qui dit sur qui elle a été mesurée (`measured_on`). Rien n'est recopié en base ; deux
     fournisseurs ne se mélangent jamais dans une note (dès qu'un modèle a la sienne, même partielle, il ne lit
     plus qu'elle) ; plusieurs clés qui lisent une note comptent pour UN modèle, et le tirage exige deux
     MODÈLES mesurés, pas deux clés (`internal_quality.distinct_models`, que lisent aussi les familles, les paires
     et les lots qui « peuvent classer ») ; à égalité sur la mesure de WAMA, le fournisseur mesuré est tiré — à un
     autre étage (l'indice unifié des bancs publics), l'ordre du catalogue départage deux fournisseurs du même
     modèle : Albert avant ILaaS pour Gemma 4, sans effet sur la qualité. **Le refus** : `run_bench` avec `--record` et l'entrée aux mesures
     (`enroll`, `missing_cells`) écartent ce modèle en nommant celui qui porte la note ; `--remeasure` le lève,
     dans `manage.py bench` (avec `--models`) et `measure_models --enroll`, pour des modèles nommés seulement.
     Compléter sa propre note n'est jamais refusé ; le refus vaut pour toute l'échelle, quel que soit le jeu et
     même si le porteur n'en a mesuré qu'une partie (les deux paires d'Albert).
     `asr_eval_corpus --engines` pose les moteurs qu'on lui nomme : un choix explicite, sans refus. Le bouton « Mesurer… » et l'outil de
     l'assistant ne mesurent que des modèles installés : le refus y vaut aussi. **Versions locales** :
     COMPRESSÉES, elles gardent leur propre note ; non compressées, elles sont le même modèle (« distant ou
     local », corrigé le jour même : elles étaient toutes exceptées), aucun cas installé à ce jour. Lu sur la base réelle : 13 modèles (1 d'Albert, 12 d'OpenRouter) lisent
     une note qu'ils n'avaient pas, aucune note existante ne change. Relu à neuf avant commit : partagée
     référence par référence, la mesure d'un jumeau sur un autre jeu entrait dans une note déjà classée et lui
     retirait son rang — corrigé. ⚠ Limites connues : le refus ne lit que les notes
     RANGÉES (un jumeau dont la première mesure est interrompue, ou deux jumeaux posés ensemble dans un lot, se
     mesurent tous les deux) ; une card évaluée d'un utilisateur donne au modèle sa propre note, donc coupe le
     partage pour lui (aucun cas : un seul Whisper distant). Déjà mesurés deux fois : LightOnOCR (Albert 42,3 % de tests manqués, Ollama Q8
     42,9 % : le même résultat) et Whisper (Albert, local : trois points d'écart, dus au filtre de parole).
     ⚠ L'identité « même dépôt » confond cinq TAILLES de YOLO de plaques : la règle ne vaut jamais entre deux
     modèles LOCAUX. « Même modèle » y est le dépôt du Hub déclaré, l'identité du relais ; la question
     plus large d'une identité unique, bancs publics compris, reste ouverte (`PROSPECTION_PIPELINE`, session du
     2026-12-24). ⚠ **Sans dépôt déclaré, ni partage ni refus** : 253 des 484 modèles distants
     (mesuré le 2026-12-27), dont Qwen 3.8 et Mistral Medium d'ILaaS, et tous les modèles d'Anthropic, qu'OpenRouter
     sert aussi.
     ✅ *Relu à neuf après commit* (`8b79b357c`) : rien de bloquant ; corrigés, outre les deux points ci-dessus :
     un modèle ne s'admet plus au tirage d'une tâche secondaire par sa propre note lue ailleurs
     (`_measured_alongside`) ; de deux porteurs aussi complets, la note la plus récente est lue, plus la première
     par nom. ⏳ Laissé : à égalité, un porteur facturé passe avant son jumeau gratuit, pour un compte qui admet
     les facturés en automatique (aucun porteur facturé à ce jour).
     🔄 **La note se partage, la VITESSE non** (2026-12-29) : refusé par le banc parce que déjà noté ailleurs, `albert:gemma-4-31b-it` n'avait
     jamais été chronométré, et un seul modèle sans vitesse retire la vitesse du tirage pour tout le lot (constat 3 du 2026-12-19) — les
     traductions du compte d'administration partaient donc chez un modèle de même niveau mais trois à quatre fois plus lent. Le banc de traduction
     chronomètre désormais un tel modèle sur 40 phrases, sans lui écrire de note (`bench._clock`, garde dans `tests_bench_boxes`).
     ✅ Appliqué le jour même : pour ce compte, fr↔en, de→en et sans langue dite passent de `albert:deepseek-v4-flash-0731` à
     `ilaas:gemma-4-31b`, es→en de `mistral-medium-latest` à `qwen-3.8-27b` ; le compte système ne change pas.
     ⚠ **Le banc comptait aussi l'attente que WAMA s'impose** sous le plafond d'une clé (`source_quota.background_room`) : 0,023 s par caractère
     au lieu de 0,011 pour ce modèle. Elle est retirée de la durée (`source_quota.time_waited`, bancs de traduction et de lecture). ⏳ Les vitesses
     apprises par les bancs entre le 2026-12-25 et ce jour sur une source à plafond (dont `deepseek-v4-flash-0731`) peuvent en porter la trace :
     à remesurer avant de conclure qu'un modèle d'Albert est lent.
     ⏳ L'inscription de nuit (`model_evaluation.enroll`) l'écarte encore sans le chronométrer : un nouveau modèle servi par deux
     hébergeurs demande `manage.py bench --task translation --models <clé> --record`.
     Gardes : `SharedNoteTest`, `MeasuredElsewhereTest`, `LotEntryTest.test_one_model_served_twice…`.
     ✅ Le graphique du rapport de traduction compare autrement depuis le 2026-12-28 : un graphique par ÉTENDUE
     mesurée (`shell_page.coverage_groups`), chacun avec tous les modèles qui la couvrent — 28 paires pour 7
     modèles, anglais ↔ français pour 9, français → anglais pour 12. Une paire non mesurée s'écrit « — ».
     ⏳ Les autres appels distants d'un bloc (`chat_with_catalog_model` sans `on_delta`, le Writer) gardent la
     coupure d'ILaaS sur une réponse longue (mesuré : 1 500 jetons passent, 2 000 non).
     Gardes : `AWrittenFailureIsReadByTheSameRuleTest.test_a_remote_model_that_never_stops…`,
     `RetryRoundsTest.test_a_local_model_still_late…`, `test_a_remote_answer_is_streamed_and_one_that_never_ends…` ;
     huit contre-épreuves rouges.
     ✅ *Relue à neuf le jour même* (avec `fbbf379f7`), sept écarts, tous corrigés : la marge courte donnée à
     un modèle dont la source ne dit pas s'il raisonne (deepseek chez Albert) ; la borne plus grande que la
     fenêtre du modèle ; une traduction LOCALE coupée à 1 500 jetons rendue comme bonne (un morceau plein
     vers l'arabe en prend 1 293, mesuré) — une réponse coupée est désormais un échec
     (`translator.whole_answer`) ; la boucle d'un traducteur qui masquait la panne des autres dans un texte à
     plusieurs échecs, donc aucune relance de la card ; une réponse vide redemandée et comptée deux fois
     (`replied` ne lisait pas le texte que `llm_chat` écrit) ; une page d'OCR local tronquée par une panne
     rendue comme lue ; une note de banc remplacée sans trace quand ses tentatives avaient été jouées par un
     passage non rangé. Huit contre-épreuves rouges de plus. Une boucle distante compte aussi désormais au
     plafond de la clé, et une mesure remplacée garde le nom de son jeu.
     ✅ *Cette correction relue à neuf à son tour* : six écarts, quatre corrigés, dont deux qu'elle avait
     introduits. Une panne de la carte EN COURS de réponse d'Ollama arrivait sans statut, donc lue comme une
     réponse du modèle (note à zéro, page d'OCR tronquée gardée) ; le délai d'une traduction locale ne bornait
     plus la génération entière, et l'appelant du service la refaisait pendant qu'elle tournait — elle se
     redemande d'un bloc (`ollama_chat(stream=False)`), la coupe lue quand même ; le cache resservait les
     traductions locales coupées d'avant ; la marge locale est celle d'un distant qui ne raisonne pas (3 000 jetons).
     Cinq contre-épreuves rouges ; essai réel : un morceau plein vers l'arabe, entier.
     ✅ *Troisième relecture à neuf* (`1c6ad9b56`), rien de bloquant, tout corrigé : un paragraphe plus long qu'un
     morceau partait entier et dépassait le délai local à chaque relance — il se coupe entre deux lignes ou deux
     phrases, la borne d'un morceau (7 400 jetons) tenant alors dans les 120 s à 81 jetons/s, mesurés ; un flux
     d'Ollama clos sans son message de fin passait pour complet ; « essayer un autre moteur » se disait d'une
     panne ; une panne sur une page d'un PDF perdait les pages déjà lues — la page se reprend
     (`retry_rounds`), sauf la première, où l'échec sort tout de suite.
     Gardes : `test_a_paragraph_too_long_for_one_piece…`, `test_the_text_received_before_an_ollama_error…`,
     `test_an_outage_on_one_page…`, `test_the_text_received_before_the_error_is_the_reading`.
     ✅ *Quatrième relecture à neuf* (`cd896a97a`), rien de bloquant ; quatre écarts, dont trois que la troisième
     avait introduits, corrigés : la reprise d'une page d'OCR attendait jusqu'à 6 min PAR PAGE en tenant le seul
     worker de la carte — attentes courtes (10 puis 30 s), reprises comptées pour le document entier, un arrêt
     demandé vu avant la relecture ; la lecture d'une note partagée faisait une requête par ligne ; un long
     paragraphe chinois ou japonais se coupait en pleine phrase et ses traductions se collaient sans espace
     (`review_chunks` coupe après 。！？, `subtitles.unspaced` dit la jonction) ; la garde des entrées d'une tâche
     exemptait dix-neuf tâches, elle n'en nomme plus qu'une. Corrigé aussi : l'assistant rendait comme entière la
     réponse d'un Ollama arrêté en route (`_ollama_stream`, `LOCAL_CUT_TEXT`). Neuf contre-épreuves rouges.
     Cette dernière correction n'est pas relue à neuf.
     ⏳ Laissés, sans cas réel à ce jour : un local déclaré `F16` ou `BF16` compte comme compressé, et `transcriber:whisper`
     aussi (`quantized_base`, une conversion à confirmer) ; deux locaux du même dépôt qu'un distant se comptent
     pour un ou deux modèles selon l'ordre de leurs noms (`distinct_models`) ; un modèle mesuré deux fois par choix
     explicite s'admet encore par son autre clé (`_measured_alongside`) ; le choix explicite n'existe qu'en ligne de
     commande, ni sur la page ni chez l'assistant ; une coupe peut tomber entre deux balises d'un long bloc mis en
     forme, qui perd alors sa mise en forme, pas son texte.
     ⏳ Laissés : un flux distant clos avant la fin sans raison passe pour complet (`litellm` écrit « stop »
     à sa place ; lu dans le code, jamais observé) ; une note du banc du code rangée sans rien rejouer mais
     d'une autre valeur prend la date du jour ; une boucle distante écarte son modèle des tirages trois minutes sous le motif
     « indisponible » (`note_provider_failure` ; l'assistant s'en sert pour passer au suivant) ; quand le JUGE
     d'un jeu change, une paire non refaite ce jour-là perd le nom de celui qui l'avait notée
     (`_pair_before`) ; les chrF par paire d'une mesure remplacée en entier dépassent le plafond de
     l'historique à partir de 45 paires (28 aujourd'hui) ; l'assistant écrit ses propres phrases pour un
     Ollama arrêté (`assistant_engine`), que la règle commune ne lit pas.
     ⏳ La reprise d'un modèle DISTANT part de la commande `bench` : le rejeu de la nuit
     (`replay_bench_task`) ne porte pas de compte, donc aucun modèle distant.
     Gardes : `TranslationBenchTest.test_an_interrupted_pair_ends_over_the_days_without_asking_twice`,
     `…provider_outage…` (comptes sans doublon), `OcrTestsBenchTest.test_a_page_lost_to_an_outage…`,
     `test_a_source_shows_the_availability_of_its_models`, `StoppedPassAnswersTest`,
     `RetryRoundsTest.test_what_left_the_question_without_an_answer_is_never_the_model_s`,
     `ABenchKeepsTheMeasuresItReplacesTest`.
     **Mêmes phrases pour tous, mesuré le même jour** sur les notes rangées : dans chacune des 28
     paires, chaque modèle mesuré porte exactement les mêmes 1 012 phrases (aucun écart) ; chacune
     part entière (la plus longue des 28 336 phrases sources fait 455 caractères, `TranslatorService._chunk`
     ne coupe qu'au-delà de 4 000), avec la même consigne pour tous. Ce qui diffère d'un modèle à l'autre est le nombre de
     PAIRES déjà mesurées, pas les phrases d'une paire.
     Gardes : `InternalStageInSelectionTest` (`…pair_asked_ranks_on_its_own_items…`,
     `…pair_reads_only_the_items_named_after_it`), `DefaultTranslatorTest`
     (`…drawn_for_the_pair_of_languages_once_per_pair`, `…designated_translator_is_never_drawn_for_a_pair`),
     et la paire transmise dans `…task_draw_keeps_a_local_model…` (`tests_llm_adoption`),
     `…translation_process_names_on_its_line…`, `…french_prompt_goes_through_the_translator…`,
     `…target_model_is_the_one_the_launch_retains…` ; dix contre-épreuves rouges.
     Modèles à mesurer, distants souverains gratuits : ILaaS
     gemma-4-31b, qwen-3.8-27b, mistral-small-4-119b, mistral-medium, llama-3.1-8b ; Albert
     deepseek-v4-flash, gpt-oss-120b, ministral-3-8b (gemma-4-31b-it d'Albert est le même modèle que
     celui d'ILaaS). OpenRouter gratuit écarté : non souverain. ✅ translategemma:12b (local) mesuré sur les
     28 paires le 2026-12-25 (03:15 → 08:47, la carte étant libre ; Fabien : « terminer les mesures
     sur tous les modèles de traduction, spécialisés et généralistes, distants et local ») — zéro
     phrase en échec sauf en-pl, 2 sur 1 012 après une reprise (3 au premier passage : ces phrases-là,
     pas le hasard) ; chrF moyen par phrase de 35,9 (en-ko) à 71,3 (pt-en). 🔄 Vagues distantes en
     cours à la clôture (ILaaS, Albert), relancées par le script qui reprend les paires non soldées ; Gemma 4 31B QAT local en
     `--limit 260` quand la carte est libre. Seul traducteur SPÉCIALISÉ au catalogue :
     translategemma ; tencent/hy-mt2 (OpenRouter) en est un autre, non souverain, non mesuré.
     ↳ *(relevé du 2026-12-26 : tranché le 25/12 (`silent` est gardé).)*
  4. **Un traducteur du Hub** (NLLB, opus-mt…) entre désormais par le tag `translation`
     (`TASK_TO_PLATFORM_TAGS`), mais `TranslatorService` ne sait servir qu'Ollama ou un modèle de
     conversation du catalogue : tiré, il échouerait vers le repli ; au banc, toutes ses phrases
     compteraient chrF 0. Une décision avant le premier de ces modèles.
     ⚠ **Constat FAUX, corrigé le 2026-12-21 à la mesure** : un tel modèle n'entre PAS. Le tag ne
     sert qu'à la projection de la tâche ; l'admission passe par les règles du balayage
     (`prospector.HF_TASKS`), et aucune ne couvre la catégorie de la tâche (`nlp`) :
     `_rule_for_task('translation')` rend `None`, le dépôt est écarté « tâche hors de ce que WAMA
     installe (translation) » (`prospector.py:2953-2955`) — mesuré pour `translation` et
     `text2text-generation`, recherché ou nommé. Fabien, le même jour : n'en ajouter que s'ils sont
     MEILLEURS — ce qui demande un moteur seq2seq par la route des modèles, puis le banc FLORES+.
     ⏳ À ouvrir seulement si le registre des langues montre une langue que nos traducteurs servent mal.
  5. **Le tirage du service se fait AVANT le passthrough et le cache** (`TranslatorService.__init__`) :
     ~50 ms sans distant, ~0,7 s avec — payés aussi par une recherche de médiathèque déjà en cache.
     La clé de cache porte le modèle tiré, d'où l'ordre.
     → *2026-12-25, tirage par paire : un service qui tire le fait désormais à la traduction, APRÈS
     le passthrough (texte vide, même langue) ; le cache, lui, le paie toujours (sa clé porte le
     modèle).*
- ⚠ Relevé en passant, pas à moi : `tests_task_skeleton_contract.test_no_glue_composes_its_output_place_by_hand`
  rouge sur HEAD (`avatarizer/workers.py::_restore_face`, `67ec0a489`/`2745d2840`) ;
  `tests_inspecteur_registre` rouge sur `_supervision.html` (sans l'hôte de l'inspecteur).

**2026-12-24 — l'égalité dans le bruit aux étages tiers, et l'entrée aux mesures par toute tâche
exercée** (Fabien : « commence par l'égalité dans le bruit et l'entrée aux mesures », après la
lecture en profondeur du tirage qui avait placé Gemma 4 31B QAT en légende d'image) :
- ✅ **L'égalité dans le bruit** : la synchro garde l'écart-type que l'Arena publie (`variance` du
  parquet → `se`, `load_arena`), sur l'échelle qui le porte (`scales[*].se`) ; les étages qui
  comparent les notes d'UNE échelle (banc unique, échelle commune, échelle la plus partagée) en
  tirent leurs égalités par LA règle de l'indice unifié, écrite une fois (`unified_index.noise_ties`,
  k = 1 : écart sous l'écart-type de la DIFFÉRENCE, √(σa² + σb²), la dérive de famille en plancher —
  règle du soir, ci-dessous ; le matin, le plus grand des écarts-types), départagées comme à la mesure WAMA (le moins
  coûteux reste). AA, l'Open ASR et MTEB ne publient pas d'écart-type : rien n'y est dit égal. Le
  cas qui l'a demandé ne basculait PAS sous la règle du 2026-12-20 (le plus grand des deux
  écarts-types) : vision 1279,45 ± 2,74 contre 1275,69 ± 3,45 (écart 3,76 > 3,45), texte 1443,36 ±
  3,78 contre 1437,99 ± 2,18 (5,37 > 3,78). ✅ **Tranché le même jour (Fabien : « si les écart-types
  se superposent, ils seraient considérés égaux […] la façon statistique me va bien ; pour une note
  proche, considérée égale, retenir le plus léger/rapide »)** : l'écart-type de la DIFFÉRENCE,
  √(σa² + σb²), pour l'indice unifié comme pour les étages d'un seul banc, la dérive de famille
  restant un plancher — en vision le cas devient égal (3,76 < 4,40), en texte non (5,37 > 4,36).
  Gardes : `tests_unified_index.LotCapacitiesTest.test_the_error_of_the_difference_combines_both_errors`,
  `NoiseTiesOnABenchScaleTest.test_the_measured_vision_case_is_a_tie_by_the_error_of_the_difference`
  — deux contre-épreuves rouges (le plus grand des deux ; le plancher retiré). ⚠ C'est la façon
  STATISTIQUE que Fabien a retenue, plus stricte que la superposition des barres (σa + σb) : 4,5 d'écart
  avec 2,74 et 3,45 se superposent (6,19) sans être égaux (4,40). **Mesuré à entrées FIGÉES**
  (revérification du soir ; rejeu à l'identique : 0 différence sur 5 604) : la règle seule change
  **64** tirages, tous en légende d'image (Describer et tâche `captioning`, 4 comptes) — aux curseurs
  85 et 100, Gemma 4 31B QAT → qwen3.8 (l'effet voulu) ; aux curseurs 15 et 50 machine au repos,
  Gemma 4 31B QAT → **BLIP, sans note** : Gemma écarté comme jumeau plus coûteux, il ne reste qu'UN
  modèle noté, et Q10 n'a plus d'échelle (`unrated_verdicts` : `q_hi == q_lo` → l'inconnu borné par
  ce seul modèle, les bornes de la population ignorées) — BLIP « gagne même au pire » sous w = 2/3.
  ✅ Cas dégénéré de Q10 TRANCHÉ le 2026-12-24 : **variante (2)** ci-dessous (Fabien : *« Oui,
  variante 2, vas-y mais garde la possibilité de revenir en arrière sans trop de complexité »*) —
  une ligne de `model_selector.unrated_verdicts`, un commit à elle seule : revenir en arrière =
  `git revert` de ce commit. Garde : `tests_signal_scale_subset.UnknownQualityIsBoundedTest.
  test_the_verdict_does_not_depend_on_the_spread_of_the_rated_models` (contre-épreuve rouge).
  **2026-12-24, accord de Fabien « stabiliser la règle » — deux unités essayées.** (1) *Unité de la population* (qualité normalisée sur l'étendue de
  l'échelle, l'inconnu large de w) : l'intervalle de l'inconnu ne dépend plus de l'écart entre les
  notés, mais son plancher (1−w)(1−coût) ne dépend plus des bornes — une population large AIDE
  l'inconnu. Mesuré à entrées figées (bruit : 9 tirages de l'assistant qui oscillent) : **64
  tirages changent** — 36 voix (coqui-xtts → Kokoro-82M-ONNX, sans note, curseurs 15/50), 24 LLM
  au curseur 50 (qwen3.8 → qwen3.5:4b, placé par a priori), 4 légendes (qwen3.8 → BLIP). Et elle
  rougit `tests_signal_scale_subset.test_the_population_of_the_scale_widens_the_unknown`, la
  correction du concile du 2026-11-12 (l'inconnu ne gagne plus à coup sûr à 40). (2) *Unité du lot,
  cas dégénéré cohérent* (un seul noté, ou des notés égaux, sur une échelle à population connue :
  l'inconnu est indéterminé dès que w > 0) : **36 tirages changent**, tous du modèle sans note vers
  le noté — 16 légendes (BLIP → qwen3.8), 12 voix (Kokoro-82M-ONNX → coqui-xtts), 8 transcriptions
  (linto-stt → qwen3-asr-0.6b) — voix au curseur 15, légendes et transcriptions à 15 et 50, pour
  les quatre comptes ; le test du concile
  reste vert. **Retenue** : elle ne fait jamais gagner un modèle dont on ne sait rien contre un noté.
  ⏳ Revient avec elle : Kokoro, BLIP et linto-stt ne regagnent leur place qu'avec une note
  (a priori déclaré ou mesure WAMA — levier B).
  ⚠ **Le « bruit » de l'assistant n'en est pas un — corrigé le soir même** (question de Fabien :
  *« Tu as bien mesuré les services ? Par exemple l'Assistant ? C'est surtout là que les modèles
  doivent rester les mêmes pour des questions de performance et rapidité de réponse »*). Les 9
  tirages « qui oscillent » (et les 4 de la variante 2, de même nature) sont l'assistant de fmoreau
  qui passe de gemma4:e4b à qwen3.8 selon l'INSTANT. Mesuré en lecture seule, entrées figées, dix
  tirages de suite : au curseur 85, carte au repos, 1 qwen3.8 sur 10 au premier relevé, 10 sur 10 au
  second, une vingtaine de minutes plus tard ; au curseur 100, 8/2 dans la même minute. Cause : sans modèle chargé ni distant admis,
  le lot de l'assistant se borne aux locaux qui TIENNENT SEULS sur la carte
  (`development_models.responsive_lot` → `resource_governor.fits_alone` → `card_ceiling_gb`, relu à
  chaque appel) ; qwen3.8 demande 20,02 Go, le plafond se lisait 22,03 Go quand il entrait — 2 Go
  de marge, que tout autre processus de la carte consomme. ⚠ Cause INFÉRÉE (c'est la seule lecture
  vivante du lot que la photo ne pose pas), pas prise sur le fait : le plafond d'un tirage qui
  l'écarte reste à relever. La photo des tirages ne
  pose pas ce plafond (`draw_snapshot.machine_at` pose le libre, les résidents, la saturation, les
  pannes) : elle le lisait tel quel. La variante 2 ne change donc aucun tirage de l'assistant ni du
  traducteur. ✅ **Accord de Fabien le soir même (`/implementation`), les deux livrés** :
  (a) la photo pose aussi la carte (`draw_snapshot.CARD_TOTAL_GB`, `CARD_CEILING_GB` = 22,0), les
  locaux notés en panne (`source_quota.unavailable_keys`) et aucun modèle gardé — garde
  `tests_draw_snapshot.test_the_card_and_the_model_the_assistant_kept_are_set_too` ; (b) l'assistant
  GARDE le modèle qu'il a tiré (`assistant_engine.kept_turn_model`, cache partagé, par compte,
  famille de domaine et curseur) tant qu'il reste dans son lot (plancher, pas en panne, servi sans
  attendre : `responsive_lot`), au plus `KEPT_TURN_MODEL_SECONDS` (24 h) ; un distant pris pour la
  seule relève d'une saturation n'est jamais gardé — gardes
  `tests_development_models.AssistantRespondsWithoutWaitingTest.test_the_turn_keeps_the_model_it_drew_while_it_stays_admissible`,
  `…test_a_new_cursor_draws_again`. ⚠ Le prix, assumé : un tirage fait dans un creux de la carte
  garde le modèle plus léger jusqu'à sa sortie du lot ou 24 h — c'est la stabilité demandée. Les
  sous-agents (couloirs distincts par construction), le relais de fenêtre et la reprise ne gardent
  rien : seul le tour le fait. Relevé par le relecteur neuf : les
  coûts restent normalisés sur le LOT, donc écarter un jumeau coûteux déplace encore le seuil de
  quelques points de curseur (vérifié à la main : w < 0,526 contre w < 0,510).
  Mesuré
  le matin, sous la PREMIÈRE règle (le plus grand des deux) : elle ne changeait AUCUN des 5 604 tirages ; entre la
  photo de 01:26 et la synchro de 01:27, 192 tirages ont changé sans elle (séparation de sources et
  PII : l'étage `vram` cède à l'étage `benchmark` ; assistant aux curseurs 85 et 100 : gemma4:e4b →
  qwen3.8 à l'indice unifié). Gardes :
  `tests_signal_scale_subset.NoiseTiesOnABenchScaleTest`, `tests.TroisiemeBancEtSensTest`
  (écart-type écrit, racine de la variance), `tests_unified_index.LotCapacitiesTest` — cinq
  contre-épreuves rouges. ⚠ La synchro planifiée de la nuit (01:25) a chargé le module modifié et
  non commité : les 282 lignes appariées portent déjà leurs écarts-types.
- ✅ **L'entrée aux mesures par toute tâche exercée** : un modèle entre dans un ensemble par sa tâche
  principale ou une tâche SECONDAIRE (`measures.entry_task`, `model_tasks`) ; la tâche d'un ensemble
  de banc est celle que son PROTOCOLE mesure (`bench.protocol_task` — le banc de traduction disait
  « génération de texte » depuis qu'un modèle de conversation y avait été mesuré) ; les candidats
  d'ENTRÉE de l'OCR et de la traduction comptent les modèles qui l'exercent en secondaire
  (`bench.ENTRY_CANDIDATES`), le banc lancé sans modèle nommé garde les siens (`CANDIDATES`) ; la
  couverture range un modèle sous la tâche par laquelle il est entré. Mesuré en lecture seule :
  95 → 109 cases, **+14, aucune perdue** — les sept modèles de conversation locaux installés
  (gemma4:12b, gemma4:e4b, Gemma 4 31B QAT, Muse-Glimmer 1.5, qwen3.5:4b, qwen3.8, qwen4) au banc
  FLORES+ fr→en et au banc d'OCR. Garde : `tests_measures.SecondaryTaskEntryTest`, quatre
  contre-épreuves rouges. ⏳ Aucun ensemble ne mesure la LÉGENDE d'image : la règle des tâches
  secondaires du tirage (2026-12-18) n'y trouvera de note WAMA qu'une fois un banc de légende rangé.

### 10.14 Cartographie du 2026-12-27 — ce qui était prévu, ce que le code fait, ce que la base montre

> Demande de Fabien : *« J'aimerais savoir si on a bien construit parfaitement, correctement et complètement ce système ou
> s'il reste des zones d'ombre. […] l'évaluation touche à la fois les lots d'évaluations, les mesures, les tests nocturnes
> (donc aussi le gestionnaire des tests nocturnes, de leurs répartitions et des plages, etc). »* Lu au code et mesuré en
> lecture seule. **Verdict : la chaîne existe de bout en bout, mais elle perdait des mesures en silence** ; elle couvre
> 8 tâches, les autres n'ont aucun ensemble.

**Défauts trouvés, corrigés le même jour** (gardes : `tests_measures`, `tests_nightly_modes`, `tests_vram_provenance`) :

| ce qui n'allait pas | mesuré | corrigé |
|---|---|---|
| la synchro du catalogue (toutes les deux heures) effaçait la trace des entrées : échec, durée, délai de reprise — et la proposition de désinstaller, et le « Garder » d'un administrateur | aucune trace en base, `qwen3.5:4b` pourtant posé les 23 et 26/12 | `ENTRIES_KEY`, `UNUSED_KEY`, `KEPT_KEY` gardées (`model_sync`, `_sticky`), et tenues hors des manifestes publics (`manifest_export`) |
| une card de lot ÉCHOUÉE tenait la place de son modèle : ni mesurée, ni reposée, ni dite | 20 cards du 20/12 | `EvaluationSet.broken` : son échec est dit chaque nuit, puis la MÊME card est relancée après `ENTRY_RETRY_DAYS` ; une card jamais partie est due aussitôt. L'échec se date aussi de la ligne d'exécution (un worker tué n'écrit qu'elle), et la relance se trace : un modèle qui fait tomber la machine ne repart pas chaque nuit |
| une card dont la tâche a disparu restait « en cours » : seule l'ouverture de sa file la requalifie, et le compte d'évaluation n'ouvre jamais la sienne | 21 cards du 23/12 | `model_evaluation.settle_lots`, au DÉPART de la campagne (`nightly_plan.start_if_due`) : pendant qu'elle joue, son propre worker ne répond pas et rien ne se prouve ; mesuré hors d'elle, les 21 sont prouvées perdues |
| un modèle sans moteur était posé, puis échouait | Cohere Transcribe 2.0, 19 lots | dit « sans moteur dans WAMA », jamais posé (`missing_cells`, `no_engine`) |
| un modèle entrait dans un lot par sa tâche PRINCIPALE, alors qu'il y est admis par toute tâche qu'il exerce | lecture du code | `_enter_lot` lit `entry_task` |
| une nuit finie avant sa plage s'arrêtait | nuit du 27/12 : 155 min jouées sur 273 prévues, fin à 08:04 pour une plage jusqu'à 10:00, 528 éléments reportés | la plage se complète (`run_all(refill=…)`, `WAMA_VERIFICATION §12.13`) |
| le banc de plaques, dont la référence est perdue (`ROADMAP`, « Le banc des plaques »), comptait des détecteurs de visages parmi ses manquants | 16 modèles | les candidats se lisent de la classe que nomme sa métrique |

**Ce qui est en place** : trois déclencheurs (installation, nuit, bouton et assistant) ; une note par modèle, partagée entre
fournisseurs ; panne d'un fournisseur comptée à sa disponibilité ; ETA et vitesse apprises des mêmes passages ; le tirage lit
la note de la tâche ; un seul planificateur place tests et mesures.

**Couverture après correction** : 29 ensembles (19 lots du Transcriber, 10 bancs), 112 cases manquantes, dont 93 dues et
19 sans moteur. Tâches mesurées : transcription, traduction, lecture de documents, détection, profondeur, agrandissement,
débruitage, génération de texte (une seule note de code).

**Ce qui reste, par ordre proposé** :
1. ✅ `decision:nuit-charge-des-tests` rendue le 2026-12-28 (Fabien) : la plage s'élargit, elle finit à 10 h en semaine comme le week-end
   (règle posée dans « Seuils et limites »). La plage réglée de 6 h n'en laissait que 230 min : les tests partent après la maintenance de la
   nuit (04:10). Les intervalles demandent 229 min, sans les mesures ; 337 des 467 tests « hauts » étaient en retard. Simulé sur le registre
   réel : retard résorbé dès la troisième nuit, intervalles inchangés. ⏳ À confirmer sur les rapports des nuits suivantes. La maintenance
   occupait une vingtaine de minutes réelles pour 2 h 10 tenues : ✅ ses étapes s'enchaînent depuis le 2026-12-28 et lancent
   les tests à leur fin (`WAMA_VERIFICATION §12.14`).
   ✅ *Une mesure s'arrête à l'échéance* (2026-12-28 : une lecture de pages posée dans la nuit tournait encore à midi,
   seul son DÉPART était borné). `bench.STOPS_AT_DEADLINE` — lecture de pages, traduction, code : ceux qui gardent chaque
   réponse —, à part de `NIGHT_REPLAY` (« la nuit seulement »). Un élément ne part que s'il finirait avant, une relance
   non plus (`network_retry.retry_rounds(deadline=)`) ; rien de partiel ne se range, l'entrée est reprise la nuit
   suivante là où elle s'était arrêtée. Une traduction arrêtée avant sa PREMIÈRE note garde aussi ses paires finies en
   attente : rangées, elles auraient sorti le modèle des entrées dues.
   ✅ *Savoir s'arrêter n'est pas passer en dernier* (même jour, relecture à neuf) : ces mesures passaient derrière tous les
   tests, même en retard. `Work.last` (le banc du code, C8) est séparé de `Work.resumable`. Plan réel sur sept nuits, avant : aucune
   mesure la première nuit, 16 dues reportées, 2 encore la septième ; après : 6 mesures (212 min) la première, plus rien
   en retard à la quatrième, tests compris. ⚠ Une mesure due prend toute la place qui reste à son tour : un banc NEUF, dû pour
   tous les modèles déjà installés, passera plusieurs nuits devant les tests moins urgents.
   ✅ *Les mesures se nomment dans la file* : quatorze s'y appelaient « Tâche système », cinq minutes chacune. L'app déclare
   sa tâche (`global_queue.register_system_task`), la file en lit les arguments : le modèle, la tâche, la durée mesurée,
   bornée par son échéance quand son banc sait s'y arrêter : ce qui attend derrière n'attend pas une durée qu'elle ne fera pas.
2. ⏳ ② cases périmées : aucune note ne garde la révision du modèle mesuré (§10.13).
3. ⏳ T4 : ce qui reste à mesurer et la campagne dans la supervision ; rien à l'écran ne montre une évaluation bloquée.
4. ⏳ `decision:mesures-taches-sans-ensemble` : 52 modèles locaux au moins n'ont aucune mesure possible — segment (10), text-to-music (7),
   text-to-speech (7), classify, obb, pose et text-to-image (5 chacun), séparation de sources et amélioration audio (4 chacune).
   La voie LOT n'a qu'une surface, le Transcriber ; un ensemble naît d'un premier passage rangé à la main.
5. ⏳ Un modèle distant n'est jamais mesuré de lui-même (il coûte un quota) ; `--remeasure` n'existe qu'en ligne de commande.
6. ⏳ Lab et Data non raccordés ; sorties des bancs non gardées (③) ; diagnostic et A/B d'un levier (⑩ ⑪) ; `ENTRY_RETRY_DAYS`
   et `NIGHTLY_ENTRIES` hors de « Seuils et limites » ; rapports générés absents pour la lecture de documents, la profondeur,
   l'agrandissement, le débruitage et le code.
7. ⏳ Une card RÉUSSIE sans aucune mesure tient encore la place de son modèle sans être dite (aucun cas en base) ; le rapport d'une
   nuit complétée garde dans `planned.minutes` la durée du premier plan (aucun lecteur).
8. ✅ **Cohere Transcribe 2.0 : route menée du 2026-12-28 au 2026-12-30, servi et mesuré** (ses décisions ouvertes sont plus bas). Elle proposait onze librairies dans un
   environnement neuf, « transformers_2 » : à NE PAS valider. Mesuré le 2026-12-29 (`INFRA_WSL_VS_WINDOWS`) : l'environnement
   existant « transformers » les porte, sept librairies suffisent, tout s'y importe. ⏳ Restent une vraie transcription de
   VibeVoice-ASR-HF avec ces versions (le seul modèle qui y tourne), la nouvelle proposition par la route, puis manifeste, backend et essai.
   Le 2026-12-29 après-midi, l'accord de Fabien pour remplacer les propositions est donné, la transcription refusée faute de place
   (17 Go demandés, 11,0 libres) alors que WAMA n'en déclarait que 0,5 : 19 moteurs sur 45 vidaient le cache de la carte AVANT que leurs
   cycles soient ramassés, et le worker gardait des poids déchargés (Parakeet : 2,4 Go sur 4,7, mesuré ; 0 après correction). ✅ Rendu au
   contrat commun, après tout déchargement (`backends/base._wrap_unload`) ; sert à la relance des workers.
   ✅ **La vraie transcription, faite le 2026-12-29** (VibeVoice-ASR, 301 s d'audio, versions neuves lues par-dessus l'environnement) : elle a
   d'abord échoué, transformers 5.27 allant chercher du code sur le Hub à chaque chargement (`USE_HUB_KERNELS`, `INFRA_WSL_VS_WINDOWS`).
   Interrupteur posé, 5.22.2 et 5.27.1 rendent le MÊME texte à tirage égal, quatre tirages sur quatre. Les onze propositions
   sont remplacées par les sept de « transformers » (n° 116, 119, 120, 123 à 126), en attente de Fabien.
   ⚠ **VibeVoice-ASR varie d'un passage à l'autre, dans les deux versions** : il ajoute un bruit aléatoire à son écoute, comme le modèle
   d'origine. Même fichier, quatre tirages : 7,1 %, 8,5 %, 9,2 % et **30,1 %** d'erreurs (190 mots perdus). Une seule mesure ne le note donc
   pas, et une card peut perdre un passage sans le dire. ⏳ À mesurer après la mise à jour : 5.27 sait transcrire SANS ce bruit
   (`get_audio_features(sample=False)`) ; comparer sur les huit enregistrements avant d'en faire le réglage du moteur.
   ✅ Environnement mis à jour le 2026-12-29 au soir (`INFRA_WSL_VS_WINDOWS`) ; la route a proposé seule le manifeste de Cohere. Relu
   contre la fiche : juste, sauf « texte de travail » en entrée facultative — il sert à caler un texte déjà écrit, un autre métier
   (`alignment`), et aurait ouvert sur chaque card du Transcriber une entrée que rien ne lit. Rôle précisé et relancé, la proposition n° 164
   ne le porte plus. À ne pas confondre avec la transcription attendue qu'on joint à une card (`reference_result`, le verbatim corrigé qui sert
   à la noter) : un mécanisme de l'app, qu'aucun modèle ne déclare (`app_registry.app_result_ports`, rappel de Fabien) ; il reste entier.
   ✅ Manifeste validé le 2026-12-29 à 19 h, la route écrit le backend. Dès qu'il est validé et servi, Cohere entre SEUL dans les évaluations de la
   nuit : dix-neuf lots de transcription l'attendent, environ une demi-heure (`measures.missing_cells`). ✅ Backend proposé à 20 h 17, relu en entier et joué tel quel sur la carte : 5 min en 5 à
   13 s (5,2 Go), 26 min en 13 s (9,3 Go), 4,05 Go tenus après chaque passage, temps des mots jusqu'à la dernière seconde. ⚠ La langue indiquée
   compte : un enregistrement anglais annoncé en français commence en français. ~~⏳ Restent : sa validation, puis l'essai par le Transcriber.~~
   ✅ Validé par Fabien et servi le 2026-12-29 à 21 h 30, puis joué par le Transcriber sur trois lots d'évaluation : le service « transformers »
   s'allume à la demande (moins de 2 min), 19 min d'audio en 35 s et 26 min en 4 min au premier chargement ; erreur par mot 24,9 % (réunion
   `012c`) et 66,7 % (`008a`). Le troisième, bilingue, perdait la moitié de ses mots : défaut de la découpe commune, pas du
   modèle, corrigé pour tous les moteurs (`TRANSCRIBER_CORRECTION §5quater`). ✅ Ses seize autres lots relancés et mesurés le
   2026-12-30 au matin : 19 sur 19, sans échec. À enregistrements et réglages égaux, erreur moyenne par mot :

   ⚠ *2026-12-31 : la colonne des réunions compte `008a`, écartée depuis de toute moyenne ; elle ne sert qu'à comparer ces lignes
   entre elles. Les chiffres qui font foi, sur trois réunions : §9bis, « Chiffres en service depuis ».*

   | moteur | 15 audios de plusieurs langues (FLEURS-CS) | 4 réunions en français (SUMM-RE) |
   |---|---|---|
   | **Cohere Transcribe 2.0** | 7,7 % | **35,6 %** |
   | Fluid Speech Pro | 7,2 % | 38,7 % |
   | Whisper | 7,2 % | 38,8 % |
   | Qwen3-ASR 1.7B | 7,4 % | 39,7 % |
   | Parakeet (rejoué le 2026-12-30, passages de 10 s) | 8,0 % | 43,9 % |
   | Canary 1B v2 | 8,6 % | 44,9 % |
   | Qwen3-ASR 0.6B | 9,5 % | 41,2 % |
   | VibeVoice-ASR-HF | 11,6 % | 62,8 % |

   Un enregistrement lui coûte sa moyenne : `seed53` (34,2 %, contre 4,2 % chez Fluid Speech Pro et 5,0 % chez Parakeet) contient du russe, hors de ses quatorze
   langues ; il l'écrit en lettres latines ou japonaises, sans le dire. Sans lui, 5,8 %. Pour un audio où passe une langue qu'il
   n'a pas, prendre un autre moteur.
   ✅ Ces seize lots avaient échoué AVANT que son moteur soit servi, et attendaient sept jours : « aucun backend ne sert ce modèle »
   passait pour un échec du modèle. Il se reprend désormais une fois, une heure après (`process_supervision.UNSETTLED`).
   ✅ Rejoué après la correction : 5,3 % au lieu de 50,8 sur l'audio bilingue ; mode propre servi (6 hésitations au lieu de 43 sur `012c`),
   et le verbatim revient mot pour mot ensuite. Relecture à neuf du 2026-12-30, ce qui valait pour tous est corrigé au commun : langue et
   temps qu'un moteur ne dit pas, espaces en chinois et japonais, mémoire du service d'un environnement (une card relancée avec un autre
   modèle y gardait l'ANCIEN, `environment_runner.glue_handler`, `glue.forget`). ✅ Sa borne de durée, close le 2026-12-31 sans relancer
   son rôle : WAMA la MESURE (§9bis, « La longueur des passages se mesure toute seule »). Il en ressort 2 min au lieu de 30, et la mémoire
   qu'un passage prend en plus du chargement est réservée avec lui (un bloc de 26 min prenait 9,2 Go, 4 seulement étaient réservés). ⏳ Sans effet aujourd'hui, au manifeste : le motif `*.safetensors`
   désigne d'abord `fp8_scales.safetensors`. ⏳ Le contrôle d'un backend proposé ne suit pas une méthode qui délègue sa lecture
   (`declared_unread`), ni un modèle rangé dans un dictionnaire (`_reload_refusal`).
   ⏳ Trois restes propres à son moteur, lus et jamais vus en service, à reprendre si son rôle est relancé : torchaudio, dont son
   alignement a besoin, manque à `REQUIRED_PACKAGES` (l'environnement « transformers » le porte déjà) ; une langue imposée hors de ses
   quatorze part telle quelle au modèle, sans refus dit ; dans un long bloc, un morceau que l'alignement ne sait pas dater laisse
   l'enregistrement ENTIER sans heures (un seul segment), au lieu de ce morceau-là.
- ✅ **La carte occupée n'est pas un échec du modèle** (2026-12-28, Fabien : *« Pourquoi 7 jours avant la reprise ? Pourquoi ne
  pas les faire passer dès que le GPU est disponible sans changer son niveau de priorité »*). Relevé : 16 cards de VibeVoice-ASR-HF
  refusées pour de bon à 14:07 (15,5 Go demandés, 10,5 « au mieux ») alors qu'à 15:00 la carte en rendait 22,0 ; puis des cards de
  2,5 Go en attente derrière 21 Go de modèles que plus rien n'employait. Deux causes : le worker GPU gardait 13,4 Go de mémoire vide
  depuis des tâches RÉUSSIES (seul un échec la rendait), et aucun modèle d'un worker ne partait jamais de lui-même.
  1. *La place se fait* : chaque process GPU rend sa mémoire vide à sa fin ; avant d'attendre, les modèles inutilisés partent un par un
     (`resource_governor.make_room`, `ROADMAP`, gouverneur, cas (b)). La voix gardée chaude et un modèle en service restent.
  2. *Un refus se confirme* : plus que la carte entière, aussitôt ; sinon cinq minutes de constat, douze heures pour une mesure, que
     personne n'attend (`task_skeleton._never_fits`). Le message ne dit plus « jamais » de ce qui tient sur la carte.
  3. *Les 7 jours ne valent que pour un échec du MODÈLE* (`model_evaluation.held_by_the_machine`) : place refusée, panne passagère, la
     mesure est due aussitôt, au même palier bas ; coupée avec son worker ou mémoire épuisée, l'écrit ne dit pas à qui la faute : une
     reprise, puis le délai. La fin de passe d'un lot relance aussi ces cards (`batch_plan.retake_failures`).
  4. Un passage de banc attend sa place comme une card (`task_skeleton.wait_for_the_card`), jusqu'à l'échéance de sa nuit ; si la
     carte ne pouvait toujours pas la faire, il le dit et reste dû.
     Avant de prendre la carte, une mesure laisse passer tout traitement d'une personne qui attend dans la file, et laisse un essai à la
     card qui attend la place de son modèle (`task_skeleton._turn_to_give`) : la file seule ne suffit pas (l'imager, le composer et
     l'avatarizer sont au même palier, un message différé ne relit pas les paliers). La place libérée juste après cet essai peut
     encore aller à la mesure ; depuis le 2026-12-29 elle la rend au plus tard dix minutes après (point 9).
  Gardes : `tests_vram_wait`, `tests_vram_governance`, `tests_measures`, `tests_supervision`, `tests_task_skeleton_contract`.
  5. *Mémoire épuisée EN PLEIN calcul* derrière d'autres modèles : le besoin annoncé était trop court (12,5 Go refusés à une longue
     transcription qui en annonçait 2,5). La tâche repart une fois en demandant aussi la place qui a manqué
     (`task_skeleton._retry_with_room`) ; le second échec est celui du calcul.
  6. *Dû n'est pas parti* (même jour, vu en service après la relance : 21 mesures dues, aucune en file). Seules la campagne de nuit,
     l'installation et le geste « Mesurer » posent une entrée. Ce que la machine a empêché se reprend désormais aussi le jour, une heure
     après l'empêchement (`model_evaluation.resume_held`, battement `resume-held-measures`, toutes les 30 min) ; un modèle neuf et un échec du
     modèle gardent leur place à la nuit.
  Mesuré en lecture seule sur les échecs écrits : 21 deviennent dus sans délai (16 VibeVoice-ASR-HF, 4 Fluid Speech, 1 LinTO), 19 non
  (Cohere Transcribe 2.0, qu'aucun moteur ne sert).
  7. *Une durée à 0 n'est pas « court »* (même jour, vu à la reprise des mesures) : les cards des lots, nées d'un import ou d'un double,
     portaient 0 s, et le découpage du Transcriber prenait 0 pour un audio court. Cinq passes ont manqué de mémoire (26 min d'un bloc,
     22,8 Go demandés). La durée se lit désormais en tête de tâche (`source_ingest._learn_missing_duration`, champ déclaré `duration_field`),
     un double garde la sienne, et les deux découpages la lisent du fichier si elle manque. Gardes : `tests_source_ingest`, `tests_editor`.
     ✅ `decision:notes-sans-decoupage` (accord de Fabien et mesures refaites, 2026-12-29) : 49 notes RÉUSSIES depuis le 20/12 ont été prises d'un seul bloc au-delà de la borne du moteur
     (Qwen3-ASR 0.6B 19, Parakeet 15, Kyutai 8, LinTO 7, dont deux textes vides) ; elles sous-notent ces moteurs. Les remesurer remplace
     des notes en base : accord de Fabien. Whisper et FrWhisper, sans borne, ne sont pas touchés.
     Refaites, taux d'erreur de mots moyen avant → après : Qwen3-ASR 0.6B 0,857 → 0,359 ; Parakeet 0,810 → 0,317 ; LinTO 0,611 → 0,527
     (cinq notes ; ses deux textes vides ont maintenant 0,883 et 0,892) ; Kyutai 0,557 → 0,558, donc rien ne change pour lui.
  8. *Un modèle à moitié chargé se rend* (même jour) : VibeVoice s'est chargé pendant qu'un autre modèle prenait la carte (15 min de
     chargement, 11 Go sur 15,5, le reste sur le processeur). L'enveloppe commune des chargements le rend désormais et la tâche attend sa
     place (`common/backends/base._spilled_gb`), sauf s'il est plus grand que la carte ; son empreinte ne s'apprend plus trop petite.
     Garde : `tests_vram_ledger`. ⚠ Limite : seul un modèle réparti par `device_map` se voit ; un moteur qui déborde autrement, non.
     **Relu à neuf le soir même, corrigé** : sa mémoire n'était pas rendue (un modèle réparti forme des cycles, et le squelette vidait le
     cache du worker, pas celui du service de l'environnement où il tourne : `environment_runner.glue_handler` le fait désormais) ; il
     attendait la même place, trop courte de ce que `device_map="auto"` laisse de côté (10 % du libre et une couche), donc pouvait se
     recharger à moitié soixante fois : le lancement retient la place qui a manqué (`ServiceNotReady.room_gb`), une fois par process.
  9. *Une mesure en échec se reprend quand on la demande* (même jour) : « Mesurer » (bouton, outil `measure_model`, `measure_models
     --enroll`) refusait sept jours une mesure en échec, sa cause corrigée ou non. Une demande explicite la rejoue sur sa card
     (`model_evaluation.enroll`, `retry`) ; une entrée en file, jamais. Un modèle local en délai, lui, ne se reprend plus de lui-même
     qu'une fois (il rejouait son banc toutes les heures sans borne). ⏳ Une mesure reprise de jour part sans échéance : commencée, elle
     garde la carte jusqu'à sa fin, même si une personne arrive juste après.
     ✅ *Refermé le 2026-12-29* pour les bancs qui savent s'arrêter (`bench.STOPS_AT_DEADLINE` : lecture de pages, traduction, code) :
     entre deux éléments, le passage demande si une personne attend (`task_skeleton.TurnToGive`, toutes les 20 s au plus), s'arrête
     comme à l'échéance de sa nuit, se remet en file derrière elle et reprend où il en était. Une card qui attend la PLACE de son modèle
     a eu son essai avant lui : elle en a un autre après dix minutes. Les autres bancs, courts ou sans réponse gardée, vont à leur fin.
  10. *Seconde relecture à neuf* (même soir), corrigée : la place retenue après un chargement à moitié ne dépasse plus ce que la carte peut
     faire (`task_skeleton._fits_with`) ; cette attente ne s'écrit plus comme une erreur sur la card, et ne compte plus contre un backend
     à l'essai (`backend_proposals._load_refusal`). Relevé ce soir-là, ✅ corrigé le 2026-12-29 :
     - *un refus se constate de suite* : trois relevés au moins, sans trou de plus de la moitié du temps demandé (30 min au moins) ;
       sinon le constat recommence (`task_skeleton._still_refused`, une règle pour une card et pour un banc) ;
     - *« faire de la place » n'a plus qu'une règle* : `MemoryManager.ensure_free_vram` et `reessayer_apres_liberation` passent par
       `resource_governor.make_room` (les autres process compris, jamais une voix gardée chaude) ; tout décharger dans ce process reste
       le dernier recours d'un calcul refusé.
     Pas un défaut : le modèle « auto » se tire avant que la durée manquante d'une card soit lue, et aucun tirage ne lit cette durée.
     Gardes : `tests_vram_wait`, `tests_vram_ledger`, `tests_measures`.

---

## Voir aussi
- `docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F4b` — le plan acté de la
  qualification nocturne comparative (source de ce document, non recopiée)
- `docs/construction/suivi/ROADMAP.md §16.5` (garde-fous), `§16.7` (ordre, `RunOutcome`),
  `§16.2 « llmfit »` (ce qui a été retenu et retiré de l'outil tiers)
- `docs/construction/ia/WAMA_LLM.md` — les leviers (skills, contrats, RAG, routage) et l'état
  mesuré de la chaîne de prompt ; `§5` ligne 12 pour le QC mort
- `docs/construction/ia/WAMA_MEMORY.md §7bis` — captation des gestes (`RunOutcome`)
- `docs/construction/ia/WAMA_APPRENTISSAGE.md` — déclarer / déclencher / réingérer, A2-A4, simulateur
- `wama/transcriber/TRANSCRIBER_CORRECTION.md §8` — divergence, profils, protocole de calibration
- `wama/model_manager/PROSPECTION_PIPELINE.md` — les bancs tiers et leurs verdicts de source

## Journal
- **2026-09-16** — création (demande de Fabien du 15/09). Contenu : vocabulaire, catalogue des dix
  méthodes avec état au code, matrice tâche × méthode, les deux consommateurs et la voie
  finetuning, chaîne en douze chaînons, contraintes, neuf décisions, six paliers. Rien d'implémenté.
  L'« idée 3 » du 14/09 (rubrique LLM par rôle) est retirée comme chantier et absorbée dans M3.
- **2026-11-12** — Q10 : avis complémentaire et décisions de Fabien (§0, « AVIS DU 2026-11-12 »),
  M8 (étoiles lues comme des duels), M9 (répétabilité et reproductibilité, courbe par modèle),
  question des modes musique / paysages sonores, intention de publier les évaluations
  (`WAMA_VISION_COMPLET §10.4`, `ROADMAP §30`). Rien d'implémenté.
- **2026-11-18** — le texte confronté à son audio (proposition de Fabien, sous M4) : bouton
  « Écouter » de l'aperçu commun ✅ ; mesure par alignement forcé / phonèmes de l'original ⏳ —
  la comparaison à un audio synthétisé est écartée, avec sa raison.
- **2026-11-18 (soir)** — §10, le système de mesure de WAMA (recadrage de Fabien : un outil de mesure
  STANDARD, adopté app par app dans les trois mondes, déclaré au manifeste, planifié par l'existant,
  borné par la charge ; le tirage inchangé tant que la mesure n'est pas éprouvée) : inventaire de
  tout ce qui mesure déjà, déclarations, planifieurs et campagnes, cible, avis du concile, sept
  questions. Rien d'implémenté.
- **2026-11-19** — §10.8, décision de Fabien : le PRODUCTEUR (modèle, fonction, process) porte sa
  capacité de mesure, l'app en fait l'union, son manifeste n'en porte rien. Vérifié au code : le port
  de référence est une capacité d'app (à dériver) ; `EvaluationSpec` redéclare le pipeline ; la
  révision garde les passes répétées. §10.9 : concile relancé sur le §10 complet, avis confronté.
  Rien d'implémenté.
- **2026-11-26** — §10.11 : ce qui est déjà consigné sur un catalogue des jeux de test et des
  mesures (vision §10.3, `ROADMAP` H2.5, manifestes `dataset`, `INDICATOR` du catalogue des
  fonctions) ; le domicile « catalogue OU registre » était une fausse alternative. Décision de
  Fabien : la mesure d'une card supprimée continue de compter, rattachée à son modèle — vérifié au
  code, c'est déjà le cas. Citations de §10.8 recalées. Rien d'implémenté.
- **2026-12-19** — §10.13 : inventaire corrigé de ce qui mesure (lots d'évaluation, banc, ETA) ;
  décisions de Fabien (mesures par TÂCHE, trois axes tâche / nature / usage, entrée d'un modèle
  installé dans les lots existants, trois déclencheurs, ETA comme sortie de la mesure, retrait des
  dominés, LLM par la même route) ; plan M1-M9.
- **2026-12-27** — §10.14 : cartographie de l'ensemble (demande de Fabien) ; sept défauts corrigés, dont quatre par
  lesquels une mesure se perdait sans être dite ; restes ordonnés, deux décisions ouvertes.
- **2026-12-28** — §10.14 : une mesure s'arrête à l'échéance de la nuit, et se nomme dans la file ; anglais → français
  mesuré chez Albert (gpt-oss-120b 71,69 ; Ministral-3-8b 66,81, chrF de la paire) ; rapport de traduction par étendue.
