"""The DRAW SNAPSHOT (`services/draw_snapshot.py`, 2026-12-16) — Fabien: « il faut bien mesurer
les tirages automatiques pour être sûr qu'on n'introduit pas de régression ».

What the instrument must hold to be trusted as the before/after of an adjustment:
  1. the MACHINE is an input it sets: the free VRAM of the moment never decides a photo;
  2. a change of note shows up as the NAMED draws that change, and nothing else;
  3. it draws through the real entry points (`resolve_model_choice`) — what a launch picks, minus
     the limits its module docstring lists (silent selects, element-dependent refinements).
"""
from unittest import mock

from django.test import TestCase

from wama.model_manager.models import AIModel
from wama.model_manager.services import draw_snapshot, model_selector


def _tts(key, vram_gb, quality):
    return AIModel.objects.create(
        model_key=f'synthesizer:{key}', name=key, model_type='speech', source='synthesizer',
        vram_gb=vram_gb, quality_index=quality, is_available=True, is_downloaded=True,
        capabilities={'task': 'text-to-speech', 'modalities': ['audio']})


class DrawSnapshotTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.light = _tts('light', 1.0, 10.0)
        cls.heavy = _tts('heavy', 10.0, 90.0)

    def _take(self, states=('rest', 'busy')):
        return draw_snapshot.take(accounts=[None], families=['task'], states=list(states))

    @staticmethod
    def _chosen(shot, state, cursor):
        return shot['draws'][f'task|text-to-speech|system|{state}|{cursor}']['chosen']

    def test_the_machine_of_the_moment_does_not_decide_the_photo(self):
        """The card is nearly full right now (1 GB free), and the light model is LOADED right now
        (`is_loaded`, which Ollama keeps): the photo at rest still has 24 GB and nothing resident —
        a loaded model would otherwise win below the offload threshold and hide a note."""
        AIModel.objects.filter(pk=self.light.pk).update(is_loaded=True)
        with mock.patch.object(model_selector, 'get_free_vram_gb', return_value=1.0):
            shot = self._take()
        self.assertEqual('synthesizer:heavy', self._chosen(shot, 'rest', 50))
        # Busy card (6 GB free, 2 GB once the activation margin is kept): the heavy one no longer
        # fits — until the cursor passes the threshold where quality pays for the offload.
        self.assertEqual('synthesizer:light', self._chosen(shot, 'busy', 50))
        self.assertEqual('synthesizer:heavy', self._chosen(shot, 'busy', 100))
        self.assertEqual('synthesizer:light', self._chosen(shot, 'rest', 0))

    def test_the_card_and_the_model_the_assistant_kept_are_set_too(self):
        """2026-12-24 (question de Fabien sur l'assistant) : ce que la carte peut libérer à l'instant
        et le modèle que l'assistant garde décidaient de son lot — le tour d'un compte réel tirait
        qwen3.8 ou non d'une photo à l'autre. Dans la photo, la carte est celle déclarée et rien
        n'est gardé."""
        from wama.common.services import assistant_engine, resource_governor, source_quota
        with mock.patch.object(resource_governor, 'card_ceiling_gb', return_value=2.0), \
                mock.patch.object(resource_governor, 'total_vram_gb', return_value=8.0), \
                mock.patch.object(assistant_engine, 'kept_turn_model', return_value='ollama:x'), \
                mock.patch.object(source_quota, 'unavailable_keys',
                                  return_value={'ollama:x': 'silence'}):
            with draw_snapshot.machine_at(draw_snapshot.MACHINE_STATES['rest']):
                self.assertTrue(resource_governor.fits_alone(draw_snapshot.CARD_CEILING_GB))
                self.assertFalse(resource_governor.fits_alone(draw_snapshot.CARD_CEILING_GB + 1))
                self.assertEqual('', assistant_engine.kept_turn_model('any'))
                self.assertEqual({}, source_quota.unavailable_keys(['ollama:x'], lambda s: s))

    def test_a_note_that_changes_names_the_draws_that_follow_it(self):
        before = self._take(states=('rest',))
        self.assertEqual(0, len(draw_snapshot.compare(before, self._take(states=('rest',)))
                               ['changed']), 'two photos of an unchanged WAMA differ')
        AIModel.objects.filter(pk=self.light.pk).update(quality_index=95.0)
        diff = draw_snapshot.compare(before, self._take(states=('rest',)))
        changed = {label: (old['chosen'], new['chosen']) for label, old, new in diff['changed']}
        self.assertEqual(('synthesizer:heavy', 'synthesizer:light'),
                         changed.get('task|text-to-speech|system|rest|50'))
        self.assertNotIn('task|text-to-speech|system|rest|0', changed,
                         'the light one was already drawn at 0: nothing to report there')
        self.assertEqual(len(before['draws']), diff['unchanged'] + len(diff['changed']))

    def test_every_app_select_of_a_schema_is_drawn(self):
        """The app family reads the selects the schemas declare — one draw at least per app that
        declares one, through `resolve_model_choice`."""
        from wama.common.utils.auto_model import catalog_fields
        from wama.common.app_registry import APP_CATALOG
        from wama.common.sandbox import declaring_app
        expected = {app for app in APP_CATALOG
                    if declaring_app(app) == app and catalog_fields(app)}
        drawn = {d.name.split('.')[0] for d in draw_snapshot.all_draws(['app'])}
        self.assertTrue(expected, 'no app declares a model select: the guard would see nothing')
        self.assertEqual(set(), expected - drawn)

    def test_the_common_translator_is_photographed_through_its_own_draw(self):
        """2026-12-20 (Fabien : « ajoute le traducteur à la photo des tirages ») : the model the
        common translator takes for an account (`translator.drawn_translator`) is a draw of its own —
        neither `task|translation` nor the Translator's select. For an account, the draw of the task,
        read once (no cursor) ; without an account (the SYSTEM), the same draw since 2026-12-24 (Fabien :
        « ILaaS pour une utilisation par le système », `43aa2432b`) — it was the local translator
        without any draw, and this test kept saying so until 2026-12-25."""
        from django.contrib.auth import get_user_model
        from wama.common.utils import translator
        from wama.model_manager.models import default_inputs_for
        AIModel.objects.create(
            model_key='ollama:translator-test:1b', name='translator-test', model_type='nlp',
            source='ollama', vram_gb=1.0, is_available=True, is_downloaded=True,
            capabilities={**default_inputs_for('translation'), 'task': 'translation'})
        user = get_user_model().objects.create_user('snapshot_translator')
        with mock.patch.object(translator, 'drawn_translator',
                               wraps=translator.drawn_translator) as entry:
            shot = draw_snapshot.take(accounts=[None, user], families=['service'], states=['rest'])
        self.assertEqual({'service|translator|system|rest|-', 'service|translator|snapshot_translator|rest|-'},
                         set(shot['draws']))
        self.assertEqual('ollama:translator-test:1b',
                         shot['draws']['service|translator|system|rest|-']['chosen'])
        drawn = shot['draws']['service|translator|snapshot_translator|rest|-']
        self.assertEqual('ollama:translator-test:1b', drawn['chosen'], drawn)
        self.assertTrue(drawn['stage'], 'the report of the draw reaches the photo')
        self.assertEqual(2, entry.call_count, 'drawn through the entry point the service uses')
        # Revérification du 2026-12-20 : a draw that raises under the brick's fallback is noted with
        # its error — it looked like a chosen local translator.
        with mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                        side_effect=RuntimeError('catalogue unreadable')):
            shot = draw_snapshot.take(accounts=[user], families=['service'], states=['rest'])
        broken = shot['draws']['service|translator|snapshot_translator|rest|-']
        self.assertEqual((translator.LOCAL_MODEL, 'RuntimeError: catalogue unreadable'),
                         (broken['chosen'], broken.get('error')))
