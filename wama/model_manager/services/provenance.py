"""
Identité d'un modèle chez son éditeur — et pose de cette identité PAR LE MANIFESTE.

POURQUOI CE MODULE. Trois endroits interrogeaient déjà HuggingFace pour la même chose :
`prospector.prospect_hf` (licence des candidats), `backfill_platform_refs._licenses` (licence
des installés) et — c'était le trou — RIEN du côté installation. Un modèle ajouté par URL via
l'assistant arrivait donc au catalogue aussi anonyme que les 70 issus du scan disque : le
`register_after_install()` qui suit l'installation n'est qu'un `full_sync`, et la découverte ne
sait rien de la licence ni de l'auteur.

LE CHEMIN, ET POURQUOI IL PASSE PAR LE MANIFESTE.
    installation → sync → la ligne AIModel EXISTE (faits de découverte : chemin, format, classes)
                        → manifeste = extraction + identité de l'éditeur superposée
                        → write_back → le catalogue reçoit licence/auteur/platform_ref
                        → le manifeste est écrit au corpus

L'ordre n'est pas une coquetterie. `write_back_model` REFUSE de créer une ligne (un modèle se
découvre, il ne se déclare pas) : la ligne doit donc préexister. Et l'identité doit transiter par
le manifeste plutôt que d'être écrite en base directement, sinon le corpus resterait à l'écart et
la prochaine extraction n'aurait rien à porter — c'est exactement la boucle qui se refermait sur
du vide avant le 2026-08-12.

CE QUI N'EST PAS FAIT ICI. Aucune déduction : si l'éditeur ne déclare pas de licence, le champ
reste vide. Voir la doctrine de `backfill_platform_refs`.
"""
from __future__ import annotations

import logging
import re
from typing import Optional

from wama.common.external_sources import hf_platform_ref

logger = logging.getLogger(__name__)


def huggingface_identity(repo_id: str) -> Optional[dict]:
    """
    `{license, author, platform_ref, gated}` lu sur la carte du dépôt, ou None si injoignable.

    L'auteur et la licence viennent de la MÊME requête : les séparer coûterait un aller-retour
    par modèle pour deux faits posés sur la même table. `gated` a rejoint le lot pour cette
    raison exacte (2026-09-07) — `model_info()` le rend dans la réponse déjà demandée, donc
    l'ignorer coûtait un fait, pas une requête.
    """
    repo_id = (repo_id or '').strip()
    if not repo_id:
        return None
    try:
        from huggingface_hub import HfApi
    except ImportError:
        logger.debug("[provenance] huggingface_hub absent")
        return None
    try:
        # La lecture du Hub de la prospection, et sa reprise sur 429 (2026-10-29 : un rattrapage de
        # ~300 cartes a reçu 298 refus d'affilée — la limite de débit, pas des dépôts absents).
        from .prospector import _hub_model_info
        info = _hub_model_info(HfApi(), repo_id)
    except Exception as e:
        logger.info(f"[provenance] {repo_id} injoignable : {type(e).__name__}")
        return None
    return _identity_of(repo_id, info)


def installed_card_identity(repo_id: str) -> dict:
    """La même identité, lue sur la carte DÉJÀ TÉLÉCHARGÉE avec les poids (le `README.md` du snapshot) :
    le repli de `record_after_install` quand le Hub ne répond pas au moment où l'installation finit.

    Vécu le 2026-12-29 (parakeet-ultra) : la limite de débit du Hub (429) a répondu à la dernière lecture ;
    sans identité, la tâche que le candidat portait déjà était jetée, le modèle restait sans tâche, aucune
    app ne pouvait le proposer, et la route menée disait « installé : rien ne reste à faire ».
    Le régime d'accès (`gated`) n'est pas dans la carte : il reste inconnu. Sans carte lisible, le dépôt et
    son éditeur, que son nom donne."""
    from types import SimpleNamespace

    from wama.common.utils.model_components import snapshot_dir
    from wama.model_manager.models import AIModel
    row = AIModel.objects.filter(platform_ref__iexact=hf_platform_ref(repo_id), is_proposed=False).first()
    root, card = snapshot_dir(row) if row else None, None
    try:
        from huggingface_hub import ModelCard
        if root and (root / 'README.md').is_file():
            card = ModelCard.load(root / 'README.md', ignore_metadata_errors=True).data
    except Exception as e:  # noqa: BLE001 — carte sans en-tête ou illisible : le dépôt seul
        logger.info("[provenance] carte installée de %s illisible : %s", repo_id, type(e).__name__)
    said = {name: getattr(card, name, None) for name in ('pipeline_tag', 'tags', 'library_name')}
    identity = _identity_of(repo_id, SimpleNamespace(card_data=card, author='', **said))
    identity.pop('gated')
    return identity


def _identity_of(repo_id: str, info) -> dict:
    """L'identité que dit `info` (la réponse du Hub, ou la carte installée sous la même forme)."""
    license_id = ''
    try:
        card = info.card_data
        license_id = (card.to_dict().get('license') if card else None) or ''
    except Exception:
        license_id = ''
    # À défaut du champ `author`, le namespace du dépôt : sur HuggingFace, `org/repo` EST
    # l'éditeur — ce n'est pas une déduction, c'est la façon dont la plateforme nomme.
    author = (getattr(info, 'author', '') or repo_id.partition('/')[0] or '')

    # Régime d'ACCÈS au dépôt (`AIModel.GATED_*`). HuggingFace rend `False` / 'auto' / 'manual' ;
    # WAMA écrit 'no' pour le libre VÉRIFIÉ, afin que le vide reste disponible pour « inconnu ».
    # Cette réponse ne dit JAMAIS « inconnu » : on vient d'interroger le dépôt.
    raw = getattr(info, 'gated', None)
    gated = 'no' if raw in (None, False) else str(raw)[:8]

    # Ce que la carte DÉCLARE d'autre, traduit mécaniquement (`prospector.card_facts`,
    # 2026-09-19) : tâche (pipeline + tags), langues, moteur. La chaîne relisait cette carte
    # à l'installation et n'en gardait que l'identité — 25 langues de canary jetées, ACE-Step
    # rangé en ambiance alors que ses tags disent musique. Sous `declared`, pour que les
    # lecteurs de l'identité (`set_identity`, `backfill_platform_refs`) n'y voient rien.
    from .prospector import card_facts
    facts = card_facts(getattr(info, 'pipeline_tag', None), getattr(info, 'tags', None) or (),
                       card, getattr(info, 'library_name', None) or '')

    return {
        'license': str(license_id)[:64],
        'author': str(author)[:200],
        'platform_ref': hf_platform_ref(repo_id),
        'gated': gated,
        # Les PUBLICATIONS que l'auteur rattache à son modèle (2026-10-10) — même requête.
        'publications': arxiv_ids(getattr(info, 'tags', None) or ()),
        # Le modèle dont ce dépôt est une QUANTIFICATION (2026-10-29) — même requête.
        **quantized_base_identity(getattr(info, 'tags', None) or (), repo_id),
        'declared': {'capabilities': facts['capabilities'], 'engine': facts['engine'],
                     # Le modèle dont la carte se DIT dériver (`base_model`, toute relation :
                     # affinage, adaptateur, quantification) — lu par `identity_languages` quand
                     # la carte ne dit pas ses langues (2026-12-23).
                     'base_models': _card_base_models(card)},
    }


def _card_base_models(card) -> list:
    """Les dépôts que la carte nomme sous `base_model` (un nom ou une liste), `[]` sinon."""
    try:
        value = (card.to_dict() if card else {}).get('base_model')
    except Exception:
        return []
    if isinstance(value, str):
        value = [value]
    return [str(v).strip() for v in value or () if isinstance(v, str) and '/' in v]


#: Durée pendant laquelle les langues lues sur une carte du Hub se gardent (`card_languages`) : une
#: carte change rarement, et la synchronisation d'un fournisseur en relirait des centaines.
CARD_LANGUAGES_TTL_S = 7 * 24 * 3600
#: …et un Hub qui n'a pas répondu, pour ne pas le relancer à chaque passe.
CARD_UNREACHABLE_TTL_S = 3600


def card_languages(repo_id: str) -> list:
    """Les langues que la carte du dépôt `repo_id` DÉCLARE (`declared_languages`), `[]` quand elle
    n'en dit rien ou que le Hub ne répond pas (2026-12-22, décision de Fabien : « chaque card de
    modèle qui accepte des langues en a la connaissance », quel que soit le fournisseur).

    Pour un modèle que WAMA ne tire pas du Hub mais qui en NOMME le dépôt : le dépôt qu'un
    fournisseur distant sert (`cloud_identity`), celui d'où vient un GGUF servi par Ollama. La
    lecture est `huggingface_identity`, celle de l'installation ; le résultat se garde
    `CARD_LANGUAGES_TTL_S` ; un Hub qui ne répond pas, `CARD_UNREACHABLE_TTL_S` seulement (la
    découverte d'Ollama et la synchronisation d'un fournisseur ne le relancent pas à chaque passe,
    et la carte se relira)."""
    repo_id = (repo_id or '').strip()
    if not repo_id:
        return []
    from django.core.cache import cache
    key = f'provenance:card_languages:{repo_id.lower()}'
    known = cache.get(key)
    if known is not None:
        return list(known)
    ident = huggingface_identity(repo_id)
    if ident is None:
        cache.set(key, [], CARD_UNREACHABLE_TTL_S)
        return []
    languages = identity_languages(ident, _seen=(repo_id.lower(),))
    cache.set(key, languages, CARD_LANGUAGES_TTL_S)
    return languages


#: Combien de modèles de base une lecture de langues remonte au plus (une LoRA sur un affinage…).
BASE_MODEL_DEPTH = 2


def identity_languages(ident: dict, _seen: tuple = ()) -> list:
    """Les langues d'une identité lue sur le Hub (`huggingface_identity`) : celles que sa carte
    déclare, sinon — sa carte se taisant et nommant UN modèle de base — celles de la carte de cette
    base (2026-12-23, accord de Fabien : la règle des GGUF d'Ollama, `model_registry.ollama_languages`,
    étendue aux cartes du Hub). Mesuré ce jour : le LoRA logo de Shakker nomme FLUX.1-dev, dont la
    carte déclare l'anglais. Plusieurs bases (une fusion) : aucune n'est choisie, comme pour la
    quantification (`quantized_base_identity`).

    Et quand ni la carte ni sa base ne disent rien : ce que l'éditeur de la famille du dépôt PUBLIE
    (`published_languages`, 2026-12-23) — l'étage le plus bas, lu là où la carte se tait (Qwen3-TTS,
    SD 1.5, une carte de Gemma 4 sans `language:`).

    Rien n'est HÉRITÉ pour une tâche où la langue ne compte pas (`catalog.languages.handles_language`,
    la règle du registre des langues) : mesuré le 2026-12-23, un détecteur YOLO prenait les onze
    langues de la DOCUMENTATION d'Ultralytics, qu'aucune entrée ne lit."""
    declared = (ident or {}).get('declared') or {}
    caps = declared.get('capabilities') or {}
    languages = list(caps.get('languages') or [])
    if languages:
        return languages
    from wama.common.catalog.languages import handles_language
    task = str(caps.get('task') or '')
    if task and not handles_language(caps, task):
        return []
    bases = declared.get('base_models') or []
    if len(bases) == 1 and len(_seen) <= BASE_MODEL_DEPTH and bases[0].lower() not in _seen:
        parent = huggingface_identity(bases[0])
        if parent:
            languages = identity_languages(parent, _seen=(*_seen, bases[0].lower()))
    return languages or published_languages('', (ident or {}).get('platform_ref') or '')


# ── LANGUES PUBLIÉES par l'éditeur d'une famille (2026-12-23, accord de Fabien) ─────────────────
# Quand ni la liste du fournisseur (aucun ne publie de langues : OpenRouter, Anthropic, Albert,
# ILaaS — mesuré le 2026-12-21 et le 2026-12-23), ni la carte du dépôt, ni le GGUF ne les disent,
# l'éditeur les a parfois ÉCRITES dans sa documentation. Une famille se déclare UNE fois, quel que
# soit le fournisseur qui la sert (Gemma 4 : Albert, ILaaS, Ollama, OpenRouter), avec sa source
# DATÉE — l'étage le plus bas, comme les a priori déclarés (`model_quality.DECLARED_PRIORS`) :
# lue là où la carte se tait (`identity_languages` : installation, dépôt servi, GGUF, rattrapage),
# et posée par la synchronisation (`model_sync._sync_model`) sur une ligne SANS langue qui ne
# nomme aucun dépôt du Hub (ILaaS, Claude, Ollama).
# La règle (Fabien, 2026-12-23) : une LISTE publiée → la liste ; « plus de N langues » sans liste
# → `['*']` (toutes, comme Claude) ; RIEN de publié → rien (DeepSeek V4, Qwen3.8, Qwen4, SDXL,
# LightOnOCR-3, Muse-Glimmer, gpt-oss — « surtout anglais » n'est pas une déclaration —, docTR —
# un jeu de caractères n'en est pas une non plus — et ACE-Step 1.5, dont la liste est celle des
# PAROLES, pas de la consigne de style que `languages` gouverne aussi).
# Clé de chaque entrée : les PRÉFIXES de clé de catalogue ou de `platform_ref` qui la désignent,
# en minuscules — un nom de fournisseur sans dépôt (ILaaS, Ollama) se désigne par sa clé.
_MISTRAL_24 = ['en', 'fr', 'de', 'es', 'pt', 'it', 'ja', 'ko', 'ru', 'zh', 'ar', 'fa', 'id', 'ms',
               'ne', 'pl', 'ro', 'sr', 'sv', 'tr', 'uk', 'vi', 'hi', 'bn']
PUBLISHED_LANGUAGES = (
    (('anthropic:claude', 'claude_code:'), ['*'],
     "Anthropic, Build with Claude › Multilingual support (lu le 2026-12-22) : « Multilingual "
     "support is available on every model » — l'abonnement Claude Code sert les mêmes modèles"),
    (('huggingface:google/gemma-4-', 'ilaas:gemma-4', 'ollama:gemma4:'), ['*'],
     "Google, cartes google/gemma-4-31B-it, -E4B-it, -12B-it (lues le 2026-12-23) : « Out-of-the-box "
     "support for 35+ languages, pre-trained on 140+ languages » — aucune liste"),
    (('huggingface:google/translategemma', 'ollama:translategemma:'),
     ['en', 'ar', 'bg', 'bn', 'ca', 'cs', 'da', 'de', 'el', 'es', 'et', 'fa', 'fi', 'fil', 'fr', 'gu',
      'he', 'hi', 'hr', 'hu', 'id', 'is', 'it', 'ja', 'kn', 'ko', 'lt', 'lv', 'ml', 'mr', 'nl', 'no',
      'pa', 'pl', 'pt', 'ro', 'ru', 'sk', 'sl', 'sr', 'sv', 'sw', 'ta', 'te', 'th', 'tr', 'uk', 'ur',
      'vi', 'zh', 'zu'],
     "Google, rapport TranslateGemma (arXiv 2601.09012, lu le 2026-12-23) : les 55 paires évaluées "
     "sur WMT24++, toutes depuis l'anglais — les ~500 paires entraînées sans mesure n'y entrent pas"),
    (('huggingface:baai/bge-m3', 'ollama:bge-m3:'), ['*'],
     "BAAI, carte BAAI/bge-m3 (lue le 2026-12-23) : « It can support more than 100 working "
     "languages »"),
    (('huggingface:meta-llama/llama-3.1-', 'huggingface:meta-llama/meta-llama-3.1-', 'ilaas:llama-3.1',
      'ollama:llama3.1:'), ['en', 'de', 'fr', 'it', 'pt', 'hi', 'es', 'th'],
     "Meta, MODEL_CARD.md de Llama 3.1 (meta-llama/llama-models, lu le 2026-12-23) : « Supported "
     "languages: English, German, French, Italian, Portuguese, Hindi, Spanish, and Thai »"),
    (('huggingface:mistralai/mistral-small-4-', 'ilaas:mistral-small-4'), _MISTRAL_24,
     "Mistral AI, carte mistralai/Mistral-Small-4-119B-2603 (`language:`, lue le 2026-12-23) — "
     "le texte cite aussi le néerlandais, absent de la liste"),
    (('huggingface:qwen/qwen3.5-', 'ollama:qwen3.5:'), ['*'],
     "Qwen, carte Qwen/Qwen3.5-4B (lue le 2026-12-23) : « Expanded support to 201 languages and "
     "dialects » — aucune liste"),
    (('huggingface:qwen/qwen3-embedding-', 'ollama:qwen3-embedding:'), ['*'],
     "Qwen, carte Qwen/Qwen3-Embedding-4B (lue le 2026-12-23) : « Supported Languages: 100+ "
     "Languages »"),
    (('huggingface:zai-org/glm-ocr', 'ollama:glm-ocr:'), ['zh', 'en', 'fr', 'es', 'ru', 'de', 'ja', 'ko'],
     "Z.ai, carte zai-org/GLM-OCR (`language:`, lue le 2026-12-23) — servi par Ollama sans dépôt nommé"),
    (('huggingface:qwen/qwen3-tts-',), ['zh', 'en', 'ja', 'ko', 'de', 'fr', 'ru', 'pt', 'es', 'it'],
     "Qwen, carte Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice (lue le 2026-12-23) : « Qwen3-TTS covers 10 "
     "major languages (Chinese, English, Japanese, Korean, German, French, Russian, Portuguese, "
     "Spanish, and Italian) »"),
    (('huggingface:stable-diffusion-v1-5/stable-diffusion-v1-5', 'huggingface:runwayml/stable-diffusion-v1-5'),
     ['en'],
     "Carte stable-diffusion-v1-5 (lue le 2026-12-23) : « Language(s): English » — « trained mainly "
     "with English captions »"),
)


def published_languages(model_key: str, platform_ref: str = '') -> list:
    """Les langues que l'éditeur de la famille du modèle PUBLIE (`PUBLISHED_LANGUAGES`), `[]` hors de
    toute famille déclarée. Désignée par la clé de catalogue ou par le dépôt (`platform_ref`)."""
    names = [str(v).strip().lower() for v in (model_key, platform_ref) if v]
    for prefixes, languages, _source in PUBLISHED_LANGUAGES:
        if any(name.startswith(prefix) for name in names for prefix in prefixes):
            return list(languages)
    return []


#: Étiquette que le Hub pose sur un dépôt dont la carte déclare `base_model` avec la relation
#: `quantized` : `base_model:quantized:<org/nom>`.
_QUANTIZED_TAG = 'base_model:quantized:'


def quantized_base_identity(tags, repo_id: str = '') -> dict:
    """`{base_model, base_model_relation: 'quantized'}` quand le dépôt se DÉCLARE la quantification
    d'UN modèle (étiquette `base_model:quantized:<dépôt>` du Hub), `{}` sinon.

    POURQUOI (2026-10-29, question de Fabien : « olm-ocr n'est jamais prévu ») : un GGUF EST son
    modèle d'origine, et c'est par lui que le banc l'apparie (`AIModel.quantized_base`,
    `benchmark_sync._local_repos`). Ce lien n'était posé que si l'installation le recevait de la
    prospection (`identity_for_spec`, descripteur `base_model`) : chandra-ocr-2 en Q6_K, entré
    autrement, restait SANS note alors que sa carte nomme `datalab-to/chandra-ocr-2` (85,8 sur
    olmOCR-Bench) — et le tirage ne le comparait à rien. La relation `quantized` SEULE : une LoRA ou
    un affinage déclarent aussi un `base_model`, qui n'est pas ce qu'ils SONT. Plusieurs bases
    déclarées : aucune n'est choisie.

    ⚠ L'étiquette du Hub se TROMPE parfois (relevé au passage à blanc du 2026-10-29) : il déduit
    `quantized` des fichiers du dépôt, et nomme alors le socle d'un AFFINAGE — `Qwen3-Embedding-4B-GGUF`
    « quantification » de `Qwen3-4B-Base`, `Ministral-3-8B-Instruct` de la version `Base`. Un tel lien
    donnerait la note du socle. La base n'est donc retenue que si le dépôt porte son NOM COMPLET :
    le filtre strict des variantes de la prospection (`prospector.names_the_same_model`)."""
    from .prospector import names_the_same_model
    bases = {str(t)[len(_QUANTIZED_TAG):].strip() for t in tags or ()
             if str(t).startswith(_QUANTIZED_TAG)}
    bases.discard('')
    if len(bases) != 1:
        return {}
    base = bases.pop()
    if base.lower() == (repo_id or '').lower() or not names_the_same_model(base, repo_id):
        return {}
    from wama.model_manager.models import BASE_RELATION_QUANTIZED
    return {'base_model': base, 'base_model_relation': BASE_RELATION_QUANTIZED}


#: Identifiant arXiv (forme moderne `AAMM.NNNNN`, version facultative) — ce que le Hub écrit dans
#: les étiquettes `arxiv:<id>` d'un dépôt.
_ARXIV_ID = re.compile(r'^\d{4}\.\d{4,5}(v\d+)?$')


def arxiv_ids(tags) -> list:
    """Les identifiants arXiv qu'une carte Hugging Face rattache au modèle, dans son ordre.

    Le Hub pose une étiquette `arxiv:<id>` pour chaque article cité par la carte : c'est la
    déclaration de l'AUTEUR (mesuré le 2026-10-10 : LightOnOCR-3 en porte 2, DeepSeek-OCR-2 2,
    Falcon-OCR 1). Rien n'est cherché ailleurs, rien n'est déduit d'un nom.
    """
    out = []
    for tag in tags or ():
        tag = str(tag)
        if tag.startswith('arxiv:'):
            ident = tag[len('arxiv:'):].strip()
            if _ARXIV_ID.match(ident) and ident not in out:
                out.append(ident)
    return out


def ollama_identity(name: str) -> Optional[dict]:
    """
    Identité d'un modèle Ollama. La plateforme n'expose ni licence ni auteur exploitables par
    l'API locale : on ne pose que ce qui est vrai — l'identité de plateforme.
    """
    family = (name or '').split(':', 1)[0].strip()
    if not family:
        return None
    return {'platform_ref': f"ollama:{family}"}


def cloud_identity(item: dict) -> Optional[dict]:
    """Identité d'un modèle DISTANT : le dépôt HuggingFace que le fournisseur sert, quand il le
    nomme (alias `org/nom` chez Albert) — même forme que `huggingface_identity`, sans requête.
    None quand aucun dépôt n'est nommé (Anthropic). C'est ce `platform_ref` qui relie
    `albert:bge-m3` à `ollama:bge-m3` ou à un snapshot local du même modèle.
    """
    repo_id = next((str(a) for a in ((item or {}).get('aliases') or []) if '/' in str(a)), '')
    if not repo_id:
        return None
    return {'platform_ref': hf_platform_ref(repo_id)}


def identity_for_spec(spec: dict) -> Optional[dict]:
    """Identité déductible du descripteur d'installation (`install_from_spec`)."""
    spec = spec or {}
    kind, ref = spec.get('kind'), (spec.get('ref') or '').strip()
    if not ref:
        return None
    if kind == 'hf':
        return huggingface_identity(ref)
    if kind == 'ollama':
        if ref.lower().startswith('hf.co/'):
            # Un GGUF du Hub tiré par Ollama (`spec_for_choice`, 2026-10-10) : il VIENT du dépôt
            # GGUF (`platform_ref`) et il EST, quantifié, le modèle canonique du candidat
            # (`base_model`, porté par le descripteur, relation `quantized` — le vocabulaire de la
            # carte du Hub) — c'est par lui que le banc l'apparie, en borne haute comme tout GGUF
            # (`benchmark_sync`, garde « local souvent Q4 »). Jusqu'au 2026-10-27 ce second fait
            # vivait dans `hf_id`, que `platform_ref` répétait partout ailleurs.
            repo = ref[len('hf.co/'):].split(':', 1)[0]
            from wama.model_manager.models import BASE_RELATION_QUANTIZED
            base = (spec.get('base_model') or '').strip()
            return {'platform_ref': hf_platform_ref(repo),
                    **({'base_model': base, 'base_model_relation': BASE_RELATION_QUANTIZED}
                       if base and base.lower() != repo.lower() else {})}
        return ollama_identity(ref)
    if kind == 'yolo':
        # Poids officiels ultralytics : le dépôt est connu (c'est l'URL que `pull_yolo_weights`
        # construit), et la licence sera lue DANS le fichier par `weights_metadata` — on ne la
        # code pas en dur ici.
        return {'platform_ref': 'github:ultralytics/assets'}
    if kind == 'github':
        # La VERSION est le modèle (pilote `github`, 2026-10-07) : `platform_ref` désigne sa page,
        # que la fiche déclarée de la plateforme (`external_sources`, source `github`) rend telle
        # quelle.
        # La licence vient du spec quand la prospection l'a relevée sur la version — jamais
        # supposée ici.
        from wama.common.external_sources import github_platform_ref, github_release_of
        platform_ref = github_platform_ref(ref)
        if not platform_ref:
            return None
        # L'éditeur est le propriétaire du dépôt qui publie la version — le pendant du slug
        # d'organisation qu'une carte HF rend (`set_identity` ne l'écrit que sur un vide).
        identity = {'platform_ref': platform_ref,
                    'author': github_release_of(ref)[0].partition('/')[0]}
        if spec.get('license'):
            identity['license'] = spec['license']
        return identity
    if kind == 'files':
        # Les fichiers qu'une app déclare (pilote `files`, 2026-10-11) : l'identité du MODÈLE est
        # celle que sa découverte pose (dépôt, moteur) ; la provenance de chaque FICHIER voyage
        # avec lui (`extra_info['declared_files']`, résultat de l'installation). On n'en déduit
        # rien ici : l'origine d'un fichier peut être un miroir, et un miroir n'est pas un auteur.
        return None
    return None


def set_identity(model_key: str, identity: dict, *, capabilities: dict = None,
                   engine: str = None, composition: dict = None, apply: bool = True,
                   export: bool = True) -> dict:
    """
    Pose l'identité — et les capacités DÉCLARÉES — sur un modèle DU CATALOGUE, en passant
    par son manifeste.

    `capabilities` : clés déclarées par l'amont (la tâche du spec d'installation, les
    modalités et entrées qu'elle implique, les langues de la carte). Même règle que
    l'identité : elles COMPLÈTENT le manifeste extrait, elles n'écrasent jamais une clé déjà
    établie. Jusqu'au 2026-09-18 la tâche était écrite directement en base APRÈS l'export
    (`record_after_install`) : le manifeste du corpus naissait sans tâche, et la porte des
    capacités se refermait derrière elle.
    `engine` : le moteur déclaré par la carte (`library_name` reconnu par un backend), posé
    dans `composition.runtime.engine` seulement s'il n'y en a pas — c'est ce que
    `plan_model_integration` réclamait à la main (« aucun moteur déclaré »).
    `composition` : l'anatomie JUGÉE en amont (le `spec.composition` d'un candidat semé par le
    scout). Même règle : `components` et `runtime.engine` ne comblent qu'un vide.

    Retourne un compte rendu : `{model, applied, posed, projected, corpus, error?}` (clés
    passées en anglais le 2026-09-19).
    Ne lève pas — une provenance manquée ne doit pas faire échouer une installation réussie.
    """
    # API PUBLIQUE de la couche manifeste (`ingest`), pas le builtin du kind : c'est elle qui
    # porte le contrat extract → validate → write_back, et qui dispatche par kind.
    from wama.common.manifests.ingest import extract, validate, write_back

    capabilities = dict(capabilities or {})
    composition = dict(composition or {})
    if not identity and not capabilities and not engine and not composition:
        return {'model': model_key, 'applied': False, 'error': 'aucune identité à poser'}
    identity = identity or {}

    try:
        manifest = extract('model', model_key)
    except Exception as e:
        return {'model': model_key, 'applied': False,
                'error': f"extraction impossible : {type(e).__name__}: {e}"}
    if not manifest:
        return {'model': model_key, 'applied': False,
                'error': "aucun AIModel de cette clé — lancer sync_models d'abord"}

    # Superposition : l'identité de l'éditeur COMPLÈTE l'extraction, elle ne l'écrase pas quand
    # elle n'a rien à dire (une valeur vide ne doit pas effacer une valeur déjà établie).
    # `author` va plus loin : il ne s'écrase JAMAIS — la carte HF rend un slug d'organisation
    # (parfois l'org miroir), toujours plus pauvre qu'un auteur curé. Il ne fait que remplir
    # un champ vide (défaut vécu le 2026-08-27 : 6 auteurs curés écrasés par un backfill).
    ident = manifest.setdefault('body', {}).setdefault('identity', {})
    posed = []
    for field in ('license', 'author', 'platform_ref', 'base_model', 'base_model_relation'):
        value = (identity.get(field) or '').strip()
        if field == 'author' and ident.get('author'):
            continue
        # `other` n'est pas un fait : c'est le placeholder du Hub pour « licence maison ». Une
        # qualification déjà posée (cpml-1.0, hunyuan-community…) est plus précise — règle de
        # `backfill_platform_refs`, apprise le 2026-08-12, qui vaut pour toute pose (2026-10-22).
        if field == 'license' and value == 'other' and ident.get('license') not in (None, '', 'other'):
            continue
        # Une licence COMPOSÉE déjà posée (2026-11-05, `apache-2.0 AND mit` : les poids d'OpenAI,
        # la conversion de Systran) qui CONTIENT celle de la carte est plus précise qu'elle — la
        # carte du dépôt converti ne dit que sa part (`mit`). Même règle que `other`.
        if field == 'license' and value and _within_expression(value, ident.get('license')):
            continue
        if value and ident.get(field) != value:
            ident[field] = value
            posed.append(field)
    # Régime d'ACCÈS au dépôt (2026-10-22) : `huggingface_identity` le lit dans la même requête,
    # mais rien ne le recopiait — une installation par la route le PERDAIT, et seule la passe
    # `backfill_platform_refs --licenses` l'écrivait, en base. C'est l'état courant du dépôt amont :
    # il se pose dès qu'il est connu, jamais un vide (« inconnu » ≠ « libre »).
    from wama.model_manager.models import AIModel
    gated = identity.get('gated')
    if gated in (AIModel.GATED_LIBRE, AIModel.GATED_AUTO, AIModel.GATED_MANUEL) \
            and ident.get('gated') != gated:
        ident['gated'] = gated
        posed.append('gated')
    # Publications de la carte (2026-10-10) : même règle que la licence — l'éditeur fait foi
    # quand il dit quelque chose, une liste vide n'efface rien.
    publications = [str(p) for p in (identity.get('publications') or []) if p]
    if publications and ident.get('publications') != publications:
        ident['publications'] = publications
        posed.append('publications')
    # Capacités déclarées : on ne comble qu'un VIDE (une tâche établie par la découverte, ou
    # par un manifeste antérieur, prime sur celle du spec — règle inchangée depuis le 02/09).
    caps = manifest['body'].setdefault('capabilities', {})
    for key, value in capabilities.items():
        if value not in (None, '', [], {}) and not caps.get(key):
            caps[key] = value
            posed.append(f'capabilities.{key}')
    # Anatomie JUGÉE en amont (2026-09-29) : le scout la déclare sur le candidat, l'installation
    # s'en servait pour tirer les bons fichiers (`allow_patterns`)… puis la PERDAIT — elle
    # n'atteignait ni `AIModel.composition` ni le corpus. Même règle que le reste : un vide.
    engine = engine or (composition.get('runtime') or {}).get('engine')
    if composition.get('components'):
        current = manifest['body'].get('composition') or {}
        if not current.get('components'):
            manifest['body']['composition'] = {**current, 'components': composition['components']}
            posed.append('composition.components')

    # Moteur déclaré : même règle, on ne comble qu'un vide (le manifeste d'un modèle composé,
    # ou la déclaration d'une app, priment sur ce que la carte laisse deviner).
    if engine:
        composition = manifest['body'].setdefault('composition', {}) or {}
        manifest['body']['composition'] = composition
        runtime = composition.setdefault('runtime', {})
        if not runtime.get('engine'):
            runtime['engine'] = engine
            posed.append('composition.runtime.engine')

    # On VALIDE avant de projeter : un `platform_ref` mal formé ou une plateforme inconnue est
    # refusé par le kind (`validate_model_body`), et il vaut mieux le voir ici qu'écrire une
    # identité que le corpus rejettera ensuite.
    errors = validate(manifest)
    if errors:
        return {'model': model_key, 'applied': False,
                'error': f"manifeste invalide : {'; '.join(errors[:3])}"}

    try:
        plan = write_back(manifest, apply=apply)
    except Exception as e:
        return {'model': model_key, 'applied': False,
                'error': f"projection impossible : {type(e).__name__}: {e}"}
    # Le refus de la garde des pertes (`ingest.write_back`) : rien n'a été écrit, rien ne s'exporte.
    if isinstance(plan, dict) and plan.get('losses'):
        return {'model': model_key, 'applied': False, 'error': plan.get('error'),
                'losses': plan['losses']}

    corpus = None
    if apply and export:
        try:
            # La porte commune du corpus (`common/manifests/corpus.py`) : la commande d'export,
            # que le runner de tests coupe.
            from wama.common.manifests.corpus import follow
            corpus = follow(model_key, kind='model')
        except Exception as e:
            corpus = f"échec : {type(e).__name__}: {e}"

    return {'model': model_key, 'applied': bool(apply), 'posed': posed,
            'projected': plan, 'corpus': corpus}


def _within_expression(license_id: str, expression) -> bool:
    """`license_id` est-il un TERME de l'expression composée `expression` ? (`license_terms`)"""
    from wama.common.services.license_audit import license_terms, normaliser_licence
    operator, terms = license_terms(expression)
    return bool(operator) and normaliser_licence(license_id) in terms


def _card_engine(model_key: str, engine, task: str = ''):
    """Le moteur que la carte déclare, sauf si le snapshot installé de la ligne le réfute
    (`model_registry.refuted_engine` — la même lecture que la dérivation de la synchro)."""
    if not engine:
        return engine
    from wama.model_manager.models import AIModel
    from .model_registry import refuted_engine
    row = AIModel.objects.filter(model_key=model_key).only('local_path', 'extra_info').first()
    path = row and (row.local_path or (row.extra_info or {}).get('path'))
    reason = refuted_engine(path, model_key, engine, task)
    if reason:
        logger.info("[provenance] %s : moteur de la carte « %s » non posé — %s",
                    model_key, engine, reason)
        return None
    return engine


def _give_to_author(keys, owner) -> list:
    """Les lignes `keys` encore SYSTÈME passent à `owner`, privées (`ROADMAP §29` étape 3).
    Une ligne qui a déjà un auteur ne change pas de main. Rend les clés données."""
    from wama.common.models import ScopedVisibility
    from wama.model_manager.models import AIModel
    rows = AIModel.objects.filter(model_key__in=list(keys), owner__isnull=True)
    given = sorted(rows.values_list('model_key', flat=True))
    rows.update(owner=owner, visibility=ScopedVisibility.VIS_PRIVATE)
    return given


def record_after_install(spec: dict, appeared_keys, owner=None) -> dict:
    """
    Après installation + sync : pose l'identité sur les modèles qui viennent d'APPARAÎTRE.

    `cles_apparues` vient de `SyncResult.added_keys` — c'est le sync qui sait ce qu'il a créé.
    La clé d'un modèle est FABRIQUÉE par la découverte (`{source}:{…}`) à partir de ce qu'elle
    trouve sur le disque : elle n'est pas prévisible depuis le descripteur d'installation, et
    la re-dériver par une photo avant/après serait à la fois redondant et sujet aux courses.

    Repli quand rien n'apparaît (réinstallation, ou modèle déjà catalogué) : on vise la ligne
    qui porte déjà cette identité de plateforme, pour que relancer l'installation reste utile.

    `owner` (2026-10-18, `ROADMAP §29` étape 3) : l'auteur des lignes APPARUES — jamais d'une ligne
    du repli, qui existait avant ce geste (un système réinstallé reste système). Posé AVANT
    l'identité : `set_identity` réexporte au corpus versionné, qui n'admet que le système
    (`manifest_export`) ; un modèle privé n'y entre donc pas, même un instant.
    """
    from wama.model_manager.models import AIModel

    from .model_installer import restore_withdrawn

    appeared = sorted(appeared_keys or ())
    identity = identity_for_spec(spec)
    if not identity and spec.get('kind') == 'hf' and (spec.get('ref') or '').strip():
        identity = installed_card_identity(spec['ref'].strip())
    if not identity:
        given = _give_to_author(appeared, owner) if owner is not None else []
        restore_withdrawn(appeared)
        return {'identity': None, 'models': [], **({'owner': given} if given else {}),
                'note': f"aucune identité déductible pour kind={spec.get('kind')!r}"}

    targets = sorted(appeared_keys or ())
    if not targets:
        # ⚠ `is_proposed=False` OBLIGATOIRE (2026-08-31) : pendant `install_candidate`, la ligne
        # CANDIDATE existe encore (elle n'est supprimée qu'après) et porte le même platform_ref —
        # sans ce filtre, l'identité se posait aussi sur elle et son manifeste partait au corpus,
        # orphelin dès la suppression du candidat (2 fichiers `proposed__*` constatés).
        ref = identity.get('platform_ref') or ''
        targets = sorted(AIModel.objects.filter(platform_ref=ref, is_proposed=False)
                        .values_list('model_key', flat=True)) if ref else []

    # ⚠ GARDE DE CONCORDANCE (2026-08-31) : `added_keys` liste ce que LE SYNC vient de créer —
    # pas ce que CETTE installation a installé. Trois installs HF concurrentes l'ont prouvé :
    # la première finie (Kokoro-ONNX) a synchronisé pendant que les deux autres téléchargeaient,
    # son sync a découvert LEURS snapshots partiels (added_keys = les 3), et elle a posé SON
    # identité sur les trois lignes — corpus avec dépôt/author croisés. On ne pose l'identité
    # que sur une ligne qui la revendique déjà (`platform_ref` posé par la découverte) ou qui
    # n'en a pas.
    expected_ref = (identity.get('platform_ref') or '').lower()
    if expected_ref:
        discarded = [c for c in targets
                    if (AIModel.objects.filter(model_key=c)
                        .values_list('platform_ref', flat=True).first() or '').lower()
                    not in ('', expected_ref)]
        if discarded:
            logger.info("[provenance] %d ligne(s) écartée(s) (dépôt étranger — install "
                        "concurrente probable) : %s", len(discarded), discarded)
            targets = [c for c in targets if c not in discarded]

    # L'AUTEUR, après la garde de concordance (une ligne d'une installation concurrente ne lui
    # revient pas) et avant l'identité, donc avant l'export au corpus.
    given = (_give_to_author([c for c in targets if c in appeared], owner)
             if owner is not None else [])
    # Une ligne que sa désinstallation avait RETIRÉE DES CHOIX y revient : on vient de la
    # réinstaller (2026-10-29). Après la garde de concordance : une installation concurrente ne
    # rend pas aux choix la ligne d'une autre.
    restore_withdrawn(targets)

    # La TÂCHE du candidat (2026-09-02). Le balayage générique d'un snapshot HF catalogue un
    # modèle sans savoir ce qu'il FAIT : `table-transformer-detection` est arrivé installé
    # avec `task=None` alors que son candidat portait `detect` — donc hors de toute sélection
    # par tâche et de tout banc. Le spec la porte (`spec.task`) ; elle entre dans le MANIFESTE
    # avec l'identité (2026-09-18), donc AVANT la projection et l'export au corpus — et jamais
    # par-dessus une tâche déjà établie (`set_identity` ne comble qu'un vide).
    # Et ce que la tâche IMPLIQUE (modalités, entrées — `TASK_DEFAULT_INPUTS`, 2026-09-19) :
    # sans cela un modèle installé sans app restait invisible de l'appariement entrée ↔ modèle.
    # Même règle : on ne comble qu'un vide.
    # Et ce que la CARTE déclare (2026-09-19, `huggingface_identity` → `declared`) : tâche
    # quand le spec n'en porte pas, langues, moteur. La tâche du spec (candidat jugé) prime.
    # Par la règle commune (`capabilities_for_task`, 2026-12-18) : la carte d'un modèle de
    # conversation qui VOIT (`image-text-to-text`) porte `vision` ; les entrées de sa tâche
    # écrasaient son image, et ses tâches ouvertes restaient sans la modalité qui les fonde.
    # Écrite dans NOTRE vocabulaire (2026-12-30) : sous son nom du Hub, aucun contrat de tâche ne la connaît,
    # et la route disait d'un modèle sans backend que rien ne restait à faire.
    from wama.model_manager.models import canonical_task, capabilities_for_task
    card = identity.pop('declared', None) or {}
    task = canonical_task((spec.get('task') or '').strip()
                          or (card.get('capabilities') or {}).get('task') or '')
    declared = capabilities_for_task(dict(card.get('capabilities') or {}), task)
    # Les capacités JUGÉES sur le candidat (2026-10-06, Swin2SR : `scale: 4` perdu à
    # l'installation) priment sur la carte et sur les défauts de la tâche — la tâche du spec,
    # elle, reste celle qui vient d'être posée.
    declared.update({k: v for k, v in (spec.get('capabilities') or {}).items() if k != 'task'})
    # Les langues d'une carte MUETTE (2026-12-23) : celles de son unique modèle de base, sinon celles
    # que l'éditeur de sa famille publie — la même lecture que pour un dépôt servi ailleurs
    # (`identity_languages`).
    if not declared.get('languages') and identity.get('platform_ref'):
        from wama.common import external_sources
        repo = (external_sources.hf_repo(identity.get('platform_ref')) or '').lower()
        languages = identity_languages({**identity, 'declared': card}, _seen=(repo,))
        if languages:
            declared['languages'] = languages
    # Le moteur de la carte ne vaut qu'à défaut de celui qu'un rôle a JUGÉ sur le candidat — et
    # jamais quand le snapshot installé le RÉFUTE (2026-11-06, `refuted_engine`) : `library_name:
    # transformers` d'ACE-Step, code distant qu'aucun backend `transformers` ne sert.
    judged = spec.get('composition') or {}
    posed = [set_identity(c, identity, capabilities=declared,
                          engine=(judged.get('runtime') or {}).get('engine')
                          or _card_engine(c, card.get('engine'), task),
                          composition=judged)
             for c in targets]
    return {'identity': identity, 'models': posed, **({'task': task} if task else {}),
            **({'owner': given} if given else {})}
