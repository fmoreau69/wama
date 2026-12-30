"""Les périphériques et les contrôleurs (`common/devices.py`, 2026-12-30) : un appareil de plus est une ligne, et la ligne dit vrai."""
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from wama.common import devices
from wama.common.devices import COMMAND, READY, SOURCE, TO_WRITE, Device, Way


class DeviceTest(SimpleTestCase):

    def setUp(self):
        for held in (devices.WAYS, devices.DEVICES):
            patched = mock.patch.dict(held)
            patched.start()
            self.addCleanup(patched.stop)

    def test_a_device_nobody_foresaw_is_one_line(self):
        devices.register_device(Device('sonar', 'Sonar', 'Essai', ('program',)))
        card = devices.entries()['sonar']
        self.assertEqual((READY, ['Un petit programme sur le PC']), (card['state'], [w['label'] for w in card['ways']]))

    def test_a_line_that_would_lie_is_refused(self):
        for wrong in (Device('a', 'A', 'Essai', ('telepathie',)), Device('a', 'A', 'Essai', ()), Device('a', 'A', 'Essai', ('file',), ('autre',))):
            with self.subTest(device=wrong), self.assertRaises(ValueError):
                devices.register_device(wrong)

    def test_a_device_is_in_service_as_soon_as_one_of_its_ways_is(self):
        devices.register_way(Way('later', 'Plus tard', 'x', 'x', ready=False))
        only, both = (devices.register_device(Device('a', 'A', 'Essai', ways)) for ways in (('later',), ('later', 'file')))
        self.assertEqual([TO_WRITE, READY], [devices.state_of(only), devices.state_of(both)])

    def test_every_way_says_what_to_do_and_leads_somewhere(self):
        for way in devices.WAYS.values():
            with self.subTest(way=way.key):
                self.assertTrue(way.how)
                self.assertTrue(way.icon.startswith('fa'))
                for route, args in ((way.connect, []), (way.download[0] if way.download else '', list(way.download[1:]))):
                    if route:
                        reverse(route, args=args)

    def test_one_registry_holds_what_records_and_what_commands(self):
        roles = {role for d in devices.DEVICES.values() for role in d.roles}
        self.assertEqual({SOURCE, COMMAND}, roles)
        self.assertTrue(any(len(d.roles) == 2 for d in devices.DEVICES.values()))


class SendingComputerLineTest(SimpleTestCase):
    """What the page says of a computer (`wama-sending-computers.js`), in V8."""

    def test_each_state_says_what_happens_and_what_to_do(self):
        import json
        from pathlib import Path

        from django.conf import settings
        try:
            from py_mini_racer import MiniRacer
        except Exception as exc:
            self.skipTest(f'V8 absent : {exc}')
        ctx = MiniRacer()
        ctx.eval("var window = this, document = { readyState: 'complete', querySelectorAll: function () { return []; } };")
        ctx.eval((Path(settings.BASE_DIR) / 'staticfiles/common/js/wama-sending-computers.js').read_text(encoding='utf-8'))

        def line(**said):
            computer = {'name': 'Salle 2', 'label': 'Écoute', 'phase': 'listening', 'streams': [], 'advice': '', 'said': '', 'here': False,
                        'silent': False, 'stopping': False, **said}
            return json.loads(ctx.eval(f'(function (c) {{ return JSON.stringify([WamaSendingComputers.told(c), WamaSendingComputers.help(c)]); }})({json.dumps(computer)})'))
        self.assertEqual(['Salle 2 : écoute — EEG (12)', ''], line(streams=[{'name': 'EEG', 'count': 12}]))
        self.assertEqual('Cocher LSL.', line(advice='Cocher LSL.')[1])
        self.assertIn('plus de nouvelles', line(silent=True)[0])
        self.assertIn('fenêtre du relais', line(silent=True)[1])
        self.assertIn('recommencer', line(silent=True, here=True)[1])
        self.assertIn('Extraire', line(phase='waiting')[1])
        self.assertEqual('SSL error', line(phase='failed', said='SSL error')[1])


class DeviceSurfaceTest(TestCase):

    def test_the_assistant_and_the_card_read_the_same_ways(self):
        from wama import tool_api
        from wama.common.app_registry import APP_CATALOG
        from wama.common.templatetags.wama_actions import input_slots
        user = get_user_model().objects.create_user('device_reader', password='x')
        found = tool_api.execute_tool('list_devices', {'query': 'eeg'}, user)
        self.assertEqual(['eeg'], [d['key'] for d in found['devices']])
        self.assertTrue(tool_api.execute_tool('list_devices', {}, None).get('error'))
        self.assertTrue(all(w.connect or w.download for w in devices.connections()), 'a way of the panel leads somewhere from it')
        for types, offered in ((['video', 'dataset'], [w.key for w in devices.connections()]), (['video'], [])):
            entry = {**APP_CATALOG['converter'], 'live_sources': ('camera',), 'input_types': types}
            with self.subTest(types=types), mock.patch.dict(APP_CATALOG, {'converter': entry}):
                port = next(p for p in input_slots('converter') if p['kind'] == 'sources')
                self.assertEqual(offered, [w['key'] for w in port['ways']])
