"""
Clé de CATALOGUE d'un modèle ↔ identifiant dans sa source — UNE sémantique pour tout WAMA.

La clé `AIModel.model_key` s'écrit `<source>:<identifiant>` : `imager:hunyuan-image-2.1`,
`huggingface:Bartholomheow/Supra2-IMG-ONNX`, `ollama:qwen3:4b`, `anonymizer:yolo:yolo11n.pt`.
**Seul le PREMIER segment est la source**, et une source se RECONNAÎT au vocabulaire
`ModelSource` — jamais à la forme de la chaîne.

POURQUOI UNE BRIQUE (2026-09-29, portage de l'imager sur la route F4b). La conversion était
réécrite une douzaine de fois, avec DEUX sémantiques qui divergent : `split(':', 1)[-1]` rend
`qwen3:4b` pour `ollama:qwen3:4b`, `rsplit(':', 1)[-1]` rend `4b` — juste pour un poids YOLO,
faux pour un tag Ollama. Et chaque app qui passait aux clés entières (synthesizer 09/01)
réécrivait sa propre tolérance à l'ancien identifiant nu (`engine_for_model`).

CE QU'ELLE NE FAIT PAS : départager un backend par `SUPPORTED_MODELS`. `backend_for_model`
compare le DERNIER segment (`yolo11n.pt`), une autre question — celle du vocabulaire d'un
backend, pas de l'espace de clés d'une app.
"""
from __future__ import annotations

#: Valeur d'un select de modèle qui demande le tirage au lancement (`auto_model.AUTO`).
AUTO = 'auto'
#: « auto » BORNÉ À UNE TÂCHE : `auto:text-to-music` (2026-10-01) — l'« auto » d'un GROUPE quand
#: un select réunit plusieurs tâches (composer : musique / ambiances). Jamais une clé de catalogue.
AUTO_TASK_PREFIX = 'auto:'


def auto_default() -> str:
    """« auto » comme DÉFAUT d'une colonne JSON de modèle — celle qui garde plusieurs valeurs
    (2026-12-21, `WAMA_QUALITE §10.12.1`) : Django veut un appelable, jamais une valeur partagée."""
    return AUTO


def off_default() -> bool:
    """« éteint » comme DÉFAUT d'une colonne JSON d'interrupteur — celle qui garde ses deux états
    (2026-12-26, `WAMA_QUALITE §10.12.1`, voie 1). Une fonction NOMMÉE plutôt que `bool` : le
    manifeste d'une app n'admet en tête d'expression que `dict`, `list` ou un chemin `wama.…`
    (`manifests/codegen/source_safety.EXPRESSION_ROOTS`), et ses jumelles en naissent."""
    return False


def auto_task(value) -> str:
    """La tâche d'un « auto » borné (`auto:text-to-music` → `text-to-music`), sinon ''."""
    value = (value or '').strip()
    return value[len(AUTO_TASK_PREFIX):] if value.startswith(AUTO_TASK_PREFIX) else ''
#: Préfixe des CANDIDATS de prospection (`prospect_ollama.PROPOSED_PREFIX`) — une source de fait.
PROPOSED = 'proposed'


def _known_sources() -> set:
    """Sources déclarées (`ModelSource`) + le préfixe des candidats. Import tardif : le module
    reste importable hors Django (un backend l'appelle), il ne reconnaît alors aucune source."""
    try:
        from wama.model_manager.models import ModelSource
        return set(ModelSource.values) | {PROPOSED}
    except Exception:
        return {PROPOSED}


def split_key(value: str) -> tuple:
    """`(source, identifiant)` — source vide quand la valeur n'est pas une clé de catalogue."""
    value = (value or '').strip()
    head, sep, tail = value.partition(':')
    if sep and head in _known_sources():
        return head, tail
    return '', value


def model_id(value: str) -> str:
    """L'identifiant DANS sa source : `imager:hunyuan-image-2.1` → `hunyuan-image-2.1`. Une
    valeur déjà nue est rendue telle quelle (lecture tolérante des lignes d'avant migration)."""
    return split_key(value)[1]


def backend_model_id(value: str) -> str:
    """L'identifiant qu'un backend DÉCLARE dans son `SUPPORTED_MODELS` : le DERNIER segment de la
    clé (`anonymizer:yolo:yolo11n.pt` → `yolo11n.pt`, `github:Phhofm/models:<tag>` → `<tag>`).

    L'AUTRE question de l'en-tête (« le vocabulaire d'un backend, pas l'espace de clés d'une
    app ») : c'est la règle de `backend_for_model`, écrite en ligne quatre fois jusqu'au
    2026-10-07 (`manager.backend_for_model`, `manager._unserved_by_task_contract`,
    `backend_inventory`, `backend_proposals.model_id_of`). Elle coïncide avec `model_id` pour
    toute clé à DEUX segments ; une clé à trois (une version GitHub, `github:owner/repo:tag`)
    les sépare — c'est alors celle-ci qu'un backend reçoit à sa construction."""
    return (value or '').rsplit(':', 1)[-1]


def catalog_key(value: str, default_source: str) -> str:
    """La clé de catalogue d'une valeur de modèle : une clé est rendue telle quelle, un
    identifiant nu reçoit `default_source` (l'app qui l'a écrit), `auto` et le vide restent.

    C'est la tolérance d'ENTRÉE d'une app passée aux clés entières : l'assistant, un fichier de
    lot, une ligne écrite avant la migration donnent encore l'identifiant nu."""
    value = (value or '').strip()
    if not value or value == AUTO or auto_task(value):
        return value
    source, _ = split_key(value)
    # Le nom de l'app JUMELLE (`composer_01`) n'est pas une source du catalogue : sans ce second test, chaque
    # enregistrement d'une de ses cards ajoutait un préfixe (2026-12-04).
    return value if source or value.startswith(f'{default_source}:') else f'{default_source}:{value}'


def resolve_catalog_key(value: str, default_source: str) -> str:
    """`catalog_key`, plus la PROVENANCE : une valeur qui n'est la clé d'aucune ligne mais la
    `platform_ref` d'une ligne (`huggingface:black-forest-labs/FLUX.1-dev`) rend la clé de cette
    ligne (`imager:flux-1-dev`). Les deux s'écrivent `<plateforme>:<identifiant>` : l'assistant,
    qui lit l'une et l'autre au catalogue, a écrit la provenance à la place de la clé (génération
    #1163, 2026-10-30 → « aucun backend résolu »). Une seule requête, et seulement quand la
    valeur n'est pas déjà une clé du catalogue ; hors Django, `catalog_key` seul."""
    key = catalog_key(value, default_source)
    if not split_key(key)[0]:
        return key
    try:
        from wama.model_manager.models import AIModel
        if AIModel.objects.filter(model_key=key).exists():
            return key
        owner = (AIModel.objects.filter(platform_ref__iexact=key, is_proposed=False)
                 .values_list('model_key', flat=True).first())
        return owner or key
    except Exception:
        return key
