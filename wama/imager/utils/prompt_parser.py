"""
Prompt file parser for batch image generation.
Supports text (one prompt per line), JSON, and YAML formats.
"""

import json
import logging
from pathlib import Path
from typing import List, Dict, Any

logger = logging.getLogger(__name__)

#: Les formats de lot PROPRES à l'imager, en plus des formats communs (`batch_parsers.batch_file_refusal`,
#: son `extra`) : ce parseur les lit (`parse_json_prompts`, `parse_yaml_prompts`). Déclarés ICI une fois
#: (2026-12-15) : la card, la barre de détection et l'importeur du gestionnaire en recopiaient la liste.
EXTRA_PROMPT_FILE_FORMATS = ('json', 'yaml', 'yml')


def parse_prompt_file(file_path: str) -> List[Dict[str, Any]]:
    """
    Parse a prompt file and return a list of prompt configurations.

    Automatically detects format based on file extension:
    - .txt: One prompt per line
    - .json: JSON array or object
    - .yaml/.yml: YAML format

    Args:
        file_path: Path to the prompt file

    Returns:
        List of dicts, each containing at least 'prompt' key,
        and optionally: negative_prompt, steps, guidance_scale, width, height, seed
    """
    path = Path(file_path)
    ext = path.suffix.lower()

    if ext == '.json':
        return parse_json_prompts(file_path)
    elif ext in ('.yaml', '.yml'):
        return parse_yaml_prompts(file_path)
    else:
        return parse_text_prompts(file_path)


def parse_text_prompts(file_path: str) -> List[Dict[str, Any]]:
    """
    Parse a text file with one prompt per line.

    - Empty lines are skipped
    - Lines starting with # are treated as comments
    - Leading/trailing whitespace is stripped

    Format:
        A beautiful sunset over mountains
        A cyberpunk city at night
        # This is a comment
        A medieval castle in a forest
    """
    prompts = []

    # Le texte d'un fichier de lot se lit par le lecteur COMMUN des lots (`extract_batch_file_text`,
    # `document_text.read_text`), le format de chacun compris (2026-12-15) : ce parseur ouvrait tout
    # fichier en texte brut, et un `.pdf` ou un `.docx` de consignes — formats de lot que la card et
    # « Envoyer vers » acceptent — donnait ses octets pour prompts.
    from wama.common.utils.batch_parsers import extract_batch_file_text
    content = extract_batch_file_text(str(file_path))

    # Batch structuré (CSV à en-têtes OU balises -p "prompt" --steps 30 …) ?
    from wama.common.utils.batch_parsers import is_structured_batch_text
    if is_structured_batch_text(content):
        return _parse_unified_prompts(content)

    for line in content.splitlines():
        line = line.strip()

        # Skip empty lines and comments
        if not line or line.startswith('#'):
            continue

        prompts.append({'prompt': line})

    logger.info(f"Parsed {len(prompts)} prompts from text file")
    return prompts


def _parse_unified_prompts(content: str) -> List[Dict[str, Any]]:
    """Parse un batch structuré (CSV à en-têtes OU balises) pour la génération d'images.

    ``prompt`` (col. ``prompt``/``text`` ou balise ``-p``) est requis. Les autres
    colonnes/options alimentent les paramètres (steps, guidance_scale, width,
    height, seed, num_images, model, negative_prompt…). ``output``/``-o`` et la
    référence (``reference``/``-r``, l'image qui guide le rendu) sont transportés — la référence
    sous son RÔLE de ligne (`reference`), que la création reçoit (`creer_lot_de_prompts`).
    """
    from wama.common.utils.batch_parsers import parse_structured_batch_text

    norm_items, _warnings = parse_structured_batch_text(content)
    prompts: List[Dict[str, Any]] = []
    for parsed in norm_items:
        if not parsed.get('prompt'):
            logger.warning(f"Ligne {parsed.get('line_num')} sans prompt ignorée")
            continue

        cfg: Dict[str, Any] = {'prompt': parsed['prompt']}
        for key, val in (parsed.get('options') or {}).items():
            cfg[key] = val
        if parsed.get('output'):
            cfg['output_filename'] = parsed['output']
        if parsed.get('reference'):
            cfg['reference'] = parsed['reference']
        prompts.append(cfg)

    logger.info(f"Parsed {len(prompts)} prompts (batch structuré)")
    return prompts


def parse_json_prompts(file_path: str) -> List[Dict[str, Any]]:
    """
    Parse a JSON file containing prompts.

    Supported formats:

    1. Array of objects:
        [
            {"prompt": "A sunset", "steps": 30},
            {"prompt": "A city", "negative_prompt": "ugly"}
        ]

    2. Array of strings:
        ["A sunset", "A city", "A castle"]

    3. Single object:
        {"prompt": "A sunset", "steps": 30}
    """
    with open(file_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    prompts = []

    if isinstance(data, list):
        for item in data:
            if isinstance(item, str):
                prompts.append({'prompt': item})
            elif isinstance(item, dict):
                if 'prompt' in item:
                    prompts.append(item)
                else:
                    logger.warning(f"Skipping JSON item without 'prompt' key: {item}")
            else:
                logger.warning(f"Skipping invalid JSON item: {item}")

    elif isinstance(data, dict):
        if 'prompt' in data:
            prompts.append(data)
        elif 'prompts' in data and isinstance(data['prompts'], list):
            # Support for {"prompts": [...]} format
            return parse_json_prompts_list(data['prompts'])
        else:
            logger.warning("JSON object has no 'prompt' key")

    else:
        raise ValueError(f"Invalid JSON format: expected array or object")

    logger.info(f"Parsed {len(prompts)} prompts from JSON file")
    return prompts


def parse_json_prompts_list(items: List) -> List[Dict[str, Any]]:
    """Parse a list of prompt items from JSON."""
    prompts = []
    for item in items:
        if isinstance(item, str):
            prompts.append({'prompt': item})
        elif isinstance(item, dict) and 'prompt' in item:
            prompts.append(item)
    return prompts


def parse_yaml_prompts(file_path: str) -> List[Dict[str, Any]]:
    """
    Parse a YAML file containing prompts.

    Supported formats:

    1. List of objects:
        - prompt: "A sunset"
          steps: 30
        - prompt: "A city"
          negative_prompt: "ugly"

    2. List of strings:
        - "A sunset"
        - "A city"

    Requires PyYAML to be installed.
    """
    try:
        import yaml
    except ImportError:
        raise ImportError(
            "PyYAML is required for YAML prompt files. "
            "Install it with: pip install pyyaml"
        )

    with open(file_path, 'r', encoding='utf-8') as f:
        data = yaml.safe_load(f)

    prompts = []

    if isinstance(data, list):
        for item in data:
            if isinstance(item, str):
                prompts.append({'prompt': item})
            elif isinstance(item, dict):
                if 'prompt' in item:
                    prompts.append(item)
                else:
                    logger.warning(f"Skipping YAML item without 'prompt' key: {item}")
            else:
                logger.warning(f"Skipping invalid YAML item: {item}")

    elif isinstance(data, dict):
        if 'prompt' in data:
            prompts.append(data)
        elif 'prompts' in data and isinstance(data['prompts'], list):
            for item in data['prompts']:
                if isinstance(item, str):
                    prompts.append({'prompt': item})
                elif isinstance(item, dict) and 'prompt' in item:
                    prompts.append(item)

    else:
        raise ValueError(f"Invalid YAML format: expected list or object")

    logger.info(f"Parsed {len(prompts)} prompts from YAML file")
    return prompts


def prompt_line(config: Dict[str, Any], number: int) -> Dict[str, Any]:
    """Un prompt lu (balises, CSV, JSON, YAML) sous la forme d'une LIGNE de lot : sa consigne, sa
    référence, et ses options — que lit la brique commune (`batch_parsers.line_settings`, sur le schéma
    du mode). Remplace `validate_prompt_config` (2026-12-04), une liste blanche de huit réglages avec
    ses propres bornes, à côté du schéma : les autres se perdaient."""
    own = ('prompt', 'output_filename', 'reference')
    return {'line_num': number, 'prompt': str(config.get('prompt') or '').strip(),
            'reference': config.get('reference'),
            'options': {name: value for name, value in config.items() if name not in own}}
