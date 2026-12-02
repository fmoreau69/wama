from django.apps import AppConfig


class ReaderConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'wama.reader'
    verbose_name = 'Reader — OCR Document'

    def ready(self):
        # Batch unifié : total auto-réparé + suppression des batches vidés (cf. BATCH_MODEL_AUDIT.md)
        try:
            from wama.common.utils.batch_sync import register_batch_sync
            from .models import BatchReadingItemLink
            register_batch_sync(BatchReadingItemLink)
        except Exception:
            pass

        from wama.common.utils.preview_utils import register_app_preview
        from .models import ReadingItem
        # Le champ de chaque port d'entrée qui ne porte pas son nom (`common/utils/port_fields`).
        from wama.common.utils.port_fields import register_port_fields
        register_port_fields(ReadingItem, {'work_file': 'input_file'})
        register_app_preview('reader', ReadingItem, file_field='input_file')

        # Rendu des formats de sortie (late-binding, §6.4) — celui des téléchargements, déclaré
        # pour le geste commun « ranger en médiathèque » (2026-09-18). Chemin pointé, résolu à
        # l'usage.
        from wama.common.utils.export_formats import (register_export_builder,
                                                      register_export_missing)
        register_export_builder('reader', 'wama.reader.views:build_reading_bytes')
        # `json` suppose le résultat BRUT du moteur : un élément qui n'en a pas ne l'offre pas —
        # ni au bouton ⬇ de sa card, ni dans la visionneuse (2026-10-13, la règle vivait dans le
        # seul gabarit de la card). Une PARTITION lue (2026-11-08) n'offre que les formats d'une
        # partition (`score_export.SCORE_FORMATS`, son PDF gravé compris), un texte lu jamais ceux du
        # GROUPE partition — lus au commun, jamais recopiés de la déclaration d'`APP_CATALOG`.
        def _missing(item):
            from wama.common.utils.export_formats import SCORE, entries_for_app
            from wama.common.utils.score_export import SCORE_FORMATS
            from wama.reader.function_specs import has_read_score
            score = has_read_score(item)
            other_nature = tuple(e['value'] for e in entries_for_app('reader')
                                 if (e['value'] not in SCORE_FORMATS if score else e['group'] == SCORE))
            return other_nature + (() if score or getattr(item, 'raw_result', None) else ('json',))
        register_export_missing('reader', _missing)
        # UN fichier pour tout le lot (2026-11-10, décision de Fabien) : les pages d'une partition
        # en une partition, offert dans le menu du ⬇ du lot (`batch_download?combine=1`).
        from wama.common.utils.export_formats import register_lot_builder
        register_lot_builder('reader', 'wama.reader.views:build_reading_lot_bytes',
                             'wama.reader.views:reading_lot_formats')

        # Versions GARDÉES de la partition lue (2026-11-08, le patron du composer) : chaque
        # révision copie son ABC — produite, ou corrigée à la main sur la page « Éditer la
        # partition » —, que la brique « Versions » reprend.
        from wama.common.services.revisions import keep_outputs
        keep_outputs('reader', fields=('score_file',))

        # Détail inspecteur (schéma canonique INSPECTOR_DETAIL_FIELDS.md) — SPEC déclarative
        # (A3a) : reader = OCR documents (source_type constant), sortie = texte (clé
        # canonique result_text), moteur demandé vs effectif.
        from wama.common.utils.detail_registry import register_app_detail_spec
        register_app_detail_spec('reader', ReadingItem, {
            'source_file': 'input_file',
            'source_type': {'const': 'document'},
            'engine': 'backend',
            'engine_effective': 'used_backend',
            'result_text': 'result_text',
            # La partition lue (2026-11-08) : le fichier de sortie d'une page lue comme partition.
            'result_file': 'score_file',
            # Le titre lu sur la partition (2026-11-08) : il nomme le lot de pages et la card.
            'content_title': 'read_title',
            # Le numéro de page lu : les pages d'un lot se rangent par lui (`order_by_read_pages`).
            'content_page': 'read_page',
            # Les FAITS hors schéma seulement (2026-11-23) : le mode et la langue sont des réglages
            # du schéma, que le volet liste tous, pour toute app (`detail_from_spec`).
            'extra': [
                {'label': 'Pages', 'field': 'page_count'},
                {'label': 'Titre lu', 'field': 'read_title'},
                {'label': 'Page lue', 'field': 'score_page'},
            ],
        })
