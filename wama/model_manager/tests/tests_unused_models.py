"""Un modèle que plus rien n'utilise est PROPOSÉ à la désinstallation, jamais désinstallé seul
(`services/unused_models.py`, 2026-12-06 — demande de Fabien, définition validée le même jour).

CE QUI EST PROTÉGÉ : chaque condition empêche à elle seule la proposition (un choix qui le nomme,
un modèle qui en a besoin, un tirage qui le retient, un tirage qui ne le compare pas, un usage
récent, un relevé trop court, un refus récent) ; le tirage simulé énumère le lot et retient les
gagnants de chaque curseur et de chaque budget ; la marque suit le verdict ; une décision refait
les contrôles qui se relisent sans tirage.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, TestCase

from wama.model_manager.models import AIModel
from wama.model_manager.services import unused_models as unused

SERVICE = 'wama.model_manager.services.unused_models'
#: Plus de `UNUSED_AFTER_DAYS` jours après le début du relevé des usages.
LATER = unused.USAGE_TRACKED_SINCE + timedelta(days=unused.UNUSED_AFTER_DAYS + 30)


def _row(key, **extra):
    return AIModel.objects.create(model_key=key, name=key, source=key.split(':')[0],
                                  execution='local', is_downloaded=True, **extra)


def _coverage(pooled=(), drawn=(), dependent=()):
    return {'pooled': set(pooled), 'drawn': set(drawn), 'dependent': set(dependent),
            'drawn_by': {k: 'app.model, curseur 50, 24 Go' for k in drawn}}


def _no_disk_index(case):
    """L'index des snapshots installés se lit sur le disque réel : vide ici."""
    patcher = mock.patch('wama.common.utils.model_locations.installed_snapshots', return_value={})
    patcher.start()
    case.addCleanup(patcher.stop)


class EveryConditionHoldsTheProposalTest(TestCase):

    def setUp(self):
        _no_disk_index(self)
        patcher = mock.patch('wama.model_manager.services.succession.choices_naming',
                             return_value={'cards': {}, 'settings': 0, 'batches': 0})
        self.naming = patcher.start()
        self.addCleanup(patcher.stop)

    def _verdict(self, key, coverage, now=LATER):
        return next(r for r in unused.evaluate(now, coverage) if r['model_key'] == key)

    def test_a_compared_model_never_drawn_named_needed_nor_used_is_proposed(self):
        _row('app:idle')
        verdict = self._verdict('app:idle', _coverage(pooled=['app:idle']))
        self.assertEqual((True, []), (verdict['proposable'], verdict['blockers']))

    def test_a_model_no_draw_compares_has_a_use_that_cannot_be_measured(self):
        _row('app:helper')
        self.assertFalse(self._verdict('app:helper', _coverage())['proposable'])

    def test_a_drawn_model_or_one_drawn_for_an_element_stays(self):
        _row('app:winner')
        _row('app:voiced')
        verdict = self._verdict('app:winner', _coverage(pooled=['app:winner'], drawn=['app:winner']))
        self.assertIn('tiré automatiquement', verdict['blockers'][0])
        self.assertFalse(self._verdict('app:voiced', _coverage(dependent=['app:voiced']))['proposable'])

    def test_a_recent_use_stays_and_an_old_one_does_not(self):
        _row('app:recent', last_used_at=LATER - timedelta(days=10))
        _row('app:old', last_used_at=LATER - timedelta(days=unused.UNUSED_AFTER_DAYS + 1))
        coverage = _coverage(pooled=['app:recent', 'app:old'])
        self.assertFalse(self._verdict('app:recent', coverage)['proposable'])
        self.assertTrue(self._verdict('app:old', coverage)['proposable'])

    def test_a_measure_or_a_learned_duration_counts_as_a_use(self):
        from wama.model_manager.models import ModelRuntimeStat
        _row('app:measured', extra_info={'vram_measured': {'at': (LATER - timedelta(days=3)).isoformat()}})
        _row('app:timed')
        ModelRuntimeStat.objects.create(model_key='app:timed', hardware_fingerprint='cpu')
        coverage = _coverage(pooled=['app:measured', 'app:timed'])
        self.assertFalse(self._verdict('app:measured', coverage)['proposable'])
        # `updated_at` = maintenant : un usage récent au regard d'aujourd'hui.
        self.assertFalse(self._verdict('app:timed', coverage, now=datetime.now(timezone.utc))
                         ['proposable'])

    def test_no_use_noted_proves_nothing_before_the_tracking_has_lasted(self):
        _row('app:young')
        early = unused.USAGE_TRACKED_SINCE + timedelta(days=5)
        verdict = self._verdict('app:young', _coverage(pooled=['app:young']), now=early)
        self.assertIn('usages relevés depuis', verdict['blockers'][0])

    def test_an_old_clue_proves_nothing_before_the_tracking_has_lasted(self):
        """Avant le relevé : une durée apprise ou une mesure ancienne ne dit pas qu'il n'y a pas eu
        d'usage depuis — mesuré le 06/12 : sans cette règle, `reader:doctr` sortait le jour même."""
        early = unused.USAGE_TRACKED_SINCE + timedelta(days=5)
        _row('app:clue', last_used_at=early - timedelta(days=120))
        verdict = self._verdict('app:clue', _coverage(pooled=['app:clue']), now=early)
        self.assertFalse(verdict['proposable'])

    def test_a_stored_choice_that_names_it_keeps_it(self):
        _row('app:chosen')
        self.naming.return_value = {'cards': {'app.model': 2}, 'settings': 1, 'batches': 0}
        verdict = self._verdict('app:chosen', _coverage(pooled=['app:chosen']))
        self.assertEqual(['choisi 3 fois (cards, réglages, lots)'], verdict['blockers'])
        self.naming.assert_called_with('app:chosen')

    def test_a_model_another_one_needs_stays(self):
        _row('app:backbone')
        other = _row('app:lora')
        with mock.patch('wama.model_manager.services.model_installer.weights_dir_of',
                        return_value=Path('/models/backbone')), \
                mock.patch('wama.model_manager.services.model_installer.rows_depending_on',
                           return_value=([], [other])):
            verdict = self._verdict('app:backbone', _coverage(pooled=['app:backbone']))
        self.assertEqual(['nécessaire à app:lora'], verdict['blockers'])

    def test_a_model_an_administrator_kept_is_not_proposed_again_for_a_while(self):
        _row('app:kept', extra_info={unused.KEPT_KEY: {'at': (LATER - timedelta(days=5)).isoformat()}})
        self.assertFalse(self._verdict('app:kept', _coverage(pooled=['app:kept']))['proposable'])

    def test_the_mark_follows_the_verdict(self):
        _row('app:idle')
        _row('app:back', extra_info={unused.UNUSED_KEY: {'at': 'x'}})
        with mock.patch(f'{SERVICE}.draw_coverage', return_value=_coverage(pooled=['app:idle'])):
            report = unused.flag(LATER)
        self.assertEqual((['app:idle'], ['app:back']), (report['proposed'], report['cleared']))
        self.assertEqual(['app:idle'], [m.model_key for m in unused.flagged()])


class TheDecisionChecksAgainTest(TestCase):

    def setUp(self):
        _no_disk_index(self)

    def test_a_model_used_since_its_mark_is_not_uninstalled(self):
        _row('app:idle', extra_info={unused.UNUSED_KEY: {'at': 'x'}},
             last_used_at=LATER - timedelta(days=1))
        with mock.patch('wama.model_manager.services.model_installer.uninstall_model') as uninstall:
            report = unused.decide('app:idle', True, now=LATER)
        self.assertFalse(report['done'])
        self.assertIn('utilisé le', report['reason'])
        uninstall.assert_not_called()
        self.assertFalse(unused.flagged().exists(), 'the mark goes with what made it')

    def test_the_route_saying_no_is_reported(self):
        _row('app:idle', extra_info={unused.UNUSED_KEY: {'at': 'x'}})
        with mock.patch(f'{SERVICE}._cheap_blockers', return_value=[]), \
                mock.patch('wama.model_manager.services.model_installer.uninstall_model',
                           return_value={'ok': False, 'error': 'est chargé en mémoire'}):
            report = unused.decide('app:idle', True, now=LATER)
        self.assertEqual((False, 'est chargé en mémoire'), (report['done'], report['reason']))


class DominatedModelsTest(TestCase):
    """Le second motif (2026-12-19, `WAMA_QUALITE §10.13` décision 6) : un modèle qu'un autre de sa
    tâche bat sur chaque mesure partagée, intervalles disjoints, sans coûter plus, est PROPOSÉ avec
    sa raison — même tiré, même utilisé ; un blocage dur (refus récent) l'en empêche toujours."""

    def setUp(self):
        _no_disk_index(self)
        patcher = mock.patch('wama.model_manager.services.succession.choices_naming',
                             return_value={'cards': {}, 'settings': 0, 'batches': 0})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _measure(self, key, errors, items=6, start=0, dataset=''):
        from itertools import count

        from wama.common.models import ResultEvaluation
        # Un numéro par mesure : `hash()` change à chaque processus, deux cards en partageaient un parfois.
        self.cards = getattr(self, 'cards', None) or count(1)
        for i in range(start, start + items):
            ResultEvaluation.objects.create(
                app='transcriber', object_type='Transcript', object_id=next(self.cards),
                model_key=key, metric='wer', value=errors[i % len(errors)] / 100, direction='lower',
                protocol='text_v2', reference_sha256=f'ref-{dataset}-{i}',
                reference_name=f'{dataset}_test_{i}' if dataset else f'lab_{i}',
                detail={'errors': errors[i % len(errors)], 'reference_length': 100})

    def _pair(self, worse_gb=6.0, better_gb=2.0, worse=(30, 34, 28), better=(10, 12, 9), **kw):
        _row('asr:worse', vram_gb=worse_gb, capabilities={'task': 'transcription'},
             last_used_at=LATER - timedelta(days=2))
        _row('asr:better', vram_gb=better_gb, capabilities={'task': 'transcription'})
        self._measure('asr:worse', worse, **kw)
        self._measure('asr:better', better, **kw)

    def _verdict(self, key):
        coverage = _coverage(pooled=['asr:worse', 'asr:better'], drawn=['asr:worse', 'asr:better'])
        return next(r for r in unused.evaluate(LATER, coverage) if r['model_key'] == key)

    def test_a_dominated_model_is_proposed_with_its_reason_even_drawn_and_used(self):
        self._pair()
        verdict = self._verdict('asr:worse')
        self.assertEqual((True, unused.DOMINATED), (verdict['proposable'], verdict['motive']))
        self.assertIn('dominé par « asr:better »', verdict['reason'])
        self.assertIn('6 éléments communs', verdict['reason'])
        self.assertIn('utilisé le', verdict['reason'], 'its use is SAID, it does not hold')
        self.assertIn('tiré automatiquement', verdict['reason'], 'and so is the draw that keeps it')
        self.assertFalse(self._verdict('asr:better')['proposable'])

    def test_counter_proof_a_better_model_that_costs_more_does_not_dominate(self):
        self._pair(worse_gb=2.0, better_gb=6.0)
        self.assertFalse(self._verdict('asr:worse')['proposable'])

    def test_counter_proof_a_single_common_item_decides_nothing(self):
        """Mesuré le 2026-12-19 : 247 des 278 paires « moins bonnes » ne reposaient que sur un item,
        dont le bootstrap rend un intervalle réduit à un point."""
        self._pair(items=1)
        self.assertFalse(self._verdict('asr:worse')['proposable'])

    def test_counter_proof_indistinguishable_measures_decide_nothing(self):
        self._pair(worse=(10, 30, 12), better=(12, 28, 10))
        self.assertFalse(self._verdict('asr:worse')['proposable'])

    def test_counter_proof_better_on_one_usage_is_not_dominated(self):
        """M5 : l'usage d'une mesure est le jeu de sa référence (`measures.dataset_of_reference`) —
        meilleur en réunion n'est pas meilleur en entretien. Mêlées, les deux mesures le diraient
        dominé (24 contre 12 erreurs sur 12 éléments)."""
        _row('asr:worse', vram_gb=6.0, capabilities={'task': 'transcription'})
        _row('asr:better', vram_gb=2.0, capabilities={'task': 'transcription'})
        self._measure('asr:worse', (40, 44, 38), dataset='meetings')
        self._measure('asr:better', (10, 12, 9), dataset='meetings')
        self._measure('asr:worse', (8, 9, 7), dataset='interviews')
        self._measure('asr:better', (14, 15, 13), dataset='interviews')
        corpus = {'meetings': {'body': {'usage': {'overlap': 'some'}}},
                  'interviews': {'body': {'usage': {'sound': 'field'}}},
                  'faces': {'body': {'benchmarks': ['meetings_val_v1']}}}
        with mock.patch('wama.common.services.datasets.manifests', return_value=corpus):
            self.assertFalse(self._verdict('asr:worse')['proposable'])
            from wama.common.catalog.measures import dataset_of_reference, usage_of
            self.assertEqual('meetings', dataset_of_reference('meetings_test_3'))
            self.assertEqual('', dataset_of_reference('lab_3'))
            # A named BENCH belongs to the set that declares it, before any name prefix.
            self.assertEqual('faces', dataset_of_reference('meetings_val_v1'))
            self.assertEqual({'sound': 'field'}, usage_of('interviews'))
        # The bucket is the declared USAGE : two sets of one usage compare together, a set that
        # declares none stays apart under its name (revérification of 2026-12-19).
        from wama.common.catalog.measures import usage_label
        same = {'a': {'body': {'usage': {'sound': 'field', 'fidelity': 'verbatim'}}},
                'b': {'body': {'usage': {'fidelity': 'verbatim', 'sound': 'field'}}}, 'c': {}}
        self.assertEqual(usage_label('a', same), usage_label('b', same))
        self.assertEqual('c', usage_label('c', same))

    def test_counter_proof_a_shared_usage_too_thin_to_decide_blocks(self):
        """Mesuré le 2026-12-19 : Whisper Large-v3 sortait dominé sur le seul FLEURS, ses deux autres
        jeux partagés (SUMM-RE, CFPP) sautés faute d'éléments. Un usage mesuré ensemble mais trop
        mince ne se saute pas : rien n'y dit que l'autre fait mieux."""
        _row('asr:worse', vram_gb=6.0, capabilities={'task': 'transcription'})
        _row('asr:better', vram_gb=2.0, capabilities={'task': 'transcription'})
        self._measure('asr:worse', (40, 44, 38), dataset='meetings')
        self._measure('asr:better', (10, 12, 9), dataset='meetings')
        self._measure('asr:worse', (8,), items=2, dataset='interviews')
        self._measure('asr:better', (9,), items=2, dataset='interviews')
        corpus = {'meetings': {}, 'interviews': {}}
        with mock.patch('wama.common.services.datasets.manifests', return_value=corpus):
            self.assertFalse(self._verdict('asr:worse')['proposable'])

    def test_an_administrator_who_kept_it_still_holds(self):
        self._pair()
        AIModel.objects.filter(model_key='asr:worse').update(
            extra_info={unused.KEPT_KEY: {'at': (LATER - timedelta(days=5)).isoformat()}})
        self.assertFalse(self._verdict('asr:worse')['proposable'])

    def test_the_decision_rechecks_the_dominance_not_the_use(self):
        self._pair()
        with mock.patch(f'{SERVICE}.draw_coverage',
                        return_value=_coverage(pooled=['asr:worse'], drawn=['asr:worse'])):
            unused.flag(LATER)
        mark = AIModel.objects.get(model_key='asr:worse').extra_info[unused.UNUSED_KEY]
        self.assertEqual(unused.DOMINATED, mark['motive'])
        with mock.patch('wama.model_manager.services.model_installer.uninstall_model',
                        return_value={'ok': True}) as uninstall:
            report = unused.decide('asr:worse', True, now=LATER)
        self.assertTrue(report['done'], report)
        uninstall.assert_called_once()


class TheSimulatedDrawTest(SimpleTestCase):
    """Le lot s'énumère en retirant le gagnant ; chaque curseur et chaque budget gardent le leur."""

    #: Trois modèles : le gros gagne quand il tient, le petit sinon, le moyen jamais.
    SIZES = {'app:big': 20.0, 'app:middle': 12.0, 'app:small': 3.0}

    def _draw(self, domain, user, budget, intent, exclude=()):
        left = [k for k in self.SIZES if k not in exclude]
        if not left:
            return None
        if exclude:                                       # l'énumération du lot
            return left[0]
        fits = [k for k in ('app:big', 'app:small') if self.SIZES[k] <= budget]
        return fits[0] if fits else None

    def test_an_app_s_own_draw_is_never_simulated(self):
        """« auto » `silent` (la règle propre de l'app) et un affinage qui lit un champ de l'élément :
        le tirage commun ne les reproduit pas."""
        fields = [{'name': 'own', 'options_source': 'catalog', 'options_auto': 'silent',
                   'options_query': {'source': 'app'}},
                  {'name': 'voiced', 'options_source': 'catalog', 'options_auto': True,
                   'options_query': {'source': 'app'}, 'options_resolution': {'voice': 'voice'}},
                  {'name': 'common', 'options_source': 'catalog', 'options_auto': True,
                   'options_query': {'source': 'app'}, 'options_resolution': {'priority': ['x']}},
                  # Revérification du 2026-12-20 : un affinage qui ne fait que CLASSER (l'usage de
                  # la card, la famille d'épreuves) laisse « auto » reproductible — sans cette règle,
                  # dix modèles de transcription perdaient tout verdict de retrait (« usage non
                  # mesurable ») dès que le select a déclaré `usage`.
                  {'name': 'ranked', 'options_source': 'catalog', 'options_auto': True,
                   'options_query': {'source': 'app'},
                   'options_resolution': {'usage': 'usage', 'benchmark_family': 'pages'}}]
        with mock.patch('wama.common.sandbox.non_sandbox_apps', return_value=['app']), \
                mock.patch('wama.common.utils.auto_model.catalog_fields', return_value=fields):
            domains = unused._draw_domains()
        self.assertEqual([('own', True), ('voiced', True), ('common', False), ('ranked', False)],
                         [(name, dependent) for _app, name, _d, dependent in domains])
        self.assertEqual(['x'], domains[2][2]['priority'], 'a constant refinement is kept')
        self.assertEqual({'source': 'app'}, domains[3][2], 'a field name never enters the draw')

    def test_several_tasks_are_the_app_s_own_draw_and_a_group_draws_in_each(self):
        """Une liste de plusieurs tâches : l'app tranche « auto » au lancement (l'anonymizer, par la
        couverture des classes) — la prévision se tait, la simulation aussi ; mesuré le 06/12 : sans
        cette règle, 34 détecteurs de l'anonymizer sortaient au 61ᵉ jour. Un « auto » par groupe
        tire dans sa tâche."""
        fields = [{'name': 'several', 'options_source': 'catalog', 'options_auto': True,
                   'options_query': {'source': 'app', 'task': 'detect,segment'}},
                  {'name': 'grouped', 'options_source': 'catalog', 'options_auto': 'group',
                   'options_query': {'source': 'app', 'task': 'music,sfx'}}]
        with mock.patch('wama.common.sandbox.non_sandbox_apps', return_value=['app']), \
                mock.patch('wama.common.utils.auto_model.catalog_fields', return_value=fields):
            domains = unused._draw_domains()
        self.assertEqual([('several', 'detect,segment', True), ('grouped', 'music', False),
                          ('grouped', 'sfx', False)],
                         [(name, d.get('task'), dependent) for _app, name, d, dependent in domains])

    def test_the_pool_and_the_winners(self):
        domains = [('app', 'model', {'source': 'app'}, False), ('app', 'voice', {'source': 'v'}, True)]
        with mock.patch(f'{SERVICE}._draw_domains', return_value=domains), \
                mock.patch(f'{SERVICE}._draw', side_effect=self._draw), \
                mock.patch(f'{SERVICE}.AIModel', create=True), \
                mock.patch('wama.model_manager.models.AIModel.objects') as objects:
            objects.filter.return_value.only.return_value = []
            coverage = unused.draw_coverage(users=[None])
        self.assertEqual(set(self.SIZES), coverage['pooled'])
        self.assertEqual({'app:big', 'app:small'}, coverage['drawn'])
        self.assertEqual(set(self.SIZES), coverage['dependent'])
        self.assertIn('24 Go', coverage['drawn_by']['app:big'])
        self.assertIn('16 Go', coverage['drawn_by']['app:small'])


class UnusedLibrariesTest(TestCase):
    """`unused_libraries` (multi-venv, step 5 — Fabien's agreement of 2026-12-08): a library installed
    in an environment that nothing needs any more is proposed for removal there ; each condition is
    measured, each one alone keeps it."""

    def setUp(self):
        from wama.common.models import Library
        self.lib = Library.objects.create(key='lonely-lib', name='Lonely', pip_spec='lonely-lib==1.0')
        self.now = datetime(2027, 6, 1, tzinfo=timezone.utc)

    def _blockers(self, lib=None, *, modules=frozenset(), imports=frozenset(), needs=None,
                  platform=frozenset(), requirers=None, origin=''):
        from wama.model_manager.services import unused_libraries
        with mock.patch('wama.common.services.library_index.distribution_modules',
                        return_value=frozenset(modules)), \
                mock.patch('wama.model_manager.services.model_installer.library_requirers',
                           return_value=requirers or {'packages': [], 'manifests': []}):
            return unused_libraries.blockers_of(lib or self.lib, 'main', 'lonely-lib', imports=imports,
                                                needs=needs or {}, now=self.now, platform=platform,
                                                origin=origin)

    def test_a_library_nothing_imports_needs_or_requires_is_proposed(self):
        self.assertEqual([], self._blockers(modules={'lonely'}, imports={'other'}))

    def test_each_condition_alone_keeps_it(self):
        self.assertIn('importée', self._blockers(modules={'lonely'}, imports={'lonely'})[0])
        self.assertIn('backend de a:model',
                      self._blockers(needs={'lonely-lib': ['a:model']})[0])
        self.assertIn('requise par torch',
                      self._blockers(requirers={'packages': ['torch'], 'manifests': []})[0])
        self.assertIn('socle', self._blockers(platform=frozenset({'lonely-lib'}))[0])
        self.assertIn('hors index', self._blockers(origin='git https://github.com/o/lonely.git@abc')[0])
        self.lib.vendor = {'repo': 'x/y', 'commit': 'abc'}
        self.assertIn('vendorisée', self._blockers()[0])

    def test_only_environments_wama_runs_are_read_and_an_installation_outside_an_index_is_kept(self):
        """A Windows venv is read, never written (the removal turns it down): proposing there would be
        a dead gesture ; and what came from git, a folder or a local version, the route could not put
        back — the condition 4 bis of the updates (review of 2026-12-08)."""
        import json

        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services import unused_libraries as unused_libs
        with fake_environments(('main', 'linux', {'lonely-lib': '1.0'}),
                               ('win', 'windows', {'lonely-lib': '1.0'})) as root:
            site = root / 'venvs' / 'main' / 'lib' / 'python3.12' / 'site-packages'
            (site / 'lonely_lib-1.0.dist-info' / 'direct_url.json').write_text(json.dumps(
                {'url': 'https://github.com/o/lonely.git',
                 'vcs_info': {'vcs': 'git', 'commit_id': 'a' * 40}}))
            with mock.patch.object(unused_libs, 'imported_modules', return_value=frozenset()), \
                    mock.patch.object(unused_libs, 'model_needs', return_value={}):
                rows = unused_libs.evaluate(self.now)
        self.assertEqual(['main'], [row['environment'] for row in rows])
        self.assertIn('hors index', rows[0]['blockers'][0])

    def test_an_installation_from_the_origin_its_manifest_pins_can_be_put_back(self):
        """2026-12-08 (way (a)): the manifest DECLARES the commit the distribution came from — the route
        can put it back from there, so that origin no longer keeps it. Counter-proof: another commit
        than the declared one still does."""
        import json

        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services import unused_libraries as unused_libs
        for declared, kept in (('a' * 40, False), ('b' * 40, True)):
            with self.subTest(declared=declared):
                self.lib.origin = {'source': 'github', 'repo': 'o/lonely', 'revision': declared}
                self.lib.save()
                with fake_environments(('main', 'linux', {'lonely-lib': '1.0'})) as root:
                    site = root / 'venvs' / 'main' / 'lib' / 'python3.12' / 'site-packages'
                    (site / 'lonely_lib-1.0.dist-info' / 'direct_url.json').write_text(json.dumps(
                        {'url': 'https://github.com/o/lonely.git',
                         'vcs_info': {'vcs': 'git', 'commit_id': 'a' * 40}}))
                    with mock.patch.object(unused_libs, 'imported_modules', return_value=frozenset()), \
                            mock.patch.object(unused_libs, 'model_needs', return_value={}), \
                            mock.patch('wama.model_manager.services.model_installer.library_requirers',
                                       return_value={'packages': [], 'manifests': []}):
                        rows = unused_libs.evaluate(self.now)
                blockers = rows[0]['blockers']
                self.assertEqual(kept, any('hors index' in b for b in blockers), blockers)

    def test_an_administrator_keeps_it_for_a_while_in_that_environment_only(self):
        from wama.model_manager.services.unused_libraries import KEPT_KEY
        self.lib.extra_info = {KEPT_KEY: {'main': {'at': (self.now - timedelta(days=10)).isoformat()}}}
        self.assertIn('gardée', self._blockers()[0])
        self.lib.extra_info = {KEPT_KEY: {'main': {'at': (self.now - timedelta(days=90)).isoformat()}}}
        self.assertEqual([], self._blockers())
        self.lib.extra_info = {KEPT_KEY: {'flux': {'at': self.now.isoformat()}}}
        self.assertEqual([], self._blockers(), 'kept in another environment only')

    def test_the_mark_follows_the_verdict_per_environment_and_unused_environments_are_signalled(self):
        from django.core.cache import cache

        from wama.common.models import Library
        from wama.model_manager.services import unused_libraries as unused_libs
        self.addCleanup(cache.delete, unused_libs.UNUSED_ENVIRONMENTS_CACHE)
        verdicts = [{'library': 'lonely-lib', 'environment': 'main', 'version': '1.0',
                     'blockers': [], 'proposable': True},
                    {'library': 'lonely-lib', 'environment': 'flux', 'version': '1.0',
                     'blockers': ['importée'], 'proposable': False}]
        with mock.patch.object(unused_libs, 'evaluate', return_value=verdicts), \
                mock.patch.object(unused_libs, 'unused_environments', return_value=['flux']):
            report = unused_libs.flag(self.now)
        self.assertEqual(['lonely-lib@main'], report['proposed'])
        marks = Library.objects.get(key='lonely-lib').extra_info[unused_libs.UNUSED_KEY]
        self.assertEqual(['main'], list(marks))
        self.assertEqual(['flux'], cache.get(unused_libs.UNUSED_ENVIRONMENTS_CACHE)['environments'])
        self.assertGreater(unused_libs.UNUSED_ENVIRONMENTS_TTL, 7 * 24 * 3600,
                           'the weekly reading lives until the next one')
        verdicts[0].update(proposable=False, blockers=['importée'])
        with mock.patch.object(unused_libs, 'evaluate', return_value=verdicts), \
                mock.patch.object(unused_libs, 'unused_environments', return_value=[]):
            report = unused_libs.flag(self.now)
        self.assertEqual(['lonely-lib@main'], report['cleared'])
        self.assertNotIn(unused_libs.UNUSED_KEY, Library.objects.get(key='lonely-lib').extra_info)

    def test_a_built_secondary_environment_no_model_runs_in_is_signalled(self):
        from wama.model_manager.services import unused_libraries as unused_libs
        with mock.patch('wama.common.utils.service_supervision.executing_environments',
                        return_value=['main', 'flux', 'busy']), \
                mock.patch('wama.common.utils.service_supervision.reference_environment',
                           return_value='main'), \
                mock.patch('wama.common.services.environment_runner.environment_models',
                           side_effect=lambda env: [] if env != 'busy' else [('row', 'exe')]):
            self.assertEqual(['flux'], unused_libs.unused_environments())
