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
