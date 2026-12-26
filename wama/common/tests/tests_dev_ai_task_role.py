"""
Le rôle `task` de wama-dev-ai (2026-10-15) — ses contrôles MÉCANIQUES, seuls garants d'une
proposition écrite par un modèle : périmètre de lecture, unicité de chaque `old`, fichier
résultant lisible, citations adossées à une ligne réelle, zone de chaque fichier, preuve par un test,
et application qui REFAIT tout puis s'annule (palier 1 du dev depuis l'assistant, 2026-12-26).

Chargé par chemin, comme `tests_dev_ai_bridge` (`wama-dev-ai` n'est pas importable).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase

from wama.common.tests.tests_dev_ai_bridge import _charger as load_dev_ai_module

#: Le module et son test, dans un faux dépôt : un label de test commence par `wama`.
MODULE = 'wama/demo/mod.py'
TESTS = 'wama/demo/tests.py'


class TaskRoleChecksTest(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.task = load_dev_ai_module('run_task')

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        saved = {name: getattr(self.task, name) for name in ('REPO_ROOT', 'LOCK_DIR', 'UNDO_DIR')}
        self.addCleanup(lambda: [setattr(self.task, n, v) for n, v in saved.items()])
        self.task.REPO_ROOT = self.root
        self.task.LOCK_DIR = self.root
        self.task.UNDO_DIR = self.root / 'undo'
        (self.root / 'pkg').mkdir()
        (self.root / 'pkg' / 'mod.py').write_text(
            "def total(values):\n    return sum(values)\n\n\ndef first(values):\n"
            "    return values[0]\n", encoding='utf-8')
        (self.root / 'wama' / 'demo').mkdir(parents=True)
        for package in ('wama', 'wama/demo'):
            (self.root / package / '__init__.py').write_text('', encoding='utf-8')
        (self.root / MODULE).write_text("def total(values):\n    return sum(values)\n", encoding='utf-8')
        (self.root / TESTS).write_text("def test_total():\n    assert total([1]) == 1\n", encoding='utf-8')

    def tearDown(self):
        self._tmp.cleanup()

    def _scope(self, spec='pkg/mod.py'):
        return self.task.parse_scope(spec)

    def test_a_unique_edit_is_applied_in_memory_and_diffed(self):
        proposal = {'edits': [{'path': 'pkg/mod.py', 'old': '    return values[0]',
                               'new': '    return values[0] if values else None'}]}
        concerns, results = self.task.check_edits(proposal, self._scope())
        self.assertEqual([], concerns)
        diff = self.task.unified(results)
        self.assertIn('+    return values[0] if values else None', diff)
        # Rien n'est écrit sur le disque par le contrôle.
        self.assertIn('    return values[0]\n', (self.root / 'pkg' / 'mod.py').read_text())

    def test_an_ambiguous_or_missing_old_is_refused(self):
        for old, count in (('    return ', 2), ('return nothing', 0)):
            with self.subTest(old=old):
                concerns, _ = self.task.check_edits(
                    {'edits': [{'path': 'pkg/mod.py', 'old': old, 'new': 'x'}]}, self._scope())
                self.assertTrue(any(f'trouvé {count} fois' in c for c in concerns), concerns)

    def test_the_line_gutter_copied_into_an_edit_is_read_without_it(self):
        """2026-11-11 (backend ACE-Step) : le modèle recopiait la gouttière de `numbered` dans
        `old` et `new` — les 9 édits refusés, `old` introuvable. Un texte qui la porte sur TOUTES
        ses lignes se lit sans elle ; une ligne sans gouttière laisse le texte tel quel."""
        proposal = {'edits': [{'path': 'pkg/mod.py',
                               'old': '    5| def first(values):\n    6|     return values[0]',
                               'new': '    5| def first(values):\n    6|     return values[-1]'}]}
        concerns, results = self.task.check_edits(proposal, self._scope())
        self.assertEqual([], concerns)
        self.assertIn('+    return values[-1]', self.task.unified(results))
        mixed = '    5| def first(values):\n    return values[0]'
        self.assertEqual(mixed, self.task.without_gutter(mixed))

    def test_refused_edits_get_one_reprise_kept_only_if_less_refused(self):
        """Comme les rôles `model` et `backend` : les refus rendus au modèle, UNE reprise, gardée
        seulement si elle est moins refusée (2026-11-11, deux `old` mal recopiés sur neuf) — les refus
        de PREUVE compris (2026-12-26 : un correctif sans son test se refait avec lui)."""
        scope = self._scope(f'{MODULE},{TESTS}')
        bad = {'edits': [{'path': MODULE, 'old': 'return nothing', 'new': 'x'}]}
        good = {'edits': [{'path': MODULE, 'old': '    return sum(values)', 'new': '    return sum(values or ())'},
                          {'path': TESTS, 'old': 'total([1]) == 1', 'new': 'total(None) == 0'}],
                'tests': ['wama.demo.tests']}
        checks, _ = self.task.write_checks(bad, scope)
        asked = []
        proposal, after, results = self.task.reprise_on_checks(
            lambda text: asked.append(text) or json.dumps(good), 'TASK', bad, checks, scope)
        self.assertEqual(([], good), (after, proposal))
        self.assertIn('trouvé 0 fois', asked[0], "le refus est rendu au modèle mot pour mot")
        self.assertIn('+    return sum(values or ())', self.task.unified(results))
        # Contre-épreuve : une reprise PLUS refusée est écartée, la première reste.
        worse = {'edits': bad['edits'] + [{'path': MODULE, 'old': 'nowhere', 'new': 'y'}]}
        proposal, after, _ = self.task.reprise_on_checks(
            lambda text: json.dumps(worse), 'TASK', bad, checks, scope)
        self.assertEqual((bad, checks), (proposal, after))
        # The same fix WITHOUT its test is refused, and the reprise is told why.
        untested = {'edits': good['edits'][:1], 'tests': []}
        self.assertTrue(any('sans test' in c for c in self.task.write_checks(untested, scope)[0]))

    def test_an_edit_that_breaks_the_syntax_is_refused(self):
        concerns, _ = self.task.check_edits(
            {'edits': [{'path': 'pkg/mod.py', 'old': 'def first(values):',
                        'new': 'def first(values'}]}, self._scope())
        self.assertTrue(any('ne se lit plus' in c for c in concerns), concerns)

    def test_an_edit_outside_the_shown_files_or_on_a_migration_is_refused(self):
        (self.root / 'pkg' / 'migrations').mkdir()
        (self.root / 'pkg' / 'migrations' / '0001_x.py').write_text('A = 1\n', encoding='utf-8')
        concerns, _ = self.task.check_edits(
            {'edits': [{'path': 'pkg/other.py', 'old': 'a', 'new': 'b'},
                       {'path': 'pkg/migrations/0001_x.py', 'old': 'A = 1', 'new': 'A = 2'}]},
            self._scope('pkg/mod.py,pkg/migrations/0001_x.py'))
        self.assertTrue(any('non montré' in c for c in concerns), concerns)
        self.assertTrue(any("ne s'écrit pas" in c for c in concerns), concerns)

    def test_each_file_has_a_zone_sandbox_twins_and_fixes_written_the_rest_refused(self):
        """Fabien, 2026-12-26 : « commencer par ne permettre du dev depuis l'assistant qu'en bac à sable,
        diagnostique + debug, dev prévu dans la route […] Pas du dev profond de WAMA » — then « permettre le
        débug par wama sans forcément passer par Claude […] sur proposition et après explications ». ONE rule,
        a ZONE per file : generated, route and deep refused ; a declared twin and a fix written."""
        from wama.common.services import dev_write_rules as rules
        deep = ('wama-dev-ai/run_task.py', 'wama/accounts/permissions.py', '.claude/settings.json',
                'wama/common/services/pending_actions.py', 'wama/common/services/mcp_external.py',
                'wama/common/services/dev_tools.py', 'wama/common/services/dev_inspect.py',
                'wama/common/utils/media_guard.py', 'scripts/git-hooks/commit-msg',
                'scripts/git-hooks-read-only/reference-transaction', 'wama/common/external_sources.py',
                'wama/assistant/params.py', 'wama/settings.py', 'WAMA/Settings.py', 'wama-dev-ai/role_utils.py',
                'wama-dev-ai/prompts/task.txt', 'wama/common/manifests/codegen/source_safety.py',
                'wama/common/services/development_models.py', 'wama/accounts/limits.py',
                'wama/common/services/mcp_client.py', 'wama/common/services/mcp_server.py',
                'wama/common/services/backend_proposals.py', 'wama/common/supervision_builtin.py',
                'wama/common/prompt_skills/assistant-dev.md', 'wama/common/operations.py', 'wama/common/sandbox.py',
                'wama/common/tests/tests_mcp_client.py', 'wama/common/tests/tests_dev_ai_task_role.py',
                'wama/common/apps.py', 'wama/common/runners.py', 'wama/accounts/models.py', 'wama/__init__.py',
                'wama/common/services/__init__.py', 'wama/accounts/__init__.py', 'AGENTS.md',
                'patches/apply_patches.py', 'wama/common/services/dev_write_rules.py',
                '.claude/skills/commit-partiel/stage_by_oldlines.py', '.claude/skills/commit-partiel/SKILL.md',
                'wama/common/services/claude_code.py', 'wama/common/program_scripts/blender_inspect.py',
                'wama/common/utils/tool_declarations.py', 'wama/accounts/middleware.py',
                'wama/common/privacy/gate.py', 'wama/model_manager/services/cloud_models.py',
                'wama/common/services/runtime_side.py', '.gitleaks.toml',
                'wama/common/tests/tests_install_route.py', 'wama/common/tests/tests_media_tests_hygiene.py')
        for path in deep:
            with self.subTest(path=path):
                self.assertEqual('deep', rules.rule_for(path))
                self.assertIn('dev PROFOND', rules.refusal(path))
        for path in ('wama/common/migrations/0001_initial.py', 'staticfiles/common/js/x.js',
                     'wama-dev-ai/outputs/task_x.json', 'venv_linux/lib/x.py', 'wama/sandbox_apps.json'):
            with self.subTest(path=path):
                self.assertEqual('generated', rules.rule_for(path))
        # Recommendation retained by Fabien : what a role of the route writes is relaunched by the role.
        for path, role in (('manifests/models/x.json', '`model`'), ('wama/common/backends/x_backend.py', '`backend`')):
            with self.subTest(path=path):
                self.assertEqual('route', rules.rule_for(path))
                self.assertIn(role, rules.refusal(path))
        # The debug of WAMA by WAMA : what the assistant's actions pass through is a fix, written after
        # the explanation and the « oui ».
        for path in ('wama/common/services/tool_trace.py', 'wama/common/services/assistant_engine.py',
                     'wama/tool_api.py', 'docs/construction/ia/WAMA_HARNESS.md', 'wama/common/prompt_skills/x.md',
                     'wama/converter/views.py', 'wama/converter_01/views.py'):
            with self.subTest(path=path):
                self.assertEqual(('fix', ''), (rules.rule_for(path), rules.refusal(path)))
        # A twin is a sandbox file only when the registry DECLARES it (read from the tree, alone).
        (self.root / 'wama' / 'sandbox_apps.json').write_text(
            json.dumps([{'label': 'converter_01'}, {'label': 'Not A Label'}]), encoding='utf-8')
        self.assertEqual('sandbox', rules.rule_for('wama/converter_01/views.py', self.root))
        self.assertEqual('fix', rules.rule_for('wama/converter_02/views.py', self.root))
        self.assertEqual('generated', rules.rule_for('wama/converter_01/migrations/0001_x.py', self.root))
        # The two lists refine each other : a tie goes to the closed zone, a name carved out is written.
        with mock.patch.object(rules, 'DEEP', ('wama/tie/*.py',)), \
                mock.patch.object(rules, 'WRITABLE', ('wama/tie/*.py',)):
            self.assertEqual('deep', rules.rule_for('wama/tie/a.py'))
        with mock.patch.object(rules, 'DEEP', ('wama/tie/*.py',)), \
                mock.patch.object(rules, 'WRITABLE', ('wama/tie/a.py',)):
            self.assertEqual(('fix', 'deep'), (rules.rule_for('wama/tie/a.py'), rules.rule_for('wama/tie/b.py')))

    def test_a_deep_file_is_refused_in_the_repository_written_in_the_disposable_tree(self):
        """The rule applies to WAMA's own tree ; the code bench's disposable tree (`--root`, M7) refuses the
        generated alone — it is not the WAMA that serves (decision of 2026-12-21)."""
        (self.root / 'wama' / 'settings.py').write_text('DEBUG = False\n', encoding='utf-8')
        edit = {'edits': [{'path': 'wama/settings.py', 'old': 'False', 'new': 'True'}]}
        concerns, _ = self.task.check_edits(edit, self._scope('wama/settings.py'))
        self.assertTrue(any('dev PROFOND' in c for c in concerns), concerns)
        self.task.TREE = self.root
        try:
            self.assertEqual([], self.task.check_edits(edit, self._scope('wama/settings.py'))[0])
        finally:
            self.task.TREE = None

    def test_a_changed_line_naming_a_guard_is_said_never_refused(self):
        """2026-12-26 : the doubt of the rule of 2026-12-25 becomes an INFORMATION the administrator reads
        before saying yes ; Claude reviews only when asked."""
        from wama.common.services import dev_write_rules as rules
        free = ('x = 1\ny = 2\n', 'x = 1\ny = 3\n')
        self.assertEqual([], rules.guard_notes({'wama/tool_api.py': free}))
        named = ('def f(confirm):\n    return run(approved=False)\n', 'def f(confirm):\n    return run(approved=True)\n')
        self.assertEqual(['une ligne changée nomme approved'], rules.guard_notes({'wama/tool_api.py': named}),
                         'a context line naming a guard (confirm) is not said ; a changed one is')
        # Sixth fresh review : the guard of the assistant is CALLED under an alias (`gate as approval_gate`) —
        # the names a file imports from a DEEP module are guards too, and so is the deep module itself.
        engine = ('from wama.common.services.pending_actions import current_turn, gate as approval_gate\n'
                  'def turn(tool, args):\n    return approval_gate(tool, args, turn=current_turn())\n')
        bypass = engine.replace('approval_gate(tool, args, turn=current_turn())', 'execute(tool, args)')
        self.assertEqual(['une ligne changée nomme approval_gate', 'une ligne changée nomme current_turn'],
                         rules.guard_notes({'wama/common/services/assistant_engine.py': (engine, bypass)}))
        patch = ('A = 1\n', 'A = 1\nimport wama.common.services.dev_write_rules as r\nr.guard_notes = len\n')
        self.assertIn('une ligne changée nomme r', rules.guard_notes({'wama/common/services/system_monitor.py': patch}))
        relative = ('from .pending_actions import gate\n', 'from .pending_actions import gate\ngate = None\n')
        self.assertEqual(['une ligne changée nomme gate'], rules.guard_notes({'wama/common/services/x.py': relative}))
        # Spacing, an underscore before the name, a removed line that starts like a diff header, and what
        # DELETES (seventh fresh review).
        for before, after, name in (('a = 1\n', 'run(cmd, shell = True)\n', 'shell=True'),
                                    ('a = 1\n', 'await asyncio.create_subprocess_exec(cmd)\n', 'subprocess'),
                                    ('-- confirm the order\nb\n', 'b\n', 'confirm'),
                                    ('a = 1\n', 'getattr(os, "po" + "pen")\nimportlib.import_module(m)\n', 'importlib'),
                                    ('a = 1\n', 'path.unlink()\n', 'unlink'),
                                    ('a = 1\n', 'os.remove(p)\n', 'os.remove'),
                                    ('a = 1\n', 'Card.objects.filter(pk=1).delete()\n', 'delete')):
            with self.subTest(name=name):
                where = 'docs/x.sql' if name == 'confirm' else 'wama/x.py'
                self.assertIn(f'une ligne changée nomme {name}', rules.guard_notes({where: (before, after)}))
        # Seventh fresh review : `model.eval()` (torch) executes no text ; the built-in still is said.
        self.assertEqual([], rules.guard_notes({'wama/x.py': ('a = 1\n', 'model.eval()\nnet . exec()\n')}))
        self.assertIn('une ligne changée nomme eval', rules.guard_notes({'wama/x.py': ('a = 1\n', 'eval(text)\n')}))
        # The header of a `.md` configures the harness (`allowed-tools`, `hooks`) : its body is not said.
        skill = '---\nname: x\n---\nbody\n'
        self.assertEqual([], rules.guard_notes({'wama/common/prompt_skills/x.md': (skill, skill + 'more\n')}))
        self.assertTrue(rules.guard_notes({'wama/common/prompt_skills/x.md':
                                           (skill, skill.replace('name: x', 'name: x\nallowed-tools: Bash'))}))

    def test_a_code_change_proves_itself_with_its_test(self):
        """Fabien, 2026-12-26 : « ajouter systématiquement les tests nécessaires à s'assurer que rien ne
        casse, l'ajout de gardes ». A change to code comes with a test file changed in the same proposal
        and the labels WAMA runs after applying ; a label is one WAMA knows how to run."""
        from wama.common.operations import OPERATIONS
        from wama.common.services import dev_write_rules as rules
        self.assertEqual(OPERATIONS['tests']['argument']['pattern'], rules.TEST_LABEL,
                         'the twin of the `tests` operation pattern (the rule is loaded alone)')
        code = {MODULE: ('a\n', 'b\n')}
        both = {**code, TESTS: ('a\n', 'b\n')}
        self.assertTrue(any('sans test' in p for p in rules.proof_problems(code, ['wama.demo.tests'], self.root)))
        self.assertTrue(any('aucun test à lancer' in p for p in rules.proof_problems(both, [], self.root)))
        self.assertEqual([], rules.proof_problems(both, ['wama.demo.tests'], self.root))
        self.assertEqual([], rules.proof_problems(both, ['wama.demo.tests.TotalTest.test_none'], self.root),
                         'a class or a method of the module')
        self.assertEqual([], rules.proof_problems(both, ['wama.demo'], self.root), 'a package that holds it')
        # A name under a PACKAGE that is none of its modules does not exist (`wama/__init__.py` let
        # `wama.anything` pass).
        for label in ('wama.demo.missing', 'wama.demo.missing.SomeTest', 'pkg.mod', 'wama.demo.tests; rm -rf /'):
            with self.subTest(label=label):
                self.assertTrue(any(label in p for p in rules.proof_problems(both, [label], self.root)))
        (self.root / 'wama' / 'other').mkdir()
        (self.root / 'wama' / 'other' / 'tests.py').write_text('x = 1\n', encoding='utf-8')
        self.assertTrue(any('aucun test nommé ne le lance' in p
                            for p in rules.proof_problems(both, ['wama.other.tests'], self.root)))
        # What is not code needs no test.
        self.assertEqual([], rules.proof_problems({'docs/x.md': ('a', 'b'), 'wama/x/a.html': ('a', 'b')}, [], self.root))

    def test_a_guarded_file_named_by_a_detour_is_judged_by_its_real_path(self):
        """Second fresh review, 2026-12-25 : `pkg//migrations/x.py`, `pkg/./…`, `pkg/../pkg/…` named the
        guarded file and passed `NEVER_WRITE`, judged on the raw text. The scope keeps the CANONICAL path."""
        (self.root / 'pkg' / 'migrations').mkdir()
        (self.root / 'pkg' / 'migrations' / '0001_x.py').write_text('A = 1\n', encoding='utf-8')
        for spec in ('pkg//migrations/0001_x.py', 'pkg/./migrations/0001_x.py',
                     'pkg/../pkg/migrations/0001_x.py'):
            with self.subTest(spec=spec):
                scope = self.task.parse_scope(spec)
                self.assertEqual(['pkg/migrations/0001_x.py'], [e['path'] for e in scope])
                concerns, _ = self.task.check_edits(
                    {'edits': [{'path': 'pkg/migrations/0001_x.py', 'old': 'A = 1', 'new': 'A = 2'}]}, scope)
                self.assertTrue(any("ne s'écrit pas" in c for c in concerns), concerns)
        # Third fresh review : an ANCHORED path (`wama/settings.py`) is the one the raw text passed.
        from wama.common.services.dev_write_rules import rule_for
        (self.root / 'wama' / 'settings.py').write_text('DEBUG = False\n', encoding='utf-8')
        self.assertEqual('fix', rule_for('wama//settings.py'), 'the raw text passes')
        scope = self.task.parse_scope('wama//settings.py')
        self.assertEqual(['deep'], [rule_for(e['path']) for e in scope])

    def test_one_file_named_twice_keeps_one_spelling(self):
        """Third fresh review, 2026-12-25 : under WSL the case is not folded — `PKG/mod.py` and `pkg/mod.py`
        made two entries of one file, each edited on the original, the last written erasing the other."""
        # A case-insensitive disk : `PKG/mod.py` is a file there, and `resolve` keeps the spelling given.
        with mock.patch.object(self.task.Path, 'is_file', return_value=True):
            scope = self.task.parse_scope('pkg/mod.py,PKG/mod.py:1-2')
        self.assertEqual(['pkg/mod.py', 'pkg/mod.py'], [e['path'] for e in scope])
        concerns, results = self.task.check_edits({'edits': [
            {'path': 'pkg/mod.py', 'old': 'return sum(values)', 'new': 'return sum(values or ())'},
            {'path': 'pkg/mod.py', 'old': 'return values[0]', 'new': 'return values[-1]'}]}, scope)
        self.assertEqual([], concerns)
        after = results['pkg/mod.py'][1]
        self.assertIn('sum(values or ())', after)
        self.assertIn('values[-1]', after, 'both edits land on ONE text')

    def test_secrets_and_paths_outside_the_repo_are_never_read(self):
        (self.root / '.env').write_text('SECRET=1\n', encoding='utf-8')
        for spec in ('.env', '../outside.py', 'pkg/missing.py'):
            with self.subTest(spec=spec):
                with self.assertRaises(self.task.TaskRefused):
                    self.task.parse_scope(spec)

    def test_a_range_shows_only_its_lines(self):
        text = self.task.numbered(self._scope('pkg/mod.py:5-6')[0])
        self.assertIn('    5| def first(values):', text)
        self.assertNotIn('def total', text)

    def test_a_citation_must_name_a_real_line_carrying_the_quote(self):
        scope = self._scope()
        good = {'citations': [{'path': 'pkg/mod.py', 'line': 2, 'quote': 'return sum(values)'}]}
        self.assertEqual([], self.task.check_citations(good, scope))
        bad = {'citations': [{'path': 'pkg/mod.py', 'line': 1, 'quote': 'return sum(values)'},
                             {'path': 'pkg/mod.py', 'line': 99, 'quote': ''}]}
        concerns = self.task.check_citations(bad, scope)
        self.assertEqual(2, len(concerns), concerns)

    def _proposal_file(self, new='    return sum(values or ())', **extra):
        """A fix and its test, as the role writes it — the diff computed from today's files."""
        proposal = {'edits': [{'path': MODULE, 'old': '    return sum(values)', 'new': new},
                              {'path': TESTS, 'old': 'total([1]) == 1', 'new': 'total([]) == 0'}],
                    'tests': ['wama.demo.tests']}
        scope = self.task.parse_scope(f'{MODULE},{TESTS}')
        concerns, results = self.task.write_checks(proposal, scope)
        self.assertEqual([], concerns)
        out = self.root / 'task_out.json'
        out.write_text(json.dumps({
            'status': 'PENDING_HUMAN_VALIDATION', 'role': 'task', 'mode': 'write',
            'files': scope, 'proposal': proposal, 'diff': self.task.unified(results),
            **({'root': str(self.task.TREE)} if self.task.TREE else {}), **extra}), encoding='utf-8')
        return out

    def test_apply_rechecks_against_the_file_as_it_is_now(self):
        out = self._proposal_file()
        # Le fichier a bougé depuis la proposition : rien n'est écrit.
        (self.root / MODULE).write_text('def total(values):\n    return 0\n', encoding='utf-8')
        with self.assertRaises(self.task.TaskRefused):
            self.task.apply_output(str(out))
        self.assertEqual('PENDING_HUMAN_VALIDATION', json.loads(out.read_text())['status'])

    def test_what_applies_is_the_diff_accepted_wherever_the_file_moved_elsewhere(self):
        """Seventh fresh review (2026-12-26) : the « oui » was given to the STORED diff, the write made the
        diff of the moment. A file that moved ELSEWHERE still applies ; a change that differs is refused."""
        (self.root / MODULE).write_text('A = 1\nB = 2\nC = 3\nD = 4\n\n\ndef total(values):\n    return sum(values)\n',
                                        encoding='utf-8')
        out = self._proposal_file()
        data = json.loads(out.read_text())
        out.write_text(json.dumps({**data, 'diff': data['diff'].replace('values or ()', 'values or []')}),
                       encoding='utf-8')
        with self.assertRaisesRegex(self.task.TaskRefused, "n'est plus le diff accepté"):
            self.task.apply_output(str(out))
        out.write_text(json.dumps(data), encoding='utf-8')
        # Moved above the diff's context : the hunk's numbers change, not what it changes.
        (self.root / MODULE).write_text('"""A header line moved everything down."""\n'
                                        + (self.root / MODULE).read_text(), encoding='utf-8')
        self.task.apply_output(str(out))
        self.assertIn('sum(values or ())', (self.root / MODULE).read_text())

    def test_apply_writes_then_marks_the_proposal_applied_once_and_undo_gives_the_text_back(self):
        out = self._proposal_file()
        before = {p: (self.root / p).read_bytes() for p in (MODULE, TESTS)}
        # Third fresh review : the proposal is marked `APPLYING` BEFORE the first write — a command that
        # dies in between leaves a status nothing replays.
        seen = []
        real_write = self.task.write_text

        def watch(rel, text):
            seen.append(json.loads(out.read_text())['status'])
            return real_write(rel, text)
        with mock.patch.object(self.task, 'write_text', side_effect=watch):
            self.task.apply_output(str(out))
        self.assertEqual(['APPLYING', 'APPLYING'], seen)
        self.assertIn('sum(values or ())', (self.root / MODULE).read_text())
        self.assertEqual('APPLIED', json.loads(out.read_text())['status'])
        with self.assertRaises(self.task.TaskRefused):
            self.task.apply_output(str(out))
        # 2026-12-26 : an application is UNDONE — to the byte — while nobody touched its files since.
        (self.root / TESTS).write_text((self.root / TESTS).read_text() + '# touched\n', encoding='utf-8')
        with self.assertRaisesRegex(self.task.TaskRefused, 'modifié depuis'):
            self.task.undo_output(str(out))
        self.assertIn('sum(values or ())', (self.root / MODULE).read_text(), 'nothing given back')
        (self.root / TESTS).write_text((self.root / TESTS).read_text().replace('# touched\n', ''), encoding='utf-8')
        self.task.undo_output(str(out))
        self.assertEqual(before, {p: (self.root / p).read_bytes() for p in (MODULE, TESTS)})
        self.assertEqual('UNDONE', json.loads(out.read_text())['status'])
        with self.assertRaises(self.task.TaskRefused):
            self.task.undo_output(str(out))

    def test_one_application_at_a_time_and_a_dead_holder_frees_the_tree(self):
        """Sixth fresh review : ONE application at a time in the tree, whatever the proposal. Seventh : a
        lock taken back for its age let two processes hold it, and the end of one removed the other's —
        a kernel lock has no age, it is given back when its holder dies."""
        out = self._proposal_file()
        held = self.task._take_lock()
        try:
            with self.assertRaisesRegex(self.task.TaskRefused, 'autre application'):
                self.task.apply_output(str(out))
        finally:
            held.close()
        name = self.task._lock_name()
        holder = subprocess.Popen(
            [sys.executable, '-c', 'import fcntl, sys, time\n'
             f'h = open({str(self.root / name)!r}, "a+"); fcntl.flock(h, fcntl.LOCK_EX)\n'
             'print("held", flush=True); time.sleep(60)'], stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.kill)
        self.assertEqual('held', holder.stdout.readline().strip())
        with self.assertRaisesRegex(self.task.TaskRefused, 'autre application'):
            self.task.apply_output(str(out))
        holder.kill()
        holder.wait()
        self.task.apply_output(str(out))
        self.assertEqual('APPLIED', json.loads(out.read_text())['status'])
        self.assertTrue((self.root / name).exists(), 'the lock file stays : only the kernel lock comes and goes')
        # The same tree seen from WSL and from Windows takes the same lock.
        def seen_as(spelling):
            tree = mock.Mock(**{'resolve.return_value.as_posix.return_value': spelling})
            with mock.patch.object(self.task, 'tree_root', return_value=tree):
                return self.task._lock_name()
        self.assertEqual(seen_as('/mnt/d/WAMA/repo'), seen_as('D:/WAMA/repo'))
        self.assertNotEqual(seen_as('/mnt/d/WAMA/repo'), seen_as('/mnt/d/WAMA/other'))

    def test_line_endings_stay_those_of_the_file_line_by_line(self):
        """Sixth fresh review : a CRLF file was rewritten WHOLE in LF ; seventh : a MIXED file was rewritten
        whole in CRLF. A line kept keeps its ending, a line written takes the majority's."""
        (self.root / MODULE).write_bytes(b'def total(values):\r\n    return sum(values)\r\n')
        out = self._proposal_file()
        self.task.apply_output(str(out))
        self.assertEqual(b'def total(values):\r\n    return sum(values or ())\r\n', (self.root / MODULE).read_bytes())
        mixed = 'a\r\nb\nc\r\nd\r\n'
        self.assertEqual('a\r\nb\nC\r\nd\r\nE\r\n', self.task.with_line_endings(mixed, 'a\nb\nC\nd\nE\n'))
        self.assertEqual('a\nb\n', self.task.with_line_endings('a\nx\n', 'a\nb\n'), 'an LF file stays LF')
        self.assertEqual('a\r\nb\r\nc', self.task.with_line_endings('a\r\nb', 'a\nb\nc'),
                         'a last line gains its ending when a line follows it')

    def test_apply_and_undo_never_load_django(self):
        """Sixth fresh review : a module loaded by `django.setup()` could replace the rule before it
        judges. Seventh : `--apply=<output>` (and an abbreviation) loaded Django all the same — the options
        are read by argparse itself, without abbreviation, before choosing."""
        script = Path(settings.BASE_DIR) / 'wama-dev-ai' / 'run_task.py'
        probe = ('import runpy, sys\nsys.argv = [sys.argv[1]] + sys.argv[2:]\n'
                 'try:\n    runpy.run_path(sys.argv[0], run_name="__main__")\n'
                 'except BaseException:\n    pass\nprint("DJANGO" if "django" in sys.modules else "NO-DJANGO")')
        for flags in (['--apply=missing.json'], ['--undo', 'missing.json'], ['--undo=missing.json']):
            with self.subTest(flags=flags):
                run = subprocess.run([sys.executable, '-c', probe, str(script), *flags], capture_output=True,
                                     text=True, timeout=60, cwd=str(settings.BASE_DIR))
                self.assertEqual('NO-DJANGO', run.stdout.strip().splitlines()[-1], run.stderr[-500:])
        self.assertFalse(self.task.writes_only(['--app', 'missing.json']), 'no abbreviation : not an apply')
        self.assertTrue(self.task.writes_only(['--task', 'x', '--apply=y']))

    def test_a_disposable_tree_is_a_registered_worktree_never_the_repository(self):
        """`--root` (2026-12-21, mesure interne du code M7, « ok pour M7 en copie jetable ») : the
        edits apply without a human gesture ONLY in a worktree git lists — never the repository,
        never an arbitrary folder."""
        tree = self.root / 'tree'
        tree.mkdir()
        listing = f'worktree {self.root}\nHEAD 0\n\nworktree {tree}\nHEAD 0\ndetached\n'
        run = mock.Mock(return_value=mock.Mock(stdout=listing))
        with mock.patch('subprocess.run', run):
            with self.assertRaises(self.task.TaskRefused):
                self.task.disposable_tree(str(self.root))
            with self.assertRaises(self.task.TaskRefused):
                self.task.disposable_tree(str(self.root / 'pkg'))
            self.assertEqual(tree.resolve(), self.task.disposable_tree(str(tree)))
        (tree / 'wama' / 'demo').mkdir(parents=True)
        for path in (MODULE, TESTS):
            (tree / path).write_text((self.root / path).read_text(), encoding='utf-8')
        (tree / MODULE).write_text('def total(values):\n    return 1\n', encoding='utf-8')
        self.task.TREE = tree
        try:
            self.assertIn('return 1', self.task.read_text(MODULE), 'read in the tree')
        finally:
            self.task.TREE = None
        self.assertIn('sum(values)', self.task.read_text(MODULE), 'without --root : the repository')
        # A proposal made in the tree applies only to it : `--apply` without `--root` refuses it, and a
        # proposal made for the repository is refused in a tree (revérification 2026-12-21).
        (tree / MODULE).write_text('def total(values):\n    return sum(values)\n', encoding='utf-8')
        repository_proposal = json.loads(self._proposal_file().read_text())
        self.task.TREE = tree
        try:
            out = self._proposal_file()
        finally:
            self.task.TREE = None
        with self.assertRaisesRegex(self.task.TaskRefused, "pas pour celui-ci"):
            self.task.apply_output(str(out))
        self.assertIn('return sum(values)\n', (self.root / MODULE).read_text(), 'repository untouched')
        self.task.TREE = tree
        try:
            self.task.apply_output(str(out))
            self.assertIn('sum(values or ())', (tree / MODULE).read_text())
            self.assertFalse(self.task.undo_path(out).exists(), 'nothing to give back in a disposable tree')
            out.write_text(json.dumps(repository_proposal), encoding='utf-8')
            with self.assertRaisesRegex(self.task.TaskRefused, "pas pour celui-ci"):
                self.task.apply_output(str(out))
        finally:
            self.task.TREE = None


class TaskRoleOnTheDevSurfaceTest(SimpleTestCase):
    """La surface (assistant, Discord, MCP) lance le rôle ; elle ne peut pas l'APPLIQUER."""

    def test_the_surface_admits_task_files_write_and_never_apply(self):
        from wama.common.services.dev_tools import DevToolError, role_command
        argv = role_command('task', {'task': 'où est X ?', 'files': 'wama/a.py', 'write': True})
        self.assertEqual(['--task', 'où est X ?', '--files', 'wama/a.py', '--write'], argv[2:])
        for flag in ('apply', 'undo'):
            with self.assertRaises(DevToolError):
                role_command('task', {flag: 'wama-dev-ai/outputs/task_x.json'})

    def test_the_explanation_says_the_zones_the_guards_touched_the_tests_and_the_way_back(self):
        """Fabien, 2026-12-26 : the assistant modifies « sur proposition et après explications ». What the
        administrator reads before the « oui » — and nothing is decided for a tree of the code bench (M7),
        nor for a proposal its command would refuse."""
        from wama.common.services.dev_tools import task_output_plan
        data = {'task': 'corrige', 'proposal': {'edits': [{'path': 'wama/a.py'}, {'path': 'wama/tests_a.py'}],
                                                'summary': 'la cause, a.py:3', 'tests': ['wama.tests_a']},
                'guard_notes': ['une ligne changée nomme unlink']}
        plan = task_output_plan(data)
        self.assertTrue(plan['applicable'])
        for said in ('correctif', 'la cause, a.py:3', 'nomme unlink', 'wama.tests_a', 'dev_undo_task',
                     "rien n'est commité"):
            self.assertIn(said, plan['summary'])
        self.assertFalse(task_output_plan({**data, 'root': '/tmp/wama_code_bench/x'})['applicable'])
        deep = task_output_plan({**data, 'proposal': {'edits': [{'path': 'wama/settings.py'}]}})
        self.assertEqual(False, deep['applicable'])
        self.assertIn('dev PROFOND', deep['reason'])
        checked = task_output_plan({**data, 'mechanical_checks': ['édit 1 : `old` trouvé 0 fois']})
        self.assertEqual((False, 'édit 1 : `old` trouvé 0 fois'), (checked['applicable'], checked['reason']))

    def test_deciding_a_proposal_runs_the_terminal_command_then_its_tests_for_an_administrator_only(self):
        """2026-12-25 (Fabien : « débloquer » the code changes proposed in WAMA) : `ROLES['task']['decides']`
        applies through `run_task.py --apply` itself — the same checks, redone on today's files — and
        refuses before running anything otherwise. 2026-12-26 : the tests the proposal names run next, by
        WAMA's test runner, in the background ; Claude is never asked by itself."""
        from wama.common.services import dev_tools
        self.assertEqual('wama.common.services.dev_tools:decide_task_output', dev_tools.ROLES['task']['decides'])
        self.assertFalse(hasattr(dev_tools, 'advance_claude_reviews'), 'no review of its own any more')
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        out = folder / 'task_fix_2026-12-25_10-00.json'

        def write(**data):
            out.write_text(json.dumps({'role': 'task', 'mode': 'write', 'status': 'PENDING_HUMAN_VALIDATION',
                                       'guard_notes': ['une ligne changée nomme approved'],
                                       'proposal': {'tests': ['wama.common.tests.tests_x', 'not a label']},
                                       **data}), encoding='utf-8')

        def marked_applied(argv, *args, **kwargs):
            write(status='APPLIED')
            return mock.Mock(returncode=0, stderr='',
                             stdout="[task] écrit : wama/a.py\n[task] appliquée — rien n'est commité")
        admin, developer = mock.Mock(username='adm'), mock.Mock(username='dev')
        self.enterContext(mock.patch('wama.common.services.backend_proposals.outputs_dir', return_value=folder))
        self.enterContext(mock.patch('wama.accounts.permissions.is_admin_tier', side_effect=lambda u: u is admin))
        self.enterContext(mock.patch.object(dev_tools, 'running_write_job', return_value=None))
        run = self.enterContext(mock.patch.object(dev_tools.subprocess, 'run', side_effect=marked_applied))
        started = self.enterContext(mock.patch.object(dev_tools, 'start_job', return_value={'job_id': 'job-1'}))
        claude = self.enterContext(mock.patch.object(dev_tools, '_start_claude_code'))
        write()
        self.assertFalse(dev_tools.decide_task_output(developer, out.name, True)['done'], 'administrators only')
        write(mode='read')
        self.assertFalse(dev_tools.decide_task_output(admin, out.name, True)['done'], 'a read applies nothing')
        run.assert_not_called()
        write()
        done = dev_tools.decide_task_output(admin, '../../' + out.name, True)
        self.assertEqual((True, ['wama/a.py']), (done['done'], done['written']))
        argv = run.call_args.args[0]
        self.assertEqual(['--apply', str(out)], argv[-2:])
        self.assertTrue(argv[-3].endswith('run_task.py'))
        claude.assert_not_called()
        # The tests named, by the runner of WAMA — a value that is not a label never reaches the command.
        self.assertEqual({'job_id': 'job-1', 'labels': ['wama.common.tests.tests_x']}, done['verification'])
        tool, command = started.call_args.args[1:3]
        self.assertEqual(('operation:tests', ['test', 'wama.common.tests.tests_x', '--keepdb']),
                         (tool, command[2:]))
        self.assertTrue(command[1].endswith('manage.py'))
        stored = json.loads(out.read_text())
        self.assertEqual(('APPLIED', 'adm', 'job-1'), (stored['status'], stored['applied_by'],
                                                      stored['verification']['job_id']))
        self.assertFalse(dev_tools.decide_task_output(admin, out.name, True)['done'], 'decided once')
        # The command refuses (its checks redone on today's files) : said, nothing marked.
        write()
        run.side_effect = lambda *a, **k: mock.Mock(returncode=2, stdout='', stderr="[task] REFUS d'appliquer — contrôles refaits")
        refused = dev_tools.decide_task_output(admin, out.name, True)
        self.assertEqual((False, 'PENDING_HUMAN_VALIDATION'), (refused['done'], json.loads(out.read_text())['status']))
        self.assertIn('REFUS', refused['reason'])
        # Third fresh review : the command dies AFTER its first write (`APPLYING`, set by `apply_output`) —
        # closed like a command past its time, never replayed on half-written files.
        def died_while_writing(*args, **kwargs):
            write(status='APPLYING')
            return mock.Mock(returncode=1, stdout='[task] écrit : wama/a.py', stderr='OSError')
        run.side_effect = died_while_writing
        died = dev_tools.decide_task_output(admin, out.name, True)
        self.assertEqual((False, 'APPLY_INTERRUPTED'), (died['done'], json.loads(out.read_text())['status']))
        self.assertIn('git diff', died['reason'])
        write()
        self.assertTrue(dev_tools.decide_task_output(admin, out.name, False)['done'])
        self.assertEqual(('REJECTED', 'adm'), tuple(json.loads(out.read_text())[k] for k in ('status', 'rejected_by')))

    def test_undoing_an_application_is_an_administrator_s_gesture_after_the_user_s_yes(self):
        from wama.common.services import dev_tools
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        out = folder / 'task_fix_2026-12-26_10-00.json'
        out.write_text(json.dumps({'role': 'task', 'mode': 'write', 'status': 'APPLIED'}), encoding='utf-8')
        admin, developer = mock.Mock(username='adm'), mock.Mock(username='dev')
        self.enterContext(mock.patch('wama.common.services.backend_proposals.outputs_dir', return_value=folder))
        self.enterContext(mock.patch('wama.accounts.permissions.is_admin_tier', side_effect=lambda u: u is admin))
        self.enterContext(mock.patch.object(dev_tools, 'running_write_job', return_value=None))
        run = self.enterContext(mock.patch.object(dev_tools.subprocess, 'run', return_value=mock.Mock(
            returncode=0, stderr='', stdout='[task] rendu : wama/a.py\n[task] annulée')))
        self.assertIn('dev_undo_task', dev_tools.ADMIN_ONLY)
        self.assertEqual('forbidden', dev_tools.dev_undo_task(developer, out.name, confirm=True)['error'])
        unconfirmed = dev_tools.dev_undo_task(admin, out.name)
        self.assertNotIn('done', unconfirmed)
        run.assert_not_called()
        undone = dev_tools.dev_undo_task(admin, '../' + out.name, confirm=True)
        self.assertEqual((True, ['wama/a.py']), (undone['done'], undone['restored']))
        self.assertEqual(['--undo', str(out)], run.call_args.args[0][-2:])

    def test_one_decision_at_a_time_and_none_while_claude_code_writes(self):
        """2026-12-25 (relecture à neuf) : two « Appliquer » close together (supervision + assistant)
        launched two `--apply` — an insertion went in twice ; and a proposal applied while a Claude Code
        task writes in the repository crosses its edits (`running_write_job`, the rule of
        `dev_claude_code`). A command past its time says that files may be half written."""
        from django.core.cache import cache

        from wama.common.services import dev_tools
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        out = folder / 'task_lock_2026-12-25_11-00.json'
        out.write_text(json.dumps({'role': 'task', 'mode': 'write', 'status': 'PENDING_HUMAN_VALIDATION'}),
                       encoding='utf-8')
        admin = mock.Mock(username='adm', pk=1)
        self.enterContext(mock.patch('wama.common.services.backend_proposals.outputs_dir', return_value=folder))
        self.enterContext(mock.patch('wama.accounts.permissions.is_admin_tier', return_value=True))
        run = self.enterContext(mock.patch.object(dev_tools.subprocess, 'run'))
        lock = f'wama:task_decision:{out.name}'
        self.addCleanup(cache.delete, lock)
        cache.add(lock, 2, 60)
        busy = dev_tools.decide_task_output(admin, out.name, True)
        self.assertEqual((False, 'une décision sur cette proposition est déjà en cours'), (busy['done'], busy['reason']))
        cache.delete(lock)
        with mock.patch.object(dev_tools, 'running_write_job', return_value={'id': 'job-7'}):
            crossing = dev_tools.decide_task_output(admin, out.name, True)
        self.assertFalse(crossing['done'])
        self.assertIn('job-7', crossing['reason'])
        run.assert_not_called()
        self.assertIsNone(cache.get(lock), 'the lock is given back after the decision')
        run.side_effect = subprocess.TimeoutExpired('run_task.py', dev_tools.TASK_APPLY_TIMEOUT_S)
        with mock.patch.object(dev_tools, 'running_write_job', return_value=None):
            late = dev_tools.decide_task_output(admin, out.name, True)
        self.assertFalse(late['done'])
        self.assertIn('git diff', late['reason'])
        self.assertLess(dev_tools.TASK_APPLY_TIMEOUT_S, 120, 'under the web request timeout (gunicorn_conf.py)')
        # Second fresh review : replayed on half-written files, an insertion went in twice. Interrupted,
        # the proposal is closed — a second « Appliquer » launches nothing.
        self.assertEqual('APPLY_INTERRUPTED', json.loads(out.read_text(encoding='utf-8'))['status'])
        run.reset_mock()
        again = dev_tools.decide_task_output(admin, out.name, True)
        self.assertFalse(again['done'])
        run.assert_not_called()


class GitStaysReadOnlyForWhatWamaLaunchesTest(SimpleTestCase):
    """Fabien, 2026-12-26 : « pour git, l'assistant ne sait que consulter, pas commiter ni pusher ». Two
    barriers for any Claude Code task WAMA launches : the CLI refuses git's writing commands, and git itself
    refuses to move a reference or to push (hooks branched by the task's environment alone)."""

    def test_neither_the_cli_nor_git_lets_a_launched_task_write_history(self):
        from wama.common.services import claude_code
        with mock.patch.object(claude_code, 'chemin_cli', return_value='claude'):
            for writing in (False, True):
                argv = claude_code.prepare('x', ecriture=writing)['argv']
                start = argv.index('--disallowedTools') + 1
                refused = argv[start:argv.index('--allowedTools') if '--allowedTools' in argv else len(argv)]
                for rule in ('Bash(git commit:*)', 'Bash(git push:*)', 'Bash(git -C:*)', 'Bash(git update-ref:*)'):
                    self.assertIn(rule, refused)
        env = claude_code._environnement()
        self.assertEqual(claude_code.GIT_READ_ONLY_ENV, {k: env[k] for k in claude_code.GIT_READ_ONLY_ENV})
        windows = claude_code._environnement(oauth_token='t', windows=True)
        self.assertTrue(set(claude_code.GIT_READ_ONLY_ENV) <= set(windows['WSLENV'].split(':')))
        hooks = Path(settings.BASE_DIR) / env['GIT_CONFIG_VALUE_0']
        # A throwaway repository : a commit passes without the environment, nothing moves with it.
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        base = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        ident = ['-c', 'user.email=probe@example.invalid', '-c', 'user.name=probe']

        def git(*args, read_only=False):
            return subprocess.run(['git', '-C', str(folder / 'repo'), *ident, *args], capture_output=True,
                                  text=True, env={**base, **(env_ro if read_only else {})})
        subprocess.run(['git', 'init', '-q', str(folder / 'repo')], check=True, env=base)
        (folder / 'repo' / 'scripts').mkdir()
        shutil.copytree(hooks, folder / 'repo' / env['GIT_CONFIG_VALUE_0'])
        env_ro = claude_code.GIT_READ_ONLY_ENV
        self.assertEqual(0, git('commit', '-q', '--allow-empty', '-m', 'base').returncode)
        self.assertNotEqual(0, git('commit', '-q', '--allow-empty', '-m', 'x', read_only=True).returncode)
        tree = git('commit-tree', 'HEAD^{tree}', '-p', 'HEAD', '-m', 'y', read_only=True).stdout.strip()
        self.assertNotEqual(0, git('update-ref', 'HEAD', tree, read_only=True).returncode)
        subprocess.run(['git', 'init', '-q', '--bare', str(folder / 'remote.git')], check=True, env=base)
        self.assertNotEqual(0, git('push', '-q', str(folder / 'remote.git'), 'HEAD:refs/heads/main',
                                   read_only=True).returncode)
        self.assertEqual(0, git('status', '--short', read_only=True).returncode, 'reading stays open')
        self.assertEqual('1', git('rev-list', '--count', 'HEAD').stdout.strip())
