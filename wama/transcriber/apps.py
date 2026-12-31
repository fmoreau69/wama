from django.apps import AppConfig


class TranscriberConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'wama.transcriber'
    verbose_name = 'Transcriber'

    def ready(self):
        # Les tâches de `workers.py` : Celery les découvre lui-même (`wama/celery.py`,
        # `autodiscover_tasks(related_name='workers')`). Les importer ici chargeait torch dans
        # chaque processus Django (retiré le 2026-10-20).

        # Reclaim VRAM cross-app : déclare COMMENT libérer les modèles Transcriber.
        # Ne couvre QUE le pipeline pyannote, caché en variable de module donc invisible
        # du registre d'instances de BaseModelBackend. Les backends ASR (whisper /
        # qwen_asr / vibevoice) s'enregistrent SEULS au premier load depuis 2026-07-30 —
        # les redéclarer ici recréerait le doublon qu'on vient de supprimer.
        # Auparavant ce bloc pointait vers `MemoryManager._unload_transcriber_model`,
        # c'est-à-dire que l'app déléguait au model_manager la connaissance de ses
        # propres internes. L'app déclare, le model_manager orchestre.
        try:
            from wama.model_manager.services.memory_manager import register_vram_unloader

            def _unload_diarizer() -> bool:
                from wama.common.backends.pyannote_diarizer import unload_pipeline
                return bool(unload_pipeline())

            register_vram_unloader('transcriber-diarizer', _unload_diarizer)
        except Exception:
            pass

        # Batch unifié : total auto-réparé + suppression des batches vidés (cf. BATCH_MODEL_AUDIT.md)
        try:
            from wama.common.utils.batch_sync import register_batch_sync
            from .models import BatchTranscriptItem
            register_batch_sync(BatchTranscriptItem)
        except Exception:
            pass

        # Déclare les scénarios de test nocturne de l'app (gabarit de référence), joués au premier
        # usage du registre (`add_registrar`, 2026-10-20).
        from wama.common.services.nightly_tests import add_registrar
        add_registrar('wama.transcriber.nightly_scenarios:register_scenarios')

        # Register for unified preview
        from wama.common.utils.preview_registry import PreviewRegistry
        from wama.common.utils.preview_utils import transcriber_preview_adapter
        from .models import Transcript
        # Le champ de chaque port d'entrée qui ne porte pas son nom (`common/utils/port_fields`).
        from wama.common.utils.port_fields import register_port_fields
        register_port_fields(Transcript, {'work_audio': 'audio'})

        PreviewRegistry.register(
            app_name='transcriber',
            model_class=Transcript,
            adapter=transcriber_preview_adapter,
            file_field='audio',
            user_field='user'
        )

        # Rendu des formats de sortie (late-binding, §6.4) — le MÊME que celui des trois
        # téléchargements ; déclaré pour que le geste commun « ranger en médiathèque » le
        # rende (2026-09-18). Chemin pointé : les vues ne s'importent pas au boot.
        from wama.common.utils.export_formats import register_export_builder
        register_export_builder('transcriber', 'wama.transcriber.views:build_transcript_bytes')

        # Évaluation contre une RÉFÉRENCE (port `reference_result`, capacité `has_reference_result`)
        # — la brique commune fait tout ; l'app ne dit que CE QUI se mesure et COMMENT se lit.
        from wama.common.services.result_evaluation import EvaluationSpec, register_evaluation
        from .utils.transcript_documents import SUPPORTED_EXTENSIONS

        def _asr_text(item):
            """Le texte PRODUIT par le moteur — jamais la correction humaine, qui écrase `text`
            (`save_correction`) : mesurer la correction contre une référence mesurerait l'humain."""
            if item.status != 'SUCCESS':
                return None
            segments = item.segments_json or []
            text = ' '.join((s.get('text') or '').strip() for s in segments
                            if isinstance(s, dict)).strip()
            if text:
                return text
            return (item.text or None) if not item.corrected_segments_json else None

        def _read_reference(path):
            from .utils.transcript_documents import read_transcript_document
            doc = read_transcript_document(path)
            reading = {'format': doc.format, 'turns': len(doc.segments),
                       'timed': doc.is_timed, 'windows': len(doc.windows),
                       'outside_speech': len(doc.outside_speech)}
            spoken = doc.transcribed_windows
            if len(spoken) < len(doc.windows):
                # Extraits laissés vides : la mesure ne compare que les plages transcrites
                # (`result_evaluation.COVERED_SPANS`).
                reading['empty_windows'] = len(doc.windows) - len(spoken)
                reading['covered_spans'] = [[w['start'], w['end']] for w in spoken]
            return doc.text, reading

        def _import_existing_result(item):
            from .workers import import_existing_result
            import_existing_result(item)

        def _timed_segments(item):
            """Les segments du résultat s'ils sont TOUS horodatés — M1 aligne sur le temps."""
            segments = [s for s in (item.segments_json or []) if isinstance(s, dict)]
            timed = all(isinstance(s.get('start_time'), (int, float))
                        and isinstance(s.get('end_time'), (int, float)) for s in segments)
            return segments if segments and timed else None

        def _disagreement(a, b):
            """M1 (`divergence_segments`), moyenné dans les DEUX sens : la mesure compte comme
            désaccord total ce que la référence a et que l'autre n'a pas — d'un seul côté, elle
            dépendrait de l'ordre des cards. None si l'un des deux n'a pas de temps (un résultat
            existant non horodaté) : M1 n'aligne pas un texte sans temps."""
            from wama.common.services.divergence import divergence_segments
            sa, sb = _timed_segments(a), _timed_segments(b)
            if not sa or not sb:
                return None
            one = divergence_segments(sa, sb)['divergence_globale']
            other = divergence_segments(sb, sa)['divergence_globale']
            if one is None or other is None:
                return None
            return round((one + other) / 2, 4)

        def _model_key(item):
            return item.model_key or (f'transcriber:{item.used_backend}' if item.used_backend else '')

        def _result_segments(item):
            """Les segments PRODUITS (avec leur locuteur) — même règle que `_asr_text`."""
            if item.status != 'SUCCESS':
                return None
            return [s for s in (item.segments_json or []) if isinstance(s, dict)]

        def _reference_segments(path):
            from .utils.transcript_documents import read_transcript_document
            return read_transcript_document(path).segments

        def _speaker_model_key(item):
            """Qui a ATTRIBUÉ les locuteurs : le moteur lui-même s'il diarise (VibeVoice), sinon
            le pipeline pyannote de la card — la règle de `workers.py` (Step 4b), relue ici."""
            from .backends.manager import TranscriberBackendManager
            engine = TranscriberBackendManager.get_instance()._backends.get(item.used_backend or '')
            if engine is not None and getattr(engine, 'supports_diarization', False):
                return _model_key(item)
            from wama.common.backends.pyannote_diarizer import catalogue_key_for
            return catalogue_key_for(getattr(item, 'diarization_model', '') or None)

        register_evaluation(EvaluationSpec(
            surface='transcriber', reference_field='reference_result',
            result_text=_asr_text, read_reference=_read_reference,
            model_key=_model_key,
            # Diarisation (2026-09-30) : cpWER (qui a dit quoi) et DER (qui parle quand), mesurés
            # quand la référence ET la sortie nomment leurs locuteurs — sinon, pas de ligne.
            metrics=('wer', 'cer', 'cpwer', 'der'),
            result_segments=_result_segments, read_reference_segments=_reference_segments,
            segment_model_key=_speaker_model_key,
            reference_extensions=SUPPORTED_EXTENSIONS,
            # Port `work_result` (capacité `has_result_import`) : une transcription faite ailleurs
            # devient le résultat de la card — et se compare à la référence comme un modèle.
            result_field='work_result', import_result=_import_existing_result,
            # Lot SANS référence : l'entrée est le fichier audio (les doubles d'une card le
            # PARTAGENT, `duplicate_instance` ne copie jamais), le désaccord est M1.
            input_identity=lambda item: item.audio.name or None,
            # Les réglages qui changent les MOTS transcrits : deux cards Whisper, avec et sans
            # prétraitement, sont deux configurations à comparer (lots #442/#443, 2026-09-25).
            # Le résumé, la cohérence ne touchent pas le texte mesuré ; le PIPELINE de diarisation
            # change le cpWER et le DER (2026-09-30) : deux pipelines = deux configurations.
            # wama:redondance-ok — les réglages qui changent les MOTS transcrits : une sélection, pas une copie
            config_params=('preprocess_audio', 'level_speech', 'vad_mode', 'language_mode',
                           'hotwords', 'clean_mode', 'diarization_model'),
            disagreement=_disagreement,
            # Langue ENTENDUE par le moteur (posée par le worker) : `text_v2` y écrit les nombres
            # en chiffres des deux côtés (« vingt_quatre » d'un corpus contre « 24 »).
            language=lambda item: item.language or '',
            # De la parole : ses erreurs se décomposent par nature, et le taux « cohérence » se lit à
            # côté du verbatim (`error_nature`, accord de Fabien du 2026-12-28).
            spoken=True,
        ))

        # La durée des passages de chaque moteur, mesurée modèle par modèle (2026-12-31).
        from .pass_length import register as register_pass_length
        register_pass_length()

        # Détail inspecteur (schéma canonique INSPECTOR_DETAIL_FIELDS.md).
        # SPEC déclarative ENTIÈRE (A3a, portage 2026-10-03) : l'adapter code ne faisait que
        # nommer des champs et relibeller quatre réglages à la main (« Diarisation », « Résumé »,
        # « Mots-clés », « Cohérence »). Les libellés viennent désormais du SCHÉMA (`params.py`,
        # ceux de la modale ⚙) et un réglage vrai est affiché « Oui » par l'inspecteur, pour
        # toutes les apps.
        # Plus de `result_tabs` (retirés le 2026-10-13, R126) : la modale propre qu'ils
        # structuraient est retirée — transcription, locuteurs, résumé, cohérence et évaluation
        # sont les faces de la visionneuse commune, TXT/SRT ses téléchargements.
        from wama.common.utils.detail_registry import register_app_detail_spec
        register_app_detail_spec('transcriber', Transcript, {
            'source_file': 'audio',
            'source_type': {'const': 'audio'},
            'engine': 'backend',
            'engine_effective': 'used_backend',
            'result_text': 'text',
            # Le reste du résultat, que la révision garde avec le texte (2026-12-02) : les segments
            # horodatés et leurs locuteurs, le résumé, la cohérence.
            'result_data': ['segments_json', 'summary', 'key_points', 'action_items',
                            'coherence_score', 'coherence_notes', 'coherence_suggestion', 'translated_text'],
            # Plus d'`extra` (2026-11-23) : les réglages du volet sont ceux du SCHÉMA, tous, pour
            # toute app (`detail_from_spec`) — la liste de quatre écrite ici en taisait les autres.
        })

        # Les MARQUES d'une transcription dans le vocabulaire temporel commun (marche 1 de
        # `ROUTE §10.7`, 2026-11-24 — D7 : aucun stockage ne change, un lecteur rend les noms
        # communs). Trois pistes imbriquées : les tours de parole (DÉRIVÉS : les phrases
        # consécutives d'un même locuteur), les phrases (les segments du moteur, corrigés s'ils
        # l'ont été — la règle de l'éditeur, `views._editor_segments`), et les mots, rangés DANS
        # chaque phrase. `timing` est l'ORIGINE d'un mot : entendu, aligné, estimé, interpolé.
        # Les contraintes d'inclusion sont MESURÉES tenues avant d'être déclarées (2026-11-24, 58
        # transcriptions réelles : 36 676 mots, aucun hors de sa phrase ; les phrases sont dans
        # leur tour par construction).
        # Ce que l'écran et les gestes ont à savoir (`ROUTE §10.7.14`, 2026-11-24) : la piste
        # principale est celle des PHRASES ; l'écran montre par défaut le plus haut niveau qui
        # découpe au-dessus d'elle — les tours de parole s'ils ont été calculés (2026-12-03) ; un
        # tour se colore par son locuteur ; une phrase se retaille, se scinde et se fusionne, dans
        # la transcription elle-même — les gestes de la page d'édition (`wama-segments.js` :
        # `retime`, `splitAt`, `mergeAt`). ⏳ La SÉVÉRITÉ d'une phrase (la cohérence jugée par
        # l'IA, sinon la confiance) se calcule encore dans le script (`wama-segments.js:67-73`) :
        # la déclarer ici demande que la source la rende — à faire avec la zone temporelle.
        from wama.common.catalog.marks import (CATEGORY, INCLUSION, IN_PLACE, Track,
                                               register_tracks)
        # Et l'ACCORD DES VERSIONS (2026-12-21, marche 7 palier 4 bis) : sur une card qui fusionne
        # ses variations, ses passages et leurs mots colorés par leur accord — les pistes COMMUNES de
        # l'étape de fusion (`fusion_process.agreement_tracks`), vides sur une card sans fusion.
        from wama.common.services.fusion_process import agreement_tracks
        register_tracks(Transcript, (
            Track('turns', 'Tours de parole', runs_of='sentences', by='speaker',
                  origin='speaker_runs', color_by='speaker', scale=CATEGORY),
            Track('sentences', 'Phrases', source='wama.transcriber.views:_editor_segments',
                  fields=(('start', 'start_time'), ('end', 'end_time')),
                  attributes=('text', ('speaker', 'speaker_id'), 'confidence'),
                  parent='turns', constraint=INCLUSION, origin='transcription',
                  main=True, gestures=('retime', 'split', 'merge'), edits=IN_PLACE),
            Track('words', 'Mots', within='words', parent='sentences', constraint=INCLUSION,
                  attributes=(('text', 'word'), 'probability'),
                  origin='transcription', origin_field='timing'),
            *agreement_tracks(),
        ))
