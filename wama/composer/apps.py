from django.apps import AppConfig


class ComposerConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'wama.composer'
    verbose_name = 'Composer'

    def ready(self):
        try:
            import wama.composer.tasks  # noqa: F401
        except Exception:
            pass

        # Inventaire des moteurs exécutables par le composer (grisage automatique, 02/09) :
        # `audio-cpp` = AudioCppBackend (backends/audiocpp_backend.py), le moteur que
        # `composition.runtime.engine` de MiniMax-Music3 déclare au catalogue.
        try:
            from wama.common.backends.manager import register_engine_inventory
            register_engine_inventory(lambda: {'audio-cpp'})
        except Exception:
            pass

        # Batch unifié : total auto-réparé + suppression des batches vidés (cf. BATCH_MODEL_AUDIT.md)
        try:
            from wama.common.utils.batch_sync import register_batch_sync
            from .models import ComposerBatchItem
            register_batch_sync(ComposerBatchItem)
        except Exception:
            pass

        # Aperçu unifié : le registre porte le modèle et son propriétaire. Le composer part d'une
        # CONSIGNE, pas d'un fichier : aucun média d'entrée à décrire (`file_field=None`) — la
        # face Entrée est le prompt (`source_text`), la face Sortie l'audio (`result_file`), tous
        # deux lus dans la spec ci-dessous. Il déclarait jusqu'au 2026-10-12 sa SORTIE comme
        # fichier d'entrée : la face Entrée montrait le résultat.
        try:
            from wama.common.utils.preview_utils import register_app_preview
            from .models import ComposerGeneration
            register_app_preview(
                app_name='composer',
                model_class=ComposerGeneration,
                file_field=None,
                user_field='user',
            )

            # Détail inspecteur (schéma canonique INSPECTOR_DETAIL_FIELDS.md).
            # SPEC déclarative (A3a, portage 2026-10-03). Le composer SAIT ce qu'il produit :
            # une génération `music` est une musique, `sfx` un bruitage — le rôle d'asset est
            # la traduction du type (schéma canonique, 2026-09-18 ; lu par le geste commun
            # « ranger en médiathèque »). Le prompt est l'ENTRÉE (`source_text`) et s'affiche
            # aussi en réglage, tronqué ; son libellé vient du schéma.
            from wama.common.utils.detail_registry import register_app_detail_spec
            # L'ENTRÉE d'un cover est son AUDIO (2026-10-26, relevé par Fabien sur #880 : face
            # Entrée VIDE — un cover n'a pas de consigne, et rien ne nommait le fichier) : le
            # fichier de TRAVAIL d'abord — l'audio repris, sinon la partition fournie —, la
            # consigne sinon. La règle commune de l'aperçu (`preview_utils._input_preview` :
            # le port de travail, sinon le prompt).
            register_app_detail_spec('composer', ComposerGeneration, {
                'source_file': ['melody_reference', 'reference_score'],
                'engine': 'model',
                'result_file': 'audio_output',
                'result_role': {'field': 'generation_type',
                                'map': {'music': 'audio_music', 'sfx': 'audio_sfx'}},
                'source_text': 'prompt',
                # Le seul fait HORS schéma (2026-11-23) : le type, dérivé du modèle. La consigne et
                # tous les autres réglages viennent du schéma, pour toute app (`detail_from_spec`).
                'extra': [{'label': 'Type', 'field': 'generation_type', 'display': True}],
            })
        except Exception:
            pass

        # Versions GARDÉES (2026-10-15, 2ᵉ app après le Writer — `WAMA_COLLABORATION §7.2`) :
        # chaque révision copie sa partition (planifiée, extraite, ou corrigée à la main sur la
        # surface « Éditer la partition ») ; la brique « Versions » les reprend. Toutes se gardent,
        # aussi longtemps que la card (2026-12-02, décision de Fabien). La liste est déclarée à la rétention
        # (`retention.RETENTION_MODELS`, ligne du composer). La PARTITION seule : une copie du
        # rendu (≈ 100 Mo) par révision ne se garde pas — il se refait depuis sa partition.
        from wama.common.services.revisions import keep_outputs
        from .models import ComposerGeneration
        # Le champ de chaque port d'entrée qui ne porte pas son nom (`common/utils/port_fields`).
        from wama.common.utils.port_fields import register_port_fields
        # Les PAROLES (2026-12-01, `INPUT_MODEL_MATCHING §6.13`, Q5) : un contenu (`work_text`),
        # séparé de la description — un `.txt` de la table commune des entrées, dont la colonne
        # `lyrics` est le cache (la spec du volet nomme la description, `source_text`).
        register_port_fields(ComposerGeneration, {'work_audio': 'melody_reference',
                                                  'work_score': 'reference_score'},
                             table=('work_text',), caches={'work_text': 'lyrics'})
        # La partition COMPLÈTE aussi depuis le 2026-10-22 : elle se corrige sur la même surface.
        keep_outputs('composer',
                     fields=tuple(ComposerGeneration.SCORE_FIELDS)
                     + ('parts_score', 'rendered_parts_score', 'rendered_score', 'reference_score'))
        # Une version désigne aussi les PISTES de sa séparation : chacune est l'entrée d'une card dérivée, la
        # sortie de la card n'en est que l'index (2026-12-04).
        from wama.common.services.revisions import link_files
        link_files('composer', 'stems_index', files='wama.composer.tasks.stem_paths',
                   restored='wama.composer.tasks.derive_stem_cards')
