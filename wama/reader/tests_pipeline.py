"""The reader card carries a PIPELINE — `WAMA_APP_GENERATION_ROUTE §10.6`, decision of Fabien
(2026-10-13): « every application must work as a pipeline ». Until then its task read the
document then formatted it with an LLM whose failure was SWALLOWED (the raw text returned under a
« done » card, without a word), and its analysis lived in a separate task nothing called.

What is held here, and why each point:

  * three processes — read, format (optional, ON by default: it always happened), analyze
    (optional) ;
  * a failed formatting shows on ITS line, the read text stays and the card is a success ;
  * changing the language model does not read the document again (olmOCR: ~10 min to load) ;
  * the native text of a digital PDF is kept as is, as before ;
  * the launcher no longer erases what the processes rendered ; the analysis « on demand » is
    the ▶ of its process ;
  * the language model a card designates is read by ONE common brick (`llm_utils.card_llm`).
"""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from wama.common.models import JOB_FAILURE, JOB_SUCCESS
from wama.common.services import process_runs
from wama.reader import tasks
from wama.reader.function_specs import PIPELINE
from wama.reader.models import ReadingItem
from wama.reader.tests_model_keys import _FakeOCR


def _orientation_draw(spec, kwargs) -> bool:
    """The draw of the page classifier (`orientation_model`, 2026-12-14) : a draw of its own,
    which the tests of the second reader leave aside — they count the second reader's. At the
    launch it is drawn from its select (`auto_model.launch_key` : `field=`, no spec), in the glue
    on its task."""
    from wama.reader.utils.model_config import PAGE_ORIENTATION_TASK
    return (kwargs.get('field') == 'orientation_model'
            or (spec or {}).get('task') == PAGE_ORIENTATION_TASK)


class _Cards(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user('reader_pipeline', password='x')
        self.engine_runs, self.formats, self.analyses = 0, [], []
        self.format_error = None
        self.accounts = []          # the account each analysis call was made for
        # What the small vision model says of the pages (`page_kind.document_kind`) — nothing by
        # default : no test asks a real model.
        self.pages_seen = []
        self.found_kind = {'kind': None, 'pages': [], 'model': 'vision-m', 'error': 'muet'}
        # The page types two readers at least are measured on (`internal_quality.measured_families`).
        self.measured = {'handwritten', 'table'}

    def _card(self, name='scan.png', **fields):
        fields.setdefault('backend', 'reader:doctr')
        fields.setdefault('status', 'RUNNING')
        return ReadingItem.objects.create(user=self.user, input_file=f'reader/x/input/{name}',
                                          original_filename=name, **fields)

    # ── stand-ins ──────────────────────────────────────────────────────────────────────────
    def _engine(self, key, user=None, task=''):
        self.engine_runs += 1
        return _FakeOCR()

    def _chat(self, messages, **kwargs):
        if self.format_error:
            return None, self.format_error
        self.formats.append((messages[-1]['content'], kwargs.get('model'), kwargs.get('provider')))
        return '# Extracted', None

    def _summary(self, text, **kwargs):
        self.analyses.append((text, kwargs.get('model'), kwargs.get('provider')))
        self.accounts.append(kwargs.get('user'))
        return {'summary': 'A scan.', 'key_points': ['one'], 'action_items': []}

    def _kind(self, path, kinds, folder, **kwargs):
        self.pages_seen.append(path)
        return self.found_kind

    def _run(self, card, process=None, native=None):
        ReadingItem.objects.filter(pk=card.pk).update(status='RUNNING')
        with mock.patch('wama.common.backends.manager.backend_instance_for_key',
                        side_effect=self._engine), \
                mock.patch('wama.common.services.page_kind.document_kind', side_effect=self._kind), \
                mock.patch('wama.model_manager.services.internal_quality.measured_families',
                           side_effect=lambda: self.measured), \
                mock.patch('wama.common.backends.ocr_base.upright_image',
                           side_effect=lambda path, folder: path, create=True), \
                mock.patch.object(tasks, '_try_direct_extraction', return_value=native or ''), \
                mock.patch.object(tasks, '_count_pdf_pages', return_value=1), \
                mock.patch('wama.common.utils.llm_utils.get_describer_model',
                           return_value='tier-llm'), \
                mock.patch('wama.common.utils.llm_utils.llm_chat', side_effect=self._chat), \
                mock.patch('wama.common.utils.llm_utils.generate_structured_summary',
                           side_effect=self._summary), \
                mock.patch('wama.common.utils.preview_utils.publish_partial_text'), \
                mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
            tasks.read_document_task.run(card.pk, process)
        card.refresh_from_db()
        return card

    def _states(self, card):
        return {row.node_id: row.status for row in process_runs.lines(card)}


class ProcessesTest(_Cards):

    def _keys(self, card):
        return [s.key for s in PIPELINE.applicable(card, PIPELINE.requested_model(card))]

    def test_a_card_reads_then_formats_and_analyses_when_asked(self):
        self.assertEqual(['read', 'format'], self._keys(self._card()))
        self.assertEqual(['read', 'format', 'analyze'],
                         self._keys(self._card(generate_analysis=True)))
        self.assertEqual(['read'], self._keys(self._card(format_markdown=False)))


class ReadingRunTest(_Cards):

    def test_each_process_has_its_line_and_the_read_text_is_kept_raw(self):
        card = self._run(self._card(generate_analysis=True))
        self.assertEqual('SUCCESS', card.status)
        self.assertEqual({'read': JOB_SUCCESS, 'format': JOB_SUCCESS, 'analyze': JOB_SUCCESS},
                         self._states(card))
        self.assertEqual(('extracted text', '# Extracted'), (card.raw_result, card.result_text))
        self.assertEqual('extracted text', self.formats[0][0], 'the READ text is formatted')
        self.assertEqual('# Extracted', self.analyses[0][0], 'the analysis reads the final text')
        self.assertIn('A scan.', card.analysis)

    def test_under_auto_the_remote_model_drawn_for_the_account_formats_and_analyses(self):
        """2026-12-10 (after lot #3871) : « auto » takes the remote model the common draw gives the
        card's account (`llm_utils.card_llm_key`) — called with HIS access (`chat_with_source`, never
        `llm_chat` with the instance key), and both lines name it. Counter-test : without an open
        cloud, the local rule decides as before."""
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='albert:gpt-test', name='gpt-test', model_type='llm',
                               source='albert', execution='cloud', is_downloaded=True)
        remote = []
        with mock.patch('wama.common.utils.llm_utils.drawn_llm', return_value='albert:gpt-test'), \
                mock.patch('wama.common.utils.llm_utils.chat_with_source',
                           side_effect=lambda source, model, messages, **kw:
                           remote.append((source, model, kw.get('user'))) or ('# Remote', None)):
            card = self._run(self._card(generate_analysis=True))
        self.assertEqual('SUCCESS', card.status)
        self.assertEqual([('albert', 'gpt-test', self.user)], remote, 'the formatting')
        self.assertEqual(('gpt-test', 'albert'), self.analyses[0][1:])
        self.assertEqual([self.user], self.accounts, 'the analysis is made for the account')
        lines = {row.node_id: row.model_key for row in process_runs.lines(card)}
        self.assertEqual(('albert:gpt-test', 'albert:gpt-test'), (lines['format'], lines['analyze']))
        self.assertEqual([], self.formats, 'nothing went through the instance key')
        # Counter-test : nothing drawn → the tier, locally.
        self.analyses.clear()
        with mock.patch('wama.common.utils.llm_utils.drawn_llm', return_value=''):
            self._run(self._card(generate_analysis=True))
        self.assertEqual(('tier-llm', None), self.formats[-1][1:])
        self.assertEqual(('', None), self.analyses[0][1:])

    def test_a_reading_cut_at_its_first_pass_shows_a_badge_until_a_clean_reading(self):
        """2026-10-29, decision of Fabien: the engine cut a looping reading at its first pass —
        the card SAYS it next to the word count (the cut can be wrong both ways). Checked on the
        SERVED page, and a later clean reading takes the badge away."""
        cut = _FakeOCR()
        cut.cut_pages = [2]
        self._engine = lambda key, user=None, task='': cut
        card = self._run(self._card())
        notices = process_runs.line(card, 'read').output_summary.get('notices')
        self.assertEqual(['ocr_loop_cut'], [n['key'] for n in notices])
        self.assertIn('(page 2)', notices[0]['title'])
        # The access gate is CROSSED, not bypassed (`AppAccessMiddleware`, lesson of the
        # synthesizer): the reader is open to the `recherche` role.
        from django.contrib.auth.models import Group
        from wama.accounts.permissions import GROUP_PREFIX
        self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}recherche')[0])
        client = Client()
        client.force_login(self.user)
        served = client.get(reverse('reader:index'))
        self.assertEqual(200, served.status_code)
        page = served.content.decode()
        self.assertIn('wama-chip--warning', page)
        self.assertIn('Lecture coupée', page)

        self._engine = lambda key, user=None, task='': _FakeOCR()
        card = self._run(card)
        self.assertEqual([], process_runs.line(card, 'read').output_summary.get('notices'))
        self.assertNotIn('Lecture coupée', client.get(reverse('reader:index')).content.decode())

    def test_auto_reads_with_the_next_engine_when_the_first_one_fails(self):
        """2026-12-04: « auto » had drawn an engine that failed on a handwritten note, and the card
        stopped there while others were installed. An engine the USER chose fails and says so."""
        from wama.reader import tasks

        class Broken(_FakeOCR):
            def run(self, work_file, **kwargs):
                raise RuntimeError('token repeat limit')
        self._engine = lambda key, user=None, task='': Broken() if key == 'ollama:first:1b' else _FakeOCR()
        asked = []

        def draw(item=None, failed=(), ctx=None):
            asked.append(list(failed))
            return 'ollama:second:1b' if failed else 'ollama:first:1b'
        with mock.patch.object(tasks, '_select_best_backend', side_effect=draw):
            card = self._run(self._card(backend='auto'))
        self.assertEqual([[], ['ollama:first:1b']], asked, 'the failed engine is set aside')
        self.assertEqual(('SUCCESS', 'ollama:second:1b'), (card.status, card.used_backend))
        chosen = self._run(self._card(backend='ollama:first:1b'))
        self.assertEqual('FAILURE', chosen.status)
        self.assertIn('token repeat limit', chosen.error_message)

    def test_auto_draws_the_reader_measured_best_on_the_page_type(self):
        """2026-12-06, Fabien : « adapter la sélection automatique du modèle en fonction de ce qu'il
        fait le mieux » — by document, the type asked of a small vision model page by page. The
        type ranks the draw and goes to the engine as its hint ; a declared type is not asked ; an
        engine the user chose is not drawn, so nothing is asked."""
        seen = []

        class Hint(_FakeOCR):
            def run(self, work_file, mode='auto', language='', progress_callback=None,
                    on_partial=None):
                seen.append(mode)
                return super().run(work_file, mode, language, progress_callback, on_partial)
        self._engine = lambda key, user=None, task='': Hint()
        families = []

        def draw(item=None, failed=(), ctx=None):
            # the family the common draw receives for this launch (`auto_model.launch_family`)
            from wama.common.utils.auto_model import launch_family
            families.append(launch_family('reader', item, ctx, detect=False))
            return 'ollama:hand:1b'
        self.found_kind = {'kind': 'handwritten', 'pages': [(0, 'handwritten')],
                           'model': 'vision-m', 'error': ''}
        with mock.patch.object(tasks, '_select_best_backend', side_effect=draw):
            card = self._run(self._card(backend='auto'))
            declared = self._run(self._card(backend='auto', mode='table'))
        self.assertEqual(('SUCCESS', 'ollama:hand:1b'), (card.status, card.used_backend))
        self.assertEqual((['handwritten', 'table'], ['handwritten', 'table']), (families, seen))
        self.assertEqual(1, len(self.pages_seen), 'a declared type is not asked')
        chosen = self._run(self._card(backend='reader:doctr'))
        self.assertEqual('SUCCESS', chosen.status)
        self.assertEqual(1, len(self.pages_seen), 'an engine the user chose : no page is asked')
        self.assertEqual('auto', seen[-1], 'and the engine reads the declared mode')
        self.measured = {'coding'}
        with mock.patch.object(tasks, '_select_best_backend', side_effect=draw):
            unmeasured = self._run(self._card(backend='auto'))
        self.assertEqual(('SUCCESS', 1, ''), (unmeasured.status, len(self.pages_seen), families[-1]),
                         'no page type measured : nothing is asked, the whole measure ranks')

    def test_the_page_type_reaches_the_common_draw_and_is_asked_once_per_launch(self):
        """Relecture du 2026-12-07 : the type found must REACH the common draw (`benchmark_family`),
        and a re-delivery of the same launch (the drawn reader was being installed) takes the type
        it already found instead of asking its pages again. The detector is the one the schema
        DECLARES (`options_resolution.detected_by`), run by the common draw — not by the Reader."""
        from types import SimpleNamespace
        from wama.common.utils.auto_model import launch_family
        kept = {}
        ctx = SimpleNamespace(progress=lambda *a: None, console=lambda *a, **k: None, last_pct=3,
                              recall=lambda name, default=None: kept.get(name, default),
                              remember=kept.__setitem__)
        card = self._card(backend='auto', mode='auto')
        self.found_kind = {'kind': 'table', 'pages': [(0, 'table')], 'model': 'vision-m', 'error': ''}
        with mock.patch('wama.common.services.page_kind.document_kind', side_effect=self._kind), \
                mock.patch('wama.model_manager.services.internal_quality.measured_families',
                           side_effect=lambda: self.measured), \
                mock.patch('wama.model_manager.services.select_model_id',
                           return_value='k') as draw:
            tasks._select_best_backend(card, (), ctx)
            tasks._select_best_backend(card, ())
            # a re-delivery : a new context, the same launch memory
            again = SimpleNamespace(**{k: v for k, v in vars(ctx).items()
                                       if k != 'detected_family'})
            found = launch_family('reader', card, again)
        # without the launch context, no type : the whole measure ranks ('' restricts nothing)
        self.assertEqual(['table', None], [c.kwargs.get('benchmark_family') or None
                                           for c in draw.call_args_list])
        self.assertEqual(('table', 1), (found, len(self.pages_seen)))

    def test_the_pages_are_sorted_where_the_reading_will_be_done(self):
        """2026-12-25 : the draw made without the type says remote or local, once per launch ; an account
        without remote models draws nothing for it and its pages stay on the machine."""
        from types import SimpleNamespace
        from wama.common.utils.auto_model import launch_family
        asked = []

        def sort(item, kinds, ctx, remote=False):
            asked.append(remote)
            return 'table'
        for opened, drawn, remote, draws in ((True, 'far', True, 1), (True, 'near', False, 1),
                                             (False, 'far', False, 0)):
            ctx = SimpleNamespace(progress=lambda *a: None, console=lambda *a, **k: None, last_pct=3,
                                  recall=lambda name, default=None: default, remember=lambda *a: None)
            card = self._card(backend='auto', mode='auto')
            with mock.patch('wama.common.services.page_kind.card_kind', side_effect=sort), \
                    mock.patch('wama.model_manager.services.internal_quality.measured_families',
                               side_effect=lambda: self.measured), \
                    mock.patch('wama.common.utils.auto_model.opens_remote', return_value=opened), \
                    mock.patch('wama.common.utils.auto_model.declared_cloud_keys', return_value=None), \
                    mock.patch('wama.model_manager.services.cloud_models.is_cloud_key',
                               side_effect=lambda key: key == 'far'), \
                    mock.patch('wama.model_manager.services.select_model_id', return_value=drawn) as draw:
                self.assertEqual('table', launch_family('reader', card, ctx))
                self.assertEqual('table', launch_family('reader', card, ctx))
            self.assertEqual((remote, draws), (asked.pop(), draw.call_count))
            self.assertEqual([], asked)
            if draws:
                self.assertFalse(draw.call_args.kwargs.get('benchmark_family'), 'drawn without the type')

    def test_the_layout_an_engine_renders_is_not_reworked_by_a_model_that_sees_no_page(self):
        """Measured on a real note: the struck-out words came back in bold."""
        class Structured(_FakeOCR):
            @classmethod
            def renders_structure(cls, key):
                return True

            def run(self, work_file, **kwargs):
                return 'le ~~lundi~~ mardi'
        self._engine = lambda key, user=None, task='': Structured()
        with mock.patch('wama.common.backends.manager.backend_for_key', return_value=Structured):
            card = self._run(self._card())
        self.assertEqual(('le ~~lundi~~ mardi', []), (card.result_text, self.formats))

    def test_a_failed_formatting_shows_on_its_line_and_keeps_the_read_text(self):
        self.format_error = 'Ollama is down'
        card = self._run(self._card())
        self.assertEqual('SUCCESS', card.status)
        self.assertEqual(JOB_FAILURE, self._states(card)['format'])
        self.assertEqual('extracted text', card.result_text)

    def test_changing_the_language_model_does_not_read_the_document_again(self):
        card = self._run(self._card(generate_analysis=True))
        ReadingItem.objects.filter(pk=card.pk).update(llm_model='ollama:qwen3.8:latest')
        card.refresh_from_db()
        self.assertEqual({'format', 'analyze'}, PIPELINE.refresh(card))
        self._run(card)
        self.assertEqual(1, self.engine_runs, 'the document was read once')
        self.assertEqual(('qwen3.8:latest', 'ollama'), self.formats[-1][1:])
        self.assertEqual(('qwen3.8:latest', 'ollama'), self.analyses[-1][1:])

    def test_the_native_text_of_a_digital_pdf_is_kept_as_is(self):
        card = self._run(self._card('doc.pdf'), native='Native text.')
        self.assertEqual(('fitz_direct', 'Native text.'), (card.used_backend, card.result_text))
        self.assertEqual((0, []), (self.engine_runs, self.formats))

    def test_the_analysis_replayed_alone_keeps_the_text(self):
        card = self._run(self._card(generate_analysis=True))
        card = self._run(card, process='analyze')
        self.assertEqual((1, 1, 2), (self.engine_runs, len(self.formats), len(self.analyses)))
        self.assertEqual('# Extracted', card.result_text)


class SecondReadingTest(_Cards):
    """2026-12-04: correcting a reading with a model changes nothing (it keeps the text it is shown) ;
    two INDEPENDENT readings show where to look. The second one never writes the text of the card."""

    FIRST = 'La réunion du lundi porte sur le budget du laboratoire et les prochains essais.'

    def setUp(self):
        super().setUp()
        self.second = self.FIRST.replace('lundi', 'mardi')
        self.keys, self.judged, self.pick = [], [], '2'

        def engine(key, user=None, task=''):
            self.keys.append((key, task))
            texts = {'reader:doctr': self.FIRST}

            class Reader(_FakeOCR):
                def run(inner, work_file, **kwargs):
                    return texts.get(key, self.second)
            return Reader()
        self._engine = engine

    def _chat(self, messages, **kwargs):
        if '"picks"' not in messages[-1]['content']:
            return super()._chat(messages, **kwargs)
        self.judged.append(kwargs.get('model'))           # the judge of the two readings
        if not self.pick:
            return None, 'the language model is down'
        return json.dumps({'picks': [{'i': 0, 'pick': self.pick}]}), None

    def _read(self, **fields):
        return self._run(self._card(format_markdown=False, second_reading=True, **fields))

    def test_the_language_model_of_the_card_sorts_the_disagreements_and_never_fails_the_reading(self):
        """2026-12-05, Fabien's track C (`WAMA_QUALITE §0`) : what the judge keeps from the FIRST reading
        is not proposed ; a judge that fails proposes everything and says so — the reading succeeds."""
        from wama.common.services import text_proposals
        for pick, shown, notices in (('2', 1, []), ('1', 0, []), ('', 1, ['judge_failed'])):
            with self.subTest(pick=pick):
                self.pick = pick
                card = self._read(second_model='ollama:seer:4b', llm_model='ollama:judge:8b')
                self.assertEqual(shown, len(text_proposals.rows(card)))
                summary = process_runs.line(card, 'second_read').output_summary
                self.assertEqual(notices, [n['key'] for n in summary.get('notices') or []])
                self.assertEqual(JOB_SUCCESS, self._states(card)['second_read'])
        self.assertEqual({'judge:8b'}, set(self.judged), "the card's language model judges")
        self.judged.clear()
        card = self._read(second_model='ollama:seer:4b', llm_model='ollama:seer:4b')
        notices = process_runs.line(card, 'second_read').output_summary.get('notices') or []
        self.assertEqual(([], ['judge_is_reader'], 1), (self.judged, [n['key'] for n in notices],
                                                         len(text_proposals.rows(card))),
                         'a reader never judges its own reading (the guard of `qc.py`)')

    def test_what_the_two_readings_read_otherwise_becomes_proposals_and_the_text_stays(self):
        from wama.common.services import text_proposals
        card = self._read(second_model='ollama:seer:4b')
        # Both readers run under the OCR contract (the first one too since 2026-12-18 : a language
        # model that sees is offered to it).
        self.assertEqual([('reader:doctr', 'ocr'), ('ollama:seer:4b', 'ocr')], self.keys,
                         'a language model that sees is asked to READ')
        self.assertEqual((self.FIRST, self.second), (card.result_text, card.second_text))
        rows = text_proposals.rows(card)
        self.assertEqual(['second_reading'], [r['source'] for r in rows])
        self.assertEqual(self.second, text_proposals.applied(self.FIRST, rows))
        self.assertEqual(JOB_SUCCESS, self._states(card)['second_read'])

    def test_auto_never_gives_the_second_reading_to_the_first_reader(self):
        asked = []

        def draw(requested, *, spec=None, exclude=None, **kwargs):
            if _orientation_draw(spec, kwargs):
                return ''
            asked.append((spec['task'], list(exclude)))
            return 'ollama:seer:4b' if spec['task'] == 'text-generation' else ''
        with mock.patch('wama.common.utils.auto_model.resolve_model_choice', side_effect=draw):
            self._read()
        self.assertEqual([('ocr', ['reader:doctr']), ('text-generation', ['reader:doctr'])], asked,
                         'another OCR first, a language model that sees when there is none')
        self.assertEqual('ollama:seer:4b', self.keys[-1][0])

    def test_the_second_reader_is_drawn_on_the_same_page_type(self):
        """Relecture du 2026-12-07 : two draws for one card, both ranked on the type of its pages."""
        families = []

        def draw(requested, *, spec=None, exclude=None, **kwargs):
            if _orientation_draw(spec, kwargs):
                return ''
            # The language-model select draws through the same brick since 2026-12-12 (« auto »
            # aligned) : only the second reader's draw, made on a spec, is counted here.
            if spec is not None:
                families.append(kwargs.get('benchmark_family'))
            return 'ollama:seer:4b'
        with mock.patch('wama.common.utils.auto_model.resolve_model_choice', side_effect=draw):
            self._read(mode='table')
            self._read()
        self.assertEqual(['table', None], families)

    def test_the_second_reader_is_known_before_its_queue_is_chosen(self):
        """2026-12-25 : its « auto » was only settled inside the step, on the GPU queue, a remote reader
        included. Drawn once, before the queue ; a PDF read from its own text has no second reader."""
        from wama.common.utils import task_skeleton
        from wama.model_manager.models import AIModel
        from wama.reader.function_specs import PIPELINE
        AIModel.objects.get_or_create(model_key='albert:seer', defaults={
            'name': 'm', 'model_type': 'llm', 'source': 'albert', 'execution': 'cloud'})
        spec = next(s for s in PIPELINE.specs if s.key == 'second_read')
        for drawn, first, remote, draws in (('albert:seer', 'reader:doctr', True, 1),
                                            ('ollama:seer:4b', 'reader:doctr', False, 1),
                                            ('albert:seer', 'fitz_direct', False, 0)):
            card = self._card(second_reading=True, used_backend=first)
            with self.subTest(drawn=drawn, first=first), \
                    mock.patch.object(tasks, '_draw_second_reader', return_value=drawn) as draw:
                ctx = task_skeleton.TaskContext('reader', ReadingItem, card)
                self.assertEqual(remote, task_skeleton._plays_remote(PIPELINE, spec, ctx))
                self.assertEqual(remote, task_skeleton._plays_remote(PIPELINE, spec, ctx))
                self.assertEqual(draws, draw.call_count)

    def test_auto_opens_the_remote_readers_and_never_the_first_one_served_elsewhere(self):
        """2026-12-05 : LightOnOCR lu d'abord dans son GGUF par Ollama, puis par Albert, est le même
        lecteur — rien ne se croise. Et le tirage NOMME son propre select, `second_model` (pas celui du premier) :
        le tirage commun ouvre les distants de ce select, et ceux que « cloud si WAMA est saturé »
        ouvre (2026-12-14) — lus par la brique elle-même depuis le 2026-12-15, gardés au commun
        (`tests_auto_model.CloudWhenSaturatedTest`, domaine explicite + select nommé)."""
        asked, fields = [], []

        def draw(requested, *, spec=None, exclude=None, **kwargs):
            if _orientation_draw(spec, kwargs):
                return ''
            fields.append(kwargs.get('field'))
            asked.append((list(exclude), kwargs.get('app_id'), kwargs.get('field')))
            return 'ollama:seer:4b'
        with mock.patch('wama.common.utils.auto_model.resolve_model_choice', side_effect=draw), \
                mock.patch('wama.common.utils.auto_model.same_model_keys',
                           return_value=['reader:doctr', 'albert:doctr-twin']):
            self._read()
        self.assertEqual((['reader:doctr', 'albert:doctr-twin'], 'reader', 'second_model'), asked[0])
        # Le juge, après lui, tire avec le select du modèle de langage (2026-12-10, `field='llm_model'`).
        self.assertIn('llm_model', fields)

    def test_two_readings_with_nothing_in_common_propose_nothing_and_say_so(self):
        from wama.common.services import text_proposals
        self.second = 'Completely unrelated words that were never written on that page at all, sorry.'
        card = self._read(second_model='ollama:seer:4b')
        self.assertEqual([], text_proposals.rows(card))
        notices = process_runs.line(card, 'second_read').output_summary.get('notices')
        self.assertEqual(['readings_apart'], [n['key'] for n in notices])

    def test_a_native_pdf_is_not_read_again_and_a_failed_second_reading_keeps_the_first(self):
        card = self._run(self._card('doc.pdf', second_reading=True), native='Native text.')
        self.assertEqual([], self.keys)
        self.assertEqual('Native text.', card.result_text)

        def broken(key, user=None, task=''):
            if key == 'ollama:seer:4b':          # the second reader only
                raise RuntimeError('out of memory')
            return _FakeOCR()
        self._engine = broken
        card = self._read(second_model='ollama:seer:4b')
        self.assertEqual(('SUCCESS', 'extracted text'), (card.status, card.result_text))
        self.assertEqual(JOB_FAILURE, self._states(card)['second_read'])


class ViewsTest(_Cards):

    def setUp(self):
        super().setUp()
        from django.contrib.auth.models import Group

        from wama.accounts.permissions import GROUP_PREFIX
        for role in ('communication', 'recherche'):     # the profiles that open the reader
            self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
        self.client = Client(HTTP_HOST='localhost')
        self.client.force_login(self.user)

    def test_the_launcher_no_longer_erases_what_the_processes_rendered(self):
        from wama.reader.views import _reset_for_relaunch
        card = self._run(self._card(generate_analysis=True))
        _reset_for_relaunch(card)
        self.assertTrue(card.result_text and card.raw_result and card.analysis)

    def test_the_analysis_on_demand_is_the_play_of_its_process(self):
        card = self._run(self._card())
        ReadingItem.objects.filter(pk=card.pk).update(status='SUCCESS')
        with mock.patch.object(tasks.read_document_task, 'apply_async',
                               return_value=mock.Mock(id='t-1')) as launch:
            response = self.client.post(reverse('reader:analyze', args=[card.pk]))
        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual({'process': 'analyze'}, launch.call_args.kwargs['kwargs'])
        card.refresh_from_db()
        self.assertTrue(card.generate_analysis)
        self.assertEqual('# Extracted', card.result_text, 'the text is kept')

    def test_a_switched_off_analysis_is_not_served(self):
        card = self._run(self._card(generate_analysis=True))
        ReadingItem.objects.filter(pk=card.pk).update(generate_analysis=False)
        data = self.client.get(reverse('reader:progress', args=[card.pk])).json()
        self.assertEqual('', data['analysis'])
        self.assertIn('processes', data, 'the strip of processes follows the treatment')


class CardLanguageModelTest(SimpleTestCase):
    """The common reading of a card's `llm_model` select — the describer and the reader."""

    def test_auto_keeps_the_app_behaviour_and_a_key_designates_a_local_model(self):
        from wama.common.utils.llm_utils import card_llm
        self.assertEqual(('tier', None), card_llm('auto', auto=lambda: 'tier'))
        self.assertEqual(('', None), card_llm('auto'))
        self.assertEqual(('gemma4:12b', 'ollama'), card_llm('ollama:gemma4:12b'))

    def test_a_remote_model_is_refused_rather_than_called_with_the_instance_key(self):
        from wama.common.utils.llm_utils import card_llm
        with self.assertRaises(ValueError):
            card_llm('albert:gpt-oss-120b', owner='le Reader')

    def test_a_select_that_opens_the_remote_models_designates_one_at_its_provider(self):
        """2026-12-10 : the reader's `llm_model` declares `options_cloud` — a remote key is its
        provider's model, called for the card's account (counter-test : a select that does not open
        them still refuses it)."""
        from wama.common.utils.llm_utils import card_llm
        self.assertEqual(('gpt-oss-120b', 'albert'),
                         card_llm('albert:gpt-oss-120b', owner='le Reader', app_id='reader'))
        with self.assertRaises(ValueError):
            card_llm('albert:gpt-oss-120b', owner='le Reader', app_id='reader',
                     field='score_model')


class NativeTextTest(SimpleTestCase):
    """2026-10-29 — the native text is taken only when EVERY page has a text layer (the common
    test, `document_text.pages_without_text`): a native PDF carrying a scanned annex went past
    the document average, and the annex was lost without a word."""

    def test_a_native_pdf_with_a_scanned_page_goes_to_the_ocr(self):
        import shutil
        import tempfile
        from pathlib import Path
        import fitz
        folder = Path(tempfile.mkdtemp(prefix='wama-reader-native-'))
        self.addCleanup(shutil.rmtree, folder, True)
        line = 'A native page with plenty of selectable text on it.'
        with fitz.open() as pdf:
            for _ in range(3):
                pdf.new_page().insert_text((72, 100), line)
            pdf.save(str(folder / 'native.pdf'))
            scanned = pdf.new_page()
            scanned.insert_image(scanned.rect, pixmap=pdf[0].get_pixmap(dpi=50))
            pdf.save(str(folder / 'annex.pdf'))
        self.assertIn(line, tasks._try_direct_extraction(str(folder / 'native.pdf')))
        self.assertEqual('', tasks._try_direct_extraction(str(folder / 'annex.pdf')))


class PageOrientationModelAskedTest(_Cards):
    """2026-11-02 — the page orientation classifier that straightens an image before ANY OCR
    engine is a catalogue row of its own, installed by the route: the reading asks for it (it used
    to be fetched by docTR at first use). A refused installation does not fail the reading — the
    straightening is a comfort. Since 2026-11-10 the OCR CONTRACT declares it
    (`OCRBackend.OPTIONAL_MODELS`) and the route brings it with the engine: the glue no longer
    asks, so a generated twin gets it too."""

    def _asked(self, refuse=False):
        from wama.common.backends.ocr_base import PAGE_ORIENTATION_KEY
        from wama.common.utils import model_readiness
        asked = []

        def ensure_one(key, **kwargs):
            asked.append((key, self.engine_runs))
            if refuse and key == PAGE_ORIENTATION_KEY:
                raise model_readiness.ModelInstallRefused('espace disque insuffisant')
        with mock.patch.object(model_readiness, '_ensure_one', side_effect=ensure_one), \
                mock.patch.object(model_readiness, '_with_backbone', side_effect=lambda key: [key]), \
                mock.patch('wama.common.backends.manager.backend_for_key', return_value=_FakeOCR):
            card = self._run(self._card(format_markdown=False))
        return card, asked, PAGE_ORIENTATION_KEY

    def test_the_classifier_is_asked_with_the_engine_before_it_reads(self):
        card, asked, key = self._asked()
        self.assertEqual('SUCCESS', card.status)
        self.assertIn((key, 0), asked, 'asked before the engine ran')
        self.assertLess(asked.index(('reader:doctr', 0)), asked.index((key, 0)),
                        'the engine first, then what its contract uses')

    def test_a_refused_classifier_does_not_fail_the_reading(self):
        card, asked, key = self._asked(refuse=True)
        self.assertEqual('SUCCESS', card.status)
        self.assertEqual(1, self.engine_runs)

    def test_the_classifier_the_card_designates_is_asked_and_uprights_the_page(self):
        """`ROUTE §10.6` 5.5 (2026-12-14) : a sub-process draws its model by its TASK — the card's
        `orientation_model` is asked of the route after the engine, and the contract uprights
        with it. Under « auto », nothing more than before (the contract brings its own)."""
        from wama.common.backends import ocr_base
        from wama.common.utils import model_readiness
        asked, used = [], []
        with mock.patch.object(model_readiness, '_ensure_one',
                               side_effect=lambda key, **kwargs: asked.append(key)), \
                mock.patch.object(model_readiness, '_with_backbone', side_effect=lambda key: [key]), \
                mock.patch('wama.common.backends.manager.backend_for_key', return_value=_FakeOCR), \
                mock.patch.object(ocr_base, 'upright_document',
                                  side_effect=lambda path, folder, model_key=None:
                                  used.append(model_key) or path):
            card = self._run(self._card(format_markdown=False,
                                        orientation_model='github:other/orientation:v1'))
        self.assertEqual('SUCCESS', card.status)
        self.assertEqual(['github:other/orientation:v1'], used)
        self.assertLess(asked.index('reader:doctr'), asked.index('github:other/orientation:v1'))
