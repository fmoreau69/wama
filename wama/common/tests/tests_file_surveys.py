"""The BACKGROUND SURVEYS of a file (`file_surveys`, 2026-12-24) — whatever a world registers.

  * the cycle is the one of every derived fact : one task per version of the file, a failure is said ;
  * the arrival of a file on a card queues them, by the common receiver ;
  * what the file's window and the card show is the LINE — never the attributes.
"""
import inspect
import os
import tempfile
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from wama.common.catalog.function_catalog import resolve_impl
from wama.common.utils import file_surveys as fs
from wama.common.utils.video_compat import original_of_copy

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                      'LOCATION': 'file-surveys-tests'}}
TASK = 'wama.common.tasks.make_file_survey_task.delay'


def witness_measure(path):
    with open(path, 'rb') as source:
        content = source.read()
    if not content:
        raise RuntimeError('unreadable')
    return {'bytes': len(content), 'secret': 'P01', **({'raw': content} if content == b'BLOB' else {})}


def witness_line(data):
    return f"witness • {data['bytes']} bytes"


def _witness(**changed):
    return fs.Survey(**{'key': 'witness', 'label': 'Witness', 'natures': ('dataset',),
                        'measure': f'{__name__}:witness_measure', 'line': f'{__name__}:witness_line',
                        **changed})


class EveryRegisteredSurveyTest(SimpleTestCase):

    def test_the_worlds_register_surveys_whose_functions_exist(self):
        self.assertTrue(fs.surveys(), 'no world registers a survey')
        for key, survey in fs.surveys().items():
            with self.subTest(survey=key):
                self.assertEqual(key, survey.key)
                # The sweep and the integrity audit know whose survey it is.
                self.assertEqual('users/7/a/b.trip',
                                 original_of_copy(survey.derived.rel('users/7/a/b.trip')))
                for named in (survey.measure, survey.line):
                    self.assertEqual(1, len(inspect.signature(resolve_impl(named)).parameters))

    def test_an_incoherent_statement_is_refused_when_registered(self):
        for changed in ({'natures': ()}, {'natures': ('smell',)}, {'measure': 'nowhere'},
                        {'line': 'nowhere'}, {'key': 'two words'}):
            with self.subTest(**changed), self.assertRaises(ValueError):
                fs.register_survey(_witness(**changed))
        self.assertNotIn('witness', fs.surveys())


@override_settings(CACHES=LOCMEM)
class SurveyCycleTest(TestCase):

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        settings = override_settings(MEDIA_ROOT=folder.name)
        settings.enable()
        self.addCleanup(settings.disable)
        registry = mock.patch.dict(fs._SURVEYS, clear=True)
        registry.start()
        self.addCleanup(registry.stop)
        fs.register_survey(_witness())
        self.user = get_user_model().objects.create_user('surveyor', password='x', is_superuser=True)
        self.rel = f'users/{self.user.pk}/temp/base.trip'
        self.path = os.path.join(folder.name, self.rel)
        os.makedirs(os.path.dirname(self.path))
        self._write(b'content')

    def _write(self, content):
        with open(self.path, 'wb') as out:
            out.write(content)

    def _asked(self, call, *args, **kwargs):
        with mock.patch(TASK) as task, self.captureOnCommitCallbacks(execute=True):
            answer = call(*args, **kwargs)
        return answer, [c.args for c in task.call_args_list]

    def test_a_version_of_a_file_is_queued_once_then_read(self):
        self.assertEqual((['witness'], [(self.rel, 'witness')]), self._asked(fs.schedule_on_arrival, self.rel))
        self.assertEqual(([], []), self._asked(fs.schedule_on_arrival, self.rel))
        self.assertEqual('contenu en cours de relevé', self._asked(fs.survey_line, self.rel)[0])
        self.assertTrue(fs.make_survey(self.rel, 'witness'))
        self.assertEqual(('witness • 7 bytes', []), self._asked(fs.survey_line, self.rel))
        self.assertEqual(([], []), self._asked(fs.schedule_on_arrival, self.rel))
        with mock.patch(f'{__name__}.witness_measure', side_effect=AssertionError('measured again')):
            self.assertTrue(fs.make_survey(self.rel, 'witness'))

    def test_a_survey_of_another_form_is_made_again(self):
        fs.make_survey(self.rel, 'witness')
        fs.register_survey(_witness(version=2))
        state, tasks = self._asked(fs.survey_states, self.rel)
        self.assertEqual(('pending', 1), (state['witness']['status'], len(tasks)))
        self.assertTrue(fs.make_survey(self.rel, 'witness'))
        self.assertEqual('ready', fs.survey_states(self.rel)['witness']['status'])

    def test_a_failure_is_said_even_when_the_measure_cannot_be_written(self):
        for content in (b'', b'BLOB'):
            with self.subTest(content=content):
                self._write(content)
                self.assertFalse(fs.make_survey(self.rel, 'witness'))
                self.assertEqual('failed', fs.survey_states(self.rel)['witness']['status'])
                # Reading it says so, every time : a retry at each reading only ever showed « en cours ».
                for _ in range(2):
                    self.assertEqual(('contenu illisible', []), self._asked(fs.survey_line, self.rel))

    def test_a_file_no_world_surveys_says_nothing_and_an_unknown_survey_raises(self):
        self.assertEqual(('', []), self._asked(fs.survey_line, f'users/{self.user.pk}/temp/song.wav'))
        self.assertEqual({}, fs.survey_states('../outside.trip'))
        with self.assertRaises(ValueError):
            fs.make_survey(self.rel, 'unknown')

    def test_a_card_that_receives_the_file_queues_its_survey(self):
        from wama.common.utils import video_compat as vc
        from wama.media_library.models import UserAsset
        field = next(f for f in vc._FILE_FIELDS[UserAsset])
        card = UserAsset(user=self.user)
        setattr(card, field.name, self.rel)
        _, tasks = self._asked(vc._on_saved, UserAsset, card, True)
        self.assertEqual([(self.rel, 'witness')], tasks)

    def test_the_file_window_and_the_assistant_get_the_line_and_no_attribute(self):
        from wama import tool_api
        fs.make_survey(self.rel, 'witness')
        self.client.force_login(self.user)
        answer = self.client.get(reverse('filemanager:api_info'), {'path': self.rel})
        self.assertEqual('witness • 7 bytes', answer.json()['media']['properties'])
        told = tool_api.inspect_user_file(self.user, self.rel)
        self.assertEqual('witness • 7 bytes', told['media']['properties'])
        self.assertNotIn('P01', str(told) + answer.content.decode())
