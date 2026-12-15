"""Créer UNE synthèse — le chemin UNIQUE, quelle que soit la surface (2026-09-30).

POURQUOI. Une synthèse naissait par CINQ chemins écrits chacun à sa façon : la card (fichier
déposé → `upload`, texte saisi → `upload_text`), le lot, l'import depuis le gestionnaire de
fichiers, et l'outil `synthesize_text` que le STUDIO et l'assistant appellent. Ils ne créaient pas
la même chose (un `.docx` d'un côté, un `.txt` de l'autre ; un lot par une fonction, un autre à la
main) et, surtout, **l'outil ne connaissait que le texte** : un document ou une voix de référence
branchés sur le nœud du Studio étaient IGNORÉS en silence. Constat de Fabien, le 30/09 : *« le
studio utilise les apps en tant que card ; si l'app déclare ses capacités, le studio en hérite ;
ça doit être le même chemin »* (règle de `WAMA_APP_GENERATION_ROUTE §10.6` : « jamais de colle
côté studio, on finit le port »).

CE QU'IL REÇOIT — les ENTRÉES PAR PORT (les ids de `app_input_ports` / `app_own_input_ports`) :
  • `prompt`          : le texte saisi ;
  • `work_file`       : un fichier de travail (TXT, MD, PDF, DOCX, CSV) — l'un OU l'autre ;
  • `reference_voice` : un échantillon de voix pour le clonage (optionnel).
  Chaque fichier arrive déjà REÇU (`media_paths.ReceivedInput` : téléversé, ou DÉSIGNÉ puis pointé)
  — la card le reçoit par `received_inputs`, l'outil par `designate` : une seule forme.
et les RÉGLAGES par le SCHÉMA de l'app (`schema_model_kwargs`, coercés et bornés) — le dialogue et
la scène de Higgs compris depuis le 2026-12-01 (lus ici à la main jusque-là, avec une intensité
émotionnelle qu'aucun moteur ne lisait : `REMOVAL_LEDGER R269`).
"""

from wama.common.tts.constants import DEFAULT_TTS_MODEL, tts_catalog_key
from wama.common.utils.auto_model import read_quality_intent

class SynthesisRefused(ValueError):
    """Création refusée — le message est destiné à l'utilisateur."""


def synthesis_settings(params) -> dict:
    """Les réglages d'une synthèse depuis un dict (POST d'une card, kwargs d'un outil, params d'un
    nœud) : ceux du SCHÉMA, coercés et bornés."""
    from wama.common.utils.param_schema import schema_model_kwargs
    params = dict(params or {})
    settings = schema_model_kwargs('synthesizer', params)
    settings['tts_model'] = tts_catalog_key(settings.get('tts_model') or DEFAULT_TTS_MODEL)
    settings['quality_intent'] = read_quality_intent(params.get('quality_intent'))
    return settings


def create_synthesis(user, *, prompt: str = '', work_file=None, reference_voice=None,
                     title: str = '', params=None, wrap: bool = True, app: str = 'synthesizer'):
    """Crée la synthèse (et son lot d'un élément si `wrap`). Rend l'objet ; lève `SynthesisRefused`.

    `work_file` / `reference_voice` : des `ReceivedInput` (ou None). `prompt` sert si aucun
    fichier de travail n'est donné — l'un OU l'autre (décision de Fabien, 2026-09-30).
    `app` re-cible une JUMELLE de bac à sable (son modèle, son lot) — le contrat d'`importer_for`,
    que l'outil `add_to_<jumelle>` emprunte (2026-10-29).
    """
    from django.apps import apps as django_apps
    VoiceSynthesis = django_apps.get_model(app, 'VoiceSynthesis')

    text = (prompt or '').strip()
    if work_file is None and not text:
        raise SynthesisRefused('Aucun texte : saisissez-le, ou fournissez un fichier de travail.')
    if work_file is not None:
        # Ce que le fichier de travail peut être : ce que l'app DÉCLARE (`input_extensions`, celles
        # que propose son port), lu par la porte commune (`accepts_file`) — plus une liste recopiée
        # ici (`TEXT_FILE_EXTENSIONS`, retirée le 2026-12-15, `REMOVAL_LEDGER R299`).
        from wama.common.app_registry import APP_CATALOG, accepts_file
        if not accepts_file(app, work_file.name):
            ext = work_file.name.rsplit('.', 1)[-1].lower() if '.' in work_file.name else ''
            formats = ', '.join(e.lstrip('.') for e in (APP_CATALOG.get(app) or {}).get('input_extensions') or ())
            raise SynthesisRefused(f"Format non supporté ({ext or 'sans extension'}). "
                                   f"Formats acceptés : {formats}")

    # L'élément naît, puis ses ENTRÉES se rangent par le lecteur commun des ports — le chemin de
    # toute app (2026-11-29, `INPUT_MODEL_MATCHING §6.13`) : le texte à dire (`work_text`, gardé dans
    # `text_file`) versé tel quel (`store_port_inputs`), ou SAISI, qui devient un `.txt`
    # (`store_typed_content`, la règle que lisent aussi l'avatarizer et les vues générées) ; la voix
    # de référence (`reference_voice`, `voice_reference`). Provenance comprise
    # (`ReceivedInput.assign`). Le synthesizer posait ces fichiers lui-même à la création.
    from wama.common.utils.port_fields import store_port_inputs, store_typed_content
    synthesis = VoiceSynthesis.objects.create(user=user, **synthesis_settings(params))
    if work_file is not None:
        store_port_inputs(synthesis, 'work_text', [work_file])
    else:
        store_typed_content(synthesis, text, title=title)
    if reference_voice is not None:
        store_port_inputs(synthesis, 'reference_voice', [reference_voice])

    try:
        from wama.common.utils.document_text import read_text
        from .utils.text_extractor import clean_text_for_tts
        synthesis.text_content = clean_text_for_tts(read_text(synthesis.text_file.path))
    except Exception as exc:
        if not text:
            synthesis.status = 'FAILURE'
            synthesis.error_message = f"Erreur d'extraction : {exc}"
            synthesis.save(update_fields=['status', 'error_message'])
            raise SynthesisRefused(f"Impossible d'extraire le texte : {exc}")
        synthesis.text_content = text
    # ⚠ `update_metadata()` n'enregistre QUE ses compteurs : le texte extrait restait en mémoire
    # dans les cinq chemins d'avant (le worker le ré-extrayait au lancement).
    synthesis.save(update_fields=['text_content'])
    synthesis.update_metadata()

    if wrap:
        wrap_in_batch(synthesis)
    return synthesis


def batch_link_extra(synthesis) -> dict:
    """Les champs PROPRES de la liaison d'une synthèse à son lot : le nom de son fichier de
    sortie, tiré de son fichier texte. UNE déclaration (2026-10-16), lue par le lot d'un
    (`wrap_in_batch`) et par la fabrique commune de la file (`item_extra` : regroupement à
    l'arrivée, fusion, déplacement) — elle était écrite deux fois, et les gestes de la fabrique
    créaient des liaisons sans nom de sortie."""
    import os
    stem = (os.path.splitext(os.path.basename(synthesis.text_file.name))[0]
            if synthesis.text_file else f'synthesis_{synthesis.id}')
    return {'output_filename': stem + '.wav'}


def wrap_in_batch(synthesis):
    """Un lot d'UN élément — la file est construite à partir des lots. Les modèles de lot sont
    ceux de l'app de la synthèse (une jumelle range dans les siens)."""
    from django.apps import apps as django_apps
    app = synthesis._meta.app_label
    BatchSynthesis = django_apps.get_model(app, 'BatchSynthesis')
    BatchSynthesisItem = django_apps.get_model(app, 'BatchSynthesisItem')
    batch = BatchSynthesis.objects.create(user=synthesis.user, total=1)
    BatchSynthesisItem.objects.create(batch=batch, synthesis=synthesis, row_index=0,
                                      **batch_link_extra(synthesis))
    return batch
