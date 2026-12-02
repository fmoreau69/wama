from django.apps import AppConfig


class DescriberConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'wama.describer'
    verbose_name = 'Describer - AI Content Description'

    def ready(self):
        # Batch unifié : total auto-réparé + suppression des batches vidés (cf. BATCH_MODEL_AUDIT.md)
        try:
            from wama.common.utils.batch_sync import register_batch_sync
            from .models import BatchDescriptionItem
            register_batch_sync(BatchDescriptionItem)
        except Exception:
            pass

        # Reclaim VRAM cross-app : depuis 2026-08-17, BLIP est un backend sous contrat
        # (`describer/backends/blip_backend.py`) — l'unloader de l'app est enregistré
        # AUTOMATIQUEMENT à la première résidence réelle (voies légitimes, cf.
        # common/backends/base.py). L'ancienne déclaration explicite `_unload_blip`
        # (variables de module) est REMPLACÉE, pas doublée.

        # Register for unified preview
        from wama.common.utils.preview_utils import register_app_preview
        from .models import Description
        # Le champ de chaque port d'entrée qui ne porte pas son nom (`common/utils/port_fields`).
        from wama.common.utils.port_fields import register_port_fields
        # Le CONTEXTE (`context_document`, 2026-12-02) vit dans la table commune des entrées : des
        # documents lus par le résumé et la cohérence, qui suivent la card (`card_context`).
        register_port_fields(Description, {'work_file': 'input_file'}, table=('context_document',))

        register_app_preview(
            app_name='describer',
            model_class=Description,
            file_field='input_file',
            user_field='user',
            properties_field='properties'
        )

        # Rendu des formats de sortie (late-binding, §6.4) — celui des téléchargements, déclaré
        # pour le geste commun « ranger en médiathèque » (2026-09-18). Chemin pointé, résolu à
        # l'usage.
        from wama.common.utils.export_formats import register_export_builder
        register_export_builder('describer', 'wama.describer.views:build_description_bytes')

        # Détail inspecteur (schéma canonique INSPECTOR_DETAIL_FIELDS.md) — SPEC déclarative
        # (A3a, migrée 2026-09-03) : la facette inspector devient projetable. `source_type`
        # lit `detected_type` seul (posé à l'upload ET par la tâche — l'ancien repli
        # `content_type` ne couvrait que des lignes d'avant la détection à l'upload).
        from wama.common.utils.detail_registry import register_app_detail_spec
        register_app_detail_spec('describer', Description, {
            'source_file': 'input_file',
            'source_type': 'detected_type',
            'result_file': 'result_file',
            'result_text': 'result_text',
            # Plus d'`extra` (2026-11-23) : format, langue et longueur sont des réglages du SCHÉMA,
            # que le volet liste tous, pour toute app (`detail_from_spec`), libellés compris.
            # Plus de `result_tabs` (retirés le 2026-10-13, R125) : la modale propre qui les
            # rendait n'est plus ouverte par rien. Description, Résumé et Cohérence sont les
            # FACES de la visionneuse commune, une par process (`function_specs.PIPELINE`).
        })

        # Les MARQUES d'une description dans le vocabulaire temporel commun (`ROUTE §10.7.14 ㉑`,
        # 2026-11-25 : déclarer ce qui est déjà gardé — aucun stockage ne change). Les images
        # décrites d'une vidéo sont des ÉVÉNEMENTS : une légende à l'instant de son image
        # (`video_backend.instant_of`). C'est la seule ligne de marques de la card. ⏳ Quand le
        # process `frames` saura décrire une image PAR PLAN (l'emploi « par plans » de ㉑), ces
        # marques deviendront des segments aux bornes du plan.
        from wama.common.catalog.data_types import DataType
        from wama.common.catalog.marks import Track, register_tracks
        register_tracks(Description, (
            Track('captions', 'Images décrites', source='frame_captions', kind=DataType.EVENTS,
                  attributes=('description', 'frame'), origin='frames', main=True),
        ))
