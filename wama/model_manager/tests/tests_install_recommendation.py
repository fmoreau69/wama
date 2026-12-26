"""The install RECOMMENDATION is computed once, server side, for the page and the assistant
(2026-10-29, Fabien: « régler le problème à l'installation une seule fois pour tout le monde »).

Lived case: olmOCR-2's dialog lists full BF16 weights, an FP8 repository (needs the
`compressed-tensors` library, absent), an Apple MLX repository and a GGUF run by Ollama. The page
preselected « the first quantised variant of 20 GB at most » — the MLX one, which nothing reads on
this machine — and the assistant had no recommendation at all.
"""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from wama.model_manager.models import AIModel
from wama.model_manager.services import prospector as p

FP8 = 'allenai/olmOCR-2-7B-1025-FP8'
MLX = 'mlx-community/olmOCR-2-7B-1025-mlx-8bit'
GGUF = 'someone/olmOCR-2-7B-1025-GGUF'
ABSENT = ['wama_package_absent_for_this_test']


def _olmocr2(disk_gb=16.6, fp8_method='compressed-tensors', family=(), weights=None):
    """`family` : la famille de l'auteur DÉJÀ lue (aucun réseau) ; None = jamais lue.
    `weights` : le poids par composant DÉJÀ relevé (aucun réseau) ; par défaut, un relevé sans
    rien à peser — les poids pleins s'estiment alors par le poids du dépôt."""
    fp8 = {'repo_id': FP8, 'disk_gb': 10.0, 'downloads': 900,
           'files': [{'file': 'model-00001-of-00002.safetensors', 'gb': 5.0}]}
    if fp8_method is not None:
        fp8['quant_method'] = fp8_method
    return AIModel.objects.create(
        model_key='proposed:hf:allenai/olmOCR-2-7B-1025', name='olmOCR-2-7B-1025',
        model_type='ocr', source='huggingface', is_proposed=True, proposal_kind='update',
        platform_ref='huggingface:allenai/olmOCR-2-7B-1025', disk_gb=disk_gb,
        capabilities={'task': 'ocr'},
        extra_info={'weights': dict(weights or {'empty': True}), 'prospect': {
            'spec': {'kind': 'hf', 'ref': 'allenai/olmOCR-2-7B-1025', 'category': 'ocr',
                     'task': 'ocr'},
            'own_gguf': [],
            'quant_variants': [
                fp8,
                {'repo_id': MLX, 'disk_gb': 8.4, 'downloads': 300,
                 'files': [{'file': 'model.safetensors', 'gb': 8.4}]},
                {'repo_id': GGUF, 'disk_gb': 9.4, 'downloads': 500,
                 'files': [{'file': 'olmOCR-2-7B-1025-Q8_0.gguf', 'gb': 8.1},
                           {'file': 'mmproj-F16.gguf', 'gb': 1.3}]}],
            **({} if family is None else {'family': list(family)})}})


def _empty_card(card_gb=24.0):
    """Une carte VIDE de `card_gb` — son total ET son relevé : `fits_alone` juge sur ce qu'elle
    peut libérer (2026-11-05), que figer le seul total laissait lire sur la carte de l'hôte."""
    from contextlib import ExitStack
    stack = ExitStack()
    stack.enter_context(patch('wama.common.services.resource_governor.total_vram_gb',
                              return_value=card_gb))
    stack.enter_context(patch('wama.common.services.system_monitor.SystemMonitor.get_gpu_info',
                              return_value=[{'memory_free_gb': card_gb, 'memory_used_gb': 0.0}]))
    return stack


def _options(cand, packages=ABSENT, card_gb=24.0, family=()):
    """`family` : ce que le Hub rendrait pour la famille de l'auteur — aucun réseau ici."""
    with _empty_card(card_gb), patch.object(p, '_quant_packages', return_value=packages), \
            patch.object(p, 'family_members', return_value=None if family is None else list(family)):
        return p.install_options(cand)


def _by_ref(res):
    return {(o['ref'], o['file']): o for o in res['options']}


class TheOptionsSayWhatRunsHereTest(TestCase):

    def test_an_apple_mlx_variant_does_not_run_and_says_why(self):
        mlx = _by_ref(_options(_olmocr2()))[(MLX, None)]
        self.assertFalse(mlx['runnable'])
        self.assertIn('mlx', mlx['reason'])

    def test_a_quantisation_without_its_library_does_not_run_and_names_it(self):
        fp8 = _by_ref(_options(_olmocr2()))[(FP8, None)]
        self.assertFalse(fp8['runnable'])
        self.assertIn('compressed-tensors', fp8['reason'])
        self.assertIn(ABSENT[0], fp8['reason'])

    def test_the_same_quantisation_runs_once_its_library_is_there(self):
        # Counter-check: the verdict reads the library, not the repository name.
        fp8 = _by_ref(_options(_olmocr2(), packages=[]))[(FP8, None)]
        self.assertTrue(fp8['runnable'])
        self.assertEqual('', fp8['reason'])

    def test_a_gguf_run_by_ollama_and_the_full_weights_run(self):
        options = _by_ref(_options(_olmocr2()))
        self.assertTrue(options[(GGUF, 'olmOCR-2-7B-1025-Q8_0.gguf')]['runnable'])
        self.assertTrue(options[('allenai/olmOCR-2-7B-1025', None)]['runnable'])

    def test_an_unknown_quantisation_condemns_nothing(self):
        # Permissive like `backend_missing`: what is not known does not condemn.
        fp8 = _by_ref(_options(_olmocr2(fp8_method='a-method-transformers-ignores'),
                               packages=None))[(FP8, None)]
        self.assertTrue(fp8['runnable'])


class TheRecommendationIsTheMostPreciseThatFitsTest(TestCase):

    def test_olmocr2_recommends_its_full_weights_not_the_mlx_variant(self):
        res = _options(_olmocr2())
        best = res['options'][res['recommended']]
        self.assertEqual(('full', 'allenai/olmOCR-2-7B-1025'), (best['kind'], best['ref']))
        self.assertTrue(best['fits'])

    def test_weights_too_large_for_the_card_give_way_to_the_largest_that_fits(self):
        res = _options(_olmocr2(disk_gb=54.0), packages=[])
        full = _by_ref(res)[('allenai/olmOCR-2-7B-1025', None)]
        self.assertFalse(full['fits'])
        self.assertIn('ne tient pas', full['vram_note'])
        self.assertNotIn('Ollama', full['vram_note'])
        self.assertEqual(FP8, res['options'][res['recommended']]['ref'])

    def test_an_ollama_option_too_large_still_runs_by_spilling_to_memory(self):
        """2026-12-18 : Ollama spills the layers that do not fit into RAM — the note says so, the
        verdict stays « does not fit » (Qwen 4, 36 GB on a 24 GB card)."""
        res = _options(_olmocr2(), card_gb=4.0)
        gguf = _by_ref(res)[(GGUF, 'olmOCR-2-7B-1025-Q8_0.gguf')]
        self.assertEqual((False, True), (gguf['fits'], gguf['runnable']))
        self.assertIn('Ollama en versera une partie en mémoire vive', gguf['vram_note'])

    def test_nothing_fits_recommends_the_lightest_that_runs(self):
        res = _options(_olmocr2(disk_gb=54.0), card_gb=4.0)
        best = res['options'][res['recommended']]
        self.assertEqual('olmOCR-2-7B-1025-Q8_0.gguf', best['file'])

    def test_at_equal_weight_the_candidates_own_repository_beats_a_third_party_copy(self):
        """2026-12-23 (Gemma 4 31B QAT) : the official GGUF of Google (16.4 GB) gave the
        recommendation to a copy republished by a third party (16.1 GB) because neither fits the
        card alone. At equal weight (to the GB) the candidate's own repository wins, fitting or not ;
        a lighter copy by a whole GB still wins when nothing fits — the only chance to fit."""
        def option(ref, gb, own, fits, downloads=0):
            return {'ref': ref, 'file': 'x.gguf', 'disk_gb': gb, 'kind': 'variant_file', 'own': own,
                    'runnable': True, 'fits': fits, 'downloads': downloads}
        for fits in (False, True):
            with self.subTest(fits=fits):
                options = [option('copy/gemma', 16.1, False, fits, downloads=900),
                           option('google/gemma', 16.4, True, fits)]
                self.assertEqual(1, p.recommended_option(options))
        options = [option('copy/gemma', 14.9, False, False), option('google/gemma', 16.4, True, False)]
        self.assertEqual(0, p.recommended_option(options))
        # The own flag is set by `install_options` for the candidate's repository only.
        res = _options(_olmocr2())
        self.assertEqual({('allenai/olmOCR-2-7B-1025', True), (FP8, False), (MLX, False), (GGUF, False)},
                         {(o['ref'], o['own']) for o in res['options']})

    def test_without_a_gpu_nothing_is_said_to_fit(self):
        # The governor's rule (`fits_alone`): no card, no conclusion — never « 24 GB assumed ».
        res = _options(_olmocr2(), card_gb=0.0)
        self.assertEqual({None}, {o['fits'] for o in res['options']})

    def test_an_option_that_does_not_run_is_never_recommended(self):
        res = _options(_olmocr2(disk_gb=54.0), card_gb=12.0)
        self.assertTrue(res['options'][res['recommended']]['runnable'])

    #: `flux-3-image-klein-base`, mesuré le 2026-11-11 : 40,3 Go de dépôt (copie monofichier et
    #: précisions publiées en plus) pour 18,9 Go de composants.
    FLUX3_LIKE = {'components': {'text_encoder': 8.27, 'transformer': 10.32, 'vae': 0.31},
                  'total_gb': 18.9, 'largest_gb': 10.32, 'source': 'repo'}

    def test_full_weights_are_weighed_by_their_components_not_by_the_repository(self):
        cand = _olmocr2(disk_gb=40.3, weights=self.FLUX3_LIKE)
        res = _options(cand, packages=[])
        full = _by_ref(res)[('allenai/olmOCR-2-7B-1025', None)]
        self.assertEqual((18.9, True), (full['vram_estimated_gb'], full['fits']))
        self.assertEqual('full', res['options'][res['recommended']]['kind'],
                         "the original weights fit: a variant must not be preferred to them")
        # Counter-check: the same repository, its components unknown, is judged by its size.
        cand.extra_info['weights'] = {'empty': True}
        cand.save(update_fields=['extra_info'])
        res = _options(cand, packages=[])
        self.assertFalse(_by_ref(res)[('allenai/olmOCR-2-7B-1025', None)]['fits'])
        self.assertEqual(FP8, res['options'][res['recommended']]['ref'])

    def test_full_weights_take_the_peak_of_the_strategy_their_engine_applies(self):
        """The launch guard's rule (`task_skeleton._vram_need`): an engine that OFFLOADS needs its
        largest component, any other the sum — and a candidate no backend serves yet, the sum."""
        cand = _olmocr2(disk_gb=40.3, weights=self.FLUX3_LIKE)
        offloads = type('OffloadingBackend', (), {'OFFLOADS': True})
        with patch('wama.common.backends.manager.backend_for_model', return_value=offloads):
            res = _options(cand, packages=[], card_gb=12.0)
        self.assertEqual((10.3, True), (_by_ref(res)[(cand.hf_repo, None)]['vram_estimated_gb'],
                                        _by_ref(res)[(cand.hf_repo, None)]['fits']))
        res = _options(cand, packages=[], card_gb=12.0)
        self.assertEqual((18.9, False), (_by_ref(res)[(cand.hf_repo, None)]['vram_estimated_gb'],
                                         _by_ref(res)[(cand.hf_repo, None)]['fits']))

    def test_the_components_are_read_once_and_kept(self):
        cand = _olmocr2()
        cand.extra_info.pop('weights')
        cand.save(update_fields=['extra_info'])
        from wama.model_manager.services import model_installer as mi
        with patch.object(mi, 'components_for_spec', return_value=dict(self.FLUX3_LIKE)) as read, \
                patch.object(p, 'remote_precision', return_value=None):
            _options(cand)
            _options(cand)
        self.assertEqual(1, read.call_count)
        cand.refresh_from_db()
        self.assertEqual(18.9, cand.extra_info['weights']['total_gb'])


class TheAuthorsFamilyIsOfferedNeverRecommendedTest(TestCase):
    """2026-11-10 (Fabien : « si je ne précise pas suffisamment ma recherche, je risque d'installer
    un moins bon modèle que le meilleur qui pourrait tenir en VRAM ») : les autres modèles que
    l'auteur relie (`family_members`) sont des OPTIONS, avec leur poids — jamais recommandés par
    lui : la SFT d'ACE-Step (4,8 Go) pèse moins que le turbo (9 Go) qu'elle surpasse."""

    XL = 'allenai/olmOCR-2-XL'

    def _cand(self, members):
        cand = _olmocr2()
        cand.extra_info['prospect']['family'] = members
        cand.save(update_fields=['extra_info'])
        return cand

    def test_a_larger_member_that_fits_is_offered_not_recommended(self):
        res = _options(self._cand([{'repo_id': self.XL, 'disk_gb': 18.0, 'downloads': 5}]),
                       card_gb=48.0)
        member = _by_ref(res)[(self.XL, None)]
        self.assertEqual(('family', True), (member['kind'], member['fits']))
        self.assertEqual('full', res['options'][res['recommended']]['kind'])
        self.assertEqual({'read': True, 'members': 1, 'installed': 0, 'offered': 1, 'fitting': 1},
                         res['family'])

    def test_a_member_is_shown_with_the_peak_of_its_components(self):
        """Same rule as the full weights (2026-11-11): a 40 GB repository whose components weigh
        18.9 GB fits a 24 GB card — « repository × 1.2 » said 48 GB."""
        member = _by_ref(_options(self._cand([{'repo_id': self.XL, 'disk_gb': 40.0,
                                               'vram_gb': 18.9}])))[(self.XL, None)]
        self.assertEqual((18.9, True), (member['vram_estimated_gb'], member['fits']))

    def test_an_installed_member_is_counted_not_offered(self):
        AIModel.objects.create(model_key=f'huggingface:{self.XL}', name='xl', model_type='ocr',
                               source='huggingface', is_downloaded=True,
                               platform_ref=f'huggingface:{self.XL}')
        res = _options(self._cand([{'repo_id': self.XL, 'disk_gb': 18.0, 'downloads': 5}]))
        self.assertNotIn((self.XL, None), _by_ref(res))
        self.assertEqual((1, 0), (res['family']['installed'], res['family']['offered']))

    def test_a_silent_hub_freezes_no_family(self):
        cand = _olmocr2(family=None)
        res = _options(cand, family=None)
        self.assertFalse(res['family']['read'])
        cand.refresh_from_db()
        self.assertNotIn('family', cand.extra_info['prospect'])

    def test_a_chosen_member_installs_under_its_own_name(self):
        cand = self._cand([{'repo_id': self.XL, 'disk_gb': 18.0}])
        spec = p.spec_for_choice(cand, self.XL, None)
        self.assertEqual(self.XL, spec['ref'])
        self.assertNotIn('family', spec, "un autre modèle : pas rangé avec les poids du candidat")
        self.assertIsNone(p.spec_for_choice(cand, 'someone/not-offered', None))


class FamilyMembersAreWhatTheAuthorLinksTest(SimpleTestCase):
    """`family_members` : les dépôts que la FICHE de l'auteur cite et ceux de ses collections qui
    contiennent le modèle, restreints à ses dépôts de la même tâche, sans quantisations ni
    reconditionnements d'un membre. Cas réel d'ACE-Step (mesuré le 2026-11-10)."""

    README = ('| [acestep-v15-base](https://huggingface.co/ACE-Step/acestep-v15-base) |\n'
              '| [sft](https://huggingface.co/ACE-Step/acestep-v15-sft) |\n'
              'https://huggingface.co/collections/ACE-Step/ace-step-15 '
              'https://huggingface.co/spaces/ACE-Step/demo https://huggingface.co/other/acestep-fork')

    def _api(self):
        def model(repo, downloads=1):
            return SimpleNamespace(id=repo, downloads=downloads, likes=0)
        api = SimpleNamespace()
        api.model_info = lambda repo, **kw: SimpleNamespace(id=repo, pipeline_tag='text-to-audio')
        api.list_models = lambda **kw: iter([
            model('ACE-Step/Ace-Step1.5', 96000), model('ACE-Step/acestep-v15-base', 5900),
            model('ACE-Step/acestep-v15-sft', 5400), model('ACE-Step/acestep-v15-xl-sft', 10000),
            model('ACE-Step/acestep-v15-xl-sft-diffusers', 2700),
            model('ACE-Step/acestep-v15-sft-GGUF', 100)])
        item = lambda repo: SimpleNamespace(item_id=repo, item_type='model')  # noqa: E731
        xl = SimpleNamespace(slug='ACE-Step/xl-1', items=[item('ACE-Step/acestep-v15-xl-sft')])
        api.list_collections = lambda **kw: iter([xl])
        api.get_collection = lambda slug: SimpleNamespace(
            items=[item('ACE-Step/acestep-v15-xl-sft'), item('ACE-Step/acestep-v15-xl-sft-diffusers')])
        return api

    def _members(self, repo, readme=README, status=200):
        with patch.object(p, 'hub_raw_file', return_value=SimpleNamespace(status_code=status,
                                                                          text=readme)):
            return p.family_members(repo, api=self._api())

    def test_the_card_links_of_the_same_author_and_task(self):
        self.assertEqual(['ACE-Step/acestep-v15-base', 'ACE-Step/acestep-v15-sft'],
                         [m['repo_id'] for m in self._members('ACE-Step/Ace-Step1.5')])

    def test_a_collection_holding_the_model_adds_its_members_but_not_their_repacks(self):
        members = [m['repo_id'] for m in self._members('ACE-Step/acestep-v15-sft',
                                                       readme='see huggingface.co/ACE-Step/acestep-v15-xl-sft')]
        self.assertEqual(['ACE-Step/acestep-v15-xl-sft'], members,
                         "le dépôt -diffusers reconditionne la XL-SFT : il n'est pas un membre")

    def test_an_unread_card_says_so(self):
        """Contre-épreuve : un Hub muet rend None (rien n'est figé), pas une famille vide."""
        self.assertIsNone(self._members('ACE-Step/Ace-Step1.5', status=503))


class TheQuantisationIsReadOnceTest(TestCase):

    def test_it_is_read_from_the_hub_once_and_kept(self):
        cand = _olmocr2(fp8_method=None)
        with patch.object(p, '_quant_method', return_value='compressed-tensors') as read:
            _options(cand)
            _options(cand)
        self.assertEqual([FP8], [c.args[0] for c in read.call_args_list])
        cand.refresh_from_db()
        fp8 = next(v for v in cand.extra_info['prospect']['quant_variants'] if v['repo_id'] == FP8)
        self.assertEqual('compressed-tensors', fp8['quant_method'])

    def test_a_silent_hub_freezes_nothing(self):
        cand = _olmocr2(fp8_method=None)
        with patch.object(p, '_quant_method', return_value=None):
            _options(cand)
        cand.refresh_from_db()
        fp8 = next(v for v in cand.extra_info['prospect']['quant_variants'] if v['repo_id'] == FP8)
        self.assertNotIn('quant_method', fp8)


class WhichRepositoriesAreReadTest(SimpleTestCase):

    def test_only_a_repository_that_calls_itself_quantised_is_read(self):
        self.assertTrue(p._reads_quant_method(FP8, [{'file': 'model.safetensors', 'gb': 5}]))
        self.assertFalse(p._reads_quant_method('allenai/olmOCR-2-7B-1025', None))
        self.assertFalse(p._reads_quant_method(MLX, None), 'another engine: already condemned')
        self.assertFalse(p._reads_quant_method(GGUF, None))

    def test_a_marker_is_a_word_not_a_substring(self):
        self.assertTrue(p._has_marker('mlx-community/olmocr-2-mlx-8bit', 'mlx'))
        self.assertFalse(p._has_marker('someone/complexmlxity-7b', 'mlx'))


class TheInstallRouteHoldsTheSameRuleTest(TestCase):

    def test_a_choice_that_would_not_run_is_refused_with_its_reason(self):
        from wama.model_manager.services import model_installer as mi
        cand = _olmocr2()
        with _empty_card(), \
                patch.object(p, '_quant_packages', return_value=ABSENT), \
                patch.object(mi, 'dispatch_install') as dispatch:
            out = mi.request_install(cand.model_key, variant_ref=MLX)
        dispatch.assert_not_called()
        self.assertEqual('not_runnable', out['reason'])
        self.assertIn('mlx', out['error'])

    def test_the_recommended_choice_is_installed(self):
        # Counter-check: the full weights the recommendation names do start.
        from wama.model_manager.services import model_installer as mi
        cand = _olmocr2()
        with _empty_card(), \
                patch.object(p, '_quant_packages', return_value=ABSENT), \
                patch.object(mi, 'dispatch_install', return_value=SimpleNamespace(id='t')), \
                patch.object(mi, 'disk_space_guard', return_value=None):
            out = mi.request_install(cand.model_key, variant_ref=cand.hf_repo)
        self.assertTrue(out['started'])

    def test_the_refusal_to_choose_names_the_recommendation(self):
        from wama.model_manager.services import model_installer as mi
        cand = _olmocr2()
        with _empty_card(), \
                patch.object(p, '_quant_packages', return_value=ABSENT), \
                patch.object(mi, 'dispatch_install') as dispatch:
            out = mi.request_install(cand.model_key)
        dispatch.assert_not_called()
        self.assertEqual('variant_required', out['reason'])
        self.assertIn('Recommandé : variant_ref=allenai/olmOCR-2-7B-1025', out['error'])

    def test_the_assistant_receives_the_recommendation_of_the_page(self):
        from django.contrib.auth import get_user_model
        from wama import tool_api
        cand = _olmocr2()
        user = get_user_model().objects.create_superuser('install_recommendation', password='x')
        with _empty_card(), \
                patch.object(p, '_quant_packages', return_value=ABSENT):
            out = tool_api.get_install_options(user, cand.model_key)
        best = out['options'][out['recommended']]
        self.assertEqual(('full', True), (best['kind'], best['runnable']))
        mlx = next(o for o in out['options'] if o['ref'] == MLX)
        self.assertEqual(False, mlx['runnable'])

    def test_without_a_choice_the_assistant_reads_what_will_be_pulled_and_the_guard_verdict(self):
        """2026-12-05 (qwen4) : an Ollama proposal has no option — the answer gave the free space only,
        and the assistant invented « ~20 Go » for 34.4 Go that the disk guard would have refused."""
        from django.contrib.auth import get_user_model
        from wama import tool_api
        from wama.model_manager.services import ollama_registry
        cand = AIModel.objects.create(
            model_key='proposed:ollama:qwen4:latest', name='qwen4:latest', model_type='llm',
            source='ollama', is_proposed=True, platform_ref='ollama:qwen4:latest',
            extra_info={'prospect': {'spec': {'kind': 'ollama', 'ref': 'qwen4:latest'}}})
        user = get_user_model().objects.create_superuser('install_pulls', password='x')
        disk = {'free_gb': 43.3, 'drive': 'D:'}
        from wama.model_manager.services import model_installer as mi
        # (size, space the replaced model frees, guard verdict) — the guard's own path, replacement included.
        for size, reclaim, passes in ((34.44, 0.0, False), (20.0, 0.0, True), (34.44, 22.2, True)):
            with patch.object(ollama_registry, 'size_gb', return_value=size) as asked, \
                    patch.object(ollama_registry, 'every_tag', return_value=None), \
                    patch.object(mi, 'replaced_model', return_value=('qwen3.6:35b' if reclaim else None, reclaim)), \
                    patch('wama.common.services.system_monitor.SystemMonitor.get_disk_info', return_value=disk):
                pulls = tool_api.get_install_options(user, cand.model_key)['pulls']
            asked.assert_called_with('qwen4', 'latest')
            self.assertEqual(('qwen4:latest', round(size, 1), round(43.3 + reclaim - size, 1), passes),
                             (pulls['ref'], pulls['disk_gb'], pulls['left_gb'], pulls['passes']))
            self.assertEqual(not passes, 'refusal' in pulls, 'a refusal is said in the words of the guard')
        with patch.object(ollama_registry, 'size_gb', return_value=None), \
                patch.object(ollama_registry, 'every_tag', return_value=None):
            self.assertNotIn('pulls', tool_api.get_install_options(user, cand.model_key), 'unknown is not guessed')

    def test_an_absent_catalogue_model_says_its_size_to_the_page_and_to_the_assistant(self):
        """2026-12-26 : the dialog opens from any model menu, on a row whose weights are DECLARED — no
        variant to choose, but its size and the guard's verdict, the same for the page and the tool
        (which answered « aucune proposition » for a model it could install)."""
        from django.contrib.auth import get_user_model
        from wama import tool_api
        from wama.common.utils.model_locations import models_root
        AIModel.objects.create(
            model_key='imager:absent', name='Absent', model_type='diffusion', source='imager', disk_gb=30.0,
            platform_ref='huggingface:org/absent', capabilities={'task': 'text-to-image'},
            extra_info={'install_dir': str(models_root() / 'diffusion' / 'absent')})
        user = get_user_model().objects.create_superuser('absent_pulls', password='x')
        self.client.force_login(user)
        with patch('wama.common.services.system_monitor.SystemMonitor.get_disk_info',
                   return_value={'free_gb': 500.0, 'drive': 'D:'}):
            said = tool_api.get_install_options(user, 'imager:absent')
            page = self.client.get('/model-manager/api/prospect/install/options/',
                                   {'model_id': 'imager:absent'}).json()
        self.assertEqual((False, [], 30.0, 470.0, True),
                         (said['choice'], said['options'], said['pulls']['disk_gb'], said['pulls']['left_gb'],
                          said['pulls']['passes']))
        self.assertEqual((False, 30.0), (page['choice'], page['pulls']['disk_gb']))


class ThePagePreselectsTheServerRecommendationTest(SimpleTestCase):

    def test_the_page_reads_recommended_and_no_longer_its_own_threshold(self):
        # The dialog left the page for the common brick (2026-12-26): any model menu opens it.
        page = (Path(__file__).resolve().parents[2] / 'common' / 'static' / 'common' / 'js'
                / 'wama-model-install.js').read_text(encoding='utf-8')
        self.assertIn('Number.isInteger(opts.recommended) ? opts.recommended', page)
        # What the download does NOT do is said before the click (2026-12-03): the server's steps.
        self.assertIn('after.map(esc)', page)
        self.assertNotIn('o.disk_gb <= 20', page)
        self.assertIn("var off = o.runnable === false;", page)
        self.assertIn("(off ? ' disabled' : '')", page)
