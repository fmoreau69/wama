"""
Le MODÈLE d'une génération du composer, en CLÉS DE CATALOGUE (route F4b, 2026-10-01).

Avant : un select peuplé depuis `COMPOSER_MODELS` (la liste de l'app) et des valeurs NUES
(`musicgen-small`, pseudo-valeurs `auto-music`/`auto-sfx`). Un modèle installé ailleurs — YuE2,
venu de la prospection (`huggingface:m-a-p/YuE2-3B`) — ne pouvait donc jamais y paraître.

Ici, UN SEUL endroit dit : la valeur canonique (`normalize`), sa tâche (`task_of`), le type
musique/bruitage qui s'en DÉRIVE (`generation_type`), si elle est admise (`is_valid`) et la
déclaration de l'app quand elle en a une (`config`). Le type n'est plus choisi : il découle du
modèle (décision du 2026-07-02, pas de switch de type), via la TÂCHE déclarée au catalogue.

Les deux « auto » de groupe sont l'« auto » borné à une tâche commun (`auto:<tâche>`) — la
décision « composer : un auto par groupe, groupé côté serveur, pas de 2 modes ».
"""
from wama.common.utils.model_keys import AUTO_TASK_PREFIX, auto_task, catalog_key, model_id, split_key

#: Le domaine du select : les deux tâches du composer, dans l'ordre des groupes.
MUSIC_TASK = 'text-to-music'
SFX_TASK = 'text-to-audio'
TASKS = (MUSIC_TASK, SFX_TASK)
AUTO_MUSIC = AUTO_TASK_PREFIX + MUSIC_TASK
AUTO_SFX = AUTO_TASK_PREFIX + SFX_TASK
#: Valeurs d'AVANT le passage aux clés (lignes, fichiers de lot, assistant) → leur forme actuelle.
LEGACY_AUTO = {'auto-music': AUTO_MUSIC, 'auto-sfx': AUTO_SFX, 'auto': AUTO_MUSIC}
#: Défaut d'une génération sans réglage : le modèle historique, désormais par sa clé.
DEFAULT_MODEL = 'composer:musicgen-small'


def normalize(value) -> str:
    """Valeur canonique : un « auto » de groupe, ou une clé de catalogue entière. Un identifiant
    nu (écrit avant le passage) est lu dans l'espace du composer ; le vide rend l'auto musique."""
    value = (str(value) if value is not None else '').strip()
    if not value:
        return AUTO_MUSIC
    if value in LEGACY_AUTO:
        return LEGACY_AUTO[value]
    return catalog_key(value, 'composer')


def _catalog_task(key: str) -> str:
    from wama.common.utils.model_capabilities import catalog_capabilities
    return catalog_capabilities(key).get('task') or ''


def config(value) -> dict:
    """La déclaration de l'app (`COMPOSER_MODELS`) d'un modèle DU composer — {} pour un modèle
    venu d'ailleurs, qui n'en a pas (ses capacités vivent au catalogue)."""
    from wama.composer.utils.model_config import COMPOSER_MODELS
    key = normalize(value)
    source, ident = split_key(key)
    return dict(COMPOSER_MODELS.get(ident) or {}) if source == 'composer' else {}


def task_of(value) -> str:
    """La tâche du modèle : celle de l'auto de groupe, sinon celle DÉCLARÉE au catalogue, sinon
    celle que dit la déclaration de l'app (catalogue pas encore synchronisé)."""
    key = normalize(value)
    if auto_task(key):
        return auto_task(key)
    task = _catalog_task(key)
    if task:
        return task
    kind = config(key).get('type')
    return MUSIC_TASK if kind == 'music' else (SFX_TASK if kind else '')


def generation_type(value) -> str:
    """`music` / `sfx` — DÉRIVÉ de la tâche du modèle, jamais choisi."""
    return 'sfx' if task_of(value) == SFX_TASK else 'music'


def is_valid(value) -> bool:
    """La valeur désigne-t-elle un modèle du domaine du composer (ou l'un de ses deux auto) ?"""
    return task_of(value) in TASKS


def consumes_melody(value) -> bool:
    """Le modèle prend-il l'AUDIO du morceau à reprendre (cover) ? Capacité DÉCLARÉE
    (`work_audio`) — le test d'un identifiant en dur (`musicgen-melody`, « catalogue absent ») est
    retiré le 2026-11-06 : le catalogue se veut exhaustif, MusicGen Melody y déclare son entrée.

    Un « auto » de groupe suit la règle de `consumes_input` : oui si un modèle de sa tâche le
    déclare — le tirage choisira parmi eux (2026-10-03). Il répondait NON jusque-là : avec
    « auto », un audio joint était ignoré en silence à la création, alors que le tirage savait
    retenir MusicGen Melody pour une mélodie fournie."""
    return consumes_input(normalize(value), 'work_audio')


def consumes_input(value, token: str) -> bool:
    """Le modèle prend-il l'entrée `token` (capacité DÉCLARÉE au catalogue) ? Pour un « auto » de
    groupe : oui si AU MOINS UN modèle de sa tâche la déclare — le tirage choisira alors parmi
    eux (`auto_model.resolve_auto_model`, `consumes`). Le jugement est celui du sélecteur
    commun (`model_selector.matches_inputs`, `consumes`) — jamais une relecture des capacités
    ici. Ne lève jamais."""
    key = normalize(value)
    try:
        from wama.model_manager.models import AIModel
        from wama.model_manager.services.model_selector import matches_inputs
        task = auto_task(key)
        rows = (AIModel.objects.filter(capabilities__task=task) if task
                else AIModel.objects.filter(model_key=key))
        return any(matches_inputs(m, consumes=[token]) for m in rows.only('capabilities'))
    except Exception:
        return False


#: La tâche du modèle qui EXTRAIT la partition d'un audio (process `extract_score`, 2026-10-03).
SCORE_EXTRACTION_TASK = 'audio-to-score'


#: La tâche du modèle qui écrit la PARTITION COMPLÈTE (process `parts`, 2026-10-16) : un MIDI par
#: instrument, distinct d'`audio-to-score` (la grille mélodie + accords qu'un cover suit).
PARTS_EXTRACTION_TASK = 'audio-to-midi'

#: La tâche du modèle qui ÉCOUTE les paroles (process `extract_lyrics`, `rendered_lyrics`,
#: 2026-11-03) et ses affinages de tirage, lus par le lancement ET la prévision du select.
#: Qwen3-ASR d'abord, l'INVERSE de la parole (describer : Whisper d'abord), et c'est MESURÉ sur 3
#: vrais morceaux avec instruments : Whisper invente en boucle ou n'entend rien, Qwen3-ASR rend les
#: paroles, en français comme en anglais (`WAMA_LLM`, « Paroles ÉCOUTÉES »).
LYRICS_TASK = 'transcription'
LYRICS_RESOLUTION = {'priority': ['qwen', 'vibevoice', 'whisper'], 'available_inputs': ['work_audio']}


# Le modèle d'un process qui n'emploie pas celui de la card, et sa disponibilité : la brique commune
# du tirage depuis le 2026-11-08 (la lecture de partition du Reader en est le second consommateur).
from wama.common.utils.auto_model import model_for_task, task_installed  # noqa: E402


def score_extractor(gen=None, ctx=None, requested=None) -> str:
    """Le modèle qui extrait la partition RÉDUITE d'un audio : pour une card (process
    `extract_score`, `rendered_score`), son réglage `score_model` ou le tirage « auto » — dans un
    process (`ctx`), celui que le lancement a retenu ; hors card (la fonction `composer.music_marks`),
    le modèle qu'on lui DEMANDE (`requested`, son réglage `model`), le tirage sinon. Jusqu'au
    2026-12-15, un tirage par la seule tâche, sans réglage (`ROUTE §10.6` 5.5 B)."""
    if gen is not None:
        return model_for_task(SCORE_EXTRACTION_TASK, getattr(gen, 'score_model', None), item=gen,
                              ctx=ctx, field='score_model')
    return model_for_task(SCORE_EXTRACTION_TASK, requested)


def score_extraction_available() -> bool:
    """La disponibilité du process `extract_score`."""
    return task_installed(SCORE_EXTRACTION_TASK)


def parts_extractor(gen, ctx=None) -> str:
    """Le modèle qui écrit la partition complète de CETTE card (process `parts`) : son réglage
    `parts_model`, ou le tirage « auto » — dans un process (`ctx`), celui que le lancement a retenu."""
    return model_for_task(PARTS_EXTRACTION_TASK, getattr(gen, 'parts_model', None), item=gen,
                          ctx=ctx, field='parts_model')


def parts_extraction_available() -> bool:
    """La disponibilité du process `parts`."""
    return task_installed(PARTS_EXTRACTION_TASK)


#: La tâche du modèle qui SÉPARE l'audio en pistes (process `separate`, 2026-11-12).
SEPARATION_TASK = 'audio-source-separation'


def stem_separator(gen, ctx=None) -> str:
    """Le modèle qui sépare l'audio de CETTE card en pistes : son réglage `separation_model`, ou
    le tirage « auto » — dans un process (`ctx`), celui que le lancement a retenu."""
    return model_for_task(SEPARATION_TASK, getattr(gen, 'separation_model', None), item=gen,
                          ctx=ctx, field='separation_model')


def stem_separation_available() -> bool:
    """La disponibilité du process `separate`."""
    return task_installed(SEPARATION_TASK)


def lyrics_transcriber(gen, ctx=None) -> str:
    """Le modèle qui écoute les paroles de CETTE card : son réglage `lyrics_model`, ou le tirage —
    dans un process (`ctx`), celui que le lancement a retenu."""
    return model_for_task(LYRICS_TASK, getattr(gen, 'lyrics_model', None), item=gen, ctx=ctx,
                          field='lyrics_model', **LYRICS_RESOLUTION)


def lyrics_transcription_available() -> bool:
    """La disponibilité des process qui écoutent les paroles."""
    return task_installed(LYRICS_TASK)


def accepts_input(value, token: str) -> bool:
    """Le modèle, AU SEIN DU PIPELINE du composer, accepte-t-il l'entrée `token` ? Ce qu'il
    consomme, ou tout port par lequel le pipeline la lui amène (`AppPipeline.covering_inputs` :
    l'audio d'un cover, via la partition qu'en extrait `extract_score`). C'est la question que
    posent la création et l'outil de l'assistant — `consumes_input` reste celle du MODÈLE seul."""
    from wama.composer.function_specs import PIPELINE
    if token == 'work_audio' and consumes_melody(value):
        return True
    return any(consumes_input(value, port) for port in PIPELINE.covering_inputs(token))


def models_accepting(token: str, task: str) -> list:
    """Clés des modèles de `task` qui acceptent `token` au sein du pipeline — les CANDIDATS du
    tirage « auto » quand l'élément porte cette entrée. Le filtre `consumes` du sélecteur est un
    ET ; « prend l'audio, OU suit une partition qu'on en extrait » est un OU : il se pose ici, sur
    le jugement du sélecteur commun (`matches_inputs`), jamais en relisant les capacités."""
    from wama.composer.function_specs import PIPELINE
    try:
        from wama.model_manager.models import AIModel
        from wama.model_manager.services.model_selector import matches_inputs
        ports = PIPELINE.covering_inputs(token)
        rows = AIModel.objects.filter(capabilities__task=task).only('model_key', 'capabilities')
        return [m.model_key for m in rows
                if any(matches_inputs(m, consumes=[port]) for port in ports)]
    except Exception:
        return []


def label_of(value) -> str:
    """Libellé lisible : la description de l'app, sinon le nom du catalogue, sinon la valeur."""
    key = normalize(value)
    if auto_task(key):
        # Le libellé COMMUN d'un « auto » de groupe (`card_chips.auto_choice_label`, 2026-11-23) :
        # celui que la card et le volet écrivent — il était réécrit ici (« Automatique — musique »).
        from wama.common.utils.card_chips import auto_choice_label
        return auto_choice_label(key)
    described = config(key).get('description')
    if described:
        return described
    try:
        from wama.model_manager.models import AIModel
        row = AIModel.objects.filter(model_key=key).only('name').first()
        if row and row.name:
            return row.name
    except Exception:
        pass
    return model_id(key) or key
