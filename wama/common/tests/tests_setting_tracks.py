"""
Les RÉGLAGES DANS LE TEMPS (2026-12-06, `ROUTE §10.7.15` ①) : la brique pure des images clés
(`common/utils/setting_tracks.py`) et son jumeau navigateur, les deux moitiés de la déclaration
(`Param.over_time`, `ProcessSpec.over_time`) lues sur TOUTES les apps, la table des pistes et sa vie
avec la card (photo, duplication, retrait, orphelins), la route commune et les outils de l'assistant.
Aucun module existant ne gardait ce contrat : il naît ici.
"""
import json
import types
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from wama.common.utils import setting_tracks as S

JS = Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / 'common' / 'js' / 'wama-setting-track.js'
SERVED = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'wama-setting-track.js'


def _keys(*rows):
    return S.normalize_keys([dict(zip(('time', 'value', 'shape'), row)) for row in rows])


class KeyframeShapesTest(SimpleTestCase):
    """Les formes du passage — celles de l'audiovisuel et du graphisme (After Effects, Blender,
    REAPER, CSS) — et ce qu'elles rendent entre deux images clés."""

    def test_hold_keeps_the_value_until_the_next_keyframe(self):
        keys = _keys((1, 10, 'hold'), (3, 30, 'hold'))
        self.assertEqual([5, 10, 10, 30, 30],
                         [S.value_at(keys, t, base=5) for t in (0.5, 1, 2.999, 3, 9)])

    def test_linear_moves_at_constant_speed(self):
        keys = _keys((0, 0, 'linear'), (4, 40, 'hold'))
        self.assertEqual([10.0, 20.0, 30.0], [S.value_at(keys, t) for t in (1, 2, 3)])

    def test_the_named_easings_are_the_css_cubic_bezier_curves(self):
        # css-easing-1 : ease-in-out est symétrique (moitié du temps = moitié du chemin) ; ease-in
        # part lentement, ease-out arrive lentement.
        def at(shape, u):
            return S.value_at(_keys((0, 0, shape), (1, 100, 'hold')), u)
        self.assertAlmostEqual(50.0, at('ease_in_out', 0.5), places=6)
        self.assertLess(at('ease_in', 0.25), 25)
        self.assertGreater(at('ease_out', 0.25), 25)
        self.assertEqual(S.EASING_HANDLES['ease'], (0.25, 0.1, 0.25, 1.0))

    def test_free_bezier_handles_may_overshoot_in_value_never_in_time(self):
        keys = S.normalize_keys([{'time': 0, 'value': 0, 'shape': 'bezier',
                                  'handles': [0.3, 0, 0.3, 1.6]}, {'time': 1, 'value': 10}])
        self.assertGreater(max(S.value_at(keys, n / 100) for n in range(100)), 10)
        with self.assertRaisesMessage(ValueError, 'temps du passage'):
            S.normalize_keys([{'time': 0, 'value': 0, 'shape': 'bezier',
                               'handles': [1.2, 0, 0.3, 1]}])

    def test_smooth_passes_through_its_keyframes_without_overshoot(self):
        # La « Auto Clamped » de Blender : à un sommet, la courbe ne dépasse pas la valeur posée.
        keys = _keys((0, 0, 'smooth'), (1, 10, 'smooth'), (2, 10, 'smooth'), (3, 0, 'smooth'))
        values = [S.value_at(keys, n / 50) for n in range(151)]
        self.assertLessEqual(max(values), 10 + 1e-9)
        self.assertEqual(10.0, S.value_at(keys, 1.5))
        self.assertAlmostEqual(10.0, S.value_at(keys, 1), places=9)

    def test_an_interval_blends_member_by_member_and_a_choice_is_held(self):
        keys = S.normalize_keys([
            {'time': 0, 'value': {'low': 0, 'high': 10, 'outside': True}, 'shape': 'linear'},
            {'time': 2, 'value': {'low': 4, 'high': 2, 'outside': False}},
        ])
        self.assertEqual({'low': 2.0, 'high': 6.0, 'outside': True}, S.value_at(keys, 1))
        choice = _keys((0, 'blur', 'linear'), (2, 'pixelate', 'hold'))
        self.assertEqual('blur', S.value_at(choice, 1))

    def test_slices_cut_a_progressive_passage_and_keep_a_held_one_whole(self):
        keys = _keys((1, 10, 'hold'), (2, 20, 'linear'), (3, 30, 'hold'))
        out = S.slices(keys, 0, 4, base=0, step=0.5)
        self.assertEqual([[0, 1, 0], [1, 2, 10]], out[:2])
        self.assertEqual([[2, 2.5, 22.5], [2.5, 3, 27.5], [3, 4, 30]], out[2:])
        self.assertEqual([], S.slices(keys, 2, 2))

    def test_a_track_is_kept_sorted_and_whole_and_said_when_unreadable(self):
        kept = S.normalize_keys([{'time': 2, 'value': 1, 'extra': 'x'}, {'time': 1, 'value': 0}])
        self.assertEqual([1.0, 2.0], [k['time'] for k in kept])
        self.assertEqual({'time', 'value', 'shape', 'origin'}, set(kept[1]))
        self.assertEqual(('hold', 'manual'), (kept[0]['shape'], kept[0]['origin']))
        for wrong, said in (([{'time': -1, 'value': 1}], 'positif'),
                            ([{'time': 1}], 'sans valeur'),
                            ([{'time': 1, 'value': 1, 'shape': 'wobble'}], 'inconnue'),
                            ([{'time': 1, 'value': 1, 'origin': 'guess'}], 'inconnue'),
                            ([{'time': 1, 'value': 1}, {'time': 1, 'value': 2}], 'même instant')):
            with self.subTest(said=said), self.assertRaisesMessage(ValueError, said):
                S.normalize_keys(wrong)

    def test_an_automatic_track_is_rewritten_under_the_hand_placed_keyframes(self):
        keys = S.normalize_keys([{'time': 1, 'value': 5, 'origin': 'manual'},
                                 {'time': 2, 'value': 6, 'origin': 'auto'},
                                 {'time': 4, 'value': 7, 'origin': 'write'}])
        out = S.with_auto(keys, [{'time': 1, 'value': 99}, {'time': 3, 'value': 8}])
        self.assertEqual([(1.0, 5, 'manual'), (3.0, 8, 'auto'), (4.0, 7, 'write')],
                         [(k['time'], k['value'], k['origin']) for k in out])


class BrowserTwinAgreesTest(SimpleTestCase):
    """Le jumeau navigateur (`WamaSettingTrack.valueAt`) rend les MÊMES valeurs que la brique, forme
    par forme, sur une grille — lu dans V8 comme le navigateur le lit."""

    def test_the_two_sides_give_the_same_values(self):
        from py_mini_racer import MiniRacer
        keys = S.normalize_keys([
            {'time': 1, 'value': 10, 'shape': 'linear'},
            {'time': 2, 'value': 30, 'shape': 'smooth'},
            {'time': 3, 'value': 20, 'shape': 'smooth'},
            {'time': 4, 'value': 25, 'shape': 'ease'},
            {'time': 5, 'value': 50, 'shape': 'ease_in_out'},
            {'time': 5.5, 'value': 40, 'shape': 'ease_in'},
            {'time': 5.7, 'value': 45, 'shape': 'ease_out'},
            {'time': 5.85, 'value': 47, 'shape': 'linear'},
            {'time': 6, 'value': {'low': 1, 'high': 9, 'outside': True}, 'shape': 'bezier',
             'handles': [0.3, -0.4, 0.6, 1.5]},
            {'time': 7, 'value': {'low': 5, 'high': 3, 'outside': False}, 'shape': 'ease_out'},
            {'time': 7.5, 'value': {'low': 2, 'high': 8, 'outside': False}, 'shape': 'hold'},
            {'time': 8, 'value': 'x'},
        ])
        ctx = MiniRacer()
        ctx.eval(JS.read_text(encoding='utf-8'))
        times = [n / 40 for n in range(0, 360)]
        js = json.loads(ctx.eval(
            f"JSON.stringify({json.dumps(times)}.map(function (t) {{"
            f" return WamaSettingTrack.valueAt({json.dumps(keys)}, t, 0); }}))"))
        for t, theirs in zip(times, js):
            ours = S.value_at(keys, t, base=0)
            with self.subTest(t=t):
                if isinstance(ours, dict):
                    self.assertEqual(set(ours), set(theirs))
                    for name, value in ours.items():
                        if isinstance(value, float):
                            self.assertAlmostEqual(value, theirs[name], places=9)
                        else:
                            self.assertEqual(value, theirs[name])
                elif isinstance(ours, (int, float)):
                    self.assertAlmostEqual(ours, theirs, places=9)
                else:
                    self.assertEqual(ours, theirs)

    def test_the_served_copy_is_the_source(self):
        self.assertEqual(JS.read_bytes(), SERVED.read_bytes())


class OverTimeIsDeclaredOnBothHalvesTest(SimpleTestCase):
    """Une piste n'est proposée que si le SCHÉMA laisse varier le réglage et qu'un PROCESS l'honore —
    vrai pour toute app, lu sur les déclarations (aucun nom d'app ici, sauf le premier lecteur)."""

    def test_every_honoured_setting_is_declared_varying_and_honoured_in_a_known_way(self):
        from wama.common.services import process_pipeline
        from wama.common.utils.param_schema import _pget, declared_param_schemas
        process_pipeline._load_declarations()
        self.assertIn('anonymizer', process_pipeline.APP_PIPELINES)
        for app, pipeline in sorted(process_pipeline.APP_PIPELINES.items()):
            honoured = {n: how for spec in pipeline.specs
                        for n, how in dict(spec.over_time or {}).items()}
            if not honoured:
                continue
            varying = {_pget(p, 'name') for schema in
                       ((declared_param_schemas(app) or {}).get('schemas') or {}).values()
                       for p in schema if _pget(p, 'over_time')}
            for name, how in honoured.items():
                with self.subTest(app=app, setting=name):
                    self.assertIn(how, S.HONOURS)
                    self.assertIn(name, varying, 'honoré par un process, non déclaré au schéma')

    def test_the_first_reader_is_the_blur_intensity_of_the_anonymizer(self):
        from wama.common.services.setting_tracks import trackable
        self.assertEqual({'blur_ratio': 'frame'}, trackable('anonymizer'))
        self.assertEqual({}, trackable('imager'))

    def test_the_declaration_is_exported_only_when_set(self):
        from wama.common.services.process_pipeline import app_pipeline
        nodes = {n['id']: n for n in app_pipeline('anonymizer').graph()['nodes']}
        self.assertEqual({'blur_ratio': 'frame'}, nodes['blur']['process']['over_time'])
        self.assertNotIn('over_time', nodes['detect']['process'])

    def test_the_generator_carries_it_into_the_generated_pipeline(self):
        from wama.common.manifests.codegen import pipeline_decl
        from wama.common.services.process_pipeline import app_pipeline
        specs = {s['key']: s for s in
                 pipeline_decl.process_specs(app_pipeline('anonymizer').manifest())}
        self.assertEqual({'blur_ratio': 'frame'}, specs['blur']['over_time'])
        self.assertEqual({}, specs['detect']['over_time'])


class TaskReadsTheValueAtItsInstantTest(SimpleTestCase):
    """La glu lit la valeur À L'INSTANT (`ctx.setting_at`) ou par tranches (`ctx.setting_slices`) —
    celle de la piste PHOTOGRAPHIÉE par le process, sinon la valeur de la card."""

    def _ctx(self, tracks, **item):
        from wama.common.services.process_pipeline import TRACKS_KEY
        from wama.common.utils.task_skeleton import TaskContext
        said = []
        ctx = types.SimpleNamespace(
            snapshot={TRACKS_KEY: tracks} if tracks else {},
            item=types.SimpleNamespace(_meta=types.SimpleNamespace(app_label='anonymizer'), **item),
            console=said.append)
        for name in ('setting_track', 'setting_at', 'setting_slices'):
            setattr(ctx, name, getattr(TaskContext, name).__get__(ctx))
        return ctx, said

    def test_a_track_gives_the_value_at_the_instant_and_an_integer_field_stays_integer(self):
        keys = _keys((1, 11, 'linear'), (3, 31, 'hold'))
        ctx, said = self._ctx({'blur_ratio': keys}, blur_ratio=5)
        self.assertEqual([5, 11, 21, 31], [ctx.setting_at('blur_ratio', t) for t in (0, 1, 2, 9)])
        self.assertIsInstance(ctx.setting_at('blur_ratio', 1.5), int)
        self.assertEqual(1, len(said))
        self.assertEqual([[0, 1, 5], [1, 3, 21.0], [3, 4, 31]],
                         ctx.setting_slices('blur_ratio', 0, 4, step=10))

    def test_without_a_track_the_card_value_holds_for_the_whole_file(self):
        ctx, said = self._ctx({}, blur_ratio=7)
        self.assertEqual((7, [[0, 4, 7]], []),
                         (ctx.setting_at('blur_ratio', 2), ctx.setting_slices('blur_ratio', 0, 4),
                          said))


class TrackLivesWithItsCardTest(TestCase):
    """La table des pistes : posée par la route commune, lue par la photo du process, recopiée à la
    duplication, retirée avec la card et par le balayage des orphelins."""

    @classmethod
    def setUpTestData(cls):
        cls.me = get_user_model().objects.create_user('tracks_me', password='x')
        cls.other = get_user_model().objects.create_user('tracks_other', password='x')

    def setUp(self):
        from wama.anonymizer.models import Media
        self.media = Media.objects.create(user=self.me, file='users/1/x.mp4', blur_ratio=5)

    def _post(self, user, body, pk=None):
        from django.urls import reverse
        self.client.force_login(user)
        return self.client.post(
            reverse('common:api_setting_tracks', args=['anonymizer', pk or self.media.pk]),
            data=json.dumps(body), content_type='application/json')

    def test_a_track_is_set_converted_by_the_schema_and_enters_the_snapshot(self):
        from wama.common.services import setting_tracks
        from wama.common.services.process_pipeline import TRACKS_KEY, app_pipeline
        pipeline = app_pipeline('anonymizer')
        blur = pipeline.spec('blur')
        before = pipeline.snapshot(blur, self.media)
        self.assertNotIn(TRACKS_KEY, before)
        response = self._post(self.me, {'name': 'blur_ratio', 'keys': [
            {'time': 2, 'value': '400', 'shape': 'ease_in_out'}, {'time': 0, 'value': 9}]})
        self.assertEqual(200, response.status_code, response.content)
        keys = setting_tracks.track_of(self.media, 'blur_ratio')
        self.assertEqual([(0.0, 9), (2.0, 99)], [(k['time'], k['value']) for k in keys])
        self.assertEqual({'blur_ratio': keys}, pipeline.snapshot(blur, self.media)[TRACKS_KEY])
        self.assertNotIn(TRACKS_KEY, pipeline.snapshot(pipeline.spec('detect'), self.media))
        self._post(self.me, {'name': 'blur_ratio', 'keys': []})
        self.assertEqual(before, pipeline.snapshot(blur, self.media))

    def test_a_setting_that_does_not_vary_or_a_card_of_another_account_is_turned_away(self):
        response = self._post(self.me, {'name': 'roi_enlargement', 'keys': [{'time': 0, 'value': 1}]})
        self.assertEqual(400, response.status_code)
        self.assertIn('blur_ratio', response.json()['error'])
        self.assertEqual(404, self._post(self.other, {'name': 'blur_ratio', 'keys': []}).status_code)

    def test_the_page_preload_reads_every_track_in_one_query(self):
        from wama.anonymizer.models import Media
        from wama.common.services import setting_tracks
        from wama.common.services.process_pipeline import TRACKS_MEMO, preload
        second = Media.objects.create(user=self.me, file='users/1/y.mp4')
        setting_tracks.set_track(self.media, 'blur_ratio', [{'time': 1, 'value': 3}])
        items = list(Media.objects.filter(pk__in=[self.media.pk, second.pk]).order_by('pk'))
        preload(items)
        self.assertEqual(({'blur_ratio'}, {}),
                         (set(items[0].__dict__[TRACKS_MEMO]), items[1].__dict__[TRACKS_MEMO]))

    def test_duplication_copies_the_track_and_removal_takes_it_away(self):
        from wama.common.models import SettingTrack
        from wama.common.services import setting_tracks
        from wama.common.services.process_runs import forget_orphans
        from wama.common.utils.queue_duplication import duplicate_instance, forget_traces
        setting_tracks.set_track(self.media, 'blur_ratio', [{'time': 1, 'value': 3}])
        copy = duplicate_instance(self.media)
        self.assertEqual(setting_tracks.track_of(self.media, 'blur_ratio'),
                         setting_tracks.track_of(copy, 'blur_ratio'))
        forget_traces(copy)
        self.assertEqual([], setting_tracks.track_of(copy, 'blur_ratio'))
        orphan_pk = self.media.pk
        type(self.media).objects.filter(pk=orphan_pk).delete()
        # Le balayage laisse passer un délai de grâce : la ligne est vieillie.
        from datetime import timedelta

        from django.utils import timezone
        SettingTrack.objects.filter(object_id=str(orphan_pk)).update(
            updated_at=timezone.now() - timedelta(days=30))
        forget_orphans()
        self.assertFalse(SettingTrack.objects.filter(app='anonymizer', object_id=str(orphan_pk))
                         .exists())

    def test_the_assistant_lists_and_sets_a_track_through_the_same_route(self):
        from wama import tool_api as T
        from wama.common.tests.tests_tool_api_coverage import _account
        me = _account('tracks_assistant', role='recherche')
        from wama.anonymizer.models import Media
        media = Media.objects.create(user=me, file='users/1/z.mp4', blur_ratio=5)
        out = T.execute_tool('set_setting_track', {'app': 'anonymizer', 'pk': media.pk,
                                                   'name': 'blur_ratio',
                                                   'keys': '[{"time": 1, "value": 15}]'}, me)
        self.assertNotIn('error', out, out)
        listed = T.execute_tool('list_setting_tracks', {'app': 'anonymizer', 'pk': media.pk}, me)
        self.assertEqual(('frame', 5, 15),
                         (listed['settings']['blur_ratio']['honoured'],
                          listed['settings']['blur_ratio']['base'],
                          listed['tracks']['blur_ratio'][0]['value']))
        self.assertIn('error', T.execute_tool('set_setting_track', {
            'app': 'anonymizer', 'pk': media.pk, 'name': 'blur_ratio',
            'keys': [{'time': 1, 'value': 2, 'shape': 'wobble'}]}, me))
