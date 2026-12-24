"""
Prospection de modèles — version DÉTERMINISTE (sans LLM, sans scraping).

Interroge l'API officielle `huggingface_hub` pour lister les modèles notables d'une tâche
(triés par téléchargements) et signale ceux que WAMA possède déjà. C'est le socle factuel :
la couche multi-agents (lecture de benchmarks, confrontation d'avis, score de confiance)
viendra PAR-DESSUS ce signal, et toute intégration reste soumise à acceptation admin.

Mapping app WAMA → tâche HF dans `APP_TASKS`.
"""
from __future__ import annotations

import logging
import os
import re
from functools import lru_cache

from wama.common.external_sources import HUGGINGFACE, hf_platform_ref, hf_repo

logger = logging.getLogger(__name__)

# Tâche HuggingFace par défaut pour chaque app WAMA (point de départ de la prospection).
APP_TASKS = {
    'imager':       'text-to-image',
    'video':        'text-to-video',
    'transcriber':  'automatic-speech-recognition',
    'synthesizer':  'text-to-speech',
    'describer':    'image-text-to-text',
    'anonymizer':   'object-detection',
    'enhancer':     'image-to-image',
}

def hf_task_to_wama(pipeline_tag: str, tags=()):
    """
    (tâche NÔTRE, model_type) d'un dépôt HF, d'après son tag de pipeline ET les tags de sa
    carte. Les tags sont des DONNÉES déclarées par l'auteur — pas une devinette sur le nom,
    qui est la trappe interdite ailleurs (identité de la LoRA logo lue dans « max 768 px »).

    ⚠ Deux tags HF sont plus GROSSIERS que notre taxonomie et se tranchent ICI, par les tags
    de la carte : `image-to-image` couvre l'ÉDITION (Qwen-Image-Edit, FLUX Kontext),
    l'agrandissement et le débruitage ; `image-to-text` couvre l'OCR et le LÉGENDAGE (BLIP) ;
    `text-to-audio` couvre la musique et l'ambiance. Mesuré le 2026-09-02 sur les proposés du
    jour : FLUX.2-dev et FLUX.2-klein taggés `image-editing`, Qwen-Image-Edit/Kontext sans tag
    fin mais pipelines d'édition — aucun des six n'était un upscaler ; BLIP-base taggé
    `image-captioning`, manga-ocr et PP-OCRv5 sans ce tag → OCR.

    HORS de ces cas, la traduction est celle du CATALOGUE (`models.canonical_task` /
    `model_type_for_task`, alias composites compris) : cette fonction portait deux tables
    parallèles (`_HF_TAG_TASK`, `_TASK_MODEL_TYPE`) jusqu'au 2026-09-19 — mesuré alors,
    **0 désaccord** avec celles du catalogue, et 3 tags que seules celles-ci connaissaient.
    Elles ont donc déménagé dans `models.py` (`PLATFORM_TAG_ALIASES`) au lieu d'être
    maintenues en double. Un tag inconnu ne donne AUCUNE tâche (jamais le tag brut, qui
    serait hors `ModelTask`) et retombe sur `diffusion` pour la catégorie, comme avant.
    """
    from wama.model_manager.models import model_type_for_task, wama_task

    t = (pipeline_tag or '').strip().lower()
    bag = {str(x).lower() for x in (tags or [])}
    # ANALYSE DE MISE EN PAGE (2026-10-07) — tranchée par la CARTE, quel que soit le pipeline :
    # PP-DocLayoutV3 publie `object-detection`, PP-DocLayout-L `image-to-text`, et tous deux le
    # tag d'éditeur `layout_detection` (mesuré sur les cartes). Table Transformer ne porte que son
    # tag d'ARCHITECTURE (`table-transformer`, le même pour la détection de tableaux et pour la
    # reconnaissance de leur structure) : c'est une donnée déclarée, pas une devinette sur le nom
    # — et la détection de tableaux EST de l'analyse de mise en page. Sans cette règle, tous
    # entraient en `detect`, avec les détecteurs d'objets d'une scène.
    if bag & {'layout_detection', 'layout-detection', 'document-layout-analysis',
              'table-transformer'}:
        return 'layout-detection', 'vision'
    # TRANSCRIPTION MUSICALE MULTI-INSTRUMENT (2026-10-16) — tranchée par la CARTE : aucune tâche de
    # pipeline HuggingFace ne la nomme (`MuScriptor/muscriptor-large` n'en publie AUCUNE, et ses tags
    # disent `audio-to-midi`, `automatic-music-transcription`). Sans cette règle le dépôt NOMMÉ était
    # écarté de la prospection (« sa tâche n'entre pas dans le périmètre »).
    if bag & {'audio-to-midi', 'automatic-music-transcription', 'music-transcription'}:
        return 'audio-to-midi', 'music'
    # LECTURE OPTIQUE DE PARTITION (2026-11-06) — tranchée par la CARTE, AVANT `image-to-text` :
    # Transcoda publie `text-generation` et porte `image-to-text`, `omr` et
    # `optical-music-recognition` (mesuré sur sa carte) ; sans cette règle il entrait en OCR.
    if bag & {'optical-music-recognition', 'omr', 'image-to-score'}:
        return 'image-to-score', 'music'
    # SÉPARATION DE SOURCES (2026-11-12) — tranchée par la CARTE, AVANT `audio-to-audio` : les
    # séparateurs publient ce tag de pipeline, celui des débruiteurs (`audio-enhance`).
    if bag & {'music-source-separation', 'source-separation', 'audio-source-separation',
              'stem-separation'}:
        return 'audio-source-separation', 'music'
    if t == 'image-to-image':
        if any(k in bag for k in ('super-resolution', 'upscaling', 'upscale', 'image-restoration')):
            return 'upscale', 'upscaling'
        if any('denois' in k for k in bag):
            return 'denoise', 'upscaling'
        return 'image-to-image', 'diffusion'
    if t == 'image-to-text':
        if 'image-captioning' in bag:
            return 'captioning', 'vlm'
        return 'ocr', 'ocr'
    if t == 'image-text-to-text':
        # Les OCR DOCUMENTAIRES récents sont des VLM par leur architecture : mesuré le
        # 2026-10-10 sur olmOCR-Bench, 6 des 7 premiers (LightOnOCR-3, Chandra-2,
        # Infinity-Parser2, dots.mocr, DeepSeek-OCR-2, jina-ocr) publient ce pipeline — et tous
        # taguent `ocr`. Sans cette branche ils entraient en `captioning`, chez le describer.
        if 'ocr' in bag:
            return 'ocr', 'ocr'
        # 4ᵉ tag plus GROSSIER que nous, mesuré le 2026-09-19 sur une ligne RÉELLE du catalogue :
        # `nvidia/LocateAnything-3B` publie `pipeline_tag: image-text-to-text` (c'est un VLM par
        # son architecture) et tague `object-detection` — il LOCALISE des objets décrits en
        # texte. L'alias seul en faisait du `captioning`/`vlm` : faux métier, donc mauvais banc
        # et mauvaise sélection. Même règle que les branches ci-dessus : le TAG de la carte
        # départage ce que le pipeline_tag mélange.
        # La nuance « vocabulaire OUVERT » est désormais une tâche (décision de Fabien,
        # 2026-10-07) : un VLM qui localise ce qu'on lui DÉCRIT est la détection
        # `zero-shot-object-detection` de HuggingFace — pas le `detect` d'un détecteur à classes
        # fixes, avec qui il partageait les selects (l'anonymizer le proposait sans savoir le
        # lancer).
        if bag & {'object-detection', 'zero-shot-object-detection', 'grounding'}:
            return 'zero-shot-object-detection', 'vision'
    if t == 'token-classification':
        # 5ᵉ tag plus GROSSIER que nous (2026-10-28, ROADMAP §16.4bis) : HF y range la NER
        # générale (`Jean-Baptiste/camembert-ner`), l'étiquetage ET les détecteurs de données
        # personnelles. Mesuré sur les cartes ce jour-là : bardsai (`pii-detection`, `privacy`,
        # `anonymization`), fastino GLiNER2 (`pii`, `redaction`), piiranha (`piidetection`),
        # knowledgator (`PII`) le DÉCLARENT ; camembert-ner non. Sans tag, la catégorie reste
        # `nlp` mais AUCUNE tâche n'est inventée.
        if bag & {'pii', 'pii-detection', 'piidetection', 'privacy', 'anonymization',
                  'anonymisation', 'redaction', 'gdpr', 'deidentification', 'de-identification'}:
            return 'pii-detection', 'nlp'
        return None, 'nlp'
    if t == 'text-to-audio':
        # HF n'a qu'un tag pour la musique et l'ambiance ; les tags de la carte, eux, le disent
        # (mesuré le 2026-09-19 : ACE-Step 1.5 taggé `music`, `text2music`, catalogué en
        # AMBIANCE). Le composer sépare les deux métiers — on lit ce que l'éditeur déclare.
        if any(k in bag for k in ('music', 'text2music', 'text-to-music', 'music-generation')):
            return 'text-to-music', 'music'
        return 'text-to-audio', 'music'
    if t == 'audio-text-to-text' and 'automatic-speech-recognition' in bag:
        # 6ᵉ tag plus GROSSIER que nous (2026-12-09) : HF y range les modèles de langage qui
        # ÉCOUTENT. `microsoft/VibeVoice-ASR-HF` publie ce pipeline et DÉCLARE
        # `automatic-speech-recognition` sur sa carte (mesuré) : le dépôt nommé était écarté
        # (« tâche hors de ce que WAMA installe »). Sans ce tag, aucune tâche n'est inventée.
        t = 'automatic-speech-recognition'
    return wama_task(t), model_type_for_task(t) or 'diffusion'


def card_facts(pipeline_tag: str, tags=(), card_data=None, library_name: str = '') -> dict:
    """
    Ce que la CARTE HuggingFace dit d'un modèle, traduit en faits WAMA — MÉCANIQUEMENT, jamais
    par un LLM (doctrine `PROSPECTION_PIPELINE.md` : « tirer depuis la source est un geste
    mécanique ; un manifeste doit porter les mêmes faits qu'un candidat prospecté »).

    Rend `{task, model_type, capabilities: {task, languages?, vision?, tasks?}, engine}` :
      • la tâche, par `hf_task_to_wama` (pipeline ET tags), et ce que son tag composite dit de plus
        (`PLATFORM_TAG_FLAGS` : un modèle de conversation qui voit) ;
      • les LANGUES déclarées (`cardData.language` : code, liste de codes, ou « multilingual »
        → `['*']`) — le vocabulaire de `capabilities['languages']` que `lang_routing` lit ;
        mesuré le 2026-09-19 : canary en publie 25, le catalogue n'en avait aucune ;
      • le MOTEUR, quand `library_name` est un moteur qu'un backend WAMA sait servir
        (`engine_backends`) — `transformers`, `diffusers`… ; `nemo` n'en est pas un, et on ne
        pose rien plutôt qu'un moteur plausible.
    Une carte muette rend des clés absentes, jamais des valeurs inventées.
    """
    from wama.common.backends.manager import engine_backends

    task, model_type = hf_task_to_wama(pipeline_tag, tags)
    caps = _task_capabilities({}, task)
    # Ce que le tag COMPOSITE dit en plus de la tâche (`models.PLATFORM_TAG_FLAGS`, 2026-12-18) : un
    # `image-text-to-text` resté `text-generation` (aucun tag de carte plus fin) est un modèle de
    # conversation qui VOIT — l'image, son entrée et les tâches qu'elle ouvre s'écrivent par la règle
    # de toute découverte (`add_flagged_modalities`), comme pour le même modèle servi par Ollama.
    from wama.model_manager.models import (PLATFORM_TAG_FLAGS, add_flagged_modalities,
                                           canonical_task)
    tag = (pipeline_tag or '').strip().lower()
    flags = PLATFORM_TAG_FLAGS.get(tag) if task and canonical_task(tag) == task else None
    if flags:
        caps.update(flags)
        add_flagged_modalities(caps, flags)
    data = {}
    if card_data:
        try:
            data = card_data.to_dict() if hasattr(card_data, 'to_dict') else dict(card_data)
        except Exception:
            data = {}
    # `languages` (au pluriel) : la clé qu'une carte écrit parfois à la place de `language` — mesuré
    # le 2026-12-23 sur Salesforce/blip-image-captioning-large (`languages: [en]`) : l'éditeur la
    # déclare, la lecture la perdait.
    languages = declared_languages(data.get('language') or data.get('languages'))
    if languages:
        caps['languages'] = languages
    engine = (library_name or '').strip().lower()
    engine = engine if engine and engine in engine_backends() else None
    return {'task': task, 'model_type': model_type, 'capabilities': caps, 'engine': engine}


def declared_languages(language) -> list:
    """Les langues qu'un ÉDITEUR déclare (`language` de la carte du Hub, `general.languages` des
    métadonnées d'un GGUF servi par Ollama — 2026-12-22) dans le vocabulaire de
    `capabilities['languages']` que `lang_routing` lit ; `[]` quand il ne dit rien.

    Un code, ou une liste de codes. « multilingual » → `['*']`. Code COURT (`fr-FR` → `fr`,
    2026-10-01), par la règle commune `model_capabilities.language_base` (2026-12-23 ; la
    comparaison de `lang_routing` passe aussi par la langue de base depuis ce jour). Doublons
    retirés, ordre gardé. Une ÉTIQUETTE n'est pas une langue (`code`, que portent les modèles de
    programmation) : la forme du vocabulaire, celle que le validateur
    du manifeste exige (2026-11-06)."""
    if isinstance(language, str):
        language = [language]
    if not isinstance(language, (list, tuple)):
        return []
    from wama.common.utils.model_capabilities import is_language_tag, language_base
    codes = list(dict.fromkeys(language_base(x) for x in language if x and str(x).strip()))
    if any(c in ('multilingual', 'multi') for c in codes):
        return ['*']
    return [c for c in codes if is_language_tag(c)]


def _task_capabilities(caps: dict, task: str) -> dict:
    """Les capacités d'une proposition pour CETTE tâche — `models.capabilities_for_task`, où la
    règle vit depuis le 2026-12-18 (l'installation la lit aussi, `provenance`).

    POURQUOI (2026-10-11, fil n° 38) : une proposition ne portait que `{'task'}` — aucune des 17
    propositions OCR n'avait de modalités, et `list_ai_models(task='ocr', modality='image')` de
    l'assistant les écartait toutes. Une ligne ne les recevait qu'à son INSTALLATION."""
    from ..models import capabilities_for_task
    return capabilities_for_task(caps, task)


def _metrique_declaree(card_data):
    """
    Metrique d'evaluation auto-declaree dans le `model-index` de la carte HF, ou None.

    C'est le seul signal de QUALITE que la plateforme expose ; tout le reste (telechargements,
    likes) mesure la popularite. Mais elle est auto-declaree, non verifiee, et calculee sur le
    jeu de validation de l'AUTEUR : deux modeles a 0.98 et 0.95 ne sont pas comparables s'ils
    n'ont pas ete evalues sur le meme jeu. On rend donc le jeu et le drapeau `verifie` avec la
    valeur -- de quoi trier des candidats, pas de quoi conclure.
    """
    if not card_data:
        return None
    try:
        donnees = card_data.to_dict() if hasattr(card_data, 'to_dict') else dict(card_data)
    except Exception:
        return None
    index = donnees.get('model-index') or donnees.get('model_index') or []
    for entree in index:
        for resultat in (entree.get('results') or []):
            jeu = ((resultat.get('dataset') or {}).get('name')) or ''
            for metrique in (resultat.get('metrics') or []):
                valeur = metrique.get('value')
                if isinstance(valeur, (int, float)):
                    return {
                        'nom': metrique.get('name') or metrique.get('type') or 'metrique',
                        'valeur': float(valeur),
                        'jeu': jeu,
                        'verifie': bool(metrique.get('verified')),
                    }
    return None


def _sans_suffixe_date(repo_id: str) -> str:
    """`qwen/qwen-image-edit-2511` → `qwen/qwen-image-edit` : le suffixe `-AAMM` (4 chiffres,
    mois plausible) que Qwen, Kimi… accolent à leurs versions. Un nombre qui n'est pas un
    mois (`-1024`, `-7000`) ou une taille (`-8b`) reste en place."""
    import re
    return re.sub(r'-(2[3-9])(0[1-9]|1[0-2])$', '', (repo_id or '').lower())


def prospect_hf(task: str, limit: int = 15, library: str | None = None, min_downloads: int = 0,
                search: str | None = None, sort: str = 'downloads'):
    """
    Top modèles HF d'une `task` (par téléchargements), avec flag « déjà dans WAMA ».
    Retourne {'ok': True, 'task': str, 'candidates': [...]} ou {'ok': False, 'error': str}.

    `search` restreint aux modèles dont le nom contient les termes donnés. Sans lui, une tâche
    large ne rend que les modèles les plus téléchargés — pour `object-detection`, des détecteurs
    COCO génériques, jamais les spécialisés qu'on cherche (visage, plaque). Constaté le
    2026-08-04 en cherchant à remplacer les modèles visage/plaque de l'anonymizer.
    """
    try:
        from huggingface_hub import HfApi
    except ImportError:
        return {'ok': False, 'error': "huggingface_hub non installé (pip install huggingface_hub)"}

    from wama.common.external_sources import model_page_url
    from wama.model_manager.models import AIModel
    # « Déjà chez nous » s'indexe sur `platform_ref`, que la provenance vérifiée pose aussi
    # (backfill_platform_refs / manifeste) sur les modèles découverts par scan disque. Sans ça,
    # morsetechlab/yolov11-license-plate-detection ressortait « ★ NOUVEAU » alors que ses 5
    # fichiers sont installés — la veille proposait de télécharger l'existant (2026-08-12).
    have = catalogue_repos(AIModel.objects.all())
    # 2026-09-02 : un dépôt qui ne diffère d'un déclaré que par un SUFFIXE DATÉ est la même
    # famille — `Qwen/Qwen-Image-Edit-2509` proposé alors que l'imager déclare `…-2511`
    # (mesuré : la proposition d'une VERSION ANTÉRIEURE passait le dédoublonnage). On compare
    # aussi les identifiants sans leur date (`-AAMM`) : `have_famille`.
    have_famille = {_sans_suffixe_date(h) for h in have}

    api = HfApi()
    # huggingface_hub 1.x : filtrage par tâche = `pipeline_tag` (pas `task`), librairie via `filter`.
    # `sort` : 'downloads' (éprouvé) ou 'trendingScore' (ce qui MONTE — seul tri qui fait
    # sortir une famille fraîchement publiée avant qu'elle domine les téléchargements ;
    # vérifié 2026-08-18 : le top downloads text-to-video ignorait les sorties de la semaine).
    kwargs = {'pipeline_tag': task, 'sort': sort, 'limit': limit,
              'expand': ['downloads', 'likes', 'lastModified', 'pipeline_tag', 'cardData']}
    if library:
        kwargs['filter'] = library
    if search:
        kwargs['search'] = search
    try:
        models = list(api.list_models(**kwargs))
    except Exception as e:
        # Repli si `expand` non supporté/incompatible avec ce filtre.
        kwargs.pop('expand', None)
        try:
            models = list(api.list_models(**kwargs))
        except Exception as e2:
            return {'ok': False, 'error': f"{type(e2).__name__}: {e2}"}
    # Garantir l'ordre décroissant par téléchargements quel que soit le défaut de l'API.
    models.sort(key=lambda m: getattr(m, 'downloads', 0) or 0, reverse=True)

    candidates = []
    for m in models:
        dl = getattr(m, 'downloads', 0) or 0
        if dl < min_downloads:
            continue
        lm = getattr(m, 'last_modified', None)
        carte = getattr(m, 'card_data', None)
        licence, base_model = None, None
        language = None
        if carte is not None:
            try:
                cd = carte.to_dict() if hasattr(carte, 'to_dict') else dict(carte)
                licence = cd.get('license')
                # Le modèle de BASE déclaré par la carte : c'est lui qui porte la licence
                # d'un dérivé (cf. `analyze_license`). Chaîne ou liste selon les cartes.
                base_model = cd.get('base_model')
                # Les LANGUES déclarées (2026-09-19) — lues ici, dans la MÊME requête, pour que
                # le candidat les porte (`card_facts`).
                language = cd.get('language')
            except Exception:
                licence = None
        candidates.append({
            'language': language,
            'repo_id': m.id,
            'downloads': dl,
            'likes': getattr(m, 'likes', 0) or 0,
            'pipeline_tag': getattr(m, 'pipeline_tag', None) or task,
            'tags': [str(x) for x in (getattr(m, 'tags', None) or [])],
            'base_model': base_model,
            'last_modified': lm.isoformat() if hasattr(lm, 'isoformat') else (lm or None),
            'have': (m.id.lower() in have
                     or _sans_suffixe_date(m.id.lower()) in have_famille),
            'metrique': _metrique_declaree(carte),
            'license': licence,
            # La fiche, lue au registre des sources (`model_page_url`, 2026-10-22).
            'url': model_page_url(hf_platform_ref(m.id)),
        })
    return {'ok': True, 'task': task, 'candidates': candidates}


# ── Balayage HF → candidats `is_proposed` (cards UI) ───────────────────────────────
# Tâches HF balayées : catégorie d'installation (= valeur ModelType, cf. model_locations),
# plancher de poids (un modèle SOUS ce poids est un LoRA/config pour la génération, mais un
# YOLO légitime pèse 13 Mo — d'où le plancher PAR TÂCHE), plafond de candidats (une liste
# que personne ne lit ne vaut pas mieux qu'une liste vide — même règle que MAX_PAR_ROLE).
# Déclaratif : élargir la prospection = ajouter une entrée, pas du code.
#
# Absents du BALAYAGE : `image-text-to-text` — et c'est un choix de VOLUME, pas d'exclusion
# (corrigé le 2026-12-18 : ce commentaire le disait « doublon du rôle Ollama `vlm` », et la
# recherche nommée en tirait le refus de tout VLM qui ne tague pas une tâche plus fine, ce que
# Fabien n'avait jamais décidé). Le dépôt d'un VLM ENTRE par sa carte (`card_facts`) : OCR s'il
# tague `ocr`, détection s'il tague la détection, sinon modèle de conversation qui voit, sous la
# règle `text-generation` ci-dessous. Les OCR documentaires de ce pipeline arrivent aussi par les
# CLASSEMENTS (`seed_benchmark_candidates`, 2026-10-10) ; un VLM servi par Ollama par la
# bibliothèque (`seed_named_search`, 2026-12-04). `lipsync` (aucun pipeline_tag HF ; la
# prospection avatars est un chantier séparé — PROSPECTION_AVATARS).
HF_TASKS = {
    # Génération (imager / vidéo) — étendu le 2026-08-18
    'text-to-image':  {'category': 'diffusion', 'poids_min_go': 1.0,   'max': 5},
    'text-to-video':  {'category': 'diffusion', 'poids_min_go': 1.0,   'max': 5},
    'image-to-video': {'category': 'diffusion', 'poids_min_go': 1.0,   'max': 5},
    # Vidéo multimodale — MiniMax-H3 est taggé `image-text-to-video` : invisible des deux
    # tâches ci-dessus alors que ses dérivés text-to-video saturaient le trending
    # (mesuré 2026-08-28). `text-to-audio-video` = vidéo + audio synchronisés, même famille.
    'image-text-to-video': {'category': 'diffusion', 'poids_min_go': 1.0, 'max': 5},
    'text-to-audio-video': {'category': 'diffusion', 'poids_min_go': 1.0, 'max': 5},
    # Parole (transcriber / synthesizer) — ⚠ TTS : vérifier la LICENCE sur la card (souvent NC)
    'automatic-speech-recognition': {'category': 'speech', 'poids_min_go': 0.05, 'max': 3},
    'text-to-speech':               {'category': 'speech', 'poids_min_go': 0.05, 'max': 3},
    # Image → image (enhancer)
    'image-to-image': {'category': 'upscaling', 'poids_min_go': 0.05, 'max': 3},
    # Détection (anonymizer…) — top downloads = COCO génériques ; les spécialisés
    # (visage/plaque) exigent `search`, cf. docstring prospect_hf (leçon 2026-08-04)
    'object-detection': {'category': 'vision', 'poids_min_go': 0.005, 'max': 3},
    # Musique (composer)
    'text-to-audio': {'category': 'music', 'poids_min_go': 0.05, 'max': 3},
    # OCR / documents (reader)
    'image-to-text': {'category': 'ocr', 'poids_min_go': 0.05, 'max': 3},
    # LLM aux POIDS du Hub (2026-10-22, essai d'AirLLM demandé par Fabien) : les LLM locaux
    # passent par Ollama (GGUF), qu'un moteur couche par couche ne lit pas — sans cette entrée,
    # aucun dépôt `text-generation` ne pouvait être proposé, donc installé par la route.
    'text-generation': {'category': 'llm', 'poids_min_go': 0.5, 'max': 3},
}

#: Un dépôt de génération sous ce poids est un LoRA/config, pas un modèle installable seul.
_MIN_WEIGHT_GB = 1.0

#: Motifs de BRUIT dans l'id d'un dépôt de génération : dérivés (LoRA, quantifs, repacks
#: d'outils tiers) qui noient les modèles canoniques — mesuré 2026-08-18 : le trending
#: text-to-video était aux 3/4 des LoRA MiniMax-H3 de particuliers.
_NOISE_MARKERS = ('lora', 'gguf', 'comfyui', 'repackaged', 'fp8', 'bnb',
                 'int4', 'int8', 'fp4', 'nvfp4', '4bit',
                 'coreml', 'mlx',   # formats Apple : non chargeables sur l'hôte CUDA
                 # marqueurs déjà dans _QUANT_MARKERS mais absents d'ici : mesuré 2026-08-28,
                 # « Hippotes/LTX-2.3-quants » passait le seeding comme canonique
                 'quant', 'awq', 'gptq',
                 # add-ons non autonomes (même famille que `lora`) : mesuré 2026-08-29,
                 # « MiniMax-H3-Fun-Controlnet-Union » et « MiniMax-H3-Motion-Adapter »
                 # proposés comme canoniques alors qu'ils exigent le modèle de base
                 'controlnet', 'adapter')


#: Extensions de fichiers de POIDS (pour le détail par fichier des dépôts quantisés).
#: Remontée ici le 2026-09-07 avec la dérivation qui l'emploie — elle vivait 190 lignes plus
#: bas, à côté de la seule fonction qui la lisait.
#: ⚠ `.onnx` AJOUTÉ le 2026-09-19 : son absence faisait peser faux une composition DÉJÀ
#: déclarée — `huggingface:onnx-community/Kokoro-82M-v1.0-ONNX` déclare le rôle
#: `acoustic_model` sur `onnx/model.onnx`, et le relevé rendait 0,027 Go (ses seules voix
#: `.bin`) pour un modèle de 0,3 Go, le rôle principal comptant pour RIEN. WAMA catalogue de
#: vrais modèles ONNX (ce Kokoro, les 6 YOLO/ONNX de l'anonymizer, les upscalers de l'enhancer) :
#: pour eux l'ONNX n'est pas la copie d'un autre moteur, c'est LE modèle.
#: *Une extension absente d'une liste ne produit pas d'erreur — elle produit un zéro.*
#: ⚠ `.nemo` AJOUTÉ le 2026-09-28 : l'archive NeMo EST le modèle (canary-1b-v2, parakeet-tdt,
#: 6,4 et 2,5 Go installés) — sans elle, le prédicat de complétude les aurait dits « sans poids ».
_WEIGHT_EXTS = ('.gguf', '.safetensors', '.bin', '.pt', '.pth', '.onnx', '.nemo')

#: Formats de poids qui PROUVENT un moteur à eux seuls : l'archive ne s'ouvre que par lui. UNE
#: table, lue par les deux producteurs du moteur — les rôles wama-dev-ai (`role_utils`, où elle
#: est née le 2026-10-01 pour le `.nemo` de LinTO) et la dérivation du balayage
#: (`model_registry`). `.onnx` (2026-10-06, Swin2SR d'Optimum) : un graphe ONNX ne s'exécute que
#: par un runtime ONNX, `onnxruntime` est le seul que WAMA sert ; le `config.json` recopié du
#: modèle d'origine faisait dériver `transformers`, qui n'ouvre pas un `.onnx`. Un format absent
#: ne prouve rien (`.safetensors` se lit par dix libs).
WEIGHT_FORMAT_ENGINES = {'.nemo': 'nemo', '.onnx': 'onnxruntime'}


def _siblings(repo_id: str):
    """`[(nom, taille_octets)]` de TOUS les fichiers d'un dépôt — la SEULE requête HTTP de
    l'inventaire (2026-09-07).

    Domicile unique de ce geste : il partait en DEUX exemplaires dans ce fichier
    (`_repo_weight_gb` et l'ex-`_weight_files`, 170 lignes d'écart, même appel), et les deux
    étaient invoqués sur le MÊME dépôt à quatre lignes d'écart dans `install_options` — donc
    deux allers-retours HTTP par variante. Les DÉRIVATIONS, elles, restent distinctes : le
    poids total compte TOUS les fichiers, la liste de poids n'en garde que certains. C'est
    l'appel qui était en double, pas le calcul.

    None = dépôt injoignable, à distinguer d'un dépôt VIDE (`[]`) : l'un est une panne,
    l'autre un fait. À réserver aux candidats RETENUS, pas au listing.
    """
    files = hub_files(repo_id)
    return None if files is None else [(s.rfilename, s.size or 0) for s in files]


def hub_files(repo_id: str, revision: str = None, token=None, repo_type: str = 'model'):
    """Les fichiers d'un dépôt TELS QUE LE HUB LES PUBLIE (`RepoSibling` : nom, taille, blob git,
    et pour un fichier LFS son `sha256`), à une révision — la requête de l'inventaire
    (`_siblings`), et celle qui vérifie une installation (`model_installer.verify_hf_snapshot`,
    2026-11-05 : le Hub publie l'empreinte de chaque fichier, l'installation ne la lisait pas).

    `token` : celui du téléchargement (`False` = aucun, jamais le jeton de l'instance à la place).
    `repo_type` : `dataset` pour un jeu de données (`datasets.acquire`, 2026-12-20) — la même
    lecture, le même contrôle. None = dépôt injoignable — même distinction que `_siblings`.
    """
    try:
        from huggingface_hub import HfApi
        info = _hub_call(lambda: HfApi().repo_info(repo_id, repo_type=repo_type, revision=revision,
                                                   files_metadata=True, token=token), repo_id)
        return list(info.siblings or [])
    except Exception as e:
        logger.debug("[hub_files] fichiers publiés de %s indéterminables : %s", repo_id, e)
        return None


def _poids_total_gb(fichiers):
    """Go de la somme de TOUS les fichiers, ou None — dérivation PURE, aucun réseau.
    `0` rend None : un dépôt dont les tailles sont absentes n'est pas un dépôt vide."""
    total = sum(t for _, t in (fichiers or []))
    return round(total / 1024 ** 3, 1) if total else None


def _fichiers_de_poids(fichiers):
    """`[(nom, taille)]` des seuls fichiers de POIDS — dérivation PURE, aucun réseau."""
    return [(n, t) for n, t in (fichiers or []) if n.lower().endswith(_WEIGHT_EXTS)]


def _repo_vram_gb(files) -> float:
    """VRAM des poids pleins d'un dépôt du Hub d'après son INVENTAIRE (`_siblings`), 0.0 s'il est
    inconnu — un dépôt sans ligne au catalogue, donc sans moteur connu : la SOMME de ses composants
    (`model_installer.components_of_files`, le lecteur de l'installation), sinon l'estimation
    commune (`model_registry._estimated_vram`, poids du dépôt × 1,2). La règle de `_option_vram_gb`
    pour un candidat qui a sa ligne ; écrite le 2026-11-11 pour les MEMBRES de la famille d'un
    modèle, que « dépôt × 1,2 » jugeait sur leurs copies monofichier et leurs précisions publiées."""
    from .memory_manager import peaks_from_weights
    from .model_installer import components_of_files
    from .model_registry import _estimated_vram
    full = peaks_from_weights(components_of_files(files)).get('full')
    if full:
        return round(float(full), 1)
    total = _poids_total_gb(files)
    return _estimated_vram(int(total * 1024 ** 3), False) if total else 0.0


def _repo_weight_gb(repo_id: str):
    """Poids total d'un dépôt HF en Go, ou None si indéterminable. Un appel HTTP par dépôt.
    Conservée : trois appelants ne veulent QUE cette valeur (`prospect_hf_seed` ×2,
    `views.install` pour sa garde d'espace) et n'ont pas à connaître l'inventaire."""
    return _poids_total_gb(_siblings(repo_id))


def local_revision(snapshot_root):
    """Le dossier dont les chemins de `local_inventory` sont RELATIFS : la révision la plus
    récente sous `snapshots/` d'une racine `models--org--nom`, ou le dossier de poids lui-même.
    None si absent ou sans révision. Nommé à part (2026-09-20) parce qu'un second lecteur —
    l'en-tête safetensors par composant — doit rouvrir ces mêmes fichiers : il lui faut la même
    base, pas une seconde règle de choix de révision."""
    from pathlib import Path

    root = Path(snapshot_root) if snapshot_root else None
    if root is None or not root.is_dir():
        return None
    if not (root / 'snapshots').is_dir():
        return root
    revisions = [p for p in (root / 'snapshots').iterdir() if p.is_dir()]
    if not revisions:
        return None
    return max(revisions, key=lambda p: p.stat().st_mtime)


def local_inventory(snapshot_root):
    """`[(chemin relatif, taille)]` d'un modèle INSTALLÉ — le jumeau LOCAL de `_siblings`
    (2026-09-19), même forme, pour que `model_installer.components_of_files` pèse un snapshot
    sur disque exactement comme un dépôt distant. Aucun réseau, aucun chargement.

    `snapshot_root` : la racine `models--org--nom` du cache HF (on prend la révision la plus
    récente sous `snapshots/`), ou directement un dossier de poids.

    ⚠ ON PÈSE LES BLOBS, PAS LES LIENS — mesuré le 2026-09-19 sur LTX-Video 13B installé : le
    snapshot porte `vae/text_encoder/…` et `vae/transformer/…`, liens vers les MÊMES blobs que
    `text_encoder/…` et `transformer/…` (22 blobs pour 34 liens). Un parcours qui pèse les
    chemins comptait 86 Go pour ~44 de poids réels. Chaque blob compte donc UNE fois, attribué
    au chemin le moins profond — la convention `premier segment = composant` reste vraie pour
    lui. Les tailles sont celles des cibles (les liens eux-mêmes pèsent 79 octets).

    None = dossier absent (indéterminable), à distinguer d'un dossier VIDE (`[]`).
    """
    import os

    revision = local_revision(snapshot_root)
    if revision is None:
        return None
    seen = {}                         # blob réel → (profondeur, chemin relatif, taille)
    for p in revision.rglob('*'):
        if not p.is_file():           # suit les liens ; un lien cassé n'est pas un fichier
            continue
        try:
            size = p.stat().st_size
        except OSError:
            continue
        rel = p.relative_to(revision).as_posix()
        blob = os.path.realpath(p)
        depth = rel.count('/')
        current = seen.get(blob)
        if current is None or depth < current[0]:
            seen[blob] = (depth, rel, size)
    return sorted((rel, size) for _, rel, size in seen.values())


def installed_weights_complete(snapshot_root) -> bool:
    """Un modèle installé porte-t-il des POIDS complets ? — LE jugement « téléchargé » (2026-09-28).

    POURQUOI. Deux jugements coexistaient et aucun ne regardait les poids : la découverte des apps
    (`model_registry._check_hf_model_downloaded`) se contentait d'un dossier muni de `snapshots/`
    ou `blobs/`, le balayage générique ajoutait seulement « pas de blob `.incomplete` ». Cas
    mesuré : Qwen3-ASR-1.7B, dont le chargement avorté du 25/09 (architecture inconnue de
    transformers) avait laissé un `snapshots/` de CONFIG seule (4 Mo) — catalogué « ready », donc
    ni signalé par `verify_models`, ni annoncé par `model_readiness` avant un premier lancement
    qui aurait tiré 4,7 Go en silence.

    Composé de ce qui existe, sans règle neuve : la règle `.incomplete` du balayage, l'inventaire
    LOCAL (`local_inventory`, la même lecture que la pesée par composant) et la liste d'extensions
    de poids de ce module (`_WEIGHT_EXTS`, que `model_anatomy` lit aussi). Accepte une racine
    `models--org--nom` ou un dossier de poids direct (CTranslate2, `.pt` d'une famille).

    ⚠ Ne dit PAS où sont les poids : c'est `model_locations.installed_snapshots`, qui retient
    exprès un dossier incomplet — la désinstallation doit pouvoir le trouver pour le retirer.
    ⚠ Une RECETTE sans poids propres (pipeline pyannote : un `config.yaml`, ses poids sont ses
    composants) n'a rien à y faire : l'appelant la déclare comme telle.
    """
    from pathlib import Path

    root = Path(snapshot_root) if snapshot_root else None
    if root is None or not root.is_dir():
        return False
    blobs = root / 'blobs'
    if blobs.is_dir() and any(blobs.glob('*.incomplete')):
        return False
    files = local_inventory(root)
    return bool(files) and any(rel.lower().endswith(_WEIGHT_EXTS) for rel, _ in files)


def safetensors_facts(path):
    """`{'params': nombre de paramètres, 'dtypes': [...]}` lus dans l'EN-TÊTE seul d'un
    `.safetensors` (8 octets de longueur + JSON), ou None s'il n'est pas lisible. Aucun tenseur
    n'est chargé : c'est ce qui rend le pic PAR PRÉCISION calculable sans GPU — 17,43 Md de
    paramètres en BF16 = 32,5 Go, en 8 bits 17,4, en 4 bits 8,7 (HunyuanImage 2.1, mesuré le
    2026-09-19, quand son manifeste déclare 16). `components_of_files` pèse des fichiers et ne
    lit volontairement pas les dtypes ; ceci est le complément, local par nature.
    """
    import json
    import struct

    try:
        with open(path, 'rb') as fh:
            length = struct.unpack('<Q', fh.read(8))[0]
            if not 0 < length <= 256 * 1024 * 1024:
                return None
            header = json.loads(fh.read(length))
    except (OSError, ValueError, struct.error):
        return None
    if not isinstance(header, dict):
        return None
    params, by_dtype = 0, {}
    for key, tensor in header.items():
        if key == '__metadata__' or not isinstance(tensor, dict):
            continue
        count = 1
        for dim in tensor.get('shape') or []:
            count *= int(dim)
        params += count
        dtype = str(tensor.get('dtype') or '') or None
        if dtype:
            by_dtype[dtype] = by_dtype.get(dtype, 0) + count
    # `params_by_dtype` (2026-09-20, question de la sœur) : un fichier MÉLANGE les précisions
    # (normes en F32 à côté de poids BF16, courant) — le pic « tel que stocké » se calcule tenseur
    # par tenseur (Σ params × octets du dtype), pas sur un dtype « dominant ».
    return {'params': params, 'dtypes': sorted(by_dtype), 'params_by_dtype': by_dtype}


def precision_of_files(revision, files_by_role) -> dict:
    """`{rôle: {'params', 'dtypes'}}` — la PRÉCISION de chaque composant, lue dans les en-têtes
    safetensors des fichiers que la dérivation a RETENUS (`components_of_files(...)['files']`,
    2026-09-20 : les chemins par rôle sont rendus précisément pour ça — aucun second tri des
    jeux, jumeaux ou variantes ici). Les shards d'un rôle s'additionnent ; un rôle sans
    `.safetensors` lisible (GGUF, ONNX, `.bin`, dépôt frère hors de cette révision) n'apparaît
    pas — l'absence se lit, elle ne vaut pas zéro. `revision` : la base des chemins
    (`local_revision`). Aucun tenseur chargé.
    """
    from pathlib import Path

    if not revision or not files_by_role:
        return {}
    base = Path(revision)
    out = {}
    for role, entries in files_by_role.items():
        params, by_dtype = 0, {}
        for entry in entries or []:
            rel = entry[0] if isinstance(entry, (tuple, list)) else entry
            if not str(rel).lower().endswith('.safetensors'):
                continue
            facts = safetensors_facts(base / rel)
            if not facts:
                continue
            params += facts['params']
            for dtype, n in (facts.get('params_by_dtype') or {}).items():
                by_dtype[dtype] = by_dtype.get(dtype, 0) + n
        if params:
            # Deux termes pour le lecteur du pic : Σ par dtype (tel que stocké) et le total
            # (casté par le chargeur : total × octets du dtype cible).
            out[role] = {'params': params, 'dtypes': sorted(by_dtype), 'params_by_dtype': by_dtype}
    return out


def remote_precision(repo_id: str, files_by_role) -> dict:
    """JUMEAU DISTANT de `precision_of_files`, même forme `{rôle: {params, dtypes,
    params_by_dtype}}` — pour un CANDIDAT, dont aucun fichier n'est sur disque (2026-09-23).
    `parse_safetensors_file_metadata` ne lit que l'EN-TÊTE de chaque fichier retenu (requête de
    plage), jamais un tenseur — fichier par fichier, parce que `get_safetensors_metadata` ne voit
    que la racine du dépôt et rate les sous-dossiers d'un dépôt diffusers (mesuré sur Wan).
    `{}` si rien n'est lisible : l'absence se lit, elle ne vaut pas zéro. Sans cette lecture, le
    pic d'un encodeur stocké en F32 (UMT5 de Wan : 21 Go) passait pour celui qu'il aura chargé
    en bf16 (10,6)."""
    if not repo_id or not files_by_role:
        return {}
    try:
        from huggingface_hub import HfApi
        api = HfApi()
    except Exception:
        return {}
    out = {}
    for role, entries in files_by_role.items():
        by_dtype = {}
        for entry in entries or []:
            rel = str(entry[0] if isinstance(entry, (tuple, list)) else entry)
            if not rel.lower().endswith('.safetensors'):
                continue
            try:
                counts = api.parse_safetensors_file_metadata(repo_id, rel).parameter_count or {}
            except Exception as e:
                logger.debug("[prospect_hf] en-tête %s:%s illisible : %s", repo_id, rel, e)
                continue
            for dtype, n in counts.items():
                by_dtype[dtype] = by_dtype.get(dtype, 0) + n
        if by_dtype:
            out[role] = {'params': sum(by_dtype.values()), 'dtypes': sorted(by_dtype),
                         'params_by_dtype': by_dtype}
    return out


#: Marqueurs de QUANTISATION/repack dans l'id d'un dépôt dérivé. Sous-ensemble de
#: `_NOISE_MARKERS` (moins `lora` — un adaptateur n'est pas une variante du modèle — et moins
#: `coreml`/`mlx`, inchargeables sur l'hôte CUDA), plus les schémas absents du bruit
#: (`awq`, `gptq`…). `comfy` couvre les repacks Comfy-Org/ComfyUI : single-file + variantes
#: fp8 SANS marqueur dans l'id du dépôt (mesuré 2026-08-26 : le repack le plus téléchargé
#: de MiniMax-Music3, 551 k, était invisible sans lui).
_QUANT_MARKERS = ('gguf', 'fp8', 'bnb', 'int4', 'int8', 'fp4', 'nvfp4',
                 '4bit', '8bit', 'awq', 'gptq', 'quant', 'comfy')


def bare_name(text) -> str:
    """Un nom de dépôt ou une saisie réduits à leurs lettres et chiffres, sans casse — « Voice
    Isolator », « voice_isolator » et « voice-isolator » sont le même nom. LA forme sous laquelle
    deux écritures d'un nom de modèle se comparent : le filtre des variantes
    (`names_the_same_model`) et la désignation d'une recherche ciblée (`seed_hf_search`)."""
    import re
    return re.sub(r'[^a-z0-9]', '', str(text or '').lower())


#: L'étiquette de PRÉCISION d'un poids quantifié (convention llama.cpp : `Q4_K_M`, `IQ3_XS`, `BF16`…)
#: — une fois, pour le nom d'un fichier GGUF (`_GGUF_QUANT`) et pour le nom d'un dépôt qui
#: reconditionne (`is_repack_name`).
PRECISION_LABEL = r'(?:I?Q\d+(?:_[0-9A-Z]+)*|BF16|F16|F32)'


def _name_tokens(text) -> list:
    """Les MOTS d'un nom de dépôt, en minuscules : coupés aux tirets, soulignés, espaces et barres,
    et au point SAUF entre deux chiffres — un numéro de version reste un mot (« LTX-2.5 » →
    `ltx`, `2.5` ; « flux.2-dev » → `flux`, `2`, `dev`)."""
    return [t for t in re.split(r'[^0-9a-z.]+|(?<!\d)\.|\.(?!\d)', str(text or '').lower()) if t]


def _name_run(target: str, tokens: list):
    """`(début, fin)` de la suite de MOTS dont l'écriture nue (`bare_name`) est `target`, sinon None."""
    bare = [bare_name(t) for t in tokens]
    for i in range(len(bare)):
        acc = ''
        for j in range(i, len(bare)):
            acc += bare[j]
            if acc == target:
                return i, j + 1
            if not target.startswith(acc):
                break
    return None


def names_the_same_model(base_repo: str, variant_repo: str) -> bool:
    """Le dépôt `variant_repo` porte-t-il le NOM COMPLET du modèle `base_repo` (alphanumérique, sans
    casse) ? — le filtre STRICT d'une variante quantisée : « chandra-ocr-2 » dans
    « chandra-ocr-2-GGUF », oui ; « Qwen3-4B-Base » dans « Qwen3-Embedding-4B-GGUF », non (un
    affinage du même socle, pas sa quantification). Lu par `quantized_variants` et par la provenance
    (`provenance.quantized_base_identity`), qui confronte à lui l'étiquette du Hub.

    Le nom se compare par MOTS entiers (2026-12-08) : il se cherchait comme une sous-chaîne, et
    « ltx2 » se trouvait dans « ltx25 » — `comfyicu/LTX-2.5` passait pour une variante de
    `Lightricks/LTX-2` (mesuré en base sur les propositions enregistrées)."""
    target = bare_name(str(base_repo or '').split('/')[-1])
    return bool(target) and _name_run(target, _name_tokens(variant_repo)) is not None


def is_repack_name(original: str, repo_id: str) -> bool:
    """`repo_id` reconditionne-t-il `original` d'après son seul NOM — quand sa carte ne le déclare
    pas (`repack_original` lit la carte) ? Le nom complet de l'original (`names_the_same_model`), et
    ce que le nom porte EN PLUS ne dit que l'emballage : un marqueur de quantification
    (`_QUANT_MARKERS`) ou une précision (`PRECISION_LABEL`) — l'auteur lui-même compris
    (`black-forest-labs/flux-3-image-klein-comfy`). Rien en plus : un AUTRE auteur, reconditionneur
    connu (`Comfy-Org/Flux-2-Dev` reprend `flux.2-dev`).

    Le filtre de la recherche ciblée lisait un marqueur N'IMPORTE OÙ dans l'identifiant, auteur
    compris : `Comfy-Org/LongCat-Video-Avatar` passait pour une variante de
    `meituan-longcat/LongCat-Video` (un autre modèle — mesuré en base le 2026-12-08)."""
    org, _, name = str(repo_id or '').partition('/')
    target = bare_name(str(original or '').split('/')[-1])
    run = _name_run(target, _name_tokens(name)) if name and target else None
    if run is None:
        return False
    tokens = _name_tokens(name)
    rest = tokens[:run[0]] + tokens[run[1]:]
    if not rest:                 # le même nom : un reconditionneur connu, jamais l'auteur lui-même
        return (org.lower() != str(original).split('/')[0].lower()
                and any(marker in org.lower() for marker in _QUANT_MARKERS))
    plain = [t for t in rest if not any(marker in t for marker in _QUANT_MARKERS)]
    return not plain or re.fullmatch(rf'(?i){PRECISION_LABEL}', '_'.join(plain)) is not None


def quantized_variants(repo_id: str, limit: int = 5) -> list[dict]:
    """
    Dépôts HF dérivés QUANTISÉS d'un modèle (GGUF/FP8/4-8bit/AWQ…), triés par téléchargements.

    Ce qui est du BRUIT pour le listing des canoniques (`_NOISE_MARKERS` les écarte du seeding)
    est l'INFORMATION du juge de confiance : un gros modèle se juge sur sa meilleure variante,
    pas sur ses poids pleins. Vécu 2026-08-26 : MiniMax-Music3 rejeté à 10 % « 53 Go > 24 Go »
    alors que son repack single-file dominait les téléchargements de la famille.

    Recherche LARGE (radical sans le numéro de version final — « MiniMax-Music » retrouve
    « MiniMax-Music-3 », tiret inséré par le repackageur), filtre STRICT (le nom complet
    normalisé alphanumérique
    doit apparaître dans l'id candidat + un marqueur de quantisation). Réseau : 2 requêtes.

    None = recherche NON LUE (le Hub a refusé malgré l'attente, réseau) — à distinguer d'une
    liste vide, qui est un fait : l'appelant ne fige rien et réessaiera (le `_siblings` d'ici).
    """
    import re
    try:
        from huggingface_hub import HfApi
    except ImportError:
        return []

    nom_court = repo_id.split('/')[-1]
    radical = re.sub(r'[-_ ]?\d+(\.\d+)?$', '', nom_court) or nom_court

    vus, variantes = {repo_id.lower()}, []
    api = HfApi()
    for terme in dict.fromkeys((nom_court, radical)):        # dédupliqué, ordre stable
        try:
            depots = _hub_call(lambda: list(api.list_models(
                search=terme, sort='downloads', limit=100, expand=['downloads', 'likes'])),
                f"search={terme}")
        except Exception as e:
            logger.warning("[quantized_variants] recherche « %s » non lue : %s", terme, e)
            return None
        for d in depots:
            did = d.id.lower()
            if did in vus or not names_the_same_model(repo_id, d.id):
                continue
            if not any(m in did for m in _QUANT_MARKERS):
                continue
            vus.add(did)
            variantes.append({'repo_id': d.id,
                              'downloads': getattr(d, 'downloads', 0) or 0,
                              'likes': getattr(d, 'likes', 0) or 0})
    variantes.sort(key=lambda v: v['downloads'], reverse=True)
    return variantes[:limit]


#: Lien d'une fiche du Hub vers un dépôt (`huggingface.co/org/nom`) ou une collection
#: (`huggingface.co/collections/org/slug`).
_HUB_LINK = re.compile(r'huggingface\.co/(collections/)?([\w.-]+)/([\w.-]+)')

#: Membres de famille gardés au plus par modèle — chacun coûte une lecture de ses fichiers.
FAMILY_MAX = 8

#: Collections de l'auteur dépliées au plus (une requête chacune).
FAMILY_COLLECTIONS_MAX = 3


def family_members(repo_id: str, api=None, memo: dict | None = None):
    """
    Les membres de la FAMILLE OFFICIELLE d'un modèle — les autres modèles que son AUTEUR relie à
    lui —, triés par téléchargements, ou None quand le Hub n'a pas pu être lu (rien n'est figé).

    Ce que l'auteur publie, et rien d'autre (2026-11-10, demande de Fabien : « si je ne précise pas
    suffisamment ma recherche, je risque d'installer un moins bon modèle que le meilleur qui
    pourrait tenir en VRAM ») :
      • les dépôts de l'auteur que sa FICHE cite (ACE-Step : son tableau « Model Zoo ») ;
      • les modèles de ses COLLECTIONS qui contiennent ce modèle ou un dépôt cité ;
    restreints aux dépôts de l'auteur de la MÊME tâche (`pipeline_tag`), sans les dépôts
    quantisés (ce sont des précisions, `quantized_variants`) ni les reconditionnements d'un membre
    (« acestep-v15-xl-sft-diffusers » est « acestep-v15-xl-sft »).

    ⚠ Mesuré le jour même : l'auteur ne relie pas toute sa famille. La fiche de la SFT 2 Md cite
    la base, la SFT et la ligne principale ; celle de la XL-SFT cite les XL et les modèles de
    langage ; leur seule collection lisible ne porte que les XL. Une famille rendue ici est
    donc ce que l'auteur DIT, pas un inventaire.
    `memo` : les listes d'un AUTEUR (ses dépôts d'une tâche, ses collections), lues une fois par
    un passage qui parcourt plusieurs de ses modèles (`seed_hf_family_upgrades`).
    ⚠ Et la TAILLE ne classe pas les membres : la SFT (son DiT seul, 4,8 Go) pèse moins que la
    ligne turbo principale (9 Go, modèle de langage et VAE compris). D'où des OPTIONS montrées,
    jamais recommandées par le poids (`recommended_option`) ; leur qualité relative se juge sur
    la fiche (le jury de prospection la lit).
    """
    if '/' not in (repo_id or ''):
        return []
    org = repo_id.split('/')[0]
    response = hub_raw_file(repo_id, 'README.md', timeout=(5, 30))
    if response is None or response.status_code not in (200, 404):
        return None
    text = response.text if response.status_code == 200 else ''
    cited = {f"{owner}/{name}".lower() for is_collection, owner, name in _HUB_LINK.findall(text)
             if not is_collection and owner.lower() == org.lower()}
    try:
        from huggingface_hub import HfApi
        api = api or HfApi()
        tag = getattr(_hub_model_info(api, repo_id), 'pipeline_tag', None)
        if not tag:
            return []
        memo = {} if memo is None else memo
        if (org, tag) not in memo:
            memo[(org, tag)] = {m.id.lower(): m for m in _hub_call(lambda: list(api.list_models(
                author=org, pipeline_tag=tag, expand=['downloads', 'likes'], limit=200)),
                f"author={org}")}
        same_task = memo[(org, tag)]
        anchors = cited | {repo_id.lower()}
        collected = set()
        if org not in memo:
            memo[org] = _hub_call(lambda: list(api.list_collections(owner=org, limit=50)),
                                  f"collections={org}")
        collections = memo[org]
        relevant = [c for c in collections
                    if any((i.item_id or '').lower() in anchors for i in (c.items or []))]
        for c in relevant[:FAMILY_COLLECTIONS_MAX]:
            if ('collection', c.slug) not in memo:
                memo[('collection', c.slug)] = _hub_call(lambda c=c: api.get_collection(c.slug),
                                                         f"collection={c.slug}")
            collected |= {i.item_id.lower() for i in memo[('collection', c.slug)].items
                          if i.item_type == 'model'}
    except HubRateLimited:
        return None
    except Exception as e:
        logger.warning("[family_members] %s non lu : %s", repo_id, e)
        return None
    candidates = [same_task[r] for r in (cited | collected) - {repo_id.lower()} if r in same_task]
    names = [repo_id] + [m.id for m in candidates]
    members = []
    for m in candidates:
        low = m.id.lower()
        if any(marker in low for marker in _QUANT_MARKERS):
            continue
        if any(other != m.id and len(other) < len(m.id) and names_the_same_model(other, m.id)
               for other in names):
            continue                                       # un reconditionnement d'un membre
        members.append({'repo_id': m.id, 'downloads': getattr(m, 'downloads', 0) or 0,
                        'likes': getattr(m, 'likes', 0) or 0})
    members.sort(key=lambda m: m['downloads'], reverse=True)
    return members[:FAMILY_MAX]


#: Licences SPDX standard SANS restriction territoriale : le texte n'est pas relu.
_SAFE_LICENSES = {'apache-2.0', 'mit', 'bsd-2-clause', 'bsd-3-clause', 'cc0-1.0',
                   'cc-by-4.0', 'openrail', 'openrail++', 'bigscience-openrail-m'}


def analyze_license(repo_id: str, license_id: str = '', base_model=None, _profondeur: int = 0):
    """
    Verdict de COMPATIBILITÉ de licence d'un candidat, pour AFFICHAGE sur la card —
    JAMAIS pour éliminer (décision Fabien 2026-08-29 : le choix reste à l'utilisateur).

    Né du cas MiniMax-H3 : la card disait `license: other` — opaque — alors que le TEXTE
    excluait l'Union européenne (« Excluded Territories »), le piège Hunyuan à l'identique.
    Un identifiant SPDX permissif (`_SAFE_LICENSES`) rend None (rien à afficher) ; sinon
    le texte du fichier LICENSE est lu (endpoint `raw` — AUCUN passage par le cache HF,
    zéro résidu disque) et scanné pour les clauses territoriales.

    ⚠ LICENCE À DOUBLE ÉTAGE (2026-09-02, question de Fabien sur H3-Turbo). Un dérivé
    (distillation, fine-tune, merge) reste un « Model Derivative » soumis à l'accord du
    modèle AMONT : le tag `apache-2.0` que `lightx2v/Minimax-h3-Turbo` s'est donné ne lève
    rien. Or ce tag est SPDX permissif, donc la garde rendait None et la card se taisait —
    pendant que la card du modèle de base affichait « UE EXCLUE ». La carte du dérivé
    DÉCLARE son `base_model` : on hérite donc du verdict du modèle de base, en le DISANT
    (`herite_de`). Un dérivé sans `base_model` déclaré reste hors de portée — un tag ne
    dit pas ce que son auteur a omis.

    Retour : None | {'verdict': 'exclusion_ue'|'restriction_territoriale'|'a_verifier',
    'label': str, 'detail': str, ['herite_de': str]}. Mémoïsé par process (lru_cache) — le
    tri tendance renouvelle la liste à chaque clic, le texte d'une licence ne change pas.
    """
    lid = (license_id or '').strip().lower()
    propre = None if lid in _SAFE_LICENSES else _analyze_license_text(repo_id, lid)
    if propre and propre['verdict'] != 'a_verifier':
        return propre          # un verdict territorial PROPRE prime sur l'héritage
    bases = base_model if isinstance(base_model, (list, tuple)) else ([base_model] if base_model else [])
    if _profondeur < 2:        # un dérivé de dérivé remonte d'un cran, pas à l'infini
        for base in bases:
            base = str(base or '').strip()
            if not base or base.lower() == (repo_id or '').lower():
                continue
            # La licence du modèle de base n'est pas connue ici : son texte est lu.
            v = analyze_license(base, '', None, _profondeur + 1)
            if v and v['verdict'] != 'a_verifier':
                return {'verdict': v['verdict'],
                        'label': f"{v['label']} (modèle de base)",
                        'detail': f"hérité de {base} — un dérivé reste un « Model Derivative » "
                                  f"soumis à l'accord amont, quel que soit son propre tag "
                                  f"({lid or '?'}). {v['detail']}",
                        'herite_de': base}
    return propre


@lru_cache(maxsize=256)
def _analyze_license_text(repo_id: str, lid: str):
    import re

    try:
        from huggingface_hub import HfApi
        siblings = HfApi().model_info(repo_id).siblings or []
        fichiers = [s.rfilename for s in siblings
                    if 'licen' in s.rfilename.lower() and '/' not in s.rfilename]
        if not fichiers:
            return {'verdict': 'a_verifier', 'label': 'licence à vérifier',
                    'detail': f"licence « {lid or '?'} » sans fichier LICENSE lisible "
                              "dans le dépôt — lire la card avant d'installer"}
        texte = hub_raw_file(repo_id, fichiers[0]).text.lower()   # None → « illisible » plus bas
        m = re.search(r'excluded\s+territor|restricted\s+territor', texte)
        if not m:
            # Filet plus large : « european union » cité dans un contexte d'exclusion.
            for hit in re.finditer(r'european union', texte):
                fenetre = texte[max(0, hit.start() - 300):hit.start() + 300]
                if 'exclud' in fenetre or 'prohibit' in fenetre or 'not apply' in fenetre:
                    m = hit
                    break
        if m:
            i = m.start()
            fenetre = texte[max(0, i - 400):i + 600]
            extrait = ' '.join(texte[max(0, i - 120):i + 240].split())
            ue = 'european union' in fenetre
            return {
                'verdict': 'exclusion_ue' if ue else 'restriction_territoriale',
                'label': 'UE EXCLUE par la licence' if ue else 'restriction territoriale',
                'detail': f'« …{extrait}… »',
            }
        return {'verdict': 'a_verifier', 'label': 'licence à vérifier',
                'detail': f"licence non standard ({lid or '?'}) — aucun marqueur "
                          "territorial détecté ; lire le texte avant d'installer"}
    except Exception as e:
        logger.debug("[analyze_license] %s illisible : %s", repo_id, e)
        return {'verdict': 'a_verifier', 'label': 'licence à vérifier',
                'detail': f"texte de licence illisible ({lid or '?'})"}



def _declared_original(row) -> str:
    """L'original qu'une proposition QUANTIFIE d'après ce que sa carte déclarait — son identité
    `AIModel.quantized_base` (la relation `quantized`), confrontée à la règle de `repack_original` —,
    '' sinon. Le `base_model` seul ne suffit pas : la relation n'est pas gardée à l'écriture, et sans
    elle un affinage se lirait en reconditionnement (`Austriani/TwIL-8B-ARA-Abliterated` sous
    `webAI-Official/TwIL-8B`, mesuré en base le 2026-12-08)."""
    base = row.quantized_base
    return (repack_original(row.hf_repo, {'base_model': base, 'base_model_relation': 'quantized'})
            or '') if base else ''


def repack_proposals(rows) -> dict:
    """`{clé d'une proposition: clé de la proposition qu'elle reconditionne}` parmi `rows`.

    Décision de Fabien du 2026-12-08 : les propositions déjà ENREGISTRÉES se regroupent comme la
    recherche ciblée les grouperait aujourd'hui (« un dépôt qui reconditionne un retenu ne prend pas
    de place : il est l'une de ses options », 2026-11-10) — à la LECTURE, rien n'est effacé : un
    CLASSEMENT (`WAMA_CONCEPTS.md §5`). L'original se lit à la carte déclarée (`repack_original`),
    sinon au seul nom (`is_repack_name`) ; il doit être lui-même une proposition de `rows`, et pas
    un reconditionnement (on remonte à la tête). Lu par la page du catalogue, l'assistant et les
    options d'installation de l'original (`proposed_repacks_of`)."""
    props = [r for r in rows if r.is_proposed and r.hf_repo]
    by_repo = {r.hf_repo.lower(): r for r in props}
    declared = {row.model_key: _declared_original(row).lower() for row in props}
    declared_count: dict = {}
    for orig in declared.values():
        if orig:
            declared_count[orig] = declared_count.get(orig, 0) + 1
    parent: dict = {}
    for row in props:
        target = by_repo.get(declared[row.model_key])
        if target is None and any(marker in row.hf_repo.lower() for marker in _QUANT_MARKERS):
            # Plusieurs copies du même nom peuvent être proposées (l'officiel et un miroir) : celle
            # que d'autres propositions DÉCLARENT pour original, puis la plus téléchargée.
            named = [o for o in props if o is not row and is_repack_name(o.hf_repo, row.hf_repo)]
            target = max(named, default=None, key=lambda o: (
                declared_count.get(o.hf_repo.lower(), 0), _proposal_downloads(o)))
        if target is not None and target is not row:
            parent[row.model_key] = target.model_key
    out = {}
    for key, head in parent.items():
        seen = {key}
        while head in parent and head not in seen:
            seen.add(head)
            head = parent[head]
        if head not in parent:                 # une boucle ne désigne aucune tête : rien de rangé
            out[key] = head
    return out


def fold_repacks(rows) -> tuple:
    """Le regroupement à la LECTURE d'un ensemble montré : (les lignes sans les reconditionnements
    rangés sous leur original, {clé de l'original: [dépôts rangés]}). Il se fait DANS l'ensemble
    montré, après ses filtres — un reconditionnement dont l'original n'y est pas reste visible
    (revérification du 2026-12-08 : la page et l'assistant le faisaient sur deux ensembles)."""
    rows = list(rows)
    folded = repack_proposals(rows)
    variants: dict = {}
    for row in rows:
        if row.model_key in folded:
            variants.setdefault(folded[row.model_key], []).append(row.hf_repo)
    return [r for r in rows if r.model_key not in folded], variants


def proposed_repacks_of(cand) -> list:
    """Les propositions qui reconditionnent la proposition `cand` (`repack_proposals`)."""
    from wama.model_manager.models import AIModel
    if not getattr(cand, 'is_proposed', False):
        return []
    rows = list(AIModel.objects.filter(is_proposed=True).only(
        'model_key', 'platform_ref', 'extra_info', 'is_proposed'))
    folded = repack_proposals(rows)
    return [r for r in rows if folded.get(r.model_key) == cand.model_key]


def _proposal_downloads(row) -> int:
    """Les téléchargements que la proposition a relevés au Hub, 0 sinon."""
    return int(((row.extra_info or {}).get('prospect') or {}).get('downloads') or 0)


def install_options(cand, with_family: bool = True) -> dict:
    """
    Options d'installation EXPLICITES d'un candidat HF : poids pleins + variantes quantisées,
    chacune avec son poids disque — l'information à montrer AVANT d'installer, pour que
    l'utilisateur choisisse en connaissance de cause (demande Fabien 2026-08-27 : le juge
    évaluait la faisabilité sur les variantes quantisées, mais l'installation tirait les
    poids pleins du dépôt canonique — 54 Go inexploitables sur 24 Go de VRAM).

    Un dépôt GGUF porte souvent PLUSIEURS niveaux de quantisation : l'option descend alors au
    FICHIER (une ligne par .gguf, la taille du fichier ≈ la VRAM nécessaire), et l'installation
    se fera par `allow_patterns` — jamais le dépôt entier. Les relevés (1 requête réseau par
    variante) sont PERSISTÉS dans `extra_info['prospect']['quant_variants']` : payés une fois.

    LA RECOMMANDATION se calcule ICI, une fois pour la page et pour l'assistant (2026-10-29,
    demande de Fabien : « régler le problème à l'installation une seule fois pour tout le
    monde »). Elle vivait dans le JavaScript de la page (« la première variante quantisée de
    20 Go au plus ») et aurait présélectionné, pour olmOCR-2, une variante MLX que rien ne lit
    sur cette machine ; l'assistant, lui, n'en avait aucune. Chaque option dit si elle TOURNE
    ici (`runnable`, sinon `reason` — `_runtime_gap`) et sa VRAM estimée ; `recommended` désigne
    la plus précise qui tient sur la carte (`recommended_option`).

    Retourne {'choice': bool, 'recommended': int | None, 'options': [{ref, file, label,
    disk_gb, vram_note, downloads, kind, runnable, reason, vram_estimated_gb, fits}]} — liste
    plate, prête pour l'UI.
    """
    prospect = dict((cand.extra_info or {}).get('prospect') or {})
    if cand.source == 'ollama':
        options = _judged(_library_options(cand), cand)
        return {'choice': len(options) > 1, 'options': options,
                'recommended': recommended_option(options)}
    if hub_spec(prospect).get('kind') != 'hf':
        return {'choice': False, 'options': [], 'recommended': None}

    by_ollama = _ollama_runs_task(_candidate_task(cand))
    # Le dépôt du candidat EST un dépôt GGUF (une recherche ciblée en propose : « PaddleOCR-VL-1.6 »
    # a écrit `mradermacher/PaddleOCR-VL-1.6-GGUF`, 2026-10-11) et sa tâche est servie par Ollama :
    # ses PROPRES fichiers sont les choix, par Ollama. Ses « poids pleins » par le Hub tiraient le
    # dépôt ENTIER (4,1 Go, toutes les quantifications) vers un dossier que rien ne lit.
    own_gguf = prospect.get('own_gguf') if by_ollama else []
    a_persister = False
    if by_ollama and (own_gguf is None or (own_gguf and 'own_projector' not in prospect)):
        repo_files = _siblings(cand.hf_repo)
        own_gguf = _gguf_files(repo_files)
        if repo_files is not None:          # injoignable : on réessaiera, rien n'est figé
            prospect['own_gguf'] = own_gguf
            prospect['own_projector'] = _has_projector(name for name, _ in repo_files)
            a_persister = True
    # Une tâche qui LIT des images (ses modalités, `default_inputs_for`) exige le projecteur de
    # vision dans le dépôt : Ollama le tire avec le modèle, et sans lui il installe un modèle AVEUGLE
    # (« image input is not supported »). Mesuré le 2026-10-11 : PaddleOCR-VL-1.6 et LightOnOCR-3-4B
    # installés depuis des dépôts de quantification sans `mmproj` ont rendu un texte vide.
    needs_projector = _needs_projector(cand)

    variants = prospect.get('quant_variants')
    variants_read = True
    if variants is None:
        a_persister = True
        variants = quantized_variants(cand.hf_repo)
        if variants is None:            # le Hub n'a pas répondu : rien n'est figé, on réessaiera
            variants, variants_read = [], False
    # Les reconditionnements de CE modèle qui attendent en proposition sont SES options (2026-12-08,
    # décision de Fabien : regroupés à la lecture, rien d'effacé — `repack_proposals`), même quand
    # la recherche des variantes du Hub ne les rend pas (une carte muette, au-delà de sa limite).
    # Ils ne sont pas GARDÉS parmi les variantes du Hub (revérification du 2026-12-08) : relus à
    # chaque appel, une proposition refusée ou retirée cesse d'être une option. Seul ce que leur
    # dépôt a coûté à lire (poids, fichiers) est gardé, par dépôt (`repack_reads`).
    known = {str(v.get('repo_id') or '').lower() for v in variants}
    hub_count = len(variants)
    repack_reads = prospect.get('repack_reads') or {}
    variants = list(variants) + [
        dict(repack_reads.get(row.hf_repo.lower()) or {}, repo_id=row.hf_repo,
             downloads=_proposal_downloads(row))
        for row in proposed_repacks_of(cand) if row.hf_repo.lower() not in known]
    enrichies = []
    for v in variants:
        v = dict(v)
        besoin_taille = v.get('disk_gb') is None
        besoin_fichiers = 'files' not in v
        # UNE requête pour les deux besoins : ils portaient sur le MÊME dépôt et partaient
        # chacun en HTTP (2 allers-retours PAR VARIANTE, sur une boucle). Les deux gardes
        # restent DISTINCTES — une variante peut n'avoir besoin que de l'une des deux.
        fichiers = _siblings(v['repo_id']) if (besoin_taille or besoin_fichiers) else None
        if besoin_taille:
            v['disk_gb'] = _poids_total_gb(fichiers)
            a_persister = True
        if besoin_fichiers:
            v['files'] = [{'file': nom, 'gb': round(taille / 1024 ** 3, 1)}
                          for nom, taille in _fichiers_de_poids(fichiers)]
            a_persister = True
        if 'quant_method' not in v and _reads_quant_method(v['repo_id'], v.get('files')):
            # La quantification qu'un dépôt du Hub DÉCLARE (`config.json`) dit la librairie qu'il
            # exige — lue une fois, gardée ; un Hub muet ne fige rien.
            method = _quant_method(v['repo_id'])
            if method is not None:
                v['quant_method'] = method
                a_persister = True
        enrichies.append(v)
    if not own_gguf and 'own_quant_method' not in prospect \
            and _reads_quant_method(cand.hf_repo, None):
        method = _quant_method(cand.hf_repo)
        if method is not None:
            prospect['own_quant_method'] = method
            a_persister = True
    # La FAMILLE de l'auteur (`family_members`, 2026-11-10) : d'autres modèles, montrés avec leur
    # poids, lus une fois et gardés comme les variantes. Un dépôt GGUF (`own_gguf`) est la
    # quantification d'un modèle, pas un modèle d'auteur : sa « famille » serait celle du publieur.
    # `with_family=False` : qui ne MONTRE pas les options (`needs_variant_choice`, à chaque
    # installation) ne paie pas leur lecture ; une famille déjà lue reste montrée.
    family = [] if own_gguf else prospect.get('family')
    if family is None and not with_family:
        family = []
    family_read = family is not None
    if family is None:
        family = family_members(cand.hf_repo)
        family_read = family is not None
        family = [dict(m, disk_gb=_poids_total_gb(files), vram_gb=_repo_vram_gb(files))
                  for m, files in ((m, _siblings(m['repo_id'])) for m in family or [])]
        if family_read:
            prospect['family'] = family
            a_persister = True
    if a_persister:
        if variants_read:
            prospect['quant_variants'] = enrichies[:hub_count]
        prospect['repack_reads'] = {v['repo_id'].lower(): {k: v[k] for k in ('disk_gb', 'files', 'quant_method')
                                                           if k in v}
                                    for v in enrichies[hub_count:]}
        info = dict(cand.extra_info or {})
        info['prospect'] = prospect
        cand.extra_info = info
        cand.save(update_fields=['extra_info'])

    if own_gguf:
        # Un dépôt GGUF n'a jamais de « poids pleins » ; sans projecteur exigé, aucune option.
        own_ok = prospect.get('own_projector') or not needs_projector
        options = [_gguf_option(cand.hf_repo, f, by_ollama, None)
                   for f in _gguf_choices(own_gguf)] if own_ok else []
    else:
        options = [{
            'ref': cand.hf_repo, 'file': None,
            'label': f"Poids pleins — {cand.hf_repo}",
            'disk_gb': cand.disk_gb or None,
            'vram_note': "",
            'downloads': None, 'kind': 'full',
            'quant_method': prospect.get('own_quant_method') or '',
        }]
    for v in enrichies:
        ggufs = _gguf_choices(v.get('files'))
        if ggufs and needs_projector \
                and not _has_projector(f['file'] for f in (v.get('files') or [])):
            continue                         # dépôt sans projecteur : un modèle aveugle
        if ggufs:
            # Une ligne PAR fichier gguf : c'est le fichier qu'on installe, pas le dépôt.
            for f in ggufs:
                options.append(_gguf_option(v['repo_id'], f, by_ollama, v.get('downloads')))
        else:
            options.append({
                'ref': v['repo_id'], 'file': None,
                'label': v['repo_id'],
                'disk_gb': v.get('disk_gb'),
                'vram_note': "",
                'downloads': v.get('downloads'), 'kind': 'variant',
                'quant_method': v.get('quant_method') or '',
            })
    installed = _installed_repos() if family else set()
    for m in family:
        if m['repo_id'].lower() in installed:
            continue                         # déjà chez nous : compté, pas reproposé
        options.append({
            'ref': m['repo_id'], 'file': None,
            'label': f"Famille de l'auteur — {m['repo_id']}",
            'disk_gb': m.get('disk_gb'), 'vram_note': "",
            'downloads': m.get('downloads'), 'kind': 'family', 'quant_method': '',
            # Son pic, lu à ses composants (`_repo_vram_gb`) ; une famille lue avant le 2026-11-11
            # ne le porte pas, `_option_vram_gb` l'estime alors au poids du dépôt.
            'vram_gb': m.get('vram_gb'),
        })
    if any(o['kind'] == 'full' for o in options):
        # Le poids PAR COMPOSANT des poids pleins, relevé UNE fois et gardé, comme les variantes —
        # par le lecteur que le jury emploie déjà (`prospect_agents._attach_weights` →
        # `components_for_spec`, celui de l'installation) : `_option_vram_gb` en tire le pic que
        # le lancement demandera. Un Hub muet n'écrit rien (on repassera).
        from .prospect_agents import _attach_weights
        _attach_weights(cand)
    _judged(options, cand)
    offered = [o for o in options if o['kind'] == 'family']
    # Savoir si l'on a vu le MEILLEUR de la famille (levier 5) : ce que l'auteur relie, ce qui en
    # est déjà installé, ce qui est proposé et ce qui tient — `read` faux = le Hub n'a pas répondu.
    coverage = {'read': family_read, 'members': len(family),
                'installed': sum(1 for m in family if m['repo_id'].lower() in installed),
                'offered': len(offered), 'fitting': sum(1 for o in offered if o['fits'])}
    refusal = '' if options else no_option_reason(cand)
    return {'choice': len(options) > 1, 'options': options,
            'recommended': recommended_option(options), 'family': coverage,
            **({'refusal': refusal} if refusal else {})}


def no_option_reason(cand) -> str:
    """Pourquoi un dépôt GGUF n'offre RIEN à installer. Dit avec les options (2026-12-24) : la page
    ouvrait « Installer ce modèle ? » et le refus n'arrivait qu'après le clic."""
    return (f"« {cand.name} » n'a aucun fichier exécutable par Ollama : son dépôt ne porte pas le "
            "projecteur de vision (mmproj) qu'exige sa tâche — installer une autre proposition.")


def _judged(options, cand) -> list:
    """Chaque option dit si elle est celle qu'on a DEMANDÉE (`own`), si elle TOURNE ici et si elle
    TIENT sur la carte — un jugement, quelle que soit la source (Hub, bibliothèque Ollama)."""
    from wama.common.services.resource_governor import fits_alone
    card_gb = _gpu_total_gb()
    asked = str((cand.name if cand.source == 'ollama' else cand.hf_repo) or '').lower()
    for o in options:
        # Le dépôt du candidat LUI-MÊME (ses poids pleins, ses fichiers GGUF) : celui qu'on a
        # demandé, que `recommended_option` préfère à poids égal à une copie d'un tiers.
        o['own'] = str(o.get('ref') or '').lower() == asked
        o['reason'] = _runtime_gap(o, cand)
        o['runnable'] = not o['reason']
        o['vram_estimated_gb'] = _option_vram_gb(o, cand)
        # Tiendrait-il sur la carte VIDE ? La règle du gouverneur, None sans GPU ni poids connu.
        o['fits'] = fits_alone(o['vram_estimated_gb']) if o['vram_estimated_gb'] else None
        if o['fits'] is False and o.get('driver') == 'ollama':
            # Servie par Ollama (2026-12-18), l'option TOURNE quand même : le démon verse les
            # couches en trop en mémoire vive, plus lente — le sélecteur l'assume au-delà du seuil
            # de qualité (`model_selector._best_by_vram`). Le verdict `fits` reste « ne tient pas »,
            # dit à côté de la note que l'option porte déjà (sa VRAM, sa marge de contexte).
            spill = (f"ne tient pas sur la carte ({card_gb:.0f} Go) : Ollama en versera une partie "
                     "en mémoire vive, plus lente")
            o['vram_note'] = (f"{o['vram_note']} — {spill}" if o['vram_note'] else
                              f"VRAM estimée {o['vram_estimated_gb']:.1f} Go : {spill}")
        elif o['fits'] is False and not o['vram_note']:
            o['vram_note'] = (f"VRAM estimée {o['vram_estimated_gb']:.1f} Go : ne tient pas sur la "
                              f"carte ({card_gb:.0f} Go) sans quantisation ni déchargement")
    return options


#: Premier mot d'une étiquette Ollama qui dit la TAILLE du modèle : `95b`, `e4b`, `270m`, `8x7b`.
_TAG_SIZE = re.compile(r'(?:e?\d+(?:\.\d+)?[bm]|\d+x\d+(?:\.\d+)?b)', re.I)
#: Mots d'étiquette qui disent la PRÉCISION ou l'emballage, jamais un autre modèle.
_TAG_PRECISION = re.compile(rf'(?:{PRECISION_LABEL}|(?:nv|mx)?fp\d+|int\d+|gguf|mlx|qat)', re.I)


def _tag_size(tag: str) -> str:
    first = (tag or '').split('-')[0]
    return first.lower() if _TAG_SIZE.fullmatch(first) else ''


def _tag_words(tag: str) -> list:
    """Ce qu'une étiquette dit AU-DELÀ de la taille et de la précision : `31b-it-q8_0` → [],
    `31b-coding-mtp-bf16` → ['coding', 'mtp'] — un autre modèle, pas une quantification."""
    from .benchmark_sync import CONDITIONING_WORDS
    silent = (CONDITIONING_WORDS - {'base'}) | {'latest'}
    return [w for w in (tag or '').lower().split('-')
            if w and w not in silent and not _TAG_SIZE.fullmatch(w)
            and not re.fullmatch(r'a\d+(?:\.\d+)?b', w) and not _TAG_PRECISION.fullmatch(w)]


def _library_tags(name: str, tag: str) -> list | None:
    """Les étiquettes que la bibliothèque Ollama publie pour le MÊME modèle que `name:tag`, une par
    CONTENU : `[{tag, aliases, digest, gb, format, quantization, parameters}]`, la plus lourde d'abord.
    None quand la bibliothèque ne répond pas.

    Le même modèle = la même TAILLE : `gemma4:12b` n'est pas une quantification de `gemma4:e4b`.
    `latest` ne dit pas la sienne : c'est celle de l'étiquette de taille au même contenu (digest).
    Plusieurs étiquettes nomment souvent un même contenu (`latest` = `95b-a7b` = `95b-a7b-q4_K_M`) :
    une option, sous l'étiquette demandée si elle en est, sinon la plus explicite."""
    from concurrent.futures import ThreadPoolExecutor

    from . import ollama_registry as reg
    listed = reg.every_tag(name)
    if listed is None:
        return None
    # Une étiquette servie par le nuage d'Ollama n'a pas de poids : rien à télécharger.
    listed = [t for t in dict.fromkeys([tag, *listed]) if 'cloud' not in t.lower().split('-')]
    with ThreadPoolExecutor(max_workers=8) as pool:
        def read(tags):
            return {f['tag']: f for f in pool.map(lambda t: reg.tag_facts(name, t), tags) if f}
        size = _tag_size(tag)
        facts = read([tag])
        if not size and any(_tag_size(t) for t in listed):
            plain = read([t for t in listed if _tag_size(t) and not _tag_words(t)
                          and not any(_TAG_PRECISION.fullmatch(w) for w in t.split('-'))])
            facts.update(plain)
            asked = (facts.get(tag) or {}).get('digest')
            size = next((_tag_size(t) for t, f in plain.items() if f['digest'] == asked), None)
        # `size` None : la taille de l'étiquette demandée est inconnue — elle seule est offerte.
        same = [tag] if size is None else [t for t in listed if t == tag or _tag_size(t) == size]
        facts.update(read([t for t in same if t not in facts]))
    groups: dict = {}
    for t in same:
        if t in facts:
            groups.setdefault(facts[t]['digest'], []).append(t)
    out = []
    for names in groups.values():
        shown = tag if tag in names else max(names, key=len)
        out.append({**facts[shown], 'aliases': [t for t in names if t != shown]})
    return sorted(out, key=lambda f: f['gb'], reverse=True)


def _library_options(cand) -> list:
    """Les QUANTIFICATIONS qu'Ollama publie d'une proposition de sa bibliothèque (demande de Fabien,
    2026-12-24 : « je n'ai pas le choix de la quantification » — le manque relevé le 2026-12-05).

    Relues à chaque ouverture (une étiquette se republie ; le registre garde sa réponse dix
    minutes) et rangées sur la proposition (`library_tags`) : c'est là que `spec_for_choice` vérifie
    le choix. Bibliothèque muette : le dernier relevé, sinon aucune option — l'installation tire
    alors l'étiquette proposée, comme avant."""
    name, _, tag = (cand.name or '').partition(':')
    if not name or '/' in name:
        return []                           # `hf.co/…`, un espace d'utilisateur : hors bibliothèque
    info = dict(cand.extra_info or {})
    prospect = dict(info.get('prospect') or {})
    tags = _library_tags(name, tag or 'latest')
    if not tags:
        tags = prospect.get('library_tags') or []
    elif tags != prospect.get('library_tags'):
        prospect['library_tags'] = tags
        cand.extra_info = {**info, 'prospect': prospect}
        cand.save(update_fields=['extra_info'])
    options = []
    for f in tags:
        same = f" (= {', '.join(f['aliases'])})" if f.get('aliases') else ''
        options.append({
            'ref': f"{name}:{f['tag']}", 'file': None,
            'label': ' — '.join(x for x in (f"{name}:{f['tag']}{same}", f.get('quantization')) if x),
            'aliases': [f'{name}:{t}' for t in f.get('aliases') or []],
            'disk_gb': f['gb'], 'vram_note': '', 'downloads': None,
            # Une étiquette qui porte un autre mot (`-coding-mtp-`) est un AUTRE modèle : montrée,
            # jamais recommandée au poids — la règle de la famille d'un auteur du Hub.
            'kind': 'family' if _tag_words(f['tag']) else 'library_tag',
            'driver': 'ollama', 'format': f.get('format') or '',
            'quantization': f.get('quantization') or '',
        })
    return options


def _library_spec(cand, variant_ref: str) -> dict | None:
    """Le descripteur de l'étiquette CHOISIE d'une proposition Ollama, None si elle ne lui a pas été
    offerte (`library_tags`, alias compris). La sienne se demande toujours."""
    name = (cand.name or '').partition(':')[0]
    offered = {f"{name}:{t}" for f in ((cand.extra_info or {}).get('prospect') or {}).get('library_tags') or []
               for t in (f['tag'], *(f.get('aliases') or []))}
    if variant_ref != cand.name and variant_ref not in offered:
        return None
    return {'kind': 'ollama', 'ref': variant_ref, 'task': _candidate_task(cand),
            'note': f"étiquette Ollama choisie par l'utilisateur : {variant_ref}"}


def _option_vram_gb(option, cand=None) -> float:
    """VRAM estimée d'une option d'installation, 0.0 si son poids est inconnu.

    Les POIDS PLEINS du candidat (`cand`) se pèsent comme le lancement les pèsera : la cascade
    commune (`memory_manager.model_footprint_gb`) sur leur poids PAR COMPOSANT
    (`extra_info['weights']`, que `install_options` fait relever une fois) — le pic de la stratégie
    que son moteur sait appliquer (`OFFLOADS`, comme la garde du squelette, `task_skeleton._vram_need`),
    la somme quand aucun backend ne le sert encore. ⚠ POURQUOI (2026-11-11, limite connue depuis le
    29/10 : « le poids des poids pleins est celui du DÉPÔT entier ») : un dépôt est un CATALOGUE de
    fichiers. Mesuré sur `flux-3-image-klein-base` : 40,3 Go de dépôt × 1,2 = 51,9 Go « ne tient
    pas », pour 18,9 Go de composants — sa copie monofichier et ses précisions publiées en plus —, et
    la recommandation retombait sur un GGUF de MÊME précision.
    Faute de relevé, et pour une variante (dont on ne connaît que le poids du dépôt ou du fichier),
    l'estimation COMMUNE des modèles installés (`model_registry._estimated_vram` : poids × 1,2) —
    le dernier étage de la même cascade, pas une seconde règle."""
    from .model_registry import _estimated_vram
    if cand is not None and option.get('kind') == 'full' and option.get('ref') == cand.hf_repo:
        from wama.common.backends.manager import backend_for_model
        from .memory_manager import model_footprint_gb
        offload = bool(getattr(backend_for_model(cand), 'OFFLOADS', False))
        footprint, provenance = model_footprint_gb(cand, offload=offload)
        # Les FICHIERS (ou une mesure) seulement : un préréglage de famille (`preset`) ne dit rien
        # d'un candidat qui en porte le nom, et la VRAM déclarée d'une proposition vaut 0.
        if footprint and provenance.split('+')[0] in ('source', 'measured'):
            return round(float(footprint), 1)
    if option.get('vram_gb'):
        return float(option['vram_gb'])      # un membre de la famille, pesé à ses composants
    gb = option.get('disk_gb')
    return _estimated_vram(int(float(gb) * 1024 ** 3), False) if gb else 0.0


def _has_marker(text: str, marker: str) -> bool:
    """`marker` figure-t-il dans `text` comme un MOT (bornes non alphanumériques) — « mlx » dans
    `olmOCR-2-7B-1025-mlx-8bit`, pas dans un nom qui le contiendrait par hasard."""
    import re
    return re.search(rf'(?<![a-z0-9]){re.escape(marker)}(?![a-z0-9])', text) is not None


def _reads_quant_method(repo_id: str, files) -> bool:
    """Vaut-il une requête de lire la quantification déclarée d'un dépôt ? Seulement s'il se DIT
    quantifié (`_QUANT_MARKERS`, la règle même de `quantized_variants`), sans fichier GGUF (Ollama
    ou llama.cpp les lisent, pas transformers) ni poids d'un autre moteur (déjà condamnés)."""
    from .model_installer import _FOREIGN_ENGINE_MARKERS
    low = (repo_id or '').lower()
    if not any(m in low for m in _QUANT_MARKERS) or 'gguf' in low:
        return False
    if any(_has_marker(low, m) for m in _FOREIGN_ENGINE_MARKERS):
        return False
    return not any(_is_model_gguf(f['file']) for f in (files or []))


def hub_raw_file(repo_id: str, filename: str, timeout=(5, 20)):
    """La réponse HTTP d'UN fichier d'un dépôt du Hub, lu par son adresse `raw` (`hf_hub_url`) —
    rien n'entre dans le cache —, ou None quand le Hub ne répond pas. LE lecteur d'un fichier de
    dépôt (2026-10-29) : la licence (`_analyze_license_text`), la configuration (`_quant_method`)
    et la fiche d'un modèle (`model_descriptions.card_text`) refaisaient chacune ce geste."""
    import requests
    try:
        from huggingface_hub import hf_hub_url
        return requests.get(hf_hub_url(repo_id, filename), timeout=timeout)
    except Exception:
        return None


def _quant_method(repo_id: str):
    """`quantization_config.quant_method` du `config.json` d'un dépôt du Hub : '' quand il n'en
    déclare pas (ou n'a pas de `config.json`), None quand le Hub ne répond pas — l'appelant ne fige
    alors rien (`hub_raw_file` : aucun dépôt dans le cache)."""
    response = hub_raw_file(repo_id, 'config.json')
    if response is None:
        return None
    if response.status_code == 404:
        return ''
    if not response.ok:
        return None
    try:
        config = response.json()
    except ValueError:
        return ''
    if not isinstance(config, dict):
        return ''
    quant = (config.get('quantization_config')
             or (config.get('text_config') or {}).get('quantization_config') or {})
    return str(quant.get('quant_method') or '') if isinstance(quant, dict) else ''


def _quant_packages(method: str):
    """Les librairies qu'exige une quantification déclarée par un dépôt — lues dans la table de
    transformers (`AUTO_QUANTIZER_MAPPING[…].required_packages`), aucune seconde table. None quand
    la méthode est inconnue ou que transformers ne se lit pas : rien n'est alors condamné."""
    try:
        from transformers.quantizers.auto import AUTO_QUANTIZER_MAPPING
    except Exception:
        return None
    quantizer = AUTO_QUANTIZER_MAPPING.get(method)
    if quantizer is None:
        return None
    return list(getattr(quantizer, 'required_packages', None) or [])


def _runtime_gap(option, cand) -> str:
    """Pourquoi une option d'installation ne TOURNERAIT PAS sur cette machine, '' sinon.

    Verdict PERMISSIF, comme `backend_missing` : ce qu'on ne sait pas ne condamne pas. Deux faits
    seulement condamnent :
      • des poids pour un AUTRE moteur (`model_installer._FOREIGN_ENGINE_MARKERS` — MLX et Core ML
        d'Apple, OpenVINO…) que le dépôt canonique ne porte pas : une variante MLX d'olmOCR-2 ne
        se charge par rien ici ;
      • une quantification dont la librairie n'est pas installée (FP8 `compressed-tensors`…) :
        elle s'installe d'abord par la route des librairies, puis l'option tourne.
    Un GGUF exécuté par Ollama tourne : Ollama le lit — sauf deux faits (2026-12-24) :
      • un GGUF DÉCOUPÉ du Hub : son registre refuse de le servir à Ollama (400, « Ollama does not
        yet support pulling sharded GGUF via the registry ») ;
      • une étiquette de la bibliothèque publiée en `safetensors` (`-mlx`, `-nvfp4`) : c'est le moteur
        MLX d'Ollama qui la lit, et l'Ollama de l'hôte n'embarque que llama.cpp (GGUF)."""
    if option.get('driver') == 'ollama':
        if option.get('sharded'):
            return ("fichier GGUF découpé en morceaux : Ollama ne sait pas le télécharger depuis le "
                    "Hub — choisir un dépôt qui le publie en un seul fichier")
        if option.get('format') not in (None, '', 'gguf'):
            return (f"poids « {option['format']} » : ils se lisent par le moteur MLX d'Ollama, que "
                    "cette machine n'a pas (GGUF seulement)")
        return ''
    import importlib.util

    from .model_installer import _FOREIGN_ENGINE_MARKERS
    own = (cand.hf_repo or '').lower()
    target = f"{option.get('ref') or ''} {option.get('file') or ''}".lower()
    for marker in _FOREIGN_ENGINE_MARKERS:
        if _has_marker(target, marker) and not _has_marker(own, marker):
            return f"poids pour un autre moteur (« {marker} ») : rien ne les lit sur cette machine"
    method = option.get('quant_method')
    if method:
        missing = []
        for package in _quant_packages(method) or []:
            try:
                found = importlib.util.find_spec(package) is not None
            except (ImportError, ValueError):
                found = False
            if not found:
                missing.append(package)
        if missing:
            return (f"quantification « {method} » : librairie {', '.join(missing)} absente — "
                    "l'installer d'abord par la route des librairies")
    return ''


def recommended_option(options) -> int | None:
    """L'option que WAMA RECOMMANDE, par son indice : parmi celles qui tournent ici et dont le
    poids est connu, la plus PRÉCISE (le plus gros poids) qui tient sur la carte ; à poids égal
    (arrondi au Go entier — 16,4 et 16,6 Go diffèrent, 15,6 et 16,4 Go sont égaux), le dépôt du CANDIDAT lui-même (`own` : ses poids pleins, ou ses fichiers quand il
    est un dépôt GGUF), puis la plus téléchargée. Si aucune ne tient, la plus légère qui tourne —
    la seule chance de tenir —, avec la même préférence à poids égal : le 2026-12-23, le GGUF officiel
    de Gemma 4 31B (16,4 Go, Google) cédait la recommandation à une copie republiée par un tiers
    (16,1 Go), pour 0,3 Go. None si aucune ne tourne.

    Le poids sert de mesure de la précision parce que, pour un même modèle, il n'y en a pas
    d'autre de commune aux formats (BF16, FP8, GGUF Q8…) ; c'est un fait mesuré du dépôt.
    ⚠ Pour un même modèle SEULEMENT : un membre de la famille (`kind == 'family'`) est un autre
    modèle, que le poids ne classe pas (la SFT d'ACE-Step pèse moins que le turbo qu'elle
    surpasse) — jamais recommandé ici."""
    sized = [(i, o) for i, o in enumerate(options)
             if o.get('runnable') and o.get('disk_gb') and o.get('kind') != 'family']
    fitting = [(i, o) for i, o in sized if o.get('fits')]
    if fitting:
        best = max(fitting, key=lambda io: (round(float(io[1]['disk_gb'])), bool(io[1].get('own')),
                                            io[1].get('kind') == 'full',
                                            io[1].get('downloads') or 0))
        return best[0]
    if sized:
        return min(sized, key=lambda io: (round(float(io[1]['disk_gb'])), not io[1].get('own'),
                                          -(io[1].get('downloads') or 0)))[0]
    runnable = [i for i, o in enumerate(options) if o.get('runnable') and o.get('kind') != 'family']
    return runnable[0] if runnable else None


def needs_variant_choice(cand) -> bool:
    """Le candidat n'a-t-il AUCUN choix par défaut ? — vrai quand ses options ne portent pas de
    « poids pleins » (un dépôt GGUF servi par Ollama), ou quand des fichiers exécutés par Ollama
    leur font concurrence : installer sans variante tirerait alors, en silence, ce que rien ne lit
    peut-être. `request_install` refuse ce cas et renvoie aux options."""
    options = install_options(cand, with_family=False).get('options') or []
    own_gguf = ((cand.extra_info or {}).get('prospect') or {}).get('own_gguf')
    # Des fichiers EXÉCUTÉS PAR OLLAMA existent à côté des poids pleins : le défaut n'est plus
    # évident, on choisit (fil n° 42, 2026-10-11 — « installe PaddleOCR-VL-1.6 » sans variante a
    # tiré 1,8 Go de poids pleins, une architecture que notre transformers ne sait pas lire, alors
    # que le GGUF officiel par Ollama était proposé). La page ouvre déjà ce choix (`choice`).
    by_ollama_offered = any(o.get('driver') == 'ollama' for o in options)
    return bool(own_gguf) or by_ollama_offered \
        or (bool(options) and not any(o.get('kind') == 'full' for o in options))


def _needs_projector(cand) -> bool:
    """La tâche du candidat est servie par Ollama ET le modèle lit des images : un GGUF ne
    s'installe que depuis un dépôt qui porte son projecteur de vision.

    La VUE se lit sur le candidat (2026-12-18) : un modèle de conversation qui voit
    (`text-generation` + `vision`, `models.PLATFORM_TAG_FLAGS`) en a besoin comme un OCR, et sa
    tâche n'implique pas d'image — lire les seules entrées implicites de la tâche l'aurait installé
    aveugle. Une ligne sans modalités se lit par celles que sa tâche implique."""
    from ..models import default_inputs_for
    task = _candidate_task(cand)
    if not _ollama_runs_task(task):
        return False
    caps = cand.capabilities or {}
    modalities = caps.get('modalities') or default_inputs_for(task).get('modalities') or []
    return 'image' in modalities or bool(caps.get('vision'))


def _has_projector(names) -> bool:
    """Le dépôt porte-t-il un projecteur de vision (`mmproj`) ?"""
    return any('mmproj' in str(n).lower() and str(n).lower().endswith('.gguf') for n in names)


def _is_model_gguf(name: str) -> bool:
    """Un fichier GGUF de MODÈLE. Le projecteur de vision (`mmproj`) n'est pas une variante :
    le proposer comme fichier à installer seul était faux (relevé le 2026-10-10 sur
    PaddleOCR-VL-1.6 : trois `mmproj` listés comme des niveaux de quantification). Une matrice
    d'importance (`imatrix.gguf`, ce qui a SERVI à quantifier) non plus : 0,5 Go, elle « tenait sur
    la carte » et WAMA la RECOMMANDAIT pour Mistral 5 Nano (2026-12-24)."""
    low = name.lower()
    return low.endswith('.gguf') and 'mmproj' not in low and 'imatrix' not in low


def _gguf_shard(name: str):
    """`(base, total)` d'un MORCEAU de GGUF (`…-00001-of-00002.gguf`), None pour un fichier entier —
    le découpage que lit l'installeur (`model_installer._SHARD_RE`)."""
    from .model_installer import _SHARD_RE
    m = _SHARD_RE.match(re.sub(r'(?i)\.gguf$', '', name or ''))
    return (m.group('base'), m.group('total')) if m else None


def _gguf_choices(files) -> list:
    """`[{file, gb[, parts]}]` — un choix par MODÈLE GGUF d'un dépôt, le plus lourd d'abord. Les
    morceaux d'un même fichier ne font qu'UN choix, au poids de l'ensemble, désigné par son premier
    morceau (2026-12-24 : chacun était une option, et le second morceau d'un BF16 de 56 Go, 14 Go,
    était recommandé)."""
    whole, parts = [], {}
    for f in files or []:
        if not _is_model_gguf(f['file']):
            continue
        shard = _gguf_shard(f['file'])
        if shard is None:
            whole.append({'file': f['file'], 'gb': f['gb']})
        else:
            parts.setdefault(shard, []).append(f)
    for shards in parts.values():
        first = min(shards, key=lambda x: x['file'])
        whole.append({'file': first['file'], 'gb': round(sum(x['gb'] or 0 for x in shards), 1),
                      'parts': len(shards)})
    return sorted(whole, key=lambda x: x['gb'] or 0, reverse=True)


def _gguf_files(repo_files) -> list:
    """`[{file, gb}]` des GGUF de modèle d'un inventaire `_siblings` — dérivation pure."""
    return [{'file': name, 'gb': round(size / 1024 ** 3, 1)}
            for name, size in (repo_files or []) if _is_model_gguf(name)]


def _gguf_option(repo: str, f: dict, by_ollama: bool, downloads) -> dict:
    """UNE option d'installation par fichier GGUF : c'est le fichier qu'on installe, pas le dépôt."""
    return {
        'ref': repo, 'file': f['file'],
        'label': (f"{repo} — {f['file']}" + (f" ({f['parts']} morceaux)" if f.get('parts') else "")
                  + (" (par Ollama)" if by_ollama else "")),
        'sharded': bool(f.get('parts')),
        'disk_gb': f['gb'],
        'vram_note': f"VRAM ≈ {f['gb']:.1f} Go (+ marge de contexte)",
        'downloads': downloads, 'kind': 'variant_file',
        'driver': 'ollama' if by_ollama else 'hf',
    }


def hub_spec(prospect: dict) -> dict:
    """Le descripteur du Hub d'AVANT tout choix de variante. Un choix remplace `spec` (la tâche
    d'installation le relit) : sans l'original, on ne pouvait plus ni refaire la demande, ni changer
    de variante après un échec, ni revenir aux poids pleins (2026-12-04, LightOnOCR-3-4B)."""
    return prospect.get('hub_spec') or prospect.get('spec') or {}


def spec_for_choice(cand, variant_ref: str, variant_file: str | None) -> dict | None:
    """
    Le SPEC d'installation qui respecte le choix validé par l'utilisateur, ou None si le choix
    ne correspond à aucune option connue (on n'installe jamais un dépôt non proposé).

    La famille de dossier reste celle du modèle CANONIQUE (`cand.name`) : les poids d'une
    variante vivent sous `models/<cat>/<famille>/models--org--variante/` — regroupés avec les
    poids pleins qu'ils remplacent, désinstallables l'un comme l'autre.
    """
    prospect = (cand.extra_info or {}).get('prospect') or {}
    if cand.source == 'ollama':
        return _library_spec(cand, variant_ref) if variant_ref and not variant_file else None
    base = hub_spec(prospect)
    if base.get('kind') != 'hf' or not variant_ref:
        return None
    own_gguf = {f['file'] for f in (prospect.get('own_gguf') or [])}
    if variant_ref == cand.hf_repo and not variant_file:
        # Poids pleins : le spec d'origine, inchangé — sauf pour un dépôt GGUF servi par Ollama,
        # qui n'en a pas (`install_options` ne les propose pas).
        return None if own_gguf else dict(base)
    if variant_ref in {m['repo_id'] for m in (prospect.get('family') or [])} and not variant_file:
        # Un membre de la FAMILLE de l'auteur (`family_members`) : un autre modèle, rangé sous SON
        # nom — pas avec les poids du candidat, qu'il ne remplace pas.
        spec = dict(base)
        spec['ref'] = variant_ref
        spec['note'] = f"membre de la famille de {cand.hf_repo}, choisi par l'utilisateur"
        return spec
    if variant_ref == cand.hf_repo:
        files = own_gguf                       # un fichier du dépôt du candidat lui-même
        projector = bool(prospect.get('own_projector'))
    else:
        v = {x['repo_id']: x for x in (prospect.get('quant_variants') or [])}.get(variant_ref)
        if v is None:
            return None
        files = {f['file'] for f in (v.get('files') or [])}
        projector = _has_projector(files)
    if variant_file and variant_file not in files:
        return None
    if variant_file and variant_file.lower().endswith('.gguf') \
            and variant_file not in {f['file'] for f in _gguf_choices({'file': n, 'gb': 0} for n in files)}:
        return None                            # un projecteur, une matrice, un morceau isolé
    if variant_file and variant_file.lower().endswith('.gguf') and not projector \
            and _needs_projector(cand):
        return None                            # un modèle aveugle : jamais installé
    if variant_file and variant_file.lower().endswith('.gguf') \
            and _ollama_runs_task(_candidate_task(cand)):
        # Un GGUF dont la TÂCHE est exécutée par le moteur Ollama (un backend la sert,
        # `backend_for_engine('ollama', task)` — l'OCR par `GlmOcrBackend`) s'installe PAR OLLAMA :
        # `ollama pull hf.co/<dépôt>[:<quantification>]`, la branche Ollama d'`install_candidate`.
        # Ollama tire lui-même le projecteur de vision et l'exécute ; téléchargé seul par le Hub,
        # le fichier n'aurait été lu par rien (2026-10-10, PaddleOCR-VL, Chandra, LightOnOCR-3 —
        # architectures absentes de notre transformers, servies par Ollama comme Qwen 3.5/3.6).
        quant = _gguf_quant(variant_file)
        return {'kind': 'ollama', 'ref': f"hf.co/{variant_ref}" + (f":{quant}" if quant else ''),
                'task': base.get('task') or _candidate_task(cand),
                'base_model': _canonical_repo(cand),
                'note': f"variante GGUF par Ollama, choisie par l'utilisateur : {variant_ref} / "
                        f"{variant_file}"}
    spec = dict(base)
    spec['ref'] = variant_ref
    spec['family'] = cand.name
    if variant_file:
        # Le fichier choisi + les petits fichiers de bord (config/tokenizer) — jamais les
        # autres niveaux de quantisation du dépôt. Un fichier DÉCOUPÉ se tire en entier.
        shard = _gguf_shard(variant_file)
        wanted = f'{shard[0]}-*-of-{shard[1]}.gguf' if shard else variant_file
        spec['allow_patterns'] = [wanted, '*.json', '*.txt', 'tokenizer*']
    spec['note'] = (f"variante quantisée choisie par l'utilisateur : {variant_ref}"
                    + (f" / {variant_file}" if variant_file else ""))
    return spec


def _canonical_repo(cand) -> str:
    """Le modèle CANONIQUE d'un candidat : son propre dépôt, sauf pour un dépôt GGUF (ses fichiers
    sont ses options, `own_gguf`) dont la carte déclare un `base_model` — un seul : une fusion de
    plusieurs bases n'est le canonique d'aucune. Fil n° 41 : PaddleOCR et Chandra installés depuis
    leurs dépôts GGUF portaient le dépôt du publieur, et le banc ne pouvait pas les apparier."""
    prospect = (cand.extra_info or {}).get('prospect') or {}
    base = prospect.get('base_model')
    if isinstance(base, (list, tuple)):
        base = base[0] if len(base) == 1 else None
    if prospect.get('own_gguf') and isinstance(base, str) and '/' in base:
        return base
    return cand.hf_repo


def _candidate_task(cand) -> str:
    """La tâche d'un candidat : celle de son descripteur, sinon celle de sa ligne."""
    spec = ((cand.extra_info or {}).get('prospect') or {}).get('spec') or {}
    return spec.get('task') or (cand.capabilities or {}).get('task') or ''


def _ollama_runs_task(task: str) -> bool:
    """Ollama exécute-t-il cette TÂCHE ? — jamais une liste de tâches tenue ici, deux déclarations :
      • les tâches que le DÉMON sert lui-même, sans classe de backend — celles des rôles que WAMA
        prend dans la bibliothèque Ollama (`prospect_ollama.ROLES` : la conversation, que la couche
        LLM appelle, et les plongements du RAG). Ajouté le 2026-12-18 : le GGUF d'un modèle de
        conversation (Qwen 4) partait au téléchargement du Hub, et ses fichiers n'étaient lus par
        rien — c'est Ollama qui sert un modèle de conversation installé ;
      • les tâches qu'un backend au moteur Ollama sert (la résolution commune `backend_for_engine`,
        l'OCR par `GlmOcrBackend`)."""
    if not task:
        return False
    from ..models import canonical_task
    from .prospect_ollama import ROLES
    if canonical_task(task) in {role['task'] for role in ROLES.values()}:
        return True
    from wama.common.backends.manager import backend_for_engine
    return backend_for_engine('ollama', '', task=task) is not None


#: Étiquette de quantification dans un nom de fichier GGUF (convention llama.cpp) : celle
#: qu'Ollama attend après `hf.co/<dépôt>:` pour choisir le fichier.
_GGUF_QUANT = re.compile(rf'(?i)(?:^|[-_.])((?:UD-)?{PRECISION_LABEL})(?=\.gguf$)')


def _gguf_quant(filename: str) -> str:
    """`PaddleOCR-VL-1.6-q4_k_m.gguf` → `Q4_K_M` ; '' quand le nom n'en porte pas (dépôt à fichier
    unique : Ollama prend alors le fichier par défaut du dépôt).

    Le préfixe `UD-` des quantifications dynamiques d'Unsloth fait PARTIE de l'étiquette (2026-12-21,
    Muse Glimmer 1.5) : `…-UD-Q5_K_M.gguf` → `UD-Q5_K_M`. Le Hub sert sous `:Q5_K_M` le même poids
    mais un manifeste dont la couche de configuration n'existe pas (404) — Ollama échouait sur
    « file does not exist » après 19 Go téléchargés ; sous `:UD-Q5_K_M`, toutes les couches sont servies."""
    m = _GGUF_QUANT.search(filename or '')
    return m.group(1).upper() if m else ''


def _card_dict(card) -> dict:
    """La carte d'un dépôt (`ModelCardData` ou dict) en dict — {} si absente ou illisible."""
    if card is None:
        return {}
    try:
        return card.to_dict() if hasattr(card, 'to_dict') else dict(card)
    except Exception:
        return {}


def catalogue_repos(rows) -> set:
    """Dépôts du Hub que des lignes de catalogue PORTENT, en minuscules : celui d'où viennent
    leurs poids (`AIModel.hf_repo`, dérivé de `platform_ref`) et le modèle canonique d'une
    quantification qui TOURNE ici (`AIModel.quantized_base` : un GGUF tiré par Ollama EST ce
    modèle ; un composant seul, sans route d'exécution, ne l'est pas — cf. plus bas). Ces deux
    faits vivaient dans `hf_id` et `platform_ref` jusqu'au 2026-10-27 ; la règle est ici, une
    fois, pour « déjà chez nous » et « déjà installé »."""
    # ⚠ Une quantification n'est ce modèle que si WAMA la FAIT TOURNER (2026-11-11). Un GGUF tiré
    # par Ollama est le modèle entier ; un GGUF tiré par le Hub peut n'en être qu'UN composant, que
    # rien n'exécute : `unsloth/flux-3-image-klein-GGUF` (le transformeur seul, aucun moteur
    # déclaré) rendait l'officiel `black-forest-labs/flux-3-image-klein` « déjà chez nous », et la
    # recherche nommée ne le proposait jamais. Le verdict est celui de toute la plateforme,
    # `backend_missing` : une ligne POSITIVEMENT sans route d'exécution garde son propre dépôt, pas
    # celui du modèle qu'elle quantifie. L'identité (`AIModel.hub_repos`) ne change pas : le banc et
    # les fiches la lisent telle que la carte la déclare.
    from wama.common.backends.manager import backend_missing
    out = set()
    for m in rows.only('model_key', 'platform_ref', 'extra_info', 'composition', 'capabilities',
                       'source', 'is_proposed', 'execution'):
        repos = m.hub_repos()
        base = m.quantized_base.lower()
        if base and base != m.hf_repo.lower() and backend_missing(m):
            repos.discard(base)
        out |= repos
    return out


def _installed_repos() -> set:
    """Dépôts Hugging Face des lignes INSTALLÉES (non proposées), en minuscules — par
    `catalogue_repos` : un modèle découvert par scan disque porte un `platform_ref` dès que la
    provenance vérifiée l'a posé.

    Une ligne DÉSINSTALLÉE n'en est plus (2026-10-11) : `uninstall_model` la garde pour son
    historique, marquée `uninstalled_at` — comptée ici, elle interdisait de reproposer le dépôt
    (`lightonai/LightOnOCR-3-4B`, `PaddlePaddle/PaddleOCR-VL-1.6` : « already » au lendemain de
    leur retrait).

    Une ligne servie par un FOURNISSEUR (`execution` cloud) n'en est pas une non plus
    (2026-10-22) : `openrouter:qwen/qwen-2.5-7b-instruct` porte
    `platform_ref = huggingface:Qwen/Qwen2.5-7B-Instruct` — le modèle qu'il SERT à distance — et
    rendait le dépôt « already » : impossible de l'installer ici (essai d'AirLLM)."""
    from wama.model_manager.models import EXECUTION_CLOUD, AIModel, uninstalled_q
    return catalogue_repos(AIModel.objects.filter(is_proposed=False).exclude(uninstalled_q())
                           .exclude(execution=EXECUTION_CLOUD))


def _write_hf_candidate(repo_id, *, facts, refs_type, role, reason, description, note,
                        weight_gb=None, license=None, base_model=None, downloads=0, likes=0,
                        metric=None, kind='new', confidence=None, key=None, name=None,
                        extra=None) -> bool:
    """
    Écrit UN candidat Hugging Face — corps commun des balayages par tâche, de la recherche
    nommée, des classements et des successeurs (2026-10-10). Il vivait en deux copies
    (`seed_hf_candidates`, `seed_hf_search`) ; une troisième source l'aurait recopié.

    `facts` : ce que la carte dit (`card_facts`), éventuellement corrigé par l'appelant — un
    classement connaît la TÂCHE mieux que l'étiquette. `refs_type` : mémo du référentiel
    `concurrence`, partagé par un même passage. Rend True si le candidat est créé.
    """
    from wama.model_manager.models import AIModel

    from .prospect_ollama import PROPOSED_PREFIX, write_candidate

    task, model_type = facts['task'], facts['model_type']
    # Référentiel par MÉTIER, pas par catégorie : un texte→vidéo ne concourt pas contre SDXL
    # (2026-09-23). Identité courte : `name` porte parfois « — … ».
    if (model_type, task) not in refs_type:
        refs_type[(model_type, task)] = [
            (m.name or '').split('—')[0].strip()
            for m in AIModel.best_installed(model_type, task=task)]
    prospect = {'kind': kind, 'role': role, 'name': repo_id, 'reason': reason,
                'concurrence': refs_type[(model_type, task)],
                'downloads': downloads, 'likes': likes, 'metrique': metric,
                # Verdict de licence AFFICHÉ, jamais éliminatoire (Fabien 29/08) — None pour un
                # SPDX permissif ; mémoïsé, licences non standard seules. Hérité du
                # `base_model` déclaré quand le dérivé se dit permissif.
                'license_flag': analyze_license(repo_id, str(license or ''), base_model),
                # `task` dans le spec : la ligne INSTALLÉE en hérite (provenance) — la
                # découverte générique d'un snapshot HF ne sait pas la dire.
                'spec': {'kind': 'hf', 'ref': repo_id, 'category': model_type,
                         'task': task, 'note': note},
                # Le modèle CANONIQUE que la carte déclare (2026-10-11) : pour un dépôt de
                # quantification, c'est par lui que le banc apparie la ligne installée
                # (`spec_for_choice` → `base_model`), pas par le dépôt du publieur.
                **({'base_model': base_model} if base_model else {}),
                **(extra or {})}
    return write_candidate(
        key or PROPOSED_PREFIX + f"hf:{repo_id}", nom=name or repo_id.split('/')[-1],
        model_type=model_type, source='huggingface', description=description,
        kind=kind, confidence=confidence, extra=prospect,
        license=str(license or '')[:64], platform_ref=hf_platform_ref(repo_id),
        disk_gb=weight_gb or 0.0,      # 0.0 = inconnu → la garde d'espace refusera (forçable)
        # La TÂCHE écrite sur la ligne : c'est elle qui donne un banc à un candidat
        # (`benchmark_sync._local_categories`) — sans elle, « hors catégorie ». Et les LANGUES
        # de la carte (2026-09-19) : le candidat porte les mêmes faits que la ligne installée.
        capabilities=facts['capabilities'],
    )


def _purge_hf_candidates(roles_ok, seen, kind: str = 'new'):
    """
    Purge CIBLÉE des candidats Hugging Face d'un passage : seuls ceux des RÔLES qui ont abouti
    (une source en échec réseau n'efface rien) et absents de `seen`. Rend (retirés, préservés).
    """
    from wama.model_manager.models import AIModel

    removed = preserved = 0
    if not roles_ok:
        return removed, preserved
    installed = _installed_repos()
    perimeter = AIModel.objects.filter(is_proposed=True, source='huggingface',
                                       proposal_kind=kind).exclude(model_key__in=seen)
    for m in perimeter:
        pr = (m.extra_info or {}).get('prospect', {})
        if (pr.get('role') or '') not in roles_ok:
            continue
        # Candidat dont le dépôt a été INSTALLÉ entre-temps : résolu par l'installation, on
        # purge MÊME évalué — la garde d'évaluation protège un travail encore utile, jamais une
        # proposition devenue sans objet (vécu Qwen3-ASR-1.7B, 2026-08-31 : installé côté
        # transcriber, la card « Nouveau » préservée continuait de proposer l'existant).
        if m.hf_repo.lower() in installed:
            m.delete()
            removed += 1
            continue
        # ⚠ NE JAMAIS PURGER UN CANDIDAT ÉVALUÉ (2026-08-19). Le tri « tendance » de HF bouge
        # en continu : d'un run à l'autre la liste retenue change presque entièrement (mesuré :
        # 32 créés / 32 purgés). Sans cette garde, chaque clic « Prospecter » DÉTRUISAIT les
        # évaluations LLM déjà payées (13 perdues au test). Un candidat évalué reste jusqu'à ce
        # qu'un humain le rejette — même règle que `write_candidate` à l'écriture.
        if pr.get('assess'):
            preserved += 1
            continue
        m.delete()
        removed += 1
    return removed, preserved


def seed_hf_candidates(limit: int = 12, min_downloads: int = 1000, tasks=None) -> dict:
    """
    Candidats `is_proposed` depuis la bibliothèque HuggingFace — pendant HF de la découverte
    par rôles de `prospect_ollama`. Né « génération image/vidéo » (2026-08-18, demande
    Fabien : « que Wan3 sorte ») puis étendu le même jour à TOUTE la table `HF_TASKS`
    (parole, détection, upscaling, musique, OCR).

    Réutilise : `prospect_hf` (découverte + flag « déjà chez nous » + licence),
    `write_candidate` (writer unique, garde de préservation des évaluations comprise),
    `AIModel.best_installed` (référentiel `concurrence` affiché sur la card),
    `_repo_weight_gb` (garde d'espace). Chaque candidat porte son **spec d'installation**
    (`install_from_spec`) — c'était le RESTE (3) du pipeline (« spec attaché »).

    Purge CIBLÉE comme dans prospect_ollama : uniquement le périmètre des tâches dont le
    balayage a ABOUTI (une panne réseau HF ne vide pas la liste).
    """
    from .prospect_ollama import PROPOSED_PREFIX

    crees = maj = 0
    vus: set = set()
    taches_ok: list = []
    refs_type: dict = {}
    table = {t: HF_TASKS[t] for t in (tasks or HF_TASKS) if t in HF_TASKS}

    for tache, regle in table.items():
        # Deux tris complémentaires : `downloads` = l'éprouvé, `trendingScore` = ce qui
        # MONTE (une famille publiée cette semaine — c'est LE tri qui la fait sortir avant
        # qu'elle domine les téléchargements). Dédupliqués via `vus`.
        candidats, ok_tache = [], False
        for tri in ('downloads', 'trendingScore'):
            res = prospect_hf(tache, limit=limit, min_downloads=(min_downloads
                              if tri == 'downloads' else 0), sort=tri)
            if res.get('ok'):
                ok_tache = True
                candidats.extend(res['candidates'])
            else:
                logger.warning("[prospect_hf_seed] %s (%s) indisponible : %s",
                               tache, tri, res.get('error'))
        if not ok_tache:
            continue
        taches_ok.append(tache)
        retenus = 0
        for c in candidats:
            if retenus >= regle['max']:
                break
            repo_id = c['repo_id']
            cand_key = PROPOSED_PREFIX + f"hf:{repo_id}"
            if c['have'] or cand_key in vus:
                continue
            if any(motif in repo_id.lower() for motif in _NOISE_MARKERS):
                continue    # dérivé (LoRA/quantif/repack), pas un modèle canonique
            poids = _repo_weight_gb(repo_id)   # un appel HTTP — candidats retenus seulement
            if poids is not None and poids < regle['poids_min_go']:
                continue    # sous le plancher de la tâche : LoRA/config, pas un modèle
            vus.add(cand_key)
            retenus += 1
            # Tâche et catégorie PAR CANDIDAT (tags de la carte), plus par tâche balayée :
            # un balayage `image-to-image` rend surtout des modèles d'ÉDITION.
            facts = card_facts(c.get('pipeline_tag') or tache, c.get('tags'),
                               {'language': c.get('language')})
            cree = _write_hf_candidate(
                repo_id, facts=facts, refs_type=refs_type, role=f"hf:{tache}",
                reason=f"tâche {tache} — non installé",
                description=(f"[{tache}] {c['downloads']} downloads, "
                             f"{c['likes']} ♥ — proposed from the HuggingFace library."),
                note=f"prospection HF {tache}", weight_gb=poids,
                license=c.get('license'), base_model=c.get('base_model'),
                downloads=c['downloads'], likes=c['likes'], metric=c.get('metrique'))
            crees += int(cree)
            maj += int(not cree)

    # Transition : les candidats du 18/08 portaient `generation:<t>` avant le passage au
    # préfixe générique `hf:<t>` — on purge les deux graphies du même périmètre.
    roles_ok = {f"hf:{t}" for t in taches_ok} | {f"generation:{t}" for t in taches_ok}
    supprimes, preserves = _purge_hf_candidates(roles_ok, vus)

    resume = {'created': crees, 'updated': maj, 'removed': supprimes,
              'preserved': preserves,      # évalués, sortis de la tendance : conservés
              'total': len(vus), 'tasks_ok': taches_ok}
    logger.info("[prospect_hf_seed] %s", resume)
    return resume


#: Candidats retenus par CLASSEMENT : les premiers non installés. Même règle que `HF_TASKS`
#: (`max`) et `MAX_PAR_ROLE` : une liste que personne ne lit ne vaut pas mieux qu'une vide.
BENCH_CANDIDATES_PER_CATEGORY = 3

#: Le rôle des candidats SUCCESSEURS — un seul périmètre de purge, toutes tâches confondues.
SUCCESSOR_ROLE = 'hf:successor'

#: Le rôle des candidats de la FAMILLE de l'auteur (`seed_hf_family_upgrades`, 2026-11-10).
FAMILY_ROLE = 'hf:family'


#: Ratio poids publiés / poids quantifiés 4 bits pour un dépôt en 16 bits — le REPLI de
#: `_q4_size_gb` quand le Hub ne dit pas le nombre de paramètres. Un candidat de classement dont
#: même le Q4 dépasse la VRAM TOTALE n'est pas proposé — mesuré le 2026-10-10 : MDPBench place un
#: modèle de 180 milliards de paramètres et un LLM frontière dans ses trois premiers, qui auraient
#: pris les places de modèles exécutables. Le jury tranche ensuite la faisabilité fine.
Q4_WEIGHT_RATIO = 4.0


def _q4_size_gb(info, weight_gb):
    """Taille du modèle quantifié 4 bits (Go) : nombre de paramètres publié par le Hub ×
    octets d'un paramètre Q4 — `memory_manager.dtype_bytes`, la brique des précisions (pas un
    second barème) ; à défaut, le poids publié ÷ `Q4_WEIGHT_RATIO`. None si rien n'est connu."""
    from .memory_manager import dtype_bytes
    params = getattr(getattr(info, 'safetensors', None), 'total', None)
    if params:
        return params * dtype_bytes('Q4') / 1e9
    return weight_gb / Q4_WEIGHT_RATIO if weight_gb else None


def _gpu_total_gb() -> float:
    """VRAM de la carte : la mesure UNIQUE (`resource_governor.total_vram_gb`, qui n'ouvre pas de
    contexte CUDA dans le processus web), repli 24 Go sans GPU — le même que le jury."""
    from wama.common.services.resource_governor import total_vram_gb
    return total_vram_gb() or 24.0


class HubRateLimited(Exception):
    """Le Hub refuse encore (429) après l'attente qu'il demande : la passe s'arrête, et ce qu'elle
    n'a pas lu ne compte pas comme lu — rien n'est purgé sur une lecture interrompue."""


#: Attente maximale (s) après un 429 du Hub avant l'UNIQUE nouvelle tentative. Mesuré le
#: 2026-10-10 : la prospection complète lancée par l'assistant a reçu 429 sur CHAQUE dépôt des
#: classements, juste après les dizaines d'appels du balayage par tâche — sautés en silence, et le
#: classement passait pour lu (donc sa purge aurait vidé les candidats d'une passe précédente).
HUB_RETRY_MAX_WAIT_S = 30


def _hub_model_info(api, repo: str):
    """`api.model_info(repo)`, avec UNE nouvelle tentative après l'attente qu'un 429 demande
    (`Retry-After`, plafonnée) ; lève `HubRateLimited` si le refus persiste. Toute autre erreur
    (dépôt absent, privé) remonte telle quelle."""
    return _hub_call(lambda: api.model_info(repo), repo)


def _hub_call(call, label: str):
    """Une lecture du Hub (`call()`), avec UNE nouvelle tentative après l'attente qu'un 429
    demande (`Retry-After`, plafonnée) ; lève `HubRateLimited` si le refus persiste. ⚠ `call`
    doit rendre une valeur MATÉRIALISÉE : `list_models` rend un générateur dont la requête part
    à l'itération, donc HORS de cette garde (vécu le 2026-11-05 — le 429 de la recherche des
    variantes quantisées a arrêté une passe d'évaluation entière).

    La reprise est la règle COMMUNE (`network_retry.with_retries`, 2026-11-17) : une panne
    passagère du Hub (connexion, 5xx) se reprend comme un 429 — une fois, la passe garde son
    rythme ; la vérification d'empreinte d'une installation passe par ici (`hub_files`)."""
    from wama.common.utils.network_retry import status_of, with_retries
    try:
        return with_retries(call, label, waits=(10,), max_wait_s=HUB_RETRY_MAX_WAIT_S)
    except Exception as exc:
        if status_of(exc) == 429:
            raise HubRateLimited(label) from exc
        raise


def _board_label(entry: dict) -> str:
    """Nom lisible d'un classement : le jeu pour un classement du Hub, sinon la source."""
    scale = entry.get('scale') or ''
    if scale.startswith('hf_bench:'):
        return scale.split(':')[1].rsplit('/', 1)[-1]
    return entry.get('source_label') or entry.get('source') or ''


def seed_benchmark_candidates(per_category: int = BENCH_CANDIDATES_PER_CATEGORY, tasks=None,
                              cache: str = 'read') -> dict:
    """
    Candidats `is_proposed` tirés des CLASSEMENTS (2026-10-10, demande de Fabien) : pour chaque
    banc rattaché à une tâche du catalogue, les premiers dépôts non installés.

    Ce que le balayage par étiquette ne peut pas faire, mesuré ce jour sur la tâche `ocr` : la
    prospection ne regardait que `image-to-text`, triée par popularité, et ne proposait aucun des
    sept premiers d'olmOCR-Bench — six sont des VLM étiquetés `image-text-to-text`. Ici la TÂCHE
    vient du banc (pas de l'étiquette) et le rang vient de la QUALITÉ mesurée ; la note a priori
    est donc connue dès la proposition (la synchro des bancs l'écrit sur la ligne proposée).

    Lit les classements par `benchmark_sync.leaderboard_repos` — mêmes sources, même cache que la
    synchro. Un dépôt déjà installé, déjà visé par un SUCCESSEUR ou de la même famille datée
    qu'un installé est sauté (`_sans_suffixe_date`, comme le balayage). Purge ciblée : les seuls
    classements LUS ce passage.
    """
    from huggingface_hub import HfApi

    from wama.model_manager.models import AIModel, model_type_for_task

    from .benchmark_sync import leaderboard_repos
    from .prospect_ollama import PROPOSED_PREFIX

    boards, reasons = leaderboard_repos(cache=cache)
    have = _installed_repos() | {
        m.hf_repo.lower() for m in AIModel.objects.filter(
            is_proposed=True, source='huggingface', proposal_kind='update',
            platform_ref__startswith=f'{HUGGINGFACE}:').only('platform_ref')}
    have_family = {_sans_suffixe_date(h) for h in have}
    api = HfApi()
    created = updated = 0
    seen: set = set()
    boards_ok: list = []
    refs_type: dict = {}
    rate_limited = False
    for cat, board in boards.items():
        task = board['task']
        if tasks and task not in tasks:
            continue
        kept = 0
        for e in board['entries']:
            if kept >= per_category:
                break
            repo = e['repo']
            if repo in have or _sans_suffixe_date(repo) in have_family:
                continue
            if any(marker in repo for marker in _NOISE_MARKERS):
                continue    # dérivé (quantif, repack) : on propose le modèle canonique
            try:
                info = _hub_model_info(api, repo)    # casse canonique, carte, étiquettes
            except HubRateLimited:
                rate_limited = True
                logger.warning("[seed_benchmark] Hub en limite de débit (429) : passe arrêtée "
                               "au classement %s, rien n'est purgé au-delà", cat)
                break
            except Exception as exc:
                logger.info("[seed_benchmark] %s injoignable : %s", repo, exc)
                continue
            repo_id = info.id
            key = PROPOSED_PREFIX + f"hf:{repo_id}"
            if key in seen:
                kept += 1
                continue    # déjà proposé par un autre banc de la même tâche ce passage
            weight = _repo_weight_gb(repo_id)
            q4_gb = _q4_size_gb(info, weight)
            if q4_gb and q4_gb > _gpu_total_gb():
                continue    # même quantifié, ne tient pas sur le GPU de l'hôte
            kept += 1
            seen.add(key)
            card = getattr(info, 'card_data', None)
            cd = _card_dict(card)
            facts = card_facts(getattr(info, 'pipeline_tag', None),
                               getattr(info, 'tags', None) or (), card)
            # Le BANC dit le métier : un VLM classé sur olmOCR-Bench est proposé comme OCR, quoi
            # que dise son étiquette.
            facts = dict(facts, task=task,
                         model_type=model_type_for_task(task) or facts['model_type'],
                         capabilities=_task_capabilities(facts['capabilities'], task))
            label = _board_label(e)
            created_now = _write_hf_candidate(
                repo_id, facts=facts, refs_type=refs_type, role=f"bench:{cat}",
                reason=f"{e['rank']}ᵉ sur {e['population']} au classement {label} — non installé",
                description=(f"[{label}] ranked {e['rank']} of {e['population']} "
                             f"({e['value']:g}) — proposed from the leaderboard."),
                note=f"classement {label}", weight_gb=weight,
                license=cd.get('license'), base_model=cd.get('base_model'),
                downloads=getattr(info, 'downloads', 0) or 0,
                likes=getattr(info, 'likes', 0) or 0, metric=_metrique_declaree(card),
                extra={'leaderboard': {k: e.get(k) for k in (
                    'source', 'scale', 'rank', 'population', 'value', 'direction',
                    'provenance')} | {'category': cat, 'label': label}})
            created += int(created_now)
            updated += int(not created_now)
        if rate_limited:
            break           # ce classement n'a pas été lu jusqu'au bout : ni lui ni les suivants
        boards_ok.append(cat)

    removed, preserved = _purge_hf_candidates({f"bench:{c}" for c in boards_ok}, seen)
    summary = {'created': created, 'updated': updated, 'removed': removed,
               'preserved': preserved, 'total': len(seen), 'boards_ok': boards_ok,
               'rate_limited': rate_limited, 'unavailable': reasons}
    logger.info("[seed_benchmark] %s", summary)
    return summary


def hf_successor(repo: str, max_depth: int = 5, api=None):
    """
    `(chaîne, info du dernier)` des NOUVELLES VERSIONS qu'un auteur déclare sur la carte de son
    modèle (`new_version`, champ standard des cartes Hugging Face), ou `([], None)`.

    Exemple mesuré le 2026-10-10 : `allenai/olmOCR-7B-0225-preview` → `allenai/olmOCR-7B-0825`
    → `allenai/olmOCR-2-7B-1025`. C'est l'AUTEUR qui désigne le successeur : rien n'est déduit
    d'un nom. La chaîne s'arrête à une boucle, à `max_depth`, ou à un dépôt injoignable.
    """
    if api is None:
        from huggingface_hub import HfApi
        api = HfApi()
    chain, info, current = [], None, repo
    visited = {repo.lower()}
    for _ in range(max_depth):
        info = _hub_model_info(api, current)
        nxt = _card_dict(getattr(info, 'card_data', None)).get('new_version')
        if isinstance(nxt, (list, tuple)):
            nxt = nxt[0] if nxt else None
        nxt = str(nxt or '').strip()
        if not nxt or nxt.lower() in visited:
            break
        visited.add(nxt.lower())
        chain.append(nxt)
        current = nxt
    if not chain:
        return [], None
    # Sorti par la profondeur, le dernier maillon n'a pas encore été lu.
    if info is None or info.id.lower() != chain[-1].lower():
        info = _hub_model_info(api, chain[-1])
    chain[-1] = info.id          # casse canonique
    return chain, info


def seed_hf_successors(workers: int = 8) -> dict:
    """
    Candidats de MISE À JOUR des modèles Hugging Face installés, désignés par leur auteur
    (`new_version`) — le pendant Hugging Face du « successeur de famille » d'Ollama
    (`prospect_ollama`), sur PREUVE comme lui (confiance 0,9).

    Jusqu'au 2026-10-10 un modèle Hugging Face n'avait AUCUNE mise à jour proposée
    (`install_candidate` : « un candidat HF est toujours `kind='new'` ») ; `update_checker` ne
    compare que des dates, ce qui dit « republié », jamais « remplacé par ». Le candidat porte
    `origin_key` (la ligne installée) et `cible` (le successeur) comme une MAJ Ollama, mais il
    n'entraîne AUCUN retrait : l'ancien reste installé (`replaced_model` ne vaut que pour Ollama).
    """
    from concurrent.futures import ThreadPoolExecutor

    from huggingface_hub import HfApi

    from wama.model_manager.models import AIModel

    from .prospect_ollama import PROPOSED_PREFIX

    rows = []
    for m in AIModel.objects.filter(is_proposed=False, is_downloaded=True).exclude(source='ollama'):
        repo = m.hf_repo
        if repo and '/' in repo:
            rows.append((m, repo))

    api = HfApi()

    def lookup(row):
        try:
            return row, hf_successor(row[1], api=api), None
        except Exception as exc:
            return row, ([], None), exc

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(lookup, rows))
    reached = sum(1 for _, _, exc in results if exc is None)

    installed = _installed_repos()
    created = updated = 0
    seen: set = set()
    refs_type: dict = {}
    for (m, repo), (chain, info), _exc in results:
        if not chain or info is None or chain[-1].lower() in installed:
            continue
        successor = chain[-1]
        key = PROPOSED_PREFIX + m.model_key
        seen.add(key)
        card = getattr(info, 'card_data', None)
        cd = _card_dict(card)
        facts = card_facts(getattr(info, 'pipeline_tag', None),
                           getattr(info, 'tags', None) or (), card)
        # Un successeur exerce le MÊME métier que l'installé qu'il vise (règle d'Ollama).
        task = (m.capabilities or {}).get('task') or facts['task']
        facts = dict(facts, task=task, model_type=m.model_type,
                     capabilities=_task_capabilities(facts['capabilities'], task))
        created_now = _write_hf_candidate(
            successor, facts=facts, refs_type=refs_type, role=SUCCESSOR_ROLE,
            reason=f"la carte de {repo} désigne {chain[0]} comme nouvelle version",
            description=(f"New version named by the author: {successor} "
                         f"(replaces {repo})."),
            note=f"successeur de {repo}", weight_gb=_repo_weight_gb(successor),
            license=cd.get('license'), base_model=cd.get('base_model'),
            downloads=getattr(info, 'downloads', 0) or 0,
            likes=getattr(info, 'likes', 0) or 0, metric=_metrique_declaree(card),
            kind='update', confidence=0.9, key=key,
            extra={'origin_key': m.model_key, 'cible': successor, 'maj': 'successeur',
                   'chain': chain})
        created += int(created_now)
        updated += int(not created_now)

    # Un modèle dont la lecture a ÉCHOUÉ (429, réseau) garde le candidat qu'il avait : ne pas
    # l'avoir relu ne prouve pas que son successeur a disparu (2026-10-10, même leçon que les
    # classements). Aucun dépôt joint : rien n'est purgé du tout.
    seen |= {PROPOSED_PREFIX + m.model_key for (m, _repo), _r, exc in results if exc is not None}
    roles_ok = {SUCCESSOR_ROLE} if (reached or not rows) else set()
    removed, preserved = _purge_hf_candidates(roles_ok, seen, kind='update')
    summary = {'created': created, 'updated': updated, 'removed': removed,
               'preserved': preserved, 'total': created + updated, 'checked': len(rows),
               'reached': reached,
               'rate_limited': any(isinstance(exc, HubRateLimited) for *_x, exc in results)}
    logger.info("[seed_hf_successors] %s", summary)
    return summary


def seed_hf_family_upgrades(workers: int = 4) -> dict:
    """
    Candidats de REMPLACEMENT des modèles Hugging Face installés, pris dans la FAMILLE de leur
    auteur (`family_members`) : les membres non installés qui tiennent sur la carte — le chantier
    ouvert par Fabien le 2026-11-10 (« vérifier, pour chaque modèle installé, si un membre de sa
    famille de meilleure qualité tient sur la carte, et le proposer en remplacement »).

    Sœur de `seed_hf_successors`, avec la même forme de candidat (`kind='update'`, `origin_key`,
    aucun retrait automatique : `succession.supersede` reste un geste humain) — mais une preuve
    plus FAIBLE : l'auteur RELIE ces modèles, il ne dit pas lequel remplace l'autre (confiance
    0,5, contre 0,9 au successeur). Le poids ne les classe pas (cf. `family_members`) : c'est le
    jury de prospection, qui lit la fiche de l'auteur, qui juge le meilleur ; la suite de
    « Prospecter » le lance (`enqueue_after_prospection`).
    """
    from concurrent.futures import ThreadPoolExecutor

    from huggingface_hub import HfApi

    from wama.common.services.resource_governor import fits_alone
    from wama.model_manager.models import AIModel

    from .prospect_ollama import PROPOSED_PREFIX

    rows = [(m, m.hf_repo) for m in
            AIModel.objects.filter(is_proposed=False, is_downloaded=True).exclude(source='ollama')
            if m.hf_repo and '/' in m.hf_repo]
    api, memo = HfApi(), {}

    def lookup(row):
        try:
            return row, family_members(row[1], api=api, memo=memo), None
        except Exception as exc:
            return row, None, exc

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(lookup, rows))
    reached = sum(1 for _r, members, _e in results if members is not None)

    installed = _installed_repos()
    # UNE proposition par membre, quel que soit le nombre de modèles installés qui le relient
    # (la base d'ACE-Step est reliée par la ligne principale ET par la SFT) — toutes ses ORIGINES
    # gardées : c'est par elles qu'une lecture échouée la préserve.
    linked: dict = {}
    for (m, repo), members, _exc in sorted(results, key=lambda r: r[0][0].model_key):
        for member in members or []:
            if member['repo_id'].lower() not in installed:
                linked.setdefault(member['repo_id'], []).append((m, repo, member))
    created = updated = 0
    seen: set = set()
    refs_type: dict = {}
    for target, origins in linked.items():
        files = _siblings(target)               # un appel : le poids ET la VRAM en dérivent
        weight = _poids_total_gb(files)
        if not weight or fits_alone(_repo_vram_gb(files)) is False:
            continue                           # poids inconnu ou ne tient pas : rien à proposer
        m, repo, member = origins[0]
        key = PROPOSED_PREFIX + f"hf-family:{target}"
        seen.add(key)
        # Un membre de la famille exerce le MÊME métier (même `pipeline_tag` de l'auteur) : la
        # tâche et la catégorie de la ligne installée, comme pour un successeur.
        task = (m.capabilities or {}).get('task') or ''
        facts = {'task': task, 'model_type': m.model_type,
                 'capabilities': _task_capabilities({}, task), 'engine': None}
        created_now = _write_hf_candidate(
            target, facts=facts, refs_type=refs_type, role=FAMILY_ROLE,
            reason=f"l'auteur de {repo} relie {target} à ce modèle (même famille)",
            description=f"Same author family as {repo}: {target} — judged on the author's card.",
            note=f"famille de {repo}", weight_gb=weight,
            downloads=member.get('downloads') or 0, likes=member.get('likes') or 0,
            kind='update', confidence=0.5, key=key,
            extra={'origin_key': m.model_key, 'cible': target, 'maj': 'famille',
                   'origins': [o[0].model_key for o in origins]})
        created += int(created_now)
        updated += int(not created_now)

    # Une lecture ÉCHOUÉE n'efface rien (règle des successeurs) : une proposition dont une ORIGINE
    # n'a pas été relue est gardée ; aucun dépôt joint, aucune purge du tout.
    unread = {m.model_key for (m, _repo), members, _e in results if members is None}
    if unread:
        seen |= {c.model_key for c in AIModel.objects.filter(
            is_proposed=True, model_key__startswith=PROPOSED_PREFIX + 'hf-family:')
            if set(((c.extra_info or {}).get('prospect') or {}).get('origins') or ()) & unread}
    roles_ok = {FAMILY_ROLE} if (reached or not rows) else set()
    removed, preserved = _purge_hf_candidates(roles_ok, seen, kind='update')
    summary = {'created': created, 'updated': updated, 'removed': removed,
               'preserved': preserved, 'total': created + updated, 'checked': len(rows),
               'reached': reached, 'unread': len(unread)}
    logger.info("[seed_hf_family_upgrades] %s", summary)
    return summary


def enqueue_after_prospection() -> dict:
    """La suite de « Prospecter » : bancs tiers PUIS jury LLM, dans cet ordre (ex-
    `views._enqueue_after_prospect`, déplacée le 2026-10-10 pour être partagée avec l'assistant).

    • Les bancs s'enchaînent depuis le 2026-09-01 (décision Fabien) : purement réseau, et c'est
      le moment UTILE — les lignes `proposed:` qui viennent de naître n'ont pas encore de banc.
    • Le jury avait été DÉTACHÉ le 2026-08-19 : enchaîné sur l'Ollama hôte, il faisait tomber
      Windows à chaque prospection. Cause retenue : l'alimentation, remplacée le 21/09
      (`PROJECT_STATUS §NOTE 2026-09-21`) ; rebranché le 2026-09-23 à la demande de Fabien,
      derrière `PROSPECT_ASSESS_AUTO` et jamais sous `WAMA_GPU_SAFE_MODE`.
    • CHAÎNE et non deux `.delay()` : le jury LIT le banc dans son contexte
      (`prospect_agents._benchmark_line`). Lancés côte à côte, il jugeait des candidats encore
      sans banc. Chaque maillon garde sa route (bancs : `default` ; jury : `gpu`, palier basse).
    • Une passe de jury déjà vivante n'est pas doublée (même garde que le bouton).
    """
    from django.conf import settings as _settings

    from wama.common.services.resource_governor import gpu_safe_mode
    from wama.common.utils.task_progress import progression_en_cours

    from ..tasks import ASSESS_CACHE_KEY, assess_proposed_task, sync_benchmarks_task
    assess = (getattr(_settings, 'PROSPECT_ASSESS_AUTO', False) and not gpu_safe_mode()
              and not progression_en_cours(ASSESS_CACHE_KEY))
    # `cache='read'` (2026-10-10) : la prospection vient de lire les classements (même cache) ; tout
    # RELIRE ici réinterrogeait chaque source juste après les centaines d'appels de la prospection
    # — mesuré : le Hub (500 requêtes / 5 min) et Artificial Analysis (100 / jour) répondaient 429,
    # et les candidats OCR restaient sans note. La relecture complète reste celle de la nuit.
    try:
        if assess:
            # L'état TERMINÉ d'une passe précédente survit dans le cache (TTL) : le suivi
            # d'écran le lirait comme la fin de CELLE-CI avant même que le jury démarre.
            from django.core.cache import cache
            cache.delete(ASSESS_CACHE_KEY)
            (sync_benchmarks_task.si(cache='read') | assess_proposed_task.si()).apply_async()
        else:
            sync_benchmarks_task.delay(cache='read')
        return {'benchmarks_enqueued': True, 'assess_enqueued': bool(assess)}
    except Exception:
        # Broker indisponible : la prospection reste valable, les deux signaux attendront.
        logger.warning("suite de la prospection non enfilée", exc_info=True)
        return {'benchmarks_enqueued': False, 'assess_enqueued': False}


def run_prospection() -> dict:
    """
    Le verbe « Prospecter » — corps UNIQUE du bouton du model manager et de l'outil
    `prospect_models` de l'assistant (2026-10-10). Rend le résumé, ne lève pas pour une source.

    Une source par périmètre : une panne de l'une ne fait échouer ni Ollama ni les autres. Dans
    CET ordre : Ollama, puis les successeurs (un dépôt visé par une MAJ n'est pas reproposé en
    « nouveau »), les CLASSEMENTS, puis le balayage par tâche (`HF_TASKS`). Les classements
    passent AVANT le balayage depuis le 2026-10-10 : c'est la source la plus utile, et les
    dizaines d'appels du balayage épuisaient le quota du Hub juste avant eux (429 sur chaque
    dépôt, mesuré). Le balayage saute un dépôt déjà au catalogue, propositions comprises
    (`prospect_hf`, « déjà chez nous ») : il ne réécrit pas un candidat de classement. Puis la
    suite en file (bancs tiers → jury).
    """
    from .prospect_ollama import prospect_ollama

    summary = prospect_ollama()
    for label, seed in (('hf_successors', seed_hf_successors),
                        ('hf_family', seed_hf_family_upgrades),
                        ('benchmarks', seed_benchmark_candidates),
                        ('hf', seed_hf_candidates)):
        try:
            summary[label] = seed()
            summary['total'] = (summary.get('total') or 0) + summary[label]['total']
        except Exception:
            logger.warning("prospection %s en échec", label, exc_info=True)
            summary[label] = {'error': 'indisponible'}
    summary.update(enqueue_after_prospection())
    return summary


def seed_candidate_from_manifest(manifest: dict) -> dict:
    """
    Écrit/rafraîchit un CANDIDAT de prospection depuis un manifeste `model` — le chemin du
    rôle `scout` (wama-dev-ai) vers la route commune.

    Pourquoi ici et pas dans le script (2026-09-19, alignement des routes) : le scout
    déposait son manifeste dans `wama-dev-ai/outputs/`, d'où RIEN ne repartait — ses capacités
    jugées (model_type, task, composition) mouraient dans un fichier, et l'installation les
    redécouvrait depuis la carte. L'enrichissement doit se faire AVANT l'installation, sur le
    CANDIDAT, exactement comme le jugement de confiance : la ligne candidate est déjà un
    manifeste `model` (`extract_model` l'extrait), c'est donc le même objet des deux côtés.

    Ne décide rien : un candidat est une PROPOSITION, visible sur la page et rejetable d'un
    clic. La garde de `write_candidate` protège une évaluation LLM déjà payée.

    Retourne {'ok': True, 'model_key', 'created', 'task'} ou {'ok': False, 'error': …}.
    """
    from wama.model_manager.models import default_inputs_for

    from .prospect_ollama import PROPOSED_PREFIX, write_candidate

    manifest = manifest or {}
    if manifest.get('manifest_kind') != 'model':
        return {'ok': False, 'error': f"kind {manifest.get('manifest_kind')!r}, attendu 'model'"}
    body = manifest.get('body') or {}
    identity = body.get('identity') or {}
    repo_id = hf_repo(identity.get('platform_ref'))
    source = identity.get('source')
    # Deux sources savent se proposer ainsi : un dépôt HuggingFace (`platform_ref`
    # huggingface:…) et une VERSION GitHub (github:…/releases/tag/…, 2026-10-07 — pilote `github`).
    if not ((source == 'huggingface' and repo_id) or source == 'github'):
        return {'ok': False,
                'error': "seul un manifeste de modèle HuggingFace (identity.platform_ref + "
                         "source='huggingface') ou d'une version GitHub (source='github') "
                         "se propose ainsi"}
    model_type = (identity.get('model_type') or '').strip()
    if not model_type:
        return {'ok': False, 'error': "identity.model_type manquant : le candidat n'aurait ni "
                                      "catégorie d'installation ni référentiel de concurrence"}

    caps = dict(body.get('capabilities') or {})
    task = (caps.get('task') or '').strip()
    if task:
        # Ce que la tâche IMPLIQUE, posé sans écraser ce que le manifeste déclare déjà.
        caps = {**default_inputs_for(task), **caps}
    disk_gb = float((body.get('resources') or {}).get('disk_gb') or 0.0)
    if source == 'github':
        # La version se lit dans `platform_ref`, le fichier dans le composant ; l'empreinte est
        # lue sur l'API ou MESURÉE (`pinned_github_asset`) — jamais prise du manifeste.
        driver = github_spec_from_manifest(manifest)
        if driver.get('error'):
            return {'ok': False, 'error': driver['error']}
        ref = driver['ref']
        cand_key = PROPOSED_PREFIX + f"github:{ref}"
        spec_head = (('kind', 'github'), ('ref', ref), ('asset', driver['asset']),
                     ('sha256', driver['sha256']))
        platform_ref = identity.get('platform_ref')
        disk_gb = disk_gb or round(driver['size'] / 1024 ** 3, 4)
        name = ref.partition(':')[2]
    else:
        ref = repo_id
        cand_key = PROPOSED_PREFIX + f"hf:{repo_id}"
        spec_head = (('kind', 'hf'), ('ref', repo_id))
        platform_ref = identity.get('platform_ref')
        name = repo_id.split('/')[-1]
    license_ = str(identity.get('license') or '')[:64]
    created = write_candidate(
        cand_key, nom=manifest.get('name') or name, model_type=model_type,
        source=source,
        description=(identity.get('description_short') or manifest.get('description')
                     or f"[{task or model_type}] Proposed by the scout role.")[:500],
        kind='new', confidence=None,
        extra={'kind': 'new', 'role': f"scout:{task or model_type}", 'name': ref,
               'reason': "manifeste produit par le rôle scout (wama-dev-ai)",
               # Le spec porte la COMPOSITION quand le manifeste en déclare une : c'est elle
               # qui fait tirer le jeu de poids COHÉRENT au lieu du dépôt entier.
               # Et les CAPACITÉS jugées (2026-10-06, Swin2SR) : le candidat est supprimé à
               # l'installation, la ligne installée ne recevait que la tâche — son facteur
               # `scale: 4` se perdait, et le tirage « auto » de l'enhancer filtre dessus.
               # La LICENCE voyage aussi pour une version GitHub : sa provenance n'a pas de
               # carte à relire à l'installation (`identity_for_spec`).
               'spec': {k: v for k, v in (
                   *spec_head, ('category', model_type),
                   ('task', task), ('composition', body.get('composition')),
                   ('capabilities', caps),
                   ('license', license_ if source == 'github' else ''),
                   ('note', 'manifeste scout')) if v}},
        capabilities=caps,
        license=license_,
        platform_ref=platform_ref,
        disk_gb=disk_gb,
    )
    return {'ok': True, 'model_key': cand_key, 'created': created, 'task': task}


def seed_yolo_candidate(name: str) -> dict:
    """
    Candidat de prospection pour des poids YOLO OFFICIELS demandés PAR LEUR NOM.

    L'installation VISION directe (`{'source': 'yolo', 'name': …}` → `install_from_spec`) était
    la seconde entrée NUE de l'endpoint : elle sautait la garde d'espace ET la tâche de fond,
    parce qu'elle n'avait pas de candidat où s'accrocher. Alignée sur la route commune
    (2026-09-19) : un nom demandé devient un CANDIDAT porteur de son spec, de sa tâche et de
    son poids, que `request_install` installe comme n'importe quel autre.

    Rien n'est réinventé ici : la validation du nom et la cible viennent du driver lui-même
    (`pull_yolo_weights(dry_run=True)` — un nom arbitraire, une URL ou un chemin sont refusés
    là-bas), la tâche de `yolo_task_of`, et le poids de `weight_for_spec` — le dispatch COMMUN
    par `kind`, jumeau de `identity_for_spec`, et non une fonction de poids par source.

    Retourne {'ok': True, 'model_key', 'created', 'task'} ou {'ok': False, 'error': …}.
    """
    from wama.model_manager.models import default_inputs_for

    from .model_installer import pull_yolo_weights, weight_for_spec, yolo_task_of
    from .prospect_ollama import PROPOSED_PREFIX, write_candidate
    from .provenance import identity_for_spec

    ref = (name or '').strip()
    verdict = pull_yolo_weights(ref, dry_run=True)
    if not verdict.get('ok'):
        return {'ok': False, 'error': verdict.get('error', 'nom de poids YOLO invalide')}

    base = ref[:-3] if ref.endswith('.pt') else ref
    task = yolo_task_of(base)
    cand_key = PROPOSED_PREFIX + f"yolo:{base}"
    # Le SPEC est écrit UNE fois et sert aux deux : il part sur le candidat, et c'est lui qu'on
    # pèse. Peser autre chose que ce qu'on va tirer est le défaut que le descripteur évite.
    spec = {'kind': 'yolo', 'ref': base, 'task': task, 'note': 'installation VISION par nom'}
    # L'identité que l'INSTALLATION posera (`provenance.identity_for_spec`), dérivée du même spec :
    # la ligne écrivait sa propre forme (`github:ultralytics/assets:<nom>`), dont la page rendait
    # `github.com/ultralytics/assets:<nom>` — une adresse qui n'existe pas.
    platform_ref = (identity_for_spec(spec) or {}).get('platform_ref', '')
    created = write_candidate(
        # La SOURCE d'un candidat est la plateforme d'où viennent ses poids — `huggingface`,
        # `ollama` pour les autres candidats —, ici celle de son identité (`github`). Il portait
        # `yolo`, une clé hors du vocabulaire `ModelSource`, que le filtre « Source » montrait brute.
        cand_key, nom=base, model_type='vision', source=platform_ref.partition(':')[0],
        description=f"[{task}] Official Ultralytics weights, requested by name.",
        kind='new', confidence=None,
        extra={'kind': 'new', 'role': f"yolo:{task}", 'name': base,
               'reason': "poids YOLO officiels — demande explicite", 'spec': spec},
        # La tâche se DÉDUIT du suffixe du nom (mécanique, jamais un jugement) et entraîne ses
        # modalités et entrées par défaut — le candidat porte donc les mêmes faits que la
        # ligne installée les portera.
        capabilities={'task': task, **default_inputs_for(task)},
        platform_ref=platform_ref,
        disk_gb=weight_for_spec(spec) or 0.0,
    )
    return {'ok': True, 'model_key': cand_key, 'created': created, 'task': task}


#: Rôle d'un candidat Ollama écrit sur DEMANDE NOMMÉE (`seed_ollama_candidate`) : la purge de
#: `prospect_ollama` ne le retire pas — il n'appartient au périmètre d'aucun balayage.
NAMED_OLLAMA_ROLE = 'named'


def asked_by_name(prospect: dict) -> bool:
    """Ce candidat Ollama a-t-il été DEMANDÉ par son nom (né de la demande, ou proposé par un rôle puis
    demandé) ? Aucun balayage ne le retire."""
    return prospect.get('role') == NAMED_OLLAMA_ROLE or bool(prospect.get('named'))


def seed_ollama_candidate(name: str, asked: bool = True) -> dict:
    """
    Candidat de prospection pour un modèle Ollama demandé PAR SON NOM — le pendant de
    `seed_yolo_candidate` (décision de Fabien, 2026-10-11). `pull_model <nom>` tirait le modèle
    en direct (`pull_ollama_model`) : sans garde d'espace disque, sans tâche suivie, sans journal
    — le dernier écart nommé par `TheDriversStayInsideTheRouteTest`. Un nom demandé devient un
    CANDIDAT, que `request_install` installe comme ceux de la prospection par rôle.

    Rien n'est réinventé : l'existence vient du manifeste du registre (`ollama_registry.existe`,
    la vérification qui fait qu'on ne propose jamais un tag non tirable), le poids de
    `weight_for_spec` (kind `ollama`), la catégorie de `_type_ollama` (tâche inconnue → LLM, la
    règle de la découverte). La TÂCHE n'est pas supposée : elle se LIT (2026-12-04) sur les capacités
    que la bibliothèque affiche (`ollama_registry.capabilities`), par la règle même de la découverte
    (`_capacites_canoniques`) — le candidat porte donc la tâche que portera sa ligne installée, et
    un plongement cherché par son nom n'est plus proposé comme un LLM. Bibliothèque muette : aucune.

    `asked` : ce nom-là est DEMANDÉ (pas un voisin d'une recherche par mot) — le balayage ne retirera
    plus la proposition d'un rôle.

    Retourne {'ok': True, 'model_key', 'created'} — la clé de la LIGNE installée quand le modèle
    l'est déjà (`request_install` dit alors « déjà téléchargé ») —, ou {'ok': False, 'error'}.
    """
    from . import ollama_registry as reg
    from .model_installer import weight_for_spec
    from .model_registry import ModelRegistry, _type_ollama
    from .prospect_ollama import PROPOSED_PREFIX, _installes, write_candidate

    base, _, tag = (name or '').strip().partition(':')
    ref = f"{base}:{tag or 'latest'}"
    if not base:
        return {'ok': False, 'error': 'nom Ollama vide'}
    if ref in _installes():
        return {'ok': True, 'model_key': f"ollama:{ref}", 'created': False}
    cand_key = PROPOSED_PREFIX + f"ollama:{ref}"
    from wama.model_manager.models import AIModel
    # Par la CLÉ, jamais par le nom : la proposition « successeur » de ce même modèle porte la clé de
    # l'installé qu'elle REMPLACE, et l'installer désinstalle celui-là. Demander un modèle par son nom
    # l'ajoute à côté ; le remplacement reste un choix fait sur sa proposition.
    proposed = AIModel.objects.filter(model_key=cand_key, is_proposed=True).first()
    if proposed is not None:
        # Déjà proposé (par un rôle, ou une demande précédente) : on le demande tel quel — le réécrire
        # effacerait son rôle et sa tâche.
        info = proposed.extra_info or {}
        prospect = info.get('prospect') or {}
        if asked and not asked_by_name(prospect):
            proposed.extra_info = {**info, 'prospect': {**prospect, 'named': True}}
            proposed.save(update_fields=['extra_info'])
        return {'ok': True, 'model_key': proposed.model_key, 'created': False}
    if not reg.existe(base, tag or 'latest'):
        return {'ok': False,
                'error': f"« {ref} » n'est pas tirable du registre Ollama (manifeste absent, ou "
                         "registre injoignable)"
                         + (" — un GGUF du Hub se choisit par sa proposition Hugging Face, au "
                            "model manager" if base.startswith('hf.co/') else '')}
    spec = {'kind': 'ollama', 'ref': ref}
    listed = reg.capabilities(base)
    caps = {}
    if listed is not None:
        raw = listed if 'embedding' in listed else listed | {'completion'}
        # Les capacités VRAIES seulement : la bibliothèque n'affiche pas toutes celles du modèle
        # (l'écoute, par exemple), son silence n'est pas un « non ».
        caps = {k: v for k, v in ModelRegistry._capacites_canoniques(raw, ref).items()
                if v is not False}
    created = write_candidate(
        cand_key, nom=ref, model_type=_type_ollama(caps.get('task')).value,
        description="Ollama model requested by name.",
        kind='new', confidence=None,
        extra={'kind': 'new', 'role': NAMED_OLLAMA_ROLE, 'name': ref,
               'reason': "modèle Ollama — demande explicite"},
        capabilities=caps,
        disk_gb=weight_for_spec(spec) or 0.0,
    )
    return {'ok': True, 'model_key': cand_key, 'created': created}


# ── Versions GitHub (pilote `github`, 2026-10-07) ─────────────────────────────────────────────
# Le pendant de ce que `HfApi().model_info` donne au scout pour un dépôt HF : la version lue sur
# l'API GitHub — c'est l'usage DÉCLARÉ de la source `github_api` (« Liste des releases —
# résolution de la version d'un poids »), qui n'avait jusqu'ici aucun lecteur pour cela.
# Même client que `benchmark_sync._mteb_index` (en-tête, jeton facultatif de la source
# `github_api` : le quota anonyme est de 60 appels/h).

def github_release(ref: str):
    """La version `owner/repo:tag` telle que l'API GitHub la publie (dict), `{}` si elle
    n'existe pas (404), None si l'API n'a pas répondu — « l'un est une panne, l'autre un fait »
    (la distinction de `_siblings`). Le tag `latest` désigne la version COURANTE du dépôt (le
    pilote `yolo`, 2026-11-05) : sa réponse porte le tag réel (`tag_name`), qui fige la suite."""
    import requests

    from wama.common.external_sources import api_key, base_url, proxies_for

    from wama.common.external_sources import github_release_of
    repo, tag = github_release_of(ref)
    if not (repo and tag):
        return {}
    headers = {'Accept': 'application/vnd.github+json'}
    token = api_key('github_api').strip()
    if token:
        headers['Authorization'] = f'Bearer {token}'
    from wama.common.utils.network_retry import with_retries
    path = 'releases/latest' if tag == 'latest' else f'releases/tags/{tag}'

    def read():
        r = requests.get(f"{base_url('github_api')}/repos/{repo}/{path}",
                         headers=headers, proxies=proxies_for('github_api'), timeout=30)
        if r.status_code == 404:
            return {}
        r.raise_for_status()
        return r.json()
    try:
        # Une panne passagère de l'API (`network_retry`) se reprend, une fois, avant de dire « illisible ».
        return with_retries(read, f'version {ref}', waits=(10,))
    except Exception as e:
        logger.warning("[github] version %s illisible : %s", ref, e)
        return None


#: Ligne « License: … » du texte d'une version — la seule licence qu'une version GitHub porte
#: (le dépôt peut en publier des centaines sous des licences différentes : `Phhofm/models`).
_RELEASE_LICENSE_RE = re.compile(r'^\s*\**\s*licen[sc]e\s*\**\s*:\s*\**\s*(.+?)\s*$',
                                 re.IGNORECASE | re.MULTILINE)


def github_release_license(release: dict) -> str:
    """Licence DITE par le texte de la version (« License: CC BY 4.0 »), sinon '' — jamais
    supposée depuis la licence du dépôt, qui n'est pas celle du modèle."""
    m = _RELEASE_LICENSE_RE.search((release or {}).get('body') or '')
    return re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', m.group(1)).strip()[:64] if m else ''


#: Ligne « Scale: 4 » du texte d'une version — le facteur DÉCLARÉ d'un agrandisseur. Le pendant,
#: pour une version, des `SCALE_KEYS` qu'un `config.json` HF porte (`role_utils.enforce_task_facts`).
_RELEASE_SCALE_RE = re.compile(r'^\s*\**\s*scale\s*\**\s*:\s*\**\s*(\d+)\s*[x×]?\s*$',
                               re.IGNORECASE | re.MULTILINE)


def github_release_scale(release: dict):
    """Facteur que le texte de la version DÉCLARE (« Scale: 4 »), sinon None — jamais déduit du
    nom (« 4x… ») : le silence vaut mieux qu'une convention supposée."""
    m = _RELEASE_SCALE_RE.search((release or {}).get('body') or '')
    return int(m.group(1)) if m and int(m.group(1)) > 0 else None


def published_asset(release: dict, asset: str):
    """`{'asset', 'size', 'sha256'}` d'un asset TEL QUE la version le publie (`sha256` vide quand
    l'API ne donne pas de `digest`), ou None s'il n'y est pas. Lecture pure, aucune requête :
    l'épinglage de la prospection (`pinned_github_asset`) et la vérification du pilote `yolo`
    (2026-11-05) lisent la même réponse de la même façon."""
    found = next((a for a in ((release or {}).get('assets') or []) if a.get('name') == asset), None)
    if found is None:
        return None
    digest = str(found.get('digest') or '')
    return {'asset': asset, 'size': int(found.get('size') or 0),
            'sha256': digest[len('sha256:'):].lower() if digest.startswith('sha256:') else ''}


def pinned_github_asset(ref: str, asset: str, release: dict = None) -> dict:
    """{'asset', 'size', 'sha256', 'measured'} de l'asset d'une version, ou {'error'}.

    L'empreinte vient de l'API (`digest`) quand elle la publie. Mesuré le 2026-10-07 : 7 versions
    sur 100 de `Phhofm/models` seulement la portent (SPAN, avril 2024, non). Sinon elle se MESURE
    — le fichier est téléchargé dans un dossier jetable par la primitive commune, puis haché
    (`measured=True`). Une empreinte qu'on n'a ni lue ni mesurée n'est jamais écrite : c'est
    elle que l'installation exigera.
    """
    import tempfile

    from .model_installer import download_asset, github_asset_url
    release = github_release(ref) if release is None else release
    if release is None:
        return {'error': f"API GitHub injoignable pour {ref}"}
    found = published_asset(release, asset)
    if found is None:
        names = sorted(a.get('name', '') for a in (release.get('assets') or []))
        return {'error': f"asset {asset!r} absent de la version {ref} (fichiers : {names})"}
    if found['sha256']:
        return {**found, 'measured': False}
    from wama.common.external_sources import proxies_for
    with tempfile.TemporaryDirectory() as tmp:
        target = os.path.join(tmp, asset)
        res = download_asset(github_asset_url({'ref': ref, 'asset': asset}), target,
                             proxies=proxies_for('github'))
        if not res.get('ok'):
            return {'error': f"empreinte non mesurable : {res.get('error')}"}
        return {'asset': asset, 'size': os.path.getsize(target),
                'sha256': res['sha256'], 'measured': True}


def github_spec_from_manifest(manifest: dict) -> dict:
    """Descripteur `github` d'un manifeste `model` de source `github`, empreinte ÉPINGLÉE —
    ou {'error'}. La version se lit dans `identity.platform_ref`, le fichier dans le composant
    `model` (un NOM, pas un motif : une version publie des variantes fp32/fp16, on en tire une)."""
    from wama.common.external_sources import github_ref_of_platform

    from .model_installer import github_spec_error
    body = (manifest or {}).get('body') or {}
    identity = body.get('identity') or {}
    ref = github_ref_of_platform(identity.get('platform_ref'))
    if not ref:
        return {'error': "identity.platform_ref n'est pas une version GitHub "
                         "(github:owner/repo/releases/tag/<tag>)"}
    comps = [c for c in ((body.get('composition') or {}).get('components') or [])
             if isinstance(c, dict) and c.get('pattern')]
    if len(comps) != 1 or any(ch in comps[0]['pattern'] for ch in '*?[/'):
        return {'error': "composition.components doit nommer UN fichier de la version "
                         "(le composant `model`)"}
    pinned = pinned_github_asset(ref, comps[0]['pattern'])
    if pinned.get('error'):
        return pinned
    spec = {'kind': 'github', 'ref': ref, 'asset': pinned['asset'], 'sha256': pinned['sha256'],
            'category': identity.get('model_type') or '', 'size': pinned['size']}
    error = github_spec_error(spec)
    return {'error': error} if error else {**spec, 'sha256_measured': pinned['measured']}


def _rule_for_task(task):
    """La règle du balayage (`HF_TASKS`) dont la catégorie d'installation est celle de `task`, ou
    None — une tâche qu'aucune entrée ne couvre n'invente pas de catégorie. (La parenthèse « le
    captioning d'un VLM reste chez le describer » est retirée le 2026-12-18 : un VLM sans tag plus fin
    est désormais un modèle de conversation, que la règle `text-generation` couvre.)"""
    from wama.model_manager.models import model_type_for_task

    category = model_type_for_task(task) if task else None
    return next((r for r in HF_TASKS.values() if r['category'] == category), None) \
        if category else None


def named_repo(query: str):
    """Le dépôt HF qu'une requête DÉSIGNE — URL de page (`https://huggingface.co/org/nom`, avec ou
    sans schéma, sous-chemins `/tree/main`… tolérés) ou identifiant `org/nom` —, sinon None.

    ⚠ POURQUOI (2026-09-29) : trois recherches collées depuis la barre d'adresse
    (`https://huggingface.co/SupraLabs/Supra2-IMG`) rendaient 0 résultat — HF cherchait la chaîne
    ENTIÈRE dans les noms de dépôts. Un utilisateur qui colle l'adresse du modèle désigne un dépôt,
    il ne fait pas une recherche plein texte.
    """
    import re
    q = (query or '').strip()
    m = re.match(r'^(?:https?://)?(?:www\.)?huggingface\.co/([\w.-]+/[\w.-]+)', q, re.I)
    if m:
        return m.group(1)
    return q if re.fullmatch(r'[\w.-]+/[\w.-]+', q) else None


#: Ce que la recherche CIBLÉE demande au Hub pour chaque dépôt : les TAGS compris — sans eux,
#: `hf_task_to_wama` reçoit un sac vide et ne départage plus ce que le pipeline mélange (mesuré le
#: 2026-11-11 : `ACE-Step/acestep-v15-sft`, taguée `music` et `text2music`, installée en
#: `text-to-audio`, le groupe des bruitages du Composer). `expand` ne rend QUE ce qu'il nomme.
SEARCH_EXPAND = ['downloads', 'likes', 'pipeline_tag', 'cardData', 'tags']


def repack_original(repo_id: str, card: dict):
    """L'ORIGINAL d'un reconditionnement, d'après la carte du reconditionnement — ou None.

    Un reconditionnement (Comfy-Org, un publieur de GGUF) déclare le modèle qu'il reprend dans
    `base_model`, la chaîne qu'`analyze_license` suit déjà. Ce n'en est un que s'il porte le NOM
    complet de l'original (`names_the_same_model`), chez un AUTRE auteur — même quand la relation
    dit `quantized` : la règle de `provenance.quantized_base_identity`, le Hub nommant parfois le
    socle d'un affinage ; un affinage, un adaptateur ou une fusion déclarent aussi `base_model`, et
    ce sont d'autres modèles. Mesuré le 2026-11-10 : la recherche « ACE-Step » rendait
    `Comfy-Org/ACE-Step-1.5` (58,8 Go) en tête, pas `ACE-Step/Ace-Step1.5`."""
    base = (card or {}).get('base_model')
    if isinstance(base, (list, tuple)):
        base = base[0] if len(base) == 1 else None
    if not isinstance(base, str) or base.strip().count('/') != 1:
        return None
    base = base.strip()
    relation = (card or {}).get('base_model_relation')
    if relation in ('adapter', 'finetune', 'merge'):
        return None
    if base.split('/')[0].lower() == repo_id.split('/')[0].lower():
        return None
    return base if names_the_same_model(base, repo_id) else None


#: Combien de dépôts écartés une recherche ciblée nomme (la page et l'assistant les lisent).
LEFT_OUT_SHOWN = 6


def _originals_first(models: list, designated) -> list:
    """Les dépôts rendus par le Hub, chaque reconditionnement reconnu à son seul NOM
    (`is_repack_name`) placé juste APRÈS son original quand le Hub rend aussi celui-ci.

    Le Hub trie par téléchargements, et la recherche ne range un dépôt sous un retenu que si ce
    retenu le PRÉCÈDE : `Jmica/Drama-3-GGUF` (269 530 téléchargements, aucune carte qui dise son
    original) passait avant `fishaudio/drama-3` (17 017) — retenu seul, puis l'original retenu
    aussi (2026-12-08, deux propositions pour un modèle). Un dépôt DÉSIGNÉ garde sa place."""
    later: dict = {}
    for i, m in enumerate(models):
        if designated(m.id):
            continue
        orig = next((n for n in models[i + 1:] if is_repack_name(n.id, m.id)), None)
        if orig is not None:
            later.setdefault(orig.id, []).append(m)
    moved = {id(m) for group in later.values() for m in group}
    out = []

    def emit(m):
        out.append(m)
        for repack in later.get(m.id, ()):  # un original déplacé emmène les siens
            emit(repack)

    for m in models:
        if id(m) not in moved:
            emit(m)
    return out


def seed_hf_search(query: str, limit: int = 20, max_retenus: int = 5) -> dict:
    """
    Prospection CIBLÉE : cherche `query` dans les noms de dépôts HF (toutes tâches de
    `HF_TASKS` confondues) et écrit les résultats en candidats `is_proposed` — le pendant
    UI du drapeau `--search` de `prospect_models` (leçon 2026-08-04 : un top par
    téléchargements ne rend jamais les spécialisés ; un modèle NOMMÉ par l'utilisateur ne
    peut pas non plus y entrer — plafond top-3/tâche, vécu Audio8-TTS le 2026-08-31).

    Différences ASSUMÉES avec le balayage `seed_hf_candidates` :
      • une seule requête `search=` SANS filtre de tâche — l'utilisateur ne connaît pas le
        `pipeline_tag` ; la tâche est lue sur chaque résultat et doit figurer dans
        `HF_TASKS` (un tag hors périmètre n'invente pas de catégorie d'installation) — sauf
        pour un dépôt DÉSIGNÉ, jugé sur la tâche que SA carte déclare (`_rule_for_task`) ;
      • `_NOISE_MARKERS` non appliqués : chercher « kokoro onnx » est un choix EXPLICITE —
        la garde anti-dérivés protège un listing subi, pas une demande nommée ;
      • AUCUNE purge : une recherche AJOUTE des candidats, elle ne redessine pas la liste ;
      • un dépôt DÉSIGNÉ échappe au plancher de poids de sa tâche (2026-09-29) — cf. `named`
        ci-dessous ;
      • un RECONDITIONNEMENT non désigné remonte à l'ORIGINAL de son auteur (`repack_original`),
        et un dépôt qui reconditionne un retenu ne prend pas de place : il est l'une de ses
        options (`install_options`, variantes quantisées) — 2026-11-10, d'où `limit` à 20 pour
        5 modèles DISTINCTS retenus.
    """
    query = (query or '').strip()
    if not query:
        return {'ok': False, 'error': 'requête vide'}
    named = named_repo(query)
    search = named or query
    from .prospect_ollama import PROPOSED_PREFIX
    try:
        from huggingface_hub import HfApi
        api = HfApi()
        models = list(api.list_models(
            search=search, sort='downloads', limit=limit, expand=SEARCH_EXPAND))
        # Le dépôt désigné passe EN TÊTE, même si la recherche plein texte ne le rend pas (ou le
        # rend au-delà de `limit`) : c'est lui qu'on a demandé.
        if named:
            models = [m for m in models if m.id.lower() != named.lower()]
            try:
                models.insert(0, api.model_info(named))
            except Exception as e:
                return {'ok': False, 'error': f"dépôt {named} injoignable : {type(e).__name__}: {e}"}
    except Exception as e:
        return {'ok': False, 'error': f"{type(e).__name__}: {e}"}

    def _designated(repo_id: str) -> bool:
        """Le dépôt a-t-il été NOMMÉ par la requête ? Son id entier (URL, `org/nom`), ou son nom
        seul quand la requête est ce nom (« Supra2-IMG » désigne `SupraLabs/Supra2-IMG`) — comparés
        NUS (`bare_name`, 2026-12-02) : « voice isolator », « Voice_Isolator » ou « inworld voice
        isolator » désignent `inworld/voice-isolator`. Mesuré ce jour-là : avec l'espace, le Hub
        rendait 20 dépôts dont 8 reconditionnements de ce modèle, et l'égalité au caractère près
        les écartait tous (0 candidat) ; il fallait taper le tiret. Un nom PLUS LONG que la saisie
        (« lightonocr » pour `lightonocr-3-1b`) n'est toujours pas désigné : c'est une recherche."""
        rid = repo_id.lower()
        if rid == (named or '').lower():
            return True
        wanted = bare_name(query)
        return bool(wanted) and wanted in (bare_name(rid.rsplit('/', 1)[-1]), bare_name(rid))

    # « Déjà chez nous » — mêmes deux identités que prospect_hf, mais lignes INSTALLÉES
    # seulement : un candidat déjà proposé doit pouvoir être RAFRAÎCHI par une nouvelle
    # recherche, pas compté comme possédé par sa propre ligne.
    have = _installed_repos()

    crees = maj = deja = ignores = grouped = 0
    retenus: list = []
    climbed: dict = {}
    refs_type: dict = {}
    # Ce que le Hub a rendu et que la recherche ÉCARTE, avec sa raison (2026-12-02) : la page
    # disait « 0 candidat » que le Hub n'ait rien rendu ou qu'on ait écarté vingt dépôts — le
    # bon nom était pourtant sous nos yeux. Dit à la page et à l'assistant (`left_out`).
    left_out: dict = {}
    originals: dict = {}             # un original se lit UNE fois, pas à chaque reconditionnement
    for m in _originals_first(models, _designated):
        if len(retenus) >= max_retenus:
            break
        original = None if _designated(m.id) else repack_original(
            m.id, _card_dict(getattr(m, 'card_data', None)))
        if original is None and not _designated(m.id) and any(is_repack_name(h, m.id) for h in have):
            deja += 1                    # le même « déjà chez nous », quand seul le NOM le dit
            continue
        if original:
            if original.lower() in have:
                deja += 1                # l'original est chez nous : le repack n'apporte rien
                continue
            if original.lower() in {r.lower() for r in retenus}:
                grouped += 1
                continue
            if original.lower() not in originals:
                try:
                    originals[original.lower()] = _hub_call(
                        lambda: api.model_info(original, expand=SEARCH_EXPAND), original)
                except Exception as e:
                    originals[original.lower()] = None
                    logger.info("[seed_hf_search] original %s de %s non lu : %s", original, m.id, e)
            info = originals[original.lower()]
            if info is not None:
                climbed[m.id] = info.id
                m = info
        if m.id.lower() in {r.lower() for r in retenus} or any(is_repack_name(r, m.id) for r in retenus):
            grouped += 1                 # une variante d'un retenu : l'une de SES options
            continue
        tache = getattr(m, 'pipeline_tag', None)
        regle = HF_TASKS.get(tache or '')
        if regle is None:
            # Un dépôt dont l'étiquette est hors balayage entre si SA carte dit une tâche que le
            # balayage sait installer (2026-10-11) : `lightonai/lightonocr-3-1b` publie
            # `image-text-to-text` et tague `ocr` — `card_facts` en fait un OCR, comme pour un
            # candidat de classement. Réservé au dépôt NOMMÉ jusqu'au 2026-12-14 : chercher
            # « DeepSeek-OCR » écartait `deepseek-ai/DeepSeek-OCR-2` (Fabien : « il faut régler ça
            # pour image-text-to-text »). L'étiquette du Hub dit l'ARCHITECTURE (un VLM), la carte
            # dit la tâche. ⚠ Cette ligne ajoutait « un VLM qui ne fait que décrire reste dehors
            # (captioning : Ollama) » : un CHOIX de session, jamais une décision de Fabien (corrigé
            # le 2026-12-18 — « je n'ai jamais choisi d'écarter un modèle qui lit les images »).
            # Sans tag plus fin, un VLM est un modèle de CONVERSATION qui voit
            # (`models.PLATFORM_TAG_ALIASES`) : il entre par la règle `text-generation`, sa vue lui
            # ouvre décrire et lire (`models.MODALITY_TASKS`), et sa note par tâche décide du tirage.
            regle =_rule_for_task(card_facts(tache, getattr(m, 'tags', None) or ())['task'])
        if regle is None:
            ignores += 1
            left_out.setdefault(m.id, f"tâche hors de ce que WAMA installe ({tache or 'non déclarée'})")
            continue
        if m.id.lower() in have:
            deja += 1
            continue
        poids = _repo_weight_gb(m.id)   # un appel HTTP — candidats retenus seulement
        # Le plancher écarte les LoRA et les dépôts de config d'un listing SUBI. Il ne s'applique
        # pas au dépôt que l'utilisateur a NOMMÉ : mesuré le 2026-09-29, « Supra2-IMG » écartait
        # l'OFFICIEL (`SupraLabs/Supra2-IMG`, 104 M paramètres, 0,4 Go < 1 Go) et ne laissait que
        # deux reconditionnements tiers — dont l'un a été installé à sa place.
        if poids is not None and poids < regle['poids_min_go'] and not _designated(m.id):
            ignores += 1                 # sous le plancher : LoRA/config, pas un modèle
            left_out.setdefault(m.id, f"{poids:g} Go, sous le plancher de sa tâche "
                                      f"({regle['poids_min_go']:g} Go) : une LoRA ou une configuration")
            continue
        dl = getattr(m, 'downloads', 0) or 0
        likes = getattr(m, 'likes', 0) or 0
        carte = getattr(m, 'card_data', None)
        cd = _card_dict(carte)
        cree = _write_hf_candidate(
            m.id, facts=card_facts(getattr(m, 'pipeline_tag', None) or tache,
                                   getattr(m, 'tags', None) or (), carte),
            refs_type=refs_type, role=f"hf:{tache}",
            reason=f"recherche ciblée « {query} »" + next(
                (f" — original de {repack}" for repack, orig in climbed.items() if orig == m.id), ''),
            description=(f"[{tache}] {dl} downloads, "
                         f"{likes} ♥ — targeted search “{query}”."),
            note=f"recherche ciblée « {query} » ({tache})", weight_gb=poids,
            license=cd.get('license'), base_model=cd.get('base_model'),
            downloads=dl, likes=likes, metric=_metrique_declaree(carte))
        crees += int(cree)
        maj += int(not cree)
        retenus.append(m.id)

    resume = {'ok': True, 'query': query, 'created': crees, 'updated': maj,
              'already': deja, 'skipped': ignores, 'grouped': grouped, 'climbed': climbed,
              'total': len(retenus), 'refs': retenus,
              'keys': [PROPOSED_PREFIX + f'hf:{repo}' for repo in retenus],
              # Les dépôts écartés, le plus proche de la saisie d'abord : nommer l'un d'eux
              # (`org/nom`) le désigne, et un dépôt désigné est jugé sur SA carte.
              'left_out': [{'repo': repo, 'why': why} for repo, why in sorted(
                  left_out.items(), key=lambda kv: (bare_name(query) not in bare_name(kv[0]),
                                                    kv[0].lower()))][:LEFT_OUT_SHOWN]}
    logger.info("[seed_hf_search] %s", resume)
    return resume


def ollama_name(query: str) -> tuple:
    """`(nom, tag, désigné)` : ce qu'une saisie demande à la bibliothèque Ollama.

    L'adresse d'une page (`ollama.com/library/x:8b`) ou `nom:tag` DÉSIGNE un modèle d'Ollama ; un
    dépôt du Hub (`named_repo`) y est cherché par son nom seul, sans l'organisation ni le suffixe
    d'un reconditionnement GGUF."""
    import re

    from wama.common.utils.model_keys import split_key
    q = re.sub(r'^(?:proposed:)?ollama:(?=.)', '', (query or '').strip())    # une clé de WAMA
    page = re.match(r'^(?:https?://)?(?:www\.)?ollama\.com/library/([\w.-]+)(?::([\w.-]+))?', q, re.I)
    if page:
        return page.group(1), page.group(2) or '', True
    tagged = re.fullmatch(r'([\w.-]+):([\w.-]+)', q)
    if tagged and not split_key(q)[0]:       # « composer:… » est une clé de WAMA, pas un modèle d'Ollama
        return tagged.group(1), tagged.group(2), True
    name = (named_repo(q) or q).rsplit('/', 1)[-1]
    return re.sub(r'[-_ ]gguf$', '', name, flags=re.I), '', False


def sized_name(name: str) -> tuple:
    """`(famille, taille)` d'un nom du Hub qui porte la TAILLE du modèle, `('', '')` sinon.

    La bibliothèque Ollama écrit la taille en tag : « Qwen3.8-27B » → `qwen3.8:27b`,
    « gemma-4-E4B-it » → `gemma4:e4b`, « Llama-3.2-11B-Vision-Instruct » → `llama3.2-vision:11b`. Tout
    autre mot RESTE dans la famille, qu'on compare en entier : « …-27B-Uncensored » ne désigne pas
    l'original. Les mots de tirage sont ceux des bancs (`CONDITIONING_WORDS`), « base » excepté : la
    bibliothèque sert la version conversationnelle."""
    import re

    from .benchmark_sync import CONDITIONING_WORDS
    sized = re.match(r'^(.+?)[-_ ](e?\d+(?:\.\d+)?[bm])((?:[-_ ].+)?)$', name, re.I)
    if not sized:
        return '', ''
    # `a3b` : les paramètres ACTIFS d'un modèle à experts (« Qwen3.5-35B-A3B » → `qwen3.5:35b`).
    silent = '|'.join(sorted((CONDITIONING_WORDS - {'base'}) | {'fp8', r'a\d+(?:\.\d+)?b'}))
    rest = re.sub(rf'[-_ ](?:{silent})(?=[-_ ]|$)', '', sized.group(3), flags=re.I)
    return sized.group(1) + rest, sized.group(2).lower()


def size_tags(name: str) -> tuple:
    """Les tags sous lesquels la bibliothèque Ollama peut publier la taille d'un nom du Hub : la taille
    seule, puis la taille et ses paramètres ACTIFS d'un modèle à experts. « Qwen3.5-35B-A3B » est
    publié `qwen3.5:35b`, « Qwen4-35B-A3B » ne l'est que sous `qwen4:35b-a3b` (mesuré le 2026-12-18 :
    chercher Qwen 4 par son nom proposait `qwen4:35b`, « pas tirable »)."""
    import re
    size = sized_name(name)[1]
    if not size:
        return ()
    active = re.search(r'[-_ ](a\d+(?:\.\d+)?b)(?=[-_ ]|$)', name, re.I)
    return (size, f'{size}-{active.group(1).lower()}') if active else (size,)


def library_size_tag(model: str, name: str) -> str | None:
    """Le tag de taille de `name` que la bibliothèque publie RÉELLEMENT pour `model` (`size_tags`,
    dans l'ordre), ou None."""
    from . import ollama_registry as reg
    return next((tag for tag in size_tags(name) if reg.existe(model, tag)), None)


def seed_ollama_search(query: str, max_retenus: int = 5) -> dict:
    """
    Prospection CIBLÉE dans la bibliothèque Ollama — le pendant de `seed_hf_search`, même forme de
    résultat (2026-12-04, demande de Fabien après Inkling 2 Mini : l'officiel, image + texte, était
    écarté du Hub « parce que les VLM viennent d'Ollama », et la recherche ne lisait pas Ollama).

    Chaque modèle retenu passe par `seed_ollama_candidate`, qui vérifie qu'il est tirable et ne
    réécrit pas une proposition existante. Le site cherche aussi dans les DESCRIPTIONS (« bge m3 »
    rend `translategemma`) : on ne garde que les noms qui portent la saisie (`bare_name`), le nom
    exact d'abord ; un dépôt désigné (`org/nom`, adresse) ne rend que lui.

    « Déjà chez nous » se juge au CONTENU quand une taille est demandée : `qwen3.8:27b` et
    `qwen3.8:latest` sont deux noms du même manifeste (`remote_digest`, comme la prospection). Les
    deux se lisent au registre : un modèle republié depuis son installation reste le même, sa
    mise à jour appartient à la prospection.
    Le même contenu déjà PROPOSÉ sous un autre nom ne l'est pas deux fois non plus.
    `matches` : `{nom réduit: modèle}`, ce que la saisie désigne chez Ollama, proposé ou installé ;
    `installed` : les nôtres qu'elle désigne ; `library` : les modèles de la bibliothèque retenus.
    """
    from wama.model_manager.models import AIModel

    from . import ollama_registry as reg
    from .prospect_ollama import _installes
    name, tag, designated = ollama_name(query)
    wanted = bare_name(name)
    if not wanted:
        return {'ok': False, 'error': 'requête vide'}
    exact = designated or bool(named_repo(query))
    names = reg.search(requete=name)
    if names is None:
        return {'ok': False, 'error': 'bibliothèque Ollama injoignable'}
    found = [n for n in names if (wanted == bare_name(n) if exact else wanted in bare_name(n))]
    family, size = sized_name(name)
    if not found and size and not tag:
        names = reg.search(requete=family)
        if names is None:
            return {'ok': False, 'error': 'bibliothèque Ollama injoignable'}
        found = [n for n in names if bare_name(n) == bare_name(family)]
        # Le tag que la bibliothèque publie (`35b` ou `35b-a3b`) ; aucun : la taille seule, que
        # `seed_ollama_candidate` dira « pas tirable ».
        tag = (library_size_tag(found[0], name) if found else None) or size
    found.sort(key=lambda n: bare_name(n) != wanted)

    from .update_checker import local_digests
    installed = sorted(_installes())
    proposed = list(AIModel.objects.filter(is_proposed=True, source='ollama', proposal_kind='new')
                    .order_by('name').values_list('name', flat=True))
    digests = None
    created = updated = 0
    refs, keys, left_out, matches, at_home = [], [], [], {}, []
    for n in found:
        if len(refs) >= max_retenus:
            break
        ref = f"{n}:{tag or 'latest'}"
        ours = [i for i in installed if i.split(':')[0] == n]
        if ref in ours:
            ours = [ref]
        elif tag and ours:
            # Une autre taille d'un modèle installé se demande par son tag : est-ce la même ?
            digests = local_digests() if digests is None else digests
            remote = reg.remote_digest(n, tag)
            ours = [i for i in ours if remote and remote in (
                digests.get(i), reg.remote_digest(*i.split(':', 1)))]
        names_of = (bare_name(n), bare_name(f'{n}{tag}'))
        if ours:
            matches.update(dict.fromkeys(names_of, ours[0]))
            at_home.append(ours[0])
            keys.append(f'ollama:{ours[0]}')
            continue
        same_family = [p for p in proposed if p.split(':')[0] == n and ':' in p]
        if same_family and ref not in same_family:
            remote = reg.remote_digest(n, tag or 'latest')
            ref = next((p for p in same_family
                        if remote and remote == reg.remote_digest(*p.split(':', 1))), ref)
        res = seed_ollama_candidate(ref, asked=bool(tag) or bare_name(n) == wanted)
        if not res.get('ok'):
            left_out.append({'repo': ref, 'why': res.get('error', '')})
            continue
        matches.update(dict.fromkeys(names_of, ref))     # tirable, vérifié : jamais avant
        created += int(res['created'])
        updated += int(not res['created'])
        refs.append(ref)
        keys.append(res['model_key'])
    summary = {'ok': True, 'query': query, 'created': created, 'updated': updated,
               'already': len(at_home), 'skipped': len(left_out), 'grouped': 0, 'climbed': {},
               'total': len(refs), 'refs': refs, 'keys': keys, 'matches': matches,
               'installed': at_home, 'library': [*dict.fromkeys(found)],
               'left_out': left_out[:LEFT_OUT_SHOWN]}
    logger.info("[seed_ollama_search] %s", summary)
    return summary


def seed_named_search(query: str, limit: int = 20, max_retenus: int = 5) -> dict:
    """
    LA recherche d'un modèle par son nom, TOUTES sources — corps unique du champ « Rechercher un
    modèle » et de l'outil `search_models` (2026-12-04, Fabien : « la prospection devrait chercher au
    moins dans ollama et huggingface »). Le balayage complet (`run_prospection`) lisait déjà les deux.

    Une source par périmètre, comme lui : la panne de l'une ne tait pas l'autre, et elle est DITE
    (`sources`). Ajouter une source = une ligne ici, rendant la forme de `seed_hf_search`.

    Ce que le Hub écarte parce qu'Ollama le sert (un modèle image + texte, `HF_TASKS`) n'est plus
    « écarté » quand la bibliothèque le rend : il est dans `served` (`{dépôt: modèle Ollama}`), par
    son nom ou, pour une famille, par sa taille (« qwen3.8 » → `Qwen/Qwen3.8-27B`, `qwen3.8:27b`).
    Et quand la saisie ne dit rien à Ollama (le nom d'un éditeur), les dépôts écartés (les
    `LEFT_OUT_SHOWN` plus proches) y sont cherchés par LEUR nom.
    """
    from . import ollama_registry as reg
    query = (query or '').strip()
    if not query:
        return {'ok': False, 'error': 'requête vide'}

    sources = [('ollama', 'Ollama', lambda: seed_ollama_search(query, max_retenus=max_retenus))]
    if not ollama_name(query)[2]:
        sources.append(('huggingface', 'Hugging Face',
                        lambda: seed_hf_search(query, limit=limit, max_retenus=max_retenus)))
    found = {}
    for source, _label, seed in sources:
        try:
            found[source] = seed()
        except Exception as e:
            logger.warning('recherche « %s » : %s en échec', query, source, exc_info=True)
            found[source] = {'ok': False, 'error': f'{type(e).__name__}: {e}'}
    ollama, hub = found['ollama'], found.get('huggingface') or {}
    if ollama.get('ok') and not ollama.get('total') and not ollama.get('already'):
        for out in hub.get('left_out') or []:
            if len(ollama.get('refs') or ()) >= max_retenus:
                break
            try:
                more = seed_ollama_search(out['repo'], max_retenus=1)
            except Exception:
                logger.warning('recherche Ollama de %s en échec', out['repo'], exc_info=True)
                break                    # ce que le Hub a rendu reste dit
            if not more.get('ok'):
                if not ollama.get('refs'):
                    ollama = found['ollama'] = more          # la bibliothèque s'est tue en route
                break
            if set(more.get('keys') or ()) & set(ollama.get('keys') or ()):
                continue                 # deux dépôts écartés du même modèle : compté une fois
            for field in ('created', 'updated', 'already', 'total', 'refs', 'keys', 'installed'):
                if more.get(field):
                    ollama[field] = (ollama.get(field) or type(more[field])()) + more[field]
            ollama['matches'] = {**(ollama.get('matches') or {}), **(more.get('matches') or {})}

    served, left_out = {}, []
    library = {bare_name(n): n for n in ollama.get('library') or ()}
    for out in hub.get('left_out') or []:
        name = ollama_name(out['repo'])[0]
        at = (ollama.get('matches') or {}).get(bare_name(name))
        family, size = sized_name(name)
        if not at and size and bare_name(family) in library:
            n = library[bare_name(family)]
            tag = library_size_tag(n, name)
            at = f'{n}:{tag}' if tag else None
        if at:
            served[out['repo']] = at
        else:
            left_out.append(out)
    heard = [found[source] for source, _label, _seed in sources if found[source].get('ok')]
    if not heard:
        return {'ok': False, 'query': query, 'error': ' ; '.join(
            f"{label} : {found[source].get('error')}" for source, label, _seed in sources)}
    return {
        'ok': True, 'query': query,
        **{field: sum(part.get(field) or 0 for part in heard)
           for field in ('created', 'updated', 'already', 'grouped', 'total')},
        'skipped': sum(part.get('skipped') or 0 for part in heard) - len(served),
        'climbed': hub.get('climbed') or {}, 'served': served,
        'refs': [ref for part in heard for ref in part.get('refs') or []],
        'keys': [key for part in heard for key in part.get('keys') or []],
        'left_out': [*left_out, *(ollama.get('left_out') or [])],
        'sources': {source: ({'label': label, 'error': found[source].get('error')}
                             if not found[source].get('ok') else
                             {'label': label, 'total': found[source].get('total') or 0,
                              'already': found[source].get('already') or 0,
                              'installed': found[source].get('installed') or [],
                              'refs': found[source].get('refs') or []})
                    for source, label, _seed in sources}}


def apply_recommendations(candidates, source: str, task: str):
    """
    Crée/maj des entrées `recommended` dans le catalogue pour les candidats NOUVEAUX (pas déjà
    dans WAMA). Non téléchargées, non disponibles, préfixe model_id `rec-` (distinctes des
    modèles découverts). Le flag `extra_info['recommended']` est préservé par le sync. Retourne
    le nombre d'entrées écrites. L'installation effective reste une action admin (HF à venir).
    """
    import re
    from datetime import datetime, timezone
    from wama.model_manager.models import AIModel

    from wama.model_manager.models import model_type_for_task
    mt = model_type_for_task(task) or 'llm'
    now = datetime.now(timezone.utc).isoformat()
    n = 0
    for c in candidates:
        if c.get('have'):
            continue
        repo_id = c['repo_id']
        model_id = 'rec-' + re.sub(r'[^a-z0-9.-]+', '-', repo_id.lower()).strip('-')
        AIModel.objects.update_or_create(
            model_key=f"{source}:{model_id}",
            defaults={
                'name': repo_id.split('/')[-1],
                'source': source,
                'model_type': mt,
                # La prospection LIT déjà la licence sur la carte HF (prospect_hf) : la jeter ici
                # obligeait à repasser par backfill_platform_refs --licenses pour la retrouver.
                # `platform_ref` se dérive du même fait, sans requête supplémentaire.
                'license': str(c.get('license') or '')[:64],
                'platform_ref': hf_platform_ref(repo_id),
                'description': f"(Recommended · prospection) {task} — {c['downloads']} downloads, {c['likes']} ♥",
                'is_downloaded': False,
                'is_available': False,
                'extra_info': {'recommended': {
                    'task': task,
                    'downloads': c['downloads'],
                    'likes': c['likes'],
                    'pipeline_tag': c.get('pipeline_tag'),
                    'prospected_at': now,
                }},
            },
        )
        n += 1
    return n
