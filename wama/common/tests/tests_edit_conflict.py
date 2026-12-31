"""ENREGISTREMENT PRÉPARÉ SUR UN ÉTAT PÉRIMÉ — refusé, jamais écrasé (2026-10-07, marche 1 du conflit).

`WAMA_COLLABORATION §2.4` : *« un enregistrement dit sur quelle version il a été préparé ; si
quelqu'un a enregistré entre-temps, le conflit est montré, jamais écrasé »*. Cas vécu qui l'a
déclenchée : deux personnes corrigent la même transcription ; l'enregistrement automatique de l'une
renvoyait TOUTE la liste des segments et effaçait la correction de l'autre, sans que personne le
sache. Ces tests éprouvent la brique (`edit_lock.state_token` / `stale_edit`) et son premier
consommateur, la page de correction du Transcriber, à deux comptes réels (propriétaire et
collaborateur).
"""
import json
import re

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from wama.common.services import edit_lock

User = get_user_model()


class StateTokenTest(TestCase):

    def test_equal_states_have_the_same_token_whatever_the_key_order(self):
        self.assertEqual(edit_lock.state_token([{'a': 1, 'b': 'x'}]),
                         edit_lock.state_token([{'b': 'x', 'a': 1}]))
        self.assertNotEqual(edit_lock.state_token([{'a': 1}]), edit_lock.state_token([{'a': 2}]))

    def test_a_save_from_the_current_state_or_without_a_base_passes(self):
        owner = User.objects.create_user('conflict_token_owner', password='x')
        current = [{'text': 'bonjour'}]
        self.assertIsNone(edit_lock.stale_edit(owner, owner, edit_lock.state_token(current), current))
        self.assertIsNone(edit_lock.stale_edit(owner, owner, '', current),
                          'une page ouverte avant la règle ne dit pas son état : on ne la bloque pas')

    def test_a_save_from_a_stale_state_is_refused_and_names_who_edits(self):
        from wama.transcriber.models import Transcript
        from wama.common.tests.tests_queue_delete_contract import _instance
        owner = User.objects.create_user('conflict_stale_owner', password='x')
        other = User.objects.create_user('conflict_stale_other', password='x')
        card = _instance(Transcript, owner)
        edit_lock.acquire(other, card)
        try:
            res = edit_lock.stale_edit(owner, card, edit_lock.state_token(['avant']), ['après'])
        finally:
            edit_lock.release(other, card)
        self.assertTrue(res['conflict'])
        self.assertEqual('conflict_stale_other', res['by'])
        self.assertEqual(edit_lock.state_token(['après']), res['token'])


class CorrectionPageConflictTest(TestCase):
    """Propriétaire et collaborateur ouvrent la même correction ; le second enregistrement, préparé
    avant le premier, est REFUSÉ — et la correction du premier reste en place."""

    def setUp(self):
        from wama.accounts.permissions import GROUP_PREFIX
        from wama.common.services.sharing import share_with_person
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.transcriber.models import Transcript
        self.owner = User.objects.create_user('conflict_owner', password='x')
        self.collaborator = User.objects.create_user('conflict_collab', password='x')
        for user in (self.owner, self.collaborator):
            for role in ('communication', 'recherche', 'ingenierie', 'administratif'):
                group, _ = Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')
                user.groups.add(group)
        _lot, (self.card,) = _lot_de(Transcript, self.owner, 1)
        self.card.status = 'SUCCESS'
        self.card.segments_json = [{'start_time': 0, 'end_time': 1, 'text': 'bonjour'}]
        self.card.save(update_fields=['status', 'segments_json'])
        share_with_person(self.owner, self.card, Transcript, self.collaborator, 'collaborate',
                          surface='transcriber')
        self.as_owner, self.as_collab = Client(), Client()
        self.as_owner.force_login(self.owner)
        self.as_collab.force_login(self.collaborator)

    # La page de correction est une SURFACE depuis le 2026-10-21 (`transcriber/surfaces.py`) : son
    # empreinte vient de `data/`, son enregistrement de `save/` — les vues communes.
    def _token_of_page(self, client):
        data = client.get(f'/common/surface/transcriber/correct/{self.card.pk}/data/')
        self.assertEqual(200, data.status_code, data.content[:200])
        return data.json()['token']

    def _save(self, client, text, base):
        return client.post(f'/common/surface/transcriber/correct/{self.card.pk}/save/',
                           data=json.dumps({'value': [{'start_time': 0, 'end_time': 1, 'text': text}],
                                            'base': base}),
                           content_type='application/json')

    def test_the_second_save_prepared_before_the_first_is_refused(self):
        owner_base = self._token_of_page(self.as_owner)
        collab_base = self._token_of_page(self.as_collab)
        first = self._save(self.as_owner, 'bonjour à tous', owner_base)
        self.assertEqual(200, first.status_code, first.content[:200])
        late = self._save(self.as_collab, 'bonjour tout le monde', collab_base)
        self.assertEqual(409, late.status_code, 'un état périmé a écrasé la correction de l’autre')
        self.assertIn('rechargez', late.json()['reason'])
        self.card.refresh_from_db()
        self.assertEqual('bonjour à tous', self.card.corrected_segments_json[0]['text'])

    def test_after_reloading_the_collaborator_saves_again(self):
        self._save(self.as_owner, 'bonjour à tous', self._token_of_page(self.as_owner))
        again = self._save(self.as_collab, 'bonjour à toutes et à tous',
                           self._token_of_page(self.as_collab))
        self.assertEqual(200, again.status_code)

    def test_each_save_returns_the_token_the_next_one_starts_from(self):
        res = self._save(self.as_owner, 'un', self._token_of_page(self.as_owner)).json()
        follow = self._save(self.as_owner, 'deux', res['token'])
        self.assertEqual(200, follow.status_code, 'la page ne peut pas enchaîner ses enregistrements')


class TextPatchTest(SimpleTestCase):
    """The DIFFERENCE an edit page's save keeps in the card history (2026-12-10, step 3) : the one
    span that changes, reversible, checked against the text it is applied to."""

    def test_a_patch_undoes_and_redoes_the_one_changed_span(self):
        from wama.common.services.card_history import patch_text, text_patch
        before, after = 'bonjour tout le monde', 'bonjour à tout le monde'
        patch = text_patch(before, after)
        self.assertEqual((8, '', 'à '), (patch['at'], patch['old'], patch['new']))
        self.assertLess(len(patch['new']), len(after), 'a difference, not a copy')
        self.assertEqual(before, patch_text(after, patch, undo=True))
        self.assertEqual(after, patch_text(before, patch, undo=False))

    def test_a_patch_applied_to_another_text_gives_nothing(self):
        from wama.common.services.card_history import patch_text, text_patch
        patch = text_patch('un', 'deux')
        self.assertIsNone(patch_text('trois', patch, undo=True), 'a rewritten field is never patched')
        self.assertIsNone(patch_text('deux', patch, undo=False), 'redo expects the state before')


class EditPageHistoryTest(TestCase):
    """An edit page's saves are GESTURES of the card history (2026-12-10, `WAMA_COLLABORATION
    §7.0bis` step 3) — undone and redone by the card's route, wherever it is called from. Played on
    the correction page, the first consumer of the save route, like the conflict tests above."""

    def setUp(self):
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.transcriber.models import Transcript
        self.owner = User.objects.create_user('edit_history_owner', password='x')
        _lot, (self.card,) = _lot_de(Transcript, self.owner, 1)
        self.card.status = 'SUCCESS'
        self.card.segments_json = [{'start_time': 0, 'end_time': 1, 'text': 'bonjour'}]
        self.card.save(update_fields=['status', 'segments_json'])
        self.client = Client()
        self.client.force_login(self.owner)
        self.base = f'/common/surface/transcriber/correct/{self.card.pk}/'

    def _save(self, text):
        token = self.client.get(self.base + 'data/').json()['token']
        res = self.client.post(self.base + 'save/', content_type='application/json',
                               data=json.dumps({'value': [{'start_time': 0, 'end_time': 1, 'text': text}],
                                                'base': token}))
        self.assertEqual(200, res.status_code, res.content[:300])
        return res.json()

    def _step(self, action, **more):
        return self.client.post(reverse('common:api_card_history', args=['transcriber', self.card.pk]),
                                data=json.dumps({'action': action, **more}),
                                content_type='application/json')

    def _text(self):
        self.card.refresh_from_db()
        return (self.card.corrected_segments_json or self.card.segments_json)[0]['text']

    def test_each_save_is_a_gesture_undone_and_redone_by_the_card_history(self):
        from wama.common.models import CardGesture
        first = self._save('bonjour à tous')
        self._save('bonjour à toutes et à tous')
        rows = CardGesture.objects.filter(object_id=str(self.card.pk)).order_by('seq')
        self.assertEqual([('edit:corrected_segments_json', 'edit', 'write')] * 2,
                         [(r.target, r.place, r.gesture['gesture']) for r in rows])
        self.assertNotIn('bonjour à tous', json.dumps(rows[1].gesture['patch'], ensure_ascii=False),
                         'a difference is kept, not a copy of the whole value')
        self.assertEqual({'undo': 1, 'redo': 0}, first['history']['edit:corrected_segments_json'])
        self.assertEqual(200, self._step('undo').status_code)
        self.assertEqual('bonjour à tous', self._text())
        self.assertEqual(200, self._step('undo').status_code)
        self.assertEqual('bonjour', self._text())
        self.assertEqual(200, self._step('redo').status_code)
        self.assertEqual('bonjour à tous', self._text())
        # The page goes on from the state the history gave : its next save is accepted.
        self._save('salut')
        self.assertEqual(0, CardGesture.objects.filter(object_id=str(self.card.pk),
                                                       state=CardGesture.UNDONE).count(),
                         'a new gesture erases what had been undone on its field')

    def test_a_field_rewritten_outside_the_history_is_not_damaged(self):
        from wama.common.models import CardGesture
        self._save('bonjour à tous')
        self.card.corrected_segments_json = [{'start_time': 0, 'end_time': 1, 'text': 'relancé'}]
        self.card.save(update_fields=['corrected_segments_json'])
        res = self._step('undo')
        self.assertEqual(400, res.status_code)
        self.assertIn('réécrit depuis ce geste', res.json()['error'])
        self.assertEqual('relancé', self._text(), 'nothing is written when the difference does not fit')
        # …and the history SLIDES (2026-12-09) : that gesture is frozen, Ctrl+Z no longer stalls on it.
        self.assertEqual([CardGesture.FROZEN], list(CardGesture.objects.filter(
            object_id=str(self.card.pk)).values_list('state', flat=True)))
        self.assertIn('Aucun geste à défaire', self._step('undo').json()['error'])

    def test_a_relaunch_that_rewrites_an_edited_field_says_it_and_settles_its_gestures(self):
        """Step 6 (2026-12-12, `WAMA_COLLABORATION §7.0bis`) : a relaunch whose process rewrites a field
        an edit page wrote is SAID — that process's outputs, and those of the steps it makes stale —, and
        the targeted reset freezes the field's gestures (kept, no longer undone) and drops the undone."""
        from types import SimpleNamespace
        from unittest import mock

        from wama.common.models import CardGesture
        from wama.common.services import card_history
        field = 'corrected_segments_json'
        target = card_history.edit_target(field)
        self._save('bonjour à tous')
        self._save('salut')
        self.assertEqual(200, self._step('undo').status_code)
        url = reverse('common:api_card_history', args=['transcriber', self.card.pk])
        # Its processes never rewrite the correction (it is re-anchored) : nothing to say.
        self.assertEqual({'now': [], 'stale': []}, card_history.regenerated(self.card))
        asr = SimpleNamespace(key='asr', outputs=('segments_json',))
        fix = SimpleNamespace(key='fix', outputs=(field,))
        after = SimpleNamespace(key='after', outputs=('summary',))
        played = {None: [asr, fix], 'asr': [asr], 'fix': [fix], 'fresh': [], 'after': [fix, after]}

        def steps_to_run(card, model_key=None, only=None, keep_upstreams=False):
            if only not in played:
                raise ValueError(only)
            return [spec for spec in played[only] if not keep_upstreams or spec.key == only]
        # What the launcher plays is the pipeline's decision (`steps_to_run`), read, never redone.
        fake = SimpleNamespace(steps_to_run=steps_to_run, requested_model=lambda card: None,
                               upstream_question=lambda card, process, model_key=None: {'text': 'asked'},
                               applicable=lambda card: [asr, fix],
                               read_upstreams=lambda spec, card: ('asr',) if spec is fix else ())
        said = lambda process: self.client.get(url, {'relaunch': 1, 'process': process}).json()
        pairs = lambda rows: [(row['target'], row['count']) for row in rows]
        with mock.patch('wama.common.services.process_pipeline.pipeline_of', return_value=fake):
            upstream, own, whole, unknown = said('asr'), said('fix'), said(''), said('nope')
            # 2026-12-24 : the ▶ of a step whose stale upstream is KEPT (the answer to the question
            # the same reading carries, `upstreams`) does not rewrite what that upstream wrote.
            replayed = said('after')
            kept = self.client.get(url, {'relaunch': 1, 'process': 'after', 'keep': 1}).json()
            played[None] = []
            nothing_to_play = said('')
        self.assertEqual(([], [(target, 2)]), (pairs(upstream['now']), pairs(upstream['stale'])),
                         'relaunching upstream makes the edited field stale')
        self.assertEqual(([(target, 2)], []), (pairs(own['now']), pairs(own['stale'])))
        self.assertEqual([(target, 2)], pairs(whole['now']), 'the whole card rewrites what it plays')
        self.assertEqual(([], []), (unknown['now'], unknown['stale']))
        self.assertEqual(([(target, 2)], {'text': 'asked'}), (pairs(replayed['now']), replayed['upstreams']))
        self.assertEqual(([], {}), (kept['now'], kept['upstreams']), 'kept : not rewritten, not asked again')
        self.assertEqual({}, whole['upstreams'], 'the whole card has no upstream to ask about')
        self.assertEqual([], nothing_to_play['now'], 'what the launcher would not play is not said')
        settled = self._step('settle', targets=[target, 'setting:not_an_edit'])
        self.assertEqual(2, settled.json()['settled'], settled.content)
        self.assertEqual([CardGesture.FROZEN], list(CardGesture.objects.filter(
            object_id=str(self.card.pk), target=target).values_list('state', flat=True)))
        refused = self._step('undo')
        self.assertEqual(400, refused.status_code)
        self.assertIn('figés', refused.json()['error'], 'what stays applied is said')
        self.assertEqual('bonjour à tous', self._text(), 'the field itself is untouched')
        # The gestures of ANOTHER account are confirmed first, as undoing them is (decision 3).
        other = User.objects.create_user('edit_history_other', password='x')
        card_history.record(self.card, target, {'gesture': 'write', 'patch': {}}, user=other, place='edit')
        asked = self._step('settle', targets=[target])
        self.assertEqual(409, asked.status_code, asked.content)
        self.assertIn('edit_history_other', asked.json()['confirm'])
        self.assertEqual(1, self._step('settle', targets=[target], confirm=True).json()['settled'])

    def test_the_page_is_given_the_card_history_to_whoever_can_edit(self):
        from wama.common import surface_views
        found = surface_views.find_surface('transcriber', 'correct')
        stranger = User.objects.create_user('edit_history_stranger', password='x')
        self.assertTrue(surface_views._history_url(found, self.card, self.owner))
        self.assertEqual('', surface_views._history_url(found, self.card, stranger))
        self._save('bonjour à tous')
        self.assertIn('edit:corrected_segments_json', self.client.get(self.base + 'data/').json()['history'])


class SharedEditingTest(TestCase):
    """SEVERAL people on one edit page (2026-12-31, `WAMA_COLLABORATION §2.4` step 2, `§6`) : who wrote what, the
    same for everyone ; two saves joined, what touches shown ; the others told. Played on the correction page, the
    routes are those of every edit page."""

    def setUp(self):
        CorrectionPageConflictTest.setUp(self)
        self.start = [{'start_time': i, 'end_time': i + 1, 'text': text, 'speaker_id': 'A'}
                      for i, text in enumerate(('bonjour tout le monde', 'on commence la réunion', 'merci à tous'))]
        self.card.segments_json = self.start
        self.card.save(update_fields=['segments_json'])
        self.base = f'/common/surface/transcriber/correct/{self.card.pk}/'

    def _data(self, client):
        return client.get(self.base + 'data/').json()

    def _post(self, client, route, **payload):
        return client.post(self.base + route, data=json.dumps(payload), content_type='application/json')

    def _write(self, client, i, text, **more):
        data = self._data(client)
        value = data['value']
        value[i]['text'] = text
        res = self._post(client, 'save/', value=value, base=data['token'], **more)
        self.assertEqual(200, res.status_code, res.content[:300])
        return res.json()

    def _told(self, client, **query):
        return client.get(self.base + 'authors/', query).json()

    def _texts(self):
        self.card.refresh_from_db()
        return [s['text'] for s in self.card.corrected_segments_json or self.card.segments_json]

    def test_each_passage_says_who_wrote_it_the_same_for_everyone(self):
        self._write(self.as_owner, 0, 'bonjour à tout le monde')
        self._write(self.as_collab, 1, 'on commence la séance')
        for client, me in ((self.as_owner, self.owner), (self.as_collab, self.collaborator)):
            told = self._told(client)
            self.assertEqual(told['token'], self._data(client)['token'])
            self.assertEqual([(f'u{self.owner.pk}', 1, 1), (f'u{self.collaborator.pk}', 2, 1)],
                             [(p['key'], p['colour'], p['count']) for p in told['people']])
            self.assertEqual([p['key'] for p in told['people'] if p['me']], [f'u{me.pk}'])
            said = {told['changes'][run[2]]['by']: (mark['path'], run[:2]) for mark in told['marks']
                    for run in mark['runs']}
            self.assertEqual({f'u{self.owner.pk}': ([0, 'text'], [8, 10]),
                              f'u{self.collaborator.pk}': ([1, 'text'], [15, 21])}, said)
            words = {c['by']: (c['old'], c['new']) for c in told['changes'].values()}
            self.assertEqual(('réunion', 'séance'), words[f'u{self.collaborator.pk}'])

    def test_the_assistant_is_an_author_of_its_own(self):
        from wama import tool_api as T
        data = self._data(self.as_owner)
        data['value'][0]['text'] = 'bonsoir tout le monde'
        status, _saved = T._route_view(self.owner, 'common:surface_save', ['transcriber', 'correct', self.card.pk],
                                       data={'value': data['value'], 'base': data['token']}, json_body=True)
        self.assertEqual(200, status)
        self.assertEqual([('ai', 'Assistant', False)],
                         [(p['key'], p['name'], p['me']) for p in self._told(self.as_owner)['people']])
        # A page never passes for the assistant.
        self._write(self.as_owner, 2, 'merci', place='assistant')
        self.assertEqual({'ai', f'u{self.owner.pk}'}, {p['key'] for p in self._told(self.as_owner)['people']})

    def test_a_change_is_accepted_for_everyone_and_reopened(self):
        self._write(self.as_collab, 1, 'on commence la séance')
        (change,) = self._told(self.as_owner)['changes']
        before = self.as_owner.get(self.base + 'data/', {'only': 'pulse'}).json()['mark']
        self.assertEqual(1, self._post(self.as_owner, 'authors/', action='accept', ids=[change]).json()['changed'])
        told = self._told(self.as_collab)
        self.assertEqual('conflict_owner', told['changes'][change]['accepted']['by'])
        self.assertEqual(0, told['people'][0]['count'])
        self.assertNotEqual(before, self.as_collab.get(self.base + 'data/', {'only': 'pulse'}).json()['mark'],
                            'the other open page never hears of it')
        # What is written there afterwards is a new change.
        self._write(self.as_collab, 1, 'on commence la séance du jour')
        self.assertEqual([1], [p['count'] for p in self._told(self.as_owner)['people']])
        self.assertEqual(1, self._post(self.as_owner, 'authors/', action='reopen', ids=[change]).json()['changed'])

    def test_putting_back_is_one_more_correction_and_the_change_is_gone(self):
        from wama.common.models import CardGesture
        self._write(self.as_collab, 1, 'on commence la séance')
        (change,) = self._told(self.as_owner)['changes']
        res = self._post(self.as_owner, 'authors/', action='put_back', id=change)
        self.assertEqual(200, res.status_code, res.content[:300])
        self.assertEqual('on commence la réunion', self._texts()[1])
        self.assertEqual({}, self._told(self.as_owner)['changes'])
        self.assertEqual(2, CardGesture.objects.filter(object_id=str(self.card.pk)).count(), 'a gesture, never an erasure')
        self.assertEqual(400, self._post(self.as_owner, 'authors/', action='put_back', id=change).status_code)

    def test_a_passage_rewritten_twice_is_put_back_as_one(self):
        self._write(self.as_collab, 0, 'bonjour aux chers amis')
        self._write(self.as_collab, 0, 'bonjour aux le amis')
        (change,) = self._told(self.as_owner)['changes']
        res = self._post(self.as_owner, 'authors/', action='put_back', id=change)
        self.assertEqual(200, res.status_code, res.content[:300])
        self.assertEqual('bonjour tout le monde', self._texts()[0])
        self.assertEqual({}, self._told(self.as_owner)['changes'], 'a word they have in common keeps its colour')

    def test_a_passage_written_in_several_saves_is_opened_again_whole(self):
        for text in ('bonjour aux chers amis', 'bonjour aux le amis'):
            self._write(self.as_collab, 0, text)
        self._write(self.as_collab, 2, 'merci à toutes')
        before = self._told(self.as_owner)['changes']
        self._post(self.as_owner, 'authors/', action='accept', ids=list(before))
        one = next(k for k, c in self._told(self.as_owner)['changes'].items() if 'amis' in c['new'])
        self.assertEqual(1, self._post(self.as_owner, 'authors/', action='reopen', ids=[one]).json()['changed'])
        after = self._told(self.as_owner)['changes']
        self.assertEqual([k for k, c in before.items() if 'amis' in c['new']], [k for k, c in after.items() if not c['accepted']],
                         'whole, and the other stays accepted')

    def test_what_moved_since_it_was_read_is_neither_accepted_nor_put_back(self):
        self._write(self.as_collab, 1, 'on commence la séance')
        (read,) = self._told(self.as_owner)['changes']
        self._write(self.as_collab, 1, 'on commence la séance publique')
        for payload in ({'action': 'put_back', 'id': read}, {'action': 'accept', 'ids': [read]}):
            self.assertEqual(400, self._post(self.as_owner, 'authors/', **payload).status_code, payload)
        self.assertEqual(400, self._post(self.as_owner, 'authors/', action='accept').status_code, 'never what was not named')
        self.assertEqual('on commence la séance publique', self._texts()[1])
        (now,) = self._told(self.as_owner)['changes'].values()
        self.assertIsNone(now['accepted'])
        (one,) = self._told(self.as_owner)['changes']
        said = self._post(self.as_owner, 'authors/', action='accept', ids=[read, one]).json()
        self.assertEqual((1, 1), (said['changed'], said['missed']))

    def test_the_page_is_never_late_on_its_own_save(self):
        """The app may keep what it is given under another form (a speaker « 1 » → « SPEAKER_01 ») : the token is the
        one of the state read again, and the page starts again from there."""
        data = self._data(self.as_owner)
        data['value'][0]['speaker_id'] = '1'
        first = self._post(self.as_owner, 'save/', value=data['value'], base=data['token']).json()
        self.assertEqual(('1', 'SPEAKER_01'), (first['value'][0]['speaker_id'], first['kept'][0]['speaker_id']))
        data['value'][0]['speaker_id'] = '10'
        self.assertEqual(200, self._post(self.as_owner, 'save/', value=data['value'], base=first['token']).status_code)

    def test_a_gesture_undone_then_another_written_is_a_move(self):
        from wama.common.services import card_history
        self._write(self.as_collab, 1, 'on commence la séance')
        pulse = lambda: self.as_owner.get(self.base + 'data/', {'only': 'pulse'}).json()['mark']
        before = pulse()
        self.card.refresh_from_db()
        card_history.step(self.card, user=self.collaborator)
        self._write(self.as_collab, 1, 'on commence le conseil')
        self.assertNotEqual(before, pulse(), 'the rank is given again : the page keeps the former text')

    def test_the_assistant_stays_the_author_on_the_version_of_someone(self):
        from wama import tool_api as T
        from wama.common.services import card_history
        from wama.common.services.edit_authors import author_of
        data = self._data(self.as_owner)
        data['value'][0]['text'] = 'bonsoir tout le monde'
        T._route_view(self.owner, 'common:surface_save', ['transcriber', 'correct', self.card.pk],
                      data={'value': data['value'], 'base': data['token']}, json_body=True)
        self._write(self.as_owner, 1, 'on finit')
        self.card.refresh_from_db()
        version = type(self.card).objects.create(user=self.collaborator, status='SUCCESS')
        target = card_history.edit_target('corrected_segments_json')
        self.assertEqual(2, card_history.descend(self.card, version, [target]))
        self.assertEqual(['ai', f'u{self.owner.pk}'], [author_of(row.user_id, row.place, row.gesture)
                                                       for row in card_history._rows(version).order_by('seq')])

    def test_two_saves_apart_are_joined_and_neither_is_lost(self):
        mine, theirs = self._data(self.as_owner), self._data(self.as_collab)
        first = [dict(s) for s in mine['value']]
        first[0]['text'] = 'bonjour à tous'
        self.assertEqual(200, self._post(self.as_owner, 'save/', value=first, base=mine['token']).status_code)
        late = [dict(s) for s in theirs['value']]
        late[2]['text'] = 'merci à toutes et à tous'
        res = self._post(self.as_collab, 'save/', value=late, base=theirs['token'], base_value=theirs['value'])
        self.assertEqual(200, res.status_code, res.content[:300])
        self.assertTrue(res.json()['merged'])
        self.assertEqual(['bonjour à tous', 'on commence la réunion', 'merci à toutes et à tous'], self._texts())
        self.assertEqual({f'u{self.owner.pk}', f'u{self.collaborator.pk}'},
                         {c['by'] for c in self._told(self.as_owner)['changes'].values()})

    def test_two_saves_of_one_passage_are_shown_and_the_choice_is_kept(self):
        start = self._data(self.as_collab)
        self._write(self.as_owner, 1, 'on commence la séance')
        late = [dict(s) for s in start['value']]
        late[1]['text'] = 'on commence le conseil'
        sent = {'value': late, 'base': start['token'], 'base_value': start['value']}
        res = self._post(self.as_collab, 'save/', **sent)
        self.assertEqual(409, res.status_code)
        (conflict,) = res.json()['conflicts']
        self.assertIn('conseil', conflict['mine'])
        self.assertIn('séance', conflict['theirs'])
        self.assertEqual('on commence la séance', self._texts()[1], 'nothing is written before the choice')
        res = self._post(self.as_collab, 'save/', **sent, choices={conflict['id']: 'mine'})
        self.assertEqual(200, res.status_code, res.content[:300])
        self.assertEqual('on commence le conseil', self._texts()[1])

    def test_only_who_can_edit_decides_and_a_stranger_reads_nothing(self):
        from wama.common.services.sharing import share_with_person
        from wama.transcriber.models import Transcript
        self._write(self.as_owner, 0, 'bonsoir tout le monde')
        (change,) = self._told(self.as_owner)['changes']
        reader, stranger = (User.objects.create_user(name, password='x') for name in ('authors_reader', 'authors_none'))
        reader.groups.set(self.owner.groups.all())
        share_with_person(self.owner, self.card, Transcript, reader, 'read', surface='transcriber')
        for user, status in ((reader, 200), (stranger, 404)):
            client = Client()
            client.force_login(user)
            self.assertEqual(status, client.get(self.base + 'authors/').status_code)
            if status == 200:                       # what was taken away is not in what a reader is shown
                told = client.get(self.base + 'authors/').json()['changes'][change]
                self.assertEqual(('', 'bonsoir'), (told['old'], told['new']))
                (entry,) = client.get(f'/common/api/card/transcriber/{self.card.pk}/history/').json()['entries']
                self.assertNotIn('said', entry)
                from wama import tool_api as T
                (entry,) = T.get_item_history(reader, 'transcriber', self.card.pk)['entries']
                self.assertNotIn('said', entry, 'by the assistant either')
            for payload in ({'action': 'accept'}, {'action': 'put_back', 'id': change}):
                self.assertEqual(404, self._post(client, 'authors/', **payload).status_code, (user.username, payload))
        self.assertIsNone(self._told(self.as_owner)['changes'][change]['accepted'])

    def test_the_others_are_told_here_and_on_their_queue(self):
        import time

        from wama.common.services import fork_follow
        pulse = lambda client: client.get(self.base + 'data/', {'only': 'pulse'}).json()
        moment, before = time.time() - 1, pulse(self.as_collab)
        with self.captureOnCommitCallbacks(execute=True):
            saved = self._write(self.as_owner, 0, 'bonjour à tous')
        self.assertNotEqual(before['mark'], pulse(self.as_collab)['mark'])
        self.assertEqual(saved['mark'], pulse(self.as_owner)['mark'], 'a page must know its own move')
        moved = lambda user: [c['pk'] for c in fork_follow.moved_since(user, moment)['cards']]
        self.assertEqual([self.card.pk], moved(self.collaborator))
        self.assertEqual([], moved(self.owner), 'never whoever made the gesture')
        edit_lock.acquire(self.owner, self.card)
        self.assertEqual(['conflict_owner'], [p['name'] for p in pulse(self.as_collab)['people']])
        self.assertEqual([], pulse(self.as_owner)['people'])
        edit_lock.release(self.owner, self.card)

    def test_the_page_says_what_changed_since_the_last_visit(self):
        for client in (self.as_collab, self.as_owner):
            self.assertEqual({}, self._told(client, visit=1)['changes'])
        self._write(self.as_owner, 0, 'bonjour à tous')
        self.assertEqual([True], [c['fresh'] for c in self._told(self.as_collab, visit=1)['changes'].values()])
        self.assertEqual([False], [c['fresh'] for c in self._told(self.as_collab, visit=1)['changes'].values()])
        self.assertEqual([False], [c['fresh'] for c in self._told(self.as_owner, visit=1)['changes'].values()])

    def test_a_reviewed_mark_is_shown_and_not_counted_as_a_change(self):
        data = self._data(self.as_owner)
        data['value'][0]['reviewed'] = True
        self._post(self.as_owner, 'save/', value=data['value'], base=data['token'])
        told = self._told(self.as_collab)
        self.assertEqual([0], [p['count'] for p in told['people']])
        self.assertIn([0, 'reviewed'], [mark['path'] for mark in told['marks']])

    def test_the_history_says_in_words_what_was_written(self):
        from wama.common.services import card_history
        self._write(self.as_collab, 1, 'on commence la séance')
        (entry,) = card_history.entries(self.card, removed=True)['entries']
        self.assertIn('« réunion » → « séance »', entry['said'])
        self.assertEqual(f'u{self.collaborator.pk}', entry['author'])

    def test_the_assistant_reads_the_changes_and_decides_them(self):
        from wama import tool_api as T
        self._write(self.as_collab, 1, 'on commence la séance')
        (page,) = T.list_item_changes(self.owner, 'transcriber', self.card.pk)['pages']
        self.assertEqual(('correct', 1), (page['page'], page['total']))
        change = page['changes'][0]
        self.assertEqual(('réunion', 'séance', None, True),
                         (change['old'], change['new'], change['accepted'], change['can_put_back']))
        done = T.decide_item_changes(self.owner, 'transcriber', self.card.pk, 'put_back', [change['id']])
        self.assertEqual(1, done.get('changed'), done)
        self.assertEqual('on commence la réunion', self._texts()[1])
        self.assertIn('error', T.decide_item_changes(self.owner, 'transcriber', self.card.pk, 'erase', ['1.0']))


class LongHistoryTest(SimpleTestCase):
    """A long shared correction stays readable : its replay is kept, however many gestures, and nests no deeper."""

    def _rows(self, states, author=lambda n: 1):
        from wama.common.services.card_history import text_patch
        return [(n + 1, author(n), 'edit', n, {'patch': text_patch(a, b)}) for n, (a, b) in enumerate(zip(states, states[1:]))]

    def test_one_word_rewritten_in_turn_by_two_people_keeps(self):
        import pickle

        from wama.common.services import edit_authors
        states = [f'le mot{n} ici' for n in range(700)]
        pieces = edit_authors.replay(states[-1], self._rows(states, lambda n: n % 2 + 1), 'text')
        change = next(change for _size, change in pieces if change)
        self.assertEqual('u1', change.author)
        self.assertLessEqual(change.depth, edit_authors.NESTED)
        pickle.loads(pickle.dumps(pieces))

    def test_the_start_of_what_is_replayed_moves_by_steps(self):
        from unittest import mock

        from wama.common.services import card_history, edit_authors

        class Rows(list):
            filter = order_by = values_list = lambda self, *_a, **_k: self
        starts = set()
        with mock.patch.object(card_history, 'ready', return_value=True):
            for last in range(5000, 5000 + edit_authors.REPLAY_STEP):
                rows = Rows([(seq, 1, 'edit', 0, {}) for seq in range(last, 0, -1)])
                with mock.patch.object(card_history, '_rows', return_value=rows):
                    kept = edit_authors._rows(None, 'x')
                self.assertGreaterEqual(len(kept), edit_authors.REPLAYED)
                starts.add(kept[0][0])
        self.assertLessEqual(len(starts), 2, 'every gesture would replay everything')

    def test_a_number_rewritten_inside_a_text_is_a_change(self):
        from wama.common.services import edit_authors
        said = lambda text, start=1: json.dumps([{'start_time': start, 'text': text}], sort_keys=True)
        for old, new in (('version 3.10', 'version 3.1'), ('à 08 h', 'à 8 h')):
            self.assertIn(' → ', edit_authors.sentence(said(old), said(new), 'json'))
        self.assertEqual('', edit_authors.sentence(said('a', 1), said('a', 1.0), 'json'), 'the same number')
        self.assertIn('réécrite', edit_authors.sentence('a ' * 30000, 'b ' * 30000), 'never a long reading while writing')


class WrittenStatesTest(SimpleTestCase):
    """The reading under « who wrote what » and under two joined saves, on drawn states : whatever people write,
    the pieces cover the content, the last to write a passage owns it, and joining loses nothing."""

    WORDS = ('le', 'chat', 'dort', 'été', '1.0', 'ici', '\U0001F600', 'fin.')

    def _drawn(self, rnd, kind):
        text = lambda: ' '.join(rnd.choice(self.WORDS) for _ in range(rnd.randint(0, 5)))
        return text() if kind == 'text' else [{'text': text(), 'start_time': float(rnd.randint(0, 3))}
                                              for _ in range(rnd.randint(0, 4))]

    def test_the_replay_covers_the_content_whatever_was_written(self):
        import random

        from wama.common.services import edit_authors
        from wama.common.services.card_history import text_patch
        from wama.common.surface_views import _history_text
        rnd = random.Random(3)
        for draw in range(150):
            kind = rnd.choice(('text', 'json'))
            states = [_history_text(self._drawn(rnd, kind)) for _ in range(5)]
            rows = [(n, rnd.choice((1, 2)), 'edit', n, {'patch': text_patch(a, b)})
                    for n, (a, b) in enumerate(zip(states, states[1:])) if a != b]
            pieces = edit_authors.replay(states[-1], rows, kind)
            with self.subTest(draw=draw):
                self.assertEqual(len(states[-1]), sum(size for size, _change in pieces))
                if states[-1] == states[0]:
                    continue
                self.assertTrue(any(change for _size, change in pieces) or not rows
                                or not [op for op in edit_authors.differences(states[0], states[-1], kind) if not op[4]])

    def test_joining_with_an_unchanged_side_gives_the_other(self):
        import random

        from wama.common.services.edit_merge import merge
        rnd = random.Random(5)
        for draw in range(150):
            kind = rnd.choice(('text', 'json'))
            base, mine = self._drawn(rnd, kind), self._drawn(rnd, kind)
            with self.subTest(draw=draw):
                self.assertEqual(mine, merge(base, mine, base)['value'])
                self.assertEqual(mine, merge(base, base, mine)['value'])
                self.assertEqual(mine, merge(base, mine, mine)['value'])

    def test_a_text_never_written_before_loses_nobody(self):
        from wama.common.services.edit_merge import merge
        for base in (None, ''):
            with self.subTest(base=base):
                (asked,) = merge(base, 'mine', 'theirs')['conflicts']
                self.assertEqual(('mine', 'theirs', True), (asked['mine'], asked['theirs'], asked['both']))
                self.assertEqual({'value': 'theirs mine'}, merge(base, 'mine', 'theirs', {asked['id']: 'both'}))

    def test_a_number_two_people_changed_is_shown_not_said_removed(self):
        from wama.common.services.edit_merge import merge
        (asked,) = merge([{'end_time': 1.5}], [{'end_time': 2.5}], [{'end_time': 3.5}])['conflicts']
        self.assertEqual(('fin : 1.5', 'fin : 2.5', 'fin : 3.5'), (asked['old'], asked['mine'], asked['theirs']))
        # A box is moved whole : never the left side of one with the top of the other.
        (asked,) = merge([{'box': [1, 2, 3, 4]}], [{'box': [9, 2, 11, 4]}], [{'box': [1, 7, 3, 9]}])['conflicts']
        self.assertEqual(('cadre : 9, 2, 11, 4', 'cadre : 1, 7, 3, 9'), (asked['mine'], asked['theirs']))

    def test_elements_added_removed_and_corrected_apart_never_ask(self):
        """A list is joined element by element (2026-12-31) : one takes the last area away, the other adds one after
        it ; two take away neighbours ; one splits a line while the other corrects the next."""
        from wama.common.services.edit_merge import merge
        zone = lambda x: {'i': 0, 'box': [x, x, x + 9, x + 9], 'label': 'face'}
        held = [zone(0), zone(20), zone(40)]
        self.assertEqual([zone(0), zone(20), zone(60)], merge(held, held[:2], [*held, zone(60)])['value'])
        self.assertEqual([zone(0)], merge(held, held[:2], [held[0], held[2]])['value'])
        line = lambda text: {'text': text, 'speaker_id': 'A'}
        base = [line('un deux trois quatre'), line('cinq six sept')]
        cut = [line('un deux'), line('trois quatre'), base[1]]
        self.assertEqual([*cut[:2], line('cinq dix sept')], merge(base, cut, [base[0], line('cinq dix sept')])['value'])
        # What one took away and the other corrected is asked, never dropped in silence.
        (asked,) = merge(base, base[:1], [base[0], line('cinq dix sept')])['conflicts']
        self.assertEqual('', asked['mine'])
        self.assertIn('dix', asked['theirs'])

    def test_a_list_emptied_and_no_longer_written_is_still_a_list(self):
        from wama.common.services.edit_merge import merge
        one, two = {'i': 0, 'box': [1, 2, 3, 4]}, {'i': 0, 'box': [50, 60, 70, 80]}
        self.assertEqual([two], merge({'added': [one]}, {}, {'added': [one, two]})['value']['added'])
        self.assertEqual([two], merge({'added': [one]}, {'added': [one, two]}, {})['value']['added'])
        self.assertEqual({}, merge({'added': [one]}, {}, {})['value'])

    def test_the_bounds_of_one_element_are_never_taken_from_both(self):
        from wama.common.services.edit_merge import merge
        line = lambda start, end: {'text': 'un deux', 'start_time': start, 'end_time': end}
        (asked,) = merge([line(2, 12)], [line(10, 12)], [line(2, 8)])['conflicts']
        self.assertEqual({'début : 10', 'fin : 12'}, set(asked['mine'].split(' · ')))
        for choice, want in (('mine', line(10, 12)), ('theirs', line(2, 8))):
            self.assertEqual([want], merge([line(2, 12)], [line(10, 12)], [line(2, 8)], {asked['id']: choice})['value'])
        # The words of one and the bounds of the other are apart.
        self.assertEqual([{**line(10, 12), 'text': 'un trois'}],
                         merge([line(2, 12)], [line(10, 12)], [{**line(2, 12), 'text': 'un trois'}])['value'])

    def test_an_element_two_people_cut_differently_is_never_kept_twice(self):
        from wama.common.services.edit_merge import merge
        line = lambda text: {'text': text, 'speaker_id': 'A'}
        base = [line('zéro'), line('un deux trois quatre cinq'), line('fin')]
        cut = lambda *parts: [base[0], *map(line, parts), base[2]]
        mine, theirs = cut('un deux', 'trois quatre cinq'), cut('un deux trois', 'quatre cinq')
        (asked,) = merge(base, mine, theirs)['conflicts']
        self.assertEqual(mine, merge(base, mine, theirs, {asked['id']: 'mine'})['value'])
        self.assertEqual(theirs, merge(base, mine, theirs, {asked['id']: 'theirs'})['value'])

    def test_two_elements_added_at_one_place_both_stay(self):
        from wama.common.services.edit_merge import merge
        base = {'added': [], 'removed': []}
        one, two = {'i': 0, 'box': [1, 2, 3, 4]}, {'i': 0, 'box': [5, 6, 7, 8]}
        got = merge(base, {'added': [one], 'removed': []}, {'added': [two], 'removed': []})
        self.assertCountEqual([one, two], got['value']['added'])


class EveryEditPageSaysWhoWroteTest(SimpleTestCase):
    """Universal by construction (2026-12-31) : the page module is mounted by the CORE, a brick only says where it
    shows each path of the value. A new page of known bricks has nothing to write ; a new brick that shows the edited
    value without saying where is caught here, whatever its app."""

    #: Bricks that read the edited value and show something else than its passages.
    SHOWS_SOMETHING_ELSE = {
        'media_timeline': 'the segments on the time axis : their colours say the speaker',
        'playback_writing': 'writes while playing, shows nothing of the value',
        'speaker_names': 'the names of the speakers, a setting of the card',
        'text_proposals': 'proposals on the text, not the text',
    }

    def _sources(self):
        from pathlib import Path

        from django.contrib.staticfiles import finders

        from wama.common import surfaces
        surfaces.load_all()
        return surfaces, {key: Path(finders.find(brick.script)).read_text(encoding='utf-8')
                          for key, brick in surfaces.BRICKS.items() if brick.script and finders.find(brick.script)}

    def test_every_brick_that_shows_the_edited_value_says_where(self):
        _surfaces, sources = self._sources()
        reads = {key for key, js in sources.items() if 'ctx.value()' in js}
        says = {key for key, js in sources.items() if re.search(r'\bauthors:\s', js)}
        self.assertGreaterEqual(len(says), 5)
        self.assertEqual(set(self.SHOWS_SOMETHING_ELSE), reads - says)

    def test_every_editable_page_has_one(self):
        surfaces, sources = self._sources()
        says = {key for key, js in sources.items() if re.search(r'\bauthors:\s', js)}
        pages = [s for s in surfaces.SURFACES.values() if not s.read_only]
        self.assertTrue(pages)
        self.assertEqual([], [s.id for s in pages if not {slot.brick for slot in s.slots} & says])

    def test_the_page_and_its_served_copy_carry_the_module(self):
        from pathlib import Path

        from django.conf import settings
        base = Path(settings.BASE_DIR)
        name = 'common/js/surfaces/wama-edit-authors.js'
        self.assertEqual((base / 'wama/common/static' / name).read_text(encoding='utf-8'),
                         (base / 'staticfiles' / name).read_text(encoding='utf-8'))
        page = (base / 'wama/common/templates/common/surface.html').read_text(encoding='utf-8')
        self.assertLess(page.index('wama-edit-authors.js'), page.index('wama-surface.js'))


class AuthorsOnThePageTest(SimpleTestCase):
    """The rules of the page module, run in V8 on the file served."""

    def setUp(self):
        from pathlib import Path

        from django.conf import settings
        from py_mini_racer import MiniRacer
        self.engine = MiniRacer()
        self.engine.eval('var window = this;' + (
            Path(settings.BASE_DIR) / 'staticfiles/common/js/surfaces/wama-edit-authors.js').read_text(encoding='utf-8'))

    def _call(self, name, *args):
        said = ', '.join(json.dumps(a) for a in args)
        return json.loads(self.engine.eval(f'JSON.stringify(WamaEditAuthors.{name}({said}))'))

    def test_a_passage_is_painted_in_the_slice_that_shows_it(self):
        marks = [{'path': [0, 'text'], 'runs': [[8, 10, 'a'], [20, 25, 'b'], [12, 12, 'gone']]},
                 {'path': [1, 'reviewed'], 'id': 'c'}]
        self.assertEqual([{'id': 'a', 'from': 0, 'to': 2}, {'id': 'gone', 'from': 4, 'to': 4}],
                         self._call('hits', marks, {'path': [0, 'text'], 'from': 8, 'to': 16}))
        self.assertEqual([{'id': 'a'}, {'id': 'b'}, {'id': 'gone'}], self._call('hits', marks, {'path': [0]}),
                         'an element says everything written inside it')
        self.assertEqual([{'id': 'c'}], self._call('hits', marks, {'path': ['1', 'reviewed']}))
        self.assertEqual([], self._call('hits', marks, {'path': [10, 'text'], 'from': 0, 'to': 9}))

    def test_the_caret_follows_what_someone_else_wrote_before_it(self):
        self.assertEqual(14, self._call('movedOffset', 'bonjour monde', 'bonjour à monde', 12))
        self.assertEqual(3, self._call('movedOffset', 'bonjour monde', 'bonjour à monde', 3))
        self.assertEqual(8, self._call('movedOffset', 'bonjour le monde', 'bonjour monde', 9))

    def test_a_reading_older_than_a_save_or_under_a_finger_is_not_taken(self):
        self.engine.eval("""var heard = {}, taken = 0, turn = '', here = 't1', late = null, localStorage = {getItem: function () { return '0'; }};
            var node = function () { return {style: {setProperty: function () {}}, dataset: {}, classList: {add: function () {}},
                appendChild: function () {}, insertBefore: function () {}, querySelector: function () { return null; }, contains: function () { return false; },
                setAttribute: function () {}, addEventListener: function (name, f) { heard[name] = f; }}; };
            var document = node(); document.createElement = node; document.body = node(); document.activeElement = null;
            window.addEventListener = function (name, f) { heard[name] = f; };
            var setTimeout = function () {}, clearTimeout = setTimeout;
            window.WamaApp = {jsonOrExplain: function (x) { return x; }};
            var fetch = function (url) {
                if (url.indexOf('pulse') > 0) return Promise.resolve({people: [], mark: turn});
                if (url.indexOf('/authors') === 0) return Promise.resolve({people: [], changes: {}, marks: [], token: here, mark: 'm'});
                return new Promise(function (done) { late = function () { done({token: 't0', value: 'old'}); }; }); };
            var page = node(), api = WamaEditAuthors.create({head: node(), root: {ownerDocument: {querySelectorAll: function () { return []; }}}, page: page,
                url: '/authors', dataUrl: '/data', bricks: function () { return []; }, field: function () { return ''; },
                token: function () { return here; }, dirty: function () { return false; }, busy: function () { return false; },
                canEdit: function () { return true; }, adopt: function () { taken++; }, banner: function () {}, status: function () {},
                on: function () {}, emit: function () {}});
            api.start();""")

        def play(between, turn=iter(range(9))):              # a promise settles between two `eval`
            self.engine.eval(f"taken = 0; late = null; here = 't1'; turn = 'm{next(turn)}'; api.pulse(); 0")
            self.engine.eval(f"var asked = !!late; {between}; if (late) late(); 0")
            return self.engine.eval('taken')
        self.assertEqual(1, play(''))
        self.assertEqual(0, play("here = 't2'"), 'a save went through while it was read')
        self.assertEqual(0, play('heard.pointerdown()'), 'a gesture has begun')
        self.engine.eval('heard.pointercancel(); 0')
        self.assertEqual(1, play(''), 'scrolling with a finger takes the pointer back')
        self.assertEqual(0, play('heard.pointerdown(); heard.dragstart(); heard.pointercancel()'), 'a drag goes on')

    def test_the_chosen_element_is_followed_by_what_it_is_not_by_its_rank(self):
        a, b, c = ({'text': t} for t in 'abc')
        for want, before, after, chosen in (
                (1, [a, b, c], [a, b, c], 1), (0, [a, b], [b], 1), (2, [a, b], [c, a, b], 1),
                (None, [a, b, c], [a, c], 1), (1, [a, b], [a, c], 1),            # corrected where it is
                ('a0', {'added': [a, b]}, {'added': [b]}, 'a1'), (None, {'added': [a, b]}, {'added': [a]}, 'a1'),
                ('d3', {'added': [a]}, {'added': []}, 'd3'), (3, {'added': [a]}, {}, 3), (None, [a], [], None)):
            with self.subTest(before=before, after=after, chosen=chosen):
                self.assertEqual(want, self._call('followed', before, after, chosen))

    def test_alone_nothing_is_shown_and_a_present_person_is(self):
        mine = {'people': [{'key': 'u1', 'name': 'A', 'me': True, 'colour': 1, 'count': 4}], 'changes': {}}
        self.assertFalse(self._call('involved', self._call('shownPeople', mine, [])))
        people = self._call('shownPeople', mine, [{'key': 'u2', 'name': 'B'}])
        self.assertEqual([('u1', False), ('u2', True)], [(p['key'], p['here']) for p in people])
        self.assertTrue(self._call('involved', people))

    def test_the_last_visit_counts_changes_not_marks(self):
        told = {'people': [{'key': 'u2', 'name': 'B'}],
                'changes': {'1': {'by': 'u2', 'fresh': True}, '2': {'by': 'u2', 'fresh': True},
                            '3': {'by': 'u2', 'fresh': True, 'quiet': True}, '4': {'by': 'u2', 'fresh': False}}}
        self.assertEqual('B : 2 changements', self._call('sinceSaid', told))
