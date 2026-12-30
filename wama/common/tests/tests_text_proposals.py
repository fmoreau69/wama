"""
PROPOSALS on an edited text (`services/text_proposals`, 2026-12-04) — one brick for every app.

What these guards hold, whatever the app :
  • the page and the server find the SAME passage (the browser rules are a twin of the Python ones) ;
  • a text is reviewed WHOLE — it used to be cut at 6 000 characters ;
  • a verbatim is flagged, never reworded ;
  • a refused proposal does not come back, an undone one does, and what the user did is noted when the
    page is saved ;
  • every coherence check has a page where its proposals are applied ;
  • a word corrected by hand is proposed where it comes back, in the text and in the batch ;
  • the judge of two readings answers for each proposal, whichever order it was shown in ;
  • a disagreement made of hesitations, repetitions or punctuation alone is said `minor` : hidden for a text to read,
    kept for a verbatim, never applied while hidden.
"""
import json
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from wama.common.services import text_proposals as tp
from wama.common.utils import llm_utils

TEXT = ("# Titre\n\nLa réunion de l’équipe a commencé tard. La réunion s'est finie tôt.\n\n"
        "Il faut   relire le rapport, puis le rapport annexe.")
SEGMENTS = [{'start_time': 0.0, 'text': 'on dit donc bonjour'}, {'start_time': 4.5, 'text': 'donc voilà'},
            {'start_time': 9.0, 'text': "l'équipe, donc, arrive"}]

#: `(value, passage, at, replacement)` — what each finding rule exists for.
CASES = [
    (TEXT, 'La réunion', 0, 'La séance'),                         # the nearest occurrence…
    (TEXT, 'La réunion', 60, 'La séance'),                        # …which is another one further on
    (TEXT, "l'équipe", 0, 'le groupe'),                           # either apostrophe
    (TEXT, 'Il faut relire', 0, 'On relira'),                     # any run of spaces
    (TEXT, 'port', 0, 'x'),                                       # never in the middle of a word
    (TEXT, 'rapport,', 0, 'compte rendu,'),                       # ends on punctuation
    (TEXT, '', 0, 'x'),
    (TEXT, 'absent', 0, 'x'),
    (TEXT, '# Titre', 0, '# Titre\n\nUn paragraphe ajouté.'),     # an addition keeps what it hangs on
    ('# Titre\n\nUn paragraphe ajouté.\n\nFin.', '# Titre', 0, '# Titre\n\nUn paragraphe ajouté.'),
    (SEGMENTS, 'donc', 4.5, 'alors'),
    (SEGMENTS, 'donc', 9.0, 'alors'),
    (SEGMENTS, 'l’équipe', 0, "l'équipe du projet"),
    (SEGMENTS, 'bonjour donc', 0, 'x'),                           # across two segments : nowhere
]


def _v8():
    from py_mini_racer import MiniRacer
    engine = MiniRacer()
    engine.eval('var window = this;')
    engine.eval((Path(settings.BASE_DIR) / 'staticfiles/common/js/wama-text-proposals.js').read_text(encoding='utf-8'))
    return engine


class ParityTest(SimpleTestCase):

    def test_the_page_and_the_server_find_the_same_passage(self):
        engine, found = _v8(), 0
        for value, passage, at, replacement in CASES:
            row = {'id': 1, 'at': at, 'passage': passage, 'replacement': replacement}
            with self.subTest(passage=passage, at=at):
                for rule, args in (('locate', f'{json.dumps(passage)}, {at}'), ('pending', json.dumps(row))):
                    place = getattr(tp, rule)(value, row)
                    there = json.loads(engine.eval(
                        f'JSON.stringify(window.WamaTextProposals.{rule}({json.dumps(value)}, {args}))'))
                    self.assertEqual(place, there and (there['rank'], there['start'], there['end']), rule)
                    found += place is not None
        self.assertGreater(found, 12, 'the cases still find something')

    def test_the_page_applies_the_proposals_the_server_would(self):
        rows = [{'id': i, 'at': at, 'passage': passage, 'replacement': new}
                for i, (at, passage, new) in enumerate([
                    (0, '# Titre', '# Titre\n\nAjout.'), (11, 'La réunion', 'La séance'),
                    (90, 'relire', 'reprendre'), (90, 'absent', 'x'), (0, 'rapport', '')])]
        engine = _v8()
        for value in (TEXT, [{'start_time': 0.0, 'text': 'La réunion'}, {'start_time': 90.0, 'text': 'on va relire ça'}]):
            with mock.patch.object(tp, 'rows', return_value=rows):
                expected, done = tp.accept(None, value, {r['id'] for r in rows})
            there = json.loads(engine.eval(
                f'JSON.stringify(window.WamaTextProposals.apply({json.dumps(value)}, {json.dumps(rows)}))'))
            self.assertEqual(expected, there['value'])
            self.assertEqual(sorted(done), sorted(p['id'] for p in there['done']))
            self.assertGreaterEqual(len(done), 2)

    def test_the_difference_shows_only_the_words_that_change(self):
        got = json.loads(_v8().eval("JSON.stringify(window.WamaTextProposals.difference("
                                    "'on va relire ce texte', 'on va reprendre tout ce texte'))"))
        self.assertEqual({'before': 'on va ', 'gone': 'relire', 'added': 'reprendre tout', 'after': ' ce texte'}, got)


class ReviewTest(SimpleTestCase):
    """What a check returns — the model is a stand-in that flags one word wherever it sees it."""

    def _review(self, text, **kwargs):
        self.seen = []

        def answer(messages, **call):
            part = messages[-1]['content'].split('Texte à relire :\n')[1]
            self.seen.append(part)
            return json.dumps({'score': 50, 'notes': [], 'passages': [
                {'passage': 'fautif', 'replacement': 'juste', 'severity': 'error', 'reason': 'mot faux'},
                {'passage': 'jamais écrit', 'replacement': 'x'}]}), None
        with mock.patch.object(llm_utils, 'llm_chat', side_effect=answer):
            return llm_utils.verify_text_coherence(text, **kwargs)

    def test_a_long_text_is_reviewed_to_its_last_word(self):
        text = ('Une phrase ordinaire du document. ' * 400) + 'Le dernier mot est fautif ici.'
        self.assertGreater(len(text), 13000)
        got = self._review(text)
        self.assertGreater(len(self.seen), 2)
        self.assertEqual(text, ''.join(part for _, part in llm_utils.review_chunks(text)), 'nothing is lost')
        (only,) = got['proposals']
        self.assertEqual('fautif', text[only['at']:only['at'] + len(only['passage'])])
        self.assertEqual(text.replace('fautif', 'juste'), got['suggestion'], 'the whole text, one word changed')

    def test_a_verbatim_is_flagged_and_never_reworded(self):
        (only,) = self._review('Un mot fautif.', rewording=False)['proposals']
        self.assertEqual(('fautif', '', 'error'), (only['passage'], only['replacement'], only['severity']))

    def test_a_request_changes_only_what_it_names_and_writes_under_a_heading(self):
        answer = json.dumps({'edits': [{'i': 0, 'text': 'Un contenu rédigé.', 'reason': 'section'},
                                       {'i': 2, 'text': 'Plus court.', 'reason': 'raccourci'},
                                       {'i': 9, 'text': 'ailleurs'}]})
        value = '# Bilan\n\nInchangé.\n\nUne phrase longue.'
        with mock.patch.object(llm_utils, 'llm_chat', return_value=(answer, None)):
            found = tp.propose(value, 'rédige et raccourcis')
        self.assertEqual('# Bilan\n\nUn contenu rédigé.\n\nInchangé.\n\nPlus court.', tp.applied(value, found))
        with mock.patch.object(llm_utils, 'llm_chat', return_value=(answer, None)) as asked:
            tp.propose(value, 'rédige', start=0, end=9)
        self.assertNotIn('Inchangé', asked.call_args.args[0][-1]['content'], 'the chosen section alone is sent')

    def test_two_readings_disagree_where_they_differ_and_nowhere_else(self):
        first, second = 'Le chat dort sur le tapis rouge.', 'Le chat court  sur le tapis rouge vif.'
        found = tp.changes(first, second)
        self.assertEqual(2, len(found))
        self.assertEqual('Le chat court sur le tapis rouge vif.', tp.applied(first, found))
        self.assertEqual([], tp.changes(first, '  le chat dort, sur le tapis rouge'), 'case, spaces, punctuation')

    def test_the_judge_answers_for_each_proposal_whichever_order_it_saw(self):
        """`judge_readings` shows the two readings in an alternating order (no side is favoured) : its
        verdict is always « the second reading wins », True / False / None (undecided)."""
        text = 'Le chat dort sur le tapis. Il mange du pain.'
        found = [tp.proposal(8, 'dort', 'court'), tp.proposal(31, 'mange', 'range'), tp.proposal(44, 'pain', 'bain')]
        shown = {}

        def answer(messages, **call):
            shown['list'] = messages[-1]['content']
            return json.dumps({'picks': [{'i': 0, 'pick': '2'}, {'i': 1, 'pick': '1'}, {'i': 2, 'pick': '?'}]}), None
        with mock.patch.object(llm_utils, 'llm_chat', side_effect=answer):
            self.assertEqual([True, True, None], llm_utils.judge_readings(text, found))
        self.assertIn('version 1 : range', shown['list'], 'the order is swapped one proposal in two')
        with mock.patch.object(llm_utils, 'llm_chat', return_value=(None, 'panne')), self.assertRaises(RuntimeError):
            llm_utils.judge_readings(text, found)

    def test_a_batch_left_unanswered_is_said_and_never_hidden_among_the_undecided(self):
        """More disagreements than one call judges : the second call fails. Those it left without an
        answer are proposed, said as such, and the notes say how many — a « ? » is not a silence."""
        text = ' '.join(f'mot{i:02d}' for i in range(30))
        found = [tp.proposal(text.index(f'mot{i:02d}'), f'mot{i:02d}', f'mut{i:02d}') for i in range(30)]
        calls = []

        def answer(messages, **call):
            calls.append(1)
            if len(calls) > 1:
                return None, 'panne'
            return json.dumps({'picks': [{'i': i, 'pick': '?'} for i in range(llm_utils.JUDGE_BATCH)]}), None
        unanswered = []
        with mock.patch.object(llm_utils, 'llm_chat', side_effect=answer):
            self.assertEqual([None] * 30, llm_utils.judge_readings(text, found, unanswered=unanswered))
        self.assertEqual(list(range(llm_utils.JUDGE_BATCH, 30)), unanswered)
        calls.clear()
        with mock.patch.object(llm_utils, 'llm_chat', side_effect=answer), \
                mock.patch('wama.common.utils.card_context.card_context', return_value=''):
            kept, _label, notes = tp.judged(None, text, found, model='judge:8b', provider='ollama')
        silent = 30 - llm_utils.JUDGE_BATCH
        self.assertEqual((30, [tp.JUDGE_PARTIAL], silent),
                         (len(kept), [n['key'] for n in notes], sum('pas répondu' in p['reason'] for p in kept)))
        self.assertIn(f'{silent} désaccord(s) sur 30', notes[0]['title'])


class MinorDifferencesTest(SimpleTestCase):

    def test_the_page_filters_and_walks_by_level_without_knowing_any_text(self):
        """`wama-agreement.js` (2026-12-28) in V8, on the SERVED files : three notches, the fidelity
        decides when nobody chose, « next » skips what was reviewed and comes round — on marks alone,
        so that boxes are walked like sentences."""
        import json
        from pathlib import Path

        from django.conf import settings
        from py_mini_racer import MiniRacer

        from wama.common.services.divergence import SEUILS
        engine, served = MiniRacer(), Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
        engine.eval('var window = {};')
        for name in ('wama-timeline.js', 'wama-agreement.js'):
            engine.eval((served / name).read_text(encoding='utf-8'))
        run = lambda code: json.loads(engine.eval(
            '(function () { var A = window.WamaAgreement; return JSON.stringify(%s); })()' % code))
        self.assertEqual([name for _bound, name in SEUILS], run('A.LEVELS'), 'one vocabulary of levels')
        marks = ('[{level:"accord",exact:true},{level:"accord",exact:false},{level:"attention"},'
                 '{level:"divergence"},{},{level:"divergence",reviewed:true}]')
        self.assertEqual({'errors': [3, 5], 'doubts': [2, 3, 5], 'all': [1, 2, 3, 5]}, run(
            '["errors","doubts","all"].reduce(function (o, f) { o[f] = %s.map(function (m, i) {'
            ' return A.wants(f, m) ? i : -1; }).filter(function (i) { return i >= 0; }); return o; }, {})' % marks))
        self.assertEqual([1, 2, 3], run('["errors","doubts","all"].map(function (f) { return A.left(%s, f); })' % marks))
        self.assertEqual([3, 3, 2, 1, 2], run(
            '[A.next({0}, 0, "errors", 1), A.next({0}, 3, "errors", 1), A.next({0}, 3, "doubts", 1),'
            ' A.next({0}, 3, "all", 1), A.next({0}, 3, "all", -1)]'.format(marks)))
        self.assertEqual(-1, run('A.next([{level:"accord",exact:true}], 0, "all", 1)'))
        page = ('A.fidelity({settings: function () { return {values: {fidelity: %s}}; },'
                ' context: function () { return {usage_fidelity: %s}; }})')
        self.assertEqual(['coherence', 'verbatim', 'coherence', 'verbatim'], [run(page % pair) for pair in (
            ('"auto"', '"coherence"'), ('"verbatim"', '"coherence"'), ('"coherence"', '"verbatim"'),
            ('""', 'null'))])
        self.assertEqual(['all', 'doubts'], run('[A.filterFor("verbatim"), A.filterFor("coherence")]'))

    def test_only_a_disagreement_that_changes_no_meaning_is_minor(self):
        said = [tp.minor(*case) for case in (
            ('variation', 'je pense', 'euh je pense', 'fr'), ('variation', 'euh', '', 'fr'),
            ('second_reading', 'je je pense', 'je pense', 'fr'),
            ('variation', '. Non,', 'non', 'fr'), ('variation', 'civis,', '« civis »', 'fr'),   # the same word
            ('variation', 'ne vient pas', 'ne vient', 'fr'),       # a lost « pas » turns the meaning round
            ('variation', 'oui', '', 'fr'),                        # a « oui » may be an answer
            ('variation', 'euh', 'treize', 'fr'),                  # a real word, where the text hesitates
            ('coherence', 'euh je pense', 'je pense', 'fr'),       # a reasoned correction, not a disagreement
            ('variation', 'je pense', 'euh je pense', 'xx'), ('variation', 'je pense', 'euh je pense', ''))]
        self.assertEqual([True] * 5 + [False] * 6, said)

    def test_every_disagreement_source_is_a_known_producer(self):
        self.assertLessEqual(set(tp.DISAGREEMENTS) | set(tp.ONE_BY_ONE), set(tp.SOURCES))

    def test_accepting_all_leaves_what_the_vote_set_aside_and_each_type_is_offered(self):
        rows = [{'id': n, 'source': source, 'source_label': tp.SOURCES[source], 'replacement': new, 'minor': small,
                 'one_by_one': source in tp.ONE_BY_ONE}
                for n, (source, new, small) in enumerate((('coherence', 'a', False), ('variation', 'b', False),
                                                          ('variation', 'c', True), ('coherence', '', False),
                                                          ('second_reading', 'd', False)))]
        said = json.loads(_v8().eval('(function (r) { var W = window.WamaTextProposals; return JSON.stringify({'
                                     'whole: W.whole(r).map(function (p) { return p.id; }), kinds: W.kinds(r).map('
                                     'function (k) { return [k.key, k.label, k.list.length]; })}); })(' + json.dumps(rows) + ')'))
        self.assertEqual([0, 4], said['whole'], 'a proposal that only flags has nothing to apply')
        self.assertEqual([['minor', 'Petits écarts', 1], ['coherence', tp.SOURCES['coherence'], 1],
                          ['variation', tp.SOURCES['variation'], 1], ['second_reading', tp.SOURCES['second_reading'], 1]],
                         said['kinds'])


class StoredProposalsTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        from wama.describer.models import Description
        from wama.common.tests.tests_tool_api_coverage import _account
        cls.owner = _account('proposals_owner', role='recherche')
        cls.other = _account('proposals_other', role='recherche')
        cls.item = Description.objects.create(user=cls.owner, status='SUCCESS',
                                              result_text='Un mot fautif, un mot douteux.')
        cls.url = f'/common/surface/describer/text/{cls.item.pk}/'

    def setUp(self):
        self.client.force_login(self.owner)
        tp.replace(self.item, 'coherence', [tp.proposal(7, 'fautif', 'juste'), tp.proposal(22, 'douteux')])
        self.wrong, self.doubtful = [r['id'] for r in tp.rows(self.item)]

    def _post(self, **payload):
        return self.client.post(self.url + 'proposals/', json.dumps(payload), content_type='application/json')

    def _save(self, value):
        return self.client.post(self.url + 'save/', json.dumps({'value': value}), content_type='application/json')

    def _open(self):
        self.item.refresh_from_db()
        return [r['passage'] for r in tp.open_rows(self.item, self.item.result_text)]

    def test_accepting_is_an_edit_noted_at_save_and_undone_by_one(self):
        self.assertEqual(['fautif', 'douteux'], self._open())
        # A card without the « Fidélité » setting has no fidelity of its usage : its page reads the strictest.
        self.assertNotIn('usage_fidelity', self.client.get(self.url + 'data/').json()['context'])
        before = self.item.result_text
        self.assertEqual(200, self._save(before.replace('fautif', 'juste')).status_code)
        self.assertEqual(['douteux'], self._open())
        self.assertEqual('accepted', tp.rows(self.item)[0]['state'])
        self.assertEqual(200, self._save(before).status_code)
        self.assertEqual((['fautif', 'douteux'], 'open'), (self._open(), tp.rows(self.item)[0]['state']))

    def test_a_refused_proposal_stays_away_from_the_next_check(self):
        self.assertEqual({'changed': 1}, self._post(action='reject', ids=[self.wrong]).json())
        tp.replace(self.item, 'coherence', [tp.proposal(7, 'fautif', 'juste'), tp.proposal(22, 'douteux')])
        self.assertEqual(['douteux'], self._open())
        self._post(action='reopen', ids=[self.wrong])
        self.assertEqual(['fautif', 'douteux'], self._open())

    def test_each_producer_replaces_its_own(self):
        tp.add(self.item, 'request', [tp.proposal(0, 'Un mot', 'Un terme')])
        tp.replace(self.item, 'coherence', [])
        self.assertEqual(['Un mot'], self._open())
        with self.assertRaises(ValueError):
            tp.replace(self.item, 'someone', [])

    def test_a_request_is_queued_once_and_its_failure_is_said(self):
        with mock.patch('wama.common.tasks.propose_text_edits_task.delay') as sent:
            self.assertEqual('running', self._post(action='ask', instruction='raccourcis').json()['request']['state'])
            self.assertEqual(400, self._post(action='ask', instruction='encore').status_code)
        surface_id, pk, field, instruction, start, end = sent.call_args.args
        self.assertEqual(('describer.text', self.item.pk, 'raccourcis', None, None),
                         (surface_id, pk, instruction, start, end))
        with mock.patch.object(llm_utils, 'llm_chat', return_value=(None, 'panne')), self.assertRaises(RuntimeError):
            tp.run_request(*sent.call_args.args)
        self.assertEqual('error', tp.request_state(self.item)['state'])
        answer = json.dumps({'edits': [{'i': 0, 'text': 'Court.', 'reason': 'raccourci'}]})
        with mock.patch.object(llm_utils, 'llm_chat', return_value=(answer, None)):
            self.assertEqual(1, tp.run_request(*sent.call_args.args))
        served = self.client.get(self.url + 'proposals/').json()
        self.assertEqual(({'state': 'done', 'count': 1}, 3), (served['request'], len(served['proposals'])))
        self.assertEqual(400, self._post(action='ask', instruction='  ').status_code)

    def test_the_assistant_decides_by_the_routes_of_the_page(self):
        from wama import tool_api as T
        before = self.item.result_text
        seen = T.list_text_proposals(self.owner, 'describer', self.item.pk)
        self.assertNotIn('error', seen, seen)
        self.assertEqual((2, [self.wrong, self.doubtful]), (seen['total'], [p['id'] for p in seen['proposals']]))
        self.assertEqual([False, False], [p['minor'] for p in seen['proposals']])
        got = T.decide_text_proposals(self.owner, 'describer', self.item.pk,
                                      accept=[self.wrong, self.doubtful], reject=[self.doubtful])
        self.assertEqual(([self.wrong], 1), (got.get('accepted'), got.get('rejected')), got)
        self.item.refresh_from_db()
        self.assertEqual(before.replace('fautif', 'juste'), self.item.result_text)
        self.assertEqual(0, T.list_text_proposals(self.owner, 'describer', self.item.pk)['total'])
        self.assertIn('error', T.decide_text_proposals(self.owner, 'describer', self.item.pk, accept=[self.wrong]))
        self.assertIn('error', T.list_text_proposals(self.other, 'describer', self.item.pk))
        self.assertIn('error', T.list_text_proposals(self.owner, 'converter', self.item.pk))
        # A correction is a gesture of the card's history since 2026-12-13 : undoing it gives the first text back.
        from wama.common.services import card_history
        card_history.step(self.item, target='edit:result_text', user=self.owner)
        self.item.refresh_from_db()
        self.assertEqual(before, self.item.result_text)
        with mock.patch('wama.common.tasks.propose_text_edits_task.delay'):
            asked = T.request_text_changes(self.owner, 'describer', self.item.pk, 'raccourcis')
        self.assertEqual('running', asked['request']['state'])

    def test_someone_else_neither_reads_nor_decides(self):
        self.client.force_login(self.other)
        self.assertEqual(404, self.client.get(self.url + 'proposals/').status_code)
        self.assertEqual(404, self._post(action='reject', ids=[self.wrong]).status_code)
        self.assertEqual(404, self._post(action='ask', instruction='x').status_code)

    def test_a_decision_never_reaches_the_proposals_of_another_card(self):
        from wama.describer.models import Description
        mine = Description.objects.create(user=self.other, status='SUCCESS', result_text='Un mot fautif.')
        self.assertEqual(0, tp.reject(mine, [self.wrong]))
        self.assertEqual(['fautif', 'douteux'], self._open())

    def test_a_word_corrected_by_hand_is_proposed_where_it_comes_back_in_the_batch(self):
        """Batch propagation (2026-12-05) : the corrected word is PROPOSED further on in the text and on
        the other cards of the batch — never written, never back once refused, never a tool word."""
        from wama.describer.models import BatchDescription, BatchDescriptionItem, Description
        lot = BatchDescription.objects.create(user=self.owner, total=3)
        far = 'Le mot fautif revient ici. ' + 'Une ligne sans rapport. ' * 30 + 'Le mot fautif revient là.'
        sister = Description.objects.create(user=self.owner, status='SUCCESS', result_text=far)
        stranger = Description.objects.create(user=self.other, status='SUCCESS', result_text=far)
        for row, card in enumerate((self.item, sister, stranger)):
            BatchDescriptionItem.objects.create(batch=lot, description=card, row_index=row)
        saved = self._save(self.item.result_text.replace('fautif', 'juste'))
        self.assertEqual((200, 2), (saved.status_code, saved.json()['propagated']))
        sister.refresh_from_db()
        self.assertEqual(far, sister.result_text, 'a proposal, nothing written')
        rows = [r for r in tp.rows(sister) if r['source'] == 'propagation']
        self.assertEqual(far.replace('fautif', 'juste'), tp.applied(far, rows))
        for row in rows:          # each finds ITS occurrence back, never its neighbour's (> NEAR apart)
            self.assertEqual(1, len(list(tp._pattern(row['passage']).finditer(far))), row['passage'])
        self.assertEqual([], tp.rows(stranger), "never on a card the author may not correct")
        tp.reject(sister, [rows[0]['id']])
        self.assertEqual(0, tp.propagate([(sister, far)], [('fautif', 'juste')]), 'nothing comes back twice')
        tp.add(stranger, 'second_reading', tp.propagated(far, [('fautif', 'juste')]))
        self.assertEqual(0, tp.propagate([(stranger, far)], [('fautif', 'juste')]),
                         'what another producer already proposes is not doubled')
        self.assertEqual([('fautif', 'juste')], tp.corrections('il est fautif ici', 'il est juste ici'))
        for before, after, why in (('il va de soi', 'il va le soi', 'a tool word'),
                                   ('De là, rien.', 'Le là, rien.', 'a tool word with a capital'),
                                   ('page 12', 'page 21', 'a number'),
                                   ('les mots longs restent ici', 'des phrases entières sont réécrites ailleurs',
                                    'a rewording')):
            self.assertEqual([], tp.corrections(before, after), f'{why} does not travel')

    def test_a_deleted_card_takes_its_proposals_with_it(self):
        from wama.common.models import TextProposal
        from wama.common.utils.queue_duplication import forget_traces
        forget_traces(self.item)
        self.assertFalse(TextProposal.objects.filter(object_id=self.item.pk).exists())


class EveryAppTest(SimpleTestCase):

    def test_every_coherence_check_has_a_page_where_its_proposals_are_applied(self):
        """Generic : an app that declares a coherence process declares a surface showing proposals."""
        from wama.common.surfaces import surfaces_of
        from wama.common.tests.tests_pipeline_faces import _real_pipelines
        checked = [app for app, pipeline in _real_pipelines().items()
                   if any(spec.result_format == 'coherence' for spec in pipeline.specs)]
        self.assertTrue(checked)
        for app in checked:
            with self.subTest(app=app):
                self.assertTrue(any(s.proposes for s in surfaces_of(app)))
