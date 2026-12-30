"""Une PRISE en direct, écrite par paquets pendant qu'elle a lieu (`services/live_takes.py`, `wama-live-take.js`,
2026-12-28) : rien ne se perd quand le réseau tombe, rien ne se double quand un paquet revient, personne n'écrit
chez un autre, et ce qui arrive se désigne sur le port d'une card.
"""
import json
import subprocess
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from wama.common.services import live_takes, sending_computers

STATIC_JS = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'


class SendingComputerTest(TestCase):
    """The key left on an acquisition computer (2026-12-30) only sends takes ; what the computer says guides the person."""

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user('sender', password='x')
        cls.computer, cls.key = sending_computers.issue(cls.user, 'Salle 2', 'lsl')

    def setUp(self):
        self.addCleanup(lambda: [live_takes.discard_take(self.user, t['take']) for t in live_takes.takes_of(self.user)])

    def _post(self, name, body, args=(), query='', key=None, kind='application/json'):
        return self.client.post(reverse(f'api_v1:{name}', args=args) + query, body, content_type=kind,
                                headers={'Authorization': f'Token {key or self.key}'})

    def _tell(self, **said):
        return self._post('api_v1_take_progress', json.dumps(said))

    def _seen(self):
        return sending_computers.computers_of(self.user)[0]

    def test_the_key_sends_a_whole_take(self):
        source = {'sources': [{'kind': 'camera', 'label': 'Vue', 'extension': '.webm'}]}
        take = self._post('api_v1_takes', json.dumps(source)).json()['take']
        big = b'x' * (3 * 1024 * 1024)              # more than `DATA_UPLOAD_MAX_MEMORY_SIZE`
        self.assertEqual({'size': len(big)}, self._post('api_v1_take_packet', big, [take, 1], '?offset=0', kind='application/octet-stream').json())
        self.assertEqual(200, self._post('api_v1_take_finish', '{}', [take]).status_code)
        self.assertEqual([take], [t['take'] for t in live_takes.takes_of(self.user)])

    def test_a_computer_that_only_sends_is_followed_by_what_it_sends(self):
        """RTMaps and a program of one's own never say a step : they stayed « Pas encore lancé » while their data came in."""
        def packet(offset):
            self._post('api_v1_take_packet', b'x', [take, 1], f'?offset={offset}', kind='application/octet-stream')
            return self._seen()['label'], self._seen()['silent']
        self.assertEqual('waiting', self._seen()['phase'])
        asked = json.dumps({'sources': [{'kind': 'data', 'label': 'x', 'extension': '.wlive'}]})
        take = self._post('api_v1_takes', asked).json()['take']
        self.assertEqual(('Écoute', False), packet(0))
        self._post('api_v1_take_finish', '{"partial": true}', [take])
        self.assertFalse(self._seen()['over'], 'the rest is still to come')
        self._post('api_v1_take_finish', '{}', [take])
        self.assertTrue(self._seen()['over'])
        self._tell(phase='sending', streams=[{'name': 'EEG', 'count': 3}])
        take = self._post('api_v1_takes', asked).json()['take']
        packet(0)
        self.assertEqual(3, self._seen()['streams'][0]['count'], 'one that says its steps keeps its own')

    def test_every_other_route_of_the_api_turns_the_key_away(self):
        """On the routes themselves : one added tomorrow is checked too."""
        from wama.api.v1.urls import urlpatterns
        sending = {'api_v1_takes', 'api_v1_take_packet', 'api_v1_take_finish', 'api_v1_take_progress'}
        values = {'take': '20261230-101010-abcdef', 'rank': 1}
        checked = 0
        for pattern in urlpatterns:
            if not pattern.name or pattern.name in sending or pattern.name == 'api_v1_token':
                continue
            wanted = {n: values.get(n, 1 if type(c).__name__ == 'IntConverter' else 'x') for n, c in pattern.pattern.converters.items()}
            for method in ('get', 'post'):
                with self.subTest(route=pattern.name, method=method):
                    answer = getattr(self.client, method)(reverse(f'api_v1:{pattern.name}', kwargs=wanted), headers={'Authorization': f'Token {self.key}'})
                    self.assertIn(answer.status_code, (302, 401, 403, 405))
            checked += 1
        self.assertGreater(checked, 5)
        reading = self.client.get(reverse('api_v1:api_v1_takes'), headers={'Authorization': f'Token {self.key}'})
        self.assertIn(reading.status_code, (401, 403), 'the takes of the account are not read either')
        page = self.client.get(reverse('common:api_takes'), headers={'Authorization': f'Token {self.key}'})
        self.assertEqual(403, page.status_code)

    def test_a_removed_computer_sends_no_more_and_another_account_cannot_remove_it(self):
        other = get_user_model().objects.create_user('sender_other', password='x')
        forget = reverse('common:api_sending_computer_forget', args=[self.computer.pk])
        self.client.force_login(other)
        self.assertEqual(404, self.client.post(forget).status_code)
        self.client.force_login(self.user)
        self.assertEqual(200, self.client.post(forget).status_code)
        self.client.logout()
        self.assertEqual(401, self._tell(phase='listening').status_code)

    def test_a_closed_account_sends_no_more(self):
        self.user.is_active = False
        self.user.save()
        self.assertEqual(401, self._tell(phase='listening').status_code)

    def test_the_key_is_not_kept_in_clear(self):
        self.assertNotIn(self.key, json.dumps(list(type(self.computer).objects.values()), default=str))

    def test_each_step_is_shown_with_what_to_do_when_it_fails(self):
        self.assertEqual(('waiting', ''), (self._seen()['phase'], self._seen()['advice']))
        self.assertEqual({'stop': False}, self._tell(phase='failed', said='SSL error', code='pip').json())
        self.assertIn('proxy.txt', self._seen()['advice'])
        self._tell(phase='listening', streams=[{'name': 'EEG', 'computer': 'casque', 'count': 12}])
        seen = self._seen()
        self.assertEqual(('Écoute', '', 12, False), (seen['label'], seen['advice'], seen['streams'][0]['count'], seen['silent']))
        self.client.force_login(self.user)
        self.assertEqual([seen], self.client.get(reverse('common:api_takes')).json()['computers'])
        for wrong in ({'phase': 'autre'}, {}, {'phase': 'done', 'streams': [{'count': 'x'}]}):
            with self.subTest(said=wrong):
                self.assertEqual(400, self._tell(**wrong).status_code)

    def test_a_computer_without_news_is_said_silent_until_it_has_ended(self):
        from datetime import timedelta

        from django.utils import timezone
        long_ago = timezone.now() - timedelta(seconds=sending_computers.SILENT_S * 2)
        for phase, silent in (('listening', True), ('done', False)):
            self._tell(phase=phase)
            type(self.computer).objects.update(seen_at=long_ago)
            self.assertEqual(silent, self._seen()['silent'], phase)
        # Never heard at all : a relay waits to be started on its PC ; what WAMA started itself has died.
        for here in (False, True):
            computer, _key = sending_computers.issue(self.user, 'x', 'lsl', here=here)
            type(computer).objects.filter(pk=computer.pk).update(created_at=long_ago)
            self.assertEqual(here, self._seen()['silent'])

    def test_the_page_shows_every_computer_of_the_account(self):
        for rank in range(25):
            sending_computers.issue(self.user, f'pc{rank}', 'lsl')
        self.assertEqual(26, len(sending_computers.computers_of(self.user)), 'one that is not shown cannot be withdrawn')

    def test_only_what_wama_leads_is_stopped_from_wama(self):
        here, key = sending_computers.issue(self.user, '192.168.1.20', 'lsl', here=True)
        self.client.force_login(self.user)
        status = [self.client.post(reverse('common:api_sending_computer_stop', args=[c.pk])).status_code for c in (self.computer, here)]
        self.assertEqual([404, 200], status)
        self.assertEqual({'stop': True}, self._post('api_v1_take_progress', '{"phase": "listening"}', key=key).json())
        self.assertEqual({'stop': False}, self._tell(phase='listening').json())

    def test_every_fault_a_computer_tells_has_its_remedy(self):
        """A code without advice would leave the person with the raw error."""
        import re
        base = Path(settings.BASE_DIR) / 'wama_data'
        told, texts = set(), ''
        for name in ('relay_start.py', 'relay_lsl.py', 'relay_kits.py', 'lsl_direct.py'):
            text = (base / name).read_text(encoding='utf-8')
            told |= set(re.findall(r"return stop\(\w+, '(\w+)'\)", text))
            texts += text
        self.assertLessEqual({'pip', 'venv', 'liblsl'}, told)
        self.assertLessEqual(told, set(sending_computers.ADVICE))
        self.assertEqual([], [code for code in sending_computers.ADVICE if not re.search(rf"""['"]{code}\\*['"]""", texts)], 'said by nobody')


class TakeOnTheServerTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user('take_owner', password='x')
        cls.other = get_user_model().objects.create_user('take_other', password='x')

    def setUp(self):
        self.client.force_login(self.user)
        self.addCleanup(lambda: [live_takes.discard_take(self.user, found['take'])
                                 for found in live_takes.takes_of(self.user)])

    def _open(self, *sources):
        sources = sources or ({'kind': 'camera', 'label': 'Vue de face', 'extension': '.webm'},)
        return self.client.post(reverse('common:api_takes'), json.dumps({'sources': list(sources)}),
                                content_type='application/json')

    def _packet(self, take, data, offset, rank=1):
        return self.client.post(reverse('common:api_take_packet', args=[take, rank]) + f'?offset={offset}', data,
                                content_type='application/octet-stream')

    def _finish(self, take, **body):
        return self.client.post(reverse('common:api_take_finish', args=[take]), json.dumps(body),
                                content_type='application/json')

    def _bytes(self, found):
        return (Path(settings.MEDIA_ROOT) / found['path']).read_bytes()

    def test_packets_make_the_file_and_a_packet_sent_twice_changes_nothing(self):
        opened = self._open().json()
        take = opened['take']
        self.assertEqual([(1, 'vue-de-face.webm', 0)], [(f['rank'], f['name'], f['size']) for f in opened['files']])
        self.assertEqual({'size': 3}, self._packet(take, b'abc', 0).json())
        self.assertEqual({'size': 6}, self._packet(take, b'def', 3).json())
        self.assertEqual({'size': 6}, self._packet(take, b'def', 3).json())
        done = self._finish(take).json()
        self.assertEqual(b'abcdef', self._bytes(done['files'][0]))
        self.assertEqual(done, self._finish(take).json(), 'finishing twice gives the same files')

    def test_a_source_carries_its_start_wherever_its_file_goes(self):
        """In its NAME : a card points at the file, and a file beside it would leave with the temporary folder."""
        opened = self._open()
        now = float(opened.headers['Wama-Time'])
        take = opened.json()['take']
        url = reverse('common:api_take_packet', args=[take, 1])
        for earlier in (1.25, 1.2):                 # the answer was lost, the clock better known since : the first stands
            answer = self.client.post(f'{url}?offset=0&began={now - earlier:.3f}', b'abc', content_type='application/octet-stream')
            self.assertEqual({'size': 3}, answer.json())
        self._packet(take, b'def', 3)
        found = self._finish(take).json()['files'][0]
        self.assertEqual(('vue-de-face.webm', 1, b'abcdef'), (found['name'], found['rank'], self._bytes(found)))
        self.assertAlmostEqual(now - 1.25, live_takes.began_at(Path(settings.MEDIA_ROOT) / found['path']), places=2)
        two = self._open({'kind': 'camera', 'label': 'a', 'extension': '.webm'}, {'kind': 'camera', 'label': 'b', 'extension': '.webm'}).json()['take']
        self.client.post(reverse('common:api_take_packet', args=[two, 1]) + f'?offset=0&began={now - 3:.3f}', b'abc',
                         content_type='application/octet-stream')
        self._packet(two, b'abc', 0, rank=2)       # sent later from the computer : the start of its take
        starts = [live_takes.began_at(Path(settings.MEDIA_ROOT) / f['path']) for f in self._finish(two).json()['files']]
        self.assertEqual(starts[0], starts[1])
        self.assertIsNone(live_takes.began_at('users/1/temp/02-1800000000000_intro.mp4'), 'a name given by the person')
        take = self._open().json()['take']
        for began in ('0', '-5', str(now + 9999), 'nan', 'demain'):
            with self.subTest(began=began):
                url = reverse('common:api_take_packet', args=[take, 1])
                self.assertEqual(400, self.client.post(f'{url}?offset=0&began={began}', b'abc',
                                                       content_type='application/octet-stream').status_code)

    def test_a_packet_ahead_of_the_file_is_told_where_to_resume(self):
        take = self._open().json()['take']
        self._packet(take, b'abc', 0)
        ahead = self._packet(take, b'xyz', 9)
        self.assertEqual((409, 3), (ahead.status_code, ahead.json()['expected']))
        self.assertEqual({'size': 3}, self._packet(take, b'', 3).json())

    def test_nobody_writes_reads_or_drops_the_take_of_someone_else(self):
        take = self._open().json()['take']
        self._packet(take, b'abc', 0)
        self.client.force_login(self.other)
        self.assertEqual(404, self._packet(take, b'xyz', 0).status_code)
        self.assertEqual(404, self._finish(take).status_code)
        self.assertEqual(404, self.client.post(reverse('common:api_take_discard', args=[take])).status_code)
        self.assertEqual([], self.client.get(reverse('common:api_takes')).json()['takes'])
        self.client.logout()
        self.assertNotEqual(200, self._open().status_code)
        self.assertEqual(b'abc', self._bytes(live_takes.takes_of(self.user)[0]['files'][0]))

    def test_a_token_never_leaves_the_folder_of_takes(self):
        for token in ('..', '20261228-184300-zzzzzzzz', '', '20261228-184300-0123abcd/../..'):
            with self.subTest(token=token), self.assertRaises(live_takes.TakeRefused):
                live_takes.finish_take(self.user, token)

    def test_only_what_a_browser_records_is_opened(self):
        for source in ({'kind': 'camera', 'extension': '.exe'}, {'kind': 'radio', 'extension': '.webm'}, 'camera', None):
            with self.subTest(source=source):
                self.assertEqual(400, self._open(source).status_code)
        self.assertEqual(400, self.client.post(reverse('common:api_takes'), '[1]',
                                               content_type='application/json').status_code)

    def test_an_almost_full_disk_stops_the_take_and_keeps_what_is_written(self):
        take = self._open().json()['take']
        self._packet(take, b'abc', 0)
        with mock.patch.object(live_takes.shutil, 'disk_usage', return_value=mock.Mock(free=1)):
            refused = self._packet(take, b'def', 3)
            self.assertEqual(507, refused.status_code)
            self.assertIn('gardé', refused.json()['error'])
            self.assertEqual(507, self._open().status_code)
        self.assertEqual(b'abc', self._bytes(self._finish(take).json()['files'][0]))

    def test_a_silent_source_is_taken_out_and_named(self):
        take = self._open({'kind': 'camera', 'label': 'a', 'extension': '.webm'},
                          {'kind': 'screen', 'label': 'b', 'extension': '.webm'}).json()['take']
        self._packet(take, b'abc', 0, rank=2)
        done = self._finish(take).json()
        self.assertEqual((['a.webm'], ['b.webm']), (done['empty'], [f['name'] for f in done['files']]))
        self.assertEqual(422, self._finish(self._open().json()['take']).status_code)

    def test_a_partial_take_stays_as_it_is_and_goes_on(self):
        """What is missing is still on the computer : a source that gave nothing YET keeps its place."""
        take = self._open({'kind': 'camera', 'label': 'Vue de face', 'extension': '.webm'},
                          {'kind': 'camera', 'label': 'Vue de dos', 'extension': '.webm'}).json()['take']
        self._packet(take, b'abc', 0)
        self.assertEqual([2], live_takes.takes_of(self.user)[0]['waiting'], 'the page asks the computer for it')
        partial = self._finish(take, partial=True).json()
        self.assertEqual(['vue-de-face.webm'], [f['name'] for f in partial['files']])
        self.assertEqual({'size': 6}, self._packet(take, b'def', 3).json())
        self.assertEqual({'size': 3}, self._packet(take, b'xyz', 0, rank=2).json())
        self.assertEqual([6, 3], [f['size'] for f in self._finish(take).json()['files']])

    def test_a_sound_ends_in_a_container_the_apps_read_with_its_duration(self):
        from wama.common.app_registry import AUDIO_EXTENSIONS
        from wama.common.utils.ffmpeg_utils import run_ffmpeg
        from wama.common.utils.audio_decode import probe_duration_seconds
        take = self._open({'kind': 'microphone', 'extension': '.weba'}).json()['take']
        path = next((Path(settings.MEDIA_ROOT) / f'users/{self.user.pk}/temp/takes/{take}').iterdir())
        # `-live` writes what a browser writes : no duration in the header.
        run_ffmpeg(['-f', 'lavfi', '-i', 'sine=duration=2', '-c:a', 'libopus', '-f', 'webm', '-live', '1', path])
        found = self._finish(take).json()['files'][0]
        self.assertIn(Path(found['path']).suffix, AUDIO_EXTENSIONS)
        self.assertAlmostEqual(2, probe_duration_seconds(str(Path(settings.MEDIA_ROOT) / found['path'])), delta=0.2)
        self.assertFalse(path.exists())

    def test_a_sound_that_cannot_be_closed_is_kept_as_received(self):
        take = self._open({'kind': 'microphone', 'extension': '.weba'}).json()['take']
        self._packet(take, b'not a sound', 0)
        self.assertEqual(b'not a sound', self._bytes(self._finish(take).json()['files'][0]))
        with mock.patch('wama.common.utils.media_probe.stream_layout', return_value=[('a:0', 'opus', '48000', '1')]), \
                mock.patch('wama.common.utils.ffmpeg_utils.run_ffmpeg', side_effect=subprocess.CalledProcessError(1, 'x')):
            self.assertEqual(b'not a sound', self._bytes(self._finish(take).json()['files'][0]))

    def test_an_interrupted_take_is_found_until_a_card_takes_it(self):
        take = self._open().json()['take']
        self.assertEqual([], live_takes.takes_of(self.user), 'nothing recorded : nothing to find')
        self._packet(take, b'abc', 0)
        found = live_takes.takes_of(self.user)
        self.assertEqual([(take, True)], [(t['take'], t['writing']) for t in found])
        with mock.patch.object(live_takes, 'STILL_WRITING_S', -5):
            self.assertFalse(live_takes.takes_of(self.user)[0]['writing'])
        with mock.patch('wama.common.utils.file_references._rows_listing',
                        side_effect=lambda wanted, *_a, **_k: [(get_user_model(), 'x', 1, [found[0]['files'][0]['path']], [0])]):
            self.assertEqual([], live_takes.takes_of(self.user))
        with mock.patch('wama.common.utils.file_references.is_referenced_elsewhere', return_value=True):
            live_takes.discard_take(self.user, take)
        self.assertEqual(b'abc', self._bytes(found[0]['files'][0]), 'a file a card uses is never dropped')
        live_takes.discard_take(self.user, take)
        self.assertEqual([], live_takes.takes_of(self.user))

    def test_a_take_is_designated_like_any_file_of_the_person(self):
        from wama.common.utils.media_paths import readable_by
        take = self._open().json()['take']
        self._packet(take, b'abc', 0)
        path = self._finish(take).json()['files'][0]['path']
        self.assertTrue(readable_by(path, self.user))
        self.assertFalse(readable_by(path, self.other))
        from wama.common.utils.media_paths import designate
        self.assertEqual('vue-de-face.webm', designate(path, self.user, 'reader').name, 'its rank is not its name')
        self.assertEqual('01_intro.mp4', live_takes.shown_name('users/1/temp/01_intro.mp4'), 'nor a name its rank')


# Un navigateur minimal : `fetch` suit `script` (une fonction par appel, sinon le serveur simulé), OPFS en mémoire.
FAKE_PAGE = r"""
var window = this, listeners = {}, sleeps = [], disk = {}, server = {}, calls = [], broken = [], localFails = false, wamaTime = null;
window.addEventListener = function (n, f) { listeners[n] = f; };
window.removeEventListener = function (n) { delete listeners[n]; };
function setTimeout(f, ms) { sleeps.push(ms); Promise.resolve().then(f); }
function Blob(parts) {
  this.text = (parts || []).map(function (p) { return p.text; }).join('');
  this.size = this.text.length;
}
Blob.prototype.slice = function (from) { return bytes(this.text.slice(from)); };
function bytes(t) { var b = new Blob([]); b.text = t; b.size = t.length; return b; }
function answer(status, data) {
  return Promise.resolve({ ok: status < 400, status: status, json: function () { return Promise.resolve(data); },
                           headers: { get: function () { return wamaTime ? String(wamaTime()) : null; } } });
}
function fetch(url, o) {
  calls.push([url, o && o.body && o.body.text !== undefined ? o.body.text : (o && o.body) || null]);
  var next = broken.shift();
  if (next === 'network') return Promise.reject(new Error('réseau'));
  if (next) return answer(next, { error: 'refus ' + next });
  var m = url.match(/takes\/T\/(\d+)\/\?offset=(\d+)/);
  if (m) {
    var held = server[m[1]] || '', at = Number(m[2]);
    if (at > held.length) return answer(409, { error: 'trou', expected: held.length });
    if (at < held.length && next !== 'network') return answer(409, { error: 'déjà', expected: held.length });
    server[m[1]] = held + o.body.text;
    return answer(200, { size: server[m[1]].length });
  }
  var files = Object.keys(server).map(function (r) { return { rank: Number(r), size: server[r].length, path: 'p' + r }; });
  if (/finish/.test(url)) return answer(200, { files: files });
  if (/discard/.test(url)) return answer(200, {});
  if (o && o.method === 'POST') return answer(200, { take: 'T', files: [{ rank: 1 }, { rank: 2 }] });
  return answer(200, { takes: [{ take: 'T', files: files, writing: false }, { take: 'U', files: [], writing: true }] });
}
function dir(node) {
  return {
    getDirectoryHandle: function (n, o) {
      if (localFails) return Promise.reject(new Error('quota'));
      if (!node[n] && !(o && o.create)) return Promise.reject(new Error('absent'));
      node[n] = node[n] || {}; return Promise.resolve(dir(node[n]));
    },
    getFileHandle: function (n) { return Promise.resolve({ createWritable: function () { return Promise.resolve({
      write: function (b) { node[n] = b; return Promise.resolve(); }, close: function () { return Promise.resolve(); } }); } }); },
    removeEntry: function (n) { delete node[n]; return Promise.resolve(); },
    values: function () { return Object.keys(node).map(function (n) {
      return { name: n, getFile: function () { return Promise.resolve(node[n]); } }; }); },
  };
}
var navigator = { storage: { getDirectory: function () { return Promise.resolve(dir(disk)); } } };
var WamaApp = { csrfToken: function () { return 'c'; } };
window.WamaCapture = { format: function (k) { return { mime: 'x', extension: k === 'microphone' ? '.weba' : '.webm' }; } };
var emit, states = [], stopped = 0;
var session = { sources: function () { return [{ id: 'a', kind: 'camera', label: 'A' }, { id: 'b', kind: 'microphone', label: 'B' }]; },
  start: function (o) { emit = o.onPacket; }, stop: function () { stopped++; return Promise.resolve([]); } };
function local() { var t = (disk['wama-takes'] || {}).T; if (!t) return null; var out = {};
  Object.keys(t).forEach(function (r) { out[r] = Object.keys(t[r]).sort().map(function (n) { return t[r][n].text; }).join(''); }); return out; }
"""


class TakeInTheBrowserTest(SimpleTestCase):

    def _run(self, body):
        """Joue `body` (une fonction async) dans V8 et rend ce qu'elle rend."""
        try:
            from py_mini_racer import MiniRacer
        except Exception as exc:
            self.skipTest(f'V8 absent : {exc}')
        ctx = MiniRacer()
        ctx.eval(FAKE_PAGE + (STATIC_JS / 'wama-live-take.js').read_text(encoding='utf-8'))
        ctx.eval('var result = null; (async function () {' + body + '})().then(function (r) { result = JSON.stringify(r); },'
                 ' function (e) { result = JSON.stringify({ error: String(e.message || e), stack: e.stack }); });')
        for _ in range(200):
            found = ctx.eval('result')
            if found is not None:
                return json.loads(found)
        self.fail('the take never ended')

    OPEN = "var t = await WamaLiveTake.start(session, { onState: function (s) { states.push(s); } });"

    def test_every_packet_reaches_its_source_in_order(self):
        got = self._run(self.OPEN + """
            emit({id: 'a'}, bytes('un')); emit({id: 'b'}, bytes('xx')); emit({id: 'a'}, bytes('deux')); emit({id: 'a'}, bytes('trois'));
            var files = await t.stop();
            return [server, files.length, local(), stopped, states[states.length - 1], !!listeners.beforeunload];""")
        self.assertEqual({'1': 'undeuxtrois', '2': 'xx'}, got[0])
        self.assertEqual([2, None, 1], got[1:4], 'the copy on the computer goes once WAMA has everything')
        self.assertEqual(('done', 13, 0, False), tuple(got[4][k] for k in ('phase', 'sent', 'waiting', 'offline')))
        self.assertFalse(got[5])

    def test_each_source_says_when_it_began_at_the_time_of_wama(self):
        """The page is 40 s behind : its clock is measured before anything starts, and only the first packet says it."""
        got = self._run("""
            var page = 1000; Date.now = function () { return page += 2; };
            wamaTime = function () { return (page + 40000) / 1000; };
            var before = null, opened = session.start;
            session.start = function (o) { before = page + 40000; opened(o); };""" + self.OPEN + """
            emit({id: 'a'}, bytes('un')); emit({id: 'a'}, bytes('deux')); emit({id: 'b'}, bytes('xx'));
            await t.stop();
            return [calls.map(function (c) { return c[0]; }).filter(function (u) { return /began/.test(u); }), before, server];""")
        self.assertEqual({'1': 'undeux', '2': 'xx'}, got[2])
        said = {url.split('/T/')[1].split('/')[0]: float(url.split('began=')[1]) * 1000 for url in got[0]}
        self.assertEqual((2, {'1', '2'}), (len(got[0]), set(said)))
        for began in said.values():
            self.assertAlmostEqual(got[1], began, delta=4)

    def test_a_network_that_falls_loses_nothing_and_says_so(self):
        got = self._run(self.OPEN + """
            broken = ['network', 'network', 502];
            emit({id: 'a'}, bytes('un')); emit({id: 'a'}, bytes('deux'));
            var held = !!listeners.beforeunload;
            await t.stop();
            return [server, sleeps, states.some(function (s) { return s.offline; }), held];""")
        self.assertEqual([{'1': 'undeux'}, [1000, 2000, 5000], True, True], got)

    def test_a_packet_received_whose_answer_was_lost_is_not_written_twice(self):
        got = self._run(self.OPEN + """
            server[1] = 'un';                              // reçu, mais la page ne l'a jamais su
            emit({id: 'a'}, bytes('undeux'));
            await t.stop();
            return server;""")
        self.assertEqual({'1': 'undeux'}, got)

    def test_a_refusal_stops_the_sending_keeps_the_copy_and_gives_the_rest(self):
        got = self._run(self.OPEN + """
            emit({id: 'b'}, bytes('xx'));
            await new Promise(function (r) { setTimeout(r, 0); });
            broken = [507];
            emit({id: 'a'}, bytes('un'));
            var files = await t.stop();
            return [files.map(function (f) { return f.rank; }), states[states.length - 1].message, local(),
                    calls[calls.length - 1]];""")
        self.assertEqual([[2], 'refus 507', {'1': 'un', '2': 'xx'}], got[:3])
        self.assertEqual({'partial': True}, json.loads(got[3][1]))

    def test_a_computer_without_room_records_all_the_same_and_says_so(self):
        got = self._run("localFails = true;" + self.OPEN + """
            emit({id: 'a'}, bytes('un'));
            await t.stop();
            return [server, states[states.length - 1].local];""")
        self.assertEqual([{'1': 'un'}, False], got)

    def test_a_closed_page_is_taken_up_again_from_the_copy(self):
        """WAMA has 3 of the 9 bytes ; the computer kept all of them, one file per packet."""
        got = self._run("""
            disk['wama-takes'] = { T: { 1: { '000000000000000': bytes('un'), '000000000000002': bytes('deux'),
                                             '000000000000006': bytes('six') } } };
            server[1] = 'und';
            var found = await WamaLiveTake.pending();
            var files = await WamaLiveTake.resume('T');
            return [found.map(function (f) { return f.take; }), server, files.length, local()];""")
        self.assertEqual([['T'], {'1': 'undeuxsix'}, 1, None], got, 'a take still written elsewhere is not offered')

    def test_a_source_wama_never_heard_of_is_sent_from_the_copy(self):
        """The page closed before its first packet left : the empty file on WAMA is not an empty source."""
        got = self._run("""
            disk['wama-takes'] = { T: { 1: { '000000000000000': bytes('un') }, 2: { '000000000000000': bytes('son') } } };
            server[1] = 'un';
            var known = fetch;
            fetch = function (url, o) { return known(url, o).then(function (r) { return /takes\/$/.test(url) ? { ok: true, status: 200,
              headers: r.headers, json: function () { return r.json().then(function (d) { d.takes[0].waiting = [2]; return d; }); } } : r; }); };
            await WamaLiveTake.resume('T');
            var here = [server, local()], sent = calls.length;
            server = { 1: 'un' };                                  // le même geste, sur un poste qui n'a rien
            var refused = await WamaLiveTake.resume('T').catch(function (e) { return e.message; });
            here.push(refused, calls.slice(sent).filter(function (c) { return /finish/.test(c[0]); }).length);
            await WamaLiveTake.resume('T', function () { return true; });
            return here.concat([calls[calls.length - 1][1]]);""")
        self.assertEqual([{'1': 'un', '2': 'son'}, None], got[:2])
        self.assertIn('poste', got[2])
        self.assertEqual([0, {'partial': False}], [got[3], json.loads(got[4])], 'another computer may hold it : the person says')

    def test_a_missing_piece_is_never_glued_over(self):
        got = self._run("""
            disk['wama-takes'] = { T: { 1: { '000000000000000': bytes('un'), '000000000000006': bytes('six') } } };
            server[1] = 'u';
            var files = await WamaLiveTake.resume('T');
            return [server, calls[calls.length - 1][1], local(), !!files.missing];""")
        self.assertEqual([{'1': 'un'}, {'partial': True}, {'1': 'unsix'}, True], [got[0], json.loads(got[1]), *got[2:]])

    def test_a_take_that_cannot_start_leaves_nothing_open(self):
        got = self._run("""
            session.start = function () { throw new Error('pas ici'); };
            var said = await WamaLiveTake.start(session).then(function () { return null; }, function (e) { return e.message; });
            return [said, calls[calls.length - 1][0], !!listeners.beforeunload];""")
        self.assertEqual(['pas ici', '/common/api/takes/T/discard/', False], got)
