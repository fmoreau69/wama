"""A requested TASK requires a DECLARED task (`matches_inputs`, 2026-10-07).

Until then a model with no task passed the task filter. Measured the day it changed: 255 of 259
catalogue rows declare their task; the other 4 (model-manager installs with empty capabilities)
entered selects by task — a diarizer (`pyannote`) offered as an audio-enhancement engine, once
the enhancer's select listed by task instead of by source.

2026-12-18 (Fabien's decision): a task is DECLARED as the principal one OR as a secondary one
(`capabilities['tasks']`) — a chat model that sees is filed under describing and reading
(`models.MODALITY_TASKS`), offered by the selects of those tasks, and drawn for them only with a
note for them (`model_selector._secondary_task_readings`).
"""
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, TestCase

from ..models import AIModel, add_flagged_modalities, default_inputs_for
from ..services.model_selector import get_registry_models, matches_inputs


def _model(**caps):
    return SimpleNamespace(capabilities=caps)


class TaskMustBeDeclaredTest(SimpleTestCase):

    def test_a_model_without_a_task_is_offered_for_no_task(self):
        self.assertFalse(matches_inputs(_model(), task='audio-enhance'))
        self.assertFalse(matches_inputs(_model(inputs_required=['work_audio']), task='ocr'))

    def test_a_model_declaring_the_task_is_offered_for_it_and_not_for_another(self):
        model = _model(task='audio-enhance', inputs_required=['work_audio'])
        self.assertTrue(matches_inputs(model, task='audio-enhance'))
        self.assertFalse(matches_inputs(model, task='ocr'))

    def test_without_a_requested_task_nothing_changes(self):
        # Counter-check: the strictness is about a REQUESTED task — input matching alone is free.
        self.assertTrue(matches_inputs(_model(inputs_required=['work_audio']),
                                       available_inputs=['work_audio']))


class SelectByTaskTest(TestCase):

    def test_a_select_by_task_leaves_out_a_model_without_a_task(self):
        for key, caps in (('enhancer:resemble', {'task': 'audio-enhance'}),
                          ('huggingface:org/diarizer', {})):
            AIModel.objects.create(model_key=key, name=key, model_type='speech',
                                   source=key.split(':')[0], is_downloaded=True, capabilities=caps)
        keys = [k for k, _ in get_registry_models(None, task='audio-enhance')[0]]
        self.assertIn('enhancer:resemble', keys)
        self.assertNotIn('huggingface:org/diarizer', keys)


def _chat_caps(sees: bool) -> dict:
    """The capabilities every discovery writes for a chat model (`add_flagged_modalities`)."""
    caps = {**default_inputs_for('text-generation'), 'task': 'text-generation', 'vision': sees}
    return add_flagged_modalities(caps, {'vision': sees})


class SightOpensTasksTest(SimpleTestCase):

    def test_a_chat_model_that_sees_describes_and_reads(self):
        self.assertEqual(['text-generation', 'translation', 'captioning', 'ocr'], _chat_caps(True)['tasks'])
        # Counter-check: a chat model that does not see opens no task of sight — the text it
        # converses in opens translation (2026-12-20, Fabien: the `translation` task).
        self.assertEqual(['text-generation', 'translation'], _chat_caps(False)['tasks'])

    def test_an_embedding_model_that_sees_does_not_describe(self):
        # `embeddinggemma-2` is listed under `vision` by Ollama: it takes an image, it does not
        # describe it (`MODALITY_TASKS` is keyed by the principal task).
        caps = add_flagged_modalities(
            {**default_inputs_for('feature-extraction'), 'task': 'feature-extraction'},
            {'vision': True})
        self.assertIn('image', caps['modalities'])
        self.assertEqual(['feature-extraction'], caps['tasks'])

    def test_a_secondary_task_is_matched_with_the_inputs_of_that_task(self):
        seer = _model(**_chat_caps(True))
        # It reads a page through the OCR contract (`work_file`), not through its prompt.
        self.assertTrue(matches_inputs(seer, task='ocr', available_inputs=['work_file']))
        self.assertTrue(matches_inputs(seer, task='captioning', consumes=['work_file']))
        # Counter-checks: the same chat model without sight reads nothing; as a chat model it
        # still needs its prompt.
        self.assertFalse(matches_inputs(_model(**_chat_caps(False)), task='ocr'))
        self.assertFalse(matches_inputs(seer, task='text-generation',
                                        available_inputs=['work_file']))


class SecondaryTaskSelectAndDrawTest(TestCase):

    def setUp(self):
        AIModel.objects.create(model_key='reader:ocr-a', name='ocr-a', model_type='ocr',
                               source='reader', is_downloaded=True, vram_gb=2.0,
                               capabilities={**default_inputs_for('ocr'), 'task': 'ocr'})
        AIModel.objects.create(model_key='ollama:seer', name='seer', model_type='llm',
                               source='ollama', is_downloaded=True, vram_gb=8.0,
                               capabilities=_chat_caps(True), benchmark_index=40.0,
                               benchmark_meta={'scale': 'aa_intelligence_index_v5',
                                               'category': 'llm', 'benchmarks': []})
        AIModel.objects.create(model_key='ollama:blind', name='blind', model_type='llm',
                               source='ollama', is_downloaded=True, vram_gb=4.0,
                               capabilities=_chat_caps(False))

    def _rows(self):
        return list(AIModel.objects.filter(model_key__in=['reader:ocr-a', 'ollama:seer',
                                                          'ollama:blind']))

    def test_the_select_of_a_task_offers_the_models_that_list_it(self):
        keys = [k for k, _ in get_registry_models(None, task='ocr')[0]]
        self.assertEqual({'reader:ocr-a', 'ollama:seer'}, set(keys))
        # Counter-check: the category anchor still holds for a model that declares nothing.
        self.assertNotIn('ollama:blind', keys)

    def test_a_secondary_task_without_a_note_stays_out_of_the_automatic_draw(self):
        from ..services.model_selector import _secondary_task_readings
        kept = _secondary_task_readings(self._rows(), 'ocr')
        self.assertEqual({'reader:ocr-a', 'ollama:blind'}, {m.model_key for m in kept})
        # Counter-check: drawn for its PRINCIPAL task, nothing changes.
        self.assertEqual(3, len(_secondary_task_readings(self._rows(), 'text-generation')))
        # And the draw itself applies the rule: alone in the lot, without a note, nothing is drawn.
        from ..services.model_selector import select_model
        self.assertIsNone(select_model(None, model_type='ocr', task='ocr',
                                       candidates=['ollama:seer'], prefer_loaded=False,
                                       vram_budget_gb=24.0))

    def test_a_translation_draw_keeps_the_translator_and_a_chat_model_measured_beside_it(self):
        """2026-12-20 (Fabien) : the Translator draws by the `translation` task. Its select offers
        every chat model (they all translate, as a secondary task), the automatic draw keeps the
        translator alone until WAMA has measured a chat model on the translator's references."""
        from wama.common.models import ResultEvaluation

        from ..services.bench import (
            RECALL_APP, TRANSLATION_METRIC, TRANSLATION_OBJECT, TRANSLATION_PROTOCOL,
        )
        from ..services.model_selector import _secondary_task_readings
        translator = AIModel.objects.create(
            model_key='ollama:translator', name='translator', model_type='nlp', source='ollama',
            is_downloaded=True, vram_gb=7.0,
            capabilities={**default_inputs_for('translation'), 'task': 'translation'})
        keys = {k for k, _ in get_registry_models(None, task='translation')[0]}
        self.assertEqual({'ollama:translator', 'ollama:seer', 'ollama:blind'}, keys)
        lot = self._rows() + [translator]
        kept = {m.model_key for m in _secondary_task_readings(lot, 'translation')}
        self.assertEqual({'reader:ocr-a', 'ollama:translator'}, kept)
        # Measured by WAMA on the SAME references as the translator: the chat model enters.
        for model in (translator, AIModel.objects.get(model_key='ollama:blind')):
            ResultEvaluation.objects.create(
                app=RECALL_APP, object_type=TRANSLATION_OBJECT, object_id=model.pk,
                metric=TRANSLATION_METRIC, model_key=model.model_key, value=0.4,
                direction='lower', protocol=TRANSLATION_PROTOCOL, reference_sha256='flores',
                reference_name='translation_flores_plus_fr_en_v1',
                detail={'errors': 40, 'reference_length': 100})
        kept = {m.model_key for m in _secondary_task_readings(lot, 'translation')}
        self.assertEqual({'reader:ocr-a', 'ollama:translator', 'ollama:blind'}, kept)
        # 2026-12-24 (Fabien : « comparaison sur les phrases communes ») — a note of MORE pairs of the
        # same set (the English pivot, which holds fr↔en) is measured beside the translator on their
        # common sentences ; the note is of ONE family, its task (B1) : it admits the chat model to
        # the translator's draw, never to a draw that does not ask for it.
        from ..services.bench import TRANSLATION_FAMILY
        from ..services.internal_quality import FAMILIES_KEY, ITEM_SPACE_KEY, PER_ITEM_KEY
        from ..services.model_selector import select_model
        ResultEvaluation.objects.filter(model_key='ollama:blind').delete()
        space = 'flores_plus|flores_jsonl:sacrebleu:chrF2|version:2.6.0'

        def note(model, reference, items, declared=space):
            ResultEvaluation.objects.filter(model_key=model.model_key).delete()
            ResultEvaluation.objects.create(
                app=RECALL_APP, object_type=TRANSLATION_OBJECT, object_id=model.pk,
                metric=TRANSLATION_METRIC, model_key=model.model_key, value=0.4,
                direction='lower', protocol=TRANSLATION_PROTOCOL, reference_sha256=reference,
                reference_name=reference,
                detail={'errors': sum(e for e, _n in items.values()),
                        'reference_length': 100.0 * len(items), PER_ITEM_KEY: items,
                        FAMILIES_KEY: {TRANSLATION_FAMILY: sorted(items)},
                        **({ITEM_SPACE_KEY: declared} if declared else {})})

        seer = AIModel.objects.get(model_key='ollama:seer')
        fr = {f'{pair}/{k}': [40.0, 100.0] for pair in ('fr-en', 'en-fr') for k in range(4)}
        seer_items = {**{k: [20.0, 100.0] for k in fr}, **{f'de-en/{k}': [30.0, 100.0] for k in range(4)}}
        note(translator, 'translation_flores_plus_fr_en_v1', fr)
        note(seer, 'translation_flores_plus_en_pivot_v1', seer_items)
        kept = {m.model_key for m in _secondary_task_readings(lot, 'translation',
                                                              family=TRANSLATION_FAMILY)}
        self.assertEqual({'reader:ocr-a', 'ollama:translator', 'ollama:seer'}, kept)
        # 2026-12-25 (revérification à neuf ; Fabien : « les notes sont par tâche ») : the draw of the
        # TASK asks for its family by itself (`measures.TASK_FAMILIES`) — the select of an app, which
        # passes none, draws the chat model measured better on the common sentences, as the service.
        draw = dict(candidates=['ollama:translator', 'ollama:seer'], task='translation',
                    prefer_loaded=False, vram_budget_gb=24.0, quality_intent=100)
        self.assertEqual('ollama:seer', select_model(None, **draw).model_key)
        # Counter-checks : the bare reading without the family ; no item space declared.
        self.assertNotIn('ollama:seer', {m.model_key for m in _secondary_task_readings(lot, 'translation')})
        note(seer, 'translation_flores_plus_en_pivot_v1', seer_items, declared='')
        self.assertNotIn('ollama:seer', {m.model_key for m in _secondary_task_readings(
            lot, 'translation', family=TRANSLATION_FAMILY)})
        self.assertEqual('ollama:translator', select_model(None, **draw).model_key)

    def test_a_secondary_task_with_a_note_is_drawn_by_that_note(self):
        from ..services.benchmark_sync import TaskNote
        from ..services.model_selector import _secondary_task_readings
        seer = AIModel.objects.get(model_key='ollama:seer')
        entry = {'category': 'document', 'scale': 'arena_elo_document', 'value': 1200.0,
                 'direction': 'higher'}
        seer.benchmark_meta = {**seer.benchmark_meta, 'benchmarks': [entry]}
        seer.save(update_fields=['benchmark_meta'])
        kept = {m.model_key: m for m in _secondary_task_readings(self._rows(), 'ocr')}
        view = kept['ollama:seer']
        self.assertIsInstance(view, TaskNote)
        # Its OCR note, never its intelligence index.
        self.assertEqual((1200.0, 'arena_elo_document'),
                         (view.benchmark_index, view.benchmark_meta['scale']))
        # The draw hands back the catalogue ROW, not the reading.
        from ..services.model_selector import select_model
        chosen = select_model(None, model_type='ocr', task='ocr', candidates=['ollama:seer'],
                              prefer_loaded=False, vram_budget_gb=24.0)
        self.assertIsInstance(chosen, AIModel)
        self.assertEqual('ollama:seer', chosen.model_key)

    def test_a_wama_measure_alongside_a_specialist_counts_as_a_note(self):
        from ..services import model_selector
        scores = {'reader:ocr-a': [{'scale': 'internal_ocr', 'reference_set': 'r1'}],
                  'ollama:seer': [{'scale': 'internal_ocr', 'reference_set': 'r1'}]}
        with mock.patch('wama.model_manager.services.internal_quality.internal_scores',
                        return_value=scores):
            kept = model_selector._secondary_task_readings(self._rows(), 'ocr')
        self.assertIn('ollama:seer', {m.model_key for m in kept})
        # Counter-check: measured on OTHER references, it is not comparable — out.
        scores['ollama:seer'] = [{'scale': 'internal_ocr', 'reference_set': 'r2'}]
        with mock.patch('wama.model_manager.services.internal_quality.internal_scores',
                        return_value=scores):
            kept = model_selector._secondary_task_readings(self._rows(), 'ocr')
        self.assertNotIn('ollama:seer', {m.model_key for m in kept})
        # B1 (2026-12-21): a measure of ONE family (the code bench) admits the model to the draws of
        # that family only — never to every draw of the task.
        scores = {'reader:ocr-a': [{'scale': 'internal_ocr', 'reference_set': 'r1', 'family': 'printed'}],
                  'ollama:seer': [{'scale': 'internal_ocr', 'reference_set': 'r1', 'family': 'printed'}]}
        with mock.patch('wama.model_manager.services.internal_quality.internal_scores',
                        return_value=scores) as read:
            whole = model_selector._secondary_task_readings(self._rows(), 'ocr')
            printed = model_selector._secondary_task_readings(self._rows(), 'ocr', family='printed')
        self.assertNotIn('ollama:seer', {m.model_key for m in whole})
        self.assertIn('ollama:seer', {m.model_key for m in printed})
        self.assertEqual('printed', read.call_args.kwargs['family'], 'the family parts are asked for')
