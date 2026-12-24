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
