"""
Les mesures par TÂCHE et l'ENTRÉE d'un modèle dans celles déjà en place (`common/catalog/measures.py`,
`WAMA_QUALITE §10.13`).

Contrat gardé, sur des mesures synthétiques (aucun modèle chargé, aucun traitement lancé) :
  • un ensemble se DÉRIVE de ce qui est rangé — sa tâche est celle des modèles qu'il a mesurés ;
  • un lot du compte d'évaluation n'est une cible que s'il COMPARE déjà deux modèles de la tâche ;
  • un modèle installé de la même tâche, absent de l'ensemble, est une case MANQUANTE ; un modèle
    d'une autre tâche, ou qu'un banc nomme sous un autre protocole (facteur d'agrandissement), non ;
  • l'ENTRÉE rejoue le banc pour ce seul modèle, avec l'échantillon et le seuil d'origine, et pose
    dans un lot la configuration de référence, le select de modèle changé, puis la lance.
"""
import os
import shutil
import tempfile
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from wama.common.catalog import measures
from wama.common.models import ResultEvaluation
from wama.model_manager.models import AIModel


def _model(key, task, **capabilities):
    return AIModel.objects.create(model_key=key, name=key, model_type='other',
                                  source=key.split(':')[0], is_downloaded=True, is_available=True,
                                  capabilities={'task': task, **capabilities})


class BenchEntryTest(TestCase):
    """Un banc rangé : sa tâche, ses cases manquantes, le rejeu pour un seul modèle."""

    def setUp(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        self.reference = os.path.join(folder, 'reference.json')
        with open(self.reference, 'w', encoding='utf-8') as f:
            f.write('{}')
        patcher = mock.patch('wama.model_manager.services.bench.benchmark_reference',
                             return_value=self.reference)
        patcher.start()
        self.addCleanup(patcher.stop)
        for key in ('test:up-a', 'test:up-b'):
            entry = _model(key, 'upscale', scale=4)
            ResultEvaluation.objects.create(
                app='model_manager', object_type='UpscaleBench', object_id=entry.pk,
                metric='lpips', model_key=key, value=0.2, direction='lower',
                protocol='bicubic_x4_v1', reference_name='upscale_test_v1',
                detail={'errors': 2.0, 'reference_length': 40, 'unit': 'image'})
        self.newcomer = _model('test:up-new', 'upscale', scale=4)
        self.other_scale = _model('test:up-x2', 'upscale', scale=2)
        self.other_task = _model('test:detector', 'detect')

    def _set(self):
        return next(s for s in measures.evaluation_sets() if s.benchmark == 'upscale_test_v1')

    def test_the_set_takes_the_task_of_the_models_it_measured(self):
        found = self._set()
        self.assertEqual(found.tasks, frozenset({'upscale'}))
        self.assertEqual(found.models, {'test:up-a', 'test:up-b'})
        self.assertEqual((found.protocol, found.limit), ('upscale', 40))
        self.assertTrue(found.replayable)

    def test_only_an_installed_model_of_the_same_task_and_protocol_is_missing(self):
        missing = {c['model'] for c in measures.missing_cells() if c['set'] == self._set().key}
        self.assertEqual(missing, {'test:up-new'})

    def test_entering_replays_the_bench_for_that_model_alone(self):
        with mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as delay:
            result = measures.enroll('test:up-new')
        delay.assert_called_once_with('upscale', 'upscale_test_v1', 'test:up-new', 40, None)
        self.assertEqual([e['set'] for e in result['entered']], [self._set().key])

    def test_the_nightly_catch_up_stops_at_its_budget_and_says_what_is_left(self):
        _model('test:up-new2', 'upscale', scale=4)
        with mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as delay:
            result = measures.catch_up(budget=1)
        self.assertEqual(delay.call_count, 1)
        self.assertEqual((result['entered'], result['left'], result['errors']), (1, 1, []))

    def test_the_measure_button_previews_then_queues_the_entry(self):
        from django.urls import reverse
        self.client.force_login(get_user_model().objects.create_superuser('measure_admin', password='x'))
        url = reverse('model_manager:api_model_measure')
        with mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as replay, \
                mock.patch('wama.model_manager.tasks.enroll_models_task.delay') as queued:
            preview = self.client.post(url, {'model_id': 'test:up-new', 'dry_run': True},
                                       content_type='application/json').json()
            replay.assert_not_called()
            sent = self.client.post(url, {'model_id': 'test:up-new'},
                                    content_type='application/json').json()
        self.assertEqual([e['set'] for e in preview['entered']], [self._set().key])
        self.assertTrue(sent['queued'])
        queued.assert_called_once_with(['test:up-new'])

    def test_a_model_already_measured_does_not_enter_again(self):
        with mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as delay:
            result = measures.enroll('test:up-a')
        delay.assert_not_called()
        self.assertEqual(result['entered'], [])

    def test_a_reference_that_is_not_a_named_bench_is_said_not_replayable(self):
        with mock.patch('wama.model_manager.services.bench.benchmark_reference',
                        return_value=self.reference + '.absent'):
            found = self._set()
            with mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as delay:
                result = measures.enroll('test:up-new')
        self.assertFalse(found.replayable)
        delay.assert_not_called()
        self.assertEqual(len(result['skipped']), 1)


class LotEntryTest(TestCase):
    """Un lot du compte d'évaluation : cible s'il compare, entrée par la configuration de référence."""

    def setUp(self):
        from wama.common.utils.batch_common import attach_to_batch
        from wama.transcriber.models import BatchTranscript, BatchTranscriptItem, Transcript

        self.user = get_user_model().objects.create_user(measures.EVALUATION_USERNAME)
        _model('test:asr-a', 'transcription')
        _model('test:asr-b', 'transcription')
        self.newcomer = _model('test:asr-new', 'transcription')
        self.batch = BatchTranscript.objects.create(user=self.user, total=0)
        self.cards = []
        for row, key in enumerate(('test:asr-a', 'test:asr-b')):
            card = Transcript.objects.create(user=self.user, audio='evaluation/meeting.wav',
                                             backend=key, status='SUCCESS')
            attach_to_batch(card, self.batch, row, item_model=BatchTranscriptItem,
                            fk_name='transcript')
            ResultEvaluation.objects.create(
                user=self.user, app='transcriber', object_type='Transcript', object_id=card.pk,
                metric='wer', model_key=key, value=0.3, direction='lower', protocol='text_v2',
                reference_name='meeting', detail={'errors': 3, 'reference_length': 10})
            self.cards.append(card)

    def _lot_sets(self):
        return [s for s in measures.evaluation_sets() if s.runner == measures.LOTS]

    def test_a_lot_comparing_two_models_is_a_target(self):
        found = self._lot_sets()
        self.assertEqual([s.batch_id for s in found], [self.batch.pk])
        self.assertEqual(found[0].tasks, frozenset({'transcription'}))
        self.assertIn(found[0].reference_card, {c.pk for c in self.cards})

    def test_a_lot_of_a_single_model_is_not_a_target(self):
        ResultEvaluation.objects.filter(model_key='test:asr-b').delete()
        self.assertEqual(self._lot_sets(), [])

    def test_entering_duplicates_the_reference_card_sets_the_model_and_starts_it(self):
        from wama import tool_api
        reference = self._lot_sets()[0].reference_card
        with mock.patch.object(tool_api, 'duplicate_item',
                               return_value={'duplicated': True, 'new_id': reference}) as copy, \
                mock.patch.object(tool_api, 'update_item_settings',
                                  return_value={'updated': ['backend']}) as settings, \
                mock.patch.object(tool_api, 'start_transcriber',
                                  return_value={'started': True}) as start:
            result = measures.enroll('test:asr-new')
        copy.assert_called_once_with(self.user, 'transcriber', reference)
        settings.assert_called_once_with(self.user, 'transcriber', reference,
                                         {'backend': 'test:asr-new'})
        start.assert_called_once_with(self.user, reference)
        self.assertEqual(len(result['entered']), 1)

    def test_a_model_already_posted_in_the_lot_is_not_posted_twice(self):
        from wama.transcriber.models import Transcript
        Transcript.objects.filter(pk=self.cards[0].pk).update(backend='test:asr-new')
        self.assertIn('test:asr-new', self._lot_sets()[0].models)
