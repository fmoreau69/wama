"""Enhancer — portage 2026-09-21 : routes déclarées, squelette commun, tirage « auto » au poids
du curseur (chantier C), NFE décliné. Premier fichier de tests de l'app (jusque-là, l'enhancer
n'était couvert que par les suites communes)."""
import inspect
import os
import shutil
import tempfile
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import SimpleTestCase, TestCase, override_settings

from wama.enhancer.models import AudioEnhancement, Enhancement
from wama.enhancer.utils import auto_model as am


def _catalogue_row(key, model_type, **caps):
    from wama.model_manager.models import AIModel
    return AIModel.objects.create(model_key=key, name=key.split(':')[-1], model_type=model_type,
                                  source='enhancer', is_downloaded=True, capabilities=caps)


class MediaAutoResolutionTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user('enh_media', password='x')
        _catalogue_row('enhancer:BSRGANx2', 'upscaling', task='upscale', scale=2)
        _catalogue_row('enhancer:BSRGANx4', 'upscaling', task='upscale', scale=4)
        _catalogue_row('enhancer:RealESRGANx4', 'upscaling', task='upscale', scale=4)
        _catalogue_row('enhancer:IRCNN_Mx1', 'upscaling', task='denoise')

    def _select(self, answer):
        seen = {}

        def fake(source, **kw):
            seen['source'] = source
            seen.update(kw)
            return answer
        return seen, fake

    def test_auto_draws_in_the_upscaler_domain_narrowed_to_the_factor_with_the_item_s_slider(self):
        e = Enhancement.objects.create(user=self.user, media_type='image', ai_model='auto',
                                       upscale_factor=4, quality_intent=90)
        seen, fake = self._select('enhancer:RealESRGANx4')
        with mock.patch('wama.model_manager.services.select_model_id', fake):
            self.assertEqual(am.resolve_media_model(e), 'enhancer:RealESRGANx4')
        # Route F4b ⑤ (2026-10-06) : le domaine est la TÂCHE, jamais la source — d'où une clé
        # entière en retour (règle `select_model_id`).
        self.assertIsNone(seen['source'])
        self.assertEqual(seen['task'], 'upscale,denoise')
        self.assertEqual(seen['quality_intent'], 90)
        self.assertEqual(set(seen['candidates']), {'enhancer:BSRGANx4', 'enhancer:RealESRGANx4'})

    def test_a_factor_of_two_keeps_only_the_x2_models(self):
        """The factor is a NEED declared on the select (`options_resolution.needs`), read on the
        item at launch — the declaration the forecast reads too (2026-10-14)."""
        e = Enhancement.objects.create(user=self.user, media_type='image', ai_model='auto',
                                       upscale_factor=2)
        seen, fake = self._select('enhancer:BSRGANx2')
        with mock.patch('wama.model_manager.services.select_model_id', fake):
            am.resolve_media_model(e)
        self.assertEqual(['enhancer:BSRGANx2'], seen['candidates'])

    def test_an_unknown_factor_leaves_the_whole_domain_to_the_draw(self):
        e = Enhancement.objects.create(user=self.user, media_type='image', ai_model='auto',
                                       upscale_factor=3)
        seen, fake = self._select('enhancer:BSRGANx4')
        with mock.patch('wama.model_manager.services.select_model_id', fake):
            am.resolve_media_model(e)
        self.assertNotIn('candidates', seen)

    def test_the_factor_is_declared_once_on_the_select_schema(self):
        from wama.common.utils.auto_model import declared_resolution
        self.assertEqual({'needs': {'scale': 'upscale_factor'}}, declared_resolution('enhancer'))
        self.assertFalse(hasattr(am, 'media_candidates'),
                         'a second filter by factor in the app is the truth the forecast missed')

    def test_a_designated_model_is_kept_as_is_without_any_draw(self):
        e = Enhancement.objects.create(user=self.user, media_type='image', ai_model='BSRGANx2')
        seen, fake = self._select('never')
        with mock.patch('wama.model_manager.services.select_model_id', fake):
            self.assertEqual(am.resolve_media_model(e), 'enhancer:BSRGANx2')
        self.assertEqual(seen, {})

    def test_without_an_answer_the_fallback_is_the_app_s_historical_default(self):
        e = Enhancement.objects.create(user=self.user, media_type='image', ai_model='auto')
        _seen, fake = self._select(None)
        with mock.patch('wama.model_manager.services.select_model_id', fake):
            self.assertEqual(am.resolve_media_model(e), am.MEDIA_FALLBACK)
        self.assertEqual('enhancer:RealESR_Gx4', am.MEDIA_FALLBACK)


#: The catalogue rows as production carries them: the 7 bundled upscalers declare
#: `onnxruntime` (served by AIUpscaler), and an upscaler installed by the prospection chain.
SWIN2SR_KEY = 'huggingface:onnx-community/swin2SR-realworld-sr-x4-64-bsrgan-psnr-ONNX'


def _onnx_row(key, task, **caps):
    from wama.model_manager.models import AIModel
    source, _, _ = key.partition(':')
    return AIModel.objects.create(
        model_key=key, name=key.rsplit('/', 1)[-1].split(':')[-1], model_type='upscaling',
        source=source, is_downloaded=True, capabilities={'task': task, **caps},
        composition={'runtime': {'engine': 'onnxruntime'}})


class CatalogueKeysTest(TestCase):
    """Route F4b, step ⑤ (2026-10-06): the media model select lists by TASK and stores
    catalogue KEYS — a model installed from the model manager (Swin2SR) becomes choosable,
    every writer goes through one normalisation, and the bare ids of before still read."""

    def setUp(self):
        self.user = get_user_model().objects.create_user('enh_keys', password='x')
        _onnx_row('enhancer:BSRGANx4', 'upscale', scale=4)
        _onnx_row('enhancer:IRCNN_Mx1', 'denoise')
        _onnx_row(SWIN2SR_KEY, 'upscale', scale=4)

    def test_every_writer_stores_a_catalogue_key(self):
        for given, stored in (('RealESR_Gx4', 'enhancer:RealESR_Gx4'), ('auto', 'auto'),
                              (SWIN2SR_KEY, SWIN2SR_KEY), ('', '')):
            with self.subTest(given=given):
                e = Enhancement.objects.create(user=self.user, media_type='image', ai_model=given)
                self.assertEqual(stored, Enhancement.objects.get(pk=e.pk).ai_model)

    def test_the_select_domain_is_the_task_and_carries_no_static_list(self):
        from wama.enhancer.params import MEDIA_PARAMS
        p = next(p for p in MEDIA_PARAMS if p.name == 'ai_model')
        self.assertEqual('catalog', p.options_source)
        self.assertEqual(am.MEDIA_SPEC, p.options_query)
        self.assertNotIn('source', p.options_query, 'a domain by source hides installed models')
        self.assertFalse(p.choices, 'a static list would bring the bare-id key space back')

    def test_the_panel_is_generated_from_the_schema_the_modal_uses(self):
        """Since 2026-10-11 the panel is GENERATED (`WamaParams.render`, context 'panel') from
        `MEDIA_PARAMS`: its model select is filled by the options endpoint with the declared
        domain — the request `test_the_item_modal_finds_the_stored_model_among_its_options`
        measures, installed upscaler included. Nothing is pre-rendered any more: a server list
        here would be a second inventory beside the endpoint's."""
        from django.contrib.auth.models import Group
        from django.urls import reverse
        from wama.accounts.permissions import DEFAULT_APP_ACCESS, GROUP_PREFIX
        for role in (DEFAULT_APP_ACCESS.get('enhancer') or {}).get('roles', []):
            self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
        self.client.force_login(self.user)
        page = self.client.get(reverse('enhancer:index')).content.decode().replace('\n', ' ')
        self.assertIn('id="mediaPanelFields"', page)
        self.assertIn("'mediaPanelFields', window.ENHANCER_MEDIA_SCHEMA", page)
        for key in ('enhancer:BSRGANx4', SWIN2SR_KEY):
            self.assertNotIn(f'<option value="{key}"', page, 'pre-rendered list is back')

    def test_the_tool_door_rejects_neither_a_key_nor_a_bare_id_of_before(self):
        """Like the imager: no static list, no declared door domain — the door has nothing to
        refuse, and `Enhancement.save` normalises a bare id into its key."""
        from wama.common.utils.param_schema import invalid_choice_values, schema_for_app
        schema = schema_for_app('enhancer')
        for value in (SWIN2SR_KEY, 'enhancer:BSRGANx4', 'RealESR_Gx4', 'auto'):
            with self.subTest(value=value):
                self.assertEqual({}, invalid_choice_values(schema, {'ai_model': value}))

    def test_auto_at_x4_may_draw_the_installed_upscaler(self):
        from wama.common.utils.auto_model import need_candidates
        self.assertEqual({'enhancer:BSRGANx4', SWIN2SR_KEY},
                         set(need_candidates({'scale': 4}, am.MEDIA_SPEC)))

    def test_the_route_resolves_a_key_or_a_bare_id_to_the_backend_with_its_identifier(self):
        from wama.enhancer.backends import media_backend
        made = []

        class FakeUpscaler:
            def __init__(self, model_name, tile_size=0):
                made.append(model_name)

        with mock.patch('wama.common.backends.manager.backend_for_key',
                        side_effect=lambda key: FakeUpscaler if key in (
                            'enhancer:IRCNN_Mx1', SWIN2SR_KEY) else None) as resolve:
            from wama.common.backends.ai_upscaler import upscaler_for_key
            upscaler_for_key(SWIN2SR_KEY)
            upscaler_for_key('IRCNN_Mx1')                    # a bare id of before the keys
            with self.assertRaises(RuntimeError):
                upscaler_for_key('enhancer:unknown')
        self.assertEqual([SWIN2SR_KEY, 'enhancer:IRCNN_Mx1', 'enhancer:unknown'],
                         [c.args[0] for c in resolve.call_args_list])
        self.assertEqual(['onnx-community/swin2SR-realworld-sr-x4-64-bsrgan-psnr-ONNX',
                          'IRCNN_Mx1'], made)

    def test_an_image_upscaled_without_a_factory_takes_its_class_from_the_catalogue(self):
        """The converter's denoise-only pass calls the brick WITHOUT a factory : it built
        `AIUpscaler` directly. Its default is the catalogue door, and the denoise pass goes
        through the same door whatever factory the caller gave — with the key the glue drew, or
        the one drawn here when the caller only says « denoise »."""
        import tempfile

        import cv2
        import numpy as np

        from wama.common.backends import ai_upscaler
        built = []

        class Same:
            def __init__(self, name):
                built.append(name)

            def upscale_image(self, image, blend_factor=0.0):
                return image

            def close(self):
                pass

        with tempfile.TemporaryDirectory() as root:
            source, target = os.path.join(root, 'in.png'), os.path.join(root, 'out.png')
            cv2.imwrite(source, np.zeros((4, 4, 3), dtype='uint8'))
            with mock.patch.object(ai_upscaler, 'upscaler_for_key',
                                   side_effect=lambda model, tile_size=0: Same(model)), \
                    mock.patch.object(ai_upscaler, 'image_denoiser', return_value='drawn'):
                ai_upscaler.upscale_image_file(source, target, model_name='enhancer:BSRGANx2',
                                               denoise='given:key')
                ai_upscaler.upscale_image_file(source, target, model_name='given', denoise=True,
                                               factory=lambda name: Same('factory:' + name))
        self.assertEqual(['given:key', 'enhancer:BSRGANx2', 'drawn', 'factory:given'], built)

    def test_the_eta_keeps_learning_under_the_identifier(self):
        from wama.enhancer.tasks import enhancer_eta_key_size
        e = Enhancement(media_type='image', ai_model='enhancer:RealESR_Gx4', upscale_factor=4)
        self.assertEqual('enhancer:img:RealESR_Gx4:x4', enhancer_eta_key_size(e)[0])
        self.assertEqual('enhancer:img:RealESR_Gx4:x4',
                         enhancer_eta_key_size(e, model='RealESR_Gx4')[0], 'bare id, same key')
        e.denoise = True
        self.assertEqual('enhancer:img:RealESR_Gx4:x4:denoise', enhancer_eta_key_size(e)[0],
                         'a denoised image learns its own duration')

    def test_the_item_modal_finds_the_stored_model_among_its_options(self):
        """The ⚙ modal (WamaParams) is built on the SAME schema: it fetches the options endpoint
        with the declared domain, then re-selects the item's stored value — ONLY if that value is
        an option (`wama-params.js` `_bindOptionSources`, `wanted`); otherwise it falls back to
        « auto » and a save would overwrite the chosen model. Stored value and options must share
        one key space: measured here end to end, as the modal builds its request."""
        from urllib.parse import urlencode
        from django.contrib.auth.models import Group
        from django.urls import reverse
        from wama.accounts.permissions import DEFAULT_APP_ACCESS, GROUP_PREFIX
        from wama.enhancer.params import MEDIA_PARAMS
        for role in (DEFAULT_APP_ACCESS.get('model_manager') or {}).get('roles', []):
            self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
        self.client.force_login(self.user)
        field = next(p for p in MEDIA_PARAMS if p.name == 'ai_model')
        query = urlencode(sorted(field.options_query.items())) + '&auto=1'   # = `_optionQuery`
        response = self.client.get(reverse('model_manager:api_model_options') + '?' + query)
        self.assertEqual(200, response.status_code, response.content[:200])
        offered = {o[0] if isinstance(o, list) else o['value']
                   for g in response.json()['groups'] for o in g['options']}
        # A bare id of before (`BSRGANx4`), an installed model, and « auto ».
        for stored in ('BSRGANx4', SWIN2SR_KEY, 'auto'):
            with self.subTest(stored=stored):
                item = Enhancement.objects.create(user=self.user, media_type='image',
                                                  ai_model=stored)
                self.assertIn(item.gear_data['ai-model'], offered)

    def test_the_input_match_meta_names_the_media_options_by_key(self):
        from wama.enhancer.views import _input_match_meta_enhancer
        self.assertIn(SWIN2SR_KEY, _input_match_meta_enhancer())


class CatalogueKeysMigrationTest(SimpleTestCase):
    """`0018_model_catalog_keys`: PURE prefixing (no catalogue lookup), reversible on our own
    prefix only — the pattern of `imager/0023`."""

    def _migration(self):
        import importlib
        return importlib.import_module('wama.enhancer.migrations.0018_model_catalog_keys')

    def test_forward_prefixes_bare_ids_and_leaves_auto_and_keys(self):
        rows = {1: 'RealESR_Gx4', 2: 'auto', 3: SWIN2SR_KEY, 4: ''}
        self._run('to_catalog_keys', rows)
        self.assertEqual({1: 'enhancer:RealESR_Gx4', 2: 'auto', 3: SWIN2SR_KEY, 4: ''}, rows)

    def test_backward_strips_only_its_own_prefix(self):
        rows = {1: 'enhancer:RealESR_Gx4', 2: SWIN2SR_KEY, 3: 'auto'}
        self._run('to_bare_ids', rows)
        self.assertEqual({1: 'RealESR_Gx4', 2: SWIN2SR_KEY, 3: 'auto'}, rows)

    def _run(self, name, rows):
        """Runs the migration function on an in-memory table (shared double, field `ai_model`)."""
        from wama.common.tests.helpers import run_data_migration
        run_data_migration(getattr(self._migration(), name), 'ai_model', rows)


class AudioAutoResolutionTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user('enh_audio', password='x')

    def test_auto_draws_between_the_restoration_engines_with_the_item_s_slider(self):
        ae = AudioEnhancement.objects.create(user=self.user, engine='auto', quality_intent=12)
        seen = {}

        def fake(source, **kw):
            seen['source'] = source
            seen.update(kw)
            return 'enhancer:deepfilternet'
        with mock.patch('wama.model_manager.services.select_model_id', fake):
            self.assertEqual(am.resolve_audio_engine(ae), 'enhancer:deepfilternet')
        # The draw reads the select's domain — by TASK, no source (route F4b ⑤, 2026-10-07).
        self.assertEqual((seen['source'], seen['task'], seen['quality_intent']),
                         (None, 'audio-enhance', 12))

    def test_a_designated_engine_is_kept_and_a_missing_answer_falls_back_to_resemble(self):
        for designated in ('deepfilternet', 'enhancer:deepfilternet'):   # bare id of before, key
            with self.subTest(designated=designated):
                ae = AudioEnhancement.objects.create(user=self.user, engine=designated)
                with mock.patch('wama.model_manager.services.select_model_id',
                                lambda *a, **k: self.fail('no draw expected')):
                    self.assertEqual(am.resolve_audio_engine(ae), 'enhancer:deepfilternet')
        ae2 = AudioEnhancement.objects.create(user=self.user, engine='auto')
        with mock.patch('wama.model_manager.services.select_model_id', lambda *a, **k: None):
            self.assertEqual(am.resolve_audio_engine(ae2), 'enhancer:resemble')


class AudioCatalogueKeysTest(TestCase):
    """Route F4b, step ⑤ for the AUDIO engine (2026-10-07): the select lists by TASK and stores
    catalogue KEYS — the pattern of the media branch (`CatalogueKeysTest`)."""

    def setUp(self):
        self.user = get_user_model().objects.create_user('enh_audio_keys', password='x')
        _catalogue_row('enhancer:resemble', 'speech', task='audio-enhance',
                       inputs_required=['work_audio'])
        _catalogue_row('enhancer:deepfilternet', 'speech', task='audio-enhance',
                       inputs_required=['work_audio'])
        # A model installed WITHOUT a declared task (the case of `pyannote`, measured): it must
        # not enter a select by task.
        _catalogue_row('huggingface:org/diarizer', 'speech')

    def _engine_param(self):
        from wama.enhancer.params import AUDIO_PARAMS
        return next(p for p in AUDIO_PARAMS if p.name == 'engine')

    def test_every_writer_stores_a_catalogue_key(self):
        for given, stored in (('resemble', 'enhancer:resemble'), ('auto', 'auto'),
                              ('enhancer:deepfilternet', 'enhancer:deepfilternet')):
            with self.subTest(given=given):
                ae = AudioEnhancement.objects.create(user=self.user, engine=given)
                self.assertEqual(stored, AudioEnhancement.objects.get(pk=ae.pk).engine)

    def test_the_select_domain_is_the_task_and_carries_no_static_list(self):
        p = self._engine_param()
        self.assertEqual('catalog', p.options_source)
        self.assertEqual(am.AUDIO_SPEC, p.options_query)
        self.assertNotIn('source', p.options_query, 'a domain by source hides installed models')
        self.assertFalse(p.choices, 'a static list would bring the bare-id key space back')

    def test_the_domain_offers_the_two_engines_by_key_and_nothing_without_a_task(self):
        from wama.common.utils.param_schema import catalog_options
        self.assertEqual(['auto', 'enhancer:deepfilternet', 'enhancer:resemble'],
                         sorted(v for v, _ in catalog_options(self._engine_param())))

    def test_engine_settings_follow_what_the_chosen_engine_reads(self):
        """Mode, strength and NFE follow the engine's `params` capability (`cap_from` « reads »),
        no longer its NAME — the catalogue declared the fact, the panel recoded it (2026-10-13)."""
        from wama.common.utils.param_schema import _show_if_met
        from wama.enhancer.params import AUDIO_PARAMS
        from wama.model_manager.services.model_registry import ModelRegistry
        registry = ModelRegistry()
        registry._models = {}
        registry._discover_enhancer_models()
        reads = {key: registry._models[key].capabilities['params']
                 for key in ('enhancer:resemble', 'enhancer:deepfilternet')}
        for name in ('mode', 'denoising_strength', 'quality'):
            with self.subTest(setting=name):
                p = next(p for p in AUDIO_PARAMS if p.name == name)
                self.assertEqual({'field': 'engine', 'capability': 'params', 'mode': 'reads'},
                                 p.cap_from)
                self.assertIn(name, reads['enhancer:resemble'])
                self.assertNotIn(name, reads['enhancer:deepfilternet'], 'greyed for DeepFilterNet')
                # Hidden under « auto » only: the draw picks the engine, the NFE follows the slider.
                self.assertFalse(_show_if_met(p.show_if, {'engine': 'auto'}))
                for engine in reads:
                    self.assertTrue(_show_if_met(p.show_if, {'engine': engine}), engine)

    def test_the_audio_panel_is_generated_from_the_schema(self):
        """The audio panel is GENERATED too (2026-10-11): its engine select is filled by the
        options endpoint with `AUDIO_SPEC`, in keys (measured by the item-modal test below)."""
        from django.contrib.auth.models import Group
        from django.urls import reverse
        from wama.accounts.permissions import DEFAULT_APP_ACCESS, GROUP_PREFIX
        for role in (DEFAULT_APP_ACCESS.get('enhancer') or {}).get('roles', []):
            self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
        self.client.force_login(self.user)
        page = self.client.get(reverse('enhancer:index')).content.decode().replace('\n', ' ')
        self.assertIn('id="audioPanelFields"', page)
        self.assertIn("'audioPanelFields', window.ENHANCER_AUDIO_SCHEMA", page)
        # Counter-check: neither the bare ids the template used to hard-code, nor a pre-render.
        self.assertNotIn('<option value="resemble"', page)
        self.assertNotIn('<option value="enhancer:resemble"', page)

    def test_the_item_modal_finds_the_stored_engine_among_its_options(self):
        from urllib.parse import urlencode
        from django.contrib.auth.models import Group
        from django.urls import reverse
        from wama.accounts.permissions import DEFAULT_APP_ACCESS, GROUP_PREFIX
        for role in (DEFAULT_APP_ACCESS.get('model_manager') or {}).get('roles', []):
            self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
        self.client.force_login(self.user)
        query = urlencode(sorted(self._engine_param().options_query.items())) + '&auto=1'
        response = self.client.get(reverse('model_manager:api_model_options') + '?' + query)
        self.assertEqual(200, response.status_code, response.content[:200])
        offered = {o[0] if isinstance(o, list) else o['value']
                   for g in response.json()['groups'] for o in g['options']}
        self.assertNotIn('huggingface:org/diarizer', offered)
        for stored in ('resemble', 'enhancer:deepfilternet', 'auto'):
            with self.subTest(stored=stored):
                ae = AudioEnhancement.objects.create(user=self.user, engine=stored)
                self.assertIn(ae.gear_data['engine'], offered)

    def test_the_eta_keeps_learning_under_the_identifier(self):
        from wama.enhancer.tasks import audio_enhancer_eta_key_size
        ae = AudioEnhancement(engine='enhancer:resemble', duration=3.0)
        self.assertEqual('enhancer:audio:resemble', audio_enhancer_eta_key_size(ae)[0])
        self.assertEqual('enhancer:audio:resemble',
                         audio_enhancer_eta_key_size(ae, engine='resemble')[0], 'bare id, same key')


class AudioEngineKeysMigrationTest(SimpleTestCase):
    """`0019_audio_engine_catalog_keys`: PURE prefixing, reversible on its own prefix only."""

    def _run(self, name, rows):
        import importlib
        from wama.common.tests.helpers import run_data_migration
        module = importlib.import_module('wama.enhancer.migrations.0019_audio_engine_catalog_keys')
        return run_data_migration(getattr(module, name), 'engine', rows)

    def test_forward_prefixes_bare_ids_and_leaves_auto_and_keys(self):
        self.assertEqual({1: 'enhancer:resemble', 2: 'auto', 3: 'enhancer:deepfilternet', 4: ''},
                         self._run('to_catalog_keys',
                                   {1: 'resemble', 2: 'auto', 3: 'enhancer:deepfilternet', 4: ''}))

    def test_backward_strips_only_its_own_prefix(self):
        self.assertEqual({1: 'resemble', 2: 'huggingface:org/x', 3: 'auto'},
                         self._run('to_bare_ids',
                                   {1: 'enhancer:resemble', 2: 'huggingface:org/x', 3: 'auto'}))


class NfeDeclinesFromTheSliderTest(SimpleTestCase):

    def test_the_nearest_named_position_gives_the_nfe(self):
        self.assertEqual(am.nfe_for_intent(0), 32)
        self.assertEqual(am.nfe_for_intent(15), 32)
        self.assertEqual(am.nfe_for_intent(50), 64)
        self.assertEqual(am.nfe_for_intent(70), 128)
        self.assertEqual(am.nfe_for_intent(100), 128)
        self.assertEqual(am.nfe_for_intent(None), 64)          # illisible = équilibré

    def test_the_column_wins_when_the_engine_was_designated_the_slider_when_it_was_auto(self):
        designated = type('A', (), {'engine': 'resemble', 'quality': 128, 'quality_intent': 5,
                                    'user': None})()
        self.assertEqual(am.audio_nfe(designated, 'resemble'), 128)
        auto = type('A', (), {'engine': 'auto', 'quality': 64, 'quality_intent': 95,
                              'user': None})()
        # « This model has a quality setting » is read on the backend that SERVES the model drawn
        # (2026-12-02, `reads_quality`) — no engine is named : the two engines stand in here.
        from wama.common.backends.audio_enhancer import (DeepFilterNetBackend,
                                                         ResembleEnhanceBackend)
        served = {'enhancer:resemble': ResembleEnhanceBackend,
                  'enhancer:deepfilternet': DeepFilterNetBackend}
        with mock.patch('wama.common.backends.manager.backend_for_key', side_effect=served.get):
            self.assertEqual(am.audio_nfe(auto, 'resemble'), 128, 'a bare identifier of before')
            self.assertEqual(am.audio_nfe(auto, 'enhancer:resemble'), 128)
            self.assertEqual(am.audio_nfe(auto, 'deepfilternet'), 64)   # sans objet, colonne rendue
            self.assertEqual(am.audio_nfe(auto, 'enhancer:deepfilternet'), 64)
            self.assertEqual(am.audio_nfe(auto, 'huggingface:org/unknown'), 64, 'nothing serves it')


class VramNeedIsTheCommonFootprintTest(TestCase):
    """La garde VRAM du squelette lit la cascade COMMUNE (`model_footprint_gb`), jamais un
    chiffre recopié ; sans ligne de catalogue, pas de garde. Depuis le 2026-10-14 le squelette la
    tire lui-même du modèle que la tâche lui donne (`model_key`) : l'enhancer n'a plus de copie
    (`REMOVAL_LEDGER R129`)."""

    def test_the_catalogue_row_s_footprint_is_returned_and_an_unknown_key_gives_none(self):
        from wama.common.utils.task_skeleton import _vram_need
        _catalogue_row('enhancer:resemble', 'speech', task='audio-enhance')
        from wama.model_manager.models import AIModel
        AIModel.objects.filter(model_key='enhancer:resemble').update(vram_gb=4.0)
        self.assertEqual(_vram_need(None, None, 'enhancer:resemble'), 4.0)
        self.assertIsNone(_vram_need(None, None, 'enhancer:absent'))


class VideoRouteKeepsItsSoundTest(SimpleTestCase):
    """The video upscale goes through the COMMON timed render, as the anonymizer's blur does
    (2026-10-29, Fabien : « on porte l'upscale vidéo sur le rendu commun en conservant le son comme
    Anonymizer ») — it used to re-encode extracted PNGs at the nominal rate and came out SILENT.
    The upscaler is a stand-in (×2 resize) : the route is tested, not the model."""

    def setUp(self):
        from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe
        if not get_ffmpeg_exe():
            self.skipTest('ffmpeg absent')
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)

    def _enhance(self, source, name):
        import cv2
        from wama.enhancer.backends import media_backend

        class _Doubling:
            closed = False

            def upscale_image(self, image, blend_factor=0.0):
                return cv2.resize(image, None, fx=2, fy=2)

            def close(self):
                _Doubling.closed = True

        previews = []
        with mock.patch('wama.common.backends.ai_upscaler.upscaler_for_key',
                        return_value=_Doubling()):
            produced = media_backend.enhance_video(
                source, os.path.join(self.folder, 'out', name),
                options={'ai_model': 'enhancer:RealESRGANx2'},
                frame_callback=lambda frame, index: previews.append(frame.shape[:2]))
        self.assertTrue(_Doubling.closed, 'the upscaler is released')
        return produced, previews

    def test_the_upscaled_video_keeps_its_container_and_its_sound_in_phase(self):
        from wama.common.tests.helpers import media_streams, video_with_sound
        source = video_with_sound(self.folder, 'talk.mkv', 'libopus')
        produced, previews = self._enhance(source, 'talk_x2.mkv')
        container, streams = media_streams(produced['path'])
        self.assertIn('matroska', container)
        self.assertIn('audio', streams, 'the upscaled video is not silent')
        self.assertEqual('opus', streams['audio']['codec_name'], 'the sound is copied')
        self.assertAlmostEqual(float(streams['video']['duration']),
                               float(streams['audio']['duration']), delta=0.12)
        self.assertEqual((128, 96), (streams['video']['width'], streams['video']['height']))
        self.assertEqual((128, 96, 60), (produced['width'], produced['height'], produced['frames']))
        self.assertEqual((96, 128), previews[0], 'the preview shows the ENHANCED frame')

    def test_a_container_outside_the_render_table_comes_out_as_mp4_and_says_so(self):
        from wama.common.tests.helpers import video_with_sound
        source = video_with_sound(self.folder, 'clip.mp4', 'aac')
        produced, _ = self._enhance(source, 'clip_x2.flv')
        self.assertTrue(produced['path'].endswith('clip_x2.mp4'), produced['path'])
        self.assertTrue(os.path.isfile(produced['path']))


class MediaRouteHelpersTest(SimpleTestCase):

    def test_the_ingest_hook_classifies_only_images_and_videos(self):
        from wama.enhancer.tasks import _derive_media_type
        item = type('E', (), {'media_type': ''})()
        _derive_media_type(item, '/x/a.mp4', 'a.mp4')
        self.assertEqual(item.media_type, 'video')
        item2 = type('E', (), {'media_type': ''})()
        _derive_media_type(item2, '/x/a.wav', 'a.wav')
        self.assertEqual(item2.media_type, '')
        # The file says its nature, also in place of another (2026-12-31, `services/card_inputs`) ;
        # its size and dimensions are read with it, none left from the former file.
        item3 = type('E', (), {'media_type': 'image', 'width': 640})()
        self.assertIn('width', _derive_media_type(item3, '/x/a.mp4', 'a.mp4'))
        self.assertEqual(('video', 0), (item3.media_type, item3.width))
        # Le GIF par la route vidéo, comme aux autres portes (`extension_natures`, 2026-11-01).
        item4 = type('E', (), {'media_type': ''})()
        _derive_media_type(item4, '/x/a.gif', 'a.gif')
        self.assertEqual(item4.media_type, 'video')


class RoutesContractTest(SimpleTestCase):
    """`backends/__init__.ROUTES` : chemins en chaînes, importables, au contrat « fichier »."""

    def test_every_route_is_a_string_path_to_a_callable_with_the_common_signature(self):
        from importlib import import_module

        from wama.enhancer.backends import ROUTES
        self.assertEqual(set(ROUTES), {'image', 'video', 'audio'})
        for nature, path in ROUTES.items():
            self.assertIsInstance(path, str, nature)
            mod, fn = path.rsplit('.', 1)
            target = getattr(import_module('.' + mod, 'wama.enhancer'), fn)
            names = list(inspect.signature(target).parameters)
            self.assertEqual(names[:3], ['input_path', 'output_path', 'output_format'], path)
            self.assertIn('options', names, path)
            self.assertIn('progress_callback', names, path)

    def test_a_route_rejects_an_unresolved_auto_instead_of_guessing(self):
        from wama.enhancer.backends.audio_backend import enhance_audio
        from wama.enhancer.backends.media_backend import enhance_image
        with self.assertRaises(ValueError):
            enhance_audio('in.wav', 'out.wav', None, options={'model': 'auto'})
        # The engine name the glue passed before the route went through the model (transition
        # removed on 2026-12-03, WAMA relaunched) is no longer read: a model key, or a refusal.
        with self.assertRaises(ValueError):
            enhance_audio('in.wav', 'out.wav', None, options={'engine': 'deepfilternet'})
        with self.assertRaises(ValueError):
            enhance_image('in.png', 'out.png', None, options={})


class _Ctx:
    def __init__(self, item=None):
        self.progress_values, self.lines = [], []
        self.item = item

    def output_place(self, ext, **kwargs):
        """The skeleton's own brick (`TaskContext.output_place`), on the card under test."""
        from wama.common.utils.task_skeleton import TaskContext
        return TaskContext('enhancer', type(self.item), self.item).output_place(ext, **kwargs)

    def kept_ranges(self, port, rank=0):
        """The skeleton's own brick too : outside a process run, no port is received cut."""
        from wama.common.utils.task_skeleton import TaskContext
        return TaskContext('enhancer', type(self.item), self.item).kept_ranges(port, rank)

    def progress(self, pct, msg=None):
        self.progress_values.append(pct)

    def console(self, msg, level=None):
        self.lines.append(msg)


class OutputKeepSizeTest(TestCase):
    """« Garder la résolution d'origine » (2026-10-16) : un réglage du volet et de la modale,
    appliqué au process « Sortie » — la sortie revient aux dimensions de l'ENTRÉE et la card
    affiche celles du fichier final."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.user = get_user_model().objects.create_user('enh_keep', password='x')

    def test_the_setting_is_offered_by_the_panel_and_the_modal_and_born_unchecked(self):
        """Volet, ⚙ d'un élément — et ⚙ d'un LOT depuis le 2026-10-28 (aucun réglage de
        l'enhancer ne déclarait le lot : sa modale s'ouvrait vide)."""
        from wama.enhancer.params import MEDIA_PARAMS
        param = next(p for p in MEDIA_PARAMS if p.name == 'output_keep_size')
        self.assertEqual({'panel', 'item', 'batch'}, set(param.contexts))
        self.assertFalse(Enhancement._meta.get_field('output_keep_size').get_default())

    def test_changing_it_stales_the_output_not_the_enhancement(self):
        from wama.enhancer.function_specs import PIPELINE
        watched = {spec.key: PIPELINE.watched_of(spec) for spec in PIPELINE.specs}
        self.assertIn('output_keep_size', watched['output'])
        self.assertNotIn('output_keep_size', watched['generate'])

    def test_the_output_comes_back_to_the_input_size_and_the_card_says_it(self):
        from PIL import Image
        from wama.common.services.output_process import output_sources
        from wama.enhancer import tasks
        with override_settings(MEDIA_ROOT=self.tmp):
            e = Enhancement.objects.create(user=self.user, media_type='image', width=20, height=15,
                                           output_keep_size=True)
            from wama.common.utils.media_paths import app_media_dir
            relative = app_media_dir('enhancer', self.user.id, 'output/media')
            os.makedirs(os.path.join(self.tmp, relative))
            Image.new('RGB', (80, 60), (200, 80, 20)).save(
                os.path.join(self.tmp, relative, 'photo_x4.png'))
            e.output_file.name = f'{relative}/photo_x4.png'
            e.save()
            fields = tasks._output(e, _Ctx())['fields']
            self.assertEqual((20, 15), (fields['output_width'], fields['output_height']))
            for name, value in fields.items():
                setattr(e, name, value)
            e.output_keep_size = False
            fields = tasks._output(e, _Ctx())['fields']
            self.assertEqual((80, 60), (fields['output_width'], fields['output_height']),
                             'unchecked, the output is the enhanced file again')
            self.assertEqual([], fields['native_outputs'])
            for name, value in fields.items():
                setattr(e, name, value)
            self.assertTrue(all(os.path.isfile(p) for p in output_sources(e, 'output_file')))


class GlueTest(TestCase):
    """La glu du squelette : route par nature, modèle résolu dans les options, stockage à la
    convention, champs rendus au squelette, ligne d'exécution (`models`)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.user = get_user_model().objects.create_user('enh_glue', password='x')

    def test_the_media_glue_stores_the_route_s_output_and_reports_the_resolved_model(self):
        from wama.enhancer import tasks
        with override_settings(MEDIA_ROOT=self.tmp):
            e = Enhancement.objects.create(user=self.user, media_type='image', ai_model='auto',
                                           upscale_factor=4, quality_intent=80)
            e.input_file.save('photo.png', ContentFile(b'\x89PNG' + b'\0' * 16), save=True)

            def fake_route(input_path, output_path, output_format=None, options=None,
                           progress_callback=None):
                self.assertEqual(options['ai_model'], 'enhancer:RealESRGANx4')
                with open(output_path, 'wb') as f:
                    f.write(b'out')
                progress_callback(100)
                return {'width': 8, 'height': 6}

            ctx = _Ctx(e)
            # Le tirage rend une CLÉ de catalogue depuis la route F4b ⑤ (2026-10-06).
            with mock.patch('wama.enhancer.backends.media_backend.enhance_image', fake_route), \
                    mock.patch('wama.enhancer.utils.auto_model.resolve_media_model',
                               return_value='enhancer:RealESRGANx4'):
                res = tasks._enhance_media(e, ctx)
        fields = res['fields']
        # ⚠ Attestait l'ANCIEN domicile jusqu'au 2026-09-22 — le test figeait le défaut. Le
        # préfixe attendu vient de la brique, pas d'une chaîne recopiée ici.
        from wama.common.utils.media_paths import app_media_dir
        self.assertTrue(fields['output_file'].startswith(
            app_media_dir('enhancer', self.user.id, 'output/media') + '/'), fields['output_file'])
        self.assertTrue(os.path.exists(os.path.join(self.tmp, fields['output_file'])))
        self.assertEqual((fields['output_width'], fields['output_height']), (8, 6))
        self.assertEqual(res['models'], ['enhancer:RealESRGANx4'])
        self.assertEqual(res['eta'][0], 'enhancer:img:RealESRGANx4:x4')
        self.assertTrue(any('Auto' in line for line in ctx.lines))
        self.assertEqual(max(ctx.progress_values), 95)

    def test_the_denoiser_of_an_image_is_asked_from_the_route_and_handed_over(self):
        """2026-12-04: the route drew nothing and loaded a NAMED denoiser the skeleton never knew.
        A video has no denoising pass: nothing is drawn for it."""
        from wama.enhancer import tasks
        for nature, expected in (('image', 'enhancer:drawn'), ('video', '')):
            with self.subTest(nature=nature), override_settings(MEDIA_ROOT=self.tmp):
                e = Enhancement.objects.create(user=self.user, media_type=nature, denoise=True,
                                               ai_model='enhancer:RealESRGANx4', upscale_factor=4)
                e.input_file.save('photo.png', ContentFile(b'0' * 16), save=True)
                seen = {}

                def fake_route(input_path, output_path, output_format=None, options=None, **_):
                    seen.update(options)
                    open(output_path, 'wb').close()
                    return {}

                ctx = _Ctx(e)
                asked = mock.patch.object(ctx, 'ensure_model', create=True)
                with asked as ensure, \
                        mock.patch(f'wama.enhancer.backends.media_backend.enhance_{nature}',
                                   fake_route), \
                        mock.patch('wama.common.backends.ai_upscaler.image_denoiser',
                                   return_value='enhancer:drawn'):
                    res = tasks._enhance_media(e, ctx)
                self.assertEqual(expected, seen['denoise'])
                self.assertEqual([expected] if expected else [],
                                 [c.args[0] for c in ensure.call_args_list])
                self.assertEqual(['enhancer:RealESRGANx4'] + ([expected] if expected else []),
                                 res['models'])

    def test_the_audio_glue_declines_the_nfe_from_the_slider_when_the_engine_was_auto(self):
        from wama.enhancer import tasks
        with override_settings(MEDIA_ROOT=self.tmp):
            ae = AudioEnhancement.objects.create(user=self.user, engine='auto', quality_intent=95)
            ae.input_file.save('voice.wav', ContentFile(b'RIFF' + b'\0' * 16), save=True)
            seen = {}

            def fake_route(input_path, output_path, output_format=None, options=None,
                           progress_callback=None):
                seen.update(options)
                with open(output_path, 'wb') as f:
                    f.write(b'wav')
                return output_path

            # The model drawn HAS a quality setting (`reads_quality`, read on its backend's work
            # method — measured apart : `AudioQualityIsReadOnTheBackendTest`).
            with mock.patch('wama.enhancer.backends.audio_backend.enhance_audio', fake_route), \
                    mock.patch('wama.enhancer.utils.auto_model.reads_quality', return_value=True), \
                    mock.patch('wama.enhancer.utils.auto_model.resolve_audio_engine',
                               return_value='enhancer:resemble'):   # a KEY since route F4b ⑤
                res = tasks._enhance_audio(ae, _Ctx(ae))
        # The route receives the model's KEY (2026-12-02 : its engine is reached through it, no
        # engine is named) ; the NFE still declines from the slider.
        self.assertEqual((seen['model'], seen['quality']), ('enhancer:resemble', 128))
        self.assertNotIn('engine', seen)
        self.assertTrue(res['fields']['output_file'].endswith('_resemble.wav'))
        self.assertEqual(res['models'], ['enhancer:resemble'])


class AudioQualityIsReadOnTheBackendTest(SimpleTestCase):
    """2026-12-02 : « this model has a quality setting » was `model_id(engine) == 'resemble'`. It
    is read on the work method of the backend that SERVES the model — a new `audio-enhance` model
    gets it, or not, from what its backend names."""

    def _reads(self, served):
        from wama.enhancer.utils.auto_model import reads_quality
        with mock.patch('wama.common.backends.manager.backend_for_key', return_value=served):
            return reads_quality('enhancer:whatever')

    def test_it_follows_the_backend_s_work_method(self):
        from wama.common.backends.audio_enhancer import (DeepFilterNetBackend,
                                                         ResembleEnhanceBackend)
        self.assertTrue(self._reads(ResembleEnhanceBackend))
        self.assertFalse(self._reads(DeepFilterNetBackend))
        self.assertFalse(self._reads(None), 'a model nothing serves has no setting')

    def test_the_route_rejects_auto_and_hands_the_key_to_the_door(self):
        from wama.enhancer.backends import audio_backend
        with self.assertRaisesRegex(ValueError, 'Aucun modèle audio'):
            audio_backend.enhance_audio('in.wav', 'out.wav', options={'model': 'auto'})
        seen = {}

        def door(model, work_audio, output_path, **kwargs):
            seen.update(model=model, **kwargs)
            with open(output_path, 'wb') as f:
                f.write(b'wav')
        import tempfile
        with tempfile.TemporaryDirectory() as root, \
                mock.patch('wama.common.backends.audio_enhancement_base.restore_audio', door):
            out = os.path.join(root, 'out.wav')
            audio_backend.enhance_audio('in.wav', out, options={
                'model': 'huggingface:org/some-restorer', 'mode': 'both', 'quality': None})
        self.assertEqual('huggingface:org/some-restorer', seen['model'])
        self.assertEqual('both', seen['mode'])
        self.assertNotIn('quality', seen, 'an unset setting is not handed over')


class SchemaCarriesTheSliderTest(SimpleTestCase):

    def test_both_branches_serve_auto_and_condition_their_slider_on_it(self):
        from wama.common.utils.auto_model import intent_field_for
        from wama.enhancer.params import AUDIO_PARAMS_JSON, MEDIA_PARAMS_JSON
        for schema, model_field in ((MEDIA_PARAMS_JSON, 'ai_model'), (AUDIO_PARAMS_JSON, 'engine')):
            by_name = {p['name']: p for p in schema}
            self.assertTrue(by_name[model_field]['options_auto'], model_field)
            self.assertEqual(by_name['quality_intent']['type'], 'intent')
            self.assertEqual(by_name['quality_intent']['show_if'],
                             {'field': model_field, 'equals': 'auto'})
        self.assertEqual(intent_field_for('enhancer'), 'quality_intent')
        by_name = {p['name']: p for p in MEDIA_PARAMS_JSON}
        self.assertEqual(by_name['upscale_factor']['show_if'], {'field': 'ai_model', 'equals': 'auto'})


class ViewsCarryTheSliderTest(TestCase):

    def setUp(self):
        from django.contrib.auth.models import Group

        from wama.accounts.permissions import GROUP_PREFIX
        # `AppAccessMiddleware` redirige (302) tout compte sans le rôle de l'app : le test
        # franchit le portier, il ne le contourne pas (l'enhancer = rôle `communication`,
        # cf. `accounts/permissions.APP_ACCESS` et tests_import_contract).
        self.user = get_user_model().objects.create_user('enh_views', password='x')
        group, _ = Group.objects.get_or_create(name=f'{GROUP_PREFIX}communication')
        self.user.groups.add(group)
        self.client.force_login(self.user)

    def test_the_media_settings_view_writes_the_slider_the_factor_and_auto(self):
        from django.urls import reverse
        e = Enhancement.objects.create(user=self.user, media_type='image', ai_model='BSRGANx2')
        r = self.client.post(reverse('enhancer:update_settings', args=[e.pk]),
                             {'ai_model': 'auto', 'upscale_factor': '2', 'quality_intent': '77'})
        self.assertEqual(r.status_code, 200, r.content)
        e.refresh_from_db()
        self.assertEqual((e.ai_model, e.upscale_factor, e.quality_intent), ('auto', 2, 77))
        self.client.post(reverse('enhancer:update_settings', args=[e.pk]), {'quality_intent': ''})
        e.refresh_from_db()
        self.assertIsNone(e.quality_intent, 'posé vide = curseur effacé (cascade → réglage d\'app)')

    def test_the_audio_settings_view_writes_the_slider_and_the_output_format(self):
        from django.urls import reverse
        ae = AudioEnhancement.objects.create(user=self.user)
        r = self.client.post(reverse('enhancer:audio_update', args=[ae.pk]),
                             {'engine': 'auto', 'quality_intent': '12', 'output_format': 'mp3'})
        self.assertEqual(r.status_code, 200, r.content)
        ae.refresh_from_db()
        self.assertEqual((ae.engine, ae.quality_intent, ae.output_format), ('auto', 12, 'mp3'))


class PanelDefaultsAreTheColumnDefaultsTest(TestCase):
    """The schema declares the defaults of its columns (2026-10-11, generated panel).

    A setting rendered from the schema starts from its declared default, and « Réinitialiser »
    (`WamaParams.applyDefaults`) puts it back: without one, the generated panel offered the first
    option (NFE 32 instead of 64) and the reset emptied the model select. Measured in the browser
    on the enhancer's generated panel."""

    def test_every_setting_with_a_column_states_that_column_default(self):
        from wama.enhancer.models import AudioEnhancement
        from wama.enhancer.params import AUDIO_PARAMS, MEDIA_PARAMS
        for model, params in ((Enhancement, MEDIA_PARAMS), (AudioEnhancement, AUDIO_PARAMS)):
            fields = {f.name: f for f in model._meta.concrete_fields}
            checked = 0
            for p in params:
                if p.name not in fields or 'panel' not in (p.contexts or ()):
                    continue
                # The quality slider's column is NULLABLE by design: null = inherit the cascade
                # (`auto_model.quality_intent_of`), the slider shows its 50 meanwhile.
                if p.type == 'intent':
                    continue
                checked += 1
                with self.subTest(model=model.__name__, setting=p.name):
                    self.assertEqual(str(fields[p.name].get_default()), str(p.default))
            self.assertGreaterEqual(checked, 3, model.__name__)   # nothing silently skipped
