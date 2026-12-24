"""The anonymizer's model select on route F4b step ⑤ (2026-10-07): it lists by TASK and stores
catalogue KEYS — the pattern of the enhancer (`enhancer.tests.CatalogueKeysTest`).

Measured before switching: once document layout and open-vocabulary detection left `detect`
(`9c2b2e8e`), the task domain gives the same 32 models as the old `source='anonymizer'` one, all
served. A model of another source may still enter it tomorrow: the launch refuses what nothing
serves, with the reason.
"""
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import SimpleTestCase, TestCase

from wama.anonymizer.models import Media

User = get_user_model()
YOLO_KEY = 'anonymizer:yolo:yolo11n.pt'
OTHER_SOURCE_KEY = 'huggingface:org/detr'


def _catalogue_rows():
    from wama.model_manager.models import AIModel
    for key, task in ((YOLO_KEY, 'detect'), ('anonymizer:sam3', 'segment'),
                      (OTHER_SOURCE_KEY, 'detect')):
        AIModel.objects.update_or_create(model_key=key, defaults=dict(
            name=key, model_type='vision', source=key.split(':')[0], is_downloaded=True,
            capabilities={'task': task, 'inputs_required': ['work_file']}))


class DeclaredDomainTest(SimpleTestCase):

    def test_the_select_lists_by_the_declared_tasks_and_carries_no_static_list(self):
        from wama.anonymizer.params import PARAMS_JSON
        from wama.anonymizer.utils.model_config import DETECTION_TASKS, MODEL_SPEC
        field = next(p for p in PARAMS_JSON if p['name'] == 'model_to_use')
        self.assertEqual(MODEL_SPEC, field['options_query'])
        self.assertNotIn('source', field['options_query'], 'a domain by source hides installed models')
        self.assertFalse(field.get('choices'), 'a static list would bring the bare-id key space back')
        self.assertEqual(','.join(DETECTION_TASKS), MODEL_SPEC['task'])

    def test_the_auto_coverage_reads_the_same_declaration(self):
        # ONE declaration: the select, the « auto » coverage and the view read the same object.
        from wama.anonymizer.utils import model_config, model_selector
        self.assertIs(model_config.DETECTION_TASKS, model_selector.DETECTION_TASKS)


class CatalogueKeyReadingTest(TestCase):

    def setUp(self):
        _catalogue_rows()

    def test_every_form_of_before_reads_as_its_key(self):
        from wama.anonymizer.utils.yolo_utils import catalogue_key_for
        for given, key in ((YOLO_KEY, YOLO_KEY), ('yolo:yolo11n.pt', YOLO_KEY),
                           ('detect/faces/yolo11n.pt', YOLO_KEY), ('sam3_vit_h', 'anonymizer:sam3'),
                           (OTHER_SOURCE_KEY, OTHER_SOURCE_KEY)):
            with self.subTest(given=given):
                self.assertEqual(key, catalogue_key_for(given))
        # Counter-check: what designates no catalogued model reads as « auto ».
        for given in ('auto', '', None, 'ghost.pt', 'default'):
            with self.subTest(given=given):
                self.assertEqual('', catalogue_key_for(given))

    def test_the_identifier_is_the_key_without_its_source(self):
        from wama.anonymizer.utils.yolo_utils import catalogue_id_for
        self.assertEqual('yolo:yolo11n.pt', catalogue_id_for(YOLO_KEY))
        self.assertEqual('org/detr', catalogue_id_for(OTHER_SOURCE_KEY))

    def test_the_task_helper_no_longer_rebuilds_a_key_of_its_own(self):
        # `tasks._catalogue_key` recomposed `anonymizer:<id>` — wrong for another source.
        from wama.anonymizer.tasks import _catalogue_key
        self.assertEqual(OTHER_SOURCE_KEY, _catalogue_key(OTHER_SOURCE_KEY))
        self.assertEqual(YOLO_KEY, _catalogue_key('/weights/detect/yolo11n.pt'))
        self.assertIsNone(_catalogue_key('ghost.pt'))


class WritersAndReadersTest(TestCase):

    def setUp(self):
        from wama.accounts.permissions import GROUP_PREFIX
        _catalogue_rows()
        self.user = User.objects.create_user('anon_keys', password='x')
        self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}recherche')[0])

    def _media(self, model):
        # The classes mode, said : the description is the default since 2026-11-24.
        return Media.objects.create(user=self.user, file='anonymizer/x/input/sample.png',
                                    model_to_use=model, target_mode='classes')

    def test_every_writer_stores_a_catalogue_key(self):
        for given, stored in (('yolo:yolo11n.pt', YOLO_KEY), (YOLO_KEY, YOLO_KEY),
                              ('sam3', 'anonymizer:sam3'), ('auto', 'auto'), (None, None)):
            with self.subTest(given=given):
                media = self._media(given)
                self.assertEqual(stored, Media.objects.get(pk=media.pk).model_to_use)

    def test_the_item_modal_gets_the_key_its_options_carry(self):
        from django.urls import reverse
        self.client.force_login(self.user)
        media = Media.objects.create(user=self.user, file='anonymizer/x/input/sample.png')
        Media.objects.filter(pk=media.pk).update(model_to_use='yolo:yolo11n.pt')   # row of before
        data = self.client.get(reverse('anonymizer:get_media_settings', args=[media.pk])).json()
        self.assertEqual(YOLO_KEY, data['values']['model_to_use'])
        # …and, under « auto » in the classes mode, the forecast of who looks for each object.
        Media.objects.filter(pk=media.pk).update(model_to_use='auto', target_mode='classes',
                                                 classes2blur=['face'])
        with mock.patch('wama.anonymizer.tasks.needs_parallel_detection', return_value={
                'models': [{'model_key': YOLO_KEY, 'classes': ['face']}]}):
            data = self.client.get(reverse('anonymizer:get_media_settings', args=[media.pk])).json()
        self.assertEqual([[YOLO_KEY]], [step['by'] for step in data['forecast']])

    def test_the_launch_rejects_a_model_nothing_serves_with_the_reason(self):
        from wama.anonymizer import tasks
        media = self._media(OTHER_SOURCE_KEY)
        with mock.patch('wama.common.backends.manager.backend_for_key', return_value=None), \
                mock.patch.object(tasks, '_console'):
            with self.assertRaisesRegex(ValueError, OTHER_SOURCE_KEY):
                tasks._detection_kwargs(media, self.user)

    def test_a_served_model_is_the_one_that_runs(self):
        # Counter-check: the refusal is about what nothing serves, not about the key form.
        from wama.anonymizer import tasks
        media = self._media(YOLO_KEY)
        with mock.patch('wama.common.backends.manager.backend_for_key', return_value=object), \
                mock.patch('wama.anonymizer.utils.yolo_utils.model_path_for',
                           return_value='/weights/yolo11n.pt') as path_for, \
                mock.patch.object(tasks, '_console'):
            kwargs = tasks._detection_kwargs(media, self.user)
        self.assertEqual('/weights/yolo11n.pt', (kwargs[0] if isinstance(kwargs, tuple)
                                                 else kwargs)['model_path'])
        self.assertEqual('yolo:yolo11n.pt', path_for.call_args.args[0])


class DesignatedModelAgainstCoverageTest(TestCase):
    """2026-10-15 — a card asking for « face » with a designated face model ran the coverage's
    ENSEMBLE instead (yolov9c + yolov9e), silently: four detectors compared on batch #685, one
    single ensemble executed. Since 2026-12-24 (decision of Fabien: « on a toujours eu le choix du
    modèle indépendamment des classes sélectionnées ») the designated model ALWAYS runs alone: the
    coverage is consulted under « auto » only ; what the model does not see is said, never
    looked for by another model behind the user's back."""

    ENSEMBLE = {'parallel': True, 'coverage': 1.0, 'unsupported_classes': [], 'models': [
        {'id': 'yolo:a-face.pt', 'path': '/w/a-face.pt', 'name': 'a', 'classes': ['face'],
         'model_key': 'anonymizer:yolo:a-face.pt'},
        {'id': 'yolo:b-face.pt', 'path': '/w/b-face.pt', 'name': 'b', 'classes': ['face'],
         'model_key': 'anonymizer:yolo:b-face.pt'}]}

    def setUp(self):
        _catalogue_rows()
        self.user = User.objects.create_user('anon_designated', password='x')

    def _kwargs(self, model_classes, key=YOLO_KEY, wanted=('face',)):
        """The designated model's classes are the CATALOGUE's (what the discovery of its engine
        read in its weights) — the question the task asks, like the page and the coverage."""
        from wama.anonymizer import tasks
        from wama.model_manager.models import AIModel
        AIModel.objects.update_or_create(model_key=key, defaults=dict(
            name=key, model_type='vision', source=key.split(':')[0], is_downloaded=True,
            capabilities={'task': 'detect', 'classes': list(model_classes)}))
        media = Media.objects.create(user=self.user, file='anonymizer/x/input/sample.png',
                                     model_to_use=key, classes2blur=list(wanted),
                                     target_mode='classes')
        with mock.patch('wama.common.backends.manager.backend_for_key', return_value=object), \
                mock.patch('wama.anonymizer.utils.yolo_utils.model_path_for',
                           return_value='/weights/chosen.pt'), \
                mock.patch.object(tasks, 'needs_parallel_detection',
                                  return_value=self.ENSEMBLE) as coverage, \
                mock.patch.object(tasks, '_console') as self.console:
            kwargs = tasks._detection_kwargs(media, self.user)
        return (kwargs[0] if isinstance(kwargs, tuple) else kwargs), coverage

    def _warnings(self) -> list:
        return [call.args[1] for call in self.console.call_args_list if 'warning' in call.args[2:]]

    def test_a_designated_model_that_sees_faces_runs_alone(self):
        kwargs, coverage = self._kwargs(['Face'])
        self.assertEqual('/weights/chosen.pt', kwargs.get('model_path'))
        self.assertEqual(YOLO_KEY, kwargs.get('model_key'))
        self.assertNotIn('models', kwargs, 'the ensemble replaced the designated model')
        coverage.assert_not_called()
        self.assertEqual([], self._warnings(), 'nothing to say: it sees all that was asked')

    def test_a_designated_model_blind_to_faces_still_runs_alone_and_says_what_it_skips(self):
        """2026-12-24 : until then a ticked face or plate the designated model does not see handed
        ALL the objects to the coverage (the card named one model, another set ran). It runs alone,
        and the console NAMES the ticked objects that will not be blurred."""
        kwargs, coverage = self._kwargs(['person', 'car'], wanted=('face', 'person'))
        coverage.assert_not_called()
        self.assertEqual('/weights/chosen.pt', kwargs.get('model_path'))
        self.assertEqual(YOLO_KEY, kwargs.get('model_key'))
        self.assertNotIn('models', kwargs, 'the coverage replaced the designated model')
        said = self._warnings()
        self.assertEqual(1, len(said), said)
        self.assertRegex(said[0], r'ne détecte pas : Visage\.')
        self.assertNotIn('Personne', said[0], 'only what it does NOT see is named')

    def test_a_designated_model_that_can_find_nothing_asked_is_refused(self):
        """2026-12-03 (fresh reviewer) : the card ended SUCCESSFUL on a file where nothing was blurred —
        an emptied list, or objects the designated model does not know. The refusal of an empty list
        only lived under « auto »."""
        with self.assertRaisesRegex(ValueError, 'Aucune classe à flouter'):
            self._kwargs(['Face'], wanted=[])
        with self.assertRaisesRegex(ValueError, 'aucun des objets choisis.*Voiture'):
            self._kwargs(['Face'], wanted=['Car'])
        kwargs, _coverage = self._kwargs(['Face', 'car'], wanted=['Car', 'Dog'])
        self.assertEqual('/weights/chosen.pt', kwargs.get('model_path'), 'one of them is enough')

    def test_under_auto_the_modal_forecasts_what_the_launch_runs_for_each_object(self):
        """2026-12-06 (Fabien : prévoir les modèles d'« auto » comme la description dit qui cherche
        chaque concept) : the forecast under the model select is the coverage the launch consults,
        object by object ; silent under a designated model, which looks for everything, alone."""
        from wama.anonymizer import tasks
        media = Media.objects.create(user=self.user, file='anonymizer/x/input/sample.png',
                                     model_to_use='auto', classes2blur=['face', 'plate'],
                                     target_mode='classes')
        with mock.patch.object(tasks, 'needs_parallel_detection', return_value=self.ENSEMBLE), \
                mock.patch.object(tasks, '_console'):
            kwargs = tasks._detection_kwargs(media, self.user)[0]
            forecast = tasks.classes_forecast(media)
            media.model_to_use = YOLO_KEY
            designated = tasks.classes_forecast(media)
            media.model_to_use, media.target_mode = 'auto', 'description'
            described = tasks.classes_forecast(media)
        launched = [m['model_key'] for m in kwargs['models']]
        self.assertEqual([launched, []], [step['by'] for step in forecast])
        self.assertEqual([[], []], [designated, described])

    def test_auto_takes_one_model_per_class_and_the_auto_with_several_models_the_slider_count(self):
        """2026-12-23 (decision of Fabien: « Auto (un modèle) » by default, « Auto (plusieurs
        modèles) » on request, which gives back the former behaviour): « auto » asks the coverage for
        ONE detector per class ; `["auto"]` for the slider's count (`models_per_class_for`), combined
        in the card — the launch and the forecast alike. Checked models are variations: no forecast."""
        from wama.anonymizer import tasks
        from wama.anonymizer.utils import model_selector
        from wama.anonymizer.utils.model_config import models_per_class_for
        media = Media.objects.create(user=self.user, file='anonymizer/x/input/sample.png',
                                     model_to_use='auto', classes2blur=['face', 'plate'],
                                     target_mode='classes', precision_level=100)
        with mock.patch.object(tasks, 'needs_parallel_detection', return_value=self.ENSEMBLE) as cover, \
                mock.patch.object(tasks, '_console'):
            tasks._detection_kwargs(media, self.user)
            self.assertFalse(cover.call_args.args[2], '« auto » : one per class')
            media.model_to_use = ['auto']
            tasks._detection_kwargs(media, self.user)
            self.assertTrue(cover.call_args.args[2], '["auto"] : several per class')
            self.assertTrue(tasks.classes_forecast(media), 'its combination is forecast')
            media.model_to_use = [YOLO_KEY, 'auto']
            self.assertEqual([], tasks.classes_forecast(media), 'variations: each says its own')
        with mock.patch('wama.common.services.model_coverage.couvrir_classes',
                        return_value={'modeles': [], 'classes_non_couvertes': [],
                                      'couverture': 0}) as coverage:
            model_selector.select_best_models_by_precision(['face', 'plate'], 100)
            self.assertEqual(1, coverage.call_args.kwargs['models_per_class'])
            model_selector.select_best_models_by_precision(['face', 'plate'], 100, several=True)
            self.assertEqual(models_per_class_for(100), coverage.call_args.kwargs['models_per_class'])
        self.assertGreater(models_per_class_for(100), 1, 'the slider asks several at its top')

    def test_a_designated_plate_detector_runs_alone_under_its_own_class_name(self):
        """2026-11-07 : the plate box is `plate`, the plate detectors declare `license_plate` —
        and EgoBlur or RT-DETR do not open by YOLO, which the former reading used. Every designated
        plate detector was judged blind and replaced by the coverage, the card naming another
        model than the one that ran. The question is now the page's and the coverage's: the
        catalogue classes, the common alias matching (`model_coverage.classes_couvertes`)."""
        key = 'anonymizer:rtdetr-v2-license-plate'
        kwargs, coverage = self._kwargs(['license_plate'], key=key, wanted=['plate'])
        self.assertEqual(key, kwargs.get('model_key'))
        self.assertNotIn('models', kwargs, 'the coverage replaced the designated plate detector')
        coverage.assert_not_called()


class PromptModelTest(TestCase):
    """2026-11-19 — LocateAnything was installed and unreachable : the description mode ran SAM3
    whatever the card designated. A designated model that READS a description (the rule the menu
    applies, `app_modes.mode_model_filter`) runs through the common ensemble, the processed
    description for its demand ; one left over from the classes mode does not, and SAM3 runs."""

    LOCATE = 'huggingface:nvidia/LocateAnything-3B'

    def setUp(self):
        from wama.model_manager.models import AIModel
        _catalogue_rows()
        self.user = User.objects.create_user('anon_description', password='x')
        AIModel.objects.update_or_create(model_key=self.LOCATE, defaults=dict(
            name='LocateAnything-3B', model_type='vision', source='huggingface',
            is_downloaded=True, capabilities={'task': 'zero-shot-object-detection',
                                              'inputs_required': ['work_file', 'prompt']}))
        AIModel.objects.update_or_create(model_key=YOLO_KEY, defaults=dict(
            name=YOLO_KEY, model_type='vision', source='anonymizer', is_downloaded=True,
            capabilities={'task': 'detect', 'inputs_required': ['work_file'],
                          'classes': ['face']}))

    def _kwargs(self, key):
        from wama.anonymizer import tasks
        media = Media.objects.create(user=self.user, file='anonymizer/x/input/sample.png',
                                     model_to_use=key, target_mode='description',
                                     sam3_prompt='logo, street sign')
        with mock.patch('wama.common.backends.manager.backend_for_key', return_value=object), \
                mock.patch('wama.common.utils.app_metadata.process_prompt_for',
                           side_effect=lambda app, field, text, **kw: (
                               {'prompt': text, 'original': text} if kw.get('full') else text)), \
                mock.patch.object(tasks, 'needs_parallel_detection',
                                  return_value={'parallel': False, 'models': []}), \
                mock.patch.object(tasks, '_console'):
            return tasks._detection_kwargs(media, self.user)

    def test_a_chosen_prompt_model_is_the_one_that_runs(self):
        kwargs, used = self._kwargs(self.LOCATE)
        self.assertEqual([self.LOCATE], [m['model_key'] for m in kwargs['models']])
        self.assertFalse(kwargs['use_sam3'], 'SAM3 does not run in its place')
        self.assertEqual('logo, street sign', kwargs['sam3_prompt'])
        self.assertEqual([self.LOCATE], used)

    def test_a_classes_model_left_over_lets_sam3_run(self):
        """A model left over from the classes mode reads no description : the card is read as
        « auto » (2026-11-24 : the concept router), SAM3 looking for what nothing else covers."""
        from wama.anonymizer import tasks
        with mock.patch.object(tasks, 'check_sam3_installed', return_value=True), \
                mock.patch.object(tasks, 'validate_sam3_prompt', return_value=(True, '')):
            kwargs, used = self._kwargs(YOLO_KEY)
        self.assertEqual([tasks.SAM3_KEY], used)
        self.assertEqual('logo, street sign', kwargs['models'][0]['prompt'])
        self.assertNotIn(self.LOCATE, [m.get('model_key') for m in kwargs.get('models') or []])

    def test_under_auto_each_concept_goes_to_who_covers_it_and_what_was_understood_is_kept(self):
        """2026-11-24 (A.2, decision 1) : under « auto » a described face goes to the face
        detectors the coverage picks — measured recall, slider, as in the classes mode —, the
        rest to SAM3 alone ; what the pipeline understood is KEPT on the media (shown in its
        two-state field), and the next launch reuses it without a second LLM pass."""
        from wama.anonymizer import tasks
        media = Media.objects.create(user=self.user, file='anonymizer/x/input/sample.png',
                                     model_to_use='auto', target_mode='description',
                                     sam3_prompt='les visages et les logos')
        cover = {'parallel': False, 'unsupported_classes': ['logo'], 'models': [
            {'id': 'yolo:face.pt', 'path': '/w/face.pt', 'name': 'face', 'classes': ['human face'],
             'model_key': YOLO_KEY}]}
        understood = {'prompt': 'human face, logo', 'original': 'les visages et les logos',
                      'enriched': True, 'translated': True}
        with mock.patch('wama.common.utils.app_metadata.process_prompt_for',
                        return_value=understood) as pipeline, \
                mock.patch.object(tasks, 'needs_parallel_detection', return_value=cover), \
                mock.patch.object(tasks, 'check_sam3_installed', return_value=True), \
                mock.patch.object(tasks, 'validate_sam3_prompt', return_value=(True, '')), \
                mock.patch.object(tasks, '_console'):
            kwargs, used = tasks._detection_kwargs(media, self.user)
            media.refresh_from_db()
            again = tasks._detection_kwargs(media, self.user)
        self.assertEqual([YOLO_KEY, tasks.SAM3_KEY], used)
        self.assertFalse(kwargs['use_sam3'], 'SAM3 runs inside the ensemble, for its part only')
        self.assertEqual('logo', kwargs['models'][1]['prompt'])
        self.assertEqual([('human face', [YOLO_KEY]), ('logo', [tasks.SAM3_KEY])],
                         [(s['concept'], s['by']) for s in kwargs['plan']])
        self.assertEqual('human face, logo', media.sam3_prompt_processed)
        self.assertEqual('les visages et les logos', media.sam3_prompt, 'the typed text is kept')
        self.assertIs(False, pipeline.call_args_list[1].kwargs['enrich'],
                      'understood once : the next launch does not ask the LLM again')
        self.assertEqual(used, again[1])
        # What the modal shows under the field (« Compris : concept → modèles ») : the SAME router,
        # read without the LLM, the catalogue names in place of the keys.
        with mock.patch.object(tasks, 'needs_parallel_detection', return_value=cover), \
                mock.patch.object(tasks, 'check_sam3_installed', return_value=True), \
                mock.patch('wama.common.utils.app_metadata.process_prompt_for') as no_llm:
            shown = tasks.description_plan(media)
        no_llm.assert_not_called()
        self.assertEqual([('human face', [YOLO_KEY]), ('logo', [tasks.SAM3_KEY])],
                         [(s['concept'], s['by']) for s in shown])
        media.target_mode = 'classes'
        self.assertEqual([], tasks.description_plan(media), 'nothing to show in the classes mode')

    def test_a_new_card_describes_the_offered_targets_and_shows_them_understood(self):
        """2026-11-24 (A.5, decision of Fabien : description by default, offered targets
        checked) : a new card is born in the description mode with the targets the field
        declares ; before any launch nor LLM, the modal already shows who will look for each."""
        from wama.anonymizer import tasks
        from wama.common.utils.app_metadata import default_prompt
        media = Media.objects.create(user=self.user, file='anonymizer/x/input/sample.png')
        self.assertEqual(('description', default_prompt('anonymizer', 'sam3_prompt')),
                         (media.target_mode, media.sam3_prompt))
        cover = {'parallel': True, 'unsupported_classes': [], 'models': [
            {'id': 'yolo:face.pt', 'path': '/w/face.pt', 'name': 'face',
             'classes': ['face', 'license plate'], 'model_key': YOLO_KEY}]}
        with mock.patch.object(tasks, 'needs_parallel_detection', return_value=cover), \
                mock.patch.object(tasks, 'check_sam3_installed', return_value=True), \
                mock.patch('wama.common.utils.prompt_pipeline.process_prompt') as no_llm:
            shown = {s['concept']: s['by'] for s in tasks.description_plan(media)}
        no_llm.assert_not_called()
        self.assertEqual([YOLO_KEY], shown['face'])
        self.assertEqual([YOLO_KEY], shown['license plate'])
        self.assertEqual([tasks.SAM3_KEY], shown['logo'])
        media.sam3_prompt = 'visages, la voiture rouge'
        with mock.patch.object(tasks, 'check_sam3_installed', return_value=True):
            self.assertEqual([], tasks.description_plan(media),
                             'a free text is shown once understood, never half guessed')

    def test_an_understood_colour_or_plane_is_shown_and_switches_the_qualification_on(self):
        """2026-11-25 (B, decision 1 of 2026-11-24 : « les réglages le reflètent ») : « red car »
        searched by a classes detector shows its colour under the field, and the launch switches
        the qualification on — its depth for a plane asked. Never switched off here."""
        from wama.anonymizer import tasks
        media = Media.objects.create(user=self.user, file='anonymizer/x/input/sample.png',
                                     model_to_use='auto', target_mode='description',
                                     sam3_prompt='la voiture rouge, un logo bleu',
                                     sam3_prompt_processed='red car, blue logo')
        cover = {'parallel': False, 'unsupported_classes': ['logo'], 'models': [
            {'id': 'yolo:coco.pt', 'path': '/w/coco.pt', 'name': 'coco', 'classes': ['car'],
             'model_key': YOLO_KEY}]}
        with mock.patch.object(tasks, 'needs_parallel_detection', return_value=cover), \
                mock.patch.object(tasks, 'check_sam3_installed', return_value=True), \
                mock.patch.object(tasks, '_console'):
            shown = tasks.description_plan(media)
            self.assertEqual([('car', {'color': 'red'}), ('blue logo', None)],
                             [(s['concept'], s.get('attrs')) for s in shown])
            self.assertEqual(['qualify_objects'], tasks.switch_requested_qualification(media))
            self.assertEqual([], tasks.switch_requested_qualification(media), 'already on')
            media.sam3_prompt_processed = 'car in the foreground'
            self.assertEqual(['qualify_depth'], tasks.switch_requested_qualification(media))
            media.sam3_prompt_processed = 'blue logo'
            self.assertEqual([], tasks.switch_requested_qualification(media),
                             'SAM3 reads the colour itself : nothing to measure')
        media.refresh_from_db()
        self.assertEqual((True, True), (media.qualify_objects, media.qualify_depth))

    def test_a_relation_or_a_rank_switches_on_what_it_measures_and_nothing_more(self):
        """2026-11-25 (B, relations and rank) : the owner's colour is measured, a distance rank
        needs the depth, a relation without attribute only needs the boxes."""
        from wama.anonymizer import tasks
        cover = {'parallel': True, 'unsupported_classes': [], 'models': [
            {'id': 'yolo:coco.pt', 'path': '/w/coco.pt', 'name': 'coco',
             'classes': ['face', 'person', 'car'], 'model_key': YOLO_KEY}]}
        expected = {'face of red person': ['qualify_objects'],
                    'nearest car': ['qualify_objects', 'qualify_depth'],
                    'largest car': ['qualify_objects'],
                    'face of person': []}
        for understood, switched in expected.items():
            media = Media.objects.create(user=self.user, file='anonymizer/x/input/sample.png',
                                         model_to_use='auto', target_mode='description',
                                         sam3_prompt=understood, sam3_prompt_processed=understood)
            with self.subTest(understood), \
                    mock.patch.object(tasks, 'needs_parallel_detection', return_value=cover), \
                    mock.patch.object(tasks, 'check_sam3_installed', return_value=False), \
                    mock.patch.object(tasks, '_console'):
                self.assertEqual(switched, tasks.switch_requested_qualification(media))


class ExceptionInADescriptionTest(TestCase):
    """2026-12-03 — « tous les visages sauf celui du premier plan » blurred every face, without a word."""

    COVER = {'parallel': False, 'unsupported_classes': [], 'models': [
        {'id': 'yolo:face.pt', 'path': '/w/face.pt', 'name': 'face', 'classes': ['face'], 'model_key': YOLO_KEY}]}

    def setUp(self):
        _catalogue_rows()
        self.user = User.objects.create_user('anon_exception', password='x')
        from wama.model_manager.models import AIModel
        AIModel.objects.update_or_create(model_key=PromptModelTest.LOCATE, defaults=dict(
            name='LocateAnything-3B', model_type='vision', source='huggingface', is_downloaded=True,
            capabilities={'task': 'zero-shot-object-detection', 'inputs_required': ['work_file', 'prompt']}))

    def _kwargs(self, understood, model='auto', said='x', **settings):
        from wama.anonymizer import tasks
        media = Media.objects.create(user=self.user, file='anonymizer/x/input/sample.png', model_to_use=model,
                                     target_mode='description', sam3_prompt=said, sam3_prompt_processed=understood,
                                     **settings)
        with mock.patch.object(tasks, 'needs_parallel_detection', return_value=self.COVER), \
                mock.patch.object(tasks, 'check_sam3_installed', return_value=True), \
                mock.patch.object(tasks, '_serves_mode', return_value=True), \
                mock.patch('wama.common.backends.manager.backend_for_key', return_value=object), \
                mock.patch.object(tasks, '_console'):
            kwargs, _models = tasks._detection_kwargs(media, self.user)
            return media, kwargs, tasks.switch_requested_qualification(media, kwargs.get('plan') or [])

    def test_the_exception_goes_to_the_plan_and_switches_on_what_proves_it(self):
        media, kwargs, switched = self._kwargs('face except face in the foreground')
        self.assertEqual([YOLO_KEY], [m['model_key'] for m in kwargs['models']])
        self.assertEqual([None, True], [s.get('except') for s in kwargs['plan']])
        self.assertEqual(['qualify_objects', 'qualify_depth'], switched, 'without it nothing would be proven')

    def test_a_designated_model_receives_the_objects_never_the_sentence(self):
        for key in (PromptModelTest.LOCATE, 'anonymizer:sam3'):
            with self.subTest(key=key):
                _media, kwargs, _switched = self._kwargs('logo except red logo', model=key)
                self.assertEqual([(key, 'logo')], [(m['model_key'], m['prompt']) for m in kwargs['models']])
                self.assertEqual({'color': 'red'}, kwargs['plan'][1]['attrs'])
        _media, kwargs, _switched = self._kwargs('logo, badge', model=PromptModelTest.LOCATE)
        self.assertNotIn('plan', kwargs, 'without exception : the path of before')

    def test_only_what_is_spared_is_refused_with_the_way_to_do_it(self):
        # What the language model really wrote of « tout sauf les visages [et les plaques] » (2026-12-04).
        # « Inverser » changes nothing to it : it only stales the blur, a plan that depended on it would be replayed
        # the wrong way round.
        for understood in ('everything except face', 'face', 'face except face', 'face, license plate', 'face except my face'):
            for model in ('auto', PromptModelTest.LOCATE):
                for inverted in (False, True):
                    with self.subTest(understood=understood, model=model, inverted=inverted), \
                            self.assertRaisesRegex(ValueError, 'sauf .*face.*épargner.*Inverser'):
                        self._kwargs(understood, model, said='floute tout sauf les visages', blur_invert=inverted)

    def test_an_exception_lost_by_the_language_model_is_refused_and_shown(self):
        from wama.anonymizer import tasks
        for model in ('auto', PromptModelTest.LOCATE):
            with self.subTest(model=model), self.assertRaisesRegex(ValueError, 'compris « face ».*rien n.en a été compris'):
                self._kwargs('face', model, said='sauf les visages, floute tout')
        media = Media.objects.filter(user=self.user).latest('pk')
        self.assertRegex(tasks.description_plan(media)[0]['why'], 'rien n.en a été compris')
        self.assertEqual([], tasks.switch_requested_qualification(media))

    def test_the_settings_window_is_told_what_is_spared(self):
        from wama.anonymizer import tasks
        media, _kwargs, _switched = self._kwargs('face except nearest face')
        with mock.patch.object(tasks, 'needs_parallel_detection', return_value=self.COVER), \
                mock.patch.object(tasks, 'check_sam3_installed', return_value=True):
            shown = tasks.description_plan(media)
        self.assertEqual([('face', None), ('face', True)], [(s['concept'], s.get('except')) for s in shown])
        self.assertEqual('sauf nearest face', tasks._said_step(shown[1]))
        for understood, why in (('face except nearest face', None), ('face except face of Paul', 'qui ou quoi'),
                                ('face except face', 'rien ne distingue'), ('everything except face', 'Inverser')):
            media.sam3_prompt_processed = understood
            with self.subTest(understood=understood), \
                    mock.patch.object(tasks, 'needs_parallel_detection', return_value=self.COVER), \
                    mock.patch.object(tasks, 'check_sam3_installed', return_value=True):
                said = [s.get('why') for s in tasks.description_plan(media) if s.get('except')]
                self.assertRegex(str(said[0]), why or '^None$')

    def test_the_blur_says_what_an_exception_did_the_right_way_round(self):
        from wama.anonymizer import tasks
        from wama.common.utils import detections
        media, _kwargs, _switched = self._kwargs('face except red face')
        RED, BLUE = {'color': 'red', 'color_sure': True}, {'color': 'blue', 'color_sure': True}
        for inverted, attrs, level, expected in (
                (False, RED, 'info', 'laissée.s. nette'), (False, {}, 'warning', 'tout est flouté'),
                (True, RED, 'info', 'floutée.s. avec le reste'), (True, BLUE, 'warning', "aucune n'y répond")):
            doc = detections.new_document(media='image', width=300, height=200)
            detections.add(doc, 0, [{**detections.detection(box=[0, 0, 50, 50], label='face'), 'attrs': attrs},
                                    {**detections.detection(box=[100, 0, 150, 50], label='face'),
                                     'attrs': BLUE if inverted else {}}])
            doc['plan'] = [{'concept': 'face', 'by': ['k']}, {'concept': 'face', 'by': ['k'], 'except': True,
                                                              'from': 'face', 'attrs': {'color': 'red'}}]
            doc['qualified'], media.blur_invert, said = ['color'], inverted, []
            frames, _paint, _doc = tasks.blur_selection(media, doc, say=lambda text, level='info': said.append((level, text)))
            with self.subTest(inverted=inverted, attrs=attrs):
                told = [(lv, text) for lv, text in said if 'sauf face (red)' in text]
                self.assertEqual([level], [lv for lv, _text in told])
                self.assertRegex(told[0][1], expected)
                self.assertEqual(1 if attrs == RED else 2, len(frames[0]))

    def test_the_blur_covers_what_a_described_owner_holds_and_says_when_nobody_found_it(self):
        """2026-12-24 (« le visage de la petite fille vêtue de rouge », the five faces of a photo blurred) : the
        owner the model that reads a description found for sure says whose face it is ; found nowhere, every
        face asked about it stays blurred, and the blur SAYS it — the user saw all faces covered without a word.
        What the answer leaves sharp is said too ; and an owner under the blur threshold is still READ : raising
        the threshold must not take away the unsure owner that kept a face blurred (fresh review, same day)."""
        from wama.anonymizer import tasks
        from wama.common.utils import detections
        media, _kwargs, _switched = self._kwargs('face')
        plan = [{'concept': 'face', 'by': ['k'], 'of': {'concept': 'little girl wearing red', 'described': True}},
                {'concept': 'little girl wearing red', 'by': ['s'], 'owner': True}]
        GIRL, OTHER = ([60, 0, 130, 120], 0.83), ([180, 0, 250, 120], 0.45)
        for owners, threshold, left, told, sharp in (([GIRL], 0.25, 1, False, True), ([], 0.25, 2, True, False),
                                                     ([GIRL, OTHER], 0.25, 2, False, False),
                                                     ([GIRL, OTHER], 0.6, 2, False, False)):
            media.detection_threshold = threshold
            doc, said = detections.new_document(media='image', width=300, height=200), []
            detections.add(doc, 0, [detections.detection(box=[80, 20, 110, 50], label='face'),
                                    detections.detection(box=[200, 20, 230, 50], label='face')]
                           + [detections.detection(box=box, label='little girl wearing red', conf=conf)
                              for box, conf in owners])
            doc['plan'], doc['conf_floor'] = plan, 0.05
            frames, _paint, _doc = tasks.blur_selection(
                media, doc, say=lambda text, level='info': said.append((level, text)))
            with self.subTest(owners=owners, threshold=threshold):
                self.assertEqual(left, len(frames.get(0) or []))
                self.assertEqual(told, any(level == 'warning' and 'little girl wearing red' in text
                                           for level, text in said), said)
                self.assertEqual(sharp, any('laissée(s) nette(s)' in text and 'little girl wearing red' in text
                                            for _level, text in said), said)
        # The owner asked for ITSELF too (« her face, and her ») : the same rule plays, so the same things are
        # said — the messages were tied to the owners that are only read (fresh reviewer, 2026-12-24). And a
        # VIDEO she is found on one image out of two : everyone is blurred on the other, and it is SAID.
        media.detection_threshold = 0.25
        asked_too = [plan[0], {'concept': 'little girl wearing red', 'by': ['s']}]
        for kind, images, used, expected in (('image', 1, asked_too, 'laissée(s) nette(s)'),
                                             ('video', 2, plan, 'que sur 1 image(s) sur 2')):
            doc, said = detections.new_document(media=kind, width=300, height=200, fps=25), []
            for i in range(images):
                detections.add(doc, i, [detections.detection(box=[80, 20, 110, 50], label='face', track='a'),
                                        detections.detection(box=[200, 20, 230, 50], label='face', track='b')]
                               + [detections.detection(box=GIRL[0], label='little girl wearing red', conf=0.83)] * (i == 0))
            doc['plan'], doc['conf_floor'] = used, 0.05
            tasks.blur_selection(media, doc, say=lambda text, level='info': said.append((level, text)))
            with self.subTest(kind=kind):
                self.assertTrue(any(expected in text for _level, text in said), said)

    def test_inverted_the_blur_says_what_it_blurred_for_lack_of_proof(self):
        from wama.anonymizer import tasks
        from wama.common.utils import detections
        for plan, span, colours, attrs, said_like, left in (
                ([{'concept': 'face', 'attrs': {'color': 'red'}}], {}, [], {'color': 'red', 'color_sure': True}, 'sans preuve', 1),
                ([{'concept': 'face', 'attrs': {'color': 'red'}}], {}, [], {}, 'sans preuve', 0),
                ([{'concept': 'face'}], {'low': 0.5, 'high': 10}, [], {}, 'plage de profondeur illisible', 0),
                ([{'concept': 'face'}], {}, ['red'], {'color': 'blue', 'color_sure': True}, 'flouté avec le reste — red', 1),
                ([{'concept': 'face'}], {}, [], {}, None, 2)):
            media, _kwargs, _switched = self._kwargs('face', blur_invert=True)
            media.blur_depth_span, media.blur_skip_colors = span, colours
            doc, said = detections.new_document(media='image', width=300, height=200), []
            detections.add(doc, 0, [{**detections.detection(box=[0, 0, 50, 50], label='face'), 'attrs': attrs},
                                    detections.detection(box=[100, 0, 150, 50], label='face')])
            doc['plan'], doc['qualified'], doc['conf_floor'] = plan, ['color'], 0.05
            frames, _paint, _doc = tasks.blur_selection(media, doc, say=lambda text, level='info': said.append(text))
            with self.subTest(plan=plan, span=span, colours=colours, attrs=attrs):
                self.assertEqual(left, len(frames.get(0) or []))
                self.assertTrue(any(said_like in text for text in said) if said_like else not said, said)
        # What is unticked is covered again over what stays sharp ; a zone set by hand is said ; a rank is judged among
        # all that was seen : the second does not stay sharp because the nearest is under the threshold.
        media, _kwargs, _switched = self._kwargs('person', blur_invert=True)
        media.blur_skip_labels, said = ['face'], []
        doc = detections.new_document(media='image', width=300, height=200)
        detections.add(doc, 0, [detections.detection(box=[0, 0, 50, 100], label='person'),
                                detections.detection(box=[10, 5, 30, 25], label='face')])
        media.detection_corrections = {'added': [{'i': 0, 'box': [200, 0, 250, 90], 'label': 'person'}]}
        frames, _paint, _doc = tasks.blur_selection(media, doc, say=lambda text, level='info': said.append(text))
        self.assertEqual([('person', None), ('person', None), ('face', 'around')],
                         [(d['label'], d.get('left_out')) for d in frames[0]])
        self.assertTrue(any('1 zone(s) posée(s) à la main' in text for text in said), said)
        # …near the threshold only : neither the noise of the floor nor a piece of a sure person takes the rank.
        low = tasks.blur_thresholds(media)[0]
        away, piece = [0, 0, 50, 100], [210, 10, 240, 50]
        for box, conf, left in ((away, low * 0.8, 0), (away, 0.9, 1), (away, low * 0.3, 200), (piece, low * 0.8, 200)):
            media, _kwargs, _switched = self._kwargs('nearest person', blur_invert=True)
            doc, said = detections.new_document(media='image', width=300, height=200), []
            detections.add(doc, 0, [{**detections.detection(box=box, label='person', conf=conf), 'attrs': {'depth': 2.0}},
                                    {**detections.detection(box=[200, 0, 250, 90], label='person'), 'attrs': {'depth': 9.0}}])
            doc.update(plan=[{'concept': 'person', 'by': ['k'], 'rank': 'nearest'}], conf_floor=0.05,
                       qualified=['depth'], depth_metric=True)
            with self.subTest(box=box, conf=conf):
                frames, _paint, _doc = tasks.blur_selection(media, doc, say=lambda text, level='info': said.append(text))
                self.assertEqual([] if not left else [left if left > 1 else 0],
                                 [d['box'][0] for d in frames.get(0) or [] if not d.get('left_out')])
                self.assertEqual(not left, any('le premier du rang demandé est sous le seuil' in text for text in said), said)
        # « Sauf les enfants » : a « child » below the threshold is still read as one, under the inversion only.
        for inverted, left in ((True, 0), (False, 1)):
            media, _kwargs, _switched = self._kwargs('person', blur_invert=inverted)
            doc = detections.new_document(media='image', width=300, height=200)
            detections.add(doc, 0, [detections.detection(box=[0, 0, 50, 100], label='person'),
                                    detections.detection(box=[0, 0, 50, 98], label='child', conf=0.1)])
            doc['plan'], doc['conf_floor'] = [{'concept': 'person', 'by': ['k']}, {
                'concept': 'child', 'by': ['k'], 'except': True, 'from': 'person'}], 0.05
            with self.subTest(inverted=inverted):
                self.assertEqual(left, len(tasks.blur_selection(media, doc)[0].get(0) or []))


class OfferedClassesTest(SimpleTestCase):
    """2026-11-24 (A.1) — the classes the edit page offers for an added zone : the ASKED ones in the
    classes mode only (in the description mode « face » came from the list's default), then the
    FOUND ones, all under their common name (`License_Plate` and `license plate` were two offers)."""

    def test_asked_then_found_under_one_name_and_nothing_asked_in_the_prompt_mode(self):
        from types import SimpleNamespace
        from wama.anonymizer import surfaces
        found = ['license plate', 'face', 'logo']      # `detections.labels` : common names already
        with mock.patch.object(surfaces, '_found_labels', return_value=['logo']):
            by_classes = surfaces._offered_classes(SimpleNamespace(
                target_mode='classes', classes2blur=['face', 'License_Plate', 'false']))
        with mock.patch.object(surfaces, '_found_labels', return_value=found):
            by_prompt = surfaces._offered_classes(SimpleNamespace(
                target_mode='description', classes2blur=['face']))
        self.assertEqual(['face', 'license plate', 'logo'], by_classes,
                         'asked under their common name, then found ; a saved « false » dropped')
        self.assertEqual(found, by_prompt, 'the default classes of the list are not asked')


class ModelKeysMigrationTest(SimpleTestCase):
    """`0036_model_to_use_catalog_keys`: PURE prefixing, `default` (which never designated a
    model) becomes « auto », a path of before is left for the reader."""

    def _run(self, name, rows):
        import importlib
        from wama.common.tests.helpers import run_data_migration
        module = importlib.import_module('wama.anonymizer.migrations.0036_model_to_use_catalog_keys')
        return run_data_migration(getattr(module, name), 'model_to_use', rows)

    def test_forward(self):
        self.assertEqual(
            {1: YOLO_KEY, 2: 'auto', 3: 'auto', 4: 'anonymizer:sam3', 5: 'detect/faces/x.pt', 6: None},
            self._run('to_catalog_keys', {1: 'yolo:yolo11n.pt', 2: 'auto', 3: 'default',
                                          4: 'anonymizer:sam3', 5: 'detect/faces/x.pt', 6: None}))

    def test_backward_strips_only_its_own_prefix(self):
        self.assertEqual({1: 'yolo:yolo11n.pt', 2: OTHER_SOURCE_KEY, 3: 'auto'},
                         self._run('to_bare_ids', {1: YOLO_KEY, 2: OTHER_SOURCE_KEY, 3: 'auto'}))


class NothingIsFetchedBesideTheRouteTest(TestCase):
    """2026-11-06 : the anonymizer fetched official YOLO weights itself — at a page opening (the
    class choices loaded `yolov8n.pt`) and at first use (`get_model_path`) — by a fixed address,
    without a fingerprint. The class choices are read in the catalogue; the designated model is
    installed by the route BEFORE it is read; a path is resolved, never downloaded."""

    def setUp(self):
        _catalogue_rows()
        self.user = User.objects.create_user('anon_route', password='x')

    def test_the_class_choices_are_read_in_the_catalogue_without_loading_a_model(self):
        from wama.anonymizer.utils.yolo_utils import get_all_class_choices
        from wama.model_manager.models import AIModel
        AIModel.objects.update_or_create(model_key='anonymizer:yolo:yolov8n.pt', defaults=dict(
            name='yolov8n.pt', model_type='vision', source='anonymizer', is_downloaded=False,
            capabilities={'task': 'detect', 'classes': ['person', 'car']}))
        self.assertEqual([('face', 'Face'), ('plate', 'Plate'), ('Person', 'Person'),
                          ('Car', 'Car')], get_all_class_choices())

    def test_the_offered_classes_are_grouped_named_and_understood_by_either_name(self):
        """2026-12-03 : one source for the panel, the ⚙ and the Studio ; a tool that writes « voiture »
        or « CAR » means `Car` ; a name nothing knows stays — the launch says no model detects it."""
        import json

        from django.test import RequestFactory

        from wama.anonymizer.params import clean_classes
        from wama.anonymizer.views import api_class_choices
        from wama.model_manager.models import AIModel
        AIModel.objects.update_or_create(model_key='anonymizer:yolo:yolov8n.pt', defaults=dict(
            name='yolov8n.pt', model_type='vision', source='anonymizer', is_downloaded=False,
            capabilities={'task': 'detect', 'classes': ['person', 'car', 'oven', 'sink', 'widget']}))
        personal, common = json.loads(api_class_choices(RequestFactory().get('/')).content)['groups']
        self.assertEqual([['face', 'Visage'], ['plate', 'Plaque d’immatriculation']], personal['options'])
        self.assertEqual([['Sink', 'Évier'], ['Oven', 'Four'], ['Person', 'Personne'],
                          ['Car', 'Voiture'], ['Widget', 'Widget']], common['options'])
        self.assertEqual(['Car', 'plate', 'face', 'Person', 'glasses'],
                         clean_classes(['voiture', 'CAR', 'License_Plate', 'Visage', 'person', 'false',
                                        'glasses']))
        self.assertEqual([], clean_classes('not a list'))

    def test_the_designated_model_is_installed_before_it_is_read(self):
        from wama.anonymizer import tasks
        from wama.model_manager.models import AIModel
        AIModel.objects.filter(model_key=YOLO_KEY).update(
            capabilities={'task': 'detect', 'classes': ['face'], 'inputs_required': ['work_file']})
        order = []
        media = Media.objects.create(user=self.user, file='anonymizer/x/input/sample.png',
                                     model_to_use=YOLO_KEY, classes2blur=['face'],
                                     target_mode='classes')
        with mock.patch('wama.common.backends.manager.backend_for_key', return_value=object), \
                mock.patch('wama.anonymizer.utils.yolo_utils.model_path_for',
                           side_effect=lambda value: order.append('path') or '/w/yolo11n.pt'), \
                mock.patch.object(tasks, '_console'):
            kwargs, _used = tasks._detection_kwargs(
                media, self.user, ensure_model=lambda key: order.append(('route', key)))
        self.assertEqual([('route', YOLO_KEY), 'path'], order)
        self.assertEqual('/w/yolo11n.pt', kwargs['model_path'], 'the designated model runs')

    def test_a_missing_weight_resolves_to_a_path_and_downloads_nothing(self):
        import tempfile

        from wama.anonymizer.utils import yolo_utils
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(yolo_utils, 'MODELS_ROOT', tmp), \
                mock.patch('requests.get', side_effect=AssertionError('a download')):
            self.assertTrue(yolo_utils.get_model_path('yolo11n.pt').startswith(tmp))
            self.assertTrue(yolo_utils.get_model_path('detect/yolo11n.pt').startswith(tmp))
