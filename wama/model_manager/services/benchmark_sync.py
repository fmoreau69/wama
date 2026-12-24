"""
Signal qualité « BENCHMARK TIERS CONFRONTÉ » — 2e étage de l'échelle des signaux.

    a priori (model_quality.py)  <  benchmark tiers confronté (ICI)  <  mesure interne

POURQUOI (décisions Fabien 2026-08-19). L'indice a priori est structurel : il s'est trompé deux
fois sur le catalogue réel (MoE crédité de ses totaux, puis √ sur-pénalisant la sparsité extrême
— AA mesure qwen3.6:35b-A3B à 43, DEVANT Gemma4 31B à 39). Une mesure TIERCE indépendante
tranche mieux qu'un a priori raffiné. UNIVERSEL (pas seulement LLM/Ollama) : mêmes sources pour
l'image, la vidéo, la voix… et pour les candidats de PROSPECTION (lignes `proposed:` incluses —
le critère s'ajoute à la confiance LLM et à la simplicité d'installation AVANT installation).

DEUX SOURCES GRATUITES, CONFRONTÉES :
  • Artificial Analysis — Data API publique, clé gratuite 1 000 req/j
    (`ARTIFICIAL_ANALYSIS_API_KEY` dans `.env`). LLM : Intelligence Index composite MESURÉ ;
    média : Elo d'arène AA par modalité. PRIORITAIRE quand apparié.
  • Arena (ex-LMArena) — dataset HF officiel `lmarena-ai/leaderboard-dataset`
    (**CC-BY-4.0** : gratuit, attribution tracée en meta), parquet `latest` par modalité.
    Valeur retenue quand AA manque ; sinon CONFRONTATION (inversion d'ordre = signalée).
    Depuis le 2026-09-02, ses sous-ensembles `vision` (VLM) et `document` sont lus aussi :
    ils étaient téléchargeables par le MÊME chargeur et personne ne les demandait.

UNE TROISIÈME, HORS GÉNÉRATION (2026-09-02) :
  • Open ASR Leaderboard (Hugging Face, `hf-audio`) — CSV de résultats publiés sur le Hub,
    un fichier par langue. WER moyen : **plus bas = mieux** (`sens='bas'` dans la
    déclaration de source — cf. `SOURCES`). Le français est le banc PRINCIPAL du transcriber
    (c'est ce qu'il transcrit ici), l'anglais le secondaire. Aucun autre banc tiers lisible
    par machine ne couvre l'ASR (relevé du 02/09 : AA n'expose pas cette modalité en API).

RÈGLE DES ÉCHELLES (héritée de `_rank_key`, étendue) : Intelligence Index (~0-70) et Elo
(~1000-1500) sont INCOMMENSURABLES — `benchmark_meta['echelle']` nomme l'échelle de chaque
valeur, et le tri ne compare que des lots à échelle UNIQUE. On ne normalise jamais (une
normalisation inventerait une équivalence que personne n'a mesurée). Une échelle porte
aussi son SENS (`benchmark_meta['direction']`, 'haut' par défaut, 'bas' pour un taux d'erreur) :
ordonner un lot de WER par valeur décroissante mettrait le pire en tête — `orderable_value`
est le seul point où un consommateur doit lire une valeur pour TRIER.

GARDE-FOUS :
  • Null plutôt que plausible : non apparié → NULL. Appariement CONSERVATEUR (famille+version
    par `ollama_registry.decompose`, taille exigée égale quand les DEUX côtés la déclarent).
  • `ALIAS` déclaratif : quand un humain confirme une équivalence que l'identité stricte ne
    voit pas (ex. un nom commercial ≠ tag), il la DÉCLARE ici — jamais de fuzzy silencieux.
  • Champ SÉPARÉ de `quality_index` : `sync_models` (découverte) n'écrit jamais ici.
  • AA/Arena mesurent des endpoints fp8/fp16 ; nos GGUF sont souvent Q4 → borne haute, tracée.
  • Catégorie par modèle DÉCLARÉE (TASK_TO_BENCH_CATEGORY) : on n'apparie jamais un modèle
    d'une modalité aux entrées d'une autre (un « qwen » TTS ne prendra pas l'index du LLM).
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path

from .ollama_registry import decompose, _milliards

logger = logging.getLogger(__name__)

#: Adresses et clé déclarées au registre COMMUN des sources externes (2026-09-01). `SOURCES`
#: plus bas reste le registre des BANCS — il dit comment LIRE une valeur (priorité, échelle,
#: méta) ; il ne dit plus où joindre la plateforme. Deux registres, deux questions.
from wama.common.external_sources import (ARENA_DATASET, LINAGORA_RESULTS_REPO,  # noqa: F401
                                          MTEB_RESULTS_REPO, PIIMB_RESULTS_REPO,
                                          OPEN_ASR_DATASETS, api_key as _api_key,
                                          base_url as _base_url_of,
                                          get as _source, proxies_for as _proxies_for)
from wama.common.external_sources import base_url as _base_url

AA_BASE = _base_url('artificial_analysis')
AA_KEY_ENV = _source('artificial_analysis').api_key_env

#: Catégorie → (endpoint AA, extracteur de score AA, échelle AA, sous-ensemble Arena, jeu
#: Open ASR). DÉCLARATIF : ajouter une modalité = une ligne ; une source qui ne couvre pas
#: la catégorie n'y déclare rien (clé absente ou None) et son chargeur la SAUTE. Un endpoint
#: AA absent/403 (tier) ou un parquet manquant SKIPPE la (source, catégorie) avec motif —
#: jamais un rouge global.
#: ⚠ Chemins du contrat V2 « Free » d'AA (2026-10-07) : les anciens `data/llms/models` et
#: `data/media/*` sont RETIRÉS le 2026-11-04 (410 Gone ensuite — guide
#: artificialanalysis.ai/data-api/migrate-v2-data). Les champs lus (`evaluations.*_index`,
#: `elo`) sont les mêmes ; le banc LLM est désormais PAGINÉ (`load_aa` suit les pages).
CATEGORIES = {
    # `strict_size` : la taille (milliards de paramètres) est EXIGÉE symétrique — cf.
    # `_compatible`. Vrai pour les bancs de la famille LLM, où les entrées tierces publient
    # leur taille : sans elle, une identité locale SANS taille (dérivée du nom) apparie la
    # première variante venue. Mesuré le 02/09 à la première lecture de l'arène `vision` :
    # `gemma4:12b` prenait l'Elo de `gemma-4-31b`. Faux pour les modalités média (les
    # modèles image/vidéo ne publient pas de taille) et l'ASR (`whisper-large-v3` non plus).
    'llm': {
        'aa': 'language/models/free', 'aa_field': 'artificial_analysis_intelligence_index',
        'aa_scale': 'aa_intelligence_index', 'arena': 'text', 'strict_size': True,
    },
    'text-to-image': {
        'aa': 'media/text-to-image/models/free', 'aa_field': 'elo',
        'aa_scale': 'aa_elo_text_to_image', 'arena': 'text_to_image',
    },
    'image-editing': {
        'aa': 'media/image-editing/models/free', 'aa_field': 'elo',
        'aa_scale': 'aa_elo_image_editing', 'arena': 'image_edit',
    },
    'text-to-speech': {
        'aa': 'media/text-to-speech/models/free', 'aa_field': 'elo',
        'aa_scale': 'aa_elo_text_to_speech', 'arena': None,
    },
    'text-to-video': {
        'aa': 'media/text-to-video/models/free', 'aa_field': 'elo',
        'aa_scale': 'aa_elo_text_to_video', 'arena': 'text_to_video',
    },
    'image-to-video': {
        'aa': 'media/image-to-video/models/free', 'aa_field': 'elo',
        'aa_scale': 'aa_elo_image_to_video', 'arena': 'image_to_video',
    },
    # ── 2026-09-02 : les sous-ensembles Arena que le chargeur savait déjà lire ──────────
    # `vision` = arène multimodale (image + prompt) : le banc des VLM — et des LLM à
    # capacité `vision` (gemma4, qwen3.8 : Arena y classe `qwen3.8-27b`, `gemma-4-31b`).
    # AA n'a pas d'endpoint équivalent (son leaderboard LLM absorbe MiniCPM-V).
    'vision': {'arena': 'vision', 'strict_size': True},
    # `document` = arène de lecture de documents. Le seul banc tiers lisible par machine
    # qui touche à l'OCR ; ses entrées sont des LLM frontière — nos moteurs OCR (docTR,
    # olmOCR…) n'y figurent pas AUJOURD'HUI. La catégorie est déclarée pour que la ligne
    # sorte de « hors catégorie » et dise « sans banc » : c'est une information, pas un
    # score. Null plutôt que plausible.
    'document': {'arena': 'document', 'strict_size': True},
    # ── 2026-10-10 : les bancs de LECTURE DE DOCUMENTS qui classent nos moteurs ──────────────
    # Jeux de référence OFFICIELS du Hub (`/api/datasets?filter=benchmark:official`), lus par
    # leur classement (`load_hf_benchmarks`) : (jeu, sous-tâche). Un jeu = une catégorie = une
    # ÉCHELLE (`hf_bench:<jeu>:<tâche>`) — deux bancs ne se mélangent jamais, ils s'ajoutent.
    # Ordre (celui de `TASK_TO_BENCH_CATEGORY['ocr']`) : le plus repris d'abord. Population au
    # 2026-10-10 : olmOCR-Bench 21, MDPBench 15, Real5-OmniDocBench 17, ParseBench 33.
    'ocr-olmocr-bench': {'hf_bench': ('allenai/olmOCR-bench', 'overall')},
    'ocr-mdpbench': {'hf_bench': ('Delores-Lin/MDPBench', 'overall')},
    'ocr-real5-omnidocbench': {'hf_bench': ('PaddlePaddle/Real5-OmniDocBench', 'overall')},
    'ocr-parsebench': {'hf_bench': ('llamaindex/ParseBench', 'overall')},
    # ── 2026-10-10 : la MUSIQUE, contrat V2 gratuit d'AA (Elo de préférence humaine, IC 95 %) ─
    # Deux bancs, deux métiers : chansons et instrumental (un même modèle peut être dans les
    # deux, à deux valeurs). ⚠ `media/speech-to-text/models/free` n'est PAS branché, mesuré le
    # même jour : `aa_wer_index` n'y prend que 4 valeurs (0, 0,1, vide…) — Whisper Large v2 et
    # v3 y valent tous deux 0, Qwen3-ASR n'en a pas. Une note qui ne distingue rien n'est pas une
    # note ; Open ASR reste le banc de la transcription.
    'music-with-vocals': {'aa': 'media/music/with-vocals/models/free', 'aa_field': 'elo',
                          'aa_scale': 'aa_elo_music_with_vocals'},
    'music-instrumental': {'aa': 'media/music/instrumental/models/free', 'aa_field': 'elo',
                           'aa_scale': 'aa_elo_music_instrumental'},
    # ── 2026-09-02 : la transcription, première catégorie HORS génération ───────────────
    # Deux bancs pour un métier : le FRANÇAIS d'abord (macro-moyenne des WER FLEURS / MCV /
    # MLS du fichier par langue — c'est ce que le transcriber fait ici), l'anglais ensuite
    # (colonne `avg` du leaderboard principal, population plus large). Un modèle mesuré sur
    # les deux porte les deux bancs (`bancs`), l'index vient du principal apparié.
    # `language` (2026-12-20, `unified_index`) : la langue parlée — l'indice unifié ne relie que
    # des bancs de la même langue (décision 7 de l'« Indice unifié », `PROSPECTION_PIPELINE`) ; le
    # mot des jeux déclarés (`manifests/datasets/*.json`, `language`).
    'speech-to-text-fr': {'open_asr': 'multilingual_fr', 'open_asr_value': None, 'language': 'fr'},
    'speech-to-text': {'open_asr': 'english_short', 'open_asr_value': 'avg', 'language': 'en'},
    # ── 2026-09-02 : les EMBEDDINGS — MTEB, résultats bruts ─────────────────────────────
    # Le jeu est DÉCLARÉ ici, et c'est le point : sans le paquet `mteb` (lourd, non
    # installé) on ne reproduit pas la moyenne officielle « MTEB(Multilingual) » ; on
    # déclare donc un jeu NOMMÉ, celui qui répond à la question du labo — retrouver du
    # FRANÇAIS (le RAG indexe des entretiens en français). ⚠ Première version (5 tâches du
    # sous-ensemble « MTEB français » : Alloprof/BSARD/Syntec/Mintaka/XPQA) RÉFUTÉE PAR LA
    # MESURE le 02/09 : nos modèles ne les ont pas (bge-m3 2/5, Qwen3-Embedding et nomic v2
    # 0/5 — seuls les contributeurs anciens les ont exécutées). Le jeu retenu = les tâches
    # MULTILINGUES que nos modèles partagent et qui portent un SOUS-ENSEMBLE français :
    # (tâche, split, hf_subset). Un modèle sans les quatre n'est pas noté, jamais moyenné
    # sur moins. Échelle `mteb_fr_retrieval` (moyenne des main_score ×100 — nDCG@10 pour
    # la recherche, MAP pour le reranking : une moyenne DÉCLARÉE, pas la leur).
    'embedding': {'mteb': (('BelebeleRetrieval', 'test', 'fra_Latn-fra_Latn'),
                           ('MIRACLRetrievalHardNegatives', 'dev', 'fr'),
                           ('StatcanDialogueDatasetRetrieval', 'test', 'french'),
                           ('AlloprofReranking', 'test', 'default'))},
    # ── 2026-10-29 : la transcription FRANÇAISE d'un banc tiers à harnais unique — Linagora ─────
    # (`load_linagora_asr`) : 34 modèles passés par le MÊME harnais sur sept jeux français (dont
    # SUMM-RE, des réunions). Second banc du français, après Open ASR : il ne déplace aucun index
    # existant et note ceux qu'Open ASR ne connaît pas (Kyutai, LinTO).
    'speech-to-text-fr-linagora': {'linagora_asr': True, 'language': 'fr'},
    # ── 2026-10-29 : les TABLEAUX PUBLIÉS par l'auteur des modèles (`PUBLISHED_TABLES`) ────────────
    # Une catégorie par jeu et métrique : COCO boîtes, COCO masques, ImageNet top-1, COCO pose,
    # DOTA v1. Les modèles affinés (visages, plaques) n'y entrent pas : leur identité n'est pas
    # celle d'une ligne de ces tableaux.
    'detect-coco': {'published': True},
    'segment-coco-mask': {'published': True},
    'classify-imagenet': {'published': True},
    'pose-coco': {'published': True},
    'obb-dota': {'published': True},
    # ── 2026-12-23 : la DÉTECTION DE DONNÉES PERSONNELLES — PII Masking Benchmark (`load_piimb`) ─
    # Un harnais unique passe 36 modèles (GLiNER, encodeurs, filtres de confidentialité) sur six
    # jeux ; la tâche `pii-detection` n'avait aucune note. Langues mêlées (anglais, européennes,
    # juridique) : pas de `language`, l'échelle est celle des six jeux ensemble.
    'pii-detection': {'piimb': True},
    # 2026-12-23 : la SÉPARATION DE PISTES, notée par MVSep (`MVSEP_BENCHES`) — deux jeux, deux
    # échelles : le mélange en quatre pistes, et la batterie pièce par pièce (un modèle de batterie
    # attend une piste de batterie seule : il ne se compare jamais sur le mélange).
    'source-separation-multisong': {'mvsep': True},
    'source-separation-drums': {'mvsep': True},
}

#: Tâche canonique du catalogue (`capabilities.task` / `ModelTask`) → catégorie(s) de
#: benchmark. Indexé sur la TÂCHE, jamais sur l'app (règle des bancs). Tâche absente → 'llm'
#: si le modèle est un LLM Ollama, sinon PAS de catégorie (donc pas d'appariement).
#: Une valeur peut être un TUPLE quand une même tâche a plusieurs bancs (transcription :
#: français puis anglais) — l'ordre est celui des métiers, le premier apparié porte l'index.
TASK_TO_BENCH_CATEGORY = {
    'text-generation': 'llm',
    'text-to-image': 'text-to-image',
    'image-to-image': 'image-editing',
    'image-editing': 'image-editing',
    'text-to-speech': 'text-to-speech',
    'text-to-video': 'text-to-video',
    'image-to-video': 'image-to-video',
    'captioning': 'vision',
    # 2026-10-10 : l'arène `document` ne classe que des LLM ; les bancs documentaires officiels
    # du Hub classent nos moteurs (LightOnOCR, GLM-OCR, PaddleOCR-VL, dots.ocr, Chandra…).
    'ocr': ('document', 'ocr-olmocr-bench', 'ocr-mdpbench', 'ocr-real5-omnidocbench',
            'ocr-parsebench'),
    'text-to-music': ('music-with-vocals', 'music-instrumental'),
    'transcription': ('speech-to-text-fr', 'speech-to-text-fr-linagora', 'speech-to-text'),
    'feature-extraction': 'embedding',
    # 2026-10-29 : les métiers de la détection, notés par les tableaux de leur auteur.
    'detect': 'detect-coco',
    'segment': 'segment-coco-mask',
    'classify': 'classify-imagenet',
    'pose': 'pose-coco',
    'obb': 'obb-dota',
    # 2026-12-23 : la détection de données personnelles, notée par le PII Masking Benchmark.
    'pii-detection': 'pii-detection',
    # 2026-12-23 : la séparation de pistes, notée par MVSep — chaque modèle n'est apparié que sur la
    # ligne que `MVSEP_ROWS` lui déclare, donc sur le seul jeu qu'il sait traiter.
    'audio-source-separation': ('source-separation-multisong', 'source-separation-drums'),
}

#: Équivalences CONFIRMÉES À LA MAIN : model_key local → slug/nom EXACT chez le tiers.
#: Appariement par ÉGALITÉ de slug (pas par identité) : une confirmation humaine désigne UNE
#: entrée, jamais une famille — `gemma4:e4b` rapproché par identité aurait capté le score du
#: « Gemma 4 31B » (29,7), la taille `e4b` n'étant pas un nombre de milliards analysable.
#: Chaque ligne se justifie : qui l'a confirmée, sur quoi.
ALIAS: dict[str, str] = {
    # Fabien 2026-08-19 : même modèle, AA nomme la variante de raisonnement à part
    # (« Gemma 4 E4B (Reasoning) » 12,2 vs « (Non-reasoning) » 8,7) ; notre tag Ollama
    # déclare `thinking` → variante Reasoning.
    'ollama:gemma4:e4b': 'gemma-4-e4b',
    'proposed:ollama:gemma4:e4b': 'gemma-4-e4b',
    # 2026-09-01 : `deepseek-coder-v2:latest` est le 16B — donc le **Lite**, pas le 236B.
    # Ce n'est pas une supposition, c'est le registre Ollama qui le dit : le manifeste de
    # `latest` et celui de `16b` portent le MÊME digest
    # (63fb193b3a9b4322a18e8c6b250ca2e70a5ff531e962dbf95ba089b2566f2fa5, 8,29 Go), quand
    # `236b` en a un autre (123,78 Go). Même artefact, donc même modèle.
    # Sans cette ligne, l'appariement va sur « DeepSeek-Coder-V2 » (4,7 = le 236B) : la règle
    # des qualificatifs écarte « DeepSeek Coder V2 Lite Instruct » parce que « lite » est
    # étranger à NOTRE nom — et elle a raison de le faire, c'est notre nom qui est muet.
    # Aucune règle ne peut deviner qu'un tag sans qualificatif désigne la petite variante :
    # c'est exactement ce que ce dictionnaire existe pour porter.
    'ollama:deepseek-coder-v2:latest': 'deepseek-coder-v2-lite',
    'proposed:ollama:deepseek-coder-v2:latest': 'deepseek-coder-v2-lite',
    # 2026-09-02 : le tag Ollama `bge-m3` EST `BAAI/bge-m3` (la bibliothèque Ollama le
    # cite comme origine). `_identity` rejette « m3 » (famille d'une lettre — garde du
    # 19/08 contre les parasites), donc sans alias le modèle du RAG n'aurait jamais de banc.
    'ollama:bge-m3:latest': 'BAAI/bge-m3',
    # 2026-10-10, MESURÉ : le GGUF Ollama ne nomme pas son origine (`general.*` sans
    # `base_model` ni `source`) mais ses paramètres sont ceux de `zai-org/GLM-OCR` à l'unité
    # près : 673 285 632 (texte) + 434 120 192 (vision) = 1 325 258 240 (total HF) moins la
    # couche MTP (`num_nextn_predict_layers: 1`, que llama.cpp n'embarque pas) — couche
    # décodeur + `eh_proj` + normes + copies d'embedding et de tête = 217 852 416 exactement.
    'ollama:glm-ocr:latest': 'zai-org/GLM-OCR',
    # 2026-10-10, confirmé par Fabien : notre dépôt GGUF (`audio-cpp/MiniMax-Music3-GGUF`)
    # déclare `base_model: MiniMaxAI/MiniMax-Music3`, dont la carte nomme le modèle
    # « MiniMax Music 3 » (schéma d'architecture `music3.0`) — l'entrée d'AA « MiniMax Music
    # 3.0 ». AA mesure le service de l'éditeur ; le nôtre est quantifié Q8 (borne haute).
    'composer:minimax-music3': 'MiniMax Music 3.0',
    # 2026-11-06 (demande de Fabien : « complète au mieux les notes des modèles distants ») — deux
    # séries publiées en UNE seule taille, que le banc nomme sans elle : la règle des tailles
    # ASYMÉTRIQUES (`_compatible`) les refusait, à raison en général (`qwen3.5:4b` ne prend pas la
    # note de `qwen3.5-max`). Ici l'égalité est un fait : la ligne d'Albert déclare le dépôt
    # `mistralai/Mistral-Small-3.2-24B-Instruct-2506` (`platform_ref`), seule publication de la
    # série 3.2, et l'Arena la date du même « 2506 » ; ILaaS nomme son Mistral Small 4 « 119b »,
    # et AA n'en note qu'UNE entrée, sans aucune autre taille de la série (mesuré ce jour).
    'albert:mistral-small-3-2-24b-instruct-2506': 'Mistral Small 3.2 (2506)',
    'ilaas:mistral-small-4-119b': 'mistral-small-4',
    # 2026-11-06, MESURÉ sur l'abonnement par le chemin de WAMA (`claude_code.prepare`, sans
    # `--effort`, demande de Fabien) : les lignes de Claude Code sont des ALIAS du CLI, sans nom ni version —
    # aucune identité, aucune note. Le modèle servi se lit dans la réponse (`modelUsage`) :
    # `opus` et `default` → claude-opus-5-5, `sonnet` → claude-sonnet-5-5, `fable` →
    # claude-fable-5-1. L'effort est celui des réglages que lit le CLI (`--debug` : le fichier
    # `settings.json` du compte de la machine, `effortLevel: high`), corroboré par la réflexion
    # sur une même question — Opus : défaut 395 jetons, high 349, low 178, max 2 131 ; Fable :
    # 329 / 346 / 204 ; Sonnet : 245 / 272 / 175. Une entrée d'AA par ligne, donc l'égalité de
    # slug (l'Arena, qui les nomme autrement, n'y entre pas). ⚠ Deux faits datés : un alias suit le
    # dernier modèle, et l'effort suit ce fichier — se remesurent après une sortie de modèle ou un
    # changement de réglage (`llm_gateway_check --provider claude_code --user <compte> --live` dit
    # le modèle servi).
    'claude_code:opus': 'claude-opus-5-5-high',
    'claude_code:default': 'claude-opus-5-5-high',
    'claude_code:sonnet': 'claude-sonnet-5-5-high',
    'claude_code:fable': 'claude-fable-5-1-high',
}

#: VARIANTE SERVIE, confirmée par une mesure : model_key → le mot qui qualifie la variante que la
#: source exécute réellement (effort de raisonnement, mode). Lue au seul CHOIX DE VARIANTE
#: (`_choose_variant`), jamais à l'appariement : un `ALIAS` apparierait par égalité de slug dans
#: TOUTES les sources, et le modèle y perdrait les bancs qui le nomment autrement (l'Arena écrit
#: « Qwen3.8-27B »). Chaque ligne se justifie, comme un alias.
SERVED_VARIANT: dict[str, str] = {
    # 2026-10-31, mesuré : ILaaS raisonne par défaut (`reasoning_content`, `reasoning_tokens`)
    # et refuse un effort inconnu en nommant le sien — « Supported types are xhigh (default),
    # medium, and low ». WAMA ne lui envoie aucun effort hors d'un `think=False` explicite (une
    # sortie JSON, ou l'assistant sous le cran Qualité de son curseur : « none »,
    # `ExternalSource.lowest_reasoning_effort`, 2026-11-02) : la variante servie quand il réfléchit
    # est « Qwen3.8 27B (Xhigh) » (20,1 en AA v5), pas « (Low) » (15,7), que la similarité de
    # chaîne retenait faute de qualificatif dans notre nom.
    'ilaas:qwen-3.8-27b': 'xhigh',
}

#: Clé de `benchmark_meta` : la date de la première synchro où aucune source ne notait plus la
#: ligne — sa note est gardée, PÉRIMÉE (`synchronize`). Une synchro qui la note à nouveau réécrit
#: la méta entière, la marque part avec.
STALE_KEY = 'stale_since'

# ── L'HISTORIQUE COURT des notes, et le PONT entre deux versions d'un classement ─────────────────
# Décision de Fabien, 2026-12-05. Artificial Analysis a publié la version 5 de son indice (138
# modèles, surtout les plus gros) et retiré la version 4 (570) : les modèles absents de la v5 ont
# gardé leur note v4, marquée (`STALE_KEY`, décision du 2026-11-02 : la retirer ferait perdre leur
# note à beaucoup de modèles). Mais chaque synchro RÉÉCRIVAIT la méta : la v4 d'un modèle passé en
# v5 était perdue, et rien ne permettait plus de relier les deux échelles. Mesuré le 05/12 : aucune
# sauvegarde de la base n'est antérieure au 26/11 (dix gardées, en local comme sur le NAS), donc
# aucun modèle ne porte les deux notes — le pont v4 → v5 n'est pas mesurable. Il le sera au
# prochain changement de version : l'historique garde désormais la DERNIÈRE note vue sur chaque
# échelle (une version de classement = une échelle), avec sa date. Pas toutes les notes.

#: Clé de `benchmark_meta` : `{échelle: {value, at, direction, population, percentile_rank,
#: population_range}}` — la dernière note vue sur chaque échelle, et le jour où on l'a vue.
HISTORY_KEY = 'history'
#: Ce qu'une entrée d'historique garde d'une note (avec `at`, sa date).
HISTORY_FIELDS = ('value', 'direction', 'population', 'percentile_rank', 'population_range')
#: Clé de `benchmark_meta` : la note RETIRÉE d'un modèle convertie vers une échelle actuelle,
#: ESTIMÉE (`bridge_retired_notes`) — avec ce qui la fonde (paires, corrélation).
BRIDGED_KEY = 'bridged'
#: Un pont ne se pose que sur assez de modèles notés des deux côtés…
BRIDGE_MIN_PAIRS = 8
#: … et seulement si les deux échelles les rangent dans le même ordre, ou presque (corrélation
#: linéaire). En dessous, la conversion inventerait une équivalence que les données ne montrent pas.
BRIDGE_MIN_CORRELATION = 0.8


#: Mots qui nomment un TIRAGE d'un modèle, pas le modèle — écartés de la famille (cf.
#: `_with_prefix`). Liste volontairement COURTE : chaque entrée doit être un mot qui ne
#: distingue jamais deux modèles différents. `lite`, `mini` ou `turbo` n'y sont PAS — ceux-là
#: désignent bien des modèles distincts (« DeepSeek Coder V2 Lite » ≠ « DeepSeek-Coder-V2 »).
CONDITIONING_WORDS = {'base', 'instruct', 'chat', 'it'}

#: Marqueurs d'ADD-ON non autonome dans un identifiant : jamais un banc (cf. `_local_categories`).
ADD_ONS = ('lora', 'adapter', 'controlnet')


class SourceUnavailable(Exception):
    """Réseau/clé/format absents — la source est SKIPPÉE, jamais un score partiel inventé."""


#: Durée de vie du cache disque d'une SOURCE (2026-10-10). Le banc d'un modèle se synchronise
#: désormais à son INSTALLATION : sans cache, chaque installation relirait toutes les sources — le
#: quota gratuit d'AA (cf. `AA_MAX_PAGES`) n'y survivrait pas, et un leaderboard ne bouge pas à
#: l'heure. Même dossier que le cache MTEB (`logs/benchmarks/`). Le cache n'est lu que sur
#: demande (`synchronize(cache='read')`) : par défaut rien ne change, tests compris.
SOURCE_CACHE_HOURS = 24
CACHE_MODES = ('off', 'read', 'refresh')


def _source_cache_path(key: str) -> Path:
    from django.conf import settings
    p = Path(settings.BASE_DIR) / 'logs' / 'benchmarks' / f'source_{key}.json'
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _with_tuples(by_category: dict) -> dict:
    """Le JSON rend les identités en LISTES ; `_compatible` compare des TUPLES (`(3, 6) != [3, 6]`)."""
    for entries in by_category.values():
        for e in entries:
            ident = e.get('identity')
            if ident is not None:
                e['identity'] = (ident[0], tuple(ident[1]), ident[2])
    return by_category


def _load_source(source: dict, cache: str = 'off'):
    """`(par_catégorie, motifs)` d'une source. `cache` : `off` = le chargeur, rien d'écrit (le
    comportement d'avant) ; `read` = le cache s'il a moins de `SOURCE_CACHE_HOURS`, sinon le
    chargeur puis l'écriture ; `refresh` = le chargeur puis l'écriture (synchro planifiée, bouton).
    Une source INDISPONIBLE lève comme avant : un cache périmé n'est jamais servi à sa place."""
    path = _source_cache_path(source['key']) if cache != 'off' else None
    if cache == 'read':
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            if time.time() - float(data['at']) < SOURCE_CACHE_HOURS * 3600:
                return _with_tuples(data['by_category']), data.get('reasons') or {}
        except (OSError, ValueError, KeyError, TypeError):
            pass
    by_category, reasons = source['loader']()
    if path is not None:
        try:
            path.write_text(json.dumps({'at': time.time(), 'by_category': by_category,
                                        'reasons': reasons}, default=str), encoding='utf-8')
        except OSError:
            pass
    return by_category, reasons


# ── Identité (les sources parlent des noms différents) ───────────────────────────────────

def _with_prefix(word: str, segments: list, i: int) -> str:
    """
    Famille COMPLÈTE quand elle est détectée sous forme éclatée : le mot porteur PRÉCÉDÉ des
    segments alphabétiques qui l'introduisent, concaténés SANS séparateur.

    ⚠ CORRIGE UN FAUX APPARIEMENT MESURÉ (2026-08-19) : `qwen-image-2` et `GPT Image 2 (high)`
    donnaient tous deux la famille « image » — un MOT COMMUN, pas une identité — et se sont
    appariés (l'imager local a hérité de l'indice 1369 de GPT Image 2). En rendant
    « qwenimage » ≠ « gptimage », l'appariement disparaît au lieu d'être faux.

    Concaténation SANS tiret pour que les graphies des deux sources convergent :
    `hunyuan-image-2.1` (local) et `HunyuanImage 2.1` (AA) donnent tous deux « hunyuanimage »
    — cet appariement-là, correct, devait être PRÉSERVÉ.

    ⚠ Les mots de CONDITIONNEMENT sont écartés (2026-09-01) : `stable-diffusion-xl-base-1.0`
    (notre dépôt) donnait « stablediffusionxlbase » là où AA dit « stablediffusionxl » —
    un seul mot d'écart faisait rater un appariement juste. `base`, `instruct`, `chat` ne
    nomment pas un MODÈLE, ils nomment un tirage de ce modèle ; la famille ne doit pas en
    dépendre. Écarté seulement s'il RESTE un mot : « base » seul reste « base ».
    """
    prefix = []
    j = i - 1
    while j >= 0 and re.fullmatch(r'[a-z]{2,}', segments[j]):
        prefix.insert(0, segments[j])
        j -= 1
    words = [x for x in prefix + [word] if x not in CONDITIONING_WORDS]
    return ''.join(words or [word])


#: Paliers qui désignent la variante HÉBERGÉE d'un éditeur (API), jamais des poids qu'on installe.
#: Liste FERMÉE à dessein, à l'inverse de `_words` : ce ne sont pas des qualificatifs de
#: variante mais des niveaux de service. Un nom local qui les porte les garde compatibles.
HOSTED_TIERS = frozenset({'pro', 'max', 'ultra', 'plus', 'premium'})


def _core_name(name: str) -> str:
    """Un nom sans ses PARENTHÈSES : chez AA et l'Arena, elles qualifient la VARIANTE servie
    — effort de raisonnement (« Claude Opus 5.5 (Max, Default Fallback) », « Qwen3.8 27B
    (Xhigh) »), mode (« Mistral Small 4 (Reasoning) »), date (« Mistral Medium 3.1 (2508) ») —,
    pas le modèle. Mesuré le 2026-11-06 : toute la série Claude 5 (AA et Arena) restait sans
    banc, ses efforts lus comme des mots étrangers et « Max » comme un palier commercial. Le
    CHOIX de variante, lui, les relit (`_choose_variant`, `SERVED_VARIANT`) — inchangé : sans
    variante servie déclarée, la valeur la pire. De NOTRE côté, les parenthèses d'un nom
    d'agrégateur sont un routage (« GLM 5.3 (batch) »)."""
    return re.sub(r'\([^)]*\)', ' ', name or '')


def _model_words(name: str) -> set:
    """Les mots qui QUALIFIENT le modèle dans un nom : sans ses parenthèses (`_core_name`), sans le
    préfixe d'éditeur d'un agrégateur (« Z.ai: GLM 5.3 Prime », « Google: Gemma 4 31B » — les noms
    d'OpenRouter) ni la source d'une clé de catalogue (« ollama:… »), sans les mots de tirage
    (`CONDITIONING_WORDS`) ni le pointeur `latest`."""
    core = re.sub(r'^[^:]{1,40}:\s+', '', _core_name(name))       # « Éditeur: Modèle »
    core = re.sub(r'^[a-z0-9_]+:(?=\S)', '', core)                  # « source:modèle »
    return _words(core) - CONDITIONING_WORDS - {'latest'}


def _words(text: str) -> set:
    """
    Jetons PUREMENT alphabétiques (≥ 2 lettres) d'un nom — les mots qui QUALIFIENT la variante.

    Volontairement générique plutôt qu'une liste fermée de qualificatifs : une liste figée
    aurait raté « coder » (mesuré le 2026-08-19 — voir `_choose_variant`) et aurait dérivé
    à chaque nouvelle série. Les jetons alphanumériques (`qwen3`, `30b`, `a3b`, `2507`) sont
    écartés : ils portent famille/taille/date, déjà traitées par l'identité.
    """
    return {j for j in re.split(r'[^a-z]+', (text or '').lower()) if len(j) >= 2}


def _choose_variant(local_name: str, candidates: list, key, direction: str = 'higher'):
    """
    LA variante qui correspond au modèle local parmi des candidats déjà compatibles.

    ⚠ CORRIGE DEUX ERREURS MESURÉES LE 2026-08-19, toutes deux dues à `max(valeur)` :
      • `flux-1-dev` recevait l'indice de **FLUX.1 Kontext [max]** (1141) alors que
        **FLUX.1 [dev]** (1041) était dans la même liste — prendre le meilleur score d'une
        famille flatte systématiquement nos poids locaux, qui sont la variante ouverte
        (dev/schnell), jamais la variante frontière ;
      • `qwen3-coder:30b` recevait 14,6 (« Qwen3 30B A3B 2507 Reasoning ») parmi **9**
        candidats compatibles — l'identité famille+version+taille ne distingue pas Coder,
        VL et Omni — alors que « Qwen3 Coder 30B A3B Instruct » (13,6) est LE bon.

    Départage : (1) mots COMMUNS avec le nom local (« coder » ↔ « Coder ») ; (2) à égalité,
    moins de mots ÉTRANGERS (« Omni », « Kontext » absents du nom local) ; (3) similarité de
    chaîne ; (4) en dernier recours la valeur la PIRE — conservateur, cohérent avec la
    règle « null plutôt que plausible » du module. « Pire » dépend du SENS de l'échelle :
    la plus basse pour un score, la plus HAUTE pour un taux d'erreur (`sens='bas'`).
    """
    from difflib import SequenceMatcher
    if len(candidates) == 1:
        return candidates[0]
    # Nos parenthèses sont un ROUTAGE d'agrégateur (« GLM 5.3 (batch) », « (free) ») : sans
    # `_core_name`, la même série recevait deux notes (23,1 et 31,7, mesuré le 2026-11-06).
    local_name = _core_name(local_name)
    flat = re.sub(r'[^a-z0-9]+', ' ', (local_name or '').lower())
    local_words = _words(local_name)
    sign = 1.0 if direction == 'lower' else -1.0

    def rank(e):
        name = re.sub(r'[^a-z0-9]+', ' ', (e.get('name') or '').lower())
        words = _words(e.get('name'))
        return (len(local_words & words), -len(words - local_words),
                SequenceMatcher(None, flat, name).ratio(), sign * float(key(e) or 0))

    return max(candidates, key=rank)


#: Le jeton des paramètres ACTIFS d'un MoE dans un nom (« 35b-a3b », « Qwen3.5 397B A17B ») — lu par
#: l'identité d'appariement (`_identity`) et par la taille d'un nom (`name_params`).
ACTIVE_PARAMS = re.compile(r'a(\d+(?:\.\d+)?)b')
#: Un jeton de TAILLE totale, en milliards ou en millions (« 35b », « 0.6b », « 470m »).
TOTAL_PARAMS = re.compile(r'(\d+(?:\.\d+)?)([bm])')


def name_params(text: str) -> tuple:
    """`(totaux, actifs)` en milliards que le NOM d'un modèle publie — « Qwen3-VL-235B-A22B » →
    `(235.0, 22.0)`, « parakeet-tdt-0.6b-v2 » → `(0.6, None)`, « niagara-84m » → `(0.084, None)`,
    `(None, None)` sans taille. Mêmes jetons que l'identité d'appariement (`_identity`, qui n'en
    garde qu'une taille) ; le premier jeton de taille est le total. Un « actif » qui n'est pas sous
    le total n'en est pas un. Lu par le calibrage des caractéristiques (`model_quality.
    characteristics_calibration`) et par la fiche d'un modèle Ollama (le tag « 35b-a3b » DÉCLARE
    ses actifs)."""
    flat = re.sub(r'[\s_]+', '-', (text or '').strip().lower())
    flat = re.sub(r'(?<=[a-z])\.(?=\d)', '-', flat)
    total = active = None
    for seg in (s for s in re.split(r'[:/()\[\],-]', flat) if s):
        m = ACTIVE_PARAMS.fullmatch(seg)
        if m:
            active = active if active is not None else float(m.group(1))
            continue
        m = TOTAL_PARAMS.fullmatch(seg)
        if m and total is None:
            total = float(m.group(1)) / (1000.0 if m.group(2) == 'm' else 1.0)
    if active is not None and (total is None or active >= total):
        active = None
    return total, active


def _identity(text: str):
    """
    'qwen3.6:35b' / 'qwen3-6-35b-a3b' / 'Qwen3.6 35B A3B' / 'Gemma 4 31B' / 'veo-3.1'
        → ('qwen', (3,6), 35.0) · ('gemma', (4,), 31.0) · ('veo', (3,1), None) · … ou None.

    Famille+version par `decompose` (brique du « successeur de famille »), étendue aux formes
    éclatées ('gemma-4', 'qwen3-6') ; taille = premier jeton `<n>b` (via `_milliards`),
    OPTIONNELLE (les modèles média n'en publient pas). Sans famille+version : None.
    """
    flat = re.sub(r'[\s_]+', '-', (text or '').strip().lower())
    # « FLUX.1-schnell » / « FLUX.2-dev » : la version suit la famille après un POINT. Ni
    # `decompose('flux.1')` ni la forme éclatée ne la lisaient → aucune identité pour toute
    # la famille FLUX sous son nom HF (mesuré le 02/09 : 5 candidats « sans identité »
    # alors que `flux-1-dev`, écrit avec un tiret, s'appariait). Le point entre une LETTRE
    # et un CHIFFRE devient un tiret ; `qwen3.6` ou `v1.5` (chiffre.chiffre) sont intacts.
    flat = re.sub(r'(?<=[a-z])\.(?=\d)', '-', flat)
    segments = [s for s in re.split(r'[:/-]', flat) if s]
    fam = ver = size = active = None
    i = 0
    while i < len(segments):
        seg = segments[i]
        if fam is None:
            d = decompose(seg)
            # ⚠ Familles PARASITES (1er dry-run 19/08) : 'm3' → ('m',(3,)), 'v2' → ('v',(2,))
            # appariaient bge-m3 et deepseek-coder-v2 à n'importe quoi. Une famille d'une
            # lettre n'est pas une identité → rejetée.
            if d and len(d[0]) >= 2:
                fam, ver = d
            elif (re.fullmatch(r'[a-z]{2,}', seg) and i + 1 < len(segments)
                  and re.fullmatch(r'\d+(?:\.\d+)*', segments[i + 1])):
                fam = _with_prefix(seg, segments, i)
                i += 1
                ver = tuple(int(x) for x in segments[i].split('.'))
            elif (re.fullmatch(r'v\d+(?:\.\d+)*', seg) and i > 0
                  and re.fullmatch(r'[a-z]{2,}', segments[i - 1])):
                # 'stable-diffusion-v1-5' : 'v1' = marqueur de VERSION du mot précédent.
                fam = _with_prefix(segments[i - 1], segments, i - 1)
                ver = tuple(int(x) for x in seg[1:].split('.'))
            if fam is not None:
                while i + 1 < len(segments) and segments[i + 1].isdigit():
                    i += 1
                    ver = ver + (int(segments[i]),)
                i += 1
                continue
        if size is None:
            t = _milliards(seg)
            if t is not None:
                size = t
            elif active is None:
                m = ACTIVE_PARAMS.fullmatch(seg)
                active = float(m.group(1)) if m else None
        i += 1
    if not fam or not ver:
        return None
    # « A14B » SEUL (Wan 2.2 A14B, arène `wan-v2.2-a14b`) : la seule taille publiée est celle
    # des paramètres ACTIFS. L'ignorer rendait la taille inconnue, donc compatible avec toute
    # taille — et le 5B prenait l'Elo d'arène du 14B (mesuré le 2026-09-23). Elle ne sert
    # qu'en l'absence de taille totale : « 35b-a3b » garde 35.
    return fam, ver, size if size is not None else active


def _compatible(a, b, size_required=False, local_name='', third_party_name=''):
    """
    Identités appariables : même famille+version ; tailles égales si les DEUX existent.

    `taille_requise` (catégorie LLM) — trois cas, et c'est la SYMÉTRIE qui tranche :

    • tailles ASYMÉTRIQUES (l'un la publie, l'autre non) → refus. C'est le cas d'origine
      (1er dry-run 19/08) : `qwen3.5:4b` prenait l'Elo de `qwen3.5-max-preview` et
      `qwen3.8:27b` celui de `qwen3.8-max` — des variantes API frontière sans taille
      publiée, qui ne sont jamais nos poids locaux.
    • tailles ABSENTES DES DEUX CÔTÉS → ce sont les QUALIFICATIFS qui décident. L'ancienne
      règle refusait en bloc et tuait des appariements EXACTS (« Mistral Medium 3.5 »,
      « Nemotron 3.5 Lightning », « DeepSeek-Coder-V2 » portent LITTÉRALEMENT notre nom).
      Mais l'accepter en bloc est pire — mesuré le 2026-09-01 : `qwen3-embedding:latest`
      captait alors l'indice de « Qwen3 Max ». *Une garde binaire sur une question qui ne
      l'est pas se trompe dans les deux sens.* `_identity` jette les qualificatifs
      (famille+version+taille seulement) ; c'est pourtant « embedding » vs « max » qui
      distingue ces deux modèles. On exige donc qu'aucun mot ÉTRANGER ne vienne du tiers.
    • tailles présentes des deux côtés → elles doivent être égales (inchangé).

    Les modalités média gardent la taille optionnelle (les modèles image/vidéo n'en publient
    pas) : `taille_requise` est faux pour elles, rien de ce qui précède ne s'y applique.
    """
    if a is None or b is None or a[0] != b[0] or a[1] != b[1]:
        return False
    # Les qualificatifs de VARIANTE (entre parenthèses) ne font pas un autre modèle (`_core_name`).
    third_party_name = _core_name(third_party_name)
    # Un palier COMMERCIAL côté tiers (« LTX-2.3 Pro », « … Max ») que le nom local ne porte
    # pas désigne la variante hébergée par l'API de l'éditeur, pas nos poids ouverts — relevé le
    # 2026-09-23 : `Lightricks/LTX-2.3` et `-2.5` prenaient l'Elo de leur version « Pro ». Même
    # famille que la règle des mots étrangers des LLM ci-dessous, mais pour TOUTES les
    # catégories et limitée à ces paliers : un média ne publie pas de taille, donc rien d'autre
    # ne l'aurait écarté.
    if (_words(third_party_name) & HOSTED_TIERS) - _words(local_name):
        return False
    if size_required:
        if (a[2] is None) != (b[2] is None):
            return False
        if a[2] is None:
            # Aucun mot ÉTRANGER, dans les DEUX sens (2026-11-06). La règle ne regardait que ceux du
            # tiers : « GLM 5.3 Prime », « FlashX » et « FlashX Legal » d'OpenRouter prenaient la
            # note du GLM 5.3 de base — un mot de NOTRE nom absent du tiers désigne, lui aussi, un
            # autre modèle. Chaque sens a son nom : contre le tiers, le nôtre ENTIER (son préfixe
            # d'éditeur couvre l'« Amazon » d'« Amazon Nova Lite ») ; contre le nôtre, ses seuls
            # mots de modèle (`_model_words`). `latest` est un pointeur de tag Ollama.
            third_words, local_words = _words(third_party_name), _words(_core_name(local_name))
            if (third_words - local_words - {'latest'}) or (_model_words(local_name) - third_words):
                return False
    return a[2] is None or b[2] is None or a[2] == b[2]


def _match(local_ident, entries, size_required=False, local_name=''):
    """Candidats compatibles, les tailles EXACTES d'abord (jamais un score moyen)."""
    c = [e for e in entries
         if _compatible(local_ident, e['identity'], size_required,
                         local_name, e.get('name') or '')]
    exact = [e for e in c if local_ident and e['identity'][2] == local_ident[2]]
    return exact or c


def _match_alias(target: str, entries):
    """Entrées dont le slug OU le nom vaut EXACTEMENT `cible` (comparaison normalisée)."""
    def normalize(s):
        return re.sub(r'[\s_]+', '-', (s or '').strip().lower())
    c = normalize(target)
    return [e for e in entries if normalize(e.get('slug')) == c or normalize(e.get('name')) == c]


# ── Identité par DÉPÔT (2026-10-10) ───────────────────────────────────────────────────────
# L'identité « famille + version » (`_identity`) est née pour les LLM (`qwen3.6`, `gemma4`) : un
# modèle média nommé sans version (`kokoro`, `doctr`, `vibevoice-asr`, `canary-1b-v2`…) n'en a
# pas, et ne s'appariait JAMAIS — 20 modèles installés sur ~160 le 2026-10-10 — alors que des
# sources publient l'identifiant EXACT de son dépôt (Open ASR : `nvidia/canary-1b-v2` ; MTEB :
# `BAAI/bge-m3`) et que nos modèles portent leur dépôt (`platform_ref`). Une ÉGALITÉ d'identifiant n'est pas une
# heuristique : c'est le même artefact, comme un `ALIAS` confirmé. Elle passe donc AVANT la
# famille + version, source par source ; celle-ci reste intacte pour les sources sans dépôt.

def _repo_id(text: str) -> str:
    """`org/modèle` en minuscules, ou '' — l'identifiant exact d'un dépôt, rien d'approché."""
    t = (text or '').strip().lower()
    return t if re.fullmatch(r'[a-z0-9][\w.-]*/[\w.-]+', t) else ''


def _local_repos(m) -> set:
    """Dépôts que la ligne du catalogue DÉCLARE : son `platform_ref` Hugging Face, le modèle
    canonique d'une quantification (`quantized_base` — un GGUF EST ce modèle, borne haute), clé
    d'une ligne découverte ou proposée sur le Hub. Jamais déduits d'un nom.

    Et le POIDS publié sur GitHub (2026-10-29) : `owner/repo/<fichier>`, son dépôt
    (`external_sources.github_repo`) et le fichier que la ligne SERT (le dernier segment de sa clé,
    `model_keys.backend_model_id` — `anonymizer:yolo:yolo11n.pt` → `ultralytics/assets/yolo11n.pt`).
    Deux faits déclarés, pas une ressemblance : c'est l'identité qu'un tableau d'auteur nomme."""
    from wama.common.external_sources import github_repo
    from wama.common.utils.model_keys import backend_model_id
    out = {_repo_id(r) for r in m.hub_repos()}
    key = m.model_key or ''
    for prefix in ('huggingface:', 'proposed:hf:'):
        if key.startswith(prefix):
            out.add(_repo_id(key[len(prefix):]))
    repo = github_repo(m.platform_ref)
    if repo and ':' in key:
        out.add(f'{repo}/{backend_model_id(key)}'.lower())
    out.discard('')
    return out


def _match_repo(repos: set, entries):
    """Entrées dont le dépôt publié est EXACTEMENT l'un des nôtres."""
    return [e for e in entries if e.get('repo') and e['repo'] in repos] if repos else []


# ── Sources ──────────────────────────────────────────────────────────────────────────────

def _http_json(url: str, headers: dict | None = None, timeout: int = 45):
    import requests
    r = requests.get(url, headers=headers or {}, timeout=timeout)  # trust_env : proxy UGE
    r.raise_for_status()
    return r.json()


#: Garde-fou de la pagination AA : le quota gratuit est de 100 requêtes par 24 h, partagé
#: par toutes les clés de l'organisation — une réponse qui annoncerait `has_more` sans fin
#: ne doit pas le consommer.
AA_MAX_PAGES = 20


def _aa_entries(path: str, key: str) -> tuple:
    """`(entrées, version)` d'un endpoint AA, pages comprises (`pagination.has_more`) — `version`
    est celle de l'indice que la réponse DÉCLARE (`intelligence_index_version`), None sinon."""
    entries, version = [], None
    for page in range(1, AA_MAX_PAGES + 1):
        url = f"{AA_BASE}/{path}" + (f"?page={page}" if page > 1 else '')
        data = _http_json(url, headers={'x-api-key': key})
        entries.extend(data.get('data') or [])
        version = version or data.get('intelligence_index_version')
        if not (data.get('pagination') or {}).get('has_more'):
            break
    return entries, version


def aa_scale(spec: dict, version=None) -> str:
    """L'échelle d'une catégorie AA, VERSIONNÉE quand la réponse déclare la version de son indice.

    Mesuré le 2026-10-30 : AA est passé à l'Intelligence Index v5 — 73 modèles notés sur la
    nouvelle version, les ~500 autres à `null`. Sous un seul nom d'échelle, les valeurs v4 (synchro
    du 28/10, population 570) et v5 (synchro du 30/10, population 73, surtout des modèles
    frontière) se comparaient comme une même mesure : qwen3.8 27B tombait au 11ᵉ centile et le
    tirage de l'assistant lui préférait gemma-4-31b à curseur qualité 100 (question de Fabien).
    Deux versions d'un indice sont deux échelles — la règle des échelles s'applique sans exception."""
    return f"{spec['aa_scale']}_v{version}" if version else spec['aa_scale']


def load_aa():
    """{'categorie': [{'nom','slug','valeur','echelle','identite'}]} ; motifs par catégorie."""
    key = os.environ.get(AA_KEY_ENV, '').strip()
    if not key:
        raise SourceUnavailable(
            f"clé absente ({AA_KEY_ENV} dans .env — gratuite : artificialanalysis.ai/data-api)")
    by_category, reasons = {}, {}
    for cat, spec in CATEGORIES.items():
        if not spec.get('aa'):
            continue        # AA ne couvre pas cette catégorie : ni requête, ni motif
        try:
            entries, version = _aa_entries(spec['aa'], key)
        except Exception as e:
            reasons[cat] = f'endpoint AA indisponible : {e}'
            continue
        out = []
        for m in entries:
            ev = m.get('evaluations') or {}
            v = ev.get(spec['aa_field'], m.get(spec['aa_field']))
            ident = _identity(m.get('slug') or m.get('name') or '')
            if v is None or ident is None:
                continue    # null plutôt que plausible
            # Sous-indices PAR DOMAINE : « le meilleur » dépend de ce qu'on demande
            # (qwen3.8 = 52,0 en général, 68,1 en coding). Même requête, coût nul ;
            # consommés par `select_model(benchmark_family='coding')`.
            sub_scores = {key[len('artificial_analysis_'):-len('_index')]: val
                    for key, val in ev.items()
                    if key.startswith('artificial_analysis_') and key.endswith('_index')
                    and key != f"artificial_analysis_{spec['aa_field'].split('_')[-1]}"
                    and val is not None}
            sub_scores.pop('intelligence', None)      # déjà porté par `benchmark_index`
            out.append({'name': m.get('name', ''), 'slug': m.get('slug', ''),
                        'value': float(v), 'scale': aa_scale(spec, version), 'identity': ident,
                        'family_scores': sub_scores,
                        # La date de SORTIE publiée (2026-12-21) : une tâche du banc du code d'avant
                        # elle a pu être vue à l'entraînement (`code_bench.released_on`).
                        **({'release_date': str(m['release_date'])[:10]} if m.get('release_date') else {})})
        if out:
            by_category[cat] = out
        else:
            reasons[cat] = 'réponse vide ou sans entrée identifiable'
    if not by_category:
        raise SourceUnavailable('AA : ' + ' ; '.join(f'{c}: {m}' for c, m in reasons.items()))
    return by_category, reasons


def load_arena():
    """
    {'categorie': [{'nom','elo','votes','identite'}]} depuis le dataset HF officiel
    (CC-BY-4.0). Parquet `latest` par modalité, lignes `category == 'overall'` du dernier
    `leaderboard_publish_date`. Un sous-ensemble manquant est un motif, pas un échec global.
    """
    try:
        from huggingface_hub import hf_hub_download
        import pandas as pd
    except ImportError as e:
        raise SourceUnavailable(f'outillage absent ({e})')
    by_category, reasons = {}, {}
    for cat, spec in CATEGORIES.items():
        subset = spec.get('arena')
        if not subset:
            continue
        try:
            p = hf_hub_download(ARENA_DATASET, f'{subset}/latest-00000-of-00001.parquet',
                                repo_type='dataset')
            df = pd.read_parquet(p)
        except Exception as e:
            reasons[cat] = f'parquet {subset} indisponible : {e}'
            continue
        if 'category' in df.columns:
            df = df[df['category'] == 'overall']
        if 'leaderboard_publish_date' in df.columns and len(df):
            df = df[df['leaderboard_publish_date'] == df['leaderboard_publish_date'].max()]
        out = []
        for _, r in df.iterrows():
            ident = _identity(str(r.get('model_name') or ''))
            if ident is None or r.get('rating') is None:
                continue
            # L'ÉCART-TYPE que l'Arena publie (`variance`, 2026-12-24) : la règle d'égalité du tirage
            # le lit (`unified_index.noise_ties`) — deux notes plus proches que lui ne se distinguent pas.
            variance = r.get('variance')
            out.append({'name': str(r['model_name']), 'elo': float(r['rating']),
                        'votes': int(r['vote_count']) if r.get('vote_count') else None,
                        'se': (round(float(variance) ** 0.5, 3)
                               if variance is not None and float(variance) > 0 else None),
                        'identity': ident})
        if out:
            by_category[cat] = out
        else:
            reasons[cat] = f'{subset} : aucune entrée identifiable'
    if not by_category:
        raise SourceUnavailable('Arena : ' + ' ; '.join(f'{c}: {m}' for c, m in reasons.items()))
    return by_category, reasons


def load_open_asr():
    """
    {'categorie': [{'nom','slug','wer','identite','rtfx','licence','taille_b','jeux'}]}
    depuis les CSV de résultats de l'Open ASR Leaderboard (Hub, `OPEN_ASR_DATASETS`).

    Forme RÉELLE des fichiers (sondée le 2026-09-02, pas supposée) :
      • `english_short_latest.csv` : `model`, `avg` (WER moyen), `RTFx`, `License`,
        `Size (B)`, puis un couple `<jeu> WER` / `<jeu> RTFx` par corpus ;
      • `multilingual_fr.csv` : `model`, `RTFx`, `FLEURS WER`, `MCV WER`, `MLS WER` — PAS de
        moyenne publiée : on la calcule (macro-moyenne des colonnes `* WER` présentes) et on
        garde chaque jeu en meta pour que la valeur reste RETRAÇABLE.
    `open_asr_valeur` (CATEGORIES) nomme la colonne de valeur ; None = moyenne calculée.

    Identité : le dernier segment de `org/modele` (comme le `slug` AA). `Qwen3-ASR-1.7B-hf`
    → ('qwen', (3,), 1.7) — le suffixe `-hf` est un mot ÉTRANGER que `_choose_variant`
    pénalise, pas une identité différente. `parakeet-tdt-0.6b-v2` n'a pas d'identité lisible
    (version après la taille) : sauté, comme toute entrée sans identité — null plutôt que
    plausible.
    """
    try:
        from huggingface_hub import hf_hub_download
        import pandas as pd
    except ImportError as e:
        raise SourceUnavailable(f'outillage absent ({e})')
    by_category, reasons = {}, {}
    for cat, spec in CATEGORIES.items():
        dataset = spec.get('open_asr')
        if not dataset:
            continue
        repo, file = OPEN_ASR_DATASETS[dataset]
        try:
            df = pd.read_csv(hf_hub_download(repo, file, repo_type='dataset'))
        except Exception as e:
            reasons[cat] = f'CSV {dataset} indisponible : {e}'
            continue
        model_col = 'model' if 'model' in df.columns else 'model_id'
        value_col = spec.get('open_asr_value')
        wer_cols = [c for c in df.columns if c.endswith(' WER')]
        out = []
        for _, r in df.iterrows():
            name = str(r.get(model_col) or '').strip()
            if value_col:
                v = r.get(value_col)
            else:
                vals = [float(r[c]) for c in wer_cols if pd.notna(r.get(c))]
                v = sum(vals) / len(vals) if vals else None
            ident = _identity(name.rsplit('/', 1)[-1])
            # Une entrée sans identité famille + version reste lisible par son DÉPÔT (2026-10-10 :
            # `nvidia/canary-1b-v2`, `nvidia/parakeet-tdt-0.6b-v3` étaient jetés ici).
            repo = _repo_id(name)
            if name == '' or v is None or pd.isna(v) or (ident is None and not repo):
                continue
            datasets = {c[:-len(' WER')]: float(r[c]) for c in wer_cols if pd.notna(r.get(c))}
            size = r.get('Size (B)')
            rtfx = r.get('RTFx')
            out.append({'name': name, 'slug': name, 'repo': repo,
                        'wer': round(float(v), 3), 'identity': ident,
                        'rtfx': float(rtfx) if pd.notna(rtfx) and float(rtfx) > 0 else None,
                        'license': str(r['License']) if 'License' in df.columns and pd.notna(r.get('License')) else '',
                        'size_b': float(size) if pd.notna(size) else None,
                        'datasets': datasets})
        if out:
            by_category[cat] = out
        else:
            reasons[cat] = f'{dataset} : aucune entrée identifiable'
    if not by_category:
        raise SourceUnavailable('Open ASR : ' + ' ; '.join(f'{c}: {m}' for c, m in reasons.items()))
    return by_category, reasons


def load_hf_benchmarks():
    """
    {'catégorie': [entrées]} depuis le CLASSEMENT des jeux de référence OFFICIELS du Hub
    (2026-10-10) — `/api/datasets/<jeu>/leaderboard?task_id=<tâche>`, un appel par jeu déclaré
    (`CATEGORIES[…]['hf_bench']`).

    Pourquoi cette source : Hugging Face standardise les résultats d'évaluation dans les dépôts
    de modèles (`.eval_results/*.yaml` : jeu, sous-tâche, valeur, source, notes de protocole) et
    les agrège par jeu de référence. La liste des jeux officiels se lit par
    `/api/datasets?filter=benchmark:official` (49 le 2026-10-10 : olmOCR-Bench, MDPBench,
    ParseBench, Real5-OmniDocBench, Open ASR, MMLU-Pro, GPQA…). Le classement d'un jeu rend, pour
    chaque modèle, son DÉPÔT exact (`modelId`), la valeur, le SENS (`lower_is_better`), le
    drapeau `verified` et la source de la valeur — une population entière, pas un relevé.

    ⚠ Les valeurs sont DÉCLARÉES par les auteurs ou leurs relais (rapport technique, page de
    l'auteur), presque jamais vérifiées : `provenance` le dit par entrée (`verified` →
    'verified', sinon 'self_declared'), et le rang centile n'en est pas tiré (cf.
    `_benchmark_for_category`). Appariement par DÉPÔT seul : `identity` reste None, aucune
    famille + version n'est devinée sur un classement auto-déclaré.
    """
    import requests
    base = _base_url_of('huggingface')
    proxies = _proxies_for('huggingface')
    by_category, reasons = {}, {}
    for cat, spec in CATEGORIES.items():
        bench = spec.get('hf_bench')
        if not bench:
            continue
        dataset, task_id = bench
        try:
            r = requests.get(f'{base}/api/datasets/{dataset}/leaderboard',
                             params={'task_id': task_id}, proxies=proxies, timeout=45)
            r.raise_for_status()
            rows = r.json()
        except Exception as e:
            reasons[cat] = f'classement {dataset} indisponible : {e}'
            continue
        out = []
        for row in rows if isinstance(rows, list) else []:
            name = str(row.get('modelId') or '').strip()
            value = row.get('value')
            repo = _repo_id(name)
            if not repo or not isinstance(value, (int, float)):
                continue
            source = row.get('source') or {}
            out.append({'name': name, 'slug': name, 'repo': repo, 'identity': None,
                        'value': float(value), 'lower_is_better': bool(row.get('lower_is_better')),
                        'provenance': (PROVENANCE_VERIFIED if row.get('verified')
                                       else PROVENANCE_SELF_DECLARED),
                        'source_name': source.get('name') or '',
                        'source_url': source.get('url') or ''})
        if out:
            by_category[cat] = out
        else:
            reasons[cat] = f'{dataset} : classement vide ou sans dépôt lisible'
    if not by_category:
        raise SourceUnavailable('classements HF : ' + ' ; '.join(f'{c}: {m}' for c, m in reasons.items()))
    return by_category, reasons


# ── 2026-10-29 : les TABLEAUX OFFICIELS (Fabien : « pour 2, les tableaux officiels ») ───────────
# Mesuré ce jour : 111 modèles installés sans note ; ce que leurs AUTEURS publient en tableau en
# note une bonne part — la détection et ses métiers (docs d'Ultralytics), olmOCR-2 (sa fiche :
# le classement d'olmOCR-Bench sur le Hub ne le liste pas), la transcription française (Linagora).

#: Le classement français de Linagora (son dépôt : `external_sources.LINAGORA_RESULTS_REPO`) : le
#: commit FIGÉ (une note ne change pas en silence ; avancer le commit est un geste), les sept
#: jeux exigés (un modèle sans les sept n'est pas noté — règle de MTEB) et la métrique lue (WER
#: sans casse ni ponctuation).
LINAGORA_COMMIT = '3c051badbf2a12f15088392e573610f0618107bd'
LINAGORA_DATASETS = ('CommonVoice_max30', 'FLEURS_max30', 'MLS_Facebook_french_max30',
                     'SUMM-RE_max30', 'TEDX_fr_max30', 'Voxpopuli_max30', 'YouTubeFr_max30_split6')
#: L'auteur du banc publie aussi ses propres modèles : leur valeur est la sienne (auto-déclarée).
LINAGORA_OWN_PREFIX = 'linagora/'


def load_linagora_asr():
    """{'speech-to-text-fr-linagora': [entrées]} — moyenne des WER (sans casse ni ponctuation)
    des sept jeux français de chaque exécution, le dépôt EXACT lu dans son `metadata.json`
    (`model_info.hf`). Un même dépôt passé par deux décodeurs garde le MEILLEUR (LinTO : RNN-T et
    CTC) — c'est le modèle qu'on installe, pas son décodage. Indépendant : un seul harnais pour
    tous, sauf les modèles de Linagora eux-mêmes (auto-déclarés)."""
    import requests
    raw = f"{_base_url_of('linagora_asr')}/{LINAGORA_RESULTS_REPO}/{LINAGORA_COMMIT}"
    proxies = _proxies_for('linagora_asr')
    headers = {'Accept': 'application/vnd.github+json'}
    tok = _api_key('github_api').strip()
    if tok:
        headers['Authorization'] = f'Bearer {tok}'
    try:
        r = requests.get(f"{_base_url_of('github_api')}/repos/{LINAGORA_RESULTS_REPO}/git/trees/"
                         f"{LINAGORA_COMMIT}?recursive=1", headers=headers,
                         proxies=_proxies_for('github_api'), timeout=60)
        r.raise_for_status()
        tree = r.json().get('tree') or []
    except Exception as e:
        raise SourceUnavailable(f'Linagora : arbre illisible ({e})')
    runs = sorted({p.split('/')[3] for p in (e.get('path') or '' for e in tree)
                   if p.startswith('benchmarks/sota/results/') and p.endswith('/metadata.json')
                   and p.count('/') == 4})
    session = requests.Session()
    best = {}
    for run in runs:
        base = f'{raw}/benchmarks/sota/results/{run}'
        try:
            meta = session.get(f'{base}/metadata.json', proxies=proxies, timeout=45).json()
            repo = _repo_id((meta.get('model_info') or {}).get('hf') or meta.get('model') or '')
            if not repo:
                continue
            wers = {}
            for ds in LINAGORA_DATASETS:
                perf = session.get(f'{base}/performances/{ds}.json', proxies=proxies, timeout=45)
                if perf.status_code != 200:
                    break
                wers[ds] = float(perf.json()['wer_nocasepunc']['wer'])
        except Exception as e:
            logger.info("[linagora] %s illisible : %s", run, e)
            continue
        if len(wers) != len(LINAGORA_DATASETS):
            continue                      # sans les sept jeux : pas noté, jamais moyenné sur moins
        value = round(sum(wers.values()) / len(wers), 3)
        if repo in best and best[repo]['value'] <= value:
            continue
        best[repo] = {'name': repo, 'slug': repo, 'repo': repo, 'identity': None, 'value': value,
                      'datasets': {k: round(v, 3) for k, v in wers.items()}, 'run': run,
                      'provenance': (PROVENANCE_SELF_DECLARED if repo.startswith(LINAGORA_OWN_PREFIX)
                                     else PROVENANCE_INDEPENDENT)}
    if not best:
        raise SourceUnavailable('Linagora : aucune exécution complète lisible')
    return {'speech-to-text-fr-linagora': sorted(best.values(), key=lambda e: e['value'])}, {}


#: Le PII Masking Benchmark (2026-12-23, son jeu : `external_sources.PIIMB_RESULTS_REPO`) : la
#: révision FIGÉE (avancer la révision est un geste, comme le commit de Linagora), les six jeux
#: exigés (un modèle sans les six n'est pas noté) et la métrique lue : `main_score`, le F2 du banc
#: (le rappel pèse double — une donnée personnelle oubliée est une fuite).
PIIMB_REVISION = 'afabf2d0b147757d6099cba1282cbd4d03d61af0'
PIIMB_DATASETS = ('ai4privacy-en', 'ai4privacy-multi', 'gretel', 'mapa-eur-lex', 'nemotron-pii',
                  'privy')


def load_piimb():
    """{'pii-detection': [entrées]} — moyenne des `main_score` (F2, ×100) des six jeux de chaque
    exécution (`results/<org>__<modèle>__<précision>/`), le dépôt EXACT lu dans son
    `model_meta.json` (`name`). Un même dépôt passé en deux précisions garde la MEILLEURE — c'est le
    modèle qu'on installe, pas sa précision (règle de Linagora). Indépendant : un seul harnais pour
    tous (`piimb_version`).

    Le jeu se télécharge EN UNE FOIS (`snapshot_download`), jamais fichier par fichier : mesuré le
    jour de l'écriture, 252 appels un à un rendaient 2 puis 20 modèles sur 36 selon le passage
    (échecs passagers du Hub). Une population partielle fausse le rang centile de tous les autres :
    le jeu est lu entier, ou la source est indisponible."""
    try:
        from huggingface_hub import snapshot_download
    except ImportError as e:
        raise SourceUnavailable(f'outillage absent ({e})')
    try:
        root = Path(snapshot_download(
            PIIMB_RESULTS_REPO, repo_type='dataset', revision=PIIMB_REVISION,
            allow_patterns=['results/*/model_meta.json',
                            *(f'results/*/{ds}.json' for ds in PIIMB_DATASETS)]))
    except Exception as e:
        raise SourceUnavailable(f'PII Masking Benchmark : jeu illisible ({e})')
    runs = sorted(p.parent.name for p in (root / 'results').glob('*/model_meta.json'))

    def read(run, name):
        with open(root / 'results' / run / f'{name}.json', encoding='utf-8') as fh:
            return json.load(fh)

    # À la révision figée, chaque exécution porte ses six fichiers (mesuré : 36 sur 36). Un fichier
    # absent ou illisible est donc un téléchargement INCOMPLET, pas un modèle sans note — vécu le
    # jour de l'écriture : 20 exécutions sur 36 lues, le centile de gliner2 à 75 au lieu de 83,3.
    # La source se dit indisponible plutôt que de classer sur une population tronquée.
    best = {}
    for run in runs:
        try:
            meta = read(run, 'model_meta')
            tests = [((read(run, ds).get('scores') or {}).get('test') or [{}])[0]
                     for ds in PIIMB_DATASETS]
        except Exception as e:
            raise SourceUnavailable(f'PII Masking Benchmark : {run} incomplet ou illisible ({e})')
        repo = _repo_id(meta.get('name') or '')
        if not repo:
            continue
        scores = {ds: float(t['main_score']) * 100.0 for ds, t in zip(PIIMB_DATASETS, tests)
                  if isinstance(t.get('main_score'), (int, float))}
        if len(scores) != len(PIIMB_DATASETS):
            continue                      # sans les six jeux : pas noté, jamais moyenné sur moins
        value = round(sum(scores.values()) / len(scores), 2)
        if repo in best and best[repo]['value'] >= value:
            continue
        params = meta.get('n_parameters')
        best[repo] = {'name': meta.get('name') or repo, 'slug': repo, 'repo': repo, 'identity': None,
                      'value': value, 'datasets': {k: round(v, 2) for k, v in scores.items()},
                      'run': run, 'size_b': (round(params / 1e9, 3)
                                             if isinstance(params, (int, float)) else None),
                      'provenance': PROVENANCE_INDEPENDENT}
    if not best:
        raise SourceUnavailable('PII Masking Benchmark : aucune exécution complète lisible')
    return {'pii-detection': sorted(best.values(), key=lambda e: -e['value'])}, {}


#: MVSep (2026-12-23, `external_sources` « mvsep ») : les jeux LUS, un par catégorie. `dataset_type`
#: est le numéro du jeu dans l'API ; `stems`, les pistes dont le SDR (dB) est moyenné — un modèle à
#: qui il en manque une n'est pas noté, jamais moyenné sur moins (règle du PII Masking Benchmark).
#: Le mélange se note sur les quatre pistes du standard MUSDB ; la batterie sur ses cinq pièces
#: (charley et cymbales séparés : la colonne qui les fusionne est une autre épreuve).
#: `references` : les préfixes de nom des lignes qui NE SONT PAS des algorithmes — le jeu lui-même,
#: ses pistes originales réencodées (wav, mp3, m4a), que le site classe en tête (jusqu'à 115 dB) pour
#: borner l'échelle. Mesuré le 2026-12-23, après le premier commit qui les comptait dans la population
#: (quatre lignes, 8705, 8706, 8708, 8711) : aucun champ de l'API ne les distingue, leur nom seul.
MVSEP_BENCHES = {
    'source-separation-multisong': {'dataset_type': 1, 'stems': ('vocals', 'drums', 'bass', 'other'),
                                    'scale': 'mvsep_multisong_sdr_4_stems',
                                    'references': ('Multisong dataset (Original stems',)},
    'source-separation-drums': {'dataset_type': 10,
                                'stems': ('kick', 'snare', 'toms', 'hh', 'cymbals'),
                                'scale': 'mvsep_drumsep_sdr_5_stems'},
}
#: Une page de l'API : elle n'en rend jamais plus (mesuré le 2026-12-23 : `limit=50` rend 20).
MVSEP_PAGE = 20
#: Garde-fou de la pagination : 1 552 lignes au plus gros jeu le jour de l'écriture.
MVSEP_MAX_PAGES = 400
#: Les mesures d'ÉCOUTE que le site publie à côté du SDR, par piste (champ `metrics`, texte « Metric
#: <mesure> for <piste>: <valeur> ») : `bleedless`, l'absence de ce qui fuit des autres sources dans
#: la piste ; `fullness`, ce que la piste garde de sa source. Un SDR élevé peut cacher l'un ou l'autre
#: défaut (les artefacts qu'on entend) : ces deux mesures se GARDENT avec la note (2026-12-23, question
#: de Fabien sur la qualité entendue), sans entrer dans la valeur — un autre classement, une décision.
MVSEP_LISTENING = ('bleedless', 'fullness')

#: Lignes CONFIRMÉES À LA MAIN, comme les `rows` d'un tableau publié : numéro de ligne MVSep → (nom
#: EXACT de la ligne, dépôt que `_local_repos` rend pour notre modèle). MVSep ne publie aucun dépôt ;
#: une ligne ne note un modèle que si elle est déclarée ici, et le nom relu doit être le même — une
#: ligne renommée ne note plus rien. Chaque ligne dit sur quoi elle se fonde.
MVSEP_ROWS = {
    # Les deux Demucs du catalogue : la ligne de référence du site pour chaque poids, aux réglages
    # par défaut de la librairie — ceux de notre moteur (`demucs_backend`, `shifts=1`,
    # `overlap=0.25`). Les lignes à décalages multiples notent d'autres réglages que les nôtres.
    262: ('Demucs4 HT (htdemucs_ft)', 'facebookresearch/demucs/htdemucs_ft'),
    296: ('Demucs4 HT (htdemucs_6s)', 'facebookresearch/demucs/htdemucs_6s'),
    # Le GGUF installé le 2026-12-23 : sa carte dit « aufr33 and jarredou's six-stem drum separation
    # model (MDX23C, ep_141) », converti en F32 (aucune quantification : mêmes poids).
    8195: ('DrumSep model by aufr33 and jarredou (MDX23C, 6 stems)',
           'thepatch/mdx23c-drumsep-gguf'),
}


def _mvsep_rows(dataset_type: int) -> list:
    """Toutes les lignes d'un jeu de MVSep, pages suivies. Une page illisible rend le jeu ENTIER
    illisible (`SourceUnavailable`) : un rang centile ne se calcule jamais sur une population
    tronquée (leçon du PII Masking Benchmark, le même jour)."""
    import requests
    url = f"{_base_url_of('mvsep')}/api/quality_checker/leaderboard"
    rows, seen = [], set()
    for page in range(MVSEP_MAX_PAGES):
        try:
            r = requests.get(url, params={'dataset_type': dataset_type, 'start': page * MVSEP_PAGE,
                                          'limit': MVSEP_PAGE},
                             proxies=_proxies_for('mvsep'), timeout=45)
            r.raise_for_status()
            data = r.json().get('data') or []
        except Exception as e:
            raise SourceUnavailable(f'MVSep, jeu {dataset_type} : page {page} illisible ({e})')
        # Une ligne soumise pendant la lecture décale les pages : elle se lit deux fois, une seule
        # compte.
        rows += [row for row in data if row.get('id') not in seen]
        seen.update(row.get('id') for row in data)
        if len(data) < MVSEP_PAGE:
            return rows
    raise SourceUnavailable(f'MVSep, jeu {dataset_type} : plus de {MVSEP_MAX_PAGES} pages')


def _mvsep_listening(text, stems) -> dict:
    """`{piste: {bleedless, fullness}}` lus dans le champ `metrics` d'une ligne (`MVSEP_LISTENING`) ;
    une piste ou une mesure absente n'est pas inventée. Les anciennes lignes n'en ont aucune."""
    import re
    found = {}
    for measure, stem, value in re.findall(r'Metric (\w+) for ([\w-]+): (-?\d+(?:\.\d+)?)',
                                           str(text or '')):
        if measure in MVSEP_LISTENING and stem in stems:
            found.setdefault(stem, {})[measure] = round(float(value), 2)
    return found


def load_mvsep():
    """{catégorie: [entrées]} des jeux de `MVSEP_BENCHES`. La population d'une échelle : les lignes
    d'UN algorithme (un ensemble de plusieurs modèles n'est pas un modèle qu'on installe) qui ont un
    SDR pour chaque piste du jeu ; la valeur, leur moyenne, et chaque piste dans `family_scores` (un
    appelant qui ne veut que la batterie lit la sienne). Une ligne de `MVSEP_ROWS` porte notre dépôt ;
    les autres, aucun. Le site calcule le SDR lui-même, sur les mêmes fichiers pour tous :
    indépendant."""
    by_category, reasons = {}, {}
    for cat, spec in MVSEP_BENCHES.items():
        try:
            rows = _mvsep_rows(spec['dataset_type'])
        except SourceUnavailable as e:
            reasons[cat] = str(e)
            continue
        out = []
        for row in rows:
            if row.get('is_ensemble'):
                continue
            name = ' '.join(str(row.get('algo_name') or '').split())
            if name.startswith(spec.get('references', ())):
                continue
            stems = {s: row.get(f'sdr_{s}') for s in spec['stems']}
            # -1000 : le site n'a pas cette piste pour la ligne (mesuré : sa valeur d'absence).
            if not all(isinstance(v, (int, float)) and v > -999 for v in stems.values()):
                continue
            declared = MVSEP_ROWS.get(row.get('id'))
            repo = declared[1] if declared and declared[0] == name else ''
            out.append({'name': name, 'slug': name, 'repo': repo, 'identity': None,
                        'value': round(sum(stems.values()) / len(stems), 2),
                        'family_scores': {s: round(v, 2) for s, v in stems.items()},
                        'listening': _mvsep_listening(row.get('metrics'), spec['stems']),
                        'row': row.get('id'), 'scale': spec['scale'],
                        'provenance': PROVENANCE_INDEPENDENT})
        renamed = sorted({e['row'] for e in out if e['row'] in MVSEP_ROWS and not e['repo']})
        if renamed:
            reasons[cat] = f'lignes déclarées renommées sur MVSep : {renamed}'
        if out:
            by_category[cat] = sorted(out, key=lambda e: -e['value'])
        else:
            reasons[cat] = f"MVSep, jeu {spec['dataset_type']} : aucune ligne avec toutes ses pistes"
    if not by_category:
        raise SourceUnavailable('MVSep : ' + ' ; '.join(f'{k}: {m}' for k, m in reasons.items()))
    return by_category, reasons


#: Les tableaux PUBLIÉS, déclarés un par un — l'adresse (hôte du registre `external_sources` +
#: chemin figé à un commit), où commence le tableau (`after`), la colonne lue (`column`, un
#: fragment de son en-tête), la catégorie, l'échelle, le sens et la provenance. Une ligne se
#: rattache à NOS modèles par une identité EXACTE : le poids d'un dépôt GitHub (`asset_repo` +
#: nom de la ligne + `.pt`, ce que `_local_repos` rend pour une ligne de ce dépôt), ou un dépôt
#: du Hub DÉCLARÉ pour un nom de ligne (`rows`, une confirmation comme `ALIAS`) — jamais une
#: ressemblance. Avancer un commit est un geste : la note ne change pas en silence.
_ULTRALYTICS = 'ultralytics/ultralytics/80c34c050921abd29970d8e3d2a2a41ec6538c98/docs/en/models'
_YOLO11 = f'{_ULTRALYTICS}/yolo11.md'
PUBLISHED_TABLES = (
    {'table': 'yolo11-detect', 'host': 'published_tables', 'path': _YOLO11, 'format': 'markdown',
     'after': '=== "Detection (COCO)"', 'column': 'mAP<sup>val', 'category': 'detect-coco',
     'scale': 'coco_box_map50_95', 'asset_repo': 'ultralytics/assets'},
    {'table': 'yolo11-segment', 'host': 'published_tables', 'path': _YOLO11, 'format': 'markdown',
     'after': '=== "Segmentation (COCO)"', 'column': 'mAP<sup>mask',
     'category': 'segment-coco-mask', 'scale': 'coco_mask_map50_95',
     'asset_repo': 'ultralytics/assets'},
    {'table': 'yolo11-classify', 'host': 'published_tables', 'path': _YOLO11, 'format': 'markdown',
     'after': '=== "Classification (ImageNet)"', 'column': 'top1',
     'category': 'classify-imagenet', 'scale': 'imagenet_top1', 'asset_repo': 'ultralytics/assets'},
    {'table': 'yolo11-pose', 'host': 'published_tables', 'path': _YOLO11, 'format': 'markdown',
     'after': '=== "Pose (COCO)"', 'column': 'mAP<sup>pose<br>50-95', 'category': 'pose-coco',
     'scale': 'coco_pose_map50_95', 'asset_repo': 'ultralytics/assets'},
    {'table': 'yolo11-obb', 'host': 'published_tables', 'path': _YOLO11, 'format': 'markdown',
     'after': '=== "OBB (DOTAv1)"', 'column': 'mAP<sup>test', 'category': 'obb-dota',
     'scale': 'dotav1_map50', 'asset_repo': 'ultralytics/assets'},
    {'table': 'yolov8-detect', 'host': 'published_tables', 'path': f'{_ULTRALYTICS}/yolov8.md',
     'format': 'markdown', 'after': '=== "Detection (COCO)"', 'column': 'mAP<sup>val',
     'category': 'detect-coco', 'scale': 'coco_box_map50_95', 'asset_repo': 'ultralytics/assets'},
    # Les auteurs de YOLOv12 (le dépôt de NOS poids, `github:sunsmarterjie/yolov12`) : même jeu et
    # même métrique que la colonne masque d'Ultralytics, donc même échelle.
    {'table': 'yolov12-segment', 'host': 'published_tables',
     'path': 'sunsmarterjie/yolov12/64d5ffc6db35a1bde446689ab8450ecd43475e00/README.md',
     'format': 'markdown', 'after': '**Instance segmentation**', 'column': 'mAP<sup>mask',
     'category': 'segment-coco-mask', 'scale': 'coco_mask_map50_95',
     'asset_repo': 'sunsmarterjie/yolov12'},
    # olmOCR-2 : la fiche nomme le POIDS exact (BF16, le nôtre : 82,3 ; FP8 : 82,4, la ligne du
    # README d'olmOCR-Bench). Même jeu et même métrique que le classement du Hub déjà lu : même
    # échelle, comparable à Chandra et aux autres.
    {'table': 'olmocr2-card', 'host': 'huggingface',
     'path': 'allenai/olmOCR-2-7B-1025/raw/e52d6f090b7a9007afffbbd6ce510876222fea93/README.md',
     'format': 'html', 'after': '## olmOCR-Bench Scores', 'column': 'Overall',
     'category': 'ocr-olmocr-bench', 'scale': 'hf_bench:allenai/olmOCR-bench:overall',
     'rows': {'olmOCR pipeline v0.4.0 with olmOCR-2-7B-1025': 'allenai/olmOCR-2-7B-1025'}},
)


def _leading_number(text: str):
    """Le premier nombre d'une cellule (`**54.7**`, `82.3 ± 1.1`, `83.4(+6.1)`), None sinon."""
    m = re.search(r'-?\d+(?:\.\d+)?', text or '')
    return float(m.group(0)) if m else None


def _cell_text(cell: str) -> str:
    """Le texte d'une cellule : lien Markdown réduit à son libellé, balises et emphase retirées."""
    text = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', cell or '')
    text = re.sub(r'<[^>]+>', ' ', text)
    return ' '.join(text.replace('**', '').split())


def table_rows(text: str, spec: dict) -> list:
    """`[(nom de la ligne, valeur)]` du tableau que `spec` désigne dans `text` — le PREMIER tableau
    après `spec['after']`, la colonne dont l'en-tête contient `spec['column']`. [] si l'ancre, le
    tableau ou la colonne manque : un tableau qui a bougé ne rend rien, jamais une autre colonne."""
    start = text.find(spec['after'])
    if start < 0:
        return []
    rest = text[start:]
    if spec.get('format') == 'html':
        table = re.search(r'<table.*?</table>', rest, re.S)
        if not table:
            return []
        rows = [re.findall(r'<t[hd][^>]*>(.*?)</t[hd]>', tr, re.S)
                for tr in re.findall(r'<tr.*?</tr>', table.group(0), re.S)]
        rows = [r for r in rows if r]
    else:
        lines, rows = rest.splitlines(), []
        for line in lines[1:]:
            stripped = line.strip()
            if stripped.startswith('|'):
                rows.append([c for c in stripped.strip('|').split('|')])
            elif rows:
                break
        rows = [r for r in rows if not all(set(c.strip()) <= set('-: ') for c in r)]
    if len(rows) < 2:
        return []
    header = rows[0]
    column = next((i for i, h in enumerate(header) if spec['column'] in h), None)
    if column is None:
        return []
    out = []
    for row in rows[1:]:
        if len(row) <= column:
            continue
        value = _leading_number(_cell_text(row[column]))
        name = _cell_text(row[0])
        if name and value is not None:
            out.append((name, value))
    return out


def load_published_tables():
    """{catégorie: [entrées]} des tableaux DÉCLARÉS (`PUBLISHED_TABLES`). Une entrée porte son
    identité exacte (`repo`), sa valeur, son échelle, son sens et sa provenance : celle de
    l'AUTEUR (auto-déclarée), qui ne donne jamais de rang centile."""
    import requests
    by_category, reasons, pages = {}, {}, {}
    for spec in PUBLISHED_TABLES:
        url = f"{_base_url_of(spec['host'])}/{spec['path']}"
        try:
            if url not in pages:
                r = requests.get(url, proxies=_proxies_for(spec['host']), timeout=45)
                r.raise_for_status()
                pages[url] = r.text
        except Exception as e:
            reasons[spec['table']] = f'{url} illisible : {e}'
            continue
        rows = table_rows(pages[url], spec)
        if not rows:
            reasons[spec['table']] = f"{url} : tableau ou colonne « {spec['column']} » introuvable"
            continue
        for name, value in rows:
            if spec.get('rows') is not None:
                repo = (spec['rows'].get(name) or '').lower()
            else:
                repo = f"{spec['asset_repo']}/{name.lower()}.pt"
            if not repo:
                continue
            by_category.setdefault(spec['category'], []).append({
                'name': name, 'slug': name, 'repo': repo, 'identity': None, 'value': value,
                'scale': spec['scale'], 'lower_is_better': bool(spec.get('lower_is_better')),
                'provenance': spec.get('provenance') or PROVENANCE_SELF_DECLARED,
                'source_name': spec['table'], 'source_url': url})
    if not by_category:
        raise SourceUnavailable('tableaux publiés : ' + ' ; '.join(f'{k}: {m}' for k, m in reasons.items()))
    return by_category, reasons


def _mteb_markers():
    """Fragments de nom des modèles d'EMBEDDING du catalogue (installés ou proposés) — ce
    pour quoi on paie un appel d'API GitHub quand `paths.json` ne les connaît pas."""
    from ..models import AIModel
    out = set()
    for m in AIModel.objects.filter(model_type='embedding'):
        for raw_name in (m.hf_repo, m.name or '', m.model_key.rsplit(':', 1)[0].rsplit(':', 1)[-1]):
            fragment = raw_name.rsplit('/', 1)[-1].split(':')[0].strip().lower()
            if len(fragment) >= 5:
                out.add(fragment)
    return out


def _mteb_index(markers=()):
    """
    {'<owner>__<model>': '<révision>'} — l'INDEX des résultats.

    Deux couches, parce que `paths.json` du dépôt est PÉRIMÉ (333 modèles sur 685 le
    02/09, sans Qwen3-Embedding) et que l'API GitHub anonyme est bornée à 60 appels/h :
      1. `paths.json` (un fichier brut) donne la révision de 333 modèles — la POPULATION ;
      2. l'API (arbre du dossier `results/`, 1 appel) liste les 685 dossiers ; seuls ceux
         qui manquent à `paths.json` ET portent un marqueur de NOTRE catalogue valent un
         appel de plus (leur révision) — une dizaine, jamais 352.
    Un modèle que ni l'une ni l'autre ne nomme n'est pas noté : null plutôt que plausible.
    """
    import requests
    tasks = {t[0] for t in CATEGORIES['embedding']['mteb']}
    raw = _base_url_of('mteb')
    r = requests.get(f'{raw}/{MTEB_RESULTS_REPO}/main/paths.json',
                     proxies=_proxies_for('mteb'), timeout=90)
    r.raise_for_status()
    # ⚠ Un modèle peut avoir PLUSIEURS dossiers de révision, et une tâche donnée vit dans
    # l'un d'eux seulement (mesuré : `AlloprofRetrieval` de bge-m3 n'est PAS sous la révision
    # de son premier chemin → 404). L'index garde donc le CHEMIN EXACT par (modèle, tâche).
    index = {}
    for folder, paths in r.json().items():
        for p in paths or ():
            seg = p.split('/')
            if len(seg) >= 4 and seg[0] == 'results' and seg[-1].endswith('.json'):
                t = seg[-1][:-5]
                if t in tasks:
                    index.setdefault(folder, {})[t] = p
    marker_set = {str(x).lower() for x in markers if x}
    if not marker_set:
        return index
    api = _base_url_of('github_api')
    proxies = _proxies_for('github_api')
    headers = {'Accept': 'application/vnd.github+json'}
    tok = _api_key('github_api').strip()        # facultatif : relève le quota anonyme
    if tok:
        headers['Authorization'] = f'Bearer {tok}'

    def tree(sha_or_ref):
        rr = requests.get(f'{api}/repos/{MTEB_RESULTS_REPO}/git/trees/{sha_or_ref}',
                          headers=headers, proxies=proxies, timeout=60)
        rr.raise_for_status()
        return rr.json().get('tree', [])

    try:
        root = {e['path']: e['sha'] for e in tree('main')}
        folders = {e['path']: e['sha'] for e in tree(root['results']) if e['type'] == 'tree'}
        for folder, sha in folders.items():
            if folder in index or not any(f in folder.lower() for f in marker_set):
                continue
            # Arbre RÉCURSIF du dossier du modèle (1 appel) : toutes ses révisions, tous
            # ses fichiers — on ne garde que les tâches du jeu, chemin exact.
            for e in tree(f'{sha}?recursive=1'):
                if e['type'] != 'blob' or not e['path'].endswith('.json'):
                    continue
                t = e['path'].rsplit('/', 1)[-1][:-5]
                if t in tasks:
                    index.setdefault(folder, {})[t] = f"results/{folder}/{e['path']}"
    except Exception as e:
        # L'API (quota, réseau) ne fait pas tomber la population de `paths.json`.
        logger.warning("[mteb] index API GitHub incomplet : %s", e)
    return index


def _mteb_cache_path():
    from django.conf import settings
    p = Path(settings.BASE_DIR) / 'logs' / 'benchmarks' / 'mteb_scores.json'
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def load_mteb():
    """
    {'embedding': [{'nom','slug','score','identite','taches','revision'}]} depuis le dépôt
    des résultats MTEB — jeu de tâches DÉCLARÉ dans `CATEGORIES['embedding']['mteb']`.

    Un score = moyenne des `main_score` (nDCG@10, 0-1) des tâches du jeu, ×100. Un modèle
    qui n'a pas TOUTES les tâches est ignoré — jamais une moyenne sur moins. Les scores
    sont IMMUABLES par (modèle, révision, tâche) : cache disque `logs/benchmarks/`, donc la
    première passe coûte ~5 fichiers × population (143 le 02/09), les suivantes zéro.

    Identité : `owner__model` → dernier segment (`Qwen3-Embedding-0.6B` → (qwen,(3,),0.6)).
    `bge-m3` n'en a pas (famille d'une lettre) → `ALIAS` par égalité de slug `BAAI/bge-m3`.
    """
    import json
    import requests

    spec = CATEGORIES['embedding']
    dataset = tuple(spec['mteb'])                   # (tâche, split, hf_subset)
    try:
        index = _mteb_index(_mteb_markers())
    except Exception as e:
        raise SourceUnavailable(f'MTEB : index indisponible ({type(e).__name__}: {e})')

    cache_p = _mteb_cache_path()
    try:
        cache = json.loads(cache_p.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        cache = {}
    raw = _base_url_of('mteb')
    proxies = _proxies_for('mteb')

    def read_score(key, wanted_split, wanted_subset):
        """main_score du sous-ensemble voulu, None si ABSENT (404 / subset manquant —
        cacheable), ou lève si l'échec est PASSAGER (réseau, 5xx, JSON tronqué) — jamais
        mis en cache : un `None` de proxy se lisait « absent » et le restait (mesuré :
        SyntecRetrieval → 200 à la relecture)."""
        url = f'{raw}/{MTEB_RESULTS_REPO}/main/{key}'
        last_error = None
        for _ in range(2):
            try:
                r = requests.get(url, proxies=proxies, timeout=60)
                if r.status_code == 404:
                    return None
                r.raise_for_status()
                # json stdlib : simplejson (via requests) refuse les `NaN` que mteb écrit.
                sc = (json.loads(r.text).get('scores') or {})
                split = sc.get(wanted_split) or []
                for s in split:
                    if str(s.get('hf_subset', 'default')) == wanted_subset:
                        return float(s['main_score'])
                return None
            except Exception as e:      # passager : on retente une fois, puis on lève
                last_error = e
        raise last_error

    out, reasons = [], {}
    missing = transient_count = 0
    for folder, paths in sorted(index.items()):
        if any(t not in paths for t, _, _ in dataset):
            missing += 1
            continue
        scores, rev, transient = {}, '', False
        for t, split, subset in dataset:
            key = f'{paths[t]}#{split}#{subset}'    # chemin exact = clé de cache immuable
            rev = paths[t].split('/')[2] if paths[t].count('/') >= 3 else rev
            if key in cache:
                v = cache[key]
            else:
                try:
                    v = read_score(paths[t], split, subset)
                except Exception:
                    transient = True
                    break
                cache[key] = v
            if v is None:
                break
            scores[t] = v
        if transient:
            transient_count += 1
            continue
        if len(scores) < len(dataset):
            missing += 1
            continue
        name = folder.replace('__', '/', 1)
        ident = _identity(name.rsplit('/', 1)[-1])
        out.append({'name': name, 'slug': name, 'repo': _repo_id(name),
                    'identity': ident, 'revision': rev,
                    'score': round(100.0 * sum(scores.values()) / len(scores), 2),
                    'tasks': {t: round(100.0 * v, 2) for t, v in scores.items()}})
    try:
        cache_p.write_text(json.dumps(cache, indent=0, sort_keys=True), encoding='utf-8')
    except OSError:
        pass
    if transient_count:
        reasons['embedding'] = f'{transient_count} modèle(s) non lus cette passe (réseau) — relancer'
    if not out:
        raise SourceUnavailable('MTEB : ' + (reasons.get('embedding') or 'aucun modèle avec le jeu complet'))
    return {'embedding': out}, reasons


# ── Comparabilité (règle des échelles) ───────────────────────────────────────────────────

def benchmarks_comparable(pool) -> bool:
    """
    Vrai si les `benchmark_index` du lot peuvent être ORDONNÉS entre eux.

    Deux conditions, indissociables : tout le lot est mesuré, ET une seule `echelle`. Un
    Intelligence Index (~0-70) et un Elo (~1000-1500) ne se classent pas ensemble, et deux
    Elo non plus s'ils viennent de bancs différents — on ne normalise JAMAIS.

    ⚠ POURQUOI CETTE FONCTION EXISTE (2026-09-01, question de Fabien sur les échelles). Le
    test vivait en double : `model_selector._rank_key` l'appliquait en entier, `best_installed`
    n'en gardait que la MOITIÉ (tout le lot mesuré, échelle jamais regardée) tout en annonçant
    « MÊME RÈGLE D'ÉTAGE QUE LA SÉLECTION » dans son commentaire. Le lot `diffusion` porte
    pourtant DÉJÀ deux échelles (`aa_elo_text_to_image` 1077 pour hunyuan, `arena_elo_text_to_image`
    1125,76 pour qwen-image-2) : le classement ne s'est pas trompé jusqu'ici seulement parce
    qu'un modèle non mesuré faisait basculer tout le lot sur le repli `quality_index`.
    *Un piège masqué par une couverture incomplète se déclenche quand la couverture s'améliore*
    — c'est-à-dire exactement là où mène ce chantier. Un seul domicile, donc.
    """
    batch = list(pool)
    if not batch:
        return False
    scales = {(getattr(m, 'benchmark_meta', None) or {}).get('scale') for m in batch}
    return (len(scales) == 1 and None not in scales
            and all(getattr(m, 'benchmark_index', None) is not None for m in batch))


def _carried_scales(m) -> list:
    """`[(échelle, valeur, sens)]` : toutes les échelles qui notent un modèle, sa priorité d'abord."""
    meta = getattr(m, 'benchmark_meta', None) or {}
    return [(e.get('scale'), e.get('value'), e.get('direction') or 'higher')
            for e in meta.get('scales') or [] if e.get('value') is not None]


def most_shared_scale(pool) -> tuple:
    """`(échelle, valeurs ordonnables)` de l'échelle qui note le PLUS de modèles du lot — au moins
    deux, et plus que toute autre ; `(None, {})` sinon (à égalité, rien ne dit laquelle croire).

    Le dernier étage de banc (2026-12-04) : ni échelle unique, ni échelle commune, ni rang centile.
    Mesuré sur l'OCR : chandra, olmOCR et glm-ocr notés par olmOCR-bench, PaddleOCR-VL par un autre
    banc. Installer ce quatrième modèle retirait leur note aux trois premiers, le tirage retombait
    sur l'a priori, et « auto » changeait de modèle (chandra → glm-ocr) sans que rien ne le dise.
    Les modèles que cette échelle ne note pas sont « sans note » : `unrated_verdicts` les juge."""
    found = {}
    for m in pool:
        entries = _carried_scales(m)
        if not entries and getattr(m, 'benchmark_index', None) is not None:
            meta = getattr(m, 'benchmark_meta', None) or {}
            if meta.get('scale'):
                entries = [(meta['scale'], m.benchmark_index, meta.get('direction') or 'higher')]
        for scale, value, direction in entries:
            found.setdefault((scale, direction), {})[id(m)] = (
                -float(value) if direction == 'lower' else float(value))
    best = most_covering(found)
    if best is None:
        return None, {}
    return best[0], found[best]


def most_covering(groups: dict):
    """La clé du groupe `{clé: {id(m): valeur}}` qui couvre le PLUS de modèles du lot — au moins
    deux, et plus que tout autre ; None sinon (à égalité, rien ne dit lequel croire). Une seule
    écriture de la règle, lue par l'échelle la plus partagée (`most_shared_scale`) et par la famille
    de l'indice unifié qu'un lot compare (`unified_index.lot_capacities`, 2026-12-20)."""
    ranked = sorted(groups, key=lambda key: len(groups[key]), reverse=True)
    if not ranked or len(groups[ranked[0]]) < 2 or (
            len(ranked) > 1 and len(groups[ranked[1]]) == len(groups[ranked[0]])):
        return None
    return ranked[0]


def common_scale_values(pool) -> dict:
    """`{id(m): valeur ordonnable}` sur la première échelle (priorité des sources) que TOUT le lot
    porte — `{}` s'il n'y en a aucune, ou moins de deux modèles.

    L'étage entre la valeur du porteur et le rang centile (2026-10-30, décision de Fabien). Deux
    modèles portés par des échelles différentes (qwen3.8 par AA, gemma-4-31b par l'Arena) se
    comparaient au rang centile, ordinal et dépendant de deux populations distinctes ; or tous
    deux sont notés par l'Arena (1438 et 1443). Une valeur sur une même échelle dit plus qu'un
    rang sur deux. Les échelles viennent de la synchro (`benchmark_meta['scales']`) ; le sens
    voyage avec chacune (un taux d'erreur se lit à l'envers)."""
    return common_scale(pool)[2]


def common_scale(pool) -> tuple:
    """`(échelle, sens, valeurs)` de `common_scale_values` — l'échelle retenue dite avec ses valeurs,
    pour que la sélection en lise l'étendue de population (2026-11-12, Q10) ; `(None, None, {})`
    s'il n'y en a aucune."""
    batch = list(pool)
    if len(batch) < 2:
        return None, None, {}

    for scale, _value, direction in _carried_scales(batch[0]):
        values = {}
        for m in batch:
            hit = next((v for s, v, d in _carried_scales(m) if s == scale and d == direction), None)
            if hit is None:
                break
            values[id(m)] = -float(hit) if direction == 'lower' else float(hit)
        else:
            return scale, direction, values
    return None, None, {}


def scale_population_bounds(pool, scale=None):
    """Bornes ORDONNABLES (plus haut = meilleur) de la population d'une échelle, lues sur le lot :
    l'étendue écrite par la synchro (`population_range`) pour `scale` — l'échelle du porteur si
    `scale` est None —, retournée pour une échelle « plus bas = mieux ». None si aucune ligne ne la
    porte encore (synchronisée avant le 2026-11-12) : l'appelant borne alors par le lot."""
    for m in pool:
        meta = getattr(m, 'benchmark_meta', None) or {}
        if scale is None:
            span, direction = meta.get('population_range'), meta.get('direction') or 'higher'
        else:
            entry = next((e for e in meta.get('scales') or [] if e.get('scale') == scale), None)
            span = (entry or {}).get('population_range')
            direction = (entry or {}).get('direction') or 'higher'
        if span and len(span) == 2:
            lo, hi = float(span[0]), float(span[1])
            return (-hi, -lo) if direction == 'lower' else (lo, hi)
    return None


def _carried_ranks(m) -> list:
    """`[(échelle, rang centile, population)]` que porte une ligne — par échelle, ou le seul rang de
    son porteur pour une ligne synchronisée avant le rang par échelle."""
    meta = getattr(m, 'benchmark_meta', None) or {}
    out = [(e.get('scale'), e['percentile_rank'], e.get('population') or 0)
           for e in meta.get('scales') or [] if e.get('percentile_rank') is not None]
    if not out and meta.get('percentile_rank') is not None:
        out = [(meta.get('scale'), meta['percentile_rank'], meta.get('population') or 0)]
    return out


def admission_percentile_values(pool) -> dict:
    """`{id(m): rang centile}` pour un SEUIL d'admission (le niveau développement,
    seuil `accounts.limits.DEVELOPMENT_RANK_FLOOR`, et celui de l'assistant outillé) : chaque modèle lu dans la population la plus LARGE de
    ses échelles actuelles ; une note retirée du classement ne compte que par son PONT.

    Pourquoi pas l'échelle la plus partagée (`shared_percentile_values`) : elle sert à COMPARER
    les modèles d'un lot entre eux, et un seuil n'en compare aucun. Mesuré le 2026-12-06 : AA v5
    notait 7 modèles du parc contre 6 pour l'Arena, l'admission se lisait donc dans ses 138
    modèles, surtout frontière — gemma-4-31b au 2ᵉ centile, qwen3.8 au 17ᵉ —, et seuls
    deepseek-v4-flash et gpt-oss (déclaré) restaient de niveau développement ; les 15 comptes sans
    distant n'en avaient AUCUN. Dans l'Arena (310 modèles) : qwen3.8 75ᵉ, gemma-4-31b 79ᵉ — le
    verdict du 2026-11-08, sur lequel le plancher est étalonné. Et une note retirée ne promeut
    plus (décision de Fabien, 2026-12-06, celle du tirage) : sans pont, le modèle est sans rang."""
    values = {}
    for m in pool:
        if is_retired(m):
            if not (getattr(m, 'benchmark_meta', None) or {}).get(BRIDGED_KEY):
                continue
            m_view = _BridgedNote(m)
        else:
            m_view = m
        entries = _carried_ranks(m_view)
        if entries:
            best = max(range(len(entries)), key=lambda i: (entries[i][2], -i))
            values[id(m)] = entries[best][1]
    return values


def shared_percentile_values(pool) -> dict:
    """`{id(m): rang centile}` sur les modèles du lot qui en portent un, chacun lu dans la
    population la PLUS PARTAGÉE du lot parmi celles qui le notent — `{}` si personne n'a de rang.

    L'étage inter-échelles de la sélection (`model_selector._quality_scalars`), revu le 2026-11-06
    (demande de Fabien). Il lisait le seul rang du PORTEUR : mesuré ce jour sur le tirage de
    l'assistant, douze modèles notés y comparaient trois populations — AA v5 (93 modèles, surtout
    frontière : Gemma 4 31B au 2,2ᵉ centile), AA v4 périmé (570) et l'Arena (302 : DeepSeek V4
    Flash au 72,2ᵉ) —, alors que l'Arena notait sept d'entre eux et classait Gemma (1 443) devant
    DeepSeek (1 432). C'est la règle de `common_scale_values` (« une valeur sur une même échelle
    dit plus qu'un rang sur deux »), prolongée au sous-ensemble qu'une échelle couvre : deux
    modèles notés sur une même échelle s'y comparent dans la même population, donc dans l'ordre
    de leurs valeurs ; le rang ne fait le pont qu'avec ceux qu'elle ne note pas.

    L'échelle d'un modèle est celle qui note le plus de modèles du lot parmi les siennes ; à
    égalité, celle dont la POPULATION est la plus large (2026-11-09), puis l'ordre de ses échelles
    (la priorité des sources). Une ligne synchronisée avant le rang par échelle garde le rang de son
    porteur. ⚠ Les deux réserves de `percentile_rank` restent entières : ordinal, et dépendant de la
    population de son banc — d'où le départage par la population.

    Le départage par la population, mesuré le 2026-11-09 (rôle `backend` d'ACE-Step, Albert en
    panne) : sur le lot ILaaS, AA v5 (94 modèles, surtout frontière) et l'Arena (302) notaient
    chacune gemma-4-31b et qwen-3.8 ; la priorité des sources donnait AA v5, où gemma tombe au
    2,1ᵉ centile et qwen-3.8 au 23,4ᵉ — et le 58,1ᵉ d'une note AA v4 PÉRIMÉE (570 modèles) les
    passait tous deux. Le rang d'une population large fait le meilleur pont."""
    carried = {id(m): _carried_ranks(m) for m in pool}
    coverage = {}
    for entries in carried.values():
        for scale in {s for s, _r, _n in entries}:
            coverage[scale] = coverage.get(scale, 0) + 1
    values = {}
    for key, entries in carried.items():
        if entries:
            best = max(range(len(entries)),
                       key=lambda i: (coverage[entries[i][0]], entries[i][2], -i))
            values[key] = entries[best][1]
    return values


# ── Catégorie d'un modèle du catalogue ───────────────────────────────────────────────────

def _local_categories(m):
    """
    Catégories de banc d'une ligne AIModel, la PRINCIPALE d'abord. Liste vide = hors banc.

    Plusieurs, parce qu'un modèle peut exercer plusieurs MÉTIERS : `ltx-video` fait T2V *et*
    I2V (son libellé le dit, et AA le classe dans les deux leaderboards), un modèle « omni »
    en fera davantage. Rendre une seule catégorie faisait tomber les autres EN SILENCE.

    Les métiers secondaires se DÉCLARENT dans `capabilities['tasks']` — jamais devinés depuis
    le libellé : c'est la trappe qui a donné l'identité `('max', (768,))` à la LoRA logo, lue
    dans « max 768 px ». Tant que rien ne déclare `tasks`, cette fonction rend exactement une
    catégorie et le comportement est celui d'avant (mesuré : les 10 appariés sont inchangés).

    ⚠ Les capacités d'ENTRÉE ne sont pas des métiers : `ModelAbility.VISION` (« lecture
    d'images ») ne met pas un VLM dans le banc texte→image. Les 6 leaderboards sont tous en
    GÉNÉRATION — d'où la dérivation par la tâche seule.
    """
    from ..models import ModelType

    # Un ADD-ON (LoRA, adaptateur, ControlNet) n'est pas un modèle : aucun leaderboard ne
    # le mesure, et son nom porte celui du modèle de base — `FLUX.1-dev-LoRA-Logo-Design`
    # prenait l'Elo de FLUX.1 dès que la forme « FLUX.1 » est devenue lisible (02/09).
    # Hors catégorie, par nature — la même famille que `_NOISE_MARKERS` de la prospection.
    # ⚠ Lu sur les IDENTIFIANTS (clé, dépôt), jamais sur `name` : le libellé descriptif de
    # SD 1.5 et de SDXL cite « LoRA » et les deux sortaient du banc (mesuré à la 1ʳᵉ passe).
    identifiers = ' '.join((m.model_key or '', m.hf_repo)).lower()
    if any(marker in identifiers for marker in ADD_ONS):
        return []

    caps = m.capabilities or {}
    # `canonical_task` traduit le vocabulaire d'une plateforme vers le nôtre : une tâche
    # écrite en HF (`automatic-speech-recognition`) ne trouvait AUCUNE catégorie et
    # retombait en silence sur le repli LLM ou sur rien (leçon du 31/08) — `model_tasks` le fait.
    from ..models import model_tasks
    out = []
    for t in model_tasks(caps):
        cats = TASK_TO_BENCH_CATEGORY.get(t)
        for cat in (cats if isinstance(cats, tuple) else (cats,)):
            if cat and cat not in out:
                out.append(cat)
    ollama = m.model_key.startswith(('ollama:', 'proposed:ollama:'))
    if out:
        # Un LLM Ollama à capacité `vision` (découverte : gemma4, qwen3.8) exerce AUSSI le
        # métier de l'arène `vision`, en SECONDAIRE de sa tâche déclarée. Ce n'est pas la
        # trappe « capacité d'entrée ≠ métier » du docstring (celle-là vise un VLM poussé
        # vers texte→IMAGE) : ici le banc mesure exactement la lecture d'images annoncée.
        # Mesuré le 02/09 : les 4 LLM installés portent `task` ET `vision`, donc cette
        # branche — la règle écrite d'abord dans le repli plus bas ne les touchait jamais.
        if ollama and caps.get('vision') and 'llm' in out and 'vision' not in out:
            out.append('vision')
        return out
    if ollama:
        # Un modèle d'EMBEDDING n'est pas un LLM de chat : quand les capacités existent
        # (découverte passée), `completion` fait foi — 1er dry-run 19/08 : bge-m3 prenait
        # un Intelligence Index. Les lignes `proposed:` n'ont PAS de caps (la découverte
        # n'est pas passée) — mais elles ont un `model_type`, posé par la prospection
        # (`prospect_ollama` écrit `'embedding'`), et c'est LUI qui fait foi : 5 embeddings
        # proposés tombaient en catégorie llm et polluaient « sans banc » / « sans identité »
        # (mesuré le 02/09, promesse du 01/09 tenue ici). Les `vlm` RESTENT éligibles : AA
        # classe MiniCPM-V dans son leaderboard LLM.
        if caps and not caps.get('completion'):
            return []
        if m.model_type == ModelType.VLM:
            # Un VLM a pour banc PRINCIPAL l'arène `vision` (image + prompt) ; le banc
            # texte reste un métier secondaire (AA y classe MiniCPM-V).
            return ['vision', 'llm']
        if m.model_type == ModelType.EMBEDDING:
            # Proposé sans capacités : la prospection a posé le type, MTEB est son banc.
            return ['embedding']
        if m.model_type != ModelType.LLM:
            return []
        # Même règle `vision` que ci-dessus, pour un LLM sans tâche déclarée.
        return ['llm', 'vision'] if caps.get('vision') else ['llm']
    return []


def orderable_value(m):
    """
    La valeur d'un `benchmark_index` telle qu'on peut la TRIER (plus grand = meilleur), ou
    None. Seul point de lecture pour un tri : un WER (`sens='bas'`) trié décroissant mettrait
    le pire modèle en tête. Les consommateurs (`_rank_key`, `best_installed`) passent par ici
    au lieu de lire `benchmark_index` — un nombre dont ils ne connaissent pas le sens.
    """
    v = getattr(m, 'benchmark_index', None)
    if v is None:
        return None
    direction = (getattr(m, 'benchmark_meta', None) or {}).get('direction', 'higher')
    return -v if direction == 'lower' else v


def _local_identities(m):
    """Identités candidates d'une ligne AIModel : tag/nom/platform_ref/modèle canonique d'une
    quantification (hors ALIAS, traité à part par égalité de slug — cf. `_match_alias`)."""
    raw_names = [m.model_key.split(':', 1)[1] if ':' in m.model_key else m.model_key,
             m.name or '', m.quantized_base.rsplit('/', 1)[-1],
             (m.platform_ref or '').rpartition(':')[2].rsplit('/', 1)[-1]]
    seen, out = set(), []
    for b in raw_names:
        i = _identity(b)
        if i and i not in seen:
            seen.add(i)
            out.append(i)
    # tag sans taille ('latest') : demander le tag réel à Ollama (métadonnée locale) —
    # PAS seulement quand out est vide : `qwen3.8:latest` donnait (qwen,(3,8),None), qui
    # matcherait `qwen3.8-max` (frontière) au lieu du vrai 27b (1er dry-run 19/08).
    if m.model_key.startswith('ollama:') and not any(i[2] is not None for i in out):
        i = _identity(_real_tag(m.model_key.split(':', 1)[1]) or '')
        if i and i not in out:
            out.insert(0, i)
    return out


def _real_tag(name: str):
    """':latest' → tag réel via /api/show `details.parent_model` (métadonnée locale Ollama)."""
    try:
        import requests
        from wama.common.utils.ollama_host import ollama_base, ollama_kwargs
        r = requests.post(f'{ollama_base()}/api/show', json={'model': name},
                          **ollama_kwargs(timeout=10))
        r.raise_for_status()
        return (r.json().get('details') or {}).get('parent_model') or ''
    except Exception:
        return ''


# ── Registre des sources ─────────────────────────────────────────────────────────────────

def _meta_aa(chosen, candidates):
    d = {'aa_name': chosen['name'], 'aa_slug': chosen['slug'],
         'aa_variants': [(e['name'], e['value']) for e in candidates]}
    if chosen.get('family_scores'):
        d['family_scores'] = chosen['family_scores']
    if chosen.get('release_date'):
        d['release_date'] = chosen['release_date']
    return d


def _meta_arena(chosen, candidates):
    return {'arena_name': chosen['name'], 'arena_elo': chosen['elo'],
            'arena_votes': chosen['votes']}


def _meta_mteb(chosen, candidates):
    return {'mteb_name': chosen['name'], 'mteb_score': chosen['score'],
            'mteb_tasks': chosen.get('tasks') or {}, 'mteb_revision': chosen.get('revision', '')}


def _meta_hf_bench(chosen, candidates):
    return {'hf_bench_name': chosen['name'], 'hf_bench_value': chosen['value'],
            'hf_bench_source': chosen.get('source_name') or '',
            'hf_bench_source_url': chosen.get('source_url') or ''}


def _hf_bench_scale(cat: str) -> str:
    dataset, task_id = CATEGORIES[cat]['hf_bench']
    return f'hf_bench:{dataset}:{task_id}'


def _direction(source: dict, entry: dict) -> str:
    """Sens de l'échelle d'une source : déclaré une fois (`'lower'` pour un taux d'erreur), ou lu
    sur l'entrée quand la source le publie (classements HF : `lower_is_better`)."""
    d = source.get('direction', 'higher')
    return d(entry) if callable(d) else d


def _meta_linagora(chosen, candidates):
    return {'linagora_name': chosen['name'], 'linagora_wer': chosen['value'],
            'linagora_datasets': chosen.get('datasets') or {}, 'linagora_run': chosen.get('run', '')}


def _meta_piimb(chosen, candidates):
    return {'piimb_name': chosen['name'], 'piimb_f2': chosen['value'],
            'piimb_datasets': chosen.get('datasets') or {}, 'piimb_run': chosen.get('run', '')}


def _meta_mvsep(chosen, candidates):
    # `family_scores` : le SDR de chaque piste, lu par `select_model(benchmark_family=<piste>)` ;
    # `mvsep_listening` : fuite et plénitude par piste (`MVSEP_LISTENING`), gardées, pas classées.
    return {'mvsep_name': chosen['name'], 'mvsep_sdr': chosen['value'],
            'mvsep_row': chosen['row'], 'family_scores': chosen['family_scores'],
            'mvsep_listening': chosen.get('listening') or {}}


def _meta_published(chosen, candidates):
    return {'published_name': chosen['name'], 'published_value': chosen['value'],
            'published_table': chosen.get('source_name') or '',
            'published_url': chosen.get('source_url') or ''}


def _meta_open_asr(chosen, candidates):
    d = {'open_asr_name': chosen['name'], 'open_asr_wer': chosen['wer'],
         'open_asr_datasets': chosen.get('datasets') or {}}
    for k in ('rtfx', 'license', 'size_b'):
        if chosen.get(k) not in (None, ''):
            d[f'open_asr_{k}'] = chosen[k]
    return d


#: LES SOURCES, DÉCLARÉES. Ajouter une plateforme = une entrée ici, plus un chargeur qui rend
#: `{catégorie: [entrées]}`. Avant le 2026-09-01 il fallait toucher CINQ endroits : les deux
#: chargeurs nommés, le couple codé en dur de `synchronize`, la priorité « AA d'abord, Arena
#: en repli » écrite dans le corps de `_benchmark_for_category`, les clés de meta préfixées par
#: source, et une confrontation qui supposait EXACTEMENT deux sources. Une table de modalités
#: déclarative (`CATEGORIES`) au-dessus d'un jeu de sources câblé : c'était déclaratif sur
#: l'axe qui bouge le moins.
#:
#: ⚠ Ce qui se DÉCLARE ici : l'identité, la priorité, comment lire une valeur, comment nommer
#: l'échelle, quelles clés de meta écrire. Ce qui ne se déclare PAS : le chargeur — chaque
#: plateforme a sa forme (AA rend du JSON authentifié, Arena un parquet HuggingFace, Ollama
#: du HTML). Un « chargeur générique paramétré » serait à la fois fragile et une surface de
#: requête arbitraire côté serveur.
#:
#: `priorite` : le plus BAS porte `benchmark_index` quand il apparie ; les suivants n'ajoutent
#: que leur meta. Les valeurs ne se mélangent jamais — échelles incommensurables.
#: `sens` (défaut 'haut') : 'bas' quand une valeur plus PETITE est meilleure (taux d'erreur).
#: Écrit dans le banc (`benchmark_meta['direction']`) et lu par `percentile_rank`, `_choose_variant`
#: et `orderable_value` — nulle part ailleurs un consommateur n'a à connaître le sens.
#: `provenance` (2026-10-10) — QUI a produit la valeur, ce qui dit sa fiabilité :
#:   'independent'   un tiers fait tourner TOUS les modèles par le même protocole (AA, Arena,
#:                   Open ASR, MTEB) ;
#:   'verified'      résultat déclaré par l'auteur mais contrôlé par la plateforme ;
#:   'self_declared' ce que l'auteur publie sur son propre modèle.
#: Deux valeurs ne se comparent que sur la MÊME échelle (même jeu, même métrique) — règle
#: existante ; à défaut d'échelle commune, le tri passe à l'étage suivant, jamais au mélange.
PROVENANCE_INDEPENDENT = 'independent'
PROVENANCE_VERIFIED = 'verified'
PROVENANCE_SELF_DECLARED = 'self_declared'
PROVENANCES = (PROVENANCE_INDEPENDENT, PROVENANCE_VERIFIED, PROVENANCE_SELF_DECLARED)
#: Ce qu'une provenance et un appariement (`matched_by`, écrit par `_apply_benchmarks`) disent, en
#: clair — la fiche de qualité d'un modèle les lit ici (`quality_facts`, 2026-12-20 : ces libellés
#: vivaient dans le gabarit de la gestion des modèles).
PROVENANCE_LABELS = {
    PROVENANCE_INDEPENDENT: 'banc indépendant (même protocole pour tous les modèles)',
    PROVENANCE_VERIFIED: "déclarée par l'auteur, vérifiée par la plateforme",
    PROVENANCE_SELF_DECLARED: "déclarée par l'auteur ou un relais, non vérifiée",
}
MATCHED_BY_LABELS = {'repo': 'dépôt exact', 'identity': 'famille + version',
                     'alias': 'équivalence confirmée'}

#: La NATURE d'une note (2026-12-20, `WAMA_QUALITE §10.13` décision 2 ; `PROSPECTION_PIPELINE`,
#: « Indice unifié », décision 7 — la source déclare sa place) : une CAPACITÉ est une épreuve à bonne
#: réponse (WER, tests de page, mAP, indice d'intelligence), une PRÉFÉRENCE un choix d'humains entre
#: deux sorties (Elo d'arène). Elles ne se relient jamais (`unified_index`). Déclarée par source,
#: ou par catégorie quand une source publie les deux (`'nature'` callable, comme `direction`).
NATURE_CAPACITY = 'capacity'
NATURE_PREFERENCE = 'preference'
NATURES = (NATURE_CAPACITY, NATURE_PREFERENCE)
NATURE_LABELS = {NATURE_CAPACITY: 'capacité', NATURE_PREFERENCE: 'préférence humaine'}

#: L'UNITÉ d'une note (2026-12-20, M8 marche 2 — revérification du même jour : l'indice unifié
#: supposait un pourcentage 0-100 pour toute capacité, une source à fractions 0-1 y aurait dégénéré
#: en silence). Déclarée par source, ou par catégorie (`'unit'` callable, comme `nature`) ; une
#: source sans unité déclarée n'entre pas dans l'indice, et le relevé la nomme. Mesuré le jour de
#: la déclaration : capacités de 0,9 à 95,6, Elo de 743 à 1 595.
UNIT_PERCENT = 'percent'
UNIT_ELO = 'elo'
#: Un rapport signal sur distorsion en décibels (2026-12-23, MVSep) : sans borne, ni pourcentage ni
#: Elo — l'indice unifié ne sait pas le ramener à son échelle (`unified_index.to_logit` rend None) et
#: le dit ; la note sert les étages de la cascade qui comparent sur une même échelle.
UNIT_DECIBEL = 'decibel'
UNITS = (UNIT_PERCENT, UNIT_ELO, UNIT_DECIBEL)

SOURCES = (
    {'key': 'aa', 'label': 'Artificial Analysis', 'priority': 1,
     'provenance': PROVENANCE_INDEPENDENT,
     'source_name': 'artificial-analysis', 'loader': lambda: load_aa(),
     'value': lambda e: e.get('value'),
     'scale': lambda e, cat: e.get('scale'),
     # L'indice d'intelligence des LLM est une capacité ; les médias, un Elo de préférence.
     'nature': lambda cat: (NATURE_PREFERENCE if CATEGORIES.get(cat, {}).get('aa_field') == 'elo'
                            else NATURE_CAPACITY),
     'unit': lambda cat: (UNIT_ELO if CATEGORIES.get(cat, {}).get('aa_field') == 'elo'
                          else UNIT_PERCENT),
     'meta': _meta_aa},
    {'key': 'arena', 'label': 'Arena (leaderboard-dataset, CC-BY-4.0)', 'priority': 2,
     'provenance': PROVENANCE_INDEPENDENT,
     'source_name': 'arena', 'loader': lambda: load_arena(),
     'value': lambda e: e.get('elo'),
     # L'écart-type de la note, quand la source le publie (`load_arena`) — lu par `noise_ties`.
     'se': lambda e: e.get('se'),
     'scale': lambda e, cat: f'arena_elo_{CATEGORIES[cat]["arena"]}',
     'nature': NATURE_PREFERENCE, 'unit': UNIT_ELO,
     'meta': _meta_arena},
    {'key': 'open_asr', 'label': 'Open ASR Leaderboard (Hugging Face, hf-audio)', 'priority': 3,
     'provenance': PROVENANCE_INDEPENDENT,
     'source_name': 'open-asr', 'loader': lambda: load_open_asr(),
     'value': lambda e: e.get('wer'), 'direction': 'lower',
     'scale': lambda e, cat: f'open_asr_wer_{CATEGORIES[cat]["open_asr"]}',
     'nature': NATURE_CAPACITY, 'unit': UNIT_PERCENT,
     'meta': _meta_open_asr},
    {'key': 'mteb', 'label': 'MTEB results (embeddings-benchmark/results, CC0-1.0)', 'priority': 4,
     'provenance': PROVENANCE_INDEPENDENT,
     'source_name': 'mteb', 'loader': lambda: load_mteb(),
     'value': lambda e: e.get('score'),
     'scale': lambda e, cat: 'mteb_fr_retrieval',
     'nature': NATURE_CAPACITY, 'unit': UNIT_PERCENT,
     'meta': _meta_mteb},
    # 2026-10-10 : DERNIÈRE priorité — une valeur auto-déclarée ne porte l'index que si aucun
    # banc indépendant n'a apparié le modèle. Sa provenance se lit PAR ENTRÉE (`verified`).
    {'key': 'hf_bench', 'label': 'Official benchmark leaderboards (Hugging Face)',
     'priority': 5, 'provenance': PROVENANCE_SELF_DECLARED,
     'source_name': 'hf-benchmarks', 'loader': lambda: load_hf_benchmarks(),
     'value': lambda e: e.get('value'),
     'direction': lambda e: 'lower' if e.get('lower_is_better') else 'higher',
     'scale': lambda e, cat: _hf_bench_scale(cat),
     'nature': NATURE_CAPACITY, 'unit': UNIT_PERCENT,
     'meta': _meta_hf_bench},
    # 2026-10-29 : un harnais unique pour 34 modèles sur sept jeux français — indépendant, sauf
    # pour les modèles de son propre auteur (provenance lue par entrée).
    {'key': 'linagora_asr', 'label': 'French ASR Leaderboard (Linagora)',
     'priority': 6, 'provenance': PROVENANCE_INDEPENDENT,
     'source_name': 'linagora-asr', 'loader': lambda: load_linagora_asr(),
     'value': lambda e: e.get('value'), 'direction': 'lower',
     'scale': lambda e, cat: 'linagora_wer_fr_7_datasets',
     'nature': NATURE_CAPACITY, 'unit': UNIT_PERCENT,
     'meta': _meta_linagora},
    # 2026-10-29 : les tableaux d'AUTEURS (`PUBLISHED_TABLES`), en dernier — leur échelle est
    # portée par l'entrée (le même jeu et la même métrique qu'un autre banc gardent SON nom :
    # olmOCR-2 rejoint ainsi le classement d'olmOCR-Bench). Pas une source de DÉCOUVERTE : un
    # tableau d'auteur ne classe que ses propres modèles, et un poids GitHub n'est pas un dépôt.
    {'key': 'published_tables', 'label': 'Tables published by the authors', 'priority': 7,
     'provenance': PROVENANCE_SELF_DECLARED, 'discovery': False,
     'source_name': 'published-tables', 'loader': lambda: load_published_tables(),
     'value': lambda e: e.get('value'),
     'direction': lambda e: 'lower' if e.get('lower_is_better') else 'higher',
     'scale': lambda e, cat: e.get('scale'),
     'nature': NATURE_CAPACITY, 'unit': UNIT_PERCENT,
     'meta': _meta_published},
    # 2026-12-23 : la détection de données personnelles — un harnais unique, indépendant. Placé
    # après les autres parce qu'il est arrivé après : aucune autre source ne note cette catégorie,
    # la priorité n'y départage rien.
    {'key': 'piimb', 'label': 'PII Masking Benchmark (piimb, MIT)', 'priority': 8,
     'provenance': PROVENANCE_INDEPENDENT,
     'source_name': 'piimb', 'loader': lambda: load_piimb(),
     'value': lambda e: e.get('value'),
     'scale': lambda e, cat: 'piimb_f2_6_datasets',
     'nature': NATURE_CAPACITY, 'unit': UNIT_PERCENT,
     'meta': _meta_piimb},
    # 2026-12-23 : la séparation de pistes. Un SDR en décibels (`UNIT_DECIBEL`) : hors de l'indice
    # unifié, qui le dit. Aucune découverte : MVSep ne nomme aucun dépôt, les seuls qu'il porte sont
    # ceux qu'on lui déclare.
    {'key': 'mvsep', 'label': 'MVSep (Quality Checker)', 'priority': 9,
     'provenance': PROVENANCE_INDEPENDENT, 'discovery': False,
     'source_name': 'mvsep', 'loader': lambda: load_mvsep(),
     'value': lambda e: e.get('value'),
     'scale': lambda e, cat: e.get('scale'),
     'nature': NATURE_CAPACITY, 'unit': UNIT_DECIBEL,
     'meta': _meta_mvsep},
)

#: Ordre de consultation — figé une fois, pas retrié à chaque modèle.
SOURCES_BY_PRIORITY = tuple(sorted(SOURCES, key=lambda s: s['priority']))


def source_nature(source: dict, cat: str) -> str:
    """La nature (`NATURES`) des notes d'une source pour une catégorie — déclarée sur la source."""
    n = source.get('nature', NATURE_CAPACITY)
    return n(cat) if callable(n) else n


def source_unit(source: dict, cat: str):
    """L'unité (`UNITS`) des notes d'une source pour une catégorie — déclarée sur la source, None
    sans déclaration (l'indice unifié ne la lit pas : il ne devine aucune unité)."""
    u = source.get('unit')
    return u(cat) if callable(u) else u


def entry_provenance(source: dict, entry: dict) -> str:
    """QUI a produit la note d'une entrée (`PROVENANCES`) : l'entrée le précise, sinon la source le
    déclare. Une seule écriture (2026-12-20) : le rang centile et l'indice unifié, les deux lectures
    INTER-ÉCHELLES, ne lisent qu'une note indépendante — tirée d'un classement auto-déclaré, elle
    mettrait la parole d'un auteur au niveau d'une mesure tierce (règle du 2026-10-10)."""
    return (entry or {}).get('provenance') or source.get('provenance', PROVENANCE_INDEPENDENT)


def category_task(cat: str):
    """La tâche du catalogue qu'un banc mesure — lecture INVERSE de `TASK_TO_BENCH_CATEGORY`,
    aucune seconde table. None pour une catégorie qu'aucune tâche ne déclare."""
    for task, cats in TASK_TO_BENCH_CATEGORY.items():
        if cat == cats or (isinstance(cats, tuple) and cat in cats):
            return task
    return None


def leaderboard_repos(cache: str = 'read'):
    """
    Les CLASSEMENTS comme source de DÉCOUVERTE (2026-10-10, demande de Fabien) :
    `({catégorie: {'task', 'entries': [...]}}, motifs)`, chaque entrée nommant un DÉPÔT exact,
    rangée du meilleur au moins bon selon le SENS de son échelle.

    Pourquoi : la prospection Hugging Face cherchait par ÉTIQUETTE et triait par POPULARITÉ.
    Mesuré ce jour sur olmOCR-Bench : 6 des 7 meilleurs OCR sont étiquetés `image-text-to-text`
    (l'étiquette des VLM, que la prospection OCR ne balaie pas) et le 3ᵉ n'a que 386
    téléchargements. Un classement dit à la fois la TÂCHE (celle du banc) et la QUALITÉ.

    Seules les sources qui publient le dépôt entrent (classements officiels du Hub, Open ASR,
    MTEB) : une source qui ne donne qu'un nom commercial (AA, Arena) ne désigne aucun artefact
    installable — en déduire un dépôt serait l'heuristique que les bancs s'interdisent. Les
    sources se lisent par `_load_source`, donc par le MÊME cache que la synchro des bancs.
    Une source indisponible ne rend rien et le dit dans les motifs.
    """
    out, reasons = {}, {}
    for source in SOURCES_BY_PRIORITY:
        if source.get('discovery') is False:
            continue          # une source qui ne classe pas une population (tableaux d'auteurs)
        try:
            by_category, _ = _load_source(source, cache=cache)
        except Exception as e:
            reasons[source['key']] = f'{type(e).__name__}: {e}'
            continue
        for cat, entries in by_category.items():
            task = category_task(cat)
            if not task:
                continue
            rows = []
            for e in entries:
                value = source['value'](e)
                if not e.get('repo') or not isinstance(value, (int, float)):
                    continue
                rows.append({'repo': e['repo'], 'name': e.get('name') or e['repo'],
                             'value': float(value), 'direction': _direction(source, e),
                             'scale': source['scale'](e, cat), 'source': source['key'],
                             'source_label': source['label'],
                             'provenance': entry_provenance(source, e)})
            if not rows:
                continue
            # Une échelle porte un sens UNIQUE (même jeu, même métrique) : le premier le dit.
            lower = rows[0]['direction'] == 'lower'
            rows.sort(key=lambda r: r['value'], reverse=not lower)
            for rank, r in enumerate(rows, 1):
                r.update(rank=rank, population=len(rows))
            # Deux sources ne se mélangent jamais dans un classement (échelles différentes) :
            # la plus prioritaire — donc la plus indépendante — le tient.
            out.setdefault(cat, {'task': task, 'entries': rows})
    return out, reasons


# ── Synchronisation ──────────────────────────────────────────────────────────────────────

def percentile_rank(value, population, key, direction: str = 'higher'):
    """
    Position de `valeur` dans la population de SON banc, en centiles (0-100), ou None.
    `sens='bas'` (taux d'erreur) : le centile compte les valeurs PLUS GRANDES — 90ᵉ centile
    reste « meilleur que 90 % du banc », quelle que soit l'échelle.

    POURQUOI (demande de Fabien, 2026-09-01 : « ramener toute valeur entre 0 et 100 pour
    pouvoir comparer »). Le besoin est réel — sans lui, deux modèles mesurés par des bancs
    différents ne se classent pas. Mais un min-max vers 0-100 serait la pire réponse :
      • il n'est pas REPRODUCTIBLE — les bornes viennent de la population du leaderboard,
        donc l'arrivée d'un modèle au sommet ferait baisser le score d'un modèle qui n'a
        pas bougé. Une valeur de qualité qui change sans que le modèle change n'en est pas une ;
      • il FABRIQUERAIT l'équivalence que ce module refuse depuis toujours : un Intelligence
        Index est une moyenne de taux de réussite, un Elo une probabilité de préférence
        humaine. Les ramener au même intervalle les rend comparables à l'œil sans qu'aucune
        expérience ne les relie.
    Un rang, lui, n'invente rien : il énonce la position de chacun parmi SES pairs, ce qui
    est mesuré. Il s'AJOUTE — `benchmark_index` et son `echelle` restent la donnée ;
    le centile est une lecture.

    ⚠ Deux réserves, à dire partout où il s'affiche :
      • il est ORDINAL — 90ᵉ et 80ᵉ centile ne veulent pas dire « 10 % meilleur » ;
      • il dépend de la POPULATION du banc, qui contient des modèles fermés que nous ne
        pouvons pas faire tourner : être médian chez AA n'est pas être médian chez soi.
    """
    values = [v for v in (key(e) for e in population) if v is not None]
    if value is None or not values:
        return None
    beaten = (sum(1 for v in values if v > value) if direction == 'lower'
              else sum(1 for v in values if v < value))
    return round(100.0 * beaten / len(values), 1)


def value_range(population, key):
    """`[min, max]` des valeurs BRUTES d'une population (telles que la source les publie, sans
    sens appliqué), ou None si elle n'en porte aucune. Les bornes d'une échelle, pas une mesure :
    le sélecteur y borne un modèle sans note (`model_selector._quality_ladder`)."""
    values = [v for v in (key(e) for e in population or []) if isinstance(v, (int, float))]
    return [min(values), max(values)] if values else None


def _benchmark_for_category(m, cat, alias, sources, populations=None, unified=None):
    """
    Mesure d'UNE catégorie pour un modèle → `(banc, idents)`, `banc` à None si non apparié.
    `populations` (facultatif) : `{échelle: (population, valeur, sens)}`, rempli au passage des
    échelles INDÉPENDANTES rencontrées — le pont d'une note retirée y lit son rang
    (`bridge_retired_notes`). `unified` (facultatif) : l'indice unifié servi
    (`unified_index.served_index`) — la capacité de l'entrée appariée y est lue (`'unified'`).

    Extrait tel quel du corps de `synchronize` le 2026-09-01 pour qu'il puisse être appelé
    UNE FOIS PAR MÉTIER (cf. `_local_categories`) : la logique d'appariement, elle, est
    inchangée. `idents` remonte pour que l'appelant distingue « absent des leaderboards » de
    « identité illisible ».
    """
    local_name = m.name or m.model_key
    # Le choix de variante lit aussi la variante SERVIE déclarée ; l'appariement, non.
    served = SERVED_VARIANT.get(m.model_key)
    variant_name = f'{local_name} {served}' if served else local_name
    idents = []
    cands = {}
    how = {}        # source → comment elle a apparié : 'alias' | 'repo' | 'identity'
    if alias:       # confirmation humaine : égalité de slug, aucune heuristique
        cands = {s['key']: _match_alias(alias, sources.get(s['key'], {}).get(cat, []))
                 for s in SOURCES_BY_PRIORITY}
        how = {k: 'alias' for k, c in cands.items() if c}
    else:
        idents = _local_identities(m)
        # cf. `_compatible` : jamais une variante frontière sans taille. DÉCLARÉ par la
        # catégorie (`strict_size`), plus écrit `cat == 'llm'` : l'arène `vision` est
        # peuplée des mêmes LLM et exige la même règle (faux appariement mesuré le 02/09).
        strict = bool(CATEGORIES.get(cat, {}).get('strict_size'))
        by_identity = {}
        for ident in idents:
            by_identity = {s['key']: _match(ident, sources.get(s['key'], {}).get(cat, []),
                                            strict, local_name)
                           for s in SOURCES_BY_PRIORITY}
            if any(by_identity.values()):
                break
        # Le DÉPÔT exact d'abord, source par source (cf. `_local_repos`) ; à défaut, ce que la
        # famille + version a trouvé — inchangé, pour ne déplacer aucun appariement existant.
        repos = _local_repos(m)
        for s in SOURCES_BY_PRIORITY:
            by_repo = _match_repo(repos, sources.get(s['key'], {}).get(cat, []))
            cands[s['key']] = by_repo or by_identity.get(s['key']) or []
            if cands[s['key']]:
                how[s['key']] = 'repo' if by_repo else 'identity'
        # Un modèle nommable par son dépôt n'est pas « sans identité » : absent des bancs.
        idents = idents or sorted(repos)
    if not any(cands.values()):
        return None, idents

    benchmark = {'category': cat}
    value = scale = None
    carrier = carried = None
    # TOUTES les échelles qui notent ce modèle, dans l'ordre de priorité des sources (2026-10-30,
    # décision de Fabien) : le porteur seul ne disait pas qu'un modèle porté par AA est AUSSI
    # noté par l'Arena — or c'est sur une échelle commune que deux modèles de porteurs différents
    # se comparent le mieux (`common_scale_values`). Une liste, l'ordre compte (jsonb trie les clés).
    scales = []
    capacities = []
    for s in SOURCES_BY_PRIORITY:
        candidates = cands.get(s['key']) or []
        if not candidates:
            continue
        # La variante qui CORRESPOND, pas la mieux notée (cf. `_choose_variant`).
        chosen = _choose_variant(variant_name, candidates, s['value'], _direction(s, candidates[0]))
        benchmark.update(s['meta'](chosen, candidates))
        if unified:
            from .unified_index import entry_capacity
            found = entry_capacity(unified, s, cat, chosen)
            if found:
                capacities.append(found)
        if s['value'](chosen) is not None:
            entry = {'scale': s['scale'](chosen, cat), 'value': s['value'](chosen),
                     'direction': _direction(s, chosen)}
            population = sources.get(s['key'], {}).get(cat, [])
            # L'ÉTENDUE de la population de CETTE échelle (2026-11-12, Q10, `WAMA_QUALITE §0`) : la
            # sélection y borne un modèle sans note (« ni meilleur que le meilleur, ni pire que le
            # pire » de la population qui DÉFINIT l'échelle, plus large que le lot du moment). Une
            # étendue n'est pas un rang : elle vaut aussi pour un tableau d'auteur (sa population).
            span = value_range(population, s['value'])
            if span:
                entry['population_range'] = span
            # L'ÉCART-TYPE de la note, quand sa source le publie (2026-12-24, Fabien : « commence par
            # l'égalité dans le bruit ») : deux notes de CETTE échelle plus proches que lui sont égales
            # au tirage (`unified_index.noise_ties`), comme les capacités de l'indice unifié.
            se = s['se'](chosen) if 'se' in s else None
            if se:
                entry['se'] = float(se)
            # Le rang dans la population de CETTE échelle (2026-11-06, demande de Fabien) : le
            # porteur seul ne donnait que le sien, et deux porteurs se comparaient par deux
            # populations alors que l'Arena les classait tous deux (`shared_percentile_values`).
            # Même règle que le rang du porteur : un banc indépendant seulement.
            if entry_provenance(s, chosen) == PROVENANCE_INDEPENDENT:
                entry['percentile_rank'] = percentile_rank(entry['value'], population,
                                                           s['value'], entry['direction'])
                entry['population'] = len(population)
                if populations is not None:
                    populations.setdefault(entry['scale'], (population, s['value'], entry['direction']))
            scales.append(entry)
        if value is None:      # la PREMIÈRE source appariée porte l'index ; les autres non
            value, scale = s['value'](chosen), s['scale'](chosen, cat)
            benchmark['source'] = s['source_name']
            carrier, carried = s, chosen
    benchmark['value'], benchmark['scale'] = value, scale
    benchmark['scales'] = scales
    # Les CAPACITÉS à l'indice unifié (M8 marche 2, 2026-12-20) : une par famille qui apparie le
    # modèle, la plus précise d'abord (le plus petit écart-type). Deux familles (capacité, préférence)
    # peuvent noter la même catégorie — les LLM, AA et l'Arena : n'en garder qu'une rendait « sans
    # note » le modèle d'un lot que l'AUTRE famille classe (`unified_index.lot_capacities` choisit
    # la famille du lot ; revérification du 2026-12-20).
    if capacities:
        benchmark['unified'] = sorted(capacities, key=lambda u: (u['se'], u['family']))
    # FIABILITÉ, déclarée et tracée (2026-10-10) : COMMENT la valeur a été rattachée au modèle
    # (égalité confirmée, dépôt exact, ou famille + version) et QUI l'a produite — la source le
    # déclare, une entrée peut le préciser (classements HF : `verified` ou auto-déclaré).
    benchmark['matched_by'] = how.get(carrier['key']) if carrier else None
    benchmark['provenance'] = entry_provenance(carrier, carried) if carrier else None
    # Le SENS de l'échelle voyage avec la valeur : sans lui, un consommateur trierait un WER
    # comme un Elo. Toujours écrit, même 'haut' — un lecteur ne teste pas sa présence.
    benchmark['direction'] = _direction(carrier, carried) if carrier else 'higher'
    # Rang dans la population du banc QUI PORTE la valeur — jamais dans un autre : un centile
    # se lit sur une seule population, sinon il redevient la comparaison inter-échelles qu'il
    # est censé remplacer. ⚠ Et seulement d'un banc INDÉPENDANT (2026-10-10) : le rang sert à
    # comparer des échelles différentes (étage inter-échelles de la sélection) ; tiré d'un
    # classement auto-déclaré, il mettrait la parole d'un auteur au niveau d'une mesure tierce.
    # Le rang du porteur est celui de SON échelle, la première de `scales` (une seule écriture,
    # 2026-11-06 : chaque échelle y porte le sien, sous la même règle d'indépendance).
    population = sources.get(carrier['key'], {}).get(cat, []) if carrier else []
    benchmark['percentile_rank'] = scales[0].get('percentile_rank') if carrier and scales else None
    benchmark['population'] = len(population)
    # L'étendue de l'échelle du porteur, comme son rang : celle de la première de `scales`.
    benchmark['population_range'] = scales[0].get('population_range') if carrier and scales else None
    # Son écart-type, comme son étendue — écrit seulement quand la source le publie.
    if carrier and scales and scales[0].get('se'):
        benchmark['se'] = scales[0]['se']
    return benchmark, idents


def _history_entries(meta, index, at: str) -> dict:
    """`{échelle: entrée d'historique}` des notes que porte une méta de synchro, datées `at`.
    Toutes les échelles de tous les bancs (`benchmarks[*].scales`), sinon le banc lui-même (une
    méta d'avant le 2026-10-30), sinon la note à plat du porteur (`index`, d'avant le 2026-09-01)."""
    out = {}

    def keep(entry):
        scale, value = entry.get('scale'), entry.get('value')
        if scale and value is not None and scale not in out:
            out[scale] = {**{k: entry[k] for k in HISTORY_FIELDS if entry.get(k) is not None}, 'at': at}

    meta = meta or {}
    for bench in meta.get('benchmarks') or []:
        for entry in bench.get('scales') or [bench]:
            keep(entry)
    if not out and index is not None:
        keep({**meta, 'value': index})
    return out


def remembered_notes(old_meta, old_index, current: dict) -> dict:
    """L'historique d'une ligne après une synchro : l'ancien, prolongé des notes de l'ancienne méta
    (datées du jour de SA synchro) puis des notes du jour (`current`, `_history_entries`). Pour
    chaque échelle, la plus RÉCENTE reste — une échelle que plus rien ne donne garde la sienne."""
    old_meta = old_meta or {}
    history = {scale: dict(entry) for scale, entry in (old_meta.get(HISTORY_KEY) or {}).items()}
    seen = str(old_meta.get('synced_at') or '')[:10]
    for entries in ((_history_entries(old_meta, old_index, seen) if seen else {}), current):
        for scale, entry in entries.items():
            if scale not in history or str(entry.get('at') or '') >= str(history[scale].get('at') or ''):
                history[scale] = entry
    return history


def _linear_bridge(pairs):
    """`(pente, ordonnée, corrélation)` de la droite des moindres carrés `nouvelle = a + b·ancienne`
    sur `pairs` [(ancienne, nouvelle)], ou None si l'une des deux ne varie pas."""
    n = len(pairs)
    mx = sum(x for x, _ in pairs) / n
    my = sum(y for _, y in pairs) / n
    sxx = sum((x - mx) ** 2 for x, _ in pairs)
    syy = sum((y - my) ** 2 for _, y in pairs)
    sxy = sum((x - mx) * (y - my) for x, y in pairs)
    if not sxx or not syy:
        return None
    slope = sxy / sxx
    return slope, my - slope * mx, sxy / (sxx * syy) ** 0.5


def scale_lineage(scale: str) -> str:
    """Le CLASSEMENT d'une échelle, sans sa version : `aa_intelligence_index_v5` et
    `aa_intelligence_index` (la v4, d'avant la version au nom — `aa_scale`) sont du même. Un pont ne
    relie que deux versions d'un même classement, jamais deux classements.

    ⚠ Une version à POINT (`_v5.1`, AA le 2026-12) : jusqu'au 2026-12-21 la règle ne retirait que
    `_v<entier>` — `aa_intelligence_index_v5.1` ne se rattachait à rien, et aucune note v5 n'était
    pontée vers la v5.1 (18 paires mesurées ce jour-là, corrélation 0,99)."""
    return re.sub(r'_v\d+(?:\.\d+)*$', '', scale or '')


def bridge_for(scale: str, value: float, direction: str, histories, populations=None,
               current=None):
    """La note `value` d'une échelle RETIRÉE (`scale`) convertie vers une autre échelle, ESTIMÉE —
    un dict prêt pour `BRIDGED_KEY`, ou None si rien ne la fonde.

    Le pont se lit sur les modèles que l'historique a vus noter des DEUX côtés (`histories` : les
    historiques de tout le catalogue ; une paire identique comptée une fois — la ligne `proposed:`
    et sa jumelle téléchargée portent la même note). Trois conditions, sinon pas d'estimation :
    au moins `BRIDGE_MIN_PAIRS` paires ; une corrélation d'au moins `BRIDGE_MIN_CORRELATION`, de
    même sens ; et une note DANS l'étendue des paires — on n'extrapole pas. L'arrivée est une autre
    version du MÊME classement (`scale_lineage`), et, quand la synchro les a lues (`current`), une
    échelle qu'une source donne encore. Plusieurs possibles : celle qui a le plus de paires. Son rang se lit dans la population de l'échelle
    d'arrivée quand la synchro l'a lue (`populations`), sinon il n'en a pas."""
    best = None
    targets = {s for h in histories for s in h
               if s != scale and scale_lineage(s) == scale_lineage(scale)
               and (current is None or s in current)}
    for target in sorted(targets):
        pairs = {(h[scale]['value'], h[target]['value']) for h in histories
                 if scale in h and target in h
                 and (h[scale].get('direction') or 'higher') == direction
                 and (h[target].get('direction') or 'higher') == direction}
        if len(pairs) < BRIDGE_MIN_PAIRS:
            continue
        fit = _linear_bridge(sorted(pairs))
        if not fit:
            continue
        slope, intercept, correlation = fit
        olds = [x for x, _ in pairs]
        if correlation < BRIDGE_MIN_CORRELATION or not min(olds) <= value <= max(olds):
            continue
        if best and (len(pairs), correlation) <= (best['pairs'], best['correlation']):
            continue
        estimate = round(intercept + slope * value, 2)
        best = {'scale': target, 'value': estimate, 'direction': direction, 'estimated': True,
                'from_scale': scale, 'from_value': value, 'pairs': len(pairs),
                'correlation': round(correlation, 3)}
        known = (populations or {}).get(target)
        if known:
            population, key, _direction = known
            best['percentile_rank'] = percentile_rank(estimate, population, key, direction)
            best['population'] = len(population)
            best['population_range'] = value_range(population, key)
    return best


def bridge_retired_notes(rows, populations, dry_run: bool = False, keep: bool = False) -> list:
    """Pose (ou retire) le PONT de chaque ligne de `rows` qui garde une note retirée — `[(clé,
    échelle d'arrivée, estimation, paires)]` des ponts posés. Lit les historiques de TOUT le catalogue.
    `keep` : une source MANQUAIT à cette synchro — ses échelles n'ont pas de population lue, un pont
    qui ne se recalcule pas reste (comme la marque, que la panne d'une source ne pose pas)."""
    from wama.model_manager.models import AIModel

    if not rows:
        return []
    histories = [(meta or {}).get(HISTORY_KEY) or {} for meta in
                 AIModel.objects.exclude(benchmark_meta=None).values_list('benchmark_meta', flat=True)]
    histories = [h for h in histories if len(h) > 1]
    out = []
    for m in rows:
        meta = m.benchmark_meta or {}
        bridged = None
        if meta.get('scale') and m.benchmark_index is not None:
            bridged = bridge_for(meta['scale'], m.benchmark_index, meta.get('direction') or 'higher',
                                 histories, populations, current=set(populations))
        if bridged:
            out.append((m.model_key, bridged['scale'], bridged['value'], bridged['pairs']))
        if bridged is None and keep and meta.get(BRIDGED_KEY):
            continue
        if bridged != meta.get(BRIDGED_KEY) and not dry_run:
            new = {k: v for k, v in meta.items() if k != BRIDGED_KEY}
            if bridged:
                new[BRIDGED_KEY] = bridged
            m.benchmark_meta = new
            m.save(update_fields=['benchmark_meta'])
    return out


def is_retired(m) -> bool:
    """La note de ce modèle est-elle RETIRÉE du classement — plus aucune source ne la donne, que la
    version de l'indice ait été remplacée (AA v4 → v5) ou que le modèle en soit sorti ?"""
    return bool((getattr(m, 'benchmark_meta', None) or {}).get(STALE_KEY))


class _BridgedNote:
    """Un modèle vu par sa note PONTÉE (`BRIDGED_KEY`) : sa note et son échelle sont l'estimation,
    tout le reste est le modèle. Lu par les étages inter-échelles du tirage, qui ne lisent que
    `benchmark_index` et `benchmark_meta`."""

    def __init__(self, model):
        self._model = model
        bridged = model.benchmark_meta[BRIDGED_KEY]
        self.benchmark_index = bridged['value']
        entry = {k: bridged[k] for k in ('scale', 'value', 'direction', 'percentile_rank',
                                         'population', 'population_range') if bridged.get(k) is not None}
        self.benchmark_meta = {**{k: v for k, v in entry.items() if k != 'value'},
                               'scales': [entry], 'estimated': True}

    def __getattr__(self, name):
        return getattr(self._model, name)


def benches_of_task(task: str) -> tuple:
    """Les catégories de banc d'une tâche (`TASK_TO_BENCH_CATEGORY`), toujours en tuple."""
    from ..models import canonical_task
    cats = TASK_TO_BENCH_CATEGORY.get(canonical_task((task or '').strip().lower())) or ()
    return (cats,) if isinstance(cats, str) else tuple(cats)


class TaskNote:
    """Un modèle vu par sa note pour UNE tâche qu'il exerce en SECONDAIRE (2026-12-18, décision de
    Fabien : « relier la mesure (note) à chaque tâche ») : sa note et son échelle sont celles du banc
    de la catégorie de cette tâche (`benchmark_meta['benchmarks']`, un banc par métier depuis le
    2026-09-01), tout le reste est le modèle. Un modèle de conversation qui voit, tiré pour décrire
    une image, se classe par sa note de VISION, jamais par son indice d'intelligence. Même forme que
    `_BridgedNote` : les étages du tirage ne lisent que `benchmark_index` et `benchmark_meta`, et
    `model` rend la ligne (`model_selector.select_model` la rend à l'appelant)."""

    def __init__(self, model, entry: dict):
        self.model = model
        self.benchmark_index = entry['value']
        old = getattr(model, 'benchmark_meta', None) or {}
        self.benchmark_meta = {**{k: v for k, v in entry.items() if k != 'value'},
                               'benchmarks': [entry],
                               # Une note que plus rien ne confirme le reste vue par sa tâche.
                               **({STALE_KEY: old[STALE_KEY]} if old.get(STALE_KEY) else {})}

    def __getattr__(self, name):
        return getattr(self.model, name)


def scale_se(model, scale: str):
    """L'écart-type de la note de `model` sur l'échelle `scale` (`entry['se']`, écrit par la synchro
    quand la source le publie), None sans lui. Lu par la règle d'égalité des étages du tirage qui
    comparent des notes d'une SEULE échelle (`model_selector._quality_ladder`)."""
    meta = getattr(model, 'benchmark_meta', None) or {}
    for entry in meta.get('scales') or ():
        if entry.get('scale') == scale and entry.get('se'):
            return float(entry['se'])
    if meta.get('scale') == scale and meta.get('se'):
        return float(meta['se'])
    return None


def task_note(model, task: str):
    """Le banc de `model` dans la catégorie de `task` (`benches_of_task`), le premier qui porte une
    valeur, ou None — ce que la synchro a gardé de chaque métier (`benchmark_meta['benchmarks']`)."""
    cats = set(benches_of_task(task))
    return next((b for b in ((getattr(model, 'benchmark_meta', None) or {}).get('benchmarks') or [])
                 if b.get('category') in cats and b.get('value') is not None), None)


def current_notes(pool) -> list:
    """`[(lecture, modèle)]` : ce que les étages INTER-ÉCHELLES du tirage comparent (2026-12-05,
    décision de Fabien) — une note RETIRÉE ne passe plus devant une note actuelle.

    Le défaut mesuré : quand aucun modèle n'est chargé, « Auto » prenait `qwen3.5:4b` (note v4
    retirée, 47ᵉ centile sur 570 modèles) devant `qwen3.8` (note v5, 17ᵉ centile sur 138 modèles,
    surtout les plus gros) — deux rangs dans deux populations qui ne se comparent pas. Dès que le
    lot porte une note actuelle, une note retirée n'y entre plus que par son PONT (estimée sur une
    échelle actuelle, `bridge_retired_notes`) ; sans pont, le modèle y est « sans note », et la
    règle des modèles sans note le juge (`model_selector.unrated_verdicts`). ⚠ Avec UNE seule note
    actuelle dans le lot, ces étages ne comparent plus rien : la règle « un étage classe s'il
    compare » (2026-11-10) passe la main aux a priori déclarés, qui rangent tout le lot. Sur une
    SEULE échelle (étage du banc), rien ne change : deux notes de la même version se comparent. Un
    lot sans aucune note actuelle garde ses notes retirées : rien d'actuel ne s'y fait doubler.
    Le niveau développement (`development_models.development_candidates`) ne passe pas par ici : il
    ne compare pas deux modèles, il admet un rang au-dessus d'un plancher — même règle pour la note
    retirée, lue par `admission_percentile_values` (2026-12-06)."""
    batch = list(pool)
    if not any(getattr(m, 'benchmark_index', None) is not None and not is_retired(m) for m in batch):
        return [(m, m) for m in batch]
    out = []
    for m in batch:
        if not is_retired(m):
            out.append((m, m))
        elif (m.benchmark_meta or {}).get(BRIDGED_KEY):
            out.append((_BridgedNote(m), m))
    return out


def current_note_views(pool) -> tuple:
    """`(lectures, ramener)` de `current_notes` : les lectures que comparent les étages inter-échelles,
    et la fonction qui ramène leurs valeurs `{id(lecture): v}` aux modèles `{id(modèle): v}`. Lu par
    le tirage (`model_selector._quality_ladder`)."""
    notes = current_notes(pool)
    owner = {id(view): id(m) for view, m in notes}
    return [view for view, _m in notes], (lambda values: {owner[k]: v for k, v in values.items()})


def synchronize(dry_run: bool = False, include_proposed: bool = True, keys=None,
                cache: str = 'off'):
    """
    Apparie le catalogue (téléchargés + candidats de prospection `proposed:`) aux deux
    sources, par CATÉGORIE. Écrit `benchmark_index` (AA prioritaire, sinon Elo Arena —
    échelle TOUJOURS nommée en meta) + `benchmark_meta`. SourceUnavailable si AUCUNE source.

    `keys` : borne la synchro à ces lignes — le modèle qu'on vient d'INSTALLER (2026-10-10,
    `model_installer.record_provenance`), qui n'avait pas de banc tant qu'une synchro complète
    ne repassait pas. `cache` : `off` | `read` | `refresh` (cf. `_load_source`).
    """
    from django.db.models import Q
    from django.utils import timezone
    from wama.model_manager.models import AIModel

    if cache not in CACHE_MODES:
        raise ValueError(f'cache={cache!r} : attendu {CACHE_MODES}')
    sources, unavailable, reasons_by_category = {}, {}, {}
    for s in SOURCES_BY_PRIORITY:
        try:
            sources[s['key']], reasons_by_category[s['key']] = _load_source(s, cache)
        except SourceUnavailable as e:
            unavailable[s['key']] = str(e)
    if not sources:
        raise SourceUnavailable(' ; '.join(f'{k}: {v}' for k, v in unavailable.items()))
    unavailable_names = {s['source_name'] for s in SOURCES_BY_PRIORITY if s['key'] in unavailable}
    # L'INDICE UNIFIÉ (M8 marche 2, 2026-12-20, `PROSPECTION_PIPELINE`, « Indice unifié ») : calculé
    # sur les sources que la synchro vient de lire — aucune seconde lecture —, puis lu par chaque
    # appariement. Les seules familles servies sont reliées, ancrées sur leur groupe FIGÉ et
    # stables ; les autres sont nommées au rapport avec leur raison. Un échec du calcul ne prive
    # pas la synchro de ses notes : il est dit, et aucune capacité n'est écrite.
    from . import unified_index
    skipped = []                # une source absente cette nuit, une catégorie sans unité : nommées
    remembered = {}             # {clé de ligne: [capacités]} — notes d'une version retirée (2026-12-21)
    index_ok = True
    try:
        index_obs = unified_index.index_observations(missing=skipped, loaded=sources)
        served, refused = unified_index.served_index(index_obs)
        remembered = unified_index.remembered_capacities(served, index_obs)
    except Exception as e:  # noqa: BLE001 — le calcul de l'indice ne fait pas échouer la synchro
        logger.exception('[benchmark_sync] indice unifié non calculé')
        served, refused = {}, {'*': f'{type(e).__name__}: {e}'}
        index_ok = False

    # Les quatre issues sont EXHAUSTIVES et disjointes : leur somme vaut le nombre de lignes
    # examinées. Ce n'était pas le cas avant le 2026-09-01 — `without_identity` n'existait pas et
    # ses lignes ne tombaient dans aucun compteur (mesuré : 15 modèles, dont kokoro, bark,
    # chatterbox et cogvideox, invisibles au rapport comme à l'UI). Un modèle qui disparaît du
    # compte se lit « il n'y en a pas » alors qu'il dit « je n'ai pas su le nommer ».
    report = {'sources': {k: {c: len(v) for c, v in cats.items()} for k, cats in sources.items()},
               'reasons': reasons_by_category, 'unavailable': unavailable,
               'matched': [], 'unmatched': [], 'without_identity': [],
               'without_category': 0, 'inversions': [],
               # Parmi les deux précédentes : celles qui gardent la note d'une synchro passée.
               'kept_stale': [],
               # Parmi celles-ci : la note retirée convertie vers une échelle actuelle (estimée).
               'bridged': [],
               # L'indice unifié : `{famille: modèles}` servies, `{famille: raison}` écartées.
               'unified': {'served': {label: len(f['theta']) for label, f in served.items()},
                           'refused': refused, 'skipped': skipped}}
    populations = {}            # {échelle: (population, valeur, sens)} : le rang d'une note pontée
    retired = []                # les lignes qui gardent une note retirée : candidates à un pont
    today = timezone.now().date().isoformat()

    # ⚠ UN MODÈLE CLOUD N'EST PAS TÉLÉCHARGÉ, et il est utilisable quand même (2026-09-19).
    # `is_downloaded=True` voulait dire « utilisable ici » — vrai tant que tout était local.
    # Depuis que le cloud est une source de découverte du registre, les 22 lignes servies par
    # une clé d'API (Albert, Anthropic, abonnement) ont `is_downloaded=False` : elles n'étaient
    # donc NI appariées, NI comptées dans `without_category` — invisibles du rapport, alors
    # que ce sont les modèles les mieux couverts par les leaderboards publics (gpt-oss-120b,
    # deepseek, mistral, gemma, claude). Mesuré avant correction : 0/22 avec un banc.
    # C'est le défaut que le commentaire ci-dessus dénonce, d'un cran plus haut : une ligne
    # exclue du QUERYSET ne disparaît pas d'un compteur, elle disparaît de la question.
    servi_sans_poids = Q(execution='cloud', is_available=True)
    qs = AIModel.objects.filter(Q(is_downloaded=True) | servi_sans_poids | Q(is_proposed=True)) \
        if include_proposed else AIModel.objects.filter(Q(is_downloaded=True) | servi_sans_poids)
    if keys is not None:
        qs = qs.filter(model_key__in=list(keys))
    by_scale = {}    # échelle → [(model, valeur, elo)] pour la confrontation

    for m in qs:
        cats = _local_categories(m)
        if not cats:
            report['without_category'] += 1
            continue
        alias = ALIAS.get(m.model_key)
        benchmarks, idents = [], []
        for cat in cats:
            benchmark, ids = _benchmark_for_category(m, cat, alias, sources, populations, served)
            idents = idents or ids
            if benchmark:
                benchmarks.append(benchmark)
        if not benchmarks:
            if alias or idents:
                # Identifiable mais absent des leaderboards : tracé, pas un échec. Un ALIAS qui
                # ne trouve rien se range ICI et jamais dans `without_identity` : c'est une
                # confirmation humaine démentie par la source (entrée retirée, slug changé),
                # donc un DÉFAUT à voir, pas une identité manquante.
                report['unmatched'].append(f'{m.model_key} [{cats[0]}]')
            else:
                # Aucune identité famille+version lisible : la question du banc ne s'est même
                # pas posée. Distinct d'un « sans banc » — le remède n'est pas un ALIAS mais
                # une identité (nom, `platform_ref` ou modèle de base exploitable).
                report['without_identity'].append(f'{m.model_key} [{cats[0]}]')
            if m.benchmark_index is not None:
                # Une note qu'aucune source ne donne PLUS (2026-11-02, décision de Fabien : la
                # garder, marquée) : ce jour-là, AA v5 ne notait plus gemma4:12b, sa note v4 restait. La retirer
                # ferait retomber le modèle à l'a priori ; la marque dit depuis quand elle n'est
                # plus confirmée. Pas de marque quand une source qui la notait MANQUAIT : rien ne
                # dit alors qu'elle ne la note plus.
                old = m.benchmark_meta or {}
                rated_by = {old.get('source')} | {b.get('source') for b in old.get('benchmarks') or []}
                report['kept_stale'].append(m.model_key)
                new = dict(old)
                if not old.get(STALE_KEY) and not (rated_by & unavailable_names):
                    new[STALE_KEY] = today
                # La note gardée entre dans l'historique (2026-12-05) : c'est la dernière que sa
                # source ait donnée, à la date de la synchro qui l'avait écrite.
                new[HISTORY_KEY] = remembered_notes(old, m.benchmark_index, {})
                # La ligne qu'aucune source ne note plus est celle que la note retenue sert d'abord
                # (`unified_index.REMEMBERED_KEY`, revérification du 2026-12-21) — gardée telle quelle
                # quand l'indice n'a pas été calculé cette nuit.
                if index_ok:
                    if remembered.get(m.model_key):
                        new[unified_index.REMEMBERED_KEY] = remembered[m.model_key]
                    else:
                        new.pop(unified_index.REMEMBERED_KEY, None)
                if not dry_run and new != old:
                    m.benchmark_meta = new
                    m.save(update_fields=['benchmark_meta'])
                if new.get(STALE_KEY):
                    retired.append(m)
            continue

        # Le banc PORTEUR est le premier apparié, donc celui du métier principal quand il l'est.
        # Si le métier principal n'a pas de banc et qu'un secondaire en a un, c'est ce dernier
        # qui porte l'index : `categorie` et `echelle` le nomment, donc rien n'est masqué —
        # une valeur mesurée et nommée vaut mieux qu'un NULL.
        carrier = benchmarks[0]
        meta = {'synced_at': timezone.now().isoformat(),
                **({'declared_alias': alias} if alias else {}),
                # Attribution DÉRIVÉE du registre : une source ajoutée s'y cite d'elle-même,
                # au lieu d'être oubliée dans une chaîne figée (l'Arena est sous CC-BY-4.0,
                # l'attribution est une OBLIGATION de licence, pas une politesse).
                'attribution': ' / '.join(s['label'] for s in SOURCES_BY_PRIORITY),
                'local_quant': 'score tiers = borne haute (mesuré fp8/16, local souvent Q4)'}
        # Clés À PLAT du banc porteur : la forme d'avant le 2026-09-01, à l'identique. Les
        # consommateurs (`to_dict`, cards, `_rank_key`) ne voient aucune différence.
        meta.update({k: v for k, v in carrier.items() if k != 'value'})
        # AJOUT : un banc par métier, chacun avec SON échelle nommée. Toujours présent, même
        # à un seul élément — un consommateur lit `bancs` sans avoir à tester sa présence.
        meta['benchmarks'] = benchmarks
        # Les capacités d'une note RETENUE (version retirée d'un classement, 2026-12-21,
        # `unified_index.REMEMBERED_KEY`) : à côté des bancs, lues pour une famille qu'ils ne donnent pas.
        if remembered.get(m.model_key):
            meta[unified_index.REMEMBERED_KEY] = remembered[m.model_key]
        # L'HISTORIQUE suit la ligne (2026-12-05) : la méta se réécrit à chaque synchro, l'historique
        # se PROLONGE — une échelle que plus rien ne donne y garde sa dernière note et sa date.
        meta[HISTORY_KEY] = remembered_notes(m.benchmark_meta, m.benchmark_index,
                                             _history_entries(meta, carrier['value'], today))
        report['matched'].append((m.model_key, carrier['category'], carrier['value'],
                                    carrier['scale'], carrier.get('arena_elo')))
        for b in benchmarks:
            by_scale.setdefault((b['category'], 'confront'), []).append(
                (m, b['value'], b.get('arena_elo'), b.get('source')))
        if not dry_run:
            m.benchmark_index = carrier['value']
            m.benchmark_meta = meta
            m.save(update_fields=['benchmark_index', 'benchmark_meta'])

    # Le PONT des notes retirées, une fois tous les historiques à jour (2026-12-05). Sur une synchro
    # ENTIÈRE seulement : bornée à quelques lignes (`keys`, après une installation), elle n'a lu les
    # populations que de ces lignes — le pont y perdrait son rang, et la ligne garde le sien.
    report['bridged'] = (bridge_retired_notes(retired, populations, dry_run=dry_run,
                                              keep=bool(unavailable_names))
                         if keys is None else [])

    # Confrontation par catégorie : inversions d'ordre AA↔Elo parmi les doubles appariés.
    # Dédoublonnée par PAIRE DE NOMS TIERS (une ligne `proposed:` et sa jumelle téléchargée
    # portent le même appariement — le 1er dry-run imprimait chaque inversion jusqu'à 4×).
    seen = set()
    for (cat, _), batch in by_scale.items():
        # Seuls les modèles dont l'index vient de la source PRIORITAIRE participent : un index
        # porté par une source de repli comparerait deux échelles, alors que la confrontation
        # exige deux mesures INDÉPENDANTES du même modèle. Lu depuis le registre plutôt
        # qu'écrit « != 'arena' », qui supposait qu'il n'existe jamais que deux sources.
        _primary = SOURCES_BY_PRIORITY[0]['source_name']
        pairs = [(m, v, e) for m, v, e, src in batch
                   if v is not None and e is not None and src == _primary]
        for i in range(len(pairs)):
            for j in range(i + 1, len(pairs)):
                (m1, a1, e1), (m2, a2, e2) = pairs[i], pairs[j]
                if (a1 - a2) * (e1 - e2) < 0:
                    pair = (cat,) + tuple(sorted((m1.name, m2.name)))
                    if pair not in seen:
                        seen.add(pair)
                        report['inversions'].append(
                            f"[{cat}] {m1.name} vs {m2.name} : AA {a1}/{a2} mais Elo {e1}/{e2}")
    return report
