"""Les DONNÉES d'une prise en direct (2026-12-29, `ROADMAP §32.8`), du poste d'acquisition au `.wdat` d'une card :
rien ne se perd quand le réseau tombe, l'instant donné par une source ne change jamais, et l'écart de chaque horloge
se mesure au lieu de se supposer.
"""
import json
import shutil
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from wama.common import take_views
from wama.common.services import live_takes

from .core import live_log
from .relay import Refused, Relay
from .sources import load, probe
from .take_assembly import write_take


class Workspace:
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory(prefix='wama_live_')
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def _log(self, name, *facts, tail=b''):
        path = self.folder / name
        path.write_bytes(b''.join(live_log.line(f) for f in ({'wlive': 1, 'software': 'banc'}, *facts)) + tail)
        return path


SPEED = {'stream': {'name': 'speed', 'columns': [['value', 'm/s']], 'rate': 10, 'type': 'timeseries', 'stamped': 'source'}}


class LiveLogTest(Workspace, SimpleTestCase):

    def test_the_times_are_those_of_the_source_and_what_is_missing_is_counted(self):
        path = self._log('a.wlive', SPEED, [0, 1, 5321.4, [1.0]], [0, 2, 5321.5, [float('nan')]], [0, 6, 5321.9, [3.0]],
                             [0, 7, None, [4.0]])
        found = load(path)
        signal = found.get('speed')
        self.assertEqual([5321.4, 5321.5, 5321.9], list(signal._times))
        self.assertEqual((-5321.4, 3, 'm/s'), (found.offset('speed'), signal.meta.losses, signal.meta.units['value']))
        self.assertEqual([1.0, None, 3.0], [row['value'] for row in signal.rows(0, 3)])
        self.assertIn('1 échantillon', signal.meta.comments)

    def test_a_file_cut_anywhere_is_read_up_to_its_last_whole_line(self):
        whole = self._log('a.wlive', SPEED, [0, 1, 1.0, [1.0]], [0, 2, 2.0, [2.0]]).read_bytes()
        head = whole.index(b'\n') + 1
        for cut in range(head, len(whole)):
            (self.folder / 'b.wlive').write_bytes(whole[:cut])
            read = live_log.read_log(self.folder / 'b.wlive')
            self.assertEqual(0, read.unread)
            self.assertEqual(max(0, whole[:cut].count(b'\n') - 2), sum(len(s.times) for s in read.streams))

    def test_late_samples_take_their_place_and_a_broken_line_is_counted(self):
        path = self._log('a.wlive', SPEED, [0, 2, 2.0, [2.0]], [0, 1, 1.0, [1.0]], [4, 1, 1.0, [1.0]], [0, 'x'],
                             tail=b'{broken\n')
        read = live_log.read_log(path)
        self.assertEqual(([1.0, 2.0], [[1.0], [2.0]], 3), (list(read.streams[0].times), read.streams[0].values(0, 9), read.unread))

    def test_a_late_number_is_not_a_loss_and_a_numbering_may_start_again(self):
        for numbers, losses in (((1, 3, 2, 4), 0), ((1, 6, 4), 3), ((1, 6, 2, 5, 3, 4), 0), ((8, 9, 1, 2), 0), ((1, 1, 2), 0),
                                ((1, 2, 3, 4, 5, 6, 2, 7), 0), ((1, 2, 3, 2, 5), 1),
                                ((1, 2, 3, 4, 5, 6, 1, 3, 4), 1), ((1, 2, 3, 4, 5, 6, 3, 4, 7), 0),
                                ((65534, 0, 65535, 1, 2), 0), ((1, 2, 3, 4, 5, 6, 2, 5, 7), 0)):
            with self.subTest(numbers=numbers):
                path = self._log('a.wlive', SPEED, *[[0, n, float(i), [1.0]] for i, n in enumerate(numbers)])
                self.assertEqual(losses, live_log.read_log(path).streams[0].losses)

    def test_a_date_of_another_day_is_set_aside_and_another_clock_is_told_apart(self):
        clock = [{'clock': [5e8 + s, 6e8 + s, 0.001]} for s in range(3)]
        read = live_log.read_log(self._log('a.wlive', SPEED, *clock, [0, 1, 0.0, [9.0]], [0, 2, 5e8, [1.0]], [0, 3, 5e8 + 1, [2.0]]))
        self.assertEqual(([[1.0], [2.0]], 1, False), (read.streams[0].values(0, 9), read.streams[0].undated, read.other_clock))
        read = live_log.read_log(self._log('b.wlive', SPEED, *clock, [0, 1, 5321.0, [1.0]], [0, 2, 5322.0, [2.0]]))
        self.assertEqual((True, None, 2), (read.other_clock, read.offset(), len(read.streams[0].times)))

    def test_a_computer_off_the_network_for_days_loses_no_sample(self):
        path = self._log('a.wlive', SPEED, {'clock': [0.0, 6e8, 0.001]}, *[[0, i + 1, 3600.0 * i, [float(i)]] for i in range(72)])
        read = live_log.read_log(path)
        self.assertEqual((72, 0, False), (len(read.streams[0].times), read.streams[0].undated, read.other_clock))

    def test_a_rare_marker_is_judged_with_the_whole_log(self):
        """The clock measured only when the network came back : what covers the days before is another stream."""
        path = self._log('a.wlive', SPEED, {'stream': {'name': 'marker', 'columns': ['x']}}, {'clock': [72 * 3600.0, 6e8, 0.001]},
                         *[[0, i + 1, 3600.0 * i, [float(i)]] for i in range(73)], [1, 1, 3600.0, [1.0]], [1, 2, 71 * 3600.0, [2.0]],
                         [1, 3, 9e9, [3.0]])
        marker = live_log.read_log(path).streams[1]
        self.assertEqual(([3600.0, 71 * 3600.0], 1, False), (list(marker.times), marker.undated, marker.other_clock))
        marker = load(path).get('marker')
        self.assertEqual(3600.0, load(path).offset('marker') + marker._times[0])

    def test_a_declaration_that_cannot_be_read_keeps_its_rank(self):
        path = self._log('a.wlive')
        path.write_bytes(path.read_bytes() + b'{"stream": brok}\n' + live_log.line(SPEED) + live_log.line([1, 1, 1.0, [7.0]]))
        self.assertEqual([[7.0]], live_log.read_log(path).streams[1].values(0, 1))

    def test_a_clock_put_right_during_the_take_is_a_jump_and_a_drift_is_not(self):
        for name, step, jump in (('jump', -60, -60), ('ahead', 5, 5), ('drift', 0.005, 0), ('after_an_hour', 3, 3)):
            with self.subTest(name=name):
                every = 3600 if name == 'after_an_hour' else 10
                clock = [{'clock': [1000.0 + every * i + step * (i if name == 'drift' else i > 3), 5000.0 + every * i, 0.001]}
                         for i in range(8)]
                read = live_log.read_log(self._log(f'{name}.wlive', SPEED, *clock, {'clock': [1.0, 2.0, -30.0]}, [0, 1, 1000.0, [1.0]]))
                self.assertAlmostEqual(jump, read.jump, places=3)
                self.assertEqual(8, len(read.clock), 'a negative error measures nothing')

    def test_two_measures_a_table_cannot_tell_apart_are_both_kept(self):
        path = self._log('a.wlive', {'stream': {'name': 'eye', 'columns': ['x', 'X', 'time', 'time_value']}}, [0, 1, 1.0, [1.0, 2.0, 3.0, 4.0]])
        self.assertEqual({'x': 1.0, 'X_2': 2.0, 'time_value': 3.0, 'time_value_2': 4.0}, load(path).get('eye').rows(0, 1)[0])

    def test_another_file_is_not_taken_for_a_log(self):
        for content in (b'', b'{"a": 1}\n', b'[1]\n', b'{"wlive": 9}\n', b'time,speed\n'):
            (self.folder / 'b.wlive').write_bytes(content)
            with self.subTest(content=content), self.assertRaises(ValueError):
                load(self.folder / 'b.wlive')

    def test_what_the_file_holds_is_said_without_reading_a_sample(self):
        path = self._log('a.wlive', SPEED, {'clock': [0.0, 100.0, 0.001]}, {'clock': [100.0, 200.5, 0.001]}, [0, 1, 1.0, [1.0]])
        said = probe(path)
        self.assertEqual((['speed'], ['value'], 'banc'), (said.streams, said.columns['speed'], said.attributes['software']))
        self.assertIn('dérive de 500 ms', said.notes)


class PostedRelay(Relay):
    """Le relais, branché sur les vraies routes de WAMA. `cuts` : ce qui arrive aux prochaines demandes."""

    def __init__(self, client, *args, **kwargs):
        self.http, self.cuts, self.asked = client, [], 0
        super().__init__('http://wama', *args, **kwargs)

    def request(self, path, data, content_type):
        self.asked += 1
        if self.asked > 60:
            self.failed = AssertionError('the sending never ends')       # a guard turns red, it does not hang
        cut = self.cuts.pop(0) if self.cuts else None
        if cut == 'before':
            raise OSError('réseau')
        if isinstance(cut, Exception):
            raise cut
        if isinstance(cut, (dict, tuple)):
            return (*cut, None) if isinstance(cut, tuple) else (200, cut, None)
        answer = self.http.post(f'/api/v1/takes/{path}', data, content_type=content_type,
                                headers={'Authorization': f'Token {self.token}'})
        if cut == 'after':
            raise OSError('la réponse est perdue')
        said = answer.json() if 'json' in answer.headers['Content-Type'] else {}
        now = answer.headers.get('Wama-Time')
        return answer.status_code, said, float(now) if now else None


class RelayTest(Workspace, TestCase):

    @classmethod
    def setUpTestData(cls):
        from rest_framework.authtoken.models import Token
        cls.user = get_user_model().objects.create_user('acquisition', password='x')
        cls.token = Token.objects.create(user=cls.user).key

    def setUp(self):
        super().setUp()
        self.addCleanup(lambda: [live_takes.discard_take(self.user, t['take']) for t in live_takes.takes_of(self.user)])
        self.said = []
        for name in ('SEND_EVERY_S', 'RETRY_S'):
            patched = mock.patch(f'wama_data.relay.{name}', 0 if name == 'SEND_EVERY_S' else (0,))
            patched.start()
            self.addCleanup(patched.stop)

    def _relay(self, token=None, **kwargs):
        kwargs.setdefault('clock', lambda: 0.0)
        relay = PostedRelay(self.client, token or self.token, self.folder, on_state=self.said.append, **kwargs)
        self.addCleanup(relay._file.close)
        return relay

    def _received(self):
        found = live_takes.takes_of(self.user)
        return (Path(settings.MEDIA_ROOT) / found[0]['files'][0]['path']).read_bytes() if found else b''

    def _run_to_the_end(self, relay):
        relay._ending.set()
        relay._run()

    def test_a_network_that_falls_loses_nothing_and_doubles_nothing(self):
        relay = self._relay(software='banc')
        speed = relay.stream('speed', [('value', 'm/s')], rate=100)
        relay._open()
        relay.measure_clock()
        for i in range(50):
            speed.push(float(i), at=i / 100)
        relay.cuts = ['before', 'after', 'before']
        for _ in range(3):
            with self.assertRaises(OSError):
                relay.send()
            speed.push(99.0, at=1.0)
        self._run_to_the_end(relay)
        self.assertEqual(relay.path.read_bytes(), self._received())
        read = live_log.read_log(relay.path)
        self.assertEqual((53, 0, 0), (len(read.streams[0].times), read.streams[0].losses, read.unread))

    def test_what_wama_no_longer_has_is_sent_again(self):
        """A machine that stopped short may lose the end of a file it had acknowledged : it says where it stands."""
        relay = self._relay()
        speed = relay.stream('speed', ['value'])
        relay._open()
        speed.push(1.0, at=0.0)
        relay.send()
        path = Path(settings.MEDIA_ROOT) / live_takes.takes_of(self.user)[0]['files'][0]['path']
        path.write_bytes(path.read_bytes()[:7])
        speed.push(2.0, at=1.0)
        relay.send()
        self.assertEqual(relay.path.read_bytes(), self._received())

    def test_the_person_at_the_computer_is_told_when_wama_goes_and_comes_back(self):
        relay = self._relay(clock=lambda: 0.0)
        relay.stream('speed', ['value']).push(1.0, at=0.0)
        relay.cuts = ['before', 'before']
        self._run_to_the_end(relay)
        self.assertEqual(2, len(self.said))
        self.assertIn("l'enregistrement continue", self.said[0].lower())
        self.assertIn('de nouveau', self.said[1])
        self.assertIsNone(relay.failed)

    def test_an_answer_cut_or_unexpected_never_ends_the_sending_in_silence(self):
        """Met by the review of 2026-12-29 : the thread died, and `stop` said that WAMA had everything."""
        from http.client import IncompleteRead
        relay = self._relay(clock=lambda: 0.0)
        relay.stream('speed', ['value']).push(1.0, at=0.0)
        relay.cuts = [IncompleteRead(b''), {'takes': []}, IncompleteRead(b'')]
        self._run_to_the_end(relay)                 # here : a thread of its own does not see the base of the tests
        self.assertTrue(relay.stop(0))
        self.assertEqual(relay.path.read_bytes(), self._received())
        self.assertIn('ne répond pas', self.said[0])

    def test_wama_has_everything_only_when_it_said_so(self):
        relay = self._relay()
        self.assertFalse(relay.stop(0), 'never started')
        relay = self._relay(name='redirige')
        relay.cuts = [(301, {'error': 'ailleurs'})]
        relay.start()
        self.assertFalse(relay.stop(30))
        self.assertIn('ailleurs', self.said[-1])

    def test_a_value_without_a_column_is_refused_and_another_clock_is_told_once(self):
        relay = self._relay(clock=lambda: 1_800_000_000.0)
        eye = relay.stream('eye', ['gaze_x', ('gaze_y', 'px')])
        for values in ((1.0,), (1.0, 2.0, 3.0)):
            self.assertRaises(ValueError, eye.push, *values, at=5321.0)
        for i in range(3):
            eye.push(1.0, 2.0, at=5321.0 + i)
        self.assertEqual(1, len(self.said))
        self.assertIn('clock=', self.said[0])
        self.assertEqual(self.said, live_log.read_log(relay.path).said, 'the file tells it too')
        signal = load(relay.path).get('eye')
        self.assertEqual(({'gaze_x': 1.0, 'gaze_y': 2.0}, {'gaze_y': 'px'}), (signal.rows(0, 1)[0], signal.meta.units))

    def test_what_a_source_cannot_count_is_said_and_what_it_counts_is_missed(self):
        relay = self._relay(clock=lambda: 0.0)
        silent, counted = relay.stream('a', ['value']), relay.stream('b', ['value'], numbered=True)
        silent.push(1.0, at=0.0)
        for number in (4, 7):
            counted.push(1.0, at=0.0, sequence=number)
        for push in (lambda: silent.push(1.0, at=0.0, sequence=1), lambda: counted.push(1.0, at=0.0)):
            self.assertRaises(ValueError, push)
        found = load(relay.path)
        self.assertEqual((0, 2), (found.get('a').meta.losses, found.get('b').meta.losses))
        self.assertIn('inconnu', found.get('a').meta.comments)
        self.assertNotIn('inconnu', found.get('b').meta.comments)

    def test_two_takes_of_one_name_may_begin_in_the_same_second(self):
        from . import relay as module
        with mock.patch.object(module.time, 'strftime', return_value='20261230-101500'):
            self.assertEqual(2, len({self._relay(name='RTMaps').path for _ in range(2)}))

    def test_what_the_clock_itself_does_not_know_is_in_the_error(self):
        clock = SimpleNamespace(error=0.25)
        relay = self._relay(clock=type('Clock', (), {'error': clock.error, '__call__': lambda self: 5.0})())
        relay._open()
        relay.measure_clock()
        self.assertGreaterEqual(live_log.read_log(relay.path).clock[0][2], 0.25)

    def test_a_disk_still_full_at_the_end_is_said_and_never_stops_the_others(self):
        relay, told = self._relay(), []
        relay.on_state = told.append
        with mock.patch.object(relay, '_file', SimpleNamespace(flush=mock.Mock(side_effect=OSError('No space left')))):
            self.assertFalse(relay.stop(0))
        self.assertTrue(any('No space left' in line for line in told), told)

    def test_a_dated_source_says_by_which_clock(self):
        """Supposed, a computer put right by 5 s during the take would be 5 s wrong and nothing would show it."""
        relay = Relay('http://wama', 'x', self.folder, name='sans-horloge')
        self.addCleanup(relay._file.close)
        with self.assertRaisesRegex(ValueError, 'clock'):
            relay.stream('eye', ['value'])
        relay.stream('button', ['value'], stamped='reception').push(1.0)

    def test_a_fast_source_never_keeps_the_sending_to_itself(self):
        """Each packet leaves the log longer than it found it : the sending ends all the same, the clock is measured."""
        relay = self._relay()
        speed = relay.stream('speed', ['value'])
        relay._open()
        speed.push(1.0, at=0.0)
        answer, sent = relay.request, []

        def while_it_grows(path, data, content_type):
            sent.append(path)
            self.assertLess(len(sent), 5)
            speed.push(1.0, at=0.0)
            return answer(path, data, content_type)
        with mock.patch.object(relay, 'request', while_it_grows):
            relay.send()
        self.assertEqual(1, len(sent))

    def test_a_wama_that_lost_the_end_is_followed_and_a_failing_one_is_told(self):
        relay = self._relay()
        relay.stream('speed', ['value']).push(1.0, at=0.0)
        relay._open()
        relay.send()
        path = Path(settings.MEDIA_ROOT) / live_takes.takes_of(self.user)[0]['files'][0]['path']
        path.write_bytes(path.read_bytes()[:7])
        relay.cuts = [(502, {})]
        self._run_to_the_end(relay)
        self.assertTrue(relay.stop(0))
        self.assertEqual(relay.path.read_bytes(), self._received())
        self.assertIn('502', self.said[0])

    def test_the_same_refusal_twice_is_waited_for_not_hammered(self):
        relay = self._relay()
        relay.stream('speed', ['value']).push(1.0, at=0.0)
        relay._open()
        relay.cuts = [(409, {'error': 'x', 'expected': 0})] * 2
        with self.assertRaises(Refused):
            relay.send()
        self._run_to_the_end(relay)
        self.assertTrue(relay.stop(0))

    def test_the_clock_of_the_relay_does_not_follow_a_computer_put_right(self):
        from . import relay as module
        before = module.steady_clock()
        with mock.patch.object(module.time, 'time', return_value=5.0):
            self.assertAlmostEqual(before, module.steady_clock(), delta=5)

    def test_a_computer_that_goes_silent_leaves_a_take_that_can_be_used(self):
        relay = self._relay(name='simulateur')
        relay.stream('speed', ['value']).push(1.0, at=0.0)
        relay._open()
        relay.send()
        found = live_takes.takes_of(self.user)[0]
        self.assertEqual((True, 'simulateur.wlive'), (found['writing'], found['files'][0]['name']))
        with mock.patch.object(live_takes, 'STILL_WRITING_S', -1):
            self.assertFalse(live_takes.takes_of(self.user)[0]['writing'], 'nothing to stop : no data, no more writing')
        self.assertEqual(1, len(load(Path(settings.MEDIA_ROOT) / found['files'][0]['path']).get('speed')))

    def test_a_wama_that_takes_no_more_never_stops_the_recording(self):
        relay = self._relay()
        speed = relay.stream('speed', ['value'])
        relay._open()
        with mock.patch.object(live_takes.shutil, 'disk_usage', return_value=mock.Mock(free=1)):
            relay._run()
        self.assertEqual(507, relay.failed.status)
        self.assertIn(str(relay.path), self.said[-1])
        speed.push(1.0, at=0.0)
        self.assertEqual(1, len(load(relay.path).get('speed')))

    def test_only_the_account_of_the_token_sends(self):
        with self.assertRaises(Refused) as refused:
            self._relay(token='0' * 40, name='autre')._open()
        self.assertIn(refused.exception.status, (401, 403))
        relay = self._relay()
        relay._open()
        other = get_user_model().objects.create_user('someone_else', password='x')
        from rest_framework.authtoken.models import Token
        relay.token = Token.objects.create(user=other).key
        with self.assertRaises(Refused) as refused:
            relay.send()
        self.assertEqual(404, refused.exception.status)

    def test_a_stream_is_dated_by_its_source_or_on_arrival_and_says_which(self):
        relay = self._relay(clock=lambda: 12.0)
        dated, undated = relay.stream('a', ['value']), relay.stream('b', ['value'], stamped='reception')
        dated.push(1.0, at=3.0)
        undated.push(2.0)
        for push in (lambda: dated.push(1.0), lambda: undated.push(1.0, at=1.0)):
            self.assertRaises(ValueError, push)
        found = load(relay.path)
        self.assertEqual((3.0, 12.0), (found.get('a')._times[0], found.get('b')._times[0]))
        self.assertNotIn('réception', found.get('a').meta.comments)
        self.assertIn('réception', found.get('b').meta.comments)

    def test_the_proxy_of_the_computer_is_not_asked_for_wama(self):
        """Met on 2026-12-29 : `HTTP_PROXY` set on the machine, and not one packet reached WAMA."""
        from http.server import BaseHTTPRequestHandler, HTTPServer

        class Answer(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                self.send_response(200)
                self.send_header('Wama-Time', '12.5')
                self.end_headers()
                self.wfile.write(b'{"size": 3}')

            def log_message(self, *args):
                pass
        with HTTPServer(('127.0.0.1', 0), Answer) as server, \
                mock.patch.dict('os.environ', {'http_proxy': 'http://127.0.0.1:9', 'no_proxy': ''}):
            threading.Thread(target=server.handle_request, daemon=True).start()
            relay = Relay(f'http://127.0.0.1:{server.server_port}', 'x', self.folder, name='direct')
            self.addCleanup(relay._file.close)
            self.assertEqual((200, {'size': 3}, 12.5), relay.request('T/1/?offset=0', b'abc', 'application/octet-stream'))

    def test_a_wama_that_does_not_answer_never_holds_the_reading_of_the_devices(self):
        """A step is told between two readings : a short wait, then the same step is not told again at once."""
        from . import relay
        tell = relay.Progress('http://wama', 'x')
        with mock.patch.object(relay, 'ask_wama', side_effect=OSError('réseau')) as asked:
            said = [tell('listening'), tell('listening'), tell('sending')]
        self.assertEqual(([False] * 3, 2), (said, asked.call_count))
        from wama.common.services.sending_computers import SILENT_S
        self.assertLess(tell.WAIT_S + tell.AGAIN_S, SILENT_S, 'one step not heard must not make the computer look silent')
        self.assertLessEqual(asked.call_args.args[-1], 5)
        with mock.patch.object(relay, 'ask_wama', return_value=(200, {'stop': True}, None)):
            self.assertTrue(tell('done'))

    def test_an_address_that_moved_is_said_and_never_followed(self):
        """Followed, a POST becomes a plain read : the list of takes would answer in place of the packet."""
        from http.server import BaseHTTPRequestHandler, HTTPServer

        class Moved(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                self.send_response(301)
                self.send_header('Location', 'https://wama.test/')
                self.end_headers()

            def log_message(self, *args):
                pass
        with HTTPServer(('127.0.0.1', 0), Moved) as server:
            threading.Thread(target=server.handle_request, daemon=True).start()
            relay = Relay(f'http://127.0.0.1:{server.server_port}', 'x', self.folder, name='deplace')
            self.addCleanup(relay._file.close)
            with self.assertRaisesRegex(Refused, 'https://wama.test/'):
                relay._open()

    def test_two_threads_never_mix_their_lines(self):
        relay = self._relay()
        streams = [relay.stream(name, ['value']) for name in 'abcd']
        threads = [threading.Thread(target=lambda s=s: [s.push(float(i), at=float(i)) for i in range(300)]) for s in streams]
        [t.start() for t in threads]
        [t.join() for t in threads]
        read = live_log.read_log(relay.path)
        self.assertEqual(([300] * 4, 0), ([len(s.times) for s in read.streams], read.unread))

    def test_the_relay_runs_where_wama_is_not_installed(self):
        """It is copied on the computer, a connection beside it : the standard library, the software connected, nothing of WAMA."""
        import ast
        import sys
        # `relay_lsl` is also read by WAMA, inside its package : the second way of the same import.
        for file, more in (('relay', set()), ('relay_lsl', {'relay', 'pylsl', 'wama_data'}), ('relay_rtmaps', {'relay', 'rtmaps'}),
                           ('relay_start', {'relay'})):
            with self.subTest(file=file):
                tree = ast.parse(Path(__file__).with_name(f'{file}.py').read_text(encoding='utf-8'))
                names = {(n.module or '.') if isinstance(n, ast.ImportFrom) else a.name for n in ast.walk(tree)
                         if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
                self.assertEqual(more, {n.split('.')[0] for n in names} - set(sys.stdlib_module_names))


class OfflineRelay(Relay):
    """Le relais, son journal sur le disque, sans réseau : `stop` rend ce que WAMA a (`has_all`)."""

    def __init__(self, *args, has_all=True, **kwargs):
        super().__init__('http://wama', 'x', *args, **kwargs)
        self.started, self.stopped, self.has_all = False, None, has_all

    def start(self):
        self.started = True

    def stop(self, wait=60):
        self.stopped = wait
        self._file.close()
        return self.has_all


class Connection(Workspace):
    """Un branchement chargé comme sur le poste : `relay.py` à côté de lui, rien de WAMA."""

    def _load(self, name, **modules):
        import importlib.util
        import sys

        from . import relay
        patched = mock.patch.dict(sys.modules, {'relay': relay, **modules})
        patched.start()
        self.addCleanup(patched.stop)
        spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(f'{name}.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


class LslOutlet:
    """Un flux diffusé, et ce que `pylsl` en montre (`StreamInfo`, `StreamInlet` : mêmes noms, mêmes retours)."""

    def __init__(self, name, host, clock, *, uid, labels=None, units=None, channels=1, rate=100.0, source='', kind='EEG', text=False):
        self.said = dict(name=name, hostname=host, uid=uid, type=kind, channel_count=channels, nominal_srate=rate, source_id=source,
                         channel_format=3 if text else 1)
        for key, value in self.said.items():
            setattr(self, key, lambda value=value: value)
        self.get_channel_labels, self.get_channel_units = (lambda: labels), (lambda: units)
        self.clock, self.waiting, self.lost, self.reset, self.answers = clock, [], False, False, True

    def send(self, *samples):
        self.waiting += [(list(values), self.clock()) for values in samples]


class LslNetwork:
    cf_string = 3

    def __init__(self, local_clock):
        self.local_clock, self.outlets, self.opened = local_clock, [], []

    def resolve_streams(self, wait_time=1.0):
        return list(self.outlets)

    def StreamInlet(self, info, recover=True):
        self.opened.append(info.uid())
        network, outlet = self, info

        class Inlet:
            held = outlet

            def open_stream(self, timeout):
                pass

            def info(self, timeout):
                return self.held

            def pull_chunk(self, timeout=0.0, max_samples=1024):
                if self.held.lost:
                    raise RuntimeError('the stream has been lost.')
                some = min(2, max_samples)
                taken, self.held.waiting = self.held.waiting[:some], self.held.waiting[some:]
                # `pylsl` decodes once the samples are taken : what it cannot read goes with all the rest of the chunk
                return [[v.decode('utf-8') if isinstance(v, bytes) else v for v in t[0]] for t in taken], [t[1] for t in taken]

            def time_correction(self, timeout):
                if not self.held.answers:
                    raise RuntimeError('the operation failed due to a timeout.')
                return network.local_clock() - self.held.clock()

            def was_clock_reset(self):
                was, self.held.reset = self.held.reset, False
                return was
        info.inlet = Inlet()
        return info.inlet


class LslTest(Connection, SimpleTestCase):

    def setUp(self):
        super().setUp()
        self.module, self.now, self.relays, self.said = self._load('relay_lsl'), 1000.0, [], []
        self.network = LslNetwork(lambda: self.now)

    def _listener(self, *outlets, **kwargs):
        self.network.outlets = list(outlets)

        def open_relay(computer, clock):
            self.relays.append(OfflineRelay(self.folder / str(len(self.relays)), name=computer, software='LSL', clock=clock,
                                            on_state=self.said.append))
            self.addCleanup(self.relays[-1]._file.close)
            return self.relays[-1]
        listener = self.module.Listener(self.network, open_relay, say=self.said.append, **kwargs)
        listener.look()
        return listener

    def _kept(self, rank=0):
        return {s.name: (list(s.times), s.values(0, 99)) for s in live_log.read_log(self.relays[rank].path).streams}

    def test_each_sending_computer_makes_a_take_at_its_own_clock(self):
        eeg = LslOutlet('EEG', 'casque', lambda: self.now + 5e6, uid='a', channels=2, labels=['Fp1', None], units=['uV', None])
        button = LslOutlet('bouton', 'console', lambda: self.now - 700, uid='b', rate=0.0, kind='Markers', text=True)
        listener = self._listener(eeg, button)
        eeg.send([1.0, 2.0], [3.0, 4.0], [5.0, 6.0])
        button.send(['début'])
        self.assertEqual(4, listener.turn())
        self.assertEqual({'EEG': ([5e6 + 1000] * 3, [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]])}, self._kept(0))
        self.assertEqual({'bouton': ([300.0], [['début']])}, self._kept(1))
        self.assertEqual([5e6 + 1000, 300.0], [relay.clock() for relay in self.relays])
        streams = [live_log.read_log(relay.path).streams[0] for relay in self.relays]
        self.assertEqual((['Fp1', 'value_2'], {'Fp1': 'uV'}, 100, 'timeseries'),
                         (streams[0].columns, streams[0].units, streams[0].rate, streams[0].type))
        self.assertEqual((['value'], None, 'events'), (streams[1].columns, streams[1].rate, streams[1].type))
        self.assertTrue(all(relay.started for relay in self.relays))
        self.assertEqual([], listener.stop())
        listener.tidy()
        self.assertFalse(any(relay.path.exists() for relay in self.relays), 'what WAMA hears itself and has whole is not kept twice')

    def test_a_drift_of_the_sender_is_followed_by_the_clock_and_never_put_in_the_times(self):
        pace = [1.0]
        eeg = LslOutlet('EEG', 'casque', lambda: self.now * pace[0], uid='a')
        listener = self._listener(eeg)
        eeg.send([1.0])
        listener.turn()
        self.now, pace[0] = 1010.0, 1.0001
        eeg.send([2.0])
        listener.turn()
        self.assertEqual([1000.0, 1010.0 * 1.0001], self._kept()['EEG'][0])
        self.assertAlmostEqual(1010.0 * 1.0001, self.relays[0].clock(), places=6)
        self.assertEqual(1, len(self.relays))

    def test_two_alike_devices_are_two_streams_and_one_started_again_is_still_one(self):
        """LSL opens again by itself a stream started again : counted as new, each of its samples would be there twice."""
        one, two = (LslOutlet('EEG', 'casque', lambda: self.now, uid=uid, source='same') for uid in 'ab')
        listener = self._listener(one, two)
        one.send([1.0])
        two.send([2.0])
        listener.turn()
        one.uid = lambda: 'c'
        listener.look()
        self.assertEqual(['a', 'b'], self.network.opened)
        one.send([3.0])
        listener.turn()
        self.assertEqual({'EEG': [[1.0], [3.0]], 'EEG 2': [[2.0]]}, {k: v[1] for k, v in self._kept().items()})

    def test_a_lost_stream_leaves_the_others_and_takes_its_place_again(self):
        eeg, eye = (LslOutlet(name, 'casque', lambda: self.now, uid=name) for name in ('EEG', 'eye'))
        listener = self._listener(eeg, eye)
        eeg.send([1.0])
        listener.turn()
        eeg.lost = True
        eye.send([5.0])
        listener.turn()
        self.assertTrue(any('EEG' in line and 'cessé' in line for line in self.said), self.said)
        back = LslOutlet('EEG', 'casque', lambda: self.now, uid='z')
        self.network.outlets = [eye, back]
        listener.look()
        back.send([2.0])
        listener.turn()
        self.assertEqual({'EEG': [[1.0], [2.0]], 'eye': [[5.0]]}, {k: v[1] for k, v in self._kept().items()})

    def test_a_clock_begun_again_opens_a_take_and_a_program_started_again_does_not(self):
        shift = [0.0]
        eeg = LslOutlet('EEG', 'casque', lambda: self.now + shift[0], uid='a')
        listener = self._listener(eeg)
        for value, moved in ((1.0, 0.0), (2.0, 0.0), (3.0, -900.0)):
            eeg.reset, shift[0] = value > 1, moved
            eeg.send([value])
            listener.turn()
        self.assertEqual([[[1.0], [2.0]], [[3.0]]], [self._kept(rank)['EEG'][1] for rank in (0, 1)])
        self.assertEqual((0, 100.0), (self.relays[0].stopped, self.relays[1].clock()))
        self.relays[0].has_all = False
        self.assertEqual([self.relays[0].path], listener.stop(), 'the first take is waited for too')

    def test_the_end_asked_in_the_middle_of_a_packet_loses_none_of_it(self):
        """LSL has already given the packet away : what an interruption leaves unread is nowhere."""
        import contextlib
        import io
        import signal
        import sys

        from .relay import Stream
        eeg = LslOutlet('EEG', 'casque', lambda: self.now, uid='a')
        self.network.outlets = [eeg]
        eeg.send([1.0], [2.0])
        (self.folder / 'jeton.txt').write_text('abc', encoding='utf-8')
        keep, before = Stream.push, signal.getsignal(signal.SIGINT)

        def push(stream, *values, **when):
            signal.raise_signal(signal.SIGINT)
            keep(stream, *values, **when)

        def relay(server, token, folder, *, proxy='', **kwargs):
            self.relays.append(OfflineRelay(folder, **kwargs))
            return self.relays[-1]
        with mock.patch.dict(sys.modules, {'pylsl': self.network}), mock.patch.object(self.module, 'Relay', relay), \
                mock.patch.object(self.module, 'Progress', lambda *a: lambda *said: False), \
                mock.patch.object(Stream, 'push', push), contextlib.redirect_stdout(io.StringIO()) as shown, \
                mock.patch.object(sys, 'argv', ['relay_lsl.py', 'http://wama', str(self.folder / 'prises'), '--token-file',
                                                str(self.folder / 'jeton.txt')]):
            self.module.main()
        self.assertEqual([[1.0], [2.0]], self._kept()['EEG'][1])
        self.assertIn('WAMA a tout', shown.getvalue())
        self.assertIs(before, signal.getsignal(signal.SIGINT))

    def test_the_first_take_keeps_its_clock_while_it_sends_its_end(self):
        """Met by the review of 2026-12-30 : the last measure was made at the clock of the NEXT take, hours away."""
        shift, wama = [0.0], 9e8

        class Answered(Relay):
            def start(self):
                pass

            def request(relay, path, data, content_type):
                return 200, {'take': 'T', 'size': relay.path.stat().st_size}, wama + self.now
        eeg = LslOutlet('EEG', 'casque', lambda: self.now + shift[0], uid='a')
        self.network.outlets = [eeg]

        def open_relay(computer, clock):
            self.relays.append(Answered('http://wama', 'x', self.folder, name=computer, clock=clock, on_state=self.said.append))
            self.addCleanup(self.relays[-1]._file.close)
            return self.relays[-1]
        listener = self.module.Listener(self.network, open_relay, say=self.said.append)
        listener.look()
        for value, moved in ((1.0, 0.0), (2.0, -900.0)):
            eeg.reset, shift[0] = value > 1, moved
            eeg.send([value])
            listener.turn()
        for relay in self.relays:
            relay._ending.set()
            relay._run()
        self.assertEqual([wama, wama + 900], [live_log.read_log(relay.path).offset()[0] for relay in self.relays])
        self.assertTrue(any('recommencé' in line for line in live_log.read_log(self.relays[0].path).said))

    def test_a_text_that_cannot_be_read_costs_itself_alone_and_the_take_says_it(self):
        marks = LslOutlet('marques', 'casque', lambda: self.now, uid='a', rate=0.0, text=True)
        listener = self._listener(marks, eeg := LslOutlet('EEG', 'casque', lambda: self.now, uid='b'))
        marks.send(['un'], ['début'.encode('latin-1')], ['trois'])
        eeg.send([1.0])
        listener.turn()
        self.assertEqual({'marques': [['un'], ['trois']], 'EEG': [[1.0]]}, {k: v[1] for k, v in self._kept().items()})
        self.assertTrue(any('UTF-8' in line for line in live_log.read_log(self.relays[0].path).said))

    def test_numbers_without_a_rate_are_a_signal_and_lsl_says_how_sure_it_is(self):
        """The type is what `pulse_retime` asks for ; an irregular eye tracker given as events could not reach it."""
        eye = LslOutlet('eye', 'casque', lambda: self.now, uid='a', rate=0.0)
        listener = self._listener(eye)
        eye.inlet.time_correction_ex = lambda timeout: (0.0, self.now, 0.004)
        eye.send([1.0])
        listener.turn()
        self.assertEqual(('timeseries', None), [(s.type, s.rate) for s in live_log.read_log(self.relays[0].path).streams][0])
        self.assertEqual(0.002, self.relays[0].clock.error)

    def test_a_full_disk_still_lets_what_is_kept_be_sent(self):
        eeg = LslOutlet('EEG', 'casque', lambda: self.now, uid='a')
        listener = self._listener(eeg)
        eeg.send([1.0])
        listener.turn()
        eeg.send([2.0])
        with mock.patch.object(self.relays[0], '_write', side_effect=OSError('No space left')):
            self.assertEqual([], listener.stop())
        self.assertTrue(any('No space left' in line for line in self.said), self.said)

    def _listened_by_wama(self, gesture):
        """`--told` from end to end, but for the network : what the page is told at the end, and the journal."""
        eeg, told = LslOutlet('EEG', 'casque', lambda: self.now, uid='a'), []
        self.network.outlets = [eeg]

        def relay(_server, _token, folder, **kwargs):
            self.relays.append(OfflineRelay(Path(folder) / 'log', name=kwargs['name'], software='LSL', clock=kwargs['clock'], on_state=print))
            return self.relays[-1]

        def tell(phase, text='', code='', heard=()):
            told.append((phase, text, code))
            if phase == 'listening':
                self.assertLess(len(told), 20, 'the listening should have ended')
                eeg.send([1.0])                    # the first reading opens the take
                if self.relays:
                    gesture(self.relays[-1])
            return False
        with mock.patch.dict('sys.modules', {'pylsl': self.network}), mock.patch.dict('os.environ', {'WAMA_TOKEN': 'x'}), \
                mock.patch.object(self.module, 'Relay', relay), mock.patch.object(self.module, 'Progress', lambda *a: tell), \
                mock.patch.object(self.module, 'TELL_S', 0), \
                mock.patch('sys.argv', ['relay_lsl', 'http://wama', str(self.folder), '--told']):
            self.module.main()
        return told[-1], self.relays[-1].path

    def test_a_disk_that_fills_while_wama_listens_is_told_with_its_reason(self):
        """Review of 2026-12-31 : the journal, closed again at the end, failed again, and the page was left without a word."""
        def full(relay):
            relay._write = mock.Mock(side_effect=(no_room := OSError(28, 'No space left on device')))
            relay._file.close()
            relay._file, relay.stop = mock.Mock(**{'close.side_effect': no_room}), lambda wait=0: True
        end, path = self._listened_by_wama(full)
        self.assertEqual(('failed', 'disk', True), (end[0], end[2], path.exists()), end)

    def test_a_take_thrown_away_on_the_page_is_an_end_not_a_failure(self):
        def thrown(relay):
            relay.take, relay.failed, relay.stop = 'T', mock.Mock(status=404), lambda wait=0: False
        end, path = self._listened_by_wama(thrown)
        self.assertEqual(('done', True, True), (end[0], 'jetée' in end[1], path.exists()), end)

    def test_a_computer_started_again_whose_stream_has_no_identity_opens_a_take(self):
        eeg = LslOutlet('EEG', 'casque', lambda: self.now, uid='a')
        listener = self._listener(eeg)
        eeg.send([1.0])
        listener.turn()
        eeg.lost = True
        listener.turn()
        back = LslOutlet('EEG', 'casque', lambda: self.now - 990, uid='b')
        self.network.outlets = [back]
        listener.look()
        back.send([2.0])
        listener.turn()
        self.assertEqual([([1000.0], [[1.0]]), ([10.0], [[2.0]])], [self._kept(rank)['EEG'] for rank in (0, 1)])

    def test_a_sender_whose_clock_cannot_be_measured_keeps_its_data(self):
        eeg = LslOutlet('EEG', 'casque', lambda: self.now + 5000, uid='a')
        eeg.answers = False
        listener = self._listener(eeg)
        eeg.send([1.0])
        self.now += 0.03                            # the time the network took
        listener.turn()
        self.assertEqual([6000.0], self._kept()['EEG'][0])
        self.assertAlmostEqual(6000.0, self.relays[0].clock(), places=6)
        self.assertTrue(any('pas répondu' in line for line in self.said), self.said)
        self.assertTrue(any('pas répondu' in line for line in live_log.read_log(self.relays[0].path).said), 'the card tells it too')
        self.assertGreaterEqual(self.relays[0].clock.error, 1, 'a delay of arrival is not a measure')
        eeg.answers, self.now = True, self.now + 6
        listener.turn()
        self.assertTrue(any('a répondu' in line for line in live_log.read_log(self.relays[0].path).said), 'what is no longer true is said')

    def test_only_the_streams_asked_for_are_kept(self):
        eeg, eye = (LslOutlet(name, 'casque', lambda: self.now, uid=name) for name in ('EEG', 'eye'))
        listener = self._listener(eeg, eye, wanted=['eeg'])
        eye.send([1.0])
        self.assertEqual((0, ['EEG'], []), (listener.turn(), self.network.opened, self.relays))


ANNOUNCE = ('<?xml version="1.0"?><info><name>EEG &amp; co</name><type>EEG</type><channel_count>8</channel_count><nominal_srate>500</nominal_srate>'
            '<channel_format>float32</channel_format><uid>u1</uid><hostname>casque</hostname></info>')


class DirectLslTest(Connection, SimpleTestCase):
    """WAMA hears the streams of a computer by its address alone (2026-12-30) : announcements do not cross every network."""

    def setUp(self):
        super().setUp()
        self.module = self._load('relay_lsl')

    def _door(self, answer):
        """A port of this machine that answers `answer` to whoever asks."""
        import socket
        import threading
        door = socket.create_server(('127.0.0.1', 0))
        self.addCleanup(door.close)

        def serve():
            while True:
                try:
                    caller, _ = door.accept()
                except OSError:
                    return
                with caller:
                    self.asked = caller.recv(100)
                    caller.sendall(answer)
        threading.Thread(target=serve, daemon=True).start()
        return door.getsockname()[1]

    def _closed(self):
        import socket
        with socket.create_server(('127.0.0.1', 0)) as door:
            return door.getsockname()[1]

    def test_what_a_computer_broadcasts_is_read_at_its_address(self):
        ports = [self._closed(), self._door(ANNOUNCE.encode()), self._door(b'HTTP/1.1 400 Bad Request'), self._door(ANNOUNCE.encode())]
        found, reason = self.module.announced('127.0.0.1', ports)
        self.assertEqual((1, ''), (len(found), reason), 'under Linux a stream answers at two doors : it is one stream')
        self.assertEqual(b'LSL:fullinfo\r\n', self.asked)
        self.assertEqual({'name': 'EEG & co', 'type': 'EEG', 'computer': 'casque', 'channels': 8, 'rate': 500.0, 'text': False},
                         self.module.facts(found[0]))

    def test_nothing_heard_says_where_to_look(self):
        self.assertEqual(([], 'quiet'), self.module.announced('127.0.0.1', [self._closed()]))
        self.assertEqual(([], 'unknown'), self.module.announced('nom.invalid', [1]))
        with mock.patch.object(self.module, '_announce', return_value=TimeoutError()):
            self.assertEqual(([], 'silent'), self.module.announced('127.0.0.1', [1, 2]))

    def test_a_stream_lost_by_address_is_opened_again_and_keeps_its_place(self):
        """LSL finds a lost stream by its announcements, which do not come here."""
        now = [1000.0]
        network, relays = LslNetwork(lambda: now[0]), []
        network.recovers = False
        first, again = (LslOutlet('EEG', 'casque', lambda: now[0], uid=uid, source='serie') for uid in 'ab')

        def open_relay(computer, clock):
            relays.append(OfflineRelay(self.folder, name=computer, clock=clock))
            self.addCleanup(relays[-1]._file.close)
            return relays[-1]
        listener = self.module.Listener(network, open_relay, say=lambda text: None)
        for outlet in (first, again):
            network.outlets = [outlet]
            listener.look()
            outlet.send([1.0], [2.0])
            self.assertEqual(2, listener.turn())
            self.assertEqual([{'name': 'EEG', 'computer': 'casque', 'count': 2}], listener.heard())
        self.assertEqual(['a', 'b'], network.opened)
        self.assertEqual([4], [len(s.times) for s in live_log.read_log(relays[0].path).streams])

    def test_only_another_computer_of_the_network_is_asked(self):
        from . import lsl_direct
        for address in ('127.0.0.1', 'localhost', '0.0.0.0', '224.0.0.183', '169.254.169.254', '', 'a b', 'http://10.0.0.1'):
            with self.subTest(address=address), mock.patch.object(lsl_direct.relay_lsl, 'announced') as asked, \
                    self.assertRaises(lsl_direct.Unreachable):
                lsl_direct.streams_at(address)
            asked.assert_not_called()
        self.assertEqual('192.168.1.20', lsl_direct.checked(' 192.168.1.20 '))

    def test_the_address_that_was_checked_is_the_one_asked(self):
        """A name asked again may answer another address, one that would have been turned away."""
        from . import lsl_direct
        with mock.patch.object(lsl_direct.socket, 'gethostbyname', side_effect=['10.0.0.5', '127.0.0.1']), \
                mock.patch.object(lsl_direct.relay_lsl, 'announced', return_value=([ANNOUNCE], '')) as asked:
            self.assertEqual('10.0.0.5', lsl_direct.streams_at('salle-2')['address'])
        asked.assert_called_once_with('10.0.0.5')

    def test_each_reason_says_what_to_do(self):
        from . import lsl_direct
        for reason in ('unknown', 'quiet', 'silent'):
            with mock.patch.object(lsl_direct.relay_lsl, 'announced', return_value=([], reason)):
                self.assertEqual(lsl_direct.REASONS[reason], lsl_direct.streams_at('192.168.1.20')['reason'])


class ListenHereTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user('listener', password='x')

    def setUp(self):
        from . import lsl_direct
        self.lsl_direct = lsl_direct
        self.started = self._patch(lsl_direct.subprocess, 'Popen')
        self._patch(lsl_direct.importlib.util, 'find_spec')

    def _patch(self, *what, **how):
        patched = mock.patch.object(*what, **how)
        self.addCleanup(patched.stop)
        return patched.start()

    def _listen(self, address='192.168.1.20', streams=('EEG', 'markers')):
        answer = self.lsl_direct.listen(self.user, address, streams, server='http://wama')
        self.addCleanup(shutil.rmtree, self.started.call_args.kwargs['cwd'], True)
        return answer

    def test_the_program_of_a_computer_is_started_beside_the_server_with_its_own_key(self):
        from wama.common.services import sending_computers
        found = self._listen()
        command, how = self.started.call_args.args[0], self.started.call_args.kwargs
        self.assertEqual(['http://wama', how['cwd'], '--told', '--address', '192.168.1.20', '--streams', 'EEG', 'markers'], command[2:])
        self.assertTrue(how['start_new_session'], 'it outlives a restart of the web server')
        self.assertNotIn(how['env']['WAMA_TOKEN'], command, 'a key on a command line is read by every account of the machine')
        self.assertEqual(found['id'], sending_computers.bearer_of(how['env']['WAMA_TOKEN']).pk)
        self.assertTrue(found['here'])

    def test_what_cannot_begin_is_refused_before_a_key_is_made(self):
        for streams in ((), ('--list',)):
            with self.subTest(streams=streams), self.assertRaises(self.lsl_direct.Unreachable):
                self._listen(streams=streams)
        with mock.patch.object(self.lsl_direct.importlib.util, 'find_spec', return_value=None), \
                self.assertRaisesMessage(self.lsl_direct.Unreachable, 'install_library pylsl'):
            self._listen()
        self.assertEqual(0, self.user.sending_computers.count())
        self.started.assert_not_called()

    def test_an_ended_listening_leaves_the_list_when_another_begins(self):
        from wama.common.services import sending_computers
        first = self._listen()
        sending_computers.note(self.user.sending_computers.get(pk=first['id']), {'phase': 'done'})
        second = self._listen()
        self.assertEqual([second['id']], [c['id'] for c in sending_computers.computers_of(self.user)])

    def test_the_page_searches_then_listens(self):
        address = reverse('wama_data:lsl')
        self.assertEqual(403, self.client.post(address).status_code)
        self.client.force_login(self.user)
        with mock.patch.object(self.lsl_direct.relay_lsl, 'announced', return_value=([ANNOUNCE], '')):
            heard = self.client.post(address, {'address': '192.168.1.20'}, content_type='application/json').json()
        self.assertEqual(['EEG & co'], [s['name'] for s in heard['streams']])
        begun = self.client.post(address, {'address': '192.168.1.20', 'streams': ['EEG & co']}, content_type='application/json')
        self.addCleanup(shutil.rmtree, self.started.call_args.kwargs['cwd'], True)
        self.assertTrue(begun.json()['computer']['here'])
        refused = self.client.post(address, {'address': 'localhost'}, content_type='application/json')
        self.assertEqual((400, True), (refused.status_code, bool(refused.json().get('error'))))

    def test_the_assistant_searches_listens_follows_stops_and_withdraws(self):
        from . import assistant_tools as tools
        with mock.patch.object(self.lsl_direct.relay_lsl, 'announced', return_value=([ANNOUNCE], '')):
            self.assertEqual(['EEG & co'], [s['name'] for s in tools.find_lsl_streams(self.user, '192.168.1.20')['streams']])
        begun = tools.listen_to_lsl(self.user, '192.168.1.20', 'EEG & co')['computer']
        self.addCleanup(shutil.rmtree, self.started.call_args.kwargs['cwd'], True)
        self.assertEqual([begun], tools.list_acquisition_computers(self.user)['computers'])
        self.assertEqual({'stopping': True}, tools.stop_acquisition(self.user, begun['id']))
        self.assertEqual({'revoked': True}, tools.stop_acquisition(self.user, begun['id'], revoke=True))
        for answer in (tools.stop_acquisition(self.user, begun['id']), tools.stop_acquisition(self.user, begun['id'], revoke=True),
                       tools.find_lsl_streams(self.user, 'localhost'), tools.find_lsl_streams(None, '192.168.1.20'),
                       tools.listen_to_lsl(None, '192.168.1.20', ['EEG']), tools.list_acquisition_computers(None)):
            self.assertIn('error', answer)


class RtmapsTest(Connection, SimpleTestCase):
    """Le pont Python de RTMaps 4 en double : les noms et l'ordre d'appel de `base_component` et `command_dispatcher`."""

    def setUp(self):
        super().setUp()
        from types import ModuleType
        self.now, self.console, self.asked = 7.0, [], []
        core, kinds, policy, base, package = (ModuleType(n) for n in ('rtmaps.core', 'rtmaps.types', 'rtmaps.reading_policy',
                                                                      'rtmaps.base_component', 'rtmaps'))
        core.current_time = lambda: self.asked.append(1) or int(self.now * 1e6)
        core.report_warning = self.console.append
        kinds.ANY, kinds.FILE, kinds.PATH, policy.REACTIVE = 0, 5, 6, 1
        package.core, package.types, package.reading_policy = core, kinds, policy

        class BaseComponent:
            def __init__(self):
                self.inputs, self.properties, self.input_that_answered = {}, {}, None

            def add_property(self, name, value, subtype=0, flag=0):
                self.properties.setdefault(name, value)

            def get_property(self, name):
                return self.properties[name]

            def add_input(self, name, type, typename=''):
                self.inputs[name] = SimpleNamespace(ioelt=None)

            def force_reading_policy(self, type, param=-1):
                self.policy = type
        base.BaseComponent = BaseComponent
        self.module = self._load('relay_rtmaps', **{'rtmaps': package, 'rtmaps.core': core, 'rtmaps.types': kinds,
                                                    'rtmaps.reading_policy': policy, 'rtmaps.base_component': base})
        self.relays = []

    def _component(self, streams, **has):
        (self.folder / 'jeton.txt').write_text('\ufeffabc\n', encoding='utf-8')

        def relay(server, token, folder, **kwargs):
            self.assertEqual(('http://wama', 'abc'), (server, token))
            self.relays.append(OfflineRelay(folder, **has, **kwargs))
            self.addCleanup(self.relays[-1]._file.close)
            return self.relays[-1]
        patched = mock.patch.object(self.module, 'Relay', relay)
        patched.start()
        self.addCleanup(patched.stop)
        component = self.module.rtmaps_python()
        component.properties = {'wama_streams': streams, 'wama_address': 'http://wama', 'wama_folder': str(self.folder / 'prises'),
                                'wama_token_file': str(self.folder / 'jeton.txt')}
        component.Dynamic()
        component.Birth()
        return component

    def _give(self, component, rank, data, ts):
        component.inputs[component.ports[rank][0]].ioelt = SimpleNamespace(data=data, ts=ts)
        component.input_that_answered = rank
        component.Core()

    def test_the_streams_named_in_the_settings_are_the_inputs(self):
        self.assertEqual([('in_vitesse_v_hicule', 'vitesse véhicule', 'km/h'), ('in_volant', 'volant', ''), ('in_volant_2', 'volant', '°'),
                          ('in_flux', 'é', '')], self.module.declared(' vitesse véhicule (km/h), volant,, volant (°) ,é'))

    def test_what_the_diagram_gives_is_kept_at_the_time_of_the_diagram(self):
        import numpy as np
        component = self._component('vitesse (km/h), gps, marqueur, image')
        self._give(component, 0, 12, 1_500_000)
        self._give(component, 1, np.array([48.1, 2.3], dtype='float32'), 1_600_000)
        self._give(component, 2, 'début', 1_700_000)
        for _ in range(2):
            self._give(component, 3, object(), 1_800_000)
        self._give(component, 1, np.array([1.0, 2.0, 3.0]), 1_900_000)
        component.input_that_answered = None
        component.Core()
        found = {s.name: s for s in live_log.read_log(self.relays[0].path).streams}
        self.assertEqual(([1.5], [[12]], {'value': 'km/h'}), (list(found['vitesse'].times), found['vitesse'].values(0, 9), found['vitesse'].units))
        self.assertEqual((['value_1', 'value_2'], ['value_1', 'value_2', 'value_3'], 'events'),
                         (found['gps'].columns, found['gps (3 valeurs)'].columns, found['marqueur'].type))
        self.assertEqual(4, len(found))
        self.assertEqual(1, len(self.console), 'an image is told once')
        component.Death()
        self.assertLess(self.relays[0].stopped, 5, 'RTMaps ends a component after 5 s')
        self.assertEqual(1, len(self.console), 'WAMA has all : nothing to say')

    def test_a_structure_is_told_and_an_empty_vector_does_not_refuse_the_stream(self):
        import numpy as np
        component = self._component('structure, objets')
        self._give(component, 0, memoryview(b'abcdef'), 1_000_000)
        for ts in (1_000_000, 1_500_000):
            self._give(component, 1, np.array([]), ts)
        self._give(component, 1, np.array([4.0]), 2_000_000)
        read = live_log.read_log(self.relays[0].path)
        self.assertEqual([('objets', [[4.0]])], [(s.name, s.values(0, 9)) for s in read.streams])
        self.assertEqual(1, len(self.console))
        self.assertTrue(any('structure' in line for line in read.said), 'the card tells it too')
        self.assertEqual(1, len([line for line in read.said if 'vecteur vide' in line]))

    def test_a_take_that_still_sends_never_reads_the_time_of_the_next_diagram(self):
        component = self._component('vitesse')
        clock = component.relay.clock
        with mock.patch.object(self.module.time, 'perf_counter', return_value=50.0) as here:
            self._give(component, 0, 1, 7_000_000)
            component.Death()
            here.return_value, self.now = 53.0, 0.5
            self.assertAlmostEqual(10.0, clock(), places=6)
        self.assertEqual(1, len(self.asked))

    def test_the_time_of_the_diagram_is_not_asked_for_each_sample(self):
        """Two questions at once may get the same number in the bridge, and one of them would never be answered."""
        component = self._component('vitesse')
        with mock.patch.object(self.module.time, 'perf_counter', return_value=50.0) as here:
            for i in range(200):
                self._give(component, 0, i, 7_000_000 + i)
            self.assertEqual(1, len(self.asked))
            here.return_value, self.now = 50.4, 99.0
            self.assertAlmostEqual(7.4, component.relay.clock(), places=6)
            here.return_value, self.now = 51.5, 8.5
            self.assertAlmostEqual(8.5, component.relay.clock(), places=6)
        self.assertEqual(2, len(self.asked))

    def test_the_time_the_question_took_is_in_the_error(self):
        clock = self.module.DiagramClock()
        with mock.patch.object(self.module.time, 'perf_counter', side_effect=[50.0, 50.02]):
            clock()
        self.assertAlmostEqual(0.01, clock.error, places=6)

    def test_a_missing_setting_is_said_at_the_start_and_an_incomplete_end_too(self):
        component = self.module.rtmaps_python()
        component.Dynamic()
        with self.assertRaisesRegex(ValueError, 'wama_token_file'):
            component.Birth()
        component.Death()
        component = self._component('vitesse', has_all=False)
        component.Death()
        self.assertIn(str(self.relays[0].path), self.console[-1])


class ClockTest(Workspace, SimpleTestCase):
    """Un poste dont l'horloge n'a ni l'heure ni le pas de celle de WAMA : 1 ms de trop par seconde, 10 minutes."""

    BEGAN, OWN = 1_800_000_000.0, 5000.0

    def _here(self, there):
        return self.BEGAN + (there - self.OWN) / 1.001

    def _bent(self, there):
        """The same clock, whose pace changes after four minutes."""
        return self._here(min(there, self.OWN + 240)) + max(0.0, there - self.OWN - 240)

    def _computer(self, name, here, own=None, measured=range(0, 601, 10), error=0.001):
        own = self.OWN if own is None else own
        clock = [{'clock': [own + s, here(own + s) + (0.0002 if s % 20 else -0.0002),
                            error / 2 if s == 300 else error]} for s in measured]       # the surest one, far from the start
        samples = [[0, i, own + 1 + i, [float(i)]] for i in range(600)]
        return {'path': str(self._log(f'{name}.wlive', SPEED, *clock, *samples)), 'rel': f'users/1/{name}.wlive', 'name': name,
                'began': None, 'data': True}

    def _take(self, *others, here=None, measured=range(0, 601, 10), beside=False):
        """`beside` : a second computer, first on the card, whose clock keeps the pace of WAMA."""
        first = [self._computer('conduite', lambda there: self.BEGAN + there - 9000.0, own=9000.0)] if beside else []
        said, target = [], self.folder / 'essai.wdat'
        write_take([*first, self._computer('simulateur', here or self._here, measured=measured), *others], target, said.append)
        return target, said

    def _video(self, name, began):
        return {'path': str(self.folder / name), 'rel': f'users/1/{name}', 'name': name, 'began': began, 'data': False}

    def _apart(self, target, here, stream='speed'):
        """The greatest distance to the truth : as written, then once `pulse_retime` has read the clock stream."""
        from .frames import frame_from_referential
        from .functions.temporal.pulses import pulse_retime
        found, origin = load(target), float(probe(target).attributes['take_origin'])
        frame = frame_from_referential(found, stream)
        truth = [here(self.OWN + 1 + i) - origin for i in range(600)]
        again = pulse_retime(frame, frame_from_referential(found, 'Horloge simulateur'))
        return [max(abs(a - b) for a, b in zip(f.df['time'], truth)) for f in (frame, again)]

    def test_the_times_of_the_source_are_never_touched(self):
        """Fabien, 2026-12-30 : « Il n'y a pas à modifier les timestamps d'entrée, sinon, on perd complètement la synchro ». One
        computer dated everything : that its clock is not that of WAMA changes nothing, a film of the page beside it neither."""
        own = [self.OWN + 1 + i for i in range(600)]
        for others in ((), (self._video('face.webm', self.BEGAN + 400),)):
            for here in (self._here, self._bent):
                with self.subTest(film=bool(others), here=here.__name__):
                    target, said = self._take(*others, here=here)
                    kept = load(target)
                    self.assertEqual(own, list(kept.get('speed')._times))
                    self.assertNotIn('source_time', kept.get('speed').rows(0, 1)[0])
                    self.assertEqual(1, len(said), said)       # the report : there is nothing to remark
        alone = load(self.folder / 'simulateur.wlive')         # the copy of the computer, opened by itself
        self.assertEqual((own, 0.0, 599.0), (list(alone.get('speed')._times), *alone.span()))

    def test_a_film_is_placed_on_the_clock_of_the_data(self):
        """Begun 400 s after the take by the time of WAMA, 0.4 s later by a computer that runs too fast : it sits beside what
        was measured at that moment, and the data did not move to meet it."""
        target, _said = self._take(self._video('face.webm', self.BEGAN + 400))
        found, film = load(target), probe(target).media[0]['offset']
        self.assertAlmostEqual(self.OWN + 400 * 1.001, film - found.offset('speed'), delta=0.002)

    def test_two_computers_whose_clocks_part_are_brought_to_the_first(self):
        """The only case where the sources did not date by one clock. Asking again in the Studio must not correct twice."""
        target, said = self._take(beside=True)
        found = load(target)
        self.assertEqual([9001.0 + i for i in range(600)], list(found.get('speed')._times), 'the first is the reference')
        written, again = self._apart(target, self._here, 'speed (simulateur)')
        self.assertLess(written, 0.001)
        self.assertLess(again, 0.001)
        self.assertEqual([self.OWN + 1 + i for i in range(600)],
                         [row['source_time'] for row in found.get('speed (simulateur)').rows(0, 600)])
        self.assertTrue(any('ramenées à « conduite »' in line for line in said), said)
        clock = json.loads(probe(target).attributes['clock:simulateur'])
        self.assertTrue(clock['corrected'] and len(clock['line']) == 2, clock)
        self.assertIn('ramenées', probe(target).attributes['take_remarks'])

    def test_two_computers_already_in_step_are_left_alone(self):
        """Set to one time by the network, they part from WAMA together : nothing between them to correct."""
        target, said = self._take(self._computer('casque', lambda there: self._here(there - 2000.0), own=self.OWN + 2000.0))
        found = load(target)
        self.assertEqual([self.OWN + 2001 + i for i in range(600)], list(found.get('speed (casque)')._times))
        self.assertEqual(1, len(said), said)
        gap = found.offset('speed (casque)') + self.OWN + 2001 - found.offset('speed') - self.OWN - 1
        self.assertAlmostEqual(0.0, gap, delta=0.001)

    def test_what_the_reference_does_not_know_of_its_clock_is_not_a_drift_of_the_others(self):
        """Review of 2026-12-30 : a reference on a slow network, measured to 20 ms ; the other, in step with it, was « brought » by its noise."""
        def noisy(there):
            return self._here(there) + 0.018 * (1 - (there - self.OWN) / 300)
        slow, sure = self._computer('lent', noisy, error=0.02), self._computer('casque', self._here)
        said, target = [], self.folder / 'bruit.wdat'
        write_take([slow, sure], target, said.append)
        self.assertEqual([self.OWN + 1 + i for i in range(600)], list(load(target).get('speed (casque)')._times))
        self.assertEqual((2, True), (len(said), "n'est connue qu'à 20 ms près. Ses instants sont laissés" in said[0]), said)

    def test_a_computer_that_sent_nothing_is_never_the_reference(self):
        empty = {**self._video('vide', None), 'path': str(self._log('vide.wlive', SPEED, *(
            {'clock': [s, self.BEGAN + s, 0.001]} for s in range(0, 601, 10)))), 'data': True}
        target = self.folder / 'premier-vide.wdat'
        write_take([empty, self._computer('simulateur', self._here)], target, lambda text: None)
        self.assertEqual([self.OWN + 1 + i for i in range(600)], list(load(target).get('speed')._times))

    def test_without_one_steady_clock_each_is_compared_to_the_time_of_wama_and_said_so(self):
        _target, said = self._take(self._computer('casque', self._bent), here=self._bent)
        told = [line for line in said if 'irrégulière' in line]
        self.assertEqual((2, True), (len(told), all('« WAMA »' in line for line in told)), said)

    def test_a_clock_put_right_is_never_the_reference(self):
        target, _said = self._take(self._computer('casque', self._here),
                                   here=lambda there: self.BEGAN + there - self.OWN - 60 * (there > self.OWN + 300))
        self.assertEqual('casque', json.loads(probe(target).attributes['clock:casque'])['reference'])

    def test_an_unsteady_drift_is_left_as_measured_for_the_common_function(self):
        """The two columns of the clock stream ARE the matches `pulse_retime` reads : nothing to prepare."""
        target, said = self._take(here=self._bent, beside=True)
        written, corrected = self._apart(target, self._bent, 'speed (simulateur)')
        self.assertGreater(written, 0.1)
        self.assertLess(corrected, 0.001)
        self.assertEqual([self.OWN + 1 + i for i in range(600)], list(load(target).get('speed (simulateur)')._times))
        self.assertTrue(any('irrégulière' in line for line in said), said)

    def test_a_clock_put_right_while_the_network_was_down_is_never_taken_for_a_drift(self):
        """Met by the second review of 2026-12-30 : the measures of both ends lie on the line, and 0.1 s was wrongly "corrected"."""
        target, said = self._take(here=lambda there: self.BEGAN + there - self.OWN - 0.1 * (there > self.OWN + 100),
                                  measured=[*range(0, 61, 10), *range(3600, 3661, 10)], beside=True)
        self.assertEqual(self.OWN + 1, load(target).get('speed (simulateur)')._times[0])
        self.assertTrue(any("écartée jusqu'à 100 ms" in line and 'tels quels' in line for line in said), said)
        _target, said = self._take(measured=[*range(0, 201, 10), *range(400, 601, 10)], beside=True)
        self.assertTrue(any('ramenées' in line for line in said), 'a shorter silence hides nothing the measures would not show')
        self.assertTrue(any('injoignable pendant 3 min' in line for line in said), said)

    def test_a_clock_that_goes_away_and_comes_back_is_said(self):
        _target, said = self._take(here=lambda there: self.BEGAN + there - self.OWN, beside=True)
        self.assertEqual(1, len(said), 'a clock that keeps its pace : nothing but the report')
        _target, said = self._take(here=lambda there: self.BEGAN + there - self.OWN + 0.4 * (200 < there - self.OWN < 400), beside=True)
        self.assertTrue(any("écartée jusqu'à 400 ms" in line for line in said), said)

    def test_too_few_measures_never_correct_anything(self):
        target, said = self._take(measured=(0, 300, 600), beside=True)
        self.assertEqual(self.OWN + 1, load(target).get('speed (simulateur)')._times[0])
        self.assertTrue(any('trop peu mesurée' in line for line in said), said)

    def test_what_lies_far_outside_the_measures_is_said(self):
        _target, said = self._take(measured=range(0, 301, 10), beside=True)
        self.assertTrue(any('hors des mesures' in line for line in said), said)

    def test_a_video_is_linked_where_it_began_on_the_same_axis(self):
        """The distance between two films is read on the clock of the data (0.1 % fast here), not on that of WAMA."""
        target, said = self._take(self._video('face.webm', self.BEGAN - 2.5), self._video('dos.webm', self.BEGAN + 4))
        media = {m['description']: m for m in probe(target).media}
        self.assertEqual(('users/1/face.webm', 0.0), (media['face.webm']['file'], media['face.webm']['offset']))
        self.assertAlmostEqual(6.5 * 1.001, media['dos.webm']['offset'], places=4)
        first = load(target)
        self.assertAlmostEqual(3.5, first.offset('speed') + first.get('speed')._times[0], delta=0.7)
        self.assertFalse(any('inconnu' in line for line in said), said)

    def test_a_start_nobody_knows_is_said(self):
        target, said = self._take(self._video('ailleurs.mp4', None))
        self.assertEqual(0.0, probe(target).media[0]['offset'])
        self.assertTrue(any('ailleurs.mp4' in line and 'inconnu' in line for line in said), said)

    def test_a_base_made_from_a_take_keeps_its_place_beside_another_source(self):
        """Assembled again with a video found later : same axis, same distances."""
        target, _said = self._take()
        again = self.folder / 'encore.wdat'
        write_take([{**self._video('essai.wdat', None), 'path': str(target), 'data': True},
                    self._video('tard.webm', self.BEGAN + 100)], again, lambda text: None)
        first, second = load(target), load(again)
        self.assertAlmostEqual(first.offset('speed'), second.offset('speed'), places=3)
        self.assertAlmostEqual(100, probe(again).media[0]['offset'], delta=1)
        said, base = [], {**self._video('essai.wdat', None), 'path': str(target), 'data': True}
        write_take([base, self._computer('casque', self._here)], self.folder / 'deux.wdat', said.append)
        self.assertTrue(any('placé par son départ' in line for line in said), said)

    def test_a_base_from_elsewhere_enters_a_take_with_all_it_holds(self):
        from .containers import Context, write
        from .core.temporal import Signal, SignalMeta, TemporalReferential
        held = TemporalReferential('x')
        held.add(Signal(SignalMeta(name='speed'), [70.0, 71.0], rows=lambda i, j: [{'value': 1.0}] * (j - i)))
        table = {'name': 'questionnaire', 'data_type': '', 'columns': ['age'], 'rows': [[31]], 'units': {}}
        write(held, self.folder / 'autre.wdat', context=Context(attributes={'participant': 'P7'}, tables=[table]))
        source = {**self._video('autre.wdat', None), 'name': 'autre', 'data': True}
        target, said = self._take(source, {**source})
        from .sources.wdat import WdatReader
        self.assertEqual('P7', probe(target).attributes['participant'])
        self.assertEqual({'questionnaire', 'questionnaire (autre 2)'}, set(WdatReader().tables(target)))
        found = load(target)
        self.assertEqual({'speed', 'speed (autre)', 'speed (autre 2)', 'Horloge simulateur'}, set(found.names))
        self.assertEqual(0, found.offset('speed (autre)') + found.get('speed (autre)')._times[0], 'placed with the others')
        self.assertTrue(any('autre' in line and 'inconnu' in line for line in said), said)

    def test_a_stream_of_another_clock_stays_beside_the_others(self):
        path = self._log('b.wlive', SPEED, {'stream': {'name': 'eye', 'columns': ['x']}}, {'clock': [self.BEGAN, self.BEGAN, 0.001]},
                         [0, 1, self.BEGAN + 2, [1.0]], [1, 1, 5321.0, [1.0]], [1, 2, 5322.0, [2.0]])
        path.write_bytes(path.read_bytes() + b'{"stream": brok}\n' + live_log.line([2, 1, self.BEGAN + 3, [7.0]]))
        said, target = [], self.folder / 'deux.wdat'
        write_take([{'path': str(path), 'rel': 'b', 'name': 'poste', 'began': None, 'data': True}], target, said.append)
        found = load(target)
        eye = found.get('eye')
        self.assertEqual([5321.0, 5322.0], list(eye._times))
        self.assertAlmostEqual(0, found.offset('eye') + eye._times[0], places=3)
        self.assertTrue(any('eye' in line and 'vérifier' in line for line in said), said)
        self.assertTrue(any('valeurs' in line for line in said), said)

    def test_what_a_base_computed_still_finds_its_table_under_a_new_name(self):
        from .containers import Context, write
        from .core.temporal import Signal, SignalMeta, TemporalReferential
        held = TemporalReferential('x')
        for name in ('speed', 'smooth'):
            held.add(Signal(SignalMeta(name=name), [70.0, 71.0], rows=lambda i, j: [{'value': 1.0}] * (j - i)))
        manifest = {'manifest_kind': 'dataset', 'key': 'exp', 'version': '1'}
        write(held, self.folder / 'autre.wdat', context=Context(manifests=[manifest], attributes={
            'work.base.smooth': json.dumps({'base': 'speed'}), 'work.fingerprint.speed': 'F'}))
        other = TemporalReferential('y')
        other.add(Signal(SignalMeta(name='z'), [1.0], rows=lambda i, j: [{'value': 1.0}] * (j - i)))
        write(other, self.folder / 'encore.wdat', context=Context(manifests=[{**manifest, 'version': '2'}]))
        target, said = self._take({**self._video('autre.wdat', None), 'name': 'autre', 'data': True},
                                  {**self._video('encore.wdat', None), 'name': 'encore', 'data': True})
        kept = probe(target).attributes
        self.assertEqual('speed (autre)', json.loads(kept['work.base.smooth'])['base'])
        self.assertEqual('F', kept['work.fingerprint.speed (autre)'])
        self.assertTrue(any('manifeste' in line for line in said), said)

    def test_a_computer_started_again_and_again_makes_one_base(self):
        def again(rank):
            path = self._log(f'{rank}.wlive', SPEED, {'clock': [0.0, self.BEGAN + rank, 0.001]}, [0, 1, 1.0, [float(rank)]])
            return {'path': str(path), 'rel': f'{rank}', 'name': 'simulateur', 'began': None, 'data': True}
        target, _said = self._take(*[again(rank) for rank in (1, 2, 3)])
        self.assertEqual(8, len(load(target).names))
        self.assertEqual(4, len([k for k in probe(target).attributes if k.startswith('clock:')]))

    def test_samples_of_another_clock_never_move_the_others(self):
        path = self._log('b.wlive', SPEED, {'clock': [self.BEGAN, self.BEGAN, 0.001]}, [0, 1, 5321.0, [1.0]])
        target, said = self._take({'path': str(path), 'rel': 'b', 'name': 'casque', 'began': None, 'data': True},
                                  self._video('face.webm', self.BEGAN + 4))
        self.assertAlmostEqual(3, probe(target).media[0]['offset'], delta=0.1)
        self.assertNotIn('Horloge casque', load(target).names)
        self.assertTrue(any('casque' in line and 'clock' in line for line in said), said)

    def test_two_computers_may_name_a_stream_alike(self):
        path = self._log('b.wlive', SPEED, {'clock': [0.0, self.BEGAN, 0.001]}, [0, 1, 1.0, [1.0]])
        target, _said = self._take({'path': str(path), 'rel': 'b', 'name': 'casque', 'began': None, 'data': True})
        self.assertEqual({'speed', 'speed (casque)', 'Horloge simulateur', 'Horloge casque'}, set(load(target).names))

    def test_a_source_without_a_sample_is_named_and_the_others_are_kept(self):
        empty = {'path': str(self._log('vide.wlive', SPEED)), 'rel': 'v', 'name': 'vide', 'began': None, 'data': True}
        _target, said = self._take(empty)
        self.assertTrue(any('vide' in line and 'aucune donnée' in line for line in said), said)
        with self.assertRaisesRegex(ValueError, 'aucune donnée'):
            write_take([empty], self.folder / 'rien.wdat', said.append)

    def test_measures_closer_than_their_error_never_go_backwards(self):
        from .take_assembly import _going_forward
        kept = _going_forward([(0, 100.0, .001), (1, 101.0, .02), (1.001, 100.99, .001), (2, 102.0, .001),
                               (2.001, 101.95, .05), (3, 103.0, .001)])
        self.assertEqual([0, 1.001, 2, 3], [m[0] for m in kept])


class CardOfATakeTest(Workspace, SimpleTestCase):

    def test_the_card_of_a_take_with_data_gives_one_base_and_leaves_its_videos_in_place(self):
        """The step of the substrate, handed what a card holds : this world registered itself at start."""
        from wama.common.services import assembly_process as assembly
        token = self.folder / 'takes' / '20261229-101500-0123abcd'
        token.mkdir(parents=True)
        data = self._log('x.wlive', SPEED, {'clock': [0.0, 1_800_000_000.0, 0.001]}, {'said': 'un doute du poste'}, [0, 1, 1.0, [1.0]])
        data = data.rename(token / '01_simulateur.wlive')
        video = token / '02-1800000003000_vue-de-face.webm'
        video.write_bytes(b'video')
        files = [('work_file', SimpleNamespace(name=f'users/1/temp/takes/{token.name}/{p.name}', path=str(p))) for p in (data, video)]
        item = SimpleNamespace(name='Essai 3', _meta=SimpleNamespace(concrete_fields=[SimpleNamespace(name='name')]))
        ctx = SimpleNamespace(console=lambda text: None,
                              output_place=lambda ext, *, source_name: (f'out/{source_name}', str(self.folder / f'made.{ext}')))
        with mock.patch('wama.common.utils.port_fields.card_inputs', return_value=files), \
                mock.patch('wama.common.utils.media_probe.stream_layout', return_value=[('v:0', 'vp8', '160', '120')]):
            made = assembly.assembly_step('output_file')(item, ctx)
        self.assertTrue(made['output_ref'].endswith('.wdat') and 'Essai' in made['output_ref'], made)
        self.assertEqual(['1 remarque'], [notice['label'] for notice in made['notices']])
        self.assertIn('un doute du poste', made['notices'][0]['title'])
        media = probe(self.folder / 'made.wdat').media
        self.assertEqual([(files[1][1].name, 'vue de face', 2.0)], [(m['file'], m['description'], m['offset']) for m in media])
        self.assertEqual(b'video', video.read_bytes())
