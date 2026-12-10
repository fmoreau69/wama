"""Le MODÈLE de chaque rôle, tel que la card le demande — lecture COMMUNE aux backends (ORM-free).

`options` porte les valeurs EFFECTIVES de la card (`params.py`, modèle événementiel §23.2quater) :
`vision_model`, `llm_model`, `asr_model`. « auto » garde le comportement HISTORIQUE de chaque
backend — la cascade vision (`image_backend`), les tiers de `llm_utils.get_describer_model` —, une
clé de catalogue désigne le modèle, qui n'est JAMAIS remplacé en silence s'il ne répond pas (la
règle du transcriber : un modèle explicite qui échoue est une erreur dite, pas un repli).

La VISION reste locale (son select ne propose pas de distant). Le LANGAGE ouvre les distants
depuis le 2026-12-10 (`options_cloud` du select `llm_model`) : la glu pose dans `options` le modèle
que la card vaut au lancement (`llm_utils.card_llm_key` — sous « auto », un distant tiré pour le
compte quand son profil l'ouvre) et le compte (`options['user']`), que les backends passent aux
aides de `llm_utils` : un distant part avec la clé et la porte de confidentialité du compte, jamais
la clé de l'instance pour lui.
"""
from wama.common.utils.auto_model import is_auto

#: Le modèle de légendage local du describer (repli historique de la cascade vision).
BLIP_KEY = 'describer:blip'
BLIP = 'blip'


_OWNER = 'le Describer'


def local_ollama_name(key: str, role: str) -> str:
    """Le nom Ollama d'une clé `ollama:<nom>` ; lève `ValueError` pour toute autre source
    (lecture COMMUNE `llm_utils.designated_local_model`)."""
    from wama.common.utils.llm_utils import designated_local_model
    return designated_local_model(key, role, _OWNER)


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


def vision_for(options: dict):
    """Le modèle de VISION désigné : None sous « auto » (la cascade historique), `BLIP`, ou le
    nom Ollama du modèle choisi."""
    key = (options or {}).get('vision_model')
    if is_auto(key):
        return None
    if key == BLIP_KEY:
        return BLIP
    return local_ollama_name(key, 'vision')


#: BLIP légende une image sans recevoir de consigne : un contexte ne peut pas l'atteindre.
BLIP_READS_NO_CONTEXT = ("BLIP ne reçoit aucune consigne (un modèle de vision choisi dans les "
                         "réglages de la card, lui, la lit)")


def say_context_unread(options: dict, console, why: str) -> None:
    """Un contexte joint que CETTE rédaction ne lit pas se DIT (2026-12-03) : sinon la console annonce
    ses fichiers et la description sort identique sans un mot. Rien sans contexte."""
    if (options or {}).get('context') and console:
        console(f"Contexte joint sans effet ici : {why}.")


def catalog_key_of(name: str) -> str:
    """La clé de catalogue d'un modèle de vision ou de langage nommé par un backend — ce que la
    ligne d'exécution du process retient (`models` du retour de glu)."""
    from wama.common.utils.llm_utils import ollama_catalog_key
    return BLIP_KEY if name == BLIP else ollama_catalog_key(name)
