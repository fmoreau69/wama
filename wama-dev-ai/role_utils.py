"""
Briques COMMUNES des pilotes de rôle (librarian, scout, integrator) — extraites de
run_librarian.py le 2026-08-27 au moment d'écrire les deux rôles frères (zéro duplication,
même règle que wama/common/ côté produit).

Tout est BORNÉ (leçons wama-dev-ai) : un appel Ollama one-shot, sorties dans outputs/ avec
PENDING_HUMAN_VALIDATION, jamais d'auto-application.
"""
import argparse
import copy
import json
import os
import re
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUTS = Path(__file__).resolve().parent / 'outputs'
PROMPTS = Path(__file__).resolve().parent / 'prompts'

# Ollama SANS proxy (le proxy UGE avalerait 172.x) : c'est la brique commune qui l'assure
# (`llm_utils.ollama_chat`, `trust_env=False`) depuis que `call_ollama` passe par elle
# (2026-10-20) ; le web, lui, garde le proxy de l'environnement.


def ollama_host():
    """Adresse d'Ollama — DÉLÈGUE à la brique commune (2026-09-07).

    Ce fichier en portait une copie. Elle n'était pas « une variante » : la brique commune
    `common/utils/ollama_host.py` a justement été EXTRAITE de `run_librarian.py` le
    2026-08-02 comme « seule implémentation correcte du repo » — et sa source ne l'a jamais
    adoptée. *Une brique qu'on extrait sans que son origine l'adopte laisse deux vérités
    derrière elle.*

    Les deux résolvaient la même adresse aujourd'hui (mesuré : `http://172.21.96.1:11434`
    des deux côtés), mais la copie était en retard sur TROIS points, tous latents :
      • elle lisait `os.environ` BRUT au lieu du registre `external_sources` — le jour où
        l'adresse est posée par réglage Django et non par l'environnement, elle vise encore
        la boucle locale, avec le symptôme trompeur que la brique commune documente
        (« Ollama ne répond pas » alors qu'il tourne) ;
      • son `subprocess` n'avait AUCUN timeout — un `ip route` qui pend gèle le rôle ;
      • passerelle introuvable = retour silencieux sur la boucle locale, sans avertissement.

    Import PARESSEUX : `role_utils` reste importable sans Django, et Django n'est exigé qu'à
    l'appel — les 5 rôles font tous `django.setup()` avant d'importer ce module (vérifié).
    Pas de repli « si Django manque » : ce serait exactement le second chemin qu'on retire.
    """
    from wama.common.utils.ollama_host import ollama_base
    return ollama_base()


def model_vocabularies() -> str:
    """Vocabulaires FERMÉS d'un manifeste `model`, SERVIS par le code (l'agent choisit dedans,
    il n'invente pas) — accesseur UNIQUE des rôles qui écrivent un manifeste `model`.

    Vivait dans `run_model_manifest.py` (`vocabulaires`). Remonté ici le 2026-09-30 : le rôle
    frère `scout` écrit le MÊME manifeste et ne recevait AUCUN de ces vocabulaires. Vécu au
    1er passage réel des avatars (qwen3.8, LongCat-Video-Avatar-1.5) : `inputs_required
    ['audio']`, `inputs_optional ['image']` — manifeste invalide, exactement le défaut que
    `5331eaea` avait corrigé pour le seul rôle `model`. *Une garde se pose avec ses jumeaux.*

    Import PARESSEUX, comme `ollama_host` : Django n'est exigé qu'à l'appel.
    """
    from wama.common.backends.manager import known_engines
    from wama.common.utils.app_modes import INPUT_TYPES
    from wama.common.utils.model_capabilities import CANONICAL_CAPABILITIES, LANGUAGE_CAPABILITIES
    from wama.model_manager.models import ModelSource, ModelTask, ModelType

    engines = sorted(known_engines())
    return (
        f"capabilities.task — valeurs autorisées : {', '.join(sorted(ModelTask.values))}\n"
        # Servi depuis le 2026-09-29 : sans lui, gpt-oss-120b a déclaré `seed, steps, cfg`
        # (des réglages) comme entrées d'un modèle texte→image.
        f"capabilities.inputs_required / inputs_optional — ids d'ENTRÉES (données fournies, "
        f"jamais des réglages) : {', '.join(sorted(INPUT_TYPES))}\n"
        f"identity.model_type — valeurs autorisées : {', '.join(sorted(ModelType.values))}\n"
        f"identity.source — valeurs autorisées : {', '.join(sorted(ModelSource.values))}\n"
        f"clés canoniques de `capabilities` : {', '.join(sorted(CANONICAL_CAPABILITIES))}\n"
        # Servi depuis le 2026-11-06 : sans lui, le rôle a écrit `["50+ languages"]` (ACE-Step).
        f"capabilities.{' / '.join(LANGUAGE_CAPABILITIES)} — codes de langue ISO 639 "
        f"(« fr », « yue », « zh-cn ») ou ['*'] (toutes langues) ; omettre si la fiche n'en "
        f"déclare aucun\n"
        f"composition.runtime.engine — moteurs DÉJÀ SERVIS par un backend : "
        f"{', '.join(engines) or '(aucun)'}\n"
    )


def diffusers_class_known(class_name) -> bool:
    """Vrai si `class_name` est exporté par le `diffusers` d'un ENVIRONNEMENT D'EXÉCUTION — la même
    lecture que la preuve de `transformers` (`library_index.class_environments`, 2026-12-07) : un
    environnement dont le diffusers porte la classe exécute le modèle.

    `dir()` d'un module paresseux (`_LazyModule`) liste ses noms SANS importer les sous-modules :
    `hasattr` les importerait (mesuré : TensorFlow et xformers chargés, plusieurs minutes).
    """
    from wama.common.services.library_index import class_environments
    return bool(class_name) and bool(class_environments('diffusers', [str(class_name)]))


def diffusers_pipeline_class(repo_id):
    """(`_class_name` de l'index de pipeline racine, ou None ; raison lisible) — fait MÉCANIQUE.
    Les index sont ceux de la pesée et de l'anatomie, lues dans les fichiers de la SOURCE
    (`model_installer.DIFFUSERS_PIPELINE_INDEXES` : `model_index.json`, puis
    `modular_model_index.json` d'un pipeline MODULAIRE — 2026-11-12, `flux-3-image-klein` ne porte
    que le second). La preuve reste celle du moteur INSTALLÉ (`diffusers_class_known`) : une classe
    que ce diffusers ne connaît pas retire le moteur, et le modèle reste grisé jusqu'à son
    intégration."""
    import json as _json
    from huggingface_hub import hf_hub_download
    from wama.model_manager.services.model_installer import DIFFUSERS_PIPELINE_INDEXES
    for index in DIFFUSERS_PIPELINE_INDEXES:
        try:
            path = hf_hub_download(repo_id, index)
        except Exception:
            continue
        with open(path, encoding='utf-8') as f:
            class_name = (_json.load(f) or {}).get('_class_name')
        if not class_name:
            return None, f"{index} sans _class_name"
        return class_name, f"{index} nomme {class_name!r}"
    return None, f"aucun index de pipeline à la racine du dépôt ({', '.join(DIFFUSERS_PIPELINE_INDEXES)})"


def transformers_class_known(class_name) -> bool:
    """Vrai si `class_name` est exporté par le `transformers` INSTALLÉ — la lecture de la
    découverte (`model_registry.transformers_class_known`), qui dérive le moteur d'un snapshot par
    la même preuve (2026-11-17) : un seul « transformers l'exécute-t-il ? » pour les deux."""
    from wama.model_manager.services.model_registry import transformers_class_known as known
    return known(class_name)


def transformers_architectures(repo_id):
    """(`architectures` du `config.json` racine, ou [] ; raison lisible) — fait MÉCANIQUE.

    `auto_map` y est signalé : un modèle à code DISTANT ne s'exécute pas par les classes de
    `transformers`, mais par le moteur `transformers-remote-code`."""
    import json as _json
    from huggingface_hub import hf_hub_download
    try:
        path = hf_hub_download(repo_id, 'config.json')
    except Exception:
        return [], "aucun config.json à la racine du dépôt"
    with open(path, encoding='utf-8') as f:
        config = _json.load(f) or {}
    architectures = [a for a in (config.get('architectures') or []) if a]
    if not architectures:
        return [], "config.json sans architectures"
    reason = f"config.json nomme {architectures}"
    if config.get('auto_map'):
        reason += f" ({REMOTE_CODE_MARK})"
    return architectures, reason


#: Marque, dans la raison de `transformers_architectures`, d'un dépôt qui déclare son code.
REMOTE_CODE_MARK = 'code DISTANT déclaré par auto_map'
#: Le moteur d'un modèle dont `transformers` exécute le code EMBARQUÉ (`trust_remote_code`).
REMOTE_CODE_ENGINE = 'transformers-remote-code'


#: Moteurs dont le dépôt PROUVE l'exécutabilité : lecteur du fait, test contre la lib installée,
#: libellé de l'échec. Un moteur absent de cette table n'est pas jugé ici — le fait manque.
ENGINE_PROOFS = {
    'diffusers': (diffusers_pipeline_class, diffusers_class_known, 'classe inconnue de diffusers'),
    'transformers': (transformers_architectures, transformers_class_known,
                     'aucune de ces classes dans le transformers installé'),
}


def repo_files(repo_id) -> list:
    """Chemins des fichiers du dépôt HF ([] s'il est illisible — réseau, dépôt restreint)."""
    try:
        from huggingface_hub import HfApi
        return list(HfApi().list_repo_files(repo_id))
    except Exception:
        return []


def signal_weight_formats(repo_id, concerns, lister=repo_files):
    """Signale les FORMATS de poids du dépôt quand il en porte plusieurs.

    Vécu le 2026-09-30 (LinTO FastConformer) : le rôle a proposé `transformers` sur la foi d'un
    `config.json`, alors que le `.nemo` du MÊME dépôt s'exécute par NeMo. Le rôle ne voyait pas
    l'alternative ; le validateur humain non plus. Les extensions sont celles que la prospection
    reconnaît déjà comme des poids (`prospector._WEIGHT_EXTS`) — aucune liste de plus."""
    from wama.model_manager.services.prospector import _WEIGHT_EXTS
    by_ext = {}
    for path in lister(repo_id):
        ext = next((e for e in _WEIGHT_EXTS if path.lower().endswith(e)), None)
        if ext:
            by_ext.setdefault(ext, []).append(path)
    if len(by_ext) > 1:
        detail = ' ; '.join(f"{ext} ({', '.join(sorted(paths)[:2])}"
                            f"{', …' if len(paths) > 2 else ''})"
                            for ext, paths in sorted(by_ext.items()))
        concerns.append(f"le dépôt porte PLUSIEURS formats de poids — {detail} : le moteur doit "
                        f"être celui du format retenu")
    return by_ext


def drop_retired_identity(manifest):
    """Retire du manifeste d'un rôle les champs d'identité que le formalisme a retirés
    (`builtin.model.RETIRED_IDENTITY_FIELDS`, que le validateur du kind refuse) — fait mécanique :
    l'identité est imposée, un reste d'ancien exemple n'y entre pas."""
    from wama.common.manifests.builtin.model import RETIRED_IDENTITY_FIELDS
    identity = (manifest.get('body') or {}).get('identity')
    if isinstance(identity, dict):
        for field in RETIRED_IDENTITY_FIELDS:
            identity.pop(field, None)
    return manifest


def enforce_identity(manifest, key, repo_id, concerns, platform_ref=None):
    """La clé et l'identité du manifeste sont celles du modèle DEMANDÉ — jamais celles que le LLM
    a écrites.

    Vécu le 2026-10-01 (gpt-oss-120b sur Albert, `--catalog huggingface:kyutai/stt-1b-en_fr-trfs`) :
    le LLM a rendu la clé `huggingface:kyutai/stt-2.6b-en`, un AUTRE modèle, non installé. Le
    manifeste était « VALIDE », et le contrôle du moteur a lu le `config.json` de ce modèle-là :
    il a RETIRÉ `transformers`, alors que le vrai `config.json` nomme une classe que le
    transformers installé possède. *Une identité fausse fausse tous les faits mécaniques qui en
    dépendent.* Elle est donc imposée, et la correction est DITE : le reste du manifeste a pu
    décrire l'autre modèle, il est à relire."""
    body = manifest.setdefault('body', {})
    identity = body.setdefault('identity', {})
    ref = platform_ref or key
    wrong = [f"{name} {value!r}" for name, value, expected in (
        ('clé', manifest.get('key'), key),
        ('platform_ref', identity.get('platform_ref'), ref)) if value and value != expected]
    manifest['key'] = key
    identity['platform_ref'] = ref
    # La PROVENANCE du manifeste suit la clé, comme dans tout le corpus (`AIModel:<clé>`, 576
    # manifestes sur 576 mesurés le 2026-12-15). Vécu ce jour-là (MossFormer2_SE_48K, gemma-4 sur
    # Albert) : clé et platform_ref corrigées, mais `source.ref` nommait encore l'autre dépôt.
    source = manifest.get('source') if isinstance(manifest.get('source'), dict) else {}
    if source.get('ref') and source['ref'] != f'AIModel:{key}':
        wrong.append(f"source {source['ref']!r}")
    manifest['source'] = {'type': 'extract', 'ref': f'AIModel:{key}'}
    drop_retired_identity(manifest)
    if wrong:
        # Le NOM suit l'identité fautive (« stt-2.6b-en » pour stt-1b-en_fr-trfs, même run) :
        # il redevient celui du dépôt demandé.
        manifest['name'] = repo_id.rsplit('/', 1)[-1]
        concerns.append(f"identité CORRIGÉE (fait mécanique) : le LLM avait écrit {', '.join(wrong)} "
                        f"pour {key!r} — le manifeste a pu décrire un autre modèle, à relire")
    return manifest


def card_languages(repo_id, snapshot=None) -> list:
    """Langues DÉCLARÉES par la fiche du modèle (en-tête YAML `language`) ; [] si la fiche n'en
    dit rien. Lue dans le snapshot installé, sinon sur le Hub. La traduction en vocabulaire WAMA
    (codes courts, `multilingual` → `['*']`) est celle de la prospection, `card_facts` : un
    manifeste porte les mêmes faits qu'un candidat prospecté."""
    from huggingface_hub.repocard import metadata_load
    from wama.model_manager.services.prospector import card_facts
    try:
        readme = Path(snapshot) / 'README.md' if snapshot else None
        if readme is None or not readme.is_file():
            from huggingface_hub import hf_hub_download
            readme = hf_hub_download(repo_id, 'README.md')
        meta = metadata_load(readme) or {}
    except Exception:
        return []
    return card_facts('', card_data=meta)['capabilities'].get('languages', [])


def enforce_language_facts(manifest, languages, concerns):
    """Les langues du modèle sont celles que sa FICHE déclare, pas celles que le LLM a lues ailleurs.

    Vécu le 2026-10-01 (Kyutai) : la fiche, partagée par deux modèles, décrit aussi un modèle
    anglais seul ; le LLM a écrit `['en']` pour un modèle `['en', 'fr']`. Au geste « Valider »,
    ce champ VIDE au catalogue aurait été comblé avec la valeur fausse."""
    if not languages:
        return manifest
    capabilities = manifest.setdefault('body', {}).setdefault('capabilities', {})
    current = capabilities.get('languages') or []
    if sorted(set(current)) != sorted(set(languages)):
        capabilities['languages'] = list(languages)
        concerns.append(f"langues {'CORRIGÉES' if current else 'POSÉES'} (fait mécanique, fiche du "
                        f"modèle) : {list(languages)}" + (f" au lieu de {current}" if current else ''))
    return manifest


def format_engines() -> dict:
    """Formats de poids qui PROUVENT un moteur — la table vit au substrat
    (`prospector.WEIGHT_FORMAT_ENGINES`), partagée avec la dérivation du balayage.
    Vécu le 2026-10-01 (LinTO FastConformer) : le dépôt porte un `.nemo`, le moteur `transformers`
    proposé est retiré à juste titre, mais AUCUN moteur n'était proposé alors que le backend NeMo
    existe. Le 2026-10-06 (Swin2SR) : le scout ne proposait aucun moteur pour un `.onnx`."""
    from wama.model_manager.services.prospector import WEIGHT_FORMAT_ENGINES
    return WEIGHT_FORMAT_ENGINES

#: Dossier où les exports ONNX d'Optimum / transformers.js rangent leurs VARIANTES : `model.onnx`
#: est la pleine précision, les suffixes (`_fp16`, `_q4`, `_int8`, `_quantized`…) des
#: quantifications. Convention de ces deux outils, pas une devinette sur un nom de fichier.
ONNX_EXPORT_DIR = 'onnx/'
ONNX_REFERENCE_VARIANT = 'onnx/model.onnx'


def _engine_from_config(runtime, by_ext, repo_id, concerns, reader=None) -> bool:
    """Un moteur que RIEN n'étaye cède à celui que le `config.json` prouve ; rend True s'il a cédé.

    Vécu le 2026-12-30 (Parakeet Ultra : `config.json`, `model.safetensors`, `tokenizer.json`) : le rôle a
    proposé `photon`, qu'aucun backend ne sert, puis `nemo`, qui lit un `.nemo` que le dépôt ne porte pas —
    alors que `ParakeetForTDT` est dans le transformers d'un environnement d'exécution. Deux motifs, et eux
    seuls : aucun backend ne sert ce moteur, ou le dépôt a des poids et aucun au format qui le prouve. Un
    moteur servi dont WAMA ne sait pas nommer le format reste au jugement du rôle."""
    from wama.common.backends.manager import known_engines
    engine = runtime['engine']
    reads = {ext for ext, proven in format_engines().items() if proven == engine}
    if engine not in known_engines():
        why = 'aucun backend ne le sert'
    elif by_ext and reads and not reads & set(by_ext):
        why = f"il lit {', '.join(sorted(reads))}, le dépôt porte {', '.join(sorted(by_ext))}"
    else:
        return False
    names, _reason = (reader or transformers_architectures)(repo_id)
    known = [name for name in ([names] if isinstance(names, str) else names or [])
             if transformers_class_known(name)]
    if not known:
        return False
    runtime['engine'] = 'transformers'
    concerns.append(f"engine {engine!r} → 'transformers' (fait mécanique) : {why}, et config.json nomme "
                    f"{known[0]}, que porte le transformers d'un environnement d'exécution")
    return True


def _engine_from_format(manifest, by_ext, concerns):
    """Pose le moteur que le FORMAT des poids prouve, s'il n'y en a aucun et qu'un backend le sert."""
    from wama.common.backends.manager import known_engines
    for ext, engine in format_engines().items():
        if ext in by_ext and engine in known_engines():
            composition = manifest.setdefault('body', {}).setdefault('composition', {})
            composition.setdefault('runtime', {})['engine'] = engine
            concerns.append(f"engine {engine!r} PROPOSÉ (fait mécanique) : le dépôt porte "
                            f"{sorted(by_ext[ext])[0]} et un backend sert le moteur {engine!r} — "
                            f"qu'il serve CE modèle reste à vérifier")
            return


def enforce_established_composition(manifest, established, concerns):
    """La composition DÉJÀ déclarée au catalogue est un fait : « Valider » comble les vides, il ne remplace
    rien (`proposals._superposed`).

    Vécu le 2026-12-30 (Nemotron 3.5 ASR, moteur `transformers` validé) : le rôle a proposé `nemo`, dont
    l'anatomie posée désignait le `.nemo` ; superposée, elle donnait un moteur `transformers` qui lit un
    `.nemo`. Une anatomie écrite pour un autre moteur tombe donc avec lui, et celle du moteur établi se
    pose ensuite (`enforce_component_facts`)."""
    established = established or {}
    engine = (established.get('runtime') or {}).get('engine')
    if not engine:
        return manifest
    composition = manifest.setdefault('body', {}).get('composition') or {}
    manifest['body']['composition'] = composition
    proposed = (composition.get('runtime') or {}).get('engine')
    if proposed != engine:
        for part in ('components', 'excluded'):
            composition.pop(part, None)
        concerns.append(f"engine {proposed!r} → {engine!r} (fait mécanique) : le catalogue déclare déjà ce "
                        f"moteur, que « Valider » ne remplace pas")
    composition['runtime'] = {**(composition.get('runtime') or {}), **established['runtime']}
    for part in ('components', 'excluded'):
        if established.get(part):
            composition[part] = copy.deepcopy(established[part])
    return manifest


def enforce_component_facts(manifest, repo_id, concerns, lister=repo_files):
    """Pose l'ANATOMIE d'un modèle SIMPLE quand le manifeste n'en déclare aucune.

    Vécu le 2026-10-01 (FrWhisper, Kyutai, LinTO) : le rôle `backend` exige
    `composition.components`, et un modèle d'un seul tenant n'en recevait jamais — l'anatomie
    n'avait été pensée que pour les modèles COMPOSÉS. Le fait est mécanique : les poids du dépôt
    sont d'UN format → un composant `model` qui les désigne (le fichier, ou le motif des fichiers
    découpés `x-00001-of-0000N`). Plusieurs formats → celui du moteur prouvé par le format
    (`format_engines`), sinon le SEUL qui reste une fois écartés ceux qui prouvent un AUTRE moteur et ceux
    que le manifeste écarte avec leur raison (`composition.excluded`) — Nemotron 3.5 ASR, 2026-12-30 :
    `.nemo` et `.gguf` écartés, `model.safetensors` restait, et rien n'était posé. Sinon RIEN : choisir
    serait deviner, et c'est dit."""
    import fnmatch
    from wama.model_manager.services.prospector import _WEIGHT_EXTS
    body = manifest.setdefault('body', {})
    composition = body.get('composition') or {}
    if composition.get('components'):
        return manifest
    by_ext = {}
    paths = list(lister(repo_id))
    for path in paths:
        ext = next((e for e in _WEIGHT_EXTS if path.lower().endswith(e)), None)
        if ext and '/' not in path:                      # les poids du modèle, à la racine
            by_ext.setdefault(ext, []).append(path)
    if not by_ext and ONNX_REFERENCE_VARIANT in paths:
        # Export Optimum / transformers.js (2026-10-06, Swin2SR) : aucun poids à la racine, les
        # variantes sous `onnx/`. Sans composant, l'installation tirait les HUIT (210 Mo pour
        # 51 utiles) ; la pleine précision est la référence, les autres restent un choix.
        others = sorted(p for p in paths if p.startswith(ONNX_EXPORT_DIR) and p.endswith('.onnx')
                        and p != ONNX_REFERENCE_VARIANT)
        body.setdefault('composition', composition)['components'] = [
            {'role': 'model', 'pattern': ONNX_REFERENCE_VARIANT, 'format': 'onnx'}]
        concerns.append(f"anatomie POSÉE (fait mécanique, export ONNX) : un composant `model` = "
                        f"{ONNX_REFERENCE_VARIANT}" + (f" ; variantes non retenues : {others}"
                                                       if others else ''))
        return manifest
    engine = (composition.get('runtime') or {}).get('engine')
    proven = [ext for ext, eng in format_engines().items() if eng == engine and ext in by_ext]
    if len(by_ext) == 1:
        ext = next(iter(by_ext))
    elif proven:
        ext = proven[0]
    elif len(left := [
            ext for ext, names in by_ext.items()
            if not (engine and format_engines().get(ext, engine) != engine)
            and not all(any(fnmatch.fnmatch(name, e.get('pattern') or '')
                            for e in composition.get('excluded') or []) for name in names)]) == 1:
        ext = left[0]
    else:
        if by_ext:
            concerns.append(f"anatomie NON posée : poids en {len(by_ext)} formats "
                            f"({', '.join(sorted(by_ext))}) et aucun ne prouve le moteur")
        return manifest
    files = sorted(by_ext[ext])
    shard = re.match(r'^(.+)-\d{5}-of-\d{5}' + re.escape(ext) + '$', files[0])
    pattern = (files[0] if len(files) == 1 else f'{shard.group(1)}-*{ext}' if shard else f'*{ext}')
    body.setdefault('composition', composition)['components'] = [
        {'role': 'model', 'pattern': pattern, 'format': ext.lstrip('.')}]
    concerns.append(f"anatomie POSÉE (fait mécanique) : un composant `model` = {pattern}")
    return manifest


def enforce_engine_read_anatomy(manifest, inventory, concerns):
    """Complète une anatomie DÉCLARÉE par deux faits du juge de « Valider » (`anatomy_gaps`).

    Vécu le 2026-11-07 (ACE-Step 1.5, intégré par l'assistant) : refusé pour avoir oublié son
    encodeur de texte, le rôle l'a ÉCARTÉ (« not used ») avec `silence_latent.pt`, et vingt
    configurations ; repris sur le verdict, il n'a pas su corriger. Ce que le juge établit est
    mécanique, donc posé ici, comme le moteur ou la tâche :
      * un poids que le code VENDORISÉ du moteur nomme est un COMPOSANT (`engine_read_weights`),
        rôle = le nom que le code lit, sans extension ; une exclusion qui le couvrait tombe ;
      * une exclusion qui ne désigne aucun POIDS tombe (`excludes_nothing`).
    Sans anatomie déclarée, rien : le dépôt entier est alors tiré."""
    import fnmatch
    from wama.model_manager.services.model_installer import anatomy_gaps, engine_read_weights
    composition = (manifest.get('body') or {}).get('composition') or {}
    if not composition.get('components') or not inventory:
        return manifest
    dead = set(anatomy_gaps(inventory, composition).get('excludes_nothing') or [])
    read = engine_read_weights(inventory, composition)
    kept = [e for e in composition.get('excluded') or []
            if isinstance(e, dict) and e.get('pattern') not in dead
            and not any(fnmatch.fnmatch(path, e.get('pattern') or '') for path in read)]
    if dead:
        concerns.append(f"exclusions RETIRÉES (fait mécanique) : {len(dead)} ne désignent aucun "
                        "poids — configurations, tokenizers et code viennent avec les composants")
    for path, (name, where) in sorted(read.items()):
        is_file = name == path.rpartition('/')[2]        # un dossier garde son nom entier
        composition['components'].append({'role': os.path.splitext(name)[0] if is_file else name,
                                          'pattern': path})
        concerns.append(f"composant POSÉ (fait mécanique) : {path} — le code du moteur le lit "
                        f"({where})")
    if 'excluded' in composition:
        if kept:
            composition['excluded'] = kept
        else:
            del composition['excluded']
    return manifest


def engine_siblings(engine: str, exclude_key: str) -> list:
    """`[(clé, dépôt du Hub, racine du snapshot, composants)]` des lignes INSTALLÉES servies par le
    même moteur — celles dont une variante emprunte le vocabulaire et, au besoin, les composants."""
    from wama.common.utils.model_components import snapshot_dir
    from wama.model_manager.models import AIModel
    out = []
    for row in (AIModel.objects.filter(composition__runtime__engine=engine, is_downloaded=True,
                                       is_proposed=False).exclude(model_key=exclude_key)
                .order_by('model_key')):
        root = snapshot_dir(row)
        components = [c for c in ((row.composition or {}).get('components') or [])
                      if c.get('role') and c.get('pattern')]
        if root is not None and components:
            out.append((row.model_key, row.hf_repo, root, components))
    return out


def _component_architecture(root, pattern: str):
    """L'`architectures` que la `config.json` du DOSSIER d'un composant déclare, ou None."""
    import json as _json
    config = (Path(root) / pattern).parent / 'config.json'
    try:
        value = _json.loads(config.read_text(encoding='utf-8')).get('architectures')
    except (OSError, ValueError, AttributeError):
        return None
    return tuple(value) if isinstance(value, list) and value else None


def enforce_backbone_from_siblings(manifest, snapshot, concerns, siblings=None):
    """Une VARIANTE d'un moteur qui ne porte qu'une partie de son anatomie — deux faits, posés ici :

    1. ses composants prennent le NOM de rôle qu'une ligne du même moteur donne au même poids —
       même nom de fichier ET même architecture déclarée par la `config.json` du dossier (le nom
       seul ne départage pas : trois composants d'ACE-Step s'appellent `model.safetensors`) ; une
       correspondance non UNIQUE ne renomme rien ;
    2. si UNE seule ligne installée du moteur porte, en plus, des rôles qui lui manquent, cette
       ligne est sa DORSALE (`identity.base_model`, relation `finetune` : le mécanisme des
       adaptateurs, `memory_manager.backbone_row` — installée d'abord, comptée dans l'empreinte,
       sa désinstallation prévient).
    Vécu le 2026-11-10 (Fabien : « Dorsale ») : `ACE-Step/acestep-v15-sft` ne publie que son DiT et
    son silence latent ; VAE, encodeur et modèle de langage sont ceux de `ACE-Step/Ace-Step1.5`, que
    le code du moteur range à côté (`SUBMODEL_REGISTRY`) — et le rôle avait nommé le DiT `dit`."""
    body = manifest.get('body') or {}
    composition = body.get('composition') or {}
    engine = (composition.get('runtime') or {}).get('engine')
    components = [c for c in composition.get('components') or [] if c.get('pattern')]
    if not engine or not components or not snapshot:
        return manifest
    key = manifest.get('key') or ''
    siblings = engine_siblings(engine, key) if siblings is None else siblings
    if not siblings:
        return manifest
    for c in components:
        name, arch = c['pattern'].rpartition('/')[2], _component_architecture(snapshot, c['pattern'])
        roles = {s['role'] for _, _, root, comps in siblings for s in comps
                 if s['pattern'].rpartition('/')[2] == name
                 and _component_architecture(root, s['pattern']) == arch}
        if not roles and arch:
            # Des poids en MORCEAUX (la XL-SFT : `model-0000N-of-00004.safetensors`) ne portent pas
            # le nom du fichier unique de la sœur : même architecture et même format suffisent.
            ext = Path(name).suffix
            roles = {s['role'] for _, _, root, comps in siblings for s in comps
                     if Path(s['pattern']).suffix == ext
                     and _component_architecture(root, s['pattern']) == arch}
        if len(roles) == 1 and c['role'] not in roles:
            role = roles.pop()
            concerns.append(f"rôle {c['role']!r} RENOMMÉ {role!r} (fait mécanique) : le même poids "
                            f"porte ce nom dans une ligne du moteur {engine!r}")
            c['role'] = role
    own = {c['role'] for c in components}
    covering = [(k, repo) for k, repo, _, comps in siblings
                if own < {s['role'] for s in comps}]
    if len(covering) == 1 and covering[0][1] and not (body.get('identity') or {}).get('base_model'):
        sibling_key, repo = covering[0]
        identity = body.setdefault('identity', {})
        identity['base_model'], identity['base_model_relation'] = repo, 'finetune'
        concerns.append(f"DORSALE posée (fait mécanique) : {repo} — la ligne {sibling_key} du moteur "
                        f"{engine!r} porte les composants qui manquent ici")
    elif len(covering) > 1:
        concerns.append(f"PLUSIEURS lignes du moteur {engine!r} couvrent cette anatomie "
                        f"({', '.join(k for k, _ in covering)}) — dorsale laissée au jugement")
    return manifest


def adapter_parent(repo_id, loader=None):
    """`(dépôt parent, révision)` qu'un `config.json` racine nomme par `base_model_name_or_path`,
    ou `(None, None)` — un adaptateur ne s'exécute pas sans son parent."""
    import json as _json

    def _load():
        from huggingface_hub import hf_hub_download
        with open(hf_hub_download(repo_id, 'config.json'), encoding='utf-8') as f:
            return _json.load(f)
    try:
        config = (loader or _load)() or {}
    except Exception:
        return None, None
    parent = config.get('base_model_name_or_path') if isinstance(config, dict) else None
    if not isinstance(parent, str) or not _HF_REPO_ID.match(parent) or parent.lower() == repo_id.lower():
        return None, None
    return parent, config.get('base_model_revision')


def enforce_adapter_parent(manifest, repo_id, concerns, loader=None):
    """Ajoute le PARENT d'un adaptateur à l'anatomie — un composant `base` = son dépôt.

    Vécu le 2026-10-03 (SheetSage2) : le dépôt ne porte qu'un adaptateur ; son `config.json` nomme
    `base_model_name_or_path: m-a-p/MERT-v2-FullSong` (2,5 Go, chargé par le code du modèle).
    Le rôle rendait un seul composant `model` : le poids réel était sous-estimé et le parent
    jamais téléchargé par `request_install`. Fait mécanique : le fichier le dit, on le pose."""
    parent, revision = adapter_parent(repo_id, loader=loader)
    if not parent:
        return manifest
    body = manifest.setdefault('body', {})
    composition = body.get('composition') if isinstance(body.get('composition'), dict) else {}
    components = list(composition.get('components') or [])
    if any(isinstance(c, dict) and str(c.get('repo', '')).lower() == parent.lower()
           for c in components):
        return manifest
    roles = {c.get('role') for c in components if isinstance(c, dict)}
    role = 'base' if 'base' not in roles else 'base_model'
    components.append({'role': role, 'repo': parent})
    composition['components'] = components
    body['composition'] = composition
    concerns.append(f"parent d'adaptateur POSÉ (fait mécanique, config.json) : {role}={parent}"
                    + (f" @ {revision[:12]}" if isinstance(revision, str) and revision else ''))
    return manifest


def enforce_engine_facts(manifest, repo_id, concerns, reader=None, lister=repo_files):
    """Retire `composition.runtime.engine` quand le dépôt ne le PROUVE pas, et dit ce qu'il porte.

    Vécu le 2026-09-30 (qwen3.8, avatars) : LongCat-Video-Avatar-1.5 et SoulX-FlashHead portent
    un `model_index.json` et des fichiers `diffusion_pytorch_model.safetensors`, et le rôle a
    déclaré `diffusers` — alors que leur `_class_name` (absent, `WanModelAudioProject`) n'existe
    pas dans `diffusers`, et que sa PROPRE remarque disait « pas un pipeline diffusers standard ».
    La consigne alignée n'a rien changé au run suivant : *une consigne de prompt n'est pas un
    contrôle*. Un moteur faux ne grise pas le modèle (le backend existe) : il le rend proposable
    puis fait échouer le chargement. Retirer le moteur le laisse GRISÉ avec sa raison, ce qui est
    le comportement voulu tant qu'aucun backend ne l'exécute.
    Même défaut le même jour sur `transformers` (LinTO FastConformer, `ParakeetForRNNT` absente
    du transformers installé) : la preuve est désormais une TABLE par moteur (`ENGINE_PROOFS`).
    Un moteur qu'AUCUN backend ne sert (`known_engines`) n'est pas retiré — c'est peut-être le
    backend à écrire — mais il est DIT : le modèle restera grisé jusque-là. Sauf quand le `config.json`
    en prouve un autre (`_engine_from_config`).
    Les faits mécaniques priment sur le jugement du LLM, comme la licence ou la taille.
    `reader` remplace le lecteur du fait (tests) ; `lister`, l'inventaire du dépôt.
    """
    by_ext = signal_weight_formats(repo_id, concerns, lister=lister)
    runtime = (((manifest.get('body') or {}).get('composition') or {}).get('runtime') or {})
    engine = runtime.get('engine')
    if not engine:
        _engine_from_format(manifest, by_ext, concerns)
        return manifest
    proof = ENGINE_PROOFS.get(engine)
    if proof is None:
        if _engine_from_config(runtime, by_ext, repo_id, concerns, reader):
            return manifest
        from wama.common.backends.manager import known_engines
        if engine not in known_engines():
            concerns.append(f"engine {engine!r} servi par AUCUN backend — le modèle restera "
                            f"grisé jusqu'à ce qu'un backend le serve")
        return manifest
    read, known, failure = proof
    names, reason = (reader or read)(repo_id)
    names = [names] if isinstance(names, str) else list(names or [])
    if any(known(n) for n in names):
        return manifest
    if engine == 'transformers' and REMOTE_CODE_MARK in (reason or ''):
        # Le dépôt déclare son code (`auto_map`) : c'est `transformers` qui l'exécute, par
        # `trust_remote_code` — le moteur est PROUVÉ par le dépôt, pas retiré (2026-10-03,
        # SheetSage2 ; même moteur qu'Audio8). Que ce code tourne avec NOTRE transformers reste
        # à éprouver par le backend : c'est dit.
        runtime['engine'] = REMOTE_CODE_ENGINE
        concerns.append(f"engine 'transformers' → {REMOTE_CODE_ENGINE!r} (fait mécanique) : "
                        f"{reason} — compatibilité du code embarqué avec le transformers "
                        f"installé à éprouver par le backend")
        return manifest
    runtime.pop('engine', None)
    if not runtime:
        manifest['body']['composition'].pop('runtime', None)
    # Deux issues, et le fait ne tranche pas entre elles (2026-12-06, PP-DocLayoutV3 : une classe de
    # transformers 5, absente de la 4.57 du venv) — on ne dit pas qu'il « reste un backend à écrire ».
    concerns.append(f"engine {engine!r} RETIRÉ (fait mécanique) : {reason}, "
                    f"{failure} — il faut un {engine} qui la porte, dans un environnement à part, "
                    f"ou un backend dédié")
    _engine_from_format(manifest, by_ext, concerns)
    return manifest


#: Fichiers qui font d'un dépôt un PAQUET que pip sait installer (`pip install .`).
PACKAGING_FILES = ('pyproject.toml', 'setup.py', 'setup.cfg')


def vendor_engine_name(repo: str) -> str:
    """Nom de moteur dérivé du dépôt (`TMElyralab/MuseTalk` → `musetalk`) — la forme exigée par
    `vendor_spec_error` ; c'est aussi la clé du manifeste et le dossier sous le vendor."""
    name = re.sub(r'[^a-z0-9]+', '_', repo.rsplit('/', 1)[-1].lower()).strip('_')
    return name if re.match(r'^[a-z]', name) else f'engine_{name}'


def github_head_sha(repo: str, branch: str, fetcher=None) -> str:
    """SHA complet de la tête de `branch` — MESURÉ par l'API GitHub (source déclarée `github_api`)."""
    from wama.common.external_sources import base_url
    raw = (fetcher or fetch)(f"{base_url('github_api')}/repos/{repo}/commits/{branch}")
    return json.loads(raw)['sha']


def http_status(url, user_agent='wama-dev-ai'):
    """Code HTTP d'un `HEAD` (proxy d'environnement) — le statut seul, sans lire de corps."""
    import urllib.error
    req = urllib.request.Request(url, method='HEAD', headers={'User-Agent': user_agent})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status
    except urllib.error.HTTPError as exc:
        return exc.code


def pypi_published(dist_name: str, version: str = '', status_of=None):
    """Le paquet — à CETTE version si elle est donnée — est-il PUBLIÉ sur PyPI ?
    True / False (404) / None (non mesuré). Source déclarée `pypi`.

    Le NOM ne suffit pas (mesuré le 2026-09-30) : `ace-step` existe sur PyPI, mais en 0.1.0
    seulement — un ancien paquet ; la 1.5.0 que proposait le rôle y est introuvable. Et un `HEAD`
    plutôt qu'une lecture : le proxy coupait le JSON en cours de route (`IncompleteRead`) alors
    que PyPI avait répondu 200 — seul le statut compte.
    """
    from wama.common.external_sources import base_url
    if not dist_name:
        return False
    path = f"{dist_name}/{version}" if version else dist_name
    try:
        code = (status_of or http_status)(f"{base_url('pypi')}/pypi/{path}/json")
    except Exception:
        return None
    if code == 200:
        return True
    return False if code == 404 else None


def unread_distribution_reason(dist_name: str, status_of=None) -> str:
    """Pourquoi `librarian --dist` n'a rien à lire : la distribution n'est ni installée ni lue sur
    PyPI. PyPI qui répond 404 n'est PAS une panne : le nom n'y est pas publié — le cas d'un moteur qui
    n'est pas un paquet Python (vécu le 2026-12-23 : `stems-cpp`, programme C++/ggml à compiler,
    déclaré moteur de `thepatch/mdx23c-drumsep-GGUF` ; le message disait « réseau/proxy ? » et
    l'assistant a proposé d'auditer le réseau). Seul un PyPI muet est une panne."""
    if pypi_published(dist_name, status_of=status_of) is False:
        return (f"« {dist_name} » n'est pas publié sur PyPI (404) et n'est pas installé : ce n'est pas "
                "une distribution Python. Un moteur qui se compile (C++, ggml…) ou un exécutable "
                "n'entre pas par la route `library` — chercher le même poids servi par un moteur "
                "Python, ou un dépôt GitHub qui publie un paquet (`--repo`).")
    return (f"« {dist_name} » n'est ni installé ni lisible sur PyPI : PyPI ne répond pas "
            "(réseau/proxy ?).")


def pypi_metadata(dist_name: str, fetcher=None, version: str = ''):
    """Ce que PyPI PUBLIE d'une distribution, à sa dernière version — ou à `version`, celle qu'une
    autre librairie requiert (`librarian --version`, 2026-12-24) — (source déclarée `pypi`) :
    `{name, version, requires_python, dependencies, text}` — les FAITS que la chaîne pose
    (`enforce_published_facts`) et le matériau brut du LLM —, None si PyPI ne répond pas.

    Écrit le 2026-11-06 : `gguf` (lu par diffusers pour charger un GGUF) n'était pas installé, et
    son dépôt (`ggml-org/llama.cpp`) publie un AUTRE paquet à sa racine. `librarian --dist` exigeait
    l'installation, `--repo` aurait lu le mauvais `pyproject` : la route n'avait pas d'entrée pour
    un paquet seulement publié.
    ⚠ Le proxy COUPE parfois la fiche en cours de route (`IncompleteRead`, mesuré le même jour :
    38 Ko lus sur 46, puis la fiche entière à l'appel suivant — le défaut que `pypi_published`
    contourne par un `HEAD`, impossible ici puisqu'il faut le corps) : trois lectures au plus.
    La lecture vit dans le substrat depuis le 2026-12-08 (`library_index.published_release`, que la
    route lit aussi pour proposer les mises à jour) ; ce rôle n'y ajoute que son matériau texte."""
    from wama.common.services.library_index import published_release
    release = published_release(dist_name, fetcher=fetcher or fetch, version=version)
    if release is None:
        return None
    info = release['info']
    fields = ('name', 'version', 'summary', 'license', 'license_expression', 'requires_python',
              'home_page', 'project_urls', 'classifiers', 'requires_dist')
    meta = '\n'.join(f'{k}: {str(info.get(k))[:800]}' for k in fields if info.get(k))
    readme = (info.get('description') or '')[:6000]
    return {'name': release['name'], 'version': release['version'],
            'requires_python': release['requires_python'],
            'dependencies': release['dependencies'],
            'text': f'===== PyPI (info) =====\n{meta}\n\n===== README =====\n{readme}'}


def enforce_published_facts(manifest: dict, published: dict, notes: list) -> dict:
    """Ce qu'un paquet PUBLIÉ dit de lui-même est un FAIT de PyPI (`pypi_metadata`), quoi qu'ait
    écrit le LLM — le patron d'`enforce_install_channel` pour un dépôt : le canal `nom==version`, la
    version de Python exigée, la version d'identité, les dépendances (sans les extras) et la source.
    La source est une EXTRACTION (`extract`, `pypi:<nom>==<version>`) : tout ce qui est posé ici
    se lit sur PyPI. `authored` dirait que le manifeste porte ce que les métadonnées ne disent pas
    (`builtin/library.authored_vendor_manifest`) — il ferait alors foi contre la ré-extraction."""
    manifest = copy.deepcopy(manifest)
    body = manifest.setdefault('body', {})
    name, version = published['name'], published['version']
    spec = f'{name}=={version}'
    proposed = (body.get('install') or {}).get('pip')
    if proposed != spec:
        notes.append(f"canal posé d'après PyPI : {spec} (le LLM proposait {proposed or 'rien'})")
    requires_python = published.get('requires_python') or ''
    body['install'] = {'pip': spec, **({'requires_python': requires_python} if requires_python else {})}
    body.setdefault('identity', {})['version'] = version
    deps = list(published.get('dependencies') or [])
    if sorted(body.get('dependencies') or []) != deps:
        notes.append(f"dépendances posées d'après PyPI, sans les extras : {deps} "
                     f"(le LLM proposait {sorted(body.get('dependencies') or [])})")
    body['dependencies'] = deps
    manifest['source'] = {'type': 'extract', 'ref': f'pypi:{spec}'}
    return manifest


_GIT_REQUIREMENT = re.compile(
    r'^(?:(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?\s*@\s*)?'
    r'git\+(?P<url>[^\s#;@]+?(?:\.git)?)(?:@(?P<ref>[^\s#;]+))?(?:#egg=(?P<egg>[A-Za-z0-9._-]+))?'
    r'\s*(?:;.*)?$')
_GITHUB_REPO = re.compile(r'^https?://github\.com/(?P<repo>[\w.-]+/[\w.-]+?)(?:\.git)?/?$')


def git_requirement(line: str):
    """Une exigence tirée d'un dépôt git — `{requirement, name, repo, ref, key}` — ou None.

    `repo` est « owner/name » pour un dépôt GitHub (la seule forme que la voie vendor accepte,
    `library.vendor_spec_error`), '' sinon ; `ref` la branche, le tag ou le commit demandé (une
    branche se MESURE en commit par `github_head_sha` avant d'entrer dans un manifeste) ; `key` la
    clé que sa librairie vendorisée porterait (`vendor_engine_name`)."""
    text = (line or '').strip()
    match = _GIT_REQUIREMENT.match(text)
    if match is None:
        return None
    github = _GITHUB_REPO.match(match['url'])
    repo = github['repo'] if github else ''
    return {'requirement': text, 'name': match['name'] or match['egg'] or '', 'repo': repo,
            'ref': match['ref'] or '', 'key': vendor_engine_name(repo) if repo else ''}


def requirements_verdict(requirement_lines, installed=None) -> dict:
    """Exigences d'un dépôt confrontées au venv de RÉFÉRENCE — `{satisfied, conflicts, missing}`.

    Vendoriser le code ne règle pas ses dépendances : elles vivent dans le venv commun, qui fait
    référence (une lib s'y adapte, jamais l'inverse). Ce verdict dit, AVANT toute installation,
    ce que le moteur exigerait de déplacer — mesuré le 2026-09-30 sur ACE-Step, qui veut
    `transformers` 5 quand le venv porte 4.57. `installed` remplace la lecture du venv (tests).
    """
    import importlib.metadata as im

    from packaging.requirements import InvalidRequirement, Requirement

    def version_of(name):
        if installed is not None:
            return installed.get(name.lower().replace('_', '-'))
        try:
            return im.version(name)
        except im.PackageNotFoundError:
            return None

    # `pinned` ≠ `conflicts` : une épingle EXACTE d'amont (`torch==2.10.0`) dit la version que
    # l'auteur a testée, pas une incompatibilité — MuseTalk en épingle quatre (numpy, transformers,
    # tensorflow, diffusers) et tourne avec le venv (`setup_avatarizer.sh`, 2026-09-07). Seule une
    # BORNE non satisfaite (`transformers>=5`, `numpy<2`) est un conflit.
    # `vendor` (2026-11-13, SAM Audio) : une dépendance tirée d'un DÉPÔT (`nom @ git+https://…`,
    # `git+https://…#egg=nom`) n'est ni satisfaite ni « manquante sur PyPI » : pip ne l'installera
    # pas (verrou de la route), elle se VENDORISE — sa propre librairie, un dépôt, un commit,
    # requise par celle-ci. Elle était sautée en silence : SAM Audio en tire quatre.
    verdict = {'satisfied': [], 'conflicts': [], 'pinned': [], 'missing': [], 'vendor': []}
    for raw in requirement_lines or []:
        direct = git_requirement(raw)
        if direct is not None:
            verdict['vendor'].append(direct)
            continue
        line = raw.split('#', 1)[0].strip()
        if not line or line.startswith(('-', 'http')):
            continue
        try:
            req = Requirement(line)
        except InvalidRequirement:
            continue
        if req.url:
            verdict['vendor'].append({'requirement': line, 'name': req.name, 'repo': '', 'ref': '',
                                      'key': ''})
            continue
        if req.marker is not None and not req.marker.evaluate({'extra': ''}):
            continue
        have = version_of(req.name)
        if have is None:
            verdict['missing'].append(str(req))
        elif req.specifier and not req.specifier.contains(have, prereleases=True):
            exact = all(spec.operator in ('==', '===') for spec in req.specifier)
            verdict['pinned' if exact else 'conflicts'].append(
                {'requirement': str(req), 'installed': have})
        else:
            verdict['satisfied'].append(req.name)
    return verdict


def repo_requirements(files: dict) -> list:
    """Lignes d'exigences d'un dépôt, depuis `requirements.txt` et `[project].dependencies`."""
    import tomllib
    lines = list((files.get('requirements.txt') or '').splitlines())
    try:
        project = tomllib.loads(files.get('pyproject.toml') or '').get('project') or {}
        lines += list(project.get('dependencies') or [])
    except tomllib.TOMLDecodeError:
        pass
    # Un dépôt déclare souvent la même exigence aux deux endroits (ACE-Step) : une seule fois.
    return list(dict.fromkeys(line.strip() for line in lines if line.strip()))


def complete_library_envelope(manifest, repo, notes):
    """Enveloppe d'un manifeste `library` : ses CONSTANTES posées mécaniquement.

    Une librairie est un asset transverse et public (`extract_library` écrit les mêmes valeurs).
    Mesuré le 2026-09-30 : sur 5 dépôts, le LLM a omis `name` deux fois, `world` et `visibility`
    une fois — trois manifestes refusés à la validation pour des champs que rien ne laisse au
    jugement. Un champ absent se pose ; un champ fourni n'est jamais écrasé.
    """
    defaults = {'manifest_kind': 'library', 'schema_version': '1.0', 'world': 'transverse',
                'visibility': 'public', 'projects': [],
                'name': repo.rsplit('/', 1)[-1]}
    filled = [k for k in defaults if manifest.get(k) in (None, '')]
    for key in filled:
        manifest[key] = defaults[key]
    if filled:
        notes.append(f"enveloppe complétée (constantes du kind) : {', '.join(filled)}")
    return manifest


def enforce_install_channel(manifest, repo, packaging, sha, notes, published=None):
    """Pose le CANAL d'installation d'après les FAITS du dépôt, jamais d'après le LLM.

    Route `library` (ROADMAP D-a, 2026-09-30) : pip est la norme ; un dépôt qui n'est pas un
    paquet PUBLIÉ sur PyPI ne s'installe pas par la route pip (elle exige `nom==version` sur
    PyPI) et se VENDORISE — dépôt épinglé au commit MESURÉ. Avant ce contrôle, le rôle écrivait
    `install.pip` pour MuseTalk ou TripoSR, et le manifeste mourait au verrou : la chaîne
    scout → install apportait manifeste et poids, jamais le moteur.
    ⚠ Un fichier de paquet ne SUFFIT pas (corrigé le même soir) : YuE et ACE-Step ont un
    `pyproject.toml` et ne sont pas publiés (`yue2-infer`, `acestep` : 404).
    `packaging` = fichiers de paquet trouvés à la racine ; `sha` = tête mesurée (ou None) ;
    `published` = publication PyPI du nom proposé (True / False / None = non mesurée).
    """
    body = manifest.setdefault('body', {})
    install = body.get('install') if isinstance(body.get('install'), dict) else {}
    if packaging and published is not False:
        if install.pop('vendor', None) is not None:
            notes.append(f"install.vendor RETIRÉ : le dépôt est un paquet ({', '.join(packaging)}) "
                         "— la norme est pip")
        if published is None:
            notes.append("publication PyPI NON mesurée : install.pip gardé, à vérifier à la main")
        body['install'] = install
        return manifest
    if packaging:
        notes.append(f"paquet ({', '.join(packaging)}) NON publié sur PyPI "
                     f"({install.get('pip')!r}) — la route pip le refuserait")
    if not sha:
        notes.append("dépôt SANS fichier de paquet mais tête non mesurée : install.vendor à "
                     "compléter à la main (commit exact)")
        return manifest
    engine = vendor_engine_name(repo)
    if install.get('pip') and not packaging:
        notes.append(f"install.pip {install['pip']!r} RETIRÉ (fait mécanique) : aucun "
                     f"{'/'.join(PACKAGING_FILES)} à la racine — pip ne sait pas l'installer")
    body['install'] = {'vendor': {'repo': repo, 'commit': sha, 'engine': engine}}
    identity = body.setdefault('identity', {})
    identity['version'] = sha[:12]
    identity['repository'] = f'https://github.com/{repo}'
    manifest['key'] = engine
    manifest['source'] = {'type': 'authored', 'ref': f'github:{repo}@{sha}'}
    notes.append(f"voie VENDOR : commit {sha[:12]} mesuré, moteur {engine!r} — à aligner sur "
                 "l'ENGINE du backend qui l'exécutera ; correctif local éventuel sous patches/")
    return manifest


_HF_REPO_ID = re.compile(r'^[\w.-]+/[\w.-]+$')


def vendored_libraries() -> list:
    """`[{key, repo, engine}]` des librairies VENDORISÉES du registre (route library, voie vendor)."""
    from wama.common.models import Library
    return [{'key': lib.key, 'repo': lib.vendor.get('repo', ''), 'engine': lib.vendor.get('engine', '')}
            for lib in Library.objects.exclude(vendor={}) if lib.vendor]


def vendor_loader_defaults(engine_dir, repo_id) -> list:
    """`[(argument, dépôt HF)]` lus par AST dans le `from_pretrained` du code vendorisé qui charge
    un dépôt par DÉFAUT — c'est le code lui-même qui dit de quels dépôts le modèle se compose
    (YuE : `from_pretrained(model="m-a-p/YuE2-3B", *, vae="m-a-p/YuE2-Vae")`). Les tests sont ignorés."""
    import ast
    found = []
    for path in sorted(Path(engine_dir).rglob('*.py')):
        if 'tests' in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding='utf-8', errors='replace'))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or node.name != 'from_pretrained':
                continue
            args = node.args
            pairs = list(zip(args.args[len(args.args) - len(args.defaults):], args.defaults))
            pairs += [(a, d) for a, d in zip(args.kwonlyargs, args.kw_defaults) if d is not None]
            repos = [(a.arg, d.value) for a, d in pairs
                     if isinstance(d, ast.Constant) and isinstance(d.value, str)
                     and _HF_REPO_ID.match(d.value)]
            if any(repo.lower() == repo_id.lower() for _, repo in repos):
                found += [r for r in repos if r not in found]
    return found


def vendor_names_repo(engine_dir, repo_id) -> list:
    """Les CONSTANTES de module du code vendorisé qui valent `repo_id` (`fichier:NOM`) — l'autre
    forme sous laquelle un moteur nomme le dépôt qu'il charge par défaut. Vécu le 2026-11-05 :
    ACE-Step 1.5 le nomme `MAIN_MODEL_REPO = "ACE-Step/Ace-Step1.5"` (son chargeur lit un
    dossier de points de contrôle, pas un `from_pretrained`), et le rôle `model` ne posait pas le
    moteur. Mesuré avant d'écrire : sur les moteurs vendorisés installés, aucune constante ne
    nomme un AUTRE modèle du catalogue (le piège SheetSage2 reste fermé). Les tests sont ignorés.

    Et les VALEURS d'une table de module (`fichier:NOM[clé]`, 2026-11-10) : ACE-Step nomme ses
    variantes dans `SUBMODEL_REGISTRY = {"acestep-v15-sft": "ACE-Step/acestep-v15-sft", …}`
    (`acestep/model_downloader.py`) — le moteur de la SFT n'était pas posé."""
    import ast
    target = repo_id.lower()

    def _is_repo(value):
        return isinstance(value, ast.Constant) and str(value.value).lower() == target

    found = []
    for path in sorted(Path(engine_dir).rglob('*.py')):
        if 'tests' in path.parts or path.name.endswith('_test.py'):
            continue
        try:
            tree = ast.parse(path.read_text(encoding='utf-8', errors='replace'))
        except SyntaxError:
            continue
        where = path.relative_to(engine_dir).as_posix()
        for node in tree.body:
            if isinstance(node, ast.AnnAssign) and node.value is not None:
                targets, value = [node.target], node.value
            elif isinstance(node, ast.Assign):
                targets, value = node.targets, node.value
            else:
                continue
            names = [t.id for t in targets if isinstance(t, ast.Name)]
            if _is_repo(value):
                found += [f"{where}:{name}" for name in names]
            elif isinstance(value, ast.Dict):
                keys = [k.value for k, v in zip(value.keys, value.values)
                        if _is_repo(v) and isinstance(k, ast.Constant)]
                found += [f"{where}:{name}[{key}]" for name in names for key in keys]
    return found


def enforce_vendor_engine(manifest, repo_id, sources_text, concerns, libraries=None, vendor_root=None):
    """Moteur et composants d'un modèle servi par un moteur VENDORISÉ — posés par les FAITS.

    Vécu le 2026-10-01 (YuE2-3B) : la découverte devinait `transformers` (retiré à juste titre :
    `YuE2ForCausalLM` n'existe pas dans le transformers installé) et le rôle rendait une
    composition VIDE — donc un modèle que le rôle `backend` refuse. Les faits étaient là : le
    README cite `github.com/multimodal-art-projection/YuE`, dépôt d'une librairie VENDORISÉE
    déclarée, et le code de celle-ci nomme ses dépôts par défaut. Deux faits, aucun jugement.
    Ne touche à rien si les sources ne citent aucune — ou plusieurs — librairie vendorisée.

    ⚠ Une CITATION ne suffit pas (vécu le 2026-10-03, SheetSage2) : son README cite le dépôt de
    YuE — le modèle vient du même labo —, et le rôle a reçu le moteur `yue`, qui ne sait pas le
    charger. Le moteur n'est posé que si le code vendorisé CHARGE ce dépôt par défaut
    (`vendor_loader_defaults` non vide) ; sinon la citation reste une piste, dite en souci.
    """
    libs = libraries if libraries is not None else vendored_libraries()
    cited = {m.lower().removesuffix('.git')
             for m in re.findall(r'github\.com/([\w.-]+/[\w.-]+)', sources_text or '')}
    matches = [lib for lib in libs if lib['repo'] and lib['repo'].lower() in cited]
    if len(matches) != 1:
        if len(matches) > 1:
            concerns.append(f"sources citant PLUSIEURS moteurs vendorisés "
                            f"({', '.join(m['engine'] for m in matches)}) — moteur laissé au jugement")
        return manifest
    lib = matches[0]
    from django.conf import settings
    root = Path(vendor_root or settings.BACKEND_VENDOR_DIR) / lib['engine']
    defaults = vendor_loader_defaults(root, repo_id) if root.is_dir() else []
    named = vendor_names_repo(root, repo_id) if root.is_dir() and not defaults else []
    if not defaults and not named:
        concerns.append(f"les sources citent le dépôt vendorisé {lib['repo']}, mais son code "
                        f"ne charge pas {repo_id} (ni from_pretrained par défaut, ni constante "
                        f"de module sous {root}) — moteur {lib['engine']!r} NON posé")
        return manifest
    body = manifest.setdefault('body', {})
    compo = body.get('composition') if isinstance(body.get('composition'), dict) else {}
    runtime = compo.setdefault('runtime', {})
    if runtime.get('engine') not in (None, '', lib['engine']):
        concerns.append(f"engine {runtime['engine']!r} REMPLACÉ par {lib['engine']!r} : le code "
                        f"vendorisé {lib['repo']} charge ce modèle")
    runtime['engine'] = lib['engine']
    if named:
        # Une constante dit le dépôt, pas ses RÔLES : les composants restent ceux que le rôle a
        # lus dans le dépôt, à revoir.
        concerns.append(f"moteur {lib['engine']!r} posé : le code vendorisé nomme {repo_id} "
                        f"({', '.join(named[:3])}) — composants à confronter au chargeur")
    elif not compo.get('components'):
        compo['components'] = [
            {'role': arg, 'pattern': '*.safetensors'} if repo.lower() == repo_id.lower()
            else {'role': arg, 'repo': repo}
            for arg, repo in defaults]
        concerns.append(f"composants lus dans le code vendorisé ({lib['engine']}) : "
                        + ', '.join(f'{a}={r}' for a, r in defaults))
    body['composition'] = compo
    return manifest


#: Clés qui, dans un fichier de config à la RACINE du dépôt, disent la taille de travail d'un
#: modèle image (`pipeline_config.json` de Supra2-IMG : `image_size: 256`). Un entier = côté
#: d'une image carrée. Liste DÉCLARÉE, à étendre au premier dépôt qui en porte une autre.
RESOLUTION_KEYS = ('image_size',)


def root_config_values(repo_id, keys, lister=repo_files, loader=None) -> dict:
    """`{fichier: {clé: valeur}}` des clés `keys` trouvées dans les .json à la RACINE du dépôt."""
    import json as _json

    def _load(name):
        from huggingface_hub import hf_hub_download
        with open(hf_hub_download(repo_id, name), encoding='utf-8') as f:
            return _json.load(f)

    out = {}
    for name in lister(repo_id):
        if '/' in name or not name.endswith('.json'):
            continue
        try:
            data = (loader or _load)(name)
        except Exception:
            continue
        found = {k: data[k] for k in keys if isinstance(data, dict) and k in data}
        if found:
            out[name] = found
    return out


#: Fragment d'une classe d'`architectures` (config.json) → (tâche, catégorie) qu'elle PROUVE.
#: Vécu le 2026-10-06 (Swin2SR ONNX) : l'étiquette HF `image-to-image` mélange édition et
#: agrandissement, le dépôt ne porte pas le tag `super-resolution` qui les sépare
#: (`prospector.hf_task_to_wama`), et le scout a écrit `image-to-image` — un modèle d'ÉDITION,
#: donc proposé à l'imager. La classe `Swin2SRForImageSuperResolution` le dit, elle.
#: Liste DÉCLARÉE, à étendre au premier dépôt qui en porte une autre.
ARCHITECTURE_TASKS = {'SuperResolution': ('upscale', 'upscaling')}
#: Clé de config qui dit le FACTEUR d'un agrandisseur (`Swin2SRConfig.upscale`).
SCALE_KEYS = ('upscale',)
#: Tâches dont la sortie SUIT la taille de l'entrée : un `image_size` y est la taille des
#: fenêtres d'entraînement, pas une taille de travail (Swin2SR : 64, et il agrandit du 80×128 —
#: mesuré). La poser ferait réduire les entrées à 64 px par l'appariement.
SIZE_FOLLOWS_INPUT_TASKS = ('upscale', 'denoise', 'face-restoration')


def enforce_task_facts(manifest, repo_id, concerns, reader=None, lister=repo_files, loader=None):
    """Pose la TÂCHE (et la catégorie, le facteur) que les classes du `config.json` PROUVENT.

    Une tâche corrigée remet aussi les modalités et les entrées à celles que la tâche implique
    (`default_inputs_for`) : celles du LLM décrivaient l'AUTRE tâche. Le facteur d'un
    agrandisseur se lit dans la config (`SCALE_KEYS`). Rien n'est posé sans classe connue."""
    from wama.model_manager.models import default_inputs_for
    names, _reason = (reader or transformers_architectures)(repo_id)
    names = [names] if isinstance(names, str) else list(names or [])
    fact = next((ARCHITECTURE_TASKS[k] for n in names for k in ARCHITECTURE_TASKS if k in str(n)),
                None)
    if fact is None:
        return manifest
    task, model_type = fact
    body = manifest.setdefault('body', {})
    caps = body.setdefault('capabilities', {})
    identity = body.setdefault('identity', {})
    declared = caps.get('task')
    if declared != task:
        caps['task'] = task
        for k in ('modalities', 'inputs_required', 'inputs_optional'):
            caps.pop(k, None)
        caps.update(default_inputs_for(task))
        concerns.append(f"task {'CORRIGÉE ' + repr(declared) + ' → ' if declared else 'POSÉE à '}"
                        f"{task!r} (fait mécanique : config.json nomme {names}) ; entrées "
                        f"remises à celles de la tâche")
    if identity.get('model_type') != model_type:
        concerns.append(f"model_type {identity.get('model_type')!r} → {model_type!r} "
                        f"(suit la tâche {task!r})")
        identity['model_type'] = model_type
    values = root_config_values(repo_id, SCALE_KEYS, lister=lister, loader=loader)
    scales = {int(v) for found in values.values() for v in found.values()
              if isinstance(v, int) and not isinstance(v, bool) and v > 0}
    if len(scales) == 1:
        scale = scales.pop()
        if caps.get('scale') != scale:
            caps['scale'] = scale
            concerns.append(f"scale POSÉ à {scale} (fait mécanique : {', '.join(sorted(values))})")
    return manifest


def enforce_category_facts(manifest, concerns):
    """La CATÉGORIE suit la tâche déclarée — `models.model_type_for_task`, la table que le
    catalogue lit déjà pour ancrer ses requêtes par capacité (`get_registry_models`).

    Vécu le 2026-10-07 (GaterV3, version GitHub) : tâche `denoise` juste, catégorie `vision`
    jugée par le LLM — le fichier s'est rangé sous `vision/`, la ligne est née `vision`, et le
    select de l'enhancer (domaine `upscale,denoise`, ancré sur `upscaling`) ne la voyait plus.
    `enforce_task_facts` alignait déjà la catégorie, mais seulement quand une ARCHITECTURE HF
    prouve la tâche : pour tout le reste, rien ne confrontait la catégorie à la tâche.
    Tâche inconnue de la table → rien n'est posé (on ne devine pas)."""
    from wama.model_manager.models import model_type_for_task
    body = manifest.setdefault('body', {})
    task = (body.get('capabilities') or {}).get('task')
    expected = model_type_for_task(task) if task else None
    identity = body.setdefault('identity', {})
    if expected and identity.get('model_type') != expected:
        concerns.append(f"model_type {identity.get('model_type')!r} → {expected!r} "
                        f"(suit la tâche {task!r}, `TASK_TO_MODEL_TYPE`)")
        identity['model_type'] = expected
    return manifest


def enforce_modality_facts(manifest, concerns):
    """Les MODALITÉS sont les médias que la tâche traite (`default_inputs_for`, la table
    `TASK_DEFAULT_INPUTS`) : une modalité hors de celles de la tâche est retirée, une liste vidée
    reprend celles de la tâche. Une tâche hors table ne pose rien.

    Vécu le 2026-11-07 (ACE-Step) : le rôle proposait `["text", "audio"]` pour un `text-to-music`,
    dont la table dit `("audio",)` — le texte est une ENTRÉE (`inputs_required: prompt`), pas un
    média traité. La divergence s'affichait au plan, jamais appliquée : du bruit à chaque
    proposition."""
    from wama.model_manager.models import default_inputs_for
    caps = (manifest.get('body') or {}).get('capabilities') or {}
    task = caps.get('task')
    allowed = list((default_inputs_for(task) or {}).get('modalities') or ()) if task else []
    declared = caps.get('modalities')
    if not allowed or not isinstance(declared, list):
        return manifest
    kept = [m for m in declared if m in allowed] or allowed
    if kept != declared:
        concerns.append(f"modalities {declared} → {kept} (les médias que la tâche {task!r} traite, "
                        "`TASK_DEFAULT_INPUTS`)")
        caps['modalities'] = kept
    return manifest


#: Ce qu'un manifeste `model` proposé par un rôle ne DIT pas, parce qu'un autre processus en est
#: le domicile : les ressources (la DÉCOUVERTE les mesure sur le disque, `extra_info.weights`)
#: et les descriptions (`model_descriptions`, rédigées en français depuis la fiche, la source
#: tracée). La description LONGUE vit dans l'enveloppe, que la superposition ne lit pas.
#: La SOURCE d'une description (`extra_info.description_source`) suit la description : le
#: 2026-12-15 (MossFormer2_SE_48K), le rôle en a écrit une qui citait la fiche d'un autre dépôt.
OWNED_ELSEWHERE = (('resources',), ('identity', 'description_short'),
                   ('extra_info', 'description_source'))


def enforce_owned_elsewhere(manifest, concerns):
    """Retire de la proposition ce qu'elle ne possède pas (`OWNED_ELSEWHERE`).

    Vécu le 2026-11-07 (ACE-Step) : `resources` à 0 (un « je ne sais pas » écrit comme une
    mesure, malgré la règle 10 du prompt) et la description réécrite en anglais face à la fiche
    française du catalogue — deux divergences affichées au plan à chaque proposition, jamais
    appliquées, qui noyaient celles qui comptent."""
    body = manifest.get('body') or {}
    dropped = []
    for path in OWNED_ELSEWHERE:
        holder = body
        for part in path[:-1]:
            holder = holder.get(part) if isinstance(holder, dict) else None
        if isinstance(holder, dict) and holder.pop(path[-1], None) not in (None, '', {}, []):
            dropped.append('.'.join(path))
    if dropped:
        concerns.append(f"retiré de la proposition (domicile ailleurs) : {', '.join(dropped)}")
    return manifest


def enforce_resolution_facts(manifest, repo_id, concerns, lister=repo_files, loader=None):
    """Pose `capabilities.native_resolution` quand un fichier de config du dépôt la DIT.

    Vécu le 2026-09-30 : Supra2-IMG génère en 256×256 FIXE — `pipeline_config.json` le dit —,
    mais aucun manifeste ne le portait, et l'imager lui proposait 896×512 (taille ignorée par le
    backend, image de 256 px). Le fait mécanique prime sur le jugement du LLM, comme le moteur :
    une valeur absente est posée, une valeur contraire est CORRIGÉE — et c'est dit. Le caractère
    FIXE (`min_resolution` = `max_resolution`) reste à déclarer : un `image_size` dit la taille
    de travail, pas qu'aucune autre n'est possible.
    Sauf pour une tâche dont la sortie suit l'entrée (`SIZE_FOLLOWS_INPUT_TASKS`) : la valeur
    y est RETIRÉE, d'où qu'elle vienne. À appeler APRÈS `enforce_task_facts`."""
    caps = (manifest.get('body') or {}).get('capabilities') or {}
    if caps.get('task') in SIZE_FOLLOWS_INPUT_TASKS:
        if caps.pop('native_resolution', None):
            concerns.append(f"native_resolution RETIRÉE : la sortie d'un modèle "
                            f"{caps['task']!r} suit la taille de l'entrée")
        return manifest
    values = root_config_values(repo_id, RESOLUTION_KEYS, lister=lister, loader=loader)
    sizes = {int(v) for found in values.values() for v in found.values()
             if isinstance(v, int) and not isinstance(v, bool) and v > 0}
    if len(sizes) != 1:
        if len(sizes) > 1:
            concerns.append(f"tailles contradictoires dans les configs du dépôt : {values}")
        return manifest
    n = sizes.pop()
    fact = f'{n}x{n}'
    body = manifest.setdefault('body', {})
    caps = body.setdefault('capabilities', {})
    declared = str(caps.get('native_resolution') or '').lower()
    if declared == fact:
        return manifest
    caps['native_resolution'] = fact
    source = ', '.join(sorted(values))
    concerns.append(f"native_resolution {'CORRIGÉE ' + repr(declared) + ' → ' if declared else 'POSÉE à '}"
                    f"{fact!r} (fait mécanique : {source})")
    return manifest


def consigne_role(nom):
    """Consigne système d'un RÔLE de wama-dev-ai (`prompts/<nom>.txt`) — accesseur UNIQUE.

    Il y avait QUATRE chemins vers ce dossier avant le 2026-09-09 : `cli.py::_load_prompt`,
    `run_audit.py` (via `config.PROMPTS_DIR`), un chemin ÉCRIT EN DUR dans `run_codegen.py`,
    et cette constante `PROMPTS` — jamais lue, donc morte. Quatre lectures d'un même dossier,
    c'est quatre endroits où une convention de nommage peut diverger sans que rien ne plante.

    `nom` s'écrit SANS extension (`'audit'`, `'codegen'`). Lève si le fichier manque : une
    consigne absente donnerait un rôle sans posture, ce qui rend une sortie plausible et
    fausse — exactement ce que la validation humaine doit attraper, mais trop tard.
    """
    chemin = PROMPTS / f"{nom}.txt"
    if not chemin.is_file():
        connues = sorted(p.stem for p in PROMPTS.glob('*.txt'))
        raise FileNotFoundError(f"consigne de rôle introuvable : {chemin} (connues : {connues})")
    return chemin.read_text(encoding='utf-8')


def skill_wama(app=None, domain=None, kind='generative'):
    """Skill de prompt WAMA le plus spécifique pour (app, domain, kind) → `(nom, texte)`.

    LE PONT, enfin construit (2026-09-09). Il était ANNONCÉ depuis le 2026-07-08 par trois
    fichiers — `config.py::PROMPT_SKILLS_DIR`, ce README, et la docstring de `prompt_skills.py`
    (« réutilisable depuis TOUTES les sources d'appel : … wama-dev-ai ») — et il n'existait
    dans AUCUN. Les trois descendaient de la MÊME phrase de décision, recopiée : ce n'étaient
    pas trois vérifications, c'était une intention comptée comme faite parce que le chemin
    avait été déclaré. La constante est retirée en même temps que ce pont est posé : un chemin
    déclaré sans lecteur est précisément ce qui a fait croire au pont pendant 14 mois.

    Import PARESSEUX et SANS REPLI, comme `ollama_host()` — mêmes raisons, même précédent.
    ⚠ Aucun `django.setup()` n'est requis : `prompt_skills` n'importe que `pathlib`/`re`/
    `logging`. VÉRIFIÉ empiriquement le 2026-09-09, `DJANGO_SETTINGS_MODULE` non défini —
    la promesse « importable sans Django » de sa docstring tient réellement, elle. Comme pour
    l'audit, aucun `INSTALLED_APPS` n'est chargé : un import cassé dans une app ne peut pas
    empêcher un rôle de tourner.

    ⚠ CE QUE ÇA N'EST PAS : les skills de `prompt_skills/` traitent le prompt d'un
    UTILISATEUR pour un modèle qui ne sait pas choisir (diffusion, SAM3, TTS) — ils sont
    résolus PAR LE CODE. Les consignes de DÉVELOPPEMENT sont d'une autre famille et d'un autre
    format (`.claude/skills/`, `SKILL.md` à frontmatter, choisi par l'agent) : ne pas les
    confondre, `WAMA_LLM §0bis 🔒` trace la frontière.
    """
    from wama.common.utils.prompt_skills import resolve_skill
    return resolve_skill(app=app, domain=domain, kind=kind)


def catalogue_skills():
    """`{nom: texte}` de tous les skills de prompt WAMA — pour un rôle qui explore le corpus."""
    from wama.common.utils.prompt_skills import skills_catalog
    return skills_catalog()


def fetch(url, user_agent='wama-dev-ai'):
    """GET texte via le proxy d'environnement (GitHub/HF passent par le proxy UGE).

    Le proxy COUPE certains corps à un octet fixe (`IncompleteRead`) selon leur contenu : mesuré le
    2026-12-15, la fiche PyPI de `clearvoice` brute l'était à chaque essai (11 024 octets sur
    19 508) — la route concluait « ni installé ni lisible sur PyPI » —, entière en gzip ; celle de
    `requests` l'inverse, une fois. Le corps est donc demandé compressé, puis brut sur une coupure :
    une forme passe quand l'autre est coupée."""
    import gzip
    import http.client
    cut = None
    for encoding in ('gzip', 'identity'):
        req = urllib.request.Request(url, headers={'User-Agent': user_agent,
                                                   'Accept-Encoding': encoding})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
                if r.headers.get('Content-Encoding') == 'gzip':
                    body = gzip.decompress(body)
            return body.decode('utf-8', 'replace')
        except http.client.IncompleteRead as exc:
            cut = exc
    raise cut


#: Fenêtre Ollama des rôles qui ÉCRIVENT un long objet (code de `codegen` et `backend`, manifeste
#: d'app du rôle `app`) — une valeur, que les trois portaient chacun (2026-10-16). À 16 384, le
#: défaut, la réponse se coupait : le manifeste du Translator s'arrêtait après `params`.
LONG_WRITE_NUM_CTX = 32768


def call_ollama(model, system, user_msg, num_ctx=16384, keep_alive=None,
                temperature=0.1, timeout=600):
    """Appel Ollama one-shot. `keep_alive='0'` décharge le modèle SITÔT la réponse rendue
    (au lieu des ~5 min de résidence par défaut) — c'est la parade du mode dépannage GPU,
    à passer depuis `resource_governor.pipeline_keep_alive()`. None = défaut Ollama.

    ⚠ `temperature` et `timeout` sont PARAMÈTRES depuis le 2026-09-07, et les défauts ici
    sont EXACTEMENT ceux d'avant (0.1 / 600 s) : les quatre rôles qui appellent sans les
    citer sont donc inchangés au bit près. Ils existent parce que `run_codegen` portait un
    DOUBLON de cette fonction avec trois valeurs différentes (0.2 / 32768 / 900 s) —
    remplacer sans les offrir aurait TRONQUÉ sa matière (jusqu'à 60 000 caractères servis,
    illisibles à num_ctx=16384) et raccourci son délai. *Avant de supprimer un doublon, on
    compare ; s'il diverge, on FUSIONNE — sinon la déduplication perd une capacité.*

    Par la brique COMMUNE de l'assistant depuis le 2026-10-20 (`llm_utils.llm_chat`, fournisseur
    `ollama`) : ce fichier portait son propre POST `/api/chat`. Mêmes valeurs à l'octet — fenêtre,
    résidence, température, délai, aucun plafond de jetons, aucun proxy (`trust_env=False` de la
    brique) —, et l'échec LÈVE toujours : les pilotes n'ont pas à distinguer les chemins.
    """
    from wama.common.utils.llm_utils import llm_chat
    text, error = llm_chat(
        [{'role': 'system', 'content': system}, {'role': 'user', 'content': user_msg}],
        model=model, provider='ollama', num_predict=None, num_ctx=num_ctx,
        keep_alive=keep_alive, temperature=temperature, timeout=timeout)
    if text is None:
        raise RuntimeError(f'ollama : {error}')
    return text


#: Variable d'environnement qui choisit le fournisseur de TOUS les rôles quand la ligne de
#: commande n'en impose aucun. Absente = `ollama`, le comportement d'avant à l'octet.
PROVIDER_ENV = 'WAMA_DEV_AI_PROVIDER'


def add_llm_arguments(parser, role='dev'):
    """Options `--provider` et `--model` des rôles — UNE définition pour les cinq pilotes.

    Posée le 2026-09-15 avec Albert API : chaque pilote déclarait à la main son `--model`
    « Modèle Ollama ». Ajouter un fournisseur aurait voulu dire l'ajouter cinq fois.
    """
    parser.add_argument(
        '--provider', default=os.environ.get(PROVIDER_ENV) or 'ollama',
        help=f"ollama (local) ou un fournisseur de llm_chat : albert, anthropic… "
             f"(défaut : ${PROVIDER_ENV}, sinon ollama)")
    parser.add_argument(
        '--model', default=None,
        help=f"Modèle (défaut : chaîne du rôle {role} en local, modèle par défaut du "
             f"fournisseur sinon)")
    # La garde GPU (`local_llm_guard`) est celle de TOUS les rôles depuis le 2026-10-13 : ses
    # options vivent donc ici. `--wait-max` s'appelait `--attente-max`, dans le seul rôle `model`.
    parser.add_argument(
        '--force', action='store_true',
        help="Sauter l'ATTENTE de VRAM libre en mode dépannage (GO explicite ; le keep_alive reste)")
    parser.add_argument(
        '--wait-max', type=float, default=None,
        help="Attente maximale, en secondes, que la carte se libère pour un modèle local qui n'y "
             "tient pas — et de VRAM libre en mode dépannage (défaut : la page « Seuils et "
             "limites », « Tâches de développement : attente maximale de la carte »)")
    parser.add_argument(
        '--llm-timeout', type=int, default=None, action=_LlmOverride, metavar='SECONDES',
        help="Délai d'attente de la réponse du modèle (défaut : celui du rôle, 600 à 1800 s ; "
             "0 = aucune limite côté WAMA)")
    parser.add_argument(
        '--num-ctx', type=int, default=None, action=_LlmOverride, metavar='JETONS',
        help="Fenêtre d'un modèle LOCAL, en jetons (défaut : celle du rôle, 16 384, 32 768 pour "
             "les rôles qui écrivent long) ; à garder sous celle du modèle (sa `context_length` "
             "au catalogue). Elle coûte de la VRAM")


#: Les réglages d'appel choisis en ligne de commande, qui priment sur ceux que CHAQUE rôle passe à
#: `call_llm` : `llm_timeout` (600 s par défaut, 900 pour `task` et `app`, 1800 pour `backend` ;
#: 0 = aucune limite) et `num_ctx` (16 384, ou `LONG_WRITE_NUM_CTX`). Des RÈGLES de WAMA, pas des
#: limites du modèle (Fabien, 2026-11-10) — mesuré le jour même sur le rôle `backend` d'ACE-Step
#: en local : coupé à 30 min pile par le délai, puis réponse vide par la fenêtre (26 631 jetons de
#: requête dans 32 768, « truncated » au journal d'Ollama), quand `qwen3.8` en accepte 262 144.
LLM_OVERRIDES = {}


class _LlmOverride(argparse.Action):
    """Pose `LLM_OVERRIDES[<option>]` au moment même où l'option est lue : les rôles n'ont rien à
    recopier. Un nombre négatif est refusé ; `llm_timeout=0` lève la limite."""

    def __call__(self, parser, namespace, value, option_string=None):
        if value < 0 or (self.dest == 'num_ctx' and value == 0):
            parser.error(f'{option_string} : {value} — un nombre positif'
                         + (' (0 = aucune limite)' if self.dest == 'llm_timeout' else ''))
        LLM_OVERRIDES[self.dest] = None if (self.dest == 'llm_timeout' and value == 0) else value
        setattr(namespace, self.dest, value)


def resolve_model(provider, role, model=None):
    """Modèle effectif d'un rôle.

    Local : chaîne de repli RAM-aware de `config.py`. Distant : modèle par défaut du
    fournisseur (`llm_utils.default_cloud_model`) — la VRAM de l'hôte ne dit rien d'un modèle
    qui tourne ailleurs. Résolu ICI plutôt que laissé à `llm_chat` pour que le rapport de
    sortie nomme le modèle réellement employé.
    """
    if model:
        # Un modèle NOMMÉ (ligne de commande, ou celui que la surface a tiré) passe le même
        # plancher que le tirage, et il est REFUSÉ s'il ne l'a pas — jamais remplacé (décision de
        # Fabien, 2026-12-24). Il passait sans contrôle : un rôle lancé à la main sur un petit
        # modèle échappait au niveau développement. Catalogue injoignable : le nom, comme avant.
        # Un rôle lancé pour MESURER ce modèle (le banc de code) n'y est pas soumis.
        try:
            from wama.common.services.development_models import (
                development_model, development_refusal, role_measures, role_user)
            from wama.common.utils.model_keys import catalog_key
            if role_measures():
                return model
            user = role_user()
            requested = catalog_key(model, provider)
            key = development_model(user, requested, source=provider)
        except Exception as e:
            print(f"[role_utils] catalogue indisponible ({e}) — modèle nommé non contrôlé")
            return model
        if not key:
            raise RuntimeError(development_refusal(user, source=provider, requested=requested))
        return model
    if provider == 'ollama':
        # BRIDAGE « niveau développement » (Fabien, 2026-09-22 — global à wama-dev-ai) : le
        # tirage passe par le domicile commun `development_models` (plancher sur le score coding
        # du banc, curseur 100, jamais de repli sur un petit modèle). La chaîne de `config.py`
        # finissait sur `fast`/`ultra_fast` dès que la VRAM manquait : c'est exactement le
        # modèle qui invente des imports. Sans catalogue (première installation), la chaîne
        # historique reste le dernier recours — et le dit.
        # Lancé par la surface de développement, le rôle reçoit le modèle DÉJÀ tiré pour le
        # compte (`dev_tools.role_model`) et n'arrive pas ici. Ce tirage-ci est celui d'un rôle
        # lancé à la main — avec le compte s'il est posé (`ROLE_USER_ENV`), borné au LOCAL
        # puisque le fournisseur demandé est `ollama` (le lot de ce compte peut contenir un
        # distant souverain, qu'un appel Ollama ne saurait pas servir).
        try:
            from wama.common.services.development_models import (
                development_model, development_refusal, role_user)
            user = role_user()
            key = development_model(user, source='ollama')
        except Exception as e:      # catalogue injoignable : pas une raison de bloquer un rôle
            print(f"[role_utils] catalogue indisponible ({e}) — chaîne de repli de config.py")
            from config import select_model_for_role
            return select_model_for_role(role)[1].ollama_id
        if not key:
            raise RuntimeError(development_refusal(user))
        from wama.common.utils.model_keys import model_id
        return model_id(key)
    # ⚠ Reste HORS du niveau développement (2026-10-13, consigné `WAMA_LLM.md`) : un fournisseur
    # distant nommé à la main SANS modèle prend son modèle par défaut. La surface de
    # développement ne passe jamais par ici (elle donne toujours le modèle tiré).
    from wama.common.utils.llm_utils import default_cloud_model
    return default_cloud_model(provider)


def call_llm(provider, model, system, user_msg, num_ctx=16384, keep_alive=None,
             temperature=0.1, timeout=600):
    """Appel one-shot d'un rôle, quel que soit le fournisseur.

    `ollama` → `call_ollama` inchangé (keep_alive et num_ctx compris). Tout autre fournisseur
    → `llm_chat`, la passerelle LiteLLM commune à l'assistant : un seul endroit sait router
    vers Albert. `num_ctx` et `keep_alive` n'y ont pas de sens (fenêtre et résidence sont
    gérées par le fournisseur) ; `num_predict=None` ne plafonne pas la réponse, comme Ollama.

    Lève `RuntimeError` en cas d'échec, comme `call_ollama` lève sur une erreur HTTP : les
    pilotes n'ont pas à distinguer les deux chemins.

    Distant : par `chat_with_source`, la brique de l'appel à un fournisseur DÉCLARÉ (2026-10-13)
    — avec le COMPTE du rôle quand la surface l'a posé (`role_user`) : SA clé, et la garde cloud
    commune (profil « 100 % local », modèle non ouvert par sa clé) qui refuse AVANT l'appel. Sans
    compte (rôle lancé à la main), aucune clé n'est passée : celle de l'instance, comme avant.
    `think=True` : la valeur que `llm_chat` prenait par défaut ici — rien ne change pour le modèle.
    `--llm-timeout` et `--num-ctx` (`LLM_OVERRIDES`) priment sur le `timeout` et la fenêtre du rôle.
    """
    timeout = LLM_OVERRIDES.get('llm_timeout', timeout)
    num_ctx = LLM_OVERRIDES.get('num_ctx', num_ctx)
    if provider == 'ollama':
        return call_ollama(model, system, user_msg, num_ctx=num_ctx, keep_alive=keep_alive,
                           temperature=temperature, timeout=timeout)
    from wama.common.services.development_models import role_user
    from wama.common.utils.llm_utils import chat_with_source
    from wama.model_manager.services.cloud_models import CloudAccessRefused
    try:
        text, error = chat_with_source(
            provider, model or None,
            [{'role': 'system', 'content': system}, {'role': 'user', 'content': user_msg}],
            user=role_user(), num_predict=None, think=True,
            temperature=temperature, timeout=timeout)
    except CloudAccessRefused as refused:
        raise RuntimeError(f'{provider} : {refused}') from refused
    if text is None:
        from wama.common.services.source_quota import saturation_reason
        reason = saturation_reason(role_user(), provider, model or '')
        if reason:
            return _relay(provider, reason, error, system, user_msg, num_ctx, temperature, timeout,
                          model=model or '')
        raise RuntimeError(f'{provider} : {error}')
    return text


def _relay(provider, reason, error, system, user_msg, num_ctx, temperature, timeout, model=''):
    """L'appel d'un fournisseur que la brique commune vient de NOTER saturé ou en panne
    (`llm_chat` → `source_quota.note_saturation` : limite de débit, coupure — reconnues par le
    statut ou le type d'erreur, jamais par le texte), rejoué UNE fois sur le TIRAGE de
    développement du compte, qui écarte la source notée (`dev_cloud_keys` → `drop_unavailable`) :
    un autre souverain ouvert à ce compte, ou un modèle local sous la garde GPU commune. Le relais
    de l'assistant (`assistant_engine._failover_target`, `ROADMAP §8d` étape 2), pour les rôles.

    Remplace le 2026-10-20 la reprise « toujours en local » sur une expression du TEXTE d'erreur
    (`REMOTE_CUT`) : ILaaS coupe les requêtes longues (2 min 55 à 5 min, 15-16/10) — `Connection
    error`, `InternalServerError`, `timed out`, que la brique classe déjà en panne par leur type.

    Depuis le 2026-12-19 (décision de Fabien : « essayer jusqu'à retrouver un modèle qui tourne »),
    un fournisseur qui RÉPOND par une panne n'a que ce `model` noté : le tirage peut rendre un autre
    de SES modèles. Seul le modèle qui vient d'échouer est refusé comme relais."""
    from wama.common.services.development_models import development_model, role_user
    from wama.common.utils.model_keys import model_id, split_key
    picked = development_model(role_user())
    source = split_key(picked)[0] if picked else ''
    if not picked or (source == provider and (not model or model_id(picked) == model)):
        # Plus aucun distant à tirer : le local, s'il y en a un du niveau. Sinon dire CE QUI s'est
        # passé (2026-12-02) — le refus générique du tirage local (« ouvrez Albert dans votre
        # profil ») était servi à un compte qui l'avait ouvert, et dont la requête venait d'être
        # coupée par Albert : deux fois le même jour, l'assistant puis le rôle `backend`.
        from wama.common.services.development_models import development_model as draw
        local = draw(role_user(), source='ollama')
        if not local:
            raise RuntimeError(
                f"{provider} {reason} ({(error or '')[:160]}) — et aucun relais : pas d'autre "
                "fournisseur de niveau développement ouvert à ce compte, pas de modèle local de ce "
                "niveau. Une requête LONGUE coupée par le fournisseur se rejoue en matière réduite "
                "(`compact`, quand le rôle l'offre), ou après la note de panne (quelques minutes).")
        picked, source = local, 'ollama'
    target = model_id(picked)
    print(f'[role_utils] {provider} {reason} ({(error or "")[:90]}) — relais UNE fois : '
          f'{source}:{target}')
    RELAYS.append({'from': provider, 'provider': source, 'model': target, 'reason': reason})
    if source == 'ollama':
        # L'attente du RÔLE (`--wait-max`, sinon la page des seuils), pas un délai propre au relais.
        keep_alive = local_llm_guard('ollama', target, wait_max=ROLE_WAIT_MAX,
                                     log=lambda m: print(f'[role_utils] {m}'))
        return call_ollama(target, system, user_msg, num_ctx=num_ctx, keep_alive=keep_alive,
                           temperature=temperature, timeout=timeout)
    from wama.common.utils.llm_utils import chat_with_source
    text, error = chat_with_source(
        source, target,
        [{'role': 'system', 'content': system}, {'role': 'user', 'content': user_msg}],
        user=role_user(), num_predict=None, think=True, temperature=temperature, timeout=timeout)
    if text is None:
        raise RuntimeError(f'{source} (relais de {provider}) : {error}')
    return text


#: L'ACCORD de libérer la carte que porte toute tâche de DÉVELOPPEMENT (décision de Fabien du
#: 2026-12-22 : « ça me va comme pour Qwen4 en tâche de développement ») — le motif que la garde
#: transmet au canal commun (`obtain_vram`) quand le modèle local tiré ne tient pas dans le libre.
DEVELOPMENT_RELEASE = 'tâche de développement'

#: L'attente que le rôle a passée à sa garde (`--wait-max`), reprise par son relais (`_relay`) ;
#: None = la page « Seuils et limites ». Un rôle est un processus : une valeur par processus.
ROLE_WAIT_MAX = None


def development_wait_s() -> float:
    """L'attente maximale de la carte par une tâche de développement, en secondes — la règle de la
    page « Seuils et limites » (`accounts.limits.DEVELOPMENT_CARD_WAIT`, réglage d'instance)."""
    from wama.accounts import limits
    return 60.0 * max(0, int(limits.general_rule(limits.DEVELOPMENT_CARD_WAIT) or 0))


def local_llm_guard(provider, model, *, force=False, wait_max=None,
                    release_reason=DEVELOPMENT_RELEASE, log=print):
    """La garde GPU d'un appel de rôle — `keep_alive` à passer à `call_llm`.

    La parade du gouverneur en mode dépannage (`WAMA_GPU_SAFE_MODE`), écrite dans le seul rôle
    `model` jusqu'au 2026-10-13 alors que ce README la demandait à « tout rôle qui appellera
    Ollama » : `wait_for_free_vram()` avant l'appel (on ne s'empile pas sur une charge en cours)
    et `keep_alive='0'` (déchargement sitôt la réponse rendue). Un fournisseur distant ne charge
    rien sur ce GPU : aucune garde.

    `release_reason` : l'ACCORD de libérer la carte (règle du gouverneur, B1 — jamais de
    déchargement d'office). Une tâche de développement le porte (`DEVELOPMENT_RELEASE`, décision
    du 2026-12-22 ; jusque-là seul l'audit le passait, sur `--free-vram`) : quand le modèle ne tient
    pas dans le libre, la garde ATTEND, au plus `wait_max`, que les tâches des autres process
    finissent (`gpu_is_busy`, sans rien demander), puis transmet l'accord par le canal commun
    (`obtain_vram`, close dès que chacun a répondu) — la règle de l'accord d'une card
    (`task_skeleton._differer_faute_de_vram`). Un modèle que la carte vidée ne tiendrait pas (qwen4) :
    la garde demande ce qu'elle peut libérer au mieux (`card_ceiling_gb`), et Ollama passe le reste au
    processeur — c'est dit ; le mode dépannage n'attend pas plus que ce plafond.

    Le BESOIN est celui que le squelette des tâches retiendrait (`task_skeleton.model_vram_need` :
    la cascade commune du catalogue, mesurée → source → déclarée → preset, moins ce que l'Ollama hôte
    en tient déjà), jamais `config.py` ; « rien à attendre » et « inconnu » se distinguent comme au
    lot de l'assistant (`development_models.responsive_lot`, par `auto_model.vram_needed_gb`).
    « Déjà chargé » est la décision du squelette, et elle seule : plus rien à prendre (`need` None).
    Jusqu'au 2026-12-22 la garde y ajoutait « l'Ollama hôte en tient une part », pour ne pas faire
    décharger un modèle chargé EN PARTIE — un fonctionnement divergent (relevé de Fabien) : la ligne
    de résidence pèse désormais sa part sur la carte (`ModelRegistry.resident_row`), et le reste
    demandé se traite comme pour une card, accord compris. Besoin inconnu : ni attente ni
    libération, et on le DIT.
    `force` saute l'ATTENTE, jamais le keep_alive. Refus : `SystemExit`, avec qui tient la carte.
    `effective_free_gb` lit la carte par nvidia-smi depuis le 2026-11-04 et n'ouvre plus de
    contexte CUDA dans ce process.
    `wait_max` (secondes) : None = la page « Seuils et limites » (`development_wait_s`, 2026-12-22 ;
    300 s écrits ici jusque-là, 1800 au banc du code). Retenu pour le relais du rôle (`ROLE_WAIT_MAX`).
    """
    global ROLE_WAIT_MAX
    ROLE_WAIT_MAX = wait_max
    if provider != 'ollama':
        log(f'[gpu] fournisseur distant ({provider}) — aucune charge GPU locale, pas d\'attente')
        return None
    from wama.common.services.resource_governor import (
        card_ceiling_gb, effective_free_gb, gpu_safe_mode, holders_summary, obtain_vram,
        pipeline_keep_alive, tenant_id, wait_for_free_vram)
    from wama.common.utils.auto_model import vram_needed_gb
    from wama.common.utils.model_keys import catalog_key
    from wama.common.utils.task_skeleton import model_vram_need
    keep_alive = pipeline_keep_alive()
    must_wait = gpu_safe_mode() and not force
    if not (must_wait or release_reason):
        log(f'[gpu] keep_alive={keep_alive!r} (mode dépannage éteint : aucune attente)')
        return keep_alive
    key = catalog_key(model, 'ollama')
    need = model_vram_need(key)
    if need is None and vram_needed_gb(key) is None:
        log(f'[gpu] besoin VRAM de {model} inconnu au catalogue — ni attente ni libération '
            f'possibles ; keep_alive={keep_alive!r}')
        return keep_alive
    if need is None:
        log(f'[gpu] {model} est déjà chargé par Ollama — rien à attendre ; keep_alive={keep_alive!r}')
        return keep_alive
    import time
    if wait_max is None:
        wait_max = development_wait_s()
    end = time.monotonic() + (0.0 if force else max(0.0, wait_max))
    # Ce que la carte vidée peut offrir au mieux : au-delà, Ollama passe le reste au processeur, et
    # aucune attente ne le changerait (le mode dépannage n'attend donc pas plus que ce plafond).
    target, ceiling = need, card_ceiling_gb()
    if ceiling is not None and ceiling < need:
        log(f'[gpu] {model} demande {need:.1f} Go, la carte vidée en offre au mieux '
            f'{ceiling:.1f} : Ollama passera le reste au processeur')
        target = ceiling
    if release_reason and effective_free_gb() < need:
        # On attend la fin des tâches des autres process SANS rien demander (une demande vivante
        # rend l'assistant muet), puis UNE demande, close dès que chacun a répondu — la règle de
        # l'accord d'une card (`task_skeleton._differer_faute_de_vram`, même jour). `--force` ne
        # les attend pas.
        from wama.common.services.resource_governor import gpu_is_busy
        from wama.common.utils.task_skeleton import DIFFEREMENT_DELAI_S
        me = tenant_id()
        if gpu_is_busy(exclude_tenant=me) and time.monotonic() < end:
            log(f'[gpu] libération de la carte ACCORDÉE ({release_reason}) : elle partira quand les '
                f'tâches en cours auront fini ({wait_max:.0f} s au plus) — {holders_summary()}')
            while gpu_is_busy(exclude_tenant=me) and time.monotonic() < end:
                time.sleep(min(DIFFEREMENT_DELAI_S, max(0.0, end - time.monotonic())))
        log(f'[gpu] libération de la carte ACCORDÉE ({release_reason}) : {target:.1f} Go — '
            'demande envoyée aux services')
        ok, free = obtain_vram(target, requester=me, reason=release_reason,
                               console=lambda m: log(f'[gpu] {m}'), stop_once_answered=True)
        if not ok:
            who = holders_summary()
            log(f'[gpu] {free:.1f} Go libres : on part quand même, Ollama partage le modèle avec '
                'le processeur' + (f' — {who}' if who else ''))
    if not must_wait:
        return keep_alive
    ok, free = wait_for_free_vram(target, timeout_s=max(0.0, end - time.monotonic()),
                                  console=lambda m: log(f'[gpu] {m}'))
    if not ok:
        who = holders_summary()
        # Refus DIT, jamais un défaut silencieux (contrat de `wait_for_free_vram`).
        raise SystemExit(
            f"[gpu] REFUS : {free:.1f} Go libres < {target:.1f} Go requis pour {model} après "
            f"{wait_max:.0f} s d'attente (mode dépannage GPU)" + (f" — {who}" if who else '')
            + ". Réessayer plus tard, ou --force sur GO explicite.")
    log(f'[gpu] VRAM libre {free:.1f} Go ≥ {target:.1f} Go requis — keep_alive={keep_alive!r}')
    return keep_alive


def extract_json(text):
    """Premier objet JSON équilibré du texte (les modèles emballent parfois en ```json)."""
    text = re.sub(r'^```(?:json)?|```$', '', text.strip(), flags=re.M)
    start = text.find('{')
    if start < 0:
        raise ValueError('aucun JSON dans la réponse')
    depth = 0
    for i, c in enumerate(text[start:], start):
        depth += (c == '{') - (c == '}')
        if depth == 0:
            return json.loads(text[start:i + 1])
    raise ValueError('JSON non équilibré')


#: Les relais joués dans ce processus (`_relay`) : `write_output` en tire QUI a répondu.
RELAYS = []


def write_output(role, slug, payload):
    """Rapport horodaté dans outputs/ — TOUJOURS PENDING_HUMAN_VALIDATION.

    Un relais (`_relay`) a répondu à la place du fournisseur demandé : la sortie porte le
    fournisseur et le modèle qui l'ont ÉCRITE, la demande restant sous `requested` (2026-10-29 :
    une glu de qwen3.8 local, relayée d'ILaaS en panne, était attribuée à mistral-small — et
    `app_sandbox glue` l'annonçait ainsi)."""
    from datetime import datetime
    if RELAYS and ('provider' in payload or 'model' in payload):
        payload = {**payload, 'requested': {'provider': payload.get('provider'),
                                            'model': payload.get('model')},
                   'provider': RELAYS[-1]['provider'], 'model': RELAYS[-1]['model'],
                   'relayed': list(RELAYS)}
    OUTPUTS.mkdir(exist_ok=True)
    horodatage = datetime.now().strftime('%Y-%m-%d_%H-%M')
    # Le nom d'une CLÉ dans un nom de fichier : l'assainissement du corpus de manifestes (`:` →
    # `__`, `/` → `~`). Le slug gardait le `:` d'une clé de catalogue (2026-11-07 : 41 sorties
    # `model_huggingface:…` illisibles depuis Windows, où `:` est interdit).
    from wama.common.management.commands.manifest_export import _nom_fichier
    try:
        name = _nom_fichier(slug)
    except ValueError:                    # un slug composé qui porte déjà `__` : jamais une clé
        name = slug.replace(':', '_').replace('/', '_')
    sortie = OUTPUTS / f"{role}_{name}_{horodatage}.json"
    sortie.write_text(json.dumps({'status': 'PENDING_HUMAN_VALIDATION', 'role': role,
                                  **payload}, ensure_ascii=False, indent=2), encoding='utf-8')
    return sortie


def manifest_examples(dossier, *, prefer_source='', want_composed=None, limit=2) -> str:
    """
    Exemples du corpus choisis PAR NATURE — le few-shot d'un rôle, pas le premier fichier venu.

    Pourquoi (2026-09-19) : `run_scout.py` prenait `sorted(glob)[:1]`, c'est-à-dire le premier
    par ORDRE ALPHABÉTIQUE — `albert__bge-m3.json`, un modèle CLOUD servi par une API, comme
    unique exemple pour traduire un dépôt HuggingFace LOCAL. Un exemple hors nature enseigne
    la mauvaise forme : il n'a ni poids, ni composition, ni moteur. `run_model_manifest.py`
    faisait déjà le choix par nature (un COMPOSÉ + un simple) : ce corps est le sien, déplacé
    ici pour que les deux rôles le partagent au lieu de le dupliquer.

    `prefer_source` : préfixe de nom de fichier privilégié (`huggingface__`, `ollama__`…) — le
    corpus assainit `:` en `__`, donc la source d'une clé est son préfixe.
    `want_composed` : True = privilégier ceux qui déclarent `composition.runtime`, False =
    l'éviter, None = prendre un de chaque (le défaut, qui montre les deux formes).
    """
    fichiers = sorted(Path(dossier).glob('*.json'))
    if prefer_source:
        meme_nature = [f for f in fichiers if f.name.startswith(prefer_source)]
        fichiers = meme_nature + [f for f in fichiers if f not in meme_nature]

    composes, simples = [], []
    for f in fichiers:
        try:
            d = json.loads(f.read_text(encoding='utf-8'))
        except Exception:
            continue
        cible = composes if ((d.get('body') or {}).get('composition') or {}).get('runtime') else simples
        cible.append(f)

    if want_composed is True:
        choisis = (composes + simples)[:limit]
    elif want_composed is False:
        choisis = (simples + composes)[:limit]
    else:                      # un de chaque forme, dans l'ordre de préférence de nature
        choisis = [x for x in (composes[:1] + simples[:1]) if x][:limit]
    return '\n\n'.join(f.read_text(encoding='utf-8') for f in choisis)
