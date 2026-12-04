"""
Le moteur TTS d'un travail se stocke en CLÉ DE CATALOGUE (2026-09-29, demande de Fabien).

Le défaut vivait en littéral dans ~12 sites, la plupart au nom court `coqui-xtts` : toléré par la
résolution du moteur, mais la clé stockée n'était plus celle du catalogue. Une constante
(`DEFAULT_TTS_MODEL`) et une normalisation à l'ENTRÉE (`tts_catalog_key`) la tiennent.
"""
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase

from wama.common.tts.constants import DEFAULT_TTS_MODEL, tts_catalog_key


class TtsCatalogKeyTest(SimpleTestCase):

    def test_a_short_engine_name_becomes_its_catalog_key(self):
        self.assertEqual(tts_catalog_key('coqui-xtts'), 'synthesizer:coqui-xtts')
        self.assertEqual(tts_catalog_key(' kokoro '), 'synthesizer:kokoro')

    def test_counter_proof_a_catalog_key_and_auto_are_kept(self):
        self.assertEqual(tts_catalog_key('synthesizer:bark'), 'synthesizer:bark')
        self.assertEqual(tts_catalog_key('auto'), 'auto')
        self.assertEqual(tts_catalog_key(''), '')
        self.assertEqual(tts_catalog_key(None), '')

    def test_both_job_models_default_to_the_constant(self):
        from wama.avatarizer.models import AvatarJob
        from wama.synthesizer.models import VoiceSynthesis
        for model in (VoiceSynthesis, AvatarJob):
            self.assertEqual(model._meta.get_field('tts_model').get_default(), DEFAULT_TTS_MODEL)

    def test_the_default_is_an_engine_the_service_runs(self):
        from wama.synthesizer.backends import engine_for_model
        self.assertEqual(engine_for_model(DEFAULT_TTS_MODEL), 'coqui')

    def test_an_avatarizer_batch_line_stores_the_catalog_key(self):
        from wama.avatarizer.views import _unified_item_to_avatar_row as row
        line = {'reference': 'a.png', 'prompt': 'Bonjour'}
        self.assertEqual(row({**line, 'options': {'tts': 'coqui-xtts'}})['given']['tts_model'],
                         'synthesizer:coqui-xtts')
        # A line that names no engine says nothing: the job is born by the common cascade (the
        # author's remembered engine, then the schema default) — `tests_birth_settings`.
        self.assertEqual({}, row({**line, 'options': {}})['given'])


class AssistantToolStoresTheCatalogKeyTest(TestCase):
    """La voie de l'ASSISTANT : un modèle cité par son nom court est stocké en clé de catalogue."""

    def test_the_tool_normalises_a_short_name(self):
        """The tool is the creator DERIVED from the card (2026-11-26) : the short name becomes the
        catalogue key, then the model is judged on the catalogue — one line of it here."""
        from wama.model_manager.models import AIModel
        from wama.synthesizer.models import VoiceSynthesis
        from wama.tool_api import TOOL_REGISTRY
        AIModel.objects.update_or_create(model_key='synthesizer:coqui-xtts', defaults=dict(
            name='XTTS v2', model_type='speech', source='synthesizer', is_available=True,
            is_downloaded=True, capabilities={'task': 'text-to-speech'}))
        user = User.objects.create_superuser('tts_key_user', password='x')
        # The text to say is the CONTENT port (`work_text`, the synthesizer's catalogue since
        # 2026-11-26) : the argument is named after it, like every port of the card.
        result = TOOL_REGISTRY['add_to_synthesizer'](user, work_text='Bonjour à tous.',
                                                     tts_model='coqui-xtts')
        self.assertNotIn('error', result, result)
        synthesis = VoiceSynthesis.objects.get(pk=result['item_id'])
        try:
            self.assertEqual(synthesis.tts_model, 'synthesizer:coqui-xtts')
        finally:
            synthesis.text_file.delete(save=False)


class TheEngineSelectReadsTheCatalogueTest(TestCase):
    """Le select des moteurs TTS (synthesizer, avatarizer) est pré-rendu par LA lecture commune
    d'un select de catalogue (`param_schema.catalog_options`, 2026-10-07) : son domaine est la
    TÂCHE, donc un moteur installé hors de la source `synthesizer` y figure — et son libellé
    suit. Sans ce test, neutraliser la brique laissait ce consommateur vert (contre-épreuve)."""

    def test_an_engine_installed_from_the_model_manager_is_listed_and_labelled(self):
        from wama.common.tts.ui_meta import TTS_TASK, tts_engine_choices, tts_engine_label
        from wama.model_manager.models import AIModel
        key = 'huggingface:org/tts-installed-elsewhere'
        AIModel.objects.create(model_key=key, name='tts-installed-elsewhere', model_type='speech',
                               source='huggingface', is_downloaded=True,
                               capabilities={'task': TTS_TASK})
        self.assertIn(key, dict(tts_engine_choices()))
        self.assertNotEqual(key, tts_engine_label(key), 'the label comes from the catalogue')

    def test_counter_proof_another_task_stays_out(self):
        # A voice engine is present: with NOTHING matching the task, `get_registry_models`
        # serves the whole category on purpose (degrade precision, never availability).
        from wama.common.tts.ui_meta import TTS_TASK, tts_engine_choices
        from wama.model_manager.models import AIModel
        key = 'huggingface:org/not-a-voice'
        AIModel.objects.create(model_key='huggingface:org/a-voice', name='a-voice',
                               model_type='speech', source='huggingface', is_downloaded=True,
                               capabilities={'task': TTS_TASK})
        AIModel.objects.create(model_key=key, name='not-a-voice', model_type='speech',
                               source='huggingface', is_downloaded=True,
                               capabilities={'task': 'automatic-speech-recognition'})
        self.assertNotIn(key, dict(tts_engine_choices()))


class NoSecondDefaultInTheScriptTest(SimpleTestCase):
    """Le JS du synthesizer ne redéclare plus le défaut : vide → `DEFAULT_TTS_MODEL` côté serveur."""

    def test_the_served_script_parses_and_names_no_engine_by_default(self):
        from pathlib import Path

        from django.conf import settings
        for base in ('wama/synthesizer/static', 'staticfiles'):
            src = (Path(settings.BASE_DIR) / base / 'synthesizer/js/index.js').read_text(encoding='utf-8')
            self.assertNotIn("v('tts_model', 'coqui-xtts')", src, base)
            try:
                from py_mini_racer import MiniRacer
            except ImportError:
                continue
            MiniRacer().eval('(function(){' + src + '\n})')     # parse sans exécuter



class EmptyPostedModelTest(TestCase):
    """Le JS poste `tts_model=''` quand le select manque : la vue doit prendre le défaut, jamais
    stocker une chaîne vide (sans `or DEFAULT_TTS_MODEL`, `tts_catalog_key('')` rendrait '')."""

    def test_upload_text_with_an_empty_model_stores_the_default(self):
        from django.contrib.auth.models import Group
        from django.urls import reverse

        from wama.accounts.permissions import DEFAULT_APP_ACCESS, GROUP_PREFIX
        from wama.synthesizer.models import VoiceSynthesis
        user = User.objects.create_user('tts_empty_model', password='x')
        for role in (DEFAULT_APP_ACCESS.get('synthesizer') or {}).get('roles', []):
            user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
        self.client.force_login(user)
        res = self.client.post(reverse('synthesizer:upload'),
                               {'work_text': 'Bonjour à tous.', 'tts_model': ''})
        self.assertEqual(res.status_code, 200, res.content[:300])
        synthesis = VoiceSynthesis.objects.filter(user=user).latest('pk')
        try:
            self.assertEqual(synthesis.tts_model, DEFAULT_TTS_MODEL)
        finally:
            synthesis.text_file.delete(save=False)
