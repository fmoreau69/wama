from django.apps import AppConfig


class ConverterConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'wama.converter'
    verbose_name = 'Converter'

    def ready(self):
        # Aperçu inline inspecteur (brique commune) — banc d'essai « tous types de fichiers ».
        from wama.common.utils.preview_utils import register_app_preview
        from .models import ConversionJob
        # Le champ de chaque port d'entrée qui ne porte pas son nom (`common/utils/port_fields`).
        from wama.common.utils.port_fields import register_port_fields
        register_port_fields(ConversionJob, {'work': 'input_file'})
        register_app_preview('converter', ConversionJob, file_field='input_file')
        # Ce qu'écrit le curseur rapide/qualité (`Param.effect_source="encoding_quality"`) : la déclinaison
        # de sa table selon la nature de l'élément — lue par la naissance, la mémoire du volet et la
        # note sous le curseur, toutes communes (`common/utils/effect_sources`, 2026-11-26).
        from wama.common.utils.effect_sources import register_effect_source
        from .utils.quality_presets import values_for_intent
        register_effect_source('encoding_quality', lambda carriers, position: values_for_intent(
            carriers.get('media_type') or '', position))

        # Ses démonstrations rejouées (`services/demo_replay.py`), lues au premier usage.
        from wama.common.services.demo_replay import add_demo_registrar
        add_demo_registrar('wama.converter.demos:register_demos')

        # Ses scénarios nocturnes à elle (les objets 3D), lus au premier usage du registre.
        from wama.common.services.nightly_tests import add_registrar
        add_registrar('wama.converter.nightly_scenarios:register_scenarios')

        # Invariant « un lot sans membre n'existe pas ». Le converter est la seule app à
        # rattacher par FK DIRECTE (`ConversionJob.batch`) : il n'a pas de modèle de liaison
        # à brancher, et il était donc resté HORS de l'invariant que les neuf autres tiennent
        # — son lot vidé survivait en base sans qu'aucune card ne le trahisse (mesuré le
        # 2026-08-28 par `converter.clear_all`). `direct_fk=True` DÉCLARE cette forme : le job
        # n'entre pas au registre des modèles de LIAISON (que le manifeste publie tel quel) et
        # seule sa SUPPRESSION est branchée — un job est ré-enregistré à chaque tick de
        # progression, or seule une suppression peut vider un lot.
        from wama.common.utils.batch_sync import register_batch_sync
        register_batch_sync(ConversionJob, direct_fk=True)

        # Détail inspecteur (schéma canonique INSPECTOR_DETAIL_FIELDS.md) — SPEC déclarative
        # (A3a) : les réglages viennent des labels du schéma (source unique, champ JSON
        # `options`), `quality_preset` s'aligne sur la clé canonique ; pas de moteur IA
        # (Pillow/FFmpeg/Pandoc) donc pas d'`engine`.
        from wama.common.utils.detail_registry import MEDIA_CATEGORY_ROLE, register_app_detail_spec
        register_app_detail_spec('converter', ConversionJob, {
            'source_file': 'input_file',
            'source_type': 'media_type',
            'result_file': 'output_file',
            # Rôle d'asset de la sortie = catégorie du média converti (table COMMUNE ; l'audio
            # reste au choix). Une conversion qui changerait de catégorie rend un rôle non admis
            # pour l'extension, que le geste commun IGNORE (l'utilisateur choisit).
            'result_role': {'field': 'media_type', 'map': MEDIA_CATEGORY_ROLE},
            'extra_from_params': 'options',
            'aliases': {'quality_preset': 'output_quality'},
        })
