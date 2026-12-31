# Transcriber — Couche de correction manuelle assistée par IA (spec, 2026-06)

> Discussion en cours (à finaliser avant implémentation). Inspiré de **Whispurge**
> (éditeur de transcriptions Whisper) et **Sonal** (analyse qualitative SHS), avec une
> couche d'**IA de guidage** en plus. Contexte : labo Lescot (SHS, Univ. Gustave Eiffel).

## 1. Objectif

En sortie de transcription auto + vérification de cohérence, offrir à l'utilisateur un
**éditeur de correction manuelle** : lecteur audio + **forme d'onde**, navigation aisée,
**texte synchronisé** à l'audio, et **guidage IA** (heatmap de cohérence/erreurs sous
l'onde, façon diagramme de proximité du cam_analyzer) + options de nettoyage.

## 2. À reprendre des outils existants

- **Whispurge** (web mono-fichier) : synchro auto (surlignage du segment courant via
  `currentTime`), clic segment → seek, édition inline, **split/merge/compact**, locuteurs
  au clavier, vitesse ±, raccourcis (Espace, ↑↓…), export **.docx/.rtr(Sonal)/.Purge**.
  ❌ pas de forme d'onde, ❌ pas d'IA, ❌ pas de suppression silences/hésitations.
- **Sonal** : codage/annotation par marqueurs colorés, gestion locuteurs, pseudonymisation,
  métadonnées, filtrage/export. (Inspiration pour l'analyse qualitative SHS.)

## 3. Acquis dans Transcriber (à exploiter)

- Segments `start/end/speaker_id/text/confidence/words` ; **timestamps mot-à-mot** activés
  (faster-whisper `word_timestamps`, `words` désormais conservés dans `segments_json`).
- **Confiance par segment ET par mot** (Whisper : `avg_logprob` + `word.probability`).
- Cohérence LLM **globale** (score/notes/suggestion) — à étendre **par-segment**.
- **Composant commun forme d'onde** : `common/js/wama-audio-player.js` + `_audio_waveform.html`
  (Canvas, seek, lecture exclusive, zéro dépendance) → à **étendre** (marqueurs segments +
  bande heatmap + API sync/seek).
- Diarisation **pyannote** (backend-agnostique).

## 4. Décisions prises

- **Surface = page dédiée** `/transcriber/edit/<id>/` (pas overlay) : plein écran,
  URL bookmarkable, « revenir à son travail ». L'overlay reste pour le coup d'œil (preview).
  Depuis le 2026-10-21, cette page est une **SURFACE déclarée** (`transcriber/surfaces.py`, servie
  à `/common/surface/transcriber/correct/<id>/` ; l'ancienne adresse y redirige), composée de
  briques universelles — voir §7, 2f.
- **Persistance** : original ASR **immuable** ; version corrigée stockée à part
  (`corrected_segments_json` + statut `correction: none/draft/done`) → compare/revert,
  l'IA référence l'original ; **auto-save débounce** pendant l'édition.
- **Guidage non destructif** (au moins au début) : suggestions accept/reject, rien n'est
  altéré sans validation. Slider **Fidèle ↔ Épuré** + options *silences / hésitations
  (euh, hum…) / redondances*.
- **Heatmap** : **cohérence seule d'abord**, **confiance ajoutée ensuite**. Vert/orange/rouge
  sous la forme d'onde ; clic zone → saut + note IA.
- **Cohérence par-segment = 1 SEUL appel LLM** (liste `{segment, sévérité, note}`),
  exécutée **à la demande** (ouverture de l'éditeur), pour ne pas ralentir la transcription.

🔄 **État au 2026-10-31** : le pipeline est ✅ depuis le 2026-10-03 (`function_specs.PIPELINE =
register_app_pipeline(...)`, `function_specs.py:203` — level, denoise, transcribe, import, align,
diarize, summarize, coherence : chaque étape se relance seule, `STALE` compris) ; ⏳ reste la
**correction comme process** périmé par l'ASR (aucun `ProcessSpec('correct', …)`,
`function_specs.py:212-248`), et le rebasage ci-dessous.

⏳ **Ajout 2026-09-16 (Fabien) — ce que le modèle PIPELINE apportera ici, et ce qu'il n'apportera
pas.** Le transcriber porte déjà le bon socle : ASR immuable + correction à part, donc relancer la
transcription **ne détruit pas** la correction (`transcriber/views.py:50-60`). Ce qui manque est le
NOM de l'état intermédiaire : quand une nouvelle génération existe, l'éditeur ne propose que
« charger la dernière transcription (cela remplacera votre correction) » (`transcriber/views.py:653-663` à
l'époque ; le geste vit depuis dans la brique commune `wama/common/static/common/js/surfaces/brick-segment-list.js:331`,
option `latest` déclarée `transcriber/surfaces.py:79`, `:92` — noté le 2026-10-31 ;
`templates/transcriber/edit.html:232-236` (supprimé le 2026-10-21, R166)) — garder une correction périmée, ou la perdre.
Avec le modèle du 15/09 (`WAMA_APP_GENERATION_ROUTE.md §10.6`), la correction devient un **process**
dont l'amont est l'ASR : relancer l'ASR la marque **`STALE`** (« ta correction ne correspond plus à
cette transcription »), sans rien écraser — conforme au « guidage non destructif » ci-dessus — et
chaque étape (diarisation, résumé, cohérence) se relance seule au lieu de tout refaire.
⚠ **Ce que `STALE` ne règle PAS** : reporter les corrections déjà faites sur la nouvelle génération
(fusion/rebasage). C'est un chantier PROPRE au transcriber, non engagé, à décider séparément
(aligner les segments par temps/texte, rejouer les corrections, signaler les conflits).
🔄 **Amorcé le 2026-12-10, pour la DÉCOUPE seule (demande de Fabien, lot #358)** :
- **le geste « Découpe d'origine »** (`WamaSegments.restoreCut`, liste des segments) redécoupe la
  correction comme la sortie du moteur. Un segment est coupé aux frontières des segments du moteur
  qu'il couvre, et les mots sont placés par un alignement au fil du texte. Le texte, les locuteurs,
  les segments revus et les coupes faites à la main sont gardés ;
- **⧉ « Dupliquer » ne copie plus la correction** (`views.py`, `reset_on_duplicate`). C'était la
  cause vécue : la card #172 avait été compactée, sans aucun mot changé, et trois doubles du lot
  #358 avaient repris cette correction. Une fois relancés, ils ouvraient l'éditeur sur elle, et
  non sur leur propre transcription. Le titre, la date et les noms des locuteurs, eux, suivent la
  copie ;
- ⏳ **reste à faire** : reporter les corrections de TEXTE sur une nouvelle génération.

## 5. ASR — défaut & modèles (clarifié)

- **Défaut basculé sur Whisper** `large-v3` (faster-whisper) — *fait* : le repli
  statique suit l'ordre de déclaration des modèles (`TRANSCRIBER_MODELS`, Whisper d'abord ; une
  liste `BACKEND_PRIORITY` de noms jusqu'au 2026-12-03). L'ancien défaut VibeVoice était un **artefact
  d'ordre d'implémentation** (placé devant pour sa diarisation native, redondante avec
  pyannote ; 16 GB vs 10 GB ; qualité jugée moindre).
- **word_timestamps** : *fait* (capture des `words`).
- **VibeVoice** : option (diarisation native).
- **Qwen3-ASR** : ✅ **en service depuis le 2026-09-28** (intérêt = context biasing / hotwords ;
  banc FR 5,68 % contre 6,24 % pour Whisper large-v3). Le « cassé (compat) » d'avant venait de
  DEUX causes : l'architecture `qwen3_asr` est fournie par le runtime officiel `qwen-asr` (pas par
  transformers), et le backend appelait une API de style Whisper que ce modèle n'a pas. Runtime
  installé en `--no-deps` (`PIP_NO_DEPS`, son pin `accelerate==1.12.0` est inutile au code) avec UN
  patch (`apply_patches.py` n°7 : `import nagisa` paresseux) ; poids chargés par CHEMIN
  (`hf_weights.poids_locaux`, le runtime ne passe pas `cache_dir` à son processeur) ; segments de
  30 s par le découpage commun (`max_audio_seconds`), heure au mot = alignement acoustique.
  **Éprouvé de bout en bout PAR L'ASSISTANT** (qwen3.8, conversation n° 17) : diagnostic →
  `install_model` → `add_to_transcriber` → `start_transcriber` → lecture ; item 737,
  `used_backend=qwen_asr`, `model_key=transcriber:qwen3-asr-1.7b`, texte exact. L'essai a fait
  tomber TROIS trous de chaîne, corrigés : ① la découverte du transcriber ne déclarait pas
  `install_dir` (`install_model` → « no_install_location ») ; ② un nom de modèle du catalogue
  passé comme moteur retombait EN SILENCE sur Whisper (`get_backend` le traduit désormais) ;
  ③ la porte des outils ne connaissait que « auto » — les moteurs arrivent par le navigateur ;
  l'app DÉCLARE maintenant leur domaine serveur (`Param.options_domain`, lu par
  `param_schema.choice_values` pour la porte ET l'annonce à l'assistant). ⚠ **Retiré le
  2026-10-07** (REMOVAL_LEDGER R108) : le select n'a plus de `choices` préfixe, la porte ne refuse
  donc rien ; règle unique de toutes les apps, l'assistant découvre par `list_ai_models`.
- **NVIDIA NeMo — Canary 1B v2 et Parakeet TDT 0.6B v3** : ✅ **en service depuis le 2026-09-28**,
  les deux meilleurs du banc FR ouvert (4,79 % / 5,38 %), poids installés depuis septembre sans
  moteur. Backend commun `NemoASRBackend` (`ENGINE='nemo'`, deux modèles déclarés dans
  `SUPPORTED_MODELS` avec leur langue exigée et leur passe maximale — trois depuis le 2026-10-01,
  LinTO compris, `nemo_asr_backend.py:55-67`) ; runtime `nemo_toolkit==3.0.0`
  en `--no-deps` avec ses 28 dépendances NOUVELLES listées (ses pins rétrogradaient lightning,
  protobuf, fsspec) + patch venv n°8 ; **heure au MOT native** (22 mots datés sur l'extrait d'essai).
  Même essai par l'assistant (items 738 canary, 739 parakeet) : texte exact, `used_backend=nemo`,
  bonne clé de modèle. Deux défauts trouvés en chemin, corrigés : ④ le worker appelait
  `backend.load()` SANS dire quel modèle — un moteur à plusieurs modèles chargeait son défaut
  (`TranscriberBackendManager.model_for_request`), et il annonçait « indisponible — repli » pour un
  modèle servi par son propre moteur (`honours`) ; ⑤ **Canary a TRADUIT au lieu de transcrire** : le
  transcriber ne connaît pas la langue d'un élément avant de le transcrire, et le repli sur la langue
  du site (`LANGUAGE_CODE = 'en-us'`) a sorti un extrait français EN ANGLAIS. La langue est désormais
  ENTENDUE (brique `common/utils/spoken_language.py`, faster-whisper `tiny` sur CPU — *depuis le
  2026-11-02 une ligne du catalogue à lui, `huggingface:Systran/faster-whisper-tiny`, installée par
  la route et demandée par la sonde avant d'écouter, R211 ; il se tirait au premier usage*)
  et une langue que le moteur ne transcrit pas est REFUSÉE, jamais traduite.
  ⚠ Constat sur l'assistant (qwen3.8) : il atteint la limite d'itérations d'outils en suivant une
  tâche longue (sa réponse finit par un appel d'outil écrit en texte), et il a INVENTÉ une cause
  (« les poids ne sont pas encore en cache ») à une lenteur qui venait de l'import de NeMo à froid.
- **À évaluer plus tard** (perf vs gain) : **WhisperX** (alignement mot wav2vec2 + pyannote,
  idéal éditeur), **IBM Granite Speech** (FR). Variante rapide : **large-v3-turbo**.
  ⚠ *Corrigé le 2026-09-29* : **NVIDIA Canary-Qwen-2.5B est ANGLAIS SEUL** (`language=['en']`,
  vérifié à l'API HF) — il ne sert pas le français, retiré de cette liste.
- **Veille du 2026-09-29** (recherche web + vérification à l'API HF ; classement français de
  l'Open ASR Leaderboard déjà lu par WAMA, `load_open_asr`). Candidats OUVERTS vérifiés, par
  priorité d'évaluation dans les lots SUMM-RE / FLEURS-CS (`WAMA_QUALITE §9bis`) :
  1. **`linagora/linto_stt_fr_fastconformer_pc`** (CC-BY-4.0, 0,9 Go, NeMo) — seul entraîné sur
     des réunions françaises ; SUMM-RE annoncé 19,8 % par son producteur, mais sur des segments
     > 4 s : à remesurer à NOTRE protocole.
  2. **Axe verbatim** : **`aihpi/FrWhisper`** (Whisper large-v3 affiné pour garder « euh »,
     répétitions ; **CC-BY-NC-SA**) ; `nyralabs/CrisperWhisper2.0_large` (licence non commerciale)
     ⚠ sa fiche ne déclare que **en, de** — le français n'est affirmé que par une page
     commerciale, non vérifié.
  3. **Code-switching** : **`mistralai/Voxtral-Mini-3B-2507`** (Apache-2.0, ~9,5 Go, langue
     détectée, FLEURS-FR 4,87 annoncé) et **`kyutai/stt-1b-en_fr-trfs`** (CC-BY-4.0, fr/en en flux).
  4. **Diarisation** : `pyannote/speaker-diarization-community-1` (CC-BY-4.0, accès sur
     acceptation, successeur direct de notre 3.1) et `nvidia/Nemotron-3-Diarization` (OpenMDW,
     NeMo) — à comparer par cpWER sur SUMM-RE.
  5. Meilleurs chiffres français ouverts annoncés « hors de notre venv ». **Blocages RÉELS
     mesurés le 2026-09-29** (code et config des dépôts confrontés à transformers 4.57.6 /
     torch 2.9.1, rien installé) — la règle « transformers ≥ 5 » d'une fiche ne dit pas ce qui
     casse vraiment, comme pour Qwen3-ASR :
     - **`HojoAI/Hojo-ASR-Multi-V1`** (paquet `hojo-asr` 0.1.3) : demande transformers < 5 (≥ 4.57.3
       → le nôtre convient) ; les 3 classes Qwen3-Omni qu'il importe existent ; toutes ses
       dépendances sont installées ; aucun appel propre à une version de torch/accelerate. Ses
       épinglages `torch<2.6` et `accelerate==1.12.0` sont de PRUDENCE → **`--no-deps`, rien d'autre
       à changer**.
     - **`ibm-granite/granite-speech-4.1-2b`** (autorégressif) : classe NATIVE présente en 4.57.6 →
       **aucun blocage**.
     - **`…-4.1-2b-nar`** (code distant) : 5 symboles absents de 4.57 — `PreTrainedConfig` (nom v5
       de `PretrainedConfig`), `use_kernel_func_from_hub` / `use_kernelized_func` (décorateurs
       d'optimisation), `create_bidirectional_mask`, `maybe_autocast` → **petite couche de
       compatibilité au chargement, probable**.
     - **`…-4.1-2b-plus`** et **`mistralai/Voxtral-Mini-4B-Realtime-2602`** : classe présente
       SEULEMENT dans transformers 5, sans code livré → il faudrait recopier le modèle depuis
       transformers 5 : **lourd**.
     - **`CohereLabs/cohere-transcribe-03-2026`** : accès restreint — le compte HF doit accepter
       les conditions avant même de lire son code.
  - **Installés le 2026-09-29 PAR L'ASSISTANT** (Albert, domaine dev, fil
    `eval-asr-installation-2026-09-29` ; `search_models` → proposition → `install_model`) :
    **LinTO FR** (0,85 Go), **FrWhisper** (5,8 Go), **Kyutai STT fr/en** (2,5 Go), rangés sous
    `AI-models/models/speech/<nom>/`. ⚠ Poids seulement : aucun moteur ne les charge encore.
    → **moteurs livrés depuis** (noté le 2026-10-31) : LinTO dans `NemoASRBackend`
    (`wama/common/backends/nemo_asr_backend.py:55-67`, 2026-10-01), `FrWhisperBackend`
    (`frwhisper_backend.py:51`), `KyutaiSttBackend` (`stt_1b_en_fr_trfs_backend.py:50`).
    Non installés : `pyannote/speaker-diarization-community-1` (proposé ; accès restreint → la
    garde disque refuse faute de taille lisible, et le téléchargement exige d'avoir accepté ses
    conditions sur HF) ; `Voxtral-Mini-3B-2507` (aucune tâche déclarée sur HF) et
    `Nemotron-3-Diarization` (tâche `voice-activity-detection`) **écartés par la prospection**,
    qui n'invente pas de catégorie d'installation pour une tâche hors `HF_TASKS` — règle voulue,
    mais l'écart est MUET (`skipped: 2`, aucune raison rendue).
    ⚠ **Constats sur la chaîne** : l'assistant sur Albert (gpt-oss-120b) ne traite qu'UN modèle
    par tour (une recherche, une installation) puis « attend les résultats » qu'il vient pourtant
    d'obtenir — la limite du moteur (5 outils par tour) n'est pas en cause ; il réécorche des noms
    (`aihpi` → `ahip`, `aihipi`), refait des recherches déjà faites, et finit parfois sur un appel
    d'outil écrit en texte. Albert plafonne à **10 requêtes par minute** (429 au-delà).
  - ⚠⚠ **Ce qui précède n'est que la MOITIÉ de la chaîne** (relevé par Fabien le 30/09) :
    l'intégration d'un modèle se poursuit par le rôle `model` (manifeste) → **Valider** → le rôle
    `backend` (marche B2, `wama-dev-ai/prompts/backend.txt`) → **Valider** (`PROSPECTION_PIPELINE
    §Session du 2026-09-29`). Jouée PAR L'ASSISTANT pour la 1ʳᵉ fois le 30/09, elle a buté sur
    deux défauts : ① `assistant_engine._parse_tool_call` ne reconnaissait pas un appel à
    arguments IMBRIQUÉS — `dev_run_role(args={…})` revenait comme du texte, la chaîne n'avait donc
    jamais pu être jouée par l'assistant (corrigé, `5705795d`) ; ② le serveur MCP « wama-dev »
    datait du 26/09 et ignorait le rôle `backend` : `start_wama_prod.sh:465` ne le lance que s'il
    n'en tourne aucun, donc **une relance de WAMA ne le recharge jamais** (relancé à la main ; le
    script reste à corriger). Résultat : rôle `model` sur LinTO FR → manifeste VALIDE, en attente
    au model manager, mais **moteur proposé `transformers`** alors que la classe du dépôt
    (`ParakeetForRNNT`) n'existe qu'à partir de transformers 5.17 ; le dépôt porte aussi un
    `.nemo` que NeMo 3.0 charge (famille de Parakeet) — le rôle n'a pas confronté la classe à la
    version installée. « Valider » ne corrige rien (il comble les vides) : à rejeter tel quel.
- **Tâche d'item et résidence du modèle** (2026-09-25) : la transcription passe par le squelette
  commun `run_item_task` (statuts, durée max — 180 min jusqu'au 2026-12-23, CALCULÉE depuis sur le
  travail prévu de chaque étape, `PROFILES_PERMISSIONS §3` —, notifications, signal d'exécution) et le
  moteur ASR **reste chargé** après une card — la libération relève du gouverneur commun, pas de
  l'app (un lot sur un même moteur ne recharge plus Whisper, 12-16 s mesurées par card).

## 5bis. Filtre de parole (VAD) — `vad_mode` auto / actif / désactivé (2026-09-25)

faster-whisper applique par défaut le VAD **Silero** avant de transcrire. Son rôle : **sauter
les silences** (moins de texte inventé dans les longs blancs, plus rapide) — pas, en soi,
écarter les voix extérieures. Mais il juge « non-parole » une parole **lointaine** ou étouffée.
**Mesuré** sur deux entretiens (lots #442/#443) : enregistrement proche, le VAD garde 91-99 % de
l'audio pour 74-76 % d'actif à l'énergie ; champ lointain, **17-58 %** pour 66-79 % d'actif, et
Whisper y rendait **113 mots au lieu de 411** sur 3 minutes (≈ 372 dans la référence). Un
nivellement du signal n'y a rien changé : c'est le filtre qu'il faut lever, pas le niveau.
*(Ce nivellement était un prototype jamais commité. RÉINTÉGRÉ le 2026-09-29 — décision de Fabien —
en réglage optionnel `level_speech`, coupé par défaut, brique `common/utils/speech_leveling.py`
appliquée après le débruitage ; sa mesure contre une référence se fait dans les lots SUMM-RE et
FLEURS-CS, `WAMA_QUALITE §9bis`. Le constat du 25/09 reposait sur des nombres de mots, pas sur
une erreur mesurée.)*

- **Réglage de card et de lot** `vad_mode` (schéma `params.py`, pas dans le volet global : un
  dépôt prend « auto »). Le reçoivent les moteurs qui DÉCLARENT `supports_vad_filter` — Whisper
  (natif) et, depuis le 2026-10-01, Albert (même VAD Silero appliqué avant l'envoi, temps replacés
  sur l'audio d'origine) ; jusque-là le worker ne le passait qu'au moteur NOMMÉ `whisper`. Les
  autres moteurs ne reçoivent pas l'argument.
- **auto** : la brique commune `wama/common/utils/speech_activity.py` sonde 3 fenêtres de 2 min
  (quelques secondes de CPU) et compare le VAD à l'énergie ; s'il garde moins de **0,6×** l'actif,
  la card est transcrite **sans filtre** et la console le dit (chiffres compris). Une sonde qui
  échoue garde le filtre — le comportement d'avant. ⚠ Seuil calé sur **deux** enregistrements
  (0,43 contre ≥ 1,2) : large marge, mais pas une calibration. **Rejoué le 2026-09-26 par le code
  livré** (ses propres fenêtres, 20 s de CPU pour 142 min) : 0,354/0,697 = **0,51** → rejette ;
  0,969/0,758 → garde. La marge côté champ lointain est donc plus MINCE qu'au calage (0,51 contre
  0,6) : un 3ᵉ enregistrement en champ lointain dira si le seuil tient.
- **Désactivé** garde tout : c'est le choix d'un **entretien** où chaque mot compte, au risque de
  texte inventé dans les silences. `vad_mode` est un réglage de configuration pour l'évaluation
  (`config_params`) : deux cards qui ne diffèrent que par lui se comparent.
- ⏳ Le choix par défaut selon l'usage relève des **profils** (§8.4) : un profil entretien
  fixerait « auto » ou « désactivé », un profil sous-titrage pourrait garder le filtre.

## 5quater. Plusieurs langues dans un même audio — `language_mode` auto / une seule / plusieurs (2026-09-29)

Question de Fabien : *« si les locuteurs changent de langue au cours d'un enregistrement, les
modèles gèrent-ils l'appariement de la langue au texte ? »* **État lu dans le code avant ce
chantier** : Whisper décidait sa langue UNE fois, sur les 30 premières secondes, et l'imposait à
tout le fichier (`language=None` sans `multilingual`) ; Canary et Qwen3-ASR, découpés en passages
de 30 s, redétectaient à chaque passage — et **Canary TRADUIT** un passage dont la langue est mal
détectée ; la card ne gardait que la langue du **premier** passage (`workers._transcribe_maybe_chunked`).

- **Réglage de card et de lot** `language_mode` (schéma `params.py`), jumeau de `vad_mode`, et
  réglage de CONFIGURATION pour l'évaluation (`config_params`).
- **auto** : la sonde commune `spoken_language.probe_languages` écoute jusqu'à **8 fenêtres de
  30 s RÉPARTIES sur tout l'audio** (modèle `tiny`, CPU). Une fenêtre ne vote que si elle est sûre
  (p ≥ 0,7 — bruit, rires, parole superposée ne votent pas). Deux langues entendues → comme
  « plusieurs » ; une seule → comme « une seule ». Sonde en échec → comportement d'avant.
- **plusieurs** : tout moteur local, sauf VibeVoice, entend des passages de 10 s au plus depuis le 2026-12-29 (plus bas) ;
  Whisper y garde le mode `multilingual` de faster-whisper, les autres redétectent à chaque passage.
- **une seule** : Whisper décide seul, comme avant ; les moteurs par passages reçoivent **la même
  langue pour tous** (celle de la sonde) — un passage bruité ne fait plus traduire Canary.
- **Chaque segment porte sa langue** (`TranscriptionSegment.language` → `segments_json`).
  faster-whisper ne la rend PAS par segment : `WhisperBackend._label_window_languages` la
  redemande au MÊME modèle, une fois par fenêtre de 30 s de l'audio ORIGINAL (les fenêtres
  internes de Whisper sont décalées par le filtre de parole, qui décode un audio condensé). Les
  moteurs par passages : la langue du passage.
- **La card garde la langue la plus PARLÉE** (`dominant_language`, en durée), plus celle du
  premier passage ; la console affiche la répartition (« Langues entendues : fr 82 %, en 18 % »).
- **MESURÉ le 2026-09-29 sur FLEURS-CS** (15 enregistrements de 5 min, 2 à 8 langues, bascules
  toutes les 8-15 s ; 180 cards, `WAMA_QUALITE §9bis`) — erreur par mot / accord de langue, moyennes :

  | moteur | « Une seule » | « Auto » | « Plusieurs » |
  |---|---|---|---|
  | Qwen3-ASR 1.7B | 47,6 % / 51,9 % | 42,1 % / 60,4 % | **39,8 % / 65,4 %** |
  | Whisper | 55,4 % / 35,9 % | 45,1 % / 45,5 % | 42,8 % / 47,6 % |
  | Canary 1B v2 | 54,1 % / 35,2 % | 46,3 % / 43,4 % | 42,6 % / 46,1 % (14 ; 1 échec) |

  - **« Plusieurs » est le meilleur réglage partout, « Une seule » le pire** (+8 à +13 points,
    accord effondré) : imposer une langue à un audio multilingue coûte cher.
  - **L'accord plafonne à ~65 %** : c'est la LIMITE de la fenêtre de 30 s — une fenêtre mêle 2-3
    phrases de langues différentes et reçoit une seule langue.
  - **Qwen3-ASR transcrit 100 % du temps de parole, Whisper 65 %, Canary 55 %** : les deux
    derniers LAISSENT TOMBER des passages entiers sur ces bascules.
  - ⚠ **La sonde de « Auto » manque la moitié des cas** : 40 cards « Auto » sur 90 n'ont étiqueté
    qu'UNE langue, alors que tous ces audios sont multilingues. Elle écoute par fenêtres de 30 s,
    que la bascule rapide mélange : le petit modèle y rend la langue majoritaire, ou une
    probabilité sous 0,7 qui ne vote pas. ✅ *(relevé du 2026-12-26 : corrigé et remesuré le 29/09 au
    soir (`969df942`), plus bas.)* Piste : des fenêtres plus courtes (~10 s, la durée
    d'une phrase), plus nombreuses.
  - ⚠ **Canary « Plusieurs » peut échouer** (#904) : un passage détecté « la » (latin, p = 0,40),
    langue que Canary ne transcrit pas → toute la card en échec. ✅ *(relevé du 2026-12-26 : corrigé et
    remesuré le 29/09 au soir (`d2a6b011`), plus bas.)* Piste : un passage dont la
    détection est incertaine ou hors langues du moteur prend la langue du passage précédent (ou
    celle de la sonde) au lieu de faire échouer la card.
- ✅ **Les deux pistes CORRIGÉES et REMESURÉES le 2026-09-29 au soir** (`969df942`, `d2a6b011` ;
  les mêmes 135 cards rejouées, les 45 autres n'étant pas concernées) : sonde en fenêtres de
  **10 s** (24 au plus), une langue n'est retenue que si elle gagne **au moins 2 fenêtres** (une
  fenêtre isolée « es » d'une réunion toute française, `012c`, suffisait sinon) ; un passage
  Canary incertain ou hors de ses langues prend la langue du passage précédent (ou de la sonde).
  Résultat : **« Auto » détecte les bascules sur 88 cards sur 90** (contre 50) et vaut désormais
  « Plusieurs » ; erreur en Auto : Qwen3-ASR 42,1 → **39,8 %**, Whisper 45,1 → 41,9 %, Canary
  46,3 → 44,7 % ; **plus aucun échec Canary** (0/15). Avec le **nivellement**, Qwen3-ASR tombe à
  **32,8 %** (Whisper 37,2 %) — sur ces audios, chaque phrase vient d'un locuteur différent.
  Sur les 3 réunions SUMM-RE, la nouvelle sonde n'entend que le français (résultats inchangés).
  ⚠ Coût : la sonde prend ~45 s par fichier (24 fenêtres décodées une à une) — plus que la
  transcription d'un fichier de 5 min ; plafonné pour un long fichier. Rapport de présentation :
  Claude Docs « Évaluation des moteurs de transcription WAMA ».
- ✅ **Un audio qui mêle les langues se transcrit PHRASE PAR PHRASE, quel que soit le moteur** (2026-12-29,
  `workers._longest_pass`, `spoken_language.MIXED_PASS_SECONDS` = 10 s, coupe dans une pause). Vu en jouant Cohere :
  WAMA disait « chaque passage est transcrit dans la sienne » et donnait l'audio d'un bloc au moteur, qui garde une
  langue et TAIT l'autre (346 mots sur 696). Mesuré sur deux enregistrements FLEURS-CS, erreur par mot, bloc d'origine
  → 10 s :

  | moteur (bloc d'origine) | seed336 | seed259 |
  |---|---|---|
  | Cohere Transcribe 2.0 (30 min) | 50,8 → **5,3 %** | 33,1 → **10,1 %** |
  | Qwen3-ASR 1.7B (30 s) | 49,6 → 9,4 % | 40,3 → 12,2 % |
  | Whisper (fichier entier) | 63,9 → 9,3 % | 58,1 → 10,0 % |
  | Canary 1B v2 (30 s) | 65,6 → 10,8 % | 52,0 % → non mesuré |
  | Fluid Speech Pro (10 min) | 61,4 → 9,2 % | 49,0 → 10,9 % |
  | Parakeet (30 s) | 55,3 → 12,5 % | 39,9 → 11,5 % |
  | Kyutai (5 min) | 48,1 → 22,4 % | 46,4 → 22,1 % |
  | LinTO, français seul (30 s) | 66,0 → 62,9 % | 59,0 → 57,3 % |
  | FrWhisper, français seul (fichier entier) | 69,6 → 71,9 % | 62,4 → 57,7 % |

  Un audio d'UNE langue garde son bloc : rien n'y change. Deux gardent aussi le leur : VibeVoice, qui reconnaît les
  locuteurs (il les numéroterait à neuf à chaque phrase) et suit seul les langues (8,5 % sur seed336), et un modèle
  distant, dont chaque passage serait un appel compté. Le prix : un moteur rapide met 1,5 à 6 fois plus longtemps
  (Fluid Speech 7 → 46 s pour 5 min). Mesuré sur ces deux lectures seulement, aucune réunion réelle qui mêle les langues.
- ✅ **Complété le 2026-12-30** (relecture à neuf) : un moteur qui ne dit pas la langue qu'il a choisie (Cohere, FrWhisper,
  Kyutai, VibeVoice) la reçoit du TEXTE de chaque passage (`workers._completed`) — segments, card, résumé et mesure des
  nombres n'en avaient aucune ; un texte sans segment daté en reçoit un, sur la durée entendue ; la barre avance et l'arrêt se
  lit à chaque passage ; cette écoute lente n'apprend plus sa VITESSE au modèle (tirage « auto », attente annoncée) ; la
  console ne promet plus « chaque passage dans la sienne » à un modèle distant. VibeVoice garde son bloc : la langue s'y lit
  segment par segment. Les autres apps qui écoutent (composer, describer, avatarizer, seconde écoute de l'aligneur) reçoivent le
  même plan, Whisper compris, SAUF quand elles donnent la langue (réglage de la card avatar, texte à dater : c'est elle qui est
  suivie), et leur vitesse n'apprend rien non plus d'une écoute découpée (`whisper_utils._heard`, `TaskContext.unusual_pace`).
- ✅ **Deux écoutes du Transcriber y échappaient encore** (2026-12-30, seconde relecture à neuf) : l'écoute de repères de
  l'alignement (`_align_document`) reçoit le plan des langues de la card et lit l'arrêt ; l'écriture au fil de la lecture
  (`_transcribe_span`, §9.1ter) suit la règle des passages (10 s pour Parakeet et LinTO, au lieu de 30) et n'impose plus la
  langue dominante à une card qui en porte plusieurs (`_span_options`). Et une ATTENTE — la place sur la carte, l'autre file —
  n'y est plus prise pour un échec de l'écoute (`task_skeleton.WAITS`, dans toutes les apps).
- ⚠ **Ce que la langue lue au TEXTE ne sait pas faire** : une chanson dont le refrain change de langue compte pour bilingue ; un
  texte de moins de 20 caractères n'est pas jugé (il suit la langue du passage précédent) ; en « plusieurs », un moteur sans
  durée maximale n'a pas la langue de repli de la sonde ; le thaï, le lao et le khmer, écrits sans espace, se recollent encore
  avec des espaces (`speech_to_text_base._UNSPACED`).
- ⏳ `decision:duree-max-d-une-ecoute-decoupee` — chaque passage FINI doit-il reculer la durée max d'une étape ? Elle vaut
  400 % de la durée prévue, 15 min au moins (règle de Fabien, 2026-12-22), et la prévision est celle du bloc entier. Calculé,
  jamais vu : un moteur six fois plus lent phrase par phrase (Fluid Speech, 0,15 s de calcul par seconde d'audio) serait arrêté
  au-delà d'environ 1 h 38 d'un audio qui mêle les langues, et la transcription perdue. Un passage fini prouve que la tâche vit.
- ✅ `decision:renoter-les-audios-bilingues` (accord de Fabien, 2026-12-29 ; campagne lancée dans la nuit) — rejouer les
  notes FLEURS-CS prises avec l'ancien bloc : 249 cards d'évaluation
  (« auto » ou « plusieurs », moteurs locaux hors VibeVoice et Cohere), 4 h 25 de calcul à l'ancienne découpe, davantage à la
  neuve. Sans cela, les tableaux du 29/09 ci-dessus et les notes de ces lots sous-estiment tous ces moteurs face à Cohere, noté
  avec la neuve, et à VibeVoice.
  ✅ **Rejouées le 2026-12-30** (finies entre 0 h 05 et 8 h 42, aucun échec), erreur moyenne par mot sur les mêmes cards :

  | moteur | cards | avant | après | calcul par card (5 min d'audio) |
  |---|---|---|---|---|
  | Fluid Speech Pro | 15 | 49,0 % | **7,2 %** | 117 s |
  | Qwen3-ASR 1.7B | 45 | 37,5 % | **7,4 %** | 84 s |
  | Whisper | 45 | 40,6 % | **7,5 %** | 88 s |
  | Canary 1B v2 | 45 | 44,3 % | **8,5 %** | 75 s |
  | Parakeet | 15 | 31,7 % | **8,5 %** | 114 s |
  | Qwen3-ASR 0.6B | 15 | 34,5 % | **9,5 %** | 79 s |
  | Kyutai, français et anglais | 23 | 39,6 % | 25,8 % | 179 s |
  | LinTO, français seul | 23 | 52,5 % | 49,7 % | 93 s |
  | FrWhisper, français seul | 23 | 66,4 % | 62,5 % | 69 s |

  Aucun recul sur les six premiers. Treize cards sont moins bonnes, toutes chez les trois derniers (FrWhisper 8, Kyutai 3,
  LinTO 2) : ils taisaient les passages hors de leurs langues, ils les écrivent maintenant de travers (`seed846` chez
  FrWhisper : 328 mots → 1 107). Leur note mesure ici les langues qu'ils n'ont pas, pas leur français.
  ⏳ Restes relevés par les relectures à neuf du 2026-12-30, sans effet vu en service : les paroles du Composer
  (`composer/tasks.py::_heard_lyrics`) réécoutent le morceau entier si l'aligneur s'installe ou attend la carte, l'écoute n'étant
  gardée nulle part (les repères du Transcriber, eux, le sont désormais) ; l'écriture au fil de la lecture passe en « plusieurs
  langues » dès qu'une seconde apparaît dans les segments, même une fois (`_span_options`) ; elle ne demande pas ses modèles à
  la route (absents, elle s'arrête en le disant) ; pendant une attente, la barre du Composer, de l'Avatarizer et du Synthesizer
  revient à zéro.
- ✅ **Les cards d'avant cette règle sont complétées, sans réécoute** (2026-12-31, accord de Fabien) : 70 cards d'évaluation de
  quatre moteurs qui ne disent pas leur langue (FrWhisper 30, Kyutai 23, Cohere 15, VibeVoice 2). La sonde a réécouté chaque
  audio, puis chaque passage s'est lu à son texte — la règle de `workers._completed`, celle d'un lancement. Lire le texte d'un
  bloc donnait des langues fausses sur les audios mêlés (quechua, latin, kirghiz). 56 notes ont bougé, de 0,1 à 3 points :
  les nombres se comparent dans la langue du texte.
- ✅ **La transcription dans sa propre langue** (2026-12-31, question de Fabien : « comment fait-on si on veut une transcription
  dans sa propre langue si l'audio d'origine ne l'est pas ? ») : étape facultative « Traduction », après la cohérence. Le texte
  entendu, sa correction, le SRT et la mesure ne changent pas ; la traduction a son onglet et sa section dans le TXT enrichi.
  Changer de langue de sortie ne rejoue que cette étape.
- ⏳ **Ce qui ne lit encore qu'UNE langue** : résumé, cohérence, aligneur acoustique (choisi par
  langue) et mesure `text_v2` (nombres en chiffres dans la langue de la card). Les faire lire la
  langue PAR SEGMENT est l'étape suivante ; et Canary serait plus sûr découpé AUX CHANGEMENTS de
  langue qu'à intervalle fixe. ~~⏳ **Rien n'est encore MESURÉ** sur un audio réellement multilingue :
  il faut un corpus de bascules de langue, licence vérifiée (comme SUMM-RE, `WAMA_QUALITE §9bis`).~~
  → phrase antérieure à la mesure FLEURS-CS du 2026-09-29 ci-dessus (15 enregistrements, 2 à 8
  langues) — barrée le 2026-10-31.

## 5ter. Forme d'onde — fichiers longs & overlay (décision d'archi)

- Le lecteur commun décode tout le PCM en mémoire → **échoue sur les fichiers longs**
  (ex. m4a 87 min). Repli livré : **timeline simple seekable** (>30 Mo ou décodage
  échoué) — lecture + seek + synchro texte OK, seuls les pics d'amplitude manquent.
- **Ticks de segments + heatmap = overlays mappés sur le TEMPS** (`x = temps/durée`),
  **indépendants du décodage** → s'affichent identiquement sur l'onde décodée OU sur la
  timeline de repli. À dessiner comme **calque propre à l'éditeur** au-dessus de
  `.wama-waveform` (ne pas coupler au lecteur commun).
- **« Waveform par parties »** (décodage par fenêtres / pics pré-calculés serveur pour
  les longs fichiers) = amélioration visuelle **reportable**, découplée des features de
  correction. MIME `.m4a → audio/mp4` enregistré dans settings (lecture fiable).

## 6. UI/UX cible

Page éditeur : **forme d'onde** (playhead + ticks segments + **bande heatmap**) en haut ;
**transcript synchronisé éditable** au centre (surlignage courant, clic→seek, inline edit,
split/merge/compact, locuteur ; suggestions de nettoyage en surimpression accept/reject) ;
**barre de guidage** (slider rigueur + interrupteurs silences/hésitations/redondances).
Clavier-first (Whispurge). Sauvegarde → texte/segments corrigés → ré-export (txt/srt/pdf/docx,
+ .rtr Sonal optionnel pour interop SHS).

## 7. Phasage

1. **Éditeur core** : page + forme d'onde commune étendue (sync + ticks) + édition segments
   (inline/split/merge/compact + locuteur) + persistance corrigé/auto-save. (= Whispurge intégré)
   → **🔶 Phase 1a livrée** : page `/transcriber/edit/<id>/` (vue `edit` + `save_correction` —
   remplacée le 2026-10-21 par la surface et `views.correction_saved`, `views.py:762`, cf. 2f ; noté le 2026-10-31),
   modèle `corrected_segments_json` + `correction_status` (migration 0010), forme d'onde via
   le composant commun (étendu **additivement** : `getAudio`/`seek`/`ensureInit`), liste de
   segments **synchronisée + éditable inline** (texte + locuteur), clic ▶ segment → seek,
   surlignage du segment courant, **clavier** (Espace play/pause, Tab segment suivant),
   **auto-save débounce** + bouton « Terminer » (reconstruit les lignes pour SRT). Bouton
   **« Corriger »** sur les cards SUCCESS (badge brouillon/corrigé).
   → **Phase 1b en cours** : **ticks de segments sur l'onde ✅** (calque `.seg-tick`
   mappé sur le temps, indépendant du décodage, fondation de la heatmap) ; clavier deux
   modes Navigation/Édition + shuttle JKL (échelle ◀◀16×…16×▶▶) ✅ ; repli timeline pour
   fichiers longs + MIME .m4a ✅. **Split / merge / compact ✅** (Ctrl+Entrée scinde au
   curseur ; Suppr en fin / Backspace au début fusionne ; bouton « Compacter » = même
   locuteur ; recalcul des timestamps au prorata, ticks + auto-save). **→ Phase 1b
   complète.** Prochain : **Phase 2 — heatmap cohérence par-segment** (réutilise le calque
   `.seg-tick`).
2. **Heatmap par-segment** sous l'onde + navigation. → **2a ✅ livrée** : bande
   `#segHeatmap` (zones `.hz` mappées temps), pilotée par la **confiance ASR**, clic→seek,
   tooltip, légende ; lit déjà `coh_severity`/`coh_note` pour basculer sur la cohérence.
   **2b ✅ livrée** : `analyze_segments_coherence` (1 appel LLM défensif) wiré dans le
   worker (step 8b, si `verify_coherence`) → `coh_severity`/`coh_note` dans `segments_json` ;
   l'éditeur bascule la heatmap sur la cohérence (priorité sur la confiance), tooltip = note IA.
   + **Refresh des cards corrigé** (polling résilient + reload sur SUCCESS). **→ Phase 2 complète.**
   **2c ✅ livrée (2026-09-24) — outil Bornes** (décisions de Fabien du 2026-09-23 : une borne
   par jonction, deux gestes, jamais un mot coupé ni perdu, un outil dédié, pas de touches I/O).
   Calcul COMMUN et sans modèle (`word_anchoring.move_boundary` / `split_turn`, vue
   `retime_segments` qui fournit les mots ASR pour réancrer un texte corrigé) ; le geste reste dans
   `edit.js` tant que le transport commun n'est pas conçu (`WAMA_DATA_WORLD §5`). Au passage, la
   scission et les fusions **gardent les mots horodatés** au lieu de les jeter (`words: undefined`)
   et une scission au curseur prend l'heure entre deux mots, plus au prorata des caractères.
   **2d ✅ livrée (2026-09-24) — modes d'écriture** (demande de Fabien du 2026-09-23, calquée
   sur les modes d'automation d'une station audio). Complément / Touch / Latch / Write
   (guide §9.1ter) ; seul Complément écrit directement, les trois autres PROPOSENT (§4, guidage
   non destructif). Mécanique = boucle COMMUNE `playhead_follow`, extraite pour l'occasion du mode
   Live du cam_analyzer (qui la consomme désormais) ; l'application d'une plage =
   `word_anchoring.replace_span` (commun). Le serveur dépose ses résultats en cache et n'écrit
   jamais la correction : l'éditeur applique, son auto-save enregistre. Cède la place à toute
   transcription `RUNNING`/`AWAITING_RESOURCES`. Au passage, le geste manquant de l'outil Bornes :
   cliquer dans un silence crée un segment vide (proposé le 23/09).
   ⚠ **Limites v1, assumées** : une plage retranscrite l'est SANS le contexte voisin (pas de
   consigne au modèle — `whisper_backend` écarte `initial_prompt`, qui dégrade la ponctuation) ;
   une plage enregistrée se referme toutes les 20 s et une tranche serveur fait au plus 30 s, donc
   un mot à cheval sur une coupe peut être imparfait. Joué au navigateur avec résultats semés, et
   Whisper réel sur une plage (CPU) ; la boucle complète dans celery reste à jouer après relance.
   **2e ✅ livrée (2026-10-20) — le transport de l'éditeur est l'AXE COMMUN** (`WamaAxis` +
   `WamaShuttle`, `WAMA_APP_GENERATION_ROUTE §F3b`) : mêmes gestes, mêmes raccourcis (38 gestes
   rejoués avant et après, scénario `transcriber.editor_parity`), plus Maj+←/→ = ±30 s et
   Début/Fin ; la vitesse choisie survit au shuttle. L'outil Bornes et les modes d'écriture restent
   ici, abonnés à l'axe, jusqu'à ce que l'onde fenêtrée devienne une brique.
   **2f ✅ livrée (2026-10-21) — la page est une SURFACE déclarée** (décisions de Fabien,
   `WAMA_APP_GENERATION_ROUTE §F3b`) : `transcriber/surfaces.py` la compose de briques
   universelles en gardant son apparence — la liste des segments (`segment_list`), le transport
   commun et ses options (onde fenêtrée et couches, bande de qualité, minimap, aller à, zoom, outil
   Bornes, modes d'écriture — le même transport que l'aperçu et le monde Data monteront), les
   actions (annuler, rétablir, enregistrer, **Terminer la correction**), le document (titre, date :
   des réglages de la card, écrits par sa route commune) et les intervenants (un réglage aussi).
   Les pics fins de l'onde sont un service commun (au dossier caché, comme la copie de lecture).
   Mêmes gestes : 66 rejoués sur l'ancienne page puis sur la surface (`transcriber.editor_parity`),
   mêmes verdicts. L'écriture des segments et sa suite (état, texte, lignes de sous-titres, mesure de
   la correction) passent par les vues communes des surfaces (`views.correction_saved`).
   **2g ✅ livrée (2026-10-21) — on ÉCOUTE la version de l'audio qu'on veut** (demande de Fabien :
   « se rendre compte à l'oreille de l'amélioration/détérioration de l'audio ») : le nivellement et
   le débruitage sont devenus deux process déclarés qui GARDENT leur audio sur la card (`level`,
   `denoise`, `WAMA_APP_GENERATION_ROUTE §10.6` 4.6) ; la barre du transport propose « Écouter :
   Original / Nivellement / Débruitage » — dérivé du pipeline par la surface commune
   (`Surface.sources_of`), le transcriber n'en nomme aucune. Le lecteur reprend à la même position,
   la ligne de temps dessine l'onde de la version choisie. L'aperçu de la card montre les mêmes
   versions, une face par process. Parité `transcriber.editor_parity` rejouée sur serveur jetable
   (WSL) : **66/66**, plus le geste neuf « Versions » (5/5 — proposées, bascule à la même position,
   retour à l'original, le choix tient sur la ligne du titre à 1440 px ; contre-épreuve rouge sans
   audio nivelé). ✅ **Le choix est GARDÉ sur la card depuis le 2026-10-22** (demande de Fabien) :
   un réglage de la page (`listened_sources`, `{rôle: process}`, contexte `surface` comme les noms
   des intervenants), que la surface commune nomme (`Surface.sources_setting`), relit à l'ouverture
   et écrit au choix par la route commune des réglages ; une version qui n'existe plus laisse
   l'original.
   **2h ✅ livrée (2026-10-29) — le transport est une brique PRIORITAIRE au clavier** (Fabien :
   « le transport doit être toujours actif avec les touches JKL par défaut »). Mesuré au navigateur
   le 28/10 : depuis le portage sur l'axe (20/10), un bouton cliqué gardait le clavier — L muet,
   Espace qui refaisait « +5 s », Début/Fin muets — alors que l'éditeur d'avant ne le laissait
   qu'aux champs ; le scénario ne le voyait pas, il rend le clavier à la page après chaque clic.
   Règle (`wama-axis.js`, en tête) : un champ où l'on écrit garde ses lettres ; un contrôle CLIQUÉ
   ne garde rien ; atteint au CLAVIER (Tab), il garde Espace ; une liste ou un curseur gardent leurs
   flèches. Option décidée le même jour : **Ctrl+Espace = lecture/pause même en saisie** (Alt+J/K/L
   écarté : Alt+L est déjà le verrou « suivre la lecture »). Parité : partie « Clavier après un
   clic » (4 gestes, sans rendre le clavier à la page) — **75/75**, contre-épreuve rouge en servant
   l'ancien axe au seul navigateur du scénario ; garde V8 `TransportKeysOwnershipTest`. Suite : les
   raccourcis DÉCLARÉS par les briques, au registre (`WAMA_VOLETS §3-ter`) → étape 2 livrée le
   2026-10-29 (`WamaKeys.register`, `wama/common/static/common/js/wama-keys.js:1-3` ; noté le 2026-10-31).
3. **Confiance** (mot/segment) — déjà la source de la heatmap 2a.
4. **Guidage** (slider rigueur + hésitations/silences/redondances) en suggestions accept/reject
   (règles FR + gaps de segments + LLM). → **🔄 2026-12-04 : l'accept/reject est LIVRÉ** (brique
   commune, §8.6) ; ⏳ le curseur de rigueur et les règles sur les silences et les hésitations.
5. (option) export **.rtr/Sonal**.

> Performance : signaux gratuits (confiance) d'abord ; LLM par-segment en 1 passe à la demande ;
> turbo dispo. Mener le transcriber au bout AVANT de généraliser aux autres apps.

---

## 8. ⚠ Biais du guidage par cohérence — fidélité vs fluidité (constaté 2026-07-29)

### 8.1 Constat (ancré dans le code, pas une hypothèse)

> ✅ *Corrigé le 2026-12-04 (§8.6) : un seul contrôle, qui ne réécrit plus rien et qui, sur un
> verbatim, ne fait que signaler. Ce constat et §8.2 disent pourquoi.*

`analyze_segments_coherence` (retirée, `REMOVAL_LEDGER R283`) demandait au LLM de signaler :
« répétitions, phrases tronquées/incomplètes, hallucinations, **incohérences sémantiques**, mots
douteux ». Sur un **entretien**, répétitions + phrases tronquées + incohérences sémantiques sont la
définition même de la parole réelle : le guidage signale donc systématiquement ce qu'il faut
**préserver**. `verify_text_coherence` (même module) va plus loin — son champ `suggestion`
renvoie une « version corrigée » : elle ne signale pas, elle **réécrit**.

### 8.2 Le défaut est STRUCTUREL, pas un défaut de prompt

Ces deux fonctions ne reçoivent **que du texte, jamais l'audio**. Elles ne peuvent donc pas, même en
principe, distinguer « l'ASR a halluciné » de « la personne a réellement dit ça maladroitement ».
Elles mesurent la **fluidité** et l'utilisent comme proxy de la **fidélité** — or les deux sont
**anticorrélées** sur de l'entretien : plus le texte est fidèle, plus il paraît incohérent.
Reformuler le prompt ne corrige pas ça, ça déplace le biais. Il faut un signal **ancré sur l'audio**.

⚠ Enjeu SHS : sur de l'entretien de recherche, hésitations, autocorrections et répétitions **sont des
données**. Un LLM qui les lisse en silence est un problème d'**intégrité méthodologique**, pas un
désagrément d'UI. Défaut du labo ⇒ verbatim préservé, nettoyage **opt-in**.

### 8.3 Signal à substituer : divergence inter-systèmes

Deux ASR indépendants ne se trompent pas de la même façon mais entendent la même chose :
- **divergence** ⇒ forte probabilité d'erreur réelle → c'est là qu'il faut envoyer l'humain ;
- **convergence, même sur du texte « incohérent »** ⇒ la personne l'a réellement dit (deux systèmes
  indépendants n'hallucinent pas la même hésitation).

Signal **objectif, ancré sur l'audio sans réécoute**, sans avis de LLM. Généralisable sans outil
externe : 2 passes ASR (modèles différents, ou même modèle à paramètres différents).

> **✅ Primitive livrée le 2026-08-13** — `wama/common/services/divergence.py` (brique commune :
> le besoin dépasse le transcriber, cf. la vision plus bas) + `manage.py divergence_asr` pour
> **regarder le signal avant qu'il ne pilote quoi que ce soit** (« métrique d'abord, boucle
> ensuite » — ROADMAP §16.7-4). **Rien n'est encore branché sur la heatmap.**
>
> Trois pièges trouvés en la mesurant sur les vrais transcripts, à connaître avant de s'en servir :
> 1. **L'apostrophe doit être un séparateur.** « aujourd'hui » vs « aujourd hui » sortait à 33 %
>    de divergence — un écart de tokenisation, pas d'écoute. Corrigé (0 %).
> 2. **Un passage sans vis-à-vis compte comme divergence TOTALE.** L'exclure faisait qu'un
>    système ratant la moitié de l'audio affichait une divergence *basse*.
> 3. **La GRANULARITÉ fausse tout si on n'y prend pas garde.** Sur `#172`, l'ASR a 748 segments
>    et la version humaine 106 (regroupés) : comparer chaque segment fin au gros segment qui le
>    contient rendait **72 %** pour un texte identique. La brique échange donc les rôles quand un
>    côté est plus de 2× plus fin, et le signale (`reference_echangee`). Après correction : **0 %**.
>    *(2026-12-28 : l'échange oubliait ce que le côté fin avait entendu SEUL ; il compte désormais.)*
>
> ⚠ **Conséquence sur le protocole §8.5** : comparer l'ASR à la correction humaine ne mesure PAS
> la même chose que comparer deux ASR. La correction réécrit le découpage et l'horodatage
> (`_rebuild_segments_from`), si bien que la divergence y mesure surtout un re-segmentage. Pour
> calibrer les seuils sur des erreurs d'ÉCOUTE, il faut des cas où l'ASR s'est trompé de MOT —
> or sur les 6 transcripts corrigés du dépôt, **trois** (#46, #134, #142) ont un texte
> strictement identique à l'ASR (l'éditeur enregistre une « correction » même sans modification).

**Ordre de priorité de la heatmap à adopter** — ⚠ **inverse la règle actuelle** (§ « l'éditeur bascule
la heatmap sur la cohérence, priorité sur la confiance ») :
1. **Divergence inter-systèmes** — signal dur ;
2. **Confiance ASR** — déjà le repli documenté quand le LLM échoue ;
3. **Cohérence LLM** — en dernier, cantonnée à une classe **étroite et déclarée** : bascule de langue,
   boucle de répétition du *même token* (pathologie ASR connue), segment final tronqué.
   **Jamais « incohérence sémantique ».**

### 8.4 Profils = politique déclarée, pas variante de prompt

`verify_text_coherence` a déjà un `content_hint` (avec un label `'meeting'`) mais il ne change que la
**formulation** du prompt, pas le **comportement** : il dit au LLM de quoi il parle, pas ce qui compte
comme erreur ni s'il a le droit de réécrire. C'est le trou. Un profil porte 4 décisions :

| Profil | Qu'est-ce qu'une erreur | Réécriture LLM | Guidage |
|---|---|---|---|
| **Entretien / verbatim** | uniquement ce que l'audio ne soutient pas | **interdite** | divergence + confiance |
| **Réunion / CR** | tout ce qui gêne la lecture | autorisée | cohérence pertinente |
| **Conférence / cours** | disfluences oui ; terminologie et noms propres non | partielle | divergence + confiance |
| **Sous-titrage** | longueur, découpage, lisibilité | contrainte | segmentation |

Alimente la barre de guidage prévue en Phase 4 (slider rigueur + interrupteurs
silences/hésitations/redondances) : les interrupteurs deviennent des **conséquences du profil**.
Les réglages de TRANSCRIPTION aussi (2026-09-25) : le filtre de parole (§5bis), le prétraitement
(qui a dégradé un entretien propre de 32 à 37 % d'erreurs par mot), la diarisation. Un profil
n'invente donc pas de mécanisme : il pose des valeurs de réglages qui existent déjà, et la
politique de cohérence qu'ils n'ont pas.
⏳ **Chantier en session dédiée** (`ROADMAP §22.5`) : les profils se gèrent **dans
l'application**, par le mécanisme du converter porté au commun (corrigé le 2026-09-27 : la
version du 26/09 les rangeait dans la médiathèque, ce que Fabien n'a jamais décidé). Les trois
profils du transcriber y sont écrits en réglages existants : *Entretien (verbatim)*, *Réunion
(compte rendu)*, *Sous-titrage* ; la conférence/cours n'en a pas (rien qui la distingue encore
en réglages). La politique de réécriture par usage reste sans réglage.
⏳ **Un profil nomme aussi une CATÉGORIE d'audio, et elle fait la population de comparaison des
modèles** (Fabien, 2026-10-28 : *« un livre audio, une réunion, une conférence, un entretien, une
interview, ne donneront pas le même résultat pour un même modèle »*) — mesuré : Whisper 1ᵉʳ sur
les réunions, 4ᵉ sur l'audio multilingue, où Qwen3-ASR est 1ᵉʳ. Chantier à part :
`WAMA_QUALITE §4.4` (registre déclaré + condition acoustique mesurée ; corpus, tirage et défauts
par catégorie).
🔄 **« Qu'est-ce qu'une erreur » se MESURE, sous trois taux** (Fabien, 2026-12-28 : *« Comment distinguer un
vrai mot manquant d'un mot de liaison, une hésitation, une onomatopée, etc pour la distinction
verbatim/cohérence ? »*, puis *« Ok pour les deux taux et le tri »*) — `common/services/error_nature.py` :
- **« verbatim »** : le WER d'avant, inchangé (`text_v2`), tout compte ;
- **« parole claire »** (2026-12-30, Fabien : *« différents taux d'erreurs en fonction de ce que l'on sait
  reconnaître comme types d'erreurs »*), lu en PREMIER : ce qu'une personne dit seule. Un mot de la référence
  dit pendant qu'un autre parle ne compte pas (instant du mot interpolé dans sa réplique, sans marge), ni les
  hésitations, répétitions et acquiescements. Il exige une référence horodatée, avec ses locuteurs dès que
  deux répliques se croisent ; sinon il manque et le taux que demande la card reste en tête ;
- **« cohérence »** : sans hésitations, onomatopées ni répétitions immédiates, et depuis le 2026-12-30 sans les
  deux défauts de compte relevés ce jour-là — la même phrase écrite un peu plus loin (comptée deux fois), le
  même mot sous une autre graphie admise (« événement / évènement », « etc. », « 1er / premier »). Les
  acquiescements restent comptés (un « oui » peut répondre), les mots de liaison aussi (un « pas » perdu
  inverse le sens) ; un moteur qui BOUCLE (dix fois de suite et plus) n'est pas quelqu'un qui se répète ;
- un taux dérivé DÉCLARE les natures qu'il ne compte pas (`error_nature.RATES`) et vaut la somme des autres :
  le tableau de la visionneuse, un taux par nature, s'additionne donc jusqu'à chacun d'eux ;
- chaque erreur a UNE nature, gardée avec la mesure (`ResultEvaluation.detail['natures']`), jamais une
  échelle de plus : ni le classement des moteurs ni leur tirage n'en dépendent.

Mesuré sur trois réunions (13 584 mots) : Whisper 28,9 % → 24,5 %, VibeVoice-ASR-HF 26,6 % → 24,0 %. Le
tableau entier est dans le rapport (`/reports/transcription/`), généré de la base. Bornes : listes de mots
provisoires, français et anglais seulement ; « cohérence » ne se compare qu'à « cohérence ». Mesures
d'avant : complétées sans être refaites (`measure_checks --natures`, 398 classées, 98 sans vocabulaire).
✅ Affichage joué en service le 2026-12-28 (`transcriber.batch_actions` : le taux dit au lot, le tableau par
nature dans la visionneuse).
✅ **Le même tri dans les propositions de la page** (2026-12-28, `text_proposals.minor`, calculé à la lecture) :
un désaccord entre deux sorties (`DISAGREEMENTS` : autres versions, seconde lecture) fait de seules hésitations,
répétitions ou ponctuations est un « petit écart ». Un filtre à trois crans (les rouges, rouges et orange,
tout) les masque ou les montre, avec leur nombre ; masqués, ils ne sont ni effacés ni emportés par « Tout
accepter ». Le cran de départ suit la fidélité de la card (ci-dessous). L'assistant les reçoit marqués
(`minor`). Geste : `transcriber.editor_parity`, « Propositions ».
⚠ **L'effet mesuré est petit** (18 audios, 117 min, trois moteurs) : 26,2 → 24,2 propositions par minute (238 masquées sur 3 072) ; à deux moteurs, 18,9 → 17,8 (112 sur 1 853). La moitié du
reste porte sur des mots qui changent le sens, un cinquième sur des mots de liaison, que la règle garde : ce qui
allégera la relecture est leur ORDRE (les rouges d'abord), pas un masque plus large.
✅ **Le réglage « Fidélité »** (2026-12-28, décision de Fabien : *« verbatim pour un entretien, mais cohérence pour
tout le reste […] ce n'est qu'une proposition par défaut sélectionnable par l'utilisateur dans les réglages et sur
la page d'édition »*) : « Selon l'usage » / « Verbatim » / « Cohérence », champ `fidelity` de la card (migration
`transcriber/0044`). Chaque usage déclare la sienne (`dataset.USAGE_PROFILES`, lue par `fidelity_of`) ; un usage
laissé sur « Auto » vaut cohérence. Elle choisit le taux mis en AVANT, l'autre restant à côté
(`result_evaluation._front`), donc l'ordre et la couronne de la ligne du lot ; un lot ne passe à la cohérence que
si toutes ses cards la demandent et que toutes la mesurent. Depuis le 2026-12-30, « parole claire » passe devant
et ordonne le lot dès que chaque modèle l'a ; « Fidélité » ordonne les deux autres, et tout le reste sinon. Elle ne relance rien et ne touche à aucun tirage de
modèle. « Usage » se montre désormais toujours ; avec un modèle nommé, le changer ne périme rien.
⚠ Le contrat de `common/prompt_skills/` est explicitement « enrichissement de prompt génératif,
sortie = le prompt enrichi seul » : un skill de contrôle qualité **n'y entre pas tel quel** — le
traiter comme un `kind` distinct plutôt que de le faire rentrer au chausse-pied.

### 8.6 Les propositions, passage par passage (2026-12-04)

Relevé par Fabien : la version corrigée était coupée, et rien ne permettait de l'appliquer. Mesuré
sur la base : 17 transcriptions vérifiées sur 25 dépassent les 6 000 caractères lus, et la version
proposée couvrait 1 à 19 % des 14 plus longues.

- **Tout le texte est lu**, par tronçons à cheval. Chaque remarque devient une PROPOSITION : un
  passage exact, son remplacement, la raison (`common/services/text_proposals.py`). Une remarque
  dont le passage ne se retrouve pas dans le texte est écartée.
- **Le verbatim est protégé** (décision de Fabien) : le réglage « Proposer des reformulations »
  (`coherence_rewording`) est **coupé par défaut** — l'IA signale des passages douteux et ne propose
  aucune réécriture. Il s'active pour une réunion. C'est la colonne « Réécriture LLM » de §8.4,
  devenue un réglage qu'un profil pourra poser.
- **Accepter est une frappe** : annulable, enregistrée dans la version corrigée
  (`corrected_segments_json`) ; les segments de la reconnaissance vocale ne changent jamais.
- **La page prend aussi une consigne** (« raccourcis », « vouvoie ») sur la sélection ou tout le
  texte ; un modèle LOCAL y répond en propositions.

Essayé avec le modèle local sur deux transcriptions de 10 à 12 000 caractères : toutes les
propositions se retrouvent dans le texte, réparties du début à la fin ; avec reformulation 14 et 11
(19 à 66 s), en verbatim 5 et 5 signalements sans remplacement (9 à 11 s). Leur JUSTESSE n'est pas
mesurée. §8.2 tient : ce contrôle ne lit que le texte ; le signal ancré dans l'audio (§8.3) reste à
brancher, et sa place est la même liste (source `second_reading`). Le Reader a ouvert cette voie le
même jour : la page relue par un autre modèle, les désaccords proposés (process `second_read`). Pour
la parole, il reste à jouer un second moteur et à ramener ses désaccords aux segments (`on_segments`).

**Une correction se propose là où le mot revient** (2026-12-05, décision de Fabien sur l'avis du
concile du même jour, `WAMA_QUALITE §0`) : enregistrer un texte où l'on a remplacé un mot — à la
main ou en acceptant une proposition — propose ce remplacement plus loin dans le même texte et dans
les autres cards du même lot (source `propagation`, « Corrigé ailleurs » ; `text_proposals.propagate`,
appelé à l'enregistrement par `surface_views`). Rien n'est écrit et aucun lexique n'est gardé : la
correction vit dans les propositions qu'elle a faites. Ne se propagent ni un ajout ou un retrait
(où le reporter ?), ni un écart de casse, ni un mot outil ou un nombre (moins de quatre lettres :
« de » → « le », « De » → « Le », « 12 » → « 21 » ne veulent rien dire ailleurs), ni une
reformulation de plus de trois mots (une consigne « raccourcis » acceptée n'est pas une lecture
corrigée) ; ce qu'une card porte déjà — écarté, ou proposé par un autre producteur — n'y revient
pas. Seules les cards que l'auteur de la correction peut corriger en reçoivent (`scoping.can_edit`).
Chaque proposition propagée s'élargit jusqu'à être seule dans tout le texte, pour retrouver SON
occurrence quand le texte bouge. Texte simple seulement : les segments datés (le transcriber) n'en
reçoivent pas encore. *(Bornes posées le 2026-12-06 à la revérification : droits, nombres,
reformulations, doublons d'un autre producteur, occurrences éloignées confondues.)*

### 8.5 Protocole de mesure (cas de test à 4 fichiers)

Jeu de test disponible : **audio source + transcription outil externe + transcription WAMA +
version finale corrigée à la main**. Il apporte deux choses distinctes :
- **(a) référence corrigée** = vérité terrain → WER WAMA vs WER outil externe, et **localisation** des
  vraies erreurs ;
- **(b) seconde transcription** = le signal §8.3, mesurable de bout en bout.

**Le plus petit pas qui tranche** : commande de management (aucun changement d'UI) calculant le diff
`segments_json` → `corrected_segments_json` et confrontant les 3 signaux (divergence / confiance /
cohérence LLM) → **précision** (parmi les segments signalés, combien réellement corrigés) et
**rappel** (parmi les corrections réelles, combien signalées) de chacun. C'est l'A/B objectif exigé
par la règle « jamais de bascule sur impression visuelle seule ».

> Hypothèse à réfuter : la cohérence LLM sort en précision **et** rappel faibles — elle signale des
> disfluences authentiques et rate les vrais mots mal reconnus, qui sont souvent parfaitement
> plausibles en contexte.

✅ **Pas de nouvelle table nécessaire pour la 1re boucle** : `corrected_segments_json` (migration 0010)
contient déjà la version humaine. Il manque le diff et le scoring par-dessus. C'est aussi la 1re
instance concrète de la brique `RunOutcome`/`ResultFeedback` visée en ROADMAP §16.7.

✅ **Mesuré le 2026-12-28 pour le signal « autre version »** (18 audios à référence, 117 min, la
meilleure version de trois moteurs ; script en lecture seule, mots faux ou en trop de la version) :

| couleur du mot | part des mots | précision (mots réellement faux) | rappel |
|---|---|---|---|
| vert (toutes d'accord) | 69,8 % | 3,1 % | 19,0 % |
| orange (une majorité) | 20,3 % | 19,7 % | 35,3 % |
| rouge (ni l'un ni l'autre) | 9,5 % | 53,6 % | 44,8 % |

- **Ce qu'il apporte** : relire 30 % du texte trouve 80 % des mots faux. À part égale surlignée, la
  confiance de Whisper sur son propre texte en trouve 74 % (précision 44 % contre 30 %) : le signal n'est
  donc pas nettement meilleur pour TROUVER une erreur ; il apporte la CORRECTION. Prendre à chaque
  passage la meilleure alternative ferait passer le WER de 0,322 à 0,279 (borne haute : un relecteur
  parfait).
- **Ce qu'il ne voit pas** : les mots que la version retenue n'a pas (73 % des erreurs), sauf si une
  autre version les a entendus.
- **Son coût** : 3 072 propositions pour 117 min (26 par minute), 8 459 avec tous les moteurs (74 par
  minute). Elles portent sur les seuls mots qui diffèrent (2 en médiane), `error` pour les 40 % qui
  touchent un mot rouge. ✅ Jugé par Fabien le 2026-12-28 : un filtre, pas un tri (l'ordre du temps est gardé),
  et une touche « passage suivant à revoir » — voir ci-dessous.
- 🧭 **Ce n'est pas le WER de la version votée qui juge ce lot, ou pas lui seul** (Fabien, 2026-12-28, dans
  la session des lots d'évaluation : *« L'intérêt du lot de comparaison/fusion n'est pas seulement
  d'améliorer le résultat avec la meilleure version, mais de guider la correction manuelle. »*). Se
  comptent aussi la part à relire, les erreurs trouvées et le nombre de propositions à traiter.
- ✅ **Le guidage dans la page de correction** (2026-12-28, cinq points validés par Fabien) :
  - **deux verts** : franc quand les versions sont identiques, clair quand il n'y a que des petits écarts
    (`error_nature.only_minor` ; un acquiescement n'en est pas un) — la nuance d'une piste, `marks.Track.shade_by` ;
  - **dans le texte** : un liseré par segment et les mots en désaccord soulignés, aux couleurs de la piste ; un
    segment revu s'estompe. Sans plusieurs versions, le liseré prend la cohérence ou la confiance et le dit ;
  - **sur le découpage de la personne** : les passages du vote étaient ceux d'un moteur ; l'accord est relu sur les
    phrases qu'elle scinde, fusionne ou réécrit (`versions.projected`, sans refusionner). Un mot qu'elle a écrit n'a pas
    de couleur, le segment garde la sienne pendant qu'elle corrige. Vérifié sur 6 lots réels (jusqu'à 4 101 mots) :
    au même découpage, les niveaux sont ceux du vote, 275 passages sur 275, en moins de 0,2 s ;
  - **« À revoir (n) »**, touche `N` (`Maj+N` en arrière) : le passage suivant au cran du filtre, sans ceux déjà revus.
  Une fusion périmée guide encore : le texte montré est le sien. Une fusion REMPLACÉE ne guide plus (2026-12-29) : la
  card relancée avec un seul modèle porte le texte de ce modèle (`AppPipeline.fusion_stands`). Le pur est commun et ne sait rien d'un texte
  (`wama-agreement.js`) : l'Anonymizer pourra s'en servir sur des détections. L'assistant répond « que reste-t-il à
  revoir ? » (`list_text_proposals`, `to_review`), petits écarts compris pour un verbatim. Geste :
  `transcriber.editor_parity`, « Accord », joué en service le 2026-12-29 (`dc3903f6d`).
- ✅ **Relu à neuf le 2026-12-29, trois fois (les corrections aussi)** : un vrai mot écrit « euh » (« treize » → « euh »), ou dit
  deux fois et perdu les deux fois (« non non » → rien), passait pour un petit écart masqué (`error_nature`, vocabulaire
  `speech_v2` : entre deux alignements d'autant d'erreurs, celui qui touche le moins de vrais mots) ; une fusion remplacée guidait
  encore ; une frappe annulée aussitôt effaçait la couleur du segment ; « Selon l'usage » était déclaré par l'app, il vient
  de la page commune (`surface_views._page_context`) ; l'assistant oubliait les petits écarts d'un verbatim ; le filtre
  disparaissait une fois tout décidé alors qu'il règle aussi « À revoir ».
- ✅ **Restes de cette relecture soldés le même jour** (Fabien : « termine déjà les petits restes ») : « mm » et « ha » juste
  après un nombre sont des unités, donc de vrais mots (`error_nature._hesitations`) ; sur un thème clair, un filet cerne le liseré
  et les marques de niveau de la ligne de temps (`--wama-tx-level-edge`), le contraste se lit sur les pixels de la page ; à 390 px
  de large, les outils des segments passent à la ligne au lieu de sortir de la brique ; `workers.py` n'importe plus `torch` en
  tête, que la première réécriture à la voix et le premier ▶ d'un processus web attendaient (14,7 s mesurées, 25 à 42 s vues en
  service ; après la relance du 29/12 au soir : 0,2 s dans un processus neuf) — garde commune `tests_boot_cost`, où seul le Cam Analyzer reste déclaré. Les demandes de la page ne s'empilent plus
  (`pollWriteResults`). Constat RETIRÉ, il était faux : la fusion qui importe `wama_data/functions` n'est pas un écart,
  c'est la bibliothèque de fonctions commune à tous les mondes (Fabien, 2026-10-05).
- ✅ **Relu à neuf le 2026-12-29 (quatrième relecteur, aucun bloquant)** — trois cas de bord de la même règle corrigés : la card porte-t-elle
  encore sa meilleure version ? Une étape rivale compte dès qu'elle est PARTIE après la fusion, quel que soit son état ensuite
  (relancée, elle faisait revenir la fusion) ; une relance seulement annoncée n'éteint plus le guidage ; revenue au modèle d'avant la
  fusion, la transcription ne se dit plus à jour (`settle_back`), donc le ▶ retranscrit. ⏳ Deux restes, sans résultat faux : dans un
  passage qui diffère, « 24 » et « vingt-quatre » restent marqués (`_agreed` compare sans la langue) ; « accord » nom commun se
  range parmi les acquiescements dans le tableau des natures, comme « d'accord ».
- **À DEUX moteurs, le guidage tient, et coûte moins** (même jour, mêmes audios, Whisper et Qwen3-ASR) — le
  texte est celui du pivot, tout désaccord est rouge :

| | 2 moteurs | 3 moteurs |
|---|---|---|
| WER du texte proposé | 0,345 | 0,322 |
| part à relire | 26 % | 30 % |
| mots faux trouvés | 79 % | 80 % |
| précision | 54 % | 30 % (rouge seul : 54 %, 45 % des mots faux) |
| confiance de Whisper, même part | 69 % trouvés, précision 47 % | 74 % trouvés, précision 44 % |
| propositions par minute | 16 | 26 |
| WER si le relecteur prend toujours la meilleure alternative | 0,280 | 0,279 |

- ✅ **« Tout accepter » laisse de côté les mots des autres versions, et s'ouvre par type** (décidé par Fabien le
  2026-12-29 : *« d'accord […] avec un petit menu déroulant proposant par types identifiés »*). Appliqués tous ensemble,
  ces mots allaient contre la majorité : rejoué sur les 18 audios, à trois moteurs, 0,322 → **0,390** (pire que Whisper
  seul), les rouges seules 0,344 ; à deux, 0,345 → 0,345. La règle est déclarée une fois (`text_proposals.ONE_BY_ONE`,
  lue par la page et par l'assistant, `one_by_one`) ; le menu ne montre que les types présents, avec leur nombre, et
  accepter toutes les autres versions reste possible, par un geste qui les nomme. La « seconde écoute » n'est PAS mise à
  part : mesurée, la prendre en entier améliore le texte.
- ✅ **Deux listes de segments côte à côte, la seconde choisit sa source** (idée de Fabien, 2026-12-29 : la brique
  EXISTANTE de la page d'édition, posée deux fois, « on peut voir directement le code couleur associé et observer
  l'erreur relevée »). À gauche la correction, seule éditable ; à droite, en lecture seule, une autre version de la même
  entrée, le verbatim de référence, ou la transcription d'avant correction (`result_evaluation.compared_sources`,
  adresse `surface_compared`). Cliquer un passage d'un côté montre celui qui lui répond de l'autre ; la version comparée
  souligne aussi les mots qu'elle est seule à dire (`versions.projected(version=True)`). La seconde liste n'apparaît que
  s'il y a quelque chose à comparer (`Surface.for_comparison`), et une disposition déjà gardée partage la largeur de la
  première, puis la rend (`layout_for_comparison`). Le mécanisme est commun : toute surface à liste de segments le
  déclare par l'option `compares`. Geste : `transcriber.editor_parity`, « Deux versions côte à côte ».
- ⚠ Une proposition d'un mot répété dans un long passage peut viser la mauvaise occurrence : 9 sur 2 868
  (`widened` n'élargit que de quelques mots) ; relevé, non corrigé.
- La confiance et le désaccord ne sont pas encore croisés ; la cohérence LLM n'est pas mesurée ici.

## 9. Corriger une transcription — le guide
<!-- WAMA:SECTION(audience=utilisateur; type=guide; nature=constat; etat=✅; porte=apps/transcriber) -->
<!-- Écrit et confronté au code le 2026-09-14 (1ʳᵉ source de la doc utilisateur, ROADMAP §25.1 ⑤) ;
     reconfronté le 2026-10-21, la page devenue SURFACE : wama/transcriber/surfaces.py, la ligne de
     temps (common/js/wama-timeline.js), le transport commun (common/js/wama-transport.js), les
     briques segment_list / playback_writing / item_settings / speaker_names (common/js/surfaces/),
     wama/transcriber/views.py (correction_saved). -->

Une fois la transcription terminée, sa card porte un bouton **Éditer** (icône crayon). Il ouvre
l'éditeur : la liste des segments, synchronisée avec la lecture, et en dessous trois panneaux —
la **ligne de temps** (la forme d'onde, une bande colorée qui signale les passages douteux, une vue
d'ensemble), le **transport** (les commandes de lecture) et l'**écriture à la lecture**. À côté :
les actions, le document et les intervenants. Chaque panneau se
déplace par son titre et se redimensionne par ses bords ; la disposition est gardée, et **Disposition
par défaut** la remet. Le survol du bouton Éditer dit où en est la correction : brouillon en cours,
ou corrigée.

### 9.1 Deux modes : naviguer, puis éditer

À l'ouverture, l'éditeur est en **navigation** : le clavier pilote l'audio et la sélection des
segments. `Entrée` ouvre le texte du segment sélectionné — c'est le mode **édition**, où les
touches servent à taper ; `Échap` revient à la navigation.

| touche | en navigation | en édition |
|---|---|---|
| `Espace` | lecture / pause | (tape un espace) |
| `Ctrl+Espace` | lecture / pause | lecture / pause (même en saisie) |
| `J` · `K` · `L` | un cran vers l'arrière · arrêt · un cran vers l'avant (plus rapide à chaque appui) | — |
| `←` · `→` | recule · avance de 5 secondes (avec `Maj` : 30 secondes) | — |
| `Début` · `Fin` | va au début · à la fin | — |
| `↑` · `↓` | segment précédent · suivant | — |
| `Tab` · `Maj+Tab` | la lecture saute au segment suivant · précédent | champ suivant · précédent |
| `Alt+↑` · `Alt+↓` | segment précédent · suivant | segment précédent · suivant |
| `Alt+L` | verrouille ou libère le suivi de lecture | idem |
| `N` · `Maj+N` | passage suivant · précédent à revoir | avec `Alt` : `Alt+N` · `Alt+Maj+N` |
| `Ctrl+Entrée` | coupe le segment à la tête de lecture | coupe le segment à l'endroit du curseur |
| `C` | outil **Bornes** (voir ci-dessous) ; `Échap` pour le quitter | — |
| `Suppr` en fin de texte | — | fusionne avec le segment suivant |
| `Retour arrière` en début de texte | — | fusionne avec le segment précédent |
| `Ctrl+Z` · `Ctrl+Maj+Z` | annule · rétablit | idem |

### 9.1bis Déplacer une borne, couper un segment

Sur la forme d'onde, un trait marque chaque **borne** : la fin d'un segment est le début du
suivant. Les passages hachurés sont des silences qu'aucun segment ne couvre. Le bouton **Bornes**
(ou la touche `C`) active l'outil :

- **glisser une borne** la déplace ; les mots passent d'un segment à l'autre selon leur heure ;
- **cliquer dans un segment** le coupe en deux à cet endroit (ciseaux) ;
- **cliquer dans un silence hachuré** crée un segment vide qui le couvre, prêt à recevoir le texte
  manquant ;
- glisser ailleurs que sur une borne déplace la vue, comme sans l'outil.

Une borne se pose toujours **entre deux mots**, jamais au milieu d'un mot, et chaque segment garde
au moins un mot : aucun mot n'est perdu. Si vous avez corrigé le texte d'un segment, ses mots
sont d'abord recalés sur la transcription automatique. Chaque geste s'annule avec `Ctrl+Z`.
`Échap` quitte l'outil.

### 9.1ter Les modes d'écriture : la lecture transcrit

Le menu **Lecture** du panneau Écriture à la lecture choisit ce que fait la lecture. En mode Lecture, elle ne
fait que jouer. Les autres modes font transcrire, pendant l'écoute, la plage qui est jouée :

| mode | ce qui est transcrit | ce qui change dans le texte |
|---|---|---|
| **Complément** | les silences et les segments vides devant la tête de lecture | le texte entendu y est **écrit directement** : il comble un vide, il n'écrase rien |
| **Touch** | la plage jouée tant que vous **maintenez** `R` | une **proposition** |
| **Latch** | la plage jouée depuis un appui sur `R` jusqu'à l'arrêt de la lecture | une **proposition** |
| **Write** | tout ce que la lecture parcourt | une **proposition** |

Une proposition s'affiche sous la forme d'onde, qui la surligne en rouge pâle : ✓ remplace le texte
de la plage, ✗ garde le texte actuel, et un clic sur la proposition la fait écouter. Pendant
l'enregistrement, un voyant **● REC** s'allume. Chaque écriture s'annule avec `Ctrl+Z`.

Le modèle de transcription reste chargé pendant l'écoute ; il est libéré une minute et demie
après la dernière lecture. Un modèle qui ne donne pas l'heure de chaque mot (Qwen3-ASR,
VibeVoice…) écrit quand même : ses mots sont répartis dans la plage, leur place y est approchée. Si une transcription de la file doit démarrer, elle passe d'abord :
l'écriture s'interrompt, relancez la lecture ensuite.

### 9.2 La bande de qualité

Chaque segment y a sa couleur : vert, orange ou rouge. Si la vérification de cohérence a été
demandée, la couleur vient de l'IA et le survol affiche sa remarque ; sinon, elle vient de la
confiance de la reconnaissance vocale. Un clic sur une zone y place la lecture et sélectionne le
segment.

Quand la transcription est la **meilleure version** de plusieurs modèles, chaque segment porte aussi un trait de
couleur à sa gauche : vert si les versions sont identiques, vert clair si elles ne diffèrent que par une hésitation,
une répétition ou la ponctuation, orange si elles diffèrent un peu, rouge si elles divergent. Les mots en désaccord
sont soulignés. **À revoir** (ou la touche `N`) mène au passage suivant qui le demande ; corriger un segment, ou le
cocher ✓, le compte comme revu. Des versions d'accord peuvent se tromper ensemble : le vert n'est pas une garantie.

Le réglage **Fidélité** du panneau Document dit ce qui compte : **Verbatim** (chaque mot, hésitations comprises) ou
**Cohérence** (le sens : les petits écarts ne sont plus à revoir). **Selon l'usage** choisit pour vous : verbatim pour
un entretien, cohérence pour tout le reste. Le changer ne relance pas la transcription.

Quand le même audio a **plusieurs versions** (plusieurs modèles, une référence), une seconde liste s'affiche à droite de la
vôtre : **Version comparée**. Son menu choisit ce qu'elle montre : une autre version, la référence, ou le texte d'avant vos
corrections. Elle se lit, elle ne se modifie pas. Les couleurs et les mots soulignés sont les mêmes des deux côtés, et un
clic sur un passage montre celui qui lui répond en face.

### 9.2bis Les propositions

Si la vérification de cohérence a été demandée, le panneau **Propositions** liste les passages
relevés, avec la raison de chacun. Un clic place la lecture sur le passage. ✓ applique le
remplacement proposé — Ctrl+Z l'annule, comme une frappe —, ✗ écarte la proposition, **Tout
accepter** applique celles qui ont un remplacement, sauf les mots des **autres versions**, qui se décident un par un : la
majorité des modèles les a écartés. La flèche à côté du bouton accepte un seul type à la fois. Une proposition sans remplacement signale un
passage à réécouter : à vous de le corriger. Le filtre en tête du panneau montre **les rouges**, **rouges et
orange** ou **tout** ; ce qu'il masque n'est ni effacé ni appliqué par **Tout accepter**. Par défaut l'IA ne fait que signaler ; pour qu'elle
propose aussi des reformulations (une réunion, un compte rendu), activez **Proposer des
reformulations** dans les réglages de la card.

Sous la liste, vous pouvez demander une modification (« corrige les noms propres ») : la réponse
arrive en propositions, rien n'est écrit sans votre accord. La transcription d'origine reste
intacte.

### 9.3 Enregistrer, terminer

Les modifications s'enregistrent seules, peu après la frappe ; l'indicateur en haut de la page
affiche « Enregistré » quand c'est fait, et le texte téléchargeable suit la correction.
**Compacter** (en tête de la liste) fusionne les segments consécutifs d'un même locuteur ;
**Découpe d'origine** fait l'inverse : elle redécoupe la correction comme la transcription du
moteur, en gardant le texte corrigé, les locuteurs, les segments revus et les coupes faites à la
main (un geste de plus, que Ctrl+Z défait). ✓ marque un segment revu, et le compteur à côté suit
la relecture. **Terminer la correction**
(panneau Actions) marque la transcription comme corrigée et reconstruit ses sous-titres.

Le panneau **Document** porte le titre et la date qui figurent en tête du document de sortie ; le
panneau **Intervenants** donne un nom à chaque locuteur (**Appliquer les noms**), et
**Identifier automatiquement** propose des noms entendus dans les présentations, à vérifier avant
d'appliquer. L'audio et les segments ne changent pas : les noms s'affichent sous chaque locuteur et
dans le document de sortie.

**À plusieurs** (transcription partagée en collaboration, 2026-10-07) : si quelqu'un d'autre corrige
la même transcription, un bandeau le dit dès l'ouverture (« X édite cet élément en ce moment »).
Si elle a été modifiée entre votre ouverture et votre enregistrement, l'enregistrement est refusé
plutôt que d'effacer la correction de l'autre : l'indicateur passe à « Non enregistré » et
**Recharger** reprend la dernière version. Une personne qui voit la transcription sans pouvoir la
corriger ouvre la page en lecture seule. Règle et brique : `WAMA_COLLABORATION §2.4`.

### 9.3bis Évaluer une transcription contre une référence

Si vous disposez d'une transcription juste — corrigée à la main, par exemple un export Sonal —,
WAMA peut mesurer l'écart entre elle et la transcription automatique. Dans le menu d'une card
(bouton « … » ou clic droit), **Résultat de référence… → Joindre…** : choisissez le fichier
(SRT, VTT, TXT, DOCX, PDF ou Markdown). Seul le texte placé sous un locuteur (`Speaker 1 :`…) est
comparé ; titres, en-têtes et notes sont écartés.

L'onglet **Évaluation** de la card affiche alors le taux d'erreur par mot (WER) et par caractère
(CER), avec le détail : mots remplacés, oubliés, ajoutés. Les hésitations (« euh ») comptent : ce
sont des paroles. La casse et la ponctuation ne comptent pas.

En français et en anglais, un second taux s'affiche à côté : **cohérence**. Il laisse de côté les
hésitations, les onomatopées et les répétitions ; c'est lui qui compte pour un compte rendu. Un tableau
dit de quoi sont faites les erreurs : hésitations, acquiescements, mots de liaison, passages manquants,
mots porteurs de sens. Un passage manquant se réécoute en premier.

Pour **comparer plusieurs moteurs** sur le même audio : dupliquez la card dans son lot (« Dupliquer
dans le batch »), choisissez un autre moteur sur le double, relancez, puis posez la référence sur
le lot entier (menu de la card du lot : **Référence du lot…**). Une ligne sous la card du lot
classe les moteurs, le meilleur en tête. Une transcription faite par un autre outil se compare de
la même façon : sur un double de la card, **Résultat existant… → Reprendre un fichier…**.

Sans référence, la même ligne indique l'**accord entre moteurs** : le pourcentage de désaccord de
chacun avec les autres, sur le même audio. Il montre où regarder, pas qui a raison — aucun moteur
n'y est déclaré meilleur. À partir de trois moteurs, celui qui s'écarte le plus est signalé en
orange.

### 9.4 Le guidage de nettoyage
<!-- WAMA:SECTION(audience=utilisateur; type=guide; nature=intention; etat=⏳; porte=apps/transcriber) -->

Une barre de guidage proposera des nettoyages — silences, hésitations, redondances — à accepter
ou refuser un par un : rien ne sera modifié sans validation (§4, Phase 4 du §7). Ses réglages
découleront du profil de transcription choisi — entretien verbatim, réunion, conférence,
sous-titrage (§8.4).

## 10. Transcriptions produites ailleurs — référence et résultat existant (chantier ouvert le 2026-09-23)

> Demande de Fabien (2026-09-23) : évaluer les modèles ASR contre une transcription corrigée à
> la main (exports Sonal), et pouvoir reprendre une transcription faite ailleurs pour la corriger
> sur l'audio sans retranscrire. C'est la porte d'entrée `Q6` de `WAMA_QUALITE.md`.

**Deux rôles, pas deux mécanismes** — les ports du RÉSULTAT (`INPUT_MODEL_MATCHING §6.7`) :
une card = 1 audio + au plus 1 **résultat existant** (`work_result` : il tient lieu de
transcription) + au plus 1 **résultat de référence** (`reference_result` : la sortie lui est
comparée). On compare toujours le texte de la card à sa référence. Comparer N moteurs = un LOT de
N cards sur le même audio, le moteur étant le seul axe qui varie (`ROUTE §10.6`) ; la référence
se pose au niveau du lot, qui l'applique à ses cards — pas de « card de référence ».

**10.1 Lecture ✅** — `utils/transcript_documents.py::read_transcript_document` : SRT et VTT
(temps exacts, locuteur `[Nom]` de l'export WAMA ou `<v Nom>`), et documents à tours de parole
TXT/MD/DOCX/PDF par l'extracteur COMMUN (`batch_parsers.extract_batch_file_text`).
**Règle : n'est de la parole que ce qui suit un label de locuteur** ; un séparateur (`=====`) ou
un en-tête d'extrait Sonal clôt le tour ; le reste (titre, en-tête d'export, titres d'extraits,
résumé d'un export WAMA) est rendu à part (`outside_speech`) et jamais compté. Un document SANS
aucun label est tout entier de la parole. Les extraits Sonal (`1 - 00:00 > 10:56 [thème]`)
deviennent des FENÊTRES grossières, pas des temps de segments — ils serviront à l'alignement.
Labels reconnus, volontairement étroits : `Speaker N :`, `SPEAKER_NN:`, `Locuteur N :`,
`Intervenant N :`, `[Nom]  0:12—0:40` (exports WAMA). Tests : `tests_transcript_documents` (12,
contenus inventés — le dépôt est public).
✅ **Confirmé par Fabien (2026-09-23)** : dans un export Sonal, la ligne entre l'en-tête d'extrait
et le premier locuteur est un ajout d'édition de l'utilisateur, pas de la transcription — hors
parole, comme la règle le traite. Toute la parole est un paragraphe introduit par `Speaker x :`.

**10.2 Mesure ✅ (2026-09-23)** — brique COMMUNE `common/services/result_evaluation.py` (le
transcriber n'a écrit que sa DÉCLARATION, `apps.py:register_evaluation`) : WER et CER
(`text_metrics`, casse et ponctuation ignorées, hésitations COMPTÉES — verbatim), conservés par
élément dans la table commune `ResultEvaluation` (décision Q2 de Fabien : une table commune, pour
que l'indice interne des modèles l'agrège). **On mesure la sortie ASR (`segments_json`), jamais la
correction humaine** qui écrase `text`. Mesure en fin de traitement si une référence est posée ;
une relance efface la mesure, garde la référence. Le modèle mesuré est la clé CATALOGUE exacte
(`Transcript.model_key`, posée par le worker avant `unload()` — `catalogue_key_for` tranche entre
les variantes d'un moteur).

**10.3 Lot d'évaluation ✅ (avec référence)** — la référence se pose sur la card OU sur le lot (menu
« … » / clic droit : « Résultat de référence… », « Référence du lot… » ; un seul fichier, partagé).
Onglet **« Évaluation »** de la card (taux, substitutions / suppressions / insertions, longueurs, ce
que la lecture a écarté) ; **ligne fine sur la card mère** : modèles classés par taux de CORPUS
(Σ erreurs / Σ mots de référence), le meilleur marqué — sauf si les références diffèrent, ce qui
est DIT. **Lot SANS référence ✅ (2026-09-23)** : même ligne, « Accord entre moteurs » — pour les
cards d'une MÊME entrée (même fichier audio : les doubles le partagent), le désaccord deux à deux
M1 (`divergence_segments`, moyenné dans les deux sens) et, par moteur, la médiane de ses
désaccords (M6). Jamais de « meilleur » : sans vérité, un désaccord ne dit pas qui se trompe ; à
partir de trois moteurs, le plus ISOLÉ est signalé (ambre). Un résultat existant non horodaté est
« non comparé » (M1 aligne sur le temps). Calculé à l'affichage, mis en cache par empreinte des
résultats ; un lot ordinaire (un fichier par card) ne coûte rien. M1 est devenue linéaire en
pratique à résultat IDENTIQUE (`tests_divergence`) : 1 h d'audio en 0,03 s au lieu d'un filtre
quadratique.

> **Où vit la suite du lot d'évaluation** (renvois posés le 2026-12-16, rien n'est recopié ici) :
> les MESURES faites par ces lots (SUMM-RE, FLEURS-CS, moteurs du 2026-12-16) sont dans
> `WAMA_QUALITE §9bis` ; leur AVENIR est le plan d'essais d'une card, `WAMA_QUALITE §10.12` — décision
> de Fabien du 2026-12-08 : les lots d'évaluation existants, Transcriber compris, se TRANSFORMENT dans
> cette forme par un script d'alignement (`§10.12.1`, marche 3, ✅ écrit le 2026-12-31, `align_variation_lots` : un lot à la fois, sur accord) ; leur EXÉCUTION (ordre,
> modèles chargés une fois, lot répété N fois et gardé en versions) est celle de l'ordonnanceur de
> lot, `WAMA_APP_GENERATION_ROUTE §10.6` 4.5 (marches 1 à 5 livrées les 13 et 14/12).

**10.4 Résultat existant ✅** — « Résultat existant… » sur une card : la transcription faite
AILLEURS devient son résultat (`external:<nom>`), mesurée comme un modèle. Geste type pour comparer
un outil externe : dupliquer la card audio dans le lot, reprendre le fichier sur le double. ▶ la
RÉ-importe (jamais d'ASR à sa place). Un document horodaté (SRT, VTT) s'écrit comme une sortie ASR ;
**sans temps** (Sonal, texte), aucun temps n'est inventé : le texte s'**aligne** sur l'audio
(§10.5 — ancrage sur l'ASR, puis aligneur acoustique).

**10.5 Alignement d'un texte sans temps — deux étages (plan acté par Fabien le 2026-09-23)**

Le problème n'est pas le choix d'un modèle mais l'ÉCHELLE : un aligneur acoustique aligne un
extrait court (Qwen3-ForcedAligner : 5 min par appel ; un aligneur CTC : une table temps × texte
impossible sur 1 h). Il faut d'abord des ANCRES qui découpent le texte. Le découpage des audios
longs EXISTE déjà (`workers._transcribe_maybe_chunked`, sous le contrat `max_audio_seconds` du
commun) : l'aligneur sera un moteur de plus sous ce contrat, et c'est l'étage A qui dit à chaque
morceau d'audio quels mots du texte lui reviennent.

- **Étage A ✅ (2026-09-23) — ancrage sur les mots de l'ASR, sans modèle** (brique commune
  `common/services/word_anchoring.py`) : chaque mot du texte retrouve l'heure du même mot entendu
  par l'ASR (plus longue sous-suite commune des mots) ; un mot CORRIGÉ se place dans la durée réelle
  des mots que l'ASR avait entendus à sa place (`estimated`) ; un mot que l'ASR n'a pas entendu
  (« euh » souvent) se place entre ses voisins (`interpolated`). Branché sur l'import d'un
  **résultat existant** sans temps (§10.4) : ancres = la sortie ASR de la card avant l'import, sinon
  d'une card SŒUR sur le même audio (un double du lot) ; un texte ancré s'écrit comme une sortie
  ASR (segments + lignes, donc éditeur, SRT, comparaison entre moteurs). Les extraits Sonal servent
  de contrôle (tours ancrés hors de leur extrait = signalés en console). Au relancement, la card
  garde ses ancres.
  **Mesuré sur données réelles** (versions corrigées privées de leurs temps, ré-ancrées sur leur
  ASR) : #172 et #173 100 % de mots retrouvés, écart nul au temps connu ; #135 (la seule vraie
  correction du dépôt, 14 859 mots) 99,7 %, écart médian et p95 nuls, maximum 4,96 s — sur un
  passage corrigé, où le temps ENREGISTRÉ vient peut-être du prorata de l'éditeur ; 1,4 s de calcul.
- **Étage B ✅ (2026-09-24) — aligneur acoustique.**
  - **Contrat commun** `common/backends/forced_alignment_base.py::ForcedAlignmentBackend`, frère de
    `speech_to_text_base` : `align(fenêtre audio, mots) → heure de chaque mot` (None pour un mot
    sans lettre prononçable), `max_audio_seconds`, gouverneur VRAM hérité de `BaseModelBackend`.
    La LANGUE n'y est pas : c'est le modèle qui la porte, au catalogue.
  - **Premier moteur** `Wav2Vec2AlignerBackend` : Viterbi CTC (`torchaudio.functional.
    forced_align`), lettres → trames → mots, fenêtre d'une minute au plus. Le cœur
    (`align_emission`) se teste sans réseau, sur une émission fabriquée.
  - **Au catalogue, piloté par métadonnée** : `transcriber:wav2vec2-fr-aligner`
    (`jonatasgrosman/wav2vec2-large-xlsr-53-french`, Apache-2.0, ~1,3 Go,
    `MODEL_PATHS['speech']['alignment']`). Tâche **`alignment`**, nouvelle au vocabulaire
    (`ModelTask`, catégorie `speech`, entrées `work_audio` + `work_result`), donc absente des
    sélecteurs d'ASR. L'aligneur se CHOISIT par tâche et par langue de l'audio
    (`common/services/acoustic_alignment.aligner_model` → `select_model` — ex-`workers._aligner_model`,
    sorti dans une brique commune le 2026-11-03) : un aligneur d'une autre langue s'ajoute dans
    `model_config.ALIGNMENT_MODELS`, sans toucher au code.
  - **Chargement COMMUN** (2026-11-03, `common/services/acoustic_alignment.py::refine`) : choix au
    catalogue, installation par la route (`ctx.ensure_model`), fenêtres d'audio, déchargement —
    écrit une fois pour le process `align` du transcriber et pour l'**avatar 3D** de l'avatarizer.
    L'avatar y ajoute un DOUTE que l'ASR ne dit pas : un mot `exact` dont l'intervalle contient un
    silence d'au moins 0,2 s (`doubt_words_over_silence`, trames de `speech_activity`) devient
    `estimated` et se réécoute. Mesuré sur la card avatarizer #1532 : « faisant », daté par Whisper
    3,78–4,78 s à cheval sur une pause de la voix, recalé à 4,60–4,88 s ; la bouche, qui articulait
    pendant le silence, reste fermée jusqu'au mot. Le transcriber ne met pas (encore) ses mots en
    doute de cette façon : son étage B ne reprend que les mots qu'un document n'a pu qu'estimer.
  - **Fenêtres** (`word_anchoring.refine_turns`, sans modèle) : chaque passage incertain est aligné
    avec ses deux voisins pour GARDES — un voisin sûr borne la fenêtre à son propre mot. Un passage
    plus long que la capacité se coupe ENTRE deux mots, aux heures estimées ; une fenêtre qui
    échoue garde l'estimation de l'étage A. Les mots repris deviennent **`aligned`**, avec leur
    confiance acoustique dans `probability`.
  - **Déclenchement** : ~~automatique, après l'import d'un résultat existant qui garde des mots
    incertains (`transaction.on_commit` → `align_existing_result`, file GPU)~~ → process `align`
    (optionnel) du pipeline, joué **au lancement de la card**, après `import` et avant `diarize`
    (`function_specs.py:231`, glu `workers._align_step`, `workers.py:937` ; décision de Fabien du
    2026-10-03 — corrigé le 2026-10-31, `align_existing_result` n'existe plus). Le résultat est
    utilisable dès l'étage A ; l'étage B l'améliore ensuite. Sans aucune sortie ASR de l'audio,
    Whisper transcrit d'abord pour fournir les ancres, et sa sortie ne sert qu'à ancrer.
  - **Mesuré avec les vrais poids** (CPU, parole française INVENTÉE synthétisée par Kokoro, trois
    phrases séparées par des silences connus) : bornes de phrase à ±0,06 s de la vérité ; une
    phrase volontairement mal estimée (étalée sur 3,7 s de trop) est recalée à 3,29–4,93 s, pour
    une vérité de 3,24–4,96 s.
  - ⚠ **Écart au plan, assumé** : le découpage des audios longs de l'ASR
    (`_split_audio_chunks`, coupes à intervalle fixe) n'a PAS été modifié. L'aligneur lit ses
    fenêtres directement (`audio_decode.decode_window`), et les coupes « entre deux mots » se
    décident dans `refine_turns`, où les mots sont connus. Couper l'audio d'un ASR entre deux mots
    demanderait ces mots AVANT l'ASR (une détection de voix, par exemple) : c'est un autre chantier,
    et ce chemin sert la production. La limite v1 du découpage de l'ASR reste donc ouverte.
    ✅ **Levée le 2026-10-02, sans connaître les mots** : chaque coupe tombe au point le plus
    CALME (trame de 100 ms) des 5 s qui précèdent la limite (`speech_activity.quietest_point`,
    lu sur ces seules secondes). Déclencheur mesuré : LinTO, entraîné sur des énoncés ≤ 30 s,
    rendait la moitié des mots en passes de 300 s (WER 54 %) ; en fenêtres de 30 s coupées dans
    une pause, 39 %. Vaut pour tout moteur découpé (Kyutai, VibeVoice, NeMo).
  - ⏳ **Pas de réglage utilisateur** pour l'instant : ~~les modales du Transcriber sont encore
    câblées à la main (`index.js`, et non `WamaParams.settingsModal`). Ajouter un interrupteur
    obligerait à toucher 8 endroits du code de production.~~ La modale est **portée au cycle
    commun depuis le 2026-09-25** (`static/transcriber/js/index.js:402-430`, `WamaParams.settingsModal`
    — 10/10 apps ; corrigé le 2026-10-31). Reste l'interrupteur lui-même : le process `align` est
    OPTIONAL mais sans `toggle=` (`function_specs.py:231`), donc toujours actif quand il s'applique
    (`process_pipeline.py:637`). Il viendra par le schéma (`params.py`) et un `toggle` déclaré.
- **Écartés, avec la raison (prospection du 2026-09-23)** : Qwen3-ForcedAligner-0.6B (Apache-2.0,
  français) exige `qwen-asr` — simulation : `accelerate` 1.6 → 1.12, `nvidia-nccl-cu12` déplacé,
  + DyNet/nagisa/soynlp — et sa variante `-hf` un transformers installé depuis les sources ;
  MMS_FA (torchaudio) : licence CC-BY-NC 4.0.
  ⚠ **La raison donnée pour Qwen3-ForcedAligner ne tient plus** (relu le 2026-12-04) : `qwen-asr`
  0.0.6 est installé depuis le 2026-09-28 en `--no-deps` (patch n°7), sans rien déplacer ; restent
  ses poids et un moteur `ForcedAlignmentBackend`. 11 langues, 5 min par appel. Le besoin vient des
  paroles d'une chanson : mesures et ordre en `ROADMAP §8`, « Les PAROLES d'une chanson ».
  ⚠ Relevé au passage : `nvidia-nccl-cu12` est en 2.30.4 dans `venv_linux` quand torch exige 2.27.5
  — dérive préexistante, signalée, non corrigée.

---

## 11. Les marques du Transcriber dans le vocabulaire temporel commun (décidé le 2026-11-24, marche 1 en cours)

> Demande de Fabien (24/11) : le Transcriber horodate déjà ses données — les faire entrer dans
> l'alignement temporel de tout WAMA. Le domicile de la réflexion est
> `docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.7` ; ceci n'en est que le renvoi.

Ce que le Transcriber porte aujourd'hui (mesuré) : des phrases (`start_time`, `end_time`, locuteur,
texte, rang — `models.py:255-256`) et, dans `segments_json`, des mots (`start`, `end`, et `timing` :
la provenance du minutage). Ce que la proposition en fait : trois PISTES de segments — tours de
parole, phrases, mots —, les mots enfants des phrases par inclusion ; `timing` y est l'origine de la
marque ; scinder et fusionner sont des opérations de piste. Aucun stockage ne change : un lecteur
rend ces pistes sous les noms communs (`start`, `end`), et c'est par lui que le Segmenter (« présent
dans », filtre, calcul et export par segment) et la future page de montage les lisent. Première
marche proposée et décision D7 : `ROUTE §10.7.6` et `§10.7.7`.
