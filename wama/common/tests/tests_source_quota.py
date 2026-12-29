"""The common quota brick of external services (ROADMAP §8d step 3, 2026-10-14).

Before it, five places handled a rate limit (HTTP 429) each its own way and none COUNTED: a limit
was found by hitting it. The brick counts every served call per (source, key scope, model), reads
the ceilings DECLARED on the source (`ExternalSource.quotas`), LEARNS the ceiling at the first real
refusal, and the automatic draw leaves out a model whose quota is reached — before the refusal.
"""
import os
import tempfile
import time
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase

from wama.common import external_sources
from wama.common.external_sources import Quota
from wama.common.services import source_quota as q

#: A fixed instant at the START of a minute (1 000 000 020 = 16 666 667 minutes exactly): the
#: sliding estimate then reads the current window alone.
T0 = 1_000_000_020.0


class QuotaTestCase(SimpleTestCase):

    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()


class CountTest(QuotaTestCase):

    def test_a_served_call_is_counted_for_its_key_and_its_model(self):
        q.record('albert', 'user:1', 'chat', now=T0)
        q.record('albert', 'user:1', 'chat', now=T0)
        self.assertEqual(2, q.used('albert', 'user:1', 'm:chat', q.REQUESTS, q.MINUTE, T0))
        # Counter-tests: another key, another model are not concerned.
        self.assertEqual(0, q.used('albert', 'instance', 'm:chat', q.REQUESTS, q.MINUTE, T0))
        self.assertEqual(0, q.used('albert', 'user:1', 'm:other', q.REQUESTS, q.MINUTE, T0))

    def test_tokens_are_counted_apart_from_requests(self):
        q.record('albert', 'user:1', 'chat', tokens=150, now=T0)
        self.assertEqual(150, q.used('albert', 'user:1', 'm:chat', q.TOKENS, q.MINUTE, T0))
        self.assertEqual(1, q.used('albert', 'user:1', 'm:chat', q.REQUESTS, q.MINUTE, T0))

    def test_the_count_slides_over_the_window_boundary(self):
        """Just after the boundary, the calls of the previous minute still weigh: a provider that
        counts by sliding window would refuse there, and a fixed count would read 0."""
        start = (T0 // 60) * 60                     # a minute boundary
        for _ in range(10):
            q.record('albert', 'user:1', 'chat', now=start + 50)
        self.assertEqual(9, q.used('albert', 'user:1', 'm:chat', q.REQUESTS, q.MINUTE, start + 66))
        self.assertEqual(0, q.used('albert', 'user:1', 'm:chat', q.REQUESTS, q.MINUTE, start + 130))


class DeclaredQuotaTest(QuotaTestCase):

    def test_the_free_models_of_openrouter_share_one_counter(self):
        """Declared on the source: 20 requests a minute for ALL the `:free` models together."""
        self.assertIn(Quota(20, 60, models=':free'), external_sources.get('openrouter').quotas)
        for i in range(20):
            q.record('openrouter', 'user:1', f'vendor/model-{i % 2}:free', now=T0)
        self.assertEqual(q.QUOTA_REACHED, q.exhausted('openrouter', 'user:1', 'vendor/model-0:free', T0))
        self.assertEqual(q.QUOTA_REACHED, q.exhausted('openrouter', 'user:1', 'other/x:free', T0))
        # Counter-test: a paid model of the same source is outside that group.
        self.assertEqual('', q.exhausted('openrouter', 'user:1', 'vendor/model', T0))

    def test_a_per_model_quota_counts_each_model_alone(self):
        quota = Quota(2, 60, per_model=True)
        with mock.patch.object(q, '_declared', return_value=(quota,)):
            q.record('albert', 'user:1', 'a', now=T0)
            q.record('albert', 'user:1', 'a', now=T0)
            q.record('albert', 'user:1', 'b', now=T0)
            self.assertEqual(q.QUOTA_REACHED, q.exhausted('albert', 'user:1', 'a', T0))
            self.assertEqual('', q.exhausted('albert', 'user:1', 'b', T0))

    def test_a_source_that_announces_nothing_is_never_blocked_by_the_count(self):
        """ILaaS, measured on 2026-10-14: no limit header, no `/me/info`. Nothing declared."""
        self.assertEqual((), external_sources.get('ilaas').quotas)
        for _ in range(500):
            q.record('ilaas', 'instance', 'mistral', now=T0)
        self.assertEqual('', q.exhausted('ilaas', 'instance', 'mistral', T0))


class LearnedCeilingTest(QuotaTestCase):

    def test_the_first_real_refusal_teaches_the_ceiling(self):
        for _ in range(10):
            q.record('ilaas', 'instance', 'mistral', now=T0)
        self.assertEqual(10, q.learn_from_refusal('ilaas', 'instance', 'mistral', now=T0))
        self.assertEqual(q.QUOTA_REACHED, q.exhausted('ilaas', 'instance', 'mistral', T0))
        # Two minutes later the window is empty again: the model comes back.
        self.assertEqual('', q.exhausted('ilaas', 'instance', 'mistral', T0 + 120))

    def test_a_long_wait_means_the_daily_limit_was_hit(self):
        for _ in range(4):
            q.record('albert', 'user:1', 'chat', now=T0)
        q.learn_from_refusal('albert', 'user:1', 'chat', retry_after_s=3600, now=T0)
        # Still out an hour later: it is the day that is used up, not the minute.
        self.assertEqual(q.QUOTA_REACHED, q.exhausted('albert', 'user:1', 'chat', T0 + 3600))

    def test_the_last_refusal_decides_never_the_lowest(self):
        """A ceiling that could only go down would end at 1."""
        for _ in range(3):
            q.record('albert', 'user:1', 'chat', now=T0)
        q.learn_from_refusal('albert', 'user:1', 'chat', now=T0)
        for _ in range(8):
            q.record('albert', 'user:1', 'chat', now=T0 + 600)
        self.assertEqual(8, q.learn_from_refusal('albert', 'user:1', 'chat', now=T0 + 600))

    def test_nothing_served_teaches_nothing(self):
        self.assertEqual(0, q.learn_from_refusal('albert', 'user:1', 'chat', now=T0))
        self.assertEqual('', q.exhausted('albert', 'user:1', 'chat', T0))


def _announce(unit, limit, left, reset):
    return {f'x-ratelimit-limit-{unit}': str(limit), f'x-ratelimit-remaining-{unit}': str(left),
            f'x-ratelimit-reset-{unit}': reset}


class AnnouncedLimitsTest(QuotaTestCase):
    """2026-12-25: a bench had used the 1 000 daily requests of gpt-oss at Albert, and the note closed the
    WHOLE source to the assistant while gemma and deepseek answered in 0.4 s. Headers read that day."""

    DAY_USED_UP = {**_announce('requests', 1000, 0, '1h27m22s'), **_announce('tokens', 128000, 128000, '1m0s')}

    def _refuse(self, source='albert', model='gpt-oss', headers=None):
        q.note_refusal(source, 'user:1', model, wait_s=60, reason='limite de débit', headers=headers)

    def test_a_refusal_leaves_the_other_models_of_the_source_open(self):
        self._refuse()
        out = q.unavailable_keys(['albert:gpt-oss', 'albert:gemma'], lambda source: 'user:1')
        self.assertEqual({'albert:gpt-oss': 'limite de débit'}, out)

    def test_a_counter_shared_by_the_models_closes_the_source(self):
        """Counter-test: the free models of OpenRouter are one counter."""
        self._refuse('openrouter', 'v/a:free')
        self.assertEqual({'openrouter': 'limite de débit'}, q.saturated_sources({'openrouter': 'user:1'}))

    def test_the_announced_ceiling_is_kept_and_the_most_used_limit_is_read_first(self):
        self.assertEqual((q.REQUESTS, 1000, 0, 5242.0), q.announced_limits(self.DAY_USED_UP)[0])
        self._refuse(headers=self.DAY_USED_UP)
        self.assertIn((1000, q.DAY, q.REQUESTS),
                      [(l.count, l.window_s, l.unit) for l in q._learned('albert', 'user:1', 'gpt-oss')])
        self.assertEqual([], q.announced_limits({'content-type': 'x'}))

    def test_the_note_lasts_until_the_announced_reset(self):
        with mock.patch.object(q, 'note_saturation') as note:
            self._refuse(headers=self.DAY_USED_UP)
        self.assertEqual(5242.0, note.call_args.kwargs['seconds'])
        # A refusal of the MINUTE, the day still open, does not close the model for hours.
        with mock.patch.object(q, 'note_saturation') as note:
            self._refuse(headers=_announce('requests', 1000, 900, '5h0m0s'))
        self.assertEqual(60, note.call_args.kwargs['seconds'])

    def test_the_day_announced_is_the_one_of_the_service(self):
        """Our sliding count kept the model closed after the service had reopened it."""
        now = time.time()
        for _ in range(12):
            q.record('albert', 'user:1', 'm', now=now)
        q.learn_announced('albert', 'user:1', 'm', _announce('requests', 10, 0, '1h0m0s'))
        self.assertEqual(q.QUOTA_REACHED, q.exhausted('albert', 'user:1', 'm', now))
        self.assertEqual('', q.exhausted('albert', 'user:1', 'm', now + 3700))

    def test_a_served_answer_teaches_the_token_ceiling_too(self):
        """128 000 tokens a minute for gemma: a single turn of the former 113 000-token prompt filled it."""
        q.learn_announced('albert', 'user:1', 'gemma', _announce('tokens', 128000, 9000, '40s'))
        q.record('albert', 'user:1', 'gemma', tokens=120000, now=T0)
        self.assertEqual('', q.exhausted('albert', 'user:1', 'gemma', T0))
        q.record('albert', 'user:1', 'gemma', tokens=9000, now=T0)
        self.assertEqual(q.QUOTA_REACHED, q.exhausted('albert', 'user:1', 'gemma', T0))


class BackgroundLeavesRoomTest(QuotaTestCase):
    """A bench uses the key of the account that launches it: its assistant's."""

    def _room(self, served, window, clock):
        reset = '1h0m0s' if window == q.DAY else '30s'
        q.learn_announced('albert', 'user:1', 'm', _announce('requests', 10, 10 - served, reset))
        for _ in range(served):
            q.record('albert', 'user:1', 'm', now=clock.now)
        with q.in_background():
            room = q.background_room('albert', 'user:1', 'm', sleep=clock.sleep, clock=clock)
            self.waited = q.time_waited()
        return room

    def test_the_last_share_of_the_day_is_left_to_the_exchanges(self):
        self.assertTrue(self._room(7, q.DAY, _Clock(T0)))
        clock = _Clock(T0)
        self.assertFalse(self._room(8, q.DAY, clock))
        self.assertEqual([], clock.slept, 'hours are not waited for')
        # Counter-test: an exchange is never held.
        self.assertTrue(q.background_room('albert', 'user:1', 'm', clock=clock))

    def test_a_full_minute_is_waited_for(self):
        clock = _Clock(T0)
        self.assertTrue(self._room(8, q.MINUTE, clock))
        self.assertTrue(clock.slept)
        # The wait is told to whoever clocks the model (2026-12-29), and forgotten with the work itself.
        self.assertAlmostEqual(sum(clock.slept), self.waited)
        self.assertEqual(0.0, q.time_waited())


class UnavailableKeysTest(QuotaTestCase):

    def test_the_draw_leaves_out_a_noted_source_and_a_used_up_model(self):
        q.note_saturation('anthropic', scope=q.ALL_KEYS, seconds=60, reason='indisponible')
        for _ in range(5):
            q.record('albert', 'user:1', 'chat')
        q.learn_from_refusal('albert', 'user:1', 'chat')
        out = q.unavailable_keys(['albert:chat', 'albert:other', 'anthropic:claude', 'ilaas:m'],
                                 lambda source: 'user:1')
        self.assertEqual({'albert:chat': q.QUOTA_REACHED, 'anthropic:claude': 'indisponible'}, out)


class SearchEngineQuotaTest(QuotaTestCase):
    """A search engine that refuses (429) is noted by the same brick, and the next search goes to
    the next usable engine while the note lasts — there was no fallback at all before."""

    class _Resp:
        def __init__(self, status, payload=None):
            self.status_code, self._payload, self.headers = status, payload or {}, {}

        def json(self):
            return self._payload

        def raise_for_status(self):
            pass

    def _engine_for(self):
        from wama.common.search_engines import registry
        with mock.patch.object(registry, 'preferred_slug', return_value='exa'), \
                mock.patch.object(registry, 'usable_slugs', return_value=['exa', 'staan']), \
                mock.patch.object(registry, 'key_for', return_value='k'):
            return registry.engine_for(None).slug

    def test_a_refusal_hands_the_next_search_to_the_next_engine(self):
        from wama.common.search_engines import SearchEngineUnavailable, get_engine
        self.assertEqual('exa', self._engine_for())
        engine = get_engine('exa', api_key='k')
        with mock.patch('requests.post', return_value=self._Resp(429)):
            with self.assertRaises(SearchEngineUnavailable):
                engine.search('monstera')
        self.assertEqual('staan', self._engine_for())

    def test_a_served_search_is_counted(self):
        from wama.common.search_engines import get_engine
        engine = get_engine('exa', api_key='k', scope='user:2')
        with mock.patch('requests.post', return_value=self._Resp(200, {'results': []})):
            engine.search('monstera')
        self.assertEqual(1, q.used('exa', 'user:2', 'm:', q.REQUESTS, q.MINUTE))


class AlbertTranscriptionCountsTest(QuotaTestCase):
    """The speech recognition of Albert has its own wait on 429: it now counts and notes through
    the same brick, so the dictation and the draw see its refusals."""

    def setUp(self):
        super().setUp()
        from wama.common.backends.albert_asr_backend import AlbertTranscriptionBackend
        self.folder = tempfile.mkdtemp()
        self.audio = os.path.join(self.folder, 'a.wav')
        with open(self.audio, 'wb') as fh:
            fh.write(b'RIFF')
        self.backend = AlbertTranscriptionBackend()
        self.backend.authorize('key', scope='user:3')

    def _post(self, *statuses):
        responses = [mock.MagicMock(status_code=s, headers={}, json=lambda: {'text': ''})
                     for s in statuses]
        with mock.patch('requests.post', side_effect=responses), mock.patch('time.sleep'):
            try:
                self.backend._post(self.audio, {'model': 'whisper'}, retries=len(statuses) - 1)
            except Exception:
                pass

    def test_a_served_transcription_is_counted_for_the_key(self):
        self._post(200)
        self.assertEqual(1, q.used('albert', 'user:3', 'm:whisper', q.REQUESTS, q.MINUTE))
        with q.in_background(), mock.patch.object(q, 'background_room', return_value=False):
            self._post(200)
        self.assertEqual(1, q.used('albert', 'user:3', 'm:whisper', q.REQUESTS, q.MINUTE), 'a bench leaves room')

    def test_a_refusal_is_noted_for_the_key(self):
        self._post(429)
        keys = ['albert:whisper', 'albert:chat']
        # The refused MODEL (2026-12-25): the assistant's chat stays open while a batch transcribes.
        self.assertEqual({'albert:whisper': 'limite de débit'}, q.saturated_models(keys, {'albert': 'user:3'}))
        # Counter-test: another key is not concerned.
        self.assertEqual({}, q.saturated_models(keys, {'albert': 'user:4'}))


class _Clock:
    """A clock that only moves when the pace waits on it — no real sleeping in the suite."""

    def __init__(self, now):
        self.now = now
        self.slept = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


class PaceTest(QuotaTestCase):
    """The pace (2026-12-01, ROADMAP §33 M1): a source that imposes a RHYTHM — arXiv, one request
    every three seconds for all our machines — gets its calls spaced, across processes, by slots
    reserved in the shared cache. Counting alone rounds a 3 s window and lets a call through early."""

    def wait(self, clock, source='arxiv', scope='instance', max_wait_s=10.0):
        return q.wait_for_room(source, scope, max_wait_s=max_wait_s, sleep=clock.sleep, clock=clock)

    def test_the_interval_is_the_strictest_declared_rhythm(self):
        self.assertEqual(3.0, q.pace_interval('arxiv'))
        self.assertEqual(1.0, q.pace_interval('crossref'))
        self.assertAlmostEqual(1 / 3, q.pace_interval('opencitations'))
        # Counter-test: a source that declares nothing has no rhythm.
        self.assertEqual(0.0, q.pace_interval('hal'))

    def test_successive_calls_are_never_closer_than_the_interval(self):
        clock = _Clock(T0 + 1.7)                    # in the middle of a 3 s slot
        times = []
        for _ in range(4):
            self.assertTrue(self.wait(clock))
            times.append(clock.now)
        self.assertEqual(0.0, times[0] - (T0 + 1.7), 'the first call goes at once')
        for before, after in zip(times, times[1:]):
            self.assertGreaterEqual(after - before, 3.0 - 1e-9)

    def test_two_keys_have_their_own_rhythm(self):
        clock = _Clock(T0)
        self.assertTrue(self.wait(clock, scope='user:1'))
        self.assertTrue(self.wait(clock, scope='user:2'))
        self.assertEqual([], clock.slept)

    def test_no_slot_within_the_wait_says_no_without_sleeping_past_it(self):
        clock = _Clock(T0)
        for _ in range(3):
            self.assertTrue(self.wait(clock, max_wait_s=10.0))
        clock.now = T0                              # three callers at the same instant
        self.assertFalse(self.wait(clock, max_wait_s=2.0))

    def test_a_learned_ceiling_reached_says_no_at_once(self):
        """A real refusal fixed a daily ceiling: waiting a few seconds would not help."""
        for _ in range(5):
            q.record('hal', 'instance', now=T0)
        q.learn_from_refusal('hal', 'instance', retry_after_s=3600, now=T0)
        clock = _Clock(T0 + 1)
        self.assertFalse(self.wait(clock, source='hal'))
        self.assertEqual([], clock.slept)

    def test_a_source_without_rhythm_goes_at_once(self):
        clock = _Clock(T0)
        for _ in range(5):
            self.assertTrue(self.wait(clock, source='hal'))
        self.assertEqual([], clock.slept)
