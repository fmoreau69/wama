"""Le MODÈLE de chaque rôle, tel que la card le demande — lecture COMMUNE aux backends (ORM-free).

`options` porte les valeurs EFFECTIVES de la card (`params.py`, modèle événementiel §23.2quater) :
`vision_model`, `llm_model`, `asr_model`. « auto » garde le comportement HISTORIQUE de chaque
backend — la cascade vision (`image_backend`), les tiers de `llm_utils.get_describer_model` —, une
clé de catalogue désigne le modèle, qui n'est JAMAIS remplacé en silence s'il ne répond pas (la
règle du transcriber : un modèle explicite qui échoue est une erreur dite, pas un repli).

La VISION se nomme par sa clé de catalogue, locale ou distante (2026-12-24, décision de Fabien :
« ouvre le Describer aux distants » — `options_cloud` du select `vision_model`) ; la glu tire
« auto » par le tirage commun de ce select (`workers._see`). Le LANGAGE ouvre les distants
depuis le 2026-12-10 (`options_cloud` du select `llm_model`) : la glu pose dans `options` le modèle
que la card vaut au lancement (`llm_utils.card_llm_key` — sous « auto », un distant tiré pour le
compte quand son profil l'ouvre) et le compte (`options['user']`), que les backends passent aux
aides de `llm_utils` : un distant part avec la clé et la porte de confidentialité du compte, jamais
la clé de l'instance pour lui.
"""
from wama.common.utils.auto_model import is_auto

#: Le modèle de légendage local du describer (repli historique de la cascade vision).
BLIP_KEY = 'describer:blip'


_OWNER = 'le Describer'


def llm_for(options: dict, content_type: str, output_style: str):
    """`(nom, fournisseur)` du modèle de LANGAGE pour ce contenu et ce style : sous « auto », le
    tier historique (`get_describer_model`, fournisseur du réglage global) ; sinon le modèle
    désigné, chez Ollama ou chez son fournisseur distant (lecture COMMUNE `llm_utils.card_llm`)."""
    from wama.common.utils.llm_utils import card_llm, get_describer_model
    return card_llm((options or {}).get('llm_model'),
                    auto=lambda: get_describer_model(content_type, output_style), owner=_OWNER,
                    app_id='describer')


def llm_key_of(model: str, provider) -> str:
    """La clé de catalogue du modèle de LANGAGE appelé, distant compris — ce que la ligne retient."""
    from wama.common.utils.llm_utils import llm_catalog_key
    return llm_catalog_key(model, provider) or catalog_key_of(model)


def is_remote(key: str) -> bool:
    """La clé désigne-t-elle un modèle d'un FOURNISSEUR distant déclaré (`external_sources`) ? Lu sur
    la source, sans base : un backend appelé seul le sait aussi."""
    from wama.common.utils.llm_utils import declared_llm_source
    from wama.common.utils.model_keys import split_key
    source, model_id = split_key(key or '')
    return bool(model_id) and declared_llm_source(source) is not None


def vision_for(options: dict):
    """La CLÉ du modèle de VISION désigné : None sous « auto » (la cascade locale du backend appelé
    seul), `BLIP_KEY`, un modèle d'Ollama, ou un modèle DISTANT (2026-12-24). Lève `ValueError`
    pour toute autre source : rien ici ne saurait l'appeler."""
    key = (options or {}).get('vision_model')
    if is_auto(key):
        return None
    if key != BLIP_KEY and not is_remote(key):
        from wama.common.utils.llm_utils import designated_local_model
        designated_local_model(key, 'vision', _OWNER)
    return key


#: BLIP légende une image sans recevoir de consigne : un contexte ne peut pas l'atteindre.
BLIP_READS_NO_CONTEXT = ("BLIP ne reçoit aucune consigne (un modèle de vision choisi dans les "
                         "réglages de la card, lui, la lit)")


def say_context_unread(options: dict, console, why: str) -> None:
    """Un contexte joint que CETTE rédaction ne lit pas se DIT (2026-12-03) : sinon la console annonce
    ses fichiers et la description sort identique sans un mot. Rien sans contexte."""
    if (options or {}).get('context') and console:
        console(f"Contexte joint sans effet ici : {why}.")


def catalog_key_of(name: str) -> str:
    """La clé de catalogue d'un modèle d'Ollama nommé par un backend — ce que la ligne d'exécution
    du process retient (`models` du retour de glu)."""
    from wama.common.utils.llm_utils import ollama_catalog_key
    return ollama_catalog_key(name)
