"""Modes du runner nocturne — le mode « sans GPU » est-il RÉEL ?

⚠⚠ POURQUOI CE FICHIER (2026-09-06, question de Fabien : « on a normalement des modes dans les
tests nocturnes pour n'effectuer que des parties des tests, notamment pour écarter les tests
mettant en œuvre le GPU. On est ok ? »).

La réponse mesurée était **non, pas vraiment** : `Scenario.vram_gb` était déclaré sur chaque
scénario depuis l'origine — commenté « info de planification » — et **lu par personne**. Aucun
filtre ne s'en servait. L'exclusion du GPU reposait entièrement sur le fait de SAVOIR que les
étages `model_loaded` et `output` sont les étages GPU, et sur la discipline de passer
`--stage ui`.

*Un champ qui a l'air d'une garde sans en être une est pire qu'un champ absent : il fait croire
que la protection existe.* Ces tests sont ce qui empêche la garde de redevenir décorative.
"""

from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from wama.common.services import nightly_tests


class ModeSansGpuTest(SimpleTestCase):
    """Le plafond de VRAM filtre-t-il RÉELLEMENT, et le dit-il ?"""

    def setUp(self):
        # Registre isolé : on ne dépend pas de ce que les apps enregistrent (le parc bouge),
        # et on ne laisse rien derrière. Trois scénarios suffisent à couvrir les trois cas.
        self._registre = nightly_tests.REGISTRY
        nightly_tests.REGISTRY = []
        for ident, vram in (('t.cpu', 0.0), ('t.leger', 1.0), ('t.lourd', 10.0)):
            nightly_tests.register(
                id=ident, app='t', stage='ui', description=f'témoin {ident}',
                run=lambda ctx: (True, 'témoin'), vram_gb=vram,
            )

    def tearDown(self):
        nightly_tests.REGISTRY = self._registre

    def _lister(self, *args):
        sortie = StringIO()
        call_command('run_nightly_tests', '--dry-run', *args, stdout=sortie)
        return sortie.getvalue()

    def test_every_id_given_is_played_and_one_that_names_nothing_is_said(self):
        """2026-12-30: with several `--id`, only the last one was kept, silently."""
        text = self._lister('--with-gpu', '--id', 't.cpu', '--id', 't.leger,t.absent')
        self.assertIn('t.cpu (cible', text)
        self.assertIn('t.leger (cible', text)
        self.assertNotIn('t.lourd (cible', text)
        self.assertIn('aucun scénario : t.absent', text)

    def test_par_defaut_les_scenarios_a_vram_sont_ecartes(self):
        """Le défaut est l'EXCLUSION — décision Fabien : le passage nocturne est sans GPU."""
        texte = self._lister()
        self.assertIn('t.cpu', texte)
        self.assertNotIn('t.leger (cible', texte)
        self.assertNotIn('t.lourd (cible', texte)

    def test_l_exclusion_n_est_JAMAIS_silencieuse(self):
        """Une exclusion muette se lit comme une couverture — c'est le faux vert que tout
        `WAMA_VERIFICATION` traque. Le runner doit NOMMER ce qu'il écarte et dire comment
        le rejouer."""
        texte = self._lister()
        self.assertIn('ÉCARTÉ', texte)
        self.assertIn('t.leger', texte)
        self.assertIn('t.lourd', texte)
        self.assertIn('--with-gpu', texte, "le message doit dire comment les jouer")

    def test_avec_gpu_les_reintegre_tous(self):
        texte = self._lister('--with-gpu')
        for ident in ('t.cpu', 't.leger', 't.lourd'):
            self.assertIn(ident, texte)

    def test_un_plafond_intermediaire_trie_par_VRAM_declaree(self):
        """`--max-vram` sert le jour où l'on rouvrira le GPU progressivement : jouer les
        scénarios légers sans les lourds, plutôt que tout ou rien."""
        texte = self._lister('--max-vram', '2')
        self.assertIn('t.cpu', texte)
        self.assertIn('t.leger', texte)
        self.assertNotIn('t.lourd (cible', texte)


class DeclarationVramTest(SimpleTestCase):
    """Hygiène des déclarations sur le registre RÉEL — le filtre ne vaut que ce qu'elles valent.

    ⚠ Ce contrôle ne peut PAS attester qu'un scénario déclaré à 0 ne touche pas le GPU par un
    chemin détourné : le triage VLM d'une batterie UI a provoqué deux crashs hôte le 02/09 en
    étant, lui, parfaitement « sans VRAM déclarée ». La déclaration ENGAGE son auteur ; ce test
    vérifie seulement qu'elle est exploitable.
    """

    def test_toute_declaration_de_vram_est_un_nombre_positif(self):
        from wama.common.services.nightly_tests import REGISTRY, register_examples
        register_examples()
        # ⚠ Un contrôle sur un registre VIDE passe toujours — « 0 FAIL sur du VIDE », piège
        # déjà rencontré deux fois dans ce dépôt (project_backend_capabilities). On exige
        # d'abord d'avoir quelque chose à contrôler.
        self.assertGreater(len(REGISTRY), 50,
                           "registre quasi vide : ce test ne contrôlerait rien")
        fautifs = [s.id for s in REGISTRY
                   if not isinstance(s.vram_gb, (int, float)) or s.vram_gb < 0]
        self.assertEqual([], fautifs,
                         f"vram_gb inexploitable (le filtre les laisserait passer) : {fautifs}")

    def test_les_scenarios_qui_CHARGENT_un_modele_declarent_leur_VRAM(self):
        """Un scénario d'étage `model_loaded` charge un backend par définition : sans VRAM
        déclarée, il passerait dans un passage « sans GPU » sans que rien ne l'arrête.

        ⚠ L'étage `output` n'est PAS soumis à la même exigence, et ce n'est pas un oubli :
        `studio.pipeline.converter` va jusqu'au résultat en ffmpeg pur (CPU), et lui imposer
        une VRAM fictive l'exclurait du passage nocturne sans aucune raison. C'est la CHARGE
        qui décide, pas la profondeur.
        """
        from wama.common.services.nightly_tests import REGISTRY, register_examples
        register_examples()
        etage = [s for s in REGISTRY if s.stage == 'model_loaded']
        self.assertTrue(etage, "aucun scénario `model_loaded` : rien à contrôler ici")
        muets = [s.id for s in REGISTRY if s.stage == 'model_loaded' and not (s.vram_gb or 0)]
        self.assertEqual([], muets,
                         f"étage `model_loaded` sans vram_gb — jouerait en mode sans GPU : {muets}")

    def test_les_gestes_verses_du_bloc_notes_le_13_09_sont_bien_au_registre(self):
        """Les sondes de session qui ont trouvé le bloc d'appariement MORT de l'avatarizer,
        « auto » grisé par une voix clonée et `three.core.js` absent (13/09) vivent désormais
        dans `ui_smoke_matching` — et un module de scénarios qu'on oublie d'ENREGISTRER est
        exactement une sonde qui meurt avec sa session, en plus discret."""
        from wama.common.services.nightly_tests import REGISTRY, register_examples
        register_examples()
        ids = {s.id: s for s in REGISTRY}
        for attendu, app in (('synthesizer.voice_language_matching', 'synthesizer'),
                             ('avatarizer.voice_language_matching', 'avatarizer'),
                             ('media_library.natures_3d', 'media_library')):
            self.assertIn(attendu, ids, f'{attendu} absent du registre nocturne')
            self.assertEqual(ids[attendu].app, app)
            self.assertEqual(ids[attendu].stage, 'ui')

    def test_les_gestes_de_MENU_verses_le_14_09_sont_bien_au_registre(self):
        """Question de Fabien (14/09) : « tu as ajouté tous les tests nécessaires, y compris pour
        les menus contextuels ? » — le comportement n'était attesté que par une sonde de session.
        Versés dans `ui_smoke_menus` ; un module qu'on oublie d'ENREGISTRER les ferait mourir en
        silence, comme la sonde qu'ils remplacent."""
        from wama.common.services.nightly_tests import REGISTRY, register_examples
        register_examples()
        ids = {s.id: s for s in REGISTRY}
        for attendu, app in (('common.tree_menu_keyboard', 'common'),
                             ('common.tree_send_to_menus', 'common'),
                             ('media_library.card_menu_state', 'media_library'),
                             ('common.nav_sandbox_keyboard', 'common')):
            self.assertIn(attendu, ids, f'{attendu} absent du registre nocturne')
            self.assertEqual(ids[attendu].app, app)
            self.assertEqual(ids[attendu].stage, 'ui')
            self.assertFalse(ids[attendu].vram_gb, f'{attendu} ne charge aucun modèle')


class CadenceTest(SimpleTestCase):
    """Two cadences (2026-10-13, Fabien: « distinguish the tests that must run every night and are
    short from those that can run weekly, on a weekend night »). The rule is DERIVED from what a
    scenario already declares; a declaration overrides it."""

    def setUp(self):
        self._registry = nightly_tests.REGISTRY
        nightly_tests.REGISTRY = []
        for ident, app, stage, vram, cadence in (
                ('t.gesture', 't', 'ui', 0.0, None),
                ('t.suite', 't', 'suite', 0.0, None),
                ('t.processing', 't', 'ui', float('inf'), None),
                ('t.load', 't', 'model_loaded', 10.0, None),
                ('t_01.gesture', 't_01', 'ui', 0.0, None),
                ('t.declared', 't', 'ui', 0.0, 'weekly')):
            nightly_tests.register(id=ident, app=app, stage=stage, description=ident,
                                   run=lambda ctx: (True, ''), vram_gb=vram, cadence=cadence)

    def tearDown(self):
        nightly_tests.REGISTRY = self._registry

    def _ids(self, cadence):
        from unittest import mock
        with mock.patch.object(nightly_tests, '_sandbox_apps', return_value={'t_01'}):
            return [s.id for s in nightly_tests.select_scenarios(cadence=cadence)]

    def test_a_short_gesture_of_a_real_app_runs_every_night(self):
        self.assertEqual(['t.gesture'], self._ids('daily'))

    def test_suites_gpu_twins_and_declared_scenarios_wait_for_the_weekend(self):
        self.assertEqual({'t.suite', 't.processing', 't.load', 't_01.gesture', 't.declared'},
                         set(self._ids('weekly')))

    def test_the_weekly_night_loads_its_models_first(self):
        """They load in the campaign's own process: before its processing gestures occupy the
        card, not after."""
        self.assertEqual('t.load', self._ids('weekly')[0])

    def test_no_cadence_is_every_scenario_and_an_unknown_one_is_refused(self):
        self.assertEqual(6, len(self._ids(None)))
        with self.assertRaises(ValueError):
            nightly_tests.select_scenarios(cadence='monthly')
        with self.assertRaises(ValueError):
            nightly_tests.register(id='t.bad', app='t', stage='ui', description='',
                                   run=lambda ctx: (True, ''), cadence='hourly')

    def test_the_command_plays_the_same_selection(self):
        out = StringIO()
        from unittest import mock
        with mock.patch.object(nightly_tests, '_sandbox_apps', return_value={'t_01'}):
            call_command('run_nightly_tests', '--dry-run', '--cadence', 'daily', stdout=out)
        self.assertIn('t.gesture', out.getvalue())
        self.assertNotIn('t.suite', out.getvalue())

    def test_the_scheduled_task_passes_its_cadence_to_the_selection_and_the_report(self):
        from unittest import mock
        from wama.common import tasks
        with mock.patch.object(nightly_tests, '_sandbox_apps', return_value={'t_01'}), \
                mock.patch.object(nightly_tests, 'run_all',
                                  return_value={'summary': {}}) as run_all:
            tasks.run_nightly_tests_task(cadence='daily')
        played, kwargs = run_all.call_args
        self.assertEqual(['t.gesture'], [s.id for s in played[0]])
        self.assertEqual('daily', kwargs['cadence'])

    def test_a_redelivered_campaign_is_never_replayed(self):
        """Measured on 2026-10-13: the 04:30 campaign outlived the broker visibility timeout
        (6 h 25 > 6 h); the restarted worker received the SAME message and replayed the whole
        campaign in the afternoon, users' GPU work waiting behind it."""
        from unittest import mock
        from wama.common import tasks
        task = tasks.run_nightly_tests_task
        with mock.patch.object(nightly_tests, 'run_all', return_value={'summary': {}}) as run_all:
            task.push_request(id='redelivered', delivery_info={'redelivered': True})
            try:
                result = task.run(cadence='daily')
            finally:
                task.pop_request()
            run_all.assert_not_called()
            self.assertEqual({'refused': 'redelivered'}, result)
            # Counter-proof: a first delivery plays.
            task.push_request(id='first', delivery_info={'redelivered': False})
            try:
                with mock.patch.object(nightly_tests, '_sandbox_apps', return_value={'t_01'}):
                    task.run(cadence='daily')
            finally:
                task.pop_request()
            run_all.assert_called_once()


def _scenario(ident, app='t', stage='ui', vram=0.0, criticality=None, timeout_s=300):
    return nightly_tests.Scenario(id=ident, app=app, description=ident, stage=stage,
                                  run=lambda ctx: (True, ''), vram_gb=vram, timeout_s=timeout_s,
                                  criticality=criticality)


def mock_error(*_args):
    raise ValueError('unreadable')


#: The instance settings the placement reads, at the values Fabien decided on 2026-12-15.
_PLAN_SETTINGS = dict(WAMA_TESTS_WINDOW_START_HOUR=2, WAMA_TESTS_WINDOW_END_HOUR=8,
                      WAMA_TESTS_WINDOW_END_HOUR_WEEKEND=10, WAMA_TESTS_INTERVAL_CRITICAL=1,
                      WAMA_TESTS_INTERVAL_HIGH=2, WAMA_TESTS_INTERVAL_NORMAL=7,
                      WAMA_TESTS_INTERVAL_LOW=30)


class PlacementTest(SimpleTestCase):
    """The PLACEMENT of the tests (`nightly_plan`, `WAMA_VERIFICATION §12`, 2026-12-15) : each scenario
    carries its factors — criticality derived from what it declares, maximal interval per criticality,
    measured duration — and a common planner shares the night's window between them. The night is a
    BOUND, not a reservation : it tends to the mean load the intervals require."""

    def setUp(self):
        from unittest import mock
        from wama.accounts.limits import Rules
        from wama.common.services import nightly_plan
        self.plan = nightly_plan
        self.rules = Rules()
        patcher = mock.patch.object(nightly_tests, '_sandbox_apps', return_value={'t_01'})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.settings_override = self.settings(**_PLAN_SETTINGS)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)

    def _window(self, minutes):
        from datetime import datetime, time, timedelta

        def windows(morning):
            begins = datetime.combine(morning, time(4), self.plan._tz())
            return self.plan.NightWindow(morning=morning, start=begins, end=begins, begins=begins,
                                         ends=begins + timedelta(minutes=minutes), weekend=False)
        return windows

    def _plan(self, scenarios, minutes, last, budget, nights=1):
        from datetime import date
        return self.plan.plan_nights(nights, first=date(2026, 12, 16), scenarios=scenarios,
                                     minutes=minutes, last=last, windows=self._window(budget),
                                     rules=self.rules)

    def test_the_criticality_is_derived_and_a_declaration_overrides_it(self):
        cases = ((_scenario('t.check', stage='consistency'), 'critical'),
                 (_scenario('t_01.gesture', app='t_01'), 'low'),
                 (_scenario('t.suite', stage='suite'), 'normal'),
                 (_scenario('t.processing', stage='output', vram=4.0), 'normal'),
                 (_scenario('common.contrast', app=self.plan.SUBSTRATE_APP), 'normal'),
                 (_scenario('t.gesture'), 'high'),
                 (_scenario('t.rights', criticality='critical'), 'critical'))
        for scenario, expected in cases:
            self.assertEqual(expected, self.plan.scenario_criticality(scenario), scenario.id)
        with self.assertRaises(ValueError):
            nightly_tests.register(id='t.bad', app='t', stage='ui', description='',
                                   run=lambda ctx: (True, ''), criticality='urgent')

    def test_the_interval_of_each_criticality_is_the_instance_setting(self):
        self.assertEqual({'critical': 1, 'high': 2, 'normal': 7, 'low': 30},
                         {c: self.plan.interval_nights(c, self.rules)
                          for c in self.plan.CRITICALITIES})
        with self.settings(WAMA_TESTS_INTERVAL_NORMAL=14):
            self.assertEqual(14, self.plan.interval_nights('normal', self.rules))

    def test_a_scenario_is_placed_when_its_interval_has_elapsed_never_before(self):
        from datetime import date
        gesture, suite = _scenario('t.gesture'), _scenario('t.suite', stage='suite')
        # The target (mean load) is tiny : nothing is pulled forward, only what is due runs.
        minutes = {gesture.id: 1.0, suite.id: 1.0}
        plans = self._plan([gesture, suite], minutes,
                           {gesture.id: date(2026, 12, 15), suite.id: date(2026, 12, 15)},
                           budget=60, nights=7)
        placed = [[p.scenario.id for p in night.placed] for night in plans]
        self.assertEqual([[], ['t.gesture'], [], ['t.gesture'], [], ['t.gesture'], []],
                         [[i for i in night if i == 't.gesture'] for night in placed])
        self.assertEqual(['t.suite'], [i for night in placed for i in night if i == 't.suite'])
        self.assertIn('t.suite', placed[6], 'due 7 nights after its last pass')

    def test_a_scenario_never_run_comes_first(self):
        from datetime import date
        old, new = _scenario('t.old'), _scenario('t.new')
        plan = self._plan([old, new], {old.id: 50.0, new.id: 50.0}, {old.id: date(2026, 12, 14)},
                          budget=60)[0]
        self.assertEqual(['t.new'], [p.scenario.id for p in plan.placed])
        self.assertEqual(['t.old'], [p.scenario.id for p in plan.deferred])

    def test_a_scenario_declared_last_closes_the_night(self):
        """Revérification of 2026-12-21: the measures catch-up queues a bench that holds the GPU worker
        up to the deadline — played in the middle, it would make every later gesture wait."""
        from datetime import date
        from unittest import mock
        from wama.common.nightly_scenarios import register_scenarios
        closing = nightly_tests.Scenario(id='t.closing', app='t', description='', stage='wired',
                                         run=lambda ctx: (True, ''), last=True)
        load = _scenario('t.load', stage='model_loaded', vram=4.0)
        gesture = _scenario('t.gesture')
        scenarios = [closing, load, gesture]
        plan = self._plan(scenarios, {s.id: 1.0 for s in scenarios},
                          {s.id: date(2026, 12, 1) for s in scenarios}, budget=60)[0]
        self.assertEqual(['t.load', 't.gesture', 't.closing'], [p.scenario.id for p in plan.ordered()])
        # The catch-up declares it, at its registration.
        with mock.patch('wama.common.nightly_scenarios.register') as register:
            register_scenarios()
        declared = {c.kwargs['id']: c.kwargs for c in register.call_args_list if 'id' in c.kwargs}
        self.assertTrue(declared['common.measures.catch_up'].get('last'))
        # 2026-12-22, Fabien : « la plage de temps des tests d'évaluation doit être gérée
        # automatiquement par le gestionnaire de l'ensemble des tests ». Ni criticité forcée ni part
        # fixe : ce qu'il met en file est DÉCLARÉ au planificateur, qui le place comme un test.
        self.assertEqual('high', declared['common.measures.catch_up'].get('criticality'))
        self.assertNotIn('reserved_minutes', declared['common.measures.catch_up'])
        self.assertTrue(callable(declared['common.measures.catch_up'].get('queued_work')))

    def _queuing(self, units, criticality=None):
        return nightly_tests.Scenario(id='t.closing', app='t', description='', stage='wired',
                                      run=lambda ctx: (True, ''), last=True, timeout_s=300,
                                      criticality=criticality, queued_work=lambda: list(units))

    def test_the_work_a_scenario_queues_is_placed_like_a_test(self):
        """Its measured duration, the interval of its scenario's criticality, the night it is due
        since: a due unit competes with the due tests by urgency ; a unit not yet due takes the time
        that is left; a critical test never gives its place (it is placed first). A unit with no
        measured duration takes the median of the scenario's measured ones."""
        from datetime import date
        Work = self.plan.Work
        due = Work('u.due', 10.0, date(2026, 12, 1))
        soon = Work('u.soon', 10.0, date(2026, 12, 15))
        unmeasured = Work('u.unmeasured', None, date(2026, 12, 16))
        closing = self._queuing([due, soon, unmeasured])
        first, second = _scenario('t.first'), _scenario('t.second')
        check = _scenario('t.check', stage='consistency')
        self.assertEqual(10.0, {u.id: u.minutes for u in self.plan.queued_work(closing)}['u.unmeasured'])
        scenarios = [closing, first, second, check]
        last = {s.id: date(2026, 12, 1) for s in scenarios}
        plan = self._plan(scenarios, {closing.id: 1.0, first.id: 20.0, second.id: 30.0,
                                      check.id: 5.0}, last, budget=60)[0]
        # check (critical) 5, closing 1, its due unit 10, first 20 — second (30) no longer fits,
        # and the units not yet due take the 24 minutes left.
        self.assertEqual(['u.due', 'u.soon', 'u.unmeasured'], [r.work.id for r in plan.work])
        self.assertEqual({'t.closing': 30.0}, plan.reserves())
        self.assertEqual({'t.closing': ['u.due', 'u.soon', 'u.unmeasured']}, plan.work_ids())
        self.assertEqual(56.0, plan.minutes)
        self.assertEqual(['t.second'], [r.id for r in plan.deferred])
        # A critical that fills the night alone: the due unit waits, and is said.
        plan = self._plan([closing, check], {closing.id: 1.0, check.id: 58.0}, last, budget=60)[0]
        self.assertEqual([], plan.work)
        self.assertIn('u.due', [r.id for r in plan.deferred])

    def test_a_due_unit_that_can_stop_keeps_its_rank_among_the_due_tests(self):
        """Knowing how to stop is not going last (2026-12-28): a late page-reading measure went behind every
        test, night after night. It takes its turn, and what the night has left at that turn."""
        from datetime import date
        late = self.plan.Work('u.late', 300.0, date(2026, 11, 1), resumable=True)
        closing, first = self._queuing([late]), _scenario('t.first')
        plan = self._plan([closing, first], {closing.id: 1.0, first.id: 20.0},
                          {closing.id: date(2026, 12, 1), first.id: date(2026, 12, 1)}, budget=60)[0]
        self.assertEqual([('u.late', 59.0)], [(r.work.id, r.minutes) for r in plan.work])
        self.assertEqual(['t.first'], [r.id for r in plan.deferred])

    def test_a_resumable_unit_takes_what_is_left_last_and_keeps_its_remainder(self):
        """Decision C8 (the code bench): it stops before the deadline and resumes the next night —
        it takes what the night leaves, after everything else, and the next nights its remainder."""
        from datetime import date
        bench = self.plan.Work('u.bench', 120.0, date(2026, 12, 1), resumable=True, last=True)
        closing = self._queuing([bench])
        first, second = _scenario('t.first'), _scenario('t.second')
        scenarios = [closing, first, second]
        plans = self._plan(scenarios, {closing.id: 1.0, first.id: 20.0, second.id: 20.0},
                           {s.id: date(2026, 12, 1) for s in scenarios}, budget=60, nights=2)
        self.assertEqual(['t.closing', 't.first', 't.second'],
                         sorted(r.scenario.id for r in plans[0].placed))
        self.assertEqual([19.0], [r.minutes for r in plans[0].work])
        self.assertTrue(plans[1].work)
        self.assertLessEqual(sum(r.minutes for p in plans for r in p.work), 120.0)

    def test_a_scenario_without_queued_work_takes_no_time_for_it(self):
        """Nothing waits: no minute is kept from the tests (the fixed share of the morning of
        2026-12-22 took 20 every night)."""
        from datetime import date
        closing, first = self._queuing([]), _scenario('t.first')
        plan = self._plan([closing, first], {closing.id: 1.0, first.id: 59.0},
                          {closing.id: date(2026, 12, 1), first.id: date(2026, 12, 1)}, budget=60)[0]
        self.assertEqual(['t.closing', 't.first'], sorted(r.scenario.id for r in plan.placed))
        self.assertEqual({}, plan.reserves())

    def test_the_time_given_to_a_later_scenario_s_work_is_kept_from_the_others(self):
        """The campaign keeps the minutes the plan gave to a later scenario's work free for it
        (`reserves`), and hands the scenario the units placed (`ctx['work']`)."""
        from datetime import timedelta
        from unittest import mock
        from django.utils import timezone
        closing = self._queuing([])
        first = _scenario('t.first')
        ran, seen = [], {}
        with mock.patch.object(nightly_tests, 'get_test_user'), \
                mock.patch.object(nightly_tests, 'free_vram'), \
                mock.patch.object(nightly_tests, 'sweep_test_witnesses', return_value=0), \
                mock.patch.object(nightly_tests, 'witness_leftovers', side_effect=RuntimeError('table')), \
                mock.patch.object(nightly_tests, 'run_one', side_effect=lambda sc, ctx: ran.append(sc.id)
                                  or seen.update({sc.id: ctx.get('work')})
                                  or nightly_tests.ScenarioResult(
                                      scenario_id=sc.id, app=sc.app, ok=True, stage_target=sc.stage,
                                      stage_reached=sc.stage, duration_s=1.0)):
            report = nightly_tests.run_all([first, closing], write=False,
                                           deadline=timezone.now() + timedelta(minutes=40),
                                           costs={first.id: 20.0, closing.id: 1.0},
                                           reserves={closing.id: 30.0},
                                           work={closing.id: ['u.one', 'u.two']})
        self.assertEqual(['t.closing'], ran, '20 min + the 30 given after it end past 40')
        self.assertEqual(['t.first'], report['planned']['deferred_at_run'])
        self.assertEqual({'t.closing': ['u.one', 'u.two']}, seen)

    def test_what_does_not_fit_is_deferred_and_said_never_dropped(self):
        """At equal urgency the shortest goes first (more verdicts per minute) ; the other waits."""
        from datetime import date
        long_one, short_one = _scenario('t.long'), _scenario('t.short')
        last = {long_one.id: date(2026, 12, 13), short_one.id: date(2026, 12, 13)}
        minutes = {long_one.id: 50.0, short_one.id: 20.0}
        plans = self._plan([long_one, short_one], minutes, last, budget=60, nights=2)
        self.assertEqual(['t.short'], [p.scenario.id for p in plans[0].placed])
        self.assertEqual(['t.long'], [p.scenario.id for p in plans[0].deferred])
        # The deferred one is more urgent the next night, and runs then.
        self.assertEqual(['t.long'], [p.scenario.id for p in plans[1].placed])

    def test_a_critical_scenario_runs_every_night_even_beyond_the_window_and_it_is_said(self):
        from datetime import date
        check = _scenario('t.check', stage='consistency')
        plans = self._plan([check], {check.id: 90.0}, {check.id: date(2026, 12, 15)}, budget=60,
                           nights=3)
        self.assertEqual([['t.check']] * 3, [[p.scenario.id for p in n.placed] for n in plans])
        self.assertEqual([['t.check']] * 3, [[p.scenario.id for p in n.over_budget] for n in plans])

    def test_a_light_night_pulls_forward_up_to_the_mean_load_and_no_further(self):
        """Without it, every test of a criticality comes back the same night : the weekday nights
        alternated 335 and 83 scenarios on the real registry (measured 2026-12-15)."""
        from datetime import date
        scenarios = [_scenario(f't.g{i}') for i in range(10)]
        minutes = {s.id: 10.0 for s in scenarios}
        last = {s.id: date(2026, 12, 15) for s in scenarios}      # all ran last night
        plans = self._plan(scenarios, minutes, last, budget=200, nights=6)
        loads = [night.minutes for night in plans]
        # Mean load : 10 tests × 10 min every 2 nights = 50 min a night.
        self.assertTrue(all(40 <= load <= 60 for load in loads[1:]), loads)
        self.assertTrue(all(load <= 200 for load in loads))
        # A night that is COMPLETED already had its share : nothing not yet due comes back.
        ready = {s.id: date(2026, 12, 15) for s in scenarios}
        for ahead, placed in ((True, 5), (False, 0)):
            night = self.plan.plan_nights(1, first=date(2026, 12, 16), scenarios=scenarios, minutes=minutes,
                                          last=ready, windows=self._window(200), rules=self.rules,
                                          pull_forward=ahead)[0]
            self.assertEqual(placed, len(night.placed), ahead)

    def test_the_window_reads_its_bounds_and_the_weekend_end(self):
        from datetime import date
        wednesday = self.plan.night_window(date(2026, 12, 16), self.rules, maintenance=[])
        saturday = self.plan.night_window(date(2026, 12, 19), self.rules, maintenance=[])
        self.assertEqual(('02:00', '08:00', 360), (f'{wednesday.begins:%H:%M}',
                                                   f'{wednesday.ends:%H:%M}', wednesday.minutes))
        self.assertEqual(('02:00', '10:00', 480), (f'{saturday.begins:%H:%M}',
                                                   f'{saturday.ends:%H:%M}', saturday.minutes))
        with self.settings(WAMA_TESTS_WINDOW_END_HOUR=6):
            self.assertEqual(240, self.plan.night_window(date(2026, 12, 16), self.rules,
                                                         maintenance=[]).minutes)

    def test_the_tests_begin_after_the_maintenance_and_end_at_the_hour_that_is_set(self):
        """The end was cut at the first hour the past activity did not hold for quiet: from 21 to 23
        December 2026 it closed at 05:00 every night, 420 tests put off (`WAMA_VERIFICATION §12.12`)."""
        from unittest import mock
        from datetime import date, datetime, time
        tz, morning = self.plan._tz(), date(2026, 12, 16)
        held = [('Sauvegarde', datetime.combine(morning, time(1, 30), tz),
                 datetime.combine(morning, time(2, 30), tz)),
                ('Purge', datetime.combine(morning, time(4), tz),
                 datetime.combine(morning, time(4, 10), tz)),
                ('Hier', datetime.combine(date(2026, 12, 15), time(4), tz),
                 datetime.combine(date(2026, 12, 15), time(5), tz))]
        with mock.patch('wama.common.services.scheduled_actions.quiet_hours',
                        return_value=(frozenset({2}), 'measured')):
            window = self.plan.night_window(morning, self.rules, maintenance=held)
        self.assertEqual(('04:10', '08:00'), (f'{window.begins:%H:%M}', f'{window.ends:%H:%M}'))
        self.assertEqual(['Sauvegarde', 'Purge'], [row[0] for row in window.maintenance])

    def test_a_suite_takes_the_criticality_its_app_sets(self):
        """Declared at the source — `nightly_criticality` on the app's configuration — and read by
        the suite registration, never named in the planner."""
        from unittest import mock
        from django.apps import apps
        from wama.common import nightly_suite
        declaring = [c for c in apps.get_app_configs() if getattr(c, 'nightly_criticality', None)]
        self.assertTrue(declaring, 'no app declares the criticality of its suite')
        registry = nightly_tests.REGISTRY
        nightly_tests.REGISTRY = []
        try:
            labels = [c.name for c in declaring] + ['t.undeclared']
            with mock.patch.object(nightly_suite, 'test_labels', return_value=labels), \
                    mock.patch.object(nightly_suite, 'suite_slices', return_value=[(['m'], 1)]):
                nightly_suite.register_scenarios()
            found = {s.id: s.criticality for s in nightly_tests.REGISTRY}
        finally:
            nightly_tests.REGISTRY = registry
        for config in declaring:
            self.assertEqual(config.nightly_criticality, found[f'{config.name}.suite'])
        self.assertIsNone(found['t.undeclared.suite'])

    def test_the_plan_command_runs_nothing(self):
        from unittest import mock
        with mock.patch.object(self.plan, 'plan_nights', return_value=[]) as plan, \
                mock.patch.object(nightly_tests, 'run_all') as run_all:
            out = StringIO()
            call_command('run_nightly_tests', '--plan', '--nights', '3', stdout=out)
        plan.assert_called_once_with(3)
        run_all.assert_not_called()

    def test_the_campaign_starts_once_when_its_window_opens(self):
        """T2 (2026-12-15) : one beat entry replaces the three fixed hours ; every ten minutes it
        reads the night's window, and starts the campaign once, inside it."""
        from datetime import date, datetime, time
        from unittest import mock
        from django.core.cache import cache
        from wama.common import tasks
        tz, morning, order = self.plan._tz(), date(2026, 12, 16), []
        begins = datetime.combine(morning, time(4, 10), tz)
        ends = datetime.combine(morning, time(8), tz)
        cache.delete(self.plan._night_mark(morning))
        self.addCleanup(cache.delete, self.plan._night_mark(morning))
        with mock.patch.object(self.plan, '_cached_window', return_value=(begins, ends)), \
                mock.patch.object(self.plan, 'held_by', return_value=''), \
                mock.patch('wama.model_manager.services.model_evaluation.settle_lots',
                           side_effect=lambda: order.append(start.called)), \
                mock.patch.object(tasks.run_nightly_tests_task, 'apply_async') as start:
            early = self.plan.start_if_due(datetime.combine(morning, time(3), tz))
            first = self.plan.start_if_due(datetime.combine(morning, time(4, 20), tz))
            again = self.plan.start_if_due(datetime.combine(morning, time(4, 30), tz))
            late = self.plan.start_if_due(datetime.combine(morning, time(9), tz))
        self.assertIn('waiting', early)
        self.assertIn('started', first)
        self.assertIn('already', again)
        self.assertIn('closed', late)
        start.assert_called_once_with(kwargs={'night': '2026-12-16'}, task_id=mock.ANY)
        # Before the campaign leaves: its own worker answers nothing while it plays (2026-12-27).
        self.assertEqual([False], order)

    def test_a_night_of_development_starts_its_campaign_when_calm_returns_or_near_the_end(self):
        """Held, it has not started: a restart of WAMA during the wait loses nothing."""
        from datetime import date, datetime, time
        from unittest import mock
        from django.core.cache import cache
        from wama.common import tasks
        tz, morning = self.plan._tz(), date(2026, 12, 16)
        window = (datetime.combine(morning, time(4, 10), tz), datetime.combine(morning, time(8), tz))
        mark = self.plan._night_mark(morning)
        self.addCleanup(cache.delete_many, [mark, f'{mark}:held'])
        for hour, reason, key in ((time(5), 'commit', 'held'), (time(5, 10), '', 'started'),
                                  (time(6, 59), 'commit', 'held'), (time(7), 'commit', 'started')):
            cache.delete(mark)
            with self.subTest(hour=hour), \
                    mock.patch.object(self.plan, '_cached_window', return_value=window), \
                    mock.patch.object(self.plan, 'held_by', return_value=reason), \
                    mock.patch.object(tasks.run_nightly_tests_task, 'apply_async') as start:
                self.assertIn(key, self.plan.start_if_due(datetime.combine(morning, hour, tz)))
                self.assertEqual(key == 'started', start.called)
                if start.called:            # held since 5:00, then since 6:59 : the report will say it
                    self.assertEqual({'commit': 10 if hour == time(5, 10) else 1}, cache.get(mark)['waited'])

    def test_a_campaign_cut_by_a_restart_starts_again_twice_at_most(self):
        """The proof is the one of every card: its task started in a process that is gone."""
        from datetime import date, datetime, time, timedelta
        from unittest import mock
        from django.core.cache import cache
        from wama.common import tasks
        tz, morning = self.plan._tz(), date(2026, 12, 16)
        window = (datetime.combine(morning, time(4, 10), tz), datetime.combine(morning, time(8), tz))
        mark, five = self.plan._night_mark(morning), datetime.combine(morning, time(5), tz)
        keys = [mark, f'{mark}:1', f'{mark}:2', f'{mark}:3']
        self.addCleanup(cache.delete_many, keys)
        control, noted = 'wama.common.utils.process_control.', {'task': 'a', 'process': 'space:1'}
        for name, held, state, identity, key in (
                ('gone', noted, 'STARTED', '', 'resumed'),
                ('its number serves another process', noted, 'STARTED', 'space:2', 'resumed'),
                ('killed before it noted its process', {'task': 'a'}, 'STARTED', '', 'resumed'),
                ('a worker that finishes before it stops', noted, 'STARTED', 'space:1', 'already'),
                ('unreadable process', noted, 'STARTED', None, 'already'),
                ('queued', noted, 'PENDING', '', 'already'), ('finished', noted, 'SUCCESS', '', 'already'),
                ('failed', noted, 'FAILURE', '', 'already'), ('no task known', {}, 'STARTED', '', 'already'),
                ('a third time', dict(noted, resumes=2), 'STARTED', '', 'already'),
                ('another beat has it', noted, 'STARTED', '', 'already')):
            cache.delete_many(keys)
            cache.set(mark, {'at': five.isoformat(), **held}, 60)
            if name == 'another beat has it':
                cache.set(f'{mark}:1', 'x', 60)
            task = mock.Mock(state=state, result={'pid': 999999, 'hostname': 'nightly@x'})
            with self.subTest(name), \
                    mock.patch.object(self.plan, '_cached_window', return_value=window), \
                    mock.patch.object(self.plan, 'held_by', return_value=''), \
                    mock.patch.object(tasks.run_nightly_tests_task, 'apply_async') as start, \
                    mock.patch('celery.result.AsyncResult', return_value=task), \
                    mock.patch(control + 'process_identity', return_value=identity), \
                    mock.patch(control + '_pid_alive', return_value=identity != ''):
                self.assertIn(key, self.plan.start_if_due(five + timedelta(minutes=20)))
                self.assertEqual(key == 'resumed', start.called)
                if start.called:
                    self.assertEqual((1, start.call_args.kwargs['task_id']),
                                     (cache.get(mark)['resumes'], cache.get(mark)['task']))

    def test_a_campaign_plans_what_is_left_of_the_window_and_ends_with_the_test_that_cut_it(self):
        import json
        import os
        import tempfile
        from datetime import date, datetime, time
        from pathlib import Path
        from unittest import mock
        from django.core.cache import cache
        from django.utils import timezone
        from wama.common.utils.process_control import process_identity
        tz, morning = self.plan._tz(), date(2026, 12, 16)
        window = self.plan.NightWindow(
            morning=morning, start=datetime.combine(morning, time(2), tz), end=datetime.combine(morning, time(8), tz),
            begins=datetime.combine(morning, time(4, 10), tz), ends=datetime.combine(morning, time(8), tz),
            weekend=False)
        killer, page = _scenario('t.killer', vram=4.0), _scenario('t.page')
        seen = {}

        def plan_nights(nights, first, windows):
            seen['window'] = windows(first)
            placed = [self.plan.Placed(sc, 'normal', 5.0, 7, None, True) for sc in (killer, page)]
            return [self.plan.NightPlan(window=seen['window'], placed=placed)]
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(nightly_tests, 'reports_dir', return_value=Path(folder)), \
                mock.patch.object(self.plan, 'night_window', return_value=window), \
                mock.patch.object(self.plan, 'plan_nights', side_effect=plan_nights), \
                mock.patch.object(timezone, 'now', return_value=datetime.combine(morning, time(7), tz)), \
                mock.patch.object(nightly_tests, 'run_all') as run_all:
            mark = self.plan._night_mark(morning)
            self.addCleanup(cache.delete, mark)
            cache.set(mark, {'at': 'x', 'task': 'a', 'waited': {'commit': 170}}, 60)

            def played_after_all():
                self.plan.run_planned_night(morning)
                return run_all.call_args.kwargs['after_all']
            self.assertEqual(set(), played_after_all())
            for night, ids in (('2026-12-15', set()), ('2026-12-16', {'t.killer'})):
                Path(folder, 'nightly_20261216_050000.json').write_text(
                    json.dumps({'planned': {'night': night}, 'unfinished': 't.killer'}), encoding='utf-8')
                self.assertEqual(ids, played_after_all(), night)
            planned = run_all.call_args.kwargs['planned']
            self.assertEqual((window.begins.isoformat(), {'commit': 170}), (planned['begins'], planned['waited']))
            self.assertEqual(process_identity(os.getpid()) or '', cache.get(mark)['process'])
        self.assertEqual(60, seen['window'].minutes, 'one hour is left, not the whole window')
        # The campaign done early is completed on what is left of the window, minus what is kept and
        # the minute its own plan takes (`REFILL_MARGIN`).
        with mock.patch.object(timezone, 'now', return_value=datetime.combine(morning, time(7, 30), tz)), \
                mock.patch.object(nightly_tests, 'REGISTRY', [killer, page]), \
                mock.patch.object(self.plan, 'last_nights', side_effect=lambda rows: {s.id: morning for s in rows}), \
                mock.patch.object(self.plan, 'plan_nights') as again:
            run_all.call_args.kwargs['refill']({'t.killer'}, {'t.page'}, 10)
        asked = again.call_args.kwargs
        self.assertEqual((19, ['t.page'], {}, False),
                         (asked['windows'](morning).minutes, [s.id for s in asked['scenarios']],
                          asked['last'], asked['pull_forward']))

    def test_a_campaign_keeps_its_verdicts_as_it_goes(self):
        """Killed on its second scenario, the first verdict stays on disk ; complete, one report is left."""
        import json
        import tempfile
        from datetime import datetime, timedelta
        from itertools import count
        from pathlib import Path
        from unittest import mock
        first, second, ticks, played = _scenario('t.first'), _scenario('t.second'), count(), []

        class Clock(datetime):
            """One second more at each reading: two reports never share a name."""
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 12, 16, 5, tzinfo=tz) + timedelta(seconds=next(ticks))
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(nightly_tests, 'datetime', Clock), \
                mock.patch.object(nightly_tests, 'reports_dir', return_value=Path(folder)):
            def killed(ran):
                if ran == 't.second':
                    raise KeyboardInterrupt
            with self.assertRaises(KeyboardInterrupt):
                self._campaign([first, second], lambda t, card: '', write=True, during=killed)
            (draft,) = Path(folder).glob('nightly_*.json')
            report = json.loads(draft.read_text(encoding='utf-8'))
            self.assertEqual((['t.first'], 't.second'),
                             ([r['scenario_id'] for r in report['results']], report['unfinished']))
            self.assertEqual('t.second', nightly_tests.recent_reports()[0]['unfinished'])
            draft.unlink()
            with self.assertRaises(KeyboardInterrupt):
                self._campaign([first, second], lambda t, card: 'dev' if played else '', write=True,
                               during=played.append, sleeps=False)
            (draft,) = Path(folder).glob('nightly_*.json')
            self.assertEqual(['t.first'], [r['scenario_id'] for r in json.loads(
                draft.read_text(encoding='utf-8'))['results']], 'killed while it waits, after the first one')
            draft.unlink()
            with mock.patch.object(nightly_tests, 'build_report', side_effect=[OSError, OSError, {}]):
                self._campaign([first], lambda t, card: '', write=True)      # a lost draft stops nothing
            for left in Path(folder).iterdir():
                left.unlink()
            self._campaign([first, second], lambda t, card: '', write=True)
            (left,) = nightly_tests.recent_reports()
            self.assertEqual((2, ''), (left['total'], left['unfinished']))

    def test_a_commit_made_in_a_worktree_counts_as_development(self):
        """… and a tree opened or realigned does not (2026-12-30 : it held the campaign for an hour)."""
        import tempfile
        from pathlib import Path

        def line(moment, action, old='a1'):
            return f'{old} b2 Some One <one@example.org> {moment} +0100' + (f'\t{action}' if action else '')
        with tempfile.TemporaryDirectory() as folder:
            for log, lines in (
                    ('logs', [line(1_000, 'commit: x')]),
                    ('worktrees/a/logs', [line(500, '', old='0000'), line(3_000, ''),        # `update-ref`
                                          line(4_000, 'checkout: moving from a to b'),
                                          line(5_000, 'reset: moving to dev'),
                                          line(5_100, 'merge dev: Fast-forward'),
                                          line(5_200, 'rebase (start): checkout dev'),
                                          line(5_300, 'rebase (finish): returning to refs/heads/a'),
                                          line(5_350, 'pull --rebase origin dev (start): checkout x'),
                                          line(5_360, 'rebase -i (abort): returning to refs/heads/a'),
                                          line(5_400, 'merge dev: nothing', old='b2')]),
                    ('worktrees/b/logs', [line(6_000, '', old='0000')])):
                head = Path(folder, '.git', log, 'HEAD')
                head.parent.mkdir(parents=True)
                head.write_text('\n'.join(lines) + '\n', encoding='utf-8')
            with self.settings(BASE_DIR=Path(folder)):
                self.assertEqual(3_000, self.plan.last_commit_at().timestamp())
                branch = Path(folder, '.git', 'logs', 'refs', 'heads', 'side', 'x')
                branch.parent.mkdir(parents=True)
                branch.write_text(line(3_500, '') + '\n' + line(7_000, 'branch: Reset to dev') + '\n', encoding='utf-8')
                self.assertEqual(3_500, self.plan.last_commit_at().timestamp(), 'a commit put straight on a branch')
        with self.settings(BASE_DIR=Path(folder)):
            self.assertIsNone(self.plan.last_commit_at())

    def test_the_time_reserved_by_a_held_test_is_not_taken_by_the_one_that_overtakes_it(self):
        model, page = _scenario('t.model', vram=4.0), _scenario('t.page')
        ran, planned = self._campaign([model, page], lambda t, card: 'card' if card else '', minutes=15,
                                      costs={'t.model': 5, 't.page': 5}, reserves={'t.model': 12})
        self.assertNotIn('t.page', [name for name, _at in ran])
        self.assertIn('t.page', planned['deferred_at_run'])

    def test_a_test_starts_only_if_it_ends_before_the_deadline_and_a_critical_one_always(self):
        from datetime import timedelta
        from unittest import mock
        from django.utils import timezone
        fits, too_long, critical = (_scenario('t.fits'), _scenario('t.too_long'),
                                    _scenario('t.check', stage='consistency'))
        ran, seen = [], set()
        deadline = timezone.now() + timedelta(minutes=30)

        def run_one(sc, ctx):
            ran.append(sc.id)
            seen.add(ctx.get('deadline'))
            return nightly_tests.ScenarioResult(scenario_id=sc.id, app=sc.app, ok=True,
                                                stage_target=sc.stage, stage_reached=sc.stage,
                                                duration_s=1.0)
        with mock.patch.object(nightly_tests, 'get_test_user'), \
                mock.patch.object(nightly_tests, 'free_vram'), \
                mock.patch.object(nightly_tests, 'sweep_test_witnesses', return_value=0), \
                mock.patch.object(nightly_tests, 'witness_leftovers', side_effect=RuntimeError('table')), \
                mock.patch.object(nightly_tests, 'run_one', side_effect=run_one):
            report = nightly_tests.run_all(
                [fits, too_long, critical], write=False, deadline=deadline,
                costs={fits.id: 20.0, too_long.id: 40.0, critical.id: 60.0},
                always={critical.id}, planned={'night': '2026-12-16'})
        self.assertEqual(['t.check', 't.fits'], ran, 'what leaves the critical one no time goes after it')
        # A scenario that QUEUES work (the measures' catch-up) bounds it by the same deadline (C8,
        # 2026-12-21) : it reaches the scenarios through their context.
        self.assertEqual({deadline}, seen)
        self.assertEqual({'night': '2026-12-16', 'deferred_at_run': ['t.too_long']},
                         report['planned'])

    def _campaign(self, scenarios, held_by, *, minutes=60, critical=(), costs=None, reserves=None,
                  write=False, during=None, sleeps=True, after_all=(), refill=None):
        """The scenarios a campaign of `minutes` plays, on a clock that only `sleep` moves."""
        from datetime import timedelta
        from unittest import mock
        from django.utils import timezone
        clock, ran = {'now': timezone.now()}, []
        started = clock['now']

        def elapsed():
            return (clock['now'] - started).total_seconds() / 60

        def sleep(seconds):
            if not sleeps:
                raise KeyboardInterrupt
            clock['now'] += timedelta(seconds=seconds)
            self.assertLess(elapsed(), minutes + 5, 'the campaign waits for ever')

        def run_one(sc, ctx):
            if during:
                during(sc.id)
            ran.append((sc.id, round(elapsed())))
            return nightly_tests.ScenarioResult(scenario_id=sc.id, app=sc.app, ok=True,
                                                stage_target=sc.stage, stage_reached=sc.stage,
                                                duration_s=1.0)
        with mock.patch.object(nightly_tests, 'get_test_user'), \
                mock.patch.object(nightly_tests, 'free_vram'), \
                mock.patch.object(nightly_tests, 'remove_proven_witnesses', return_value=[]), \
                mock.patch.object(nightly_tests, 'sweep_test_witnesses', return_value=0), \
                mock.patch.object(nightly_tests, 'witness_leftovers', side_effect=RuntimeError('table')), \
                mock.patch.object(nightly_tests.time, 'sleep', side_effect=sleep), \
                mock.patch.object(timezone, 'now', side_effect=lambda: clock['now']), \
                mock.patch.object(nightly_tests, 'run_one', side_effect=run_one):
            report = nightly_tests.run_all(
                scenarios, write=write, deadline=started + timedelta(minutes=minutes),
                costs=costs or {s.id: 5.0 for s in scenarios}, always=set(critical), planned={},
                reserves=reserves, after_all=after_all, refill=refill,
                held_by=lambda needs_card: held_by(elapsed(), needs_card))
        return ran, report['planned']

    def test_the_campaign_waits_for_the_development_to_end_then_plays(self):
        """Fabien, 2026-12-26: development goes on some nights, and the tests must not block it; when
        it ends inside the window they still run."""
        first, second = _scenario('t.first'), _scenario('t.second')
        ran, planned = self._campaign([first, second], lambda t, card: 'dev' if t < 40 else '')
        self.assertEqual([('t.first', 40), ('t.second', 40)], ran)
        self.assertEqual({'deferred_at_run': [], 'held': {'dev': 40}}, planned)

    def test_a_night_done_early_takes_the_tests_that_were_waiting(self):
        """The night of 2026-12-27 ended two hours early : its tests lasted less than planned, and 528
        others waited. The room is offered again until nothing enters, the closing one stays last,
        with its work placed anew, and runs once."""
        from datetime import date
        first, closing = _scenario('t.first'), self._queuing([])
        others = [_scenario('t.other'), _scenario('t.too_long')]
        costs, asked = {'t.first': 30, 't.closing': 1, 't.other': 20, 't.too_long': 50}, []

        def refill(done, ending, kept):
            asked.append((sorted(done), sorted(ending), kept))
            scenarios = [s for s in (first, closing, *others) if s.id not in done]
            return self._plan(scenarios, costs, {s.id: date(2026, 12, 1) for s in scenarios}, budget=40)[0]
        ran, planned = self._campaign([first, closing], lambda t, card: '', costs=costs, refill=refill)
        self.assertEqual(['t.first', 't.other', 't.closing'], [name for name, _at in ran])
        self.assertEqual((['t.other'], ['t.too_long']), (planned['added'], planned['deferred']))
        self.assertEqual([(['t.first'], ['t.closing'], 0), (['t.first', 't.other'], ['t.closing'], 0)], asked)
        for broken in (mock_error,
                       lambda done, *_: self._plan([s for s in others[:1] if s.id not in done], costs, {}, budget=40)[0]):
            ran, planned = self._campaign([first, closing], lambda t, card: '', costs=costs, refill=broken)
            self.assertEqual(['t.first', 't.closing'], [name for name, _at in ran],
                             'an unreadable plan, or one without the closing test, changes nothing')
            self.assertNotIn('added', planned)

    def test_critical_tests_run_before_the_end_of_a_night_of_development(self):
        check, other = _scenario('t.check', stage='consistency'), _scenario('t.other')
        ran, planned = self._campaign([other, check], lambda t, card: 'dev', critical={'t.check'},
                                      costs={'t.check': 20.0, 't.other': 5.0})
        self.assertEqual([('t.check', 40)], ran, 'the last moment that lets it end in the window')
        self.assertEqual(['t.other'], planned['deferred_at_run'])

    def test_a_test_that_loads_a_model_lets_the_others_pass_while_someone_uses_the_card(self):
        """The scenario that closes the campaign (`last`) never goes ahead of one that is held."""
        model, page, closing = (_scenario('t.model', vram=4.0), _scenario('t.page'),
                                _scenario('t.closing'))
        closing.last = True
        ran, _planned = self._campaign([model, page, closing],
                                       lambda t, card: 'card' if card and t < 10 else '')
        self.assertEqual([('t.page', 0), ('t.model', 10), ('t.closing', 10)], ran)
        for critical in ((), ('t.page',)):
            ran, _planned = self._campaign([page, model, closing], lambda t, card: '', after_all={'t.page'},
                                           critical=critical, minutes=16)
            self.assertEqual(['t.model', 't.closing', 't.page'], [name for name, _at in ran],
                             'the test that cut the campaign is played after the one that closes it')
        ran, _planned = self._campaign([page, model, closing], lambda t, card: '', after_all={'t.page'},
                                       critical=('t.page',), minutes=9)
        self.assertEqual([('t.page', 0), ('t.model', 0), ('t.closing', 0)], ran,
                         'no room for the others before it : it goes at once, nobody waits for nothing')

    def test_a_recent_commit_or_a_development_job_holds_the_tests_unless_the_setting_is_zero(self):
        from datetime import datetime, timedelta
        from unittest import mock
        now = datetime.now(self.plan._tz())
        for minutes, jobs, calm, expected in ((10, [], 30, True), (50, [], 30, False),
                                              (50, [{'status': 'running'}], 30, True),
                                              (10, [{'status': 'running'}], 0, False),
                                              (None, [], 30, False)):
            with self.subTest(commit=minutes, jobs=len(jobs), calm=calm), \
                    mock.patch.object(self.plan, 'last_commit_at', return_value=None if minutes is None
                                      else now - timedelta(minutes=minutes)), \
                    mock.patch('wama.common.services.dev_tools.running_jobs', return_value=jobs), \
                    mock.patch('wama.accounts.limits.general_rule', return_value=calm):
                self.assertEqual(self.plan.HELD_BY_DEVELOPMENT if expected else '',
                                 self.plan.held_by(False))


class HeldByAPersonTest(TestCase):
    """The card of a PERSON holds a test that loads a model; a test account's or the evaluations' do not
    (the same border as the priorities, `resource_governor.requester_tier`)."""

    def test_only_a_person_s_card_holds_the_tests_that_load_a_model(self):
        from types import SimpleNamespace
        from unittest import mock
        from django.contrib.auth import get_user_model
        from wama.common.catalog.measures import EVALUATION_USERNAME
        from wama.common.services import nightly_plan
        users = get_user_model().objects
        for name, held in ((nightly_tests.TEST_USERNAMES[0], ''), (EVALUATION_USERNAME, ''),
                           ('someone', nightly_plan.HELD_BY_A_PERSON)):
            user, _new = users.get_or_create(username=name)
            entries = [SimpleNamespace(user_id=user.pk), SimpleNamespace(user_id=None)]
            with self.subTest(account=name), \
                    mock.patch.object(nightly_plan, '_development_under_way', return_value=False), \
                    mock.patch('wama.common.services.global_queue.snapshot', return_value=entries):
                self.assertEqual(held, nightly_plan.held_by(True))
                self.assertEqual('', nightly_plan.held_by(False))


class CadenceOnTheRealRegistryTest(SimpleTestCase):
    """On the registry the apps really fill: the nightly part stays SHORT and GPU-free."""

    def test_the_daily_cadence_needs_no_gpu_and_runs_no_django_suite(self):
        from wama.common.services.nightly_tests import register_examples
        register_examples()
        daily = nightly_tests.select_scenarios(cadence='daily')
        weekly = nightly_tests.select_scenarios(cadence='weekly')
        self.assertGreater(len(daily), 50, 'registry nearly empty: nothing measured here')
        self.assertTrue(weekly)
        self.assertEqual([], [s.id for s in daily if (s.vram_gb or 0) > 0 or s.stage == 'suite'])

    def test_the_consistency_checks_run_once_a_night_under_their_own_entry(self):
        """They have their entry at 04:15; the full campaign played them again at 04:30
        (report of 2026-10-13). A cadence campaign leaves them out."""
        from wama.common.services.nightly_tests import register_examples
        register_examples()
        own = nightly_tests.select_scenarios(stage='consistency')
        self.assertTrue(own)
        for cadence in nightly_tests.CADENCES:
            self.assertEqual([], [s.id for s in nightly_tests.select_scenarios(cadence=cadence)
                                  if s.stage == 'consistency'], cadence)


class ConsoleErrorTest(SimpleTestCase):
    """A 404 seen once (2026-12-29) stayed without a cause : the browser does not name what it could not load."""

    def test_a_refused_resource_is_named(self):
        from types import SimpleNamespace

        from wama.common.services.ui_smoke import console_text
        lost = 'Failed to load resource: the server responded with a status of 404 (Not Found)'
        said = SimpleNamespace(text=lost, location={'url': 'http://x/media/a.png'})
        self.assertEqual(f'{lost} http://x/media/a.png', console_text(said))
        self.assertEqual('boom', console_text(SimpleNamespace(text='boom', location={'url': 'http://x/a.js'})))
        self.assertEqual(lost, console_text(SimpleNamespace(text=lost, location=None)))

    def test_leaving_while_the_avatar_decodes_is_no_error_but_a_missing_file_is(self):
        from wama.common.services.ui_smoke_menus import _console
        left = "THREE.GLTFLoader: Couldn't load texture blob:http://x/1"
        self.assertTrue(_console([left])[0])
        for lost in ("THREE.GLTFLoader: Couldn't load texture http://x/skin.png", 'Failed to load resource: 404 http://x/avatar.glb'):
            self.assertFalse(_console([left, lost])[0], lost)

    def test_every_scenario_reads_the_console_through_it(self):
        import re
        from pathlib import Path

        from wama.common.services import ui_smoke
        bare = re.compile(r"on\('console', lambda m: \w+\.append\((?!console_text)(?:f['\"][^{]*(?:\{key\} )?console: \{)?m\.text\b(?!\[)")
        found = [path.name for path in Path(ui_smoke.__file__).parent.glob('ui_smoke_*.py')
                 if bare.search(path.read_text(encoding='utf-8'))]
        self.assertEqual([], found)


class ScenarioCleanupTest(SimpleTestCase):
    """A browser scenario clears its witnesses WHATEVER HAPPENS (2026-12-22).

    Three scenarios of `ui_smoke_menus` cleared their witness cards AFTER their `finally`: a page refused
    (early `return`) or any error skipped it. Measured that day: five witness cards and their batches of
    the developer test account, from October to December; the next run of the same scenario deleted their
    file (same name), and every gesture of the describer page then logged a 404 in its console. Read by
    AST on every `ui_smoke*.py`: no cleanup call after a scenario's last `try … finally`."""

    CLEANUP_CALLS = {'delete', 'unlink', 'rmtree', '_purge_created', 'drop_pointer', 'release_card_files'}

    def test_a_scenario_clears_its_witnesses_whatever_happens(self):
        import ast
        from pathlib import Path

        from wama.common.services import ui_smoke
        found, scanned = [], 0
        for path in sorted(Path(ui_smoke.__file__).parent.glob('ui_smoke*.py')):
            for fn in ast.parse(path.read_text(encoding='utf-8')).body:
                if not isinstance(fn, ast.FunctionDef):
                    continue
                guarded = [i for i, node in enumerate(fn.body) if isinstance(node, ast.Try) and node.finalbody]
                if not guarded:
                    continue
                scanned += 1
                for node in fn.body[guarded[-1] + 1:]:
                    for call in ast.walk(node):
                        if not isinstance(call, ast.Call):
                            continue
                        name = getattr(call.func, 'attr', None) or getattr(call.func, 'id', None)
                        if name in self.CLEANUP_CALLS:
                            found.append(f'{path.name}:{call.lineno} {fn.name}')
        self.assertGreater(scanned, 20, 'almost no scenario read: this test would measure nothing')
        self.assertEqual([], found, 'a cleanup after the finally is skipped by an early return or an error')

    def test_what_was_born_during_a_scenario_is_read_through_the_test_account_bound(self):
        """The photo of ids a scenario takes covers EVERY account (`<Model>.objects.values_list('id')`) :
        its difference with the ids found afterwards holds the cards a real user created meanwhile. On
        2026-12-24 two such cards, asked for through Discord, vanished with their queued tasks ; the first
        fix bounded `_purge_created`, and a fresh reviewer found two cleanups that deleted the difference
        without it. One reader now (`ui_smoke._born_since`), and by AST no other : no subtraction from an
        every-account photo, no `.delete()` of a queryset excluding known ids, outside it."""
        import ast
        from pathlib import Path

        from wama.common.services import ui_smoke

        def every_account(node):
            return any(isinstance(call, ast.Call) and getattr(call.func, 'attr', None) == 'values_list'
                       and getattr(call.func.value, 'attr', None) == 'objects' for call in ast.walk(node))

        def excludes_known(node):
            return any(isinstance(call, ast.Call) and getattr(call.func, 'attr', None) == 'exclude'
                       and getattr(call.func.value, 'attr', None) == 'objects'
                       and {k.arg for k in call.keywords} & {'id__in', 'pk__in'} for call in ast.walk(node))

        found, photos = [], 0
        for path in sorted(Path(ui_smoke.__file__).parent.glob('ui_smoke*.py')):
            for fn in ast.parse(path.read_text(encoding='utf-8')).body:
                if not isinstance(fn, ast.FunctionDef) or fn.name == '_born_since':
                    continue
                for node in ast.walk(fn):
                    photos += isinstance(node, ast.Assign) and every_account(node.value)
                    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub) and every_account(node):
                        found.append(f'{path.name}:{node.lineno} {fn.name} : a difference of ids taken by hand')
                    if isinstance(node, ast.Call) and getattr(node.func, 'attr', None) == 'difference' \
                            and every_account(node):
                        found.append(f'{path.name}:{node.lineno} {fn.name} : a difference of ids taken by hand')
                    if isinstance(node, (ast.Assign, ast.Expr)) and excludes_known(node.value):
                        found.append(f'{path.name}:{node.lineno} {fn.name} : every id unknown before, any account')
        self.assertGreater(photos, 8, 'almost no photo of ids read: this test would measure nothing')
        self.assertEqual([], found, 'read what was born through `_born_since` : the test accounts alone')
